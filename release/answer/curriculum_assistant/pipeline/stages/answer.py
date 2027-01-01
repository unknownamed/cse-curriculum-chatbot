"""4단계 답: 작성 모델을 한 번 부르고, 답을 검사하고, 빠진 안내를 붙인다.

다시 쓰기는 하지 않는다. 틀린 값·내부 정보·빈 답이 나오면 답을 내보내지 않고 확인하지 못했다고 알린다."""

import time

from .. import model_call
from ..answering import answer_check, graduation_check, number_check, scope_check, values_first, writer
from ..graduation import course_lists, transcript_context
from ..rules import after_answer
from ..understanding import said_courses
from . import compose

try:  # 답을 쓰는 동안 화면에 미리 보내는 기능은 운영 묶음에만 있다
    from ...stream_partial import attach as stream_attach, detach as stream_detach
except ImportError:
    stream_attach, stream_detach = (lambda *a, **k: None), (lambda stream: None)

WITHHOLD = writer.WITHHOLD | transcript_context.WITHHOLD  # 이런 문제가 있으면 답을 내보내지 않는다


def run(service, turn):
    request = compose.Request(service, turn)
    began = time.perf_counter()
    stream = (
        None
        if turn.catalog
        else stream_attach(
            lambda text: _problems(service, turn, text, request.reader and request.reader.notes),
            WITHHOLD,
            extract=lambda text: _readable(
                service, turn, request.reader.partial(text) if request.values_first else text
            ),
        )
    )
    problems, listed = _write(service, turn, request)
    stream_detach(stream)
    turn.timings['write_seconds'] = round(time.perf_counter() - began, 3)
    turn.withheld = [p for p in problems if p['kind'] in WITHHOLD]
    _finish(service, turn, listed)


def _write(service, turn, request):
    """→ (찾은 문제, 프로그램이 목록을 대신 보여 주는가)"""
    try:
        result = model_call.send(service, request.body, service.writer['model'], writer.STAGE)
    except Exception as error:
        from ...request_runtime import RequestStopped

        if isinstance(error, RequestStopped):
            raise
        problems = [{'kind': 'WRITER_CALL_FAILED', 'error': type(error).__name__}]
        turn.write_attempts.append({'problems': problems})
        return problems, False
    raw, cut = result.content.strip(), result.metrics.get('done_reason') == 'length'
    turn.answer, listed, problems, cut = _read(turn, request, raw, cut)
    if not listed:
        turn.answer = after_answer.recounted(service.kg, _readable(service, turn, turn.answer))
        if not problems:
            problems = _problems(
                service, turn, turn.answer, turn.selection.get('쓸 값과 계산') if request.values_first else None
            )
    elif request.own_list:
        turn.answer = course_lists.show(request.own_list)
    elif not problems:
        turn.answer = _with_list(service, turn, turn.answer)
    if cut:
        problems.append({'kind': 'WRITER_OUTPUT_LIMIT_REACHED'})
    turn.model_calls.append({'stage': writer.STAGE, 'metrics': result.metrics})
    turn.write_attempts.append(
        {
            'request_sha256': result.sha256,
            'response_content': raw,
            'display_text': turn.answer,
            'graph_list_rendered': listed and not problems,
            'problems': problems,
            'seconds': round(result.seconds, 3),
        }
    )
    return problems, listed


def _with_list(service, turn, lead):
    """모델이 쓴 앞부분(물은 것의 결론) 뒤에 프로그램의 전체 목록을 붙인다. 앞부분에 자료와 다른 값이 있으면 목록만 보여 준다."""
    lead = _readable(service, turn, lead) if lead else ''
    if lead and any(p['kind'] in WITHHOLD for p in _problems(service, turn, lead, None)):
        lead = ''
    groups = ['**' + group + '**  \n' + ', '.join(names) for group, names in turn.catalog.items()]
    return '\n\n'.join([lead, *groups] if lead else groups)


def _read(turn, request, raw, cut):
    """모델이 쓴 글 → (답, 프로그램이 목록을 대신 보여 주는가, 문제, 길이 한도에서 끊겼는가)"""
    answer, listed, problems = writer.catalog_choice(raw) if turn.catalog else (raw, False, [])
    if turn.catalog and cut and not turn.about_me:
        return '', True, [], False  # 목록을 직접 옮겨 쓰다 끊겼으면 프로그램이 목록만 보여 준다
    if request.values_first:
        turn.selection['쓸 값과 계산'], answer, problems = values_first.parse(raw)
    if request.own_list and cut and course_lists.copying(raw, request.own_list):
        return '', True, [], False
    return answer, listed, problems, cut


def _readable(service, turn, text):
    """자료의 칸 이름을 학생이 읽는 말로 바꾸고, 결론과 어긋난 첫마디를 뺀다."""
    text = after_answer.answer_names(text, turn.utterance)
    return after_answer.paced(scope_check.right_code(service.kg, text, turn.note), turn.grad, turn.note)


def _problems(service, turn, text, notes):
    """자료에 없는 숫자·낱말, 확정한 값과 다른 말, 정하지 않은 졸업 단정."""
    kg, question, note = service.kg, turn.utterance, turn.note
    return (
        number_check.allow(writer.check(text, question, note, kg.curriculum['이름']), text, question, note, notes)
        + answer_check.check(kg, text, question, note, turn.route)
        + graduation_check.check(
            text, turn.grad, question, note, transcript_context.target(turn.selection), turn.student_state, kg
        )
    )


def _finish(service, turn, listed):
    """내보낼 답에 빠진 안내를 붙인다. listed: 프로그램이 만든 목록이라 문장을 손대지 않는다."""
    kg, sel, note, grad, question = service.kg, turn.selection, turn.note, turn.grad, turn.utterance
    if turn.withheld and not grad and not turn.catalog:
        _drop_wrong_line(service, turn)
        if turn.withheld:
            return
        if not listed:
            turn.answer = after_answer.unseen(after_answer.closing(kg, sel, turn.answer), sel)
        return
    if turn.withheld:
        return
    answer = turn.answer
    if not listed:
        answer = after_answer.after(answer, kg, note, sel, question)
    if grad:
        if not listed:
            answer = after_answer.status(answer, note, sel, question)
        if turn.about_me:
            answer = graduation_check.actual_line(answer, grad, kg, turn.asked_as_current)
        answer = graduation_check.scope_line(answer, grad, kg, transcript_context.target(sel))
        if not listed:
            answer = after_answer.cohort(answer, kg, note, sel, question)
        if turn.about_me and not said_courses.asked_before(turn.student_state, turn.said):
            answer = graduation_check.offer_line(answer, grad, kg)
    elif not listed:
        answer = after_answer.unseen(after_answer.closing(kg, sel, answer), sel)
    turn.answer = answer


def _drop_wrong_line(service, turn):
    """곁가지 한 문장만 틀렸으면 그 문장을 빼고 내보낸다."""
    kg = service.kg

    def recheck(text):
        found = writer.check(text, turn.utterance, turn.note, kg.curriculum['이름']) + answer_check.check(
            kg, text, turn.utterance, turn.note, turn.route
        )
        return [p for p in found if p['kind'] in WITHHOLD]

    kept = after_answer.without_wrong_line(turn.answer, turn.withheld, recheck)
    if kept:
        turn.selection['뺀 문장'] = [value.get('문장') for p in turn.withheld for value in p['values']]
        turn.answer, turn.withheld = kept, []
