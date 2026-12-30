"""과목 목록을 물은 성적표 질문에 프로그램이 만들어 '물은 항목'에 더하는 목록.

이수 과목 전체는 성적표를 학기 순서로 묶은 것이고, 이수하지 않은 과목은 고른 요건의 편성표 과목에서 이수한 것을 뺀 것이다.
모델이 긴 이수 내역을 다시 묶거나 세면서 과목을 빠뜨리지 않게 미리 만든다.
판정하지 않는 학생(다른 학번·학과)에게는 자료 연도의 편성표와 견준 목록을 주지 않는다.

성적표 질문의 다른 값은 뜻에 따라 나눈 파일에 있고, transcript_context 등이 부르는 이름은 맨 아래에 모아 두었다."""

import re

from . import (
    added_credits,
    asked_view,
    assumed_courses,
    course_counts,
    course_status,
    finish_time,
    judging,
    late_courses,
    level_courses,
    my_courses,
    my_record,
    next_courses,
    open_terms,
    per_term,
    queried_courses,
    question_focus,
    requirement_values,
    term_plan,
    untaken_courses,
)
from .course_status import NOT_JUDGED, SAYS_NOT_YET, requirement_rows
from .untaken_courses import COUNT, LEFT, course_ids, overview, untaken

TAKEN = '이수 과목 전체(성적표를 학기 순서로 묶음 — 과목명 | 학수번호 | 이수구분 | 학점 | 성적)'
_LEFT_UNKNOWN = '이수하지 않은 과목'  # 판정하지 않는 학생
TOKENS = 1536  # 들은 과목 전체를 옮겨 쓰는 답의 최대 길이. 여기서 멈추면 프로그램이 만든 같은 목록을 보여 준다
_LONG = 15  # 안 들은 과목이 이만큼 되면 답 앞의 '쓸 값' 칸에 목록을 옮기지 않는다
_TO_COPY = 5  # 답에 그대로 옮길 목록이 이만큼 되면 앞 칸에서 되풀이해 적지 않는다

_ASKS_LIST = re.compile(
    r'과목(?:들)?\s*(?:의\s*)?(?:목록|이름|명|리스트)|(?:모든|전체)\s*과목|과목(?:들)?을\s*(?:\S+\s+){0,2}(?:정리|나열)'
)
# 지금 듣는 과목은 이수 내역에 따로 묶여 있다
_SAYS_TAKING = re.compile(r'(?:수강|이수)\s*중|듣(?:는|고)\s*(?:중|있)|성적[이은]?\s*(?:아직|안\s|없|미)')
_SAYS_TAKEN = re.compile(r'들은|들었|이수한|수강한')
_SAYS_UNTAKEN = re.compile(r'(?:이수|수강)하지\s*(?:않|못)|듣지\s*(?:않|못)|(?:안|못)\s*들|미이수')
_ASKS_COUNT = re.compile(r'몇\s*(?:개|과목)|과목\s*수|개수')

wanted = course_status.asks_course_list


# 물은 항목에 목록 더하기
def add(kg, sel, user, result, courses, asked):
    """물은 항목(asked)에 목록을 더해 돌려준다 — '전공선택 뭐 남았어?', '내가 들은 과목 전부 보여줘'. 더할 것이 없으면 받은 그대로."""
    text = '%s %s' % (user.get('질문') or '', user.get('질문 풀이') or '')
    asks_untaken, judged = bool(SAYS_NOT_YET.search(text)), result.get('결론') != NOT_JUDGED
    if not asked and not sel.get('nodes') and not sel.get('courses'):
        if not courses or not _asks_whole_list(sel, text, asks_untaken):
            return asked
        return _whole_lists(kg, result, courses, text, asks_untaken, judged)
    if asks_untaken and not judged and wanted(sel) and not _SAYS_TAKING.search(text):
        return {**(asked or {}), _LEFT_UNKNOWN: _unknown(kg, result)}

    # '안 들은 과목이 몇 개야' — 목록 없이 과목 수만
    only_count = not wanted(sel) and bool(_SAYS_UNTAKEN.search(text) and _ASKS_COUNT.search(text))
    if not asked or not judged or not (wanted(sel) or only_count):
        return asked
    own = sel.get('질문 대상') == '본인 기록'
    if not asks_untaken and (own or sel.get('course_list_scope') != '전체'):
        return asked  # 들은 과목만 물은 질문
    _add_untaken(kg, result, courses, asked, asks_untaken, only_count, own)
    if asked.get('졸업 전체') and asks_untaken and not only_count and not asked.get('요건'):
        left = overview(kg, result, courses)
        if left:
            asked['졸업 전체'][LEFT] = left
    return asked


def _asks_whole_list(sel, text, asks_untaken):
    """요건·과목을 짚지 않고 과목 목록 전체를 물었는가. 지금 듣는 과목을 물은 것은 아니다."""
    if _SAYS_TAKING.search(text):
        return False
    everything = any(
        isinstance(asked, dict) and asked.get('연산') == '과목 목록' and asked.get('항목') == '전체'
        for asked in sel.get('물은 것') or []
    )
    return bool(everything or _ASKS_LIST.search(text) or asks_untaken and wanted(sel))


def _whole_lists(kg, result, courses, text, asks_untaken, judged):
    """안 들은 과목을 물었으면 모자란 요건마다의 과목을, 들은 과목을 물었으면 이수 과목 전체를. 둘 다 말했으면 둘 다."""
    cell = {}
    if asks_untaken and not judged:
        cell[_LEFT_UNKNOWN] = _unknown(kg, result)
    elif asks_untaken:
        left = overview(kg, result, courses)
        if left:
            cell[LEFT] = left
    if not cell or _SAYS_TAKEN.search(SAYS_NOT_YET.sub(' ', text)):
        cell[TAKEN] = taken(courses)
    return cell


def _add_untaken(kg, result, courses, asked, asks_untaken, only_count, own):
    """물은 요건마다 이수하지 않은 과목과 그 수를 그 요건의 칸에 더한다."""
    rows, seen = {row['요건']: row for row in requirement_rows(result)}, []
    major = course_ids(kg, '전공 학점') if only_count else set()
    whole_major = untaken(kg, '전공 학점', courses, big=True) if only_count else None
    for name, cell in (asked.get('요건') or {}).items():
        row = rows.get(name) or {}
        if ' 가운데 ' in str(row.get('기준')):
            continue  # 고를 수 있는 과목이 기준에 이미 적혀 있다
        if whole_major:
            ids = course_ids(kg, name)
            if ids and ids <= major:
                # 전공 가운데 몇 과목인지 물으면 모두·전공선택·전공필수의 수를 함께, 한 번만
                cell[COUNT], whole_major = whole_major[COUNT], None
                continue
        areas = row.get('빠진 영역') if asks_untaken else None
        left = untaken(
            kg,
            name,
            courses,
            big=bool(areas) or (own and asks_untaken),
            only=areas,
            seen=seen,
            done=untaken_courses.filled_areas(result),
        )
        if left:
            cell.update({COUNT: left[COUNT]} if only_count else left)


def _unknown(kg, result):
    """판정하지 않는 학생이 안 들은 과목을 물었을 때의 값. 편성표는 자료에 있으나 이 학생에게 적용되는 것이 아니다."""
    why = '; '.join((result.get('범위') or {}).get('판정하지 않는 이유') or []) or '판정하지 않는 학생'
    return '정하지 않음 — 자료의 과목 편성표는 %s학년도 %s 교육과정의 것이고, 이 학생에게 적용되는 교육과정의 편성표는 자료에 없음(%s)' % (
        kg.curriculum['연도'],
        kg.curriculum['학과'],
        why,
    )


# 이수 과목 전체
def taken(courses):
    """성적표를 학기 순서로 묶은 것 {학기: {이수한 학점, 과목 줄들}}."""
    counted = {id(c) for c in requirement_values.counted(courses)}
    by_term = {}
    for row in sorted(courses, key=_term_order):
        by_term.setdefault(question_focus._term(row), []).append(row)
    return {
        term: {
            '이수한 학점': '%s학점' % requirement_values._credits([c for c in rows if id(c) in counted]),
            '과목': [_taken_line(c, id(c) in counted) for c in rows],
        }
        for term, rows in by_term.items()
    }


def _term_order(row):
    year = str(row.get('년도') or '')
    return int(year) if year.isdigit() else 0, course_status.TERM_ORDER.get(str(row.get('학기')), 9)


def _taken_line(row, counted):
    """'자료구조 | 학수번호 | 전공필수 | 3학점 | A0'. 학점으로 세지 않는 기록은 까닭을 붙인다."""
    state = (row.get('성적') or '').strip()
    if not state:
        state = '성적이 아직 없음(수강 중)'
    elif not counted:
        retaken = state.upper() in judging.PASS_GRADES
        state += ' — 뒤에 다시 이수해 지워짐' if retaken else ' — 학점을 얻지 못함'
    credits = '%s학점' % judging._num(row.get('학점') or 0)
    name, code, kind = row.get('과목명'), row.get('학수번호') or '학수번호 없음', row.get('이수구분')
    return ' | '.join(map(str, (name, code, kind, credits, state)))


# 긴 목록의 답
def _asked_of(user):
    asked = user.get(question_focus.KEY)
    return asked if isinstance(asked, dict) else {}


def own_list(user):
    """이수 과목 전체만 물었으면 그 목록. 안 들은 과목도 함께 물었으면 이 목록만으로 답이 되지 않아 None."""
    asked = _asked_of(user)
    return asked.get(TAKEN) if LEFT not in asked else None


def brief(user, sel):
    """답 앞의 '쓸 값' 칸에 과목 목록을 옮기지 않게 할 질문인가. 앞 칸을 목록으로 채우면 답에서 과목이 빠지거나 시간이 늘어난다."""
    asked = _asked_of(user)
    if own_list(user):
        return True
    if asked.get('졸업 전체'):
        return False
    long_list = wanted(sel) and len(untaken_courses.names_listed(asked)) >= _LONG
    return long_list or _count_to_copy(user, asked) >= _TO_COPY


def _count_to_copy(user, asked):
    """프로그램이 이미 골라 답에 그대로 옮기면 되는 목록의 과목 수. 학점을 셈하는 질문은 앞 칸에서 셈해야 하므로 0."""
    question = str(user.get('질문') or '')
    if level_courses.NEEDS_CREDITS.search(question):
        return 0
    found = []
    if not _SAYS_TAKEN.search(SAYS_NOT_YET.sub(' ', question)):
        # 들은 과목을 물었으면 조회로 찾은(하나도 이수하지 않은) 과목은 옮길 목록이 아니다
        found = (user.get(queried_courses.FOUND) or {}).get('과목') or []
    return max(len(found), len(level_courses.listed(asked)))


def copying(raw, got):
    """모델이 쓰던 글(raw)이 이수 과목 전체를 옮기고 있었는가(과목 이름 10개 이상)."""
    return sum(line.split(' | ')[0] in raw for term in got.values() for line in term['과목']) >= 10


def show(got):
    """이수 과목 전체를 답으로 보여 줄 글. 모델이 옮겨 쓰다 길이에 걸렸을 때 쓴다."""

    def heading(term):
        year, _, part = term.partition('-')
        if not part:
            return term
        return '%s년 %s' % (year, part + '학기' if part.isdigit() else part + ' 계절학기')

    return '\n\n'.join(
        '**%s — 이수한 학점 %s**\n%s'
        % (
            heading(term),
            cell['이수한 학점'],
            '\n'.join('- ' + ' · '.join(line.split(' | ')) for line in cell['과목']),
        )
        for term, cell in got.items()
    )


# 다른 파일이 course_lists의 이름으로 부르는 것. my_record와 requirement_values도 course_lists.my_record처럼 부르므로 맨 위의 import를 지우지 않는다
_opens, _passed, _state_of = course_status.opens, course_status.is_passed, course_status.state_of
_KINDS, _kinds, _TERM = course_status.KINDS, course_status.kinds_in, course_status.TERM_ORDER

MIXED, queried = queried_courses.MIXED, queried_courses.found_courses
same_list, _beyond = queried_courses.same_as_listed, queried_courses._by_hidden_column

_level_left, _level_all, _level_had = level_courses.missed, level_courses.took_all, level_courses.taken_of_level
_KIND_TOO = level_courses.KIND_TOO

opens_said, terms, _AGAIN = open_terms.mentioned_courses_open, open_terms.next_term_cell, open_terms.AGAIN
_suggest, _soon = next_courses.suggestions, next_courses.first_to_take
_no_more, _leave = next_courses.nothing_left, next_courses.leave_of_absence

_hearing, _hearing_kind = my_courses.taking_now, my_courses.taking_of_kind
_times, _by_credit, _extreme = my_courses.times_taken, my_courses.of_credits, my_courses.best_or_worst

pass_all_first, short_used = asked_view.all_passed_first, asked_view.short_names_used

LATE_KEY, _LATE_OK = late_courses.LATE_KEY, late_courses.ASKS_LATE
late_group, late_node = late_courses.late_group, late_courses.late_node
late_head, late_text, said_course = late_courses.late_head, late_courses.late_text, late_courses.said_course

PACE_KEY, NOTE_PACE, _pace = term_plan.PACE_KEY, term_plan.NOTE_PACE, term_plan.pace
_plan, _plan_of, _KIND_ROWS = term_plan.plan, term_plan.plan_of, term_plan.KIND_ROWS
_plan_year, _roadmap = term_plan.year_against_plan, term_plan.roadmap

FINISH_KEY, _finish = finish_time.FINISH_KEY, finish_time.until_graduation
NOTE_LEFT, NOTE_FINISH = finish_time.NOTE_LEFT, finish_time.NOTE_FINISH
EACH_KEY = per_term.SPREAD_KEY
MANY_KEY, _how_many = course_counts.MANY_KEY, course_counts.courses_needed

PLUS_KEY, AFTER_NOW = added_credits.PLUS_KEY, added_credits.AFTER_NOW
_plus, note_plus = added_credits.after_adding, added_credits.note_plus
ALL_MUST_KEY, _ALL_MUST = assumed_courses.ALL_MUST_KEY, assumed_courses.ASKS_ALL_REQUIRED
_all_must, _total_if = assumed_courses.all_required, assumed_courses.queried_majors
