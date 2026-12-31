"""본인 질문에 쓰는 값을 성적표와 판정 결과(judging.judge)로 계산한다. 모델 없음.

table은 본인 값표 전체(요건마다의 결과, 과목 목록, 지금 듣는 과목 …)를, _suppose는 '캡스톤 들으면?'·'이거 철회하면?'처럼
과목이나 학점을 더하고 뺀 값을, after_pass·drop_each는 지금 듣는 과목을 모두(또는 하나만 빼고) 통과했을 때의 값을 낸다.
counted·_picked·_total·must_take는 graduation의 다른 파일들이 함께 쓰는 셈이다.
세는 기준은 판정과 같다: 취득한 과목만, 같은 학수번호는 마지막 하나만. 판정이 정하지 않은 것은 여기서도 정하지 않고,
판정하지 않는 학생(다른 학번 등)에게는 과목과 학점의 합만 주고 기준과 견주지 않는다."""

import copy
import re
import unicodedata
from typing import NamedTuple

from . import judging
from .situation import PASSING

# 고르기가 '물은 것'에 쓰는 연산과, 판정의 요건 이름 밖에서 더 고를 수 있는 항목
OPS = (
    '전체 판정',
    '충족 여부',
    '학점',
    '과목 수',
    '과목 목록',
    '이수 여부',
    '부족한 것',
    '기준보다 넘은 것',
    '확인 못 한 것',
    '가정',
)
EXTRA_ITEMS = ('확대교양', '과목', '전체')
_ITEMS = {}

# 값표의 칸 이름
TABLE_HEAD = (
    '이 표는 학생이 화면에 넣은 지금 이수 내역으로 프로그램이 계산한 값이다. 앞 대화에 나온 값과 다르면 이 표의 값이 지금 값이다. '
    '판정은 학생이 넣은 이수 내역이 맞다는 전제의 결과다.'
)
TALLY_KEY = '여러 기준으로 센 값(학점에 든 과목 기준)'
WHO_KEY = '학생(이수 내역에 적힌 학번·학과)'
GPA_KEY = '와글이 보여 준 평점(다시 계산하지 않은 값, 졸업에 필요한 평점은 원문이 정하지 않음)'
PASS_ALL_KEY = '성적이 아직 없는 과목을 모두 통과했을 때'
NOW_KEY = '수강 중인 과목(성적이 아직 없음, 학점에 넣지 않음)'
FAILED_KEY = '학점을 얻지 못한 과목(F·W 등, 학점에 넣지 않음)'
OUTSIDE_KEY = '전공이 아닌 이수구분으로 이수한 컴퓨터공학과 편성표 전공 과목'


def items(kg):
    """고르기가 고를 수 있는 항목 이름들: 판정에 나오는 요건 이름(빈 성적표를 판정해 얻음)과 EXTRA_ITEMS. 그래프마다 한 번 셈한다."""
    key = getattr(kg, 'sha256', id(kg))
    if key not in _ITEMS:
        current = kg.nodes[kg.by_role('current_students')]['attrs']['admission_year']
        empty = {'department': '컴퓨터공학과', 'admission_year': current, 'courses': [], 'wagle_summary': {}}
        names = [x['요건'] for x in judging.judge(kg, empty, None).get('요건별') or []]
        _ITEMS[key] = tuple(dict.fromkeys(names + list(EXTRA_ITEMS)))
    return _ITEMS[key]


# ── 과목 고르고 세기 ──


def _n(s):
    """이름을 견줄 때 쓰는 꼴. 성적표에서 읽은 글은 '대학영어Ⅰ'이 '대학영어I'가 되므로 두 쪽을 같은 꼴로 맞춘다."""
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', str(s or ''))).casefold()


def _num(text):
    """글에 처음 나오는 수. '78학점 이상' → 78.0, 없으면 None."""
    m = re.search(r'(\d+(?:\.\d+)?)', str(text or ''))
    return float(m.group(1)) if m else None


def _code(c):
    return c.get('학수번호') or c.get('과목명')


def _no_grade(c):
    """성적이 아직 없는(지금 듣는) 과목인가."""
    return not (c.get('성적') or '').strip()


def _all_passed(courses):
    """지금 듣는 과목을 모두 통과했다고 볼 때의 과목들. F·W처럼 성적이 있는 과목은 그대로."""
    return [dict(c, 성적='P') if _no_grade(c) else c for c in courses]


def counted(courses):
    """학점에 넣는 과목들: 취득한 과목, 같은 학수번호는 마지막 하나. 0학점 과목은 여러 번 이수한 것도 모두 남긴다(심층상담의 횟수)."""
    last, zero = {}, []
    for c in courses:
        if (c.get('성적') or '').upper() not in judging.PASS_GRADES:
            continue
        if not c.get('학점'):
            zero.append(c)
        last[_code(c)] = c
    seen = {id(c) for c in last.values()}
    return list(last.values()) + [c for c in zero if id(c) not in seen]


def _area(item):
    """항목 이름 → 과목이 거기에 드는지 보는 함수(큰 구분, 작은 구분, 세부 영역). 항목이 없으면 전체."""
    if item in ('전체', '졸업학점', '과목', None):
        return lambda big, small, sub: big in ('교양', '전공', '자유선택')
    if item in ('교양 학점', '교양 잔여학점', '교양 인정 상한'):
        return lambda big, small, sub: big == '교양'
    if item == '기초교양 학점':
        return lambda big, small, sub: small == '기초교양'
    if item in ('균형교양 학점', '균형교양 영역'):
        return lambda big, small, sub: small == '균형교양'
    if item == '확대교양':
        return lambda big, small, sub: small == '확대교양'
    if item == '전공 학점':
        return lambda big, small, sub: big == '전공'
    if item in ('전공필수 학점', '전공필수 과목'):
        return lambda big, small, sub: small == '전공필수'
    if item == '전공선택 학점':
        return lambda big, small, sub: small == '전공선택'
    if item == '졸업 잔여학점':
        return lambda big, small, sub: big == '자유선택'
    # 남은 것은 기초교양의 영역: 미래설계·AI융합기초·열린사고와표현·글로벌의사소통
    return lambda big, small, sub: small == '기초교양' and _n(sub) == _n(item)


def _picked(courses, item):
    """그 항목에 드는, 학점에 넣는 과목들."""
    belongs = _area(item)
    return [c for c in counted(courses) if belongs(*judging._cat(c.get('이수구분')), judging._sub(c.get('이수구분')))]


def _total(result, item):
    """판정의 학점 합계에서 그 항목의 (칸 이름, 학점). 없으면 (None, None)."""
    sums = result.get('학점 합계') or {}
    key = {
        '졸업학점': '인정 학점',
        '교양 학점': '교양 이수',
        '교양 잔여학점': '교양 인정',
        '기초교양 학점': '기초교양',
        '균형교양 학점': '균형교양',
        '균형교양 영역': '균형교양',
        '전공 학점': '전공',
        '전공필수 학점': '전공필수',
        '전공필수 과목': '전공필수',
        '전공선택 학점': '전공선택',
        '졸업 잔여학점': '자유선택',
        '확대교양': '확대교양',
    }.get(item)
    return (key, sums[key]) if key in sums else (None, None)


def _count(cs):
    """과목 수. 같은 과목을 여러 번 들었으면 한 과목."""
    return len({_code(c) for c in cs})


def _credits(cs):
    return judging._num(sum(c.get('학점') or 0 for c in cs))


def _split(cs):
    """과목들 → {구분: [과목]}. 교양·전공은 큰 구분과 작은 구분에 모두 든다. 있는 구분만."""
    out = {}
    for c in cs:
        for k in dict.fromkeys(x for x in judging._cat(c.get('이수구분')) if x):
            out.setdefault(k, []).append(c)
    return out


def _smallest_kind(c):
    """'전공필수'처럼 가장 작은 구분의 이름."""
    big, small = judging._cat(c.get('이수구분'))
    return small or big or '구분 없음'


def _term(c):
    """'2026-1'. 연도나 학기가 없으면 있는 것만."""
    return '-'.join(str(x) for x in (c.get('년도'), c.get('학기')) if x not in (None, ''))


def retaken(courses):
    """다시 이수한 과목의 이름들: 취득한 과목 가운데 앞에도 취득하거나 F를 받은 기록이 있는 것. W나 성적 없음은 앞 기록으로 세지 않는다."""
    seen, out = set(), []
    for c in courses:
        grade = (c.get('성적') or '').upper()
        if not c.get('학점'):
            continue
        if grade in judging.PASS_GRADES and _code(c) in seen:
            out.append(c.get('과목명'))
        if grade in judging.PASS_GRADES or grade in judging.FAIL_GRADES:
            seen.add(_code(c))
    return sorted(dict.fromkeys(out))


# ── 편성표와 견주기 ──


def outside_major(kg, courses, full=True):
    """전공이 아닌 이수구분으로 이수한 컴퓨터공학과 편성표 전공 과목(학수번호와 과목명이 모두 편성표와 같은 것)."""
    listed = judging.Rules(kg).course_by_code
    out = []
    for c in counted(courses):
        node = listed.get(c.get('학수번호'))
        if not node or _n(node['name']) != _n(c.get('과목명')):
            continue
        kind = node['attrs'].get('classification')
        if judging._cat(c.get('이수구분'))[0] != '전공' and judging._cat(kind)[0] == '전공':
            out.append(dict(_line(c, full), 편성표=kind, 성적표=c.get('이수구분')))
    return out


def _not_listed(kg, courses):
    """전공으로 적혀 있지만 학수번호도 이름도 컴퓨터공학과 편성표에 없는 과목(다른 학과의 전공)."""
    listed = judging.Rules(kg).course_by_code
    names = {_n(n['name']) for n in kg.courses.values()}
    return [
        c
        for c in counted(courses)
        if judging._cat(c.get('이수구분'))[0] == '전공'
        and c.get('학수번호') not in listed
        and _n(c.get('과목명')) not in names
    ]


def must_take(kg, c):
    """학점을 얻지 못한 과목을 꼭 그 과목으로 다시 이수해야 하는지의 글('F 받은 거 다시 들어야 해?').
    원문의 '필수 이수' 묶음으로 정한다: 모두 이수하는 묶음이면 그 과목, 골라 듣는 묶음이면 묶음의 다른 과목도 된다."""
    rules = judging.Rules(kg)
    code, required = c.get('학수번호'), rules.a('전공필수')
    basic_areas = kg.targets(rules.a('기초교양'), '구성')
    for area in [required] + basic_areas:
        for course_set in kg.targets(area, '필수 이수')[:1]:
            members = rules.members(course_set)
            if code not in [m['attrs']['code'] for m in members]:
                continue
            if area == required:
                return '졸업하려면 이 과목을 이수해야 함(전공필수 %d과목은 모두 이수)' % len(members)
            if kg.nodes[course_set]['attrs'].get('choose') == '모두':
                return '졸업하려면 이 과목을 이수해야 함(%s 지정 과목)' % kg.nodes[area]['name']
            return '꼭 이 과목이어야 하는 것은 아님(%s: %s 가운데 1과목)' % (
                kg.nodes[area]['name'],
                ', '.join(m['name'] for m in members),
            )
    # 기초교양 영역의 과목인데 그 영역의 '필수 이수' 묶음에는 없는 것(계열 입문 과목·유학생 대상 과목)
    home = rules.course_area.get(code)
    sets = kg.targets(home, '필수 이수') if home in basic_areas else []
    if sets:
        role = _role_in_area(kg, sets[0], c.get('과목명') or (rules.course_by_code.get(code) or {}).get('name'))
        return '꼭 이 과목이어야 하는 것은 아님(%s: %s 가운데 1과목%s)' % (
            kg.nodes[home]['name'],
            ', '.join(m['name'] for m in rules.members(sets[0])),
            '. 이 과목은 %s' % role if role else '이고 이 과목은 거기에 없음',
        )
    big, small = judging._cat(c.get('이수구분'))
    return '꼭 이 과목이어야 하는 것은 아님(%s: %s다른 과목으로도 채울 수 있음)' % (
        small or big or c.get('이수구분') or '이수구분 표시 없음',
        '같은 영역의 ' if small == '균형교양' else '',
    )


def _role_in_area(kg, course_set, name):
    """묶음에 딸린 규정이 이 과목을 선택 대상으로 적었으면 그 설명."""
    for rule in kg.sources(course_set, '대안') + kg.targets(course_set, '세부 규정'):
        for claim in kg.claims.get(rule, []):
            if claim.get('관계') == '선택 대상' and _n(name) in [_n(v) for v in claim.get('값') or []]:
                return claim['세부']
    return None


# ── 지금 듣는 과목을 통과했을 때 ──


def _transcript(state):
    return judging.view(state['transcript'])


def _jolup(state):
    """졸업학점조회 화면에서 읽은 값. 없으면 None."""
    return state.get('jolup') if isinstance(state.get('jolup'), dict) else None


def _judge_courses(kg, state, courses):
    return judging.judge(kg, dict(_transcript(state), courses=courses), _jolup(state))


def after_pass(kg, state, result, courses):
    """지금 듣는 과목을 모두 통과했다고 볼 때의 (판정, 과목들). 듣는 과목이 없으면 None."""
    if not any(_no_grade(c) for c in courses):
        return None
    after = _all_passed(courses)
    return _judge_courses(kg, state, after), after


def drop_each(kg, state, courses):
    """'이번에 듣는 거 하나 철회하면?'·'빼도 되는 거 있어?' — 지금 듣는 과목을 하나씩 빼고 나머지를 모두 통과했을 때 새로 모자라게 되는 것."""
    taking = [i for i, c in enumerate(courses) if _no_grade(c)]
    if not 1 <= len(taking) <= 12:
        return None

    def lacks_without(skipped):
        rest = [c for i, c in enumerate(courses) if i != skipped]
        return _lacks(_judge_courses(kg, state, _all_passed(rest)))

    (base, base_missing), free, needed = lacks_without(None), [], {}
    for i in taking:
        lacks, missing = lacks_without(i)
        more = {k: v for k, v in lacks.items() if k not in base or (v or 0) > (base[k] or 0)}
        new_missing = sorted(missing - base_missing)
        if not more and not new_missing:
            free.append(courses[i]['과목명'])
            continue
        texts = ['%s%s' % (k, ' %s학점 부족' % judging._num(v) if v else ' 부족') for k, v in more.items()]
        if new_missing:
            texts.append('빠지게 되는 필수 과목·영역: ' + ', '.join(new_missing))
        needed[courses[i]['과목명']] = ', '.join(texts)
    out = {'빼도 새로 모자라게 되는 요건이 없는 과목': free or '없음', '빼면 모자라게 되는 과목': needed or '없음'}
    if base:
        out['모두 통과해도 이미 모자란 요건'] = list(base)
    return {'지금 듣는 과목을 하나만 빼고 나머지는 모두 통과했을 때(프로그램 계산)': out}


def _lacks(result):
    """판정에서 모자란 것 → ({요건: 부족한 학점}, 빠진 과목·영역의 이름들). 0학점이어도 빠지는 전공필수·영역은 이름으로 안다."""
    from .compact_table import least

    rows = result.get('요건별') or []
    short = [r for r in rows if r['결과'] == '부족']
    lacks = {r['요건']: r.get('부족') for r in short}
    lacks.update({r['요건'] + '(자유선택만 세면)': least(r) for r in rows if r['결과'] != '부족' and least(r)})
    return lacks, {name for r in short for k in ('빠진 과목', '빠진 영역') for name in r.get(k) or []}


def _pass_all(kg, state, result, courses):
    """지금 듣는 과목을 모두 통과했을 때의 과목 수와 학점(전체와 구분마다). 듣는 과목이 없으면 None.
    판정하는 학생이면 다시 판정한 인정 학점·결론·요건별 결과도 준다."""
    if not any(_no_grade(c) for c in courses):
        return None
    after = _all_passed(courses)
    passed = counted(after)
    out = {k: {'과목 수': _count(cs), '학점 합': _credits(cs)} for k, cs in {'전체': passed, **_split(passed)}.items()}
    if result.get('결론') != '판정하지 않음':
        judged = _judge_courses(kg, state, after)
        out['총 인정 학점'] = judged['학점 합계']['인정 학점']
        out['결론'] = judged['결론']
        out['요건별'] = [_missing_credits(kg, _shown(r)) for r in judged.get('요건별') or []]
    return out


# ── 과목이나 학점을 더하고 뺀 가정: '캡스톤 들으면 전공 다 채워져?' ──

# 학점만 말한 가정을 어느 이수구분으로 더하는가
_KIND_OF_ITEM = {
    '교양 학점': '확대교양',
    '교양 잔여학점': '확대교양',
    '확대교양': '확대교양',
    '기초교양 학점': '기초교양',
    '균형교양 학점': '균형교양',
    '전공 학점': '전공선택',
    '전공선택 학점': '전공선택',
    '전공필수 학점': '전공필수',
    '졸업 잔여학점': '자유선택',
    '졸업학점': '자유선택',
}
_COUNT = {'한': 1, '하나': 1, '두': 2, '둘': 2, '세': 3, '셋': 3, '네': 4, '넷': 4}


class _Listed(NamedTuple):
    """편성표의 과목."""

    code: str
    name: str
    credits: object
    kind: str


def match_course(kg, mention, courses):
    """학생이 쓴 과목 이름 → (성적표의 과목들, 편성표의 과목들 [_Listed], 이은 방식)."""
    from ..understanding.confirmation import resolve_name

    hit = resolve_name(kg, mention) if mention else {'종류': None, '대상': []}
    if mention and not hit.get('대상'):  # 로마숫자가 영문 글자로 적힌 이름('대학영어I')은 숫자로 바꿔 한 번 더 찾는다
        hit = resolve_name(
            kg,
            re.sub(
                r'(?<=[가-힣])\s*(I{1,3})(?![A-Za-z])',
                lambda m: str(len(m[1])),
                unicodedata.normalize('NFKC', str(mention)),
            ),
        )
    listed = []
    if hit.get('종류') == '과목':
        for code in hit['대상']:
            node = kg.courses.get(code) or {}
            attrs = node.get('attrs') or {}
            listed.append(
                _Listed(attrs.get('code') or code, node.get('name'), attrs.get('credits'), attrs.get('classification'))
            )
    codes = {x.code for x in listed} | {code for code in hit.get('대상') or [] if isinstance(code, str)}
    names = {_n(x.name) for x in listed if x.name} | ({_n(mention)} if mention else set())
    by_name = [c for c in courses if _n(c.get('과목명')) in names]
    if by_name:  # 학수번호는 같고 과목명이 다른 행보다 과목명이 맞는 행이 먼저다
        return by_name, listed, hit.get('방식')
    # 번호가 같아도 이름이 편성표의 다른 과목이면 다른 과목이다. 아니면 표기만 다른 같은 과목으로 본다
    other_names = {_n(c.get('name')) for c in kg.courses.values()} - names
    by_code = [
        dict(c, 과목명_다름=True) if _n(c.get('과목명')) in other_names else c
        for c in courses
        if c.get('학수번호') in codes
    ]
    return by_code, listed, hit.get('방식')


def _area_said(kg, mention):
    """과목이 아니라 교양 영역으로 말한 가정('인문예술 3학점짜리 하나') → (이수구분, 최소 학점, 최대 학점). 영역 하나로 정해지지 않으면 None.
    학점을 말하지 않았으면 그 영역 과목의 최소·최대 학점이다."""
    from ..understanding.confirmation import resolve_name

    rules, areas = judging.Rules(kg), {}
    for big in ('기초교양', '균형교양', '확대교양'):
        for area in kg.targets(rules.a(big), '구성'):
            credits = sorted(
                {
                    n['attrs']['credits']
                    for code, n in kg.courses.items()
                    if n['attrs'].get('credits')
                    and (rules.course_area.get(n['attrs'].get('code')) or rules.course_area.get(code)) == area
                }
            )
            if credits:
                areas[area] = ('%s-%s' % (big, kg.nodes[area]['name']), credits[0], credits[-1])
    hit = resolve_name(kg, mention)
    found = [areas[x] for x in hit.get('대상') or [] if x in areas] if hit.get('종류') == '항목' else []
    if not found:
        words = {_n(w) for w in re.split(r'[\s,/·]+', str(mention))} | {_n(mention)}
        found = [v for area, v in areas.items() if _n(kg.nodes[area]['name']) in words]
    if len(found) != 1:
        return None
    kind, low, high = found[0]
    said = re.search(r'(\d+(?:\.\d+)?)\s*학점', str(mention))
    many = re.search(r'(\d+|%s)\s*(?:과목|개)' % '|'.join(_COUNT), str(mention))
    times = (int(many[1]) if many[1].isdigit() else _COUNT[many[1]]) if many else 1
    if said:
        low = high = judging._num(float(said[1]))
    return kind, low * times, high * times


def _spoken(listed, talk):
    """이름이 걸린 과목 가운데 이 대화에 이름이 그대로 나온 것. '표준현장실습1'이 '현장실습1'로도 세이지 않게 긴 이름부터 본다."""
    text, hit = _n(talk), []
    for x in sorted(listed, key=lambda x: -len(_n(x.name))):
        if _n(x.name) and _n(x.name) in text:
            hit.append(x)
            text = text.replace(_n(x.name), '|')
    return hit


class _Supposition:
    """가정을 하나씩 읽어 더할 과목과 뺄 과목을 모으고, 어떻게 처리했는지를 notes에 적는다."""

    def __init__(self, kg, state, talk):
        self.kg, self.state, self.talk = kg, state, talk
        self.courses = copy.deepcopy(_transcript(state)['courses'])
        self.added = []  # 이수했다고 볼 과목의 줄
        self.credits = []  # 과목 없이 학점만 더하는 것 (이수구분, 최소 학점, 최대 학점)
        self.removed = set()  # 뺄 줄의 id
        self.removes_taking = False  # 지금 듣는 과목을 뺐는가. 그러면 나머지 듣는 과목은 모두 통과했다고 보고 견준다
        self.unread = []  # 계산에 넣지 못한 말
        self.notes = []
        self.similar_names = set()

    def say(self, text, **about):
        if about.get('과목 언급') in self.similar_names:
            text += ' (말한 이름과 한 글자 다른 과목으로 봄)'
        self.notes.append(dict(about, 처리=text))

    def cannot(self, mention, text):
        self.unread.append(mention)
        self.say(text, **{'과목 언급': mention})

    def grade(self, c):
        return (c.get('성적') or '').strip().upper()

    def passed(self, c):
        return self.grade(c) in judging.PASS_GRADES

    def find(self, mention):
        """→ (성적표의 과목들, 편성표의 과목들). 성적표에 말한 이름 그대로인 줄이 있으면 이름이 비슷한 다른 과목은 뺀다."""
        found, listed, how = match_course(self.kg, mention, self.courses)
        found = [c for c in found if not c.get('과목명_다름')]
        same = [c for c in found if _n(c.get('과목명')) == _n(mention)]
        if same:
            return same, [x for x in listed if _n(x.name) == _n(mention)]
        if how == '한 글자 다른 과목명':
            self.similar_names.add(mention)
        return found, listed

    def find_partly(self, mention):
        """'실습 그거 빼면'처럼 이름 일부만 말한 뺄 과목: 성적표에서 걸리는 과목이 하나뿐이면(여럿이면 이 대화에 나온 것) 그 과목."""
        part = [c for c in self.courses if len(_n(mention)) > 1 and _n(mention) in _n(c.get('과목명'))]
        if len({_n(c.get('과목명')) for c in part}) > 1:
            part = [c for c in part if _n(c.get('과목명')) in _n(self.talk)]
        return part if len({_n(c.get('과목명')) for c in part}) == 1 else []

    def same_course_key(self, mention):
        return tuple(sorted(str(x.code) for x in self.find(mention)[1])) or _n(mention)

    def read(self, supposed):
        """고르기가 낸 가정 {'더할 과목', '뺄 과목', '학점'}을 차례로 읽는다. 더할 칸과 뺄 칸에 같은 과목이 있으면 빼기만 한다."""
        drops = list(dict.fromkeys(supposed.get('뺄 과목') or []))
        dropped = {self.same_course_key(m) for m in drops} | {_n(m) for m in drops}
        for mention in supposed.get('더할 과목') or []:
            if _n(mention) not in dropped and self.same_course_key(mention) not in dropped:
                self.add_course(mention)
        for mention in drops:
            self.drop_course(mention)
        for x in supposed.get('학점') or []:
            self.add_credits(x.get('항목'), x.get('학점'))
        for one in supposed.get('이름 없는 과목') or []:
            self.add_unnamed(one)
        for one in supposed.get('이름 없이 뺄 과목') or []:
            self.drop_unnamed(one)
        if supposed.get(PASSING):
            self.removes_taking = True
            self.say(
                (
                    '지금 듣는 과목을 모두 통과한다고 보고 견줌'
                    if not drops
                    else '나머지 지금 듣는 과목은 모두 통과한다고 보고 견줌'
                ),
                항목=PASSING,
            )

    def add_unnamed(self, one):
        """'다른 과 전공 3학점짜리 하나': 그 이수구분의 학점으로 더한다."""
        self.credits += [(one.kind, one.credits, one.credits)] * one.count
        self.say(
            '%s학점씩 %d과목을 더 들었다고 보고 다시 판정%s'
            % (judging._num(one.credits), one.count, '(학점을 말하지 않아 3학점 과목으로 봄)' if one.guessed else ''),
            **{'과목 언급': one.label}
        )

    def drop_unnamed(self, one):
        """'자유선택에서 하나 빠지면': 이수한 그 구분의 과목이 모두 같은 학점일 때만, 어느 것이든 하나를 뺀다."""
        rows = [c for c in self.courses if self.passed(c) and judging._cat(c.get('이수구분'))[1] == one.kind]
        if len({c.get('학점') for c in rows}) != 1 or one.count >= len(rows):
            self.cannot(one.label, '과목마다 학점이 달라 어느 과목인지 모르면 계산하지 않음')
            return
        self.removed |= {id(c) for c in rows[-one.count :]}
        self.say(
            '이수한 %d과목이 모두 %s학점이라, 어느 것이든 %d과목이 없다고 보고 다시 판정'
            % (len(rows), judging._num(rows[0].get('학점')), one.count),
            **{'과목 언급': one.label}
        )

    def add_course(self, mention):
        """'캡스톤 들으면': 성적표에 있으면 그 줄을, 없으면 편성표의 과목이나 교양 영역을 이수한 것으로 더한다."""
        found, listed = self.find(mention)
        if not any(_n(c.get('과목명')) == _n(mention) for c in found):
            found, listed = self.without_passed(found, listed)
        if any(self.passed(c) for c in found):
            self.say('이미 취득한 과목이라 더해도 학점이 늘지 않음', **{'과목 언급': mention})
        elif found:
            c = found[-1]
            self.added.append(dict(c, 성적='P'))
            self.say(
                '%s(%s, %s학점)을 통과한다고 보고 다시 판정'
                % (c.get('과목명'), c.get('이수구분'), judging._num(c.get('학점') or 0)),
                **{'과목 언급': mention}
            )
        elif listed:
            self.add_listed(mention, listed)
        else:
            self.add_area(mention)

    def without_passed(self, found, listed):
        """이름 일부만 말했으면 이미 취득한 후보는 빼고 남은 후보로 본다. 번호가 편성표와 달라도 이름이 같으면 취득한 과목이다."""
        had = {x for c in self.courses if self.passed(c) for x in (c.get('학수번호'), _n(c.get('과목명')))}
        rest = [x for x in listed if x.code not in had and _n(x.name) not in had]
        if not rest:
            return found, listed
        return [c for c in found if not self.passed(c) and c.get('학수번호') not in had], rest

    def add_listed(self, mention, listed):
        """성적표에 없는 편성표의 과목을 더한다. 후보들의 이수구분·학점이 다르면 이 대화에 나온 이름으로 좁히고, 그래도 다르면 계산하지 않는다."""
        if len({(x.credits, x.kind) for x in listed}) > 1:
            listed = _spoken(listed, self.talk) or listed
        first, kinds = listed[0], {x.kind for x in listed}
        if len({(x.credits, x.kind) for x in listed}) == 1 and first.credits is not None and first.kind is not None:
            self.added.append(_supposed_row(first.kind, first.code, first.name, first.credits))
            self.say(
                '%s(%s, %s학점)을 들었다고 보고 다시 판정' % (first.name, first.kind, judging._num(first.credits)),
                **{'과목 언급': mention}
            )
        elif (  # '현장실습 하면 전공 얼마나 채워져?'
            len(kinds) == 1
            and first.kind is not None
            and all(x.credits is not None for x in listed)
            and len(listed) <= 6
        ):
            self.cannot(
                mention,
                '이수하면 %s 학점에 %s이 들어감(이름이 걸리는 과목마다 학점이 서로 달라 하나로 계산하지 않음)'
                % (
                    first.kind.split('-')[0],
                    ', '.join('%s은 %s학점' % (x.name, judging._num(x.credits)) for x in listed),
                ),
            )
        else:
            self.cannot(
                mention,
                '이름이 걸리는 과목이 %d개이고 이수구분·학점이 서로 달라 계산하지 않음: %s'
                % (len(listed), ', '.join('%s(%s %s학점)' % (x.name, x.kind, x.credits) for x in listed[:6])),
            )

    def add_area(self, mention):
        """'인문예술 하나 들으면': 교양 영역으로 더한다."""
        area = _area_said(self.kg, mention)
        if not area:
            self.cannot(mention, '교육과정 과목에 잇지 못해 더하지 않음')
            return
        kind, low, high = area
        self.credits.append(area)
        credits = judging._num(low) if low == high else '%s~%s' % (judging._num(low), judging._num(high))
        self.say('%s %s학점을 더 들었다고 보고 다시 판정' % (kind, credits), **{'과목 언급': mention})

    def drop_course(self, mention):
        """'운영체제 빼면'·'철회하면': 지금 듣는 과목이면 그 줄만, 아니면 이수한 기록을 뺀다."""
        found, listed = self.find(mention)
        if not found and not any(_n(x.name) == _n(mention) for x in listed):
            found = self.find_partly(mention)
        taking = [c for c in found if not self.grade(c)]
        names = ', '.join(dict.fromkeys(str(c.get('과목명')) for c in taking or found))
        if taking:
            self.removes_taking = True
            # 재수강 중인 과목. 0학점 과목은 여러 번 듣는 것이라 뺀다
            passed_before = [c for c in found if self.passed(c) and c.get('학점')]
            self.say(
                '%s 과목을 통과하지 못하고(또는 듣지 않고) 나머지 듣는 과목은 모두 통과했다고 보고 다시 판정%s'
                % (
                    names,
                    (
                        '(앞에서 취득한 성적은 그대로 남는다고 봄 — 다시 들은 과목이 F일 때 앞 학점이 남는지는 자료가 정하지 않음)'
                        if passed_before
                        else ''
                    ),
                ),
                **{'과목 언급': mention}
            )
        elif found:
            self.say('%s 과목을 듣지 않았다고 보고 다시 판정' % names, **{'과목 언급': mention})
        elif listed:
            self.say('이수 내역에 없는(듣지 않은) 과목이라 듣지 않으면 지금 값 그대로', **{'과목 언급': mention})
        else:
            self.cannot(mention, '이수 내역과 교육과정 과목에 잇지 못해 계산하지 않음')
        self.removed |= {id(c) for c in taking or found}

    def add_credits(self, item, credit):
        """'전공 6학점 더 들으면': 그 구분의 학점으로 더한다. 앞에서 더한 과목의 학점을 다시 말한 것이면 한 번만."""
        kind = _KIND_OF_ITEM.get(item)
        if not kind or not isinstance(credit, (int, float)) or credit <= 0:
            self.say('어느 구분 학점인지 정할 수 없어 더하지 않음', 항목=item, 학점=credit)
            return
        for row in self.added:
            if judging._cat(row.get('이수구분'))[1] == kind and row.get('학점') == credit:
                self.say('앞에서 더한 %s의 학점이라 한 번만 더함' % row.get('과목명'), 항목=item)
                return
        for k, (area, low, high) in enumerate(self.credits):
            if area.split('-')[0] == kind and low <= credit <= high:
                self.credits[k] = (area, credit, credit)
                self.say('앞에서 더한 %s의 학점(%s학점)' % (area, judging._num(credit)), 항목=item)
                return
        self.credits.append((kind, credit, credit))
        self.say('%s %s학점을 더 들었다고 보고 다시 판정' % (kind, judging._num(credit)), 항목=item)

    def judge_before(self, result):
        """가정하기 전의 판정."""
        if not self.removes_taking:
            return result
        return _judge_courses(self.kg, self.state, _all_passed(self.courses))

    def judge_after(self, most=False):
        """가정한 뒤의 판정. most면 학점을 말하지 않은 영역 과목을 가장 많은 학점으로 본다."""
        kept = [c for c in self.courses if id(c) not in self.removed]
        if self.removes_taking:
            kept = _all_passed(kept)
        extra = []
        for k, (kind, low, high) in enumerate(self.credits):
            credit = high if most else low
            name = '(가정) %s %s학점' % (kind, judging._num(credit))
            extra.append(_supposed_row(kind, '(가정)%d' % k, name, credit))
        return _judge_courses(self.kg, self.state, kept + self.added + extra)


def _supposed_row(kind, code, name, credit):
    """이수했다고 볼 과목 한 줄(성적표의 줄과 같은 꼴)."""
    return {
        '년도': None,
        '학기': None,
        '이수구분': kind,
        '학수번호': code,
        '과목명': name,
        '학점': credit,
        '성적': 'P',
    }


def _suppose(kg, state, result, courses, ask, talk=''):
    """가정한 과목·학점을 더하거나 뺀 앞뒤 판정을 견준 값. ask['가정']은 고르기가 낸 것, talk는 이 대화의 글.
    학점이 최소~최대로 갈리면 두 번 판정해 둘 다 적는다."""
    supposed = _Supposition(kg, state, talk)
    supposed.read(ask.get('가정') or {})
    before, low = supposed.judge_before(result), supposed.judge_after()
    ranges = any(least != most for _kind, least, most in supposed.credits)
    high = supposed.judge_after(most=True) if ranges else low
    conclusion = low.get('결론')
    if conclusion != high.get('결론'):
        conclusion = '%s 또는 %s(학점에 따라)' % (conclusion, high.get('결론'))
    return {
        '연산': '가정',
        '가정한 뒤 요건별': low.get('요건별') or [],
        '바탕': PASS_ALL_KEY if supposed.removes_taking else '지금',
        '계산함': bool(supposed.added or supposed.credits or supposed.removed),
        '넣지 못한 것': supposed.unread,
        '학점 합계의 변화': _changed_sums(before, low, high),
        '가정 처리': supposed.notes,
        '바뀌는 요건': _changed_rows(before, low, high),
        '지금 결론': before.get('결론'),
        '가정한 뒤 결론': conclusion,
    }


def _changed_sums(before, low, high):
    """{'전공': '60 → 63학점'}. 값이 갈리면 '63~66'."""
    old, new, most = (r.get('학점 합계') or {} for r in (before, low, high))
    return {
        k: '%s → %s학점' % (old.get(k), new[k] if new[k] == most[k] else '%s~%s' % (new[k], most[k]))
        for k in new
        if not old.get(k) == new[k] == most[k]
    }


def _changed_rows(before, low, high):
    """학생 값이나 결과가 달라지는 요건들."""

    def cell(row):
        if not row:
            return row
        lack = {'부족': row['부족']} if row.get('부족') else {}
        return {'학생': row.get('학생'), '결과': row.get('결과'), **lack}

    old, most = ({r['요건']: r for r in x.get('요건별') or []} for x in (before, high))
    out = []
    for row in low.get('요건별') or []:
        a, b, h = cell(old.get(row['요건'])), cell(row), cell(most.get(row['요건']))
        if a and (a['학생'], a['결과']) == (b['학생'], b['결과']) == (h['학생'], h['결과']):
            continue
        out.append(
            {
                '요건': row['요건'],
                '기준': row.get('기준'),
                '지금': a,
                '가정하면': b,
                **({'많으면': h} if h != b else {}),
            }
        )
    return out


# ── 본인 값표 ──


def _shown(row):
    """판정 줄에서 값표에 싣지 않는 칸을 뺀다."""
    return {k: v for k, v in row.items() if k not in ('근거', '확정한 것')}


def _missing_credits(kg, row):
    """빠진 과목이 있는 판정 줄에 그 과목들의 학점을 더한다."""
    if row and row.get('빠진 과목'):
        credits = {c['name']: c['attrs'].get('credits') for c in kg.courses.values()}
        known = {name: credits[name] for name in row['빠진 과목'] if credits.get(name) is not None}
        row = dict(row, **{'빠진 과목 학점': known})
    return row


def _unsure(result):
    """확인하지 못한 요건들(졸업논문 심사처럼 이수 내역으로 알 수 없는 것과, 판정이 확인하지 못한 줄)."""
    out = [{k: v for k, v in u.items() if k != '근거'} for u in result.get('확인하지 못한 요건') or []]
    for r in result.get('요건별') or []:
        if r['결과'] == '확인하지 못함':
            out.append({'요건': r['요건'], '결과': '확인하지 못함', **({'설명': r['설명']} if r.get('설명') else {})})
    return out


def _line(c, detail=False):
    """값표에 싣는 과목 한 줄. detail이면 학수번호와 성적도."""
    line = {'과목명': c.get('과목명')}
    if detail and not str(c.get('학수번호') or '').startswith('(학수번호 없음'):
        line['학수번호'] = c.get('학수번호')
    line.update({'학점': c.get('학점'), '학기': _term(c)})
    if detail:
        line['성적'] = c.get('성적')
    return {k: v for k, v in line.items() if v not in (None, '')}


def _names(cs):
    """구분마다의 과목명. 여러 번 들은 과목은 '심층상담(3회)'."""
    by_kind = {}
    for c in cs:
        by_kind.setdefault(_smallest_kind(c), []).append(c.get('과목명'))
    return {
        kind: [name + ('(%d회)' % names.count(name) if names.count(name) > 1 else '') for name in dict.fromkeys(names)]
        for kind, names in by_kind.items()
    }


def tally(courses, names=True):
    """학점에 든 과목을 학기·연도·성적·0학점으로 나눠 센 값.
    names=False면 과목명을 뺀다: 규정 근거까지 싣는 질문에서 작성 입력이 길어져 근거가 잘리지 않게."""
    passed = counted(courses)

    def grouped(key):
        out = {}
        for c in passed:
            if key(c):
                out.setdefault(key(c), []).append(c)
        return out

    def counts(cs):
        return {kind: _count(v) for kind, v in _split(cs).items()}

    def with_credits(cs):
        return {
            '과목 수': _count(cs),
            '학점 합': _credits(cs),
            '구분별': {kind: '%d과목 %s학점' % (_count(v), _credits(v)) for kind, v in _split(cs).items()},
        }

    def with_names(cs):
        return {'과목 수': _count(cs), '구분별 과목 수': counts(cs), **({'과목명': _names(cs)} if names else {})}

    zero, nonzero = [c for c in passed if not c.get('학점')], [c for c in passed if c.get('학점')]
    return {
        '과목 수': {
            '성적표의 과목(행)': len(courses),
            '학점에 든 과목': _count(passed),
            '구분별': counts(passed),
            '0학점 과목을 뺀 과목 수': {'전체': _count(nonzero), **counts(nonzero)},
        },
        '0학점 과목': with_names(zero),
        '학기별': {k: with_credits(v) for k, v in grouped(_term).items()},
        '연도별': {k: with_credits(v) for k, v in grouped(lambda c: str(c.get('년도') or '')).items()},
        '성적별': {k: with_names(v) for k, v in sorted(grouped(lambda c: c.get('성적')).items())},
    }


def _by_kind(passed, detail):
    """→ (이수구분마다 {'과목 수', '학점 합', '과목'}, 가장 작은 구분마다 {'과목 수', '학점 합'})."""
    printed, kinds = {}, {}
    for c in passed:
        printed.setdefault(c.get('이수구분') or '이수구분 표시 없음', []).append(c)
        kinds.setdefault(_smallest_kind(c), []).append(c)
    totals = lambda cs: {'과목 수': _count(cs), '학점 합': _credits(cs)}
    return (
        {k: {**totals(cs), '과목': [_line(c, detail) for c in cs]} for k, cs in printed.items()},
        {k: totals(cs) for k, cs in kinds.items()},
    )


def _taking_now(courses, passed, detail):
    """지금 듣는 과목들. 이미 이수한 과목을 다시 듣는 것이면 그렇다고 적는다."""
    had = {c.get('학수번호') for c in passed}
    return [
        {
            **_line(c, detail),
            '이수구분': c.get('이수구분') or '이수구분 표시 없음',
            **({'이미 이수': True} if c.get('학수번호') in had else {}),
        }
        for c in courses
        if _no_grade(c)
    ]


def _not_earned(kg, courses, passed, detail, judged):
    """학점을 얻지 못한 과목들(F·W 등). 뒤에 취득했는지, 지금 다시 듣는지, 꼭 그 과목이어야 하는지를 적는다."""
    counted_ids = {id(c) for c in passed}
    taking = {c.get('학수번호') for c in courses if _no_grade(c)}
    last_passed = {
        c.get('학수번호'): k
        for k, c in enumerate(courses)
        if (c.get('성적') or '').strip().upper() in judging.PASS_GRADES
    }
    out = []
    for k, c in enumerate(courses):
        if id(c) in counted_ids or _no_grade(c) or (c.get('성적') or '').upper() in judging.PASS_GRADES:
            continue
        line = {**_line(c, detail), '이수구분': c.get('이수구분') or '이수구분 표시 없음'}
        if last_passed.get(c.get('학수번호'), -1) > k:
            line['다시 이수'] = True
        else:
            if c.get('학수번호') in taking:
                line['다시 듣는 중'] = True
            if judged:
                line['꼭'] = must_take(kg, c)
        out.append(line)
    return out


def _who(state):
    """'2026학번 컴퓨터공학과'. 성적표에 없으면 빈 글."""
    who = _transcript(state)
    year = '%s학번' % who['admission_year'] if who.get('admission_year') else ''
    return ' '.join(x for x in (year, str(who.get('department') or '')) if x)


def _grade_points(summary):
    """와글이 보여 준 평점(다시 계산하지 않음)."""
    out = {}
    if summary.get('총평점평균'):
        out['총평점평균'] = summary['총평점평균']
    terms = [x for x in summary.get('학기별') or [] if isinstance(x, dict)]
    each = {x['학기']: x['평점평균'] for x in terms if x.get('평점평균') and x.get('학기')}
    if each:
        out['학기별 평점평균'] = each
    return out


def table(kg, state, result, courses, detail=False, fill=False, names=True):
    """본인 값표. 판정하는 학생이면 요건마다의 기준·학생 값·결과와 과목 목록, 아니면 판정하지 않는 이유와 과목·학점의 합만.
    detail이면 과목 줄에 학수번호·성적을, fill이면 여러 기준으로 센 값과 지금 듣는 과목을 모두 통과했을 때의 값을 더한다."""
    judged = result.get('결론') != '판정하지 않음'
    passed, summary = counted(courses), (state.get('transcript') or {}).get('wagle_summary') or {}
    by_printed_kind, by_kind = _by_kind(passed, detail)
    out = {'이 표': TABLE_HEAD}
    who, points = _who(state), _grade_points(summary)
    if who:
        out[WHO_KEY] = who
    out['결론'] = result.get('결론')
    if points:
        out[GPA_KEY] = points
    if judged:
        out.update(_requirement_cells(kg, result, fill))
        out['구분별 과목 수·학점 합'] = by_kind
    else:
        out['판정하지 않는 이유'] = (result.get('범위') or {}).get('판정하지 않는 이유')
        if summary.get('총취득학점') is not None:
            out['와글이 보여 준 총취득학점(기준과 견주지 않음)'] = summary['총취득학점']
    out['이수구분별 과목'] = by_printed_kind
    tallied = {TALLY_KEY: tally(courses, names)} if fill else {}
    if judged:
        out.update(tallied)
    for key, rows in (
        (OUTSIDE_KEY, outside_major(kg, courses, detail)),
        (NOW_KEY, _taking_now(courses, passed, detail)),
        (FAILED_KEY, _not_earned(kg, courses, passed, detail, judged)),
    ):
        if rows:
            out[key] = rows
    if not judged:
        out.update(_other_major_cell(kg, courses))
        out.update(tallied)
    all_passed = _pass_all(kg, state, result, courses) if fill else None
    if all_passed:
        out[PASS_ALL_KEY] = all_passed
    again = retaken(courses) if judged else []
    if again:
        out['다시 이수한 과목(앞에 들은 기록은 지워지고 뒤의 기록으로 한 번만 인정)'] = again
    return out


def _other_major_cell(kg, courses):
    """판정하지 않는 학생이 전공으로 이수한 과목 가운데 이 학과 편성표에 없는 것."""
    others = _not_listed(kg, courses)
    if not others:
        return {}
    key = '전공으로 적힌 과목 가운데 %s 편성표에 없는 것' % (kg.curriculum.get('학과') or '이 학과')
    names = ', '.join(str(c.get('과목명')) for c in others)
    return {key: '%d과목 %s학점: %s' % (len(others), _credits(others), names)}


def _requirement_cells(kg, result, fill):
    """값표에서 판정에서 온 칸들: 인정 학점, 요건별 결과, 교양 인정 상한, 확인하지 못한 요건."""
    from . import my_record

    sums, out = result.get('학점 합계') or {}, {}
    compositions = my_record.compositions(kg) if fill else {}
    rows = []
    for r in result.get('요건별') or []:
        row = _missing_credits(kg, _shown(r))
        need, have = _num(r.get('기준')), _num(r.get('학생'))
        if r.get('결과') == '충족' and need is not None and have is not None and '학점' in str(r.get('기준')):
            row['기준보다 넘은 학점'] = judging._num(max(0, have - need))
        if compositions.get(row['요건']):
            row['기준값의 구성(원문)'] = compositions[row['요건']]
        rows.append(row)
    if '인정 학점' in sums:
        out['총 인정 학점'] = sums['인정 학점']
    out['요건별'] = rows
    out['학점 합계'] = sums
    cap = kg.nodes[kg.by_role('credit_cap')]['attrs'].get('value')
    if cap is not None and sums.get('교양 이수') is not None:
        out['교양 인정 상한'] = '%s학점까지 졸업학점에 인정' % cap
        out['교양 상한까지 남은 학점'] = judging._num(max(0, cap - sums['교양 이수']))
    out['확인하지 못한 요건'] = unsure = _unsure(result)
    if fill:
        premises = (result.get('범위') or {}).get('확인하지 못한 전제') or []
        for u in unsure:
            if u.get('요건') == '판정 전제' and premises:
                u['요건'] = '판정 전제(%s)' % ', '.join(premises)
        out['확인하지 못한 요건 수'] = len(unsure)
    return out
