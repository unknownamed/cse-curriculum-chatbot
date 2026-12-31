"""성적표 없이 채팅으로 이수했다고 말한 과목을 프로그램이 졸업요건에 넣어 셈한다. 모델을 부르지 않는다.

attach가 말한 과목을 요건과 견준 표를 작성 입력에 더한다(stages/compose가 부른다). 값은 '말씀하신 과목 기준'이고, 말하지 않은 과목은 셈에 없다고 함께 적는다.
하는 일은 여러 모듈에 나뉘어 있고 다른 모듈은 이 모듈의 이름으로 부른다:
  course_reader              말 토막에서 과목 이름을 알아듣는다
  told_courses               학생의 말 전부에서 이수했다고 말한 과목을 읽는다
  said_courses_table         그 과목들을 요건과 견준 표를 만든다
  current_year_request       이전 학번 학생이 2026 기준으로 셈해 달라고 한 말
  courses_beyond_transcript  성적표를 넣은 학생이 성적표에 없는 과목도 이수했다고 한 말"""

import re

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
def attach(kg, note, sel, said, own=None, last_answer='', conversation_id=None):
    """작성 입력에 셈을 더한다 — 이번 말에서 이수한 과목을 말했거나, 앞에서 말한 뒤 남은 것·채웠는지를 묻는 질문만.
    own은 2026 기준으로 셈해 달라고 한 이전 학번 학생의 학번."""
    if not said or sel.get('route') in ('GUARD', 'OUT_OF_SCOPE'):
        return note
    year = str(kg.curriculum['연도'])
    if not own and str((sel.get('slots') or {}).get('admission_year') or kg.curriculum['연도']) != year:
        return note
    got = told(kg, said, bool(own))
    if (
        not got and len(said) > 1 and _TAKEN_AS.search(str(said[-1]))
    ):  # '그거 다 들었다 치면'은 이수했다는 말이 아니라 가정이다
        got = told(kg, said[:-1], bool(own))
        got = (got[0], False) if got else got
    if not got or not got[0]:
        return note
    names, now = got
    q = str(said[-1])
    pointed = [] if now else _from_reading(kg, sel, said, names, last_answer)
    if not now and not pointed and not _LEFT.search(q) and not credit_rules.goes_on(kg, said, names):
        return note
    if all(str(_index(kg)[1][n]['attrs'].get('credits')) in ('0', '0.0') for n in names):
        return note  # 심층상담처럼 0학점 과목만 말해 학점으로 셈할 것이 없음
    more = _with_earlier(credit_rules.supposed(kg, said, names) or pointed, names, said, conversation_id)
    table = said_courses_table.compute(kg, names + more, q + ' ' + str(sel.get('question_resolved') or ''))
    if table and more:
        table = after_answer.verdict_first(_with_supposed(table, names, more), more, q, kg)
    return dict(note, **{KEY: table}, **_same_reading(kg, note, said, names, more)) if table else note


def _with_earlier(more, names, said, conversation_id):
    """'(2학기 것 다 들었다 치면?) 그것까지 끝내면' — 앞 질문에서 가정한 과목에 이번 것을 더한다. 다음 질문을 위해 기억한다."""
    from ..graduation import situation

    if not more:
        return more
    before = situation.previous(conversation_id, len(said))
    if before and situation.adds_on(str(said[-1])):
        more = [n for n in before.adding if n not in names + more] + more
    situation.keep(conversation_id, len(said), situation.Situation(adding=list(more)))
    return more


_THOSE = re.compile(r'(?:그거|그것|그걸|걔네|이거|이것|둘|셋|넷|얘네)')
_ASKS_WHETHER_DONE = re.compile(r'남|끝|채[우워]|다\s*(?:된|돼|되)|충족|졸업|모자|부족')


_TAKEN_AS = re.compile(
    r'(?:그거|그것|그걸|걔네|이거|이것|얘네|둘|셋|넷)\S*\s*(?:\S+\s+)?(?:들었|이수했|끝냈|했)다\s*(?:고\s*)?(?:치|하면|하고|보)'
)


def _from_reading(kg, sel, said, names, last_answer=''):
    """'그거 다 들었다 치면'·'그것까지 끝내면' — 앞에서 이야기한 과목을 가리킨 가정은 고르기가 풀어 쓴 문장에서 과목을 읽는다."""
    from ..graduation import situation

    if len(said) < 2 or not (_THOSE.search(str(said[-1])) and _ASKS_WHETHER_DONE.search(str(said[-1]))):
        return []
    supposed = situation.read(kg, sel.get('question_resolved'))
    if not situation.clause(str(said[-1])) and not re.search(r'면|치고|셈', str(said[-1])) or supposed.dropping:
        return []
    more = [n for n in supposed.adding if n not in names]
    if counted := situation.count_of_all(
        str(said[-1])
    ):  # '그 셋 다 들었다고 치면' — 앞 답의 과목에서 그 개수만큼 가리킨다
        listed = [n for n in situation.names_in(kg, last_answer) if n not in names]
        credits = {c['name']: float(c['attrs'].get('credits') or 0) for c in kg.courses.values()}
        with_credits = [n for n in listed if credits[n]]
        return next((x for x in (more, listed, with_credits) if len(x) == counted), [])
    if '까지' not in str(said[-1]):  # '(2학기에 들을 수 있는 건?) 그거 다 들었다 치면' — 앞 답이 말한 과목만 가리킨다
        pointed = [n for n in more if n in last_answer]
        more = pointed or more
    return more


def _same_reading(kg, note, said, names, more):
    """고르기의 풀이가 말한 과목 가운데 일부를 빠뜨렸으면('컴구 알고 자구' → '컴퓨터구조와 자료구조') 계산에 쓴 과목으로 풀이를 다시 적는다.
    '그 셋 다 들었다고 치면'의 셋도 이름을 적는다."""
    from ..graduation import situation

    reading = str(note.get('질문 풀이') or '')
    letters = lambda t: re.sub(r'\s', '', str(t)).replace('Ⅰ', '1').replace('Ⅱ', '2')
    plain = lambda name: letters(re.sub(r'\([^()]*\)', '', name))
    full = letters(reading)
    present = {plain(n) for n in situation.names_in(kg, reading, names)} | {
        plain(n) for n in names if plain(n) in full and len(plain(n)) > 4
    }
    missing = [n for n in names if plain(n) not in present]
    partly = missing and len(missing) < len(names)
    # '그거 다 들었다 치면'을 앞 답이 말한 과목보다 넓게 풀어 쓴 풀이('남은 6과목을 모두')도 계산과 어긋난다
    wider = more and {plain(n) for n in situation.names_in(kg, reading)} - {plain(n) for n in names + more}
    if not reading or not (
        partly or wider or more and any(plain(n) not in present and plain(n) not in full for n in more)
    ):
        return {}
    supposed = ', 거기에 %s까지 이수했다고 가정함' % ', '.join(more) if more else ''
    return {'질문 풀이': '%s — 이수했다고 말한 과목은 %s%s' % (str(said[-1]).strip(), ', '.join(names), supposed)}


def _with_supposed(table, names, more):
    """이수했다고 말한 과목과 앞으로 듣겠다고 한 과목을 다른 칸에 나눠 적은 표."""
    courses = table['이수했다고 말씀하신 과목']
    return {
        '기준': '%s. 앞으로 듣겠다고 한 %s을(를) 이수했다고 가정하고 함께 셈한 값' % (table['기준'], ', '.join(more)),
        '이수했다고 말씀하신 과목': courses[: len(names)],
        '이수한다고 가정한 과목': courses[len(names) :],
        **{k: v for k, v in table.items() if k not in ('기준', '이수했다고 말씀하신 과목')},
    }
