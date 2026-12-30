"""이수 내역이 있는 대화의 앞면. service.py·turn.py·stages가 이 모듈의 이름으로 부른다.

고르기 앞: 출력 형식과 입력 글(selection_format, selection_note). 고르기 뒤: 질문 대상 바로잡기(own_scope, carry, resolved_courses, retaking).
작성 앞: 이수 내역을 붙일지(wanted_t), 판정(judged), 작성 입력(attach_t, service, service_guide). 답 뒤: 내 기록 표시(own_record)와 검사 도우미(quotients).
이수 내역이 없으면 어느 것도 요청을 바꾸지 않는다. 여기 정의가 없는 이름은 아래에서 불러와 다시 내보내는 것이다."""

import json
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

# own_question이 rules를 먼저 불러와야 나머지가 서로 물리지 않는다
from .own_question import carry, own_scope, resolved_courses, retaking
from .own_answer_input import TABLE_KEY, attach_t
from .own_question_words import OTHERS as _OTHERS
from .own_question_words import RULE_ASK
from .own_turn import past_turns
from .question_target import BOTH, OWN, RULE, TARGET_KEY, about_me, judged, selection_format, selection_note, target
from .question_target import flat as _flat
from .question_target import valid as _valid
from .service_notes import service, service_guide
from .stated_values import STATED_KEY

ROUTES = ('LOOKUP', 'PERSONAL', 'NO_EVIDENCE')  # 규정을 물은 질문에 이수 내역을 붙이는 경로
_NO_ATTACH_ROUTES = ('GUARD', 'SERVICE', 'OUT_OF_SCOPE')
WITHHOLD = {'GRAD_VERDICT_BEYOND_JUDGMENT', 'GRAD_VERDICT_NOT_JUDGED'}

# '심층상담은', '대학영어1은'처럼 무엇에 대한 것인지만 말한 이어 묻기
_TOPIC = re.compile(
    r'^\s*(?:그럼|그러면|그리고)?\s*[^\s?!.]{1,14}(?:\s+[^\s?!.]{1,10}){0,2}(?:은|는|도)\s*요?\s*[?？~.]*\s*$'
)
_OTHER_TYPE = re.compile(r'편입|전과|재입학|부전공|복수\s*전공|연계\s*전공|융합\s*전공')
# 'P로 받은 과목', '들은 과목'
_MY_RECORD = re.compile(
    r'(?<![A-Za-z])(?:[A-DFPSUW][+0]?|NP)\s*(?:성적|학점)?\s*(?:로|를|을|이|가)?\s*(?:받은|맞은|나온|뜬)|(?:들은|이수한|수강한)\s*(?:과목|거|것|교양|전공)'
)
# 부족한 것을 예외로 두는 말
_EXCEPT = re.compile(r'(?:이외|외에|외의|외엔|외는|제외|빼고|뺀|말고)')


# 이수 내역을 붙일지
def _record_attach(sel, why_not, **more):
    """붙이는지와 붙이지 않는 까닭을 기록한다. → 붙이는가"""
    sel['grad_attach'] = {'붙임': why_not is None, **more, **({'안 붙인 이유': why_not} if why_not else {})}
    return why_not is None


def _wanted_for_rule(sel, route, state):
    """규정을 물은 질문: 답할 수 있는 경로이고 질문의 학번이 이수 내역의 학번과 같으면 붙인다."""
    year = (sel.get('slots') or {}).get('admission_year')
    own_year = state['transcript'].get('admission_year')
    why_not = None
    if route not in ROUTES:
        why_not = '경로 ' + str(route)
    elif isinstance(year, int) and isinstance(own_year, int) and year != own_year:
        why_not = '다른 학번(%s) 질문' % year
    return _record_attach(sel, why_not)


def _topic_only(sel, route, state, question, conversation):
    """'심층상담은'처럼 무엇에 대한 것인지만 말해, 무엇을 묻는지는 앞 질문에서 이어 받아야 하는가."""
    if (
        route not in ('LOOKUP', 'CLARIFY', 'NO_EVIDENCE', 'PERSONAL')
        or not past_turns(conversation)
        or not (sel.get('nodes') or sel.get('courses'))
        or not _TOPIC.search(question or '')
        or _OTHERS.search(question or '')
        or _OTHER_TYPE.search('%s %s' % (question, sel.get('question_resolved') or ''))
    ):
        return False
    return _wanted_for_rule(sel, 'LOOKUP', state)


def wanted_t(sel, route, state, question='', conversation=None):
    """이 질문에 이수 내역을 붙일지. 까닭은 sel['grad_attach']에 남긴다."""
    if not _valid(state):
        return False
    reading = sel.get('question_resolved') or ''
    if (
        target(sel) == RULE
        and route in ('CLARIFY', 'NO_EVIDENCE')
        and not any(sel.get(k) for k in ('nodes', 'courses', 'cypher'))
        and _MY_RECORD.search(reading)
        and not RULE_ASK.search(reading)
    ):  # 'P로 받은 과목 뭐뭐야'
        sel[TARGET_KEY] = OWN
        sel['대상을 본인 기록으로'] = True
    if target(sel) == RULE and _topic_only(sel, route, state, question, conversation):
        sel['주제만 말한 이어 묻기'] = True
        return True
    if not about_me(sel):
        return _wanted_for_rule(sel, route, state)
    why_not = '경로 ' + str(route) if route in _NO_ATTACH_ROUTES else None
    return _record_attach(sel, why_not, **{TARGET_KEY: target(sel)})


def no_catalog(sel):
    """본인 기록만 물었으면 작성 출력의 '전체목록표시' 선택지를 열지 않는다."""
    return target(sel) == OWN


# 이수 내역의 과목과 전공유형
def course_names(kg, state):
    """이수 내역의 과목 가운데 학수번호도 이름도 편성표에 없는 것의 이름."""
    if not _valid(state):
        return []
    codes = {node['attrs'].get('code') for node in kg.courses.values()}
    names = {_flat(node['name']) for node in kg.courses.values()}
    return [
        str(c.get('과목명'))
        for c in state['transcript'].get('courses') or []
        if c.get('과목명') and c.get('학수번호') not in codes and _flat(c['과목명']) not in names
    ]


def other_major(kg, sel, state, utterance):
    """본인 기록을 물으면서 부전공·복수전공처럼 이 교육과정에 적용되지 않는 전공유형을 골랐고 단일전공이라고 말하지 않았으면,
    다전공 학생으로 보아 판정하지 않게 한 상태 사본. 저장된 이수 내역은 바꾸지 않는다."""
    if not _valid(state) or not about_me(sel):
        return state
    picked = [i for i in sel.get('nodes') or [] if i in kg.nodes and kg.nodes[i]['kind'] == '전공유형']
    if not picked or any(kg.applies(i) for i in picked):
        return state
    dept, spoken = _flat(kg.curriculum.get('학과')), _flat(utterance)
    applied = [_flat(n['name']) for i, n in kg.nodes.items() if n['kind'] == '전공유형' and kg.applies(i)]
    if any(name and name in spoken for full in applied for name in (full, full.replace(dept, ''))):
        return state
    jolup = dict(state['jolup']) if isinstance(state.get('jolup'), dict) else {}
    sel['다전공으로 봄'] = [kg.nodes[i]['name'] for i in picked]
    return dict(state, jolup=dict(jolup, 다전공='복수전공'))


def own_record(kg, sel, state, route):
    """답 아래 '내 기록' 표시 값 → {'grad_record': ...}, 보일 것이 없으면 {}. 답이나 모델 요청은 바꾸지 않는다."""
    if not _valid(state):
        return {}
    from . import my_record

    try:
        record = my_record.record(kg, sel, judged(kg, state), state, route)
    except (KeyError, TypeError, ValueError, IndexError, StopIteration) as error:  # 표시가 답을 막지 않게
        sel['grad_record_error'] = type(error).__name__
        return {}
    return {'grad_record': record} if record else {}


# 답 검사 도우미
def _heads(result):
    """판정한 요건 이름의 첫 낱말('졸업'으로 시작하는 것은 뺌)."""
    names = (str(row.get('요건') or '').split() for row in (result or {}).get('요건별') or [])
    return {words[0] for words in names if words and not words[0].startswith('졸업')}


def _lacking(result):
    """부족한 요건과 그 안의 빠진 과목·영역의 이름."""
    out = []
    for row in (result or {}).get('요건별') or []:
        if row.get('결과') == '부족':
            out += [row.get('요건')] + list(row.get('빠진 과목') or []) + list(row.get('빠진 영역') or [])
    return [_flat(x) for x in out if x]


def _excepted(before, lacking):
    """'전공필수 3학점 부족 외에는 …'처럼 부족한 것을 예외로 둔 글인가."""
    return any(name in _flat(before[: found.start()]) for found in _EXCEPT.finditer(before) for name in lacking)


def _taking_credits(table):
    """지금 듣는 과목들의 학점 합. 듣는 과목이 없으면 None(값표에는 과목마다만 적혀 있다)."""
    from . import requirement_values

    rows = table.get(requirement_values.NOW_KEY) if isinstance(table, dict) else None
    if isinstance(rows, dict):
        rows = [x for group in rows.values() if isinstance(group, list) for x in group]
    if not rows:
        return None
    found = (re.search(r' (\d+(?:\.\d+)?)학점', str(row)) for row in rows)
    return sum((Decimal(m[1]) for m in found if m), Decimal(0))


def _filled_rates(table):
    """요건마다 기준 가운데 채운 비율(%)과 나머지."""
    rates, rows = set(), table.get('요건별')
    for row in rows.values() if isinstance(rows, dict) else ():
        have = re.search(r'학생 (\d+(?:\.\d+)?)학점', str(row))
        need = re.search(r'기준 (\d+(?:\.\d+)?)학점', str(row))
        if have and need and Decimal(need[1]):
            rate = Decimal(have[1]) / Decimal(need[1]) * 100
            rates |= {rate, 100 - rate}
    return rates


def quotients(problems, question, user):
    """근거에 없는 숫자로 잡힌 값 가운데, 값표의 학점·과목 수를 학생이 질문에 쓴 수로 나눈 몫(117학점 ÷ 7학기 = 16.71)과
    기준 가운데 채운 비율은 근거 있는 셈으로 보고 뺀다. 답이 적은 자릿수로 반올림해 견준다. 나누는 수는 2 이상 1000 미만."""
    table = (user or {}).get(TABLE_KEY)
    if not table or not any(p.get('kind') == 'NUMBER_NOT_IN_EVIDENCE' for p in problems):
        return problems
    counted = re.findall(r'(\d+(?:\.\d+)?)\s*(?:학점|과목)', json.dumps(table, ensure_ascii=False))
    dividends = {Decimal(n) for n in counted}
    said = {Decimal(n) for n in re.findall(r'(?<![\d.])\d+(?:\.\d+)?(?![\d.])', str(question or ''))}
    divisors = {n for n in said if 2 <= n < 1000}
    taking = _taking_credits(table)
    exact = _filled_rates(table) | (set() if taking is None else {taking})

    def computed(text):
        value = Decimal(text)
        step = Decimal(1).scaleb(value.as_tuple().exponent)
        try:
            return value > 0 and (
                any((a / b).quantize(step, ROUND_HALF_UP) == value for a in dividends for b in divisors)
                or any(x.quantize(step, ROUND_HALF_UP) == value for x in exact)
            )
        except InvalidOperation:  # 자릿수가 28을 넘는 수
            return False

    out = []
    for problem in problems:
        if problem.get('kind') == 'NUMBER_NOT_IN_EVIDENCE':
            problem = dict(problem, values=[v for v in problem['values'] if not computed(v)])
            if not problem['values']:
                continue
        out.append(problem)
    return out
