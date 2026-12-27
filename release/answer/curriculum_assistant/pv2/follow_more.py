"""[12-27 F617~F627] 처음 보는 질문(새세트15·24)에서 드러난 유형 — 앞 대화의 조건이 이어지지 않는 짧은 물음, 두 조건이 겹친 성적표 값.
고르기 앞(grades·asked), 고르기 바로 뒤(early), 고르기 해석을 바로잡은 뒤(after), 성적표 값(own·cells) 순서로 쓴다. 조건이 분명할 때만 작동하고 아니면 그대로 둔다."""
import copy
import re

from . import grad_judge as G, grad_compute as C, grad_focus as GF, grad_lists as GL

_PASSED = lambda c: (c.get('성적') or '').strip().upper() in G.PASS_GRADES
_flat = lambda x: re.sub(r'\s+', '', str(x or ''))

# ── 고르기 앞 ──
_LOW = re.compile(r'(?<![A-Za-z])([abcdf])(?=\s*(?:\+|0(?!\d)|제로|플러스|플)?\s*(?:학점)?\s*(?:를|을|가|이)?\s*(?:맞|받|뜨|뜬|떴|떠|나온|나왔))')


def grades(q):
    """[F617] '나 f맞은거 뭐있지' — 소문자로 적은 성적을 원문 표기(대문자)로. 받다·맞다·뜨다가 바로 뒤에 올 때만."""
    return _LOW.sub(lambda m: m[1].upper(), str(q)) if isinstance(q, str) else q


_ONLY_TERM = re.compile(r'\s*(?:(?:그럼|그러면|그리고|근데|아)\s*)*([12])\s*학기(?:는|은|엔|에는|에는요|때는)?\s*(?:요|여|용|어때\S*|어떤데\S*)?\s*[?？!.~]*\s*')


def asked(q, before):
    """[F618] '3학년 1학기에 열리는 전공필수가 뭐예요?' → '2학기는요?' — 학기만 바꾼 물음에 바로 앞 질문의 학년을 붙여 고르기에 준다."""
    m = _ONLY_TERM.fullmatch(str(q or ''))
    if not m or not before: return q
    prior = str(before[-1]); at = set(re.findall(r'([1-4])\s*학년\s*([12])\s*학기', prior))
    if len(at) != 1 or len(set(re.findall(r'([1-4])\s*학년', prior))) != 1: return q
    (year, term), = at
    return re.sub(r'([12])\s*학기', year + r'학년 \1학기', str(q), count=1) if term != m[1] else q


_COUNTED = re.compile(r'\d|(?:한|두|세|네|다섯|여섯|일곱|여덟|아홉|열|스물|스무|서른|마흔|쉰|몇십)\s*(?:과목|학점|번|개|학기|영역|회|점)'
                      r'|[일이삼사오육칠팔구십백]{1,4}\s*(?:학점|과목|점|학기|학년|학번|회|급)|오픽|토익|토플|텝스|토스|OPI|TOE|TEPS|[A-Z]{2}', re.I)


# 학생이 자기나 남의 처지(학번·학과·계열·학생 유형·어학 성적·다른 사람)를 말했을 법한 글 — 넓게 잡는다. 하나라도 있으면 칸을 그대로 둔다
_SITUATED = re.compile(r'\d|학번|입학|재학|복학|휴학|편입|전과|신입|졸업(?:생|예정)|부전|복전|복수|다전|이중|연계|융합|자유\s*전공|타과|학과|학부|공학|컴공|계열|이공|자연계|상경|이과|문과|공대|인문|예체능|사범|간호|야간|재직|성인|계약'
                       r'|치면|치고|친다|가정|만약|만일|고\s*하면|[라다]면|채우면|채운|외국인|유학|교환|장애|전공생|[가-힣]과(?:생|에서|\s|$)|과\s*(?:인데|이고|학생|다니)|친구|룸메|선배|후배|동기|(?<![가-힣])형|누나|언니|오빠|동생|애들|사람|걔|얘|오픽|토익|토플|텝스|토스|영어|OPI|TOE|TEPS|TOP', re.I)


def told_numbers(fmt, said):
    """[F629] 학생이 이번 글과 앞 글에서 숫자를 한 번도 말하지 않았으면 '학생이 말한 숫자' 칸(numbers)을 빈 목록으로만 쓰게 한다.
    '전공만 따지면?'에 메뉴의 기준값 여섯 개를 옮겨 적느라 고르기가 두 배로 길어지던 것 — 비우는 턴은 원래도 빈 목록이라 글자가 같다."""
    old = ((fmt or {}).get('properties') or {}).get('numbers')
    if not old: return fmt
    empty = {'numbers'} if not any(_COUNTED.search(str(s or '')) for s in said) else set()
    if not any(_SITUATED.search(str(s or '')) for s in said): empty |= {'학생 조건 기록', 'conditions'}   # [F630] 말한 적 없는 '2026학번 전과생'·빈 기록을 적던 것
    return dict(fmt, properties={k: dict(v, maxItems=0) if k in empty else v for k, v in fmt['properties'].items()}) if empty else fmt


# ── 고르기 바로 뒤 ──
_WHO = r'(?:애|친구|사람|학생|선배|후배|동기|분|형|언니|누나|오빠|동생)'
_THIRD = re.compile(r'(?:편입|전과|재입학|복학|휴학)\S{0,3}\s*' + _WHO + r'(?:들)?(?:은|는|이|가|도|한테|의)?(?![가-힣])|(?<![가-힣])(?:(?:내|제|우리)\s*)?' + _WHO + r'(?:들)?(?:은|는|이|가|도|네)?\s*(?:이번에\s*|작년에\s*)?(?:편입|전과|재입학|복학|휴학)')


def own_only(kg, sel, said=()):
    """성적표 대화의 고르기 글을 읽은 바로 뒤.
    [F632] '편입한 친구는 교양 면제라던데 맞아?' → '그럼 나는?' — 다른 사람을 두고 한 말을 학생 본인의 조건으로 적어 편입생으로 답하던 것: 그 기록을 뺀다.
    [F633] '그거 다 들으면' — 가정할 과목 여러 개를 쉼표로 이어 한 칸에 적어 셈에서 빠지던 것: 조각이 모두 과목 이름일 때만 나눈다."""
    rows = sel.get('학생 조건 기록') or []
    def not_said(r):      # 다른 사람을 두고 한 말이거나, 적은 말('나도 고를수있음?')에 편입·전과·재입학이 아예 없음
        t = str(r.get('사용자 원문') or ''); kind = re.search(r'편입|전과|재입학', str(r.get('학생 유형') or ''))
        return r.get('대상') == '본인' and bool(_THIRD.search(t) and not _ME.search(t) or kind and _THIRD.search(' '.join(said)) and not re.search(r'편입|전과|재입학', t))
    keep = [r for r in rows if not not_said(r)]
    if len(keep) != len(rows):
        sel['학생 조건 기록'] = keep
        if sel.get('질문 대상') == '본인 기록' and any(re.search(r'편입|전과|재입학', str((kg.nodes.get(str(n).split(':', 1)[-1]) or {}).get('name'))) for n in sel.get('nodes') or []): sel['question_resolved'] = '%s (학생은 편입·전과·재입학했다고 말한 적이 없음 — 앞에서 나온 다른 사람의 조건을 이 학생에게 적용하지 않음)' % (str((said or [''])[-1]) if re.search(r'(?:편입|전과|재입학)생(?:으로서|인|이므로|이라)', str(sel.get('question_resolved') or '')) and said else str(sel.get('question_resolved') or '')).strip()
    names = {_flat(n['name']) for n in kg.courses.values()}
    for x in sel.get('물은 것') or []:
        g = x.get('가정') if isinstance(x, dict) else None
        for k in ('더할 과목', '뺄 과목'):
            if not g or not any(',' in str(s) for s in g.get(k) or []): continue
            out = []
            for s in g[k]:
                part = [p.strip() for p in str(s).split(',') if p.strip()]; out += part if len(part) > 1 and all(_flat(p) in names for p in part) else [s]
            g[k] = list(dict.fromkeys(out))


_ME = re.compile(r'(?<![가-힣])(?:나|저|내|제)(?:는|도|가|의|한테|에게)?(?![가-힣])(?!\s*' + _WHO + ')')


def of_others(sel, q):
    """[F632] 이수 내역이 있는 대화에서 '편입한 애는 교양 안들어도 된다던데 진짜야?' — 다른 학생에게 적용되는 규정을 물었는데 이 학생은 편입생이 아니라며 본인 이야기로 답하던 것."""
    m = _THIRD.search(q)
    if sel.get('질문 대상') != '규정' or not m or _ME.search(q): return
    sel['question_resolved'] = '%s — 이 학생 본인이 아니라 질문에 나온 다른 학생에게 그 규정이 적용되는지 묻는다' % q.strip()


_NEW_RULE = re.compile(r'(?<!\d)(?:20)?26\s*(?:학번|학년도|년도|년)?\s*(?:기준|꺼|거|것|껄|걸|교육\s*과정)')
_FOLLOW = re.compile(r'보면|봐도|따르|따라|바꿔|바꾸|적용|갈아|쓰면|써도|맞추|맞춰|옮기|옮겨|선택')
_OTHERS = re.compile(r'친구|선배|후배|동기|언니|오빠|누나|형(?:이|은)|동생')


def early(kg, sel, q, said):
    """[F619] '(22학번인데요 …) 26학번 기준이 더 좋아 보이면 그쪽으로 바꿔도 되나요'·'(25학번은 경과조치 뭐있음?) 그럼 걍 26학년도꺼 보면 되나' — 따를 기준을 말한 26을 학생의 학번으로 읽던 것."""
    q = str(q or ''); years = [int(y) for t in (said or [])[:-1] for y in re.findall(r'(?<!\d)(?:20)?(\d\d)\s*학번', str(t))]
    if not years or years[-1] == 26 or not _NEW_RULE.search(q) or not _FOLLOW.search(q) or _OTHERS.search(' '.join(map(str, said))) or re.search(r'편입|전과|재입학', ' '.join(map(str, said))) or re.search(r'계산|몇\s*학점|얼마', q): return
    if sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE', 'CLARIFY', 'PERSONAL') or sel.get('질문 대상') is not None: return
    rules = [i for i in ('RU.APPLY_CURRENT', 'RU.APPLY_CHOICE') if i in kg.nodes]; own = 2000 + years[-1]
    if not rules or own > 2025: return
    slots, quotes = sel.setdefault('slots', {}), sel.setdefault('slot_quotes', {})
    if slots.get('admission_year') == 2026:
        for k in ('admission_year', 'student_type', 'curriculum_year'): slots.pop(k, None)
        quotes.pop('admission_year', None)
    sel.update(route='LOOKUP', nodes=rules, courses=[], question_resolved='%s — 앞에서 말한 %d학번(기존 재학생)이 2026 교육과정 기준을 대신 따를 수 있는지 묻는다' % (q.strip(), own)); sel.pop('cypher', None); sel['따를 기준으로 읽은 26'] = own


# ── 고르기 해석을 바로잡은 뒤 ──
_THANK = re.compile(r'감사\s*(?:합니다|해요|해용|함다|드려요|드립니다|드려용|요|용|염)?|고마\S*|고맙\S*|ㄱㅅ|땡큐|ㄳ')
_THANK_REST = re.compile(r'네|넵|넹|아하|아|오|와|음|정말|진짜|너무|많이|크게|큰|덕분에|답변|친절\S*|도움\S*|되었\S*|됐\S*|잘|알겠\S*|알았\S*|이해\S*|궁금\S*|해결\S*|다|이제|알려\S*|주셔서|주셔|자세히|설명|좋은\s*하루\S*|수고\S*|하세요|보내세요|[~!.,ㅎㅋㅠㅜ^♡♥\s]')
_AWAY = re.compile(r'타\s*(?:학)?과|다른\s*(?:학)?과|남의\s*(?:학)?과')
_LOSE = re.compile(r'버리|날아|날라|인정|없어지|없애|소용|쓸모|무효|살아|사라')


_AWAY_CREDIT = re.compile(r'(?:타|다른)\s*(?:학)?과\s*전공|(?<![가-힣])(?!컴퓨터공|컴공)[가-힣]{2,10}(?:학과|학부|과)\s*전공')


def after(kg, sel, q, said, answers, notice):
    """성적표가 없는 대화. notice: other_type.notice."""
    q = str(q or '')
    if _THANK.search(q) and not re.search(r'[?？]|그런데|근데|그럼', q) and not _THANK_REST.sub('', _THANK.sub('', q)).strip() and sel.get('route') in ('LOOKUP', 'NO_EVIDENCE', 'CLARIFY', 'PERSONAL'):
        sel['route_from'] = sel['route']; sel.update(route='SERVICE', nodes=[], courses=[], slots={}, slot_quotes={}, student_condition_records=[], question_resolved='도움을 받아 고맙다는 인사이고 묻는 것은 없다. "도움이 되었다니 다행이에요"처럼 학생에게 직접 건네는 말로 짧게 답한다'); [sel.pop(k, None) for k in list(sel) if k in ('cypher', 'active_student_condition') or k.startswith('confirmed')]; return      # [F620]
    nodes = sel.get('nodes') or []
    if sel.get('route') in ('PERSONAL', 'LOOKUP') and _AWAY.search(q) and re.search(r'전공|과목|수업', q) and re.search(r'\d\s*학점', q) and sel.get('질문 대상') is None:      # [F621] '타과 전공도 9학점 들은 게 있어요' — 자유선택으로 인정된다는 규정이 근거에 없어 '근거가 없다'고 함
        rule = [n for n, cs in kg.claims.items() if kg.applies(n) and (kg.nodes.get(n) or {}).get('kind') == '규정' and any(c.get('관계') == '학점 인정' and c.get('값') is True and re.search(r'타\s*학과\s*전공과목', str(c.get('세부'))) for c in cs)]
        if rule and not set(rule) & set(nodes): sel['nodes'] = nodes = rule + nodes; sel['다른 학과 전공과목의 규정'] = rule
    if _AWAY_CREDIT.search(q):      # '경영학과 전공 6학점 들었는데 졸업학점에 들어가?' — 다른 학과 전공의 학점을 이 학과 전공 요건과 견주지 않음
        rest = _AWAY_CREDIT.sub(lambda m: re.sub(r'전공$', '', m[0]) + '□', q)
        for o in sel.get('credit_observations') or []:
            if str(o.get('requirement')).startswith('R.MAJOR') and _flat(o.get('quote')) in _flat(q) and _flat(o.get('quote')) not in _flat(rest) and 'R.GRAD.REMAIN' in kg.nodes: o['requirement'] = 'R.GRAD.REMAIN'
    if re.search(r'MSC|전문\s*교양', q, re.I) and _LOSE.search(q) and any('msc' in n.lower() for n in nodes):      # [F622] '옛날에 들은 MSC 과목들은 다 버리는 겁니까' — 이수 해제만 있고 이미 들은 과목의 인정 조항이 없음
        for n in list(nodes):
            for t in {str(x) for c in kg.claims.get(n) or [] if c.get('관계') == '교양학점으로 인정' and c.get('값') is True for x in c.get('대상') or []}:
                if t in kg.nodes and t not in sel['nodes'] and '일괄 인정' in kg.nodes[t]['name']: sel['nodes'] = [t, *sel['nodes']]
        if len(sel['nodes']) != len(nodes): sel['question_resolved'] = '%s — 이미 이수한 MSC·전문교양 과목의 학점이 인정되는지 묻는다' % q.strip()
    if len(said) > 1 and sel.get('route') in ('LOOKUP', 'NO_EVIDENCE') and len(_flat(q)) <= 22 and re.search(r'몇|뭐|무슨|어떤|얼마', q) and not re.search(r'단일|컴공\s*(?:학생|생)|복수|부전|복전|연계|융합|저는|전\s|제가|우리|일반|원래|기본|\d', q):      # [F623] '기계공학과 학생인데요 컴공 부전공하려면 …?' → '총 몇 학점 듣는지도 궁금해요'
        prior = str(said[-2])
        if re.search(r'(?:학과|학부|공학|과)\s*(?:학생|재학|다니|소속|생)\S{0,6}(?:인데|이고|이에요|예요|입니다|이야|인|는데|고\s)', prior) and not re.search(r'컴(?:퓨터공학과|공)\s*(?:학생|재학|다니|소속|생)', prior):
            trial = {'slots': copy.deepcopy(sel.get('slots') or {}), 'question_resolved': prior, 'route': 'LOOKUP', 'nodes': [], 'courses': []}; notice(kg, trial, prior)
            if trial['route'] == 'OUT_OF_SCOPE' or re.search(r'단일전공[^.]{0,40}(?:만|범위)[^.]{0,90}(?:않|없)', str((answers or [''])[-1])):
                sel['other_type'] = {'전공유형': [], '다른 학과': True, **(trial.get('other_type') or {}), '원래 처리': sel['route'], '앞 질문에서': True}; sel.update(route='OUT_OF_SCOPE', nodes=[], courses=[], question_resolved='앞에서 말한 다른 학과 학생("%s")에게 요구되는 것을 이어 묻는다: %s' % (prior.strip(), q.strip())); sel.pop('cypher', None)


# ── 성적표를 넣은 대화 ──
_DIFF = re.compile(r'(?:총|전체)?\s*(?:취득|이수|딴|들은)\S*\s*(?:학점)?\S*.{0,8}(?:졸업|인정)\S*.{0,14}(?:다르|다른|달라|차이|왜|같)')
_IF = re.compile(r'(?:들으면|따면|이수하면|통과하면|듣고\s*나면)')
_THOSE = re.compile(r'(?<![가-힣])(?:그거|그것|그걸|이거|이걸|걔|그\s*(?:과목|두|세|네|\d)|거기|저거)')
_FULL = re.compile(r'(?:다|모두|전부|끝|완료)\s*(?:차|채워|충족|끝|돼|되)|영역|몇\s*학점')


def own(sel, q):
    """[F624] 내 값을 알아야 답이 되는 물음인데 규정으로 읽힌 것."""
    q = str(q or '')
    if sel.get('질문 대상') != '규정' or sel.get('route') != 'LOOKUP' or re.search(r'친구|선배|후배|동기|보통|일반적|원칙', q): return
    if _DIFF.search(q) or re.search(r'배분', q) and re.search(r'(?<![가-힣])(?:저|제가|제|내가|내|나)(?![가-힣])|들은\s*편', q): sel['질문 대상'] = '본인 기록'; sel['대상 고침'] = '규정'
    elif _THOSE.search(q) and _IF.search(q) and _FULL.search(q): sel['질문 대상'] = '둘 다'; sel['대상 고침'] = '규정'


def those(kg, sel, q, before, courses):
    """[F625] '3학년 2학기 전필은 뭐들으면됨' → '그거 다 따면 전필 몇학점이야' — 가정이 비어 셈이 없던 것. 풀이에 온전한 이름이 있고 앞 대화에도 나온, 아직 이수하지 않은 과목을 가정에 넣는다."""
    q, read = str(q or ''), str(sel.get('question_resolved') or '')
    if sel.get('질문 대상') not in ('본인 기록', '둘 다') or not _THOSE.search(q) or not _IF.search(q) or not _FULL.search(q) or re.search(r'빼|제외|말고|안\s*들', q): return
    asks = sel.get('물은 것') or []
    if any(isinstance(x, dict) and any((x.get('가정') or {}).values()) for x in asks): return
    prior = _flat(before); names = sorted({n['name'] for n in kg.courses.values() if len(_flat(n['name'])) >= 4 and _flat(n['name']) in _flat(read) and _flat(n['name']) in prior}, key=len, reverse=True); keep = []
    for n in names:
        if not any(_flat(n) in _flat(k) for k in keep): keep.append(n)
    keep = [n for n in keep if not any((_PASSED(c) or not (c.get('성적') or '').strip()) and _flat(c.get('과목명')) == _flat(n) for c in courses)]
    if not 0 < len(keep) <= 4: return
    sel['질문 대상'] = '본인 기록'; sel['물은 것'] = [*asks, {'연산': '가정', '항목': '전체', '과목 언급': '', '가정': {'더할 과목': keep, '뺄 과목': [], '학점': []}}]; sel['가정에 이은 과목'] = keep
    return '%s — 지금까지 이수한 것에 %s까지 이수하면 어떻게 되는지 묻는다("가정한 결과"의 값)' % (q.strip(), '·'.join(sorted(keep)))


_NOW = re.compile(r'(?:지금|현재|요즘)\s*(?:듣|수강)|이번\s*학기|듣고\s*있는|수강\s*중'); _LAST = re.compile(r'작년|지난\s*해')
_PLACE = re.compile(r'(?:[1-4]|몇)\s*학년(?:\s*[12]\s*학기)?\s*(?:편성\s*)?(?:과목|거|것|꺼|전공|수업)\s*(?:이에요|예요|이야|야|인가|인지|맞|들|이죠|죠|임)')


def placed(q, before, courses, kg):
    """[F626] '지금 듣는 전공들 다 2학년 1학기 과목이에요?' → '작년에 들은 전공은요?' — 이수한 전공 전체에서 세어 '0과목'이라고 하던 것."""
    turn = bool(re.fullmatch(r'.*(?:은|는)\s*(?:요|여|용)?\s*[?？.!~]*\s*', q)) and _PLACE.search(before)
    now = bool(_NOW.search(q))
    if not (now or _LAST.search(q)) or not re.search(r'전공|과목|수업', q) or not (_PLACE.search(q) or turn): return {}
    years = [int(c['년도']) for c in courses if str(c.get('년도') or '').isdigit()]; major = '전공' in q or turn and '전공' in before and '교양' not in q
    if not years: return {}
    rows = [c for c in courses if (not (c.get('성적') or '').strip() if now else str(c.get('년도')) == str(max(years) - 1)) and (not major or '전공' in str(c.get('이수구분') or ''))]; out = {}
    for c in rows:
        node = next((n for n in kg.courses.values() if n['attrs'].get('code') == c.get('학수번호') or _flat(n['name']) == _flat(c.get('과목명'))), None)
        if node is None or not GF._offered(node): return {}
        out[node['name']] = GF._offered(node)
    if not out: return {}
    at = set(re.findall(r'([1-4])\s*학년(?:\s*([12])\s*학기)?', q)); fits = lambda y, t, v: v.startswith(y + '학년') and (not t or t in v.split('학년')[1])
    if len(at) == 1:
        (y, t), = at; no = [n for n, v in out.items() if not fits(y, t, v)]; w = '%s학년%s' % (y, ' %s학기' % t if t else ''); both = [n for n, v in out.items() if t and fits(y, t, v) and '1,2' in v]
        out = {'답': ('예, %d과목 모두 %s에 열리는 과목임%s' % (len(out), w, '(그 가운데 %s은 다른 학기에도 열림)' % ', '.join(both) if both else '') if not no else '%s에 편성되지 않은 과목이 있음: %s' % (w, ', '.join('%s(%s)' % (n, out[n]) for n in no))), **out}
    return {'%s %s과목이 편성된 학년·학기' % ('지금 듣는' if now else '작년(%d년)에 들은' % (max(years) - 1), '전공 ' if major else ''): out}


def weeks(q, asked, kg):
    """[F627] '표준현장실습1 … 그게 몇 주짜리였죠?' — 편성표 실기 칸의 단위가 주인 과목."""
    if not re.search(r'몇\s*주|기간|얼마\s*동안|며칠|몇\s*(?:달|개월)', q): return {}
    out = {}
    for name in (asked or {}).get('과목') or {}:
        node = next((n for n in kg.courses.values() if n['name'] == name), None)
        v = next((f['value'] for f in (node or {}).get('facts') or [] if f.get('label') == '실기' and isinstance(f.get('value'), dict) and f['value'].get('unit') == 'WEEK'), None)
        if v: out[name] = '%s주' % G._num(v['amount'])
    return {'실습 기간(편성표 실기 칸)': out} if out else {}


_REST = re.compile(r'(?:거기|그\s*중|이\s*중|여기|저기|그\s*(?:과목|목록))(?:서|에서|에|들)?(?:\s*(?:에서|중에서?))?\s*(?:내가|제가|나는|저는|나|저)?\s*(?:아직\s*)?(?:안|못)\s*(?:들은|들었|이수한|한)|(?:거기|그\s*중|이\s*중)\S*\s*\S{0,6}\s*(?:이수하지|듣지)\s*않은')


def rest_of(q, answer, courses, kg):
    """[F631] '4학년 2학기에 열리는 전선 뭐있어' → '거기서 내가 안들은거만' — 바로 앞 답이 든 과목을 이수 내역과 맞춰 들은 것·지금 듣는 것·듣지 않은 것으로 가른다."""
    if not answer or not _REST.search(q) or re.search(r'[1-4]\s*학년|[12]\s*학기|전공|교양|전필|전선|영역', q): return {}
    left, found = _flat(answer), []
    for n in sorted(kg.courses.values(), key=lambda n: -len(_flat(n['name']))):
        k = _flat(n['name'])
        if len(k) >= 3 and k in left: found.append((left.index(k), n)); left = left.replace(k, '·' * len(k))
    found = [n for _, n in sorted(found, key=lambda t: t[0])]
    if not 2 <= len(found) <= 30: return {}
    had, now, no = [], [], []
    for n in found:
        mine = [c for c in courses if c.get('학수번호') == n['attrs'].get('code') or _flat(c.get('과목명')) == _flat(n['name'])]
        (had if any(_PASSED(c) for c in mine) else now if any(not (c.get('성적') or '').strip() for c in mine) else no).append(n['name'])
    say = lambda v: '%d과목%s' % (len(v), ': ' + ', '.join(v) if v else '')
    return {'바로 앞 답에서 든 과목 가운데': {'듣지 않은 과목(답)': say(no), **({'지금 듣고 있어 듣지 않은 것으로 세지 않는 과목': say(now)} if now else {}), '이미 이수한 과목': say(had)}}


def balance(q, asked):
    """'균교 12학점 채웠으니까 그건 끝이지' — 학점 줄만 옮기고 빈 영역을 빠뜨리던 것."""
    rows = (asked or {}).get('요건') or {}; a, b = (str((rows.get(k) or {}).get('지금') if isinstance(rows.get(k), dict) else rows.get(k) or '') for k in ('균형교양 학점', '균형교양 영역'))
    if re.search(r'더\s*(?:들|하|채)|면(?![가-힣])', q) or not re.search(r'균형\s*교양|균교', q) or not re.search(r'끝|다\s*(?:채|됐|된|한|했)|충족|완료|해결|됐(?:지|네|죠|나)|된\s*거', q) or '| 충족' not in a or '부족' not in b: return {}
    miss = re.search(r'빠진 영역 ([^|]+)', b)
    return {'균형교양을 다 채웠는지': '아직 아님 — 12학점 기준은 채웠지만 네 영역 모두에서 1과목 이상이어야 하는데 %s 과목이 없음' % (miss[1].strip() + ' 영역' if miss else '빠진 영역의')} if miss else {}


def level_plan(q, before, courses, adm, kg):
    """'1학년 표준 학점 배분이랑 비교하면 저 많이 들은 편이에요?' — 16쪽 학점배분구조표의 그 학년 합과 이 학생이 그 학년에 취득한 학점."""
    kind = next((k for k in ('전공', '교양') if k in q), ''); more = re.fullmatch(r'\s*(?:그럼|그러면)?\s*(전공|교양)(?:만|은|는|으로|쪽)\S{0,2}(?:\s*(?:보면|따지면|치면)\S{0,2})?\s*[?？.!~]*\s*', q)
    if more and '배분' in before: q = '%s %s' % (before, kind)      # '전공만 보면요?'
    lv = set(re.findall(r'([1-4])\s*학년', q)); plan = GL._plan_of(kg, next(r[2] for r in GL._KIND_ROWS if r[0] == kind)) if kind else GL._plan(kg)
    if len(re.findall('전공|교양', q)) > 1: return {}
    if '배분' not in q or not re.search(r'비교|견주|보다|많|적(?:게|은|나|어)|맞게|편(?:이|인)', q) or len(lv) != 1 or re.search(r'학기|전필|전선|기초|균형', q) or not adm or len(plan) != 8: return {}
    y = int(next(iter(lv))); real = sorted({(int(c['년도']), str(c.get('학기'))) for c in courses if str(c.get('년도') or '').isdigit() and str(c.get('학기')) in ('1', '2')})
    at = [(int(adm) + y - 1, '1'), (int(adm) + y - 1, '2')]
    if [r for r in real if r[0] <= at[0][0]] != [(int(adm) + i, t) for i in range(y) for t in '12']: return {}
    got = sum(float(c.get('학점') or 0) for c in courses if str(c.get('년도')) == str(at[0][0]) and _PASSED(c) and kind in str(c.get('이수구분') or '')); a, b = plan[2 * y - 2:2 * y]; d = got - a - b
    return {'%d학년 %s학점 배분표(원문 16쪽)와 견줌' % (y, kind + ' ' if kind else ''): '배분표 1학기 %s + 2학기 %s = %s학점 | 이 학생이 %d학년(%d년)에 취득한 %s학점 %s학점 | %s' % (G._num(a), G._num(b), G._num(a + b), y, at[0][0], kind + ' ' if kind else '', G._num(got), '배분표와 같음' if not d else '배분표보다 %s학점 %s' % (G._num(abs(d)), '많음' if d > 0 else '적음'))}


def again(q, kg):
    """'그 F 받은 과목 다시 들으면 앞의 건 어떻게 돼요?' — 재수강하면 앞의 기록이 어떻게 되는지."""
    if not re.search(r'다시\s*(?:들|이수|수강)|재수강', q) or not re.search(r'(?:앞|전|원래|처음|기존|먼저|예전|옛|그\s*[A-F])\S*\s*(?:들은\s*|받은\s*)?(?:의\s*)?(?:건|거|것|게|기록|성적|학점|점수)\S{0,2}\s*(?:어떻게|어케|어찌|없어|남|삭제|지워|사라)', q): return {}
    if not any(c.get('관계') == '중복 계산' and c.get('값') is False and '재수강' in str(c.get('세부')) for c in kg.claims.get('RU.GE_RETAKE') or []): return {}
    return {'재수강하면 앞의 이수 기록': '먼저 이수한 과목은 삭제되고 학점은 중복해서 세지 않음(새로 이수한 것만 셈). 평점이나 성적표에 앞의 성적이 어떻게 남는지는 원문·학사담당자 답변에 없음'}


READ = (('바로 앞 답에서 든 과목 가운데', '%s — 바로 앞 답에서 든 과목 가운데 이 학생이 아직 듣지 않은 과목만 알려 달라는 것'), ('편성된 학년·학기', '%s — 그 과목들이 각각 몇 학년 몇 학기에 편성된 과목인지 묻는다'), ('균형교양을 다 채웠는지', '%s — 균형교양 요건(12학점과 네 영역)을 모두 끝냈는지 묻는다'),
        ('학점 배분표(원문 16쪽)와 견줌', '%s — 이 학생이 그 학년에 취득한 학점이 배분표보다 많은지 적은지 묻는다'), ('재수강하면 앞의 이수 기록', '%s — 재수강하면 먼저 이수한 기록이 어떻게 되는지 묻는다'))


def cells(kg, q, read, before, courses, adm, asked, answer=''):
    """→ (물은 항목에 더할 칸, 바꿀 풀이 또는 None)"""
    out = {**rest_of(q, answer, courses, kg), **placed(q, before, courses, kg), **weeks(q, asked, kg), **balance(q, asked), **level_plan(q, before, courses, adm, kg), **again(q, kg)}
    return out, next((t % q.strip() for k in out for w, t in READ if w in k), None)
