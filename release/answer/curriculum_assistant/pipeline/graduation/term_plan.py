"""학기별 배분표(원문 16쪽)·전공 로드맵(15쪽)과 성적표를 견준 값.

'나 지금 잘 듣고 있는 거 맞아?', '배분표보다 균교 많이 들은 거지?', '로드맵대로 들었는지 봐줘'에 답할 칸을 만든다.
배분표는 학기마다 학점을 나누어 놓은 계획일 뿐이라, 뒤처졌다는 말 대신 계획과의 차이를 준다."""

import re
from dataclasses import dataclass

from . import judging, late_courses, question_focus
from .course_status import (
    NOT_JUDGED,
    PASSED,
    TAKING,
    entry_year,
    grade,
    is_judged,
    is_passed,
    is_taking,
    level_term,
    required_majors,
)

PACE_KEY = '학기별 배분표와 견준 지금 상태'
NOTE_PACE = (
    ' 지금까지 잘 따라가고 있는지, 늦었는지를 묻는 질문이므로 "%s"의 "답"을 첫 문장으로 쓴다. 졸업까지 모자란 요건은 남은 학기에 채울 것이라 늦었다거나 잘못 듣고 있다는 근거로 쓰지 않는다.'
    % PACE_KEY
)
_ASKS_PACE = re.compile(
    r'(?:잘|제대로|적당히|정상적으로)\s*(?:듣|하|따라가|가|채우|다니)고\s*있|뒤처|뒤쳐|밀린\s*(?:거|편)|늦은\s*(?:거|편)|빠른\s*(?:거|편)|늦었|늦나|늦어|늦지|밀렸|페이스|남들\s*(?:보다|만큼)|또래'
)
_SAYS_PLAN = re.compile(r'배분\s*표|배분\s*(?:된\s*)?학점')
_COMPARES = re.compile(r'많|적[은게어]|보다|더\s*(?:들|이수|채)|덜|넘|모자|부족|맞게|대로|만큼|다\s*(?:들|채)|채[웠운]')

# (구분, 질문에서 찾는 말, 배분표의 줄 [(왼쪽 분류, 행 이름)], '학점 합계'의 칸). '전공필수'처럼 긴 이름을 먼저 찾는다
KIND_ROWS = (
    ('전공필수', r'전공\s*필수|전필', [('최소전공', '전공필수')], '전공필수'),
    ('전공선택', r'전공\s*선택|전선', [('최소전공', '전공선택'), ('심화전공', '전공선택')], '전공선택'),
    ('기초교양', r'기초\s*교양|기교', [('교양', '기초교양')], '기초교양'),
    ('균형교양', r'균형\s*교양|균교', [('교양', '균형교양')], '균형교양'),
    ('전공', r'전공', [('심화전공', '소계')], '전공'),
    ('교양', r'교양', [('교양', '소계')], '교양 이수'),
)


# 배분표 읽기
def _plan_table(kg):
    return (kg.nodes.get('I.TERM_PLAN') or {}).get('member_rows') or []


def plan(kg):
    """배분표의 졸업학점 줄: [1학년 1학기, …, 4학년 2학기] 학점. 없으면 []."""
    for row in _plan_table(kg):
        values = row.get('values') or {}
        if '졸업학점' in str(values.get('원문 행 명칭') or row.get('label') or ''):
            by_term = sorted(
                (at[1], at[2], credit)
                for column, credit in values.items()
                for at in [re.search(r'([1-4])학년\s*([12])학기', column)]
                if at and isinstance(credit, (int, float))
            )
            return [credit for _year, _term, credit in by_term] if len(by_term) == 8 else []
    return []


def plan_of(kg, wanted_rows):
    """배분표에서 그 구분 줄(여럿이면 합)의 [1학년 1학기, …, 4학년 2학기] 학점. 빈칸은 0. 줄이 없으면 []."""
    total, found = [0] * 8, 0
    for row in _plan_table(kg):
        values = row.get('values') or {}
        if (values.get('원문 왼쪽 분류2'), values.get('원문 행 명칭')) not in wanted_rows:
            continue
        found += 1
        for column, credit in values.items():
            at = re.search(r'([1-4])학년\s*([12])학기', column)
            if at and isinstance(credit, (int, float)):
                total[(int(at[1]) - 1) * 2 + int(at[2]) - 1] += credit
    return total if found == len(wanted_rows) else []


def plan_top(kg):
    """배분표에서 가장 많은 학기의 학점."""
    return max(plan(kg), default=None)


def _kinds_said(text):
    """글에서 말한 구분들 [(구분, 배분표의 줄, '학점 합계'의 칸)]. 읽은 말은 지워 '전공필수'를 전공으로 다시 읽지 않는다."""
    said = []
    for name, pattern, lines, field in KIND_ROWS:
        if re.search(pattern, text):
            said.append((name, lines, field))
            text = re.sub(pattern, ' ', text)
    return said


def _than_plan(diff):
    """학생 학점 − 배분표 학점."""
    if not diff:
        return '배분표와 같음'
    return '배분표보다 %s학점 %s' % (judging._num(abs(diff)), '많음' if diff > 0 else '적음')


# '나 지금 잘 듣고 있는 거 맞아?'
@dataclass
class _PlanLine:
    """견줄 배분표 한 줄."""

    about: str  # 말한 구분('전공 '), 졸업학점 전체면 빈 글자
    credits: list  # 학기마다의 계획 학점
    field: str  # 학생 학점을 읽는 '학점 합계'의 칸

    def planned(self, terms):
        return sum(self.credits[:terms])

    def had(self, result):
        return (result.get('학점 합계') or {}).get(self.field) or 0


def pace(kg, user, result, courses, after, sel=None):
    """지금까지 다닌 학기만큼을 학기별 배분표와 견준 값 — '전공은 잘 듣고 있는 거야?', '남들보다 늦은 편이야?'."""
    question = user.get('질문') or ''
    if not is_judged(result) or not _ASKS_PACE.search(question):
        return {}
    if sel and 0 < len(sel.get('courses') or []) <= 3:
        return late_courses.still_in_time(kg, result, courses, sel)
    kinds = _kinds_said(question)
    if len(kinds) > 1:
        return {}
    if kinds:
        name, rows, field = kinds[0]
        line = _PlanLine(name + ' ', plan_of(kg, rows), field)
    else:
        line = _PlanLine('', plan(kg), '인정 학점')
    terms = question_focus._terms(courses, entry_year(result))
    if not terms or not terms[3] or not line.credits or line.field not in (result.get('학점 합계') or {}):
        return {}
    last, taking = terms[3][0], terms[2]
    if last > 8:
        return {}

    finished = last - 1 if taking else last  # 성적이 모두 나온 정규 학기의 수
    with_taking = bool(taking and after)
    cell = {}
    if finished:
        cell['지금까지 이수한 %s학점' % line.about] = _pace_line(line, finished, result)
    if with_taking:
        cell['지금 듣는 과목을 모두 통과하면'] = _pace_line(line, last, after[0])
    overdue = _overdue(kg, finished, after[1] if after else courses)
    if '교양' not in line.about:
        cell['편성 학년·학기가 지났는데 이수하지 않은(지금 듣고 있지도 않은) 전공필수'] = ', '.join(overdue) or '없음'
    cell['배분표의 뜻'] = (
        '학기마다 학점을 나누어 놓은 계획(원문 16쪽). 그 학기에 반드시 채워야 하는 최소 학점인지는 원문이 정하지 않음'
    )
    if last < 8:
        cell['아직 모자란 요건을 채울 수 있는 남은 정규 학기'] = '4학년 2학기까지 %d개 학기' % (8 - last)
    if with_taking:
        head = _pace_head(line, last, after[0], overdue, '지금 듣는 과목을 모두 통과하면 ')
    else:
        head = _pace_head(line, finished, result, overdue, '')
    return {PACE_KEY: {'답': head, **cell}}


def _pace_line(line, terms, result):
    planned, had = line.planned(terms), line.had(result)
    return '배분표의 %s까지 %s합계 %s학점 | 학생 %s학점 | %s' % (
        level_term(terms),
        line.about,
        judging._num(planned),
        judging._num(had),
        _than_plan(had - planned),
    )


def _pace_head(line, terms, result, overdue, when):
    """답의 첫 줄 — 계획과의 차이와, 편성 학기가 지난 전공필수."""
    diff = line.had(result) - line.planned(terms)
    head = '%s배분표의 %s까지 %s계획%s' % (
        when,
        level_term(terms),
        line.about,
        '과 학점이 같음' if not diff else '보다 %s학점 %s' % (judging._num(abs(diff)), '많음' if diff > 0 else '적음'),
    )
    if '교양' in line.about:
        return head
    if overdue:
        return head + '. ' + '편성 학기가 지났는데 이수하지 않은 전공필수가 있음: %s' % ', '.join(overdue)
    return head + '. ' + '편성 학기가 지난 전공필수는 빠진 것이 없음'


def _overdue(kg, finished, courses):
    """편성 학년·학기가 이미 지났는데 이수하지 않은 전공필수의 이름."""
    names = []
    for node in required_majors(kg):
        year = str(node['attrs'].get('year') or '')
        terms = re.findall(r'[12]', str(node['attrs'].get('term') or ''))
        if (
            year.isdigit()
            and terms
            and (int(year) - 1) * 2 + int(max(terms)) <= finished
            and not is_passed(kg, node, courses)
        ):
            names.append(node['name'])
    return names


# '배분표에 1학년 균형교양 몇 학점으로 돼 있는데 나 그거보다 많이 들은 거지?'
def year_against_plan(kg, user, result, courses):
    """배분표의 그 학년(학기) 학점과 학생이 그때 이수한 학점을 나란히. 계절학기는 배분표에 칸이 없어 따로 센다."""
    from .course_filters import _when

    question, full = str(user.get('질문') or ''), str(user.get('질문 풀이') or '')
    level = r'([1-4])\s*학년(?:\s*([12])\s*학기)?'
    at = re.search(level, question) or re.search(level, full)
    if (
        not is_judged(result)
        or not at
        or not _SAYS_PLAN.search(question + ' ' + full)
        or not _COMPARES.search(question)
    ):
        return {}
    kinds = _kinds_said(question) or _kinds_said(full)
    if len(kinds) != 1:
        return {}
    name, credits, year = kinds[0][0], plan_of(kg, kinds[0][1]), int(at[1])
    in_year = _when('%d학년 때' % year, courses, entry_year(result))
    if not credits or not in_year:
        return {}
    taken = _taken_of_kind(courses, name, in_year[1])
    terms = [at[2]] if at[2] else ['1', '2']
    planned = [credits[(year - 1) * 2 + int(term) - 1] for term in terms]
    had = [sum(c.get('학점') or 0 for c in taken if str(c.get('학기')) == term) for term in terms]
    seasonal = 0 if at[2] else sum(c.get('학점') or 0 for c in taken if str(c.get('학기')) not in ('1', '2'))

    diff = sum(had) - sum(planned)
    when = '%d학년%s' % (year, ' %s학기' % at[2] if at[2] else '')
    if seasonal:
        compared = '정규 학기만 세면 %s, 계절학기까지 넣으면 %s' % (_than_plan(diff), _than_plan(diff + seasonal))
        seasonal_note = ' | 계절학기 %s학점까지 넣으면 %s학점' % (
            judging._num(seasonal),
            judging._num(sum(had) + seasonal),
        )
    else:
        compared, seasonal_note = _than_plan(diff), ''
    return {
        '%s 배분표와 견준 %s'
        % (when, name): {
            '답': '%s에 이수한 %s — ' % (when, name) + compared,
            '배분표': _credits_by_term(terms, planned),
            '학생': _credits_by_term(terms, had) + seasonal_note,
        }
    }


def _taken_of_kind(courses, name, in_year):
    """그 학년에 이수한 과목 가운데 그 구분(교양·전공·전공필수…)인 것. 재수강으로 지워진 기록은 뺀다."""
    erased = {id(c) for c in question_focus._erased(courses)}
    kind = {'교양': r'(?:기초|균형|확대)교양', '전공': r'전공'}.get(name, name)
    return [
        c
        for c in courses
        if grade(c) in judging.PASS_GRADES
        and id(c) not in erased
        and in_year(c)
        and re.match(kind, re.sub(r'\s+', '', str(c.get('이수구분') or '')))
    ]


def _credits_by_term(terms, credits):
    total = '%s학점' % judging._num(sum(credits))
    if len(credits) == 1:
        return total
    return total + '(%s)' % ', '.join('%s학기 %s' % (t, judging._num(x)) for t, x in zip(terms, credits))


# '로드맵대로 들었는지 봐줘'
def roadmap(kg, sel, result, courses):
    """로드맵의 배치 학기를 성적표의 지금 학기까지로 끊어 견준다. 아직 때가 오지 않은 과목은 안 들은 것으로 세지 않는다."""
    rows = [
        row.get('values') or {}
        for picked in sel.get('nodes') or []
        for row in (kg.nodes.get(picked) or {}).get('member_rows') or []
        if '로드맵 배치 학년' in (row.get('values') or {})
    ]
    # 과목을 짚어 물은 질문('졸논은 언제 써')에는 붙이지 않는다
    if not rows or sel.get('courses') or result.get('결론') == NOT_JUDGED:
        return {}
    terms = question_focus._terms(courses, entry_year(result))
    last = terms[3] if terms else None
    if not last:
        return {}
    by_name = {judging._n(c['name']): c for c in kg.courses.values()}
    on_time = early = 0
    missed, later, starred = [], [], {}
    for row in rows:
        name = row.get('로드맵에 배치된 과목명') or ''
        node = by_name.get(judging._n(name))
        nth = (int(row['로드맵 배치 학년']) - 1) * 2 + int(str(row.get('로드맵 배치 학기') or '1')[0])
        if not node:
            continue
        passed, taking = is_passed(kg, node, courses), is_taking(kg, node, courses)
        if row.get('로드맵의 필수 표시 기호'):
            starred[name] = PASSED if passed else _starred_state(row, taking)
        if passed:
            on_time, early = on_time + (nth <= last[0]), early + (nth > last[0])
        elif nth > last[0]:
            later.append(_roadmap_course(name, row))
        else:
            missed.append(_roadmap_course(name, row) + (' — 지금 듣는 중' if taking else ''))
    cell = {
        '이 학기까지 로드맵에 배치된 과목': '%d과목 가운데 %d과목 이수' % (on_time + len(missed), on_time),
        '그 가운데 아직 이수하지 않은 것': missed or '없음 — 이 학기까지는 로드맵에 배치된 과목을 모두 이수함',
    }
    if starred:
        cell['필수 표시(*)가 있는 과목'] = starred
    cell['아직 때가 오지 않은 과목(안 들은 것으로 세지 않음)'] = '%d과목%s' % (
        len(later),
        ': ' + ', '.join(later) if later and len(later) <= 12 else '',
    )
    if early:
        cell['로드맵보다 먼저 이수한 과목 수'] = '%d과목' % early
    return {'로드맵과 지금까지를 맞춰 본 것(성적표는 정규 학기로 %d번째 = %s까지)' % last: cell}


def _starred_state(row, taking):
    place = '(%s학년 %s 배치)' % (row['로드맵 배치 학년'], row.get('로드맵 배치 학기'))
    return (TAKING if taking else '아직 이수하지 않음') + place


def _roadmap_course(name, row):
    return '%s(%s학년 %s%s)' % (
        name,
        row['로드맵 배치 학년'],
        row.get('로드맵 배치 학기'),
        ', 필수 표시 *' if row.get('로드맵의 필수 표시 기호') else '',
    )
