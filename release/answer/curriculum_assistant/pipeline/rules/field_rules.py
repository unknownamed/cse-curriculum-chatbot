"""관심 분야로 과목을 찾는 질문: '인공지능 쪽으로 가고 싶은데 전공 뭐 들으면 돼?', '게임 과목 있어? 없으면 비슷한 거라도'.

자료에는 분야별 목록이 없어 그래프 조회로는 이름에 그 낱말이 든 과목만 나오거나 하나도 나오지 않는다.
그럴 때 편성표의 전공 과목을 모두 학년·학기와 함께 주고, 어느 과목이 그 분야와 가까운지는 작성 모델이 이름을 보고 고르게 한다."""

import re

from ..graduation import course_status
from .course_rules import kind_of
from .shared import _KEEP, courses_in_order, flat, number_text

_NEAR = r'(?:관련(?:된|이\s*있는|성이\s*있는|성\s*있는|한)?|연관(?:된|이\s*있는)?|유사(?:한)?|비슷한|가까운|이어지는)'
_FIELD = re.compile(
    r'(?P<topic>[가-힣A-Za-z0-9·()]{2,20}?)\s*(?:개발\s*)?(?:분야|쪽|계열)?\s*(?:과목이?\s*(?:있는지|없으면)[,\s]*(?:없으면\s*)?)?(?:과|와|에|의|으로|로)?\s*%s\s*(?:전공\s*)?(?:필수\s*|선택\s*)*(?:교과목|과목|수업|강의)'
    % _NEAR
)
# '보안 분야에 관심이 있어 어떤 전공 과목을', '게임 개발자가 되려면 어떤 과목을', '웹 개발에 도움이 되는 과목'
_WISH = re.compile(
    r'(?P<topic>[가-힣A-Za-z0-9·()]{2,20}?)\s*(?:분석|개발|설계)?\s*(?:(?:분야|쪽|업계|직무|직군|개발자|엔지니어|전문가|기획자|연구원)(?![가-힣]*\s*학점)|에\s*(?:도움|유용|유리|필요)|을?\s*(?:하고\s*싶|만들고\s*싶|배우고\s*싶))[^.]{0,45}?(?:교과목|과목|수업|강의)'
)
# 고르기가 이름에 든 낱말로 전공 과목을 찾은 조회. 낱말을 이름에서 찾는다는 것은 분야로 찾는다는 뜻이다
_BY_WORD = re.compile(r'(?:이름|영문명)[^\n]{0,24}?CONTAINS')
_CHOSE = re.compile(r'이름|영문명|능력|역량')
_TO_LEARN = re.compile(r'(?:만드는|만들기|배우는|배우기|되기|하기)[^.]{0,10}(?:위한|위해|필요한|좋은)[^.]{0,12}(?:과목|수업)')
_ONE_COURSE = re.compile(r'학수번호|이수구분|영문|개설\s*학기|전공능력|관련\s*학과')
_ASKS_WHICH = re.compile(r'(?:과목|수업|강의)[이은을들]{0,2}\s*(?:개설되어\s*|편성되어\s*|무엇|어떤|어느|목록|추천|알려|있|존재)|(?:어떤|무슨|어느)[^.]{0,20}(?:과목|수업|강의)')
_NO_TOPIC = re.compile(r'^(?:어느|어떤|이|그|저|한|다른|여러|전공|필수|선택|졸업|학점|학기|학년|\d.*)$')
# 과목을 바꿔 인정받는 이야기와 교양은 분야로 고르는 말이 아니다
_OTHER = re.compile(r'선수\s*과목|선이수|대체|대신|재수강|동일|인정|면제|교양|현장\s*실습|캡스톤|졸업\s*논문|요건|충족|합계|필수인지|학점(?!\s*(?:짜리|과목))')
_TOOK = re.compile(r'(?:이수한|이수했|들은|들었|수강한|수강했|취득한)')


def _found(sel):
    """고르기의 조회가 찾은 과목 코드. 조회하지 않았거나 실패했으면 빈 목록."""
    return list((sel.get('cypher_result') or {}).get('전체 과목코드') or [])


def _about_majors(kg, sel):
    """전공 과목을 물은 것인가 — 풀이나 조회 조건이 전공을 말했거나 전공 항목을 골랐다. 체육·글쓰기처럼 교양을 물은 것이면 아니다."""
    said = '%s %s' % (sel.get('question_resolved') or '', sel.get('cypher') or '')
    return bool(re.search(r'(?<!단일)(?<!단일 )전공', said)) or any(
        kg.nodes[i]['kind'] == '영역' and '전공' in kg.nodes[i]['name'] for i in sel.get('nodes') or [] if i in kg.nodes
    )


def _term(course):
    """'3학년 1학기'"""
    at = course['attrs']
    year, term = str(at.get('year') or ''), str(at.get('term') or '')
    year = {'전': '전 학년'}.get(year, year.replace('.', '·') + '학년')
    return '%s %s' % (year, term.replace(',', '·') + '학기' if re.fullmatch(r'[12](?:,[12])?', term) else '계절학기 등')


def _named(course):
    return '%s(%s학점)' % (course['name'], number_text(course['attrs'].get('credits') or 0))


def _majors(kg):
    return [c for c in kg.courses.values() if kind_of(c).startswith('전공')]


def _by_term(courses):
    groups = {}
    for c in courses:
        groups.setdefault(_term(c), []).append(_named(c))
    return {when: ', '.join(names) for when, names in sorted(groups.items())}


def asks_field(sel):
    """고르기가 풀어 쓴 질문이 관심 분야로 전공 과목을 찾는 말이면 그 분야를 적은 글, 아니면 None."""
    reading = str(sel.get('question_resolved') or '')
    hit = None if _OTHER.search(reading) else _FIELD.search(reading) or _WISH.search(reading)
    if hit and not _NO_TOPIC.match(hit['topic']):
        return hit['topic']
    if not _OTHER.search(reading) and (
        _BY_WORD.search(str(sel.get('cypher') or '')) and _ASKS_WHICH.search(reading) or _TO_LEARN.search(reading)
    ):
        return reading
    return None


def by_field(kg, user, sel, said, judged=None):
    """찾은 과목이 없을 때만 편성표의 전공 과목을 준다. 조회가 과목을 찾았으면 그 결과로 답한다."""
    reading = str(sel.get('question_resolved') or '')
    hit = asks_field(sel)
    if not hit or not _about_majors(kg, sel) or sel.get('route') not in ('LOOKUP', 'PERSONAL', 'NO_EVIDENCE'):
        return user
    if courses_in_order(kg, reading) and not _FIELD.search(reading) or _ONE_COURSE.search(reading):
        return user  # 과목 하나의 학기·학수번호 등을 물은 것이다
    found, topic = _found(sel), flat(hit)
    about_taken = bool(judged and _TOOK.search(reading))
    if found and not about_taken and (not _FIELD.search(reading) or _CHOSE.search(str(sel.get('cypher') or '').split('RETURN')[0])):
        return user  # 이름이나 전공능력으로 골라 찾은 것이면 그 결과로 답한다. 학년만 걸러 온 목록이면 분야는 아직 고르지 않은 것이다
    if not sel.get('cypher') and any(topic in flat(c['name']) for c in _majors(kg)):
        return user
    rows = {'편성표의 전공 과목(학년·학기별)': _by_term(_majors(kg))}
    how = '"계산"의 과목 이름을 보고 학생이 말한 분야와 가까운 과목을 모두 골라 학년·학기와 함께 알려 준다'
    if judged:
        courses = judged[1]
        if about_taken and any(
            course_status.state_of(kg, kg.courses[c], courses) != course_status.NOT_TAKEN for c in found if c in kg.courses
        ):
            return user
        state = {c['id']: course_status.state_of(kg, c, courses) for c in _majors(kg)}
        of = lambda s: [c for c in _majors(kg) if state[c['id']] == s]
        rows = {
            '이미 이수한 과목(교양 포함)': ', '.join(_taken_names(courses)) or '없음',
            '지금 듣는 전공 과목': ', '.join(c['name'] for c in of(course_status.TAKING)) or '없음',
            '아직 듣지 않은 전공 과목(학년·학기별)': _by_term(of(course_status.NOT_TAKEN)),
        }
        how = '"계산"의 과목 이름을 보고 학생이 말한 분야와 가까운 과목을 고른다. 이미 이수한 것과 앞으로 들을 것을 나누어, 질문이 물은 쪽을 답한다'
    return dict(
        {k: v for k, v in user.items() if k in _KEEP},
        **{
            '질문 풀이': '%s — %s. 질문이 학년·학기를 말하면 그때 열리는 것만 고른다. 학생이 말한 이름의 과목이 목록에 없으면 없다고 먼저 쓴다. 목록에 없는 과목은 쓰지 않는다. 마지막에 과목 이름을 보고 고른 것이고 자료에 분야별 추천 목록은 없다고 한 문장으로 밝힌다'
            % (reading.rstrip('. '), how),
            '계산': [dict({'계산': '관심 분야로 고를 수 있는 과목'}, **rows)],
        }
    )


def _taken_names(courses):
    from ..graduation.judging import PASS_GRADES

    return list(
        dict.fromkeys(
            str(c.get('과목명')) for c in courses if str(c.get('성적') or '').strip().upper() in PASS_GRADES
        )
    )
