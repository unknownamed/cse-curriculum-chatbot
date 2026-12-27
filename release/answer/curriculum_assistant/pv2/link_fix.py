"""[12-28] 앞에서 말한 대상을 이어 받지 못한 짧은 질문, 인정되는 과목인지, 남은 학점을 어느 구분으로 채울지(사용자 "그거는 못고치냐").
고르기 요청은 그대로이고 조건이 분명한 턴만 고른 항목과 작성 입력을 바로잡는다. pick: 고르기 해석 뒤 / write: 작성 입력."""
import json, re

from . import general_fix as GX
from .grad_context import OWN, TARGET_KEY

_flat = lambda t: re.sub(r'\s+', '', str(t or ''))
_n = lambda v: '%g' % float(v or 0)
_THIS = re.compile(r'^\s*(?:그럼|그러면|근데)?\s*(?:이거|그거|이건|그건|이\s*과목|그\s*과목|얘|걔)')
_AMONG = re.compile(r'(?:그|이|저)\s*중(?:에|에서|에선)?|거기(?:서|에서)')
_COMP = re.compile(r'전공\s*능력|전공\s*기초\s*능력|주체적\s*창의력|팀워크\s*능력|문제\s*해결\s*능력|연구\s*능력')
_MOST = re.compile(r'^\s*(?:그럼|그러면|근데)?\s*(?:(?:그|이)\s*중(?:에|에서)?\s*)?(?:제일|젤|가장|최고로)\s*(학점|과목)?\S{0,3}\s*(많|적|큰|작)\S{0,2}\s*(?:건|거|것|게|능력)?\s*(?:은|는|이)?\s*(?:뭐|무엇|어느|어디)?\S{0,5}\s*[?？~.]*\s*$')
_CREDIT_ONLY = re.compile(r'^(?:그럼|그러면|근데)?학점(?:은|도)?(?:요|다차|다차요)?[?？~.]*$')
_FILL_ASK = re.compile(r'다\s*(?:차|채|끝|충족|되|돼)|채워|충족|끝나')
_LEFT = re.compile(r'남[았은는아]|부족|모자|더\s*(?:들어야|채워야|이수)')
_AS = re.compile(r'(전공\s*선택|전선|전공|교양|자유\s*선택|자선)\s*(?:과목\s*)?(?:으로|로)\s*(?:만\s*)?(?:들어도|들으면|채워도|채우면|채울\s*수|들을\s*수|때워도|해도|이수해도|이수하면)')
_OK_AS = re.compile(r'인정\s*(?:되|돼|받|해\s*주|하)')


def _abilities(kg, code):
    """과목의 편성표 전공능력 칸 (주, 부)."""
    got = {f.get('label'): f.get('value') for f in (kg.nodes.get('C.' + code) or kg.courses.get(code) or {}).get('facts') or []}
    return next((got[k] for k in got if '주' in k and '전공능력' in _flat(k)), None), next((got[k] for k in got if '부' in k and '전공능력' in _flat(k)), None)


def _set(sel, read, **kw):
    sel.update(question_resolved=read, cypher=None, cypher_meaning=None, list_courses=False, course_list_scope='해당없음', **kw)
    if sel.get('route') in ('CLARIFY', 'NO_EVIDENCE'): sel['route_from'] = sel['route']; sel['route'] = 'LOOKUP'


def _taken(kg, state, call):
    """이수 내역에서 부른 말이 들어간 과목이 하나뿐이면 그 줄."""
    w = _flat(call); hit = [c for c in ((state or {}).get('transcript') or {}).get('courses') or [] if len(w) >= 4 and w in _flat(c.get('과목명'))]
    return hit[0] if len({c.get('학수번호') for c in hit}) == 1 else None


def pick(kg, sel, q, said, state, transcript):
    q = str(q or ''); before = [str(x) for x in (said or [])[:-1]]
    if sel.get('route') in ('GUARD', 'OUT_OF_SCOPE', 'SERVICE'): return
    named = GX._courses_in(kg, q)
    short = re.search(r'(?<![가-힣])자선(?=\s|$|[?？.,!]|은|는|이|도|만|을|를|으로|로|과목|학점|하나)', q); read = _flat(sel.get('question_resolved')); free = [i for i in ('RU.FREE_ELECTIVE', 'R.GRAD.REMAIN') if i in kg.nodes]
    if short and not named and free and '교양' not in q and not re.search(r'자유선택|잔여', read) and sel.get('route') in ('LOOKUP', 'CLARIFY', 'NO_EVIDENCE'):   # '자선 하나도 안 듣고 졸업할 수 있나' — 줄임말 자선(자유선택)을 교양·심층상담으로 읽음
        _set(sel, '%s — 자유선택에 대해 묻는다' % re.sub(r'(?<![가-힣])자선', '자유선택', q).strip(), nodes=free, courses=[]); sel['자선을 자유선택으로'] = True; return
    if not transcript and re.search(r'(?:자유\s*선택|(?<![가-힣])자선|졸업\s*잔여)[^?.!]{0,16}(?:뭘로|뭐로|무엇으로|무얼로|어떤\s*(?:걸로|과목))', q) and sel.get('route') == 'LOOKUP' and free and free[0] not in (sel.get('nodes') or []) and not named: sel['nodes'] = [free[0], *(sel.get('nodes') or [])]
    if before and sel.get('route') in ('LOOKUP', 'CLARIFY', 'NO_EVIDENCE') and sel.get(TARGET_KEY) != OWN:
        if _THIS.search(q) and re.search(r'전공\s*능력', q) and not named:   # '(데이타베이스개론 학수번호도) 이거 전공능력은?'
            cs = next((x for x in (GX._courses_in(kg, t) for t in reversed(before[-4:])) if x), [])
            if len(cs) == 1 and _abilities(kg, cs[0]['attrs']['code'])[0]:
                sel['과목의 전공능력'] = cs[0]['attrs']['code']; _set(sel, "앞에서 말한 과목 '%s'의 전공능력(주 전공능력·부 전공능력)이 무엇인지 묻는다" % cs[0]['name'], nodes=[], courses=[cs[0]['attrs']['code']]); return
        if _AMONG.search(q) and len(named) == 1 and not _COMP.search(q) and re.search(r'전공\s*능력', before[-1]) and re.search(r'뭐|무엇|어떤|종류|몇\s*(?:개|가지)|알려', before[-1]) and not re.search(r'언제|몇\s*학점|학년|학기|필수', q) and _abilities(kg, named[0]['attrs']['code'])[0]:   # '(전공능력이 뭐가 있죠) 졸업논문은 그중에 뭐예요'
            sel['과목의 전공능력'] = named[0]['attrs']['code']; _set(sel, "앞에서 말한 전공능력 5가지 가운데 과목 '%s'의 전공능력이 무엇인지 묻는다" % named[0]['name'], nodes=[], courses=[named[0]['attrs']['code']]); return
        m = _MOST.match(q)
        if m and not named and sum(bool(_COMP.search(t)) for t in before[-2:]) and (_COMP.search(before[-1])) and 'I.COMPETENCY_COURSES' in kg.nodes and re.search(r'몇|학점|과목|개수', ' '.join(before[-3:])):   # '(전공기초능력 과목 몇개? → 연구능력은) 제일 학점 많은 건'
            what = '과목' if m[1] == '과목' or (not m[1] and not re.search(r'학점', ' '.join(before[-2:]))) else '학점'
            sel['전공능력 가운데'] = (what, '적' if m[2] in ('적', '작') else '많'); _set(sel, '전공능력 5가지 가운데 과목의 %s가 가장 %s은 전공능력이 무엇인지 묻는다' % ('학점 합계' if what == '학점' else '수', '적' if m[2] in ('적', '작') else '많'), nodes=['I.COMPETENCY_COURSES'], courses=[]); return
    if not transcript: return
    if _OK_AS.search(q) and '전공' not in q and re.search(r'과목|거|건|맞', q):   # '1학년 때 들은 인공지능 입문, 컴공도 인정되는 과목 맞나요?'
        calls = [c for c in (x.get('언급') if isinstance(x, dict) else x for x in sel.get('mentions') or []) if c and _flat(c) in _flat(q)]; row = next((r for r in (_taken(kg, state, c) for c in calls if c) if r), None)
        if row and row.get('학수번호') and ((sel.get('courses') or []) != [row['학수번호']] or re.search(r'전공\s*(?:학점|과목|으로)', str(sel.get('question_resolved') or ''))):   # 다른 과목(전공선택 '인공지능')으로 이은 것도 이수 내역의 그 과목으로
            sel['인정되는지 물은 과목'] = dict(row); _set(sel, "이수 내역의 과목 '%s'이 내 졸업 요건에 인정되는 과목인지, 어느 구분에 들어가는지 묻는다" % row['과목명'], nodes=[], courses=[row['학수번호']] if row['학수번호'] in kg.courses else []); sel[TARGET_KEY] = OWN; sel['대상을 본인 기록으로'] = True; return
    m = _AS.search(q)
    if m and before and not named and not re.search(r'\d', q) and len(_flat(q)) <= 22 and any(_LEFT.search(t) and re.search(r'졸업|학점', t) for t in before[-2:]) and sel.get('route') in ('CLARIFY', 'NO_EVIDENCE', 'LOOKUP') and not sel.get('courses'):   # '(졸업까지 몇 학점 남았어?) 그거 전공으로 들어도 돼?'
        kind = '교양' if '교양' in m[1] else '자유선택' if '자' in m[1] else '전공'
        sel['남은 학점을 이것으로'] = kind; _set(sel, '졸업까지 남은 학점을 %s 과목으로 채워도 되는지 묻는다' % kind, nodes=[], courses=[]); sel[TARGET_KEY] = OWN; sel['대상을 본인 기록으로'] = True


def _row(user, row, read=None):
    return dict(user, **{'계산': [row] + list(user.get('계산') or []), **({'질문 풀이': read} if read else {})})


def _fill_with(kg, judged, kind):
    """남은 졸업학점을 한 구분으로 더 들었을 때 — 판정 엔진에 그만큼 더 넣어 다시 판정한 값."""
    from . import grad_judge as G
    result, courses = judged; rows = {r['요건']: r for r in result.get('요건별') or []}; left = (rows.get('졸업학점') or {}).get('부족') or 0
    if result.get('결론') == '판정하지 않음': return None
    if not left: return {'계산': '졸업까지 남은 학점을 %s으로 채울 수 있는지' % kind, '답': '졸업학점 %s은 이미 채움 — 남은 학점이 없음' % (rows.get('졸업학점') or {}).get('기준')}
    cap = float(kg.nodes[kg.by_role('credit_cap')]['attrs']['value']); room = max(0, cap - float(result['학점 합계']['교양 이수'])); add = min(left, room) if kind == '교양' else left
    cls = {'전공': '전공선택', '교양': '확대교양', '자유선택': '자유선택'}[kind]
    if add:
        again = G.judge(kg, {'department': None, 'admission_year': (result.get('범위') or {}).get('입학연도'), 'courses': [*courses, {'년도': None, '학기': None, '이수구분': cls, '학수번호': '(가정)0', '과목명': '(가정) ' + cls, '학점': add, '성적': 'P'}], 'wagle_summary': {}})
        after = {r['요건']: r for r in again.get('요건별') or []}; still = (after.get('졸업학점') or {}).get('부족') or 0
        other = [k for k, r in after.items() if r.get('결과') == '부족' and k != '졸업학점']
    else: still, other = left, [k for k, r in rows.items() if r.get('결과') == '부족' and k != '졸업학점']
    if kind == '교양' and not room: text = '안 됨 — 교양은 %s학점까지만 졸업학점에 인정되는데 이미 %s학점을 이수해, 교양을 더 들어도 졸업학점이 늘지 않음. 남은 %s학점은 전공이나 자유선택으로 채워야 함' % (_n(cap), _n(result['학점 합계']['교양 이수']), _n(left))
    elif still: text = '일부만 됨 — 졸업까지 %s학점이 남았는데 교양은 %s학점까지만 인정되어 %s학점만 더 셀 수 있음. 나머지 %s학점은 전공이나 자유선택으로 채워야 함' % (_n(left), _n(cap), _n(add), _n(still))
    else: text = '됨 — 졸업까지 남은 %s학점을 %s 과목으로 들으면 졸업학점 %s을 채움' % (_n(left), kind, (rows.get('졸업학점') or {}).get('기준'))
    row = {'계산': '졸업까지 남은 학점을 %s으로 채울 수 있는지' % kind, '답': text + ('' if kind == '자유선택' else '. ' + GX.USUAL)}
    if other: row['졸업학점과 별도로 아직 모자란 요건'] = other
    return row


def _balance_too(kg, user, sel, said, judged):
    """'(컴퓨터프로그래밍 들으면 균형교양 네 영역 다 차?) 학점은?' — 과목 학점과 그 요건의 학점, 두 뜻을 함께 답한다."""
    if len(said) < 2 or not _CREDIT_ONLY.match(_flat(said[-1])) or not _FILL_ASK.search(str(said[-2])): return user
    cs = [c for c in sel.get('courses') or [] if c in kg.courses]; a = kg.courses[cs[0]]['attrs'] if len(cs) == 1 else {}; kind = a.get('classification')
    kinds = [n for n, _i in GX.said_requirements(kg, str(said[-2]))]; result, courses = judged
    row = next((r for r in result.get('요건별') or [] if r['요건'] == '%s 학점' % kind), None)
    if not row or kind not in kinds or any(c.get('학수번호') == a.get('code') for c in courses): return user
    now = float(result['학점 합계'].get(kind) or 0); then = now + float(a['credits']); need = float(re.search(r'\d+', row['기준'])[0]); name = kg.courses[cs[0]]['name']
    return _row(user, {'계산': '%s을 들었을 때의 %s 학점' % (name, kind), '답': '지금 %s학점 + %s %s학점 = %s학점, 기준 %s학점을 %s' % (_n(now), name, _n(a['credits']), _n(then), _n(need), '채움' if then >= need else '채우지 못함(%s학점 모자람)' % _n(need - then)), '과목 학점': '%s %s학점' % (name, _n(a['credits']))},
                '학점은? — 앞 질문 "%s"에 이어, %s을 들으면 %s 학점도 다 차는지 묻는다. "계산"의 답을 첫 문장의 결론으로 쓰고 과목 학점도 함께 말한다' % (str(said[-2]).strip(), name, kind))


def _counted(kg, sel, judged):
    """들은 과목이 졸업 요건 어디에 들어가는지."""
    row = sel['인정되는지 물은 과목']; result, courses = judged; mine = next((c for c in courses if c.get('학수번호') == row.get('학수번호')), row)
    kind = str(mine.get('이수구분') or ''); top, _s, sub = kind.partition('-'); rows = {r['요건']: r for r in result.get('요건별') or []}
    if result.get('결론') == '판정하지 않음' or not kind: return None
    if mine.get('상태') and mine['상태'] != '취득': return {'계산': '%s이 졸업 요건에 들어가는지' % mine['과목명'], '답': '아직 들어가지 않음 — %s. 이수하면 %s 학점으로 셈' % (mine['상태'], kind)}
    out = {'계산': '%s이 졸업 요건에 들어가는지' % mine['과목명'], '답': '인정됨 — %s %s학점으로 졸업학점에 들어감%s' % (kind, _n(mine.get('학점')), '' if top.startswith('전공') else '. 전공 학점에 들어가는 과목은 아님')}
    r = next((v for k, v in rows.items() if sub and _flat(k) == _flat(sub)), None)
    if r and r.get('결과') == '확인하지 못함': out['%s 영역을 채우는지' % sub] = '원문이 정하지 않아 확인하지 못함 — ' + str(r.get('설명') or '')
    elif r: out['%s 영역' % sub] = r.get('결과')
    return out


def _over_ge(kg, user):
    """'교양 많이 들으면 자유선택 줄어들어?' — 42학점 상한 줄을 옮겨 적으며 이유를 뒤집음. 교양만 물은 턴에는 교양의 셈 하나만 준다."""
    q = str(user.get('질문') or ''); cells = user.get('계산') or []
    if not cells or not isinstance(cells[0], dict) or cells[0].get('계산') != '자유선택을 꼭 들어야 하는지' or '교양' not in q or re.search(r'전공|전선|전필|\d', q): return user
    from .student_conditions import need_of
    need = {k: float(v) for k, v in need_of(kg).items() if v is not None}; cap = float(kg.nodes[kg.by_role('credit_cap')]['attrs']['value']); g, f = need['교양'], need['자유선택']; half = (cap - g) // 2
    cell = {'계산': '교양을 %s학점보다 더 들으면 자유선택이 줄어드는지' % _n(g), '답': '줄어듦 — 교양을 %s학점보다 더 들은 만큼 자유선택을 덜 들어도 됨. 가장 많이 줄여도 %s학점(교양 %s학점까지 들었을 때)이라 자유선택은 %s학점이 남음. %s' % (_n(g), _n(cap - g), _n(cap), _n(f - cap + g), GX.USUAL),
            '예': {'교양 %s학점' % _n(x): '자유선택 %s학점' % _n(f - x + g) for x in (g, g + half, cap)}}
    keep = [{k: ([x for x in v if not (isinstance(x, str) and re.search(r'%s학점|교양' % _n(cap), x))] if isinstance(v, list) else v) for k, v in e.items()} for e in user.get('근거') or [] if isinstance(e, dict) and str(e.get('항목')).startswith('졸업 잔여학점')]
    return {k: v for k, v in dict(user, **{'계산': [cell], '근거': keep, '질문 풀이': '교양을 많이 들으면 들어야 하는 자유선택 학점이 줄어드는지 묻는다. "계산"의 답을 첫 문장의 결론으로 쓴다'}).items() if k != '관계'}


def _term_kind(user, q):
    """'(전공필수 몇과목이야) 제일 많이 몰려있는 학기는?' — 전공필수로 세어 놓고도 근거의 전공 전체 줄(학기마다 10과목)로 답함. 센 이수구분만 남긴다."""
    have = next((r for r in user.get('계산') or [] if isinstance(r, dict) and '학기마다' in r and '가장 많은 학기' in r), None); kind = re.search(r'편성된 (전공필수|전공선택) 과목 수', str((have or {}).get('계산')))
    if not kind or re.search(r'전공|전필|전선|학점|교양', q) or not GX._MOST.search(q) or '학기' not in q: return user
    few = bool(re.search(r'적|덜', q)); keep = [e for e in user.get('근거') or [] if not (isinstance(e, dict) and str(e.get('항목')).startswith('학년·학기별 편성 전공 과목'))]
    return dict(user, **{'근거': keep, '질문 풀이': '%s — 앞 질문에 이어 %s 과목이 가장 %s 학기를 묻는다' % (q.strip(), kind[1], '적은' if few else '많이 편성된'), '계산': [dict(have, **({} if few else {'답': have['가장 많은 학기']}))]})


def _ability_sum(kg, user, sel, q):
    """'문제해결능력 과목은 몇학점이야?'에 부 전공능력까지 더한 132학점 — 16쪽 표는 과목마다 전공능력 하나(주)로 센다(66학점)."""
    cy = str(sel.get('cypher') or ''); text = q + ' ' + str(user.get('질문 풀이') or '')
    if '부전공능력' not in cy or not re.search(r'sum\s*\(', cy, re.I) or re.search(r'편성|로드맵|표시|이수구분|이름|영역|학수번호', cy) or re.search(r'부\s*전공|\[부\]|주\s*전공\s*능력|모두\s*포함|관련|학년|학기|표시|칸|필수|선택|※', q) or 'I.COMPETENCY_COURSES' not in kg.nodes: return user
    got = {f['label'].replace(' 과목수·학점', ''): f['value'] for f in kg.nodes['I.COMPETENCY_COURSES'].get('facts') or [] if str(f.get('label')).endswith('과목수·학점') and not f['label'].startswith('합계')}
    hit = [k for k in got if _flat(k) in _flat(q)] or [k for k in got if _flat(k) in _flat(text)]
    if len(hit) != 1 or GX._courses_in(kg, q): return user
    v = got[hit[0]]; return _row({k: x for k, x in user.items() if k != '그래프 조회'}, {'계산': '%s 전공 과목의 수와 학점 합계(16쪽 표, 주 전공능력으로 셈)' % hit[0], '답': '%s과목, 모두 %s학점' % (v['first'], v['parenthesized'])})


def _restricted(user, sel, q):
    """'학과마다 못듣게 해놓은 교양 뭐뭐에요?' — 다른 학과에 걸린 제한 과목을 물었는데 컴공 학생의 제한으로 좁혀 '없다'고만 답함."""
    if 'RU.RESTRICTION' not in (sel.get('nodes') or []) or not re.search(r'(?:학과|과)\s*(?:마다|별)|(?:다른|타)\s*(?:학\s*)?과', q) or not re.search(r'뭐|무엇|무슨|어떤|목록|알려|있', q): return user
    row = next((r for r in user.get('계산') or [] if isinstance(r, dict) and str(r.get('답')).startswith('표에 있는 과목')), None)
    if not row: return user
    return dict(user, **{'계산': [{'계산': '학과별 수강제한 교양 과목', '답': row['답']}], '질문 풀이': '%s — 학과마다 정해 둔 수강제한 교양 과목이 무엇인지 묻는다. "계산"의 과목을 어느 학과 학생에게 걸린 것인지와 함께 먼저 모두 적고, 컴퓨터공학과 학생에게 걸린 제한은 없다는 것은 맨 끝에 한 문장으로 덧붙인다' % q.strip()})


def write(kg, user, sel, said, judged=None):
    said = [str(x) for x in said or ['']]
    user = _restricted(_ability_sum(kg, _term_kind(user, said[-1]), sel, said[-1]), sel, said[-1])
    code = sel.get('과목의 전공능력')
    if code:
        main, sub = _abilities(kg, code)
        words = lambda v: ', '.join(map(str, v)) if isinstance(v, list) else str(v or '').strip('- ')
        user = _row({k: v for k, v in user.items() if k != '자료에서 찾지 못한 이름'}, {'계산': '%s의 전공능력(17~18쪽 편성표)' % kg.courses[code]['name'], '답': '주 전공능력 %s%s' % (words(main), ', 부 전공능력 %s' % words(sub) if words(sub) else '')})
    if sel.get('전공능력 가운데'):
        what, way = sel['전공능력 가운데']; got = {f['label'].replace(' 과목수·학점', ''): f['value'] for f in kg.nodes['I.COMPETENCY_COURSES'].get('facts') or [] if str(f.get('label')).endswith('과목수·학점') and not f['label'].startswith('합계') and isinstance(f.get('value'), dict)}
        key = 'parenthesized' if what == '학점' else 'first'; end = (max if way == '많' else min)(v[key] for v in got.values()); top = [k for k, v in got.items() if v[key] == end]
        user = _row({k: v for k, v in user.items() if k != '그래프 조회'}, {'계산': '전공능력 가운데 %s이 가장 %s은 것(16쪽 표)' % ('학점' if what == '학점' else '과목 수', way), '답': '%s — %s%s' % (', '.join(top), end, '학점' if what == '학점' else '과목'), '전공능력마다': {k: '%s과목 %s학점' % (v['first'], v['parenthesized']) for k, v in got.items()}})
    if judged:
        if sel.get('남은 학점을 이것으로'):
            row = _fill_with(kg, judged, sel['남은 학점을 이것으로'])
            if row: user = _row(user, row, '%s — 앞 질문의 졸업까지 남은 학점을 %s 과목으로 들어서 채워도 되는지 묻는다. "계산"의 답을 첫 문장의 결론으로 쓰고 되묻지 않는다' % (said[-1].strip(), sel['남은 학점을 이것으로']))
        if sel.get('인정되는지 물은 과목'):
            row = _counted(kg, sel, judged)
            if row: user = _row(user, row, '%s — 내가 들은 %s이 졸업 요건에 인정되는 과목인지 묻는다. "계산"의 답을 첫 문장의 결론으로 쓴다' % (said[-1].strip(), sel['인정되는지 물은 과목']['과목명']))
        user = _balance_too(kg, user, sel, said, judged)
    else: user = _over_ge(kg, user)
    return user
