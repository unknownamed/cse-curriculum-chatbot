"""대화마다 학생 본인의 조건(입학연도·학생 유형)을 기억하고 다음 질문에 채운다. 모델을 부르지 않는다.

학생이 한 번 말한 본인 조건은 바꿔 말하지 않으면 대화 끝까지 그대로다. 고르기는 이번 질문에서 새로 말하거나 바꾼 조건만 적는다.
  keep_own  이수 내역이 있는 대화에서, 앞 질문의 남의 학번이 본인 학번 칸에 옮겨 온 것을 뺀다
  apply     이번 질문이 본인 이야기이고 새로 말하지 않은 칸을 기억한 조건으로 채운다(다른 사람·가정 이야기면 쓰지 않는다)
  correct   '09가 아니라 19였어'처럼 고쳐 말한 입학연도로 바꾼다
  update    이번 질문 뒤에 기억할 조건을 만든다
이 순서로 부른다(stages/understand, 끝의 update만 service). 기억한 조건은 같은 대화의 바로 다음 질문에만 이어 쓴다.
기억하는 칸: admission_year, student_type(+이름), quote·quote_turn(근거가 된 말), topic(바로 앞 질문이 다룬 다른 학번),
corrected_to(고친 연도 짝), retracted(물린 연도)."""

import re

from . import student_conditions

NOT_ACADEMIC = ('SERVICE', 'GUARD')  # 학사 질문이 아닌 경로


def lines(state):
    """고르기 입력에 붙일 상태 한 줄(없으면 None)."""
    if not state:
        return None
    parts = []
    if state.get('admission_year'):
        parts.append('입학연도 %d' % state['admission_year'])
    if state.get('student_type_name'):
        parts.append('학생 유형 %s' % state['student_type_name'])
    if not parts:
        return None
    line = (
        '[대화 상태 — 학생 본인이 앞에서 말한 조건(프로그램 기록, 다시 적지 않는다): %s (사용자 원문 "%s", %d번째 질문)'
        % (', '.join(parts), state['quote'], state['quote_turn'])
    )
    t = state.get('topic')
    if t:  # 바로 앞 질문이 본인이 아닌 다른 학번을 다룸
        line += ' / 바로 앞 질문에서 다룬 다른 학번: %d (사용자 원문 "%s", %d번째 질문)' % (
            t['admission_year'],
            t['quote'],
            t['quote_turn'],
        )
    return line + ']'


def _squeeze(text):
    """빈칸을 모두 뗀 글."""
    return ''.join(str(text or '').split())


def _is_current(record):
    return record.get('이번 질문 대상과 조건이 일치')


def _slot_quote(sel):
    """입학연도 칸의 근거로 적힌 말(없으면 빈 dict)."""
    return ((sel.get('slot_quotes') or {}).get('admission_year') or [{}])[0]


def _quotes(sel, axis):
    """그 연도 칸에 옮긴 말들(빈칸 뗀 글)."""
    rows = (sel.get('slot_quotes') or {}).get(axis) or []
    return [_squeeze(q.get('quote')) for q in rows if isinstance(q, dict) and _squeeze(q.get('quote'))]


def _other_or_hypothesis(sel, table=False):
    """이번 질문이 다른 사람이나 가정 이야기인가. table은 학번이 이수 내역에서 온 것일 때 — 학생이 실제로 한 말이고, 다른 사람이거나 학번을 가정한 것일 때만 True.
    '교양 26학점이면 채운 건가요'의 학점 가정으로 이수 내역의 학번까지 쓰지 않게 되는 것을 막는다."""
    current = [r for r in sel.get('student_condition_records') or [] if _is_current(r)]
    if table:
        return any(
            r.get('사용자_턴')
            and (r.get('대상') != '본인' or (r.get('조건 성격') == '가정' and r.get('입학연도 원문')))
            for r in current
        )
    return any(r.get('대상') != '본인' or r.get('조건 성격') == '가정' for r in current)


# ---------------- 옮겨 온 남의 학번 빼기 ----------------
def drop_unmatched(sel):
    """학번·적용연도 칸에 옮긴 말이 조건 기록에서 모두 '이번 질문 대상과 일치하지 않음'이면 그 칸을 비운다('친구는 2025학번이에요' 뒤에 본인 교양을 물은 것).
    비운 칸은 apply가 본인 조건으로 채운다. 이수 내역에 학번이 없는 대화에서 쓴다."""
    records, slots = sel.get('student_condition_records') or [], sel.get('slots') or {}
    for axis in ('admission_year', 'curriculum_year'):
        quotes = _quotes(sel, axis)
        about = [r for r in records if _says(r, quotes)]
        if slots.get(axis) is None or not about or any(map(_is_current, about)):
            continue
        sel.setdefault('year_unmatched', {})[axis] = {'값': slots[axis], '옮긴 말': quotes}
        slots.pop(axis)
        sel['slot_quotes'].pop(axis, None)


def _says(record, quotes):
    """이 조건 기록이 옮긴 말 가운데 하나를 담고 있나."""
    return any(q in _squeeze(record.get('입학연도 원문')) or q in _squeeze(record.get('사용자 원문')) for q in quotes)


def keep_own(sel, state, own, utterance):
    """고르기가 앞 질문에서 옮겨 온 남의 학번을 본인 입학연도 칸에서 뺀다. own은 이수 내역의 입학연도.
    남기는 것: 이번 질문에 적힌 학번, 다른 사람을 묻는 질문의 학번, 규정 질문이 이어받은 바로 앞 질문의 학번, 이어지는 가정, 본인 학번.
    적용 교육과정 칸은 학생의 학번이 아니라 규정의 연도일 수 있어 건드리지 않는다."""
    if own is None:
        drop_unmatched(sel)
        return
    if sel.get('질문 대상') == '다른 사람':
        return
    year, quotes = (sel.get('slots') or {}).get('admission_year'), _quotes(sel, 'admission_year')
    if type(year) is not int or not quotes or year in _years_to_keep(sel, state or {}, own):
        return
    records = sel.get('student_condition_records') or []
    in_question = any(q in _squeeze(utterance) for q in quotes)
    if in_question and _is_asked_year(sel, records, year, quotes):
        return
    supposed = any(
        r.get('대상') == '본인'
        and r.get('조건 성격') == '가정'
        and _is_current(r)
        and any(q in _squeeze(r.get('입학연도 원문')) for q in quotes)
        for r in records
    )
    if not supposed:  # '만약 2025학번이면'을 잇는 질문은 남긴다
        _drop_year(sel, records, year, quotes)


def _years_to_keep(sel, state, own):
    """본인 학번과, 규정 질문이면 바로 앞 질문이 다룬 학번(본인 기록을 물은 질문은 자기 이야기라 잇지 않는다)."""
    mine = {own, state.get('admission_year')}
    topic = (state.get('topic') or {}).get('admission_year')
    if sel.get('질문 대상') != '규정' or topic in mine or topic is None:
        return mine
    # '제 선배 2019학번인데 …'의 학번이라도, 고르기가 그 기록은 이번 질문의 조건이 아니고 본인 기록이 맞다고 적었으면 잇지 않는다
    records = sel.get('student_condition_records') or []
    theirs = [r for r in records if _record_year(r) == topic]
    about_me = any(r.get('대상') == '본인' and _is_current(r) and _record_year(r) not in (None, topic) for r in records)
    if theirs and not any(map(_is_current, theirs)) and about_me:
        return mine
    return mine | {topic}


def _record_year(record):
    tokens = re.findall(r'(?<![0-9])([0-9]{4}|[0-9]{2})(?![0-9])', str(record.get('입학연도 원문') or ''))
    return _year(tokens[0]) if tokens else None


def _is_asked_year(sel, records, year, quotes):
    """이번 질문에 적힌 학번이 이 질문의 조건인가. '내 친구는 2025학번인데 나는 교양 몇 학점 들어야 돼?'의 2025는 아니고,
    규정을 묻고 질문 풀이도 그 학번이면('21학번 선배는 넘으면 잔여로 쳐준다던데 진짜?') 묻는 학번이다."""
    about = [r for r in records if any(q in _squeeze(r.get('입학연도 원문')) for q in quotes)]
    if not about or any(map(_is_current, about)):
        return True
    return sel.get('질문 대상') == '규정' and bool(_year_words(sel, year))


def _year_words(sel, year):
    """질문 풀이에서 그 학번을 말한 구절들('2025학번')."""
    text = student_conditions.flat(sel.get('question_resolved'))
    return [
        words
        for words, tokens in student_conditions.mentions(text, 'admission_year')
        if student_conditions.json_key(tokens) == (year,)
    ]


def _drop_year(sel, records, year, quotes):
    """본인 칸·질문 풀이·조건 기록에서 그 학번을 뺀다."""
    slots, slot_quotes = sel.get('slots') or {}, sel.get('slot_quotes') or {}
    sel.setdefault('year_not_own', {})['admission_year'] = {'값': year, '옮긴 말': quotes}
    slots.pop('admission_year')
    slot_quotes.pop('admission_year', None)
    words = _year_words(sel, year)
    if words:
        resolved = student_conditions.flat(sel.get('question_resolved'))
        sel['question_resolved'] = student_conditions.strip_conditions(resolved, words)
    for r in records:
        if _is_current(r) and _says(r, quotes):
            r['이번 질문 대상과 조건이 일치'] = False
    active = sel.get('active_student_condition')
    if active and _says(active, quotes):
        sel.pop('active_student_condition')
        slots.pop('student_type', None)


# ---------------- 기억한 조건 채우기 ----------------
def apply(kg, sel, state, cohort):
    """이번 질문이 본인 이야기면 새로 말하지 않은 칸(입학연도·학생 유형)을 기억한 조건으로 채우고 sel['dialog_state']에 적는다."""
    if not state or not (state.get('admission_year') or state.get('student_type')) or sel.get('route') in NOT_ACADEMIC:
        return
    if (state.get('topic') or {}).get('새 학번 학생'):
        sel['앞 질문이 다룬 새 학번'] = state['topic']['admission_year']
    from_transcript = state.get('quote_turn') == 0  # 0번째 말 = 이수 내역의 학번(question_focus.seed)
    if _other_or_hypothesis(sel, table=from_transcript):
        sel['dialog_state'] = {'적용': '안 함 — 이번 질문은 다른 사람·가정 조건', '상태': dict(state)}
        return
    used = _fill_slots(kg, sel, state, cohort)
    _fill_active(kg, sel, state, used, from_transcript)
    sel['dialog_state'] = {'적용': '·'.join(used) if used else '이번 질문에서 말한 값을 씀', '상태': dict(state)}


def _fill_slots(kg, sel, state, cohort):
    """빈 칸을 채우고 채운 칸의 이름을 돌려준다."""
    slots, used = sel.setdefault('slots', {}), []
    if slots.get('admission_year') is None and state.get('admission_year'):
        slots['admission_year'] = state['admission_year']
        sel.setdefault('slot_quotes', {})['admission_year'] = [
            {'name': 'admission_year', 'value': state['admission_year'], 'quote': state['quote'], '출처': '대화 상태'}
        ]
        used.append('입학연도')
    if slots.get('student_type') is None:
        student_type = state.get('student_type')
        if not student_type and type(slots.get('admission_year')) is int:
            student_type = cohort(kg, slots['admission_year'])
        if student_type:
            slots['student_type'] = student_type
            used.append('학생 유형')
    return used


def _fill_active(kg, sel, state, used, from_transcript):
    """작성 입력에 줄 본인 조건. 이수 내역의 학번은, 이번 질문이 다른 학번을 물으면 그 학번의 근거로 적지 않는다."""
    slots, active = sel['slots'], sel.get('active_student_condition') or {}
    is_mine = slots.get('admission_year') == state.get('admission_year')
    if (
        from_transcript
        and is_mine
        and active.get('대상') == '본인'
        and active.get('조건 성격') == '진술'
        and active.get('입학연도') is None
    ):  # 학생 유형(복학생 등)만 말한 기록
        active['입학연도'] = state['admission_year']
    if used and not active and slots.get('student_type') and (is_mine or not from_transcript):
        sel['active_student_condition'] = {
            '대상': '본인',
            '조건 성격': '진술',
            '학생 유형': kg.name(slots['student_type']),
            '입학연도': slots.get('admission_year') if type(slots.get('admission_year')) is int else None,
            '사용자 원문': state['quote'],
            '사용자 턴': [state['quote_turn']],
        }


# ---------------- 고쳐 말한 학번 ----------------
_YR = r'(?<![0-9])([0-9]{4}|[0-9]{2})(?![0-9])'
_UNIT = r'(?:학번|년도|년)?'


def _year(token):
    """'19' → 2019, '99' → 1999. 1990~2100년이 아니면 None."""
    value = int(token)
    if len(token) != 4:
        value += 2000 if value < 50 else 1900
    return value if 1990 <= value <= 2100 else None


def correct(kg, sel, state, utterance, cohort):
    """학생이 고쳐 말한 입학연도로 칸을 바꾼다: ① 이번 글에서 고쳤을 때 ② 앞에서 물린 연도를 고르기가 앞 원문으로 다시 적었을 때(이번 글에는 없는 연도).
    고친 것이 없고 '(나 19학번이야) 22학번은 교양 몇 학점이야?'처럼 다른 학번을 물었으면 이 질문만 그 학번으로 답하게 한다."""
    if sel.get('route') in NOT_ACADEMIC:
        return
    state = state or {}
    sel.setdefault('slots', {})
    text = _squeeze(utterance)
    fixed = {int(old): new for old, new in (state.get('corrected_to') or {}).items()}
    sel['year_corrections'] = dict(fixed)  # 확정 단계(confirmation)가 다른 사람 기록의 연도에도 같은 정정을 쓴다
    fix = _corrected_now(sel, state, text)
    if fix:
        sel['year_corrections'][fix['이전']] = fix['정정']
    else:
        fix = _retracted_again(sel, state, text, fixed)
    if fix:
        _replace_year(kg, sel, fix, cohort)
    else:
        _answer_asked_year(kg, sel, text, cohort)


def _corrected_now(sel, state, text):
    """이번 글에서 고친 것. 바로 앞 질문이 다룬 다른 학번도 고칠 수 있다('친구는 20이 아니라 21학번')."""
    in_slot, own = sel['slots'].get('admission_year'), state.get('admission_year')
    topic = (state.get('topic') or {}).get('admission_year')
    found = None
    for old in dict.fromkeys(y for y in (in_slot, own, topic) if type(y) is int):  # 학번 범위(목록)는 정정 대상이 아님
        found = _denied(text, old)
        if found:
            break
    found = found or _restated(sel, state, text)
    if not found:
        return None
    old, new, quote = found
    about_other = old == topic and old != own and old != in_slot
    return {
        '이전': old,
        '정정': new,
        '방식': '이번 글의 정정',
        '사용자 원문': quote,
        '대상': '다른 사람' if about_other else '본인',
    }


def _retracted_again(sel, state, text, fixed):
    """앞에서 물린 연도가 이번 글에 없는데 칸에 다시 적힌 것."""
    year = sel['slots'].get('admission_year')
    if type(year) is not int or re.search(r'(?<![0-9])(?:%d|%02d)(?![0-9])' % (year, year % 100), text):
        return None
    if year in fixed and fixed[year] != year:
        new, how, who = fixed[year], '앞에서 고친 연도를 고르기가 다시 적음 — 고친 연도로', '앞 정정'
    elif year in (state.get('retracted') or []) and state.get('admission_year') not in (None, year):
        new = state['admission_year']
        how, who = '앞에서 물린 연도를 고르기가 다시 적음 — 대화 상태의 고친 연도로', '본인'
    else:
        return None
    quote = _slot_quote(sel).get('quote') or ''
    return {'이전': year, '정정': new, '방식': how, '사용자 원문': quote, '대상': who}


def _replace_year(kg, sel, fix, cohort):
    """입학연도 칸과 거기서 나온 값(적용연도·학번 유형·본인 조건)을 고친 연도로 바꾼다."""
    slots, old, new, quote = sel['slots'], fix['이전'], fix['정정'], fix['사용자 원문']
    slots['admission_year'] = new
    sel.setdefault('slot_quotes', {})['admission_year'] = [
        {'name': 'admission_year', 'value': new, 'quote': quote, '출처': '사용자 정정'}
    ]
    if slots.get('curriculum_year') == old:
        slots.pop('curriculum_year')
    if slots.get('student_type') in (cohort(kg, old), None) and cohort(kg, new):
        slots['student_type'] = cohort(kg, new)
    active = sel.get('active_student_condition') or {}
    if active.get('대상') == '본인' and active.get('입학연도') == old:
        active['입학연도'] = new
        active['사용자 원문'] = quote
    sel['admission_corrected'] = fix


def _denied(text, old):
    """입학연도 old를 물리고 새 연도를 말한 글('09가 아니라 19', '19였어 09 아니고', '2009학번 말고 2019학번') → (old, 새 연도, 그 말) 또는 None."""
    old_year = '(?:%d|%02d)' % (old, old % 100)
    patterns = [
        r'(?<![0-9])' + old_year + _UNIT + r'(?:이|가|는|은)?(?:아니|아님|말고)[가-힣]{0,4}?[,.]?' + _YR,
        _YR
        + _UNIT
        + r'(?:이었|였|이야|야|임|이에요|예요|입니다|이고|고|이라|라)?[가-힣]{0,3}?[,.]?(?<![0-9])'
        + old_year
        + _UNIT
        + r'(?:이|가|는|은)?(?:아니|아님)',
    ]
    for pattern in patterns:
        found = re.search(pattern, text)
        new = _year(found.group(1)) if found else None
        if new is not None and new != old:
            return old, new, found.group(0)
    return None


def _only_other_year(sel, pattern):
    """입학연도 칸은 앞 대화에서 이어 온 해인데 질문 풀이가 적은 학번은 다른 해 하나뿐이면 (이어 온 해, 다른 해)."""
    year = (sel.get('slots') or {}).get('admission_year')
    if type(year) is not int or _slot_quote(sel).get('출처') != '대화 상태':
        return None
    read = {_year(t) for t in re.findall(pattern, str(sel.get('question_resolved') or ''))} - {None}
    if len(read) != 1 or year in read:
        return None
    return year, read.pop()


def _restated(sel, state, text):
    """'아, 학번 잘못 썼어. 2013이야' — 물린 연도를 되짚지 않은 정정. 질문 풀이가 적은 학번이 이번 글에 있고 그 글이 자기 학번을 말한 꼴일 때만.
    이수 내역의 학번(0번째 말)은 바꾸지 않는다."""
    years = _only_other_year(sel, r'(?<![0-9])([0-9]{4}|[0-9]{2})\s*학번')
    if not years or state.get('quote_turn') == 0:
        return None
    old, new = years
    found = re.search(
        r'(?<![0-9])(?:%d|%02d)(?![0-9])(?!(?:년도?|학년도)?(?:교육과정|교과과정|커리큘럼))' % (new, new % 100), text
    )
    if not found:
        return None
    rest = text[found.end() :]
    if _says_i_am(text, rest) or _states_own_year(text, rest):
        return old, new, found.group(0)
    return None


def _says_i_am(text, rest):
    """'학번 잘못 썼어요. 2013학번 학생이에요' — 자기를 말했거나 고쳐 말한 글('제가 만약 26학번 학생이라면'은 아님)."""
    return (
        re.match(
            r'(?:학번|년도?에?(?:입학|들어)[가-힣]{0,2}(?:한|온|간))?(?:컴공)?학생(?:이에요|예요|입니다|이야|이라|인데|이거든|이고)',
            rest,
        )
        and (
            re.match(r'(?:아|아니|근데|사실|참)*(?:저|나|전|난|제가|내가)(?:는|은)?', text)
            or re.search(r'잘못|실수|오타|정정|틀렸|아니라|아니고', text)
        )
        and not re.search(r'친구|후배|선배|동생|동기|지인|만약|만일|라면|다면|가정|아는|애가|애는|걔|얘|쟤', text)
    )


def _states_own_year(text, rest):
    """연도 뒤의 말(rest)이 '2013이야'·'2013년에 입학'처럼 자기 학번을 말한 꼴인가. '2026년에 입학한 후배는 …', '26학번은 교양 34 아니야?'는 아님."""
    states = re.match(
        r'(?:학번|년도|년)?(?:이야|야(?![가-힣])|이에요|예요|에요|입니다|임(?![가-힣])|이고|인데|이라|라서|이었|였|이거든|이요|요(?![가-힣])|$|[.,!?~])',
        rest,
    ) or re.match(r'(?:년도?|학번)(?:에|으로)[가-힣]{0,14}(?:입학|들어)', rest)
    if re.match(
        r'(?:학번|년도|년)?(?:에|으로)?[가-힣]{0,8}?(?:입학|들어|편입)[가-힣]{0,2}(?:한|온|간|했던|왔던)(?:컴공|우리과)?(?:후배|친구|동생|선배|동기|학생|사람|애|지인|신입생|새내기)',
        rest,
    ):
        return False
    if states:
        return True
    about_that_year = re.match(
        r'(?:학번|년도?|학년도)?(?:신입생|새내기|학생|입학생)?(?:은|는|의|기준|이면|들|부터|까지|학생|입학생)', rest
    )
    return (
        not about_that_year
        and re.search(r'잘못|실수|오타|정정|틀렸|아니라|아니고|아니야|헷갈', text)
        and not re.match(r'(?:학년도|년도?)?기준|신입생|새내기', rest)
    )


def _answer_asked_year(kg, sel, text, cohort):
    """'(나 19학번이야) 22학번은 교양 몇 학점이야?' — 고르기가 학번 칸을 비워 내 학번으로 채워졌으면, 이 질문만 물은 학번으로 바꾼다. 기억한 내 학번은 그대로다."""
    asked = _asked_year(sel, text)
    if not asked:
        return
    slots = sel['slots']
    old, new, quote = asked
    slots['admission_year'] = new
    slots['student_type'] = cohort(kg, new)
    sel['slot_quotes']['admission_year'] = [
        {'name': 'admission_year', 'value': new, 'quote': quote, '출처': '이번 질문'}
    ]
    if slots['student_type'] is None:
        slots.pop('student_type')
    if slots.get('curriculum_year') == old:
        slots.pop('curriculum_year')
    active = sel.get('active_student_condition') or {}
    if active.get('대상') == '본인' and active.get('입학연도') == old:
        sel.pop('active_student_condition')
    sel['dialog_state'] = {
        **(sel.get('dialog_state') or {}),
        '적용': '이번 질문이 물은 다른 학번(%d) — 고르기가 비운 칸을 채움' % new,
    }


def _asked_year(sel, text):
    """이번 글이 물은 다른 학번 → (이어 온 해, 물은 해, 그 말) 또는 None. '저는 2026학번 맞죠?', '26학번부터 바뀐 교육과정 저도 적용받아요?'는 내 학번으로 물은 말."""
    if re.match(r'(?:근데|그럼|그러면|아니|아)?(?:나|난|내|저|전|제)(?:는|가|도|의)?(?=[0-9]|학번|만약|혹시)', text):
        return None
    years = _only_other_year(sel, r'(?<![0-9])([0-9]{4}|[0-9]{2})\s*(?:학번|년도?\s*입학)')
    if not years:
        return None
    old, new = years
    found = re.search(r'(?<![0-9])(?:%d|%02d)(?:학번|년도?에?입학|년도?신입생)' % (new, new % 100), text)
    if not found:
        return None
    rest = text[found.end() :]
    if re.match(r'(?:이전|미만|전)(?!체)', rest) or re.search(
        r'(?:나|저)도|(?:나|저)는|(?:내가|제가)[가-힣0-9]{0,12}?(?:들어야|이수해야|채워야|적용|해당|들을)', rest
    ):
        return None
    return old, new, found.group(0)


# ---------------- 다음 질문을 위해 기억하기 ----------------
def update(kg, sel, state, turn, own=None):
    """이번 질문(turn번째) 뒤에 기억할 조건. 본인 이야기에서 입학연도·학생 유형을 새로 말했거나 고쳤으면 바꾸고, 아니면 그대로 둔다. 기억할 것이 없으면 None.
    own은 이수 내역의 입학연도."""
    new = dict(state or {})
    fix = sel.get('admission_corrected')
    if fix and fix['방식'] == '이번 글의 정정':  # 고친 연도 짝(본인·다른 사람 모두)
        new['corrected_to'] = dict(new.get('corrected_to') or {}, **{str(fix['이전']): fix['정정']})
    is_academic = sel.get('route') not in NOT_ACADEMIC
    if is_academic and not _other_or_hypothesis(sel):
        _remember_year(sel, new, turn, own)
        _remember_type(kg, sel, new, turn)
    new.pop('topic', None)
    if is_academic:
        _remember_topic(sel, new, turn)
    new['turn'] = turn
    if new.get('admission_year') or new.get('student_type') or (own is not None and new.get('topic')):
        return new
    return None


def _remember_year(sel, new, turn, own):
    """새로 말한 본인 입학연도. 이미 기억한 학번이 있으면 본인 이야기로 다시 말했거나 고쳤을 때만 바꾼다(학번만 나온 질문은 그 학번에 대한 일반 질문)."""
    year = (sel.get('slots') or {}).get('admission_year')
    quote = _slot_quote(sel)
    fix = sel.get('admission_corrected')
    corrected = bool(fix) and fix.get('대상') != '다른 사람' and fix['방식'] == '이번 글의 정정'
    if corrected:
        new['retracted'] = sorted(set(new.get('retracted') or []) | {fix['이전']} - {fix['정정']})
    if type(year) is not int or not quote or quote.get('출처') == '대화 상태':
        return
    if own is not None and sel.get('질문 대상') == '다른 사람':
        return
    said_as_mine = any(
        r.get('대상') == '본인'
        and r.get('조건 성격') == '진술'
        and _is_current(r)
        and r.get('입학연도 원문')
        and turn in (r.get('사용자_턴') or [])
        for r in sel.get('student_condition_records') or []
    )
    known = new.get('admission_year')
    if known:
        changes = (said_as_mine or corrected) and year != known
    else:
        changes = own is None or said_as_mine or corrected
    if changes:
        new.update(admission_year=year, quote=quote.get('quote') or '', quote_turn=turn)
        new.pop('student_type', None)
        new.pop('student_type_name', None)


def _remember_type(kg, sel, new, turn):
    """이번 질문에서 본인이라고 말한 학생 유형."""
    active, student_type = sel.get('active_student_condition') or {}, (sel.get('slots') or {}).get('student_type')
    if (
        student_type
        and active.get('대상') == '본인'
        and active.get('조건 성격') == '진술'
        and turn in (active.get('사용자 턴') or [])
    ):
        new.update(student_type=student_type, student_type_name=kg.name(student_type))
        new.setdefault('quote', active.get('사용자 원문') or '')
        new.setdefault('quote_turn', turn)


def _remember_topic(sel, new, turn):
    """이번 질문이 다룬 본인 아닌 학번. 다음의 짧은 질문('심층상담은?')이 그 학번을 잇는지 본인으로 돌아가는지는 고르기가 정한다."""
    year, quote = (sel.get('slots') or {}).get('admission_year'), _slot_quote(sel)
    if type(year) is int and year != new.get('admission_year') and quote.get('출처') != '대화 상태':
        new['topic'] = {'admission_year': year, 'quote': quote.get('quote') or '', 'quote_turn': turn}
    skipped = (
        sel.get('confirm_skipped') or {}
    )  # '신입생의 권장 교양은 …'처럼 새 학번 학생을 물은 질문(confirmation.resolve)
    if skipped.get('대상 연도') and skipped.get('사용자 원문'):
        new['topic'] = {
            'admission_year': skipped['대상 연도'],
            'quote': skipped['사용자 원문'],
            'quote_turn': turn,
            '새 학번 학생': True,
        }
