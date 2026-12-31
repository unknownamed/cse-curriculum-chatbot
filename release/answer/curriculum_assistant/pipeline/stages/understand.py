"""1단계 이해: 고르기 모델을 한 번 불러 무엇을 물었는지 읽고, 프로그램이 확실한 것만 바로잡는다.

모델이 낸 것은 경로(자료로 답할지, 되물을지 …), 고른 항목·과목, 그래프 조회문, 학생 조건이다.
바로잡는 순서에는 뜻이 있다: 학번·학생 유형 확정 → 이름 잇기 → 앞 대화에 기댄 말 → 조회문 → 빈 고르기 채우기."""

from .. import model_call
from ..added_documents import companion_documents
from ..graduation import question_focus, transcript_context
from ..rules import area_rules, cohort_rules, follow_up_rules, order, requirement_rules, transcript_rules
from ..understanding import (
    confirmation,
    conversation_log,
    dialog_state,
    empty_selection,
    follow_up,
    other_major_types,
    said_courses,
    selection,
)
from ..understanding.student_conditions import cohort

HISTORY_TURNS = 40  # 고르기 모델에 원문 그대로 주는 앞 대화의 턴 수


def run(service, turn):
    kg = service.kg
    stored = service.dialog.get(turn.conversation_id) if turn.conversation_id else None
    turn.remembered = stored if stored and stored.get('turn', 0) <= turn.previous else None
    content = _ask_model(service, turn)
    attempt = {
        'request_sha256': turn.model_calls[-1].pop('request_sha256'),
        'response_content': content,
        'contract_error': None,
    }
    turn.attempts.append(attempt)
    try:
        turn.selection, turn.dropped = selection.parse(
            kg, content, turn.said, turn.answers, own_year=question_focus.own_year(turn.student_state)
        )
        _settle_student(kg, turn)
        _settle_mentions(kg, turn)
        _settle_query(kg, turn)
        _apply_rules(kg, turn)
    except Exception as error:  # 형식이 깨진 출력은 되묻기로 처리한다
        attempt['contract_error'] = str(error)
        turn.selection = {
            'route': 'CLARIFY',
            'nodes': [],
            'courses': [],
            'slots': {},
            'question_resolved': turn.utterance,
        }
        turn.dropped = []
    sel = turn.selection
    if not turn.has_transcript:
        turn.asked_as_current = said_courses.as_current_slots(kg, sel, turn.said)
    # GUARD는 학사 질문 없이 챗봇 조작·내부 정보만 요구한 입력이다. 학사 항목이나 조회를 함께 냈으면 학사 질문이 섞인 것이라 자료로 답한다.
    if sel['route'] == 'GUARD' and (sel.get('nodes') or sel.get('cypher')):
        sel['route_from'], sel['route'] = 'GUARD', 'LOOKUP'


def _ask_model(service, turn):
    kg, state = service.kg, turn.student_state
    asked_before = turn.said[:-1]
    # 원문으로 주는 창 밖에 앞 대화가 있을 때만 대화 기록표를 더한다(창 안의 대화와 겹치면 고르기가 흔들린다)
    log = conversation_log.table(kg, turn.messages, service.names) if turn.previous > HISTORY_TURNS else None
    output_format = follow_up.told_numbers(transcript_context.selection_format(service.format, kg, state), turn.said)
    request = selection.request(
        kg,
        service.system,
        output_format,
        turn.messages[-2 * HISTORY_TURNS :],
        follow_up.asked(turn.utterance, asked_before),
        service.model,
        service.options,
        log=log,
        note=transcript_context.selection_note(state, turn.conversation_id, turn.previous),
    )
    request = companion_documents.shortlist(kg, request, turn.utterance, asked_before)
    result = model_call.send(service, request, service.model, selection.STAGE)
    turn.model_calls.append({'stage': selection.STAGE, 'metrics': result.metrics, 'request_sha256': result.sha256})
    turn.timings['selection_seconds'] = round(result.seconds, 3)
    return result.content


def _settle_student(kg, turn):
    """누구의 이야기인지, 몇 학번인지, 어떤 유형의 학생인지."""
    sel, state, question = turn.selection, turn.student_state, turn.utterance
    before = turn.said[:-1]
    if turn.has_transcript:
        follow_up.of_others(sel, str(question or ''))
        question_focus.remember(kg, sel, turn.conversation_id, turn.previous + 1)
        dialog_state.keep_own(sel, turn.remembered, question_focus.own_year(state), question)
    else:
        follow_up.early(kg, sel, question, turn.said)
    dialog_state.apply(kg, sel, question_focus.seed(kg, sel, turn.remembered, state), cohort)
    dialog_state.correct(kg, sel, turn.remembered, question, cohort)
    if not turn.has_transcript:
        order.read_year_first(kg, sel, turn.remembered, question, turn.said, cohort)
    confirmation.drop_negated_type(kg, sel, question, before, cohort)
    confirmation.resolve(kg, sel, question, before)
    confirmation.transfer_curriculum(kg, sel, question, before)


def _settle_mentions(kg, turn):
    """질문에 나온 이름을 자료의 항목·과목에 잇고, 앞 대화에 기댄 말을 푼다."""
    sel, question, said, answers = turn.selection, turn.utterance, turn.said, turn.answers
    confirmation.link_names(kg, sel, question, transcript_context.course_names(kg, turn.student_state))
    confirmation.dedupe_cypher(sel)
    confirmation.add_credit_nodes(kg, sel)
    area_rules.siblings(kg, sel, question)
    if sel.pop('적용연도 다시 확정', None):
        confirmation.resolve(kg, sel, question, said[:-1])
    follow_up_rules.nth(kg, sel, question, answers)
    if not turn.has_transcript:
        follow_up_rules.among(kg, sel, question, answers, said[:-1])
    follow_up_rules.no_letters(sel, question, answers)
    follow_up_rules.drop_gloss(sel, said)
    own_year = [str(question_focus.own_year(turn.student_state)) + '학번'] if turn.has_transcript else []
    cohort_rules.unsaid_year(kg, sel, said + own_year)
    follow_up_rules.recheck(kg, sel, said, answers)
    if not turn.has_transcript:
        follow_up_rules.same_ask(sel, said, [c['name'] for c in kg.courses.values()])


def _settle_query(kg, turn):
    """그래프 조회문의 조건이 질문과 맞는지."""
    sel, question = turn.selection, turn.utterance
    confirmation.align_term(sel, question)
    confirmation.complete_kind(kg, sel, question)
    confirmation.complete_term_filter(sel, question)
    confirmation.unsupported_cypher_grades(sel, turn.said, turn.answers)


def _apply_rules(kg, turn):
    """질문 유형마다의 규칙(rules/order.py)과 범위 밖 안내."""
    sel, question, said, answers, transcript = (
        turn.selection,
        turn.utterance,
        turn.said,
        turn.answers,
        turn.has_transcript,
    )
    if transcript:
        transcript_rules.both(kg, sel, question)
    else:
        follow_up.after(kg, sel, question, said, answers, other_major_types.notice)
    order.read_asked(kg, sel, question, said, transcript)
    order.read_courses_said(kg, sel, question, said, transcript)
    order.read_linked(kg, sel, question, said, turn.student_state, transcript)
    order.read_plans(kg, sel, question, said, answers, transcript)
    order.read_fillings(kg, sel, question, said, answers, transcript)
    order.read_short(kg, sel, question, said, answers, transcript)
    order.read_pointed(kg, sel, question, said, answers, turn.student_state, transcript)
    other_major_types.notice(kg, sel, question)
    transcript_context.own_scope(kg, sel, turn.student_state, said, turn.conversation_id)
    confirmation.aggregate_missing_grade(sel, question)


def fill_empty(kg, turn):
    """고르기가 비었거나 자료에 있는 것을 없다고 했으면 채운다."""
    sel, state, question = turn.selection, turn.student_state, turn.utterance
    if turn.has_transcript:
        empty_selection.asked_standard(kg, sel) or empty_selection.fill(kg, sel)
        transcript_context.resolved_courses(kg, sel, state)
    else:
        empty_selection.fill(kg, sel, wide=True) or empty_selection.by_area(kg, sel)
        empty_selection.asked_requirement(kg, sel)
    empty_selection.nicknamed(kg, sel, question)
    empty_selection.rescue(kg, sel, question)
    empty_selection.by_year(kg, sel, question)
    transcript_context.retaking(kg, sel, state, question)
    empty_selection.blocked(kg, sel)
    empty_selection.listed(kg, sel)
    transcript_context.carry(sel)
    cohort_rules.old_requirement(kg, sel, question)
    if not turn.has_transcript:
        requirement_rules.with_total(kg, sel, question)
