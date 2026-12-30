"""판정의 요건 줄을 그래프 항목에 잇고, 답 아래에 보이는 '내 기록' 값을 만든다. 모델 없음.

row_ids는 요건 이름마다 그 줄을 만든 그래프 항목들, compositions는 원문이 나눠 적은 기준값의 구성(교양 34 = 9 + 15 + …),
record는 답 아래 표시 값이다. record는 고르기가 이은 과목과 항목의 성적표·판정 값만 쓰며, 모델 요청이나 답 글에는 넣지 않는다.
_find(그래프의 과목 ↔ 성적표의 줄)는 graduation의 다른 파일들도 함께 쓴다."""

from . import judging
from . import requirement_values

# '내 기록'에 보이는 과목과 요건 줄의 한도. 넘으면 보이지 않는다
MAX_COURSES, MAX_ROWS = 5, 6
# 그래프마다 한 번만 셈한 결과
_ROW_IDS, _COMPOSITIONS = {}, {}


def _key(kg):
    return getattr(kg, 'sha256', id(kg))


# ── 요건 줄 ↔ 그래프 항목 ──


def row_ids(kg):
    """{요건 이름: [그 줄의 기준을 정한 그래프 항목 ID들]}. 판정(judging)이 기준을 읽는 관계를 그대로 따라간다."""
    if _key(kg) in _ROW_IDS:
        return _ROW_IDS[_key(kg)]
    rules, out = judging.Rules(kg), {}

    def put(name, *ids):
        out.setdefault(name, [])
        out[name] += [i for i in ids if i and i not in out[name]]

    liberal, basic, balanced = rules.a('교양'), rules.a('기초교양'), rules.a('균형교양')
    major, required = rules.a('전공'), rules.a('전공필수')
    put('졸업학점', kg.targets(kg.by_role('program'), '요건')[0])
    put('교양 학점', rules.credit_req(liberal), liberal)
    put('교양 인정 상한', kg.by_role('credit_cap'))
    put('기초교양 학점', rules.credit_req(basic), basic)
    for area in kg.targets(basic, '구성'):
        sets = kg.targets(area, '필수 이수')
        if sets:
            put(kg.nodes[area]['name'], area, rules.credit_req(area), sets[0])
    put('균형교양 학점', rules.credit_req(balanced), balanced)
    each_area = (r for r in kg.targets(balanced, '요건') if kg.nodes[r]['attrs'].get('op') == '영역별 이상')
    put('균형교양 영역', next(each_area))
    more_liberal, free = rules.a('교양 잔여학점(선택)'), rules.a('졸업 잔여학점')
    put('교양 잔여학점', rules.credit_req(more_liberal), more_liberal)
    put('전공 학점', rules.credit_req(major), major)
    put('전공필수 학점', rules.credit_req(required), required)
    put('전공필수 과목', kg.targets(required, '필수 이수')[0])
    elective, advanced = rules.a('최소전공 전공선택'), rules.a('심화전공 전공선택')
    elective_req, advanced_req = rules.credit_req(elective), rules.credit_req(advanced)
    put(
        '전공선택 학점',
        rules.sum_req(major, [elective_req, advanced_req]),
        elective,
        advanced,
        elective_req,
        advanced_req,
    )
    # 졸업 잔여학점은 자유선택 과목으로도 채우므로 자유선택을 물은 것도 이 줄이다
    put('졸업 잔여학점', rules.credit_req(free), free, *kg.sources(free, '채울 수 있음'))
    _ROW_IDS[_key(kg)] = out
    return out


def compositions(kg):
    """{요건 이름: [{'이름', '학점', '원문 위치', '구성'}]}. 나눠 적은 학점의 합이 기준값과 맞는 것만."""
    if _key(kg) not in _COMPOSITIONS:
        rules = judging.Rules(kg)
        found = {name: _parts(kg, rules, ids[0]) for name, ids in row_ids(kg).items() if ids}
        _COMPOSITIONS[_key(kg)] = {name: parts for name, parts in found.items() if parts}
    return _COMPOSITIONS[_key(kg)]


def _parts(kg, rules, requirement, seen=()):
    """기준값 하나를 이루는 학점들. '합계' 관계로 적혀 있거나, 없으면 '학점 구성' 주장으로 적혀 있다."""
    ids = [e['src_node'] for e in kg.inn[requirement] if e['type'] == '합계' and e['src_node'] not in seen]
    if not ids:
        ids = [
            value
            for claim in kg.claims.get(requirement) or []
            if claim.get('관계') == '학점 구성'
            and claim.get('대상') == [requirement]
            and isinstance(claim.get('값'), list)
            for value in claim['값']
            if value in kg.nodes
        ]
    if not ids or sum(rules.value(i) or 0 for i in ids) != rules.value(requirement):
        return []
    rows = []
    for i in ids:
        row = {'이름': _title(kg.nodes[i]), '학점': rules.value(i), '원문 위치': rules.cites(i)}
        smaller = _parts(kg, rules, i, seen + (requirement,))
        if smaller:
            row['구성'] = smaller
        rows.append(row)
    return rows


def _title(node):
    """항목 이름에서 기준값 글자('45학점')와 괄호 풀이를 뺀 이름."""
    credits = str(node['attrs'].get('value')) + '학점'
    return ' '.join(node['name'].split('(')[0].replace(credits, '').replace('최소이수학점', '').split())


# ── 그래프의 과목 ↔ 성적표의 줄 ──


def _find(kg, node, courses):
    """그래프의 과목 하나에 해당하는 성적표의 줄들. 과목명이 같은 줄, 없으면 학수번호가 같은 줄.
    학수번호만 같고 이름이 편성표의 다른 과목이면 뺀다(원문에 번호가 겹치는 과목이 있고, 성적표의 번호가 틀리기도 한다)."""
    norm = requirement_values._n
    name, code = norm(node.get('name')), (node.get('attrs') or {}).get('code')
    same_name = [c for c in courses if norm(c.get('과목명')) == name]
    if same_name:
        return same_name
    other_names = {norm(x.get('name')) for x in kg.courses.values()} - {name}
    return [c for c in courses if code and c.get('학수번호') == code and norm(c.get('과목명')) not in other_names]


# ── 답 아래의 '내 기록' ──


def _term(c):
    return '-'.join(str(x) for x in (c.get('년도'), c.get('학기')) if x not in (None, '')) or None


def _line(c):
    return {'과목명': c.get('과목명'), '학기': _term(c), '학점': c.get('학점'), '성적': c.get('성적') or '없음'}


def _about_self(sel, state):
    """본인 이야기인가. 다른 사람이나 성적표와 다른 학번을 물은 것이면 아니다."""
    said, own = (sel.get('slots') or {}).get('admission_year'), state['transcript'].get('admission_year')
    other_year = isinstance(said, int) and isinstance(own, int) and said != own
    return sel.get('질문 대상') != '다른 사람' and not other_year


def record(kg, sel, grad, state, route):
    """→ {'과목': [...]} 또는 {'요건': [...]}. 이어진 것이 없거나, 본인 이야기가 아니거나, 너무 많으면 None."""
    if not grad or route in ('GUARD', 'SERVICE', 'OUT_OF_SCOPE') or not _about_self(sel, state):
        return None
    result, courses = grad
    linked = [kg.courses[x] for x in dict.fromkeys(sel.get('courses') or []) if x in kg.courses]
    if linked and len(linked) <= MAX_COURSES:
        return {'과목': _course_rows(kg, linked, courses)}
    picked = set(sel.get('nodes') or [])
    rows = _requirement_rows(kg, result, courses, picked) + _area_rows(kg, result, courses, picked)
    return {'요건': rows} if rows and len(rows) <= MAX_ROWS else None


def _course_rows(kg, linked, courses):
    rows = []
    for node in linked:
        found = _find(kg, node, courses)
        rows += [_line(c) for c in found] or [{'과목명': node.get('name'), '결과': '이수 내역에 없음'}]
    return rows


def _is_judged(result):
    return result.get('결론') != '판정하지 않음'


def _requirement_rows(kg, result, courses, picked):
    """고른 항목이 드는 요건마다 한 줄. 판정하지 않는 학생이면 기준 없이 들은 학점만."""
    judged = {r['요건']: r for r in result.get('요건별') or []}
    rows = []
    for name, ids in row_ids(kg).items():
        if not picked & set(ids) or (_is_judged(result) and name not in judged):
            continue
        took = requirement_values._picked(courses, name)
        lines = [_line(c) for c in took]
        if _is_judged(result):
            rows.append(dict(_judged_cells(judged[name]), **{'들은 과목': lines}))
        elif not any(lines == x['들은 과목'] for x in rows):  # 기준이 없으면 같은 과목들의 줄은 한 번만
            credits = '%s학점' % requirement_values._credits(took)
            rows.append({'요건': name, '내 값': credits, '들은 과목': lines})
    return rows


def _judged_cells(judged):
    """판정 한 줄에서 보일 칸들."""
    row = {
        '요건': judged['요건'],
        '기준': judged.get('기준'),
        '내 값': judged.get('학생'),
        '결과': judged.get('결과'),
    }
    keys = ['부족', '빠진 과목', '빠진 영역'] + (['설명'] if judged.get('결과') == '부족' else [])
    row.update({k: judged[k] for k in keys if judged.get(k)})
    return row


def _area_rows(kg, result, courses, picked):
    """균형교양의 영역을 골랐으면 그 영역에서 들은 과목. 과목의 영역은 판정과 같게 정한다(편성표가 먼저, 없으면 성적표의 이수구분)."""
    rules = judging.Rules(kg)
    areas, rows = kg.targets(rules.a('균형교양'), '구성'), []
    for area in areas:
        if area not in picked:
            continue
        took = []
        for c in requirement_values._picked(courses, '균형교양 학점'):
            home = rules.course_area.get(c.get('학수번호'))
            if home not in areas:
                home = rules.area.get(judging._n(judging._sub(c.get('이수구분')) or ''))
            if home == area:
                took.append(c)
        row = {
            '요건': kg.nodes[area]['name'],
            '내 값': '%d과목 %s학점' % (len(took), requirement_values._credits(took)),
            '들은 과목': [_line(c) for c in took],
        }
        if _is_judged(result):
            row.update({'기준': '1과목 이상', '결과': '충족' if took else '부족'})
        rows.append(row)
    return rows
