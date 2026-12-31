"""성적표가 없는 학생이 이 대화에서 '이미 들었다'고 말한 학점: '교양 25학점이랑 전공 3학점이에요' → {'교양': 25, '전공': 3, '전체': 28}.

이어 묻는 질문에서도 처음 말한 값을 쓰도록 지금까지의 말을 모두 차례로 읽고, 나중에 고쳐 말한 값이 앞의 값을 덮는다.
'12학점만 들으면'·'3학점 더'·'이번에 18학점 신청'처럼 아직 듣지 않은 학점은 넣지 않는다 — 넣으면 뺄셈이 통째로 틀린다."""

import re

_KIND = (
    ('전공필수', r'전공\s*필수|전필'),
    ('전공선택', r'전공\s*선택|전선'),
    ('기초교양', r'기초\s*교양|기교'),
    ('균형교양', r'균형\s*교양|균교'),
    ('확대교양', r'확대\s*교양|(?:나머지|기타|그\s*밖의?|일반)\s*교양'),
    ('자유선택', r'자유\s*선택|자선|잔여\s*학점'),
    ('전공', r'전공'),
    ('교양', r'교양'),
)
_ANY_KIND = '|'.join('(?P<k%d>%s)' % (i, p) for i, (_name, p) in enumerate(_KIND))
_NUMBER = re.compile(r'(?<![\d.])(\d{1,3})(?![\d.]*\d)\s*(학점)?')
_NOT_CREDIT = re.compile(r'^\s*(?:학번|학년|학기|과목|개|월|일|명|년|번|시|점|급|주|차)')
# 숫자 바로 뒤의 말로 아직 듣지 않은 학점을 가린다
_NOT_YET = re.compile(
    r'^\s*(?:짜리|씩|정도|쯤|만|밖에|을|를|은|는|이나)*\s*(?:더(?!\s*많)|들으면|들을|들어야|들어도|신청|듣는|듣고\s*있|수강\s*중|채워|채우|필요|모자|부족|남|드[랍롭]|빼|빠|비|미리|추가|이수해야|이수하면|꽉)'
)
_ABOUT_PLAN = re.compile(r'(?:이번(?:에|\s*학기)|다음|담\s*학기|계절|방학|배분|기준|최소|최대|졸업|권장|원래|계획)[^.,?!]{0,12}$')
_SUPPOSED = re.compile(r'^\s*(?:학점)?\s*(?:을|를)?\s*(?:이면|이라면|면|이라\s*치|이라고\s*치)')
_NONE_AT_ALL = r'\S{0,3}\s*(?:아직\s*)?(?:하나도|한\s*과목도|전혀|아예)\s*(?:(?:안|못)\s*들(?!어도|으면|을|어야)|없)'
_ALL_OF = re.compile(r'(\d{1,3})\s*(?:학점)?\s*(?:은|는|이|가)?\s*(?:전부|모두|다)\s*(?:%s)' % _ANY_KIND)  # '24는 전부 전공선택'
_ONE_TERM = re.compile(r'(?:([1-4])\s*학년\s*)?([12])\s*학기(?!\s*까지)[^\d.?!]{0,16}$')


def _kind_before(text):
    """숫자 앞에서 가장 가까운 구분. 사이에 다른 숫자가 있으면 그 숫자의 구분이다."""
    tail = re.split(r'\d', text[-26:])[-1]
    found = [m for m in re.finditer(_ANY_KIND, tail)]
    if not found or len(tail) - found[-1].end() > 14:
        return None
    return next(name for i, (name, _p) in enumerate(_KIND) if found[-1]['k%d' % i])


def _one(text, first):
    """말 하나에서 읽은 {구분: 학점}과 {(학년, 학기): 학점}. first: 대화의 첫 질문인가."""
    had, by_term, year = {}, {}, None
    for name, pattern in _KIND:
        if re.search('(?:%s)%s' % (pattern, _NONE_AT_ALL), text):
            had[name] = 0.0
    for m in _ALL_OF.finditer(text):
        had[next(name for i, (name, _p) in enumerate(_KIND) if m['k%d' % i])] = float(m[1])
    until = re.search(r'까지|끝나|끝났|마쳤|마친|마치고|다녔', text)
    for m in _NUMBER.finditer(text):
        before, after = text[: m.start()], text[m.end() :]
        kind = _kind_before(before)
        term = _ONE_TERM.search(before)
        if _NOT_CREDIT.match(after) or not m[2] and not kind and not (term and re.search(r'들었|들은|땄|이수', text)):
            continue
        if _NOT_YET.match(after) or _ABOUT_PLAN.search(before) or _SUPPOSED.match(after) and not until:
            continue
        if before.rstrip().endswith('(') and (not kind or re.search(r'교양을|전공을', before[-16:])):  # '교양을 글쓰기 하나(3학점)'
            continue
        if term and not kind:
            year = int(term[1]) if term[1] else year
            by_term[(year, int(term[2]))] = float(m[1])
            continue
        if not kind and not first and not re.search(r'총|합|까지|들었|들은|땄|이수', text):
            continue
        had[kind or '전체'] = float(m[1])
    return had, by_term


def read(said, finished=None):
    """지금까지의 말에서 읽은 이수 학점. finished: 마친 정규 학기 수 — 학기마다 따로 말한 학점은 그 학기를 모두 말했을 때만 더한다."""
    had, by_term = {}, {}
    for i, text in enumerate(said):
        one, terms = _one(re.sub(r'\s+', ' ', str(text)), i == 0)
        if '전체' not in one and {'전공', '교양'} & set(one):  # 구분을 새로 말했으면 앞에서 더해 둔 총 학점은 다시 셈한다
            had.pop('전체', None) if had.get('전체') is not None and i and {'전공', '교양'} <= set(had) | set(one) else None
        had.update(one)
        by_term.update(terms)
    if '전체' not in had and by_term and finished and len(by_term) == finished:
        had['전체'] = sum(by_term.values())
    return complete(had)


# '95예요', '104 땄고', '난 99' — 구분도 '학점'도 말하지 않은 총 학점. 앞에서 마친 학기를 말했을 때만 읽는다
_BARE_TOTAL = re.compile(
    r'(?<![\d.\-])(\d{2,3})(?![\d.]*\d)\s*(?:학점)?\s*(?:(?:밖에|정도|쯤)\s*)?(?:이에요|예요|에요|이야|야(?![가-힣])|임(?![가-힣])|입니다|인데|이고|이거든|이라서?|땄|따\s*놨|들었(?!으면)|들음|채웠|받았|이요|요(?![가-힣]))'
    r'|^\s*(?:(?:난|나는?|저는?|전|지금|총|현재)\s*){1,2}(\d{2,3})\s*(?:학점)?\s*[.~!ㅋㅎㅠ]*$'
)
# 고르기가 풀어 쓴 '…까지 95학점을 이수한 상태에서', '15학점을 수강 중'
_READ_TOTAL = re.compile(r'(\d{1,3})\s*학점(?:을|를|만)?\s*(?:만\s*)?(?:이수|취득|수강)(?:한|했|하고|하여|해서?\s)')
_READ_NOW = re.compile(r'(\d{1,3})\s*학점(?:을|를)?\s*(?:현재\s*|지금\s*)?(?:수강|이수|듣는)\s*중')
_YEAR_TOTAL = re.compile(r'([1-4])\s*학년\s*(?:때|에)\S{0,2}\s*(?:\S+\s+)?(\d{1,3})\s*(?:학점)?\s*(?:들었|땄|이수|채웠|받았)')


def bare_total(said, reading):
    """구분 없이 짧게 말한 총 학점. 이번 질문을 고르기가 풀어 쓴 문장이 있으면 그것을 먼저 본다."""
    for m in _READ_TOTAL.finditer(reading):
        if not re.search(r'(?:%s)\S{0,2}\s*$|(?:에|만)\s*$' % '|'.join(p for _n, p in _KIND), reading[max(0, m.start() - 12) : m.start()]):
            return float(m[1])
    for text in reversed(said):
        for m in _BARE_TOTAL.finditer(text):
            before = text[: m.start()]
            if not _ABOUT_PLAN.search(before) and not _kind_before(before) and not re.search(r'(?:평점|점수|토익|성적|학번은?|번호)\S{0,2}\s*$', before):
                return float(m[1] or m[2])
    return None


_SAID_NOW = re.compile(r'이번(?:에|\s*학기(?:에|는|엔)?)\s*(?:총\s*)?(\d{1,2})\s*(?:학점)?\s*(?:을|를)?\s*(?:듣는|듣고|신청했|신청해|수강)')


def taking_now(said, reading):
    """지금 듣고 있다고 말한 총 학점. 고르기가 풀어 쓴 문장을 먼저 보고, 없으면 앞에서 한 말을 본다."""
    m = _READ_NOW.search(reading)
    if m and not re.search(r'(?:%s)\S{0,2}\s*$' % '|'.join(p for _n, p in _KIND), reading[max(0, m.start() - 10) : m.start()]):
        return float(m[1])
    return next((float(m[1]) for m in map(_SAID_NOW.search, reversed(said)) if m), None)


def years_told(said):
    """'1학년 때는 36학점 들었거든요' → {1: 36}."""
    return {int(m[1]): float(m[2]) for text in said for m in _YEAR_TOTAL.finditer(text)}


def complete(had):
    """전공필수 + 전공선택 = 전공, 교양 + 전공 + 자유선택 = 총 학점. 말한 총 학점이 그 합보다 작으면 잘못 읽은 것으로 본다."""
    had = dict(had)
    if '전공' not in had and {'전공필수', '전공선택'} <= set(had):
        had['전공'] = had['전공필수'] + had['전공선택']
    if '전공' in had and '전공선택' in had and '전공필수' not in had and had['전공'] >= had['전공선택']:
        had['전공필수'] = had['전공'] - had['전공선택']
    if '교양' not in had and {'기초교양', '균형교양'} <= set(had):
        had['교양'] = had['기초교양'] + had['균형교양'] + had.get('확대교양', 0)
    if {'전공', '교양'} <= set(had):
        total = had['전공'] + had['교양'] + had.get('자유선택', 0)
        if had.get('전체', -1) < total:
            had['전체'] = total
    return had


def by_term_total(said):
    """학기를 붙여 말한 학점의 합('2학년 1학기에 15학점 들었어요')."""
    terms = {}
    for text in said:
        terms.update(_one(re.sub(r'\s+', ' ', str(text)), True)[1])
    return sum(terms.values())
