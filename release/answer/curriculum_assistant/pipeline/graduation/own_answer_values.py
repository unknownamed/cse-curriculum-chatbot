"""본인 기록을 물은 질문에 바로 답하는 값(turn.cells)을 모으고, 그 값에 맞게 질문 풀이를 고친다.

fill이 차례대로 부른다: 과목을 빼거나 F를 받으면(_dropping) → 질문의 꼴마다의 값(_answers) → 풀이 고치기 → 앞 질문을 이은 값 → 두 조건이 겹친 값.
값 하나하나는 course_lists, course_filters, combined_sums, fill_scenarios, crossed_conditions가 셈한다."""

import re

from . import judging, requirement_values
from .credits_left import last_clause
from .own_turn import without
from .question_target import RULE, target

THREE_PARTS = '졸업학점을 이루는 세 부분'
WHOLE = '졸업 전체'

# '다 들으면 전공 몇 학점 돼?' — 이미 딴 학점이 있어야 답할 수 있다
TOTAL_IF = re.compile(
    r'(?:들으면|이수하면|통과하면|따면|채우면|하면|받으면).{0,14}(?:몇\s*학점|학점.{0,4}(?:돼|되|얼마)|총\s*학점)'
)
# 듣는 과목을 그만두는 것('하나 빼려고 하는데'). '0학점 과목 빼고 몇 과목 들었어'는 셈의 범위다
_DROP = re.compile(
    r'철회|드랍|드롭|수강\s*취소|수강\s*포기|(?:취소|포기)\s*(?:하면|해도|하려|할까|하고\s*싶)|빼도\s*(?:되|돼|괜찮|졸업)|(?:뭐|뭘|무엇)\S{0,2}\s*빼(?:면|야|지|도)|(?:하나|과목)\S{0,2}\s*(?:빼면(?!.{0,10}(?:몇\s*(?:학점|과목|개)|남))|빼도|안\s*들으면|안\s*들어도)|(?:하나|(?:한|1)\s*(?:과목|개))\S{0,2}\s*(?:빼려|뺄까|빼고\s*(?:싶|들(?!었)|나머지|모두|전부|다\s*(?:들(?!었)|이수하|통과|패스)))'
)
_FAIL = re.compile(
    r'(?<![A-Za-z])F\s*(?:가|를|로|이)?\s*(?:하나\S{0,2}\s*)?(?:뜨|뜬|맞으|맞은|받으|나오|나면|이면|면)|낙제|과락|통과\s*못\s*하|못\s*통과하'
)


def _failing_words(text):
    """'빼면'으로 적힌 칸을 '통과하지 못하면'으로."""
    return (
        text.replace('하나만 빼고 나머지', '하나만 통과하지 못하고(F 등) 나머지')
        .replace('빼도 새로', '통과하지 못해도 새로')
        .replace('빼면 모자라게', '통과하지 못하면 모자라게')
    )


def _why_needed(courses, name, why):
    """그 과목을 통과하지 못하면 졸업 요건이 모자라게 되는 까닭."""
    if '학점' in str(why):
        taking = (c for c in courses if c.get('과목명') == name and not (c.get('성적') or '').strip())
        return '%s학점' % judging._num(next((c.get('학점') or 0 for c in taking), 0))
    if '영역' in str(why):
        return '이 과목이 있어야 균형교양 영역이 비지 않아'
    return '학점은 줄지 않지만 이수해야 하는 전공필수 과목이라'


def _failing(turn):
    """'이번 학기 과목 F 뜨면 졸업 밀려?' — 듣는 과목을 하나씩 통과하지 못했을 때."""
    out = {}
    for key, cell in (requirement_values.drop_each(turn.kg, turn.state, turn.courses) or {}).items():
        out[_failing_words(key)] = {_failing_words(k): v for k, v in cell.items()} if isinstance(cell, dict) else cell
    for key, cell in out.items():
        needed = cell.get('통과하지 못하면 모자라게 되는 과목')
        free = cell.get('통과하지 못해도 새로 모자라게 되는 요건이 없는 과목')
        if not isinstance(needed, dict) or not needed or cell.get('모두 통과해도 이미 모자란 요건'):
            continue
        answer = '%s: 하나라도 통과하지 못하면 졸업 요건이 모자라게 됨%s' % (
            ', '.join('%s(%s)' % (name, _why_needed(turn.courses, name, why)) for name, why in needed.items()),
            (
                '. %s: 통과하지 못해도 새로 모자라게 되는 요건 없음' % ', '.join(free)
                if isinstance(free, list) and free
                else ''
            ),
        )
        out[key] = {'답': answer, **cell}
    return out


def _dropping(turn):
    """듣는 과목을 하나 빼거나 통과하지 못하면 어떻게 되는지."""
    if not turn.judged:
        return {}
    dropped = requirement_values.drop_each(turn.kg, turn.state, turn.courses) if _DROP.search(turn.question) else None
    if dropped:
        return dropped
    if (
        turn.after
        and not turn.sel.get('courses')
        and _FAIL.search(turn.question)
        and re.search(r'졸업|요건', turn.question_and_reading)
    ):
        return _failing(turn)
    return {}


def _answers(turn, dropped):
    """질문의 꼴마다의 값. 꼴에 맞지 않으면 빈 dict라 맞는 것만 남는다."""
    from . import course_lists as lists

    kg, sel, user, asked = turn.kg, turn.sel, turn.user, turn.asked
    result, courses, after = turn.result, turn.courses, turn.after
    return {
        **dropped,
        **lists.short_used(kg, user, asked),
        **lists._by_credit(user, courses),
        **lists._extreme(user, courses, kg, turn.admission_year),
        **lists._times(kg, user, courses, asked),
        **lists._plan_year(kg, user, result, courses),
        **lists._pace(kg, user, result, courses, after, sel),
        **lists.late_group(kg, user, result, courses, sel),
        **lists._hearing_kind(sel, courses),
        **lists._plus(kg, user, result, after),
        **lists._all_must(kg, user, result, courses),
        **(
            lists._level_all(kg, user, result, courses)
            or lists._level_had(kg, user, result, courses, turn.conversation)
        ),
        **lists.opens_said(kg, sel, user, courses, turn.conversation),
        **lists._suggest(kg, user, result, courses, asked),
        **lists._soon(kg, sel, user, result, courses, asked, after),
        **lists._no_more(kg, user, result, asked, after),
        **lists._leave(kg, user, result),
        **lists._roadmap(kg, sel, result, courses),
        **lists._finish(kg, user, result, courses, after, sel, turn.previous_question),
        **lists._level_left(kg, sel, user, result, courses),
        **(lists._total_if(kg, user, result, courses) if TOTAL_IF.search(turn.question) else {}),
        **lists._hearing(kg, sel, user, courses, asked),
        **lists._how_many(kg, user, result, asked, after),
    }


def _add_filtered(turn):
    """때·성적·구분으로 거른 과목과 학점."""
    from . import course_filters

    user = {**turn.user, course_filters.PREV: turn.previous_question}
    turn.cells = {
        **turn.cells,
        **course_filters.extra(turn.kg, user, turn.result, turn.courses, turn.cells, turn.sel, turn.asked),
    }


def _own_by_term(turn):
    """규정으로 읽힌 질문에 학기별 이수학점이 나왔으면 본인 기록을 묻는 풀이로 바꾼다. → 바꿨는가"""
    by_term = next((k for k in turn.cells if k.startswith('학기별로 이수한 학점')), None)
    if target(turn.sel) != RULE or not by_term:
        return False
    turn.read_as(
        '이 학생이 지금까지 학기마다 이수한 %s 학점이 몇 학점씩인지 묻는다'
        % by_term[len('학기별로 이수한 학점') :].strip('()')
    )
    return True


def _add_sums(turn):
    """구분을 합친 학점, 인정되는 학점."""
    from . import combined_sums

    sums = combined_sums.extra(
        turn.kg, turn.user, turn.result, turn.courses, turn.after, turn.cells, turn.said_by('user')
    )
    turn.cells = {**turn.cells, **sums}


def _fix_reading(turn):
    """풀이가 물은 것과 다른 요건이나 지금 값을 가리키면, 나온 값에 맞게 고친다."""
    from . import fill_scenarios

    if (
        '모자란 학점의 합' in turn.cells
        and not re.search(r'130|졸업', turn.question)
        and re.search(r'130|졸업\s*학점', turn.reading)
    ):  # '전공이랑 교양 합쳐서 몇 학점 남았어?'
        turn.read_as('%s — 말한 구분마다 모자란 학점을 더하면 몇 학점인지 묻는다' % turn.question)
    filled = fill_scenarios.reading(turn.kg, turn.user, turn.cells)
    if filled:
        turn.read_as(filled)
    if turn.asked and any(k.endswith(fill_scenarios.OTHERS_KEY) for k in turn.cells):
        turn.asked = without(turn.asked, '요건', WHOLE, THREE_PARTS)

    if '취득한 학점과 졸업학점으로 인정되는 학점' in turn.cells and not re.search(
        r'같|달라|다르|다른|차이|왜', turn.question
    ):  # '이수한 거 다 인정돼?'
        turn.read_question_as(
            '%s — 이수한 과목의 학점이 모두 졸업학점으로 인정되는지, 인정되지 않는 것이 있다면 무엇인지 묻는다(졸업 요건을 채웠는지를 물은 것이 아님)'
        )
        if turn.asked and not re.search(r'졸업\S{0,2}\s*(?:돼|되|할|가능|요건)|요건', turn.question):
            turn.asked = without(turn.asked, WHOLE, THREE_PARTS)
    if turn.asked:
        _fix_whole_reading(turn)


def _fix_whole_reading(turn):
    """졸업까지 전체를 물었는데 풀이가 졸업학점(130)만 말하면, 요건을 모두 채우는 것을 묻는다고 적는다."""
    if (
        '졸업까지 전체' in turn.sel
        and any(k.startswith('모든 요건을 채우려면 더 들어야 하는 최소 학점') for k in turn.asked)
        and re.search(r'(?:모든|모두|전부|다|싹)[^?]{0,16}?(?:채우|충족|끝내|메우|맞추|이수하)\S{0,2}려', turn.question)
    ):
        turn.read_question_as(
            '%s — 모든 졸업 요건을 채우려면 앞으로 최소 몇 학점을 더 들어야 하는지 묻는다(졸업학점 기준까지 모자란 학점만이 아니라 요건마다 모자란 것을 모두 채우는 데 드는 학점)'
        )
    if turn.sel.get('졸업까지 전체') == '무엇' and re.search(
        r'졸업\s*학점|130', last_clause(turn.user.get('질문 풀이'))
    ):
        turn.read_question_as(
            '%s — 졸업 요건을 모두 채우려면 앞으로 무엇을 몇 학점 더 들어야 하는지 묻는다(졸업학점 기준까지 모자란 학점만이 아니라 요건마다 모자란 것을 모두 채우는 데 드는 것)'
        )


def _add_followed(turn):
    """'(… 들으면 총 몇 학점 돼?) 그러면 졸업까지 몇 학점 더 필요해?' — 앞 질문의 가정이나 셈을 이은 값."""
    from . import combined_sums, course_lists

    kg, user, result, after = turn.kg, turn.user, turn.result, turn.after
    more, reading = combined_sums.carried(kg, user, result, after, turn.previous_question)
    if not more:
        more, reading = combined_sums.followed(
            kg, user, result, after, turn.said_by('user'), turn.cells, turn.courses, turn.sel
        )
    if more:
        turn.cells = {**turn.cells, **more}
        turn.read_as(reading)
    elif course_lists.AFTER_NOW in (turn.cells.get(course_lists.PLUS_KEY) or {}) and not re.search(
        r'끝|마치|마친|통과|이수\s*(?:후|한\s*뒤)|다음|종강', turn.reading
    ):  # '이번 학기 끝나고 전공 6학점 더 들으면' — 풀이에서 '끝나고'가 빠졌으면 질문 그대로 둔다
        turn.read_as(turn.question.strip())


def _fix_rule_reading(turn):
    """규정으로 답하기 쉬운 두 물음의 풀이: W를 받은 과목을 다시 듣는 것, 지금까지 이수한 횟수."""
    if 'W를 받은 과목을 다시 들을 수 있는지' in str((turn.asked or {}).get('성적') or ''):
        turn.read_as(
            'W를 받은 과목을 다시 들을 수 있는지 원문·학사담당자 답이 정한 것이 있는지, 없다면 그 과목의 학점은 어떻게 되는지 묻는다'
        )
    if '학생이 지금까지 이수한 횟수' in turn.cells and re.search(r'해야|필요|기준', turn.reading):
        turn.read_question_as('%s — 이 학생이 지금까지 몇 번 이수했는지 묻는다')


def _add_crossed(turn):
    """두 조건이 겹친 값('B0 받은 전공'). 있으면 물은 항목에서 겹치는 칸을 덜어 낸다."""
    from . import crossed_conditions

    last_answer = (turn.said_by('assistant') or [''])[-1]
    crossed, reading = crossed_conditions.extra(
        turn.kg,
        turn.user,
        turn.sel,
        turn.result,
        turn.courses,
        turn.previous_question,
        turn.cells,
        turn.asked,
        last_answer,
    )
    if crossed:
        turn.asked = crossed_conditions.trim(crossed, turn.asked)
        turn.cells = {**crossed, **turn.cells}
        if reading:
            turn.read_as(reading)


def fill(turn):
    """turn.cells를 채우고 turn.asked와 질문 풀이를 고친다. → 본인 기록만 묻는 질문으로 바꿔야 하는가"""
    from . import course_lists

    dropped = _dropping(turn)
    turn.asked = course_lists.pass_all_first(turn.user, turn.asked, turn.conversation, turn.courses)
    turn.cells = _answers(turn, dropped)
    _add_filtered(turn)
    only_own = _own_by_term(turn)
    _add_sums(turn)
    _fix_reading(turn)
    _add_followed(turn)
    _fix_rule_reading(turn)
    _add_crossed(turn)
    return only_own
