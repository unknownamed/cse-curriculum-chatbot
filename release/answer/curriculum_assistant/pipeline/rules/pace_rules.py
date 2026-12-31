"""학기별 학점 배분표(원문 16쪽)와 본인 학점을 견주는 질문: '저 늦은 건가요?', '권장보다 몇 학점 모자라요?', '2학기에 몇 학점 들어야 맞춰져요?'.

read가 고르기 결과에서 이런 질문인지 읽어 sel[ASKED]에 적고, compare가 셈한 값을 작성 입력에 넣는다.
본인 학점은 성적표에서, 성적표가 없으면 학생이 말한 학점과 학년·학기에서 읽는다.
견주는 질문인지는 세 가지로 안다: 고르기가 배분표를 골랐는가(_picked), 바로 앞에서 견준 답에 이어 묻는가(_continues), 말 자체가 그런가(_shape).
꼴이 분명하고 새 가정이 없으면 셈한 답 하나를 주고, 그 밖에는 학기마다의 표를 준다(pace_table)."""

import re
from dataclasses import dataclass

from ..graduation import judging, term_plan, transcript_context
from ..graduation.course_status import level_term
from ..graduation.term_questions import terms
from . import course_rules, pace_table, told_credits
from .shared import (
    add_row,
    answer_with,
    credit_cap,
    is_current_curriculum,
    is_judged,
    letter_grade,
    required_credits,
    number_text,
)

ASKED = '배분표와 견줌'  # sel에 적는 칸: {'꼴': '상태' | '맞추기' | '표', '구분': …, '때': …}
BY_TABLE = '배분표 견줌 표로 답함'  # 표를 준 질문의 표시. 작성 모델이 값과 식을 먼저 적게 한다(stages/compose.py)

# ── 이런 질문인지 읽기 ──

# 견주는 대상(배분표·보통 학생), 견준 결과를 묻는 말, 학생 자신의 학점을 가리키는 말. 이 셋이 함께 있으면 말투와 관계없이 견주는 질문이다.
_NORM = re.compile(
    r'권장|배분|계획|표(?:에|대로|보다|랑|만큼)|보통|평균|남들|또래|동기|다른\s*(?:애|사람|학생)|정상|원래|제\s*때|이\s*때쯤|이맘때|이\s*시기|이\s*정도|이만큼|속도|학년\s*(?:마친|끝난|끝낸)\s*(?:사람|학생|애)'
)
_RESULT = re.compile(
    r'늦|느리|느린|빠르|빠른|빨랐|적[은게어]|많[이은]|부족|모자|차이|괜찮|정상|잘|맞(?:게|는|아|나|죠|추|춰)|따라|덜|비슷|얼마나\s*(?:더|덜)|(?:저는?|나는?|난)\s*(?:지금\s*)?\d'
)
_MINE = re.compile(r'(?<![가-힣])(?:저|제|나|내|난|전|제가|내가)(?:는|가|도|만)?(?![가-힣])|들은|들었|이수한|이수했|지금까지|현재까지|이\s*정도|이만큼|가고\s*있|듣고\s*있')
_CREDITS = re.compile(r'학점|전공|교양|전필|전선|들은|들었|이수|이만큼|이\s*정도|속도|가고\s*있|듣고\s*있')
# 그 말만으로 견주는 질문인 것
_BEHIND = re.compile(
    r'뒤처|뒤쳐|뒤떨어|뒤진|뒤졌|늦(?:은|었|나|어진|춰진|냐|는\s*(?:거|건|편))|(?:느린|빠른)\s*(?:거|건|편|가|지)|밀린\s*(?:거\S{0,3}|건\S{0,2}|편\S{0,3}|셈\S{0,3})\s*(?:$|[?.!~,])|밀렸'
    r'|(?:권장|배분표?|계획|표|보통|평균|남들)\S{0,2}(?:보다|보단|에\s*비해)[^.?!]{0,20}(?:몇|얼마|모자|부족|적|많|덜|더)'
    r'|페이스|진도|잘\s*따라|따라(?:가|오)고\s*있|따라온|따라왔|따라\s*잡|학점\S{0,2}\s*(?:너무\s*)?(?:적은|많은)\s*(?:편|거|건)|(?:적게|덜|많이|더)\s*(?:들은|듣는|채운)\s*편|과하게\s*(?:들|채)'
    r'|(?:들었|들어\s*놨|들어놓|채웠|이수했)어?야\s*\S{1,3}\s*(?:만큼|양|정도)|덜\s*(?:들은|채운)\s*(?:쪽|상태)'
)
_CATCH_UP = re.compile(r'따라\s*잡|만회|메(?:우|꾸|울|꿀)|돌아(?:오|와|가)|맞춰(?:지|져|질)|맞(?:추|출|아지)|정상|만큼|대로|수준')
_CATCH_UP_ONLY = re.compile(r'따라\s*잡|만회|밀린\s*(?:거|것|만큼|학점)')
_HOW_MUCH = re.compile(r'몇\s*학점|몇\s*개?\s*(?:들|더)|얼마나?|얼만큼')
_TAKE = re.compile(r'들어야|들으면|들을|듣|이수|채워야|채우|더|따라잡|맞춰|씩|남았')

# 말은 비슷하지만 다른 것을 묻는 말: 졸업 요건, 권장 교과목, 교육과정, 신청 기한, 성적
_OTHER = re.compile(
    r'권장\s*(?:하는\s*|한다는\s*)?(?:교과목|과목|교양|학기|이수\s*(?:과목|학기))|졸업|교육과정|신청\s*(?:해도|하면|기간)|로드맵|체계도|평점|점수|성적|토익|시험|재수강|장학|\d\s*(?:학점)?\s*(?:을|를)?\s*(?:맞추|채우)'
)
_KINDS = (
    ('전공필수', r'전공\s*필수|전필'),
    ('전공선택', r'전공\s*선택|전선'),
    ('기초교양', r'기초\s*교양|기교'),
    ('균형교양', r'균형\s*교양|균교'),
    ('전공', r'전공'),
    ('교양', r'교양'),
)


def _kinds_in(text):
    """글에서 말한 구분들. 읽은 말은 지워 '전공필수'를 전공으로 다시 읽지 않는다."""
    found = []
    for name, pattern in _KINDS:
        if re.search(pattern, text):
            found.append(name)
            text = re.sub(pattern, ' ', text)
    return found


def _about_one_course(kg, q):
    """과목 하나를 아직 안 들어 늦었는지 묻는가. '전공을 웹프로그래밍 하나밖에 안 들었어요'는 들은 것을 말한 것."""
    if not course_rules.courses_named_or_short(kg, q):
        return False
    return not (_kinds_in(q) and re.search(r'밖에|만\s*(?:들|이수|듣)|뿐', q))


_POINTS = re.compile(r'(?<![가-힣])(?:그거|그것|그건|그게|이거|이것|이건|이게)')


def _compares(q, near):
    """본인 학점을 배분표나 보통 학생과 견주는 질문인가. near: 바로 앞에서도 견주었거나 고르기가 배분표를 골랐는가."""
    if _OTHER.search(q) and not re.search(r'(?:권장|배분표?|계획)\S{0,2}(?:대로|보다|만큼|이랑|랑)', q):
        return False
    if re.search(r'과목', q) and not re.search(r'들은|들었|이수|학점|전공|교양', q):
        return False
    if _BEHIND.search(q):
        return True
    if re.search(r'뭘|무엇|뭐|어떤\s|언제|어디', q):
        return False
    return bool(_RESULT.search(q) and _MINE.search(q) and (_NORM.search(q) and _CREDITS.search(q) or near and _NORM.search(q)))


def _shape(kg, q, before, picked_plan):
    """이번 질문의 꼴 → '상태' | '맞추기' | None. before: 앞에서 한 질문들."""
    if _about_one_course(kg, q):
        return None
    if _POINTS.search(q) and not _kinds_in(q) and not re.search(r'\d\s*학점', q):  # '이거 많이 늦은 거야?' — 앞에서 학점을 말했을 때만
        if not before or not (_kinds_in(before[-1]) or _shape(kg, before[-1], before[:-1], False)):
            return None
    near = picked_plan or any(_compares(x, False) for x in before[-5:])
    if _CATCH_UP.search(q) and _HOW_MUCH.search(q) and _TAKE.search(q) and not _OTHER.search(q):
        if near or _CATCH_UP_ONLY.search(q) or re.search(r'권장|배분|계획|표에', q):
            return '맞추기' if _asks_more(q) else None
    if _compares(q, near):
        return '상태'
    if before and _ONLY_KIND.fullmatch(q.strip()) and _shape(kg, before[-1], before[:-1], False) == '상태':  # '교양은요?'
        return '상태'
    return None


def _asks_more(q):
    """앞으로 더 들을 학점을 묻는가. '그 표대로면 1학년 끝날 때 몇 학점이어야 돼요?'는 표의 값을 물은 것."""
    return bool(re.search(r'들어야|들으면|들을|이수해야|채워야|채우|더|따라\s*잡|만회|씩|남았|맞춰|맞추', q))


_ONLY_KIND = re.compile(
    r'(?:그럼|그러면|근데)?\s*(?:%s)\s*(?:쪽|학점)?(?:은|는|만)?\s*(?:보면|따지면|치면|어때|어떤가)?\s*(?:요)?\s*[?.~]*' % '|'.join(p for _n, p in _KINDS)
)


_TERM = re.compile(r'([1-4])\s*학년\s*([12])\s*학기|(?<![\d.\-])([1-4])\s*-\s*([12])(?![\d.\-])')


def _until(q):
    """맞추려는 때 → ('학기', n번째) | ('다음', 1학기·2학기 또는 None)."""
    before = re.search(r'([2-4])\s*학년\s*(?:이\s*)?(?:되기|올라가기|시작하기|들어가기|가기)\s*전', q)
    if before:
        return '학기', (int(before[1]) - 1) * 2
    at = list(_TERM.finditer(q))
    if at:
        m = at[-1]
        year, term = (m[1], m[2]) if m[1] else (m[3], m[4])
        return '학기', (int(year) - 1) * 2 + int(term)
    grade = re.findall(r'([1-4])\s*학년', q)
    if grade:
        return '학기', int(grade[-1]) * 2
    term = re.search(r'([12])\s*학기', q)
    return '다음', int(term[1]) if term else None


# ── 고르기와 앞 답으로 알아보기 ──

# 고르기가 풀어 쓴 문장에서 견주거나 맞추는 말. 없으면 배분표에 적힌 값을 물은 것이다('3학년 때 한 학기에 몇 학점씩 듣게 짜여 있는지')
_COMPARING = re.compile(
    r'부족|차이|초과|미달|도달|맞[추춰는게나아죠지으]|밀리|밀린|밀렸|따라잡|메우|메꾸|앞서|앞선|뒤처|뒤쳐|늦|느린|느리|부합|적절|정상|충족|일치|모자|비교|대비|적은지|적게|많이\s*들|많은지|계획대로|비는|처지|채우|채워|쉬어도|빠르|빠른|빨라|속도|페이스|여유|널널|널럴|보통|적정|수준|괜찮|ㄱㅊ|갠찮|제때|넘[기긴겼는]'
)
# 앞 답이 배분표로 한 답이었는가
_COMPARED = re.compile(r'배분|학기\S*\s*(?:\S+\s+){0,2}\d+학점\S*\s*(?:\S+\s+)?배정|권장\s*(?:계획|학점)|계획(?:보다|과|된|대로|표|만큼|에|을|\s*대비)')
_ROOM = re.compile(r'빠르|빠른|빨라|여유|널널|널럴|앞서|뒤처|뒤쳐')
# 이어서 학점을 묻는 말
_GOES_ON = re.compile(
    r'얼마|몇\s*(?:학점|들)|모자|부족|비[는어었]|빠진|밀[려렸리린]|맞|처[지졌]|충분|적[은게어]|많[은이]|넘[치는어기긴겼]|앞[서선]|채[우워운]|메[우꾸꿔]|따라|합[치하]|나[누눠]|늘리|줄이|들어도|들으면|빼면|치면|왜|안\s*들어|덜|더\s*들|붙으면|통과하|떨어지|만회|F\s*(?:뜨|맞|나오|받)\S*면'
)
# 배분표를 떠나 다른 것을 묻는 말
_LEAVES = re.compile(
    r'졸업|교육\s*과정|신청|열리|개설|재수강|평점|성적|복수|복전|부전|연계|융합|친구|동기|로드맵|체계도|면제|시험|점수|학번|구체적|(?:무슨|어떤|뭐|뭔|어느)\s*(?:과목|교양|전공|수업)|(?:과목|교양|전공|전필|수업)\S{0,2}\s*(?:뭐|뭔|무엇)|(?:걸로|거로|것으로|으로)\s*(?:\S+\s+){0,4}(?:메|퉁|대신|채[우워울])|\d\.\d'
)
# 배분표의 자리나 과목을 묻는 말, 다른 사람 이야기 — 견주는 말이 섞여 있어도 표를 주지 않는다
_ELSEWHERE = re.compile(
    r'신청할\s*수|다시\s*들|재이수|재수강|어디에\s*(?:나|있|적|써)|출처|몇\s*쪽|뭐부터|무엇부터|(?:과목|전공|교양|수업)\S{0,2}\s*있(?:긴|나|어|을|는)|(?:친구|동기|선배|후배|동생)(?:는|가|도|한테)(?![가-힣])'
)
# 배분표를 이름으로 부르거나 때에 맞는지 묻는 말
_BY_PLAN = re.compile(
    r'계획(?:대로|이랑|하고|보다|만큼|에\s*(?:맞|비)|에서|이)|배분|권장\s*학점|제\s*때|제\s*시기|밀[려렸린]|처[지졌]|(?:맞춰|맞게|제대로|잘)\S{0,2}\s*(?:온|왔|오고|따라)|빠르|빠른\s*(?:편|거|건)|앞서|속도|페이스|여유|널널'
)
# '3학년 1학기 끝났을 때 딱 맞게 하려면' — 어느 학기까지를 말한 것
_BY_THEN = re.compile(r'(?:[1-4]\s*학년\s*(?:[12]\s*학기\s*)?|[1-4]\s*-\s*[12]\s*)(?:까지|끝|말\s*까지|마칠|마치)')
_HOW_IS_IT = re.compile(r'큰일|망[한했]|괜찮|ㄱㅊ|갠찮|어때|어떤\s*(?:편|가)|정상|부족|모자|적은|늦|느린|충분|많은\s*(?:편|거)|잘\s*(?:하고|듣)')


def _knows_own(r):
    """견줄 본인 학점이 있는가. 없으면 배분표의 값을 물은 것이다('전공을 제일 많이 듣는 학기는요?')."""
    return bool(r.transcript or _from_words(r.sel, r.said))


# '그럼 제 학번은 전필이랑 전선을 각각 얼마나 채워야 해요?' — 학번에 걸리는 졸업 기준을 물은 것
_MY_YEAR = re.compile(r'(?:제|내|저희|우리)\s*학번(?:은|이면|한테|에게|이|에)')


def _picked(r):
    """고르기가 배분표를 골랐고, 표의 값이 아니라 견줌을 묻는가."""
    if re.search(r'복수\s*전공|복전|부전공|연계\s*전공|융합\s*전공', r.q) and not re.search(r'안\s*하|말고|단일', r.q):
        return False
    if 'I.TERM_PLAN' not in (r.sel.get('nodes') or []) or _MY_YEAR.search(r.q):
        return False
    return bool(_COMPARING.search(r.gist) or _COMPARING.search(r.q)) or _only_credit_nodes(r) and not _OTHER.search(r.q)


def _as_current(r):
    """'(22학번인데 배분표대로면 얼마나 부족해요?) 26학번이라 치고 계산해 줘' — 앞에서 배분표와 견준 이전 학번 학생이 2026 기준의 셈을 청했는가."""
    return bool(
        r.before
        and '졸업' not in r.q
        and _AS_CURRENT.search(r.q)
        and any(re.search(r'배분|계획|권장\s*학점', x) or _BEHIND.search(x) for x in r.before[-3:])
    )


_AS_CURRENT = re.compile(r'(?:20)?26\s*(?:학번|년도?|학년도)?\S{0,4}\s*(?:치고|치면|기준|가정)|(?:20)?26\s*(?:학번|년도?|학년도)?\s*(?:학점\s*)?(?:배분표|계획표?)')


_CREDIT_NODES = ('R.GRAD', 'R.GE.MIN', 'R.GE.REMAIN', 'R.GE.BASIC', 'R.GE.BAL', 'R.GE.CAP', 'R.MAJOR', 'A.MAJOR', 'I.TERM_PLAN', 'G.GRAD', 'A.FREE')
_CREDIT_RULES = ('CS.MAJOR_REQ', 'CS.MINOR', 'RU.MAJOR_', 'RU.GRAD_REMAIN', 'RU.GE_REMAIN', 'RU.GE_CAP', 'RU.NO_DOUBLE', 'RU.FREE')


def _only_credit_nodes(r):
    """고르기가 과목이나 다른 규정이 아니라 학점 기준과 거기에 딸린 것만 골랐는가."""
    nodes = [str(n).split(':')[-1] for n in r.sel.get('nodes') or []]
    return all(n == 'A.GE' or n.startswith(_CREDIT_NODES + _CREDIT_RULES) for n in nodes)


def _still_credits(r):
    """견준 답 바로 뒤의 짧은 말이고, 고르기가 과목이나 다른 규정이 아니라 학점 기준만 골랐는가('자유선택 쪽은 괜찮아?', '몇 학점까지 줄여도 돼요')."""
    return len(r.q) <= 45 and not _OTHER.search(r.q) and _only_credit_nodes(r)


def _turns_to_course(r):
    """견주던 끝에 과목 하나의 학점이나 이수 여부로 넘어갔는가('졸논은 몇 학점인데', '대영은 들은 걸로 되어 있어요?')."""
    if _SUPPOSES.search(r.q) or _COMPARING.search(r.q):
        return False
    return bool(course_rules.courses_named_or_short(r.kg, r.q) or re.search(r'라는\s*과목|과목의\s*(?:학점|이수)', r.gist))


def _continues(r):
    """배분표와 견준 앞 답에 이어 학점을 묻는가."""
    if _as_current(r):
        return True
    if not r.answers or _LEAVES.search(r.q) or _turns_to_course(r) or _about_one_course(r.kg, r.q) and not re.search(r'학점|전공|교양|전필|계획', r.q):
        return False
    if _COMPARED.search(str(r.answers[-1])) or len(r.answers) > 1 and _COMPARED.search(str(r.answers[-2])) and (_ROOM.search(r.previous) or _BEHIND.search(r.previous)):
        return bool(_GOES_ON.search(r.q) or _kinds_in(r.q) and len(r.q) <= 20 or _still_credits(r))
    recent = ' '.join(str(a) for a in r.answers[-3:-1])
    return bool(_COMPARED.search(recent) and re.search(r'밀[려렸리린]|처[지졌]|따라\s*잡|계획|그\s*학기[^.?]{0,12}(?:끝|모자|부족)', r.q))


def _by_plan(r):
    """배분표를 고르지 않았어도 말한 학기까지의 학점이 계획에 맞는지 묻는가. 졸업을 말했으면 졸업 요건을 물은 것이다."""
    by_plan = _BY_PLAN.search(r.q)
    if _LEAVES.search(r.q) or _OTHER.search(r.q) or not by_plan and _about_one_course(r.kg, r.q):
        return False
    if _BY_THEN.search(r.q) and re.search(r'맞[추춰는게으]|채우|채워', r.q) and re.search(r'몇\s*학점|얼마', r.q):
        return True
    if by_plan and (_COMPARING.search(r.q) or _GOES_ON.search(r.q) or re.search(r'온\s*(?:거|건|것)|왔', r.q)):
        return bool(r.transcript or _from_words(r.sel, r.said))
    if r.transcript or not _HOW_IS_IT.search(r.q):
        return False
    done = finished_terms(r.q)
    return done is not None and bool(told_credits.read([r.q], done))


# 앞에서 셈한 학점에 더하거나 빼거나 나누는 말. 프로그램의 답 하나로는 맞지 않으므로 표를 준다
_SUPPOSES = re.compile(
    r'(?:들으면|들어도|듣고\s*(?:나|넘)|빼면|빼고|치고|치면|통과하|붙으면|떨어지|드[랍롭]|철회|말고|대신|계절|방학|신청(?:했|하)|나[누눠]|씩|늘리|미리|들었으면|들을\s*(?:것|거)\s*같|합[치하]|다\s*합)'
)


# '뒤처진 건 없고?', '어디가 모자라?' — 총 학점 하나로는 답이 되지 않는 말
_WHICH_PART = re.compile(r'(?:진|린|란|른|은|선)\s*(?:건|거|것|데|곳|쪽|구분)\S{0,2}\s*(?:없|있|뭐|뭔|어디|무엇)|(?<![가-힣])(?:어디|어느\s*(?:쪽|구분|영역)|뭐가|뭐는)')


def _supposes(kg, q, first):
    """이번 말이 새 가정을 더하는가. 첫 질문에서 말한 학점은 가정이 아니라 본인 학점이다."""
    return bool(_SUPPOSES.search(q) or not first and (re.search(r'\d+\s*학점|\d+\s*(?:만|씩|이면)', q) or course_rules.courses_named_or_short(kg, q)))


# '교양은 됐고, 전공은 …' — 묻지 않겠다고 한 구분
_SET_ASIDE = re.compile(r'(?:%s)\s*(?:은|는)?\s*(?:됐고|되었고|말고)' % '|'.join(p for _n, p in _KINDS))


def read(r):
    """성적표가 있으면 본인 기록을 붙이도록 질문 대상을 바꾸고, sel[ASKED]에 꼴·구분·때를 적는다."""
    if r.route not in ('LOOKUP', 'PERSONAL', 'NO_EVIDENCE', 'CLARIFY'):
        return
    shape = _shape(r.kg, r.q, r.before, 'I.TERM_PLAN' in (r.sel.get('nodes') or []))
    if shape and not r.transcript and not r.before and not re.search(r'\d|한|두|하나', r.q):
        shape = None
    elsewhere = _ELSEWHERE.search(r.q)
    free = re.search(r'자유\s*선택|잔여\s*학점', r.q) and _knows_own(r)  # 셈한 답 하나에는 이 구분이 없다
    if not elsewhere and (shape and (free or _supposes(r.kg, r.q, not r.before)) or not shape and _knows_own(r) and (_picked(r) or _continues(r) or _by_plan(r))):
        shape = '표'
    if shape == '상태' and _WHICH_PART.search(r.q) and not elsewhere and _knows_own(r):
        shape = '표'
    if not shape:
        return
    kinds = _kinds_in(_SET_ASIDE.sub(' ', r.q))
    if not kinds and r.before and _POINTS.search(r.q) and len(_kinds_in(r.before[-1])) == 1:
        kinds = _kinds_in(r.before[-1])
    r.sel[ASKED] = {'꼴': shape, '구분': kinds, '때': _until(r.q), '성적표': bool(r.transcript)}
    r.sel[ASKED]['앞 대화'] = pace_table.talk(r.said, r.answers)
    if r.route != 'LOOKUP' and (r.transcript or shape == '표' or _from_words(r.sel, r.said)):
        r.sel['route'] = 'LOOKUP'
    if r.transcript and r.sel.get(transcript_context.TARGET_KEY) == transcript_context.RULE:
        r.sel[transcript_context.TARGET_KEY] = transcript_context.OWN
        r.sel['대상을 본인 기록으로'] = True


# ── 본인 학점과 지금까지 마친 학기 ──


@dataclass
class Standing:
    """견줄 때 쓰는 본인 값."""

    finished: int  # 성적이 모두 나온 정규 학기의 수
    had: dict  # 구분 → 이수한 학점. 전체는 '전체'
    taking: dict  # 지금 듣는 학점(구분별). 없으면 {}
    said: bool = False  # 학생이 말한 값인가
    by_term: tuple = ()  # 마친 정규 학기마다 얻은 학점(성적표가 있을 때)


def _kind_group(course):
    kind = re.sub(r'\s+', '', str(course.get('이수구분') or ''))
    return '교양' if re.match(r'기초|균형|확대|교양', kind) else '전공' if kind.startswith('전공') else '그 밖'


def _from_transcript(judged):
    result, courses = judged[0], judged[1]
    sums, entered = result.get('학점 합계') or {}, (result.get('범위') or {}).get('입학연도')
    began = min((int(c['년도']) for c in courses if str(c.get('년도') or '').isdigit()), default=None)
    if entered and began and began < int(entered):  # 이전 학번 학생이 2026학번으로 치고 셈해 달라고 한 때
        entered = began
    at = terms(courses, entered)
    if not at or not at[3] or '인정 학점' not in sums:
        return None
    had = {
        '전체': sums['인정 학점'],
        '교양': sums.get('교양 이수'),
        **{k: sums.get(k) or 0 for k in ('전공', '전공필수', '전공선택', '기초교양', '균형교양')},
    }
    had['자유선택'] = max(0, (had['전체'] or 0) - (had['교양'] or 0) - (had['전공'] or 0))
    passed = {c.get('학수번호') for c in courses if letter_grade(c) in judging.PASS_GRADES}
    now = [c for c in courses if not letter_grade(c) and c.get('학수번호') not in passed] if at[2] else []
    taking = {}
    for c in now:
        kind = re.sub(r'\s+', '', str(c.get('이수구분') or '')).split('-')[0]
        for name in {'전체', _kind_group(c), kind}:
            taking[name] = taking.get(name, 0) + float(c.get('학점') or 0)
    finished = at[3][0] - (1 if at[2] else 0)
    return Standing(finished, {k: float(v or 0) for k, v in had.items()}, taking, by_term=_earned_by_term(courses)[:finished])


def _earned_by_term(courses):
    """정규 학기 차례대로 그 학기에 얻은 학점. 다시 들은 과목은 마지막 것만 센다."""
    terms_, last = {}, {}
    for c in courses:
        key = (str(c.get('년도')), str(c.get('학기'))[:1])
        if key[1] in ('1', '2') and str(c.get('학기')).strip() in ('1', '2', '1학기', '2학기'):
            terms_.setdefault(key, 0.0)
            if letter_grade(c) in judging.PASS_GRADES:
                last[c.get('학수번호') or id(c)] = (key, float(c.get('학점') or 0))
    for key, credit in last.values():
        terms_[key] += credit
    return tuple(terms_[k] for k in sorted(terms_))


_DONE = re.compile(
    r'^[^.?!]{0,50}?(?:마치|마쳤(?!을|으면)|마친|끝났(?!을|으면)|끝난(?!\s*다)|끝냈|끝내|끝나고|끝낸|다녔|다닌|들었(?!을|으면)|들은|들어버|이수했(?!을|으면)|이수한|이수하고|지났|지나고)'
    r'|^\S{0,2}까지[^.?!]{0,30}?\d\s*(?:학점)?\s*(?:인데|이에요|이고|입니다|예요|이야|이면)'
    r'|^\s*(?:다\s*)?끝(?=\s*$|[.,!~ㅋㅎ])'
)
_NOW_IN = re.compile(r'^\S{0,2}\s*(?:재학|다니는|듣는|인데|이에요|예요|입니다|이고|이야|임)')
_COUNTED = {'첫': 1, '한': 1, '두': 2, '세': 3, '네': 4, '다섯': 5, '여섯': 6, '일곱': 7}


def finished_terms(text):
    """'1학년 마쳤고', '첫 학기에 … 들었는데', '지금 3학년 1학기인데' → 마친 정규 학기의 수. 읽지 못하면 None."""
    text = re.sub(r'(?<![\d.\-])([1-4])\s*-\s*([12])(?![\d.\-])', r'\1학년 \2학기', text)
    up = re.search(r'([2-4])\s*학년\s*(?:으로|에|이)?\s*(?:올라|되는|되고|됐|돼|시작)', text)
    if up:
        return (int(up[1]) - 1) * 2
    year, done = None, []
    found = list(re.finditer(r'([1-4])\s*학년(?:\s*([12])\s*학기)?|(?<![\d가-힣])([12])\s*학기', text))
    for m, after_it in zip(found, [*found[1:], None]):
        year = int(m[1]) if m[1] else year
        term, after = m[2] or m[3], text[m.end() : after_it.start() if after_it else None]
        if not year or re.search(r'(?:다음|담|이번)\s*$', text[: m.start()]) or re.match(r'\s*(?:이\s*|을\s*)?(?:끝날|마칠|끝나면|마치면)', after):
            continue
        if m[2] and _NOW_IN.search(after):
            return (year - 1) * 2 + int(term) - 1
        if not term and _NOW_IN.search(after):  # '3학년인데' — 몇 학기를 마쳤는지는 모름
            continue
        if _DONE.search(after):
            done.append((year - 1) * 2 + int(term or 2))
    if done:
        return max(done)
    m = re.search(r'(?<![가-힣\d])(첫|한|두|세|네|다섯|여섯|일곱|\d)\s*학기', text)
    if m and '학년' not in text and _DONE.search(text[m.end() :]):
        return _COUNTED.get(m[1]) or int(m[1])
    return None


_IN_READING = re.compile(r'(전공\s*필수|전공\s*선택|전공|기초\s*교양|균형\s*교양|교양|자유\s*선택|총)(?:\s*총)?\S{0,2}\s*(\d{1,3})\s*학점')
_TOOK = re.compile(r'이수한|들은|취득한|이수했|들었|수강한|수강했')


# '2학년 1학기에 잡혀있는 18학점은 뭘로 채워?' — 배분표의 학점이지 들은 학점이 아니다
_OF_PLAN = re.compile(r'(?:잡혀|짜여|배[분정]된|배정돼)\s*(?:있는|있던|진)?\s*\d+\s*학점')


def _from_words(sel, said):
    """학생이 말한 학점과 학기. 고르기가 풀어 쓴 문장은 '이수한'처럼 이미 들은 것을 적은 부분만 보고, 학생의 말이 앞선다."""
    said = [x for x in said if not _OF_PLAN.search(x)]
    finished = next((n for n in map(finished_terms, reversed(said)) if n is not None), None)
    reading = str(sel.get('question_resolved') or '')
    if finished is None:
        finished = finished_terms(reading)
    took = _TOOK.search(reading)
    had = {}
    for m in _IN_READING.finditer(reading[: took.end()] if took else ''):
        name = re.sub(r'\s+', '', m[1])
        had.setdefault('전체' if name == '총' else name, float(m[2]))
    heard = (sel.get('said_credits') or {}).get('들음') or []
    heard = heard.items() if isinstance(heard, dict) else heard
    had.update({part or '전체': float(v) for part, v in heard if v is not None})
    had = told_credits.complete({**had, **told_credits.read(said, finished)})
    if finished and _bare(had):
        total = told_credits.bare_total(said, reading)
        if total and total >= sum(had.get(k) or 0 for k in ('전공', '교양')):
            had['전체'] = total
    finished, had = _with_years(said, finished, had)
    if not finished or not 0 < finished <= 8 or not had:
        return None
    now = told_credits.taking_now(said, reading) if '전체' in had else None
    return Standing(finished, had, {'전체': now} if now else {}, said=True)


def _bare(had):
    """총 학점을 아직 읽지 못했는가."""
    return '전체' not in had


def _with_years(said, finished, had):
    """'(2학년 1학기에 15학점) 1학년 때는 36학점 들었거든요' — 지난 학년을 따로 말하면 그 뒤 학기에 말한 학점과 더한다."""
    years = told_credits.years_told(said)
    if not years or not finished or len(said) < 2:
        return finished, had
    past = [x for x in said if not told_credits.years_told([x])]
    ends = [n for n in map(finished_terms, past) if n]
    if not ends or max(ends) <= max(years) * 2 or set(years) != set(range(1, (max(ends) + 1) // 2)):
        return finished, had
    later = told_credits.by_term_total(past)
    return (max(ends), {'전체': sum(years.values()) + later}) if later else (finished, had)


# ── 셈 ──

_ROWS = {name: rows for name, _pattern, rows, _field in term_plan.KIND_ROWS}


def _planned(kg, name, upto):
    """배분표에서 그 구분을 그 학기까지 더한 학점."""
    credits = term_plan.plan(kg) if name == '전체' else term_plan.plan_of(kg, _ROWS[name])
    return sum(credits[:upto]) if credits else None


def _first_term(kg, name):
    """그 구분의 학점이 처음 배분된 학기(몇째 정규 학기)."""
    return next((i for i, credits in enumerate(term_plan.plan_of(kg, _ROWS[name]), 1) if credits), 0)


def _named(name):
    return '총 학점' if name == '전체' else name


def _gap(had, planned):
    diff = had - planned
    if not diff:
        return '배분표와 같음'
    return '배분표보다 %s학점 %s' % (number_text(abs(diff)), '많음' if diff > 0 else '적음')


def _lines(kg, names, had, upto):
    """구분마다 '배분표 34학점 | 이수 26학점 | 8학점 적음'."""
    return {
        _named(name): '배분표 %s학점 | 본인 %s학점 | %s'
        % (number_text(_planned(kg, name, upto)), number_text(had[name]), _gap(had[name], _planned(kg, name, upto)))
        for name in names
    }


def _to_compare(standing, asked):
    """견줄 구분들. 구분을 말하지 않았으면 총 학점을 앞에 두고 교양·전공을 함께 본다."""
    wanted = [k for k in asked if k in standing.had]
    if asked and not wanted:
        return []
    if {'전공', '교양'} <= set(wanted) and '전체' in standing.had:  # 둘을 다 말했으면 합쳐서도 견준다
        return ['전체', *wanted]
    return wanted or [k for k in ('전체', '교양', '전공') if k in standing.had]


def _status(kg, standing, names):
    first, upto = names[0], standing.finished
    gaps = {k: standing.had[k] - _planned(kg, k, upto) for k in names}
    diff, short = gaps[first], [k for k in names[1:] if gaps[k] < 0]
    if diff >= 0 and short:
        verdict = '%s은 늦지 않았고(계획%s), %s이 배분표보다 적음' % (
            _named(first),
            '과 같음' if not diff else '보다 %s학점 많음' % number_text(diff),
            ', '.join('%s %s학점' % (k, number_text(-gaps[k])) for k in short),
        )
    elif diff >= 0:
        verdict = '늦은 편이 아님(계획%s)' % ('과 같음' if not diff else '보다 %s학점 많음' % number_text(diff))
    else:
        verdict = '계획보다 %s학점 적음%s' % (number_text(-diff), '(거의 계획대로임)' if diff >= -3 else '(그만큼 늦은 편)')
    text = '%s — %s까지 배분된 %s %s학점, 본인 %s학점' % (
        verdict,
        level_term(upto),
        _named(first),
        number_text(_planned(kg, first, upto)),
        number_text(standing.had[first]),
    )
    more = ['%s은 %s' % (_named(k), _gap(standing.had[k], _planned(kg, k, upto))) for k in names[1:]]
    return text + ('. 나누어 보면 ' + ', '.join(more) if more else '')


def _target(standing, until):
    """맞추려는 때가 몇째 정규 학기인가."""
    kind, value = until
    done = standing.finished + (1 if standing.taking else 0)
    if kind == '학기':
        return value if value > standing.finished else None
    after = done + 1
    if value and (after - value) % 2:
        after += 1
    return after if after <= 8 else None


def _catch_up(kg, standing, names, upto):
    """'19학점 — 1학년 2학기까지 배분된 34학점에서 본인 15학점을 뺀 값'."""
    first = names[0]
    had = {k: standing.had[k] + standing.taking.get(k, 0) for k in names}
    need = {k: max(0, _planned(kg, k, upto) - had[k]) for k in names}
    text = '%s %s학점 — %s까지 배분된 %s학점에서 본인 %s학점%s을 뺀 값' % (
        _named(first),
        number_text(need[first]),
        level_term(upto),
        number_text(_planned(kg, first, upto)),
        number_text(had[first]),
        '(지금 듣는 과목을 모두 통과했을 때)' if standing.taking else '',
    )
    if not need[first]:
        text = '더 채울 것이 없음 — %s까지 배분된 %s %s학점을 이미 채움(본인 %s학점)' % (
            level_term(upto),
            _named(first),
            number_text(_planned(kg, first, upto)),
            number_text(had[first]),
        )
    parts = ['%s %s학점' % (k, number_text(need[k])) for k in names[1:]]
    count = upto - standing.finished - (1 if standing.taking else 0)
    each = need[first] / count if count > 1 else 0
    return text, ', '.join(parts), '%s개 학기로 똑같이 나누면 학기마다 %s학점' % (count, number_text(each)) if each else None


_MEANS = '학기마다 학점을 나누어 놓은 계획(원문 16쪽)이고, 그 학기에 꼭 채워야 한다는 규정은 자료에 없음'
_ALSO = re.compile(r'그리고|궁금하고|이랑\s*또|또\s*(?:하나|궁금)|\?[^?]{6,}\?')


def compare(kg, user, sel, said, judged):
    """배분표와 견준 값을 답에 넣는다."""
    asked, q = sel.get(ASKED), said[-1]
    if not asked or not isinstance(user, dict):
        return user
    if asked['꼴'] == '상태' and term_plan.PACE_KEY in str(user):  # term_plan.pace가 이미 견주었음
        return user
    if judged:
        standing = _from_transcript(judged) if is_judged(judged) else None
        if not standing:  # 2026 교육과정이 아닌 학생에게 이 배분표를 대지 않는다
            return user
    elif asked['성적표'] or not is_current_curriculum(kg, sel):
        return user
    else:
        standing = _from_words(sel, said)
    if asked['꼴'] == '표':
        return _with_table(kg, user, sel, said, standing)
    if not standing:
        return user
    names = _to_compare(standing, asked['구분'])
    if not standing.finished or any(_planned(kg, k, 1) is None for k in names):
        return user
    if not names:  # 견줄 구분의 학점을 말하지 않았으면 셈한 답 대신 표를 준다
        return _with_table(kg, user, sel, said, standing)
    row = {}
    if asked['꼴'] == '맞추기':
        upto = _target(standing, asked['때'])
        if not upto:
            return _with_table(kg, user, sel, said, standing)
        what = '%s까지 배분표에 맞추려면 더 이수할 학점' % level_term(upto)
        answer, parts, each = _catch_up(kg, standing, names, upto)
        row.update({'나누어 보면': parts, '학기마다': each})
        read_as = '%s까지 학기별 배분표에 맞추려면 앞으로 몇 학점을 더 이수해야 하는지 묻는다' % level_term(upto)
    else:
        kind, at = asked['때']
        if kind == '학기' and at < standing.finished:  # 지난 학년만 따로 물은 것
            return _with_table(kg, user, sel, said, standing)
        what = '지금까지 이수한 학점과 학기별 배분표(16쪽)의 비교'
        answer = _status(kg, standing, names)
        row['구분별'] = _lines(kg, names, standing.had, standing.finished)
        if standing.taking:
            total = {k: standing.had[k] + standing.taking.get(k, 0) for k in names}
            row['지금 듣는 과목을 모두 통과하면'] = _lines(kg, names, total, standing.finished + 1)
        starts = _first_term(kg, '전공필수')
        if set(names) & {'전체', '전공'} and starts > standing.finished:
            row['전공필수'] = '배분표에서 %s부터 있으므로 아직 밀린 것이 없음' % level_term(starts)
        read_as = '지금까지 학기별 배분표만큼 이수했는지 묻는다'
    if asked['꼴'] == '상태' and not any(_compares(x, False) for x in said[:-1]):  # 같은 대화에서 한 번만
        row['배분표의 뜻'] = _MEANS
    if standing.said:
        row['기준'] = '학생이 말한 학점'
    row = {k: v for k, v in row.items() if v}
    if _ALSO.search(q) or len(q) > 90:  # 다른 것도 함께 물었으면 나머지 근거를 그대로 둔다
        return add_row(user, {'계산': what, '답': answer, **row}, '%s — 이 가운데 하나는 %s. 그 답은 "계산"의 첫 줄로 쓴다' % (user.get('질문 풀이') or q, read_as))
    return answer_with(user, what, answer, read_as, **row)


def _aimed(said, finished):
    """'그 학기에 몇 학점 들어야 돼'가 맞추려는 때(몇째 학기까지). 이번 말에 때가 없으면 앞의 세 질문에서 잇는다."""
    if re.search(r'짜여|잡혀|배[분정]된', said[-1]) or re.search(r'원래', said[-1]) and not re.search(r'들어야|들으면', said[-1]):  # 배분표의 값만 물은 것
        return None
    split = re.search(r'나[누눠]|씩|늘리|늘려', said[-1]) and '졸업' not in said[-1]
    if not split and not pace_table.ASKS_AMOUNT.search(said[-1]):
        return None
    if re.search(r'막\s*학기|마지막\s*학기|(?<!\d)130(?!\d)', said[-1]) and finished < 8:
        return 8
    for q in reversed(said[-4:]):
        kind, at = _until(q)
        if kind == '다음' and at:  # '2학기에' → 다음에 오는 2학기
            at = finished + (1 if (finished + 1) % 2 == at % 2 else 2)
        elif kind == '다음' and re.search(r'다음\s*학기|담\s*학기', q):
            at = finished + 1
        if at and finished < at <= 8:
            return at
    return None


_TO_GRADUATION = re.compile(r'졸업\s*(?:까지|하려면|할\s*때까지)(?![^?]*(?:평균|평점|성적))[^?]{0,14}(?:몇\s*학점|얼마나?\s*(?:남|더))')


def left_to_graduation(kg, user, sel, said, judged):
    """'(지금까지 61학점, 그중 교양 37 전공 24) > 졸업까지는 총 몇 학점 남은 거예요?' — 총 학점을 앞에서 말했는데 이번 값만 보면 전공만 센다."""
    q = said[-1]
    if judged or len(said) < 2 or len(q) > 40 or not _TO_GRADUATION.search(q) or _kinds_in(q) or _SUPPOSES.search(q) or not is_current_curriculum(kg, sel):
        return user
    if any('졸업' in str(r.get('계산')) for r in user.get('계산') or [] if isinstance(r, dict)):
        return user
    had, goals = told_credits.read(said, None), required_credits(kg)
    if had.get('전체') is None or any(goals.get(k) is None for k in (None, '교양', '전공')):
        return user
    over = max(0, had.get('교양', 0) - (credit_cap(kg) or had.get('교양', 0)))  # 상한을 넘긴 교양은 졸업학점에 들어가지 않는다
    parts = {k: max(0, goals[k] - had[k]) for k in ('전공', '교양') if k in had}
    left = max(0, goals[None] - (had['전체'] - over), sum(parts.values()))
    answer = '%s학점(%s − %s)' % tuple(number_text(v) for v in (left, goals[None], had['전체'] - over))
    if left != goals[None] - had['전체'] + over:
        answer = '%s학점(전공과 교양의 모자란 학점을 모두 채워야 함)' % number_text(left)
    row = {'그 가운데 ' + k: '%s학점' % number_text(v) for k, v in parts.items()}
    return answer_with(user, '졸업까지 남은 학점', answer, '지금까지 말한 학점으로 졸업까지 남은 학점이 모두 몇 학점인지 묻는다', 전제='말씀하신 학점이 맞다면', **row)


_SUM_UNTIL = re.compile(r'누적|까지\s*(?:\S+\s+){0,3}(?:이수해야|들어야|채워야|있어야|배[분정]된)')


def planned_until(kg, user, sel, said, judged):
    """'3-2까지 다녔는데 원래 이쯤이면 몇 학점쯤 있어야 해?' — 본인 학점을 말하지 않고 그때까지의 배분만 물었다. 모델이 여섯 학기를 더하면 틀린다."""
    gist = str(sel.get('question_resolved') or '')
    if judged or sel.get('nodes') != ['I.TERM_PLAN'] or not _SUM_UNTIL.search(gist) or not re.search(r'몇|얼마|총', said[-1]) or not is_current_curriculum(kg, sel):
        return user
    upto = finished_terms(said[-1]) or (_until(gist)[1] if _until(gist)[0] == '학기' else None)
    if not upto or not 0 < upto <= 8 or not pace_table.planned(kg, '전체', 1):
        return user
    names = _kinds_in(said[-1]) or ['전체', '교양', '전공']
    values = {_named(k): '%s학점' % number_text(pace_table.planned(kg, k, upto)) for k in names if pace_table.planned(kg, k, upto) is not None}
    return add_row(user, {'계산': '%s까지 배분된 학점의 합(16쪽 배분표)' % level_term(upto), **values, '배분표의 뜻': _MEANS})


def _with_table(kg, user, sel, said, standing):
    """학기마다의 표와 앞 대화를 준 작성 입력. 견줄 배분표가 없는 자료면 그대로 둔다."""
    asked = sel[ASKED]
    if not standing or not standing.finished or not pace_table.planned(kg, '전체', 1):
        return user
    kinds = {k for text in [*said[-3:], str(sel.get('question_resolved') or '')] for k in _kinds_in(text)}
    aim = _aimed(said, standing.finished)
    row = pace_table.build(kg, standing, kinds, bool(re.search(r'배분|계획|원래|권장|표\s*대로', said[-1])), aim, said[-1])
    if _AS_CURRENT.search(said[-1]):
        row['함께 알릴 것'] = '2026 교육과정의 배분표로 셈한 값이고, 이전 학번 학생에게 실제로 적용되는 기준은 다를 수 있음'
    sel[BY_TABLE] = True
    note = answer_with(user, row.pop('계산'), None, **{})
    gist = str(sel.get('question_resolved') or '').strip().rstrip('.')
    if re.search(r'배분\S*\s*학점\S*\s*(?:몇|얼마)', gist) and not re.search(r'배분|원래|계획|짜여|잡혀', said[-1]):  # '몇 학점 들어야 돼'를 그 학기의 배분을 물은 것으로 풀어 쓴 문장
        gist = ''
    if aim and re.search(r'총\s*(?:몇|얼마)|졸업|최소', gist):  # '전공은 얼마 들으면 돼요'를 졸업까지의 학점으로 풀어 쓴 문장
        gist = ''
    if '졸업' in gist and '졸업' not in said[-1]:  # 고르기가 졸업 요건으로 풀어 쓴 문장은 견주는 기준을 헷갈리게 한다
        gist = ''
    note['질문 풀이'] = '%s — %s%s' % (said[-1].strip(), gist + '. ' if gist else '', pace_table.how(said[-1]))
    if '이수 내역' in note:
        note['처리'] = pace_table.OWN_RECORD
        note['이수 내역'] = pace_table.courses_only(note['이수 내역'])
    if user.get('계산 기준 안내'):
        row['함께 알릴 것'] = user['계산 기준 안내']
    note['계산'] = [{'계산': pace_table.KEY, **row}]
    if asked['앞 대화']:
        note['앞 대화'] = asked['앞 대화']
    return note


RULES = (compare,)
