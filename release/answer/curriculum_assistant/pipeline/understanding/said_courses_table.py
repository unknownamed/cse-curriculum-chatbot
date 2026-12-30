"""이수했다고 말한 과목들을 졸업요건과 견준 표를 만든다. 모델을 부르지 않는다.

compute(그래프, 과목 이름들, 질문 글)이 요건마다 {'요건', '기준', '말씀하신 과목으로 채운 학점', '결과', …} 한 줄씩 담은 표를 돌려준다.
물은 요건과 말한 과목이 드는 요건만 적고, 졸업이나 전체를 물으면 모두 적는다. 기준값은 그래프에서 읽는다. said_courses.attach가 부른다."""

import re
from decimal import Decimal

from ..rules import shared
from . import course_reader

_NEEDED = (
    'R.MAJOR.REQ',
    'R.MAJOR.ELECT57',
    'R.MAJOR.TOTAL',
    'R.GE.MIN',
    'R.GE.CAP',
    'R.GE.BAL',
    'R.GE.BASIC',
    'R.GRAD.TOTAL',
)
_BASIC_AREAS = (
    ('미래설계', 'R.GE.BASIC.FUTURE'),
    ('AI융합기초', 'R.GE.BASIC.AI'),
    ('열린사고와표현', 'R.GE.BASIC.WRITING'),
    ('글로벌의사소통', 'R.GE.BASIC.ENGLISH'),
)


def plain(value):
    """학점을 끝의 0 없이 적은 글('3.0' → '3')."""
    return format(Decimal(value).normalize(), 'f')


def _credits(node):
    return Decimal(str(node['attrs'].get('credits') or 0))


def _total(nodes):
    return sum(map(_credits, nodes), Decimal(0))


def _area(node):
    return course_reader.fact(node, '영역')


def _names(nodes):
    return [n['name'] for n in nodes]


class _Tally:
    """말한 과목들(courses), 질문 글(asked), 지금까지 만든 요건 줄(rows)."""

    def __init__(self, kg, names, asked):
        by_name = course_reader.index(kg)[1]
        self.kg, self.asked, self.rows = kg, asked, []
        self.courses = [by_name[n] for n in names]
        self.whole = self.asks(r'졸업(?!\s*논문)|전체|총\s*(?:학점|몇)|130')

    def asks(self, pattern):
        return bool(re.search(pattern, self.asked))

    def of(self, kind):
        """말한 과목 가운데 그 이수구분인 것."""
        return [n for n in self.courses if course_reader.kind(n) == kind]

    def liberal_arts(self):
        return [n for n in self.courses if str(course_reader.kind(n)).endswith('교양')]

    def majors(self):
        return self.of('전공필수') + self.of('전공선택')

    def value(self, requirement):
        """요건의 기준값."""
        return self.kg.nodes[requirement]['attrs']['value']

    def row(self, name, need, have, **more):
        """요건 한 줄을 더한다."""
        gap = max(Decimal(0), Decimal(need) - have)
        self.rows.append(
            {
                '요건': name,
                '기준': '%s학점 이상' % plain(need),
                '말씀하신 과목으로 채운 학점': plain(have),
                '결과': '충족' if not gap else '%s학점 부족' % plain(gap),
                **more,
            }
        )


def compute(kg, names, asked):
    """요건별로 견준 표. 그래프에 기준이 없거나 적을 요건이 없으면 None."""
    if not all(r in kg.nodes for r in _NEEDED):
        return None
    tally = _Tally(kg, names, asked)
    _required(tally)
    _elective(tally)
    _major_total(tally)
    _balanced(tally)
    if tally.of('기초교양') or tally.whole or tally.asks(r'기교|기초\s*교양'):
        if any(r not in kg.nodes for _, r in _BASIC_AREAS):
            return None
        _basic(tally)
    _liberal_arts_total(tally)
    if tally.whole:
        counted = min(_total(tally.liberal_arts()), Decimal(tally.value('R.GE.CAP')))
        tally.row('졸업학점', tally.value('R.GRAD.TOTAL'), counted + _total(tally.majors()))
    return _table(tally) if tally.rows else None


def _required(tally):
    """전공필수 — 모두 들어야 하므로 말하지 않은 과목을 함께 적는다."""
    taken = tally.of('전공필수')
    if not (taken or tally.whole or tally.asks(r'전필|전공\s*필수|전공')):
        return
    rest = [n for n in tally.kg.courses.values() if course_reader.kind(n) == '전공필수' and n not in taken]
    rest_names = ['%s(%s학점)' % (n['name'], plain(_credits(n))) for n in rest]
    need = tally.value('R.MAJOR.REQ')
    more = {'말씀하신 전공필수': _names(taken), '말씀하지 않은 전공필수(모두 들어야 함)': rest_names}
    tally.row('전공필수', need, _total(taken), **more)
    if rest and _total(taken) >= need:  # 0학점 과목만 남음
        tally.rows[-1]['결과'] = '학점은 모두 채움(충족); 학점과 별개로 %s 이수만 남음' % ', '.join(rest_names)
    elif rest:
        tally.rows[-1]['결과'] = '말씀하지 않은 %d과목 %s학점이 남음' % (len(rest), plain(_total(rest)))


def _elective(tally):
    taken = tally.of('전공선택')
    if taken or tally.whole or tally.asks(r'전선|전공\s*선택'):
        tally.row('전공선택', tally.value('R.MAJOR.ELECT57'), _total(taken), **{'말씀하신 전공선택': _names(taken)})


def _major_total(tally):
    both = tally.of('전공필수') and tally.of('전공선택')
    if tally.whole or tally.asks(r'전공(?!\s*(?:필수|선택))') or both:
        tally.row('전공 합계', tally.value('R.MAJOR.TOTAL'), _total(tally.majors()))


def _balanced(tally):
    """균형교양 — 학점과 별개로 영역마다 1과목 이상인지 본다."""
    taken = tally.of('균형교양')
    if not (taken or tally.whole or tally.asks(r'균교|균형')):
        return
    courses = tally.kg.courses.values()
    areas = list(dict.fromkeys(_area(n) for n in courses if course_reader.kind(n) == '균형교양' and _area(n)))
    by_area = {a: _names(n for n in taken if _area(n) == a) or '없음' for a in areas}
    need = tally.value('R.GE.BAL')
    tally.row('균형교양', need, _total(taken), **{'영역별 말씀하신 과목(영역마다 1과목 이상)': by_area})
    missing = [a for a in areas if by_area[a] == '없음']
    if missing:
        credits = '학점은 충족' if _total(taken) >= need else tally.rows[-1]['결과']
        tally.rows[-1]['결과'] = '%s; 빠진 영역 %s' % (credits, ', '.join(missing))


def _basic(tally):
    """기초교양 — 한 영역에서 기준보다 더 들은 학점(대학영어 둘 등)은 교양을 더 들은 것이라 기초교양에는 기준만큼만 셈한다."""
    taken = tally.of('기초교양')
    by_area, extra = {}, []
    for area, requirement in _BASIC_AREAS:
        here = [n for n in taken if _area(n) == area]
        gap = Decimal(tally.value(requirement)) - _total(here)
        by_area[area] = '%s학점 부족' % plain(gap) if gap > 0 else '충족 — %s' % ', '.join(_names(here))
        if gap < 0:
            extra.append((area, -gap))
    more = {}
    if extra:
        more['기준보다 더 들은 학점'] = ', '.join(
            '%s %s학점은 교양을 더 들은 것으로 교양 잔여학점에 셈' % (area, plain(over)) for area, over in extra
        )
    more['영역별'] = by_area
    counted = _total(taken) - sum((over for _, over in extra), Decimal(0))
    tally.row('기초교양', tally.value('R.GE.BASIC'), counted, **more)


def _liberal_arts_total(tally):
    taken = tally.liberal_arts()
    asked = tally.asks(r'(?<!기초)(?<!균형)(?<!확대)(?<!기초\s)(?<!균형\s)(?<!확대\s)교양')
    if not (tally.whole or asked or len({course_reader.kind(n) for n in taken}) > 1):
        return
    cap = tally.value('R.GE.CAP')
    more = {'덧붙임': '졸업학점으로는 %s학점까지만 인정' % cap} if _total(taken) > cap else {}
    tally.row('교양 합계', tally.value('R.GE.MIN'), _total(taken), **more)


def _table(tally):
    out = {
        '기준': '%s 교육과정, 말씀하신 과목만 셈함' % tally.kg.curriculum['연도'],
        '이수했다고 말씀하신 과목': [described(n) for n in tally.courses],
        '요건별': tally.rows,
        '셈에 없는 것': '말씀하지 않은 과목은 들었는지 알 수 없어 넣지 않음 — 답에 "말씀하신 과목 기준"이라고 밝힘',
    }
    if tally.whole and all(r['결과'] == '충족' for r in tally.rows):
        out['결론'] = (
            '말씀하신 내용이 맞다면 위 요건은 모두 충족(졸업 확정은 아님). 졸업 잔여학점 %s학점은 기준을 넘긴 교양·전공 학점으로 채운 것으로 셈함. %s'
            % (tally.value('R.GRAD.REMAIN'), shared.USUAL)
        )
    return out


def described(node):
    """'운영체제(전공필수, 3학점)' — 과목 이름과 구분·영역·학점."""
    area = _area(node)
    kind = course_reader.kind(node)
    return '%s(%s%s, %s학점)' % (node['name'], kind, ' ' + area if area else '', plain(_credits(node)))
