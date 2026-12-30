"""확인해 달라는 말을 본인 기록을 묻는 질문으로 잇는다: '나 지금 그거 듣고 있지 않나', '전필로 돼 있는데 맞아?', '심층상담은 된 거죠?'

고르기는 이런 말에 묻지 않은 '이수 의무'나 '요건에 어떻게 반영되는지'를 붙여 규정을 묻는 질문으로 읽기 쉽다. 학생이 확인하려는 것만 남긴다."""

import re

from ..rules import requirement_rules
from . import my_record
from .course_answers import FILED_RIGHT
from .own_question_words import ABOUT_RULE, NOT_HAD, OTHERS, RULE_WORD
from .question_target import ANSWERABLE_ROUTES, BOTH, OWN, RULE, flat, judged, read_as, resolved, target, valid

MAX_NAMES = 3  # 이보다 많은 과목·요건을 한꺼번에 말하면 확인하는 말로 보지 않는다

_CHECK_END = r'\S{0,3}[\s?？.!~ㅋㅎㅠㅜ]*$'
# '지금 그거 듣고 있지 않나'
_NOW_CHECK = re.compile(
    r'(?:듣|수강하|이수하)고\s*있(?:지\s*(?:않(?:나|냐|음|은가|어요?\s*[?？]|아요?\s*[?？]|습니까)|안나|안냐)|지|죠|잖|네|는\s*(?:거|것|게|중)\S{0,2}?\s*(?:맞|아니|아냐|아님|지|죠|이지|이죠))'
    + _CHECK_END
    + r'|(?:듣는|수강|이수)\s*중(?:인\s*(?:거|것|게)\S{0,2}?)?\s*(?:맞|아니|아냐|아님|이지|이죠|이잖|이네|지|죠)'
    + _CHECK_END
)
# 확인하는 말에 섞이는 군말
_CHECK_FILL = re.compile(
    r'(?<![가-힣])(?:근데|그런데|그럼|그러면|아니|아|어|음|맞다|혹시|이미|벌써|나|난|나는|내가|저|전|저는|제가|지금|현재|요즘|이번(?:에|\s*학기에?)?|(?:그|이|저)(?:거|것|건|게|걸)|(?:그|이|저)\s*(?:과목|수업|강의)|과목|수업|강의|도|은|는|이|가|을|를)(?![가-힣])'
)
# 풀이에 붙은, 학생이 묻지 않은 말
_CHECK_ADDED = re.compile(r'요건|의무|반영|졸업|인정|충족|기준|규정|학점')
# 이미 이수해 끝난 것인지: '된 거죠?', '다 끝난 거지?'. be·been은 '바뀌었다'는 뜻일 수도 있는 말
_DONE_CHECK = re.compile(
    r'(?<![가-힣])(?:(?:(?P<be>된|처리된)|끝난|끝낸|마친|채운|채워진|찬|해결된|클리어한|클리어된|충족된|충족한|이수한|이수된|완료한|완료된|통과한|통과된|들은)\s*(?:거|것|건|셈)\s*(?:맞|죠|지|네|아니|아냐|아님|야|예요|에요|이에요|인가|인지|임|이죠|이지|이네|잖|가요?(?![가-힣]))'
    r'|(?:(?P<been>됐|되었|처리됐)|끝났|끝냈|마쳤|채웠|채워졌|찼|해결됐|클리어했|충족됐|충족했|이수했|이수됐|완료했|완료됐|통과했|통과됐|들었)(?:(?:죠|지|나|네|잖아|습니까|던가)요?|(?:어|음)요?(?=\s*[?？])))'
    + _CHECK_END
)
_DONE_FILL = re.compile(r'(?:\s*(?<![가-힣])(?:다|이미|벌써|이제|전부|모두|싹|드디어|이수(?:는|가|도|를)?))+\s*$')
# 다른 물음이거나 다른 사람·기간의 이야기
_DONE_OTHER = re.compile(
    r'면(?=[\s,])|뭐|뭘|무엇|무슨|어떤|어느|몇|왜|언제|어디|누구|학생|사람|분들|말고|빼고|제외|애들|신입생|재학생|\d{4}\s*년\S{0,2}\s*(?:들어온|입학)|\d{2,4}\s*학번|(?:이번|지난|다음)\s*학기'
)
# 면제·대체·전적 규정으로 끝나는지를 물은 말
_DONE_RULE = re.compile(
    r'토익|토플|텝스|오픽|지텔프|플렉스|(?i:toeic|toefl|teps|opic)|점수|전과|편입|재입학|복학|(?:하나|한\s*과목|한\s*번)\s*로|옛날|예전|폐지|개편'
)
_DONE_RULE_ID = re.compile(r'RU\.(?:ENGLISH|TRANSFER|SUBSTITUTE|MAJOR_NO_SUB|PRIOR|APPLY_YEAR)')


def _only_that(question, found, names):
    """확인하는 말 앞뒤에 과목 이름·가리키는 말·군말 말고 다른 말이 없는가."""
    left = question[: found.start()] + ' ' + question[found.end() :]
    for name in sorted({str(x) for x in names if x}, key=len, reverse=True):
        spaced = r'\s*'.join(map(re.escape, re.sub(r'\s+', '', name)))
        left = re.sub(spaced + r'(?:은|는|이|가|을|를|도)?(?![가-힣])', ' ', left)
    return not re.search(r'[가-힣A-Za-z0-9]', _CHECK_FILL.sub(' ', left))


def _done_what(kg, question, called):
    """'된·끝난' 바로 앞에 적힌 것 → '과목' 또는 요건 [(이름, 항목)]. called: 고른 과목을 부른 이름들.
    '졸업논문 심사 끝났어요?'나 '전공선택이 된 거죠?'처럼 다른 것을 물었으면 None."""
    found = _DONE_CHECK.search(question)
    if not found or _DONE_OTHER.search(question[: found.start()]):
        return None
    head = _DONE_FILL.sub('', question[: found.start()]).rstrip(' ,')
    spoken = flat(head)
    if any(re.search(re.escape(flat(n)) + r'(?:과목)?(?:은|는|이|가|을|를|도)?$', spoken) for n in called if n):
        return '과목'
    may_mean_changed = found['be'] or found['been']
    if may_mean_changed and re.search(r'[이가]$', spoken):  # '전공선택이 된 거죠?' = 무엇으로 바뀌었는지
        return None
    words = head.split()
    with_unit = re.fullmatch(r'(?:영역|요건|조건|학점|과목)(?:은|는|이|가|을|를|도)?', words[-1] if words else '')
    last = ' '.join(words[-2:] if with_unit else words[-1:])
    # '컴퓨터구조는 이제 전공필수 된 거죠?' = 무엇으로 지정됐는지
    if may_mean_changed and any(re.search(r'[가-힣A-Za-z0-9](?:은|는|이|가)$', w) for w in words[:-1]):
        return None
    return requirement_rules.said_requirements(kg, last) or None


def _settle(sel, question, reading):
    """조회와 목록 표시를 거두고 본인 기록을 묻는 풀이로 고쳐 적는다."""
    read_as(sel, '%s — 이수 내역을 넣은 학생 본인이 %s' % (question.strip(), reading))
    sel['cypher'] = None
    sel['list_courses'] = False
    return True


def _taking_now(kg, sel, question, names):
    """'근데 나 지금 그거 듣고 있지 않나'"""
    found = _NOW_CHECK.search(question)
    if not (
        0 < len(names) <= MAX_NAMES
        and found
        and _only_that(question, found, names + [str(x) for x in sel.get('mentions') or []])
        and (target(sel) == RULE or any(w not in question for w in _CHECK_ADDED.findall(resolved(sel))))
    ):
        return False
    sel['nodes'] = []
    sel['conditions'] = []
    sel['numbers'] = []
    return _settle(
        sel,
        question,
        '지금 %s 과목을 듣고 있는지(수강 중인지) 확인해 달라고 묻는다. 듣고 있으면 어느 학기에 듣는지와 함께 그렇다고, 아니면 아니라고 답한다'
        % '·'.join(names),
    )


def _filed_right(kg, sel, state, question, picked, names):
    """'제 성적표엔 그게 자유선택으로 돼 있던데 맞게 들어간 거예요?' — 다른 학과 학생이면 풀이에 붙은 이 학과의 기준을 뺀다."""
    home, dept = kg.curriculum['학과'], state['transcript'].get('department')
    if not (
        0 < len(picked) <= MAX_NAMES
        and FILED_RIGHT.search(question)
        and not re.search(r'편성표|교육\s*과정|자료|문서|홈페이지|(?i:pdf)', question)
        and all(my_record._find(kg, kg.courses[c], state['transcript'].get('courses') or []) for c in picked)
    ):
        return False
    home_added = (
        dept
        and flat(dept) != flat(home)
        and flat(home) in flat(resolved(sel))
        and not re.search(re.escape(home[0]) + r'[가-힣]{0,4}\s*(?:공|과)', question)
    )
    if target(sel) != RULE and not home_added:
        return False
    return _settle(sel, question, '성적표에 적힌 %s 과목의 이수구분이 맞게 적힌 것인지 묻는다' % '·'.join(names))


def _already_done(kg, sel, state, question, before, picked, names):
    """'그럼 전공필수 중에 심층상담은 된 거죠?' before: 바로 앞 질문(친구 이야기를 잇는 말인지 본다)."""
    if (
        target(sel) != RULE
        or NOT_HAD.search(question)
        or ABOUT_RULE.search(question)
        or _DONE_RULE.search(question)
        or OTHERS.search(before)
        or any(_DONE_RULE_ID.search(str(n)) for n in sel.get('nodes') or [])
    ):
        return False
    called = names + [
        str(link.get('원문 이름') or '')
        for link in sel.get('linked_names') or []
        if any(str(v).split()[-1] in picked for v in link.get('더한 것') or [])
    ]
    done = _done_what(kg, question, called)
    is_course = done == '과목'
    if not done or not 0 < len(names if is_course else done) <= MAX_NAMES:
        return False
    if not is_course:
        sel['nodes'] = list(dict.fromkeys(i for _name, i in done))
    if judged(kg, state)[0].get('결론') == '판정하지 않음':
        reading = (
            '%s 과목을 이미 이수했는지 확인해 달라고 묻는다. 이수했으면 몇 번 이수했는지와 함께 이수했다고, 아니면 아니라고 답한다'
            if is_course
            else '%s 요건을 이미 채웠는지 확인해 달라고 묻는다'
        )
    else:
        reading = (
            '%s 과목을 이미 이수해 그것이 끝났는지 확인해 달라고 묻는다. 이수했으면 몇 번 이수했는지와 함께 그렇다고, 아니면 아니라고 답한다'
            if is_course
            else '%s 요건을 이미 채웠는지 확인해 달라고 묻는다. 채웠으면 그렇다고, 아니면 아니라고 답한다'
        )
    return _settle(sel, question, reading % '·'.join(names if is_course else [name for name, _i in done]))


def read(kg, sel, state, question, before=''):
    """확인해 달라는 말이면 본인 기록을 묻는 질문으로 고쳐 적고 True. 다른 물음이나 '보통' 같은 말이 함께 있으면 그대로 둔다."""
    if (
        not valid(state)
        or sel.get('route') not in ANSWERABLE_ROUTES
        or target(sel) not in (RULE, OWN, BOTH)
        or OTHERS.search(question)
        or RULE_WORD.search(question)
    ):
        return False
    picked = [c for c in sel.get('courses') or [] if c in kg.courses]
    names = [kg.courses[c]['name'] for c in picked]
    return (
        _taking_now(kg, sel, question, names)
        or _filed_right(kg, sel, state, question, picked, names)
        or _already_done(kg, sel, state, question, before, picked, names)
    )
