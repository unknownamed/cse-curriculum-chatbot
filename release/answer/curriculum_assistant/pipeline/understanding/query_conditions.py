"""고르기가 쓴 그래프 조회문(Cypher)의 학년·학기·이수구분 조건을 질문과 맞춘다. 모델을 부르지 않는다.

stages/understand가 부른다. 한 문장이고 조건을 AND로만 이은 조회만 고치고, 고칠 수 없는데 물은 범위와 다르면 실행하지 않게 막는다.
  dedupe_cypher              같은 조회를 여러 번 쓴 것을 하나로
  align_term                 'N학년 M학기'가 질문과 다르면 질문의 값으로
  complete_kind              질문이 말한 이수구분이 빠졌으면 더한다
  complete_term_filter       학년만(또는 학기만) 걸었으면 나머지 하나를 더한다
  unsupported_cypher_grades  대화에 나온 적 없는 학년을 건 조회를 막는다
  aggregate_missing_grade    질문이 말한 학년을 빼고 세는 조회를 막는다
고친 것은 sel에 원래 조회문과 함께 남긴다."""

import re

from .student_conditions import said_grades
from .student_types import squeeze

# 과목 하나의 MATCH … WHERE … RETURN … 꼴: (과목 변수, WHERE 조건, RETURN부터 끝)
_CYPHER_ONE = re.compile(
    r'^\s*MATCH\s*\(\s*([A-Za-z_가-힣][0-9A-Za-z_가-힣]*)\s*:\s*과목\b[^)]*\)\s+WHERE\s+(.+?)\s+(RETURN\s+.+)$',
    re.S | re.I,
)
_PAIR = re.compile(r'([1-4])\s*학년\s*([12])\s*학기')


def dedupe_cypher(sel):
    """같은 조회를 ;로 여러 번 쓴 것을 하나로 줄이고 True. 서로 다른 문장이 섞였으면 그대로 둔다(실행하는 쪽이 판단)."""
    query = sel.get('cypher')
    if not isinstance(query, str) or ';' not in query:
        return False
    parts = [p.strip() for p in query.split(';') if p.strip()]
    if len(set(parts)) != 1:
        return False
    sel['cypher'] = parts[0]
    sel['cypher_deduped'] = len(parts)
    return True


# ---------------- 학년·학기 ----------------
def _terms_in(text):
    """글에 나온 'N학년 M학기'들(겹치지 않게)."""
    return list(dict.fromkeys(_PAIR.findall(str(text or ''))))


def complete_term_filter(sel, utterance):
    """'3학년 2학기 과목 알려줘'의 조회가 3학년만 걸었으면 2학기를, 2학기만 걸었으면 3학년을 더한다.
    둘 가운데 하나를 걸었다는 것이 그 짝을 조회 조건으로 읽었다는 표시다. 둘 다 없거나 질문에 짝이 둘 이상이면 그대로 둔다."""
    query = sel.get('cypher')
    if not isinstance(query, str) or ';' in query:
        return None
    pairs = _terms_in(utterance)
    if len(pairs) != 1 or len(re.findall(r'\b(?:MATCH|WITH|UNION|CALL)\b', query, re.I)) != 1:
        return None
    m = _CYPHER_ONE.match(query)
    if not m or re.search(r'\b(?:OR|XOR|NOT)\b', m.group(2), re.I):
        return None  # AND를 덧붙여도 뜻이 바뀌지 않는 조회만
    course, where, tail = m.groups()
    grade, term = pairs[0]
    add = _missing_half(course, where, grade, term)
    if not add:
        return None
    sel['cypher'] = query[: m.start(3)].rstrip() + ' AND ' + add + ' ' + tail
    sel['cypher_term_completed'] = {'원래 쿼리': query, '더한 조건': add, '근거': '%s학년 %s학기' % (grade, term)}
    if sel.get('cypher_meaning'):
        added = '%s학기' % term if 'IN %s.편성학기' % course in add else '%s학년' % grade
        sel['cypher_meaning'] = sel['cypher_meaning'] + ' — 질문의 %s 조건을 프로그램이 더함' % added
    return sel['cypher_term_completed']


def _missing_half(course, where, grade, term):
    """학년과 학기 가운데 빠진 조건(둘 다 있거나 둘 다 없으면 None)."""
    grade_set = re.compile(r'(?<![0-9])(\d)\s+IN\s+' + re.escape(course) + r'\.편성학년(?![0-9A-Za-z_가-힣])')
    term_used = re.compile(re.escape(course) + r'\.편성학기(?![0-9A-Za-z_가-힣])')
    grades = grade_set.findall(where)
    if grades == [grade] and not term_used.search(where):
        return "'%s학기' IN %s.편성학기" % (term, course)
    same_term = re.search(r"'%s학기'\s+IN\s+%s\.편성학기" % (term, re.escape(course)), where)
    if not grades and '편성학년' not in where and same_term and len(term_used.findall(where)) == 1:
        return '%s IN %s.편성학년' % (grade, course)
    return None


def align_term(sel, utterance):
    """질문 풀이(없으면 질문 글)의 'N학년 M학기'가 하나인데 조회가 다른 학년·학기를 걸었으면 그 값으로 바꾼다."""
    query = sel.get('cypher')
    m = _CYPHER_ONE.match(query) if isinstance(query, str) else None
    if not m:
        return None
    pairs = _terms_in(sel.get('question_resolved')) or _terms_in(utterance)
    if len(pairs) != 1:
        return None
    grade, term = pairs[0]
    course, where = re.escape(m.group(1)), m.group(2)
    grade_set = re.compile(r'(?<![0-9])([1-4])(\s+IN\s+' + course + r'\.편성학년)')
    term_set = re.compile(r"'([12])학기'(\s+IN\s+" + course + r'\.편성학기)')
    if _positive(where) != where:
        new = _swap_negated_grade(where, grade, term, grade_set, term_set)
    elif re.search(r'\b(?:OR|XOR|NOT)\b', where, re.I):
        new = None
    else:
        new = where
        used = [x[0] for x in grade_set.findall(where)]
        if used and grade not in used:
            new = grade_set.sub(lambda x: grade + x.group(2), new)
        used = [x[0] for x in term_set.findall(where)]
        if used and term not in used:
            new = term_set.sub(lambda x: "'%s학기'%s" % (term, x.group(2)), new)
        if new == where:
            new = None
    if new is None:
        return None
    sel['cypher'] = query[: m.start(2)] + new + query[m.end(2) :]
    sel['cypher_term_aligned'] = {'원래 쿼리': query, '근거': '%s학년 %s학기' % (grade, term)}
    return sel['cypher_term_aligned']


def _swap_negated_grade(where, grade, term, grade_set, term_set):
    """'3-2에만 있는 과목'을 거꾸로 '2학년에 있고 3학년에 없는'으로 쓴 조건은 두 학년을 서로 바꾼다. 그런 꼴이 아니면 None."""
    kept = _positive(where)
    on = {x[0] for x in grade_set.findall(kept)}
    if len(on) != 1 or grade in on or re.search(r'\b(?:OR|XOR)\b', kept, re.I):
        return None
    if grade not in {x[0] for x in grade_set.findall(where)} or term not in [x[0] for x in term_set.findall(kept)]:
        return None
    other = min(on)
    swap = {grade: other, other: grade}
    return grade_set.sub(lambda x: swap.get(x.group(1), x.group(1)) + x.group(2), where)


# ---------------- 이수구분 ----------------
_KIND_NOT = re.compile(r'(?:과목|교과목)?(?:은|는|이|가|을|를|만|도)?(?:말고|빼|제외|아닌|아니|이외|외에|외의)')


def complete_kind(kg, sel, utterance):
    """'전선만 남긴 다음 …'처럼 질문이 이수구분 하나로 걸렀는데 조회에 이수구분·영역이 아예 없으면 그 조건을 더한다.
    과목을 이름·번호로 집은 조회는 그 과목의 이수구분을 묻는 것일 수 있어 그대로 둔다."""
    query = sel.get('cypher')
    m = _CYPHER_ONE.match(query) if isinstance(query, str) else None
    if not m or sel.get('cypher_blocked') or ';' in query:
        return None
    if len(re.findall(r'\b(?:MATCH|WITH|UNWIND|UNION|CALL)\b', query, re.I)) != 1:
        return None
    course, where = m.group(1), m.group(2)
    kinds = sorted({c['attrs'].get('classification') for c in kg.courses.values()} - {None})
    if re.search(r'\b(?:OR|XOR|NOT)\b', where, re.I) or any(kind in query for kind in kinds):
        return None
    if re.search(r'이수구분|영역|학수번호|\.\s*`?(?:이름|영문명|id)\b', query):
        return None
    kind = _asked_kind(kinds, squeeze(utterance))
    if kind is None:
        return None
    add = "%s.이수구분 = '%s'" % (course, kind)
    sel['cypher'] = query[: m.end(2)] + ' AND ' + add + query[m.end(2) :]
    sel['cypher_kind_completed'] = {'원래 쿼리': query, '더한 조건': add}
    return sel['cypher_kind_completed']


def _asked_kind(kinds, text):
    """질문이 말한 이수구분 하나. '전공필수 말고'처럼 뺀 것이 있거나 하나로 정해지지 않으면 None. 전공선택은 '전선'으로도 부른다."""
    hit = set()
    for kind in kinds:
        names = (kind, kind[0] + kind[2]) if re.fullmatch(r'[가-힣]{4}', kind) else (kind,)
        for name in names:
            for x in re.finditer(re.escape(name), text):
                if _KIND_NOT.match(text[x.end() :]):
                    return None
                hit.add(kind)
    return hit.pop() if len(hit) == 1 else None


# ---------------- NOT 조건 ----------------
_LITERAL = re.compile(r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"")


def _blank_literals(query):
    """따옴표 안의 글자를 빈칸으로 바꾼 조회문(길이는 그대로)."""
    return _LITERAL.sub(lambda m: m.group(0)[0] + ' ' * (len(m.group(0)) - 2) + m.group(0)[-1], query)


def _without_negated(query):
    """NOT (…)·NOT 조건을 지운 조회문(따옴표 안도 빈칸). 그 안의 학년은 조회가 빼는 학년이라 대화에 없어도 지어낸 조건이 아니다."""
    text = _blank_literals(query)
    out = list(text)
    for m in re.finditer(r'\bNOT\b\s*', text, re.I):
        for i in range(m.start(), min(_negated_end(text, m.end()) + 1, len(text))):
            out[i] = ' '
    return ''.join(out)


def _negated_end(text, start):
    """NOT 바로 뒤(start)에서 시작하는 조건의 마지막 글자 자리."""
    if start < len(text) and text[start] == '(':
        depth = 0
        for i in range(start, len(text)):
            depth += (text[i] == '(') - (text[i] == ')')
            if depth == 0:
                return i
        return len(text)
    following = re.search(r'\b(?:AND|OR|XOR|RETURN|WITH)\b|\)', text[start:], re.I)
    return start + (following.start() if following else len(text) - start) - 1


def _positive(query):
    """NOT 조건만 빈칸으로 지운 글(따옴표 안의 글자는 그대로 둠)."""
    blanked = zip(query, _blank_literals(query), _without_negated(query))
    return ''.join(c if a == b else ' ' for c, a, b in blanked)


# ---------------- 실행하지 않을 조회 ----------------
def unsupported_cypher_grades(sel, said, answers):
    """조회가 건 학년이 학생 글과 앞 답 어디에도 없으면 실행하지 않는다.
    '맨 처음에 물어본 학기'를 대화에 없는 1학년으로 지어내면 0행이 나와 '없습니다'라고 답하게 된다."""
    query = sel.get('cypher')
    if not isinstance(query, str):
        return None
    kept = _without_negated(query)
    grades = re.findall(r'(?<![0-9])(\d)\s+IN\s+[A-Za-z_가-힣][0-9A-Za-z_가-힣]*\.편성학년(?![0-9A-Za-z_가-힣])', kept)
    grades += re.findall(r'[A-Za-z_가-힣][0-9A-Za-z_가-힣]*\.편성학년\s*=\s*(\d)(?![0-9])', kept)
    texts = list(said or []) + list(answers or [])
    if not grades or '전학년' in '|'.join(squeeze(t) for t in texts if t):
        return None
    known = said_grades(texts)
    missing = [g + '학년' for g in dict.fromkeys(grades) if g not in known]
    if not missing:
        return None
    sel['cypher_blocked'] = {'쿼리': query, '없는 조건': missing}
    return sel['cypher_blocked']


_AGG = re.compile(r'\b(?:count|sum|size)\s*\(', re.I)
# 학생 자신의 학년을 말한 꼴('4학년인데', '3학년이야', '2학년 학생') — 조회 범위가 아니다
_OWN_GRADE = re.compile(r'^(?:인데|이고|이야|이에요|이예요|입니다|이라|이면|이니까|이니|이지만|학생|생|때|으로서|으로)')


def aggregate_missing_grade(sel, utterance):
    """'1학년 지도에서 … 몇 개야?'에 학년 조건 없이 세거나 더하는 조회는 물은 범위의 수가 아니다 — 실행하지 않는다.
    학생 자신의 학년('4학년인데')·'전학년'·'N학년도'는 범위로 보지 않는다."""
    query = sel.get('cypher')
    if not isinstance(query, str) or sel.get('cypher_blocked'):
        return None
    body = re.sub(r'//[^\n]*', '', query)
    if not _AGG.search(body) or '학년' in body:
        return None
    text = squeeze(utterance)
    said = re.finditer(r'(?<![0-9전])([1-4])학년(?!도)', text)
    grades = [m.group(1) + '학년' for m in said if not _OWN_GRADE.match(text[m.end() :])]
    if not grades:
        return None
    sel['cypher_blocked'] = {
        '쿼리': query,
        '빠진 조건': list(dict.fromkeys(grades)),
        '이유': '질문이 말한 학년 범위가 세는 조회에 없음 — 조회하지 않음',
    }
    return sel['cypher_blocked']
