"""성적표(이수 내역)를 넣은 대화에서 이번 질문이 누구의 무엇을 묻는지.

학생이 화면에서 성적표를 넣으면 고르기 모델의 출력 형식에 '질문 대상'(본인 기록·규정·둘 다·다른 사람)과 '물은 것' 두 칸을 더하고,
두 칸의 뜻을 입력 맨 앞에 적어 준다(selection_format, selection_note). 성적표가 없으면 형식도 입력도 그대로다.
나머지 함수는 이 칸을 읽거나(target) 고쳐 적는(read_as) 곳에서 함께 쓴다."""

import re

from . import judging, transcript_cleanup

STATE_CONTRACT = 'GRAD_STATE_V1'  # 화면이 보내는 이수 내역의 형식 이름
TARGETS = ('본인 기록', '규정', '둘 다', '다른 사람')
TARGET_KEY, ASKED_KEY = '질문 대상', '물은 것'
OWN, RULE, BOTH = '본인 기록', '규정', '둘 다'
ANSWERABLE_ROUTES = ('LOOKUP', 'PERSONAL', 'CLARIFY', 'NO_EVIDENCE')  # 자료나 이수 내역으로 답할 수 있는 경로
REQUIREMENT_KINDS = {'요건', '영역', '과목 묶음'}
_INPUT_FACT = '[화면 입력] 학생이 화면에서 자기 이수 내역(와글 전체 성적 열람)을 넣었다. 프로그램이 그 이수 내역을 졸업 요건과 대조해 두었고, 물은 값은 프로그램이 계산한다.\n'
_FIELD_MEANINGS = (
    '[출력 칸 "질문 대상"·"물은 것"] "질문 대상"은 이번 질문이 무엇을 묻는지: '
    '"본인 기록"(질문하는 학생 자기의 이수 실적 — 자기가 들은 과목·학점, 자기 졸업 요건 충족·졸업 여부) / '
    '"규정"(학생 기록과 상관없이 정해진 기준·과목 정보·제도) / "둘 다"(한 질문에서 기준과 자기 실적을 함께 물음) / '
    '"다른 사람"(친구·다른 학생·가상의 학생 이야기). 앞 대화를 잇는 짧은 질문은 앞 질문의 대상을 이어 정한다. '
    '"물은 것"은 질문 대상이 본인 기록·둘 다일 때 학생 기록에서 알고 싶은 것(최대 3개, 규정·다른 사람이면 빈 목록): '
    '"연산"(전체 판정·충족 여부·학점·과목 수·과목 목록·이수 여부·부족한 것·기준보다 넘은 것·확인 못 한 것·가정)과 "항목"(요건 이름, 과목 하나면 "과목", 졸업 전체면 "전체"). '
    '과목 하나를 물으면 "과목 언급"에 학생이 쓴 과목 이름 그대로. "~을 들으면/빼면"처럼 가정하면 연산 "가정"과 "가정"에 더할 과목·뺄 과목·더할 학점.'
)


def valid(state):
    """화면에서 받은 상태에 이수 내역이 들어 있는가."""
    return (
        isinstance(state, dict)
        and state.get('contract') == STATE_CONTRACT
        and isinstance(state.get('transcript'), dict)
    )


def graduation_lookup(state):
    """이수 내역과 함께 넣은 졸업학점조회 값. 없으면 None."""
    return state.get('jolup') if isinstance(state.get('jolup'), dict) else None


def judged(kg, state):
    """이수 내역 → (졸업요건 판정 결과, 과목 목록). 이수 내역이 없으면 None. 판정과 값표가 같은 과목 목록을 쓴다."""
    if not valid(state):
        return None
    transcript = transcript_cleanup.transcript(kg, judging.view(state['transcript']))
    courses = transcript['courses']
    return judging.judge(kg, transcript, graduation_lookup(state)), courses


def target(sel):
    """고르기가 읽은 '질문 대상'. 칸이 없거나 모르는 값이면 None."""
    value = (sel or {}).get(TARGET_KEY)
    return value if value in TARGETS else None


def about_me(sel):
    """이번 질문이 학생 본인의 기록을 묻는가(규정과 함께 물은 것도)."""
    return target(sel) in (OWN, BOTH)


def picked_kinds(kg, sel):
    """고르기가 고른 항목들의 종류."""
    return {(kg.nodes.get(i) or {}).get('kind') for i in sel.get('nodes') or []}


def flat(text):
    """빈칸을 모두 뺀 글."""
    return re.sub(r'\s+', '', str(text or ''))


def resolved(sel):
    """고르기가 풀어 쓴 질문."""
    return str(sel.get('question_resolved') or '')


def change_reading(sel, reading):
    """질문 풀이를 바꾸고, 바꾸기 전의 풀이를 남긴다."""
    sel['풀이에서 되돌린 이름'] = {'앞': sel.get('question_resolved'), '뒤': None}
    sel['question_resolved'] = reading


def read_as(sel, reading, to=OWN):
    """이번 질문을 본인 기록(또는 둘 다)을 묻는 질문으로 고쳐 적는다."""
    sel[TARGET_KEY] = to
    sel['대상을 본인 기록으로'] = True
    change_reading(sel, reading)


def _asked_format(kg):
    """'질문 대상'과 '물은 것' 칸의 형식."""
    from . import requirement_values

    items = list(requirement_values.items(kg))
    names = {'type': 'array', 'maxItems': 4, 'items': {'type': 'string', 'minLength': 1, 'maxLength': 40}}
    supposed_credits = {
        'type': 'object',
        'additionalProperties': False,
        'required': ['항목', '학점'],
        'properties': {'항목': {'enum': items}, '학점': {'type': 'number'}},
    }
    supposed = {
        'type': 'object',
        'additionalProperties': False,
        'required': ['더할 과목', '뺄 과목', '학점'],
        'properties': {
            '더할 과목': names,
            '뺄 과목': names,
            '학점': {'type': 'array', 'maxItems': 3, 'items': supposed_credits},
        },
    }
    asked = {
        'type': 'object',
        'additionalProperties': False,
        'required': ['연산', '항목', '과목 언급', '가정'],
        'properties': {
            '연산': {'enum': list(requirement_values.OPS)},
            '항목': {'enum': items},
            '과목 언급': {'anyOf': [{'type': 'string', 'minLength': 1, 'maxLength': 40}, {'type': 'null'}]},
            '가정': {'anyOf': [supposed, {'type': 'null'}]},
        },
    }
    return {'enum': list(TARGETS)}, {'type': 'array', 'maxItems': 3, 'items': asked}


def selection_format(output_format, kg, state):
    """이수 내역이 있으면 고르기 출력 형식 맨 앞에 두 칸을 더한 사본, 없으면 받은 형식 그대로."""
    if not valid(state):
        return output_format
    target_format, asked_format = _asked_format(kg)
    order = [TARGET_KEY, ASKED_KEY] + list(output_format['required'])
    properties = dict(output_format['properties'], **{TARGET_KEY: target_format, ASKED_KEY: asked_format})
    return dict(output_format, required=order, properties={k: properties[k] for k in order})


def selection_note(state, conversation_id=None, previous=0):
    """이수 내역이 있으면 고르기 입력 맨 앞에 붙일 글(이수 내역을 넣었다는 사실과 두 칸의 뜻), 없으면 None. 대화 번호와 앞 질문 수는 쓰지 않는다."""
    if not valid(state):
        return None
    return _INPUT_FACT + _FIELD_MEANINGS
