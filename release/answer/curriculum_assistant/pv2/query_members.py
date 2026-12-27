"""[12-25 P225·P17·P235·P314] 조회가 센 값·합·크기만 돌려주거나 0줄로 끝났을 때, 무엇을 셌는지·고른 묶음에 무엇이 있는지를 함께 돌려준다. 모델은 다시 부르지 않는다.
  find            그 값에 든 과목 — 조회문의 앞부분(조건 그대로)으로 과목만 다시 읽는다. 조건이 질문과 어긋난 조회를 작성이 알아볼 수 있게.
  chosen_columns  0줄·오류일 때 고르기가 고른 영역·묶음·표의 과목마다 조회에 쓰인 칸의 값.
묶는 기준이 있는 집계(이수구분별 과목 수)·UNION·과목을 세지 않는 조회·60과목이 넘는 조회는 그대로 둔다."""
import re

KEY = '센 과목'
MAX, FULL = 60, 20   # 함께 돌려주는 과목 수의 한도, 과목 한 줄을 모두 주는 한도(넘으면 조회에 쓴 칸만)
_ID = r'[A-Za-z_가-힣][0-9A-Za-z_가-힣]*'
_CLAUSE = re.compile(r'\b(OPTIONAL\s+MATCH|MATCH|WHERE|WITH|RETURN|UNWIND|ORDER\s+BY|SKIP|LIMIT)\b', re.I)
_STR_WITH = re.compile(r'\b(?:STARTS|ENDS)\s+WITH\b', re.I)   # 'STARTS WITH'의 WITH는 절이 아님
_NODE = re.compile(r'\(\s*(%s)\s*:\s*`?(%s)`?' % (_ID, _ID))
_SKIP = ('id', '이름', '학수번호', '내용', '출처')


def _items(text):
    out, depth, cur = [], 0, ''
    for ch in text:
        depth += (ch in '([{') - (ch in ')]}')
        if ch == ',' and depth == 0: out.append(cur); cur = ''
        else: cur += ch
    return out + [cur]


def _calls(item, agg):
    """집계 부름마다 (이름, 인자)와, 부름을 뺀 나머지 글."""
    got, rest, i = [], '', 0
    while True:
        m = agg.search(item, i)
        if not m: return got, rest + item[i:]
        depth, k = 0, m.end() - 1
        while k < len(item):
            depth += (item[k] == '(') - (item[k] == ')')
            if depth == 0: break
            k += 1
        got.append((m.group(1).lower(), item[m.end():k])); rest += item[i:m.start()] + '0'; i = k + 1


def sized(query):
    """[12-25 F247·P17] '겹치는 학기가 몇 학기'에 목록의 크기만 돌려준 조회(RETURN size(common)) → 그 목록도 함께."""
    return re.sub(r'\bRETURN\s+size\(\s*(%s)\s*\)(?:\s+AS\s+\S+)?\s*;?\s*$' % _ID, lambda m: 'RETURN size(%s) AS 개수, %s AS 목록' % (m[1], m[1]), str(query or ''), flags=re.I)


def member_query(query):
    """묶는 기준 없이 센 값만 돌려주는 조회면 (같은 조건으로 과목을 돌려주는 조회), 아니면 None."""
    from .cypher_graph import _AGG, _mask
    q = str(query or '').strip().rstrip(';').strip(); m = _STR_WITH.sub(lambda x: ' ' * len(x.group(0)), _mask(q))
    if ';' in m or re.search(r'\b(?:UNION|CALL)\b', m, re.I): return None
    cl = list(_CLAUSE.finditer(m))
    for k, c in enumerate(cl):
        word = c.group(1).upper()
        if word not in ('WITH', 'RETURN'): continue
        body = m[c.end():cl[k + 1].start() if k + 1 < len(cl) else len(m)]
        if not _AGG.search(body): continue
        bound, calls = dict(_NODE.findall(m[:c.start()])), []
        for it in _items(re.sub(r'^\s*DISTINCT\b', '', body, flags=re.I)):
            got, rest = _calls(re.sub(r'\s+AS\s+\S+\s*$', '', it.strip(), flags=re.I), _AGG)
            if not got or any(re.search(r'(?<![0-9A-Za-z_가-힣.])%s(?![0-9A-Za-z_가-힣(])' % re.escape(v), rest) for v in bound): return None   # 묶는 기준이 있음
            calls += got
        if word == 'RETURN' and any(f == 'collect' and re.fullmatch(r'\s*(?:DISTINCT\s+)?%s(?:\.`?이름`?)?\s*' % _ID, a, re.I) for f, a in calls): return None   # 과목 이름을 이미 돌려줌
        var = next((v for _f, a in calls for v in re.findall(_ID, a) if bound.get(v) == '과목'), None) or \
            (next((v for v, t in bound.items() if t == '과목'), None) if any(a.strip() == '*' for _f, a in calls) else None)
        return q[:c.start()] + 'RETURN DISTINCT %s LIMIT %d' % (var, MAX + 1) if var else None
    return None


def find(driver, res, timeout, kg):
    """None(해당 없음) 또는 조건에 맞는 과목 id 목록(없으면 빈 목록)."""
    from . import cypher_graph as cg
    if not res or '오류' in res or res.get('경고') or kg is None: return None
    ran = (res.get('고친 조회') or {}).get('실행한_조회') or res.get('쿼리'); ran = ran[0] if isinstance(ran, list) and len(ran) == 1 else ran
    q = member_query(ran) if isinstance(ran, str) else None
    got = cg._run_one(driver, q, timeout) if q else None
    if not got or '오류' in got or got.get('결과 수', 0) > MAX: return None
    return list(dict.fromkeys(i for row in got.get('노드') or [] for i in row if i in kg.nodes and kg.nodes[i]['kind'] == '과목'))


def used_columns(kg, q):
    """조회문이 쓴 과목 칸(id·이름·긴 글은 뺌)."""
    from . import cypher_graph as cg
    names = {p for n in kg.courses.values() for p in cg.course_props(kg, n)}
    return [p for p in dict.fromkeys(re.findall(r'\.`?(%s)`?' % _ID, str(q or ''))) if p in names and p not in _SKIP]


def rows(kg, ids, q):
    """과목마다 과목명·학수번호와 조회에 쓴 칸의 값."""
    from . import cypher_graph as cg
    cols, plain = used_columns(kg, q), lambda v: v[0] if isinstance(v, list) and len(v) == 1 else v
    out = []
    for i in ids:
        a = cg.course_props(kg, kg.nodes[i]); out.append(dict({'과목명': kg.nodes[i]['name'], '학수번호': kg.nodes[i]['attrs'].get('code')}, **{p: plain(a[p]) for p in cols if a.get(p) not in (None, [], '')}))
    return out


def chosen_columns(kg, sel, q):
    """고른 영역(하위 영역까지)·묶음·표의 과목 60개까지 — 조회에 쓴 칸의 값. 쓴 칸이 없거나 모두 비었으면 None."""
    from . import cypher_graph as cg
    if not used_columns(kg, q): return None
    ids = []
    for nid in dict.fromkeys(sel.get('nodes') or []):
        n = kg.nodes.get(nid)
        if not n or n['kind'] == '과목' or not kg.applies(nid): continue
        mem = list(cg.table_members(kg, nid))
        if n['kind'] == '영역':
            areas = [nid] + [t for t in _down(kg, nid) if t != nid and kg.nodes[t]['kind'] == '영역']   # [12-25 F232] 순서를 정해 둠
            mem += [e['src_node'] for a in areas for e in kg.inn[a] if e['type'] == '속함' and kg.nodes[e['src_node']]['kind'] == '과목']
        mem = list(dict.fromkeys(mem))
        if mem and len(set(ids) | set(mem)) <= MAX: ids = list(dict.fromkeys(ids + mem))
    got = [r for r in rows(kg, ids, q)] if ids else []
    return got if any(len(r) > 2 for r in got) else None


def _down(kg, nid):
    out, stack = {}, [nid]
    while stack:
        for t in kg.targets(stack.pop(), '구성'):
            if t not in out: out[t] = True; stack.append(t)
    return list(out)
