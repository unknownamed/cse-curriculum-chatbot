"""남은 학점을 학기 수나 과목 수로 바꿔 물은 질문을 '몇 학점 남았어?'로 바꾼다.

'한 학기에 18학점씩 들으면 몇 학기 걸려?' → ('졸업까지 몇 학점 남았어?', 18)
'3학점짜리로만 들으면 몇 개 더 들어야 돼?' → ('졸업까지 몇 학점 남았어?', 3)
바꾼 질문은 said_credits.state가 읽어 남은 학점을 셈하고, 학기 수·과목 수로 나누는 일은 부르는 쪽이 한다."""

import re

from .credit_words import AREA, AREAS, ELSE_DONE, FULL, NONE, area_of

# '한 학기에 18학점씩 들으면'
_PACE = re.compile(
    r'(?:(?:앞으로|이제|만약에?)\s*)*(?:(?:한|매|각)\s*)?학기\s*(?:에|당|마다)?\s*(?:평균\s*)?(?P<per>\d{1,2})\s*학점\s*(?:씩)?\s*(?:만\s*)?(?:(?:계속|꾸준히)\s*)?(?:들으면|듣는다면|듣게\s*되면|듣는다고?\s*(?:치|하)면|(?:이수|수강|신청)(?:하면|한다면|한다고\s*(?:치|하)면)|채우면|채운다면|하면|한다면|이면|이라면|면)\s*,?\s*'
)
# '졸업까지 몇 학기 더 걸려', '언제 졸업할 수 있어'
_HOW_LONG = re.compile(
    r'(?:졸업\s*(?:까지|하려면|하는\s*데|하기까지|할\s*때까지)\s*)?(?:(?:총|앞으로|최소)\s*)*몇\s*학기\S{0,2}\s*(?:(?:더|정도)\s*)*(?:(?:걸[리려릴린]|남[았아는])\S{0,4}|(?:다녀야|들어야|다니면|들으면|필요)\S*(?:\s*(?:하|해|되|돼|될|졸업)\S{0,4})?|(?:만에|안에|후에|뒤에|이면|면)\s*(?:졸업|되|돼|끝)\S{0,5}(?:\s*(?:수\s*있\S{0,3}|가능\S{0,3}))?|이야|이에요|예요)?|언제\S{0,2}\s*(?:졸업|끝)\S{0,6}(?:\s*(?:수\s*있\S{0,3}|돼\S{0,2}|되\S{0,3}))?'
)
# 앞에서 학기당 학점을 말한 뒤 '15학점씩이면?', '교양은 6학점씩 들으면?'
PACE_MORE = re.compile(
    r'\s*(?:(?:아니면|아니|아|그럼|그러면|그리고|근데|만약에?|혹시|또)\s*,?\s*)*(?:(?P<w>졸업\s*까지|'
    + AREA
    + r')\s*(?:학점\s*)?(?:만|은|는|을|를)?\s*)?(?:(?:한|매|각)\s*)?(?:학기\s*(?:에|당|마다)?\s*)?(?P<n>\d{1,2})\s*학점\s*씩\s*(?:들으면|듣는다면|이수하면|수강하면|하면|이면|이라면|면|은|는)?\s*(?:은|는)?\s*(?:요|여|욤)?[\s?？!.~]*'
)
# 앞에서 학기당 학점을 말한 뒤 '졸업까지는 몇 학기 걸려?'
PACE_ASK = re.compile(
    r'몇\s*학기\S{0,2}\s*(?:(?:더|정도)\s*)*(?:걸[리려릴린]|남[았아는은]|다녀|들어야|필요|만에|이면|면)|(?:졸업\s*(?:까지|하려면|하는\s*데)|'
    + AREA
    + r')\S{0,2}\s*(?:(?:총|앞으로|최소|이제|다\s*채우\S*)\s*)*몇\s*학기(?!\S{0,2}\s*(?:들|이수|수강|차))'
)
# '3학점짜리로만 하면', '한 과목당 3학점이면'
_UNIT = re.compile(
    r'(?:(?:앞으로|이제|만약에?|전부|모두|다)\s*)*(?:(?P<per>[1-9])\s*학점\s*(?:짜리\s*(?:(?:과목|수업|강의|거|것)\s*)?(?:으로만|로만|으로|로|만|씩)?|과목\s*(?:으로만|으로|로만|만))|(?:(?:한|1)\s*)?과목\s*(?:당|마다|하나에|하나당)\s*(?:평균\s*)?(?P<per2>[1-9])\s*학점(?:\s*씩)?)\s*(?:(?:이라고?|라고?|으로|로)?\s*(?:하면|치면|잡으면|들으면|채우면|이수하면|하려면|채우려면|들으려면|한다\s*치면|간다\s*치면|한다면|듣는다면|가정하면|계산하면|이라면|이면|면))?\s*,?\s*'
)
# '최소 몇 개 더 들어야'
_MANY_ASK = re.compile(
    r'(?:(?:최소|적어도|그럼|대충|총|모두|앞으로)\s*)*몇\s*(?:개|과목|강의|수업)\S{0,2}(?:\s*(?:더|추가로|정도))*(?:\s*(?:들어야|이수해야|필요|남|채워야|하면|들으면|되|돼|하|할|함|해|졸업|끝)\S{0,5})*'
)
_BY_TERM = re.compile(r'(?:한|매|이번|요번|다음|담|저번|지난|각|1)\s*학기|학기\s*(?:당|마다|에)|계절|방학')
_NOT_LEFT = re.compile(
    r'장학|조기|하루|일주일|시간표|재수강|친구|선배|후배|동생|언니|오빠|누나|부전공|복수|연계|융합|다전공|복전'
)
_EXCEPT = r'(?:은|는|을|를)?\s*(?:빼고|말고|빼면|제외하고|제외하면)'  # '교양은 빼고'


# ---------------- 과목 수로 물은 말 ----------------
def asked_area(question):
    """그 질문이 남은 학점을 물은 구분 하나(없거나 여럿이거나 졸업까지면 None)."""
    parts = re.split(
        r'(?<=[.?!\n])\s*|(?<=는데)[\s,]+|(?<=인데)[\s,]+|(?<=어)[\s,]+(?=\S+\s*몇)', str(question or '').strip()
    )
    asked = next((x for x in reversed(parts) if re.search(r'몇\s*학점|얼마|얼만|남|부족|모자|들어야|채워야', x)), '')
    areas = _areas(asked)
    return areas.pop() if len(areas) == 1 and '졸업' not in asked else None


def _areas(text):
    return {area_of(x) for x in AREAS.findall(text)}


def per_course(question, before=None):
    """'3학점짜리로만 하면 최소 몇 개 더 들어야 함' → ('졸업까지 몇 학점 남았어?'로 바꾼 질문, 3, 뺄 구분들). 구분을 말했으면 그 구분의 남은 학점으로.
    그런 질문이 아니면 (그대로, None, []). before는 바로 앞 질문."""
    unit, many = _UNIT.search(question), _MANY_ASK.search(question)
    if not unit or not many or not _asks_course_count(question, unit, many):
        return question, None, []
    first, second = (unit, many) if unit.start() < many.start() else (many, unit)
    head = question[: first.start()]
    tail = question[first.end() : second.start()] + ' ' + many[0] + ' ' + question[second.end() :]
    if re.search(r'\d', tail) or not re.search(
        r'들어야|이수해야|채워야|필요|남|더|졸업|끝|(?:하|들으|치|잡으|채우|이수하|이라|이)면|로만|으로만',
        question[unit.start('per') if unit['per'] else unit.start() :],
    ):
        return question, None, []
    goal = re.search(
        AREA
        + r'(?:은|는|을|를|도)?\s*(?:학점\S{0,2}\s*|기준\S{0,2}\s*|요건\S{0,2}\s*)?(?:(?:다|모두|전부|마저)\s*)*(?:채우|끝내|마치|이수하)려(?:면|고\s*하면)\s*$',
        head,
    )
    if goal:
        head = head[: goal.start()]  # '전공 60 들었는데 전공 다 채우려면 3학점짜리로 몇 개'
    skip = [area_of(x) for x in re.findall(AREA + _EXCEPT, head)]
    if skip:
        head = re.sub(AREA + _EXCEPT, ' ', head)  # '교양은 빼고 3학점짜리로 몇 개'
    # '전필은 다 들었고 3학점짜리로만 하면 몇 개' — 숫자가 없어도 채웠다는 말은 남김
    keep = bool(re.search(r'\d', head) or FULL.search(head) or NONE.search(head) or ELSE_DONE.search(head))
    areas = _areas_of_count(head, tail, goal, skip, keep)
    if len(areas) > 1 and _areas(tail):
        return question, None, []
    if not areas and '졸업' not in question and not skip and not keep and asked_area(before):
        areas = {asked_area(before)}
    if len(areas) == 1 and '졸업' not in tail:
        asked = ' %s 몇 학점 남았어?' % areas.pop()
    else:
        asked = ' 졸업까지 몇 학점 남았어?'
    return (head if keep else '') + asked, int(unit['per'] or unit['per2']), skip


def _asks_course_count(question, unit, many):
    """남은 과목 수를 물은 말인가 — '이번 학기에 3학점짜리 몇 개 들어?'나 '3학점짜리 과목은 몇 개 있어?'는 아님."""
    at = min(unit.start(), many.start())
    # '이번 학기에 전공 9 듣고 있어. 3학점짜리로만 하면 몇 개'의 이번 학기는 앞 문장의 것
    asked = re.split(r'(?<=[.?!\n])\s*|(?<=있어)\s+|(?<=중이야)\s+', question[:at])[-1] + question[at:]
    return not (
        _NOT_LEFT.search(question)
        or _BY_TERM.search(asked)
        and not re.search(r'졸업|끝나|끝내|채우|채워|남은', asked)
        or re.search(r'있|열리|열려|개설|종류|안내|목록|어떤|무슨|뭐', question[at:])
    )


def _areas_of_count(head, tail, goal, skip, keep):
    """몇 과목인지를 물은 구분들. 비어 있으면 졸업까지."""
    in_tail = _areas(tail)
    areas = in_tail
    if not areas and '졸업' not in tail and not skip and not (keep and not re.search(r'\d', head)):
        areas = _areas(head)
    last_clause = re.split(
        r'(?<=[는은인한던]데)\s+|(?<=[가-힣]고)\s+|(?<=[어아요음함야])\s+|\s*[,.?!~\n]\s*', head.strip()
    )[-1]
    if '졸업' in last_clause and not AREAS.search(last_clause) and not in_tail:
        areas = (
            set()
        )  # '전공 9학점 듣는 중인데 졸업까지 3학점짜리로 몇 개 더 들어야 돼?' — 앞 절의 전공이 아니라 졸업까지를 물은 말
    if goal and not in_tail:
        areas = {area_of(goal[1])}
    return areas


# ---------------- 학기 수로 물은 말 ----------------
def pace(turns):
    """대화의 질문마다 '한 학기에 N학점씩 들으면 몇 학기 걸려?'를 남은 학점 질문으로 바꾼다.
    → (바꾼 질문들, 마지막 질문의 N 또는 None, 지금까지 말한 N들). 앞에서 말한 N은 '졸업까지는 몇 학기?'에 이어 쓴다."""
    out, per, told = [str(x) for x in turns], None, set()
    rate = None  # 앞에서 말한 (한 학기 학점, 물은 쪽 — '교양 ' 또는 '졸업까지 ')
    for i, question in enumerate(out):
        if rate:
            question, rate = _continue_pace(question, rate)
        new, per = pace_one(out[:i] + [question])
        if per:
            area = re.search(AREA + r' 몇 학점 남았어\?$', new[-1])
            rate = (per, area[1] + ' ' if area else '졸업까지 ')
            told.add(per)
            out[i] = new[-1]
    return out, per, told


def _continue_pace(question, rate):
    """앞에서 말한 학기당 학점에 기댄 질문을 온전한 질문으로 바꾼다 → (질문, 다음 질문에 이어 줄 rate)."""
    more = PACE_MORE.fullmatch(question)
    if more:  # '15학점씩이면?'·'교양은 6학점씩 들으면?'
        what = '%s ' % more['w'] if more['w'] else rate[1]
        return '한 학기에 %s학점씩 들으면 %s몇 학기 걸려?' % (more['n'], what), rate
    if _PACE.search(question):
        return question, rate
    if PACE_ASK.search(question):  # '졸업까지는 몇 학기 걸려?'
        return '한 학기에 %s학점씩 들으면 %s' % (rate[0], question), rate
    # '(한 학기에 6학점씩이면 몇 학기?) 전공은 36학점 들었어 졸업까지는? → 15학점씩 들으면?' — 물은 쪽이 바뀜
    asked = re.search(r'졸업\s*(?:까지|하려면)', question) or re.search(
        AREA + r'\S{0,2}\s*(?:학점\S{0,2}\s*)?(?:(?:앞으로|이제|더|총)\s*)*(?:몇\s*학점|얼마|얼만)', question
    )
    if asked:
        rate = (rate[0], asked[1] + ' ' if asked.groups() else '졸업까지 ')
    return question, rate


def pace_one(turns):
    """'(교양 30 전공 75) 그럼 한 학기에 18학점씩 들으면 몇 학기 걸려?' → (그 말을 '졸업까지 몇 학점 남았어?'로 바꾼 질문들, 18). 그런 말이 없으면 (그대로, None)."""
    question = str(turns[-1])
    each = _PACE.search(question)
    how_long = _HOW_LONG.search(question, each.end()) if each else None
    if not how_long:
        return turns, None
    head, middle = question[: each.start()], question[each.end() : how_long.start()]
    area = AREAS.search(middle)
    if not area:  # '전공 한 학기에 9학점씩 들으면 몇 학기 걸려?'
        area = re.search(r'(?:^|[\s,.?!])%s\s*(?:학점)?(?:은|는|만)?\s*$' % AREA, head)
        if area:
            head = head[: area.start()]
    if not area and '졸업' not in question and len(turns) > 1:
        area = _area_asked_before(str(turns[-2]))
    word = next((x for x in area.groups() if x), None) if area else None
    asked = '%s 몇 학점 남았어?' % word if word else '졸업까지 몇 학점 남았어?'
    new = ' '.join((head + ' ' + ('' if word else middle) + ' ' + asked).split())
    return [*turns[:-1], new], int(each['per'])


def _area_asked_before(previous):
    """'(전공 몇 학점 남았어?) 한 학기에 9학점씩 들으면 몇 학기 걸려?' — 앞 질문이 남은 학점을 물은 구분."""
    left = r'(?:몇\s*학점|얼마)\S*\s*(?:더\s*)?(?:남|부족|모자|들어야|채워야|이수해야|필요)'
    if '졸업' in previous:
        return None
    area = re.search(AREA + r'\S{0,2}\s*(?:학점\S{0,2}\s*)?(?:(?:앞으로|이제|더)\s*)*' + left, previous)
    if not area and len(_areas(previous)) == 1 and re.search(left, previous):
        area = AREAS.search(previous)
    return area
