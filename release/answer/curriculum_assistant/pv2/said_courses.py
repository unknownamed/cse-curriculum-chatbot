"""[12-27 F585] 성적표 없이 채팅으로 이수했다고 말한 과목을 프로그램이 졸업요건에 넣어 셈한다(사용자 결정 12-27).
과목 이름은 그래프의 이름·확인된 줄임말로 하나에만 맞을 때만 받는다. 이수를 말한 토막에 알아듣지 못한 말이 하나라도 있으면 그 대화는 셈하지 않는다(틀린 값을 내지 않으려고).
값은 '말씀하신 과목 기준'이고, 말하지 않은 과목은 셈에 없다는 것을 함께 적는다. 규칙·기준값은 그래프에서 읽는다."""
import re
from decimal import Decimal
from . import general_fix as GX

KEY = '말씀하신 과목 기준 계산'
_JOIN = r'(?:이랑|랑|하고|이고|이며|와|과|은|는|이|가|을|를|도|만|까지|에서는|에서|으로|로|의|요|이요|인데|이야|야|예요|이에요|입니다|이랑은|정도)'
_DID = re.compile(r'(?:(?<![만힘])들었(?!었?나요?(?![가-힣])|어야|어도|더라면|다\s*생각|다고\s*(?:치|하면|해도|생각|나와|나오|되|돼|했|뜨|떠)|던|나(?![가-힣])|니(?![가-힣])|냐|는지|을|으면|다면|다\s*(?:치|쳐|가정|하면)|던)|이수했(?!나요?(?![가-힣])|어야|어도|더라면|다\s*생각|다고\s*(?:치|하면|해도|생각|나와|나오|되|돼|했|뜨|떠)|던|냐|는지|을|으면|다면|다\s*(?:치|쳐|가정|하면))|수강했(?!나요?(?![가-힣])|어야|어도|더라면|다\s*생각|다고\s*(?:치|하면|해도|생각|나와|나오|되|돼|했|뜨|떠)|던|냐|는지|을|으면|다면|다\s*(?:치|쳐|가정|하면))|끝냈(?!나|냐|는지|을|으면|다면)|들음(?!\s*(?:되|돼|된|안|끝))|이수함|수강함|(?:이수|수강)\s*완료(?!\s*(?:예정|못|안|하면|할|하려|하고\s*나면|되면|시))|(?<![가-힣])했(?=는데|어|습니다|고|음|거든|네요|지만)|(?:들은|이수한|수강한)\s*(?:게|거|것|과목)(?:이|가|도)?\s*(?:있(?=는데|어요|습니다|음|거든|지만|고)|누락|빠졌|빠져|안\s*(?:떠|뜨|떴|보|나오|나와|올라)))[가-힣]*')
_LISTED = re.compile(r'(?:(?:지금까지|여태까지|여태|현재까지|이미|제가|내가|저는|난|나는|저|나)\s*)*(?:들은|이수한|수강한)\s*(?:과목|거|것|건|게|전공|전필|전선|교양|균교|기교|수업)(?:들)?(?:은|는|이|가)?\s*[:：]?\s*')
_FILL = re.compile(r'(?:(?:빠뜨렸|깜빡했|빼먹었)(?:네요|어요|는데|네|어)|(?:20)?\d\d\s*학번|복학생|재학생|(?:(?:여름|겨울)\s*)?방학\s*(?:때|에|동안)|(?:성적표|성적|이수\s*내역|내역|여기|목록|거기)(?:에는|에|엔|에선|에서)?\s*(?:아직\s*)?(?:없는데|없지만|없어도|없|안\s*(?:나와\s*있|나오|나왔|떴|뜨|보이|올라왔|올라갔|찍혔|적혔|들어갔)(?:는데|지만)|빠졌는데|빠져\s*있는데|누락됐는데|누락되었는데|누락돼\s*있는데|안\s*(?:떠|뜨)\s*있는데)|분명(?:히)?|확실히|틀림없이|진짜(?:로)?|사실|실은|추가로|따로|더|지금까지|여태까지|여태|현재까지|현재|지금|이미|벌써|일단|우선|그리고|또|및|그럼|근데|아|음|어|네|응|ㅇㅇ|저는|저도|저|제가|나는|나도|난|나|내가|전|다|모두|전부|각각|이렇게|요렇게|이거|총|딱|만|과목|수업|강의|안녕하세요|안녕|이번에|작년에|재작년에|저번에|(?:지난|저번|이번)\s*학기(?:에|까지)?|[1-4]\s*학년\s*(?:때|에|까지)?|[12]\s*학기\s*(?:때|에|까지)?|(?:하나|둘|셋|넷|한|두|세|네|다섯|[1-9])\s*(?:개|과목)?|(?:20)?26\s*학번|컴공|컴퓨터공학과|신입생|전공\s*필수|전공\s*선택|전공|전필|전선|교양|균형\s*교양|균교|균형|기초\s*교양|기교|기초|확대\s*교양|확교|확대|중에|중|에서|영역|쪽|인데|이고|이에요|이야|예요|입니다|이요|요)')
_STOP = re.compile(r'친구|선배|후배|(?<![가-힣])(?:우리\s*)?(?:동기|형|누나|오빠|언니|동생|걔|얘)(?=[은는이가도의들한]|\s)|룸메|애들|사람|편입|(?<!도)전과|재입학|복수\s*전공|부전공|복전|연계|융합\s*전공|타\s*과|타\s*학과|다른\s*(?:과|학과)|재수강|철회|취소|포기|낙제|(?<![A-Za-z])[Ff]\s*(?:받|맞|떴|나|였|여서|예요|이에요|학점)|드[랍롭]|과락|그만\s*[두뒀]|청강|학점[은을이]?\s*(?:도\s*)?못\s*(?:받|땄)|남친|여친|정정|아니다|아니\s|잘못\s*(?:말|썼)|만약|(?<!기업)가정|계절\s*학기|교환\s*학생')
_LEFT = re.compile(r'남[았은는아]|부족|모자|빠[졌진]|빼먹|채[웠우워]|더\s*(?:필요|들|이수|해)|뭐(?:가|를)?\s*(?:더|필요|안)|뭘|안\s*들|졸업|충족|얼마나|얼마\s*(?:더|나)|몇\s*(?:학점|과목|개)|끝|다\s*(?:된|됐|들은|한)')
_GROUP = re.compile(r'전공|전필|전선|교양|균교|기교|균형|기초|필수|선택|과목|수업|학년.*다')
_COUNT = re.compile(r'(하나|둘|셋|넷|다섯|한|두|세|네|[1-9])\s*(?:개|과목)'); _NUM = {'하나': '1', '한': '1', '둘': '2', '두': '2', '셋': '3', '세': '3', '넷': '4', '네': '4', '다섯': '5'}
_CLAIM = re.compile(r'(?:전공|전필|전선|교양|균교|기교|필수|선택)[^.?!\n]{0,8}(?:다|모두|전부|\d+\s*학점|\d+\s*과목)\s*(?:채웠|땄|끝냈|끝났)(?:어요|어|습니다|고|는데|음|지만)(?!요?\s*\?)|(?:하나|한\s*과목|\d\s*(?:과목|개))만\s*남았(?!\s*(?:나|는지)|[가-힣]*\s*\?)')
_OLD = re.compile(r'(?<!\d)(?:20)?(?=\d\d\s*(?:학번|년도?(?:에)?\s*입학)|(?<=학번은 )\d\d|(?<=학번이 )\d\d)(\d\d)(?!\d)')
# [12-27 F590] 반박 검토(check/p33/반박)에서 깨진 읽기: 가정·묻는 말·부정·정정·모르는 과목·묶음만 말한 것은 셈하지 않는다
_flat = lambda t: re.sub(r'\s+', '', str(t))
_n = lambda v: format(Decimal(v).normalize(), 'f')
_fact = lambda n, *ls: next((f['value'] for l in ls for f in n.get('facts') or [] if f.get('label') == l), None)


_FILL = re.compile(r'(?:한|두|세|\d+)\s*(?:번|회)(?:씩|이나|은)?|' + _FILL.pattern)   # [12-27 F613] '심층상담도 한 번 들었어요'
def _index(kg):
    if not hasattr(kg, '_said_index'):
        from .course_mentions import abbreviations
        names = {}
        for n in kg.courses.values():
            full = _flat(n['name']).lower(); names.setdefault(full, set()).add(n['name'])
            for x in {full.replace('ⅰ', '1').replace('ⅱ', '2').replace('ⅲ', '3'), re.sub(r'\([^()]*\)', '', full)} - {full}: names.setdefault(x, set()).add(n['name'])      # '대학영어1', 괄호를 뗀 이름(하나에만 맞을 때)
        for form, hits in abbreviations().items():
            real = {name for code, name in hits if code in kg.courses and kg.courses[code]['name'] == name}
            if len(real) == 1 and len(form) >= 2 and form.lower() not in names: names[form.lower()] = real
        area = {}
        for n in kg.courses.values():
            if _fact(n, '이수구분', '구분') == '기초교양' and _fact(n, '영역'): area.setdefault(_flat(_fact(n, '영역')).lower(), set()).add(n['name'])
        for a, only in area.items():   # [12-29] 과목이 하나뿐인 기초교양 영역 이름은 그 과목('미래설계 들었어' = 대학생활의설계)
            if len(only) == 1: names.setdefault(a, only)
        db = [n['name'] for n in kg.courses.values() if '데이타베이스' in n['name']]   # [12-29] '디비' = 데이터베이스
        if len(db) == 1:
            for k in ('디비', 'db', '디비개', '디비개론'): names.setdefault(k, {db[0]})
        for k in list(names): names.setdefault(k.replace('데이타', '데이터'), names[k])
        kg._said_index = {k: next(iter(v)) for k, v in names.items() if len(v) == 1}, {n['name']: n for n in kg.courses.values()}
    return kg._said_index


def _items(kg, text):
    """이수를 말한 토막 → 과목 이름들. 알아듣지 못한 말이 있으면 None."""
    from .short_names import more_suggestions
    names, _by = _index(kg); t, out, i = str(text), [], 0
    sizes = sorted({len(k) for k in names}, reverse=True)
    while i < len(t):
        if not re.match(r'[가-힣A-Za-z0-9Ⅰ-Ⅹ]', t[i]): i += 1; continue
        hit = None
        for size in sizes:   # 띄어 쓴 이름도 한 이름으로('한국사의 이해')
            j, got = i, ''
            while j < len(t) and len(got) < size:
                if not t[j].isspace(): got += t[j]
                j += 1
            if len(got) == size and got.lower() in names and re.match(r'(?:%s)*(?:%s)?(?![가-힣A-Za-z0-9])' % (_JOIN, _DID.pattern), t[j:]): hit = names[got.lower()], j; break
        if hit and re.search(r'[1Ⅰ]$', re.sub(r'\([^()]*\)$', '', hit[0])) and re.match(r'(?:\s*[,·/&]\s*|\s+|(?:이랑|랑|와|과|하고)\s*)[2Ⅱ](?!\d|\s*(?:학|개|과목|년))', t[hit[1]:]): return None      # '대학영어1,2'의 둘째 과목을 말없이 빼지 않음
        if hit:
            if hit[0] not in out: out.append(hit[0])
            i = hit[1]; m = re.match(r'(?:%s)*(?![가-힣A-Za-z0-9])' % _JOIN, t[i:]); i += m.end() if m else 0; continue
        m = re.match(r'(?:%s)(?:%s)*(?![가-힣A-Za-z0-9])' % (_FILL.pattern, _JOIN), t[i:])
        if m: i += m.end(); continue
        w = re.match(r'[가-힣A-Za-z0-9Ⅰ-Ⅹ]+', t[i:]).group(0); short = {re.sub(r'\s*\([^()]*\)$', '', x) for v in more_suggestions(w, kg, {}).values() for x in v}
        if len(short) == 1 and next(iter(short)) in _by and sum(re.sub(r'(?:%s)$' % _JOIN, '', w) in _flat(n) for n in _by) < 2: out += [x for x in short if x not in out]; i += len(w); continue
        tail = re.sub(r'(?:%s)$' % _JOIN, '', w); end = [n for n in _by if len(tail) >= 3 and _flat(n).endswith(tail) and _flat(n) != tail] if sum(tail in _flat(n) for n in _by) == 1 else []      # [12-29] '그래픽스' — 이름의 뒷부분으로 하나뿐인 과목
        if len(end) == 1: out += [x for x in end if x not in out]; i += len(w); continue
        return None
    return out


_BUT = r'(?:만|은|는)?\s*(?:빼고는?|빼곤|말고는?|말곤|제외하고는?)\s*(?:나머지(?:는)?\s*)?'
_ALL_BUT = re.compile(r'^\s*(?:(?:저|전|나|난|제가|내가|일단|저는|나는)\s+)?(?:(?:전필|전공\s*필수)(?:\s*과목)?(?:들)?(?:은|는|을|를)?\s*(?P<a>[^,]+?)%s(?:다|모두|전부|싹)|(?P<b>[^,]+?)%s(?:전필|전공\s*필수)(?:\s*과목)?(?:들)?(?:은|는|을|를)?\s*(?:다|모두|전부|싹))\s*$' % (_BUT, _BUT))
def _all_but(kg, part):
    """[12-27 F613] '전필 과목은 졸업논문 빼고 다 들었고' → 말한 과목을 뺀 전공필수 모두. 뺀 과목을 끝까지 알아듣고 모두 전공필수일 때만."""
    m = _ALL_BUT.match(part)
    if not m: return None
    out, by = _items(kg, m['a'] or m['b']), _index(kg)[1]
    if not out or any(_fact(by[n], '이수구분', '구분') != '전공필수' for n in out): return None
    return [n['name'] for n in kg.courses.values() if _fact(n, '이수구분', '구분') == '전공필수' and n['name'] not in out]


_IF = re.compile(r'(?:^|[,.!\n])?\s*(?:(?:그럼|그러면|그러면은|이제|만약에?|혹시|여기서|거기에|여기에|앞으로|다음\s*학기에?|제가|내가)\s*)*(?P<x>[^,.!?\n]{2,40}?)\s*(?:(?:하나|둘|두\s*개|둘\s*다|다|만|더|까지|추가로)\s*)*(?:들으면|이수하면|듣고\s*나면|끝내면|추가하면)')
def supposed(kg, text, names):
    """[12-27 F613] '컴퓨터프로그래밍 들으면 이제 사회와문화만 남는 거죠?' — 말한 과목에 더해 앞으로 들을 과목. 이름을 끝까지 알아들을 때만."""
    m = _IF.search(str(text)); got = _items(kg, m['x']) if m else None
    return [n for n in got or [] if n not in names]


def told(kg, turns, any_year=False):
    """학생의 말 전부 → (이수했다고 말한 과목 이름들, 이번 말에서 새로 말했나). 셈하면 안 되는 대화는 None. any_year: 이전 학번 학생이 2026 기준 셈을 청한 대화."""
    got, now = [], False
    for at, turn in enumerate(turns):
        t = str(turn or ''); last = at == len(turns) - 1
        if _STOP.search(t) and (last or got or _DID.search(t) or _LISTED.search(t)): return None
        if not any_year and any(m.group(1) != '26' for m in _OLD.finditer(t)): return None
        if (got or _DID.search(t) or _LISTED.search(t)) and _CLAIM.search(t): return None
        if (got or _DID.search(t)) and re.search(r'[가-힣]{2,}(?:은|는|도)?\s*(?:패스|[ABCP][+0]?)\s*(?:했|받)', t): return None      # '컴구는 패스 받았어요'
        for sent in re.split(r'[.!\n~…]+|(?<=\?)', t):
            begin = 0; hits = []
            for m in _DID.finditer(sent):      # [F591] '심층상담도 작년에 했는데' — 과목 이름 바로 뒤에 온 '했'만
                if not m.group(0).startswith('했') or _items(kg, sent[hits[-1].end() if hits else 0:m.start()]): hits.append(m)
            for m in hits:
                part = sent[begin:m.start()]; begin = m.end()
                if re.match(r'\s*(?:안|못)\s*(?:들|이수|수강)|\s*말았', sent[m.end():]): return None      # '들었어 안 들었어?'
                rest = _all_but(kg, part)
                if rest and re.match(r'\s*(?:요)?\s*\?', sent[m.end():]): return None      # '전필은 운영체제 빼고 다 들었어?'는 묻는 말
                if rest: got += [x for x in rest if x not in got]; now = now or last; continue
                if re.search(r'빼고|말고|제외|외에|나머지|다고|라고|듣고\s*있|듣는\s*중|수강\s*중|\d\s*학점|(?:교양|전공|전필|전선)\s*\d', part): return None
                if away := re.search(r'(?:(?<![가-힣])아직\s*)?(?<![가-힣])(?:안|못|덜)\s*$', part):      # '알고리즘은 안 들었어' — 이수한 것으로 세지 않음
                    none = re.sub(r'아직|하나도|한\s*과목도|한\s*개도|전혀', ' ', part[:away.start()]); items = _items(kg, none)
                    if none != part[:away.start()] and any(re.search(p, none) and any(re.search(k, str(_fact(_index(kg)[1][x], '이수구분', '구분'))) for x in got) for p, k in ((r'전필|전공\s*필수', '전공필수'), (r'전선|전공\s*선택', '전공선택'), (r'전공(?!\s*(?:필수|선택))', '전공'), (r'교양|균교|기교', '교양'))): return None      # '전필은 하나도 안 들었는데' — 앞에서 말한 과목과 어긋나면 셈하지 않음
                    if items is None or set(items) & set(got): return None
                    continue
                items = _items(kg, part)
                if items is not None and (not items and _GROUP.search(part) or any(_NUM.get(x, x) != str(len(items)) for x in _COUNT.findall(part))): return None
                if items is None:
                    if _courses(kg, part) or not re.search(r'얘기|이야기|소문|소식|설명|조언|말씀|말을|음악|노래', part): return None      # 과목을 말했는데 끝까지 알아듣지 못함
                    continue
                if not re.search(r'거든요?$', m.group(0)) and re.match(r'\s*(?:요|죠|지)?\s*(?:(?:나|내가|저|제가)\s*)?\?', sent[m.end():]) or re.search(r'(?:지|죠|잖아)요?$', m.group(0)) and '?' in sent[m.end():m.end() + 2]: return None      # '나 운영체제 들었어?'는 묻는 말
                got += [x for x in items if x not in got]; now = now or bool(items) and last
            if not hits and got and re.search(r'빼|아직|듣는|듣고|들을(?!\s*수)|예정|(?<![A-Za-z])[Ff](?![A-Za-z])', sent) and {v for k, v in _index(kg)[0].items() if k in _flat(sent).lower()} & set(got): return None      # 말한 과목을 정정
            if hits and re.match(r'(?:%s|\s)*\S+도\s*(?:요)?\s*(?:$|했|땄|패스)' % _JOIN, sent[begin:]) and _courses(kg, sent[begin:]): return None      # '운영체제 들었어 알고리즘도'
            if not hits and not _LISTED.search(sent) and (_DID.search(t) or got) and (_items(kg, re.sub(r'(?:도요|이요|요)?\s*$|(?:은|는|도)?\s*(?:패스|했|땄|[ABCP][+0]?\s*받).*$', '', sent)) or []) and _courses(kg, sent) and not re.search(r'\?|남|뭐|언제', sent): return None      # 이수했다는 말 없이 적은 과목 줄
            if not hits and (m := _LISTED.search(sent)) and not re.search(r'(?:안|못|덜)\s*$', sent[:m.start()]) and not re.search(r'뭐|무엇|몇|어디|어떤|알려|보여', sent):
                items = _items(kg, sent[m.end():])
                if items is None: return None
                got += [x for x in items if x not in got]; now = now or bool(items) and last
    return got, now


def _courses(kg, text):
    names, _by = _index(kg); f = _flat(text).lower(); return any(len(k) >= 3 and k in f for k in names)


def attach(kg, note, sel, said, own=None):
    """작성 입력에 셈을 더한다 — 이번 말에서 이수한 과목을 말했거나, 앞에서 말한 뒤 남은 것·채웠는지를 묻는 질문만."""
    if not said or sel.get('route') in ('GUARD', 'OUT_OF_SCOPE'): return note
    if not own and str((sel.get('slots') or {}).get('admission_year') or kg.curriculum['연도']) != str(kg.curriculum['연도']): return note
    got = told(kg, said, bool(own))
    if not got or not got[0]: return note
    names, now = got; q = str(said[-1])
    from . import type_fix as TF
    if not now and not _LEFT.search(q) and not TF.goes_on(kg, said, names): return note
    if all(str(_index(kg)[1][n]['attrs'].get('credits')) in ('0', '0.0') for n in names): return note   # 0학점 과목만 말함(심층상담 횟수 등) — 학점으로 셈할 것이 없음
    from . import type_fix
    more = type_fix.supposed(kg, said, names)
    table = compute(kg, names + more, q + ' ' + str(sel.get('question_resolved') or ''))
    if table and more:
        all_ = table['이수했다고 말씀하신 과목']; table = {'기준': '%s. 앞으로 듣겠다고 한 %s을(를) 이수했다고 가정하고 함께 셈한 값' % (table['기준'], ', '.join(more)), '이수했다고 말씀하신 과목': all_[:len(names)], '이수한다고 가정한 과목': all_[len(names):], **{k: v for k, v in table.items() if k not in ('기준', '이수했다고 말씀하신 과목')}}
    if table and more: table = type_fix.verdict_first(table, more, q, kg)      # [12-29]
    return dict(note, **{KEY: table}) if table else note


def compute(kg, names, asked):
    from .general_fix import rows_of
    _i, by = _index(kg); cs = [by[n] for n in names]; val = lambda rid: kg.nodes[rid]['attrs']['value']
    if not all(r in kg.nodes for r in ('R.MAJOR.REQ', 'R.MAJOR.ELECT57', 'R.MAJOR.TOTAL', 'R.GE.MIN', 'R.GE.CAP', 'R.GE.BAL', 'R.GE.BASIC', 'R.GRAD.TOTAL')): return None
    kind = lambda n: _fact(n, '이수구분', '구분'); cr = lambda n: Decimal(str(n['attrs'].get('credits') or 0)); of = lambda k: [n for n in cs if kind(n) == k]; tot = lambda ns: sum(map(cr, ns), Decimal(0))
    say = lambda t: bool(re.search(t, asked)); rows = []
    def row(name, need, have, **more):
        gap = max(Decimal(0), Decimal(need) - have); rows.append(dict({'요건': name, '기준': '%s학점 이상' % _n(need), '말씀하신 과목으로 채운 학점': _n(have), '결과': '충족' if not gap else '%s학점 부족' % _n(gap)}, **more))
    whole = say(r'졸업(?!\s*논문)|전체|총\s*(?:학점|몇)|130'); req, elect = of('전공필수'), of('전공선택'); ge = [n for n in cs if str(kind(n)).endswith('교양')]
    if req or whole or say(r'전필|전공\s*필수|전공'):
        rest = [n for n in kg.courses.values() if kind(n) == '전공필수' and n not in req]
        row('전공필수', val('R.MAJOR.REQ'), tot(req), **{'말씀하신 전공필수': [n['name'] for n in req], '말씀하지 않은 전공필수(모두 들어야 함)': ['%s(%s학점)' % (n['name'], _n(cr(n))) for n in rest]})
        if rest: rows[-1]['결과'] = ('학점은 모두 채움(충족); 학점과 별개로 %s 이수만 남음' % ', '.join('%s(%s학점)' % (n['name'], _n(cr(n))) for n in rest)) if tot(req) >= val('R.MAJOR.REQ') else '말씀하지 않은 %d과목 %s학점이 남음' % (len(rest), _n(tot(rest)))   # [12-27 F613] 0학점 과목만 남음
    if elect or whole or say(r'전선|전공\s*선택'): row('전공선택', val('R.MAJOR.ELECT57'), tot(elect), **{'말씀하신 전공선택': [n['name'] for n in elect]})
    if whole or say(r'전공(?!\s*(?:필수|선택))') or req and elect: row('전공 합계', val('R.MAJOR.TOTAL'), tot(req + elect))
    bal, basic = of('균형교양'), of('기초교양'); area = lambda n: _fact(n, '영역'); every = lambda k: list(dict.fromkeys(area(n) for n in kg.courses.values() if kind(n) == k and area(n)))
    if bal or whole or say(r'균교|균형'):
        miss = [a for a in every('균형교양') if a not in {area(n) for n in bal}]; row('균형교양', val('R.GE.BAL'), tot(bal), **{'영역별 말씀하신 과목(영역마다 1과목 이상)': {a: [n['name'] for n in bal if area(n) == a] or '없음' for a in every('균형교양')}})
        if miss: rows[-1]['결과'] = '%s; 빠진 영역 %s' % (('학점은 충족' if tot(bal) >= val('R.GE.BAL') else rows[-1]['결과']), ', '.join(miss))
    if basic or whole or say(r'기교|기초\s*교양'):
        need = {}
        for a, rid in (('미래설계', 'R.GE.BASIC.FUTURE'), ('AI융합기초', 'R.GE.BASIC.AI'), ('열린사고와표현', 'R.GE.BASIC.WRITING'), ('글로벌의사소통', 'R.GE.BASIC.ENGLISH')):
            if rid not in kg.nodes: return None
            have = tot([n for n in basic if area(n) == a]); need[a] = (Decimal(val(rid)), have, [n['name'] for n in basic if area(n) == a])
        more = [(a, h - v) for a, (v, h, _c) in need.items() if h > v]   # [12-29] 한 영역에서 기준보다 더 들은 학점(대학영어 둘 등)은 교양을 더 들은 것 — 기초교양 9학점에는 기준만큼만 셈
        row('기초교양', val('R.GE.BASIC'), tot(basic) - sum((d for _a, d in more), Decimal(0)), **{**({'기준보다 더 들은 학점': ', '.join('%s %s학점은 교양을 더 들은 것으로 교양 잔여학점에 셈' % (a, _n(d)) for a, d in more)} if more else {}),'영역별': {a: '충족 — %s' % ', '.join(c) if h >= v else '%s학점 부족' % _n(v - h) for a, (v, h, c) in need.items()}})
    if whole or say(r'(?<!기초)(?<!균형)(?<!확대)(?<!기초\s)(?<!균형\s)(?<!확대\s)교양') or len({kind(n) for n in ge}) > 1: row('교양 합계', val('R.GE.MIN'), tot(ge), **({'덧붙임': '졸업학점으로는 %s학점까지만 인정' % val('R.GE.CAP')} if tot(ge) > val('R.GE.CAP') else {}))
    if whole: row('졸업학점', val('R.GRAD.TOTAL'), min(tot(ge), Decimal(val('R.GE.CAP'))) + tot(req + elect))
    if not rows: return None
    done = whole and all(r['결과'] == '충족' for r in rows)
    out = {'기준': '%s 교육과정, 말씀하신 과목만 셈함' % kg.curriculum['연도'], '이수했다고 말씀하신 과목': ['%s(%s%s, %s학점)' % (n['name'], kind(n), ' ' + area(n) if area(n) else '', _n(cr(n))) for n in cs], '요건별': rows, '셈에 없는 것': '말씀하지 않은 과목은 들었는지 알 수 없어 넣지 않음 — 답에 "말씀하신 과목 기준"이라고 밝힘'}
    if done: out['결론'] = '말씀하신 내용이 맞다면 위 요건은 모두 충족(졸업 확정은 아님). 졸업 잔여학점 %s학점은 기준을 넘긴 교양·전공 학점으로 채운 것으로 셈함. %s' % (val('R.GRAD.REMAIN'), GX.USUAL)
    return out


# ── [12-27 F586] 이전 학번 학생이 2026 기준으로 계산해 달라고 청함(사용자 결정 12-27: 계산해 주되 실제 적용 기준은 다를 수 있다고 밝힘) ──
NOTICE = '계산 기준 안내'
_NEW = r'(?:(?:(?<!\d)(?:20)?26\s*(?:학번|학년도|년도|년)?|올해|금년|이번\s*(?:년도|연도)|최신|새로운|새)\s*(?:신입생(?:들)?|입학생(?:들)?)?\s*(?:거|꺼|것)?\s*(?:의\s*)?(?:(?:교육|교과)\s*과정|졸업\s*(?:요건|기준)|요건|기준)\s*(?:기준)?|(?:(?:20)?26\s*(?:학번|학년도|년도)?|올해|최신)\s*(?:거|꺼|것|걸|껄))\s*(?:으로|로|대로|에\s*맞춰서?|에\s*맞게)'
_AS26 = r'(?<!\d)(?:20)?26\s*(?:학번|학년도|년도|년)?\s*(?:(?:교육|교과)\s*과정|졸업\s*(?:요건|기준)|요건)?\s*(?:기준)?\s*이?라(?:고)?\s*(?:치|가정하|생각하)(?:고|면)'      # '26 기준이라고 치고'
# [12-27 F634] '2026학번으로 치고 판정해달라'·'26으로 가정하고'·'2026학번 기준 판정'·'2026학번이었으면 졸업 돼?' — 학번 자체를 바꿔 셈해 달라는 말(적용·변경이 되는지를 물은 말은 뺌)
_Y26 = r'(?:(?<!\d)(?:20)?26\s*(?:학번|학년도|년도|년)?(?:\s*(?:신입생|입학생|학생))?)'
_DO = r'(?:판정|계산|셈|비교|따져|확인|체크|돌려|봐\s*(?:줘|주|도|봐)|해\s*(?:줘|주세|주라|달|봐))'
_AS_COHORT = (_Y26 + r'\s*(?:(?:교육|교과)\s*과정|(?:졸업\s*)?(?:요건|기준))?\s*(?:인\s*(?:걸|거|것)(?:으)?로|이?라고|이?라|으로|로)\s*(?:그냥\s*|한번\s*|좀\s*)?(?:쳐|치|친|가정|간주|생각|여기|여겨|놓고|두고|하고|해서|바꿔\s*(?:서\s*)?(?:계산|판정|봐))'
              r'|' + _Y26 + r'\s*(?:으로|로)\s*(?:(?:그냥|한번|좀|다시|내|제|졸업\s*(?:요건|판정|여부)|요건|성적표|충족\s*여부)\S{0,2}\s*){0,3}' + _DO +
              r'|' + _Y26 + r'\s*(?:(?:교육|교과)\s*과정|(?:졸업\s*)?(?:요건|기준))\s*(?:기준\s*)?(?:(?:그냥|한번|좀|다시|내|제|졸업\s*(?:요건|판정|여부)|성적표|충족\s*여부)\S{0,2}\s*){0,3}(?:판정|계산|셈|비교|따져|돌려|봐\s*(?:줘|주)|해\s*(?:줘|주세|주라|달))'
              r'|' + _Y26 + r'(?:이었으면|이었다면|이였으면|이였다면|였으면|였다면|이면|이라면|이라\s*(?:하|치)면|면)(?=[^.!?\n]*(?:졸업|요건|부족|모자|남[았는아은]|충족|채[웠운우]|판정|계산))')
_LEFT26 = _Y26 + r'\s*(?:(?:교육|교과)\s*과정|(?:졸업\s*)?(?:요건|기준))\s*(?:기준\s*)?(?:으로|로)?(?:(?!적용|바뀌|갈아|변경|옮|따라야|선택할|신청)[^.!?\n]){0,25}?(?:남[았은는]|부족|모자|모잘|빠[진졌]|더\s*(?:들|이수|채))'
_ASK26 = re.compile(_LEFT26 + '|' + _AS26 + '|' + _AS_COHORT + '|' + _NEW + r'(?:(?!적용|졸업할|바뀌|갈아|변경|옮|따라야|선택할|신청)[^.!?\n]){0,20}?(?:계산|봐\s*(?:줘|주|도|봐)|보면|치면|따지면|따졌|따져|비교|판정|다시|해\s*(?:줘|주세|봐))')
_MAY_ASK = re.compile(r'(?:보면|봐도|따지면|치면|하면|계산하면|비교하면)\s*(?:되|돼|맞|괜찮)(?!\s*(?:게|도록))|(?:계산|판정|비교)?해도\s*(?:되|돼|괜찮)|(?:계산|판정)(?:이|을)?\s*(?:되나|되는|돼요|하나요|받)|하는\s*(?:게|거|건가)\s*(?:맞|예|가|야)?|(?:해|봐)야\s*(?:하|해|되|돼)|주는\s*(?:거|건)|바뀌')   # '26 기준으로 보면 되는 거야?' — 그 기준이 적용되는지 묻는 말
_STILL = re.compile(r'부족|모자|모잘|모질|130|남[았은]|채[웠우워]|졸업(?!\s*(?:논문|요건\s*어떻|인증|시험))|충족|더\s*(?:들|이수|필요)|뭐가\s*(?:없|빠)')
_GIVES = re.compile(r'\d+\s*학점\s*(?:더\s*|도\s*)?(?:있|추가)(?!나|냐|니|는지|어요?\s*\?)|^\s*(?:응|네|넵|ㅇㅇ|웅)(?![가-힣])|\d+\s*(?:학점)?\s*(?:이요|이에요|이야|요)(?![가-힣])|(?:들었|이수했|수강했|땄)(?!는지|나|냐|니|을|으면|다면|던)(?![^.!?\n]{0,6}\?)')      # '운영체제랑 알고리즘은 들었어요'(묻는 말은 빼고)
_OWN_BACK = re.compile(r'(?:내|제|원래|본인|우리)\s*(?:학번|기준|교육\s*과정)|입학\s*(?:년도|연도)|원래대로|실제(?:로)?\s*(?:저|제|나|내)|진짜\s*(?:제|내)|적용되는')


_NOT26 = re.compile(_NEW + r'(?:(?!줘|주세|학번|내\s|제\s)[^.!?\n]){0,12}?(?:말고|하지\s*말|아니라|됐고)')
_RULE = re.compile(r'몇\s*(?:학점|과목|학년)|달라[졌지]|(?:학점|과목)\s*맞')
_MINE = re.compile(r'남[았는아은]|부족|모자|모잘|모질|더|(?<![가-힣])(?:저|제|나|내|난|전)(?:가|는|도|\s)')
_OTHER = re.compile(r'(?:친구|동생|선배|후배|동기|형|누나|언니|오빠)\S*\s*(?:(?:20)?26\s*학번)')
def asks_current(turns):
    """이번 말이 자료 연도(2026) 기준으로 셈해 달라고 하는가. 바로 앞(두 번 안)에서 청하고 이번에 학번·기준을 다시 말하지 않은 이어 묻기도 같다."""
    for k, t in enumerate(reversed([str(x or '') for x in turns][-3:])):
        if _NOT26.search(t) or _OTHER.search(t) or _ASK26.search(t) and _RULE.search(t) and not _MINE.search(t): return False
        if _ASK26.search(t) and not (_MAY_ASK.search(t) and not re.search(r'안\s*(?:되|돼)', t)): return True
        if not k and not _STILL.search(t) and not _GIVES.search(t): return False      # 이어 묻기는 남은 것·채웠는지를 묻거나, 셈할 학점·과목을 알려 줄 때만
        if _OWN_BACK.search(t) or _OLD.search(t) or re.search(r'(?<!같은 )(?<!그 )(?<!이 )기준|교육\s*과정|친구|선배|후배', t): return False
    return False


_BACK = re.compile(r'(?:내|제|원래|본인)\s*(?:학번|기준|교육\s*과정)(?:\s*(?:기준|교육\s*과정))?\S{0,2}\s*(?:으로|로)|원래대로|(?<!\d)(?:20)?26\s*(?:학번|년도?|학년도)?\s*말고')      # 본인 학번 기준으로 되돌려 달라는 말


def keeps_current(turns):
    """[12-27 F634] 성적표 대화: 앞에서 청한 것이 이번에도 이어지는가 — 물리거나(내 학번 기준·2026 말고) 본인에게 적용되는 기준·경과조치를 물은 말이면 아님."""
    turns = [str(x or '') for x in turns]; now = turns[-1] if turns else ''
    if asks_current(turns): return True
    if _ASK26.search(now) or _NOT26.search(now) or _OWN_BACK.search(now) or _OLD.search(now) or _OTHER.search(now) or re.search(r'교육\s*과정|경과|소급|친구|선배|후배', now): return False
    for t in reversed(turns[:-1]):
        if _NOT26.search(t) or _BACK.search(t) and not _ASK26.search(t): return False
        if _ASK26.search(t) and not _OTHER.search(t) and not (_MAY_ASK.search(t) and not re.search(r'안\s*(?:되|돼)', t)): return True
    return False


def asked_before(state, turns):
    """[12-27 F634] 이 대화에서 이미 자료 연도 기준 계산을 청했거나 물렸으면 다시 권하지 않는다."""
    return ((state or {}).get('transcript') or {}).get(FLAG) is True or any(_ASK26.search(str(t)) or _NOT26.search(str(t)) or _BACK.search(str(t)) for t in turns)


def by_button(state, turns):
    """화면에서 '2026 기준으로 계산'을 누르고 넣은 성적표. 이번 말이 본인 학번의 기준을 묻거나 물렸으면 아님."""
    if state['transcript'].get(FLAG) is not True: return False
    now = str((turns or [''])[-1] or '')
    if _ASK26.search(now): return True
    if _NOT26.search(now) or _OWN_BACK.search(now) or _OLD.search(now) or _OTHER.search(now) or re.search(r'경과|소급', now): return False
    back = next((k for k, t in enumerate(reversed(turns[:-1])) if _NOT26.search(str(t)) or _BACK.search(str(t))), None)
    again = next((k for k, t in enumerate(reversed(turns[:-1])) if _ASK26.search(str(t))), None)
    return back is None or again is not None and again < back


FLAG = '2026 기준으로 계산'


def as_current_state(kg, state, turns):
    """성적표 대화 → (셈에 쓸 성적표, 원래 학번 또는 None). 학번만 바꾼 사본이고 받은 성적표는 그대로 둔다."""
    if not isinstance(state, dict) or not isinstance(state.get('transcript'), dict): return state, None
    year, own = kg.curriculum['연도'], state['transcript'].get('admission_year')
    if type(own) is not int or own >= int(year) or not (by_button(state, turns) or keeps_current(turns)): return state, None
    out = dict(state, transcript=dict(state['transcript'], admission_year=year)); j = state.get('jolup')
    if isinstance(j, dict): out['jolup'] = dict(j, **{k: year for k in ('입학년도', '적용년도') if j.get(k)})      # [F634] 적용년도가 남아 '적용 교육과정이 2022학년도'로 멈추던 것
    return out, own


def as_current_slots(kg, sel, turns):
    """성적표 없는 대화 → 학번 때문에 2026 기준과 견주지 않던 것을 이번 셈에서만 푼다. 원래 칸은 sel['학번 칸']에 두었다가 대화 상태에 적을 때 되돌린다."""
    slots = sel.get('slots') or {}; own = slots.get('admission_year') or slots.get('curriculum_year')
    if sel.get('route') in ('GUARD', 'OUT_OF_SCOPE') or not own or str(own) == str(kg.curriculum['연도']) or not asks_current(turns): return None
    prior = kg.by_role('prior_students'); sel['학번 칸'] = {'slots': dict(slots), 'active_student_condition': sel.get('active_student_condition'), 'confirmed': sel.get('confirmed')}
    sel['slots'] = {k: v for k, v in slots.items() if k not in ('admission_year', 'curriculum_year') and not (k == 'student_type' and v == prior)}
    for k in ('active_student_condition', 'confirmed'): sel.pop(k, None)
    return own


def restore(sel):
    """답을 만든 뒤 대화 상태를 적기 전에 원래 학번 칸으로 되돌린다."""
    kept = sel.get('학번 칸')
    if kept: sel['slots'] = kept['slots']; sel.update({k: v for k, v in kept.items() if k != 'slots' and v is not None})
    return sel


def notice(kg, note, own, transcript=False):
    if transcript and own and not _ASK26.search(str(note.get('질문') or '')): return note   # [12-27 F634]
    if own and not any(k in note for k in ('이수 내역', '프로그램이 확정한 값', '말씀하신 과목 기준 계산')):   # 아직 셈할 학점·과목을 받지 못함
        y = kg.curriculum['연도']
        return dict(note, **{'질문 풀이': '학생(%s학번)은 이 챗봇이 %s 교육과정 기준으로 견주는 계산을 해 줄 수 있는지 묻는다. %s 교육과정이 본인에게 적용되는지를 묻는 말이 아니다. 답은 "해 줄 수 있다"이다' % (own, y, y),
            NOTICE: '이 챗봇은 학생이 이수한 학점이나 과목을 알려 주면 %s 교육과정 기준과 견주어 계산해 줌. 아직 학점·과목을 말하지 않아 셈한 값은 없음 — 첫 문장에 계산해 줄 수 있다고 답하고, 이수한 학점이나 과목을 알려 달라고 하며, 이 학생(%s학번)에게 실제로 적용되는 교육과정은 다를 수 있다고 한 문장으로 함께 적음' % (y, own)})
    if own and _ASK26.search(str(note.get('질문') or '')): note = dict(note, **{'질문 풀이': '%s 답의 마지막 문장에는 이 학생(%s학번)에게 실제로 적용되는 교육과정은 다를 수 있다고 적는다' % (str(note.get('질문 풀이') or '').rstrip('. ') + '.', own)})      # [F591] 안내 칸에만 두니 답에서 빠짐
    elif own and re.search(r'%s\s*(?:학년도\s*)?(?:교육\s*과정|기준)' % kg.curriculum['연도'], str(note.get('질문 풀이') or '')) and not re.search(r'적용(?:되|받|할)|%s\s*학번' % own, str(note.get('질문 풀이') or '')): note = dict(note, **{'질문 풀이': '%s 답의 마지막 문장에는 이 학생(%s학번)에게 실제로 적용되는 교육과정은 다를 수 있다고 적는다' % (str(note.get('질문 풀이') or '').rstrip('. ') + '.', own)})      # [12-27 F598] 고르기가 이미 그 기준으로 읽은 풀이('… 130학점을 채우는지')는 덮지 않음
    elif own: note = dict(note, **{'질문 풀이': "%s — 학생(%s학번)은 앞에서 %s 교육과정 기준으로 계산해 달라고 했고, 이번 말도 그 셈에 이어진다. 앞에서 말한 학점·과목과 이번에 말한 것을 모두 넣어 %s 기준으로 셈한 값으로 이번 말에 답한다" % (str(note.get('질문') or '').strip(), own, kg.curriculum['연도'], kg.curriculum['연도'])})
    return dict(note, **{NOTICE: '학생이 청한 대로 %s 교육과정 기준으로 셈한 값임. 이 학생(%s학번)에게 실제로 적용되는 교육과정은 다를 수 있음 — 답에 이 말을 한 문장으로 함께 적음' % (kg.curriculum['연도'], own)}) if own else note


# ── [12-27 F587] 성적표를 넣은 대화에서 성적표에 없는 과목도 이수했다고 말함(사용자 결정 12-27: 성적표 기준 값과 더한 값을 둘 다) ──
MORE = '성적표에 없는 과목을 더한 셈'


def _with(kg, state, names):
    """성적표에 과목을 이수한 것으로 더한 사본(받은 성적표는 그대로)."""
    from . import grad_clean
    _i, by = _index(kg); row = lambda n: {'년도': None, '학기': None, '이수구분': str(_fact(n, '이수구분', '구분')) + ('-' + re.sub(r'[·ㆍ・]', '', _fact(n, '영역')) if _fact(n, '영역') else ''), '학수번호': n['attrs'].get('code'), '과목명': n['name'], '학점': n['attrs'].get('credits') or 0, '설계학점': None, '성적': 'P'}
    base = state['transcript']; return grad_clean.state(kg, dict(state, transcript=dict(base, wagle_summary={}, courses=list(base.get('courses') or []) + [row(by[n]) for n in names]), jolup=None))


def _and_then(kg, note, sel, state, judged, new, b, a, show):
    """앞에서 성적표에 없는 과목을 이수했다고 말한 뒤 '이것도 끝나면'이라고 이어 물음 — 이름이 정확히 맞는 과목만, 앞에서 말한 과목과 함께 넣은 값을 적는다."""
    _i, by = _index(kg); acts = [r.get('가정') or {} for r in sel.get('물은 것') or [] if isinstance(r, dict) and r.get('연산') == '가정']; more = list(dict.fromkeys(str(n) for r in acts for n in r.get('더할 과목') or []))
    more = [next((k for k in by if _flat(k) == _flat(n)), None) for n in more]
    if not more or None in more or any(r.get('뺄 과목') or r.get('학점') for r in acts) or set(more) & set(new): return note
    codes = {by[n]['attrs'].get('code') for n in more}; base = state['transcript']; got = [c for c in base.get('courses') or [] if c.get('학수번호') in codes]
    if any(str(c.get('성적') or '').strip() for c in got): return note      # 성적이 이미 있는 과목(재수강 등)은 셈하지 않음
    free = dict(state, transcript=dict(base, courses=[c for c in base.get('courses') or [] if c.get('학수번호') not in codes])); end = judged(kg, _with(kg, free, new + more))
    if not end or len(end[1]) != len(judged(kg, _with(kg, free, new))[1]) + len(more): return note
    z = {r['요건']: r for r in end[0].get('요건별') or []}; rows = {k: '%s까지 모두 넣으면 %s — 그 전에는 성적표 기준 %s, %s까지만 넣으면 %s' % (', '.join(new + more), show(r), show(b[k]), ', '.join(new), show(a[k])) for k, r in z.items() if k in a and k in b and show(a[k]) != show(r)}
    if not rows: return note
    asked = note.get('물은 항목'); keep = {k: v for k, v in rows.items() if isinstance(asked, dict) and k in (asked.get('요건') or {})} or rows
    note = dict(note, **{'질문 풀이': "학생은 앞에서 성적표에 없는 %s 과목을 이미 이수했다고 말했고, 이번에는 %s까지 이수하면 %s 묻는다. %s 과목을 모두 넣어 셈한 값으로 답한다 — %s. 이 값에는 성적표에서 확인되지 않은 %s 과목이 들어 있다고 함께 적는다" % (', '.join(new), ', '.join(more), '%s이 얼마가 되는지만' % ', '.join(keep) if len(keep) < len(rows) else '이수 결과가 어떻게 달라지는지', ', '.join(new + more), '; '.join('%s은 %s' % (k, v) for k, v in keep.items()), ', '.join(new)), '물은 항목': {'요건': keep}})
    return dict(note, **{MORE: {'성적표에 없는데 이수했다고 말씀하신 과목': new, '이수한다고 가정한 과목': more, '답할 때': "이수 내역의 '성적이 아직 없는 과목을 모두 통과했을 때' 값은 말씀하신 과목이 빠진 값이라 쓰지 않음"}})


def _both(row, before, after, cell):
    """'물은 항목'의 한 요건을 두 값으로. 앞으로 들을 학점은 이름이 비슷한 요건(교양 학점·교양 잔여학점)과 섞이지 않게 붙어 있던 설명까지 두 값으로 옮긴다."""
    out, more = {'기준': row['기준'], '두 값': row['두 값']}, cell.get('앞으로 더 들어야 하는 학점') if isinstance(cell, dict) else None
    if more: out['앞으로 더 들어야 하는 학점'] = '성적표로는 %s학점, 말씀하신 과목까지 넣으면 %s학점%s' % (before.get('부족') or 0, after.get('부족') or 0, ''.join(re.findall(r'\(.*\)', str(more))[:1]))
    return out


def attach_more(kg, note, sel, said, state, judged, own=None):
    """성적표에 한 번도 없는 과목을 이수했다고 말했을 때만 판정을 한 번 더 돌려, 달라지는 요건의 두 값을 적는다."""
    if not said or sel.get('route') in ('GUARD', 'OUT_OF_SCOPE'): return note
    got = told(kg, said, bool(own))
    if not got or not got[0]: return note
    names, now = got; q = str(said[-1])
    if not now and not _LEFT.search(q): return note
    if re.search(r'성적표\s*(?:기준)?(?:으로|대로)만', q): return note      # 성적표 값만 청함
    _i, by = _index(kg); have = [(str(c.get('학수번호') or ''), _flat(c.get('과목명') or '')) for c in state['transcript'].get('courses') or []]
    new = [n for n in names if not any(by[n]['attrs'].get('code') == code or _flat(by[n]['name']) == name for code, name in have)]
    if not new: return note
    before, after = judged(kg, dict(state, jolup=None, transcript=dict(state['transcript'], wagle_summary={}))), judged(kg, _with(kg, state, new))
    if not before or not after or len(after[1]) != len(before[1]) + len(new): return note
    b, a = ({r['요건']: r for r in x[0].get('요건별') or []} for x in (before, after)); show = lambda r: '%s(%s%s)' % (r.get('학생'), '%s학점 부족' % r['부족'] if r.get('부족') else r.get('결과'), ', 빠진 과목 %s' % ', '.join(r['빠진 과목']) if r.get('빠진 과목') else '')
    rows = [{'요건': k, '기준': r.get('기준'), '두 값': '성적표로는 %s, 말씀하신 과목까지 넣으면 %s' % (show(b[k]), show(r))} for k, r in a.items() if k in b and show(b[k]) != show(r)]
    if not rows: return note
    if not now and re.search(r'(?:끝나|들으|이수하|통과하|마치|채우)면', q): return _and_then(kg, note, sel, state, judged, new, b, a, show)      # [12-27 F599] '지금 듣는 빅데이터도 끝나면 그땐?'
    cell = {'성적표에 없는데 이수했다고 말씀하신 과목': ['%s(%s%s, %s학점)' % (n, _fact(by[n], '이수구분', '구분'), ' ' + _fact(by[n], '영역') if _fact(by[n], '영역') else '', _n(by[n]['attrs'].get('credits') or 0)) for n in new], '달라지는 요건': rows, '답할 때': "답에서 물은 요건마다 '두 값'을 줄이지 말고 함께 적음 — 말씀하신 과목은 성적표에서 확인되지 않은 것이라 한쪽 값만 적으면 틀린 답이 됨"}
    rest = [k for k, r in a.items() if r.get('결과') != '충족']
    cell['말씀하신 과목까지 넣었을 때 남는 요건'] = rest or '없음 — 말씀하신 내용이 맞다면 확인한 요건은 모두 충족(졸업 확정은 아님)'
    # 작성 모델은 질문 풀이와 '물은 항목'의 값을 답으로 옮긴다: 거기에 '가정'·'듣지 않음'으로 적혀 있으면 두 값 가운데 하나만 답에 남으므로 같은 자리에 두 값을 적는다
    note, both, told_ = dict(note), {r['요건']: r for r in rows}, ', '.join(new); asked = note.get('물은 항목')
    note['질문 풀이'] = "학생은 성적표에 없는 %s 과목을 이미 이수했다고 말한다(가정이 아님). 이 말을 바탕으로 '%s'라고 했으므로, 물은 것을 성적표 기준 값과 %s까지 넣은 값 두 가지로 묻는다. 답의 첫 문장은 '성적표 기준으로는'으로 시작해 물은 요건이 성적표로는 충족인지, 아니면 몇 학점 모자라고 빠진 과목이 무엇인지(이름까지) 적고, 둘째 문장은 '말씀하신 %s까지 넣으면'으로 시작해 같은 요건이 충족인지, 아니면 몇 학점 모자라고 빠진 과목이 무엇인지(이름까지) 적는다" % (told_, q.strip(), told_, told_)
    if isinstance(asked, dict):
        asked = dict(asked); asked.pop('가정한 결과', None)
        if isinstance(asked.get('과목'), dict): asked['과목'] = {k: re.sub(r'^이수 내역에 없음 — 듣지 않음', '성적표에는 없으나 이수했다고 말씀하심', str(v)) if k in new else v for k, v in asked['과목'].items()}
        if isinstance(asked.get('요건'), dict): asked['요건'] = {k: _both(both[k], b[k], a[k], v) if k in both else v for k, v in asked['요건'].items()}
        note['물은 항목'] = asked
    return dict(note, **{MORE: cell})
