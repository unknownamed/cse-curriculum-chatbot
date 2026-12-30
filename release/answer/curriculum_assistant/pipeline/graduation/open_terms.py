"""과목이 열리는 학기 — '다음 학기에 뭐 들어야 돼?', '빠진 전필 다음 학기에 들을 수 있어?', '그 과목 2학기에도 열려요?'.

다음 정규 학기는 성적표의 마지막 정규 학기로 정한다(question_focus._terms). 열리는지는 편성 학년이 아니라
편성표의 개설 학기로 견준다. 편성 학년이 지난 전공필수도 그 학기에 열리면 들을 수 있다."""

import re

from . import judging, my_record, question_focus
from .course_status import (
    NOT_JUDGED,
    asks_course_list,
    credits_of,
    entry_year,
    grade,
    is_passed,
    is_taking,
    opens,
    required_majors,
    with_credits,
)

NEXT_WHAT = re.compile(r'(?:다음|담)\s*학기\S{0,2}\s*(?:뭐|뭘|무엇|무슨|어떤)')
AGAIN = re.compile(r'재수강|재이수|다시\s*(?:들|듣|이수|수강)')
_ASKS_WHEN = re.compile(r'언제|몇\s*학기|내년')
_CAN_TAKE = re.compile(r'열리|열려|개설|(?:들을|수강할|신청할|수강신청할)\s*수\s*있|(?:수강|신청)\s*가능')
_ASKS_OPEN = re.compile(r'열리|열려|열림|열린|개설|개강')


def offered_next(node, term):
    """과목이 그다음 정규 학기 term=(연도, 1|2)에 열리는지."""
    is_open, when = opens(node, term[1]), question_focus._offered(node)
    if is_open is None and re.fullmatch(r'(?:하계|동계)+', str(node['attrs'].get('term') or '')):
        return '정규 학기에는 열리지 않음 — 편성표의 개설 학기가 계절학기(%s)뿐임' % when
    if is_open is None:
        return '편성표의 개설 학기가 1학기·2학기로 적혀 있지 않음(%s)' % (when or '적힌 것 없음')
    if is_open:
        return '열림 — 개설 학기에 %d학기가 있음(편성표 %s)' % (term[1], when)
    later = (term[0], 2) if term[1] == 1 else (term[0] + 1, 1)
    return '열리지 않음 — 개설 학기가 %d학기뿐임(편성표 %s). 그 뒤의 %d학기는 %d-%d학기' % (
        later[1],
        when,
        later[1],
        *later,
    )


# '다음 학기에 뭐 들어야 돼?'
def next_term_cell(kg, sel, user, result, courses):
    """'다음 학기·이번 학기·언제'를 말한 질문에 붙이는 칸(글 또는 묶음).
    짚은 과목이 있으면 그 과목이 열리는지를, 전공필수를 물었으면 남은 전공필수마다 열리는지를,
    들을 과목을 물었고 판정하는 학생이면 그 학기에 편성된 전공 과목도 함께 준다."""
    text = '%s %s' % (user.get('질문') or '', user.get('질문 풀이') or '')
    entry = entry_year(result)
    says_next = question_focus._NEXT.search(text)
    terms = question_focus._terms(courses, entry)
    asked = _asked_courses(kg, sel, courses, entry, text)
    if asked and not asks_course_list(sel) and len(asked) <= my_record.MAX_COURSES:
        return _asked_courses_cell(sel, courses, asked)

    when = question_focus.own_terms(courses, text, entry)
    judged = result.get('결론') != NOT_JUDGED
    required = {}
    if terms and judged and (says_next or _ASKS_WHEN.search(text)):
        required = _required_cell(kg, sel, courses, entry, terms, text)
        if required:
            when = when or question_focus.own_terms(courses, '다음 학기', entry)
    without_lists = {'학기': when, **required} if required else when
    if required and not _picked_rows(kg, sel, ('전공 학점', '전공선택 학점')):
        return without_lists
    if not when or not asks_course_list(sel) or not judged or not (says_next or '내년' in text):
        return without_lists

    at = _terms_to_list(terms, '내년' in text)
    lists = {}
    for term, label in at:
        lists.update(_placed_courses(kg, courses, term, label[1], len(at) > 1))
    if not lists:
        return without_lists
    if len(at) > 1:
        when += ' | 내년(%d년)은 %s' % (
            at[0][0][0],
            ', '.join('%d-%d학기(정규 학기로 %d번째 = %s)' % (*term, *label) for term, label in at),
        )
    return {'학기': when, **lists, **required}


def _picked_rows(kg, sel, names):
    """고른 항목이 그 요건들 가운데 하나를 가리키는가."""
    picked = set(sel.get('nodes') or [])
    return any(set(ids) & picked for name, ids in my_record.row_ids(kg).items() if name in names)


def _asked_courses(kg, sel, courses, entry, text):
    """짚은 과목 가운데 다음 학기에 열리는지를 알려 줄 과목. '다음 학기'라고 하지 않고 '언제 다시 들을 수 있어'라고 물었으면 편성표만으로는 답이 되지 않는 과목만."""
    asked = [kg.courses[code] for code in dict.fromkeys(sel.get('courses') or []) if code in kg.courses]
    if question_focus._NEXT.search(text) or not question_focus._terms(courses):
        return asked
    if not _ASKS_WHEN.search(text):
        return []
    again = bool(AGAIN.search(text))
    return [c for c in asked if _needs_next_term(kg, c, courses, entry, again)]


def _asked_courses_cell(sel, courses, asked):
    """몇 학년 몇 학기인지 대신 그 과목이 다음 학기에 열리는지를 준다. '4학년 2학기'라고 적으면 3학년 2학기 편성 과목이 열리지 않는다고 읽힌다."""
    when = question_focus.own_terms(courses, '다음 학기')
    if not when:
        return None
    following = question_focus._terms(courses)[1]
    grades = (sel.get('다시 듣는 규정을 이음') or {}).get('성적')
    who = '%s 성적을 받고 아직 학점을 얻지 못한 과목이' % '·'.join(grades) if grades else '물은 과목이'
    return {
        '학기': when,
        who
        + ' 그다음 정규 학기(%d-%d학기)에 열리는지' % following: {c['name']: offered_next(c, following) for c in asked},
    }


def _needs_next_term(kg, node, courses, entry, again):
    """'언제 들을 수 있어'에 편성표의 학년·학기만으로는 답이 되지 않는 과목인가: 듣다가 학점을 얻지 못했거나, 편성된 때가 이미 지났거나, 다시 듣는 것을 물음."""
    grades = [grade(row) for row in my_record._find(kg, node, courses)]
    if any(g in judging.PASS_GRADES for g in grades):
        return again
    if grades:
        return all(grades)  # 성적이 빈 기록이 있으면 지금 듣는 중
    regular = sorted(
        {
            (int(c['년도']), int(c['학기']))
            for c in courses
            if str(c.get('년도') or '').isdigit() and str(c.get('학기')) in ('1', '2')
        }
    )
    year, term = str(node['attrs'].get('year') or ''), str(node['attrs'].get('term') or '')
    return bool(
        entry
        and regular[0] == (int(entry), 1)
        and year.isdigit()
        and re.fullmatch(r'[12](?:,[12])?', term)
        and (int(year) - 1) * 2 + int(term[-1]) < len(regular) + 1
    )


# 남은 전공필수
def _required_cell(kg, sel, courses, entry, terms, text):
    """전공필수를 물으며 때를 말한 질문의 칸 — '빠진 전필 다음 학기에 들을 수 있어?'. 전공필수를 고르지 않았으면 {}."""
    following, next_label = terms[1], terms[4][1] if terms[4] else ''
    says_next = question_focus._NEXT.search(text)
    if not _picked_rows(kg, sel, ('전공필수 학점', '전공필수 과목')):
        return {}
    states = {
        c['name']: _required_state(kg, c, courses, following, next_label)
        for c in required_majors(kg)
        if not is_passed(kg, c, courses) and (says_next or _needs_next_term(kg, c, courses, entry, False))
    }
    if not states:
        return {}
    if says_next and _CAN_TAKE.search(text):
        cell = _open_required(states, following, next_label)
        listed = {}
    else:
        listed = {name: state for name, state in states.items() if '편성은' not in state}
        above = {name: state for name, state in states.items() if '편성은' in state}
        cell = {'아직 이수하지 않은 전공필수가 그다음 정규 학기(%d-%d학기)에 열리는지' % following: listed}
        if above:
            cell['그 학기에 열리지만 편성 학년이 더 위라 다음 학기에 들을 과목으로 꼽지 않은 전공필수'] = above
    if sel.get('다음 학기 전필'):
        cell = {**_required_to_take(kg, listed, following), **cell}
    return cell


def _required_state(kg, node, courses, following, next_label):
    """다음 학기에 열리는지 + 편성 학년이 그 학기보다 위인지 + 지금 듣는 중인지."""
    year = node['attrs'].get('year')
    above = ''
    if next_label and str(year).isdigit() and int(year) > int(next_label[0]) and opens(node, following[1]):
        above = ' — 다만 편성은 %s학년이라 그다음 학기(%s)에 편성된 과목은 아님' % (year, next_label)
    return offered_next(node, following) + above + (' — 지금 듣는 중' if is_taking(kg, node, courses) else '')


def _open_required(states, following, next_label):
    """'다음 학기에 들을 수 있는 남은 전공필수 알려주세요' — 열리는 것을 모두 적고, 편성 학년이 위인 것은 따로 밝힌다."""
    taking = [name for name, state in states.items() if state.endswith(' — 지금 듣는 중')]
    rest = {name: state for name, state in states.items() if name not in taking}
    is_open = [name for name, state in rest.items() if state.startswith('열림')]
    above = [name for name in is_open if '편성은' in rest[name]]

    def with_place(name):
        place = re.search(r'편성표 ([^)]+)\)', states[name])
        return '%s(%s)' % (name, place[1] if place else '편성표')

    def level(name):
        found = re.search(r'\((\d)학년', with_place(name))
        return found[1] if found else '9'

    behind = [name for name in is_open if re.match(r'\d', next_label) and level(name) < next_label[0]]
    if behind:
        shown = {
            '답': '%s — %d과목' % (', '.join(is_open), len(is_open)),
            '견준 방법': '편성 학년이 아니라 개설 학기(%d학기)로 견줌: %s. 편성 학년이 지난 과목(%s)도 그 학기에 열림'
            % (following[1], ', '.join(map(with_place, is_open)), ', '.join(behind)),
        }
    else:
        shown = ', '.join(map(with_place, is_open)) or '없음'
    cell = {'남은 전공필수 가운데 그다음 정규 학기(%d-%d학기)에 열리는 것' % following: shown}
    if above and next_label:
        cell['그 가운데 편성 학년이 그 학기(%s)보다 위인 과목' % next_label] = (
            '%s — 그 학년이 되기 전에 들을 수 있는지는 원문·담당자 답변에 없음' % ', '.join(above)
        )
    if len(is_open) < len(rest):
        cell['그 학기에 열리지 않는 것'] = {name: state for name, state in rest.items() if name not in is_open}
    if taking:
        cell['지금 듣는 중인 전공필수(통과하면 남지 않음)'] = ', '.join(taking)
    return cell


def _required_to_take(kg, listed, following):
    """들을 전공필수와 그 수·학점 합."""
    to_take = [
        c
        for c in required_majors(kg)
        if (listed.get(c['name']) or '').startswith('열림') and '지금 듣는 중' not in listed[c['name']]
    ]
    if to_take:
        shown = '%s — %d과목 %s학점' % (
            ', '.join(map(with_credits, to_take)),
            len(to_take),
            judging._num(sum(float(credits_of(c)) for c in to_take)),
        )
    else:
        shown = '없음'
    return {'그다음 정규 학기(%d-%d학기)에 들을 전공필수' % following: shown}


# 그 학기에 편성된 전공 과목
def _terms_to_list(terms, next_year):
    """과목을 늘어놓을 정규 학기 [((연도, 학기), (몇 번째, 'N학년 M학기'))]. '내년에 뭐 들어야 돼?'는 내년의 두 학기."""
    last, following, _taking, _last_nth, next_nth = terms
    if not next_nth:
        return []
    if not next_year:
        return [(following, next_nth)]
    k = next_nth[0] + (0 if following[1] == 1 else 1)
    return [
        ((last[0] + 1, term), (k + term - 1, '%d학년 %d학기' % ((k + term) // 2, term)))
        for term in (1, 2)
        if k + term - 1 <= 8
    ]


def _placed_courses(kg, courses, term, label, one_of_many):
    """그 학기에 편성된 전공 과목 {제목: 목록}. 앞 학년에 편성된 남은 전공필수도 그 학기에 열리면 같은 목록에 넣는다(따로 적으면 들을 수 없는 과목으로 읽힌다)."""
    names = [
        name
        for node in kg.nodes.values()
        if node['kind'] == '설명' and kg.sources(node['id'], '색인')
        for row in node.get('member_rows') or []
        if row.get('label') == label
        for cell in row['values'].values()
        if isinstance(cell, list)
        for name in cell
    ]
    if not names:
        return {}
    overdue = [
        c
        for c in required_majors(kg)
        if str(c['attrs'].get('year')).isdigit()
        and int(c['attrs']['year']) < int(label[0])
        and opens(c, term[1])
        and not is_passed(kg, c, courses)
    ]
    had = {c.get('과목명') for c in courses if grade(c) in judging.PASS_GRADES}
    taking = {c.get('과목명') for c in courses if not grade(c)} - had

    def taken_note(name):
        name = name.split(' (')[0]
        return ' — 이미 이수함' if name in had else ' — 지금 듣는 중' if name in taking else ''

    return {
        _placed_title(term, label, one_of_many, bool(overdue)): [
            '%s (전공필수, 편성표 %s) — 아직 이수하지 않음%s'
            % (c['name'], question_focus._offered(c), ', 지금 듣는 중' if is_taking(kg, c, courses) else '')
            for c in overdue
        ]
        + [name + taken_note(name) for name in names]
    }


def _placed_title(term, label, one_of_many, with_overdue):
    """편성 과목 목록의 제목. one_of_many는 여러 학기의 목록을 나란히 줄 때."""
    if one_of_many:
        return '%d-%d학기에 열리는 전공 과목(%s 편성 과목%s — 전공선택은 골라 듣는 과목)' % (
            *term,
            label,
            '과, 앞 학년 편성 과목 가운데 아직 이수하지 않은 전공필수' if with_overdue else '',
        )
    if with_overdue:
        return (
            '그다음 정규 학기에 열리는 전공 과목(%s 편성 과목과, 앞 학년 편성 과목 가운데 아직 이수하지 않은 전공필수)'
            % label
        )
    return '%s에 편성된 전공 과목(편성표)' % label


# '(여름에 들은 거는? →) 그 과목 2학기에도 열려요?'
def mentioned_courses_open(kg, sel, user, courses, conversation):
    """고르기가 과목을 짚지 못했을 때, 바로 앞 답에 이름이 나온 내 과목(또는 계절학기에 들은 과목)의 편성표 개설 학기."""
    question = user.get('질문') or ''
    if sel.get('courses') or not _ASKS_OPEN.search(question):
        return {}

    def last_said(role):
        return next((m.get('content') for m in reversed(conversation or []) if m.get('role') == role), '')

    answer = _flat(last_said('assistant'))
    said = '%s %s %s' % (last_said('user'), question, user.get('질문 풀이') or '')
    seasons = [w for w, p in (('하계', r'여름|하계'), ('동계', r'겨울|동계')) if re.search(p, said)] or (
        ['하계', '동계'] if '계절' in said else []
    )
    by_code = {n['attrs'].get('code'): n for n in kg.courses.values()}
    by_name = {_flat(n['name']): n for n in kg.courses.values()}
    any_named = any(_flat(c.get('과목명')) and _flat(c['과목명']) in answer for c in courses)
    term = _asked_term(question, courses)
    found = {}
    for row in courses:
        name = _flat(row.get('과목명'))
        if not name or row['과목명'] in found:
            continue
        if name not in answer and (any_named or not _took_in(row, seasons)):
            continue
        node = by_code.get(row.get('학수번호')) or by_name.get(name)
        found[row['과목명']] = _offered_note(node, term) if node else '편성표에 없는 과목'
    return {'바로 앞 답에 나온 과목이 열리는 학기(편성표)': found} if 0 < len(found) <= 8 else {}


def _flat(text):
    return re.sub(r'\s+', '', str(text or ''))


def _asked_term(question, courses):
    """물은 학기(1|2). '다음 학기'면 성적표로 정하고, 말하지 않았으면 None."""
    said = re.search(r'([12])\s*학기', question)
    if said:
        return int(said[1])
    terms = question_focus._terms(courses)
    return terms[1][1] if terms and question_focus._NEXT.search(question) else None


def _took_in(row, seasons):
    """그 계절학기에 들은 과목인가(성적표마다 '하계'·'여름'으로 다르게 적힌다)."""
    term = str(row.get('학기'))
    return any(
        season in term or season == '하계' and '여름' in term or season == '동계' and '겨울' in term
        for season in seasons
    )


def _offered_note(node, term):
    only = str(node['attrs'].get('term') or '')
    is_open = opens(node, term) if term else None
    if not term:
        note = ''
    elif is_open:
        note = ' — %d학기에 열림' % term
    elif is_open is False or re.fullmatch(r'(?:하계|동계)+', only):
        note = ' — %d학기에는 열리지 않음' % term
    else:
        note = ''
    return '개설 학기 %s%s' % (question_focus._offered(node) or '적혀 있지 않음', note)
