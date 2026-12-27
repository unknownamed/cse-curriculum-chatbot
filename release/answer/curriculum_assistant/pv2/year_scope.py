"""선택 모델이 인용한 연도 조건의 축과 경계를 확인한다."""
import re

AXES = {'admission_year': '입학연도', 'curriculum_year': '교육과정 적용연도'}
_YEAR = r"[’']?(?:[0-9]{4}|[0-9]{2})(?![0-9])"
_SPAN = re.compile(
    rf'(?<![0-9A-Za-z])(?P<start>{_YEAR})\s*(?:학년도|년도|년)?'
    rf'(?:(?:\s*학번)?\s*(?:[~～〜∼\-–—]|부터|에서|내지)\s*(?P<end>{_YEAR})\s*(?:학년도|년도|년)?(?:\s*까지)?)?'
)
# These modifiers preserve an explicit date's grammatical attachment. They do
# not identify the academic event; the model must quote that event and date.
_FOCUS = r'(?:\s*(?:그\s+)?자체)?'
_ADVERBIAL = r'(?:(?:처음(?:으로)?|(?:곧)?바로|정식으로|공식적으로)\s*)?'   # [cons_20261203h7 P209] '처음입학'(붙여 씀)
# [cons_20261203h7 P209] 연도와 입학 사이의 낱말 하나('2024년에 컴공으로 처음 입학', '2015년 컴공에 들어왔고'). 숫자로 시작하는 낱말('2학기에')과
# 전과·편입·재입을 품은 낱말('전과로 들어왔어')은 받지 않는다 — 그 학생은 입학연도로 적용 교육과정을 정하지 않는 유형.
_NOT_ENTRY = r'(?![0-9A-Za-z가-힣]*(?:전과|편입|재입))'
_MID = r'(?:' + _NOT_ENTRY + r'[A-Za-z가-힣][0-9A-Za-z가-힣]*?(?:으로|로|에서|에)\s*|' + _NOT_ENTRY + r'[A-Za-z가-힣][0-9A-Za-z가-힣]*(?<![고며서면게니])\s+)?'   # 이음 꼴로 끝나는 낱말('졸업하고')은 사이 사건이라 받지 않음
_WHEN = r'(?:(?:(?:1[0-2]|[1-9])월|[12]학기)(?:에)?\s*)?'   # [12-25 P209] '2024년 3월에 입학', '2024학년도 1학기에 입학'
_BEFORE = {
    'admission_year': re.compile(r'(?:입학(?:\s*(?:연도|년도))?|(?<![0-9])(?<![0-9]\s)학번)' + _FOCUS + r'(?:\s*(?:는|은|이|가|[:：=]))?\s*$'),
    'curriculum_year': re.compile(
        r'(?:교육과정(?:\s*(?:적용\s*)?(?:연도|년도|기준))?|적용\s*(?:교육과정|연도|년도))'
        + _FOCUS + r'(?:\s*(?:는|은|이|가|[:：=]))?\s*$'
    ),
}
_AFTER = {
    # [cons_20261202h2 ⑥ T7] '2014년에 컴공 신입학'(HOLDOUT10:D01:6)처럼 연도 뒤 낱말 하나(학과 이름 등)를 사이에 둔 '신입학'도 입학연도.
    # '신입학'만 받는다(편입학·재입학은 '신입학'이 아님 — 그 학생의 입학연도로 적용 교육과정을 정하지 않는 유형).
    'admission_year': re.compile(r'^\s*(?:학번|(?:에\s*)?' + _WHEN + _MID + _MID + _ADVERBIAL + r'(?:입학(?!\s*(?:연도|년도))|들어(?:왔|온|와|갔|간)|신입생)'
                                 r'|(?:에\s*)?(?:[0-9A-Za-z가-힣]+\s+)?' + _ADVERBIAL + r'신입학)'),
    'curriculum_year': re.compile(r'^\s*(?:의\s*)?교육과정'),
}
_OPEN_END = re.compile(r'^\s*(?:이전|이후|이상|이하|미만|초과|부터|까지)')


def bounds(value):
    """정수는 단일값, 두 정수의 목록은 닫힌 구간이다."""
    pair = [value, value] if type(value) is int else value
    if (
        isinstance(pair, list)
        and len(pair) == 2
        and all(type(y) is int and 1900 <= y <= 2100 for y in pair)
        and pair[0] <= pair[1]
    ):
        return tuple(pair)
    return None


def mentions(text, axis):
    """연도 외에 같은 인용 안에서 그 연도의 축을 명시한 구절만 찾는다."""
    for m in _SPAN.finditer(text):
        before, after = text[:m.start()], text[m.end():]
        prefix, suffix = _BEFORE[axis].search(before), _AFTER[axis].match(after)
        other_suffix = any(rule.match(after) for key, rule in _AFTER.items() if key != axis)
        if suffix or (prefix and not other_suffix):
            start = prefix.start() if prefix and not suffix else m.start()
            end = m.end() + suffix.end() if suffix else m.end()
            if not m.group('end') and _OPEN_END.match(text[end:]):
                continue
            tokens = [x.lstrip("’'") for x in m.group('start', 'end') if x]
            yield text[start:end].strip(), tokens


def validates(axis, value, quote, said):
    span = bounds(value)
    if not span or not isinstance(quote, str) or not quote.strip():
        return False
    literal = ' '.join(quote.split())
    expected = [value] if type(value) is int else value
    return any(
        mention in literal and len(tokens) == len(expected) and all(
            token == (str(year) if len(token) == 4 else str(year)[2:])
            for token, year in zip(tokens, expected)
        )
        for turn in (' '.join(t.split()) for t in said)
        if literal in turn
        for mention, tokens in mentions(turn, axis)
    )


def overlap(left, right):
    start, end = max(left[0], right[0]), min(left[1], right[1])
    return (start, end) if start <= end else None


def uncovered(span, coverage):
    """요청한 범위에서 표의 구간과 겹치지 않는 이어진 구간을 구한다."""
    gaps, start = [], span[0]
    for lo, hi in sorted(coverage):
        match = overlap((start, span[1]), (lo, hi))
        if match is None:
            continue
        if start < match[0]:
            gaps.append((start, match[0] - 1))
        start = match[1] + 1
    if start <= span[1]:
        gaps.append((start, span[1]))
    return gaps


def show(span):
    return span[0] if span[0] == span[1] else list(span)
