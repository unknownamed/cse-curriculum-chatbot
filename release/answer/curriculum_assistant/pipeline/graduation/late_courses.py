"""'글쓰기 다음 학기에 들어도 돼?', '균교 언제까지 채워야 돼?', '지금 신청해도 안 늦은 거죠?'처럼 이수를 미뤄도 되는지 물은 질문의 값.

자료에는 과목마다 열리는 학기만 있고 '몇 학년까지'라는 기한은 없다. 그래서 열리는 학기와, 기한을 정한 것이
없다는 것과, 졸업 요건이면 졸업 전에는 이수해야 한다는 것을 함께 준다.
성적표가 없는 질문은 rules/course_rules가 late_head·late_node·late_text만 가져다 쓴다."""

import re

from ..rules import requirement_rules
from . import combined_sums, question_focus
from .course_status import (
    entry_year,
    is_judged,
    is_passed,
    is_taking,
    level_term,
    opens,
    requirement_rows,
    topic_particle,
)

LATE_KEY = '나중 학기에 이수해도 되는지'
ASKS_LATE = re.compile(
    r'(?:내년|내후년|다음\s*(?:학기|해|학년)|담\s*학기|나중|[2-4]\s*학년(?:\s*[12]\s*학기)?)\S{0,2}\s*(?:\S{1,5}\s+)?(?:들어도|이수해도|해도|넣어도|수강해도|채워도|미뤄도|미루어도)\s*(?:돼|되|상관|괜찮|문제|늦|안\s*늦|졸업)|(?:언제|아무\s*때나)\s*(?:들어도|이수해도|채워도)\s*(?:돼|되|상관|괜찮|문제)|(?:늦게|뒤로)\s*(?:들어도|이수해도|미뤄도)\s*(?:돼|되|상관|괜찮|문제)|(?:미뤄도|미루어도|늦춰도)\s*(?:돼|되|상관|괜찮|문제)|(?:꼭|반드시|무조건)\s*(?:[1-4]\s*학년|1\s*학기|지금|이번\s*학기|올해)\S{0,3}\s*(?:때\s*)?(?:들어야|이수해야|해야|채워야|끝내야)|(?:언제|몇\s*학년|몇\s*학기)\S{0,3}\s*까지\S{0,2}\s*(?:\S{1,6}\s+)?(?:들어야|이수해야|채워야|해야|들으면|이수하면|끝내야)'
)


def still_in_time(kg, result, courses, sel):
    """짚은 과목이 남은 정규 학기에 열리는지 — '(심층상담 한 번도 안 했나요?) 지금 신청해도 안 늦은 거죠?'."""
    terms = question_focus._terms(courses, entry_year(result))
    if not terms or not terms[3]:
        return {}
    rest = list(range(terms[3][0] + 1, 9))  # 4학년 2학기(8번째)까지 남은 정규 학기
    states = {}
    for code in sel.get('courses') or []:
        node = kg.courses.get(code)
        if node:
            states[node['name']] = _still_in_time(kg, node, courses, rest)
    if not states:
        return {}
    return {'지금 신청해도 늦지 않은지': {**states, '알 수 없는 것': '수강신청을 받는 날짜는 자료에 없음'}}


def _still_in_time(kg, node, courses, rest):
    """한 과목이 남은 정규 학기(rest)에 열리는지의 글."""
    place = '편성표 %s' % (question_focus._offered(node) or '개설 학기 적힌 것 없음')
    if is_passed(kg, node, courses):
        return '이미 이수함'
    if is_taking(kg, node, courses):
        return '지금 듣는 중'
    if not rest:
        return '4학년 2학기까지 남은 정규 학기가 없음(%s)' % place
    if opens(node, 1) is None:
        return '편성표의 개설 학기가 1학기·2학기로 적혀 있지 않음(%s)' % place
    open_terms = [level_term(n) for n in rest if opens(node, 2 - n % 2)]
    if open_terms:
        return '늦지 않음 — 남은 정규 학기 가운데 %s에 열림(%s)' % (', '.join(open_terms), place)
    return '남은 정규 학기(%s)에는 열리지 않음(%s)' % (', '.join(map(level_term, rest)), place)


def late_head(question):
    """물은 꼴에 맞는 첫말 — '언제까지 들어야 돼?'·'꼭 1학년 때 들어야 돼?'·'나중에 들어도 돼?'."""
    if re.search(r'까지\S{0,2}\s*(?:\S{1,6}\s+)?(?:들어야|이수해야|채워야|해야|들으면|이수하면|끝내야)', question):
        return '정해진 기한이 없음(나중 학기에 이수해도 됨)'
    if re.search(r'(?:꼭|반드시|무조건)\s*(?:[1-4]\s*학년|1\s*학기|지금|이번\s*학기|올해)', question):
        return '아님, 꼭 그때 이수하지 않아도 되고 졸업 전이면 어느 학년·학기에 이수해도 됨'
    return '나중 학기에 이수해도 됨'


def said_course(kg, sel, question):
    """고른 과목을 이 질문이 짚어 말했는가. 'AI융합기초 4학년 때 들어도 돼?'처럼 영역을 물었는데 고르기가 그 영역의 과목까지 함께 고르면 과목을 물은 것이 아니다."""
    flat = re.sub(r'\W', '', str(question or ''))
    picked = [code for code in sel.get('courses') or [] if code in kg.courses]
    return (
        any(re.sub(r'\W', '', kg.courses[code]['name']) in flat for code in picked)
        or any(
            len(link.get('더한 것') or []) == 1 and '과목' in str(link['더한 것'][0])
            for link in sel.get('linked_names') or []
            if isinstance(link, dict)
        )
        or not late_node(kg, sel.get('nodes'))
    )


# 골라 듣는 묶음과 교양 영역
def _choose_one_sets(kg, nodes):
    """고른 항목 가운데 '이 가운데 1과목'인 과목 묶음(글쓰기, 대학영어 등)."""
    picked = [kg.nodes[i] for i in dict.fromkeys(nodes or []) if i in kg.nodes]
    return [n for n in picked if n['kind'] == '과목 묶음' and (n.get('attrs') or {}).get('choose') == 1]


def late_node(kg, nodes):
    """고른 항목 가운데 나중에 들어도 되는지 물은 것 하나 — 골라 듣는 묶음(1과목) 또는 교양 영역·구분. 둘 이상이면 None."""
    sets = _choose_one_sets(kg, nodes)
    if sets:
        return sets[0] if len(sets) == 1 else None
    picked = [kg.nodes[i] for i in dict.fromkeys(nodes or []) if i in kg.nodes]
    areas = [n for n in picked if n['kind'] == '영역' and _area_courses(kg, n)]
    # '균형교양'과 그 아래 영역을 함께 골랐으면 아래 영역
    ids = {n['id'] for n in areas}
    lowest = [n for n in areas if not ids & {e['dst_node'] for e in kg.out[n['id']] if e['type'] == '구성'}]
    return lowest[0] if len(lowest) == 1 else None


def _area_courses(kg, area):
    """교양 교과목 표에서 그 영역(또는 교양 구분)의 과목."""

    def flat(text):
        return re.sub(r'\W', '', str(text or ''))

    name = flat(area['name'])
    return [
        c
        for c in kg.courses.values()
        if c['attrs'].get('part') == '교양'
        and name in (flat(c['attrs'].get('area')), flat(c['attrs'].get('classification')))
    ]


def _set_courses(kg, set_node):
    """과목 묶음에 든 과목."""
    return [
        kg.nodes[e['dst_node']]
        for e in kg.out[set_node['id']]
        if e['type'] == '포함' and kg.nodes[e['dst_node']]['kind'] == '과목'
    ]


def _names_by_term(courses):
    """{1: 1학기에 열리는 과목 이름들, 2: 2학기에 열리는 과목 이름들}."""
    return {term: [c['name'] for c in courses if opens(c, term)] for term in (1, 2)}


def _terms_apart(by_term):
    return ', '.join('%d학기에 열리는 것: %s' % (term, ', '.join(names) or '없음') for term, names in by_term.items())


def late_text(kg, node):
    """그 묶음·영역을 나중 학기에 이수해도 되는지 — 열리는 학기와, 기한을 정한 것이 자료에 없다는 것."""
    courses = _set_courses(kg, node) if node['kind'] == '과목 묶음' else _area_courses(kg, node)
    by_term = _names_by_term(courses)
    if not courses or not (by_term[1] or by_term[2]):
        return None
    if len(courses) > 5:
        when = '교양 교과목 표에서 1학기에 열리는 과목이 %d개, 2학기에 열리는 과목이 %d개' % (
            len(by_term[1]),
            len(by_term[2]),
        )
    elif all(len(names) == len(courses) for names in by_term.values()):
        when = '%s 모두 1학기와 2학기에 다 열림(교양 교과목 표에 적힌 것은 학기이고 학년은 적혀 있지 않음)' % (
            '이 과목들은' if len(courses) > 1 else '이 과목은'
        )
    else:
        when = _terms_apart(by_term)
    return '%s. 몇 학년·몇 학기까지 이수해야 한다는 기한은 원문·학사담당자 답변에 없음%s' % (
        when,
        '. 다만 졸업 요건이라 졸업 전에는 이수해야 함' if _is_requirement(kg, node) else '',
    )


def _is_requirement(kg, node):
    """그 묶음·영역이 졸업 요건인가(균형교양 아래의 영역도)."""
    rows = requirement_rules.rows_of(kg)
    parent = next(
        (s for s in kg.nodes if any(e['type'] == '구성' and e['dst_node'] == node['id'] for e in kg.out[s])), None
    )
    return any(node['id'] in ids for ids in rows.values()) or parent in rows.get('균형교양 학점', [])


# 성적표를 넣은 학생
def late_group(kg, user, result, courses, sel):
    """과목이 아니라 '글쓰기'처럼 골라 듣는 필수 묶음이나 교양 영역을 나중에 들어도 되는지. 이미 채웠으면 그것부터."""
    question = str(user.get('질문') or '')
    if (
        not is_judged(result)
        or sel.get('courses')
        and said_course(kg, sel, question)
        or not ASKS_LATE.search(question)
        or re.search(r'졸업\S{0,3}\s*(?:할|하|되|돼|가능|안)|조기', question)
    ):
        return {}
    sets = _choose_one_sets(kg, sel.get('nodes'))
    if not sets:
        return _late_area(kg, result, sel, question)
    if len(sets) > 3:
        return {}
    texts = {}
    for set_node in sets:
        text = _late_set(kg, result, set_node, late_head(question))
        if not text:
            return {}
        texts[set_node['name']] = text
    return {LATE_KEY: {'답': next(iter(texts.values()))} if len(sets) == 1 else texts}


def _late_area(kg, result, sel, question):
    """교양 영역 하나 — '균교 디지털쪽은 아직 안 넣었는데 2학년 때 들어도 돼?'."""
    area = late_node(kg, sel.get('nodes'))
    text = late_text(kg, area) if area else None
    if not text:
        return {}
    balance = next((r for r in requirement_rows(result) if r.get('요건') == '균형교양 영역'), {})
    if area['name'] in re.findall(r'([가-힣]+) \d+과목', str(balance.get('학생'))):
        done = area['name'] not in (balance.get('빠진 영역') or [])
        now = '%s 영역은 %s' % (area['name'], '이미 1과목 이상 이수함' if done else '아직 이수한 과목이 없음')
    else:
        done, now = _area_state(kg, result, area)
    return {
        LATE_KEY: {
            '답': '%s — %s. %s'
            % (
                '이 영역 요건은 이미 채움' if done else late_head(question),
                now,
                text.split('. 다만 졸업 요건이라')[0] if done else text,
            )
        }
    }


def _area_state(kg, result, area):
    """균형교양의 한 영역이 아닌 교양 구분('균교 언제까지 채워야 돼?')의 (요건을 채웠는가, 이름과 지금 상태)."""
    rows = {r['요건']: r for r in requirement_rows(result) if r.get('요건')}
    own = (
        [
            rows[name]
            for name in combined_sums._block(result, area['name'] + ' 학점')
            if name in rows and name != '교양 인정 상한'
        ]
        or [rows[name] for name, ids in requirement_rules.rows_of(kg).items() if area['id'] in ids and name in rows]
        or [row for name, row in rows.items() if area['name'].startswith(name)]
    )
    done = bool(own) and all(row.get('결과') == '충족' for row in own)
    if not own or done:
        return done, area['name']
    lacking = [row for row in own if row.get('결과') == '부족']
    if not lacking and any(row.get('결과') == '확인하지 못함' for row in own):
        return done, area['name'] + '(이미 이수한 과목으로 채워지는지는 원문이 정하지 않아 확인하지 못함)'
    return done, area['name'] + '(지금 %s)' % ', '.join(map(_what_lacks, lacking))


def _what_lacks(row):
    missing = row.get('빠진 과목') or row.get('빠진 영역')
    return '%s 빠짐' % '·'.join(missing) if missing else '%s 부족' % row['요건']


def _late_set(kg, result, set_node, head):
    """골라 듣는 필수 묶음 하나를 나중에 들어도 되는지 → 글(모르면 None). 채워지는지 확인하지 못한 묶음은 그 상태부터."""
    courses = _set_courses(kg, set_node)
    row = next((r for r in requirement_rows(result) if r.get('요건') and set_node['name'].startswith(r['요건'])), None)
    if not 0 < len(courses) <= 5 or not row:
        return None
    topic = row['요건'] + topic_particle(row['요건'])
    if row.get('결과') == '충족':
        return '%s 이미 채움(%s)' % (topic, row.get('학생'))
    by_term = _names_by_term(courses)
    if not (by_term[1] or by_term[2]):
        return None
    if all(len(names) == len(courses) for names in by_term.values()):
        when = '%s 모두 1학기와 2학기에 다 열림' % ('이 과목들은' if len(courses) > 1 else '이 과목은')
    else:
        when = _terms_apart(by_term)
    due = '몇 학년·몇 학기까지 이수해야 한다는 기한은 원문·학사담당자 답변에 없음'
    names = ', '.join(c['name'] for c in courses)
    if row.get('결과') == '확인하지 못함':
        return (
            '%s 이미 이수한 과목(%s)으로 채워지는지를 원문이 정하지 않음 — 인정되면 더 이수할 것이 없고, 인정되지 않으면 %s 가운데 1과목을 졸업 전에 이수해야 하며 나중 학기에 이수해도 됨(%s). %s'
            % (topic, str(row.get('학생')).replace(' 이수', ''), names, due, when)
        )
    return '%s — %s(%s 가운데 1과목). %s. %s. 다만 졸업 요건이라 졸업 전에는 이수해야 함' % (
        head,
        row['요건'],
        names,
        when,
        due,
    )
