"""질문이 가리킨 과목·요건의 값을 이수 내역에서 따로 뽑아 작성 입력의 '물은 항목'에 둔다(이수 내역이 있는 대화만, 모델 없음).

focus는 고르기 결과와 판정 결과를 받아 {'과목': …, '성적': …, '요건': …, '가정한 결과': …} 가운데 질문에 맞는 칸을 돌려준다.
칸마다의 값은 course_answers, grade_questions, requirement_cells, credits_left, retaken_courses, exemption_effects, supposed_values가 만든다.
다른 모듈이 question_focus.이름으로 부르는 도우미도 여기서 다시 내보낸다."""

import re

from ..rules import requirement_rules
from . import my_record, requirement_values
from .course_answers import asked_courses
from .course_record_text import catalog as _catalog
from .course_record_text import names as _names
from .course_record_text import offered as _offered
from .course_record_text import state as _state
from .course_record_text import term as _term
from .credits_left import LEFT, asks_really, credit_parts, plain_left, take_what, whole_left
from .exemption_effects import exemption_effects
from .grade_questions import GRADE as _GRADE
from .grade_questions import ORDER as _ORDER
from .grade_questions import RANGE as _RANGE
from .grade_questions import erased as _erased
from .grade_questions import grades as _grades
from .open_requirements import gaps, spell_out
from .open_requirements import open_requirements as _open
from .open_requirements import taking as _taking
from .previous_questions import own_year, previous_target, remember, seed, settle
from .requirement_cells import CAP, PARTS, RequirementCells, why_not_judged
from .requirement_cells import more_said as _more_said
from .retaken_courses import AGAIN_MAY as _AGAIN_MAY
from .retaken_courses import already_retaken, asks_what_to_retake, to_retake
from .supposed_values import supposed_results
from .term_questions import NEXT as _NEXT
from .term_questions import own_terms, said_term
from .term_questions import terms as _terms

KEY = '물은 항목'
NOTE = ' "물은 항목"에는 질문이 가리키는 과목·요건의 값을 따로 뽑아 두었다. 질문이 그것을 물으면 이 값으로 답하고, 다른 것을 물으면 "이수 내역"에서 찾는다.'


def _asked_grades(kg, sel, courses, spoken, judged):
    """질문이 성적을 말했으면 그 성적의 과목. 규정을 물은 질문에는 '이 성적의 과목이 없음'을 주지 않는다."""
    found = _grades(courses, '%s %s' % (spoken, sel.get('question_resolved') or ''), kg if judged else None)
    if str(sel.get('질문 대상') or '') != '규정':
        return found
    return {grade: value for grade, value in found.items() if not str(value).startswith('없음(0과목)')}


def _add_named_requirements(kg, picked, spoken):
    """'데이타통신 들으면 전필 몇 학점 돼?' — 고르기가 요건을 하나도 잇지 않았으면 질문이 이름으로 말한 요건을 더한다."""
    ids = my_record.row_ids(kg)
    if not re.search(r'몇\s*(?:학점|과목|개)|얼마', spoken or '') or any(set(own) & picked for own in ids.values()):
        return
    picked |= {i for _name, i in requirement_rules.said_requirements(kg, spoken)}
    if picked & set(ids.get('전공필수 학점') or []) and re.search(r'몇\s*(?:과목|개)|과목\s*수', spoken):
        picked |= set(ids.get('전공필수 과목') or [])


def _drop_earlier_cap(kg, sel, picked, spoken, left):
    """'(교양 넘친 건 버려져?) 다 채우려면 최소 얼마나 더 들어?' — 앞 질문에서 따라온 교양 인정 상한을 뺀다."""
    ids = my_record.row_ids(kg)
    others = {name for name, own in ids.items() if set(own) & picked} - {CAP}
    if (
        set(ids.get(CAP) or []) & picked
        and not re.search(r'교양|상한|인정|[기균확]교|교잔', spoken)
        and others <= {'졸업학점', '졸업 잔여학점'}
        and whole_left(kg, sel, spoken, left, picked, others)
    ):
        picked -= set(ids[CAP])


def _ask_whole(kg, sel, picked, spoken, result, left):
    """졸업까지 남은 전체를 물은 말이면 졸업학점을 더하고 sel['졸업까지 전체']에 적는다. → 남은 학점을 물은 말인가"""
    ids = my_record.row_ids(kg)
    graduation = set(ids.get('졸업학점') or [])
    named = {name for name, own in ids.items() if set(own) & picked}
    if named <= {'졸업학점', '졸업 잔여학점'} and whole_left(kg, sel, spoken, left, picked, named):
        sel['졸업까지 전체'] = not named
        picked |= graduation
        left = True
    if picked <= graduation and '졸업까지 전체' not in sel and take_what(kg, sel, spoken, result):
        sel['졸업까지 전체'] = '무엇'
        picked |= {kg.by_role('grad_overview')} | graduation
        left = True
    return left


def _asks_parts(sel, spoken, rows, engine, left):
    """졸업학점의 세 부분(교양·전공·자유선택)을 나눠 보일 질문인가: 남은 학점, 또는 졸업학점을 넘긴 까닭."""
    if left and '졸업학점' in rows and not re.search(r'교양|전공|전필|전선', spoken):
        return True
    told = '%s %s' % (spoken, sel.get('question_resolved') or '')
    return (
        re.search(r'졸업학점[^.]{0,20}(?:초과|넘)', told)
        and not re.search(r'상한|42', told)
        and '부족' not in engine.get('졸업학점', {})
    )


def _whole_graduation(result, after, judged):
    """졸업 전체의 결론과 모자란 요건."""
    if not judged:
        return {'지금 결론': why_not_judged(result)}
    cell = dict({'지금 결론': result.get('결론')}, **_open(result))
    if after:
        cell[requirement_values.PASS_ALL_KEY] = dict({'결론': after[0].get('결론')}, **_open(after[0]))
    return cell


def focus(kg, sel, state, result, courses, after=None, talk='', spoken='', left=False):
    """→ 물은 항목의 값(dict) 또는 None. after: 성적이 아직 없는 과목을 모두 통과했을 때의 (판정 결과, 과목 목록) 또는 None.
    talk: 학생이 한 말 전부, spoken: 이번 질문과 고르기의 언급, left: 남은 학점을 물은 말인가."""
    judged = result.get('결론') != '판정하지 않음'
    out = {}

    # 과목과 성적
    named_courses = asked_courses(kg, sel, state, courses, spoken, judged)
    if named_courses:
        out['과목'] = named_courses
    asked_grades = _asked_grades(kg, sel, courses, spoken, judged)
    if asked_grades:
        out['성적'] = asked_grades

    # 요건
    picked = set(sel.get('nodes') or [])
    if judged:
        _add_named_requirements(kg, picked, spoken)
    _drop_earlier_cap(kg, sel, picked, spoken, left)
    if judged and not named_courses:
        left = _ask_whole(kg, sel, picked, spoken, result, left)
    cells = RequirementCells(kg, sel, result, courses, after, spoken, picked, left)
    rows = cells.build(bool(named_courses))
    if rows and len(rows) <= my_record.MAX_ROWS:
        out['요건'] = rows
    if judged and _asks_parts(sel, spoken, rows, cells.engine, left):
        out.update(credit_parts(result, cells.engine, left, asks_really(spoken), kg, after))

    # 다시 듣는 과목과 면제
    if not named_courses:
        if judged and asks_what_to_retake(sel, spoken):
            out.update(to_retake(kg, sel, courses))
        else:
            out.update(already_retaken(sel, courses, spoken))
    effects = exemption_effects(kg, picked, result) if judged else None
    if effects:
        out['면제받으면'] = effects

    # 졸업 전체와 가정
    if kg.by_role('grad_overview') in picked:
        out['졸업 전체'] = _whole_graduation(result, after, judged)
    supposed = supposed_results(kg, sel, state, result, courses, talk, spoken) if judged else None
    if supposed:
        out['가정한 결과'] = supposed
    return out or None
