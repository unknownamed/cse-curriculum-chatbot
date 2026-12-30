"""여러 요건을 함께 셈하거나 견주는 본인 질문의 값을 만든다. 모델 없음.

'전공 12학점이랑 교양 3학점 더 들으면 총 몇 학점 돼?', '전공이랑 교양 합쳐서 몇 학점 남았어?', '교양 앞으로 몇 학점까지 더 인정돼?',
'이번 학기 끝나면 몇 학점이야?'처럼 요건 하나의 값만으로는 답이 되지 않는 질문을 맡는다. 들어오는 곳은 extra이고,
앞 질문의 셈에 이어 묻는 말은 carried·followed가 맡는다. 결과는 작성 입력에 더할 칸 하나다.
모델이 암산한 수는 근거에 없는 수라 검사에 막히므로 합과 차를 여기서 낸다. 질문의 말을 다 읽지 못하면 아무것도 붙이지 않는다.
이 파일의 정규식을 course_lists·ratios 등이 불리는 때에 쓰므로, 그 파일들은 여기 맨 위에서 부르지 않고 함수 안에서 부른다."""

import re
from dataclasses import dataclass
from decimal import Decimal

from . import requirement_values
from . import judging

CARRY = '앞에서 말한 대로 더 들으면'
_MORE_EACH_KEY = '말한 학점을 구분마다 더 들었을 때'

# ── 질문에서 읽는 말 ──

# 구분 이름: (이름, 정규식, 요건 이름)
_FREE = ('자유선택', r'(?:자유|일반)\s*선택|자선(?![가-힣]*\s*사업)|졸업\s*잔여', '졸업 잔여학점')
# '전공 교양 잔여 다 합치면'의 잔여는 교양 잔여학점이 아니다
_GE_REST = (
    '교양 잔여학점',
    r'(?<!전공)(?<!전공\s)교양\s*(?:의\s*)?잔여',
    '교양 잔여학점',
)
_WORD = r'(?:교양\s*잔여(?:\s*학점)?|전공\s*필수|전필|전공\s*선택|전선|기초\s*교양|기교|균형\s*교양|균교|확대\s*교양|확교|(?:자유|일반)\s*선택|자선|(?:졸업\s*)?잔여(?:\s*학점)?|전공|교양)'
_LIST = r'%s(?:\s*(?:학점|과목|요건)?\s*(?:이랑|랑|하고|과|와|,|·|및)?\s*%s)*' % (
    _WORD,
    _WORD,
)
# 큰 구분 안에 들어 있는 작은 구분
OVER = {'전공': {'전공필수', '전공선택'}, '교양': {'기초교양', '균형교양', '확대교양', '교양 잔여학점'}}
_SUBS = {'교양 학점': ('기초교양 학점', '균형교양 학점'), '전공 학점': ('전공필수 학점', '전공선택 학점')}
# 가정하는 말: '…들으면', '전공 다 채웠다고 치면'
_IF = r'(?:들으면|들어도|듣는다면|들었을\s*때|이수하면|이수한다면|채우면|채운다면|따면|딴다면|신청하면|수강하면|추가하면|취득하면)'
_SUPPOSE = r'(?:채웠|들었|이수했|끝냈|맞췄|땄|채운|들은|이수한|끝낸|딴)\S{0,2}\s*(?:걸로|거로|것으로|셈)?\s*(?:치면|하면|보면|가정하면|생각하면|쳐도|칠\s*때|치고)'
# 남은 것·합·견주기
_LEFT = re.compile(r'남은|남았|남아|남지|남음|부족|모자|더\s*(?:들어야|필요|채워야|이수해야)|(?:들어|채워)야')
_JOIN = re.compile(r'합쳐|합치|합하|합해|합산|합계|총합|더하면|더해|더한|다\s*해서|통틀어|토탈|총\s*(?:몇|얼마)')
_MORE = re.compile(
    r'(?:뭐|무엇|어느|어떤|뭘|어디)\S{0,3}\s*(?:\S+\s+){0,2}?(?:더|많이|급|부족|모자)|(?:중|가운데)\S{0,2}\s*(?:\S+\s+){0,2}?(?:급|부족|많이|모자|덜)|보다\s*(?:더\s*)?(?:많이\s*)?(?:급|부족|남|모자)|덜\s*(?:채|들)|더\s*많이\s*(?:남|모자|부족)'
)
# '절반은 넘었어?'·'몇 퍼야'·'달성률'
_SHARE = re.compile(
    r'절반|(?<![가-힣])반(?:은|을|이나|이상|도|\s*넘)(?=\s|$|[가-힣])|\d\s*분의\s*\d|몇\s*(?:퍼센트|프로(?![그젝세필])|퍼(?![즐스펙블팩])|%)|퍼센트|비율|비중|(?:달성|이수|진행|진척|충족)\s*(?:률|율|도(?=\s*(?:가|는|은|를|좀|몇|얼마|알려|어느|[?？]|$)))'
)
# 이 셈들이 맡지 않는 말
_OTHER = re.compile(r'평점|평균|성적|등수|상위|재수강|추천|장학|친구|선배|후배|빼고|빼면|말고|제외')
_NUM = {'한': 1, '하나': 1, '두': 2, '둘': 2, '세': 3, '셋': 3, '네': 4, '넷': 4, '다섯': 5, '여섯': 6}
# '이번 학기 끝나면 전공만 들으면 돼?'
_ENDS = re.compile(r'학기\S{0,2}\s*(?:다\s*)?(?:끝|마치|지나|다니|보내|까지)')
# '이번 학기까지'·'지금 듣는 거 포함하면': 지금 듣는 과목까지 셈한 값을 물은 말
_THRU = re.compile(
    r'(?:이번|요번)\s*학기\S{0,3}\s*(?:(?:듣는\s*|수강\s*중인\s*|듣고\s*있는\s*|(?:이수|수강)\s*(?:예정인?|중인?)\s*|이수할\s*)?(?:거|것|과목|학점)\S{0,2}\s*)?(?:까지|끝|마치|포함|합치|합쳐|더하|더해|넣)|(?:(?:지금|현재|이번에|요번에|이번\s*학기에?)\s*(?:듣는|수강\s*중인)|수강\s*중인)\s*(?:거|것|과목)\S{0,2}\s*(?:까지|포함|합|다|모두|넣|더)|듣고\s*있는\s*(?:거|것|과목)\S{0,2}\s*(?:까지|포함|합|다|모두|넣|더)'
)
# '다음 학기에'·'이번 학기 끝나고': 지금 듣는 과목을 마친 뒤의 일
_AFTER_NOW = re.compile(
    r'(?:다다음|다음|담)\s*학기|(?:막|마지막)\s*학기|(?<!이번\s)(?<!이번)(?<!지금\s)(?:여름|겨울)\s*(?:방학|계절|학기|에)|(?<!이번\s)(?<!이번)(?<!지금\s)(?<!여름\s)(?<!겨울\s)계절\s*(?:학기|에)|내년|(?:(?:이번|요번)\s*학기\S{0,3}|(?:지금|현재|이번에)\s*(?:듣는|수강\s*중인|듣고\s*있는)\s*(?:거|것|과목)\S{0,3})\s*(?:(?:다|모두|전부|무사히|잘)\s*)*(?:듣|들은|끝|마치|마친|통과|이수|지나)\S{0,3}(?:고|서|면|\s*(?:뒤|후|다음))|종강\S{0,3}\s*(?:고|뒤|후|면)'
)
# '이번 학기 끝나면'·'이번 학기 과목 다 통과하면'
_TERM_OVER = re.compile(
    r'(?:이번|요번)\s*학기\S{0,3}\s*(?:(?:듣는|수강\s*중인|듣고\s*있는)?\s*(?:거|것|과목)\S{0,2}\s*)?(?:(?:다|모두|전부|싹|무사히|잘)\s*)*(?:끝나|끝내|끝마치|마치|지나|듣고\s*나|들으|이수하|통과하|패스하|따|합치|더하|포함하|하)\S{0,3}면|종강\S{0,3}면|(?:다|모두|전부|싹)\s*(?:통과|패스|붙|합격|따)\S{0,3}면|(?:이번|요번)\s*학기\S{0,3}?\s*(?:거|것|과목)?\S{0,1}\s*까지|(?:지금|현재|이번에)\s*듣는\s*(?:거|것|과목)\S{0,2}\s*(?:(?:다|모두|전부|싹|까지)\s*)*(?:끝나|끝내|마치|들으|이수하|통과하|패스하|따|합치|더하|포함하|하)\S{0,3}면'
)
# '2026학년도 컴퓨터공학과 학생이 이수한'의 연도는 들은 때가 아니다
_PROFILE = re.compile(
    r'20\d\d\s*학번|20\d\d\s*(?:학년도|년도?)(?:(?!에)\S{0,2}(?=\s*(?:컴퓨터공학과|컴공|교육\s*과정|기준|단일\s*전공|입학|신입|학생|자료|재학))|에(?=\s*(?:입학|신입|재학)))|(?:입학|1\s*학년)\S{0,3}\s*(?:부터|이후)\s*(?:지금|현재|여태)?\s*(?:까지)?|(?:현재|지금)\s*[1-4]\s*학년(?:인|이|에\s*재학)?|[1-4]\s*학년\s*(?:재학생|학생|에\s*재학)'
)


def _kinds(q):
    """글에 말한 구분 → [(이름, 요건 이름)]. '전공이랑 교양' → [('전공', '전공 학점'), ('교양', '교양 학점')]."""
    from .course_lists import _KINDS

    q = re.sub(r'(?:단일|복수|이중|타|다|부)\s*전공|전공\s*(?:기초|탐색)', ' ', q)
    rest = re.search(_GE_REST[1] + r'(?:\s*학점)?', q)
    if rest:  # '교양 잔여학점'의 '교양'을 교양으로 또 읽지 않게 지운다
        q = q[: rest.start()] + ' ' * (rest.end() - rest.start()) + q[rest.end() :]
    got = [(name, item) for name, pattern, item in (*_KINDS, _FREE) if re.search(pattern, q)]
    if rest:
        got.append((_GE_REST[0], _GE_REST[2]))
    names = {name for name, _item in got}
    if (  # '전공 교양 잔여 다 합치면'의 잔여는 졸업 잔여학점
        '잔여' in q
        and _FREE[0] not in names
        and (q.strip().startswith('잔여') or {'전공', '교양'} <= names)
        and not re.search(r'(?:이랑|랑|하고|과|와)\s*(?:전공|교양)\s*(?:의\s*)?잔여', q)
    ):
        got.append((_FREE[0], _FREE[2]))
    return got


def _said(user):
    """질문에 말한 구분, 질문에 없으면('둘이 합치면 몇 학점 남았어?', '그거 몇 퍼센트야') 질문 풀이에 적힌 구분."""
    return _kinds(str(user.get('질문') or '')) or _kinds(str(user.get('질문 풀이') or ''))


def _apart(kinds):
    """겹치지 않는 구분 둘 이상인가 — '전공이랑 전필'은 합할 수 없다."""
    names = {n for n, _i in kinds}
    return len(kinds) > 1 and not any(big in names and small & names for big, small in OVER.items())


def _thru(user):
    """지금 듣는 과목까지 셈한 값을 물었는가."""
    return bool(_THRU.search('%s %s' % (user.get('질문') or '', user.get('질문 풀이') or '')))


def later(user):
    """지금 듣는 과목을 마친 뒤의 값을 물었는가('이번 학기 끝나고 18학점 더 들으면')."""
    return bool(_AFTER_NOW.search(str(user.get('질문') or ''))) or _thru(user)


def _part_of(q):
    """질문이 견주라고 한 몫 — '절반' (1, 2), '3분의 2' (2, 3). 없으면 None."""
    part = re.search(r'(\d)\s*분의\s*(\d)', q)
    return (
        (int(part[2]), int(part[1]))
        if part and int(part[1])
        else (1, 2) if re.search(r'절반|(?<![가-힣])반', q) else None
    )


# ── 판정 결과에서 읽는 값 ──


def _n(v):
    return judging._num(v)


def _rows(result):
    """요건 이름 → 판정 줄."""
    return {r['요건']: r for r in result.get('요건별') or []}


def _std(row):
    """그 줄의 기준 학점."""
    m = re.search(r'\d+', str((row or {}).get('기준') or ''))
    return int(m[0]) if m else None


def _need(result, item):
    """(합계에서 모자란 학점, 그 안의 요건까지 채우는 최소 학점). 기준 줄이 없는 구분이면 None."""
    row = _rows(result).get(item)
    if not row or not item.endswith('학점'):
        return None
    lack = row.get('부족') or 0
    least = (result.get('구분마다 더 들어야 하는 최소 학점') or {}).get(item) or 0
    if item == '졸업 잔여학점':
        return lack, least  # 다른 요건을 채우며 넘칠 몫까지 뺀 값이라 lack보다 작을 수 있다
    return lack, max(lack, least)


def _block(result, item):
    """요건 줄 가운데 그 요건과 그 안의 요건들(줄의 순서가 곧 묶음)."""
    names = [r['요건'] for r in result.get('요건별') or []]
    next_blocks = {
        '교양 학점': ('전공 학점',),
        '전공 학점': ('졸업 잔여학점',),
        '기초교양 학점': ('균형교양 학점',),
        '균형교양 학점': ('교양 잔여학점',),
        '전공필수 학점': ('전공선택 학점',),
    }.get(item, ())
    if item not in names:
        return []
    start = names.index(item)
    end = next(
        (k for k in range(start + 1, len(names)) if names[k] in next_blocks), len(names) if next_blocks else start + 1
    )
    return names[start:end]


def _credit_cap(kg):
    """졸업학점으로 인정되는 교양의 상한. 자료에 없으면 None."""
    node = kg.by_role('credit_cap')
    return kg.nodes[node]['attrs'].get('value') if node else None


def _zero_credit_names(kg):
    return {c['name'] for c in kg.courses.values() if not (c['attrs'].get('credits') or 0)}


def _items_inside(top):
    """큰 요건에 학점이 들어가는 요건들."""
    return (top, *_SUBS[top]) + (('확대교양', '교양 잔여학점') if top == '교양 학점' else ())


def _both(now, then, thru=False):
    """지금 값의 글과, 지금 듣는 과목을 모두 통과했을 때의 글(다르면). thru면 물은 것이 뒤의 값이라 한 칸에 뒤의 값부터 적는다."""
    if thru and then and then != now:
        return {
            '답': '이번 학기에 듣는 과목까지 세면 %s(모두 통과한다고 볼 때), 성적이 나온 과목만 세면 %s' % (then, now)
        }
    return {'답': now, **({'지금 듣는 과목을 모두 통과하면': then} if then and then != now else {})}


# ── 졸업 잔여학점과 전체에서 남는 학점 ──


def _rest_raw(kg, result, adds):
    """adds(요건 이름 → 학점)만큼 더 들은 뒤의 졸업 잔여학점 → (자유선택만 세어 모자란 학점, 기준을 넘긴 교양·전공 학점).
    judging의 판정과 같은 셈이다."""
    rows, sums = _rows(result), result.get('학점 합계') or {}
    free, general, major = (_std(rows.get(k)) for k in ('졸업 잔여학점', '교양 학점', '전공 학점'))
    if free is None or general is None or major is None or sums.get('자유선택') is None:
        return 0, 0
    more = {'전공': 0, '교양': 0, '자유': 0}
    for item, credits in adds.items():
        if item == '졸업 잔여학점':
            more['자유'] += credits
        else:
            more['전공' if item.startswith('전공') else '교양'] += credits
    cap = _credit_cap(kg)
    had = (sums.get('교양 이수') or 0) + more['교양']
    over_general = max(0, (had if cap is None else min(cap, had)) - general)
    over_major = max(0, (sums.get('전공') or 0) + more['전공'] - major)
    return max(0, free - (sums.get('자유선택') or 0) - more['자유']), over_general + over_major


def _rest(kg, result, adds):
    """더 들은 뒤 모자란 졸업 잔여학점 → (학점, 0). 기준을 넘긴 교양·전공도 채운 것으로 세므로 갈리는 몫(둘째 값)은 늘 0이다."""
    lack, over = _rest_raw(kg, result, adds)
    return max(0, lack - over), 0


def uses_over(kg, result, adds):
    """기준을 넘긴 교양·전공 학점으로 졸업 잔여학점을 채우는 셈인가."""
    lack, over = _rest_raw(kg, result, adds)
    return lack > 0 and over > 0


def _maybe_rest(lack, over):
    return '졸업 잔여학점은 자유선택만 세면 %s학점 모자람. 기준을 넘긴 교양·전공 %s학점이 거기에 들어가면 채워지지만, 들어가는지는 원문이 정하지 않음' % (
        _n(lack),
        _n(over),
    )


def _free_note(kg, result, lack, adds):
    """더 들은 뒤에도 졸업 잔여학점이 모자랄 때 그 까닭."""
    standard = _n(_std(_rows(result).get('졸업 잔여학점')) or 0)
    free = ((result.get('학점 합계') or {}).get('자유선택') or 0) + (adds.get('졸업 잔여학점') or 0)
    over = _rest_raw(kg, result, adds)[1]
    return '자유선택 %s학점%s — 기준 %s학점까지 %s학점 모자람' % (
        _n(free),
        '과 기준을 넘긴 교양·전공 %s학점을 더해 %s학점' % (_n(over), _n(free + over)) if over else '',
        standard,
        _n(lack),
    )


def remain(kg, result, n=0, item=None, parts=None):
    """item(요건 이름, None이면 어느 구분인지 말하지 않음)으로 n학점을 더 들은 뒤 구분마다의 기준까지 모두 채우는 데 남는 학점
    → (최소, 같은 값, 아직 이수하지 않은 0학점 전공필수). parts에 목록을 주면 구분마다의 글을 거기에 더한다. 기준 줄이 없으면 None.
    총학점이 130에 가까워도 구분마다 모자란 몫은 따로 남으므로 구분마다 셈해 더한다."""
    rows, sums, cap = _rows(result), result.get('학점 합계') or {}, _credit_cap(kg)
    zero = _zero_credit_names(kg)
    zero_left = [x for x in (rows.get('전공필수 과목') or {}).get('빠진 과목') or [] if x in zero]
    total = over = 0
    for top, subs in _SUBS.items():
        need = _need(result, top)
        if need is None:
            return None
        added = n if item in _items_inside(top) else 0
        inside = sum(max(0, (_need(result, i) or (0, 0))[1] - (n if item == i else 0)) for i in subs)
        rest = max(need[0] - added, inside - (n if item == top else 0), 0)
        total += rest
        if parts is not None and rest:
            parts.append('%s %s학점' % (top.split()[0], _n(rest)))
        # 모자란 것을 채우면서 기준을 넘기는 몫까지 졸업 잔여학점으로 센다
        have = (sums.get('교양 이수' if top == '교양 학점' else '전공') or 0) + added + rest
        if top == '교양 학점' and cap is not None:
            have = min(cap, have)
        over += max(0, have - (_std(rows.get(top)) or 0))
    lack = max(0, _rest_raw(kg, result, {item: n} if item else {})[0] - over)
    total += lack
    if parts is not None and lack:
        parts.append('졸업 잔여학점(자유선택) %s학점' % _n(lack))
    if not item:
        total = max(0, total - n)
    return total, total, zero_left


def _missing_inside(result, item, zero):
    """학점은 채웠어도 빠진 과목·영역이 있는 요건 → (0학점 필수 과목의 글들, 그 밖에 빠진 것의 이름들)."""
    zero_lines, names = [], []
    for name in _block(result, item):
        row = _rows(result)[name]
        if row.get('결과') != '부족' or row.get('부족'):
            continue
        gone = row.get('빠진 과목') or [x + ' 영역' for x in row.get('빠진 영역') or []] or [name]
        without_credit = [x for x in gone if x in zero]
        others = [x for x in gone if x not in zero]
        if without_credit:
            zero_lines.append('%s(0학점 필수 과목)' % '·'.join(without_credit))
        names += others if len(others) <= 3 else ['%s 가운데 아직 이수하지 않은 %d과목' % (name, len(others))]
    return zero_lines, names


def _still(kg, result, adds):
    """구분마다 adds(요건 이름 → 학점)만큼 더 들은 뒤 → (반드시 남는 것, 무엇을 듣느냐에 달린 것, 원문이 정하지 않아 갈리는 것)."""
    sure, depends = [], []
    zero = _zero_credit_names(kg)
    for top, subs in _SUBS.items():
        need = _need(result, top)
        if need is None:
            continue
        added = sum(v for item, v in adds.items() if item in _items_inside(top))
        free = adds.get(top, 0)  # '전공 12학점'처럼 전필인지 전선인지 말하지 않은 몫
        left, names = {}, {}
        for item in subs:
            left[item] = max(0, (_need(result, item) or (0, 0))[1] - adds.get(item, 0))
            zero_lines, names[item] = _missing_inside(result, item, zero)
            sure += zero_lines
        rest = max(need[0] - added, sum(left.values()) - free, 0)
        if rest > 0:
            must = [x for item in subs if free or left[item] for x in names[item]]
            sure.append('%s %s학점%s' % (top, _n(rest), '(빠져 있는 것: %s)' % ', '.join(must) if must else ''))
            undecided = [x for item in subs if not free and not left[item] for x in names[item]]
        else:
            undecided = [x for item in subs for x in names[item]]
        if undecided:
            depends.append('%s에서 %s' % (top.split()[0], ', '.join(undecided)))
    lack, over = _rest(kg, result, adds)
    if lack > over:
        sure.append('졸업 잔여학점 %s학점' % _n(lack))
    return sure, depends, _maybe_rest(lack, over) if 0 < lack <= over else ''


# ── 구분마다 더 들으면: '전공 12학점이랑 교양 3학점 더 들으면 총 몇 학점 돼?' ──

_PAIR = re.compile(
    r'(%s)\S{0,2}\s*(?:으로\s*|에서\s*)?(?<!\d)(\d{1,2})\s*학점(?:\s*(짜리|씩)\S{0,2})?(?:\s*(?:과목|수업|강의)?\S{0,2}\s*(?:(\d|한|두|세|네|다섯|여섯)\s*(?:개|과목|강의|수업)|(하나|둘|셋|넷)(?![가-힣])))?'
    % _WORD
)


@dataclass
class _Added:
    """질문에 말한 '전공 12학점' 하나."""

    name: str  # '전공'
    item: str  # '전공 학점'
    credits: int


def _pairs(q):
    """'전공 12학점이랑 교양 3학점' → [(구분들, 학점, 끝난 자리)]. '전공 3학점짜리 3개랑'은 9학점."""
    out, last_unit = [], None
    for m in _PAIR.finditer(q):
        last_unit = m[3]
        credits, word = int(m[2]), m[4] or m[5]
        count = (int(word) if word.isdigit() else _NUM[word]) if word else 1
        out.append((_kinds(m[1]), credits * count if m[3] or credits <= 3 else credits, m.end(), credits, count))
    if (  # '전공 3학점 교양 3학점 두 과목'의 두 과목은 둘을 합친 수. '교양 3학점짜리 2개'의 2개는 교양 과목 수
        len(out) > 1
        and out[-1][4] == len(out)
        and all(x[4] == 1 for x in out[:-1])
        and all(x[3] <= 3 for x in out)
        and not last_unit
    ):
        out[-1] = (*out[-1][:1], out[-1][3], *out[-1][2:])
    return [x[:3] for x in out]


def _says_more(q):
    """지금 학점에 '더' 듣는 말인가."""
    return bool(
        re.search(r'더|추가|신청|남은|나머지|앞으로|이제|(?:다음|담|이번|요번)\s*학기(?!\S{0,2}\s*(?:까지|끝|마치))', q)
    )


def _read_added(q, result, after):
    """질문에 말한 구분마다의 학점 → ([_Added], 그 뒤의 말). 읽지 못한 구분이 섞였거나 이미 들은 것을 말했으면 None."""
    pairs = _pairs(q)
    if len(pairs) < 2 or any(len(kinds) != 1 for kinds, _v, _e in pairs):
        return None
    tail = q[pairs[-1][2] :]
    supposed = re.search(_IF, tail)
    if (
        not supposed
        or not (_says_more(q) or re.search(r'들으면|이수하면|채우면|수강하면', q))
        or re.search(r'들었|이수했|땄|들은|이수한', q)
        or _OTHER.search(q)
    ):
        return None
    numbers = [int(x) for x in re.findall(r'(?<!\d)(\d{1,3})\s*학점', q[: pairs[-1][2] + supposed.start()])]
    # '지금 83학점인데 …', '… 해서 18학점 들으면'의 총학점·합계는 구분이 아니다
    totals = [result.get('학점 합계') or {}, (after[0].get('학점 합계') or {}) if after else {}]
    for x in {sum(v for _k, v, _e in pairs), *(t.get('인정 학점') for t in totals)}:
        if len(numbers) > len(pairs) and x in numbers:
            numbers.remove(x)
    if len(numbers) != len(pairs):
        return None
    return [_Added(*kinds[0], credits) for kinds, credits, _e in pairs], tail


def more_each(kg, user, result, after):
    """'전공 12학점이랑 교양 3학점 더 들으면 총 몇 학점 돼?' — 구분마다 더한 값과 졸업학점으로 인정되는 합."""
    q = str(user.get('질문') or '')
    read = _read_added(q, result, after)
    if not read:
        return {}
    added, tail = read
    names = [(a.name, a.item) for a in added]
    if len({a.name for a in added}) != len(added) or not _apart(names) or not kg.by_role('credit_cap'):
        return {}
    more = _says_more(q)
    # 이미 그보다 많이 들은 구분이 있으면 '전공 6학점이랑 교양 3학점만 들으면'도 더 듣는 말이다
    already_more = any(a.credits < (requirement_values._total(result, a.item)[1] or 0) for a in added)
    if _means_from_scratch(q, added, more, already_more, result):
        return _from_scratch(kg, added, result)
    if '채우면' in q and not more and not already_more:
        return {}
    asked, mine = _asked_kind(added, tail)
    if asked:
        now = _kind_total(result, asked, mine)
        then = _kind_total(after[0], asked, mine) if after else None
        return {_MORE_EACH_KEY: _both(now, then, later(user))} if now else {}
    return _TotalAfterAdding(kg, q, added, more, result).cell(user, after)


def _means_from_scratch(q, added, more, already_more, result):
    """'전공 78학점이랑 교양 34학점만 들으면 졸업 가능해?'처럼 처음부터 그만큼만 채우는 것을 물었는가(지금 학점에 더하는 것이 아님)."""
    if more:
        return False
    standards = [(a.credits, _std(_rows(result).get(a.item))) for a in added]
    if (
        all(std for _v, std in standards)
        and any(v >= std for v, std in standards)
        and all(v * 2 >= std for v, std in standards)
    ):
        return True
    return not already_more and bool(
        re.search(r'학점\S{0,2}\s*만\s*(?:딱\s*)?' + _IF, q) or any(std and v >= std for v, std in standards)
    )


def _from_scratch(kg, added, result):
    """말한 만큼만 채운다면 기준에 닿는지."""
    rows, names = _rows(result), {a.name for a in added}
    if names & {'전공', '교양', '자유선택'}:
        whole = '졸업학점'
    elif names <= {'전공필수', '전공선택'}:
        whole = '전공 학점'
    elif names <= {'기초교양', '균형교양', '확대교양'}:
        whole = '교양 학점'
    else:
        return {}
    standard = _std(rows.get(whole))
    if not standard:
        return {}
    cap = _credit_cap(kg)
    values = [(a.name, _std(rows.get(a.item)), min(a.credits, cap) if a.name == '교양' else a.credits) for a in added]
    total = sum(v for _name, _std_, v in values)
    if total >= standard:
        verdict = '을 채움'
    else:
        verdict = '에 %s학점 모자람%s' % (
            _n(standard - total),
            (
                '(졸업 잔여학점 — 자유선택이나 기준을 넘긴 교양·전공으로 더 채울 몫)'
                if whole == '졸업학점' and '자유선택' not in names
                else ''
            ),
        )
    each = [
        '%s %s학점은 기준 %s학점 이상%s'
        % (name, _n(v), _n(std), '을 채움' if v >= std else '에 %s학점 모자람' % _n(std - v))
        for name, std, v in values
        if std
    ]
    return {
        '말한 만큼만 채운다면(지금 학점에 더한 값이 아님)': {
            '답': '%s = %s학점 — %s 기준 %s학점 이상%s'
            % (' + '.join('%s %s' % (name, _n(v)) for name, _s, v in values), _n(total), whole, _n(standard), verdict),
            '구분마다': '. '.join(each),
        }
    }


def _asked_kind(added, tail):
    """'전선 6학점이랑 전필 3학점 더 들으면 전공 몇 학점 돼?'처럼 구분 하나의 값을 물었으면 → ((이름, 요건), 거기에 들어가는 _Added들)."""
    if not re.search(_WORD + r'\S{0,2}\s*(?:총\s*|다\s*해서\s*)?(?:몇|얼마|다\s*(?:채|차|끝))', tail):
        return None, []
    asked = _kinds(tail)
    if len(asked) != 1 or not str(asked[0][1]).endswith('학점'):
        return None, []
    inside = {asked[0][0]} | OVER.get(asked[0][0], set())
    mine = [a for a in added if a.name in inside]
    return (asked[0], mine) if mine else (None, [])


def _kind_total(res, asked, mine):
    """물은 구분이 더 들은 뒤 몇 학점이 되는지의 글. 이수한 값을 모르면 None."""
    name, item = asked
    have, standard = requirement_values._total(res, item)[1], _std(_rows(res).get(item))
    if have is None:
        return None
    total = have + sum(a.credits for a in mine)
    if standard is None:
        verdict = ''
    else:
        verdict = '. 기준 %s학점 이상%s' % (
            _n(standard),
            '을 채움' if total >= standard else '까지 %s학점 모자람' % _n(standard - total),
        )
    return '%s %s학점이 됨 — %s에 %s을 더한 값%s' % (
        name,
        _n(total),
        _n(have),
        '과 '.join('%s %d학점' % (a.name, a.credits) for a in mine),
        verdict,
    )


class _TotalAfterAdding:
    """구분마다 말한 학점을 더 들은 뒤의 총학점과, 졸업까지 그래도 모자란 것."""

    def __init__(self, kg, q, added, more, result):
        self.kg, self.q, self.added, self.more, self.result = kg, q, added, more, result
        self.adds = {a.item: a.credits for a in added}
        self.general = sum(a.credits for a in added if a.name.endswith('교양'))
        self.others = sum(a.credits for a in added if not a.name.endswith('교양'))
        self.cap, self.standard = _credit_cap(kg), _std(_rows(result).get('졸업학점'))
        self.asks_graduation = bool(
            re.search(
                r'졸업\S*\s*(?:할|하|되|돼|가능|요건|안)|졸업\s*(?:이야|이에요|예요|인가|인\s*거|이지|이죠|임|각|확정|[?？]|$)|가능|충족|(?<!학기)(?<!학기\s)(?<!학기가\s)끝(?!나고|나면)',
                q,
            )
        )

    def cell(self, user, after):
        """→ {칸 이름: …}. 지금 듣는 과목이 있으면 그것까지 통과했을 때의 값도 함께 준다."""
        now = self.answer(self.result)
        if not now:
            return {}
        then = self.answer(after[0], '지금 듣는 과목까지') if after else None
        if then and then[0] == now[0]:
            then = None  # 이번 학기를 마쳐도 총학점이 같다
        line = lambda cells: '. '.join([cells['답'], *('%s: %s' % (k, v) for k, v in cells.items() if k != '답')])
        after_now = bool(then) and later(user)
        if after_now:
            cells = {
                '답(지금 듣는 과목을 모두 통과하고 그 뒤에 더 들으면)': then[1]['답'],
                **{k: v for k, v in then[1].items() if k != '답'},
                '지금까지 이수한 것에만 더하면': line(now[1]),
            }
        else:
            cells = {**now[1], **({'지금 듣는 과목을 모두 통과하면': line(then[1])} if then else {})}
        base = after[0] if after_now else self.result
        when = '지금 듣는 과목을 모두 통과한 뒤에 더하면' if after_now else '지금까지 이수한 것에 더하면'
        return {_MORE_EACH_KEY: {**cells, '구분마다(%s)' % when: self.each_kind(base)}}

    def answer(self, res, until='지금'):
        """→ (총학점, {'답': …, …}). 셈할 수 없으면 None."""
        got = self.total(res, until)
        if got is None:
            return None
        total, text = got
        out = {'답': self.with_what_was_asked(text, total, until)}
        # 합계가 130학점을 넘는 것만으로 졸업 요건을 채운다고 읽지 않게, 그래도 모자란 것을 함께 준다
        if total >= self.standard or self.asks_graduation or re.search(r'졸업|요건', self.q):
            self.add_graduation(out, res, total, text)
        return total, out

    def total(self, res, until):
        """→ (총학점, '총 N학점이 됨 — …'). 교양은 인정 상한까지만 더한다."""
        sums = res.get('학점 합계') or {}
        had, general_had = sums.get('인정 학점'), sums.get('교양 이수') or 0
        if had is None or not self.standard:
            return None
        general, standard = min(self.general, max(0, self.cap - general_had)), self.standard
        total = had + self.others + general
        parts = [
            '%s %d학점' % (a.name, a.credits)
            for a in self.added
            if not a.name.endswith('교양') or general == self.general
        ]
        if 0 < general < self.general:
            parts.append('교양 %s학점(교양은 %s학점까지만 인정)' % (_n(general), _n(self.cap)))
        if parts:
            text = '총 %s학점이 됨 — %s 인정 학점 %s학점에 %s을 더한 값' % (
                _n(total),
                until,
                _n(had),
                '과 '.join(parts),
            )
        else:
            text = '총 %s학점 그대로임' % _n(had)
        if self.general and not general:
            text += '. 교양은 이미 인정 상한 %s학점을 채워 더 들어도 인정 학점이 늘지 않음' % _n(self.cap)
        everything = had + max(0, general_had - self.cap) + self.others + self.general
        if everything != total:
            text += '. 인정되지 않는 교양까지 모두 더한 이수 학점은 %s학점' % _n(everything)
        if total >= standard:
            text += '. 졸업학점 기준 %s학점 이상' % standard
        else:
            text += '. 졸업학점 기준 %s학점까지는 %s학점 모자람' % (standard, _n(standard - total))
        return total, text

    def with_what_was_asked(self, text, total, until):
        """물은 값이 맨 앞에 오게 한 글."""
        if not self.more and '졸업' not in self.q:
            # '교양 3학점짜리 2개랑 전공 3학점짜리 3개 들으면 총 몇 학점 돼?'는 그 과목들의 합도, 합친 총학점도 될 수 있다
            return '%s까지 이수한 것과 합치면 %s. 말한 것만 더하면 %s학점(%s)' % (
                until,
                text,
                _n(self.general + self.others),
                '과 '.join('%s %d학점' % (a.name, a.credits) for a in self.added),
            )
        if (
            not self.asks_graduation
            and '졸업' in self.q
            and re.search(
                r'(?:몇|얼마)\S*\s*(?:학점\S{0,2}\s*)?(?:더|남|부족|모자|필요)|남은\s*학점|(?:남|부족|모자|필요)\S*\s*(?:몇|얼마)',
                self.q,
            )
        ):
            if total < self.standard:
                return '졸업학점 기준 %s학점까지 %s학점 더 필요 — ' % (self.standard, _n(self.standard - total)) + text
            return '졸업학점 기준 %s학점은 채움 — ' % self.standard + text
        return text

    def add_graduation(self, out, res, total, text):
        """졸업 요건을 모두 채우는지와 그래도 모자란 것을 out에 더한다."""
        sure, depends, undecided = _still(self.kg, res, self.adds)
        lack, over = _rest(self.kg, res, self.adds)
        if total < self.standard:
            sure = ['졸업학점 %s학점' % _n(self.standard - total)] + sure
        if self.asks_graduation:
            if sure:
                out['답'] = '졸업 요건을 모두 채우지는 못함 — 더 들어도 모자란 것: %s' % ', '.join(sure)
            elif undecided:
                out['답'] = '졸업 요건을 모두 채우는지 확정할 수 없음 — %s' % undecided
            elif depends:
                out['답'] = '더 듣는 과목이 남은 요건(%s)에 맞아야 모두 채워짐' % ', '.join(depends)
            else:
                out['답'] = '확인한 요건은 모두 채워짐(확인하지 못한 요건은 따로 있음)'
            out['총학점'] = text
        elif sure:
            out['그래도 모자란 것'] = ', '.join(sure)
        if lack > over:
            out['졸업 잔여학점은'] = _free_note(self.kg, res, lack, self.adds)
        if uses_over(self.kg, res, self.adds):
            out['셈한 방법'] = judging.REST_NOTE
        if depends and (sure or undecided or not self.asks_graduation):
            out['맞는 과목을 들어야 채워지는 것'] = ', '.join(depends)
        if undecided and (sure or not self.asks_graduation):
            out['원문이 정하지 않아 갈리는 것'] = undecided

    def each_kind(self, base):
        """구분마다 {'전공': '60 + 12 = 72학점(기준 78학점 이상 — 6학점 모자람)'}."""
        out = {}
        for a in self.added:
            have, standard = requirement_values._total(base, a.item)[1], _std(_rows(self.result).get(a.item))
            if not isinstance(have, (int, float)):
                continue
            total = have + a.credits
            if standard is None:
                verdict = ''
            else:
                verdict = '(기준 %d학점 이상 — %s)' % (
                    standard,
                    '채움' if total >= standard else '%s학점 모자람' % _n(standard - total),
                )
            out[a.name] = '%s + %d = %s학점%s' % (_n(have), a.credits, _n(total), verdict)
        return out


# ── 앞 질문의 셈에 이어 묻는 말 ──


def carried(kg, user, result, after, prev):
    """'(교양 3학점짜리 2개랑 전공 3학점짜리 3개 들으면 총 몇 학점 돼?) 그러면 졸업까지 몇 학점 더 필요해?' —
    앞 질문의 '…들으면'에 이번 질문을 이어 붙여 다시 셈한다 → (칸, 질문 풀이). 없으면 ({}, None)."""
    from . import course_lists

    if result.get('결론') in (None, '판정하지 않음'):
        return {}, None
    joined = _joined_with_previous(str(user.get('질문') or ''), str(prev or ''))
    if not joined:
        return {}, None
    u = {**user, '질문': joined, '질문 풀이': joined}
    cell = more_each(kg, u, result, after) or course_lists._plus(kg, u, result, after)
    if not cell:
        return {}, None
    body = next(iter(cell.values()))
    left = (_rows(result).get('졸업학점') or {}).get('부족')
    if left:
        body = {**body, '더 듣지 않은 지금 값': '졸업학점 기준까지 %s학점 모자람' % _n(left)}
    return {CARRY: {**body}}, joined


def _joined_with_previous(q, prev):
    """앞 질문의 가정에 이번 질문을 이어 붙인 한 문장. 앞의 가정을 이어받은 말이 아니면 None."""
    supposed = re.search(_IF, prev)
    lead = re.match(r'\s*(?:아\s*)?(?:그러면|그럼|그래도|그렇게(?:\s*(?:하면|되면|들으면|하고|해도))?)\s*', q)
    if not supposed or not lead:
        return None
    # '그럼 졸업 못 해?'·'그래도 졸업 안 되는 거야?' → '졸업 돼?'
    q = re.sub(
        r'(졸업(?:은|이|을)?)\s*(?:(?:못|안)\s*(?:하|해|되|돼|될|할)|불가능)(?:(?!면|어떻|왜|이유|어쩌)[^\d]){0,12}$',
        r'\1 돼?',
        q,
    )
    rest = q[lead.end() :]
    asks_total = re.search(
        r'(?:총|전체|합쳐서?|다\s*해서)\s*(?:학점\S{0,2}\s*)?(?:몇|얼마)|학점\S{0,2}\s*총\s*(?:몇|얼마)', q
    )
    asks_graduation = '졸업' in q and (_LEFT.search(q) or re.search(r'졸업\S*\s*(?:할|하|되|돼|가능)', q))
    if (
        not (asks_total or asks_graduation)
        or re.search(r'지금(?!\s*부터)|현재|\d|과목|언제|학기|학년', rest)
        or re.search(_IF, q)
        or _OTHER.search(prev + q)
        or re.search(  # '그럼 나 총 몇 학점 들었어?'는 지금 값
            r'들었|이수했|땄|채웠|(?:들은|이수한|딴|채운)(?!\s*(?:게|거|걸로|것이|셈)\S{0,2}\s*(?:되|돼|쳐|이))', rest
        )
    ):
        return None
    return '%s %s' % (prev[: supposed.end()].strip(), rest.strip())


def _filled_by_others(key):
    """course_lists·course_filters가 이미 답을 낸 칸의 이름인가."""
    from . import course_filters, course_lists

    return key in (
        course_lists.FINISH_KEY,
        course_lists.PLUS_KEY,
        course_lists.EACH_KEY,
        course_lists.MANY_KEY,
        course_lists.PACE_KEY,
        course_lists.ALL_MUST_KEY,
    ) or key.startswith(course_filters.KEY)


def followed(kg, user, result, after, turns, way, courses, sel):
    """앞 질문의 셈에서 숫자나 물은 것만 바꿔 이어 묻는 말('그럼 21학점 들으면?') → (칸, 질문 풀이).
    이번 질문의 칸이 이미 있으면 붙이지 않는다. 앞 질문들을 한 문장으로 접는 일은 repeated_sums가 한다."""
    from . import course_lists, repeated_sums

    joined, how = repeated_sums.fold([*turns, str(user.get('질문') or '')])
    # '졸업까지는 몇 학기 걸려?' — 칸이 있어도 질문 풀이가 앞 질문의 '전공 39학점'을 끌고 왔을 수 있어 다시 셈한다
    again = (
        how == '학기'
        and course_lists.FINISH_KEY in way
        and re.search(r'\d\s*학점씩\s*들으면\s*몇\s*학기', joined or '')
        and len(_kinds(joined)) < 2
    )
    answered = any(_filled_by_others(k) or k in (CARRY, _MORE_EACH_KEY) or k.endswith(' 모두 채웠을 때') for k in way)
    if result.get('결론') in (None, '판정하지 않음') or answered and not again or not joined:
        return {}, None
    u = {**user, '질문': joined, '질문 풀이': joined}
    if how == '학기':
        cell = course_lists._finish(kg, u, result, courses, after, sel)
    else:
        cell = more_each(kg, u, result, after) or course_lists._plus(kg, u, result, after)
    if not cell:
        return {}, None
    if how == '물음':
        body = next(iter(cell.values()))
        left = (result.get('모든 요건을 채우는 데 더 들어야 할 학점') or {}).get('최소')
        if left and '물은 요건' not in body and re.search(r'남|부족|모자|필요|들어야', joined):
            body = {**body, '더 듣지 않은 지금 값': '최소 %s학점 모자람' % _n(left)}
        cell = {CARRY: {**body}}
    return cell, joined


# ── 모자란 학점의 합과 견주기 ──


def _kinds_left(user):
    """남은 학점을 더하거나 견준 질문의 구분들. '전공 교양잔여'처럼 나란히 말한 '잔여'는 남은 학점이라는 말이다."""
    q = str(user.get('질문') or '')
    pair = re.search(r'(전공|교양)\s*(?:학점)?\s*(?:이랑|랑|하고|과|와|,|·)?\s*(전공|교양)\s*(?:의\s*)?잔여', q)
    if (  # '전공 교양 잔여 다 합치면 몇 학점 남았어?'의 잔여는 셋째 구분(졸업 잔여학점)
        pair
        and _LEFT.search(q)
        and not re.search(r'(?:전공|교양)\s*(?:학점)?\s*(?:이랑|랑|하고|과|와)\s*(?:전공|교양)\s*(?:의\s*)?잔여', q)
    ):
        pair = None
    if pair and pair[1] != pair[2]:
        return [(x, x + ' 학점') for x in (pair[1], pair[2])], True
    return _said(user), bool(pair)


def _compares_left(q):
    """'둘 중에 뭐가 더 많이 남았어?'처럼 견주는 말인가. '졸업까지 뭐가 부족한지 전부 정리해줘'는 아니다."""
    return bool(
        _MORE.search(q)
        and not re.search(r'전부|모두|정리|목록|나열|각각|하나씩', q)
        and (_kinds(q) or re.search(r'더|덜|급|많이|중|가운데|보다|둘|쪽', q))
    )


def left_of(user, result, after):
    """'전공이랑 교양 합쳐서 몇 학점 남았어?'·'둘 중에 뭐가 더 많이 남았어?' — 모자란 학점의 합과 비교."""
    q = str(user.get('질문') or '')
    kinds, side_by_side = _kinds_left(user)
    add, compare = bool(_JOIN.search(q)), _compares_left(q)
    if (
        not _apart(kinds)
        or not (add or compare)
        or not (_LEFT.search(q) or side_by_side or compare and re.search(r'급|덜', q))
        or re.search(_IF, q)
        or re.search(r'몇\s*(?:과목|개)|언제|어떻게|\d\s*학점', q)
        or re.search(r'학점씩', q)
        and not re.search(r'남|부족|모자|더', q)
        or _OTHER.search(q)
    ):
        return {}
    now = _needs_of(result, kinds)
    then = _needs_of(after[0], kinds) if after else None
    if not now:
        return {}
    if not add:
        return {'학점이 더 많이 남은 쪽': _both(_which_more(now), _which_more(then) if then else None, _thru(user))}
    line = lambda needs: '%s학점 — %s' % (_n(sum(lack for _name, (lack, _least) in needs)), _needs_text(needs))
    out = _both(line(now), line(then) if then else None, _thru(user))
    if any(lack != least for _name, (lack, least) in now):
        out['그 안의 요건까지 모두 채우려면'] = '최소 %s학점 — %s' % (
            _n(sum(least for _name, (_lack, least) in now)),
            ', '.join('%s %s학점' % (name, _n(least)) for name, (_lack, least) in now),
        )
    whole = _rows(result).get('졸업학점') or {}
    if whole.get('부족') and '졸업 잔여학점' not in [i for _k, i in kinds]:
        key = '졸업학점 %s까지 모자란 학점(구분에 상관없이 채우는 학점까지)'
        out[key % str(whole.get('기준') or '').replace(' 이상', '')] = '%s학점' % _n(whole['부족'])
    return {'모자란 학점의 합': out}


def _needs_of(result, kinds):
    """[(이름, _need의 값)]. 기준 줄이 없는 구분이 있으면 None."""
    got = [(name, _need(result, item)) for name, item in kinds]
    return None if any(need is None for _name, need in got) else got


def _needs_text(needs):
    """'전공 12학점 부족, 교양 모두 채움'."""
    out = []
    for name, (lack, least) in needs:
        if lack:
            state = '%s학점 부족' % _n(lack)
        elif not least:
            state = '모두 채움'
        else:
            state = '합계는 채움(그 안의 요건 때문에 최소 %s학점 더 필요)' % _n(least)
        out.append('%s %s' % (name, state))
    return ', '.join(out)


def _which_more(needs):
    most = max(least for _name, (_lack, least) in needs)
    if not most:
        return '모두 채움 — 더 남은 쪽 없음'
    names = [name for name, (_lack, least) in needs if least == most]
    return '%s — %s' % (names[0] if len(names) == 1 else '같음', _needs_text(needs))


_ALL_OF = re.compile(
    r'(?:그거|저거|이거|그것|저것|위에|아까|나머지|다|전부|모두|싹|각각)\S{0,2}\s*(?:다|전부|모두|싹)?\s*(?:더하|더한|더해|합치|합친|합쳐|합하|합한|합해|합산)|(?:더한|합친|합한)\s*(?:거|것|값|게)'
)


def lack_all(user, result, after):
    """'부족한 거 다 합치면 몇 학점이야?' — 모자란 학점을 더한 값. 무엇을 더하는지는 질문 풀이의 구분으로 정하고,
    구분이 없으면 겹치지 않는 세 부분(교양·전공·졸업 잔여학점)을 더해 졸업학점에서 모자란 값과 견준다."""
    q, told = str(user.get('질문') or ''), '%s %s' % (user.get('질문') or '', user.get('질문 풀이') or '')
    if (
        not _ALL_OF.search(q)
        or _kinds(q)
        or not _LEFT.search(told)
        or re.search(_IF, q)
        or re.search(r'몇\s*(?:과목|개)|언제|평점|평균|성적|필수|선택', q)
    ):
        return {}
    kinds = _kinds(str(user.get('질문 풀이') or ''))
    more = {}
    if len(kinds) == 1:  # '(남은 전필 뭐야?) 그거 다 합치면 몇 학점이야?'
        key, text = '%s에서 모자란 학점' % kinds[0][0], _lack_of_one
    elif len(kinds) == 2 and _apart(kinds):  # '(전공이랑 교양 얼마나 부족해?) 그거 다 합치면 몇 학점이야?'
        key, text = '%s의 모자란 학점을 더한 값' % '·'.join(n for n, _i in kinds), _lack_of_two
    else:
        key, text = '모자란 학점을 모두 더한 값', _lack_of_whole
        more = {
            '따로 더하지 않는 것': '기초·균형교양과 교양 잔여학점은 교양 안에, 전공필수·전공선택은 전공 안에 이미 들어 있음'
        }
    now = text(result, kinds)
    if not now:
        return {}
    return {key: {**_both(now, text(after[0], kinds) if after else None, _thru(user)), **more}}


def _lack_of_one(res, kinds):
    need = _need(res, kinds[0][1])
    return '%s학점' % _n(need[1]) if need else None


def _lack_of_two(res, kinds):
    needs = _needs_of(res, kinds)
    if needs is None:
        return None
    return '%s학점 — %s' % (
        _n(sum(least for _name, (_lack, least) in needs)),
        ', '.join('%s %s학점 부족' % (name, _n(least)) for name, (_lack, least) in needs),
    )


def _lack_of_whole(res, _kinds_said):
    """'교양 6 + 전공 9 + 자유선택(졸업 잔여학점) 12 = 27학점 — 졸업학점에서 모자란 27학점과 같음'."""
    whole = _rows(res).get('졸업학점') or {}
    needs = _needs_of(res, (('교양', '교양 학점'), ('전공', '전공 학점'), ('자유선택(졸업 잔여학점)', '졸업 잔여학점')))
    if not whole or needs is None:
        return None
    total, lack = sum(least for _name, (_lack, least) in needs), whole.get('부족') or 0
    least_of_all = (res.get('모든 요건을 채우는 데 더 들어야 할 학점') or {}).get('최소')
    if least_of_all is not None and least_of_all != total:
        return None  # 구분을 더한 값이 프로그램이 따로 셈한 최소 학점과 다르면 말하지 않는다
    if total == lack:
        compared = '같음'
    else:
        compared = '다름(%s학점 %s. 이미 이수한 학점이 많아도 구분마다 채울 몫은 따로 남음)' % (
            _n(abs(total - lack)),
            '더 많음' if total > lack else '더 적음',
        )
    return '%s — 졸업학점에서 모자란 %s학점과 %s' % (
        '%s = %s학점' % (' + '.join('%s %s' % (name, _n(least)) for name, (_l, least) in needs), _n(total)),
        _n(lack),
        compared,
    )


# ── 교양 인정 상한까지 남은 학점 ──

_ROOM = re.compile(
    r'(?:앞으로|더|남은|추가로|여유)\s*(?:\S+\s+){0,5}?(?:인정|들어가|쳐\s*[주줘]|상한|한도|들을\s*수)|(?:상한|한도)\S{0,3}\s*(?:\S+\s+){0,3}?(?:남|여유|얼마나|몇)|(?:인정|들어가)\S*\s*(?:거|것|게|학점)?\S{0,2}\s*(?:몇|얼마)\S*\s*(?:\S+\s+){0,2}?남'
)


def room(kg, user, result, after):
    """'교양 앞으로 몇 학점까지 더 인정돼?' — 인정 상한에서 지금 이수한 교양을 뺀 값."""
    q, cap = str(user.get('질문') or ''), _credit_cap(kg)
    if (
        [n for n, _i in _said(user)] != ['교양']
        or not _ROOM.search(q)
        or not re.search(r'몇|얼마', q)
        or re.search(
            r'\d\s*학점\s*(?:을|정도|만)?\s*(?:더\s*)?'
            + _IF
            + r'|영역|몇\s*(?:과목|개)|최소|잔여|남은\s*교양|언제|학기\s*(?:당|마다|별)|(?:한|매|이번|요번|다음|담)\s*학기(?!\S{0,2}\s*(?:까지|끝|마치|포함|통과|다\s*들))',
            q,
        )
        or _OTHER.search(q)
        or cap is None
    ):
        return {}

    def text(res):
        had = (res.get('학점 합계') or {}).get('교양 이수')
        if had is None:
            return None
        if had < cap:
            return '%s학점 — 교양 인정 상한 %s학점에서 이수한 교양 %s학점을 뺀 값' % (_n(cap - had), _n(cap), _n(had))
        return '0학점 — 교양 %s학점을 이수해 인정 상한 %s학점을 이미 채움' % (_n(had), _n(cap))

    now = text(result)
    if not now:
        return {}
    return {
        '교양에서 졸업학점으로 더 인정될 수 있는 학점': {
            **_both(now, text(after[0]) if after else None, _thru(user)),
            '그보다 더 들으면': '이수는 되지만 졸업학점에는 들어가지 않음',
        }
    }


# ── 한 학기를 한 구분으로만 ──


def one_kind_term(kg, user, result, courses, after=None):
    """'다음 학기에 교양만 들으면 안 돼?' — 막는 규정이 자료에 없다는 것과 그 구분에 남은 학점을 함께."""
    from . import fill_scenarios

    q = str(user.get('질문') or '')
    only = fill_scenarios._ONLY.search(q)
    if not only:
        return {}
    tail = q[only.end() :]
    names_a_term = any(  # '이번 학기 끝나면 전공만 들으면 돼?'의 학기는 들을 학기가 아니다
        not _ENDS.match(q, m.end() - 2) for m in re.finditer(r'(?:다음|이번|요번|담|한)\s*학기', q)
    )
    if not names_a_term or '졸업' in q or not re.search(r'되|돼|괜찮|상관|가능', tail) or re.search(r'\d', q):
        return {}
    kinds = _kinds(only[1])
    need = _need(result, kinds[0][1]) if len(kinds) == 1 else None
    if need is None:
        return {}
    name, enough = kinds[0][0], {}
    if re.search(r'(?<!안)(?<!안\s)(?:되지|돼지|되는\s*(?:거|건)|되겠|될까)|충분', tail):
        # '다음 학기에 전필만 들으면 되지?'는 그러면 끝인지를 함께 물은 말일 수 있다
        about_graduation = re.sub(r'(?:다음|이번|요번|담|한)\s*학기\S*', '', q) + ' 졸업'
        cell = fill_scenarios.only(kg, {**user, '질문': about_graduation}, result, courses, after)
        enough = next(iter(cell.values()), {})
    if enough.get('답'):
        return {
            '%s만 들으면 되는지'
            % name: {
                **enough,
                '그 학기를 %s만으로 채우는 것 자체는'
                % name: '막는 규정이 자료에 없음(한 학기에 어느 구분을 들어야 하는지는 원문이 정하지 않음)',
            }
        }
    return {
        '한 학기를 %s만으로 채워도 되는지'
        % name: {
            '답': '안 된다는 규정이 자료에 없음 — 한 학기에 어느 구분을 들어야 하는지는 원문이 정하지 않음',
            '%s에서 모자란 학점' % name: '%s학점' % _n(need[1]) if need[1] else '없음(이미 기준을 채움)',
        }
    }


# ── 이미 이수한 것의 합 ──


def _told_when(user):
    """들은 때를 읽을 글. '(지난 학기 …) 전공이랑 교양 합쳐서'의 때는 질문 풀이에 있다."""
    from .course_filters import dated

    q = str(user.get('질문') or '')
    complete = _kinds(q) and (dated(q) or re.search(r'지금까지|여태|전체|총|통틀어|이제까지|학기|학년', q))
    told = q if complete else '%s %s' % (q, _PROFILE.sub(' ', str(user.get('질문 풀이') or '')))
    return re.sub(r'(?:지금|현재|여태|이제|오늘)\s*까지', ' ', told)


def _taken_when(told, courses, admission):
    """'지난 학기에 …' → (그때 들은 과목들, 때를 적은 글). 때를 읽지 못하면 None."""
    from .course_filters import _when

    when = _when(told, courses, admission)
    if not when or re.search(r'까지|부터|이후|이전', told):
        return None
    now = when[0] == '지금 듣는 과목'
    chosen = [
        c for c in courses if when[1](c) and (now or (c.get('성적') or '').strip().upper() in judging.PASS_GRADES)
    ]
    return chosen, '(%s%s)' % (when[0], ' — 아직 얻은 학점이 아님' if now else '')


def had_of(user, result, courses, after=None):
    """'전공이랑 교양 합쳐서 몇 과목 들었어?'·'전필 전선 합치면 몇 학점 들었지' — 이미 이수한 것의 합."""
    q = str(user.get('질문') or '')
    kinds, thru = _said(user), _thru(user)
    count = bool(re.search(r'몇\s*(?:과목|개)', q))
    if (
        not _apart(kinds)
        or not _JOIN.search(q)
        or not re.search(r'들었|들은|이수했|이수한|땄|딴|채웠|채운', q)
        or not (count or re.search(r'몇\s*학점|얼마', q))
        or _LEFT.search(q)
        or re.search(_IF, q)
        or _OTHER.search(q)
    ):
        return {}
    chosen, label = requirement_values.counted(courses), ''
    told = _told_when(user)
    if not thru and re.search(r'학기|학년|작년|올해|재작년|방학|계절|20\d\d', told):
        dated_ones = _taken_when(told, courses, (result.get('범위') or {}).get('입학연도'))
        if dated_ones is None:
            return {}
        chosen, label = dated_ones
    then = None
    if after and thru:
        then = _sum_of_kinds(requirement_values.counted(after[1]), kinds, count)
    elif thru:  # 판정하지 않는 학번도 지금 듣는 과목까지의 합은 셈한다
        passed = [c if (c.get('성적') or '').strip() else {**c, '성적': 'P'} for c in courses]
        then = _sum_of_kinds(requirement_values.counted(passed), kinds, count)
    key = '이수한 %s의 합%s' % ('과목 수' if count else '학점', label)
    return {key: _both(_sum_of_kinds(chosen, kinds, count), then, thru)}


def _sum_of_kinds(courses, kinds, count):
    """'66학점 — 전공 45학점, 교양 21학점'. count면 과목 수(여러 번 이수한 심층상담도 한 과목)."""
    unit, values = '과목' if count else '학점', []
    for name, item in kinds:
        belongs = requirement_values._area(item)
        mine = [c for c in courses if belongs(*judging._cat(c.get('이수구분')), judging._sub(c.get('이수구분')))]
        values.append((name, requirement_values._count(mine) if count else sum(c.get('학점') or 0 for c in mine)))
    return '%s%s — %s' % (
        _n(sum(v for _name, v in values)),
        unit,
        ', '.join('%s %s%s' % (name, _n(v), unit) for name, v in values),
    )


# ── 이번 학기를 마친 뒤의 총학점 ──


def asks_whole(q):
    """'이번 학기 끝나면 몇 학점이야?'처럼 구분 없이 이번 학기 뒤의 총학점(또는 졸업까지 남은 학점)을 물었는가."""
    return (
        bool(_TERM_OVER.search(q))
        and not (
            _kinds(q)
            or _SHARE.search(q)
            or _OTHER.search(q)
            or re.search(
                r'\d|과목(?!\S{0,3}\s*(?:다|모두|전부|까지|끝|통과|이수|들))|몇\s*(?:개|학기|학년)|언제|평점|성적|등급|빼고|빼면|말고|제외|(?:안|못)\s*(?:들|통과|따)|다음\s*학기|신청|최대|휴학|등록금',
                q,
            )
        )
        and bool(re.search(r'몇\s*학점|총\s*(?:이수\s*|취득\s*)?학점|총\s*몇|얼마', q))
    )


def whole_after(user, result, after):
    """'이번 학기 끝나면 몇 학점이야?' — 지금 듣는 과목을 모두 통과했을 때의 총학점이나 졸업까지 남은 학점."""
    q = str(user.get('질문') or '')
    if not after or not asks_whole(q) or _said(user):
        return {}
    then, now = ((res.get('학점 합계') or {}).get('인정 학점') for res in (after[0], result))
    standard = _std(_rows(result).get('졸업학점'))
    if then is None or now is None or not standard:
        return {}
    if re.search(r'남|부족|모자|더\s*(?:들|채|이수|필요)', q):
        return {
            '이번 학기에 듣는 과목을 모두 통과했을 때 졸업까지 남은 학점': {
                '답': _left_to_graduate(after[0], then, standard),
                '이번 학기를 빼고 지금까지 이수한 것만 세면': _left_to_graduate(result, now, standard),
            }
        }
    return {
        '이번 학기에 듣는 과목을 모두 통과했을 때의 총학점': {
            '답': '%s학점(졸업학점으로 인정되는 학점) — 지금까지 이수한 %s학점에 이번 학기에 듣는 과목의 학점 %s학점을 더함. 졸업학점 %s학점%s'
            % (
                _n(then),
                _n(now),
                _n(then - now),
                standard,
                '까지 %s학점 남음' % _n(standard - then) if then < standard else ' 이상',
            )
        }
    }


def _left_to_graduate(res, had, standard):
    if had < standard:
        text = '%s학점(%s − %s)' % (_n(standard - had), standard, _n(had))
    else:
        text = '졸업학점 %s학점은 채움' % standard
    least = (res.get('모든 요건을 채우는 데 더 들어야 할 학점') or {}).get('최소')
    if least and least != max(0, standard - had):
        text += '. 구분마다의 기준까지 모두 채우려면 최소 %s학점' % _n(least)
    return text


# ── 취득한 학점과 인정되는 학점: '들은 거 다 인정돼?' ──

_EARNED = re.compile(
    r'총\s*(?:취득|이수)(?:한|된)?\s*(?:학점|거|것|게)?|총\s*학점|취득\s*학점|(?:딴|들은|이수한|취득한)\s*(?:학점|거|것|게)'
)
_COUNTED = re.compile(
    r'졸업\s*(?:인정)?\s*학점|졸업(?:에|용|으로)\S*\s*(?:들어가|쳐|인정)|(?:졸업\S{0,3}\s*)?인정\s*(?:되는|된|받는|받은)?\s*(?:학점|거|것|게)|만\s*인정|인정\s*(?:돼|되|됨|받|안)'
)
_ALL_COUNTED = re.compile(
    r'(?:다|전부|모두|싹)\s*(?:졸업\S*\s*)?(?:인정|들어가|쳐|포함)|(?:안\s*(?:들어가|쳐|인정)|인정\s*(?:이\s*)?(?:안\s*(?:되|돼|된)|못\s*받))\S*\s*(?:학점|거|것|게)\S{0,2}\s*(?:있|뭐|얼마|몇)'
)
# 구분 하나나 특별한 경우를 물은 말은 맡지 않는다
_ONE_KIND = re.compile(
    r'재수강|(?<![A-Za-z])[FfWw](?![A-Za-z])|계절|교직|군사|편입|전적|자격|교양|전공|전필|전선|자유|자선|잔여|[기균확]교|과목|학기|학년'
)
# '(총학점 몇이야?) 그거 다 인정돼?'·'졸업학점이랑 왜 달라?'
_THAT_ALL = re.compile(
    r'(?<![가-힣])(?:그거|그게|그건|그\s*학점|그\s*중)|^\s*(?:근데\s*|그럼\s*|그러면\s*)?졸업\s*(?:인정\s*)?학점'
)
_NOT_COUNTED = re.compile(r'인정\s*(?:이\s*)?(?:안\s*(?:되|돼|된)|못\s*받)\S*\s*(?:학점|거|것|게)')
# '그동안 들은 거'·'학교에서 들은 거': 뜻을 바꾸지 않는 앞말
_PLAIN_LEAD = re.compile(
    r'(?<![가-힣])(?:그\s*동안|이제까지|여태(?:까지|껏)?|지금까지|(?:우리\s*)?(?:학교|대학|대학교)에서|여기서|(?:학교|대학|대학교)?\s*다니(?:는\s*동안|면서|며)|재학\s*(?:중에?|하는\s*동안|기간에?)|[1-4]\s*학년\s*(?:때)?\s*(?:까지|부터|동안)|실제로|진짜로|정말로|공식적으로|입학\s*(?:후에?|하고(?:\s*나서)?))\s*(?=(?:내가|제가|나|난|저|전)?\s*(?:딴|들은|이수한|취득한))'
)


def _lost(courses):
    """성적표에 있지만 학점을 얻지 못했거나 다시 들어 지워진 것 — '들은 거 다 인정돼?'의 답에 함께 알린다."""
    kept = {id(c) for c in requirement_values.counted(courses)}
    grade = lambda c: str(c['성적']).strip()
    passed = lambda c: grade(c).upper() in judging.PASS_GRADES
    code = lambda c: c.get('학수번호') or c.get('과목명')
    graded = [c for c in courses if str(c.get('성적') or '').strip()]
    finally_passed = {code(c) for c in graded if passed(c)}
    failed, replaced = [], []
    for c in graded:
        said = '%s %s' % (c.get('과목명'), grade(c))
        if not passed(c) and code(c) not in finally_passed:
            failed.append(said)
        elif not passed(c) or id(c) not in kept:  # F를 받고 다시 들어 이수한 과목은 지워진 앞 기록이다
            replaced.append(said)
    out = []
    if failed:
        out.append('학점을 얻지 못한 기록: ' + ', '.join(failed) + '(졸업학점에도 들어가지 않음)')
    if replaced:
        out.append('다시 들어 지워진 앞 기록: ' + ', '.join(replaced) + '(같은 과목의 뒤 기록으로 인정됨)')
    return '; '.join(out)


def counted_asked(q, turns=()):
    """'들은 거 다 인정돼?'류의 물음인가 → 고른 글(아니면 '')."""
    q = str(q or '')
    if re.search(r'다니던|(?:이전|전|옛|다른|타)\s*(?:학교|대학)|전적|편입', q):
        return ''  # 다른 학교에서 들은 것
    q = re.sub(  # '들은 과목 다 인정돼?' → '들은 거 …'
        r'(딴|들은|이수한|취득한)\s*(?:과목|수업)(?:들)?(?=\S{0,2}\s*(?:중에?서?\s*)?(?:(?:다|전부|모두|싹|졸업\S*)\s*)*(?:인정|들어가|안\s*(?:들어가|쳐|인정)))',
        r'\1 거',
        q,
    )
    if turns and not _EARNED.search(q) and _THAT_ALL.search(q) and _EARNED.search(str(turns[-1])):
        q = '총학점 ' + q
    if not _EARNED.search(q) and _NOT_COUNTED.search(q):
        q = '들은 거 ' + q
    q = _PLAIN_LEAD.sub(' ', q)
    some_place = any(  # '타과에서 들은 거 다 인정돼?'는 그 갈래만 물은 말
        re.search(r'(?<!성적표)(?<!이수내역)(?:에서|에|으로|로|때|동안)\s*$', q[: m.start()])
        for m in re.finditer(r'(?:딴|들은|이수한|취득한)\s*(?:학점|거|것|게)', q)
    )
    # '다 인정되면 졸업까지 얼마나 …?'는 뒤 절을 물은 말
    if some_place or re.search(r'인정\s*(?:되|돼|된|받)\S{0,3}?(?:면|서|니까)\s+\S', q):
        return ''
    if not _EARNED.search(q) or not _COUNTED.search(_EARNED.sub(' ', q)):
        return ''
    compares = re.search(r'같|달라|다르|다른|차이|왜', q)
    return q if compares or _ALL_COUNTED.search(q) and not _ONE_KIND.search(q) else ''


def counted_all(user, result, courses=(), turns=()):
    """취득한 학점과 졸업학점으로 인정되는 학점이 같은지 — 다르면 교양 인정 상한을 넘은 만큼."""
    sums = result.get('학점 합계') or {}
    if not counted_asked(user.get('질문'), turns) or not sums:
        return {}
    credits = lambda key: Decimal(str(sums.get(key) or 0))
    general, general_counted, counted = credits('교양 이수'), credits('교양 인정'), credits('인정 학점')
    total = general + sum(credits(k) for k in ('전공', '자유선택', '이수구분 불명'))
    if total - counted != general - general_counted or not total:
        return {}
    if total == counted:
        text = '둘 다 %s학점으로 같음 — 교양 %s학점이 인정 상한을 넘지 않아 취득한 학점은 모두 인정됨' % (
            _n(counted),
            _n(general),
        )
    else:
        text = '취득 %s학점, 인정 %s학점으로 %s학점 다름 — 교양 %s학점 가운데 %s학점까지만 졸업학점으로 인정됨' % (
            _n(total),
            _n(counted),
            _n(total - counted),
            _n(general),
            _n(general_counted),
        )
    lost = _lost(courses)
    return {
        **({'성적표에 있지만 취득한 학점에 들어 있지 않은 것': lost} if lost else {}),
        '취득한 학점과 졸업학점으로 인정되는 학점': text,
    }


# ── 들어오는 곳 ──


def extra(kg, user, result, courses, after, way, turns=()):
    """질문에 맞는 셈 하나(없으면 {}). way는 다른 셈이 이미 낸 칸들이고, 거기에 답이 있으면 붙이지 않는다.
    판정하지 않는 학생에게는 이미 이수한 것의 합과 비율만 준다."""
    from . import course_lists, fill_scenarios, ratios

    q, prev = str(user.get('질문') or ''), [str(x) for x in turns or ()]
    if course_lists.ALL_MUST_KEY in way and re.search(
        r'졸업\S*\s*(?:할|하|되|돼|가능|요건|안)|가능|끝(?:이|나)', q
    ):  # '남은 전필 다 들으면 졸업할 수 있어?'에는 학점 합만으로 답이 되지 않는다
        return fill_scenarios.only(kg, user, result, courses, after, turns)
    if any(_filled_by_others(k) for k in way):
        return {}
    if result.get('결론') in (None, '판정하지 않음'):
        return had_of(user, result, courses) or ratios.share(kg, user, result, after, courses, prev)
    only_said = re.search(
        r'만\s*(?:(?:다|모두|전부|마저)\s*)*(?:채우|채워|들으|들어|이수하|이수해|끝내|따|하)\S{0,2}면', q
    )
    return (
        counted_all(user, result, courses, prev)
        or fill_scenarios.others(kg, user, result, courses, after, prev)
        or whole_after(user, result, after)
        or more_each(kg, user, result, after)
        or one_kind_term(kg, user, result, courses, after)
        or (only_said and fill_scenarios.only(kg, user, result, courses, after, turns))
        or fill_scenarios.along(kg, user, result, courses, after, prev)
        or fill_scenarios.only(kg, user, result, courses, after, turns)
        or left_of(user, result, after)
        or lack_all(user, result, after)
        or room(kg, user, result, after)
        or had_of(user, result, courses, after)
        or ratios.share(kg, user, result, after, courses, prev)
    )
