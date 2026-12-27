"""[12-24 사용자 "자료 빠뜨리는 것도 고칠수있으면 고쳐봐"] 성적표 대화의 본인 질문에도, 고르기가 고른 항목의 근거를 버리지 않고 글쓰기에 함께 넘긴다.
모델 없음, 낱말 목록·문항별 분기 없음 — 무엇을 넘길지는 고른 항목의 종류와 '값표가 그 값을 갖고 있는가'로만 정한다.
  고른 항목    값표가 값을 갖는 요건·영역·졸업요건 전체가 아닌 항목(규정·표시·권장 과목·경과조치·학생 유형)의 원문이 정한 것·정하지 않은 것
  고른 과목    고른 항목에 딸린 과목마다 편성(학점·이수구분·학년·학기)과 학생의 이수 상태. 많으면(MAX_COURSES 초과) 학생 기록에 있는 것만"""
import re

from . import grad_compute as C
from . import grad_focus as GF
from . import grad_judge as G
from . import grad_record as GR

KEY, COURSES = '고른 항목의 원문 내용', '고른 항목에 딸린 과목과 학생의 이수 상태'
NOTE = (' "고른 항목의 원문 내용"에는 질문이 가리키는 규정·표시·과목 묶음을 원문에서 옮겨 두었다. 질문이 그것을 물으면 이것으로 답하고, 학생이 거기에 해당하는지는 "이수 내역"과 견주어 쓴다.')
NOTE_UNJUDGED = ' "고른 항목의 원문 내용"에는 질문이 가리키는 규정·표시·과목 묶음을 원문에서 옮겨 두었다. 질문이 그것을 물으면 이것으로 답한다.'   # [12-24 새판코드-6] 판정하지 않는 학생에게 '견주어 쓴다'를 시키지 않음
NOTE_COURSES = ' "고른 항목에 딸린 과목과 학생의 이수 상태"에는 과목마다 편성표의 학년·학기와 학생이 들었는지를 적어 두었다.'
KEEP = ('항목', '원문이 정한 것', '원문이 정하지 않은 것', '적용 상태', '값', '이 연도 구간의 같은 주제 조항')
OTHER_YEARS = '같은 주제를 다루는 다른 적용연도의 조항'
MAX_COURSES, MAX_BYTES = 12, 6000
LEVELS = '편성표의 학년으로 나눈 학생의 전공 과목(들은 때가 아니라 편성된 때)'
LEFT = '아직 이수하지 않은 전공필수의 편성 학년·학기'
_LEVEL_ASK = re.compile(r'(?<![\d.])[1-4]\s*학년(?!도)\s*(?:[12]\s*학기\s*)?(?:에\s*)?(?:과목|전공|전필|전선|개설|열리)|(?<![\d.])[1-4]\s*-\s*[12](?![\d.])\s*(?:에|학기|과목)')   # 편성 학년을 물은 말. '4학년 때 들은'은 들은 때
CUT = '길이 때문에 넘기지 않은 항목'


def _slim(item):
    out = {k: v for k, v in item.items() if k in KEEP}
    if isinstance(out.get('값'), dict):
        out['값'] = {k: v for k, v in out['값'].items() if k != OTHER_YEARS}
    if '원문이 정한 것' not in out and '원문' in item and item.get('종류') == '규정': out['원문'] = item['원문']
    return out


def _codes(x, out):
    if isinstance(x, dict):
        if x.get('학수번호') and x['학수번호'] not in out: out.append(x['학수번호'])
        for v in x.values(): _codes(v, out)
    elif isinstance(x, list):
        for v in x: _codes(v, out)
    return out


# [12-26 F543] 꼭 들어야 하는지 묻는 말 — '안 들어도 돼?'·'꼭 들어야 해?'·'빼도 되지?'·'필수야?'
_MUST_ASK = re.compile(r'(?:안|않)\s*(?:들어|이수해|수강해|신청해|해|하여)도\s*(?:되|돼|됨|된|댐|괜찮|상관|문제|졸업)|안\s*(?:들으|이수하|수강하)면\s*안\s*(?:되|돼|됨|된|댐)|(?:듣지|들지|이수하지|수강하지|하지)\s*않아도|(?:꼭|꼮|반드시|무조건|굳이|필히)\s*(?:\S+\s+){0,3}?\S*(?:들어야|이수해야|수강해야|해야|들을\s*필요|이수할\s*필요|들어|이수|필요한)|(?:필수|의무)\s*(?:야|임|인가|이야|예요|에요|이에요|인\s*(?:거|건)|과목\S{0,2}\s*(?:야|임|인가|이야|예요|에요|맞))|빼도\s*(?:되|돼|됨|괜찮)')
_MUST_END = re.compile(r'(?:들어야|이수해야|수강해야)\s*(?:되|돼|하|해|한|함|할|합|됨|댐|만)\S{0,4}\s*(?:(?:과목|거|것|건|게)\S{0,4}\s*)?(?:맞\S{0,3}|아니\S{0,3})?\s*(?:[?？!.~]|$)')
_WHICH_TAKE = re.compile(r'(?:뭐|뭘|머|멀|무엇|무얼|무슨|어떤|어느|언제|몇|얼마)\S*\s*(?:\S+\s+){0,3}?\S*(?:들어야|이수해야|수강해야)')


def _other_major(kg, *texts):
    """[12-26 F543·F547] 이 교육과정에 적용되지 않는 전공유형(부전공·복수전공·연계·융합)을 한다고 말한 글인가 — '부전공 아닌데'처럼 하지 않는다는 말은 아님."""
    from . import general_fix as GX
    return any(not re.match(GX._NOT_TYPE, str(t)[m.end():]) for t in texts for m in re.finditer(GX.type_words(kg), str(t or '')))


def _must_ask(q):
    """[12-26 F543] 꼭 들어야 하는지 묻는 말인지. '뭘 들어야 돼?'·'몇 학점 들어야 해?'는 무엇을·얼마나를 묻는 말이라 뺀다."""
    q = str(q or ''); return bool(_MUST_ASK.search(q) or _MUST_END.search(q) and not _WHICH_TAKE.search(q))


def _course(kg, node, courses, must=False):
    """과목 한 줄: 이수구분 | 편성 | 이수 상태. [12-26 F543] must: 꼭 들어야 하는지 물었으면 아직 이수하지 않은 과목에 꼭 이수해야 하는 과목인지도 — '난 부전공 아닌데 그럼 안 들어도 됨?'에 골라 듣는 전공선택까지 이수해야 한다고 답함."""
    a = node['attrs']; when = ' '.join(x for x in (('전 학년' if str(a['year']) == '전' else '%s학년' % a['year']) if a.get('year') else '', '%s학기' % a['term'] if a.get('term') else '') if x)
    hit = GR._find(kg, node, courses)
    state = ' / '.join('%s %s학기' % (GF._state(c), GF._term(c)) for c in hit) or '이수 내역에 없음'
    need = C.must_take(kg, {'학수번호': a.get('code'), '이수구분': a.get('classification')}) if must and not any((c.get('성적') or '').strip().upper() in G.PASS_GRADES for c in hit) else ''
    if need and any(not (c.get('성적') or '').strip() for c in hit): need = need.replace('이 과목을 이수해야 함(', '이 과목을 이수해야 함 — 지금 듣는 것을 통과하면 이 과목은 채워짐(')
    return ' | '.join(x for x in ('%s %s' % (node['name'], GF._catalog(kg, node)), '편성 ' + when if when else '', state, need) if x), bool(hit)


def _when(a):
    year, term = str(a.get('year') or ''), str(a.get('term') or '')
    return '전 학년' if year == '전' else year.replace('.', '·') + '학년', (term + '학기' if re.fullmatch(r'[\d,·.]+', term) else term)


def by_level(kg, user, courses, result=None):
    """질문이나 질문 풀이가 편성을 말하면('이수한 전공선택 중 2학년 편성 과목은 몇 개', '남은 전공필수 중 3학년 1학기에 편성된 과목') 학생의 전공 과목과
    아직 이수하지 않은 전공필수(엔진의 빠진 과목)를 편성표 학년으로 나눠 준다. [12-24 새판코드-3] 과목마다 한 번만 — 학점을 얻은 기록이 있으면 이수함, 없고 성적이 빈 기록이 있으면
    지금 듣는 과목, 둘 다 아니면 학점을 얻지 못한 과목(전에는 F·W·재수강 앞 기록까지 한 줄로 세고, 남은 과목의 편성 학기가 없었다)."""
    if '편성' not in '%s %s' % (user.get('질문') or '', user.get('질문 풀이') or '') and not _LEVEL_ASK.search(str(user.get('질문') or '')): return None
    by_code, kept, best = {n['attrs'].get('code'): n for n in kg.courses.values()}, {id(c) for c in C.counted(courses)}, {}
    for c in courses:
        node, grade = by_code.get(c.get('학수번호')), (c.get('성적') or '').strip().upper()
        if node is None or not node['attrs'].get('year') or G._cat(c.get('이수구분'))[0] != '전공' or (grade in G.PASS_GRADES and id(c) not in kept): continue
        rank = 0 if grade in G.PASS_GRADES else 1 if not grade else 2
        if c['학수번호'] not in best or rank <= best[c['학수번호']][0]: best[c['학수번호']] = (rank, node, G._cat(c.get('이수구분'))[1] or '전공', GF._state(c))
    out, left, kinds = {}, {}, ('이수함', '지금 듣는 과목(성적이 아직 없음)', '들었지만 학점을 얻지 못함')
    def put(node, label, state):
        year, term = _when(node['attrs']); out.setdefault(year, {}).setdefault(label, []).append((node, '%s(%s)' % (node['name'], ', '.join(x for x in (term, state) if x))))
    for rank, node, small, state in best.values(): put(node, '%s · %s' % (small, kinds[rank]), state if rank != 1 else '')
    missing = {G._n(x) for r in (result or {}).get('요건별') or [] if r.get('결과') == '부족' for x in r.get('빠진 과목') or []}
    for code, node in by_code.items():
        if G._n(node['name']) in missing and node['attrs'].get('year'):
            year, term = _when(node['attrs']); state = {1: '지금 듣는 중', 2: best[code][3]}.get(best[code][0]) if code in best else ''
            left.setdefault(year, []).append('%s(%s)' % (node['name'], ', '.join(x for x in (term, state) if x)))   # [12-25] 학생이 들은 과목과 섞이지 않게 따로
    total = lambda v: G._num(sum((n['attrs'].get('credits') or 0) for n, _t in v))
    got = {LEVELS: {y: {k: '%d과목 %s학점: %s' % (len(v), total(v), ', '.join(t for _n, t in v)) for k, v in x.items()} for y, x in sorted(out.items())}, LEFT: {y: ', '.join(v) for y, v in sorted(left.items())}}
    return {k: v for k, v in got.items() if v} or None


def supply(kg, sel, user, courses, asked=None, result=None):
    """→ 더할 칸(dict). 본인 기록 질문에서만 부른다. user는 값표로 바꾸기 전의 작성 입력(근거가 든 것).
    asked(물은 항목)가 있으면 값표가 이미 물은 값을 준 것이라 고른 항목의 원문·과목은 더하지 않는다(더하면 있는 값을 두고 규정을 다시 풀어 씀 — 1차 실측 나음 3·나쁨 6)."""
    level = by_level(kg, user, courses, result)
    picked = [i for i in sel.get('nodes') or [] if i in kg.nodes]; ruled = {kg.nodes[i]['name'] for i in picked if kg.nodes[i]['kind'] == '규정'} if GF._AGAIN_MAY.search(str(user.get('질문') or '')) else {kg.nodes[i]['name'] for i in sel.get('이전 학번 규정') or [] if i in kg.nodes}   # [12-25 F294]
    if asked and not ruled: return level or {}   # [12-25 F192] 고르기가 규정을 짚었으면('재수강 되는 거야 그거?') 그 규정의 원문은 준다
    owned = {i for ids in GR.row_ids(kg).values() for i in ids} | {kg.by_role('grad_overview')}
    names = {kg.nodes[i]['name']: i for i in picked}
    items = [it for v in user.values() if isinstance(v, list) for it in v if isinstance(it, dict) and it.get('항목')]   # '근거'와 적용연도가 다른 자료의 대조용 묶음
    past = any(kg.nodes[i]['kind'] in ('규정', '경과조치 항목') for i in picked)
    rules = [_slim(it) for it in items if (it.get('항목') in names and names[it['항목']] not in owned and kg.nodes[names[it['항목']]]['kind'] != '영역') or (past and it.get('종류') == '원문 표 대조')]
    rules = [r for r in rules if len(r) > 1 and (not asked or r.get('항목') in ruled)]
    cut = []
    while rules and len(str(rules).encode('utf-8')) > MAX_BYTES: cut.insert(0, rules.pop().get('항목'))
    out = {KEY: rules} if rules else {}
    if cut: out[CUT] = cut   # [12-24 새판코드-8] 빠진 것을 알림
    if asked: out.update(level or {}); return out
    codes = []
    for it in items:
        if it.get('항목') in names and names[it['항목']] != kg.by_role('grad_overview'): _codes([it.get('과목'), it.get('값 행')], codes)
    nodes = [kg.courses[c] for c in codes if c in kg.courses]
    asked = set(sel.get('courses') or [])   # 과목을 짚어 물은 것은 '물은 항목'이 이미 값을 줌
    must = bool(result) and result.get('결론') not in (None, '판정하지 않음') and _must_ask(user.get('질문')) and not _other_major(kg, user.get('질문'), user.get('질문 풀이'))   # [12-26 F543]
    lines = [_course(kg, n, courses, must) for n in nodes if n.get('id') not in asked]
    if len(lines) > MAX_COURSES: lines = [x for x in lines if x[1]]
    if lines: out[COURSES] = [x[0] for x in lines]
    if level: out.update(level)
    return out


NOW = '지금 듣는 과목(성적이 아직 없음)'


def _once(courses):
    """[12-25 T1] 같은 과목이 앞 기록과 지금 듣는 기록으로 두 번 적히지 않게 과목마다 하나."""
    return list({c.get('학수번호') or c.get('과목명'): c for c in courses}.values())


def now(asked, courses, after):
    """물은 요건 줄에 '들은 과목'만 있고 지금 듣는 과목 이름이 없던 것 — 같은 요건에 드는 수강 중 과목의 이름을 더한다."""
    if not after: return
    blank = {c.get('학수번호') for c in courses if not str(c.get('성적') or '').strip()}
    for name, cell in ((asked or {}).get('요건') or {}).items():
        try: had, will = C._picked(courses, name), C._picked(after[1], name)
        except (KeyError, StopIteration): continue
        codes = {c.get('학수번호') for c in had}
        names, again = GF._names(_once(c for c in will if c.get('학수번호') in blank - codes)), GF._names(_once(c for c in will if c.get('학수번호') in blank & codes))
        text = ' / '.join(([names] if names else []) + (['이미 이수했고 다시 듣는 중: %s' % again] if again else []))   # [12-24 새판코드-7] 통과한 뒤 다시 듣는 과목이 빠지던 것
        if text: cell[NOW] = text
