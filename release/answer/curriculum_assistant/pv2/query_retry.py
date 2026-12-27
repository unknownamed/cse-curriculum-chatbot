"""[12-24 일반질문-2, P314] 조회가 0행·오류·경고로 끝났을 때만 조회문의 꼴을 그래프에 맞춰 한 번 더 실행한다. 모델은 다시 부르지 않는다.
결과가 나온 조회는 건드리지 않는다. 칸·값·영역·관계는 모두 지금 그래프에서 읽는다(손으로 적은 이름 없음).
 ① 칸 이름이 밑줄·띄어쓰기나 한 글자만 다르면 있는 칸으로   ② x.칸 CONTAINS '값'의 값이 그 칸 어디에도 없고 다른 칸 하나에만 온 값으로 있으면 그 칸으로
 ③ 과목이 바로 속하지 않는 위 영역에 '속함'을 건 조회는 하위 영역까지   ④ SQL 꼴 하위 조회(SELECT … FROM 과목 WHERE …)는 MATCH 두 개로
 ⑤ 목록 칸에 '='를 건 조건(목록과 값 하나는 늘 다르므로 언제나 0행)은 IN으로"""
import re

from . import query_repair as qr

_LAB = re.compile(r'\((\w+)\s*:\s*`?(\w+)`?')
_plain = lambda s: re.sub(r'[\s_]+', '', s)
_SKIP = ('내용', '출처', 'id')   # 찾기용 긴 글·출처는 값 칸으로 보지 않음


def _one_edit(a, b):
    """한쪽에 한 글자가 더 있을 뿐인가(다섯 글자 이상)."""
    if abs(len(a) - len(b)) != 1 or min(len(a), len(b)) < 5: return False
    s, l = sorted((a, b), key=len)
    return any(l[:i] + l[i + 1:] == s for i in range(len(l)))


def _labels(q): return dict(_LAB.findall(q))


def props(q, schema, notes):
    lab = _labels(q); m0 = qr.mask(q)

    def f(m):
        v, p = m.group(1), m.group(2); known = schema(lab[v]) if v in lab else None
        if not known or p in known or m0[m.start()] != q[m.start()]: return m.group(0)   # 글자 값 안은 건드리지 않음
        hit = [x for x in known if _plain(x) == _plain(p)] or [x for x in known if _one_edit(_plain(x), _plain(p))]
        if len(hit) != 1: return m.group(0)
        notes.append({'칸 이름': '%s.%s' % (lab[v], p), '바꾼 칸': hit[0]}); return '%s.%s' % (v, hit[0])
    return re.sub(r'\b([^\W\d]\w*)\.`?([^\W\d]\w*)`?', f, q)


def spaced(q, kg, notes):
    """[12-25] 표의 원문 칸 이름을 띄어쓰기·기호까지 그대로 적은 칸(c.권장 과목의 교양 구분·영역)은 그 칸의 속성 이름으로."""
    from . import cypher_graph as cg
    for prop, (_nid, label) in sorted(cg.table_props(kg)['cols'].items(), key=lambda x: -len(x[1][1])):
        if label == prop or not re.search(r'[^\w]', label): continue
        new = re.sub(r'\b(\w+)\.`?' + re.escape(label) + r'`?(?!\w)', lambda m: m.group(1) + '.' + prop, q)
        if new != q: notes.append({'칸 이름': label, '바꾼 칸': prop}); q = new
    return q


def contains(q, columns, notes):
    lab = _labels(q)

    def f(m):
        v, p, quote, val = m.groups(); C = (columns(lab[v]) or {}) if v in lab else {}
        if p not in C or C[p][0] != 'one' or not val or any(val in d for d in C[p][1]) or qr._contains_near(val, C[p][1]) is not None: return m.group(0)
        other = [k for k, (_t, vals) in C.items() if k != p and k not in _SKIP and val in vals]
        if len(other) != 1: return m.group(0)
        k = other[0]; notes.append({'칸': '%s.%s' % (lab[v], p), '원래': val, '바꾼 칸': k})
        return '%s%s%s IN %s.%s' % (quote, val, quote, v, k) if C[k][0] == 'list' else '%s.%s = %s%s%s' % (v, k, quote, val, quote)
    return re.sub(r"\b(\w+)\.`?(\w+)`?\s+(?i:CONTAINS)\s+(['\"])([^'\"]*)\3", f, q)


def lists(q, types, notes):
    """x.칸 = 값에서 칸이 목록이면 값 IN x.칸."""
    lab = _labels(q); m0 = qr.mask(q)

    def f(m):
        v, p, val = m.groups(); t = (types(lab[v]) or {}).get(p) if v in lab else None
        if not t or not t.endswith('[]') or m0[m.start()] != q[m.start()]: return m.group(0)
        notes.append({'칸': '%s.%s' % (lab[v], p), '꼴': '목록 칸 = → IN'}); return '%s IN %s.%s' % (val, v, p)
    return re.sub(r"\b([^\W\d]\w*)\.`?([^\W\d]\w*)`?\s*=\s*('[^'\\]*'|\"[^\"\\]*\"|\d+(?![\w.]))", f, q)


def numbers(q, columns, notes):
    """[12-25 P164] 글자 칸에 숫자를 건 조건('1 IN c.편성학기', c.편성학기 = 2)은 그 숫자로 시작하는 값이 하나뿐이면 그 값으로. 인쇄 표기처럼 여러 값을 한 글로 적은 것('1,2' IN c.편성학기)은
    값마다 하나로 정해지면 그 값들만 든 줄로."""
    lab = _labels(q); m0 = qr.mask(q)

    def value(vals, part):
        hit = [v for v in vals if isinstance(v, str) and re.match(re.escape(part) + r'(?!\d)', v)]
        return hit[0] if len(hit) == 1 else None

    def f(m):
        val, v, p = (m.group(1), m.group(2), m.group(3)) if m.group(1) is not None else (m.group(6), m.group(4), m.group(5))
        C = (columns(lab[v]) or {}) if v in lab else {}
        if p not in C or m0[m.start()] != q[m.start()]: return m.group(0)
        kind, vals = C[p]; vals = list(vals); raw = val.strip('\'"')
        if raw in vals or not all(isinstance(x, str) for x in vals): return m.group(0)
        parts = [value(vals, x) for x in re.split(r'\s*[,.·]\s*', raw) if x]
        if not parts or None in parts or not re.fullmatch(r'\d+(?:\s*[,.·]\s*\d+)*', raw): return m.group(0)
        notes.append({'칸': '%s.%s' % (lab[v], p), '원래': raw, '바꾼 값': parts if len(parts) > 1 else parts[0]}); col = '%s.%s' % (v, p)
        if kind != 'list': return "%s = '%s'" % (col, parts[0]) if len(parts) == 1 else m.group(0)
        one = ' AND '.join("'%s' IN %s" % (x, col) for x in parts)
        return one if len(parts) == 1 else '(%s AND size(%s) = %d)' % (one, col, len(parts))
    lit = r"(\d+(?![\w.])|'[^'\\]*'|\"[^\"\\]*\")"
    return re.sub(lit + r"\s+(?i:IN)\s+([^\W\d]\w*)\.`?([^\W\d]\w*)`?|\b([^\W\d]\w*)\.`?([^\W\d]\w*)`?\s*=\s*" + lit, f, q)


def areas(kg):
    """{영역 id: 이름} — 하위 영역이 있고 과목이 바로 속하지 않는 영역."""
    kind = lambda i: kg.nodes[i]['kind']
    return {i: n['name'] for i, n in kg.nodes.items() if n['kind'] == '영역' and any(kind(t) == '영역' for t in kg.targets(i, '구성'))
            and not any(e['type'] == '속함' and kind(e['src_node']) == '과목' for e in kg.inn[i])}


def area(q, kg, notes):
    up = areas(kg)

    def f(m):
        var, body = m.group(1) or '', m.group(2) or ''
        lit = re.findall(r"(?:id|이름)\s*:\s*['\"]([^'\"]*)", body) + (re.findall(r"\b%s\.(?:id|이름)\s*=\s*['\"]([^'\"]*)" % re.escape(var), q) if var else [])
        ids = [i for i, n in up.items() if i in lit or n in lit]
        if len(ids) != 1: return m.group(0)
        notes.append({'영역': up[ids[0]], '넓힘': '하위 영역에 속한 과목까지'})
        return '-[:속함]->(:영역)<-[:구성*1..3]-(%s:영역%s)' % (var, ' ' + body if body else '')
    return re.sub(r'-\[\s*:\s*속함\s*\]->\((\w*)\s*:\s*영역\s*(\{[^}]*\})?\)', f, q)


_SELECT = re.compile(r"\b(\w+)\.(\w+)\s*=\s*\(\s*SELECT\s+(?:\w+\.)?(\w+)\s+FROM\s+(\w+)(?:\s+(?:AS\s+)?(?!WHERE\b)\w+)?\s+WHERE\s+(?:\w+\.)?(\w+)\s*=\s*(['\"])([^'\"]*)\6\s*\)", re.I)


def select(q, schema, notes):
    m = _SELECT.search(q)
    if not m: return q
    var, prop, want, label, by, quote, val = m.groups(); known = schema(label) or []
    if want not in known or by not in known: return q
    notes.append({'하위 조회': 'SELECT → MATCH 두 개'})
    return 'MATCH (_r:%s) WHERE _r.%s = %s%s%s WITH collect(DISTINCT _r.%s) AS _v ' % (label, by, quote, val, quote, want) + q[:m.start()] + '%s.%s IN _v' % (var, prop) + q[m.end():]


def needed(res):
    """한 번 더 볼 결과인가: 오류이거나, 없는 이름 경고가 있거나, 행이 없음."""
    return bool(res) and ('오류' in res or bool(res.get('경고')) or not res.get('결과 수'))


def fix(query, kg, types, columns):
    """types(레이블) → {칸: 자료형} (없는 레이블이면 None). 반환 (고친 조회문, [고친 내용]) — 고칠 것이 없으면 내용이 빈 목록."""
    q = qr.strip_comments(str(query or '')).rstrip(';').strip(); notes = []; schema = lambda t: list(types(t) or {})
    q = select(q, schema, notes); q = spaced(q, kg, notes); q = props(q, schema, notes); q = numbers(q, columns, notes); q = lists(q, types, notes); q = contains(q, columns, notes); q = area(q, kg, notes)
    return q, notes
