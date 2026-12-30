"""성적표가 없는 대화에서 학생이 말한 학점을 모아 셈할 값으로 만든다.

'교양 30 전공 60 들었어' → '이번 학기에 전공 9 듣고 있어' → '졸업까지 몇 학점 남아?'를 이어 읽어
{'들음': {'교양': 30, '전공': 60}, '듣는': [('전공', 9)], '물음': True, …}를 돌려준다(state). 빼고 더하는 셈은 rules/credit_rules가 한다.
질문 하나를 읽는 일은 credit_reader, 학기 수·과목 수로 바꿔 물은 말은 credit_pace가 맡는다.
읽지 못한 구분이나 숫자가 남으면 셈하지 않고 None을 돌려준다(말하지 않은 구분을 0학점으로 치지 않는다). 기준 학점(need)은 부르는 쪽이 그래프에서 읽어 준다."""

import copy
import re
import unicodedata
from decimal import Decimal

from . import credit_pace
from . import credit_words as words
from .credit_reader import read
from .credit_words import (
    AFTER,
    AREAS,
    ASK,
    FIXING,
    GOAL,
    IF,
    INSIDE,
    NOW,
    OTHER_ASK,
    PART,
    PAST,
    RULE,
    SET,
    SHORT,
    SPLIT,
    SUM,
    UNK,
    area_of,
)

# 다른 파일이 said_credits의 이름으로 부르는 것
PACE_ASK, PACE_MORE = credit_pace.PACE_ASK, credit_pace.PACE_MORE
pace, per_course = credit_pace.pace, credit_pace.per_course
AREA, _OTHER_TYPE = words.AREA, words.OTHER_TYPE
_AREAS, _INSIDE, _SPLIT = AREAS, INSIDE, SPLIT

RECENT_TURNS = 30  # 앞에서 말한 학점을 찾아볼 질문 수
ONE_TERM = 24  # 한 학기에 들을 만한 학점 — 말뜻(듣는 학점인지 들은 학점인지)을 가르는 데만 쓰는 어림값
PLANNED = (NOW, SET, IF)  # 아직 끝나지 않은 학점


# ---------------- 질문 하나가 묻는 것 ----------------
def asks_left(r):
    """졸업까지 남은 학점의 합을 뚜렷이 묻는가('전공 몇 학점 남았어?'는 그 구분을 물은 말)."""
    asked = r['묻는 말']
    if any(x.get('남은지') == 2 for x in r['학점']):
        return True  # '교양 30 전공 60이면 22학점 남은 거 맞아?'
    if re.fullmatch(r'\s*졸업\s*까지(?:는|은)?(?:\s*요)?\s*', asked):
        return True  # '(전공 몇 학점 남았어?) 졸업까지는?'
    if AREAS.search(asked) or OTHER_ASK.search(asked) or not words.ASKED.search(asked):
        return False
    if r.get('한 학기에') and r.get('학기 수'):
        return True  # '남은 거 두 학기에 나눠 들으면 한 학기에 몇 학점씩이야?'
    if _asks_total_rule(asked):
        return False
    return ('졸업' in asked or bool(r.get('졸업 기준'))) and bool(words.NEEDS.search(asked))


def asks_rest(r):
    """구분을 말하지 않고 남은 것·졸업을 묻는가('총 몇 학점 남았어?'·'뭐 더 들어야 돼?'·'졸업 가능해?'). 말한 것이 총학점이거나 교양과 전공을 모두 담을 때만 '졸업까지 남은 학점'으로 읽는다."""
    asked = r['묻는 말']
    if (
        AREAS.search(asked)
        or AREAS.search(SPLIT.sub(' ', r['남은 말']))
        or OTHER_ASK.search(asked)
        or _asks_total_rule(asked)
    ):
        return False
    if any(x.get('남은지') for x in r['학점']):
        return True
    return (
        '졸업' in asked
        or bool(r.get('졸업 기준'))
        or bool(words.ASKED.search(asked))
        and bool(re.search(r'남|더|부족|모자|필요|(?:들어|이수해|채워|따|수강해)야', asked))
        or bool(r.get('한 학기에'))
    )


def _asks_total_rule(asked):
    """'졸업에 필요한 총 학점은 몇 학점이에요?' — 남은 학점이 아니라 기준을 물은 말."""
    return bool(words.TOTAL_ASK.search(asked) and not re.search(r'남|더|부족|모자', asked))


def _areas_asked(asked):
    """묻는 말에 나온 구분(말한 차례)."""
    return list(dict.fromkeys(area_of(a) for a in AREAS.findall(asked)))


def _own(r):
    """물은 학점·기준·남의 학점을 뺀, 학생이 자기 것으로 말한 학점."""
    return [x for x in r['학점'] if x['상태'] not in (ASK, RULE) and not x.get('남의 말')]


def _numbers(r):
    """_own 가운데 숫자를 말한 것('교양은 다 들었어'는 뺌)."""
    return [x for x in _own(r) if x['학점'] is not None]


def _total(items):
    return sum((x['학점'] for x in items), Decimal(0))


# ---------------- 구분을 말하지 않은 학점에 구분 붙이기 ----------------
def _name_bare(reads, need):
    """'(전공 몇 학점 들어야 돼?) 나 60 들었어' — 구분 없이 말한 학점은 같은 질문에서 견주거나 물은 구분, 없으면 바로 앞 질문이 학점을 물은 구분 하나로 읽는다. 숫자만 말한 것(1)을 정할 수 없으면 읽지 못한 것, '60학점'(2)은 총학점."""
    for i, r in enumerate(reads):
        _drop_echo(reads, i, need)
        for x in r['학점']:
            _name_one(reads, i, x, need)
        _continue_planned(reads, i)
    _shares(reads)
    _move_outside_major(reads)


def _told_before(reads, i, need):
    """i번째 질문보다 앞에서 말한 학점과 그것으로 남은 학점 — 둘 다 {구분 또는 None(졸업): 학점}."""
    before = copy.deepcopy(reads[:i])
    _shares(before)
    had = {y['구분']: y['학점'] for q in before for y in _numbers(q) if y['상태'] == PAST}
    left = {a: need[a] - v for a, v in had.items() if need.get(a) is not None}
    if need.get(None) is not None and None not in had:
        counted = [min(v, need[a]) for a, v in had.items() if need.get(a) is not None and a not in INSIDE]
        left[None] = need[None] - sum(counted, Decimal(0))
    return had, left


def _drop_echo(reads, i, need):
    """'(전공 45 들었는데 전공 몇 학점 남았어?) 그럼 33이네' — 앞 답의 남은 학점을 되받은 말은 들은 학점에서 뺀다."""
    r = reads[i]
    if (
        not i
        or not r['학점']
        or not reads[i - 1]['묻는 말'].strip()
        or re.search(r'총|합(?:쳐|해|하|계)|들었|들은|들음|이수|땄|채웠', r['글'])
    ):
        return
    had, left = _told_before(reads, i, need)

    def echoes(x):
        if x['상태'] != PAST or not x.get('맨말') or x.get('외톨이') or x['학점'] is None:
            return False
        if x['구분']:
            return left.get(x['구분']) == x['학점'] and re.match(
                r'\s*(?:학점)?\s*(?:이?네|이?구나|이?군)', r['글'][x['끝'] :]
            )
        return x['학점'] in left.values()

    echo = [id(x) for x in r['학점'] if echoes(x)]
    if had and echo:
        r['학점'] = [x for x in r['학점'] if id(x) not in echo]
        r['되받음'] = True


def _name_one(reads, i, x, need):
    """구분을 모르는 학점 하나의 구분을 정한다. 정할 수 없으면 그 질문을 읽지 못한 것으로 둔다."""
    r = reads[i]
    alone = x.pop('외톨이', None)
    if alone and _name_alone(reads, i, x, alone, need):
        return
    unknown = x.pop('구분 모름', None)
    if x.get('고치기 전') is not None and not x['구분']:  # '60 아니고 65야' — 앞에서 60이라고 말한 구분
        same = {y['구분'] for q in reads[:i] for y in q['학점'] if y['학점'] == x['고치기 전'] and y['상태'] == PAST}
        if len(same) == 1:
            x['구분'] = same.pop()
        else:
            r['읽음'] = False
        return
    if not unknown:
        return
    if x['상태'] == AFTER:  # '전공 60인데 이번 학기 끝나면 69학점이야'
        here = {y['구분'] for y in r['학점'] if y is not x and y['상태'] == PAST}
        if len(here) == 1:
            x['구분'] = here.pop()
            return
    asks_total = r['묻는 말'] and '졸업' in r['묻는 말'] or r.get('졸업 기준')
    names = _areas_in_question(r) if unknown == 1 else _areas_compared(r)
    if not names and not asks_total and i:
        names = _areas_in_question(reads[i - 1])
        asks_total = not names and '졸업' in reads[i - 1]['묻는 말']
    fit = [a for a in names if need.get(a) is None or abs(x['학점'] or 0) <= need[a]]
    if len(names) == 1 and fit:
        x['구분'] = fit[0]
    elif unknown == 1 and not asks_total:
        r['읽음'] = False


def _areas_compared(r):
    return {x['구분'] for x in r['학점'] if x['상태'] in (ASK, RULE) and x['구분']}


def _areas_in_question(r):
    """이 질문이 학점을 물은 구분."""
    asked = r['묻는 말']
    if asked and not OTHER_ASK.search(asked) and re.search(r'학점|얼마|남|들어야|채워야|부족', asked):
        areas = set(_areas_asked(asked))
    else:
        areas = set()
    return areas or _areas_compared(r)


def _name_alone(reads, i, x, alone, need):
    """'(지금 듣는게 전공 9야) 아니 12야' — 숫자 하나만 말한 질문. 뜻이 정해졌거나 정할 수 없다고 정했으면 True."""
    r = reads[i]
    back = _last_numbers(reads, i)
    had, left = _told_before(reads, i, need)
    if had and x['학점'] in left.values():  # '(교양 20 들었어 교양 몇 학점 남았어?) 14네'
        r['학점'] = [y for y in r['학점'] if y is not x]
    elif len(back) == 1 and (back[0]['상태'] != PAST or alone == 2 or x['학점'] * 2 >= back[0]['학점']):
        x.update({'구분': back[0]['구분'], '상태': back[0]['상태'], '때': back[0].get('때')})
        x.pop('구분 모름', None)
    else:
        if alone == 1:
            r['읽음'] = False
        return alone == 1
    r['읽음'] = True
    r['남은 말'] = ''
    return True


def _last_numbers(reads, i):
    """i번째 질문보다 앞에서 가장 가까이 학점을 말한 질문의 학점들."""
    return next((_numbers(q) for q in reversed(reads[:i]) if _numbers(q)), [])


def _continue_planned(reads, i):
    """'(교양 30 전공 60 들었어 → 지금 듣는게 전공 9야) 아 아니다 전공 12네'·'교양은 3이고' — 때·동사 없이 이어 말한 학점은 바로 앞에서 말하던 듣는·들을 학점이다.
    이미 들었다고 말한 학점보다 작을 때만(크면 그 학점을 고쳐 말한 것)."""
    r = reads[i]
    mine = _numbers(r)
    if (
        not mine
        or not all(x['상태'] == PAST and x.get('맨말') and x['구분'] for x in mine)
        or words.DONE_WORD.search(r['글'])
    ):
        return
    back = _last_numbers(reads, i)
    if not back or not all(y['상태'] in PLANNED for y in back):
        return
    old = {y['구분']: y['학점'] for q in reads[:i] for y in _numbers(q) if y['상태'] == PAST}
    fixing = bool(FIXING.match(r['글']) or re.search(r'아니다|아니네|아냐|정정|잘못', r['글']))
    recalling = bool(re.match(r'\s*(?:아|앗|참|아\s*참|아\s*맞다)[\s,.!~]+', r['글']))
    whole, kept = _term_load(reads, i, back)
    here = {x['구분'] for x in mine}
    load = _total(mine)
    others = Decimal(0) if whole is not None else _total(y for y in back if y['구분'] not in here)

    def is_planned(x):
        """들은 학점보다 작거나, 듣는 학점을 고쳐 말했거나, 총학점만 말한 뒤 '이번에 18학점 듣고 있어 → 전공은 12야'처럼 그 몫을 말했나."""
        area, n = x['구분'], x['학점']
        return (
            area in old
            and n < old[area]
            or fixing
            and any(y['구분'] == area for y in back)
            or whole is not None
            and set(old) == {None}
            and n * 2 <= old[None]
        )

    def is_taken(x):
        """'(교양 16 … 이번에 교양 3 듣는 중이야) 아니다 교양은 19야' — 이미 들은 16을 고쳐 말했나."""
        area, n = x['구분'], x['학점']
        return (
            area in old
            and (fixing and n * 2 > old[area] or recalling and n * 3 > old[area] * 2)
            and all(abs(n - old[area]) <= abs(n - y['학점']) for y in back if y['구분'] == area)
        )

    if (
        all(map(is_planned, mine))
        and not any(map(is_taken, mine))
        and load + others <= ONE_TERM
        and (whole is None or load <= whole)
    ):
        for x in mine:
            y = next((y for y in back if y['구분'] == x['구분']), back[0])
            x['상태'] = y['상태']
            x['때'] = y.get('때')
            x['이어 말함'] = True
    elif kept and whole is not None:
        r['읽음'] = False  # 나눠 말한 몫의 합이 듣는 학점을 넘음 — 무엇을 말한 것인지 모름


def _term_load(reads, i, back):
    """구분 없이 말한 듣는·들을 학점의 합에서 남은 몫 → (남은 몫 또는 None, 이미 나눠 말한 몫).
    '이번에 15학점 듣고 있어 → 전공은 9고 → 교양은 6'의 마지막 질문에서는 (6, 9)."""
    whole = next((y['학점'] for y in back if y['구분'] is None), None)
    kept = Decimal(0)
    if whole is not None or not all(y.get('이어 말함') for y in back):
        return whole, kept
    for q in reversed(reads[:i]):
        same = [y for y in _numbers(q) if y['상태'] == back[0]['상태']]
        total = next((y['학점'] for y in same if y['구분'] is None), None)
        if total is not None:
            return total - kept, kept
        if not same or not all(y.get('이어 말함') for y in same):
            break
        kept += _total(same)
    return None, kept


# ---------------- 합과 그 안의 몫 ----------------
def _shares(reads):
    """듣는·들을 학점의 합('이번 학기에 18학점 듣는데')에 이어 그 안의 구분별 학점('그중 전공은 12야')을 말한 것 — 몫은 합과 같은 때의 학점이고, 합에는 몫을 뺀 나머지만 남긴다(x['몫']).
    '그중' 없이 말했으면 이미 들었다고 말한 그 구분의 학점보다 작거나, 몫들의 합이 맞아떨어지거나, 합을 '…는데'로 이어 풀어 말한 때만."""
    rows = [(i, y) for i, r in enumerate(reads) for y in r['학점'] if y['상태'] not in (ASK, RULE)]
    for k, (_i, x) in enumerate(rows):
        if x['상태'] in (NOW, SET) and _can_share(x) and not x.get('몫'):
            if not _parts_before(reads, rows, k):
                _parts_after(reads, rows, k)
    for i, x in rows:
        if x.get('나머지 구분') and not x.get('몫'):
            reads[i]['읽음'] = False


def _can_share(x):
    return (
        x['상태'] not in (ASK, RULE)
        and x['학점'] is not None
        and not x.get('남의 말')
        and not x.get('더함')
        and not x.get('보탬')
    )


def _is_part_of(part, whole):
    """전공 12는 (구분 없는) 18학점의 몫, 전공필수 6은 전공 12의 몫."""
    return bool(part['구분']) and (whole['구분'] is None or INSIDE.get(part['구분']) == whole['구분'])


def _parts_before(reads, rows, k):
    """몫을 먼저 말하고 합을 말함('이번 학기에 전공 12 교양 6 총 18학점 들어'). 몫을 찾았으면 True."""
    i, x = rows[k]
    text = reads[i]['글']
    parts = []
    for j, y in reversed(rows[:k]):
        if (
            j != i
            or not _can_share(y)
            or not _is_part_of(y, x)
            or y['상태'] != x['상태']
            or words.FRAME.search(text[y['끝'] : x['자리']])
        ):
            break
        parts.append(y)
    share = _total(parts)
    if (
        not parts
        or share > x['학점']
        or share != x['학점']
        and not words.WHOLE_WORD.search(x['글자'] + text[parts[0]['끝'] : x['자리']])
    ):
        return False
    x['몫'] = share
    x['몫 구분'] = [y['구분'] for y in parts]
    return True


def _parts_after(reads, rows, k):
    """합을 말하고 몫을 이어 말함('이번에 15학점 듣고 있어 → 전공은 9고 → 교양은 6')."""
    i, x = rows[k]
    parts, at = _following_parts(rows, k)
    if not parts:
        return
    text = reads[i]['글']
    gap = text[x['끝'] : parts[0]['자리']] if at == i else reads[at]['글'][: parts[0]['자리']]
    share = _total(parts)
    if share > x['학점']:
        return

    def told_more(y):  # 이미 들었다고 말한 그 구분의 학점이 더 큼
        return any(
            z['상태'] == PAST and z['학점'] is not None and z['구분'] == y['구분'] and z['학점'] > y['학점']
            for _j, z in rows[:k]
        )

    if not (x.get('전체') or words.AMONG.search(gap)):
        if words.FRAME.search(gap) or words.ADD.search(gap + parts[0]['글자']):
            return
        if not (
            all(map(told_more, parts))
            or len(parts) > 1
            and share == x['학점']
            or at == i
            and re.search(r'데\S{0,1}\s*,?\s*$', gap)
            or all(y['상태'] == x['상태'] for y in parts)
        ):
            return
    for y in parts:
        y['상태'] = x['상태']
        y['때'] = x.get('때')
    x['몫'] = share
    x['몫 구분'] = [y['구분'] for y in parts]


def _following_parts(rows, k):
    """합 뒤에 이어 말한 몫들과 그 첫 몫이 나온 질문 → (몫들, 질문 번호)."""
    i, x = rows[k]
    parts = []
    first = last = None
    for j, y in rows[k + 1 :]:
        if first is None:
            first = last = j
        continues = parts and parts[-1].get('이어 말함') and y.get('이어 말함') and j == last + 1
        if (
            j != last
            and not continues
            or first > i + 1
            or not _can_share(y)
            or not _is_part_of(y, x)
            or not (y['상태'] == x['상태'] or y['상태'] == PAST and y.get('맨말'))
        ):
            break
        parts.append(y)
        last = j
    bare = lambda ys: ys and all(y['상태'] == PAST and y.get('맨말') for y in ys)
    if first == i + 1 and bare(parts) and not parts[-1].get('이어 말함'):
        # 다음 질문까지 나눠 말한 몫은 그 합이 꼭 맞을 때만
        more = [y for j, y in rows[k + 1 + len(parts) :] if j == first + 1]
        if (
            all(_can_share(y) and _is_part_of(y, x) for y in more)
            and bare(more)
            and _total(parts + more) == x['학점']
            and len({y['구분'] for y in parts + more}) == len(parts + more)
        ):
            parts += more
    return parts, first


def _move_outside_major(reads):
    """'전공 60 들었는데 9는 타과전공이야'·'전공 60 중에 타과전공이 9야' — 타 학과 전공은 자유선택이므로(담당자 77~78줄) 앞에서 말한 전공 학점에서 뺀다. '전공 60 들었고 타과전공 9 들었어'는 따로 말한 것."""
    for i, r in enumerate(reads):
        for y in r['학점']:
            if (
                y['구분'] != '자유선택'
                or y['상태'] != PAST
                or not y['학점']
                or not any(y['자리'] <= at <= y['끝'] + 4 for at in r.get('타과 전공') or [])
            ):
                continue
            taken = lambda z: z['상태'] == PAST and z['학점']
            major = next((z for z in reversed(r['학점']) if z['끝'] <= y['자리'] and taken(z)), None)
            gap = r['글'][major['끝'] : y['자리']] if major else r['글'][: y['자리']]
            if major is None and i and re.fullmatch(r'\s*(?:근데\s*)?(?:그\s*중에?|거기서|거기에서)(?:서)?\s*', gap):
                major = next((z for z in reversed(reads[i - 1]['학점']) if taken(z)), None)
            elif not words.OUT_OF.search(gap):
                major = None
            if (
                major
                and major['구분'] == '전공'
                and not major.get('더함')
                and not major.get('타과로 뺌')
                and major['학점'] > y['학점']
            ):
                major['타과로 뺌'] = (major['학점'], y['학점'])
                major['학점'] -= y['학점']


# ---------------- 대화 전체 ----------------
def state(turns, need):
    """지금까지 말한 것을 모아 → None(읽지 못했거나 셈할 것이 없음) 또는
    {'들음': {구분 또는 None: 학점}, '다 채움': [구분], '듣는': [(구분, 학점)], '들을': [(구분, 학점)], '목표': {구분: 학점}, '물음': 졸업까지 남은 학점을 물었나, '이어받음': 앞 질문에서 가져온 것이 있나, '학점 말': [...], '학기 수'}.
    같은 구분을 다시 말하면 나중 말이 맞다('교양 30 전공 50 들었는데 졸업까지…' → '아 전공은 60이야'). '교양 3학점 더 들었어'는 앞에서 말한 학점에 더한다."""
    turns = [str(x) for x in turns][-RECENT_TURNS:]
    if not turns:
        return None
    try:
        return _Count(turns, need).result()
    except _CannotCount:
        return None


class _CannotCount(Exception):
    """말한 학점을 한데 셈할 수 없음(읽지 못한 말이 있거나 서로 맞지 않음)."""


class _Count:
    """대화 하나를 셈하는 동안의 값. 이번 질문의 학점을 먼저 넣고, 앞 질문으로 거슬러 가며 빈 구분을 채운다."""

    def __init__(self, turns, need):
        self.turns, self.need = turns, need
        self.reads = [read(t, need) for t in turns]
        _name_bare(self.reads, need)
        _relate_to_earlier(self.reads, need)
        self.current = self.reads[-1]
        # 말한 학점
        self.taken = {}  # {구분 또는 None(총학점): 들은 학점}
        self.said_at = {}  # 그 학점을 말한 질문의 번호
        self.full = []  # 다 채웠다고 한 구분
        self.now, self.planned = [], []  # 듣는·들을 학점 (구분, 학점, 때 …)
        self.goal = {}
        self.added = []  # '3학점 더 들었어' (구분, 학점, 질문 번호)
        self.after = []  # '이번 학기 끝나면 108학점' (구분, 학점, 질문 번호, 때)
        self.settled = set()  # 뒤에서 고쳐 말해 앞 질문의 듣는·들을 학점을 쓰지 않을 구분
        self.adds_to_plan = bool(words.ADD.search(self.current['글']))
        # 물은 것
        self.new = _own(self.current)  # 이번 질문에서 말한 학점
        self.asks_left = asks_left(self.current)
        self.asks_rest = asks_rest(self.current)
        self.target = []  # 물은 구분
        # 앞 질문으로 거슬러 가며
        self.asked = self.asks_left  # 졸업까지 남은 학점을 물었나
        self.maybe_asked = self.asks_rest  # 말한 것이 졸업까지 셈할 만하면 물은 것으로 칠 말이 있었나
        self.asked_before = []  # 앞 질문이 물은 구분
        self.interrupted = False  # 사이에 다른 것을 물었나
        self.others = None  # 이어 온 학점이 남의 이야기인가
        self.earlier = []  # 앞 질문에서 가져온 학점 말
        self.inherited = False
        self.terms = self.current.get('학기 수')

    def result(self):
        cur = self.current
        if not cur['읽음'] or cur.get('남을 물음') or self._of_others(cur) and len(self.turns) > 1:
            raise _CannotCount
        self._supposed_more()
        asks_split = bool(SPLIT.search(cur['글'])) and not any(
            x['구분'] in ('최소전공', '심화전공') for x in cur['학점']
        )
        asks_enough = self._find_target(asks_split)
        # '(졸업까지 몇 학점 남았어?) 그중 전공은 몇 학점 더 들어야 해?'·'확대교양이 10학점인데 괜찮은 건가요?' — 졸업까지의 합을 이어 물은 것이 아님
        asks_other = not self.asks_left and (
            bool(self.target) or bool(re.search(r'괜찮|상관\s*없|문제\s*(?:없|되|돼|될)', cur['남은 말']))
        )
        self._put(self.new, len(self.turns) - 1)
        for at in range(len(self.turns) - 2, -1, -1):
            if not self._look_back(at):
                break
        self._add_more_taken()
        self._add_after()
        studying = self.now or self.planned
        if asks_enough and not studying:
            raise _CannotCount  # 듣는·들을 학점이 없으면 비교 행으로 충분함
        if not self.taken and not self.full or cur.get('앞의 것') and not studying:
            raise _CannotCount  # '그거'가 가리키는 학점을 모름
        self._find_implied_target()
        return self._summary(asks_enough, asks_other)

    def _summary(self, asks_enough, asks_other):
        cur, told = self.current, self.earlier + self.new
        return {
            '들음': self.taken,
            '다 채움': self.full,
            '듣는': [x[:2] for x in self.now],
            '들을': [x[:2] for x in self.planned],
            '목표': self.goal,
            '물음': (self.asked or self.maybe_asked and self._covers_graduation()) and not asks_other,
            '이어 말함': any(x.get('이어 말함') for x in cur['학점']),
            '이어받음': self.inherited,
            '학점 말': told,
            '학기 수': self.terms if cur['한 학기에'] else None,
            '몫 구분': sorted({a for x in told for a in x.get('몫 구분') or [] if x['학점'] != x.get('몫')}),
            '몫 나머지': sum(
                (
                    x['학점'] - x['몫']
                    for x in told
                    if x.get('몫') and not x.get('나머지 구분') and x['상태'] in (NOW, SET)
                ),
                Decimal(0),
            ),
            '나머지 다 함': self._rest_done(),
            '다 채웠는지': asks_enough
            or bool(self.target and (self.now or self.planned) and words.DONE_ASK.search(cur['글'])),
            '물은 구분': self.target,
            '바꿔 셈': bool(self.added or self.after)
            or any(r.get('합쳐 말함') for r in self.reads)
            or any(x['상태'] == SHORT for x in told),
        }

    # ---------------- 이번 질문 ----------------
    def _supposed_more(self):
        """'(전공 60 들었어) 전공 9학점이면?' — 앞에서 말한 학점보다 훨씬 작으면 더 들을 때의 가정."""
        if len(self.turns) < 2 or len(self.new) != 1:
            return
        x = self.new[0]
        if not x.get('이면') or x['상태'] != PAST or not x['구분']:
            return
        old = next(
            (
                y['학점']
                for r in reversed(self.reads[:-1])
                for y in _own(r)
                if y['구분'] == x['구분'] and y['상태'] == PAST and y['학점'] is not None
            ),
            None,
        )
        if old is None or x['학점'] >= old:
            return
        need = self.need.get(x['구분'])
        if x['학점'] * 2 > old or need is None or old + x['학점'] > need:
            raise _CannotCount
        x['상태'] = IF

    def _find_target(self, asks_split):
        """물은 구분을 정한다. '교양은 다 채운 거지?'처럼 채웠는지만 물었으면 True, 셈할 거리가 없으면 _CannotCount."""
        cur = self.current
        if not OTHER_ASK.search(cur['묻는 말']):
            self.target = _areas_asked(cur['묻는 말'])
        if self.new:
            return False
        asks_total = self.asks_left or self.asks_rest or asks_split
        enough = list(
            dict.fromkeys(x['구분'] for x in cur['학점'] if x['상태'] == ASK and x['학점'] is None and x['구분'])
        )
        if enough and len(enough) == len(cur['학점']) and not asks_total:
            self.target = self.target or enough
            return True
        if not (asks_total or self.target) or any(x['상태'] == ASK for x in cur['학점']):
            raise _CannotCount
        return False

    def _find_implied_target(self):
        """구분을 말하지 않고 '얼마나 남았어?'라고 물었을 때 가리키는 구분."""
        cur, asked = self.current, self.current['묻는 말']
        if self.target or self._covers_graduation():
            return
        if not self.asks_left and (not asked.strip() or self.asks_rest and re.search(r'몇|얼마|얼만|학점', asked)):
            only_one = self.asks_rest and len(self.taken) == 1 and None not in self.taken
            self.target = [a for a in self.asked_before if a in self.taken] or (list(self.taken) if only_one else [])
        if (
            not self.target
            and cur['한 학기에']
            and self.terms
            and self.new
            and all(x['상태'] == SHORT and x['구분'] for x in self.new)
        ):
            self.target = [x['구분'] for x in self.new]  # '전공 18학점 남았는데 두 학기면 한 학기에 몇 학점씩?'

    # ---------------- 앞 질문 ----------------
    @staticmethod
    def _of_others(r):
        return bool(words.PERSON.search(r['글'])) and not r.get('나눔')

    def _look_back(self, at):
        """앞 질문 하나에서 말한 학점을 가져온다. 더 앞은 볼 필요가 없으면 False."""
        r, cur = self.reads[at], self.current
        items = _own(r)
        if cur['한 학기에'] and not self.terms:
            self.terms = r.get('학기 수')
        if not self.target and not self.asked_before and not self.interrupted and not OTHER_ASK.search(r['묻는 말']):
            self.asked_before = _areas_asked(r['묻는 말'])
        if all(x['상태'] == UNK for x in items):
            return self._pass_question(r, items)
        of_others = self._of_others(r)
        if r.get('남을 물음') or self.others is not None and of_others != self.others:
            return False  # 친구 이야기와 내 이야기를 섞지 않음
        if of_others and words.ME.search(cur['글']):
            # '(친구가 … 졸업까지 몇 학점 남아?) 나는 전공 50학점인데?' — 물은 것만 잇는다
            self.asked = self.asked or asks_left(r) and not self.interrupted
            return False
        if not r['읽음'] or not self._can_continue():
            return self._stop_if_covered()
        if self.interrupted:
            items = [x for x in items if x['상태'] not in (IF, GOAL)]
        self._put(items, at)
        self.others = of_others
        self.asked = self.asked or (asks_left(r) or asks_rest(r) and _covers(items)) and not self.interrupted
        self.inherited = self.inherited or bool(items)
        self.earlier = items + self.earlier
        return True

    def _pass_question(self, r, items):
        """자기 학점을 말하지 않은 앞 질문 — 무엇을 물었는지만 본다. 더 앞을 볼 필요가 없으면 False."""
        text, asked = r['글'], r['묻는 말']
        if not r['읽음'] and words.LOOSE_CREDIT.search(r['남은 말']):
            return self._stop_if_covered()  # '나 지금 60인데'처럼 무엇의 학점인지 읽지 못한 수
        if (
            not r['읽음']
            and '?' not in text
            and not asked.strip()
            and not re.search(r'추천|알려|보여|골라|찾아|짜|과목|수업|강의|있|열리|궁금|부탁', text)
            and any(x['상태'] == UNK and x['구분'] and (x['학점'] or 0) >= 10 for x in items)
        ):
            return self._stop_if_covered()  # 학점을 말했는데 읽지 못함 — 빼고 셈하면 틀린 값이 된다
        if any(x['상태'] == ASK for x in r['학점']) and r['읽음'] and not self.taken:
            return True
        if not self._can_continue():
            return True
        if not words.PERSON.search(text):
            if asks_left(r):
                self.asked = self.asked or not self.interrupted
                return True
            if asks_rest(r):
                self.maybe_asked = self.maybe_asked or not self.interrupted
                return True
        if (
            not asked.strip()
            and '?' not in text
            and len(text.strip()) <= 20
            and (r.get('되받음') or not re.search(r'\d', text))
            and not re.search(r'추천|알려|보여|골라|찾아|짜|말해|설명|정리|과목|수업|강의|있|열리|궁금|부탁', text)
        ):
            return True  # '아 그렇구나'·'40이구나' — 맞장구는 앞 질문을 끊지 않음
        if not self.asks_left and not ((self.asks_rest or self.target) and not self.new):
            return False
        self.interrupted = True  # 사이에 다른 것을 물었어도, 지금 '졸업까지'를 물으면 앞에서 말한 학점을 씀
        return True

    def _stop_if_covered(self):
        """읽지 못한 질문을 만났을 때 — 이미 졸업까지 셈할 만큼 모았으면 여기서 멈추고, 아니면 셈하지 않는다."""
        if self._covers_graduation() and not self.added:
            return False
        raise _CannotCount

    def _can_continue(self):
        """이번 질문에 앞에서 말한 학점과 한데 셈해도 되는 군말만 남았는가('만약 …한 학생이라면'은 다른 사람 이야기)."""
        left = SPLIT.sub(' ', self.current['남은 말'])
        return not (
            words.SHIFT.search(left) or OTHER_ASK.search(left) or AREAS.search(left) or words.LOOSE_NUMBER.search(left)
        )

    # ---------------- 모으기 ----------------
    def _rest_done(self):
        """말하지 않은 구분은 모두 채웠다고 말했나 → '말함'('나머지는 다 했어') | '만'('전선만 12학점 남았어') | ''."""
        if any(r.get('나머지 다 함') for r in self.reads):
            return '말함'
        short = [x for r in self.reads for x in _own(r) if x['상태'] == SHORT]
        areas = {x['구분'] for x in short}
        if (
            short
            and short[-1].get('만')
            and all(
                a in areas or v is None or self.need.get(a) is None or v >= self.need[a] for a, v in self.taken.items()
            )
        ):
            return '만'  # '교양 4학점만 더 들으면 되고 전공은 18학점 남았어'·'… 전공은 60 들었어'의 '만'은 그 학점만
        return ''

    def _covers_graduation(self):
        """앞 질문을 더 보지 않아도 졸업까지 셈할 수 있나."""
        told = set(self.taken) | set(self.full)
        return bool(told and self._rest_done()) or _covers_all(told)

    def _put(self, items, at):
        """한 질문에서 말한 것을 합친다. 뒤(가까운) 질문이 먼저 들어가 있고, 앞 질문의 것은 비어 있는 구분만 채운다. 한데 셈할 수 없으면 _CannotCount."""
        planned = [
            dict(x, 학점=x['학점'] - x['몫'], 구분=x.get('나머지 구분') or x['구분']) if x.get('몫') else x
            for x in items
            if x['상태'] in PLANNED and x['학점'] != x.get('몫')
        ]
        is_current = at == len(self.turns) - 1
        taken, full = self._taken_in(items, planned, at)
        if not is_current:
            taken, full = self._fill_gaps(taken, full)
        elif not _adds_up(taken):
            raise _CannotCount
        for area in taken:
            self.said_at[area] = at
        self.taken = {**taken, **self.taken}
        self.full = [a for a in full if a not in self.full and a not in self.taken] + self.full
        self._put_planned(items, planned, at, is_current)

    def _taken_in(self, items, planned, at):
        """한 질문에서 말한 들은 학점 → ({구분: 학점}, [다 채운 구분])."""
        need, taken, full = self.need, {}, []
        for x in items:
            area, n = x['구분'], x['학점']
            if x['상태'] == PAST and n is None:
                full.append(area)
            elif x['상태'] == PAST and x.get('더함'):
                self.added.append((area, n, at))
            elif x['상태'] == AFTER:
                self.after.append((area, n, at, x['때']))
            elif x['상태'] == PAST:
                if area in taken and taken[area] != n:
                    raise _CannotCount
                taken[area] = n
            elif x['상태'] == SHORT:
                if need.get(area) is None or n > need[area] or area in taken and taken[area] != need[area] - n:
                    raise _CannotCount
                taken[area] = need[area] - n
            elif x['상태'] == SUM:  # 듣는 학점까지 더한 합
                inside = _total(y for y in planned if y['자리'] < x['자리'] and (area is None or y['구분'] == area))
                if area in taken:
                    if taken[area] + inside != n:
                        raise _CannotCount
                    continue
                if not inside or inside > n:
                    raise _CannotCount
                taken[area] = n - inside
        return taken, full

    def _fill_gaps(self, taken, full):
        """앞 질문에서 말한 들은 학점 가운데 아직 비어 있는 구분만 남긴다."""
        told = set(self.taken) | set(self.full)
        if None in self.taken:
            taken, full = {}, []  # 합계를 새로 말함
        elif told and None in taken:
            fits = _adds_up({**taken, **self.taken})
            if self._covers_graduation():
                # '나 총 98학점 들었어 → 그중 전공 50이고 교양은 36이야' — 서로 맞으면 총학점도 함께 둠(나머지는 자유선택)
                if self.full or '자유선택' in self.taken or not fits:
                    taken.pop(None)
            elif self.full or not fits:
                raise _CannotCount  # 앞에서 말한 합계와 구분별 학점이 서로 맞지 않음
        both_majors = {'전공필수', '전공선택'} <= told
        taken = {a: n for a, n in taken.items() if a not in told and not (a == '전공' and both_majors)}
        return taken, full

    def _put_planned(self, items, planned, at, is_current):
        """듣는·들을 학점과 목표('전공 70학점까지 채우면')를 합친다."""
        now = [(x['구분'], x['학점'], x['때']) for x in planned if x['상태'] == NOW]
        later = [(x['구분'], x['학점'], x['때'], x['상태']) for x in planned if x['상태'] != NOW]
        now = [x for x in now if x[0] not in self.settled]
        later = [x for x in later if x[0] not in self.settled]
        if FIXING.match(self.turns[at]) and planned:
            self.settled.update(x['구분'] for x in planned)
        goal = {x['구분']: x['학점'] for x in items if x['상태'] == GOAL}
        if is_current:
            self.now, self.planned, self.goal = now, later, goal
            return
        for x in now:
            self._put_now(x)
        keep = [x for x in later if self._still_planned(x)]
        self.planned = [
            x for x in keep if self.adds_to_plan or not any(x[:2] == y[:2] for y in self.planned)
        ] + self.planned
        if not self.planned and not self.goal:
            self.goal = goal

    def _put_now(self, x):
        same = [y for y in self.now if y[0] == x[0]]
        if same and not self.adds_to_plan:
            repeated = any(y[1] == x[1] for y in same)  # 같은 말을 다시 함
            says_more = '더' in self.current['글'] and any(y['상태'] in PLANNED for y in self.current['학점'])
            if not repeated and says_more:
                raise _CannotCount
            return
        self.now = [x] + self.now

    def _still_planned(self, x):
        """앞 질문의 들을 학점을 이어 쓰는가 — 가정('전공 9 들으면')은 뒤에서 새로 가정하지 않았을 때만."""
        _area, _n, when, status = x
        return (
            status == SET
            or not self.planned
            and not self.goal
            or self.adds_to_plan
            or when == 'now'
            and any(y[2] == 'next' for y in self.planned)
        )

    def _add_more_taken(self):
        """'교양 3학점 더 들었어' — 그보다 앞에서(또는 함께) 말한 학점에 더한다."""
        taken = self.taken
        for area, n, at in self.added:
            if area is None and None not in taken and len(taken) == 1 and not self.full:
                area = next(iter(taken))  # '(교양 24학점 들었어) 아 3학점 더 들었다'
            hit = False
            for key in {area, None}:
                if key in taken and self.said_at[key] <= at:
                    taken[key] += n
                    hit = True
            if any(v < 0 for v in taken.values()):
                raise _CannotCount
            if not hit and area not in self.full and area not in taken:
                raise _CannotCount  # 무엇에 더하는지 모름

    def _add_after(self):
        """'지금 90학점인데 이번 학기 끝나면 108학점이야' — 들은 학점과의 차이가 듣는 학점."""
        for area, n, at, when in self.after:
            base = self._taken_of(area)
            if base is None:
                if area in self.full or None in self.taken:
                    raise _CannotCount
                self.taken[area] = n
                self.said_at[area] = at
            elif n < base:
                raise _CannotCount
            elif n > base:
                (self.now if when == 'now' else self.planned).append((area, n - base, when, NOW))

    def _taken_of(self, area):
        """그 구분의 들은 학점. 총학점(None)을 말하지 않았으면 구분별 학점의 합(다 말했을 때만), 모르면 None."""
        taken = self.taken
        if area in taken:
            return taken[area]
        if area is None and taken and self._covers_graduation() and not self.full:
            return _sum_of_areas(taken)
        return None


def _relate_to_earlier(reads, need):
    """'교양 3학점도 들었어'·'전공 3학점 덜 들었어' — 앞에서 같은 구분을 말했으면 그 학점에 더하거나 뺀다."""
    for i, r in enumerate(reads):
        for x in r['학점']:
            area, n = x['구분'], x['학점']
            old = next(
                (
                    y['학점']
                    for q in reversed(reads[:i])
                    for y in q['학점']
                    if y['구분'] == area and y['상태'] == PAST and y['학점'] is not None and not y.get('남의 말')
                ),
                None,
            )
            if old is None or n is None:
                continue
            if x.get('도') and x['상태'] == PAST and n <= old:
                x['더함'] = True
            elif x.get('덜') and x['상태'] == SHORT:
                x.update({'상태': PAST, '학점': -n, '더함': True, '뺌': True})
            elif x['상태'] == SHORT and need.get(area) is not None and need[area] - n != old:
                r['읽음'] = False  # 앞에서 말한 학점과 맞지 않는 '남은 학점'


def _covers_all(areas):
    """총학점이거나, 교양과 전공을 모두 담았나."""
    return None in areas or '교양' in areas and ('전공' in areas or {'전공필수', '전공선택'} <= areas)


def _covers(items):
    """한 질문에서 말한 것이 총학점이거나 교양과 전공(전공필수만 말한 것도)을 모두 담았나."""
    areas = {x['구분'] for x in items}
    return None in areas or '교양' in areas and bool({'전공', '전공필수'} & areas)


def _sum_of_areas(taken):
    """구분별 학점의 합(전공을 말했으면 그 안의 전공필수·전공선택은 겹치지 않게 뺀다)."""
    return sum(
        (n for a, n in taken.items() if a and not (a in ('전공필수', '전공선택') and '전공' in taken)), Decimal(0)
    )


def _adds_up(taken):
    """총학점과 그 안의 구분별 학점이 서로 맞나('99학점 들었고 그중에 전공이 60')."""
    if None not in taken or len(taken) == 1:
        return True
    known = {None, '교양', '전공', '자유선택', '전공필수', '전공선택'}
    return _sum_of_areas(taken) <= taken[None] and not set(taken) - known


# ---------------- 고르기가 옮긴 숫자 ----------------
def aside(x, turns, need=None):
    """이 학점이 지금까지 들은 학점이 아니라 그 일부나 뺄 것인가('전공 3학점 빼면?'·'(교양 24학점 들었어) 계절학기에 교양 3학점 들었어') — 기준과 견줄 수가 아님."""
    if x.get('뺌'):
        return True
    if x['상태'] not in (PART, UNK) and not x.get('안 읽음'):
        return False
    reads = [read(t, need) for t in turns]
    _name_bare(reads, need or {})
    told = [(r, y) for r in reads for y in r['학점']]
    same_area = [y for _r, y in told if y['상태'] == PAST and y['구분'] == x['구분'] and y['학점'] is not None]
    if x['상태'] == PAST and x['학점'] is not None:
        # '전공 60이야'처럼 잘라 말했고 앞에서 말한 학점이 그 두 배에 못 미치면 고쳐 말한 총량
        flat = any(
            words.IS_SO.match(r['글'], y['끝']) for r, y in told if y['글자'] == x['글자'] and y['학점'] == x['학점']
        )
        if flat and any(y['학점'] < 2 * x['학점'] for y in same_area if y['글자'] != x['글자']):
            return False
    return any(y['학점'] > x['학점'] for y in same_area)


def find(quote, turns, need=None):
    """고르기가 옮긴 숫자 원문이 가리키는 학점 말(가까운 질문부터) — 찾지 못하면 None."""
    quoted = _tight(unicodedata.normalize('NFKC', str(quote or '')))
    if not re.search(r'\d', quoted):
        return None
    turns = [str(x) for x in turns]
    reads = [read(t, need) for t in turns]
    _name_bare(reads, need or {})
    for text, r in reversed(list(zip(turns, reads))):
        for x in r['학점']:
            said = _tight(x['글자'])
            if (
                x['학점'] is not None
                and (quoted in said or said in quoted)
                and _last_number(quoted) == _last_number(said)
            ):
                found = dict(x)
                if not r['읽음']:
                    found['안 읽음'] = True
                if words.PERSON.search(text) and not r.get('나눔'):
                    found['남의 말'] = True
                return found
            if (
                x.get('고치기 전') is not None
                and quoted in _tight(unicodedata.normalize('NFKC', text))
                and Decimal(_last_number(quoted)[0]) == x['고치기 전']
            ):  # '전공 78 아니고 75야?'의 78
                return {**x, '학점': x['고치기 전'], '고친 말': True}
    return None


def _tight(text):
    return re.sub(r'\s', '', text)


def _last_number(text):
    return re.findall(r'\d+(?:\.\d+)?', text)[-1:]
