"""성적표 없이 채팅으로 이수했다고 말한 과목을 프로그램이 졸업요건에 넣어 셈한다. 모델을 부르지 않는다.

attach가 말한 과목을 요건과 견준 표를 작성 입력에 더한다(stages/compose가 부른다). 값은 '말씀하신 과목 기준'이고, 말하지 않은 과목은 셈에 없다고 함께 적는다.
하는 일은 여러 모듈에 나뉘어 있고 다른 모듈은 이 모듈의 이름으로 부른다:
  course_reader              말 토막에서 과목 이름을 알아듣는다
  told_courses               학생의 말 전부에서 이수했다고 말한 과목을 읽는다
  said_courses_table         그 과목들을 요건과 견준 표를 만든다
  current_year_request       이전 학번 학생이 2026 기준으로 셈해 달라고 한 말
  courses_beyond_transcript  성적표를 넣은 학생이 성적표에 없는 과목도 이수했다고 한 말"""

from ..added_documents.base_curriculum import base_only, unchanged
from ..rules import after_answer, credit_rules
from . import course_reader, courses_beyond_transcript, current_year_request, said_courses_table, told_courses

_index = course_reader.index
_items = course_reader.names_in
_fact = course_reader.fact
_LEFT = told_courses.LEFT
told = told_courses.told
supposed = told_courses.supposed
asks_current = current_year_request.asks_current
asked_before = current_year_request.asked_before
as_current_state = current_year_request.as_current_state
as_current_slots = current_year_request.as_current_slots
restore = current_year_request.restore
notice = current_year_request.notice
attach_more = courses_beyond_transcript.attach_more

KEY = '말씀하신 과목 기준 계산'


@base_only(unchanged(1))
def attach(kg, note, sel, said, own=None):
    """작성 입력에 셈을 더한다 — 이번 말에서 이수한 과목을 말했거나, 앞에서 말한 뒤 남은 것·채웠는지를 묻는 질문만.
    own은 2026 기준으로 셈해 달라고 한 이전 학번 학생의 학번."""
    if not said or sel.get('route') in ('GUARD', 'OUT_OF_SCOPE'):
        return note
    year = str(kg.curriculum['연도'])
    if not own and str((sel.get('slots') or {}).get('admission_year') or kg.curriculum['연도']) != year:
        return note
    got = told(kg, said, bool(own))
    if not got or not got[0]:
        return note
    names, now = got
    q = str(said[-1])
    if not now and not _LEFT.search(q) and not credit_rules.goes_on(kg, said, names):
        return note
    if all(str(_index(kg)[1][n]['attrs'].get('credits')) in ('0', '0.0') for n in names):
        return note  # 심층상담처럼 0학점 과목만 말해 학점으로 셈할 것이 없음
    more = credit_rules.supposed(kg, said, names)
    table = said_courses_table.compute(kg, names + more, q + ' ' + str(sel.get('question_resolved') or ''))
    if table and more:
        table = after_answer.verdict_first(_with_supposed(table, names, more), more, q, kg)
    return dict(note, **{KEY: table}) if table else note


def _with_supposed(table, names, more):
    """이수했다고 말한 과목과 앞으로 듣겠다고 한 과목을 다른 칸에 나눠 적은 표."""
    courses = table['이수했다고 말씀하신 과목']
    return {
        '기준': '%s. 앞으로 듣겠다고 한 %s을(를) 이수했다고 가정하고 함께 셈한 값' % (table['기준'], ', '.join(more)),
        '이수했다고 말씀하신 과목': courses[: len(names)],
        '이수한다고 가정한 과목': courses[len(names) :],
        **{k: v for k, v in table.items() if k not in ('기준', '이수했다고 말씀하신 과목')},
    }
