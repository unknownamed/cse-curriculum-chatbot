"""앞말을 가리키며 묻는 짧은 질문의 규칙: '그 학기에 열리는 전공 또 뭐 있어', '그런 과목 또 뭐 있어요', '아 네트워크 수업이요', '심화 쪽은 얼마나 한 셈이에요'.

read_…는 고르기 결과를 읽은 뒤 order.read_pointed가 부른다(sel을 제자리에서 고치고, 고쳤으면 True).
RULES는 작성 입력을 만든 뒤 order.write_pointed가 부른다. 인자와 돌려주는 값은 course_rules.py의 규칙과 같다.
"""

import re

from ..understanding import said_courses
from . import area_rules, course_rules, student_type_rules
from .shared import MUST, answer_with, area_key, bare, flat, number_text

# ── 고르기 뒤 ──────────────────────────────

_SCOPE_NOTICE = re.compile(
    r'단일전공\s*(?:학생의?\s*)?(?:졸업\s*)?(?:기준|요건)만|안내\s*범위에?\s*(?:해당하지|들지|포함되지|아니|밖)|안내하지\s*않|안내할\s*수\s*없'
)

_DUTY = re.compile(
    r'(?:들어|써|해|이수해|채워|따|내|봐)야|필수|몇\s*(?:학점|과목)|면제|안\s*(?:들어도|해도|써도|따도)|졸업\s*(?:되|돼|요건|학점)'
)


def read_same_student(r):
    """'(전자공학과인데 컴공 복수전공하면 몇 학점? → 범위 밖 안내) 졸업논문도 써야 돼요?' — 같은 학생의 요건을 이어 물은 것이므로 범위 밖 안내를 잇는다."""
    if (
        r.transcript
        or r.route not in ('LOOKUP', 'PERSONAL', 'CLARIFY', 'NO_EVIDENCE')
        or not r.previous
        or not r.answers
        or not _SCOPE_NOTICE.search(str(r.answers[-1]))
        or len(flat(r.q)) > 24
        or not _DUTY.search(r.q)
        or re.search(r'단일|컴공|컴퓨터\s*공학|신입|아니|말고|취소|포기|안\s*하면|친구|보통|표시|※|뜻', r.q)
    ):
        return None
    type_said = re.search(student_type_rules.type_words(r.kg), r.previous) and not re.search(
        student_type_rules.type_words(r.kg) + student_type_rules.NOT_TYPE, r.previous
    )
    if not type_said and not student_type_rules.other_student(r.previous):
        return None
    return (
        '%s — 바로 앞에서 말한, 단일전공이 아닌 학생의 요건을 이어 묻는다. 이 챗봇은 컴퓨터공학과 단일전공 기준만 안내한다'
        % r.q.strip()
    )


_WORD_TAIL = re.compile(
    r'\s*(?:쪽|관련|같은|그런)?\s*(?:된|한)?\s*(?:수업|과목|강의|거|것)?\s*(?:들|이요|요|이|은|는|을|를|도)?$'
)


def _named_partly(kg, mention):
    """부른 말('네트워크 수업')이 이름의 한 부분인 과목들. 전공이 있으면 전공만."""
    stem = _WORD_TAIL.sub('', str(mention or '').strip())
    if not re.fullmatch(r'[가-힣A-Za-z]{2,10}', stem) or stem in (
        '전공',
        '교양',
        '컴퓨터',
        '과목',
        '수업',
        '공학',
        '기초',
        '필수',
        '선택',
    ):
        return stem, []
    found = [c for c in kg.courses.values() if flat(stem).lower() in flat(c['name']).lower()]
    major = [c for c in found if str(c['attrs'].get('classification')).startswith('전공')]
    return stem, major or found


def read_partly_named(r):
    """'(아까 말한 수업은요? → 어떤 수업인지 알려 주세요) 아 네트워크 수업이요' — 이름의 한 부분으로 부른 과목이 몇 개 있으면 되묻거나 없다고 하지 않고 그 과목들로 답하게 한다."""
    if (
        r.transcript
        or len(flat(r.q)) > 20
        or r.sel.get('courses')
        or r.route not in ('CLARIFY', 'NO_EVIDENCE', 'LOOKUP')
    ):
        return None
    missing = [x.get('언급') for x in r.sel.get('unresolved_mentions') or [] if isinstance(x, dict)]
    if len(missing) != 1 or not re.search(r'수업|과목|강의', r.q + str(missing[0])):
        return None
    stem, courses = _named_partly(r.kg, missing[0])
    reply = re.compile(
        r'(?:아|음|어|네|그|저)*%s(?:쪽|관련|관련된)?(?:수업|과목|강의)(?:이요|요|이야|야|이에요|예요|입니다|말이에요|말이야|말하는거\S{0,4})?[.!?~]*'
        % re.escape(flat(stem))
    )
    if not 1 <= len(courses) <= 6 or not reply.fullmatch(flat(r.q)):
        return None
    r.sel['이름의 한 부분으로 부른 과목'] = {'말': stem, '과목': [c['name'] for c in courses]}
    if r.route != 'LOOKUP':
        r.sel['route_from'], r.sel['route'] = r.route, 'LOOKUP'
    return True


# ── 작성 입력을 만든 뒤 ──────────────────────────────


def partly_named(kg, user, sel, said, judged):
    """이름의 한 부분으로 부른 과목들이 무엇인지, 언제 열리는지를 답에 넣는다."""
    found = sel.get('이름의 한 부분으로 부른 과목')
    if not found:
        return user
    courses = [course_rules.by_name(kg)[n] for n in found['과목']]
    user = {k: v for k, v in user.items() if k != '자료에서 찾지 못한 이름'}
    listed = ['%s, %s' % (course_rules.course_text(c), course_rules.kind_of(c)) for c in courses]
    if len(courses) == 1:
        before = said[-2].strip() if len(said) > 1 else ''
        return answer_with(
            user,
            "'%s'라고 부른 과목의 학년·학기, 학점, 이수구분" % found['말'],
            listed[0],
            "'%s'라고 부른 과목은 %s이다. 그 과목으로 앞 질문(%s)에 답한다" % (found['말'], courses[0]['name'], before),
        )
    return answer_with(
        user,
        "이름에 '%s'가 들어 있는 과목" % found['말'],
        '%d과목 — %s' % (len(courses), ', '.join(listed)),
        "'%s'라고 부른 과목이 어느 것인지 알려 주고, 어느 과목이 궁금한지 묻는다" % found['말'],
    )


_SAME_TERM = re.compile(r'(?:그|같은|이)\s*학기|그\s*때')


def same_term(kg, user, sel, said, judged):
    """'(딥러닝은 4학년 2학기) 그 학기에 열리는 전공 또 뭐 있어' — 앞에서 말한 과목과 같은 학년·학기의 전공을 답에 넣는다."""
    q = said[-1]
    if (
        judged
        or len(said) < 2
        or not _SAME_TERM.search(q)
        or not re.search(r'전공|전필|전선|과목|수업', q)
        or not re.search(r'뭐|무엇|뭔|어떤|있|목록|알려', q)
        or re.search(r'교양|균교|기교|[1-4]\s*학년|[12]\s*학기|학점|추천', q)
        or course_rules.courses_named_or_short(kg, q)
    ):
        return user
    course = None
    for text in reversed(said[:-1][-3:]):
        if re.search(r'[1-4]\s*학년|[12]\s*학기', text):  # 과목이 아니라 학기를 직접 말한 대화는 고르기가 읽는다
            return user
        named = course_rules.courses_named_or_short(kg, text)
        if named:
            course = named[0] if len(named) == 1 else None
            break
    if not course:  # '딥러닝 과목'처럼 부른 말은 답에 나온 이름으로
        names = list(dict.fromkeys(sel.get('가까운 답의 과목') or []))
        course = course_rules.by_name(kg).get(names[0]) if len(names) == 1 else None
    if not course or not str(course['attrs'].get('classification')).startswith('전공'):
        return user
    years, terms = course_rules.years_of(course), course_rules.terms_of(course)
    if len(years) != 1 or len(terms) != 1:
        return user
    (grade,), (term,) = years, terms
    kind = (
        '전공필수' if re.search(r'전필|전공\s*필수', q) else '전공선택' if re.search(r'전선|전공\s*선택', q) else '전공'
    )
    there = [
        c
        for c in course_rules.majors(kg)
        if c is not course
        and grade in course_rules.years_of(c)
        and term in course_rules.terms_of(c)
        and course_rules.kind_of(c).startswith(kind)
    ]
    own = [c for c in there if len(course_rules.years_of(c)) == 1]
    several = [c for c in there if c not in own]
    return answer_with(
        user,
        '%s학년 %s학기에 편성된 %s(%s 말고)' % (grade, term, kind, course['name']),
        (
            '%d과목 — %s'
            % (
                len(own),
                ', '.join(
                    '%s(%s, %s학점)' % (c['name'], course_rules.kind_of(c), number_text(course_rules.credits_of(c)))
                    for c in own
                ),
            )
            if own
            else '없음'
        ),
        '앞에서 말한 %s과 같은 %s학년 %s학기에 열리는 %s이 무엇인지 묻는다' % (course['name'], grade, term, kind),
        여러_학년에_편성되어_그_학기에도_열리는_것=', '.join(c['name'] for c in several) or None,
    )


def _recommended(kg):
    return (
        [kg.courses[t] if t in kg.courses else kg.nodes[t] for t in kg.targets('CS.RECOMMENDED', '포함')]
        if 'CS.RECOMMENDED' in kg.nodes
        else []
    )


def recommended_course(kg, user, sel, said, judged):
    """'컴퓨터개론 꼭 들어야 하나요? > 그런 과목 또 뭐 있어요?' — 필수가 아니고 학과가 권장하는 교양이라는 것과, 권장 과목의 나머지를 답에 넣는다."""
    q = said[-1]
    group = _recommended(kg)
    names = [c['name'] for c in group]
    if not group or judged:
        return user

    def asked_in(text):
        named = [c['name'] for c in course_rules.courses_named_or_short(kg, text)]
        return (
            named[0] if len(named) == 1 and named[0] in names and MUST.search(text) and len(flat(text)) <= 30 else None
        )

    course = asked_in(q)
    if course and not re.search(r'언제|몇|어디|재수강|면제|편입|전과|친구|학번', q):
        return answer_with(
            user,
            '%s을 꼭 들어야 하는지' % course,
            '아니요 — 졸업에 꼭 필요한 과목이 아니고, 학과가 권장하는 교양 과목임',
            '%s이 필수인지 묻는다' % course,
            들으면='균형교양 학점으로 셈',
        )
    before = asked_in(said[-2]) if len(said) > 1 else None
    if (
        before
        and re.search(r'(?:그런|이런|비슷한|그\s*같은)\s*(?:과목|거|것|건|게)', q)
        and re.search(r'또|더|다른|뭐|있', q)
        and len(flat(q)) <= 20
    ):
        return answer_with(
            user,
            '%s처럼 학과가 권장하는 교양 과목' % before,
            '나머지 %d과목 — %s' % (len(names) - 1, ', '.join(n for n in names if n != before)),
            '%s처럼 필수는 아니지만 학과가 권장하는 과목이 더 있는지 묻는다' % before,
        )
    return user


def advanced_share(kg, user, sel, said, judged):
    """'(전선은 48학점 들었어요) 그럼 심화 쪽은 얼마나 한 셈이에요' — 말한 전공선택 학점에서 최소전공 몫 24학점을 뺀 심화전공 학점을 답에 넣는다."""
    q = said[-1]
    if (
        judged
        or not re.search(r'심화', q)
        or not re.search(r'얼마|몇|한\s*셈|채운|찬|찼|남|모자|부족', q)
        or re.search(r'최소|기준|원래|뭐|과목|필수', q)
        or not {'R.MAJOR.MIN_ELECT', 'R.MAJOR.ADV'} & set(kg.nodes)
    ):
        return user
    rows = [x for x in sel.get('credit_comparison') or [] if x.get('요건') == '전공선택' and x.get('학생이 말한 학점')]
    if len(rows) != 1:
        return user
    whole = float(str(rows[0]['기준 학점']))
    need = float(kg.nodes['R.MAJOR.ADV']['attrs']['value'])
    said_credits, least = float(str(rows[0]['학생이 말한 학점'])), whole - need
    got = max(0, said_credits - least)
    gap = max(0, need - got)
    return answer_with(
        user,
        '말씀하신 전공선택 %s학점 가운데 심화전공으로 세는 학점' % number_text(said_credits),
        '%s학점 — 최소전공 몫 %s학점을 먼저 채우고 남은 학점(%s - %s). 심화전공 기준 %s학점에서 %s'
        % (
            number_text(got),
            number_text(least),
            number_text(said_credits),
            number_text(least),
            number_text(need),
            '%s학점 모자람' % number_text(gap) if gap else '모두 채움',
        ),
        '말씀하신 전공선택 학점으로 심화전공을 얼마나 채웠는지 묻는다',
        자료에_없는_것='어느 과목이 최소전공이고 어느 과목이 심화전공인지',
    )


_COUNT = {'하나': 1, '한': 1, '둘': 2, '두': 2, '1': 1, '2': 2}


def practice_total(kg, user, sel, said, judged):
    """'(현장실습 이야기) 학기 중 하나랑 방학 8주 하나 하면 전선 몇 학점?' — 말한 때와 주 수에 맞는 현장실습의 학점을 더해 답에 넣는다."""
    q = said[-1]
    if (
        not re.search(r'실습', ' '.join(said[-4:]))
        or not re.search(r'몇\s*학점|얼마|총|합', q)
        or course_rules.courses_named_or_short(kg, q)
    ):
        return user
    courses = [c for c in course_rules.majors(kg) if re.match(r'현장실습\d', c['name'])]
    picked = []
    for m in re.finditer(
        r'(학기\s*중|방학|계절\s*학기|여름|겨울)\S{0,2}\s*(?:에\s*)?(?:하는\s*)?(?:(\d+)\s*주\S{0,2}\s*(?:짜리\s*)?)?(하나|한\s*(?:번|개)|둘|두\s*(?:번|개)|[12]\s*(?:번|개))?',
        q,
    ):
        during = m[1].startswith('학기')
        match = [
            c
            for c in courses
            if bool({'1', '2'} & set(course_rules.terms_of(c))) == during
            and (not m[2] or float(course_rules.practice_value(kg, c['attrs'])) == float(m[2]))
        ]
        if len(match) != 1:
            return user
        picked.append((match[0], _COUNT[re.sub(r'\s*(?:번|개)$', '', m[3])] if m[3] else 1))
    if not picked or len({c['name'] for c, _n in picked}) != len(picked):
        return user
    parts = [
        '%s %s주 %s학점%s'
        % (
            c['name'],
            number_text(course_rules.practice_value(kg, c['attrs'])),
            number_text(course_rules.credits_of(c)),
            ' × %d번' % n if n > 1 else '',
        )
        for c, n in picked
    ]
    return answer_with(
        user,
        '말씀하신 현장실습을 모두 했을 때의 전공선택 학점',
        '%s학점 — %s' % (number_text(sum(course_rules.credits_of(c) * n for c, n in picked)), ' + '.join(parts)),
        '말씀하신 때와 주 수의 현장실습을 하면 전공선택이 몇 학점 채워지는지 묻는다',
        같은_학점의_다른_과목='표준현장실습도 주 수와 학점이 같음',
    )


def credits_in_area_left(kg, user, sel, said, judged):
    """'(균교로 … 들었어요 → 사회와문화가 빔) 비는 영역 쪽에 1학기든 2학기든 다 열리는 2학점짜리 있어요?' — 말한 과목으로 비는 영역에서 그 학점의 과목을 고른다."""
    q = said[-1]
    m = re.search(r'([1-3])\s*학점\s*(?:짜리|인|과목|으로)', q)
    if (
        judged
        or not m
        or not re.search(r'(?:비는|빈|빠진|모자란|남은|안\s*채운|못\s*채운)\s*영역|그\s*영역', q)
        or not re.search(r'있|뭐|어떤|알려|추천', q)
    ):
        return user
    got = said_courses.told(kg, said)
    if not got or not got[0]:
        return user
    by_name = course_rules.by_name(kg)
    areas = {}
    for c in kg.courses.values():
        if '균형' in str(c['attrs'].get('classification')) and c['attrs'].get('area'):
            areas.setdefault(area_key(re.sub(r'^\d+\.?', '', str(c['attrs']['area']))), []).append(c)
    had = {area_key(re.sub(r'^\d+\.?', '', str(by_name[n]['attrs'].get('area')))) for n in got[0] if n in by_name}
    empty = [a for a in areas if a not in had]
    if len(empty) != 1:
        return user
    both = re.search(r'1\s*학기\s*(?:든|이든|나|랑|하고|,|·)\s*2\s*학기|두\s*학기\s*(?:다|모두)|아무\s*학기|언제든', q)
    one = None if both else re.search(r'([12])\s*학기', q)
    courses = [
        c
        for c in areas[empty[0]]
        if number_text(course_rules.credits_of(c)) == m[1]
        and (not both or {'1', '2'} <= set(course_rules.terms_of(c)))
        and (not one or one[1] in course_rules.terms_of(c))
    ]
    name = re.sub(r'^\d+\.?', '', str(areas[empty[0]][0]['attrs']['area']))
    when = ', 1학기와 2학기에 모두 열림' if both else ', %s학기에 열림' % one[1] if one else ''
    return area_rules.list_row(
        kg,
        user,
        '말씀하신 과목으로 아직 비는 영역(%s)의 %s학점 과목%s' % (name, m[1], when),
        courses,
        '비는 영역에서 조건에 맞는 과목이 있는지 묻는다',
    )


# order.py가 이 차례로 부른다
RULES = (
    partly_named,
    same_term,
    recommended_course,
    advanced_share,
    practice_total,
    credits_in_area_left,
)
