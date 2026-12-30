"""이수 내역의 과목 기록과 편성표의 과목을 짧은 글로 적는 도우미."""

from . import judging

MAX_LIST = 12  # 한 줄에 이름을 다 적는 과목 수


def grade_of(course):
    """성적(대문자). 아직 없으면 빈 글."""
    return (course.get('성적') or '').strip().upper()


def passed(course):
    """학점을 얻은 성적인가."""
    return grade_of(course) in judging.PASS_GRADES


def term(course):
    """'2025-1'"""
    return '-'.join(str(x) for x in (course.get('년도'), course.get('학기')) if x not in (None, ''))


def state(course):
    """이수했는지·수강 중인지."""
    if passed(course):
        return '이수함(성적 %s)' % course.get('성적')
    if not grade_of(course):
        return '수강 중(성적이 아직 없음)'
    return '학점을 얻지 못함(성적 %s)' % course.get('성적')


def catalog(kg, node):
    """편성표의 학점·이수구분·영역: '3학점 전공필수'."""
    attrs = node.get('attrs') or {}
    credits = '%s학점' % attrs['credits'] if attrs.get('credits') is not None else None
    return ' '.join(str(x) for x in (credits, attrs.get('classification'), attrs.get('area')) if x)


def offered(node):
    """편성표의 학년·학기(교양은 학기만)."""
    from . import rule_evidence

    attrs = node.get('attrs') or {}
    year, semester = rule_evidence._when(attrs)
    return ' '.join(x for x in (year if attrs.get('year') else '', semester if attrs.get('term') else '') if x)


def with_credits(course):
    """'데이타통신 3학점'"""
    return '%s %s학점' % (course.get('과목명'), judging._num(course.get('학점') or 0))


def with_grades(courses):
    """'데이타통신 F, 이산수학 D0'"""
    return ', '.join('%s %s' % (c.get('과목명'), c['성적']) for c in courses)


def names(courses):
    """과목마다 이름과 학점. 과목이 없거나 너무 많으면 None."""
    return ', '.join(map(with_credits, courses)) if 0 < len(courses) <= MAX_LIST else None
