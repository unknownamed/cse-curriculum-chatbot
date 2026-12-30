"""조회가 센 값·합만 돌려주거나 0행으로 끝났을 때, 무엇을 셌는지와 고른 묶음에 무엇이 있는지를 찾는다(모델 호출 없음).
조건이 질문과 어긋난 조회를 작성 모델이 알아볼 수 있게 한다. neo4j_store.run과 evidence_expander.query_view가 부른다.

  find            센 값에 든 과목 — 같은 조건으로 과목만 다시 읽는다
  chosen_columns  0행일 때, 고른 영역·묶음·표의 과목마다 조회에 쓴 칸의 값
묶는 기준이 있는 집계(이수구분별 과목 수)·UNION·과목을 세지 않는 조회·60과목이 넘는 조회는 다루지 않는다."""

import re

KEY = '센 과목'
MAX, FULL = 60, 20  # 함께 돌려주는 과목 수의 한도, 과목 한 줄을 모두 주는 한도(넘으면 조회에 쓴 칸만)
_ID = r'[A-Za-z_가-힣][0-9A-Za-z_가-힣]*'
_CLAUSE = re.compile(r'\b(OPTIONAL\s+MATCH|MATCH|WHERE|WITH|RETURN|UNWIND|ORDER\s+BY|SKIP|LIMIT)\b', re.I)
_STR_WITH = re.compile(r'\b(?:STARTS|ENDS)\s+WITH\b', re.I)  # 'STARTS WITH'의 WITH는 절이 아님
_NODE = re.compile(r'\(\s*(%s)\s*:\s*`?(%s)`?' % (_ID, _ID))
_SKIP = ('id', '이름', '학수번호', '내용', '출처')


def split_items(text):
    """괄호 밖 쉼표에서 나눈 열들."""
    out, depth, current = [], 0, ''
    for ch in text:
        depth += (ch in '([{') - (ch in ')]}')
        if ch == ',' and depth == 0:
            out.append(current)
            current = ''
        else:
            current += ch
    return out + [current]


def _calls(item, agg):
    """열 하나의 집계 부름들 [(이름, 인자)…]과, 부름을 뺀 나머지 글. agg: 집계 이름의 정규식."""
    calls, rest, at = [], '', 0
    while True:
        m = agg.search(item, at)
        if not m:
            return calls, rest + item[at:]
        depth, end = 0, m.end() - 1
        while end < len(item):
            depth += (item[end] == '(') - (item[end] == ')')
            if depth == 0:
                break
            end += 1
        calls.append((m.group(1).lower(), item[m.end() : end]))
        rest += item[at : m.start()] + '0'
        at = end + 1


def sized(query):
    """'겹치는 학기가 몇 학기야?'에 목록의 크기만 돌려주는 조회(RETURN size(common))를 그 목록도 돌려주게 고친 것."""
    return re.sub(
        r'\bRETURN\s+size\(\s*(%s)\s*\)(?:\s+AS\s+\S+)?\s*;?\s*$' % _ID,
        lambda m: 'RETURN size(%s) AS 개수, %s AS 목록' % (m[1], m[1]),
        str(query or ''),
        flags=re.I,
    )


def member_query(query):
    """묶는 기준 없이 센 값만 돌려주는 조회면, 같은 조건으로 그 과목들을 돌려주는 조회. 아니면 None."""
    from .neo4j_store import _AGG, _mask

    q = str(query or '').strip().rstrip(';').strip()
    masked = _STR_WITH.sub(lambda x: ' ' * len(x.group(0)), _mask(q))
    if ';' in masked or re.search(r'\b(?:UNION|CALL)\b', masked, re.I):
        return None
    clauses = list(_CLAUSE.finditer(masked))
    ends = [c.start() for c in clauses[1:]] + [len(masked)]
    for clause, end in zip(clauses, ends):
        body = masked[clause.end() : end]
        if clause.group(1).upper() not in ('WITH', 'RETURN') or not _AGG.search(body):
            continue
        bound = dict(_NODE.findall(masked[: clause.start()]))  # 변수 → 레이블
        calls = _only_calls(body, bound, _AGG)
        if calls is None:
            return None
        if clause.group(1).upper() == 'RETURN' and any(_collects_names(func, arg) for func, arg in calls):
            return None  # 과목 이름을 이미 돌려준다
        var = _counted_course(calls, bound)
        return q[: clause.start()] + 'RETURN DISTINCT %s LIMIT %d' % (var, MAX + 1) if var else None
    return None


def _only_calls(body, bound, agg):
    """열이 모두 집계뿐이면 그 부름들. 묶는 기준이 되는 열이 있으면 None."""
    calls = []
    for item in split_items(re.sub(r'^\s*DISTINCT\b', '', body, flags=re.I)):
        found, rest = _calls(re.sub(r'\s+AS\s+\S+\s*$', '', item.strip(), flags=re.I), agg)
        if not found:
            return None
        if any(re.search(r'(?<![0-9A-Za-z_가-힣.])%s(?![0-9A-Za-z_가-힣(])' % re.escape(v), rest) for v in bound):
            return None
        calls += found
    return calls


def _collects_names(func, arg):
    """collect(c)·collect(c.이름)인가."""
    return func == 'collect' and re.fullmatch(r'\s*(?:DISTINCT\s+)?%s(?:\.`?이름`?)?\s*' % _ID, arg, re.I)


def _counted_course(calls, bound):
    """집계가 센 과목 변수. count(*)이면 조회의 첫 과목 변수. 없으면 None."""
    for _func, arg in calls:
        for v in re.findall(_ID, arg):
            if bound.get(v) == '과목':
                return v
    if any(arg.strip() == '*' for _func, arg in calls):
        return next((v for v, label in bound.items() if label == '과목'), None)
    return None


def find(driver, res, timeout, kg):
    """조회 결과 res의 센 값에 든 과목 id들(조건에 맞는 과목이 없으면 빈 목록). 센 조회가 아니거나 60과목을 넘으면 None."""
    from . import neo4j_store

    if not res or '오류' in res or res.get('경고') or kg is None:
        return None
    ran = (res.get('고친 조회') or {}).get('실행한_조회') or res.get('쿼리')
    ran = ran[0] if isinstance(ran, list) and len(ran) == 1 else ran
    q = member_query(ran) if isinstance(ran, str) else None
    got = neo4j_store._run_one(driver, q, timeout) if q else None
    if not got or '오류' in got or got.get('결과 수', 0) > MAX:
        return None
    ids = dict.fromkeys(i for row in got.get('노드') or [] for i in row)
    return [i for i in ids if i in kg.nodes and kg.nodes[i]['kind'] == '과목']


def used_columns(kg, q):
    """조회문이 쓴 과목 칸들(id·이름·긴 글은 뺌)."""
    from . import neo4j_store

    names = {p for n in kg.courses.values() for p in neo4j_store.course_props(kg, n)}
    return [p for p in dict.fromkeys(re.findall(r'\.`?(%s)`?' % _ID, str(q or ''))) if p in names and p not in _SKIP]


def rows(kg, ids, q):
    """과목마다 과목명·학수번호와 조회에 쓴 칸의 값."""
    from . import neo4j_store

    columns, out = used_columns(kg, q), []
    for i in ids:
        row = {'과목명': kg.nodes[i]['name'], '학수번호': kg.nodes[i]['attrs'].get('code')}
        values = neo4j_store.course_props(kg, kg.nodes[i])
        for p in columns:
            v = values.get(p)
            if v not in (None, [], ''):
                row[p] = v[0] if isinstance(v, list) and len(v) == 1 else v
        out.append(row)
    return out


def chosen_columns(kg, sel, q):
    """고른 영역(하위 영역까지)·묶음·표의 과목 60개까지, 조회에 쓴 칸의 값. 쓴 칸이 없거나 값이 모두 비었으면 None."""
    from . import neo4j_store

    if not used_columns(kg, q):
        return None
    ids = []
    for nid in dict.fromkeys(sel.get('nodes') or []):
        n = kg.nodes.get(nid)
        if not n or n['kind'] == '과목' or not kg.applies(nid):
            continue
        members = list(neo4j_store.table_members(kg, nid))
        if n['kind'] == '영역':
            areas = [nid] + [t for t in _parts(kg, nid) if t != nid and kg.nodes[t]['kind'] == '영역']
            members += [c for a in areas for c in kg.sources(a, '속함') if kg.nodes[c]['kind'] == '과목']
        if members and len(set(ids) | set(members)) <= MAX:
            ids = list(dict.fromkeys(ids + members))
    found = rows(kg, ids, q) if ids else []
    return found if any(len(r) > 2 for r in found) else None


def _parts(kg, nid):
    """'구성'으로 이어진 하위 항목들(찾은 차례)."""
    out, stack = {}, [nid]
    while stack:
        for t in kg.targets(stack.pop(), '구성'):
            if t not in out:
                out[t] = True
                stack.append(t)
    return list(out)
