"""이수 내역을 계산에 넣기 전에 한 번 다듬는다. service·said_courses가 state로, judging·question_target이 transcript로 부른다.

화면에서 고치거나 더한 행은 칸이 비거나 꼴이 다를 수 있다. 셈하는 함수마다 막지 않고 들어오는 곳에서 한 번 다듬어
판정·값표·'내 기록'·가정 계산이 모두 같은 목록을 쓴다. 제대로 읽힌 과목은 값이 그대로라 두 번 다듬어도 같다.
  - 과목명·학수번호·학점·성적이 모두 빈 행: 뺀다('과목 추가'를 누르기만 한 것).
  - 학점을 읽지 못한 과목: 셈에서 빼고 '읽지 못한 과목'으로 남겨 판정 결과에 알린다(0학점으로 보지 않음).
  - 학수번호: 대문자·빈칸·분반(-01)을 다듬는다. 없으면 과목명으로 찾고, 찾지 못하면 행마다 다른 이름을 붙인다.
  - 성적: 대문자, 영문 O로 적은 0, 뒤에 붙은 괄호."""

import re
import unicodedata

UNREAD = '읽지 못한 과목'
BY_NAME = '학수번호 없이 이름으로 이은 과목'
NO_CODE = '(학수번호 없음 %d)'
_CODE = re.compile(r'^([A-Z]{2,4}\d{3,5})(?:-\d{1,3})?$')
_CODES_BY_NAME = {}  # 그래프마다 {다듬은 과목명: 그 이름의 학수번호들}


def _plain(text):
    """전각 글자를 바꾸고 빈칸을 뺀 대문자 글."""
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', str(text or ''))).upper()


def code(text):
    """학수번호. 꼴이 아니면 None."""
    found = _CODE.match(_plain(text))
    return found.group(1) if found else None


def grade(text):
    """성적. 줄표만 적힌 칸은 빈 글."""
    plain = re.sub(r'\([^()]*\)$', '', _plain(text))
    if re.fullmatch(r'[-‐-―−]+', plain):
        return ''
    return plain[0] + '0' if re.match(r'^[A-D]O$', plain) else plain


def credits(value):
    """학점 수. 숫자가 아니거나 0 이상 100 미만이 아니면(NaN 포함) None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(str(value).strip())
    except ValueError:
        return None
    if not 0 <= number < 100:
        return None
    return int(number) if number == int(number) else number


def _codes_by_name(kg):
    """그래프의 {다듬은 과목명: 학수번호들}. 한 번 만든 것을 다시 쓴다."""
    from . import judging

    key = getattr(kg, 'sha256', None) or id(kg)
    if key not in _CODES_BY_NAME:
        codes = {}
        for course in kg.courses.values():
            if course['attrs'].get('code'):
                codes.setdefault(judging._n(course['name']), set()).add(course['attrs']['code'])
        _CODES_BY_NAME[key] = codes
    return _CODES_BY_NAME[key]


def _last_blank_number(rows):
    """학수번호 없는 과목에 이미 붙인 번호 가운데 가장 큰 것."""
    found = (
        re.match(r'^\(학수번호 없음 (\d+)\)$', str(row.get('학수번호') or ''))
        for row in rows or []
        if isinstance(row, dict)
    )
    return max((int(m.group(1)) for m in found if m), default=0)


def _same_code_other_name(codes, done, number, name):
    """앞에 이미 같은 학수번호의 다른 과목이 있는가. 교육과정 원문에 번호가 겹친 두 과목이 있어서 본다."""
    from . import judging

    name = judging._n(name)
    return bool(number and codes.get(name)) and any(
        row['학수번호'] == number and judging._n(row['과목명']) != name and codes.get(judging._n(row['과목명']))
        for row in done
    )


def courses(kg, rows):
    """과목 행들 → (다듬은 과목, 읽지 못한 과목 [{과목명, 까닭}])."""
    from . import judging

    codes = _codes_by_name(judging.BASE_KG or kg)
    done, unread = [], []
    blank = _last_blank_number(rows)
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        name, written = str(row.get('과목명') or '').strip(), str(row.get('학수번호') or '').strip()
        credit, mark = credits(row.get('학점')), grade(row.get('성적'))
        if not name and not written and credit is None and not mark:
            continue
        if credit is None:
            unread.append({'과목명': name or written or '(과목명 없음)', '까닭': '학점 칸이 비어 있거나 숫자가 아님'})
            continue
        number = code(written)
        if number is None and not written.startswith('(학수번호 없음'):
            same_name = codes.get(judging._n(name)) if name else None
            if same_name and len(same_name) == 1:
                number = next(iter(same_name))
                row = dict(row, **{BY_NAME: True})
            elif not written:
                blank += 1
                number = NO_CODE % blank
        if _same_code_other_name(codes, done, number, name):  # 서로 지우지 않게 번호 없는 과목처럼 따로 센다
            blank += 1
            number = NO_CODE % blank
        done.append(dict(row, 과목명=name or '(과목명 없음)', 학수번호=number or written, 학점=credit, 성적=mark))
    return done, unread


def transcript(kg, given):
    """성적표 사본(다듬은 과목 + 읽지 못한 과목). 입학연도가 숫자 글이면 숫자로."""
    rows, unread = courses(kg, given.get('courses'))
    year = given.get('admission_year')
    out = dict(given, courses=rows)
    if isinstance(year, str):
        out['admission_year'] = int(year) if re.fullmatch(r'(?:19|20)\d\d', year.strip()) else None
    if unread or given.get(UNREAD):
        out[UNREAD] = [x for x in given.get(UNREAD) or [] if isinstance(x, dict)] + unread
    return out


def state(kg, given):
    """대화 상태의 성적표만 다듬은 사본. 이수 내역이 없으면 받은 그대로."""
    if not isinstance(given, dict) or not isinstance(given.get('transcript'), dict):
        return given
    return dict(given, transcript=transcript(kg, given['transcript']))
