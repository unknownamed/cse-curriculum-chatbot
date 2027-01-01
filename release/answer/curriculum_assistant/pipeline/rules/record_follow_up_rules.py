"""성적표를 넣은 대화에서 앞 질문·앞 답에 기대어 묻는 말의 규칙: 가정한 과목을 이어 더하기, 한 학기에 다 들을 수 있는지, 앞에서 말한 영역의 과목.

order.py의 RECORD_RULES가 차례로 부른다. 인자와 돌려주는 값은 transcript_rules.py와 같다 — 맞으면 프로그램이 셈한 값을 '계산'에 넣은
작성 입력을, 맞지 않으면 받은 그대로를 돌려준다.
"""

import re

from ..graduation.course_status import credit_cap
from ..graduation import question_focus, term_plan
from . import area_rules, course_rules
from .shared import (
    about_own_record,
    answer_with,
    area_key,
    flat,
    is_judged,
    letter_grade,
    number_text,
    requirement_rows,
)
from .transcript_rules import (
    FAILED_GRADES,
    in_progress,
    judge_changed,
    lacking,
    missing_required,
    passed_names,
    was_judged,
)

# ── 앞에서 가정한 과목을 이어 더하기 ──────────────────────────────

_SUPPOSES = re.compile(
    r'들으면|듣고\s*나면|듣는다\s*(?:고|치|면)|들었다\s*(?:고|치|면)|들은\s*걸로|(?<![가-힣])치면|추가하면|더하면|넣으면|이수하면|따면|까지\s*(?:하|쓰|내|끝내)?면|통과하면|붙으면|들을\s*(?:건데|거|예정)|빠져\s*있'
)

_COUNTS_TAKING = re.compile(
    r'(?:수강\s*중|듣는\s*중|듣고\s*있는|지금\s*듣는|이번\s*학기)\S{0,3}\s*(?:과목|거|것|건)?\S{0,2}\s*(?:도|까지|포함|넣|합치|다\s*(?:붙|통과|패스))'
)

_NOT_ON_TRANSCRIPT = re.compile(
    r'(?:성적표|기록|내역)\S{0,3}\s*(?:\S+\s*)?(?:빠져|빠졌|없|안\s*(?:나|들어|찍|뜨|떴|떠|보이))'
)


_NOTHING_LEFT = re.compile(
    r'(?:남는|남은|빠진|모자란|부족한|더\s*들을|더\s*할)\s*(?:거|것|게|건|과목|요건)?\s*(?:은|는|이|가|도)?\s*(?:진짜|이제|더|아예|하나도)?\s*없|이제\s*된\s*(?:거|건)|다\s*(?:끝|된\s*(?:거|건)|채[우운워]|찬)|끝(?:이|난|인)|졸업\s*(?:되|돼|가능|하는\s*거|할\s*수)'
)


def _asks_nothing_left(kg, text):
    """과목을 말하지 않고 이제 남은 것이 없는지만 짧게 묻는가."""
    return (
        bool(_NOTHING_LEFT.search(text)) and len(flat(text)) <= 30 and not course_rules.courses_named_or_short(kg, text)
    )


def _supposed_so_far(kg, said, judged):
    """이번 질문까지 이어진 '~까지 들으면'에서 — (더한다고 한 과목들, 지금 듣는 과목도 넣었는가, 가정이 시작되기 바로 앞 질문의 자리)."""
    passed, courses, passing, first = passed_names(judged), {}, False, len(said) - 1
    for i in range(len(said) - 1, -1, -1):
        taking = _COUNTS_TAKING.search(said[i])
        named = course_rules.courses_named_or_short(kg, said[i]) if _SUPPOSES.search(said[i]) else []
        if i < len(said) - 1 and not taking and not named:
            if _asks_nothing_left(kg, said[i]):  # '(운체 들으면?) 그럼 졸업 가능? > 심층상담까지 하면?'
                continue
            break
        first, passing = i, passing or bool(taking)
        courses.update({c['name']: c for c in named if c['name'] not in passed})
    return list(courses.values()), passing, max(first - 1, 0)


_KIND_ROWS = (
    ('전공필수', r'전공\s*필수|전필', '전공필수 학점'),
    ('전공선택', r'전공\s*선택|전선', '전공선택 학점'),
    ('전공', r'전공', '전공 학점'),
    ('교양', r'(?<!기초)(?<!균형)(?<!확대)교양', '교양 학점'),
    ('총 인정', r'총\s*(?:취득|인정|이수)?\s*학점|전체\s*학점|졸업\s*학점|총\s*몇', '졸업학점'),
)


def _kind_asked(texts):
    """가까운 질문부터 보아 처음 나오는 구분 — (이름, 요건 줄). 한 질문에 둘 이상이면 None."""
    for text in reversed(texts):
        found = []
        for name, pattern, row in _KIND_ROWS:
            if re.search(pattern, text):
                found.append((name, row))
                text = re.sub(pattern, ' ', text)
        if found:
            return found[0] if len(found) == 1 else None
    return None


def _credits(row):
    return str(row.get('학생')).replace('학점', '')


def added_so_far(kg, user, sel, said, judged):
    """'(나 전공 얼마나 했어 > 수강중인 것도 넣어줘) 거기에 사물인터넷까지 들으면?'·'영상처리도 들었는데 성적표엔 빠져 있네 그것도 치면?' — 앞의 가정까지 이어 더한 학점을, 더하기 전 값과 함께 답에 넣는다."""
    q = said[-1]
    named = course_rules.courses_named_or_short(kg, q)
    if (
        not is_judged(judged)
        or not named
        or not _SUPPOSES.search(q)
        or re.search(r'남|모자|부족|졸업|끝|언제|빼|빠지면', q)
    ):
        return user
    taking = {str(c.get('과목명')) for c in in_progress(judged)}
    if any(c['name'] in taking for c in named):  # 지금 듣는 과목을 통과했을 때는 transcript_rules.after_pass가 본다
        return user
    courses, passing, start = _supposed_so_far(kg, said, judged)
    kind = _kind_asked(said[start:])
    now = [c for c in courses if c in named]
    missing = _NOT_ON_TRANSCRIPT.search(q)
    if not kind or not now or len(courses) > 6 or not (passing or missing or kind[0] == '총 인정'):
        return user
    change = (lambda c: 'P') if passing else None
    earlier = [c for c in courses if c not in now]
    with_now = judge_changed(kg, judged, courses, change)
    without_now = judge_changed(kg, judged, earlier, change)
    if not was_judged(with_now) or not was_judged(without_now):
        return user
    then, before = requirement_rows(with_now).get(kind[1]), requirement_rows(without_now).get(kind[1])
    record = requirement_rows(judged[0]).get(kind[1])
    if not then or not before or not record:
        return user
    if missing and _credits(record) != _credits(then):
        sel['성적표만 센 학점'] = (kind[0], _credits(record))
    names = ', '.join(c['name'] for c in now)
    counted = ['성적표에서 이미 딴 것']
    if passing:
        counted.append('지금 듣는 과목(모두 통과한다고 볼 때)')
    if earlier:
        counted.append('앞에서 말한 ' + ', '.join(c['name'] for c in earlier))
    short = '기준 %s, %s' % (
        then.get('기준'),
        '%s학점 부족' % number_text(then['부족']) if then.get('부족') else '충족',
    )
    return answer_with(
        user,
        '%s까지 넣은 %s 학점' % (names, kind[0]),
        '%s학점(%s) — %s에 %s을 더한 값. %s을 넣기 전에는 %s학점, 성적표에서 이미 딴 것만 세면 %s학점'
        % (_credits(then), short, ' + '.join(counted), names, names, _credits(before), _credits(record)),
        '앞에서 말한 것까지 이어서 넣은 %s 학점을 묻는다. 더한 값과 넣기 전 값을 모두 쓴다' % kind[0],
        성적표에_없는_과목='%s은 성적표에 없어 말씀하신 대로 넣은 것' % names if missing else None,
    )


def _required_by_tail(kg, text, judged):
    """'논문까지 쓰면' — 남은 전공필수 가운데 이름의 끝말('논문')로 부른 과목. 둘 이상이면 고르지 않는다."""
    words = [w for w in re.findall(r'[가-힣]{2,}', re.sub(r'까지|(?:도|만|을|를|은|는)(?![가-힣])', ' ', text))]
    found = [n for n in missing_required(judged) if any(n != w and n.endswith(w) for w in words)]
    return [course_rules.by_name(kg)[found[0]]] if len(found) == 1 else []


def all_done(kg, user, sel, said, judged):
    """'(운체까지 들으면 몇 학점? > 과기글도 들으면?) 그럼 진짜 남는 거 없는 거?' — 가정한 과목을 모두 더해 다시 판정하고, 그래도 남는 요건을 답에 넣는다."""
    q = said[-1]
    if not is_judged(judged) or len(said) < 2 or not _NOTHING_LEFT.search(q) or len(flat(q)) > 30:
        return user
    named = course_rules.courses_named_or_short(kg, q) or _required_by_tail(kg, q, judged)
    if named and not _SUPPOSES.search(q) or re.search(r'교양|전공|전필|전선|영역|학기|작년|친구', q):
        return user
    courses, passing, _start = _supposed_so_far(kg, said[:-1], judged)
    if not courses or len(courses) > 8:
        return user
    done = passed_names(judged)
    courses += [c for c in named if c not in courses and c['name'] not in done]
    then = judge_changed(kg, judged, courses, (lambda c: 'P') if passing else None)
    if not was_judged(then):
        return user
    lack, names = lacking(then), ', '.join(c['name'] for c in courses)
    if lack:
        text = '아직 남는 것이 있음 — %s' % '; '.join(lack)
    else:
        text = '말씀하신 과목을 모두 이수하면 확인한 요건은 모두 채움. 졸업이 확정된다는 뜻은 아님'
    return answer_with(
        user,
        '%s을 모두 이수했을 때 남는 요건' % names,
        text,
        '앞에서 말한 과목(%s)을 다 듣고 나면 남는 요건이 없는지 묻는다' % names,
        그때의_졸업학점=(requirement_rows(then).get('졸업학점') or {}).get('학생'),
    )


_MUST_PASS = re.compile(
    r'(?:떨어지면|망하면|망치면|놓치면|F\s*(?:받으면|뜨면|나오면|맞으면))\s*(?:절대\s*|진짜\s*)?(?:안\s*(?:되|돼|됨)|큰일|곤란|망)|꼭\s*(?:통과|붙어|패스)',
    re.I,
)


def must_pass(kg, user, sel, said, judged):
    """'(지금 듣는 거 다 통과하면 >) 그중에 떨어지면 안 되는 건?' — 지금 듣는 과목마다 그 과목만 떨어졌을 때를 판정해, 꼭 이수해야 하는 과목과 학점만 모자라게 되는 과목으로 나눈다."""
    q = said[-1]
    taking = in_progress(judged)
    if (
        not is_judged(judged)
        or not 2 <= len(taking) <= 12
        or not _MUST_PASS.search(q)
        or course_rules.courses_named_or_short(kg, q)
        or not re.search(r'그\s*중|이\s*중|듣는|수강|이번\s*학기|가운데|중에|과목|뭐|어떤|무슨', q)
    ):
        return user

    def gaps(failed):
        result = judge_changed(kg, judged, (), lambda c: 'F' if c.get('과목명') == failed else 'P')
        return {x for x in lacking(result) if x.endswith('빠짐')} if was_judged(result) else None

    whole = gaps(None)
    if whole is None:
        return user
    needed, others = [], []
    credits = {str(c.get('과목명')): float(c.get('학점') or 0) for c in taking}
    for name in credits:
        if (gaps(name) or set()) - whole:
            needed.append(name)
        elif credits[name]:
            others.append(name)
    return answer_with(
        user,
        '지금 듣는 과목 가운데 떨어지면 필수 요건이 비는 과목',
        (
            '%d과목 — %s' % (len(needed), ', '.join(needed))
            if needed
            else '없음 — 어느 과목이 떨어져도 빠지는 필수 과목이나 영역은 없음'
        ),
        '지금 듣는 과목 가운데 떨어지면 안 되는 것(꼭 다시 들어야 하는 것)을 묻는다. 나머지 과목은 떨어지면 학점만 줄어든다고 나누어 쓰고, 모자란 학점의 목록은 늘어놓지 않는다',
        떨어지면_학점만_줄어드는_과목=', '.join(others) or None,
    )


# ── 열리는 학기 ──────────────────────────────

_IN_ONE_TERM = re.compile(
    r'(?:([12])\s*학기|한\s*학기|다음\s*학기)\s*(?:에|만에|안에|만)\s*(?:그거|이거|그것들|나머지)?\s*(?:다(?![가-힣])|전부|모두|몰아|몰빵|한\s*(?:번|꺼번|방)에)'
)

_BASIC_AREAS = ('미래설계', 'AI융합기초', '열린사고와표현', '글로벌의사소통')


def _next_term(judged):
    """성적표에서 이어지는 다음 정규 학기 (년도, 학기). 알 수 없으면 None."""
    terms = question_focus._terms(judged[1], (judged[0].get('범위') or {}).get('입학연도'))
    return terms[1] if terms else None


def _area_courses(kg, area):
    return [c for c in kg.courses.values() if area_key(c['attrs'].get('area')) == area_key(area)]


def _left_to_take(kg, judged, only_required):
    """남은 필수 과목과 비어 있는 교양 영역 — [(이름, 열리는 학기들, 글)]과, 그것들을 다 들어도 남는 요건."""
    by_name, rows = course_rules.by_name(kg), requirement_rows(judged[0])
    left, adds = [], []
    for name in missing_required(judged):
        if name in by_name:
            left.append((name, course_rules.terms_of(by_name[name]), course_rules.opens_text(by_name[name])))
            adds.append(by_name[name])
    if only_required:
        return left, []
    for area in _BASIC_AREAS:
        row = rows.get(area) or {}
        if not str(row.get('결과')).startswith('부족'):
            continue
        choices = [c for c in _area_courses(kg, area) if c['name'] in str(row.get('기준'))]
        if choices:
            left.append(_one_of(area + ' 과목', choices))
            adds.append(choices[0])
    for area in (rows.get('균형교양 영역') or {}).get('빠진 영역') or []:
        choices = _area_courses(kg, re.sub(r'\(.*', '', str(area)))
        if choices:
            left.append(_one_of(str(area) + ' 과목', choices))
            adds.append(choices[0])
    then = judge_changed(kg, judged, adds)
    return left, lacking(then) if was_judged(then) else []


def _one_of(name, choices):
    """여러 과목 가운데 하나만 들으면 되는 칸은, 그 과목들이 열리는 학기를 모두 더해 본다."""
    terms = set().union(*map(course_rules.terms_of, choices))
    return name, terms, '·'.join(sorted(terms)) + '학기에 열리는 과목이 있음'


def in_one_term(kg, user, sel, said, judged):
    """'(남은 전필은 알고리즘·데이타통신·졸업논문) 1학기에 몰아서 들을 수 있어?'·'(6학점 남음) 한 학기에 다 돼요?' — 남은 과목이 그 학기에 모두 열리는지를 답에 넣는다."""
    q = said[-1]
    m = _IN_ONE_TERM.search(q)
    if not m or not is_judged(judged) or len(said) < 2 or course_rules.courses_named_or_short(kg, q):
        return user
    recent = ' '.join(said[-2:])
    if not re.search(r'남|더\s*(?:들|이수|해야)|부족|모자|빠[진졌]|필요|채[우워]', recent) or re.search(
        r'전선|전공\s*선택', q
    ):
        return user
    left, rest = _left_to_take(kg, judged, bool(re.search(r'전필|전공\s*필수|필수', recent)))
    if not left or any(not terms for _name, terms, _when in left):
        return user
    term = m[1]
    if not term and '다음' in m[0]:
        following = _next_term(judged)
        term = str(following[1]) if following else None
    listed = ', '.join('%s(%s)' % (name, when) for name, _terms, when in left)
    if term:
        closed = [name for name, terms, _when in left if term not in terms]
        text = (
            '안 됨 — %s학기에 열리지 않는 것이 있음: %s' % (term, ', '.join(closed))
            if closed
            else '편성으로는 가능 — 모두 %s학기에 열림' % term
        )
    else:
        only = {t: [name for name, terms, _when in left if terms == {t}] for t in '12'}
        if only['1'] and only['2']:
            text = '한 학기에는 안 됨 — 1학기에만 열리는 것(%s)과 2학기에만 열리는 것(%s)이 있음' % (
                ', '.join(only['1']),
                ', '.join(only['2']),
            )
        elif only['1'] or only['2']:
            t = '1' if only['1'] else '2'
            text = '%s학기라면 편성으로는 가능 — %s이 %s학기에만 열려서, 다른 학기에는 한꺼번에 들을 수 없음' % (
                t,
                ', '.join(only[t]),
                t,
            )
        else:
            text = '편성으로는 가능 — 1학기와 2학기에 모두 열림'
    return answer_with(
        user,
        '남은 것을 %s에 모두 들을 수 있는지' % (term + '학기' if term else '한 학기'),
        text,
        '앞에서 말한 남은 과목을 한 학기에 다 들을 수 있는지 묻는다',
        남은_것과_열리는_때=listed,
        이것_말고도_모자란_것='; '.join(rest) or None,
        자료에_없는_것='한 학기에 신청할 수 있는 최대 학점',
    )


def _answered(kg, sel, limit):
    """바로 앞 답에 나온 과목들. 너무 많으면 []."""
    by_name = course_rules.by_name(kg)
    courses = [by_name[n] for n in sel.get('가까운 답의 과목') or [] if n in by_name]
    return courses if len(courses) <= limit else []


def retake_when(kg, user, sel, said, judged):
    """'(제일 낮은 과목은 이산수학) 재수강하려면 언제 열려요?' — 앞에서 말한 과목이 열리는 학기를 답에 넣는다."""
    q = said[-1]
    if (
        not re.search(r'재수강|재이수|다시\s*(?:들|수강)', q)
        or not re.search(
            r'(?:언제|몇\s*학기|어느\s*학기|무슨\s*학기)\S{0,3}\s*(?:에\s*)?(?:또\s*|다시\s*)?(?:열|개설|들|있|가능|해야|하)',
            q,
        )
        or re.search(r'신청|기간|며칠|날짜|몇\s*월|까지', q)
        or course_rules.courses_named_or_short(kg, q)
        or len(said) < 2
    ):
        return user
    courses = course_rules.courses_named_or_short(kg, said[-2]) or _answered(kg, sel, 4)
    if not courses or len(courses) > 4 or any(not course_rules.terms_of(c) for c in courses):
        return user
    names = ', '.join(c['name'] for c in courses)
    if len(courses) == 1:
        text = '%s학기 — %s은 %s 과목' % (
            '·'.join(sorted(course_rules.terms_of(courses[0]))),
            names,
            course_rules.opens_text(courses[0]),
        )
    else:
        text = ', '.join('%s은 %s' % (c['name'], course_rules.opens_text(c)) for c in courses)
    return answer_with(
        user, '%s이 열리는 학기' % names, text, '앞에서 말한 과목(%s)을 다시 들으려면 언제 열리는지 묻는다' % names
    )


_AGAIN_WHEN = re.compile(
    r'(?:언제|몇\s*학기|어느\s*학기|무슨\s*학기)\S{0,2}\s*(?:에\s*)?(?:다시|재수강|재이수|또\s*들)|(?:다시|재수강|재이수)\S{0,4}\s*(?:들\S{0,5}\s*)?(?:언제|몇\s*학기|어느\s*학기)'
)


def _next_time(course, following):
    """'2029-2학기' — 다음 정규 학기부터 보아 이 과목이 처음 열리는 학기. 다음 학기를 모르면 None."""
    if not following:
        return None
    year, term = int(following[0]), int(following[1])
    for _ in range(2):
        if str(term) in course_rules.terms_of(course):
            return '%d-%d학기' % (year, term)
        year, term = (year, 2) if term == 1 else (year + 1, 1)
    return None


def again_when(kg, user, sel, said, judged):
    """'데통 운체 둘 다 떨어지면 언제 다시 들어'·'소공 F 난 건 언제 다시 들을 수 있어요?' — 이름을 말했거나 '둘 다'로 가리킨 과목이 다음에 열리는 학기를 답에 넣는다."""
    q = said[-1]
    if not _AGAIN_WHEN.search(q) or re.search(r'신청|기간|며칠|날짜|몇\s*월|까지|친구|선배|후배|동기|등록', q):
        return user
    courses = course_rules.courses_named_or_short(kg, q)
    if not courses and re.search(r'둘|두\s*(?:개|과목)|그거|그것|그건|이거|걔네|셋|다\s', q):
        for text in reversed(said[-4:-1]):
            courses = course_rules.courses_named_or_short(kg, text) + [
                c for c in courses if c not in course_rules.courses_named_or_short(kg, text)
            ]
            if len(courses) >= (1 if re.search(r'그거|그것|그건|이거', q) else 2):
                break
    if not 1 <= len(courses) <= 4 or any(not course_rules.terms_of(c) for c in courses):
        return user
    following = _next_term(judged) if judged else None
    parts = []
    for c in courses:
        terms, when = sorted(course_rules.terms_of(c)), _next_time(c, following)
        parts.append(
            '%s은 %s학기에%s 열림%s'
            % (c['name'], '·'.join(terms), '만' if len(terms) == 1 else '', ' — 다음에 열리는 때는 %s' % when if when else '')
        )
    names = ', '.join(c['name'] for c in courses)
    return answer_with(
        user,
        '%s이 다음에 열리는 학기' % names,
        '. '.join(parts),
        '%s을 다시 들으려면 언제 들을 수 있는지 묻는다' % names,
        편성=', '.join('%s %s' % (c['name'], course_rules.opens_text(c)) for c in courses),
    )


def retake_once(kg, user, sel, said, judged):
    """'다시 들으면 6학점 되는 건 아니죠?' — 재수강하면 먼저 들은 기록이 지워져 학점은 한 번만 센다는 것을 답에 넣는다."""
    q = said[-1]
    if (
        not re.search(r'(?:재수강|재이수|다시\s*(?:들|수강|이수)|또\s*들(?!어)|두\s*번\s*들(?!어))\S{0,6}', q)
        or not re.search(
            r'\d+\s*학점\s*(?:이|으로)?\s*(?:되|돼|인정|쳐|치)|두\s*배|학점\s*(?:이|은|도)?\s*(?:또|두\s*번|중복|합쳐|합산|더\s*(?:쌓|늘))',
            q,
        )
        or re.search(r'남|모자|부족|졸업|몇\s*학점', q)
    ):
        return user
    courses = course_rules.courses_named_or_short(kg, q) or (_answered(kg, sel, 1) if len(said) > 1 else [])
    text = '아니요 — 재수강하면 먼저 들은 기록은 지워지고 학점은 한 번만 셈(학사담당자 확인)'
    if len(courses) == 1:
        credits = number_text(course_rules.credits_of(courses[0]))
        text += '. %s은 다시 들어도 %s학점' % (courses[0]['name'], credits)
    return answer_with(user, '재수강하면 학점이 두 번 세어지는지', text, '다시 들은 과목의 학점이 더해지는지 묻는다')


def open_among(kg, user, sel, said, judged):
    """'(D 받은 과목은 …) 그중에 1학기에 들을 수 있는 건요?' — 앞 답의 과목을 그 학기에 열리는 것과 열리지 않는 것으로 나눈다."""
    q = said[-1]
    m = re.search(r'([12])\s*학기에?\s*(?:들을\s*수\s*있는|열리는|되는|가능한)\s*(?:거|것|건|과목|게)', q)
    if not judged or not m or not re.search(r'그\s*(?:중|가운데)|이\s*중|저\s*중|거기서', q):
        return user
    courses = [c for c in _answered(kg, sel, 12) if course_rules.terms_of(c)]
    if len(courses) < 2 or course_rules.courses_named_or_short(kg, q):
        return user

    def listed(those):
        return ', '.join('%s(%s)' % (c['name'], course_rules.opens_text(c)) for c in those) or '없음'

    opening = [c for c in courses if m[1] in course_rules.terms_of(c)]
    return answer_with(
        user,
        '앞 답의 과목 가운데 %s학기에 열리는 것' % m[1],
        listed(opening),
        '앞 답의 과목 가운데 %s학기에 들을 수 있는 것을 묻는다' % m[1],
        열리지_않는_것=listed([c for c in courses if c not in opening]),
    )


def first_said_course(kg, user, sel, said, judged):
    """'처음에 말한 그 과목은 언제 또 열려요' — 이 대화에서 맨 먼저 말한 과목이 열리는 학기를 답에 넣는다."""
    q = said[-1]
    if (
        len(said) < 3
        or not re.search(r'(?:맨\s*)?처음에?\s*(?:말|물어|얘기|이야기|질문)\S{0,4}\s*(?:그\s*)?(?:과목|거|것)', q)
        or not re.search(r'언제|몇\s*학기|열려|열리', q)
        or course_rules.courses_named_or_short(kg, q)
    ):
        return user
    courses = next((c for text in said[:-1] for c in [course_rules.courses_named_or_short(kg, text)] if c), [])
    if len(courses) != 1 or not course_rules.terms_of(courses[0]):
        return user
    course = courses[0]
    return answer_with(
        user,
        '맨 먼저 말한 과목(%s)이 열리는 학기' % course['name'],
        '%s학기 — %s은 %s 과목'
        % ('·'.join(sorted(course_rules.terms_of(course))), course['name'], course_rules.opens_text(course)),
        '이 대화에서 맨 먼저 물은 과목인 %s이 언제 다시 열리는지 묻는다' % course['name'],
    )


def area_open(kg, user, sel, said, judged):
    """'(인문예술 3학점짜리 하나 들으면 끝?) 다음 학기에 열리는 걸로 몇 개만'·'(2학점짜리로 때워도 되나) 1학기에 그런 거 뭐 있는데' — 앞에서 말한 균형교양 영역에서 그 학기에 열리는 그 학점의 과목을 답에 넣는다."""
    q = said[-1]
    m = re.search(r'([12])\s*학기|(?:다음|담|이번)\s*학기', q)
    if not judged or len(said) < 2 or not m or course_rules.courses_named_or_short(kg, q):
        return user
    if not re.search(r'열리는|그런\s*(?:거|과목)|몇\s*개|뭐\s*(?:있|가)|추천|알려', q):
        return user
    ids = [n for n in sel.get('nodes') or [] if str(n).startswith('A.GE.BAL.')]
    if len(ids) != 1 or '이번' in m[0]:
        return user
    term = m[1] or str((_next_term(judged) or (None, ''))[1])
    credits = re.findall(r'(\d)\s*학점\s*(?:짜리|과목)', ' '.join(said[-2:]))
    if term not in ('1', '2') or not credits:
        return user
    area = kg.nodes[ids[0]]['name']
    area = next(
        (
            str(c['attrs']['area'])
            for c in kg.courses.values()
            if c['attrs'].get('area') and area_key(c['attrs']['area']) in area_key(area)
        ),
        None,
    )
    courses = [
        c
        for c in _area_courses(kg, area)
        if term in course_rules.terms_of(c) and number_text(course_rules.credits_of(c)) == credits[-1]
    ]
    if not area or not courses:
        return user
    few = re.search(r'몇\s*개|추천', q) and len(courses) > 5
    return area_rules.list_row(
        kg,
        user,
        '%s 영역의 %s학점 과목 가운데 %s학기에 열리는 것%s'
        % (area, credits[-1], term, '(%d과목 가운데 5개)' % len(courses) if few else ''),
        courses[:5] if few else courses,
        '앞에서 말한 영역과 학점에 맞고 %s학기에 열리는 과목을 묻는다' % term,
    )


# ── 이수 내역에서 찾기 ──────────────────────────────


def dropped(kg, user, sel, said, judged):
    """'드랍한 것도 있을 텐데' — 성적이 W인 과목과, 그 뒤에 다시 이수했는지를 답에 넣는다."""
    q = said[-1]
    if (
        not judged
        or not about_own_record(sel)
        or not re.search(r'드랍|드롭|수강\s*(?:철회|포기|취소)|(?<![A-Za-z])W(?![A-Za-z])', q)
        or re.search(
            r'하면|할까|될까|되나|언제|방법|기간|영향|불이익|돼|가능|학점|들어가|말고|빼고|뺀|(?<![A-Za-z])F(?![A-Za-z])|에프',
            q,
        )
        or course_rules.courses_named_or_short(kg, q)
    ):
        return user
    rows = [c for c in judged[1] if letter_grade(c) == 'W']
    if not rows:
        return answer_with(
            user, '중간에 그만둔(W) 과목', '없음 — 성적표에 W로 적힌 과목이 없음', '성적표에서 드랍한 과목을 묻는다'
        )
    passed, by_name = passed_names(judged), course_rules.by_name(kg)

    def one(c):
        name = str(c.get('과목명'))
        kind = course_rules.kind_of(by_name[name]) if name in by_name else str(c.get('이수구분'))
        return '%s(%s, %s-%s학기, %s)' % (
            name,
            kind,
            c.get('년도'),
            c.get('학기'),
            '그 뒤에 이수함' if name in passed else '아직 이수하지 않음',
        )

    return answer_with(
        user,
        '중간에 그만둔(W) 과목',
        '%d과목 — %s' % (len(rows), ', '.join(map(one, rows))),
        '성적표에서 드랍한 과목을 묻는다. F를 받은 과목과 나누어 쓴다',
    )


def still_low(judged):
    """D로 남아 있는 과목과 성적. 다시 이수해 올린 과목은 뺀다(성적표는 이수한 차례대로다)."""
    last = {
        str(c['과목명']): letter_grade(c) for c in judged[1] if letter_grade(c) and letter_grade(c) not in FAILED_GRADES
    }
    return {name: grade for name, grade in last.items() if grade.startswith('D')}


def worth_retaking(kg, user, sel, said, judged):
    """'성적 보고 재수강할 만한 과목 좀 골라줘' — D를 받은 과목과 F로 아직 이수하지 못한 과목을 답에 넣는다."""
    q = said[-1]
    if (
        not judged
        or not about_own_record(sel)
        or not re.search(r'(?:재수강|재이수|다시\s*들[을으])\S{0,3}\s*(?:만한|만\s*한|하면\s*좋|좋을|과목|거|것)?', q)
        or not re.search(r'만한|만\s*한|골라|추천|좋을|낫', q)
        or re.search(r'전공|전필|전선|교양|학기|학년|[A-Da-d]\s*(?:\+|0|제로|쁠)', q)
    ):
        return user
    passed = passed_names(judged)
    low = still_low(judged)
    failed = {
        str(c['과목명']): letter_grade(c)
        for c in judged[1]
        if letter_grade(c) in FAILED_GRADES and str(c['과목명']) not in passed
    }
    if not low and not failed:
        return user
    parts = []
    if low:
        parts.append('D를 받은 과목 %d개: %s' % (len(low), ', '.join('%s %s' % x for x in low.items())))
    if failed:
        parts.append(
            '아직 학점을 얻지 못한 과목 %d개: %s' % (len(failed), ', '.join('%s %s' % x for x in failed.items()))
        )
    return answer_with(
        user,
        '성적이 낮아 재수강을 생각해 볼 만한 과목',
        '. '.join(parts),
        '성적이 낮은 과목을 골라 달라고 한다',
        자료에_없는_것='몇 점까지 재수강할 수 있는지(재수강 성적 조건)',
    )


_ABILITIES = ('전공기초', '주체적 창의력', '팀워크', '문제해결', '연구')


def _follows_ability(q, said, own):
    """'(이수한 전공 중에 문제해결 능력 기르는 거 뭐 있어) 팀워크는?' — 앞 질문에 이어 능력 이름만 바꿔 물었는가."""
    return len(said) > 1 and len(flat(q)) <= 14 and bool(re.search(own, said[-2]) and re.search(r'능력', said[-2]))


def ability_had(kg, user, sel, said, judged):
    """'내가 들은 전공 중에 팀워크 능력 키우는 과목이 뭐야 > 연구 능력은?' — 이수한 전공을 주 전공능력인 것과 부 전공능력인 것으로 나눠 답에 넣는다."""
    q = said[-1]
    own = r'(?:들은|들었|이수한|수강한)'
    if (
        not judged
        or not about_own_record(sel)
        or not (re.search(r'능력|역량', q) or _follows_ability(q, said, own))
        or not (re.search(own, q) or _follows_ability(q, said, own))
        or re.search(r'핵심\s*역량|(?<![가-힣])[주부]\s*(?:전공)?\s*능력|제일|가장|몇|안\s*들|학점', q)
    ):
        return user
    asked = [a for a in _ABILITIES if flat(a) in flat(q) or a == '주체적 창의력' and '창의' in q]
    if len(asked) != 1:
        return user
    by_name, passed = course_rules.by_name(kg), passed_names(judged)
    groups = ([], [])
    for name in sorted(passed, key=lambda n: [str(c.get('과목명')) for c in judged[1]].index(n)):
        cells = course_rules.abilities(kg, by_name[name]['attrs']['code']) if name in by_name else (None, None)
        for group, cell in zip(groups, cells):
            if flat(asked[0]) in flat(str(cell or '')):
                group.append(name)
                break
    main, sub = groups
    if not main and not sub:
        return user
    return answer_with(
        user,
        '이수한 전공 과목 가운데 %s 능력을 키우는 과목' % asked[0],
        '주 전공능력이 %s인 과목은 %s' % (asked[0], '%d개 — %s' % (len(main), ', '.join(main)) if main else '없음'),
        '이수한 전공 과목 가운데 주 전공능력이 %s인 과목을 먼저 쓰고, 부 전공능력인 과목은 나누어 쓴다' % asked[0],
        부_전공능력이_그것인_과목='%d개 — %s' % (len(sub), ', '.join(sub)) if sub else None,
    )


_GROUPS = (('확대교양', r'확대\s*교양|확교'), ('균형교양', r'균형\s*교양|균교'), ('기초교양', r'기초\s*교양|기교'))


def _group_rows(judged, group):
    """그 교양 묶음에서 이수한 과목 — {세부 영역: [줄]}."""
    found, passed = {}, passed_names(judged)
    for c in judged[1]:
        kind = str(c.get('이수구분') or '')
        if kind.startswith(group) and str(c.get('과목명')) in passed and letter_grade(c) not in FAILED_GRADES + ('',):
            found.setdefault(kind.partition('-')[2] or group, []).append(c)
    return found


def _named_credits(rows):
    return ', '.join('%s %s학점' % (c['과목명'], number_text(c.get('학점') or 0)) for c in rows)


def _liberal_and_cap(kg, judged):
    """(이수한 교양 학점, 졸업학점에 인정되는 교양의 상한)."""
    return (judged[0].get('학점 합계') or {}).get('교양 이수'), credit_cap(kg)


def liberal_group(kg, user, sel, said, judged):
    """'확대교양 너무 많이 들었나 > 뭐뭐 들었지 > 일본어 두 개는 언어의세계고 나머지는?' — 물은 교양 묶음에서 이수한 과목과, 그 학점이 모두 졸업학점에 들어가는지를 답에 넣는다."""
    q = said[-1]
    if not is_judged(judged) or not about_own_record(sel):
        return user
    recent = [text for text in said[-3:]]
    group = next((g for text in reversed(recent) for g, words in _GROUPS if re.search(words, text)), None)
    here = group and re.search(dict(_GROUPS)[group], q)
    rows = _group_rows(judged, group) if group else {}
    every = [c for those in rows.values() for c in those]
    if not every:
        return user
    total = number_text(sum(float(c.get('학점') or 0) for c in every))
    if (
        group == '확대교양'
        and here
        and re.search(r'(?:너무|넘|과하게|지나치게)\s*(?:많|마니)|많이\s*들(?:었나|엇나|은\s*(?:거|건))', q)
    ):
        have, cap = _liberal_and_cap(kg, judged)
        if have is None or cap is None:
            return user
        return answer_with(
            user,
            '확대교양을 너무 많이 들었는지',
            (
                '아니요 — 확대교양 %s학점은 모두 교양 학점으로 들어감. 교양은 졸업학점에 %s학점까지 인정되는데 지금 교양은 %s학점'
                % (total, number_text(cap), number_text(have))
                if have <= cap
                else '교양 전체가 %s학점이라 인정 상한 %s학점을 %s학점 넘음 — 넘은 만큼은 졸업학점에 들어가지 않음. 확대교양은 %s학점'
                % (number_text(have), number_text(cap), number_text(have - cap), total)
            ),
            '확대교양으로 들은 학점이 버려지는 것이 있는지 묻는다',
            들은_확대교양=_named_credits(every),
        )
    if here or len(said) < 2:
        return user
    if re.fullmatch(
        r'(?:그럼|그러면|근데)?(?:뭐뭐|뭐|뭘|머머|어떤거|어떤걸|무슨과목|어떤과목)(?:를|을)?(?:들었|들은|들엇|이수했)\S{0,5}',
        flat(q),
    ) and re.search(dict(_GROUPS)[group], said[-2]):
        return answer_with(
            user,
            '%s으로 이수한 과목' % group,
            '%d과목 %s학점 — %s' % (len(every), total, _named_credits(every)),
            '앞에서 말한 %s에서 들은 과목이 무엇인지 묻는다' % group,
        )
    said_here = [area for area in rows if area_key(area) in area_key(q)]
    if re.search(r'나머지(?:는|들은|가|도)?', q) and said_here and len(rows) > len(said_here):
        rest = ['%s: %s' % (area, _named_credits(those)) for area, those in rows.items() if area not in said_here]
        return answer_with(
            user,
            '%s으로 이수한 과목 가운데 %s 말고 나머지' % (group, ', '.join(said_here)),
            ' / '.join(rest),
            '앞에서 말한 %s 과목 가운데 나머지가 어느 영역인지 묻는다' % group,
        )
    return user


def liberal_for_rest(kg, user, sel, said, judged):
    """'(1학점 남음) 교양 하나 더 듣는 걸로 될까요' — 교양이 이미 인정 상한에 닿았으면 교양으로는 채울 수 없고 무엇으로 채우는지를 답에 넣는다."""
    q = said[-1]
    if not is_judged(judged) or not re.search(
        r'교양\s*(?:과목\s*)?(?:하나|한\s*(?:과목|개)|\d\s*학점)?\s*(?:만\s*)?(?:더|추가로?)\s*(?:듣|들)', q
    ):
        return user
    if not re.search(r'되|될|돼|채[우워]|끝|충분', q) or re.search(r'교양\s*(?:은|이|도)?\s*(?:다\s*)?채[우워]', q):
        return user
    have, cap = _liberal_and_cap(kg, judged)
    whole = requirement_rows(judged[0]).get('졸업학점') or {}
    if have is None or cap is None or have < cap or not whole.get('부족'):
        return user
    others = [x for x in lacking(judged[0]) if not x.startswith(('졸업학점', '졸업 잔여학점'))]
    return answer_with(
        user,
        '교양을 더 들어 졸업까지 모자란 %s학점을 채울 수 있는지' % number_text(whole['부족']),
        '안 됨 — 교양은 이미 %s학점이라 졸업학점에 인정되는 상한 %s학점을 채웠고, 더 들어도 졸업학점이 늘지 않음. 모자란 %s학점은 자유선택이나 전공 과목으로 채우면 됨'
        % (number_text(have), number_text(cap), number_text(whole['부족'])),
        '교양 과목을 더 들으면 모자란 학점이 채워지는지 묻는다',
        이것_말고도_모자란_것='; '.join(others) or None,
    )


# ── 배분표 ──────────────────────────────


def liberal_plan(kg, user, sel, said, judged):
    """'학점배분표대로면 교양은 원래 언제 다 끝내는 거야? > 난 그거보다 늦은 거네' — 배분표의 교양 학점과, 이 학생이 교양을 들은 학기를 답에 넣는다."""
    q = said[-1]
    plan = term_plan.plan_of(kg, [('교양', '소계')])
    if not judged or not plan or not any(plan):
        return user
    last = max(i for i, credits in enumerate(plan) if credits)
    until = '%d학년 %d학기' % (last // 2 + 1, last % 2 + 1)
    planned = ', '.join(
        '%d학년 %d학기 %s학점' % (i // 2 + 1, i % 2 + 1, number_text(credits))
        for i, credits in enumerate(plan)
        if credits
    )
    asks_until = r'배분\s*표.{0,20}교양.{0,12}(?:언제|몇\s*학년|어느\s*학기).{0,8}(?:끝|다|마)'
    if re.search(asks_until, q):
        return answer_with(
            user,
            '학점배분표에서 교양을 다 듣는 때(16쪽)',
            '%s까지 — %s, 합 %s학점' % (until, planned, number_text(sum(plan))),
            '배분표대로면 교양을 언제까지 다 듣는지 묻는다',
        )
    if len(said) < 2 or not re.search(asks_until, said[-2]) or not re.search(r'늦|빠르|빨리|느리', q):
        return user
    entry = (judged[0].get('범위') or {}).get('입학연도')
    taken = {}
    for c in judged[1]:
        if (
            '교양' in str(c.get('이수구분'))
            and letter_grade(c)
            and letter_grade(c) not in FAILED_GRADES
            and str(c.get('학기')) in ('1', '2')
        ):
            key = (int(c['년도']), int(c['학기']))
            taken[key] = taken.get(key, 0) + float(c.get('학점') or 0)
    regular = sorted(
        {(int(c['년도']), int(c['학기'])) for c in judged[1] if str(c.get('학기')) in ('1', '2') and c.get('년도')}
    )
    if not taken or not entry:
        return user
    final = max(k for k, credits in taken.items() if credits)
    nth = regular.index(final)
    when = '%d학년 %d학기(%d년 %d학기)' % (nth // 2 + 1, nth % 2 + 1, *final)
    within = sum(credits for k, credits in taken.items() if regular.index(k) <= last)
    late = nth > last
    return answer_with(
        user,
        '배분표보다 교양을 늦게 들었는지',
        '%s — 배분표는 %s까지인데 마지막 교양을 %s에 들었음' % ('네, 늦은 편' if late else '아니요', until, when),
        '배분표보다 교양을 늦게 들은 것이 맞는지 묻는다',
        그때까지_들은_교양='%s까지 %s학점(배분표 %s학점)' % (until, number_text(within), number_text(sum(plan))),
        배분표의_뜻='학기마다 학점을 나누어 놓은 계획이고, 그 학기에 꼭 채워야 하는지는 자료에 적혀 있지 않음',
    )


def ai_done(kg, user, sel, said, judged):
    """'인공지능입문 들은 걸로 기초교양 AI 칸 채운 거 맞지?' — 이공계열 표시가 붙은 입문 과목을 이수했으면, 보통 이공계열로 보아 채운 것으로 답한다."""
    q = said[-1]
    row = requirement_rows(judged[0]).get('AI융합기초') if is_judged(judged) else None
    mine = (
        next((c for c in judged[1] if '자연공학계열을위한인공지능입문' == str(c.get('과목명'))), None) if row else None
    )
    if (
        not mine
        or str(mine['과목명']) not in passed_names(judged)
        or str(row.get('결과')).startswith('부족')
        or not re.search(r'AI|에이아이|인공지능|인지입', q, re.I)
        or not re.search(r'채[우운웠워]|된\s*(?:거|건)|됐|인정|끝|충족|맞', q)
        or re.search(r'균형|디지털|다른|또|더|하면|들으면|인문|사회|고르|추천|가고|전공', q)
    ):
        return user
    sel['보통 이렇게 봄'] = '계열'
    return answer_with(
        user,
        '자연공학계열을위한인공지능입문으로 AI융합기초를 채웠는지',
        '채운 것으로 봄 — 이 과목은 AI융합기초 택1 과목 가운데 이공계열 표시가 붙은 과목이고(성적 %s), 컴퓨터공학과는 보통 이공계열로 봄'
        % letter_grade(mine),
        '이수한 인공지능 입문 과목으로 기초교양의 AI융합기초를 채운 것이 맞는지 묻는다',
    )


# order.py가 이 차례로 부른다
RULES = (
    must_pass,
    all_done,
    ai_done,
    added_so_far,
    in_one_term,
    again_when,
    retake_when,
    retake_once,
    open_among,
    first_said_course,
    area_open,
    dropped,
    worth_retaking,
    ability_had,
    liberal_group,
    liberal_for_rest,
    liberal_plan,
)
