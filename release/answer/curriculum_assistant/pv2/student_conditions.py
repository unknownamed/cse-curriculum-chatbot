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

from .year_scope import mentions, bounds

flat = lambda t: ' '.join(str(t or '').split())


# ---------------- 연도 ----------------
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


def bind_numbers(kg, numbers, turns, list_courses=False):
    """반환 (credit_observations 행, slots.credits 행, 연결 기록)."""
    labs = labels(kg); users = [_norm(t) for t in turns]
    by_label = {_norm(l): k for k, l in labs.items()}
    obs, credits, recs = {}, {}, []
    if list_courses: return [], [], [{'결과': '과목 목록 요청 — 숫자 비교 안 함'}] if numbers else []
    for m in numbers or []:
        if not isinstance(m, dict): continue
        raw = m.get('숫자 원문') or ''
        rec = {'숫자 원문': raw, '성격': m.get('성격')}
        recs.append(rec)
        if not raw or not any(_norm(raw) in u for u in users): rec['결과'] = '사용자 글에 없음'; continue
        value, how = amount(raw); rec['숫자 읽기'] = how
        if value is None: rec['결과'] = '숫자를 읽지 못함'; continue
        rec['숫자'] = format(value, 'f')
        cands, way = [], '영역 말 없음'
        area = m.get('영역 원문')
        if area and any(_norm(area) in u for u in users): cands, way = link_area(labs, area)
        pick = by_label.get(_norm(m.get('영역 해석'))) if m.get('영역 해석') else None
        # 해석이 영역 말을 품은 더 좁은 요건이면(교양 → 교양 졸업학점 인정 상한) 해석을 따른다 — 같은 영역 안에서 어느 기준인지는 고르기가 읽은 뜻
        narrower = pick and area and _norm(area) in _norm(labs[pick])
        if pick and (len(cands) != 1 or narrower) and (not cands or pick in cands or narrower):
            cands, way = [pick], '고르기 해석' + ('(후보 중)' if cands and pick in cands else '(영역 안 좁힘)' if narrower and cands else '')
        rec['연결'] = way; rec['후보'] = cands
        if len(cands) != 1: rec['결과'] = '요건 후보 %d개 — 비교하지 않음' % len(cands); continue
        key = cands[0]; rec['요건'] = key
        kind = m.get('성격')
        if kind not in KINDS[:2]: rec['결과'] = '%s — 비교하지 않음' % (kind or '성격 없음'); continue
        if kind == KINDS[0] and kg.nodes[key]['attrs'].get('op') == '이상':
            if key in obs and obs[key]['amount'] != value: obs[key]['ambiguous'] = True; rec['결과'] = '같은 요건에 다른 숫자 — 비교하지 않음'; continue
            obs.setdefault(key, {'requirement': key, 'amount': value, 'quote': raw}); rec['결과'] = '기준과 비교'
        else:   # 인정 학점(상한 포함) 또는 상한 요건에 이은 숫자 → 그 영역의 credit_compare
            a = _area_of(kg, key)
            if a is None or value % 1: rec['결과'] = '영역 없음·소수 — 비교하지 않음'; continue
            if a in credits and credits[a] != int(value): rec['결과'] = '같은 영역에 다른 숫자 — 비교하지 않음'; credits[a] = None; continue
            credits.setdefault(a, int(value)); rec['결과'] = '영역 학점 계산(%s)' % kg.name(a)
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
def unsupported_conditions(kg, text, turns):
    """질문 풀이에 들어간 학생 조건 가운데 사용자 글에 없는 것(학생 유형 이름·학번 연도). 자료 연도 학번(2026학번)은 기본 전제라 셈하지 않는다."""
    t = flat(text); users = ' '.join(flat(u) for u in turns); out = []
    cur = kg.by_role('current_students')
    for n in kg.concepts:
        if n['kind'] != '학생 유형' or n['id'] == cur: continue
        words = [n['name']] + list(n['attrs'].get('aliases') or [])
        stems = [n['name'][:-1]] if len(n['name']) > 2 else []   # 사용자 글은 끝 한 글자를 뗀 꼴도 인정(이공계열 ← 이공계, 전과생 ← 전과)
        if any(w and w in t for w in words) and not any(w and w in users for w in words + stems): out.append(n['name'])
    cur_year = kg.nodes[cur]['attrs'].get('admission_year') if cur else None
    said_years = {json_key(toks) for u in turns for _m, toks in mentions(flat(u), 'admission_year')}
    for m, toks in mentions(t, 'admission_year'):
        ys = [int(x if len(x) == 4 else '20' + x) for x in toks]
        if ys != [cur_year] and json_key(toks) not in said_years: out.append(m)
    # [cons_20261124m3 F3] 학년 말('1학년')도 사용자 글(이번·앞 턴)에 없으면 지운다(m2 dev2_30072: '심층상담 1,2학기 중 언제'를 '1학년 1,2학기'로 풀어
    # 작성이 전학년을 1학년으로 옮김). 학년·학기 숫자는 개설 학년 등 결론을 바꾸는 조건이라 학생 유형·학번과 같이 다룬다
    heard = said_grades(turns)   # [cons_20261203h6 T2] 조회 막기와 같은 학년 인식
    for m in re.findall(r'[1-4]학년', t):
        if m not in users and m[0] not in heard: out.append(m)
    return list(dict.fromkeys(out))


_TAIL = r'(?:인|이자|이며|이고|으로서|로서|이)?(?:\s*(?:및|와|과|,|·))?\s*'


def strip_conditions(text, words):
    """질문 풀이에서 근거 없는 조건 말(과 바로 뒤 '인·이자·및·,' 같은 이음)만 지운다. 지시어 풀이(그것 = 고급자료구조 등)는 남긴다.
    다 지운 뒤에도 그 말이 남으면 None(통째로 뺌)."""
    t = str(text or '')
    for w in sorted(words, key=len, reverse=True):
        t = re.sub(re.escape(w) + _TAIL, '', t)
    t = re.sub(r'\s{2,}', ' ', re.sub(r'\(\s*[,·]\s*', '(', re.sub(r'[,·]\s*\)', ')', t))).strip()
    return None if not t or any(w in t for w in words) else t


def json_key(toks):
    return tuple(int(x if len(x) == 4 else '20' + x) for x in toks)
