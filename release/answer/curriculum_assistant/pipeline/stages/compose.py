"""3단계 작성 입력: 근거·계산·본인 기록을 한 글(turn.note)로 모으고 작성 모델에 보낼 요청을 만든다.

여기서 프로그램이 셈한 값은 '계산'·'물은 항목' 칸에 들어간다. 작성 모델은 다시 셈하지 않고 그 값을 옮겨 문장을 쓴다."""

import json
import re
from copy import deepcopy

from ..added_documents import companion_documents
from ..answering import grouped_layout, values_first, writer
from ..graduation import course_lists, transcript_context
from ..knowledge import evidence_expander, source_limits
from ..rules import area_rules, cohort_rules, course_rules, credit_rules, order, pace_rules, table_rules
from ..understanding import credit_observations, empty_selection, said_courses
from . import gather

ANSWERED = ('LOOKUP', 'PERSONAL')


def run(service, turn):
    _from_evidence(service, turn)
    _add_catalog(service, turn)
    _compare_credits(service, turn)
    _add_transcript(service, turn)
    _apply_rules(service, turn)
    _fit(service, turn)


def _size(note):
    return len(json.dumps(note, ensure_ascii=False).encode('utf-8'))


# 근거
def _from_evidence(service, turn):
    kg, sel, views = service.kg, turn.selection, turn.query_views
    note = _build(service, turn, views[0] if views else None)
    if views and _size(note) > writer.NOTE_BUDGET_BYTES:
        note = _build(service, turn, views[1])
        note.setdefault('줄인 내용', []).append('그래프 조회 결과의 과목 값(과목명·학수번호와 조회한 값만 남김)')
    note = companion_documents.tell(note, turn.lent)
    note = empty_selection.as_query(kg, sel, note)
    if not turn.has_transcript:
        said = turn.said
        note = table_rules.table_shown(kg, note, sel)
        note = course_rules.any_year(kg, note, sel)
        note = course_rules.by_term(kg, note, sel, said[-2] if len(said) > 1 else '')
        note = cohort_rules.entrant(kg, note, sel, said)
        note = order.note_asked(kg, note, sel)
    turn.note = note


def _build(service, turn, view):
    kg, sel = service.kg, turn.selection
    evidence = deepcopy(turn.evidence)  # writer.note가 한도에 맞추며 근거를 줄이므로 사본으로
    other_year = gather.other_year_group(evidence)
    if view is not None and other_year and turn.query_ok:
        evidence['groups'][other_year].append(view)
    elif view is not None:
        evidence['query'] = view
    note = writer.note(kg, turn.utterance, sel.get('question_resolved') or turn.utterance, turn.route, evidence)
    _drop_same_list(note, sel)
    source_limits.apply_source_limits(note, service.source_limits)
    source_limits.project_requested_relation(note, sel, service.presence_properties)
    if sel.get('active_student_condition'):
        note['이번 질문에 적용한 사용자 조건'] = sel['active_student_condition']
    if sel.get('name_candidates'):
        note['같은 이름 후보'] = sel['name_candidates']
    if sel.get('unresolved_mentions'):
        missing = _names_not_found(kg, sel)
        if missing:
            note['자료에서 찾지 못한 이름'] = missing
    settled = [*(sel.get('confirmed') or []), *(sel.get('confirmed_transfer') or [])]
    if settled:  # 주장 ID는 실행 기록에만 남긴다
        note['프로그램이 확정한 값'] = [
            {k: v for k, v in one.items() if k not in ('근거 주장', '근거 위치')} for one in settled
        ]
    return order.with_conditions(kg, note, sel)


def _codes_listed(row):
    """'계산' 한 줄에 '과목명(학수번호)' 꼴로 적힌 과목들의 학수번호."""
    by_area = row.get('하위 영역별 과목')
    names = [n for v in by_area.values() if isinstance(v, list) for n in v] if isinstance(by_area, dict) else []
    names += row['과목명'] if isinstance(row.get('과목명'), list) else []
    return {n.rpartition('(')[-1][:-1] for n in names if isinstance(n, str) and n.endswith(')')}


def _drop_same_list(note, sel):
    """같은 과목들이 '계산'과 '그래프 조회'로 두 번 가면 계산 쪽만 둔다."""
    codes = set((sel.get('cypher_result') or {}).get('전체 과목코드') or [])
    if (
        note.get('그래프 조회')
        and codes
        and any(_codes_listed(row) == codes for row in note.get('계산') or [] if isinstance(row, dict))
    ):
        note.pop('그래프 조회')
        note.setdefault('줄인 내용', []).append('그래프 조회 결과(계산의 과목 목록과 같은 과목 집합이라 계산 쪽만 둠)')


def _names_not_found(kg, sel):
    """자료 어디에도 잇지 못한 이름. 고른 항목의 글 안에 그대로 있는 말('설계학점')은 뺀다."""
    flat = lambda s: re.sub(r'[\s\W_]+', '', str(s)).lower()
    picked = flat(
        json.dumps(
            [evidence_expander.item(kg, n, True) for n in sel.get('nodes') or [] if n in kg.nodes], ensure_ascii=False
        )
    )
    mentions = [x['언급'] for x in sel['unresolved_mentions']]
    inside = [m for m in mentions if len(flat(m)) >= 2 and flat(m) in picked]
    if inside:
        sel['unresolved_in_selected'] = inside
    return [m for m in mentions if m not in inside]


def _add_catalog(service, turn):
    """전체 과목 목록을 물었으면, 작성 모델이 목록을 옮겨 쓰는 대신 '프로그램이 보여 줌'을 고를 수 있게 한다."""
    sel, catalog = turn.selection, None
    if sel.get('course_list_scope') == '전체':
        catalog = writer.catalog_option(turn.note, sel, turn.route, evidence_expander.LIST_ROW_LIMIT)
    turn.catalog = area_rules.every_area(service.kg, sel, catalog)


# 말한 학점
def _compare_credits(service, turn):
    """학생이 말한 학점·횟수를 기준과 견준 값. 문장이 아니라 값으로 준다."""
    kg, sel, said = service.kg, turn.selection, turn.said
    turn.credit_reports = sel.get('credit_observations', []) if turn.route in ANSWERED else []
    invalid = credit_observations.unsupported_fractions(kg, turn.credit_reports)
    valid = [claim for claim in turn.credit_reports if claim not in invalid]
    rows = credit_observations.comparisons(kg, valid, sel)
    rows += (
        credit_rules.after_rows(kg, rows, sel.get('number_links'), said, sel.get('said_credits'))
        + credit_rules.cap_rows(kg, valid, sel)
        + credit_rules.unconfirmed(kg, rows, sel, turn.route)
    )
    checks = credit_observations.input_checks(kg, invalid)
    if rows or checks:
        sel['credit_comparison'] = rows + checks
        follow_up = len(said) > 1 and not turn.has_transcript
        turn.note = credit_observations.attach(turn.note, rows, checks, writer.CREDIT_NOTE, keep_resolved=follow_up)
        if not turn.has_transcript:
            turn.note = credit_rules.said_left(kg, turn.note, sel)
    elif sel.get('said_credits') and turn.route in ANSWERED:  # '교양이랑 전공은 다 채웠는데 졸업까지 몇 학점 남아?'
        turn.note = credit_rules.said_left(kg, turn.note, sel)


# 성적표
def _add_transcript(service, turn):
    kg, sel = service.kg, turn.selection
    turn.student_state = transcript_context.other_major(kg, sel, turn.student_state, turn.utterance)
    if transcript_context.wanted_t(sel, turn.route, turn.student_state, turn.utterance, turn.messages):
        turn.grad = transcript_context.judged(kg, turn.student_state)
    if turn.has_transcript:
        if turn.route == 'SERVICE':
            turn.note = transcript_context.service(turn.note, transcript_context.judged(kg, turn.student_state))
    elif turn.route == 'SERVICE':
        turn.note = transcript_context.service_guide(kg, turn.note, turn.route)
    elif turn.route == 'CLARIFY':
        turn.note = area_rules.areas_to_go(kg, turn.note, sel)
    elif turn.route in ANSWERED:
        if turn.route == 'PERSONAL':
            turn.note = transcript_context.service_guide(kg, turn.note, turn.route)
        turn.note = credit_rules.if_all_done(kg, area_rules.areas_to_go(kg, turn.note, sel), sel, writer.CREDIT_NOTE)
    if turn.grad:
        turn.note, turn.route = transcript_context.attach_t(
            turn.note,
            turn.grad,
            turn.route,
            writer.ROUTE_NOTE['PERSONAL'],
            sel,
            kg=kg,
            said=turn.said,
            conversation_id=turn.conversation_id,
            state=turn.student_state,
            conversation=turn.messages,
        )
        sel['answer_route'] = turn.route
        sel['grad_judgment'] = turn.grad[0].get('결론')
        if transcript_context.no_catalog(sel):
            turn.catalog = None


def _last_answer(turn):
    return next((str(m.get('content') or '') for m in reversed(turn.messages) if m.get('role') == 'assistant'), '')


def _add_said_courses(kg, turn):
    """성적표 없이(또는 성적표에 더해) 말로 들었다고 한 과목의 계산. 묶음 꼴로 보여도 되면 True."""
    sel, before = turn.selection, turn.note
    if not turn.has_transcript:
        note = said_courses.attach(kg, before, sel, turn.said, turn.asked_as_current, _last_answer(turn), turn.conversation_id)
    elif turn.grad:
        note = said_courses.attach_more(
            kg, before, sel, turn.said, turn.student_state, transcript_context.judged, turn.asked_as_current
        )
    else:
        note = before
    turn.note = said_courses.notice(kg, note, turn.asked_as_current, turn.has_transcript)
    return (
        turn.note is before
        or set(turn.note) - set(before) <= {'계산 기준 안내'}
        and turn.note.get('물은 항목') == before.get('물은 항목')
    )


# 질문 유형마다의 규칙
def _apply_rules(service, turn):
    kg, sel, said = service.kg, turn.selection, turn.said
    grouped = _add_said_courses(kg, turn) if turn.route in (*ANSWERED, 'CLARIFY') else True
    nothing_asked = sel.get('묻는 것이 없는 말')
    sel['성적표의 입학연도'] = ((turn.student_state or {}).get('transcript') or {}).get('admission_year')
    if (turn.route in (*ANSWERED, 'NO_EVIDENCE') or nothing_asked) and turn.attempts[-1]['contract_error'] is None:
        turn.note = _by_question_type(kg, turn, sel, said, nothing_asked)
        if sel.get('고침'):  # 프로그램이 답을 정했으면 전체 과목 목록을 대신 보여 주지 않는다
            turn.catalog = None
    if _size(turn.note) > writer.NOTE_BUDGET_BYTES:
        turn.note = writer.enforce_budget(turn.note, turn.evidence.get('root_names'))
    if turn.grad:
        turn.note = cohort_rules.cohort_credits(kg, turn.note, sel, turn.utterance)
        if grouped:
            turn.note = grouped_layout.write(kg, turn.note, sel, said, turn.grad, turn.student_state)


def _by_question_type(kg, turn, sel, said, nothing_asked):
    note, grad = turn.note, turn.grad
    if grad or nothing_asked:
        note = order.note_own(kg, note, sel, said)
    elif not turn.has_transcript:
        note = order.note_general(kg, note, sel, said)
    note = credit_rules.open_rest(note, *(() if turn.has_transcript else (kg, sel)))
    if grad or not turn.has_transcript:
        note = order.write_linked(kg, note, sel, said, grad)
        note = order.write_plans(kg, note, sel, said, grad)
    order.fill_kind_by_reading(sel, said)
    note = order.write_fillings(kg, note, sel, said, grad)
    note = order.write_short(kg, note, sel, said, grad)
    note = order.write_pointed(kg, note, sel, said, grad)
    note = order.write_by_reading(kg, note, sel, said, grad)
    return order.write_last(kg, note, sel, said, grad)


def _fit(service, turn):
    turn.note = table_rules.table_named(turn.note)  # 항목 이름으로 찾는 일이 모두 끝난 뒤에


# 모델에 보낼 요청
class Request:
    """작성 모델에 보낼 요청과, 받은 글을 읽는 방법(본인 값표가 든 질문은 값을 먼저 적고 답을 쓴다)."""

    def __init__(self, service, turn):
        kg, sel, note = service.kg, turn.selection, turn.note
        own_table = transcript_context.TABLE_KEY in note
        self.values_first = bool(not turn.catalog and (own_table and turn.about_me or sel.get(pace_rules.BY_TABLE)))
        self.own_list = course_lists.own_list(note) if self.values_first else None
        if self.values_first:
            short = course_lists.brief(note, sel) or grouped_layout.on(note)
            note = values_first.put(note, short)
        self.body = writer.body(kg, service.writer['model'], service.writer_options, note)
        if turn.catalog:
            writer.offer_catalog(self.body, own=own_table)
            if own_table:
                self._limit(writer.CHOICE_TOKENS)
        if self.values_first:
            self.body['format'] = values_first.schema(short, self.own_list)
        if self.own_list:
            self._limit(course_lists.TOKENS)
        self.reader = values_first.Reader() if self.values_first else None

    def _limit(self, tokens):
        self.body['options'] = dict(self.body['options'], num_predict=tokens)
