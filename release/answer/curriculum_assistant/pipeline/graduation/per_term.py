"""남은 학점을 학기로 나눈 값 — '남은 전공 네 학기에 나눠 들으면 한 학기에 몇 학점씩이야?', '전공 한 학기에 9학점씩 들으면 몇 학기 걸려?'.

구분(전공·교양 등)을 말한 질문만 맡는다. 졸업 요건 전체를 물은 것은 finish_time이 답한다."""

import re

from . import combined_sums, judging
from .asked_span import PER_TERM, SPLITS, terms_until
from .course_status import least_left

SPREAD_KEY = '남은 학점을 학기로 나누면'


def terms_at_pace(result, after, kinds, per):
    """말한 구분의 모자란 학점을 한 학기 학점으로 나눈 학기 수 — '전공 한 학기에 9학점씩 들으면 몇 학기 걸려?'."""
    num = judging._num

    def text(res):
        needs = _needs(res, kinds)
        if not per or needs is None:
            return None
        return ', '.join(
            (
                '%s %s학점 ÷ %d = %s → %d학기'
                % (name, num(need), per, num(round(float(need) / per, 1)), -(-float(need) // per))
                if need
                else '%s은 이미 모두 채움' % name
            )
            for name, need in needs
        )

    now, then = text(result), text(after[0]) if after else None
    return {SPREAD_KEY: _now_and_then(now, then)} if now is not None else {}


def credits_per_term(kg, user, result, after, question, terms):
    """말한 구분의 모자란 학점을 학기 수로 나눈 학점 — '남은 전공 네 학기에 나눠 들으면 한 학기에 몇 학점씩이야?'. 몇 학기인지 말하지 않았으면 4학년 2학기까지."""
    kinds = combined_sums._kinds(SPLITS.sub(' ', question))
    rate = PER_TERM.search(question) or re.search(r'몇\s*(?:학점|과목)\s*씩|얼마\s*씩', question)
    if (
        not kinds
        or not rate
        or len(kinds) > 1
        and not combined_sums._apart(kinds)
        or re.search(r'조기\s*졸업|최대|상한|들었|이수했|들은|이수한|빼고|말고', question)
    ):
        return {}
    count, until = _term_count(question), ''
    if not count:
        _this_term, span, _said = terms_until('4학년 2학기에', terms)
        if not span:
            return {}
        count = len(span)
        until = '4학년 2학기까지 남은 정규 학기 %d개(%d-%d학기부터 %d-%d학기까지)로 ' % (count, *span[0], *span[-1])
    num = judging._num
    digits = 2 if count in (4, 8) else 1

    def average(credits):
        return num(round(float(credits) / count, digits))

    def one(name, need):
        if not need:
            return '%s은 이미 모두 채움' % name
        in_courses = '(3학점짜리로 %d과목쯤)' % -(-float(need) // (3 * count)) if '과목' in rate[0] else ''
        return '%s %s학점 ÷ %d = 한 학기에 평균 %s학점%s' % (name, num(need), count, average(need), in_courses)

    def text(res):
        needs = _needs(res, kinds)
        if needs is None:
            return None
        line = ', '.join(one(name, need) for name, need in needs)
        if len(needs) > 1:
            line += '. 둘을 합치면 한 학기에 평균 %s학점' % average(sum(need for _name, need in needs))
        return line

    now, then = text(result), text(after[0]) if after else None
    if now is None:
        return {}
    cell = _now_and_then(now, then, until)
    whole = least_left(after[0] if after else result)
    if '졸업' in question and whole:
        cell['졸업 요건 전체로는'] = '최소 %s학점 ÷ %d = 한 학기에 평균 %s학점' % (num(whole), count, average(whole))
    return {SPREAD_KEY: cell}


def _needs(result, kinds):
    """[(구분, 그 안의 요건까지 채우는 최소 학점)]. 하나라도 셀 수 없으면 None."""
    needs = [(name, combined_sums._need(result, item)) for name, item in kinds]
    return None if any(need is None for _name, need in needs) else [(name, need[1]) for name, need in needs]


def _term_count(question):
    """나눠 듣겠다는 학기 수. 말하지 않았으면 None."""
    m = SPLITS.search(question) or re.search(
        r'((?:[1-8]|한|두|세|네)\s*)(?:개\s*)?학기\s*(?:안|만|동안|이면|면|더|남)',
        re.sub(r'(?:한|매|각)\s*학기\s*(?:에|마다|당)?\s*(?=몇|얼마)', ' ', question),
    )
    if not m:
        return None
    word = m[1].strip()
    return int(m[1]) if word.isdigit() else {'한': 1, '두': 2, '세': 3, '네': 4}[word]


def _now_and_then(now, then, until=''):
    """지금 듣는 과목이 있어 값이 달라지면 통과한 뒤의 값을 앞에."""
    if then and then != now:
        return {
            '답(지금 듣는 과목을 모두 통과한 뒤에 모자란 학점으로)': until + then,
            '지금까지 이수한 것만 세면': now,
        }
    return {'답': until + now}
