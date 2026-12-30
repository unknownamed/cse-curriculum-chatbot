"""학생이 말한 학점의 셈. 다른 파일은 학점 규칙을 모두 이 모듈에서 부른다.

여기에 있는 것: 말한 학점의 비교 행(더 들은 뒤, 교양 상한), 물은 과목을 더 들었을 때, 남은 학점을 한 구분으로 채우기, 학기별 배분, 앞으로 들을 과목.
나눠 둔 것
- credit_left_rules: 기준까지, 졸업까지 남은 학점
- credit_excess_rules: 기준을 넘긴 학점이 쓰이는 곳
- credit_total_rules: 말한 학점으로 졸업되는지
- credit_follow_up_rules: 앞에서 말한 학점을 짧게 이어 묻는 질문"""

import re
from decimal import Decimal

from ..understanding import credit_observations, said_courses
from .credit_excess_rules import (
    OFFICE,
    ask_office,
    both_rest,
    cap_kept,
    excess,
    excess_ge,
    open_rest,
    over_ge,
    over_note,
    past_least,
    past_line,
    past_major,
    rest_facts,
    rest_rule,
    said_rest,
    wasted,
)
from .credit_follow_up_rules import (
    add_up,
    cap_both,
    fits,
    free_after,
    left_after,
    part_row,
    plan_more,
    rest_two,
    short,
    two_said,
)
from .credit_left_rules import said_left, told_only
from .credit_total_rules import breakdown, if_all_done, sure, unconfirmed, whole
from .shared import (
    USUAL,
    WITHIN,
    credit_cap,
    decimal_text,
    flat,
    number_or_zero,
    put_row,
    requirement_rows,
    to_json,
)

__all__ = [
    # 이 파일
    'ADDED',
    'AFTER',
    'CAPPED',
    'COUNT',
    'added',
    'after_rows',
    'cap_rows',
    'fill_with',
    'goes_on',
    'numbers_of',
    'said_apart',
    'spread',
    'supposed',
    'whole_left',
    # 남은 학점
    'said_left',
    'told_only',
    # 넘긴 학점
    'OFFICE',
    'ask_office',
    'both_rest',
    'cap_kept',
    'excess',
    'excess_ge',
    'open_rest',
    'over_ge',
    'over_note',
    'past_least',
    'past_line',
    'past_major',
    'rest_facts',
    'rest_rule',
    'said_rest',
    'wasted',
    # 졸업되는지
    'breakdown',
    'if_all_done',
    'sure',
    'unconfirmed',
    'whole',
    # 이어 묻는 질문
    'add_up',
    'cap_both',
    'fits',
    'free_after',
    'left_after',
    'part_row',
    'plan_more',
    'rest_two',
    'short',
    'two_said',
]

# 말한 학점의 비교 행

AFTER = '더 들은 뒤의 학점과 원문 기준 비교'

CAPPED = '교양 인정 상한을 적용한 학점'

COUNT = {
    '하나': 1,
    '한': 1,
    '둘': 2,
    '두': 2,
    '셋': 3,
    '세': 3,
    '넷': 4,
    '네': 4,
    '다섯': 5,
    '여섯': 6,
    '일곱': 7,
    '여덟': 8,
}

_MORE = re.compile(
    r'(\d+(?:\.\d+)?)\s*학점\s*(짜리|씩)?\s*(?:을|를|만|로|정도|쯤)?\s*(과목|수업)?\s*(?:을|를|만)?\s*(?:(하나|둘|셋|넷|다섯|여섯|일곱|여덟|한|두|세|네|몇|\d+)\s*(과목|개)?)?\s*(?:를|을|만|정도|쯤)?\s*더'
)


def after_rows(kg, rows, links, texts, heard=None):
    """'전공 60 들었는데 다음 학기에 9학점 더 들으면?' — 기준과 견준 행(rows)마다, 더 들은 뒤의 학점을 견준 행.
    links: 고르기가 학점과 요건을 이은 것, texts: 이 대화에서 학생이 한 말, heard: said_credits가 읽은 학점(있으면 이것을 쓴다)."""
    out = []
    for row in rows:
        if '기준 학점' not in row or '학생이 말한 학점' not in row:
            continue
        now, need = Decimal(row['학생이 말한 학점']), Decimal(row['기준 학점'])
        if heard:
            add = _planned(heard, row['요건'], now)
        else:
            add = _planned_by_links(kg, links, texts, row['요건'])
        if not add:
            continue
        gap = max(Decimal(0), need - now - add)
        out.append(
            {
                '확정한 것': AFTER,
                '요건': row['요건'],
                '지금 학점': row['학생이 말한 학점'],
                '더 들을 학점': decimal_text(add),
                '더한 뒤 학점': decimal_text(now + add),
                '기준 학점': row['기준 학점'],
                '기준 조건': row.get('기준 조건'),
                '기준 교육과정': row.get('기준 교육과정'),
                '결과': '충족' if not gap else '부족',
                '부족 학점': decimal_text(gap),
            }
        )
    return out


def _planned(heard, label, now):
    """said_credits가 읽은 말에서 이 요건에 더 들을 학점. 그 요건에서 이수한 학점이 now와 다르면 None."""
    from ..understanding.student_conditions import _AREA_LABEL

    area = next((a for a, name in _AREA_LABEL.items() if name == label), label)
    if dict((a, Decimal(v)) for a, v in heard['들음'] if v is not None).get(area) != now:
        return None
    plans = [(a, Decimal(v)) for a, v in heard['듣는'] + heard['들을']]
    add = sum((v for a, v in plans if area is None or a == area or WITHIN.get(a) == area), Decimal(0))
    goals = [Decimal(v) for a, v in heard['목표'] if v is not None and a == area]
    return max([add] + [goal - now for goal in goals])


def _planned_by_links(kg, links, texts, label):
    """고르기가 '가정'으로 이은 학점에서 이 요건에 더 들을 학점의 합. 이번 질문의 가정이 있으면 앞 질문의 가정은 더하지 않는다."""
    supposed_ = [
        x
        for x in links or []
        if isinstance(x, dict)
        and x.get('성격') == '가정'
        and x.get('요건') in kg.nodes
        and credit_observations.label(kg.nodes[x['요건']]) == label
    ]
    now = [x for x in supposed_ if texts and flat(x.get('숫자 원문') or '-') in flat(texts[-1])]
    credits = [_more_credits(texts, x.get('숫자 원문')) for x in now or supposed_]
    return sum(v for v in credits if v)


def _more_credits(texts, raw):
    """'교양 6학점 더' → 6, '3학점짜리 두 개 더' → 6. raw(고르기가 옮긴 숫자 원문)의 수와 같은 자리만 읽고, 없으면 None."""
    wanted = re.findall(r'\d+(?:\.\d+)?', str(raw))
    for text in reversed([str(x) for x in texts if x]):
        for m in _MORE.finditer(text):
            if not wanted or m.group(1) != wanted[-1]:
                continue
            credits, word = Decimal(m.group(1)), m.group(4)
            count = COUNT.get(word) or (int(word) if word and word.isdigit() else None)
            if word and not count:
                return None
            # '3학점 과목 두 개 더'는 6, '6학점 두 과목 더'는 두 과목을 합해 6
            return credits * (count or 1) if m.group(2) or credits <= 3 else credits
    return None


def cap_rows(kg, observations, selection):
    """말한 학점이 그 영역의 인정 상한을 넘으면(교양 45학점) 상한을 적용한 셈의 행. 고르기가 이미 상한 계산을 불렀으면 만들지 않는다."""
    from ..knowledge import evidence_expander

    cap = kg.by_role('credit_cap')
    if (
        credit_observations.basis(kg, selection)['kind'] != 'current'
        or not cap
        or (selection.get('slots') or {}).get('credits')
    ):
        return []
    credits, over = [], False
    for observed in observations:
        areas = (a for a in kg.sources(observed['requirement'], '요건') if kg.nodes[a]['kind'] == '영역')
        area, amount = next(areas, None), Decimal(observed['amount'])
        if area is None or amount % 1:
            continue
        credits.append({'area': area, 'amount': int(amount)})
        if cap in kg.targets(area, '요건') and amount > kg.nodes[cap]['attrs']['value']:
            over = True
    if not over:
        return []
    return [
        {'확정한 것': CAPPED, **row}
        for row in evidence_expander.credit_compare(kg, credits, list(selection.get('nodes') or []))
        if '교양 인정 상한' in row or '인정 학점 합계' in row
    ]


def numbers_of(rows):
    """답 검사에 넘길 값: after_rows와 cap_rows가 만든 행에 든 수."""
    return {
        Decimal(str(v))
        for row in rows
        if isinstance(row, dict) and row.get('확정한 것') in (AFTER, CAPPED)
        for v in row.values()
        if isinstance(v, (int, str)) and re.fullmatch(r'\d+(?:\.\d+)?', str(v))
    }


def said_apart(user):
    """'프로그램이 확정한 값'의 비교 행에서 서로 겹치지 않는 구분의 학점 {구분: 학점}. 총학점을 말했으면 그것만, 전공을 말했으면 그 안의 전공필수는 뺀다."""
    out = {}
    for row in (user or {}).get('프로그램이 확정한 값') or []:
        credits = str(row.get('학생이 말한 학점') or '') if isinstance(row, dict) else ''
        if re.fullmatch(r'\d+(?:\.\d+)?', credits):
            out.setdefault(re.sub(r'\s|학점|이수|합계', '', str(row.get('요건') or '')), Decimal(credits))
    total = next((part for part in out if part in ('졸업', '졸업소요', '총')), None)
    if total:
        return {total: out[total]}
    return {part: v for part, v in out.items() if WITHIN.get(part) not in out}


def whole_left(user, text):
    """졸업학점에서 말한 학점을 모두 뺀 값의 집합('교양 30, 전공 60 들었어요. 졸업까지 몇 학점?' → {130 − 90}). text: 졸업학점 기준이 적힌 글."""
    cap = re.search(
        r'교양[^.。|]{0,40}?(?:최대|까지)[^0-9]{0,12}(\d{2})\s*학점|(\d{2})\s*학점\s*까지[^.。|]{0,12}인정', text
    )
    cap = Decimal(cap[1] or cap[2]) if cap else None
    said = sum(min(v, cap) if part == '교양' and cap else v for part, v in said_apart(user).items())
    totals = {Decimal(m) for m in re.findall(r'졸업(?:소요)?학점[^0-9]{0,40}?(\d{3})(?!\d)', text)}
    return {total - said for total in totals if said and total > said}


# 물은 과목을 더 들었을 때

ADDED = '말한 학점에 물은 과목을 더 들었을 때'

_THEN = re.compile(
    r'(?:들으면|들어도|이수하면|이수해도|수강하면|신청하면|마치면|따면|채우면|(?:들을|이수할|수강할)\s*(?:경우|때)|(?:들었|이수했|수강했)을\s*(?:경우|때)|들으려|들을\s*건데|들을\s*예정)'
)


def added(kg, note, sel):
    """'지금 교양이 41학점인데 컴퓨터언어를 더 들으면 졸업학점에 추가로 잡히는 건 얼마죠?' — 말한 학점에 그 과목을 더한 값과 졸업학점에 새로 들어가는 몫."""
    codes = list(dict.fromkeys(c for c in sel.get('courses') or [] if c in kg.courses))
    if '이수 내역' in note or not 1 <= len(codes) <= 3 or not _THEN.search(str(note.get('질문') or '')):
        return note
    courses = [kg.courses[c] for c in codes]
    parts = {c['attrs'].get('part') for c in courses}
    credits = [c['attrs'].get('credits') for c in courses]
    if len(parts) != 1 or not parts <= {'교양', '전공'} or any(x is None for x in credits):
        return note
    part = parts.pop()
    compared = [
        r
        for r in note.get('프로그램이 확정한 값') or []
        if isinstance(r, dict) and r.get('요건') == part and '학생이 말한 학점' in r
    ]
    said = _credits_said(note, part, compared)
    if said is None:
        return note
    now, plus = Decimal(str(said)), sum(Decimal(str(x)) for x in credits)
    after = now + plus

    def text(value):
        return decimal_text(value) + '학점'

    row = {
        '계산': ADDED,
        '과목': ', '.join('%s %s학점' % (c['name'], c['attrs']['credits']) for c in courses),
        '지금 %s' % part: text(now),
        '더 들은 뒤 %s' % part: text(after),
    }
    if part == '교양' and kg.by_role('credit_cap'):
        cap = Decimal(str(credit_cap(kg)))
        new = min(after, cap) - min(now, cap)
        row['교양 인정 상한'] = text(cap)
        row['졸업학점에 새로 들어가는 학점'] = text(new)
        if new < plus:
            row['상한을 넘어 졸업학점에 들어가지 않는 학점(총 취득학점에는 들어감)'] = text(plus - new)
    least = next((r['기준 학점'] for r in compared if r.get('기준 학점') not in (None, '')), None)
    if least is not None:
        gap = max(Decimal(0), Decimal(str(least)) - after)
        row['%s 기준 %s학점까지' % (part, least)] = '%s 부족' % text(gap) if gap else '충족'
    return put_row(note, row)


def _credits_said(note, part, compared):
    """이 구분에서 지금까지 이수했다고 말한 학점. 상한 계산, 비교 행, 영역 계산 차례로 찾고 없으면 None."""
    calculated = [r for r in note.get('계산') or [] if isinstance(r, dict)]
    found = [r['입력 교양 학점'] for r in calculated if part == '교양' and '입력 교양 학점' in r][:1]
    found += [r['학생이 말한 학점'] for r in compared][:1]
    found += [r['입력 학점'] for r in calculated if r.get('영역') == part and '입력 학점' in r][:1]
    return next((x for x in found if x is not None), None)


def supposed(kg, said, names):
    """앞으로 들을 과목의 이름: 이번 말의 '~ 들으면'·'~ 하나만 더 들으면'·'~으로 메꿔도'와, 바로 앞 말에서 더 듣겠다고 하고 '그럼 남는 …'으로 이은 과목."""
    q = str(said[-1])
    now = said_courses.supposed(kg, q, names)
    if not now and re.search(
        r'까지|되면|끝나면|들으면|통과|패스', q
    ):  # '소공이랑 디비는 이번 학기에 듣는 중이에요. 그것까지 되면요?'
        on = re.search(r'(?:^|[,.!?\n])\s*(?P<x>[^,.!?\n]{2,40}?)\s*(?:듣는\s*중|듣고\s*있|수강\s*중)', q)
        got = said_courses._items(kg, on['x']) if on else None
        now = [n for n in got or [] if n not in names]
    if not now:
        m = re.search(
            r'(?P<x>[^,.!?\s]{2,20}(?:\s+[^,.!?\s]{2,20}){0,2}?)\s*(?:으로|로)\s*(?:메꾸|메꿔|메우|메워|채우|채워|때우|때워|떼우|떼워)',
            q,
        )
        for k in range(3) if m else ():
            w = ' '.join(m['x'].split()[k:])
            got = said_courses._items(kg, w) if w else None
            if got:
                now = [n for n in got if n not in names]
                break
    if (
        now
        and len(said) > 1
        and (
            re.match(r'\s*(?:그럼|그러면|거기에|남는|나머지|그러고)', q)
            or re.search(r'까지|도\s*(?:들|이수|하|추가)', q)
        )
    ):
        now = [*[n for n in said_courses.supposed(kg, str(said[-2]), names) if n not in now], *now]
    return now


def goes_on(kg, said, names):
    """'(균형교양 몇 학점 남아?) 통계학 들으면?' — 남은 것을 물은 말에 짧게 이은 가정인가."""
    return (
        len(said) > 1
        and len(flat(said[-1])) <= 24
        and bool(said_courses._LEFT.search(str(said[-2])) or re.search(r'채운|찼|차나|충족|만족', str(said[-2])))
        and bool(supposed(kg, said, names))
    )


# 남은 졸업학점을 한 구분으로 채우기


def fill_with(kg, judged, kind):
    """'남은 학점 전공으로만 채워도 돼?' — 성적표에 그만큼 더 넣어 다시 판정한 결과의 줄. kind: 전공·교양·자유선택."""
    result, courses = judged
    rows = requirement_rows(result)
    total = rows.get('졸업학점') or {}
    left = total.get('부족') or 0
    if result.get('결론') == '판정하지 않음':
        return None
    asked = '졸업까지 남은 학점을 %s으로 채울 수 있는지' % kind
    if not left:
        return {'계산': asked, '답': '졸업학점 %s은 이미 채움 — 남은 학점이 없음' % total.get('기준')}
    n = number_or_zero
    cap, had = float(credit_cap(kg)), float(result['학점 합계']['교양 이수'])
    room = max(0, cap - had)
    add = min(left, room) if kind == '교양' else left
    after = _rows_with_more(kg, result, courses, kind, add) if add else rows
    still = (after.get('졸업학점') or {}).get('부족') or 0
    if kind == '교양' and not room:
        text = '안 됨 — 교양은 %s학점까지만 졸업학점에 인정되는데 이미 %s학점을 이수해, 교양을 더 들어도 졸업학점이 늘지 않음. 남은 %s학점은 전공이나 자유선택으로 채워야 함' % (
            n(cap),
            n(had),
            n(left),
        )
    elif still:
        text = '일부만 됨 — 졸업까지 %s학점이 남았는데 교양은 %s학점까지만 인정되어 %s학점만 더 셀 수 있음. 나머지 %s학점은 전공이나 자유선택으로 채워야 함' % (
            n(left),
            n(cap),
            n(add),
            n(still),
        )
    else:
        text = '됨 — 졸업까지 남은 %s학점을 %s 과목으로 들으면 졸업학점 %s을 채움' % (n(left), kind, total.get('기준'))
    row = {'계산': asked, '답': text + ('' if kind == '자유선택' else '. ' + USUAL)}
    others = [name for name, r in after.items() if r.get('결과') == '부족' and name != '졸업학점']
    if others:
        row['졸업학점과 별도로 아직 모자란 요건'] = others
    return row


def _rows_with_more(kg, result, courses, kind, credits):
    """성적표에 이 구분의 학점을 더 넣어 다시 판정한 요건별 줄."""
    from ..graduation import judging

    classification = {'전공': '전공선택', '교양': '확대교양', '자유선택': '자유선택'}[kind]
    supposed_course = {
        '년도': None,
        '학기': None,
        '이수구분': classification,
        '학수번호': '(가정)0',
        '과목명': '(가정) ' + classification,
        '학점': credits,
        '성적': 'P',
    }
    state = {
        'department': None,
        'admission_year': (result.get('범위') or {}).get('입학연도'),
        'courses': [*courses, supposed_course],
        'wagle_summary': {},
    }
    return requirement_rows(judging.judge(kg, state))


# 학기별 배분

_WHEN = re.compile(r'(?:몇|어느|무슨|어떤)\s*(?:학년|학기)|언제|(?:학년|학기)\s*(?:별|마다)')

_PLAN = (
    ('심화전공', r'심화\s*전공', '전공 / 심화 전공 / 전공선택'),
    ('최소전공 전공선택', r'최소\s*전공', '전공 / 최소 전공 / 전공선택'),
    ('기초교양', r'기초\s*교양|기교', '교양 / 기초교양'),
    ('균형교양', r'균형\s*교양|균교', '교양 / 균형교양'),
    ('교양 잔여학점', r'교양\s*잔여', '교양 / 잔여학점'),
    ('졸업 잔여학점', r'졸업\s*잔여|졸잔|자유\s*선택|자선', '졸업잔여학점'),
)


def spread(kg, note, sel):
    """'심화전공 33학점은 몇 학년 때 들으라고 돼 있어?' — 고르기가 학기별 배분표(16쪽)를 고르지 않았으면, 그 구분을 배분한 학기를 준다."""
    question = str(note.get('질문') or '')
    if (
        'I.TERM_PLAN' in (sel.get('nodes') or [])
        or 'I.TERM_PLAN' not in kg.nodes
        or sel.get('courses')
        or sel.get('route') not in ('LOOKUP', 'PERSONAL', 'NO_EVIDENCE')
        or not _WHEN.search(question)
        or re.search(r'과목\s*(?:은|이|들|중|목록)|(?:무슨|어떤)\s*과목|열리|열려|개설|편성|바꿀|신청|까지', question)
    ):
        return note
    year = str(kg.curriculum['연도'])
    if str((sel.get('slots') or {}).get('admission_year') or year) != year:
        return note
    asked = [(name, label) for name, pattern, label in _PLAN if re.search(pattern, question)]
    rows = {r['label']: r['values'] for r in kg.nodes['I.TERM_PLAN'].get('member_rows') or []}
    if len(asked) != 1 or asked[0][1] not in rows:
        return note
    name, label = asked[0]
    head = '배분 계획 '
    terms = {k[len(head) :]: v for k, v in rows[label].items() if k.startswith(head) and v}
    if not terms:
        return note
    return put_row(
        note,
        {
            '계산': '16쪽 학년·학기별 학점 배분표에서 %s을 이수하도록 배분한 학기' % name,
            '답': '%s (모두 %s학점). 표의 배분 계획이고, 그 학기에 꼭 이수해야 한다는 규정은 아님'
            % (', '.join('%s %s학점' % (k, to_json(v)) for k, v in terms.items()), to_json(sum(terms.values()))),
        },
    )
