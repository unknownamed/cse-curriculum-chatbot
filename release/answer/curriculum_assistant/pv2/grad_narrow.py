"""[12-25 F315] 이수 과목을 질문의 조건으로 거른 값 — 언제(지난 학기·계절학기·N학년 때·연도)·구분·성적·학점이 겹친 질문.
'전공에서 C 뜬 과목', '지난 학기에 딴 학점', '계절학기에 들은 교양', '1학년 때 들은 교양'. 과목은 값표에 모두 있지만 모델이 40여 줄을 눈으로 거르고 더해야 했다.
질문의 말을 조건으로 다 읽지 못하면 아무것도 붙이지 않는다(전처럼 값표로 답함). 모델 없음, 과목·영역 이름을 손으로 적지 않음."""
import re

from . import grad_compute as C
from . import grad_focus as GF
from . import grad_judge as G

_NO = re.compile(r'언제\s*(?:나(?!왔|온)|떠|뜨|발표|공개|올라)|정정|이의\s*신청|빼고|빼면|빼도|말고|제외|안\s*(?:들|받|나|한|했)|못\s*(?:들|받|한|했)|(?:듣|받|이수하)지\s*(?:않|못)|미이수|남은|남았|(?<![가-힣])더(?![가-힣])|추가로|앞으로|들어야|들을|이수할|이수해야|채워|신청|열리|열려|열림|개설|편성|배치|로드맵|추천|가능|인정|졸업|친구|동생|선배|후배|면제|재수강|재이수|다시|평점|평균|기준|최소|최대|부족|모자|충족|[가-힣]면(?=\s|[,.?？]|$)|포함|합치|합쳐|더하|더해|통과|부터|이후|이전|끝|마치|마쳤|학기\s*(?:인데|이고|이야|이라|라서|재학|다니)|학년\s*(?:인데|이고|이야|이라|라서|재학|다니)|제일|가장|젤|최고|최저|비교|차이|보다|까지|이상한|권장|필요')
_LAST = re.compile(r'(?:지난|저번|직전|전번|바로\s*전)\s*(?:번\s*)?학기')
_NOW = re.compile(r'(?:이번|요번)\s*학기|지금\s*(?:학기|듣|수강)|듣고\s*있|듣는\s*(?:중|과목|거|것|전공|교양)|수강\s*(?:중|하는)')
_FIRST = re.compile(r'(?:맨\s*)?첫\s*학기|입학하(?:고|자마자)')
_SEASON = re.compile(r'계절|하계|동계|(?:여름|겨울)\s*(?:학기|방학|에|때|동안)')
_ODD = re.compile(r'(?:지지난|저저번|전전|다음|담|다다음)\s*학기|작년|올해|재작년|내년|최근|요즘|몇\s*학[기년]|어느\s*학[기년]|학기\s*(?:별|마다|당)|학년\s*(?:별|마다|당)|매\s*학기|\d\s*학기\s*(?:동안|째|차)')
_TOOK = re.compile(r'들은|들었|들엇|이수한|이수했|이수하|이수학점|수강한|수강했|받은|받았|받앗|땄|딴|뜬|떴|나온|나왔|맞은|취득|채운|성적|듣는|듣고|듣지|뭐였|얼마였|있었')
_BARE = re.compile(r'(?<![A-Za-z0-9])([ABCD])(?![A-Za-z0-9+])\s*(?:학점|성적)?\s*(?:를|을|이|가|로|만|은|는)?\s*(?:받|뜬|떴|뜨|나온|나왔|맞|몇|있|인\s)')
_CREDIT = re.compile(r'(?<![\d.])([0-9])\s*학점\s*(?:짜리|인\s*(?:과목|거|것|게|건|수업)|과목|수업)')
_BACK = re.compile(r'그\s*중|거기|그때|그\s*학기|이\s*중|저\s*중|^\s*(?:그럼|그러면|그리고|근데|아\s*그리고)?\s*\S{1,8}(?:은|는|도)?\s*(?:요|여|욤)?\s*[?？]*\s*$')
KEY = '질문의 조건에 맞는 이수 과목'
PREV = '(셈에만 쓰는 앞 질문)'


def whole_term(q):
    """[12-25 F317] 때와 '이수학점·총학점'을 스스로 다 말한 질문인가 — 앞 질문의 구분을 이어 붙이지 않는다."""
    return bool((_LAST.search(q) or _FIRST.search(q) or _SEASON.search(q) or re.search(r'(?:이번|요번)\s*학기|[1-4]\s*학년\s*(?:때|에|동안|[12]\s*학기)', q)) and re.search(r'(?:이수|총|전체|취득)\s*학점', q) and not re.search(r'그\s*중|거기|그거|그것|그\s*과목|이\s*중|중에', q))


def dated(s): return bool(_LAST.search(s) or _FIRST.search(s) or _SEASON.search(s) or re.search(r'학년\s*(?:때|땐|에|동안)|[1-4]\s*학년\s*[12]\s*학기|20\d\d(?!\d|\s*학번)', s))


def timed(s): return dated(s) or bool(re.search(r'(?:이번|요번)\s*학기|(?:지금|현재)\s*(?:듣는|듣고|수강)|수강\s*중|듣고\s*있는', s))   # [12-25 F351] '(이번 학기 전공 몇 학점이야?) 교양은?'


_HAD = re.compile(r'이수한|들은|수강한|취득한|받은|수강\s*중|수강하는|듣는|듣고\s*있')
_VERSUS = re.compile(r'(?:때|학기|학년|방학|20\d\d년도?)(?:에)?(?:는|은|엔|만)(?![가-힣])|땐(?![가-힣])|(?:때|학기에?|방학에?)\s*(?:들은|이수한|딴|받은)\s*(?:건|거는|것은|거|게|것이)(?![가-힣])')   # '1학년 때는 몇 학점 들었어?' — 앞에서 물은 것과 견주는 말이라 구분·성적은 앞 질문의 것
_SAME = re.compile(r'이었|였(?:어|지|더|나|죠|습)|그게|그거|그것|이게|다\s*(?:합|더|해서)|(?:총|모두|전부)\s*(?:몇|얼마)|각각|^\s*(?:그럼\s*|그러면\s*)?(?:(?:다|모두|전부|합쳐서?|합치면|합하면)\s*)*몇\s*학점\S{0,4}\s*[?？!.~]*\s*$')   # '(지난 학기에 뭐 들었지?) 몇 학점이었어?'·[12-26 F357] '몇 학점이야?' — 앞에서 말한 그 과목들


def _up(c): return (c.get('성적') or '').strip().upper()


_LEVELS = re.compile(r'(?<![\d\-.])([1-4](?:\s*(?:학년)?\s*(?:때)?\s*(?:,|·|\.|~|∼|-|/|과|와|이랑|랑|하고|및|부터|\s)\s*[1-4])+)\s*학년(?!\s*[12]\s*학기)')   # [F351] '1.2학년 때'·'1학년 2학년 때'


def _levels(q):
    """'1,2,3학년'·'1~3학년'·'1학년 때랑 2학년' → [1, 2, 3]. 없으면 []."""
    m = _LEVELS.search(q)
    if not m: return []
    got = [int(x) for x in re.findall(r'[1-4]', m[1])]
    if len(set(got)) < 2: return []   # [12-26 F357] '그럼 2학년때'에 풀이 '2학년 때 …'를 이어 붙인 글
    return list(range(got[0], got[1] + 1)) if len(got) == 2 and re.search(r'[~∼-]|부터', m[1]) else sorted(set(got))


def _calendar(q, courses):
    """[12-26 F363] '작년 전공 비중' — 성적표로 올해가 몇 년인지 알 수 있을 때만 '작년·올해·재작년'을 그 연도로 바꾼다(지금 듣는 과목이 있으면 그 해, 1학기까지만 성적이 나왔으면 그 해). 2학기까지 모두 나왔으면 해가 바뀌었는지 알 수 없다."""
    if not re.search(r'작년|지난\s*해|올해|금년', q): return q
    dated = [c for c in courses if str(c.get('년도') or '').isdigit()]; live = [int(c['년도']) for c in dated if not _up(c)]; last = max(((int(c['년도']), {'1': 0, '하계': 1, '2': 2, '동계': 3}.get(str(c.get('학기')), 9)) for c in dated), default=None)
    year = max(live) if live else last[0] if last and last[1] < 2 else None
    if not year: return q
    return re.sub(r'작년|지난\s*해', '%d년' % (year - 1), re.sub(r'올해|금년', '%d년' % year, re.sub(r'재작년', '%d년' % (year - 2), q)))


def _when(q, courses, adm):
    """→ (표시, 거르기, 혼자서도 답이 되는 때인가) · None(때를 말하지 않음) · False(읽지 못하는 때)."""
    q = _calendar(q, courses)
    if _ODD.search(q): return False
    q = re.sub(r'(?<![\d.\-])([1-4])\s*-\s*([12])(?![\d.\-]|\s*학년)\s*(?:학기)?', r'\1학년 \2학기', q)   # [12-25 F334] '2-2 때'
    dated = [c for c in courses if str(c.get('년도') or '').isdigit()]; at = lambda c: (int(c['년도']), str(c.get('학기')))
    real = sorted({at(c) for c in dated if str(c.get('학기')) in ('1', '2')}); now = {at(c) for c in dated if not _up(c)}
    level, year, exact = re.findall(r'([1-4])\s*학년\s*(?:때|땐|에|동안|[12]\s*학기)?', q), re.findall(r'(?<!\d)(20\d\d)(?=\s*(?:년|학년도|-))', q), re.findall(r'(?<!\d)(20\d\d)\s*(?:년도?|학년도|-)\s*([12])(?:\s*학기|(?!\d))', q)
    years, one = None, re.findall(r'(?<![\d\-])([12])\s*학기', q)
    many = _levels(q)
    if many and not one and not year and not _SEASON.search(q):   # [12-25 F334] '1,2학년 때 전공 몇 학점'에 2학년만 셈
        want, a, z = many, many[0], many[-1]
        if not adm or not real or a >= z or real[0] != (int(adm), '1') or len(real) <= (z - 1) * 2 or [t for _y, t in real] != ['1', '2'] * (len(real) // 2) + ['1'] * (len(real) % 2): return False
        years = {y for n in want for y, _t in real[(n - 1) * 2:n * 2]}
        return '%s학년 때 = %s학년도(계절학기까지)' % ('·'.join(map(str, want)), '·'.join(str(y) for y in sorted(years))), (lambda c: at(c)[0] in years), True
    if len(set(level)) > 1 or len(set(year)) > 1 or len(set(one)) > 1 or many: return False
    if level:
        n = int(level[0]); k = (n - 1) * 2
        if not adm or not real or real[0] != (int(adm), '1') or len(real) <= k or [t for _y, t in real] != ['1', '2'] * (len(real) // 2) + ['1'] * (len(real) % 2): return False
        if not re.search(r'[1-4]\s*학년\s*(?:때|땐|에|동안|[12]\s*학기)', q): return False   # '2학년 전공'은 편성 학년일 수 있음
        years = {y for y, _t in real[k:k + 2]}
        if one:
            if len(real) < k + int(one[0]): return False
            t = real[k + int(one[0]) - 1]; return '%s학년 %s학기 = %d-%s학기' % (level[0], one[0], *t), (lambda c: at(c) == t), False
    if _SEASON.search(q):
        want = {'하계'} if re.search(r'하계|여름', q) else {'동계'} if re.search(r'동계|겨울', q) else {'하계', '동계'}; ys = years or ({int(year[0])} if year else None)
        return ' '.join(x for x in ('%s학년' % level[0] if level else '%s년' % year[0] if year else '', '·'.join(sorted(want, key=('하계', '동계').index)) + ' 계절학기') if x), (lambda c: at(c)[1] in want and (not ys or at(c)[0] in ys)), True
    if _LAST.search(q):
        done = [t for t in real if t not in now]
        return ('지난 학기 = %d-%s학기' % done[-1], (lambda c: at(c) == done[-1]), True) if done else False
    if _FIRST.search(q): return ('첫 학기 = %d-%s학기' % real[0], (lambda c: at(c) == real[0]), True) if real else False
    if exact: t = (int(exact[0][0]), exact[0][1]); return '%d-%s학기' % t, (lambda c: at(c) == t), False
    if level: return '%s학년 때 = %s학년도(계절학기까지)' % (level[0], '·'.join(str(y) for y in sorted(years))), (lambda c: at(c)[0] in years), True
    if year: return '%s년' % year[0], (lambda c: at(c)[0] == int(year[0])), True
    if _NOW.search(q):
        if now: return '지금 듣는 과목', (lambda c: not _up(c)), False
        done = real[-1] if real and re.search(r'(?:이번|요번)\s*학기', q) and re.search(r'성적|들었|들은|받|나왔|나온|땄|이수한', q) else None   # [12-25 F334] 성적이 모두 나온 학생의 '이번 학기 성적'은 방금 끝난 학기
        return ('이번 학기(성적이 나온 마지막 학기) = %d-%s학기' % done, (lambda c: at(c) == done), True) if done else False
    return False if re.search(r'학기|학년|방학', q) else None


def _marks(q):
    """→ (표시, 성적들) · None. 'C 받은'은 C+와 C0."""
    got = {}
    for m in GF._RANGE.finditer(q):
        top, low = (GF._ORDER.index(m.group(1) + (m.group(2) or s)) for s in '+0'); w = m.group(3)
        got['%s%s %s' % (m.group(1), m.group(2), '이하' if w == '이하' else '이상' if w == '이상' else '초과' if w in ('위', '초과', '높') else '미만')] = GF._ORDER[top:] if w == '이하' else GF._ORDER[:low + 1] if w == '이상' else GF._ORDER[:top] if w in ('위', '초과', '높') else GF._ORDER[low + 1:]
    if len(got) > 1: return False
    if not got: got = {m.group(1): (m.group(1),) for m in GF._GRADE.finditer(q)} or {m.group(1): (m.group(1) + '+', m.group(1) + '0') for m in _BARE.finditer(q)}
    return ('성적 ' + '·'.join(got), {g for v in got.values() for g in v}) if got else None


def _parts(kg, q):
    """→ [(표시, 거르기)]. 영역 이름은 그래프의 영역·성적표의 구분에 적힌 것만."""
    from .grad_lists import _kinds
    out = [(n, {id(c) for c in ()}, i) for n, i in _kinds(q)]; flat = lambda s: re.sub(r'[\s·,]', '', str(s or '')); t = flat(q)
    names = {flat(x): x for x in ({(c['attrs'] or {}).get('area') for c in kg.courses.values()} | {n['name'] for n in kg.nodes.values() if n.get('kind') in ('영역', '이수영역')}) if x and len(flat(x)) >= 4}
    hit = [k for k in names if k in t]; hit = [k for k in hit if not any(k != x and k in x for x in hit) and k not in {flat(n) for n, _i in _kinds(q)}]   # [12-25 F323] 균형교양은 구분이면서 영역 이름이기도 해 '균형교양 · 1학점짜리: 없음'이 되던 것
    return out, hit


_TOPIC = re.compile(r'(?:은|는|도|에는|엔|때는|땐)\s*(?:요|여|욤)?\s*[?？!.~]*\s*$')   # '1학년 때는?'처럼 무엇을 묻는지는 앞 질문에 둔 말


def narrowed(kg, user, result, courses, *, alone=True, sel=None):
    """→ {KEY(조건): {'답': 'N과목 M학점 — …'}} 또는 {}. alone=False면 조건이 하나뿐일 때는 붙이지 않는다."""
    q, full = str(user.get('질문') or ''), str(user.get('질문 풀이') or '')
    prev = str(user.get(PREV) or ''); plus = lambda s: re.sub(r'(?:(?:그거|그것|이거)\s*)?(?:(?:다|모두|전부|싹)\s*)?(?:합쳐서?|합치면|합하면|합해서?|더하면|더해서?)', ' ', s); from .grad_lists import _kinds
    bare = plus(q) if timed(prev) or timed(q) and len(_kinds(q)) <= 1 else q; full = plus(full)   # [12-26 F357] '지난 학기에 다 합쳐서 몇 학점 들었어?'
    if _NO.search(bare) or not courses: return {}
    from .grad_sums import _PROFILE
    full = _PROFILE.sub(' ', full)   # [12-25 F344] 풀이에 적힌 교육과정 연도·학번은 들은 때가 아니다
    full = re.sub(r'(?:단일|복수|이중|타|다|부)\s*전공', ' ', full)   # [12-26 F357] '컴퓨터공학과 단일전공 학생이 1학년 때 이수한 학점'을 전공만 셈
    had = _HAD.search(full)
    adm = (result.get('범위') or {}).get('입학연도'); text = q
    topic = bool(had and timed(q) and _TOPIC.search(q)) and not re.search(r'뭐|무엇|몇|얼마|언제|어느|어떤|들었|들은|이수', q) and len(re.sub(r'\s', '', q)) <= 14   # [F344] '(지난 학기 교양 몇 학점 들었어?) 1학년 때는?'
    same = not timed(q) and timed(prev) and timed(full) and had and not re.search(r'학기|학년|지금까지|여태|전체', q) and len(re.sub(r'\s', '', q)) <= 24 and _SAME.search(q)   # [12-25 F351]
    if topic or same or _BACK.search(q) or not timed(q) and not re.search(r'학기|학년|지금까지|여태|전체|모두|전부|총', q) and timed(full) and had and len(re.sub(r'\s', '', q)) <= 16 and re.search(r'(?:전공|교양|전필|전선|균교|기교|확교|필수|선택|잔여|기초|균형|확대)\S{0,2}?(?:[은는](?=\s|\?|$|몇)|만(?=\s))|^\s*(?:그럼|그러면)' + (r'|(?:전공|교양|전필|전선|균교|기교|확교)\S{0,2}\s*몇' if timed(prev) else ''), q):   # 앞의 때를 잇는 말은 '전공은?'처럼 앞과 견주는 말만 — '사회와문화 쪽으로 들은 과목 알려줘'는 전체를 물은 말[F340]
          # [12-25 F335] 앞 질문의 때를 이어 짧게 물은 말은 질문 풀이에서 때를 읽는다
        if _NO.search(full): return {}
        text = '%s %s' % (q, full)
    if re.search(r'(?:이번|요번)\s*학기', q) and re.search(r'이수한|들은|받은|취득한', full) and all(_up(c) for c in courses): text += ' 들은'   # [F351] 성적이 모두 나온 학생의 '이번 학기 전공 몇 학점이야?'
    if not _TOOK.search(text) and not _HAD.search(text) and not re.search(r'몇\s*(?:학점|과목|개)|뭐|뭔|무엇|목록|알려|보여', q): return {}
    when, mark, (kinds, areas) = _when(text, courses, adm), _marks(text), _parts(kg, text); cred = _CREDIT.search(text)
    versus = _VERSUS.search(q)   # [12-25 F351] '(나 교양 몇 학점 들었어?) 1학년 때는 몇 학점 들었어?'에 1학년 전체 34학점을 답함(교양은 22)
    if when and not kinds and not areas and not re.search(r'총|전체|모두|전부|다\s*해서', q) and (versus or (_TOPIC.search(q) or not re.search(r'학점|(?:몇|얼마)\s*(?:과목|개)', q)) and not re.search(r'과목|뭐|무엇', q)):   # [F344] '저번학기에 몇 학점 들었지?'처럼 다 말한 물음은 좁히지 않는다   # [12-25 F336] '지난 학기 교양 이수학점 얼마야? → 1학년 때 이수학점은?' — 구분은 질문 풀이에 있다
        told = _parts(kg, full)
        if len(told[0]) + len(told[1]) == 1: kinds, areas = told
    if when and mark is None and versus and _marks(full): mark = _marks(full)   # '(나 A+ 몇 개야?) 1학년 때는 몇 개야?'
    if when is False or mark is False or len(kinds) > 2 or len(areas) > 1 or (areas and len(kinds) > 1): return {}
    n = bool(when) + bool(mark) + bool(kinds or areas) + bool(cred)
    if n < 1 or n == 1 and not (when and when[2] and alone) or not (when or mark or cred): return {}
    took = _TOOK.search(text) or re.search(r'이수한|이수했|들은|들었|수강한|수강했|취득한|받은', full)
    if not when and not took and not (mark and re.search(r'몇\s*(?:과목|개|학점)', q)): return {}   # [12-25 F335] '전공 B 이상 몇 개야?'
    from .grad_context import BOTH, OWN, target
    mine = target(sel) in (OWN, BOTH) if sel else False   # [12-25 F344] '이번 학기 전공 몇 학점이야?'·'2028-1 전공 몇 학점?' — 본인 기록을 물은 것으로 읽혔을 때
    if when and not took and not (_LAST.search(text) or _FIRST.search(text) or re.search(r'학년\s*때|그때', text) or mine and (when[0] == '지금 듣는 과목' or re.search(r'20\d\d\s*(?:-|년도?|학년도)\s*[12]', q))): return {}   # [F335] '계절학기에 전공 뭐 있어?'·'3학년 1학기 전필 뭐 있어?'는 편성을 물은 말일 수 있다
    flat = lambda s: re.sub(r'[\s·,]', '', str(s or '')); gone = GF._erased(courses)
    base = [c for c in courses if (not when or when[1](c)) and (not mark or _up(c) in mark[1]) and (not cred or (c.get('학점') or 0) == int(cred[1]))]
    if areas: base = [c for c in base if flat(G._sub(c.get('이수구분'))) == areas[0] or flat(c.get('이수구분')).endswith(areas[0])]
    groups = [(k, [c for c in base if C._area(i)(*G._cat(c.get('이수구분')), G._sub(c.get('이수구분')))]) for k, _x, i in kinds] or [('', base)]
    label = ' · '.join(x for x in (when[0] if when else '', areas[0] if areas else '·'.join(k for k, _g in groups if k), mark[0] if mark else '', '%s학점짜리' % cred[1] if cred else '') if x)
    where = bool(re.search(r'영역|이수\s*구분|무슨\s*교양|어떤\s*교양|교양\s*종류', q))   # [12-25 F340] '여름에 들은 거는 어느 영역이에요?'
    now = bool(when) and when[0] == '지금 듣는 과목'; num = lambda c: '%s학점%s' % (G._num(c.get('학점') or 0), '(%s)' % c['이수구분'] if where and c.get('이수구분') else '')
    def say(cs):
        ok = [c for c in cs if now or mark or _up(c) in G.PASS_GRADES]; lost = [c for c in cs if not now and not mark and _up(c) and _up(c) not in G.PASS_GRADES]; open_ = [c for c in cs if not now and not _up(c)]
        old = [c for c in ok if id(c) in gone]
        head = '%d과목 %s학점%s' % (len(ok), C._credits(ok if now or not mark else [c for c in ok if _up(c) in G.PASS_GRADES]), '(지금 듣는 중 — 아직 얻은 학점이 아님)' if now else '') if ok else '없음(0과목 0학점)'
        out = head + (' — ' + ', '.join('%s %s%s' % (c.get('과목명'), num(c), ' ' + c['성적'] if _up(c) else '') for c in ok) if ok and len(ok) <= 24 else '')
        if lost: out += ' | 들었지만 학점을 얻지 못한 과목(위 수에 없음) %d과목: %s' % (len(lost), ', '.join('%s %s' % (c.get('과목명'), c['성적']) for c in lost))
        if open_: out += ' | 성적이 아직 없는 과목(위 수에 없음) %d과목 %s학점: %s' % (len(open_), C._credits(open_), ', '.join(c.get('과목명') for c in open_))
        if old: out += ' | 위 가운데 뒤에 다시 이수해 졸업학점으로는 세지 않는 기록 %d과목 %s학점: %s' % (len(old), C._credits(old), ', '.join('%s %s' % (c.get('과목명'), c.get('성적')) for c in old))
        return out
    each = [(n, _when('%d학년 때' % n, courses, adm)) for n in _levels(text)] if when and len(groups) == 1 and re.search(r'각각|따로|학년\s*별|(?:학점|과목)\s*씩', q) else []
    if len(each) > 1 and all(w for _n, w in each): return {'%s(%s)' % (KEY, label): {**{'%d학년 때' % n: say([c for c in groups[0][1] if w[1](c)]) for n, w in each}, '모두': say(groups[0][1]).split(' — ')[0]}}   # [12-25 F344] '1학년 때랑 2학년 때 전공 각각 몇 학점이야?'
    from .grad_sums import _apart
    both = {'합': '%s학점' % C._credits([c for _k, cs in groups for c in cs if now or _up(c) in G.PASS_GRADES])} if len(groups) == 2 and _apart([(k, None) for k, _c in groups]) and re.search(r'총|모두|전부|다\s*해서|몇\s*학점', q) and not re.search(r'각각|씩', q) else {}
    return {'%s(%s)' % (KEY, label): {'답': say(groups[0][1])} if len(groups) == 1 else {**both, **{k: say(cs) for k, cs in groups}}}


_PER_TERM = re.compile(r'학기\s*(?:별|마다|당)|매\s*학기|(?:제일|가장|젤|최고로)\s*(?:\S+\s+){0,2}?(?:많|적|빡|널널|널럴|여유|힘들)\S*\s*(?:\S+\s+){0,2}?학기|학기\S{0,2}\s*(?:\S+\s+){0,2}?(?:제일|가장|젤)\s*(?:\S+\s+){0,2}?(?:많|적|빡|널널|널럴)')
_AHEAD = re.compile(r'까지|들어도|한도|상한|앞으로|남은|남았|들어야|들을|들으면|채워야|채우|배분|편성|개설|기준|권장|최소|최대|신청|가능|추천|평점|평균|성적')


_SO_FAR = re.compile(r'(?:지금|현재|여태|이제|오늘|그동안|이번|저번|지난|전번)\s*(?:학기)?\s*까지')   # [12-25 F344] '지금까지 학기별로 몇 학점씩 들었어?'에 학기별 칸이 없음


def _ahead(q): return _AHEAD.search(_SO_FAR.sub(' ', q))


def by_term(user, courses):
    """'학기별로 몇 학점씩 들었는지'·'제일 적게 들은 학기' — 정규 학기마다 얻은 학점."""
    q = str(user.get('질문') or '')
    if not _PER_TERM.search(q) or _ahead(q) or not re.search(r'학점|많|적|빡|널', q) or re.search(r'이름|목록|정리|나열|나눠|묶어', q): return {}   # 과목까지 학기별로 보여 달라는 질문은 이수 과목 전체 목록이 답
    from .grad_lists import _kinds
    kinds = _kinds(q)
    if len(kinds) > 1: return {}
    rows, live = {}, {}
    for c in courses:
        if str(c.get('년도') or '').isdigit() and (not kinds or C._area(kinds[0][1])(*G._cat(c.get('이수구분')), G._sub(c.get('이수구분')))): rows.setdefault((int(c['년도']), str(c.get('학기'))), []).append(c)
    if not rows: return {}
    order = {'1': 0, '하계': 1, '2': 2, '동계': 3}; got = {}
    for t in sorted(rows, key=lambda t: (t[0], order.get(t[1], 9))):
        ok = [c for c in rows[t] if _up(c) in G.PASS_GRADES]; now = [c for c in rows[t] if not _up(c)]; v = sum(c.get('학점') or 0 for c in ok); name = '%d-%s%s' % (t[0], t[1], '학기' if t[1] in ('1', '2') else ' 계절학기')
        got[name] = '%d과목 %s학점' % (len(ok), G._num(v)) + (' · 지금 듣는 중 %d과목 %s학점' % (len(now), C._credits(now)) if now else '')
        if t[1] in ('1', '2') and not now: live[name] = v
    out = {'학기마다 이수한 것': got}; gone = GF._erased(courses); old = [c for cs in rows.values() for c in cs if id(c) in gone and _up(c) in G.PASS_GRADES]
    if old: out['위 수에 들어 있지만 뒤에 다시 이수해 졸업학점으로는 세지 않는 기록'] = ', '.join('%s %s학점(%s학기)' % (c.get('과목명'), G._num(c.get('학점') or 0), GF._term(c)) for c in old)   # [12-25 F336]
    if len(live) > 1:
        for word, f in (('가장 많이 이수한 정규 학기', max), ('가장 적게 이수한 정규 학기', min)): k = f(live.values()); out[word] = '%s(%s학점)' % (', '.join(n for n, v in live.items() if v == k), G._num(k))
    return {'학기별로 이수한 학점%s' % ('(%s)' % kinds[0][0] if kinds else ''): out}


def by_level(user, result, courses):
    """[12-25 F351] '학년별로 전공 몇 학점 들었어?' — 학년마다(계절학기까지) 얻은 학점."""
    from .grad_lists import _kinds
    q = str(user.get('질문') or ''); kinds = _kinds(q)
    if not re.search(r'학년\s*(?:별|마다)', q) or _ahead(q) or len(kinds) > 1 or not re.search(r'학점|과목|들었|들은|이수', q) or re.search(r'이름|목록|정리|나열|나눠|묶어|편성|개설', q) or re.search(r'뭐|뭘|무엇|무슨|어떤|과목\s*(?:좀\s*)?(?:알려|보여|말해)', q) and not re.search(r'몇|얼마', q) or not re.search(r'들었|들은|이수|땄|딴|취득', '%s %s' % (q, user.get('질문 풀이') or '')): return {}
    adm = (result.get('범위') or {}).get('입학연도'); out = {}
    for n in range(1, 5):
        w = _when('%d학년 때' % n, courses, adm)
        if not w: break
        cs = [c for c in courses if w[1](c) and (not kinds or C._area(kinds[0][1])(*G._cat(c.get('이수구분')), G._sub(c.get('이수구분'))))]; ok = [c for c in cs if _up(c) in G.PASS_GRADES]; now = [c for c in cs if not _up(c)]
        out[w[0]] = '%d과목 %s학점' % (len(ok), C._credits(ok)) + (' · 지금 듣는 중 %d과목 %s학점' % (len(now), C._credits(now)) if now else '')
    if not out: return {}
    gone = GF._erased(courses); old = [c for c in courses if id(c) in gone and _up(c) in G.PASS_GRADES and (not kinds or C._area(kinds[0][1])(*G._cat(c.get('이수구분')), G._sub(c.get('이수구분'))))]
    if old: out['위 수에 들어 있지만 뒤에 다시 이수해 졸업학점으로는 세지 않는 기록'] = ', '.join('%s %s학점(%s학기)' % (c.get('과목명'), G._num(c.get('학점') or 0), GF._term(c)) for c in old)
    return {'학년별로 이수한 학점%s' % ('(%s)' % kinds[0][0] if kinds else ''): out}


def by_area(kg, user, courses):
    """'균교 영역별로 몇 학점씩 들었어?' — 균형교양 영역마다 들은 과목과 학점."""
    q = str(user.get('질문') or '')
    if not re.search(r'들은|들었|이수|몇\s*학점|몇\s*과목', q) and not re.search(r'이수한|들은|이수했', str(user.get('질문 풀이') or '')): return {}   # [12-25 F335] '영역별로 과목 뭐 있어?'는 편성 목록
    if not re.search(r'영역\s*(?:별|마다)|(?:각|네|4\s*개?)\s*(?:의\s*)?영역|영역\s*각각', q) or not re.search(r'학점|과목|들은|들었|이수', q) or _ahead(q) or re.search(r'기초\s*교양|확대\s*교양|기교|확교|전공|최소|필요|부족|모자|몇\s*개\s*(?:영역|이상)|이상|다\s*(?:들|채)|전부|모두|충분|충족|채웠|끝|하나씩', q): return {}
    kinds = ('균형교양',) if re.search(r'균형\s*교양|균교', q) or not re.search(r'교양', q) else ('기초교양', '균형교양', '확대교양')   # '교양 몇 학점 들었는지 영역별로'는 교양 전체
    names = list(dict.fromkeys((c['attrs']['classification'], c['attrs'].get('area')) for k in kinds for c in kg.courses.values() if c['attrs'].get('classification') == k)); flat = lambda s: re.sub(r'[\s·,]', '', str(s or ''))
    thru = bool(re.search(r'(?:이번|요번)\s*(?:학기)?\s*까지', q)) and any(not _up(c) for c in courses)   # [12-25 F351] '이번 학기까지 균교 영역별로'에 지금 듣는 과목을 말없이 뺌
    pool, out, n = [c for c in C.counted([c if _up(c) else {**c, '성적': 'P', '듣는 중': True} for c in courses] if thru else courses) if G._cat(c.get('이수구분'))[1] in kinds], {}, 0
    for k, a in names:
        hit = [c for c in pool if G._cat(c.get('이수구분'))[1] == k and flat(G._sub(c.get('이수구분'))) == flat(a)]; n += len(hit)
        out[a if len(kinds) == 1 else '%s-%s' % (k, a)] = '%d과목 %s학점%s' % (len(hit), C._credits(hit), ' — ' + ', '.join('%s %s학점%s' % (c.get('과목명'), G._num(c.get('학점') or 0), '(지금 듣는 중)' if c.get('듣는 중') else '') for c in hit) if hit else '')
    if n != len(pool): return {}   # 영역 이름이 편성표와 다른 성적표
    return {'%s 영역마다 이수한 것' % ('균형교양' if len(kinds) == 1 else '교양'): {'모두': '%s학점%s' % (C._credits(pool), '(지금 듣는 과목을 모두 통과한다고 볼 때 — 이미 이수한 것만 %s학점)' % C._credits([c for c in pool if not c.get('듣는 중')]) if thru else ''), **out}}


def gap(user, result):
    """'전선이 전필보다 몇 학점 많아?' — 들은 학점 두 값의 차이."""
    from .grad_lists import _kinds
    q = str(user.get('질문') or ''); kinds = _kinds(q)
    if '차이' in q and not re.search(r'학점|몇|얼마|차이\S{0,2}\s*(?:많이|크게|좀)?\s*(?:나|큰|커|크)', q): return {}   # [12-25 F335][F344] '무슨 차이야'·'차이는?'은 뜻을 물은 말
    if len(kinds) != 2 or not re.search(r'차이|보다', q) or not re.search(r'학점|많|적|차이', q) or re.search(r'부족|모자|남은|남았|더\s*들어야|필요|기준|최소|과목\s*(?:수|이)|몇\s*(?:과목|개)|들으면|재수강|평점|성적', q): return {}
    got = [(n, C._total(result, i)[1]) for n, i in kinds]
    if any(not isinstance(v, (int, float)) for _n, v in got): return {}
    (a, x), (b, y) = got; big = a if x > y else b
    return {'이수한 학점의 차이': {'답': '%s학점 — %s %s학점, %s %s학점%s' % (G._num(abs(x - y)), a, G._num(x), b, G._num(y), '(%s 쪽이 많음)' % big if x != y else '(같음)')}}


_TIMES = re.compile(r'(?P<last>(?:지난|저번|직전)\s*(?:번\s*)?학기)|(?P<now>(?:이번|요번)\s*학기|지금\s*(?:듣는|듣고))|(?P<first>(?:맨\s*)?첫\s*학기)|(?<![\d\-.])(?P<level>[1-4])\s*학년(?:\s*(?P<half>[12])\s*학기)?|(?<!\d)(?P<year>20\d\d)\s*(?:년도?|학년도|-)\s*(?P<term>[12])(?!\d)\s*(?:학기)?(?!\s*(?:기준|현재))')
_VS = re.compile(r'차이|보다|비교|비해|(?<![가-힣])더\s*(?:많|적)|(?:많|적)아졌|(?:늘|줄)었')


def two_times(user, result, courses):
    """[12-26 F357] '(지금 듣는 거 중에 전공은 뭐야?) 지난 학기랑 전공 학점 차이 많이 나?'에 이번 학기 전체 학점을 전공과 견줌 — 두 때의 학점 차이."""
    from .grad_lists import _kinds
    from .grad_sums import _PROFILE
    q, full = str(user.get('질문') or ''), re.sub(r'(?:단일|복수|이중|타|다|부)\s*전공', ' ', _PROFILE.sub(' ', str(user.get('질문 풀이') or ''))); adm = (result.get('범위') or {}).get('입학연도')
    if not _VS.search(q) or not re.search(r'학점|많|적|과목|차이', q) or re.search(r'평점|평균|성적|기준|최소|최대|상한|필요|남[은았]|부족|모자|들으면|들어야|들을|채우|채워|다음|담\s*학기|내년|작년|재작년|계절|방학|재수강|친구|선배|후배|동기|편성|개설|권장|열리|열려', q): return {}
    def times(s):
        got = []
        for m in _TIMES.finditer(s):
            t = '지난 학기' if m['last'] else '이번 학기' if m['now'] else '첫 학기' if m['first'] else '%s학년 %s학기' % (m['level'], m['half']) if m['half'] else '%s학년 때' % m['level'] if m['level'] else '%s-%s학기' % (m['year'], m['term'])
            if t not in got: got.append(t)
        return got
    ts = times(q) if len(times(q)) > 1 else times(full); kinds = _kinds(q) or _kinds(full)
    if len(ts) != 2 or not set(times(q)) <= set(ts) or len(kinds) > 1: return {}
    real = sorted({(int(c['년도']), str(c['학기'])) for c in courses if str(c.get('년도') or '').isdigit() and str(c.get('학기')) in ('1', '2')}); now = any(not _up(c) for c in courses); rows = []
    for t in ts:
        w = _when('이번 학기 들은' if t == '이번 학기' else t, courses, adm)
        if t == '지난 학기' and '이번 학기' in ts and not now: w = ('지난 학기 = %d-%s학기' % real[-2], (lambda c, at=real[-2]: str(c.get('년도')) == str(at[0]) and str(c.get('학기')) == at[1]), True) if len(real) > 1 else None
        if not w: return {}
        cs = [c for c in courses if w[1](c) and (not kinds or C._area(kinds[0][1])(*G._cat(c.get('이수구분')), G._sub(c.get('이수구분'))))]; live = w[0] == '지금 듣는 과목'; ok = [c for c in cs if live or _up(c) in G.PASS_GRADES]
        rows.append(('이번 학기(지금 듣는 중)' if live else '%s(%s)' % (t, w[0].split(' = ')[-1].replace('(계절학기까지)', ', 계절학기까지')) if ' = ' in w[0] else w[0], len(ok), sum(c.get('학점') or 0 for c in ok)))
    (a, _n, x), (b, _m, y) = rows; name = kinds[0][0] + ' ' if kinds else ''
    return {'두 때의 이수 학점 견주기%s' % ('(%s)' % kinds[0][0] if kinds else ''): {'답': '%s — %s' % ('%s학점 차이(%s 쪽이 많음)' % (G._num(abs(x - y)), (a if x > y else b).split('(')[0]) if x != y else '같음', ', '.join('%s %s%d과목 %s학점' % (t, name, n, G._num(v)) for t, n, v in rows))}}


_LEFT_MUST = re.compile(r'(?:남은|남아\s*있는|안\s*들은|못\s*들은|안\s*한|미이수한?|빠진|빠트린|아직\s*안\s*들은)\s*(?:전공\s*필수|전필)|(?:전공\s*필수|전필)\S{0,3}\s*(?:과목\S{0,2}\s*)?(?:중에?서?\s*|가운데\s*)?(?:남은|안\s*들은|못\s*들은|빠진)')


def left_must(kg, user, result, courses):
    """'남은 전필 언제 열려?'·'안 들은 전필 학점 다 합치면' — 아직 이수하지 않은 전공필수의 학점과 편성된 학기."""
    from .grad_lists import _passed, GR
    q = str(user.get('질문') or '')
    if result.get('결론') in (None, '판정하지 않음') or not _LEFT_MUST.search(q) or not re.search(r'언제|몇\s*학기|몇\s*학년|열리|열려|개설|학점|합치|합하|얼마', q) or re.search(r'(?:다음|담|이번|요번)\s*학기|빼고|말고|친구', q): return {}
    left = [c for c in kg.courses.values() if c['attrs'].get('classification') == '전공필수' and not _passed(kg, c, courses)]
    if not left: return {'아직 이수하지 않은 전공필수': {'답': '없음 — 9과목을 모두 이수함' if len([c for c in kg.courses.values() if c['attrs'].get('classification') == '전공필수']) == 9 else '없음 — 모두 이수함'}}
    now = lambda c: ', 지금 듣는 중' if any(not _up(h) for h in GR._find(kg, c, courses)) else ''; cred = sum(c['attrs'].get('credits') or 0 for c in left)
    return {'아직 이수하지 않은 전공필수': {'답': '%d과목 %s학점 — %s' % (len(left), G._num(cred), ', '.join('%s %s학점(%s에 열림%s)' % (c['name'], G._num(c['attrs'].get('credits') or 0), GF._offered(c), now(c)) for c in left)), '학기 표기': '편성표의 학년·학기. 해마다 실제로 개설되는지는 원문이 정하지 않음'}}


_ON_TIME = re.compile(r'제때|(?:권장|추천|편성(?:표|된)?|배정(?:된)?|정해진)\s*(?:이수\s*)?(?:된\s*)?(?:학기|학년|시기|때)\S{0,3}\s*(?:\S+\s+){0,2}?(?:맞|대로|늦|빨|일찍|지나|들었|들은|못\s*들|안\s*들|어긋|다르)|(?:편성표|권장|배정)\s*대로\s*(?:들|듣|이수|하|가)')


def _plan(kg, node):
    """과목 하나의 원문 학기: 전공은 편성표의 학년·학기, 학과 권장 교양은 16쪽 표의 권장 이수학기('1-2'). → [(학년, 학기)], 이름"""
    from .cypher_graph import table_props
    a = node['attrs']; got = table_props(kg); vals = [str(v) for pr, vs in (got['values'].get(node['id']) or {}).items() if '권장 이수학기' in got['cols'][pr][1] for v in vs]
    said = [tuple(map(int, v.split('-'))) for v in vals if re.fullmatch(r'[1-4]-[12]', v)]
    if said: return said, '학과 권장 이수학기'
    if str(a.get('classification') or '').startswith('전공') and re.fullmatch(r'[1-4](?:\.[1-4])*', str(a.get('year') or '')) and re.fullmatch(r'[12](?:,[12])?', str(a.get('term') or '')):
        return [(int(y), int(t)) for y in str(a['year']).split('.') for t in str(a['term']).split(',')], '편성'
    return [], ''


def _named(kg, asked):
    names = (asked or {}).get('과목') or {}
    return [c for c in kg.courses.values() if c['name'] in names]


_MISSED = re.compile(r'(?:못|안)\s*(?:들은|들었|이수한|이수했|딴|땄|한(?=\s))|놓친|놓쳤|빼먹|빠뜨린|빠트린|밀린|밀렸')


def missed_on_time(q):
    """[12-26 F360] '권장 학기에 못 들은 과목 뭐야?' — 이미 지난 자기 기록을 물은 말(어떻게 해야 하는지를 물은 말이 아님)."""
    return bool(_ON_TIME.search(q) and _MISSED.search(q) and not re.search(r'들어야|들을|어떻게|언제|되|돼|될|가능|졸업|재수강|다음\s*학기|규정|면', q))


def _missed(kg, q, courses, real):
    """[12-26 F357] '제때 못 들은 전필 있어?'에 이수한 과목만 견줘 '모두 맞게 들음'이라고 답함 — 편성 학기가 지났는데 아직 이수하지 않은 전공필수."""
    from .grad_lists import _kinds, _passed, GR
    if not {n for n, _i in _kinds(q)} <= {'전공필수', '전공'}: return {}
    live = lambda c: any(not _up(h) for h in GR._find(kg, c, courses)); no = lambda p: (p[0] - 1) * 2 + p[1]
    held = len(real) - bool(any(not _up(c) and str(c.get('년도') or '').isdigit() and (int(c['년도']), str(c.get('학기'))) == real[-1] for c in courses)); over, now, later, late, free, fit = [], [], [], [], [], []
    for c in kg.courses.values():
        if c['attrs'].get('classification') != '전공필수': continue
        plan = _plan(kg, c)[0]
        if not plan:
            if not _passed(kg, c, courses): free.append('%s(%s 편성%s)' % (c['name'], GF._offered(c), ', 지금 듣는 중' if live(c) else ''))
            continue
        said = '%s(%s 편성%s)' % (c['name'], GF._offered(c), ', 지금 듣는 중' if live(c) else '')
        if _passed(kg, c, courses):
            hits = [h for h in GR._find(kg, c, courses) if _up(h) and (str(h.get('년도')), str(h.get('학기'))) in {(str(y), t) for y, t in real}]; first = min(hits, key=lambda h: (int(h['년도']), str(h['학기']))) if hits else None
            k = real.index((int(first['년도']), str(first['학기']))) + 1 if first else 0
            if k and k <= max(map(no, plan)): fit.append(c['name'])
            elif k: late.append('%s(%s 편성, 들은 학기 %d학년 %d학기)' % (c['name'], GF._offered(c), (k + 1) // 2, (k + 1) % 2 + 1))
        else: (over if max(map(no, plan)) <= held else now if live(c) else later).append(said)
    out = {'답': '%d과목 — %s' % (len(over), ', '.join(over)) if over else '없음 — 편성 학기가 지난 전공필수는 모두 이수함'}
    for k, v in (('편성 학기에 맞게 이수한 전공필수', fit), ('편성 학기에 맞춰 지금 듣는 전공필수', now), ('편성 학기가 아직 오지 않은 전공필수', later), ('편성 학기보다 늦게 이수한 전공필수', late), ('정해진 학년 없이 편성되어 있고 아직 이수하지 않은 전공필수', free)):
        if v: out[k] = ', '.join(v)
    return {'편성 학기가 지났는데 아직 이수하지 않은 전공필수(정규 %d학기까지 마침)' % held: out}


def on_time(kg, user, result, courses, sel=None, asked=None):
    """[12-25 F320] '권장 학기에 맞게 들은거야?' — 들은 학기(2027-1학기)가 몇 학년 몇 학기인지 세지 못하고 원문 학기(2-1)와 다르다고 답하던 것. 정규 학기를 차례로 센 학년·학기와 원문의 학기를 프로그램이 견준다."""
    from .grad_lists import GR
    q = str(user.get('질문') or ''); adm = (result.get('범위') or {}).get('입학연도')
    if result.get('결론') in (None, '판정하지 않음') or not _ON_TIME.search(q) or re.search(r'친구|선배|후배|다음\s*학기|들어야|들으면|야\s*(?:해|하|돼|되)|(?:들|이수해|수강해|해)어?도(?![가-힣])|어떻게|언제|어디|열려|열리|개설|못\s*(?:들어(?!\S*\s*(?:과목|거|것))|들을|듣)|(?:들|이수할|수강할)\S{0,2}\s*수\s*(?:있|없)|꼭|반드시|무조건', q): return {}
    real = sorted({(int(c['년도']), str(c['학기'])) for c in courses if str(c.get('년도') or '').isdigit() and str(c.get('학기')) in ('1', '2')})
    if not adm or not real or real[0] != (int(adm), '1') or [t for _y, t in real] != ['1', '2'] * (len(real) // 2) + ['1'] * (len(real) % 2): return {}
    at = {t: (i // 2 + 1, i % 2 + 1) for i, t in enumerate(real)}
    from .grad_lists import _kinds
    one = _named(kg, asked) or any(len(c['name']) >= 4 and re.sub(r'\s', '', c['name']) in re.sub(r'\s', '', q) for c in kg.courses.values())      # 과목 하나를 물음
    kinds, miss = [k for k, _i in _kinds(q)], bool(_MISSED.search(q)) and not one
    if kinds == ['전공필수'] and not one: return _missed(kg, q, courses, real)
    if miss and not set(kinds) <= {'전공', '전공선택'}: return {}
    held = len(real) - bool(any(not _up(c) and str(c.get('년도') or '').isdigit() and (int(c['년도']), str(c.get('학기'))) == real[-1] for c in courses))   # 마친 정규 학기 수
    sets = [(kg.nodes[n]['name'], [kg.nodes[c] for c in kg.targets(n, '포함') if c in kg.nodes]) for n in (sel or {}).get('nodes') or [] if (kg.nodes.get(n) or {}).get('kind') == '과목 묶음'] if not (miss and kinds) else []   # [12-26 F364] '권장 학기에 못 들은 전공과목'에 고르기가 고른 묶음(학과 권장 교과목)만 견줘 '모두 맞게 들음'
    group = [c for _name, cs in sets for c in cs]; extra_ = []
    fit_now = []
    if miss and not kinds and group:   # [12-26 F360] '권장 학기에 못 들은 과목 뭐야?'에 학과 권장 교과목 3과목만 견줘 '0과목 모두 맞게 들음'
        at_ = lambda c: max((a - 1) * 2 + b for a, b in _plan(kg, c)[0]); say = lambda c: '%s(%s)' % (c['name'], '·'.join('%d학년 %d학기' % p for p in _plan(kg, c)[0]))
        for name, cs in sets:   # 묶음마다 제 이름으로(전공필수는 아래에서 따로 셈)
            cs = sorted((c for c in cs if c['attrs'].get('classification') != '전공필수' and _plan(kg, c)[0] and not any(_up(h) in G.PASS_GRADES for h in GR._find(kg, c, courses))), key=lambda c: _plan(kg, c)[0]); live = lambda c: any(not _up(h) for h in GR._find(kg, c, courses))
            over, now_ = [c for c in cs if at_(c) <= held], [c for c in cs if at_(c) > held and live(c)]; label = re.sub(r'\)?\s*\d+\s*과목\s*(?:\(필수 아님\))?\s*$', '', name) + (', 필수 아님)' if re.search(r'\)\s*\d+\s*과목', name) else '(필수 아님)')
            if over: extra_.append('아직 이수하지 않은 %s %d과목 — %s' % (label, len(over), ', '.join(say(c) + (' — 지금 듣는 중' if live(c) else '') for c in over)))
            if now_: fit_now.append('%s 가운데 지금 권장 학기에 맞춰 듣는 과목 — %s' % (label, ', '.join(map(say, now_))))
        group = []
    if miss and set(kinds) <= {'전공', '전공선택'} and not group:   # [12-26 F372] 웹프로그래밍·컴퓨터그래픽스를 권장 학기에 듣지 않은 학생에게 '없음'
        seen = ' '.join(extra_); pick = sorted((c for c in kg.courses.values() if c['attrs'].get('classification') == '전공선택' and _plan(kg, c)[0] and not any(_up(h) in G.PASS_GRADES for h in GR._find(kg, c, courses)) and max((a - 1) * 2 + b for a, b in _plan(kg, c)[0]) <= held and c['name'] not in seen), key=lambda c: (_plan(kg, c)[0], c['name'])); state = lambda c: (lambda hit: ', 지금 듣는 중' if any(not _up(h) for h in hit) else ', 들었지만 학점을 얻지 못함' if hit else '')(GR._find(kg, c, courses))
        if pick: extra_.append('권장 학기가 지났는데 이수하지 않은 전공선택(골라 듣는 과목이라 꼭 들어야 하는 것은 아님) %d과목 — %s' % (len(pick), ', '.join('%s(%s%s)' % (c['name'], '·'.join('%d학년 %d학기' % p for p in _plan(kg, c)[0]), state(c)) for c in pick)))
    nodes = _named(kg, asked) or group or [c for c in kg.courses.values() if _plan(kg, c)[0] and (not miss or not kinds or str(c['attrs'].get('classification') or '').startswith('전공'))]
    rows, fit, late, early = {}, [], [], []
    for n in nodes:
        plan, name = _plan(kg, n); hits = [h for h in GR._find(kg, n, courses) if _up(h) in G.PASS_GRADES]
        if not plan or not hits: continue
        every = [x for x in GR._find(kg, n, courses) if _up(x) and str(x.get('년도') or '').isdigit()]; first = min(every, key=lambda x: (int(x['년도']), {'1': 0, '하계': 1, '2': 2, '동계': 3}.get(str(x.get('학기')), 9))) if every else hits[-1]   # [12-25 F336]
        h = first; t = (int(h['년도']), str(h.get('학기'))) if str(h.get('년도') or '').isdigit() else None
        when = '·'.join('%d학년 %d학기' % p for p in plan)
        if t not in at: rows[n['name']] = '%s %s | 들은 학기 %s학기(계절학기)' % (name, when, GF._term(h)); continue
        mine = at[t]; how = '맞음' if mine in plan else '늦게 들음' if mine > max(plan) else '앞당겨 들음' if mine < min(plan) else '다른 학기에 들음'
        (fit if how == '맞음' else late if how == '늦게 들음' else early).append(n['name']); rows[n['name']] = '%s %s | %s %s학기 = %d학년 %d학기 | %s%s' % (name, when, '들은 학기' if hits[-1] is h else '처음 들은 학기', GF._term(h), *mine, how, '' if hits[-1] is h else '(뒤에 %s학기에 다시 들음)' % GF._term(hits[-1]))
    if not fit and not late and not early and not miss: return {}
    text = '%d과목 모두 원문의 학기에 맞게 들음(%s)' % (len(fit), ', '.join(fit)) if not late and not early else ' / '.join('%s %d과목(%s)' % (k, len(v), ', '.join(v)) for k, v in (('맞게 들음', fit), ('늦게 들음', late), ('앞당기거나 다른 학기에 들음', early)) if v)
    lack = next(iter(_missed(kg, q, courses, real).values()), {}).get('답', '없음') if not _named(kg, asked) and not group else '없음'   # [12-26 F357] 이수한 과목만 견준 값이라 때가 지난 전필이 빠짐
    if miss and not group:      # '제때 못 들은 과목 있어?' — 늦게 이수한 것과 아직 이수하지 않은 것만
        text = (' / '.join(['늦게 이수함 %d과목(%s)' % (len(late), ', '.join(late))] * bool(late) + ['아직 이수하지 않은 전공필수 %s' % lack] * (not lack.startswith('없음')) + extra_ + ['편성 학기가 지난 전공필수는 모두 이수함'] * (lack.startswith('없음') and bool(extra_))) or '없음 — 이수한 과목은 원문에 적힌 학기보다 늦게 들은 것이 없고, 편성 학기가 지난 전공필수는 모두 이수함') + ('. ' + '. '.join(fit_now) if fit_now else '')
        return {'원문의 편성·권장 학기에 듣지 못한 과목': {'답': text, **{k: v for k, v in rows.items() if k in late}}}
    if not lack.startswith('없음'): text += '. 편성 학기가 지났는데 아직 이수하지 않은 전공필수 %s' % lack
    return {'원문의 편성·권장 학기와 실제로 들은 학기': {'답': text, **(rows if len(rows) <= 12 else {k: v for k, v in rows.items() if not v.endswith('맞음')})}}


_BOTH_TIMES = re.compile(r'(?:둘|두\s*번|두번|2번)\s*(?:다|모두|전부)|(?:두\s*번|두번|중복)\S{0,3}\s*(?:\S+\s*){0,2}?(?:쳐|치|인정|들어가|세|계산|합산|잡히|더해)|한\s*번만')


def twice(kg, user, courses, asked=None):
    """[12-25 F320] '이산수학 두번 들은건데 둘다 안쳐줌?'에 '두 번 모두 반영되지 않는다'고 적음 — 다시 들은 과목은 어느 기록이 몇 학점으로 들어가는지."""
    from . import grad_compute as C
    from .grad_lists import GR
    q = str(user.get('질문') or '')
    if not _BOTH_TIMES.search(q) or re.search(r'(?:전공|교양|총|전체|졸업|전필|전선)\S*\s*(?:\S+\s*){0,3}?(?:몇|얼마)', q): return {}
    if len(_named(kg, asked)) > 1 and not re.search(r'두\s*번|두번|2번|중복|재수강|다시', q): return {}   # [12-25 F336] 두 과목을 가리킨 '둘 다'
    kept, got = {id(c) for c in C.counted(courses)}, []
    for n in _named(kg, asked):
        hits = [h for h in GR._find(kg, n, courses) if _up(h) in G.PASS_GRADES]
        yes, no = [h for h in hits if id(h) in kept], [h for h in hits if id(h) not in kept]
        if len(yes) == 1 and no and G._num(yes[0].get('학점') or 0) != '0': got.append('%s: 한 번(%s학점)만 셈 — 뒤에 다시 들은 %s학기 %s 기록이 들어가고, 앞의 %s 기록은 지워져 들어가지 않음' % (n['name'], G._num(yes[0].get('학점') or 0), GF._term(yes[0]), _up(yes[0]), ', '.join('%s학기 %s' % (GF._term(h), _up(h)) for h in no)))
    return {'두 번 들은 과목의 학점': {'답': ' / '.join(got)}} if got else {}


_PRINTED = re.compile(r'(?:뭐|뭘|무엇|어디|어떤\s*\S+|무슨\s*\S+)\S{0,3}\s*(?:찍혀|찍힌|찍혔|잡혀|잡힌|잡혔|돼\s*있|되어\s*있|들어가\s*있|나와\s*있|나오|적혀|기록돼|기록되)')


def printed_as(kg, user, courses, asked=None):
    """[12-25 F321] '내 성적표엔 그거 뭐로 찍혀있어'에 과목 이름을 되풀이함 — 성적표에 적힌 이수구분."""
    from .grad_lists import GR
    names = _named(kg, asked)
    if not _PRINTED.search(str(user.get('질문') or '')) or not 0 < len(names) <= 5 or re.search(r'재수강|규정|원문', str(user.get('질문') or '')): return {}
    got = []
    for n in names:
        hits = GR._find(kg, n, courses)
        if hits: got.append('%s: 이수구분 %s(%s)' % (n['name'], hits[-1].get('이수구분'), ', '.join('%s학기 %s' % (GF._term(h), _up(h) or '성적 없음') for h in hits)))
    return {'성적표에 적힌 구분': {'답': ' / '.join(got)}} if got else {}


def transition(kg, user, result):
    """[12-25 F323] '나는 경과조치 해당 없지?'에 앞에서 말하던 2021~2024 표의 범위만 들어 답함 — 이 학생의 학번에 경과조치가 있는지는 학사담당자 답에 있다."""
    adm = (result.get('범위') or {}).get('입학연도')
    if result.get('결론') in (None, '판정하지 않음') or not adm or not re.search(r'경과\s*조치', str(user.get('질문') or '')): return {}
    q = str(user.get('질문') or '')
    if re.search(r'친구|선배|후배|동기|동생|언니|오빠|누나|형\s*은', q) or any(int(y) % 100 != int(adm) % 100 for y in re.findall(r'(?<!\d)(?:20)?(\d\d)\s*학번', q)): return {}   # [12-25 F336]
    who = next((n for i, n in kg.nodes.items() if n['name'].startswith('%s학번' % adm) and any(c.get('관계') == '경과조치 있음' and c.get('값') is False for c in kg.claims.get(i) or [])), None)
    return {'이 학생에게 적용되는 경과조치': {'답': '없음 — 현재 %s학번에 대한 경과조치는 없음(학사담당자 확인)' % adm}} if who else {}


_SAID_MINE = re.compile(r'(?<![가-힣])(?:내|나|난|제|저|전|본인)(?:는|가|도|의|한테)?(?![가-힣])|(?:이수|수강|취득|채운|부족|신청)(?:한|했|된)|들은|들었|듣고\s*있|듣는\s*중|수강\s*중|땄|딴\s|받은|받았|뜬|떴|채운|채웠|남은|남았|남아|모자|부족|두\s*번|(?:빠진|빠트린|안\s*한|못\s*한|미이수한?)\s*(?:과목|전공|전필|전선|교양|필수)|이수하지\s*(?:않은|못한)\s*(?:과목|전공|전필|전선|교양|필수)|(?:지난|저번)\s*학기\S{0,3}\s*(?:\S+\s+){0,3}?(?:들|이수|수강|받|땄|딴|몇|뭐)')


def extra(kg, user, result, courses, way, sel=None, asked=None):
    """다른 셈 칸이 이미 답을 냈거나, 과목 하나를 짚어 물은 질문이면 붙이지 않는다."""
    from . import grad_lists as L
    from .grad_context import target
    q = str(user.get('질문') or ''); named = [m.get('언급') if isinstance(m, dict) else m for m in (sel or {}).get('mentions') or []]
    among = re.fullmatch(r'\s*(?:그럼\s*|그러면\s*)?(?:그|이|저)\s*(?:중|가운데)\S{0,2}\s*(전필|전공\s*필수|전공)\S{0,2}\s*(?:과목\S{0,2}\s*)?(?:뭐\S*|무엇\S*|있\S*|몇\s*개\S*|어떤\s*\S+|어느\s*\S+)?[\s?.!~]*', q)
    if among and missed_on_time(str(user.get(PREV) or '')):   # [12-26 F360] 앞 질문의 '제때 못 들은'이 빠져 '없습니다'라고 답함
        got = on_time(kg, {**user, '질문': '제때 못 들은 %s 뭐야?' % among[1]}, result, courses, None, None)
        if got: return got
    rule = bool(sel and target(sel) == '규정' and not _SAID_MINE.search('%s %s' % (q, user.get('질문 풀이') or '')))   # [12-25 F344] '전필이랑 전선이 무슨 차이야?'·'이번 학기 성적 언제 나와?'처럼 규정·일정을 물은 말에 본인이 들은 값이 붙음
    if not any(isinstance(v, dict) and '답' in v for v in way.values()):   # [F320]
        got = not rule and on_time(kg, user, result, courses, sel, asked) or twice(kg, user, courses, asked) or printed_as(kg, user, courses, asked) or transition(kg, user, result)
        if got: return got
    if rule and re.search(_SAID_MINE.pattern + r'|이었|였(?:어|지|더|나|죠|습)|\S었(?:어|지|나|더라)', str(user.get(PREV) or '')) and re.search(r'(?:전공|교양|전필|전선|필수|선택)\S{0,2}?[은는도](?![가-힣])', q) and not re.search(r'배분|편성|기준|권장|로드맵|규정|원문|자료|(?<![가-힣])표(?![가-힣])', q): return by_term(user, courses)   # [12-26 F357] 앞에서 내 기록을 묻다가 '은/는'으로 견준 말
    if rule: return {}
    if (sel or {}).get('courses') and any(m and str(m) in q and not L._kinds(str(m)) for m in named): return {}
    if any(k.startswith(('들은 ', '성적이 가장', '이수한 전공 과목 가운데', '지금 듣는')) or k in (L.FINISH_KEY, L.PLUS_KEY, L.EACH_KEY, L.MANY_KEY, L.PACE_KEY, L.ALL_MUST_KEY) for k in way): return {}
    return two_times(user, result, courses) or by_term(user, courses) or by_level(user, result, courses) or by_area(kg, user, courses) or gap(user, result) or left_must(kg, user, result, courses) or narrowed(kg, user, result, courses, sel=sel)
