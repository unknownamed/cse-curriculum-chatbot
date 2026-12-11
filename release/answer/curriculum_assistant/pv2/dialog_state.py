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


def _other_or_hypothesis(sel):
    return any(r.get('이번 질문 대상과 조건이 일치') and (r.get('대상') != '본인' or r.get('조건 성격') == '가정')
               for r in sel.get('student_condition_records') or [])


def apply(kg, sel, state, cohort):
    """parse 뒤, 확정 전에: 이번 턴이 본인 이야기이고 이번 질문에서 새로 말하지 않은 칸만 상태로 채운다. 기록 sel['dialog_state']."""
    if not state or sel.get('route') in ('SERVICE', 'GUARD'): return
    if _other_or_hypothesis(sel):
        sel['dialog_state'] = {'적용': '안 함 — 이번 질문은 다른 사람·가정 조건', '상태': dict(state)}; return
    slots = sel.setdefault('slots', {}); used = []
    if slots.get('admission_year') is None and state.get('admission_year'):
        slots['admission_year'] = state['admission_year']
        sel.setdefault('slot_quotes', {})['admission_year'] = [{'name': 'admission_year', 'value': state['admission_year'], 'quote': state['quote'], '출처': '대화 상태'}]
        used.append('입학연도')
    if slots.get('student_type') is None:
        st = state.get('student_type') or (cohort(kg, slots['admission_year']) if type(slots.get('admission_year')) is int else None)
        if st: slots['student_type'] = st; used.append('학생 유형')
    if used and not sel.get('active_student_condition') and slots.get('student_type'):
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
    olds = [y for y in dict.fromkeys([slots.get('admission_year'), own, topic]) if type(y) is int]
    hit = next(((old,) + got for old in olds for got in [_corrected(text, old)] if got), None)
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
            return
    slots['admission_year'] = new
    sel.setdefault('slot_quotes', {})['admission_year'] = [{'name': 'admission_year', 'value': new, 'quote': quote, '출처': '사용자 정정'}]
    if slots.get('curriculum_year') == old: slots.pop('curriculum_year')
    if slots.get('student_type') in (cohort(kg, old), None) and cohort(kg, new): slots['student_type'] = cohort(kg, new)
    sel['admission_corrected'] = {'이전': old, '정정': new, '방식': how, '사용자 원문': quote, '대상': who}


def update(kg, sel, state, turn):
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
        if fresh and (not new.get('admission_year') or ((self_now or (fix and fix['방식'] == '이번 글의 정정')) and slots['admission_year'] != new.get('admission_year'))):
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
    new['turn'] = turn
    return new if (new.get('admission_year') or new.get('student_type')) else None
