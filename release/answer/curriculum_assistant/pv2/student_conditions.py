"""[cons_20261124s3] S3 학생 조건·숫자 — 고르기는 원문 그대로의 구절만 적고, 프로그램이 값·학생 유형·요건을 정한다(2026-11-24).
설계 consolidation_20261124/28_S3S4_설계.md 2·2-2절. 고칠 것 P1·P2·P4·P27·P28·P29. 모델 호출 없음, 값·이름은 그래프에서만.

  연도 축     year_from_quote: 인용이 사용자 글에 그대로 있고, 그 글에서 year_scope.mentions(축)가 찾은 구절이 인용 안에 들면 그 구절의 연도·구간.
              값을 모델이 적지 않으므로 '인용은 맞는데 값이 틀림'(P27 — "25학번" → 2026)이라는 꼴이 없다.
  학번 유형   cohort: 연도 → 그래프 학생 유형 노드(current_students.admission_year, prior_students.admission_before). 고르기 목록에서 학번 유형을 뺐다(P28 —
              e판 _student_year는 이 규칙으로 대신한다).
  숫자 실적   bind_numbers: 숫자 원문 → 수(학점, 단위 없으면 다른 단위가 뒤에 없을 때만), 영역 원문 → 요건 이름표(정규화 일치 → 2글자 이상 일부), 후보가 하나가
              아니면 영역 해석(이름표 그대로). 성격이 '학생 실적(기준과 비교)'이면 credit_observations 행, '학생 실적(인정 학점)'이면 그 요건이 든 영역의
              slots.credits(펼치기 credit_compare가 최소·인정 상한·합계를 계산 — 상한 질문이 최소 비교로 바뀌지 않게, P29). 기준 확인·가정은 기록만(P4).
  질문 풀이   unsupported_conditions: 고르기의 질문 풀이에 사용자 글에 없는 학생 유형(2026학번 제외)·학번 연도가 들어가면 그 말 목록(P2 — 작성으로 새는 것 막기).
"""
import re
import unicodedata
from decimal import Decimal

from . import said_credits as SD
from .year_scope import mentions, bounds

flat = lambda t: ' '.join(str(t or '').split())


# ---------------- 연도 ----------------
_BARE_YEAR = re.compile(r"(?<![0-9A-Za-z.~\-])[’']?([0-9]{4}|[0-9]{2})(?![0-9.~\-])(?!년?(?:학년|학기|학점|교육과정|졸업|과목|영역|시간|월|일|회|번|점|주|명|개|대|%))")


def bare_admission(turn):
    """[12-25] '학번 잘못 썼어. 2013이야'처럼 학번 말과 연도가 떨어진 글(공백 뗀 글): 학번·입학 말이 있고, 붙여 쓴 학번은 없고, 연도로 읽을 숫자가 하나뿐이면 그 숫자."""
    if not re.search(r'학번|(?<![편재])입학', turn) or any(True for _ in mentions(turn, 'admission_year')): return None
    toks = {t for t in _BARE_YEAR.findall(turn) if bounds(int(t if len(t) == 4 else '20' + t)) and (len(t) == 2 or t[:2] in ('19', '20'))}
    return toks.pop() if len(toks) == 1 else None


def year_from_quote(axis, quote, turns):
    """(값, 이유). 값은 int 또는 [시작, 끝], 못 정하면 None."""
    q = flat(quote)
    if not q: return None, '인용 없음'
    hits = set()
    for turn in (flat(t) for t in turns):
        if q not in turn: continue
        for m, toks in mentions(turn, axis):
            if m in q:
                ys = [int(t if len(t) == 4 else '20' + t) for t in toks]
                hits.add(ys[0] if len(ys) == 1 else tuple(ys))
    if not hits and axis == 'admission_year':
        for turn in (flat(t) for t in turns):
            t = bare_admission(turn) if q in turn else None
            if t and t in q: hits.add(int(t if len(t) == 4 else '20' + t))
    if not any(q in flat(t) for t in turns): return None, '사용자 글에 없는 인용'
    if not hits: return None, '인용에 그 축의 연도가 없음'
    if len(hits) > 1: return None, '연도가 둘 이상'
    v = hits.pop()
    v = list(v) if isinstance(v, tuple) else v
    return (v, '인용에서 읽음') if bounds(v) else (None, '연도 범위 밖')


def cohort(kg, year):
    cur, pri = kg.by_role('current_students'), kg.by_role('prior_students')
    if type(year) is not int: return None
    if cur and kg.nodes[cur]['attrs'].get('admission_year') == year: return cur
    before = kg.nodes[pri]['attrs'].get('admission_before') if pri else None
    return pri if before is not None and year < before else None


def cohort_ids(kg):
    return [x for x in (kg.by_role('current_students'), kg.by_role('prior_students')) if x]


# ---------------- 숫자 ----------------
OTHER_UNITS = ('학년', '학기', '회', '번', '시간', '점', '과목', '영역', '주', '명', '개', '년', '%')
QUALIFIERS = ('최소', '실질', '소계', '최대', '상한')   # credit_observations.QUALIFIER와 같은 말 + 상한 — 영역 말이 아니라 기준의 꼴
CREDIT = re.compile(r'([0-9]+(?:\.[0-9]+)?)\s*학점')
NUM = re.compile(r'(?<![0-9.])([0-9]+(?:\.[0-9]+)?)(?![0-9.])')
KINDS = ['학생 실적(기준과 비교)', '학생 실적(인정 학점)', '기준 확인', '가정']


def _norm(t):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', str(t or '')))


def requirement_nodes(kg):
    """연결 대상: 단위 학점·정수 기준의 '이상' 요건(credit_observations.requirements) + 교양 인정 상한(역할 credit_cap)."""
    from . import credit_observations
    out = dict(credit_observations.requirements(kg))
    cap = kg.by_role('credit_cap')
    if cap and kg.applies(cap): out[cap] = kg.nodes[cap]
    return out


def labels(kg):
    from . import credit_observations
    out = {}
    for k, n in requirement_nodes(kg).items():
        out[k] = credit_observations.label(n) if n['attrs'].get('op') == '이상' else re.split(r'\s+[0-9]', n['name'], maxsplit=1)[0]
    return out


def amount(text):
    t = unicodedata.normalize('NFKC', text)
    c = CREDIT.findall(t)
    if c: return (Decimal(c[0]), '학점') if len(c) == 1 else (None, '학점 숫자 둘 이상')
    nums = NUM.findall(t)
    if len(nums) != 1: return None, '숫자 없음' if not nums else '숫자 둘 이상'
    after = t[t.find(nums[0]) + len(nums[0]):].lstrip()
    if after.startswith(OTHER_UNITS): return None, '다른 단위'
    return Decimal(nums[0]), '단위 생략(요건 단위 학점으로 읽음)'


def link_area(labs, word):
    w = _norm(word).removesuffix('학점')
    if not w or w in QUALIFIERS: return [], '영역 말 없음'
    bare = {k: _norm(l).removesuffix('학점') for k, l in labs.items()}
    exact = [k for k, l in bare.items() if l == w]
    if exact: return exact, '이름표 일치'
    if len(w) < 2: return [], '영역 말이 너무 짧음'
    return [k for k, l in bare.items() if w in l], '이름표 일부'


def _area_of(kg, req):
    return next((a for a in kg.sources(req, '요건') if kg.nodes[a]['kind'] == '영역'), None)


SHORT, NAME_NO = '학생이 말한 모자란 학점 — 들은 학점으로 비교하지 않음', '과목 이름의 번호 — 비교하지 않음'
_SHORT_SAID = r'(?:만|정도|쯤|이나|이|가|은|는|을|를)?(?:더|아직)?(?:남|모자라|모자란|모자랄|부족|덜|못채|더?(?:들어야|필요|채워야|이수해야|따야))'


def _is_shortfall(raw, users):
    """[12-25 F287] '전공 9학점 남았는데'·'3학점만 남았고' — 들은 학점이 아니라 모자란 학점."""
    if re.search(r'남|모자|부족', raw): return True
    said = [m for u in users for m in re.finditer(r'(?<!\d)' + re.escape(_norm(raw)) + '(' + _SHORT_SAID + ')?', u)]
    return bool(said) and all(m[1] for m in said)


def _in_course_name(kg, raw, users):
    """[12-25 F287] '대학영어1 F인데'의 1 — 단위 없는 숫자가 번호가 붙은 과목 이름의 일부로만 나오면 학점이 아니다."""
    n = _norm(raw)
    if not re.fullmatch(r'\d', n): return False
    bases = [b for b in (re.sub(r'[\dIVX]+$', '', _norm(re.sub(r'\(.*?\)', '', c['name']))) for c in kg.courses.values() if re.search(r'[\dIVXⅠ-Ⅹ]+$', re.sub(r'\(.*?\)', '', c['name']).strip())) if len(b) >= 2]
    said = [m for u in users for m in re.finditer(r'([가-힣A-Za-z]*)(?<!\d)' + n + r'(?!\d)', u)]
    return bool(said) and all(len(m[1]) >= 2 and any(b.startswith(m[1]) or m[1].endswith(b) or len(m[1]) >= 3 and m[1] in b for b in bases) for m in said)


# [12-27 F563] 두 자리 연도 — '26학번'·'25 교육과정'은 뒤의 말이 연도를 정하고, '26 기준으로'·'24 꺼로'는 학점의 기준일 수도 있어 이 대화에서 학생이 그 수를 무엇으로 써 왔는지로 정한다
_YEAR_UNIT = r"\s*(?:학번|학년도|년도|년생|년(?!\s*(?:동안|간|째|만|뒤|후|전))|교육\s*과정|커리)"
_YEAR_BASIS = r"\s*(?:기준|버전|[꺼거껄걸](?:로|\s*기준)|것으로|으?로\s*(?:바꾸|바꿔|바꿀|옮기|옮겨|갈아|넘어|변경|전환|적용|계산|치면|하면|보면|졸업))"

_LOAD = re.compile(r"(?:한|이번|다음|매|지난|저번)\s*학기|신청|학점\s*짜리|몇\s*(?:과목|학기|개)|남은\s*(?:거|것|학점|건|게)|총\s*이수|이수\s*학점|들었다\s*치|끝(?:난|나|낸)|다\s*(?:된|채운|채웠)")      # [12-27 F563] 한 학기에 듣는 양·과목 수·남은 양을 말한 글의 수는 학점일 수 있음


def _year_said(n, turns, answers):
    """'26 기준으로'의 26을 이 대화에서 연도로 써 왔는가 — 학생이 쓴 뜻을 따른다. 학생이 한 번이라도, 또는 바로 앞 답이 그 수를 학점으로 말했으면('2022학번은 교양 26학점입니다') 연도로 보지 않는다."""
    year = lambda t: re.search(r'(?<!\d)20%s(?!\d)|(?<![\d.])%s%s' % (n, n, _YEAR_UNIT), t)
    credit = lambda t: re.search(r'(?<![\d.])%s\s*(?:학점|점(?!수))|%s\S{0,3}\s*%s(?![\d.]|%s)' % (n, SD.AREA, n, _YEAR_UNIT), t)
    return not (answers and credit(answers[-1]) or any(credit(t) for t in turns)) and any(year(t) for t in turns)


def year_numbers(numbers, turns, answers, year, read=''):
    """'(22학번인데 26 교육과정 기준으로 졸업해도 돼? …) 내 학점 26 기준으로 다시 계산해달라고는 못해?'의 26을 이수한 26학점으로 읽어 '26학점만으로는 충족하지 못한다'고 답함, '26학번 최소전공 몇 학점이야?'의 26학번이 학점 칸에 들어감.
    → [(고르기의 숫자 칸 또는 None(풀이에만 학점으로 적음), {'말', '수', '뜻', '교육과정': 이번 질문이 말한 교육과정 연도 또는 None})]. 그 글의 그 수가 모두 연도의 꼴로만 쓰였을 때만."""
    turns, answers, out = [str(t) for t in turns], [str(a) for a in answers or []], []
    if not turns: return out
    asked = [(m, str(m.get('숫자 원문') or '')) for m in numbers or [] if isinstance(m, dict)]; held = ' '.join(r for _m, r in asked)
    asked += [(None, n) for n in dict.fromkeys(re.findall(r'(?<![\d.])(\d{2})\s*(?:학점|점(?!수))', str(read or ''))) if not re.search(r'(?<![\d.])%s(?![\d.])' % n, held) and not re.search(r'(?<![\d.])%s\s*(?:학점|점(?!수))' % n, turns[-1])]
    for m, raw in asked:
        d = re.findall(r'(?<![\d.])\d{2}(?![\d.])', raw)
        if len(d) != 1 or re.search(d[0] + r'\s*(?:학점|점)', raw): continue
        n = d[0]; at = next((i for i in range(len(turns) - 1, -1, -1) if _norm(raw) in _norm(turns[i])), None) if m else len(turns) - 1
        if at is None: continue
        t = turns[at]; use = [(x, re.match(_YEAR_UNIT, t[x.end():]), re.match(_YEAR_BASIS, t[x.end():])) for x in re.finditer(r'(?<![\d.])%s(?![\d.])' % n, t)]
        if not use or not all(a or b for _x, a, b in use): continue      # '26학번인 나도 26만 들으면 되겠네?'
        if not all(a for _x, a, _b in use):      # 연도 말이 붙지 않은 '26 기준으로'
            if not 0 < int(n) <= year % 100 or any(re.search(SD.AREA + r'\S{0,3}\s*$', t[:x.start()]) for x, a, _b in use if not a): continue      # '교양 26 기준으로'
            if not _year_said(n, turns[:at + 1], answers[:at]) or _LOAD.search(t): continue      # [12-27 F563] 학생이 이 대화에서 그 수를 연도로 말했을 때만
        x, a, b = use[-1]; of = b or a and (re.search('교육|커리', a[0]) or not re.search('학번|년생', a[0]) and re.match(_YEAR_BASIS, t[x.end() + a.end():]))
        rest = t[x.end() + (a or b).end():]; no = re.match(r'[가-힣]{0,2}\s*(?:말[고구]|아니[고라])', rest)      # [12-27 F563] '26 기준 말고 22 기준으로'의 26은 묻는 연도가 아님
        out.append((m, {'말': n + (a or b)[0] + (no or re.match(r'[가-힣]*', rest))[0], '수': n, '뜻': '20%s%s' % (n, a[0]) if a else '%d 교육과정 기준' % (2000 + int(n)), '교육과정': 2000 + int(n) if of and at == len(turns) - 1 and not no else None}))
    return out


_AREA_LABEL = {None: '졸업학점', '자유선택': '졸업 잔여학점', '교양잔여': '교양 잔여학점', '심화전공': '심화전공 전공선택'}


def need_of(kg):
    """[12-26 F361] 학생이 부르는 구분 → 원문 기준 학점(None = 졸업학점)."""
    from .general_fix import requirement_table
    table = requirement_table(kg); val = lambda k: (kg.nodes.get(table.get(k)) or {}).get('attrs', {}).get('value')
    return {a: Decimal(str(v)) for a in (None, '교양', '전공', '전공필수', '전공선택', '자유선택', '기초교양', '균형교양', '교양잔여', '최소전공', '심화전공') for v in [val(_AREA_LABEL.get(a, a))] if v is not None}


def heard(kg, numbers, turns):
    """[12-26 F361] 학생이 말한 학점을 한 곳(said_credits)에서 읽어 비교와 셈이 같은 값을 쓰게 한다. 성적표가 없는 대화에서만 쓴다.
    → (비교에 쓸 숫자, 지금까지 말한 학점 또는 None). 앞 질문에서 말한 학점('전공 50학점 들었는데 졸업까지 얼마나 남았나요?' → '교양은 28학점 들었어요')은 이어 쓰고,
    기준을 물은 수('교양은 34학점이에요?')와 듣는·들을 학점은 이수한 학점으로 비교하지 않는다."""
    raw = ' '.join(str(t) for t in turns); turns, per, pers = SD.pace(turns); each, skip = None, []
    asked = [str(t) for t in turns]
    for i, t in enumerate(asked): turns[i], each, skip = SD.per_course(t, asked[i - 1] if i else None)   # [12-26 F407, rev27 A7]
    need = need_of(kg); st = SD.state(turns, need); out, mine = [], []; said = [x for x in (st or {}).get('학점 말', []) if x['학점'] is not None]; same = lambda x: any(y['학점'] == x['학점'] and y['구분'] == x['구분'] for y in said)
    def rate(m):      # '한 학기에 9학점씩'의 9 — 이번 말이든 앞에서 옮겨 온 말이든 이수한 학점이 아님
        v = re.fullmatch(r'\D*(\d{1,2})\s*학점\D*', str(m.get('숫자 원문'))) if pers and isinstance(m, dict) else None
        if not v or int(v[1]) not in pers: return False
        if int(v[1]) == per and not m.get('영역 원문'): return True
        if re.search(r'(?<![\d.])' + re.escape(re.sub(r'\s', '', str(m.get('숫자 원문')))), re.sub(r'\s', '', ' '.join(turns))): return False      # 다른 말에 그대로 있는 학점
        w = SD._AREAS.search(str(m.get('영역 원문') or m.get('숫자 원문') or '')); a = SD.area_of(w[1]) if w else None
        return not any(y['학점'] == int(v[1]) and y['구분'] == a for y in said)
    numbers = [m for m in numbers or [] if not rate(m) and not (each and st and isinstance(m, dict) and re.fullmatch(r'\D*%d\s*학점\S*' % each, str(m.get('숫자 원문') or '')))]
    for m in as_said(numbers, turns):
        x = SD.find(m.get('숫자 원문'), turns, need) if isinstance(m, dict) and m.get('성격') == KINDS[0] else None
        if x is None and st and isinstance(m, dict) and m.get('성격') == KINDS[0]:   # [12-26 F376] 고르기가 '전공 70 아니고 75야'를 '전공 75'로, '전필이랑 전선 합쳐서 50학점'을 '전공 50학점'으로 옮김 — 읽은 학점과 구분·수가 같으면 그 말
            w = SD._AREAS.search(str(m.get('영역 원문') or m.get('숫자 원문') or '')); a = SD.area_of(w[1]) if w else None; v = amount(str(m.get('숫자 원문')))[0]
            alike = [y for y in reversed(said) if y['학점'] == v and y['구분'] == a]; x = next((y for y in alike if y['상태'] == SD.PAST and not y.get('더함')), alike[0] if alike else None)
            if x: m = dict(m, **_literal(x, turns))
        if x and (x.get('타과로 뺌') or x['구분'] == '자유선택' and re.search(r'타\s*(?:학\s*)?과|다른|딴', str(m.get('영역 원문')))): m = dict({k: v for k, v in m.items() if k not in ('영역 원문', '영역 해석')}, **_literal(x, turns))      # [rev27 A17]
        if x and (x['상태'] in (SD.ASK, SD.RULE) and not x.get('충분한지')): m = dict(m, 성격=KINDS[2])
        elif x and (x.get('고친 말') or x.get('안 들음')): continue   # '전공 70 아니고 75야'의 70, '교양은 6학점 안 들었어'의 6
        elif x and (x['상태'] == SD.SHORT or SD.aside(x, turns, need) or st and (x['상태'] in (SD.AFTER, SD.SUM) or x.get('더함'))): continue   # [12-26 F371] '전필 6 전선 12 남았어'의 6·12, '이번 학기 끝나면 108학점'의 108, '교양 3학점 더 들었어'의 3은 지금까지 들은 학점이 아님 — 셈한 칸으로만 줌
        elif x and st and x['상태'] in (SD.NOW, SD.SET, SD.IF, SD.GOAL): m = dict(m, 성격=KINDS[3])
        elif x and st and x['상태'] == SD.PAST and st['들음'].get(x['구분'], x['학점']) != x['학점']: m = dict(m, 성격=KINDS[2])   # 뒤에서 고쳐 말한 학점
        elif x and st and x.get('남의 말') and not same(x): m = dict(m, 성격=KINDS[2])   # '선배가 자유선택 18학점 들었다는데 …' 뒤에 내 학점을 물음
        elif x:
            near, said_as = SD._AREAS.search(x['글자']), str(m.get('영역 원문') or '')
            if x['구분'] and x['상태'] == SD.PAST and (not said_as and not SD._AREAS.search(str(m.get('숫자 원문'))) or st and said_as and near and SD.area_of(said_as) != x['구분'] and _norm(said_as) in _norm(near[1]) and SD.area_of(near[1]) == x['구분']): m = dict(m, **{'영역 원문': _area_word(x, turns), '영역 해석': _AREA_LABEL.get(x['구분'], x['구분'])})   # '전공 78학점 중에 60학점 들었어'·'전공 70 아니고 75학점이야'
            mine.append((m, x))
        elif isinstance(m, dict) and m.get('성격') == KINDS[0] and _written(m, raw): mine.append((m, None))      # [12-26 F500] '이번에 15 듣는데 9는 전공'을 고르기가 더해 적은 '전공 65'는 학생이 한 말이 아님
        out.append(m)
    if st:
        if any(x is None or not same(x) for _m, x in mine): st = None   # 고르기가 이 대화에서 읽지 못한 학점을 실적으로 옮김 — 어느 쪽이 맞는지 모르므로 셈하지 않음
    if st and (st['물음'] or st['듣는'] or st['들을'] or st['목표'] or st['물은 구분']):
        have = {(x['구분'], x['학점']) for _m, x in mine}; on = {a for k in ('듣는', '들을') for a, _v in st[k]} | set(st['목표']) | set(st['물은 구분'] or []); on = None if st['물음'] or not on or None in on else on | {SD._INSIDE.get(a) for a in on} | {a for a, b in SD._INSIDE.items() if b in on}   # 물은 구분과 관계없는 학점의 행은 보태지 않음
        for x in said:
            if on is not None and x['구분'] not in on: continue
            if x['상태'] == SD.PAST and st['들음'].get(x['구분']) == x['학점'] and (x['구분'], x['학점']) not in have:
                have.add((x['구분'], x['학점'])); out.insert(0, {'성격': KINDS[0], **_literal(x, turns)})
        if st['물음'] and None in st['들음']: out = [dict(m, 총학점=True) if isinstance(m, dict) and m.get('성격') == KINDS[0] and not m.get('영역 원문') and amount(str(m.get('숫자 원문')))[0] == st['들음'][None] else m for m in out]
    if not st: return out, None
    known = {a for a in [*st['들음'], *st['다 채움']]}; area = next(iter(known)) if len(known) == 1 else None
    if area and not st['물음'] and '졸업' not in str(turns[-1]):   # '(균형교양 9학점 들었어) 3학점짜리 하나 더 들으면?' — 구분을 말하지 않은 더 들을 학점은, 말한 구분이 하나뿐이고 고르기도 그 구분으로 읽었을 때 그 구분으로
        for m in numbers or []:
            x = SD.find(m.get('숫자 원문'), turns, need) if isinstance(m, dict) else None
            if x and x['구분'] is None and x['상태'] in (SD.NOW, SD.SET, SD.IF) and _AREA_LABEL.get(area, area) in (m.get('영역 해석'), _AREA_LABEL.get(SD.area_of(m.get('영역 원문')), m.get('영역 원문'))):
                for k in ('듣는', '들을'): st[k] = [(area, v) if a is None and v == x['학점'] else (a, v) for a, v in st[k]]
    n = lambda v: None if v is None else format(v.normalize(), 'f')
    return out, {'들음': [[a, n(v)] for a, v in st['들음'].items()], '다 채움': st['다 채움'], **{k: [[a, n(v)] for a, v in st[k]] for k in ('듣는', '들을')}, '목표': [[a, n(v)] for a, v in st['목표'].items()], '물음': st['물음'], '나머지 다 함': st['나머지 다 함'], '한 학기 학점': per, '한 과목 학점': each, **({'뺄 구분': skip} if skip else {}), '다 채웠는지': st.get('다 채웠는지'), **({'이어 말함': True} if st.get('이어 말함') else {}), '이어받음': st['이어받음'], '학기 수': st['학기 수'], '물은 구분': st['물은 구분'], '바꿔 셈': st['바꿔 셈'], **({'타과로 뺌': [n(v) for v in moved]} if (moved := next((x['타과로 뺌'] for x in said if x.get('타과로 뺌')), None)) else {}), **({'몫 구분': st['몫 구분'], '몫 나머지': n(st['몫 나머지'])} if st.get('몫 나머지') else {})}


def _written(m, text):   # 고르기가 옮긴 수가 학생이 쓴 글에 있는가
    d = re.findall(r'\d+(?:\.\d+)?', str(m.get('숫자 원문') or '')); return not d or any(re.search(r'(?<![\d.])%s(?!\d|\.\d)' % re.escape(x), text) for x in d)


def _literal(x, turns):
    """읽은 학점 말을 학생이 쓴 글자 그대로 — 비교는 사용자 글에 있는 말만 받는다."""
    word = SD._AREAS.search(x['글자']); one = re.search(r'\d+(?:\.\d+)?(?:\s*학점)?\s*$', x['글자']) if x.get('고치기 전') is not None else None   # '전공 70 아니고 75'에서는 75만
    if word and x['구분'] and SD.area_of(word[1]) != x['구분'] and re.search(r'타\s*(?:학\s*)?과|다른|딴|학과', x['글자']): word = None; own = False      # [rev27 A11] '타과전공 9'의 전공은 우리 전공 학점이 아님
    else: own = True
    out = {'숫자 원문': one[0].strip() if one else x['글자'], '영역 원문': word[1] if word else _area_word(x, turns) if own else None, '영역 해석': _AREA_LABEL.get(x['구분'], x['구분']) if x['구분'] else None}
    if amount(out['숫자 원문'])[0] != x['학점']: out['읽은 학점'] = x['학점']      # [rev27 A16] '3학점짜리 두 개'
    return out


def _area_word(x, turns):   # 숫자 바로 앞에 구분을 쓰지 않은 학점('전공 78학점 중에 60학점'·'전공 70 아니고 75학점')의 구분을 학생이 쓴 말
    return next((w for t in reversed(turns) for w in SD._AREAS.findall(str(t)) if SD.area_of(w) == x['구분']), None) if x['구분'] else None


def as_said(numbers, turns):
    """[12-26 F360] 고르기가 조사를 떼고 옮긴 '교양 28학점' → 학생이 쓴 '교양은 28학점'. 그대로 두면 '사용자 글에 없음'으로 비교에서 빠진다. 성적표가 없는 대화에서만 쓴다."""
    return [dict(m, **{'숫자 원문': _as_said(m.get('숫자 원문'), turns)}) if isinstance(m, dict) else m for m in numbers or []]


def _as_said(raw, turns):   # 옮긴 그대로 글에 있거나 찾지 못하면 그대로
    m = re.fullmatch(r'\s*([가-힣]+(?:\s[가-힣]+)?)\s*(\d+(?:\.\d+)?)(\s*학점)?\s*', str(raw or ''))
    if not m or any(_norm(raw) in _norm(t) for t in turns): return raw
    p = re.compile(r'\s*'.join(re.escape(c) for c in _norm(m[1])) + r'\s*(?:학점)?(?:은|는|이|가|을|를|도|만|으로)?\s*' + re.escape(m[2]) + r'(?![\d.])' + (r'\s*학점' if m[3] else ''))
    return next((k[0] for t in reversed(turns) for k in [p.search(t)] if k), raw)


def bind_numbers(kg, numbers, turns, list_courses=False):
    """반환 (credit_observations 행, slots.credits 행, 연결 기록)."""
    labs = labels(kg); users = [_norm(t) for t in turns]
    by_label = {_norm(l): k for k, l in labs.items()}
    obs, credits, recs, also = {}, {}, [], []
    if list_courses: return [], [], [{'결과': '과목 목록 요청 — 숫자 비교 안 함'}] if numbers else []
    raws = [_norm(m.get('숫자 원문')) for m in numbers or [] if isinstance(m, dict) and m.get('성격') == KINDS[0] and m.get('숫자 원문') and '학점' in str(m.get('숫자 원문'))]
    later = lambda raw: (SD.find(raw, turns) or {}).get('상태') in (SD.NOW, SD.SET, SD.IF, SD.GOAL)   # [12-26 F360·F361] 지금 듣거나 앞으로 들을 학점
    had = any(any(r in u for u in users) and not later(r) for r in raws)
    for m in numbers or []:
        if not isinstance(m, dict): continue
        raw = m.get('숫자 원문') or ''
        rec = {'숫자 원문': raw, '성격': m.get('성격')}
        recs.append(rec)
        if not raw or not any(_norm(raw) in u for u in users): rec['결과'] = '사용자 글에 없음'; continue
        value, how = (m['읽은 학점'], '학점') if m.get('읽은 학점') is not None else amount(raw); rec['숫자 읽기'] = how
        if value is None: rec['결과'] = '숫자를 읽지 못함'; continue
        rec['숫자'] = format(value, 'f')
        if how != '학점' and _in_course_name(kg, raw, users): rec['결과'] = NAME_NO; continue
        cands, way = [], '영역 말 없음'
        area = m.get('영역 원문')
        if area and any(_norm(area) in u for u in users): cands, way = link_area(labs, area)
        pick = by_label.get(_norm(m.get('영역 해석'))) if m.get('영역 해석') else None
        if pick and _norm(area or '') in ('자유선택', '자선') and '잔여' not in str(m.get('영역 해석')): pick = None   # [12-29] '자유선택이 7학점'을 AI융합기초 3학점과 견줌
        # 해석이 영역 말을 품은 더 좁은 요건이면(교양 → 교양 졸업학점 인정 상한) 해석을 따른다 — 같은 영역 안에서 어느 기준인지는 고르기가 읽은 뜻
        narrower = pick and area and _norm(area) in _norm(labs[pick])
        if pick and (len(cands) != 1 or narrower) and (not cands or pick in cands or narrower):
            cands, way = [pick], '고르기 해석' + ('(후보 중)' if cands and pick in cands else '(영역 안 좁힘)' if narrower and cands else '')
        rec['연결'] = way; rec['후보'] = cands
        if not cands and way in ('영역 말 없음', '영역 말이 너무 짧음') and m.get('성격') == KINDS[0] and (how == '학점' and value >= 50 or m.get('총학점')):
            total = max((k for k, n in requirement_nodes(kg).items() if n['attrs'].get('op') == '이상'), key=lambda k: kg.nodes[k]['attrs']['value'])   # [12-25 P4] 영역을 말하지 않은 '100학점 들었어' → 값이 가장 큰 요건(졸업학점)
            cands, way = [total], '영역 말 없는 학점 → 졸업학점'; rec['연결'] = way; rec['후보'] = cands
        if len(cands) != 1: rec['결과'] = '요건 후보 %d개 — 비교하지 않음' % len(cands); continue
        key = cands[0]; rec['요건'] = key
        if m.get('성격') == KINDS[0] and _is_shortfall(raw, users): rec['결과'] = SHORT; continue   # [12-25 F287] '9학점 남았는데'의 9는 들은 학점이 아니라 모자란 학점
        kind = m.get('성격')
        if kind not in KINDS[:2]: rec['결과'] = '%s — 비교하지 않음' % (kind or '성격 없음'); continue
        if kind == KINDS[0] and had and later(raw): rec['결과'] = '지금 듣거나 앞으로 들을 학점 — 이수한 학점만 비교'; continue
        if kind == KINDS[0] and kg.nodes[key]['attrs'].get('op') == '이상':
            if key in obs and obs[key]['amount'] != value:
                obs[key]['ambiguous'] = True; rec['결과'] = '같은 요건에 다른 숫자 — 비교하지 않음'; continue
            obs.setdefault(key, {'requirement': key, 'amount': value, 'quote': raw}); rec['결과'] = '기준과 비교'
        else:   # 인정 학점(상한 포함) 또는 상한 요건에 이은 숫자 → 그 영역의 credit_compare
            a = _area_of(kg, key)
            if a is None or value % 1: rec['결과'] = '영역 없음·소수 — 비교하지 않음'; continue
            if a in credits and credits[a] != int(value): rec['결과'] = '같은 영역에 다른 숫자 — 비교하지 않음'; credits[a] = None; continue
            credits.setdefault(a, int(value)); rec['결과'] = '영역 학점 계산(%s)' % kg.name(a)
            base = link_area(labs, area)[0] if area and kind == KINDS[0] else []   # [12-25] '교양34'를 인정 상한으로만 이으면 최소 34학점과는 견주지 않게 됨 → 학생이 쓴 영역 말과 이름이 같은 '이상' 요건도 함께
            if len(base) == 1 and base[0] != key and kg.nodes[base[0]]['attrs'].get('op') == '이상': also.append((base[0], {'requirement': base[0], 'amount': value, 'quote': raw}))
    if obs:   # 다른 요건도 함께 견주는 턴에서만('교양 45학점이면 몇 학점 인정돼?'처럼 상한만 물은 것은 그대로)
        for k, o in also: obs.setdefault(k, o)
    rows = [{'requirement': o['requirement'], 'amount': format(o['amount'], 'f'), 'quote': o['quote']} for o in obs.values() if not o.get('ambiguous')]
    return rows, [{'area': a, 'amount': v} for a, v in credits.items() if v is not None], recs


def value_supported(kg, nid, texts):
    """[cons_20261124m3 F2] 그래프 항목 값(계열·학생 유형 등)의 이름·별칭(또는 끝 한 글자를 뗀 꼴 — 이공계열 ← 이공계, 전과생 ← 전과)이 글에 있는가.
    unsupported_conditions와 같은 이름 규칙. 항목이 아니면 판단하지 않는다(True)."""
    n = kg.nodes.get(nid)
    if not n: return True
    words = [n['name']] + list(n['attrs'].get('aliases') or []) + ([n['name'][:-1]] if len(n['name']) > 2 else [])
    words += [p for p in re.split(r'[·/()\s]+', n['name']) if len(p) >= 2 and p not in ('해당', '없음', '관련', '학과')]   # 묶음 이름의 조각('인문·사회·경영·예체능계열' ← 인문계열)
    said = ' '.join(flat(t) for t in texts if t)
    return any(w and flat(w) in said for w in words)


# ---------------- [cons_20261203h6 T2] 사용자가 말한 학년 ----------------
_GRADE_AFTER = r'(?![0-9]|학기|학점|년|과목|개|시간|명|회|번|쪽|주|%)'


def said_grades(texts):
    """사용자 글(공백을 모두 뗌)에 나온 학년 '1'~'4'의 집합. 'N학년'·'N,M학년'·'N~M학년'(N학년도는 아님), 학년-학기 줄임 'N-M'(16쪽 권장 이수학기 꼴),
    '학년이 N'·'학년 칸에 N'·'개설학년 N'('학년' 뒤 숫자 아닌 글자 4자 이하 다음의 N, 그 뒤가 학기·학점 등이 아님). 조회 막기와 질문 풀이 학년 지우기가 같이 쓴다."""
    text = '|'.join(''.join(str(t).split()) for t in texts if t)
    out = set()
    for m in re.finditer(r'(?<![0-9])((?:[1-4](?:[,·~∼\-/]|및|와|과|또는)?)+)학년(?!도)', text):
        s, ds = m.group(1), re.findall(r'[1-4]', m.group(1))
        out |= ({str(x) for x in range(int(ds[0]), int(ds[-1]) + 1)} if re.search(r'[~∼\-]', s) and len(ds) == 2 else set(ds))
    out |= set(re.findall(r'(?<![0-9])([1-4])-[12](?![0-9])', text))
    # [cons_20261204h15 G] '학년이 2.3.4'(점·쉼표 목록 — 편성표 원문 표기)는 셋 다, '학년 칸이 정확히 4'처럼 사이 글자 6자까지
    for m in re.finditer(r'학년(?!도)[^0-9|]{0,6}?(?<![0-9])([1-4](?:[.,·][1-4])*)' + _GRADE_AFTER, text):
        out |= set(re.findall(r'[1-4]', m.group(1)))
    return out


# ---------------- 질문 풀이 ----------------
def unsupported_conditions(kg, text, turns, own_year=None):
    """질문 풀이에 들어간 학생 조건 가운데 사용자 글에 없는 것(학생 유형 이름·학번 연도). 자료 연도 학번(2026학번)은 기본 전제라 셈하지 않는다.
    [12-24 일반질문-3] own_year(이수 내역의 학번)가 있으면 그 학번은 학생이 말한 것으로 치고, 자료 연도와 다르면 2026학번도 학생 글에 있는지 본다(성적표가 2021학번인데 풀이는 '2026학번 학생에게'로 가던 것)."""
    if own_year: turns = list(turns) + ['%d학번' % own_year]
    t = flat(text); users = ' '.join(flat(u) for u in turns); out = []
    cur = kg.by_role('current_students')
    for n in kg.concepts:
        if n['kind'] != '학생 유형' or n['id'] == cur: continue
        words = [n['name']] + list(n['attrs'].get('aliases') or [])
        stems = [n['name'][:-1]] if len(n['name']) > 2 else []   # 사용자 글은 끝 한 글자를 뗀 꼴도 인정(이공계열 ← 이공계, 전과생 ← 전과)
        if any(w and w in t for w in words) and not any(w and w in users for w in words + stems): out.append(n['name'])
    cur_year = kg.nodes[cur]['attrs'].get('admission_year') if cur else None
    said_years = {json_key(toks) for u in turns for _m, toks in mentions(flat(u), 'admission_year')} | {json_key([b]) for u in turns for b in [bare_admission(flat(u))] if b}
    for m, toks in mentions(t, 'admission_year'):
        ys = [int(x if len(x) == 4 else '20' + x) for x in toks]
        if (ys != [cur_year] or (own_year and own_year != cur_year)) and json_key(toks) not in said_years: out.append(m)
    # [cons_20261124m3 F3] 학년 말('1학년')도 사용자 글(이번·앞 턴)에 없으면 지운다(m2 dev2_30072: '심층상담 1,2학기 중 언제'를 '1학년 1,2학기'로 풀어
    # 작성이 전학년을 1학년으로 옮김). 학년·학기 숫자는 개설 학년 등 결론을 바꾸는 조건이라 학생 유형·학번과 같이 다룬다
    heard = said_grades(turns)   # [cons_20261203h6 T2] 조회 막기와 같은 학년 인식
    for m in re.findall(r'(?<![0-9])[1-4]학년(?!도)', t):   # [12-25 P176] '2004학년도' 속의 '4학년'은 학년이 아님
        if m not in users and m[0] not in heard: out.append(m)
    return list(dict.fromkeys(out))


_TAIL = r'(?:인|이자|이며|이고|으로서|로서|이)?(?:\s*(?:및|,|·)|\s*(?:와|과)(?=\s))?\s*'   # [12-25] '4학년 과목'의 '과'까지 지워 '목'이 되던 것


def strip_conditions(text, words):
    """질문 풀이에서 근거 없는 조건 말(과 바로 뒤 '인·이자·및·,' 같은 이음)만 지운다. 지시어 풀이(그것 = 고급자료구조 등)는 남긴다.
    다 지운 뒤에도 그 말이 남으면 None(통째로 뺌)."""
    t = str(text or '')
    for w in sorted(words, key=len, reverse=True):
        t = re.sub(r'^\s*' + re.escape(w) + r'(?:에게는|에게|에서|의|은|는|가)\s+(?=\S)', '', t)   # [12-25 F338] '2024학번에게 적용되는 …'에서 '에게 적용되는 …'만 남던 것
        t = re.sub((r'(?<![0-9])' if w[:1].isdigit() else '') + re.escape(w) + ('(?!도)' if w.endswith('학년') else '') + _TAIL, '', t)
    t = re.sub(r'^\s*의\s+(?=\S)', '', t)   # [12-25 F323] '2024학번의 경과조치 내용…'에서 학번만 지워 '의 경과조치 내용…'으로 시작하던 것
    t = re.sub(r'\s{2,}', ' ', re.sub(r'\s*\(\s*\)', '', re.sub(r'\(\s*[,·]\s*', '(', re.sub(r'[,·]\s*\)', ')', t)))).strip()   # [12-25] 괄호 안의 말만 지워 남은 빈 괄호도 지움
    return None if not t or any(re.search((r'(?<![0-9])' if w[:1].isdigit() else '') + re.escape(w) + ('(?!도)' if w.endswith('학년') else ''), t) for w in words) else t


def json_key(toks):
    return tuple(int(x if len(x) == 4 else '20' + x) for x in toks)
