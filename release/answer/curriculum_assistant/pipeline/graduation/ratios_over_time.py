"""기간마다 견준 비중 — '1학년 때랑 2학년 때 전공 비중 비교해줘', '학기별 전공 비중', '전공 비중 제일 높은 학기'.

기간을 읽어 [(이름, 과목이 드는지 보는 함수)]로 만들고, 기간마다 이수한 학점 가운데 물은 구분의 비율을 센다.
ratios가 불러 쓰고, 과목을 이수구분으로 거르고 학점을 더하는 함수도 함께 쓴다."""

import re

from . import combined_sums, course_filters, judging, requirement_values
from .course_status import TERM_ORDER, grade

_COMPARES = re.compile(
    r'비교|각각|차이|따로|(?:학년|학기)\s*(?:별|마다)|더\s*(?:높|많|크|큰|커|컸|낮|적)|(?:제일|가장|젤)|어느(?!\s*정도)|어떤|언제|변했|변화|바뀌|달라|늘었|줄었|늘어|줄어|보다|대비|에\s*비해'
)
_POINT = re.compile(
    r'(?:지난|저번|직전|이번|요번)\s*학기|재작년|작년|지난\s*해|올해|금년|20\d\d\s*(?:년도?|학년도)?(?:\s*-?\s*[12]\s*학기)?|[1-4]\s*학년\s*[12]\s*학기|(?<!\d)[1-4]\s*-\s*[12](?!\d)|(?<![\d,·~])[1-4]\s*학년(?!\s*(?:과목|전공|교양|편성|필수))'
)
_num = judging._num


# 과목 거르기
def _dated(row):
    return str(row.get('년도') or '').isdigit()


def _term_of(row):
    return int(row['년도']), str(row.get('학기'))


def _in_order(term):
    return term[0], TERM_ORDER.get(term[1], 9)


def kind_test(item):
    """요건 이름 → 과목이 그 구분에 드는지 보는 함수."""
    in_kind = requirement_values._area(item)
    return lambda c: in_kind(*judging._cat(c.get('이수구분')), judging._sub(c.get('이수구분')))


def credits_of(courses):
    return sum(c.get('학점') or 0 for c in courses)


def counted_if_passed(courses):
    """지금 듣는 과목을 모두 통과한다고 볼 때 학점으로 세는 과목."""
    return requirement_values.counted([c if grade(c) else {**c, '성적': 'P'} for c in courses])


# 기간 읽기
def until(question, courses, entry):
    """'2학년까지'·'지난 학기까지'·'작년까지' → (이름, 과목이 그때까지인지 보는 함수). 읽지 못하면 None."""
    said = re.search(
        r'((?:[1-4]\s*학년(?:\s*[12]\s*학기)?|(?:지난|저번|직전)\s*학기|(?:재)?작년|지난\s*해|올해|20\d\d\s*(?:년도?|학년도)?(?:\s*-?\s*[12]\s*학기?)?)\s*\S{0,2}?)\s*까지',
        question,
    )
    if not said:
        return None
    point = said[1].strip()
    when = course_filters._when(point + (' 때' if re.fullmatch(r'[1-4]\s*학년', point) else ''), courses, entry)
    if not when:
        return None
    terms = [_in_order(_term_of(c)) for c in courses if _dated(c) and when[1](c)]
    if not terms:
        return None
    last = max(terms)
    label = re.sub(r'\s*(?:때)?\s*=.*', '', when[0]).strip()
    return '%s까지' % label, lambda c: _dated(c) and _in_order(_term_of(c)) <= last


def compared_times(question, courses, entry):
    """견주거나 하나씩 물은 기간들 [(이름, 과목이 드는지 보는 함수)]. 견주는 말이 아니면 [], 견주는 말인데 읽지 못한 기간이 있으면 None."""
    question = combined_sums._PROFILE.sub(' ', question)
    dated = [c for c in courses if _dated(c)]
    regular = {_term_of(c) for c in dated if _term_of(c)[1] in ('1', '2')}
    levels = course_filters._levels(question)
    if not _COMPARES.search(question) or not regular:
        return []
    if levels:
        points = ['%d학년 때' % n for n in levels]
    elif re.search(r'학년\s*(?:별|마다)|(?:어느|어떤|몇)\s*학년|학년(?:이|은)?\s*언제', question):
        points = ['%d학년 때' % n for n in range(1, (len(regular) + 1) // 2 + 1)]
    elif re.search(r'학기\s*(?:별|마다)|(?:어느|어떤|무슨)\s*학기|학기(?:가|는)?\s*(?:언제|어디|뭐)', question):
        return _each_term(dated)
    else:
        said = (re.sub(r'\s+', ' ', m[0]).strip() for m in _POINT.finditer(question))
        points = list(dict.fromkeys(re.sub(r'^([1-4]) ?학년$', r'\1학년 때', point) for point in said))
    times = [course_filters._when(point, courses, entry) for point in points]
    if len(times) < 2:
        return []
    if not all(times) or len({time[0] for time in times}) < len(times):
        return None
    return [(time[0], time[1]) for time in times]


def _each_term(dated):
    """성적표에 있는 학기마다. 한 학기뿐이면 견줄 것이 없어 []."""
    terms = sorted({_term_of(c) for c in dated}, key=_in_order)
    taking = {_term_of(c) for c in dated if not grade(c)}

    def in_term(term):
        return lambda c: _dated(c) and _term_of(c) == term

    if len(terms) < 2:
        return []
    return [
        (
            '%d-%s%s%s'
            % (
                *term,
                '학기' if term[1] in ('1', '2') else ' 계절학기',
                '(지금 듣는 과목 포함)' if term in taking else '',
            ),
            in_term(term),
        )
        for term in terms
    ]


# 기간마다의 비중
def by_time(question, times, kinds, areas, inner, courses):
    """기간마다 물은 구분의 비율과, 구분이 하나면 가장 높은 때. inner는 '교양 중에'를 찾은 것(분모가 그 구분)."""
    whole_name, in_whole = '', None
    if inner:
        whole_name, item = combined_sums._kinds(inner[1])[0]
        in_whole = kind_test(item)
        rest = question[: inner.start()] + ' ' + question[inner.end() :]
        kinds = [kind for kind in combined_sums._kinds(rest) if kind[0] != whole_name]
    parts = [(name, kind_test(item)) for name, item in kinds] + list(areas)
    if not parts:
        return {}
    prefix = whole_name + ' ' if whole_name else ''
    lines, percents = [], []
    for label, in_time in times:
        chosen = [c for c in courses if in_time(c)]
        if '지금 듣는' not in label and any(not grade(c) for c in chosen):
            label += ' — 지금 듣는 과목 포함'
        chosen = [c for c in counted_if_passed(chosen) if not in_whole or in_whole(c)]
        whole = credits_of(chosen)
        if not whole:
            lines.append('%s: %s학점 없음' % (label, prefix))
            continue
        had = [(name, credits_of([c for c in chosen if in_part(c)])) for name, in_part in parts]
        percents.append((100 * had[0][1] / whole, re.split(r' = | — ', label)[0]))
        shares = ', '.join(
            '%s %s학점 = %s%%' % (name, _num(credits), _num(round(100 * credits / whole, 1))) for name, credits in had
        )
        lines.append('%s: %s%s학점 가운데 %s' % (label, prefix, _num(whole), shares))
    cell = {'기간마다': lines}
    if len(parts) == 1 and len(percents) > 1:
        cell['답'] = _highest(parts[0][0], percents)
    return {'기간마다 이수한 학점 가운데 차지하는 비율': cell}


def _highest(name, percents):
    """'전공 비중이 가장 높은 때: 2학년 때(60%), 그다음 1학년 때(45%), 차이 15%포인트'. percents는 [(비율, 기간)]."""

    def rounded(percent):
        return round(percent, 1)

    def times_at(percent):
        return '·'.join(label for value, label in percents if value == percent)

    percents = sorted(percents, key=lambda pair: -pair[0])
    (first, first_time), (second, second_time) = percents[:2]
    if first == second:
        return '%s 비중이 가장 높은 때: %s(모두 %s%%)' % (name, times_at(first), _num(rounded(first)))
    if len(percents) == 2:
        others = ', 그다음 %s(%s%%), 차이 %s%%포인트' % (
            second_time,
            _num(rounded(second)),
            _num(round(rounded(first) - rounded(second), 1)),
        )
    else:
        lowest = percents[-1][0]
        others = ', 가장 낮은 때: %s(%s%%)' % (times_at(lowest), _num(rounded(lowest)))
    return '%s 비중이 가장 높은 때: %s(%s%%)%s' % (name, first_time, _num(rounded(first)), others)
