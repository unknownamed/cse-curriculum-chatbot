"""0행·오류·경고로 끝난 조회문을 그래프에 맞춰 고친다. neo4j_store가 needed로 걸러 fix로 고친 뒤 한 번 더 실행한다(모델 호출 없음).
칸·값·영역은 모두 지금 그래프에서 읽는다.

  칸 이름이 밑줄·띄어쓰기나 한 글자만 다르면 있는 칸으로
  CONTAINS '값'의 값이 그 칸 어디에도 없고 다른 칸 하나에만 있으면 그 칸으로
  과목이 바로 속하지 않는 상위 영역에 '속함'을 건 조회는 하위 영역까지
  SQL 꼴 하위 조회(SELECT … FROM 과목 WHERE …)는 MATCH 두 개로
  목록 칸에 건 '='는 IN으로"""

import re

from . import query_repair

_LABEL = re.compile(r'\((\w+)\s*:\s*`?(\w+)`?')


def _plain(name):
    """띄어쓰기와 밑줄을 뺀 이름."""
    return re.sub(r'[\s_]+', '', name)


_SKIP = ('내용', '출처', 'id')  # 긴 글과 출처는 값 칸으로 보지 않는다


def _one_edit(a, b):
    """다섯 글자 이상인 두 이름이, 한쪽에 한 글자가 더 있을 뿐인가."""
    if abs(len(a) - len(b)) != 1 or min(len(a), len(b)) < 5:
        return False
    short, long = sorted((a, b), key=len)
    return any(long[:i] + long[i + 1 :] == short for i in range(len(long)))


def _labels(q):
    """조회문의 변수 → 레이블."""
    return dict(_LABEL.findall(q))


def _column_names(q, schema, notes):
    """없는 칸 이름을 밑줄·띄어쓰기나 한 글자만 다른 칸이 하나 있으면 그 이름으로."""
    labels, masked = _labels(q), query_repair.mask(q)

    def replace(m):
        var, prop = m.groups()
        known = schema(labels[var]) if var in labels else None
        if not known or prop in known or masked[m.start()] != q[m.start()]:
            return m.group(0)  # 글자 리터럴 안은 건드리지 않는다
        hits = [x for x in known if _plain(x) == _plain(prop)]
        hits = hits or [x for x in known if _one_edit(_plain(x), _plain(prop))]
        if len(hits) != 1:
            return m.group(0)
        notes.append({'칸 이름': '%s.%s' % (labels[var], prop), '바꾼 칸': hits[0]})
        return '%s.%s' % (var, hits[0])

    return re.sub(r'\b([^\W\d]\w*)\.`?([^\W\d]\w*)`?', replace, q)


def _printed_names(q, kg, notes):
    """표의 원문 칸 이름을 띄어쓰기·기호까지 그대로 적은 칸(c.권장 과목의 교양 구분·영역)은 그 칸의 이름으로."""
    from . import neo4j_store

    for prop, (_nid, label) in sorted(neo4j_store.table_props(kg)['cols'].items(), key=lambda x: -len(x[1][1])):
        if label == prop or not re.search(r'[^\w]', label):
            continue
        new = re.sub(r'\b(\w+)\.`?' + re.escape(label) + r'`?(?!\w)', lambda m: m.group(1) + '.' + prop, q)
        if new != q:
            notes.append({'칸 이름': label, '바꾼 칸': prop})
            q = new
    return q


def _moved_contains(q, columns, notes):
    """x.칸 CONTAINS '값'의 값이 그 칸 어디에도 없고 다른 칸 하나에만 온 값으로 있으면 그 칸을 보는 조건으로."""
    labels = _labels(q)

    def replace(m):
        var, prop, quote, val = m.groups()
        known = (columns(labels[var]) or {}) if var in labels else {}
        if prop not in known or known[prop][0] != 'one' or not val:
            return m.group(0)
        values = known[prop][1]
        if any(val in x for x in values) or query_repair._contains_near(val, values) is not None:
            return m.group(0)
        others = [k for k, (_kind, vals) in known.items() if k != prop and k not in _SKIP and val in vals]
        if len(others) != 1:
            return m.group(0)
        other = others[0]
        notes.append({'칸': '%s.%s' % (labels[var], prop), '원래': val, '바꾼 칸': other})
        if known[other][0] == 'list':
            return '%s%s%s IN %s.%s' % (quote, val, quote, var, other)
        return '%s.%s = %s%s%s' % (var, other, quote, val, quote)

    return re.sub(r"\b(\w+)\.`?(\w+)`?\s+(?i:CONTAINS)\s+(['\"])([^'\"]*)\3", replace, q)


def _list_equals(q, types, notes):
    """목록 칸에 건 'x.칸 = 값'은 늘 거짓이라 '값 IN x.칸'으로."""
    labels, masked = _labels(q), query_repair.mask(q)

    def replace(m):
        var, prop, val = m.groups()
        kind = (types(labels[var]) or {}).get(prop) if var in labels else None
        if not kind or not kind.endswith('[]') or masked[m.start()] != q[m.start()]:
            return m.group(0)
        notes.append({'칸': '%s.%s' % (labels[var], prop), '꼴': '목록 칸 = → IN'})
        return '%s IN %s.%s' % (val, var, prop)

    return re.sub(r"\b([^\W\d]\w*)\.`?([^\W\d]\w*)`?\s*=\s*('[^'\\]*'|\"[^\"\\]*\"|\d+(?![\w.]))", replace, q)


def _number_values(q, columns, notes):
    """글자 칸에 건 숫자('1 IN c.편성학기', c.편성학기 = 2)는 그 숫자로 시작하는 값이 하나뿐이면 그 값('1학기')으로.
    인쇄 표기처럼 여러 값을 한 글로 적은 것('1,2' IN c.편성학기)은 값마다 하나로 정해지면 그 값들만 든 행으로."""
    labels, masked = _labels(q), query_repair.mask(q)

    def value(values, number):
        """그 숫자로 시작하는 하나뿐인 값."""
        hits = [v for v in values if re.match(re.escape(number) + r'(?!\d)', v)]
        return hits[0] if len(hits) == 1 else None

    def replace(m):
        val, var, prop = m.group(1, 2, 3) if m.group(1) is not None else m.group(6, 4, 5)
        known = (columns(labels[var]) or {}) if var in labels else {}
        if prop not in known or masked[m.start()] != q[m.start()]:
            return m.group(0)
        kind, values = known[prop]
        raw = val.strip('\'"')
        if raw in values or not all(isinstance(x, str) for x in values):
            return m.group(0)
        parts = [value(values, x) for x in re.split(r'\s*[,.·]\s*', raw) if x]
        if not parts or None in parts or not re.fullmatch(r'\d+(?:\s*[,.·]\s*\d+)*', raw):
            return m.group(0)
        single = len(parts) == 1
        notes.append({'칸': '%s.%s' % (labels[var], prop), '원래': raw, '바꾼 값': parts[0] if single else parts})
        column = '%s.%s' % (var, prop)
        if kind != 'list':
            return "%s = '%s'" % (column, parts[0]) if single else m.group(0)
        condition = ' AND '.join("'%s' IN %s" % (x, column) for x in parts)
        return condition if single else '(%s AND size(%s) = %d)' % (condition, column, len(parts))

    literal = r"(\d+(?![\w.])|'[^'\\]*'|\"[^\"\\]*\")"
    member = literal + r"\s+(?i:IN)\s+([^\W\d]\w*)\.`?([^\W\d]\w*)`?|\b([^\W\d]\w*)\.`?([^\W\d]\w*)`?\s*=\s*" + literal
    return re.sub(member, replace, q)


def _parent_areas(kg):
    """{영역 id: 이름} — 하위 영역이 있고 과목이 바로 속하지 않는 영역(교양 등)."""
    kind = lambda i: kg.nodes[i]['kind']
    return {
        i: n['name']
        for i, n in kg.nodes.items()
        if n['kind'] == '영역'
        and any(kind(t) == '영역' for t in kg.targets(i, '구성'))
        and not any(kind(s) == '과목' for s in kg.sources(i, '속함'))
    }


def _whole_area(q, kg, notes):
    """상위 영역에 '속함'을 건 조회(교양에 속한 과목)는 하위 영역에 속한 과목까지."""
    parents = _parent_areas(kg)

    def replace(m):
        var, body = m.group(1) or '', m.group(2) or ''
        said = re.findall(r"(?:id|이름)\s*:\s*['\"]([^'\"]*)", body)
        if var:
            said += re.findall(r"\b%s\.(?:id|이름)\s*=\s*['\"]([^'\"]*)" % re.escape(var), q)
        ids = [i for i, name in parents.items() if i in said or name in said]
        if len(ids) != 1:
            return m.group(0)
        notes.append({'영역': parents[ids[0]], '넓힘': '하위 영역에 속한 과목까지'})
        return '-[:속함]->(:영역)<-[:구성*1..3]-(%s:영역%s)' % (var, ' ' + body if body else '')

    return re.sub(r'-\[\s*:\s*속함\s*\]->\((\w*)\s*:\s*영역\s*(\{[^}]*\})?\)', replace, q)


_SELECT = re.compile(
    r"\b(\w+)\.(\w+)\s*=\s*\(\s*SELECT\s+(?:\w+\.)?(\w+)\s+FROM\s+(\w+)(?:\s+(?:AS\s+)?(?!WHERE\b)\w+)?\s+WHERE\s+(?:\w+\.)?(\w+)\s*=\s*(['\"])([^'\"]*)\6\s*\)",
    re.I,
)


def _subquery(q, schema, notes):
    """'c.편성학년 = (SELECT 편성학년 FROM 과목 WHERE 이름 = '…')'은 그 값을 먼저 찾는 MATCH와 IN 조건으로."""
    m = _SELECT.search(q)
    if not m:
        return q
    var, prop, wanted, label, by, quote, val = m.groups()
    known = schema(label) or []
    if wanted not in known or by not in known:
        return q
    notes.append({'하위 조회': 'SELECT → MATCH 두 개'})
    first = 'MATCH (_r:%s) WHERE _r.%s = %s%s%s WITH collect(DISTINCT _r.%s) AS _v ' % (
        label,
        by,
        quote,
        val,
        quote,
        wanted,
    )
    return first + q[: m.start()] + '%s.%s IN _v' % (var, prop) + q[m.end() :]


def needed(res):
    """한 번 더 볼 결과인가: 오류이거나, 없는 이름 경고가 있거나, 행이 없다."""
    return bool(res) and ('오류' in res or bool(res.get('경고')) or not res.get('결과 수'))


def fix(query, kg, types, columns):
    """고친 조회문과 [고친 내용](고칠 것이 없으면 빈 목록).
    types(레이블) → {칸: 자료형}(없는 레이블이면 None), columns(레이블) → {칸: ('one'|'list', 글자 값 집합)}."""
    q = query_repair.strip_comments(str(query or '')).rstrip(';').strip()
    notes = []
    schema = lambda label: list(types(label) or {})
    q = _subquery(q, schema, notes)
    q = _printed_names(q, kg, notes)
    q = _column_names(q, schema, notes)
    q = _number_values(q, columns, notes)
    q = _list_equals(q, types, notes)
    q = _moved_contains(q, columns, notes)
    q = _whole_area(q, kg, notes)
    return q, notes
