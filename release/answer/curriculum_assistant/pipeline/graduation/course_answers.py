"""질문이 이름으로 짚은 과목의 값: 이수했는지, 어느 학기·학점·이수구분인지, 안 들었으면 언제 열리고 꼭 들어야 하는지.

'물은 항목'의 '과목' 칸이 된다(question_focus.focus). 성적표에 적힌 학점이나 이수구분이 맞는지를 물으면 편성표의 값을 나란히 적는다."""

import re

from . import judging, my_record, requirement_values
from .course_record_text import catalog, offered, passed, state, term

RETAKEN_LATER = '앞에 들은 기록 — 뒤에 다시 이수해 지워짐(학점은 뒤의 기록으로 한 번만 인정)'

# '0학점으로 찍혀 있는데 맞아요?'
_CREDITS_RIGHT = re.compile(
    r'(?:찍[혀힌혔히]|잡[혀힌혔]|적[혀힌혔]|기록|나와|나오|떠\s*있|뜨|되어\s*있|돼\s*있|돼있|이던데|이라던데)[^?.!]{0,14}(?:맞(?:아|나|는|음|죠|지|을까|습|냐)|정상|이상(?:한|해|하)|잘못|오류|틀[린리렸]|왜)|\d\s*학점(?:이|인\s*(?:거|것|게|건))?\s*(?:맞(?:아|나|는|음|죠|지|을까|습|냐)|정상|이상(?:한|해|하)|잘못|오류)|왜\s*(?:\S{1,6}\s*)?\d\s*학점(?:으로|이야|이에요|이지|임|이죠|인가|인\s*(?:거|건))'
)
_CLASS = r'(?:전공\s*필수|전공\s*선택|전필|전선|전공|기초\s*교양|균형\s*교양|확대\s*교양|기교|균교|확교|교양|자유\s*선택|자선)'
_FILED = r'\s*(?:과목\s*)?(?:으)?로\s*(?:만\s*)?(?:돼|되어|찍혀|적혀|잡혀|기록돼|기록되어|표시돼|표시되어|분류돼|분류되어|처리돼|처리되어|나와|들어가)'
# '자유선택으로 돼 있던데 맞게 들어간 거예요?'
FILED_RIGHT = re.compile(
    _CLASS
    + _FILED
    + r'\s*있\S{0,5}[\s,.]*(?:(?:이거|이게|이건|그거|그게|그건|혹시|진짜)\s*)*(?:맞|제대로|올바르|정상|이상(?:한|해|하)|잘못|오류|틀[린리렸])'
)


def _as_listed(kg, node, records, spoken):
    """적힌 학점이 맞는지를 물었으면 편성표의 학점과 견준 글, 아니면 빈 글."""
    want = (node.get('attrs') or {}).get('credits')
    if not records or want is None or '학점' not in spoken or '인정' in spoken or not _CREDITS_RIGHT.search(spoken):
        return ''
    same = all(float(c.get('학점') or 0) == float(want) for c in records)
    return ' | %s년 %s 편성표에는 %s — 성적표에 적힌 학점%s' % (
        kg.curriculum['연도'],
        kg.curriculum['학과'],
        catalog(kg, node),
        '과 같으므로 맞게 적힌 것임' if same else '과 다름',
    )


def _head(classification):
    """이수구분의 앞말: '균형교양-사회와문화' → '균형교양'."""
    return requirement_values._n(str(classification).split('-')[0])


def _other_major_rule(kg):
    """단일전공 학생이 이수한 타 학과 전공과목의 학점 인정 주장. 없으면 None."""
    for i in my_record.row_ids(kg).get('졸업 잔여학점') or []:
        for claim in kg.claims.get(i) or []:
            if (
                claim.get('관계') == '학점 인정'
                and claim.get('값') is True
                and re.search(r'(?:타|다른)\s*학과', str(claim.get('세부') or ''))
            ):
                return claim
    return None


def _as_filed(kg, node, records, spoken, dept, judged):
    """적힌 이수구분이 맞는지를 물었으면: 이 학과 학생에게는 편성표의 이수구분과 견준 글,
    다른 학과 학생에게는 다른 학과의 전공과목이라는 것과 타 학과 전공과목의 인정 규정(맞는지는 판정하지 않음)."""
    home = kg.curriculum['학과']
    want = str((node.get('attrs') or {}).get('classification') or '')
    filed = list(dict.fromkeys(str(c.get('이수구분') or '') for c in records if c.get('이수구분')))
    if not want or not filed or not FILED_RIGHT.search(spoken or ''):
        return ''
    if not dept or requirement_values._n(dept) == requirement_values._n(home) or '전공' not in want:
        if not all(_head(x) == _head(want) for x in filed):
            verdict = '과 다름'
        else:
            verdict = '과 같으므로 맞게 적힌 것임' if judged else '과 같음'
        return ' | %s년 %s 편성표에는 %s — 성적표에 적힌 이수구분%s' % (kg.curriculum['연도'], home, want, verdict)

    rule, free, said = _other_major_rule(kg), '자유선택', ''
    if rule:
        said = '. 규정: %s(%s 확인)%s' % (
            rule['세부'],
            (rule.get('근거') or [['원문']])[0][0],
            (
                ' — 단일전공 학생이면 성적표의 %s이 이 규정과 맞음(단일전공인지는 성적표로 확인할 수 없음)' % free
                if all(_head(x) == free for x in filed)
                else ' — 단일전공인지는 성적표로 확인할 수 없음'
            ),
        )
    return (
        ' | 적힌 이수구분이 맞는지: %s의 전공 과목이라 %s 학생에게는 다른 학과의 전공과목임%s. 다른 학과 학생의 이수구분은 이 챗봇이 판정하지 않으며, %s 편성표의 %s은 %s 학생의 이수구분이라 견주지 않음'
        % (home, dept, said, home, want, home)
    )


def _still_needed(kg, course, courses, judged):
    """기록 하나에 덧붙일 글: 뒤에 다시 이수해 지워졌는지, 학점을 얻지 못했으면 꼭 이수해야 하는지."""
    if passed(course):
        kept = any(c is course for c in requirement_values.counted(courses))
        return '' if kept else ' | ' + RETAKEN_LATER
    done = any(passed(c) and c.get('학수번호') == course.get('학수번호') for c in courses)
    must = requirement_values.must_take(kg, course) if judged and not done else ''
    if must and not (course.get('성적') or '').strip():
        must = must.replace(
            '이 과목을 이수해야 함(', '이 과목을 이수해야 함 — 지금 듣는 것을 통과하면 이 과목은 채워짐('
        )
    return ' | ' + must if must else ''


def _record(course):
    """과목 기록 하나를 적은 글."""
    return '%s | %s학기 | %s학점 | 성적표 이수구분 %s' % (
        state(course),
        term(course),
        judging._num(course.get('학점') or 0),
        course.get('이수구분'),
    )


def _listed_course(kg, node, courses, spoken, dept, judged):
    """편성표에 있는 과목 하나의 값."""
    records = my_record._find(kg, node, courses)
    when = offered(node)
    if not records:
        text = '이수 내역에 없음 — 듣지 않음 | 편성표 ' + catalog(kg, node) + (', 편성 ' + when if when else '')
        if judged:
            attrs = node['attrs']
            text += ' | ' + requirement_values.must_take(
                kg, {'학수번호': attrs.get('code'), '이수구분': attrs.get('classification')}
            )
        return text
    text = ' / '.join(_record(c) + _still_needed(kg, c, courses, judged) for c in records)
    if when and not any(map(passed, records)):
        text += ' | 편성 ' + when
    return text + (_as_listed(kg, node, records, spoken) or _as_filed(kg, node, records, spoken, dept, judged))


def _unlisted(kg, courses, spoken):
    """질문에 이름이 그대로 나온, 편성표에 없는 내 과목 {이름: [기록]}. 다른 이름 안의 글자로 세지 않게 긴 이름부터 찾는다."""
    text, out = requirement_values._n(spoken), {}
    listed = {requirement_values._n(node['name']) for node in kg.courses.values()}
    codes = {node['attrs'].get('code') for node in kg.courses.values()}
    for course in sorted(courses, key=lambda c: -len(requirement_values._n(c.get('과목명')))):
        name = requirement_values._n(course.get('과목명'))
        if len(name) < 3 or name in listed or course.get('학수번호') in codes:
            continue
        if course['과목명'] in out:
            out[course['과목명']].append(course)
        elif name in text:
            out[course['과목명']] = [course]
            text = text.replace(name, '|')
    return out


def asked_courses(kg, sel, student_state, courses, spoken, judged):
    """→ {과목 이름: 값}. 짚은 과목이 없거나 너무 많으면 빈 dict."""
    out = {}
    linked = [kg.courses[x] for x in dict.fromkeys(sel.get('courses') or []) if x in kg.courses]
    if len(linked) <= my_record.MAX_COURSES:
        dept = (student_state.get('transcript') or {}).get('department') if isinstance(student_state, dict) else None
        for node in linked:
            out[node['name']] = _listed_course(kg, node, courses, spoken, dept, judged)
    mine = _unlisted(kg, courses, spoken)
    if len(mine) + len(out) <= my_record.MAX_COURSES:
        for name, records in mine.items():
            out[name] = ' / '.join(map(_record, records)) + ' | %s년 %s 편성표에 없는 과목' % (
                kg.curriculum['연도'],
                kg.curriculum['학과'],
            )
    return out
