"""'규정'으로 읽혔지만 학생 본인의 기록을 물은 질문을 되돌린다: '지금 듣는 거 몇 학점이지', '내 자유선택은 뭐로 잡혀있어?'

read가 RULES의 규칙을 차례대로 시도한다. 규칙 하나는 질문의 꼴 하나를 맡아, 맞으면 질문 대상과 풀이를 고쳐 적고 True를 돌려준다.
어느 규칙에도 맞지 않으면 질문은 읽힌 그대로다."""

import re
from dataclasses import dataclass

from ..rules import requirement_rules
from . import combined_sums, course_filters, course_lists, fill_scenarios, judging, my_record
from .own_question_words import (
    ABOUT_RULE,
    ASKS_VALUE,
    ASKS_WHICH,
    ME,
    NOT_HAD,
    OTHERS,
    OWN_SAID,
    RULE_WORD,
)
from .question_target import (
    ANSWERABLE_ROUTES,
    BOTH,
    OWN,
    REQUIREMENT_KINDS,
    RULE,
    flat,
    graduation_lookup,
    judged,
    picked_kinds,
    read_as,
    resolved,
    target,
    valid,
)

# '타과 전공 12학점만 들으면 되지?'
_ONLY_MORE = re.compile(
    r'(?<![\d.])(\d{1,2})\s*학점\s*(?:정도|쯤)?\s*(?:만\s*(?:(?:더|딱|추가로)\s*)*|더\s*)(?:들으면|들어도|채우면|이수하면|따면|하면|있으면)\s*(?:(?:그럼|이제|다|바로|그냥)\s*)*(?:되|돼|된|됨|졸업|끝|충분)'
)
# '들은 거에서', '이수한 과목 중에'
_FROM_MINE = re.compile(
    r'(?:들은|이수한|수강한|딴|취득한|들었던)\s*(?:거|것|게|과목|학점|수업)\S{0,2}?\s*(?:에서|중에?서?|가운데서?|기준)'
)
_WEIGHT = re.compile(r'비중|비율|차지|퍼센트|%')
# '다음 학기에 들어야 되는'
_NEXT_MUST = re.compile(
    r'(?:다음|담)\s*학기[^?]{0,24}?(?:들을|들어야\s*(?:할|하는|되는|돼는|될|돼|해|되)|수강해야|이수해야)|(?:들을|들어야\s*(?:할|하는|되는|돼는|될|돼|해|되))[^?]{0,16}?(?:다음|담)\s*학기'
)
# '성적 쭉 보여줘'
_SHOW_GRADE = re.compile(
    r'성적\S{0,2}\s*(?:(?:쭉|다|전부|좀|한번|모두|싹|따로|하나씩)\s*)*(?:보여|알려|정리|뽑아|나열|말해|궁금|뭐\S{0,2}(?:야|였|지|임|예)|어때|어떻게\s*(?:받|나왔|되어|돼\s*있))'
)
_EACH_AREA = re.compile(r'영역\S{0,3}\s*(?:각각|별로|마다|하나하나|하나씩)|(?:각|네|4\s*개|모든)\s*영역')
# '뭐로 잡혀있어'
_FILED_AS = re.compile(
    r'(?:뭐|뭘|무엇|어떤\s*\S+|무슨\s*\S+)(?:으)?로?\s*(?:잡혀|잡힌|잡혔|찍혀|찍힌|찍혔|적혀|기록돼|기록되)'
)
# '저거 다 더하면'
_SUM_ALL = re.compile(
    r'(?:그거|저거|이거|그것|저것|위에|아까|그\s*학점|나머지|다|전부|모두|싹)\S{0,2}\s*(?:다|전부|모두|싹)?\s*(?:더하|더한|더해|합치|합친|합쳐|합하|합한|합해|합산)'
)
# '앞으로 몇 학점까지 더'
_ROOM = re.compile(
    r'(?:앞으로|이제|지금(?:부터|에서)?)\s*(?:\S+\s*){0,3}?(?:몇|얼마)\S*\s*(?:학점\S*\s*)?(?:\S+\s*){0,1}?더|(?:앞으로|이제|지금(?:부터|에서)?)\s*(?:\S+\s*){0,2}?더\s*(?:몇|얼마)|(?:몇|얼마)\S*\s*(?:학점\S*\s*)?더\s*(?:인정|들어도|들을\s*수|들어야\s*상한)|더\s*(?:몇|얼마)\S*\s*(?:학점\S*\s*)?(?:인정|들어도)'
)
# '지금 듣는 과목', '지금 몇 학점 듣고 있어?'
_NOW_ASK = re.compile(
    r'(?:지금|현재|이번\s*학기(?:에)?|이번에|요번(?:\s*학기)?(?:에)?)\s*(?:내가|제가|나|저|난|전)?\s*(?:듣는|듣고\s*있는|수강\s*중인|수강하는|수강하고\s*있는)\s*(?:거|것|게|건|과목|수업|학점|전공|교양|전필|전선|기교|균교|확교|자선)|(?:지금|현재|이번\s*학기(?:에)?|이번에|요번(?:\s*학기)?(?:에)?)\s*(?:내가|제가|나|저|난|전)?\s*(?:몇\s*학점|몇\s*과목|몇\s*개|뭐\S{0,2}|뭘|무슨\s*과목)\s*(?:듣고\s*있|듣는\s*(?:중|거)|듣지|수강\s*중)|수강\s*중인\s*(?:과목|거|것)'
)
_ALL_PASS = re.compile(r'(?:다|모두|전부|싹)\s*(?:통과|패스|붙|합격)\S{0,3}면')
# '들었잖아', '채웠지?'
_TOOK_CHECK = re.compile(
    r'(?:들었|이수했|수강했|땄|채웠)\s*(?:잖아|잖|죠|던가|나\s*(?:\?|$)|지\s*(?:\?|$|않|그|맞|응)|는데\s*(?:맞|그치)|(?:던|은|는)\s*거\s*맞)'
)
_THAT = re.compile(r'(?<![가-힣])(?:그거|그건|그것|그게|그걸|이거|이건|저거|그\s*과목|그\s*수업)')
# '전필은 몇 개예요' — %s에 구분 이름을 넣는다
_HOW_MANY_OF = r'\s*(?:(?:아|그럼|그러면|그리고|근데|그중에|그\s*중에?|거기서|지금)\s+)*%s(?:\s*(?:과목|학점))?\s*(?:은|는|이|도|만)?\s*(?:지금|총|다\s*해서|전부)?\s*(?:몇|얼마)\s*(?:개|과목|학점)?\s*(?:들었|들은|남았|남은|채웠)?\S{0,5}[\s?.!~ㅋㅎㅠ]*'
_MANY_TOOK = re.compile(r'몇\s*학점\S{0,2}\s*(?:들었|들은|이수했|이수한|땄|채웠)')


@dataclass
class Asked:
    """이번 질문과 앞 질문."""

    kg: object
    sel: dict
    state: dict
    question: str
    own_before: str  # 본인 이야기였던 앞 질문(아니면 빈 글)
    last_target: str | None  # 바로 앞 질문의 최종 대상
    last_question: str

    @property
    def as_rule(self):
        return target(self.sel) == RULE

    @property
    def after_own(self):
        """앞 질문이 본인 기록을 물었는가."""
        return self.last_target in (OWN, BOTH)

    @property
    def taking(self):
        """지금 듣는(성적이 아직 없는) 과목이 있는가."""
        return any(not str(c.get('성적') or '').strip() for c in self.state['transcript'].get('courses') or [])

    @property
    def requirements(self):
        """질문이 이름으로 말한 요건 [(이름, 항목)]."""
        return requirement_rules.said_requirements(self.kg, self.question)

    @property
    def says_rule(self):
        """규정이나 다른 이야기를 묻는 말이 있는가."""
        q = self.question
        return bool(RULE_WORD.search(q) or NOT_HAD.search(q) or ABOUT_RULE.search(q))

    def settle(self, reading, to=OWN):
        """질문 풀이를 고쳐 적고 True."""
        read_as(self.sel, '%s — %s' % (self.question.strip(), reading), to)
        return True

    def settle_alone(self, reading, to=OWN):
        """고르기가 고른 조회와 과목 목록 표시를 거두고 고쳐 적는다."""
        self.sel['list_courses'] = False
        self.sel['cypher'] = None
        return self.settle(reading, to)

    def clear_conditions(self, asked_items):
        """고르기가 읽은 조건과 숫자를 비우고 '물은 것'을 바꾼다."""
        self.sel['conditions'] = []
        self.sel['numbers'] = []
        self.sel['물은 것'] = asked_items


# 채운다고 가정한 물음
def _fills_others(asked):
    """'기초교양 채우면 교양도 다 끝나?'"""
    q = asked.question
    if (
        not asked.as_rule
        or not fill_scenarios._ALONG.search(q)
        or re.search(r'규정|원래|보통|일반적|누구나|다른\s*(?:과|학과)|학번', q)
    ):
        return False
    result, courses = judged(asked.kg, asked.state)
    if result.get('결론') in (None, '판정하지 않음'):
        return False
    cell = fill_scenarios.along(asked.kg, {'질문': q, '질문 풀이': ''}, result, courses, None)
    if not cell:
        return False
    return asked.settle_alone(
        '이수 내역을 넣은 학생 본인이 %s 모두 채우면 다른 요건까지 채워지는지 묻는다'
        % next(iter(cell)).split(' 채우면 ')[0]
    )


_LEFT_AFTER_FILLING = {
    '학점': '졸업까지 몇 학점이 남는지',
    '무엇': '무엇이 아직 남는지',
    '합계': '이수한 학점이 모두 몇 학점이 되는지',
    '되는지': '졸업 요건이 모두 채워지는지',
}


def _if_filled(asked):
    """'전공 다 채우면 졸업까지 뭐가 남아?'"""
    q, state = asked.question, asked.state
    if not asked.as_rule or re.search(r'규정|원래|보통|일반적|누구나|다른\s*(?:과|학과)', q):
        return False
    before = asked.last_question if asked.last_target in (None, OWN, BOTH) else ''
    supposed = fill_scenarios.supposed(asked.kg, [x for x in (before, q) if x], resolved(asked.sel))
    if not supposed:
        return False
    if not judging.scope(asked.kg, judging.view(state['transcript']), graduation_lookup(state))['판정 대상']:
        return False
    filled, what, _kept, _tail = supposed
    name = '·'.join(n for n, _i in filled)
    of_requirement = isinstance(what, tuple)  # 그것으로 끝나는지 물은 요건
    return asked.settle_alone(
        '이수 내역을 넣은 학생 본인이 %s%s 모두 채웠다고 볼 때 %s 묻는다'
        % (
            name,
            '을' if (ord(name[-1]) - 44032) % 28 else '를',
            '그것으로 %s 요건이 끝나는지' % what[0] if of_requirement else _LEFT_AFTER_FILLING[what],
        ),
        BOTH if of_requirement else OWN,
    )


def _all_counted(asked):
    """'학교 다니는 동안 들은 거 다 인정돼?'"""
    q = asked.question
    if not (
        asked.as_rule
        and re.search(r'(?:딴|들은|이수한|취득한)\s*(?:학점|거|것|게|과목|수업)', q)
        and not re.search(r'같|달라|다르|다른|차이|왜|규정|원래|보통|일반적|누구나|학번', q)
        and combined_sums.counted_asked(q)
    ):
        return False
    return asked.settle_alone('이수 내역을 넣은 학생 본인이 지금까지 이수한 것이 모두 졸업학점으로 인정되는지 묻는다')


def _only_more(asked):
    """'타과 전공 12학점만 들으면 되지?' — 기준과 같은 학점('교양 34학점만 들으면 돼?')은 규정을 물은 말로 둔다."""
    q = asked.question
    if not asked.as_rule or re.search(
        r'규정|원래|보통|일반적|누구나|학번|최대|상한|학기\s*(?:당|마다|에\s*\d)|매\s*학기|부전공|복수|복전|연계|융합|교직',
        q,
    ):
        return False
    found = _ONLY_MORE.search(q)
    if not found:
        return False
    credits, named = int(found[1]), asked.requirements
    is_standard = any((asked.kg.nodes[i]['attrs'] or {}).get('value') == credits for _n, i in named)
    if not (
        '더' in found[0]
        or named
        and not is_standard
        or not named
        and asked.after_own
        or re.search(r'(?:타|다른|딴)\s*(?:학\s*)?과', q)
    ):
        return False
    return asked.settle_alone(
        '이수 내역을 넣은 학생 본인이 지금까지 이수한 것에 말한 %d학점을 더 이수하면 모자란 것이 모두 채워지는지 묻는다'
        % credits
    )


# 이수한 것의 값
def _share_of_mine(asked):
    """'지금까지 들은 거에서 전공 비중이 몇 퍼센트야?' — 본인 이야기인지 드러나지 않으면 졸업 기준의 비율도 함께 묻는 것으로 적는다."""
    q = asked.question
    if (
        not asked.as_rule
        or asked.says_rule
        or re.search(r'교육\s*과정|편성|표|평가|[A-DF][+0]|재수강|등급|상대|절대', q)
    ):
        return False
    from_mine = _FROM_MINE.search(q)
    share = _WEIGHT.search(q) and (asked.requirements or re.search(r'전공|교양|전필|전선|자유\s*선택', q))
    if not (
        from_mine
        and (ASKS_VALUE.search(q) or share)
        or share
        and asked.last_target != RULE
        and not re.search(r'졸업|요건|기준', q)
    ):
        return False
    surely_mine = from_mine or ME.search(q) or re.search(r'학기|학년', q)
    return asked.settle_alone(
        '이수 내역을 넣은 학생 본인이 지금까지 이수한 것에서 그 값이 얼마인지 묻는다%s'
        % ('' if surely_mine else '. 졸업 기준의 비율도 함께 묻는다')
    )


def _must_next_term(asked):
    """'담학기가 3학년 1학긴데 그때 들을 전필은 몇개에요'"""
    q = asked.question
    if not (
        asked.as_rule
        and _NEXT_MUST.search(q)
        and {n for n, _i in asked.requirements} == {'전공필수'}
        and not re.search(r'수\s*있|편성|개설|열리|열려|표|교육\s*과정|규정|원래|보통|학번|최대|상한|최소', q)
    ):
        return False
    asked.sel['다음 학기 전필'] = True
    return asked.settle_alone(
        '이수 내역을 넣은 학생 본인이 아직 이수하지 않은 전공필수 가운데 다음 학기에 들을 과목이 무엇이고 몇 과목 몇 학점인지 묻는다'
    )


def _missed_on_time(asked):
    """'제때 못 들은 과목 뭐야?'"""
    if not asked.as_rule or not course_filters.missed_on_time(asked.question):
        return False
    return asked.settle_alone('이수 내역을 넣은 학생 본인이 권장·편성 학기에 맞춰 이수하지 못한 과목이 무엇인지 묻는다')


def _asks_only_values(asked):
    """규정으로 읽혔지만 규정을 묻는 말이 없는가. '어떻게 받았어'의 '어떻게'는 규정을 묻는 말로 치지 않는다."""
    q = asked.question
    without_how = re.sub(r'어떻게\s*(?:받|나왔)', ' ', q)
    return asked.as_rule and not (RULE_WORD.search(q) or NOT_HAD.search(q) or ABOUT_RULE.search(without_how))


def _grades_of_courses(asked):
    """'전필 성적만 쭉 보여줘'"""
    q = asked.question
    if (
        not _asks_only_values(asked)
        or not _SHOW_GRADE.search(q)
        or re.search(r'평점|등급|상대|절대|비율|언제|공시|발표|P\s*/\s*F', q)
    ):
        return False
    asked.sel['list_courses'] = False
    return asked.settle('이수 내역을 넣은 학생 본인이 이수한 그 과목들의 성적을 묻는다')


def _areas_have_credits(kg, question):
    """질문이 말한 묶음의 영역마다 규정이 학점 기준을 따로 정했는가. 묶음을 말하지 않았으면 None(모름)."""
    areas = [
        area
        for _name, requirement in requirement_rules.said_requirements(kg, question)
        for group in kg.sources(requirement, '요건')
        for area in kg.targets(group, '구성')
        if kg.nodes[area]['kind'] == '영역'
    ]
    if not areas:
        return None
    return any((kg.nodes[r]['attrs'] or {}).get('unit') == '학점' for area in areas for r in kg.targets(area, '요건'))


def _credits_by_area(asked):
    """'균형교양 영역별로 몇 학점이야?' — 영역마다의 학점 기준이 규정에 없을 때."""
    q = asked.question
    if not (
        _asks_only_values(asked)
        and _EACH_AREA.search(q)
        and '학점' in q
        and ASKS_VALUE.search(q)
        and _areas_have_credits(asked.kg, q) is False
    ):
        return False
    if asked.after_own or ME.search(q) or re.search(r'보여|들었|들은|이수했|채웠', q):
        return asked.settle('이수 내역을 넣은 학생 본인이 영역마다 몇 학점을 이수했는지 묻는다')
    return asked.settle('영역마다 정해진 이수 기준과, 이수 내역을 넣은 학생 본인이 영역마다 이수한 학점을 묻는다', BOTH)


def _filed_as(asked):
    """'자유선택은 뭐로 잡혀있어요?'"""
    q = asked.question
    if (
        not asked.as_rule
        or not _FILED_AS.search(q)
        or len(asked.requirements) != 1
        or not (re.search(r'(?:혀|돼|되어)\s*있|힌|혔|기록', q) or ME.search(q))
        or RULE_WORD.search(q)
        or NOT_HAD.search(q)
        or re.search(
            r'표|원문|편성|규정|교육\s*과정|타\s*(?:과|학과)|다른\s*(?:과|학과|전공)|면(?=\s|$)|넘|초과|교류|계절',
            q,
        )
    ):
        return False
    name, requirement = asked.requirements[0]
    asked.sel['nodes'] = [requirement]
    return asked.settle_alone(
        '이수 내역을 넣은 학생 본인이 이수한 과목 가운데 %s(으)로 잡혀 있는 과목이 무엇인지 묻는다' % name
    )


def _sum_of_lacking(asked):
    """'(남은 전필 뭐야?) 그거 다 합치면 몇 학점이야?', '(뭐 들어야 졸업요건 맞춰?) 저거 다 더한 거랑 같은 거야?'"""
    q, before = asked.question, str(asked.last_question)
    if not (
        asked.last_question
        and asked.after_own
        and asked.as_rule
        and _SUM_ALL.search(q)
        and re.search(r'부족|모자|남[은았]|더\s*들|들어야|채워야|채우|맞춰|맞추', before)
        and not asked.requirements
        and len(flat(q)) <= 30
    ):
        return False
    named = [(n, i) for n, i in requirement_rules.said_requirements(asked.kg, before) if n != '졸업학점']
    if len(named) == 1:
        requirement = named[0][1]
        reading = '바로 앞 질문 "%s"에 이어, 이수 내역을 넣은 학생 본인에게 남은(모자란) %s 학점을 모두 더하면 몇 학점인지 묻는다' % (
            before.strip(),
            named[0][0],
        )
    else:
        requirement = requirement_rules.requirement_table(asked.kg)['졸업학점']
        reading = '바로 앞 답에서 말한, 이수 내역을 넣은 학생 본인의 모자란 학점들을 모두 더한 값과 졸업학점에서 모자란 학점이 같은지 묻는다'
    asked.sel['nodes'] = [requirement]
    asked.clear_conditions([])
    return asked.settle_alone(reading)


def _more_room(asked):
    """'교양 앞으로 몇 학점까지 더 인정돼?'"""
    q = asked.question
    if (
        not asked.as_rule
        or not _ROOM.search(q)
        or not re.search(r'인정|반영|산입|들어가|쳐|더\s*들어도|더\s*들을\s*수|상한', q)
        or len(asked.requirements) != 1
        or NOT_HAD.search(re.sub(r'인정|돼|되|들을\s*수\s*있\S*|들어야\s*상한', ' ', q))
        or re.search(
            r'기준|규정|원래|최대(?!.{0,14}더\s*(?:들을|이수할|인정|딸))|상한(?!이|\S{0,2}\s*(?:까지|돼|되))|최소|신청|학기',
            q,
        )
    ):
        return False
    return asked.settle(
        '인정 상한과, 이수 내역을 넣은 학생 본인이 지금 이수한 학점에서 앞으로 몇 학점까지 더 인정되는지 묻는다', BOTH
    )


# 지금 듣는 과목
def _taking_now(asked):
    """'지금 듣는거 몇학점이지'"""
    q = asked.question
    if (
        not asked.taking
        or not asked.as_rule
        or not _NOW_ASK.search(q)
        or not (ASKS_VALUE.search(q) or ASKS_WHICH.search(q))
        or asked.says_rule
        or re.search(r'[1-4]\s*학년(?:이|은|들|생)', q)
    ):
        return False
    asked.sel['list_courses'] = False
    return asked.settle('이수 내역을 넣은 학생 본인이 지금 듣는(성적이 아직 없는) 과목을 묻는다')


def _whole_after_passing(asked):
    """'이번 학기 다 통과하면 졸업까지 몇 학점 남아?'"""
    q = asked.question
    if not asked.taking or not asked.as_rule or not combined_sums.asks_whole(q):
        return False
    return asked.settle_alone(
        '지금 듣는(성적이 아직 없는) 과목을 모두 통과한 뒤 이수 내역을 넣은 학생 본인의 %s 묻는다'
        % (
            '졸업까지 남은 학점이 몇 학점인지'
            if re.search(r'남|부족|모자|더\s*(?:들|채|이수|필요)', q)
            else '총 학점이 몇 학점이 되는지'
        )
    )


def _asks_rest(question):
    """총 학점이 아니라 남는 것이나 요건을 묻는가('다 통과하면 몇 학점 남아?')."""
    return re.search(r'남|부족|모자|더\s*들|몇\s*(?:과목|개|학기)|요건|평점|평균', question)


def _rest_after_passing(asked):
    """'다 통과하면 몇 과목 남아?'"""
    q = asked.question
    if not (
        asked.taking
        and _ALL_PASS.search(q)
        and _asks_rest(q)
        and asked.as_rule
        and (asked.after_own or not asked.requirements)
    ):
        return False
    return asked.settle(
        '지금 듣는(성적이 아직 없는) 과목을 모두 통과한 뒤 이수 내역을 넣은 학생 본인의 값(질문이 물은 것)을 묻는다'
    )


def _total_after_passing(asked):
    """'다 통과하면 총 몇 되는데'"""
    q = asked.question
    if not (
        asked.taking
        and not _asks_rest(q)
        and _ALL_PASS.search(q)
        and re.search(r'몇|얼마|총', q)
        and (asked.after_own or target(asked.sel) in (OWN, BOTH))
        and not asked.requirements
        and (asked.as_rule or '요건' in resolved(asked.sel) and '요건' not in q)
    ):
        return False
    return asked.settle(
        '지금 듣는(성적이 아직 없는) 과목을 모두 통과하면 이수 내역을 넣은 학생 본인의 총 학점이 몇 학점이 되는지 묻는다'
    )


# 앞 질문을 짧게 이은 말
def _checks_that(asked):
    """앞에서 말한 것을 이미 이수했다고 확인하는 짧은 말인가('나는 그거 들었잖아 그치')."""
    q = asked.question
    return (
        asked.last_question
        and target(asked.sel) in (RULE, OWN, BOTH)
        and _TOOK_CHECK.search(q)
        and _THAT.search(q)
        and len(flat(q)) <= 24
        and not RULE_WORD.search(q)
    )


def _rest_already_done(asked):
    """'그거 말고 나머지는 다 채웠지?'"""
    if not _checks_that(asked) or not re.search(
        r'(?:말고|빼고|제외|빼면|외에)\S{0,2}\s*(?:나머지|나머진|다른|전부|다\s)', asked.question
    ):
        return False
    asked.clear_conditions(None)
    return asked.settle(
        '바로 앞 질문 "%s"에서 말한 과목·요건 말고 나머지 졸업 요건을 이수 내역을 넣은 학생 본인이 모두 채웠는지 묻는다'
        % str(asked.last_question).strip()
    )


def _that_already_done(asked):
    """'나는 그거 들었잖아 그치'"""
    if not _checks_that(asked):
        return False
    kg, sel = asked.kg, asked.sel
    names = ' '.join(kg.nodes[i]['name'] for i in sel.get('nodes') or [] if i in kg.nodes)
    requirements = [i for name, ids in my_record.row_ids(kg).items() if len(name) >= 4 and name in names for i in ids]
    if requirements:
        sel['nodes'] = list(dict.fromkeys(requirements))
    asked.clear_conditions(None)
    not_taken = re.search(r'(?:안|못)\s*(?:들|이수|수강|채)', asked.question)
    return asked.settle(
        '바로 앞 질문 "%s"에서 말한 과목·요건을 이수 내역을 넣은 학생 본인이 이미 이수했는지 확인해 달라고 묻는다. %s'
        % (
            str(asked.last_question).strip(),
            (
                '이수했으면 그 과목 이름을 들어 이미 이수했다고, 아니면 아직 이수하지 않았다고 답한다'
                if not_taken
                else '이수했으면 그 과목 이름을 들어 그렇다고, 아니면 아니라고 답한다'
            ),
        )
    )


def _how_many_of(asked):
    """'(이번 학기 듣고 있는 거 목록) 전필은 몇개에요', '(기초교양 몇 학점 들었어?) 균형은 몇 학점?'"""
    kg, q, before = asked.kg, asked.question, asked.last_question
    if not (before and asked.after_own and asked.as_rule and len(flat(q)) <= 16 and not asked.says_rule):
        return False
    text = requirement_rules.spelled_text(kg, q)
    named = [n for n, _i in asked.requirements]
    groups = [n for n, _i in course_lists._kinds(text)]
    if not groups and re.search(r'자유\s*선택', text):
        groups = ['자유선택']

    def only_how_many(names):
        return any(re.fullmatch(_HOW_MANY_OF % r'\s*'.join(map(re.escape, name)), text) for name in names)

    if asked.taking and _NOW_ASK.search(str(before)) and len(groups) == 1 and only_how_many(groups):
        asked.sel['지금 듣는 것 가운데'] = groups[0]
        asked.sel['list_courses'] = False
        return asked.settle(
            '앞 질문 "%s"에 이어, 이수 내역을 넣은 학생 본인이 지금 듣는(성적이 아직 없는) 과목 가운데 %s 과목을 묻는다'
            % (str(before).strip(), groups[0])
        )
    if (
        len(named) == 1
        and only_how_many(named)
        and named[0] != '졸업학점'
        and named[0] not in [n for n, _i in requirement_rules.said_requirements(kg, before)]
    ):
        return asked.settle('앞 질문 "%s"에 이어, 이수 내역을 넣은 학생 본인의 값을 묻는다' % str(before).strip())
    return False


def without_mentions(sel, question):
    """질문에서 고르기가 찾은 이름을 뺀 나머지 글."""
    names = (str(m.get('언급') if isinstance(m, dict) else m) for m in sel.get('mentions') or [])
    for name in sorted(names, key=len, reverse=True):
        question = question.replace(name, ' ')
    return question


def _same_for_this(asked):
    """'(ai융합기초 들었는데 인정되는거야?) 글쓰기는'"""
    q, before = asked.question, asked.own_before
    if not asked.as_rule or not before or not picked_kinds(asked.kg, asked.sel) & REQUIREMENT_KINDS:
        return False
    rest = without_mentions(asked.sel, q)
    if (
        len(rest) >= len(q)
        or not OWN_SAID.search(before)
        or not re.fullmatch(
            r'\s*(?:(?:아|그리고|그럼|그러면|또)\s+)*(?:은|는|도|이랑|랑)?\s*(?:요|여)?[\s?.!~ㅋㅎㅠ]*', rest
        )
    ):
        return False
    if _MANY_TOOK.search(before):
        return asked.settle(
            '앞 질문 "%s"에 이어 이것은 어떤지 묻는다. 이 학생이 이 구분·영역을 몇 학점 이수했는지와 요건을 채웠는지(그 안에 비어 있는 영역이 있으면 그것까지)로 답한다'
            % str(before).strip(),
            BOTH,
        )
    return asked.settle(
        '앞 질문에 이어 이것은 어떤지 묻는다. 이 학생이 이 요건·영역을 채웠는지와 무엇으로 채웠는지로 답한다', BOTH
    )


# 차례대로 시도해 처음 맞는 규칙만 쓴다
RULES = (
    _fills_others,
    _if_filled,
    _all_counted,
    _only_more,
    _share_of_mine,
    _must_next_term,
    _missed_on_time,
    _grades_of_courses,
    _credits_by_area,
    _filed_as,
    _sum_of_lacking,
    _more_room,
    _taking_now,
    _whole_after_passing,
    _rest_after_passing,
    _total_after_passing,
    _rest_already_done,
    _that_already_done,
    _how_many_of,
    _same_for_this,
)


def read(kg, sel, state, question, own_before, last_target, last_question):
    """본인 기록을 물은 질문으로 고쳐 적었으면 True. 과목을 고른 질문과 다른 사람 이야기는 그대로 둔다."""
    if not valid(state) or sel.get('route') not in ANSWERABLE_ROUTES or OTHERS.search(question) or sel.get('courses'):
        return False
    asked = Asked(kg, sel, state, question, own_before, last_target, last_question)
    return any(rule(asked) for rule in RULES)
