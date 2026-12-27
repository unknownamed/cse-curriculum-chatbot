"""[12-22 P262 s — 사용자 "구조 바꾸기로 진행하자", 설계 구조설계_본인질문_20261222.md ②] 본인 질문의 물은 값을 프로그램이 계산한다(모델 없음).

고르기가 낸 '물은 것'(연산 + 항목 [+ 과목 언급 · 가정])과 엔진 결과(grad_judge.judge)·성적표 과목 표로 **물은 값만** 만든다.
  - 과목 수·합·목록: 엔진이 학점에 넣는 과목 기준(성적이 취득인 과목, 같은 학수번호는 마지막 하나 — grad_judge.judge와 같은 규칙).
  - 이수 여부: 들음(학기·학점·성적) / 안 들음 / 성적 미확정(취득 성적이 아님). 이름을 잇지 못하면 '이름을 찾지 못함'.
  - 가정: 과목 표에 더하거나 뺀 사본으로 엔진을 다시 돌려 앞뒤 값을 견줌. 이미 취득한 과목을 더하면 학점이 늘지 않는다고 적음.
  - 판정하지 않는 학생(엔진 결론 '판정하지 않음'): 요건 비교는 '판정하지 않음 + 이유'만. 과목 이수 여부·목록과 와글이 보여 준 총취득학점은 전하되 기준과 견주지 않음(P274).
  - 엔진이 정하지 않은 것은 정하지 않는다(졸업 가능 단정 없음 — 결론은 엔진 글자 그대로).
항목 어휘는 엔진이 실제로 내는 요건 이름(빈 2026 성적표로 엔진을 돌려 얻음) + 학점 합계의 '확대교양' + '과목' + '전체'. 낱말 목록·문항 분기 없음."""
import copy
import re
import unicodedata

from . import grad_judge as G

OPS = ('전체 판정', '충족 여부', '학점', '과목 수', '과목 목록', '이수 여부', '부족한 것', '기준보다 넘은 것', '확인 못 한 것', '가정')
EXTRA_ITEMS = ('확대교양', '과목', '전체')
_ITEMS = {}


def items(kg):
    """엔진 요건 이름(그래프마다 한 번 계산) + 확대교양·과목·전체."""
    key = getattr(kg, 'sha256', id(kg))
    if key not in _ITEMS:
        current = kg.nodes[kg.by_role('current_students')]['attrs']['admission_year']
        r = G.judge(kg, {'department': '컴퓨터공학과', 'admission_year': current, 'courses': [], 'wagle_summary': {}}, None)
        names = [x['요건'] for x in r.get('요건별') or []]
        _ITEMS[key] = tuple(dict.fromkeys(names + list(EXTRA_ITEMS)))
    return _ITEMS[key]


def _n(s):
    # 붙여 넣은 글은 NFKC를 거쳐 '대학영어Ⅰ'이 '대학영어I'로 읽힌다 — 견줄 때는 두 쪽을 같은 꼴로
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', str(s or ''))).casefold()


def counted(courses):
    """엔진이 학점에 넣는 과목: 취득 성적, 같은 학수번호는 마지막 하나(0학점 과목은 반복 이수도 따로 남김 — 엔진의 횟수 셈과 같게)."""
    keep, zero = {}, []
    for c in courses:
        g = (c.get('성적') or '').upper()
        if g not in G.PASS_GRADES:
            continue
        if not c.get('학점'):
            zero.append(c)
        keep[c.get('학수번호') or c.get('과목명')] = c
    seen = {id(c) for c in keep.values()}
    return list(keep.values()) + [c for c in zero if id(c) not in seen]


def _area(item):
    """항목 → 과목 거르기(큰 구분·작은 구분·세부). None이면 전체."""
    if item in ('전체', '졸업학점', '과목', None):
        return lambda big, small, sub: big in ('교양', '전공', '자유선택')
    if item in ('교양 학점', '교양 잔여학점', '교양 인정 상한'):
        return lambda big, small, sub: big == '교양'
    if item == '기초교양 학점':
        return lambda big, small, sub: small == '기초교양'
    if item in ('균형교양 학점', '균형교양 영역'):
        return lambda big, small, sub: small == '균형교양'
    if item == '확대교양':
        return lambda big, small, sub: small == '확대교양'
    if item == '전공 학점':
        return lambda big, small, sub: big == '전공'
    if item in ('전공필수 학점', '전공필수 과목'):
        return lambda big, small, sub: small == '전공필수'
    if item == '전공선택 학점':
        return lambda big, small, sub: small == '전공선택'
    if item == '졸업 잔여학점':
        return lambda big, small, sub: big == '자유선택'
    return lambda big, small, sub: small == '기초교양' and _n(sub) == _n(item)   # 미래설계·AI융합기초·열린사고와표현·글로벌의사소통


def _course(c):
    return {k: c.get(k) for k in ('년도', '학기', '이수구분', '과목명', '학점', '성적') if c.get(k) not in (None, '')}


def _picked(courses, item):
    f = _area(item)
    out = []
    for c in counted(courses):
        big, small = G._cat(c.get('이수구분'))
        if f(big, small, G._sub(c.get('이수구분'))):
            out.append(c)
    return out


def _row(result, item):
    for r in result.get('요건별') or []:
        if r['요건'] == item:
            return {k: v for k, v in r.items() if k not in ('근거', '확정한 것')}
    return None


def _total(result, item):
    sums = result.get('학점 합계') or {}
    key = {'졸업학점': '인정 학점', '교양 학점': '교양 이수', '교양 잔여학점': '교양 인정', '기초교양 학점': '기초교양', '균형교양 학점': '균형교양', '균형교양 영역': '균형교양',
           '전공 학점': '전공', '전공필수 학점': '전공필수', '전공필수 과목': '전공필수', '전공선택 학점': '전공선택', '졸업 잔여학점': '자유선택', '확대교양': '확대교양'}.get(item)
    return (key, sums[key]) if key in sums else (None, None)


def _num(text):
    m = re.search(r'(\d+(?:\.\d+)?)', str(text or ''))
    return float(m.group(1)) if m else None


def match_course(kg, mention, courses):
    """학생이 쓴 과목 언급 → (성적표 과목 목록, 그래프 과목 [(학수번호, 이름, 학점, 이수구분)], 잇기 방식)."""
    from .confirm import resolve_name
    hit = resolve_name(kg, mention) if mention else {'종류': None, '대상': []}
    if mention and not hit.get('대상'):   # 붙여 넣은 성적표를 거친 로마숫자는 영문 글자다('대학영어I') — 한글 바로 뒤의 I·II·III을 숫자로 바꿔 한 번 더
        hit = resolve_name(kg, re.sub(r'(?<=[가-힣])\s*(I{1,3})(?![A-Za-z])', lambda m: str(len(m[1])), unicodedata.normalize('NFKC', str(mention))))
    graph = []
    if hit.get('종류') == '과목':
        for code in hit['대상']:
            c = kg.courses.get(code) or {}
            a = c.get('attrs') or {}
            graph.append((a.get('code') or code, c.get('name'), a.get('credits'), a.get('classification')))
    codes = {g[0] for g in graph} | {code for code in hit.get('대상') or [] if isinstance(code, str)}
    names = {_n(g[1]) for g in graph if g[1]} | ({_n(mention)} if mention else set())
    by_name = [c for c in courses if _n(c.get('과목명')) in names]
    if by_name:   # 과목명이 맞는 행 먼저(학수번호는 같고 과목명이 다른 행은 같은 과목으로 보지 않음)
        return by_name, graph, hit.get('방식')
    others = {_n(c.get('name')) for c in kg.courses.values()} - names   # 번호가 같고 이름이 자료의 다른 과목이면 다른 과목(GEA8617), 아니면 표기만 다른 같은 과목(grad_record._find와 같은 규칙)
    by_code = [dict(c, 과목명_다름=True) if _n(c.get('과목명')) in others else c for c in courses if c.get('학수번호') in codes]
    return by_code, graph, hit.get('방식')


# 항목에 딸린 값(물은 항목의 값을 답하는 데 쓰는 것만 — 다른 요건은 넣지 않음)
_PARTS = {'전공 학점': ('전공필수', '전공선택', '전공기초'), '교양 학점': ('기초교양', '균형교양', '확대교양'),
          '교양 잔여학점': ('교양 인정', '기초교양', '균형교양', '확대교양')}
_CHILD_ROWS = {'기초교양 학점': ('미래설계', 'AI융합기초', '열린사고와표현', '글로벌의사소통'), '균형교양 학점': ('균형교양 영역',)}
_GE = ('교양 학점', '교양 잔여학점', '확대교양')
# 충족 여부·부족한 것을 큰 구분(교양·전공)으로 물으면 그 구분의 세부 요건 행도(교양 학점 하나만 충족이어도 세부가 부족할 수 있음)
_GROUP_ROWS = {'교양 학점': ('기초교양 학점', '미래설계', 'AI융합기초', '열린사고와표현', '글로벌의사소통', '균형교양 학점', '균형교양 영역', '교양 잔여학점'),
               '전공 학점': ('전공필수 학점', '전공필수 과목', '전공선택 학점')}


def _missing_credits(kg, row):
    if row and row.get('빠진 과목'):
        by = {c['name']: c['attrs'].get('credits') for c in kg.courses.values()}
        row = dict(row, **{'빠진 과목 학점': {n: by.get(n) for n in row['빠진 과목'] if by.get(n) is not None}})
    return row


def _detail(kg, result, item, courses, op=None):
    """항목 하나의 값: 요건 행, 이수 학점·과목 수, 세부 학점, 기준보다 넘은 학점, (교양) 인정 상한까지 남은 학점, 딸린 영역 행·영역별 과목."""
    out = {}
    r = _missing_credits(kg, _row(result, item))
    if r: out['요건 행'] = r
    key, val = _total(result, item)
    if key: out['이수 학점(%s)' % key] = val
    if item not in ('전체', '과목', None, '졸업학점', '교양 잔여학점'):
        picked = _picked(courses, item)
        out['학점에 넣은 과목 수'] = len(picked)
    sums = result.get('학점 합계') or {}
    if item in _PARTS:
        out['세부 학점'] = {k: sums[k] for k in _PARTS[item] if k in sums}
    if r and r.get('결과') == '충족':
        need, have = _num(r.get('기준')), _num(r.get('학생'))
        if need is not None and have is not None and '학점' in str(r.get('기준')):
            out['기준보다 넘은 학점'] = G._num(max(0, have - need))
    if item in _GE:
        cap = kg.nodes[kg.by_role('credit_cap')]['attrs'].get('value')
        got = sums.get('교양 이수')
        if cap is not None and got is not None:
            out['교양 인정 상한'] = '%s학점까지 졸업학점에 인정' % cap
            out['상한까지 남은 학점'] = G._num(max(0, cap - got))
    names = _CHILD_ROWS.get(item, ()) + (_GROUP_ROWS.get(item, ()) if op in ('충족 여부', '부족한 것') else ())
    kids = [_missing_credits(kg, x) for x in (_row(result, k) for k in dict.fromkeys(names)) if x]
    if kids: out['딸린 요건 행'] = kids
    if item in ('균형교양 영역', '균형교양 학점'):
        per = {}
        for c in _picked(courses, item):
            per.setdefault(G._sub(c.get('이수구분')) or '영역 표시 없음', []).append('%s(%s학점)' % (c.get('과목명'), G._num(c.get('학점') or 0)))
        out['영역별 과목'] = per
    return out


def _taken(kg, mention, courses):
    found, graph, how = match_course(kg, mention, courses)
    if not found and not graph:
        return {'과목 언급': mention, '이수 여부': '이름을 찾지 못함(성적표·교육과정 과목 어디에도 잇지 못함)'}
    if not found:
        return {'과목 언급': mention, '이수 여부': '안 들음(이수 내역에 없음)', '교육과정 과목': [g[1] for g in graph if g[1]]}
    if all(c.get('과목명_다름') for c in found):
        return {'과목 언급': mention, '이수 여부': '확인 필요 — 학수번호만 같은 다른 이름의 과목이 이수 내역에 있음',
                '교육과정 과목': [g[1] for g in graph if g[1]], '이수 내역의 행': [_course(c) for c in found]}
    passed = [c for c in found if (c.get('성적') or '').upper() in G.PASS_GRADES]
    if passed:
        return {'과목 언급': mention, '이수 여부': '들음', '취득 횟수': len(passed), '이수 기록': [_course(c) for c in passed]}
    return {'과목 언급': mention, '이수 여부': '성적 미확정·미취득(취득 성적 아님)', '이수 기록': [_course(c) for c in found]}


def _shortage(result, item=None):
    rows = [r for r in result.get('요건별') or [] if r['결과'] != '충족' and (item in (None, '전체') or r['요건'] == item)]
    return [{k: v for k, v in r.items() if k not in ('근거', '확정한 것')} for r in rows]


def _shortage_kg(kg, result, item=None):
    return [_missing_credits(kg, r) for r in _shortage(result, item)]


def _over(result, item=None):
    out = []
    for r in result.get('요건별') or []:
        if r['결과'] != '충족' or (item not in (None, '전체') and r['요건'] != item):
            continue
        need, have = _num(r.get('기준')), _num(r.get('학생'))
        if need is not None and have is not None and '학점' in str(r.get('기준')) and have > need:
            out.append({'요건': r['요건'], '기준': r['기준'], '학생': r['학생'], '넘은 학점': G._num(have - need)})
    return out


def _unsure(result):
    return [{k: v for k, v in u.items() if k != '근거'} for u in result.get('확인하지 못한 요건') or []] + \
           [{'요건': r['요건'], '결과': '확인하지 못함', **({'설명': r['설명']} if r.get('설명') else {})}
            for r in result.get('요건별') or [] if r['결과'] == '확인하지 못함']


def _transcript(state):
    t = state['transcript']
    return G.view(t)


_COUNT = {'한': 1, '하나': 1, '두': 2, '둘': 2, '세': 3, '셋': 3, '네': 4, '넷': 4}


def _area_said(kg, mention):
    """[12-24 성적표계산-4] 과목이 아니라 교양 영역으로 말한 가정('인문예술 3학점짜리 하나') → (이수구분 글, 최소 학점, 최대 학점). 영역 이름과 그 영역 과목의 학점은 그래프에서 읽는다."""
    from .confirm import resolve_name
    R, areas = G.Rules(kg), {}
    for big in ('기초교양', '균형교양', '확대교양'):
        for a in kg.targets(R.a(big), '구성'):
            credit = sorted({n['attrs']['credits'] for code, n in kg.courses.items() if n['attrs'].get('credits') and (R.course_area.get(n['attrs'].get('code')) or R.course_area.get(code)) == a})
            if credit: areas[a] = ('%s-%s' % (big, kg.nodes[a]['name']), credit[0], credit[-1])
    hit = resolve_name(kg, mention)
    found = [areas[x] for x in hit.get('대상') or [] if x in areas] if hit.get('종류') == '항목' else []
    words = {_n(w) for w in re.split(r'[\s,/·]+', str(mention))} | {_n(mention)}
    found = found or [v for a, v in areas.items() if _n(kg.nodes[a]['name']) in words]
    if len(found) != 1: return None
    cls, low, high = found[0]
    said = re.search(r'(\d+(?:\.\d+)?)\s*학점', str(mention)); many = re.search(r'(\d+|%s)\s*(?:과목|개)' % '|'.join(_COUNT), str(mention))
    n = (int(many[1]) if many[1].isdigit() else _COUNT[many[1]]) if many else 1
    if said: low = high = G._num(float(said[1]))
    return cls, low * n, high * n


def _spoken(graph, talk):
    """이름이 걸린 과목 가운데 이 대화에 이름이 그대로 나온 것(긴 이름부터 — '표준현장실습1'이 '현장실습1'로도 세이지 않게)."""
    text, hit = _n(talk), []
    for g in sorted(graph, key=lambda g: -len(_n(g[1]))):
        if _n(g[1]) and _n(g[1]) in text: hit.append(g); text = text.replace(_n(g[1]), '|')
    return hit


def _suppose(kg, state, result, courses, ask, talk=''):
    """가정한 과목·학점을 더하거나 뺀 값(엔진으로 다시 판정). [12-24 성적표계산-2·3·4·7 — 과목·문장 목록 없이 유형마다 규칙 하나]
    학점 0과 '모름'을 가른다 · 더할 칸과 뺄 칸에 같은 과목이면 빼기만 · 성적표에 이미 적힌(아직 취득하지 않은) 과목은 그 줄의 이수구분·학점으로 더한다 ·
    뺄 과목을 듣는 중이면 그 줄만 빼고, 나머지 듣는 과목을 모두 통과했을 때와 견준다 · 후보가 여럿이고 이수구분·학점이 다르면 이 대화에 이름이 나온 것으로 좁히고, 그래도 다르면 더하지 않고 후보를 적는다 ·
    과목이 아니라 교양 영역을 말하면 그 영역으로 더한다(학점을 말하지 않았으면 그 영역 과목의 최소·최대 두 값)."""
    sup, t = ask.get('가정') or {}, _transcript(state)
    base, jolup = copy.deepcopy(t['courses']), state.get('jolup') if isinstance(state.get('jolup'), dict) else None
    grade = lambda c: (c.get('성적') or '').strip().upper()
    notes, rows, spans, left, gone, later, alike = [], [], [], [], set(), False, set()
    say = lambda text, **who: notes.append(dict(who, 처리=text + (' (말한 이름과 한 글자 다른 과목으로 봄)' if who.get('과목 언급') in alike else '')))

    def find(mention):   # 성적표에 말한 이름 그대로인 줄이 있으면 그 줄만('파이썬프로그래밍'이 '인공지능시대의파이썬프로그래밍'까지 걸리지 않게)
        found, graph, how = match_course(kg, mention, base)
        found = [c for c in found if not c.get('과목명_다름')]; same = [c for c in found if _n(c.get('과목명')) == _n(mention)]
        if same: graph = [g for g in graph if _n(g[1]) == _n(mention)]   # 성적표에 그 이름 그대로 있으면 이름이 비슷한 교육과정 과목은 다른 과목(타과 '경영학원론' ↔ 균형교양 '경제학원론')
        elif how == '한 글자 다른 과목명': alike.add(mention)
        return same or found, graph

    def mine(mention):   # 뺄 과목은 자기 성적표의 과목이다: 이름 일부만 말했고('실습 그거') 성적표에 걸리는 과목이 하나뿐이면 그 과목
        part = [c for c in base if len(_n(mention)) > 1 and _n(mention) in _n(c.get('과목명'))]
        if len({_n(c.get('과목명')) for c in part}) > 1: part = [c for c in part if _n(c.get('과목명')) in _n(talk)]
        return part if len({_n(c.get('과목명')) for c in part}) == 1 else []

    who = lambda mention: tuple(sorted(str(g[0]) for g in find(mention)[1])) or _n(mention)
    drops = list(dict.fromkeys(sup.get('뺄 과목') or [])); dropped = {who(m) for m in drops} | {_n(m) for m in drops}
    for m in sup.get('더할 과목') or []:
        if _n(m) in dropped or who(m) in dropped: continue
        found, graph = find(m)
        if not any(_n(c.get('과목명')) == _n(m) for c in found):   # [12-24 확인 성적표계산 3-2] 이름 일부만 말함('캡스톤 들으면'): 이미 취득한 후보는 빼고 남은 후보로
            had = {x for c in base if grade(c) in G.PASS_GRADES for x in (c.get('학수번호'), _n(c.get('과목명')))}; rest = [g for g in graph if g[0] not in had and _n(g[1]) not in had]   # 성적표의 번호가 교육과정과 달라도 이름이 같으면 취득한 과목
            if rest: graph, found = rest, [c for c in found if grade(c) not in G.PASS_GRADES and c.get('학수번호') not in had]
        if any(grade(c) in G.PASS_GRADES for c in found):
            say('이미 취득한 과목이라 더해도 학점이 늘지 않음', **{'과목 언급': m}); continue
        if found:
            c = found[-1]; rows.append(dict(c, 성적='P'))
            say('%s(%s, %s학점)을 통과한다고 보고 다시 판정' % (c.get('과목명'), c.get('이수구분'), G._num(c.get('학점') or 0)), **{'과목 언급': m}); continue
        if len({(g[2], g[3]) for g in graph}) > 1: graph = _spoken(graph, talk) or graph
        kinds = {(g[2], g[3]) for g in graph}
        if len(kinds) == 1 and None not in next(iter(kinds)):
            code, name, credit, cls = graph[0]
            rows.append({'년도': None, '학기': None, '이수구분': cls, '학수번호': code, '과목명': name, '학점': credit, '성적': 'P'})
            say('%s(%s, %s학점)을 들었다고 보고 다시 판정' % (name, cls, G._num(credit)), **{'과목 언급': m}); continue
        if graph:
            same = {g[3] for g in graph}
            if len(same) == 1 and None not in same and all(g[2] is not None for g in graph) and len(graph) <= 6:   # [12-25 F171] '현장실습 하면 전공 얼마나 채워져?'
                left.append(m); say('이수하면 %s 학점에 %s이 들어감(이름이 걸리는 과목마다 학점이 서로 달라 하나로 계산하지 않음)' % (graph[0][3].split('-')[0], ', '.join('%s은 %s학점' % (g[1], G._num(g[2])) for g in graph)), **{'과목 언급': m}); continue
            left.append(m); say('이름이 걸리는 과목이 %d개이고 이수구분·학점이 서로 달라 계산하지 않음: %s' % (len(graph), ', '.join('%s(%s %s학점)' % (g[1], g[3], g[2]) for g in graph[:6])), **{'과목 언급': m}); continue
        area = _area_said(kg, m)
        if area:
            spans.append(area); say('%s %s학점을 더 들었다고 보고 다시 판정' % (area[0], G._num(area[1]) if area[1] == area[2] else '%s~%s' % (G._num(area[1]), G._num(area[2]))), **{'과목 언급': m}); continue
        left.append(m); say('교육과정 과목에 잇지 못해 더하지 않음', **{'과목 언급': m})
    for m in drops:
        found, graph = find(m); found = found or (mine(m) if not any(_n(g[1]) == _n(m) for g in graph) else []); now = [c for c in found if not grade(c)]
        names = ', '.join(dict.fromkeys(str(c.get('과목명')) for c in now or found))
        if now:
            later = True; kept = [c for c in found if grade(c) in G.PASS_GRADES and c.get('학점')]   # 재수강 중인 과목(0학점 과목은 여러 번 듣는 것이라 뺌)
            say('%s 과목을 통과하지 못하고(또는 듣지 않고) 나머지 듣는 과목은 모두 통과했다고 보고 다시 판정%s' % (names, '(앞에서 취득한 성적은 그대로 남는다고 봄 — 다시 들은 과목이 F일 때 앞 학점이 남는지는 자료가 정하지 않음)' if kept else ''), **{'과목 언급': m})
        elif found: say('%s 과목을 듣지 않았다고 보고 다시 판정' % names, **{'과목 언급': m})
        elif not graph: left.append(m); say('이수 내역과 교육과정 과목에 잇지 못해 계산하지 않음', **{'과목 언급': m}); continue
        else: say('이수 내역에 없는(듣지 않은) 과목이라 듣지 않으면 지금 값 그대로', **{'과목 언급': m})
        gone |= {id(c) for c in now or found}
    for x in sup.get('학점') or []:
        item, credit = x.get('항목'), x.get('학점')
        cls = {'교양 학점': '확대교양', '교양 잔여학점': '확대교양', '확대교양': '확대교양', '기초교양 학점': '기초교양', '균형교양 학점': '균형교양',
               '전공 학점': '전공선택', '전공선택 학점': '전공선택', '전공필수 학점': '전공필수', '졸업 잔여학점': '자유선택', '졸업학점': '자유선택'}.get(item)
        if not cls or not isinstance(credit, (int, float)) or credit <= 0:
            say('어느 구분 학점인지 정할 수 없어 더하지 않음', 항목=item, 학점=credit); continue
        same = next((r for r in rows if G._cat(r.get('이수구분'))[1] == cls and r.get('학점') == credit), None)
        near = next((k for k, s in enumerate(spans) if s[0].split('-')[0] == cls and s[1] <= credit <= s[2]), None)
        if same: say('앞에서 더한 %s의 학점이라 한 번만 더함' % same.get('과목명'), 항목=item); continue
        if near is not None: spans[near] = (spans[near][0], credit, credit); say('앞에서 더한 %s의 학점(%s학점)' % (spans[near][0], G._num(credit)), 항목=item); continue
        spans.append((cls, credit, credit)); say('%s %s학점을 더 들었다고 보고 다시 판정' % (cls, G._num(credit)), 항목=item)
    passing = lambda cs: [dict(c, 성적='P') if later and not grade(c) else c for c in cs]
    def run(pick):
        extra = [{'년도': None, '학기': None, '이수구분': s[0], '학수번호': '(가정)%d' % k, '과목명': '(가정) %s %s학점' % (s[0], G._num(s[pick])), '학점': s[pick], '성적': 'P'} for k, s in enumerate(spans)]
        return G.judge(kg, dict(t, courses=passing([c for c in base if id(c) not in gone]) + rows + extra), jolup)
    before = G.judge(kg, dict(t, courses=passing(base)), jolup) if later else result
    low = run(1); high = run(2) if any(s[1] != s[2] for s in spans) else low
    cell = lambda r: r and dict({'학생': r.get('학생'), '결과': r.get('결과')}, **({'부족': r['부족']} if r.get('부족') else {}))
    old, most = {r['요건']: r for r in before.get('요건별') or []}, {r['요건']: r for r in high.get('요건별') or []}
    changed = []
    for r in low.get('요건별') or []:
        a, b, h = cell(old.get(r['요건'])), cell(r), cell(most.get(r['요건']))
        if a and (a['학생'], a['결과']) == (b['학생'], b['결과']) == (h['학생'], h['결과']): continue
        changed.append({'요건': r['요건'], '기준': r.get('기준'), '지금': a, '가정하면': b, **({'많으면': h} if h != b else {})})
    a, b, h = before.get('학점 합계') or {}, low.get('학점 합계') or {}, high.get('학점 합계') or {}
    sums = {k: '%s → %s학점' % (a.get(k), b[k] if b[k] == h[k] else '%s~%s' % (b[k], h[k])) for k in b if not a.get(k) == b[k] == h[k]}   # [12-23 ②]
    return {'연산': '가정', '가정한 뒤 요건별': low.get('요건별') or [], '바탕': PASS_ALL_KEY if later else '지금', '계산함': bool(rows or spans or gone), '넣지 못한 것': left, '학점 합계의 변화': sums, '가정 처리': notes, '바뀌는 요건': changed,
            '지금 결론': before.get('결론'), '가정한 뒤 결론': low.get('결론') if low.get('결론') == high.get('결론') else '%s 또는 %s(학점에 따라)' % (low.get('결론'), high.get('결론'))}


def compute(kg, state, result, courses, asked):
    """asked = 고르기의 '물은 것' 목록 → 계산한 값 목록(문장 아님)."""
    out = []
    judged = result.get('결론') != '판정하지 않음'
    for ask in asked or []:
        op, item, mention = ask.get('연산'), ask.get('항목'), ask.get('과목 언급')
        if op == '이수 여부' or (item == '과목' and mention and op not in ('가정',)):
            out.append(dict(_taken(kg, mention, courses), 연산='이수 여부')); continue
        if op in ('과목 목록', '과목 수'):
            picked = _picked(courses, item)
            row = {'연산': op, '항목': item, '과목 수': len(picked), '학점 합': G._num(sum(c.get('학점') or 0 for c in picked))}
            if op == '과목 목록':
                row['과목'] = [_course(c) for c in picked]
            if judged:
                row.update({k: v for k, v in _detail(kg, result, item, courses).items() if k != '학점에 넣은 과목 수'})
            out.append(row); continue
        if not judged:
            row = {'연산': op, '항목': item, '결론': '판정하지 않음', '이유': (result.get('범위') or {}).get('판정하지 않는 이유')}
            total = ((state.get('transcript') or {}).get('wagle_summary') or {}).get('총취득학점')
            if op == '학점' and item in ('졸업학점', '전체') and total is not None:
                row['와글이 보여 준 총취득학점(기준과 견주지 않음)'] = total
            out.append(row); continue
        if op == '전체 판정' or (op == '충족 여부' and item in ('전체', None)):
            out.append({'연산': '전체 판정', '결론': result.get('결론'), '충족하지 못한 요건': _shortage_kg(kg, result),
                        '확인하지 못한 요건': [u['요건'] for u in _unsure(result)]}); continue
        if op in ('충족 여부', '학점'):
            row = dict({'연산': op, '항목': item}, **_detail(kg, result, item, courses, op))
            if len(row) == 2: row['계산'] = '이 항목의 값을 엔진이 내지 않음'
            out.append(row); continue
        if op == '부족한 것':
            row = {'연산': op, '항목': item, '충족하지 못한 요건': _shortage_kg(kg, result, item)}
            if item not in (None, '전체'): row.update(_detail(kg, result, item, courses, op))
            out.append(row); continue
        if op == '기준보다 넘은 것':
            row = {'연산': op, '항목': item, '기준보다 넘은 것': _over(result, item)}
            if item not in (None, '전체'): row.update(_detail(kg, result, item, courses))
            out.append(row); continue
        if op == '확인 못 한 것':
            out.append({'연산': op, '확인하지 못한 요건': _unsure(result)}); continue
        if op == '가정':
            out.append(_suppose(kg, state, result, courses, ask)); continue
        out.append({'연산': op, '항목': item, '계산': '알 수 없는 연산'})
    return out


# ───────────── [12-22 P262 t — 사용자 "작게 ㄱㄱ", 설계 6절] 연산·항목 없이 본인 값표 전체 ─────────────
TABLE_HEAD = ('이 표는 학생이 화면에 넣은 지금 이수 내역으로 프로그램이 계산한 값이다. 앞 대화에 나온 값과 다르면 이 표의 값이 지금 값이다. '
              '판정은 학생이 넣은 이수 내역이 맞다는 전제의 결과다.')


def _line(c, detail=False):
    term = '-'.join(str(x) for x in (c.get('년도'), c.get('학기')) if x not in (None, ''))
    keys = (('과목명', c.get('과목명')), ('학점', c.get('학점')), ('학기', term or None))
    if detail:   # [12-22 P262 u, 설계 7절 3] 학수번호·성적(성적표 그대로)
        keys = (('과목명', c.get('과목명')), ('학수번호', None if str(c.get('학수번호') or '').startswith('(학수번호 없음') else c.get('학수번호')), ('학점', c.get('학점')), ('학기', term or None), ('성적', c.get('성적')))
    return {k: v for k, v in keys if v not in (None, '')}


def _split(cs):
    """과목들 → 큰 구분·작은 구분별 {구분: [과목]}(있는 구분만, 교양·전공은 작은 구분의 합도)."""
    out = {}
    for c in cs:
        big, small = G._cat(c.get('이수구분'))
        for k in dict.fromkeys(x for x in (big, small) if x):
            out.setdefault(k, []).append(c)
    return out


def _count(cs):
    """[P262 y, 설계 12절 2, P294] 과목 수: 같은 과목(학수번호)을 여러 번 들었으면 한 번으로 센다(횟수는 과목명 뒤에 따로)."""
    return len({c.get('학수번호') or c.get('과목명') for c in cs})


def _credits(cs):
    return G._num(sum(c.get('학점') or 0 for c in cs))


def _names(cs):
    by = {}
    for c in cs:
        big, small = G._cat(c.get('이수구분'))
        by.setdefault(small or big or '구분 없음', []).append(c.get('과목명'))
    return {k: [n + ('(%d회)' % v.count(n) if v.count(n) > 1 else '') for n in dict.fromkeys(v)] for k, v in by.items()}   # [P262 y]


def tally(courses, names=True):
    """[12-22 P262 w, 설계 9절 ①, P286] 같은 과목을 학기·연도·성적·0학점으로 센 값(전체와 이수구분별, 같은 꼴). 학점에 든 과목(counted) 기준.
    names=False면 과목명을 뺀다(규정 근거까지 싣는 '둘 다' 질문 — 과목명·성적은 값표의 과목 줄에 있음, 작성 입력 한도 때문에 근거가 잘리지 않게)."""
    passed = counted(courses)
    def group(key):
        by = {}
        for c in passed:
            k = key(c)
            if k: by.setdefault(k, []).append(c)
        return by
    def credit_cell(cs):
        return {'과목 수': _count(cs), '학점 합': _credits(cs), '구분별': {k: '%d과목 %s학점' % (_count(v), _credits(v)) for k, v in _split(cs).items()}}
    def name_cell(cs):
        return {'과목 수': _count(cs), '구분별 과목 수': {k: _count(v) for k, v in _split(cs).items()}, **({'과목명': _names(cs)} if names else {})}
    term = lambda c: '-'.join(str(x) for x in (c.get('년도'), c.get('학기')) if x not in (None, ''))
    zero, nonzero = [c for c in passed if not c.get('학점')], [c for c in passed if c.get('학점')]
    return {'과목 수': {'성적표의 과목(행)': len(courses), '학점에 든 과목': _count(passed),
                      '구분별': {k: _count(v) for k, v in _split(passed).items()},
                      '0학점 과목을 뺀 과목 수': dict({'전체': _count(nonzero)}, **{k: _count(v) for k, v in _split(nonzero).items()})},
            '0학점 과목': name_cell(zero),
            '학기별': {k: credit_cell(v) for k, v in group(term).items()},
            '연도별': {k: credit_cell(v) for k, v in group(lambda c: str(c.get('년도') or '')).items()},
            '성적별': {k: name_cell(v) for k, v in sorted(group(lambda c: c.get('성적')).items())}}


TALLY_KEY = '여러 기준으로 센 값(학점에 든 과목 기준)'
WHO_KEY = '학생(이수 내역에 적힌 학번·학과)'
GPA_KEY = '와글이 보여 준 평점(다시 계산하지 않은 값, 졸업에 필요한 평점은 원문이 정하지 않음)'
PASS_ALL_KEY = '성적이 아직 없는 과목을 모두 통과했을 때'
NOW_KEY, FAILED_KEY = '수강 중인 과목(성적이 아직 없음, 학점에 넣지 않음)', '학점을 얻지 못한 과목(F·W 등, 학점에 넣지 않음)'
OUTSIDE_KEY = '전공이 아닌 이수구분으로 이수한 컴퓨터공학과 편성표 전공 과목'


def outside_major(kg, courses, full=True):
    """[12-23 ③ P312] 전공이 아닌 이수구분으로 이수한 컴퓨터공학과 편성표 전공 과목."""
    listed = G.Rules(kg).course_by_code
    return [dict(_line(c, full), 편성표=listed[c['학수번호']]['attrs']['classification'], 성적표=c.get('이수구분')) for c in counted(courses)
            if c.get('학수번호') in listed and _n(listed[c['학수번호']]['name']) == _n(c.get('과목명')) and G._cat(c.get('이수구분'))[0] != '전공'
            and G._cat(listed[c['학수번호']]['attrs'].get('classification'))[0] == '전공']


def not_listed(kg, courses):
    """[12-25 P293] 전공 이수구분인데 학수번호도 이름도 컴퓨터공학과 편성표에 없는 과목(다른 학과의 전공)."""
    listed = G.Rules(kg).course_by_code; names = {_n(n['name']) for n in kg.courses.values()}
    return [c for c in counted(courses) if G._cat(c.get('이수구분'))[0] == '전공' and c.get('학수번호') not in listed and _n(c.get('과목명')) not in names]


def must_take(kg, c):
    """[12-25 T2] 학점을 얻지 못한 과목을 꼭 그 과목으로 다시 이수해야 하는지 — 원문의 '필수 이수' 묶음에서 정함: 모두 이수하는 묶음이면 그 과목, 택1 묶음이면 묶음의 다른 과목도 됨, 묶음에 없으면 다른 과목으로도 채움."""
    R = G.Rules(kg); code, req = c.get('학수번호'), R.a('전공필수')
    for area in [req] + kg.targets(R.a('기초교양'), '구성'):
        for s in kg.targets(area, '필수 이수')[:1]:
            ms = R.members(s)
            if code not in [m['attrs']['code'] for m in ms]: continue
            if area == req: return '졸업하려면 이 과목을 이수해야 함(전공필수 %d과목은 모두 이수)' % len(ms)
            if kg.nodes[s]['attrs'].get('choose') == '모두': return '졸업하려면 이 과목을 이수해야 함(%s 지정 과목)' % kg.nodes[area]['name']
            return '꼭 이 과목이어야 하는 것은 아님(%s: %s 가운데 1과목)' % (kg.nodes[area]['name'], ', '.join(m['name'] for m in ms))
    home = R.course_area.get(code)   # 기초교양 영역의 과목인데 그 영역의 필수 이수 묶음에는 없는 것(계열 입문 과목·유학생 대상 과목)
    for area in kg.targets(R.a('기초교양'), '구성'):
        for s in kg.targets(area, '필수 이수')[:1] if area == home else ():
            mark = next((x['세부'] for r in kg.sources(s, '대안') + kg.targets(s, '세부 규정') for x in kg.claims.get(r, []) if x.get('관계') == '선택 대상' and _n(c.get('과목명') or (R.course_by_code.get(code) or {}).get('name')) in [_n(v) for v in x.get('값') or []]), None)   # [12-25]
            return '꼭 이 과목이어야 하는 것은 아님(%s: %s 가운데 1과목%s)' % (kg.nodes[area]['name'], ', '.join(m['name'] for m in R.members(s)), '. 이 과목은 %s' % mark if mark else '이고 이 과목은 거기에 없음')
    big, small = G._cat(c.get('이수구분'))
    return '꼭 이 과목이어야 하는 것은 아님(%s: %s다른 과목으로도 채울 수 있음)' % (small or big or c.get('이수구분') or '이수구분 표시 없음', '같은 영역의 ' if small == '균형교양' else '')


def after_pass(kg, state, result, courses):
    """[12-23 ③ P310] 성적 칸이 빈 과목만 취득으로 바꿔 엔진을 다시 돌린 (결과, 과목). 빈 과목이 없으면 None."""
    if not any(not (c.get('성적') or '').strip() for c in courses):
        return None
    after = [dict(c, 성적='P') if not (c.get('성적') or '').strip() else c for c in courses]
    return G.judge(kg, dict(_transcript(state), courses=after), state.get('jolup') if isinstance(state.get('jolup'), dict) else None), after


def drop_each(kg, state, courses):
    """[12-25 F195] '이번에 듣는 거 하나 철회하면?'·'빼도 되는 거 있어?': 지금 듣는 과목을 하나씩 빼고 나머지를 모두 통과한 엔진 결과 — 이미 채운 심층상담을 빼면 모자란다고 답함."""
    now = [i for i, c in enumerate(courses) if not (c.get('성적') or '').strip()]
    if not 1 <= len(now) <= 12: return None
    def short(skip):
        rest = [dict(c, 성적='P') if not (c.get('성적') or '').strip() else c for i, c in enumerate(courses) if i != skip]
        r = G.judge(kg, dict(_transcript(state), courses=rest), state.get('jolup') if isinstance(state.get('jolup'), dict) else None)
        from .grad_short import least
        lost = {n for x in r.get('요건별') or [] if x['결과'] == '부족' for k in ('빠진 과목', '빠진 영역') for n in x.get(k) or []}   # [12-25 F204] 학점이 0이어도 빠지는 전공필수·영역
        return {**{x['요건']: x.get('부족') for x in r.get('요건별') or [] if x['결과'] == '부족'}, **{x['요건'] + '(자유선택만 세면)': least(x) for x in r.get('요건별') or [] if x['결과'] != '부족' and least(x)}}, lost
    (base, gone), free, need = short(None), [], {}
    for i in now:
        now_, lost = short(i); more = {k: v for k, v in now_.items() if k not in base or (v or 0) > (base[k] or 0)}; lost = sorted(lost - gone)
        if more or lost: need[courses[i]['과목명']] = ', '.join(['%s%s' % (k, ' %s학점 부족' % G._num(v) if v else ' 부족') for k, v in more.items()] + (['빠지게 되는 필수 과목·영역: ' + ', '.join(lost)] if lost else []))
        else: free.append(courses[i]['과목명'])
    out = {'빼도 새로 모자라게 되는 요건이 없는 과목': free or '없음', '빼면 모자라게 되는 과목': need or '없음'}
    if base: out['모두 통과해도 이미 모자란 요건'] = list(base)
    return {'지금 듣는 과목을 하나만 빼고 나머지는 모두 통과했을 때(프로그램 계산)': out}


def pass_all(kg, state, result, courses):
    """[P262 y, 설계 12절 2, P294] 성적 칸이 빈(아직 성적이 없는) 과목만 취득으로 바꾼 사본의 합. W·F 등 성적이 있는 미취득 과목은 그대로 미취득. 빈 과목이 없으면 None.
    판정 학생은 엔진을 다시 돌린 인정 학점(교양 상한·재수강 규칙 포함), 판정하지 않는 학생은 과목 학점의 단순 합(기준과 견주지 않음)."""
    if not any(not (c.get('성적') or '').strip() for c in courses):
        return None
    after = [dict(c, 성적='P') if not (c.get('성적') or '').strip() else c for c in courses]
    passed = counted(after)
    out = {'전체': {'과목 수': _count(passed), '학점 합': _credits(passed)}}
    out.update({k: {'과목 수': _count(v), '학점 합': _credits(v)} for k, v in _split(passed).items()})
    if result.get('결론') != '판정하지 않음':
        t = dict(_transcript(state), courses=after)
        got = G.judge(kg, t, state.get('jolup') if isinstance(state.get('jolup'), dict) else None)
        out['총 인정 학점'] = got['학점 합계']['인정 학점']
        out['결론'] = got['결론']   # [12-23 ③ P310] 요건별 결과까지
        out['요건별'] = [_missing_credits(kg, {k: v for k, v in r.items() if k not in ('근거', '확정한 것')}) for r in got.get('요건별') or []]
    return out


def retaken(courses):
    """[P262 y, 설계 12절 2, P294] 다시 이수한 과목 이름: 같은 학수번호(학점 있는 과목)를 취득했고, 그보다 앞에 취득 또는 F 등 미취득 성적이 있는 것. W·성적 없음은 앞 이수로 세지 않는다."""
    seen, out = set(), []
    for c in courses:
        g, code = (c.get('성적') or '').upper(), c.get('학수번호') or c.get('과목명')
        if not c.get('학점'): continue
        if g in G.PASS_GRADES and code in seen: out.append(c.get('과목명'))
        if g in G.PASS_GRADES or g in G.FAIL_GRADES: seen.add(code)
    return sorted(dict.fromkeys(out))


def table(kg, state, result, courses, detail=False, fill=False, names=True):
    """본인 값표(모든 질문에 같은 꼴, 문장 아님): 요건별 기준·학생 값·결과·부족·빠진 과목, 총 인정 학점, 구분별 학점 합·과목 수,
    기준보다 넘은 학점, 교양 인정 상한, 확인하지 못한 요건, 이수구분별 과목, 성적 미확정 과목. 판정하지 않는 학생은 그 사실·이유·과목·총취득학점만."""
    passed = counted(courses)
    full = detail   # [P262 y, 설계 12절 2, P293] 판정하지 않는 학생의 과목 줄에도 학수번호·성적(성적표 그대로)
    groups, small, codes = {}, {}, {}
    for c in passed:
        g = groups.setdefault(c.get('이수구분') or '이수구분 표시 없음', {'과목 수': 0, '학점 합': 0, '과목': []})
        first = lambda k: 0 if (c.get('학수번호') or c.get('과목명')) in codes.setdefault(k, set()) else (codes[k].add(c.get('학수번호') or c.get('과목명')), 1)[1]   # [P262 y] 같은 과목은 한 번
        g['과목 수'] += first(('묶음', c.get('이수구분'))); g['학점 합'] += c.get('학점') or 0; g['과목'].append(_line(c, full))
        big, sm = G._cat(c.get('이수구분'))
        s = small.setdefault(sm or big or '구분 없음', {'과목 수': 0, '학점 합': 0})
        s['과목 수'] += first(('구분', sm or big or '구분 없음')); s['학점 합'] += c.get('학점') or 0
    for g in list(groups.values()) + list(small.values()):
        g['학점 합'] = G._num(g['학점 합'])
    # [12-23 ③ P311] 수강 중(성적 칸이 빔)과 F·W 등을 나눔. 뒤에 같은 과목을 취득했으면 적음
    ids = {id(c) for c in passed}; last = {c.get('학수번호'): k for k, c in enumerate(courses) if (c.get('성적') or '').strip().upper() in G.PASS_GRADES}   # [12-24 성적표계산-10] 뒤에 취득한 것만 '다시 이수'
    # [12-25 T1·T2] 이수구분과, 이미 이수했는데 다시 듣는 것인지 · 꼭 그 과목이어야 하는지(판정하는 학생만)
    had, now = {c.get('학수번호') for c in passed}, {c.get('학수번호') for c in courses if not (c.get('성적') or '').strip()}
    kind = lambda c: {'이수구분': c.get('이수구분') or '이수구분 표시 없음'}
    again = lambda k, c: {'다시 이수': True} if last.get(c.get('학수번호'), -1) > k else dict({'다시 듣는 중': True} if c.get('학수번호') in now else {}, **({'꼭': must_take(kg, c)} if result.get('결론') != '판정하지 않음' else {}))
    pending = [dict(_line(c, full), **kind(c), **({'이미 이수': True} if c.get('학수번호') in had else {})) for c in courses if not (c.get('성적') or '').strip()]
    failed = [dict(_line(c, full), **kind(c), **again(k, c)) for k, c in enumerate(courses)
              if id(c) not in ids and (c.get('성적') or '').strip() and (c.get('성적') or '').upper() not in G.PASS_GRADES]
    # [12-23 ③ P312] 전공이 아닌 이수구분으로 들은 컴퓨터공학과 편성표 전공 과목(학수번호와 과목명이 모두 편성표와 같은 것)
    outside = outside_major(kg, courses, full)
    out = {'이 표': TABLE_HEAD}
    who = _transcript(state)   # [12-25 T6]
    if who.get('admission_year') or who.get('department'): out[WHO_KEY] = ' '.join(x for x in ('%s학번' % who['admission_year'] if who.get('admission_year') else '', str(who.get('department') or '')) if x)
    out['결론'] = result.get('결론')
    shown = (state.get('transcript') or {}).get('wagle_summary') or {}   # [12-24 성적표계산-11] 와글이 보여 준 평점(있을 때만, 다시 계산하지 않음)
    gpa = {x['학기']: x['평점평균'] for x in shown.get('학기별') or [] if isinstance(x, dict) and x.get('평점평균') and x.get('학기')}
    points = dict({'총평점평균': shown['총평점평균']} if shown.get('총평점평균') else {}, **({'학기별 평점평균': gpa} if gpa else {}))
    if points: out[GPA_KEY] = points
    if result.get('결론') == '판정하지 않음':
        out['판정하지 않는 이유'] = (result.get('범위') or {}).get('판정하지 않는 이유')
        total = ((state.get('transcript') or {}).get('wagle_summary') or {}).get('총취득학점')
        if total is not None:
            out['와글이 보여 준 총취득학점(기준과 견주지 않음)'] = total
        out['이수구분별 과목'] = groups
        if outside: out[OUTSIDE_KEY] = outside
        if pending: out[NOW_KEY] = pending
        if failed: out[FAILED_KEY] = failed
        other = not_listed(kg, courses)
        if other: out['전공으로 적힌 과목 가운데 %s 편성표에 없는 것' % (kg.curriculum.get('학과') or '이 학과')] = '%d과목 %s학점: %s' % (len(other), G._num(sum(c.get('학점') or 0 for c in other)), ', '.join(str(c.get('과목명')) for c in other))
        if fill: out[TALLY_KEY] = tally(courses, names)   # [P262 w] 셈만(기준값 구성은 주지 않음)
        if fill and pass_all(kg, state, result, courses): out[PASS_ALL_KEY] = pass_all(kg, state, result, courses)   # [P262 y]
        return out
    sums = result.get('학점 합계') or {}
    rows = []
    for r in result.get('요건별') or []:
        row = _missing_credits(kg, {k: v for k, v in r.items() if k not in ('근거', '확정한 것')})
        need, have = _num(r.get('기준')), _num(r.get('학생'))
        if r.get('결과') == '충족' and need is not None and have is not None and '학점' in str(r.get('기준')):
            row['기준보다 넘은 학점'] = G._num(max(0, have - need))
        rows.append(row)
    if fill:   # [P262 w] 기준값의 구성(원문이 나눠 적은 것) — 그래프에서 읽음
        from . import grad_record
        parts = grad_record.compositions(kg)
        for row in rows:
            if parts.get(row['요건']): row['기준값의 구성(원문)'] = parts[row['요건']]
    if '인정 학점' in sums: out['총 인정 학점'] = sums['인정 학점']   # P280
    out['요건별'] = rows
    out['학점 합계'] = sums
    cap = kg.nodes[kg.by_role('credit_cap')]['attrs'].get('value')
    if cap is not None and sums.get('교양 이수') is not None:
        out['교양 인정 상한'] = '%s학점까지 졸업학점에 인정' % cap
        out['교양 상한까지 남은 학점'] = G._num(max(0, cap - sums['교양 이수']))
    out['확인하지 못한 요건'] = _unsure(result)
    if fill:   # [P262 w] 판정 전제를 다른 항목과 같은 꼴로(무엇을 확인하지 못했는지를 이름에)
        what = (result.get('범위') or {}).get('확인하지 못한 전제') or []
        for u in out['확인하지 못한 요건']:
            if u.get('요건') == '판정 전제' and what: u['요건'] = '판정 전제(%s)' % ', '.join(what)
        out['확인하지 못한 요건 수'] = len(out['확인하지 못한 요건'])
    out['구분별 과목 수·학점 합'] = small
    out['이수구분별 과목'] = groups
    if fill: out[TALLY_KEY] = tally(courses, names)
    if outside: out[OUTSIDE_KEY] = outside
    if pending: out[NOW_KEY] = pending
    if failed: out[FAILED_KEY] = failed
    if fill and pass_all(kg, state, result, courses): out[PASS_ALL_KEY] = pass_all(kg, state, result, courses)   # [P262 y]
    again = retaken(courses)   # [P262 y] 엔진의 '다시 이수한 과목'(취득 뒤 다시 취득) + F 뒤에 다시 이수
    if again: out['다시 이수한 과목(앞에 들은 기록은 지워지고 뒤의 기록으로 한 번만 인정)'] = again
    return out
