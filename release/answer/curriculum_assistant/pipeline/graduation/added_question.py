"""'전공 9학점 더 들으면 졸업까지 몇 학점 남아?', '6학점만 더 들으면 되는 거지?'에서 무엇을 몇 학점 더 듣겠다는 말인지 읽는다.

읽은 것은 Added 하나에 담는다. 값은 added_credits(합계)와 added_left(졸업까지 남는 학점)가 만든다."""

import re
from dataclasses import dataclass

from ..rules import requirement_rules
from . import combined_sums, question_focus
from .course_status import kinds_in

_ADDS = re.compile(
    r'(?<![\d.])(\d{1,2})\s*학점\s*(?:을|정도|만|쯤|치)?\s*(?:더\s*|추가로\s*)?(?:들으면|들어도|듣는다면|들었을|이수하면|이수한다면|이수했을|따면|딴다면|채우면|채운다면|신청하면|신청한다면|수강하면|수강한다면|추가하면|취득하면)'
)
# '12학점 더 들으면 졸업돼?'
GRADUATES_IF = re.compile(
    r'(?:면|면은|들어도|때)\s*(?:\S+\s+){0,3}?졸업(?:이|을|도|은)?\s*(?:할|하|되|돼|될|가능|이야|이에요|예요|인가|인\s*거|이지|이죠|임|각|확정|[?？]|$|요건\S{0,2}\s*(?:(?:다|모두|전부|싹)\s*)*(?:채|차|찰|충족|만족|끝))'
)
# '6학점만 더 들으면 되는거지?'
DONE_IF = re.compile(
    r'(?:면|만)\s*(?:(?:그럼|그러면|이제|다|전부|모두|그냥|걍|바로)\s*)*(?:되(?:는|나|지|죠|요|겠|냐|네)|돼|됨|된|끝|충분|완료|가능)'
)
# '아무 교양이나'
ANY_COURSE = re.compile(
    r'아무(?=\s*(?:거나|거라도|것이나|\S{1,6}(?:이나|이든|든)(?![가-힣])|\S{1,6}\s*(?:과목|수업|강의)?\s*(?:이나|이든)))|(?:어느|어떤|무슨)\s*\S{1,8}\s*(?:이든|든지|든)(?![가-힣])|뭐든|무엇이든'
)
NOT_OUR_MAJOR = re.compile(
    r'(?:타|다른|딴)\s*(?:학\s*)?과|부전공|복수\s*전공|복전|연계\s*전공|융합\s*전공|교직|교환\s*학생'
)
_OTHER_PROGRAM = re.compile(r'부전공|복수\s*전공|복전|연계\s*전공|융합\s*전공|교직|교환\s*학생')
# 학점 바로 앞에 와도 무엇의 학점인지를 말한 것이 아닌 말('딱 6학점', '여름에 6학점')
_SAYS_NO_KIND = re.compile(
    r'(?:아|응|네|음|그럼|그러면|그니까|그러니까|이제|앞으로|앞으론|딱|한|대충|약|나|난|저|전|저는|나는|내가|제가|걍|그냥|총|겨우|고작|더|남은|추가로|최소|합쳐서|다해서|아무거나|아무거라도|아무|(?:과목|수업|강의|거|것|학점)(?:이나|이든|만)?|[가-힣]*(?:고|면|뒤|후|때|까지|부터)|[가-힣]*(?:학기|방학|학년|내년|후년|올해|이번|다음|번|때|중|전|후|뒤|동안|달|계절|여름|겨울|가을|봄|담|막|마지막)(?:에서|에|엔|에는|로)?|(?!거기|여기|저기)[가-힣]*(?<!에)서)'
)
_SIZED = re.compile(
    r'(?<![\d.~])([1-9])\s*학점\s*(?:짜리|자리)\s*((?:아무\s*|(?:타|다른|딴)\s*(?:학\s*)?과\s*)?%s\s*(?:과목|수업|강의)?\s*(?:이나|이든지|이든|을|를|은|는|도)?)\s*(?:(%s|[1-9])\s*(?:과목|개|강의|수업)|(하나|둘|셋|넷)(?=만|를|을|이?라도|정도|쯤|\s))?\s*(만|이?라도|를|을|정도|쯤)?\s*(더\s*|추가로\s*)?(?=(?:들으|들었|듣는|이수하|이수한|이수했|수강하|수강한|신청하|신청한|채우|채운|따|딴|추가하|취득하)\S{0,3}(?:면|도|을\s*때))'
    % (combined_sums._WORD, '|'.join(k for k in combined_sums._NUM if len(k) == 1 or k in ('다섯', '여섯')))
)
_KIND = r'(?:전공\s*필수|전공\s*선택|전공|교양|전필|전선|균교|기교|균형\s*교양|기초\s*교양)\s*(?:학점|과목|요건)?'
# '교양이랑 전공은 다 채웠는데 12학점 더 들으면' — 이미 채웠다는 구분은 더 듣는 학점의 구분이 아니다
_ALREADY_DONE = re.compile(
    _KIND
    + r'(?:\s*(?:이랑|랑|하고|과|와|도|,|·|및)?\s*'
    + _KIND
    + r')*\S{0,2}\s*(?:이미\s*|벌써\s*)?(?:(?:(?:다|모두|전부|거의|둘\s*다)\s*)+(?:채웠|채운|찼|끝났|끝냈|끝나|들었|충족)|끝났|끝냈|끝나|충족했|채웠)\S*'
)

# 부르는 이름 → 졸업 요건의 이름
_REQUIREMENT_OF = {
    '전공필수': '전공필수 학점',
    '전공선택': '전공선택 학점',
    '기초교양': '기초교양 학점',
    '균형교양': '균형교양 학점',
    '확대교양': '교양 잔여학점',
    '교양잔여': '교양 잔여학점',
    '교양 잔여학점': '교양 잔여학점',
    '전공': '전공 학점',
    '교양': '교양 학점',
    '자유선택': '졸업 잔여학점',
    '졸업 잔여학점': '졸업 잔여학점',
    '졸업잔여': '졸업 잔여학점',
}
# 구분 → ('학점 합계'의 칸, 요건 이름)
SUM_OF = {
    '전공': ('전공', '전공 학점'),
    '자유선택': ('자유선택', '졸업 잔여학점'),
    '졸업 잔여학점': ('자유선택', '졸업 잔여학점'),
    '전공필수': ('전공필수', '전공필수 학점'),
    '전공선택': ('전공선택', '전공선택 학점'),
    '기초교양': ('기초교양', '기초교양 학점'),
    '균형교양': ('균형교양', '균형교양 학점'),
    '교양': ('교양 이수', '교양 학점'),
}
PARENT_KIND = {'전공필수': '전공', '전공선택': '전공', '기초교양': '교양', '균형교양': '교양'}


@dataclass
class Added:
    """더 듣겠다는 말."""

    question: str
    credits: int
    kind: str  # 말한 구분, 말하지 않았으면 None
    about: str  # 답할 구분, 졸업학점 전체를 물었으면 None
    after: str  # '들으면' 뒤의 말
    general: bool  # 교양을 듣겠다고 했는가
    cap: object  # 졸업학점으로 인정하는 교양의 최대 학점
    later: bool  # 지금 듣는 과목까지 끝낸 뒤에 더 듣겠다는 말인가
    to_graduate: bool  # 졸업을 물었는가

    @property
    def requirement(self):
        return _REQUIREMENT_OF.get(self.kind)

    def counted(self, sums):
        """더 들은 학점 가운데 졸업학점으로 인정되는 학점. 교양은 상한까지만 는다."""
        if self.general and self.cap is not None:
            return min(self.credits, max(0, self.cap - (sums.get('교양 이수') or 0)))
        return self.credits


def sized_to_credits(question):
    """'2학점짜리 교양 두 개 들으면' → '교양 4학점 들으면'. 학점을 구분보다 앞에 말한 꼴을 다른 질문과 같은 꼴로 맞춘다."""

    def turn(m):
        count = m[3] or m[4]
        times = 1 if not count else int(count) if count.isdigit() else combined_sums._NUM[count]
        return '%s %d학점%s %s' % (m[2].strip(), int(m[1]) * times, '만' if m[5] == '만' else '', '더 ' if m[6] else '')

    question = str(question or '')
    if len(re.findall(r'학점\s*(?:짜리|자리)', question)) != 1:
        return question
    return _SIZED.sub(turn, question)


def asks_after_adding(question):
    """더 들은 뒤의 학점이나 요건이 채워지는지를 물었는가. 학기 수·과목 수를 물은 것은 다른 파일이 답한다."""
    asks = (
        DONE_IF.search(question)
        or re.search(
            r'몇\s*학점|얼마|졸업\s*학점|\d{2,3}\s*학점\S{0,2}\s*(?:다\s*)?(?:채워|채우|차[나요지]|차\s|찰|넘|되|돼|충족)|(?:전공|교양|전필|전선)\S{0,2}\s*(?:(?:다|전부|모두)\s*(?:채|차|찰|들었|들어서|이수했|충족)|(?:(?:이미|벌써|다|전부|모두)\s*)*(?:끝났|끝냈|끝나서))|(?:들으면|이수하면|따면|채우면|하면)\s*(?:(?:그럼|이제|다|전부|모두|교양|전공|전필|전선|요건|기준|학점)\S{0,1}\s*)*(?:채워|채우|차[나요지]|차\s|차\?|끝|충족|되[나는]|돼)',
            question,
        )
        or GRADUATES_IF.search(question)
    )
    return bool(asks) and not re.search(
        r'몇\s*학기|학기\s*(?:당|마다)|씩|몇\s*(?:과목|개)|빼|언제|졸업\s*(?:논문|작품|시험|인증|유예|사진|식)',
        question,
    )


def credits_said(question):
    """더 듣겠다는 학점. 한 번 말했으면 그 학점, 과목 수로 말했으면 바꾼 학점, 여러 번 말했으면 0."""
    said = _ADDS.findall(question)
    if said:
        return int(said[0]) if len(said) == 1 else 0
    if re.search(r'(?:과목|개|강의|학점)\S{0,2}\s*(?:더|추가)', question) and re.search(
        r'으면|하면|따면|면\s', question
    ):
        return question_focus._more_said(question)
    return 0


def read_kinds(kg, question, reading):
    """더 듣는 학점이나 물은 합계의 구분들. 답할 수 없는 질문(부전공·교직 등)이면 None."""

    def kinds(text):
        return [name for name, _id in requirement_rules.said_requirements(kg, text) if name != '졸업학점']

    without_done = _ALREADY_DONE.sub(' ', question)
    if NOT_OUR_MAJOR.search(question):
        # 다른 학과의 전공 교과목은 전공이 아니라 자유선택 학점이다(학사담당자 답)
        return None if _OTHER_PROGRAM.search(question) else ['졸업 잔여학점']
    names = kinds(without_done)
    if not names:
        # '아무 교양이나 6학점만 더 들으면 되지?'
        any_kind = re.search(r'(전공|교양)\s*(?:과목|수업)?\s*(?:이나|이든|이든지|이면)(?![가-힣])', without_done)
        names = [any_kind[1]] if any_kind else []
    if not names and '졸업' not in question and DONE_IF.search(question):
        names = kinds(reading)[:2]  # 앞에서 말하던 요건을 이어 묻는 말
    return names


def inner_kind(kg, question, names):
    """'전공 6학점 더 들으면 전필 다 채워져?'처럼 넓은 구분을 들으며 그 안의 좁은 구분을 물었으면 (전공, 전공필수). 아니면 None."""
    adds = _ADDS.search(question)
    if not adds or len(_ADDS.findall(question)) != 1 or len(names) != 2:
        return None
    taken, asked = (
        [
            name
            for name, _id in requirement_rules.said_requirements(kg, _ALREADY_DONE.sub(' ', part))
            if name != '졸업학점'
        ]
        for part in (question[: adds.end()], question[adds.end() :])
    )
    if len(taken) == len(asked) == 1 and PARENT_KIND.get(asked[0]) == taken[0]:
        return taken[0], asked[0]
    return None


def outer_kind(question, names):
    """'전선 9학점 더 들으면 전공 몇 학점 돼?'는 전공의 합계를 물은 것 — 답할 구분만 남긴다."""
    if (
        len(names) == 2
        and PARENT_KIND.get(names[0]) == names[1]
        and re.search(r'면\s*(?:\S+\s+){0,2}?%s\S{0,2}\s*(?:총\s*)?(?:몇|얼마|다)' % names[1], question)
    ):
        return names[1:]
    return names


def after_if(question):
    """'들으면' 뒤의 말."""
    said = _ADDS.search(question) or re.search(r'(?:들으|이수하|채우|따|신청하|수강하|추가하|취득하|하)면', question)
    return question[said.end() :] if said else ''


def asks_whole(question, kind, tail):
    """말한 구분이 아니라 졸업학점 전체를 물었는가 — '전공 9학점 더 들으면 졸업까지 몇 학점 남아?'."""
    if (
        re.search(r'졸업\s*(?:까지|학점|하려면|하기)', question)
        or GRADUATES_IF.search(question)
        or _ALREADY_DONE.search(question)
        and '졸업' in question
    ):
        return True
    return bool(
        kind
        and re.search(
            r'(?:총|전체|다\s*해서|통틀어|토탈)\s*(?:학점\S{0,2}\s*)?(?:몇|얼마)|총\s*학점|(?:합쳐서?|합치면|합하면)\s*(?:총\s*)?(?:몇|얼마)',
            tail,
        )
        and not kinds_in(tail)
    )


def says_general(question):
    """듣겠다는 학점이 교양이라고 했는가(이미 채웠다고 한 교양은 빼고)."""
    return bool(re.search(r'교양|균교|확교|기교', _ALREADY_DONE.sub(' ', question)))


def says_no_kind(kg, question):
    """'6학점만 더 들으면 되는 거지?'처럼 무엇의 학점인지 말하지 않았는가. '영어 2학점만'은 영어를 말한 것이다.
    모르는 말은 과목·영역·묶음 이름의 일부일 때만 무엇인지 말한 것으로 본다."""
    credits = (
        _ADDS.search(question)
        or re.search(r'(?<![\d.])\d{1,2}\s*학점', question)
        or re.search(r'(?<![가-힣\d])(?:\d{1,2}|한|두|세|네|다섯|여섯)\s*(?:과목|개|강의)', question)
    )
    if not credits:
        return False
    before = question[: credits.start()]
    if NOT_OUR_MAJOR.search(before):
        return False
    word = re.search(r'([가-힣A-Za-zⅠ-Ⅻ]+)\s*$', before)
    if not word or _SAYS_NO_KIND.fullmatch(word[1]):
        return True
    if re.search(r'(?:에서|에)$', word[1]) or re.match(r'거기|여기|저기', word[1]):
        return False  # '인문예술에서'·'거기서'는 때가 아니라 무엇의 학점인지 말한 것
    return _is_plain_word(kg, word[1], before)


def _is_plain_word(kg, word, before):
    def flat(text):
        return re.sub(r'\W', '', str(text or ''))

    if requirement_rules.said_requirements(kg, before):
        return False
    bare = re.sub(r'(?:으로|은|는|이|가|을|를|만|도|이랑|랑|로)$', '', word)
    named = [*kg.courses.values(), *(n for n in kg.nodes.values() if n['kind'] in ('영역', '과목 묶음'))]
    return len(bare) < 2 or not any(flat(bare) in flat(n['name']) for n in named)
