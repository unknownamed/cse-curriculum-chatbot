"""[12-24 재검토 일반질문-1] 부전공·복수전공·연계·융합전공 학생의 요건을 묻는 질문이 단일전공 값으로 단정되던 것.
고르기가 고른 항목의 전공유형이 이 교육과정에 적용되지 않는 것뿐이면(그래프의 적용 범위) 처리 방식을 범위 밖 안내로 정한다. 고르기 요청은 그대로다.
  - 질문 글에 적용되는 전공유형의 이름(그래프에서 읽음 — '단일전공')이 있으면 견주어 묻는 것이라 두지 않는다.
  - 질문 대상이 본인 기록·둘 다이면 본인 값까지 안내로 끝나지 않게 두지 않는다.
이미 본 1,625턴에서 이 항목을 고른 32턴은 정답이 모두 범위 밖 안내였고, 그중 9턴이 단일전공 값으로 답하고 있었다."""


import re


def _flat(x):
    return ''.join(str(x or '').split())


_NEED = re.compile(r'들어야|이수해야|이수하여야|채워야|필요|몇학점|이수하는')
_CAN_TAKE = re.compile(r'(?<!전공)(?<!전공을)(?:수강(?:신청)?|이수)(?:이|을|를)?(?:할수(?:있|없)|가능|불가|제한|금지)|들을수(?:있|없)')   # [12-26 F514] '경영 복전하면 경영학의이해 못 들어?' — 그 학생이 들을 수 있는지도 그 유형의 기준을 물은 말('복수전공을 이수할 수 있는지'처럼 그 전공유형 자체를 묻는 말은 아님)


def _long(kg, text):
    """[12-26 F513] '복전하는 사람도 졸논 들어야돼?'에 단일전공 요건을 그대로 적용함 — 이 교육과정에 적용되지 않는 전공유형의 줄임말(복전·부전, 그래프 이름에서)을 제 이름으로 푼 글."""
    out = str(text or '')
    for i, n in kg.nodes.items():
        if n['kind'] != '전공유형' or kg.applies(i): continue
        for x in re.findall(r'[가-힣]{2,3}', (re.search(r'\(([^)]*·[^)]*)\)', n['name']) or ['', ''])[1]):
            name = x if x.endswith('전공') else x + '전공'
            if len(name) <= 4: out = re.sub(r'(?<![가-힣])%s전(?!공)' % name[0], name, out)
    return out


_FOLK = r'(?:친구|선배|후배|동기|동생|언니|오빠|누나|형|애|사람|학생|분|생|자)(?:들|님)?'
_HEARD = r'(?:다|라|자|냐)(?:던데|는데|길래|더라|던|며|면서|고\s*(?:하|했|해|들|그))|(?:[된한간본온란]|있|없|이)대(?:요|서)?(?![가-힣])|래(?:요|서)(?![가-힣])'
_MYSELF = r'(?<![가-힣])(?:(?:나|저|우리|저희|본인)(?:는|도|은|한테|에게)?|난|전|우린|저흰|내가|제가|(?:컴공|컴퓨터\s*공학과|단일\s*전공)\S{0,3})(?![가-힣])'


def _our_side(kg, text):
    """[12-26 F513·F514] 넓힌 판단이 단일전공 학생이 자기 경우를 묻는 말에 걸리지 않게 — 그 전공유형을 하지 않는다는 말('복전 생각 없는데'·'복전하는 거 아니면'), 그 사람들만 되는지, 그 사람과 견주며 자기 쪽을 묻는 말('복전하는 친구는 …던데 나는?'), 그 사람이 전한 말이 맞는지('복전하는 선배가 …다던데 진짜야?')."""
    from . import general_fix as GX
    doing = r'\s*(?:을|를)?\s*(?:하고\s*있는|신청한|이수하는|하려는|하는|한|할|중인)?\s*'
    for m in re.finditer(GX.type_words(kg), text):
        rest, before = text[m.end():], text[:m.start()]
        if re.match(GX._NOT_TYPE, rest) or re.match(doing + r'(?:생각|계획|마음|예정|의향|관심)\S{0,2}\s*(?:없|아니|아닌|안)', rest) or re.match(doing + r'(?:거|것|건|게|경우|%s)(?:이|가|은|는|을|를)?\s*(?:아니|아닌|말고|빼고|제외|외에)' % _FOLK, rest): return True
        if re.match(doing + _FOLK + r'만(?![가-힣])', rest) or re.match(doing + _FOLK + r'(?:이|가)\s', rest) and re.search(_HEARD, rest): return True
        other = re.match(doing + _FOLK + r'(?:은|는|이|가|도|의|처럼|이랑|랑|하고|과|와|보다)?(?=\s)', rest); told = re.search(r'(?:친구|선배|후배|동기|동생|언니|오빠|누나|애)(?:들|님)?(?:은|는|이|가|도)\s+(?:\S+\s+)?$', before)
        if (other or told) and re.search(_MYSELF, rest[other.end():] if other else rest): return True
    return False


def _doing(kg, sel, utterance, wide=False):
    """[12-25 F320] '부전공 하면 그거 말고 또 뭐 들어야 돼요?'에 ※ 표시 묶음만 골라 부전공 학생의 요건으로 답함 — 풀이가 '(적용되지 않는 전공유형)을 할 경우 … 이수해야 하는지'이면 그 유형의 요건을 물은 것이다.
    표시(※)의 뜻이나 표시된 과목을 묻는 질문, 부전공을 그만둔 단일전공 학생의 질문은 두지 않는다."""
    raw = _long(kg, utterance) if wide else str(utterance or ''); read, q = _flat(sel.get('question_resolved')), _flat(raw)
    if re.search(r'표시|※|포기|중도|그만|취소', read + q) or not (_NEED.search(read) or wide and _CAN_TAKE.search(read)): return []
    too = re.search(r'(?<![가-힣])(?:저|나|본인)도(?![가-힣])|(?:컴공생|컴공\s*학생|컴퓨터공학과\s*(?:단일전공\s*)?학생|단일전공\s*(?:학생|생)|일반\s*학생)(?:도|이|가|은|는)', raw)   # [12-25 F352] '복수전공 하면 저는 전공 몇 학점 들어야 해요?'·'…하나도 빠짐없이'를 '부전공생만 듣는 과목을 저도?'와 같게 봐 단일전공 값을 답하던 것
    for i, n in kg.nodes.items():
        if n['kind'] != '전공유형' or kg.applies(i): continue
        for x in re.findall(r'[가-힣]{2,3}', (re.search(r'\(([^)]*·[^)]*)\)', n['name']) or ['', ''])[1]):
            name = x if x.endswith('전공') else x + '전공'; at = re.search(r'\s*'.join(name), raw)
            if re.search(name + r'(?:학생|생|자)?(?:이|가|을|를)?(?:아닌|아니|말고|제외|빼고|안하)', q) or too and at and 0 <= too.start() - at.end() <= 34 and not re.search(name + r'(?:을|를|으로|로)?(?:신청)?(?:하면|하려면|한다면|할때|하게되면|하고싶|하는데|하는중|하고있|했는데|했어|했거든|할건데|할거라|할거거든|할예정|하려는데|하려고|중인데|중이|신청했|신청할|합격|됐는데|된상태)', q) or re.search(name + r'(?:학생|생|자)?(?:이|가|을|를)?(?:아닌|아니|말고|제외|하지않)', read): continue   # [12-25 F345] '복수전공 아니면 전공 몇 학점 들어야 돼?'·'부전공생만 듣는 과목을 저도 들어야 해요?'는 단일전공 학생이 물은 말
            if name in q and (re.search(name + r'(?:을|를|으로|로)?(?:신청)?(?:한|하는|할|중인|했던)?(?:학생|생|자|이수자|신청자)(?:이|가|은|는|의|에게|도|들)', read) or re.search(name + r'(?:을|를|으로|로)?(?:할|하는|하면|하려면|한다면|이수할|이수하는|이수하면|이수하려면|신청할|신청하면)(?!지)', read) or re.search(name + r'(?:으로|로)[가-힣]{2,12}?(?:을|를)?(?:이수|신청|병행)?(?:할|하는|하면|하고있|하려면|한다면|중인)(?!지)', read)): return [i]   # [12-25 F338] '부전공생은 뭐 들어야 해요?'
    return []


_PERSON = re.compile(r'(?<![가-힣])([가-힣]{1,10}?)(?:학과|학부|과)\s*(?:에\s*)?(?:다니는\s*)?(?:친구|동기|선배|후배|동생|학생|학우|사람|애)(?:들|님|분)?\s*(?:도|은|는|의|한테도|한테는|에게도|에게는|경우)(?![가-힣])')


def _other_department(utterance):
    """[12-26 F384] 다른 학과 사람에게 요건·기준이 적용되는지 묻는 말인가 — '영문과 친구도 이 기준 똑같이 적용돼?'. 그 사람 말을 전하며 우리 쪽을 묻는 말('기계과 친구는 60이라는데 우리는?')은 아니다."""
    q = str(utterance or ''); m = _PERSON.search(q)
    if not m or re.search(r'컴퓨터|컴공|(?:우리|저희|본|같은|이|그|무슨|어느|어떤|몇|한)$|^(?:결|효|성|교|공|학|사|전|컴|울|본|자)$', m[1]): return False
    rest = q[m.end():]
    return bool(re.search(r'적용|들어야|이수해야|채워야|따야|필요|몇\s*학점|똑같|같은\s*(?:기준|조건|요건)|졸업\s*(?:요건|학점|조건)|면제', rest)) and not re.search(r'(?<![가-힣])(?:우리|저희|나|난|내|저|전|제|컴공|컴퓨터공학과)(?:는|은|도|가|이|한테|에게|의)?(?![가-힣])|(?:그러|라|다|냐|자)(?:던데|는데|길래|고\s*(?:하|했|해|들|그))|(?:대요|래요|대서|래서)', rest)


def _what_if(kg, utterance):
    """[12-26 F384] 이수 내역을 넣은 학생이 이 교육과정에 적용되지 않는 전공유형을 '하면' 무엇이 달라지는지 묻는 말의 그 유형 — '복전하면 이 남은 학점 줄어?'. 이미 하고 있다는 학생의 기록을 묻는 말은 판정하지 않는 길(grad_context.other_major) 그대로."""
    q = str(utterance or '')
    if re.search(r'포기|취소|그만|중도|표시|※|단일\s*전공', q): return []
    for i, n in kg.nodes.items():
        if n['kind'] != '전공유형' or kg.applies(i): continue
        for x in re.findall(r'[가-힣]{2,3}', (re.search(r'\(([^)]*·[^)]*)\)', n['name']) or ['', ''])[1]):
            name = x if x.endswith('전공') else x + '전공'; words = [r'\s*'.join(name)] + ([name[0] + '전'] if len(name) == 4 else [])
            m = re.search(r'(?<![가-힣])(?:%s)(?:으로|로|을|를|도|까지)?\s*(?:신청|시작|추가|병행|선택|이수|같이|함께|붙여서?)?\s*(?:하면|한다면|하게\s*되면|들어가면|신청하면|되면|붙이면|할\s*경우|하는\s*경우|할\s*때)' % '|'.join(words), q)
            if m and re.search(r'줄|달라|바뀌|변하|변해|늘|빠지|없어|면제|그대로|똑같|몇|얼마|어떻게|어케|어떡|안\s*(?:해|들|채)|필요|들어야|채워야|해야', q[m.end():]): return [i]
    return []


def notice(kg, sel, utterance):
    if sel.get('질문 대상') in ('본인 기록', '둘 다') and sel.get('route') in ('LOOKUP', 'NO_EVIDENCE', 'PERSONAL', 'CLARIFY'):
        found = _what_if(kg, utterance)
        if found: sel['other_type'] = {'원래 처리': sel['route'], '전공유형': [kg.nodes[i]['name'] for i in found], '하면': True}; sel['route'], sel['질문 대상'], sel['nodes'], sel['courses'] = 'OUT_OF_SCOPE', '규정', found, []
        return
    if sel.get('route') in ('LOOKUP', 'NO_EVIDENCE') and _other_department(utterance) and not any((kg.nodes.get(n) or {}).get('kind') == '규정' and (kg.targets(n, '대상 과목') or not kg.applies(n)) for n in sel.get('nodes') or []):   # 학과별 수강제한·야간학과 예외처럼 원문이 다른 학과를 말한 규정은 그대로 답한다
        sel['other_type'] = {'원래 처리': sel['route'], '전공유형': [], '다른 학과': True}; sel['route'] = 'OUT_OF_SCOPE'; return
    if sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE') or sel.get('질문 대상') in ('본인 기록', '둘 다'): return
    types = [i for i in sel.get('nodes') or [] if i in kg.nodes and kg.nodes[i]['kind'] == '전공유형']
    if not types: types = _doing(kg, sel, utterance) or ([] if _our_side(kg, str(utterance or '')) else _doing(kg, sel, utterance, wide=True))   # [12-26 F513·F514]
    if not types or any(kg.applies(i) for i in types): return
    from . import general_fix as GX   # [12-26 F346] '복수전공 안 하면 전공 몇 학점?'에 다른 전공유형 묶음을 함께 고른 것 — 하지 않는다고만 말했으면 단일전공 학생의 질문
    said = [m.end() for m in re.finditer(GX.type_words(kg), str(utterance or ''))]
    if said and all(re.match(GX._NOT_TYPE, str(utterance)[e:]) for e in said) and not GX.other_student(str(utterance)) and any(n in kg.nodes and n not in types and kg.applies(n) and kg.nodes[n]['kind'] == '요건' for n in sel.get('nodes') or []): sel['nodes'] = [n for n in sel['nodes'] if n not in types]; sel['뺀 전공유형'] = types; return
    dept = _flat(kg.curriculum.get('학과'))
    for i, n in kg.nodes.items():
        if n['kind'] != '전공유형' or not kg.applies(i): continue
        name = _flat(n['name'])
        if any(x and x in _flat(utterance) for x in (name, name.replace(dept, ''))): return
    sel['other_type'] = {'원래 처리': sel['route'], '전공유형': [kg.nodes[i]['name'] for i in types]}
    sel['route'] = 'OUT_OF_SCOPE'
