"""앞 질문들의 가정과 대상을 이어 답하는 규칙(성적표를 넣은 대화).

'이번 학기까지 통과하면 > 그러면 필수는 뭐 남아요?', '현장실습1도 했는데 성적표에 안 떴어요 > 이번 학기까지 다 통과하면요?'처럼
앞에서 넣기로 한 과목·학점을 다음 질문에서도 그대로 넣어 다시 판정한다. 이름 없이 '그 영역 3학점짜리 하나'라고 한 것도 학점으로 넣는다.

order.py의 RECORD_RULES가 차례로 부른다. 맞으면 프로그램이 셈한 값을 '계산'에 넣은 작성 입력을, 맞지 않으면 받은 그대로를 돌려준다.
"""

import re
from dataclasses import dataclass, field

from ..graduation import situation
from . import course_rules
from .record_follow_up_rules import (
    _COUNTS_TAKING,
    _NOT_ON_TRANSCRIPT,
    _SUPPOSES,
    _credits,
    _kind_asked,
    _next_term,
    still_low,
)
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
    _judge,
    _mark_excess,
    in_progress,
    lacking,
    missing_required,
    passed_names,
    transcript_entry,
    was_judged,
)

TURNS_BACK = 4  # 가정을 찾아 거슬러 올라가는 질문 수


# ── 이어진 가정 읽기 ──────────────────────────────


@dataclass
class Carried:
    """지금까지 이어진 가정: 넣기로 한 과목, 이름 없이 학점만 말한 것(이수구분, 학점, 부르는 말), 지금 듣는 과목을 통과한다고 보는가."""

    courses: dict = field(default_factory=dict)
    unnamed: list = field(default_factory=list)
    passing: bool = False
    first: int = 0  # 가정이 시작된 질문의 자리
    dropped: list = field(default_factory=list)  # 이수했거나 듣고 있지만 없다고 볼 과목 이름

    def __bool__(self):
        return bool(self.courses or self.unnamed or self.passing or self.dropped)

    def text(self):
        """무엇을 넣었는지의 글."""
        parts = ['%s %s학점' % (n, number_text(course_rules.credits_of(c))) for n, c in self.courses.items()]
        parts += ['%s %s학점' % (name, number_text(credits)) for _kind, credits, name in self.unnamed]
        if self.passing:
            parts.append('지금 듣는 과목(모두 통과한다고 볼 때)')
        return ' + '.join(parts) + (' − ' + ', '.join(self.dropped) if self.dropped else '')


_PASSES_TAKING = re.compile(
    r'(?:수강\s*중|듣는\s*중|듣고\s*있는|지금\s*듣는|이번\s*학기)[^?.!]{0,14}(?:통과|붙|패스|합격)(?!\S{0,3}\s*(?:못|안))'
)


def _counts_taking(text):
    """지금 듣는 과목을 통과한다고 보자는 말인가('지금 듣고 있는 거 전부 통과했다고 하면')."""
    return _COUNTS_TAKING.search(text) or _PASSES_TAKING.search(text)


_STARTS_OVER = re.compile(r'지금\s*(?:까지|기준)|현재|성적표\s*(?:로|대로|기준)|빼고|빼면|처음부터|없던\s*걸로|취소')

_UNNAMED = re.compile(
    r'(?P<area>(?:그|이|저)\s*영역|[가-힣와]{4,10}\s*영역)?\s*(?:에서\s*|과목\s*)?(?P<kind>전공\s*선택|전선|전공|교양|자유\s*선택|자선)?\s*(?P<n>[1-3])\s*학점\s*(?:짜리|인\s*(?:거|것|과목))\s*(?P<kind2>전공\s*선택|전선|전공|교양|자유\s*선택|자선)?\s*(?:과목\s*)?(?:아무\s*거나|암\s*거나|아무\s*거)?\s*(?:하나|한\s*(?:개|과목)|1\s*개)'
)

_REPLACES = re.compile(r'(\S+)\s*(?:이|가)?\s*(?:말고|아니고|아니라)\s*(\S+)')


def _kind_word(word):
    word = flat(word or '')
    return '전공선택' if word.startswith('전') else '확대교양' if word == '교양' else '자유선택'


def _area_meant(kg, words, said, judged):
    """'그 영역'이 가리키는 균형교양 영역의 이름: 말한 영역이 있으면 그것, 없으면 성적표에서 빠진 영역이 하나일 때 그것."""
    areas = {}
    for c in kg.courses.values():
        if '균형' in str(c['attrs'].get('classification')) and c['attrs'].get('area'):
            areas[area_key(c['attrs']['area'])] = re.sub(r'^\d+\.?', '', str(c['attrs']['area']))
    for text in [words, *reversed(said)]:
        named = [name for key, name in areas.items() if key and key in area_key(text)]
        if named:
            return named[0] if len(named) == 1 else None
    empty = (requirement_rows(judged[0]).get('균형교양 영역') or {}).get('빠진 영역') or []
    if len(empty) != 1:
        return None
    return next((name for key, name in areas.items() if key in area_key(empty[0])), None)


def _unnamed_in(kg, text, said, judged):
    """이름 없이 말한 과목들 [(이수구분, 학점, 부르는 말)]. 영역을 알 수 없으면 None."""
    found = []
    for m in _UNNAMED.finditer(text):
        credits = float(m['n'])
        if m['area']:
            area = _area_meant(kg, m['area'], said, judged)
            if not area:
                return None
            found.append(('균형교양-' + area, credits, area + ' 영역 과목'))
        else:
            kind = _kind_word(m['kind'] or m['kind2'])
            found.append((kind, credits, {'전공선택': '전공', '확대교양': '교양'}.get(kind, '아무') + ' 과목'))
    return found


def from_situation(kg, now, first=0):
    """풀이에서 읽은 상황(graduation/situation.py)을 이 규칙들의 꼴로."""
    courses = course_rules.by_name(kg)
    return Carried(
        courses={name: courses[name] for name in now.adding},
        unnamed=[(x.kind, x.credits, x.label) for x in now.unnamed for _ in range(x.count)],
        passing=now.passing,
        first=first,
        dropped=list(now.dropping),
    )


def carried(kg, said, judged, sel=None):
    """이번 질문까지 이어진 가정. 이번 질문이 새로 넣은 것도 들어 있다. 알 수 없는 말이 섞였으면 None.
    고르기가 풀어 쓴 문장에서 읽은 상황이 있으면 그것을 쓰고, 없으면 학생의 말에서 읽는다."""
    now = situation.of(sel or {})
    if now and (now.less or now.areas):
        return None
    start = len(said)
    for i in range(len(said) - 1, max(-1, len(said) - 2 - TURNS_BACK), -1):
        text = said[i]
        adds = (
            _counts_taking(text) or _SUPPOSES.search(text) or _NOT_ON_TRANSCRIPT.search(text) or _REPLACES.search(text)
        )
        if adds and not _STARTS_OVER.search(text):
            start = i
        elif i < len(said) - 1 and (len(flat(text)) > 26 or _STARTS_OVER.search(text)):
            break
    if now:
        return from_situation(kg, now, min(start, len(said) - 1))
    out, passed = Carried(first=start), passed_names(judged)
    for i in range(start, len(said)):
        text = said[i]
        m = _REPLACES.search(text)
        old, new = (course_rules.courses_named_or_short(kg, m[k]) for k in (1, 2)) if m else ([], [])
        if len(old) == len(new) == 1 and old[0]['name'] in out.courses:  # '사회봉사 말고 해외봉사요'
            del out.courses[old[0]['name']]
            out.courses[new[0]['name']] = new[0]
            continue
        if _counts_taking(text):
            out.passing = True
        if not (_SUPPOSES.search(text) or _NOT_ON_TRANSCRIPT.search(text)):
            continue
        unnamed = _unnamed_in(kg, text, said[: i + 1], judged)
        if unnamed is None:
            return None
        out.unnamed += unnamed
        for c in course_rules.courses_named_or_short(kg, text):
            if c['name'] not in passed:
                out.courses[c['name']] = c
    return out if len(out.courses) + len(out.unnamed) <= 8 else None


def judged_then(kg, judged, state, failing=()):
    """이어진 가정을 넣고, failing에 든 지금 듣는 과목은 떨어진 것으로 보아 다시 판정한 결과."""
    adding = {c['attrs'].get('code') for c in state.courses.values()}
    rows = []
    for c in judged[1]:
        if str(c.get('과목명')) in state.dropped:
            if not letter_grade(c):
                rows.append(dict(c, 성적='F'))
        elif letter_grade(c):
            rows.append(c)
        elif str(c.get('과목명')) in failing:
            rows.append(dict(c, 성적='F'))
        elif c.get('학수번호') not in adding:
            rows.append(dict(c, 성적='P') if state.passing or failing else c)
    rows += [transcript_entry(c) for c in state.courses.values()]
    rows += [
        dict(
            년도=None,
            학기=None,
            이수구분=kind,
            학수번호='(가정)%d' % i,
            과목명='(가정) ' + name,
            학점=credits,
            성적='P',
        )
        for i, (kind, credits, name) in enumerate(state.unnamed)
    ]
    return _judge(kg, judged, rows)


def _against(row):
    """기준과 견준 글: '기준 78학점 이상, 3학점 부족'."""
    return '기준 %s, %s' % (row.get('기준'), '%s학점 부족' % number_text(row['부족']) if row.get('부족') else '충족')


def read(r):
    """'(알고 나 들었나? >) 안 들은 거 그거 담학기에 열리긴 해?' — 앞에서 물은 과목을 가리키므로 되묻지 않고 자료로 답하게 한다. r: order.Reading."""
    if (
        r.transcript
        and r.route in ('CLARIFY', 'NO_EVIDENCE')
        and _asks_untaken_next(r.q)
        and any(map(_word_of_took, r.before[-4:]))
    ):
        r.sel['route_from'], r.sel['route'] = r.route, 'LOOKUP'
        return True
    return None


# ── 규칙 ──────────────────────────────


def _sum_text(kg, judged, state, requirement, now):
    """무엇을 더한 값인지. 지금 듣는 과목을 통과한 값을 따로 적어, 작성 모델이 그 학점을 다시 어림하지 않게 한다."""
    if not state.passing or not (state.courses or state.unnamed):
        return '성적표에서 이미 딴 %s학점에 %s을 더한 값' % (now, state.text())
    passed = requirement_rows(judged_then(kg, judged, Carried(passing=True))).get(requirement)
    more = Carried(courses=state.courses, unnamed=state.unnamed)
    return '성적표에서 이미 딴 %s학점, 지금 듣는 과목을 모두 통과하면 %s학점, 거기에%s %s을 더한 값' % (
        now,
        _credits(passed),
        '서 %s 학점을 빼고' % ', '.join(state.dropped) if state.dropped else '',
        more.text(),
    )


_WHOLE = r'(?:총|전체|졸업|인정)?\s*학점\s*(?:은|이|도)?\s*(?:그럼\s*|그러면\s*)?(?:\d|몇|얼마|다\s*(?:차|채))'


def credits_then(kg, user, sel, said, judged):
    """'(현장실습1까지 치면 전공 몇 학점? >) 이번 학기까지 다 통과하면요?'·'데통이랑 그 영역 3학점짜리 하나 들으면 학점은 130 되는 거지?' — 앞에서 넣기로 한 것까지 모두 넣은 학점을 답에 넣는다."""
    q = said[-1]
    adds = _counts_taking(q) or _SUPPOSES.search(q)
    if not is_judged(judged) or not adds or re.search(r'남|모자|부족|언제|빼|떨어|왜|추천|뭐|뭘|채우|채워', q):
        return user
    state = carried(kg, said, judged, sel)
    # 과목 이름만 넣은 가정은 다른 규칙이 본다. 여기서는 이름 없는 과목이 있거나, 앞에서 넣은 과목과 지금 듣는 과목이 함께일 때만
    if not state or not (
        state.unnamed and _UNNAMED.search(' '.join(said[-TURNS_BACK:])) or state.passing and state.courses
    ):
        return user
    rest = _UNNAMED.sub(' ', q)  # '2학점짜리 교양 하나까지 더하면?'의 '교양'은 더하는 과목이지 묻는 것이 아니다
    before = said[max(state.first - 1, 0) : -1]
    kind = _kind_asked([rest]) or (('총 인정', '졸업학점') if re.search(_WHOLE, rest) else None)
    if not kind and before:
        kind = (
            ('총 인정', '졸업학점')
            if re.search(r'총\s*(?:인정\s*)?(?:몇\s*)?학점', before[-1])
            else _kind_asked(before)
        )
    if not kind and state.unnamed and re.search(r'13\s*0', ' '.join(said[-3:])):
        kind = ('총 인정', '졸업학점')
    then = judged_then(kg, judged, state)
    row, now = (requirement_rows(x).get(kind[1]) if kind else None for x in (then, judged[0]))
    if not row or not now or not was_judged(then):
        return user
    others = [x for x in lacking(then) if not x.startswith(kind[1])]
    _mark_excess(sel, then)
    return answer_with(
        user,
        '말씀하신 것까지 모두 넣은 %s 학점' % kind[0],
        '%s학점(%s) — %s' % (_credits(row), _against(row), _sum_text(kg, judged, state, kind[1], _credits(now))),
        '앞에서 넣기로 한 것까지 모두 넣으면 %s 학점이 몇 학점이 되는지 묻는다. 무엇을 넣은 값인지와 기준에 닿는지를 함께 쓴다'
        % kind[0],
        이것_말고도_모자란_것='; '.join(others) or None if kind[0] == '총 인정' else None,
    )


_LACKS = r'남|빠[진졌지]|모자|부족|더\s*들'

_REQUIRED_ONLY = re.compile(r'(?:그럼|그러면|근데)?(?:전필|전공필수|필수)(?:과목)?(?:은|는)?(?:요)?[?.~]*')


def required_then(kg, user, sel, said, judged):
    """'(지금 듣는 것까지 다 통과하면요? >) 그러면 필수는 뭐뭐 남아요?' — 앞의 가정을 넣고도 남는 전공필수 과목을 답에 넣는다."""
    q = said[-1]
    if (
        not is_judged(judged)
        or not about_own_record(sel)
        or not re.search(r'전필|전공\s*필수|필수', q)
        or not (
            re.search(_LACKS, q)
            or _REQUIRED_ONLY.fullmatch(flat(q))
            and re.search(_LACKS, said[-2] if len(said) > 1 else '')
        )
        or re.search(r'지금|현재|교양|학점|언제|학기에', q)
        or len(flat(q)) > 24
    ):
        return user
    state = carried(kg, said, judged, sel)
    if not state or not (state.passing or state.courses):
        return user
    then = judged_then(kg, judged, state)
    left, before = missing_required((then, [])), missing_required(judged)
    if not was_judged(then) or left == before:
        return user
    courses = course_rules.by_name(kg)
    return answer_with(
        user,
        '%s까지 넣었을 때 남는 전공필수 과목' % state.text(),
        (
            '%d과목 — %s'
            % (len(left), ', '.join(course_rules.course_text(courses[n]) if n in courses else n for n in left))
            if left
            else '없음 — 전공필수 9과목을 모두 이수하게 됨'
        ),
        '앞 질문의 가정(%s)을 이어, 그때 남는 전공필수 과목이 무엇인지 묻는다' % state.text(),
        통과하면_채워지는_과목=', '.join(n for n in before if n not in left),
    )


def left_then(kg, user, sel, said, judged):
    """'(해외봉사 더하면 교양 몇 학점? >) 그럼 몇 학점 더 채워야 돼요?' — 앞에서 넣은 과목까지 셈한 모자란 학점을, 성적표만의 값과 함께 답에 넣는다."""
    q = said[-1]
    if (
        not is_judged(judged)
        or not re.search(
            r'(?:몇\s*학점|얼마|얼마나)\s*(?:이|나|를|을)?\s*(?:더|남|모자|부족|채)|(?:남은|모자란|부족한)\s*(?:학점|거|건)',
            q,
        )
        or re.search(r'지금|현재|영역|기초|균형|확대|잔여|자유|학기|과목', q)
        or len(flat(q)) > 24
    ):
        return user
    state = carried(kg, said, judged, sel)
    kind = _kind_asked(said[max(state.first - 1, 0) :]) if state else None
    if not kind or not (state.courses or state.unnamed):
        return user
    then = judged_then(kg, judged, state)
    row, now = (requirement_rows(x).get(kind[1]) for x in (then, judged[0]))
    if not row or not now or not was_judged(then):
        return user

    def short(r):
        return (
            '%s학점 더 필요(%s학점, 기준 %s)' % (number_text(r['부족']), _credits(r), r['기준'])
            if r.get('부족')
            else '더 채울 것 없음(%s학점, 기준 %s)' % (_credits(r), r['기준'])
        )

    return answer_with(
        user,
        '%s까지 넣었을 때 %s에서 더 들어야 하는 학점' % (state.text(), kind[0]),
        short(row),
        '앞에서 넣은 %s까지 셈하면 %s이 몇 학점 더 필요한지 묻는다. 넣은 값을 먼저 쓰고 성적표만의 값도 함께 쓴다'
        % (state.text(), kind[0]),
        성적표만으로는=short(now),
    )


_FINE_IF_FAILED = re.compile(
    r'(?:떨어져도|망해도|망쳐도|놓쳐도|포기해도|드랍해도|못\s*따도|안\s*들어도|(?<![A-Za-z])F\s*(?:여도|라도|받아도|나와도|떠도|맞아도))\s*(?:그냥\s*|졸업\s*|아무\s*)?(?:괜찮|상관|되|돼|된|문제|가능|졸업|지장)',
    re.I,
)


def fine_if_failed(kg, user, sel, said, judged):
    """'(현장실습1까지 치면 >) 지금 듣는 자유선택은 떨어져도 괜찮겠네요?' — 지금 듣는 그 구분의 과목(또는 이름을 말한 과목)만 떨어지고 나머지는 통과했을 때 모자란 요건이 생기는지를 답에 넣는다."""
    q = said[-1]
    if not is_judged(judged) or not _FINE_IF_FAILED.search(q) or re.search(r'친구|선배|보통', q):
        return user
    named = {c['name'] for c in course_rules.courses_named_or_short(kg, q)}
    m = re.search(r'자유\s*선택|자선|전공\s*필수|전필|전공\s*선택|전선|전공|교양', q)
    kind = {'자선': '자유선택', '전필': '전공필수', '전선': '전공선택'}.get(flat(m[0]), flat(m[0])) if m else None
    failing = [
        c
        for c in in_progress(judged)
        if (str(c.get('과목명')) in named if named else kind and kind in str(c.get('이수구분')))
    ]
    if not failing or not named and not re.search(r'지금|이번|듣는|수강', q):
        return user
    state = carried(kg, said[:-1], judged) if len(said) > 1 else Carried()
    if state is None:
        return user
    names = {str(c['과목명']) for c in failing}
    state.passing = True
    for name in names & set(state.courses):
        del state.courses[name]
    then, passed = judged_then(kg, judged, state, names), judged_then(kg, judged, state)
    if not was_judged(then):
        return user
    lack, anyway = lacking(then), lacking(passed)
    new = [x for x in lack if x not in anyway]
    who = ', '.join('%s(%s학점)' % (c['과목명'], number_text(c.get('학점') or 0)) for c in failing)
    given = '나머지 지금 듣는 과목을 모두 통과하고' + (
        ', 말씀하신 %s이 인정되면' % ', '.join(state.courses) if state.courses else ' 나면'
    )
    text = (
        '안 됨 — 새로 모자라게 되는 것: %s' % ', '.join(new)
        if new
        else '괜찮음 — %s 이 과목이 없어도 새로 모자라게 되는 요건은 없음(졸업 확정은 아님)' % given
    )
    more = {}
    if state.courses:
        record = judged_then(kg, judged, Carried(passing=True), names)
        gap = [x for x in lacking(record) if x not in lacking(judged_then(kg, judged, Carried(passing=True)))]
        if gap != new:
            more['위 답과 달라지는 때'] = (
                '성적표에 없는 %s이 끝내 인정되지 않는 때에만 %s. 인정되면 모자라지 않음'
                % (', '.join(state.courses), ', '.join(gap))
                if gap
                else '없음 — 말씀하신 과목이 인정되지 않아도 새로 모자라는 요건 없음'
            )
    _mark_excess(sel, then)
    whole = requirement_rows(then)
    more['그때의 학점'] = ', '.join(
        '%s %s(기준 %s)' % (name, whole[name].get('학생'), whole[name].get('기준'))
        for name in ('졸업학점', '졸업 잔여학점')
        if name in whole
    )
    more['이 과목과 관계없이 이미 모자란 것'] = ', '.join(x for x in anyway if x in lack) or None
    return answer_with(
        user,
        '지금 듣는 과목 가운데 %s만 떨어져도 되는지' % who,
        text,
        '%s이 떨어져도 졸업 요건에 문제가 없는지 묻는다' % who,
        **more
    )


# ── 앞에서 말한 과목 ──────────────────────────────

_TOOK = r'(?:들었|들엇|이수했|통과했|수강했)(?:나|어|었나|던가|지|냐|니|음|는지|는가)?'

_ASKS_TOOK = re.compile(
    r'^(?P<a>[가-힣A-Za-z0-9 ]{2,14}?)(?:은|는|도|을|를)?\s*(?:나|내가|제가|저|난|전)?\s*(?:이미\s*)?%s(?:요|더라)?[?？.~ㅋㅎ]*$'
    % _TOOK
)

_ASKS_SAME = re.compile(r'^(?:그럼|그러면|근데|그리고)?\s*(?P<a>[가-힣A-Za-z0-9]{2,10}?)(?:은|는|도)(?:요)?[?？.~]*$')


def _one_course(kg, word):
    courses = course_rules.courses_named_or_short(kg, word)
    return courses[0] if len(courses) == 1 else None


def _word_of_took(text):
    m = _ASKS_TOOK.match(str(text).strip())
    if re.search(r'언제|몇|뭐|뭘|무슨|어디|왜|누구|어떤|성적|학기|학년|학점', str(text)):
        return None
    return re.sub(r'(?:^|\s)(?:나|내가|제가|저|난|전|그럼|근데)(?=\s|$)', ' ', m['a']).strip() if m else None


def taken_or_not(kg, user, sel, said, judged):
    """'알고 나 들었나? > 그럼 소공은?' — 줄임말로 부른 과목을 이수했는지 답에 넣는다. 앞 질문이 이수했는지 물었으면 과목 이름만 바꾼 질문도 같은 것을 묻는 것으로 본다."""
    q = said[-1].strip()
    if not judged:
        return user
    word = _word_of_took(q)
    if not word and len(said) > 1:
        m = _ASKS_SAME.match(q)
        word = m['a'] if m and any(map(_word_of_took, said[-2:-1])) else None
        if not word and m and len(said) > 2 and _ASKS_SAME.match(said[-2].strip()) and _word_of_took(said[-3]):
            word = m['a']
    course = _one_course(kg, word) if word else None
    if not course:
        return user
    rows = [
        c
        for c in judged[1]
        if str(c.get('과목명')) == course['name'] or c.get('학수번호') == course['attrs'].get('code')
    ]
    listed = ', '.join('%s-%s학기 %s' % (c.get('년도'), c.get('학기'), letter_grade(c) or '지금 듣는 중') for c in rows)
    if course['name'] in passed_names(judged):
        text = '네, 이수함 — %s, %s학점' % (listed, number_text(rows[-1].get('학점') or 0))
    elif any(not letter_grade(c) for c in rows):
        text = '지금 듣는 중 — %s' % listed
    elif rows:
        text = '듣긴 했지만 학점을 얻지 못함 — %s' % listed
    else:
        text = '아니요 — 성적표에 이수 기록이 없음'
    return answer_with(
        user,
        '%s을 들었는지' % course['name'],
        text,
        '%s을 이수했는지 묻는다' % course['name'],
        이수구분='%s, 편성 %s' % (course_rules.kind_of(course), course_rules.opens_text(course)),
    )


def _asks_untaken_next(q):
    return bool(
        re.search(r'(?:[12]|다음|담|내년)\s*학기', q)
        and re.search(r'(?:안|못)\s*들은', q)
        and re.search(r'열리|열려|들을\s*수', q)
        and len(flat(q)) <= 30
    )


def untaken_next_term(kg, user, sel, said, judged):
    """'(알고 나 들었나? > 소공은?) 안 들은 거 그거 담학기에 열리긴 해?' — 앞에서 들었는지 물은 과목 가운데 이수하지 않은 것이 다음 학기에 열리는지를 답에 넣는다."""
    q = said[-1]
    m = re.search(r'([12])\s*학기|(?:다음|담|내년)\s*학기', q)
    if not judged or not m or not _asks_untaken_next(q):
        return user
    asked = []
    for i, text in enumerate(said[:-1][-4:]):
        word = _word_of_took(text) or (asked and (_ASKS_SAME.match(text.strip()) or {'a': None})['a'])
        course = _one_course(kg, word) if word else None
        if course and course not in asked:
            asked.append(course)
    had = passed_names(judged)
    left = [c for c in asked if c['name'] not in had]
    following = _next_term(judged)
    term = m[1] or (str(following[1]) if following else None)
    if not left or not term:
        return user
    when = '%s학기%s' % (term, '(%d-%d)' % following if following and not m[1] else '')
    return answer_with(
        user,
        '앞에서 물은 과목 가운데 듣지 않은 것(%s)이 다음 %s에 열리는지' % (', '.join(c['name'] for c in left), when),
        '; '.join(
            '%s은 %s — %s에 편성된 과목'
            % (c['name'], '열림' if term in course_rules.terms_of(c) else '열리지 않음', course_rules.opens_text(c))
            for c in left
        ),
        '듣지 않은 과목이 다음 학기(%s)에 열리는지 묻는다' % when,
    )


def kind_on_transcript(kg, user, sel, said, judged):
    """'(자료구조는 몇 학년 과목? >) 저 그거 들었는데 이수구분이 뭐로 되어 있어요?' — 그 과목이 이 학생의 성적표에 어떤 이수구분으로 적혀 있는지를 답에 넣는다. 다른 학과 학생도 자기 성적표에 적힌 것은 답한다."""
    q = said[-1]
    if (
        not judged
        or not re.search(r'이수\s*구분|(?:뭐|뭘|무엇|어떤\s*걸)\s*(?:로|으로)\s*(?:되어|돼|들어|잡혀|찍혀|쳐)', q)
        or not re.search(r'들었|들은|이수했|제\s*성적표|내\s*성적표', q)
    ):
        return user
    courses = course_rules.courses_named_or_short(kg, q)
    if not courses and len(said) > 1:
        courses = course_rules.courses_named_or_short(kg, said[-2])
    if len(courses) != 1:
        return user
    rows = [
        c
        for c in judged[1]
        if str(c.get('과목명')) == courses[0]['name'] or c.get('학수번호') == courses[0]['attrs'].get('code')
    ]
    if not rows:
        return user
    row = rows[-1]
    return answer_with(
        user,
        '성적표에 적힌 %s의 이수구분' % courses[0]['name'],
        '%s — %s-%s학기, %s학점, %s'
        % (
            row.get('이수구분'),
            row.get('년도'),
            row.get('학기'),
            number_text(row.get('학점') or 0),
            letter_grade(row) or '지금 듣는 중',
        ),
        '이 학생의 성적표에 %s이 어떤 이수구분으로 적혀 있는지 묻는다' % courses[0]['name'],
        컴퓨터공학과_편성표에서는=course_rules.kind_of(courses[0]),
    )


_KINDS = (
    ('전공필수', r'전공\s*필수|전필'),
    ('전공선택', r'전공\s*선택|전선'),
    ('자유선택', r'자유\s*선택|자선'),
    ('전공', r'전공'),
    ('교양', r'교양'),
)


_COUNTED_YET = re.compile(
    r'(?:들어가|들어갔|들어간|포함|잡혀|잡혔|잡힌|계산|반영|합쳐|합산|세어|셈|쳐\s*(?:주|줘|져|진)|인정)'
)
_TAKING_NOW = re.compile(r'듣는\s*중|듣고\s*있|수강\s*중|벌써|이미|아직|지금|이번\s*학기')
_SAME_FOR = re.compile(
    r'^(?:그럼|그러면|근데|그리고|아)?\s*(?P<a>[가-힣A-Za-z0-9 ]{2,14}?)(?:은|는|도|이랑|랑)?(?:요)?\s*(?:똑같아|똑같은|같아|마찬가지|그래|그런|그렇)?\S{0,4}[?？.~]*$'
)


def _asks_counted_yet(text):
    """'운체 지금 듣는 중인데 벌써 전필에 들어가 있어?' — 듣는 과목의 학점이 이미 셈에 들어갔는지 묻는가."""
    return bool(
        _COUNTED_YET.search(text)
        and _TAKING_NOW.search(text)
        and not re.search(r'면(?![제접])|통과|다음\s*학기|몇\s*학점|두\s*번|중복|재수강|다시|친구|선배|동기|후배|왜', text)
    )


def counted_yet(kg, user, sel, said, judged):
    """'운체 지금 듣는 중인데 벌써 전필에 들어가 있어? > 데통도?' — 성적이 나오기 전에는 학점으로 세지 않는다는 것을, 그 과목의 기록과 함께 답에 넣는다."""
    q = said[-1].strip()
    if not judged:
        return user
    courses = course_rules.courses_named_or_short(kg, q)
    if not _asks_counted_yet(q):
        follows = len(said) > 1 and len(flat(q)) <= 14 and _SAME_FOR.match(q)
        asked = [t for t in said[-3:-1] if _asks_counted_yet(t)]
        if not follows or not asked or len(said) > 2 and asked != [said[-2]] and not _SAME_FOR.match(said[-2].strip()):
            return user
    if not 1 <= len(courses) <= 4:
        return user
    taking = {str(c.get('과목명')): c for c in in_progress(judged)}
    passed = passed_names(judged)
    if not any(c['name'] in taking for c in courses) and _asks_counted_yet(q):
        return user
    parts = []
    for course in courses:
        name, kind = course['name'], course_rules.kind_of(course)
        if name in taking:
            row = taking[name]
            parts.append(
                '%s: 아직 들어가지 않음 — %s-%s학기에 듣는 중이라 성적이 없음. 통과하면 %s %s학점으로 셈'
                % (name, row.get('년도'), row.get('학기'), kind, number_text(row.get('학점') or 0))
            )
        elif name in passed:
            parts.append('%s: 이미 들어감 — 이수해서 %s %s학점으로 셈' % (name, kind, number_text(course_rules.credits_of(course))))
        elif any(str(c.get('과목명')) == name for c in judged[1]):
            parts.append('%s: 들어가지 않음 — 들었지만 학점을 얻지 못함' % name)
        else:
            parts.append('%s: 들어가지 않음 — 성적표에 이수 기록이 없음' % name)
    names = '·'.join(c['name'] for c in courses)
    return answer_with(
        user,
        '%s의 학점이 지금 셈에 들어가 있는지' % names,
        '. '.join(parts),
        '%s의 학점이 벌써 이수한 학점에 들어가 있는지 묻는다. 어떤 구분의 과목인지가 아니라 지금 들어가 있는지를 먼저 답한다' % names,
    )


def credits_had(kg, user, sel, said, judged):
    """'(2024학번이라 졸업 판정은 안 됨 →) 그럼 제가 딴 전공 학점이 몇인지만요' — 졸업 판정을 하지 않는 학생도, 성적표의 이수구분대로 더한 학점은 답에 넣는다."""
    q = said[-1]
    if (
        not judged
        or is_judged(judged)
        or not re.search(r'(?<![가-힣])(?:딴|들은|이수한|취득한|채운)\s', q)
        or not re.search(r'학점\S{0,3}\s*(?:이|은)?\s*(?:몇|얼마|총)|몇\s*학점', q)
        or re.search(r'남|모자|부족|더|해야|필요|기준|학기|학년|인정|졸업|친구|보통', q)
    ):
        return user
    kinds = [name for name, pattern in _KINDS if re.search(pattern, q)]
    if not kinds or len(kinds) > 2 or course_rules.courses_named_or_short(kg, q):
        return user
    kind, passed = kinds[0], {}
    for c in judged[1]:
        classification = str(c.get('이수구분') or '')
        if (
            kind in classification.partition('-')[0]
            and letter_grade(c)
            and str(c.get('과목명')) in passed_names(judged)
            and letter_grade(c) not in FAILED_GRADES
        ):
            passed[str(c['과목명'])] = c
    parts = {}
    for c in passed.values():
        name = str(c.get('이수구분')).partition('-')[0]
        parts[name] = parts.get(name, 0) + float(c.get('학점') or 0)
    return answer_with(
        user,
        '성적표에서 이미 딴 %s 학점' % kind,
        '%s학점%s'
        % (
            number_text(sum(parts.values())),
            ' — ' + ' + '.join('%s %s학점' % (k, number_text(v)) for k, v in parts.items()) if len(parts) > 1 else '',
        ),
        '졸업 판정이 아니라, 지금까지 딴 %s 학점이 몇 학점인지만 묻는다' % kind,
    )


_ONLY_THIS = re.compile(
    r'(전공\s*필수|전필|전공\s*선택|전선|졸논|졸업\s*논문)(?:만\s*(?:모자|부족|남|안\s*(?:채|찬|한)|못\s*채|빠)|\s*(?:뿐|하나(?:야|뿐|만|예요|죠|지)))'
)


def only_this_short(kg, user, sel, said, judged):
    """'전공은 전선만 모자란 건가요?' — 전공에서 모자란 것을 학점과 빠진 과목으로 나누어, 그것만 모자란지를 답에 넣는다."""
    q = said[-1]
    m = _ONLY_THIS.search(q)
    if (
        not is_judged(judged)
        or not m
        or not re.search(r'전공\s*(?:은|에서|에선|에서는|쪽)', q)
        or not re.match(r'전공\s*선택|전선', m[1])
    ):
        return user
    rows = requirement_rows(judged[0])
    elective, required = rows.get('전공선택 학점') or {}, rows.get('전공필수 학점') or {}
    left = missing_required(judged)
    if not elective.get('부족'):
        text = '아니요 — 전공선택은 이미 채움'
        if required.get('부족') or left:
            text += '. 전공에서 모자란 것은 전공필수: ' + ', '.join(left)
    elif required.get('부족'):
        text = '아니요 — 전공선택 %s학점과 전공필수 %s학점(%s)이 모자람' % (
            number_text(elective['부족']),
            number_text(required['부족']),
            ', '.join(left),
        )
    elif left:
        text = '학점으로는 네 — 전공필수 학점은 채웠고 전공선택 %s학점만 모자람. 다만 0학점인 %s은 아직 이수하지 않아 따로 이수해야 함' % (
            number_text(elective['부족']),
            ', '.join(left),
        )
    else:
        text = '네 — 전공필수는 모두 이수했고 전공선택 %s학점만 모자람' % number_text(elective['부족'])
    return answer_with(user, '전공에서 전공선택만 모자란지', text, '전공에서 모자란 것이 전공선택뿐인지 묻는다')


def low_grade_kept(kg, user, sel, said, judged):
    """'(D로 남은 과목 뭐뭐 있음 > 재수강 되나 >) 안 하면 졸업요건 못 채우는 거야?' — D를 받은 과목은 이미 이수한 것으로 세므로 재수강하지 않아도 요건이 그대로라고 답한다."""
    q, recent = said[-1], ' '.join(said[-4:])
    grades = re.search(r'(?<![A-Za-z])D(?:\+|0|제로|쁠)?(?![A-Za-z])|디쁠|디제로', recent)
    if (
        not is_judged(judged)
        or not grades
        or not re.search(r'재수강|재이수|다시\s*들', recent)
        or not re.search(r'안\s*(?:하면|해도|들으면|들어도)|냅두면|놔두면|그냥\s*두면|그대로\s*두', q)
        or not re.search(r'졸업|요건|문제|괜찮|상관|돼|되나', q)
        or course_rules.courses_named_or_short(kg, q)
    ):
        return user
    low = list(still_low(judged))
    if not low:
        return user
    return answer_with(
        user,
        'D를 받은 과목(%s)을 재수강하지 않으면 졸업요건을 채우지 못하는지' % ', '.join(low),
        '아니요 — D도 학점을 얻은 성적이라 이미 이수한 것으로 셈. 재수강하지 않아도 이 과목들의 학점과 요건은 그대로 인정됨',
        '성적이 낮은 과목을 재수강하지 않으면 그 때문에 졸업요건을 채우지 못하는지 묻는다',
        이_과목들과_관계없이_아직_모자란_것='; '.join(lacking(judged[0])) or None,
        자료에_없는_것='졸업에 필요한 평점 기준',
    )


def retake_allowed(kg, user, sel, said, judged):
    """'(D로 남은 과목은 …) 그런 것도 재수강 되나' — 재수강은 이수구분과 관계없이 할 수 있고 먼저 들은 기록은 지워진다고 답한다."""
    q = said[-1]
    if (
        not judged
        or not re.search(
            r'^(?:근데|그럼|그러면)?\s*(?:(?:그런|그|이런|이|저)\s*(?:거|것|과목|건|걸|두\s*개|둘)\S{0,3}\s*)?(?:다\s*|또\s*)?(?:(?:재수강|재이수)\S{0,3}\s*(?:되|돼|가능|할\s*수)|다시\s*들(?:을\s*수|어도\s*(?:되|돼)))',
            q,
        )
        or len(flat(q)) > 22
        or not re.search(r'(?<![A-Za-z])[A-D](?:\+|0)?(?![A-Za-z])|성적|학점\s*낮', ' '.join(said[-3:-1]))
    ):
        return user
    courses = [n for n in sel.get('가까운 답의 과목') or [] if n in passed_names(judged)][:6]
    return answer_with(
        user,
        '앞에서 말한 과목%s을 재수강할 수 있는지' % ('(%s)' % ', '.join(courses) if courses else ''),
        '재수강할 수 있음 — 재수강하면 먼저 들은 기록은 지워지고 학점은 한 번만 셈(학사담당자 확인)',
        '성적이 낮은 과목도 재수강이 되는지 묻는다',
        자료에_없는_것='몇 점까지 재수강할 수 있는지(성적 기준), 몇 번까지 되는지',
    )


# order.py가 이 차례로 부른다
RULES = (
    taken_or_not,
    untaken_next_term,
    kind_on_transcript,
    counted_yet,
    credits_had,
    only_this_short,
    low_grade_kept,
    retake_allowed,
    fine_if_failed,
    credits_then,
    required_then,
    left_then,
)
