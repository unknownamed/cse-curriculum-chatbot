"""[12-25 F149·F150] 과목 목록을 물은 성적표 질문에 프로그램이 만들어 '물은 항목'에 더하는 두 목록. 모델 없음, 과목·요건 이름을 손으로 적지 않음.
  이수 과목 전체   고른 요건·과목이 없이 들은 과목 목록을 물었을 때 성적표를 학기 순서로 묶은 것
                   (값표는 이수구분으로 묶여 있어, 모델이 55행을 학기로 다시 묶다 한두 과목을 다른 학기에 적었다)
  이수하지 않은 과목   고른 요건의 편성표 과목에서 이수한 것을 뺀 나머지와 그 수
                   (값표에 없어 '목록이 자료에 없다'고 답하거나, 전공선택 34에서 이수한 전공 30을 빼 '미이수 4'라고 셌다)
판정하지 않는 학생(다른 학번·학과)에게는 자료 연도의 편성표와 견준 목록을 주지 않는다."""
import re

from . import grad_compute as C
from . import grad_focus as GF
from . import grad_judge as G
from . import grad_record as GR
from . import grad_sums as GSU
from . import said_credits as SD

TAKEN = '이수 과목 전체(성적표를 학기 순서로 묶음 — 과목명 | 학수번호 | 이수구분 | 학점 | 성적)'
LEFT, COUNT = '이수하지 않은 과목(편성표에서 이수한 과목을 뺀 나머지 — 꼭 들어야 한다는 뜻은 아님)', '편성표 과목 수'
MUST = '이수하지 않은 과목(편성표에서 이수한 과목을 뺀 나머지)'   # 묶음이 모두 전공필수일 때
NOT_LEFT = '이수하지 않은 과목'   # 판정하지 않는 학생
TOKENS = 1536   # 들은 과목 전체를 옮겨 쓰다 시간(40초)·길이에 걸리는 일(28과목 40초 넘음, 55과목 2,048토큰 넘음)이 있어 이 길이에서 멈추고 프로그램이 만든 같은 목록을 보여 줌
LONG = 15   # 안 들은 과목이 이만큼 되면 앞 칸에는 목록을 옮기지 않음
SMALL, NAMES_ONLY = 45, 70   # 이보다 큰 묶음(교양 영역 등)은 이수하지 않은 과목을 물은 때만 / 이보다 길면 이름만
_TERM = {'1': 0, '하계': 1, '2': 2, '동계': 3}
_LISTED = re.compile(r'과목(?:들)?\s*(?:의\s*)?(?:목록|이름|명|리스트)|(?:모든|전체)\s*과목|과목(?:들)?을\s*(?:\S+\s+){0,2}(?:정리|나열)')
_NOW = re.compile(r'(?:수강|이수)\s*중|듣(?:는|고)\s*(?:중|있)|성적[이은]?\s*(?:아직|안\s|없|미)')   # 지금 듣는 과목은 이수 내역에 따로 묶여 있음
_HEARD = re.compile(r'들은|들었|이수한|수강한')
_UNHEARD, _HOW_MANY = re.compile(r'(?:이수|수강)하지\s*(?:않|못)|듣지\s*(?:않|못)|(?:안|못)\s*들|미이수'), re.compile(r'몇\s*(?:개|과목)|과목\s*수|개수')
_NOT_YET = re.compile(r'(?:이수|수강)하지\s*(?:않|못)|듣지\s*(?:않|못)|(?:안|못)\s*들|미이수|남은|남았|(?:들을|이수할|수강할|채울)\s*수\s*있|(?:들어야|이수해야|수강해야)\s*(?:할|하)')


def wanted(sel):
    """고르기가 과목 목록을 물은 질문으로 읽었는가."""
    return bool(sel.get('list_courses')) or any(isinstance(o, dict) and o.get('연산') == '과목 목록' for o in sel.get('물은 것') or [])


def taken(courses):
    kept, by = {id(c) for c in C.counted(courses)}, {}
    def when(c):
        y = str(c.get('년도') or ''); return (int(y) if y.isdigit() else 0, _TERM.get(str(c.get('학기')), 9))
    def line(c):
        g = (c.get('성적') or '').strip()
        state = '성적이 아직 없음(수강 중)' if not g else g if id(c) in kept else g + (' — 뒤에 다시 이수해 지워짐' if g.upper() in G.PASS_GRADES else ' — 학점을 얻지 못함')
        return ' | '.join(str(x) for x in (c.get('과목명'), c.get('학수번호') or '학수번호 없음', c.get('이수구분'), '%s학점' % G._num(c.get('학점') or 0), state))
    for c in sorted(courses, key=when): by.setdefault(GF._term(c), []).append(c)
    return {t: {'이수한 학점': '%s학점' % C._credits([c for c in cs if id(c) in kept]), '과목': [line(c) for c in cs]} for t, cs in by.items()}


def _areas(kg, name, only=None):
    """요건 이름(엔진의 줄 이름) 또는 영역 이름 → 영역 항목. only: 채우지 못한 영역만 볼 때 그 이름들."""
    if only: return [i for i, n in kg.nodes.items() if n['kind'] == '영역' and n['name'] in only]
    ids = GR.row_ids(kg).get(name) or [i for i, n in kg.nodes.items() if n['kind'] == '영역' and n['name'] == name]
    return [i for i in ids if kg.nodes[i]['kind'] == '영역'] or list(dict.fromkeys(s for i in ids for s in kg.sources(i, '요건', '필수 이수') if kg.nodes[s]['kind'] == '영역'))


def _for(kg, node):
    """이 과목을 듣는 학생이 원문에 따로 적혀 있으면 그 표시(편성표 관련학과 칸의 '*유학생전용' 등). 표시 없이 섞이면 누구나 고를 수 있는 과목처럼 읽힌다."""
    who = [kg.nodes[s]['name'] for s in kg.sources(node['id'], '유학생 대상 표시')]
    return ' — %s 대상 강좌' % ', '.join(who) if who else ''


def _ids(kg, name, only=None):
    from .expand import area_courses
    return {c for a in _areas(kg, name, only) for c in area_courses(kg, a)}


def untaken(kg, name, courses, big=False, only=None, seen=None, done=None):
    """→ {편성표 과목 수: …, 이수하지 않은 과목: …} 또는 None(과목이 딸리지 않은 요건이거나, 묶음이 커서 싣지 않음)."""
    ids = _ids(kg, name, only)
    nodes = [n for n in kg.courses.values() if n['id'] in ids]
    if len(nodes) < 2 or (len(nodes) > SMALL and not big): return None
    if seen is not None:   # '전공필수 학점'과 '전공필수 과목'처럼 같은 과목 묶음은 한 번만
        if ids in seen: return None
        seen.append(ids)
    left, now = [], 0
    for n in nodes:
        hit = GR._find(kg, n, courses)
        if any((c.get('성적') or '').strip().upper() in G.PASS_GRADES for c in hit): continue
        doing = any(not (c.get('성적') or '').strip() for c in hit); now += doing
        left.append((n, (' — 지금 듣는 중' if doing else ' — 들었지만 학점을 얻지 못함' if hit else '') + _for(kg, n)))
    kinds = {n['attrs'].get('classification') for n in nodes}; parts = {n['attrs'].get('area') for n in nodes}; out = {}
    split = len(kinds) > 1 and all(n['attrs'].get('year') for n in nodes)   # [12-25 F154] 전공 전체처럼 이수구분이 섞인 묶음은 이수구분 → 학년·학기로(학기만으로 나누자 '전공선택 가운데 안 들은 목록은 자료에 없다'고 함)
    for n, state in left:
        a = n['attrs']; key = GF._offered(n) if a.get('year') else (a.get('area') + {True: '(요건을 이미 채운 영역)', False: '(요건을 아직 못 채운 영역)'}.get((done or {}).get(str(a.get('area')).replace('·', '')), '') if len(parts) > 1 else '과목')
        text = n['name'] if len(left) > NAMES_ONLY else '%s %s학점' % (n['name'], G._num(a.get('credits') or 0))
        (out.setdefault(a.get('classification'), {}) if split else out).setdefault(key, []).append(text + state)
    def count(ns):
        gone = [s for n, s in left if n in ns]; doing = sum('지금 듣는' in s for s in gone)
        return '%d과목 = 이수한 과목 %d + 아직 이수하지 않은 과목 %d%s' % (len(ns), len(ns) - len(gone), len(gone), '(지금 듣는 과목 %d + 그 밖에 %d)' % (doing, len(gone) - doing) if doing else '')   # 합과 나눈 수를 모두 적음(합이 없으면 맞는 답 '19과목'이 근거에 없는 수로 막힘)
    total = ('아직 채우지 못한 영역(%s)의 ' % ', '.join(only) if only else '') + count(nodes)
    if split: total = {'모두': total, **{k: count([n for n in nodes if n['attrs'].get('classification') == k]) for k in sorted(kinds)}}
    return {COUNT: total, **({MUST if kinds == {'전공필수'} else LEFT: {k: dict(sorted(v.items())) if split else v for k, v in sorted(out.items())}} if left else {})}


def _done(result):
    """교양 영역 이름 → 그 영역의 요건을 채웠는가('기초교양에서 남은 것'에 이미 채운 영역의 다른 과목을 남았다고 하지 않게)."""
    out = {}
    for r in result.get('요건별') or []:
        if ' 가운데 ' in str(r.get('기준')) or r['요건'] == '미래설계': out[r['요건']] = r['결과'] == '충족'
        if r['요건'] == '균형교양 영역' and r['결과'] in ('충족', '부족'): out.update({a: a not in (r.get('빠진 영역') or []) for a in re.findall(r'([가-힣]+) \d+과목', str(r.get('학생')))})
    return out


def overview(kg, result, courses):
    """어느 요건인지 가리키지 않고 안 들은 과목을 물었을 때: 모자란 요건마다 들을 수 있는 과목과, 전공선택 과목. 작은 요건들을 담는 큰 요건(기초교양·전공 학점)은 작은 쪽만 싣는다."""
    rows = result.get('요건별') or []; sets = {r['요건']: _ids(kg, r['요건']) for r in rows}; seen, out = [], {}
    for r in rows:
        name, only = r['요건'], r.get('빠진 영역')
        if r['결과'] != '부족' or any(v and v < sets[name] for v in sets.values()): continue
        if ' 가운데 ' in str(r.get('기준')): out[name] = r['기준']; continue
        got = untaken(kg, name, courses, big=bool(only), only=only, seen=seen)
        if got and (LEFT in got or MUST in got): out[name] = got
        elif got is None and len(sets[name]) == 1 and r.get('빠진 과목'): out[name] = {MUST: list(r['빠진 과목'])}   # [12-25 F211] 과목이 하나뿐인 요건(미래설계)이 목록에서 말없이 빠짐
    if '전공선택 학점' not in out:
        got = untaken(kg, '전공선택 학점', courses, seen=seen)
        if got and LEFT in got: out['전공선택 학점'] = got
    return out


def _unknown(kg, result):
    """[12-25 F155] 판정하지 않는 학생이 안 들은 과목을 물었을 때: '자료에 전공 과목 목록이 없다'고 하지 않게 — 편성표는 있으나 이 학생에게 적용되는 것이 아님."""
    why = '; '.join((result.get('범위') or {}).get('판정하지 않는 이유') or []) or '판정하지 않는 학생'
    return '정하지 않음 — 자료의 과목 편성표는 %s학년도 %s 교육과정의 것이고, 이 학생에게 적용되는 교육과정의 편성표는 자료에 없음(%s)' % (kg.curriculum['연도'], kg.curriculum['학과'], why)


_GRAD = r'졸업(?!\s*논문)'
# [12-25 F208] 졸업할 때를 말하는 꼴 — 몇 학기 안에, 4학년 2학기에, 내년 2학기에, 다다음 학기에, 더 다녀야 하는지
_PAST = r'(?!\s*(?:다녔|들었|했|마쳤|끝났|끝냈|이수했|다니고|듣고|마치고|끝내고))'   # '2학년까지 끝냈는데'는 졸업할 때가 아니라 이미 지난 때
_FINISH = re.compile((r'(?:한|두|세|네)\s*학기.{0,14}G|[1-8]\s*학기\s*(?:안|만|더|동안|이면|남|에|까지P|끝(?!났|냈)|마치).{0,12}G|(?:[1-4]|일|한|두|삼|사)\s*년\s*(?:안|만|더|동안|이면|남).{0,12}G'
                      r'|[1-4]\s*학년\s*(?:때|안|까지P|끝(?!났|냈)|마치).{0,6}G|(?:다다음|다음|담|이번|요번)\s*(?:[12]\s*)?학기.{0,10}G|G.{0,10}(?:다다음|다음|담|이번|요번|한|두|세)\s*(?:[12]\s*)?학기'
                      r'|(?:올해|내년).{0,10}G|G.{0,6}(?:올해|내년)|20\d\d\s*년도?\s*(?:[12]\s*학기|\d{1,2}\s*월|에|까지|안).{0,10}G|몇\s*학기.{0,10}G|G.{0,10}몇\s*학기'
                      r'|(?:매|각|남은)\s*학기\S{0,2}\s*(?:평균\s*)?(?:몇|얼마).{0,14}G|학기\s*(?:당|마다)\s*(?:평균\s*)?(?:몇|얼마).{0,14}G|G.{0,14}(?:(?:매|각|남은)\s*학기\S{0,2}|학기\s*(?:당|마다))\s*(?:평균\s*)?(?:몇|얼마)|조기\s*G|칼\s*졸|제때.{0,6}G|언제.{0,8}G|G.{0,8}언제|더\s*(?:안\s*)?다(?:닐|녀야|니지|녀도)').replace('까지P', '까지' + _PAST).replace('G', _GRAD))


_RATE = re.compile(r'(?:한|매|각|남은)?\s*학기\s*(?:에|마다|당)?\s*(?:평균\s*|대략\s*|최소\s*)?(?:몇\s*(?:학점|과목)|얼마(?=\s*씩)|\d{1,2}\s*학점\s*씩)')


def _within(q, got):
    """[12-25 F198·F208] 물은 때 → (지금 듣는 학기를 말했는가, 다음 정규 학기부터 그때까지의 정규 학기들). 때를 말하지 않았으면 다음 학기 하나, 이미 지난 때이거나 몇 년도인지 정할 수 없으면 None."""
    last, n, now, at_last, at_next = got; a, b = (p[0] * 2 + p[1] for p in (last, n)); ends = []; q = _RATE.sub(' ', q)   # '한 학기에 18학점씩'의 한 학기는 기간이 아님
    at = lambda t, here: a if here and now and t in (None, last[1]) else b if t in (None, n[1]) else b + 1
    def take(pattern, end):
        nonlocal q
        for m in re.finditer(pattern, q): ends.append(end(m))
        q = re.sub(pattern, ' ', q)   # 읽은 말은 지움 — '4학년 2학기만'의 '2학기만'을 두 학기로 다시 읽지 않게
    nth = lambda k: b + k - at_next[0] if at_next else a + k - at_last[0] if at_last else None   # 정규 학기로 몇 번째인지는 입학 첫 학기부터 있는 성적표만
    take(r'([1-4])\s*학년\s*(?:([12])\s*학기\s*)?(?:때|에|안|만|이면|까지%s|끝(?!났|냈)|마치)' % _PAST, lambda m: nth((int(m[1]) - 1) * 2 + int(m[2] or 2)))
    take(r'(?:3|삼)\s*년\s*(?:안|만|이면)|((?:4|사)\s*년\s*(?:안|만|이면)|칼\s*졸|제때)|([5-8])\s*학기\s*(?:안|만|이면)', lambda m: nth(8 if m[1] else int(m[2] or 6)))   # [F222] '3년 만에'·'6학기 만에'·'4년 안에'·'칼졸업'은 입학부터 센 것
    month = lambda v: 0 if v <= 3 else 1 if v <= 9 else 2   # 2월 졸업은 앞 해 2학기, 8월 졸업은 그해 1학기까지
    take(r'(내년|올해|20\d\d\s*년도?(?=\s*(?:[12]\s*학기|\d{1,2}\s*월|에|까지|안)))\s*(?:([12])\s*학기|(\d{1,2})\s*월)?', lambda m: ((last[0] + (m[1] == '내년')) if m[1] in ('내년', '올해') else int(m[1][:4])) * 2 + (int(m[2]) if m[2] else month(int(m[3])) if m[3] else 2))
    take(r'(다다음|다음|담|이번|요번)\s*(?:([12])\s*)?학기', lambda m: b + 1 if m[1] == '다다음' else at(int(m[2]) if m[2] else None, m[1] in ('이번', '요번')))
    take(r'(한|두|세|네)\s*학기|([1-6])\s*학기\s*(?:안|만|더|동안|이면|남)', lambda m: b - 1 + ({'한': 1, '두': 2, '세': 3, '네': 4}.get(m[1]) or int(m[2])))
    take(r'(1|일|한|2|두)\s*년\s*(?:안|만|더|동안|이면|남)', lambda m: b - 1 + (2 if m[1] in ('1', '일', '한') else 4))
    take(r'([12])\s*학기\s*(?:때|에|까지%s|끝(?!났|냈)|마치)' % _PAST, lambda m: at(int(m[1]), True))
    here = bool(now and (a in ends or re.search(r'더\s*(?:안\s*)?다(?:닐|녀야|니지|녀도)', q)))
    said = bool(ends) or here
    if None in ends: return here, None, said
    top = max(ends or [b])
    if top < a or (top == a and not now) or top - b >= 8: return here, None, said
    out = [n]
    while len(out) < top - b + 1: y, t = out[-1]; out.append((y, 2) if t == 1 else (y + 1, 1))
    return here, out, said


FINISH_KEY = '앞으로 졸업 요건을 모두 채우는 데 필요한 것'
_SPLIT = re.compile(r'((?:[1-8]|한|두|세|네)\s*)(?:개\s*)?학기\s*(?:에|로|동안)?\s*(?:걸쳐\S*\s*)?(?=나눠|나누)')
# [12-25 F222] '내년에 졸업 가능해?'에 지금 모자란 요건만 보고 '졸업할 수 없다'고 단정하거나, '언제쯤'에 '졸업할 수 있습니다'라고 써서 막힘 — 이 칸이 있는 질문에만 붙임
def note_plus(way):
    """[12-26 F377] '전공 6학점 더 들으면 졸업까지 몇 학점 남아?' — 구분마다 센 값(16)을 주어도 모델이 130 − (123 + 6) = 1로 스스로 셈함. 합계로 센 값과 다른 칸에만 붙인다."""
    cell = way.get(PLUS_KEY)
    if isinstance(cell, dict) and AFTER_NOW in cell: return ' 이번 질문은 지금 듣는 과목을 모두 통과하고 그 뒤에 말한 학점을 더 들은 때를 묻는다. "%s"의 첫 줄에 그 답이 있다 — 그 값으로 답을 시작한다. 총 인정 학점에 바로 더해 다시 셈하지 않는다.' % PLUS_KEY
    return ' 이번 질문은 말한 학점을 더 들은 뒤를 묻는다. "%s"의 답이 구분마다의 기준까지 모두 센 값이다 — 그 값으로 답을 시작하고 무엇이 남는지 구분별로 쓴다. 130학점에서 총 인정 학점을 빼서 다시 셈하지 않는다.' % PLUS_KEY if isinstance(cell, dict) and any(str(k).startswith('더 듣기 전에 모자란 요건') for k in cell) else ''


NOTE_LEFT = ' 이번 질문은 그때 남는 학점을 묻는다. "%s"의 첫 줄에 그 답이 있다 — 남는 학점으로 답을 시작하고 모자란 요건을 구분별로 쓴다.' % FINISH_KEY      # [12-26 F377] '이번 학기 끝나면 졸업까지 몇 학점 남아?'에 '확인한 요건을 채울 수 있으며'라고 덧붙임
NOTE_FINISH = (' 이번 질문은 그때까지 졸업 요건을 채울 수 있는지나 얼마나 걸리는지를 묻는다. "%s"의 첫 줄이 그 답이다 — 그 결론으로 답을 시작하고 필요한 과목·학점을 쓴다. 지금 모자란 요건은 앞으로 이수할 것이지 안 된다는 이유가 아니다. '
               '"졸업할 수 있다"고 단정하지 말고 "확인한 요건을 채울 수 있다"고 쓰며, 확인하지 못한 요건이 있다는 것은 한 문장으로만 쓴다.' % FINISH_KEY)
_SPAN_SAID = re.compile(r'학기\s*(?:에|마다|당)\s*(?:\d{1,2}|몇)\s*학점|(?:한|두|세|네|[1-6])\s*학기\s*(?:안|만|더|동안|이면|면|남)|(?:다다음|다음|담|이번|요번)\s*(?:[12]\s*)?학기|내년|올해|(?:[1-4]|일|한|두|삼|사)\s*년\s*(?:안|만|더|동안|이면|남)')


def _lack(base):
    """[12-25 F225] 모자란 요건에 얼마나 모자란지·무엇이 빠졌는지를 붙임 — 이름만 주자 '교양 학점, 전공 학점 등 여러 요건이 부족하다'로 끝남."""
    rows, out = {r['요건']: r for r in base.get('요건별') or []}, []
    for x in GF._open(base)['모자란 요건']:
        r = rows.get(x) or {}; gone = r.get('빠진 과목') or r.get('빠진 영역')
        out.append(x + ('(%s 빠짐)' % ', '.join(gone) if gone else '(%s학점 부족)' % G._num(r['부족']) if r.get('부족') else ''))
    return out


def _plan(kg):
    """16쪽 학기별 배분표의 졸업학점 줄: [1학년 1학기, …, 4학년 2학기] 학점. 없으면 []."""
    for r in (kg.nodes.get('I.TERM_PLAN') or {}).get('member_rows') or []:
        v = r.get('values') or {}
        if '졸업학점' in str(v.get('원문 행 명칭') or r.get('label') or ''):
            got = sorted((m[1], m[2], x) for k, x in v.items() for m in [re.search(r'([1-4])학년\s*([12])학기', k)] if m and isinstance(x, (int, float)))
            return [x for _, _, x in got] if len(got) == 8 else []
    return []


_KIND_ROWS = (('전공필수', r'전공\s*필수|전필', [('최소전공', '전공필수')], '전공필수'), ('전공선택', r'전공\s*선택|전선', [('최소전공', '전공선택'), ('심화전공', '전공선택')], '전공선택'), ('기초교양', r'기초\s*교양|기교', [('교양', '기초교양')], '기초교양'),
              ('균형교양', r'균형\s*교양|균교', [('교양', '균형교양')], '균형교양'), ('전공', r'전공', [('심화전공', '소계')], '전공'), ('교양', r'교양', [('교양', '소계')], '교양 이수'))


def _plan_of(kg, wanted_rows):
    """배분표에서 그 구분 줄(여럿이면 합)의 [1학년 1학기, …, 4학년 2학기] 학점. 빈칸은 0. 줄이 없으면 []."""
    total, hit = [0] * 8, 0
    for r in (kg.nodes.get('I.TERM_PLAN') or {}).get('member_rows') or []:
        v = r.get('values') or {}
        if (v.get('원문 왼쪽 분류2'), v.get('원문 행 명칭')) not in wanted_rows: continue
        hit += 1
        for k, x in v.items():
            m = re.search(r'([1-4])학년\s*([12])학기', k)
            if m and isinstance(x, (int, float)): total[(int(m[1]) - 1) * 2 + int(m[2]) - 1] += x
    return total if hit == len(wanted_rows) else []


def _plan_top(kg):
    return max(_plan(kg), default=None)


_PACE = re.compile(r'(?:잘|제대로|적당히|정상적으로)\s*(?:듣|하|따라가|가|채우|다니)고\s*있|뒤처|뒤쳐|밀린\s*(?:거|편)|늦은\s*(?:거|편)|빠른\s*(?:거|편)|늦었|늦나|늦어|늦지|밀렸|페이스|남들\s*(?:보다|만큼)|또래')


PACE_KEY = '학기별 배분표와 견준 지금 상태'
NOTE_PACE = (' 지금까지 잘 따라가고 있는지, 늦었는지를 묻는 질문이므로 "%s"의 "답"을 첫 문장으로 쓴다. 졸업까지 모자란 요건은 남은 학기에 채울 것이라 늦었다거나 잘못 듣고 있다는 근거로 쓰지 않는다.' % PACE_KEY)


def _hearing_kind(sel, courses):
    """[12-25 F303] 지금 듣는 과목 가운데 물은 구분의 것."""
    name = sel.get('지금 듣는 것 가운데'); up = lambda c: (c.get('성적') or '').strip().upper()
    if not name: return {}
    hit = [c for c in courses if not up(c) and name in re.sub(r'\s+', '', str(c.get('이수구분') or ''))]; had = {c.get('학수번호') or c.get('과목명') for c in courses if up(c) in G.PASS_GRADES}
    return {'지금 듣는 과목 가운데 %s' % name: {'답': '%d과목 %s학점 — %s' % (len(hit), G._num(sum(c.get('학점') or 0 for c in hit)), ', '.join('%s %s학점%s' % (c.get('과목명'), G._num(c.get('학점') or 0), '(이미 이수했고 다시 듣는 중)' if (c.get('학수번호') or c.get('과목명')) in had else '') for c in hit)) if hit else '없음'}}


def _late_course(kg, result, courses, sel):
    """[12-25 F305] '(심층상담 한 번도 안 했나요?) 지금 신청해도 안 늦은 거죠?'에 졸업학점 배분표로 답함 — 그 과목이 남은 정규 학기에 열리는지."""
    got = GF._terms(courses, (result.get('범위') or {}).get('입학연도'))
    if not got or not got[3]: return {}
    k, out = got[3][0], {}; name = lambda n: '%d학년 %d학기' % ((n + 1) // 2, 2 - n % 2); rest = list(range(k + 1, 9))
    for i in sel.get('courses') or []:
        c = kg.courses.get(i)
        if not c: continue
        hits, open_ = GR._find(kg, c, courses), [name(n) for n in rest if _opens(c, 2 - n % 2)]; place = '편성표 %s' % (GF._offered(c) or '개설 학기 적힌 것 없음')
        if _passed(kg, c, courses): out[c['name']] = '이미 이수함'
        elif any(not (h.get('성적') or '').strip() for h in hits): out[c['name']] = '지금 듣는 중'
        elif not rest: out[c['name']] = '4학년 2학기까지 남은 정규 학기가 없음(%s)' % place
        elif _opens(c, 1) is None: out[c['name']] = '편성표의 개설 학기가 1학기·2학기로 적혀 있지 않음(%s)' % place
        else: out[c['name']] = '늦지 않음 — 남은 정규 학기 가운데 %s에 열림(%s)' % (', '.join(open_), place) if open_ else '남은 정규 학기(%s)에는 열리지 않음(%s)' % (', '.join(map(name, rest)), place)
    return {'지금 신청해도 늦지 않은지': {**out, '알 수 없는 것': '수강신청을 받는 날짜는 자료에 없음'}} if out else {}


LATE_KEY = '나중 학기에 이수해도 되는지'
_LATE_OK = re.compile(r'(?:내년|내후년|다음\s*(?:학기|해|학년)|담\s*학기|나중|[2-4]\s*학년(?:\s*[12]\s*학기)?)\S{0,2}\s*(?:\S{1,5}\s+)?(?:들어도|이수해도|해도|넣어도|수강해도|채워도|미뤄도|미루어도)\s*(?:돼|되|상관|괜찮|문제|늦|안\s*늦|졸업)|(?:언제|아무\s*때나)\s*(?:들어도|이수해도|채워도)\s*(?:돼|되|상관|괜찮|문제)|(?:늦게|뒤로)\s*(?:들어도|이수해도|미뤄도)\s*(?:돼|되|상관|괜찮|문제)|(?:미뤄도|미루어도|늦춰도)\s*(?:돼|되|상관|괜찮|문제)|(?:꼭|반드시|무조건)\s*(?:[1-4]\s*학년|1\s*학기|지금|이번\s*학기|올해)\S{0,3}\s*(?:때\s*)?(?:들어야|이수해야|해야|채워야|끝내야)|(?:언제|몇\s*학년|몇\s*학기)\S{0,3}\s*까지\S{0,2}\s*(?:\S{1,6}\s+)?(?:들어야|이수해야|채워야|해야|들으면|이수하면|끝내야)')


def late_head(q):
    """물은 꼴에 맞는 첫말 — '언제까지 들어야 돼?'·'꼭 1학년 때 들어야 돼?'·'나중에 들어도 돼?'."""
    return '정해진 기한이 없음(나중 학기에 이수해도 됨)' if re.search(r'까지\S{0,2}\s*(?:\S{1,6}\s+)?(?:들어야|이수해야|채워야|해야|들으면|이수하면|끝내야)', q) else '아님, 꼭 그때 이수하지 않아도 되고 졸업 전이면 어느 학년·학기에 이수해도 됨' if re.search(r'(?:꼭|반드시|무조건)\s*(?:[1-4]\s*학년|1\s*학기|지금|이번\s*학기|올해)', q) else '나중 학기에 이수해도 됨'


def said_course(kg, sel, q):
    """[12-26 F460] 고른 과목을 이 질문이 짚어 말했는가 — 영역을 물었는데 고르기가 그 영역의 과목까지 함께 고르면('AI융합기초 4학년 때 들어도 돼?') 과목을 물은 것이 아니다."""
    flat = re.sub(r'\W', '', str(q or '')); picked = [c for c in sel.get('courses') or [] if c in kg.courses]
    return any(re.sub(r'\W', '', kg.courses[c]['name']) in flat for c in picked) or any(len(x.get('더한 것') or []) == 1 and '과목' in str(x['더한 것'][0]) for x in sel.get('linked_names') or [] if isinstance(x, dict)) or not late_node(kg, sel.get('nodes'))


def late_node(kg, nodes):
    """고른 항목 가운데 나중에 들어도 되는지 물은 것 하나 — 골라 듣는 묶음(1과목) 또는 교양 영역·구분. 둘 이상이면 None."""
    picked = [kg.nodes[i] for i in dict.fromkeys(nodes or []) if i in kg.nodes]; sets = [n for n in picked if n['kind'] == '과목 묶음' and (n.get('attrs') or {}).get('choose') == 1]
    if sets: return sets[0] if len(sets) == 1 else None
    areas = [n for n in picked if n['kind'] == '영역' and _area_courses(kg, n)]; kids = {n['id']: {e['dst_node'] for e in kg.out[n['id']] if e['type'] == '구성'} for n in areas}
    areas = [n for n in areas if not kids[n['id']] & {x['id'] for x in areas}]      # '균형교양'과 그 아래 영역을 함께 골랐으면 아래 영역
    return areas[0] if len(areas) == 1 else None


def _area_courses(kg, n):
    flat = lambda s: re.sub(r'\W', '', str(s or '')); name = flat(n['name'])
    return [c for c in kg.courses.values() if c['attrs'].get('part') == '교양' and name in (flat(c['attrs'].get('area')), flat(c['attrs'].get('classification')))]


def late_text(kg, n):
    """[12-26 F432] 그 묶음·영역을 나중 학기에 이수해도 되는지 — 열리는 학기와, 기한을 정한 것이 자료에 없다는 것."""
    of = [kg.nodes[e['dst_node']] for e in kg.out[n['id']] if e['type'] == '포함' and kg.nodes[e['dst_node']]['kind'] == '과목'] if n['kind'] == '과목 묶음' else _area_courses(kg, n)
    on = {t: [c['name'] for c in of if _opens(c, t)] for t in (1, 2)}
    if not of or not (on[1] or on[2]): return None
    if len(of) > 5: when = '교양 교과목 표에서 1학기에 열리는 과목이 %d개, 2학기에 열리는 과목이 %d개' % (len(on[1]), len(on[2]))
    elif all(len(v) == len(of) for v in on.values()): when = '%s 모두 1학기와 2학기에 다 열림(교양 교과목 표에 적힌 것은 학기이고 학년은 적혀 있지 않음)' % ('이 과목들은' if len(of) > 1 else '이 과목은')
    else: when = ', '.join('%d학기에 열리는 것: %s' % (t, ', '.join(v) or '없음') for t, v in on.items())
    from .general_fix import rows_of
    rows = rows_of(kg); up = next((s for s in kg.nodes if any(e['type'] == '구성' and e['dst_node'] == n['id'] for e in kg.out[s])), None); must = any(n['id'] in v for v in rows.values()) or up in rows.get('균형교양 학점', [])
    return '%s. 몇 학년·몇 학기까지 이수해야 한다는 기한은 원문·학사담당자 답변에 없음%s' % (when, '. 다만 졸업 요건이라 졸업 전에는 이수해야 함' if must else '')


def late_group(kg, user, result, courses, sel):
    """[12-26 F404] 과목이 아니라 '글쓰기'처럼 골라 듣는 필수 묶음을 나중에 들어도 되는지 — 그 과목들이 열리는 학기와, 기한을 정한 것이 자료에 없다는 것."""
    q = str(user.get('질문') or '')
    if result.get('결론') in (None, '판정하지 않음') or sel.get('courses') and said_course(kg, sel, q) or not _LATE_OK.search(q) or re.search(r'졸업\S{0,3}\s*(?:할|하|되|돼|가능|안)|조기', q): return {}
    sets = [kg.nodes[i] for i in dict.fromkeys(sel.get('nodes') or []) if i in kg.nodes and kg.nodes[i]['kind'] == '과목 묶음' and (kg.nodes[i].get('attrs') or {}).get('choose') == 1]
    if not sets:      # [12-26 F432] '균교 디지털쪽은 아직 안 넣었는데 2학년 때 들어도 돼?'
        n = late_node(kg, sel.get('nodes')); text = late_text(kg, n) if n else None; bal = next((r for r in result.get('요건별') or [] if r.get('요건') == '균형교양 영역'), {})
        if not text: return {}
        if n['name'] in re.findall(r'([가-힣]+) \d+과목', str(bal.get('학생'))): done = n['name'] not in (bal.get('빠진 영역') or []); now = '%s 영역은 %s' % (n['name'], '이미 1과목 이상 이수함' if done else '아직 이수한 과목이 없음')
        else:      # [rev27 B17] '균교 언제까지 채워야 돼?' — 이미 채운 학생에게 '졸업 전에는 이수해야 함'이라고 하지 않음
            from . import general_fix as GX
            has = {r['요건']: r for r in result.get('요건별') or [] if r.get('요건')}; own = [has[k] for k in GSU._block(result, n['name'] + ' 학점') if k in has and k != '교양 인정 상한'] or [has[k] for k, v in GX.rows_of(kg).items() if n['id'] in v and k in has] or [r for k, r in has.items() if n['name'].startswith(k)]
            done = bool(own) and all(r.get('결과') == '충족' for r in own); now = n['name']
            if own and not done and any(r.get('결과') == '확인하지 못함' for r in own) and not any(r.get('결과') == '부족' for r in own): now += '(이미 이수한 과목으로 채워지는지는 원문이 정하지 않아 확인하지 못함)'
            elif own and not done: now += '(지금 %s)' % ', '.join('%s 부족' % r['요건'] if not (r.get('빠진 과목') or r.get('빠진 영역')) else '%s 빠짐' % '·'.join(r.get('빠진 과목') or r.get('빠진 영역')) for r in own if r.get('결과') == '부족')
        return {LATE_KEY: {'답': '%s — %s. %s' % ('이 영역 요건은 이미 채움' if done else late_head(q), now, text.split('. 다만 졸업 요건이라')[0] if done else text)}}
    got = [(s, x) for s in sets[:3] for x in [_late_set(kg, result, s, late_head(q))] if x]
    if not got or len(got) != len(sets): return {}
    return {LATE_KEY: {'답': got[0][1]} if len(got) == 1 else {s['name']: x for s, x in got}}


def _late_set(kg, result, set_, head):
    """골라 듣는 필수 묶음 하나를 나중에 들어도 되는지 → 글(모르면 None). [12-26 F451] 채워지는지 확인하지 못한 묶음은 그 상태부터."""
    of = [kg.nodes[e['dst_node']] for e in kg.out[set_['id']] if e['type'] == '포함' and kg.nodes[e['dst_node']]['kind'] == '과목']; row = next((r for r in result.get('요건별') or [] if r.get('요건') and set_['name'].startswith(r['요건'])), None)
    if not 0 < len(of) <= 5 or not row: return None
    topic = row['요건'] + ('은' if (ord(row['요건'][-1]) - 44032) % 28 else '는')
    if row.get('결과') == '충족': return '%s 이미 채움(%s)' % (topic, row.get('학생'))
    on = {t: [c['name'] for c in of if _opens(c, t)] for t in (1, 2)}; every = all(len(v) == len(of) for v in on.values())
    if not (on[1] or on[2]): return None
    when = '%s 모두 1학기와 2학기에 다 열림' % ('이 과목들은' if len(of) > 1 else '이 과목은') if every else ', '.join('%d학기에 열리는 것: %s' % (t, ', '.join(v) or '없음') for t, v in on.items())
    due = '몇 학년·몇 학기까지 이수해야 한다는 기한은 원문·학사담당자 답변에 없음'; names = ', '.join(c['name'] for c in of)
    if row.get('결과') == '확인하지 못함': return '%s 이미 이수한 과목(%s)으로 채워지는지를 원문이 정하지 않음 — 인정되면 더 이수할 것이 없고, 인정되지 않으면 %s 가운데 1과목을 졸업 전에 이수해야 하며 나중 학기에 이수해도 됨(%s). %s' % (topic, str(row.get('학생')).replace(' 이수', ''), names, due, when)
    return '%s — %s(%s 가운데 1과목). %s. %s. 다만 졸업 요건이라 졸업 전에는 이수해야 함' % (head, row['요건'], names, when, due)


def _pace(kg, user, result, courses, after, sel=None):
    """[12-25 F229] '나 지금 잘 듣고 있는 거 맞아?'에 졸업까지 모자란 요건만 늘어놓음 — 지금까지 다닌 학기만큼을 학기별 배분표와 견준 값."""
    if result.get('결론') in (None, '판정하지 않음') or not _PACE.search(user.get('질문') or ''): return {}
    if sel and 0 < len(sel.get('courses') or []) <= 3: return _late_course(kg, result, courses, sel)
    got, plan, about, field = GF._terms(courses, (result.get('범위') or {}).get('입학연도')), _plan(kg), '', '인정 학점'
    said, picked = user.get('질문') or '', []
    for name, pat, lines, key in _KIND_ROWS:   # [12-25 F286] '전공은 잘 듣고 있는 거야?'를 졸업학점 합계로 견주어 방향이 반대로 나옴
        if re.search(pat, said): picked.append((name, lines, key)); said = re.sub(pat, ' ', said)
    if len(picked) > 1: return {}
    if picked: about, plan, field = picked[0][0] + ' ', _plan_of(kg, picked[0][1]), picked[0][2]
    if not got or not got[3] or not plan or field not in (result.get('학점 합계') or {}): return {}
    k, now = got[3][0], got[2]; name = lambda n: '%d학년 %d학기' % ((n + 1) // 2, 2 - n % 2); have = lambda r: (r.get('학점 합계') or {}).get(field) or 0
    def row(n, r):
        a, b = sum(plan[:n]), have(r); d = b - a
        return '배분표의 %s까지 %s합계 %s학점 | 학생 %s학점 | %s' % (name(n), about, G._num(a), G._num(b), '배분표와 같음' if not d else '배분표보다 %s학점 %s' % (G._num(abs(d)), '많음' if d > 0 else '적음'))
    out, done = {}, k - 1 if now else k
    if k > 8: return {}
    if done: out['지금까지 이수한 %s학점' % about] = row(done, result)
    if now and after: out['지금 듣는 과목을 모두 통과하면'] = row(k, after[0])
    late = []
    for c in kg.courses.values():
        y, t = str(c['attrs'].get('year') or ''), re.findall(r'[12]', str(c['attrs'].get('term') or ''))
        if c['attrs'].get('classification') == '전공필수' and y.isdigit() and t and (int(y) - 1) * 2 + int(max(t)) <= done and not _passed(kg, c, after[1] if after else courses): late.append(c['name'])
    if '교양' not in about: out['편성 학년·학기가 지났는데 이수하지 않은(지금 듣고 있지도 않은) 전공필수'] = ', '.join(late) or '없음'
    out['배분표의 뜻'] = '학기마다 학점을 나누어 놓은 계획(원문 16쪽). 그 학기에 반드시 채워야 하는 최소 학점인지는 원문이 정하지 않음'
    n, r = (k, after[0]) if now and after else (done, result); d = have(r) - sum(plan[:n]); when = '지금 듣는 과목을 모두 통과하면 ' if now and after else ''
    first = '%s배분표의 %s까지 %s계획%s' % (when, name(n), about, '과 학점이 같음' if not d else '보다 %s학점 %s' % (G._num(abs(d)), '많음' if d > 0 else '적음')) + ('' if '교양' in about else '. ' + ('편성 학기가 지났는데 이수하지 않은 전공필수가 있음: %s' % ', '.join(late) if late else '편성 학기가 지난 전공필수는 빠진 것이 없음'))
    return {PACE_KEY: {'답': first, **out, **({'아직 모자란 요건을 채울 수 있는 남은 정규 학기': '4학년 2학기까지 %d개 학기' % (8 - k)} if k < 8 else {})}}


_PLAN_ASK = re.compile(r'배분\s*표|배분\s*(?:된\s*)?학점')
_PLAN_THAN = re.compile(r'많|적[은게어]|보다|더\s*(?:들|이수|채)|덜|넘|모자|부족|맞게|대로|만큼|다\s*(?:들|채)|채[웠운]')


def _plan_year(kg, user, result, courses):
    """[12-25 F332] '(배분표에 1학년 균형 몇학점으로 돼있음) 나 그거보다 많이들은거지'에 지금까지 들은 균형교양 전체(18학점)를 1학년 몫(9학점)과 견줌 — 배분표의 그 학년 학점과 학생이 그 학년에 이수한 학점을 나란히 센다(계절학기는 배분표에 칸이 없어 따로)."""
    from .grad_narrow import _when
    q, full = str(user.get('질문') or ''), str(user.get('질문 풀이') or ''); pat = r'([1-4])\s*학년(?:\s*([12])\s*학기)?'; y = re.search(pat, q) or re.search(pat, full)
    if result.get('결론') in (None, '판정하지 않음') or not y or not _PLAN_ASK.search(q + ' ' + full) or not _PLAN_THAN.search(q): return {}
    said, picked = full if not any(re.search(p, q) for _n, p, _r, _k in _KIND_ROWS) else q, []
    for name, p, lines, _key in _KIND_ROWS:
        if re.search(p, said): picked.append((name, lines)); said = re.sub(p, ' ', said)
    if len(picked) != 1: return {}
    name, plan, n = picked[0][0], _plan_of(kg, picked[0][1]), int(y[1]); got = _when('%d학년 때' % n, courses, (result.get('범위') or {}).get('입학연도'))
    if not plan or not got: return {}
    up = lambda c: (c.get('성적') or '').strip().upper(); gone = {id(c) for c in GF._erased(courses)}; mine = [c for c in courses if up(c) in G.PASS_GRADES and id(c) not in gone and got[1](c) and re.match({'교양': r'(?:기초|균형|확대)교양', '전공': r'전공'}.get(name, name), re.sub(r'\s+', '', str(c.get('이수구분') or '')))]
    of = lambda t: sum(c.get('학점') or 0 for c in mine if str(c.get('학기')) == t); terms = [y[2]] if y[2] else ['1', '2']
    want, have = [plan[(n - 1) * 2 + int(t) - 1] for t in terms], [of(t) for t in terms]; extra = 0 if y[2] else sum(c.get('학점') or 0 for c in mine if str(c.get('학기')) not in ('1', '2'))
    each = lambda xs: '%s학점' % G._num(sum(xs)) + ('(%s)' % ', '.join('%s학기 %s' % (t, G._num(x)) for t, x in zip(terms, xs)) if len(xs) > 1 else ''); than = lambda d: '배분표와 같음' if not d else '배분표보다 %s학점 %s' % (G._num(abs(d)), '많음' if d > 0 else '적음')
    d = sum(have) - sum(want); when = '%d학년%s' % (n, ' %s학기' % y[2] if y[2] else ''); head = '%s에 이수한 %s — ' % (when, name)
    return {'%s 배분표와 견준 %s' % (when, name): {'답': head + ('정규 학기만 세면 %s, 계절학기까지 넣으면 %s' % (than(d), than(d + extra)) if extra else than(d)), '배분표': each(want), '학생': each(have) + (' | 계절학기 %s학점까지 넣으면 %s학점' % (G._num(extra), G._num(sum(have) + extra)) if extra else '')}}


# [12-25 F286] 앞으로 쉴 기간만: 지난 휴학('휴학하고 복학했는데')은 0, '(다음|3학년 2)학기 휴학'은 한 학기, '2학기'는 '동안·만'이 있을 때만 기간
_AWAY_PAST = re.compile(r'휴학(?:을|를)?\s*(?:했(?!으면|다면|다\s*치)|하고\s*(?:복학|왔|돌아|이번)|갔다|다녀|끝)|쉬었(?!으면|다면)|쉬고\s*(?:복학|왔|돌아)|쉰\s|복학(?:했|한|생)')
_AWAY_TERM = re.compile(r'(?:(다음|담|이번|요번)\s*(?:([12])\s*)?학기|(?:([1-4])\s*학년\s*)?([12])\s*학기)\s*(?:에|를|을|는|만)?\s*(?:휴학|쉬[면고려]|쉴)')
_AWAY = re.compile(r'(?:(\d|일|한|이|두|삼|세)\s*년\s*(반)?|(반)\s*년|(6|육)\s*개월|(한|두|세|네)\s*학기|([1-6])\s*학기(?=\s*(?:만|동안|정도|쯤)))\s*(?:만|정도|동안|쯤|을|를|더)?\s*(?:군\s*)?(?:휴학|쉬[면고려]|쉴)|휴학(?:을|를)?\s*(?:(\d|일|한|이|두|삼|세)\s*년\s*(반)?|(한|두|세|네|[1-6])\s*학기)')
_LEAVE = re.compile(r'휴학|쉬[면고려]|쉴|군대|입대')


def _away(q, got):
    """'1년 휴학하면' → (쉬는 정규 학기 수, 그 말을 뺀 질문). 쉬는 말은 있는데 몇 학기인지 정할 수 없으면 None."""
    if not _LEAVE.search(q): return 0, q
    if _AWAY_PAST.search(q): return 0, re.sub(r'(?:\d|일|한|이|두|삼|세|반)\s*(?:년(?:\s*반)?|학기)\s*(?:만|정도|동안|쯤)?\s*(?=휴학|쉬)', ' ', q)
    num = lambda x: {'일': 1, '한': 1, '이': 2, '두': 2, '삼': 3, '세': 3, '네': 4}.get(x) or int(x); cut = lambda m: q[:m.start()] + ' 휴학' + q[m.end():]
    m = _AWAY.search(q)
    if m:
        year, half = m[1] or m[7], m[2] or m[8]
        return (num(year) * 2 + bool(half) if year else 1 if m[3] or m[4] else num(m[5] or m[6] or m[9])), cut(m)
    m = _AWAY_TERM.search(q)
    if m:   # 말한 학기가 바로 다음 정규 학기일 때만 — 그 뒤의 학기면 앞의 학기에 무엇을 듣는지에 달림
        t, y = m[2] or m[4], m[3]; nxt = got[1][1]; label = got[4][1] if got[4] else ''
        if m[1] not in ('이번', '요번') and (not t or int(t) == nxt) and (not y or str(label).startswith(y)): return 1, cut(m)
        if m[1] in ('이번', '요번') and not got[2]: return 1, cut(m)
    return None, q


def _finish(kg, user, result, courses, after, sel=None, prev=''):
    """[12-25 F182] '한 학기만 더 다니고 졸업하는 거 가능해?': 부족한 요건이 있다는 것만 주자 '불가능하다'고 단정함 — 더 들어야 하는 최소 학점과 남은 전공필수가 열리는 학기로 본다.
    [12-25 F198·F208] 물은 때에 맞춤: '이번 학기 끝나면 졸업돼?'는 지금 듣는 과목을 모두 통과한 값으로, '두 학기 안에'·'4학년 2학기에'는 그때까지의 학기들에 열리는지로."""
    q = user.get('질문') or ''; early = bool(re.search(r'조기\s*졸업', '%s %s' % (q, user.get('질문 풀이') or '')))   # [12-25 F191]
    asks = _FINISH.search(q) or (_SPAN_SAID.search(q) or re.search(r'몇\s*과목', (_RATE.search(q) or [''])[0])) and not _NEXT_WHAT.search(q) and (_FINISH.search(user.get('질문 풀이') or '') or 'G.GRAD_ALL' in ((sel or {}).get('nodes') or []) and re.search(_GRAD, user.get('질문 풀이') or ''))   # [12-25 F221] '한 학기 만에는 안 돼?' — 졸업은 앞 질문에만 있음
    asks = asks or _SPAN_SAID.search(_RATE.sub(' ', q)) and re.search(r'몇\s*(?:학점|과목)|얼마', (_RATE.search(q) or [''])[0]) and re.search(r'(?:다|모두|전부|마저)\s*(?:들|채|끝|이수|마치)\S*려|남은|남았|부족|모자|나머지', q)   # [12-26 F373] '4학기 안에 다 들으려면 한 학기에 몇 학점씩?'
    asks = asks or _SPLIT.search(q) and re.search(r'남은|남았|부족|모자|졸업', q)   # [12-25 F319] '남은 학점 2학기에 나눠 들으면 한 학기에 몇 학점씩이야?'
    pace = re.search(r'(\d{1,2})\s*학점\s*씩', q) if re.search(r'몇\s*학기', q) else None; asks = asks or bool(pace)      # [12-26 F375] '한 학기에 18학점씩 들으면 몇 학기 걸려?'
    area = not (early or asks) and bool(GSU._kinds(_SPLIT.sub(' ', q))) and bool(re.search(r'몇\s*(?:학점|과목)', (_RATE.search(q) or [''])[0])) and bool(re.search(r'(?:다|모두|전부|마저)\s*(?:들|채|끝|이수|마치)\S*려|남은|남았|부족|모자|나머지', q))   # [12-26 F373] '전공 다 채우려면 한 학기에 몇 학점씩 들어야 해?'
    if result.get('결론') in (None, '판정하지 않음') or not (early or asks or area) or re.search(r'통과|패스|붙|다\s*따', q): return {}   # '이번 학기 다 패스하면'은 통과했을 때의 값이 따로 있음
    if pace and '졸업' not in q:   # 구분은 이번 질문이나 바로 앞 질문의 말로만 — 풀이의 '전공 6학점을 더 듣고 남은 학점을 …'은 묻는 구분이 아님
        before = str(prev or ''); left = r'(?:몇\s*학점|얼마)\S*\s*(?:더\s*)?(?:남|부족|모자|들어야|채워야|이수해야|필요)'; kinds = GSU._kinds(q) or (GSU._kinds(before) if '졸업' not in before and re.search(left, before) and not re.search(GSU._IF, before) else [])
        if len(kinds) == 1: return _pace_kinds(result, after, kinds, int(pace[1]))      # 둘 이상이면 졸업 요건 전체로
    got = GF._terms(courses, (result.get('범위') or {}).get('입학연도'))
    if not got: return {}
    if GSU._SHARE.search(q) and not re.search(r'학기\s*(?:당|마다|에)\s*몇\s*학점', q): return {}   # [12-26 F372] '이번 학기 끝나면 졸업학점 몇 퍼센트야?'는 비율(grad_ratio)
    mine = _split_kinds(kg, user, result, after, q, got)
    if mine or area: return mine
    q = _SPLIT.sub(r'\1학기 동안 ', q); away, q = _away(q, got)   # [12-25 F228]
    if away: k = got[1][1] - 1 + away; got = (got[0], (got[1][0] + k // 2, k % 2 + 1), *got[2:])
    key = '모든 요건을 채우는 데 더 들어야 할 학점'; now, n, base = got[2], got[1], after[0] if after else result; have = after[1] if after else courses
    low = lambda r: (r.get(key) or {}).get('최소'); out = {}
    if low(result) is not None: out['모든 요건을 채우려면 더 들어야 하는 최소 학점'] = '%s학점%s' % (low(result), '(지금 듣는 과목을 모두 통과하면 그 뒤에 %s학점)' % low(base) if after and low(base) is not None else '')
    must = [c for c in kg.courses.values() if c['attrs'].get('classification') == '전공필수' and not _passed(kg, c, have)]; left = {c['name']: _offered_next(c, n) for c in must}
    out['%s아직 이수하지 않은 전공필수가 그다음 정규 학기(%d-%d학기)에 열리는지' % ('지금 듣는 과목을 빼고 ' if after else '', *n)] = left or '없음 — 남은 전공필수 없음'
    here, span, said = _within(q, got)
    if not said and not _FINISH.search(q): here, span, said = _within(user.get('질문 풀이') or '', got)   # '(4학년 2학기에 졸업? →) 그럼 학기마다 몇 학점씩?' — 때는 앞 질문에 있음
    until = ''
    if not said and re.search(r'몇\s*(?:학점|과목)', (_RATE.search(q) or [''])[0]):   # '한 학기에 몇 학점씩 들어야 졸업해?' — 때를 말하지 않았으면 4학년 2학기까지로 봄
        a, b, c = _within('4학년 2학기에', got)
        if b: here, span, said, until = a, b, c, '4학년 2학기까지 쉬지 않고 다닌다면 '
    told, span = span is not None, span or [n]; need = low(base); ask_when = bool(re.search(r'언제|몇\s*학기', q)) and not said; shut = [c['name'] for c in must if all(_opens(c, t) is False for _, t in span)]; names = ', '.join(left)
    when = '다음 정규 학기(%d-%d학기) 하나로' % n if len(span) == 1 else '다음 정규 학기부터 %d개 학기(%s) 안에' % (len(span), ', '.join('%d-%d학기' % p for p in span) if len(span) < 4 else '%d-%d학기부터 %d-%d학기까지' % (*span[0], *span[-1]))
    first = until + when + ' 확인한 졸업 요건을 모두 채울 수 있는지'; passed = '지금 듣는 과목을 모두 통과하' if after else ''
    if not need and not must and need is not None: out = {first: passed + '면 확인한 요건이 모두 채워짐 — 그 뒤에 더 들을 과목 없음' if after else '이미 모두 채움 — 더 들을 과목 없음', **out}
    elif not told or ask_when: pass   # [F208] 물은 때를 정하지 못함(이미 지난 때, 몇 년도인지 모르는 학년)
    elif shut: out = {first: '안 됨 — 전공필수 %s이(가) 그 %s에 열리지 않음' % (', '.join(shut), '학기' if len(span) == 1 else '학기들'), **out}
    elif need is not None:
        what = '모자란 요건에 맞는 과목을 최소 %s학점%s%s' % (need, '(전공필수 %s 포함)' % names if names else '', ', 곧 학기마다 평균 %s학점을' % G._num(round(float(need) / len(span), 1)) if len(span) > 1 else '') if need else '전공필수 %s(0학점)을(를)' % names
        top, many = _plan_top(kg), float(need) / len(span); lead = '%s그 %s에 %s' % (passed + '고 ' if passed else '', '학기들' if len(span) > 1 else '학기', what)
        cap = '한 학기 수강학점 상한은 원문·담당자 답변에 없음'; per = len(span) > 1 and bool(re.search(r'몇\s*학점', (_RATE.search(q) or [''])[0]))   # '한 학기에 몇 학점씩 들어야 졸업해?' — 물은 값(평균)부터
        out = {first: '학기마다 평균 %s학점씩 이수하면 채워짐 — %s 모두 이수해야 함. 다만 학기별 배분표(16쪽)에서 가장 많은 학기의 %s학점보다 많아 그만큼 들을 수 있는지는 정해지지 않음(%s)' % (G._num(round(many, 1)), lead, G._num(top), cap) if per and top and many > top else '원문만으로는 정해지지 않음 — %s 모두 이수해야 하는데, 학기별 배분표(16쪽)에서 가장 많은 학기의 %s학점보다 많음. 그만큼 들을 수 있는지, 곧 %s' % (lead, G._num(top), cap) if top and many > top else '%s학점을 한 학기에 신청할 수 있으면 채울 수 있음 — %s 모두 이수하면 확인한 요건이 모두 채워짐. 다만 %s이라, 한 학기에 그만큼 신청할 수 있는지는 확정할 수 없음' % (G._num(round(many, 1)), lead, cap.replace('없음', '없는 값')) if _plan(kg) and many > min(_plan(kg)) else '채울 수 있음 — %s 모두 이수하면 확인한 요건이 모두 채워짐. %s' % (lead, cap), **out}
    if after and here:
        alt = (base.get(key) or {}).get('넘긴 학점이 잔여학점에 들어간다면'); more = ['최소 %s학점%s' % (need, '(기준을 넘긴 교양·전공 학점이 졸업 잔여학점에 들어간다면 %s학점 — 들어가는지는 원문이 정하지 않음)' % alt if alt not in (None, need) else '')] if need else []
        out = {'이번 학기(%d-%d학기)에 듣는 과목을 모두 통과하면 확인한 졸업 요건이 모두 채워지는지' % got[0]: '안 채워짐 — 그 뒤에도 더 필요한 것: ' + ', '.join(more + (['전공필수 ' + names] if names else [])) if more or names else '모두 통과하면 채워짐 — 이번 학기로 확인한 요건이 모두 채워지고 한 학기를 더 다니지 않아도 됨(통과하지 못하는 과목이 있으면 달라짐. 졸업인증·평점처럼 확인하지 못한 요건은 따로 있음)', **out}
        if not more and not names: del out[first]
    if len(span) > 1 and not shut and told and must: out.pop(next(k for k in out if '열리는지' in k), None)   # 여러 학기면 전공필수는 그 안에 모두 열림(이름은 첫 줄에 있음)
    each = re.search(r'(\d{1,2})\s*학점\s*씩', q) or (re.search(r'(\d{1,2})\s*학점\s*씩', str(prev or '')) if SD.PACE_ASK.search(q) and re.search(r'몇\s*학기|언제', str(prev or '')) else None)      # '(한 학기에 9학점씩 들으면 몇 학기 걸려?) 졸업까지는 몇 학기 걸려?'
    if need is not None and (need or must) and (ask_when or each or re.search(r'언제|몇\s*학기', q)):   # [12-25 F214] '언제쯤 졸업할 수 있어?' — 모자란 요건만 늘어놓고 언제인지 답하지 못함
        def by(k): y, t = n[0], n[1] + k - 1; return '%d-%d학기' % (y + (t - 1) // 2, (t - 1) % 2 + 1)
        rate = [int(each[1])] if each and int(each[1]) else [12, 15, 18]; waits = {c['name']: next((k for k in range(1, 5) if _opens(c, (n[1] + k) % 2 + 1)), 0) for c in must}; slow = max(waits.values(), default=0); late = [x for x, k in waits.items() if k == slow and k > 1]   # [12-25 F286] 빠진 데이타통신은 2학기에만 열리는데 다음 1학기면 된다고 함
        by_credit = lambda c: int(-(-float(need) // c)); terms_ = lambda c: max(by_credit(c), slow); why = lambda c: ' — 전공필수 %s이(가) 열리는 학기까지' % ', '.join(late) if late and slow > by_credit(c) else ''
        line = {'%s최소 %s학점%s을 더 이수해야 하는데, 학기로 나누면(그다음 정규 학기부터)' % ('지금 듣는 과목을 모두 통과한 뒤 ' if after else '', need, '과 전공필수 %s(0학점)' % names if not need else ''): ', '.join('한 학기에 %d학점씩이면 %d학기(%s까지)%s' % (c, terms_(c), by(terms_(c)), why(c)) for c in rate) if need else '%d학기(%s까지)%s' % (slow or 1, by(slow or 1), why(12))}
        out = {**line, **out} if ask_when or each else {**out, **line}
        if got[4]: out['쉬지 않고 다니면 4학년 2학기가 되는 때'] = by(9 - got[4][0])
    out['지금 듣는 과목을 모두 통과한 뒤에도 모자란 요건' if after else '모자란 요건'] = _lack(base) or '없음'
    out['최소 재학 학기'] = '원문·담당자 답변에 없음'
    if early: out = {'조기졸업': '조기졸업의 조건·신청을 정한 규정은 원문·담당자 답변에 없음 — 아래는 확인한 졸업 요건을 채우는 데 필요한 것', **out}
    if away is None: rows = list(out.items()); out = dict(rows[:1] + [('휴학', '몇 학기를 쉬는지 정해지지 않아 쉬지 않고 다닐 때로 센 값. 쉬는 정규 학기만큼 졸업이 늦어짐')] + rows[1:])   # [12-25 F286]
    if away:   # 첫 줄은 답이라 그대로 앞에
        back = lambda s: s.replace('그다음 정규 학기', '복학하는 정규 학기').replace('다음 정규 학기', '복학하는 정규 학기'); rows = [(back(k), v) for k, v in out.items()]
        out = dict(rows[:1] + [('휴학', '정규 학기 %d개를 쉬고 %d-%d학기에 복학한다고 보고 센 값. 쉬지 않으면 그만큼 빠름' % (away, *n))] + rows[1:])
    if re.search(r'몇\s*과목', (_RATE.search(q) or [''])[0]):   # [12-25 F236] 학점을 과목 수로도
        out = {k: re.sub(r'(학기마다 평균 )(\d+(?:\.\d+)?)(학점)', lambda m: '%s%s%s(3학점짜리 과목으로 %d과목쯤)' % (m[1], m[2], m[3], -(-float(m[2]) // 3)), v) if isinstance(v, str) else v for k, v in out.items()}
    return {FINISH_KEY: out}


EACH_KEY = '남은 학점을 학기로 나누면'


def _pace_kinds(result, after, kinds, per):
    """[12-26 F375] '전공 한 학기에 9학점씩 들으면 몇 학기 걸려?' — 말한 구분의 모자란 학점을 한 학기 학점으로 나눈다."""
    g = G._num
    def text(res):
        parts = [(n, GSU._need(res, i)) for n, i in kinds]
        if not per or any(v is None for _n, v in parts): return None
        return ', '.join('%s %s학점 ÷ %d = %s → %d학기' % (n, g(v[1]), per, g(round(float(v[1]) / per, 1)), -(-float(v[1]) // per)) if v[1] else '%s은 이미 모두 채움' % n for n, v in parts)
    now, then = text(result), text(after[0]) if after else None
    if now is None: return {}
    return {EACH_KEY: {'답(지금 듣는 과목을 모두 통과한 뒤에 모자란 학점으로)': then, '지금까지 이수한 것만 세면': now} if then and then != now else {'답': now}}


def _split_kinds(kg, user, result, after, q, got):
    """[12-26 F372] '남은 전공 네 학기에 나눠 들으면 한 학기에 몇 학점씩이야?'에 졸업 요건 전체(59학점)를 나눈 값을 답함 — 말한 구분의 모자란 학점을 나눈다."""
    kinds = GSU._kinds(_SPLIT.sub(' ', q)); rate = _RATE.search(q) or re.search(r'몇\s*(?:학점|과목)\s*씩|얼마\s*씩', q)
    if not kinds or not rate or len(kinds) > 1 and not GSU._apart(kinds) or re.search(r'조기\s*졸업|최대|상한|들었|이수했|들은|이수한|빼고|말고', q): return {}
    m = _SPLIT.search(q) or re.search(r'((?:[1-8]|한|두|세|네)\s*)(?:개\s*)?학기\s*(?:안|만|동안|이면|면|더|남)', re.sub(r'(?:한|매|각)\s*학기\s*(?:에|마다|당)?\s*(?=몇|얼마)', ' ', q)); k = m and (int(m[1]) if m[1].strip().isdigit() else {'한': 1, '두': 2, '세': 3, '네': 4}[m[1].strip()]); till = ''
    if not k:
        a, b, c = _within('4학년 2학기에', got)
        if not b: return {}
        k, till = len(b), '4학년 2학기까지 남은 정규 학기 %d개(%d-%d학기부터 %d-%d학기까지)로 ' % (len(b), *b[0], *b[-1])
    count = '과목' in rate[0]; g = G._num; dot = 2 if k in (4, 8) else 1
    def text(res):
        parts = [(n, GSU._need(res, i)) for n, i in kinds]
        if any(v is None for _n, v in parts): return None
        one = lambda n, v: '%s %s학점 ÷ %d = 한 학기에 평균 %s학점%s' % (n, g(v), k, g(round(float(v) / k, dot)), '(3학점짜리로 %d과목쯤)' % -(-float(v) // (3 * k)) if count else '') if v else '%s은 이미 모두 채움' % n
        return ', '.join(one(n, v[1]) for n, v in parts) + ('. 둘을 합치면 한 학기에 평균 %s학점' % g(round(float(sum(v[1] for _n, v in parts)) / k, dot)) if len(parts) > 1 else '')
    now, then = text(result), text(after[0]) if after else None
    if now is None: return {}
    whole = lambda r: (r.get('모든 요건을 채우는 데 더 들어야 할 학점') or {}).get('최소'); base = after[0] if after else result; out = {'답(지금 듣는 과목을 모두 통과한 뒤에 모자란 학점으로)': till + then, '지금까지 이수한 것만 세면': now} if then and then != now else {'답': till + now}
    if '졸업' in q and whole(base): out['졸업 요건 전체로는'] = '최소 %s학점 ÷ %d = 한 학기에 평균 %s학점' % (g(whole(base)), k, g(round(float(whole(base)) / k, dot)))
    return {EACH_KEY: out}


PLUS_KEY = '말한 학점을 더 들었을 때'
AFTER_NOW = '답(지금 듣는 과목을 모두 통과하고 그 뒤에 더 들으면)'
_PLUS_SAID = re.compile(r'(?<![\d.])(\d{1,2})\s*학점\s*(?:을|정도|만|쯤|치)?\s*(?:더\s*|추가로\s*)?(?:들으면|들어도|듣는다면|들었을|이수하면|이수한다면|이수했을|따면|딴다면|채우면|채운다면|신청하면|신청한다면|수강하면|수강한다면|추가하면|취득하면)')
_SUM_KEYS = {'전공': ('전공', '전공 학점'), '자유선택': ('자유선택', '졸업 잔여학점'), '졸업 잔여학점': ('자유선택', '졸업 잔여학점'), '전공필수': ('전공필수', '전공필수 학점'), '전공선택': ('전공선택', '전공선택 학점'), '기초교양': ('기초교양', '기초교양 학점'), '균형교양': ('균형교양', '균형교양 학점'), '교양': ('교양 이수', '교양 학점')}


_GRAD_IF = re.compile(r'(?:면|면은|들어도|때)\s*(?:\S+\s+){0,3}?졸업(?:이|을|도|은)?\s*(?:할|하|되|돼|될|가능|이야|이에요|예요|인가|인\s*거|이지|이죠|임|각|확정|[?？]|$|요건\S{0,2}\s*(?:(?:다|모두|전부|싹)\s*)*(?:채|차|찰|충족|만족|끝))')   # '12학점 더 들으면 졸업돼?'


_DONE_IF = re.compile(r'(?:면|만)\s*(?:(?:그럼|그러면|이제|다|전부|모두|그냥|걍|바로)\s*)*(?:되(?:는|나|지|죠|요|겠|냐|네)|돼|됨|된|끝|충분|완료|가능)')   # '6학점만 더 들으면 되는거지?'


_NEUTRAL = re.compile(r'(?:아|응|네|음|그럼|그러면|그니까|그러니까|이제|앞으로|앞으론|딱|한|대충|약|나|난|저|전|저는|나는|내가|제가|걍|그냥|총|겨우|고작|더|남은|추가로|최소|합쳐서|다해서|아무거나|아무거라도|아무|(?:과목|수업|강의|거|것|학점)(?:이나|이든|만)?|[가-힣]*(?:고|면|뒤|후|때|까지|부터)|[가-힣]*(?:학기|방학|학년|내년|후년|올해|이번|다음|번|때|중|전|후|뒤|동안|달|계절|여름|겨울|가을|봄|담|막|마지막)(?:에서|에|엔|에는|로)?|(?!거기|여기|저기)[가-힣]*(?<!에)서)')
_NOT_OURS = re.compile(r'(?:타|다른|딴)\s*(?:학\s*)?과|부전공|복수\s*전공|복전|연계\s*전공|융합\s*전공|교직|교환\s*학생')


def _whole_said(q, kg=None):
    """'6학점만 더 들으면 되는 거지?' — 무엇의 학점인지 말하지 않았는가('영어 2학점만 들으면 돼?'는 영어를 물은 것). [12-26 rev27] 모르는 말은 과목·영역·구분 이름의 일부일 때만 '무엇'으로 본다('아무거나·계절에·솔직히'는 아님)."""
    m = _PLUS_SAID.search(q) or re.search(r'(?<![\d.])\d{1,2}\s*학점', q) or re.search(r'(?<![가-힣\d])(?:\d{1,2}|한|두|세|네|다섯|여섯)\s*(?:과목|개|강의)', q); w = re.search(r'([가-힣A-Za-zⅠ-Ⅻ]+)\s*$', q[:m.start()]) if m else None
    if not m or _NOT_OURS.search(q[:m.start()]): return False
    if not w or _NEUTRAL.fullmatch(w[1]): return True   # [12-26 F452] '인문예술에서'·'영어에'·'거기서'는 때가 아니라 무엇의 학점인지 말한 것
    if kg is None or re.search(r'(?:에서|에)$', w[1]) or re.match(r'거기|여기|저기', w[1]): return False
    from . import general_fix as GX
    bare = re.sub(r'(?:으로|은|는|이|가|을|를|만|도|이랑|랑|로)$', '', w[1]); flat = lambda x: re.sub(r'\W', '', str(x or ''))
    return not GX.said_requirements(kg, q[:m.start()]) and (len(bare) < 2 or not any(flat(bare) in flat(n['name']) for n in [*kg.courses.values(), *(x for x in kg.nodes.values() if x['kind'] in ('영역', '과목 묶음'))]))


_SIZED = re.compile(r'(?<![\d.~])([1-9])\s*학점\s*(?:짜리|자리)\s*((?:아무\s*|(?:타|다른|딴)\s*(?:학\s*)?과\s*)?%s\s*(?:과목|수업|강의)?\s*(?:이나|이든지|이든|을|를|은|는|도)?)\s*(?:(%s|[1-9])\s*(?:과목|개|강의|수업)|(하나|둘|셋|넷)(?=만|를|을|이?라도|정도|쯤|\s))?\s*(만|이?라도|를|을|정도|쯤)?\s*(더\s*|추가로\s*)?(?=(?:들으|들었|듣는|이수하|이수한|이수했|수강하|수강한|신청하|신청한|채우|채운|따|딴|추가하|취득하)\S{0,3}(?:면|도|을\s*때))' % (GSU._WORD, '|'.join(k for k in GSU._NUM if len(k) == 1 or k in ('다섯', '여섯'))))


def _sized(q):
    """[12-26 F544] '1학점짜리 아무 교양이나 들으면 되는거야?' — 학점을 구분보다 앞에 말한 꼴을 '아무 교양이나 1학점 들으면'으로 맞춰 _plus의 셈을 쓴다. 과목 수를 말했으면 곱한다('2학점짜리 교양 두 개 들으면' = 4학점)."""
    def turn(m):
        k = m[3] or m[4]; n = int(m[1]) * ((int(k) if k.isdigit() else GSU._NUM[k]) if k else 1)
        return '%s %d학점%s %s' % (m[2].strip(), n, '만' if m[5] == '만' else '', '더 ' if m[6] else '')
    return _SIZED.sub(turn, str(q or '')) if len(re.findall(r'학점\s*(?:짜리|자리)', str(q or ''))) == 1 else str(q or '')


_ANY = re.compile(r'아무(?=\s*(?:거나|거라도|것이나|\S{1,6}(?:이나|이든|든)(?![가-힣])|\S{1,6}\s*(?:과목|수업|강의)?\s*(?:이나|이든)))|(?:어느|어떤|무슨)\s*\S{1,8}\s*(?:이든|든지|든)(?![가-힣])|뭐든|무엇이든')


def _plus(kg, user, result, after):
    """[12-25 F288] '다음 학기에 21학점 들으면 총 몇 학점 돼?' — 계산 칸이 없어 모델이 암산하다 두 번 더함(126 + 21 = 147을 지금 값으로 적고 또 21을 더해 168)."""
    from . import general_fix as GX
    q = _sized(user.get('질문')); said = _PLUS_SAID.findall(q); tot = result.get('학점 합계') or {}   # [12-26 F544]
    if result.get('결론') in (None, '판정하지 않음') or not _DONE_IF.search(q) and not re.search(r'몇\s*학점|얼마|졸업\s*학점|\d{2,3}\s*학점\S{0,2}\s*(?:다\s*)?(?:채워|채우|차[나요지]|차\s|찰|넘|되|돼|충족)|(?:전공|교양|전필|전선)\S{0,2}\s*(?:(?:다|전부|모두)\s*(?:채|차|찰|들었|들어서|이수했|충족)|(?:(?:이미|벌써|다|전부|모두)\s*)*(?:끝났|끝냈|끝나서))|(?:들으면|이수하면|따면|채우면|하면)\s*(?:(?:그럼|이제|다|전부|모두|교양|전공|전필|전선|요건|기준|학점)\S{0,1}\s*)*(?:채워|채우|차[나요지]|차\s|차\?|끝|충족|되[나는]|돼)', q) and not _GRAD_IF.search(q) or re.search(r'몇\s*학기|학기\s*(?:당|마다)|씩|몇\s*(?:과목|개)|빼|언제|졸업\s*(?:논문|작품|시험|인증|유예|사진|식)', q): return {}
    n = int(said[0]) if len(said) == 1 else GF._more_said(q) if not said and re.search(r'(?:과목|개|강의|학점)\S{0,2}\s*(?:더|추가)', q) and re.search(r'으면|하면|따면|면\s', q) else 0
    if not n or tot.get('인정 학점') is None: return {}
    one = r'(?:전공\s*필수|전공\s*선택|전공|교양|전필|전선|균교|기교|균형\s*교양|기초\s*교양)\s*(?:학점|과목|요건)?'; done = re.compile(one + r'(?:\s*(?:이랑|랑|하고|과|와|도|,|·|및)?\s*' + one + r')*\S{0,2}\s*(?:이미\s*|벌써\s*)?(?:(?:(?:다|모두|전부|거의|둘\s*다)\s*)+(?:채웠|채운|찼|끝났|끝냈|끝나|들었|충족)|끝났|끝냈|끝나|충족했|채웠)\S*')   # [12-25 F350] '교양이랑 전공은 다 채웠는데'에서 전공만 지우고 12학점을 교양으로 셈   # [12-25 F344] '전공은 다 채웠는데 12학점 더 들으면 졸업돼?'의 12학점을 전공에 더함
    names = [x for x, _i in GX.said_requirements(kg, done.sub(' ', q)) if x != '졸업학점']; rows = {r['요건']: r for r in result.get('요건별') or []}; base = after[0].get('학점 합계') or {} if after else {}
    if _NOT_OURS.search(q):      # [12-26 rev27] '타과 전공 12학점만 들으면 되지?' — 다른 학과의 전공 교과목은 자유선택(담당자 77·78줄)이지 전공 학점이 아님
        if re.search(r'부전공|복수\s*전공|복전|연계\s*전공|융합\s*전공|교직|교환\s*학생', q): return {}
        names = ['졸업 잔여학점']
    if not names and (any_ := re.search(r'(전공|교양)\s*(?:과목|수업)?\s*(?:이나|이든|이든지|이면)(?![가-힣])', done.sub(' ', q))): names = [any_[1]]      # '아무 교양이나 6학점만 더 들으면 되지?'
    if not names and '졸업' not in q and _DONE_IF.search(q): names = [x for x, _i in GX.said_requirements(kg, str(user.get('질문 풀이') or '')) if x != '졸업학점'][:2]   # [12-26 F372 보탬] 앞에서 말하던 요건을 이어 묻는 말
    cut = _PLUS_SAID.search(q)
    if cut and len(said) == 1 and len(names) == 2:
        head_, tail_ = ([x for x, _i in GX.said_requirements(kg, done.sub(' ', t)) if x != '졸업학점'] for t in (q[:cut.end()], q[cut.end():]))
        if len(head_) == len(tail_) == 1 and KID.get(tail_[0]) == head_[0] and (sub := _inside(kg, result, after, head_[0], tail_[0], n, GSU.later(user))): return {PLUS_KEY: sub}
    if len(names) == 2 and {'전공필수': '전공', '전공선택': '전공', '기초교양': '교양', '균형교양': '교양'}.get(names[0]) == names[1] and re.search(r'면\s*(?:\S+\s+){0,2}?%s\S{0,2}\s*(?:총\s*)?(?:몇|얼마|다)' % names[1], q): names = names[1:]   # [12-25 F334] '전선 9학점 더 들으면 전공 몇 학점 돼?'
    if len(names) > 1: return {}
    if not names and not _whole_said(q, kg) and not re.search(r'졸업|총|전체', q): return {}   # [12-26 F452] '인문예술에서 3학점만 들으면 돼?'에 졸업학점 합계(126)를 붙이던 것
    whole = bool(re.search(r'졸업\s*(?:까지|학점|하려면|하기)', q)) or bool(_GRAD_IF.search(q)) or bool(done.search(q)) and '졸업' in q; ge_said = bool(re.search(r'교양|균교|확교|기교', done.sub(' ', q))); lim = kg.nodes[kg.by_role('credit_cap')]['attrs'].get('value') if kg.by_role('credit_cap') else None   # [12-25 F316] '전공 9학점 더 들으면 졸업까지 몇 학점 남아?'는 졸업학점으로, 교양은 인정 상한까지만
    if_ = _PLUS_SAID.search(q) or re.search(r'(?:들으|이수하|채우|따|신청하|수강하|추가하|취득하|하)면', q); tail = q[if_.end():] if if_ else ''; area = names[:1]
    if names and re.search(r'(?:총|전체|다\s*해서|통틀어|토탈)\s*(?:학점\S{0,2}\s*)?(?:몇|얼마)|총\s*학점|(?:합쳐서?|합치면|합하면)\s*(?:총\s*)?(?:몇|얼마)', tail) and not _kinds(tail): whole = True   # [12-26 F365] '전공 12학점 더 들으면 총 몇 학점 돼?'에 전공 학점(63)만 답함
    if whole or ge_said and not (names and names[0].endswith('교양')): names = [] if whole or not names else names
    main = _plus_cell(kg, q, result, after, names, n, ge_said, _ITEM.get(area[0]) if area else None, GSU.later(user), bool(re.search(r'졸업\s*(?:학점|하|할|돼|되|된|이|가능)', '%s %s' % (q, user.get('질문 풀이') or ''))))   # [12-26 F544] 졸업학점이 채워지는지 물은 말인지
    if not main: return {}
    other = area if not names else []
    if area and '졸업' not in q and not _kinds(tail):   # 어느 쪽의 합인지 말하지 않은 물음 — 물은 쪽을 앞에, 다른 쪽도 한 줄로
        side = _plus_cell(kg, q, result, after, other, n, ge_said, _ITEM.get(area[0]), GSU.later(user)) or {}; k = next(iter(side), None)
        least_ = (result.get('모든 요건을 채우는 데 더 들어야 할 학점') or {}).get('최소') or 0
        if k and not other and least_ > n: side[k] = side[k].replace(', 기준을 채움', ', 학점 합계만 기준을 채움(구분마다 모자란 요건이 더 남아 있음)')      # [rev27 B2]
        if k: main['%s만 보면' % area[0] if other else '총학점으로 보면'] = side[k] + (' (지금 듣는 과목까지 통과하면 %s)' % side['지금 듣는 과목까지 통과하면'] if '지금 듣는 과목까지 통과하면' in side else '')
    return {PLUS_KEY: main}


KID = {'전공필수': '전공', '전공선택': '전공', '기초교양': '교양', '균형교양': '교양', '확대교양': '교양'}


def _inside(kg, result, after, big, sub, n, late):
    """[12-26 F379] '전공 6학점 더 들으면 전필 다 채워져?' — 넓은 구분으로 더 듣는 학점 안에서 좁은 요건이 채워지는지. 칸이 없어 모델이 '최소 9학점 남음'을 지어냄."""
    g = G._num; cr = {c['name']: c['attrs'].get('credits') or 0 for c in kg.courses.values()}
    def one(res):
        need = GSU._need(res, sub + ' 학점')
        if need is None: return None
        rows = {r['요건']: r for r in res.get('요건별') or []}; gone = (rows.get('전공필수 과목') or {}).get('빠진 과목') or [] if sub == '전공필수' else (rows.get('균형교양 영역') or {}).get('빠진 영역') or [] if sub == '균형교양' else []
        zero = [x for x in gone if sub == '전공필수' and not cr.get(x)]; miss = [x for x in gone if x not in zero]; lack = need[1]; what = '(%s)' % '·'.join(miss) if miss else ''
        s = '%s 학점은 이미 채움' % sub if not lack else '더 듣는 %s %s학점 안에서 모자란 %s %s학점%s을 먼저 들으면 %s 학점은 채워짐(다른 %s 과목으로 들으면 그대로 모자람)' % (big, n, sub, g(lack), what, sub, big) if lack <= n else '더 듣는 %s %s학점을 모두 모자란 %s%s으로 들어도 %s학점이 남음(지금 모자란 %s학점 − %s학점)' % (big, n, sub, what, g(lack - n), g(lack), n)
        return s + ('. 0학점 필수 과목 %s도 이수해야 %s가 모두 채워짐' % ('·'.join(zero), sub) if zero else '')
    got = [one(r) for r in [result] + ([after[0]] if after else [])]
    if any(x is None for x in got): return {}
    body = {'답': got[0]} if len(got) == 1 or got[0] == got[-1] else {AFTER_NOW: got[1], '지금까지 이수한 것에만 더하면': got[0]} if late else {'답(지금까지 이수한 것에 더하면)': got[0], '지금 듣는 과목까지 통과하면': got[1]}
    return {'물은 요건': sub, **body}


def _plus_cell(kg, q, result, after, names, n, ge_said, item=None, late=False, to_grad=False):
    """한 구분(names가 비면 졸업학점으로 인정되는 총학점)에 n학점을 더한 값."""
    tot = result.get('학점 합계') or {}; rows = {r['요건']: r for r in result.get('요건별') or []}; base = after[0].get('학점 합계') or {} if after else {}; lim = kg.nodes[kg.by_role('credit_cap')]['attrs'].get('value') if kg.by_role('credit_cap') else None
    key, name = _SUM_KEYS.get(names[0], (None, None)) if names else ('인정 학점', '졸업학점')
    if key not in tot: return {}
    now, then = tot[key], base.get(key); std = (rows.get(name) or {}).get('기준')
    if name == '졸업 잔여학점': now += GSU._rest_raw(kg, result, {})[1]; then = then + GSU._rest_raw(kg, after[0], {})[1] if then is not None else None   # [12-28] 기준을 넘긴 교양·전공까지
    g = G._num; end = '학점(%s%s)' % ('' if names else '졸업학점으로 인정되는 학점, ', '기준 %s' % std) if std else '학점'
    grow = lambda had: min(n, max(0, lim - had)) if not names and ge_said and lim is not None else n
    a, z = grow(tot.get('교양 이수') or 0), grow(base.get('교양 이수') or 0); need = int(re.search(r'\d+', str(std))[0]) if std and re.search(r'\d+', str(std)) else None
    more = lambda v: ', 기준까지 %s학점 남음' % g(need - v) if need and v < need and re.search(r'남|부족|모자|채워|차[나요지]|넘|충족|되|돼|면\s*(?:\S+\s+){0,2}?끝|필요|들어야|이수해야|졸업\s*까지', q) else ', 기준을 채움' if need and v >= need and re.search(r'채워|차[나요지]|넘|충족|되|돼|면\s*(?:\S+\s+){0,2}?끝|남|부족|모자|필요|들어야|이수해야|졸업\s*까지', q) else ''   # [12-25 F319] '12학점 들으면 130학점 채워져?'
    if not names and need:   # [12-26 F372] 합계로는 130학점을 넘어도 구분마다의 기준이 남는 4학년, '12학점 더 들으면 졸업돼?'
        got = _plus_left(kg, q, result, after, n, item, late, need, lambda res: grow((res.get('학점 합계') or {}).get('교양 이수') or 0))
        if got: return got
    plain, passed = '%s + %s = %s%s%s' % (g(now), g(a), g(now + a), end, more(now + a)), '%s + 지금 듣는 과목 %s + %s = %s%s%s' % (g(now), g((then or 0) - now), g(z), g((then or 0) + z), end, more((then or 0) + z)) if then is not None and then != now else None
    out = {'답': plain} if not passed else {'답(지금 듣는 과목을 모두 통과하고 그 뒤에 더 들으면)': passed, '지금까지 이수한 것에만 더하면': plain} if late else {'답(지금까지 이수한 것에 더하면)': plain, '지금 듣는 과목까지 통과하면': passed}
    cap = kg.nodes[kg.by_role('credit_cap')]['attrs'].get('value') if kg.by_role('credit_cap') else None; ge = tot.get('교양 이수') or 0
    if not names and cap is not None and ge > cap: out['교양 %s학점을 넘긴 %s학점까지 센 총 취득학점으로는' % (g(cap), g(ge - cap))] = '%s + %s = %s학점(넘긴 학점은 졸업학점에 들어가지 않음)' % (g(now + ge - cap), n, g(now + ge - cap + n))
    if cap is not None and (not names or name == '교양 학점') and ge + n > cap: out['더 듣는 학점이 교양이면' if names else '위의 답과 달리 %s학점을 모두 교양으로만 듣는 드문 때' % n] = '교양은 %s학점까지만 졸업학점에 인정되어 앞으로 %s학점까지만 늘어남' % (g(cap), g(max(0, cap - ge))) if names or not need else '%s + %s = %s학점, 기준까지 %s학점 남음(교양은 %s학점까지만 인정)' % (g(now), g(max(0, cap - ge)), g(now + max(0, cap - ge)), g(max(0, need - now - max(0, cap - ge))), g(cap)); out = {k: v.replace(' 남음', ' 남음(전공·교양·자유선택을 섞어 들을 때)', 1) if not names and k.startswith('답') and isinstance(v, str) else v for k, v in out.items()}
    least = (result.get('모든 요건을 채우는 데 더 들어야 할 학점') or {}).get('최소'); inner = GSU._need(result, name)[1] if names and GSU._need(result, name) else 0
    full = need is not None and max(now + a, (then or 0) + z) >= need      # 학점 수로는 기준을 채우게 되는가
    if inner and (full or inner > GSU._need(result, name)[0]) and re.search(r'채워|채우|차[나요지?]|차\s|면\s*(?:\S+\s+){0,2}?끝|충족|(?:면|다|이제)\s*(?:되|돼)', q): later = GSU._need(after[0], name)[1] if after and GSU._need(after[0], name) else inner; out['학점만이 아니라 그 안의 요건까지 모두 채우려면'] = '지금까지 이수한 것에서 모자란 요건에 맞는 과목으로 최소 %s학점' % g(inner) + ('(지금 듣는 과목을 모두 통과하면 그 뒤에 %s학점)' % g(later) if later != inner else '')   # [12-26 F373]
    if len(out) > 1 and '학점만이 아니라 그 안의 요건까지 모두 채우려면' in out:   # [12-26 F456] '아무거나 6학점만 더 들으면 되죠?' — 어느 요건에 넣어야 하는지까지
        from . import grad_fill as F
        special = lambda res: [x for x in F._lacks(res, name) if not re.match(r'(?:교양\s*잔여학점|전공선택|최소전공|심화전공|졸업\s*잔여학점)', x)]; gone = special(result); left_ = special(after[0]) if after else gone      # [12-26 rev27] 교양 잔여학점은 어느 교양으로나 채워지고, '지금 듣는 과목까지' 줄은 통과한 뒤의 빠진 것으로
        if gone: out['학점만이 아니라 그 안의 요건까지 모두 채우려면'] += ' — 아무 과목이나가 아니라 이것이 그 안에 들어 있어야 함: %s' % ', '.join(gone)
        out = {k: v.replace(', 기준을 채움', ', 학점 합계만 기준을 채움(그 안에 빠진 요건이 있음)') if isinstance(v, str) and (left_ if '지금 듣는 과목까지 통과' in k or '지금 듣는 과목을 모두 통과하고' in k else gone) else v for k, v in out.items()}
    if names and need is not None and _ANY.search(q) and _DONE_IF.search(q) and not _NOT_OURS.search(q) and not GSU._OTHER.search(q) and not (to_grad and GSU._need(result, '졸업학점') and GSU._need(result, '졸업학점')[0] > n):   # [12-26 F544] '아무 교양이나 1학점 들으면 되는 거야?'에 상관없는 상한을 들어 아니라고 답함 — 말한 학점으로 그 구분과 그 안의 요건이 모두 채워지고 정해진 과목·영역이 남지 않으면 어느 과목이든 됨(교양 구분은 그래프의 '채울 수 있는 구분')
        from . import grad_fill as F
        kinds = next((c.get('값') for i in GR.row_ids(kg).get('교양 잔여학점') or [] for c in kg.claims.get(i) or [] if c.get('관계') == '채울 수 있는 구분'), None) if name == '교양 학점' else None
        for k in [k for k in out if k.startswith('답') or k in ('지금까지 이수한 것에만 더하면', '지금 듣는 과목까지 통과하면')]:
            res = after[0] if after and '통과하' in k else result; must = GSU._need(res, name); lacks = F._lacks(res, name)
            if not must or not 0 < must[1] <= n or [x for x in lacks if not re.match(r'(?:교양\s*잔여학점|전공선택|최소전공|심화전공)', x)]: continue
            out[k] = '맞음(%s) — %s 과목이면 어느 것이든 됨. %s%s' % (name, '·'.join(kinds) if kinds else '전공선택' if name == '전공 학점' else names[0], out[k], '. 그 안에서 모자란 %s도 함께 채워짐' % ', '.join(lacks) if lacks else '')
            if res is result: out.pop('학점만이 아니라 그 안의 요건까지 모두 채우려면', None)
    if names and after and need is not None and now < need <= (then or 0) and _DONE_IF.search(q) and GSU._need(after[0], name) and not GSU._need(after[0], name)[1]:      # [12-26 F507] '전필 6학점만 더 들으면 돼?' — 모자란 6학점을 이미 듣고 있는데 더 들어야 한다고 답함
        from . import grad_fill as F
        miss = F._lacks(result, name)
        if not F._lacks(after[0], name): out = {AFTER_NOW if late else '답': '지금 듣는 과목을 모두 통과하면 %s%s 그것으로 기준과 그 안의 요건까지 모두 채워짐(%s + 지금 듣는 과목 %s = %s%s) — 지금 듣는 과목 말고 이 구분에서 더 들을 것은 없음' % (names[0], '은' if (ord(names[0][-1]) - 44032) % 28 else '는', g(now), g(then - now), g(then), end), '지금까지 이수한 것만 세면': '%s학점으로 %s학점 모자람%s' % (g(now), g(need - now), ' — %s(모두 지금 듣는 과목으로 채워짐)' % ', '.join(miss) if miss else '')}
    if not names and least and re.search(r'졸업\s*학점\S{0,2}\s*(?:다\s*)?(?:채|차|넘|되|돼)', q): out['합계 말고 그 안의 요건까지 모두 채우려면'] = '모자란 요건에 맞는 과목으로 최소 %s학점' % g(least)
    return out


_ITEM = {'전공필수': '전공필수 학점', '전공선택': '전공선택 학점', '기초교양': '기초교양 학점', '균형교양': '균형교양 학점', '확대교양': '교양 잔여학점', '교양잔여': '교양 잔여학점', '교양 잔여학점': '교양 잔여학점', '전공': '전공 학점', '교양': '교양 학점', '자유선택': '졸업 잔여학점', '졸업 잔여학점': '졸업 잔여학점', '졸업잔여': '졸업 잔여학점'}


def _plus_left(kg, q, result, after, n, item, late, std, grow):
    """[12-26 F372] 더 들은 뒤 졸업까지 남는 학점(또는 졸업 요건을 채우는지)을 구분마다의 기준으로. 학점 합계로 센 값과 같은 학생에게 남은 학점만 물었으면 None(앞의 짧은 꼴)."""
    from . import grad_fill as F
    g = G._num; grad = (bool(_GRAD_IF.search(q)) or (not item or bool(_NOT_OURS.search(q))) and bool(_DONE_IF.search(q)) and (_whole_said(q, kg) or bool(_NOT_OURS.search(q))) and not re.search(r'(?<!\d)130(?!\d)|총\s*(?:이수\s*)?학점|졸업\s*학점', q)) and not re.search(r'몇\s*학점|얼마|얼만', q); asks = grad or bool(re.search(r'남|부족|모자|필요|들어야|이수해야|채워야|졸업\s*까지', q)); cases = [result] + ([after[0]] if after else [])
    if not asks and not re.search(r'졸업\s*학점\S{0,2}\s*(?:다\s*)?(?:채|차|찰|넘|되|돼)|채워|충족', q): return None
    def one(res):
        parts = []; r = GSU.remain(kg, res, n, item, parts); had = (res.get('학점 합계') or {}).get('인정 학점')
        if r is None or had is None: return None
        low, alt, zero = r; way = '. ' + G.REST_NOTE if GSU.uses_over(kg, res, {item: n} if item else {}) else ''; add = grow(res); gap = max(0, std - had - add); sums = '%s + %s = %s학점' % (g(had), g(add), g(had + add)); now = GSU.remain(kg, res)[0]
        own = next((k for k, x in _SUM_KEYS.values() if x == item), None) if item else None; has = (res.get('학점 합계') or {}).get(own) if own else None; line = next((r['기준'] for r in res.get('요건별') or [] if r['요건'] == item), None)
        gone = [c for c in kg.courses.values() if c['name'] in (next((r.get('빠진 과목') for r in res.get('요건별') or [] if r['요건'] == '전공필수 과목'), None) or []) and (c['attrs'].get('credits') or 0)] if item in ('전공 학점', '전공필수 학점') else []; must = '' if not gone else '(빠진 전공필수 %s 포함)' % '·'.join(c['name'] for c in gone) if sum(c['attrs']['credits'] for c in gone) <= n else '(빠진 전공필수부터)'
        fit = ('%s %s학점%s을 더 들은 뒤에' % (item.split(' 학점')[0], n, must) if has is None or not line else '%s %s학점%s을 더 들어 이미 이수한 %s학점 + 더 들을 %s학점 = %s학점(기준 %s)이 된 뒤에' % (item.split(' 학점')[0], n, must, g(has), n, g(has + n), re.sub(r'\([^()]*\)', '', str(line)).strip())) if item else '모자란 요건에 맞는 과목으로만 %s학점을 더 듣는다고 볼 때' % n; more = ' + 0학점 필수 과목 %s' % '·'.join(zero) if zero else ''; made = ' + '.join(parts) if item and parts and sum(float(re.search(r'([\d.]+)학점$', x)[1]) for x in parts) == float(low) else ''; inside = [x for x in (made, '기준을 넘긴 교양·전공이 졸업 잔여학점에 들어간다면 %s학점 — 들어가는지는 원문이 정하지 않음' % g(alt) if alt != low else '') if x]; opened = '(%s)' % '. '.join(inside) if inside else ''      # [12-26 F377] '전공 6학점 더 들으면 졸업돼?'에 졸업 잔여학점은 채워진다고 답함 — 무엇이 남는지도 함께
        if grad:
            if low: s = '아직 모두 채우지는 못함 — %s 최소 %s학점%s%s이 남음' % (fit, g(low), opened, more)
            elif zero: s = '%s 학점은 모두 채워지지만 0학점 필수 과목 %s도 이수해야 확인한 요건이 모두 채워짐(아무 과목이나 %s학점이 아님)' % (fit, '·'.join(zero), n)
            else: s = '모자란 요건에 맞는 과목으로 들어야 확인한 요건이 모두 채워짐(아무 과목이나 %s학점이 아님)' % n if now else '확인한 요건은 이미 모두 채움'
        else: s = '졸업까지 최소 %s학점%s%s 남음 — %s 구분마다의 기준까지 모두 채우는 데 남는 학점' % (g(low), opened, more, fit) if low else ('0학점 필수 과목 %s만 남음 — %s' % ('·'.join(zero), fit) if zero else '남는 학점 없음 — %s' % fit)
        return s + way, '%s — 졸업학점 %s학점%s' % (sums, std, '에 %s학점 모자람' % g(gap) if gap else '을 채움') + ('. 졸업까지 남는 학점은 이 값이 아니라 위의 답' if low > gap else '') if grad or not (gap and low > gap) else '', low == gap and not (zero and not low)
    got = [one(r) for r in cases]
    if any(x is None for x in got) or not grad and all(same for _s, _t, same in got): return None
    told = [s for s, _t, _same in got]; sums = [t for _s, t, _same in got]; out = {'답': told[0]} if len(told) == 1 or told[0] == told[-1] else {'답(지금 듣는 과목을 모두 통과하고 그 뒤에 더 들으면)': told[1], '지금까지 이수한 것에만 더하면': told[0]} if late else {'답(지금까지 이수한 것에 더하면)': told[0], '지금 듣는 과목까지 통과하면': told[1]}
    base = after[0] if after and late else result; parts = F._left(base)
    if all(sums): out['학점 합계만 세면'] = sums[0] if len(set(sums)) == 1 else '지금까지 이수한 것에 더하면 %s / 지금 듣는 과목까지 통과하면 %s' % tuple(sums[:2])
    if parts: out['더 듣기 전에 모자란 요건%s' % ('(지금 듣는 과목을 모두 통과한 뒤)' if base is not result else '')] = '최소 %s학점 — %s' % (g(GSU.remain(kg, base)[0]), F._show(parts))      # [12-26 F377] 답 줄 끝의 '지금은 최소 9학점이 모자람'을 더 들은 뒤의 값으로 섞어 씀
    return out


def _total_if(kg, user, result, courses):
    """[12-25 F183] '(3학년 때 전공 뭐 들어야 해? →) 다 들으면 전공 몇 학점 돼?': 조회한 과목들의 학점 합에 이미 딴 전공 학점을 더한 값. 합만 주자 지금까지 딴 학점을 빼고 답함."""
    q = user.get('그래프 조회') or {}; rows = q.get('결과 값에 든 과목') or []; by = {n['attrs'].get('code'): n for n in kg.courses.values()}
    nodes = [by[r['학수번호']] for r in rows if isinstance(r, dict) and r.get('학수번호') in by]; now = (result.get('학점 합계') or {}).get('전공')
    if not nodes or len(nodes) != q.get('결과 값에 든 과목 수') or now is None or result.get('결론') == '판정하지 않음' or any(not str(n['attrs'].get('classification') or '').startswith('전공') for n in nodes): return {}
    new = [n for n in nodes if not _passed(kg, n, courses)]; plus = sum(n['attrs'].get('credits') or 0 for n in new)
    return {'조회한 과목을 모두 이수하면 학생의 전공 학점': '%s학점 = 지금 %s학점 + 그 과목들 가운데 아직 이수하지 않은 %d과목 %s학점(기준 78학점 이상)'.replace('78', str((re.search(r'\d+', str(next((r.get('기준') for r in result.get('요건별') or [] if r['요건'] == '전공 학점'), ''))) or ['78'])[0])) % (G._num(now + plus), G._num(now), len(new), G._num(plus))}


def _from_year(node):
    """편성 학년의 가장 낮은 학년('2.3.4' → 2, '전' → 1). [12-25 F200] 학년이 여럿인 현장실습을 늘 '그 뒤'로 보내던 것."""
    years = re.findall(r'\d', str(node['attrs'].get('year') or '')); return min(map(int, years)) if years else 1


_SUGGEST = re.compile(r'추천|(?:들으면|듣는\s*게|듣는\s*거|고르면)\s*(?:제일\s*|더\s*)?(?:좋|낫|나을|괜찮)|(?:뭐|뭘|무슨\s*과목|어떤\s*과목|무엇)\s*(?:을\s*)?(?:들을까|듣지|들어볼까)|들을\s*만한|뭐가\s*(?:좋|나아|낫)')


def _suggest(kg, user, result, courses, asked):
    """[12-25 F187] '전선 뭐 들으면 좋을까': 추천 기준이 자료에 없다고만 답함 — 순위는 정할 수 없어도 모자란 학점과 아직 이수하지 않은 과목을 열리는 학기로 나눠 후보로 줄 수 있다."""
    rows = (asked or {}).get('요건') or {}
    if result.get('결론') in (None, '판정하지 않음') or not rows or not _SUGGEST.search(user.get('질문') or ''): return {}
    out = {'어느 과목이 더 좋은지': '난이도·진로·강의 평가가 원문에 없어 순위는 정할 수 없음 — 모자란 요건에 들어가고 아직 이수하지 않은 과목을 후보로 알려 주면 됨'}
    got = GF._terms(courses, (result.get('범위') or {}).get('입학연도'))
    if got and got[4] and any(n in rows for n in ('전공선택 학점', '전공 학점')):
        n, label = got[1], got[4][1]; pool = [c for c in kg.courses.values() if c['attrs'].get('classification') == '전공선택' and _state_of(kg, c, courses) == '아직 이수하지 않음']
        first = lambda c: _opens(c, n[1]) and _from_year(c) <= int(label[0]); say = lambda c: '%s %s학점(%s)' % (c['name'], G._num(c['attrs'].get('credits') or 0), GF._offered(c))
        parts = {'그다음 정규 학기(%d-%d학기, %s)에 열리는 것' % (*n, label): [say(c) for c in pool if first(c)], '그 뒤 정규 학기에 열리는 것': [say(c) for c in pool if not first(c) and _opens(c, 1) is not None], '계절학기 등에 열리는 것': [say(c) for c in pool if _opens(c, 1) is None]}
        out['아직 이수하지 않은 전공선택'] = {k: v for k, v in parts.items() if v} or '없음'
    return {'들을 과목의 후보': out}


_NEXT_WHAT = re.compile(r'(?:다음|담)\s*학기\S{0,2}\s*(?:뭐|뭘|무엇|무슨|어떤)')   # [12-25 F215]
_SOON = re.compile(r'(?:제일|가장)\s*(?:빨리|먼저)|(?:뭐|무엇|뭘|어떤\s*(?:거|것|과목))\s*부터')


def _no_more(kg, user, result, asked, after):
    """[12-25 F214] '더 들을 거 있어?': 확인한 요건을 모두 채운 학생에게 '졸업 가능 여부는 정하지 않음'이라고만 답함 — 더 들을 것이 없다는 것이 물은 답."""
    full = lambda r: str(r.get('결론')).startswith('확인한 요건은 모두 충족') and (r.get('모든 요건을 채우는 데 더 들어야 할 학점') or {}).get('최소') == 0   # 잔여학점처럼 원문이 정하지 않아 모자랄 수 있으면 아님
    if (asked or {}).get('요건') or not re.search(r'더\s*(?:들을|들어야|이수할|이수해야|채울|채워야|필요)', user.get('질문') or '') or not (full(result) or after and full(after[0])): return {}
    return {'더 들어야 하는 과목·학점': '없음 — %s확인한 졸업 요건을 모두 채움(졸업인증·평점처럼 확인하지 못한 요건은 따로 있음)' % ('' if full(result) else '지금 듣는 과목을 모두 통과하면 ')}


def _soon(kg, sel, user, result, courses, asked=None, after=None):
    """[12-25 F190] '(남은 전필) 제일 빨리 들을 수 있는 건?'에 편성 학년이 가장 빠른 것 하나만, '복학하면 뭐부터 들어야 해'에 순서를 정한 규정이 없다고만 답함 — 그다음 정규 학기에 열리는 남은 전공필수와 모자란 교양 요건."""
    q = user.get('질문') or ''; what = bool(_NEXT_WHAT.search(q)) and not wanted(sel) and not sel.get('courses') and not (asked or {}).get('요건')
    if result.get('결론') in (None, '판정하지 않음') or not (_SOON.search(q) or what): return {}
    got = GF._terms(courses, (result.get('범위') or {}).get('입학연도'))
    if not got: return {}
    n, label = got[1], got[4]; left = [c for c in kg.courses.values() if c['attrs'].get('classification') == '전공필수' and _state_of(kg, c, courses) == '아직 이수하지 않음']
    ok = lambda c: bool(_opens(c, n[1])) and (not label or not str(c['attrs'].get('year')).isdigit() or int(c['attrs']['year']) <= int(label[1][0])); say = lambda c: '%s(편성 %s)' % (c['name'], GF._offered(c))
    out = {'그다음 정규 학기(이어서 다니면 %d-%d학기%s)에 들을 수 있는 남은 전공필수' % (*n, ', ' + label[1] if label else ''): [say(c) for c in left if ok(c)] or '없음'}
    if any(not ok(c) for c in left): out['그 뒤에 열리는 남은 전공필수'] = [say(c) for c in left if not ok(c)]
    if what and not _SOON.search(q):   # [12-25 F215] '다음 학기에 뭐 들어야 돼?'에 지금 듣는 졸업논문을 다음 학기 과목이라고 함 — 지금 듣는 과목을 통과한 뒤에도 모자란 것
        from .grad_short import least
        gap = lambda r: '빠진 영역 ' + ', '.join(r['빠진 영역']) if r.get('빠진 영역') else r['기준'] if ' 가운데 ' in str(r.get('기준')) else '자유선택 교과목 %s학점' % G._num(least(r) or r['부족']) if r['요건'] == '졸업 잔여학점' else '%s학점' % G._num(r['부족']) if r.get('부족') else '빠진 과목 ' + ', '.join(r['빠진 과목']) if r.get('빠진 과목') else '이수 기록 없음'
        lack = {r['요건']: gap(r) for r in (after[0] if after else result).get('요건별') or [] if (r['결과'] == '부족' or least(r)) and not re.match(r'전공필수|졸업학점|전공 학점', r['요건'])}
        out['지금 듣는 과목을 모두 통과한 뒤에도 모자란 요건' if after else '모자란 요건'] = lack or '없음'
        if any(_state_of(kg, c, courses) == '지금 듣는 중' for c in kg.courses.values() if c['attrs'].get('classification') == '전공필수'): out['지금 듣고 있는 전공필수(통과하면 다시 들을 필요 없음)'] = [c['name'] for c in kg.courses.values() if c['attrs'].get('classification') == '전공필수' and _state_of(kg, c, courses) == '지금 듣는 중']
    elif not sel.get('courses'):
        lack = {r['요건']: ('빠진 영역 ' + ', '.join(r['빠진 영역']) if r.get('빠진 영역') else '부족 %s학점' % G._num(r['부족']) if r.get('부족') else '이수 기록 없음') for r in result.get('요건별') or [] if r['결과'] == '부족' and not re.match(r'전공|졸업|교양 잔여', r['요건'])}
        if lack: out['모자란 교양 요건'] = lack
    out['듣는 순서'] = '먼저 들어야 하는 순서를 정한 규정은 원문에 없음 — 그 학기에 열리고 모자란 요건에 들어가는 과목을 후보로 알려 주면 됨'
    return {'먼저 들을 수 있는 과목': out}


def _leave(kg, user, result):
    """[12-25 F191] '지금 휴학해도 졸업에 지장 없어?'에 요건이 모자라니 지장이 있다고 답함 — 모자란 것은 휴학 때문이 아님."""
    if result.get('결론') in (None, '판정하지 않음') or not re.search(r'휴학|복학', user.get('질문') or ''): return {}
    rule = next((n['name'] for n in kg.nodes.values() if n['kind'] == '규정' and '복학생' in n['name']), None)
    if not rule: return {}
    return {'휴학·복학과 졸업 요건': {'휴학하면 졸업 요건이 달라지는지': '달라지지 않음 — 이수한 학점과 모자란 요건이 휴학 전과 같고, 복학한 뒤에 이어서 채우면 됨', '적용 교육과정(학사담당자 확인)': rule,
        '휴학할 수 있는 기간, 졸업까지의 기한, 졸업이 늦어지는지': '원문·담당자 답변에 없음'}}


MANY_KEY = '졸업까지 더 들어야 하는 과목 수'


_FREE_TOO = '. 0학점 전공필수 %s은(는) 이 과목 수에 들지 않으므로 이와 따로 이수해야 함'   # [12-27 F549] 칸을 따로 두자 바로 앞의 '그 안에 꼭 들어가야 하는 것'에 섞어 '졸업논문도 이 안에 들어 있습니다'라고 함


def _sum_said(got, need):
    """'최소 9과목(25학점) = 교양 1과목(1학점) + 전공 5과목(15학점) + 자유선택 3과목(9학점). 구분끼리 겹치지 않아 …'. 구분마다 나눌 수 없으면(got 없음) 전체를 3학점으로 나눈 수."""
    if not got: return '최소 %d과목(%s학점). 한 과목이 여러 요건을 함께 채우므로 요건마다 모자란 학점을 더한 값이 아님' % (-(-need // 3), G._num(need))
    return '최소 %d과목(%s학점)%s 모든 요건을 채우는 수이고, 요건마다 모자란 학점은 이 안에 들어 있어 따로 더하지 않음' % (got[0], G._num(need), ' = %s. 구분끼리 겹치지 않아 이 합이' % ' + '.join(got[1]) if len(got[1]) > 1 else ', 모두 %s.' % got[1][0].rsplit(' ', 1)[0])


def _buckets(kg, base, cut=0):
    """[12-27 F549] 모든 요건을 채우는 데 드는 학점을 서로 겹치지 않는 세 구분(교양·전공·자유선택)의 3학점짜리 과목 수로 → (과목 수, 구분마다의 글, 그 안에 꼭 들어가야 하는 전공필수, 꼭 들어가야 하는 교양) 또는 None.
    '부족한 거 싹 다 맞추려면 몇 과목이나 더 들어야 될까?'에 최소 9과목을 주고도 바로 아래의 부족 목록(졸업학점 25·전공 15·전공필수 3·전공선택 12 …)을 모두 더해 23과목이라고 함 — 목록의 요건은 서로를 담고 있어 더할 수 없다. 더해도 되는 것은 이 세 구분뿐.
    구분마다 따로 올림한다(교양 7·자유선택 4학점은 3과목·2과목이지 11학점을 나눈 4과목이 아님) — 교양 안에서도 기초교양과 균형교양을 따로, 꼭 들어야 하는 교양 과목은 그 과목의 실제 학점으로(미래설계 1·대학영어 2학점을 3학점으로 세면 1과목 적게 나옴). cut = 자유선택 가운데 기준을 넘긴 학점으로 채워질 수 있는 몫 — 그때는 교양·전공을 3학점씩 들어 넘치는 학점도 자유선택에 들어감(교양은 최대 인정 학점까지)."""
    parts, rows = [], {r['요건']: r for r in base.get('요건별') or []}
    if not GSU.remain(kg, base, 0, None, parts) or not parts: return None
    free = {c['name'] for c in kg.courses.values() if not c['attrs'].get('credits')}; need = [x for x in (rows.get('전공필수 과목') or {}).get('빠진 과목') or [] if x not in free]
    basic = ['%s(%s)' % (n, rows[n].get('기준')) for n in GF.PARTS['기초교양 학점'] if (rows.get(n) or {}).get('결과') == '부족']; areas = ['%s 영역 1과목' % x for x in (rows.get('균형교양 영역') or {}).get('빠진 영역') or []]
    up = lambda item, few: max(int(-(-((GSU._need(base, item) or (0, 0))[1]) // 3)), len(few)); least = {'교양': up('기초교양 학점', basic) + up('균형교양 학점', areas), '전공': len(need)}; total, said, spare = 0, [], 0
    must = [max([float(c['attrs'].get('credits') or 0) for c in kg.courses.values() if c['name'] in str(rows[n].get('기준'))] or [3]) for n in GF.PARTS['기초교양 학점'] if (rows.get(n) or {}).get('결과') == '부족'] + [3] * len(areas)   # [12-27 F549] 꼭 들어야 하는 교양 과목의 학점
    room = lambda name, v: float('inf') if name == '전공' or not kg.by_role('credit_cap') else max(0, kg.nodes[kg.by_role('credit_cap')]['attrs'].get('value') - ((base.get('학점 합계') or {}).get('교양 이수') or 0) - v)
    for part in parts:
        name, v = re.fullmatch(r'(.+) (\d+(?:\.\d+)?)학점', part).groups(); v = float(v) if '자유선택' not in name else max(0, float(v) - cut - spare)
        k = max(int(-(-v // 3)), least.get(name, 0), len(must) + int(-(-max(0, v - sum(must)) // 3)) if name == '교양' else 0); total += k; spare += min((sum(must) + 3 * (k - len(must)) if name == '교양' else 3 * k) - v, room(name, v)) if name in least else 0   # [12-27 F549]
        if k: said.append('%s %d과목(%s학점)' % ('자유선택' if '자유선택' in name else name, k, G._num(v)))
    return total, said, need, basic + areas


_AHEAD = re.compile(r'앞으로[^?]{0,14}몇\s*(?:과목|개)[^?]{0,8}(?:들어야|들으면|이수|필요|채워야|남)')   # [12-27 F549] '앞으로 몇 과목 들어야 졸업해?'
_AHEAD_NOT = re.compile(r'(?<![A-Za-z])F(?![A-Za-z])|에프|낙제|떨어|재수강|졸업\s*(?:작품|논문|인증|시험|생)|씩|들었는지')   # [12-27 F549] '앞으로 몇 과목 F 받으면 …'·'졸업논문 쓰려면 앞으로 몇 과목 …'은 졸업까지 남은 과목 수가 아님
_COUNT_REQ = re.compile(r'요건[^?]{0,8}몇\s*(?:개|가지)|몇\s*(?:개|가지)[^?]{0,6}요건|(?:부족한|못\s*채운)\s*(?:요건|거|게|것)[^?]{0,6}몇\s*(?:개|가지)(?!\s*(?:더\s*)?(?:들|이수|채))')   # [12-27 F549] 과목이 아니라 요건의 개수
_SUM_ONLY = re.compile(r'까지만|합계|총\s*학점|130')   # [12-27 F549] 졸업학점 합계만 물은 말


_COUNT_LEFT = re.compile(r'(?:채워야|들어야|이수해야|남은|남았)[^?.!]{0,12}과목\s*(?:갯수|개수|수)(?![가-힣]{2})')   # [12-27 F595] '남은 학기동안 채워야될 과목갯수 대충이라도 뽑아줘'에 편성표에서 안 들은 과목을 모두 셈


def _how_many(kg, user, result, asked, after=None):
    """[12-25 F188] '전선은 몇 과목 더 들으면 돼?'에 남은 학점만 답함 — 학점을 과목 수로도. [F199] 묶는 요건은 합계 부족이 아니라 그 안의 요건까지 채우는 최소 학점으로."""
    q = user.get('질문') or ''; rows = (asked or {}).get('요건') or ({'졸업학점': 1} if '졸업 전체' in (asked or {}) else {}); got, needs = {}, {}   # [12-25 F213]
    whole = '졸업' in q and (list(rows) == ['졸업 잔여학점'] and not re.search(r'잔여|자유|자선', q) or list(rows) == ['졸업학점'] and '학점' not in q and not _SUM_ONLY.search(q))   # [12-25 F243 · 12-27 F549] 졸업까지를 물었지 그 요건 하나를 물은 것이 아님
    if whole: rows = {'졸업학점': 1}
    if _COUNT_REQ.search(q): return {}   # [12-27 F549]
    terms_ = bool(re.search(r'몇\s*학기', q) and re.search(r'걸|채우|채워|필요', q))   # [12-25 F188] '전공 78 채우려면 몇 학기 걸려?'
    if not terms_ and (not re.search(r'몇\s*(?:과목|개)|과목\s*(?:갯수|개수|수)(?![가-힣]{2})', q) or not (_COUNT_LEFT.search(q) or _NOT_YET.search(q) or re.search(r'더|모자라|부족', q) or _AHEAD.search(q) and not _AHEAD_NOT.search(q) and (whole or '졸업' in q and '졸업 전체' in (asked or {})))): return {}   # [12-27 F549]
    least = result.get('구분마다 더 들어야 하는 최소 학점') or {}; alt = (result.get('모든 요건을 채우는 데 더 들어야 할 학점') or {}).get('넘긴 학점이 잔여학점에 들어간다면')
    none = {c['name'] for c in kg.courses.values() if c['attrs'].get('classification') == '전공필수' and not c['attrs'].get('credits')}; zero = ', '.join(x for r in (after[0] if after else result).get('요건별') or [] if r['요건'] == '전공필수 과목' for x in r.get('빠진 과목') or [] if x in none)   # [12-25 F286] 지금 듣는 졸업논문은 따로 들어야 하는 과목이 아님
    for r in result.get('요건별') or []:
        name, lack = r['요건'], r.get('부족') or 0
        if name not in rows or not name.endswith('학점') or name.startswith('전공필수'): continue
        need = max(lack, least.get(name) or 0)
        if not need: continue
        needs[name] = need; text = '%s학점 부족' % G._num(need) if need == lack else '합계만 보면 %s | 그 안의 요건까지 모두 채우려면 최소 %s학점 더 필요(요건마다 따로 채워야 함)' % ('%s학점 부족 → 3학점짜리 과목으로 %d과목' % (G._num(lack), -(-lack // 3)) if lack else '이미 채움', G._num(need))   # [12-25 F288] 두 값을 함께 — 한쪽만 주자 '졸업학점 몇 과목'에 1과목으로 채워지는 합계를 말하지 않음
        many = _buckets(kg, result) if name == '졸업학점' and need != lack else None   # [12-27 F549] 요건까지 모두 채우는 과목 수는 구분마다 올림
        got[name] = '%s → 3학점짜리 과목으로 %d과목(과목의 학점이 다르면 달라짐)' % (text, many[0] if many else -(-need // 3)) + ('. 0학점 전공필수 %s은(는) 따로 이수' % zero if name == '졸업학점' and zero else '') \
            + ('. 기준을 넘긴 교양·전공 학점이 졸업 잔여학점에 들어간다면 %s학점(들어가는지는 원문이 정하지 않음)' % G._num(alt) if name == '졸업학점' and alt not in (None, need) else '')
    if got and terms_:
        most = max(needs.values()); per = lambda k: '한 학기에 %d과목(%d학점)씩이면 %d학기' % (k, 3 * k, -(-most // (3 * k)))
        return {'모자란 학점을 과목 수와 학기로': {**got, '학기로 치면(가장 많이 모자란 %s학점 기준)' % G._num(most): ', '.join(per(k) for k in (2, 3, 4, 5)), '한 학기에 들을 수 있는 학점의 상한': '원문에 없음'}}
    if list(got) == ['졸업학점'] and (whole or not (asked or {}).get('요건')):   # [12-25 F233] 졸업 전체를 과목 수로 물음 — 답이 되는 값을 앞에, 요건별 부족을 더하지 않게
        need = needs['졸업학점']; both = alt not in (None, need); then = ((after[0] if after else {}).get('모든 요건을 채우는 데 더 들어야 할 학점') or {}).get('최소')
        if then is not None:   # [12-25 F286] 지금 듣는 과목이 있으면 통과한 뒤가 '더 들어야 하는' 것
            must = [x for r in after[0].get('요건별') or [] if r['요건'] == '전공필수 과목' for x in r.get('빠진 과목') or []]
            now, rest = _buckets(kg, result), _buckets(kg, after[0]) if then else None; into = lambda g: ['전공필수 ' + ', '.join(g[2])] * bool(g[2]) + g[3]   # [12-27 F549]
            say = _sum_said(rest, then) + '. 3학점짜리 과목으로 셈 — 과목의 학점이 다르면 달라짐' + (_FREE_TOO % zero if zero else '') if then else '0과목' if not must else '학점으로는 0과목'
            return {MANY_KEY: {'답(지금 듣는 과목을 모두 통과하면)': say, **({'그 안에 꼭 들어가야 하는 것': into(rest)} if rest and into(rest) else {}), **({'그래도 남는 전공필수': must} if must and not then else {}),
                '지금 듣는 과목을 빼고 이수한 것만으로 세면': '최소 %d과목(%s학점)' % (now[0] if now else -(-need // 3), G._num(need))}}
        lack = next((r.get('부족') or 0 for r in result.get('요건별') or [] if r['요건'] == '졸업학점'), 0)
        got_ = _buckets(kg, result); many = got_[0] if got_ else -(-need // 3); less = _buckets(kg, result, need - alt) if both else None; inside = ['전공필수 ' + ', '.join(got_[2])] * bool(got_[2]) + got_[3] if got_ else []
        return {MANY_KEY: {'답(3학점짜리 과목으로 셈)': _sum_said(got_, need) + '. 과목의 학점이 다르면 달라짐' + (_FREE_TOO % zero if zero else ''),
            **({'그 안에 꼭 들어가야 하는 것': inside} if inside else {}),
            **({'졸업학점 합계만 채우려면(그 안의 요건은 따로 남음)': '%d과목(%s학점 부족)' % (-(-lack // 3), G._num(lack))} if lack and -(-lack // 3) != many else {}),   # [12-25 F288]
            **({'기준을 넘긴 교양·전공 학점이 졸업 잔여학점에 들어간다면(들어가는지는 원문이 정하지 않음)': '최소 %d과목(%s학점)' % (less[0] if less else -(-alt // 3), G._num(alt))} if both else {})}}
    if got and after:   # [12-25 F286]
        rest, more = {r['요건']: r for r in after[0].get('요건별') or []}, after[0].get('구분마다 더 들어야 하는 최소 학점') or {}
        for name in list(got):
            then = max((rest.get(name) or {}).get('부족') or 0, more.get(name) or 0)
            if then != needs[name]: got[name] = '지금 듣는 과목을 모두 통과하면 %s | 이수한 것만으로는 %s' % ('더 들을 과목 없음' if not then else '%s학점 더 필요 → 3학점짜리 과목으로 %d과목' % (G._num(then), -(-then // 3)), got[name])
    return {'모자란 학점을 과목 수로': got} if got else {}


def _hearing(kg, sel, user, courses, asked):
    """[12-25 F185] '지금 듣는 과목들 다 어디로 들어가?' — 짧은 줄로. 값표의 긴 줄을 옮기다 메모 칸 글자 제한에 걸려 과목 하나가 빠짐."""
    now = [c for c in courses if not (c.get('성적') or '').strip()]
    if asked or not now or len(now) > 12 or re.search(r'통과|패스|면(?:\s|[?？.,]|$)', user.get('질문') or '') or sel.get('nodes') or sel.get('courses') or not re.search(r'(?:지금|이번|요번|현재)\s*(?:학기\S{0,2}\s*)?(?:듣(?:는|고)|수강\s*(?:중|하는|하고))|(?:뭐|뭘|무엇|무슨\s*과목)\S{0,2}\s*(?:듣고|수강하고)\s*있|듣는\s*(?:중|과목|거|것)|수강\s*중|몇\s*(?:학점|과목|개)\S{0,2}\s*(?:듣고\s*있|듣는|신청\s*(?:한|했))|신청\s*(?:한\s*)?학점', user.get('질문') or '') or re.search(r'(?:듣는|수강\s*(?:중인|하는))\s*(?:과목|거|것)?\S{0,2}\s*(?:말고|빼고|외에|이외|제외)', user.get('질문') or ''): return {}   # [12-25 F212] '지금 수강 가능한 과목'·'듣는 거 말고'
    return {'지금 듣는 과목(%d과목 %s학점)과 들어가는 구분' % (len(now), G._num(sum(c.get('학점') or 0 for c in now))): {**({'답': '%d과목 %s학점' % (len(now), G._num(sum(c.get('학점') or 0 for c in now)))} if re.search(r'몇\s*(?:학점|과목|개)|학점\s*(?:총\s*)?몇|얼마', user.get('질문') or '') else {}), **{'%s %s학점' % (c.get('과목명'), G._num(c.get('학점') or 0)): c.get('이수구분') or '구분 표시 없음' for c in now}}}


_LEVEL_LEFT = re.compile(r'안\s*들|못\s*들|안\s*한|못\s*한|빠진|빠졌|빼먹|놓친|놓쳤|밀린|남은|남았')


_NOT_TAKEN = '에 편성된 전공 과목 가운데 이수하지 않은 것'
_KIND_TOO = re.compile(r'(?:전공\s*필수|전필|전공\s*선택|전선)\s*(?:과목)?\s*(?:까지(?!\s*만)(?!\s*(?:는|은)?\s*(?:(?:다|모두|전부|싹)\s*)?(?:들었|들은|이수했|이수한|했|한\s*(?:상태|거)|끝냈|끝낸|채웠|채운))|도\s*(?:같이|함께|포함))')
_OTHER_LEVEL = re.compile(r'말고|빼고|빼면|제외|이외|외에|다른\s*(?:학년|학기)')
_COLUMN = re.compile(r'학수\s*번호|과목\s*(?:번호|코드)|코드|영어|영문|이론|실기|실습\s*시간|시수|시간|능력|역량|표시|※')   # 목록에 없고 조회 행에만 있는 칸   # [12-27 F581] '전선까지 다' — 그 구분도 넣어서 모두라는 말(그 구분만이 아님)
_CALC = re.compile(r'학점|채우|채워|충족|넘[어으나는]|(?:다|모두|전부)\s*(?:들으면|듣고|듣는다면|이수하면)|(?<!\d)\d{2,3}(?!\d)|제일|가장')   # [12-27 F550] 목록이 답이 아니라 과목의 학점을 더하거나 견주어야 하는 말
_BUT_HEARD = re.compile(r'(?:안|못)\s*들은\s*(?:거|것|과목|건)?\s*(?:말고|빼고|제외)')   # [12-27 F550] '안 들은 거 말고 들은 것만'


_NOT_HAD = re.compile(r'(?:이수|수강)하지\s*(?:않|못)|듣지\s*(?:않|못)|미이수|안\s*들|남은')


_EITHER = re.compile(r'(?:들었든|이수했든|듣든)\s*(?:지\s*)?(?:안|못|말)\s*(?:들었든|이수했든|했든|듣든|들었던|든|았든)|(?:이수|수강)\s*여부\S{0,2}\s*(?:상관|관계)\s*없')   # [12-27 F592] '내가 들었든 안들었든 2학년 전공과목 싹다 보여줘'에 안 들은 것만 보여 줌


def _level_left(kg, sel, user, result, courses):
    """[12-25 F184] '1학년 때 들어야 하는데 안 들은 거 있어?'·'3학년 과목 중에 빠진 거': 그 학년에 편성된 전공 과목 가운데 이수하지 않은 것."""
    q = user.get('질문') or ''; full = str(user.get('질문 풀이') or '')
    if not _LEVEL_LEFT.search(q) and re.search(r'그\s*중|이\s*중|거기', q) and _NOT_HAD.search(full): q = full.replace('이수하지 않은', '안 들은').replace('편성된', '편성')   # [F321] '(아직 안 들은 전선) 그중에 3학년 1학기에 열리는 거는?'
    own_term = set(re.findall(r'(?<!학년 )(?<!학년)([12])\s*학기', q)); placed = set(re.findall(r'([1-4])\s*학년\s*([12])\s*학기', full))   # [12-27 F593] '(저 이번에 3학년 올라갑니다) 1학기 전공 중에서 제가 안 들은 과목들이 뭔가요?' — 풀이가 학년을 하나로 정했고 학기가 질문과 같을 때
    at = full if not re.search(r'[1-4]\s*학년|(?:다음|이번|지난|저번)\s*학기|\d{2,4}\s*[-년]', q) and len(placed) == 1 and own_term == {next(iter(placed))[1]} and _NOT_HAD.search(q) and _NOT_HAD.search(full) and not _OTHER_LEVEL.search(q) and not _CALC.search(q) else full if not re.search(r'[1-4]\s*학년', q) and re.search(r'(?:그|이|저|같은|해당)\s*(?:학기|학년)|(?:그|이)\s*중|거기', q) and _NOT_HAD.search(full) and not _OTHER_LEVEL.search(q) and not _CALC.search(q) else q   # [12-27 F581] '(3-1에 전필 뭐뭐있지) 그학기 전공중에 나 아직 안한거 전선까지 다 말해줘' — 학년·학기는 풀이가 적은 것으로
    years = list(dict.fromkeys(re.findall(r'([1-4])\s*학년\s*(?:[12]\s*학기\s*)?(?:때|에|과목|거|꺼|것|전공|전필|전선|편성|수업|동안)', at))); terms_ = set(re.findall(r'[1-4]\s*학년\s*([12])\s*학기', at)); both = [k for k, p in (('전공필수', r'전공\s*필수|전필'), ('전공선택', r'전공\s*선택|전선')) if re.search(p, q)]; only = both[0] if len(both) == 1 and not _KIND_TOO.search(q) else None   # [12-25 F314] '3학년 1학기 전선 중에 안 들은 거'
    if len(years) != 1 or sel.get('courses') or _BUT_HEARD.search(q) or not _LEVEL_LEFT.search(q) or re.search(r'이상|이하|까지', _KIND_TOO.sub(' ', q)) or result.get('결론') in (None, '판정하지 않음'): return {}
    y, kinds, whole = years[0], {}, False; either = _EITHER.search(q)
    for c in kg.courses.values():
        a = c['attrs']
        if len(terms_) == 1 and not _opens(c, int(next(iter(terms_)))): continue   # [F314]
        if str(a.get('year')) != '전' and y not in str(a.get('year')).split('.'): continue   # [12-25 F201] 여러 학년 편성(심층상담 '전', 현장실습 '2.3.4')도
        whole = a.get('classification') == '전공필수' or whole
        if _passed(kg, c, courses) and not either: continue
        hit = GR._find(kg, c, courses); state = ', 이수함' if either and _passed(kg, c, courses) else ', 지금 듣는 중' if any(not (h.get('성적') or '').strip() for h in hit) else ', 들었지만 학점을 얻지 못함' if hit else ''
        kinds.setdefault('전공필수' if a.get('classification') == '전공필수' else '전공선택', []).append('%s(%s%s%s)' % (c['name'], '' if str(a.get('year')) == y else '전 학년 편성, ' if a.get('year') == '전' else '%s학년 편성, ' % str(a['year']).replace('.', '·'), str(a.get('term')).replace('하계동계', '하계·동계') + '학기', state))
    head = '%s학년%s%s' % (y, ' %s학기' % next(iter(terms_)) if len(terms_) == 1 else '', _NOT_TAKEN); many = {k: len(v) for k, v in kinds.items() if v and only in (None, k)}   # [12-27 F550] '4학년 전공중에 나 아직 안들은거 뭐있어'에 과목 16개를 받아 적고도 이수 내역과 다시 견주다 8개만 답함 — 몇 과목인지 프로그램이 세어 맨 앞에
    now = sum(x.endswith(', 지금 듣는 중)') for k in many for x in kinds[k])
    count = {'과목 수': '%d과목%s%s' % (sum(many.values()), ' = ' + ' + '.join('%s %d' % (k, many[k]) for k in ('전공필수', '전공선택') if k in many) if len(many) > 1 else '', ' — 이 가운데 지금 듣는 중 %d과목' % now if now else '')} if sum(many.values()) > 1 else {}
    if either: return {head.replace(_NOT_TAKEN, '에 편성된 전공 과목 전체(이수한 것까지)'): {**count, **{k: v for k, v in kinds.items() if only in (None, k)}}}   # [F592]
    if only: return {head: {**count, only: kinds.get(only) or '없음'}}   # [F314]
    return {head: {**count, '전공필수(모두 이수해야 함)': kinds.get('전공필수') or ('없음 — 모두 이수함' if whole else '없음 — 이 학년에 편성된 전공필수가 없음'), '전공선택(골라 듣는 과목 — 꼭 들어야 하는 것은 아님)': kinds.get('전공선택') or '없음 — 모두 이수함', '교양': '편성표에 학년이 적혀 있지 않음'}}


def _roadmap(kg, sel, result, courses):
    """[12-25 F181] '로드맵대로 들었는지 봐줘': 로드맵의 배치 학기를 성적표의 지금 학기까지로 끊어 견준다. 아직 때가 오지 않은 과목까지 안 들었다고 세던 것."""
    rows = [r.get('values') or {} for x in sel.get('nodes') or [] for r in (kg.nodes.get(x) or {}).get('member_rows') or [] if '로드맵 배치 학년' in (r.get('values') or {})]
    if not rows or sel.get('courses') or result.get('결론') == '판정하지 않음': return {}   # 과목을 짚어 물은 질문('졸논은 언제 써')에는 붙이지 않음
    got = GF._terms(courses, (result.get('범위') or {}).get('입학연도')); last = got[3] if got else None
    if not last: return {}
    byname = {G._n(c['name']): c for c in kg.courses.values()}; done, open_, later, star = [], [], [], {}
    for r in rows:
        name = r.get('로드맵에 배치된 과목명') or ''; c = byname.get(G._n(name)); at = (int(r['로드맵 배치 학년']) - 1) * 2 + int(str(r.get('로드맵 배치 학기') or '1')[0])
        if not c: continue
        text = '%s(%s학년 %s%s)' % (name, r['로드맵 배치 학년'], r.get('로드맵 배치 학기'), ', 필수 표시 *' if r.get('로드맵의 필수 표시 기호') else '')
        now = any(not (h.get('성적') or '').strip() for h in GR._find(kg, c, courses))
        if r.get('로드맵의 필수 표시 기호'): star[name] = '이수함' if _passed(kg, c, courses) else ('지금 듣는 중' if now else '아직 이수하지 않음') + '(%s학년 %s 배치)' % (r['로드맵 배치 학년'], r.get('로드맵 배치 학기'))
        if _passed(kg, c, courses): done.append(at <= last[0])
        elif at > last[0]: later.append(text)
        else: open_.append(text + (' — 지금 듣는 중' if now else ''))
    return {'로드맵과 지금까지를 맞춰 본 것(성적표는 정규 학기로 %d번째 = %s까지)' % last: {
        '이 학기까지 로드맵에 배치된 과목': '%d과목 가운데 %d과목 이수' % (sum(done) + len(open_), sum(done)),
        '그 가운데 아직 이수하지 않은 것': open_ or '없음 — 이 학기까지는 로드맵에 배치된 과목을 모두 이수함',
        **({'필수 표시(*)가 있는 과목': star} if star else {}),
        '아직 때가 오지 않은 과목(안 들은 것으로 세지 않음)': '%d과목%s' % (len(later), ': ' + ', '.join(later) if later and len(later) <= 12 else ''),
        **({'로드맵보다 먼저 이수한 과목 수': '%d과목' % (len(done) - sum(done))} if len(done) > sum(done) else {})}}


def add(kg, sel, user, result, courses, asked):
    """물은 항목(asked)에 목록을 더해 돌려준다. 더할 것이 없으면 받은 그대로."""
    text = '%s %s' % (user.get('질문') or '', user.get('질문 풀이') or '')
    later, judged = bool(_NOT_YET.search(text)), result.get('결론') != '판정하지 않음'
    if not asked and not sel.get('nodes') and not sel.get('courses'):
        everything = any(isinstance(o, dict) and o.get('연산') == '과목 목록' and o.get('항목') == '전체' for o in sel.get('물은 것') or [])
        if not courses or _NOW.search(text) or not (everything or _LISTED.search(text) or (later and wanted(sel))): return asked
        if later and not judged: return {NOT_LEFT: _unknown(kg, result), **({TAKEN: taken(courses)} if _HEARD.search(_NOT_YET.sub(' ', text)) else {})}
        left = overview(kg, result, courses) if later else {}
        return {**({LEFT: left} if left else {}), **({TAKEN: taken(courses)} if not left or _HEARD.search(_NOT_YET.sub(' ', text)) else {})}
    if later and not judged and wanted(sel) and not _NOW.search(text): return {**(asked or {}), NOT_LEFT: _unknown(kg, result)}
    counting = not wanted(sel) and bool(_UNHEARD.search(text) and _HOW_MANY.search(text))   # [12-25 F154] '안 들은 과목이 몇 개야' — 목록 없이 과목 수만
    if not asked or not judged or not (wanted(sel) or counting): return asked
    own = sel.get('질문 대상') == '본인 기록'
    if not later and (own or sel.get('course_list_scope') != '전체'): return asked   # 들은 과목만 물었으면 더하지 않음. 과목 전체와 내 기록을 함께 물으면('전부 보여주고 들은 거 표시') 더함
    rows, seen = {r['요건']: r for r in result.get('요건별') or []}, []
    major, whole = (_ids(kg, '전공 학점'), untaken(kg, '전공 학점', courses, big=True)) if counting else (set(), None)
    for name, cell in (asked.get('요건') or {}).items():
        row = rows.get(name) or {}
        if ' 가운데 ' in str(row.get('기준')): continue   # '… 가운데 1과목' 줄은 기준에 고를 수 있는 과목이 이미 적혀 있음(같은 영역의 다른 과목은 이 요건을 채우지 못할 수 있음)
        if whole and _ids(kg, name) and _ids(kg, name) <= major: cell[COUNT], major = whole[COUNT], set(); continue   # 전공 가운데 몇 과목인지 물으면 모두·전공선택·전공필수 수를 함께(한쪽 수만 주자 전공 전체가 16과목 남았다고 답함)
        only = row.get('빠진 영역') if later else None; got = untaken(kg, name, courses, big=bool(only) or (own and later), only=only, seen=seen, done=_done(result))
        if got: cell.update({COUNT: got[COUNT]} if counting else got)
    if asked.get('졸업 전체') and later and not counting and not asked.get('요건'):
        more = overview(kg, result, courses)
        if more: asked['졸업 전체'][LEFT] = more
    return asked


# ── 이수 과목이 많은 학생의 '전부 보여줘' ── 모델이 과목을 옮겨 쓰고 있는데 길이에 걸리면, 같은 목록을 프로그램이 그대로 보여 준다(전체 과목 목록의 '전체목록표시'와 같은 방식).
def own_list(user):
    asked = user.get(GF.KEY) if isinstance(user.get(GF.KEY), dict) else {}
    return asked.get(TAKEN) if LEFT not in asked else None   # 안 들은 과목도 함께 물었으면 이 목록만으로 답이 되지 않음


def brief(user, sel):
    """앞 칸(쓸 값과 계산)에 과목 목록을 옮기지 않게 할 질문인가: 들은 과목 전체이거나, 안 들은 과목 목록이 길 때(앞 칸 16줄을 목록으로 채워 답에서 나머지 과목이 빠지거나 시간이 늘어남)."""
    asked = user.get(GF.KEY) if isinstance(user.get(GF.KEY), dict) else {}
    return bool(own_list(user)) or not asked.get('졸업 전체') and (wanted(sel) and len(_listed(asked)) >= LONG or _to_copy(user, asked) >= COPY)   # [12-27 F550]


COPY = 5   # 답에 그대로 옮길 목록이 이만큼 되면 앞 칸에서 되풀이해 적거나 다시 대조하지 않음


def same_list(kg, got, way, courses, user):
    """[12-27 F581] '4학년2학기 전공중에 제가 아직 안들은거 전부'에 이수하지 않은 8과목을 셈해 주어도, 함께 간 조회 결과 9과목(이미 이수한 심층상담까지)을 옮겨 '9과목 모두 아직 이수하지 않았습니다'라고 함.
    조회한 과목에서 이수한 것을 빼면 그 목록과 같을 때, 조회 결과에는 이수한 과목만 남기고 나머지는 그 목록을 가리킨다. 과목의 학점으로 셈할 질문이면 학점이 적힌 조회 결과를 그대로 둔다."""
    rows = got.get('결과') if isinstance(got, dict) else None; level = _level_listed(way)
    if not level or not isinstance(rows, list) or got.get('일부만') or not all(isinstance(r, dict) and r.get('학수번호') in kg.courses for r in rows) or _CALC.search(str(user.get('질문') or '')) or _COLUMN.search(str(user.get('질문') or '')): return None
    nodes = [kg.courses[c] for c in dict.fromkeys(r['학수번호'] for r in rows)]; had = [n['name'] for n in nodes if _passed(kg, n, courses)]; rest = [n for n in nodes if n['name'] not in had]
    if len(rest) != len(level) or not all(any(x.startswith(n['name'] + '(') for x in level) for n in rest): return None
    return {**({'조회한 것': got['조회한 것']} if got.get('조회한 것') else {}), '결과 수': '%d과목' % len(nodes), '이 가운데 이 학생이 이미 이수한 과목': ', '.join(had) or '없음', '나머지': '%d과목 — "물은 항목"에 적힌 이수하지 않은 과목과 같음' % len(rest)}


def _to_copy(user, asked):
    """[12-27 F550] 프로그램이 이미 골라 답 그대로인 과목 목록(학년에 편성된 것 가운데 안 들은 과목, 조회로 찾은 과목)의 과목 수. 앞 칸에 옮겨 적고 이수 내역과 다시 대조하면서 과목이 빠짐 — 목록은 답에 한 번만 쓰게 한다.
    '들은 과목 중에 …'처럼 들은 것을 물었으면 조회로 찾은(하나도 이수하지 않은) 과목은 답에 옮길 목록이 아니다. 학점을 더하거나 견주는 질문은 앞 칸에서 셈해야 하므로 그대로 둔다."""
    if _CALC.search(str(user.get('질문') or '')): return 0   # [12-27 F550]
    found = [] if _HEARD.search(_NOT_YET.sub(' ', str(user.get('질문') or ''))) else (user.get(FOUND) or {}).get('과목') or []
    return max(len(found), len(_level_listed(asked)))


def _level_listed(asked):
    return [x for k, cell in (asked or {}).items() if str(k).endswith(_NOT_TAKEN) and isinstance(cell, dict) for v in cell.values() if isinstance(v, list) for x in v]


def copying(raw, got):
    return sum(line.split(' | ')[0] in raw for t in got.values() for line in t['과목']) >= 10


def show(got):
    def head(t):
        y, _, h = t.partition('-'); return '%s년 %s' % (y, h + '학기' if h.isdigit() else h + ' 계절학기') if h else t
    return '\n\n'.join('**%s — 이수한 학점 %s**\n%s' % (head(t), v['이수한 학점'], '\n'.join('- ' + ' · '.join(x.split(' | ')) for x in v['과목'])) for t, v in got.items())


FOUND = '편성표에서 찾은 과목(이 가운데 이수한 과목은 없음)'


def _listed(x, inside=False):
    """물은 항목에 실린 '이수하지 않은 과목' 줄들."""
    if isinstance(x, dict): return [t for k, v in x.items() for t in _listed(v, inside or k in (LEFT, MUST))]
    return list(x) if inside and isinstance(x, list) else []


MIXED = '조회한 조건에 맞는 과목과 학생의 이수 여부'
_OFFER = re.compile(r'열리|개설|편성|신청|추천|들을\s*만한|들으면\s*좋|뭐가\s*(?:좋|나)')


def _state_of(kg, node, courses):
    hit = GR._find(kg, node, courses)
    return '이수함' if _passed(kg, node, courses) else '지금 듣는 중' if any(not (c.get('성적') or '').strip() for c in hit) else '아직 이수하지 않음'


def _mixed(kg, user, nodes, courses, asked, more):
    """[12-25 F186] '(전선 뭐 들으면 좋을까 →) 그중에 1학기에 열리는 거만': 물은 항목에는 과목 이름만 있고 열리는 학기가 없는데, 본인 질문이라 조회 결과를 빼서 '목록이 자료에 없다'고 답함 — 조회한 과목을 이수 여부로 나눠 준다."""
    if not asked or more or not _OFFER.search('%s %s' % (user.get('질문') or '', user.get('질문 풀이') or '')) or all(n['attrs'].get('classification') == '전공필수' for n in nodes): return {}
    out = {'아직 이수하지 않음': [], '지금 듣는 중': [], '이수함': []}
    for n in nodes: out[_state_of(kg, n, courses)].append('%s %s학점(%s)' % (n['name'], G._num(n['attrs'].get('credits') or 0), GF._offered(n) or n['attrs'].get('classification')))
    return {MIXED: {'과목 수': '%d과목 = %s' % (len(nodes), ' + '.join('%s %d' % (k, len(v)) for k, v in out.items() if v)), **{k: v for k, v in out.items() if v}}}


_IN_TABLE = {'과목명', '이름', '학수번호', '구분', '이수구분', '영역', '학점', '학년', '학기', '편성학년', '편성학기', '이수학년', '개설학기', '연도'}   # 값표나 편성 칸으로 이미 가릴 수 있는 것


def _beyond(kg, sel, nodes, courses):
    """[12-25 F293] '주 전공능력이 연구라고 된 거 중에 나 들은 거 있어?': 이수 내역에 없는 칸(전공능력·핵심역량·이론/실기 …)으로 거른 과목은 값표를 보아도 가릴 수 없다 — 조회한 과목을 이수 여부로 나눠 준다."""
    used = set(re.findall(r'\.\s*`?([가-힣A-Za-z_]+)', str(sel.get('cypher') or '').split('RETURN')[0])) - _IN_TABLE
    if not used: return {}
    out = {'이수함': [], '지금 듣는 중': [], '아직 이수하지 않음': []}
    for n in nodes: out[_state_of(kg, n, courses)].append('%s %s학점(%s)' % (n['name'], G._num(n['attrs'].get('credits') or 0), n['attrs'].get('classification')))
    return {MIXED: {'과목 수': '%d과목 = %s' % (len(nodes), ' + '.join('%s %d' % (k, len(v)) for k, v in out.items() if v)), **{k: v for k, v in out.items() if v}}}


def queried(kg, sel, result, courses, asked=None, user=None, more=False, way=None):
    """[12-25 F160] 본인 질문으로 읽은 과목 목록인데 고르기가 조회한 과목이 이수 내역에 하나도 없을 때, 그 과목들. 값표만 주면 '4학년 전공선택 과목은 없습니다'처럼
    이수한 것이 없다는 말이 그런 과목이 없다는 말로 나간다. 조회한 과목 가운데 이수한 것이 있으면 값표로 답이 되므로 더하지 않음."""
    if result.get('결론') == '판정하지 않음' or not (wanted(sel) or user and asked): return {}
    nodes = [kg.courses[c] for c in dict.fromkeys((sel.get('cypher_result') or {}).get('전체 과목코드') or []) if c in kg.courses]
    if len(nodes) == 1 and GR._find(kg, nodes[0], courses) and user: return _beyond(kg, sel, nodes, courses)
    if not 2 <= len(nodes) <= SMALL: return {}
    if any(GR._find(kg, n, courses) for n in nodes): return (_mixed(kg, user, nodes, courses, asked, more) or _beyond(kg, sel, nodes, courses)) if user else {}
    if not wanted(sel): return {}
    had = _listed(asked)
    if len(had) == len(nodes) and all(any(x.startswith(n['name'] + ' ') for x in had) for n in nodes): return {}   # 물은 항목의 '이수하지 않은 과목'과 같은 과목들
    level = _level_listed(way)
    if len(level) == len(nodes) and all(any(x.startswith(n['name'] + '(') for x in level) for n in nodes) and not _CALC.search(str((user or {}).get('질문') or '')): return {}   # [12-27 F550] 학년에 편성된 과목 칸과 같은 과목들 — 두 목록을 견주다 빠뜨림(그 칸에 없는 학점으로 셈할 질문이면 둠)
    # [12-27 F550] 개설 학기로 묶어 주자 '4학년 2학기 전선'에 이름이 '4학년 2학기'인 묶음만 옮기고 '4학년 1,2학기'·'2·3·4학년' 묶음을 버림(목록을 물은 13턴 가운데 9턴) — 묶지 않고 편성표 순서로, 학기는 과목마다
    order = {i: k for k, i in enumerate(kg.courses)}
    return {FOUND: {'과목 수': '%d과목 = 이수한 과목 0 + 아직 이수하지 않은 과목 %d' % (len(nodes), len(nodes)),
                    '과목': ['%s %s학점(%s)%s' % (n['name'], G._num(n['attrs'].get('credits') or 0), ', '.join(x for x in (n['attrs'].get('classification'), GF._offered(n)) if x), _for(kg, n)) for n in sorted(nodes, key=lambda n: order.get(n['id'], len(order)))]}}


def _opens(node, term):
    """편성표의 개설 학기가 그 정규 학기(1|2)에 드는지. 개설 학기가 1·2학기로 적히지 않은 과목(하계·동계·이룸)은 None."""
    t = str(node['attrs'].get('term') or '')
    return str(term) in t.split(',') if re.fullmatch(r'[12](?:,[12])?', t) else None


_ASK_WHEN = re.compile(r'언제|몇\s*학기|내년')
_AGAIN = re.compile(r'재수강|재이수|다시\s*(?:들|듣|이수|수강)')


def _late(kg, node, courses, adm, again):
    """'언제 들을 수 있어'에 편성표의 학년·학기만으로는 답이 되지 않는 과목인가: 듣다가 학점을 얻지 못했거나, 편성된 때가 이미 지났거나, 다시 듣는 것을 물음."""
    grades = [(c.get('성적') or '').strip().upper() for c in GR._find(kg, node, courses)]
    if any(g in G.PASS_GRADES for g in grades): return again
    if grades: return all(grades)   # 성적이 빈 기록이 있으면 지금 듣는 중
    real = sorted({(int(c['년도']), int(c['학기'])) for c in courses if str(c.get('년도') or '').isdigit() and str(c.get('학기')) in ('1', '2')})
    a = node['attrs']; y, t = str(a.get('year') or ''), str(a.get('term') or '')
    return bool(adm and real[0] == (int(adm), 1) and y.isdigit() and re.fullmatch(r'[12](?:,[12])?', t) and (int(y) - 1) * 2 + int(t[-1]) < len(real) + 1)


_OPEN_ASK = re.compile(r'열리|열려|열림|열린|개설|개강')


def opens_said(kg, sel, user, courses, conversation):
    """[12-25 F224] '(여름에 들은 거는? →) 그 과목 2학기에도 열려요?': 가리킨 과목을 고르기가 짚지 못해 '개설 정보가 자료에 없다'고 함 — 바로 앞 답에 이름이 나온 내 과목의 편성표 개설 학기."""
    q = user.get('질문') or ''
    if sel.get('courses') or not _OPEN_ASK.search(q): return {}
    flat = lambda s: re.sub(r'\s+', '', str(s or '')); last = flat(next((m.get('content') for m in reversed(conversation or []) if m.get('role') == 'assistant'), ''))
    code, name = {n['attrs'].get('code'): n for n in kg.courses.values()}, {flat(n['name']): n for n in kg.courses.values()}; got = GF._terms(courses); hit = {}
    m = re.search(r'([12])\s*학기', q); t = int(m[1]) if m else got[1][1] if got and GF._NEXT.search(q) else None
    said = '%s %s %s' % (next((m_.get('content') for m_ in reversed(conversation or []) if m_.get('role') == 'user'), ''), q, user.get('질문 풀이') or ''); named = any(flat(c.get('과목명')) and flat(c['과목명']) in last for c in courses)
    season = [w for w, p in (('하계', r'여름|하계'), ('동계', r'겨울|동계')) if re.search(p, said)] or (['하계', '동계'] if '계절' in said else [])   # [12-25 F241]
    for c in courses:
        k = flat(c.get('과목명'))
        if not k or c['과목명'] in hit or not (k in last or not named and any(w in str(c.get('학기')) or w == '하계' and '여름' in str(c.get('학기')) or w == '동계' and '겨울' in str(c.get('학기')) for w in season)): continue
        n = code.get(c.get('학수번호')) or name.get(k)
        if not n: hit[c['과목명']] = '편성표에 없는 과목'; continue
        only = str(n['attrs'].get('term') or ''); ok = _opens(n, t) if t else None
        hit[c['과목명']] = '개설 학기 %s%s' % (GF._offered(n) or '적혀 있지 않음', '' if not t else ' — %d학기에 열림' % t if ok else ' — %d학기에는 열리지 않음' % t if ok is False or re.fullmatch(r'(?:하계|동계)+', only) else '')
    return {'바로 앞 답에 나온 과목이 열리는 학기(편성표)': hit} if 0 < len(hit) <= 8 else {}


_LEVEL_OF = re.compile(r'([1-4])\s*학년\s*(?:([12])\s*학기\s*(?:에\s*(?=편성|배정|있는|열리는))?)?(?:에\s*(?=편성|배정))?(?:편성|배정|과목|전공|전필|전선|꺼|거|것|수업)')


_ALL_HAD = re.compile(r'(?:다|모두|전부|싹)\s*(?:들었|이수했|이수한|들은|끝냈|끝낸|땄|채웠|했|한\s*(?:거|건|게))')


def _level_all(kg, user, result, courses):
    """[12-26 F372] '3학년 전필 다 들었어?'에 이수한 과목 목록만 답함 — 그 학년(학기)에 편성된 과목 가운데 몇 과목을 이수했고 무엇이 빠졌는지."""
    q = str(user.get('질문') or ''); years = list(dict.fromkeys(re.findall(r'([1-4])\s*학년', q))); terms_ = set(re.findall(r'[1-4]\s*학년\s*([12])\s*학기', q)); term = next(iter(terms_)) if len(terms_) == 1 else None; kinds = [k for k, _i in GSU._kinds(q)]
    if len(years) != 1 or not _ALL_HAD.search(q) or result.get('결론') in (None, '판정하지 않음') or not set(kinds) <= {'전공', '전공필수', '전공선택'} or not (kinds or re.search(r'과목|거|꺼|것', q)) or re.search(r'이상|이하|까지|몇|학점|재수강|성적|들었을|으면|다면|친구|선배|후배|말고|빼고|언제', q): return {}
    y, out, told = years[0], {}, []; want = [k for k in ('전공필수', '전공선택') if k in kinds or not set(kinds) & {'전공필수', '전공선택'}]
    for k in want:
        pool = [c for c in kg.courses.values() if c['attrs'].get('classification') == k and str(c['attrs'].get('year')) == y and (not term or _opens(c, int(term)))]; miss = [c for c in pool if not _passed(kg, c, courses)]
        if not pool: out[k] = '%s학년%s에 편성된 %s 과목 없음' % (y, ' %s학기' % term if term else '', k); told.append('%s 과목은 그때 편성된 것이 없음' % k); continue
        def say(c): hit = GR._find(kg, c, courses); return '%s(%s학기%s)' % (c['name'], c['attrs'].get('term'), ', 지금 듣는 중' if any(not (h.get('성적') or '').strip() for h in hit) else ', 들었지만 학점을 얻지 못함' if hit else '')
        told.append('%s은 모두 이수함' % ('전공필수 과목' if k == '전공필수' else '전공선택 과목') if not miss else '%s은 모두 이수하지는 않음(%d과목 가운데 %d과목 이수)' % ('전공필수 과목' if k == '전공필수' else '전공선택 과목', len(pool), len(pool) - len(miss))); out[k] = '%d과목 가운데 %d과목 이수%s' % (len(pool), len(pool) - len(miss), ' — 이수하지 않은 것: ' + ', '.join(map(say, miss)) if miss else ' — 모두 이수함') + ('(골라 듣는 과목이라 모두 들어야 하는 것은 아님)' if miss and k == '전공선택' else '')
    whole = [c for c in kg.courses.values() if str(c['attrs'].get('year')) == '전' and c['attrs'].get('classification') in want and not _passed(kg, c, courses)]
    return {'%s학년%s에 편성된 %s 과목을 모두 이수했는지' % (y, ' %s학기' % term if term else '', '·'.join(want)): {'답': '. '.join(told), **out, **({'학년이 정해지지 않은 전공필수 가운데 아직 이수하지 않은 것': ', '.join(c['name'] for c in whole)} if whole and '전공필수' in want else {})}}


def _level_had(kg, user, result, courses, conversation):
    """[12-25 F242] '제가 들은 전공 중에 2학년 편성 과목이 몇 개예요?' → '그중 필수는요?' → '1학년 과목은요?': 이수한 전공 과목을 편성 학년으로. 전 학년 편성(심층상담)을 그 학년 필수로 세던 것."""
    q, full = user.get('질문') or '', user.get('질문 풀이') or ''; seen = _LEVEL_OF.findall(q) or _LEVEL_OF.findall(full); years = list(dict.fromkeys(y for y, _t in seen)); at = {t for _y, t in seen}   # [F321] '2학년 2학기 과목만'
    before = ' '.join(m.get('content') or '' for m in [m for m in conversation or [] if m.get('role') == 'user'][-2:])
    if len(years) != 1 or _LEVEL_LEFT.search(q) or _NOT_HAD.search(full) or re.search(r'교양|기교|균교|확교|빼고|말고|제외|재수강|성적|[A-DF]\s*(?:\+|0)|\d\s*학점', q) or len(at) != 1 or re.search(r'학[년기]\s*(?:때|동안)|학[년기]에\s*(?:들|이수|수강)|이상|이하|까지', q + full) or not re.search(r'들은|들었|이수한|이수했|수강한', '%s %s %s' % (q, full, before)): return {}
    if not re.search(r'들은|들었|이수한|이수했|수강한', q) and not re.search(r'들은|이수한|수강한', full) and re.search(r'목록|알려|뭐\S{0,2}\s*있|어떤|무슨', q): return {}   # 스스로 온전한 편성표 질문('4학년 전공선택 과목 목록 알려주세요')
    y, must, pick, whole, many = years[0], [], [], [], []; term = next(iter(at))
    for c in kg.courses.values():
        a = c['attrs']; yy = str(a.get('year') or '')
        if not str(a.get('classification') or '').startswith('전공') or not _passed(kg, c, courses): continue
        if term and not _opens(c, int(term)): continue
        if yy == y: (must if a['classification'] == '전공필수' else pick).append(c['name'] + ('(1·2학기 편성)' if term and ',' in str(a.get('term')) else ''))
        elif yy == '전': whole.append(c['name'])
        elif y in yy.split('.'): many.append('%s(%s학년 편성)' % (c['name'], yy.replace('.', '·')))
    if not (must or pick or whole or many): return {}
    part = lambda n, v: '%s %d과목%s' % (n, len(v), '(%s)' % ', '.join(v) if v else '')
    return {'이수한 전공 과목 가운데 %s학년%s 편성' % (y, ' %s학기' % term if term else ''): {'답': '%d과목 — %s, %s' % (len(must) + len(pick), part('전공필수', must), part('전공선택', pick)), **({'전 학년 편성이라 %s학년 과목으로 세지 않은 것' % y: whole} if whole else {}), **({'여러 학년 편성이라 따로 적은 것': many} if many else {})}}


def _times(kg, user, courses, asked):
    """[12-25 F248] '심층상담은 몇번?'에 요건(1회 이상)만 답함 — 물은 과목을 실제로 몇 번 이수했는지."""
    if not re.search(r'몇\s*(?:번|회|차례)', user.get('질문') or '') or re.search(r'(?:들어|해|이수해|받아|채워)야|필요|최소|원래|더\s|더요?\??$|하면\s*(?:돼|되|끝)|하는\s*(?:거|건|게)|(?<!지금)(?<!여태)(?<!현재)(?<!이제)(?<!이때)까지|남[았은]|이상', user.get('질문') or ''): return {}   # [12-25 F286] '몇 번 더 하면 돼요?'는 앞으로 필요한 횟수
    got = {}
    for name in (asked or {}).get('과목') or {}:
        node = next((c for c in kg.courses.values() if c['name'] == name), None); hits = GR._find(kg, node, courses) if node else []
        ok = [h for h in hits if (h.get('성적') or '').strip().upper() in G.PASS_GRADES]; now = [h for h in hits if not (h.get('성적') or '').strip()]
        if ok or now: got[name] = '%d번 이수%s%s' % (len(ok), '(%s)' % ', '.join(GF._term(h) + '학기' for h in ok) if ok else '', ', 지금 %d번 더 듣는 중(%s)' % (len(now), ', '.join(GF._term(h) + '학기' for h in now)) if now else '')
    return {'학생이 지금까지 이수한 횟수': {'답': ' / '.join('%s %s' % x for x in got.items())}} if got else {}


_KINDS = (('전공필수', r'전공\s*필수|전필', '전공필수 학점'), ('전공선택', r'전공\s*선택|전선', '전공선택 학점'), ('기초교양', r'기초\s*교양|기교', '기초교양 학점'), ('균형교양', r'균형\s*교양|균교', '균형교양 학점'), ('확대교양', r'확대\s*교양|확교', '확대교양'), ('전공', r'전공(?!\s*(?:필수|선택))', '전공 학점'), ('교양', r'(?<!기초)(?<!균형)(?<!확대)(?<!기초\s)(?<!균형\s)(?<!확대\s)교양', '교양 학점'))
def _kinds(q): return [(n, i) for n, p, i in _KINDS if re.search(p, q)]


_EXTREME = re.compile(r'(?:제일|가장|젤|최고로)\s*(?:(?:성적|학점|점수)\S{0,2}\s*)?(낮|망|못|나쁘|나쁜|안\s*좋|안\s*나|구리|구린|바닥|높|잘|좋)|(최저|최고)\s*(?:성적|학점|점수)|(최악)')


_WHEN_SAID = re.compile(r'학기|학년|작년|올해|20\d\d|(?<![\d.\-])[1-4]\s*-\s*[12](?![\d.\-])')


def _pool(kg, courses, adm, q, full):
    """[12-25 F324] '아까 1학년 과목 4개 중에 성적 제일 낮은 게?'·'(지난 학기에 뭐 들었지 →) 그중에 제일 낮은 건?' — 견줄 과목의 범위. (이름, 거르기) 또는 None(범위를 모름)."""
    from .grad_narrow import _when
    said = lambda t: bool(_kinds(t) or _WHEN_SAID.search(t)); text = q if said(q) else full if said(full) else ''
    if not text: return None if re.search(r'그\s*중|이\s*중|저\s*중|거기|그\s*과목들|걔', q) else ('', lambda c: True)
    kinds, label, keep = _kinds(text), [], []
    if len(kinds) > 1: return None
    if _WHEN_SAID.search(text):
        lv = _LEVEL_OF.search(text)
        if lv and kg and not re.search(r'학[년기]\s*(?:때|동안)|학[년기]에\s*(?:들|이수|수강)', text):
            flat = lambda s: re.sub(r'\s+', '', str(s or '')); of = {}
            for n in kg.courses.values():
                if str(n['attrs'].get('classification') or '').startswith('전공'): of[n['attrs'].get('code')] = of[flat(n['name'])] = n
            find = lambda c: of.get(c.get('학수번호')) or of.get(flat(c.get('과목명')))
            keep.append(lambda c: bool(find(c)) and str(find(c)['attrs'].get('year') or '') == lv[1] and (not lv[2] or bool(_opens(find(c), int(lv[2]))))); label.append('%s학년%s 편성 전공' % (lv[1], ' %s학기' % lv[2] if lv[2] else ''))
        else:
            w = _when(text, courses, adm)
            if not w: return None
            keep.append(w[1]); label.append(w[0])
    if kinds: keep.append(lambda c: kinds[0][0] in str(c.get('이수구분') or '')); label.append(kinds[0][0])
    return ' · '.join(label), (lambda c: all(k(c) for k in keep))


def _extreme(user, courses, kg=None, adm=None):
    """[12-25 F289] '내 과목 중에 학점 제일 망한 거 뭐임'에 F를 빼고 D+ 과목을 답함 — 가장 낮은·높은 성적과 그 과목을 미리 셈."""
    q = str(user.get('질문') or ''); m = _EXTREME.search(q); up = lambda c: (c.get('성적') or '').strip().upper()
    if re.search(r'재수강\S{0,3}면|추천|듣는\s*(?:게|거|것)|들을|들으면|들어야|신청|까지|주는|나오는|난이도|경쟁률|어려|쉬운|쉽', q) or re.search(r'재수강|재이수', q) and not re.search(r'받은|받았|들은|뜬|맞은|내\s*성적|제\s*성적', q): return {}   # [12-25 F316] '어떤 과목 재수강하는 게 제일 좋아?' — 받은 성적을 물은 것이 아니다
    if not m or re.search(r'평균|평점|빼고|말고|제외|요건|영역|분야|모자|부족|남[은았]|(?:어느|무슨|몇|어떤)\s*(?:학기|학년)|(?:학기|학년|때)(?:는|가|이|인)|언제', q) or not (re.search(r'성적|점수|학점|망|과목|최저|최고|최악|받|거|것', q) or re.search(r'성적|점수', str(user.get('질문 풀이') or ''))): return {}
    scope = _pool(kg, courses, adm, q, str(user.get('질문 풀이') or ''))
    if not scope: return {}
    low = not (m[2] == '최고' or re.match(r'높|잘|좋', m[1] or '')); rank = lambda cs: (max if low else min)((GF._ORDER.index(up(c)) for c in cs), default=None)
    pool = [c for c in courses if up(c) in GF._ORDER and scope[1](c)]
    if not pool: return {}
    gone = GF._erased(courses); passed = {}
    for c in courses:
        if up(c) in G.PASS_GRADES: passed.setdefault(c.get('학수번호') or c.get('과목명'), up(c))
    live = [c for c in pool if id(c) not in gone and not (up(c) not in G.PASS_GRADES and (c.get('학수번호') or c.get('과목명')) in passed)]; old = [c for c in pool if not any(c is x for x in live)]
    def say(cs, k):
        hit = [c for c in cs if GF._ORDER.index(up(c)) == k]; return '%s — %d과목: %s' % (GF._ORDER[k], len(hit), ', '.join('%s(%s학기)' % (c.get('과목명'), GF._term(c)) for c in hit))
    k = rank(live); out = {'답': say(live, k)} if live else {}
    ok = [c for c in live if up(c) in G.PASS_GRADES]
    if out and low and GF._ORDER[k] not in G.PASS_GRADES: out['답'] += ' — 학점을 얻지 못한 과목까지 모두 견준 값'   # [12-25 F322] F 과목이 있는데 학점을 얻은 과목 가운데서만 답함
    if live and low and up([c for c in live if GF._ORDER.index(up(c)) == k][0]) not in G.PASS_GRADES and ok: out['학점을 얻은 과목 가운데서는'] = say(ok, rank(ok))
    if old and low and (k is None or rank(old) >= k): out['뒤에 다시 이수해 지금은 세지 않는 기록 가운데서는'] = say(old, rank(old))
    if any(up(c) in ('P', 'S') for c in courses): out['견주지 않은 것'] = 'P·S는 등급이 아니라 뺌'
    return {'성적이 가장 %s 과목%s' % ('낮은' if low else '높은', '(%s)' % scope[0] if scope[0] else ''): out} if out else {}


def _by_credit(user, courses):
    """[12-25 F269] '1학점짜리로 들은 과목 뭐뭐 있지' — 들은 과목 가운데 그 학점인 것."""
    q, told = str(user.get('질문') or ''), '%s %s' % (user.get('질문') or '', user.get('질문 풀이') or '')
    m = re.search(r'(?<![\d.])([0-9])\s*학점\s*(?:짜리|인\s*(?:과목|거|것|게|건|수업)|과목|수업)', q)
    if not m or not re.search(r'들은|들었|이수한|이수했|수강한|받은|딴', told) or re.search(r'더|앞으로|남은|안\s*(?:들|채)|몇\s*과목\s*(?:더|남)|들어야|채우|채워|필요|인데|인정|가능|되나|돼', q) or not re.search(r'뭐|뭔|무엇|무슨|어떤|목록|알려|보여|말해|몇|있', q): return {}
    if re.search(r'빼고|빼면|말고|제외|재수강|성적|[A-DFPa-df]\s*(?:\+|0|제로|플)|(?<![A-Za-z])[A-DFP](?![A-Za-z])|[1-4]\s*학년|학기|작년|올해|20\d\d', q): return {}   # [12-25 F286] 다른 조건이 함께 있으면 이 목록이 답이 아니다
    kinds = _kinds(q)
    if len(kinds) > 1: return {}
    hit, rows = [c for c in (C._picked(courses, kinds[0][1]) if kinds else C.counted(courses)) if (c.get('학점') or 0) == int(m[1])], {}
    for c in hit: rows.setdefault(c.get('학수번호') or c.get('과목명'), []).append(c)   # 0학점 심층상담을 여섯 번 이수했으면 한 과목(6번)
    names = ['%s(%s%s)' % (v[0].get('과목명'), ', '.join(GF._term(c) + '학기' for c in v), '에 %d번' % len(v) if len(v) > 1 else '') for v in rows.values()]
    return {'들은 %s과목 가운데 %s학점인 것' % (kinds[0][0] + ' ' if kinds else '', m[1]): {'답': '%d과목 — %s' % (len(names), ', '.join(names)) if names else '없음'}}


_PASS_ALL = re.compile(r'(?<!둘)(?<!둘\s)(?:다|전부|모두|싹)\s*(?:따|들으|이수하|통과하|붙으|패스하|받으|끝나|끝내)면')


_SEM_NOW = r'(?:이번|요번)\s*학기|지금\s*듣|듣고\s*있|듣는\s*(?:거|것|과목|중)|수강\s*중'
_WITH_NOW = re.compile(r'포함|합치면|합하면|합쳐|더하면|더해|까지\s*(?:하|치|합|더|다)|끝나면|끝내면|통과하면|통과한다|붙으면|패스하면|마치면')


def short_used(kg, user, asked):
    """[12-25 F261] '자선도 알려줘'에 '자선도 관련 정보가 없다'고 함 — 질문에 쓴 줄임말의 본디 이름이 풀이나 물은 항목의 이름에 없으면 함께 준다."""
    from . import general_fix as GX, short_names
    q, titles = str(user.get('질문') or ''), ' '.join((asked or {}).get('요건') or {}); _n, short, _d, _k = getattr(kg, '_short_names', None) or short_names._build(kg); table = GX.requirement_table(kg)
    used = {k: v for k, v in short.items() if v in table and v not in q and re.search(r'(?<![가-힣])' + re.escape(k) + r'(?=$|[^가-힣]|(?:은|는|이|가|을|를|도|만|의|이랑|랑|하고|학점|총학점)(?:$|[^가-힣])|(?:은|는|도|이)요)', q) and (v not in titles or v not in str(user.get('질문 풀이') or ''))}
    return {'질문에 쓴 줄임말': {k: v if v == GX.co_label(kg, table[v]) else '%s(%s)' % (v, GX.co_label(kg, table[v])) for k, v in used.items()}} if used and titles else {}


_THEN = r'(?:이번|요번)\s*학기\S{0,3}\s*(?:(?:듣는|수강\s*중인|듣고\s*있는|이수\s*(?:예정인?|중인?)|수강\s*(?:예정인?|중인?))\s*)?(?:(?:거|것|과목|학점)\S{0,2}\s*)?(?:(?:다|모두|전부)\s*)?(?:(?:이수|수강|통과)(?:한|를|을)?\s*(?:후|뒤|하면|했을\s*때)|끝나|끝난|끝내|마치|마친|지나|까지|포함|합치|합쳐|더하|통과하)'


def pass_all_first(user, asked, conversation, courses=()):
    """[12-25 F250] '이번 학기 듣는 거 다 통과하면?' → '그거 다 따면 130까지 얼마 남는데'에 지금 값으로 답함 — 다 통과했을 때의 값을 앞에 둔다."""
    from .grad_compute import PASS_ALL_KEY
    q = user.get('질문') or ''; before = ' '.join([m.get('content') or '' for m in conversation or [] if m.get('role') == 'user'][-3:])
    every = _PASS_ALL.search(q) and re.search(_SEM_NOW, q + ' ' + before) and not re.search(r'전\s*필|전공\s*필수|빠진|남은', q)
    if re.search(r'빼고|빼면|말고|제외|포함\S{0,2}\s*(?:안|않|하지|말)|안\s*(?:포함|넣)', q) or re.search(r'만\s*(?:다\s*)?(?:합|더)', q): return asked   # [12-25 F286]
    with_now = re.search(_SEM_NOW, q) and _WITH_NOW.search(q) and not re.search(r'신청|현재|지금까지|지금은', q)   # '이번 학기 거까지 합치면?'에 지금 값(12)으로 답함
    with_now = with_now or bool(re.search(_THEN, str(user.get('질문 풀이') or ''))) and bool(re.search(_THEN, before)) and not re.search(r'학기|학년|지금|현재|여태|이제|\d', q)      # [12-26 F377] '(이번 학기 끝나면 졸업까지 몇 학점 남아?) 전공만 보면?'에 지금 값(27)으로 답함
    if not (every or with_now) or any((c.get('과목명') or '').split('(')[0] in q for c in courses or [] if len(c.get('과목명') or '') > 1 and not (c.get('성적') or '').strip()): return asked
    rows = {k: ({PASS_ALL_KEY + ' — 이번에 물은 값': v[PASS_ALL_KEY], '성적이 나온 과목만 셈한 지금 값': v.get('지금'), **{a: b for a, b in v.items() if a not in (PASS_ALL_KEY, '지금')}} if isinstance(v, dict) and PASS_ALL_KEY in v else v) for k, v in ((asked or {}).get('요건') or {}).items()}
    return dict(asked, **{'요건': rows}) if rows else asked


ALL_MUST_KEY = '남은 전공필수를 모두 이수했을 때'
_ALL_MUST = re.compile(r'(?:전공\s*필수|전필|필수)\S{0,2}\s*(?:과목\S{0,2}\s*)?(?:(?:나머지|남은\s*(?:거|것|과목))\S{0,2}\s*)?(?:(?:전부|모두|다|마저|싹)\s*)+(?:들으면|이수하면|채우면|따면|끝내면|통과하면)')


def _all_must(kg, user, result, courses):
    """[12-25 F237] '전필 다 들으면 전공 총학점은?' — 지금 학점에 남은 전공필수 학점을 더한 값."""
    q = str(user.get('질문') or ''); told = '면' not in q and re.search(r'(?:몇|얼마)\s*(?:학점)?\S{0,2}\s*(?:돼|되|됨|될|나와)', q) and re.search(r'(?:전공\s*필수|전필)\S{0,2}\s*(?:과목\S{0,2}\s*)?(?:모두|다|전부)\s*(?:이수|들)\S*\s*(?:상태|뒤|후|때|경우)', str(user.get('질문 풀이') or ''))   # [12-25 F336] 앞의 가정을 이어 '전공은 몇 학점 돼?'
    if result.get('결론') in (None, '판정하지 않음') or not (_ALL_MUST.search(q) or told): return {}
    from . import grad_fill as F
    fit = F.supposed(kg, [q]) if _ALL_MUST.search(q) else None      # [12-26 F372] '전선이랑 전필 다 채우면 졸업까지 몇 학점 남아?'에 전필만 채운 총학점을 줌 — 남는 학점·무엇이 남는지는 구분을 채운 값(grad_fill)으로
    if fit and ([n for n, _i in fit[0]] != ['전공필수'] or fit[1] in ('학점', '무엇')): return {}
    left = [c for c in kg.courses.values() if c['attrs'].get('classification') == '전공필수' and not _passed(kg, c, courses)]; add = sum(c['attrs'].get('credits') or 0 for c in left); tot = result.get('학점 합계') or {}
    major = next((r for r in result.get('요건별') or [] if r['요건'] == '전공 학점'), None); m = re.search(r'(\d+)\s*학점', str((major or {}).get('학생') or ''))
    if not left or not m or not tot.get('인정 학점'): return {}
    return {ALL_MUST_KEY: {'답': '남은 전공필수는 모두 %d학점 — 이수하면 전공 %d학점(지금 %s + %d), 총 인정 학점 %d학점(지금 %s + %d)' % (add, int(m[1]) + add, m[1], add, tot['인정 학점'] + add, G._num(tot['인정 학점']), add), '남은 전공필수': ['%s %s학점' % (c['name'], G._num(c['attrs'].get('credits') or 0)) for c in left]}}


def _offered_next(node, n):
    """물은 과목이 그다음 정규 학기 n=(년도, 1|2)에 열리는지 — 편성 학년이 아니라 개설 학기로 견준다."""
    ok, when = _opens(node, n[1]), GF._offered(node)
    if ok is None and re.fullmatch(r'(?:하계|동계)+', str(node['attrs'].get('term') or '')): return '정규 학기에는 열리지 않음 — 편성표의 개설 학기가 계절학기(%s)뿐임' % when
    if ok is None: return '편성표의 개설 학기가 1학기·2학기로 적혀 있지 않음(%s)' % (when or '적힌 것 없음')
    if ok: return '열림 — 개설 학기에 %d학기가 있음(편성표 %s)' % (n[1], when)
    later = (n[0], 2) if n[1] == 1 else (n[0] + 1, 1)
    return '열리지 않음 — 개설 학기가 %d학기뿐임(편성표 %s). 그 뒤의 %d학기는 %d-%d학기' % (later[1], when, later[1], *later)


def _passed(kg, node, courses):
    return any((h.get('성적') or '').strip().upper() in G.PASS_GRADES for h in GR._find(kg, node, courses))


def _required_next(kg, sel, courses, n, adm, when_only):
    """[12-25 F167] 전공필수를 물으며 다음 학기를 말한 질문('빠진 전필 다음 학기에 들을 수 있어'): 아직 이수하지 않은 전공필수마다 그 학기에 열리는지. when_only: '언제'만 물었으면 편성된 때가 지난 과목만."""
    picked = set(sel.get('nodes') or [])
    if not any(set(ids) & picked for name, ids in GR.row_ids(kg).items() if name in ('전공필수 학점', '전공필수 과목')): return {}
    left = [c for c in kg.courses.values() if c['attrs'].get('classification') == '전공필수' and not _passed(kg, c, courses) and (not when_only or _late(kg, c, courses, adm, False))]
    lab = (GF._terms(courses, adm) or [None] * 5)[4]; g = int(lab[1][0]) if lab else None
    above = lambda c: ' — 다만 편성은 %s학년이라 그다음 학기(%s)에 편성된 과목은 아님' % (c['attrs'].get('year'), lab[1]) if g and str(c['attrs'].get('year')).isdigit() and int(c['attrs']['year']) > g and _opens(c, n[1]) else ''   # [12-25 F238]
    return {c['name']: _offered_next(c, n) + above(c) + (' — 지금 듣는 중' if any(not (h.get('성적') or '').strip() for h in GR._find(kg, c, courses)) else '') for c in left}


_NEXT_OPEN = re.compile(r'열리|열려|개설|(?:들을|수강할|신청할|수강신청할)\s*수\s*있|(?:수강|신청)\s*가능')


def _open_next(must, n, label):
    """[12-25 F288] '다음 학기에 들을 수 있는 남은 전공필수 알려주세요': 열리는 과목이 모두 위 학년 편성이라 '꼽지 않은 전공필수'로만 적혀 '근거가 없다'고 답함 — 열리는 것을 모두 적고 편성 학년은 따로."""
    doing = [k for k, v in must.items() if v.endswith(' — 지금 듣는 중')]; rest = {k: v for k, v in must.items() if k not in doing}
    on = [k for k, v in rest.items() if v.startswith('열림')]; above = [k for k in on if '편성은' in rest[k]]; at = lambda k: '%s(%s)' % (k, (re.search(r'편성표 ([^)]+)\)', must[k]) or ['', '편성표'])[1])
    behind = [k for k in on if label and re.match(r'\d', label) and (re.search(r'\((\d)학년', at(k)) or [None, '9'])[1] < label[0]]   # [12-25 F312] 4학년 2학기에 '데이타통신은 3학년 2학기 과목이라 다음 학기에는 열리지 않는다'고 답함
    shown = {'답': '%s — %d과목' % (', '.join(on), len(on)), '견준 방법': '편성 학년이 아니라 개설 학기(%d학기)로 견줌: %s. 편성 학년이 지난 과목(%s)도 그 학기에 열림' % (n[1], ', '.join(map(at, on)), ', '.join(behind))} if behind else ', '.join(map(at, on)) or '없음'
    return {'남은 전공필수 가운데 그다음 정규 학기(%d-%d학기)에 열리는 것' % n: shown,
        **({'그 가운데 편성 학년이 그 학기(%s)보다 위인 과목' % label: '%s — 그 학년이 되기 전에 들을 수 있는지는 원문·담당자 답변에 없음' % ', '.join(above)} if above and label else {}),
        **({'그 학기에 열리지 않는 것': {k: v for k, v in rest.items() if k not in on}} if len(on) < len(rest) else {}), **({'지금 듣는 중인 전공필수(통과하면 남지 않음)': ', '.join(doing)} if doing else {})}


def terms(kg, sel, user, result, courses):
    """'다음 학기·이번 학기'를 말한 질문에 붙이는 칸(글 또는 묶음). [12-25 F153] 다음 학기에 들을 과목을 물었고 판정하는 학생이면 그 학기에 편성된 전공 과목도 함께.
    [12-25 F162] 과목을 짚어 물었으면 몇 학년 몇 학기인지 대신 그 과목이 다음 학기에 열리는지 — '4학년 2학기'라고 적자 3학년 2학기 편성 과목을 '열리지 않는다'고 답함."""
    text = '%s %s' % (user.get('질문') or '', user.get('질문 풀이') or ''); adm = (result.get('범위') or {}).get('입학연도')
    asked = [kg.courses[x] for x in dict.fromkeys(sel.get('courses') or []) if x in kg.courses]
    if not GF._NEXT.search(text) and GF._terms(courses): asked = [c for c in asked if _late(kg, c, courses, adm, bool(_AGAIN.search(text)))] if _ASK_WHEN.search(text) else []   # [12-25 F163] '언제 다시 들을 수 있어'
    if asked and not wanted(sel) and len(asked) <= GR.MAX_COURSES:
        when = GF.own_terms(courses, '다음 학기')
        if not when: return None
        n = GF._terms(courses)[1]
        bad = (sel.get('다시 듣는 규정을 이음') or {}).get('성적'); who = '%s 성적을 받고 아직 학점을 얻지 못한 과목이' % '·'.join(bad) if bad else '물은 과목이'
        return {'학기': when, who + ' 그다음 정규 학기(%d-%d학기)에 열리는지' % n: {c['name']: _offered_next(c, n) for c in asked}}
    when = GF.own_terms(courses, text, adm); must = {}
    if GF._terms(courses) and result.get('결론') != '판정하지 않음' and (GF._NEXT.search(text) or _ASK_WHEN.search(text)):
        n = GF._terms(courses)[1]; must = _required_next(kg, sel, courses, n, adm, not GF._NEXT.search(text))
        if must and GF._NEXT.search(text) and _NEXT_OPEN.search(text): when = when or GF.own_terms(courses, '다음 학기', adm); must = _open_next(must, n, ((GF._terms(courses, adm) or [None] * 5)[4] or [0, ''])[1])
        elif must: when = when or GF.own_terms(courses, '다음 학기', adm); must = {'아직 이수하지 않은 전공필수가 그다음 정규 학기(%d-%d학기)에 열리는지' % n: {k: v for k, v in must.items() if '편성은' not in v}, **({'그 학기에 열리지만 편성 학년이 더 위라 다음 학기에 들을 과목으로 꼽지 않은 전공필수': {k: v for k, v in must.items() if '편성은' in v}} if any('편성은' in v for v in must.values()) else {})}
        if must and sel.get('다음 학기 전필'):   # [12-26 F405] 들을 과목과 그 수·학점 합을 앞에
            on = [c for c in kg.courses.values() if c['attrs'].get('classification') == '전공필수' and any(str((v or {}).get(c['name']) or '').startswith('열림') and '지금 듣는 중' not in v[c['name']] for k, v in must.items() if k.startswith('아직 이수하지 않은 전공필수') and isinstance(v, dict))]
            must = {'그다음 정규 학기(%d-%d학기)에 들을 전공필수' % n: '%s — %d과목 %s학점' % (', '.join('%s %s학점' % (c['name'], G._num(c['attrs'].get('credits') or 0)) for c in on), len(on), G._num(sum(float(c['attrs'].get('credits') or 0) for c in on))) if on else '없음', **must}
    if must and not any(set(ids) & set(sel.get('nodes') or []) for name, ids in GR.row_ids(kg).items() if name in ('전공 학점', '전공선택 학점')): return dict({'학기': when}, **must)
    if not when or not wanted(sel) or result.get('결론') == '판정하지 않음' or not (GF._NEXT.search(text) or '내년' in text): return dict({'학기': when}, **must) if must else when   # [12-25 F220] 이어 묻는 질문은 풀이에만 '내년'이 있음
    last, n, _, _, after = GF._terms(courses, adm); had = {c.get('과목명') for c in courses if (c.get('성적') or '').strip().upper() in G.PASS_GRADES}; doing = {c.get('과목명') for c in courses if not (c.get('성적') or '').strip()} - had
    at = [(n, after)] if after else []
    if after and '내년' in text:   # [12-25 F173] '내년에 뭐 들어야 돼?' — 다음 정규 학기 하나가 아니라 내년 두 학기
        k = after[0] + (0 if n[1] == 1 else 1); at = [((last[0] + 1, t), (k + t - 1, '%d학년 %d학기' % ((k + t) // 2, t))) for t in (1, 2) if k + t - 1 <= 8]
    lists = {}
    for (y, t), label in at:
        rows = [r for x in kg.nodes.values() if x['kind'] == '설명' and kg.sources(x['id'], '색인') for r in x.get('member_rows') or [] if r.get('label') == label[1]]
        names = [m for r in rows for v in r['values'].values() if isinstance(v, list) for m in v]
        if not names: continue
        late = [c for c in kg.courses.values() if c['attrs'].get('classification') == '전공필수' and str(c['attrs'].get('year')).isdigit() and int(c['attrs']['year']) < int(label[1][0]) and _opens(c, t) and not _passed(kg, c, courses)]
        # [12-25 F162] 밀린 전공필수는 편성 학년이 지나도 그 학기에 열림. [F167] 따로 적자 모델이 '편성 목록에 없어 들을 수 없다'고 답함 — 한 목록에 함께
        title = '그다음 정규 학기에 열리는 전공 과목(%s 편성 과목과, 앞 학년 편성 과목 가운데 아직 이수하지 않은 전공필수)' % label[1] if late else '%s에 편성된 전공 과목(편성표)' % label[1]
        if len(at) > 1: title = '%d-%d학기에 열리는 전공 과목(%s 편성 과목%s — 전공선택은 골라 듣는 과목)' % (y, t, label[1], '과, 앞 학년 편성 과목 가운데 아직 이수하지 않은 전공필수' if late else '')
        lists[title] = ['%s (전공필수, 편성표 %s) — 아직 이수하지 않음%s' % (c['name'], GF._offered(c), ', 지금 듣는 중' if any(not (h.get('성적') or '').strip() for h in GR._find(kg, c, courses)) else '') for c in late] \
                       + [m + (' — 이미 이수함' if m.split(' (')[0] in had else ' — 지금 듣는 중' if m.split(' (')[0] in doing else '') for m in names]
    if not lists: return dict({'학기': when}, **must) if must else when
    if len(at) > 1: when += ' | 내년(%d년)은 %s' % (at[0][0][0], ', '.join('%d-%d학기(정규 학기로 %d번째 = %s)' % (*s, *l) for s, l in at))
    return dict({'학기': when}, **lists, **must)
