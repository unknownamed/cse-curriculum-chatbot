"""[cons_20261124s1h, 2026-11-24] S1선(s1·s1b·s1c)을 h(그래프 c4) 위로 옮김 — f의 수량 규칙(P57)을 S1 잇기에, 같은 인쇄 학수번호는 그 번호의 과목 모두에(P56).
[cons_20261124s1c, 2026-11-24] s1b에 더해: 언급 잇기 보강 한 요인(아래 S1c 절 — 고칠 것 P53·P54·P55).
[cons_20261124s1, 2026-11-24] d에 더해: 과목 칸이 학수번호에서 원문 그대로의 이름(언급)으로 — 언급 대조·연결(아래 S1 절).
[cons_20261124d, 2026-11-24] c에 더해: 학생이 말한 숫자의 요건 항목을 근거에 더함(맨 아래).
[cons_20261124c, 2026-11-24] b에 더해: 질문에 그대로 나온 원문 이름(과목·표 행) 잇기, 반복 Cypher 합치기(맨 아래).
[cons_20261124b, 2026-11-24] cons_20261124에서 한 요인: 이전 학번으로 확정하면 그 학생 노드에 조건으로 달린 담당자 주장
(2026 교육과정 비적용·소급 불가·이수 학기 편성표, 이전 학번 교육과정 요건은 자료에 경과조치만)을 확정값에 함께 붙인다 —
학번 후보 개발 판정에서 확정 뒤에도 2026 값을 그 학생에게 쓴 턴(17_학번후보_판정.md) 대응. 문장을 코드에 적지 않고 그래프 주장을 그대로 쓴다.
프로그램 확정 단계 (2026-11-24, AGENTS 3절 '프로그램 확정 단계'). 모델을 부르지 않는다.
고르기(selection.parse) 결과와 사용자 글을 받아, 조건이 분명할 때만 값을 정한다. 애매하면 아무것도 바꾸지 않는다.
결과는 문장이 아니라 확정값 항목(값·근거)이며, sel['confirmed']에 남고 작성 입력에 '프로그램이 확정한 값'으로 간다.
펼치기 전에 돈다 — 확정한 적용연도가 어느 19쪽 행을 펼칠지 정하기 때문이다(펼치기 자체는 바꾸지 않음).

1차(이번): 학번(입학연도) → 교육과정 적용연도.
  근거는 코드에 적지 않고 그래프 주장에서 찾는다: 관계 '적용 교육과정', 값 '입학연도 교육과정', 조건 없음,
  대상에 그 학생 노드(이전 학번 prior_students 또는 2026학번 current_students)가 있는 주장(claims_c2).
  그 주장의 예외 주장('예외' = 그 주장 ID — 예: 19쪽 2002~2007 적용 학생 중 2012년 2월 이후 졸업대상자 → 2008학년도)이
  다루는 경과조치 구간에 입학연도가 들면 확정하지 않는다. 주장이 그래프에 없으면 확정하지 않는다(그래프 데이터로만 넓히거나 좁힘).
확정 조건(모두 만족):
  - 처리 방식이 조회·개인 판정 안내·근거 없음·되묻기 가운데 하나다(서비스 안내·범위 밖에는 넣지 않음).
  - 고르기가 입학연도를 단일 연도로 적었고 사용자 글로 대조됐다(selection.parse의 인용 확인을 통과한 값).
    질문 글에서 프로그램이 학번을 직접 읽지는 않는다 — "26학번 말고", "이전 학번이 2026 과목을"처럼 뜻 해석이 필요하다(11_확정단계_재생.txt).
  - 교육과정 적용연도를 고르기가 따로 적지 않았다(학생이 적용연도를 직접 말했으면 그것을 따름).
  - 전과·편입·재입학이 없다: 이번 질문에 해당하는 학생 조건 기록·학생 유형 칸, 그리고 이 대화의 사용자 글 전체.
    글 확인은 확정을 막는 쪽으로만 쓴다(그래프 학생 유형 노드 이름과 그 이름에서 '생'을 뗀 말 — 예: 편입·전과·재입학)."""
import re
from .year_scope import bounds, mentions
from . import m7_fixes

_NOT_ADMISSION_NAMES = ('편입생', '전과생', '재입학생')   # 그래프 학생 유형 노드 이름(담당자 23·25줄: 입학연도 교육과정이 아닌 학생)
ROUTES = ('LOOKUP', 'PERSONAL', 'NO_EVIDENCE', 'CLARIFY')


def _rule(kg, student_node):
    for c in kg.claims.get('RU.APPLY_YEAR', []):
        if (c.get('관계') == '적용 교육과정' and c.get('값') == '입학연도 교육과정' and c.get('해결') == '정함'
                and not c.get('조건') and student_node in c.get('대상', [])):
            return c
    return None


def _exception_spans(kg, claim_id):
    """그 일반 주장의 예외 주장이 다루는 경과조치 구간(그래프 노드 attrs year_from·year_to)."""
    spans = []
    for cs in kg.claims.values():
        for c in cs:
            if c.get('예외') == claim_id:
                for t in c.get('대상', []):
                    a = kg.nodes.get(t, {}).get('attrs', {})
                    if 'year_from' in a: spans.append((a['year_from'], a['year_to']))
    return sorted(set(spans))


def _student_rules(kg, student):
    """그 학생 노드에 걸린 주장 — 정함(조건이 그 학생뿐인 것)과 원문이 정하지 않음(대상에 그 학생이 있는 것)."""
    settled, open_, seen = [], [], set()
    for cs in kg.claims.values():
        for c in cs:
            if c['id'] in seen or student not in c.get('대상', []): continue
            seen.add(c['id'])
            kinds = _kinds(c.get('근거') or [])
            if c.get('해결') == '정함' and c.get('조건') == [student]:
                settled.append({'관계': c.get('관계'), '값': c.get('값'), '세부': c.get('세부'), '근거': kinds,
                                '_규정': [kg.name(t) for t in c.get('대상', []) if t != student and t in kg.nodes]})
            elif c.get('해결') == '원문이 정하지 않음' and not c.get('조건'):
                open_.append({'관계': c.get('관계'), '세부': c.get('세부'), '근거': kinds})
    return settled, open_


def _norm(text):
    return ''.join(str(text or '').split())


def _kinds(sources):
    return sorted({s[0] + (' 확인' if s[0] == '학사담당자' else '') for s in sources})


_NEG_TAIL = (r'(?:은|는|이|가|도|을|를)?(?:같은(?:건|거|것)(?:은|도)?|(?:해|한|했던|해본)?본?적(?:은|이|도)?|경험(?:은|이|도)?|이력(?:은|이|도)?|사실(?:은|이|도)?)?'
             r'(?:전혀|절대|따로|딱히)?(?:없|아니|아님|안했|안함|안한|안해|않)')


def drop_negated_type(kg, sel, utterance, said=None, cohort=None):
    """[cons_20261203h13 T5b] 고르기가 학생 유형 칸에 편입·전과·재입학 유형을 적었는데, 그 학생의 글(이번 질문과 그 조건 기록의 사용자 원문)에서
    그 유형 말이 부정으로만 나오면('편입도 전과도 안 했어') 그 유형을 칸·적용 조건에서 뺀다 — 입학연도가 있으면 그 연도의 학생 유형으로.
    HOLDOUT14:D03:6 — 1턴 '편입도 전과도 안 했어'를 고르기가 편입생으로 적어 교양 상한 초과 규정 대신 편입생 규정을 펼침.
    세트13 D01:2·L193·D03:2도 같은 꼴(답은 맞았음). 기록 sel['student_type_negated']."""
    slots = sel.get('slots') or {}
    st = slots.get('student_type')
    if not st or st not in kg.nodes or kg.nodes[st]['name'] not in _NOT_ADMISSION_NAMES: return
    blocked = [n for n in kg.concepts if n['kind'] == '학생 유형' and n['name'] in _NOT_ADMISSION_NAMES]
    words = {w for n in blocked for w in [n['name'], n['name'][:-1]] + list(n.get('attrs', {}).get('aliases') or []) if w}
    node = kg.nodes[st]
    mine = {w for w in [node['name'], node['name'][:-1]] + list(node.get('attrs', {}).get('aliases') or []) if w}
    act = sel.get('active_student_condition') or {}
    texts = [_norm(utterance)] + [_norm(r.get('사용자 원문') or '') for r in sel.get('student_condition_records') or []
                                   if r.get('이번 질문 대상과 조건이 일치') and r.get('학생 유형') == node['name']] + [_norm(act.get('사용자 원문') or '')]
    texts = [t for t in texts if t]
    said_at_all = [w for w in mine if any(_norm(w) in t for t in texts)]
    if not said_at_all or any(_affirmed(_norm(w), t, words) for w in mine for t in texts): return
    year = slots.get('admission_year')
    new = cohort(kg, year) if cohort and type(year) is int else None
    if new: slots['student_type'] = new
    else: slots.pop('student_type', None)
    if act.get('학생 유형') == node['name']:
        act['학생 유형'] = kg.name(new) if new else None
    sel['student_type_negated'] = {'뺀 유형': node['name'], '바꾼 유형': kg.name(new) if new else None, '부정 언급': said_at_all}


def _affirmed(word, text, words):
    """[cons_20261203h5 P194] text(공백 뗀 글)에 word가 '그 학생 유형이다'라는 뜻으로 나왔는가. 바로 뒤(다른 유형 낱말을 '나·랑·과·도'로 이은 것 포함)에
    부정('없'·'아니'·'안 했'·'않')이 붙은 언급('전과 같은 건 없어', '편입도 전과도 아니야', '재입학은 안 했어')은 빼고, '전과목'은 전과 언급이 아니다."""
    alt = '|'.join(sorted({re.escape(_norm(w)) for w in words if w}, key=len, reverse=True))
    joined = r'생?(?:(?:이나|나|·|,|/|이랑|랑|과|와|및|도)(?:%s)생?)*' % alt
    for m in re.finditer(re.escape(word), text):
        rest = text[m.end():]
        if word == '전과' and rest.startswith('목'):
            continue
        if re.match(joined + _NEG_TAIL, rest):
            continue
        return True
    return False


def _own_turns(sel, said, utterance):
    """[cons_20261204h15 O] 학생 유형 판단에 쓸 사용자 글(턴 순서). 이번 질문 대상이 다른 사람이 아니면, 다른 사람의 조건을 말한 턴
    (이번 질문과 일치하는 본인 기록이 있으면 그 기록의 턴만 남기고, 없으면 대상 '타인' 기록의 사용자_턴 — 같은 턴에 본인 기록이 있으면 남김 — 을)
    뺀다. 대상이 다른 사람인 질문이면 모든 턴."""
    turns = list(said or []) + [str(utterance or '')]
    now = len(turns)
    recs = sel.get('student_condition_records') or []
    if any(r.get('대상') == '타인' and (now in (r.get('사용자_턴') or []) or r.get('이번 질문 대상과 조건이 일치') is True) for r in recs):
        return turns
    # 이번 질문 대상과 일치하는 본인 기록이 있으면 그 기록의 턴과 이번 질문만(고르기가 친구 기록을 이번 턴에 다시 적지 않아도 친구 턴이 빠짐 —
    # HOLDOUT15:D01:6·D03:6 기록에는 본인 기록 하나뿐)
    me = {t for r in recs if r.get('대상') == '본인' and r.get('이번 질문 대상과 조건이 일치') is True for t in r.get('사용자_턴') or []}
    if me:
        return [t for i, t in enumerate(turns, 1) if i == now or i in me]
    theirs = {t for r in recs if r.get('대상') == '타인' for t in r.get('사용자_턴') or []}
    mine = {t for r in recs if r.get('대상') != '타인' for t in r.get('사용자_턴') or []}
    return [t for i, t in enumerate(turns, 1) if i == now or i not in theirs or i in mine]


def resolve(kg, sel, utterance, said=None):
    slots = sel.setdefault('slots', {})
    confirmed = []
    if sel.get('route') not in ROUTES or slots.get('curriculum_year') is not None:
        return confirmed
    span = bounds(slots.get('admission_year'))
    if span is None or span[0] != span[1]:
        return confirmed
    # [cons_20261125a P101, cons_20261130g에 그대로] 이번 질문 글이 자료 연도의 교육과정('2026 교육과정', '2026년도 교육과정 기준')을 직접 말하면 그 기준을 묻는 것이다 —
    # 앞 턴의 학번으로 적용연도를 정해 물은 2026 항목을 '대조용·적용 안 됨'으로 내리지 않는다(고르기가 연도 칸을 비운 턴에도 같은 규칙).
    source_year = kg.curriculum['연도']
    asked = [q for q, toks in mentions(str(utterance or ''), 'curriculum_year')
             if toks and all(int(x if len(x) == 4 else '20' + x) == source_year for x in toks)]
    if asked:
        slots['curriculum_year'] = source_year
        sel['confirm_skipped'] = {'이유': '질문이 자료 연도 교육과정을 직접 물음', '사용자 원문': asked[0]}
        return confirmed
    # [cons_20261203h7 R] P195를 넓힘: 이번 질문 대상과 일치한다고 표시된 다른 사람의 기록(앞 턴에 나왔어도)이 있고 그 사람의 입학연도가 이 칸과 같다고
    # 확인되지 않으면 확정하지 않고, 칸의 인용이 이번 글에 없으면(앞 턴 본인 값) 칸에서 뺀다. 유형 막기(편입·전과 등)보다 먼저 — 막기 갈래는 칸을 그대로 둬서
    # 친구 질문에 내 연도의 근거가 펼쳐짐(HOLDOUT13:D01:4).
    from .student_conditions import year_from_quote as _yfq
    _now, _turns = len(said or []) + 1, list(said or []) + [str(utterance or '')]
    them = [r for r in sel.get('student_condition_records') or [] if r.get('대상') == '타인'
            and (_now in (r.get('사용자_턴') or []) or r.get('이번 질문 대상과 조건이 일치') is True)]
    _fixed = sel.get('year_corrections') or {}   # [cons_20261203h10 T5] 학생이 고친 연도(친구 20 → 21)는 그 사람 기록의 연도에도 쓴다
    if any(_fixed.get(_yfq('admission_year', r.get('입학연도 원문') or '', _turns)[0], _yfq('admission_year', r.get('입학연도 원문') or '', _turns)[0]) != span[0] for r in them):
        sel['confirm_skipped'] = {'이유': '이번 질문 대상이 다른 사람 — 입학연도 칸이 그 사람의 것인지 확인되지 않음', '사용자 원문': [r.get('사용자 원문') for r in them]}
        q = ((sel.get('slot_quotes') or {}).get('admission_year') or [{}])[0].get('quote') or ''
        if not q or _norm(q) not in _norm(utterance):
            slots.pop('admission_year', None); sel['confirm_skipped']['뺀 칸'] = {'입학연도': span[0], '인용': q}
        return confirmed
    blocked = [n for n in kg.concepts if n['kind'] == '학생 유형' and n['name'] in _NOT_ADMISSION_NAMES]
    words = {w for n in blocked for w in [n['name'], n['name'][:-1]] + list(n.get('attrs', {}).get('aliases') or []) if w}
    active = [r for r in sel.get('student_condition_records') or [] if r.get('이번 질문 대상과 조건이 일치')]
    texts = [_norm(t) for t in _own_turns(sel, said, utterance)]   # [cons_20261204h15 O] 다른 사람을 말한 턴은 본인 유형 판단에서 뺌
    if (slots.get('student_type') in {n['id'] for n in blocked} or any(r.get('학생 유형') in _NOT_ADMISSION_NAMES for r in active)
            or any(_affirmed(_norm(w), t, words) for w in words for t in texts)):   # [cons_20261203h5 P194] 부정된 언급은 빼고
        return confirmed
    year = span[0]
    # [cons_20261203h5 P195] 이번 질문 글에 다른 사람의 조건이 나왔는데 그 사람의 입학연도가 이 칸과 같다고 확인되지 않으면, 이 칸의 연도는
    # 질문 대상의 것이 아닐 수 있다 — 확정하지 않는다(HOLDOUT12:D10:2 '2019년에 일반으로 들어온 친구도 나랑 똑같이…'에 내 2023으로 확정).
    now = len(said or []) + 1
    turns = list(said or []) + [str(utterance or '')]
    from .student_conditions import year_from_quote
    others = [r for r in sel.get('student_condition_records') or [] if r.get('대상') == '타인' and now in (r.get('사용자_턴') or [])]
    if any(year_from_quote('admission_year', r.get('입학연도 원문') or '', turns)[0] != year for r in others):
        sel['confirm_skipped'] = {'이유': '이번 질문에 다른 사람의 조건이 나옴 — 입학연도 칸이 그 사람의 것인지 확인되지 않음',
                                  '사용자 원문': [r.get('사용자 원문') for r in others]}
        # 칸의 연도가 앞 턴 본인 글에서 온 것이면(이번 글에 그 인용이 없음) 이번 질문 대상의 연도가 아니므로 칸에서 뺀다 — 펼치기가 내 구간(2021~2024)의 행만
        # 주어 친구(2019)에 '근거 없음'으로 답함(HOLDOUT12:D10:2 h5 실행)
        q = ((sel.get('slot_quotes') or {}).get('admission_year') or [{}])[0].get('quote') or ''
        if not q or _norm(q) not in _norm(utterance):
            slots.pop('admission_year', None); sel['confirm_skipped']['뺀 칸'] = {'입학연도': year, '인용': q}
        return confirmed
    prior, current = kg.by_role('prior_students'), kg.by_role('current_students')
    cur_year = kg.nodes[current]['attrs'].get('admission_year') if current else None
    before = kg.nodes[prior]['attrs'].get('admission_before') if prior else None
    student = current if cur_year == year else (prior if before is not None and year < before else None)
    if student is None:
        return confirmed
    claim = _rule(kg, student)
    if claim is None:
        return confirmed
    inside = [(lo, hi) for lo, hi in _exception_spans(kg, claim['id']) if lo <= year <= hi]
    if inside:
        # 19쪽이 그 구간의 적용 교육과정을 따로 정함 — 확정하지 않고 그 행을 펼치기에 맡긴다(AGENTS 3절: 이 구간은 확정하지 않음).
        # [cons_20261202h2 ⑦ B] 확정하지 않은 까닭을 기록해 펼치기(historical_evidence)가 고른 항목이 경과조치와 이어지지 않아도 그 구간의 19쪽 행을 주게 한다
        # (HOLDOUT9:D17:1·D17:3 — 2005학번 일반 질문에 2002~2007 행(2008학년도 교육과정 적용)·소급 학점 행이 근거에 없었음).
        sel['confirm_exception_span'] = {'입학연도': year, '19쪽 예외 구간': list(inside[0]), '처리': '적용연도를 확정하지 않음 — 그 구간의 19쪽 행을 근거로'}
        return confirmed
    slots['curriculum_year'] = year
    item = {'확정한 것': '입학연도 기준 교육과정 적용연도', '값': year, '입학연도': year,
            '조건': '전과·편입·재입학을 밝히지 않음',
            '규칙': kg.name(student) + '의 적용 교육과정 = ' + claim['값'],
            '근거': _kinds(claim['근거']),
            # 아래 둘은 기록용(작성 입력에서는 뺌 — service.py)
            '근거 위치': [list(x) for x in claim['근거']], '근거 주장': claim['id']}
    if claim.get('세부'): item['규칙 세부'] = claim['세부']
    # 고르기 칸('학생 유형')이 학번 연도를 담지 못해 '2026학번'으로 찍힌 경우 — 사용자 글로 확인된 입학연도와 어긋나면 이전 학번으로 바로잡는다.
    # 이번 질문 글에 2026학번도 함께 나오면(두 학번 비교) 바꾸지 않는다.
    mentioned = {int(tok if len(tok) == 4 else '20' + tok) for _q, toks in mentions(str(utterance or ''), 'admission_year')
                 for tok in toks}
    if slots.get('student_type') == current and student == prior and cur_year not in mentioned:
        slots['student_type'] = prior
        item['바로잡은 것'] = '학생 유형 칸의 "2026학번"이 확인된 입학연도와 어긋나 이전 학번으로 바꿈'
    if student == prior:
        settled, open_ = _student_rules(kg, prior)
        # [m7 M6-2b] 확정값에 규정 내용을 요약 줄로 넣으면 그 줄이 결론처럼 쓰여 넓혀짐(typedev_92037 '2026 교육과정 적용 불가' → '신설 과목 수강 불가',
        # 담당자 270~271줄과 반대). 규정 내용은 M6-2로 근거 항목에 가므로 확정값에는 규정 이름만 남긴다(m6_작성근거_원인.md M6-2b).
        if settled and m7_fixes.on('M6-2b'):
            names = list(dict.fromkeys(n for s in settled for n in s['_규정']))
            if names: item['함께 볼 근거 항목'] = names
            m7_fixes.mark(sel, 'M6-2b')
        elif settled:
            item['이 학생에게 함께 적용되는 규칙'] = [{k: v for k, v in s.items() if k != '_규정'} for s in settled]
        if open_: item['원문이 정하지 않은 것'] = open_
    confirmed.append(item)
    sel['confirmed'] = confirmed
    return confirmed


# ---------------- [cons_20261124m7 P65] 편입·전과 학년도·학년 → 적용 교육과정 ----------------
# 학번 경로(resolve)는 전과·편입을 밝히면 정하지 않는다. 그래서 '2028년 3학년 편입' 뒤의 '맨 처음 말한 내 경우면 몇 년도 교육과정?'(typedev_92058)에
# 일반 규칙만 답했다(P65). 그래프의 담당자 주장 가운데 '적용 대상'이 전과생·편입생이고 세부에 'YYYY년도에 N학년'이 적힌 것(RU.APPLY_TARGET#2,
# 담당자 324줄 '2026 교육과정 … 2028년도에 3학년으로 전과/편입하는 학생')과 사용자 글(이번·앞 턴)의 편입·전과 + 같은 연도·학년이 모두 맞을 때만,
# 그 주장의 교육과정을 확정값으로 준다. 다른 연도·학년은 정하지 않는다(원문 값이 없음 — 계산으로 넓히지 않음).
_YEAR_GRADE = re.compile(r'(20\d\d)\s*년\s*도?\s*에?\s*([1-4])\s*학년')


def transfer_curriculum(kg, sel, utterance, said=None):
    if not m7_fixes.on('P65') or sel.get('route') not in ROUTES or sel.get('confirmed'):
        return []
    types = {n['id']: n for n in kg.concepts if n['kind'] == '학생 유형' and n['id'] in ('ST.TRANSFER', 'ST.CHANGE')}
    texts = [str(t or '') for t in _own_turns(sel, said, utterance)]   # [cons_20261204h15 O]
    flat = [_norm(t) for t in texts]
    words = {nid: [w for w in [n['name'], n['name'][:-1]] + list(n.get('attrs', {}).get('aliases') or []) if w and len(_norm(w)) >= 2]
             for nid, n in types.items()}
    allw = {w for ws in words.values() for w in ws}
    said_types = {nid for nid, ws in words.items() if any(_affirmed(_norm(w), t, allw) for w in ws for t in flat)}   # [cons_20261204h15 O] 부정된 유형 말은 빼고
    if not said_types:
        return []
    pairs = {(int(y), int(g)) for t in texts for y, g in _YEAR_GRADE.findall(t)}
    if len(pairs) != 1:   # 연도·학년이 없거나 둘 이상이면 애매 — 정하지 않음
        return []
    year, grade = next(iter(pairs))
    out = []
    for c in (c for cs in kg.claims.values() for c in cs):
        if c.get('관계') != '적용 대상' or c.get('해결') != '정함' or not (set(c.get('값') or []) & said_types):
            continue
        m = _YEAR_GRADE.search(str(c.get('세부') or ''))
        if not m or (int(m.group(1)), int(m.group(2))) != (year, grade):
            continue
        curriculum = str(c.get('세부')).split(':', 1)[0].strip()
        out.append({'확정한 것': '편입·전과 학생의 적용 교육과정', '값': curriculum,
                    '조건': '사용자가 밝힌 %s년 %d학년 %s' % (year, grade, '·'.join(types[t]['name'] for t in sorted(said_types))),
                    '규칙': '%s 적용 대상 = %s' % (curriculum, str(c.get('세부')).split(':', 1)[-1].strip()),
                    '근거': _kinds(c.get('근거') or []), '근거 주장': c['id'], '근거 위치': [list(x) for x in c.get('근거') or []]})
        break
    if out:
        sel['confirmed_transfer'] = out
        m7_fixes.mark(sel, 'P65')
    return out


# ---------------- [cons_20261124c → S1] 이름 잇기: 고르기의 언급 + 질문 글에 그대로 나온 원문 이름 ----------------
# c(운영 11-22 T100·T278·T356): 고르기가 학수번호를 틀리게 적거나(GEA6021 대신 GEA2013), 질문 속 과목을 빠뜨리거나, 비슷한 다른 표를 골라
# "근거 없음"이 됐다 → 질문 글에 그래프의 과목 이름(3글자 이상)·작은 표의 행 이름이 그대로 있으면 그 항목을 근거에 더했다.
# S1(2026-11-24, 25_구조개편_설계.md): 고르기는 학수번호 대신 원문 그대로의 이름(mentions)을 적고, 프로그램이 그 이름과 질문 글의 이름을
# 같은 규칙 하나(resolve_name)로 그래프 과목·표 행에 잇는다. 이름·별칭은 그래프(과목 이름·학수번호·영문명·표 행 이름)와
# course_short_forms.json에서만 온다. 모델이 고른 항목은 빼지 않는다.
#   연결 순서(앞 단계에서 찾으면 멈춤): 학수번호 → 정확한 과목명 → 정규화 과목명(공백·따옴표·기호·로마숫자)·영문명 → 별칭
#   → 작은 표의 행 이름 → 항목 이름(nodes 칸 몫이라 더하지 않음) → 여러 낱말 언급의 낱말별 과목명 → 과목명의 일부(후보 PART_MAX개 이하).
#   한 언급이 여러 과목에 이어지면 모두 근거에 넣고 작성 입력에 '같은 이름 후보'로 알린다. 어디에도 잇지 못한 언급은 '자료에서 찾지 못한 이름'.
import re as _re
from .course_mentions import PARTICLES, abbreviations

_QUOTES = '『』「」“”‘’"\'·'
TABLE_ROWS_MAX = 6   # 행 이름으로 잇는 표의 최대 행 수(재생: 대학 교육목표 연계표 3행·전공능력 5행은 잇고, 수십 행 표는 뺌 — 24_원문이름잇기_재생.txt)
PART_MAX = 6         # '과목명의 일부'로 잇는 최대 후보 수(넘으면 너무 넓어 잇지 않음 — sel['broad_mentions']에 기록)
_ROMAN = str.maketrans({'Ⅰ': '1', 'Ⅱ': '2', 'Ⅲ': '3', 'Ⅳ': '4', 'Ⅴ': '5'})
_CODE = _re.compile(r'[A-Za-z]{3}[0-9]{3,4}')
STRONG = ('학수번호', '과목명', '정규화 과목명', '영문명', '별칭')   # 글에 그대로 없어도 고르기 해석으로 받는 연결(오타·지시어를 풀어 쓴 이름)

# ---------------- [cons_20261124s1c] 언급 잇기 보강 (2026-11-24, 34_det_S1S2_판정.md의 S1 요인 나빠짐) ----------------
# 이름·별칭·값은 모두 그래프와 course_short_forms.json에서만 온다. 낱말 목록·문항별 분기 없음.
#  P53 '언급 안의 학수번호': '컴퓨터프로그래밍(GEA7261)'처럼 이름에 그래프의 학수번호가 붙어 있으면 그 번호로 잇는다.
#  P53 '과목명 일부 + 번호': '캡스톤2'처럼 끝 번호를 뗀 말이 과목명의 일부이면, 그 후보 가운데 과목명 끝 번호가 같은 것만 잇는다(로마숫자 = 아라비아 숫자).
#  P53 '과목 칸 값': 언급이 과목의 분류 칸 값과 같으면(편성 학기 '이룸' 등) 그 값을 가진 과목을 잇는다(후보 PART_MAX개 이하).
#  P54 '항목 이름'이 영역·과목 묶음이면 그 소속 과목(속함·포함 관계)을 PART_MAX개 이하일 때 과목으로 함께 잇는다(항목은 여전히 nodes 칸 몫).
#  P55 '과목명 일부'의 후보가 여럿이고 바로 뒤 언급이 고르기 해석(글에 그대로 없는 STRONG 연결)으로 그 후보 일부를 가리키면,
#      일부 언급은 그 해석의 원문 표기로 보고 겹치는 후보만 잇는다('디지털사회' + '인공지능과디지털사회' → GEA8814만).
#      또 일부 일치는 질문 글에서 그 언급이 낱말로 서 있을 때만(앞이 글자가 아니고, 뒤가 글자가 아니거나 조사) 잇는다.
VALUE_SKIP = ('name_printed', 'english', 'area', 'related_department')   # 이름 칸·영역(영역은 항목 이름으로 잇음)·개설 학과(값이 기관 이름)
_NUM_TAIL = _re.compile(r'^(.*?)([0-9]+)$')
_HANGUL = _re.compile(r'[가-힣A-Za-z0-9]')


def _flat(text):
    t = ''.join(str(text or '').split())
    for q in _QUOTES: t = t.replace(q, '')
    return t


def _key(text):
    """정규화 이름: 공백·따옴표·기호를 빼고 로마숫자를 아라비아 숫자로, 영문은 소문자로(대학영어Ⅰ = 대학영어 1 = 대학영어1)."""
    return _re.sub(r'[\W_]+', '', _flat(text).translate(_ROMAN)).lower()


def _longest(hits):
    """(시작, 끝, 값) 가운데 더 긴 일치 안에 들어가는 짧은 일치를 뺀다."""
    keep = []
    for a in sorted(hits, key=lambda h: (h[1] - h[0]), reverse=True):
        if not any(b[0] <= a[0] and a[1] <= b[1] for b in keep): keep.append(a)
    return keep


_UNIT = _re.compile(r'^(?:[0-9]|학점|학년|학기|회|시간|주|개|과목|명|점|%)')


def _flat_index(text):
    """_flat이 남기는 글자마다 원래 글의 위치."""
    return [k for k, ch in enumerate(str(text or '')) if not ch.isspace() and ch not in _QUOTES]


def _quantity(original, index, flat, end):
    """[cons_20261124f] 숫자로 끝나는 과목 이름 일치가 실은 '이름 + 띄어 쓴 수량'인지.
    운영 oplink 4턴: '현장실습 4학점 이상'의 '현장실습 4'를 과목 현장실습4(CDA0147)로 이었다(28_det_consc_판정.md).
    원래 글에서 마지막 숫자 앞이 띄어져 있고 숫자 바로 뒤에 숫자·단위가 오면 수량으로 본다.
    '공업수학1 학점'(숫자 앞 붙음)·'현장실습4 들었어'(뒤에 단위 없음)는 그대로 잇는다."""
    k = index[end - 1]
    return k > 0 and original[k - 1].isspace() and bool(_UNIT.match(flat[end:]))


def _forms(text):
    """언급과 그 끝의 조사를 뗀 꼴(자료구조를 → 자료구조)."""
    t = ' '.join(str(text or '').split())
    return list(dict.fromkeys([t] + [t[:-len(p)] for p in PARTICLES if t.endswith(p) and len(t) > len(p) + 1]))


class _Index:
    """그래프에서 만든 이름 색인(그래프 파일 하나에 한 번)."""
    def __init__(self, kg):
        self.name, self.key, self.eng, self.alias, self.rows, self.concept = {}, {}, {}, {}, {}, {}
        for code, n in kg.courses.items():
            self.name.setdefault(n['name'], []).append(code)
            for nm in (n['name'], n['attrs'].get('name_printed')):
                if nm: self.key.setdefault(_key(nm), set()).add(code)
            if n['attrs'].get('english'): self.eng.setdefault(_key(n['attrs']['english']), set()).add(code)
        for form, pairs in abbreviations().items():   # 별칭 파일의 (학수번호, 과목명)이 그래프와 같을 때만
            codes = [c for c, nm in pairs if c in kg.courses and kg.courses[c]['name'] == nm]
            if codes: self.alias.setdefault(_key(form), set()).update(codes)
        for nid, n in kg.nodes.items():
            rows = n.get('member_rows') or []
            if len(rows) > TABLE_ROWS_MAX: continue   # 큰 표(학점 배분표·편성표)의 흔한 행 이름(졸업학점·3학년 1학기)으로는 잇지 않는다
            for row in rows:
                if len(_flat(row.get('label'))) >= 3: self.rows.setdefault(_key(row['label']), []).append((nid, row['label']))
        for n in kg.concepts:
            self.concept.setdefault(_key(n['name']), n['id'])
        # [S1c P54] 영역·과목 묶음의 소속 과목(그래프 관계: 과목 —속함→ 영역, 과목 묶음 —포함→ 과목)
        self.members = {}
        for n in kg.concepts:
            got = [e['src_node'] for e in kg.inn[n['id']] if e['type'] == '속함' and kg.nodes[e['src_node']]['kind'] == '과목']
            got += [e['dst_node'] for e in kg.out[n['id']] if e['type'] == '포함' and kg.nodes[e['dst_node']]['kind'] == '과목']
            codes = list(dict.fromkeys(x[2:] for x in got))   # [s1h P56] 과목 색인 키 = 노드 ID에서 'C.'를 뗀 것(g부터, graph_store)
            if codes: self.members[n['id']] = codes
        # [S1c P53] 과목의 분류 칸 값(편성 학기 '이룸' 등) → 그 값을 가진 과목. 이름·번호 칸(학수번호·과목명·영문명·표기 메모)과
        # 숫자만인 값('1,2')은 빼고, 값마다 과목 목록을 둔다(값과 칸 이름은 그래프에서만)
        self.values = {}
        for code, n in kg.courses.items():
            for col, v in n['attrs'].items():
                if col in VALUE_SKIP or col.endswith('_note') or col.startswith('code') or not isinstance(v, str): continue
                k = _key(v)
                if len(k) >= 2 and not k.isdigit(): self.values.setdefault(k, {}).setdefault(col, []).append(code)
        # [s1h P56] 인쇄 학수번호 → 과목 키 목록. 원문이 한 번호를 두 과목에 인쇄한 곳(c3·c4의 GEA8617: 10쪽 수식없는물리로보는세상,
        # 13쪽 융합프로젝트Ⅰ)은 둘 다 잇고 하나를 고르지 않는다 — 두 과목이 같은 번호라는 주장(관계 '같은 인쇄 학수번호')은 그래프가 가진다
        self.printed = {}
        for key, n in kg.courses.items(): self.printed.setdefault(str(n['attrs']['code']).upper(), []).append(key)
        self.codes = sorted(kg.courses)
        self.course_keys = [(c, _key(kg.courses[c]['name'])) for c in self.codes]
        self.course_flat = [(c, _flat(kg.courses[c]['name'])) for c in self.codes]


_INDEX = {}


def index(kg):
    if kg.sha256 not in _INDEX: _INDEX[kg.sha256] = _Index(kg)
    return _INDEX[kg.sha256]


def _one_hangul_apart(a, b):
    """[cons_20261202h1] 정규화한 두 이름이 길이가 같고(5자 이상) 한글 한 글자만 다르면 참."""
    a, b = _key(a), _key(b)
    if not a or not b or len(a) != len(b) or len(a) < 5 or a == b: return False
    diff = [(x, y) for x, y in zip(a, b) if x != y]
    return len(diff) == 1 and all('\uac00' <= ch <= '\ud7a3' for ch in diff[0])


def resolve_name(kg, text):
    """이름 하나 → {'종류': '과목'|'표'|'항목'|None, '대상': [...], '방식': ...}. 대상은 과목이면 학수번호, 표면 (항목 ID, 행 이름), 항목이면 항목 ID."""
    ix = index(kg)
    forms = _forms(text)
    def out(kind, targets, how): return {'종류': kind, '대상': targets, '방식': how}
    for f in forms:
        if _CODE.fullmatch(f) and f.upper() in ix.printed: return out('과목', sorted(ix.printed[f.upper()]), '학수번호')
    inside = list(dict.fromkeys(k for c in _CODE.findall(str(text or '')) for k in sorted(ix.printed.get(c.upper(), []))))   # [S1c P53, s1h P56]
    if inside: return out('과목', inside, '언급 안의 학수번호')
    for f in forms:
        if f in ix.name: return out('과목', sorted(ix.name[f]), '과목명')
    for f in forms:
        k = _key(f)
        if k and k in ix.key: return out('과목', sorted(ix.key[k]), '정규화 과목명')
        if k and k in ix.eng: return out('과목', sorted(ix.eng[k]), '영문명')
    for f in forms:
        k = _key(f)
        if k and k in ix.alias: return out('과목', sorted(ix.alias[k]), '별칭')
    # [cons_20261202h1] 한글 한 글자만 다른 과목명이 한 과목으로만 정해지면('데이터베이스개론' → 데이타베이스개론). 5자 이상, 숫자·영문 차이는 다른 대상
    for f in forms:
        near = {c for name, cs in ix.key.items() if _one_hangul_apart(f, name) for c in cs}
        if len(near) == 1:
            # [cons_20261202h3 P184n] 한 글자 규칙이 한 과목을 돌려주려는 바로 그 자리에서만: 학생 표기 f와 '과목명(정규화 — 로마숫자는 아라비아 숫자)에서
            # 숫자를 뺀 이름'이 같은 과목이 있으면 한 글자 규칙 결과 대신 그 과목들(HOLDOUT11:L120 '한국어 말하기 중급' → 한국어말하기1(중급)·2(중급),
            # h1 규칙은 '(고급)'으로 잘못 이음). 새 잇기 경로는 만들지 않는다 — 한 글자 규칙이 걸리지 않는 '현장실습'·'대학영어' 등은 그대로
            k = _key(f)
            same = sorted({c for c, ck in ix.course_keys if ck != k and _re.sub(r'[0-9]', '', ck) == k})
            if same: return out('과목', same, '숫자 뺀 과목명')
            return out('과목', sorted(near), '한 글자 다른 과목명')
    for f in forms:
        k = _key(f)
        if k and k in ix.rows: return out('표', ix.rows[k], '표 행')
    for f in forms:
        k = _key(f)
        if k and k in ix.concept:
            r = out('항목', [ix.concept[k]], '항목 이름')
            mem = ix.members.get(ix.concept[k]) or []
            if 0 < len(mem) <= PART_MAX: r['소속 과목'] = mem   # [S1c P54]
            return r
    for f in forms:   # [S1c P53] 과목의 분류 칸 값
        k = _key(f)
        if k and k in ix.values:
            cols = ix.values[k]; codes = sorted({c for cs in cols.values() for c in cs})
            how = '과목 칸 값(%s)' % ', '.join(sorted(cols))
            if len(codes) <= PART_MAX: return out('과목', codes, how)
            return out(None, codes, '%s 후보 %d개 — 너무 넓어 잇지 않음' % (how, len(codes)))
    # 언급이 여러 낱말이면 낱말마다 과목명과 같은지('자료구조 과목' → 자료구조, '자료구조랑 알고리즘' → 둘 다).
    # 붙은 글자 안의 과목명은 잇지 않는다('인공지능개론' 안의 인공지능 — 다른 과목일 수 있음).
    words = [w for w in _re.split(r'[\s,/]+', ' '.join(str(text or '').split())) if w]
    if len(words) > 1:
        hit = []
        for w in words:
            for f in _forms(w):
                k = _key(f)
                if k in ix.key: hit += sorted(ix.key[k]); break
        if hit: return out('과목', list(dict.fromkeys(hit)), '언급 안의 과목명')
    for f in forms:   # 과목명의 일부(캡스톤디자인 → 산학캡스톤디자인1·2)
        k = _key(f)
        if len(k) < 2: continue
        part = [c for c, ck in ix.course_keys if k in ck]
        if not part and len(k) >= 4 and k.isascii():   # 영문명의 일부(Algorithm → Algorithms)
            part = sorted({c for ek, cs in ix.eng.items() if k in ek for c in cs})
        if 0 < len(part) <= PART_MAX: return out('과목', part, '과목명 일부')
        if part: return out(None, part, '과목명 일부(후보 %d개 — 너무 넓어 잇지 않음)' % len(part))
    for f in forms:   # [S1c P53] 과목명 일부 + 번호('캡스톤2' → 과목명에 '캡스톤'이 있고 끝 번호가 2인 과목)
        m = _NUM_TAIL.match(_key(f))
        if not m or len(m.group(1)) < 2: continue
        stem, num = m.groups()
        part = [c for c, ck in ix.course_keys if stem in ck and (_NUM_TAIL.match(ck) or [None, None, None])[2] == num]
        if 0 < len(part) <= PART_MAX: return out('과목', part, '과목명 일부 + 번호')
    return out(None, [], '찾지 못함')


def _standalone(mention, utterance):
    """[S1c P55] 질문 글에서 언급(조사 뗀 꼴 포함)이 낱말로 서 있는가: 앞이 글자가 아니고, 뒤가 글자가 아니거나 조사(+글자 아님).
    질문 글에 그대로 없으면(앞 턴·고르기 해석) 판단하지 않는다(True)."""
    text = ' '.join(str(utterance or '').split())
    found = False
    for f in _forms(mention):
        i = text.find(f)
        while i >= 0:
            found = True
            before = text[i - 1] if i else ' '
            rest = text[i + len(f):]
            after_ok = not rest or not _HANGUL.match(rest[0]) or any(
                rest.startswith(p) and (len(rest) == len(p) or not _HANGUL.match(rest[len(p)])) for p in PARTICLES)
            if not _HANGUL.match(before) and after_ok: return True
            i = text.find(f, i + 1)
    return not found


_CODE_WORD = _re.compile(r'(?<![A-Za-z0-9])[A-Za-z]{3}[0-9]{3,4}(?![0-9])')   # [cons_20261202h2 ⑤ T6] 낱말로 선 인쇄 학수번호
index_of = index   # [cons_20261202h2 ⑤ T6] _direct_names 안에서는 index가 지역 이름(글자 위치 목록)이라 다른 이름으로 부름


def _code_and_name(kg, mention, user_keys):
    """[cons_20261202h2 ⑤ T6] '학수번호 과목명' 꼴 언급(고르기가 번호 뒤에 그 과목명을 붙여 적음): 학수번호가 사용자 글에 있고 나머지 글이 그 번호 과목의 이름(정규화)이면 참.
    HOLDOUT10:L058 — 질문 'CDA0013을 …'의 언급 'CDA0013 프로그래밍언어론'이 글과 달라 버려지고 과목 연결 0."""
    ix = index(kg)
    codes = list(dict.fromkeys(c.upper() for c in _CODE_WORD.findall(str(mention or ''))))
    if len(codes) != 1 or codes[0] not in ix.printed or not any(_key(codes[0]) in t for t in user_keys): return False
    rest = _key(_CODE_WORD.sub(' ', str(mention)))
    names = {_key(nm) for k in ix.printed[codes[0]] for nm in (kg.courses[k]['name'], kg.courses[k]['attrs'].get('name_printed')) if nm}
    return not rest or rest in names


def check_mentions(kg, mentions, turns, answers=()):
    """고르기의 언급이 사용자 글·앞 답변에 실제로 있는지 대조한다(정규화 후 포함). 반환 (남긴 언급 기록, 버린 언급).
    글에 그대로 없으면 STRONG 연결(학수번호·과목명·정규화 과목명·영문명·별칭)이 되는 이름만 '고르기 해석'으로 남긴다."""
    user = [_key(t) for t in turns]; prev = [_key(t) for t in answers]
    kept, dropped, seen = [], [], set()
    for m in mentions:
        if not isinstance(m, str) or not m.strip(): continue
        m = ' '.join(m.split())
        # [cons_20261215h15j P155] 고르기가 프로그램이 준 약칭 후보 줄('공수 → 공업수학 (GEA7301)')을 그 꼴 그대로 언급에 적으면 글에 없는 말로 버려져
        # 과목 근거가 비었음(운영 h15b '선배가 공수 꼭 들으라던데' 4회, 고르기 기록 12,367 중 화살표 언급 고유 104건 전부 버림).
        # 화살표 왼쪽은 학생이 쓴 말, 오른쪽은 그 해석 → 왼쪽이 사용자 글에 있고 그 말 자체가 STRONG으로 이어지면(별칭·과목명 등) 왼쪽을,
        # 아니면 오른쪽(끝의 '(학수번호)'를 뗀 이름)을 언급으로 본다('컴개론 → 컴퓨터개론 (GEA7260)': 컴개론은 약칭표에 없어 컴퓨터개론으로). 잇기는 아래 규칙 그대로.
        if '→' in m:
            left, right = (' '.join(p.split()) for p in m.split('→', 1))
            right = _re.sub(r'\s*\(\s*[A-Za-z]{3}[0-9]{3,4}\s*\)\s*$', '', right).strip()
            in_user = left and any(_key(f) in t for f in _forms(left) if _key(f) for t in user)
            m = left if in_user and resolve_name(kg, left)['방식'] in STRONG else (right or left)
            if not m: continue
        if m in seen: continue
        seen.add(m)
        keys = [_key(f) for f in _forms(m) if _key(f)]
        if any(k in t for k in keys for t in user): kept.append({'언급': m, '찾은 곳': '사용자 글'})
        elif any(k in t for k in keys for t in prev): kept.append({'언급': m, '찾은 곳': '앞 답변'})
        elif _code_and_name(kg, m, user): kept.append({'언급': m, '찾은 곳': '사용자 글'})   # [cons_20261202h2 ⑤ T6]
        elif resolve_name(kg, m)['방식'] in STRONG: kept.append({'언급': m, '찾은 곳': '고르기 해석(글에 그대로 없음)'})
        else: dropped.append(m)
    return kept, dropped


def _direct_names(kg, utterance):
    """질문 글에 그대로 나온 과목명(3글자 이상)·작은 표의 행 이름(c의 link_names와 같은 규칙, 긴 이름 우선).
    [s1h P57] f의 수량 규칙: 숫자로 끝나는 과목명 일치가 '이름 + 띄어 쓴 수량'('현장실습 4학점')이면 잇지 않는다."""
    original = str(utterance or ''); text = _flat(original); index = _flat_index(original); hits = []
    for code, n in kg.courses.items():
        name = _flat(n['name'])
        if len(name) >= 3:
            i = text.find(name)
            while i >= 0:
                if not (name[-1].isdigit() and _quantity(original, index, text, i + len(name))):
                    hits.append((i, i + len(name), n['name']))
                i = text.find(name, i + 1)
    for nid, n in kg.nodes.items():
        rows = n.get('member_rows') or []
        if len(rows) > TABLE_ROWS_MAX: continue
        for row in rows:
            label = _flat(row.get('label'))
            if len(label) >= 3 and label in text:
                i = text.find(label); hits.append((i, i + len(label), row.get('label')))
    # [cons_20261202h2 ⑤ T6] 질문 글에 낱말로 선 인쇄 학수번호(resolve_name이 '학수번호'로 그 과목에 잇는다) — HOLDOUT10:L058 'CDA0013을 …'
    printed = index_of(kg).printed
    for m in _CODE_WORD.finditer(text):
        if m.group(0).upper() in printed: hits.append((m.start(), m.end(), m.group(0)))
    found = list(dict.fromkeys(h[2] for h in sorted(_longest(hits))))
    # [cons_20261202h3 P190] 질문 글의 영문 낱말 덩이(띄어쓰기·대소문자·로마숫자 표기 무시)가 과목 영문명과 같고 그 과목이 하나로 정해지면 그 글을 잇는다
    # (resolve_name이 '영문명'으로 그 과목에 이음). HOLDOUT11:L300 'calculus1' → Calculus 1(대학미적분학1) — 고르기 언급이 비어 과목 근거가 없었음
    eng = index_of(kg).eng
    for m in _re.finditer(r'[A-Za-zⅠ-Ⅴ][A-Za-z0-9Ⅰ-Ⅴ]*(?:[ \t\-][A-Za-z0-9Ⅰ-Ⅴ]+)*', original):
        k = _key(m.group(0))
        if k and len(eng.get(k) or ()) == 1 and m.group(0) not in found: found.append(m.group(0))
    return found


def link_names(kg, sel, utterance):
    """고르기의 언급(sel['mentions'], selection.parse가 대조함)과 질문 글의 원문 이름을 resolve_name 하나로 잇는다.
    sel에 남기는 것: courses(과목), nodes(표), linked_names(연결 기록), name_candidates(같은 이름 후보), unresolved_mentions(잇지 못한 언급)."""
    if sel.get('route') not in ROUTES: return []
    courses = sel.setdefault('courses', []); nodes = sel.setdefault('nodes', [])
    todo = [(m['언급'], m.get('찾은 곳', '고르기 언급')) for m in sel.get('mentions') or []]
    done = [_key(t) for t, _ in todo]
    # 질문 글에서 직접 찾은 이름은 고르기 언급이 이미 덮은 것(그 언급 안의 글자)을 빼고 더한다('인공지능개론' 언급이면 그 안의 '인공지능'은 잇지 않음)
    todo += [(t, '질문 글') for t in _direct_names(kg, utterance) if not any(_key(t) in d for d in done)]
    linked, candidates, unresolved, broad = [], [], [], []
    results = [resolve_name(kg, text) for text, _ in todo]
    # [s1h P57] 고르기 언급 '현장실습 4'처럼 '이름 + 띄어 쓴 숫자'가 숫자로 끝나는 과목명(현장실습4)에 이어졌는데, 질문 글에서 그 숫자 뒤에
    # 숫자·단위가 오면('현장실습 4학점') 수량으로 보고 숫자를 뗀 이름으로 다시 잇는다(f의 _quantity와 같은 규칙)
    original = str(utterance or '')
    for i, ((text, where), r) in enumerate(zip(todo, results)):
        m = _re.match(r'^(.*\S)\s+([0-9]+)$', text)
        if not m or r['종류'] != '과목' or r['방식'] not in ('과목명', '정규화 과목명'): continue
        j = original.find(text)
        if j >= 0 and _UNIT.match(_flat(original[j + len(text):])):
            again = resolve_name(kg, m.group(1))
            results[i] = dict(again, 방식='%s(뒤 숫자 %s는 수량 — 이름만 이음)' % (again['방식'], m.group(2)))
    # [S1c P55] 일부 일치(과목명 일부·과목명 일부 + 번호): 질문 글에서 낱말로 서 있지 않으면 잇지 않고,
    # 후보가 여럿이면, 바로 뒤 언급이 그 해석(글에 그대로 없는 STRONG 연결 — 지시문의 '뜻하는 과목명을 바로 뒤에')일 때 그 후보로 좁힌다
    # (아래 '원문 표기' 규칙과 같은 짝: 원문 표기 + 바로 뒤 고르기 해석)
    for i, ((text, where), r) in enumerate(zip(todo, results)):
        if r['종류'] != '과목' or not r['방식'].startswith('과목명 일부'): continue
        word = _re.sub(r'\s+[0-9]+$', '', text) if '수량' in r['방식'] else text   # [s1h P57] 수량을 뗀 이름으로 경계를 봄
        if not _standalone(word, utterance):
            results[i] = {'종류': None, '대상': r['대상'], '방식': '%s(질문 글에서 다른 낱말 안의 글자 — 잇지 않음)' % r['방식']}
            continue
        if len(r['대상']) < 2 or i + 1 >= len(todo): continue
        (nt, nwhere), nr = todo[i + 1], results[i + 1]
        both = [c for c in r['대상'] if c in nr['대상']]
        if nwhere.startswith('고르기 해석') and nr['종류'] == '과목' and nr['방식'] in STRONG and both and len(both) < len(r['대상']):
            results[i] = {'종류': '과목', '대상': both, '방식': '%s(바로 뒤 고르기 해석 %s로 좁힘)' % (r['방식'], nt)}
    for i, ((text, where), r) in enumerate(zip(todo, results)):
        rec = {'원문 이름': text, '찾은 곳': where, '연결 방식': r['방식']}
        if r['종류'] == '항목' and r.get('소속 과목'):   # [S1c P54] 영역·묶음 이름 → 소속 과목도 근거에
            rec['더한 것'] = ['과목 ' + c for c in r['소속 과목']]
            rec['연결 방식'] = '항목 이름(소속 과목 %d개를 함께 이음)' % len(r['소속 과목'])
            for c in r['소속 과목']:
                if c not in courses: courses.append(c)
            linked.append(rec)
            continue
        if r['종류'] == '과목':
            rec['더한 것'] = ['과목 ' + c for c in r['대상']]
            for c in r['대상']:
                if c not in courses: courses.append(c)
            if len(r['대상']) > 1:
                candidates.append({'언급': text, '후보': ['%s (%s)' % (kg.courses[c]['name'], kg.courses[c]['attrs']['code']) for c in r['대상']]})   # [s1h] 내부 키가 아니라 인쇄 학수번호
        elif r['종류'] == '표':
            rec['더한 것'] = [kg.name(nid) for nid, _ in r['대상']]
            for nid, _ in r['대상']:
                if nid not in nodes: nodes.append(nid)
        elif r['종류'] == '항목':
            rec['더한 것'] = []   # 항목 이름은 nodes 칸 몫(고르기가 고름) — 더하지 않고 '찾지 못한 이름'에도 넣지 않는다
        elif r['대상']:
            broad.append({'언급': text, '후보 수': len(r['대상'])}); rec['더한 것'] = []
        else:
            rec['더한 것'] = []
            # 지시문: 목록에 없는 표기(줄임말·영문명·오타)면 뜻하는 과목명을 바로 뒤에 함께 적는다 → 다음 언급이 그 해석(글에 그대로 없는 과목명)이면
            # 이 언급은 그 해석의 원문 표기로 보고 '찾지 못한 이름'에 넣지 않는다
            nxt = (todo[i + 1][1], results[i + 1]) if i + 1 < len(todo) else (None, None)
            if nxt[0] and nxt[0].startswith('고르기 해석') and nxt[1]['종류'] == '과목':
                rec['연결 방식'] = '원문 표기(바로 뒤 언급 %s로 해석됨)' % todo[i + 1][0]
            elif where != '질문 글': unresolved.append({'언급': text, '찾은 곳': where})
        linked.append(rec)
    if linked: sel['linked_names'] = linked
    if candidates: sel['name_candidates'] = candidates
    if unresolved: sel['unresolved_mentions'] = unresolved
    if broad: sel['broad_mentions'] = broad
    return linked


_CYPHER_ONE = re.compile(r'^\s*MATCH\s*\(\s*([A-Za-z_가-힣][0-9A-Za-z_가-힣]*)\s*:\s*과목\b[^)]*\)\s+WHERE\s+(.+?)\s+(RETURN\s+.+)$', re.S | re.I)
_PAIR = re.compile(r'([1-4])\s*학년\s*([12])\s*학기')


def complete_term_filter(sel, utterance):
    """[m7 A — consolidation_20261124/m6_고르기_원인.md 2절, 확정 단계 '목록 거르기'] 질문 글에 'N학년 M학기' 짝이 정확히 하나이고,
    Cypher가 과목 한 MATCH·WHERE·RETURN 꼴이며 WHERE가 같은 학년(N IN x.편성학년)만 걸고 학기 조건이 없으면 'M학기' IN x.편성학기를 더한다
    (학기만 걸고 학년이 없으면 학년을 더한다). 학년을 이미 같은 숫자로 걸었다는 것이 모델이 그 짝을 조회 조건으로 읽었다는 표시다 —
    학생 상태만 말한 질문(학년을 조회에 걸지 않음)·짝이 둘 이상인 질문·이미 둘 다 건 쿼리는 바꾸지 않는다. dev2_30107."""
    from . import m7_fixes
    q = sel.get('cypher')
    if not m7_fixes.on('A') or not isinstance(q, str) or ';' in q: return None
    pairs = list(dict.fromkeys(_PAIR.findall(str(utterance or ''))))
    if len(pairs) != 1 or len(re.findall(r'\b(?:MATCH|WITH|UNION|CALL)\b', q, re.I)) != 1: return None
    m = _CYPHER_ONE.match(q)
    if not m: return None
    v, where, tail = m.group(1), m.group(2), m.group(3)
    if re.search(r'\b(?:OR|XOR|NOT)\b', where, re.I): return None   # 조건을 AND로만 이은 쿼리만(덧붙인 AND가 뜻을 바꾸지 않게)
    g, t = pairs[0]
    grade = re.compile(r'(?<![0-9])(\d)\s+IN\s+' + re.escape(v) + r'\.편성학년(?![0-9A-Za-z_가-힣])')
    term = re.compile(re.escape(v) + r'\.편성학기(?![0-9A-Za-z_가-힣])')
    grades = grade.findall(where)
    if grades == [g] and not term.search(where): add = "'%s학기' IN %s.편성학기" % (t, v)
    elif not grades and '편성학년' not in where and re.search(r"'%s학기'\s+IN\s+%s\.편성학기" % (t, re.escape(v)), where) \
            and len(term.findall(where)) == 1: add = '%s IN %s.편성학년' % (g, v)
    else: return None
    sel['cypher'] = q[:m.start(3)].rstrip() + ' AND ' + add + ' ' + tail
    sel['cypher_term_completed'] = {'원래 쿼리': q, '더한 조건': add, '근거': '%s학년 %s학기' % (g, t)}
    if sel.get('cypher_meaning'): sel['cypher_meaning'] = sel['cypher_meaning'] + ' — 질문의 %s 조건을 프로그램이 더함' % ('%s학기' % t if 'IN %s.편성학기' % v in add else '%s학년' % g)
    m7_fixes.mark(sel, 'A')
    return sel['cypher_term_completed']


_LITERAL = re.compile(r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"")


def _without_negated(q):
    """[cons_20261202h2 ⑥ T7'] NOT (…)·NOT 조건 하나를 지운 쿼리 — 그 안의 학년은 조회가 '빼는' 학년이라 대화에 없어도 지어낸 조건이 아니다
    (HOLDOUT10:L142 '3학년 1학기에만' → NOT (2 IN c.편성학년 OR 4 IN c.편성학년 OR …)을 막아 조회 없이 답함)."""
    s = _LITERAL.sub(lambda m: m.group(0)[0] + ' ' * (len(m.group(0)) - 2) + m.group(0)[-1], q)
    out, i = list(s), 0
    for m in re.finditer(r'\bNOT\b\s*', s, re.I):
        k = m.end()
        if k < len(s) and s[k] == '(':
            depth, j = 0, k
            while j < len(s):
                depth += (s[j] == '(') - (s[j] == ')')
                if depth == 0: break
                j += 1
        else:
            nxt = re.search(r'\b(?:AND|OR|XOR|RETURN|WITH)\b|\)', s[k:], re.I)
            j = k + (nxt.start() if nxt else len(s) - k) - 1
        for x in range(m.start(), min(j + 1, len(s))): out[x] = ' '
    return ''.join(out)


def unsupported_cypher_grades(sel, said, answers):
    """[m7 D — m6_고르기_원인.md 4절] Cypher가 건 학년(N IN x.편성학년, x.편성학년 = N)이 이번·앞 사용자 글과 앞 답 어디에도 없으면
    그 쿼리를 실행하지 않는다(m3 F3가 질문 풀이에서 지우는 학년 말과 같은 기준을 조회에 — 공백을 뗀 글에 'N학년'이 있어야 함, '전학년'은 모든 학년).
    typedev_92064: '맨 처음에 물어본 학기'를 대화에 없는 1학년 1학기로 풀어 0행 → '없습니다'."""
    from . import m7_fixes
    flat = _norm   # 공백을 모두 뗀 글('3 학년' = '3학년')
    q = sel.get('cypher')
    if not m7_fixes.on('D') or not isinstance(q, str): return None
    scan = _without_negated(q)   # [cons_20261202h2 ⑥ T7'] 빼는 조건(NOT) 안의 학년은 세지 않음
    grades = re.findall(r'(?<![0-9])(\d)\s+IN\s+[A-Za-z_가-힣][0-9A-Za-z_가-힣]*\.편성학년(?![0-9A-Za-z_가-힣])', scan)
    grades += re.findall(r'[A-Za-z_가-힣][0-9A-Za-z_가-힣]*\.편성학년\s*=\s*(\d)(?![0-9])', scan)
    if not grades: return None
    text = '|'.join(flat(t) for t in list(said or []) + list(answers or []) if t)
    if '전학년' in text: return None
    # [cons_20261203h6 T2] 학년 인식을 질문 풀이 학년 지우기와 같은 함수로([cons_20261202h3 P182] 'N-M'·'학년이 N'에 더해 '학년 칸에 N'·'개설학년 N' — HOLDOUT12:D08:3)
    from .student_conditions import said_grades as _said_grades
    said_grades = _said_grades(list(said or []) + list(answers or []))
    missing = [g + '학년' for g in dict.fromkeys(grades) if g not in said_grades]
    if not missing: return None
    sel['cypher_blocked'] = {'쿼리': q, '없는 조건': missing}
    m7_fixes.mark(sel, 'D')
    return sel['cypher_blocked']


_AGG = re.compile(r'\b(?:count|sum|size)\s*\(', re.I)
# 학생 자신의 학년을 말한 꼴('4학년인데', '3학년이야', '2학년 학생') — 조회 범위가 아님
_OWN_GRADE = re.compile(r'^(?:인데|이고|이야|이에요|이예요|입니다|이라|이면|이니까|이니|이지만|학생|생|때|으로서|으로)')


def aggregate_missing_grade(sel, utterance):
    """[cons_20261203h5 P179] 세는·더하는 조회(count·sum·size)에 학년 조건이 하나도 없는데('학년' 글자 없음) 이번 질문 글이 특정 학년을 범위로 말하면
    ('1학년 지도에서', '2학년 과목') 그 조회 결과는 물은 범위의 수가 아니다 — 실행하지 않는다(HOLDOUT12:L034 '1학년 지도에서 … 몇 개' → 학년 없이 34를 셈;
    g3는 조회 오류로 근거의 행을 세어 3이라 답함). 학생 자신의 학년('4학년인데')·'전학년'·'N학년도'는 범위가 아니다."""
    q = sel.get('cypher')
    if not isinstance(q, str) or sel.get('cypher_blocked'): return None
    body = re.sub(r'//[^\n]*', '', q)
    if not _AGG.search(body) or '학년' in body: return None
    text = _norm(utterance)
    grades = []
    for m in re.finditer(r'(?<![0-9전])([1-4])학년(?!도)', text):
        if _OWN_GRADE.match(text[m.end():]): continue
        grades.append(m.group(1) + '학년')
    if not grades: return None
    sel['cypher_blocked'] = {'쿼리': q, '빠진 조건': list(dict.fromkeys(grades)), '이유': '질문이 말한 학년 범위가 세는 조회에 없음 — 조회하지 않음'}
    return sel['cypher_blocked']


def dedupe_cypher(sel):
    """같은 읽기 쿼리를 ;로 여러 번 쓴 경우 하나로(서로 다른 문장이 여럿이면 그대로 둠 — 실행기가 판단)."""
    q = sel.get('cypher')
    if not isinstance(q, str) or ';' not in q: return False
    parts = [p.strip() for p in q.split(';') if p.strip()]
    uniq = list(dict.fromkeys(parts))
    if len(uniq) == 1:
        sel['cypher'] = uniq[0]; sel['cypher_deduped'] = len(parts); return True
    return False


# ---------------- [cons_20261124d] 학생이 말한 숫자의 요건을 근거에 더하기(확정 2번째) ----------------
# c1 integrated_10007·tester18_10007: 고르기가 '전공 80학점'을 학생 실적으로 맞게 뽑았는데(사용자 글로 대조됨), 그 요건(R.MAJOR.TOTAL)을
# '고른 항목'에는 넣지 않아 service의 비교 조건(실적 요건 ∩ 고른 항목)이 비어 비교가 통째로 빠졌다(16_c1_판정.md 나빠짐).
# 규칙: 대조를 통과한 학생 실적(sel['credit_observations'])의 요건 항목은 프로그램이 고른 항목에 더한다(비교 계산은 기존 credit_observations 그대로).
def add_credit_nodes(kg, sel):
    if sel.get('route') not in ('LOOKUP', 'PERSONAL'): return []
    nodes = sel.setdefault('nodes', []); added = []
    for row in sel.get('credit_observations') or []:
        rid = row.get('requirement')
        if rid in kg.nodes and rid not in nodes:
            nodes.append(rid); added.append(rid)
    if added: sel['credit_nodes_added'] = added
    return added
