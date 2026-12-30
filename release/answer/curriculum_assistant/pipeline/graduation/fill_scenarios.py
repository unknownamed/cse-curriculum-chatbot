"""말한 구분을 '다 채웠다고 볼 때'의 값을 만든다 — '전공 다 채우면 졸업까지 몇 학점 남아?', '기초교양이랑 균형교양만 채우면 교양은 끝이야?'. 모델 없음.

말한 구분에서 모자란 몫만큼의 과목을 성적표에 더해(fill) 졸업 판정(judging.judge)을 다시 돌리고, 남는 것은 그 판정에서 읽는다.
combined_sums.extra가 부르며, 들어오는 곳은 셋이다. only: 채운 뒤 무엇이 남는지, along: 작은 구분을 채우면 큰 구분이 어떻게 되는지,
others: '나머지는 다 채운 거지?'. 앞의 가정은 '그럼 졸업까지 몇 학점 남아?'처럼 바로 이어 묻는 말까지만 이어 간다.
질문의 말을 다 읽지 못하면 아무것도 붙이지 않는다."""

import re
from dataclasses import dataclass

from ..rules import requirement_rules
from . import judging
from . import combined_sums

_INSIDE = {
    '전공 학점': ('전공필수 학점', '전공선택 학점'),
    '교양 학점': ('기초교양 학점', '균형교양 학점', '교양 잔여학점'),
}
# 요건을 채우는 데 쓸 가정한 과목의 이수구분
_CLASS = {
    '전공필수 학점': '전공필수',
    '전공선택 학점': '전공선택',
    '전공 학점': '전공선택',
    '기초교양 학점': '기초교양',
    '균형교양 학점': '균형교양',
    '교양 잔여학점': '확대교양',
    '교양 학점': '확대교양',
    '졸업 잔여학점': '자유선택',
}
# 판정 결과를 겹치지 않는 세 묶음으로 나눈 것: (요건 이름, 답에 쓰는 이름)
_TOPS = (('교양 학점', '교양'), ('전공 학점', '전공'), ('졸업 잔여학점', '졸업 잔여학점(자유선택)'))
_FREE_NAME = _TOPS[2][1]
OTHERS_KEY = ' 말고 나머지 졸업 요건'
# 이수한 과목으로 채워지는지 원문이 정하지 않은 묶음을 셈에서만 채운 줄. 과목 이름을 붙이면 들어야 할 과목으로 읽힌다
OPEN_SET = '(가정) 원문이 정하지 않은 묶음 '
_n = judging._num


def _rows(res):
    """요건 이름 → 판정 줄."""
    return {r['요건']: r for r in res.get('요건별') or []}


def _val(v):
    """값이 글로 적혀 있어도 수로. '78학점' → 78.0, 없으면 0."""
    if isinstance(v, (int, float)):
        return v
    m = re.search(r'\d+(?:\.\d+)?', str(v or ''))
    return float(m[0]) if m else 0


def _josa(word, with_final, without_final):
    """받침에 맞는 조사를 붙인다. ('전공', '을', '를') → '전공을'."""
    return word + (with_final if (ord(word[-1]) - 44032) % 28 else without_final)


def _names_of(kinds):
    return '·'.join(name for name, _item in kinds)


# ── 채웠다고 볼 과목을 더해 다시 판정하기 ──


def _assumed_course(kind, code, name, credits):
    """이수했다고 볼 과목 한 줄(성적표의 줄과 같은 꼴)."""
    return {
        '년도': None,
        '학기': None,
        '이수구분': kind,
        '학수번호': code,
        '과목명': name,
        '학점': credits or 0,
        '성적': 'P',
    }


def _judge_with(kg, result, courses, added):
    """더 이수했다고 본 과목까지 넣은 판정."""
    return judging.judge(
        kg,
        {
            'department': None,
            'admission_year': (result.get('범위') or {}).get('입학연도'),
            'courses': [*courses, *added],
            'wagle_summary': {},
        },
    )


def _times_left(base, node, courses):
    """그 과목을 몇 번 더 들어야 하는가. 심층상담처럼 여러 번 들어야 하는 과목은 남은 횟수, 그 밖에는 1."""
    rule = next((r for r in base.sources(node['id'], '대상 과목') if base.nodes[r]['attrs'].get('min_count')), None)
    if not rule:
        return 1
    passed = [c.get('학수번호') for c in courses if (c.get('성적') or '').strip().upper() in judging.PASS_GRADES]
    return max(1, base.nodes[rule]['attrs']['min_count'] - passed.count(node['attrs'].get('code')))


def _smallest_credits(base, rules, area):
    """그 균형교양 영역에서 학점이 가장 적은 과목의 학점."""
    return min(
        [
            n['attrs']['credits']
            for code, n in base.courses.items()
            if n['attrs'].get('credits')
            and (rules.course_area.get(n['attrs'].get('code')) or rules.course_area.get(code)) == area
        ]
        or [0]
    )


def _missing_required(base, rules, rows, courses):
    """아직 이수하지 않은 전공필수 과목들 → [(이수구분, 학점, 과목명, 학수번호)]. 아래 두 함수도 같은 꼴."""
    lacking = (rows.get('전공필수 과목') or {}).get('빠진 과목') or []
    out = []
    for m in rules.members(base.targets(rules.a('전공필수'), '필수 이수')[0]):
        if m['name'] in lacking:
            course = ('전공필수', m['attrs'].get('credits'), m['name'], m['attrs'].get('code'))
            out += [course] * _times_left(base, m, courses)
    return out


def _missing_basic(base, rules, rows, _courses):
    """기초교양에서 채우지 못한 영역의 과목들. 골라 듣는 영역은 학점이 가장 적은 과목 하나."""
    out = []
    for area in base.targets(rules.a('기초교양'), '구성'):
        name = base.nodes[area]['name']
        row, sets = rows.get(name), base.targets(area, '필수 이수')
        if not row or row['결과'] == '충족' or not sets:
            continue
        members, unknown = rules.members(sets[0]), row['결과'] == '확인하지 못함'
        if base.nodes[sets[0]]['attrs'].get('choose') == '모두':
            needed = [m for m in members if m['name'] in (row.get('빠진 과목') or [])]
        else:
            needed = [min(members, key=lambda m: m['attrs'].get('credits') or 0)]
        for m in needed:
            out.append(
                (
                    '기초교양-' + name,
                    0 if unknown else m['attrs'].get('credits'),
                    OPEN_SET + name if unknown else m['name'],
                    m['attrs'].get('code'),
                )
            )
    return out


def _missing_areas(base, rules, rows, _courses):
    """균형교양에서 빠진 영역마다 과목 하나."""
    lacking = (rows.get('균형교양 영역') or {}).get('빠진 영역') or []
    out = []
    for area in base.targets(rules.a('균형교양'), '구성'):
        name = base.nodes[area]['name']
        if name in lacking:
            out.append(('균형교양-' + name, _smallest_credits(base, rules, area), name + ' 영역 과목', None))
    return out


_MISSING = {'전공필수 학점': _missing_required, '기초교양 학점': _missing_basic, '균형교양 학점': _missing_areas}


def fill(kg, result, courses, items):
    """items(요건 이름들)를 모두 채웠다고 볼 때 → (다시 한 판정, 더 이수했다고 본 과목들).
    빠진 필수 과목·영역을 먼저 채우고, 그래도 모자란 학점은 그 구분의 가정한 과목 하나로 채운다."""
    base = judging.BASE_KG or kg
    rules = judging.Rules(base)
    added, res = [], result
    for item in dict.fromkeys(x for i in items for x in (*_INSIDE.get(i, ()), i)):
        missing = _MISSING[item](base, rules, _rows(res), courses) if item in _MISSING else []
        for kind, credits, name, code in missing:
            added.append(_assumed_course(kind, code or '(가정)%d' % len(added), name, credits))
        if missing:
            res = _judge_with(kg, result, courses, added)
        lack = (_rows(res).get(item) or {}).get('부족') or 0
        if lack:
            kind = area = _CLASS[item]
            if kind == '균형교양':
                area = kind + '-' + base.nodes[base.targets(rules.a(kind), '구성')[0]]['name']
            name = '(가정) %s %s학점' % (kind, _n(lack))
            added.append(_assumed_course(area, '(가정)%d' % len(added), name, lack))
            res = _judge_with(kg, result, courses, added)
    return res, added


# ── 질문 읽기: 무엇을 채웠다고 보는가 ──

_STEM, _PAST, _DONE = (
    r'(?:채우|듣|이수하|끝내|맞추|따|마치|완료하)',
    r'(?:채웠|들었|이수했|끝냈|맞췄|땄|마쳤|완료했)',
    r'(?:채운|들은|이수한|끝낸|맞춘|딴|마친|완료한)',
)
# '채우면'·'듣고 나면'·'다 채운 다음에'·'채웠다고 치면'
_AS_IF = (
    r'(?:(?:채우|들으|이수하|끝내|맞추|따|마치|완료하)(?!\s*(?:려|자면|지))\S{0,2}면|%s고\s*(?:나면|나서는?|난\s*(?:다음|뒤|후)\S{0,2})|%s을\s*(?:때|경우)(?:에는|에도|에|엔|는|도)?|%s\s*(?:(?:다음|이후|뒤|후(?!기))(?:에는|에도|에|엔|는)?(?!\s*(?:학기|학년|해(?![가-힣])))|상태(?:면|라면|에서|로))|%s)'
    % (_STEM, _PAST, _DONE, combined_sums._SUPPOSE)
)
_LIST = combined_sums._LIST.replace(
    r'\s*(?:학점|과목|요건)?\s*(?:이랑', r'\s*(?:\d{1,3}\s*)?(?:학점|과목|요건)?\s*(?:이랑'
)
# '전공이랑 교양만 채우면'
_ONLY = re.compile(
    r'(%s)\s*(?:학점|과목|요건)?\s*(?:(?:이\s*)?(?:둘|두\s*(?:개|가지)))?\s*만\s*(?:(?:더|먼저|우선|일단|그냥|이제|마저|다|전부|모두|싹|꽉)\s*)*(?:하\S{0,2}면|%s)'
    % (_LIST, _AS_IF)
)
# '전공 다 채우면'
_FULL = re.compile(
    r'(%s)\s*(?:학점|과목|요건)?\s*(만|도|까지|은|는|을|를)?\s*(?:(?:더|먼저|우선|일단|그냥|이제)\s*)*(?:(?:마저|다|전부|모두|싹|꽉|둘\s*다)\s*)+(?:더\s*)?%s'
    % (combined_sums._WORD, _AS_IF)
)
# '(전공 다 채웠다고 치면 뭐뭐 남아?) 교양까지 채우면?'
_ALSO = re.compile(r'(%s)\s*(?:학점|과목|요건)?\s*(도|까지)\s*(?:마저\s*|더\s*)?%s' % (combined_sums._WORD, _AS_IF))
# '이번 학기 전공 다 들으면'은 그 학기의 과목들을 말한다
_THIS_TERM = re.compile(
    r'(?:(?:이번|요번|다음|담|지난|저번|한|매)\s*학기\S{0,2}\s*(?:듣는\s*|신청한\s*|들을\s*|열리는\s*)?|(?:지금|현재|이번에)\s*(?:듣는|듣고\s*있는|수강하는|수강\s*중인|신청한)\s*)$'
)
_TAKING = re.compile(r'(?:듣는|듣고\s*있는|수강하는|수강\s*중인|신청한|들을|열리는)\s*$')
# '(전공 다 채우면 뭐 남아?) 교양은?': 구분만 바꿔 이어 묻는 말
_SWAP = re.compile(
    r'\s*(?:(?:아|응|네|근데|그럼|그러면|그리고|또|만약)\s*)*(%s)\s*(?:학점|과목|요건)?\s*(은|는|이|도|만|까지)?\s*(?:채우면|들으면|하면|이면|면)?\s*(?:은|는)?\s*(?:요|여)?[\s?？!.~]*'
    % combined_sums._LIST
)


@dataclass
class _Said:
    """질문이 '다 채운다'고 말한 것."""

    kinds: list  # [(구분 이름, 요건 이름)]
    how: str  # '만'('전공만 채우면') · '다'('전공 다 채우면') · '도'('전공까지 채우면')
    phrase: str  # 그 말이 있는 곳
    tail: str  # 그 뒤의 말
    q: str  # 기준 학점을 뺀 질문


def _without_standard(kg, q):
    """'전공 78학점 다 채우면'의 78은 그 구분의 기준이라 뺀다. 다른 수가 남으면 '다 채우면'을 물은 말이 아니다."""
    table = requirement_rules.requirement_table(kg)
    standards = {k: (kg.nodes.get(v) or {}).get('attrs', {}).get('value') for k, v in table.items()}
    standards['자유선택'] = standards.get('졸업 잔여학점')

    def cut(m):
        names = [n for n, _i in combined_sums._kinds(m[1])]
        return m[1] if len(names) == 1 and standards.get(names[0]) == int(m[2]) else m[0]

    return re.sub(r'(%s)[^\s\d]?\s*(\d{1,3})\s*학점' % combined_sums._WORD, cut, q)


def _outermost(kinds):
    """'전공이랑 전필'에서 전필처럼 다른 구분 안에 든 것을 뺀다."""
    names = {n for n, _i in kinds}
    return [k for k in kinds if not any(k[0] in combined_sums.OVER.get(big, ()) for big in names)]


def _union(kinds, more):
    return [*kinds, *(k for k in more if k not in kinds)]


def read(kg, q):
    """질문 → _Said. 구분을 다 채운다는 말이 없으면 None."""
    q = _without_standard(kg, str(q or ''))
    m = _ONLY.search(q)
    how = '만'
    if not m:
        m = _FULL.search(q) or _ALSO.search(q)
        if not m or re.search(r'\d', re.sub(r'130\s*(?:학점)?', '', q)):
            return None
        how = '도' if m[2] in ('도', '까지') else '다'
    if (_TAKING if how == '만' else _THIS_TERM).search(q[: m.start()]):
        return None  # '다음 학기에 전필만 들으면 끝이지?'는 구분을 채운다는 말
    kinds = _outermost(combined_sums._kinds(m[1] if how != '다' else q[: m.end()]))
    return _Said(kinds, how, m[0], q[m.end() :], q) if kinds else None


# ── 질문 읽기: 무엇을 묻는가 ──

_LEFT = re.compile(
    r'남(?:아|는|은|지|나|을|았|게|음|습)|부족|모자|더\s*(?:들어야|채워야|필요|이수해야|들으면|채우면)|(?:뭐|뭘|무엇|무얼|어떤|무슨|몇|얼마)\S*\s*(?:\S+\s+){0,2}?(?:더|들어야|채워야|필요|이수해야|해야)|(?:들어야|채워야|필요한)\s*(?:거|것|게|건|할)'
)
_CREDITS = re.compile(r'몇\s*학점|얼마')
_SUM = re.compile(
    r'(?:총|전체|다\s*해서|통틀어|토탈|합쳐서?|합치면|합하면|합해서?)\s*(?:학점\S{0,2}\s*)?(?:몇|얼마)|총\s*(?:이수\s*)?학점|(?:몇\s*학점|얼마)\S{0,2}\s*(?:되|돼)'
)
_WHAT = re.compile(r'뭐|뭘|무엇|무얼|무슨|어떤|어느')
# '… 채우면 전공은 끝이야?': 큰 구분이 끝나는지 묻는 말
_BIG = tuple(
    (
        n,
        re.compile(
            p
            + r'(?:은|는|이|도)?\s*(?:요건\S{0,2}\s*|학점\S{0,2}\s*)?(?:이제\s*)?(?:다\s*|전부\s*|모두\s*)?(?:끝|채우는|채워|채운|완료|충족)'
        ),
        i,
    )
    for n, p, i in (
        ('전공', r'(?<!단일)(?<!복수)(?<!부)전공', '전공 학점'),
        ('교양', r'(?<!기초)(?<!균형)(?<!확대)교양', '교양 학점'),
    )
)
# 앞의 가정을 이어받는 말
_THEN = re.compile(
    r'\s*(?:아\s*|응\s*|네\s*)?(?:그러면|그럼|그렇게(?:\s*(?:하면|되면|채우면|들으면))?|그때(?:는|엔)?|그\s*다음(?:에|엔)?|그러고\s*나면|그래도)\s*'
)


def asks(said, reading=''):
    """무엇을 물었는가 → '학점'·'무엇'·'합계'·'되는지', 큰 구분이 끝나는지면 (이름, 요건 이름), 모르면 None. reading은 질문 풀이."""
    q, tail = said.q, said.tail
    if combined_sums._OTHER.search(q) or re.search(
        r'조기\s*졸업|졸업\s*(?:유예|사진|식)|(?:논문|졸업\s*(?:작품|시험|인증))\S{0,3}\s*(?:안|없|면제|대체|필요|꼭|써야|내야|봐야|해야|생략|패스|빼)',
        q,
    ):
        return None  # '전공 다 채우면 졸업논문 안 써도 돼?'
    names = {n for n, _i in said.kinds}
    big = next(((n, i) for n, p, i in _BIG if p.search(tail) and names <= combined_sums.OVER[n]), None)
    if big:
        return big
    if _asks_about_term(said) or _too_vague(said):
        return None
    if not re.search(r'[가-힣]', tail):  # '교양까지 채우면?' — 무엇을 묻는지는 풀이에 있다
        if _CREDITS.search(reading) and re.search(r'남|부족|모자|더', reading):
            return '학점'
        if re.search(r'부족|남[은는아았]|모자', reading):
            return '무엇'
        return '되는지' if re.search(r'졸업|요건', reading) else None
    return _asked_in_tail(said, reading)


def _asks_about_term(said):
    """졸업 요건이 아니라 학기·과목 수를 물은 말인가('다음 학기에 교양만 들으면 안 돼?')."""
    about_term = (
        re.search(r'학기|계절|방학', said.q)
        and '졸업' not in said.q
        and not combined_sums._ENDS.search(said.q)
        and not re.search(r'끝(?:이|나|인|난)', said.tail)
    )
    return about_term or re.search(r'몇\s*(?:과목|개|학기|학년|년|번)|언제', said.tail)


def _too_vague(said):
    """'전공만 들으면 돼?'처럼 졸업 요건을 채우는 말인지 알 수 없는가."""
    return (
        said.how == '만'
        and not re.search(r'졸업|요건', said.q)
        and not _LEFT.search(said.tail)
        and not re.search(
            r'채우|채웠|채운|끝내|끝냈|끝낸|맞추|맞췄|(?:다|마저|전부|모두|싹|꽉)\s*(?:들으|들었|들은|이수하|이수했|이수한|따|땄|딴)',
            said.phrase,
        )
        and not re.search(r'끝(?:이|나|인|난)|(?:이제|앞으로|더|남은).*(?:되는|돼는)\s*(?:거|것|건)', said.q)
        and not combined_sums._ENDS.search(said.q)
    )


def _asked_in_tail(said, reading):
    """'… 다 채우면' 뒤의 말에서 물은 것."""
    tail, graduation = said.tail, '졸업' in said.q
    credits, what = _CREDITS.search(tail), _WHAT.search(tail)
    if _LEFT.search(tail):
        if credits:
            return '학점'
        return '무엇' if what or re.search(r'목록|정리|알려|보여', tail) else '되는지'
    if (  # '전공 다 채우면 총 몇 학점 돼?'
        _SUM.search(tail)
        and credits
        and not combined_sums._kinds(tail)
        and not re.search(r'졸업\s*(?:까지|하려면|학점|하기)', tail)
    ):
        return '합계'
    if graduation and credits and '졸업' in tail:
        return '학점'
    if graduation or '졸업' in reading:
        if what:
            return '무엇'
        return '되는지' if re.search(r'졸업|끝|되|돼|충족|가능|충분|완료', tail) else None
    return '되는지' if said.how == '만' and re.search(r'끝|되|돼|충족|가능|충분', tail) else None


def follow(q):
    """앞의 가정을 그대로 두고 이어 묻는 말('그럼 졸업까지 몇 학점 남아?') → '학점'·'무엇'·'되는지' 또는 None."""
    q = str(q or '')
    if (
        re.search(r'\d|지금(?!\s*부터)|현재|언제|학기|학년|몇\s*(?:과목|개|번)', q)
        or combined_sums._OTHER.search(q)
        or re.search(combined_sums._IF, combined_sums._ALL_OF.sub(' ', q))
    ):
        return None
    if combined_sums._ALL_OF.search(q) and _CREDITS.search(q) and not combined_sums._kinds(q):
        return '학점'
    m = _THEN.match(q)
    if not m or len(re.sub(r'\s', '', q)) > 24 or combined_sums._kinds(q[m.end() :]):
        return None
    rest = q[m.end() :]
    if _CREDITS.search(rest) and (_LEFT.search(rest) or '졸업' in rest):
        return '학점'
    if _LEFT.search(rest) and _WHAT.search(rest):
        return '무엇'
    return '되는지' if re.search(r'졸업\S*\s*(?:할|하|되|돼|가능)|끝', rest) else None


def _supposed_before(kg, turns):
    """앞 질문들에서 이어 온 가정 → (채웠다고 본 구분들, 그때 물은 것)."""
    kinds, asked = [], None
    for q in turns:
        said, swap = read(kg, q), _SWAP.fullmatch(str(q or ''))
        if said:
            asked = asks(said) or asked
            if said.how != '도':
                kinds = said.kinds
            else:
                kinds = _union(kinds, said.kinds) if kinds else []
        elif kinds and swap and not isinstance(asked, tuple):
            new = combined_sums._kinds(swap[1])
            kinds = _union(kinds, new) if swap[2] in ('도', '까지') else new
        elif kinds and not follow(q):
            kinds = []
    return kinds, asked


def supposed(kg, turns, reading=''):
    """→ (채웠다고 볼 구분들, 물은 것, 앞에서 이어 받았는가, 이번 질문의 끝말) 또는 None. turns: 학생의 질문들(이번 질문이 끝)."""
    now = str(turns[-1] or '')
    before, asked_before = _supposed_before(kg, turns[:-1])
    if isinstance(asked_before, tuple):
        asked_before = None  # '전공은 끝이야?'는 이어받지 않는다
    said = read(kg, now)
    swap = _SWAP.fullmatch(now) if before and asked_before else None
    if swap and (not said or not asks(said, reading)) and combined_sums._kinds(swap[1]):
        new = combined_sums._kinds(swap[1])
        return _outermost(_union(before, new) if swap[2] in ('도', '까지') else new), asked_before, False, ''
    if not said:
        return (before, follow(now), True, now) if before and follow(now) else None
    kinds = said.kinds
    if said.how == '도':
        if before:
            kinds = _union(before, kinds)
        else:  # 앞 질문의 글자로는 모르고 풀이가 함께 채운다고 읽었을 때
            m = re.search(r'(?:모두|다|전부|함께|같이|까지|도)\s*(?:충족|채우|채운|채웠|이수|끝내|만족)', reading)
            kinds = combined_sums._kinds(reading[: m.start()]) if m else []
            if len(kinds) < 2:
                return None
        kinds = _outermost(kinds)
    asked = asks(_Said(kinds, said.how, said.phrase, said.tail, said.q), reading)
    if not asked and said.how == '도' and not re.search(r'[가-힣]', said.tail):
        asked = asked_before  # '(교양 다 채우면 뭐 남아?) 전공까지 채우면?'
    return (kinds, asked, False, said.tail) if asked else None


# ── 판정에서 남는 것 읽기 ──


def _lacks(res, top):
    """그 요건 안에서 아직 채워지지 않은 것들의 글. ['전공필수 과목 운영체제 빠짐', '전공선택 학점 6학점']"""
    rows, out = _rows(res), []
    for name in combined_sums._block(res, top)[1:]:
        row = rows[name]
        if row.get('결과') != '부족':
            continue
        gone = row.get('빠진 과목') or row.get('빠진 영역')
        if gone:
            name += ' %s 빠짐' % ', '.join(gone)
        elif row.get('부족'):
            name += ' %s학점' % _n(row['부족'])
        out.append(name)
    return out


def _left(res):
    """남는 요건 → [(묶음 이름, 학점, 그 안에서 빠진 것들)]. 묶음은 서로 겹치지 않는 셋이라 학점을 더해도 된다."""
    least = res.get('구분마다 더 들어야 하는 최소 학점') or {}
    out = []
    for top, name in _TOPS[:2]:
        inner = _lacks(res, top)
        if inner or _val(least.get(top)):
            out.append((name, _val(least.get(top)), inner))
    free = _val(least.get('졸업 잔여학점'))
    if free:
        out.append((_FREE_NAME, free, []))
    return out


def _least(inner):
    """빠진 영역은 학점이 가장 적은 과목 하나로 셈하므로 '최소'를 붙인다."""
    return '최소 ' if any('영역' in x for x in inner) else ''


def _show(parts):
    """_left의 값을 한 줄 글로."""
    return ', '.join(
        '%s%s%s'
        % (
            name,
            ' %s%s학점' % (_least(inner), _n(credits)) if credits else '',
            '(그 안에서 %s)' % ', '.join(inner) if inner else '',
        )
        for name, credits, inner in parts
    )


def _to_take(added):
    """더 이수했다고 본 과목들 → '전공필수 6학점(운영체제, 데이타통신) · 전공선택 21학점'."""
    credits, names = {}, {}
    for c in added:
        kind, _, area = str(c['이수구분']).partition('-')
        kind = '교양 잔여학점' if kind == '확대교양' else kind
        credits[kind] = credits.get(kind, 0) + c['학점']
        names.setdefault(kind, [])
        if not c['과목명'].startswith('(가정)'):
            names[kind].append(area or c['과목명'])
    return ' · '.join(
        '%s%s%s'
        % (
            kind,
            ' %s학점' % _n(credits[kind]) if credits[kind] else '',
            '(%s)' % ', '.join(dict.fromkeys(names[kind])) if names[kind] else '',
        )
        for kind in credits
    )


# ── '전공 다 채우면 졸업까지 몇 학점 남아?' ──


class _FilledAnswer:
    """한 판정(지금 또는 지금 듣는 과목까지)에서 그 구분들을 채웠다고 볼 때의 글."""

    def __init__(self, kg, result, courses, kinds):
        self.kinds, self.before = kinds, result
        self.res, self.added = fill(kg, result, courses, [item for _name, item in kinds])
        self.rows, self.parts = _rows(self.res), _left(self.res)
        self.filled = _josa(_names_of(kinds), '을', '를')
        self.total = _val((self.res.get('모든 요건을 채우는 데 더 들어야 할 학점') or {}).get('최소'))
        self.short = _val((self.rows.get('졸업학점') or {}).get('부족'))  # 졸업학점 합계에서 모자란 학점
        self.standard = _n(combined_sums._std(self.rows.get('졸업학점')) or 0)
        self.lack, self.over = combined_sums._rest(kg, self.res, {})
        self.undecided = 0 < self.lack <= self.over  # 졸업 잔여학점이 채워지는지 원문이 정하지 않은 때
        self.sure = [p for p in self.parts if not (self.undecided and p[0] == _FREE_NAME)]

    def text(self, asked, tail):
        """물은 것(asks의 값)에 맞는 글. 답할 수 없으면 None."""
        if not self.rows:
            return None
        if isinstance(asked, tuple):
            return self.whether_kind_ends(*asked)
        if asked == '합계':
            return self.new_total()
        if not self.sure and not self.undecided:
            return '확인한 요건은 모두 채워짐(확인하지 못한 요건은 따로 있음)'
        if not self.sure and asked != '학점':
            return '확정할 수 없음 — ' + combined_sums._maybe_rest(self.lack, self.over)
        one = combined_sums._kinds(tail)
        if len(one) == 1 and asked in ('학점', '무엇') and one[0] not in self.kinds:
            return self.left_in_kind(*one[0])
        if asked == '학점':
            return self.credits_left()
        if asked == '무엇':
            return '남는 요건: %s(%s 모두 채운 뒤에도 남음)%s%s' % (
                _show(self.parts),
                self.filled,
                self.sum_text(),
                self.note(),
            )
        return self.whether_graduates(tail)

    def note(self):
        """구분마다 채울 학점과 졸업학점 합계에서 모자란 학점이 다를 때 붙이는 말."""
        if self.undecided:
            return (
                '. 기준을 넘겨 이수한 교양·전공이 졸업 잔여학점에 들어간다면 %s학점(들어가는지는 원문이 정하지 않음)'
                % _n(self.total - self.lack)
            )
        if self.short != self.total:
            return '. 합계만 보면 졸업학점 %s학점까지 %s학점' % (self.standard, _n(self.short))
        return ''

    def at_least(self):
        return '최소 ' if any(_least(inner) for _name, _credits, inner in self.parts) else ''

    def sum_text(self):
        return '. 모두 합쳐 %s%s학점' % (self.at_least(), _n(self.total)) if self.total else ''

    def whether_kind_ends(self, big, item):
        """'전필이랑 전선만 채우면 전공은 끝이야?'"""
        mine = [p for p in self.parts if p[0] == big]
        others = [p for p in self.parts if p[0] != big]
        to_take, row = _to_take(self.added), self.rows.get(item) or {}
        if mine:
            text = '아님 — %s에서 아직 남는 요건: %s' % (big, _show(mine[:1]))
        elif to_take:
            text = '맞음 — %s 모두 채우면 %s 기준 %s학점을 채움. 그러려면 아직 이수해야 하는 것은 %s이고, 이것을 이수하면 %s은 끝남' % (
                self.filled,
                big,
                _n(combined_sums._std(row) or 0),
                to_take,
                big,
            )
        else:
            text = '맞음 — %s은 지금 이미 모두 채움(%s 이수, 기준 %s)' % (big, row.get('학생'), row.get('기준'))
        if not others:
            return text
        maybe = (
            '(기준을 넘긴 교양·전공 %s학점이 졸업 잔여학점에 들어가면 채워지지만, 들어가는지는 원문이 정하지 않음)'
            % _n(self.over)
            if self.undecided
            else ''
        )
        return text + '. %s 말고 졸업까지 따로 남는 요건: %s%s' % (big, _show(others), maybe)

    def new_total(self):
        """'전공 다 채우면 총 몇 학점 돼?'"""
        had, then = ((r.get('학점 합계') or {}).get('인정 학점') for r in (self.before, self.res))
        if had is None or then is None:
            return None
        more = sum(c['학점'] for c in self.added)
        if more:
            how = '%s학점을 더 이수해야 하고, 지금 %s학점에 더하면 %s학점' % (_n(more), _n(had), _n(then))
        else:
            how = '더 이수할 학점이 없음(지금 %s학점)' % _n(had)
        return '%s학점이 됨 — %s 모두 채우려면 %s. 졸업학점으로 인정되는 학점 기준이고, 졸업학점 %s학점까지는 %s' % (
            _n(then),
            self.filled,
            how,
            self.standard,
            '%s학점 남음' % _n(self.short) if self.short else '채워짐',
        )

    def left_in_kind(self, name, item):
        """'전공 다 채우면 교양은 몇 학점 남아?' — 채운 구분 말고 다른 구분 하나에 남는 것."""
        row, missing = self.rows.get(item) or {}, []
        if item in dict(_TOPS):
            part = next((p for p in self.parts if p[0] == dict(_TOPS)[item]), None)
            text = _show([part]) + ' 남음' if part else None
        else:
            if row.get('결과') not in ('부족', '충족'):
                return None
            missing = self.missing_in(item)
            text = '%s %s학점 남음' % (name, _n(row['부족'])) if row.get('부족') else None
        text = text or '%s에서 남는 것은 없음(이미 채움)' % name
        if missing:
            text = '%s(%s 빠짐)' % (
                text if row.get('부족') else '%s에서 아직 남음' % name,
                ', '.join(dict.fromkeys(missing)),
            )
        if self.total:
            each = ' + '.join('%s %s' % (k, _n(v)) for k, v, _i in self.parts if v)
            whole = '%s학점 남음(%s)' % (_n(self.total), each) + self.note()
        else:
            whole = '남는 학점이 없음'
        return '%s — %s 모두 채운 뒤의 값. 졸업까지 전체로는 %s' % (text, self.filled, whole)

    def missing_in(self, item):
        """그 요건 안에서 빠진 과목·영역의 이름. 이름이 없으면 요건 이름."""
        out = []
        for name in combined_sums._block(self.res, item):
            row = self.rows[name]
            names = row.get('빠진 과목') or row.get('빠진 영역') or []
            if not names and row.get('결과') == '부족' and row.get('부족') is None:
                names = [name]
            out += names
        return out

    def credits_left(self):
        """'전공 다 채우면 졸업까지 몇 학점 남아?'"""
        if not self.total:
            return '0학점 — %s 모두 채우면 학점은 모두 차지만 아직 남는 요건: %s' % (self.filled, _show(self.parts))
        with_credits = [(name, credits) for name, credits, _inner in self.parts if credits]
        split = ''
        if len(with_credits) > 1 and sum(credits for _name, credits in with_credits) == self.total:
            split = ': ' + ' + '.join('%s %s' % (name, _n(credits)) for name, credits in with_credits)
        return '%s%s학점 남음 — %s 모두 채운 뒤의 값%s. 그때 남는 요건: %s%s' % (
            self.at_least(),
            _n(self.total),
            self.filled,
            split,
            _show(self.parts),
            self.note(),
        )

    def whether_graduates(self, tail):
        """'전공만 다 채우면 졸업돼?'·'전공 다 채우면 교양만 남지?'"""
        if re.search(r'만\s*(?:더\s*)?남', tail):
            named = set()
            for name, _item in combined_sums._kinds(tail):
                big = next((b for b in ('교양', '전공') if name == b or name in combined_sums.OVER[b]), _FREE_NAME)
                named.add(big)
            if named and named == {name for name, _credits, _inner in self.parts}:
                return '맞음 — %s 모두 채운 뒤에 남는 요건: %s%s' % (self.filled, _show(self.parts), self.note())
        verdict = '아님 — ' if re.search(r'남(?:는\s*(?:거|것|건)|지|나)', tail) else '안 됨 — '
        return verdict + '%s 모두 채워도 아직 남는 요건: %s%s%s' % (
            self.filled,
            _show(self.parts),
            self.sum_text(),
            self.note(),
        )


def only(kg, user, result, courses, after, turns=()):
    """'전공만 다 채우면 졸업돼?' — 그 구분을 채웠다고 볼 때 그래도 남는 요건. → 칸(없으면 {})."""
    q = str(user.get('질문') or '')
    got = supposed(kg, [*turns, q], str(user.get('질문 풀이') or ''))
    if not got:
        return {}
    kinds, asked, carried, tail = got
    if len(kinds) > 1 and not combined_sums._apart(kinds) or any(item not in _CLASS for _name, item in kinds):
        return {}
    now = _FilledAnswer(kg, result, courses, kinds).text(asked, tail)
    if not now:
        return {}
    then = _FilledAnswer(kg, *after, kinds).text(asked, tail) if after else None
    cell = combined_sums._both(now, then, combined_sums._thru(user))
    left = _val((result.get('모든 요건을 채우는 데 더 들어야 할 학점') or {}).get('최소'))
    if carried and asked == '학점' and left:
        cell['채웠다고 보지 않은 지금 값'] = '%s학점 남음' % _n(left)
    name = _names_of(kinds) if len(kinds) > 1 else _names_of(kinds) + '만'
    return {'%s%s 모두 채웠을 때' % ('앞에서 말한 대로 ' if carried else '', name): cell}


# ── '기초교양 채우면 교양 부족분도 줄어드는 거야?' ──

_ALONG = re.compile(
    r'(%s)(?!\s*(?:말고|빼고|외))[^?.,\d]{0,14}?(?:채우|들으|이수하|메우|끝내|맞추|따)\S{0,2}면\s*[^?.,\d]{0,8}?(%s)(?:\s*\d{1,3}\s*학점)?[^?.,\d]{0,12}?(?:줄|채워|차(?=나|요|는|지)|늘|해결|빠지|충족|끝|(?:다|모두|전부)\s*(?:돼|되(?:나|는|지|요)|된))'
    % (combined_sums._WORD, combined_sums._WORD)
)
# '거기에 균교도 채우면?'
_ALONG_MORE = re.compile(
    r'\s*(?:(?:그럼|그러면|거기에|거기다|거기서|그리고|또|만약)\s*)*(%s)\s*(?:학점|과목|요건)?\s*(도|까지|은|는)?\s*(?:(?:마저|다|전부|모두|같이|더)\s*)*(?:채우|들으|이수하|메우|끝내|맞추|따)\S{0,2}면\s*(?:은|는)?\s*(?:요|여)?[\s?？!.~]*'
    % combined_sums._LIST
)


@dataclass
class _Along:
    """작은 구분들을 채우면 큰 구분이 어떻게 되는지를 물은 질문."""

    small: list  # [(구분 이름, 요건 이름)]
    big: str
    big_item: str
    whether_ends: bool  # 큰 구분이 다 채워지는지까지 물었는가

    @property
    def small_name(self):
        return _names_of(self.small)


def _read_along(q, turns):
    """질문 → _Along 또는 None. '거기에 균교도 채우면?'이면 앞 질문(넷까지)에서 처음 말한 것부터 이어 온다."""
    m, chain = _ALONG.search(q), []
    if not m:
        back = [q, *(str(t) for t in reversed(turns))]
        while back and len(chain) < 4 and not _ALONG.search(back[0]) and _ALONG_MORE.fullmatch(back[0]):
            chain.insert(0, _ALONG_MORE.fullmatch(back.pop(0)))
        if not chain or not back:
            return None
        q = back[0]
        m = _ALONG.search(q)
    if not m or combined_sums._OTHER.search(q) or re.search(r'(?:최소|심화)\s*전공', q):
        return None
    lead = q[: m.start(2)]
    small, big = combined_sums._kinds(lead), combined_sums._kinds(m[2])
    if chain:
        added = []
        for more in chain:
            if big and big[0][0] == '교양' and re.fullmatch(r'\s*(?:교양\s*)?잔여\s*(?:학점)?', more[1]):
                kinds = [('교양 잔여학점', '교양 잔여학점')]
            else:
                kinds = combined_sums._kinds(more[1])
            added = added + kinds if more[2] in ('도', '까지') else kinds
        small = _union(small, added) if chain[-1][2] in ('도', '까지') else added
    elif len(small) > 1 and not (
        len(small) == 2
        and re.search(r'(?:이랑|랑|하고|과|와|,|·|및)\s*(?:\S{1,8}\s*){1,3}$', lead)
        and not re.search(r'말고|빼고|아니라|대신|보다|또는|거나|이나|중', lead)
    ):
        return None
    if (
        not small
        or len(big) != 1
        or any(name not in combined_sums.OVER.get(big[0][0], ()) or item not in _CLASS for name, item in small)
    ):
        return None
    ends = re.search(
        r'채워|차(?=나|요|는|지)|해결|충족|끝|(?:다|모두|전부)\s*(?:돼|되|된)', m[0][m.start(2) - m.start() :]
    )
    return _Along(small, *big[0], bool(ends))


def along(kg, user, result, courses, after, turns=()):
    """'기초교양 빠진 거 채우면 그 교양 부족분도 같이 줄어드는 거야?' — 작은 구분을 채웠을 때 그것이 든 큰 구분의 값."""
    asked = _read_along(str(user.get('질문') or ''), turns)
    if not asked:
        return {}
    now = _along_text(kg, result, courses, asked)
    if not now:
        return {}
    then = _along_text(kg, *after, asked) if after else None
    key = '%s 채우면 %s에 함께 반영되는 값' % (_josa(asked.small_name, '을', '를'), asked.big)
    return {key: combined_sums._both(now, then, combined_sums._thru(user))}


def _along_text(kg, before, courses, asked):
    """한 판정에서 작은 구분들을 채웠을 때 큰 구분의 글. 큰 구분의 판정이 없으면 None."""
    res, added = fill(kg, before, courses, [item for _name, item in asked.small])
    old, new = _rows(before).get(asked.big_item) or {}, _rows(res).get(asked.big_item) or {}
    if not new or old.get('결과') not in ('부족', '충족'):
        return None
    rest = _show([p for p in _left(res) if p[0] == asked.big])
    still = ' 그래도 남는 것: %s' % rest if rest else ''
    # 학점 합계는 찼어도 빠진 필수 과목·영역이 있으면 끝난 것이 아니다
    not_ended = asked.whether_ends and bool(rest)
    if not sum(c['학점'] for c in added):
        return ('아님 — ' if not_ended else '') + _nothing_to_add(asked, added, still)
    if not _val(old.get('부족')):
        verdict = '아님 — ' if not_ended else '맞음 — ' if asked.whether_ends else ''
        return verdict + _already_enough(kg, asked, added, old, new, still)
    text = _lack_reduced(asked, added, before, old, new)
    if still and (asked.whether_ends or not _val(new.get('부족'))):
        text += '.%s' % still
    return ('아님, 줄어들지만 다 채워지지는 않음 — ' if not_ended else '맞음 — ') + text


def _real_names(added):
    return [c['과목명'] for c in added if not c['과목명'].startswith('(가정)')]


def _names_to_take(added):
    """'(운영체제, 인문예술)' — 더 이수했다고 본 과목과 영역의 이름. 아홉이 넘으면 빈 글."""
    names = _real_names(added)
    areas = [str(c.get('이수구분') or '').split('-', 1) for c in added if c['과목명'].endswith('영역 과목')]
    names = [x for x in dict.fromkeys([*names, *(a[1] for a in areas if len(a) > 1)]) if not x.endswith('영역 과목')]
    return '(%s)' % ', '.join(names) if names and len(names) <= 9 else ''


def _nothing_to_add(asked, added, still):
    """작은 구분에서 더 들을 학점이 없을 때."""
    names = _real_names(added)
    unknown = [c['과목명'][len(OPEN_SET) :] for c in added if c['과목명'].startswith(OPEN_SET)]
    if names:
        why = '남은 과목은 0학점 %s' % ', '.join(names)
        end = ' %s까지 이수하면 %s 요건은 모두 채워짐(아직 이수하지 않았으면 끝난 것이 아님)' % (
            ', '.join(names),
            asked.big,
        )
    else:
        why = '학점은 이미 채움%s' % (
            ', 다만 %s 이수한 과목으로 채워지는지 원문이 정하지 않음' % _josa(', '.join(unknown), '은', '는')
            if unknown
            else ''
        )
        end = ' %s 요건은 이미 채움' % asked.big
    return '%s 더 들을 학점이 없어(%s) %s 학점은 그대로.%s' % (
        _josa(asked.small_name, '은', '는'),
        why,
        asked.big,
        still or end,
    )


def _already_enough(kg, asked, added, old, new, still):
    """큰 구분의 학점 합계는 이미 기준을 채웠을 때."""
    cap, then = combined_sums._credit_cap(kg), _val(new.get('학생'))
    capped = asked.big == '교양' and cap and then > cap
    return '%s 학점 합계는 이미 기준을 채웠고(%s학점), %s %s학점%s을 더 이수하면 %s학점이 됨%s.%s' % (
        asked.big,
        _n(_val(old.get('학생'))),
        asked.small_name,
        _n(sum(c['학점'] for c in added)),
        _names_to_take(added),
        _n(then),
        '(졸업학점에는 %s학점까지만 인정)' % _n(cap) if capped else '',
        still,
    )


def _lack_reduced(asked, added, before, old, new):
    """큰 구분의 부족이 몇 학점에서 몇 학점으로 줄어드는지."""
    had, then = _val(old.get('학생')), _val(new.get('학생'))
    lack, left = _val(old.get('부족')), _val(new.get('부족'))
    more = sum(c['학점'] for c in added)
    kind_of = lambda c: str(c.get('이수구분') or '')

    def why(name, item):
        """학점은 이미 찼는데 영역이 빠져 더 들어야 하는 구분이면 그 까닭."""
        if (_rows(before).get(item) or {}).get('결과') != '충족':
            return ''
        areas = dict.fromkeys(
            kind_of(c).split('-', 1)[-1]
            for c in added
            if kind_of(c).startswith(name + '-') and not c['과목명'].startswith('(가정)')
        )
        if not areas:
            return ''
        return '(%s 학점 합계는 이미 찼지만 %s에서 1과목이 빠져 있어 그 과목이 더 필요함)' % (name, '·'.join(areas))

    each = [
        (name, sum(c['학점'] for c in added if kind_of(c).startswith('확대교양' if name == '교양 잔여학점' else name)))
        for name, _item in asked.small
    ]
    # 여러 구분을 채우면 구분마다의 학점을 모두 더해 보인다(더한 값이 맞아떨어질 때만)
    if len(asked.small) > 1 and sum(v for _name, v in each) == more and had + more == then:
        return '%s 모두 채우면 %s %s학점이 됨(지금 %s + %s). 기준까지 부족은 %s학점에서 %s학점으로 줄어듦' % (
            _josa(asked.small_name, '을', '를'),
            _josa(asked.big, '은', '는'),
            _n(then),
            _n(had),
            ' + '.join('%s %s%s' % (n, _n(v), why(n, item)) for (n, v), (_n0, item) in zip(each, asked.small)),
            _n(lack),
            _n(left),
        )
    return '%s %s학점%s을 더 이수하면 %s %s학점에서 %s학점이 되어(%s에서 들은 학점만큼 %s 학점도 늘어남) 부족이 %s학점에서 %s학점으로 줄어듦' % (
        asked.small_name,
        _n(more),
        why(*asked.small[0]) or _names_to_take(added) if len(asked.small) == 1 else '',
        _josa(asked.big, '은', '는'),
        _n(had),
        _n(then),
        asked.small_name,
        asked.big,
        _n(lack),
        _n(left),
    )


# ── '(전공필수 뭐 남았어?) 나머지는 다 채운 거지?' ──

_OTHERS_MET = re.compile(
    r'\s*(?:(?:그럼|그러면|그리고|근데|아|오|응|네)\s*)*(?:나머지|(?:그|이|저)(?:거|것)(?:들)?\s*(?:만\s*)?(?:말고|빼고|외에|제외하고|빼면)|다른\s*(?:거|것|건|요건|조건|부분))\S{0,2}\s*(?:(?:나머지|다른\s*(?:거|것|건|요건)|요건|조건|학점|거|것|이제)\S{0,1}\s*)*'
    r'(?:(?:다|모두|전부|싹|이미)\s*)*(?:채운|채웠|채워|충족|만족|된|됐|됨|되었|끝난|끝났|끝|한|했|문제\s*없|이상\s*없|괜찮|완료|안\s*부족|부족\s*(?:한\s*(?:거|것|건)\s*)?없)[^?]{0,10}[?？\s!.~]*'
)
# '자유선택 말고 다른 건 다 됐어?'·'전필 빼면 다 한 거야?'
_BUT_NAMED = re.compile(
    r'\s*(?:(?:그럼|그러면|그리고|근데|아|오|응|네|나|난|저|전|이제|지금|혹시)\s+)*([^?!.,]{2,20}?)\s*(?:만\s*)?(?:말고|말곤|빼고|빼면|빼곤|빼놓고|제외하고|제외하면|제외하곤|외에)(?:는|은|도)?\s*(?:(?:나머지|다른\s*(?:거|것|건|요건|조건|부분)|요건|조건|졸업\s*요건|이제)(?:은|는|들은|들|도)?\s*)*'
    r'(?:(?:다|모두|전부|싹|이미)\s*)*(?:채운|채웠|채워|충족|만족|된|됐|됨|되었|끝난|끝났|끝|한|했|문제\s*없|이상\s*없|괜찮|완료)[^?]{0,10}[?？\s!.~]*'
)
# 앞 질문이 모자란 것 전체를 물은 말('뭐가 부족해?')
_ALL_LACK = re.compile(
    r'\s*(?:(?:나|난|저|전|저는|나는|내가|제가|지금|현재|아직|졸업|까지|졸업까지|졸업하려면|졸업하려고|할려면|하려면|근데|그럼|그러면|아|야|혹시|그래서|이제|앞으로|더|졸업\s*요건|요건|조건|중에?)(?:은|는|에|에서|이|가)?\s*)*(?:(?:뭐|뭘|뭔|무엇|어떤\s*(?:거|게|요건))\S{0,2}\s*(?:(?:더|아직|좀|또|제일|가장|얼마나)\s*)*(?:부족|모자|남|빠[졌진]|덜|안\s*(?:채|들)|못\s*(?:채|들)|채워야|들어야|이수해야)\S*(?:\s*(?:돼|되\S*|하\S*|해|있\S*|거\S*|채웠\S*|들었\S*|말해\S*|알려\S*|정리\S*|보여\S*|얘기\S*|가르쳐\S*|좀))*|(?:부족한|모자란|모자라는|남은|빠진|비는|덜\s*채운|안\s*채운|못\s*채운)\s*(?:거|것|게|건|걸|요건|부분|조건)?\S{0,2}\s*(?:(?:뭐|뭔|무엇|있|알려|다|전부|모두|좀|또|더|말해|보여|줘|정리|얘기|가르쳐)\S{0,6}\s*)*)\s*[?？.!~ㅋㅎㅠㅜ\s]*'
)


def others(kg, user, result, courses, after, turns=()):
    """앞에서(또는 '~ 말고'로) 말한 구분·과목을 채웠다고 볼 때 남는 요건이 있는가. → 칸(없으면 {})."""
    named = _named_before(kg, str(user.get('질문') or ''), str((turns or [''])[-1] or ''))
    if named is None:
        return {}
    rows, kinds = result.get('요건별') or [], combined_sums._kinds(named)
    unknown = [r['요건'] for r in rows if r.get('결과') == '확인하지 못함']
    tail = '(원문이 정하지 않아 가리지 못한 요건: %s)' % ', '.join(unknown) if unknown else ''
    if kinds:
        if any(item not in _CLASS for _name, item in kinds):
            return {}
        name = _names_of(kinds)

        def text(res, taken):
            filled, _added = fill(kg, res, taken, [item for _name, item in kinds])
            return _rest_met(kg, filled, name, tail, _only_free_undecided)

    else:
        lacking = [r['요건'] for r in rows if r.get('결과') == '부족']
        if not lacking or combined_sums._OTHER.search(named):
            return {}
        if _ALL_LACK.fullmatch(named):
            text = '맞음 — 모자란 요건(%s) 말고 나머지 확인한 요건은 모두 채움%s' % (', '.join(lacking), tail)
            return {'모자란 요건%s' % OTHERS_KEY: {'답': text}}
        things = _things_named(judging.BASE_KG or kg, named)  # '(데이타통신 아직 남았지?) 나머지는 다 채운 거지?'
        if not things:
            return {}
        name = things.name

        def text(res, taken):
            passed = _judge_with(kg, result, taken, things.as_taken(taken))
            return _rest_met(kg, passed, name, tail, lambda _name, maybe, _tail: '확정할 수 없음 — ' + maybe)

    now = text(result, courses)
    if not now:
        return {}
    return {name + OTHERS_KEY: combined_sums._both(now, text(*after) if after else None, combined_sums._thru(user))}


def _named_before(kg, q, prev):
    """'나머지'가 무엇 말고 나머지인지를 적은 글: 앞 질문이나 '~ 말고'의 앞말. 그런 물음이 아니면 None."""
    if _OTHERS_MET.fullmatch(q):
        about_lack = re.search(r'부족|모자|남|빠[진졌]|덜|채[웠운]|충족|뭐|다\s', prev)
        return prev if about_lack and not re.search(r'면(?:\s|[?？]|$)', q) else None
    m = _BUT_NAMED.fullmatch(q)
    if not m:
        return None
    named = m[1]
    if combined_sums._kinds(named) or _one_thing(kg, named):
        return named
    things = [p for p in re.split(r'\s*[,·]\s*|\s*(?:이랑|랑|하고|와|과|그리고)\s+', named) if p.strip()]
    return named if 2 <= len(things) <= 4 and all(_one_thing(kg, p) for p in things) else None


def _rest_met(kg, res, name, tail, when_undecided):
    """name을 채웠다고 본 판정에서 나머지 요건이 다 찼는지의 글. 판정이 없으면 None."""
    if not _rows(res):
        return None
    parts = _left(res)
    if not parts:
        return '맞음 — %s 말고 나머지 확인한 졸업 요건은 모두 채움%s' % (name, tail)
    lack, over = combined_sums._rest(kg, res, {})
    maybe = combined_sums._maybe_rest(lack, over)
    sure = [p for p in parts if not (0 < lack <= over and p[0] == _FREE_NAME)]
    if not sure:
        return when_undecided(name, maybe, tail)
    return '아님 — %s 말고도 아직 남은 요건: %s%s' % (name, _show(sure), '. ' + maybe if len(sure) < len(parts) else '')


def _only_free_undecided(name, maybe, tail):
    """졸업 잔여학점만 원문이 정하지 않아 갈릴 때의 글."""
    tail = re.sub(r'졸업 잔여학점(?:, )?|, 졸업 잔여학점', '', tail)
    others_left = re.search(r': \S', tail) and not re.search(r': \)', tail)
    return '졸업 잔여학점 하나만 확정할 수 없고 그 밖의 확인한 요건은 모두 채움(%s 제외) — %s%s' % (
        name,
        maybe,
        tail if others_left else '',
    )


def _courses_called(base, word):
    """줄임말까지 이어 본 과목 이름들('데통' → {'데이타통신'})."""
    from ..understanding import confirmation

    index = confirmation.index(base)
    for form in confirmation._forms(word):
        key = confirmation._key(form)
        codes = sorted(index.key.get(key) or []) or confirmation.shortened(index, key)
        if codes:
            return {base.courses[c]['name'] for c in codes if c in base.courses}
    return set()


def _balanced_areas(base):
    return [base.nodes[p] for p in base.targets(judging.Rules(base).a('균형교양'), '구성')]


def _one_thing(kg, text):
    """과목 하나나 균형교양 영역 하나를 말한 것인가 — 원래 이름이거나, 한 과목으로만 이어지는 줄임말('데통')."""
    base = judging.BASE_KG or kg
    flat = re.sub(r'\s|(?:과목|수업|영역)$', '', str(text or ''))
    for n in [*base.courses.values(), *_balanced_areas(base)]:
        if len(n['name']) >= 3 and re.sub(r'\s', '', n['name']) == flat:
            return True
    return len(flat) >= 2 and len(_courses_called(base, flat)) == 1


@dataclass
class _Things:
    """앞에서 말한 과목들과 균형교양 영역들."""

    base: object
    courses: list
    areas: list
    name: str

    def as_taken(self, courses):
        """이들을 이수했다고 볼 때 성적표에 더할 과목들."""
        added = []
        for name in self.courses:
            node = next(n for n in self.base.courses.values() if n['name'] == name)
            attrs = node['attrs']
            kind = str(attrs.get('classification') or '')
            if attrs.get('area') and kind in ('기초교양', '균형교양'):
                kind += '-' + str(attrs['area'])
            course = _assumed_course(kind, attrs.get('code'), name, attrs.get('credits'))
            added += [course] * _times_left(self.base, node, courses)
        rules = judging.Rules(self.base)
        for name in self.areas:
            area = next(n['id'] for n in _balanced_areas(self.base) if n['name'] == name)
            credits = _smallest_credits(self.base, rules, area)
            added.append(_assumed_course('균형교양-' + name, '(가정)0', name + ' 영역 과목', credits))
        return added


def _things_named(base, said):
    """글에서 말한 과목·균형교양 영역(넷까지) → _Things. 무엇을 말했는지 모르면 None."""
    flat = re.sub(r'\s', '', said)
    areas = [n['name'] for n in _balanced_areas(base) if n['name'] in flat]
    names = {n['name'] for n in base.courses.values() if len(n['name']) >= 3 and n['name'] in flat}
    rest, courses = flat, []
    for name in sorted(names, key=len, reverse=True):  # '고급자료구조' 안의 '자료구조'는 따로 말한 과목이 아니다
        if name in rest:
            courses.append(name)
            rest = rest.replace(name, ' ')
    for word in re.findall(r'[가-힣A-Za-z0-9]{2,14}', said):  # '고자구 남았어?'
        called = _courses_called(base, word) if word in rest else set()
        if len(called) == 1 and not called & set(courses):
            courses += called
    if not 1 <= len(courses) + len(areas) <= 4:
        return None
    in_order = sorted(courses, key=lambda x: flat.find(x) if x in flat else len(flat))
    return _Things(base, courses, areas, '·'.join([*in_order, *areas]))


# ── 질문 풀이에 가정을 적기 ──


def _joined(names):
    """['전공필수', '전공선택'] → '전공필수와 전공선택을'"""
    return ''.join(_josa(n, '과 ', '와 ') for n in names[:-1]) + _josa(names[-1], '을', '를')


def reading(kg, user, cell):
    """앞의 가정을 이어 받은 답이면 질문 풀이에 그 가정을 적는다(적지 않으면 작성 모델이 지금 값으로 답하기 쉽다). 아니면 None."""
    said = str(user.get('질문') or '').strip()
    rest = next((k for k in cell if k.endswith(OTHERS_KEY)), None)
    if rest:
        return '%s — %s은 모두 채웠는지 묻는다' % (said, rest)
    along_keys = (re.fullmatch(r'(.+?)[을를] 채우면 (.+?)에 함께 반영되는 값', k) for k in cell)
    m = next((m for m in along_keys if m), None)
    if m:
        small, big = m[1], m[2]
        if '·' in small and small.replace('·', '') not in re.sub(r'[\s·,]', '', said):
            return (
                '앞 질문에 이어 %s 함께 모두 채우는 경우를 묻는다(마지막에 말한 것 하나만 더하는 것이 아님). 그렇게 채우면 %s 학점은 모두 얼마가 되고, 그것으로 %s 요건까지 다 채워지는지'
                % (
                    _joined(small.split('·')),
                    big,
                    big,
                )
            )
        return (
            '%s — %s에서 모자란 것을 모두 채우면 %s 학점은 얼마가 되고, 그것으로 %s 요건까지 다 채워지는지 묻는다'
            % (
                said,
                small,
                big,
                big,
            )
        )
    carried = next((k for k in cell if k.startswith('앞에서 말한 대로 ') and k.endswith(' 모두 채웠을 때')), None)
    if not carried:
        return None
    name = re.sub(r'만$', '', carried[len('앞에서 말한 대로 ') : -len(' 모두 채웠을 때')])
    return '%s — 앞에서 말한 대로 %s%s 모두 채웠다고 볼 때의 값을 묻는다(지금 상태가 아니라 가정)' % (
        said,
        name,
        _josa(name, '을', '를')[-1],
    )
