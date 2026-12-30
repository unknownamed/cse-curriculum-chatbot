"""판정 결과의 값표를 작성 모델이 읽기 쉬운 짧은 꼴(칸마다 한 줄 글)로 옮긴다.

requirement_values가 만든 표를 받아 같은 값의 짧은 표를 돌려준다. 값을 새로 계산하지 않고 옮기기만 한다.
요건 한 줄의 글(_row)과 확실히 모자란 학점(least)은 question_focus 등도 가져다 쓴다."""

from . import requirement_values

HEAD = (
    '학생이 화면에 넣은 지금 이수 내역으로 계산한 값이다. 앞 대화에 나온 값과 다르면 여기의 값이 지금 값이다. '
    '판정은 학생이 넣은 이수 내역이 맞다는 전제의 결과다.'
)
# _row가 따로 적는 칸. 나머지 칸은 이름과 값을 그대로 적는다
_ROW_FIELDS = (
    '요건',
    '기준',
    '학생',
    '결과',
    '부족',
    '빠진 과목',
    '빠진 과목 학점',
    '빠진 영역',
    '기준보다 넘은 학점',
    '기준값의 구성(원문)',
)


def short(tab):
    """값표 → 짧은 값표. 칸의 차례는 받은 표를 따른다."""
    cells = {}
    for key, value in tab.items():
        if key in ('확인하지 못한 요건 수', '학점 합계', '구분별 과목 수·학점 합'):
            continue  # '확인하지 못한 요건'과 '구분별 과목 수와 학점'에 같은 값이 있다
        write = _WRITERS.get(key)
        cells.update(write(key, value, tab) if write else {key: value})
    return cells


# 요건 한 줄
def least(row):
    """기준을 넘긴 학점을 넣는지만 원문이 정하지 않아 '확인하지 못함'인 요건(졸업 잔여학점)에서, 확실히 세는 학점만으로 모자란 학점. 아니면 None."""
    if row.get('결과') != '확인하지 못함' or '넘긴' not in str(row.get('학생')):
        return None
    need, had = requirement_values._num(row.get('기준')), requirement_values._num(row.get('학생'))
    if need is None or had is None or need <= had:
        return None
    return requirement_values.judging._num(need - had)


def verdict(text, rows):
    """'확인한 요건은 모두 충족…'인데 확실히 세는 학점만으로는 모자란 요건이 있으면 그것을 앞에."""
    lacking = [(row['요건'], least(row)) for row in rows or [] if least(row)]
    if not lacking or not str(text).startswith('확인한 요건은 모두 충족'):
        return text
    return '%s, 그 밖의 확인한 요건은 모두 충족, 졸업 가능 여부는 정하지 않음' % ', '.join(
        '%s은 자유선택만 세면 %s학점 부족' % pair for pair in lacking
    )


def _row(row):
    """요건 한 줄: 기준 | 학생 값 | 결과 | 부족·빠진 것 | 넘은 학점 | 그 밖의 칸 | 기준값의 구성."""
    credits, few = row.get('빠진 과목 학점') or {}, least(row)
    parts = [
        '기준 %s' % str(row.get('기준')).replace('개 영역에서 영역별 ', '개 영역 모두에서 영역마다 '),
        '학생 %s' % row.get('학생'),
        '자유선택만 세면 부족 %s학점' % few if few else str(row.get('결과')),
    ]
    if row.get('부족') is not None:
        parts.append('부족 %s학점' % row['부족'])
    if row.get('빠진 과목'):
        names = [name + ('(%s학점)' % credits[name] if name in credits else '') for name in row['빠진 과목']]
        parts.append('빠진 과목 ' + ', '.join(names))
    if row.get('빠진 영역'):
        parts.append('빠진 영역 ' + ', '.join(row['빠진 영역']))
    if row.get('기준보다 넘은 학점'):
        parts.append('기준보다 넘은 학점 %s' % row['기준보다 넘은 학점'])
    for key, value in row.items():
        if key not in _ROW_FIELDS and value not in (None, '', []):
            parts.append('%s %s' % (key, value if isinstance(value, (str, int, float)) else ', '.join(map(str, value))))
    if row.get('기준값의 구성(원문)'):
        parts.append('기준은 %s' % _made_of(row['기준값의 구성(원문)']))
    return ' | '.join(parts)


def _made_of(rows):
    """기준값의 구성을 '전공필수 21(…) + 전공선택 57 [19쪽 …]'처럼 한 줄로. 원문 위치는 끝에 한 번씩만."""
    places = []

    def text(rows):
        parts = []
        for row in rows:
            for place in row.get('원문 위치') or []:
                if place not in places:
                    places.append(place)
            inner = '(%s)' % text(row['구성']) if row.get('구성') else ''
            parts.append('%s %s' % (row['이름'], row['학점']) + inner)
        return ' + '.join(parts)

    line = text(rows)
    return line + (' [%s]' % ', '.join(places) if places else '')


# 과목과 과목 수
def _course(course):
    """'과목명 학수번호 3학점 2026-1학기 A0'."""
    name = str(course.get('과목명')) + (' ' + course['학수번호'] if course.get('학수번호') else '')
    rest = [
        '%s학점' % course['학점'] if course.get('학점') is not None else None,
        '%s학기' % course['학기'] if course.get('학기') else None,
        course.get('성적'),
    ]
    return name + ' ' + ' '.join(x for x in rest if x)


def _count_and_credits(cell):
    return '%d과목 %s학점' % (cell['과목 수'], cell['학점 합'])


def _credit(cell):
    """한 학기(연도)의 과목 수와 학점, 구분별 값."""
    whole = '전체 %d과목 %s학점' % (cell['과목 수'], cell['학점 합'])
    return ' · '.join([whole] + ['%s %s' % pair for pair in cell['구분별'].items()])


def _named(cell):
    """구분별 과목 수와 과목 이름."""
    names = cell.get('과목명') or {}
    lines = {'전체': '%d과목' % cell['과목 수']}
    for kind, count in cell['구분별 과목 수'].items():
        lines[kind] = '%d과목' % count + (': ' + ' / '.join(names[kind]) if names.get(kind) else '')
    return lines


# 값표의 칸마다 옮기는 함수: (칸 이름, 값, 값표) → 짧은 표에 넣을 칸들
def _write_heading(key, value, tab):
    return {'설명': HEAD}


def _write_rows(key, rows, tab):
    return {key: {row['요건']: _row(row) for row in rows}}


def _write_verdict(key, text, tab):
    return {key: verdict(text, tab.get('요건별'))}


def _write_by_kind(key, kinds, tab):
    return {
        key: {
            kind: {'합': _count_and_credits(cell), '과목': [_course(c) for c in cell['과목']]}
            for kind, cell in kinds.items()
        }
    }


def _write_unknown(key, rows, tab):
    return {
        key: {
            '수': len(rows),
            '항목': ['%s — %s' % (row['요건'], row['이유']) if row.get('이유') else row['요건'] for row in rows],
        }
    }


def _write_tally(key, tally, tab):
    """구분·학기·연도·성적마다의 과목 수와 학점."""
    zero = tally['0학점 과목']
    cells = {'구분별 과목 수와 학점': _tally_by_kind(tally['과목 수'], tab)}
    if zero['과목 수']:
        cells['0학점 과목'] = _named(zero)
    cells['학기별'] = {term: _credit(cell) for term, cell in tally['학기별'].items()}
    cells['연도별'] = {year: _credit(cell) for year, cell in tally['연도별'].items()}
    cells['성적별'] = {grade: _named(cell) for grade, cell in tally['성적별'].items()}
    return cells


def _tally_by_kind(counts, tab):
    """구분마다 '12과목 36학점, 0학점을 빼면 11과목' 꼴의 글."""
    judged = tab.get('결론') != '판정하지 않음'
    credits, small = _credits_by_kind(tab, judged), tab.get('구분별 과목 수·학점 합') or {}
    all_counts, without_zero = counts['구분별'], counts['0학점 과목을 뺀 과목 수']
    cells = {
        '성적표의 과목(행)': '%d과목' % counts['성적표의 과목(행)'],
        '학점에 든 과목': '%d과목' % counts['학점에 든 과목'],
        '0학점을 뺀 과목': '%d과목' % without_zero['전체'],
    }
    kinds = list(all_counts)
    if judged and credits.get('전공기초') and '전공기초' not in kinds:
        kinds.append('전공기초')
    for kind in kinds:
        general = judged and kind == '교양'
        if general:
            credit = credits.get('교양 이수')
        else:
            credit = credits.get(kind, (small.get(kind) or {}).get('학점 합'))
        count, count_without_zero = all_counts.get(kind, 0), without_zero.get(kind, 0)
        text = '%d과목 %s학점' % (count, credit)
        if general:
            text += ', 졸업학점 인정 %s학점' % credits['교양 인정']
        if count != count_without_zero:
            text += ', 0학점을 빼면 %d과목' % count_without_zero
        cells[kind] = text
    return cells


def _credits_by_kind(tab, judged):
    """구분마다의 학점. 판정하지 않는 학생은 학점 합계가 없으므로 이수구분별 과목에서 더한다."""
    credits = dict(tab.get('학점 합계') or {})
    if not judged:
        for name, cell in tab['이수구분별 과목'].items():
            for kind in dict.fromkeys(filter(None, requirement_values.judging._cat(name))):
                credits[kind] = requirement_values.judging._num((credits.get(kind) or 0) + cell['학점 합'])
    return credits


def _write_all_passed(key, cell, tab):
    """지금 듣는 과목을 모두 통과했을 때의 값."""
    lines = {}
    for name, value in cell.items():
        if name == '총 인정 학점':
            lines[name] = '%s학점' % value
        elif name == '결론':
            lines[name] = verdict(value, cell.get('요건별'))
        elif name == '요건별':
            lines[name] = {row['요건']: _row(row) for row in value}
        else:
            lines[name] = _count_and_credits(value)
    return {key: lines}


def _write_taking(key, courses, tab):
    """지금 듣는 과목을 이수구분별로."""
    count = len({c.get('학수번호') or c.get('과목명') for c in courses})
    credits = requirement_values.judging._num(sum(c.get('학점') or 0 for c in courses))
    by_kind = {}
    for course in courses:
        again = ' (이미 이수했고 다시 듣는 중)' if course.get('이미 이수') else ''
        by_kind.setdefault(course.get('이수구분'), []).append(_course(course) + again)
    return {key: {'합': '%d과목 %s학점' % (count, credits), **by_kind}}


def _write_failed(key, courses, tab):
    """학점을 얻지 못한 과목과, 그 뒤에 다시 이수했는지."""

    def line(course):
        again = None
        if course.get('다시 이수'):
            again = '뒤에 다시 이수함'
        elif course.get('다시 듣는 중'):
            again = '지금 다시 듣는 중'
        return ' | '.join(x for x in (_course(course), course.get('이수구분'), again, course.get('꼭')) if x)

    return {key: [line(c) for c in courses]}


def _write_outside(key, courses, tab):
    """편성표에서는 전공인데 다른 이수구분으로 이수한 과목."""

    def line(course):
        text = _course(course)
        if course.get('다시 이수'):
            text += ' (뒤에 다시 이수함)'
        if course.get('편성표'):
            text += ' (성적표 %s, 편성표 %s)' % (course['성적표'], course['편성표'])
        return text

    return {key: [line(c) for c in courses]}


_WRITERS = {
    '이 표': _write_heading,
    '요건별': _write_rows,
    '결론': _write_verdict,
    '이수구분별 과목': _write_by_kind,
    '확인하지 못한 요건': _write_unknown,
    requirement_values.TALLY_KEY: _write_tally,
    requirement_values.PASS_ALL_KEY: _write_all_passed,
    requirement_values.NOW_KEY: _write_taking,
    requirement_values.FAILED_KEY: _write_failed,
    requirement_values.OUTSIDE_KEY: _write_outside,
}
