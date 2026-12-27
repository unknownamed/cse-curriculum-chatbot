"""[cons_20261125e, 2026-11-25 — 사용자 "진행하자 이러면 이전값도 쓸수있게되는거고 출력도 따로 다시 안해도되는거아니야?"] 대화 상태(P100).

학생이 한 번 말한 본인 조건(입학연도·학생 유형)은 학생이 바꿔 말하지 않으면 대화 끝까지 그대로다(사용자 "말안하면 그대로인거아니야?").
지금까지는 서비스가 턴 사이 상태를 기억하지 않아 고르기가 매 턴 앞 턴 원문을 다시 적었고(m9 개발: 앞 대화 있는 227턴 중 45턴, 그 턴 출력의 약 21%),
한 번 빠뜨리면 조건이 사라졌다. 이제 프로그램이 대화마다 본인 상태를 기억하고, 고르기는 이번 질문에서 새로 말하거나 바꾼 조건·다른 사람·가정만 적는다.
- 이번 턴이 다른 사람·가정 이야기면(이번 질문 대상과 일치하는 기록이 타인·일반 사례이거나 가정) 이 턴에는 본인 상태를 쓰지 않고, 상태는 다음 턴을 위해 남긴다.
- 이번 질문에서 새 학번·학생 유형을 말했으면(정정 포함) 그 값을 쓰고 상태를 바꾼다.
- 학생이 말한 학점 숫자는 상태로 자동 적용하지 않는다(상관없는 질문에 학점 비교가 붙지 않게 — 숫자는 고르기가 필요할 때 인용).
상태는 대화 번호와 앞 턴 수가 맞을 때만 이어 쓴다(같은 대화의 바로 다음 턴). 모델을 부르지 않는다."""


def lines(state):
    """고르기 입력에 붙일 상태 한 줄(없으면 None)."""
    if not state: return None
    parts = []
    if state.get('admission_year'): parts.append('입학연도 %d' % state['admission_year'])
    if state.get('student_type_name'): parts.append('학생 유형 %s' % state['student_type_name'])
    if not parts: return None
    line = ('[대화 상태 — 학생 본인이 앞에서 말한 조건(프로그램 기록, 다시 적지 않는다): %s (사용자 원문 "%s", %d번째 질문)'
            % (', '.join(parts), state['quote'], state['quote_turn']))
    t = state.get('topic')
    if t:   # [cons_20261125f] 바로 앞 질문이 본인이 아닌 다른 학번을 다룸(e2 파수꾼 existing396_8063 '2019학번은 …' 뒤 '심층상담은?')
        line += ' / 바로 앞 질문에서 다룬 다른 학번: %d (사용자 원문 "%s", %d번째 질문)' % (t['admission_year'], t['quote'], t['quote_turn'])
    return line + ']'


def _other_or_hypothesis(sel, table=False):
    """table: 학번이 화면에 넣은 이수 내역에서 온 것이면(seed) — 학생이 실제로 한 말이고, 다른 사람이거나 학번을 가정한 것일 때만 쓰지 않는다.
    [12-24 일반질문-4] '교양 26학점이면 채운 건가요'의 학점 가정이나 모델이 지어낸 가정 기록 때문에 성적표 학번까지 꺼져 2026 기준으로 답하던 것(8턴)."""
    rows = [r for r in sel.get('student_condition_records') or [] if r.get('이번 질문 대상과 조건이 일치')]
    if table: return any(r.get('사용자_턴') and (r.get('대상') != '본인' or (r.get('조건 성격') == '가정' and r.get('입학연도 원문'))) for r in rows)
    return any(r.get('대상') != '본인' or r.get('조건 성격') == '가정' for r in rows)


def drop_unmatched(sel):
    """[12-24 이해단계-4] parse 뒤, apply 전에(이수 내역이 있는 대화만): 학번·적용연도 칸에 옮긴 말이 조건 기록에서 모두 '이번 질문 대상과 일치하지 않음'이면 그 칸을 비운다.
    '친구는 2025학번이에요' 뒤에 본인 교양을 물었는데 2025가 본인 학번 칸에 남아 본인 판정이 막혔다(F6_G23). 비운 칸은 apply가 본인 상태로 채운다. 기록 sel['year_unmatched']."""
    flat = lambda t: ''.join(str(t or '').split())
    records, slots = sel.get('student_condition_records') or [], sel.get('slots') or {}
    for key in ('admission_year', 'curriculum_year'):
        quotes = [flat(q.get('quote')) for q in (sel.get('slot_quotes') or {}).get(key) or [] if isinstance(q, dict) and flat(q.get('quote'))]
        rows = [r for r in records if any(q in flat(r.get('입학연도 원문')) or q in flat(r.get('사용자 원문')) for q in quotes)]
        if slots.get(key) is None or not rows or any(r.get('이번 질문 대상과 조건이 일치') for r in rows): continue
        sel.setdefault('year_unmatched', {})[key] = {'값': slots[key], '옮긴 말': quotes}
        slots.pop(key); sel['slot_quotes'].pop(key, None)


def keep_own(sel, state, own, utterance):
    """[고침안 F3] parse 뒤, apply 전에, 이수 내역의 입학연도(own)를 아는 대화만: 고르기가 앞 질문에서 옮겨 온 남의 학번을 본인 칸에서 뺀다('걔는 2025학번이에요' 두 질문 뒤 본인 교양 질문에 2025가 다시 적힘, F6_G23).
    남김: 이번 질문에 적힌 말 · 다른 사람을 묻는 질문 · 바로 앞 질문이 다룬 학번(규정 질문만) · 이어지는 가정 · 학생이 스스로 밝힌 학번 · 이수 내역의 학번. 기록 sel['year_not_own']."""
    if own is None: return drop_unmatched(sel)   # 이수 내역에 학번이 없으면 앞 규칙 그대로
    if sel.get('질문 대상') == '다른 사람': return
    flat = lambda t: ''.join(str(t or '').split()); now = flat(utterance); slots, quotes = sel.get('slots') or {}, sel.get('slot_quotes') or {}
    keep = {own, (state or {}).get('admission_year')} | ({((state or {}).get('topic') or {}).get('admission_year')} if sel.get('질문 대상') == '규정' else set())   # 바로 앞 질문의 학번을 잇는 것은 규정 질문뿐 — 본인 기록·둘 다는 자기 이야기
    # [12-25 F320] 바로 앞 질문이 다룬 남의 학번('제 선배 2019학번인데 …')이라도 고르기가 그 기록을 '이번 질문의 조건이 아님'으로, 본인 기록을 '맞음'으로 적었으면 잇지 않는다
    year_of = lambda r: next((_year(t) for t in _re.findall(r'(?<![0-9])([0-9]{4}|[0-9]{2})(?![0-9])', str(r.get('입학연도 원문') or ''))), None); records = sel.get('student_condition_records') or []
    for y in [y for y in keep if y not in (None, own, (state or {}).get('admission_year'))]:
        theirs = [r for r in records if year_of(r) == y]
        if theirs and not any(r.get('이번 질문 대상과 조건이 일치') for r in theirs) and any(r.get('대상') == '본인' and r.get('이번 질문 대상과 조건이 일치') and year_of(r) not in (None, y) for r in records): keep.discard(y)
    for key in ('admission_year',):   # 적용 교육과정 칸은 학생의 학번이 아니라 규정의 연도일 수 있어 건드리지 않음
        v, qs = slots.get(key), [flat(q.get('quote')) for q in quotes.get(key) or [] if isinstance(q, dict) and flat(q.get('quote'))]
        if type(v) is not int or v in keep or not qs: continue
        if any(q in now for q in qs):   # 이번 질문에 적힌 학번: 그 말의 기록이 모두 '이번 질문의 조건이 아님'일 때만 뺌('내 친구는 2025학번인데 나는 교양 몇 학점 들어야 돼?')
            about = [r for r in sel.get('student_condition_records') or [] if any(q in flat(r.get('입학연도 원문')) for q in qs)]
            if not about or any(r.get('이번 질문 대상과 조건이 일치') for r in about): continue
            from . import student_conditions as SC   # [12-25 F293] '21학번 선배는 넘으면 잔여로 쳐준다던데 진짜?' — 규정을 묻고 질문 풀이도 그 학번이면 이 질문이 묻는 학번이다
            if sel.get('질문 대상') == '규정' and any(SC.json_key(toks) == (v,) for _m, toks in SC.mentions(SC.flat(sel.get('question_resolved')), key)): continue
        if any(r.get('대상') == '본인' and r.get('조건 성격') == '가정' and r.get('이번 질문 대상과 조건이 일치') and any(q in flat(r.get('입학연도 원문')) for q in qs) for r in sel.get('student_condition_records') or []): continue   # '만약 2025학번이면'을 잇는 질문
        sel.setdefault('year_not_own', {})[key] = {'값': v, '옮긴 말': qs}; slots.pop(key); quotes.pop(key, None)
        from . import student_conditions as SC   # 질문 풀이에 남은 그 학번도('2025학번 학생이 교양을 …') — parse가 '사용자 글에 없는 조건'을 지우는 방법 그대로
        text = SC.flat(sel.get('question_resolved')); words = [m for m, toks in SC.mentions(text, key) if SC.json_key(toks) == (v,)]
        if words: sel['question_resolved'] = SC.strip_conditions(text, words)
        said = lambda r: any(q in flat(r.get('입학연도 원문')) or q in flat(r.get('사용자 원문')) for q in qs)
        for r in sel.get('student_condition_records') or []:
            if r.get('이번 질문 대상과 조건이 일치') and said(r): r['이번 질문 대상과 조건이 일치'] = False
        act = sel.get('active_student_condition')
        if act and said(act): sel.pop('active_student_condition'); slots.pop('student_type', None)


def apply(kg, sel, state, cohort):
    """parse 뒤, 확정 전에: 이번 턴이 본인 이야기이고 이번 질문에서 새로 말하지 않은 칸만 상태로 채운다. 기록 sel['dialog_state']."""
    if not state or not (state.get('admission_year') or state.get('student_type')) or sel.get('route') in ('SERVICE', 'GUARD'): return   # [F3] 앞 질문이 다룬 학번(topic)만 남은 상태는 채우지 않음
    if (state.get('topic') or {}).get('새 학번 학생'): sel['앞 질문이 다룬 새 학번'] = state['topic']['admission_year']   # [12-25 F323]
    if _other_or_hypothesis(sel, table=state.get('quote_turn') == 0):   # 0번째 말 = 이수 내역의 학번(grad_focus.seed)
        sel['dialog_state'] = {'적용': '안 함 — 이번 질문은 다른 사람·가정 조건', '상태': dict(state)}; return
    slots = sel.setdefault('slots', {}); used = []
    if slots.get('admission_year') is None and state.get('admission_year'):
        slots['admission_year'] = state['admission_year']
        sel.setdefault('slot_quotes', {})['admission_year'] = [{'name': 'admission_year', 'value': state['admission_year'], 'quote': state['quote'], '출처': '대화 상태'}]
        used.append('입학연도')
    if slots.get('student_type') is None:
        st = state.get('student_type') or (cohort(kg, slots['admission_year']) if type(slots.get('admission_year')) is int else None)
        if st: slots['student_type'] = st; used.append('학생 유형')
    # [확인 고침안 Y] 이수 내역의 학번(0번째 말): 이번 질문이 다른 학번을 물으면 그 학번을 '이수 내역의 학번'이라고 적지 않고, 학생 유형(복학생 등)만 적힌 본인 조건에는 이수 내역의 입학연도를 채운다
    table, act = state.get('quote_turn') == 0, sel.get('active_student_condition') or {}; mine = slots.get('admission_year') == state.get('admission_year')
    if table and mine and act.get('대상') == '본인' and act.get('조건 성격') == '진술' and act.get('입학연도') is None: act['입학연도'] = state['admission_year']
    if used and not act and slots.get('student_type') and (mine or not table):
        sel['active_student_condition'] = {'대상': '본인', '조건 성격': '진술', '학생 유형': kg.name(slots['student_type']),
                                           '입학연도': slots.get('admission_year') if type(slots.get('admission_year')) is int else None,
                                           '사용자 원문': state['quote'], '사용자 턴': [state['quote_turn']]}
    sel['dialog_state'] = {'적용': '·'.join(used) if used else '이번 질문에서 말한 값을 씀', '상태': dict(state)}


import re as _re

_YR = r'(?<![0-9])([0-9]{4}|[0-9]{2})(?![0-9])'
_UNIT = r'(?:학번|년도|년)?'


def _year(tok):
    v = int(tok) if len(tok) == 4 else (2000 + int(tok) if int(tok) < 50 else 1900 + int(tok))
    return v if 1990 <= v <= 2100 else None


def _corrected(text, old):
    """[cons_20261203h5 P196] 공백 뗀 글에서 입학연도 old를 고친 새 연도('09가 아니라 19', '19였어 09 아니고', '2009학번 말고 2019학번'). 없으면 None."""
    o = '(?:%d|%02d)' % (old, old % 100)
    pats = [r'(?<![0-9])' + o + _UNIT + r'(?:이|가|는|은)?(?:아니|아님|말고)[가-힣]{0,4}?[,.]?' + _YR,
            _YR + _UNIT + r'(?:이었|였|이야|야|임|이에요|예요|입니다|이고|고|이라|라)?[가-힣]{0,3}?[,.]?(?<![0-9])' + o + _UNIT + r'(?:이|가|는|은)?(?:아니|아님)']
    for p in pats:
        m = _re.search(p, text)
        if m:
            y = _year(m.group(1))
            if y is not None and y != old: return y, m.group(0)
    return None


def _restated(sel, state, text):
    """[12-25 F318] '아, 학번 잘못 썼어. 2013이야' — 물린 연도를 되짚지 않은 정정. 칸은 앞 대화에서 이어 온 해인데 질문 풀이가 적은 학번은 이번 글에 있는 다른 해 하나뿐이면 그 해로 본다.
    고르기가 앞 글에 고친 연도를 섞어 옮겨('2013년에 컴공에 신입학했어') 인용이 버려지고 옛 학번으로 답하던 것. 이수 내역의 학번(0번째 말)은 바꾸지 않는다."""
    cur, q = (sel.get('slots') or {}).get('admission_year'), ((sel.get('slot_quotes') or {}).get('admission_year') or [{}])[0]
    if type(cur) is not int or q.get('출처') != '대화 상태' or (state or {}).get('quote_turn') == 0: return None
    years = {_year(t) for t in _re.findall(r'(?<![0-9])([0-9]{4}|[0-9]{2})\s*학번', str(sel.get('question_resolved') or ''))} - {None}
    if len(years) != 1 or cur in years: return None
    new = years.pop(); m = _re.search(r'(?<![0-9])(?:%d|%02d)(?![0-9])(?!(?:년도?|학년도)?(?:교육과정|교과과정|커리큘럼))' % (new, new % 100), text)
    if not m: return None
    rest = text[m.end():]; mine = _re.match(r'(?:학번|년도?에?(?:입학|들어)[가-힣]{0,2}(?:한|온|간))?(?:컴공)?학생(?:이에요|예요|입니다|이야|이라|인데|이거든|이고)', rest) and (_re.match(r'(?:아|아니|근데|사실|참)*(?:저|나|전|난|제가|내가)(?:는|은)?', text) or _re.search(r'잘못|실수|오타|정정|틀렸|아니라|아니고', text)) and not _re.search(r'친구|후배|선배|동생|동기|지인|만약|만일|라면|다면|가정|아는|애가|애는|걔|얘|쟤', text)   # [12-25 F352] '학번 잘못 썼어요. 2013학번 학생이에요' [12-26 F358] '제가 만약 26학번 학생이라면'은 빼고
    if mine: return (cur, new, m.group(0))
    states = _re.match(r'(?:학번|년도|년)?(?:이야|야(?![가-힣])|이에요|예요|에요|입니다|임(?![가-힣])|이고|인데|이라|라서|이었|였|이거든|이요|요(?![가-힣])|$|[.,!?~])', rest) or _re.match(r'(?:년도?|학번)(?:에|으로)[가-힣]{0,14}(?:입학|들어)', rest)   # [12-25 F338] '2026년 기준으로 교양 몇 학점이야?'·'26 신입생은 …'에 내 학번이 2019에서 2026으로 바뀌어 그 대화 끝까지 남던 것
    if _re.match(r'(?:학번|년도|년)?(?:에|으로)?[가-힣]{0,8}?(?:입학|들어|편입)[가-힣]{0,2}(?:한|온|간|했던|왔던)(?:컴공|우리과)?(?:후배|친구|동생|선배|동기|학생|사람|애|지인|신입생|새내기)', rest): return None   # [12-25 F345] '2026년에 입학한 후배는 …'에 내 학번이 2026으로 바뀌어 남던 것
    if _re.match(r'(?:학번|년도?|학년도)?(?:신입생|새내기|학생|입학생)?(?:은|는|의|기준|이면|들|부터|까지|학생|입학생)', rest) and not states: return None   # '26학번은 교양 34 아니야?'
    return (cur, new, m.group(0)) if states or _re.search(r'잘못|실수|오타|정정|틀렸|아니라|아니고|아니야|헷갈', text) and not _re.match(r'(?:학년도|년도?)?기준|신입생|새내기', rest) else None


def _asked_year(sel, state, text):
    """[12-25 F345] '(나 19학번이야) 22학번은 교양 몇 학점이야?' — 고르기가 학번 칸을 비우면 앞에서 말한 내 학번으로 채워 2019 기준으로 답하던 것.
    풀이가 적은 학번이 이번 글에 있는 다른 해 하나뿐이면 이 질문만 그 해로 답한다(내 학번은 그대로 남는다)."""
    cur, q = (sel.get('slots') or {}).get('admission_year'), ((sel.get('slot_quotes') or {}).get('admission_year') or [{}])[0]
    if type(cur) is not int or q.get('출처') != '대화 상태' or _re.match(r'(?:근데|그럼|그러면|아니|아)?(?:나|난|내|저|전|제)(?:는|가|도|의)?(?=[0-9]|학번|만약|혹시)', text): return None   # '저는 2026학번 맞죠?'는 내 학번을 물은 말
    years = {_year(t) for t in _re.findall(r'(?<![0-9])([0-9]{4}|[0-9]{2})\s*(?:학번|년도?\s*입학)', str(sel.get('question_resolved') or ''))} - {None}
    if len(years) != 1 or cur in years: return None
    new = years.pop(); m = _re.search(r'(?<![0-9])(?:%d|%02d)(?:학번|년도?에?입학|년도?신입생)' % (new, new % 100), text)
    if m and (_re.match(r'(?:이전|미만|전)(?!체)', text[m.end():]) or _re.search(r'(?:나|저)도|(?:나|저)는|(?:내가|제가)[가-힣0-9]{0,12}?(?:들어야|이수해야|채워야|적용|해당|들을)', text[m.end():])): return None   # [12-25 F352] '26학번부터 바뀐 교육과정 저도 적용받아요?'는 내 학번으로 물은 말
    return (cur, new, m.group(0)) if m else None


def correct(kg, sel, state, utterance, cohort):
    """[cons_20261203h5 P196] apply 뒤, 확정 전에: 학생이 이번 글에서 입학연도를 고쳤으면('09가 아니라 19였어') 입학연도 칸을 새 연도로 바꾼다.
    이번 글에 고침이 없더라도, 고르기가 학생이 앞에서 물린 연도(대화 상태 '물린 입학연도')를 앞 턴 원문으로 다시 적었고 이번 글에 그 연도가 없으면 상태의 연도로 바꾼다
    (HOLDOUT12:D04:2~4 — 고친 뒤에도 칸이 2009로 남아 2009 기준으로 답함). 기록 sel['admission_corrected']."""
    if sel.get('route') in ('SERVICE', 'GUARD'): return
    slots = sel.setdefault('slots', {}); text = ''.join(str(utterance or '').split())
    # [cons_20261203h10 T5] 바로 앞 질문에서 다룬 다른 학번(topic)도 고칠 수 있는 연도 — '친구는 20이 아니라 21학번'(HOLDOUT14:D03:3)이 정정으로 안 잡혀
    # 다음 턴에 고르기가 앞 원문 '2020년에 컴공 들어간'을 다시 적자 2020으로 답함(D03:4). 고친 연도 짝은 상태 '고친 연도'에 남는다(update).
    own = (state or {}).get('admission_year'); topic = ((state or {}).get('topic') or {}).get('admission_year')
    fixed = {int(k): v for k, v in ((state or {}).get('corrected_to') or {}).items()}
    sel['year_corrections'] = dict(fixed)   # 확정 단계가 다른 사람 기록의 연도에도 같은 정정을 쓴다
    olds = list(dict.fromkeys(y for y in [slots.get('admission_year'), own, topic] if type(y) is int))   # [12-23 P306] 학번 범위(목록)는 정정 대상이 아님 — 목록을 키로 쓰다 오류로 고르기 결과가 버려졌다
    hit = next(((old,) + got for old in olds for got in [_corrected(text, old)] if got), None) or _restated(sel, state, text)
    if hit:
        old, new, quote = hit; how = '이번 글의 정정'
        who = '다른 사람' if (old == topic and old != own and old != slots.get('admission_year')) else '본인'
        sel['year_corrections'][old] = new
    else:
        cur = slots.get('admission_year'); q = ((sel.get('slot_quotes') or {}).get('admission_year') or [{}])[0]
        said_now = type(cur) is int and _re.search(r'(?<![0-9])(?:%d|%02d)(?![0-9])' % (cur, cur % 100), text)
        if type(cur) is int and cur in fixed and fixed[cur] != cur and not said_now:
            old, new, quote, how, who = cur, fixed[cur], q.get('quote') or '', '앞에서 고친 연도를 고르기가 다시 적음 — 고친 연도로', '앞 정정'
        elif (type(cur) is int and state and cur in (state.get('retracted') or []) and state.get('admission_year') not in (None, cur) and not said_now):
            old, new, quote, how, who = cur, state['admission_year'], q.get('quote') or '', '앞에서 물린 연도를 고르기가 다시 적음 — 대화 상태의 고친 연도로', '본인'
        else:
            ask = _asked_year(sel, state, text)
            if ask:
                old, new, quote = ask; slots['admission_year'] = new; slots['student_type'] = cohort(kg, new); sel['slot_quotes']['admission_year'] = [{'name': 'admission_year', 'value': new, 'quote': quote, '출처': '이번 질문'}]
                if slots['student_type'] is None: slots.pop('student_type')
                if slots.get('curriculum_year') == old: slots.pop('curriculum_year')
                act = sel.get('active_student_condition') or {}
                if act.get('대상') == '본인' and act.get('입학연도') == old: sel.pop('active_student_condition')
                sel['dialog_state'] = {**(sel.get('dialog_state') or {}), '적용': '이번 질문이 물은 다른 학번(%d) — 고르기가 비운 칸을 채움' % new}
            return
    slots['admission_year'] = new
    sel.setdefault('slot_quotes', {})['admission_year'] = [{'name': 'admission_year', 'value': new, 'quote': quote, '출처': '사용자 정정'}]
    if slots.get('curriculum_year') == old: slots.pop('curriculum_year')
    if slots.get('student_type') in (cohort(kg, old), None) and cohort(kg, new): slots['student_type'] = cohort(kg, new)
    act = sel.get('active_student_condition') or {}
    if act.get('대상') == '본인' and act.get('입학연도') == old: act['입학연도'] = new; act['사용자 원문'] = quote   # [12-25 F318] 작성 입력의 학생 조건에 물린 학번이 남던 것
    sel['admission_corrected'] = {'이전': old, '정정': new, '방식': how, '사용자 원문': quote, '대상': who}


def update(kg, sel, state, turn, own=None):
    """이번 턴 뒤 상태: 본인 이야기 턴에서 이번 질문에 새로 말한 입학연도·학생 유형(정정 포함)이 있으면 바꾸고, 없으면 그대로 둔다."""
    new = dict(state or {})
    fix = sel.get('admission_corrected')
    if fix and fix['방식'] == '이번 글의 정정':   # [cons_20261203h10 T5] 고친 연도 짝(본인·다른 사람 모두)
        new['corrected_to'] = dict(new.get('corrected_to') or {}, **{str(fix['이전']): fix['정정']})
    if not _other_or_hypothesis(sel) and sel.get('route') not in ('SERVICE', 'GUARD'):
        slots = sel.get('slots') or {}
        q = (sel.get('slot_quotes') or {}).get('admission_year') or []
        # [cons_20261125e2] 이미 상태가 있으면 '본인' 진술 기록이 이번 턴에 있을 때만 학번을 바꾼다 — 학번 인용만 있으면 그 학번에 대한 일반 질문
        # (e 파수꾼 typedev_92044 "26학번은 경과조치 있어?"가 19학번 상태를 2026으로 덮어써 '아까 말한 내 학번'이 2026으로 답해짐). 상태가 없으면 처음 나온 학번으로 만든다.
        self_now = any(r.get('대상') == '본인' and r.get('조건 성격') == '진술' and r.get('이번 질문 대상과 조건이 일치')
                       and r.get('입학연도 원문') and turn in (r.get('사용자_턴') or []) for r in sel.get('student_condition_records') or [])
        fresh = type(slots.get('admission_year')) is int and q and q[0].get('출처') != '대화 상태'
        fix = sel.get('admission_corrected')   # [cons_20261203h5 P196] 학생이 고친 연도는 본인 상태로, 물린 연도는 기록
        if fix and fix.get('대상') == '다른 사람': fix = None   # [h10 T5] 다른 사람 학번 정정은 본인 상태를 바꾸지 않음
        if fix and fix['방식'] == '이번 글의 정정':
            new['retracted'] = sorted(set(new.get('retracted') or []) | {fix['이전']} - {fix['정정']})
        if own is not None and sel.get('질문 대상') == '다른 사람': fresh = False   # [F3] 다른 사람 이야기의 학번은 본인 상태로 삼지 않음
        if fresh and ((not new.get('admission_year') and own is None) or (not new.get('admission_year') and self_now) or ((self_now or (fix and fix['방식'] == '이번 글의 정정')) and slots['admission_year'] != new.get('admission_year'))):
            new.update(admission_year=slots['admission_year'], quote=q[0].get('quote') or '', quote_turn=turn)
            new.pop('student_type', None); new.pop('student_type_name', None)
        act = sel.get('active_student_condition') or {}
        st = slots.get('student_type')
        if st and act.get('대상') == '본인' and act.get('조건 성격') == '진술' and turn in (act.get('사용자 턴') or []):
            new.update(student_type=st, student_type_name=kg.name(st))
            new.setdefault('quote', act.get('사용자 원문') or ''); new.setdefault('quote_turn', turn)
    # [cons_20261125f] 이번 턴이 본인 학번이 아닌 학번을 다뤘으면(다른 학번 일반 질문·다른 사람·가정) 그 학번을 '바로 앞 질문에서 다룬 다른 학번'으로 남긴다.
    # 다음 턴의 짧은 후속 질문('심층상담은?')이 그 학번을 잇는지 본인 학번으로 돌아가는지는 고르기가 정한다(이으면 그 학번 원문을 인용) — 프로그램은
    # 고르기가 인용하지 않으면 본인 상태를 채운다(e2 그대로). 본인 상태는 바꾸지 않는다.
    new.pop('topic', None)
    if sel.get('route') not in ('SERVICE', 'GUARD'):
        y = (sel.get('slots') or {}).get('admission_year')
        q = ((sel.get('slot_quotes') or {}).get('admission_year') or [{}])[0]
        if type(y) is int and y != new.get('admission_year') and q.get('출처') != '대화 상태':
            new['topic'] = {'admission_year': y, 'quote': q.get('quote') or '', 'quote_turn': turn}
        skip = sel.get('confirm_skipped') or {}   # [12-25 F323] '그럼 단전 새내기의 권장 교양은 …' 뒤 '그중 공업수학 권장 시점은?'이 내 옛 학번으로 되돌아가던 것
        if skip.get('대상 연도') and skip.get('사용자 원문'): new['topic'] = {'admission_year': skip['대상 연도'], 'quote': skip['사용자 원문'], 'quote_turn': turn, '새 학번 학생': True}
    new['turn'] = turn
    return new if (new.get('admission_year') or new.get('student_type') or (own is not None and new.get('topic'))) else None
