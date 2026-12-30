"""성적표의 과목을 질문에 말한 조건(언제·구분·성적·학점)으로 거르고 더한 값을 만든다. 모델 없음.

'지난 학기에 딴 학점', '전공에서 C 받은 과목', '학기별로 몇 학점씩 들었어?', '권장 학기에 맞게 들은 거야?'처럼
본인의 이수 과목을 거르거나 세어야 답할 수 있는 질문을 맡는다. 들어오는 곳은 extra이고, 결과는 작성 입력에 더할 칸 하나다.
질문의 말을 조건으로 다 읽지 못하면 아무것도 붙이지 않는다. 구분·영역 이름은 그래프에서 읽는다."""

import re
from dataclasses import dataclass

from . import course_lists  # combined_sums가 course_lists보다 먼저 불리면 서로 부르는 차례가 엉킨다
from . import combined_sums, judging, my_record, question_focus, requirement_values, transcript_context

KEY = '질문의 조건에 맞는 이수 과목'
PREV = '(셈에만 쓰는 앞 질문)'
ERASED = '위 수에 들어 있지만 뒤에 다시 이수해 졸업학점으로는 세지 않는 기록'
_TERM_ORDER = {'1': 0, '하계': 1, '2': 2, '동계': 3}

# 이 파일이 맡지 않는 질문(앞으로 들을 것, 기준·규정, 다른 사람 …)
_NO = re.compile(
    r'언제\s*(?:나(?!왔|온)|떠|뜨|발표|공개|올라)|정정|이의\s*신청|빼고|빼면|빼도|말고|제외|안\s*(?:들|받|나|한|했)|못\s*(?:들|받|한|했)|(?:듣|받|이수하)지\s*(?:않|못)|미이수|남은|남았|(?<![가-힣])더(?![가-힣])|추가로|앞으로|들어야|들을|이수할|이수해야|채워|신청|열리|열려|열림|개설|편성|배치|로드맵|추천|가능|인정|졸업|친구|동생|선배|후배|면제|재수강|재이수|다시|평점|평균|기준|최소|최대|부족|모자|충족|[가-힣]면(?=\s|[,.?？]|$)|포함|합치|합쳐|더하|더해|통과|부터|이후|이전|끝|마치|마쳤|학기\s*(?:인데|이고|이야|이라|라서|재학|다니)|학년\s*(?:인데|이고|이야|이라|라서|재학|다니)|제일|가장|젤|최고|최저|비교|차이|보다|까지|이상한|권장|필요'
)
# 때
_LAST = re.compile(r'(?:지난|저번|직전|전번|바로\s*전)\s*(?:번\s*)?학기')
_NOW = re.compile(
    r'(?:이번|요번)\s*학기|지금\s*(?:학기|듣|수강)|듣고\s*있|듣는\s*(?:중|과목|거|것|전공|교양)|수강\s*(?:중|하는)'
)
_FIRST = re.compile(r'(?:맨\s*)?첫\s*학기|입학하(?:고|자마자)')
_SEASON = re.compile(r'계절|하계|동계|(?:여름|겨울)\s*(?:학기|방학|에|때|동안)')
# 하나의 때로 정하지 못하는 말
_ODD = re.compile(
    r'(?:지지난|저저번|전전|다음|담|다다음)\s*학기|작년|올해|재작년|내년|최근|요즘|몇\s*학[기년]|어느\s*학[기년]|학기\s*(?:별|마다|당)|학년\s*(?:별|마다|당)|매\s*학기|\d\s*학기\s*(?:동안|째|차)'
)
# '1.2학년 때'·'1학년 2학년 때'
_LEVELS = re.compile(
    r'(?<![\d\-.])([1-4](?:\s*(?:학년)?\s*(?:때)?\s*(?:,|·|\.|~|∼|-|/|과|와|이랑|랑|하고|및|부터|\s)\s*[1-4])+)\s*학년(?!\s*[12]\s*학기)'
)
# 들었다는 말
_TOOK = re.compile(
    r'들은|들었|들엇|이수한|이수했|이수하|이수학점|수강한|수강했|받은|받았|받앗|땄|딴|뜬|떴|나온|나왔|맞은|취득|채운|성적|듣는|듣고|듣지|뭐였|얼마였|있었'
)
_HAD = re.compile(r'이수한|들은|수강한|취득한|받은|수강\s*중|수강하는|듣는|듣고\s*있')
# 성적·학점
_BARE = re.compile(
    r'(?<![A-Za-z0-9])([ABCD])(?![A-Za-z0-9+])\s*(?:학점|성적)?\s*(?:를|을|이|가|로|만|은|는)?\s*(?:받|뜬|떴|뜨|나온|나왔|맞|몇|있|인\s)'
)
_CREDIT = re.compile(r'(?<![\d.])([0-9])\s*학점\s*(?:짜리|인\s*(?:과목|거|것|게|건|수업)|과목|수업)')
# 앞 질문에 기댄 말
_BACK = re.compile(
    r'그\s*중|거기|그때|그\s*학기|이\s*중|저\s*중|^\s*(?:그럼|그러면|그리고|근데|아\s*그리고)?\s*\S{1,8}(?:은|는|도)?\s*(?:요|여|욤)?\s*[?？]*\s*$'
)
# '1학년 때는 몇 학점 들었어?': 앞에서 물은 것과 견주는 말이라 구분·성적은 앞 질문의 것
_VERSUS = re.compile(
    r'(?:때|학기|학년|방학|20\d\d년도?)(?:에)?(?:는|은|엔|만)(?![가-힣])|땐(?![가-힣])|(?:때|학기에?|방학에?)\s*(?:들은|이수한|딴|받은)\s*(?:건|거는|것은|거|게|것이)(?![가-힣])'
)
# '(지난 학기에 뭐 들었지?) 몇 학점이었어?': 앞에서 말한 그 과목들
_SAME = re.compile(
    r'이었|였(?:어|지|더|나|죠|습)|그게|그거|그것|이게|다\s*(?:합|더|해서)|(?:총|모두|전부)\s*(?:몇|얼마)|각각|^\s*(?:그럼\s*|그러면\s*)?(?:(?:다|모두|전부|합쳐서?|합치면|합하면)\s*)*몇\s*학점\S{0,4}\s*[?？!.~]*\s*$'
)
# '1학년 때는?': 무엇을 묻는지는 앞 질문에 있다
_TOPIC = re.compile(r'(?:은|는|도|에는|엔|때는|땐)\s*(?:요|여|욤)?\s*[?？!.~]*\s*$')
# '단일전공 학생이'의 '전공'은 구분을 물은 말이 아니다
_MAJOR_TYPE = re.compile(r'(?:단일|복수|이중|타|다|부)\s*전공')


# ── 성적표의 과목과 학기 ──


def _grade(c):
    return (c.get('성적') or '').strip().upper()


def _earned(c):
    return _grade(c) in judging.PASS_GRADES


def _credits(c):
    return judging._num(c.get('학점') or 0)


def _has_year(c):
    return str(c.get('년도') or '').isdigit()


def _term(c):
    """들은 때 (연도, 학기)."""
    return int(c['년도']), str(c.get('학기'))


def _in_kind(c, item):
    """요건 이름('전공 학점')이 가리키는 구분의 과목인가."""
    return requirement_values._area(item)(*judging._cat(c.get('이수구분')), judging._sub(c.get('이수구분')))


def _flat(s):
    return re.sub(r'[\s·,]', '', str(s or ''))


def _erased_note(chosen, courses):
    """고른 과목 가운데 뒤에 다시 이수해 졸업학점으로는 세지 않는 기록이 있으면 그것을 밝히는 칸."""
    gone = question_focus._erased(courses)
    old = [c for c in chosen if id(c) in gone and _earned(c)]
    if not old:
        return {}
    return {
        ERASED: ', '.join('%s %s학점(%s학기)' % (c.get('과목명'), _credits(c), question_focus._term(c)) for c in old)
    }


def _regular_terms(courses):
    """성적표에 있는 정규 학기를 차례로."""
    return sorted({_term(c) for c in courses if _has_year(c) and str(c.get('학기')) in ('1', '2')})


def _unbroken(terms, admission):
    """입학한 해 1학기부터 정규 학기가 빠짐없이 이어지는가. 그럴 때만 '2학년 때'가 언제인지 알 수 있다."""
    return bool(
        admission
        and terms
        and terms[0] == (int(admission), '1')
        and [t for _year, t in terms] == ['1', '2'] * (len(terms) // 2) + ['1'] * (len(terms) % 2)
    )


# ── 질문에 말한 때 ──


def whole_term(q):
    """때와 '이수학점·총학점'을 스스로 다 말한 질문인가 — 앞 질문의 구분을 이어 붙이지 않는다."""
    return bool(
        (
            _LAST.search(q)
            or _FIRST.search(q)
            or _SEASON.search(q)
            or re.search(r'(?:이번|요번)\s*학기|[1-4]\s*학년\s*(?:때|에|동안|[12]\s*학기)', q)
        )
        and re.search(r'(?:이수|총|전체|취득)\s*학점', q)
        and not re.search(r'그\s*중|거기|그거|그것|그\s*과목|이\s*중|중에', q)
    )


def dated(s):
    """지난 때를 말한 글인가('1학년 때', '지난 학기')."""
    return bool(
        _LAST.search(s)
        or _FIRST.search(s)
        or _SEASON.search(s)
        or re.search(r'학년\s*(?:때|땐|에|동안)|[1-4]\s*학년\s*[12]\s*학기|20\d\d(?!\d|\s*학번)', s)
    )


def timed(s):
    """dated에 '이번 학기'·'지금 듣는'까지."""
    return dated(s) or bool(
        re.search(r'(?:이번|요번)\s*학기|(?:지금|현재)\s*(?:듣는|듣고|수강)|수강\s*중|듣고\s*있는', s)
    )


def _levels(q):
    """'1,2,3학년'·'1~3학년'·'1학년 때랑 2학년' → [1, 2, 3]. 없으면 []."""
    m = _LEVELS.search(q)
    if not m:
        return []
    got = [int(x) for x in re.findall(r'[1-4]', m[1])]
    if len(set(got)) < 2:
        return []  # '그럼 2학년때'에 풀이 '2학년 때 …'를 이어 붙인 글
    if len(got) == 2 and re.search(r'[~∼-]|부터', m[1]):
        return list(range(got[0], got[1] + 1))
    return sorted(set(got))


def _calendar(q, courses):
    """'작년·올해·재작년'을 연도로 바꾼다. 성적표로 올해가 몇 년인지 알 수 있을 때만:
    지금 듣는 과목이 있으면 그 해, 1학기까지만 성적이 나왔으면 그 해. 2학기까지 모두 나왔으면 해가 바뀌었는지 알 수 없다."""
    if not re.search(r'작년|지난\s*해|올해|금년', q):
        return q
    with_year = [c for c in courses if _has_year(c)]
    in_progress = [int(c['년도']) for c in with_year if not _grade(c)]
    last = max(((int(c['년도']), _TERM_ORDER.get(str(c.get('학기')), 9)) for c in with_year), default=None)
    if in_progress:
        year = max(in_progress)
    else:
        year = last[0] if last and last[1] < _TERM_ORDER['2'] else None
    if not year:
        return q
    q = re.sub(r'재작년', '%d년' % (year - 2), q)
    q = re.sub(r'올해|금년', '%d년' % year, q)
    return re.sub(r'작년|지난\s*해', '%d년' % (year - 1), q)


def _when(q, courses, adm):
    """→ (표시, 거르기, 혼자서도 답이 되는 때인가) · None(때를 말하지 않음) · False(읽지 못하는 때)."""
    q = _calendar(q, courses)
    if _ODD.search(q):
        return False
    q = re.sub(r'(?<![\d.\-])([1-4])\s*-\s*([12])(?![\d.\-]|\s*학년)\s*(?:학기)?', r'\1학년 \2학기', q)  # '2-2 때'
    terms = _regular_terms(courses)
    levels = re.findall(r'([1-4])\s*학년\s*(?:때|땐|에|동안|[12]\s*학기)?', q)
    halves = re.findall(r'(?<![\d\-])([12])\s*학기', q)
    years = re.findall(r'(?<!\d)(20\d\d)(?=\s*(?:년|학년도|-))', q)
    exact = re.findall(r'(?<!\d)(20\d\d)\s*(?:년도?|학년도|-)\s*([12])(?:\s*학기|(?!\d))', q)
    season = _SEASON.search(q)
    several = _levels(q)
    if several and not halves and not years and not season:
        return _in_levels(several, terms, adm)
    if several or len(set(levels)) > 1 or len(set(years)) > 1 or len(set(halves)) > 1:
        return False
    if levels:
        # '2학년 전공'은 편성 학년일 수 있으므로 때를 말한 꼴만 읽는다
        if not _reached(int(levels[0]), terms, adm) or not re.search(
            r'[1-4]\s*학년\s*(?:때|땐|에|동안|[12]\s*학기)', q
        ):
            return False
        if halves:
            return _in_half(int(levels[0]), int(halves[0]), terms)
    if season:
        return _in_season(q, levels, years, terms)
    if _LAST.search(q):
        in_progress = {_term(c) for c in courses if _has_year(c) and not _grade(c)}
        done = [t for t in terms if t not in in_progress]
        return ('지난 학기 = %d-%s학기' % done[-1], _only_term(done[-1]), True) if done else False
    if _FIRST.search(q):
        return ('첫 학기 = %d-%s학기' % terms[0], _only_term(terms[0]), True) if terms else False
    if exact:
        term = (int(exact[0][0]), exact[0][1])
        return '%d-%s학기' % term, _only_term(term), False
    if levels:
        return _in_levels([int(levels[0])], terms, adm)
    if years:
        return '%s년' % years[0], (lambda c: _term(c)[0] == int(years[0])), True
    if _NOW.search(q):
        return _this_term(q, courses, terms)
    return False if re.search(r'학기|학년|방학', q) else None


def _only_term(term):
    return lambda c: _term(c) == term


def _reached(level, terms, admission):
    """그 학년의 첫 학기까지 다녔고, 학기가 빠짐없이 이어지는가."""
    return _unbroken(terms, admission) and len(terms) > (level - 1) * 2


def _years_of(levels, terms):
    return {year for n in levels for year, _t in terms[(n - 1) * 2 : n * 2]}


def _in_levels(levels, terms, admission):
    """'1학년 때'·'1, 2학년 때': 그 학년도의 과목(계절학기까지)."""
    if not _reached(levels[-1], terms, admission):
        return False
    years = _years_of(levels, terms)
    label = '%s학년 때 = %s학년도(계절학기까지)' % (
        '·'.join(map(str, levels)),
        '·'.join(str(y) for y in sorted(years)),
    )
    return label, (lambda c: _term(c)[0] in years), True


def _in_half(level, half, terms):
    """'2학년 1학기'."""
    k = (level - 1) * 2 + half
    if len(terms) < k:
        return False
    return '%s학년 %s학기 = %d-%s학기' % (level, half, *terms[k - 1]), _only_term(terms[k - 1]), False


def _in_season(q, levels, years, terms):
    """'계절학기에'·'2학년 여름 계절학기에'."""
    if re.search(r'하계|여름', q):
        seasons = ['하계']
    elif re.search(r'동계|겨울', q):
        seasons = ['동계']
    else:
        seasons = ['하계', '동계']
    within = _years_of([int(levels[0])], terms) if levels else {int(years[0])} if years else None
    of_year = '%s학년' % levels[0] if levels else '%s년' % years[0] if years else ''
    return (
        (of_year + ' ' if of_year else '') + '·'.join(seasons) + ' 계절학기',
        (lambda c: _term(c)[1] in seasons and (not within or _term(c)[0] in within)),
        True,
    )


def _this_term(q, courses, terms):
    """'이번 학기'·'지금 듣는': 듣는 과목. 성적이 모두 나온 학생의 '이번 학기 성적'은 방금 끝난 학기."""
    if any(_has_year(c) and not _grade(c) for c in courses):
        return '지금 듣는 과목', (lambda c: not _grade(c)), False
    if terms and re.search(r'(?:이번|요번)\s*학기', q) and re.search(r'성적|들었|들은|받|나왔|나온|땄|이수한', q):
        return '이번 학기(성적이 나온 마지막 학기) = %d-%s학기' % terms[-1], _only_term(terms[-1]), True
    return False


# ── 질문에 말한 성적·구분 ──


def _marks(q):
    """→ (표시, 성적들) · None(성적을 말하지 않음) · False(둘 이상이라 정하지 못함). 'C 받은'은 C+와 C0."""
    ranges = {}
    for m in question_focus._RANGE.finditer(q):
        letter, sign, word = m.groups()
        top, low = (question_focus._ORDER.index(letter + (sign or s)) for s in '+0')
        if word == '이하':
            name, grades = '이하', question_focus._ORDER[top:]
        elif word == '이상':
            name, grades = '이상', question_focus._ORDER[: low + 1]
        elif word in ('위', '초과', '높'):
            name, grades = '초과', question_focus._ORDER[:top]
        else:
            name, grades = '미만', question_focus._ORDER[low + 1 :]
        ranges['%s%s %s' % (letter, sign, name)] = grades
    if len(ranges) > 1:
        return False
    said = (
        ranges
        or {m.group(1): (m.group(1),) for m in question_focus._GRADE.finditer(q)}
        or {m.group(1): (m.group(1) + '+', m.group(1) + '0') for m in _BARE.finditer(q)}
    )
    return ('성적 ' + '·'.join(said), {g for grades in said.values() for g in grades}) if said else None


def _parts(kg, q):
    """→ (구분들 [(이름, 빈 집합, 요건 이름)], 영역 이름들). 영역 이름은 그래프의 영역·성적표의 구분에 적힌 것만."""
    said = course_lists._kinds(q)
    names = {(c['attrs'] or {}).get('area') for c in kg.courses.values()}
    names |= {n['name'] for n in kg.nodes.values() if n.get('kind') in ('영역', '이수영역')}
    flat_q = _flat(q)
    inside = [k for k in {_flat(x): x for x in names if x and len(_flat(x)) >= 4} if k in flat_q]
    areas = [
        k
        for k in inside
        if not any(k != x and k in x for x in inside)  # 더 긴 이름의 일부
        and k not in {_flat(n) for n, _item in said}  # 균형교양은 구분이면서 영역 이름이기도 하다
    ]
    return [(name, set(), item) for name, item in said], areas


# ── 조건으로 거른 과목 ──


@dataclass
class _Conditions:
    """질문에서 읽은 조건."""

    text: str  # 조건을 읽은 글(짧은 후속 질문이면 질문 풀이까지)
    when: tuple | None  # _when의 결과
    mark: tuple | None  # _marks의 결과
    kinds: list  # _parts의 구분
    areas: list  # _parts의 영역
    credit: object  # 'N학점짜리'의 re.Match

    @property
    def in_progress(self):
        return bool(self.when) and self.when[0] == '지금 듣는 과목'

    def label(self):
        parts = (
            self.when[0] if self.when else '',
            self.areas[0] if self.areas else '·'.join(name for name, _x, _item in self.kinds),
            self.mark[0] if self.mark else '',
            '%s학점짜리' % self.credit[1] if self.credit else '',
        )
        return ' · '.join(x for x in parts if x)

    def select(self, courses):
        """→ [(구분 이름, 과목들)]. 구분을 말하지 않았으면 이름이 빈 묶음 하나."""
        chosen = [
            c
            for c in courses
            if (not self.when or self.when[1](c))
            and (not self.mark or _grade(c) in self.mark[1])
            and (not self.credit or (c.get('학점') or 0) == int(self.credit[1]))
        ]
        if self.areas:
            area = self.areas[0]
            chosen = [
                c
                for c in chosen
                if _flat(judging._sub(c.get('이수구분'))) == area or _flat(c.get('이수구분')).endswith(area)
            ]
        return [(name, [c for c in chosen if _in_kind(c, item)]) for name, _x, item in self.kinds] or [('', chosen)]


def _without_sum_words(s):
    """'다 합쳐서'를 뺀 글: 이 질문의 합은 여기서 셈하므로 맡지 않는 말로 보지 않는다."""
    return re.sub(
        r'(?:(?:그거|그것|이거)\s*)?(?:(?:다|모두|전부|싹)\s*)?(?:합쳐서?|합치면|합하면|합해서?|더하면|더해서?)', ' ', s
    )


def _leans_on_previous(q, prev, resolved):
    """때나 구분을 앞 질문에 두고 짧게 물은 말인가. 그러면 질문 풀이에서 조건을 읽는다."""
    if _BACK.search(q):
        return True
    if not _HAD.search(resolved):
        return False
    length = len(re.sub(r'\s', '', q))
    if timed(q):  # '(지난 학기 교양 몇 학점 들었어?) 1학년 때는?'
        return bool(
            _TOPIC.search(q) and not re.search(r'뭐|무엇|몇|얼마|언제|어느|어떤|들었|들은|이수', q) and length <= 14
        )
    if not timed(resolved):
        return False
    if (  # '(지난 학기에 뭐 들었지?) 몇 학점이었어?'
        timed(prev) and not re.search(r'학기|학년|지금까지|여태|전체', q) and length <= 24 and _SAME.search(q)
    ):
        return True
    # '전공은?'처럼 앞과 견주는 말만. '사회와문화 쪽으로 들은 과목 알려줘'는 전체를 물은 말이다
    contrast = r'(?:전공|교양|전필|전선|균교|기교|확교|필수|선택|잔여|기초|균형|확대)\S{0,2}?(?:[은는](?=\s|\?|$|몇)|만(?=\s))|^\s*(?:그럼|그러면)' + (
        r'|(?:전공|교양|전필|전선|균교|기교|확교)\S{0,2}\s*몇' if timed(prev) else ''
    )
    return bool(
        not re.search(r'학기|학년|지금까지|여태|전체|모두|전부|총', q) and length <= 16 and re.search(contrast, q)
    )


def _read_conditions(kg, user, courses, admission, sel):
    """질문 → _Conditions. 이 계산이 맡을 질문이 아니거나 조건을 다 읽지 못하면 None."""
    q, prev = str(user.get('질문') or ''), str(user.get(PREV) or '')
    own_sum = timed(prev) or timed(q) and len(course_lists._kinds(q)) <= 1
    if _NO.search(_without_sum_words(q) if own_sum else q):
        return None
    # 질문 풀이에 적힌 교육과정 연도·학번은 들은 때가 아니고, '단일전공 학생'은 전공을 물은 말이 아니다
    resolved = _without_sum_words(str(user.get('질문 풀이') or ''))
    resolved = _MAJOR_TYPE.sub(' ', combined_sums._PROFILE.sub(' ', resolved))
    text = q
    if _leans_on_previous(q, prev, resolved):
        if _NO.search(resolved):
            return None
        text = '%s %s' % (q, resolved)
    if (
        re.search(r'(?:이번|요번)\s*학기', q)
        and re.search(r'이수한|들은|받은|취득한', resolved)
        and all(_grade(c) for c in courses)
    ):
        text += ' 들은'  # 성적이 모두 나온 학생의 '이번 학기 전공 몇 학점이야?'
    if (
        not _TOOK.search(text)
        and not _HAD.search(text)
        and not re.search(r'몇\s*(?:학점|과목|개)|뭐|뭔|무엇|목록|알려|보여', q)
    ):
        return None
    kinds, areas = _parts(kg, text)
    asked = _Conditions(text, _when(text, courses, admission), _marks(text), kinds, areas, _CREDIT.search(text))
    _fill_from_previous(kg, asked, q, resolved)
    return asked if _answerable(asked, q, resolved, sel) else None


def _fill_from_previous(kg, asked, q, resolved):
    """때만 새로 말한 질문이면 구분·성적은 질문 풀이(앞 질문)의 것을 쓴다."""
    if not asked.when:
        return
    versus = _VERSUS.search(q)
    # '저번학기에 몇 학점 들었지?'처럼 다 말한 물음은 좁히지 않는다
    only_when = (_TOPIC.search(q) or not re.search(r'학점|(?:몇|얼마)\s*(?:과목|개)', q)) and not re.search(
        r'과목|뭐|무엇', q
    )
    if (
        not asked.kinds
        and not asked.areas
        and not re.search(r'총|전체|모두|전부|다\s*해서', q)
        and (versus or only_when)
    ):  # '지난 학기 교양 이수학점 얼마야? → 1학년 때 이수학점은?'
        kinds, areas = _parts(kg, resolved)
        if len(kinds) + len(areas) == 1:
            asked.kinds, asked.areas = kinds, areas
    if asked.mark is None and versus and _marks(resolved):  # '(나 A+ 몇 개야?) 1학년 때는 몇 개야?'
        asked.mark = _marks(resolved)


def _answerable(asked, q, resolved, sel):
    """읽은 조건으로 답이 되는가: 조건이 충분하고, 편성이 아니라 이수한 것을 물었는가."""
    when, mark, kinds, areas = asked.when, asked.mark, asked.kinds, asked.areas
    if when is False or mark is False or len(kinds) > 2 or len(areas) > 1 or (areas and len(kinds) > 1):
        return False
    count = bool(when) + bool(mark) + bool(kinds or areas) + bool(asked.credit)
    if count < 1 or count == 1 and not (when and when[2]) or not (when or mark or asked.credit):
        return False
    if _TOOK.search(asked.text) or re.search(r'이수한|이수했|들은|들었|수강한|수강했|취득한|받은', resolved):
        return True
    if not when:  # '전공 B 이상 몇 개야?'
        return bool(mark and re.search(r'몇\s*(?:과목|개|학점)', q))
    # '계절학기에 전공 뭐 있어?'·'3학년 1학기 전필 뭐 있어?'는 편성을 물은 말일 수 있다
    if _LAST.search(asked.text) or _FIRST.search(asked.text) or re.search(r'학년\s*때|그때', asked.text):
        return True
    # '이번 학기 전공 몇 학점이야?'·'2028-1 전공 몇 학점?'은 본인 기록을 물은 것으로 읽혔을 때만
    mine = sel and transcript_context.target(sel) in (transcript_context.OWN, transcript_context.BOTH)
    return bool(mine and (asked.in_progress or re.search(r'20\d\d\s*(?:-|년도?|학년도)\s*[12]', q)))


def _describe(chosen, asked, gone, with_area):
    """고른 과목들 → 'N과목 M학점 — 과목 목록 | 학점을 얻지 못한 과목 …'. 성적을 조건으로 물었으면 F도 목록에 든다."""
    credits = lambda c: '%s학점%s' % (
        _credits(c),
        '(%s)' % c['이수구분'] if with_area and c.get('이수구분') else '',
    )
    now, mark = asked.in_progress, asked.mark
    shown = [c for c in chosen if now or mark or _earned(c)]
    failed = [c for c in chosen if not now and not mark and _grade(c) and not _earned(c)]
    ungraded = [c for c in chosen if not now and not _grade(c)]
    retaken = [c for c in shown if id(c) in gone]
    if shown:
        out = '%d과목 %s학점%s' % (
            len(shown),
            requirement_values._credits(shown if now or not mark else [c for c in shown if _earned(c)]),
            '(지금 듣는 중 — 아직 얻은 학점이 아님)' if now else '',
        )
    else:
        out = '없음(0과목 0학점)'
    if shown and len(shown) <= 24:
        out += ' — ' + ', '.join(
            '%s %s%s' % (c.get('과목명'), credits(c), ' ' + c['성적'] if _grade(c) else '') for c in shown
        )
    if failed:
        out += ' | 들었지만 학점을 얻지 못한 과목(위 수에 없음) %d과목: %s' % (
            len(failed),
            ', '.join('%s %s' % (c.get('과목명'), c['성적']) for c in failed),
        )
    if ungraded:
        out += ' | 성적이 아직 없는 과목(위 수에 없음) %d과목 %s학점: %s' % (
            len(ungraded),
            requirement_values._credits(ungraded),
            ', '.join(c.get('과목명') for c in ungraded),
        )
    if retaken:
        out += ' | 위 가운데 뒤에 다시 이수해 졸업학점으로는 세지 않는 기록 %d과목 %s학점: %s' % (
            len(retaken),
            requirement_values._credits(retaken),
            ', '.join('%s %s' % (c.get('과목명'), c.get('성적')) for c in retaken),
        )
    return out


def narrowed(kg, user, result, courses, sel=None):
    """'지난 학기에 딴 학점'·'전공에서 C 받은 과목' → {KEY(조건): {'답': 'N과목 M학점 — …'}} 또는 {}."""
    if not courses:
        return {}
    q, admission = str(user.get('질문') or ''), (result.get('범위') or {}).get('입학연도')
    asked = _read_conditions(kg, user, courses, admission, sel)
    if not asked:
        return {}
    groups = asked.select(courses)
    gone = question_focus._erased(courses)
    # '여름에 들은 거는 어느 영역이에요?'
    with_area = bool(re.search(r'영역|이수\s*구분|무슨\s*교양|어떤\s*교양|교양\s*종류', q))
    say = lambda chosen: _describe(chosen, asked, gone, with_area)
    key = '%s(%s)' % (KEY, asked.label())
    if len(groups) == 1:
        chosen = groups[0][1]
        levels = _asked_each_level(q, asked, courses, admission)
        if levels:  # '1학년 때랑 2학년 때 전공 각각 몇 학점이야?'
            by_level = {'%d학년 때' % n: say([c for c in chosen if when[1](c)]) for n, when in levels}
            return {key: {**by_level, '모두': say(chosen).split(' — ')[0]}}
        return {key: {'답': say(chosen)}}
    total = {}
    if (
        combined_sums._apart([(name, None) for name, _cs in groups])
        and re.search(r'총|모두|전부|다\s*해서|몇\s*학점', q)
        and not re.search(r'각각|씩', q)
    ):
        counted = [c for _name, chosen in groups for c in chosen if asked.in_progress or _earned(c)]
        total = {'합': '%s학점' % requirement_values._credits(counted)}
    return {key: {**total, **{name: say(chosen) for name, chosen in groups}}}


def _asked_each_level(q, asked, courses, admission):
    """여러 학년을 따로 물었으면 [(학년, 때)], 아니면 []."""
    if not asked.when or not re.search(r'각각|따로|학년\s*별|(?:학점|과목)\s*씩', q):
        return []
    each = [(n, _when('%d학년 때' % n, courses, admission)) for n in _levels(asked.text)]
    return each if len(each) > 1 and all(when for _n, when in each) else []


# ── 학기마다·학년마다·영역마다 ──

_PER_TERM = re.compile(
    r'학기\s*(?:별|마다|당)|매\s*학기|(?:제일|가장|젤|최고로)\s*(?:\S+\s+){0,2}?(?:많|적|빡|널널|널럴|여유|힘들)\S*\s*(?:\S+\s+){0,2}?학기|학기\S{0,2}\s*(?:\S+\s+){0,2}?(?:제일|가장|젤)\s*(?:\S+\s+){0,2}?(?:많|적|빡|널널|널럴)'
)
_AHEAD = re.compile(
    r'까지|들어도|한도|상한|앞으로|남은|남았|들어야|들을|들으면|채워야|채우|배분|편성|개설|기준|권장|최소|최대|신청|가능|추천|평점|평균|성적'
)
_SO_FAR = re.compile(r'(?:지금|현재|여태|이제|오늘|그동안|이번|저번|지난|전번)\s*(?:학기)?\s*까지')


def _ahead(q):
    """앞으로 들을 것이나 기준을 물은 말인가. '지금까지'의 '까지'는 그런 말이 아니다."""
    return _AHEAD.search(_SO_FAR.sub(' ', q))


def _earned_and_now(courses):
    """'N과목 M학점 · 지금 듣는 중 …'."""
    earned, now = [c for c in courses if _earned(c)], [c for c in courses if not _grade(c)]
    return '%d과목 %s학점' % (len(earned), requirement_values._credits(earned)) + (
        ' · 지금 듣는 중 %d과목 %s학점' % (len(now), requirement_values._credits(now)) if now else ''
    )


def by_term(user, courses):
    """'학기별로 몇 학점씩 들었는지'·'제일 적게 들은 학기' — 학기마다 얻은 학점."""
    q = str(user.get('질문') or '')
    if (
        not _PER_TERM.search(q)
        or _ahead(q)
        or not re.search(r'학점|많|적|빡|널', q)
        or re.search(r'이름|목록|정리|나열|나눠|묶어', q)
    ):
        return {}  # 과목까지 학기별로 보여 달라는 질문은 이수 과목 전체 목록이 답
    kinds = course_lists._kinds(q)
    if len(kinds) > 1:
        return {}
    terms = {}
    for c in courses:
        if _has_year(c) and (not kinds or _in_kind(c, kinds[0][1])):
            terms.setdefault(_term(c), []).append(c)
    if not terms:
        return {}
    rows, finished = {}, {}  # finished: 성적이 모두 나온 정규 학기의 학점
    for term in sorted(terms, key=lambda t: (t[0], _TERM_ORDER.get(t[1], 9))):
        regular = term[1] in ('1', '2')
        name = '%d-%s%s' % (*term, '학기' if regular else ' 계절학기')
        rows[name] = _earned_and_now(terms[term])
        if regular and all(_grade(c) for c in terms[term]):
            finished[name] = sum(c.get('학점') or 0 for c in terms[term] if _earned(c))
    out = {'학기마다 이수한 것': rows, **_erased_note([c for cs in terms.values() for c in cs], courses)}
    if len(finished) > 1:
        for title, pick in (('가장 많이 이수한 정규 학기', max), ('가장 적게 이수한 정규 학기', min)):
            best = pick(finished.values())
            names = ', '.join(name for name, credits in finished.items() if credits == best)
            out[title] = '%s(%s학점)' % (names, judging._num(best))
    return {'학기별로 이수한 학점%s' % ('(%s)' % kinds[0][0] if kinds else ''): out}


def by_level(user, result, courses):
    """'학년별로 전공 몇 학점 들었어?' — 학년마다(계절학기까지) 얻은 학점."""
    q = str(user.get('질문') or '')
    kinds = course_lists._kinds(q)
    if (
        not re.search(r'학년\s*(?:별|마다)', q)
        or _ahead(q)
        or len(kinds) > 1
        or not re.search(r'학점|과목|들었|들은|이수', q)
        or re.search(r'이름|목록|정리|나열|나눠|묶어|편성|개설', q)
        or re.search(r'뭐|뭘|무엇|무슨|어떤|과목\s*(?:좀\s*)?(?:알려|보여|말해)', q)
        and not re.search(r'몇|얼마', q)
        or not re.search(r'들었|들은|이수|땄|딴|취득', '%s %s' % (q, user.get('질문 풀이') or ''))
    ):
        return {}
    admission = (result.get('범위') or {}).get('입학연도')
    chosen = [c for c in courses if not kinds or _in_kind(c, kinds[0][1])]
    out = {}
    for level in range(1, 5):
        when = _when('%d학년 때' % level, courses, admission)
        if not when:
            break
        out[when[0]] = _earned_and_now([c for c in chosen if when[1](c)])
    if not out:
        return {}
    return {
        '학년별로 이수한 학점%s' % ('(%s)' % kinds[0][0] if kinds else ''): {**out, **_erased_note(chosen, courses)}
    }


def by_area(kg, user, courses):
    """'균교 영역별로 몇 학점씩 들었어?' — 균형교양 영역마다 들은 과목과 학점. '교양'이라고만 했으면 교양 전체."""
    q = str(user.get('질문') or '')
    if not re.search(r'들은|들었|이수|몇\s*학점|몇\s*과목', q) and not re.search(
        r'이수한|들은|이수했', str(user.get('질문 풀이') or '')
    ):
        return {}  # '영역별로 과목 뭐 있어?'는 편성 목록
    if (
        not re.search(r'영역\s*(?:별|마다)|(?:각|네|4\s*개?)\s*(?:의\s*)?영역|영역\s*각각', q)
        or not re.search(r'학점|과목|들은|들었|이수', q)
        or _ahead(q)
        or re.search(
            r'기초\s*교양|확대\s*교양|기교|확교|전공|최소|필요|부족|모자|몇\s*개\s*(?:영역|이상)|이상|다\s*(?:들|채)|전부|모두|충분|충족|채웠|끝|하나씩',
            q,
        )
    ):
        return {}
    balanced_only = re.search(r'균형\s*교양|균교', q) or not re.search(r'교양', q)
    kinds = ('균형교양',) if balanced_only else ('기초교양', '균형교양', '확대교양')
    # '이번 학기까지 균교 영역별로'이면 지금 듣는 과목도 통과한 것으로 넣고 그렇다고 밝힌다
    through_now = bool(re.search(r'(?:이번|요번)\s*(?:학기)?\s*까지', q)) and any(not _grade(c) for c in courses)
    if through_now:
        courses = [c if _grade(c) else {**c, '성적': 'P', '듣는 중': True} for c in courses]
    category = lambda c: judging._cat(c.get('이수구분'))[1]
    pool = [c for c in requirement_values.counted(courses) if category(c) in kinds]
    printed = (c['attrs'] for k in kinds for c in kg.courses.values() if c['attrs'].get('classification') == k)
    rows, placed = {}, 0
    for kind, area in dict.fromkeys((a['classification'], a.get('area')) for a in printed):
        here = [c for c in pool if category(c) == kind and _flat(judging._sub(c.get('이수구분'))) == _flat(area)]
        placed += len(here)
        names = ', '.join(
            '%s %s학점%s' % (c.get('과목명'), _credits(c), '(지금 듣는 중)' if c.get('듣는 중') else '') for c in here
        )
        rows[area if len(kinds) == 1 else '%s-%s' % (kind, area)] = '%d과목 %s학점%s' % (
            len(here),
            requirement_values._credits(here),
            ' — ' + names if here else '',
        )
    if placed != len(pool):
        return {}  # 영역 이름이 편성표와 다른 성적표
    total = '%s학점' % requirement_values._credits(pool)
    if through_now:
        total += '(지금 듣는 과목을 모두 통과한다고 볼 때 — 이미 이수한 것만 %s학점)' % requirement_values._credits(
            [c for c in pool if not c.get('듣는 중')]
        )
    return {'%s 영역마다 이수한 것' % ('균형교양' if len(kinds) == 1 else '교양'): {'모두': total, **rows}}


# ── 두 값의 차이 ──


def gap(user, result):
    """'전선이 전필보다 몇 학점 많아?' — 들은 학점 두 값의 차이."""
    q = str(user.get('질문') or '')
    kinds = course_lists._kinds(q)
    if '차이' in q and not re.search(r'학점|몇|얼마|차이\S{0,2}\s*(?:많이|크게|좀)?\s*(?:나|큰|커|크)', q):
        return {}  # '무슨 차이야'·'차이는?'은 뜻을 물은 말
    if (
        len(kinds) != 2
        or not re.search(r'차이|보다', q)
        or not re.search(r'학점|많|적|차이', q)
        or re.search(
            r'부족|모자|남은|남았|더\s*들어야|필요|기준|최소|과목\s*(?:수|이)|몇\s*(?:과목|개)|들으면|재수강|평점|성적',
            q,
        )
    ):
        return {}
    got = [(name, requirement_values._total(result, item)[1]) for name, item in kinds]
    if any(not isinstance(credits, (int, float)) for _name, credits in got):
        return {}
    (a, x), (b, y) = got
    return {
        '이수한 학점의 차이': {
            '답': '%s학점 — %s %s학점, %s %s학점%s'
            % (
                judging._num(abs(x - y)),
                a,
                judging._num(x),
                b,
                judging._num(y),
                '(%s 쪽이 많음)' % (a if x > y else b) if x != y else '(같음)',
            )
        }
    }


_TIMES = re.compile(
    r'(?P<last>(?:지난|저번|직전)\s*(?:번\s*)?학기)|(?P<now>(?:이번|요번)\s*학기|지금\s*(?:듣는|듣고))|(?P<first>(?:맨\s*)?첫\s*학기)|(?<![\d\-.])(?P<level>[1-4])\s*학년(?:\s*(?P<half>[12])\s*학기)?|(?<!\d)(?P<year>20\d\d)\s*(?:년도?|학년도|-)\s*(?P<term>[12])(?!\d)\s*(?:학기)?(?!\s*(?:기준|현재))'
)
_VS = re.compile(r'차이|보다|비교|비해|(?<![가-힣])더\s*(?:많|적)|(?:많|적)아졌|(?:늘|줄)었')


def _times_said(s):
    """글에 말한 때를 나온 차례로(겹치면 한 번): ['지난 학기', '2학년 때', …]."""
    out = []
    for m in _TIMES.finditer(s):
        if m['last']:
            name = '지난 학기'
        elif m['now']:
            name = '이번 학기'
        elif m['first']:
            name = '첫 학기'
        elif m['half']:
            name = '%s학년 %s학기' % (m['level'], m['half'])
        elif m['level']:
            name = '%s학년 때' % m['level']
        else:
            name = '%s-%s학기' % (m['year'], m['term'])
        if name not in out:
            out.append(name)
    return out


def _time_to_compare(name, names, courses, admission):
    """견줄 때 하나의 (표시, 거르기, …). 성적이 모두 나온 학생이 이번 학기와 견준 '지난 학기'는 마지막에서 둘째 학기다."""
    if name == '지난 학기' and '이번 학기' in names and all(_grade(c) for c in courses):
        terms = _regular_terms(courses)
        if len(terms) < 2:
            return None
        year, term = terms[-2]
        return (
            '지난 학기 = %d-%s학기' % (year, term),
            (lambda c: str(c.get('년도')) == str(year) and str(c.get('학기')) == term),
            True,
        )
    return _when('이번 학기 들은' if name == '이번 학기' else name, courses, admission)


def two_times(user, result, courses):
    """'지난 학기랑 이번 학기 전공 학점 차이 많이 나?' — 두 때에 들은 학점을 견준다."""
    q = str(user.get('질문') or '')
    resolved = _MAJOR_TYPE.sub(' ', combined_sums._PROFILE.sub(' ', str(user.get('질문 풀이') or '')))
    if (
        not _VS.search(q)
        or not re.search(r'학점|많|적|과목|차이', q)
        or re.search(
            r'평점|평균|성적|기준|최소|최대|상한|필요|남[은았]|부족|모자|들으면|들어야|들을|채우|채워|다음|담\s*학기|내년|작년|재작년|계절|방학|재수강|친구|선배|후배|동기|편성|개설|권장|열리|열려',
            q,
        )
    ):
        return {}
    said = _times_said(q)
    names = said if len(said) > 1 else _times_said(resolved)
    kinds = course_lists._kinds(q) or course_lists._kinds(resolved)
    if len(names) != 2 or not set(said) <= set(names) or len(kinds) > 1:
        return {}
    admission = (result.get('범위') or {}).get('입학연도')
    rows = []
    for name in names:
        when = _time_to_compare(name, names, courses, admission)
        if not when:
            return {}
        now = when[0] == '지금 듣는 과목'
        chosen = [c for c in courses if when[1](c) and (not kinds or _in_kind(c, kinds[0][1])) and (now or _earned(c))]
        if now:
            title = '이번 학기(지금 듣는 중)'
        elif ' = ' in when[0]:
            title = '%s(%s)' % (name, when[0].split(' = ')[-1].replace('(계절학기까지)', ', 계절학기까지'))
        else:
            title = when[0]
        rows.append((title, len(chosen), sum(c.get('학점') or 0 for c in chosen)))
    (a, _n, x), (b, _m, y) = rows
    kind = kinds[0][0] if kinds else ''
    if x == y:
        difference = '같음'
    else:
        difference = '%s학점 차이(%s 쪽이 많음)' % (judging._num(abs(x - y)), (a if x > y else b).split('(')[0])
    detail = ', '.join(
        '%s %s%d과목 %s학점' % (title, kind + ' ' if kind else '', count, judging._num(credits))
        for title, count, credits in rows
    )
    return {'두 때의 이수 학점 견주기%s' % ('(%s)' % kind if kind else ''): {'답': '%s — %s' % (difference, detail)}}


# ── 편성된 학기와 견준 것 ──

_LEFT_MUST = re.compile(
    r'(?:남은|남아\s*있는|안\s*들은|못\s*들은|안\s*한|미이수한?|빠진|빠트린|아직\s*안\s*들은)\s*(?:전공\s*필수|전필)|(?:전공\s*필수|전필)\S{0,3}\s*(?:과목\S{0,2}\s*)?(?:중에?서?\s*|가운데\s*)?(?:남은|안\s*들은|못\s*들은|빠진)'
)
_ON_TIME = re.compile(
    r'제때|(?:권장|추천|편성(?:표|된)?|배정(?:된)?|정해진)\s*(?:이수\s*)?(?:된\s*)?(?:학기|학년|시기|때)\S{0,3}\s*(?:\S+\s+){0,2}?(?:맞|대로|늦|빨|일찍|지나|들었|들은|못\s*들|안\s*들|어긋|다르)|(?:편성표|권장|배정)\s*대로\s*(?:들|듣|이수|하|가)'
)
_MISSED = re.compile(r'(?:못|안)\s*(?:들은|들었|이수한|이수했|딴|땄|한(?=\s))|놓친|놓쳤|빼먹|빠뜨린|빠트린|밀린|밀렸')


def _taking(kg, node, courses):
    """그 과목을 지금 듣고 있는가."""
    return any(not _grade(h) for h in my_record._find(kg, node, courses))


def left_must(kg, user, result, courses):
    """'남은 전필 언제 열려?'·'안 들은 전필 학점 다 합치면' — 아직 이수하지 않은 전공필수의 학점과 편성된 학기."""
    q = str(user.get('질문') or '')
    if (
        result.get('결론') in (None, '판정하지 않음')
        or not _LEFT_MUST.search(q)
        or not re.search(r'언제|몇\s*학기|몇\s*학년|열리|열려|개설|학점|합치|합하|얼마', q)
        or re.search(r'(?:다음|담|이번|요번)\s*학기|빼고|말고|친구', q)
    ):
        return {}
    required = [c for c in kg.courses.values() if c['attrs'].get('classification') == '전공필수']
    left = [c for c in required if not course_lists._passed(kg, c, courses)]
    if not left:
        done = '없음 — 9과목을 모두 이수함' if len(required) == 9 else '없음 — 모두 이수함'
        return {'아직 이수하지 않은 전공필수': {'답': done}}
    rows = [
        '%s %s학점(%s에 열림%s)'
        % (
            c['name'],
            judging._num(c['attrs'].get('credits') or 0),
            question_focus._offered(c),
            ', 지금 듣는 중' if _taking(kg, c, courses) else '',
        )
        for c in left
    ]
    credits = judging._num(sum(c['attrs'].get('credits') or 0 for c in left))
    return {
        '아직 이수하지 않은 전공필수': {
            '답': '%d과목 %s학점 — %s' % (len(left), credits, ', '.join(rows)),
            '학기 표기': '편성표의 학년·학기. 해마다 실제로 개설되는지는 원문이 정하지 않음',
        }
    }


def _plan(kg, node):
    """과목 하나의 원문 학기 → ([(학년, 학기)], 이름).
    학과 권장 교양은 16쪽 표의 권장 이수학기('1-2'), 전공은 편성표의 학년·학기."""
    from ..knowledge.neo4j_store import table_props

    attrs, tables = node['attrs'], table_props(kg)
    values = [
        str(v)
        for prop, vs in (tables['values'].get(node['id']) or {}).items()
        if '권장 이수학기' in tables['cols'][prop][1]
        for v in vs
    ]
    recommended = [tuple(map(int, v.split('-'))) for v in values if re.fullmatch(r'[1-4]-[12]', v)]
    if recommended:
        return recommended, '학과 권장 이수학기'
    years, terms = str(attrs.get('year') or ''), str(attrs.get('term') or '')
    if (
        str(attrs.get('classification') or '').startswith('전공')
        and re.fullmatch(r'[1-4](?:\.[1-4])*', years)
        and re.fullmatch(r'[12](?:,[12])?', terms)
    ):
        return [(int(y), int(t)) for y in years.split('.') for t in terms.split(',')], '편성'
    return [], ''


def _last_planned(plan):
    """원문 학기 가운데 가장 늦은 것이 입학 뒤 몇째 정규 학기인가."""
    return max((year - 1) * 2 + term for year, term in plan)


def _level_term(k):
    """입학 뒤 k째 정규 학기 → (학년, 학기)."""
    return (k + 1) // 2, (k + 1) % 2 + 1


def _plan_text(plan):
    return '·'.join('%d학년 %d학기' % p for p in plan)


def _finished_count(courses, terms):
    """마친 정규 학기의 수(마지막 학기를 아직 듣고 있으면 뺀다)."""
    in_last = any(not _grade(c) and _has_year(c) and _term(c) == terms[-1] for c in courses)
    return len(terms) - bool(in_last)


def _named(kg, asked):
    """질문에서 짚은 과목들."""
    names = (asked or {}).get('과목') or {}
    return [c for c in kg.courses.values() if c['name'] in names]


def missed_on_time(q):
    """'권장 학기에 못 들은 과목 뭐야?' — 이미 지난 자기 기록을 물은 말(어떻게 해야 하는지를 물은 말이 아님)."""
    return bool(
        _ON_TIME.search(q)
        and _MISSED.search(q)
        and not re.search(r'들어야|들을|어떻게|언제|되|돼|될|가능|졸업|재수강|다음\s*학기|규정|면', q)
    )


def _missed_required(kg, q, courses, terms):
    """'제때 못 들은 전필 있어?' — 편성 학기가 지났는데 아직 이수하지 않은 전공필수. 나머지 전공필수도 갈래를 나눠 보인다."""
    if not {name for name, _item in course_lists._kinds(q)} <= {'전공필수', '전공'}:
        return {}
    finished = _finished_count(courses, terms)
    overdue, in_time, taking, not_yet, late, unplanned = [], [], [], [], [], []
    for c in kg.courses.values():
        if c['attrs'].get('classification') != '전공필수':
            continue
        plan, passed = _plan(kg, c)[0], course_lists._passed(kg, c, courses)
        offered, now = question_focus._offered(c), _taking(kg, c, courses)
        said = '%s(%s 편성%s)' % (c['name'], offered, ', 지금 듣는 중' if now else '')
        if not plan:
            if not passed:
                unplanned.append(said)
        elif passed:
            first = _first_regular_term(kg, c, courses, terms)
            if first and first <= _last_planned(plan):
                in_time.append(c['name'])
            elif first:
                late.append('%s(%s 편성, 들은 학기 %d학년 %d학기)' % (c['name'], offered, *_level_term(first)))
        elif _last_planned(plan) <= finished:
            overdue.append(said)
        else:
            (taking if now else not_yet).append(said)
    if overdue:
        out = {'답': '%d과목 — %s' % (len(overdue), ', '.join(overdue))}
    else:
        out = {'답': '없음 — 편성 학기가 지난 전공필수는 모두 이수함'}
    for title, names in (
        ('편성 학기에 맞게 이수한 전공필수', in_time),
        ('편성 학기에 맞춰 지금 듣는 전공필수', taking),
        ('편성 학기가 아직 오지 않은 전공필수', not_yet),
        ('편성 학기보다 늦게 이수한 전공필수', late),
        ('정해진 학년 없이 편성되어 있고 아직 이수하지 않은 전공필수', unplanned),
    ):
        if names:
            out[title] = ', '.join(names)
    return {'편성 학기가 지났는데 아직 이수하지 않은 전공필수(정규 %d학기까지 마침)' % finished: out}


def _first_regular_term(kg, node, courses, terms):
    """그 과목을 처음 들은 정규 학기가 입학 뒤 몇째 학기인가. 계절학기에만 들었으면 0."""
    regular = {(str(year), term) for year, term in terms}
    hits = [
        h
        for h in my_record._find(kg, node, courses)
        if _grade(h) and (str(h.get('년도')), str(h.get('학기'))) in regular
    ]
    if not hits:
        return 0
    first = min(hits, key=lambda h: (int(h['년도']), str(h['학기'])))
    return terms.index((int(first['년도']), str(first['학기']))) + 1


def on_time(kg, user, result, courses, sel=None, asked=None):
    """'권장 학기에 맞게 들은 거야?'·'제때 못 들은 과목 있어?' — 실제로 들은 학기를 학년·학기로 세어 원문의 학기와 견준다."""
    q = str(user.get('질문') or '')
    if (
        result.get('결론') in (None, '판정하지 않음')
        or not _ON_TIME.search(q)
        or re.search(
            r'친구|선배|후배|다음\s*학기|들어야|들으면|야\s*(?:해|하|돼|되)|(?:들|이수해|수강해|해)어?도(?![가-힣])|어떻게|언제|어디|열려|열리|개설|못\s*(?:들어(?!\S*\s*(?:과목|거|것))|들을|듣)|(?:들|이수할|수강할)\S{0,2}\s*수\s*(?:있|없)|꼭|반드시|무조건',
            q,
        )
    ):
        return {}
    terms = _regular_terms(courses)
    if not _unbroken(terms, (result.get('범위') or {}).get('입학연도')):
        return {}
    named = _named(kg, asked)
    one_course = named or any(
        len(c['name']) >= 4 and re.sub(r'\s', '', c['name']) in re.sub(r'\s', '', q) for c in kg.courses.values()
    )
    kinds = [name for name, _item in course_lists._kinds(q)]
    if kinds == ['전공필수'] and not one_course:
        return _missed_required(kg, q, courses, terms)
    missed = bool(_MISSED.search(q)) and not one_course
    if missed and not set(kinds) <= {'전공', '전공선택'}:
        return {}
    # 고르기가 고른 과목 묶음(학과 권장 교과목 등). 구분을 말하고 '못 들은 것'을 물었으면 그 구분 전체를 본다
    sets = [] if missed and kinds else _selected_sets(kg, sel)
    if missed:
        return _not_taken_in_time(kg, q, courses, terms, kinds, sets)
    group = [c for _name, cs in sets for c in cs]
    nodes = named or group or [c for c in kg.courses.values() if _plan(kg, c)[0]]
    rows, fit, late, early = _compare_terms(kg, nodes, courses, terms)
    if not fit and not late and not early:
        return {}
    if not late and not early:
        text = '%d과목 모두 원문의 학기에 맞게 들음(%s)' % (len(fit), ', '.join(fit))
    else:
        text = ' / '.join(
            '%s %d과목(%s)' % (title, len(names), ', '.join(names))
            for title, names in (('맞게 들음', fit), ('늦게 들음', late), ('앞당기거나 다른 학기에 들음', early))
            if names
        )
    if not named and not group:  # 들은 과목만 견준 값이라, 때가 지났는데 듣지 않은 전공필수를 따로 밝힌다
        overdue = _overdue_required(kg, q, courses, terms)
        if not overdue.startswith('없음'):
            text += '. 편성 학기가 지났는데 아직 이수하지 않은 전공필수 %s' % overdue
    shown = rows if len(rows) <= 12 else {k: v for k, v in rows.items() if not v.endswith('맞음')}
    return {'원문의 편성·권장 학기와 실제로 들은 학기': {'답': text, **shown}}


def _selected_sets(kg, sel):
    """고르기가 고른 과목 묶음 [(이름, 과목들)]."""
    return [
        (kg.nodes[n]['name'], [kg.nodes[c] for c in kg.targets(n, '포함') if c in kg.nodes])
        for n in (sel or {}).get('nodes') or []
        if (kg.nodes.get(n) or {}).get('kind') == '과목 묶음'
    ]


def _overdue_required(kg, q, courses, terms):
    """편성 학기가 지났는데 아직 이수하지 않은 전공필수('N과목 — …' 또는 '없음…')."""
    return next(iter(_missed_required(kg, q, courses, terms).values()), {}).get('답', '없음')


def _not_taken_in_time(kg, q, courses, terms, kinds, sets):
    """'제때 못 들은 과목 있어?' — 늦게 이수한 것과, 학기가 지났는데 아직 이수하지 않은 것만."""
    finished = _finished_count(courses, terms)
    overdue_sets, taking_sets = _sets_not_taken(kg, courses, finished, sets)
    electives = _electives_not_taken(kg, courses, finished, already=' '.join(overdue_sets))
    others = overdue_sets + ([electives] if electives else [])
    nodes = [
        c
        for c in kg.courses.values()
        if _plan(kg, c)[0] and (not kinds or str(c['attrs'].get('classification') or '').startswith('전공'))
    ]
    rows, _fit, late, _early = _compare_terms(kg, nodes, courses, terms)
    required = _overdue_required(kg, q, courses, terms)
    parts = ['늦게 이수함 %d과목(%s)' % (len(late), ', '.join(late))] if late else []
    if not required.startswith('없음'):
        parts.append('아직 이수하지 않은 전공필수 %s' % required)
    parts += others
    if required.startswith('없음') and others:
        parts.append('편성 학기가 지난 전공필수는 모두 이수함')
    text = (
        ' / '.join(parts)
        or '없음 — 이수한 과목은 원문에 적힌 학기보다 늦게 들은 것이 없고, 편성 학기가 지난 전공필수는 모두 이수함'
    )
    text = '. '.join([text, *taking_sets])
    return {'원문의 편성·권장 학기에 듣지 못한 과목': {'답': text, **{k: v for k, v in rows.items() if k in late}}}


def _sets_not_taken(kg, courses, finished, sets):
    """고른 과목 묶음마다 → (권장 학기가 지났는데 이수하지 않은 과목, 권장 학기에 맞춰 지금 듣는 과목)의 글.
    전공필수는 따로 세므로 뺀다."""
    overdue_rows, taking_rows = [], []
    for name, nodes in sets:
        left = [
            c
            for c in nodes
            if c['attrs'].get('classification') != '전공필수'
            and _plan(kg, c)[0]
            and not course_lists._passed(kg, c, courses)
        ]
        left.sort(key=lambda c: _plan(kg, c)[0])
        overdue = [c for c in left if _last_planned(_plan(kg, c)[0]) <= finished]
        taking = [c for c in left if _last_planned(_plan(kg, c)[0]) > finished and _taking(kg, c, courses)]
        say = lambda c: '%s(%s)' % (c['name'], _plan_text(_plan(kg, c)[0]))
        label = re.sub(r'\)?\s*\d+\s*과목\s*(?:\(필수 아님\))?\s*$', '', name) + (
            ', 필수 아님)' if re.search(r'\)\s*\d+\s*과목', name) else '(필수 아님)'
        )
        if overdue:
            names = ', '.join(say(c) + (' — 지금 듣는 중' if _taking(kg, c, courses) else '') for c in overdue)
            overdue_rows.append('아직 이수하지 않은 %s %d과목 — %s' % (label, len(overdue), names))
        if taking:
            taking_rows.append('%s 가운데 지금 권장 학기에 맞춰 듣는 과목 — %s' % (label, ', '.join(map(say, taking))))
    return overdue_rows, taking_rows


def _electives_not_taken(kg, courses, finished, already):
    """권장 학기가 지났는데 이수하지 않은 전공선택(already에 이미 적은 과목은 뺌). 없으면 None."""
    left = [
        c
        for c in kg.courses.values()
        if c['attrs'].get('classification') == '전공선택'
        and _plan(kg, c)[0]
        and not course_lists._passed(kg, c, courses)
        and _last_planned(_plan(kg, c)[0]) <= finished
        and c['name'] not in already
    ]
    if not left:
        return None
    left.sort(key=lambda c: (_plan(kg, c)[0], c['name']))

    def state(c):
        if _taking(kg, c, courses):
            return ', 지금 듣는 중'
        return ', 들었지만 학점을 얻지 못함' if my_record._find(kg, c, courses) else ''

    return '권장 학기가 지났는데 이수하지 않은 전공선택(골라 듣는 과목이라 꼭 들어야 하는 것은 아님) %d과목 — %s' % (
        len(left),
        ', '.join('%s(%s%s)' % (c['name'], _plan_text(_plan(kg, c)[0]), state(c)) for c in left),
    )


def _compare_terms(kg, nodes, courses, terms):
    """이수한 과목마다 원문 학기와 처음 들은 학기를 견준다 → ({과목명: 글}, 맞게, 늦게, 앞당기거나 다른 학기에 들은 과목명)."""
    level_term = {t: _level_term(i + 1) for i, t in enumerate(terms)}
    rows, fit, late, early = {}, [], [], []
    for node in nodes:
        plan, plan_name = _plan(kg, node)
        records = my_record._find(kg, node, courses)
        earned = [h for h in records if _earned(h)]
        if not plan or not earned:
            continue
        graded = [h for h in records if _grade(h) and _has_year(h)]
        by_time = lambda h: (int(h['년도']), _TERM_ORDER.get(str(h.get('학기')), 9))
        first, last = min(graded, key=by_time) if graded else earned[-1], earned[-1]
        term = _term(first) if _has_year(first) else None
        if term not in level_term:
            rows[node['name']] = '%s %s | 들은 학기 %s학기(계절학기)' % (
                plan_name,
                _plan_text(plan),
                question_focus._term(first),
            )
            continue
        mine = level_term[term]
        if mine in plan:
            how, group = '맞음', fit
        elif mine > max(plan):
            how, group = '늦게 들음', late
        elif mine < min(plan):
            how, group = '앞당겨 들음', early
        else:
            how, group = '다른 학기에 들음', early
        group.append(node['name'])
        rows[node['name']] = '%s %s | %s %s학기 = %d학년 %d학기 | %s%s' % (
            plan_name,
            _plan_text(plan),
            '들은 학기' if last is first else '처음 들은 학기',
            question_focus._term(first),
            *mine,
            how,
            '' if last is first else '(뒤에 %s학기에 다시 들음)' % question_focus._term(last),
        )
    return rows, fit, late, early


# ── 짚은 과목의 기록, 학번의 경과조치 ──

_BOTH_TIMES = re.compile(
    r'(?:둘|두\s*번|두번|2번)\s*(?:다|모두|전부)|(?:두\s*번|두번|중복)\S{0,3}\s*(?:\S+\s*){0,2}?(?:쳐|치|인정|들어가|세|계산|합산|잡히|더해)|한\s*번만'
)
_PRINTED = re.compile(
    r'(?:뭐|뭘|무엇|어디|어떤\s*\S+|무슨\s*\S+)\S{0,3}\s*(?:찍혀|찍힌|찍혔|잡혀|잡힌|잡혔|돼\s*있|되어\s*있|들어가\s*있|나와\s*있|나오|적혀|기록돼|기록되)'
)


def twice(kg, user, courses, asked=None):
    """'이산수학 두 번 들었는데 둘 다 쳐줘?' — 다시 들은 과목은 어느 기록이 몇 학점으로 들어가는지."""
    q = str(user.get('질문') or '')
    if not _BOTH_TIMES.search(q) or re.search(
        r'(?:전공|교양|총|전체|졸업|전필|전선)\S*\s*(?:\S+\s*){0,3}?(?:몇|얼마)', q
    ):
        return {}
    named = _named(kg, asked)
    if len(named) > 1 and not re.search(r'두\s*번|두번|2번|중복|재수강|다시', q):
        return {}  # 두 과목을 가리킨 '둘 다'
    kept, rows = {id(c) for c in requirement_values.counted(courses)}, []
    for node in named:
        earned = [h for h in my_record._find(kg, node, courses) if _earned(h)]
        counted, dropped = [h for h in earned if id(h) in kept], [h for h in earned if id(h) not in kept]
        if len(counted) == 1 and dropped:
            rows.append(
                '%s: 한 번(%s학점)만 셈 — 뒤에 다시 들은 %s학기 %s 기록이 들어가고, 앞의 %s 기록은 지워져 들어가지 않음'
                % (
                    node['name'],
                    _credits(counted[0]),
                    question_focus._term(counted[0]),
                    _grade(counted[0]),
                    ', '.join('%s학기 %s' % (question_focus._term(h), _grade(h)) for h in dropped),
                )
            )
    return {'두 번 들은 과목의 학점': {'답': ' / '.join(rows)}} if rows else {}


def printed_as(kg, user, courses, asked=None):
    """'내 성적표엔 그거 뭐로 찍혀 있어?' — 성적표에 적힌 이수구분."""
    q, named = str(user.get('질문') or ''), _named(kg, asked)
    if not _PRINTED.search(q) or not 0 < len(named) <= 5 or re.search(r'재수강|규정|원문', q):
        return {}
    rows = []
    for node in named:
        records = my_record._find(kg, node, courses)
        if records:
            taken = ', '.join('%s학기 %s' % (question_focus._term(h), _grade(h) or '성적 없음') for h in records)
            rows.append('%s: 이수구분 %s(%s)' % (node['name'], records[-1].get('이수구분'), taken))
    return {'성적표에 적힌 구분': {'답': ' / '.join(rows)}} if rows else {}


def transition(kg, user, result):
    """'나는 경과조치 해당 없지?' — 이 학생의 학번에 경과조치가 없다고 자료에 적혀 있으면 그것."""
    q, admission = str(user.get('질문') or ''), (result.get('범위') or {}).get('입학연도')
    if result.get('결론') in (None, '판정하지 않음') or not admission or not re.search(r'경과\s*조치', q):
        return {}
    other_cohort = any(int(y) % 100 != int(admission) % 100 for y in re.findall(r'(?<!\d)(?:20)?(\d\d)\s*학번', q))
    if other_cohort or re.search(r'친구|선배|후배|동기|동생|언니|오빠|누나|형\s*은', q):
        return {}
    for i, n in kg.nodes.items():
        if n['name'].startswith('%s학번' % admission) and any(
            c.get('관계') == '경과조치 있음' and c.get('값') is False for c in kg.claims.get(i) or []
        ):
            text = '없음 — 현재 %s학번에 대한 경과조치는 없음(학사담당자 확인)' % admission
            return {'이 학생에게 적용되는 경과조치': {'답': text}}
    return {}


# ── 들어오는 곳 ──

_SAID_MINE = re.compile(
    r'(?<![가-힣])(?:내|나|난|제|저|전|본인)(?:는|가|도|의|한테)?(?![가-힣])|(?:이수|수강|취득|채운|부족|신청)(?:한|했|된)|들은|들었|듣고\s*있|듣는\s*중|수강\s*중|땄|딴\s|받은|받았|뜬|떴|채운|채웠|남은|남았|남아|모자|부족|두\s*번|(?:빠진|빠트린|안\s*한|못\s*한|미이수한?)\s*(?:과목|전공|전필|전선|교양|필수)|이수하지\s*(?:않은|못한)\s*(?:과목|전공|전필|전선|교양|필수)|(?:지난|저번)\s*학기\S{0,3}\s*(?:\S+\s+){0,3}?(?:들|이수|수강|받|땄|딴|몇|뭐)'
)


def _already_answered(way):
    """다른 셈이 이미 같은 것을 낸 칸이 있는가."""
    answered = (
        course_lists.FINISH_KEY,
        course_lists.PLUS_KEY,
        course_lists.EACH_KEY,
        course_lists.MANY_KEY,
        course_lists.PACE_KEY,
        course_lists.ALL_MUST_KEY,
    )
    return any(
        k.startswith(('들은 ', '성적이 가장', '이수한 전공 과목 가운데', '지금 듣는')) or k in answered for k in way
    )


def extra(kg, user, result, courses, way, sel=None, asked=None):
    """질문에 맞는 셈 하나(없으면 {}). way는 다른 셈이 이미 낸 칸들로, 거기에 답이 있거나 과목 하나를 짚어 물었으면 붙이지 않는다."""
    q, prev = str(user.get('질문') or ''), str(user.get(PREV) or '')
    among = re.fullmatch(
        r'\s*(?:그럼\s*|그러면\s*)?(?:그|이|저)\s*(?:중|가운데)\S{0,2}\s*(전필|전공\s*필수|전공)\S{0,2}\s*(?:과목\S{0,2}\s*)?(?:뭐\S*|무엇\S*|있\S*|몇\s*개\S*|어떤\s*\S+|어느\s*\S+)?[\s?.!~]*',
        q,
    )
    if among and missed_on_time(prev):  # '(제때 못 들은 과목 뭐야?) 그중 전필은?'
        got = on_time(kg, {**user, '질문': '제때 못 들은 %s 뭐야?' % among[1]}, result, courses)
        if got:
            return got
    # '전필이랑 전선이 무슨 차이야?'처럼 규정·일정을 물은 말에는 본인이 들은 값을 붙이지 않는다
    about_rule = bool(
        sel
        and transcript_context.target(sel) == '규정'
        and not _SAID_MINE.search('%s %s' % (q, user.get('질문 풀이') or ''))
    )
    if not any(isinstance(v, dict) and '답' in v for v in way.values()):
        got = (
            (not about_rule and on_time(kg, user, result, courses, sel, asked))
            or twice(kg, user, courses, asked)
            or printed_as(kg, user, courses, asked)
            or transition(kg, user, result)
        )
        if got:
            return got
    if about_rule:
        # 앞에서 내 기록을 묻다가 '은/는'으로 견준 말이면 내 기록을 물은 것이다
        compared = (
            re.search(_SAID_MINE.pattern + r'|이었|였(?:어|지|더|나|죠|습)|\S었(?:어|지|나|더라)', prev)
            and re.search(r'(?:전공|교양|전필|전선|필수|선택)\S{0,2}?[은는도](?![가-힣])', q)
            and not re.search(r'배분|편성|기준|권장|로드맵|규정|원문|자료|(?<![가-힣])표(?![가-힣])', q)
        )
        return by_term(user, courses) if compared else {}
    mentions = [m.get('언급') if isinstance(m, dict) else m for m in (sel or {}).get('mentions') or []]
    named = any(m and str(m) in q and not course_lists._kinds(str(m)) for m in mentions)
    if (sel or {}).get('courses') and named or _already_answered(way):
        return {}
    return (
        two_times(user, result, courses)
        or by_term(user, courses)
        or by_level(user, result, courses)
        or by_area(kg, user, courses)
        or gap(user, result)
        or left_must(kg, user, result, courses)
        or narrowed(kg, user, result, courses, sel)
    )
