"""과목 하나의 상태(열리는 학기, 이수 여부)와, 성적표·판정 결과에서 자주 꺼내는 값.

과목 목록(course_lists), 졸업까지 걸리는 학기(finish_time), 더 들을 때의 셈(added_credits)처럼
성적표 질문의 값을 만드는 파일들이 함께 쓴다. 여러 파일이 같이 쓰는 말 읽기(구분 이름, 아직 안 들은 것을 묻는 말)도 여기 둔다."""

import re

from . import judging, my_record

NOT_JUDGED = '판정하지 않음'  # 다른 학번·학과라 요건을 견주지 않은 결과
PASSED, TAKING, NOT_TAKEN = '이수함', '지금 듣는 중', '아직 이수하지 않음'
TERM_ORDER = {'1': 0, '하계': 1, '2': 2, '동계': 3}  # 한 해 안에서 학기가 오는 차례
LEAST_KEY = '모든 요건을 채우는 데 더 들어야 할 학점'
EACH_LEAST_KEY = '구분마다 더 들어야 하는 최소 학점'
IF_EXCESS_KEY = '넘긴 학점이 잔여학점에 들어간다면'
# '안 들은 거', '남은 거', '들어야 할 거' — 아직 이수하지 않은 과목을 말한 꼴
SAYS_NOT_YET = re.compile(
    r'(?:이수|수강)하지\s*(?:않|못)|듣지\s*(?:않|못)|(?:안|못)\s*들|미이수|남은|남았|(?:들을|이수할|수강할|채울)\s*수\s*있|(?:들어야|이수해야|수강해야)\s*(?:할|하)'
)

# (부르는 이름, 질문에서 찾는 말, 판정 결과의 요건 이름)
KINDS = (
    ('전공필수', r'전공\s*필수|전필', '전공필수 학점'),
    ('전공선택', r'전공\s*선택|전선', '전공선택 학점'),
    ('기초교양', r'기초\s*교양|기교', '기초교양 학점'),
    ('균형교양', r'균형\s*교양|균교', '균형교양 학점'),
    ('확대교양', r'확대\s*교양|확교', '확대교양'),
    ('전공', r'전공(?!\s*(?:필수|선택))', '전공 학점'),
    ('교양', r'(?<!기초)(?<!균형)(?<!확대)(?<!기초\s)(?<!균형\s)(?<!확대\s)교양', '교양 학점'),
)


def kinds_in(text):
    """글에 나온 이수구분 [(이름, 요건 이름)] — '전선이랑 균교' → 전공선택, 균형교양."""
    return [(name, item) for name, pattern, item in KINDS if re.search(pattern, text)]


def asks_course_list(sel):
    """고르기가 과목 목록을 물은 질문으로 읽었는가."""
    return bool(sel.get('list_courses')) or any(
        isinstance(asked, dict) and asked.get('연산') == '과목 목록' for asked in sel.get('물은 것') or []
    )


# 판정 결과
def is_judged(result):
    return result.get('결론') not in (None, NOT_JUDGED)


def entry_year(result):
    return (result.get('범위') or {}).get('입학연도')


def requirement_rows(result):
    return result.get('요건별') or []


def least_left(result):
    """모든 요건을 채우려면 더 들어야 하는 최소 학점. 계산하지 못했으면 None."""
    return (result.get(LEAST_KEY) or {}).get('최소')


# 편성표의 과목
def credits_of(node):
    return node['attrs'].get('credits') or 0


def with_credits(node):
    """'자료구조 3학점'."""
    return '%s %s학점' % (node['name'], judging._num(credits_of(node)))


def is_required(node):
    return node['attrs'].get('classification') == '전공필수'


def required_majors(kg):
    return [c for c in kg.courses.values() if is_required(c)]


def credit_cap(kg):
    """졸업학점으로 인정하는 교양의 최대 학점. 자료에 없으면 None."""
    node = kg.by_role('credit_cap')
    return kg.nodes[node]['attrs'].get('value') if node else None


def opens(node, term):
    """편성표의 개설 학기가 그 정규 학기(1|2)에 드는지. 개설 학기가 1·2학기로 적히지 않은 과목(하계·동계·이룸)은 None."""
    offered = str(node['attrs'].get('term') or '')
    return str(term) in offered.split(',') if re.fullmatch(r'[12](?:,[12])?', offered) else None


# 성적표
def grade(row):
    """성적표 한 줄의 성적(대문자). 아직 성적이 없으면 빈 글자."""
    return (row.get('성적') or '').strip().upper()


def is_passed(kg, node, courses):
    return any(grade(row) in judging.PASS_GRADES for row in my_record._find(kg, node, courses))


def is_taking(kg, node, courses):
    """성적이 아직 없는 기록이 있는가(지금 듣는 과목)."""
    return any(not grade(row) for row in my_record._find(kg, node, courses))


def state_of(kg, node, courses):
    if is_passed(kg, node, courses):
        return PASSED
    return TAKING if is_taking(kg, node, courses) else NOT_TAKEN


# 글
def courses_for(credits):
    """그 학점을 3학점짜리 과목으로 채우면 몇 과목인지(올림)."""
    return -(-credits // 3)


def level_term(nth):
    """입학부터 센 정규 학기 번째 → '2학년 1학기'."""
    return '%d학년 %d학기' % ((nth + 1) // 2, 2 - nth % 2)


def topic_particle(word):
    """받침에 맞춘 '은'·'는'."""
    return '은' if (ord(word[-1]) - 44032) % 28 else '는'
