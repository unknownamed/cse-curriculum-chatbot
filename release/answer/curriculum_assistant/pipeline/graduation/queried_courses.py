"""고르기가 그래프에서 조회한 과목을 학생의 이수 내역과 맞춘 값 — '그중에 1학기에 열리는 거만', '연구 능력 과목 중에 나 들은 거 있어?'.

성적표의 값만 주면 '이수한 것이 없다'가 '그런 과목이 없다'로 읽히므로, 조회한 과목을 이수 여부와 함께 준다."""

import re

from . import judging, level_courses, my_record, question_focus
from .course_status import (
    NOT_JUDGED,
    NOT_TAKEN,
    PASSED,
    TAKING,
    asks_course_list,
    credits_of,
    is_passed,
    state_of,
    with_credits,
)
from .untaken_courses import LARGEST_SET, names_listed, whom_for

FOUND = '편성표에서 찾은 과목(이 가운데 이수한 과목은 없음)'
MIXED = '조회한 조건에 맞는 과목과 학생의 이수 여부'
_ASKS_OFFER = re.compile(r'열리|개설|편성|신청|추천|들을\s*만한|들으면\s*좋|뭐가\s*(?:좋|나)')
# 편성표의 목록에는 없고 조회한 줄에만 있는 칸을 물은 꼴
_ASKS_COLUMN = re.compile(
    r'학수\s*번호|과목\s*(?:번호|코드)|코드|영어|영문|이론|실기|실습\s*시간|시수|시간|능력|역량|표시|※'
)
# 성적표나 편성 칸으로 이미 가릴 수 있는 칸
_KNOWN_COLUMNS = {
    '과목명',
    '이름',
    '학수번호',
    '구분',
    '이수구분',
    '영역',
    '학점',
    '학년',
    '학기',
    '편성학년',
    '편성학기',
    '이수학년',
    '개설학기',
    '연도',
}


def found_courses(kg, sel, result, courses, asked=None, user=None, more=False, way=None):
    """조회한 과목이 이수 내역에 하나도 없으면 그 과목들을, 섞여 있으면 이수 여부로 나눈 것을. 물은 항목에 같은 목록이 이미 있으면 {}.
    more는 물은 항목에 다른 값이 더 붙었는지, way는 학년에 편성된 과목 칸이다."""
    wants_list = asks_course_list(sel)
    if result.get('결론') == NOT_JUDGED or not (wants_list or user and asked):
        return {}
    codes = dict.fromkeys((sel.get('cypher_result') or {}).get('전체 과목코드') or [])
    nodes = [kg.courses[code] for code in codes if code in kg.courses]
    had_any = any(my_record._find(kg, n, courses) for n in nodes)
    if len(nodes) == 1 and had_any and user:
        return _by_hidden_column(kg, sel, nodes, courses)
    if not 2 <= len(nodes) <= LARGEST_SET:
        return {}
    if had_any:
        if not user:
            return {}
        return _offered(kg, user, nodes, courses, asked, more) or _by_hidden_column(kg, sel, nodes, courses)
    if not wants_list or _already_listed(nodes, asked, way, str((user or {}).get('질문') or '')):
        return {}
    order = {code: k for k, code in enumerate(kg.courses)}
    nodes.sort(key=lambda n: order.get(n['id'], len(order)))
    return {
        FOUND: {
            '과목 수': '%d과목 = 이수한 과목 0 + 아직 이수하지 않은 과목 %d' % (len(nodes), len(nodes)),
            '과목': [
                '%s %s학점(%s)%s'
                % (
                    n['name'],
                    judging._num(credits_of(n)),
                    ', '.join(x for x in (n['attrs'].get('classification'), question_focus._offered(n)) if x),
                    whom_for(kg, n),
                )
                for n in nodes
            ],
        }
    }


def _already_listed(nodes, asked, way, question):
    """물은 항목이나 학년에 편성된 과목 칸에 같은 과목들이 이미 있는가. 목록이 둘이면 견주다 과목을 빠뜨린다."""

    def same(lines, after_name):
        return len(lines) == len(nodes) and all(
            any(line.startswith(n['name'] + after_name) for line in lines) for n in nodes
        )

    if same(names_listed(asked), ' '):
        return True
    # 학년에 편성된 과목 칸에는 학점이 없으므로 학점으로 셈할 질문이면 조회한 과목도 둔다
    return same(level_courses.listed(way), '(') and not level_courses.NEEDS_CREDITS.search(question)


def _offered(kg, user, nodes, courses, asked, more):
    """'(전선 뭐 들으면 좋을까 →) 그중에 1학기에 열리는 거만' — 물은 항목에는 열리는 학기가 없다."""
    if (
        not asked
        or more
        or not _ASKS_OFFER.search('%s %s' % (user.get('질문') or '', user.get('질문 풀이') or ''))
        or all(n['attrs'].get('classification') == '전공필수' for n in nodes)
    ):
        return {}
    return _by_state(
        kg,
        nodes,
        courses,
        (NOT_TAKEN, TAKING, PASSED),
        lambda n: question_focus._offered(n) or n['attrs'].get('classification'),
    )


def _by_hidden_column(kg, sel, nodes, courses):
    """'주 전공능력이 연구라고 된 거 중에 나 들은 거 있어?' — 성적표에 없는 칸으로 거른 과목은 성적표만 보아서는 가릴 수 없다."""
    condition = str(sel.get('cypher') or '').split('RETURN')[0]
    if not set(re.findall(r'\.\s*`?([가-힣A-Za-z_]+)', condition)) - _KNOWN_COLUMNS:
        return {}
    return _by_state(kg, nodes, courses, (PASSED, TAKING, NOT_TAKEN), lambda n: n['attrs'].get('classification'))


def _by_state(kg, nodes, courses, order, note):
    """과목을 이수 여부로 나눈 칸. order는 적는 차례, note는 과목 뒤 괄호에 적을 것."""
    groups = {state: [] for state in order}
    for node in nodes:
        groups[state_of(kg, node, courses)].append('%s(%s)' % (with_credits(node), note(node)))
    groups = {state: names for state, names in groups.items() if names}
    counts = ' + '.join('%s %d' % (state, len(names)) for state, names in groups.items())
    return {MIXED: {'과목 수': '%d과목 = %s' % (len(nodes), counts), **groups}}


def same_as_listed(kg, got, way, courses, user):
    """조회 결과에서 이수한 과목을 빼면 학년에 편성된 과목 칸과 같을 때, 이수한 과목만 남기고 나머지는 그 칸을 가리키는 조회 결과. 다르면 None.
    '4학년 2학기 전공 중에 아직 안 들은 거'에 조회 결과를 그대로 주면 이미 이수한 과목까지 옮겨 적는다."""
    rows = got.get('결과') if isinstance(got, dict) else None
    listed = level_courses.listed(way)
    question = str(user.get('질문') or '')
    if (
        not listed
        or not isinstance(rows, list)
        or got.get('일부만')
        or not all(isinstance(row, dict) and row.get('학수번호') in kg.courses for row in rows)
        or level_courses.NEEDS_CREDITS.search(question)
        or _ASKS_COLUMN.search(question)
    ):
        return None
    nodes = [kg.courses[code] for code in dict.fromkeys(row['학수번호'] for row in rows)]
    had = [n['name'] for n in nodes if is_passed(kg, n, courses)]
    rest = [n for n in nodes if n['name'] not in had]
    if len(rest) != len(listed) or not all(any(line.startswith(n['name'] + '(') for line in listed) for n in rest):
        return None
    return {
        **({'조회한 것': got['조회한 것']} if got.get('조회한 것') else {}),
        '결과 수': '%d과목' % len(nodes),
        '이 가운데 이 학생이 이미 이수한 과목': ', '.join(had) or '없음',
        '나머지': '%d과목 — "물은 항목"에 적힌 이수하지 않은 과목과 같음' % len(rest),
    }
