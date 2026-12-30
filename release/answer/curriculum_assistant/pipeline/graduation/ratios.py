"""비율·비중·절반을 물은 본인 질문의 값 — '전체 학점 중에 전공이 몇 퍼센트야?', '교양 중에 인문예술 비중', '졸업까지 몇 프로 온 거야'.

무엇 가운데(분모) 무엇이(분자) 언제까지인지를 먼저 정하고 셈한다. 분모는 넷 가운데 하나다.
  남은 학점 / 말한 구분('교양 중에') / 이수한 학점 전체('전체 학점 중에', '비중', '차지') / 그 밖에는 그 요건의 기준(채운 비율).
기간을 견주는 질문의 값은 ratios_over_time이 만든다. 말을 다 읽지 못하면 아무것도 붙이지 않는다."""

import re
from dataclasses import dataclass

from . import combined_sums, course_filters, judging, ratios_over_time, requirement_values
from .course_status import entry_year, is_judged, least_left, requirement_rows

_AMONG = r'(?:중에?서?|가운데서?|(?:안|내)?에서)(?![가-힣])'
_AMONG_LEFT = re.compile(
    r'(?:남은|남아\s*있는|모자란|모자라는|부족한|(?:더\s*)?(?:들어야|채워야|이수해야)\s*(?:할|하는|될|되는))\s*(?:학점|거|것|요건)?\S{0,2}\s*'
    + _AMONG
)
_AMONG_ALL = re.compile(
    r'(?:전체|총|모든|이수|취득|들은|이수한|딴|취득한|수강한|내|제|나의)\s*(?:전체\s*|총\s*)?(?:이수\s*|취득\s*)?(?:학점|거|것)\S{0,2}?\s*%s|전체\S{0,2}\s*%s'
    % (_AMONG, _AMONG)
)
_AMONG_KIND = re.compile(r'(균형\s*교양|균교|기초\s*교양|기교|전공|교양)\s*(?:학점|과목)?\s*' + _AMONG)
# 요건의 기준을 채운 비율을 묻는 말
_SAYS_FILLED = re.compile(
    r'채웠|채운|채워|채우|달성|충족|이수율|이수도|진행|진척|기준|졸업|요건|목표|남았|남아|남은|모자|부족|왔|온\s*거|끝|넘[었은어]|했|들었|들어|이수했'
)
_SAYS_TIME = re.compile(
    r'[1-6]\s*학년|학기|작년|재작년|올해|금년|지난\s*해|20\d\d|방학|계절|하계|동계|(?:지금|현재|이번에|요번에)\s*(?:듣|수강)|수강\s*중|듣고\s*있'
)
_SO_FAR = re.compile(r'(?:지금|현재|여태|이제|오늘|그동안)\s*까지')
_ASKS_WHICH_TIME = re.compile(
    r'(?:학기|학년)\s*(?:별|마다|중에|가운데)|(?:어느|어떤|무슨|몇)\s*(?:학기|학년)|학기(?:는|가)\s*언제|언제|(?:제일|가장|젤)'
)
# '(전공 비중이 얼마야? →) 그럼 교양은?'
_ONLY_TOPIC = re.compile(
    r'\s*(?:(?:그럼|그러면|그리고|또|아)\s*)*\S{1,8}\s*(?:은|는|도|이랑|랑)?\s*(?:요|여|욤)?\s*(?:얼마\S{0,4}|몇\s*(?:퍼센트|프로|퍼|%)\S{0,4})?[\s?？!.~]*'
)
# '(졸업까지 몇 퍼센트 왔어? →) 이번 학기 끝나면?', '전공만 보면?'
_ONLY_SCOPE = re.compile(
    r'\s*(?:(?:그럼|그러면|그리고|또|아)\s*)*(?:(?:이번|요번)\s*학기\S{0,2}\s*(?:까지\s*)?(?:(?:다|모두)\s*)?(?:끝나면|끝내면|마치면|통과하면|들으면|하면|치면|포함하면|더하면|까지)|(?:지금|현재)\s*(?:듣는|수강\s*중인)\s*(?:거|것|과목)\S{0,1}\s*(?:까지\s*)?(?:(?:다|모두)\s*)?(?:통과하면|하면|치면|포함하면|더하면|까지)|\S{1,6}만\s*(?:보면|따지면|치면|놓고\s*보면)?)\s*(?:은요|는요|은|는|요)?\s*(?:몇\s*(?:퍼센트|프로|퍼|%)\S{0,4}|얼마\S{0,4})?[\s?？!.~]*'
)
_ALSO_STANDARD = '졸업 기준의 비율도'  # 질문 풀이에 적히는 말
_THROUGH_TAKING, _TAKING = '지금 듣는 과목까지', '지금 듣는 과목'
_num = judging._num


@dataclass
class _Asked:
    """비율을 물은 말을 읽은 것."""

    question: str  # 앞 질문의 말을 채운 질문
    reading: str  # 고르기가 풀어 쓴 질문
    period: str  # 말한 기간의 이름, 말하지 않았으면 빈 글자
    courses: list  # 그 기간에 이수한(지금 듣는 과목은 통과한다고 본) 과목
    kinds: list  # 말한 구분 [(이름, 요건 이름)]
    areas: list  # 말한 영역 [(이름, 과목이 드는지 보는 함수)]
    part: tuple  # '절반'이면 (1, 2), 말하지 않았으면 None

    @property
    def through_taking(self):
        return self.period == _THROUGH_TAKING

    def taken(self):
        """분모를 부르는 말의 앞부분 — ('2학년 때 ', '이수한')."""
        if self.through_taking:
            verb = '이수하게 되는(모두 통과한다고 볼 때)'
        else:
            verb = '듣는' if self.period == _TAKING else '이수한'
        return '%s ' % self.period if self.period else '', verb


def share(kg, user, result, after, courses, prev=''):
    """물은 비율의 칸. prev는 앞 질문(들)이고, '그럼 교양은?'처럼 이어 물은 말을 채우는 데 쓴다."""
    question, reading = (_ratio_words(user.get(key)) for key in ('질문', '질문 풀이'))
    question = _completed(question, reading, prev)
    if not combined_sums._SHARE.search(question):
        return {}
    weighs = re.search(r'비중|비율|차지|퍼센트|%|퍼(?![즐스펙블팩])|프로(?![그젝세필])', question)
    times = ratios_over_time.compared_times(question, courses, entry_year(result)) if weighs else []
    if times is None or not _can_answer(question, times):
        return {}
    if times:
        if _AMONG_LEFT.search(question):
            return {}
        inner = _AMONG_KIND.search(question)
        kinds = combined_sums._kinds(question) or combined_sums._kinds(reading)
        return ratios_over_time.by_time(question, times, kinds, _areas(kg, question), inner, courses)
    period = _period(question, result, courses)
    if period is None:
        return {}
    asked = _Asked(
        question=question,
        reading=reading,
        period=period[0],
        courses=period[1],
        kinds=combined_sums._kinds(question),
        areas=_areas(kg, question),
        part=combined_sums._part_of(question),
    )
    return _share_of(user, result, after, asked, weighs)


def _share_of(user, result, after, asked, weighs):
    """분모를 정해 셈한다: 남은 학점 → 말한 구분 → 이수한 학점 전체 → 요건의 기준."""
    question = asked.question
    if _AMONG_LEFT.search(question) and is_judged(result) and asked.kinds:
        return _among_left(result, after, asked)
    whole, inner = _AMONG_ALL.search(question), _AMONG_KIND.search(question)
    if inner and not (whole and whole.start() <= inner.start()):
        cell = _among_kind(result, asked, inner)
        if cell is not None:
            return cell
        rest = _without(question, inner)
        said = combined_sums._kinds(rest)
        if said:
            inside = _kinds_inside(combined_sums._kinds(inner[1])[0][0])
            asked.kinds = [kind for kind in said if kind[0] in inside] or asked.kinds
        elif weighs and not _SAYS_FILLED.search(question) and not asked.areas and re.search(r'비중|차지', question):
            return {}  # 구분은 말했는데 그 안의 무엇인지 읽지 못했다
    if not asked.kinds and not asked.areas and not re.search(r'졸업', question + asked.reading):
        asked.kinds = combined_sums._kinds(asked.reading)
    asks_weight = re.search(r'비중|차지', question)
    if (asked.kinds or asked.areas) and (
        whole or asks_weight or '비율' in question and not _SAYS_FILLED.search(_AMONG_ALL.sub(' ', question))
    ):
        return _among_all(result, asked)
    if (
        asks_weight
        or not is_judged(result)
        or asked.areas
        or asked.period
        and not asked.through_taking
        or not asked.kinds
        and not re.search(r'졸업|학점|요건|(?:달성|이수|진행|진척|충족)\s*(?:률|율|도)', question + ' ' + asked.reading)
    ):
        return {}
    return _filled(user, result, after, asked)


# 질문 읽기
def _ratio_words(text):
    """'몇 대 몇'을 비율을 묻는 말로."""
    return re.sub(r'몇\s*(?:대|:)\s*몇', '비율 몇 퍼센트', str(text or ''))


def _completed(question, reading, prev):
    """주제나 때만 바꿔 이어 물은 말을 앞 질문이나 질문 풀이로 채운 질문."""
    before = next((x for x in _earlier(prev) if combined_sums._SHARE.search(x)), '')
    if (
        combined_sums._SHARE.search(question)
        or not combined_sums._SHARE.search(before)
        or not combined_sums._SHARE.search(reading)
    ):
        return question
    if _ONLY_SCOPE.fullmatch(question) and re.search(r'학기|듣는|수강', question):
        return combined_sums._PROFILE.sub(' ', re.sub(r'[?？!.~\s]+$', '', question) + ' ' + before)
    if _ONLY_TOPIC.fullmatch(question) or _ONLY_SCOPE.fullmatch(question):
        return combined_sums._PROFILE.sub(' ', reading)
    return question


def _earlier(prev):
    """앞 질문들을 가까운 것부터. 주제나 때만 바꾼 질문은 건너 그 앞의 질문까지 본다."""
    for text in reversed([prev] if isinstance(prev, str) else list(prev or [])):
        text = _ratio_words(text)
        yield text
        if not (_ONLY_TOPIC.fullmatch(text) or _ONLY_SCOPE.fullmatch(text)):
            return


def _can_answer(question, times):
    """학점의 비율로 답할 수 있는 질문인가. 성적의 비율, 과목 수의 비율, 가정, 규정의 비율은 아니다."""
    without_taking = re.sub(r'(?:듣는|수강\s*중인|듣고\s*있는)\s*과목', '', question)
    without_term = re.sub(r'(?:이번|요번)\s*학기\S*\s*(?:다\s*)?(?:들으면|이수하면)', ' ', question)
    return not (
        combined_sums._OTHER.search(question)
        or not times
        and _ASKS_WHICH_TIME.search(_SO_FAR.sub(' ', question))
        or re.search(r'(?<![A-Za-z])[ABCDFP](?:[+0]|\s*제로|\s*플|(?![A-Za-z]))', question)
        or re.search(combined_sums._IF, without_term)
        or '과목' in without_taking
        or '비중' in question
        and re.search(r'졸업|기준|요건', question)
    )


def _period(question, result, courses):
    """말한 기간 (이름, 그때 이수한 과목). 기간을 말하지 않았으면 이름이 빈 글자, 읽지 못했으면 None."""
    text = _SO_FAR.sub(' ', combined_sums._PROFILE.sub(' ', question))
    if (
        combined_sums._THRU.search(text)
        or combined_sums._ENDS.search(text)
        and re.search(r'(?:이번|요번)\s*학기', text)
    ):
        return _THROUGH_TAKING, ratios_over_time.counted_if_passed(courses)
    if not _SAYS_TIME.search(text):
        return '', requirement_values.counted(courses)
    if '까지' in text:
        when = ratios_over_time.until(text, courses, entry_year(result))
    elif re.search(r'부터|이후|이전|빼고', text):
        when = None
    else:
        when = course_filters._when(text, courses, entry_year(result))
    if not when:
        return None
    chosen = [c for c in courses if when[1](c)]
    if when[0] == _TAKING:
        chosen = [{**c, '성적': 'P'} for c in chosen]
    return when[0], requirement_values.counted(chosen)


def _areas(kg, question):
    """말한 영역 [(이름, 과목이 드는지 보는 함수)]. 이름은 그래프와 성적표에 적힌 것만, 앞부분만 부른 이름('자연과학')은 하나로 정해질 때만."""

    def flat(text):
        return re.sub(r'[\s·,]', '', str(text or ''))

    said = list(course_filters._parts(kg, question)[1])
    known = {(c['attrs'] or {}).get('area') for c in kg.courses.values()}
    known |= {n['name'] for n in kg.nodes.values() if n.get('kind') == '영역'}
    names = {flat(name): name for name in known if name}
    if not said:
        for word in re.findall(
            r'(?<![가-힣A-Za-z0-9])([가-힣A-Za-z]{2,}?)(?:\s*(?:영역|분야|쪽))?(?:이랑|랑|하고|과|와|은|는|이|가|도|의|을|를|에서|만)?(?![가-힣A-Za-z0-9])',
            question,
        ):
            fits = [
                key
                for key in names
                if key.startswith(word) and '전공' not in key and not combined_sums._kinds(names[key])
            ]
            if len(fits) == 1 and fits[0] not in said:
                said.append(fits[0])

    def in_area(key):
        return lambda c: flat(judging._sub(c.get('이수구분'))) == key

    return [(names.get(key, key), in_area(key)) for key in said]


def _without(question, found):
    return question[: found.start()] + ' ' + question[found.end() :]


# 셈
def _credits_in(courses, *tests):
    return ratios_over_time.credits_of([c for c in courses if all(test(c) for test in tests)])


def _ratio_cell(title, whole, parts, part, note=''):
    """{title: {'답': '이수한 60학점 가운데 전공 30학점 = 50%'}}. parts는 [(이름, 학점)], 분모가 0이면 {}."""
    if not whole:
        return {}
    lines = [
        '%s %s학점 = %s%%%s'
        % (name, _num(credits), _num(round(100 * credits / whole, 1)), _against_part(whole, credits, part))
        for name, credits in parts
    ]
    return {title: {'답': ' / '.join(lines) + note}}


def _part_name(part):
    return '절반' if part == (1, 2) else '%d분의 %d' % (part[1], part[0])


def _against_part(whole, credits, part):
    """'절반은 돼?'라고 물었으면 그 몫에 닿는지."""
    if not part:
        return ''
    goal = whole * part[0] / part[1]
    if credits < goal:
        state = '에 못 미침'
    else:
        state = '과 같음' if credits == goal else '을 넘음'
    return ' — %s(%s학점, %s%%)%s' % (
        _part_name(part),
        _num(round(goal, 1)),
        _num(round(100 * part[0] / part[1], 1)),
        state,
    )


def _among_left(result, after, asked):
    """'남은 학점 중에 전공이 몇 퍼센트야?' — 구분마다의 남은 학점을 더한 값이 남은 최소 학점과 같을 때만."""
    res = after[0] if asked.through_taking and after else result
    parts = [
        (name, combined_sums._need(res, item))
        for name, item in (('교양', '교양 학점'), ('전공', '전공 학점'), ('자유선택', '졸업 잔여학점'))
    ]
    said = [(name, combined_sums._need(res, item)) for name, item in asked.kinds]
    total = sum(need[1] for _name, need in parts if need)
    if (
        asked.period
        and not asked.through_taking
        or any(need is None for _name, need in [*parts, *said])
        or least_left(res) != total
    ):
        return {}
    made_of = ' + '.join('%s %s' % (name, _num(need[1])) for name, need in parts)
    return _ratio_cell(
        '남은 학점 가운데 차지하는 비율',
        total,
        [('남은 %s학점(%s) 가운데 %s' % (_num(total), made_of, name), need[1]) for name, need in said],
        asked.part,
    )


def _kinds_inside(kind):
    """그 구분 안의 작은 구분 이름들."""
    if kind in ('균형교양', '기초교양'):
        return set()
    return combined_sums.OVER.get(kind, set())


def _among_kind(result, asked, inner):
    """'교양 중에 인문예술 비중', '들은 전공 가운데 전필이 절반은 돼?'. 비율이 아니라 기준을 채웠는지를 물었거나 그 안의 무엇인지 말하지 않았으면 None."""
    name, item = combined_sums._kinds(inner[1])[0]
    rest, inside = _without(asked.question, inner), _kinds_inside(name)
    in_kind = ratios_over_time.kind_test(item)
    said = [(n, i) for n, i in combined_sums._kinds(rest) if n in inside]
    parts = [(n, _credits_in(asked.courses, ratios_over_time.kind_test(i))) for n, i in said]
    parts += [(n, _credits_in(asked.courses, test, in_kind)) for n, test in asked.areas]
    if not parts or _asks_filled(asked.question[: inner.start()], rest):
        return None
    whole, taken = _credits_in(asked.courses, in_kind), asked.taken()
    cell = _ratio_cell(
        '%s%s %s 가운데 차지하는 비율' % (*taken, name),
        whole,
        [('%s%s %s %s학점 가운데 %s' % (*taken, name, _num(whole), n), credits) for n, credits in parts],
        asked.part,
    )
    standards = _standard_ratios(result, item, said) if asked.part or _ALSO_STANDARD in asked.reading else []
    if cell and standards:
        next(iter(cell.values()))['졸업 기준으로 보면'] = ' / '.join(
            '%s 기준 %s학점 가운데 %s 기준 %s학점 = %s%%' % (name, *ratio) for ratio in standards
        )
    return cell


def _asks_filled(before, rest):
    """'전공 중에 전필 절반은 들었어?'처럼 전필 기준의 절반을 물었는가."""
    return (
        not re.search(r'비중|비율|차지|(?:이|가)\s*(?:몇|절반|반(?=\s|은|을|이|도)|\d\s*분의)', rest)
        and re.search(r'채웠|채워|채운|남|모자|부족|기준|들었|들어|이수했|이수해|끝|넘|했', rest)
        and not re.search(r'(?:들은|이수한|딴|취득한)\s*$', before)
    )


def _standard_ratios(result, item, kinds):
    """졸업 기준끼리의 비율 [(분모 기준 학점, 구분 이름, 그 기준 학점, 퍼센트)]."""
    rows = combined_sums._rows(result)
    whole = combined_sums._std(rows.get(item))
    standards = [(name, combined_sums._std(rows.get(i))) for name, i in kinds]
    if not whole:
        return []
    return [
        (_num(whole), name, _num(standard), _num(round(100 * standard / whole, 1)))
        for name, standard in standards
        if standard
    ]


def _among_all(result, asked):
    """이수한 학점 전체 가운데 — '전체 학점 중에 전공이 몇 퍼센트야?', '전공 교양 비율 몇 대 몇이야?'."""
    whole, taken = _credits_in(asked.courses), asked.taken()
    parts = [(name, _credits_in(asked.courses, ratios_over_time.kind_test(item))) for name, item in asked.kinds]
    parts += [(name, _credits_in(asked.courses, test)) for name, test in asked.areas]
    note = ''
    if len(parts) == 2 and combined_sums._apart(asked.kinds) and '비율' in asked.question:
        note = ' — %s = %s' % (
            ' 대 '.join(name for name, _credits in parts),
            ' 대 '.join(str(_num(credits)) for _name, credits in parts),
        )
    cell = _ratio_cell(
        '%s%s 학점 가운데 차지하는 비율' % taken,
        whole,
        [('%s%s %s학점 가운데 %s' % (*taken, _num(whole), name), credits) for name, credits in parts],
        asked.part,
        note,
    )
    if cell and _ALSO_STANDARD in asked.reading and not asked.areas:
        standards = _standard_ratios(result, '졸업학점', asked.kinds)
        if standards:
            next(iter(cell.values()))['졸업 기준으로 보면'] = ' / '.join(
                '졸업학점 %s학점 가운데 %s 기준 %s학점 = %s%%' % ratio for ratio in standards
            )
    return cell


# 요건의 기준 가운데 채운 비율
def _filled(user, result, after, asked):
    """'졸업학점 절반은 넘었어?', '졸업까지 몇 프로 온 거야'. 구분을 말하지 않았으면 졸업학점."""
    items = [item for _name, item in asked.kinds] or ['졸업학점']

    def text(res):
        lines = [_filled_line(res, item, asked) for item in items]
        return None if None in lines else ' / '.join(lines)

    now = text(result)
    if not now:
        return {}
    then = text(after[0]) if after else None
    cell = combined_sums._both(now, then, asked.through_taking or combined_sums._thru(user))
    rows = requirement_rows(result)
    if '요건' in asked.question and rows:
        met = sum(row.get('결과') == '충족' for row in rows)
        cell = {**cell, '요건의 수로 보면': '확인한 요건 %d가지 가운데 %d가지를 채움' % (len(rows), met)}
    return {'기준 가운데 채운 비율': cell}


def _filled_line(result, item, asked):
    """한 요건의 채운 비율. 기준이나 학생의 학점이 없으면 None."""
    row = combined_sums._rows(result).get(item)
    standard = combined_sums._std(row)
    if item == '교양 잔여학점':
        had = requirement_values._num((row or {}).get('학생'))
    else:
        had = requirement_values._total(result, item)[1]
    if not standard or not isinstance(had, (int, float)):
        return None
    percent = _num(round(100 * had / standard, 1))
    left = max(0, standard - had)
    if asked.part:
        line = _filled_part(item, standard, had, asked.part, percent)
    elif re.search(r'남|모자|부족|더\s*(?:들어|채워)', asked.question):
        line = '%s 기준 %s학점 가운데 %s학점 남음 = %s%%(채운 것은 %s학점 = %s%%)' % (
            item,
            _num(standard),
            _num(left),
            _num(round(100 * left / standard, 1)),
            _num(had),
            percent,
        )
    else:
        line = '%s 기준 %s학점 가운데 %s학점 = %s%%' % (item, _num(standard), _num(had), percent)
    least = least_left(result) if item == '졸업학점' else None
    if least and least > left:
        line += '. 학점 합계만 본 비율이고, 구분마다의 기준까지 모두 채우려면 최소 %s학점이 더 필요함' % _num(least)
    return line


def _filled_part(item, standard, had, part, percent):
    """'졸업학점 기준 130학점의 절반 = 65학점, 지금 70학점 → 5학점 넘음(53.8%)'."""
    goal = standard * part[0] / part[1]
    over = had - goal
    if over > 0:
        state = '%s학점 넘음' % _num(round(over, 1))
    else:
        state = '아직 못 미침, %s학점 모자람' % _num(round(-over, 1)) if over else '딱 그만큼임'
    return '%s 기준 %s학점의 %s = %s학점, 지금 %s학점 → %s(%s%%)' % (
        item,
        _num(standard),
        _part_name(part),
        _num(round(goal, 1)),
        _num(had),
        state,
        percent,
    )
