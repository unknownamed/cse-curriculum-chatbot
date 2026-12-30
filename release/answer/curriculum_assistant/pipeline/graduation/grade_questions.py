"""질문이 성적 글자(P·F·A+ …)나 성적의 범위('B0 밑으로')를 말했을 때, 이 성적표에서 그 성적의 과목과 센 방법을 적는다.

'물은 항목'의 '성적' 칸이 된다(question_focus.focus)."""

import re

from . import judging, requirement_values
from .course_record_text import MAX_LIST, grade_of, passed, with_credits, with_grades
from .retaken_courses import AGAIN_MAY

ORDER = ('A+', 'A0', 'B+', 'B0', 'C+', 'C0', 'D+', 'D0', 'F')  # 높은 성적부터
# 성적 글자
GRADE = re.compile(r'(?<![A-Za-z0-9])(A\+|B\+|C\+|D\+|[ABCD]0|NP|FA|[PFSUW])(?![A-Za-z0-9+])')
# 성적 글자의 뜻을 물은 말
_MEANING = re.compile(r'뜻|의미|줄임말|약자')
# 'B0 밑으로', 'C+ 이하'
RANGE = re.compile(
    r'(?<![A-Za-z0-9])([ABCD])([+0]?)\s*(?:학점|성적)?\s*(?:보다\s*)?(이하|밑|아래|미만|낮|못한|이상|위|초과|높)'
)
# 'F 나오면'
_IF_GOT = re.compile(r'(?:나오|나왔|받|뜨|맞|떨어지|나)\S{0,2}면|(?:나온|받는|뜬|맞는)다|[FW]\s*이?면')


def erased(courses):
    """뒤에 다시 이수해 지워진 취득 기록의 id. 학점은 뒤의 기록으로 한 번만 인정한다."""
    kept = {id(c) for c in requirement_values.counted(courses)}
    return {id(c) for c in courses if passed(c) and id(c) not in kept}


def _erased_text(courses):
    """다시 이수해 지워진 기록을 적은 끝말."""
    if not courses:
        return ''
    return ' | 뒤에 다시 이수해 지워진 기록 %d과목(학점으로 세지 않음): %s' % (len(courses), with_grades(courses))


def _split_erased(courses, gone):
    """→ (학점으로 세는 과목, 지워진 과목)"""
    return [c for c in courses if id(c) not in gone], [c for c in courses if id(c) in gone]


def _grades_within(top, low, word):
    """기준 성적(top~low)과 '이하·이상·위·밑' → 그 범위의 성적들."""
    if word == '이하':
        return ORDER[top:]
    if word == '이상':
        return ORDER[: low + 1]
    if word in ('위', '초과', '높'):
        return ORDER[:top]
    return ORDER[low + 1 :]


def _ranges(courses, text):
    """'B0 밑으로 받은 건?' → ({범위 이름: 그 성적의 과목}, 범위의 기준이 된 성적)."""
    out, base, gone = {}, set(), erased(courses)
    for found in RANGE.finditer(text):
        letter, sign, word = found.groups()
        top, low = (ORDER.index(letter + (sign or s)) for s in '+0')
        base |= set(ORDER[top : low + 1])
        within = _grades_within(top, low, word)
        key = '%s%s %s(%s)' % (
            letter,
            sign,
            {'이하': '이하', '이상': '이상', '위': '초과', '초과': '초과', '높': '초과'}.get(word, '미만'),
            '·'.join(within) or '해당하는 성적 없음',
        )
        if key in out:
            continue
        counted, old = _split_erased([c for c in courses if grade_of(c) in within], gone)
        if counted:
            line = '%d과목 %s학점: %s' % (
                len(counted),
                requirement_values._credits(counted),
                with_grades(counted) if len(counted) <= MAX_LIST else '과목 이름은 "성적별"에 있음',
            )
        else:
            line = '없음(0과목)'
        lost = [c for c in counted if not passed(c)]
        if lost:
            line += ' | 이 가운데 학점을 얻지 못한 것 %d과목: %s' % (len(lost), with_grades(lost))
        out[key] = line + _erased_text(old)
    return out, base


def _if_failed_now(kg, courses):
    """'이번 학기에 하나 F 나오면 어떻게 돼?' → 지금 듣는 과목마다 다시 이수해야 하는지."""
    had = {c.get('학수번호') for c in courses if passed(c)}
    now = [c for c in courses if not grade_of(c) and c.get('학수번호') not in had]
    if not now or len(now) > MAX_LIST:
        return None
    return {
        with_credits(c): '학점을 얻지 못함. '
        + requirement_values.must_take(kg, c).replace('이 과목을 이수해야 함', '이 과목을 다시 이수해야 함')
        for c in now
    }


def _with_grade(grade, courses, gone):
    """그 성적의 과목을 어떻게 세었는지와 과목 이름."""
    counted, old = _split_erased(courses, gone)
    by_name = {}
    for c in counted:
        by_name.setdefault(c.get('과목명'), []).append(c)
    if len(by_name) <= MAX_LIST:
        listed = ', '.join(
            '%s%s %s학점' % (name, '(%d회)' % len(same) if len(same) > 1 else '', requirement_values._credits(same))
            for name, same in by_name.items()
        )
    else:
        listed = '과목 이름은 "성적별"에 있음'
    return '%s | %s' % (
        (
            '학점을 얻은 성적(이수한 것으로 셈)'
            if grade in judging.PASS_GRADES
            else '학점을 얻지 못한 성적(학점에 넣지 않음)'
        ),
        (
            '%d과목 %s학점: %s' % (len(by_name), requirement_values._credits(counted), listed)
            if counted
            else '지금 이 성적으로 세는 과목 없음(0과목)'
        ),
    ) + _erased_text(old)


def _asks_courses_of(grade, text):
    """'A+ 받은 과목 몇 개야?'처럼 그 성적의 과목을 물었는가."""
    return re.search(
        re.escape(grade)
        + r'(?![A-Za-z0-9+])\s*(?:학점|성적)?\s*(?:을|를|이|가|로|은|는|도)?\s*(?:받은|받았|뜬|떴|맞은|나온|나왔|인\s|과목|있)',
        text,
    ) and not _MEANING.search(text)


def grades(courses, text, kg=None):
    """→ {성적 또는 범위: 값}. kg는 지금 듣는 과목을 다시 이수해야 하는지 볼 때만 쓴다(판정하지 않는 학생이면 None)."""
    text = str(text or '')
    out, base = _ranges(courses, text)
    gone = erased(courses)
    for grade in dict.fromkeys(m.group(1) for m in GRADE.finditer(text)):
        if grade in base:
            continue
        having = [c for c in courses if grade_of(c) == grade]
        if _IF_GOT.search(text) and grade in ('F', 'W'):
            failing = _if_failed_now(kg, courses) if kg else None
            if failing:
                out['지금 듣는 과목에서 %s를 받으면' % grade] = failing
            if not having:
                out[grade] = (
                    '학점을 얻지 못하는 성적(받으면 그 과목의 학점은 졸업 요건에 들어가지 않음) | 이 성적표에는 이 성적의 과목이 없음'
                )
        if not having:
            if grade not in out and _asks_courses_of(grade, text):
                out[grade] = '없음(0과목) — 이 성적표에 이 성적의 과목이 없음'
            continue
        out[grade] = _with_grade(grade, having, gone)
        if grade == 'W' and AGAIN_MAY.search(text) and not re.search(r'다시\s*(?:들|이수|수강)\S{0,2}야', text):
            out['W를 받은 과목을 다시 들을 수 있는지'] = (
                '정한 내용이 원문·학사담당자 답에 없음(재수강할 수 있는 성적 기준도 없음). W로는 학점을 얻지 못했으므로, 그 과목의 학점은 이수해야 졸업 요건에 들어감'
            )
    if set(out) & {'P', 'S', 'NP', 'U'}:
        out['과목마다 어떤 성적으로 나오는지'] = '원문이 정하지 않음 — 위는 이 학생의 기록'
    if out and _MEANING.search(text):
        out['표기의 뜻풀이'] = (
            '%s가 무엇의 줄임말이고 무슨 뜻인지는 원문·담당자 답변에 없음 — 위는 이 성적표의 학점을 세는 방법'
            % '·'.join(g for g in out if GRADE.search(g))
        )
    return out
