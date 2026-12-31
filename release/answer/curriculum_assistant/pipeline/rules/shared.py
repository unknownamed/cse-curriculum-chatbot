"""규칙 파일들이 함께 쓰는 도움 함수와 정규식.

차례: 구분·학기의 이름 → 질문 읽기(정규식, 과목 이름 찾기) → 글자와 수 → 기준 학점 → 성적표 판정 읽기 → 작성 입력 고치기 → 오류 막기."""

import copy
import functools
import os
import re
from decimal import Decimal

from ..graduation import transcript_context
from ..understanding import credit_observations

# 이수구분과 학기의 이름

WITHIN = {
    '전공필수': '전공',
    '전공선택': '전공',
    '최소전공': '전공',
    '심화전공': '전공',
    '기초교양': '교양',
    '균형교양': '교양',
    '확대교양': '교양',
    '교양잔여': '교양',
}

KIND_ABBREVIATIONS = {
    '전필': '전공필수',
    '전선': '전공선택',
    '기교': '기초교양',
    '균교': '균형교양',
    '확교': '확대교양',
}

# 짧게 이어 물은 구분: '(졸업까지 몇 학점 남음 > 전공만 보면 >) 교양은'
KIND_WORDS = {
    '기초교양': '기초교양',
    '기교': '기초교양',
    '균형교양': '균형교양',
    '균교': '균형교양',
    '교양': '교양',
    '전공필수': '전공필수',
    '전필': '전공필수',
    '전공선택': '전공선택',
    '전선': '전공선택',
    '전공': '전공',
}

KINDS = (
    ('전공필수', r'전공\s*필수|전필'),
    ('전공선택', r'전공\s*선택|전선'),
    ('기초교양', r'기초\s*교양'),
    ('균형교양', r'균형\s*교양|균교'),
    ('확대교양', r'확대\s*교양|확교'),
)

TERMS = {
    '1': ['1학기'],
    '2': ['2학기'],
    '1,2': ['1학기', '2학기'],
    '하계': ['하계 계절학기'],
    '동계': ['동계 계절학기'],
    '하계동계': ['하계 계절학기', '동계 계절학기'],
}

# 질문 읽기

# 질문이 무엇을 묻는가(때·학점·성적·영문명·번호·이수구분) — 왼쪽은 묻는 말, 오른쪽은 풀이가 그것을 담았다고 볼 말
ASPECT = {
    '때': (
        r'언제|몇\s*학년|몇\s*학기|(?:무슨|어느|어떤)\s*(?:학기|학년)|열[려리림]|개설',
        r'언제|학기|학년|개설|편성|열리|열려|시기|시점|기간|때|연도|날짜|순서',
    ),
    '학점': (r'몇\s*학점|학점\S{0,2}\s*(?:몇|얼마)|(?:몇|얼마)\s*짜리', r'학점|몇|얼마'),
    '성적': (r'성적(?!표)|평점|몇\s*점|[A-F][+0쁠]', r'성적|평점|점수|등급|[A-F][+0]|평균'),
    '영문명': (r'영어로|영문|영어\s*이름', r'영문|영어'),
    '번호': (r'학수번호|과목\s*(?:번호|코드)|번호가?\s*뭐', r'번호|코드'),
    '교양': (r'교양|기교|균교|확교', r'교양|기초|균형|확대|영역|졸업|과목|전체|요건|범위'),
    '전공': (r'전공|전필|전선(?!배)', r'전공|필수|선택|전필|전선|졸업|과목|전체|요건|범위'),
    '이수구분': (
        r'필수\S{0,2}\s*(?:야|임|인가|이야|예요|에요)|선택\S{0,2}\s*(?:야|임|인가)',
        r'필수|선택|구분|의무|꼭|반드시',
    ),
}

PEOPLE = re.compile(r'친구|선배|후배|동기(?!\s*부여)|동생|언니|오빠|누나|(?<![가-힣])형(?:은|이|도|가)|(?<![가-힣])걔')

_TWO_MAJORS = (
    r'|두\s*개|둘\s*다|2\s*개|같이\s*(?:전공|하)|병행|투\s*전공|더블|하나\s*더|전공\s*(?:을|를)?\s*(?:추가|하나)'
)
_CAME_FROM = r'|왔|온\s|온지|오게|넘어|갈아|건너|이동|소속|원래|다니다|다녔'

# 학생이 돌려 말한 신분
STATUS = {
    '부전공': r'부전|부\s*전공|복수|복전|다전공|2\s*전공|제\s*2|이중' + _TWO_MAJORS,
    '복수전공': r'부전|부\s*전공|복수|복전|다전공|2\s*전공|제\s*2|이중' + _TWO_MAJORS,
    '연계전공': r'연계|융합|다전공' + _TWO_MAJORS,
    '융합전공': r'융합|연계|다전공' + _TWO_MAJORS,
    '전과': r'전과|옮|바꾸|바꿔|바꿨|바꾼|바뀌|변경|포기|타\s*(?:학)?과|다른\s*(?:학)?과|들어오|들어온|들어왔|들어가|입학'
    + _CAME_FROM,
    '편입': r'편입|옮|전문대|타대|방통대|다른\s*(?:대|학교)|들어오|들어온|들어왔|들어가|입학|졸업하고' + _CAME_FROM,
    '재입학': r'재입학|다시|자퇴|제적|입학|돌아|그만|관두|관뒀|복학|휴학',
}

MUST = re.compile(
    r'(?:꼭|반드시|무조건|필수로?|의무)\S{0,3}\s*(?:\S+\s+)?(?:들|이수|해야|인가|야|임|에요|예요)|(?:안|못)\s*(?:들으면|하면|들어도|해도)|(?:들어야|이수해야|해야)\s*(?:돼|되|하|해|함|됨|만)|필수(?:야|임|예요|에요|인가|인지|냐|죠|지)'
)

WHAT_TAKE = re.compile(r'(?:뭐|뭘|무엇|무슨|어떤|어느|언제|몇|얼마|어디)')

WHAT = re.compile(r'(?:뭐|뭘|뭣|무엇|무슨|어떤|어느)\S{0,3}\s*(?:\S{1,6}\s+){0,2}(?:들어야|이수해야|채워야|해야)')

ONE_MORE = re.compile(
    r'(전공\s*선택|전선|전공|교양|자유\s*선택|자선)\s*(?:과목\s*)?(하나|한|둘|두|셋|세|[1-4])\s*(?:과목|개)?\s*(?:만|정도)?\s*(?:더\s*)?(?:만\s*)?(?:들|듣|이수|추가|하(?=[면고])|넣|채우|신청)'
)

GRADE_ASK = re.compile(
    r'^(?:그거|그과목|그건|그럼|근데|아)*(?:내|제|나)?(?:성적|점수)(?:은|이|도)?(?:뭐|머|몇|어떻게|어케|얼마|무엇)\S{0,10}$|^(?:그거|그과목|그건)(?:은|이)?(?:몇점|뭐받|성적)\S{0,10}$'
)

ORDER = re.compile(
    r'(먼저|빨리|일찍|앞|늦게|나중에|뒤에|같은\s*학기|같이|동시에)\S{0,2}\s*(?:에\s*)?(?:열|나오|나와|개설|듣|들|배우|배워|있)'
)

KIND_ONLY_QUESTION = re.compile(
    r'^(?:그럼|그러면|근데|그리고|아|그)?(기초교양|기교|균형교양|균교|교양|전공필수|전필|전공선택|전선|전공)(?:학점)?(?:쪽|만보면|만|부분)?(?:은|는|도|으로는|으론|에서는|에선)?(?:그럼)?(?:요|얼마나|얼마|몇학점|몇|남았어|남음|남아|어때|어떻게돼|몇인데|이에요|예요)*$'
)

AS_MAJOR = re.compile(
    r'^(?:그럼|그러면|근데)?(?:그거|그건|그것도|그게|그학점은|그학점도)?(?:은|는|도)?(전공|전선|교양|자유선택)(?:으로|학점으로|선택으로)?(?:도)?(?:쳐|인정|들어가|세|잡)\S{0,8}$'
)

SPORT = re.compile(r'운동|체육|스포츠')

CREDIT_Q = re.compile(r'([1-6])\s*학점\s*(?:짜리|과목)')

# 가리키는 말
POINT = re.compile(
    r'그거|그것|그게|그건|그걸|그\s*과목|걔|얘|이거|이것|한\s*번에|(?:둘|셋|넷)\s*다|(?:두|세|네)\s*(?:개|과목)\s*(?:다|모두)|다시'
)

TESTS = (
    ('IELTS', r'아이엘츠|아이엘티에스|ielts'),
    ('HSK', r'(?<![A-Za-z])hsk'),
    ('JLPT', r'(?<![A-Za-z])jlpt'),
    ('듀오링고', r'듀오링고|duolingo'),
    ('토셀', r'토셀|tosel'),
    ('PTE', r'(?<![A-Za-z])pte(?![A-Za-z])'),
)

# 다른 사람·다른 유형·다른 때를 가리키는 말
ELSE = re.compile(
    r'친구|선배|후배|동기|동생|(?<![가-힣])형|언니|오빠|누나|걔|애들|학생들|신입생|편입|전과|부전공|복수|복전|연계|융합전공|보통|일반적|원칙|원래|다른\s*사람|\d\s*학번|학년|학기'
)


def courses_in_order(kg, text):
    """글에 이름이 적힌 과목을 나온 차례로."""
    left, found = flat(text), []
    for course in sorted(kg.courses.values(), key=lambda c: -len(c['name'])):
        name = re.sub(r'\s+', '', course['name'].split('(')[0])
        if len(name) >= 3 and name in left:
            found.append((left.index(name), course))
            left = left.replace(name, '□' * len(name))
    return [course for _at, course in sorted(found, key=lambda x: x[0])]


def courses_named(kg, text):
    """글에 나온 과목 — 온 이름과, 한 과목으로만 이어지는 줄임말('운체', '데통')."""
    found = list(courses_in_order(kg, text))
    seen = flat(' '.join(c['name'] for c in found))
    for word in re.findall(r'[가-힣A-Za-z0-9]{2,14}', str(text)):
        word = re.sub(r'(?:이랑|랑|하고|과|와|은|는|을|를|도|만)$', '', word)
        if len(word) < 2 or word in seen or re.fullmatch(r'(?:전공|교양|학점|졸업|필수|선택)(?:이|가|에|의|로)', word):
            continue
        courses = {kg.courses[i]['name']: kg.courses[i] for i in _codes_called(kg, word) if i in kg.courses}
        if len(courses) == 1 and next(iter(courses)) not in [c['name'] for c in found]:
            found += courses.values()
    return found


def _codes_called(kg, word):
    """이 말로 부르는 과목들의 학수번호(이름이 그대로 맞는 것 먼저, 없으면 줄임말)."""
    from ..understanding import confirmation

    for form in confirmation._forms(word):
        key, index = confirmation._key(form), confirmation.index(kg)
        codes = sorted(index.key.get(key) or []) or confirmation.shortened(index, key)
        if codes:
            return codes
    return []


# 글자와 수


def flat(text):
    """띄어쓰기를 뺀 글."""
    return re.sub(r'\s+', '', str(text or ''))


def bare(text):
    """띄어쓰기와 문장부호·웃음 글자를 뺀 글."""
    return re.sub(r'[?？.~!ㅋㅎㅠㅜ^…,]', '', flat(text))


def flat_no_marks(text):
    """띄어쓰기와 문장부호를 뺀 글."""
    return re.sub(r'[\s?？!！.~,…]+', '', str(text or ''))


def area_key(area):
    """가운뎃점·쉼표를 다르게 적은 영역 이름을 같게 본다."""
    return re.sub(r'[·ㆍ・,\s]', '', str(area or ''))


COUNT_WORDS = {'하나': 1, '한': 1, '둘': 2, '두': 2, '셋': 3, '세': 3, '넷': 4, '네': 4, '다섯': 5}

COUNT_WORDS_ALL = {'한': 1, '하나': 1, '두': 2, '둘': 2, '세': 3, '셋': 3, '네': 4, '넷': 4}

COUNT_PATTERN = r'(\d+|하나|한|둘|두|셋|세|넷|네|다섯)'


def count_word(word):
    """'두' → 2, '3' → 3."""
    return int(word) if str(word).isdigit() else COUNT_WORDS[word]


JOSA = {'가': '이', '는': '은', '를': '을', '와': '과', '로': '으로'}


def with_josa(word, after_consonant, after_vowel):
    """한글로 끝나는 낱말에 받침에 맞는 조사를 붙인다."""
    return word + (after_consonant if (ord(word[-1]) - 0xAC00) % 28 else after_vowel)


def with_josa_any(word, after_consonant, after_vowel):
    """with_josa와 같되, 한글이 아닌 글자로 끝나면 받침이 없는 것으로 본다."""
    last = ord(str(word)[-1])
    return word + (after_consonant if 0xAC00 <= last <= 0xD7A3 and (last - 0xAC00) % 28 else after_vowel)


def to_json(value):
    """수를 군더더기 없이 적는다(3.0 → '3')."""
    return '%g' % value


def number_text(value):
    """수나 숫자 글자를 군더더기 없이 적는다('3.0' → '3')."""
    return '%g' % float(value)


def number_or_zero(value):
    """number_text와 같되, 빈 값은 '0'."""
    return '%g' % float(value or 0)


def decimal_text(value):
    """Decimal을 군더더기 없이 적는다(Decimal('30.0') → '30')."""
    return format(Decimal(value).normalize(), 'f')


# 기준 학점


def required_credits(kg):
    """구분마다의 기준 학점 {'교양': 34.0, …, None: 졸업학점}. 자료에 없는 구분은 빠진다."""
    from ..understanding.student_conditions import need_of

    return {part: float(credits) for part, credits in need_of(kg).items() if credits is not None}


def credit_cap(kg):
    """졸업학점으로 인정하는 교양 학점의 상한. 자료에 없으면 None."""
    node = kg.by_role('credit_cap')
    return kg.nodes[node]['attrs'].get('value') if node else None


def ordinary(kg, sel):
    """자료 연도 교육과정의 요건이 그대로 걸리는 학생인가. 편입생·전과생처럼 유형을 밝혔거나 적용연도가 다르면 아니다."""
    sel = sel or {}
    return credit_observations.basis(kg, sel)['kind'] == 'current' and (sel.get('slots') or {}).get('student_type') in (
        None,
        kg.by_role('current_students'),
    )


def is_current_curriculum(kg, sel):
    """입학연도를 말하지 않았거나 자료 연도와 같은가."""
    return (sel.get('slots') or {}).get('admission_year') in (None, kg.curriculum['연도'])


# 자료에도 학사담당자 답에도 없지만 보통 이렇게 보는 것. 그래프에 넣지 않고 '학사담당자 확인'으로 적지 않으며, 답 끝에 학과에 확인하라는 말을 붙인다.
USUAL_FIELD, USUAL_DEPT = '이공계열', '컴퓨터공학과'

USUAL = '기준을 넘긴 교양·전공 학점으로 졸업 잔여학점을 채우는 셈은 보통 이렇게 하지만 교육과정 자료에 직접 적혀 있지 않아 학과에 확인 필요'

# 성적표 판정 읽기


def about_own_record(sel):
    """성적표를 넣은 학생이 자기 기록을 물었는가(규정과 함께 물은 것도)."""
    return sel.get(transcript_context.TARGET_KEY) in (transcript_context.OWN, transcript_context.BOTH)


def is_judged(judged):
    """성적표로 졸업요건을 판정한 결과가 있는가."""
    return bool(judged) and judged[0].get('결론') != '판정하지 않음'


def requirement_rows(result):
    """판정 결과의 요건 이름 → 그 줄."""
    return {row['요건']: row for row in result.get('요건별') or []}


def credit_sum(result, name):
    """그 요건에서 이 학생이 이수한 학점(글자)."""
    return str((requirement_rows(result).get(name) or {}).get('학생') or '')


def letter_grade(course):
    """성적표 과목의 성적('A+'). 아직 듣는 과목이면 빈 글자."""
    return (course.get('성적') or '').strip().upper()


# 작성 입력 고치기

ANSWER_FIRST = '"계산"의 답을 첫 문장의 결론으로 쓴다'

_KEEP = ('질문', '처리', '앞 대화', '이수 내역', '답하는 순서', '학생의 학기')


def put_row(note, row):
    """'계산' 칸의 맨 앞에 한 줄을 더한 작성 입력."""
    return dict(note, **{'계산': [row] + list(note.get('계산') or [])})


put_first = put_row


def add_row(user, row, read=None):
    """put_row와 같되, 질문 풀이를 주면 그것도 바꾼다."""
    return dict(user, **{'계산': [row] + list(user.get('계산') or []), **({'질문 풀이': read} if read else {})})


def answer_with(user, calc, ans, read=None, **more):
    """작성 입력을 프로그램이 정한 값 하나로 좁힌다. calc: 무엇을 셈했는가, ans: 그 답, read: 질문 풀이, more: 함께 줄 칸."""
    question = str(user.get('질문') or '').strip()
    row = dict({'계산': calc, '답': ans}, **{k.replace('_', ' '): v for k, v in more.items() if v})
    return dict(
        {k: v for k, v in user.items() if k in _KEEP},
        **{'질문 풀이': '%s — %s%s' % (question, (read + '. ') if read else '', ANSWER_FIRST), '계산': [row]}
    )


# 오류 막기


def guarded(at):
    """규칙이 뜻밖의 글에서 오류를 내도 답은 나가게 한다: 고르기 결과(at번째 인자)를 되돌리고 규칙을 쓰지 않은 것으로 본다. 시험할 때는 PV2_STRICT로 오류를 드러낸다."""

    def wrap(rule):
        @functools.wraps(rule)
        def run(*a, **k):
            if os.environ.get('PV2_STRICT'):
                return rule(*a, **k)
            selected = a[at]
            before = copy.deepcopy(selected)
            try:
                return rule(*a, **k)
            except Exception as error:
                selected.clear()
                selected.update(before)
                selected['규칙 오류'] = '%s %s: %s' % (rule.__name__, type(error).__name__, str(error)[:120])
                return a[1] if at == 2 else None

        return run

    return wrap
