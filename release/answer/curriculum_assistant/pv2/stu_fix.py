"""[12-29] 학생이 할 만한 질문·실제 사용 질문에서 틀린 유형. pick: 고르기 해석 뒤(reach_fix 다음) / write: 작성 입력(reach_fix 다음) / note: 답 끝. 조건이 분명한 턴만 다루고, 아니면 받은 그대로 돌려준다."""
import re

from . import general_fix as GX, grad_judge as G, link_fix as LF, reach_fix as RF, said_courses as SC, type_fix as TF
from .grad_context import OWN, BOTH, TARGET_KEY

_flat, _n, _ANS, _say, _rows, _ok, _grade = LF._flat, TF._n, TF._ANS, RF._say, RF._rows, RF._ok, RF._grade
_bare = lambda q: re.sub(r'[?？.~!ㅋㅎㅠㅜ^…,]', '', _flat(q))
_area = lambda a: re.sub(r'[·ㆍ・,\s]', '', str(a or ''))
def _own(sel): return sel.get(TARGET_KEY) in (OWN, BOTH)


# ── 짧게 이어 물은 구분: '(졸업까지 몇 학점 남음 > 전공만 보면 >) 교양은' ──
_KIND = {'기초교양': '기초교양', '기교': '기초교양', '균형교양': '균형교양', '균교': '균형교양', '교양': '교양', '전공필수': '전공필수', '전필': '전공필수', '전공선택': '전공선택', '전선': '전공선택', '전공': '전공'}
_SHORT = re.compile(r'^(?:그럼|그러면|근데|그리고|아|그)?(기초교양|기교|균형교양|균교|교양|전공필수|전필|전공선택|전선|전공)(?:학점)?(?:쪽|만보면|만|부분)?(?:은|는|도|으로는|으론|에서는|에선)?(?:그럼)?(?:요|얼마나|얼마|몇학점|몇|남았어|남음|남아|어때|어떻게돼|몇인데|이에요|예요)*$')
_LACK = re.compile(r'남[았은는아음]|부족|모자|더\s*(?:필요|들|이수|채)|채워야')
_OVER = re.compile(r'넘[어었은긴친는]|넘겼|초과')
_HAVE = re.compile(r'몇\s*학점\s*(?:들었|땄|이수|했|돼|이야|이에요|인가)|(?:들은|이수한|딴)\s*학점|지금까지\s*몇')
def _measure(said):
    """앞에서 무엇을 물었는지 — 가장 가까운 물음부터. (잣대, 그 질문)"""
    for t in reversed(said[:-1][-3:]):
        for k, p in (('넘은', _OVER), ('남은', _LACK), ('들은', _HAVE)):
            if p.search(t): return k, t
        if not _SHORT.match(_bare(t)): return None, None
    return None, None
def _part_row(judged, kind, how):
    s, r = judged[0]['학점 합계'], _rows(judged[0]).get(kind + ' 학점') or {}
    have = float(s.get('교양 이수' if kind == '교양' else kind) or 0); need = re.search(r'\d+', str(r.get('기준'))); need = float(need[0]) if need else None
    if need is None: return None
    gone = [x for x in TF._lacks(judged[0]) if x.startswith(kind) and '학점' not in x.split('(')[0]]
    if how == '남은': text = '%s학점 남음 — %s %s학점 이수, 기준 %s학점' % (_n(need - have), kind, _n(have), _n(need)) if have < need else '남은 학점 없음 — %s %s학점 이수, 기준 %s학점을 채움' % (kind, _n(have), _n(need))
    elif how == '넘은': text = '%s학점 넘음 — %s %s학점 이수, 기준 %s학점' % (_n(have - need), kind, _n(have), _n(need)) if have > need else '넘은 학점 없음 — %s %s학점 이수, 기준 %s학점' % (kind, _n(have), _n(need))
    else: text = '%s학점 — %s 이수 학점(기준 %s학점)' % (_n(have), kind, _n(need))
    return text, gone
def _short(kg, user, sel, said, judged):
    m = _SHORT.match(_bare(said[-1]))
    if not m or not _ok(judged) or len(said) < 2: return user
    how, prev = _measure(said)
    if not how or re.search(r'면\s|면\?|들으면|통과|패스|붙', ' '.join(said[-3:])) or re.search(r'친구|선배|후배|신입생', prev): return user
    kind = _KIND[m[1]]; got = _part_row(judged, kind, how)
    if not got: return user
    on = [c for c in judged[1] if not _grade(c) and str(c.get('이수구분')).startswith(kind)]; more = {}
    if on and how == '남은': more['지금 듣는 과목'] = ', '.join('%s %s학점' % (c['과목명'], _n(c.get('학점') or 0)) for c in on) + ' — 위 값에는 넣지 않음'
    if got[1] and how == '남은': more['학점과 별도로 남은 것'] = ', '.join(got[1])
    return _say(user, '%s 학점 가운데 %s 것' % (kind, how), got[0], '앞에서 물은 것(%s)을 %s에 대해 이어 묻는다' % (prev.strip(), kind), **more)


_HERE = re.compile(r'^(?:그럼|그러면|근데)?(?:거기서|거기|여기서|그쪽은|그쪽|그영역은)?(?:에서|에)?(?:학점은|학점이|학점)?(?:얼마나|몇학점|얼마|몇)(?:이나)?더(?:필요|들어야|들으면|이수|채워)\S{0,10}$')
def _here_more(kg, user, sel, said, judged):
    """'(균형교양 중 안 들은 영역? > 들은 쪽은 무슨 과목?) 거기서 학점은 얼마나 더 필요해요?' — 모자란 학점을 물었는데 들은 학점의 합을 답함."""
    if not _ok(judged) or not _HERE.match(_bare(said[-1])) or re.search(r'졸업|총|전체', said[-1]): return user
    kind = next((v for t in reversed(said[:-1][-3:]) for k, v in _KIND.items() if k in _flat(t)), None); got = kind and _part_row(judged, kind, '남은')
    return _say(user, '%s에서 더 이수해야 하는 학점' % kind, got[0], '앞에서 말한 %s에서 몇 학점이 더 필요한지 묻는다' % kind, **({'학점과 별도로 남은 것': ', '.join(got[1])} if got[1] else {})) if got else user


# ── 성적표에서 두 번 이상 들은 과목 ──
_TWICE = re.compile(r'(?:두|2|여러)\s*번\s*(?:이상\s*)?(?:들은|들었|수강|이수|한\s*과목)|재수강\s*(?:한|했던|된)\s*(?:거|것|게|과목|건)|다시\s*들은\s*(?:거|것|게|과목|건)|중복(?:으로|해서)?\s*(?:들은|수강|이수)')
_DOUBLE = re.compile(r'(?:두|2)\s*번\s*(?:계산|들어|인정|세|잡|쳐|더해)|중복(?:으로|해서)?\s*(?:계산|들어|인정|세|잡|더해)')
def _twice(kg, user, sel, said, judged):
    """'내가 두번 들은 과목 있나?' — F 뒤에 다시 들은 과목을 빼고 심층상담만 말함. '학점 두번 계산된건 아니지?'도 같은 과목들로 답한다."""
    q = said[-1]; ask = _TWICE.search(q); dbl = _DOUBLE.search(q) and (ask or len(said) > 1 and _TWICE.search(said[-2]))
    if not judged or not _own(sel) or not (ask or dbl) or re.search(r'해야|되나|돼\?|가능|면\s|할까|필수|전필|전공|교양|학년|학기', q): return user
    seen = {}
    for c in judged[1]: seen.setdefault(str(c.get('과목명')), []).append(c)
    many = {k: v for k, v in seen.items() if len(v) > 1}
    when = lambda c: '%s-%s학기 %s' % (c.get('년도'), c.get('학기'), _grade(c) or '수강 중')
    zero = {k: v for k, v in many.items() if not any(float(c.get('학점') or 0) for c in v)}; paid = {k: v for k, v in many.items() if k not in zero}
    show = lambda d: ', '.join('%s(%s)' % (k, ' → '.join(when(c) for c in v)) for k, v in d.items())
    if not many: return _say(user, '두 번 이상 들은 과목', '없음', '성적표에 두 번 이상 나오는 과목을 묻는다')
    if dbl:
        cs = ['%s %s학점' % (k, _n(max(float(c.get('학점') or 0) for c in v))) for k, v in paid.items() if any(_grade(c) in G.PASS_GRADES for c in v)]
        return _say(user, '두 번 이상 들은 과목의 학점이 두 번 계산됐는지', '아니요, 한 번씩만 계산됨 — %s' % (', '.join(cs) if cs else '두 번 이상 들은 과목은 0학점 과목뿐임'), '두 번 들은 과목의 학점이 두 번 세어졌는지 묻는다', **({'0학점 과목': show(zero)} if zero else {}))
    return _say(user, '두 번 이상 들은 과목', ('%d과목 — %s' % (len(paid), show(paid)) if paid else '학점이 있는 과목은 없음') + ('. 0학점 과목으로는 %s' % show(zero) if zero else ''), '성적표에 두 번 이상 나오는 과목을 묻는다')


# ── 균형교양의 다른 영역 ──
def _other_areas(kg, user, sel, said, judged):
    """'(사회와문화 들은 거 없나?) 다른 영역들은 괜찮고?' — 기초·균형·확대 구분의 학점을 답함."""
    q = said[-1]
    if not _ok(judged) or len(said) < 2 or not re.search(r'(?:다른|나머지)\s*(?:세\s*|3\s*개\s*)?영역', q) or not re.search(r'괜찮|채[워웠운]|됐|된|충족|문제|다\s*들|어때|있', q) or re.search(r'기초|확대', q + said[-2]): return user
    cs = [c for c in judged[1] if str(c.get('이수구분')).startswith('균형교양') and _grade(c) in G.PASS_GRADES]; areas = list(dict.fromkeys(_area(n['attrs'].get('area')) for n in kg.courses.values() if n['attrs'].get('classification') == '균형교양'))
    named = next((a for a in areas if a in _area(said[-2]) or a[:4] in _area(said[-2])), None)
    if not named: return user
    by = {a: [c['과목명'] for c in cs if _area(str(c.get('이수구분')).split('-', 1)[-1]) == a] for a in areas if a != named}; bad = [a for a, v in by.items() if not v]
    return _say(user, '균형교양에서 %s 말고 나머지 영역을 채웠는지' % named, ('네, 나머지 %d개 영역은 모두 채움' % len(by) if not bad else '아니요, %s 영역도 비어 있음' % ', '.join(bad)) + ' — ' + ', '.join('%s: %s' % (a, ', '.join(v) or '없음') for a, v in by.items()), '균형교양의 다른 영역들은 채워졌는지 묻는다')


# ── 목록: 몇 개만, 체육, 앞 목록에서 거르기 ──
_SOME = re.compile(r'(?:몇|두세|서너|한두|두어)\s*(?:개|과목|가지)\s*만|(?:하나|두\s*개|세\s*개|3\s*개|5\s*개)만\s*(?:골라|추천|알려|찍어)|아무거나\s*(?:몇|하나|추천|골라)')
def _some(user, sel, said):
    """'1학기에 여는거 몇개만 알려줘' — '몇 개인지'로 읽어 과목 수만 답함."""
    q = said[-1]; read = str(sel.get('question_resolved') or '')
    if not _SOME.search(q) or not re.search(r'알려|추천|골라|말해|보여|찍어|줘|주세요', q) or '골라 이름' in str(user.get('질문 풀이')): return user
    n = re.search(r'(하나|두\s*개|세\s*개|3\s*개|5\s*개)만', q); n = {'하나': '1', '두개': '2', '세개': '3', '3개': '3', '5개': '5'}.get(_flat(n[1]) if n else '', '3~5')
    return dict(user, **{'질문 풀이': '%s — %s 이 조건에 맞는 과목을 %s개만 골라 이름을 알려 달라는 말이다. 개수를 묻는 말이 아니므로 전체 개수나 전체 목록은 쓰지 않는다' % (q.strip(), re.sub(r'\s*(?:이|은|가)?\s*몇\s*(?:개|과목)인지.*$', ' ', read), n)})


_SPORT = re.compile(r'운동|체육|스포츠')
_TERM = re.compile(r'([12])\s*학기(?:에)?\s*(?:만|에만)?')
def _list_row(kg, user, what, cs, read, **more):
    say = lambda c: '%s(%s학점, %s)' % (c['name'], _n(c['attrs'].get('credits') or 0), {'1': '1학기', '2': '2학기', '1,2': '1·2학기'}.get(str(c['attrs'].get('term')), str(c['attrs'].get('term'))))
    return _say(user, what, '%d과목 — %s' % (len(cs), ', '.join(say(c) for c in cs)) if cs else '없음', read, **more)
def _sports(kg, user, sel, said, judged):
    """'균교중에 운동하는 과목있어?' — 균형교양 전체 200과목을 늘어놓고 체육 과목을 짚지 않음."""
    ids = sel.get('체육 과목'); q = said[-1]
    if ids is None: return user
    cs = [kg.courses[i] for i in ids]
    return _list_row(kg, user, '교양 가운데 체육 과목(관련학과 칸이 체육)', cs, '운동하는 과목이 있는지, 무엇인지 묻는다', 이수구분='모두 균형교양 인문예술 영역')


def _from_before(kg, user, sel, said, judged):
    """'(균교 중에 운동하는 과목?) 2학기에만 열리는건 뭐임' — 앞에서 물은 과목이 아니라 전공 전체에서 고름."""
    b = sel.get('앞 목록에서')
    if not b: return user
    return _list_row(kg, user, '앞 답에 나온 과목 가운데 %s' % b['조건'], [kg.courses[i] for i in b['과목']], '앞에서 말한 과목들 가운데 %s을 묻는다' % b['조건'])


# ── 교육목표 문장 ──
def _goal(kg, user, sel, said, judged):
    """'국제적 감각 그건 전공능력으로 치면 뭐랑 젤 관련있어?' — 그 말이 든 교육목표의 번호를 받지 못해 알 수 없다고 답함."""
    q = said[-1]; node = kg.nodes.get('I.GOALS'); link = kg.nodes.get('I.LINK_GOAL_COMP')
    if not node or not link or not re.search(r'전공\s*능력|능력', q + ' ' + str(sel.get('question_resolved'))) or 'I.LINK_GOAL_COMP' not in (sel.get('nodes') or []): return user
    goals = next((f['value'] for f in node.get('facts') or [] if f.get('label') == '설명 항목' and isinstance(f.get('value'), list)), [])
    words = lambda g: [w for w in re.findall(r'[가-힣A-Z]{2,}', g) if not re.search(r'인력|인재|양성|있는|갖춘|기반|정보|기술|사회|올바르', w)]
    hit = [i for i, g in enumerate(goals) if any(_flat(w)[:3] in _flat(q) for w in words(g) if len(w) >= 2)]
    if len(hit) != 1 or re.search(r'교육\s*목표\s*\d|\d\s*번', q): return user
    row = next((r for r in link.get('member_rows') or [] if str(hit[0] + 1) in str(r.get('label'))), None)
    if not row: return user
    v = {re.sub(r'(?:능력)?과의\s*연계성$', '', k): x for k, x in row['values'].items() if '연계성' in k}; top = [k for k, x in v.items() if '높음' in str(x)]; low = [k for k, x in v.items() if '적음' in str(x)]
    return _say(user, '이 말이 든 학과 교육목표와 관련이 가장 큰 전공능력', '%s — 학과 교육목표 %d("%s")에 나오는 말이고, 이 목표와 연계성이 높은 전공능력임' % (', '.join(top), hit[0] + 1, goals[hit[0]]), '앞에서 말한 교육목표가 어느 전공능력과 가장 관련 있는지 묻는다', 연계성이_적은_전공능력=', '.join(low))


# ── 학번끼리 견주기 ──
_SAME = re.compile(r'똑같|같[아은나]|마찬가지|다른가|달라|차이')
def _cap_both(kg, user, sel, said, judged):
    """'(18학번인데 교양을 상한보다 많이 들었어요) 26학번 후배도 똑같아요?' — 두 학번의 규정이 다른데 같다고 답함."""
    q = said[-1]; ctx = ' '.join(said[-2:]); now = kg.curriculum['연도']; ys = sorted({2000 + int(y) for y in re.findall(r'(?<!\d)(?:20)?([0-2]\d)\s*학번', ctx)} | ({now} if re.search(r'신입생|신입', q) else set()))
    if len(said) < 2 or not _SAME.search(q) or len(ys) != 2 or ys[1] != now or not 2002 <= ys[0] <= 2020 or not re.search(r'교양', ctx) or not re.search(r'상한|넘|초과|42', ctx): return user
    if not any('교양 최대 상한 학점 초과 시 잔여학점으로 인정' in str(n.get('name')) for n in kg.nodes.values()): return user
    return _say(user, '교양 상한을 넘긴 학점의 처리가 두 학번에서 같은지', '아니요, 다름 — %d학번은 교양 상한을 넘긴 학점이 잔여학점으로 인정되고(19쪽 경과조치), %d학번은 42학점을 넘긴 교양이 졸업학점에도 졸업 잔여학점에도 들어가지 않고 총 취득학점과 성적에만 남음(1쪽)' % (ys[0], ys[1]), '앞에서 말한 교양 상한을 넘긴 학점의 처리가 %d학번에게도 같은지 묻는다' % ys[1])


def _same_rule(kg, user, sel, said, judged):
    """'25학번 선배도 나랑 똑같은 기준이야?' — 입학연도 교육과정을 따른다는 규정이 있는데 확인되지 않는다고 답함."""
    q = said[-1]; now = kg.curriculum['연도']; ys = {2000 + int(y) for y in re.findall(r'(?<!\d)(?:20)?([0-2]\d)\s*학번', q)}; old = [y for y in ys if y < now]
    if len(old) != 1 or not re.search(r'기준|요건|교육\s*과정|졸업', q) or not re.search(r'똑같|같[아은나]|마찬가지', q) or re.search(r'해제|경과|교양|전공|전필|전선|심층|학점|과목', q): return user
    if (sel.get('slots') or {}).get('admission_year') not in (None, now, old[0]): return user
    y = old[0]; return _say(user, '%d학번에게도 %d학번과 같은 기준이 적용되는지' % (y, now), '아니요 — 재학생은 입학연도의 교육과정을 따르므로 %d학번에게는 %d 교육과정이 적용되지 않음(학사담당자 확인)' % (y, now) + ('. 2025학년도 교육과정의 내용은 자료에 없어 무엇이 얼마나 다른지는 확인되지 않음' if y == 2025 else ''), '%d학번 학생도 같은 기준인지 묻는다' % y)


def _paren_curr(kg, user, sel, said, judged):
    """'2018 교육과정에도 2012~2016 현장실습 4학점 의무 해제가 적용돼요?' — 괄호 연도를 보통 입학연도로 보면 정해지는데 원문이 정하지 않았다고 답함."""
    q = said[-1]; m = re.search(r'(20[01]\d)\s*(?:학년도|년도?)?\s*(?:교육\s*과정|입학)', q)
    if not m or not re.search(r'해제|풀[렸려]|의무|해야|면제|적용', q): return user
    y = int(m[1]); hit = [(n, p) for n in kg.nodes.values() if str(n.get('id')).startswith('TI.') for p in [re.search(r'\((\d{4})~(\d{4})학년도\)', str(n.get('name')))] if p and any(w in _flat(q) and w in _flat(n['name']) for w in ('현장실습', '한국사'))]
    if not hit: return user
    say = []
    for n, p in hit:
        name = re.sub(r'^\[[^\]]*\]\s*|\s*(?:이수\s*)?해제\(.*$', '', str(n['name'])).strip(); inside = int(p[1]) <= y <= int(p[2])
        say.append('"%s"은 %s(해제 조항에 적힌 연도 %s~%s학년도)' % (name, '해제됨' if inside else '해제 대상이 아닌 것으로 봄', p[1], p[2]))
    sel['보통 이렇게 봄'] = '괄호 연도'
    return _say(user, '%d학년도 교육과정에서 해제되는지' % y, '; '.join(say) + '. 괄호 안 연도를 보통 입학연도로 봄(교육과정 자료에는 설명이 없음)', '%d학년도 교육과정을 적용받는 학생에게 해제되는지 묻는다' % y)


# ── 수강제한 ──
def _limited_more(kg, user, sel, said, judged):
    """'(경영학의이해 들어도 되나요? 못 듣는 과도 있다던데) 그렇게 막아둔 과목이 또 뭐가 있어요?' — 컴공은 제한이 없다고만 답함."""
    q = said[-1]
    if 'RU.RESTRICTION' not in (sel.get('nodes') or []) or len(said) < 2 or not re.search(r'또|다른|그런|그렇게|이렇게', q) or not re.search(r'뭐|무엇|어떤|있', q): return user
    row = next((r for r in user.get('계산') or [] if isinstance(r, dict) and str(r.get('답')).startswith('표에 있는 과목')), None)
    if not row: return user
    return _say(user, '학과별 수강제한이 걸린 교양 과목', re.sub(r'\s*\(컴퓨터공학과 행은 없음\)', '', str(row['답'])), '학과별로 수강을 막아 둔 교양 과목이 또 무엇인지 묻는다. 어느 학과 학생에게 걸린 것인지와 함께 과목을 모두 적는다', 덧붙일_말='컴퓨터공학과 학생에게 걸린 제한은 없음')


# ── 말한 학점: '그럼 졸업 확정이네' ──
def _sure(kg, user, sel, said, judged):
    """'(교양 36 전공 80 자유선택 14, 전필·영역 다 채움) 그럼 졸업 확정이네 ㅋㅋ' — 130학점을 채웠다고 하고 바로 뒤에 확인되지 않았다고 함."""
    q = said[-1]
    if judged or len(said) < 2 or len(_flat(q)) > 20 or not re.search(r'확정|졸업\s*(?:이네|각|가능|되는|된|하는)|끝난|다\s*된', q): return user
    base = TF._whole(kg, user, dict(sel, route='LOOKUP'), said[:-1])
    row = (base.get('계산') or [{}])[0] if base is not user else {}
    text = str(row.get('답') or '')
    if '요건은 모두 충족' not in text: return user
    return _say(user, '말씀하신 내용으로 졸업이 확정되는지', '확정은 아님 — ' + text, '말한 내용으로 졸업이 확정되는지 묻는다', 확정이라고_할_수_없는_까닭='학점과 과목 요건만 견준 값이고, 자료에 없는 요건(평점, 졸업 심사 절차 등)은 확인할 수 없음', 졸업_잔여학점=row.get('졸업 잔여학점'))


def _transfer(kg, user, sel, said, judged):
    """'(편입생인데 전공은 몇 학점?) 27년에 3학년으로 들어왔어요' — 2026 교육과정이 적용되지 않는 편입·전과생에게 2026 기준을 그대로 말함.
    담당자 답: 전과생·편입생은 해당연도의 해당학년 교육과정, 2026 교육과정은 2028년도에 3학년으로 전과·편입하는 학생부터."""
    q = said[-1]; ctx = ' '.join(said[-3:]); kind = re.search(r'편입|전과', ctx); y = re.search(r'(?<!\d)(?:20)?(2\d)\s*(?:년도?|학년도)', q); g = re.search(r'([234])\s*학년', q)
    if judged or not kind or not y or not g or not re.search(r'(?:들어|편입|전과|입학|왔|갔|했|가려|하려|예정|할)', q): return user
    if not any(str(n.get('id')) == 'RU.APPLY_YEAR' for n in kg.nodes.values()): return user
    now = kg.curriculum['연도']; year = 2000 + int(y[1]); base = year - int(g[1]) + 1; who = kind[0] + '생'
    more = {'편입생의 교양': '교양 이수 의무 없음'} if who == '편입생' else {}
    if base != 2025: return user   # 2028년도 3학년(= 2026 교육과정)은 이미 근거로 맞게 답함
    text = '%d 교육과정이 아님 — %s은 들어온 해의 그 학년 학생이 따르는 교육과정을 적용받고, %d년도의 %s학년은 %d학년도 교육과정을 따르는 학년임(학사담당자 확인). %s' % (now, who, year, g[1], base, '그 교육과정의 전공·졸업 학점은 자료에 없어 확인되지 않으며, 앞에서 말한 %d 교육과정의 학점은 이 학생에게 적용되는 값이 아님' % now if base == 2025 else '')
    return _say(user, '%d년도에 %s학년으로 %s한 학생에게 적용되는 교육과정' % (year, g[1], kind[0]), text, '%d년도에 %s학년으로 %s한 학생에게 어느 기준이 적용되는지 앞 질문에 이어 말한다' % (year, g[1], kind[0]), **more)


def _spoken(said):
    """이번 말까지 이어진 말에서 전공·교양 학점(가정이든 이수든) — '전공 90학점 들으면 … > 교양은 34만 들으면 되고?'."""
    got = {}
    for t in said[-4:]:
        for k, v in re.findall(r'(전공|교양)(?:은|는|을|이|도|만)?\s*(\d{2,3})(?!\s*(?:학번|년))', t): got[k] = float(v)
    return got
def _rest_two(kg, user, sel, said, judged):
    """'(전공 90 들으면 > 교양은 34만?) 그럼 90 34 하면 6 남는거 맞지' — 기준을 넘긴 학점을 세지 않아 그렇게 볼 수 없다고 답함. 이어서 '그 6은 아무거나 들어도 돼?'도 같은 셈으로 답한다."""
    from .student_conditions import need_of
    q = said[-1]
    if judged or len(said) < 2 or re.search(r'학번|복수|부전공|편입|전과', ' '.join(said[-4:])): return user
    got = _spoken(said); ask = re.search(r'남[는은았아음]|더\s*(?:들|필요|채)|모자|부족', q); any_ = re.search(r'아무\s*(?:거|것|과목)|뭘로|뭐로|무엇으로|무슨\s*과목|어떤\s*과목', q)
    if set(got) != {'전공', '교양'} or not kg.by_role('credit_cap'): return user
    need = {k: float(v) for k, v in need_of(kg).items() if v is not None}; cap = float(kg.nodes[kg.by_role('credit_cap')]['attrs']['value']); total = need['교양'] + need['전공'] + need['자유선택']
    if got['전공'] < need['전공'] or got['교양'] < need['교양']: return user
    left = max(0, total - got['전공'] - min(got['교양'], cap)); nums = [float(x) for x in re.findall(r'(?<!\d)\d{1,3}(?!\d)', q)]; add = '전공 %s + 교양 %s%s = %s학점' % (_n(got['전공']), _n(got['교양']), '(42까지 인정)' if got['교양'] > cap else '', _n(total - left))
    if any_ and left in nums and re.search(r'되|돼|채|들', q):
        sel['넘긴 학점으로 셈'] = True
        return _say(user, '남은 %s학점(졸업 잔여학점)을 무엇으로 채울 수 있는지' % _n(left), '자유선택 과목(다른 학과 전공과목, 교직·군사학 과목 등)으로 채우면 되고, 전공을 더 듣거나 교양을 합계 42학점까지 더 들은 학점도 보통 졸업 잔여학점으로 셈', '앞에서 셈한 남은 학점을 아무 과목으로 채워도 되는지 묻는다', 따로_채워야_하는_것='전공필수 9과목과 기초교양·균형교양 영역별 과목은 이 학점과 별도로 이수해야 함')
    if ask and not any_ and got['전공'] in nums and got['교양'] in nums:
        said_left = [x for x in nums if x not in got.values()]; sel['넘긴 학점으로 셈'] = True
        return _say(user, '전공 %s학점과 교양 %s학점을 들으면 졸업학점까지 남는 학점' % (_n(got['전공']), _n(got['교양'])), ('네, 맞음 — ' if said_left == [left] else '아니요 — ' if said_left else '') + '%s, 졸업학점 %s학점까지 %s학점 남음' % (add, _n(total), _n(left)), '두 구분의 학점을 더하면 졸업까지 몇 학점이 남는지 묻는다', 졸업_잔여학점='기준을 넘긴 전공·교양 학점은 보통 졸업 잔여학점을 채운 것으로 셈')
    return user


# ── 영어 시험 줄임말 ──
_SPEAK = re.compile(r'토스(?!트)|토익\s*스피킹|토익스피킹|toeic\s*speaking', re.I); _TEPS = re.compile(r'(뉴\s*|new\s*|신\s*)?(?:텝스|teps)', re.I)
def _exam(kg, user, sel, said, judged):
    """'토스는 몇'에 표에 없다고 하고(토익 스피킹), '텝스 300'에 옛 TEPS 기준만 견주어 안 된다고 함."""
    q = said[-1]; ctx = ' '.join(said[-3:]); node = kg.nodes.get('COND.ENGLISH')
    if not node or not re.search(r'면제|대영|대학\s*영어|영어|토익|오픽|토플|점수', ctx) or len(_flat(q)) > 24 or re.search(r'졸업|각각|교양|학점|맞|flex|플렉스|opic|오픽|토플|지텔프', q, re.I): return user
    at = {str(r['values'].get('면제 표의 영어시험 명칭')): str(r['values'].get('면제 표의 성적·점수 원문')) for r in node.get('member_rows') or [] if isinstance(r.get('values'), dict)}
    num = lambda pat: next((int(x) for x in re.findall(r'(?<!\d)(\d{2,3})(?!\d)', q[pat.search(q).end():])), None)
    if _SPEAK.search(q) and not re.search(r'토익(?!\s*스피킹)|텝스|오픽|토플', q) and 'TOEIC Speaking' in at:
        need = int(re.search(r'\d+', at['TOEIC Speaking'])[0]); got = num(_SPEAK); text = '%s 이상' % at['TOEIC Speaking']
        if got: text = ('면제됨' if got >= need else '면제 안 됨') + ' — 말한 점수 %d, 기준 %s' % (got, text)
        return _say(user, '토익 스피킹(TOEIC Speaking, 줄여서 토스)의 대학영어 이수면제 기준', text, '영어 이수면제에서 토익 스피킹 기준을 묻는다. 토스는 토익 스피킹의 줄임말이다')
    m = _TEPS.search(q); got = num(_TEPS) if m else None; v = re.search(r'(\d+)\D+(\d+)', at.get('TEPS', ''))
    if m and not m[1] and got and v and int(v[2]) <= got < int(v[1]):
        return _say(user, '텝스 %d점으로 대학영어 이수면제가 되는지' % got, '어느 텝스인지에 따라 다름 — New TEPS 성적이면 기준 %s점을 넘어 면제되고, 이전 TEPS 성적이면 기준 %s점에 못 미쳐 면제되지 않음' % (v[2], v[1]), '이 텝스 점수로 영어 이수면제가 되는지 묻는다', 면제되면='학점이 인정되는 것은 아니므로 그만큼 다른 교양을 더 들어 교양 34학점을 채워야 함')
    return user


# ── 실기가 있는 과목 ──
_CODING = re.compile(r'(?:코딩|실습|실기|프로그래밍)\S{0,3}\s*(?:을|를|이|가)?\s*(?:많이|많은|위주|중심|하는|있는|비중)')
def _hours(c):
    v = next((f['value'] for f in c.get('facts') or [] if f.get('label') == '실기'), None)
    return float(v['amount']) if isinstance(v, dict) and v.get('unit') == 'HOUR' else 0
def _practice(kg, user, sel, said, judged):
    """'코딩 많이하는 과목 추천좀' — 편성표에 실기 시간 칸이 있는데 자료에 없다고 답함."""
    ids = sel.get('실기 과목')
    if ids is None: return user
    cs = [kg.courses[i] for i in ids]; say = lambda c: '%s(%s학년 %s학기, 실기 %s시간)' % (c['name'], c['attrs'].get('year'), str(c['attrs'].get('term')).replace(',', '·'), _n(_hours(c)))
    return _say(user, '실기 시간이 있는 전공 과목', '%d과목 — %s' % (len(cs), ', '.join(map(say, cs))), '코딩·실습을 많이 하는 과목을 묻는다. 실기 시간이 있는 전공 과목을 알려 준다', 자료의_한계='과목마다 코딩을 얼마나 하는지는 자료에 없고, 편성표의 실기 시간으로 고른 것임')


def _give_info(kg, user, sel, said, judged):
    """'내 정보를 입력하면 뭘 해야 하는지 알려줄 수 있냐고' — 성적표를 넣으면 남은 것을 알려 주는데, 최종 판정은 하지 않는다는 말을 앞세움."""
    q = said[-1]
    if judged or not re.search(r'(?:내|제|나의|저의)\s*(?:학적\s*|이수\s*|성적\s*)?(?:정보|성적표?|이수\s*내역|기록)\S{0,2}\s*(?:를|을)?\s*(?:주면|드리면|알려\s*주면|알려\s*드리면|입력하면|넣으면|올리면|보여\s*주면)', q) or not re.search(r'줄\s*수\s*있|알려\s*줘|알려\s*주|돼|되|가능|주나', q): return user
    c = kg.curriculum
    return _say(user, '정보를 주면 더 해야 할 것을 알려 줄 수 있는지', "네 — 화면의 '졸업 요건 확인'에 와글 성적표 PDF를 넣으면 졸업 요건마다 채웠는지와 남은 학점·과목을 알려 줌(%s학번 %s 학생)" % (c.get('연도'), c.get('짧은 이름')), '자기 정보를 주면 앞으로 무엇을 더 해야 하는지 알려 줄 수 있는지 묻는다', 성적표_없이='들은 과목이나 학점을 대화에 적으면 그 내용으로 기준과 견주어 줌')


_ADD_UP = re.compile(r'^(?:그럼|그러면|그거|그걸|이거|다|모두|전부|싹)*(?:합쳐서|합치면|합하면|더하면|합계는?|총합은?|합은)(?:얼마|몇학점|몇|총)?\S{0,4}$')
def _add_up(kg, user, sel, said, judged):
    """'(전선 몇학점? > 전필은 > 교양 > 잔여는) 합쳐서' — 마지막 하나만 다시 답함. 앞에서 물은 구분의 기준을 더한다."""
    from .student_conditions import need_of
    if judged or len(said) < 3 or not _ADD_UP.match(_bare(said[-1])) or re.search(r'\d', ' '.join(said[-6:])): return user
    need = {k: float(v) for k, v in need_of(kg).items() if v is not None}; got = []
    for t in reversed(said[:-1][-6:]):
        if len(_flat(t)) > 16: break
        names = [_KIND[k] for k in _KIND if k in _flat(t)] + (['자유선택'] if re.search(r'잔여|자유\s*선택|자선', t) and '교양' not in t else []) + (['균형교양'] if re.match(r'균형', t) else [])
        if not names: break
        got += names
    got = {k for k in got if k in need}
    if '교양' in got: got -= {'기초교양', '균형교양'}
    if '전공' in got: got -= {'전공필수', '전공선택'}
    if len(got) < 2: return user
    order = [k for k in ('교양', '기초교양', '균형교양', '전공', '전공필수', '전공선택', '자유선택') if k in got]; total = sum(need[k] for k in order); name = {'자유선택': '졸업 잔여학점'}
    whole = '교양' in got and '자유선택' in got and ('전공' in got or {'전공필수', '전공선택'} <= got)
    return _say(user, '앞에서 물은 구분의 기준 학점을 더한 값', '%s학점%s — %s' % (_n(total), '(졸업학점과 같음)' if whole else '', ' + '.join('%s %s' % (name.get(k, k), _n(need[k])) for k in order)), '앞에서 하나씩 물은 구분의 학점을 모두 더하면 얼마인지 묻는다')


_FIELD_OPEN = re.compile(r'계열: 컴퓨터공학과\(AI융합기초[^)]*\) — 원문이 정하지 않음(?:\s*\[[^\]]*\])*')
def _field_line(kg, user, sel, said):
    """'그 중에 컴공은 AI 뭐 들어야 됨?'·'인문사회계열 그거 들으면 안 되나' — 근거의 '계열을 정하지 않음' 줄 때문에 고르지 못한다고 답함(12-29 사용자: 보통 이공계열로 봄). 계열이 걸린 질문에서만 그 줄을 바꾼다."""
    if (kg.curriculum or {}).get('학과') != RF.USUAL_DEPT or not re.search(r'계열|융합\s*기초|인공\s*지능|(?<![a-z])ai(?![a-z])', said[-1] + ' ' + str(sel.get('question_resolved')), re.I): return user
    q = _flat(said[-1])
    for c in kg.courses.values():
        if '계열' in c['name']: q = q.replace(_flat(re.sub(r'^\([^)]*\)', '', c['name'])), '')
    if not re.search(r'계열|이공|컴공|컴퓨터공학과|우리과|저희과|우리학과', q) or re.search(r'계열학생|원문|자료|적혀|써|피지컬|코드', q): return user
    hit = []
    def turn(v):
        if isinstance(v, dict): return {k: turn(x) for k, x in v.items()}
        if isinstance(v, list): return [turn(x) for x in v]
        if isinstance(v, str) and _FIELD_OPEN.search(v): hit.append(1); return _FIELD_OPEN.sub('계열: 컴퓨터공학과는 보통 이공계열로 봄 — 이공계열 표시 과목은 고를 수 있고 인문·사회·경영·예체능계열 표시 과목은 대상이 아닌 것으로 봄(컴퓨터공학과의 계열은 자료에 적혀 있지 않아 학과에 확인 필요)', v)
        return v
    out = {k: (turn(v) if k not in ('질문', '앞 대화', '질문 풀이') else v) for k, v in user.items()}
    if hit: sel['계열을 보통으로 봄'] = True; return out
    return user


def _plan_more(kg, user, sel, said, judged):
    """'교양 40 전공 80 들었는데 10학점 더 들으면 졸업되는거야?' — 더해 보면 130인데 확정할 수 없다는 말부터 함. '교양으로는?'도 말한 교양 학점에서 남은 몫으로 답한다."""
    from .student_conditions import need_of
    q = said[-1]
    if judged or re.search(r'학번|복수|부전공|편입|전과', ' '.join(said[-4:])) or not kg.by_role('credit_cap'): return user
    got = _spoken(said); text = ' '.join(said[-4:]); free = re.search(r'자유\s*선택|자선|잔여', text)
    if set(got) != {'전공', '교양'} or free or re.search(r'전필|전선|전공\s*(?:필수|선택)|기초|균형|균교', text): return user
    need = {k: float(v) for k, v in need_of(kg).items() if v is not None}; cap = float(kg.nodes[kg.by_role('credit_cap')]['attrs']['value']); total = need['교양'] + need['전공'] + need['자유선택']
    if got['전공'] < need['전공'] or got['교양'] < need['교양']: return user
    have = got['전공'] + min(got['교양'], cap); left = max(0, total - have); add = '교양 %s%s + 전공 %s' % (_n(got['교양']), '(42까지 인정)' if got['교양'] > cap else '', _n(got['전공'])); m = re.search(r'(\d{1,2})\s*학점\s*(?:만\s*)?더', q)
    if m and re.search(r'졸업|되|돼|끝|채', q):
        x = float(m[1]); sel['넘긴 학점으로 셈'] = True
        text = ('졸업학점은 채워짐 — ' if x >= left else '아직 모자람 — ') + '%s + 더 들을 %s = %s학점, 졸업학점 %s학점' % (add, _n(x), _n(have + x), _n(total)) + ('' if x >= left else '까지 %s학점 남음' % _n(left - x))
        return _say(user, '말한 학점에 %s학점을 더 들으면 졸업학점이 채워지는지' % _n(x), text, '%s학점을 더 들으면 졸업할 수 있는지 묻는다' % _n(x), 따로_확인할_것='전공필수 9과목, 기초교양 영역별 과목, 균형교양 4개 영역을 모두 이수했는지', 덧붙일_말='학점을 견준 값이고 졸업 확정은 아님')
    if len(said) > 1 and left and re.match(r'^(?:그럼|그러면|근데)?(?:그|남은)?(?:\d{1,2}학점)?(?:은|을|도)?(?:다)?(?:전공|전선)(?:으로는?|과목으로는?|으로만?다?채워도)\S{0,8}$', _bare(q)) and re.search(r'더\s*(?:들|이수)|채[워우]|남', ' '.join(said[-3:-1])):
        sel['넘긴 학점으로 셈'] = True
        return _say(user, '남은 %s학점을 전공으로 채울 수 있는지' % _n(left), '가능 — 전공은 기준(78학점)을 넘겨 들은 학점도 졸업학점에 들어가고 보통 졸업 잔여학점을 채운 것으로 셈. %s + 전공 %s 더 = %s학점' % (add, _n(left), _n(total)), '남은 학점을 전공 과목으로 채워도 되는지 묻는다', 따로_확인할_것='전공필수 9과목, 기초교양 영역별 과목, 균형교양 4개 영역을 모두 이수했는지')
    if len(said) > 1 and left and re.match(r'^(?:그럼|그러면|근데)?교양(?:으로는?|과목으로는?|으로채워도)\S{0,8}$', _bare(q)) and re.search(r'채[워우]|메[꾸우]|더\s*(?:들|이수)|남', ' '.join(said[-3:-1])):
        room = max(0, cap - got['교양']); sel['넘긴 학점으로 셈'] = True
        return _say(user, '남은 %s학점을 교양으로 채울 수 있는지' % _n(left), ('%s학점까지만 가능 — 교양은 42학점까지 인정되고 이미 %s학점을 들었음. 나머지 %s학점은 전공이나 자유선택으로 채워야 함' % (_n(room), _n(got['교양']), _n(left - room)) if room < left else '가능 — 교양은 42학점까지 인정되므로 앞으로 %s학점까지 더 셀 수 있음' % _n(room)) if room else '안 됨 — 교양은 42학점까지만 인정되는데 이미 %s학점을 들었음' % _n(got['교양']), '남은 학점을 교양으로 채워도 되는지 묻는다')
    return user


def _cohort(user):
    y = (user.get('연도 범위') or {}).get('교육과정 적용연도') if isinstance(user.get('연도 범위'), dict) else None
    return y if isinstance(y, int) else None
def _cohort_elect(kg, user, sel, said, judged):
    """'(22학번 교양 몇 학점?) 전선은?' — 19쪽 '57(35)'에서 괄호 안 35를 기준으로 말함. 기준은 앞의 57이고, 35는 묻지 않으면 말하지 않는다(12-29 사용자)."""
    q = said[-1]; y = _cohort(user)
    if judged or not y or len(_flat(q)) > 24 or not re.search(r'전선|전공\s*선택', q) or re.search(r'전필|전공\s*필수|교양|35|괄호|최소\s*전공|과목|들었|넘|남|부족|더|심화|졸업학점', q): return user
    hit = [m for n in kg.nodes.values() for m in [re.search(r'교육과정 적용년도 (\d{4})~(\d{4}) .*전공선택 (\d+)\((\d+)\)', str(n.get('name')))] if m and int(m[1]) <= y <= int(m[2])]
    if len({m[3] for m in hit}) != 1: return user
    return _say(user, '%d학번의 전공선택 기준 학점' % y, '%s학점(19쪽 경과조치)' % hit[0][3], '%d학번 학생의 전공선택 기준 학점을 묻는다' % y)
def _cohort_basic(kg, user, sel, said, judged):
    """'(22학번인데 기초교양 안 들은 거 있는데 괜찮?) 19학번 친구는?' — 앞에서 물은 기초교양 대신 교양 학점을 답함."""
    m = re.match(r'^(?:그럼|그러면|근데)?(?:20)?([0-2]\d)학번(?:인)?(?:친구|선배|동기|형|누나|언니|오빠|후배|애)?(?:은|는|도)?(?:요|괜찮\S*|어때\S*|똑같\S*|마찬가지\S*)?$', _bare(said[-1]))
    if judged or len(said) < 2 or not m or not re.search(r'기초\s*교양|균형\s*교양|기교|균교', said[-2]) or not re.search(r'안\s*들|못\s*들|들어야|필수|의무|면제|빠|괜찮', said[-2]) or not any('기초교양 및 균형교양 이수 의무 면제' in str(n.get('name')) for n in kg.nodes.values()): return user
    y = 2000 + int(m[1])
    if not 2002 <= y <= 2020: return user
    return _say(user, '%d학번의 기초교양·균형교양 이수 의무' % y, '면제됨 — 기초교양과 균형교양을 이수하지 않아도 됨(19쪽 2002~2020 경과조치). 교양 학점은 26학점을 채워야 함', '앞에서 물은 기초교양·균형교양을 안 들어도 되는지를 %d학번에 대해 이어 묻는다' % y)


# ── 성적표를 넣고 이어 묻기 ──
def _blank(c): return not (c.get('성적') or '').strip()
def _judge_with(kg, judged, change, adds=()):
    """듣는 중인 과목의 성적을 change(과목)로 정하고, 학점을 더해 다시 판정."""
    cs = [dict(c, 성적=change(c)) if _blank(c) else c for c in judged[1]]
    return TF._again(kg, (judged[0], cs), adds)
def _is(c, kind): return True if not kind else str(c.get('이수구분')).startswith('전공') if kind == '전공' else '교양' in str(c.get('이수구분')) if kind == '교양' else kind in str(c.get('이수구분'))
def _sum(result, name): return str((_rows(result).get(name) or {}).get('학생') or '')
_FAIL_NOW = re.compile(r'(?:f|에프|낙제|떨어지|망하|못\s*따|과락)\s*(?:나오|받|맞|뜨|나|되|이)?\s*(?:면|으면|라면)', re.I)
def _fail_now(kg, user, sel, said, judged):
    """'지금 듣는 전공 둘 다 f면? > 하나만 f면' — 아직 학점에 들어 있지 않은 과목을 한 번 더 뺀 숫자를 답함."""
    q = said[-1]; ctx = q if re.search(r'지금|이번\s*학기|듣는|수강\s*중', q) else ' '.join(said[-2:])
    if not _ok(judged) or not _own(sel) or not _FAIL_NOW.search(q) or not re.search(r'지금|이번\s*학기|듣는|수강\s*중', ctx) or GX._courses_in(kg, q): return user
    k = re.search(r'전공|교양|자유\s*선택', q) or re.search(r'전공|교양|자유\s*선택', ctx); kind = _flat(k[0]) if k else None
    now = [c for c in judged[1] if _blank(c) and _is(c, kind) and float(c.get('학점') or 0) > 0]
    if not now: return user
    one = bool(re.search(r'하나만|한\s*(?:과목|개)만?|하나', q)); pts = {float(c['학점']) for c in now}
    if one and len(pts) != 1: return user
    m = re.search(r'(둘|두|셋|세)\s*(?:다|과목|개)', q)
    if m and not one and {'둘': 2, '두': 2, '셋': 3, '세': 3}[m[1]] != len(now): return user
    fail = now[:1] if one else now; ids = {id(c) for c in fail}
    then = _judge_with(kg, judged, lambda c: 'F' if id(c) in ids else 'P'); ok = TF._again(kg, judged, passing=True); lack = TF._lacks(then)
    if then.get('결론') == '판정하지 않음': return user
    what = '%s 가운데 하나(%s학점)' % (', '.join(c['과목명'] for c in now), _n(now[0]['학점'])) if one else ', '.join('%s(%s학점)' % (c['과목명'], _n(c['학점'])) for c in now)
    if then.get('넘긴 학점으로 채운 잔여학점'): sel['넘긴 학점으로 셈'] = True
    more = ', '.join('%s %s' % (k, _sum(then, k)) for k, v in _rows(then).items() if v.get('부족') and k.endswith('학점') and k not in ('졸업학점', '전공 학점'))
    return _say(user, '지금 듣는 과목에서 %s만 F를 받고 나머지는 모두 통과했을 때' % what, ('확인한 요건은 그래도 모두 채움' if not lack else '모자란 요건이 남음 — ' + ', '.join(lack)) + '. 졸업학점 %s, 전공 %s' % (_sum(then, '졸업학점'), _sum(then, '전공 학점')) + (', ' + more if more else ''), 'F를 받으면 요건이 어떻게 되는지 묻는다', **{'모두 통과하면': '졸업학점 %s, 전공 %s. 모자란 요건: %s' % (_sum(ok, '졸업학점'), _sum(ok, '전공 학점'), ', '.join(TF._lacks(ok)) or '없음')})
_TERMS = re.compile(r'([1-8]|한|두|세|네)\s*학기\s*(?:로|에|동안|만에|안에|면)?\s*(?:나누|나눠|끝내|끝낼|다\s*들|채우|채울|졸업|하면)')
def _per_term(kg, user, sel, said, judged):
    """'남은거 7학기로 나누면' — 남은 114학점이 아니라 '졸업 잔여학점' 18을 나눔. '3학기에 끝내려면?' — 한 학기 학점을 빼고 답함."""
    q = said[-1]; m = _TERMS.search(q)
    if not m or re.search(r'교양|전공|전필|전선|잔여|계절|조기', q): return user
    n = {'한': 1, '두': 2, '세': 3, '네': 4}.get(m[1]) or int(m[1]); have = None
    if judged and _ok(judged) and _own(sel):
        if not re.search(r'남은|남는|나머지|모자란|부족한|졸업', q) and not (len(said) > 1 and re.search(r'학기(?:로|에|씩)?\s*(?:나누|나눠)|한\s*학기에\s*(?:몇|얼마)', said[-2])): return user
        left = float(TF._total(judged[0]).get('부족') or 0); have = _sum(judged[0], '졸업학점')
        big = sum(float((_rows(judged[0]).get(x) or {}).get('부족') or 0) for x in ('교양 학점', '전공 학점'))
        if big > left: return user
    elif not judged:
        if len(said) < 2 or not re.search(r'학기', said[-2]) or not re.search(r'몇\s*학점\s*씩|한\s*학기', ' '.join(said[-2:])): return user
        r = [x for x in user.get('프로그램이 확정한 값') or [] if isinstance(x, dict) and x.get('요건') == '졸업학점' and x.get('부족 학점')]
        if len(r) != 1: return user
        left, have = float(r[0]['부족 학점']), '%s학점' % r[0]['학생이 말한 학점']
    else: return user
    if not left: return user
    each = left / n; text = '%s학점' % _n(left / n) if each == int(each) else '약 %.1f학점(학점은 정수이니 %d학점씩이면 넉넉함)' % (each, int(each) + 1)
    return _say(user, '졸업까지 남은 학점을 %d학기로 나눈 한 학기 학점' % n, '한 학기에 %s — 남은 %s학점 ÷ %d학기. 지금 %s, 졸업 기준 130학점' % (text, _n(left), n, have), '졸업까지 남은 학점 전체를 %d학기로 나누면 한 학기에 몇 학점인지 묻는다' % n, 참고='한 학기에 신청할 수 있는 최대 학점은 자료에 없음')
_LEFT_KIND = re.compile(r'^(?:그럼|그러면|근데)?(기초교양|균형교양|교양|전공필수|전필|전공선택|전선|전공)(?:학점)?(?:은|는|도)?(?:그럼|이제)?(?:다)?(?:끝나|끝|채워지|채워져|차|되|돼|몇남|몇학점남|얼마남|남)\S{0,6}$')
def _pass_kind(kg, user, sel, said, judged):
    """'(지금 듣는 거 다 패스하면 몇 학점? > 거기서 전공은? > 전공 몇 남는거야) 교양은 다 끝나?' — 통과한다는 가정이 풀림."""
    m = _LEFT_KIND.match(_bare(said[-1])) or (_SHORT.match(_bare(said[-1])) if len(said) > 1 and _LEFT_KIND.match(_bare(said[-2])) else None)
    if not m or not _ok(judged) or not _own(sel): return user
    on = False
    for t in reversed(said[:-1][-4:]):
        if TF._PASS.search(t): on = True; break
        if len(_flat(t)) > 16 or re.search(r'지금\s*(?:까지|기준|은)|현재|빼고|말고|f면', t): return user
    kind = _KIND[m[1]]; then = TF._again(kg, judged, passing=True); r, now = _rows(then).get(kind + ' 학점'), _rows(judged[0]).get(kind + ' 학점')
    if not on or not r or not now: return user
    lack = [x for x in TF._lacks(then) if x.startswith(kind)]
    if kind == '교양': lack += [x for x in TF._lacks(then) if re.match(r'기초교양|균형교양|열린|미래|AI융합|글로벌', x)]
    return _say(user, '지금 듣는 과목을 모두 통과했을 때의 %s(앞 질문의 가정을 이음)' % kind, ('모두 채움 — %s(기준 %s)' % (r['학생'], r['기준']) if not lack else '아직 남음 — %s(기준 %s). 모자란 것: %s' % (r['학생'], r['기준'], ', '.join(lack))), '앞 질문처럼 지금 듣는 과목을 모두 통과한다고 볼 때 %s이 끝나는지 묻는다' % kind, 지금까지_딴_것만_세면='%s, %s' % (now['학생'], '%s학점 모자람' % _n(now['부족']) if now.get('부족') else '채움'))
def _must_names(kg, user, sel, said, judged):
    """'(현장실습 빼면 전공 몇인데) 전필 뭐 남음' — 남은 과목이 아니라 앞의 가정을 이은 학점을 답함."""
    if not re.match(r'^(?:그럼|그러면|근데|아)?(?:전필|전공필수|필수)(?:은|는|이|가)?(?:과목)?(?:이제)?(?:뭐뭐|뭐|머|무엇|어떤거|어떤게|무슨과목)(?:가|이)?(?:더)?(?:남|안들|못들|빠졌|빠진)\S{0,6}$', _bare(said[-1])) or not _ok(judged) or not _own(sel): return user
    gone = [str(x) for x in (_rows(judged[0]).get('전공필수 과목') or {}).get('빠진 과목') or []]
    if not gone: return _say(user, '아직 이수하지 않은 전공필수 과목', '없음 — 전공필수 9과목을 모두 이수함', '남은 전공필수 과목을 묻는다')
    cs = {c['name']: c for c in kg.courses.values()}; on = {str(c.get('과목명')) for c in judged[1] if _blank(c)}; names = [re.sub(r'\([^()]*\)$', '', x) for x in gone]
    if not all(n in cs for n in names): return user
    return _say(user, '아직 이수하지 않은 전공필수 과목', '%d과목 — %s' % (len(names), ', '.join('%s(%s학점, %s학년 %s학기%s)' % (n, _n(cs[n]['attrs'].get('credits') or 0), str(cs[n]['attrs'].get('year')).replace('전', '전'), str(cs[n]['attrs'].get('term')).replace(',', '·'), ', 지금 듣는 중' if n in on else '') for n in names)), '남은 전공필수 과목이 무엇인지 묻는다')
def _next_must(kg, user, sel, said, judged):
    """'(다음 학기에 뭐 들으면 좋을까) 전필은 없네?' — 다음 학기가 아니라 남은 전공필수 전부를 늘어놓음."""
    if not re.match(r'^(?:그럼|그러면|근데)?(?:전필|전공필수)(?:은|는|이|가)?(?:하나도)?없(?:네|어|나|음|는거|는건)\S{0,4}$', _bare(said[-1])) or not _ok(judged) or len(said) < 2 or not re.search(r'다음\s*학기|담\s*학기', said[-2]) or not isinstance(user.get('학생의 학기'), dict): return user
    t = user['학생의 학기']; opened = next((str(v) for k, v in t.items() if '열리는 것' in k), ''); above = next((str(v) for k, v in t.items() if '위인 과목' in k), '')
    if not opened: return user
    mine = [x for x in re.findall(r'([^,()]+)\(([^()]*)\)', opened) if x[0].strip() not in above]
    up = [x for x in above.split(' — ')[0].split(', ') if x and x != '없음']
    return _say({k: v for k, v in user.items() if k != '학생의 학기'}, '다음 학기에 들을 차례인 전공필수 과목', ('%s만 있음(%s)' % (', '.join(x[0].strip() for x in mine), ', '.join(x[1] for x in mine)) if mine else '네, 없음') + (' — 남은 다른 전공필수는 더 위 학년이나 다른 학기에 편성되어 있어 아직 들을 차례가 아님' if up or mine else ''), '다음 학기에 들을 전공필수가 없는지 묻는다', 더_위_학년_편성='%s은 그 학기에 열리지만 더 위 학년 과목임' % ', '.join(up) if up else None)
def _no_year(kg, user, sel, said, judged):
    """'4학년땐 전공 하나도 안들어도 됨?' — 성적표가 있는데 규정으로만 찾아 근거가 없다고 함."""
    q = said[-1]
    if not _ok(judged) or not re.search(r'[1-4]\s*학년', q) or not re.search(r'전공', q) or not re.search(r'하나도|전혀|아예|안\s*(?:들어도|듣고)', q) or re.search(r'졸업|채우|신입생|친구|선배', q): return user
    return RF._without(kg, user, dict(sel, question_resolved=re.sub(r'학기에는?', '에', str(sel.get('question_resolved') or ''))), [*said[:-1], q + ' 졸업하려면'], judged)
def _only_ge(kg, user, sel, said, judged):
    """'(4학년땐 전공 안 들어도 됨?) 그럼 교양만 들으면 되네' — 남은 것 전체로 답해야 함."""
    if not re.match(r'^(?:그럼|그러면|이제|그니까)*교양만(?:더|다)?(?:들으면|채우면|하면)(?:되|돼|끝|졸업)\S{0,6}$', _bare(said[-1])) or not _ok(judged): return user
    lack = TF._lacks(judged[0])
    if not lack: return user
    room = TF._ge_room(kg, judged[0]); left = float(TF._total(judged[0]).get('부족') or 0); other = [x for x in lack if re.match(r'전공필수 과목|전공 학점|전공선택', x)]
    ge = float((_rows(judged[0]).get('교양 학점') or {}).get('부족') or 0); yes = not other and left <= room
    text = ('됨 — 교양 %s학점을 더 들으면 졸업학점까지 채움' % _n(max(left, ge))) if yes else '교양만으로는 안 됨 — ' + '. '.join(x for x in (('교양은 42학점까지만 졸업학점에 들어가 %s학점까지만 더 쓸 수 있는데 졸업까지 %s학점이 모자람(나머지 %s학점은 자유선택이나 전공으로)' % (_n(room), _n(left), _n(left - room))) if left > room else '', '전공에 남은 것: ' + ', '.join(other) if other else '') if x)
    sel['넘긴 학점으로 셈'] = True
    return _say(user, '교양만 더 들어서 졸업 요건을 다 채울 수 있는지', text, '교양만 들으면 되는지 묻는다', 교양에서_꼭_채워야_하는_것=', '.join(x for x in lack if not re.match(r'졸업|전공', x)))
def _area_after(kg, user, sel, said, judged):
    """'(이번 학기 끝나면 졸업 가능? > 인문예술이 비었다고?) 그럼 계절학기에 하나 들으면 되나' — 통과 가정이 풀려 다른 요건도 모자란다고 답함."""
    q = said[-1]
    if not _ok(judged) or not TF._on_pass(said) or not re.search(r'하나\s*(?:만\s*)?(?:더\s*)?(?:들으면|채우면|하면)\s*(?:되|돼|끝|졸업)', q) or re.search(r'전공|전필|전선|자유', q): return user
    then = TF._again(kg, judged, passing=True); gone = [str(x) for x in (_rows(then).get('균형교양 영역') or {}).get('빠진 영역') or []]
    if len(gone) != 1 or then.get('결론') == '판정하지 않음': return user
    pool = [c for c in kg.courses.values() if _area(gone[0]) in _area(c['attrs'].get('area')) and '균형' in str(c['attrs'].get('classification'))]
    code = next((str(c.get('이수구분')) for c in judged[1] if _area(gone[0]) in _area(c.get('이수구분'))), '균형교양-' + gone[0]); after = TF._again(kg, judged, [(code, 1)], passing=True); lack = TF._lacks(after)
    s = [c for c in pool if re.search(r'하계|동계', str(c['attrs'].get('term')))] if '계절' in q else []
    if after.get('넘긴 학점으로 채운 잔여학점'): sel['넘긴 학점으로 셈'] = True
    return _say(user, '지금 듣는 과목을 모두 통과하고 %s 영역 한 과목을 더 들었을 때(앞 질문의 가정을 이음)' % gone[0], ('계절학기로는 안 됨 — 계절학기에 편성된 %s 과목이 없어 1학기나 2학기에 들어야 함. 그 한 과목을 들으면 ' % gone[0] if '계절' in q and not s else '') + ('확인한 요건을 모두 채움' if not lack else '아직 모자람 — ' + ', '.join(lack)) + '. 졸업학점 %s' % _sum(after, '졸업학점'), '%s 과목 하나만 더 들으면 되는지 묻는다' % gone[0], **({'계절학기에 편성된 %s 과목' % gone[0]: ', '.join('%s(%s학점, %s)' % (c['name'], _n(c['attrs'].get('credits') or 0), c['attrs'].get('term')) for c in s)} if s else {}))
def _opens(kg, user, sel, said, judged):
    """'(인문예술이 비었다고? > 계절학기에 하나 들으면 되나) 뭐가 열리는데' — 열리는 과목이 아니라 남은 요건을 답함."""
    if not re.match(r'^(?:그럼|그러면|근데)?(?:거기)?(?:뭐가|뭐|머가|어떤게|어떤과목이|무슨과목이|뭐뭐)(?:열리|열려|열림|개설|있는데|있어|있나)\S{0,5}$', _bare(said[-1])) or len(said) < 2: return user
    near = ' '.join(said[-3:-1]); term = re.search(r'계절|여름|겨울|([12])\s*학기', said[-2])
    names = {_area(c['attrs'].get('area')): str(c['attrs'].get('area')) for c in kg.courses.values() if '균형' in str(c['attrs'].get('classification')) and c['attrs'].get('area')}; hit = [k for k in names if re.sub(r'^\d+\.?', '', k) in _area(near)]
    if not term or len(hit) != 1: return user
    cs = [c for c in kg.courses.values() if _area(c['attrs'].get('area')) == hit[0] and (re.search(r'하계|동계', str(c['attrs'].get('term'))) if not term[1] else term[1] in str(c['attrs'].get('term')).split(','))]; label = re.sub(r'^\d+\.?', '', names[hit[0]])
    return _list_row(kg, user, '%s 영역에서 %s에 열리는 과목' % (label, '%s학기' % term[1] if term[1] else '계절학기(하계·동계)'), cs, '앞에서 말한 영역과 학기에 열리는 과목을 묻는다')
def _worry(kg, user, sel, said, judged):
    """'심층상담 안했는데 큰일난거?' — 아직 남은 학기에 들으면 되는데 졸업 요건을 못 채웠다고만 함."""
    q = said[-1]; cs = GX._courses_in(kg, q)
    if not _ok(judged) or len(cs) != 1 or not re.search(r'안\s*(?:했|들었|들은)|못\s*(?:했|들었|들은)', q) or not re.search(r'큰일|망|괜찮|어떡|어쩌|늦', q): return user
    c = cs[0]; a = c['attrs']; must = a.get('classification') == '전공필수'
    if any(str(x.get('과목명')) == c['name'] for x in judged[1]): return user
    return _say(user, '%s 아직 듣지 않은 것이 문제인지' % TF._josa(c['name'], '을', '를'), ('큰일은 아님 — 졸업 전까지 들으면 됨. 전공필수라 졸업하려면 꼭 들어야 하고(%s학점), %s %s학기에 열림' if must else '문제없음 — 꼭 들어야 하는 과목이 아님(%s학점). %s %s학기에 열림') % (_n(a.get('credits') or 0), '전 학년' if str(a.get('year')) == '전' else '%s학년' % a.get('year'), str(a.get('term')).replace(',', '·')), '아직 안 들은 것이 큰 문제인지 묻는다')
_GP = {'A+': 9, 'A0': 8, 'A': 8, 'B+': 7, 'B0': 6, 'B': 6, 'C+': 5, 'C0': 4, 'C': 4, 'D+': 3, 'D0': 2, 'D': 2, 'F': 0}
def _worst(kg, user, sel, said, judged):
    """'(1학년때 들은 전선 > b+ 이상은?) 제일 못본 과목이 뭐야' — 앞의 범위가 남아 전체에서 고르지 않음."""
    m = re.match(r'^(?:그럼|그러면|근데)?(?:내가|나|저|제가)?(?:제일|가장|젤)(못본|낮은|망한|안좋은|안나온|잘본|높은|잘나온|잘받은)(?:과목|거|건|게|성적)\S{0,8}$', _bare(said[-1]))
    if not m or not _ok(judged): return user
    cs = [c for c in judged[1] if _grade(c) in _GP]
    if not cs: return user
    f = max if re.search(r'잘|높', m[1]) else min; g = f(_GP[_grade(c)] for c in cs); hit = [c for c in cs if _GP[_grade(c)] == g]
    return _say(user, '이수 내역 전체에서 성적이 가장 %s 과목' % ('높은' if f is max else '낮은'), '%s — %s' % (_grade(hit[0]), ', '.join('%s(%s-%s학기, %s학점)' % (c['과목명'], c.get('년도'), c.get('학기'), _n(c.get('학점') or 0)) for c in hit)), '성적표 전체에서 묻는다')
def _ai_short(said):
    """줄여 말한 AI 입문 과목의 온 이름: '인문사회계열 그거 들으면 안되나'(앞에서 AI 과목을 물은 뒤)"""
    q = said[-1]; full = {'인문사회계열': '인문사회계열을위한인공지능입문', '자연공학계열': '자연공학계열을위한인공지능입문'}
    m = re.search(r'(인문사회계열|자연공학계열)(?:을|를)?\s*(?:위한)?\s*(?:인공지능|ai)\s*입문', q, re.I) or re.match(r'^(?:그럼|그러면|근데)?\s*(인문사회계열|자연공학계열)\s*(?:꺼|거|것|건|껀|그거|그것)(?:은|는|도|요)*\s*(?:되|돼|(?:들어도|들으면)\s*\S*)?\s*[?？.]*$', q)
    return full[m[1]] if m and (re.search(r'인공지능|ai', q, re.I) or len(said) > 1 and re.search(r'인공지능|(?<![a-z])ai(?![a-z])', said[-2], re.I)) and full[m[1]] not in _flat(q) else None
def _ai_field(kg, user, sel, said, judged):
    """'ai융합기초는 된거지?' — 소문자로 쓰면 보통 이공계열로 보는 답이 나가지 않음."""
    q = said[-1]; name = _ai_short(said)
    if name: return RF._marked(kg, user, sel, [*said[:-1], name + ' 들으면 AI융합기초가 채워지나요'], judged)
    if not judged or 'AI융합기초' in _flat(q) or 'AI융합기초' not in _flat(q).upper(): return user
    return RF._marked(kg, user, sel, [*said[:-1], re.sub(r'ai', 'AI', q, flags=re.I)], judged)


# ── 규정을 짧게 물음 ──
def _sport_ge(kg, user, sel, said, judged):
    """'체육도 균교로 쳐줘?', '교양 2는 체육 두개로 때워도 돼?' — 체육 과목이 어느 영역인지 받지 못해 근거가 없다고 함."""
    q = said[-1]; ctx = ' '.join(said[-2:])
    if not _SPORT.search(q) or not re.search(r'쳐|인정|때[우워]|채[우워운]|되|돼|들어가', q) or re.search(r'전공|전필|전선|자유|동아리|학수번호', q) or any(_SPORT.search(c['name']) and _flat(c['name']) in _flat(q) for c in kg.courses.values()): return user
    cs = [c for c in kg.courses.values() if c['attrs'].get('related_department') == '체육']
    if not cs or not all('균형' in str(c['attrs'].get('classification')) and '인문예술' in _area(c['attrs'].get('area')) for c in cs): return user
    pts = sorted({_n(c['attrs'].get('credits') or 0) for c in cs}); more = {}
    if judged and _ok(judged):
        r = _rows(judged[0]); more['학생의 교양'] = '교양 학점 %s(기준 %s)%s' % (r['교양 학점']['학생'], r['교양 학점']['기준'], ', %s학점 모자람' % _n(r['교양 학점']['부족']) if r['교양 학점'].get('부족') else '')
        n = re.search(r'(하나|한|둘|두|셋|세|[1-5])\s*(?:개|과목)', q); n = n and (TF._NUMS.get(n[1]) or (int(n[1]) if n[1].isdigit() else None))
        if n:
            after = TF._again(kg, judged, [('균형교양-인문예술', float(pts[0]))] * n); a = _rows(after)['교양 학점']; more['체육 %d과목(1학점짜리로 보면)을 더 들으면' % n if len(pts) > 1 else '체육 %d과목을 더 들으면' % n] = '교양 학점 %s(%s)%s' % (a['학생'], '채움' if not a.get('부족') else '%s학점 모자람' % _n(a['부족']), '. 졸업학점은 %s' % _sum(after, '졸업학점'))
    return _say(user, '체육 과목이 균형교양으로 인정되는지', '인정됨 — 체육 과목 %d개는 모두 균형교양 인문예술 영역이고 %s학점임. 영역마다 1과목 이상이면 되고 3학점이 아니어도 인정되므로 체육 한 과목으로 인문예술 영역이 채워짐. 균형교양 12학점 이상과 나머지 세 영역은 따로 채워야 함' % (len(cs), '·'.join(pts)), '체육 과목으로 교양을 채울 수 있는지 묻는다', **more)
def _few_areas(kg, user, sel, said, judged):
    """'(한 영역에서 12학점 다 들어도 되나) 두과목씩 두영역은' — 네 영역이 모두 필요한데 충족한다고 답함."""
    q = said[-1]; m = re.search(r'(한|하나|두|둘|세|셋|[1-3])\s*(?:개\s*)?영역', q); ctx = ' '.join(said[-2:]) + str(sel.get('question_resolved'))
    if not m or judged or not re.search(r'균형\s*교양|균교', ctx) or re.search(r'면제|편입|부족|남|안\s*들었|동시|겹|나머지|다른|하나씩|한\s*과목씩\s*네', q) or len(_flat(q)) > 26 or not re.search(r'과목\s*씩|만|몰아|다\s*들|학점', q): return user
    n = {'한': 1, '하나': 1, '두': 2, '둘': 2, '세': 3, '셋': 3}.get(m[1]) or int(m[1])
    return _say(user, '균형교양을 %d개 영역에서만 들어도 되는지' % n, '안 됨 — 4개 영역(디지털커뮤니케이션, 인문예술, 사회와문화, 자연과학기술의이해)에서 영역마다 1과목 이상 들어야 해서 나머지 %d개 영역이 빔. 학점은 합해서 12학점 이상' % (4 - n), '%d개 영역에서만 들으면 균형교양 요건이 채워지는지 묻는다' % n)
def _old_on_new(kg, user, sel, said, judged):
    """'(25학번은 경과조치 없어요?) 26 기준으로 들으면 안되나' — 26을 학번으로 읽어 2026학번이라고 답함."""
    q = said[-1]; m = re.search(r'(?<!\d)(?:20)?([0-2]\d)\s*학번', said[-2]) if len(said) > 1 else None
    if judged or not m or not 2002 <= 2000 + int(m[1]) <= 2025 or not re.search(r'(?<!\d)(?:20)?26(?:년도?|학년도|교육과정)?\s*(?:교육\s*과정)?\s*기준', q) or re.search(r'학번|계산|몇|남', q) or not re.search(r'안\s*(?:되|돼)|되|돼|가능|해도', q): return user
    y = 2000 + int(m[1])
    return _say(user, '%d학번 학생이 2026 교육과정을 적용받을 수 있는지' % y, '안 됨 — 재학생은 2026 교육과정을 적용받을 수 없고 입학연도(%d) 교육과정을 적용받음(학사담당자 확인). 2026 교육과정의 대상은 2026학번과 2028년도에 3학년으로 전과·편입하는 학생' % y, '%d학번인데 2026 교육과정 기준으로 들어도 되는지 묻는다' % y)
_OTHER = re.compile(r'^(?:그럼|그러면|근데|반대로)?(?:나는|난|저는|전|내가|제가|저|나)?([가-힣]{2,8}?(?:학과|학부|과))(?:에서여는|에서하는|의)?(?:꺼|거|것|껀|건|전공과목|전공수업|전공|과목|수업)(?:을|를|도)?(?:들어도|듣는건|듣는거|들을수|수강해도|수강)\S{0,8}$')
def _other(said):
    """컴공 학생인 내가 다른 과 전공을 들어도 되는지 → (학과, 이어 물었는지)"""
    for k, t in enumerate(reversed(said[-2:])):
        m = _OTHER.match(_bare(t))
        if m and not re.search(r'컴공|컴퓨터|친구|선배|후배|부전공|복수|우리|다른|타과|타학', _bare(t)): return m[1], bool(k)
    return None, False
_AS_MAJOR = re.compile(r'^(?:그럼|그러면|근데)?(?:그거|그건|그것도|그게|그학점은|그학점도)?(?:은|는|도)?(전공|전선|교양|자유선택)(?:으로|학점으로|선택으로)?(?:도)?(?:쳐|인정|들어가|세|잡)\S{0,8}$')
def _other_dept(kg, user, sel, said, judged):
    """'(전자과 친구가 컴공 자료구조 들을 수 있냐는데) 나는 전자과꺼 들어도 되고?', '저 경영학과 전공 들어도 돼요?' — 다른 학과 학생의 질문으로 읽어 안내하지 않음."""
    d, later = _other(said)
    if not d: return user
    fact = '단일전공 학생이 다른 학과 전공과목을 이수하면 자유선택 과목으로 인정되고, 그 학점은 졸업 잔여학점(18학점)에 들어감'
    if later:
        m = _AS_MAJOR.match(_bare(said[-1]))
        if not m: return user
        return _say(user, '%s 전공과목이 %s으로 인정되는지' % (d, m[1]), ('인정됨 — ' if m[1] == '자유선택' else '%s으로는 인정되지 않음 — ' % m[1]) + fact, '앞에서 말한 %s 전공과목을 컴퓨터공학과 학생이 들었을 때를 묻는다' % d)
    return _say(user, '컴퓨터공학과 학생이 %s 전공과목을 들었을 때' % d, '들으면 자유선택 과목으로 인정됨 — %s. 전공 학점으로는 들어가지 않음' % fact, '컴퓨터공학과 학생인 내가 %s 과목을 들어도 되는지 묻는다' % d, 참고='%s에서 수강 인원·자격을 제한하는지는 자료에 없음' % d)
def _easy(kg, user, sel, said, judged):
    """'꿀교양 추천해주세요 > 시험 없는건요' — 난이도·시험 자료가 없는데 교양 200과목을 늘어놓음."""
    q = said[-1]
    if not sel.get('쉬운 과목'): return user
    return _say(user, '시험·과제·난이도로 과목을 고를 수 있는지', '자료에 없음 — 시험 유무, 과제, 난이도, 성적 주는 방식, 강의평은 자료에 없어 그 기준으로는 고를 수 없음. 대신 영역·학점·개설 학기로는 골라 줄 수 있음(예: 1학점 교양, 2학기에 여는 인문예술 과목)', '쉬운 과목이나 시험 없는 과목을 골라 달라고 한다')


def _other_years(kg, user, sel, said, judged):
    """'26학번말고 다른 학번 졸업요건도 알려줄수있어?' — 19쪽 경과조치 표에 2002~2024 교육과정의 학점이 있는데 근거가 없다고 함."""
    f = _bare(said[-1])
    if judged or len(f) > 34 or not re.search(r'(?:다른|이전|예전|옛날|전)학번|(?:26|2026)학번(?:말고|외에|이외|아닌)', f) or not re.search(r'졸업|요건|기준|학점', f) or not re.search(r'알려|있|돼|되|가능|뭐|몇|나와', f) or re.search(r'과목|대영|영어|심층|현장|적용|바꿔|선택할|졸업논문', f): return user
    rows = sorted({(int(m[1]), int(m[2]), m[3]) for n in kg.nodes.values() for m in [re.search(r'교육과정 적용년도 (\d{4})~(\d{4}) · (.*)$', str(n.get('name')))] if m and '전공선택' in m[3]}, reverse=True)
    if not rows: return user
    return _say(user, '2026학번이 아닌 학번의 학점 기준', '네, 19쪽 경과조치 표에 있는 것은 알려 줄 수 있음 — ' + ' / '.join('%d~%d 교육과정: %s' % (a, b, re.sub(r'(전공선택 \d+)\(\d+\)', r'\1', t).strip()) for a, b, t in rows), '2026학번이 아닌 다른 학번의 졸업 기준도 알려 줄 수 있는지 묻는다. 표의 학점을 구간마다 쓴다', 없는_것='2025 교육과정의 학점과 이전 학번의 총 졸업학점은 이 자료에 없음', 이어서='학번을 말하면 그 학번에 적용되는 학점과 해제된 이수 의무를 알려 줌')


def _transfer_major(kg, user, sel, said, judged):
    """'(편입생인데) 전선은?', '그러면 뭐를 필수로 하면 되는데?' — 교양 의무만 없는데 전공선택은 규정이 없다고 하거나 빼놓음."""
    f = _bare(said[-1]); near = ' '.join(said[-5:])
    if judged or '편입' not in near or re.search(r'전과생|신입생|재학생|26학번|2026학번', f) or len(f) > 30 or re.search(r'(?:20)?2[5-9]\s*년', near): return user
    if not (re.match(r'^(?:그럼|그러면|근데)?(?:편입생(?:은|도|이)?)?(?:전선|전공선택|전필|전공필수|전공)(?:은|는|도)?(?:요|들어야\S{0,6}|다들어야\S{0,8}|몇학점\S{0,8}|그대로\S{0,6})?$', f) or re.search(r'(?:뭐|무엇)\S{0,2}(?:필수|꼭|해야|들어야)|필수로\S{0,6}(?:뭐|하면|들)', f) and not re.search(r'교양|영어|과목이름|언제|몇학기', f)): return user
    return _say(user, '편입생이 이수해야 하는 것', '전공 요건은 그대로 이수해야 함 — 편입생에게 없는 것은 교양 이수 의무이고 전공을 줄여 주는 규정은 자료에 없음. 2028년도에 3학년으로 편입해 2026 교육과정을 적용받으면 전공 78학점(전공필수 9과목 21학점, 전공선택 57학점)과 졸업학점 130학점', '편입생이 전공을 포함해 무엇을 이수해야 하는지 묻는다', 다른_해에_편입하면='들어온 해의 그 학년 교육과정을 적용받는데, 그 학점은 자료에서 확인되지 않을 수 있음', 자료에_없는_것='이전 학교에서 들은 학점을 얼마나 인정받는지')
def _field_least(kg, user, sel, said, judged):
    """'현장학습 최소학점', '현장학습과목들 최소학점은 알수있는거아님?' — 이수 의무 학점으로만 읽어 근거가 없다고 함."""
    q = said[-1]
    if judged or not re.search(r'현장\s*(?:학습|실습)', q) or not re.search(r'최소\s*학점|최소\S{0,3}\s*몇\s*학점|제일\s*(?:적은|작은)\s*학점', q) or re.search(r'\d{2}\s*학번|교육과정|해제|의무', ' '.join(said[-2:])): return user
    cs = [c for c in kg.courses.values() if '현장실습' in c['name'] and c['attrs'].get('credits')]
    if not cs: return user
    by = {}
    for c in cs: by.setdefault(float(c['attrs']['credits']), []).append(c['name'])
    low = min(by); return _say(user, '현장실습 과목의 최소 학점', '가장 적은 것은 %s학점(%s). 꼭 이수해야 하는 최소 학점은 없음 — 현장실습은 전공선택이라 안 들어도 됨' % (_n(low), ', '.join(by[low])), '현장실습(현장학습) 과목의 최소 학점을 묻는다', 과목별_학점=' / '.join('%s학점: %s' % (_n(k), ', '.join(v)) for k, v in sorted(by.items())))


def _two_said(kg, user, sel, said, judged):
    """'전공 60 교양 34 들었는데 전공만 더 들으면 졸업돼? > 몇 학점 더 들어야 되는데' — 전공 기준까지 18학점만 말하고 졸업까지 36학점은 말하지 않음."""
    from .student_conditions import need_of
    q = said[-1]; text = ' '.join(said[-4:]); f = _bare(q)
    if judged or not kg.by_role('credit_cap') or re.search(r'학번|복수|부전공|편입|전과|자유\s*선택|자선|잔여|전필|전선|전공\s*(?:필수|선택)|기초|균형|균교|남[았은]|친구|선배', text): return user
    got = _spoken(said); only = re.search(r'전공만\s*(?:더\s*)?(?:들으면|듣고|채우면)', q) and re.search(r'졸업|되|돼|끝', q)
    ask = only or re.match(r'^(?:그럼|그러면|근데|총)*(?:몇학점|얼마나|얼마)(?:을|를)?(?:더)(?:들어야|들으면|필요|채워야|이수)\S{0,8}$', f)
    if set(got) != {'전공', '교양'} or not ask or not re.search(r'들었|이수|채웠|땄|했', text): return user
    need = {k: float(v) for k, v in need_of(kg).items() if v is not None}; cap = float(kg.nodes[kg.by_role('credit_cap')]['attrs']['value']); total = need['교양'] + need['전공'] + need['자유선택']
    ge, mj = got['교양'], got['전공']; a, b = max(0, need['교양'] - ge), max(0, need['전공'] - mj); left = max(0, total - mj - min(ge, cap)); want = max(left, a + b)
    if not want: return user
    parts = [x for x in ('전공 %s학점' % _n(b) if b else '', '교양 %s학점' % _n(a) if a else '') if x]; rest = want - a - b
    how = '. 그 가운데 꼭 채울 것은 %s' % ', '.join(parts) if parts else ''
    if rest: how += ('이고, ' if parts else '. ') + '나머지 %s학점은 자유선택이나 전공을 더 들어 채움(교양은 42학점까지)' % _n(rest)
    sel['넘긴 학점으로 셈'] = True; add = '전공 %s + 교양 %s = %s학점' % (_n(mj), _n(ge), _n(mj + min(ge, cap)))
    if only: return _say(user, '전공만 더 들어 졸업학점을 채울 수 있는지', ('안 됨 — 교양이 %s학점 모자라 교양도 들어야 함. ' % _n(a) if a else '학점으로는 됨 — 전공을 %s학점 더 들으면 졸업학점 %s학점이 채워짐. ' % (_n(want), _n(total))) + '지금 %s이고 %s학점이 더 필요함%s' % (add, _n(want), '. 전공 기준(78학점)만 채우는 %s학점으로는 모자람' % _n(b) if not a and b and want > b else ''), '전공만 더 들으면 되는지 묻는다', 따로_확인할_것='전공필수 9과목, 기초교양 영역별 과목, 균형교양 4개 영역을 모두 이수했는지')
    return _say(user, '말한 학점에서 졸업까지 더 들어야 하는 학점', '%s학점 — 지금 %s, 졸업학점 %s학점%s' % (_n(want), add, _n(total), how), '졸업까지 몇 학점을 더 들어야 하는지 묻는다', 따로_확인할_것='전공필수 9과목, 기초교양 영역별 과목, 균형교양 4개 영역을 모두 이수했는지')
def _to_add(kg, said, judged):
    """앞 질문에서 채우려고 말한 과목(이름 또는 '체육 두 개') → [(이수구분, 학점, 이름)]"""
    for t in reversed(said[:-1][-2:]):
        if not re.search(r'채[워우]|때[워우]|메[꾸우꿔워]|들으면|넣으면', t): continue
        cs = [c for c in GX._courses_in(kg, t + ' ') if not any(str(x.get('과목명')) == c['name'] for x in judged[1])] or [c for c in kg.courses.values() if len(c['name']) == 2 and c['attrs'].get('related_department') == '체육' and c['name'] in t]
        cs += [c for c in kg.courses.values() if c not in cs and len(c['name']) == 2 and c['attrs'].get('related_department') == '체육' and c['name'] in t]
        if cs: return [(str(c['attrs'].get('classification')) + ('-' + re.sub(r'^\d+\.?', '', str(c['attrs'].get('area'))) if c['attrs'].get('area') else ''), float(c['attrs'].get('credits') or 0), c['name']) for c in cs]
        n = re.search(r'(하나|한|둘|두|셋|세|[1-5])\s*(?:개|과목)', t)
        if _SPORT.search(t) and n: return [('균형교양-인문예술', 1.0, '체육')] * (TF._NUMS.get(n[1]) or int(n[1]))
        return []
    return []
_LEFT_ALL = re.compile(r'^(?:그럼|그러면|근데)?(?:이제)?(?:졸업까지|졸업하려면|총|전체)?(?:남는|남은)?(?:건|거는|것은|거|학점은|학점이)?(?:이제)?(?:몇학점|얼마나|얼마)(?:이나)?(?:더)?(?:남|이야|이에요|인데|들어야|필요|돼|야)\S{0,6}$')
def _left_after(kg, user, sel, said, judged):
    """'(교양 2학점 남은거 축구 요가로 채워도 돼?) 그럼 졸업까지 몇학점 남아?' — 앞의 두 과목을 셈에 넣었다면서 17학점이라고 함."""
    if len(said) < 2 or not _ok(judged) or not _LEFT_ALL.match(_bare(said[-1])): return user
    adds = _to_add(kg, said, judged)
    if not adds: return user
    now = TF._again(kg, judged); then = TF._again(kg, judged, [(a, b) for a, b, _c in adds]); a, b = float(TF._total(now).get('부족') or 0), float(TF._total(then).get('부족') or 0)
    if then.get('결론') == '판정하지 않음': return user
    names = list(dict.fromkeys(c for _a, _b, c in adds)); what = ', '.join(names) if len(names) == len(adds) else '%s %d과목' % (names[0], len(adds))
    if then.get('넘긴 학점으로 채운 잔여학점'): sel['넘긴 학점으로 셈'] = True
    return _say(user, '앞에서 말한 %s까지 들은 뒤 졸업까지 남는 학점' % what, '%s학점 — 지금 %s학점이 남았고 %s(%s학점)을 들으면 %s학점이 남음' % (_n(b), _n(a), what, _n(sum(x[1] for x in adds)), _n(b)), '앞 질문의 과목을 들었다고 볼 때 졸업까지 남는 학점을 묻는다', 그때_남는_것=', '.join(TF._lacks(then)))
def _fits(kg, user, sel, said, judged):
    """'(졸업까지 17학점) 마지막 학기에 다 들을 수 있는 양이야?' — 배분 계획표의 그 학기 학점을 신청 한도로 여겨 안 된다고 함."""
    q = said[-1]; f = _bare(q)
    if not _ok(judged) or not re.search(r'(?:마지막|한|다음|이번|1)학기(?:에|안에|만에|로)?(?:\S{0,6})?다(?:들을수|채울수|끝낼수|듣는게|들어도)', f) or re.search(r'교양|전공|전필|전선', q) or GX._courses_in(kg, q): return user
    left = float(TF._total(judged[0]).get('부족') or 0); adds = sum(x[1] for x in (_to_add(kg, said, judged) or (_to_add(kg, said[:-1], judged) if len(said) > 2 else []))); plan = TF._plan(kg)
    if not left or not plan: return user
    top = max(plan.values()); m = _rows(judged[0]).get('전공필수 과목') or {}
    return _say(user, '졸업까지 남은 학점을 한 학기에 다 들을 수 있는지', '자료로는 정할 수 없음 — 한 학기에 신청할 수 있는 최대 학점이 자료에 없음. 남은 학점은 %s학점%s이고, 16쪽 배분 계획에서 가장 많은 학기가 %s학점이라 %s' % (_n(left), '(앞에서 말한 과목 %s학점 포함)' % _n(adds) if adds else '', _n(top), '그보다 많지는 않음' if left <= top else '그보다 많음'), '남은 학점이 한 학기에 들을 수 있는 양인지 묻는다', **{'그 학기에 열려야 하는 남은 전공필수': ', '.join(map(str, m.get('빠진 과목') or [])), '참고': '배분 계획은 계획표이고 신청 한도가 아님'})


def _both_eng(kg, user, sel, said, judged):
    """'대영 둘다 들었는데' — 대학영어Ⅰ·Ⅱ를 모두 이수했다는 말에 하나는 택1, 하나는 교양을 더 들은 것이라고 답하지 않고 졸업 판정만 되풀이함."""
    if not re.match(r'^(?:나는|난|저는|나|저)?(?:대영|대학영어)(?:1,?2|ⅠⅡ|Ⅰ,Ⅱ|1이랑2|12)?(?:은|는|을|를)?(?:둘다|둘모두|두개다|두과목다|모두|다)(?:들었|이수했|했)(?:는데|어|음|어요|는데요|는데어떻게돼|는데괜찮아|는데괜찮나|는데상관없어|는데상관없나)\S{0,3}$', _bare(said[-1])): return user
    if judged and sum('대학영어' in str(c.get('과목명')) and _grade(c) not in ('F', 'W', 'NP', '') for c in judged[1]) < 2: return user
    return _say(user, '대학영어Ⅰ·Ⅱ를 둘 다 이수했을 때 둘 다 인정되는지', '둘 다 학점으로 인정됨 — 한 과목(2학점)은 글로벌의사소통(택1)을 채우고, 나머지 한 과목(2학점)은 교양을 더 들은 것이 되어 교양 잔여학점(13학점)에 들어감', '대학영어 두 과목을 모두 들은 것이 어떻게 셈해지는지 묻는다')
_TERM_WHAT = re.compile(r'^(?:그럼|그러면|근데)?(?:다음)?([12])학기(?:에는|에|엔|는|때는|땐)(?:그럼|그러면)?(?:뭐|무엇|뭘|머|무슨과목|뭐뭐)(?:를|을)?(?:들어|들으면|들을|듣지|들음)\S{0,8}$')
def _term_what(kg, user, sel, said, judged):
    """'(남은 전필이 다 2학기꺼야?) 1학기엔 그럼 뭐들어' — 1학기에 열리는 남은 전공필수만 말하고, 모자란 전공선택을 채울 과목을 말하지 않음."""
    m = _TERM_WHAT.match(_bare(said[-1]))
    if not m or not _ok(judged) or len(said) < 2 or not re.search(r'전필|전공|전선', ' '.join(said[-4:-1])) or re.search(r'영역|균교|균형|인문|사회와|자연', said[-2]): return user
    t = m[1]; rows = _rows(judged[0]); have = {str(c.get('과목명')) for c in judged[1] if _grade(c) not in ('F', 'W', 'NP')}
    gone = {re.sub(r'\([^()]*\)$', '', str(x)) for x in (rows.get('전공필수 과목') or {}).get('빠진 과목') or []}
    here = lambda c: t in str(c['attrs'].get('term')).split(',')
    must = [c['name'] for c in kg.courses.values() if c['name'] in gone and here(c)]
    lack = float((rows.get('전공선택 학점') or {}).get('부족') or 0); ge = float((rows.get('교양 학점') or {}).get('부족') or 0)
    pick = sorted((c for c in kg.courses.values() if c['attrs'].get('classification') == '전공선택' and here(c) and c['name'] not in have and '현장실습' not in c['name']), key=lambda c: str(c['attrs'].get('year')))
    text = '남은 전공필수 가운데 %s학기에 열리는 것은 %s' % (t, ', '.join(must) or '없음')
    if lack and pick: text += '. 전공선택이 %s학점 모자라므로 %s학기에 열리는 전공선택에서 고르면 됨 — %s' % (_n(lack), t, ', '.join('%s(%s학년)' % (c['name'], c['attrs'].get('year')) for c in pick))
    elif not lack: text += '. 전공선택 기준은 이미 채움'
    if ge: text += '. 교양도 %s학점 모자람' % _n(ge)
    return _say({k: v for k, v in user.items() if k != '학생의 학기'}, '%s학기에 들을 수 있는 남은 과목' % t, text, '%s학기에 무엇을 들으면 되는지 묻는다' % t)
def _named(kg, text):
    """글에 나온 과목 — 온 이름과, 한 과목으로만 이어지는 줄임말('운체', '데통')."""
    from . import confirm as C
    out = list(GX._courses_in(kg, text)); seen = _flat(' '.join(c['name'] for c in out))
    for w in re.findall(r'[가-힣A-Za-z0-9]{2,14}', str(text)):
        w = re.sub(r'(?:이랑|랑|하고|과|와|은|는|을|를|도|만)$', '', w)
        if len(w) < 2 or w in seen: continue
        hit = next((h for f in C._forms(w) for k in [C._key(f)] for h in [sorted(C.index(kg).key.get(k) or []) or C.shortened(C.index(kg), k)] if h), [])
        cs = {kg.courses[i]['name']: kg.courses[i] for i in hit if i in kg.courses}
        if len(cs) == 1 and next(iter(cs)) not in [c['name'] for c in out]: out += cs.values()
    return out
_SOME_OF = re.compile(r'^(?:그럼|그러면|근데)?(?:그중에서?|거기서|그중)(하나|한|둘|두|셋|세|넷|네|[1-5])(?:개|과목)?(?:만)?(?:더)?(?:들으면|이수하면|채우면)(?:전공)?(?:은|는)?(?:다)?(?:되|돼|끝|어때|어떻게|채워|되나)?\S{0,4}$')
def _some_major(kg, user, sel, said, judged):
    """'(운체랑 데통 들으면 전공 끝나? > 뭐 더 들어야 > 4학년 1학기꺼로 골라줘) 그 중에 세개 들으면?' — 앞에서 듣는다고 한 과목을 빼고 셈함."""
    m = None if re.search(r'전선|전공선택|전필', said[-1]) else _SOME_OF.match(_bare(said[-1])); near = said[-6:-1]
    if not m or not _ok(judged) or len(said) < 2 or not re.search(r'전공|전선|전필', ' '.join(near)) or re.search(r'교양|균교|영역|인문|사회와|자유선택', ' '.join(near)): return user
    n = TF._NUMS.get(m[1]) or int(m[1]); done = {str(c.get('과목명')) for c in judged[1] if _grade(c) not in ('F', 'W', 'NP')}; old = []
    for t in near:
        if re.search(r'들으면|이수하면|채우면|듣고', t): old += [c for c in _named(kg, t) if c['name'] not in done and c not in old and '전공' in str(c['attrs'].get('classification'))]
    pick = [('전공선택', 3.0)] * n; carry = [(str(c['attrs'].get('classification')), float(c['attrs'].get('credits') or 0)) for c in old]
    only, both = TF._again(kg, judged, pick), TF._again(kg, judged, pick + carry) if carry else None; val = lambda r: _rows(r).get('전공 학점') or {}
    if only.get('결론') == '판정하지 않음' or not val(only): return user
    def tell(r):
        v = val(r); left = float(v.get('부족') or 0); more = float((_rows(r).get('전공선택 학점') or {}).get('부족') or 0)
        return '전공 %s — %s' % (v.get('학생'), '78학점을 채움' if not left else '%s학점 모자람' % _n(left)) + (', 전공선택도 %s학점 모자람' % _n(more) if more else '')
    names = ', '.join(c['name'] for c in old); have = {re.sub(r'\([^()]*\)$', '', str(x)) for x in (_rows(judged[0]).get('전공필수 과목') or {}).get('빠진 과목') or []} - {c['name'] for c in old}
    text = '앞에서 말한 %s까지 들으면 %s. 그 %d과목만 들으면 %s' % (names, tell(both), n, tell(only)) if both else tell(only)
    return _say(user, '3학점 전공선택 %d과목을 들었을 때의 전공 학점' % n, text, '앞에서 고른 전공선택 가운데 %d과목을 들으면 전공이 채워지는지 묻는다' % n, 그래도_남는_전공필수=', '.join(sorted(have)) or None)


_CREDIT_Q = re.compile(r'([1-6])\s*학점\s*(?:짜리|과목)')
_CREDIT_ASK = re.compile(r'(?:뭐|무엇|뭘|머|어떤|무슨|목록|알려|추천|있[어나는음]|종류|만\s*(?:요|ㄱㄱ|보여))')
def _credit_list(kg, user, sel, said, judged):
    """'(꿀교양 추천 > 시험 없는건요) 1학점짜리는 뭐있어요 > 그중에 디지털커뮤니케이션 영역은' — 교양 200과목을 받아 세다가 개수가 틀려 답이 막히고, 이어 물으면 학점 조건을 잊음."""
    q = said[-1]; areas = {_area(re.sub(r'^\d+\.?', '', str(c['attrs'].get('area')))): str(c['attrs'].get('area')) for c in kg.courses.values() if '균형' in str(c['attrs'].get('classification')) and c['attrs'].get('area')}
    hit = lambda t: [k for k in areas if k in _area(t)]
    m = _CREDIT_Q.search(q); base = q
    if not m and len(said) > 1 and re.match(r'^(?:그중에서?|그중|거기서)', _bare(q)) and (hit(q) or re.search(r'[12]\s*학기', q)) and not re.search(r'전공|전필|전선|졸업', q):
        m = _CREDIT_Q.search(said[-2]); base = said[-2]
        if not m or not _CREDIT_ASK.search(base): return user
    if not m or not _CREDIT_ASK.search(base) or len(_CREDIT_Q.findall(base)) != 1 or re.search(r'들으면|들었|들은|내가|내\s|제가|나는|나\s|채[우워]|인정|졸업|하면|부족|모자|남|해도|들어도|하나만|쳐|돼|되나|되|체육|운동|실습|몇\s*(?:개|과목)|왜|이상|이하|말고|빼고|[~\-]', base + ' ' + q): return user
    near = ' '.join(said[-3:]); ge = hit(q) or re.search(r'교양|균교|기교', base) or not re.search(r'전공|전선|전필', base) and re.search(r'교양|균교|기교', near); mj = re.search(r'전공|전선|전필', base) or not ge and re.search(r'전공|전선|전필', near)
    if bool(ge) == bool(mj) or re.search(r'기초|확대|최소|심화', base + q): return user
    n = float(m[1]); at = hit(q) or hit(base); term = re.search(r'([12])\s*학기', q) or re.search(r'([12])\s*학기', base)
    if len(at) > 1: return user
    only = term and re.search(r'[12]\s*학기\s*(?:에|에서)?\s*만', q + ' ' + base)
    ok = lambda c: float(c['attrs'].get('credits') or 0) == n and (('교양' in str(c['attrs'].get('classification'))) if ge else ('전필' in base and c['attrs'].get('classification') == '전공필수' or '전선' in base and c['attrs'].get('classification') == '전공선택' or not re.search('전필|전선', base) and '전공' in str(c['attrs'].get('classification')))) and (not at or _area(re.sub(r'^\d+\.?', '', str(c['attrs'].get('area')))) == at[0]) and (not term or (str(c['attrs'].get('term')) == term[1] if only else term[1] in str(c['attrs'].get('term')).split(',')))
    cs = [c for c in kg.courses.values() if ok(c)]
    if len(cs) > 45: return user
    what = '%s학점 %s 과목%s%s' % (_n(n), '교양' if ge else '전공', '(%s 영역)' % at[0] if at else '', ', %s학기%s' % (term[1], '에만 열림' if only else '') if term else '')
    if not ge or at: return _list_row(kg, user, what, cs, '%s학점짜리 과목이 무엇인지 묻는다' % _n(n))
    say = lambda c: '%s(%s)' % (c['name'], {'1': '1학기', '2': '2학기', '1,2': '1·2학기'}.get(str(c['attrs'].get('term')), str(c['attrs'].get('term')))); by = {}
    for c in cs: by.setdefault(' '.join(x for x in (str(c['attrs'].get('classification')), re.sub(r'^\d+\.?', '', str(c['attrs'].get('area') or ''))) if x), []).append(say(c))
    return _say(user, what, '모두 %d과목' % len(cs) if cs else '없음', '%s학점짜리 교양이 무엇인지 묻는다. 구분마다 과목 이름을 모두 쓴다' % _n(n), 구분별_과목={'%s(%d과목)' % (k, len(v)): v for k, v in by.items()})
def _season(kg, user, sel, said, judged):
    """'계절학기 학점도 졸업에 들어가?' — 편성표에 계절학기 과목의 이수구분과 학점이 있는데 규정이 없다고만 함."""
    q = said[-1]
    if not re.search(r'계절\s*(?:학기)?|여름\s*학기|겨울\s*학기', q) or not re.search(r'졸업|인정|들어가|쳐|포함', q) or re.search(r'최대|몇\s*학점까지|채우면|채울|현장|\d\s*학점|타\s*(?:대|학교)|다른\s*(?:대|학교)', q) or GX._courses_in(kg, q): return user
    cs = [c for c in kg.courses.values() if re.search(r'하계|동계', str(c['attrs'].get('term'))) and float(c['attrs'].get('credits') or 0)]
    if not cs: return user
    return _say(user, '계절학기에 들은 학점이 졸업학점에 들어가는지', '들어감 — 편성표에 계절학기(하계·동계)로 편성된 과목도 이수구분과 학점이 정해져 있고, 계절학기 학점을 졸업학점에서 빼는 규정은 자료에 없음', '계절학기 학점도 졸업학점으로 세는지 묻는다', 계절학기_편성_예=', '.join('%s(%s %s학점)' % (c['name'], c['attrs'].get('classification'), _n(c['attrs'].get('credits'))) for c in cs[:4]), 자료에_없는_것='계절학기에 신청할 수 있는 최대 학점')
def _failed_must(kg, user, sel, said, judged):
    """'f 맞은 전필은 어떻게 해요' — 재수강할 수 있다고만 하고, 다시 들어야 한다는 말이 없음."""
    q = said[-1]
    if judged or not re.search(r'(?<![A-Za-z])[Ff](?![A-Za-z])|에프', q) or not re.search(r'전필|전공\s*필수', q) or not re.search(r'어떻게|어떡|다시|재수강|해야', q) or re.search(r'학번|평점|성적은', q): return user
    return _say(user, 'F를 받은 전공필수 과목을 어떻게 해야 하는지', '다시 이수해야 함 — 전공필수 9과목은 모두 이수해야 졸업할 수 있고 다른 과목으로 대체할 수 없음. 재수강할 수 있고, 재수강하면 전에 들은 기록은 지워져 학점이 두 번 셈해지지 않음', 'F를 받은 전공필수를 어떻게 해야 하는지 묻는다', 자료에_없는_것='재수강한 과목의 성적 상한')


ROWS = (_credit_list, _season, _failed_must, _both_eng, _term_what, _some_major, _two_said, _left_after, _fits, _transfer_major, _field_least, _other_years, _fail_now, _per_term, _pass_kind, _must_names, _next_must, _no_year, _only_ge, _area_after, _opens, _worry, _worst, _ai_field, _sport_ge, _few_areas, _old_on_new, _other_dept, _easy, _transfer, _cohort_elect, _cohort_basic, _add_up, _plan_more, _exam, _practice, _give_info, _rest_two, _short, _here_more, _twice, _other_areas, _sports, _from_before, _goal, _cap_both, _same_rule, _paren_curr, _limited_more, _sure)
def _write(kg, user, sel, said, judged=None):
    said = [str(x) for x in said or ['']]
    if sel.get('route') in ('GUARD', 'SERVICE', 'OUT_OF_SCOPE') or not isinstance(user, dict): return user
    for f in ROWS:
        new = f(kg, user, sel, said, judged)
        if new is not user: sel['고침'] = f.__name__; return new
    return _field_line(kg, _some(user, sel, said), sel, said)


# ── 고르기 해석 뒤 ──
def _pick(kg, sel, q, said, answers, transcript):
    q = str(q or ''); route = sel.get('route'); said = [str(x) for x in said or [q]]; prev = said[-2] if len(said) > 1 else ''; f = _bare(q)
    if route in ('GUARD', 'SERVICE'): return
    if (kg.curriculum or {}).get('학과') != RF.USUAL_DEPT: return
    if route == 'CLARIFY' and _ai_short(said): sel['route'] = route = 'LOOKUP'
    # '(연계전공 하고있는데 전공 총 몇 학점?) 그럼 교양은? 교양은 다 똑같지않나'
    if prev and route != 'OUT_OF_SCOPE' and re.search(r'(?:부|복수|연계|융합)\s*전공\s*(?:을|를)?\s*(?:하고\s*있|하는\s*중|하는데|중인데|신청했|합니다|해요)|(?:부|복수|연계|융합)\s*전공생(?:인데|이에요|입니다)', prev) and re.match(r'(?:그럼|그러면|그리고)?(?:기초|균형)?(?:교양|전공|전필|전선|졸업)', f) and not re.search(r'단일|컴공|안\s*하|취소|포기|말고', q) and len(f) <= 24:
        kind = _flat(re.search(r'(?:부|복수|연계|융합)\s*전공', prev)[0])
        sel.update(route='OUT_OF_SCOPE', nodes=[], cypher=None, list_courses=False, course_list_scope='해당없음', question_resolved='%s을 하는 학생에게 적용되는 %s 기준을 묻는다. 이 챗봇은 컴퓨터공학과 단일전공 기준만 안내한다' % (kind, '교양' if '교양' in f else '졸업' if '졸업' in f else '전공')); return
    d, later = _other(said)
    if d and (not later or _AS_MAJOR.match(f)): sel.update(route='LOOKUP', nodes=['RU.FREE_ELECTIVE'] if 'RU.FREE_ELECTIVE' in kg.nodes else sel.get('nodes'), cypher=None); return
    if route == 'OUT_OF_SCOPE': return
    if sel.get('list_courses') and re.search(r'꿀\s*(?:교양|강|과목|수업)|(?:시험|과제|팀플|발표)\s*(?:이|가)?\s*(?:없|안\s*보|적)|학점\s*잘\s*(?:주|나오)|널널', q) and re.search(r'추천|뭐|있|알려|없는\s*(?:건|거|과목)|골라', q) and sel.get('course_list_scope', sel.get('list_courses')) not in (False, None, '해당없음') and len(f) <= 24:
        sel['쉬운 과목'] = True; sel.update(route='LOOKUP', list_courses=False, course_list_scope='해당없음'); return
    if _SPORT.search(q) and not re.search(r'학수번호|표기|교과목\s*번호|[「『"“‘\']', q) and not any(_SPORT.search(c['name']) and _flat(c['name']) in _flat(q) for c in kg.courses.values()) and re.search(r'교양|균교|인문예술|과목|수업', q) and re.search(r'있|뭐|무슨|어떤|알려|추천|목록|골라', q) and not re.search(r'전공|졸업|채|인정|해도|되|돼|동아리', q) and not (transcript and re.search(r'내가|제가|들었|들은', q)):
        t = _TERM.search(q); k = re.search(r'([123])\s*학점\s*(?:짜리|인|과목|으로)', q); sel['체육 과목'] = [i for i, c in kg.courses.items() if c['attrs'].get('related_department') == '체육' and (not t or t[1] in str(c['attrs'].get('term')).split(',')) and (not k or float(c['attrs'].get('credits') or 0) == float(k[1]))]; sel['route'] = 'LOOKUP'; return
    if _CODING.search(q) and re.search(r'과목|수업|강의', q) and re.search(r'추천|뭐|무슨|어떤|알려|있|목록', q) and not re.search(r'그\s*중|거기|교양|균교|현장|캡스톤|이론|시간|[「『"“]', q) and not any(_flat(c['name']) in _flat(q) for c in kg.courses.values() if len(c['name']) > 3):
        t, y = _TERM.search(q), re.search(r'([1-4])\s*학년', q); sel['실기 과목'] = [i for i, c in kg.courses.items() if str(c['attrs'].get('classification')).startswith('전공') and _hours(c) > 0 and (not t or t[1] in str(c['attrs'].get('term')).split(',')) and (not y or y[1] == str(c['attrs'].get('year')))]
        if sel['실기 과목']: sel['route'] = 'LOOKUP'; return
        sel.pop('실기 과목')
    # 앞에서 과목 하나를 물은 뒤 줄임말만 말함: '(객프 2학기에도 열리나) 오소는?' — 앞 과목을 다시 답함
    from .short_names import more_suggestions
    if prev and len(f) <= 6 and not transcript:
        hit = {re.sub(r'\s*\([^()]*\)$', '', x) for v in more_suggestions(re.sub(r'[?？.!~]', '', q), kg, {}).values() for x in v}; text = str(sel.get('question_resolved')) + str(sel.get('cypher'))
        old = [c for c in kg.courses.values() if c['name'] in str(sel.get('question_resolved'))]; old = [c for c in old if not any(c is not d and c['name'] in d['name'] for d in old)]
        if len(hit) == 1 and next(iter(hit)) not in text and len(old) == 1:
            new = next(c for c in kg.courses.values() if c['name'] == next(iter(hit))); swap = lambda v: v.replace(old[0]['name'], new['name']).replace(str(old[0]['attrs'].get('code')), str(new['attrs'].get('code'))) if isinstance(v, str) else v
            for k in ('question_resolved', 'cypher', 'cypher_meaning'): sel[k] = swap(sel.get(k))
            sel['courses'] = [new['id'] if x == old[0]['id'] else x for x in sel.get('courses') or []]; sel['mentions'] = [new['name']]; sel['줄임말을 바로잡음'] = new['name']
    # 앞 답의 과목 목록에서 학년으로 거르기: '(코딩 많이 하는 과목?) 3학년거는?'
    m = re.match(r'^(?:그럼|그러면|근데|그중에서|그중에|그중)*([1-4])학년(?:거|것|꺼|건|껀|과목)(?:은|는|만)?(?:뭐\S{0,4}|요)?$', f)
    if m and answers and not re.search(r'학년', prev) and not transcript:
        t = _flat(answers[-1]); got = [i for i, c in kg.courses.items() if len(_flat(c['name'])) >= 3 and _flat(c['name']) in t]; got = [i for i in got if not any(j != i and _flat(kg.courses[i]['name']) in _flat(kg.courses[j]['name']) for j in got)]
        keep = [i for i in got if str(kg.courses[i]['attrs'].get('year')) == m[1]]
        if len(got) >= 3 and keep and len({str(kg.courses[i]['attrs'].get('year')) for i in got}) > 1: sel['앞 목록에서'] = {'조건': '%s학년 과목' % m[1], '과목': keep}; sel['route'] = 'LOOKUP'; return
    # 앞 답의 과목 목록에서 학기로 거르기: '2학기에만 열리는건 뭐임'
    m = re.match(r'^(?:그럼|그러면|근데|그중에서|그중에|그중|거기서|거기)*([12])학기(에만|만|에)?(?:열리는|여는|개설되는|하는|있는)(?:거|건|것|과목)\S{0,8}$', f)
    if m and prev and answers and not re.search(r'전공|교양|전필|전선|학년|영역', q):
        t = _flat(answers[-1]); got = [i for i, c in kg.courses.items() if len(_flat(c['name'])) >= 2 and _flat(c['name']) in t]; got = [i for i in got if not any(j != i and _flat(kg.courses[i]['name']) in _flat(kg.courses[j]['name']) for j in got)]
        if len(got) >= 3:
            only = m[2] in ('에만', '만'); keep = [i for i in got if (str(kg.courses[i]['attrs'].get('term')) == m[1] if only else m[1] in str(kg.courses[i]['attrs'].get('term')).split(','))]
            sel['앞 목록에서'] = {'조건': '%s학기에%s 열리는 과목' % (m[1], '만' if only else ''), '과목': keep}; sel['route'] = 'LOOKUP'


USUAL = {'택1 둘': '더 들은 대학영어 학점을 교양 잔여학점으로 세는 것은 일반적인 기준이고 교육과정 자료에 직접 적혀 있지 않으니 학과에 확인하세요.'}
def note(answer, sel, user):
    """택1 영역의 과목을 둘 다 들었을 때의 셈이 답에 들어가면 학과에 확인하라는 말을 붙인다(12-29 사용자)."""
    if answer and sel.get('계열을 보통으로 봄') and re.search(r'이공\s*계열', answer) and re.search(r'컴퓨터공학과|컴공', answer) and not re.search(r'(?:학과|학사\s*담당자)\S{0,4}\s*(?:\S+\s*)?(?:확인|문의)', answer): return answer.rstrip() + '\n\n' + RF.USUAL['계열']
    if not answer or not re.search(r'둘 다 이수했을 때 둘 다 인정|1과목만 고르는 영역의 과목을 둘 이상', str((user or {}).get('계산'))) or not re.search(r'잔여|둘 다[^.]{0,12}인정|모두 학점으로 인정', answer): return answer
    if re.search(r'(?:학과|학사\s*담당자)\S{0,4}\s*(?:\S+\s*)?(?:확인|문의)', answer): return answer
    return answer.rstrip() + '\n\n' + USUAL['택1 둘']


def _safe(f):
    import copy, functools, os
    @functools.wraps(f)
    def run(*a, **k):
        if os.environ.get('PV2_STRICT'): return f(*a, **k)
        at = 2 if f is _write else 1; sel = a[at]; before = copy.deepcopy(sel)
        try: return f(*a, **k)
        except Exception as error:
            sel.clear(); sel.update(before); sel['stu_fix 오류'] = '%s: %s' % (type(error).__name__, str(error)[:120])
            return a[1] if f is _write else None
    return run


write, pick = _safe(_write), _safe(_pick)
