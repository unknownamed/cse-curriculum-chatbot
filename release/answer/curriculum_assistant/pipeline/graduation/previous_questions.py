"""대화마다 앞 질문에서 기억해 두는 것: 고르기가 읽은 질문 대상, 프로그램이 고친 뒤의 대상과 고른 항목, 성적표의 학번."""

from collections import OrderedDict
from typing import NamedTuple

from . import judging
from .question_target import STATE_CONTRACT, TARGET_KEY

_REMEMBER = 2000  # 기억하는 대화 수(오래된 것부터 버림)
_READ = OrderedDict()  # 대화 번호 → 최근 두 턴의 (턴, 고르기가 읽은 대상)
_SETTLED = OrderedDict()  # 대화 번호 → 최근 네 턴의 Settled


class Settled(NamedTuple):
    """답을 마친 질문 하나."""

    turn: int
    target: str | None  # 프로그램이 고친 뒤의 질문 대상
    question: str
    nodes: list
    courses: list


def _keep(memory, conversation_id, rows):
    """대화마다의 기록. 오래된 대화부터 지운다."""
    memory[conversation_id] = rows
    memory.move_to_end(conversation_id)
    while len(memory) > _REMEMBER:
        memory.popitem(last=False)


def remember(kg, sel, conversation_id, turn):
    """고르기가 읽은 이번 질문의 대상을 적어 둔다."""
    if conversation_id:
        before = [row for row in _READ.get(conversation_id) or [] if row[0] < turn][-1:]
        _keep(_READ, conversation_id, before + [(turn, sel.get(TARGET_KEY))])


def previous_target(conversation_id):
    """바로 앞 질문을 고르기가 무엇을 묻는 질문으로 읽었는지. 이번 질문은 이미 적혀 있어 끝에서 둘째 줄을 본다."""
    rows = _READ.get(conversation_id) or [] if conversation_id else []
    return rows[-2][1] if len(rows) > 1 else None


def settle(conversation_id, turn, sel, utterance):
    """이번 질문의 최종 대상과 고른 항목을 적어 둔다 — 다음 질문이 본인 질문을 이은 말인지는 글자가 아니라 이 대상으로 가린다."""
    if not conversation_id:
        return
    before = [row for row in _SETTLED.get(conversation_id) or [] if row.turn < turn][-3:]
    now = Settled(
        turn, sel.get(TARGET_KEY), str(utterance or ''), list(sel.get('nodes') or []), list(sel.get('courses') or [])
    )
    _keep(_SETTLED, conversation_id, before + [now])


def settled(conversation_id, turn):
    """turn번째 질문보다 앞선 질문들(최근 네 턴까지)."""
    return [row for row in _SETTLED.get(conversation_id) or [] if row.turn < turn] if conversation_id else []


def _transcript(student_state):
    """화면에 넣은 이수 내역. 없으면 None."""
    if not isinstance(student_state, dict) or student_state.get('contract') != STATE_CONTRACT:
        return None
    found = student_state.get('transcript')
    return found if isinstance(found, dict) else None


def own_year(student_state):
    """화면에 넣은 이수 내역의 학번(없으면 None)."""
    year = (_transcript(student_state) or {}).get('admission_year')
    return year if type(year) is int else None


def seed(kg, sel, state, student_state):
    """기억해 둔 본인 조건(state)에 학번이 없으면 성적표의 학번을 더한다. 이 학과의 성적표이고 자료 연도와 학번이 다를 때만.
    기억에는 넣지 않는다 — 성적표를 바꾸거나 빼면 따라 바뀌어야 한다."""
    transcript = _transcript(student_state)
    if transcript is None or (state or {}).get('admission_year') or sel.get(TARGET_KEY) == '다른 사람':
        return state
    year, dept = transcript.get('admission_year'), transcript.get('department')
    if (
        type(year) is not int
        or year == kg.curriculum['연도']
        or not dept
        or judging._n(dept) != judging._n(kg.curriculum['학과'])
    ):
        return state
    return dict(state or {}, admission_year=year, quote='화면에 넣은 이수 내역의 학번', quote_turn=0)
