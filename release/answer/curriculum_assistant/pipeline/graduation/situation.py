"""이어진 상황: 앞 질문부터 이번 질문까지 '이렇다고 치면'으로 쌓인 것(들을 과목, 빼거나 떨어질 과목, 이름 없이 말한 과목, 지금 듣는 과목 통과).

학생의 말은 별명과 '그거'로 줄어 있어 글자로는 다 읽을 수 없다. 고르기 모델이 풀어 쓴 문장(question_resolved)에는 온전한 과목 이름이 있으므로,
그 문장의 가정 절에서 읽고 고르기의 '가정' 칸과 앞 질문의 상황을 합친다. 셈은 하지 않는다 — requirement_values._suppose와 carried_rules가 이 상황을 받아 다시 판정한다.
상황은 대화마다 메모리에만 둔다(내용을 디스크에 적지 않음)."""

import re
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from typing import NamedTuple

_REMEMBER = 2000  # 기억하는 대화 수(오래된 것부터 버림)
_TURNS_BACK = 4  # 앞 상황을 이어받는 질문 수
_MOST = 8  # 한 상황에 넣는 과목 수의 상한. 넘으면 읽지 못한 것으로 본다
_KEPT = OrderedDict()  # 대화 번호 → (턴, Situation)

PASSING = '지금 듣는 과목 통과'  # 고르기의 '가정'에 더하는 칸
SITUATION = '이어진 상황'  # sel에 적는 칸


class Unnamed(NamedTuple):
    """이름 없이 말한 과목들: '다른 과 전공 3학점짜리 하나'."""

    kind: str  # 이수구분
    credits: float
    label: str
    count: int = 1
    guessed: bool = False  # 학점을 말하지 않아 3학점으로 보았는가


@dataclass
class Situation:
    adding: list = field(default_factory=list)  # 들었다고 볼 과목 이름
    dropping: list = field(default_factory=list)  # 빼거나 통과하지 못했다고 볼 과목 이름
    areas: list = field(default_factory=list)  # 교양 영역으로 말한 과목: '사회와문화 영역 1과목'
    unnamed: list = field(default_factory=list)
    less: list = field(default_factory=list)  # 이름 없이 빼는 과목: '자유선택 하나 빠지면'
    instead: list = field(default_factory=list)  # 'A 대신 B'의 A. 앞에서 더한 과목이면 도로 뺀다
    passing: bool = False  # 지금 듣는 과목을 (dropping 말고는) 모두 통과한다고 보는가

    @property
    def changes(self):
        """지금 듣는 과목을 통과하는 것 말고 바꾸는 것이 있는가."""
        return bool(self.adding or self.dropping or self.areas or self.unnamed or self.less)

    def __bool__(self):
        return self.changes or self.passing


def _flat(text):
    return re.sub(r'[\s·ㆍ・]+', '', str(text or ''))


# ── 풀이에서 읽기 ──

_TAKE = r'(?:이수|수강|통과|합격|취득|들(?:으|었|을|어|은|는)|듣|더하|더해|추가|포함|채우|넣)(?!\s*해야|\s*하여야|어야)'
_DROP = r'(?:제외|빼|뺀|뺄|미통과|미이수|낙제|탈락|철회|취소|떨어|불합격|(?<![A-Za-z])F\s*(?:로|가\s*(?:되|나)|이고|인\s*(?:채|상태|경우)|(?:라고\s*)?가정)|통과하지\s*못|이수하지\s*(?:않|못))'
# 가정 절의 끝: '…을 모두 이수하면', '…를 더 들었을 때', '…를 이수했다고 가정할 때', '…를 이수해도'
_CLAUSE = re.compile(
    r'(?:%s|%s)[가-힣\s]{0,12}?(?:면|때|경우|가정[가-힣]*|해도|들어도|대도|상(?:태|황)에서)(?=[\s,.?은는에도]|$)'
    % (_TAKE, _DROP)
)
_PASSES_ALL = re.compile(
    r'(?:수강\s*(?:중|하는|\s*과목)|듣(?:는|고\s*있는)|이번\s*학기|나머지)[^.?]{0,24}?(?:(?:모두|전부|다)\s*)?(?:통과|이수|합격|마치)'
)
# 이미 이수한 것·학점 말만 있는 절이면 가정이 아니다
_NOT_SUPPOSED = re.compile(
    r'(?:복수|부|연계|융합|다)\s*전공(?:을|를)?\s*(?:하|신청|이수)|면제|편입|(?<![가-힣])전과|휴학|재입학|(?<![A-Za-z])W|중도\s*포기'
)  # '컴퓨터비전과'는 전과가 아니다


def clause(reading):
    """풀이에서 가정한 부분. 가정이 없으면 빈 글."""
    ends = [m.end() for m in _CLAUSE.finditer(str(reading or ''))]
    return str(reading)[: ends[-1]] if ends else ''


def names_in(kg, text, spoken=()):
    """글에 온전히 적힌 과목 이름들(적힌 차례). 긴 이름부터 찾아 '표준현장실습1' 속의 '현장실습1'을 세지 않는다.
    두 글자 이름('탁구')은 다른 낱말일 수 있어 spoken(고르기가 과목으로 언급한 말)에 있을 때만."""
    left, found, spoken = _flat(text), [], {_flat(x) for x in spoken}
    for name in sorted({c['name'] for c in kg.courses.values()}, key=lambda n: -len(_flat(n))):
        key = _flat(name)
        if len(key) < 3 and key not in spoken:
            continue
        # '현장실습 12학점'의 '현장실습1'은 과목 이름이 아니다
        pattern = re.escape(key) + (r'(?!\d)' if key[-1].isdigit() else '')
        at = re.search(pattern, left)
        if at:
            found.append((at.start(), name))
            left = re.sub(pattern, '|' * len(key), left)
    return [name for _at, name in sorted(found)]


_COUNT = {'한': 1, '하나': 1, '두': 2, '둘': 2, '세': 3, '셋': 3, '네': 4, '넷': 4, '다섯': 5}
_HOW_MANY = r'(?P<n>\d+|하나|한|둘|두|셋|세|넷|네|다섯)\s*(?:개|과목)?'
_KIND = r'(?P<kind>(?:다른|타|딴)\s*(?:학\s*)?과(?:의)?\s*(?:전공)?|전공\s*선택|전공|자유\s*선택|교양)'
_UNNAMED = re.compile(
    r'(?:(?P<c1>\d+)\s*학점(?:짜리|인)?\s*)?%s\s*(?:교과목|과목)?(?:을|를)?\s*(?:(?P<c2>\d+)\s*학점(?:짜리|인)?\s*(?:과목)?(?:을|를)?\s*)?%s(?=\s*(?:를|을|만|씩|더|추가|이수|들)|\s|$)'
    % (_KIND, _HOW_MANY)
)


_ONE_LESS = re.compile(
    r'%s[^.?]{0,16}?(?:중|가운데)(?:에서?)?\s*%s(?:를|을|만|가|이)?\s*(?:더\s*)?(?:%s)' % (_KIND, _HOW_MANY, _DROP)
)


def _kind_of(word):
    word = _flat(word)
    if re.match('다른|타|딴', word) or word == '자유선택':
        return '자유선택'
    return '확대교양' if word == '교양' else '전공선택'


def unnamed_in(text):
    """'다른 과 전공 3학점짜리 과목 하나', '전공 과목 2개'처럼 이름 없이 말한 과목들."""
    found = []
    for m in _UNNAMED.finditer(text):
        count = int(m['n']) if m['n'].isdigit() else _COUNT[m['n']]
        credits = m['c1'] or m['c2']
        if not 0 < count <= 6 or credits and not 0 < int(credits) <= 12:
            continue
        label = {'자유선택': '자유선택(다른 학과 전공 포함)', '확대교양': '교양', '전공선택': '전공'}[
            _kind_of(m['kind'])
        ] + ' 과목'
        found.append(Unnamed(_kind_of(m['kind']), float(credits or 3), label, count, not credits))
    return found


_INSTEAD = re.compile(r'\s*(?:\([^)]*\)\s*)?(?:과목|을|를|이|가|은|는)?\s*(?:대신|말고|아니라|아닌)')


# 가정의 배경을 말한 절의 끝: '데이타통신 대체가 불가한 상황에서,', '운영체제가 열리지 않으므로'. 이 앞의 과목은 들었다고 치는 과목이 아니다
_BACKGROUND = re.compile(
    r'(?:상황|상태|조건)(?:에서|이므로|이라서?|이니|인데)|때문에|(?:므로|(?<!에)서|지만|[은는던인한]데|으니|니까)\s*,'
)


# '운영체제 수강이 어려워서', '운영체제를 들을 수 없으면', '운영체제를 못 들으면' — 들었다고 친 것이 아니다
_CANNOT_AFTER = re.compile(
    r'[가-힣]{0,3}?\s*(?:이|가|을|를|은|는)?\s*(?:하지|지|할\s*수|수|하기|기)?\s*(?:가|는|도|조차)?\s*(?:못|않|없|불가|어려|어렵|힘들|안\s*[되돼될])'
)
_CANNOT_BEFORE = re.compile(r'(?:못|안)\s*$')


def _cannot_take(text, verb):
    """이 동사가 못 듣는다는 말인가."""
    return bool(_CANNOT_AFTER.match(text[verb.end() :]) or _CANNOT_BEFORE.search(text[: verb.start()]))


def _after_background(text):
    """동사 앞의 글에서 배경을 말한 절을 뺀 것."""
    ends = [m.end() for m in _BACKGROUND.finditer(text)]
    return text[ends[-1] :] if ends else text


def read(kg, reading, spoken=()):
    """풀이 한 문장의 상황. 가정한 말이 없으면 빈 Situation."""
    text = clause(reading)
    out = Situation()
    if not text or _NOT_SUPPOSED.search(text):
        return out
    begin = 0
    for m in re.finditer(r'(?P<drop>%s)|%s' % (_DROP, _TAKE), text):
        if not m['drop'] and _cannot_take(text, m):
            begin = m.end()
            continue
        names = [n for n in names_in(kg, _after_background(text[begin : m.start()]), spoken) if n not in out.adding + out.dropping]
        out.instead += [n for n in names if _INSTEAD.match(text[text.find(n, begin) + len(n) :])]
        names = [n for n in names if n not in out.instead]
        (out.dropping if m['drop'] else out.adding).extend(names)
        if not m['drop']:
            out.unnamed += unnamed_in(_without_names(text[begin : m.start()], names))
        begin = m.end()
    less = _ONE_LESS.search(text) if not out.dropping else None
    if less:
        count = int(less['n']) if less['n'].isdigit() else _COUNT[less['n']]
        out.less.append(Unnamed(_kind_of(less['kind']), 0.0, _flat(less['kind']) + ' 과목', count))
    out.passing = bool(_PASSES_ALL.search(text))
    return out


def _without_names(text, names):
    for name in names:
        text = text.replace(name, ' ')
    return text


# ── 앞 상황과 합치기 ──

_MORE = re.compile(
    r'까지|거기에|거기다|추가|얹|더\s*(?:하|들|넣)|도\s*(?:넣|듣|들|하|포함)|마저|같이|함께|도\s*[?.~!ㅋㅎ]*$'
)
_AGAIN = re.compile(r'(?:지금\s*까지|현재|성적표)\s*(?:기준|만|대로|로만)|처음부터|없던\s*걸로|가정\s*말고')


def adds_on(utterance):
    """'까지'·'거기에'처럼 앞의 가정에 더하는 말인가."""
    return bool(_MORE.search(utterance)) and not _AGAIN.search(utterance)


def join(before, now, utterance):
    """앞 상황(before)에 이번에 읽은 것(now)을 이은 상황.
    풀이에 앞의 과목이 하나라도 다시 적혔거나, 더한다·뺀다고 한 말이면 앞의 것을 잇는다. 다른 과목만 새로 말했으면('A 들으면? > B 들으면?') 바꾼다."""
    if not before or _AGAIN.search(utterance):
        return now
    out = replace(now, passing=now.passing or before.passing)
    if set(before.adding) & set(now.adding):  # 풀이가 앞의 과목을 다시 적었으면 그 목록이 전부다
        out.unnamed = now.unnamed or ([] if now.dropping else before.unnamed)
        out.areas = now.areas or before.areas
        return out
    # 앞에서 더한 것을 도로 빼는가. 이수한(듣는) 과목이 떨어지면 어떻게 되는지는 새로 묻는 것이라 앞에서 더한 것을 잇지 않는다
    takes_back = bool(set(before.adding) & set(now.dropping + now.instead))
    if takes_back or _MORE.search(utterance) and not now.dropping:
        out.adding = [n for n in before.adding if n not in now.adding + now.dropping + now.instead] + now.adding
        out.unnamed = before.unnamed + [x for x in now.unnamed if x not in before.unnamed]
        out.areas = before.areas + [x for x in now.areas if x not in before.areas]
        out.dropping = [n for n in before.dropping if n not in now.adding] + now.dropping
    return out


def previous(conversation_id, turn):
    """이 대화에서 앞 질문까지의 상황."""
    at, kept = _KEPT.get(conversation_id) or (0, None) if conversation_id else (0, None)
    return kept if kept and at < turn <= at + _TURNS_BACK else None


def keep(conversation_id, turn, now):
    if not conversation_id:
        return
    _KEPT[conversation_id] = (turn, now)
    _KEPT.move_to_end(conversation_id)
    while len(_KEPT) > _REMEMBER:
        _KEPT.popitem(last=False)


# ── 고르기 결과에 반영하기 ──


def follow(kg, sel, utterance, courses, conversation_id, turn, last_answer=''):
    """이번 질문까지의 상황을 읽어 sel의 '가정' 칸을 그 상황 전체로 맞추고, 다음 질문을 위해 기억한다. 가정한 질문이 아니면 아무것도 바꾸지 않는다.
    courses: 성적표의 과목들. last_answer: 앞 답('셋 다 들으면'의 셋을 찾는 곳)."""
    asks = [x for x in sel.get('물은 것') or [] if isinstance(x, dict)]
    supposed = [x['가정'] for x in asks if isinstance(x.get('가정'), dict) and any(x['가정'].values())]
    spoken = [str(m.get('언급') if isinstance(m, dict) else m) for m in sel.get('mentions') or []]
    now = read(kg, sel.get('question_resolved'), spoken)
    before = previous(conversation_id, turn)
    if before and not _BACK_TO_NOW.search(utterance):
        sel[BEFORE] = dict(vars(before))
    if re.search(r'(?:빼고|말고|제외하고)(?:는|선)?\s*(?:다|모두|전부)\s*(?:들|이수|했)', utterance):
        return None  # '컴퓨터구조 빼고 다 들은 거야'는 뺀 과목을 가정한 말이 아니다
    if not supposed and not (now and _ABOUT_REQUIREMENT.search(_after_clause(sel.get('question_resolved')))):
        return None  # '자료구조를 다시 듣는다고 할 때 언제 열리는지'는 요건을 묻는 말이 아니다
    now = _with_model(kg, now, supposed, utterance)
    out = _only_possible(join(before, now, utterance), courses)
    out = _as_counted(kg, out, utterance, last_answer, courses)
    if not out or len(out.adding) + len(out.areas) + sum(x.count for x in out.unnamed) > _MOST:
        return None
    keep(conversation_id, turn, out)
    if not out.changes or _same_as_model(kg, out, supposed, courses):
        return None
    sel['물은 것'] = [x for x in asks if x.get('연산') != '가정'] + [_as_asked(out, asks, supposed)]
    sel[SITUATION] = dict(vars(out))  # 실행 기록에 남으므로 보통 값으로 적는다
    return out


BEFORE = '앞에서 가정한 상황'
_BACK_TO_NOW = re.compile(r'지금\s*(?:까지|기준)|현재|성적표\s*(?:로|대로|기준)|처음부터|없던\s*걸로|취소')


def before_this(sel):
    """앞 질문까지 가정한 상황. '(딥러닝까지 들으면 전공은 끝?) 자유 대신 전공을 하나 더 넣는 건?'처럼 이번 말은 가정을 되풀이하지 않을 때 쓴다. 없으면 None."""
    return Situation(**sel[BEFORE]) if sel.get(BEFORE) else None


def of(sel):
    """이번 질문의 상황. follow가 적은 것이 없으면 None."""
    return Situation(**sel[SITUATION]) if sel.get(SITUATION) else None


_ABOUT_REQUIREMENT = re.compile(r'학점|요건|충족|졸업|남[는은아]|부족|모자|채[우워]|비는|필요')


def _after_clause(reading):
    return str(reading or '')[len(clause(reading)) :]


def _official(kg, mention):
    """고르기가 적은 이름 → 온전한 과목 이름. 과목 하나로 이어지지 않으면 None."""
    from .requirement_values import match_course

    listed = match_course(kg, re.sub(r'\s*\([A-Z]{3}\d{4}\)', '', str(mention)), [])[1]
    names = {x.name for x in listed}
    return names.pop() if len(names) == 1 else None


def _with_model(kg, now, supposed, utterance):
    """풀이에서 읽은 것에 고르기의 '가정' 칸을 더한다. 풀이가 떨어지거나 뺀다고 한 과목은 '더할 과목'에 적혀 있어도 뺀 것으로 둔다.
    '시프 빼면?'인데 '더할 과목'에만 있고 풀이의 과목 목록에 없는 것도 뺀 것이다."""
    from .requirement_values import _area_said

    adding, dropping, areas = list(now.adding), list(now.dropping), []
    taken_out = bool(now.adding and re.search(_DROP, utterance))
    for x in supposed:
        drops = [_official(kg, m) for m in x.get('뺄 과목') or []]
        dropping += [n for n in drops if n and n not in dropping + adding]
        for m in x.get('더할 과목') or []:
            name = _official(kg, m)
            if name and name not in dropping + adding + now.instead:
                (dropping if taken_out else adding).append(name)
            elif not name and _area_said(kg, m) and str(m) not in areas:
                areas.append(str(m))
    return replace(now, adding=adding, dropping=dropping, areas=areas)


def _only_possible(now, courses):
    """성적표와 견주어 뜻이 없는 것을 던다: 이미 취득한 과목을 더하는 것, 듣지 않은 과목을 빼는 것."""
    from .judging import PASS_GRADES

    grade = lambda c: str(c.get('성적') or '').strip().upper()
    passed = {_flat(c.get('과목명')) for c in courses if grade(c) in PASS_GRADES}
    listed = {_flat(c.get('과목명')) for c in courses}
    if now.passing:  # 지금 듣는 과목은 통과한다고 이미 보고 있다
        passed |= {_flat(c.get('과목명')) for c in courses if not grade(c)}
    return replace(
        now,
        adding=[n for n in now.adding if _flat(n) not in passed],
        dropping=[n for n in now.dropping if _flat(n) in listed],
    )


_ALL_OF_THEM = re.compile(r'(?<![가-힣])(둘|셋|넷|(?:두|세|네)\s*(?:개|과목))\s*(?:다|모두|전부)')


def count_of_all(utterance):
    """'셋 다'·'두 개 모두'의 개수. 없으면 None."""
    m = _ALL_OF_THEM.search(utterance)
    return _COUNT[m[1][0]] if m else None


def _as_counted(kg, now, utterance, last_answer, courses):
    """'셋 다 들으면'처럼 개수로 가리킨 말: 읽은 과목 수가 그 개수와 다르면 앞 답에 나온 (아직 이수하지 않은) 과목에서 찾는다. 그래도 개수가 맞지 않으면 상황을 세우지 않는다."""
    m = _ALL_OF_THEM.search(utterance)
    if not m or not now.adding or now.dropping or now.areas or now.unnamed or len(now.adding) == _COUNT[m[1][0]]:
        return now
    named = _only_possible(Situation(adding=names_in(kg, last_answer)), courses).adding
    for found in (named, now.adding + [n for n in named if n not in now.adding]):
        if len(found) == _COUNT[m[1][0]]:
            return replace(now, adding=found)
    return Situation()


def _same_as_model(kg, now, supposed, courses):
    """고르기의 '가정' 칸이 (뜻이 없는 것을 던 뒤) 이미 이 상황 그대로인가."""
    if now.passing or now.unnamed or now.less or len(supposed) != 1:
        return False
    adds = {_official(kg, m) for m in supposed[0].get('더할 과목') or []} - {None}
    drops = {_official(kg, m) for m in supposed[0].get('뺄 과목') or []} - {None}
    model = _only_possible(Situation(adding=list(adds - drops), dropping=list(drops)), courses)
    return set(model.adding) == set(now.adding) and set(model.dropping) == set(now.dropping)


def _as_asked(now, asks, supposed):
    """상황 전체를 고르기의 '물은 것' 한 줄로."""
    old = next((x for x in asks if x.get('연산') == '가정'), {})
    changes = {
        '더할 과목': now.adding + now.areas,
        '뺄 과목': list(now.dropping),
        '학점': [] if now.unnamed else [row for x in supposed for row in x.get('학점') or []],
        '이름 없는 과목': list(now.unnamed),
        '이름 없이 뺄 과목': list(now.less),
        PASSING: now.passing,
    }
    return {'연산': '가정', '항목': old.get('항목') or '전체', '과목 언급': old.get('과목 언급'), '가정': changes}
