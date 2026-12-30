"""앞으로 언제 졸업 요건을 모두 채울 수 있는지 — '한 학기만 더 다니고 졸업 가능해?', '언제쯤 졸업해?', '1년 휴학하면?'.

부족한 요건이 있다는 것만으로는 물은 답이 되지 않는다. 더 들어야 하는 최소 학점과 남은 전공필수가 열리는 학기로,
물은 때까지 채울 수 있는지(또는 몇 학기가 걸리는지)를 정한다. 한 학기 수강학점의 상한은 자료에 없으므로
배분표(원문 16쪽)에서 가장 많은 학기보다 많이 들어야 하면 채울 수 있다고 하지 않는다."""

import re
from dataclasses import dataclass

from ..understanding import said_credits
from . import combined_sums, judging, per_term, question_focus, term_plan
from .asked_span import (
    ASKS_FINISH,
    GRADUATE,
    PER_TERM,
    SAYS_SPAN,
    SPLITS,
    leave,
    per_term_asks,
    terms_until,
)
from .course_status import (
    IF_EXCESS_KEY,
    LEAST_KEY,
    entry_year,
    is_judged,
    is_passed,
    least_left,
    opens,
    required_majors,
    requirement_rows,
)
from .open_terms import NEXT_WHAT, offered_next

FINISH_KEY = '앞으로 졸업 요건을 모두 채우는 데 필요한 것'
NOTE_LEFT = (
    ' 이번 질문은 그때 남는 학점을 묻는다. "%s"의 첫 줄에 그 답이 있다 — 남는 학점으로 답을 시작하고 모자란 요건을 구분별로 쓴다.'
    % FINISH_KEY
)
NOTE_FINISH = (
    ' 이번 질문은 그때까지 졸업 요건을 채울 수 있는지나 얼마나 걸리는지를 묻는다. "%s"의 첫 줄이 그 답이다 — 그 결론으로 답을 시작하고 필요한 과목·학점을 쓴다. 지금 모자란 요건은 앞으로 이수할 것이지 안 된다는 이유가 아니다. '
    '"졸업할 수 있다"고 단정하지 말고 "확인한 요건을 채울 수 있다"고 쓰며, 확인하지 못한 요건이 있다는 것은 한 문장으로만 쓴다.'
    % FINISH_KEY
)
_ALL_PASSED = '지금 듣는 과목을 모두 통과하'  # 뒤에 '면'이나 '고'를 붙여 쓴다
_CAP_UNKNOWN = '한 학기 수강학점 상한은 원문·담당자 답변에 없음'


@dataclass
class _Rest:
    """졸업까지 남은 것. 지금 듣는 과목이 있으면 그것을 모두 통과한 뒤의 것이다."""

    base: dict  # 그때의 판정 결과
    taking: bool  # 지금 듣는 과목까지 통과한 값인가
    need: object  # 더 들어야 하는 최소 학점(계산하지 못했으면 None)
    required: list  # 아직 이수하지 않은 전공필수
    names: str  # 그 이름들


@dataclass
class _Span:
    """물은 때."""

    this_term: bool  # 지금 듣는 학기가 끝나는 때를 말했는가
    terms: list  # 다음 정규 학기부터 물은 때까지의 정규 학기들
    known: bool  # 물은 때를 정규 학기로 정했는가(이미 지난 때, 몇 년도인지 모르는 학년이면 거짓)
    said: bool  # 때를 말했는가
    lead: str  # 때를 4학년 2학기로 가정했으면 그 말


def until_graduation(kg, user, result, courses, after, sel=None, prev=''):
    """물은 때에 맞춘다: '이번 학기 끝나면 졸업돼?'는 지금 듣는 과목을 모두 통과한 값으로, '두 학기 안에'·'4학년 2학기에'는 그때까지의 학기들에 열리는지로."""
    question, full = user.get('질문') or '', user.get('질문 풀이') or ''
    early = bool(re.search(r'조기\s*졸업', '%s %s' % (question, full)))
    # '한 학기에 18학점씩 들으면 몇 학기 걸려?'
    pace = re.search(r'(\d{1,2})\s*학점\s*씩', question) if re.search(r'몇\s*학기', question) else None
    asks = _asks_finish(question, full, sel) or bool(pace)
    asks_kind = not (early or asks) and _asks_kind_per_term(question)
    if (
        not is_judged(result)
        or not (early or asks or asks_kind)
        or re.search(r'통과|패스|붙|다\s*따', question)  # 통과했을 때의 값은 따로 있다
    ):
        return {}
    if pace and '졸업' not in question:
        kinds = _paced_kinds(question, str(prev or ''))
        if len(kinds) == 1:  # 둘 이상이면 졸업 요건 전체로 답한다
            return per_term.terms_at_pace(result, after, kinds, int(pace[1]))
    terms = question_focus._terms(courses, entry_year(result))
    if not terms:
        return {}
    # '이번 학기 끝나면 졸업학점 몇 퍼센트야?'는 비율(ratios)이 답한다
    if combined_sums._SHARE.search(question) and not re.search(r'학기\s*(?:당|마다|에)\s*몇\s*학점', question):
        return {}
    by_kind = per_term.credits_per_term(kg, user, result, after, question, terms)
    if by_kind or asks_kind:
        return by_kind
    question = SPLITS.sub(r'\1학기 동안 ', question)
    away, question = leave(question, terms)
    if away:
        terms = _after_leave(terms, away)
    cell = _finish_cell(kg, question, full, prev, result, courses, after, terms)
    return {FINISH_KEY: _with_frame(cell, question, early, away, terms[1])}


# 맡는 질문인가
def _asks_finish(question, full, sel):
    """졸업할 때나 졸업까지 학기마다 들을 양을 물었는가."""
    if ASKS_FINISH.search(question):
        return True
    # '한 학기 만에는 안 돼?' — 졸업은 앞 질문에만 있어 풀이나 고른 항목으로 안다
    about_graduation = ASKS_FINISH.search(full) or (
        'G.GRAD_ALL' in ((sel or {}).get('nodes') or []) and re.search(GRADUATE, full)
    )
    if (
        (SAYS_SPAN.search(question) or per_term_asks(r'몇\s*과목', question))
        and not NEXT_WHAT.search(question)
        and about_graduation
    ):
        return True
    # '4학기 안에 다 들으려면 한 학기에 몇 학점씩?'
    if (
        SAYS_SPAN.search(PER_TERM.sub(' ', question))
        and per_term_asks(r'몇\s*(?:학점|과목)|얼마', question)
        and _SAYS_THE_REST.search(question)
    ):
        return True
    # '남은 학점 2학기에 나눠 들으면 한 학기에 몇 학점씩이야?'
    return bool(SPLITS.search(question) and re.search(r'남은|남았|부족|모자|졸업', question))


_SAYS_THE_REST = re.compile(r'(?:다|모두|전부|마저)\s*(?:들|채|끝|이수|마치)\S*려|남은|남았|부족|모자|나머지')


def _asks_kind_per_term(question):
    """'전공 다 채우려면 한 학기에 몇 학점씩 들어야 해?'"""
    return (
        bool(combined_sums._kinds(SPLITS.sub(' ', question)))
        and per_term_asks(r'몇\s*(?:학점|과목)', question)
        and bool(_SAYS_THE_REST.search(question))
    )


def _paced_kinds(question, before):
    """'9학점씩'이 어느 구분인지. 이번 질문이나, 구분의 남은 학점을 물은 바로 앞 질문의 말로만 정한다(질문 풀이에는 묻지 않은 구분도 적힌다)."""
    kinds = combined_sums._kinds(question)
    if kinds:
        return kinds
    asked_left = r'(?:몇\s*학점|얼마)\S*\s*(?:더\s*)?(?:남|부족|모자|들어야|채워야|이수해야|필요)'
    if '졸업' not in before and re.search(asked_left, before) and not re.search(combined_sums._IF, before):
        return combined_sums._kinds(before)
    return []


def _after_leave(terms, away):
    """휴학한 정규 학기만큼 다음 정규 학기를 뒤로 미룬 묶음."""
    last, (year, term), *rest = terms
    shifted = term - 1 + away
    return (last, (year + shifted // 2, shifted % 2 + 1), *rest)


# 값
def _finish_cell(kg, question, full, prev, result, courses, after, terms):
    """졸업까지의 칸: 물은 때까지 채울 수 있는지, 최소 학점, 남은 전공필수가 열리는지, 걸리는 학기, 모자란 요건."""
    following = terms[1]
    rest = _rest(kg, result, courses, after)
    span = _asked_span(question, full, terms)
    asks_when = bool(re.search(r'언제|몇\s*학기', question)) and not span.said
    shut = [c['name'] for c in rest.required if all(opens(c, term) is False for _year, term in span.terms)]

    cell = {}
    if least_left(result) is not None:
        then = least_left(rest.base) if after else None
        cell['모든 요건을 채우려면 더 들어야 하는 최소 학점'] = '%s학점%s' % (
            least_left(result),
            '(지금 듣는 과목을 모두 통과하면 그 뒤에 %s학점)' % then if then is not None else '',
        )
    offered_title = '%s아직 이수하지 않은 전공필수가 그다음 정규 학기(%d-%d학기)에 열리는지' % (
        '지금 듣는 과목을 빼고 ' if after else '',
        *following,
    )
    cell[offered_title] = {c['name']: offered_next(c, following) for c in rest.required} or (
        '없음 — 남은 전공필수 없음'
    )

    title = span.lead + _span_words(span.terms, following) + ' 확인한 졸업 요건을 모두 채울 수 있는지'
    verdict = _verdict(kg, question, rest, span, asks_when, shut)
    if verdict:
        cell = {title: verdict, **cell}
    if after and span.this_term:
        still = _still_needed(rest)
        cell = {
            '이번 학기(%d-%d학기)에 듣는 과목을 모두 통과하면 확인한 졸업 요건이 모두 채워지는지'
            % terms[0]: (
                '안 채워짐 — 그 뒤에도 더 필요한 것: ' + ', '.join(still)
                if still
                else '모두 통과하면 채워짐 — 이번 학기로 확인한 요건이 모두 채워지고 한 학기를 더 다니지 않아도 됨(통과하지 못하는 과목이 있으면 달라짐. 졸업인증·평점처럼 확인하지 못한 요건은 따로 있음)'
            ),
            **cell,
        }
        if not still:
            del cell[title]
    if len(span.terms) > 1 and not shut and span.known and rest.required:
        # 여러 학기면 전공필수는 그 안에 모두 열린다(이름은 첫 줄에 있다)
        cell = {name: value for name, value in cell.items() if '열리는지' not in name}
    cell = _with_duration(cell, question, prev, rest, terms, asks_when)
    cell['지금 듣는 과목을 모두 통과한 뒤에도 모자란 요건' if after else '모자란 요건'] = _lacking(rest.base) or '없음'
    cell['최소 재학 학기'] = '원문·담당자 답변에 없음'
    return cell


def _rest(kg, result, courses, after):
    base, taken = after[:2] if after else (result, courses)
    required = [c for c in required_majors(kg) if not is_passed(kg, c, taken)]
    return _Rest(
        base=base,
        taking=bool(after),
        need=least_left(base),
        required=required,
        names=', '.join(dict.fromkeys(c['name'] for c in required)),
    )


def _asked_span(question, full, terms):
    """물은 때. 이번 질문이 말하지 않았으면 질문 풀이로, 학기마다의 양만 물었으면 4학년 2학기까지로 본다."""
    this_term, span, said = terms_until(question, terms)
    if not said and not ASKS_FINISH.search(question):
        # '(4학년 2학기에 졸업? →) 그럼 학기마다 몇 학점씩?'
        this_term, span, said = terms_until(full, terms)
    lead = ''
    if not said and per_term_asks(r'몇\s*(?:학점|과목)', question):
        until_last = terms_until('4학년 2학기에', terms)
        if until_last[1]:
            this_term, span, said = until_last
            lead = '4학년 2학기까지 쉬지 않고 다닌다면 '
    return _Span(this_term, span or [terms[1]], span is not None, said, lead)


def _span_words(span, following):
    if len(span) == 1:
        return '다음 정규 학기(%d-%d학기) 하나로' % following
    return '다음 정규 학기부터 %d개 학기(%s) 안에' % (
        len(span),
        (
            ', '.join('%d-%d학기' % term for term in span)
            if len(span) < 4
            else '%d-%d학기부터 %d-%d학기까지' % (*span[0], *span[-1])
        ),
    )


def _verdict(kg, question, rest, span, asks_when, shut):
    """물은 때까지 요건을 모두 채울 수 있는가. 때를 정하지 못했거나 언제인지를 물었으면 None."""
    if rest.need is not None and not rest.need and not rest.required:
        if rest.taking:
            return _ALL_PASSED + '면 확인한 요건이 모두 채워짐 — 그 뒤에 더 들을 과목 없음'
        return '이미 모두 채움 — 더 들을 과목 없음'
    if not span.known or asks_when:
        return None
    many_terms = len(span.terms) > 1
    if shut:
        return '안 됨 — 전공필수 %s이(가) 그 %s에 열리지 않음' % (
            ', '.join(shut),
            '학기들' if many_terms else '학기',
        )
    if rest.need is None:
        return None
    average = float(rest.need) / len(span.terms)
    average_said = judging._num(round(average, 1))
    task = '%s그 %s에 %s' % (
        _ALL_PASSED + '고 ' if rest.taking else '',
        '학기들' if many_terms else '학기',
        _to_take(rest, len(span.terms)),
    )
    credits = term_plan.plan(kg)
    top = term_plan.plan_top(kg)
    if top and average > top:
        if many_terms and per_term_asks(r'몇\s*학점', question):  # 물은 값(평균)부터
            return (
                '학기마다 평균 %s학점씩 이수하면 채워짐 — %s 모두 이수해야 함. 다만 학기별 배분표(16쪽)에서 가장 많은 학기의 %s학점보다 많아 그만큼 들을 수 있는지는 정해지지 않음(%s)'
                % (average_said, task, judging._num(top), _CAP_UNKNOWN)
            )
        return '원문만으로는 정해지지 않음 — %s 모두 이수해야 하는데, 학기별 배분표(16쪽)에서 가장 많은 학기의 %s학점보다 많음. 그만큼 들을 수 있는지, 곧 %s' % (
            task,
            judging._num(top),
            _CAP_UNKNOWN,
        )
    if credits and average > min(credits):
        return '%s학점을 한 학기에 신청할 수 있으면 채울 수 있음 — %s 모두 이수하면 확인한 요건이 모두 채워짐. 다만 %s이라, 한 학기에 그만큼 신청할 수 있는지는 확정할 수 없음' % (
            average_said,
            task,
            _CAP_UNKNOWN.replace('없음', '없는 값'),
        )
    return '채울 수 있음 — %s 모두 이수하면 확인한 요건이 모두 채워짐. %s' % (task, _CAP_UNKNOWN)


def _to_take(rest, term_count):
    """그때까지 들어야 하는 것 — 최소 학점과 전공필수의 이름."""
    if not rest.need:
        return '전공필수 %s(0학점)을(를)' % rest.names
    return '모자란 요건에 맞는 과목을 최소 %s학점%s%s' % (
        rest.need,
        '(전공필수 %s 포함)' % rest.names if rest.names else '',
        (
            ', 곧 학기마다 평균 %s학점을' % judging._num(round(float(rest.need) / term_count, 1))
            if term_count > 1
            else ''
        ),
    )


def _still_needed(rest):
    """지금 듣는 과목을 모두 통과해도 더 필요한 것."""
    still = []
    if rest.need:
        if_excess = (rest.base.get(LEAST_KEY) or {}).get(IF_EXCESS_KEY)
        still.append(
            '최소 %s학점%s'
            % (
                rest.need,
                (
                    '(기준을 넘긴 교양·전공 학점이 졸업 잔여학점에 들어간다면 %s학점 — 들어가는지는 원문이 정하지 않음)'
                    % if_excess
                    if if_excess not in (None, rest.need)
                    else ''
                ),
            )
        )
    if rest.names:
        still.append('전공필수 ' + rest.names)
    return still


def _lacking(result):
    """모자란 요건마다 얼마나 모자란지·무엇이 빠졌는지."""
    rows, lacking = {r['요건']: r for r in requirement_rows(result)}, []
    for name in question_focus._open(result)['모자란 요건']:
        row = rows.get(name) or {}
        missing = row.get('빠진 과목') or row.get('빠진 영역')
        if missing:
            lacking.append(name + '(%s 빠짐)' % ', '.join(missing))
        elif row.get('부족'):
            lacking.append(name + '(%s학점 부족)' % judging._num(row['부족']))
        else:
            lacking.append(name)
    return lacking


# '언제쯤 졸업할 수 있어?' '9학점씩 들으면 몇 학기 걸려?'
def _with_duration(cell, question, prev, rest, terms, asks_when):
    """모자란 학점을 학기로 나누어 몇 학기가 걸리는지를 더한다. 언제인지를 물었거나 한 학기 학점을 말했으면 맨 앞에."""
    pace = _said_pace(question, str(prev or ''))
    if (
        rest.need is None
        or not (rest.need or rest.required)
        or not (asks_when or pace is not None or re.search(r'언제|몇\s*학기', question))
    ):
        return cell
    line = _duration_line(rest, terms[1], [pace] if pace else [12, 15, 18])
    cell = {**line, **cell} if asks_when or pace is not None else {**cell, **line}
    if terms[4]:
        cell['쉬지 않고 다니면 4학년 2학기가 되는 때'] = _term_after(terms[1], 9 - terms[4][0])
    return cell


def _said_pace(question, before):
    """한 학기에 듣겠다는 학점 — '(한 학기에 9학점씩 들으면 몇 학기 걸려?) 졸업까지는 몇 학기 걸려?'는 앞 질문의 것. 말하지 않았으면 None."""
    pattern = r'(\d{1,2})\s*학점\s*씩'
    said = re.search(pattern, question)
    if not said and said_credits.PACE_ASK.search(question) and re.search(r'몇\s*학기|언제', before):
        said = re.search(pattern, before)
    return int(said[1]) if said else None


def _term_after(following, count):
    """다음 정규 학기를 1번째로 셀 때 count번째 정규 학기."""
    year, term = following[0], following[1] + count - 1
    return '%d-%d학기' % (year + (term - 1) // 2, (term - 1) % 2 + 1)


def _duration_line(rest, following, rates):
    """남은 최소 학점을 한 학기 학점으로 나눈 학기 수. 전공필수가 늦게 열리면 그 학기까지로 늘린다."""
    waits = {
        c['name']: next((k for k in range(1, 5) if opens(c, (following[1] + k) % 2 + 1)), 0) for c in rest.required
    }
    slowest = max(waits.values(), default=0)
    late = [name for name, wait in waits.items() if wait == slowest and wait > 1]

    def by_credit(rate):
        return int(-(-float(rest.need) // rate))

    def why(rate):
        if late and slowest > by_credit(rate):
            return ' — 전공필수 %s이(가) 열리는 학기까지' % ', '.join(late)
        return ''

    title = '%s최소 %s학점%s을 더 이수해야 하는데, 학기로 나누면(그다음 정규 학기부터)' % (
        '지금 듣는 과목을 모두 통과한 뒤 ' if rest.taking else '',
        rest.need,
        '' if rest.need else '과 전공필수 %s(0학점)' % rest.names,
    )
    if not rest.need:
        count = slowest or 1
        return {title: '%d학기(%s까지)%s' % (count, _term_after(following, count), why(12))}
    counts = [(rate, max(by_credit(rate), slowest)) for rate in rates]
    return {
        title: ', '.join(
            '한 학기에 %d학점씩이면 %d학기(%s까지)%s' % (rate, count, _term_after(following, count), why(rate))
            for rate, count in counts
        )
    }


# 물은 꼴에 맞추기
def _with_frame(cell, question, early, away, following):
    """조기졸업·휴학을 말했으면 그 줄을 넣고, 과목 수를 물었으면 평균 학점에 과목 수를 붙인다. 첫 줄은 답이라 앞에 그대로 둔다."""
    if early:
        cell = {
            '조기졸업': '조기졸업의 조건·신청을 정한 규정은 원문·담당자 답변에 없음 — 아래는 확인한 졸업 요건을 채우는 데 필요한 것',
            **cell,
        }
    if away is None:
        cell = _insert_second(
            cell, '휴학', '몇 학기를 쉬는지 정해지지 않아 쉬지 않고 다닐 때로 센 값. 쉬는 정규 학기만큼 졸업이 늦어짐'
        )
    elif away:
        cell = {
            title.replace('그다음 정규 학기', '복학하는 정규 학기').replace(
                '다음 정규 학기', '복학하는 정규 학기'
            ): value
            for title, value in cell.items()
        }
        cell = _insert_second(
            cell,
            '휴학',
            '정규 학기 %d개를 쉬고 %d-%d학기에 복학한다고 보고 센 값. 쉬지 않으면 그만큼 빠름' % (away, *following),
        )
    if per_term_asks(r'몇\s*과목', question):
        cell = {title: _with_course_count(value) for title, value in cell.items()}
    return cell


def _insert_second(cell, title, value):
    rows = list(cell.items())
    return dict(rows[:1] + [(title, value)] + rows[1:])


def _with_course_count(value):
    if not isinstance(value, str):
        return value
    return re.sub(
        r'(학기마다 평균 )(\d+(?:\.\d+)?)(학점)',
        lambda m: '%s%s%s(3학점짜리 과목으로 %d과목쯤)' % (m[1], m[2], m[3], -(-float(m[2]) // 3)),
        value,
    )
