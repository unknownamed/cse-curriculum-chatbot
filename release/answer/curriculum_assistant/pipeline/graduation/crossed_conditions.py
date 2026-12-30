"""두 조건이 겹친 본인 질문의 값: 학기×성적, 신청×취득, 교양 영역×과목 이름, 들은 과목×개설 학기, 학점을 못 얻은 과목을 뺀 인정 학점.

값표에는 한 조건씩만 있어 모델이 두 칸을 눈으로 맞춰야 하므로, 성적표와 편성표에서 함께 센 칸을 만들어 준다.
transcript_context가 값표를 만든 뒤 extra로 칸을 더하고, trim으로 그 질문의 답과 헷갈리는 칸을 뺀다.
carried는 '그거랑 졸논 들으면 끝?'처럼 가리킨 과목이 가정에서 빠졌을 때 계산하기 전에 넣는다."""

import re

from . import judging, requirement_values, question_focus, course_lists
from ..understanding import follow_up

# ── 과목 한 줄 읽기 ──


def _grade(c):
    return (c.get('성적') or '').strip()


def _passed(c):
    return _grade(c).upper() in judging.PASS_GRADES


def _flat(text):
    """이름을 견줄 때 쓰는 꼴(띄어쓰기와 가운뎃점을 뺀 것)."""
    return re.sub(r'[\s·]+', '', str(text or ''))


def _with_credits(c):
    """'자료구조 3학점'."""
    return '%s %s학점' % (c.get('과목명'), judging._num(c.get('학점') or 0))


def _summary(cs):
    """'2과목 6학점'."""
    return '%d과목 %s학점' % (len(cs), requirement_values._credits(cs))


def _summary_with_names(cs):
    return '%d과목 %s학점: %s' % (len(cs), requirement_values._credits(cs), ', '.join(map(_with_credits, cs)))


def _term_said(q, read, courses, admission_year):
    """질문(없으면 질문 풀이)이 말한 때 → (그 때를 부르는 말, 과목이 그 때의 것인지 보는 함수). 말하지 않았으면 None."""
    from .course_filters import _when as when

    for text in (q, read):
        try:
            got = when(text, courses, admission_year)
        except Exception:
            got = None
        if got:
            return got
    return None


# ── 교양 영역마다 이수한 과목: '제 교양 학점을 영역별로 정리해 줘' ──

_BY_AREA = re.compile(r'영역\s*(?:별|마다|대로)|(?:어느|무슨|어떤)\s*영역[^?]{0,10}(?:들었|이수했|몇)')
_NOT_BY_AREA = re.compile(
    r'기준|몇\s*학점\s*(?:들어야|필요)|필요한|남은|부족|모자|안\s*(?:들|채)|빠진|다\s*(?:들었|채웠|채운|끝)|충족'
)
_LIBERAL_KINDS = (('기초교양', r'기초|기교'), ('균형교양', r'균형|균교'), ('확대교양', r'확대'))


def _area(c):
    """성적표의 이수구분 '균형교양-인문예술' → ('균형교양', '인문예술'). 영역이 적혀 있지 않으면 None."""
    m = re.match(r'\s*((?:기초|균형|확대)교양)\s*[-(:·/ ]\s*(.+?)\)?\s*$', str(c.get('이수구분') or ''))
    return (m[1], m[2]) if m else None


def by_area(kg, q, read, courses):
    """교양 영역마다 이수한 과목의 이름과 학점. 이수한 것이 없는 기초·균형교양 영역도 0학점으로 적는다."""
    if not _BY_AREA.search(q) or _NOT_BY_AREA.search(q):
        return {}
    text = q if re.search(r'교양|균교|기교|균형|기초|확대', q) else read
    said = [kind for kind, words in _LIBERAL_KINDS if re.search(words, text)]
    if not said and not re.search(r'교양', text):
        return {}
    took = [
        (c, _area(c))
        for c in requirement_values.counted(courses)
        if _passed(c) and '교양' in str(c.get('이수구분') or '')
    ]
    if not took or any(area is None for _c, area in took):
        return {}
    kinds = said or [kind for kind, _words in _LIBERAL_KINDS]
    listed = _areas_listed(kg, kinds)
    out = {}
    for kind in kinds:
        mine = [(c, area) for c, (k, area) in took if k == kind]
        rows = _area_rows(kind, listed.get(kind, {}), mine)
        if rows:
            total = requirement_values._credits([c for c, _area_name in mine])
            out['%s(모두 %d과목 %s학점)' % (kind, len(mine), total)] = rows
    return {'영역별 이수한 과목과 학점': out} if out else {}


def _areas_listed(kg, kinds):
    """편성표에 있는 교양 영역들 → {구분: {견주는 이름: 적힌 이름}}."""
    out = {}
    for node in kg.courses.values():
        facts = {x.get('label'): x.get('value') for x in node.get('facts') or []}
        if facts.get('구분') in kinds and facts.get('영역'):
            out.setdefault(facts['구분'], {}).setdefault(_flat(facts['영역']), facts['영역'])
    return out


def _area_rows(kind, listed, mine):
    """한 구분의 영역마다 한 줄. 편성표의 영역이 먼저, 편성표에 없는 영역 이름은 성적표에 적힌 대로 뒤에."""
    by_name = {}
    for c, area in mine:
        by_name.setdefault(_flat(area), []).append(c)
    rows = {}
    for name, shown in listed.items():
        if name in by_name or kind != '확대교양':
            cs = by_name.pop(name, [])
            rows[shown] = _summary_with_names(cs) if cs else '이수한 과목 없음(0학점)'
    for cs in by_name.values():
        rows[_area(cs[0])[1]] = _summary_with_names(cs)
    return rows


# ── 그 학기의 그 성적: '그 학기에 F 받은 건 다시 들었어요?' ──

_LETTER = re.compile(r'(?<![A-Za-z])(NP|[A-D][+0]|[FWU])(?![A-Za-z0-9+])')


def term_grade(q, read, courses, admission_year):
    """말한 학기에 말한 성적을 받은 과목들과, 뒤에 다시 들은 기록이 있는지."""
    letters = list(dict.fromkeys(_LETTER.findall(q)))
    if (
        not letters
        or re.search(r'이상|이하|미만|초과|보다|밑|넘', q)
        or not re.search(r'학기|학년|때|작년|올해|방학|계절', q)
    ):
        return {}
    term = _term_said(q, read, courses, admission_year)
    here = [c for c in courses if term[1](c)] if term else []
    if not here:
        return {}
    out = {}
    for letter in letters:
        rows = {_with_credits(c): _taken_again(c, courses) for c in here if _grade(c).upper() == letter}
        out['%s에 %s를 받은 과목' % (term[0], letter)] = rows or '없음'
    return out


def _taken_again(c, courses):
    """이 과목을 뒤에 다시 들은 기록(학수번호나 이름이 같은 뒤 학기의 줄)."""
    later = [
        x
        for x in courses
        if x is not c
        and _order(x) > _order(c)
        and (
            x.get('학수번호')
            and x.get('학수번호') == c.get('학수번호')
            or _flat(x.get('과목명')) == _flat(c.get('과목명'))
        )
    ]
    if not later:
        return '뒤에 다시 들은 기록 없음'
    return '뒤에 다시 들은 기록: ' + ', '.join(
        '%s학기 %s' % (question_focus._term(x), x.get('성적') or '지금 듣는 중') for x in later
    )


def _order(c):
    """들은 때의 앞뒤를 견주는 값."""
    year = int(c['년도']) if str(c.get('년도') or '').isdigit() else 0
    return year, course_lists._TERM.get(str(c.get('학기')), 9)


# ── 신청한 학점과 딴 학점: '2학년 2학기에 신청한 학점이랑 딴 학점' ──

_GOT = r'(?:딴|땄|따낸|취득한|취득|얻은|이수한|인정(?:된|받은)?|받은)'
_BOTH_CREDITS = re.compile(
    r'신청\S*[^?]{0,16}?%s\s*학점|%s\s*학점[^?]{0,16}?신청|신청\S*[^?]{0,16}?학점[^?]{0,6}?(?:땄|딴|따낸|취득했|취득한|이수했|얻었|인정)'
    % (_GOT, _GOT)
)


def applied(q, read, courses, admission_year):
    """신청한 학점(성적표에 있는 과목 전부)과 딴 학점. 말한 학기가 있으면 그 학기만, 없으면 지금까지 모두."""
    if not _BOTH_CREDITS.search(q):
        return {}
    term = None
    if re.search(r'학기|학년|작년|올해|방학|계절', q):
        term = _term_said(q, read, courses, admission_year)
        if not term:
            return {}
    cs = [c for c in courses if not term or term[1](c)]
    if not cs:
        return {}
    row = {
        '신청한 학점(성적표에 적힌 과목 모두)': _summary(cs),
        '딴(취득한) 학점': _summary([c for c in cs if _passed(c)]),
    }
    lost = [c for c in cs if _grade(c) and not _passed(c)]
    if lost:
        row['학점을 얻지 못한 과목'] = ', '.join('%s(%s)' % (_with_credits(c), c['성적']) for c in lost)
    taking = [c for c in cs if not _grade(c)]
    if taking:
        row['지금 듣는 중이라 성적이 아직 없는 과목'] = ', '.join(map(_with_credits, taking))
    return {'신청한 학점과 딴 학점(%s)' % (term[0] if term else '지금까지 모두'): row}


# ── 들은 과목의 개설 학기: '내가 들은 교양 중에 한 학기에만 열리는 거 있어?' ──

_OPEN = re.compile(r'열리|열려|열린|개설|개강|편성')
_TOOK = re.compile(r'(?:들은|들었|이수한|이수했|수강한|수강했)')
_FIT = re.compile(
    r'(?:개설|열리는|편성)\S*\s*(?:학기)?\S*\s*(?:에\s*)?(?:맞|안\s*맞|다른|틀리|어긋)|(?:맞|다른|엉뚱한)\S{0,3}\s*학기'
)
_ONE_TERM = re.compile(
    r'한\s*학기(?:에)?만|(?:1|2)\s*학기(?:에)?만|1\s*,\s*2\s*학기\s*말고|(?:둘\s*다|양쪽|두\s*학기)\S{0,3}\s*(?:말고|아니|안)|언제|몇\s*학기|개설\s*학기'
)
_NOT_TAKEN = re.compile(r'안\s*들은|못\s*들은|않은|남은|빠진|앞으로|다음\s*학기|들어야|들을')
# 물은 구분과 그 구분을 부르는 말. 작은 구분부터 본다
_KINDS = (
    ('전공필수', r'전필|전공\s*필수'),
    ('전공선택', r'전선|전공\s*선택'),
    ('기초교양', r'기교|기초\s*교양'),
    ('균형교양', r'균교|균형\s*교양'),
    ('확대교양', r'확대\s*교양'),
    ('교양', r'교양'),
    ('전공', r'전공'),
)


def opened(kg, q, read, before, courses):
    """이수한 과목을 편성표의 개설 학기로 나누고, 개설 학기와 다른 학기에 들은 과목을 따로 적는다."""
    if (
        not _OPEN.search(q)
        or not _TOOK.search(q)
        or _NOT_TAKEN.search(q)
        or not (_ONE_TERM.search(q) or _FIT.search(q))
    ):
        return {}
    text = next((t for t in (q, before, read) if re.search(r'교양|전공|전필|전선', t)), '')
    kind = next((k for k, words in _KINDS if re.search(words, text)), '')
    cs = [c for c in requirement_values.counted(courses) if _passed(c) and kind in str(c.get('이수구분') or '')]
    if not cs:
        return {}
    by_code = {n['attrs'].get('code'): n for n in kg.courses.values()}
    by_name = {_flat(n['name']): n for n in kg.courses.values()}
    groups, wrong = {}, []
    for c in cs:
        node = by_code.get(c.get('학수번호')) or by_name.get(_flat(c.get('과목명')))
        term = str(node['attrs'].get('term') or '') if node else None
        groups.setdefault(_opening(term), []).append(c.get('과목명'))
        if term in ('1', '2') and str(c.get('학기')) in ('1', '2') and str(c.get('학기')) != term:
            wrong.append('%s(편성표 %s학기, 들은 학기 %s)' % (c.get('과목명'), term, question_focus._term(c)))
    in_order = sorted(groups.items(), key=lambda x: '모두' in x[0])  # 두 학기 모두 열리는 과목은 뒤에
    row = {k: ('%d과목: ' % len(names)) + ', '.join(names) for k, names in in_order}
    row['편성표의 개설 학기와 다른 학기에 들은 과목'] = ', '.join(wrong) or '없음'
    return {'이수한 %s과목의 개설 학기(편성표)' % (kind + ' ' if kind else ''): row}


def _opening(term):
    """편성표의 학기 칸('1', '1,2' …)을 말로. None은 편성표에 없는 과목."""
    if term is None:
        return '편성표에 없는 과목'
    if term in ('1,2', '1, 2'):
        return '1학기와 2학기 모두 열림'
    if term in ('1', '2'):
        return '%s학기에만 열림' % term
    return '개설 학기 %s' % (term or '적혀 있지 않음')


# ── 학점을 못 얻은 과목 빼기: '그거(F·W 과목) 다 빼면 인정 학점 몇이야' ──

_OUT = re.compile(r'빼|뺀|제외|제하|없는\s*셈')
_IN = re.compile(r'들으면|이수하면|더하|추가|통과|다시\s*들')


def not_in(kg, q, sel, result, courses):
    """말한 과목이 모두 학점을 얻지 못한 것이면, 인정 학점에 처음부터 없으므로 빼도 그대로라는 것."""
    if not _OUT.search(q) or _IN.search(q):
        return {}
    names = _courses_meant(kg, sel)
    records = {name: [c for c in courses if _flat(c.get('과목명')) == _flat(name)] for name in names}
    if not names or not all(records.values()):
        return {}
    found = [c for cs in records.values() for c in cs]
    if any(_passed(c) or not _grade(c) for c in found):
        return {}
    total = next((r for r in result.get('요건별') or [] if r['요건'] == '졸업학점'), None)
    if not total:
        return {}
    credits = total.get('학생')
    if not isinstance(credits, (int, float)):
        credits = re.findall(r'\d+(?:\.\d+)?', str(credits))[0]
    return {
        '빼고 난 인정 학점': '%s 그대로 — %s은 학점을 얻지 못해(성적 %s) 지금 인정 학점에 처음부터 들어 있지 않으므로 또 빼지 않음'
        % (
            re.sub(r'\s*\(.*$', '', '%s학점' % judging._num(credits)),
            ', '.join(names),
            '·'.join(dict.fromkeys(c['성적'] for c in found)),
        )
    }


def _courses_meant(kg, sel):
    """고르기가 가정에 넣은 과목 이름들. 없으면 고르기가 이은 과목들."""
    names = []
    for x in sel.get('물은 것') or []:
        if isinstance(x, dict):
            for k in ('더할 과목', '뺄 과목'):
                names += [str(n) for n in (x.get('가정') or {}).get(k) or []]
    return list(dict.fromkeys(names)) or [kg.courses[c]['name'] for c in sel.get('courses') or [] if c in kg.courses]


# ── 가리킨 과목을 가정에 잇기: '(데이타통신 안 들었네요) 그거랑 졸논 듣고 사회와문화 하나 들으면 끝?' ──

_THAT = re.compile(r'(?<![가-힣])(?:그거|그것|그건|그걸|이거|이건|걔|그\s*과목|그\s*두?\s*개|아까\s*그)')


def carried(kg, sel, q, before, courses):
    """질문 풀이에는 있는데 가정의 '더할 과목'에는 빠진, 앞 대화에서 말한 과목을 sel의 가정에 더한다(sel을 고침).
    풀이와 앞 대화에 온전한 이름이 나오고 아직 이수하지 않은 과목만, 셋까지."""
    if not _THAT.search(q) or _OUT.search(q) or not (_IN.search(q) or re.search(r'듣고|듣구|이수하고', q)):
        return
    asks = [x for x in sel.get('물은 것') or [] if isinstance(x, dict) and ((x.get('가정') or {}).get('더할 과목'))]
    if len(asks) != 1 or (asks[0]['가정'].get('뺄 과목')):
        return
    if not re.search(r'이수하면|들으면|이수할|통과하면|이수했을', str(sel.get('question_resolved') or '')):
        return
    supposed = asks[0]['가정']['더할 과목']
    read, had = _flat(sel.get('question_resolved')), {_flat(x) for x in supposed}
    new = [
        name
        for name in _names_in_both(kg, read, _flat(before))
        if not any(_flat(name) in x or x in _flat(name) for x in had)
        and not any(_passed(c) or not _grade(c) for c in courses if _flat(c.get('과목명')) == _flat(name))
        and not re.search(re.escape(_flat(name)) + r'(?:은|는)?(?:빼고|제외|말고|외에|이미)', read)
    ]
    if 0 < len(new) <= 3:
        asks[0]['가정']['더할 과목'] = new + list(supposed)
        sel['가정에 이은 과목'] = new


def _names_in_both(kg, read, before):
    """질문 풀이와 앞 대화에 모두 나온 과목명들. 긴 이름부터, 긴 이름에 든 짧은 이름은 뺀다."""
    names = [
        n['name']
        for n in kg.courses.values()
        if len(_flat(n['name'])) >= 4 and _flat(n['name']) in read and _flat(n['name']) in before
    ]
    out = []
    for name in sorted(names, key=len, reverse=True):
        if not any(_flat(name) in _flat(longer) for longer in out):
            out.append(name)
    return out


# ── 0학점 과목: '0학점짜리는 졸업학점에 영향 없죠?' ──


def zero(kg, q, courses):
    """0학점이어도 전공필수면 이수해야 요건이 채워진다는 것과, 이 학생이 그 과목들을 이수했는지."""
    if not re.search(r'(?<!\d)0\s*학점', q) or not re.search(r'졸업|요건|영향|상관|의미|안\s*들어도|필요', q):
        return {}
    must = [
        n['name']
        for n in kg.courses.values()
        if n['attrs'].get('classification') == '전공필수' and str(n['attrs'].get('credits')) in ('0', '0.0')
    ]
    if not must:
        return {}
    done = {_flat(c.get('과목명')) for c in courses if _passed(c)}
    states = ', '.join('%s %s' % (name, '이수함' if _flat(name) in done else '아직 이수하지 않음') for name in must)
    return {
        '0학점 과목': '학점 합계에는 0으로 들어가 졸업학점 수는 늘지 않음. 다만 0학점이어도 전공필수인 %s은 이수해야 전공필수 과목 요건이 채워짐(이수하지 않으면 졸업 요건 부족) | 이 학생: %s'
        % ('·'.join(must), states)
    }


# ── 성적표에 없는 학기: 성적표는 2학년까지인데 '3학년 1학기에 몇 학점 땄어?' ──

_DONE = re.compile(
    r'땄|딴|들었|들은|들었던|받았|받은|신청(?:했|한|해)|이수(?:했|한(?!\s*다면))|수강(?:했|한(?!\s*다면))|얻은|취득|성적|학점\s*(?:몇|얼마)|망(?:했|친)'
)
_AHEAD = re.compile(
    r'들을|들어야|들으면|들으려|들어도|예정|계획|앞으로|남은|남았|열리|열려|편성|개설|이수할|이수하면|수강할|신청할|추천|배분|권장|듣는\s*(?:걸|게|거|것)|듣게|친구|선배|후배|동기'
)
# '3학년 2학기 전선 중에 안 들은 거'의 학기는 들은 때가 아니라 편성된 때다
_LISTED_TERM = re.compile(r'안\s*(?:들|듣|이수|한)|(?:전공|전선|전필|교양|과목)\S*\s*(?:중|가운데|에서)')
_TERM_TAKEN = re.compile(r'(?:학기|[1-4]\s*-\s*[12])\s*(?:에|때|땐|엔|는|은|신청|성적|학점|평점)')


def absent(q, read, courses, admission_year):
    """물은 학기가 성적표의 마지막 정규 학기보다 뒤면, 성적표가 어디까지 있고 그 학기는 없다는 것."""
    if not _DONE.search(q) or _AHEAD.search(q) or _LISTED_TERM.search(q):
        return {}
    if re.search(r'학년', q) and not _TERM_TAKEN.search(q):
        return {}
    asked = _one_term(q, read)
    terms = _regular_terms(courses, admission_year)
    if not asked or not terms:
        return {}
    level, term = asked
    if (int(level) - 1) * 2 + int(term) <= len(terms):
        return {}
    return {
        '물은 학기가 성적표에 없음': '%s학년 %s학기에 들은 과목은 이 성적표에 없음 — 성적표의 정규 학기는 1학년 1학기(%d-%s)부터 %d학년 %s학기(%d-%s)까지임. 그 학기의 신청·취득 학점과 성적은 알 수 없음'
        % (level, term, *terms[0], (len(terms) + 1) // 2, terms[-1][1], *terms[-1])
    }


def _one_term(q, read):
    """질문이 말한 (학년, 학기). '그 학기'라고만 했으면 질문 풀이에서 찾는다. 하나가 아니면 None."""
    text = q if re.search(r'학년|20\d\d', q) else read if re.search(r'그\s*(?:학기|때|학년)', q) else ''
    text = re.sub(r'(?<![\d.\-])([1-4])\s*-\s*([12])(?![\d.\-]|\s*학년)', r'\1학년 \2학기', text)
    found = set(re.findall(r'([1-4])\s*학년\s*([12])\s*학기', text))
    if len(found) != 1 or len(set(re.findall(r'([1-4])\s*학년', text))) > 1:
        return None
    return next(iter(found))


def _regular_terms(courses, admission_year):
    """성적표의 정규 학기들 [(년도, 학기)]. 입학한 1학기부터 1·2학기가 번갈아 이어지지 않으면(휴학 등) 학년을 셀 수 없어 None."""
    terms = sorted(
        {
            (int(c['년도']), str(c.get('학기')))
            for c in courses
            if str(c.get('년도') or '').isdigit() and str(c.get('학기')) in ('1', '2')
        }
    )
    in_turn = ['1', '2'] * (len(terms) // 2) + ['1'] * (len(terms) % 2)
    if not admission_year or not terms or terms[0] != (int(admission_year), '1') or [t for _y, t in terms] != in_turn:
        return None
    return terms


# ── 값표에 더하고 빼기 ──


def extra(kg, user, sel, result, courses, before='', way=None, asked=None, answer=''):
    """→ (물은 항목에 더할 칸들, 이 질문을 어떻게 읽을지 적은 글 또는 None). user는 작성 입력, before는 앞 질문, answer는 앞 답."""
    q, read = str(user.get('질문') or ''), str(user.get('질문 풀이') or '')
    admission_year = (result.get('범위') or {}).get('입학연도')
    cells, reading = {}, None

    def add(found, text=None):
        nonlocal reading
        if found:
            cells.update(found)
            reading = text or reading

    if not any('영역마다 이수한 것' in k for k in way or {}):
        add(
            by_area(kg, q, read, courses),
            '%s — 이 학생이 이수한 과목을 영역마다 과목 이름과 학점으로 나누어 알려 달라는 것(듣지 않은 영역이 있으면 그것도)'
            % q.strip().rstrip('.'),
        )
    add(
        applied(q, read, courses, admission_year),
        '%s — 신청한 학점이 몇 학점이고 그 가운데 딴(취득한) 학점이 몇 학점인지 묻는다' % q.strip(),
    )
    add(term_grade(q, read, courses, admission_year))
    not_there = absent(q, read, courses, admission_year)
    if not_there:
        return not_there, '%s — 성적표에 없는 학기의 기록을 묻는다. 그 학기 기록이 없다고 답한다' % q.strip()
    add(
        opened(kg, q, read, before, courses),
        '%s — 이수한 과목마다 편성표의 개설 학기가 언제인지, 개설 학기와 맞게 들었는지에 관한 물음' % q.strip(),
    )
    add(
        not_in(kg, q, sel, result, courses),
        '%s — 학점을 얻지 못한 과목을 빼면 지금 인정되는 학점이 몇 학점인지 묻는다' % q.strip(),
    )
    if not (asked or {}).get('과목'):
        add(zero(kg, q, courses))
    add(*follow_up.cells(kg, q, read, str(before or ''), courses, admission_year, asked, answer))
    return cells, reading


# 더한 칸 → 그 칸이 답인 질문에서 답으로 잘못 옮겨질 수 있어 빼는 칸들
_REPLACED = {
    '물은 학기가 성적표에 없음': ('졸업 전체', '물은 학기', '요건', '과목', '성적'),
    '신청한 학점과 딴 학점': ('졸업 전체', '물은 학기'),
    '빼고 난 인정 학점': ('가정한 결과', '요건', '졸업 전체'),
}


def trim(cells, asked):
    """물은 항목(asked)에서, 더한 칸(cells)이 답인 질문에 필요 없는 칸을 뺀 것."""

    def without(names, starts=()):
        return {k: v for k, v in (asked or {}).items() if k not in names and not k.startswith(starts)}

    for cell in cells:
        for name, gone in _REPLACED.items():
            if cell.startswith(name):
                asked = without(gone)
        if '편성된 학년·학기' in cell:
            asked = without((), ('이수한 전공 과목 가운데',))
        if cell == '재수강하면 앞의 이수 기록' or '배분표(원문 16쪽)와 견줌' in cell:
            asked = without(('가정한 결과', '졸업 전체'), ('이수한 전공 과목 가운데',))
    return asked
