"""[grad_judge 2026-12-16, Claude] 이수 내역 → 졸업 요건별 판정(프로그램, 모델 없음).

AGENTS 1절(2026-12-16 사용자 "졸업판정하는거까지는 넣을거거든 2026학번으로해서"): 학생이 와글 '전체성적열람'을 복사해 붙여 넣은 글
(또는 그 화면을 'PDF로 저장'한 파일)에서 과목 표를 뽑고(parse_transcript / parse_pdf), 지식그래프 c4의 2026 기준과 요건별로 대조한다(judge).
- 기준값·과목 묶음·영역·규정은 모두 그래프에서 관계·역할로 찾아 읽는다. 이 파일에 학사 숫자·과목 목록을 적지 않는다.
- 학생 정보는 그래프에 넣지 않는다(함수 인자로만 오감). 이름은 파싱 때 버리고, 학번은 입학연도(앞 4자리)만 남긴다.
- 그래프에 '원문이 정하지 않음'으로 적힌 것은 '확인하지 못함'으로 두고, 그것이 남아 있으면 '졸업 가능'이라고 하지 않는다.
- 2026학번 컴퓨터공학과가 아니면 판정하지 않는다. 편입·전과·다전공 여부를 글에서 확인하지 못하면 '전제'로 밝힌다.
"""
import collections
import re
import unicodedata

from . import grad_clean

CONTRACT = 'GRAD_JUDGE_V1'
COMPARED = '이수 내역과 졸업 요건 대조'
PASS_GRADES = {'A+', 'A0', 'A', 'B+', 'B0', 'B', 'C+', 'C0', 'C', 'D+', 'D0', 'D', 'P', 'S'}
FAIL_GRADES = {'F', 'U', 'NP', 'FA'}
GRADE = re.compile(r'^(?:[A-D][+0]?|F|FA|P|NP|S|U|W|I|R)$')
CODE = re.compile(r'^[A-Z]{2,4}\d{3,5}$')
CODE_HEAD = re.compile(r'^([A-Z]{2,4}\d{3,5})(?:\s+(.+)|([가-힣].*))?$')
# [12-24 성적표입력-1] 이수구분 글이 칸을 거의 채우면 PDF 글에서 학수번호와 한 줄로 붙는다('균형교양-디지털커뮤니케이션GEA8622')
CODE_MID = re.compile(r'^(.*[^A-Za-z0-9\s])\s*([A-Z]{2,4}\d{3,5})(?:\s+(.+)|([가-힣].*))?$')
CODE_ANY = re.compile(r'(?<![A-Z0-9])[A-Z]{2,4}\d{3,5}(?!\d)')
YEAR = re.compile(r'^(?:19|20)\d\d$')
TERM = re.compile(r'^(?:[12](?:학기)?|(?:하계|동계|여름|겨울)(?:계절)?(?:학기)?|계절(?:학기)?)$')
NUM = re.compile(r'^\d+(?:\.\d+)?$')
SEM_LINE = re.compile(r'신청\s*/\s*취득학점\s*:\s*(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)(?:\s*평점평균\s*\d?\s*:\s*(\d+(?:\.\d+)?))?')   # 와글 글의 '평점평균2 : 3.80' 꼴도
TERM_AT = re.compile(r'((?:19|20)\d{2})\s*[\t\n]\s*([^\t\n]{1,8}?)\s*(?=[\t\n])')   # 학기 요약 줄이 어느 학기 것인지: 그 앞의 마지막 과목 행
CATS = ('확대교양', '균형교양', '기초교양', '전공필수', '전공선택', '전공기초', '자유선택', '일반선택', '비교과', '교직')


def _n(s):
    # [12-24 성적표입력-12] 가운뎃점은 글자가 여럿이다(NFKC가 'ㆍ'를 U+119E로 바꿈). 쉼표·빗금도 함께 지움
    return re.sub(r'[\s·ㆍ・.\-_(),/\u119e\u2022\u2027\u2219\u22c5]+', '', unicodedata.normalize('NFKC', str(s or '')))


def _num(v):
    v = float(v)
    return int(v) if v == int(v) else v


# ───────────────────────── 1. 이수 내역 읽기 ─────────────────────────

def _row(cells):
    """탭으로 나뉜 한 줄 → 과목 행(아니면 None). 칸: 년도 학기 이수구분 학수번호 과목명 학점 [설계학점] [성적]."""
    c = [x.strip() for x in cells]
    while c and c[-1] == '':
        c.pop()
    if len(c) < 6 or not YEAR.match(c[0]) or not TERM.match(c[1]) or not NUM.match(c[5]):
        return None
    code = c[3] if CODE.match(c[3]) else grad_clean.code(c[3]) or c[3]
    if not CODE.match(code) and not (c[4] and _n(c[2]).startswith(CATS)):   # [12-24 성적표입력-6] 학수번호가 비거나 꼴이 달라도 나머지 칸이 과목 행이면 버리지 않음
        return None
    rest = c[6:]
    design = rest[0] if rest and NUM.match(rest[0]) else ''
    return {'년도': int(c[0]), '학기': c[1], '이수구분': c[2], '학수번호': code, '과목명': c[4], '학점': _num(c[5]),
            '설계학점': _num(design) if design else None, '성적': _grade(rest)}


def _grade(cells):
    """성적 칸: 아는 성적을 먼저, 없으면 W처럼 성적 꼴인 것, 그것도 없으면 적힌 글 그대로(판정에서 '성적 확인 필요') — 모르는 글을 빈칸(듣는 중)으로 바꾸지 않는다 [12-24 성적표입력-10]."""
    seen = [grad_clean.grade(x) for x in cells if x and not NUM.match(x)]
    return next((g for g in seen if g in PASS_GRADES or g in FAIL_GRADES), None) or next((g for g in seen if GRADE.match(g)), None) or (seen[-1] if seen else '')


SPACED = re.compile(r'^((?:19|20)\d\d)\s+(\S+)\s+(\S+)\s+([A-Z]{2,4}\d{3,5})\s+(.+?)\s+(\d+(?:\.\d+)?)(?:\s+(\d+(?:\.\d+)?))?(?:\s+([A-DFPSUWIRN][+0AP]?))?$')


def _spaced(m):
    """탭이 빈칸으로 바뀐 한 줄. 숫자가 둘이면 학점·설계학점인데, 설계가 학점보다 클 수는 없으므로 그때 앞 숫자는 과목명 끝의 번호('프로그래밍 1')다."""
    v = [m.group(k) or '' for k in range(1, 9)]
    if v[6] and float(v[6]) > float(v[5]): v[4:7] = ['%s %s' % (v[4], v[5]), v[6], '']
    return _row(v)


def _tab_rows(lines):
    """탭으로 나뉜 줄들 → (과목, 읽지 못한 과목 줄의 글). 칸 안에서 줄이 바뀐 행은 다음 줄과 이어 본다. 탭이 빈칸으로 바뀐 한 줄짜리 행도 읽는다."""
    out, missed, i = [], [], 0
    while i < len(lines):
        x = lines[i]; i += 1
        if '\t' not in x:
            m = SPACED.match(x.strip())
            r = _spaced(m) if m else None
            if r: out.append(r)
            elif m: missed.append(x)
            continue
        r = _row(x.split('\t'))
        start = re.match(r'^\s*(?:19|20)\d\d\t', x)
        if r is None and start:
            joined = x
            for k in range(i, min(i + 3, len(lines))):
                if not lines[k].strip() or re.match(r'^\s*(?:19|20)\d\d\t', lines[k]): break
                joined += lines[k]; r = _row(joined.split('\t'))
                if r: i = k + 1; break
        if r: out.append(r)
        elif CODE_ANY.search(x) or (start and any(_n(v).startswith(CATS) for v in x.split('\t'))): missed.append(x)
    return out, missed


def _terms(lines):
    """[12-24 확인 성적표입력 3-가] 좁은 학기 칸이 두 줄로 잘렸거나('여름학'/'기') 이수구분과 한 줄로 붙은 것('하계계절전공선택')을 되돌린다. 년도 줄 바로 뒤에서, 그대로는 학기로 읽히지 않을 때만."""
    out, k = [], 0
    while k < len(lines):
        out.append(lines[k]); k += 1
        if not YEAR.match(out[-1]) or k >= len(lines) or TERM.match(lines[k]): continue
        for n in (1, 2):   # 한 줄 안에서 먼저 나눠 본다 — 두 줄을 먼저 이으면 '학기+이수구분' 뒤의 '학수번호 과목명' 줄까지 붙어 영문으로 시작하는 과목명이 갈리지 않는다
            x = ''.join(lines[k:k + n]); m = re.match(r'^(.+?)\s*((?:%s).*)$' % '|'.join(CATS), x); term = (m.group(1) if m else x).replace(' ', '')
            if TERM.match(term) and (m or len(lines[k]) > 1): out += [term] + ([m.group(2)] if m else []); k += n; break
    return out


def _rows_from_lines(lines):
    """칸마다 줄이 바뀐 꼴(PDF로 저장한 글 등): 년도 / 학기 / 이수구분(긴 것은 두 줄로 잘림) / '학수번호 과목명'(한 줄 또는 두 줄) /
    학점 / [설계학점] / [성적]."""
    out, missed, i, L = [], [], 0, []
    for x in _terms(lines):   # 좁은 칸에서 두 줄로 잘린 학기 이름('하계계절학' + '기')을 한 칸으로 — 앞 칸이 년도이고, 이어 붙이면 학기 이름이 될 때만
        if len(L) >= 2 and YEAR.match(L[-2]) and not TERM.match(L[-1]) and TERM.match(L[-1] + x): L[-1] += x
        else: L.append(x)
    def looks(k):   # 과목 행의 시작 꼴: 년도 + 짧은 글(학기 칸) + 가까이에 이수구분이나 학수번호
        return bool(YEAR.match(L[k])) and k + 2 < len(L) and len(L[k + 1]) <= 8 and (
            _n(L[k + 2]).startswith(CATS) or any(CODE_ANY.search(x) for x in L[k + 2:k + 6]))
    while i + 4 < len(L):
        if not (YEAR.match(L[i]) and TERM.match(L[i + 1])):
            if looks(i): missed.append(' '.join(L[i:i + 6]))
            i += 1; continue
        j, cat, code, name = i + 2, [], None, []
        while j < len(L):
            h = CODE_HEAD.match(L[j])
            if h:
                code, first = h.group(1), h.group(2) or h.group(3); name = [first] if first else []; break
            if len(cat) >= 3: break
            m = CODE_MID.match(L[j])
            if m:
                cat.append(m.group(1).strip()); code, first = m.group(2), m.group(3) or m.group(4); name = [first] if first else []; break
            cat.append(L[j]); j += 1
        if code is None or not cat:
            if looks(i): missed.append(' '.join(L[i:i + 6]))
            i += 1; continue
        j += 1
        row = lambda k: k + 1 < len(L) and YEAR.match(L[k]) and TERM.match(L[k + 1])   # [12-24 확인 성적표입력 3-나] 과목명과 학점이 붙으면 다음 과목의 년도를 학점으로 읽고 그 과목을 삼켰다 — 거기서 멈추고 읽지 못한 줄로 알림
        while j < len(L) and not NUM.match(L[j]) and len(name) < 3:
            name.append(L[j]); j += 1
        if j >= len(L) or not name or not NUM.match(L[j]) or row(j):
            missed.append(' '.join(L[i:min(i + 6, j)])); i = j if j < len(L) and row(j) else i + 1; continue
        credits, j = L[j], j + 1
        design = ''
        if j < len(L) and NUM.match(L[j]) and not (j + 1 < len(L) and TERM.match(L[j + 1]) and YEAR.match(L[j])):
            design, j = L[j], j + 1
        grade = ''
        if j < len(L) and GRADE.match(grad_clean.grade(L[j])):
            grade, j = grad_clean.grade(L[j]), j + 1
        elif j + 2 < len(L) and len(L[j]) <= 10 and not NUM.match(L[j]) and YEAR.match(L[j + 1]) and TERM.match(L[j + 2]):
            grade, j = grad_clean.grade(L[j]), j + 1   # 다음 과목 바로 앞의 짧은 글 — 모르는 성적 글이면 그대로 남김
        out.append({'년도': int(L[i]), '학기': L[i + 1], '이수구분': ''.join(cat), '학수번호': code, '과목명': ''.join(name),
                    '학점': _num(credits), '설계학점': _num(design) if design else None, '성적': grade})
        i = j
    return out, missed


def parse_transcript(text, source='WAGLE_TOTAL_RESULT_PASTE'):
    """와글 전체성적열람 글(Ctrl+A 복사 또는 PDF에서 뽑은 글)에서 과목 표·학과·입학연도·와글이 보여 준 합계를 뽑는다.
    메뉴·식단 같은 앞뒤 잡글은 과목 행 꼴이 아니므로 버린다. 이름과 학번 전체는 돌려주지 않는다."""
    text = unicodedata.normalize('NFKC', str(text or '')).replace('\r', '').replace('\xa0', ' ')
    courses, missed = _tab_rows(text.split('\n'))
    how = 'tab_lines'
    lines = [x.strip() for x in re.split(r'[\t\n]', text) if x.strip()]
    if not courses:
        rows, unread = _rows_from_lines(lines)
        if rows or not missed: courses, missed, how = rows, unread, 'one_cell_per_line'
    if courses:   # 글에 적힌 학수번호가 과목으로도 '읽지 못한 줄'로도 남지 않았으면 버린 줄이 있다는 뜻 — 0학점 과목은 와글 합계와 견줘도 드러나지 않는다
        left = collections.Counter(CODE_ANY.findall(text)) - collections.Counter(CODE_ANY.findall(' '.join([c['학수번호'] for c in courses] + missed)))
        missed += ['학수번호 ' + c for c in left.elements()]
    dept = admission = None
    heads = []   # [12-22 P271] '단대 학과 학번 이름' 머리를 모두 찾는다(학번 전체는 이 함수 안에서만 견주고 돌려주지 않음)
    for k, x in enumerate(lines):   # '단대 학과 학번 이름' 머리 다음 값들: 대학, 학과, 학번, 이름
        m = re.fullmatch(r'((?:19|20)\d{2})[\d*]{4,6}', x)
        if not m: continue
        b = k - 2 if k >= 2 and re.fullmatch(r'\d(?:학년)?|재학|휴학|졸업|주간?|야간?', lines[k - 1]) else k - 1   # [12-24 성적표입력-4] 학과와 학번 사이에 학년·학적 칸이 있는 꼴
        name = re.sub(r'\s*\((?:주|야|주간|야간)\)$', '', lines[b]) if b >= 0 else ''
        if re.search(r'(?:학과|학부|전공)$', name):
            heads.append(x)
            if dept is None:
                dept, admission = name, int(m.group(1))
    totals = len(re.findall(r'총취득학점\s+총평점평균', text))
    if len(heads) >= 2 or totals >= 2:   # 성적표가 둘 이상 든 글 — 합쳐 읽으면 같은 과목이 두 번 세어지거나 다른 학생 것이 섞인다
        return {'contract': 'GRAD_TRANSCRIPT_V1', 'source': source, 'read_as': how, 'department': None, 'admission_year': None,
                'courses': [], 'missed_lines': 0, 'wagle_summary': {},
                'input_problem': 'MULTIPLE_STUDENTS' if len(set(heads)) >= 2 else 'MULTIPLE_TRANSCRIPTS',
                'transcript_count': max(len(heads), totals)}
    summary = {}
    for k, v in re.findall(r'(' + '|'.join(CATS) + r')\s+(\d+(?:\.\d+)?)(?=\s|$)', text):
        summary.setdefault(k, _num(v))
    total = re.search(r'총취득학점\s+총평점평균\s+(\d+(?:\.\d+)?)(?:\s+(\d(?:\.\d+)?)(?=\s|$))?', text)
    sems, at = [], [(m.end(), m.group(1), m.group(2)) for m in TERM_AT.finditer(text) if TERM.match(m.group(2))]
    for m in SEM_LINE.finditer(text):
        term = next((x for x in reversed(at) if x[0] <= m.start()), None)
        sems.append(dict({'신청': _num(m.group(1)), '취득': _num(m.group(2))}, **({'학기': '%s-%s' % term[1:], '평점평균': m.group(3)} if m.group(3) and term else {})))
    return {'contract': 'GRAD_TRANSCRIPT_V1', 'source': source, 'read_as': how, 'department': dept,
            'admission_year': admission, 'courses': courses, 'missed_lines': len(missed), 'missed_text': [re.sub(r'\s+', ' ', x).strip()[:60] for x in missed[:5]],
            'wagle_summary': dict({'이수구분별 취득학점': summary, '총취득학점': _num(total.group(1)) if total else None, '학기별': sems},
                                  **({'총평점평균': total.group(2)} if total and total.group(2) else {}))}   # [12-24 성적표계산-11] 와글이 보여 준 값 그대로(다시 계산하지 않음)


def parse_pdf(data):
    """'PDF로 저장'한 전체성적열람(글자가 들어 있는 PDF). 글자가 없는(사진·스캔) PDF는 읽지 않고 그렇다고 알린다."""
    import pymupdf
    try:   # [12-24 성적표입력-11] 암호가 걸렸거나 깨진 PDF — 영어 오류 대신 까닭을 알린다
        doc = pymupdf.open(stream=data, filetype='pdf') if isinstance(data, (bytes, bytearray)) else pymupdf.open(data)
        locked = bool(doc.needs_pass)
        text = '' if locked else '\n'.join(p.get_text() for p in doc)
    except Exception:
        return dict(parse_transcript('', source='WAGLE_TOTAL_RESULT_PDF'), pdf_pages=0, pdf_problem='BROKEN')
    if locked:
        return dict(parse_transcript('', source='WAGLE_TOTAL_RESULT_PDF'), pdf_pages=0, pdf_problem='LOCKED')
    t = parse_transcript(text, source='WAGLE_TOTAL_RESULT_PDF')
    t['pdf_pages'] = len(doc)
    if not text.strip():
        fonts = sum(len(p.get_fonts()) for p in doc)
        drawn = sum(len(p.get_drawings()) for p in doc[:1]) if len(doc) else 0
        producer = (doc.metadata or {}).get('producer') or ''
        # 'Microsoft Print to PDF' 프린터는 글자를 선 그림으로 바꿔 저장한다(글꼴 0, 선 그림 수백 개) — 화면은 같아 보여도 읽을 글자가 없다
        if not fonts and drawn and 'Microsoft' in producer:
            t['pdf_problem'] = 'PRINTER_OUTLINED'
        else:
            t['pdf_problem'] = 'NO_TEXT'
    return t


PDF_PROBLEM_TEXT = {
    'LOCKED': '이 PDF에는 암호가 걸려 있어 읽을 수 없습니다. 암호 없이 다시 저장해 주세요.',
    'BROKEN': '이 PDF 파일이 깨져 있어 열 수 없습니다. 다시 저장해 주세요.',
    'PRINTER_OUTLINED': ("이 PDF는 'Microsoft Print to PDF' 프린터로 저장되어 글자가 그림으로 바뀌어 있어 읽을 수 없습니다. "
                         "인쇄 창의 '대상'을 'PDF로 저장'으로 바꿔 다시 저장해 주세요."),
    'NO_TEXT': ("이 PDF에는 읽을 수 있는 글자가 없습니다(사진·스캔·그림으로 저장된 PDF). "
                "와글 전체성적열람의 '출력(본문)' → 대상 'PDF로 저장'으로 다시 저장하거나, 화면 글을 복사해 붙여 넣어 주세요."),
}


INPUT_PROBLEM_TEXT = {   # [12-22 P271] 성적표가 둘 이상 든 입력은 읽지 않는다(합치지도, 첫 것만 고르지도 않음)
    'MULTIPLE_STUDENTS': ("넣은 글에 서로 다른 학생의 성적표가 함께 들어 있습니다. 와글 '전체 성적 열람'은 한 학생의 모든 학기가 한 화면(한 파일)에 나옵니다. "
                          "본인 성적표 하나만 넣어 주세요."),
    'MULTIPLE_TRANSCRIPTS': ("넣은 글에 성적표가 {n}번 들어 있습니다. 와글 '전체 성적 열람'은 모든 학기가 한 화면(한 파일)에 나옵니다. "
                             "그 성적표 하나만 넣어 주세요."),
}


def problem_text(transcript):
    """읽지 않은 입력의 안내 한 줄(PDF 글자 문제 또는 성적표가 둘 이상), 없으면 None."""
    if transcript.get('input_problem') in INPUT_PROBLEM_TEXT:
        return INPUT_PROBLEM_TEXT[transcript['input_problem']].format(n=transcript.get('transcript_count') or 2)
    return PDF_PROBLEM_TEXT.get(transcript.get('pdf_problem'))


JOLUP = {'적용년도': r'적용\s*(?:년도|연도)', '입학년도': r'입학\s*(?:년도|연도)', '일반/편입': r'일반\s*/\s*편입', '다전공': r'(?:다|복수)\s*전공', '전과여부': r'전과\s*여부'}
JOLUP_OTHER = r'(?:단대|대학|학과|학부|전공|학번|성명|이름|학년|학적(?:\s*상태)?|주야|과정|이수\s*학기|교육\s*과정)'


def parse_jolup(text):
    """와글 졸업학점조회 글(선택): 적용년도·입학년도·일반/편입·다전공·전과여부. 이름표를 못 찾은 칸은 None, 이름표는 있으나 빈 칸은 ''.
    [12-24 성적표입력-8] 이름표와 값을 칸 단위로 짝짓는다 — ① 이름표만 있는 줄 다음 줄이 값인 표(같은 열) ② 이름표 오른쪽 칸 ③ 칸마다 줄이 바뀐 글은 다음 줄.
    값 자리에 다른 이름표가 오면 빈 칸이다. 메뉴 글('다전공신청')은 이름표가 아니다."""
    any_label = '(?:' + '|'.join(list(JOLUP.values()) + [JOLUP_OTHER]) + ')'
    key_of = lambda x: next((k for k, p in JOLUP.items() if re.fullmatch(p + r'\s*[:：]?', x)), None)
    is_label = lambda x: bool(re.fullmatch(any_label + r'\s*[:：]?', x))
    grid = []
    for line in unicodedata.normalize('NFKC', str(text or '')).replace('\r', '').split('\n'):
        cells = []
        for x in line.split('\t'):
            at = [m.start(1) for m in re.finditer(r'(?:^|\s)(' + any_label + r')(?=\s|[:：]|$)', x)]   # 한 칸에 '이름표 값 이름표 값'이 이어진 글도 나눔
            for i, k in enumerate(at):
                if i == 0 and x[:k].strip(): cells.append(x[:k].strip())
                m = re.match(any_label + r'\s*[:：]?', x[k:]); v = x[k + m.end():at[i + 1] if i + 1 < len(at) else len(x)].strip()
                cells.append(m.group(0).strip())
                if v: cells.append(v)
            if not at: cells.append(x.strip())
        if any(cells): grid.append(cells)
    out = dict.fromkeys(JOLUP)
    def put(key, v):
        if key and (out[key] is None or (not out[key] and v)): out[key] = v
    for i, row in enumerate(grid):
        names = [x for x in row if x]
        below = grid[i + 1] if i + 1 < len(grid) else []
        if len(names) >= 2 and all(is_label(x) for x in names) and below and not any(is_label(x) for x in below):
            for c, x in enumerate(row): put(key_of(x), below[c] if c < len(below) else '')
            continue
        for c, x in enumerate(row):
            if not key_of(x): continue
            v = row[c + 1] if c + 1 < len(row) else below[0] if len(names) == 1 and len([y for y in below if y]) == 1 else ''
            put(key_of(x), '' if is_label(v) else v)
    year = lambda v: int(re.search(r'(?:19|20)\d\d', v).group()) if v and re.search(r'(?:19|20)\d\d', v) else None
    kind = out['일반/편입']
    return {'적용년도': year(out['적용년도']), '입학년도': year(out['입학년도']),
            '일반/편입': '편입' if kind and '편입' in kind else '일반' if kind and re.search('일반|신입', kind) else kind, '다전공': out['다전공'], '전과여부': out['전과여부']}


# ───────────────────────── 2. 그래프에서 기준 읽기 ─────────────────────────

class Rules:
    """판정 기준을 그래프 관계('구성'·'요건'·'필수 이수'·'포함'·'속함'·'합계'·'대상 과목'·'면제'·'대안'·'선택 가능')와 역할로 찾는다."""

    def __init__(self, kg):
        self.kg, self.N = kg, kg.nodes
        self.area = {}
        for n in kg.concepts:
            if n['kind'] == '영역':
                for nm in [n['name']] + list(n['attrs'].get('aliases') or []):
                    self.area.setdefault(_n(nm), n['id'])
        self.course_area, self.course_by_code = {}, {}
        for c in kg.courses.values():
            code = c['attrs'].get('code')
            self.course_by_code.setdefault(code, c)
            for e in kg.out[c['id']]:
                if e['type'] == '속함': self.course_area.setdefault(code, e['dst_node'])

    def a(self, name):
        return self.area[_n(name)]

    def credit_req(self, area_id):
        """영역의 학점 요건(단위 학점, '이상', 역할 없음). 여럿이면 그 영역만의 요건(다른 영역과 함께 걸린 잔여학점 요건 제외),
        그래도 여럿이면 전공유형에 '적용 전공유형'으로 걸린 것(전공 전체 요건 — 전공선택 합계 요건·최소전공 소계 요건과 구별)."""
        prog = self.kg.by_role('program')
        c = [r for r in self.kg.targets(area_id, '요건')
             if self.N[r]['attrs'].get('unit') == '학점' and self.N[r]['attrs'].get('op') == '이상' and not self.N[r]['attrs'].get('role')]
        own = [r for r in c if self.kg.sources(r, '요건') == [area_id]] or c
        ap = [r for r in own if prog in self.kg.targets(r, '적용 전공유형')]
        return (ap or own or [None])[0]

    def sum_req(self, area_id, parts):
        for r in self.kg.targets(area_id, '요건'):
            if set(self.kg.sources(r, '합계')) == set(parts): return r
        return None

    def value(self, rid):
        return self.N[rid]['attrs'].get('value')

    def cites(self, nid):
        """그 노드 첫 '정함' 주장의 근거 위치(화면 표시용)."""
        for c in self.kg.claims.get(nid, []):
            if c.get('해결') == '원문이 정하지 않음': continue
            out = []
            for s in c.get('근거') or []:
                t = ('PDF %s쪽' % s[1]) if s[0] == 'PDF' else ('학사담당자 답 %s줄' % s[1] if s[1] == s[2] else '학사담당자 답 %s~%s줄' % (s[1], s[2]))
                if t not in out: out.append(t)
            return out
        return []

    def opens(self, nid, relation=None):
        out = []
        for c in self.kg.claims.get(nid, []):
            if c.get('해결') == '원문이 정하지 않음' and (relation is None or c.get('관계') == relation):
                src = [('PDF %s쪽' % s[1]) if s[0] == 'PDF' else ('학사담당자 답 %s~%s줄' % (s[1], s[2])) for s in c.get('근거') or []]
                out.append({'관계': c.get('관계'), '세부': c.get('세부'), '근거': src})
        return out

    def members(self, set_id):
        return [self.N[d] for d in self.kg.targets(set_id, '포함')]


# ───────────────────────── 3. 판정 ─────────────────────────

def _cat(cat):
    """이수구분 글 → (큰 구분, 작은 구분). 와글 표의 '균형교양-인문예술' 꼴."""
    c = _n(cat)
    for g in ('기초교양', '균형교양', '확대교양'):
        if c.startswith(g): return '교양', g
    for g in ('전공필수', '전공선택', '전공기초'):
        if c.startswith(g): return '전공', g
    if c.startswith('자유선택'): return '자유선택', '자유선택'
    return '기타', str(cat)


def _sub(cat):
    parts = re.split(r'\s*-\s*', str(cat), maxsplit=1)
    return parts[1] if len(parts) == 2 else None


def scope(kg, transcript, jolup=None):
    """판정 대상: 그래프 '2026학번'(역할 current_students)의 입학연도, 컴퓨터공학과, 편입·전과·다전공 아님."""
    current = kg.nodes[kg.by_role('current_students')]['attrs']['admission_year']
    dept_name = '컴퓨터공학과'
    for v in kg.curriculum.values():   # 교육과정 등록부의 학과 이름(있으면)
        if isinstance(v, str) and v.endswith('학과'): dept_name = v
    reasons, premise = [], []
    dept = transcript.get('department')
    if dept and _n(dept) != _n(dept_name):
        reasons.append('학과가 %s가 아님' % dept_name)
    elif not dept:
        premise.append('학과')
    said = [str(x) for x in transcript.get('학생이 적은 칸') or []]   # [12-24 성적표입력-4] 성적표에서 읽지 못해 화면에서 학생이 고른 칸
    if '학과' in said: premise.append('학과(성적표에서 읽지 못해 학생이 적음)')
    adm = transcript.get('admission_year') or (jolup or {}).get('입학년도')
    if adm is None:
        premise.append('학번(입학연도)'); reasons.append('입학연도를 성적표에서 확인하지 못함')   # [12-24 성적표입력-4] 대상이 아닌 것과 확인하지 못한 것을 나눔
    elif adm != current:
        reasons.append('%d학번 — 이 판정은 %d학번 교육과정 기준으로만 함' % (adm, current))
    if adm is not None and '입학연도' in said: premise.append('입학연도(성적표에서 읽지 못해 학생이 적음)')
    no = ('0', 'X', 'N', 'NO', '부', '아님', '아니오', '아니요', '없음', '해당없음', '미해당', '비해당', '단일', '단일전공')
    yes = re.compile(r'전공|학과|학부|복수|연계|융합|이중|전과|^(?:Y|YES|O|예|여|유|있음|해당)$')
    if jolup:   # [12-24 성적표입력-8] 알아본 값일 때만 대상에서 뺀다. 이름표나 값을 읽지 못한 칸은 확인하지 못한 전제로 밝힘
        if jolup.get('적용년도') and jolup['적용년도'] != current: reasons.append('적용 교육과정이 %d학년도' % jolup['적용년도'])
        if jolup.get('일반/편입') == '편입': reasons.append('편입생')
        elif jolup.get('일반/편입') != '일반': premise.append('편입 여부')
        if jolup.get('입학년도') and transcript.get('admission_year') and jolup['입학년도'] != transcript['admission_year']:
            premise.append('입학연도(성적표 %d, 졸업학점조회 %d로 서로 다름)' % (transcript['admission_year'], jolup['입학년도']))
        for key, why, name in (('전과여부', '전과생', '전과 여부'), ('다전공', '다전공', '다전공 여부')):
            raw = str(jolup.get(key) or '').strip(); v = _n(raw).upper()
            if v in no or (raw and not v): continue   # '-'만 적힌 칸은 없다는 표시
            if v and yes.search(v): reasons.append(why)
            else: premise.append(name + (' (졸업학점조회에 적힌 글: %s)' % raw[:20] if raw else ''))
    else:
        premise.append('편입·전과·다전공 여부')
    return {'판정 대상': not reasons and adm == current, '판정하지 않는 이유': reasons, '확인하지 못한 전제': premise,
            '기준 학번': current, '입학연도': adm}


def view(t):
    """대화 상태의 성적표에서 판정이 쓰는 칸만. 읽지 못한 과목·학생이 적은 칸은 있을 때만 넣는다."""
    out = {'department': t.get('department'), 'admission_year': t.get('admission_year'), 'courses': [c for c in t.get('courses') or [] if isinstance(c, dict)],
           'wagle_summary': t.get('wagle_summary') or {}}
    out.update({k: t[k] for k in (grad_clean.UNREAD, '학생이 적은 칸') if isinstance(t.get(k), list) and t[k]})
    return out


BASE_KG = None   # [12-23 합친 판] 운영 서비스가 기본 그래프로 채운다. 판정 기준은 관리자가 더한 확장 층을 보지 않는다


def judge(kg, transcript, jolup=None):
    kg = BASE_KG or kg
    R, N = Rules(kg), kg.nodes
    sc = scope(kg, transcript, jolup)
    courses = []
    transcript = grad_clean.transcript(kg, transcript)   # [12-24 성적표입력-3·5] 이미 다듬은 것이면 그대로
    for c in transcript['courses']:
        g = (c.get('성적') or '').upper()
        state = '취득' if g in PASS_GRADES else '미취득' if g in FAIL_GRADES else '성적 없음' if not g else '성적 확인 필요'
        courses.append(dict(c, 상태=state))
    result = {'contract': CONTRACT, '범위': sc, '읽은 과목 수': len(courses), '읽기 확인': consistency(transcript, courses)}
    if not sc['판정 대상']:
        result['결론'] = '판정하지 않음'
        return result

    # 같은 학수번호를 다시 이수했으면 마지막 취득 하나만 학점에 넣는다(재수강 시 기이수 과목 삭제, 중복 계산 없음)
    keep, dup = {}, set()
    for c in courses:
        if c['상태'] != '취득': continue
        if c['학수번호'] in keep and c['학점']: dup.add(c['학수번호'])   # 0학점 과목(심층상담처럼 여러 번 듣는 것)은 재수강으로 보지 않음
        keep[c['학수번호']] = c
    passed, have = list(keep.values()), set(keep)
    sums = {'교양': 0, '전공': 0, '자유선택': 0, '기타': 0}
    sub = {k: 0 for k in ('기초교양', '균형교양', '확대교양', '전공필수', '전공선택', '전공기초')}
    other, cat_diff = [], []
    for c in passed:
        big, small = _cat(c['이수구분'])
        sums[big] += c['학점']
        if small in sub: sub[small] += c['학점']
        if big == '기타': other.append(c); continue
        node = R.course_by_code.get(c['학수번호'])
        if node and _n(node['name']) != _n(c['과목명']):   # 원문 안에서 번호가 겹친 과목(GEA8617)은 이름으로 가림
            node = next((m for m in kg.courses.values() if _n(m['name']) == _n(c['과목명']) and m['attrs'].get('code') == c['학수번호']), node)
        if node and node['attrs'].get('classification') and _n(node['attrs']['classification']) != _n(small):
            cat_diff.append('%s(성적표 %s, 2026 편성표 %s)' % (c['과목명'], small, node['attrs']['classification']))
    rows, unsure = [], []

    def add(name, rid, standard, student, ok, short=None, note=None, **extra):
        r = {'요건': name, '기준': standard, '학생': student, '결과': '충족' if ok is True else '부족' if ok is False else '확인하지 못함'}
        if short: r['부족'] = _num(short)
        if note: r['설명'] = note
        r.update({k.replace('_', ' '): v for k, v in extra.items() if v})
        r['근거'] = R.cites(rid) if rid else []
        rows.append(r)

    def credits(name, rid, have_):
        v = R.value(rid)
        add(name, rid, '%s학점 이상' % v, '%s학점' % _num(have_), have_ >= v, short=max(0, v - have_))

    GE, BASIC, BAL, MAJOR = R.a('교양'), R.a('기초교양'), R.a('균형교양'), R.a('전공')
    cap_id = kg.by_role('credit_cap')
    cap = R.value(cap_id)
    ge_total = sums['교양']
    ge_count = min(ge_total, cap)
    over = max(0, ge_total - cap)
    major, free = sums['전공'], sums['자유선택']
    recognized = ge_count + major + free
    total_id = kg.targets(kg.by_role('program'), '요건')[0]
    total = R.value(total_id)
    add('졸업학점', total_id, '%s학점 이상' % total, '%s학점' % _num(recognized), recognized >= total, short=max(0, total - recognized),
        note='인정 학점 = 교양 %s(%s학점까지 인정) + 전공 %s + 자유선택 %s' % (_num(ge_count), cap, _num(major), _num(free))
        + ('. 이수구분을 알 수 없는 %s학점은 넣지 않음' % _num(sums['기타']) if sums['기타'] else ''))
    ge_min = R.credit_req(GE)
    credits('교양 학점', ge_min, ge_total)
    if over:
        add('교양 인정 상한', cap_id, '%s학점까지 졸업학점에 인정' % cap, '%s학점 이수' % _num(ge_total), True,
            note='넘은 %s학점은 졸업학점·잔여학점에 넣지 않음(총 취득학점에는 남음). 교양을 더 들어도 졸업학점·졸업 잔여학점은 늘지 않음' % _num(over))

    # 기초교양: 학점, 그리고 구성 영역마다 '필수 이수' 과목 묶음(모두 / 택1)
    credits('기초교양 학점', R.credit_req(BASIC), sub['기초교양'])
    for aid in kg.targets(BASIC, '구성'):
        sets = kg.targets(aid, '필수 이수')
        if not sets: continue
        s = sets[0]
        ms = R.members(s)
        rq = R.credit_req(aid)
        names = ', '.join(m['name'] for m in ms)
        took = [m['name'] for m in ms if m['attrs']['code'] in have]
        if N[s]['attrs'].get('choose') == '모두':
            miss = [m['name'] for m in ms if m['attrs']['code'] not in have]
            add(N[aid]['name'], rq, names + ' 이수', '이수' if not miss else '이수 기록 없음', not miss, 빠진_과목=miss)
            continue
        if took:
            add(N[aid]['name'], rq, names + ' 가운데 1과목', ', '.join(took) + ' 이수', True)
            continue
        cond = []   # 조건부 과목(계열·유학생 대상 표시): 묶음과 '대안'·'세부 규정'으로 이어진 규정의 '선택 가능' 과목
        for rule in kg.sources(s, '대안') + kg.targets(s, '세부 규정'):
            for d in kg.targets(rule, '선택 가능'):
                if N[d]['attrs'].get('code') in have:
                    why = R.opens(rule); mark = next((c['세부'] for c in kg.claims.get(rule, []) if c.get('관계') == '선택 대상' and N[d]['name'] in (c.get('값') or [])), None)   # [12-25] 원문 목록에 있는 과목인데 '목록에 없다'고 답함
                    cond.append((N[d]['name'], ('이 과목은 %s이라 목록에 있음. 그런데 ' % mark if mark else '') + (why[0]['세부'] if why else N[rule]['name'])))
        if cond:
            add(N[aid]['name'], rq, names + ' 가운데 1과목', ', '.join(n for n, _ in cond) + ' 이수', None,
                note='이 과목으로 이 영역을 채우는지는 원문이 정하지 않음: ' + '; '.join(w for _, w in cond))
            continue
        ex = [N[e['src_node']]['name'] for e in kg.inn[s] if e['type'] == '면제']
        add(N[aid]['name'], rq, names + ' 가운데 1과목', '이수 기록 없음', False, note=('면제 규정: ' + ex[0]) if ex else None)

    # 균형교양: 학점, 그리고 구성 영역마다 1과목 이상(한 과목은 한 영역만)
    credits('균형교양 학점', R.credit_req(BAL), sub['균형교양'])
    parts = kg.targets(BAL, '구성')
    per, lost = {p: [] for p in parts}, []
    for c in passed:
        if _cat(c['이수구분'])[1] != '균형교양': continue
        a = R.course_area.get(c['학수번호'])
        if a not in per: a = R.area.get(_n(_sub(c['이수구분']) or ''))
        (per[a] if a in per else lost).append(c['과목명'])
    areas_req = next(r for r in kg.targets(BAL, '요건') if N[r]['attrs'].get('op') == '영역별 이상')
    lack = [N[p]['name'] for p in parts if not per[p]]
    add('균형교양 영역', areas_req, '%d개 영역에서 영역별 %s과목 이상' % (len(parts), R.value(areas_req)),
        ', '.join('%s %d과목' % (N[p]['name'], len(per[p])) for p in parts), not lack, 빠진_영역=lack,
        note=('영역을 알 수 없는 과목: ' + ', '.join(lost)) if lost else None)

    # 교양 잔여학점: 기초·균형·확대교양으로 채움 — 인정 교양학점에서 기초·균형 기준만큼을 뺀 나머지
    rem_id = R.credit_req(R.a('교양 잔여학점(선택)'))
    b_need, l_need = R.value(R.credit_req(BASIC)), R.value(R.credit_req(BAL))
    rem = max(0, ge_count - min(sub['기초교양'], b_need) - min(sub['균형교양'], l_need))
    add('교양 잔여학점', rem_id, '%s학점 이상' % R.value(rem_id), '%s학점' % _num(rem), rem >= R.value(rem_id),
        short=max(0, R.value(rem_id) - rem),
        note='인정 교양학점에서 기초교양 %s·균형교양 %s학점 몫을 뺀 나머지(기초·균형·확대교양 모두 채울 수 있음)' % (b_need, l_need) if sub['기초교양'] >= b_need and sub['균형교양'] >= l_need
        else '인정 교양학점 %s에서 이수한 기초교양 %s학점과 균형교양 %s학점을 뺀 나머지(기초교양은 %s, 균형교양은 %s학점까지만 뺌. 기초·균형·확대교양 모두 채울 수 있음)' % (_num(ge_count), _num(min(sub['기초교양'], b_need)), _num(min(sub['균형교양'], l_need)), b_need, l_need))   # [12-25 F287] 실제로 뺀 값

    # 전공: 전체 학점, 전공필수 학점·과목(심층상담 횟수), 전공선택(최소전공 + 심화전공 합계)
    major_id = R.credit_req(MAJOR)
    credits('전공 학점', major_id, major)
    REQ = R.a('전공필수')
    credits('전공필수 학점', R.credit_req(REQ), sub['전공필수'])
    req_set = kg.targets(REQ, '필수 이수')[0]
    ms = R.members(req_set)
    counts = {}
    for c in courses:
        if c['상태'] == '취득': counts[c['학수번호']] = counts.get(c['학수번호'], 0) + 1
    miss, notes = [], []
    for m in ms:
        code = m['attrs']['code']
        rule = next((r for r in kg.sources(m['id'], '대상 과목') if N[r]['attrs'].get('min_count')), None)
        if rule:
            need = N[rule]['attrs']['min_count']
            notes.append('%s 이수 %d회(%s회 이상)' % (m['name'], counts.get(code, 0), need))
            if counts.get(code, 0) < need: miss.append(m['name'])
        elif code not in have:
            miss.append(m['name'])
    add('전공필수 과목', req_set, '%d과목 모두 이수(%s)' % (len(ms), ', '.join(m['name'] for m in ms)),
        '%d과목 이수' % (len(ms) - len(miss)), not miss, 빠진_과목=miss, note='; '.join(notes) or None)
    elect_sum = R.sum_req(MAJOR, [R.credit_req(R.a('최소전공 전공선택')), R.credit_req(R.a('심화전공 전공선택'))])
    if elect_sum: credits('전공선택 학점', elect_sum, sub['전공선택'])

    # 졸업 잔여학점: 자유선택 교과목으로 채움. 교양 기준을 넘겨 상한까지 이수한 학점·전공 기준을 넘긴 학점이 들어가는지는 그래프에 '원문이 정하지 않음'.
    grem = R.credit_req(R.a('졸업 잔여학점'))
    need = R.value(grem)
    ge_extra = max(0, ge_count - R.value(ge_min))
    major_extra = max(0, major - R.value(major_id))
    if free >= need:
        add('졸업 잔여학점', grem, '%s학점 이상(자유선택 교과목)' % need, '자유선택 %s학점' % _num(free), True)
    elif free + ge_extra + major_extra >= need:
        why = [o['세부'] for o in R.opens(grem, '잔여학점 인정')]
        add('졸업 잔여학점', grem, '%s학점 이상(자유선택 교과목)' % need,
            '자유선택 %s학점, 교양 기준을 넘긴 %s학점, 전공 기준을 넘긴 %s학점' % (_num(free), _num(ge_extra), _num(major_extra)), None,
            note='자유선택만으로는 %s학점 모자람. 기준을 넘긴 교양·전공 학점이 잔여학점에 들어가는지는 원문이 정하지 않음. 자유선택 교과목을 %s학점 더 들으면 그와 상관없이 채워짐' % (_num(need - free), _num(need - free)),
            원문이_정하지_않은_것=why)
    else:   # [12-24 정답기준2-1] 부족은 기준에서 자유선택을 뺀 값. 넘긴 교양·전공까지 넣어 본 값은 이름을 붙여 따로(전에는 두 값이 섞여 '18 중 6 이수, 4 부족')
        add('졸업 잔여학점', grem, '%s학점 이상(자유선택 교과목)' % need, '자유선택 %s학점' % _num(free), False, short=need - free,
            note=('넘긴 교양·전공 %s학점이 들어간다고 쳐도 %s학점 모자람(들어가는지는 원문이 정하지 않음)'
                  % (_num(ge_extra + major_extra), _num(need - free - ge_extra - major_extra))) if ge_extra + major_extra else None)

    # 확인하지 못한 요건: 졸업학점 요건 노드에 '원문이 정하지 않음'으로 적힌 이수 의무(졸업인증·평점 기준 등)
    for o in R.opens(total_id, '이수 의무') + R.opens(total_id, '최소 재학 학기'):
        unsure.append({'요건': o['세부'] or o['관계'], '이유': '원문·학사담당자 답이 정하지 않음', '근거': o['근거']})
    odd = []
    for c in passed:
        if _cat(c['이수구분'])[0] == '전공' and c['학수번호'] not in R.course_by_code:
            same = [m['attrs']['code'] for m in kg.courses.values() if _n(m['name']) == _n(c['과목명'])]
            odd.append('%s(%s%s)' % (c['과목명'], c['학수번호'], ', 2026 편성표는 ' + same[0] if same else ', 2026 전공 편성표에 없음'))
    if odd or cat_diff:
        sep = next((n for n in kg.concepts if n['kind'] == '규정' and any(
            c.get('관계') == '별도 규정 있음' for c in kg.claims.get(n['id'], []))), None)
        why = []
        if odd: why.append('2026 편성표와 학수번호가 다른 전공 과목: ' + ', '.join(odd))
        if cat_diff: why.append('성적표와 2026 편성표의 이수구분이 다른 과목: ' + ', '.join(cat_diff))
        unsure.append({'요건': '대체과목·예외 규정', '이유': '; '.join(why) + ' — 학점은 성적표의 이수구분대로 셈'
                       + ('. ' + sep['name'] + '(그 규정 문서는 자료에 없음)' if sep else ''), '근거': R.cites(sep['id']) if sep else []})
    named = [c['과목명'] for c in passed if c.get(grad_clean.BY_NAME)]   # [12-24 확인 성적표입력 3번] 조용히 채운 것으로 보이지 않게
    if named: unsure.append({'요건': grad_clean.BY_NAME, '이유': ', '.join(named) + ' — 2026 편성표에서 이름이 같은 과목으로 보고 셈. 그 과목으로 인정되는지는 확인하지 못함', '근거': []})
    if transcript.get(grad_clean.UNREAD):   # [12-24 성적표입력-5]
        unsure.append({'요건': grad_clean.UNREAD, '이유': ', '.join('%s(%s)' % (x.get('과목명'), x.get('까닭')) for x in transcript[grad_clean.UNREAD]) + ' — 학점·이수에 넣지 않음', '근거': []})
    if other:
        unsure.append({'요건': '이수구분을 알 수 없는 과목', '이유': ', '.join('%s(%s)' % (c['과목명'], c['이수구분']) for c in other)
                       + ' — 학점에 넣지 않음', '근거': []})
    if sc['확인하지 못한 전제']:
        unsure.append({'요건': '판정 전제', '이유': '글에서 확인하지 못한 것: ' + ', '.join(sc['확인하지 못한 전제'])
                       + ' — 컴퓨터공학과 단일전공(편입·전과·다전공 아님)으로 보고 판정함', '근거': []})

    short_rows = [r for r in rows if r['결과'] == '부족']
    open_rows = [r for r in rows if r['결과'] == '확인하지 못함']
    if short_rows:
        verdict = '부족한 요건 있음'
    elif open_rows or unsure:
        verdict = '확인한 요건은 모두 충족, 확인하지 못한 요건이 남아 졸업 가능 여부는 정하지 않음'
    else:
        verdict = '확인한 요건 모두 충족'
    left = [c for c in courses if c['상태'] != '취득']
    # [12-24 성적표계산-8] 모든 요건을 채우는 데 더 들어야 할 최소 학점 — 화면에만 쓴다. 졸업학점 부족(130까지의 차이)보다 클 수 있다: 구분·영역마다 채워야 할 몫이 따로 있음
    basic = {}
    for c in passed:
        if _cat(c['이수구분'])[1] == '기초교양':
            a = R.course_area.get(c['학수번호']) or R.area.get(_n(_sub(c['이수구분']) or '')); basic[a] = basic.get(a, 0) + c['학점']
    want = {a: R.value(R.credit_req(a)) for a in kg.targets(BASIC, '구성') if R.credit_req(a)}
    least = lambda p: min([n['attrs']['credits'] for code, n in kg.courses.items() if n['attrs'].get('credits') and (R.course_area.get(n['attrs'].get('code')) or R.course_area.get(code)) == p] or [0])
    b_short = sum(max(0, v - basic.get(a, 0)) for a, v in want.items())
    l_short = max(0, l_need - sub['균형교양'], sum(least(p) for p in parts if not per[p]))
    ge_more = max(0, R.value(ge_min) - ge_total, b_short + l_short)   # 기초 9 + 균형 12 + 잔여 13 = 교양 34라 앞 항이 잔여를 이미 셈
    major_more = max(0, R.value(major_id) - major, max(0, R.value(R.credit_req(REQ)) - sub['전공필수']) + (max(0, R.value(elect_sum) - sub['전공선택']) if elect_sum else 0))
    def more(free_short):
        after = min(cap, ge_total + ge_more) + major + major_more + free + free_short
        return _num(ge_more + major_more + free_short + max(0, total - after))
    over = max(0, min(cap, ge_total + ge_more) - R.value(ge_min)) + max(0, major + major_more - R.value(major_id))   # 더 들은 뒤에 넘치는 교양·전공(지금 넘긴 것만 빼면 앞으로 넘칠 몫이 빠져 크게 나옴)
    need_more = {'최소': more(max(0, need - free)), '넘긴 학점이 잔여학점에 들어간다면': more(max(0, need - free - over))}
    by_part = {'교양 학점': _num(ge_more), '기초교양 학점': _num(b_short), '균형교양 학점': _num(l_short), '전공 학점': _num(major_more), '졸업학점': need_more['최소']}   # [12-25 F199] 묶는 요건의 합계는 찼어도 그 안의 요건이 비면 더 들어야 하는 학점
    result.update({'모든 요건을 채우는 데 더 들어야 할 학점': need_more, '구분마다 더 들어야 하는 최소 학점': by_part, '결론': verdict, '요건별': rows, '확인하지 못한 요건': unsure,
                   '학점 합계': {'교양 이수': _num(ge_total), '교양 인정': _num(ge_count), '전공': _num(major), '자유선택': _num(free),
                              '인정 학점': _num(recognized), **{k: _num(v) for k, v in sub.items()},
                              **({'이수구분 불명': _num(sums['기타'])} if sums['기타'] else {})},
                   '학점에 넣지 않은 과목': [{'과목명': c['과목명'], '성적': c['성적'] or '없음', '이유': c['상태']} for c in left],
                   '다시 이수한 과목': sorted(N['C.' + k]['name'] if 'C.' + k in N else k for k in dup)})
    return result


def consistency(transcript, courses):
    """와글이 함께 보여 준 이수구분별 취득학점·총취득학점과, 읽은 과목 표에서 다시 센 값을 맞춰 본다(파서가 줄을 놓쳤는지)."""
    ws = transcript.get('wagle_summary') or {}
    got = {}
    for c in courses:
        if c['상태'] == '취득':
            k = _cat(c['이수구분'])[1]
            got[k] = got.get(k, 0) + c['학점']
    diff = {k: {'와글': v, '읽은 표': _num(got.get(k, 0))} for k, v in (ws.get('이수구분별 취득학점') or {}).items() if _num(got.get(k, 0)) != v}
    mine = _num(sum(c['학점'] for c in courses if c['상태'] == '취득'))
    total = ws.get('총취득학점')
    # [12-24 성적표입력-6] 학기별 신청학점 합: F·지금 듣는 과목이 빠진 것까지 드러난다(W를 신청에 넣는지는 화면마다 다를 수 있어 둘 다 견줌)
    asked = _num(sum(x.get('신청') or 0 for x in ws.get('학기별') or [])) if ws.get('학기별') else None
    terms = {x.get('학기') for x in ws.get('학기별') or []}   # [12-25] 요약 줄이 아직 없는 학기(이번 학기)의 과목은 견주지 않는다
    rows = [c for c in courses if c.get('학점') is not None and (None in terms or '%s-%s' % (c.get('년도'), c.get('학기')) in terms)]
    both = {_num(sum(c['학점'] for c in rows)), _num(sum(c['학점'] for c in rows if c['상태'] != '성적 확인 필요'))}
    return {'신청학점 합': None if asked is None else {'와글': asked, '읽은 표': max(both), '일치': asked in both},
            '이수구분별 일치': not diff, '다른 칸': diff, '와글 총취득학점': total, '읽은 표 합': mine,
            '총취득학점 일치': (total == mine) if total is not None else None,
            '학기 요약 줄 수': len(ws.get('학기별') or []), '학기 요약 취득 합': _num(sum(s['취득'] for s in ws.get('학기별') or [])),
            '읽지 못한 과목 줄': transcript.get('missed_lines', 0)}


def writer_rows(result):
    """작성 입력 '프로그램이 확정한 값'에 넣을 행(문장이 아니라 값). 근거 위치는 화면·기록용이라 뺀다."""
    if result.get('결론') == '판정하지 않음':
        sc = result['범위']
        return [{'확정한 것': COMPARED, '결론': '판정하지 않음', '이유': sc['판정하지 않는 이유'] or sc['확인하지 못한 전제'],
                 '판정 대상': '%d학번 컴퓨터공학과 단일전공' % sc['기준 학번']}]
    out = [{'확정한 것': COMPARED, '결론': result['결론'], '학점 합계': result['학점 합계']}]
    out += [{k: v for k, v in r.items() if k != '근거'} for r in result['요건별']]
    out += [{'확인하지 못한 요건': u['요건'], '이유': u['이유']} for u in result['확인하지 못한 요건']]
    if result.get('학점에 넣지 않은 과목'):
        out.append({'학점에 넣지 않은 과목': result['학점에 넣지 않은 과목']})
    return out


def notices(transcript, result):
    """[12-24 성적표입력-6·7·9·10] 화면 2단계에 보일 알림(학생이 확인할 것). 고칠 때마다 다시 만든다. [{'종류': '확인'|'알림', '글'}]"""
    out, chk, rows = [], result.get('읽기 확인') or {}, transcript.get('courses') or []
    say = lambda text, kind='확인': out.append({'종류': kind, '글': text})
    names = lambda xs: ', '.join(dict.fromkeys(xs)) if len(set(xs)) <= 6 else ', '.join(list(dict.fromkeys(xs))[:6]) + ' 등'
    if transcript.get('missed_lines'):
        text = transcript.get('missed_text') or []
        say('과목으로 읽지 못한 줄이 %d개 있습니다%s. 아래 표에 없는 과목은 \'과목 추가\'로 넣어 주세요.' % (transcript['missed_lines'], '(%s)' % ' / '.join(text) if text else ''))
    gap = ['%s 와글 %s학점, 읽은 표 %s학점' % (k, v['와글'], v['읽은 표']) for k, v in (chk.get('다른 칸') or {}).items()]
    if chk.get('총취득학점 일치') is False and not gap: gap.append('총취득학점 와글 %s학점, 읽은 표 %s학점' % (chk.get('와글 총취득학점'), chk.get('읽은 표 합')))
    if gap: say('와글 요약과 다릅니다: ' + ' · '.join(gap) + '. 빠지거나 다르게 읽힌 과목이 있는지 확인해 주세요.')
    ask = chk.get('신청학점 합')
    if ask and not ask['일치'] and not gap and ask['와글'] > ask['읽은 표']: say('학기별 신청학점 합이 와글은 %s학점, 읽은 표는 %s학점입니다. 지금 듣는 과목이나 F 과목이 빠졌는지 확인해 주세요.' % (ask['와글'], ask['읽은 표']))
    seen, twice, blocks = set(), [], []
    for c in rows:
        term = (c.get('년도'), str(c.get('학기') or ''))
        if term[0] and (not blocks or blocks[-1] != term): blocks.append(term)
        key = term + (grad_clean.code(c.get('학수번호')) or _n(c.get('과목명')),)
        if term[0] and key[2] and key in seen: twice.append(str(c.get('과목명')))
        seen.add(key)
    if twice: say('같은 학기에 같은 과목이 두 번 들어 있습니다: %s. 한 번 들은 것이면 하나를 지워 주세요.' % names(twice))
    again = [t for t in dict.fromkeys(blocks) if blocks.count(t) > 1]
    if again and not twice: say('같은 학기(%s)가 떨어져서 두 번 나옵니다. 다른 성적표가 함께 들어 있지 않은지 확인해 주세요.' % ', '.join('%s-%s' % t for t in again[:3]))
    had, undone = {}, []
    for c in rows:
        g, k = grad_clean.grade(c.get('성적')), grad_clean.code(c.get('학수번호')) or _n(c.get('과목명'))
        if g in PASS_GRADES: had[k] = True; undone = [x for x in undone if x[0] != k]
        elif g in FAIL_GRADES and had.get(k): undone.append((k, str(c.get('과목명'))))
    if undone: say('앞에서 취득한 과목을 다시 들은 성적이 F입니다: %s. 앞의 취득 성적으로 셈했습니다. 앞 학점이 그대로 인정되는지는 학과에 확인해 주세요.' % names([x[1] for x in undone]))
    odd = ["%s '%s'" % (c.get('과목명'), c.get('성적')) for c in rows if c.get('성적') and grad_clean.grade(c['성적']) not in PASS_GRADES | FAIL_GRADES and not GRADE.match(grad_clean.grade(c['성적']))]
    if odd: say('알아보지 못한 성적이 있어 학점에 넣지 않습니다: %s. 맞는 성적으로 고쳐 주세요.' % names(odd))
    lost = [str(c.get('과목명') or c.get('학수번호') or '(과목명 없음)') for c in rows
            if grad_clean.credits(c.get('학점')) is None and any(str(c.get(k) or '').strip() for k in ('과목명', '학수번호', '성적'))]
    if lost: say('학점이 비어 있어 셈에 넣지 않은 과목이 있습니다: %s. 학점을 적어 주세요.' % names(lost))
    now = [str(c.get('과목명')) for c in rows if not str(c.get('성적') or '').strip() and str(c.get('과목명') or '').strip()]
    if now: say('성적 칸이 빈 과목 %d개는 지금 듣는 과목으로 봅니다: %s.' % (len(now), names(now)), '알림')
    return out
