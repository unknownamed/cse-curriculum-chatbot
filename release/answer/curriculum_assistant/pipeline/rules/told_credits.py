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
