"""성적표를 넣은 대화에서 고르기의 '질문 대상'과 풀이를 바로잡는다(own_scope).

고르기는 '제 기초교양 몇 학점이에요?'처럼 본인의 값을 물은 말을 규정으로 읽거나, 앞 질문의 조건을 이번 질문에 끌어오기도 한다.
여기서는 질문의 꼴이 분명할 때만 고쳐 적는다. 다시 듣는 과목은 retake_questions.py, 확인하는 말은 confirm_questions.py,
규정으로 읽힌 본인 질문은 misread_questions.py가 맡고, 나머지 꼴과 차례는 이 파일에 있다. 성적표가 없으면 아무것도 하지 않는다."""

import re
from dataclasses import dataclass

from ..rules import requirement_rules
from ..understanding import confirmation
from . import (
    confirm_questions,
    course_filters,
    course_lists,
    judging,
    misread_questions,
    previous_questions,
    retake_questions,
)
from .course_record_text import grade_of, passed
from .credits_left import ALL_OK, LEFT
from .grade_questions import GRADE
from .retaken_courses import TO_RETAKE
from .own_question_words import (
    ABOUT_RULE,
    ASKS_VALUE,
    ASKS_WHICH,
    ME,
    NOT_HAD,
    OTHERS,
    OWN_SAID,
    RULE_ASK,
    RULE_WORD,
)
from .question_target import (
    ANSWERABLE_ROUTES,
    BOTH,
    OWN,
    REQUIREMENT_KINDS,
    RULE,
    TARGET_KEY,
    about_me,
    change_reading,
    flat,
    judged,
    picked_kinds,
    read_as,
    resolved,
    target,
    valid,
)

# 잘못 적은 부사 '않'(바로 뒤에 동사가 온다): '내가 않들은거'
_MISSPELLED_NOT = re.compile(r'않(?=\s*(?:들|듣|한|했|하|할|해|함|받|된|됐|됨|되|될|돼|채|배|열리|열려|열렸|남))')

# 본인 기록을 묻는 꼴
# 'B0 받은 과목', '전공으로 들어간 거'
_HAD = re.compile(
    r'(?:들은|들었던|받은|받았던|이수한|수강한|나온|뜬|맞은|채운|로\s*(?:들어간|잡힌|찍힌|처리된|분류된))\s*(?:(?:전공|교양|전필|전선|기교|균교|확교|기초|균형|확대|필수|선택)\S*\s*){0,2}(?:과목|거|것|게|건|수업|(?:전공|교양|전필|전선|기교|균교|확교)(?=\s*(?:뭐|뭔|있|몇|알려|보여|말해|목록)))'
)
# '로드맵에 나온 과목', '전공필수로 분류된 과목' — 성적을 말하지 않았으면 편성표 이야기일 수 있다
_LOOSE_HAD = re.compile(r'(?<![+0가-힣A-Fa-f])\s*나온\s|로\s*분류된\s')
# '뭐로 채웠지', '몇 과목 들었어'
_HAD_WHAT = re.compile(
    r'(?:뭐|뭘|무슨|어떤|몇)\S*\s*(?:\S+\s*){0,2}?(?:들었|이수했|수강했|땄|받았|채웠|때웠)(?!어야|으면|어도)'
)
# '내 자선 과목 뭐뭐야', '성적표에 있는 전필 알려줘'
_MY_LIST = re.compile(
    r'(?:성적표|이수\s*내역|이수표)(?:에|에서|상에?)?\s*(?:있는|나온|적힌|올라온|찍힌|들어\s*있는|나와\s*있는)\s+[^?]{0,16}?(?:과목|수업|전필|전선|교양|거|것)(?![가-힣]*\s*(?:아닌|말고))[^?]{0,10}?(?:뭐|뭔|무엇|목록|알려|보여|말해|몇|정리|적어)|'
    r'(?<![가-힣])(?:내|제|나의|저의)\s+[^\s?]{1,12}(?:\s+(?:필수|선택|교양|학점))?\s*(?:과목|수업|강의)(?:들)?\S{0,2}\s*(?:들은\s*(?:거|것)\S{0,2}\s*)?(?:뭐|뭔|무엇|어떤|목록|리스트|다\s*(?:알려|보여)|전부|싹|알려|보여|말해|몇)'
)
# '이산수학 몇 점이야?'
_SCORE = re.compile(r'(?<![가-힣])몇\s*점(?!\s*(?:이상|넘|만점|짜리))')
# 이미 들었다고 말하고 학점을 묻는 말, 그리고 풀이가 그것을 가정으로 옮긴 꼴
_TOOK_ASK = re.compile(
    r'(?:들었|이수했|수강했|땄)(?:는데|고|거든|어서?|으니까?|음|습니다|어요)[^?]{0,40}(?:몇\s*학점|얼마)'
)
_AS_IF = re.compile(r'(?:이수|수강)(?:했을\s*때|한\s*경우|하면|했다면)|들(?:었을\s*때|은\s*경우|으면|었다면)')
# 물음 앞에 붙은 자기소개('저 3학년인데 …')
_ABOUT_ME = re.compile(
    r'(?<![가-힣])(?:나|난|저|전|내가|제가|나는|저는)\s*[^?]{0,20}?(?:인데요?|는데요?|거든요?|이고|이라서?|니까)(?:[\s,]+)'
)
# 요건 이름을 바로 꾸미는 '제·내·나'
_MY_NAME = re.compile(
    r'(?<![가-힣A-Za-z])(?:나|난|내|내가|나는|저|저는|제|제가|저도|나도|저의|나의|지금|현재)\s+(?:(?:지금|현재|이번에|그럼|총|전체|여태|그냥)\s+)?(?:전공|교양|전필|전선|기교|균교|확교|기초|균형|확대|졸업|학점|잔여|자유|이수|취득|총)'
)
_MY_TOOK = re.compile(
    r'(?<![가-힣])(?:지금까지|현재까지|여태까지|여태)|들은|들었|이수한|이수했|채웠|채운|땄|딴\s|남은|남았|부족|모자'
)
_SUM_OF = re.compile(r'더하면|더해서|합치면|합쳐|합하면|합해서|합계')
# 앞 질문에 이어 요건 이름만 바꾼 말('총학점도 알려줘') — %s에 요건 이름을 넣는다
_ALSO = r'\s*(?:아\s*|그리고\s*|그럼\s*|그러면\s*|또\s*|이번엔\s*|이번에는\s*|이번엔\s*|다음은\s*)*%s(?:\s*쪽)?(?:은|는|도|이랑|랑)?(?:요|이요|여|이여|용)?\s*(?:좀\s*)?(?:알려\s*줘|알려\s*주세요|말해\s*줘|말해\s*주세요|보여\s*줘|보여\s*주세요|궁금해?요?|어때|어떤데|얼마\S{0,3}|몇\s*(?:학점)?(?:이야|이에요|예요|인데|이지|이죠|이니|임|인가요|인지|이나)?)?(?:요)?[\s?.!~ㅋㅎㅠ]*$'

# 앞 대화와 가정
# 이름만 말한 질문('대학영어1은')
_NAME_ONLY = re.compile(
    r'\s*(?:(?:그럼|그러면|그리고|아|또)\s+)*[^\s?]{1,14}(?:은|는|도|이랑|랑)\s*(?:요|여)?[\s?.!~]*'
)
# 제 기록과 상관없이 달라고 한 말
_REGARDLESS = re.compile(
    r'(?:들었는지|들은\s*(?:거|것|건|지)|이수했는지|이수\s*여부|(?<![가-힣])(?:내|제|나의|저의)\s*(?:기록|성적표|성적|이수\s*내역))\S{0,3}\s*(?:상관|관계)\s*없'
)
# 그 말을 뺀 나머지가 여전히 본인의 값·목록을 묻는가
_STILL_MINE = re.compile(
    r'(?<![가-힣])(?:내|제|나의|저의|나|저|나는|저는|난|내가|제가|나한테|저한테)\s+(?:\S+\s+){0,3}?\S*(?:몇|얼마|남|부족|모자|들은|이수한|안\s*들|못\s*들|채웠|채운)|(?:안|못)\s*(?:들은|채운)|남은|빠진|채웠(?:는지|나|어|지)|졸업\s*(?:가능|되|돼|할\s*수)'
)
# '지금까지 딴 학점'
_SO_FAR = re.compile(
    r'(?:지금까지|현재까지|여태(?:까지|껏)?|이제까지)\s*(?:내가\s*|제가\s*)?(?:딴|들은|이수한|취득한|받은)\s*(?:학점|거|것|게|과목|수업)'
)
# 풀이의 앞머리에 붙은 가정: '이번 학기 과목을 모두 통과하면', '…를 이수한 상태에서'
_IF_ALL = re.compile(
    r'^\s*(?:이번\s*학기|지금\s*(?:듣는|수강)|현재\s*수강|수강\s*중인)[^,?.]{0,24}?(?:통과|패스|합격|이수|취득)[^,?.]{0,12}?(?:할\s*때|했을\s*때|할\s*경우|하면|한다면|\s시|때)\s*,?\s*'
)
_IF_TOOK = re.compile(
    r'^\s*[^?.]{2,80}?(?:을|를|까지)?\s*(?:모두|다|전부|더)?\s*(?:들은|이수한|수강한)\s*상태(?:에서|로)\s*,?\s*'
)
# 이번 질문도 그 가정을 이어 말하는가
_SAID_IF = re.compile(
    r'면|통과|패스|붙|끝나|끝내|다\s*들|나오|가정|치고|까지\s*(?:하|들)|그럼|그러|그때|거기|그\s*중|이번\s*학기|듣는'
)
_THAT_IF = re.compile(
    r'그럼|그러|그거|그것|그때|거기|여기서|그\s*(?:뒤|다음|과목|상태|두|둘|중)|이거|이것|저거|들은\s*상태|상태에서'
)
# 무엇의 수인지 말하지 않은 '몇'
_BARE_MANY = re.compile(r'몇\s*(?:(?:이|임|인|야|였|됨|돼|되)\S{0,4})?[\s?.!~ㅋㅎㅠ]*$')


def fixed_spelling(question):
    """규칙이 읽을 질문. 작성 모델에는 학생이 쓴 글을 그대로 준다."""
    return _MISSPELLED_NOT.sub('안', str(question or ''))


# 본인 기록으로 고쳐 읽는 꼴. 맞으면 고쳐 적고 True
def _grade_of_course(kg, sel, state, question):
    """'이산수학 몇 점이야?' — 학점 수가 아니라 받은 성적."""
    if not (
        target(sel) == RULE
        and sel.get('route') in ANSWERABLE_ROUTES
        and len(sel.get('courses') or []) == 1
        and sel['courses'][0] in kg.courses
        and _SCORE.search(question)
        and not OTHERS.search(question)
        and not re.search(r'기준|토익|면제|공인|평점|평균|만점|점수|필요|해야|규정', question)
    ):
        return False
    name = kg.courses[sel['courses'][0]]['name']
    if not any(flat(c.get('과목명')) == flat(name) for c in state['transcript'].get('courses') or []):
        return False
    read_as(
        sel,
        '%s — 이수 내역을 넣은 학생 본인이 %s에서 받은 성적이 무엇인지 묻는다(학점 수가 아님)'
        % (question.strip(), name),
    )
    return True


def _about_curriculum(question, last_target):
    """'로드맵에 나온 과목'처럼 내가 들은 과목이 아니라 편성표의 과목을 물은 말인가."""
    if not _LOOSE_HAD.search(question) or re.search(
        r'(?<![가-힣])(?:내|제|나|저|내가|제가|나는|저는)(?=\s)|성적|이수\s*내역|받은|들은|이수한|[A-D][+0]|(?<![A-Za-z])[A-DFPW]\s*나온',
        question,
    ):
        return False
    return last_target not in (OWN, BOTH) or re.search(
        r'로\s*분류된|로드맵|표|원문|편성|권장|추천|배분|규정|안내', question
    )


def _courses_i_took(kg, sel, question, last_target):
    """'B0 받은 과목 뭐 있어?' — 편성표가 아니라 이 학생이 들은 과목."""
    if (
        target(sel) != RULE
        or not (_HAD.search(question) and ASKS_WHICH.search(question) or _HAD_WHAT.search(question))
        or NOT_HAD.search(question)
        or OTHERS.search(question)
        or _about_curriculum(question, last_target)
        or ABOUT_RULE.search(question)
        or sel.get('route') not in ANSWERABLE_ROUTES
    ):
        return False
    read_as(sel, '%s — 이수 내역을 넣은 학생 본인의 기록을 묻는다' % question.strip())
    sel['list_courses'] = False
    sel['nodes'] = [  # 질문이 이름을 말하지 않은 영역은 뺀다
        n
        for n in sel.get('nodes') or []
        if (kg.nodes.get(n) or {}).get('kind') != '영역' or flat(kg.nodes[n]['name']) in flat(question)
    ]
    if not sel.get('물은 것'):
        sel['물은 것'] = [{'연산': '과목 목록', '항목': '과목', '과목 언급': None, '가정': None}]
    return True


def _my_courses_of(kg, sel, question):
    """'내 자선 과목 뭐뭐야'"""
    if not (
        target(sel) == RULE
        and not sel.get('courses')
        and _MY_LIST.search(question)
        and not NOT_HAD.search(question)
        and not RULE_WORD.search(question)
        and not ABOUT_RULE.search(question)
        and sel.get('route') in ANSWERABLE_ROUTES
        and picked_kinds(kg, sel) & {'요건', '영역', '과목 묶음', '규정'}
    ):
        return False
    not_yet = re.search(r'남|부족|모자|빠[졌진뜨뜬트]|(?:안|못)\s*들|더\s*들|들을|들어야', question)
    read_as(
        sel,
        '%s — 이수 내역을 넣은 학생 본인%s 묻는다'
        % (question.strip(), '에게 아직 남은(이수하지 않은) 것을' if not_yet else '이 이수한 그 과목들을'),
    )
    sel['list_courses'] = False
    named = [i for _name, i in requirement_rules.said_requirements(kg, question)]
    if named:
        sel['nodes'] = list(dict.fromkeys(named))
    return True


def _same_for_course(sel, question, before):
    """'(대학영어2 F 받았는데 재수강하면 돼?) 이산수학은?' — 과목 소개가 아니라 앞 질문의 물음을 그 과목에 잇는다."""
    reading = resolved(sel)
    if not (
        not OTHERS.search(question)
        and target(sel) in (RULE, OWN, BOTH)
        and re.search(r'에\s*대해|에\s*대한|무엇인지|정보', reading)
        and not re.search(r'학생|이수|들었|들은|성적|기록|통과|채|인정', reading)
        and sel.get('route') in ('LOOKUP', 'PERSONAL', 'CLARIFY')
        and 0 < len(sel.get('courses') or []) <= 3
        and before
        and (OWN_SAID.search(before) or ME.search(before))
        and re.search(r'학점|성적|인정|졸업|요건|재수강|이수|들었|[A-DF][+0]|F|W', before)
    ):
        return False
    rest = misread_questions.without_mentions(sel, question)
    if len(rest) >= len(question) or not re.fullmatch(
        r'\s*(?:(?:아|그리고|그럼|그러면|또)\s+)*(?:[A-DFWPSU][+0]?)?\s*(?:은|는|도|이랑|랑)?\s*(?:요|여)?[\s?.!~ㅋㅎㅠ]*',
        rest,
    ):
        return False
    taken_twice = re.search(r'재수강|두\s*번|중복|다시\s*(?:들|이수|수강)', str(before))
    read_as(
        sel,
        '%s — 앞 질문 "%s"에 이어 이 과목은 어떤지 묻는다. 이 학생이 이 과목을 들었는지·성적·학점이나 요건에 들어가는지로 답한다%s'
        % (
            question.strip(),
            str(before).strip(),
            (
                '. 이 과목을 여러 번 들었으면 어느 기록이 지워지고 어느 기록만 학점에 들어가는지도 답한다'
                if taken_twice
                else ''
            ),
        ),
        BOTH if target(sel) == RULE else target(sel),
    )
    return True


def _total_after_course(kg, sel, question):
    """'데이타통신 들었는데 전필 몇 학점이야?' — 이미 들은 과목을 말한 것이지 가정이 아니다."""
    asked = _TOOK_ASK.search(question)
    if not (
        (target(sel) == RULE or about_me(sel) and _AS_IF.search(resolved(sel)))
        and sel.get('courses')
        and asked
        and not RULE_WORD.search(question)
        and not NOT_HAD.search(question)
        and requirement_rules.said_requirements(kg, question[asked.start() :])
    ):
        return False
    read_as(sel, '%s — 이수 내역을 넣은 학생 본인의 값을 묻는다' % question.strip())
    return True


def _other_requirement(kg, sel, question, before):
    """'(전필 지금 몇학점이지) 총학점도 알려줘' — 앞 질문이 본인 값이고 이번에는 요건 이름만 바꿨다."""
    if not (
        before
        and (OWN_SAID.search(before) or ME.search(before) and ASKS_VALUE.search(before))
        and (not RULE_WORD.search(before) or re.search(r'더|남|부족|모자', before))
    ):
        return False
    named = requirement_rules.said_requirements(kg, question)
    if len(named) > 1 or re.search(r'몇\s*학점|얼마', question) and re.search(r'졸업\s*학점', question):
        return False
    text = requirement_rules.spelled_text(kg, question)
    names = [name if '\\' in name else re.escape(name) for name, _i in named] + ['총\\s*학점', '졸업\\s*학점']
    if not any(re.match(_ALSO % r'(?:%s)(?:\s*학점)?' % name, text) for name in names):
        return False
    read_as(
        sel,
        '%s — 앞 질문 "%s"에 이어, 이수 내역을 넣은 학생 본인의 값을 묻는다' % (question.strip(), str(before).strip()),
    )
    return True


def _my_value_of(kg, sel, question, before, last_target):
    """'제 기초교양 몇학점이에요?', '기초교양 균형교양 두 개 더하면 몇학점이에요', '전공필수 다 들으면 총학점 얼마야?'"""
    if (
        target(sel) != RULE
        or sel.get('courses')
        or not picked_kinds(kg, sel) & REQUIREMENT_KINDS
        or OTHERS.search(question)
    ):
        return
    after_own_or_first = last_target in (None, OWN, BOTH)
    without_intro = _ABOUT_ME.sub(' ', question)
    mine = (
        (_MY_NAME.search(without_intro) or ME.search(without_intro) and _MY_TOOK.search(without_intro))
        and ASKS_VALUE.search(without_intro)
        and not (RULE_WORD.search(question) and not re.search(r'더|남|부족|모자', question))
    )
    if not mine and _other_requirement(kg, sel, question, before):
        return
    summed = (
        after_own_or_first
        and _SUM_OF.search(question)
        and ASKS_VALUE.search(question)
        and not RULE_WORD.search(question)
        and not NOT_HAD.search(question)
        and not re.search(r'편성|개설|소계|이론|실기|시수|표', question)
    )
    all_must = (
        after_own_or_first
        and course_lists._ALL_MUST.search(question)
        and '학점' in question
        and not RULE_WORD.search(question)
    )
    if not (mine or summed or all_must):
        return
    if mine or last_target in (OWN, BOTH) or all_must and re.search(r'총|전체|합', question):
        read_as(sel, '%s — 이수 내역을 넣은 학생 본인의 값을 묻는다' % question.strip())
    else:  # 합이나 '다 들으면'만으로는 규정의 합인지 본인 값인지 알 수 없어 규정의 근거도 남긴다
        sel[TARGET_KEY] = BOTH
        sel['대상을 본인 기록으로'] = True


def _drop_old_supposition(sel, question):
    """'(영어에 2학점만 더 들으면 돼?) 지금까지 딴 학점 다 인정되면 졸업까지 얼마나 더 들어야 돼?' — 앞 질문에서 가정한 과목을 거둔다."""
    supposed = [
        asked['가정']
        for asked in sel.get('물은 것') or []
        if isinstance(asked, dict) and any((asked.get('가정') or {}).get(k) for k in ('더할 과목', '뺄 과목', '학점'))
    ]
    if (
        not supposed
        or not about_me(sel)
        or sel.get('route') not in ANSWERABLE_ROUTES
        or not _SO_FAR.search(question)
        or not ALL_OK.search(question)
        or not (
            LEFT.search(question) or re.search(r'(?:얼마|얼만|몇)', question) and re.search(r'졸업|남|더', question)
        )
        or OTHERS.search(question)
    ):
        return
    spoken = flat(question)
    courses = [c for one in supposed for k in ('더할 과목', '뺄 과목') for c in one.get(k) or [] if isinstance(c, str)]
    if any(flat(c) and flat(c) in spoken for c in courses):  # 이번 질문도 그 과목을 말한다
        return
    sel.update(
        {
            'courses': [],
            'nodes': [],
            'cypher': None,
            'list_courses': False,
            'conditions': [],
            'numbers': [],
            '물은 것': [],
        }
    )
    change_reading(
        sel,
        '%s — 이수 내역을 넣은 학생 본인이 지금까지 이수한 학점으로 졸업까지 몇 학점을 더 들어야 하는지 묻는다(앞 질문에서 가정한 과목은 넣지 않음)'
        % question.strip(),
    )


def _wants_without_record(sel, question):
    """'3학년 2학기에 전공 뭐뭐 열리는지 전체로 보여줘 내가 들었는지는 상관없고'"""
    found = _REGARDLESS.search(question) if target(sel) == RULE else None
    if not found:
        return False
    head = re.sub(r'(?<![가-힣])(?:내가|제가|나|저|난|전|나는|저는)\s*$', ' ', question[: found.start()])
    return not _STILL_MINE.search(head + ' ' + question[found.end() :])


def _settle_target(kg, sel, state, question, previous):
    """질문 대상과 풀이를 고쳐 적는 규칙을 차례대로 시도해 처음 맞는 것만 쓴다."""
    if _wants_without_record(sel, question):
        return
    before, last_target = previous.question, previous.target
    own_before = before if last_target in (None, OWN, BOTH) else ''
    _drop_old_supposition(sel, question)
    (
        retake_questions.read(kg, sel, state, question, last_target, own_before)
        or confirm_questions.read(kg, sel, state, question, before)
        or misread_questions.read(kg, sel, state, question, own_before, last_target, before)
        or _grade_of_course(kg, sel, state, question)
        or _courses_i_took(kg, sel, question, last_target)
        or _my_courses_of(kg, sel, question)
        or _same_for_course(sel, question, own_before)
        or _total_after_course(kg, sel, question)
        or _my_value_of(kg, sel, question, own_before, last_target)
    )


# 대상을 정한 뒤 고른 항목과 풀이를 다듬는 일
def _earlier_cohort_rules(kg, sel, state, question):
    """이전 학번 학생이 자료 연도의 교육과정으로 졸업·적용이 되는지 물으면 이전 학번에게 정해진 규정을 고른 것으로 잇는다."""
    own, year = state['transcript'].get('admission_year'), kg.curriculum.get('연도')
    if (
        type(own) is not int
        or not str(year).isdigit()
        or own >= int(year)
        or target(sel) not in (OWN, BOTH, RULE)
        or sel.get('route') not in ANSWERABLE_ROUTES
        or OTHERS.search(question)
    ):
        return
    names_curriculum = re.search(
        r'(?:(?<!\d)(?:%s)?%s\s*(?:학번|학년도|년도|년)?\s*(?:의\s*)?|(?:새|새로운|신|바뀐|올해|최신)\s*)(?:교육\s*과정|커리큘럼|기준|규정|(?:졸업\s*)?요건)'
        % (str(year)[:2], str(year)[2:]),
        question,
    )
    if not names_curriculum or not re.search(
        r'졸업|적용|바꾸|바꿀|바꿔|갈아|따라|따르|맞춰|맞추|가능|되나|돼|될|할\s*수|해도', question
    ):
        return
    prior = kg.by_role('prior_students')
    names = {n for s in (confirmation._student_rules(kg, prior)[0] if prior else []) for n in s.get('_규정') or []}
    rules = [i for i, node in kg.nodes.items() if node['name'] in names]
    if (
        not rules
        or set(rules) & set(sel.get('nodes') or [])
        or re.search(r'비교|견주|대충|기준으로\s*(?:보|치|계산|따지)|복학|전과|편입|재입학', question)
    ):
        return
    sel['nodes'] = list(dict.fromkeys(rules + list(sel.get('nodes') or [])))
    sel['이전 학번 규정'] = rules
    if target(sel) != RULE:
        change_reading(
            sel,
            '%s — %s학번인 이 학생이 %s 교육과정을 적용받을 수 있는지 묻는다' % (question.strip(), own, year),
        )


def _split_supposition(sel, question):
    """'(이번학기꺼 다 패스하면?) 균형교양 영역은 몇개 채웠는데' — 앞 질문의 가정이 풀이에 남아 있으면 지금 값과 통과한 뒤의 값을 함께 묻는 것으로 적는다.
    '…를 이수한 상태에서'라는 전제는 이번 질문이 말하지 않았으면 뺀다."""
    reading = resolved(sel)
    taken = _IF_TOOK.match(reading)
    if taken and not _THAT_IF.search(question) and len(reading) - taken.end() >= 8:
        words = re.findall(r'[가-힣A-Za-z]{2,}|\d+', taken.group(0))
        said_too = any(
            w[:3] in flat(question) for w in words if not re.match(r'모두|전부|이수|수강|들은|상태|학점|과목|추가', w)
        )
        asks_result = '면' not in question and re.search(
            r'(?:몇|얼마)\s*(?:학점|과목|개)?\S{0,2}\s*(?:돼|되|됨|될|나와)', question
        )
        if not said_too and not asks_result:
            sel['풀이에서 나눈 가정'] = {'앞': reading}
            sel['question_resolved'] = reading[taken.end() :].strip()
            return
    passing = _IF_ALL.match(reading)
    if not passing or _SAID_IF.search(question) or RULE_ASK.search(question) or len(reading) - passing.end() < 6:
        return
    sel['풀이에서 나눈 가정'] = {'앞': reading}
    sel['question_resolved'] = (
        '%s — 지금까지 이수한 것으로는 어떤지 먼저, 이번 학기 과목을 모두 통과하면 어떻게 되는지 그다음에'
        % re.sub(
            r'(?:을|를)?\s*(?:묻는다|묻습니다|묻는\s*(?:것|질문)\S*|묻고\s*있\S*)\s*\.?\s*$',
            '',
            reading[passing.end() :],
        ).strip()
    )


def _credits_not_courses(kg, sel, question):
    """'균교 총 몇이었지' — 무엇의 수인지 말하지 않았는데 풀이가 과목 수로 읽었으면 학점도 함께."""
    if (
        re.search(r'몇\s*과목', resolved(sel))
        and _BARE_MANY.search(question)
        and not re.search(r'과목|개|학기|번|수업', question)
        and len(requirement_rules.said_requirements(kg, question)) == 1
    ):
        sel['question_resolved'] = re.sub(r'몇\s*과목', '몇 학점(그리고 몇 과목)', sel['question_resolved'], count=1)


def _filed_not_name(sel, question):
    """'내 성적표엔 그거 뭐로 찍혀있어' — 과목 이름이 아니라 이수구분을 물은 것."""
    if (
        '과목명' in resolved(sel)
        and course_filters._PRINTED.search(question)
        and not re.search(r'이름|과목명|명칭', question)
    ):
        sel['question_resolved'] = re.sub(
            r'(?:어떤|무슨)\s*과목명(?:으로|이)?', '어떤 이수구분으로', sel['question_resolved']
        )


def _whole_term(kg, sel, question, before):
    """'(전필 성적만 쭉 보여줘) 저번학기 이수학점 얼마였지' — 앞 질문의 구분으로 좁혀 읽은 것을 전체로 되돌린다."""
    # '(지난 학기 교양 이수학점 얼마야?) 1학년 때 이수학점은?'은 구분을 그대로 잇는다
    same_part = (
        '학점' in before
        and course_filters.dated(before)
        and requirement_rules.said_requirements(kg, before)
        and not re.search(r'총|전체|취득|모두|다\s*해서', question)
    )
    if (
        not course_filters.whole_term(question)
        or same_part
        or requirement_rules.said_requirements(kg, question)
        or all(name == '졸업학점' for name, _i in requirement_rules.said_requirements(kg, resolved(sel)))
    ):
        return
    change_reading(
        sel, '%s — 이수 내역을 넣은 학생 본인의 값을 묻는다(앞 질문의 구분으로 좁히지 않은 전체)' % question.strip()
    )
    sel['nodes'] = [i for i in sel.get('nodes') or [] if (kg.nodes.get(i) or {}).get('kind') not in REQUIREMENT_KINDS]
    sel['conditions'] = []
    sel['numbers'] = []
    sel['cypher'] = None


def _groups_by_name(kg, sel, question):
    """'남은 권장과목은 뭐예요' — 고르기가 항목을 고르지 않았으면 질문이 말한 묶음을 이름으로 잇는다."""
    if sel.get('route') not in ANSWERABLE_ROUTES or sel.get('courses') or picked_kinds(kg, sel) & REQUIREMENT_KINDS:
        return
    named = requirement_rules.said_groups(kg, question)
    if named:
        sel['nodes'] = list(dict.fromkeys(named + list(sel.get('nodes') or [])))
        sel['list_courses'] = False
        sel['이름으로 이은 묶음'] = named


def _says_other_major(kg, said):
    """대화에서 이 교육과정에 적용되지 않는 전공유형(부전공·복수전공·연계전공·융합전공, 줄임말 '복전')을 말했는가. 부르는 말은 그래프에서 읽는다.
    띄어 쓴 꼴과 줄임말은 낱말이 시작하는 자리에서만 본다('전부 전공인가요'가 '부전공'에 걸리지 않게)."""
    text = ' '.join(map(str, said or []))
    names = {
        flat(fact.get('value'))
        for i, node in kg.nodes.items()
        if node['kind'] == '전공유형' and not kg.applies(i)
        for fact in node.get('facts') or []
        if fact.get('label') == '표의 이수유형'
    } - {''}
    if any(name in text or re.search(r'(?<![가-힣])' + r'\s*'.join(map(re.escape, name)), text) for name in names):
        return True
    short = [name[0] + name[2] for name in names if len(name) == 4]
    return any(re.search(r'(?<![가-힣])' + re.escape(name), text) for name in short)


def _bring_into_scope(kg, sel, said):
    """본인 기록을 물었는데 고르기가 '범위 밖'으로 보낸 질문은 본인 값으로 답한다. 다른 전공유형의 학생이라고 말했으면 그대로 둔다."""
    if sel.get('route') != 'OUT_OF_SCOPE' or not about_me(sel):
        return
    if _says_other_major(kg, said) or any(
        kg.nodes[i]['kind'] == '전공유형' and not kg.applies(i) for i in sel.get('nodes') or [] if i in kg.nodes
    ):
        return
    sel['route_from'] = 'OUT_OF_SCOPE'
    sel['route'] = 'LOOKUP' if sel.get('nodes') or sel.get('courses') else 'PERSONAL'


@dataclass
class Previous:
    """이번 질문이 이어 받을 앞 질문."""

    question: str  # 없으면 빈 글
    target: str | None  # 바로 앞 질문의 최종 대상
    picked: list | None = None  # 바로 앞 질문에서 고른 [항목, 과목]


def _previous_question(kg, said, conversation_id):
    """이름만 말한 짧은 질문('대학영어1은')은 건너뛰고 그 앞의 질문을 이어 받는다."""
    question = said[-1]
    earlier = [x for x in said[:-1][-3:] if x.strip()]
    while (
        len(earlier) > 1
        and len(re.sub(r'\s', '', earlier[-1])) <= 8
        and not (OWN_SAID.search(earlier[-1]) or ME.search(earlier[-1]))
    ):
        earlier.pop()
    before = earlier[-1] if earlier else ''

    rows = previous_questions.settled(conversation_id, len(said))
    if not rows or rows[-1].turn != len(said) - 1:
        return Previous(before, None)
    last = rows[-1]
    picked = [list(last.nodes), list(last.courses)]
    if last.target in (OWN, BOTH):
        while len(rows) > 1 and _NAME_ONLY.fullmatch(rows[-1].question) and rows[-2].target in (OWN, BOTH):
            rows.pop()
        return Previous(rows[-1].question, last.target, picked if rows[-1] is last else None)
    # '나 교양 몇학점 들었지 → 넘은건 그냥 날라가는거? → 균형은': 사이의 짧은 규정 질문을 건너 본인 질문을 이어 받는다
    own = rows[-2] if len(rows) > 1 else None
    if (
        last.target == RULE
        and own
        and _NAME_ONLY.fullmatch(question)
        and own.target in (OWN, BOTH)
        and own.turn == last.turn - 1
        and OWN_SAID.search(own.question)
        and len(re.sub(r'\s', '', last.question)) <= 16
        and not requirement_rules.said_requirements(kg, last.question)
    ):
        return Previous(own.question, own.target, picked)
    return Previous(before, last.target, picked)


def own_scope(kg, sel, state, said, conversation_id=None):
    """성적표가 있는 대화의 질문 대상·풀이·고른 항목을 바로잡는다. said: 학생이 한 말 전부(마지막이 이번 질문)."""
    if not valid(state):
        return
    said = [fixed_spelling(x) for x in said or ['']]
    question = said[-1]
    previous = _previous_question(kg, said, conversation_id)
    if any(p.search(question) for p in (TO_RETAKE, retake_questions.MISSED, retake_questions.STILL_MISSED)):
        sel['다시 들을 성적'] = retake_questions.graded(said)
    _settle_target(kg, sel, state, question, previous)
    _earlier_cohort_rules(kg, sel, state, question)
    if about_me(sel):
        if len(said) > 1:
            _split_supposition(sel, question)
        _credits_not_courses(kg, sel, question)
        _filed_not_name(sel, question)
        if len(said) > 1:
            _whole_term(kg, sel, question, said[-2])
        _groups_by_name(kg, sel, question)
    elif (
        sel.get('route') == 'LOOKUP'
        and target(sel) == RULE
        and any(previous.picked or [])
        and not any(sel.get(k) for k in ('nodes', 'courses', 'cypher', 'list_courses'))
    ):  # '(교양 45학점 …) 성적에서는 빠지나요?' — 아무것도 고르지 않았으면 앞 질문에서 고른 것을 잇는다(carry)
        sel['앞 질문에서 고른 항목'] = previous.picked
    _bring_into_scope(kg, sel, said)


def carry(sel):
    """아무것도 고르지 않고 이어 물은 질문에 앞 질문에서 고른 항목을 더한다. 이름과 풀이로 빈 고르기를 채운 뒤에 부른다."""
    previous = sel.get('앞 질문에서 고른 항목')
    if previous and sel.get('route') == 'LOOKUP' and not sel.get('cypher'):
        for key, ids in zip(('nodes', 'courses'), previous):
            sel[key] = list(dict.fromkeys(list(sel.get(key) or []) + ids))


def resolved_courses(kg, sel, state):
    """'캡스톤2는요?' — 고르기가 질문 풀이에는 과목 이름을 적고 고른 과목에는 넣지 않았으면 잇는다(셋까지, 긴 이름부터)."""
    if not valid(state) or not about_me(sel) or sel.get('route') not in ('LOOKUP', 'PERSONAL'):
        return
    text, picked = flat(sel.get('question_resolved')), list(sel.get('courses') or [])
    names = [(flat(node['name']), code) for code, node in kg.courses.items()]
    found = []
    for name, code in sorted((x for x in names if len(x[0]) >= 4), key=lambda x: -len(x[0])):
        if name not in text:
            continue
        text = text.replace(name, '|')
        if code not in picked:
            found.append(code)
    if 0 < len(found) <= 3:
        sel['courses'] = picked + found
        sel['풀이의 과목을 이음'] = found


def _retake_rules(kg):
    """재수강을 정한 규정과, 같은 주제의 재수강·중복 계산 규정."""
    rules = [
        i
        for i, claims in kg.claims.items()
        if kg.nodes[i]['kind'] == '규정'
        and any(c['대상'][0] == i and c['관계'] == '재수강 가능' and c['값'] is True for c in claims)
    ]
    related = [
        other
        for i in rules
        for other in kg.targets(i, '같은 주제') + kg.sources(i, '같은 주제')
        if other not in rules
        and any(c['대상'][0] == other and c['관계'] in ('재수강 가능', '중복 계산') for c in kg.claims.get(other) or [])
    ]
    return rules + related


def _failed_with(kg, state, grades):
    """그 성적을 받고 아직 학점을 얻지 못한 과목의 학수번호."""
    _result, courses = judged(kg, state)
    done = {c.get('학수번호') for c in courses if passed(c)}
    code = {node['attrs'].get('code'): i for i, node in kg.courses.items()}
    return list(
        dict.fromkeys(
            code[c['학수번호']]
            for c in courses
            if grade_of(c) in grades and c.get('학수번호') in code and c['학수번호'] not in done
        )
    )


def retaking(kg, sel, state, utterance):
    """'F 받은 과목 다음 학기에 다시 들을 수 있어?' — 고르기가 아무것도 고르지 않고 '근거 없음'으로 두었으면 재수강 규정을 고른 것으로 잇는다.
    성적표가 있으면 말한 성적(F·W …)을 받고 아직 학점을 얻지 못한 과목도 잇는다."""
    if (
        sel.get('route') != 'NO_EVIDENCE'
        or any(sel.get(k) for k in ('nodes', 'courses', 'cypher', 'list_courses'))
        or not course_lists._AGAIN.search('%s %s' % (utterance, sel.get('question_resolved') or ''))
    ):
        return
    rules = _retake_rules(kg)
    if not rules:
        return
    failed, grades = [], set()
    if valid(state):
        grades = {m.group(1) for m in GRADE.finditer(str(utterance or ''))} - set(judging.PASS_GRADES)
        failed = _failed_with(kg, state, grades)
    sel.update(
        {
            'courses': failed[:3],
            'nodes': rules,
            'route': 'LOOKUP',
            '다시 듣는 규정을 이음': {'과목': failed, '항목': rules, '성적': sorted(grades) if failed else []},
        }
    )
    if failed and target(sel) == RULE:
        sel[TARGET_KEY] = OWN  # 'F 받은 과목'은 이 학생의 기록
