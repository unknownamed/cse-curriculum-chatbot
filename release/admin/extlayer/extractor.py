"""PDF를 읽어 그래프에 넣을 후보를 만든다.

1. 파싱(PyMuPDF, 모델 없음): 쪽마다 글자, 표(page.find_tables — 행·칸), 표 밖 글자, 검토 화면용 쪽 그림(PNG).
2. 과목 편성표: 모델은 칸 머리의 뜻만 정한다(칸 번호 → 학수번호·과목명·학점…, 머리 줄 수). 값은 프로그램이 각 행의 칸에서 그대로 옮긴다
   (값을 모델이 다시 쓰지 않으므로 옮겨 적기 오류가 없다). 같은 머리의 표가 이어지면 한 번만 묻는다.
   편성표가 아닌 표는 tables.py가 줄·칸 그대로 '칸 값' 주장으로 옮긴다(모델 없음). 머리를 정하지 못한 표는 '읽지 못한 표'로 검토 화면에 올린다.
3. 표 밖의 글: 제목 단위로 나눠 모델이 온톨로지 꼴 주장 목록을 낸다. 한도에 닿거나 되풀이하면 반으로 나눠 다시 부르고, 그래도 안 되면 '다 읽지 못함'으로 남긴다. 출력 형식(json_schema → llama-server 문법)으로 관계·종류·양상·비교를
   명세 어휘로 묶고, 원문 인용을 필수로 한다. 프로그램이 인용을 그 쪽 글자와 대조하고(공백 무시) 수 값이 인용에 있는지 본다.
4. 같은 대상 합치기는 층을 만들 때(candidates.build_layer) — 이름 열쇠(공백·가운뎃점·로마 숫자 정규화)가 같은 것을 한 항목으로,
   같은 교육과정 보기에 같은 이름의 항목이 하나뿐이면 그 항목에 붙인다.
모델 호출: llm(messages, schema, n_predict) → 글(JSON). 로컬 llama-server만(외부 API 없음). 생각 끔·온도 0·시드 42.
실제 호출은 yielding.YieldingLLM — 학생 질문이 들어오면 끊고 비켰다가 그 쪽을 처음부터 다시 한다."""

import collections
import json
import re
import time
from pathlib import Path

from . import ontology_spec as O
from . import tables as T
from .candidates import COURSE_FIELDS, CODE, UNITS, flat, recheck
from .validate import CLAIM_KINDS
from .yielding import ExtractionCancelled

KIND_NOTE = {
    '규정': '규칙·제도(이수 방법, 인정, 제한 등)',
    '영역': '교과 영역·이수 구분(예: 기초교양, 전공필수)',
    '요건': '학점·과목 수 같은 기준값을 가진 요건',
    '경과조치 항목': '입학연도·적용연도별 경과조치 한 줄',
    '설명': '목표·인재상·진출분야·표의 뜻 같은 설명',
    '학생 유형': '편입생·외국인 유학생 같은 학생 구분',
    '과목 묶음': '골라 듣는 과목 묶음',
    '전공유형': '단일전공·부전공 같은 전공유형',
    '표시 기호': '※·◉ 같은 표 기호',
    '조건': '적용 조건(시험 점수 등)',
    '요건 묶음': '여러 요건의 묶음',
}
SYSTEM_CLAIMS = '\n'.join(
    [
        '너는 대학 학사 문서의 한 쪽에서 한 제목 아래의 글을 읽고, 정해 둔 온톨로지 꼴의 주장(claim) 목록으로 옮긴다. 답변·요약은 쓰지 않는다.',
        '- 주장 하나 = 한 대상의 한 관계에 대해 그 글이 정한 값 하나. 문서에 적힌 것만 옮기고, 적혀 있지 않은 것을 짐작해 넣지 않는다.',
        '- 대상: 그 글이 쓰는 이름 그대로(예: 영역·요건·규정·설명 항목의 이름). 대상 종류: '
        + '; '.join('%s = %s' % kv for kv in KIND_NOTE.items())
        + '.',
        '- 관계: 목록에 있는 이름만. 값 꼴을 지킨다(수 = 숫자만, 참거짓 = true/false, 글 = 짧은 글, 목록 = 항목 글들, 노드 = 다른 대상 이름).',
        '- 수 값에는 단위(학점·과목·회·시간·주·학기·점·년)와 비교(이상·이하·초과·같음)를 적는다. 양상: 의무·면제·허용·금지·제한·권장·사실.',
        '- 세부: 같은 대상·관계의 주장을 둘 이상으로 나눠야 할 때만 그 구분 말(문서 글자 그대로). 대부분 null.',
        '- 조건: 그 주장이 특정 학생·영역·상황에만 해당하면 그 조건의 이름(문서 글자 그대로). 없으면 빈 목록.',
        '- 원문: 그 주장의 근거가 되는 구절을 쪽 글자에서 한 덩어리로 그대로 옮긴다(고치거나 줄이지 않음, 200자 이내). 수 값은 그 구절에 있어야 한다.',
        '- 표는 따로 옮기므로 주지 않는다. 글이 가리키는 표의 내용을 짐작해 쓰지 않는다.',
        '- 같은 내용을 두 번 쓰지 않는다. 옮길 것이 없으면 빈 목록.',
    ]
)
SYSTEM_HEADER = '\n'.join(
    [
        '너는 대학 학사 문서의 표 머리를 읽고, 각 칸 번호가 무슨 값인지 정한다. 값을 옮겨 쓰지 않는다.',
        '- course_table: 줄마다 한 과목(학수번호·과목명·학점이 있음)을 적은 과목 편성표면 true.',
        '- header_rows: 표 위쪽의 머리 줄 수(과목 값이 시작되기 전 줄 수).',
        '- 각 칸 이름마다 그 값이 든 칸 번호(0부터). 없으면 null. 한 칸에 학년과 학기가 함께 있으면 그 칸 번호를 둘 다에 적는다.',
    ]
)


def claims_schema(max_items=40):
    item = {
        'type': 'object',
        'additionalProperties': False,
        'required': ['대상', '대상 종류', '관계', '세부', '값', '단위', '비교', '양상', '조건', '원문'],
        'properties': {
            '대상': {'type': 'string', 'minLength': 1, 'maxLength': 80},
            '대상 종류': {'enum': list(CLAIM_KINDS)},
            '관계': {'enum': [r for r, k in O.REL.items() if k in ('수', '참거짓', '글', '목록', '노드', '노드목록')]},
            '세부': {'anyOf': [{'type': 'string', 'minLength': 1, 'maxLength': 60}, {'type': 'null'}]},
            '값': {
                'anyOf': [
                    {'type': 'number'},
                    {'type': 'boolean'},
                    {'type': 'string', 'minLength': 1, 'maxLength': 300},
                    {
                        'type': 'array',
                        'minItems': 1,
                        'maxItems': 30,
                        'items': {'type': 'string', 'minLength': 1, 'maxLength': 120},
                    },
                ]
            },
            '단위': {'anyOf': [{'enum': list(UNITS)}, {'type': 'null'}]},
            '비교': {'enum': list(O.CMPS)},
            '양상': {'enum': list(O.MODES)},
            '조건': {'type': 'array', 'maxItems': 4, 'items': {'type': 'string', 'minLength': 1, 'maxLength': 60}},
            '원문': {'type': 'string', 'minLength': 2, 'maxLength': 400},
        },
    }
    return {
        'type': 'object',
        'additionalProperties': False,
        'required': ['claims'],
        'properties': {'claims': {'type': 'array', 'maxItems': max_items, 'items': item}},
    }


def header_schema():
    col = {'anyOf': [{'type': 'integer', 'minimum': 0, 'maximum': 30}, {'type': 'null'}]}
    props = {'course_table': {'type': 'boolean'}, 'header_rows': {'type': 'integer', 'minimum': 0, 'maximum': 5}}
    props.update({f: col for f in COURSE_FIELDS})
    return {'type': 'object', 'additionalProperties': False, 'required': list(props), 'properties': props}


# 1. 파싱
REPEAT_WARN = 5
SEPARATOR = '\n\n――― (같은 쪽, 기본 차례로 뽑은 글자) ―――\n\n'  # '표 행'으로 바꾼 줄은 candidates.ROWS_MARK와 같아야 함(시험이 확인)


def _cell(x):
    return '' if x is None else re.sub(r'[ \t]+', ' ', str(x)).strip()


def _chars(page, clip=None):
    """쪽의 글자 하나하나(자리와 함께)."""
    return [
        (ch['bbox'], ch['c'])
        for b in page.get_text('rawdict', clip=clip)['blocks']
        for line in b.get('lines', [])
        for sp in line['spans']
        for ch in sp['chars']
    ]


def _visual(chars):
    """눈에 보이는 차례(위→아래 줄, 줄 안은 왼쪽→오른쪽)로 이은 글자. PDF가 숫자·쉼표·괄호를 다른 글꼴로 따로 찍어
    '1,2'가 '12\\n,'로, '반도체.디스플레이'가 '반도체디스플레이\\n.'로 뽑히는 일을 바로잡는다."""
    lines = []
    for box, c in sorted((x for x in chars if x[1].strip()), key=lambda x: (x[0][1] + x[0][3]) / 2):
        mid, high = (box[1] + box[3]) / 2, box[3] - box[1]
        if lines and mid - lines[-1][0] <= max(high, lines[-1][1]) * 0.2:
            lines[-1][2].append((box, c))
        else:
            lines.append((mid, high, [(box, c)]))
    out = []
    for _, high, cs in lines:
        cs.sort(key=lambda x: x[0][0])
        text, right = '', None
        for box, c in cs:
            if right is not None and box[0] - right > high * 0.18:
                text += ' '
            text += c
            right = max(box[2], right or box[2])
        out.append(text)
    return '\n'.join(out)


def _cell_text(b, chars, kids):
    """칸 하나의 글. 칸 안에 표가 있으면(kids) 그 자리에 줄·칸 이름을 붙여 옮긴 글을 넣는다."""
    mine = [x for x in chars if b[0] <= (x[0][0] + x[0][2]) / 2 < b[2] and b[1] <= (x[0][1] + x[0][3]) / 2 < b[3]]
    out, top = [], float('-inf')
    for area, text, *_ in sorted(kids, key=lambda k: k[0][1]):
        out += [
            _visual([x for x in mine if top <= (x[0][1] + x[0][3]) / 2 < area[1]]),
            text or _visual([x for x in mine if area[1] <= (x[0][1] + x[0][3]) / 2 <= area[3]]),
        ]
        top = area[3]
    return '\n'.join(x for x in [*out, _visual([x for x in mine if (x[0][1] + x[0][3]) / 2 > top])] if x)


def _dotted_lines(drawn, gap=3.0, shortest=20.0):
    """점 하나하나로 그린 점선을 선으로 잇는다(편람의 과목 행 사이 — 그대로 두면 표 읽기가 여러 과목을 한 행으로 뭉친다)."""
    rows = {}
    for g in drawn:
        q = g['rect']
        w, h = q.width, q.height
        if g['type'] != 's' or max(w, h) >= 3 or min(w, h) > 0.6:
            continue  # 긴 선은 표 읽기가 이미 본다
        if w >= h:
            rows.setdefault(('가로', round(q.y0 * 2)), []).append((q.x0, q.x1, q.y0))
        else:
            rows.setdefault(('세로', round(q.x0 * 2)), []).append((q.y0, q.y1, q.x0))
    out = []
    for (way, _), dots in rows.items():
        dots.sort()
        start, end, at = dots[0]
        for a, b, _at in dots[1:] + [(float('inf'), 0, 0)]:
            if a - end > gap:
                if end - start >= shortest:
                    out.append(((start, at), (end, at)) if way == '가로' else ((at, start), (at, end)))
                start = a
            end = max(end, b) if a - end <= gap else b
    return out


def parse_pdf(pdf_path, out_dir=None, zoom=1.5, numbers=None, text_mode=False, progress=lambda **k: None):
    """쪽마다 {'page', 'text', 'tables': [{'rows', 'bbox'}], 'other_text'}. out_dir가 있으면 pN.png·pN.txt도 쓴다."""
    import pymupdf
    from . import textread

    doc = pymupdf.open(str(pdf_path))
    pages = []
    numbers = numbers or range(1, doc.page_count + 1)  # 골라 올린 쪽은 원본 PDF의 쪽 번호로
    whole = (T.page_chars(p) for p in doc)
    for no, p in zip(numbers, doc, strict=True):
        progress(stage='읽는 중', done=len(pages), total=doc.page_count)
        # 대조용 쪽 글자 = 읽는 차례로 맞춘 글자 + 구분 줄 + 기본 차례 글자(두 차례 어느 쪽에서든 인용이 그대로 있으면 맞음)
        text = p.get_text(sort=True) + SEPARATOR + p.get_text()
        tabs, chars, drawn, marks = [], _chars(p), [], next(whole)
        try:
            drawn = p.get_drawings()
            dotted = _dotted_lines(drawn)
            found = T.lattice(
                drawn, dotted
            )  # 인쇄된 칸선으로 직접(find_tables는 제목 막대의 바탕 상자까지 칸선으로 봐 위아래 표를 한 표로 잇고 칸을 잘못 나눔)
        except Exception:
            found = []
        fills = T.fills_of(drawn)
        area = lambda cells: (
            min(b[0] for b in cells),
            min(b[1] for b in cells),
            max(b[2] for b in cells),
            max(b[3] for b in cells),
        )
        nested = {}  # 칸 안에 든 표: (표 번호) → [(안쪽 표의 자리, 옮긴 글 또는 None)]
        for cells in sorted(
            found, key=lambda t: (area(t)[2] - area(t)[0]) * (area(t)[3] - area(t)[1])
        ):  # 작은 표(안쪽)부터
            a = area(cells)
            kids = nested.pop(a, [])
            mine = [f for f in fills if not any(T.within(f, k[0], 1) for k in kids)]
            boxes = [(*b, _cell_text(b, chars, [k for k in kids if T.within(k[0], b, 1)])) for b in cells]
            g = T.grid(boxes, mine)
            if not any(c['text'] for c in g['cells']):
                continue
            outer = min(
                (area(t) for t in found if any(T.within(a, b, 1) for b in t)),
                key=lambda t: (t[2] - t[0]) * (t[3] - t[1]),
                default=None,
            )
            if outer and g['cols'] > 1:
                hr, hc, why = T.heads(g)
                nested.setdefault(outer, []).append(
                    (a, None if why else T.inner_text({'rows': T.read(g, hr, hc)[1]}), why, dict(g, hr=hr, hc=hc))
                )
                continue
            rows = [[None] * g['cols'] for _ in range(g['rows'])]
            texts = {(T._at(g['ys'], b[1]), T._at(g['xs'], b[0])): b[4] for b in boxes}
            for c in g['cells']:
                rows[c['r0']][c['c0']] = texts.get((c['r0'], c['c0']), c['text'])
            tabs.append(
                {
                    'cells': cells,
                    'rows': rows,
                    'bbox': [g['xs'][0], g['ys'][0], g['xs'][-1], g['ys'][-1]],
                    'grid': g,
                    'box': g['cols'] < 2,  # 한 칸짜리는 표가 아니라 글 상자
                    'inner_why': next((k[2] for k in kids if k[2]), None),
                    'inner': [k[3] for k in kids],
                }
            )
        tabs.sort(key=lambda t: (t['bbox'][1], t['bbox'][0]))
        # 표 밖 글자를 눈에 보이는 줄로(글 상자 안의 글은 표 밖 글로 본다)
        inside = lambda c: any(
            not tb['box']
            and tb['bbox'][0] - 1 <= (c['x0'] + c['x1']) / 2 <= tb['bbox'][2] + 1
            and tb['bbox'][1] - 1 <= (c['y0'] + c['y1']) / 2 <= tb['bbox'][3] + 1
            for tb in tabs
        )
        lines = T.visual_lines([c for c in marks if not inside(c)])
        if text_mode:
            lines, _two = textread.columns(
                [c for c in marks if not inside(c)], tabs, p.rect.width, T.visual_lines
            )  # 두 단으로 짠 쪽
        for ln in lines if text_mode else []:
            ln['size'] = max(ln['size'], ln.get('lead') or 0)
        middle = lambda c: ((c['x0'] + c['x1']) / 2, (c['y0'] + c['y1']) / 2)
        in_cell = lambda c: any(
            b[0] <= middle(c)[0] < b[2] and b[1] <= middle(c)[1] < b[3]
            for tb in tabs
            if not tb['box']
            for b in tb['cells']
        )
        printed = [c for c in marks if c['c'].strip()]
        framed = [c for c in printed if inside(c)]
        gap = [c for c in framed if not in_cell(c)]  # 글자마다 갈 곳
        other = []
        for b in p.get_text('blocks'):
            x0, y0, x1, y1, t = b[:5]
            if not any(
                x0 >= tb['bbox'][0] - 2
                and y0 >= tb['bbox'][1] - 2
                and x1 <= tb['bbox'][2] + 2
                and y1 <= tb['bbox'][3] + 2
                for tb in tabs
            ):
                if t.strip():
                    other.append(t.strip())
        if lines:
            text += SEPARATOR.replace('기본 차례로 뽑은 글자', '눈에 보이는 줄') + '\n'.join(ln['text'] for ln in lines)
        # 표 행(칸을 차례대로 이은 줄)도 대조 글자에 넣는다 — 모델이 표의 한 행에서 여러 칸을 이어 인용하는 경우
        rows_text = '\n'.join(' '.join(c for c in r if c) for tb in tabs for r in tb['rows'])
        if rows_text:
            text += SEPARATOR.replace('기본 차례로 뽑은 글자', '표 행') + rows_text
        # 모델에 보여 준 표 꼴('N행: [...]') 그대로 인용하는 경우도 그 쪽 표에 있는 글자로 대조
        shown = '\n'.join(_table_text(tb['rows']) for tb in tabs)
        if shown:
            text += SEPARATOR.replace('기본 차례로 뽑은 글자', '모델에 보여 준 표 꼴') + shown
        pg = {
            'page': no,
            'text': text,
            'tables': tabs,
            'other_text': '\n'.join(other),
            'chars': marks,
            'lines': lines,
            'height': p.rect.height,
            'source': {
                'page': no,
                'chars': len(printed),
                'cells': len(framed) - len(gap),
                'lines': [{'text': T.clean(ln['text']), 'to': 'gap'} for ln in T.visual_lines(gap)],
            },
        }
        for tb in tabs:
            del tb['cells']
        pages.append(pg)
        if out_dir:
            out = Path(out_dir)
            out.mkdir(parents=True, exist_ok=True)
            p.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom)).save(str(out / ('p%d.png' % no)))
            (out / ('p%d.txt' % no)).write_text(text, encoding='utf-8')
    T.outline(pages)
    if text_mode:
        textread.keep_once(pages)
    parts = T.place(pages)
    T.read_all(pages)
    for pg in pages:
        pg['parts'] = [x for x in parts if x['page'] == pg['page']]
        pg['source']['lines'] += [
            {'text': T.clean(ln['text']), **{k: ln[k] for k in ('to', 'part', 'table') if k in ln}}
            for ln in pg['lines']
        ]
        del pg['chars']
    return pages


# 2. 과목 편성표
def _header_key(rows, n=2):
    return json.dumps([r for r in rows[:n]], ensure_ascii=False)


def _table_text(rows, limit=None):
    shown = rows if limit is None else rows[:limit]
    return '\n'.join('%d행: %s' % (i, json.dumps(r, ensure_ascii=False)) for i, r in enumerate(shown))


def looks_like_course_table(rows):
    """학수번호 꼴 글자가 든 행이 셋 이상인 표만 머리 뜻을 모델에 묻는다."""
    return sum(1 for r in rows if any(CODE.search(c or '') for c in r)) >= 3


def course_rows(rows, m, page):
    """머리 뜻(m)으로 각 행의 칸 값을 옮긴다. 병합 칸(None)은 위 행 값을 잇는다(구분·영역·이수구분·학년·학기·관련학과 칸만)."""
    out, carry = [], {}
    fill = ('구분', '영역', '이수구분', '개설 학년', '개설 학기', '관련학과')
    for ri, r in enumerate(rows[m.get('header_rows') or 0 :], start=m.get('header_rows') or 0):
        get = lambda f: (r[m[f]] if m.get(f) is not None and m[f] < len(r) else None)
        vals = {}
        for f in COURSE_FIELDS:
            v = get(f)
            if v is None and f in fill:
                v = carry.get(f)
            vals[f] = v
            if f in fill and get(f) is not None:
                carry[f] = get(f)
        code = CODE.search(vals.get('학수번호') or '')
        if not code:
            continue
        name = re.sub(r'\s*\n\s*', '', vals.get('과목명') or '')
        marks = [x for x in ('※',) if x in name]
        both = m.get('영문 함께') and (
            re.fullmatch(r'(.*?)\s*\[\s*([A-Za-z][^가-힣]*)\]\s*', vals.get('과목명') or '', re.S)
            or re.fullmatch(r'(.*?[가-힣].*?)\s*[(（]\s*([A-Za-z][^가-힣]*)[)）]\s*', vals.get('과목명') or '', re.S)
        )
        if both:
            name = re.sub(r'\s*\n\s*', '', both[1])
            vals['영문명'] = (
                vals.get('영문명') or both[2]
            )  # '초급중국어(Elementary Chinese)'·'포트폴리오제작(캡스톤디자인)[Portfolio(…)]'
        three = re.fullmatch(r'(\d+)-(\d+)-(\d+(?:주|시간)?)', re.sub(r'\s+', '', vals.get('학점') or ''))
        two = re.fullmatch(r'(\d+)-(\d+주)', re.sub(r'\s+', '', vals.get('학점') or ''))
        if vals.get('이론') is None and vals.get('실기') is None and (three or two):
            vals['학점'], vals['이론'], vals['실기'] = (
                three.groups() if three else (two[1], None, two[2])
            )  # '3-3-0' = 학점-강의-실기, '3-4주'
        name = name.replace('※', '').strip()
        join = lambda v: re.sub(r'\s*\n\s*', '', v) if isinstance(v, str) else v
        credit = vals.get('학점')
        d = {
            '학수번호': code[0],
            '과목명': name,
            '영문명': re.sub(r'\s*\n\s*', ' ', vals.get('영문명') or '').strip() or None,
            '학점': int(credit) if credit and re.fullmatch(r'\d+', credit.strip()) else credit,
            '이론': join(vals.get('이론')) or None,
            '실기': join(vals.get('실기')) or None,
            '이수구분': join(vals.get('이수구분')) or None,
            '구분': join(vals.get('구분')) or None,
            '영역': join(vals.get('영역')) or None,
            '개설 학년': join(vals.get('개설 학년')) or None,
            '개설 학기': join(vals.get('개설 학기')) or None,
            '관련학과': join(vals.get('관련학과')) or None,
            '핵심역량': join(vals.get('핵심역량')) or None,
            '주전공능력': join(vals.get('주전공능력')) or None,
            '부전공능력': join(vals.get('부전공능력')) or None,
            '표시': marks,
        }
        if m.get('개설 학년') is not None and m.get('개설 학년') == m.get('개설 학기') and d['개설 학년']:
            yt = re.split(r'[/\-·\s]+', d['개설 학년'], maxsplit=1)
            d['개설 학년'], d['개설 학기'] = (yt[0], yt[1]) if len(yt) == 2 else (d['개설 학년'], None)
        if not d['개설 학년'] and (
            yt := re.fullmatch(
                r'([1-5](?:[,·][1-5])*|전(?:학년)?)\s*-\s*([12](?:[,·][12])*|계절|하계|동계)', d['개설 학기'] or ''
            )
        ):
            d['개설 학년'], d['개설 학기'] = yt[1], yt[2]  # '이수학기 2-1'
        out.append({'type': 'course', 'page': page, 'row_index': ri, 'row': r, 'data': d})
    return out


TABLE_MODES = (
    'program',
    'mixed',
    'llm',
)  # 표 읽기: 프로그램만(칸 이름 규칙) · Qwen 머리 뜻 + 프로그램 값 · Qwen이 행 값까지


def _label(rows, n, col):
    return ''.join(re.sub(r'\s+', '', rows[i][col] or '') for i in range(n) if col < len(rows[i]))


def _two(vals, allowed):
    """칸 값이 거의 모두 그 숫자들('3', '1,2', '1~4')인가."""
    return (
        len(vals) >= 1
        and sum(bool(re.fullmatch(r'[%s](?:[,·~\-/][%s])*' % (allowed, allowed), v)) for v in vals) >= len(vals) * 0.8
    )


def rule_header(rows):
    """프로그램만으로 머리 뜻 정하기(모델 없음): 머리 줄(첫 학수번호 행 앞)의 칸 이름 낱말로 칸을 정한다.
    합쳐진 머리('학점/시수' 아래 '학점·이론·실기')는 아래 줄 이름을 쓰고, '학년'과 '학기'가 한 머리에 있으면
    오른쪽 칸 머리가 비었을 때 학년 = 그 칸·학기 = 오른쪽 칸, 아니면 두 값이 한 칸('1 2')에 있는 것으로 본다."""
    n = next((i for i, r in enumerate(rows) if any(CODE.search(c or '') for c in r)), None)
    if not n:
        return {'course_table': False, 'header_rows': 0, **{f: None for f in COURSE_FIELDS}}
    width = max(len(r) for r in rows[:n])
    m = {'course_table': False, 'header_rows': n, **{f: None for f in COURSE_FIELDS}}
    labels = []
    for col in range(width):
        low = re.sub(r'\s+', '', rows[n - 1][col] or '') if col < len(rows[n - 1]) else ''
        labels.append(
            low if n > 1 and low and not low.startswith('[') else _label(rows, n, col)
        )  # 아래 줄이 '[주]' 같은 꼬리표면 위 이름

    def put(f, col):
        if m[f] is None:
            m[f] = col

    above = ''  # 합쳐진 머리('전공능력' 아래 '[주]'·'[부]')의 윗 이름
    for col, lab in enumerate(labels):
        top = re.sub(r'\s+', '', rows[0][col] or '') if col < len(rows[0]) else ''
        above = top or above
        if n > 1 and lab.startswith('['):
            lab = above + lab
        if '전공능력' in lab:
            put('부전공능력' if '[부]' in lab else '주전공능력', col)
    plain = any('과목명' in lab and '영문' not in lab for lab in labels)
    column = lambda c: [v for v in (re.sub(r'\s+', '', r[c] or '') for r in rows[n:] if c < len(r)) if v]
    for col, lab in enumerate(labels):
        if not lab:
            continue
        if '학수번호' in lab or '과목번호' in lab:
            put('학수번호', col)
        elif '영문' in lab and '과목명' in lab and not plain:  # '과목명(영문명)' — 두 이름이 한 칸
            if m['과목명'] is None:
                m['영문 함께'] = True
            put('과목명', col)
        elif '영문' in lab:
            put('영문명', col)
        elif '과목명' in lab:
            put('과목명', col)
        elif lab.startswith('학점') or lab == '학점':
            put('학점', col)
        elif lab == '이론':
            put('이론', col)
        elif lab in ('실기', '실습'):
            put('실기', col)
        elif '이수구분' in lab:
            put('이수구분', col)
        elif '구분' in lab and '영역' in lab:
            put('구분', col)
            put('영역', col)
        elif lab == '구분':
            put('구분', col)
        elif '영역' in lab:
            put('영역', col)
        elif '학년' in lab and '학기' in lab:
            if col + 1 < width and not labels[col + 1]:
                put('개설 학년', col)
                put('개설 학기', col + 1)
            else:
                put('개설 학년', col)
                put('개설 학기', col)
        elif '학년' in lab:
            put('개설 학년', col)
        elif (
            '학기' in lab
            and m['개설 학년'] is None
            and col + 1 < width
            and not labels[col + 1]
            and _two(column(col), '1234')
            and _two(column(col + 1), '12')
        ):
            put('개설 학년', col)
            put('개설 학기', col + 1)  # '개설 학기' 한 칸이 두 칸(3 | 2)에 걸침 — 앞이 학년
        elif '학기' in lab:
            vals = [re.sub(r'\s+', ' ', r[col] or '').strip() for r in rows[n : n + 8] if col < len(r)]
            if vals and sum(bool(re.match(r'^\d\s+\d', v)) for v in vals) >= len(vals) / 2:
                put('개설 학년', col)  # '1 1' 꼴 = 학년 학기
            put('개설 학기', col)
        elif '핵심역량' in lab:
            put('핵심역량', col)
        elif '관련학과' in lab or '개설학과' in lab:
            put('관련학과', col)
    m['course_table'] = m['학수번호'] is not None and m['과목명'] is not None
    return m


ROW_FIELDS = ('학수번호', '과목명', '학점', '이수구분', '구분', '영역', '개설 학년', '개설 학기')
SYSTEM_ROWS = '\n'.join(
    [
        '너는 대학 학사 문서의 과목 편성표를 읽고, 과목 한 줄마다 칸 값을 옮긴다. 문서 글자를 그대로 옮기고 고치거나 짐작하지 않는다.',
        '- null 칸은 위·왼쪽 칸과 합쳐진 칸이다(구분·영역·이수구분·학년·학기는 위 행 값을 잇는다).',
        '- 학수번호가 없는 줄(머리·합계)은 옮기지 않는다. 학점은 숫자 글자 그대로. 없는 값은 null.',
    ]
)


def rows_schema(max_rows):
    v = {'anyOf': [{'type': 'string', 'maxLength': 80}, {'type': 'null'}]}
    item = {
        'type': 'object',
        'additionalProperties': False,
        'required': list(ROW_FIELDS),
        'properties': {f: v for f in ROW_FIELDS},
    }
    return {
        'type': 'object',
        'additionalProperties': False,
        'required': ['rows'],
        'properties': {'rows': {'type': 'array', 'maxItems': max_rows, 'items': item}},
    }


def llm_course_rows(rows, page, llm, log, chunk=30):
    """Qwen이 행 값까지 옮기는 방식(비교용): 표를 머리 + 30행씩 나눠 보여 주고 과목 행을 받는다."""
    n = next((i for i, r in enumerate(rows) if any(CODE.search(c or '') for c in r)), 0)
    out = []
    for start in range(n, len(rows), chunk):
        part = rows[:n] + rows[start : start + chunk]
        msg = [
            {'role': 'system', 'content': SYSTEM_ROWS},
            {'role': 'user', 'content': '[표] (행마다 칸 목록)\n' + _table_text(part)},
        ]
        t = time.time()
        try:
            got, metrics = llm(msg, rows_schema(chunk + 5), 4096)
            items = json.loads(got)['rows']
            log['calls'].append(
                {
                    'page': page,
                    'kind': 'rows',
                    'seconds': round(time.time() - t, 2),
                    'count': len(items),
                    'metrics': metrics,
                }
            )
        except ExtractionCancelled:
            raise
        except Exception as error:
            items = []
            log['errors'].append(
                {'page': page, 'kind': 'rows', 'error': '%s: %s' % (type(error).__name__, str(error)[:200])}
            )
        for d in items:
            code = CODE.search(d.get('학수번호') or '')
            if not code:
                continue
            credit = (d.get('학점') or '').strip()
            data = {f: None for f in COURSE_FIELDS}
            data.update({f: (d.get(f) or None) for f in ROW_FIELDS})
            data.update(
                학수번호=code[0],
                과목명=(d.get('과목명') or '').replace('※', '').strip(),
                학점=int(credit) if credit.isdigit() else credit or None,
                표시=['※'] if '※' in (d.get('과목명') or '') else [],
            )
            out.append({'type': 'course', 'page': page, 'row_index': None, 'row': None, 'data': data})
    return out


# 3. 주장
def part_prompt(page, title, over, lines, doc_title, scope):
    return '\n\n'.join(
        [
            '[문서] %s / [적용 범위] %s %s학년도 %s / [쪽] %d'
            % (doc_title, scope['학과'], scope['연도'], scope['전공유형'], page),
            '[제목] ' + (' > '.join([*over, title]) if title else '(없음)'),
            '[글]\n' + '\n'.join(lines),
        ]
    )


SENTENCE_END = re.compile(r'(?:[.!?。]|[다함음임됨것])\s*$')
NEW_ITEM = re.compile(r'^\s*(?:[-–•·ㆍ⋅▸▶▷■□○●◎※*]|\(?\d{1,2}[.)]|[①-⑳]|[가-하][.)])')


def halves(lines):
    """글을 둘로: 문장이 끝나거나 새 항목이 시작하는 줄 사이 가운데 한가운데에 가장 가까운 곳(없으면 한가운데)."""
    cuts = [i for i in range(1, len(lines)) if SENTENCE_END.search(lines[i - 1]) or NEW_ITEM.match(lines[i])] or list(
        range(1, len(lines))
    )
    i = min(cuts, key=lambda c: abs(sum(map(len, lines[:c])) - sum(map(len, lines[c:]))))
    return lines[:i], lines[i:]


def _repeats(claims):
    """같은 대상·관계·값이 되풀이된 가장 많은 횟수(모델이 한 자리에서 맴도는 것)."""
    n = collections.Counter(json.dumps([d.get('대상'), d.get('관계'), d.get('값')], ensure_ascii=False) for d in claims)
    return max(n.values(), default=0)


def part_claims(page, part, lines, doc_title, scope, llm, log, max_claims):
    """제목 하나 아래 글 → 주장들. 한도에 닿음·출력이 끊김·되풀이면 그 답을 버리고 글을 반으로 나눠 다시 부른다. 더 나눌 수 없으면 겹친 것만 빼고 쓰고 '다 읽지 못함'을 남긴다."""
    msg = [
        {'role': 'system', 'content': SYSTEM_CLAIMS},
        {'role': 'user', 'content': part_prompt(page, part['title'], part['over'], lines, doc_title, scope)},
    ]
    t, claims, why = time.time(), [], None
    try:
        out, metrics = llm(msg, claims_schema(max_claims), 6144)
        claims = json.loads(out)['claims']
        why = (
            '한 번에 뽑는 한도(%d개)에 닿음' % max_claims
            if len(claims) >= max_claims
            else '같은 주장을 되풀이함' if _repeats(claims) >= REPEAT_STOP else None
        )
        log['calls'].append(
            {
                'page': page,
                'kind': 'claims',
                'title': part['title'],
                'lines': len(lines),
                'seconds': round(time.time() - t, 2),
                'count': len(claims),
                'again': why,
                'metrics': metrics,
            }
        )
    except ExtractionCancelled:
        raise
    except Exception as error:
        why = '%s: %s' % (type(error).__name__, str(error)[:200])
        log['errors'].append(
            {'page': page, 'kind': 'claims', 'title': part['title'], 'lines': len(lines), 'error': why}
        )
    if why and len(lines) > 1:
        a, b = halves(lines)
        return part_claims(page, part, a, doc_title, scope, llm, log, max_claims) + part_claims(
            page, part, b, doc_title, scope, llm, log, max_claims
        )
    if why:
        log['unread'].append({'page': page, 'title': part['title'], 'text': '\n'.join(lines), 'why': why})
    return claims


REPEAT_STOP = 3


def is_catalog(m):
    """과목 편성표인가: 줄마다 한 과목이고 학점·이론·실기와 구분이 저마다 제 칸을 가진 표(값이 모두 과목 항목으로 들어간다). 아니면(트랙·권장 교과목) 줄 목록도 남긴다."""
    return all(m.get(f) is not None for f in ('학수번호', '과목명', '학점', '이론', '실기')) and any(
        m.get(f) is not None for f in ('이수구분', '구분', '영역')
    )


def run(
    pages,
    title,
    scope,
    llm,
    progress=lambda **k: None,
    max_claims=40,
    table_mode='mixed',
    claims_on=True,
    text_mode=False,
):
    """후보 목록과 실행 기록. llm(messages, schema, n_predict) → (글, 지표).
    table_mode: 과목 편성표 읽기(TABLE_MODES). claims_on=False면 표 밖 글의 주장은 뽑지 않는다(표 읽기 비교용)."""
    assert table_mode in TABLE_MODES, table_mode
    cands, log = [], {
        'calls': [],
        'errors': [],
        'tables': [],
        'unread': [],
        'table_mode': table_mode,
        'claims_on': claims_on,
    }
    headers, found = {}, {}
    keys = {
        _header_key(tb['rows'])
        for pg in pages
        for tb in pg['tables']
        if not tb.get('box') and looks_like_course_table(tb['rows'])
    }  # 쪽 끝에서 한두 줄로 시작한 편성표도 뒤쪽 표와 머리가 같으면 과목 행
    total = len(pages)
    # 1) 과목표의 머리 뜻과 과목 행
    for pi, pg in enumerate(pages):
        progress(stage='쪽 %d/%d 표' % (pi + 1, total), done=pi, total=total)
        for ti, tb in enumerate(pg['tables']):
            if tb.get('box'):
                continue
            key = _header_key(tb['rows'])
            if not looks_like_course_table(tb['rows']) and not (
                key in keys and any(CODE.search(c or '') for r in tb['rows'] for c in r)
            ):
                continue  # 앞쪽 편성표가 이어진 한두 줄도 과목 행
            if table_mode == 'program' and key not in headers:
                headers[key] = rule_header(tb['rows'])
            if key not in headers:
                msg = [
                    {'role': 'system', 'content': SYSTEM_HEADER},
                    {
                        'role': 'user',
                        'content': '칸 이름 목록: '
                        + ', '.join(COURSE_FIELDS)
                        + '\n\n[표 앞부분]\n'
                        + _table_text(tb['rows'], 6),
                    },
                ]
                t = time.time()
                try:
                    out, metrics = llm(msg, header_schema(), 512)
                    headers[key] = json.loads(out)
                    log['calls'].append(
                        {'page': pg['page'], 'kind': 'header', 'seconds': round(time.time() - t, 2), 'metrics': metrics}
                    )
                except ExtractionCancelled:
                    raise
                except Exception as error:
                    headers[key] = None
                    log['errors'].append(
                        {
                            'page': pg['page'],
                            'kind': 'header',
                            'error': '%s: %s' % (type(error).__name__, str(error)[:200]),
                        }
                    )
            m = headers[key]
            if m and m.get('course_table') and m.get('학수번호') is not None and m.get('과목명') is not None:
                got = (
                    llm_course_rows(tb['rows'], pg['page'], llm, log)
                    if table_mode == 'llm'
                    else course_rows(tb['rows'], m, pg['page'])
                )
                for c in got:
                    c['table_index'] = ti
                found[(pg['page'], ti)] = (got, is_catalog(m))
    # 2) 표마다: 편성표면 과목 행(과목이 아닌 줄은 줄 그대로), 아니면 줄·칸 그대로
    listed = [
        (pg, ti, tb)
        for pg in pages
        for ti, tb in enumerate(pg['tables'])
        if not tb.get('box') and not found.get((pg['page'], ti), (0, False))[1]
    ]
    if text_mode:
        T.own_labels([tb for pg in pages for tb in pg['tables'] if not tb.get('box')])
        T.tell_apart([tb for pg in pages for tb in pg['tables'] if not tb.get('box')])
        listed += [
            (pg, ti, tb)
            for pg in pages
            for ti, tb in enumerate(pg['tables'])
            if tb.get('apart') and found.get((pg['page'], ti), (0, False))[1]
        ]
    T.number_titles([tb['read'] for _pg, _ti, tb in listed])
    catalog = {c['data']['학수번호'] for got, cat in found.values() if cat for c in got}
    for pg in pages:
        for ti, tb in enumerate(pg['tables']):
            if tb.get('box'):
                continue
            got, cat = found.get((pg['page'], ti), ([], False))
            rd = tb['read']
            info = {
                'page': pg['page'],
                'index': ti,
                'bbox': tb['bbox'],
                'title': rd['title'],
                'over': tb.get('over'),
                'note': tb.get('note'),
                'rows': tb['grid']['rows'],
                'cols': tb['grid']['cols'],
                'hr': rd['hr'],
                'hc': rd['hc'],
                'kind': '과목 편성표' if cat else '줄·칸 그대로' if rd['ok'] else '읽지 못함',
                'why': None if cat else rd['why'],
                'grid': tb['grid'],
            }
            log['tables'].append(info)
            tb['course_rows'] = cat
            if cat:
                cands += got
                if rd['ok']:  # 편성표 안의 합계 줄처럼 학수번호가 없는 줄
                    rest = {
                        r['row']
                        for r in rd['rows']
                        if not CODE.search(T.printed_row(tb['grid'], r['row'])) and T.printed_row(tb['grid'], r['row'])
                    }
                    cands += T.row_claims(
                        tb, pg['page'], ti, scope, only=None if tb.get('apart') else rest
                    )  # 학과마다 편성표가 있는 책은 어느 학과의 과목인지 알 수 있게 줄도 남김
                else:  # 줄·칸으로 읽지 못한 편성표에서 과목이 아닌 줄은 '읽지 않은 글'로
                    said = [T.printed_row(tb['grid'], r) for r in range(tb['grid']['rows'])]
                    first = next((i for i, x in enumerate(said) if CODE.search(x)), len(said))
                    pg['source']['lines'] += [
                        {'text': x, 'to': 'row'} for x in said[first:] if x and not CODE.search(x)
                    ]
                continue
            if rd['ok']:
                cands += T.row_claims(tb, pg['page'], ti, scope)
            for c in got:  # 편성표에 없는 과목만, 칸이 온전할 때만 과목 항목으로도 둔다(나머지는 줄 목록에 그대로 있음)
                if c['data']['학수번호'] not in catalog and not recheck(c, pg['text'])['problems']:
                    cands.append(c)
                    catalog.add(c['data']['학수번호'])
    # 3) 글
    for pi, pg in enumerate(pages):
        progress(stage='쪽 %d/%d 글' % (pi + 1, total), done=pi, total=total)
        for part in pg['parts'] if claims_on else []:
            lines = [x for x in part['text'].split('\n') if x.strip()]
            if not re.search(r'[가-힣A-Za-z]{2}', ' '.join(lines)):
                continue
            for d in part_claims(pg['page'], part, lines, title, scope, llm, log, max_claims):
                d['조건'] = [x for x in d.get('조건') or [] if str(x).strip()]
                cands.append({'type': 'claim', 'page': pg['page'], 'data': d})
    if text_mode:  # 자동으로 넣기: 표 밖의 글과 읽지 못한 표를 원문 그대로(모델 없음)
        from . import textread

        cands += textread.candidates(pages)
    progress(stage='검사', done=total, total=total)
    text = {pg['page']: pg['text'] for pg in pages}
    seen = set()
    for i, c in enumerate(cands):
        c.update(
            cid=(
                'k%04d'
                if c['type'] == 'course'
                else 'x%04d' if c['type'] == 'text' else 't%04d' if c.get('table') else 'c%04d'
            )
            % (i + 1),
            status='pending',
            history=[],
        )
        recheck(c, text[c['page']])
        key = (
            c['type'],
            c['page'],
            (c.get('table') or {}).get('index'),
            json.dumps(c['data'], ensure_ascii=False, sort_keys=True),
        )
        if key in seen:
            c['status'] = 'deleted'
            c['warnings'].append('같은 쪽의 같은 후보가 앞에 있어 지움(같은 내용 합치기)')
        seen.add(key)
    # 같은 쪽에서 같은 대상·관계 후보가 많으면(모델 반복 의심) 검토자에게 알림(막지는 않음)
    many = collections.Counter(
        (c['page'], c['data'].get('대상'), c['data'].get('관계'))
        for c in cands
        if c['type'] == 'claim' and not c.get('table')
    )
    for c in cands:
        if c['type'] == 'claim' and not c.get('table'):
            k = many[(c['page'], c['data'].get('대상'), c['data'].get('관계'))]
            if k > REPEAT_WARN:
                c['warnings'].append(
                    '같은 쪽에 같은 대상·관계 후보가 %d개 — 모델 반복일 수 있음(값이 원문 뜻과 맞는지 확인)' % k
                )
    log['headers'] = [v for v in headers.values()]
    log['source'] = [pg['source'] for pg in pages]
    log['left'], log['places'] = T.leftover(
        log['source'], log['tables'], cands
    )  # 갈 곳을 못 찾은 글자가 있으면 여기서 멈춘다
    return cands, log
