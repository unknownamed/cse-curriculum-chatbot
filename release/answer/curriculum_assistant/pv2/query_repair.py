"""[cons_20261201g4] 조회 고치기 — 고르기가 쓴 Cypher를 실행 전에 프로그램이 고친다(고르기 지시문은 그대로).

근거(understanding_20261125/11_조회고치기_설계.md): m9 개발·운영 재생 446쿼리 중 실행 오류 13·결과 0건 14.
- 실행 오류: 문장 여러 개를 이어 붙임(RETURN 뒤 MATCH, ';'), 열 이름이 다른 UNION, RETURN의 같은 열 두 번, 끝의 '//' 설명.
- 0건: 같다(=)·목록(IN) 조건의 값 표기가 그래프와 다름('데이터베이스개론' ↔ '데이타베이스개론', '문화와사회' ↔ '사회와문화').
고치는 것(뜻은 바꾸지 않음):
  ① 문자열 밖의 '//' 설명 지우기 ② 문장 나누기(';', RETURN 뒤의 새 MATCH, 열 이름이 다른 UNION) — 나눈 문장은 각각 실행해 결과를 합친다
  ③ RETURN의 같은 열 하나만 ④ 같다·IN 값이 그래프의 실제 값에 없을 때, 실제 값 가운데 하나로만 정해지면 그 값으로
     (이름은 그래프 이름 잇기 resolve_name이 과목 하나로 정할 때, 그 밖의 값은 띄어쓰기·문장부호를 뺀 글자나 '와·과·및' 앞뒤 낱말 순서만 다를 때).
하나로 정해지지 않으면 그대로 둔다. 고친 내용은 결과의 '고친 조회'에 적는다."""
import re

_STR = re.compile(r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"")


def mask(q):
    return _STR.sub(lambda m: m.group(0)[0] + ' ' * (len(m.group(0)) - 2) + m.group(0)[-1], q)


def strip_comments(q):
    m = mask(q); out = []; i = 0
    while i < len(q):
        j = m.find('//', i)
        if j < 0: out.append(q[i:]); break
        out.append(q[i:j]); k = m.find('\n', j); i = len(q) if k < 0 else k
    return ''.join(out).strip()


def _return_cols(stmt):
    m = mask(stmt); r = list(re.finditer(r'\bRETURN\b', m, re.I))
    if not r: return None
    tail = stmt[r[-1].end():]
    tail = re.split(r'\b(ORDER\s+BY|LIMIT|SKIP)\b', tail, flags=re.I)[0]
    cols = []
    for item in _top_split(tail):
        a = re.search(r'\bAS\s+(\w+)\s*$', item.strip(), re.I)
        cols.append(a.group(1) if a else item.strip())
    return cols


def _top_split(text):
    """쉼표로 나누되 괄호·대괄호·중괄호·문자열 안은 나누지 않는다."""
    m = mask(text); parts, depth, start = [], 0, 0
    for i, ch in enumerate(m):
        if ch in '([{': depth += 1
        elif ch in ')]}': depth -= 1
        elif ch == ',' and depth == 0: parts.append(text[start:i]); start = i + 1
    parts.append(text[start:])
    return [p for p in parts if p.strip()]


def split_statements(q):
    stmts = []
    m = mask(q); start = 0
    for i, ch in enumerate(m):
        if ch == ';': stmts.append(q[start:i]); start = i + 1
    stmts.append(q[start:])
    out = []
    for s in [s.strip() for s in stmts if s.strip()]:
        # RETURN 뒤에 다시 MATCH로 시작하는 문장(UNION 없이) → 나눈다
        ms = mask(s); cuts = [0]
        for r in re.finditer(r'\bRETURN\b', ms, re.I):
            nxt = re.search(r'\b(OPTIONAL\s+MATCH|MATCH|UNWIND)\b', ms[r.end():], re.I)
            uni = re.search(r'\bUNION\b', ms[r.end():], re.I)
            if nxt and (not uni or uni.start() > nxt.start()):
                cuts.append(r.end() + nxt.start())
        pieces = [s[a:b].strip() for a, b in zip(cuts, cuts[1:] + [len(s)])]
        for p in pieces:
            # UNION의 열 이름이 서로 다르면 나눈다(같으면 그대로 둔다)
            mp = mask(p); us = [u for u in re.finditer(r'\bUNION(\s+ALL)?\b', mp, re.I)]
            if us:
                segs, a = [], 0
                for u in us: segs.append(p[a:u.start()].strip()); a = u.end()
                segs.append(p[a:].strip())
                cols = [_return_cols(x) for x in segs]
                if any(c != cols[0] for c in cols): out.extend(segs); continue
            out.append(p)
    return out


def dedupe_return(stmt):
    m = mask(stmt); r = list(re.finditer(r'\bRETURN\b', m, re.I))
    if not r: return stmt, 0
    head, tail = stmt[:r[-1].end()], stmt[r[-1].end():]
    mt = mask(tail); end = re.search(r'\b(ORDER\s+BY|LIMIT|SKIP)\b', mt, re.I)
    body, rest = (tail[:end.start()], tail[end.start():]) if end else (tail, '')
    items = _top_split(body); seen, keep = set(), []
    for it in items:
        k = re.sub(r'\s+', ' ', it.strip())
        # 숫자끼리만 계산한 열(예: '79 - 76 AS 부족_점수')은 그래프 값이 아니라 고르기가 정한 수다 — 조회 결과로 넘기지 않는다
        if re.match(r'^\(?\s*-?\d+(\.\d+)?\s*[-+*/]\s*-?\d+(\.\d+)?\s*\)?(\s+AS\s+\w+)?$', k, re.I): continue
        name = (re.search(r'\bAS\s+(\w+)\s*$', k, re.I) or re.match(r'(.*)', k)).group(1)
        if name in seen: continue
        seen.add(name); keep.append(it.strip())
    if len(keep) == len(items): return stmt, 0
    return head + ' ' + ', '.join(keep) + (' ' + rest.strip() if rest.strip() else ''), len(items) - len(keep)


_KEY = lambda s: re.sub(r'[\s\W_]+', '', str(s)).lower()
_HANGUL = lambda ch: '가' <= ch <= '힣'


def _one_hangul_apart(a, b):
    """띄어쓰기·문장부호를 뺀 두 글이 길이가 같고(5자 이상) 한글 한 글자만 다르면 참('데이터베이스개론'·'데이타베이스개론').
    숫자·로마숫자·영문이 다른 경우는 다른 대상이므로 거짓(현장실습1·현장실습3)."""
    a, b = _KEY(a), _KEY(b)
    if len(a) != len(b) or len(a) < 5 or a == b: return False
    diff = [(x, y) for x, y in zip(a, b) if x != y]
    return len(diff) == 1 and _HANGUL(diff[0][0]) and _HANGUL(diff[0][1])


_SAME_SENSE = (('의과와및', '', ''), ('개원이총', '', '론'), ('학업', '공', ''), ('습험', '실', ''))      # 과목 이름에서 뜻이 같은 한 글자: (서로 바꿔 쓰는 글자들, 바로 앞, 바로 뒤)


def _sounds(a, b):
    """[12-26 F425] 한 글자만 다른 두 이름의 그 글자가 낱자를 하나라도 나누면 참. '중국어회화'를 '한국어회화'로, '경영학원론'을 '경제학원론'으로 잇던 것 — 오타·표기 차이(터·타, 팅·틸)는 낱자를 나누지만 다른 말은 나누지 않는다. 후보가 하나인지는 이 조건을 보기 전에 센다."""
    p, q = _KEY(a), _KEY(b); i = next(j for j, (u, v) in enumerate(zip(p, q)) if u != v); x, y = p[i], q[i]
    if any(x in same and y in same and (not left or p[i - 1:i] == left) and (not right or p[i + 1:i + 2] == right) and (left or right or 0 < i < len(p) - 1) for same, left, right in _SAME_SENSE): return True      # [12-26 rev27 A14] '공학수학1'(공업수학1)·'대학생활과설계'(대학생활의설계)
    return bool(_jamo(x) & _jamo(y))


def _alike(val, dom):
    hits = [d for d in dom if _one_hangul_apart(d, val)]; return hits if len(set(hits)) == 1 and _sounds(hits[0], val) else []


def _jamo(ch):
    n = ord(ch) - 0xac00; first, mid, last = n // 588, n % 588 // 28, n % 28
    return {'ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ'[first], 'ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ'[mid], ' ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ'[last]} - {' '}


_TOK = lambda s: tuple(sorted(t for t in re.split(r'[\s\W_]+|와|과|및', str(s)) if t))


def _near(val, dom):
    """[cons_20261202h3 P183] fix()와 같은 표기 맞춤(띄어쓰기·문장부호 / 와·과·및 앞뒤 순서 / 한글 한 글자) — 하나로 정해질 때만."""
    hits = [d for d in dom if _KEY(d) == _KEY(val)] or [d for d in dom if _TOK(d) == _TOK(val) and _TOK(val)] \
        or _alike(val, dom)
    return hits[0] if len(set(hits)) == 1 else None


# [cons_20261203h10 T2] 원문 인쇄 칸과 그 칸을 풀어 놓은 목록 칸(스키마 사실 — cypher_graph '편성표기=원문 학년/학기 그대로'): 목록 칸 → 인쇄 칸의 몇째 쪽(None = 어느 쪽이든)
PRINTED_SRC, PRINTED_SEP = '편성표기', '/'
PRINTED_PART = {'편성학년': 0, '편성학기': 1, '편성표기': None}
CONTAINS_VALUE_MAX = 200   # [P183] 부분 글 표기 맞춤은 값이 이 길이 이하인 칸에서만(긴 글 칸 '내용'은 찾기용 원문이라 맞추지 않음)


def _contains_near(val, dom):
    """[cons_20261202h3 P183] CONTAINS 값이 그 칸의 어떤 값에도 들어 있지 않을 때, 띄어쓰기·문장부호·대소문자만 다른 부분 글이 칸 값들에서
    한 가지로만 나오면 그 부분 글('한국어 말하기' → '한국어말하기', 'calculus1' → 'Calculus 1'). HOLDOUT11:L120."""
    k = _KEY(val)
    if not k or any(val in d for d in dom) or any(len(d) > CONTAINS_VALUE_MAX for d in dom): return None
    found = set()
    for d in dom:
        for i in range(len(d)):
            if not _KEY(d[i]) or not k.startswith(_KEY(d[i])): continue
            for j in range(i + 1, len(d) + 1):
                kk = _KEY(d[i:j])
                if kk == k: found.add(d[i:j]); break
                if not k.startswith(kk): break
    if not found and '가' <= str(val)[:1] <= '힣':      # [12-26 F505] CONTAINS '공학수학1'·'데이터베이스' — 같은 길이의 부분 글 가운데 한 글자만 다르고 소리나 뜻이 가까운 것이 하나뿐일 때
        near = {d[i:i + len(val)] for d in dom for i in range(len(d) - len(val) + 1)}; near = {w for w in near if _one_hangul_apart(w, val) and _sounds(w, val)}
        return near.pop() if len(near) == 1 else None
    return found.pop() if len(found) == 1 else None


def fix_literals(stmt, domain, name_to_course, columns=None):
    """같다·IN 값 고치기. domain(label, prop) → 그래프의 실제 값 집합(없으면 None). 반환 (고친 문장, [바꾼 것]).
    [cons_20261202h3 P183] columns(label) → {칸: ('one'|'list', 글자 값 집합)}(그래프의 글자·글자 목록 칸)가 있으면 더 한다:
      'v' IN x.p·x.p CONTAINS 'v' 꼴도 표기 맞춤, x.p = 'v'·'v' IN x.p의 값이 x.p에 없고(표기 맞춤도 안 됨) 같은 레이블의 다른 칸 하나에만 있으면
      그 칸으로(목록 칸이면 'v' IN x.q, 한 값 칸이면 x.q = 'v'). 여러 칸에 있으면 바꾸지 않는다.
      HOLDOUT11:L137·L154 — 핵심역량 값 '창의적사고'를 전공능력 칸에 걸어 0행 → '0학점'."""
    labels = dict(re.findall(r'\((\w+)\s*:\s*`?(\w+)`?', stmt))
    changes = []

    def fix(var, prop, val):
        lab = labels.get(var)
        if not lab: return None
        dom = domain(lab, prop)
        if not dom or val in dom: return None
        if prop == '이름':
            c = name_to_course(val) if lab == '과목' else None
            if c and c in dom: return c
        hits = [d for d in dom if _KEY(d) == _KEY(val)] or [d for d in dom if _TOK(d) == _TOK(val) and _TOK(val)] \
            or _alike(val, dom)
        return hits[0] if len(set(hits)) == 1 else None

    def cols_of(var):
        lab = labels.get(var)
        return lab, (columns(lab) or {}) if columns and lab else {}

    def printed(var, prop, val):
        """[cons_20261203h10 T2] 학년·학기 목록 칸(편성학년·편성학기)이나 인쇄 칸(편성표기='학년/학기')에 원문 인쇄 표기('1,2'·'2.3.4')를 그대로 건 조건은
        늘 0행이다(목록 칸 값은 '1학기'·'2학기'로 풀려 있음). 그 표기가 인쇄 칸의 학년 쪽에만 있으면 STARTS WITH, 학기 쪽에만 있으면 ENDS WITH로 바꾼다.
        HOLDOUT14:L335 "'1,2' IN c.편성학기", L265 "c.편성표기 = '2.3.4'". 칸 값에 이미 있는 값·양쪽 모두에 있는 표기는 바꾸지 않는다."""
        lab, cols = cols_of(var)
        if prop not in PRINTED_PART or PRINTED_SRC not in cols or (prop in cols and val in cols[prop][1]): return None
        halves = [v.split(PRINTED_SEP, 1) for v in cols[PRINTED_SRC][1] if PRINTED_SEP in v]
        side = {i for i in (0, 1) if any(h[i] == val for h in halves)}
        want = PRINTED_PART[prop]
        if want is not None: side &= {want}
        if len(side) != 1: return None
        i = side.pop()
        changes.append({'칸': '%s.%s' % (lab, prop), '원래': val, '바꾼 칸': '%s.%s' % (lab, PRINTED_SRC), '꼴': '인쇄 표기 ' + ('학년' if i == 0 else '학기')})
        return "%s.%s %s '%s'" % (var, PRINTED_SRC, 'STARTS WITH' if i == 0 else 'ENDS WITH', val + PRINTED_SEP if i == 0 else PRINTED_SEP + val)

    def move(var, prop, quote, val, whole):   # [cons_20261202h3 P183] 값이 다른 칸 하나에만 있으면 그 칸으로
        lab, cols = cols_of(var)
        if prop not in cols or val in cols[prop][1] or _near(val, cols[prop][1]) is not None: return whole
        other = [p for p, (_k, vals) in cols.items() if p != prop and val in vals]
        if len(other) != 1: return whole
        p2 = other[0]
        changes.append({'칸': '%s.%s' % (lab, prop), '원래': val, '바꾼 칸': '%s.%s' % (lab, p2)})
        return '%s%s%s IN %s.%s' % (quote, val, quote, var, p2) if cols[p2][0] == 'list' else '%s.%s = %s%s%s' % (var, p2, quote, val, quote)

    def eq(m):
        var, prop, quote, val = m.group(1), m.group(2), m.group(3), m.group(4)
        new = fix(var, prop, val)
        if new is None:
            p = printed(var, prop, val) if columns else None   # [h10 T2] 표기 맞춤이 안 될 때만
            return p or move(var, prop, quote, val, m.group(0))
        changes.append({'칸': '%s.%s' % (labels.get(var), prop), '원래': val, '바꾼 값': new})
        return '%s.%s = %s%s%s' % (var, prop, quote, new, quote)

    stmt = re.sub(r"\b(\w+)\.`?(\w+)`?\s*=\s*(['\"])([^'\"]*)\3", eq, stmt)

    def lst(m):
        var, prop, body = m.group(1), m.group(2), m.group(3)
        def one(x):
            val = x.group(2); new = fix(var, prop, val)
            if new is None: return x.group(0)
            changes.append({'칸': '%s.%s' % (labels.get(var), prop), '원래': val, '바꾼 값': new})
            return x.group(1) + new + x.group(1)
        return '%s.%s IN [%s]' % (var, prop, re.sub(r"(['\"])([^'\"]*)\1", one, body))

    stmt = re.sub(r"\b(\w+)\.`?(\w+)`?\s+IN\s+\[([^\]]*)\]", lst, stmt)
    if not columns: return stmt, changes

    def member(m):   # [cons_20261202h3 P183] 'v' IN x.p
        quote, val, var, prop = m.group(1), m.group(2), m.group(3), m.group(4)
        lab, cols = cols_of(var)
        if prop in cols and val in cols[prop][1]: return m.group(0)
        new = _near(val, cols[prop][1]) if prop in cols else None
        if new is None:
            p = printed(var, prop, val)   # [h10 T2] 표기 맞춤이 안 될 때만
            if p: return p
            if prop not in cols: return m.group(0)
            return move(var, prop, quote, val, m.group(0))
        changes.append({'칸': '%s.%s' % (lab, prop), '원래': val, '바꾼 값': new})
        return '%s%s%s IN %s.%s' % (quote, new, quote, var, prop)

    stmt = re.sub(r"(['\"])([^'\"]*)\1\s+IN\s+(\w+)\.`?(\w+)`?(?![\w(])", member, stmt)

    def contains(m):   # [cons_20261202h3 P183] x.p CONTAINS 'v' — 표기 맞춤만(칸 옮기기 없음)
        var, prop, quote, val = m.group(1), m.group(2), m.group(3), m.group(4)
        lab, cols = cols_of(var)
        if prop in cols and cols[prop][0] == 'list':   # [cons_20261203h10 T2] 목록 칸 CONTAINS 'v'는 글자 포함이 아니라 원소 검사(Neo4j는 목록에 CONTAINS를 쓰면 null → 0행)
            new = val if val in cols[prop][1] else _near(val, cols[prop][1])
            if new is None: return printed(var, prop, val) or m.group(0)
            changes.append({'칸': '%s.%s' % (lab, prop), '원래': val, '바꾼 값': new, '꼴': '목록 칸 CONTAINS → IN'})
            return '%s%s%s IN %s.%s' % (quote, new, quote, var, prop)
        if prop not in cols or cols[prop][0] != 'one': return m.group(0)
        new = _contains_near(val, cols[prop][1])
        if new is None: return m.group(0)
        changes.append({'칸': '%s.%s' % (lab, prop), '원래': val, '바꾼 값': new, '꼴': 'CONTAINS'})
        return '%s.%s CONTAINS %s%s%s' % (var, prop, quote, new, quote)

    stmt = re.sub(r"\b(\w+)\.`?(\w+)`?\s+(?i:CONTAINS)\s+(['\"])([^'\"]*)\3", contains, stmt)
    return stmt, changes


def repair(q, domain, name_to_course, columns=None):   # [cons_20261202h3 P183] columns
    """반환 (나눈 문장 목록, 고친 내용 dict). 고칠 것이 없으면 ([q], {})."""
    notes = {}
    q2 = strip_comments(q)
    if q2 != q.strip(): notes['설명 지움'] = True
    stmts = split_statements(q2.rstrip(';').strip())
    if len(stmts) > 1: notes['나눠 실행'] = len(stmts)
    out, dups, lits = [], 0, []
    for s in stmts:
        s, d = dedupe_return(s); dups += d
        s, ch = fix_literals(s, domain, name_to_course, columns); lits += ch
        out.append(s)
    if dups: notes['같은 열 줄임'] = dups
    if lits: notes['값 표기 맞춤'] = lits
    return out, notes
