"""다시 듣는 과목의 값: 앞으로 다시 이수해야 하는 것, 이미 다시 이수한 것의 앞뒤 기록, 다시 이수한 것이 없다는 답.

'물은 항목'의 칸이 된다(question_focus.focus). 질문이 셋 중 무엇을 물었는지는 sel['다시 들을 과목'](retake_questions.py)과 아래 정규식으로 가린다."""

import re

from . import my_record, requirement_values
from .course_record_text import MAX_LIST, grade_of, passed, term

# '재수강해야 되는 과목 있어?' — 앞으로 다시 들을 것
TO_RETAKE = re.compile(
    r'(?:재수강|재이수|다시\s*(?:들|이수|수강))\S{0,3}\s*(?:해야|어야|야\s*(?:하|되|돼|할|될)|할\s*과목|될\s*과목|필요)'
)
# '재수강한 과목'
_DID_AGAIN = re.compile(r'(?:재수강|재이수|다시\s*(?:들|이수|수강))\S{0,2}(?:한|했|은|었)')
_AGAIN_SAID = re.compile(r'재수강|재이수|다시\s*(?:들|듣|이수|수강)')
# '재수강 돼?' — 해도 되는지를 물은 것이라 이미 다시 들은 기록이 아니다
AGAIN_MAY = re.compile(
    r'(?:재수강|재이수)\s*(?:이|은|도)?\s*(?:되|돼|가능|할\s*수|해도|하면)|다시\s*(?:들|듣|이수|수강)(?!\S{0,2}야)\S{0,3}\s*(?:수\s*있|되|돼|가능)'
)


def _told(sel, spoken):
    """질문과 고르기의 풀이."""
    return '%s %s' % (spoken, sel.get('question_resolved') or '')


def asks_what_to_retake(sel, spoken):
    """앞으로 다시 들을 과목을 물었는가."""
    kind = sel.get('다시 들을 과목')
    return kind != '더' and (kind in ('F', '필수') or bool(TO_RETAKE.search(_told(sel, spoken))))


def _of_grades(course, grades):
    """과목의 성적이 말한 성적 가운데 하나인가. 'D'는 D+·D0을 모두 가리킨다. 말한 성적이 없으면 모두."""
    grade = course['성적'].strip().upper()
    return not grades or any(grade == g or len(g) == 1 and grade[:1] == g for g in grades)


def _passed_with(kept, passed_courses, failed, must):
    """'D 받은 거 꼭 다시 들어야 돼?' — 그 성적으로 이수한 과목은 다시 이수하지 않아도 된다는 답과 과목."""
    if not failed:
        answer = '꼭 다시 이수해야 하는 과목은 없음 — 학점을 얻은 과목이라 이수한 것으로 셈'
    else:
        rest = (
            '학점을 얻지 못한 %s'
            % ', '.join('%s(%s)' % (name, failed[name].split('학기 ')[1].split(' ')[0].rstrip(',')) for name in must)
            if must
            else '없음(학점을 얻지 못한 %s은 꼭 그 과목이어야 하는 것이 아님)' % ', '.join(failed)
        )
        answer = (
            '이 성적으로 이수한 과목은 학점을 얻어 다시 이수하지 않아도 됨. 그 성적을 받은 과목 가운데 졸업하려면 꼭 다시 이수해야 하는 것은 %s'
            % rest
        )
    return {
        '답': answer,
        '과목': {
            '%s(%s학기 %s)'
            % (c['과목명'], term(c), c['성적']): (
                '학점을 얻어 이수함' if id(c) in kept else '그 뒤에 다시 이수해 이 기록은 지워지고 뒤 기록으로 이수함'
            )
            for c in passed_courses[:MAX_LIST]
        },
    }


def to_retake(kg, sel, courses):
    """학점을 얻지 못한 채 남은 과목과, 졸업하려면 꼭 다시 이수해야 하는지."""
    out = {}
    done = {c.get('학수번호') for c in courses if passed(c)}
    taking = {c.get('학수번호') for c in courses if not grade_of(c)}
    grades = sel.get('다시 들을 성적') or []
    failed = {
        c['과목명']: '%s학기 %s%s — %s'
        % (
            term(c),
            c['성적'],
            ', 지금 다시 듣는 중' if c.get('학수번호') in taking else '',
            requirement_values.must_take(kg, c),
        )
        for c in courses
        if grade_of(c) and c.get('학수번호') not in done and _of_grades(c, grades)
    }
    must = [name for name, text in failed.items() if '이 과목을 이수해야 함' in text]
    word = '·'.join(grades) or 'F·W 등'
    passed_courses = [c for c in courses if grades and passed(c) and _of_grades(c, grades)]
    if passed_courses:
        kept = {id(c) for c in requirement_values.counted(courses)}
        passing = '·'.join(g for g in grades if g not in ('F', 'W')) or word
        out['%s 성적으로 이수한 과목(다시 이수해야 하는지)' % passing] = _passed_with(
            kept, passed_courses, failed, must
        )
    if failed and sel.get('다시 들을 과목'):
        out['%s을 받고 아직 학점을 얻지 못한 과목' % word if word != 'F' else 'F를 받고 아직 학점을 얻지 못한 과목'] = (
            '%d과목: %s | 그 가운데 졸업하려면 반드시 그 과목을 이수해야 하는 것: %s'
            % (len(failed), ', '.join(failed), ', '.join(must) or '없음')
        )
    if failed or not passed_courses:
        out['학점을 얻지 못한 채 남은 과목(졸업하려면 다시 이수해야 하는지)'] = (
            failed or '없음 — %s을 받고 아직 학점을 얻지 못한 과목이 없음' % word
        )
    return out


def _record(courses, name):
    """'2024-1학기 F(지워짐) → 2025-1학기 B0(이 기록으로 인정)'"""
    kept = {id(c) for c in requirement_values.counted(courses)}
    return ' → '.join(
        '%s학기 %s(%s)' % (term(c), c.get('성적') or '성적 없음', '이 기록으로 인정' if id(c) in kept else '지워짐')
        for c in courses
        if c.get('과목명') == name
    )


def _none_retaken(courses):
    """'재수강한 과목 있어?'의 '없음'. 0학점 과목을 여러 학기에 들은 것은 재수강으로 세지 않는다."""
    out = {'답': '없음 — 같은 과목을 다시 이수해 앞 기록을 대신한 것이 없음'}
    graded = {c.get('학수번호') for c in courses if grade_of(c)}
    ungraded = [c for c in courses if not grade_of(c)]
    again = [c.get('과목명') for c in ungraded if c.get('학수번호') in graded and c.get('학점')]
    if again:
        out['지금 다시 듣는 중'] = ', '.join(again)
    times = {}
    for c in [*requirement_values.counted(courses), *ungraded]:
        if not c.get('학점'):
            times[c.get('과목명')] = times.get(c.get('과목명'), 0) + 1
    repeated = [(name, n) for name, n in times.items() if n > 1]
    if repeated:
        out['재수강으로 세지 않은 것'] = ', '.join(
            '%s %d번(0학점 과목을 여러 학기에 듣는 것이라 앞 기록을 대신하지 않음)' % x for x in repeated
        )
    return out


def already_retaken(sel, courses, spoken):
    """이미 다시 이수한 과목의 앞뒤 기록, 없으면 없다는 답."""
    if AGAIN_MAY.search(spoken):
        return {}
    twice = requirement_values.retaken(courses) if _AGAIN_SAID.search(_told(sel, spoken)) else []
    if twice:
        few = len(twice) <= my_record.MAX_COURSES
        return {'다시 이수한 과목의 앞뒤 기록': {name: _record(courses, name) for name in twice}} if few else {}
    if _DID_AGAIN.search(spoken) and not re.search(r'(?:들|했|이수했|수강했)\S{0,2}(?:다면|으면|면)', spoken):
        return {'다시 이수한(재수강한) 과목': _none_retaken(courses)}
    return {}
