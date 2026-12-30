"""앞 질문의 셈에서 숫자나 물은 것만 바꿔 이어 묻는 말을 온전한 한 문장으로 만든다. 모델 없음.

'18학점 더 들으면 졸업까지 몇 학점 남아?' 다음의 '그럼 21학점 들으면?', '졸업까지 몇 학점 남았어?' 다음의 '12학점 더 들으면?',
'두 학기에 나눠 들으면 몇 학점씩?' 다음의 '세 학기면?' 같은 말이다. 학생의 질문들을 차례로 읽어 '가정 + 물은 말'을 고쳐 가고,
combined_sums가 그 문장으로 값을 계산한다. 읽지 못한 말이 끼면 만들지 않는다."""

import re
from typing import NamedTuple

from . import combined_sums
from ..understanding import said_credits

# ── 이어 묻는 말의 꼴 ──

_LEAD = r'\s*(?:(?:아니면|아니|아|응|네|음|오|근데|그럼|그러면|그렇게(?:\s*(?:하면|되면|들으면|이수하면))?|그리고|만약에?|혹시|그래서|그래도|또)\s*,?\s*)*'
_END = r'\s*(?:은요|는요|요|여|욤|어때\S{0,2}|어떨까\S?|어떻게\s*(?:돼|되|될)\S{0,3})?[\s?？!.~…]*'
_IF = r'(?:들으면|들어도|듣는다면|들었을\s*(?:때|경우)|이수하면|이수한다면|채우면|채운다면|따면|딴다면|신청하면|신청한다면|수강하면|수강한다면|추가하면|취득하면|하면|한다면|이면|이라면|면)'
_WHERE = r'(?:(?:(?:이번|요번)\s*학기\S{0,2}|(?:지금|이번에|현재)\s*(?:듣는|수강\s*중인|듣고\s*있는)\s*(?:거|것|과목)\S{0,2})\s*(?:(?:다|모두|전부|무사히)\s*)*(?:끝나|끝내|마치|통과하|듣|이수하)(?:고(?:\s*나서)?|면)|여기서|거기서|거기에|여기에|지금부터|앞으로|(?:다음|담|이번|요번)\s*학기\S{0,2}|막\s*학기\S{0,2}|(?:여름|겨울)?\s*(?:계절\s*학기|계절|방학)\S{0,2})'
# '그럼 (다음 학기에) (전공) 21학점 들으면 (몇 학점 남아)?'
_CLAUSE = re.compile(
    r'(?P<lead>%s)(?P<where>(?:%s\s*)*)(?P<area>%s\s*(?:학점\s*)?(?:으로|만|을|를|은|는|이)?\s*)?(?P<n>\d{1,2}|한|두|세|네|다섯|여섯)\s*(?P<unit>학점|과목|개)?\s*(?P<josa>짜리|을|를|정도|쯤|만|치)?\s*(?:더\s*)?(?:%s(?:은|는|요)?|(?P<bare>은|는))?(?P<rest>.*)'
    % (_LEAD, _WHERE, combined_sums._WORD, _IF),
    re.S,
)
# '한 학기에 몇 학점씩 들어야 해'
_PER = r'(?:(?:(?:한|매|각)\s*)?학기\s*(?:에|당|마다)?\s*(?:평균\s*|최소\s*|대략\s*)?(?:몇\s*학점|얼마)|(?:평균\s*|대략\s*)?(?:몇\s*학점|얼마)(?=\s*씩))\s*(?:씩|정도|쯤|나|을)?\s*(?:(?:들어야|이수해야|들으면|이수하면|하면|듣는|채워야|해야)\s*)?(?:(?:하|해|되|돼|될|된)[가-힣]{0,3}|거야|거예요|건가요?|이야|이에요|예요|이지|이죠|일까요?)?'
# '세 학기면?', '남은 거 두 학기에 나눠 들으면?'
_TERM_ONLY = re.compile(
    r'%s(?:(?:그거|그걸|그것|이거|이걸|그\s*학점|(?:남은|나머지|부족한|모자란)\s*(?:거|것|건|걸|학점)?)[을를은는]?\s*)?(?P<n>[1-8]|한|두|세|네|다섯|여섯)\s*(?:개\s*)?학기(?!\s*(?:에|당|마다)?\s*(?:평균\s*|최소\s*|대략\s*)?(?:몇|얼마))\s*(?:에|으로|로|동안|안에|만에|간)?\s*(?:걸쳐\S*\s*)?(?:(?:다|모두|전부)\s*)?(?:나눠서?\s*(?:들으면|이수하면|하면)?|나누면|들으면|(?:들으|이수하|채우|끝내|졸업하|마치)려면|이면|면|은|는)?\s*(?:,?\s*%s)?%s'
    % (_LEAD, _PER, _END)
)
# '한 학기 만에 다 채울 수 있어?'
_CAN = re.compile(
    r'%s(?P<n>[1-8]|한|두|세|네|다섯|여섯)\s*(?:개\s*)?학기\s*(?:안|만|동안|이면|더\s*다니면)\S{0,3}\s*(?:(?:졸업|다|모두|전부|전체)\s*(?:요건)?\s*)*(?:채울|들을|끝낼|이수할|마칠|될|할)\s*(?:수\s*있\S{0,4}|까\S?)%s'
    % (_LEAD, _END)
)
# '그럼 한 학기에 몇 학점씩 들어야 돼?'
_PER_ONLY = re.compile(r'%s(?:앞으로\s*|이제\s*)?%s%s' % (_LEAD, _PER, _END))
# '졸업까지는 몇 학기 걸려?', '전공은 몇 학기야?'
_PACE_AT = re.compile(
    r'%s(?P<w>졸업\s*까지|졸업하려면|%s)\S{0,2}\s*(?:다\s*채우\S*\s*)?(?:몇\s*학기\S{0,2}(?:\s*\S+){0,2})'
    % (_LEAD, combined_sums._WORD)
)
# '한 학기에 9학점씩 들으면 몇 학기 걸려?'
_PACE_ONLY = re.compile(
    r'%s(?:앞으로\s*|이제\s*)?(?:(?:한|매|각)\s*)?학기\s*(?:에|당|마다)?\s*(?P<n>\d{1,2})\s*학점\s*씩?\s*(?:만\s*)?%s\s*(?:(?:총|앞으로|최소)\s*)*몇\s*학기\S{0,2}(?:\s*\S+){0,3}'
    % (_LEAD, _IF)
)
# '자유선택으로 들으면?'
_AREA_ONLY = re.compile(
    r'%s(?P<area>%s)\s*(?:학점\s*)?(?:(?:으로|로|을|를)\s*(?:%s|은|는)|이면|이라면)\s*(?:은|는)?%s'
    % (_LEAD, combined_sums._WORD, _IF, _END)
)

# ── 앞 질문에서 찾는 말 ──

# '이번 학기 끝나고 전공 6학점 더 들으면'의 때
_WHEN = re.compile(
    r'\s*(?:(?:이번|요번|다음|다다음|담|막|마지막)\s*학기|(?:여름|겨울)\s*(?:계절\S{0,2}|방학))\S{0,2}(?:\s*(?:(?:다|모두|전부)\s*)*(?:끝나|끝내|마치|통과하|이수하|듣|들으)(?:고|면|면은)(?:\s*(?:나서|나면))?)?\s+'
)
# 기간으로 말한 학기 수. '한 학기에 몇 학점씩'의 한 학기는 기간이 아니다
_TERMS = re.compile(
    r'(?:[1-8]|한|두|세|네|다섯|여섯)(?=\s*(?:개\s*)?학기(?!\s*(?:에|당|마다)?\s*(?:평균\s*)?(?:몇|얼마|\d)))'
)
_SAID = re.compile(r'(?<![\d.])(\d{1,2})(?=\s*학점\s*(?:을|정도|만|쯤|치)?\s*(?:더\s*|추가로\s*)?%s)' % _IF)
_HOW = re.compile(
    r'몇\s*학점|얼마|얼만|졸업\s*(?:이야|이에요|예요|인가|이지|이죠|임)|졸업\S*\s*(?:할|하|되|돼|가능)|(?:다|모두)\s*(?:채|차|찰)|충족'
)
# 앞의 가정 뒤를 묻는 말. '남았어'는 지금을 물은 말일 수 있어 여기 없다('그럼'처럼 이어 주는 말이 있을 때만 잇는다)
_STILL = re.compile(
    r'남아|남는|남나|남냐|남니|남을|남지|남음|남게|부족|모자|필요|(?:들어|이수해|채워|따|수강해)야|졸업\S*\s*(?:할\s*수|되|돼|될|가능|이지|이야|이죠|이에요|예요|임|요건)'
)
# 규정을 물은 말
_RULE = re.compile(
    r'최대|최소(?!.*(?:남|부족|모자))|상한|한도|제한|들을\s*수|신청\s*(?:가능|할)|수강\s*신청|인정|기준|규정|원문'
)
_NOW = re.compile(
    r'지금|현재|아까|원래|안\s*들으면|그냥|언제|학기|학년|몇\s*(?:과목|개|번)|과목|평점|성적|등급|재수강|졸업\s*(?:논문|작품|인증|시험)'
)
_LEFT_TO_FILL = re.compile(r'남|부족|모자|졸업')
_TO_FILL = re.compile(r'남|부족|모자|들어야|채워야|이수해야|필요')
_HOW_MANY = re.compile(r'학점|얼마|졸업')
# 작은 구분이 드는 큰 구분
_BIG_KIND = {
    '전공필수': '전공',
    '전공선택': '전공',
    '기초교양': '교양',
    '균형교양': '교양',
    '확대교양': '교양',
}


def _kind(text):
    """글이 말한 이수구분들."""
    return [k for k, _i in combined_sums._kinds(text)]


def _ask(q):
    """무엇을 물었는지만 있는 질문('졸업까지 몇 학점 남아?')인가. 가정이나 숫자가 있으면 아니다."""
    return (
        not re.search(r'\d', re.sub(r'130\s*(?:학점)?', '', q))
        and not re.search(combined_sums._IF, combined_sums._TERM_OVER.sub(' ', q))
        and not combined_sums._OTHER.search(q)
        and not _RULE.search(q)
        and bool(_HOW.search(q))
        and len(re.sub(r'\s', '', q)) <= 34
    )


class _Sum(NamedTuple):
    """앞 질문까지 읽은 셈 하나."""

    given: str  # 가정이 든 앞부분('18학점 더 들으면'). 가정이 없는 질문이면 ''
    asked: str  # 물은 말('졸업까지 몇 학점 남아?')


class _Talk:
    """질문들을 차례로 읽으며 지금까지의 셈을 들고 있는다.
    규칙 하나하나는 이번 질문이 자기 꼴이면 셈을 고치고 True를, 아니면 False를 낸다."""

    def __init__(self):
        self.sum = None
        self.changed = None  # 이번 질문이 바꾼 것: '숫자'·'물음'·'학기'. 이번 질문이 스스로 온전하면 None
        self.pace = None  # 앞의 '한 학기에 N학점씩 들으면 몇 학기 걸려?' 질문

    def read(self, question):
        q = re.sub(r'\s+', ' ', str(question or '')).strip()
        self.changed = None
        for rule in self.RULES:
            if rule(self, q):
                return

    def _asks_what_is_left(self):
        """앞 질문이 가정 없이 '졸업까지(전공) 몇 학점 남았어?'인가. 학기 수를 말한 것은 아니다."""
        return bool(
            self.sum
            and not self.sum.given
            and _LEFT_TO_FILL.search(self.sum.asked)
            and not _TERMS.search(self.sum.asked)
            and _HOW_MANY.search(self.sum.asked)
        )

    def _other_term_count(self, q):
        """'(두 학기에 나눠 들으면 몇 학점씩?) 세 학기면?'"""
        m = _TERM_ONLY.fullmatch(q)
        before = ' '.join(self.sum) if self.sum else ''
        if (
            not m
            or len(_TERMS.findall(before)) != 1
            or not re.search(r'나눠|나누|학기\s*(?:안|만|동안|이면|면|더)|씩', before)
        ):
            return False
        self.sum, self.changed = _Sum(*(_TERMS.sub(m['n'], x) for x in self.sum)), '학기'
        return True

    def _spread_what_is_left(self, q):
        """'(졸업까지 몇 학점 남았어?) 두 학기면?'"""
        m = _TERM_ONLY.fullmatch(q)
        if not m or not self._asks_what_is_left():
            return False
        kind = ' '.join(_kind(self.sum.asked)) or '학점'
        asked = '남은 %s %s 학기에 나눠 들으면 한 학기에 몇 학점씩이야?' % (kind, m['n'])
        self.sum, self.changed = _Sum('', asked), '학기'
        return True

    def _graduate_within(self, q):
        """'(졸업까지 몇 학점 남았어?) 한 학기 만에 다 채울 수 있어?'"""
        m = _CAN.fullmatch(q)
        if not m or not self.sum or self.sum.given or '졸업' not in self.sum.asked or _kind(self.sum.asked) or _kind(q):
            return False
        self.sum, self.changed = _Sum('', '%s 학기 안에 졸업할 수 있어?' % m['n']), '학기'
        return True

    def _how_many_each_term(self, q):
        """'(졸업까지 몇 학점 남았어?) 그럼 한 학기에 몇 학점씩 들어야 돼?' 학기 수를 말하지 않으면 4학년 2학기까지로 나눠 센다."""
        if not self._asks_what_is_left() or not _PER_ONLY.fullmatch(q):
            return False
        kinds = _kind(self.sum.asked)
        goal = ' '.join(kinds) + ' 다 채우려면' if kinds else '졸업하려면'
        self.sum, self.changed = _Sum('', '%s 한 학기에 몇 학점씩 들어야 해?' % goal), '학기'
        return True

    def _other_pace(self, q):
        """'(한 학기에 12학점씩 들으면 몇 학기 걸려?) 15학점씩이면?', '졸업까지는 몇 학기 걸려?', '전공은 몇 학기야?'"""
        more, at = said_credits.PACE_MORE.fullmatch(q), _PACE_AT.fullmatch(q)
        if not self.pace or not (more or at):
            return False
        where = (more or at)['w']
        if more and not where:
            self.pace = re.sub(r'\d{1,2}(?=\s*학점\s*씩)', more['n'], self.pace)
        else:
            self._set_pace(' '.join(_kind(where)) or '졸업까지', more['n'] if more else self._pace_credits())
        self.sum, self.changed = _Sum('', self.pace), '학기'
        return True

    def _set_pace(self, goal, credits):
        self.pace = '%s 한 학기에 %s학점씩 들으면 몇 학기 걸려?' % (goal, credits)

    def _pace_credits(self):
        return re.search(r'(\d{1,2})\s*학점\s*씩', self.pace)[1]

    def _remember_pace(self, q):
        """'한 학기에 12학점씩 들으면 몇 학기 걸려?'를 적어 둔다. 셈을 고친 것은 아니라 다음 규칙으로 넘긴다."""
        if re.search(r'\d\s*학점\s*씩', q) and re.search(r'몇\s*학기|언제', q):
            self.pace = q
        return False

    def _pace_for_kind(self, q):
        """'(전공 몇 학점 남았어?) 한 학기에 9학점씩 들으면 몇 학기 걸려?'"""
        m = _PACE_ONLY.fullmatch(q)
        if not m or not self.sum or self.sum.given:
            return False
        asked = self.sum.asked
        if not _kind(asked) or '졸업' in asked or not _TO_FILL.search(asked) or not re.search(r'학점|얼마', asked):
            return False
        self._set_pace(' '.join(_kind(asked)), m['n'])
        self.sum, self.changed = _Sum('', self.pace), '학기'
        return True

    def _other_kind(self, q):
        """'(전공 12학점 들으면 졸업까지 몇 학점 남아?) 자유선택으로 들으면?' 학점은 앞 질문 그대로 두고 구분만 바꾼다."""
        m = _AREA_ONLY.fullmatch(q)
        if not m or not self.sum or len(re.findall(r'\d{1,2}(?=\s*학점)', self.sum.given)) != 1 or not _kind(m['area']):
            return False
        without_kind = re.sub(
            r'(?:%s)\s*(?:학점\s*)?(?:으로|로|만|을|를|은|는|이)?\s*(?=\d{1,2}\s*학점)' % combined_sums._WORD,
            '',
            self.sum.given,
        )
        given = re.sub(r'(?=(?<!\d)\d{1,2}\s*학점)', m['area'] + ' ', without_kind, count=1)
        self.sum, self.changed = _Sum(given, self.sum.asked), '숫자'
        return True

    def _other_number(self, q):
        """'(18학점 더 들으면 졸업까지 몇 학점 남아?) 그럼 21학점 들으면?', '(졸업까지 몇 학점 남았어?) 12학점 더 들으면?'"""
        m = _CLAUSE.fullmatch(q)
        if not m or combined_sums._OTHER.search(q) or not self._is_short(m, q):
            return False
        rest, area, given = (m['rest'] or '').strip(), (m['area'] or '').strip(), self.sum.given if self.sum else ''
        own_question = _ask(rest)
        asked, over = (rest, None) if own_question else self._asked_without_term()
        if not asked:
            return False
        if (
            given
            and _SAID.search(given)
            and m['unit'] not in ('과목', '개')
            and not m['where'].strip()
            and (not area or _kind(area) == _kind(given))
        ):
            now_given = _SAID.sub(m['n'], given)  # 구분과 때는 앞 질문 그대로
        elif area and _kind(asked) and _kind(asked) != _kind(area) and not own_question:
            self.sum = None  # '(전공 12학점 더 들으면 전공 몇 학점?) 교양 6학점이면?'은 무엇을 묻는지 정할 수 없다
            return True
        else:
            now_given = self._new_given(m, area, over)
        complete = own_question and re.search(combined_sums._IF, q) and not given
        self.sum, self.changed = _Sum(now_given, asked), None if complete else '숫자'
        return True

    def _is_short(self, m, q):
        """'21학점 들으면?'처럼 숫자를 바꾼 말만 있거나, 거기에 물은 말만 붙었는가."""
        rest, unit = (m['rest'] or '').strip(), m['unit']
        if not re.fullmatch(_END, rest) and not (unit and _ask(rest)):
            return False
        if unit in ('과목', '개'):  # '이번학기 끝나면 4개 다 채우는거지?'의 4개는 영역이다
            return bool(re.search(combined_sums._IF + r'|이면|면', q[m.end('unit') :]))
        if not unit and not (self.sum and self.sum.given):  # '21이면?'은 앞에 학점을 말했을 때만
            return False
        return m['n'].isdigit()

    def _asked_without_term(self):
        """→ (앞에서 물은 말, 거기서 뺀 때). '이번 학기 끝나면 몇 학점이야?'의 때는 가정 쪽으로 옮긴다."""
        asked = self.sum.asked if self.sum else ''
        over = combined_sums._TERM_OVER.search(asked)
        if over:
            asked = re.sub(r'\s+', ' ', asked[: over.start()] + ' ' + asked[over.end() :]).strip()
        return asked, over

    def _new_given(self, m, area, over):
        """이번에 말한 숫자로 새로 적은 가정. 때를 말하지 않았으면 앞 질문의 때를 잇는다."""
        when = _WHEN.match(self.sum.given if self.sum else '')
        where = m['where']
        if not where and over:
            where = '이번 학기 끝나고 '
        elif not where and when:
            where = when[0].strip() + ' '
        credits = m['n'] + (m['unit'] or '학점') + (m['josa'] if m['josa'] == '짜리' else '')
        return '%s%s%s 더 들으면' % (where, area + ' ' if area else '', credits)

    def _new_supposition(self, q):
        """스스로 온전한 가정 질문('전공 6학점 더 들으면 얼마 남아?')."""
        ifs = list(re.finditer(combined_sums._IF, q))
        if not ifs:
            return False
        end = ifs[-1].end()
        if (
            not re.search(r'\d\s*학점|(?:\d|한|두|세|네|다섯|여섯)\s*(?:과목|개)', q[:end])
            or combined_sums._OTHER.search(q)
            or re.search(r'들었|이수했|땄', q[end:])
        ):
            return False
        self.sum = _Sum(q[:end], q[end:].strip())
        return True

    def _new_spread(self, q):
        """스스로 온전한 나누기 질문('두 학기에 나눠 들으면 몇 학점씩?')."""
        if not re.search(r'나눠|나누|학기\s*(?:안|만|동안|이면|면)|학점\s*씩', q) or len(_TERMS.findall(q)) != 1:
            return False
        self.sum = _Sum('', q)
        return True

    def _other_question(self, q):
        """'(전공 6학점 더 들으면 전공 얼마야?) 그럼 졸업까지 몇 학점 남아?' 가정은 앞 질문 그대로 두고 물은 것만 바꾼다."""
        lead = re.match(_LEAD, q)
        tail, linked = q[lead.end() :], bool(lead[0].strip())
        if (
            not self.sum
            or not self.sum.given
            or not _ask(tail)
            or _NOW.search(tail)
            or re.search(r'들었|이수했|땄|채웠|들은|이수한|딴', tail)
            or not (linked or _STILL.search(tail) or re.search(r'총|전체|다\s*해서|합쳐', tail))
        ):
            return False
        if combined_sums._kinds(tail) and not (linked and self._same_kind(_kind(tail), _kind(self.sum.given))):
            return False
        self.sum, self.changed = _Sum(self.sum.given, tail), '물음'
        return True

    @staticmethod
    def _same_kind(asked, given):
        """물은 구분이 가정한 구분과 같거나, 가정한 큰 구분에 드는 작은 구분인가."""
        return asked == given or len(asked) == len(given) == 1 and _BIG_KIND.get(asked[0]) == given[0]

    def _new_question(self, q):
        """앞의 어느 것도 아닐 때: 물은 말만 있는 질문이면 새로 시작하고, 아니면 읽지 못한 말이라 셈을 버린다."""
        self.sum = _Sum('', q) if _ask(q) else None
        if (
            self.sum and self.pace and _TO_FILL.search(q)
        ):  # '(… 몇 학기 걸려?) 졸업까지 몇 학점 남았어?' 다음의 '15학점씩이면?'
            goal = '졸업까지' if '졸업' in q else ' '.join(_kind(q)) or '졸업까지'
            self._set_pace(goal, self._pace_credits())
        return True

    # 위에서부터 시도해 처음 맞는 규칙 하나만 쓴다
    RULES = (
        _other_term_count,
        _spread_what_is_left,
        _graduate_within,
        _how_many_each_term,
        _other_pace,
        _remember_pace,
        _pace_for_kind,
        _other_kind,
        _other_number,
        _new_supposition,
        _new_spread,
        _other_question,
        _new_question,
    )


def fold(turns):
    """학생의 질문들(이번 질문이 끝) → (온전한 한 문장, 바꾼 것 '숫자'·'물음'·'학기').
    이번 질문이 스스로 온전하거나 앞 질문에 이을 수 없으면 (None, None)."""
    talk = _Talk()
    for question in turns:
        talk.read(question)
    if not talk.sum or not talk.changed:
        return None, None
    return ('%s %s' % talk.sum).strip(), talk.changed
