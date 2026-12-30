"""질문 하나에서 학생이 말한 학점을 읽는다.

'전필 21 들었고 이번 학기에 교양 6 듣는데 졸업까지 몇 학점 남아?' → 전공필수 21(들음), 교양 6(듣는), 묻는 말 '졸업까지 몇 학점 남아'.
읽는 차례: ① 남은 기간·졸업논문처럼 학점이 아닌 말을 가린다 ② 학점 말마다 상태(들음·듣는·예정…)를 정한다
③ 나란히 말한 학점은 바로 뒤 학점의 풀이말을 함께 쓴다 ④ '교양은 다 들었고'처럼 구분을 통째로 말한 것을 읽는다 ⑤ 묻는 말을 가른다.
구분 이름이나 숫자가 하나라도 읽히지 않은 채 남으면 '읽음'이 False다 — 부르는 쪽(said_credits)은 그런 질문으로 셈하지 않는다."""

import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal

from . import credit_words as words
from .credit_words import (
    AFTER,
    AND,
    AREA,
    ASK,
    COUNT,
    GOAL,
    IF,
    NOW,
    PARTICLE,
    PART,
    PAST,
    RULE,
    SET,
    SHORT,
    SUM,
    TERM_COUNT,
    UNK,
    area_of,
)

NEXT_WORD = '이음'  # 상태를 바로 뒤 학점 말에서 가져올 학점(읽는 동안에만 쓴다)
COMING = ('now', 'next', 'season')  # 이번 학기·다음 학기·계절학기(words.FRAME의 묶음 이름)
EACH_TERM_BEFORE = r'(?:(?:한|매|1)\s*학기|학기\s*(?:당|마다))\s*(?:에|마다)?\s*$|각각\s*$'


def read(text, need=None):
    """한 질문 → {'글', '학점': [{'글자','구분','학점','상태','때','자리','끝'}], '묻는 말', '남은 말', '읽음'}. need: {구분 또는 None(졸업): 원문 기준 학점}."""
    return _Reader(text, need or {}).read()


# ---------------- 글자 자리 도우미 ----------------
def sentence_end(text, at):
    """이 자리가 든 문장의 끝 → (끝 자리, 끝맺은 부호)."""
    mark = words.SENTENCE_END.search(text, at)
    return mark.start(), mark[0]


def _sentence_start(text, at):
    return max([m.end() for m in words.SENTENCE_END.finditer(text[:at]) if m[0]] + [0])


def _asked_after(text, at):
    """풀이말 바로 뒤가 묻는 끝인가 — '되는 거지?'·'되나요'. 뒤에 말이 더 이어지면('되고 전공은…') 묻는 말이 아니다."""
    end, mark = sentence_end(text, at)
    rest = text[at:end]
    return bool(words.ASKING.fullmatch(rest + ('?' if '?' in mark else ''))) and (
        '?' in mark or bool(words.QUESTION_END.fullmatch(rest))
    )


def _together(names):
    """나란히 말한 구분을 합친 학점의 구분('교양 전공 합쳐서 90학점' → None = 총학점). 셈할 수 없는 짝이면 ''."""
    said = set(names)
    if '교양' in said and '전공' in said or '교양' in said and {'전공필수', '전공선택'} <= said:
        return None
    if said == {'전공필수', '전공선택'} or said == {'최소전공', '심화전공'}:
        return '전공'
    if {'기초교양', '균형교양'} <= said and said <= {'기초교양', '균형교양', '확대교양', '교양잔여'}:
        return '교양'
    return next(iter(said)) if len(said) == 1 else ''


def _amount(match):
    """학점 말 하나(words.MENTION) → (구분을 부른 글자, 학점)."""
    if any(match[k] for k in ('bare', 'term', 'cop', 'of', 'fix', 'cur', 'back')):
        return None, Decimal(next(match[k] for k in ('n', 'n2', 'n3', 'n4', 'n5', 'n6', 'n7') if match[k]))
    g = match.groups()
    return (g[0] or g[2]), Decimal(next(x for x in (g[1], g[3], g[4], g[5]) if x))


def _outside_as_free(raw):
    """'타과전공 9 들었는데'·'나머지 9는 타과전공이야' — 숫자 옆에 말한 타 학과 과목은 자유선택(담당자 77~78줄)으로 읽는다. 글자 수는 그대로 둔다."""

    def put(m):
        before, after = raw[: m.start()], raw[m.end() :]
        number_after = re.match(
            r'\s*(?:은|는|이|가|을|를|도|만|으로|로)?\s*(?:(?:학점\S?|총|이미|지금|벌써|현재|딱|겨우|들은\s*(?:거|게|것|건)\S?)\s*)*\d{1,2}(?!\d)(?!\s*(?:개|과목|번|학기|학년))',
            after,
        )
        number_before = re.search(
            r'(?<![\d.])\d{1,2}\s*(?:학점)?\s*(?:은|는|이|가)?\s*(?:(?:다|모두|전부)\s*)?$', before
        ) and re.match(r'\s*(?:이고|인데|이야|이에요|예요|입니다|야(?![가-힣])|임(?![가-힣])|이거든|이요|이다)', after)
        return '자유선택'.ljust(len(m[0])) if number_after or number_before else m[0]

    return words.OUTSIDE.sub(put, raw)


def _cleaned(said):
    """읽기 쉽게 다듬은 글(글자 수는 그대로): '전공은 46~', '46일걸'(날짜가 아님), '들엇는데', '타과전공 9'."""
    text = re.sub(
        r'(?<=\d)일(?=\s*(?:걸|껄|거야|거예요|거에요|겁니다|듯|텐데|지도))', '이', re.sub(r'[~～](?!\s*\d)', ' ', said)
    )
    return _outside_as_free(words.TYPO.sub(lambda m: words.TYPO_FIX[m[0]], text))


@dataclass
class _Mention:
    """학점 말 하나를 읽는 동안의 값."""

    match: re.Match
    area: str | None  # 구분을 부른 글자('전필')
    credits: Decimal
    start: int
    end: int
    previous_end: int  # 바로 앞 학점 말의 끝
    next: re.Match | None  # 바로 뒤 학점 말
    per_term: bool = False  # '두 학기 동안 18학점씩'처럼 학기 수를 곱했나
    beside: re.Match | None = None  # 함께 말한 구분들('교양이랑 전공 합쳐서 90학점')
    predicate: re.Match | None = None  # 풀이말
    frame: re.Match | None = None  # 뒤에 나온 때('전공 9학점, 이번 학기에 …')
    own_frame: re.Match | None = None  # 이 학점의 때
    area_behind: re.Match | None = None  # 뒤에 붙인 구분('9학점은 전공이고')
    limit: int = 0  # 이 학점의 풀이말을 찾을 끝 자리
    sentence_end: int = 0
    mark: str = ''  # 문장을 끝맺은 부호
    flags: dict = field(default_factory=dict)  # 학점 말에 덧붙일 칸('맨말', '더함' …)

    @property
    def when(self):
        """이 학점의 때(words.FRAME의 묶음 이름). 때를 말하지 않았으면 None."""
        return self.own_frame.lastgroup if self.own_frame else None

    @property
    def status_by_time(self):
        """풀이말 없이 때만 보고 정하는 상태."""
        if self.when in (None, 'today', 'had'):
            return PAST
        return {'now': NOW, 'next': SET, 'season': SET}.get(self.when, PART)


class _Reader:
    """질문 하나를 읽는 동안의 값. 읽은 글자는 mask에 표시하고, 끝까지 남은 글자로 다 읽었는지를 가린다."""

    def __init__(self, text, need):
        self.said = unicodedata.normalize('NFC', str(text or ''))  # 인용은 쓴 그대로
        self.raw = raw = _cleaned(self.said)
        self.need = need
        self.out = {
            '글': raw,
            '타과 전공': [
                m.start()
                for m in words.OUTSIDE.finditer(self.said)
                if '전공' in m[0] and raw[m.start() : m.end()].startswith('자유선택')
            ],
            '학점': [],
            '묻는 말': '',
            '남은 말': '',
            '읽음': not (words.OTHER_TYPE.search(words.REST_FREE.sub(' ', raw)) or words.BREAKS.search(raw)),
            '한 학기에': bool(words.EACH_TERM.search(raw)),
        }
        self.items = self.out['학점']
        self.mask = [False] * len(raw)  # 읽은 글자
        self.blank = [False] * len(raw)  # 학점이 아니라 빈칸으로 볼 글자
        self.corrected = []  # '70 아니고 75' → (75의 자리, 70)
        self.text = raw  # 학점이 아닌 말을 빈칸으로 바꾼 글
        self.found = []  # 학점 말
        self.frames = []  # 때를 나타내는 말
        self.wholes = []  # 구분을 통째로 말한 꼴('교양은 다 들었고', '자유선택은 없어')
        self.predicates = []  # 지금까지 쓴 풀이말
        self.heads = []  # 학점 말마다 앞에 붙어 상태를 정한 말

    def read(self):
        self._hide_non_credits()
        self._find_mentions()
        for k in range(len(self.found)):
            self._read_mention(k)
        self._share_next_status()
        self._apply_heads()
        self._name_term_load()
        self._mark_running_sums()
        self._read_whole_areas()
        self.items.sort(key=lambda x: x['자리'])
        self._read_that()
        asked_at = self._read_question()
        self._read_rest()
        self.out['남은 말'] = ' '.join(self._unread(0, len(self.text)).split())
        self._split_people(asked_at)
        self._check_all_read()
        self._read_number_only()
        return self.out

    # ---------------- 읽은 글자 표시 ----------------
    def _eat(self, start, end, hide=False):
        for i in range(start, end):
            self.mask[i] = True
            if hide:
                self.blank[i] = True

    def _eat_match(self, match, hide=False):
        self._eat(match.start(), match.end(), hide)

    def _unread(self, start, end):
        """읽은 글자를 빈칸으로 바꾼 글."""
        return ''.join(' ' if x else c for c, x in zip(self.text[start:end], self.mask[start:end]))

    def _sentence(self, at):
        return sentence_end(self.text, at)

    # ---------------- ① 학점이 아닌 말 ----------------
    def _hide_non_credits(self):
        raw = self.raw
        self._hide_term_counts()
        for m in list(words.EACH_TERM.finditer(raw)):
            self._eat(m.end() - 1 if m[0].endswith('씩') else m.start(), m.end(), hide=True)
        for m in words.REST_FREE.finditer(raw):
            self._eat_match(m, hide=True)
            self.out['나머지 자유선택'] = True
        for m in words.THESIS.finditer(raw):
            # '졸업논문은 아직 안 썼어요. 졸업까지 몇 학점 남아요?' — 묻는 말이 아니라 알리는 말일 때만
            end, mark = sentence_end(raw, m.end())
            if '?' not in mark or re.search(r'졸업(?!\s*잔여)|몇|얼마', raw[m.end() : end]):
                self._eat_match(m, hide=True)
        for pattern in (words.PROFILE, words.EXCEPT_NOW):
            for m in pattern.finditer(raw):
                self._eat_match(m, hide=True)
        for m in words.NOT_THAT.finditer(raw):
            self._eat(m.start(), m.start(2) if m[2] else m.end(), hide=True)
            self.corrected.append((m.end() if not m[2] else m.end(2), Decimal(m[1])))
        for m in words.SAME.finditer(raw):  # 고쳐 말하면서 다른 구분은 그대로라고 함
            if '?' not in sentence_end(raw, m.end())[1]:
                self._eat_match(m, hide=True)
        for m in words.THEN.finditer(raw):  # '교양 30 듣고 전공 60 들었어'의 듣고는 뒤 학점의 풀이말을 함께 씀
            if not re.search(r'(?:이번|요번)에\s*(?:총\s*)?\d{1,2}$', raw[: m.start() + 1]):
                self._eat(m.start(1), m.end(1), hide=True)

    def _hide_term_counts(self):
        """'두 학기 남았는데', '1년 더 다니면' — 남은 학기 수로 적어 둔다."""
        for m in words.SPAN.finditer(self.raw):
            count, unit = [x for x in m.groups() if x][:2]
            if unit in ('학기', '년', '학년'):
                n = TERM_COUNT.get(count) or int(count)
                self.out['학기 수'] = n if unit == '학기' else 2 * n
            self._eat_match(m, hide=True)

    def _find_mentions(self):
        text = ''.join(' ' if hidden else c for c, hidden in zip(self.raw, self.blank))
        for at, _wrong in self.corrected:
            if text[at - 1 : at] == ' ' and not re.search(AREA + r'\s*' + PARTICLE + r'\s*$', text[:at]):
                # 앞에 구분 이름이 있으면('전공 70 아니고 75') 그 이름과 이어 읽고, 없으면 고쳐 말한 수라고 표시한다
                text = text[: at - 1] + '\x00' + text[at:]
        self.text = text
        self.found = list(words.MENTION.finditer(text))
        self.frames = list(words.FRAME.finditer(text))
        overlaps = lambda a, b: a.start() < b.end() and b.start() < a.end()
        wholes = [
            m
            for m in list(words.FULL.finditer(text)) + list(words.NONE.finditer(text))
            if not any(overlaps(m, x) for x in self.found)
        ]
        self.wholes = [
            m
            for m in wholes
            if m.re is not words.NONE or not any(x is not m and x.re is words.FULL and overlaps(x, m) for x in wholes)
        ]

    # ---------------- ② 학점 말마다 상태 ----------------
    def _read_mention(self, k):
        found = self.found
        area, credits = _amount(found[k])
        one = _Mention(
            match=found[k],
            area=area,
            credits=credits,
            start=found[k].start(),
            end=found[k].end(),
            previous_end=found[k - 1].end() if k else 0,
            next=found[k + 1] if k + 1 < len(found) else None,
        )
        self._multiply(one)
        self._join_areas(one)
        self._find_predicate(one)
        status = self._status(one)
        status = self._adjust_status(one, status)
        head = self._head(one, status)
        self.heads.append(head)
        self.items.append(self._item(one, status, head))
        self._eat(one.start, one.end)
        self._note_correction(one)
        if one.own_frame:
            self._eat_match(one.own_frame)

    def _multiply(self, one):
        """'교양 30/34', '3학점짜리 두 개', '두 학기 동안 18학점씩'."""
        text = self.text
        of_total = re.match(r'\s*/\s*(\d{2,3})(?:\s*학점)?(?![\d.])', text[one.end :])  # '교양 30/34', '90/130'
        if of_total and Decimal(of_total[1]) == self.need.get(area_of(one.area)):
            self._eat(one.end, one.end + of_total.end())
            one.end += of_total.end()
        many = words.MANY.match(text, one.end)
        if many:
            one.credits *= TERM_COUNT.get(many['many']) or int(many['many'])
            self._eat(one.end, many.end())
            one.end = many.end()
            one.area = one.area or many['area']
        elif re.match(r'\s*씩', text[one.end :]) or re.search(EACH_TERM_BEFORE, text[: one.start]):
            self._multiply_by_terms(one)

    def _multiply_by_terms(self, one):
        """'두 학기 동안 18학점씩', '이번 학기랑 다음 학기에 18학점씩' — 학기 수를 모르면 읽지 못한 것."""
        text, before = self.text, self.text[: one.start]
        both_terms = re.search(r'이번\s*학기\S{0,2}\s*(?:,|와|과|랑|하고)?\s*(?:다음|담)\s*학기', before)
        terms = self.out.get('학기 수') or (2 if both_terms else None)
        said_after = re.search(COUNT + r'\s*(?:개\s*)?학기', text[one.end :])
        terms = terms or said_after and (TERM_COUNT.get(said_after[1]) or int(said_after[1]))
        each = re.search(EACH_TERM_BEFORE, before)
        if each:
            self._eat(each.start(), one.start)
        if not terms:
            self.out['읽음'] = False
            return
        one.per_term = True
        one.credits *= terms
        tail = re.match(r'\s*(?:씩)?\s*(?:' + COUNT + r'\s*(?:개\s*)?학기(?:동안|를|만|간)?)?', text[one.end :])
        self._eat(one.end, one.end + tail.end())
        one.end += tail.end()
        self.out['학기 수'] = None
        this_term = re.search(r'이번\s*학기\S{0,2}\s*(?=(?:다음|담)\s*학기)', before)
        if this_term:
            self._eat_match(this_term)

    def _join_areas(self, one):
        """앞에 나란히 적은 구분('교양이랑 전공 합쳐서 90학점')과 묶음 이름('전공은 전필 15 전선 45')."""
        between = self.text[one.previous_end : one.start]
        if one.area:
            one.beside = re.search(
                r'(' + AREA + r'(?:\s*' + AND + r'?\s*' + AREA + r')*)\s*(?:' + AND + r'|둘)?\s*$', between
            )
        beside_at = one.previous_end + (one.beside.start() if one.beside else 0)
        if one.beside and re.search(words.SUM_WORD + r'|총|모두|전부|다', re.sub(AREA, '', one.match[0])):
            joined = _together([area_of(a) for a in words.AREAS.findall(one.beside[1])] + [area_of(one.area)])
            self._eat(beside_at, one.start)
            one.start = beside_at
            self.out['합쳐 말함'] = True
            if joined == '':
                self.out['읽음'] = False
            one.area = joined or None
        self._drop_group_name(one, between, beside_at)
        if not one.area:
            one.area = self._area_of_rule_before(one)

    def _drop_group_name(self, one, between, beside_at):
        """'전공은 전필 15 전선 45'의 '전공은' — 뒤 구분을 묶는 이름일 뿐이므로 읽은 것으로 친다."""
        group = None
        if one.area and not one.beside:
            group = re.search(r'(전공|교양)\s*(?:은|는|이|가|에서|에서는|쪽은)?\s*$', between)
        elif one.beside and not self.out.get('합쳐 말함'):
            group = re.search(r'^(전공|교양)\s*(?:은|는|이|가)?\s*$', one.beside[0])
        if group and area_of(group[1]) in ('전공', '교양') and words.INSIDE.get(area_of(one.area)) == area_of(group[1]):
            self._eat(beside_at if one.beside else one.previous_end + group.start(), one.start)

    def _area_of_rule_before(self, one):
        """'교양 34 중에 지금 30' — 바로 앞에서 말한 기준의 구분."""
        for x in self.items[-1:]:
            if x['상태'] == RULE and re.fullmatch(
                r'\s*(?:중에?서?|가운데)\s*(?:(?:이미|벌써|지금|현재|지금까지)\s*)?',
                self.text[x['끝'] : one.start],
            ):
                return x['구분']
        return None

    def _find_predicate(self, one):
        """이 학점의 풀이말과 때를 찾는다. 다음 학점 말이나 '다 채웠다'는 말의 것은 가져오지 않는다."""
        text, start, end = self.text, one.start, one.end
        one.sentence_end, one.mark = self._sentence(end)
        cut = words.CUT.search(text, end, one.sentence_end)
        one.limit = cut.start() if cut else one.sentence_end
        predicate = words.PREDICATE.search(text, end, one.sentence_end)
        predicate = predicate if predicate and predicate.start() < one.limit else None
        one.frame = next((x for x in self.frames if x.start() >= end and x.start() < one.limit), None)
        since = max([_sentence_start(text, start)] + [y.end() for y in self.predicates if y.end() <= start])
        one.own_frame = next((x for x in reversed(self.frames) if x.end() <= start and x.start() >= since), None)
        if one.frame and (predicate is None or one.frame.start() < predicate.start()):
            if predicate is None or any(one.frame.end() <= x.start() < predicate.start() for x in self.found):
                predicate = None  # 다음 말의 때('교양 30학점 전공 60학점, 이번 학기에 전공 9학점 듣고 있는데')
            else:
                one.own_frame = one.frame  # '전공 9학점 이번 학기에 듣고 있는데'
        # '전공 60 교양 끝' — 뒤의 '다 채웠다'는 말은 이 학점의 풀이말이 아님
        stop = min([x.start() for x in self.wholes if x.start() >= end], default=None)
        if stop is not None and not (one.next and one.next.start() < stop):
            one.limit = min(one.limit, stop)
            predicate = predicate if predicate and predicate.start() < stop else None
            one.frame = one.frame if one.frame and one.frame.start() < stop else None
        one.predicate = predicate
        behind = None if one.area or one.beside else words.AREA_BACK.match(text[end : one.sentence_end])
        if behind and not (one.next and end + behind.start(1) >= one.next.start()):
            one.area_behind = behind
            one.area = behind[1]
            self._eat(end, end + behind.end())

    def _status(self, one):
        """이 학점의 상태. 앞에서부터 맞는 규칙 하나를 쓴다."""
        tail = self.text[one.end : one.sentence_end]
        for rule in self._STATUS_RULES:
            status = rule(self, one, tail)
            if status:
                return status
        return self._status_without_predicate(one, tail)

    def _spread_over_terms(self, one, tail):
        """'40학점을 두 학기에 나눠 들으면' — 들은 학점이 아니라 물은 학점."""
        if re.match(
            r'\s*(?:을|를|은|는|만)?\s*' + COUNT + r'\s*(?:개\s*)?학기\s*(?:에|로|으로)\s*(?:걸쳐|나눠|나누|나뉘)',
            self.raw[one.end :],
        ):
            return ASK

    def _area_named_behind(self, one, tail):
        """'이번에 9학점은 전공이고'."""
        if one.area_behind:
            one.flags['맨말'] = one.when is None
            return one.status_by_time

    def _part_or_rule(self, one, tail):
        """'이번 학기 18학점 가운데 전공 12야'의 18은 듣는 학점, '교양 34 중에 30'·'졸업학점 130'은 기준."""
        among = self._among(tail)
        following = one.next
        if (
            among
            and following
            and following.start() - one.end - among.end() <= 12
            and one.credits != self.need.get(area_of(one.area))
            and _amount(following)[1] < one.credits
        ):
            return one.status_by_time if one.status_by_time in (NOW, SET) else PAST
        if (
            among
            or re.search(r'졸업\s*(?:이수\s*|소요\s*)?학점\S{0,1}\s*$', self.text[: one.start])
            and not one.area
            and one.credits == self.need.get(None)
        ):
            return RULE

    @staticmethod
    def _among(tail):
        return re.match(r'\s*(?:중에?서?|가운데)(?![가-힣])\s*', tail)

    def _topped_up(self, one, tail):
        """'지금 듣는 18학점까지 합치면'."""
        taken_now = words.TAKEN_NOW.search(self.text[: one.start])
        if words.TOPPED.match(tail) and (one.when in COMING or taken_now):
            if taken_now:
                self._eat_match(taken_now)
            return SET if one.when in ('next', 'season') else NOW

    def _asked_enough(self, one, tail):
        """'전공 78학점이면 다 채워지나?'의 앞부분처럼 충분한지를 물은 말."""
        if '?' in one.mark and re.fullmatch(
            r'\s*(?:이|가|은|을|를)?\s*(?:다\s*)?(?:채워지|채워져|채워질|넘|되|돼|될|가능)\S{0,6}(?:\s\S{1,4})?\s*',
            tail,
        ):
            one.flags['충분한지'] = True
            return ASK

    def _if_so(self, one, tail):
        """'전공 60이면 졸업까지 …', '교양 34면 돼?'."""
        if_so = words.IF_SO.match(tail)
        if not if_so:
            return None
        becomes = '되면' in if_so[0]
        enough = bool(re.match(r'\s*(?:되|돼|충분|끝)', tail[if_so.end() :])) and not becomes
        self._eat(one.end, one.end + if_so.end())
        if enough:
            one.flags['충분한지'] = True
        one.flags['이면'] = True
        if enough:
            return ASK if _asked_after(self.text, one.end + if_so.end() + 1) else RULE
        if one.when in COMING:
            one.flags.pop('이면')
            return AFTER if becomes else NOW if one.when == 'now' else SET
        return PAST

    def _asked_what(self, one, tail):
        """'교양 34학점은 뭘 들어야 해?'."""
        if (
            '?' in one.mark
            and re.match(
                r'\s*(?:은|는|이|가|을|를)\s+(?:\S+\s+){0,2}?(?:뭐|뭘|무엇|무슨|어떤|어떻|어떡|왜|어디|언제|어느)', tail
            )
            and not (one.predicate and one.predicate.lastgroup in ('past', 'now', 'set'))
        ):
            return ASK

    def _asked_right(self, one, tail):
        """'전공 78학점이 맞아?', '전공 78?' — 때나 '추가로'가 붙었으면 그만큼 들을 때의 가정."""
        is_so = self._is_so(tail)
        if (
            re.match(r'\s*(?:이|가)?\s*(?:맞(?!을\s*(?:걸|껄|거|듯|텐)|음|는\s*듯)|아니)', tail)
            or not tail.strip()
            and '?' in one.mark
            or is_so
            and _asked_after(self.text, one.end + is_so.end())
            and '?' in one.mark
            and not re.match(r'\s*(?:인데|이고|이며)', tail)
        ):
            added = re.search(r'(?:추가로|거기에|여기에|또)\s*$', self.text[: one.start])
            return IF if one.own_frame and one.when in COMING or added else ASK

    def _more_only(self, one, tail):
        """'전공 9학점 더' 하고 끝난 말."""
        if re.fullmatch(r'\s*(?:을|를|만)?\s*더\S{0,1}\s*', tail):
            self._eat(one.end, one.sentence_end)
            return IF

    def _just_so(self, one, tail):
        """'전공 60이야', '전공 60 됐어'."""
        is_so = self._is_so(tail)
        if is_so:
            self._eat(one.end, one.end + is_so.end())
            one.flags['맨말'] = one.when is None
            return one.status_by_time

    @staticmethod
    def _is_so(tail):
        return words.IS_SO.match(tail) or words.BECAME.match(tail)

    def _status_of_next(self, one, tail):
        """'교양 30 전공 60 들었어'의 30 — 풀이말이 바로 뒤 학점의 것이면 그 상태를 함께 쓴다."""
        following = one.next
        if (
            not following
            or following.start() >= one.limit
            or one.predicate
            and one.predicate.start() < following.start()
            or one.frame
            and one.frame.start() < following.start()
        ):
            return None
        gap = self.text[one.end : following.start()]
        is_rule = one.credits == self.need.get(area_of(one.area)) and re.fullmatch(
            r'\s*(?:까지|까진|까지는|에서)\s*', gap
        )
        if words.BARE.fullmatch(words.HEADER.sub('', gap)) and not is_rule:
            return NEXT_WORD

    def _status_by_predicate(self, one, tail):
        """풀이말의 종류(words.PREDICATE의 묶음 이름)마다 정한다. 다음 학점 뒤의 풀이말은 이 학점의 것이 아니다."""
        predicate = one.predicate
        if not predicate or one.next and predicate.start() >= one.next.start():
            return None
        text = self.text
        kind = predicate.lastgroup
        more = '더' in text[one.end : predicate.end()]
        if (
            kind in ('rule', 'short')
            and '면' in predicate[0]
            and re.search(r'졸업(?!이|인|임)', predicate[0])
            and (one.when in COMING or more or one.per_term)
        ):  # '전공 9학점 더 들으면 졸업까지 …'
            kind = 'if'
            predicate = re.compile(r'(?:만\s*)?(?:더\s*)?[가-힣]+면').match(text, predicate.start())
            one.predicate = predicate
        self.predicates.append(predicate)
        self._eat_match(predicate)
        word = re.sub(r'\s', '', predicate[0])
        if (
            kind == 'past'
            and word in ('듣고', '들어', '들어요')
            and re.search(r'(?:이번|요번)에\s*(?:총\s*)?$', text[one.previous_end : one.start])
        ):
            kind = 'now'  # '이번에 18학점 듣고 전공은 12야'
        decide = {
            'past': self._taken,
            'now': self._taking,
            'set': self._planned,
            'if': self._supposed,
            'short': self._short,
            'rule': self._required,
            'minus': self._taken_away,
        }.get(kind)
        if decide:
            return decide(one, word, more)
        one.flags['안 들음'] = True  # '교양 6학점 못 들었어'
        return PART

    def _taken(self, one, word, more):
        when = one.when
        plus = bool(words.MORE.search(self.text[max(one.start - 5, 0) : one.predicate.start()]))
        if when == 'now' and one.own_frame[0].startswith('올해'):
            status = PAST  # '작년까지 80학점 들었고 올해 30학점 들었어요' — 올해 이미 들은 것
            plus = True
        elif when in (None, 'today', 'had') or plus and when != 'now' and when != 'next':
            status = PAST
        else:
            status = NOW if when == 'now' else PART
        if plus and status == PAST:
            one.flags['더함'] = True
        return status

    def _taking(self, one, word, more):
        if one.when in ('next', 'season'):
            return SET
        before = one.when == 'had' and one.own_frame[0].startswith(('작년', '재작년', '지난'))
        return PAST if before else NOW

    def _planned(self, one, word, more):
        if '추가' in word:
            one.flags['보탬'] = True
        return NOW if one.when == 'now' and '추가' in word else SET

    def _supposed(self, one, word, more):
        if ('채우' in word or '채운' in word) and not more:
            return GOAL
        return NOW if one.when == 'now' and not more else IF

    def _short(self, one, word, more):
        """'전공 18학점 남았어'. '3학점만 더 들으면 돼?'처럼 물으면 물은 학점."""
        text, end = self.text, one.predicate.end()
        only = bool(re.search(r'만(?![가-힣])', text[one.end : end])) or text[one.end : end].lstrip().startswith('만')
        if re.search(r'만(?![가-힣])|뿐|밖에', text[one.start : end]) and not re.match(
            AREA + r'\s*(?:은|는)(?![가-힣])', text[one.start : one.end]
        ):
            one.flags['만'] = True
        asked = _asked_after(text, end)
        if '면' in word and asked:
            status = ASK if only else IF
        else:
            status = ASK if asked and '?' in one.mark else SHORT
        if word.startswith('덜들'):
            one.flags['덜'] = True
        elif status == ASK and not one.area:
            one.flags['남은지'] = 2 if '졸업' in word or '졸업' in text[: one.start] else 1
        return status

    def _required(self, one, word, more):
        if '면' in word:
            one.flags['충분한지'] = True
        return ASK if _asked_after(self.text, one.predicate.end()) else RULE

    def _taken_away(self, one, word, more):
        """'교양 6학점 빼고 다 채웠어'는 6학점 모자람, '전공 3학점 빼면?'은 들은 학점에서 뺌."""
        predicate = one.predicate
        rest_done = predicate[0].endswith('고') and words.BUT_ALL.match(self.text, predicate.end())
        if rest_done:
            one.flags['만'] = True
            self._eat_match(rest_done)
            return SHORT
        one.credits = -one.credits
        one.flags.update({'더함': True, '뺌': True})
        return PAST

    def _status_without_predicate(self, one, tail):
        """'교양 30 전공 60, 졸업까지 몇 학점?' — 모르는 말이 이어지면 읽지 못한 것('교양 50학점까지 졸업학점으로 인정되지?')."""
        text, following = self.text, one.next
        gap = text[one.end : min([one.limit] + ([following.start()] if following else []))]
        if one.frame and one.frame.start() >= one.end:
            gap = gap[: max(0, one.frame.start() - one.end)]
        named = re.search(AREA + r'\s*(?:으로|로)?\s*$', gap)
        if following and named and area_of(named[1]) == area_of(_amount(following)[0]):
            gap = gap[: named.start()]  # '교양 34 자유선택으로 졸업잔여 15야'
        if re.match(r'\s*(?:짜리|씩)', gap) or self._says_rule(one, tail, gap):
            status = RULE
        elif not words.BARE.fullmatch(gap):
            status = UNK
        else:
            status = one.status_by_time
        one.flags['맨말'] = one.when is None and status == one.status_by_time
        return status

    def _says_rule(self, one, tail, gap):
        """기준과 같은 수를 '전공 78은 …', '교양 34 전공 78 따로 채워야 해?'처럼 말했나."""
        if one.credits != self.need.get(area_of(one.area)):
            return False
        return bool(
            re.fullmatch(r'\s*(?:은|는|까지|까진|까지는|에서)\s*', gap)
            or '?' in one.mark
            and re.search(r'채워야|들어야|이수해야|따로|별개|별도|각각', tail)
            and not re.search(words.PAST_VERB, self.text[: one.sentence_end])
        )

    _STATUS_RULES = (
        _spread_over_terms,
        _area_named_behind,
        _part_or_rule,
        _topped_up,
        _asked_enough,
        _if_so,
        _asked_what,
        _asked_right,
        _more_only,
        _just_so,
        _status_of_next,
        _status_by_predicate,
    )

    def _adjust_status(self, one, status):
        """상태를 정한 뒤, 바로 앞의 말과 바로 뒤의 '도'·'까지'를 보고 고친다."""
        tail = self.text[one.end : one.sentence_end]
        if status == PAST and not one.area and one.credits < 30 and not one.match['of']:
            # '교직 3학점도 들었어'·'이산수학 3학점 들었는데' — 무엇의 학점인지 모르는 말이 바로 앞에 있으면 총학점으로 읽지 않음
            word = re.search(r'([가-힣A-Za-z]{2,})\s*$', self._unread(one.previous_end, one.start))
            if word and not words.LEAD.search(word[1]):
                status = UNK
        if status == PAST and re.match(r'\s*(?:도(?![가-힣])|(?:을|를)?\s*또\s)', tail):
            one.flags['도'] = True
        need = self.need.get(area_of(one.area))
        if status == IF and re.match(r'\s*까지', tail) and need and one.credits > need / 2:
            status = GOAL  # '전공 70학점까지 들으면'
        return status

    def _head(self, one, status):
        """앞에 붙어 상태를 정하는 말 → (종류, 때 또는 상태) 또는 None.
        '이번 학기 끝나면 108학점이야'(그때의 합계), '남은 게 전공 18 교양 4인데'(모자란 학점). 나란히 이어 말한 학점에도 함께 쓴다."""
        text, before, since = self.text, self.text[: one.start], one.previous_end
        kind = one.predicate.lastgroup if one.predicate and status != NEXT_WORD else None
        after_now = words.AFTER_NOW.search(before)
        after_next = words.AFTER_NEXT.search(before)
        left = words.LEFT_HEAD.search(before)
        if (
            after_now
            and one.predicate
            and one.predicate.lastgroup == 'past'
            and re.search(r'까지\s*$', after_now[0])
            and not re.search(r'듣|신청|수강', after_now[0])
        ):
            after_now = None  # '이번 학기까지 교양 30 전공 60 들었는데'
        if after_now and after_now.start() >= since and not words.TAKEN_NOW.search(before):
            self._eat(after_now.start(), one.start)
            return ('뒤', 'now')
        if after_next and after_next.start() >= since:
            self._eat(after_next.start(), one.start)
            return ('뒤', 'next')
        if left and left.start() >= since and kind not in ('past', 'if', 'now', 'set'):
            self._eat(left.start(), one.start)
            return ('남음', None)
        if self.heads and words.BARE.fullmatch(text[since : one.start]):
            return self.heads[-1]
        if kind in ('past', 'if'):
            return None
        return self._taking_head(one, before)

    def _taking_head(self, one, before):
        """'지금 듣는 게 교양 3 전공 9거든', '들을 게 전공 12'."""
        text, since = self.text, one.previous_end
        for status, pattern in ((NOW, words.NOW_HEAD), (SET, words.SET_HEAD)):
            head = pattern.search(before)
            if (
                not head
                or head.start() < since
                or _asked_after(text, one.end)
                or re.search(r'까지\s*$', text[since : head.start()])
            ):
                continue
            repeats_rule = (
                status == SET
                and one.credits == self.need.get(area_of(one.area))
                and (
                    one.credits >= 30
                    or re.search(
                        r'졸업|원래|기준|이래|래요|라던데|라고',
                        text[_sentence_start(text, one.start) : one.sentence_end],
                    )
                )
            )  # '이수할 학점은 전공 78 교양 34이래'는 기준을 되풀이한 말
            self._eat(head.start(), one.start)
            return ('기준' if repeats_rule else '듣는 것', status)
        return None

    def _item(self, one, status, head):
        """'학점' 목록에 넣을 칸."""
        match = one.match
        item = {
            '글자': self.said[one.start : one.end].strip(),
            '구분': area_of(one.area),
            '학점': one.credits,
            '상태': status,
            '때': one.when,
            '자리': one.start,
            '끝': one.end,
            **one.flags,
        }
        if self._among(self.text[one.end : one.sentence_end]):
            item['전체'] = True
        if (
            not one.area
            and (status in (PAST, AFTER, SHORT, NEXT_WORD) or head and head[0] == '뒤')
            and not match['of']
            and not re.search(
                r'총|전체|합|모두|전부|까지|통틀|이수\s*학점|취득\s*학점',
                match[0] + self.text[max(one.previous_end, one.start - 6) : one.start],
            )
        ):  # 숫자만 말했으면 1, '60학점'처럼 말했으면 2
            item['구분 모름'] = 1 if match['bare'] or match['cop'] or match['fix'] else 2
        if head:
            item['앞말'] = head
        return item

    def _note_correction(self, one):
        """'전공 70 아니고 75야' — 고치기 전에 말한 수도 적어 둔다."""
        said_end = one.start + len(one.match[0])
        for at, wrong in self.corrected:
            if at <= said_end and one.start - at <= 12:
                self.items[-1]['고치기 전'] = wrong
                return

    # ---------------- ③ 나란히 말한 학점 ----------------
    def _share_next_status(self):
        """'교양 30 전공 60 들었어'의 30도 들은 학점."""
        for x, y in reversed(list(zip(self.items, self.items[1:]))):
            if x['상태'] != NEXT_WORD:
                continue
            x['상태'] = PAST if y['상태'] in (SUM, AFTER) or y.get('전체') else y['상태']
            for key in ('충분한지', '더함', '이면', '뺌', '맨말'):
                if y.get(key):
                    x[key] = y[key]
        for x in self.items:
            if x['상태'] == NEXT_WORD:
                x['상태'] = PAST

    def _apply_heads(self):
        """앞에 붙은 말('남은 게', '듣는 게', '이번 학기 끝나면')이 정한 상태로 바꾼다."""
        need = self.need
        for x in self.items:
            kind, value = x.pop('앞말', None) or (None, None)
            added = x.get('더함')
            if kind == '남음' and x['상태'] in (PAST, NOW):
                x['상태'] = SHORT
            elif kind == '기준':
                x['상태'] = RULE if x['학점'] == need.get(x['구분']) else UNK
            elif kind == '듣는 것' and x['상태'] in (PAST, NOW, SET, UNK) and not added:
                x['상태'] = value
                x['때'] = 'now' if value == NOW else 'next'
            elif kind == '뒤' and x['상태'] in (PAST, NOW, SET, IF, SHORT) and not added and not x.get('보탬'):
                if x['상태'] == SHORT and need.get(x['구분']) is not None:
                    x['학점'] = need[x['구분']] - x['학점']
                x['상태'] = AFTER
                x['때'] = value

    def _name_term_load(self):
        """'이번에 6학점 듣는데 다 전공이야', '이번 학기 18학점 듣는데 전공 12고 나머지는 교양이야'."""
        text = self.text
        for pattern, key in ((words.ALL_OF, '구분'), (words.REST_OF, '나머지 구분')):
            for m in pattern.finditer(text):
                if any(self.mask[i] for i in range(m.start(), m.end()) if text[i] != ' ') or _asked_after(
                    text, m.end()
                ):
                    continue
                near = [x for x in self.items if x['끝'] <= m.start()]
                load = next((x for x in reversed(near) if x['구분'] is None and x['상태'] in (NOW, SET)), None)
                if load is None or (near[-1] is load) != (key == '구분'):
                    continue
                load[key] = area_of(m[1])
                load.pop('구분 모름', None)
                self._eat_match(m)

    def _mark_running_sums(self):
        """'이번 학기에 9학점 듣는데 이것까지 하면 총 100학점이야' — 앞에서 말한 듣는·들을 학점까지 더한 합."""
        text, items = self.text, self.items
        for i, x in enumerate(items):
            before = [y for y in items[:i] if y['상태'] in (NOW, SET, IF)]
            if (
                x['상태'] not in (PAST, NOW, SET, UNK, AFTER)
                or not before
                or items[i - 1] not in before
                or not words.SUM_BEFORE.search(text[items[i - 1]['끝'] : x['자리']])
            ):
                continue
            end, mark = self._sentence(x['끝'])
            tail = text[x['끝'] : end]
            if words.IS_SO.match(tail) or re.match(r'\s*(?:이|가)?\s*(?:되|돼|된|됐|됨)', tail):
                asked = re.match(r'\s*(?:이|가)?\s*(?:되|돼|될)\S{0,3}\s*(?:\?|$)', tail + mark)
                x['상태'] = ASK if asked else SUM

    # ---------------- ④ 구분을 통째로 말한 것 ----------------
    def _read_whole_areas(self):
        """'교양은 다 들었고', '자유선택은 없어'."""
        text = self.text
        for m in self.wholes:
            none = m.re is words.NONE
            names = [area_of(m[1])] if none else [area_of(a) for a in words.AREAS.findall(m[0])]
            if (
                not none
                and m['if']
                and len(set(names)) > 1
                and re.search(r'(?:으로|로)(?:만)?\s*(?:(?:다|모두|전부)\s*)*(?:채우|끝내|들으|이수하)', m[0])
            ):  # '자유선택을 전공으로 다 채우면' — 무엇을 채운다는 말인지 정할 수 없음
                self.out['읽음'] = False
                self._eat_match(m)
                continue
            if not none and (
                m['near'] or re.match(r'\s*(?:야|해야|하려|려|기|지\s*(?:못|않))', text[m.end() :])
            ):  # '거의 다 채웠어', '다 채워야'
                self.out['읽음'] = False
            supposed = not none and m['if']
            if self._asked_whole(m) and not supposed:
                status = ASK
            else:
                status = GOAL if supposed else PAST
            for area in dict.fromkeys(names):
                self.items.append(
                    {
                        '글자': m[0].strip(),
                        '구분': area,
                        '학점': Decimal(0) if none else None,
                        '상태': status,
                        '때': None,
                        '자리': m.start(),
                        '끝': m.end(),
                    }
                )
            self._eat_match(m)
            ending = re.match(r'[가-힣]{1,5}(?:\s*(?:상태|거|것)[가-힣]{0,3})?', text[m.end() :])
            if ending:
                self._eat(m.end(), m.end() + ending.end())

    def _asked_whole(self, m):
        """'교양은 다 채운 거지?', '다 채운 줄 알았는데'."""
        end, mark = self._sentence(m.end())
        tail = self.text[m.end() : end]
        return bool(
            _asked_after(self.text, m.end())
            and ('?' in mark or not re.search(r'(?:지|죠|지요)\s*$', tail))
            or re.match(r'\s*(?:는|은)?\s*(?:거|건|것)?\s*(?:인\s*)?줄\s*(?:만\s*)?알', tail)
        )

    def _read_that(self):
        """'그거 다 들으면 졸업까지 몇 학점 남아?' — 앞에서 말한 학점을 가리킴."""
        for m in words.THAT.finditer(self.text):
            read_already = any(x['자리'] < m.end() and m.start() < x['끝'] for x in self.items)
            if not read_already and not all(self.mask[m.start() : m.end()]):
                self.out['앞의 것'] = True
                self._eat_match(m)

    # ---------------- ⑤ 묻는 말 ----------------
    def _read_question(self):
        """'졸업·몇·얼마·뭐·남은 학점'부터 문장 끝(또는 다음 학점 말)까지. 바로 앞의 구분 이름·때도 함께. 마지막 묻는 말의 자리를 돌려준다."""
        text = self.text
        at, asked_at = 0, len(text)
        while head := words.ASK_HEAD.search(text, at):
            start = head.start()
            if self.mask[start]:
                at = max(head.end(), start + 1)
                continue
            end = min([self._sentence(start)[0]] + [x['자리'] for x in self.items if x['자리'] > start])
            before = re.search(
                r'(?:'
                + AREA
                + r'(?:\s*'
                + AND
                + r'?\s*'
                + AREA
                + r')*\s*'
                + PARTICLE
                + r'|(?:이번|요번|다음|담|막|마지막)\s*학기\S{0,2})\s*$',
                text[:start],
            )
            if before and not any(self.mask[i] and text[i] != ' ' for i in range(before.start(), start)):
                start = before.start()
            self.out['묻는 말'] += ' ' + text[start:end]
            asked_at = start
            self._eat(start, end)
            at = max(end, head.end())
        self._read_short_questions()
        return asked_at

    def _read_short_questions(self):
        """'그럼 교양은?', '전공은 다 채워?'."""
        for m in re.finditer(
            AREA
            + r'(?:\s*'
            + AND
            + r'?\s*'
            + AREA
            + r')*\s*(?:은|는|이|가|도)?\s*(?:요?|(?:이제\s*|그럼\s*)?(?:다\s*)?(?:채워|채우|채운|끝|충족|되|돼|될|충분|남)\S{0,6}(?:\s*(?:거|건|수\s*있)\S{0,4})?)\s*(?=\?)',
            self.text,
        ):
            if not any(self.mask[m.start() : m.end()]):
                self.out['묻는 말'] += ' ' + m[0]
                self._eat_match(m)

    def _read_rest(self):
        """'나머지는 다 했어', '130까지 얼마 남았어?'."""
        text, out = self.text, self.out
        for frame in self.frames:
            if frame.lastgroup in ('today', 'had'):
                self._eat_match(frame)
        done = words.ELSE_DONE.search(text)
        if done and not _asked_after(text, done.end()):
            out['나머지 다 함'] = True
            ending = re.match(r'[가-힣]{0,4}', text[done.end() :])
            self._eat(done.start(), done.end() + ending.end())
        total = re.search(
            r'(?<![\d.])%s\s*(?:학점)?\s*(?:까지|에서|중에?서?|(?:되|채우|맞추|찍으)려면)' % self.need.get(None), text
        )
        if total and not any(x['자리'] <= total.start() < x['끝'] for x in self.items):
            out['졸업 기준'] = True
            self._eat_match(total)

    def _split_people(self, asked_at):
        """'나 교양 20 전공 33 들었는데 친구는 교양 30 전공 50 들었대. 난 몇 학점 남았어?' — 남의 학점을 가른다."""
        mine = [m.start() for m in words.ME.finditer(self.text)]
        others = [m.start() for m in words.OTHER_SUBJECT.finditer(self.text)]

        def of_other(at):
            return max((a for a in others if a <= at), default=-1) > max((a for a in mine if a <= at), default=-1)

        if mine and others and len({of_other(x['자리']) for x in self.items}) == 2:
            self.out['나눔'] = True
            self.out['남을 물음'] = of_other(asked_at)
            for x in self.items:
                if of_other(x['자리']):
                    x['남의 말'] = True

    def _check_all_read(self):
        """상태를 모르는 학점이나 읽지 못한 구분·숫자가 남았으면 이 질문은 읽지 못한 것."""
        left = words.SPLIT.sub(' ', self.out['남은 말'])
        unsure = any(
            x['상태'] in (PART, UNK) or x['상태'] == RULE and x['학점'] != self.need.get(x['구분']) for x in self.items
        )
        if unsure or words.LEFTOVER.search(left) or words.AREAS.search(left) or words.LOOSE_NUMBER.search(left):
            self.out['읽음'] = False

    def _read_number_only(self):
        """'아니 12야' — 숫자 하나만 말한 질문. 무엇의 학점인지는 앞 대화에서 정한다."""
        one = words.NUMBER_ONLY.fullmatch(self.raw)
        if one and not self.items:
            self.items.append(
                {
                    '글자': one['n'],
                    '구분': None,
                    '학점': Decimal(one['n']),
                    '상태': PAST,
                    '때': None,
                    '자리': one.start('n'),
                    '끝': one.end('n'),
                    '맨말': True,
                    '외톨이': 1,
                }
            )
        elif one and len(self.items) == 1 and self.items[0]['구분'] is None:
            self.items[0]['외톨이'] = 2
