"""연도 구간 셈(겹침·빈 곳)과, 학생의 말에서 입학연도·교육과정 적용연도를 가리키는 구절 찾기.
고르기 모델이 인용한 연도 조건을 확인할 때와 19쪽 경과조치 표를 맞춰 볼 때 쓴다. 구간은 양끝을 포함한다."""

import re

AXES = {'admission_year': '입학연도', 'curriculum_year': '교육과정 적용연도'}
_YEAR = r"[’']?(?:[0-9]{4}|[0-9]{2})(?![0-9])"
_SPAN = re.compile(
    rf'(?<![0-9A-Za-z])(?P<start>{_YEAR})\s*(?:학년도|년도|년)?'
    rf'(?:(?:\s*학번)?\s*(?:[~～〜∼\-–—]|부터|에서|내지)\s*(?P<end>{_YEAR})\s*(?:학년도|년도|년)?(?:\s*까지)?)?'
)
# 연도와 축을 가리키는 말 사이에 끼어도 되는 꾸밈말. 어느 사건의 연도인지는 정하지 않는다(그것은 모델이 사건과 연도를 함께 인용해야 한다)
_FOCUS = r'(?:\s*(?:그\s+)?자체)?'
_ADVERBIAL = r'(?:(?:처음(?:으로)?|(?:곧)?바로|정식으로|공식적으로)\s*)?'  # '처음입학'(붙여 씀)
# 연도와 입학 사이의 낱말 하나('2024년에 컴공으로 처음 입학', '2015년 컴공에 들어왔고'). 숫자로 시작하는 낱말('2학기에')과
# 전과·편입·재입을 품은 낱말('전과로 들어왔어')은 받지 않는다 — 그 학생은 입학연도로 적용 교육과정을 정하지 않는 유형.
_NOT_ENTRY = r'(?![0-9A-Za-z가-힣]*(?:전과|편입|재입))'
_MID = (
    r'(?:'
    + _NOT_ENTRY
    + r'[A-Za-z가-힣][0-9A-Za-z가-힣]*?(?:으로|로|에서|에)\s*|'
    + _NOT_ENTRY
    + r'[A-Za-z가-힣][0-9A-Za-z가-힣]*(?<![고며서면게니])\s+)?'
)  # 이음 꼴로 끝나는 낱말('졸업하고')은 사이 사건이라 받지 않음
_WHEN = r'(?:(?:(?:1[0-2]|[1-9])월|[12]학기)(?:에)?\s*)?'  # '2024년 3월에 입학', '2024학년도 1학기에 입학'
_BEFORE = {
    'admission_year': re.compile(
        r'(?:입학(?:\s*(?:연도|년도))?|(?<![0-9])(?<![0-9]\s)학번)' + _FOCUS + r'(?:\s*(?:는|은|이|가|[:：=]))?\s*$'
    ),
    'curriculum_year': re.compile(
        r'(?:교육과정(?:\s*(?:적용\s*)?(?:연도|년도|기준))?|적용\s*(?:교육과정|연도|년도))'
        + _FOCUS
        + r'(?:\s*(?:는|은|이|가|[:：=]))?\s*$'
    ),
}
_AFTER = {
    # '2014년에 컴공 신입학'처럼 연도 뒤 낱말 하나(학과 이름 등)를 사이에 둔 '신입학'도 입학연도.
    # '신입학'만 받는다(편입학·재입학은 '신입학'이 아님 — 그 학생의 입학연도로 적용 교육과정을 정하지 않는 유형).
    'admission_year': re.compile(
        r'^\s*(?:학번|(?:에\s*)?'
        + _WHEN
        + _MID
        + _MID
        + _ADVERBIAL
        + r'(?:입학(?!\s*(?:연도|년도))|들어(?:왔|온|와|갔|간)|신입생)'
        r'|(?:에\s*)?(?:[0-9A-Za-z가-힣]+\s+)?' + _ADVERBIAL + r'신입학)'
    ),
    'curriculum_year': re.compile(r'^\s*(?:의\s*)?교육과정'),
}
_OPEN_END = re.compile(r'^\s*(?:이전|이후|이상|이하|미만|초과|부터|까지)')


def bounds(value):
    """연도 값 → (시작, 끝). 정수는 그 해 하나, 정수 둘의 목록은 구간. 연도가 아니면 None."""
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
    """그 연도가 어느 축(입학연도·교육과정 적용연도)인지가 같은 말 안에 적힌 구절마다 (구절, [적힌 연도…]). '2024년에 컴공으로 처음 입학'은 입학연도."""
    for m in _SPAN.finditer(text):
        before, after = text[: m.start()], text[m.end() :]
        prefix, suffix = _BEFORE[axis].search(before), _AFTER[axis].match(after)
        other_suffix = any(rule.match(after) for key, rule in _AFTER.items() if key != axis)
        if suffix or (prefix and not other_suffix):
            start = prefix.start() if prefix and not suffix else m.start()
            end = m.end() + suffix.end() if suffix else m.end()
            if not m.group('end') and _OPEN_END.match(text[end:]):
                continue
            tokens = [x.lstrip("’'") for x in m.group('start', 'end') if x]
            yield text[start:end].strip(), tokens


def overlap(left, right):
    """두 구간이 겹치는 구간. 겹치지 않으면 None."""
    start, end = max(left[0], right[0]), min(left[1], right[1])
    return (start, end) if start <= end else None


def uncovered(span, coverage):
    """구간 span에서 coverage의 어느 구간에도 들지 않는 부분들."""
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
    """모델에 보일 꼴: 한 해면 그 수, 아니면 [시작, 끝]."""
    return span[0] if span[0] == span[1] else list(span)
