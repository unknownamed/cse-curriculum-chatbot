"""고르기 모델이 쓴 조회문(Cypher)을 실행하기 전에 고친다. 뜻은 바꾸지 않는다. neo4j_store가 repair를 부른다.

고치는 것:
  ① 문자열 밖의 '//' 설명 지우기
  ② 문장 나누기(';', RETURN 뒤의 새 MATCH, 열 이름이 다른 UNION) — 나눈 문장은 각각 실행해 결과를 합친다
  ③ RETURN의 같은 열은 하나만
  ④ 조건의 값이 그래프에 없을 때, 실제 값 가운데 하나로만 정해지면 그 값으로('데이터베이스개론' → '데이타베이스개론', '문화와사회' → '사회와문화')
하나로 정해지지 않으면 그대로 둔다."""

import re

_STR = re.compile(r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"")


def mask(q):
    """글자 리터럴 안을 빈칸으로 바꾼 조회문(길이·위치 그대로)."""
    return _STR.sub(lambda m: m.group(0)[0] + ' ' * (len(m.group(0)) - 2) + m.group(0)[-1], q)


def strip_comments(q):
    """'//' 설명을 뺀 조회문. 글자 리터럴 안의 '//'는 그대로 둔다."""
    masked = mask(q)
    out, i = [], 0
    while i < len(q):
        start = masked.find('//', i)
        if start < 0:
            out.append(q[i:])
            break
        out.append(q[i:start])
        end = masked.find('\n', start)
        i = len(q) if end < 0 else end
    return ''.join(out).strip()


def _return_cols(stmt):
    """마지막 RETURN의 열 이름들(AS로 붙인 이름, 없으면 식 그대로). RETURN이 없으면 None."""
    returns = list(re.finditer(r'\bRETURN\b', mask(stmt), re.I))
    if not returns:
        return None
    body = re.split(r'\b(ORDER\s+BY|LIMIT|SKIP)\b', stmt[returns[-1].end() :], flags=re.I)[0]
    names = []
    for item in _top_split(body):
        alias = re.search(r'\bAS\s+(\w+)\s*$', item.strip(), re.I)
        names.append(alias.group(1) if alias else item.strip())
    return names


def _top_split(text):
    """쉼표로 나누되 괄호·대괄호·중괄호·문자열 안은 나누지 않는다."""
    m = mask(text)
    parts, depth, start = [], 0, 0
    for i, ch in enumerate(m):
        if ch in '([{':
            depth += 1
        elif ch in ')]}':
            depth -= 1
        elif ch == ',' and depth == 0:
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return [p for p in parts if p.strip()]


def split_statements(q):
    """이어 붙은 문장들을 나눈 목록."""
    statements, start = [], 0
    for i, ch in enumerate(mask(q)):
        if ch == ';':
            statements.append(q[start:i])
            start = i + 1
    statements.append(q[start:])
    pieces = [p for s in statements if s.strip() for p in _split_after_return(s.strip())]
    return [part for p in pieces for part in _split_union(p)]


def _split_after_return(s):
    """RETURN 뒤에 UNION 없이 다시 MATCH로 시작하는 곳에서 나눈 문장들."""
    masked, cuts = mask(s), [0]
    for ret in re.finditer(r'\bRETURN\b', masked, re.I):
        after = masked[ret.end() :]
        again = re.search(r'\b(OPTIONAL\s+MATCH|MATCH|UNWIND)\b', after, re.I)
        union = re.search(r'\bUNION\b', after, re.I)
        if again and (not union or union.start() > again.start()):
            cuts.append(ret.end() + again.start())
    return [s[a:b].strip() for a, b in zip(cuts, cuts[1:] + [len(s)])]


def _split_union(s):
    """열 이름이 서로 다른 UNION을 나눈 문장들. 열 이름이 같으면 그대로."""
    parts, start = [], 0
    for union in re.finditer(r'\bUNION(\s+ALL)?\b', mask(s), re.I):
        parts.append(s[start : union.start()].strip())
        start = union.end()
    if not parts:
        return [s]
    parts.append(s[start:].strip())
    columns = [_return_cols(p) for p in parts]
    return parts if any(c != columns[0] for c in columns) else [s]


# '79 - 76 AS 부족_점수'처럼 숫자끼리만 계산한 열. 그래프 값이 아니라 모델이 정한 수라 조회 결과로 넘기지 않는다
_ONLY_NUMBERS = re.compile(r'^\(?\s*-?\d+(\.\d+)?\s*[-+*/]\s*-?\d+(\.\d+)?\s*\)?(\s+AS\s+\w+)?$', re.I)


def dedupe_return(stmt):
    """마지막 RETURN에서 같은 열과 숫자끼리만 계산한 열을 뺀 문장과, 뺀 열의 수."""
    returns = list(re.finditer(r'\bRETURN\b', mask(stmt), re.I))
    if not returns:
        return stmt, 0
    head, tail = stmt[: returns[-1].end()], stmt[returns[-1].end() :]
    end = re.search(r'\b(ORDER\s+BY|LIMIT|SKIP)\b', mask(tail), re.I)
    body, rest = (tail[: end.start()], tail[end.start() :]) if end else (tail, '')
    items = _top_split(body)
    seen, kept = set(), []
    for item in items:
        text = re.sub(r'\s+', ' ', item.strip())
        if _ONLY_NUMBERS.match(text):
            continue
        name = (re.search(r'\bAS\s+(\w+)\s*$', text, re.I) or re.match(r'(.*)', text)).group(1)
        if name not in seen:
            seen.add(name)
            kept.append(item.strip())
    if len(kept) == len(items):
        return stmt, 0
    return head + ' ' + ', '.join(kept) + (' ' + rest.strip() if rest.strip() else ''), len(items) - len(kept)


def _KEY(s):
    """띄어쓰기·문장부호를 뺀 소문자 글."""
    return re.sub(r'[\s\W_]+', '', str(s)).lower()


def _is_hangul(ch):
    """한글 음절인가."""
    return '가' <= ch <= '힣'


def _one_hangul_apart(a, b):
    """띄어쓰기·문장부호를 뺀 두 글이 길이가 같고(5자 이상) 한글 한 글자만 다른가('데이터베이스개론'·'데이타베이스개론').
    숫자·로마숫자·영문이 다르면 다른 대상이다(현장실습1·현장실습3)."""
    a, b = _KEY(a), _KEY(b)
    if len(a) != len(b) or len(a) < 5 or a == b:
        return False
    different = [(x, y) for x, y in zip(a, b) if x != y]
    return len(different) == 1 and all(map(_is_hangul, different[0]))


# 과목 이름에서 뜻이 같은 한 글자: (서로 바꿔 쓰는 글자들, 바로 앞 글자, 바로 뒤 글자). '공학수학1'(공업수학1)·'대학생활과설계'(대학생활의설계)
_SAME_SENSE = (
    ('의과와및', '', ''),
    ('개원이총', '', '론'),
    ('학업', '공', ''),
    ('습험', '실', ''),
)


def _sounds(a, b):
    """한 글자만 다른 두 이름의 그 글자가 뜻이 같거나 낱자를 하나라도 나누는가.
    오타·표기 차이(터·타, 팅·틸)는 낱자를 나누지만 다른 말('중국어회화'·'한국어회화')은 나누지 않는다."""
    a, b = _KEY(a), _KEY(b)
    i = next(j for j, (x, y) in enumerate(zip(a, b)) if x != y)
    for same, left, right in _SAME_SENSE:
        if a[i] not in same or b[i] not in same:
            continue
        if left and a[i - 1 : i] != left or right and a[i + 1 : i + 2] != right:
            continue
        if left or right or 0 < i < len(a) - 1:
            return True
    return bool(_jamo(a[i]) & _jamo(b[i]))


def _alike(val, dom):
    """한글 한 글자만 다르고 소리나 뜻이 가까운 값이 하나뿐이면 [그 값], 아니면 []."""
    hits = [d for d in dom if _one_hangul_apart(d, val)]
    return hits if len(set(hits)) == 1 and _sounds(hits[0], val) else []


def _jamo(ch):
    """한글 음절의 낱자들(초성·중성·종성)."""
    n = ord(ch) - 0xAC00
    first, mid, last = n // 588, n % 588 // 28, n % 28
    return {
        'ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ'[first],
        'ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ'[mid],
        ' ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ'[last],
    } - {' '}


def _words(s):
    """띄어쓰기·문장부호·'와·과·및'으로 나눈 낱말들(차례를 맞춰 정렬)."""
    return tuple(sorted(t for t in re.split(r'[\s\W_]+|와|과|및', str(s)) if t))


def _near(val, dom):
    """칸의 실제 값(dom) 가운데 표기만 다른 것 하나: 띄어쓰기·문장부호가 다르거나, '와·과·및' 앞뒤 차례가 다르거나, 한글 한 글자가 다르다. 하나로 정해지지 않으면 None."""
    hits = (
        [d for d in dom if _KEY(d) == _KEY(val)]
        or [d for d in dom if _words(d) == _words(val) and _words(val)]
        or _alike(val, dom)
    )
    return hits[0] if len(set(hits)) == 1 else None


# 원문의 '학년/학기' 인쇄 칸(편성표기)과 그것을 풀어 놓은 목록 칸: 칸 → 인쇄 칸의 몇째 쪽(None = 어느 쪽이든)
PRINTED_SRC, PRINTED_SEP = '편성표기', '/'
PRINTED_PART = {'편성학년': 0, '편성학기': 1, '편성표기': None}
CONTAINS_VALUE_MAX = 200  # CONTAINS의 표기 맞춤은 값이 이 길이 이하인 칸에서만(긴 글 칸 '내용'은 맞추지 않는다)


def _contains_near(val, dom):
    """CONTAINS 값이 그 칸의 어떤 값에도 들어 있지 않을 때, 표기만 다른 부분 글이 칸 값들에서 한 가지로만 나오면 그 부분 글. 아니면 None.
    '한국어 말하기' → '한국어말하기', '공학수학1' → '공업수학1'."""
    key = _KEY(val)
    if not key or any(val in d for d in dom) or any(len(d) > CONTAINS_VALUE_MAX for d in dom):
        return None
    found = {part for d in dom for part in _parts_with_key(d, key)}
    if not found and _is_hangul(str(val)[:1]):  # 같은 길이의 부분 글 가운데 한 글자만 다른 것
        same_length = {d[i : i + len(val)] for d in dom for i in range(len(d) - len(val) + 1)}
        found = {w for w in same_length if _one_hangul_apart(w, val) and _sounds(w, val)}
    return found.pop() if len(found) == 1 else None


def _parts_with_key(text, key):
    """text의 부분 글 가운데 띄어쓰기·문장부호·대소문자를 빼면 key와 같은 것들(시작 자리마다 가장 짧은 것)."""
    for i in range(len(text)):
        if not _KEY(text[i]) or not key.startswith(_KEY(text[i])):
            continue
        for j in range(i + 1, len(text) + 1):
            part = _KEY(text[i:j])
            if part == key:
                yield text[i:j]
                break
            if not key.startswith(part):
                break


class _LiteralFixer:
    """조건 하나하나의 값을 그래프의 실제 값에 맞춘다. 바꾼 것은 changes에 모은다. 인자는 fix_literals와 같다."""

    def __init__(self, stmt, domain, name_to_course, columns):
        self.labels = dict(re.findall(r'\((\w+)\s*:\s*`?(\w+)`?', stmt))
        self.domain, self.name_to_course, self.columns = domain, name_to_course, columns
        self.changes = []

    def _columns_of(self, var):
        """변수의 레이블과 그 레이블의 글자 칸들."""
        label = self.labels.get(var)
        return label, (self.columns(label) or {}) if self.columns and label else {}

    def _near_value(self, var, prop, val):
        """그 칸에 없는 값이면 표기만 다른 실제 값. 과목 이름은 이름 잇기(name_to_course)를 먼저 본다."""
        label = self.labels.get(var)
        values = self.domain(label, prop) if label else None
        if not values or val in values:
            return None
        if prop == '이름':
            course = self.name_to_course(val) if label == '과목' else None
            if course and course in values:
                return course
        return _near(val, values)

    def _printed(self, var, prop, val):
        """학년·학기 칸에 원문 인쇄 표기를 그대로 건 조건("'1,2' IN c.편성학기", "c.편성표기 = '2.3.4'")은 늘 0행이다.
        그 표기가 편성표기의 학년 쪽에만 있으면 STARTS WITH, 학기 쪽에만 있으면 ENDS WITH 조건으로. 아니면 None."""
        label, columns = self._columns_of(var)
        if prop not in PRINTED_PART or PRINTED_SRC not in columns or (prop in columns and val in columns[prop][1]):
            return None
        halves = [v.split(PRINTED_SEP, 1) for v in columns[PRINTED_SRC][1] if PRINTED_SEP in v]
        sides = {i for i in (0, 1) if any(h[i] == val for h in halves)}
        if PRINTED_PART[prop] is not None:
            sides &= {PRINTED_PART[prop]}
        if len(sides) != 1:
            return None
        is_year = sides == {0}
        self.changes.append(
            {
                '칸': '%s.%s' % (label, prop),
                '원래': val,
                '바꾼 칸': '%s.%s' % (label, PRINTED_SRC),
                '꼴': '인쇄 표기 ' + ('학년' if is_year else '학기'),
            }
        )
        if is_year:
            return "%s.%s %s '%s'" % (var, PRINTED_SRC, 'STARTS WITH', val + PRINTED_SEP)
        return "%s.%s %s '%s'" % (var, PRINTED_SRC, 'ENDS WITH', PRINTED_SEP + val)

    def _other_column(self, var, prop, quote, val, whole):
        """값이 그 칸에는 없고 같은 레이블의 다른 칸 하나에만 있으면 그 칸을 보는 조건(핵심역량 값을 전공능력 칸에 건 것). 아니면 받은 그대로(whole)."""
        label, columns = self._columns_of(var)
        if prop not in columns or val in columns[prop][1] or _near(val, columns[prop][1]) is not None:
            return whole
        others = [p for p, (_kind, values) in columns.items() if p != prop and val in values]
        if len(others) != 1:
            return whole
        other = others[0]
        self.changes.append({'칸': '%s.%s' % (label, prop), '원래': val, '바꾼 칸': '%s.%s' % (label, other)})
        if columns[other][0] == 'list':
            return '%s%s%s IN %s.%s' % (quote, val, quote, var, other)
        return '%s.%s = %s%s%s' % (var, other, quote, val, quote)

    def _changed(self, var, prop, val, new, **more):
        """값을 바꾼 것을 적는다."""
        self.changes.append({'칸': '%s.%s' % (self.labels.get(var), prop), '원래': val, '바꾼 값': new, **more})

    def equal(self, m):
        """x.칸 = '값'"""
        var, prop, quote, val = m.groups()
        new = self._near_value(var, prop, val)
        if new is None:
            printed = self._printed(var, prop, val) if self.columns else None
            return printed or self._other_column(var, prop, quote, val, m.group(0))
        self._changed(var, prop, val, new)
        return '%s.%s = %s%s%s' % (var, prop, quote, new, quote)

    def in_list(self, m):
        """x.칸 IN ['값', …]"""
        var, prop, body = m.groups()

        def one(x):
            """목록 안의 값 하나."""
            quote, val = x.groups()
            new = self._near_value(var, prop, val)
            if new is None:
                return x.group(0)
            self._changed(var, prop, val, new)
            return quote + new + quote

        return '%s.%s IN [%s]' % (var, prop, re.sub(r"(['\"])([^'\"]*)\1", one, body))

    def member(self, m):
        """'값' IN x.칸"""
        quote, val, var, prop = m.groups()
        _label, columns = self._columns_of(var)
        if prop in columns and val in columns[prop][1]:
            return m.group(0)
        new = _near(val, columns[prop][1]) if prop in columns else None
        if new is None:
            return self._printed(var, prop, val) or self._other_column(var, prop, quote, val, m.group(0))
        self._changed(var, prop, val, new)
        return '%s%s%s IN %s.%s' % (quote, new, quote, var, prop)

    def contains(self, m):
        """x.칸 CONTAINS '값'. 목록 칸이면 IN으로 바꾼다(Neo4j는 목록에 CONTAINS를 쓰면 null)."""
        var, prop, quote, val = m.groups()
        _label, columns = self._columns_of(var)
        if prop not in columns:
            return m.group(0)
        kind, values = columns[prop]
        if kind == 'list':
            new = val if val in values else _near(val, values)
            if new is None:
                return self._printed(var, prop, val) or m.group(0)
            self._changed(var, prop, val, new, 꼴='목록 칸 CONTAINS → IN')
            return '%s%s%s IN %s.%s' % (quote, new, quote, var, prop)
        new = _contains_near(val, values)
        if new is None:
            return m.group(0)
        self._changed(var, prop, val, new, 꼴='CONTAINS')
        return '%s.%s CONTAINS %s%s%s' % (var, prop, quote, new, quote)


def fix_literals(stmt, domain, name_to_course, columns=None):
    """조건의 값을 그래프의 실제 값에 맞춘 문장과 [바꾼 것].
    domain(레이블, 칸) → 그 칸의 글자 값 집합(없으면 None), name_to_course(이름) → 과목 이름(없으면 None),
    columns(레이블) → {칸: ('one'|'list', 글자 값 집합)}. columns가 있으면 값이 다른 칸에 있는 조건과 IN x.칸·CONTAINS 조건도 본다."""
    fixer = _LiteralFixer(stmt, domain, name_to_course, columns)
    stmt = re.sub(r"\b(\w+)\.`?(\w+)`?\s*=\s*(['\"])([^'\"]*)\3", fixer.equal, stmt)
    stmt = re.sub(r"\b(\w+)\.`?(\w+)`?\s+IN\s+\[([^\]]*)\]", fixer.in_list, stmt)
    if columns:
        stmt = re.sub(r"(['\"])([^'\"]*)\1\s+IN\s+(\w+)\.`?(\w+)`?(?![\w(])", fixer.member, stmt)
        stmt = re.sub(r"\b(\w+)\.`?(\w+)`?\s+(?i:CONTAINS)\s+(['\"])([^'\"]*)\3", fixer.contains, stmt)
    return stmt, fixer.changes


def repair(q, domain, name_to_course, columns=None):
    """고친 문장들과 고친 내용. 고칠 것이 없으면 ([q], {}). domain·name_to_course·columns는 fix_literals와 같다."""
    notes = {}
    text = strip_comments(q)
    if text != q.strip():
        notes['설명 지움'] = True
    statements = split_statements(text.rstrip(';').strip())
    if len(statements) > 1:
        notes['나눠 실행'] = len(statements)
    out, dropped, changes = [], 0, []
    for s in statements:
        s, count = dedupe_return(s)
        dropped += count
        s, changed = fix_literals(s, domain, name_to_course, columns)
        changes += changed
        out.append(s)
    if dropped:
        notes['같은 열 줄임'] = dropped
    if changes:
        notes['값 표기 맞춤'] = changes
    return out, notes
