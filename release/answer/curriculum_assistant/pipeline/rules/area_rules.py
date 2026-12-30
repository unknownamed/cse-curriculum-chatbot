"""교양 영역과 과목 묶음에 대한 질문.

이 파일은 고르기 결과를 넓히거나 바로잡는 일(siblings, unsaid_area)과 영역·과목의 목록을 답하는 일을 맡는다.
나머지는 뜻에 따라 나눠 두었고, 다른 파일은 모두 area_rules를 거쳐 부른다.
  area_left_rules: 학생이 '이것만 남았다'고 말한 영역과 과목
  area_done_rules: 영역이 채워졌는지, 더 들은 학점이 어디로 가는지
  area_field_rules: 계열 표시, 수강제한, 개설학과·관련학과"""

import re
import unicodedata

from . import course_rules, follow_up_rules, requirement_rules, student_type_rules
from ..added_documents.base_curriculum import base_only, unchanged
from .area_done_rules import (
    any_area,
    balance_too,
    each_area,
    few_areas,
    finished,
    nth_area,
    old_area,
    over_area,
    over_choice,
    overflow,
    sport_ge,
)
from .area_field_rules import (
    ai_field,
    ai_short,
    field,
    field_line,
    limited,
    limited_more,
    marked,
    marked_pick,
    not_ours,
    only_these,
    opened_by,
    opening,
    related_area,
    restricted,
)
from .area_left_rules import areas_to_go, only_left
from .shared import CREDIT_Q, TERMS, answer_with, area_key, flat, number_text

__all__ = [
    'ai_field',
    'ai_short',
    'any_area',
    'area_rank',
    'areas',
    'areas_to_go',
    'balance_too',
    'by_value',
    'credit_area',
    'each_area',
    'every_area',
    'few_areas',
    'field',
    'field_line',
    'finished',
    'from_before',
    'limited',
    'limited_more',
    'list_row',
    'marked',
    'marked_pick',
    'not_ours',
    'nth_area',
    'old_area',
    'only_left',
    'only_these',
    'opened_by',
    'opening',
    'over_area',
    'over_choice',
    'overflow',
    'related_area',
    'restricted',
    'siblings',
    'some',
    'sport_ge',
    'sports',
    'type_rule',
    'unsaid_area',
]

# 고르기 결과를 넓히거나 바로잡기


def siblings(kg, sel, utterance):
    """고르기 결과를 차례로 바로잡고, 번호로 이어진 과목을 함께 말했으면('산학캡스톤 1이랑 2 차이가 뭐야') 빠진 번호의 과목을 더한다."""
    follow_up_rules.about_bot(kg, sel, utterance)
    if not student_type_rules.need_no_type(kg, sel, utterance):
        student_type_rules.not_that_type(kg, sel, utterance)
    student_type_rules.short_type(kg, sel, utterance)
    over_choice(kg, sel, utterance)
    student_type_rules.widen_reading(kg, sel, utterance)
    type_rule(kg, sel, utterance)
    requirement_rules.requirements(kg, sel, utterance)
    _add_numbered_siblings(kg, sel, utterance)


# 이어 말한 번호 둘('1이랑 2', 'I·II')
_PAIR = re.compile(
    r'(?<![0-9A-Za-z])([1-4]|I{1,3}|IV)\s*(?:이?랑|하고|과|와|,|/|·|및|&)\s*([1-4]|I{1,3}|IV)(?![0-9A-Za-z])(?!학점|과목)(?!\s*(?:학년|학기|번|개|명|년|월|시|분|일|주|차(?!이)|영역|쪽|호))'
)

_NUM = {'I': '1', 'II': '2', 'III': '3', 'IV': '4'}


def _numbered(name):
    """'산학캡스톤디자인1' → 이름과 번호를 나눈 match(1: 이름, 2: 번호). 번호가 없는 이름이면 None."""
    return re.fullmatch(r'(.*?[^0-9IV\s])\s*([1-4]|I{1,3}|IV)', _normal(name))


def _normal(text):
    """'Ⅰ'을 'I'로 바꾸는 것처럼 모양이 다른 글자를 하나로 맞춘 글."""
    return unicodedata.normalize('NFKC', str(text or ''))


def _add_numbered_siblings(kg, sel, utterance):
    """고른 과목과 번호만 다른 과목 가운데, 질문이 번호로 말했거나('1이랑 2') 풀이에 이름이 그대로 적힌 것을 더한다."""
    codes = sel.get('courses') or []
    m = _PAIR.search(_normal(utterance))
    said_numbers = {_NUM.get(v, v) for v in m.groups()} if m else set()
    read = _normal(sel.get('question_resolved'))
    more = []
    for code in codes:
        picked = _numbered((kg.courses.get(code) or {}).get('name'))
        if not picked:
            continue
        for other_code, course in kg.courses.items():
            other = _numbered(course['name'])
            if not other or other[1] != picked[1] or other_code in codes or other_code in more:
                continue
            if {_NUM.get(picked[2], picked[2]), _NUM.get(other[2], other[2])} == said_numbers or re.search(
                r'(?<![가-힣A-Za-z0-9])' + re.escape(_normal(course['name'])) + r'(?![0-9IV])', read
            ):
                more.append(other_code)
    if more:
        sel['courses'] = [*codes, *more]
        sel['이어 말한 번호의 과목'] = more


def type_rule(kg, sel, utterance):
    """'친구가 2023년에 재입학도 했대' — 학생 유형에 걸린 규정을 골랐는데 질문이 말한 유형의 예외 규정이 빠졌으면 더한다. '재입학 없이'처럼 아니라고 한 말은 다루지 않는다."""
    nodes, text = list(sel.get('nodes') or []), str(utterance or '')
    covered = {
        student_type
        for n in nodes
        if (kg.nodes.get(n) or {}).get('kind') == '규정'
        for student_type in kg.targets(n, '적용 대상') + kg.targets(n, '예외 적용 대상')
    }
    if not covered:
        return
    for i, node in kg.nodes.items():
        name = node['name']
        if (
            node['kind'] != '학생 유형'
            or i in covered
            or len(name) < 3
            or not name.endswith('생')
            or name[:-1] not in text
            or re.search(re.escape(name[:-1]) + r'.{0,10}?(?:없|않|아니|안\s*(?:했|하|한))', text)
        ):
            continue
        more = [r for r in kg.sources(i, '예외 적용 대상') if kg.nodes[r]['kind'] == '규정' and r not in nodes]
        if 0 < len(more) <= 2:
            sel['nodes'] = nodes = nodes + more
            sel['함께 넣은 학생 유형 규정'] = more


def unsaid_area(kg, sel, said):
    """'(ai 교양 추천) 2학기에만 하는 것도 있어?' — 이름으로 찾는 조회문에 질문도 풀이도 말하지 않은 영역 조건이 붙어 있으면 그 조건을 뺀다."""
    query = sel.get('cypher')
    if (
        not isinstance(query, str)
        or not re.search(r'\.이름\s+CONTAINS', query)
        or re.search(r'\bOR\b[^()]*\.영역|\.영역\s*(?:=|CONTAINS)\s*\'[^\']*\'\s*OR\b|\bNOT\b[^()]{0,20}\.영역', query)
    ):
        return
    m = re.search(r"\s+AND\s+(\w+)\.영역\s*=\s*'([^']+)'|(?<=WHERE)\s+(\w+)\.영역\s*=\s*'([^']+)'\s+AND", query)
    if not m or len(re.findall(r'\.영역', query)) != 1:
        return
    area = _letters(m[2] or m[4])
    told = _letters(' '.join(map(str, said or [])) + ' ' + str(sel.get('question_resolved') or ''))
    if area[:3] in told or '영역' in told:
        return
    sel['cypher'] = query[: m.start()] + ('' if m[2] else ' ') + query[m.end() :]
    sel['말하지 않은 영역 조건을 뺌'] = m[2] or m[4]
    if area[:3] in _letters(sel.get('cypher_meaning')):  # 조회 설명에도 그 영역이 적혀 있으면 풀이로 바꾼다
        sel['cypher_meaning'] = str(sel.get('question_resolved') or '')


def _letters(text):
    """한글·영문·숫자만 남긴 글."""
    return re.sub(r'[^가-힣A-Za-z0-9]', '', str(text or ''))


# 영역의 과목 목록


def by_value(kg, sel, pids):
    """고른 영역의 과목 가운데 질문이 말한 칸 값인 것('인문예술 중에 핵심역량이 창의인 과목')을 학기별로 나눠 적은 줄들. pids: {칸 ID: [말한 값]}."""
    rows = []
    areas_picked = [n for n in sel.get('nodes') or [] if (kg.nodes.get(n) or {}).get('kind') == '영역']
    for area in areas_picked[:2]:
        courses = [
            kg.nodes[c]
            for c in dict.fromkeys(kg.sources(area, '속함', '채울 수 있음'))
            if (kg.nodes.get(c) or {}).get('kind') == '과목'
        ]
        if not courses:
            continue
        for pid, values in pids.items():
            for value in values:
                hits = [c for c in courses if value in (kg.column_value(c['id'], pid) or [])]
                if len(hits) > 45:
                    continue
                column = re.sub(r'\s*\[.*', '', kg.column_names(courses[0]['id']).get(pid) or '핵심역량')
                rows.append(
                    {
                        '계산': '%s 과목 가운데 원문 표의 %s 칸이 %s인 것' % (kg.name(area), column, value),
                        '과목 수': len(hits),
                        '개설학기로 나누면': {
                            term: '%d과목: %s' % (len(names), ', '.join(sorted(names)))
                            for term, names in sorted(_by_term(hits).items())
                        },
                    }
                )
    return rows


def _by_term(courses):
    """과목들을 개설학기로 나눈 {'1학기': [과목 이름]}."""
    out = {}
    for c in courses:
        term = str(c['attrs'].get('term') or '')
        out.setdefault('·'.join(TERMS.get(re.sub(r'\s+', '', term)) or [term or '-']), []).append(c['name'])
    return out


def areas(kg, n):
    """이 항목과 그래프에서 바로 이어진 모든 항목."""
    return {e['src_node'] for e in kg.inn[n]} | {e['dst_node'] for e in kg.out[n]}


@base_only(unchanged(2))
def every_area(kg, sel, groups):
    """교양과 전공을 함께 골랐는데 과목 목록에 한쪽만 있으면, 고른 영역의 빠진 과목을 이수구분별로 더한 목록. groups: {이수구분: [과목]}."""
    if not groups or sel.get('cypher'):
        return groups
    from ..knowledge.evidence_expander import area_courses, names

    listed = {label for labels in groups.values() for label in labels}
    more = {}
    for area in sel.get('nodes') or []:
        if area not in kg.nodes or kg.nodes[area]['kind'] != '영역':
            continue
        for c in area_courses(kg, area):
            label = next(iter(names(kg, [c])), None)
            if label and label not in listed:
                kind = str(kg.nodes[c]['attrs'].get('classification') or kg.name(area))
                more.setdefault(kind, set()).add(label)
    if not more:
        return groups
    return {**groups, **{kind: sorted(labels) for kind, labels in sorted(more.items()) if kind not in groups}}


_SOME = re.compile(
    r'(?:몇|두세|서너|한두|두어)\s*(?:개|과목|가지)\s*만|(?:하나|두\s*개|세\s*개|3\s*개|5\s*개)만\s*(?:골라|추천|알려|찍어)|아무거나\s*(?:몇|하나|추천|골라)'
)


def some(user, sel, said):
    """'1학기에 여는거 몇개만 알려줘' — 개수를 묻는 말이 아니라 몇 과목만 골라 달라는 말로 풀이를 바꾼다."""
    question = said[-1]
    if (
        not _SOME.search(question)
        or not re.search(r'알려|추천|골라|말해|보여|찍어|줘|주세요', question)
        or '골라 이름' in str(user.get('질문 풀이'))
    ):
        return user
    m = re.search(r'(하나|두\s*개|세\s*개|3\s*개|5\s*개)만', question)
    count = {'하나': '1', '두개': '2', '세개': '3', '3개': '3', '5개': '5'}.get(flat(m[1]) if m else '', '3~5')
    read = re.sub(r'\s*(?:이|은|가)?\s*몇\s*(?:개|과목)인지.*$', ' ', str(sel.get('question_resolved') or ''))
    return dict(
        user,
        **{
            '질문 풀이': '%s — %s 이 조건에 맞는 과목을 %s개만 골라 이름을 알려 달라는 말이다. 개수를 묻는 말이 아니므로 전체 개수나 전체 목록은 쓰지 않는다'
            % (question.strip(), read, count)
        },
    )


def list_row(kg, user, what, cs, read, **more):
    """과목 목록을 답으로 넣은 작성 입력. what: 무엇의 목록인지, cs: 과목들, read: 질문 풀이, more: 함께 적을 칸."""
    listed = ', '.join(
        '%s(%s학점, %s)' % (c['name'], number_text(c['attrs'].get('credits') or 0), _term(c)) for c in cs
    )
    return answer_with(user, what, '%d과목 — %s' % (len(cs), listed) if cs else '없음', read, **more)


def _term(course):
    """'1학기', '1·2학기'. 다른 값이면 적힌 그대로."""
    term = str(course['attrs'].get('term'))
    return {'1': '1학기', '2': '2학기', '1,2': '1·2학기'}.get(term, term)


def sports(kg, user, sel, said, judged):
    """'균교중에 운동하는 과목있어?' — 앞 단계가 찾아 둔 체육 과목(sel['체육 과목'])을 목록으로 답한다."""
    if sel.get('체육 과목') is None:
        return user
    return list_row(
        kg,
        user,
        '교양 가운데 체육 과목(관련학과 칸이 체육)',
        [kg.courses[i] for i in sel['체육 과목']],
        '운동하는 과목이 있는지, 무엇인지 묻는다',
        이수구분='모두 균형교양 인문예술 영역',
    )


def from_before(kg, user, sel, said, judged):
    """'(균교 중에 운동하는 과목?) 2학기에만 열리는건 뭐임' — 앞 답의 과목에서 거른 것(sel['앞 목록에서'])을 목록으로 답한다."""
    kept = sel.get('앞 목록에서')
    if not kept:
        return user
    return list_row(
        kg,
        user,
        '앞 답에 나온 과목 가운데 %s' % kept['조건'],
        [kg.courses[i] for i in kept['과목']],
        '앞에서 말한 과목들 가운데 %s을 묻는다' % kept['조건'],
    )


def _area_name(course):
    """과목의 영역 칸에서 앞의 번호를 뺀 이름('2.인문예술' → '인문예술')."""
    return re.sub(r'^\d+\.?', '', str(course['attrs'].get('area')))


def credit_area(kg, user, sel, said, judged):
    """'(균교 인문예술 영역 과목?) 뭐뭐 있는데 2학점짜리' — 앞에서 정한 균형교양 영역 안에서 그 학점의 과목만 답한다."""
    question = said[-1]
    m = CREDIT_Q.search(question)
    areas_picked = [i for i in dict.fromkeys(sel.get('nodes') or []) if str(i).startswith('A.GE.BAL.')]
    if (
        sel.get('고침') != course_rules.credit_list.__name__
        or not m
        or len(areas_picked) != 1
        or len(said) < 2
        or not re.search(r'영역', ' '.join(said[-3:-1]))
    ):
        return user
    name = kg.nodes[areas_picked[0]]['name']
    courses = [
        c
        for c in kg.courses.values()
        if course_rules.kind_of(c) == '균형교양'
        and area_key(_area_name(c)) == area_key(name)
        and course_rules.credits_of(c) == float(m[1])
    ]
    if not courses or area_key(name) in area_key(question):
        return user
    return list_row(
        kg,
        user,
        '%s 영역의 %s학점 과목' % (name, m[1]),
        courses,
        '앞에서 말한 %s 영역의 %s학점짜리 과목이 무엇인지 묻는다' % (name, m[1]),
    )


def area_rank(kg, user, sel, said, judged):
    """'균형교양 네 영역 중에 고를 과목 제일 많은 데가 어디예요' — 영역마다 과목을 세어 가장 많거나 적은 영역을 답한다."""
    question = said[-1]
    m = re.search(r'(?:제일|가장|젤|최고로)\s*(?:과목\S{0,2}\s*)?(많|적)', question)
    if (
        not m
        or not re.search(r'균형|균교|영역', question)
        or not re.search(r'과목|고를|선택지|강의|수업', question)
        or re.search(r'기초|확대|학점|전공|내가|제가|들은|들었', question)
    ):
        return user
    counts = {}
    for c in kg.courses.values():
        if course_rules.kind_of(c) == '균형교양' and c['attrs'].get('area'):
            counts[_area_name(c)] = counts.get(_area_name(c), 0) + 1
    if len(counts) != 4:
        return user
    order = sorted(counts.items(), key=lambda x: -x[1])
    return answer_with(
        user,
        '균형교양 영역마다 편성된 과목 수',
        '%s — %d과목' % (order[0] if m[1] == '많' else order[-1]),
        '고를 과목이 가장 %s은 균형교양 영역을 묻는다' % m[1],
        영역별_과목_수=', '.join('%s %d과목' % x for x in order),
    )
