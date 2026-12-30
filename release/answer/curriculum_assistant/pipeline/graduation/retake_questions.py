"""다시 듣는 과목을 물은 질문을 본인 기록으로 잇는다: 'F 받고 아직 못 메꾼 과목 있어?', '재수강한 과목 또 있어?', '꼭 다시 들어야 하는 거 있어?'

이런 말은 앞 답에서 따라온 과목 때문에 과목 질문이 되거나, 규정을 묻는 말로 읽히기 쉽다. read가 셋 중 무엇인지 가려
sel['다시 들을 과목']('F'·'더'·'필수')과 sel['다시 들을 성적']을 적으면, 물은 항목(question_focus.py)이 그 값을 뽑는다."""

import re

from .retaken_courses import TO_RETAKE
from .own_question_words import OTHERS
from .question_target import ANSWERABLE_ROUTES, BOTH, OWN, RULE, about_me, flat, read_as, target, valid

GRADES = ('A+', 'A0', 'B+', 'B0', 'C+', 'C0', 'D+', 'D0', 'F')  # 높은 성적부터

# 'F 받고 아직 못 메꾼'
MISSED = re.compile(
    r'(?<![A-Za-z])[FfWw]\s*(?:를|가|로|학점\S{0,1})?\s*(?:뜨|뜬|떠|떴|받|맞|나온|나와|나왔|처리)\S{0,3}[^?]{0,16}?(?:못|안|아직)\s*\S{0,3}?\s*(?:메꾸|메꾼|메꿨|메우|메운|메웠|때우|때운|때웠|채우|채운|채웠|복구|만회|해결|다시|재수강|들은|들었)'
)
# 앞 질문의 과목을 이어 '그 중에 아직 안 메꾼 건?'
STILL_MISSED = re.compile(
    r'^\s*(?:(?:그럼|그러면|근데|그리고|아|그)\s*)*(?:(?:그|이)\s*중\S{0,2}|거기\S{0,2})?\s*(?:아직\s*)?(?:못|안|아직)\s*\S{0,3}?\s*(?:메꾸|메꾼|메꿨|메우|메운|메웠|때우|때운|때웠|복구|만회|해결|다시|재수강|들은)'
)
# 못 메꿨다는 말 뒤에 물음이 그 과목들로 끝나는 꼴. '…못 들었는데 다음 학기에 열려?'는 다른 물음이다
_MISS_TAIL = re.compile(
    r'\S{0,3}\s*(?:(?:안|못)\s*)?(?:(?:들은|들었던|이수한|한|못한|안한|된|채운|메꾼)\s*)?(?:(?:전공\s*필수|전공|전필|전선|교양)\s*)?(?:(?:거|것|건|게|과목|수업)\S{0,3}\s*)?(?:중\S{0,2}\s*)?(?:(?:뭐|무엇|무슨|어떤|어느|몇\s*(?:개|과목)|있|남|알려|보여|말해|목록|또|더|다|전부|모두|좀)\S{0,6}\s*)*[?？.!~ㅋㅎㅠㅜ\s]*'
)
_GRADE_SAID = re.compile(
    r'(?<![A-Za-z])([A-DFWa-dfw])([+0])?(?=\s*(?:를|가|로|이|학점|,|·|이랑|랑|하고|나|받|뜨|뜬|떠|떴|맞|나온|나와|나왔|처리|말고|빼고|인|였|있|성적|[?.!]|$)|\s)'
)
# 뺀 성적('F 말고')
_GRADE_OFF = re.compile(
    r'(?<![A-Za-z])([A-DFWa-dfw])([+0])?\s*(?:를|가|로)?\s*(?:(?:받은|뜬|뜨는|맞은|나온)\s*)?(?:(?:거|것|건|게|과목)\S{0,1}\s*)?(?:말고|빼고|제외|외에|아니고)'
)
_GRADE_TALK = re.compile(r'받|뜨|뜬|떠|떴|맞|나온|나와|나왔|처리|성적|학점')
# 앞에서 말한 과목을 가리키는 말
_THOSE = re.compile(r'그\s*중|이\s*중|그\s*가운데|이\s*가운데|그거|그것|이거|이것|거기|(?:그|이|저)\s*과목|걔네|걔들')
# 새로 묻는 목록('재수강해야 되는 과목 있어?')
_NEW_LIST = re.compile(
    r'(?:거|것|게|과목|수업)\S{0,2}\s*(?:있|없|뭐|무엇|몇|어떤|어느|알려|보여|말해|목록|정리)|(?:뭐|무엇|무슨|어떤|어느)\s*(?:과목|수업)|몇\s*(?:개|과목)'
)
# 'C 이하', 'D랑 그 밑'
_GRADE_DOWN = re.compile(
    r'(?<![A-Za-z])([A-Da-d])([+0])?\s*(?:학점)?\s*(?P<how>이하|밑으로|아래로|(?:이나|나|랑|하고)?\s*그\s*(?:밑|아래|이하)|미만|보다\s*(?:낮|못))'
)
# '그거 말고 F 받은 거는?'
_BUT_THOSE = re.compile(
    r'\s*(?:(?:그럼|그러면|그리고|근데|아|오)\s*,?\s*)*(?:그거|그것|그것들|그\s*과목(?:들)?|걔네|걔들|이거|이것)\s*들?\s*(?:말고|말곤|빼고|빼면|제외하고|제외하면)'
)
# '안 들어도 되는 거'
_NO_RETAKE = re.compile(
    r'(?:안|못)\s*(?:들어도|들으면|이수해도|메꿔도|해도)|(?:듣지|들지|이수하지)\s*않아도|(?:안|못)\s*(?:들을|메꿀)\s*(?:거|것|과목)'
)
# '재수강한 거 말고 전필 몇 개 들었어?'
_BUT_AGAIN = re.compile(
    r'(?:재수강|재이수|다시\s*(?:들|이수|수강))\S{0,4}\s*(?:거|것|게|건|과목|수업)?(?!\s*[그이저](?:거|것|건|과목))\S{0,2}\s*(?:말고|빼|뺀|제외|외에)'
)
# '재수강한 거 또 있어?'
_MORE_AGAIN = re.compile(
    r'(?:재수강|재이수|다시\s*(?:들|이수|수강))\S{0,2}(?:한|했|은|었)\S{0,2}\s*(?:(?:거|것|게|건|과목|수업)\S{0,2}\s*)?[^?]{0,10}?(?:(?:또|더|다른\s*(?:거|것|건|과목)?\S{0,2})\s*(?:있|없|뭐|무엇|몇)|(?:말고|빼고)\s*(?:(?:또|더|다른)\s*)?\S{0,3}\s*(?:있|없|뭐)|몇\s*개|몇\s*과목)'
)
# 과목이 무엇인지 묻는 말로 끝나는 꼴
_THING_END = re.compile(
    r'(?:뭐|무엇|무슨|어떤|어느|목록|몇\s*(?:개|과목)|있(?:어|나|지|는지|을까|음))|(?:건|거|것|과목)(?:은|는)?\s*[?？.!~\s]*$'
)


def _grades_down(found):
    """'C 이하' → C·D·F, 'C+ 미만' → C0·D·F. 한 글자의 성적(+·0)이 모두 들면 글자만 적는다."""
    letter, sign = found[1].upper(), found[2] or ''
    included = not re.match(r'미만|보다', found['how'])
    start = GRADES.index(letter + (sign or '+'))
    low = [g for g in GRADES[start:] if included or (g != letter + sign if sign else g[:1] != letter)]

    def name(grade):
        split = any(grade[:1] == other[:1] and other not in low for other in GRADES if other != 'F')
        return grade if grade == 'F' or split else grade[:1]

    return list(dict.fromkeys(name(g) for g in low))


def _grades_in(text):
    """한 질문이 말한 성적들. '말고·빼고' 앞의 성적은 뺀다."""
    excluded = {letter.upper() + (sign or '') for letter, sign in _GRADE_OFF.findall(text)}
    if not _GRADE_TALK.search(text):
        return []
    said = [letter.upper() + (sign or '') for letter, sign in _GRADE_SAID.findall(text)]
    if said and _GRADE_DOWN.search(text):
        said = [g for m in _GRADE_DOWN.finditer(text) for g in _grades_down(m)] + [g for g in said if g in ('F', 'W')]
    return [g for g in dict.fromkeys(said) if g not in excluded]


def graded(said):
    """이번 질문이 말한 성적들. 말하지 않고 앞을 가리키기만 했으면('D 받은 과목 있어? → 그 중에 …') 앞 질문의 성적을 잇는다."""
    for back, text in enumerate(str(x) for x in reversed(list(said or [])[-4:])):
        grades = _grades_in(text)
        if grades:
            # 앞 질문의 A·B는 다시 들을 과목으로 잇지 않는다
            return [] if back and {g[:1] for g in grades} & {'A', 'B'} else grades
        if not _THOSE.search(text) and (back or _NEW_LIST.search(text)):
            return []
    return []


def _course_named(kg, sel, question):
    """이번 질문이 과목을 이름으로 짚었는가 — 그러면 그 과목 이야기다."""
    spoken = flat(question)
    if any(flat(kg.courses[c]['name']) in spoken for c in sel.get('courses') or [] if c in kg.courses):
        return True
    return any(
        link.get('더한 것') and flat(link.get('원문 이름')) and flat(link.get('원문 이름')) in spoken
        for link in sel.get('linked_names') or []
        if isinstance(link, dict)
    )


def _settle(sel, question, reading, kind):
    """본인 기록의 다시 듣는 과목을 묻는 질문으로 고쳐 적고 고른 것을 비운다."""
    read_as(sel, '%s — %s' % (question.strip(), reading))
    sel.update(
        {
            'courses': [],
            'nodes': [],
            'cypher': None,
            'list_courses': False,
            'conditions': [],
            'numbers': [],
            '물은 것': [],
            'route': 'PERSONAL',
        }
    )
    sel['다시 들을 과목'] = kind


def _reading_more(question, before):
    """'재수강한 거 또 있어?'의 풀이."""
    said_before = re.search(
        r'재수강|재이수|다시\s*(?:들|이수|수강)|(?:두|세|여러|[2-9])\s*번\s*(?:들|이수|수강)', str(before or '')
    )
    if said_before and re.search(r'또|더\s|다른|말고|빼고', question):
        return '바로 앞에서 말한 과목 말고 이수 내역을 넣은 학생 본인이 다시 이수한(재수강한) 과목이 더 있는지 묻는다'
    return '이수 내역을 넣은 학생 본인이 다시 이수한(재수강한) 과목이 몇 개이고 무엇인지 묻는다'


def _reading_must(grades, failed):
    """'꼭 다시 들어야 하는 거 있어?'의 풀이. grades: 말한 성적, failed: 그 가운데 F·W."""
    named = '%s를' % '·'.join(grades)
    if grades and not failed:
        return '이수 내역을 넣은 학생 본인이 %s 받은 과목 가운데 꼭 다시 이수해야 하는 것이 있는지 묻는다' % named
    return '이수 내역을 넣은 학생 본인이 %s 받아 학점을 얻지 못한 과목 가운데 졸업하려면 반드시 다시 이수해야 하는 것이 무엇인지 묻는다(필수가 아닌 과목은 뺌)' % (
        named if grades else 'F·W 등을'
    )


def _asks_what_to_skip(question, here):
    """'F 뜬 과목 중에 안 들어도 되는 거 있어?' here: 이번 질문이 말한 성적의 글자."""
    return (
        bool({'F', 'W'} & set(here))
        and bool(_NO_RETAKE.search(question))
        and not re.search(r'제한|상한|규정|원래|보통|횟수|졸업\S{0,4}\s*(?:되|돼|가능|할)', question)
    )


def _asks_other_failed(question, here, before):
    """'(다시 들은 과목이 몇 개야?) 그거 말고 F 받은 거는?'"""
    return (
        bool(_BUT_THOSE.match(question))
        and bool(re.search(r'재수강|재이수|다시\s*(?:들|이수|수강)', str(before or '')))
        and bool(here)
        and set(here) <= {'F', 'W'}
        and not re.search(r'필수|전공|교양|전필|전선|학기|학년', question)
    )


def _asks_missed(question, grades, failed, after_own):
    """'F 받고 아직 못 메꾼 과목 있어?' after_own: 앞 질문이 본인 기록을 물었는가."""
    found = MISSED.search(question)
    if not found and failed and failed == grades and after_own:
        found = STILL_MISSED.search(question)
    return bool(found and failed and _MISS_TAIL.fullmatch(question[found.end() :]))


def read(kg, sel, state, question, last_target, before=''):
    """다시 듣는 과목을 물은 질문이면 본인 기록으로 고쳐 적고 True. last_target: 앞 질문의 최종 대상, before: 본인 이야기였던 앞 질문."""
    if (
        not valid(state)
        or sel.get('route') not in ANSWERABLE_ROUTES
        or OTHERS.search(question)
        or target(sel) not in (OWN, BOTH, RULE)
        or _course_named(kg, sel, question)
    ):
        return False
    here = [letter.upper() for letter, _sign in _GRADE_SAID.findall(question)] if _GRADE_TALK.search(question) else []
    may_skip = _asks_what_to_skip(question, here)
    but_those = _asks_other_failed(question, here, before)
    if may_skip or but_those:
        sel['다시 들을 성적'] = [g for g in dict.fromkeys(here) if g in ('F', 'W')]
    if not may_skip and re.search(
        r'제한|상한|규정|원래|보통|횟수|몇\s*번까지|가능|수\s*있|(?:되|돼)(?:나|나요|요|)\s*[?？]|될까|두\s*번\s*(?:들어|인정)|학점\s*(?:도\s*)?(?:인정|나와)',
        question,
    ):
        return False
    grades = sel.get('다시 들을 성적') or []
    failed = [g for g in grades if g in ('F', 'W')]
    own_talk = last_target in (OWN, BOTH) or about_me(sel)

    if but_those or _asks_missed(question, grades, failed, last_target in (OWN, BOTH)):
        reading = '이수 내역을 넣은 학생 본인이 %s를 받고 아직 학점을 얻지 못한 과목이 무엇인지 묻는다(그 뒤에 다시 들어 이수한 과목은 뺌)' % (
            '·'.join(failed) or 'F·W'
        )
        _settle(sel, question, reading, 'F')
        sel['다시 들을 성적'] = failed
        return True
    if own_talk and _MORE_AGAIN.search(question) and not _BUT_AGAIN.search(question):
        _settle(sel, question, _reading_more(question, before), '더')
        sel['다시 들을 성적'] = []
        return True
    if may_skip:
        reading = (
            '이수 내역을 넣은 학생 본인이 %s를 받고 아직 학점을 얻지 못한 과목 가운데, 졸업하려면 꼭 다시 이수해야 하는 것과 다시 이수하지 않아도 되는 것(꼭 그 과목이어야 하는 것이 아닌 것)이 각각 무엇인지 묻는다(그 뒤에 다시 들어 이수한 과목은 뺌)'
            % '·'.join(failed)
        )
        _settle(sel, question, reading, '필수')
        return True
    if (
        TO_RETAKE.search(question)
        and _THING_END.search(question)
        and (sel.get('courses') or target(sel) == RULE)
        and own_talk
    ):
        _settle(sel, question, _reading_must(grades, failed), '필수')
        sel['다시 들을 성적'] = list(grades)
        return True
    return False
