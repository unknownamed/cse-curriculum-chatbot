"""질문이 말한 때('다음 학기', '2학년 2학기')를 성적표의 학기로 잇는다."""

import re

from . import judging, requirement_values
from .course_record_text import passed
from .grade_questions import erased

# 지금을 기준으로 한 때
_WHEN = re.compile(r'(?:이번|요번|다음|담|지난|저번|직전)\s*학기|올해|내년|작년')
NEXT = re.compile(r'(?:다음|담)\s*학기')
# '졸업까지 몇 학기 남았어', '몇 학기째야'
_COUNT_TERMS = re.compile(r'몇\s*학기\S{0,2}\s*(?:더\s*)?(?:남|다녔|다닌|다니|다녀|들었|했|됐|지났)|몇\s*학기째')
# '2학년 2학기', '2-2'
_YEAR_TERM = re.compile(r'([1-4])\s*학년\s*([12])\s*학기|(?<![\d.\-])([1-4])\s*-\s*([12])(?![\d.\-])')


def _regular_terms(courses):
    """성적표에 있는 정규 학기 [(년도, 학기)] 차례대로."""
    return sorted(
        {
            (int(c['년도']), int(c['학기']))
            for c in courses
            if str(c.get('년도') or '').isdigit() and str(c.get('학기')) in ('1', '2')
        }
    )


def terms(courses, admission_year=None):
    """→ (마지막 정규 학기, 그다음 정규 학기, 지금 듣는 중인가, 마지막이 (몇 번째, 'N학년 M학기'), 다음이 (…)). 정규 학기가 없으면 None.
    몇 학년 몇 학기인지는 정규 학기 수로 센다. 입학 첫 학기부터 있는 성적표이고 학기 차례가 맞을 때만 적고, 아니면 None이다."""
    regular = _regular_terms(courses)
    if not regular:
        return None
    year, semester = regular[-1]
    taking = any(
        not (c.get('성적') or '').strip()
        for c in courses
        if (str(c.get('년도')), str(c.get('학기'))) == (str(year), str(semester))
    )
    following = (year, 2) if semester == 1 else (year + 1, 1)
    from_start = admission_year and regular[0] == (int(admission_year), 1)

    def school_year(nth, semester):
        if from_start and nth <= 8 and (nth - 1) % 2 + 1 == semester:
            return nth, '%d학년 %d학기' % ((nth + 1) // 2, semester)
        return None

    count = len(regular)
    return (
        (year, semester),
        following,
        taking,
        school_year(count, semester),
        school_year(count + 1, following[1]),
    )


def own_terms(courses, text, adm=None):
    """'다음 학기'처럼 지금을 기준으로 한 때를 말한 질문: 성적표의 마지막 정규 학기와 그다음 정규 학기. 아니면 None. adm: 입학연도.
    몇 학년 몇 학기인지는 다음 학기나 학기 수를 물었을 때만 붙인다."""
    text = str(text or '')
    counting = '휴학' not in text and _COUNT_TERMS.search(text)
    found = terms(courses, adm) if _WHEN.search(text) or counting else None
    if not found:
        return None
    (year, semester), following, taking, last, after = found
    if not (NEXT.search(text) or counting):
        last = after = None
    nth = ', 정규 학기로 %d번째 = %s'.__mod__
    line = '성적표의 마지막 정규 학기 %d-%d학기(%s%s) | 휴학하지 않으면 그다음 정규 학기는 %d-%d학기, 곧 %d학기%s' % (
        year,
        semester,
        '지금 듣는 중 — 성적이 아직 없는 과목이 있음' if taking else '성적이 모두 나옴',
        nth(last) if last else '',
        following[0],
        following[1],
        following[1],
        nth(after).replace(', ', '(', 1) + ')' if after else '',
    )
    if counting and last:
        line += ' | 정규 학기로 센 것: %d개 학기째%s. 교육과정 편성표의 마지막 학기는 4학년 2학기(8번째) — 그때까지 남은 정규 학기 %d개. 최소 재학 학기 수는 원문이 정하지 않음' % (
            last[0],
            '를 듣는 중' if taking else '까지 마침',
            8 - last[0],
        )
    return line


def said_term(tab, courses, adm, text):
    """'(2학년 2학기 때 몇 학점?) 그 학기 전공만 치면?' — 학년·학기를 성적표의 학기로 잇고, 값표(tab)의 그 학기 줄을 함께 준다. 없으면 None."""
    found = _YEAR_TERM.search(text)
    if (
        not found
        or not adm
        or re.search(
            r'안\s*들|못\s*들|듣지\s*않|미이수|편성|개설|열리|열려|배치|로드맵|들어야|들을|끝|마치|마쳤|까지|지금|학기\s*(?:인데|이고|이야|이라|라서|재학|다니)',
            text,
        )
    ):
        return None
    year, semester = (int(v) for v in ((found[1], found[2]) if found[1] else (found[3], found[4])))
    nth, regular = (year - 1) * 2 + semester, _regular_terms(courses)
    if not regular or regular[0] != (int(adm), 1) or nth > len(regular) or regular[nth - 1][1] != semester:
        return None
    name, key = '%d학년 %d학기' % (year, semester), '%d-%d' % regular[nth - 1]
    by_term = tab.get('학기별')
    line = by_term.get(key) if isinstance(by_term, dict) else None
    there = [c for c in courses if '%s-%s' % (c.get('년도'), c.get('학기')) == key]
    gone = erased(courses)
    old = [c for c in there if id(c) in gone]
    if not old or not isinstance(line, str):
        return {name: '이 성적표의 %s학기%s' % (key, ' — ' + line if isinstance(line, str) else '')}
    # 값표의 학기별 줄은 지워진 기록을 뺀 값이라, 그 학기에 이수한 수를 먼저 적는다
    taken = [c for c in there if passed(c)]
    return {
        name: '이 성적표의 %s학기 — 그 학기에 이수한 것은 %d과목 %s학점. 그 가운데 뒤에 다시 이수해 지워진 %s을(를) 빼면(지금 학점으로 세는 것) %s'
        % (
            key,
            len(taken),
            requirement_values._credits(taken),
            ', '.join('%s %s %s학점' % (c.get('과목명'), c['성적'], judging._num(c.get('학점') or 0)) for c in old),
            line,
        )
    }
