"""이전 학번: 19쪽 경과조치의 학점과 해제된 요건, 학번끼리의 차이, 괄호 안 연도의 뜻.

세 자리에서 쓴다. 고르기 뒤에는 고르기 결과(sel)를 제자리에서 고치고(unsaid_year, old_requirement, year_back, own_clauses, as_shown),
근거를 모은 뒤에는 작성 입력(note)에 그 학번의 값을 더하고(mark_conditions, entrant, own_note, cohort_credits),
마지막으로 맞는 질문이면 프로그램이 정한 답을 넣은 작성 입력(user)을 돌려준다. 맞지 않으면 받은 그대로다.
"""

import re

from . import area_rules, course_rules, credit_rules, requirement_rules, table_rules
from ..added_documents.base_curriculum import base_only, unchanged
from .shared import (
    ANSWER_FIRST,
    PEOPLE,
    add_row,
    answer_with,
    bare,
    courses_in_order,
    flat,
    is_current_curriculum,
    number_text,
    put_row,
)


def _old_rows(note):
    """이전 학번 학생에게 적용되는 19쪽 경과조치 줄들."""
    tables = [
        item['값']
        for item in note.get('근거') or []
        if isinstance(item, dict) and item.get('종류') == '원문 표 대조' and isinstance(item.get('값'), dict)
    ]
    return [
        row
        for table in tables
        for key, rows in table.items()
        if key.startswith('이 연도 구간의') and isinstance(rows, list)
        for row in rows
        if isinstance(row, dict)
    ]


def _clause_name(name):
    """경과조치 조항의 이름에서 맨 앞의 '[구간]'을 뗀 것."""
    return re.sub(r'^\[[^\]]*\]\s*', '', name)


def _dated_clauses(kg):
    """이름에 '(2012~2016학년도)'처럼 연도가 적힌 경과조치 조항 — [(항목, 연도를 찾은 match)]."""
    found = [
        (n, re.search(r'\((\d{4})~(\d{4})학년도\)', str(n.get('name'))))
        for n in kg.nodes.values()
        if str(n.get('id')).startswith('TI.')
    ]
    return [(n, span) for n, span in found if span]


def _dated_clauses_in(kg, text):
    """그 가운데 글이 말한 요건(현장실습·한국사)의 조항."""
    return [
        (n, span)
        for n, span in _dated_clauses(kg)
        if any(word in flat(text) and word in flat(n['name']) for word in ('현장실습', '한국사'))
    ]


def _released_name(clause):
    """'[구간] 현장실습 4학점 이수 해제(2012~2016학년도)' → '현장실습 4학점'."""
    return re.sub(r'^\[[^\]]*\]\s*|\s*(?:이수\s*)?해제\(.*$', '', str(clause['name'])).strip()


# 전공 합계가 아니라 그 일부나 다른 학점을 이르는 말
_PART_OF_MAJOR = r'필수|선택|전필|전선|심화|최소\s*전공|졸업\s*학점'

# 질문 풀이가 전공 학점의 크기나 기준이 같은지를 물은 꼴
_ASKS_MAJOR_TOTAL = re.compile(
    r'전공(?:\s*(?:총|최소|졸업|이수|필요|요구|전체|기준))*\s*학점(?:\s*(?:요건|기준|수|총합|합계|총량))*(?:은|는|이|가|을|를)?\s*(?:(?:각각|총|모두|최소|합쳐서?)\s*)*(?:몇\s*학점(?:인지|이나|이상인지|이\s*필요한지)?|얼마(?:인지|나\s*되는지|나)?|무엇인지)?(?:을|를|도)?\s*(?:묻|문의|질문|알려|확인(?!할\s*수|하는\s*(?:방법|곳)|해\s*주)|궁금)'
    r'|전공(?:을|은|는|이|과목을)?\s*(?:(?:총|최소|모두|각각|합쳐서?)\s*)*(?:몇\s*학점|얼마나)[^.,]{0,14}(?:하는지|되는지|필요한지|남았는지|인지)'
    r'|전공\s*\d+\s*학점을?\s*(?:모두\s*|다\s*)?(?:채워야|이수해야|들어야)\s*하는지|전공(?:\s*(?:최소|이수|총))*\s*학점(?:\s*(?:요건|기준))?이\s*[^.,]{0,14}(?:동일한|같은|다른)지'
)

# '한 학기에 전공 몇 학점까지 들을 수 있어?'처럼 졸업에 필요한 전공 학점이 아닌 것
_OTHER_MAJOR_LIMIT = r'복수|부전공|타과|한\s*학기|학기\s*(?:당|마다)|학점\s*까지\s*(?:들을\s*수|들어도|인정|신청|수강|가능)|(?:과목|수업)\s*(?:하나|당|마다|한\s*개)'

_NOT_MAJOR_TOTAL = re.compile(
    _OTHER_MAJOR_LIMIT
    + r'|필수|선택|전필|전선|인정|초과|까지\s*이수할\s*수|최대|(?:다른|타)\s*(?:학과|전공)|이유|왜|학기\s*까지|학년[^.]{0,8}까지'
)


def old_major(kg, note, sel):
    """'(19학번) 졸업하려면 전공 몇 학점 들어야 돼?' — 19쪽 표에는 전공 합계 칸이 없으므로, 전공필수·전공선택 두 칸을 더한 값을 계산의 첫 줄로 넣는다."""
    q, reading = str(note.get('질문') or ''), re.sub(r'단일\s*전공', ' ', str(note.get('질문 풀이') or ''))
    table, nodes = requirement_rules.requirement_table(kg), sel.get('nodes') or []
    if not _asks_major_total(q, reading, table.get('전공') in nodes):
        return note
    # '교양이랑 전공 각각 몇 학점' — 고르기가 교양 요건도 골랐으면 같은 줄에 함께 적어 교양이 빠지지 않게 한다
    with_general = table.get('교양') in nodes and '교양' in q + reading
    for row in _old_rows(note):
        cells = row.get('원문 값') or {}
        if row.get('효과') != '소급 학점값' or not {'전공필수', '전공선택'} <= set(cells):
            continue
        must, elective = _first_number(cells['전공필수']), _first_number(cells['전공선택'])
        if not must or not elective:
            continue
        must, elective = int(must[1]), int(elective[1])
        general = _first_number(cells['교양']) if with_general and '교양' in cells else None
        accepted = (
            cells['전공선택'].get('최소전공인정학점') if isinstance(cells['전공선택'], dict) else None
        )  # 2021~2024 교육과정은 '57(35)'
        total = {
            '계산': '이 학생이 채워야 하는 %s전공 학점' % ('교양·' if general else ''),
            '답': '%s모두 %d학점 — 전공필수 %d학점 + 전공선택 %d학점%s(19쪽 표의 두 칸을 더한 값, 표에 전공 합계 칸은 따로 없음)'
            % (
                '교양 %s학점, 전공 ' % general[1] if general else '',
                must + elective,
                must,
                elective,
                '(최소전공인정학점 %s)' % accepted if accepted else '',
            ),
            '기준': [row.get('항목')],
        }
        return put_row(_no_sum_gap(note), total)
    return note


def _asks_major_total(q, reading, picked):
    """졸업에 필요한 전공 학점을 물었는가. '전공은요?'처럼 질문에 묻는 말이 없으면, 고르기가 전공 합계 요건을 골랐고(picked) 풀이도 그것을 묻는다고 적었는지로 안다."""
    if re.search(_PART_OF_MAJOR + '|' + _OTHER_MAJOR_LIMIT, q):
        return False
    if '전공' in q and re.search(r'몇|얼마|학점', q) and '교양' not in q:
        return True
    about_someone_else = PEOPLE.search(q) and not re.search(r'\d\s*학번', q)
    return (
        picked and _ASKS_MAJOR_TOTAL.search(reading) and not _NOT_MAJOR_TOTAL.search(reading) and not about_someone_else
    )


def _first_number(cell):
    """표 칸의 본값 맨 앞 숫자(match). 숫자가 아니면 None."""
    return re.match(r'\s*(\d+)', str(cell.get('본값') if isinstance(cell, dict) else cell))


def _no_sum_gap(note):
    """전공 합계를 셈해 준 턴에서는 근거의 '표에 없는 값(졸업학점·전공 합계 …)' 줄에서 전공 합계를 뺀다 — 셈한 값과 어긋나 보이지 않게."""

    def fix(line):
        if isinstance(line, str) and '표에 없는 값' in line:
            return re.sub(r'·\s*전공\s*합계(?=[·)])', '', line)
        return line

    def walk(x):
        if isinstance(x, dict):
            return {
                k: [fix(line) for line in v] if k == '원문이 정하지 않은 것' and isinstance(v, list) else walk(v)
                for k, v in x.items()
            }
        return [walk(v) for v in x] if isinstance(x, list) else x

    return dict(note, **{'근거': walk(note['근거'])}) if isinstance(note.get('근거'), list) else note


def waived(kg, note, sel):
    """'(19학번) 대학생활의설계 안 들었는데 지금이라도 들어야 돼?' — 기초교양·균형교양 이수 의무가 면제되는 학번이면, 물은 과목이 그 구분에 드는지 편성표에서 보고 의무가 아니라는 줄을 넣는다."""
    told = '%s %s' % (note.get('질문') or '', note.get('질문 풀이') or '')
    if not re.search(r'(?:들어|이수해|수강해|채워)야|안\s*(?:들|이수)|못\s*(?:들|이수)|꼭|필수|의무|반드시|면제', told):
        return note
    for row in _old_rows(note):
        kinds = [k for k in ('기초교양', '균형교양') if k in str(row.get('항목'))]
        if row.get('효과') != '이수 의무 면제' or not kinds:
            continue
        courses = [
            item['값']
            for item in note.get('근거') or []
            if isinstance(item, dict)
            and item.get('종류') == '과목'
            and isinstance(item.get('값'), dict)
            and item['값'].get('구분') in kinds
        ]
        if not 1 <= len(courses) <= 3:
            return note
        year = (note.get('연도 범위') or {}).get('교육과정 적용연도')
        names = '%s: ' % '·'.join(str(c.get('과목명')) for c in courses)
        only_some = len(courses_in_order(kg, note.get('질문'))) > len(courses)
        return put_row(
            note,
            {
                '계산': '물은 과목을 꼭 들어야 하는지',
                '답': '%s의무 아님 — 이 학생의 교육과정 적용연도%s에는 %s의 이수 의무가 면제됨(19쪽 경과조치). %s'
                % (
                    names if only_some else '',
                    '(%s)' % year if year else '',
                    '·'.join(kinds),
                    ', '.join('%s은(는) 편성표에서 %s' % (c.get('과목명'), c['구분']) for c in courses),
                ),
                '기준': [row.get('항목')],
            },
        )
    return note


def own_year(kg, note, sel):
    """'(나 19학번이야) 2026년 기준으로 교양 몇 학점이야?' — 물은 2026 기준과 별도로, 이 학생에게 적용되는 19쪽 경과조치의 값을 계산 끝에 덧붙인다."""
    skipped, q = sel.get('confirm_skipped') or {}, str(note.get('질문') or '')
    year, carried = skipped.get('본인 적용연도'), bool(skipped.get('이어 온 기준'))
    if carried and note.get('질문 풀이'):
        # '2026 교육과정 기준으로 알려줄 수 있어?' 다음의 '교양은?' — 앞에서 정한 기준을 풀이에 적는다
        note = dict(
            note,
            **{
                '질문 풀이': '%s — 앞에서 말한 대로 %s 교육과정 기준으로는 어떤지 묻는다. 그 기준의 값을 답하고, 이 학생 본인에게 적용되는 값이 따로 있으면 덧붙인다(적용받지 않는다는 이유로 값을 알려 주지 않는 것이 아님)'
                % (q.strip(), kg.curriculum['연도'])
            }
        )
    if type(year) is not int or '학점' not in q and not carried:
        return note
    from ..knowledge import evidence_expander

    kinds = [
        kind
        for kind, words in (
            ('교양', r'교양'),
            ('전공필수', r'전공\s*필수|전필|전공(?!\s*선택)'),
            ('전공선택', r'전공\s*선택|전선|전공(?!\s*필수)'),
        )
        if re.search(words, q)
    ]
    for t, m in evidence_expander.transition_effects(kg, (year, year))[1] if kinds else []:
        if kg.nodes[t]['attrs'].get('effect') != '소급 학점값':
            continue
        row = evidence_expander.transition_row(kg, t, m)
        cells = {k: str(x.get('본값') if isinstance(x, dict) else x) for k, x in (row.get('원문 값') or {}).items()}
        credits = [(k, cells[k]) for k in kinds if k in cells and re.match(r'\d', cells[k])]
        if credits:
            mine = {
                '계산': '이 학생 본인에게 적용되는 값(질문이 물은 %d 기준과 다름)' % kg.curriculum['연도'],
                '답': '%s — %d학년도 교육과정 적용, 19쪽 경과조치 표'
                % (' · '.join('%s %s학점' % x for x in credits), year),
                '기준': [row.get('항목')],
            }
            return dict(note, **{'계산': list(note.get('계산') or []) + [mine]})
    return note


def mark_conditions(kg, note, sel):
    """근거로 만든 작성 입력에 셈·대조 줄을 더하는 규칙들을 차례대로 적용하고, 조건이 붙은 과목 이름에는 그 조건을 붙인다."""
    note = requirement_rules.short_kind(note)
    for rule in (
        own_year,
        old_major,
        waived,
        requirement_rules.split_sum,
        requirement_rules.parts_enough,
        course_rules.other_grade,
        credit_rules.past_least,
        credit_rules.past_major,
        credit_rules.added,
        course_rules.season,
        course_rules.no_year,
        area_rules.each_area,
        course_rules.together,
        course_rules.asked_cells,
        table_rules.whole_rows,
        table_rules.table_itself,
    ):
        note = rule(kg, note, sel)
    note = course_rules.both_asked(table_rules.row_meaning(note))
    note = credit_rules.over_note(kg, note, sel)
    note = table_rules.direct_rows(kg, note, sel)
    if sel.get('앞 답의 과목'):
        note = put_row(note, sel['앞 답의 과목'])
    return _mark_conditional_courses(kg, note, sel)


def _mark_conditional_courses(kg, note, sel):
    """그 과목이 든 항목을 물었으면, 작성 입력에 나온 과목 이름 앞에 조건을 붙인다."""
    marks, homes = course_rules.conditional(kg)
    if not marks or not homes & set(sel.get('nodes') or []):
        return note
    longest_first = sorted(marks, key=len, reverse=True)
    pattern = re.compile('(?<![)가-힣])(' + '|'.join(re.escape(n) for n in longest_first) + ')')

    def walk(x):
        if isinstance(x, str):
            return pattern.sub(lambda m: marks[m.group(1)] + m.group(1), x)
        if isinstance(x, list):
            return [walk(v) for v in x]
        if isinstance(x, dict):
            return {k: walk(v) for k, v in x.items()}
        return x

    as_is = ('질문', '질문 풀이', '처리', '한 번에 물은 것(모두 답할 것)')
    return {k: (v if k in as_is else walk(v)) for k, v in note.items()}


def unsaid_year(kg, sel, said):
    """경과조치(19쪽)를 묻는데 학생이 학번을 말하지 않았으면, 질문 풀이에 붙은 '2026학번 기준으로'를 지운다. '2026학번이 아닌'처럼 조사가 붙은 말은 그대로 둔다."""
    from ..knowledge import evidence_expander

    year = str(kg.curriculum['연도'])
    if not any(n in kg.nodes and evidence_expander.transition_span(kg, n) for n in sel.get('nodes') or []):
        return
    if re.search(r'(?<!\d)(?:19|20)?\d\d\s*(?:학번|년|학년도)|신입생', ' '.join(str(t) for t in said if t)):
        return
    slots = sel.get('slots') or {}
    if slots.get('admission_year') or slots.get('curriculum_year'):
        return
    old = sel.get('question_resolved') or ''
    new = re.sub(
        year
        + r'\s*학번\s+기준(?:으로)?\s+|'
        + year
        + r'\s*학번\s+(?=(?:창원대\S*\s+)?(?:컴퓨터공학과|컴공|단일\s*전공|학생|신입생))',
        '',
        old,
    )  # '2026학번이 아닌'·'2026학번과'처럼 조사가 붙은 말은 그대로
    if new != old:
        sel['question_resolved'] = new
        sel['지운 학번'] = year


# 신입으로 입학했다는 말
_ENTERED = re.compile(
    r'(?<![편재])입학(?=\s*(?:했|한(?![테다])|하고|해서|하여|이에요|예요|이야|이고|이라|인데|입니다|생|$|[,.]))|신입(?:생|학)|새내기|(?:학번|년도?|올해|작년|이번)(?:으로|에)?\s*(?:\S+\s+){0,2}?들어(?:왔|온|와서)'
)

# 신입 입학이 아닌 길을 돌려 말한 것
_CAME_OTHERWISE = re.compile(
    r'[2-4]\s*학년\s*(?:으로|에)\s*(?:들어|입학|왔|온|오)|(?:다른|타)\s*(?:학교|대학|학과|과)\s*(?:에서|에\s*다니|다니|였|이었|출신)|타대|타과|전적\s*대|전문대|옮[겨긴길기]|다시\s*(?:들어|입학|다니|왔)|자퇴|(?:신입(?:생|학)?|새내기)\S{0,3}\s*(?:아니|아닌)'
)

_ASKS_EXCEPTION = re.compile(r'면제|예외|경우|누가|누구|사람|학생마다|안\s*들어도|안\s*해도')

# '새로 들어온 교양 과목 있어요?'는 학생이 아니라 과목 이야기
_NEWLY_ADDED = re.compile(r'들어온(?!\s*(?:신입|학생|1\s*학년|사람|새내기))')


def entrant(kg, note, sel, said):
    """'올해 26학번으로 입학했는데 교양은 최소 몇 학점?' — 신입으로 입학했다고 밝힌 학생에게는 편입생·전과생·재입학생에게만 걸린 조건 줄과 그 학생 유형 항목을 주지 않는다.

    그 유형이 걸린 규정을 고른 질문, 면제·예외·다른 학생을 묻는 질문, 대화에서 편입·전과·재입학을 말한 학생은 그대로 둔다.
    """
    from ..understanding import confirmation

    others = {
        n['name']: i
        for i, n in kg.nodes.items()
        if n['kind'] == '학생 유형' and n['name'] in confirmation._NOT_ADMISSION_NAMES
    }
    if not _says_new_student(kg, note, sel, said, others) or _picked_other_type(kg, sel, set(others.values())):
        return note
    items = []
    for item in note.get('근거') or []:
        if not isinstance(item, dict):
            items.append(item)
        elif item.get('종류') != '학생 유형' or item.get('항목') not in others:
            items.append(_without_other_types(item, others))
    links = [r for r in note.get('관계') or [] if not (isinstance(r, (list, tuple)) and set(map(str, r)) & set(others))]
    if items == note.get('근거') and links == (note.get('관계') or []):
        return note
    out = dict(note, **{'근거': items})
    if '관계' in note:
        out['관계'] = links
    return {k: v for k, v in out.items() if k != '관계' or v}


def _says_new_student(kg, note, sel, said, others):
    """학생이 신입으로 입학했다고 말했고, 다른 길로 들어왔다거나 예외를 묻는 말은 하지 않았는가."""
    from ..understanding import confirmation

    q, reading = str(note.get('질문') or ''), str(note.get('질문 풀이') or '')
    condition = (sel.get('active_student_condition') or {}).get('사용자 원문')
    if any(_CAME_OTHERWISE.search(str(t or '')) for t in list(said or []) + [q, condition]) or _NEWLY_ADDED.search(q):
        return False
    told = ' '.join([q, str(condition or '')])
    for c in kg.courses.values():
        if _ENTERED.search(c['name']):
            told = told.replace(c['name'], ' ')  # 과목 이름 속 말(신입생역량디딤돌)
    if not _ENTERED.search(told) or _ASKS_EXCEPTION.search(q) or _ASKS_EXCEPTION.search(reading):
        return False
    words = [name[:-1] for name in others]
    return not any(
        confirmation._affirmed(word, confirmation._norm(t), words)
        for word in words
        for t in list(said or []) + [q, reading]
    )


def _picked_other_type(kg, sel, type_nodes):
    """고르기가 편입·전과·재입학 학생이나 그 유형이 걸린 규정을 골랐는가."""
    return (sel.get('slots') or {}).get('student_type') in type_nodes or any(
        n in type_nodes or type_nodes & set(kg.targets(n, '적용 대상', '예외 적용 대상'))
        for n in sel.get('nodes') or []
        if n in kg.nodes
    )


def _without_other_types(item, others):
    """근거 항목에서 그 학생 유형들에게만 걸린 조건 줄을 뺀 것. 줄이 다 빠진 칸은 없앤다."""

    def only_others(row):
        if isinstance(row, dict):
            conditions = row.get('적용 조건')
        else:
            inside = (re.findall(r'\[조건:\s*([^\]]+)\]', str(row)) or [''])[-1]
            conditions = [x.strip() for x in inside.split(',') if x.strip()]
        return bool(conditions) and set(conditions) <= set(others)

    kept = {
        k: (
            [row for row in v if not only_others(row)]
            if k in ('원문이 정한 것', '원문이 정하지 않은 것') and isinstance(v, list)
            else v
        )
        for k, v in item.items()
    }
    return {k: v for k, v in kept.items() if v or not item.get(k)}


_COUNT_NAMES = {'한': 1, '두': 2, '세': 3, '네': 4, '다섯': 5, '여섯': 6, '일곱': 7, '여덟': 8, '아홉': 9, '열': 10}

# 요건으로 말한 횟수·학점('6번 해야 된다던데'). 학생이 이미 한 횟수('6번 했어')는 아니다
_SAID_COUNT = re.compile(
    r'(?<![\d.~∼\-])(\d{1,3}|%s)\s*(번|회|차례|학점)(?!\s*(?:째|짜리|중에|과목|문제))(?!\s*(?:이나|넘게|정도|이상|다|모두|씩|만)?\s*(?:을|를)?\s*(?:(?:들었|했|받았|이수했|채웠|땄|신청했|수강했)(?!다고|다던|다는|다며|다면|대)|(?:들은|받은|이수한|채운|딴)\s))'
    % '|'.join(_COUNT_NAMES)
)


def old_requirement(kg, sel, utterance):
    """'(심층상담 몇 번 했지) 그거 6번 해야 된다는 말 있던데' — 말한 횟수·학점이 지금 기준이 아니라 19쪽 경과조치가 해제한 옛 요건의 값이면, 그 조항도 근거로 고른다.

    고른 항목에 '과거 요건 해제'로 이어졌거나 질문이 그 요건의 이름을 말했을 때만 한다. 이전 학번·교육과정을 말한 질문은 표 대조에 그 조항이 이미 들어가므로 그대로 둔다.
    """
    slots, now = sel.get('slots') or {}, kg.curriculum['연도']
    if sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE') or any(
        v is not None and v not in (now, [now, now])
        for v in (slots.get('admission_year'), slots.get('curriculum_year'))
    ):
        return
    counts = _said_counts(kg, utterance)
    if not counts:
        return
    picked = list(sel.get('nodes') or []) + ['C.' + c for c in sel.get('courses') or []]
    told = re.sub(r'\s+', '', '%s %s' % (utterance, sel.get('question_resolved') or '')).upper()
    released = [
        t
        for t, n in kg.nodes.items()
        if n['kind'] == '경과조치 항목'
        and t not in picked
        and kg.applies(t)
        and '해제' in str(n['attrs'].get('effect'))
        and _released_value_said(kg, t, counts, picked, told)
    ]
    if released:
        sel['nodes'] = list(sel.get('nodes') or []) + released
        sel['옛 요건의 숫자'] = released


def _said_counts(kg, utterance):
    """질문이 요건으로 말한 횟수·학점 — {(6, '회'), (4, '학점')}. 과목 이름 끝의 숫자(산학캡스톤디자인2)는 세지 않는다."""
    numbered = [
        r'\s*'.join(map(re.escape, re.sub(r'\s+', '', c['name'])))
        for c in kg.courses.values()
        if re.search(r'\d$', c['name'])
    ]
    text = re.sub('|'.join(numbered or ['(?!)']), ' ', str(utterance or ''))
    return {
        (int(n) if n.isdigit() else _COUNT_NAMES[n], '학점' if unit == '학점' else '회')
        for n, unit in _SAID_COUNT.findall(text)
    }


def _released_value_said(kg, clause, counts, picked, told):
    """이 조항이 해제한 옛 요건의 값을 학생이 말했는가. 지금 기준에도 있는 수면 아니다."""
    linked = [d for d in kg.targets(clause, '경과조치가 같은 대상의 과거 요건 해제') if d in picked]
    for name, value in (kg.nodes[clause]['attrs'].get('values') or {}).items():
        m = re.match(r'\s*(\d+)\s*(회|번|학점)', str(value))
        old = (int(m[1]), '학점' if m[2] == '학점' else '회') if m else None
        if old not in counts or not linked and re.sub(r'\s+', '', str(name)).upper() not in told:
            continue
        if any(old[0] == v for d in linked for v in kg.nodes[d]['attrs'].values() if type(v) is int):
            continue
        return True
    return False


def year_back(kg, sel, q):
    """'내 학점 26 기준으로 다시 계산해달라고는 못해?' — 고르기가 학점으로 옮겼다가 연도로 되돌린 숫자(selection.parse)를, 질문 풀이의 '26학점'과 그 숫자 때문에 고른 경로에서도 바로잡는다."""
    years = [g for g in sel.get('연도로 되돌린 숫자') or [] if g['말'] in q]
    read = str(sel.get('question_resolved') or '')
    if any(_as_credits(g['수'], read) and not _as_credits(g['수'], q) for g in years):
        sel['풀이에서 되돌린 이름'] = {'앞': read, '뒤': None}
        sel['question_resolved'] = '%s — %s. 이수한 학점 수가 아니다' % (
            q.strip(),
            ', '.join('"%s": 연도를 말한다(%s)' % (g['말'].strip(), g['뜻']) for g in years),
        )
    if (
        years
        and sel.get('route') == 'PERSONAL'
        and sel.get('질문 대상') is None
        and not (sel.get('credit_observations') or sel.get('number_links') or sel.get('said_credits'))
        and not re.search(r'졸업\s*(?:\S{1,3}\s*)?(?:돼|되|될|가능|할\s*수)|판정', q)
    ):
        sel['route_from'] = 'PERSONAL'
        sel['route'] = 'LOOKUP'


def _as_credits(number, text):
    """글이 이 숫자를 학점으로 말했는가('26학점')."""
    return re.search(r'(?<![\d.])%s\s*(?:학점|점(?!수))' % number, text)


# '아예 안 들어도 돼?'
_WITHOUT_ANY = re.compile(
    r'(?:아예|전혀|한\s*번도|하나도|완전히?|그냥)\s*(?:안\s*(?:들|이수|받|해)|듣지\s*않|이수하지\s*않)|(?:안\s*(?:들어|이수해|받아|해)도|듣지\s*않아도|이수하지\s*않아도)\s*(?:되|돼|괜찮|상관)'
)


def released_requirement(note, sel):
    """'(심층상담 6회 해제) 그럼 아예 안 들어도 되는 건가요?' — 해제된 것은 그 요건이고, 그 뒤 남는 요건은 원문이 정하지 않았다는 답을 넣는다."""
    q = str(note.get('질문') or '')
    if not _WITHOUT_ANY.search(q) or re.search(r'\d\s*(?:번|회)|여섯\s*번', q):
        return note
    for item in note.get('근거') or []:
        table = item.get('값') if isinstance(item, dict) else None
        for clause in (table.get('이 연도 구간의 같은 주제 조항') if isinstance(table, dict) else None) or []:
            unsettled = [t for t in clause.get('원문이 정하지 않은 것') or [] if '해제 뒤' in str(t)]
            if clause.get('효과') == '이수 해제' and len(unsettled) == 1:
                what = ', '.join('%s %s' % kv for kv in (clause.get('원문 값') or {}).items())
                return put_row(
                    note,
                    {
                        '계산': '해제된 뒤 한 번도 이수하지 않아도 되는지',
                        '답': '원문이 정하지 않음 — 해제된 것은 "%s 이수" 요건임(이 요건은 채우지 않아도 됨). 해제된 뒤 따로 남는 이수 요건이 있는지는 적혀 있지 않아, 아예 이수하지 않아도 된다고도 이수해야 한다고도 확인할 수 없음'
                        % what,
                    },
                )
    return note


# '알아야 하는 거'·'바뀐 거 전부'처럼 넓게 묻는 말
_ASKS_BROADLY = re.compile(
    r'알아야|바뀐|바뀌|달라진|달라지|전부|(?:다|모두|싹)\s*(?:알려|말해|설명)|졸업\s*(?:요건|기준|조건|하려면)|(?:적용|해당)\S{0,3}\s*(?:거|것|내용|사항|건)'
)


def clauses(kg, sel):
    """이전 학번이면 (교육과정 적용연도, 그 연도 구간의 경과조치 항목 id들), 아니면 (None, [])."""
    y = (sel.get('slots') or {}).get('curriculum_year')
    if not isinstance(y, int) or y >= kg.curriculum['연도']:
        return None, []
    return y, [
        i
        for i, n in kg.nodes.items()
        if n['kind'] == '경과조치 항목'
        and (n['attrs'].get('year_from') or 9999) <= y <= (n['attrs'].get('year_to') or 0)
    ]


def own_clauses(kg, sel, q):
    """'2019학번이 알아야 하는 거 알려줘 뭐 바뀐 거 있나' — 이전 학번이 넓게 물으면 그 학번 구간의 경과조치 조항을 모두 고른다. 경과조치도 없는 해(2025)면 그 해를 적어 둔다. 고쳤으면 True."""
    if (
        sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE')
        or not _ASKS_BROADLY.search(q)
        or sel.get('courses')
        or re.search(r'교양|전공|전필|전선|영어|논문|상담|실습|MSC', q)
    ):
        return False
    year, items = clauses(kg, sel)
    if year is None:
        return False
    if not items:
        sel['경과조치도 없는 적용연도'] = year
        return True
    rules = [
        n
        for n, k in kg.nodes.items()
        if k['kind'] == '규정'
        and n.startswith('RU.T')
        and (k['attrs'].get('year_from') or 9999) <= year <= (k['attrs'].get('year_to') or 0)
    ]
    sel['nodes'] = [n for n in rules if n not in (sel.get('nodes') or [])] + (sel.get('nodes') or [])
    sel['넓게 물은 이전 학번'] = year
    return True


def own_note(kg, note, sel):
    """넓게 물은 이전 학번의 작성 입력에 그 구간의 조항을 하나씩 적는다(모두 답할 것). 경과조치도 없는 해(2025)는 자료에 없다는 것과 2026 기준으로는 안내할 수 있다는 것을 적는다."""
    if sel.get('경과조치도 없는 적용연도') and sel.get('route') in ('LOOKUP', 'NO_EVIDENCE'):
        year, now = sel['경과조치도 없는 적용연도'], kg.curriculum['연도']
        rows = [r for r in note.get('근거') or [] if not (isinstance(r, dict) and r.get('종류') == '요건 묶음')]
        return dict(
            note,
            **{
                '근거': rows
                + [
                    {
                        '항목': '%d학번의 졸업요건' % year,
                        '종류': '자료에 없는 것',
                        '원문이 정하지 않은 것': '%d학년도 교육과정의 졸업학점·교양·전공 학점·필수 과목. 19쪽 경과조치 표도 %d학년도 교육과정은 다루지 않음'
                        % (year, year),
                        '이 챗봇이 대신 할 수 있는 것': "참고로 '%d 기준으로 알려줘'라고 물으면 %d학년도 교육과정의 졸업요건을 안내한다(%d학번에게 적용되는 기준은 아님)"
                        % (now, now, year),
                    }
                ]
            }
        )
    if not sel.get('넓게 물은 이전 학번'):
        return note
    names = [_clause_name(kg.nodes[i]['name']) for i in clauses(kg, sel)[1]]
    note = dict(
        note,
        **{'근거': [r for r in note.get('근거') or [] if not (isinstance(r, dict) and r.get('종류') == '요건 묶음')]}
    )  # 값이 빈 '졸업요건 전체' 항목은 근거가 없다는 뜻으로 읽힐 수 있어 뺀다
    names = [n for n in names if not re.search(r'아래와 같이|^\*', n)]
    ordered = {}
    for k, v in note.items():
        ordered[k] = v
        if k == ('질문 풀이' if '질문 풀이' in note else '질문'):
            ordered[
                '%d학번에게 적용되는 졸업 기준과 바뀐 것(19쪽 경과조치, 모두 답할 것)' % sel['넓게 물은 이전 학번']
            ] = names
    return ordered


@base_only(unchanged(1))
def cohort_credits(kg, user, sel, q):
    """이전 학번 성적표 대화의 '원래 내 학번 기준으로 판정해줘' — 판정하지는 않되, 19쪽에 있는 그 학번의 학점을 작성 입력에 더한다."""
    record = user.get('이수 내역')
    if (
        not isinstance(record, dict)
        or not str(record.get('결론') or '').startswith('판정하지 않')
        or not re.search(r'기준|요건|졸업|적용|판정', str(q or ''))
        or re.search(r'논문', str(q or ''))
    ):
        return user
    _year, items = clauses(kg, sel)
    rows = [_clause_name(kg.nodes[i]['name']) for i in items if kg.nodes[i]['attrs'].get('effect') == '소급 학점값']
    if not rows:
        return user
    return dict(
        user,
        **{
            '이 학번의 19쪽 경과조치 학점(판정하지 않는다고 밝힌 뒤 이 값은 자료에 있다고 알려 줌. 학생의 학점과 견주지는 않음)': rows
        }
    )


# '2026 기준으로 알려줘'
_SHOW_CURRENT = re.compile(
    r'(?<!\d)(?:20)?26\s*(?:학번|학년도|년도|년)?\s*(?:신입생|입학생)?\s*(?:(?:교육|교과)\s*과정|졸업)?\s*(?:요건|기준|거|것|걸)?\s*(?:으로|로|이라도|라도|은|는|이|가|을|를)?\s*(?:(?:그냥|한번|좀|일단|졸업\s*(?:요건|기준)|요건)\S{0,2}\s*){0,3}(?:알려|보여|말해|설명|안내|뭔데|뭐야|뭐예요|어떻게|어떤데|얼마)'
)


def as_shown(kg, sel, said):
    """25학번이 '그럼 2026 기준으로 알려줘'라고 청하면, 학번 조건을 떼고 2026 교육과정의 값을 참고로 보여 주게 한다. 적용되는지·바뀌는지를 물은 말은 그대로 둔다. 고쳤으면 True."""
    from ..understanding import said_courses

    q = str(said[-1])
    slots = sel.get('slots') or {}
    own_year_said = slots.get('admission_year') or slots.get('curriculum_year')
    now = kg.curriculum['연도']
    if (
        sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE', 'PERSONAL')
        or not own_year_said
        or str(own_year_said) == str(now)
        or not _SHOW_CURRENT.search(q)
        or re.search(r'적용|바뀌|바꾸|말고|차이|비교|다른|친구|선배|후배', q)
        or said_courses.asks_current(said)
    ):
        return False
    prior = kg.by_role('prior_students')
    sel['학번 칸'] = {
        'slots': dict(slots),
        'active_student_condition': sel.get('active_student_condition'),
        'confirmed': sel.get('confirmed'),
    }
    sel['slots'] = {
        k: v
        for k, v in slots.items()
        if k not in ('admission_year', 'curriculum_year') and not (k == 'student_type' and v == prior)
    }
    for k in ('active_student_condition', 'confirmed', 'confirmed_transfer'):
        sel.pop(k, None)
    kept = [
        n
        for n in sel.get('nodes') or []
        if n in kg.nodes and kg.nodes[n]['kind'] not in ('규정', '경과조치 항목', '학생 유형')
    ]
    if not kept and not sel.get('courses'):
        kept = [n for n in (kg.by_role('grad_overview'),) if n]
    sel.update(route='LOOKUP', nodes=kept)
    sel['참고로 보여 줄 기준'] = own_year_said
    sel['question_resolved'] = (
        '%d학년도 교육과정 기준으로는 어떤지 참고로 알려 달라고 한다(%s). 답의 마지막 문장에는 이 학생(%s학번)에게 실제로 적용되는 교육과정은 다를 수 있다고 적는다.'
        % (now, requirement_rules.topic(said), own_year_said)
    )
    return True


def not_mine(user, sel):
    """'(18학번) 26학번 기준으로 치면 얼마나 모자라' — 답의 마지막에 본인에게 적용되는 기준은 다를 수 있다고 쓰게 한다."""
    own = sel.get('본인은 다른 학번')
    if not own or '다를 수' in str(user):
        return user
    return dict(
        user,
        **{
            '질문 풀이': '%s — 답의 마지막 문장에는 "이 값은 2026 교육과정 기준이고, %d학번인 본인에게 실제로 적용되는 기준은 다를 수 있습니다."라고 쓴다'
            % (str(user.get('질문 풀이') or user.get('질문') or '').strip(), own)
        }
    )


def still_there(kg, user, sel, q):
    """2002~2007학번이 이제 졸업하는 경우: 2012년 2월은 이미 지났으므로 2008학년도 교육과정이 적용된다는 답을 넣는다."""
    year = (sel.get('slots') or {}).get('admission_year')
    if (
        type(year) is not int
        or not 2002 <= year <= 2007
        or not re.search(r'이제|이번에|올해|내년|곧|아직|졸업하려|졸업할|복학|재입학|지금', q)
        or not re.search(r'(?:년도|연도|교육\s*과정|기준)', q)
    ):
        return user
    return add_row(
        user,
        {
            '계산': '%d학번으로 이제 졸업하는 학생의 교육과정 적용연도' % year,
            '답': '2008학년도 교육과정 — 2002~2007 교육과정 학생 가운데 2012년 2월 이후 졸업대상자는 2008학년도 교육과정을 적용(19쪽)하는데, 이제 졸업하면 2012년 2월 이후임',
        },
        '%s — %s' % (q.strip(), ANSWER_FIRST),
    )


def capstone(user, sel, q):
    """'11학번인데 캡스톤2 안 들어도 되나요?' — 2002~2012 교육과정 적용 학생은 산학캡스톤디자인2를 들어야 한다는 답을 넣는다."""
    year = (sel.get('slots') or {}).get('admission_year')
    if (
        type(year) is not int
        or not 2002 <= year <= 2012
        or not re.search(r'캡스톤|캡디|산캡|capstone', q, re.I)
        or not re.search(r'안\s*들어도|들어야|이수해야|필수|꼭|해야', q)
        or re.search(r'같은|똑같|1\s*(?:은|는|도)|언제|몇', q)
    ):
        return user
    return add_row(
        user,
        {
            '계산': '%d학번이 산학캡스톤디자인2를 들어야 하는지' % year,
            '답': '들어야 함 — 2002~2012 교육과정 적용 학생이 Capstone Design2를 이수하지 않았으면 산학캡스톤디자인2를 꼭 이수해야 함(19쪽). 옛 Capstone Design2를 이미 이수했다면 이 규정에 걸리지 않음',
        },
        '%s — %s' % (q.strip(), ANSWER_FIRST),
    )


# 요건이 해제되는지, 채워야 하는지 묻는 말
_ASKS_RELEASE = re.compile(
    r'해제|해당|면제|적용|해야|들어가|들어도|구간|걸려|걸리|의무|필요|안\s*(?:들|듣|해)|못\s*(?:채|들|했)|풀리|풀렸'
)


def outside_paren(kg, user, sel, said, judged):
    """'(05학번) 현장실습 4학점 해제도 저한테 해당돼요?' — 입학연도가 해제 조항의 괄호 안 연도에 들지 않으면, 보통 해제 대상이 아닌 것으로 본다는 답을 넣는다."""
    q, table = str(said[-1]), _cohort_table(user) or {}
    year = (sel.get('slots') or {}).get('admission_year')
    read = q + ' ' + str(sel.get('question_resolved') or '')
    if (
        type(year) is not int
        or year >= kg.curriculum['연도']
        or not table
        or table.get('이 연도 구간의 같은 주제 조항')
        or not _ASKS_RELEASE.search(read)
        or re.search(
            r'설계|MSC|전문\s*교양|심층|캡스톤|capstone|학과\s*지정|전공|뜻|의미|기준이|입학\S*\s*기준|몇\s*학년도|몇\s*학번|어느\s*(?:학번|학년도|해)|언제',
            q,
            re.I,
        )
    ):
        return user
    clauses_asked = _dated_clauses_in(kg, read)
    if len(clauses_asked) != 1:
        return user
    clause, span = clauses_asked[0]
    told = q + ' '.join(str(x) for x in said)
    if int(span[1]) <= year <= int(span[2]) or str(year) not in told and str(year)[2:] not in told:
        return user
    sel['보통 이렇게 봄'] = '괄호 연도'
    return answer_with(
        user,
        '%d학번이 "%s" 해제 대상인지' % (year, _released_name(clause)),
        '보통 해제 대상이 아닌 것으로 봄 — 해제 조항에 적힌 연도(%s~%s학년도)를 보통 입학연도로 보는데 %d년 입학은 그 안에 들지 않음. 이 연도의 뜻은 교육과정 자료에 설명이 없고, %d학번이 이 요건을 실제로 채워야 하는지도 자료에 적혀 있지 않음'
        % (span[1], span[2], year, year),
        '이 해제가 %d학번에게도 해당되는지 묻는다' % year,
    )


def _cohort_table(user):
    """근거 가운데 '연도별 경과조치' 항목의 값. 없으면 None."""
    item = next(
        (
            x
            for x in user.get('근거') or []
            if isinstance(x, dict) and x.get('항목') == '연도별 경과조치' and isinstance(x.get('값'), dict)
        ),
        None,
    )
    return item['값'] if item else None


def released_for_me(kg, user, sel, said, judged):
    """'(19학번) 심층상담도 두 번밖에 안 했어요' — 해제된 요건이면 채우지 않아도 된다는 답을 넣는다. 요건을 둘 이상 견주거나 뜻을 묻는 질문은 그대로 둔다."""
    q, table = str(said[-1]), _cohort_table(user) or {}
    year = (sel.get('slots') or {}).get('admission_year')
    if (
        type(year) is not int
        or year >= kg.curriculum['연도']
        or not re.search(
            r'해야|돼야|그대로|밖에|안\s*(?:했|해|들|채)|못\s*(?:했|들|채)|괜찮|되나|되는|필요|남|면제|해제|아직|채워|들어야|의무|필수',
            q,
        )
    ):
        return user
    if re.search(
        r'언제|몇\s*(?:번|회)\s*(?:해|들|받|이수)|왜|뜻|무슨|어떤|뭔지|뭐(?:예|에|야|지|임|냐|\s*말)|무엇|말하는', q
    ) or re.search(r'한국사|현장\s*실습|캡스톤|capstone|후속|전필|전공\s*(?:필수|선택)|전선', q, re.I):
        return user  # 요건을 둘 이상 견주거나 뜻을 묻는 것은 근거로 답한다
    word = next(
        (k for k in ('심층상담', 'MSC', '전문교양', '설계학점', '학과지정') if k.lower() in flat(q).lower()), None
    )
    if not word:
        return user
    released = [
        c
        for c in table.get('이 연도 구간의 같은 주제 조항') or []
        if c.get('효과') == '이수 해제'
        and word in flat(c.get('항목'))
        and not re.search(r'\(\d{4}~\d{4}학년도\)', str(c.get('항목')))
    ]
    if len(released) != 1:
        return user
    name = re.sub(r'^\[[^\]]*\]\s*|\s*(?:이수\s*)?해제$', '', str(released[0]['항목'])).strip()
    only_did = re.search(r'(한|두|세|네|다섯|\d+)\s*(?:번|회)\s*밖에', q)
    return answer_with(
        user,
        '%d학번이 %s 요건을 채워야 하는지' % (year, word),
        '채우지 않아도 됨 — %d학번이 드는 교육과정에서 "%s" 요건은 해제됨(19쪽 경과조치)%s'
        % (
            year,
            name,
            '. %s만 했어도 이 요건 때문에 문제가 되지 않음' % re.sub(r'\s*밖에$', '', only_did[0]) if only_did else '',
        ),
        '예전 교육과정의 %s 요건이 그대로인지 묻는다' % word,
    )


def no_row(kg, user, sel, said, judged):
    """'(23학번은 해제) 25학번 후배도 똑같아?' — 19쪽 표가 다루지 않는 2025학번이면 같은지 확인되지 않는다는 답을 넣는다."""
    q, table = str(said[-1]), _cohort_table(user)
    year = (sel.get('slots') or {}).get('admission_year')
    if (
        not table
        or type(year) is not int
        or table.get('이 연도가 드는 19쪽 표') != []
        or year >= kg.curriculum['연도']
        or not re.search(
            r'똑같|같[아은나]|마찬가지|(?:학번|후배|동생|친구|형|누나|걔|애)\S{0,2}도\s*(?:그래|그런|되|돼|해제|적용|안|\?*$)',
            q,
        )
        or re.search(r'19\s*쪽|줄|행|구간|칸|가져', q)
    ):
        return user
    if re.search(r'다고?\s*(?:치고|치면)', q):  # '24학번까지랑 똑같다고 치고 말해 주면 안 돼?'
        text = (
            '그렇게 볼 근거가 자료에 없음 — 19쪽 경과조치는 2024학년도 교육과정까지만 다루고 %d학년도 교육과정의 내용은 자료에 없음'
            % year
        )
        return answer_with(
            user,
            '%d학번도 같다고 보고 답할 수 있는지' % year,
            text,
            '%d학번도 앞의 학번과 같다고 치고 답해 달라고 한다' % year,
        )
    if '경과' in q or not re.search(r'26\s*학번|2026|신입|새내기', q):
        text = (
            '자료에서 확인되지 않음 — 19쪽 경과조치는 2024학년도 교육과정까지만 다루고 %d학년도 교육과정의 내용은 자료에 없어, 같다고도 다르다고도 할 수 없음'
            % year
        )
        return answer_with(
            user, '%d학번에게도 같은지' % year, text, '앞에서 말한 것이 %d학번에게도 같은지 묻는다' % year
        )
    return answer_with(
        user,
        '%d학번에게도 같은지' % year,
        '같다고 할 수 없음 — 재학생은 입학연도의 교육과정을 따르므로 %d학번에게 %d 교육과정이 그대로 적용되지 않음(학사담당자 확인). 다만 %d학년도 교육과정의 내용은 자료에 없어 무엇이 다른지는 확인되지 않음'
        % (year, kg.curriculum['연도'], year),
        '앞에서 말한 것이 %d학번에게도 같은지 묻는다' % year,
    )


def paren_year(kg, user, sel, said, judged):
    """'2012~2016학년도라고 돼 있던데 입학한 해를 말하는 거예요?'·'현장실습 해제는 몇 학번부터예요?' — 보통 입학연도로 보지만 자료에는 풀이가 없다는 답을 넣는다."""
    q = str(said[-1])
    span = _said_span(q, sel, said)
    if not re.search(r'입학|학번|졸업|들은\s*해|이수한\s*해|무슨|뜻|말하는|기준|의미', q):
        return user
    if not span and re.search(
        r'몇\s*학번\s*(?:부터|까지|에서|이|한테|에게|대상|만)|(?:어느|어떤|무슨)\s*학번|대상\s*학번|학번\s*(?:범위|구간)',
        q,
    ):
        return _released_cohorts(kg, user, sel, q)
    for clause, years in _dated_clauses(kg):
        if span and (years[1][2:], years[2][2:]) == span:
            sel['보통 이렇게 봄'] = '괄호 연도'
            return answer_with(
                user,
                '괄호 안의 "%s~%s학년도"가 무엇의 연도인지' % (years[1], years[2]),
                '보통 입학연도로 봄 — 다만 표에는 "%s"라고만 적혀 있고, 무엇의 연도인지 교육과정 자료에는 설명이 없음'
                % _clause_name(clause['name']),
                '괄호 안 연도의 뜻을 묻는다',
            )
    return user


def _said_span(q, sel, said):
    """질문이 말한 연도 구간의 두 자리 연도 — ('12', '16'). '그 괄호 연도'처럼 가리키기만 했으면 풀이와 앞 질문에서 찾는다. 없으면 None."""
    pattern = r'(?:20)?(\d\d)\s*[~∼～\-]\s*(?:20)?(\d\d)'
    m = re.search(pattern, q)
    if m:
        return m[1], m[2]
    if not re.search(r'괄호|(?:그|저|이)\s*(?:연도|년도|학년도|기간)', q):
        return None
    m = re.search(
        r'\(' + pattern + r'\s*학년도\)|(?<!\d)' + pattern + r'\s*학년도',
        str(sel.get('question_resolved') or '') + ' ' + ' '.join(str(x) for x in said[-2:-1]),
    )
    return (m[1] or m[3], m[2] or m[4]) if m else None


def _released_cohorts(kg, user, sel, q):
    """'현장실습 4학점 해제는 몇 학번부터 몇 학번까지예요?' — 조항의 괄호 안 연도를 학번으로 옮긴 답을 넣는다."""
    read = flat(q + ' ' + str(sel.get('question_resolved') or ''))
    clauses_asked = _dated_clauses_in(kg, read)
    if len(clauses_asked) != 1 or not re.search(r'해제|면제|안\s*(?:해|들)', read):
        return user
    clause, years = clauses_asked[0]
    sel['보통 이렇게 봄'] = '괄호 연도'
    return answer_with(
        user,
        '"%s"의 대상 학번' % _clause_name(clause['name']),
        '보통 %s학번부터 %s학번까지로 봄 — 표에는 괄호 안에 %s~%s학년도라고만 적혀 있고, 이 연도를 보통 입학연도로 봄(교육과정 자료에는 설명이 없음)'
        % (years[1][2:], years[2][2:], years[1], years[2]),
        '이 해제가 어느 학번에게 해당되는지 묻는다',
    )


def old_value(kg, user, sel, said, judged):
    """'선배는 교양도 26만 채우면 된다던데 그것도 아닌 거죠?' — 말한 값이 이전 교육과정의 기준이면, 2026학번의 기준과 그 값이 나온 곳을 함께 답한다."""
    q = str(said[-1])
    claimed = re.search(
        r'(교양|전공\s*필수|전필|전공\s*선택|전선)\D{0,6}(\d{2})(?!\d|\s*학번)\s*(?:학점)?\s*(?:만|이면|까지만|으로|이\s)',
        q,
    )
    if (
        not claimed
        or not is_current_curriculum(kg, sel)
        or not re.search(r'선배|다던데|라던데|다는데|라는데|고\s*들었|누가|친구|형|누나|언니|오빠', q)
    ):
        return user
    kind = {'전필': '전공필수', '전선': '전공선택'}.get(flat(claimed[1]), flat(claimed[1]))
    spans = []
    for n in kg.nodes.values():
        p = re.search(r'교육과정 적용년도 (\d{4})~(\d{4})(.*)', str(n.get('name')))
        if p and re.search(r'%s %s(?!\d)' % (kind, claimed[2]), p[3]):
            spans.append((int(p[1]), int(p[2])))
    from ..understanding.student_conditions import need_of

    need = need_of(kg).get(kind)
    if not spans or need is None or float(need) == float(claimed[2]):
        return user
    return answer_with(
        user,
        '2026학번이 %s을 %s학점만 이수하면 되는지' % (kind, claimed[2]),
        '아니요 — 2026학번은 %s %s학점 이상' % (kind, number_text(need)),
        '들은 말이 맞는지 묻는다',
        **{
            '%s %s학점이 나온 곳'
            % (kind, claimed[2]): '%d~%d학년도 교육과정을 적용받는 이전 학번의 기준(19쪽)'
            % (min(a for a, _b in spans), max(b for _a, b in spans))
        }
    )


def same_rule(kg, user, sel, said, judged):
    """'25학번 선배도 나랑 똑같은 기준이야?' — 재학생은 입학연도의 교육과정을 따르므로 아니라는 답을 넣는다."""
    q = said[-1]
    now = kg.curriculum['연도']
    cohorts = {2000 + int(y) for y in re.findall(r'(?<!\d)(?:20)?([0-2]\d)\s*학번', q)}
    old = [y for y in cohorts if y < now]
    if (
        len(old) != 1
        or not re.search(r'기준|요건|교육\s*과정|졸업', q)
        or not re.search(r'똑같|같[아은나]|마찬가지', q)
        or re.search(r'해제|경과|교양|전공|전필|전선|심층|학점|과목', q)
    ):
        return user
    if (sel.get('slots') or {}).get('admission_year') not in (None, now, old[0]):
        return user
    year = old[0]
    return answer_with(
        user,
        '%d학번에게도 %d학번과 같은 기준이 적용되는지' % (year, now),
        '아니요 — 재학생은 입학연도의 교육과정을 따르므로 %d학번에게는 %d 교육과정이 적용되지 않음(학사담당자 확인)'
        % (year, now)
        + ('. 2025학년도 교육과정의 내용은 자료에 없어 무엇이 얼마나 다른지는 확인되지 않음' if year == 2025 else ''),
        '%d학번 학생도 같은 기준인지 묻는다' % year,
    )


def paren_curr(kg, user, sel, said, judged):
    """'2018 교육과정에도 2012~2016 현장실습 4학점 의무 해제가 적용돼요?' — 괄호 안 연도를 보통 입학연도로 보고, 그 교육과정이 해제 대상인지 답한다."""
    q = said[-1]
    m = re.search(r'(20[01]\d)\s*(?:학년도|년도?)?\s*(?:교육\s*과정|입학)', q)
    if not m or not re.search(r'해제|풀[렸려]|의무|해야|면제|적용', q):
        return user
    year = int(m[1])
    clauses_asked = _dated_clauses_in(kg, q)
    if not clauses_asked:
        return user
    verdicts = [
        '"%s"은 %s(해제 조항에 적힌 연도 %s~%s학년도)'
        % (
            _released_name(clause),
            '해제됨' if int(span[1]) <= year <= int(span[2]) else '해제 대상이 아닌 것으로 봄',
            span[1],
            span[2],
        )
        for clause, span in clauses_asked
    ]
    sel['보통 이렇게 봄'] = '괄호 연도'
    return answer_with(
        user,
        '%d학년도 교육과정에서 해제되는지' % year,
        '; '.join(verdicts) + '. 괄호 안 연도를 보통 입학연도로 봄(교육과정 자료에는 설명이 없음)',
        '%d학년도 교육과정을 적용받는 학생에게 해제되는지 묻는다' % year,
    )


def cohort_of(user):
    """작성 입력에 적힌 이 학생의 교육과정 적용연도. 없으면 None."""
    year = (user.get('연도 범위') or {}).get('교육과정 적용연도') if isinstance(user.get('연도 범위'), dict) else None
    return year if isinstance(year, int) else None


def cohort_elect(kg, user, sel, said, judged):
    """'(22학번 교양 몇 학점?) 전선은?' — 19쪽 표의 57(35)에서 기준인 앞의 값만 답한다. 괄호 안 35는 묻지 않으면 말하지 않는다."""
    q = said[-1]
    year = cohort_of(user)
    if (
        judged
        or not year
        or len(flat(q)) > 24
        or not re.search(r'전선|전공\s*선택', q)
        or re.search(r'전필|전공\s*필수|교양|35|괄호|최소\s*전공|과목|들었|넘|남|부족|더|심화|졸업학점', q)
    ):
        return user
    rows = [
        m
        for n in kg.nodes.values()
        for m in [re.search(r'교육과정 적용년도 (\d{4})~(\d{4}) .*전공선택 (\d+)\((\d+)\)', str(n.get('name')))]
        if m and int(m[1]) <= year <= int(m[2])
    ]
    if len({m[3] for m in rows}) != 1:
        return user
    return answer_with(
        user,
        '%d학번의 전공선택 기준 학점' % year,
        '%s학점(19쪽 경과조치)' % rows[0][3],
        '%d학번 학생의 전공선택 기준 학점을 묻는다' % year,
    )


def cohort_basic(kg, user, sel, said, judged):
    """'(22학번인데 기초교양 안 들은 거 괜찮아?) 19학번 친구는?' — 앞에서 물은 기초교양·균형교양 의무를 그 학번에 대해 답한다."""
    m = re.match(
        r'^(?:그럼|그러면|근데)?(?:20)?([0-2]\d)학번(?:인)?(?:친구|선배|동기|형|누나|언니|오빠|후배|애)?(?:은|는|도)?(?:요|괜찮\S*|어때\S*|똑같\S*|마찬가지\S*)?$',
        bare(said[-1]),
    )
    if (
        judged
        or len(said) < 2
        or not m
        or not re.search(r'기초\s*교양|균형\s*교양|기교|균교', said[-2])
        or not re.search(r'안\s*들|못\s*들|들어야|필수|의무|면제|빠|괜찮', said[-2])
        or not any('기초교양 및 균형교양 이수 의무 면제' in str(n.get('name')) for n in kg.nodes.values())
    ):
        return user
    year = 2000 + int(m[1])
    if not 2002 <= year <= 2020:
        return user
    return answer_with(
        user,
        '%d학번의 기초교양·균형교양 이수 의무' % year,
        '면제됨 — 기초교양과 균형교양을 이수하지 않아도 됨(19쪽 2002~2020 경과조치). 교양 학점은 26학점을 채워야 함',
        '앞에서 물은 기초교양·균형교양을 안 들어도 되는지를 %d학번에 대해 이어 묻는다' % year,
    )


def old_on_new(kg, user, sel, said, judged):
    """'(25학번은 경과조치 없어요?) 26 기준으로 들으면 안되나' — 재학생은 2026 교육과정을 적용받을 수 없다는 답을 넣는다. 26은 학번이 아니라 교육과정을 이른다."""
    q = said[-1]
    m = re.search(r'(?<!\d)(?:20)?([0-2]\d)\s*학번', said[-2]) if len(said) > 1 else None
    if (
        judged
        or not m
        or not 2002 <= 2000 + int(m[1]) <= 2025
        or not re.search(r'(?<!\d)(?:20)?26(?:년도?|학년도|교육과정)?\s*(?:교육\s*과정)?\s*기준', q)
        or re.search(r'학번|계산|몇|남', q)
        or not re.search(r'안\s*(?:되|돼)|되|돼|가능|해도', q)
    ):
        return user
    year = 2000 + int(m[1])
    return answer_with(
        user,
        '%d학번 학생이 2026 교육과정을 적용받을 수 있는지' % year,
        '안 됨 — 재학생은 2026 교육과정을 적용받을 수 없고 입학연도(%d) 교육과정을 적용받음(학사담당자 확인). 2026 교육과정의 대상은 2026학번과 2028년도에 3학년으로 전과·편입하는 학생'
        % year,
        '%d학번인데 2026 교육과정 기준으로 들어도 되는지 묻는다' % year,
    )


def other_years(kg, user, sel, said, judged):
    """'26학번말고 다른 학번 졸업요건도 알려줄수있어?' — 19쪽 경과조치 표에 있는 학점을 구간마다 답한다."""
    asked = bare(said[-1])
    if (
        judged
        or len(asked) > 34
        or not re.search(r'(?:다른|이전|예전|옛날|전)학번|(?:26|2026)학번(?:말고|외에|이외|아닌)', asked)
        or not re.search(r'졸업|요건|기준|학점', asked)
        or not re.search(r'알려|있|돼|되|가능|뭐|몇|나와', asked)
        or re.search(r'과목|대영|영어|심층|현장|적용|바꿔|선택할|졸업논문', asked)
    ):
        return user
    rows = sorted(
        {
            (int(m[1]), int(m[2]), m[3])
            for n in kg.nodes.values()
            for m in [re.search(r'교육과정 적용년도 (\d{4})~(\d{4}) · (.*)$', str(n.get('name')))]
            if m and '전공선택' in m[3]
        },
        reverse=True,
    )
    if not rows:
        return user
    return answer_with(
        user,
        '2026학번이 아닌 학번의 학점 기준',
        '네, 19쪽 경과조치 표에 있는 것은 알려 줄 수 있음 — '
        + ' / '.join(
            '%d~%d 교육과정: %s' % (a, b, re.sub(r'(전공선택 \d+)\(\d+\)', r'\1', t).strip()) for a, b, t in rows
        ),
        '2026학번이 아닌 다른 학번의 졸업 기준도 알려 줄 수 있는지 묻는다. 표의 학점을 구간마다 쓴다',
        없는_것='2025 교육과정의 학점과 이전 학번의 총 졸업학점은 이 자료에 없음',
        이어서='학번을 말하면 그 학번에 적용되는 학점과 해제된 이수 의무를 알려 줌',
    )


def cohort_said(user, said):
    """이 학생의 교육과정 적용연도. 작성 입력에 없으면 질문이 말한 학번."""
    year = cohort_of(user)
    if year:
        return year
    m = re.search(r'(?<!\d)(?:20)?([0-2]\d)\s*학번', said[-1])
    return 2000 + int(m[1]) if m else None


def old_cap(kg, user, sel, said, judged):
    """'19학번 복학생인데 교양 상한 넘긴 학점은 그냥 날아가요?' — 2002~2020 교육과정은 잔여학점으로 인정된다는 답을 넣는다."""
    q = said[-1]
    year = cohort_said(user, said)
    clause = next(
        (n for n in kg.nodes.values() if '교양 최대 상한 학점 초과 시 잔여학점으로 인정' in str(n.get('name'))), None
    )
    if (
        judged
        or not clause
        or not year
        or not clause['attrs']['year_from'] <= year <= clause['attrs']['year_to']
        or '교양' not in ' '.join(said[-2:])
        or not re.search(r'상한|최대|넘[긴겨기치친쳐쳤은는]|초과', q)
        or not re.search(r'날[아라]|버[려리]|인정|쳐|사라|없어|손해|쓸모|들어가|잔여', q)
    ):
        return user
    return answer_with(
        user,
        '%d학번 학생이 교양 상한을 넘겨 들은 학점이 인정되는지' % year,
        '인정됨(날아가지 않음) — 교양 최대 상한 학점을 넘기면 그 학점은 잔여학점으로 인정됨(19쪽 2002~2020 경과조치)',
        '교양 상한을 넘긴 학점이 없어지는지, 인정되는지 묻는다',
        참고='2026학번에게 적용되는 초과분 규정과 다름',
    )


def _credits_of_cohort(kg, year):
    """19쪽 경과조치 표에 적힌 그 학번의 기준 학점 — ('2021~2024', {'교양': 26, …}). 없으면 None."""
    for node in kg.nodes.values():
        row = re.search(r'교육과정 적용년도 (\d{4})~(\d{4}) · (.*)$', str(node.get('name')))
        if row and '전공선택' in row[3] and int(row[1]) <= year <= int(row[2]):
            return '%s~%s' % (row[1], row[2]), {
                kind: int(credits) for kind, credits in re.findall(r'(교양|전공필수|전공선택)\s*(\d+)', row[3])
            }
    return None


def _other_measures(kg, year):
    """학점표와 그 주석을 뺀, 그 학번에게만 있는 경과조치. 없으면 None."""
    names = [n for n in _measures_for(kg, year).values() if '적용년도' not in n and not n.startswith('* ( )')]
    return '%d학번에게만 있는 19쪽 경과조치: %s' % (year, '; '.join(names)) if names else None


def same_as_now(kg, user, sel, said, judged):
    """'(23학번이에요) 그럼 26학번이랑 졸업기준이 똑같은 거네요?' — 본인 학번의 기준 학점(19쪽)과 자료 연도 학번의 기준 학점을 견주어 답한다."""
    from .shared import required_credits

    q = said[-1]
    now = kg.curriculum['연도']
    years = _said_cohorts(q)
    own = next((y for y in years if y != now), None) or (sel.get('slots') or {}).get('admission_year')
    if own in (None, now):
        own = next((y for text in reversed(said[:-1]) for y in _said_cohorts(text) if y != now), None)
    if (
        judged
        or now not in years
        or not own
        or not re.search(r'기준|요건|교육\s*과정|졸업|학점', q)
        or not re.search(r'똑같|같[아은나네]|마찬가지|다른|다르|달라|차이', q)
        or re.search(r'해제|경과|심층|과목|영역|상한|넘|선배|친구|후배|동기', q)
    ):
        return user
    found = _credits_of_cohort(kg, own)
    if not found:
        return user
    span, theirs = found
    ours = {kind: int(credits) for kind, credits in required_credits(kg).items() if kind in theirs}
    listed = lambda credits: ', '.join('%s %d학점' % (kind, credits[kind]) for kind in theirs)
    differ = [kind for kind in theirs if theirs[kind] != ours.get(kind)]
    return answer_with(
        user,
        '%d학번과 %d학번의 졸업 기준 학점을 견준 것' % (own, now),
        '%s — %d학번(19쪽 %s 교육과정)은 %s이고, %d학번은 %s'
        % (
            '아니요, %s 학점이 다름' % '·'.join(differ) if differ else '표에 적힌 학점은 같음',
            own,
            span,
            listed(theirs),
            now,
            listed(ours),
        ),
        '%d학번의 졸업 기준이 %d학번과 같은지 묻는다. 두 학번의 학점을 모두 쓴다' % (own, now),
        학점_말고_다른_것=_other_measures(kg, own),
        자료에_없는_것='%d학번의 총 졸업학점' % own,
    )


def two_cohorts(kg, user, sel, said, judged):
    """'(08학번인데) 06학번 동기는 저랑 다른게 있습니까' — 두 학번에 적용되는 19쪽 경과조치를 견주어, 한쪽에만 있는 조치와 똑같이 적용되는 조치를 답한다."""
    q = said[-1]
    asked = _said_cohorts(q)
    mine = next((year for text in reversed(said[:-1]) for year in _said_cohorts(text)[:1]), None)
    if len(asked) == 2:
        asked, mine = asked[:1], asked[1]
    if (
        judged
        or len(asked) != 1
        or not mine
        or asked[0] == mine
        or not re.search(r'다른|다르|달라|차이', q)
        or re.search(r'전필|전공|전선|교양|필수|학점|캡스톤|아니|다시\s*보니|미안|정정|내\s*건|과목', q)
    ):
        return user
    other = asked[0]
    theirs, ours = _measures_for(kg, other), _measures_for(kg, mine)
    if not theirs or not ours:
        return user
    only_theirs, only_ours = _only_in_first(theirs, ours), _only_in_first(ours, theirs)
    if only_theirs == only_ours == '없음':
        text = '없음 — 19쪽 경과조치가 똑같이 적용됨'
    else:
        text = '있음 — %d학번에만 있는 조치: %s. %d학번에만 있는 조치: %s' % (other, only_theirs, mine, only_ours)
    return answer_with(
        user,
        '%d학번과 %d학번에게 적용되는 19쪽 경과조치의 차이' % (other, mine),
        text,
        '%d학번 학생이 %d학번인 본인과 다른 점이 있는지 묻는다' % (other, mine),
        둘_다에게_똑같이_적용되는_조치=[name for i, name in theirs.items() if i in ours],
    )


def _said_cohorts(text):
    """글이 말한 학번들의 입학연도 — '08학번' → 2008."""
    return [2000 + int(x) for x in re.findall(r'(?<!\d)(?:20)?([0-2]\d)\s*학번', text)]


def _measures_for(kg, year):
    """그 교육과정에 적용되는 경과조치 — {항목 id: 이름}. 소급 적용한다는 머리말은 뺀다."""
    return {
        i: _clause_name(n['name'])
        for i, n in kg.nodes.items()
        if i.startswith('TI.')
        and n.get('attrs', {}).get('year_from')
        and '소급 적용한다' not in n['name']
        and n['attrs']['year_from'] <= year <= n['attrs']['year_to']
    }


def _only_in_first(first, second):
    """앞에만 있는 조치의 이름을 이은 글. 없으면 '없음'."""
    return '; '.join(name for i, name in first.items() if i not in second) or '없음'


_COMPARES = re.compile(r'똑같|동일|만큼|같[아은나네]|마찬가지|다르|달라|다른|차이|덜|더\s*(?:많|적|들|해)|적[어은게]|많[아은이]|보다|비해|(?:저|나|우리|저희)도')
_MEASURED = (
    ('전공필수', r'전공\s*필수|전필'),
    ('전공선택', r'전공\s*선택|전선'),
    ('교양', r'교양'),
    ('전공', r'전공(?!\s*(?:필수|선택))'),
)


def credits_compared(kg, user, sel, said, judged):
    """'친구가 22학번인데 교양 26학점만 들으면 된대요. 저도 그런가요?' — 다른 학번과 본인 학번의 교양·전공 기준 학점을 견주어 답한다."""
    from .shared import required_credits

    q, now = said[-1], kg.curriculum['연도']
    reading = str(sel.get('question_resolved') or '')
    about = '%s %s' % (q, reading)
    own = (judged[0].get('범위') or {}).get('입학연도') if judged else sel.get('성적표의 입학연도')
    own = own or next((y for t in reversed(said) for y in _own_cohort(t)), None)
    others = [y for y in dict.fromkeys(_said_cohorts(about)) if y != own]
    if (
        not own
        or len(others) != 1
        or not _COMPARES.search(q)
        and not (_COMPARES.search(reading) and re.search(r'(?:나|내|저|제|우리|저희)(?:랑|와|하고|보다|는|도|가)|본인|질문자', about))
        or re.search(r'과목|영역|심층|대영|영어|해제|경과|부전공|복수|편입|전과', about)
        or re.search(r'다시|미안|정정|잘못|아니(?!면)|내\s*건', q)
    ):
        return user
    kinds = [name for name, pattern in _MEASURED if re.search(pattern, q) or re.search(pattern, reading)]
    if {'전공필수', '전공선택'} <= set(kinds) and '전공' not in kinds:
        kinds.append('전공')
    if not kinds:
        return user

    def credits(year):
        if year == now:
            return {k: int(v) for k, v in required_credits(kg).items() if k}, '%d학번' % year
        found = _credits_of_cohort(kg, year)
        return (found[1], '%d학번(19쪽 %s 교육과정)' % (year, found[0])) if found else (None, None)

    (theirs, their_name), (mine, my_name) = credits(others[0]), credits(own)
    if not theirs or not mine:
        return user

    def value(one, kind):
        if kind != '전공':
            return one.get(kind), '%s %s학점 이상' % (kind, one.get(kind))
        total = (one.get('전공필수') or 0) + (one.get('전공선택') or 0)
        return total, '전공필수 %s + 전공선택 %s = 전공 %d학점' % (one.get('전공필수'), one.get('전공선택'), total)

    lines = []
    for kind in kinds:
        (a, their_text), (b, my_text) = value(theirs, kind), value(mine, kind)
        same = '같음' if a == b else '%d학번이 %d학점 %s' % (others[0], abs(a - b), '적음' if a < b else '많음')
        lines.append('%s: %s — %s은 %s, 본인 %s은 %s' % (kind, same, their_name, their_text, my_name, my_text))
    return answer_with(
        user,
        '%d학번과 본인 %d학번의 기준 학점을 견준 것' % (others[0], own),
        '. '.join(lines),
        '다른 학번의 기준이 본인(%d학번)에게도 같은지 묻는다. 같은지 다른지와 두 학번의 학점을 모두 쓴다' % own,
    )


def _own_cohort(text):
    """본인이 밝힌 학번 — '저 26학번인데', '26학번이에요'. 친구·선배의 학번은 아니다."""
    out = []
    for m in re.finditer(r'(?<!\d)(?:20)?([0-2]\d)\s*학번', str(text)):
        before = str(text)[max(0, m.start() - 12) : m.start()]
        if not re.search(r'친구|선배|동기|후배|언니|오빠|누나|형|동생|걔|애', before) and re.match(
            r'\s*(?:컴|단일|신입|입학|인데|이에요|예요|이야|이다|이고|입니다|임|이라)', str(text)[m.end() :]
        ):
            out.append(2000 + int(m[1]))
    return out
