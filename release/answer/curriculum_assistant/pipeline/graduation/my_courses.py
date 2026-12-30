"""성적표에 있는 과목에서 바로 세는 값 — 지금 듣는 과목, 과목마다 이수한 횟수, 성적이 가장 낮은 과목, 몇 학점짜리 과목."""

import re

from . import judging, my_record, question_focus, requirement_values
from .course_status import grade, kinds_in, opens
from .level_courses import LEVEL_OF


def _key(row):
    """같은 과목인지 견주는 값."""
    return row.get('학수번호') or row.get('과목명')


def _credits(row):
    return row.get('학점') or 0


def _count_and_credits(rows):
    return len(rows), judging._num(sum(map(_credits, rows)))


def _with_credits(row):
    return '%s %s학점' % (row.get('과목명'), judging._num(_credits(row)))


def _terms_of(rows):
    return ', '.join(question_focus._term(row) + '학기' for row in rows)


# '이번 학기에 듣는 전공 뭐야?'
def taking_of_kind(sel, courses):
    """지금 듣는 과목 가운데 고르기가 고른 구분의 것."""
    kind = sel.get('지금 듣는 것 가운데')
    if not kind:
        return {}
    taking = [c for c in courses if not grade(c) and kind in re.sub(r'\s+', '', str(c.get('이수구분') or ''))]
    passed = {_key(c) for c in courses if grade(c) in judging.PASS_GRADES}
    names = [_with_credits(c) + ('(이미 이수했고 다시 듣는 중)' if _key(c) in passed else '') for c in taking]
    return {
        '지금 듣는 과목 가운데 %s'
        % kind: {'답': '%d과목 %s학점 — %s' % (*_count_and_credits(taking), ', '.join(names)) if taking else '없음'}
    }


# '지금 듣는 과목들 다 어디로 들어가?'
def taking_now(kg, sel, user, courses, asked):
    """지금 듣는 과목마다 들어가는 구분. 몇 학점인지 물었으면 합계도."""
    taking = [c for c in courses if not grade(c)]
    question = user.get('질문') or ''
    if asked or not 0 < len(taking) <= 12 or sel.get('nodes') or sel.get('courses') or not _asks_taking(question):
        return {}
    cell = {}
    if re.search(r'몇\s*(?:학점|과목|개)|학점\s*(?:총\s*)?몇|얼마', question):
        cell['답'] = '%d과목 %s학점' % _count_and_credits(taking)
    for row in taking:
        cell[_with_credits(row)] = row.get('이수구분') or '구분 표시 없음'
    return {'지금 듣는 과목(%d과목 %s학점)과 들어가는 구분' % _count_and_credits(taking): cell}


def _asks_taking(question):
    """지금 듣는 과목을 물었는가. 통과했을 때나 '듣는 거 말고'를 물은 것은 아니다."""
    return (
        not re.search(r'통과|패스|면(?:\s|[?？.,]|$)', question)
        and re.search(
            r'(?:지금|이번|요번|현재)\s*(?:학기\S{0,2}\s*)?(?:듣(?:는|고)|수강\s*(?:중|하는|하고))|(?:뭐|뭘|무엇|무슨\s*과목)\S{0,2}\s*(?:듣고|수강하고)\s*있|듣는\s*(?:중|과목|거|것)|수강\s*중|몇\s*(?:학점|과목|개)\S{0,2}\s*(?:듣고\s*있|듣는|신청\s*(?:한|했))|신청\s*(?:한\s*)?학점',
            question,
        )
        and not re.search(
            r'(?:듣는|수강\s*(?:중인|하는))\s*(?:과목|거|것)?\S{0,2}\s*(?:말고|빼고|외에|이외|제외)', question
        )
    )


# '심층상담 지금까지 몇 번 했어?'
def times_taken(kg, user, courses, asked):
    """물은 과목을 몇 번 이수했는지. 앞으로 몇 번 더 해야 하는지를 물은 것은 요건이 답한다."""
    question = user.get('질문') or ''
    if not re.search(r'몇\s*(?:번|회|차례)', question) or re.search(
        r'(?:들어|해|이수해|받아|채워)야|필요|최소|원래|더\s|더요?\??$|하면\s*(?:돼|되|끝)|하는\s*(?:거|건|게)|(?<!지금)(?<!여태)(?<!현재)(?<!이제)(?<!이때)까지|남[았은]|이상',
        question,
    ):
        return {}
    texts = []
    for name in (asked or {}).get('과목') or {}:
        node = next((c for c in kg.courses.values() if c['name'] == name), None)
        rows = my_record._find(kg, node, courses) if node else []
        passed = [row for row in rows if grade(row) in judging.PASS_GRADES]
        taking = [row for row in rows if not grade(row)]
        if not passed and not taking:
            continue
        when = '(%s)' % _terms_of(passed) if passed else ''
        again = ', 지금 %d번 더 듣는 중(%s)' % (len(taking), _terms_of(taking)) if taking else ''
        texts.append(name + ' ' + '%d번 이수%s%s' % (len(passed), when, again))
    return {'학생이 지금까지 이수한 횟수': {'답': ' / '.join(texts)}} if texts else {}


# '1학점짜리로 들은 과목 뭐뭐 있지'
def of_credits(user, courses):
    """들은 과목 가운데 그 학점인 것. 학기·성적 같은 다른 조건이 함께 있으면 답이 되지 않아 주지 않는다."""
    question = str(user.get('질문') or '')
    said = re.search(r'(?<![\d.])([0-9])\s*학점\s*(?:짜리|인\s*(?:과목|거|것|게|건|수업)|과목|수업)', question)
    if (
        not said
        or not re.search(r'들은|들었|이수한|이수했|수강한|받은|딴', '%s %s' % (question, user.get('질문 풀이') or ''))
        or re.search(
            r'더|앞으로|남은|안\s*(?:들|채)|몇\s*과목\s*(?:더|남)|들어야|채우|채워|필요|인데|인정|가능|되나|돼',
            question,
        )
        or not re.search(r'뭐|뭔|무엇|무슨|어떤|목록|알려|보여|말해|몇|있', question)
        or re.search(
            r'빼고|빼면|말고|제외|재수강|성적|[A-DFPa-df]\s*(?:\+|0|제로|플)|(?<![A-Za-z])[A-DFP](?![A-Za-z])|[1-4]\s*학년|학기|작년|올해|20\d\d',
            question,
        )
    ):
        return {}
    kinds = kinds_in(question)
    if len(kinds) > 1:
        return {}
    counted = requirement_values._picked(courses, kinds[0][1]) if kinds else requirement_values.counted(courses)
    by_course = {}  # 여러 번 이수한 심층상담은 한 과목으로
    for row in counted:
        if _credits(row) == int(said[1]):
            by_course.setdefault(_key(row), []).append(row)
    names = [
        '%s(%s%s)' % (rows[0].get('과목명'), _terms_of(rows), '에 %d번' % len(rows) if len(rows) > 1 else '')
        for rows in by_course.values()
    ]
    return {
        '들은 %s과목 가운데 %s학점인 것'
        % (kinds[0][0] + ' ' if kinds else '', said[1]): {
            '답': '%d과목 — %s' % (len(names), ', '.join(names)) if names else '없음'
        }
    }


# '내 과목 중에 학점 제일 망한 거 뭐임'
_EXTREME = re.compile(
    r'(?:제일|가장|젤|최고로)\s*(?:(?:성적|학점|점수)\S{0,2}\s*)?(낮|망|못|나쁘|나쁜|안\s*좋|안\s*나|구리|구린|바닥|높|잘|좋)|(최저|최고)\s*(?:성적|학점|점수)|(최악)'
)
_SAYS_WHEN = re.compile(r'학기|학년|작년|올해|20\d\d|(?<![\d.\-])[1-4]\s*-\s*[12](?![\d.\-])')


def best_or_worst(user, courses, kg=None, entry=None):
    """성적이 가장 낮은(높은) 과목. 낙제한 과목까지 견주고, 다시 이수해 지금은 세지 않는 기록은 따로 밝힌다."""
    question = str(user.get('질문') or '')
    extreme = _EXTREME.search(question)
    if not extreme or not _asks_own_grade(question, str(user.get('질문 풀이') or '')):
        return {}
    scope = _compared(kg, courses, entry, question, str(user.get('질문 풀이') or ''))
    if not scope:
        return {}
    label, in_scope = scope
    graded = [c for c in courses if grade(c) in question_focus._ORDER and in_scope(c)]
    if not graded:
        return {}
    lowest = not (extreme[2] == '최고' or re.match(r'높|잘|좋', extreme[1] or ''))
    pick = max if lowest else min  # _ORDER는 높은 성적부터
    erased = question_focus._erased(courses)
    passed = {_key(c) for c in courses if grade(c) in judging.PASS_GRADES}
    live, replaced = [], []
    for c in graded:
        retaken = grade(c) not in judging.PASS_GRADES and _key(c) in passed
        (replaced if id(c) in erased or retaken else live).append(c)

    cell = {}
    worst = _rank(live, pick)
    if live:
        cell['답'] = _with_grade(live, worst)
        earned = [c for c in live if grade(c) in judging.PASS_GRADES]
        if lowest and question_focus._ORDER[worst] not in judging.PASS_GRADES:
            cell['답'] += ' — 학점을 얻지 못한 과목까지 모두 견준 값'
            if earned:
                cell['학점을 얻은 과목 가운데서는'] = _with_grade(earned, _rank(earned, pick))
    if replaced and lowest and (worst is None or _rank(replaced, pick) >= worst):
        cell['뒤에 다시 이수해 지금은 세지 않는 기록 가운데서는'] = _with_grade(replaced, _rank(replaced, pick))
    if any(grade(c) in ('P', 'S') for c in courses):
        cell['견주지 않은 것'] = 'P·S는 등급이 아니라 뺌'
    if not cell:
        return {}
    return {'성적이 가장 %s 과목%s' % ('낮은' if lowest else '높은', '(%s)' % label if label else ''): cell}


def _asks_own_grade(question, reading):
    """받은 성적을 물었는가. '어떤 과목 재수강하는 게 제일 좋아?', '무슨 학기가 제일 낮아?'는 아니다."""
    if re.search(
        r'재수강\S{0,3}면|추천|듣는\s*(?:게|거|것)|들을|들으면|들어야|신청|까지|주는|나오는|난이도|경쟁률|어려|쉬운|쉽',
        question,
    ):
        return False
    if re.search(r'재수강|재이수', question) and not re.search(r'받은|받았|들은|뜬|맞은|내\s*성적|제\s*성적', question):
        return False
    if re.search(
        r'평균|평점|빼고|말고|제외|요건|영역|분야|모자|부족|남[은았]|(?:어느|무슨|몇|어떤)\s*(?:학기|학년)|(?:학기|학년|때)(?:는|가|이|인)|언제',
        question,
    ):
        return False
    return bool(
        re.search(r'성적|점수|학점|망|과목|최저|최고|최악|받|거|것', question) or re.search(r'성적|점수', reading)
    )


def _rank(rows, pick):
    """가장 낮은(높은) 성적이 _ORDER의 몇 번째인지. 과목이 없으면 None."""
    return pick((question_focus._ORDER.index(grade(c)) for c in rows), default=None)


def _with_grade(rows, rank):
    """'D+ — 2과목: 자료구조(2024-1학기), …'"""
    same = [c for c in rows if question_focus._ORDER.index(grade(c)) == rank]
    return '%s — %d과목: %s' % (
        question_focus._ORDER[rank],
        len(same),
        ', '.join('%s(%s학기)' % (c.get('과목명'), question_focus._term(c)) for c in same),
    )


def _compared(kg, courses, entry, question, reading):
    """견줄 과목의 범위 (이름, 과목이 드는지 보는 함수) — '1학년 때 들은 전공 중에'. 범위를 정할 수 없으면 None."""
    from .course_filters import _when

    text = next((t for t in (question, reading) if kinds_in(t) or _SAYS_WHEN.search(t)), '')
    if not text:
        if re.search(r'그\s*중|이\s*중|저\s*중|거기|그\s*과목들|걔', question):
            return None
        return '', lambda c: True
    kinds, labels, tests = kinds_in(text), [], []
    if len(kinds) > 1:
        return None
    if _SAYS_WHEN.search(text):
        level = LEVEL_OF.search(text)
        if level and kg and not re.search(r'학[년기]\s*(?:때|동안)|학[년기]에\s*(?:들|이수|수강)', text):
            label = '%s학년%s 편성 전공' % (level[1], ' %s학기' % level[2] if level[2] else '')
            when = (label, _placed_in(kg, level[1], level[2]))
        else:
            when = _when(text, courses, entry)
        if not when:
            return None
        labels.append(when[0])
        tests.append(when[1])
    if kinds:
        labels.append(kinds[0][0])
        tests.append(lambda c: kinds[0][0] in str(c.get('이수구분') or ''))
    return ' · '.join(labels), lambda c: all(test(c) for test in tests)


def _placed_in(kg, year, term):
    """그 학년·학기에 편성된 전공 과목인지 보는 함수."""

    def flat(text):
        return re.sub(r'\s+', '', str(text or ''))

    majors = {}
    for node in kg.courses.values():
        if str(node['attrs'].get('classification') or '').startswith('전공'):
            majors[node['attrs'].get('code')] = majors[flat(node['name'])] = node

    def placed(row):
        node = majors.get(row.get('학수번호')) or majors.get(flat(row.get('과목명')))
        return (
            bool(node) and str(node['attrs'].get('year') or '') == year and (not term or bool(opens(node, int(term))))
        )

    return placed
