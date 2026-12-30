"""고르기 모델에 보낼 요청을 만들고(request) 돌아온 답을 읽는다(parse). stages/understand가 부른다.

모델은 답을 쓰지 않고 처리 방식·항목·언급한 이름·학생 조건·학점 숫자·조회문만 고른다. 지시문과 메뉴와 출력 형식은 selection_prompt가 만든다.
parse는 옮긴 구절이 사용자 글에 정말 있는지 대조하고, 연도·학생 유형·학점은 원문 구절에서 프로그램이 정한다."""

import json
import re

from ..knowledge.year_ranges import AXES
from ..rules import requirement_rules
from . import follow_up_format, said_numbers, selection_prompt, student_conditions
from .course_mentions import suggestions
from .name_linking import check_mentions
from .selection_prompt import NODE_HEAD, ROUTES
from .short_names import more_suggestions

# 다른 파일이 selection의 이름으로 부르는 것
INSTRUCTIONS, instructions = selection_prompt.INSTRUCTIONS, selection_prompt.instructions
menu, system, output_format = selection_prompt.menu, selection_prompt.system, selection_prompt.output_format

STAGE = 'SEMANTIC_QUERY'
LOG_HEAD = (
    '[앞 대화 기록 — 프로그램이 이 대화의 앞 물음과 답 전체에서 뽑은 표. "처음에·아까·그것" 같은 말이 가리키는 대상, '
    '앞에서 말한 입학연도·교육과정 적용연도·학년·학기 같은 조건은 여기서 찾는다]'
)


# ---------------- 요청 ----------------
def request(kg, system_text, fmt, history, question, model, options, log=None, note=None):
    """고르기 모델에 보낼 요청. history는 원문 그대로 주는 앞 대화, log는 그보다 앞까지 담은 대화 기록표(conversation_log.table),
    note는 이수 내역을 넣은 대화의 안내글(transcript_context.selection_note)."""
    messages = [{'role': 'system', 'content': system_text}] + _numbered(history)
    content = _question_text(kg, question, history, note)
    if log:
        content = LOG_HEAD + '\n' + '\n'.join(log) + '\n\n[이번 질문]\n' + content
    if note and history:  # 앞 질문이 물은 것과 이번에 바뀐 것을 먼저 적고 풀이를 쓰게 한다
        fmt = follow_up_format.shape(fmt)
        content = follow_up_format.text(messages[1:], note + '\n\n' + content, question)
    elif note:
        content = note + '\n\n' + content
    messages.append({'role': 'user', 'content': content})
    return {
        'model': model,
        'messages': messages,
        'format': fmt,
        'stream': False,
        'think': False,
        'options': options,
        'keep_alive': -1,
        'truncate': False,
    }


def _numbered(history):
    """앞 대화 그대로, 질문마다 몇 번째인지 붙여서."""
    out, turn = [], 0
    for message in history:
        if message['role'] == 'user':
            turn += 1
            out.append({'role': 'user', 'content': f"[{turn}번째 질문]\n" + message['content']})
        elif message['role'] == 'assistant':
            out.append({'role': 'assistant', 'content': message['content']})
    return out


def _question_text(kg, question, history, note):
    """이번 질문 글. 앞에 과목 약칭 후보('운체 → 운영체제')와, 앞 대화가 있으면 학생 조건을 적는 요령을 붙인다."""
    candidates = suggestions(question, kg.courses)
    if note and history:  # 이름의 앞부분을 그대로 쓴 말('자료')은 줄임말이 아님
        more = more_suggestions(question, kg, candidates, items=True)
        candidates = {**candidates, **{word: names for word, names in more.items() if word not in names[0]}}
    if history:
        question = (
            '[조건의 출처] 현재 묻는 사람에게 해당하는 학생 유형이 앞 대화에서 밝혀졌으면 '
            '학생 조건 기록에 그 유형·누구의 말인지·사용자 원문을 남긴다. 타인의 상황이나 가정은 구분한다.\n' + question
        )
    if candidates:
        references = '\n'.join(f"{word} → {', '.join(names)}" for word, names in candidates.items())
        question = '[과목명에서 추출한 약칭 후보 · 문맥에 맞을 때만 참조]\n' + references + '\n\n' + question
    return question


# ---------------- 읽기 ----------------
def parse(kg, content, said='', answers=(), own_year=None):
    """고르기의 답(JSON 글)을 읽어 (고르기 결과, 버린 항목 ID)를 돌려준다. 형식이 깨졌으면 예외를 낸다.
    said는 지금까지의 사용자 글(이번 질문이 끝), own_year는 화면에 넣은 이수 내역의 학번(없으면 None).
    조건(slots)은 옮긴 구절이 사용자 글에 실제로 있을 때만 쓴다."""
    sel = json.loads(content)
    turns = [said] if isinstance(said, str) else list(said)
    if own_year:
        from . import follow_up

        follow_up.own_only(kg, sel, [str(t) for t in turns])
    scope = sel['list_courses']
    if scope not in ('전체', '일부', '해당없음'):
        raise ValueError('과목 목록 범위')
    sel['course_list_scope'] = scope
    sel['list_courses'] = scope != '해당없음'
    extra_year = sel.pop('year', None)  # 형식에 없는 칸은 쓰지 않고 적어만 둔다
    unsupported = {} if extra_year is None else {'year': [extra_year]}
    credits, years = _read_numbers(kg, sel, turns, answers, own_year)
    _read_slots(kg, sel, turns, credits, years, unsupported)
    _read_student_records(kg, sel, turns)
    _drop_unsaid_conditions(kg, sel, turns, own_year)
    requirement_rules.asked_names(kg, sel, turns[-1] if turns else '')
    dropped = _read_nodes(kg, sel)
    _read_mentions(kg, sel, turns, answers)
    if sel.get('route') not in ROUTES:
        raise ValueError('PV2_ROUTE')
    return sel, dropped


def _read_numbers(kg, sel, turns, answers, own_year):
    """학점 숫자 칸을 요건에 잇는다 → (영역 학점 계산 행, 학점이 아니라 연도였던 수). 기준과 견줄 행은 sel['credit_observations']."""
    sel.pop('credit_observations', None)
    numbers = sel.pop('numbers', None) or []
    sel.pop('said_credits', None)
    years = said_numbers.year_numbers(numbers, turns, answers, kg.curriculum['연도'], sel.get('question_resolved'))
    if years:
        sel['연도로 되돌린 숫자'] = [year for _number, year in years]
        numbers = [m for m in numbers if not any(m is number for number, _year in years)]
    if own_year is None and not sel['list_courses']:  # 말로 한 학점(앞 질문의 것도) — 비교와 셈이 같은 값을 쓴다
        numbers, heard = said_numbers.heard(kg, numbers, turns)
        if heard:
            sel['said_credits'] = heard
    observations, credits, links = said_numbers.bind_numbers(kg, numbers, turns, sel['list_courses'])
    if observations:
        sel['credit_observations'] = observations
    if links:
        sel['number_links'] = links
    return credits, years


def _read_slots(kg, sel, turns, credits, years, unsupported):
    """연도 축과 조건 칸 → sel['slots'](값), sel['slot_quotes'](근거로 쓴 구절), sel['unsupported_slots'](쓰지 않은 것)."""
    kept = {}
    for axis in AXES:
        value = sel.pop(axis, None)
        if isinstance(value, dict):
            quote = value.get('quote')
            year, why = student_conditions.year_from_quote(axis, quote, turns)
            if year is not None:
                kept[axis] = [{'name': axis, 'value': year, 'quote': quote}]
            else:
                unsupported[axis] = [{'name': axis, 'quote': quote, '이유': why}]
    for _number, year in years:
        # 학점 칸에서 뺀 교육과정 연도는 교육과정 연도 칸으로. 자료의 연도면 비워 두고, 확정 단계(confirmation.resolve)가 자료 연도를 물은 것으로 다룬다
        if year['교육과정']:
            kept.pop('curriculum_year', None)
            if year['교육과정'] != kg.curriculum['연도']:
                kept['curriculum_year'] = [{'name': 'curriculum_year', 'value': year['교육과정'], 'quote': year['말']}]
    said = [_norm(t) for t in turns]
    for condition in sel.pop('conditions', None) or []:
        name, value, quote = condition['name'], condition.get('value'), _norm(condition.get('quote'))
        supported = name not in AXES and name != 'credits' and bool(quote) and any(quote in t for t in said)
        # 값이 그래프 항목(계열 등)이면 그 이름이 인용 안에 있어야 받는다
        if (
            supported
            and isinstance(value, str)
            and value in kg.nodes
            and not student_conditions.value_supported(kg, value, [condition.get('quote')])
        ):
            supported = False
            condition = dict(condition, 이유='값이 인용에 없음')
        (kept if supported else unsupported).setdefault(name, []).append(condition)
    sel['slots'] = {name: rows[-1]['value'] for name, rows in kept.items()}
    if credits:
        sel['slots']['credits'] = credits
    sel['slot_quotes'] = kept
    sel['unsupported_slots'] = unsupported


def _read_student_records(kg, sel, turns):
    """학생 조건 기록에서 이번 질문이 가리키는 학생의 입학연도와 학생 유형을 정한다."""
    type_ids = {node['name']: node['id'] for node in kg.concepts if node['kind'] == '학생 유형'}
    records = [_checked_record(kg, sel, entry, turns, type_ids) for entry in sel.pop('학생 조건 기록', [])]
    sel['student_condition_records'] = records
    active = [row for row in records if row['이번 질문 대상과 조건이 일치'] and row['사용자_턴']]
    slots = sel['slots']
    _admission_from_records(sel, active, turns)
    admission = slots.get('admission_year')
    types = {row['학생 유형'] for row in active if row.get('학생 유형')}
    if len(types) == 1 and next(iter(types)) in type_ids:
        slots['student_type'] = type_ids[next(iter(types))]
    elif not types and active and type(admission) is int and student_conditions.cohort(kg, admission):
        slots['student_type'] = student_conditions.cohort(kg, admission)
    if active and slots.get('student_type'):
        record = active[-1]
        sel['active_student_condition'] = {
            '대상': record['대상'],
            '조건 성격': record['조건 성격'],
            '학생 유형': kg.name(slots['student_type']),
            '입학연도': admission if type(admission) is int else None,
            '사용자 원문': record['사용자 원문'],
            '사용자 턴': record['사용자_턴'],
        }


def _checked_record(kg, sel, entry, turns, type_ids):
    """기록 하나에 그 말이 나온 질문 번호를 붙인다. 학생 유형 이름이 그 질문에 없으면 지운다('2024 교육과정 필수교양 알려줘'에 이공계열을 적은 것)."""
    quote = entry['사용자 원문'].strip()
    said_in = [i for i, text in enumerate(turns, 1) if quote and quote in text]
    kind = entry.get('학생 유형')
    texts = [turns[i - 1] for i in said_in] or turns
    if kind in type_ids and not student_conditions.value_supported(kg, type_ids[kind], texts):
        sel.setdefault('student_type_unsupported', []).append({'학생 유형': kind, '사용자 원문': quote})
        entry = {**entry, '학생 유형': None}
    return dict(entry, 사용자_턴=said_in)


def _admission_from_records(sel, active, turns):
    """입학연도 칸이 비었으면 기록에 적힌 학번(앞 질문에서 말한 것)으로 채운다. 칸과 기록이 다르면 칸을 따르고 어긋남만 적는다 — 다른 학번은 비교 대상일 수 있다."""
    slots, years = sel['slots'], set()
    quoted = [row['입학연도 원문'] for row in active if row.get('입학연도 원문')]
    for quote in quoted:
        year, _why = student_conditions.year_from_quote('admission_year', quote, turns)
        if type(year) is int:
            years.add(year)
    in_slot = slots.get('admission_year')
    if in_slot is None and len(years) == 1:
        year = next(iter(years))
        slots['admission_year'] = year
        sel['slot_quotes']['admission_year'] = [
            {'name': 'admission_year', 'value': year, 'quote': quoted[0], '출처': '학생 조건 기록'}
        ]
    elif in_slot is not None and years and years != {in_slot}:
        sel['student_condition_conflict'] = {'기록 입학연도': sorted(years), '축 입학연도': in_slot, '따른 것': '축'}


def _drop_unsaid_conditions(kg, sel, turns, own_year):
    """질문 풀이에서 학생이 말하지 않은 학생 조건을 지운다. 지시어를 푼 말은 남겨야 하므로 통째로 빼지 않고, 다 지워지지 않을 때만 풀이를 비운다."""
    resolved = sel.get('question_resolved')
    extra = student_conditions.unsupported_conditions(kg, resolved, turns, own_year)
    if extra:
        stripped = student_conditions.strip_conditions(resolved, extra)
        sel['question_resolved_dropped'] = {
            '질문 풀이': resolved,
            '사용자 글에 없는 조건': extra,
            '고친 질문 풀이': stripped,
        }
        sel['question_resolved'] = stripped


def _read_nodes(kg, sel):
    """항목 ID에서 메뉴용 머리를 떼고 그래프에 있는 것만 남긴다 → 버린 ID들. 조회문에 따라 들어온 머리도 뗀다."""
    nodes = [x[len(NODE_HEAD) :] if isinstance(x, str) and x.startswith(NODE_HEAD) else x for x in sel.get('nodes', [])]
    headed = re.compile(r'(?<![A-Za-z0-9_])' + re.escape(NODE_HEAD) + r'([A-Za-z][A-Za-z0-9_.]*)')
    for key in ('cypher', 'cypher_meaning'):
        if isinstance(sel.get(key), str):
            sel[key] = headed.sub(lambda m: m.group(1) if m.group(1) in kg.nodes else m.group(0), sel[key])
    sel['nodes'] = [x for x in dict.fromkeys(nodes) if x in kg.nodes]
    return [x for x in nodes if x not in kg.nodes]


def _read_mentions(kg, sel, turns, answers):
    """언급한 이름은 사용자 글이나 앞 답에 있거나 그래프 과목의 이름과 똑같은 것만 남긴다. 과목·표 행에 잇는 일은 name_linking.link_names."""
    sel.pop('courses', None)
    sel['mentions'], sel['unsupported_mentions'] = check_mentions(kg, sel.get('mentions') or [], turns, list(answers))
    sel['courses'] = []


def _norm(text):
    return re.sub(r'[\s\W_]+', '', str(text)).lower()
