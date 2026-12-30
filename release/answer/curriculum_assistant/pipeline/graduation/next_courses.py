"""앞으로 들을 과목의 후보 — '전선 뭐 들으면 좋을까', '복학하면 뭐부터 들어야 해?', '더 들을 거 있어?', '지금 휴학해도 지장 없어?'.

어느 과목이 더 좋은지나 듣는 순서를 정한 것은 자료에 없다. 순위 대신 모자란 요건과,
아직 이수하지 않은 과목을 열리는 학기로 나눠 준다."""

import re

from . import judging, question_focus
from .compact_table import least
from .course_status import (
    NOT_TAKEN,
    TAKING,
    asks_course_list,
    credits_of,
    entry_year,
    is_judged,
    least_left,
    opens,
    required_majors,
    requirement_rows,
    state_of,
)
from .open_terms import NEXT_WHAT

_ASKS_SUGGESTION = re.compile(
    r'추천|(?:들으면|듣는\s*게|듣는\s*거|고르면)\s*(?:제일\s*|더\s*)?(?:좋|낫|나을|괜찮)|(?:뭐|뭘|무슨\s*과목|어떤\s*과목|무엇)\s*(?:을\s*)?(?:들을까|듣지|들어볼까)|들을\s*만한|뭐가\s*(?:좋|나아|낫)'
)
_ASKS_FIRST = re.compile(r'(?:제일|가장)\s*(?:빨리|먼저)|(?:뭐|무엇|뭘|어떤\s*(?:거|것|과목))\s*부터')


# '전선 뭐 들으면 좋을까'
def suggestions(kg, user, result, courses, asked):
    """아직 이수하지 않은 전공선택을 열리는 학기로 나눈 후보. 어느 것이 더 좋은지는 정할 수 없다고 함께 밝힌다."""
    rows = (asked or {}).get('요건') or {}
    if not is_judged(result) or not rows or not _ASKS_SUGGESTION.search(user.get('질문') or ''):
        return {}
    cell = {
        '어느 과목이 더 좋은지': '난이도·진로·강의 평가가 원문에 없어 순위는 정할 수 없음 — 모자란 요건에 들어가고 아직 이수하지 않은 과목을 후보로 알려 주면 됨'
    }
    terms = question_focus._terms(courses, entry_year(result))
    if terms and terms[4] and any(name in rows for name in ('전공선택 학점', '전공 학점')):
        cell['아직 이수하지 않은 전공선택'] = _electives_by_term(kg, courses, terms[1], terms[4][1]) or '없음'
    return {'들을 과목의 후보': cell}


def _electives_by_term(kg, courses, following, next_label):
    """이수하지 않은 전공선택을 열리는 때로 나눈 것 {때: 과목들}."""
    soon, regular, seasonal = [], [], []
    for node in kg.courses.values():
        if node['attrs'].get('classification') != '전공선택' or state_of(kg, node, courses) != NOT_TAKEN:
            continue
        if opens(node, following[1]) and _first_year(node) <= int(next_label[0]):
            group = soon
        else:
            group = seasonal if opens(node, 1) is None else regular
        group.append('%s %s학점(%s)' % (node['name'], judging._num(credits_of(node)), question_focus._offered(node)))
    groups = {
        '그다음 정규 학기(%d-%d학기, %s)에 열리는 것' % (*following, next_label): soon,
        '그 뒤 정규 학기에 열리는 것': regular,
        '계절학기 등에 열리는 것': seasonal,
    }
    return {title: names for title, names in groups.items() if names}


def _first_year(node):
    """편성 학년 가운데 가장 낮은 학년('2.3.4' → 2, '전' → 1)."""
    years = re.findall(r'\d', str(node['attrs'].get('year') or ''))
    return min(map(int, years)) if years else 1


# '(남은 전필) 제일 빨리 들을 수 있는 건?', '다음 학기에 뭐 들어야 돼?'
def first_to_take(kg, sel, user, result, courses, asked=None, after=None):
    """그다음 정규 학기에 들을 수 있는 남은 전공필수와 모자란 요건."""
    question = user.get('질문') or ''
    asks_first = _ASKS_FIRST.search(question)
    asks_next = (
        NEXT_WHAT.search(question)
        and not asks_course_list(sel)
        and not sel.get('courses')
        and not (asked or {}).get('요건')
    )
    terms = question_focus._terms(courses, entry_year(result))
    if not is_judged(result) or not (asks_first or asks_next) or not terms:
        return {}
    cell = _required_by_term(kg, courses, terms[1], terms[4])
    if asks_next and not asks_first:
        cell['지금 듣는 과목을 모두 통과한 뒤에도 모자란 요건' if after else '모자란 요건'] = (
            _lacking(after[0] if after else result) or '없음'
        )
        taking = [c['name'] for c in required_majors(kg) if state_of(kg, c, courses) == TAKING]
        if taking:
            cell['지금 듣고 있는 전공필수(통과하면 다시 들을 필요 없음)'] = taking
    elif not sel.get('courses'):
        general = _lacking_general(result)
        if general:
            cell['모자란 교양 요건'] = general
    cell['듣는 순서'] = (
        '먼저 들어야 하는 순서를 정한 규정은 원문에 없음 — 그 학기에 열리고 모자란 요건에 들어가는 과목을 후보로 알려 주면 됨'
    )
    return {'먼저 들을 수 있는 과목': cell}


def _required_by_term(kg, courses, following, next_nth):
    """남은 전공필수를 그다음 정규 학기에 들을 수 있는 것과 그 뒤의 것으로."""

    def can_take(node):
        year = node['attrs'].get('year')
        return bool(opens(node, following[1])) and (
            not next_nth or not str(year).isdigit() or int(year) <= int(next_nth[1][0])
        )

    now, later = [], []
    for node in required_majors(kg):
        if state_of(kg, node, courses) == NOT_TAKEN:
            (now if can_take(node) else later).append('%s(편성 %s)' % (node['name'], question_focus._offered(node)))
    cell = {
        '그다음 정규 학기(이어서 다니면 %d-%d학기%s)에 들을 수 있는 남은 전공필수'
        % (*following, ', ' + next_nth[1] if next_nth else ''): now
        or '없음'
    }
    if later:
        cell['그 뒤에 열리는 남은 전공필수'] = later
    return cell


def _lacking(result):
    """전공필수·합계 말고 모자란 요건마다 무엇이 모자란지."""
    return {
        row['요건']: _what_lacks(row)
        for row in requirement_rows(result)
        if (row['결과'] == '부족' or least(row)) and not re.match(r'전공필수|졸업학점|전공 학점', row['요건'])
    }


def _what_lacks(row):
    if row.get('빠진 영역'):
        return '빠진 영역 ' + ', '.join(row['빠진 영역'])
    if ' 가운데 ' in str(row.get('기준')):
        return row['기준']
    if row['요건'] == '졸업 잔여학점':
        return '자유선택 교과목 %s학점' % judging._num(least(row) or row['부족'])
    if row.get('부족'):
        return '%s학점' % judging._num(row['부족'])
    if row.get('빠진 과목'):
        return '빠진 과목 ' + ', '.join(row['빠진 과목'])
    return '이수 기록 없음'


def _lacking_general(result):
    """모자란 교양 요건. 교양 잔여학점은 어느 교양으로나 채워지므로 뺀다."""
    lacking = {}
    for row in requirement_rows(result):
        if row['결과'] != '부족' or re.match(r'전공|졸업|교양 잔여', row['요건']):
            continue
        if row.get('빠진 영역'):
            lacking[row['요건']] = '빠진 영역 ' + ', '.join(row['빠진 영역'])
        else:
            lacking[row['요건']] = '부족 %s학점' % judging._num(row['부족']) if row.get('부족') else '이수 기록 없음'
    return lacking


# '더 들을 거 있어?'
def nothing_left(kg, user, result, asked, after):
    """확인한 요건을 모두 채운 학생에게 더 들을 것이 없다는 값."""

    def all_met(res):
        return str(res.get('결론')).startswith('확인한 요건은 모두 충족') and least_left(res) == 0

    if (asked or {}).get('요건') or not re.search(
        r'더\s*(?:들을|들어야|이수할|이수해야|채울|채워야|필요)', user.get('질문') or ''
    ):
        return {}
    if all_met(result):
        when = ''
    elif after and all_met(after[0]):
        when = '지금 듣는 과목을 모두 통과하면 '
    else:
        return {}
    return {
        '더 들어야 하는 과목·학점': '없음 — %s확인한 졸업 요건을 모두 채움(졸업인증·평점처럼 확인하지 못한 요건은 따로 있음)'
        % when
    }


# '지금 휴학해도 졸업에 지장 없어?'
def leave_of_absence(kg, user, result):
    """휴학이 졸업 요건을 바꾸지 않는다는 것. 모자란 요건은 휴학 때문에 생긴 것이 아니다."""
    if not is_judged(result) or not re.search(r'휴학|복학', user.get('질문') or ''):
        return {}
    rule = next((n['name'] for n in kg.nodes.values() if n['kind'] == '규정' and '복학생' in n['name']), None)
    if not rule:
        return {}
    return {
        '휴학·복학과 졸업 요건': {
            '휴학하면 졸업 요건이 달라지는지': '달라지지 않음 — 이수한 학점과 모자란 요건이 휴학 전과 같고, 복학한 뒤에 이어서 채우면 됨',
            '적용 교육과정(학사담당자 확인)': rule,
            '휴학할 수 있는 기간, 졸업까지의 기한, 졸업이 늦어지는지': '원문·담당자 답변에 없음',
        }
    }
