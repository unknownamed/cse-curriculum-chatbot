"""[12-26 F363] 비율·비중·절반을 물은 본인 질문의 값 — '전체 학점 중에 전공이 몇 퍼센트야?', '2학년까지 전공 비중', '교양 중에 인문예술 비중', '졸업까지 몇 프로 온 거야'.
무엇 가운데(분모) 무엇이(분자) 언제까지인지를 먼저 정하고 셈한다. 분모를 졸업 기준으로 잘못 잡거나(65.4%), 말한 기간을 빼고 전체 기록의 비중을 주던 것(rev23 B3·B4).
  분모: 남은 학점 / 말한 구분('교양 중에') / 이수한 학점 전체('전체 학점 중에', '비중', '차지') / 그 밖에는 그 요건의 기준(채운 비율).
말을 다 읽지 못하면 아무것도 붙이지 않는다. 모델 없음."""
import re

from . import grad_compute as C
from . import grad_judge as G
from . import grad_narrow as N
from . import grad_sums as S

_n = G._num
_AMONG = r'(?:중에?서?|가운데서?|(?:안|내)?에서)(?![가-힣])'
_LEFT = re.compile(r'(?:남은|남아\s*있는|모자란|모자라는|부족한|(?:더\s*)?(?:들어야|채워야|이수해야)\s*(?:할|하는|될|되는))\s*(?:학점|거|것|요건)?\S{0,2}\s*' + _AMONG)
_ALL = re.compile(r'(?:전체|총|모든|이수|취득|들은|이수한|딴|취득한|수강한|내|제|나의)\s*(?:전체\s*|총\s*)?(?:이수\s*|취득\s*)?(?:학점|거|것)\S{0,2}?\s*%s|전체\S{0,2}\s*%s' % (_AMONG, _AMONG))
_IN = re.compile(r'(균형\s*교양|균교|기초\s*교양|기교|전공|교양)\s*(?:학점|과목)?\s*' + _AMONG)
_FILL = re.compile(r'채웠|채운|채워|채우|달성|충족|이수율|이수도|진행|진척|기준|졸업|요건|목표|남았|남아|남은|모자|부족|왔|온\s*거|끝|넘[었은어]|했|들었|들어|이수했')
_TIME = re.compile(r'[1-6]\s*학년|학기|작년|재작년|올해|금년|지난\s*해|20\d\d|방학|계절|하계|동계|(?:지금|현재|이번에|요번에)\s*(?:듣|수강)|수강\s*중|듣고\s*있')
_SO_FAR = re.compile(r'(?:지금|현재|여태|이제|오늘|그동안)\s*까지')
_EACH_TIME = re.compile(r'(?:학기|학년)\s*(?:별|마다|중에|가운데)|(?:어느|어떤|무슨|몇)\s*(?:학기|학년)|학기(?:는|가)\s*언제|언제|(?:제일|가장|젤)')
_TOPIC = re.compile(r'\s*(?:(?:그럼|그러면|그리고|또|아)\s*)*\S{1,8}\s*(?:은|는|도|이랑|랑)?\s*(?:요|여|욤)?\s*(?:얼마\S{0,4}|몇\s*(?:퍼센트|프로|퍼|%)\S{0,4})?[\s?？!.~]*')

_AGAIN = re.compile(r'\s*(?:(?:그럼|그러면|그리고|또|아)\s*)*(?:(?:이번|요번)\s*학기\S{0,2}\s*(?:까지\s*)?(?:(?:다|모두)\s*)?(?:끝나면|끝내면|마치면|통과하면|들으면|하면|치면|포함하면|더하면|까지)|(?:지금|현재)\s*(?:듣는|수강\s*중인)\s*(?:거|것|과목)\S{0,1}\s*(?:까지\s*)?(?:(?:다|모두)\s*)?(?:통과하면|하면|치면|포함하면|더하면|까지)|\S{1,6}만\s*(?:보면|따지면|치면|놓고\s*보면)?)\s*(?:은요|는요|은|는|요)?\s*(?:몇\s*(?:퍼센트|프로|퍼|%)\S{0,4}|얼마\S{0,4})?[\s?？!.~]*')   # [12-26 F373] '(졸업까지 몇 퍼센트 왔어?) 이번 학기 끝나면?'·'전공만 보면?'


def upto(q, courses, adm):
    """'2학년까지'·'지난 학기까지'·'작년까지' → (표시, 거르기). 읽지 못하면 None."""
    order = {'1': 0, '하계': 1, '2': 2, '동계': 3}; at = lambda c: (int(c['년도']), order.get(str(c.get('학기')), 9))
    m = re.search(r'((?:[1-4]\s*학년(?:\s*[12]\s*학기)?|(?:지난|저번|직전)\s*학기|(?:재)?작년|지난\s*해|올해|20\d\d\s*(?:년도?|학년도)?(?:\s*-?\s*[12]\s*학기?)?)\s*\S{0,2}?)\s*까지', q)
    if not m: return None
    head = m[1].strip(); w = N._when(head + (' 때' if re.fullmatch(r'[1-4]\s*학년', head) else ''), courses, adm); dated = [c for c in courses if str(c.get('년도') or '').isdigit()]
    if not w: return None
    hit = [at(c) for c in dated if w[1](c)]
    if not hit: return None
    last = max(hit); return '%s까지' % re.sub(r'\s*(?:때)?\s*=.*', '', w[0]).strip(), (lambda c: str(c.get('년도') or '').isdigit() and at(c) <= last)


_VERSUS = re.compile(r'비교|각각|차이|따로|(?:학년|학기)\s*(?:별|마다)|더\s*(?:높|많|크|큰|커|컸|낮|적)|(?:제일|가장|젤)|어느(?!\s*정도)|어떤|언제|변했|변화|바뀌|달라|늘었|줄었|늘어|줄어|보다|대비|에\s*비해')
_POINT = re.compile(r'(?:지난|저번|직전|이번|요번)\s*학기|재작년|작년|지난\s*해|올해|금년|20\d\d\s*(?:년도?|학년도)?(?:\s*-?\s*[12]\s*학기)?|[1-4]\s*학년\s*[12]\s*학기|(?<!\d)[1-4]\s*-\s*[12](?!\d)|(?<![\d,·~])[1-4]\s*학년(?!\s*(?:과목|전공|교양|편성|필수))')


def _times(q, courses, adm):
    """[12-26 F369] 견주거나 하나씩 물은 기간들 → [(표시, 거르기)] — '1학년때랑 2학년때 전공 비중 비교해줘'(두 해를 한데 합친 51.6%만 주어 답이 막힘), '학기별 전공 비중', '전공 비중 제일 높은 학기'. 견주는 말이 아니면 [], 견주는 말인데 읽지 못한 기간이 있으면 None."""
    q = S._PROFILE.sub(' ', q); order = {'1': 0, '하계': 1, '2': 2, '동계': 3}; dated = [c for c in courses if str(c.get('년도') or '').isdigit()]; at = lambda c: (int(c['년도']), str(c.get('학기')))
    real = sorted({at(c) for c in dated if at(c)[1] in ('1', '2')}); levels = N._levels(q)
    if not _VERSUS.search(q) or not real: return []
    if levels: want = ['%d학년 때' % n for n in levels]
    elif re.search(r'학년\s*(?:별|마다)|(?:어느|어떤|몇)\s*학년|학년(?:이|은)?\s*언제', q): want = ['%d학년 때' % n for n in range(1, (len(real) + 1) // 2 + 1)]
    elif re.search(r'학기\s*(?:별|마다)|(?:어느|어떤|무슨)\s*학기|학기(?:가|는)?\s*(?:언제|어디|뭐)', q):
        terms = sorted({at(c) for c in dated}, key=lambda t: (t[0], order.get(t[1], 9))); now = {at(c) for c in dated if not (c.get('성적') or '').strip()}
        return [('%d-%s%s%s' % (t[0], t[1], '학기' if t[1] in ('1', '2') else ' 계절학기', '(지금 듣는 과목 포함)' if t in now else ''), (lambda c, t=t: str(c.get('년도') or '').isdigit() and at(c) == t)) for t in terms] if len(terms) > 1 else []
    else: want = list(dict.fromkeys(re.sub(r'^([1-4]) ?학년$', r'\1학년 때', re.sub(r'\s+', ' ', m[0]).strip()) for m in _POINT.finditer(q)))
    got = [N._when(w, courses, adm) for w in want]
    return [] if len(got) < 2 else [(w[0], w[1]) for w in got] if all(got) and len({w[0] for w in got}) == len(got) else None


def _versus(q, times, kinds, areas, inner, courses):
    """기간마다의 비중을 하나씩."""
    base = _kind_of(S._kinds(inner[1])[0][1]) if inner else None; name = S._kinds(inner[1])[0][0] if inner else ''
    if inner: rest = q[:inner.start()] + ' ' + q[inner.end():]; kinds = [k for k in S._kinds(rest) if k[0] != name]
    fs = [(n, _kind_of(i)) for n, i in kinds] + list(areas); rows, vals = [], []
    if not fs: return {}
    for label, f in times:
        if '지금 듣는' not in label and any(f(c) and not (c.get('성적') or '').strip() for c in courses): label += ' — 지금 듣는 과목 포함'
        cs = C.counted([c if (c.get('성적') or '').strip() else {**c, '성적': 'P'} for c in courses if f(c)]); cs = [c for c in cs if not base or base(c)]; whole = _cr(cs)
        if not whole: rows.append('%s: %s학점 없음' % (label, name + ' ' if name else '')); continue
        got = [(n, _cr([c for c in cs if g(c)])) for n, g in fs]; vals.append((100 * got[0][1] / whole, re.split(r' = | — ', label)[0])); rows.append('%s: %s%s학점 가운데 %s' % (label, name + ' ' if name else '', _n(whole), ', '.join('%s %s학점 = %s%%' % (n, _n(v), _n(round(100 * v / whole, 1))) for n, v in got)))
    out = {'기간마다': rows}
    if len(fs) == 1 and len(vals) > 1:
        vals.sort(key=lambda x: -x[0]); out['답'] = '%s 비중이 가장 높은 때: %s(%s%%)%s' % (fs[0][0], vals[0][1], _n(round(vals[0][0], 1)), ', 그다음 %s(%s%%), 차이 %s%%포인트' % (vals[1][1], _n(round(vals[1][0], 1)), _n(round(round(vals[0][0], 1) - round(vals[1][0], 1), 1))) if len(vals) == 2 else ', 가장 낮은 때: %s(%s%%)' % ('·'.join(l for v, l in vals if v == vals[-1][0]), _n(round(vals[-1][0], 1)))) if vals[0][0] != vals[1][0] else '%s 비중이 가장 높은 때: %s(모두 %s%%)' % (fs[0][0], '·'.join(l for v, l in vals if v == vals[0][0]), _n(round(vals[0][0], 1)))
    return {'기간마다 이수한 학점 가운데 차지하는 비율': out}


def _pool(q, result, courses, after):
    """질문의 기간 → (표시, 과목들) · None(기간을 말하지 않음) · False(읽지 못함)."""
    text = _SO_FAR.sub(' ', S._PROFILE.sub(' ', q)); adm = (result.get('범위') or {}).get('입학연도')
    if S._THRU.search(text) or S._ENDS.search(text) and re.search(r'(?:이번|요번)\s*학기', text): return ('지금 듣는 과목까지', C.counted([c if (c.get('성적') or '').strip() else {**c, '성적': 'P'} for c in courses]))
    if not _TIME.search(text): return None
    w = upto(text, courses, adm) if '까지' in text else None if re.search(r'부터|이후|이전|빼고', text) else N._when(text, courses, adm)
    if not w: return False
    now = w[0] == '지금 듣는 과목'; cs = [c for c in courses if w[1](c)]
    return (w[0], C.counted([{**c, '성적': 'P'} for c in cs] if now else cs))


def _areas(kg, q):
    """→ [(이름, 거르기)] — 영역 이름은 그래프·성적표에 적힌 것만. '균형교양 중에 자연과학'처럼 앞부분만 부른 이름은 하나로 정해질 때만."""
    flat = lambda s: re.sub(r'[\s·,]', '', str(s or '')); hit = list(N._parts(kg, q)[1])
    names = {flat(x): x for x in ({(c['attrs'] or {}).get('area') for c in kg.courses.values()} | {n['name'] for n in kg.nodes.values() if n.get('kind') == '영역'}) if x}
    if not hit:
        for w in re.findall(r'(?<![가-힣A-Za-z0-9])([가-힣A-Za-z]{2,}?)(?:\s*(?:영역|분야|쪽))?(?:이랑|랑|하고|과|와|은|는|이|가|도|의|을|를|에서|만)?(?![가-힣A-Za-z0-9])', q):
            fits = [k for k in names if k.startswith(w) and '전공' not in k and not S._kinds(names[k])]
            if len(fits) == 1 and fits[0] not in hit: hit.append(fits[0])
    return [(names.get(h, h), (lambda c, h=h: flat(G._sub(c.get('이수구분'))) == h)) for h in hit]


def _kind_of(item): f = C._area(item); return lambda c: f(*G._cat(c.get('이수구분')), G._sub(c.get('이수구분')))


def _cr(cs): return sum(c.get('학점') or 0 for c in cs)


def _at(whole, v, at):
    if not at: return ''
    goal = whole * at[0] / at[1]; name = '절반' if at == (1, 2) else '%d분의 %d' % (at[1], at[0])
    return ' — %s(%s학점, %s%%)%s' % (name, _n(round(goal, 1)), _n(round(100 * at[0] / at[1], 1)), '에 못 미침' if v < goal else '과 같음' if v == goal else '을 넘음')


def _chain(prev):
    """앞 질문들(가까운 것부터) — '(졸업 달성률 몇 퍼센트야?) 이번 학기 끝나면? → 전공만 보면?'처럼 주제나 때만 바꾼 질문은 건너 그 앞까지."""
    for x in reversed([prev] if isinstance(prev, str) else list(prev or [])):
        x = re.sub(r'몇\s*(?:대|:)\s*몇', '비율 몇 퍼센트', str(x or '')); yield x
        if not (_TOPIC.fullmatch(x) or _AGAIN.fullmatch(x)): return


def share(kg, user, result, after, courses, prev=''):
    q, read = (re.sub(r'몇\s*(?:대|:)\s*몇', '비율 몇 퍼센트', str(user.get(k) or '')) for k in ('질문', '질문 풀이')); prev = next((x for x in _chain(prev) if S._SHARE.search(x)), '')
    if not S._SHARE.search(q) and S._SHARE.search(str(prev or '')) and S._SHARE.search(read) and _AGAIN.fullmatch(q) and re.search(r'학기|듣는|수강', q): q = S._PROFILE.sub(' ', re.sub(r'[?？!.~\s]+$', '', q) + ' ' + str(prev))      # '(졸업 달성률 몇 퍼센트야?) 이번 학기 끝나면?'
    elif not S._SHARE.search(q) and S._SHARE.search(str(prev or '')) and S._SHARE.search(read) and (_TOPIC.fullmatch(q) or _AGAIN.fullmatch(q)): q = S._PROFILE.sub(' ', read)   # '(전공 비중이 얼마야?) 그럼 교양은?'
    m = S._SHARE.search(q); weigh = bool(re.search(r'비중|비율|차지|퍼센트|%|퍼(?![즐스펙블팩])|프로(?![그젝세필])', q))
    times = _times(q, courses, (result.get('범위') or {}).get('입학연도')) if m and weigh else []
    if not m or times is None or S._OTHER.search(q) or not times and _EACH_TIME.search(_SO_FAR.sub(' ', q)) or re.search(r'(?<![A-Za-z])[ABCDFP](?:[+0]|\s*제로|\s*플|(?![A-Za-z]))', q) or re.search(S._IF, re.sub(r'(?:이번|요번)\s*학기\S*\s*(?:다\s*)?(?:들으면|이수하면)', ' ', q)) or '과목' in re.sub(r'(?:듣는|수강\s*중인|듣고\s*있는)\s*과목', '', q): return {}
    if '비중' in q and re.search(r'졸업|기준|요건', q): return {}   # [F360] '졸업학점에서 전공 비중이 몇 퍼센트야?'는 규정(78 / 130)
    if times: return _versus(q, times, S._kinds(q) or S._kinds(read), _areas(kg, q), _IN.search(q), courses) if not _LEFT.search(q) else {}
    judged = result.get('결론') not in (None, '판정하지 않음'); pool = _pool(q, result, courses, after)
    if pool is False: return {}
    at = S._part_of(q); kinds = S._kinds(q); areas = _areas(kg, q); inner = _IN.search(q); left = _LEFT.search(q); had = pool[1] if pool else C.counted(courses); when = '%s ' % pool[0] if pool else ''; thru = bool(pool) and pool[0] == '지금 듣는 과목까지'
    took = '이수한' if not pool or not thru and pool[0] != '지금 듣는 과목' else '이수하게 되는(모두 통과한다고 볼 때)' if thru else '듣는'
    def split(title, whole, got, extra=''):
        if not whole: return {}
        return {title: {'답': ' / '.join('%s %s학점 = %s%%%s' % (n, _n(v), _n(round(100 * v / whole, 1)), _at(whole, v, at)) for n, v in got) + extra}}
    if left and judged and kinds:   # 남은 학점 가운데
        res = after[0] if thru and after else result; parts = [(n, S._need(res, i)) for n, i in (('교양', '교양 학점'), ('전공', '전공 학점'), ('자유선택', '졸업 잔여학점'))]; need = (res.get('모든 요건을 채우는 데 더 들어야 할 학점') or {}).get('최소'); total = sum(v[1] for _k, v in parts if v)
        got = [(n, S._need(res, i)) for n, i in kinds]
        if pool and not thru or any(v is None for _k, v in [*parts, *got]) or need != total: return {}
        return split('남은 학점 가운데 차지하는 비율', total, [('남은 %s학점(%s) 가운데 %s' % (_n(total), ' + '.join('%s %s' % (n, _n(v[1])) for n, v in parts), n), v[1]) for n, v in got])
    if inner and not (_ALL.search(q) and _ALL.search(q).start() <= inner.start()):   # '교양 중에 인문예술 비중', '들은 전공 가운데 전필이 절반은 돼?'
        name, item = S._kinds(inner[1])[0]; rest = q[:inner.start()] + ' ' + q[inner.end():]; subs = {'균형교양': set(), '기초교양': set()}.get(name, S.OVER.get(name, set()))
        got = [(n, _cr([c for c in had if _kind_of(i)(c)])) for n, i in S._kinds(rest) if n in subs] + [(n, _cr([c for c in had if f(c) and _kind_of(item)(c)])) for n, f in areas]
        fill = not re.search(r'비중|비율|차지|(?:이|가)\s*(?:몇|절반|반(?=\s|은|을|이|도)|\d\s*분의)', rest) and re.search(r'채웠|채워|채운|남|모자|부족|기준|들었|들어|이수했|이수해|끝|넘|했', rest) and not re.search(r'(?:들은|이수한|딴|취득한)\s*$', q[:inner.start()])   # '전공 중에 전필 절반은 들었어?'는 전필 기준의 절반
        if got and not fill:
            base = [c for c in had if _kind_of(item)(c)]; whole = _cr(base); out = split('%s%s %s 가운데 차지하는 비율' % (when, took, name), whole, [('%s%s %s %s학점 가운데 %s' % (when, took, name, _n(whole), n), v) for n, v in got])
            rows = S._rows(result); std = S._std(rows.get(item)); need = [(n, S._std(rows.get(i))) for n, i in S._kinds(rest) if n in subs and S._std(rows.get(i))]
            if out and (at or '졸업 기준의 비율도' in read) and std and need: next(iter(out.values()))['졸업 기준으로 보면'] = ' / '.join('%s 기준 %s학점 가운데 %s 기준 %s학점 = %s%%' % (name, _n(std), n, _n(v), _n(round(100 * v / std, 1))) for n, v in need)
            return out
        if S._kinds(rest): kinds = [k for k in S._kinds(rest) if k[0] in subs] or kinds
        elif weigh and not re.search(_FILL, q) and not areas and re.search(r'비중|차지', q): return {}
    kinds = kinds or ([] if re.search(r'졸업', q + read) or areas else S._kinds(read))
    if (_ALL.search(q) or re.search(r'비중|차지', q) or '비율' in q and not _FILL.search(_ALL.sub(' ', q))) and (kinds or areas):   # 이수한 학점 전체 가운데
        whole = _cr(had); got = [(n, _cr([c for c in had if _kind_of(i)(c)])) for n, i in kinds] + [(n, _cr([c for c in had if f(c)])) for n, f in areas]
        two = ' — %s = %s' % (' 대 '.join(n for n, _v in got), ' 대 '.join(str(_n(v)) for _k, v in got)) if len(got) == 2 and S._apart(kinds) and '비율' in q else ''
        out = split('%s%s 학점 가운데 차지하는 비율' % (when, took), whole, [('%s%s %s학점 가운데 %s' % (when, took, _n(whole), n), v) for n, v in got], two); rows = S._rows(result); std = S._std(rows.get('졸업학점')); need = [(n, S._std(rows.get(i))) for n, i in kinds if S._std(rows.get(i))]
        if out and '졸업 기준의 비율도' in read and std and need and not areas: next(iter(out.values()))['졸업 기준으로 보면'] = ' / '.join('졸업학점 %s학점 가운데 %s 기준 %s학점 = %s%%' % (_n(std), n, _n(v), _n(round(100 * v / std, 1))) for n, v in need)
        return out
    if re.search(r'비중|차지', q) or not judged or areas or pool and not thru: return {}
    if not (kinds or re.search(r'졸업|학점|요건|(?:달성|이수|진행|진척|충족)\s*(?:률|율|도)', q + ' ' + read)): return {}
    return _filled(user, result, after, q, [i for _k, i in kinds] or ['졸업학점'], at, thru)


def _filled(user, result, after, q, items, at, thru):
    """요건 기준 가운데 채운 비율 — '졸업학점 절반은 넘었어?', '졸업까지 몇 프로 온 거야'."""
    def text(res):
        rows, out = S._rows(res), []
        for i in items:
            std, (_k, v) = S._std(rows.get(i)), C._total(res, i)
            if i == '교양 잔여학점': v = C._num((rows.get(i) or {}).get('학생'))   # [12-25 F350] 기준 13학점에 교양 전체 26학점을 견주어 200%라고 함
            if not std or not isinstance(v, (int, float)): return None
            s = '%s 기준 %s학점 가운데 %s학점 = %s%%' % (i, _n(std), _n(v), _n(round(100 * v / std, 1)))
            if not at and re.search(r'남|모자|부족|더\s*(?:들어|채워)', q): s = '%s 기준 %s학점 가운데 %s학점 남음 = %s%%(채운 것은 %s학점 = %s%%)' % (i, _n(std), _n(max(0, std - v)), _n(round(100 * max(0, std - v) / std, 1)), _n(v), _n(round(100 * v / std, 1)))
            if at:
                half = std * at[0] / at[1]; name, d = '절반' if at == (1, 2) else '%d분의 %d' % (at[1], at[0]), v - half
                s = '%s 기준 %s학점의 %s = %s학점, 지금 %s학점 → %s(%s%%)' % (i, _n(std), name, _n(round(half, 1)), _n(v), '%s학점 넘음' % _n(round(d, 1)) if d > 0 else '딱 그만큼임' if not d else '아직 못 미침, %s학점 모자람' % _n(round(-d, 1)), _n(round(100 * v / std, 1)))
            low = (res.get('모든 요건을 채우는 데 더 들어야 할 학점') or {}).get('최소') if i == '졸업학점' else None
            if low and low > max(0, std - v): s += '. 학점 합계만 본 비율이고, 구분마다의 기준까지 모두 채우려면 최소 %s학점이 더 필요함' % _n(low)   # [12-26 F372] 데이타통신·자유선택이 남은 4학년에게 '0%% 남음'
            out.append(s)
        return ' / '.join(out)
    now = text(result)
    if not now: return {}
    rows = result.get('요건별') or []; met = sum(r.get('결과') == '충족' for r in rows)
    return {'기준 가운데 채운 비율': {**S._both(now, text(after[0]) if after else None, thru or S._thru(user)), **({'요건의 수로 보면': '확인한 요건 %d가지 가운데 %d가지를 채움' % (len(rows), met)} if '요건' in q and rows else {})}}
