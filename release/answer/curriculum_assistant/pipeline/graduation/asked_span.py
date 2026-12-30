"""학생이 말한 때를 정규 학기로 읽는다 — '4학년 2학기에', '두 학기 안에', '내년에', '1년 휴학하면'.

terms는 어디서나 question_focus._terms가 낸 묶음이다:
(마지막 정규 학기, 그다음 정규 학기, 지금 듣는 중인가, 마지막이 (몇 번째, 'N학년 M학기'), 다음이 (몇 번째, …)).
정규 학기는 (연도, 1|2)로 적고, 견줄 때는 연도 × 2 + 학기인 번호로 바꾼다."""

import re

GRADUATE = r'졸업(?!\s*논문)'
_ALREADY = r'(?!\s*(?:다녔|들었|했|마쳤|끝났|끝냈|이수했|다니고|듣고|마치고|끝내고))'  # '2학년까지 끝냈는데'는 졸업할 때가 아니라 이미 지난 때

# 졸업할 때를 말하는 꼴 — 몇 학기 안에, 4학년 2학기에, 내년 2학기에, 다다음 학기에, 더 다녀야 하는지
ASKS_FINISH = re.compile(
    (
        r'(?:한|두|세|네)\s*학기.{0,14}G|[1-8]\s*학기\s*(?:안|만|더|동안|이면|남|에|까지P|끝(?!났|냈)|마치).{0,12}G|(?:[1-4]|일|한|두|삼|사)\s*년\s*(?:안|만|더|동안|이면|남).{0,12}G'
        r'|[1-4]\s*학년\s*(?:때|안|까지P|끝(?!났|냈)|마치).{0,6}G|(?:다다음|다음|담|이번|요번)\s*(?:[12]\s*)?학기.{0,10}G|G.{0,10}(?:다다음|다음|담|이번|요번|한|두|세)\s*(?:[12]\s*)?학기'
        r'|(?:올해|내년).{0,10}G|G.{0,6}(?:올해|내년)|20\d\d\s*년도?\s*(?:[12]\s*학기|\d{1,2}\s*월|에|까지|안).{0,10}G|몇\s*학기.{0,10}G|G.{0,10}몇\s*학기'
        r'|(?:매|각|남은)\s*학기\S{0,2}\s*(?:평균\s*)?(?:몇|얼마).{0,14}G|학기\s*(?:당|마다)\s*(?:평균\s*)?(?:몇|얼마).{0,14}G|G.{0,14}(?:(?:매|각|남은)\s*학기\S{0,2}|학기\s*(?:당|마다))\s*(?:평균\s*)?(?:몇|얼마)|조기\s*G|칼\s*졸|제때.{0,6}G|언제.{0,8}G|G.{0,8}언제|더\s*(?:안\s*)?다(?:닐|녀야|니지|녀도)'
    )
    .replace('까지P', '까지' + _ALREADY)
    .replace('G', GRADUATE)
)
SAYS_SPAN = re.compile(
    r'학기\s*(?:에|마다|당)\s*(?:\d{1,2}|몇)\s*학점|(?:한|두|세|네|[1-6])\s*학기\s*(?:안|만|더|동안|이면|면|남)|(?:다다음|다음|담|이번|요번)\s*(?:[12]\s*)?학기|내년|올해|(?:[1-4]|일|한|두|삼|사)\s*년\s*(?:안|만|더|동안|이면|남)'
)
# '한 학기에 18학점씩' — 여기의 한 학기는 기간이 아니다
PER_TERM = re.compile(
    r'(?:한|매|각|남은)?\s*학기\s*(?:에|마다|당)?\s*(?:평균\s*|대략\s*|최소\s*)?(?:몇\s*(?:학점|과목)|얼마(?=\s*씩)|\d{1,2}\s*학점\s*씩)'
)
SPLITS = re.compile(r'((?:[1-8]|한|두|세|네)\s*)(?:개\s*)?학기\s*(?:에|로|동안)?\s*(?:걸쳐\S*\s*)?(?=나눠|나누)')


def per_term_asks(pattern, question):
    """'한 학기에 몇 학점씩'처럼 학기마다의 양을 말한 부분에 그 말이 있는가."""
    said = PER_TERM.search(question)
    return bool(said and re.search(pattern, said[0]))


# '두 학기 안에', '4학년 2학기에'
def terms_until(text, terms):
    """물은 때 → (지금 듣는 학기를 말했는가, 다음 정규 학기부터 그때까지의 정규 학기들, 때를 말했는가).
    때를 말하지 않았으면 다음 학기 하나, 이미 지난 때이거나 몇 년도인지 정할 수 없으면 학기들은 None."""
    last, following, taking, last_nth, next_nth = terms
    last_no, next_no = (year * 2 + term for year, term in (last, following))
    text = PER_TERM.sub(' ', text)
    ends = []
    # 읽은 말은 지운다 — '4학년 2학기만'의 '2학기만'을 두 학기로 다시 읽지 않게
    for pattern, end_of in _end_readers(last, following, taking, last_nth, next_nth):
        ends += [end_of(m) for m in re.finditer(pattern, text)]
        text = re.sub(pattern, ' ', text)
    this_term = bool(taking and (last_no in ends or re.search(r'더\s*(?:안\s*)?다(?:닐|녀야|니지|녀도)', text)))
    said = bool(ends) or this_term
    if None in ends:
        return this_term, None, said
    end = max(ends or [next_no])
    if end < last_no or (end == last_no and not taking) or end - next_no >= 8:
        return this_term, None, said
    span = [following]
    while len(span) < end - next_no + 1:
        year, term = span[-1]
        span.append((year, 2) if term == 1 else (year + 1, 1))
    return this_term, span, said


def _end_readers(last, following, taking, last_nth, next_nth):
    """[(때를 말하는 꼴, 그 말 → 끝나는 정규 학기의 번호)]. 앞의 것부터 읽는다."""
    last_no, next_no = (year * 2 + term for year, term in (last, following))

    def nth(k):
        """입학부터 k번째 정규 학기. 입학 첫 학기부터 있는 성적표가 아니면 정할 수 없다."""
        if next_nth:
            return next_no + k - next_nth[0]
        return last_no + k - last_nth[0] if last_nth else None

    def near(term, or_now):
        """'이번 학기', '2학기에' — 지금 듣는 학기이거나 가장 가까운 앞의 학기."""
        if or_now and taking and term in (None, last[1]):
            return last_no
        return next_no if term in (None, following[1]) else next_no + 1

    def level(m):
        return nth((int(m[1]) - 1) * 2 + int(m[2] or 2))

    def since_entry(m):
        """'3년 만에'·'6학기 만에'·'4년 안에'·'칼졸업'은 입학부터 센다."""
        return nth(8 if m[1] else int(m[2] or 6))

    def year(m):
        base = (last[0] + (m[1] == '내년')) if m[1] in ('내년', '올해') else int(m[1][:4])
        if m[2]:
            return base * 2 + int(m[2])
        if not m[3]:
            return base * 2 + 2
        month = int(m[3])  # 2월 졸업은 앞 해 2학기, 8월 졸업은 그해 1학기까지
        return base * 2 + (0 if month <= 3 else 1 if month <= 9 else 2)

    def coming(m):
        if m[1] == '다다음':
            return next_no + 1
        return near(int(m[2]) if m[2] else None, m[1] in ('이번', '요번'))

    def terms_long(m):
        return next_no - 1 + ({'한': 1, '두': 2, '세': 3, '네': 4}.get(m[1]) or int(m[2]))

    def years_long(m):
        return next_no - 1 + (2 if m[1] in ('1', '일', '한') else 4)

    def term_only(m):
        return near(int(m[1]), True)

    return (
        (
            r'([1-4])\s*학년\s*(?:([12])\s*학기\s*)?(?:때|에|안|만|이면|까지%s|끝(?!났|냈)|마치)' % _ALREADY,
            level,
        ),
        (
            r'(?:3|삼)\s*년\s*(?:안|만|이면)|((?:4|사)\s*년\s*(?:안|만|이면)|칼\s*졸|제때)|([5-8])\s*학기\s*(?:안|만|이면)',
            since_entry,
        ),
        (
            r'(내년|올해|20\d\d\s*년도?(?=\s*(?:[12]\s*학기|\d{1,2}\s*월|에|까지|안)))\s*(?:([12])\s*학기|(\d{1,2})\s*월)?',
            year,
        ),
        (r'(다다음|다음|담|이번|요번)\s*(?:([12])\s*)?학기', coming),
        (r'(한|두|세|네)\s*학기|([1-6])\s*학기\s*(?:안|만|더|동안|이면|남)', terms_long),
        (r'(1|일|한|2|두)\s*년\s*(?:안|만|더|동안|이면|남)', years_long),
        (r'([12])\s*학기\s*(?:때|에|까지%s|끝(?!났|냈)|마치)' % _ALREADY, term_only),
    )


# '1년 휴학하면'
_LEAVES = re.compile(r'휴학|쉬[면고려]|쉴|군대|입대')
# 지난 휴학('휴학하고 복학했는데')은 앞으로 쉬는 것이 아니다
_LEFT_BEFORE = re.compile(
    r'휴학(?:을|를)?\s*(?:했(?!으면|다면|다\s*치)|하고\s*(?:복학|왔|돌아|이번)|갔다|다녀|끝)|쉬었(?!으면|다면)|쉬고\s*(?:복학|왔|돌아)|쉰\s|복학(?:했|한|생)'
)
# '2학기 휴학'은 언제인지일 수 있어 '동안·만'이 있을 때만 기간으로 읽는다
_LEAVE_LENGTH = re.compile(
    r'(?:(\d|일|한|이|두|삼|세)\s*년\s*(반)?|(반)\s*년|(6|육)\s*개월|(한|두|세|네)\s*학기|([1-6])\s*학기(?=\s*(?:만|동안|정도|쯤)))\s*(?:만|정도|동안|쯤|을|를|더)?\s*(?:군\s*)?(?:휴학|쉬[면고려]|쉴)|휴학(?:을|를)?\s*(?:(\d|일|한|이|두|삼|세)\s*년\s*(반)?|(한|두|세|네|[1-6])\s*학기)'
)
_LEAVE_TERM = re.compile(
    r'(?:(다음|담|이번|요번)\s*(?:([12])\s*)?학기|(?:([1-4])\s*학년\s*)?([12])\s*학기)\s*(?:에|를|을|는|만)?\s*(?:휴학|쉬[면고려]|쉴)'
)
_NUMBERS = {'일': 1, '한': 1, '이': 2, '두': 2, '삼': 3, '세': 3, '네': 4}


def leave(question, terms):
    """'1년 휴학하면' → (앞으로 쉬는 정규 학기 수, 그 말을 뺀 질문). 쉬는 말은 있는데 몇 학기인지 정할 수 없으면 수가 None."""
    if not _LEAVES.search(question):
        return 0, question
    if _LEFT_BEFORE.search(question):
        return 0, re.sub(
            r'(?:\d|일|한|이|두|삼|세|반)\s*(?:년(?:\s*반)?|학기)\s*(?:만|정도|동안|쯤)?\s*(?=휴학|쉬)', ' ', question
        )
    long = _LEAVE_LENGTH.search(question)
    if long:
        return _leave_length(long), _without_leave(question, long)
    at = _LEAVE_TERM.search(question)
    if at and _is_next_leave(at, terms):
        return 1, _without_leave(question, at)
    return None, question


def _leave_length(m):
    def number(word):
        return _NUMBERS.get(word) or int(word)

    years, half = m[1] or m[7], m[2] or m[8]
    if years:
        return number(years) * 2 + bool(half)
    if m[3] or m[4]:  # 반 년, 6개월
        return 1
    return number(m[5] or m[6] or m[9])


def _is_next_leave(m, terms):
    """쉬겠다는 학기가 바로 다음 정규 학기인가. 그 뒤의 학기면 앞의 학기에 무엇을 듣는지에 달려 정할 수 없다."""
    following, taking = terms[1][1], terms[2]
    label = terms[4][1] if terms[4] else ''
    term, year = m[2] or m[4], m[3]
    if m[1] in ('이번', '요번'):
        return not taking
    return (not term or int(term) == following) and (not year or str(label).startswith(year))


def _without_leave(question, m):
    return question[: m.start()] + ' 휴학' + question[m.end() :]
