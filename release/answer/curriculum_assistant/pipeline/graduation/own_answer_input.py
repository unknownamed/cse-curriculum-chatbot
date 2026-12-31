"""이수 내역이 있는 대화의 작성 입력을 만든다(attach_t, stages/compose.py가 부른다).

본인 기록을 물었으면 학생 값표('이수 내역')와 물은 항목의 값을 주고, 규정과 함께 물었으면 규정의 근거도 남긴다(_own_input).
규정이나 다른 사람을 물었으면 근거는 그대로 두고 이수 내역의 판정과 과목을 덧붙인다(_rule_input).
학생 값은 모두 프로그램이 계산한 것이고, 작성 모델은 그 값으로 문장만 쓴다."""

import re

from . import judging, own_answer_values, previous_questions, requirement_values, situation
from .course_record_text import grade_of, passed
from .own_answer_values import THREE_PARTS, TOTAL_IF, WHOLE
from .own_question import fixed_spelling
from .own_turn import OwnTurn, past_turns, without
from .question_target import BOTH, OWN, RULE, target
from .stated_values import SAME_KEY, STATED_KEY, shown, stated

JUDGE_KEY, COURSE_KEY = '학생이 넣은 이수 내역 판정', '학생이 넣은 이수 과목'
TABLE_KEY, HISTORY_KEY = '이수 내역', '앞 대화'
TERM_KEY = '학생의 학기'
GRADE_KEY = '학생이 받은 그 성적'
CONDITION_KEY = '이번 질문에 적용한 사용자 조건'
FIXED_KEY = '프로그램이 확정한 값'
LOOKUP_KEY = '그래프 조회'

# '처리' 칸에 적는 작성 모델의 지침
NOTE = (
    '학생이 화면에서 넣은 이수 내역이 있다. 질문이 학생 본인의 이수 내역·졸업 요건 충족을 물으면 "학생이 넣은 이수 내역 판정"의 결론과 '
    '요건별 결과(충족·부족·확인하지 못함, 부족 학점, 빠진 과목·영역)를 그대로 쓰고 다시 계산하지 않는다. 본인이 들은 과목을 물으면 '
    '"학생이 넣은 이수 과목"에서 찾는다. 결론이 "확인한 요건 모두 충족"이 아니면 졸업할 수 있다고 쓰지 않고, 확인하지 못한 요건이 있으면 그것을 밝힌다. '
    '판정은 학생이 넣은 이수 내역이 맞다는 전제의 결과다. 질문이 학생이 말한 학점·영역·과목 같은 값이나 조건을 전제로 물으면 그 전제로 결론을 내고, '
    '이수 내역의 값으로 전제를 바꾸지 않는다(이수 내역과 다르면 결론 뒤에 다르다는 것을 밝힌다). 질문이 학생 본인과 상관없는 일반 규정을 물으면 이 두 칸을 쓰지 않는다.'
)
NOTE_STATED = (
    '학생이 화면에서 넣은 이수 내역이 있지만, 학생이 이번 질문이나 앞 대화에서 자기 학점·영역·과목 값을 말했다("학생이 말한 값" — 같은 요건은 나중에 말한 값). '
    '질문이 그 값이나 학생이 말한 조건을 전제로 물으면 그 전제로 결론을 쓴다("학생이 말한 학점과 원문 기준 비교" 확정값이 있으면 그 값). '
    '"학생이 넣은 이수 내역 판정"의 값으로 학생이 말한 값·조건의 결론(충족·부족, 부족 학점)을 바꾸지 않고, 값이 다르면 결론 뒤에 다르다는 것과 두 값을 밝힌다. '
    '질문이 이수 내역(성적표) 기준을 물으면 이수 내역 판정을 쓴다. 결론이 "확인한 요건 모두 충족"이 아니면 졸업할 수 있다고 쓰지 않는다. '
    '질문이 학생 본인과 상관없는 일반 규정을 물으면 이수 내역 두 칸을 쓰지 않는다.'
)
NOTE_OWN = (
    '학생이 화면에서 넣은 이수 내역으로 계산한 값이 "이수 내역"에 있다. 학생 본인의 값은 여기에서 찾아 그대로 쓰고 다시 계산하지 않는다. '
    '"앞 대화"는 이번 질문이 무엇을 가리키는지 알아내는 데만 쓰고, 값은 "이수 내역"의 값을 쓴다. '
    '결론이 "확인한 요건 모두 충족"이 아니면 졸업할 수 있다고 쓰지 않는다. 결론이 "판정하지 않음"이면 그 이유를 밝히고 2026 기준과 견주지 않는다. '
    '여기에 없는 값은 확인하지 못했다고 쓴다.'
)
NOTE_OWN_UNJUDGED = (
    '학생이 화면에서 넣은 이수 내역의 값이 "이수 내역"에 있다. 학생 본인의 과목·학점은 여기에서 찾아 그대로 쓰고 다시 계산하지 않는다. '
    '"앞 대화"는 이번 질문이 무엇을 가리키는지 알아내는 데만 쓰고, 값은 "이수 내역"의 값을 쓴다. '
    '이 챗봇은 %(year)s학번 %(dept)s 단일전공 학생의 졸업 요건만 판정하고, 이 학생은 "판정하지 않는 이유"에 해당해 판정하지 않는다. '
    '졸업 요건을 채웠는지·얼마나 남았는지·적용되는 기준을 물으면 이 이유로 판정하지 않는다고 밝히고, %(year)s 기준이나 경과조치의 학점과 견주어 충족·부족을 말하지 않는다. '
    '이 학생에게 적용되는 기준이 자료에 없다고 단정하지도 않는다. 이수한 과목·학점을 물으면 "이수 내역"의 값으로 답한다. 여기에 없는 값은 확인하지 못했다고 쓴다.'
)
NOTE_OWN_STATED = (
    ' 학생이 이번 질문이나 앞 대화에서 자기 학점·영역·과목 값을 말했으면("학생이 말한 값" — 같은 요건은 나중에 말한 값) 질문이 그 값을 전제로 물을 때 '
    '그 전제로 결론을 쓰고 이수 내역의 값으로 바꾸지 않으며, 값이 다르면 결론 뒤에 두 값을 밝힌다.'
)
NOTE_BOTH = ' 질문이 묻는 기준·규정은 "근거"로, 학생 본인의 값은 "이수 내역"으로 답한다.'
NOTE_TOPIC = ' 이번 질문은 무엇에 대한 것인지만 말했다. 무엇을 묻는지는 "앞 대화"의 질문에서 이어 받아 그 물음에 답하고, 그 과목·요건에 대한 학생의 이수 기록(이수 기록이 없으면 없다는 것)도 함께 쓴다.'

# 몇 과목·학점인지와 함께 무엇이 부족한지도 물은 말
_ALSO_WHAT = re.compile(
    r'(?:뭐|뭘|뭔|무엇|무슨|어떤|어느)[^?]{0,12}?(?:부족|모자|남|빠|채우|채워|필요)|(?:부족한|모자란|빠진|남은|못\s*채운)\s*(?:거|것|게|건|요건)\S{0,2}\s*(?:뭐|뭔|무엇|랑|이랑|하고|도(?![가-힣])|과(?![가-힣])|와(?![가-힣]))'
)


# 규정이나 다른 사람을 물은 질문
def _judged_rows(result):
    """요건별 판정 줄. 화면에서만 쓰는 '확정한 것' 칸은 뺀다."""
    return [without(row, '확정한 것') for row in judging.writer_rows(result)]


def _course_row(course):
    """성적표의 과목 한 줄."""
    return {k: course.get(k) for k in ('년도', '학기', '이수구분', '학수번호', '과목명', '학점', '성적')}


def _grades_said(turn):
    """질문이 말한 성적의 과목. 다시 듣는 것을 물었으면 꼭 다시 이수해야 하는지도."""
    from . import course_lists, my_record, question_focus

    text, courses = turn.question_and_reading, turn.courses
    grades = question_focus._grades(courses, text, turn.kg if turn.judged else None)
    if grades and turn.judged and course_lists._AGAIN.search(text):  # 'W 뜬 전공, 꼭 다시 들어야 하는 거야?'
        done = {c.get('학수번호') for c in courses if passed(c)}
        again = {
            c['과목명']: requirement_values.must_take(turn.kg, c)
            for c in courses
            if grade_of(c) in grades and not passed(c) and c.get('학수번호') not in done
        }
        if again and len(again) <= my_record.MAX_COURSES:
            grades['그 과목을 꼭 다시 이수해야 하는지'] = again
    return grades


def _rule_input(turn, route, route_note, said, conversation_id):
    """칸 차례: 질문 → 처리 → 받은 칸 → 학생이 말한 값 → 학기·성적 → 이수 내역의 판정과 과목."""
    from . import course_lists

    before = turn.user.get('처리')
    items = stated(turn.kg, turn.sel, said, conversation_id)
    note = NOTE_STATED if items else NOTE
    if before and not (route == 'PERSONAL' and before == route_note):
        note += ' 질문이 학생 본인의 이수 내역과 상관없으면: ' + before
    out = {'질문': turn.user['질문'], '처리': note, **without(turn.user, '질문', '처리')}
    if items:
        out[STATED_KEY] = {'값': shown(items, len(said), turn.result)}
        turn.sel['grad_stated'] = out[STATED_KEY]['값']
    when = course_lists.terms(turn.kg, turn.sel, turn.user, turn.result, turn.courses)
    if when:
        out[TERM_KEY] = when
    grades = _grades_said(turn)
    if grades:
        out[GRADE_KEY] = grades
    # 목록이 아니라 묶음(dict)으로 둔다 — 글자 수를 줄일 때 목록 칸의 항목만 덜어 낸다(writer.enforce_budget)
    out[JUDGE_KEY] = {'판정': _judged_rows(turn.result)}
    out[COURSE_KEY] = {'과목': [_course_row(c) for c in turn.courses]}
    return out


# 본인 기록을 물은 질문: 값 모으기
def _scope(turn, conversation_id):
    """→ (본인 기록·둘 다·그 밖, 무엇에 대한 것인지만 말한 질문인가). 규정으로 읽혔어도 본인 값이 있어야 답이 되면 '둘 다'로 본다."""
    asked = target(turn.sel)
    if asked == BOTH and not turn.judged and type((turn.sel.get('slots') or {}).get('admission_year')) is not int:
        return OWN, False  # 적용 연도를 모르는 학생에게 자료 연도의 기준을 표시 없이 주지 않는다
    if asked != RULE:
        return asked, False
    if previous_questions.previous_target(conversation_id) in (OWN, BOTH):
        return BOTH, False
    if turn.sel.get('주제만 말한 이어 묻기'):
        return BOTH, True
    return (BOTH if TOTAL_IF.search(turn.question) else RULE), False


def _asks_left(turn):
    """남은 학점을 물었는가. 요건 이름('잔여학점', '자유선택')을 말했으면 아니다."""
    from .credits_left import LEFT

    return bool(LEFT.search(turn.question)) and not re.search(
        r'잔여|자유\s*선택|자선', ' '.join([turn.previous_question, turn.question])
    )


def _fill_values(turn, scope, left, conversation_id=None):
    """값표, 물은 항목의 값, 바로 답하는 값을 채운다. → 본인 기록만 묻는 질문으로 바꿔야 하는가"""
    from . import compact_table, course_lists, crossed_conditions, question_focus

    kg, sel, result, courses = turn.kg, turn.sel, turn.result, turn.courses
    turn.pass_all()
    sel['넘긴 학점으로 셈'] = any(
        r.get('넘긴 학점으로 채운 잔여학점') for r in [result, *([turn.after[0]] if turn.after else [])]
    )
    turn.table = requirement_values.table(kg, turn.state, result, courses, detail=True, fill=True, names=scope == OWN)
    if turn.judged:
        crossed_conditions.carried(kg, sel, turn.question, turn.recent_talk, courses)
        last_answer = (turn.said_by('assistant') or [''])[-1]
        turn_number = len(turn.said_by('user')) + 1
        situation.follow(kg, sel, turn.question, courses, conversation_id, turn_number, last_answer)
    mentions = [str(m.get('언급') or '') for m in sel.get('mentions') or [] if isinstance(m, dict)]
    everything = [str(m.get('content') or '') for m in turn.conversation or []] + [turn.question]
    turn.asked = question_focus.focus(
        kg,
        sel,
        turn.state,
        result,
        courses,
        turn.after,
        ' '.join(everything),
        ' '.join([turn.question] + mentions),
        left=left,
    )
    turn.asked = course_lists.add(kg, sel, turn.user, result, courses, turn.asked)
    only_own = own_answer_values.fill(turn)
    _say_situation(turn)
    turn.table = compact_table.short(turn.table)
    return only_own


def _say_situation(turn):
    """앞에서 가정한 과목을 이어 셈했는데 풀이에는 그 과목이 없으면 적는다('(딥러닝까지 들으면?) 하나 더 얹어서 두 개면?').
    적지 않으면 작성 모델이 풀이만 보고 앞의 과목을 빼고 다시 더한다."""
    now, before = situation.of(turn.sel), situation.before_this(turn.sel)
    if not now or not before or not isinstance(turn.asked, dict) or '가정한 결과' not in turn.asked:
        return
    left_out = [n for n in now.adding if n in before.adding and n not in turn.reading]
    if turn.reading and left_out:
        turn.read_as('%s (앞에서 말한 %s도 들었다고 보고 함께 셈한 결과를 묻는다)' % (turn.reading.rstrip('. '), ', '.join(left_out)))


# 본인 기록을 물은 질문: 지침과 칸 다듬기
def _note(turn, has_stated, topic):
    """'처리' 칸의 지침."""
    from . import course_lists as lists
    from . import question_focus

    if turn.judged or target(turn.sel) == RULE:
        note = NOTE_OWN
    else:
        note = NOTE_OWN_UNJUDGED % {'year': turn.kg.curriculum['연도'], 'dept': turn.kg.curriculum['학과']}
    if turn.asked or turn.cells:
        note += question_focus.NOTE
    if has_stated:
        note += NOTE_OWN_STATED
    if lists.FINISH_KEY in turn.cells:
        only_credits = re.search(r'몇\s*학점|얼마|얼만', turn.question) and not re.search(
            r'언제|몇\s*학기|가능|수\s*있|졸업\s*(?:돼|되|할|이야|인가)|씩|나눠|안에|만에', turn.question
        )
        note += lists.NOTE_LEFT if only_credits else lists.NOTE_FINISH
    note += lists.note_plus(turn.cells)
    if lists.PACE_KEY in turn.cells:
        note += lists.NOTE_PACE
    if topic:
        note += NOTE_TOPIC
    if lists.FINISH_KEY in turn.cells:
        note = note.replace('결론이 "확인한 요건 모두 충족"이 아니면 졸업할 수 있다고 쓰지 않는다. ', '')
    return note


def _soften_table(turn):
    """앞으로 채울 수 있는지를 물은 질문에서, 값표의 '부족한 요건 있음'이 지금까지의 결론임을 밝힌다."""
    from .course_lists import FINISH_KEY, PACE_KEY

    lacking = '부족한 요건 있음'
    if FINISH_KEY in turn.cells:
        until_now = '지금까지 이수한 것만으로는 부족한 요건 있음(앞으로 채울 수 있는지는 "%s"에 있음)' % FINISH_KEY

        def soften(cells):
            return {
                k: until_now if k == '결론' and v == lacking else soften(v) if isinstance(v, dict) else v
                for k, v in cells.items()
            }

        turn.table = soften(turn.table)
    elif PACE_KEY in turn.cells and isinstance(turn.table, dict) and turn.table.get('결론') == lacking:
        turn.table = dict(turn.table, 결론='아직 남은 요건 있음(남은 학기에 채울 것)')


def _read_as_supposed(turn):
    """'전필 전선 다 채우면 전공 끝나?' — 지금 상태가 아니라 채웠다고 가정한 물음이라고 풀이에 적는다."""
    suffix = ' 모두 채웠을 때'
    filled = next(
        (
            key[: -len(suffix)]
            for key, cell in turn.cells.items()
            if key.endswith(suffix) and str((cell or {}).get('답')).startswith(('맞음 — ', '아님 — '))
        ),
        None,
    )
    whole = re.search(
        r'(전공|교양)(?:은|는|이|도|\s*학점|\s*요건)?\s*(?:이제\s*)?(?:다\s*|전부\s*|모두\s*)?(?:끝|채우|채워|채운|완료)',
        turn.question,
    )
    if not filled or not whole or '·' not in filled:
        return
    parts = {'전공': {'전공필수', '전공선택'}, '교양': {'기초교양', '균형교양', '확대교양', '교양 잔여학점'}}
    if set(filled.split('·')) <= parts[whole[1]]:
        turn.read_as(
            '%s을 모두 채웠다고 가정하면 %s 요건이 그것으로 끝나는지, 더 채울 것이 남는지 묻는다(지금 상태가 아니라 가정)'
            % (filled, whole[1])
        )


def _trim_supposed(turn):
    """더 듣거나 채운 뒤의 값을 물었으면 지금 모자란 학점의 칸을 뺀다."""
    from .combined_sums import CARRY

    asked_whole = turn.sel.pop('졸업까지 전체', None)
    if asked_whole and turn.asked and (CARRY in turn.cells or '기준 가운데 채운 비율' in turn.cells):
        turn.asked = {
            k: v for k, v in without(turn.asked, '요건', THREE_PARTS).items() if '더 들어야 하는 최소 학점' not in k
        }
    if any(k.endswith('모두 채웠을 때') for k in turn.cells):
        turn.cells = without(turn.cells, THREE_PARTS)
        if turn.asked:
            turn.asked = without(turn.asked, '요건', WHOLE, THREE_PARTS)


def _trim_whole(turn):
    """물은 것에 바로 답하는 값이 있으면, 그 답과 어긋나게 읽히는 '졸업 전체'와 요건의 칸을 뺀다."""
    from . import course_lists as lists

    many = lists.MANY_KEY in turn.cells
    if turn.asked:
        if '확대교양' in (turn.asked.get('요건') or {}) and '졸업' not in turn.question:
            turn.asked = without(turn.asked, WHOLE)
        if many and list(turn.asked.get('요건') or {}) == ['졸업 잔여학점']:
            turn.asked = without(turn.asked, '요건')
        # '몇 과목 더 들어야 하고 뭐가 부족한지'처럼 둘 다 물었으면 둔다
        if many and not _ALSO_WHAT.search(turn.question) or not many and lists.PACE_KEY in turn.cells:
            turn.asked = without(turn.asked, WHOLE)
    if lists.LATE_KEY in turn.cells:  # '글쓰기를 못넣었는데 내년에 들어도 상관없죠?' — 다른 모자란 요건은 묻지 않았다
        turn.cells = without(turn.cells, lists.FINISH_KEY)
        turn.asked = without(turn.asked or {}, WHOLE) or None
    if lists.FINISH_KEY in turn.cells and turn.asked and lists.LEFT not in (turn.asked.get(WHOLE) or {}):
        turn.asked = without(turn.asked, WHOLE)


# 본인 기록을 물은 질문: 칸 놓기
def _base(turn, as_written, scope, note, route, plain):
    """질문 → 처리 → 질문 풀이. 규정도 물었으면 받은 근거를 모두 남긴다. plain: 풀이의 '잔여학점'을 남은 학점으로 되돌릴 것인가."""
    from .credits_left import plain_left

    if scope != OWN:
        before = turn.user.get('처리')
        rules = '' if route == 'PERSONAL' or not before else ' 규정 부분은: ' + before
        return {'질문': as_written, '처리': note + NOTE_BOTH + rules, **without(turn.user, '질문', '처리')}
    out = {'질문': as_written, '처리': note}
    if '질문 풀이' in turn.user:
        reading = turn.user['질문 풀이']
        out['질문 풀이'] = plain_left(reading) if plain else reading
    if CONDITION_KEY in turn.user:
        out[CONDITION_KEY] = turn.user[CONDITION_KEY]
    return out


def _put_stated(turn, out, items, now):
    """학생이 말한 값. 총 취득학점처럼 채운 학점이 아닌 값을 말했으면 기준과 견준 확정값에서도 뺀다."""
    rows = shown(items, now, turn.result)
    out[STATED_KEY] = {'값': rows}
    turn.sel['grad_stated'] = rows
    other_meaning = {(row.get('요건'), row.get('학생이 말한 값')) for row in rows if row.get(SAME_KEY)}
    if not other_meaning or not isinstance(out.get(FIXED_KEY), list):
        return
    kept = [
        row
        for row in out[FIXED_KEY]
        if not (isinstance(row, dict) and (row.get('요건'), '%s학점' % row.get('학생이 말한 학점')) in other_meaning)
    ]
    if kept:
        out[FIXED_KEY] = kept
    else:
        out.pop(FIXED_KEY)


def _put_evidence(turn, out):
    """본인 기록만 물은 질문에도 고른 항목의 근거와 조회 결과는 남긴다."""
    from . import course_lists, rule_evidence

    kg, sel, cells = turn.kg, turn.sel, turn.cells
    evidence = rule_evidence.supply(kg, sel, turn.user, turn.courses, turn.asked, turn.result)
    if evidence:
        sel['grad_supply'] = evidence
        if rule_evidence.KEY in evidence:
            out['처리'] += rule_evidence.NOTE if turn.judged else rule_evidence.NOTE_UNJUDGED
        if rule_evidence.COURSES in evidence:
            out['처리'] += rule_evidence.NOTE_COURSES
        out.update(evidence)
    answered = bool(cells or evidence and rule_evidence.LEVELS in evidence)
    found = course_lists.queried(kg, sel, turn.result, turn.courses, turn.asked, turn.user, answered, cells)
    # 학년별 표에는 이수한 과목만 있어, 안 들은 과목을 물은 답과 함께 주지 않는다
    if any('편성된 전공 과목 가운데 이수하지 않은 것' in k or '편성된 전공 과목 전체' in k for k in cells):
        out.pop(rule_evidence.LEVELS, None)
    if found:
        out.update(found)
        sel['grad_queried'] = found


def _put_terms(turn, out):
    """'다음 학기', '2학년 2학기'가 이 학생의 어느 학기인지."""
    from . import course_lists, question_focus

    when = course_lists.terms(turn.kg, turn.sel, turn.user, turn.result, turn.courses)
    if when:
        out[TERM_KEY] = when
    lookup = out.get(LOOKUP_KEY)
    if (
        isinstance(when, dict)
        and isinstance(lookup, dict)
        and question_focus._NEXT.search(str(lookup.get('조회한 것') or ''))
    ):
        out.pop(LOOKUP_KEY)  # 이 학생의 다음 학기가 몇 학기인지 모르는 채 조회한 결과
    said = question_focus.said_term(turn.table, turn.courses, turn.admission_year, turn.question_and_reading)
    if said:
        turn.asked = {'물은 학기': said, **(turn.asked or {})}
        if question_focus.NOTE not in out['처리']:
            out['처리'] += question_focus.NOTE


def _put_asked(turn, out):
    """물은 항목: 바로 답하는 값을 앞에, 그다음 가리킨 과목·요건의 값."""
    from . import course_lists, question_focus, rule_evidence

    same = course_lists.same_list(turn.kg, out.get(LOOKUP_KEY), turn.cells, turn.courses, turn.user)
    if same:
        out[LOOKUP_KEY] = same
    if turn.cells:
        turn.asked = {**turn.cells, **(turn.asked or {})}
    # 조회 결과의 합을 학생의 전공 학점으로 읽지 않게 조회 결과 안에도 적는다
    total = turn.cells.get('조회한 과목을 모두 이수하면 학생의 전공 학점')
    if total and isinstance(out.get(LOOKUP_KEY), dict):
        out[LOOKUP_KEY] = {'이 학생이 이 과목들을 모두 이수했을 때의 전공 학점': total, **out[LOOKUP_KEY]}
    if turn.asked:
        if turn.judged:
            question_focus.spell_out(turn.kg, turn.sel, turn.asked, turn.result, turn.after)
        rule_evidence.now(turn.asked, turn.courses, turn.after)
        out[question_focus.KEY] = turn.asked
        turn.sel['grad_focus'] = turn.asked


def _own_input(turn, as_written, scope, topic, route, said, conversation_id):
    """본인 기록을 물은 질문의 (작성 입력, 경로)."""
    sel, left = turn.sel, _asks_left(turn)
    if _fill_values(turn, scope, left, conversation_id):
        scope = OWN
    all_left = '졸업까지 전체' in sel  # question_focus.focus가 적는다
    sel['grad_table_bytes'] = len(str(turn.table).encode('utf-8'))
    items = stated(turn.kg, sel, said, conversation_id, ' '.join(turn.said_by('assistant')))
    new_route = 'PERSONAL' if route in ('CLARIFY', 'NO_EVIDENCE') and (scope == OWN or topic) else route
    if new_route != route:
        sel['route_from_grad'] = route

    note = _note(turn, bool(items), topic)
    _soften_table(turn)
    _read_as_supposed(turn)
    _trim_supposed(turn)
    _trim_whole(turn)

    out = _base(turn, as_written, scope, note, new_route, left or all_left)
    history = past_turns(turn.conversation)
    if history:
        out[HISTORY_KEY] = {'턴': history}
    if items:
        _put_stated(turn, out, items, len(said))
    if scope == OWN:
        _put_evidence(turn, out)
    _put_terms(turn, out)
    _put_asked(turn, out)
    out[TABLE_KEY] = turn.table
    return out, new_route


def attach_t(user, grad, route, route_note, sel, *, kg, said, conversation_id, state, conversation):
    """→ (작성 입력, 경로). user: 규정 근거로 만든 작성 입력, grad: (판정 결과, 과목 목록), route_note: 개인 판정 안내 글,
    said: 학생이 한 말 전부, state: 화면이 보낸 상태, conversation: 앞 대화의 메시지."""
    from ..understanding import follow_up

    as_written = user.get('질문')
    if as_written:
        user = {**user, '질문': fixed_spelling(as_written)}
    turn = OwnTurn(kg, sel, state, conversation, user, *grad)
    if turn.judged:
        follow_up.own(sel, user.get('질문'))
        reading = follow_up.those(kg, sel, user.get('질문'), turn.recent_talk, turn.courses)
        if reading:
            turn.read_as(reading)
    scope, topic = _scope(turn, conversation_id)
    if scope in (OWN, BOTH):
        return _own_input(turn, as_written, scope, topic, route, list(said or [turn.question]), conversation_id)
    if as_written:
        turn.user = {**turn.user, '질문': as_written}
    return _rule_input(turn, route, route_note, list(said or [as_written or '']), conversation_id), route
