"""와글 성적표를 읽고 졸업 요건과 하나씩 대조한다(모델 없음).

    parse_transcript · parse_pdf    성적표 글·PDF → 과목 표
    judge                           과목 표 → 요건마다 충족·부족·확인하지 못함
    notices                         화면에서 학생이 확인할 것

기준값·과목 묶음·영역은 모두 지식그래프에서 읽는다(Rules). 이 파일에 학사 숫자나 과목 목록을 적지 않는다.
이름은 읽을 때 버리고 학번은 입학연도(앞 4자리)만 남긴다. 원문이 정하지 않은 요건은 '확인하지 못함'으로 두고,
그것이 남아 있으면 '졸업 가능'이라고 하지 않는다."""

import collections
import re
import unicodedata
from dataclasses import dataclass, field

from . import transcript_cleanup

CONTRACT = 'GRAD_JUDGE_V1'
COMPARED = '이수 내역과 졸업 요건 대조'
PASS_GRADES = {'A+', 'A0', 'A', 'B+', 'B0', 'B', 'C+', 'C0', 'C', 'D+', 'D0', 'D', 'P', 'S'}
FAIL_GRADES = {'F', 'U', 'NP', 'FA'}
REST_NOTE = '기준을 넘긴 교양·전공 학점을 넣어 셈함. 교육과정 자료에 직접 적혀 있지 않은 셈이라 학과에 확인 필요'

# 성적표 칸의 꼴
GRADE = re.compile(r'^(?:[A-D][+0]?|F|FA|P|NP|S|U|W|I|R)$')
CODE = re.compile(r'^[A-Z]{2,4}\d{3,5}$')
CODE_HEAD = re.compile(r'^([A-Z]{2,4}\d{3,5})(?:\s+(.+)|([가-힣].*))?$')
# 이수구분 글이 칸을 거의 채우면 PDF 글에서 학수번호와 한 줄로 붙는다('균형교양-디지털커뮤니케이션GEA8622')
CODE_MID = re.compile(r'^(.*[^A-Za-z0-9\s])\s*([A-Z]{2,4}\d{3,5})(?:\s+(.+)|([가-힣].*))?$')
CODE_ANY = re.compile(r'(?<![A-Z0-9])[A-Z]{2,4}\d{3,5}(?!\d)')
YEAR = re.compile(r'^(?:19|20)\d\d$')
TERM = re.compile(r'^(?:[12](?:학기)?|(?:하계|동계|여름|겨울)(?:계절)?(?:학기)?|계절(?:학기)?)$')
NUM = re.compile(r'^\d+(?:\.\d+)?$')
# 탭이 빈칸으로 바뀐 과목 줄: 년도 학기 이수구분 학수번호 과목명 학점 [설계학점] [성적]
SPACED = re.compile(
    r'^((?:19|20)\d\d)\s+(\S+)\s+(\S+)\s+([A-Z]{2,4}\d{3,5})\s+(.+?)\s+(\d+(?:\.\d+)?)(?:\s+(\d+(?:\.\d+)?))?(?:\s+([A-DFPSUWIRN][+0AP]?))?$'
)
# 학기 요약 줄('평점평균2 : 3.80' 꼴도)
SEM_LINE = re.compile(
    r'신청\s*/\s*취득학점\s*:\s*(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)(?:\s*평점평균\s*\d?\s*:\s*(\d+(?:\.\d+)?))?'
)
# 요약 줄이 어느 학기 것인지는 그 앞의 마지막 과목 행으로 안다
TERM_AT = re.compile(r'((?:19|20)\d{2})\s*[\t\n]\s*([^\t\n]{1,8}?)\s*(?=[\t\n])')
CATS = (
    '확대교양',
    '균형교양',
    '기초교양',
    '전공필수',
    '전공선택',
    '전공기초',
    '자유선택',
    '일반선택',
    '비교과',
    '교직',
)


def _n(s):
    """이름을 견줄 때 쓰는 꼴: 빈칸·가운뎃점·줄표·괄호·쉼표·빗금을 지운다."""
    # 가운뎃점은 글자가 여럿이다(NFKC가 'ㆍ'를 U+119E로 바꿈)
    return re.sub(r'[\s·ㆍ・.\-_(),/\u119e\u2022\u2027\u2219\u22c5]+', '', unicodedata.normalize('NFKC', str(s or '')))


def _num(v):
    """3.0은 3으로, 2.5는 그대로."""
    v = float(v)
    return int(v) if v == int(v) else v


# ── 1. 성적표 읽기: 탭으로 나뉜 글 ──


def _row(cells):
    """탭으로 나뉜 한 줄 → 과목 행(아니면 None). 칸: 년도 학기 이수구분 학수번호 과목명 학점 [설계학점] [성적]."""
    c = [x.strip() for x in cells]
    while c and c[-1] == '':
        c.pop()
    if len(c) < 6 or not YEAR.match(c[0]) or not TERM.match(c[1]) or not NUM.match(c[5]):
        return None
    code = c[3] if CODE.match(c[3]) else transcript_cleanup.code(c[3]) or c[3]
    # 학수번호가 비거나 꼴이 달라도 나머지 칸이 과목 행이면 버리지 않는다
    if not CODE.match(code) and not (c[4] and _n(c[2]).startswith(CATS)):
        return None
    rest = c[6:]
    design = rest[0] if rest and NUM.match(rest[0]) else ''
    return _course(c[0], c[1], c[2], code, c[4], c[5], design, _grade(rest))


def _course(year, term, category, code, name, credits, design, grade):
    return {
        '년도': int(year),
        '학기': term,
        '이수구분': category,
        '학수번호': code,
        '과목명': name,
        '학점': _num(credits),
        '설계학점': _num(design) if design else None,
        '성적': grade,
    }


def _grade(cells):
    """성적 칸: 아는 성적을 먼저, 없으면 W처럼 성적 꼴인 것, 그것도 없으면 적힌 글 그대로(빈칸으로 바꾸면 듣는 중으로 읽힌다)."""
    seen = [transcript_cleanup.grade(x) for x in cells if x and not NUM.match(x)]
    return (
        next((g for g in seen if g in PASS_GRADES or g in FAIL_GRADES), None)
        or next((g for g in seen if GRADE.match(g)), None)
        or (seen[-1] if seen else '')
    )


def _spaced(m):
    """탭이 빈칸으로 바뀐 한 줄. 숫자가 둘이면 학점·설계학점이다.
    설계학점이 학점보다 클 수는 없으므로 그때 앞 숫자는 과목명 끝의 번호('프로그래밍 1')다."""
    v = [m.group(k) or '' for k in range(1, 9)]
    if v[6] and float(v[6]) > float(v[5]):
        v[4:7] = ['%s %s' % (v[4], v[5]), v[6], '']
    return _row(v)


def _joined_row(lines, first, following):
    """칸 안에서 줄이 바뀐 과목 행: 다음 줄을 셋까지 이어 본다 → (과목 행, 다음에 읽을 줄 번호) 또는 (None, following)."""
    joined = first
    for k in range(following, min(following + 3, len(lines))):
        if not lines[k].strip() or re.match(r'^\s*(?:19|20)\d\d\t', lines[k]):
            break
        joined += lines[k]
        row = _row(joined.split('\t'))
        if row:
            return row, k + 1
    return None, following


def _tab_rows(lines):
    """탭으로 나뉜 줄들 → (과목, 읽지 못한 과목 줄의 글). 탭이 빈칸으로 바뀐 한 줄짜리 행도 읽는다."""
    out, missed, i = [], [], 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if '\t' not in line:
            m = SPACED.match(line.strip())
            row = _spaced(m) if m else None
            if row:
                out.append(row)
            elif m:
                missed.append(line)
            continue
        row = _row(line.split('\t'))
        starts_with_year = re.match(r'^\s*(?:19|20)\d\d\t', line)
        if row is None and starts_with_year:
            row, i = _joined_row(lines, line, i)
        if row:
            out.append(row)
        elif CODE_ANY.search(line) or (starts_with_year and any(_n(v).startswith(CATS) for v in line.split('\t'))):
            missed.append(line)
    return out, missed


# ── 1. 성적표 읽기: 칸마다 줄이 바뀐 글(PDF에서 뽑은 글 등) ──


def _terms(lines):
    """좁은 학기 칸이 두 줄로 잘렸거나('여름학'/'기') 이수구분과 한 줄로 붙은 것('하계계절전공선택')을 되돌린다.
    년도 줄 바로 뒤에서, 그대로는 학기로 읽히지 않을 때만."""
    out, k = [], 0
    while k < len(lines):
        out.append(lines[k])
        k += 1
        if not YEAR.match(out[-1]) or k >= len(lines) or TERM.match(lines[k]):
            continue
        # 한 줄 안에서 먼저 나눠 본다. 두 줄을 먼저 이으면 '학기+이수구분' 뒤의 '학수번호 과목명' 줄까지 붙는다
        for n in (1, 2):
            x = ''.join(lines[k : k + n])
            m = re.match(r'^(.+?)\s*((?:%s).*)$' % '|'.join(CATS), x)
            term = (m.group(1) if m else x).replace(' ', '')
            if TERM.match(term) and (m or len(lines[k]) > 1):
                out += [term] + ([m.group(2)] if m else [])
                k += n
                break
    return out


def _join_terms(lines):
    """두 줄로 잘린 학기 이름('하계계절학' + '기')을 한 칸으로. 앞 칸이 년도이고 이어 붙이면 학기 이름이 될 때만."""
    out = []
    for x in lines:
        if len(out) >= 2 and YEAR.match(out[-2]) and not TERM.match(out[-1]) and TERM.match(out[-1] + x):
            out[-1] += x
        else:
            out.append(x)
    return out


def _starts_row(cells, k):
    """k째 칸부터 과목 행이 시작하는가(년도 다음에 학기)."""
    return k + 1 < len(cells) and YEAR.match(cells[k]) and TERM.match(cells[k + 1])


def _looks_like_row(cells, k):
    """과목 행의 시작 꼴: 년도 + 짧은 글(학기 칸) + 가까이에 이수구분이나 학수번호."""
    return (
        bool(YEAR.match(cells[k]))
        and k + 2 < len(cells)
        and len(cells[k + 1]) <= 8
        and (_n(cells[k + 2]).startswith(CATS) or any(CODE_ANY.search(x) for x in cells[k + 2 : k + 6]))
    )


def _category_and_code(cells, j):
    """이수구분(긴 것은 두세 줄)과 학수번호 칸 → (이수구분 조각들, 학수번호 또는 None, 과목명의 첫 조각들, 학수번호가 있던 칸)."""
    category = []
    while j < len(cells):
        head = CODE_HEAD.match(cells[j])
        if head:
            first = head.group(2) or head.group(3)
            return category, head.group(1), [first] if first else [], j
        if len(category) >= 3:
            break
        glued = CODE_MID.match(cells[j])
        if glued:
            category.append(glued.group(1).strip())
            first = glued.group(3) or glued.group(4)
            return category, glued.group(2), [first] if first else [], j
        category.append(cells[j])
        j += 1
    return category, None, [], j


def _credits_and_grade(cells, j):
    """학점 / [설계학점] / [성적] → (학점, 설계학점, 성적, 다음 칸)."""
    credits, j = cells[j], j + 1
    design = grade = ''
    if j < len(cells) and NUM.match(cells[j]) and not _starts_row(cells, j):
        design, j = cells[j], j + 1
    if j < len(cells) and GRADE.match(transcript_cleanup.grade(cells[j])):
        grade, j = transcript_cleanup.grade(cells[j]), j + 1
    elif j < len(cells) and len(cells[j]) <= 10 and not NUM.match(cells[j]) and _starts_row(cells, j + 1):
        # 다음 과목 바로 앞의 짧은 글: 모르는 성적이면 적힌 그대로 남긴다
        grade, j = transcript_cleanup.grade(cells[j]), j + 1
    return credits, design, grade, j


def _rows_from_lines(lines):
    """칸마다 줄이 바뀐 글 → (과목, 읽지 못한 과목 줄의 글).
    칸: 년도 / 학기 / 이수구분(긴 것은 두 줄로 잘림) / '학수번호 과목명'(한 줄 또는 두 줄) / 학점 / [설계학점] / [성적]."""
    out, missed, i = [], [], 0
    cells = _join_terms(_terms(lines))
    while i + 4 < len(cells):
        category, code, name, j = [], None, [], i
        if _starts_row(cells, i):
            category, code, name, j = _category_and_code(cells, i + 2)
        if code is None or not category:
            if _looks_like_row(cells, i):
                missed.append(' '.join(cells[i : i + 6]))
            i += 1
            continue
        j += 1
        while j < len(cells) and not NUM.match(cells[j]) and len(name) < 3:
            name.append(cells[j])
            j += 1
        # 학점 자리에 다음 과목의 년도가 오면(과목명과 학점이 붙은 글) 거기서 멈추고 읽지 못한 줄로 알린다
        if j >= len(cells) or not name or not NUM.match(cells[j]) or _starts_row(cells, j):
            missed.append(' '.join(cells[i : min(i + 6, j)]))
            i = j if j < len(cells) and _starts_row(cells, j) else i + 1
            continue
        credits, design, grade, j = _credits_and_grade(cells, j)
        out.append(_course(cells[i], cells[i + 1], ''.join(category), code, ''.join(name), credits, design, grade))
        i = j
    return out, missed


# ── 1. 성적표 읽기: 글 전체 ──


def _read_courses(text, lines):
    """글에서 과목 행을 모두 읽는다 → (과목, 읽지 못한 줄, 읽은 방법)."""
    courses, missed = _tab_rows(text.split('\n'))
    how = 'tab_lines'
    if not courses:
        rows, unread = _rows_from_lines(lines)
        if rows or not missed:
            courses, missed, how = rows, unread, 'one_cell_per_line'
    if courses:
        # 글에 있는 학수번호가 과목으로도 '읽지 못한 줄'로도 남지 않았으면 버린 줄이 있다는 뜻이다(0학점 과목은 합계로 드러나지 않는다)
        left = collections.Counter(CODE_ANY.findall(text)) - collections.Counter(
            CODE_ANY.findall(' '.join([c['학수번호'] for c in courses] + missed))
        )
        missed += ['학수번호 ' + c for c in left.elements()]
    return courses, missed, how


def _student_heads(lines):
    """'단대 학과 학번 이름' 머리를 모두 찾는다 → (학번들, 첫 머리의 학과, 입학연도). 학번 전체는 이 파일 안에서만 견준다."""
    dept = admission = None
    heads = []
    for k, x in enumerate(lines):
        m = re.fullmatch(r'((?:19|20)\d{2})[\d*]{4,6}', x)
        if not m:
            continue
        # 학과와 학번 사이에 학년·학적 칸이 있는 꼴이면 한 칸 더 앞이 학과다
        between = k >= 2 and re.fullmatch(r'\d(?:학년)?|재학|휴학|졸업|주간?|야간?', lines[k - 1])
        b = k - 2 if between else k - 1
        name = re.sub(r'\s*\((?:주|야|주간|야간)\)$', '', lines[b]) if b >= 0 else ''
        if re.search(r'(?:학과|학부|전공)$', name):
            heads.append(x)
            if dept is None:
                dept, admission = name, int(m.group(1))
    return heads, dept, admission


def _wagle_summary(text):
    """와글이 함께 보여 준 합계(다시 계산하지 않은 값 그대로): 이수구분별·총취득학점, 학기 요약 줄."""
    by_category = {}
    for k, v in re.findall(r'(' + '|'.join(CATS) + r')\s+(\d+(?:\.\d+)?)(?=\s|$)', text):
        by_category.setdefault(k, _num(v))
    total = re.search(r'총취득학점\s+총평점평균\s+(\d+(?:\.\d+)?)(?:\s+(\d(?:\.\d+)?)(?=\s|$))?', text)
    terms = [(m.end(), m.group(1), m.group(2)) for m in TERM_AT.finditer(text) if TERM.match(m.group(2))]
    semesters = []
    for m in SEM_LINE.finditer(text):
        term = next((x for x in reversed(terms) if x[0] <= m.start()), None)
        semester = {'신청': _num(m.group(1)), '취득': _num(m.group(2))}
        if m.group(3) and term:
            semester.update({'학기': '%s-%s' % term[1:], '평점평균': m.group(3)})
        semesters.append(semester)
    summary = {
        '이수구분별 취득학점': by_category,
        '총취득학점': _num(total.group(1)) if total else None,
        '학기별': semesters,
    }
    if total and total.group(2):
        summary['총평점평균'] = total.group(2)
    return summary


def parse_transcript(text, source='WAGLE_TOTAL_RESULT_PASTE'):
    """와글 전체성적열람 글(복사한 글 또는 PDF에서 뽑은 글) → 과목 표·학과·입학연도·와글이 보여 준 합계.
    메뉴·식단 같은 앞뒤 잡글은 과목 행 꼴이 아니므로 버린다. 이름과 학번 전체는 돌려주지 않는다."""
    text = unicodedata.normalize('NFKC', str(text or '')).replace('\r', '').replace('\xa0', ' ')
    lines = [x.strip() for x in re.split(r'[\t\n]', text) if x.strip()]
    courses, missed, how = _read_courses(text, lines)
    heads, dept, admission = _student_heads(lines)
    totals = len(re.findall(r'총취득학점\s+총평점평균', text))
    # 성적표가 둘 이상 든 글은 읽지 않는다. 합쳐 읽으면 같은 과목이 두 번 세어지거나 다른 학생 것이 섞인다
    if len(heads) >= 2 or totals >= 2:
        return {
            'contract': 'GRAD_TRANSCRIPT_V1',
            'source': source,
            'read_as': how,
            'department': None,
            'admission_year': None,
            'courses': [],
            'missed_lines': 0,
            'wagle_summary': {},
            'input_problem': 'MULTIPLE_STUDENTS' if len(set(heads)) >= 2 else 'MULTIPLE_TRANSCRIPTS',
            'transcript_count': max(len(heads), totals),
        }
    return {
        'contract': 'GRAD_TRANSCRIPT_V1',
        'source': source,
        'read_as': how,
        'department': dept,
        'admission_year': admission,
        'courses': courses,
        'missed_lines': len(missed),
        'missed_text': [re.sub(r'\s+', ' ', x).strip()[:60] for x in missed[:5]],
        'wagle_summary': _wagle_summary(text),
    }


def parse_pdf(data):
    """'PDF로 저장'한 전체성적열람. 글자가 없는(사진·스캔) PDF나 열 수 없는 PDF는 읽지 않고 까닭(pdf_problem)을 알린다."""
    import pymupdf

    try:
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
        # 'Microsoft Print to PDF' 프린터는 글자를 선 그림으로 바꿔 저장한다. 화면은 같아 보여도 읽을 글자가 없다
        if not fonts and drawn and 'Microsoft' in producer:
            t['pdf_problem'] = 'PRINTER_OUTLINED'
        else:
            t['pdf_problem'] = 'NO_TEXT'
    return t


PDF_PROBLEM_TEXT = {
    'LOCKED': '이 PDF에는 암호가 걸려 있어 읽을 수 없습니다. 암호 없이 다시 저장해 주세요.',
    'BROKEN': '이 PDF 파일이 깨져 있어 열 수 없습니다. 다시 저장해 주세요.',
    'PRINTER_OUTLINED': (
        "이 PDF는 'Microsoft Print to PDF' 프린터로 저장되어 글자가 그림으로 바뀌어 있어 읽을 수 없습니다. "
        "인쇄 창의 '대상'을 'PDF로 저장'으로 바꿔 다시 저장해 주세요."
    ),
    'NO_TEXT': (
        "이 PDF에는 읽을 수 있는 글자가 없습니다(사진·스캔·그림으로 저장된 PDF). "
        "와글 전체성적열람의 '출력(본문)' → 대상 'PDF로 저장'으로 다시 저장하거나, 화면 글을 복사해 붙여 넣어 주세요."
    ),
}
INPUT_PROBLEM_TEXT = {  # 성적표가 둘 이상 든 입력은 합치지도, 첫 것만 고르지도 않는다
    'MULTIPLE_STUDENTS': (
        "넣은 글에 서로 다른 학생의 성적표가 함께 들어 있습니다. 와글 '전체 성적 열람'은 한 학생의 모든 학기가 한 화면(한 파일)에 나옵니다. "
        "본인 성적표 하나만 넣어 주세요."
    ),
    'MULTIPLE_TRANSCRIPTS': (
        "넣은 글에 성적표가 {n}번 들어 있습니다. 와글 '전체 성적 열람'은 모든 학기가 한 화면(한 파일)에 나옵니다. "
        "그 성적표 하나만 넣어 주세요."
    ),
}


def problem_text(transcript):
    """읽지 않은 입력의 안내 한 줄(PDF 글자 문제 또는 성적표가 둘 이상), 없으면 None."""
    if transcript.get('input_problem') in INPUT_PROBLEM_TEXT:
        return INPUT_PROBLEM_TEXT[transcript['input_problem']].format(n=transcript.get('transcript_count') or 2)
    return PDF_PROBLEM_TEXT.get(transcript.get('pdf_problem'))


# ── 1. 성적표 읽기: 졸업학점조회 글(선택) ──

JOLUP = {
    '적용년도': r'적용\s*(?:년도|연도)',
    '입학년도': r'입학\s*(?:년도|연도)',
    '일반/편입': r'일반\s*/\s*편입',
    '다전공': r'(?:다|복수)\s*전공',
    '전과여부': r'전과\s*여부',
}
JOLUP_OTHER = r'(?:단대|대학|학과|학부|전공|학번|성명|이름|학년|학적(?:\s*상태)?|주야|과정|이수\s*학기|교육\s*과정)'
_ANY_LABEL = '(?:' + '|'.join(list(JOLUP.values()) + [JOLUP_OTHER]) + ')'


def _jolup_key(cell):
    """이름표 칸이면 JOLUP의 어느 칸인지."""
    return next((k for k, p in JOLUP.items() if re.fullmatch(p + r'\s*[:：]?', cell)), None)


def _is_label(cell):
    return bool(re.fullmatch(_ANY_LABEL + r'\s*[:：]?', cell))


def _split_labels(cell):
    """한 칸에 '이름표 값 이름표 값'이 이어진 글을 칸으로 나눈다."""
    at = [m.start(1) for m in re.finditer(r'(?:^|\s)(' + _ANY_LABEL + r')(?=\s|[:：]|$)', cell)]
    if not at:
        return [cell.strip()]
    out = []
    if cell[: at[0]].strip():
        out.append(cell[: at[0]].strip())
    for i, k in enumerate(at):
        label = re.match(_ANY_LABEL + r'\s*[:：]?', cell[k:])
        value = cell[k + label.end() : at[i + 1] if i + 1 < len(at) else len(cell)].strip()
        out.append(label.group(0).strip())
        if value:
            out.append(value)
    return out


def _jolup_values(grid):
    """이름표와 값을 칸 단위로 짝짓는다. 값 자리에 다른 이름표가 오면 빈 칸이다.
    ① 이름표만 있는 줄의 다음 줄이 값인 표(같은 열) ② 이름표 오른쪽 칸 ③ 칸마다 줄이 바뀐 글은 다음 줄."""
    out = dict.fromkeys(JOLUP)

    def put(key, v):
        if key and (out[key] is None or (not out[key] and v)):
            out[key] = v

    for i, row in enumerate(grid):
        names = [x for x in row if x]
        below = grid[i + 1] if i + 1 < len(grid) else []
        if len(names) >= 2 and all(_is_label(x) for x in names) and below and not any(_is_label(x) for x in below):
            for c, x in enumerate(row):
                put(_jolup_key(x), below[c] if c < len(below) else '')
            continue
        for c, x in enumerate(row):
            if not _jolup_key(x):
                continue
            if c + 1 < len(row):
                v = row[c + 1]
            elif len(names) == 1 and len([y for y in below if y]) == 1:
                v = below[0]
            else:
                v = ''
            put(_jolup_key(x), '' if _is_label(v) else v)
    return out


def parse_jolup(text):
    """와글 졸업학점조회 글(선택) → 적용년도·입학년도·일반/편입·다전공·전과여부.
    이름표를 못 찾은 칸은 None, 이름표는 있으나 빈 칸은 ''. 메뉴 글('다전공신청')은 이름표가 아니다."""
    grid = []
    for line in unicodedata.normalize('NFKC', str(text or '')).replace('\r', '').split('\n'):
        cells = [part for cell in line.split('\t') for part in _split_labels(cell)]
        if any(cells):
            grid.append(cells)
    out = _jolup_values(grid)
    year = lambda v: int(re.search(r'(?:19|20)\d\d', v).group()) if v and re.search(r'(?:19|20)\d\d', v) else None
    kind = out['일반/편입']
    if kind and '편입' in kind:
        kind = '편입'
    elif kind and re.search('일반|신입', kind):
        kind = '일반'
    return {
        '적용년도': year(out['적용년도']),
        '입학년도': year(out['입학년도']),
        '일반/편입': kind,
        '다전공': out['다전공'],
        '전과여부': out['전과여부'],
    }


# ── 2. 그래프에서 기준 읽기 ──


class Rules:
    """판정 기준을 지식그래프에서 찾는다. 이름을 적어 두지 않고 관계('구성'·'요건'·'필수 이수'·'포함'·'속함'·
    '합계'·'대상 과목'·'면제'·'대안'·'선택 가능')와 역할을 따라간다."""

    def __init__(self, kg):
        self.kg, self.nodes = kg, kg.nodes
        self.area = {}  # 영역 이름(별칭도) → 영역
        for n in kg.concepts:
            if n['kind'] == '영역':
                for name in [n['name']] + list(n['attrs'].get('aliases') or []):
                    self.area.setdefault(_n(name), n['id'])
        self.course_area, self.course_by_code = {}, {}  # 학수번호 → 과목이 속한 영역 / 과목
        for c in kg.courses.values():
            code = c['attrs'].get('code')
            self.course_by_code.setdefault(code, c)
            for e in kg.out[c['id']]:
                if e['type'] == '속함':
                    self.course_area.setdefault(code, e['dst_node'])

    def a(self, name):
        """영역 이름 → 영역의 노드 번호."""
        return self.area[_n(name)]

    def credit_req(self, area_id):
        """영역의 학점 요건(단위 학점, '이상', 역할 없음). 여럿이면 그 영역만의 요건(다른 영역과 함께 걸린 잔여학점 요건 제외),
        그래도 여럿이면 전공유형에 '적용 전공유형'으로 걸린 것(전공 전체 요건 — 전공선택 합계 요건·최소전공 소계 요건과 구별)."""
        program = self.kg.by_role('program')
        found = [r for r in self.kg.targets(area_id, '요건') if self._is_credit_minimum(self.nodes[r]['attrs'])]
        own = [r for r in found if self.kg.sources(r, '요건') == [area_id]] or found
        applied = [r for r in own if program in self.kg.targets(r, '적용 전공유형')]
        return (applied or own or [None])[0]

    @staticmethod
    def _is_credit_minimum(attrs):
        return attrs.get('unit') == '학점' and attrs.get('op') == '이상' and not attrs.get('role')

    def sum_req(self, area_id, parts):
        """영역의 요건 가운데 parts를 더한 합계 요건."""
        for r in self.kg.targets(area_id, '요건'):
            if set(self.kg.sources(r, '합계')) == set(parts):
                return r
        return None

    def value(self, rid):
        return self.nodes[rid]['attrs'].get('value')

    def cites(self, nid):
        """그 노드 첫 '정함' 주장의 근거 위치(화면 표시용)."""
        for claim in self.kg.claims.get(nid, []):
            if claim.get('해결') == '원문이 정하지 않음':
                continue
            out = []
            for s in claim.get('근거') or []:
                if s[0] == 'PDF':
                    place = 'PDF %s쪽' % s[1]
                elif s[1] == s[2]:
                    place = '학사담당자 답 %s줄' % s[1]
                else:
                    place = '학사담당자 답 %s~%s줄' % (s[1], s[2])
                if place not in out:
                    out.append(place)
            return out
        return []

    def opens(self, nid, relation=None):
        """그 노드에 '원문이 정하지 않음'으로 적힌 것들(relation을 주면 그 관계만)."""
        out = []
        for claim in self.kg.claims.get(nid, []):
            if claim.get('해결') == '원문이 정하지 않음' and (relation is None or claim.get('관계') == relation):
                places = [
                    ('PDF %s쪽' % s[1]) if s[0] == 'PDF' else ('학사담당자 답 %s~%s줄' % (s[1], s[2]))
                    for s in claim.get('근거') or []
                ]
                out.append({'관계': claim.get('관계'), '세부': claim.get('세부'), '근거': places})
        return out

    def members(self, set_id):
        """과목 묶음에 든 과목들."""
        return [self.nodes[d] for d in self.kg.targets(set_id, '포함')]


def _cat(cat):
    """이수구분 글 → (큰 구분, 작은 구분). 와글 표의 '균형교양-인문예술' 꼴."""
    c = _n(cat)
    for g in ('기초교양', '균형교양', '확대교양'):
        if c.startswith(g):
            return '교양', g
    for g in ('전공필수', '전공선택', '전공기초'):
        if c.startswith(g):
            return '전공', g
    if c.startswith('자유선택'):
        return '자유선택', '자유선택'
    return '기타', str(cat)


def _sub(cat):
    """'균형교양-인문예술'의 '인문예술'. 줄표가 없으면 None."""
    parts = re.split(r'\s*-\s*', str(cat), maxsplit=1)
    return parts[1] if len(parts) == 2 else None


# ── 3. 판정 대상인가 ──

_NO = (
    '0',
    'X',
    'N',
    'NO',
    '부',
    '아님',
    '아니오',
    '아니요',
    '없음',
    '해당없음',
    '미해당',
    '비해당',
    '단일',
    '단일전공',
)
_YES = re.compile(r'전공|학과|학부|복수|연계|융합|이중|전과|^(?:Y|YES|O|예|여|유|있음|해당)$')


def scope(kg, transcript, jolup=None):
    """이 판정을 할 수 있는 학생인가: 자료 연도의 입학생, 컴퓨터공학과, 편입·전과·다전공 아님.
    대상이 아닌 까닭과, 글에서 확인하지 못해 전제로 두는 것을 나눠 적는다."""
    current = kg.nodes[kg.by_role('current_students')]['attrs']['admission_year']
    dept_name = '컴퓨터공학과'
    for v in kg.curriculum.values():  # 교육과정 등록부의 학과 이름(있으면)
        if isinstance(v, str) and v.endswith('학과'):
            dept_name = v
    reasons, premise = [], []
    typed = [str(x) for x in transcript.get('학생이 적은 칸') or []]  # 성적표에서 읽지 못해 화면에서 학생이 고른 칸
    dept = transcript.get('department')
    if dept and _n(dept) != _n(dept_name):
        reasons.append('학과가 %s가 아님' % dept_name)
    elif not dept:
        premise.append('학과')
    if '학과' in typed:
        premise.append('학과(성적표에서 읽지 못해 학생이 적음)')
    admission = transcript.get('admission_year') or (jolup or {}).get('입학년도')
    if admission is None:
        premise.append('학번(입학연도)')
        reasons.append('입학연도를 성적표에서 확인하지 못함')  # 대상이 아닌 것과 확인하지 못한 것을 나눔
    elif admission != current:
        reasons.append('%d학번 — 이 판정은 %d학번 교육과정 기준으로만 함' % (admission, current))
    if admission is not None and '입학연도' in typed:
        premise.append('입학연도(성적표에서 읽지 못해 학생이 적음)')
    if jolup:
        _check_jolup(transcript, jolup, current, reasons, premise)
    else:
        premise.append('편입·전과·다전공 여부')
    return {
        '판정 대상': not reasons and admission == current,
        '판정하지 않는 이유': reasons,
        '확인하지 못한 전제': premise,
        '기준 학번': current,
        '입학연도': admission,
    }


def _check_jolup(transcript, jolup, current, reasons, premise):
    """졸업학점조회의 칸으로 reasons·premise를 더한다. 알아본 값일 때만 대상에서 빼고, 읽지 못한 칸은 전제로 밝힌다."""
    if jolup.get('적용년도') and jolup['적용년도'] != current:
        reasons.append('적용 교육과정이 %d학년도' % jolup['적용년도'])
    if jolup.get('일반/편입') == '편입':
        reasons.append('편입생')
    elif jolup.get('일반/편입') != '일반':
        premise.append('편입 여부')
    if jolup.get('입학년도') and transcript.get('admission_year') and jolup['입학년도'] != transcript['admission_year']:
        premise.append(
            '입학연도(성적표 %d, 졸업학점조회 %d로 서로 다름)' % (transcript['admission_year'], jolup['입학년도'])
        )
    for key, why, name in (('전과여부', '전과생', '전과 여부'), ('다전공', '다전공', '다전공 여부')):
        raw = str(jolup.get(key) or '').strip()
        v = _n(raw).upper()
        if v in _NO or (raw and not v):
            continue  # '-'만 적힌 칸은 없다는 표시
        if v and _YES.search(v):
            reasons.append(why)
        else:
            premise.append(name + (' (졸업학점조회에 적힌 글: %s)' % raw[:20] if raw else ''))


def view(t):
    """대화 상태의 성적표에서 판정이 쓰는 칸만. 읽지 못한 과목·학생이 적은 칸은 있을 때만 넣는다."""
    out = {
        'department': t.get('department'),
        'admission_year': t.get('admission_year'),
        'courses': [c for c in t.get('courses') or [] if isinstance(c, dict)],
        'wagle_summary': t.get('wagle_summary') or {},
    }
    out.update({k: t[k] for k in (transcript_cleanup.UNREAD, '학생이 적은 칸') if isinstance(t.get(k), list) and t[k]})
    return out


# ── 4. 이수 내역 셈 ──


@dataclass
class Tally:
    """성적표의 과목을 센 결과. 학점은 성적표에 적힌 이수구분대로 센다."""

    courses: list  # 성적표의 모든 행(칸 '상태'를 더함)
    passed: list  # 학점에 넣는 과목(같은 학수번호는 하나만)
    codes: set  # 취득한 학수번호
    retaken: set  # 다시 이수한 학수번호
    credits: dict = field(default_factory=lambda: {'교양': 0, '전공': 0, '자유선택': 0, '기타': 0})
    by_category: dict = field(
        default_factory=lambda: {k: 0 for k in ('기초교양', '균형교양', '확대교양', '전공필수', '전공선택', '전공기초')}
    )
    unknown: list = field(default_factory=list)  # 이수구분을 알 수 없는 과목
    differs: list = field(default_factory=list)  # 성적표와 편성표의 이수구분이 다른 과목(글)


def _state(course):
    grade = (course.get('성적') or '').upper()
    if grade in PASS_GRADES:
        return '취득'
    if grade in FAIL_GRADES:
        return '미취득'
    return '성적 확인 필요' if grade else '성적 없음'


def _tally(rules, courses):
    """과목 표 → 이수구분마다의 학점."""
    # 같은 학수번호를 다시 이수했으면 마지막 취득 하나만 학점에 넣는다(재수강 시 기이수 과목 삭제, 중복 계산 없음)
    keep, retaken = {}, set()
    for c in courses:
        if c['상태'] != '취득':
            continue
        if c['학수번호'] in keep and c['학점']:
            retaken.add(c['학수번호'])  # 0학점 과목(심층상담처럼 여러 번 듣는 것)은 재수강으로 보지 않음
        keep[c['학수번호']] = c
    tally = Tally(courses, list(keep.values()), set(keep), retaken)
    for c in tally.passed:
        big, small = _cat(c['이수구분'])
        tally.credits[big] += c['학점']
        if small in tally.by_category:
            tally.by_category[small] += c['학점']
        if big == '기타':
            tally.unknown.append(c)
            continue
        listed = _listed_course(rules, c)
        printed = listed and listed['attrs'].get('classification')
        if printed and _n(printed) != _n(small):
            tally.differs.append('%s(성적표 %s, 2026 편성표 %s)' % (c['과목명'], small, printed))
    return tally


def _listed_course(rules, course):
    """성적표의 과목에 해당하는 편성표 과목. 원문 안에서 번호가 겹친 과목(GEA8617)은 이름으로 가린다."""
    listed = rules.course_by_code.get(course['학수번호'])
    if not listed or _n(listed['name']) == _n(course['과목명']):
        return listed
    for other in rules.kg.courses.values():
        if _n(other['name']) == _n(course['과목명']) and other['attrs'].get('code') == course['학수번호']:
            return other
    return listed


# ── 5. 요건별 판정 ──


class Judgment:
    """성적표 하나를 요건과 하나씩 대조한다. check_로 시작하는 메서드마다 요건 한 묶음을 보고 rows에 결과를 더한다."""

    def __init__(self, rules, tally):
        self.rules, self.kg, self.nodes, self.tally = rules, rules.kg, rules.nodes, tally
        self.rows = []

        # 영역
        self.general, self.basic, self.balanced = rules.a('교양'), rules.a('기초교양'), rules.a('균형교양')
        self.major, self.required = rules.a('전공'), rules.a('전공필수')
        self.balanced_areas = self.kg.targets(self.balanced, '구성')

        # 요건
        self.total_req = self.kg.targets(self.kg.by_role('program'), '요건')[0]
        self.cap_req = self.kg.by_role('credit_cap')
        self.general_req = rules.credit_req(self.general)
        self.basic_req = rules.credit_req(self.basic)
        self.balanced_req = rules.credit_req(self.balanced)
        self.major_req = rules.credit_req(self.major)
        self.required_req = rules.credit_req(self.required)
        self.elective_req = rules.sum_req(  # 전공선택 = 최소전공 + 심화전공
            self.major, [rules.credit_req(rules.a('최소전공 전공선택')), rules.credit_req(rules.a('심화전공 전공선택'))]
        )
        self.rest_req = rules.credit_req(rules.a('졸업 잔여학점'))

        # 학생의 학점
        self.cap = rules.value(self.cap_req)  # 졸업학점에 넣는 교양의 상한
        self.general_taken = tally.credits['교양']
        self.general_counted = min(self.general_taken, self.cap)
        self.major_taken, self.free_taken = tally.credits['전공'], tally.credits['자유선택']
        self.recognized = self.general_counted + self.major_taken + self.free_taken

    def run(self):
        """졸업요건 표의 차례대로 모두 본다."""
        self.check_total_credits()
        self.check_general_credits()
        self.check_basic_general()
        self.check_balanced_general()
        self.check_general_rest()
        self.check_major_credits()
        self.check_required_courses()
        self.check_elective_credits()
        self.check_graduation_rest()

    # 결과 한 줄
    def add(self, name, requirement, standard, student, met, short=None, note=None, **missing):
        """met: True 충족, False 부족, None 확인하지 못함. short: 모자란 학점. missing: '빠진_과목'·'빠진_영역'."""
        row = {
            '요건': name,
            '기준': standard,
            '학생': student,
            '결과': '충족' if met is True else '부족' if met is False else '확인하지 못함',
        }
        if short:
            row['부족'] = _num(short)
        if note:
            row['설명'] = note
        row.update({k.replace('_', ' '): v for k, v in missing.items() if v})
        row['근거'] = self.rules.cites(requirement) if requirement else []
        self.rows.append(row)

    def add_credits(self, name, requirement, taken):
        """'몇 학점 이상'만 보는 요건."""
        need = self.rules.value(requirement)
        self.add(
            name,
            requirement,
            '%s학점 이상' % need,
            '%s학점' % _num(taken),
            taken >= need,
            short=max(0, need - taken),
        )

    # 요건
    def check_total_credits(self):
        """졸업학점: 교양(상한까지) + 전공 + 자유선택."""
        need = self.rules.value(self.total_req)
        unknown = self.tally.credits['기타']
        self.add(
            '졸업학점',
            self.total_req,
            '%s학점 이상' % need,
            '%s학점' % _num(self.recognized),
            self.recognized >= need,
            short=max(0, need - self.recognized),
            note='인정 학점 = 교양 %s(%s학점까지 인정) + 전공 %s + 자유선택 %s'
            % (_num(self.general_counted), self.cap, _num(self.major_taken), _num(self.free_taken))
            + ('. 이수구분을 알 수 없는 %s학점은 넣지 않음' % _num(unknown) if unknown else ''),
        )

    def check_general_credits(self):
        """교양 학점. 인정 상한을 넘겨 들었으면 상한도 한 줄 적는다."""
        self.add_credits('교양 학점', self.general_req, self.general_taken)
        over = max(0, self.general_taken - self.cap)
        if over:
            self.add(
                '교양 인정 상한',
                self.cap_req,
                '%s학점까지 졸업학점에 인정' % self.cap,
                '%s학점 이수' % _num(self.general_taken),
                True,
                note='넘은 %s학점은 졸업학점·잔여학점에 넣지 않음(총 취득학점에는 남음). 교양을 더 들어도 졸업학점·졸업 잔여학점은 늘지 않음'
                % _num(over),
            )

    def check_basic_general(self):
        """기초교양: 학점, 그리고 구성 영역마다 정해진 과목(모두 또는 택1)."""
        self.add_credits('기초교양 학점', self.basic_req, self.tally.by_category['기초교양'])
        for area in self.kg.targets(self.basic, '구성'):
            course_sets = self.kg.targets(area, '필수 이수')
            if not course_sets:
                continue
            if self.nodes[course_sets[0]]['attrs'].get('choose') == '모두':
                self._check_all_of(area, course_sets[0])
            else:
                self._check_one_of(area, course_sets[0])

    def _check_all_of(self, area, course_set):
        """묶음의 과목을 모두 들어야 하는 영역."""
        members = self.rules.members(course_set)
        missing = [m['name'] for m in members if m['attrs']['code'] not in self.tally.codes]
        self.add(
            self.nodes[area]['name'],
            self.rules.credit_req(area),
            ', '.join(m['name'] for m in members) + ' 이수',
            '이수' if not missing else '이수 기록 없음',
            not missing,
            빠진_과목=missing,
        )

    def _check_one_of(self, area, course_set):
        """묶음에서 한 과목을 들으면 되는 영역. 조건부 과목만 들었으면 '확인하지 못함'."""
        members = self.rules.members(course_set)
        name, requirement = self.nodes[area]['name'], self.rules.credit_req(area)
        standard = ', '.join(m['name'] for m in members) + ' 가운데 1과목'
        taken = [m['name'] for m in members if m['attrs']['code'] in self.tally.codes]
        if taken:
            self.add(name, requirement, standard, ', '.join(taken) + ' 이수', True)
            return
        conditional = self._conditional_courses(course_set)
        if conditional:
            self.add(
                name,
                requirement,
                standard,
                ', '.join(course for course, _ in conditional) + ' 이수',
                None,
                note='이 과목으로 이 영역을 채우는지는 원문이 정하지 않음: ' + '; '.join(why for _, why in conditional),
            )
            return
        exempt = [self.nodes[e['src_node']]['name'] for e in self.kg.inn[course_set] if e['type'] == '면제']
        self.add(
            name,
            requirement,
            standard,
            '이수 기록 없음',
            False,
            note=('면제 규정: ' + exempt[0]) if exempt else None,
        )

    def _conditional_courses(self, course_set):
        """들은 과목 가운데 조건부 과목(계열·유학생 대상 표시) [(과목명, 정하지 못하는 까닭)].
        묶음과 '대안'·'세부 규정'으로 이어진 규정의 '선택 가능' 과목이다."""
        out = []
        for rule in self.kg.sources(course_set, '대안') + self.kg.targets(course_set, '세부 규정'):
            for course in self.kg.targets(rule, '선택 가능'):
                if self.nodes[course]['attrs'].get('code') not in self.tally.codes:
                    continue
                name = self.nodes[course]['name']
                undecided = self.rules.opens(rule)
                mark = self._printed_mark(rule, name)  # 원문 목록에 있는 과목임을 함께 알린다
                why = undecided[0]['세부'] if undecided else self.nodes[rule]['name']
                out.append((name, ('이 과목은 %s이라 목록에 있음. 그런데 ' % mark if mark else '') + why))
        return out

    def _printed_mark(self, rule, course_name):
        """규정의 '선택 대상' 주장에서 그 과목에 붙은 표시."""
        for claim in self.kg.claims.get(rule, []):
            if claim.get('관계') == '선택 대상' and course_name in (claim.get('값') or []):
                return claim['세부']
        return None

    def check_balanced_general(self):
        """균형교양: 학점, 그리고 구성 영역마다 정해진 과목 수(한 과목은 한 영역만)."""
        self.add_credits('균형교양 학점', self.balanced_req, self.tally.by_category['균형교양'])
        areas = self.balanced_areas
        by_area, lost = self.balanced_by_area()
        requirement = next(
            r for r in self.kg.targets(self.balanced, '요건') if self.nodes[r]['attrs'].get('op') == '영역별 이상'
        )
        missing = [self.nodes[a]['name'] for a in areas if not by_area[a]]
        self.add(
            '균형교양 영역',
            requirement,
            '%d개 영역에서 영역별 %s과목 이상' % (len(areas), self.rules.value(requirement)),
            ', '.join('%s %d과목' % (self.nodes[a]['name'], len(by_area[a])) for a in areas),
            not missing,
            빠진_영역=missing,
            note=('영역을 알 수 없는 과목: ' + ', '.join(lost)) if lost else None,
        )

    def balanced_by_area(self):
        """들은 균형교양 과목 → ({영역: 과목명들}, 영역을 알 수 없는 과목명들). 편성표의 영역이 먼저, 없으면 성적표에 적힌 영역."""
        by_area, lost = {a: [] for a in self.balanced_areas}, []
        for c in self.tally.passed:
            if _cat(c['이수구분'])[1] != '균형교양':
                continue
            area = self.rules.course_area.get(c['학수번호'])
            if area not in by_area:
                area = self.rules.area.get(_n(_sub(c['이수구분']) or ''))
            (by_area[area] if area in by_area else lost).append(c['과목명'])
        return by_area, lost

    def check_general_rest(self):
        """교양 잔여학점: 인정 교양학점에서 기초·균형교양 기준만큼을 뺀 나머지(기초·균형·확대교양 모두 채울 수 있음)."""
        requirement = self.rules.credit_req(self.rules.a('교양 잔여학점(선택)'))
        basic, balanced = self.tally.by_category['기초교양'], self.tally.by_category['균형교양']
        basic_need, balanced_need = self.rules.value(self.basic_req), self.rules.value(self.balanced_req)
        rest = max(0, self.general_counted - min(basic, basic_need) - min(balanced, balanced_need))
        if basic >= basic_need and balanced >= balanced_need:
            note = (
                '인정 교양학점에서 기초교양 %s·균형교양 %s학점 몫을 뺀 나머지(기초·균형·확대교양 모두 채울 수 있음)'
                % (basic_need, balanced_need)
            )
        else:  # 아직 다 듣지 않았으면 실제로 뺀 값을 적는다
            note = '인정 교양학점 %s에서 이수한 기초교양 %s학점과 균형교양 %s학점을 뺀 나머지(기초교양은 %s, 균형교양은 %s학점까지만 뺌. 기초·균형·확대교양 모두 채울 수 있음)' % (
                _num(self.general_counted),
                _num(min(basic, basic_need)),
                _num(min(balanced, balanced_need)),
                basic_need,
                balanced_need,
            )
        need = self.rules.value(requirement)
        self.add(
            '교양 잔여학점',
            requirement,
            '%s학점 이상' % need,
            '%s학점' % _num(rest),
            rest >= need,
            short=max(0, need - rest),
            note=note,
        )

    def check_major_credits(self):
        """전공 전체 학점과 전공필수 학점."""
        self.add_credits('전공 학점', self.major_req, self.major_taken)
        self.add_credits('전공필수 학점', self.required_req, self.tally.by_category['전공필수'])

    def check_required_courses(self):
        """전공필수 과목을 모두 들었는가. 여러 번 들어야 하는 과목(심층상담)은 횟수로 본다."""
        course_set = self.kg.targets(self.required, '필수 이수')[0]
        members = self.rules.members(course_set)
        times = collections.Counter(c['학수번호'] for c in self.tally.courses if c['상태'] == '취득')
        missing, notes = [], []
        for m in members:
            code = m['attrs']['code']
            need = self._times_needed(m)
            if need:
                notes.append('%s 이수 %d회(%s회 이상)' % (m['name'], times[code], need))
            if times[code] < (need or 1):
                missing.append(m['name'])
        self.add(
            '전공필수 과목',
            course_set,
            '%d과목 모두 이수(%s)' % (len(members), ', '.join(m['name'] for m in members)),
            '%d과목 이수' % (len(members) - len(missing)),
            not missing,
            빠진_과목=missing,
            note='; '.join(notes) or None,
        )

    def _times_needed(self, course):
        """이 과목을 몇 번 들어야 한다는 규정이 있으면 그 횟수."""
        for rule in self.kg.sources(course['id'], '대상 과목'):
            if self.nodes[rule]['attrs'].get('min_count'):
                return self.nodes[rule]['attrs']['min_count']
        return None

    def check_elective_credits(self):
        """전공선택 학점(최소전공과 심화전공을 더한 기준)."""
        if self.elective_req:
            self.add_credits('전공선택 학점', self.elective_req, self.tally.by_category['전공선택'])

    def check_graduation_rest(self):
        """졸업 잔여학점: 자유선택과, 기준을 넘겨 들은 교양(인정 상한까지)·전공 학점으로 채운다.
        넘긴 학점을 넣는 셈은 자료에 직접 적혀 있지 않으므로, 그것으로 채웠을 때는 REST_NOTE를 붙인다."""
        need, free = self.rules.value(self.rest_req), self.free_taken
        general_extra = max(0, self.general_counted - self.rules.value(self.general_req))
        major_extra = max(0, self.major_taken - self.rules.value(self.major_req))
        filled = free + general_extra + major_extra
        if free >= need or not general_extra + major_extra:
            self.add(
                '졸업 잔여학점',
                self.rest_req,
                '%s학점 이상(자유선택 교과목)' % need,
                '자유선택 %s학점' % _num(free),
                free >= need,
                short=max(0, need - free),
            )
            return
        parts = (('자유선택', free), ('기준을 넘긴 교양', general_extra), ('기준을 넘긴 전공', major_extra))
        self.add(
            '졸업 잔여학점',
            self.rest_req,
            '%s학점 이상(자유선택과, 기준을 넘긴 교양·전공)' % need,
            '%s학점(%s)' % (_num(filled), ' + '.join('%s %s' % (k, _num(v)) for k, v in parts if v)),
            filled >= need,
            short=max(0, need - filled),
            note=REST_NOTE,
        )

    # 더 들어야 할 학점
    def still_needed(self):
        """모든 요건을 채우는 데 더 들어야 할 최소 학점을 구분마다 → (구분별 학점, 넘긴 학점으로 채운 잔여학점).

        졸업학점 부족(기준까지의 차이)보다 클 수 있다. 구분·영역마다 채워야 할 몫이 따로 있어서, 합계는 찼어도
        그 안의 요건이 비면 더 들어야 한다."""
        value, category = self.rules.value, self.tally.by_category
        basic = self._basic_needed()
        balanced = max(0, value(self.balanced_req) - category['균형교양'], self._empty_areas_needed())
        general = max(0, value(self.general_req) - self.general_taken, basic + balanced)
        major_parts = max(0, value(self.required_req) - category['전공필수'])
        if self.elective_req:
            major_parts += max(0, value(self.elective_req) - category['전공선택'])
        major = max(0, value(self.major_req) - self.major_taken, major_parts)

        # 더 들은 뒤에 기준을 넘는 교양·전공은 졸업 잔여학점을 채운다
        general_after = min(self.cap, self.general_taken + general)
        major_after = self.major_taken + major
        over = max(0, general_after - value(self.general_req)) + max(0, major_after - value(self.major_req))
        rest_short = max(0, value(self.rest_req) - self.free_taken)
        rest = max(0, value(self.rest_req) - self.free_taken - over)
        total_after = general_after + self.major_taken + major + self.free_taken + rest
        by_part = {
            '교양 학점': _num(general),
            '기초교양 학점': _num(basic),
            '균형교양 학점': _num(balanced),
            '전공 학점': _num(major),
            '졸업 잔여학점': _num(rest),
            '졸업학점': _num(general + major + rest + max(0, value(self.total_req) - total_after)),
        }
        return by_part, min(over, rest_short)

    def _basic_needed(self):
        """기초교양 영역마다 모자란 학점의 합."""
        rules, taken = self.rules, {}
        for c in self.tally.passed:
            if _cat(c['이수구분'])[1] == '기초교양':
                area = rules.course_area.get(c['학수번호']) or rules.area.get(_n(_sub(c['이수구분']) or ''))
                taken[area] = taken.get(area, 0) + c['학점']
        need = {a: rules.credit_req(a) for a in self.kg.targets(self.basic, '구성')}
        return sum(max(0, rules.value(r) - taken.get(a, 0)) for a, r in need.items() if r)

    def _empty_areas_needed(self):
        """아직 듣지 않은 균형교양 영역마다 가장 작은 과목 하나씩의 학점."""
        by_area, _ = self.balanced_by_area()
        return sum(self._smallest_course(a) for a in self.balanced_areas if not by_area[a])

    def _smallest_course(self, area):
        course_area = self.rules.course_area
        credits = [
            n['attrs']['credits']
            for code, n in self.kg.courses.items()
            if n['attrs'].get('credits') and (course_area.get(n['attrs'].get('code')) or course_area.get(code)) == area
        ]
        return min(credits or [0])


# ── 6. 확인하지 못한 요건 ──


def _unconfirmed(judgment, transcript, premise):
    """이 자료와 성적표로는 충족 여부를 정할 수 없는 것 [{요건, 이유, 근거}]."""
    rules, tally = judgment.rules, judgment.tally
    out = []
    # 졸업학점 요건에 '원문이 정하지 않음'으로 적힌 이수 의무(졸업인증·평점 기준 등)
    for o in rules.opens(judgment.total_req, '이수 의무') + rules.opens(judgment.total_req, '최소 재학 학기'):
        out.append({'요건': o['세부'] or o['관계'], '이유': '원문·학사담당자 답이 정하지 않음', '근거': o['근거']})
    out += _substitute_courses(rules, tally)

    def add(name, why):
        out.append({'요건': name, '이유': why, '근거': []})

    by_name = [c['과목명'] for c in tally.passed if c.get(transcript_cleanup.BY_NAME)]
    if by_name:  # 학수번호를 조용히 채운 것으로 보이지 않게 밝힌다
        add(
            transcript_cleanup.BY_NAME,
            ', '.join(by_name)
            + ' — 2026 편성표에서 이름이 같은 과목으로 보고 셈. 그 과목으로 인정되는지는 확인하지 못함',
        )
    unread = transcript.get(transcript_cleanup.UNREAD)
    if unread:
        add(
            transcript_cleanup.UNREAD,
            ', '.join('%s(%s)' % (x.get('과목명'), x.get('까닭')) for x in unread) + ' — 학점·이수에 넣지 않음',
        )
    if tally.unknown:
        add(
            '이수구분을 알 수 없는 과목',
            ', '.join('%s(%s)' % (c['과목명'], c['이수구분']) for c in tally.unknown) + ' — 학점에 넣지 않음',
        )
    if premise:
        add(
            '판정 전제',
            '글에서 확인하지 못한 것: '
            + ', '.join(premise)
            + ' — 컴퓨터공학과 단일전공(편입·전과·다전공 아님)으로 보고 판정함',
        )
    return out


def _substitute_courses(rules, tally):
    """편성표에 없는 학수번호의 전공 과목, 편성표와 이수구분이 다른 과목이 있으면 대체과목·예외 규정을 확인하지 못했다고 적는다."""
    kg, not_listed = rules.kg, []
    for c in tally.passed:
        if _cat(c['이수구분'])[0] == '전공' and c['학수번호'] not in rules.course_by_code:
            same = [m['attrs']['code'] for m in kg.courses.values() if _n(m['name']) == _n(c['과목명'])]
            place = ', 2026 편성표는 ' + same[0] if same else ', 2026 전공 편성표에 없음'
            not_listed.append('%s(%s%s)' % (c['과목명'], c['학수번호'], place))
    if not not_listed and not tally.differs:
        return []
    why = []
    if not_listed:
        why.append('2026 편성표와 학수번호가 다른 전공 과목: ' + ', '.join(not_listed))
    if tally.differs:
        why.append('성적표와 2026 편성표의 이수구분이 다른 과목: ' + ', '.join(tally.differs))
    separate = _separate_rule(kg)
    return [
        {
            '요건': '대체과목·예외 규정',
            '이유': '; '.join(why)
            + ' — 학점은 성적표의 이수구분대로 셈'
            + ('. ' + separate['name'] + '(그 규정 문서는 자료에 없음)' if separate else ''),
            '근거': rules.cites(separate['id']) if separate else [],
        }
    ]


def _separate_rule(kg):
    """'별도 규정 있음'이라고만 적힌 규정."""
    for n in kg.concepts:
        if n['kind'] == '규정' and any(c.get('관계') == '별도 규정 있음' for c in kg.claims.get(n['id'], [])):
            return n
    return None


# ── 7. 판정 ──

BASE_KG = None  # 서비스가 기본 그래프로 채운다. 판정 기준은 관리자가 더한 PDF를 보지 않는다


def judge(kg, transcript, jolup=None):
    """성적표 → 요건별 판정. 대상이 아닌 학생이면 결론이 '판정하지 않음'이고 요건별 칸이 없다."""
    kg = BASE_KG or kg
    rules = Rules(kg)
    target = scope(kg, transcript, jolup)
    transcript = transcript_cleanup.transcript(kg, transcript)  # 이미 다듬은 것이면 그대로
    courses = [dict(c, 상태=_state(c)) for c in transcript['courses']]
    result = {
        'contract': CONTRACT,
        '범위': target,
        '읽은 과목 수': len(courses),
        '읽기 확인': consistency(transcript, courses),
    }
    if not target['판정 대상']:
        result['결론'] = '판정하지 않음'
        return result
    tally = _tally(rules, courses)
    judgment = Judgment(rules, tally)
    judgment.run()
    unconfirmed = _unconfirmed(judgment, transcript, target['확인하지 못한 전제'])
    needed, filled = judgment.still_needed()
    if filled:
        result['넘긴 학점으로 채운 잔여학점'] = _num(filled)
    retaken_names = [kg.nodes['C.' + k]['name'] if 'C.' + k in kg.nodes else k for k in tally.retaken]
    result.update(
        {
            '모든 요건을 채우는 데 더 들어야 할 학점': {'최소': needed['졸업학점']},
            '구분마다 더 들어야 하는 최소 학점': needed,
            '결론': _verdict(judgment.rows, unconfirmed),
            '요건별': judgment.rows,
            '확인하지 못한 요건': unconfirmed,
            '학점 합계': _credit_totals(judgment),
            '학점에 넣지 않은 과목': [
                {'과목명': c['과목명'], '성적': c['성적'] or '없음', '이유': c['상태']}
                for c in courses
                if c['상태'] != '취득'
            ],
            '다시 이수한 과목': sorted(retaken_names),
        }
    )
    return result


def _verdict(rows, unconfirmed):
    results = {r['결과'] for r in rows}
    if '부족' in results:
        return '부족한 요건 있음'
    if '확인하지 못함' in results or unconfirmed:
        return '확인한 요건은 모두 충족, 확인하지 못한 요건이 남아 졸업 가능 여부는 정하지 않음'
    return '확인한 요건 모두 충족'


def _credit_totals(judgment):
    tally = judgment.tally
    totals = {
        '교양 이수': _num(judgment.general_taken),
        '교양 인정': _num(judgment.general_counted),
        '전공': _num(judgment.major_taken),
        '자유선택': _num(judgment.free_taken),
        '인정 학점': _num(judgment.recognized),
        **{k: _num(v) for k, v in tally.by_category.items()},
    }
    if tally.credits['기타']:
        totals['이수구분 불명'] = _num(tally.credits['기타'])
    return totals


# ── 8. 읽은 표가 와글의 합계와 맞는가 ──


def consistency(transcript, courses):
    """와글이 함께 보여 준 합계와, 읽은 과목 표에서 다시 센 값을 맞춰 본다(읽을 때 줄을 놓쳤는지)."""
    summary = transcript.get('wagle_summary') or {}
    semesters = summary.get('학기별') or []
    read = {}
    for c in courses:
        if c['상태'] == '취득':
            category = _cat(c['이수구분'])[1]
            read[category] = read.get(category, 0) + c['학점']
    differs = {
        k: {'와글': v, '읽은 표': _num(read.get(k, 0))}
        for k, v in (summary.get('이수구분별 취득학점') or {}).items()
        if _num(read.get(k, 0)) != v
    }
    read_total = _num(sum(c['학점'] for c in courses if c['상태'] == '취득'))
    wagle_total = summary.get('총취득학점')
    return {
        '신청학점 합': _applied_credits(semesters, courses),
        '이수구분별 일치': not differs,
        '다른 칸': differs,
        '와글 총취득학점': wagle_total,
        '읽은 표 합': read_total,
        '총취득학점 일치': (wagle_total == read_total) if wagle_total is not None else None,
        '학기 요약 줄 수': len(semesters),
        '학기 요약 취득 합': _num(sum(s['취득'] for s in semesters)),
        '읽지 못한 과목 줄': transcript.get('missed_lines', 0),
    }


def _applied_credits(semesters, courses):
    """학기별 신청학점의 합: F나 지금 듣는 과목이 빠진 것까지 드러난다. 요약 줄이 없으면 None."""
    if not semesters:
        return None
    # 요약 줄이 아직 없는 학기(이번 학기)의 과목은 견주지 않는다
    terms = {x.get('학기') for x in semesters}
    rows = [
        c
        for c in courses
        if c.get('학점') is not None and (None in terms or '%s-%s' % (c.get('년도'), c.get('학기')) in terms)
    ]
    # W를 신청에 넣는지는 화면마다 다를 수 있어 둘 다 견준다
    read = {_num(sum(c['학점'] for c in rows)), _num(sum(c['학점'] for c in rows if c['상태'] != '성적 확인 필요'))}
    applied = _num(sum(x.get('신청') or 0 for x in semesters))
    return {'와글': applied, '읽은 표': max(read), '일치': applied in read}


def writer_rows(result):
    """작성 입력 '프로그램이 확정한 값'에 넣을 행(문장이 아니라 값). 근거 위치는 화면·기록용이라 뺀다."""
    if result.get('결론') == '판정하지 않음':
        target = result['범위']
        return [
            {
                '확정한 것': COMPARED,
                '결론': '판정하지 않음',
                '이유': target['판정하지 않는 이유'] or target['확인하지 못한 전제'],
                '판정 대상': '%d학번 컴퓨터공학과 단일전공' % target['기준 학번'],
            }
        ]
    out = [{'확정한 것': COMPARED, '결론': result['결론'], '학점 합계': result['학점 합계']}]
    out += [{k: v for k, v in r.items() if k != '근거'} for r in result['요건별']]
    out += [{'확인하지 못한 요건': u['요건'], '이유': u['이유']} for u in result['확인하지 못한 요건']]
    if result.get('학점에 넣지 않은 과목'):
        out.append({'학점에 넣지 않은 과목': result['학점에 넣지 않은 과목']})
    return out


# ── 9. 화면에서 학생이 확인할 것 ──


def notices(transcript, result):
    """성적표를 읽은 화면에 보일 알림 [{'종류': '확인'|'알림', '글'}]. 학생이 표를 고칠 때마다 다시 만든다."""
    check, rows = result.get('읽기 확인') or {}, transcript.get('courses') or []
    texts = [
        _unread_lines(transcript),
        _differs_from_wagle(check),
        _listed_twice(rows),
        _failed_after_passing(rows),
        _unknown_grades(rows),
        _without_credits(rows),
    ]
    out = [{'종류': '확인', '글': text} for text in texts if text]
    current = _in_progress(rows)
    if current:
        out.append({'종류': '알림', '글': current})
    return out


def _some(names):
    """과목명을 여섯까지만 늘어놓는다."""
    names = list(dict.fromkeys(names))
    return ', '.join(names) if len(names) <= 6 else ', '.join(names[:6]) + ' 등'


def _unread_lines(transcript):
    if not transcript.get('missed_lines'):
        return None
    text = transcript.get('missed_text') or []
    return '과목으로 읽지 못한 줄이 %d개 있습니다%s. 아래 표에 없는 과목은 \'과목 추가\'로 넣어 주세요.' % (
        transcript['missed_lines'],
        '(%s)' % ' / '.join(text) if text else '',
    )


def _differs_from_wagle(check):
    """취득학점이 다르면 그것을, 취득은 맞고 신청학점만 모자라면 그것을 알린다."""
    gap = [
        '%s 와글 %s학점, 읽은 표 %s학점' % (k, v['와글'], v['읽은 표']) for k, v in (check.get('다른 칸') or {}).items()
    ]
    if check.get('총취득학점 일치') is False and not gap:
        gap.append('총취득학점 와글 %s학점, 읽은 표 %s학점' % (check.get('와글 총취득학점'), check.get('읽은 표 합')))
    if gap:
        return '와글 요약과 다릅니다: ' + ' · '.join(gap) + '. 빠지거나 다르게 읽힌 과목이 있는지 확인해 주세요.'
    applied = check.get('신청학점 합')
    if applied and not applied['일치'] and applied['와글'] > applied['읽은 표']:
        return '학기별 신청학점 합이 와글은 %s학점, 읽은 표는 %s학점입니다. 지금 듣는 과목이나 F 과목이 빠졌는지 확인해 주세요.' % (
            applied['와글'],
            applied['읽은 표'],
        )
    return None


def _same_course_key(course):
    return transcript_cleanup.code(course.get('학수번호')) or _n(course.get('과목명'))


def _listed_twice(rows):
    """한 학기에 같은 과목이 두 번 있거나, 같은 학기가 떨어져서 두 번 나오면."""
    seen, twice, blocks = set(), [], []
    for c in rows:
        term = (c.get('년도'), str(c.get('학기') or ''))
        if term[0] and (not blocks or blocks[-1] != term):
            blocks.append(term)
        course = _same_course_key(c)
        key = term + (course,)
        if term[0] and course and key in seen:
            twice.append(str(c.get('과목명')))
        seen.add(key)
    if twice:
        return '같은 학기에 같은 과목이 두 번 들어 있습니다: %s. 한 번 들은 것이면 하나를 지워 주세요.' % _some(twice)
    again = [t for t in dict.fromkeys(blocks) if blocks.count(t) > 1]
    if again:
        return (
            '같은 학기(%s)가 떨어져서 두 번 나옵니다. 다른 성적표가 함께 들어 있지 않은지 확인해 주세요.'
            % ', '.join('%s-%s' % t for t in again[:3])
        )
    return None


def _failed_after_passing(rows):
    """취득한 과목을 다시 들어 F를 받고, 그 뒤에 다시 취득하지 않았으면."""
    passed, failed = set(), []
    for c in rows:
        grade, course = transcript_cleanup.grade(c.get('성적')), _same_course_key(c)
        if grade in PASS_GRADES:
            passed.add(course)
            failed = [x for x in failed if x[0] != course]
        elif grade in FAIL_GRADES and course in passed:
            failed.append((course, str(c.get('과목명'))))
    if not failed:
        return None
    return '앞에서 취득한 과목을 다시 들은 성적이 F입니다: %s. 앞의 취득 성적으로 셈했습니다. 앞 학점이 그대로 인정되는지는 학과에 확인해 주세요.' % _some(
        [name for _, name in failed]
    )


def _unknown_grades(rows):
    odd = []
    for c in rows:
        grade = transcript_cleanup.grade(c['성적']) if c.get('성적') else ''
        if c.get('성적') and grade not in PASS_GRADES | FAIL_GRADES and not GRADE.match(grade):
            odd.append("%s '%s'" % (c.get('과목명'), c.get('성적')))
    if not odd:
        return None
    return '알아보지 못한 성적이 있어 학점에 넣지 않습니다: %s. 맞는 성적으로 고쳐 주세요.' % _some(odd)


def _without_credits(rows):
    lost = [
        str(c.get('과목명') or c.get('학수번호') or '(과목명 없음)')
        for c in rows
        if transcript_cleanup.credits(c.get('학점')) is None
        and any(str(c.get(k) or '').strip() for k in ('과목명', '학수번호', '성적'))
    ]
    if not lost:
        return None
    return '학점이 비어 있어 셈에 넣지 않은 과목이 있습니다: %s. 학점을 적어 주세요.' % _some(lost)


def _in_progress(rows):
    now = [
        str(c.get('과목명'))
        for c in rows
        if not str(c.get('성적') or '').strip() and str(c.get('과목명') or '').strip()
    ]
    if not now:
        return None
    return '성적 칸이 빈 과목 %d개는 지금 듣는 과목으로 봅니다: %s.' % (len(now), _some(now))
