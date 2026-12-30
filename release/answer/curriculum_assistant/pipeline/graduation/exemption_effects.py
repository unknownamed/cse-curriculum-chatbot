"""이수 면제를 물은 질문에서, 면제가 이 학생의 값에서 바꾸는 것과 바꾸지 않는 것을 적는다."""

from . import my_record


def _exemption_rules(kg, picked):
    """고른 규정과 함께 적용되는 규정."""
    rules = [i for i in sorted(picked) if i in kg.nodes and kg.nodes[i]['kind'] == '규정']
    return rules + [
        other for i in rules for other in kg.targets(i, '함께 적용') + kg.sources(i, '함께 적용') if other not in rules
    ]


def _kept_line(name, row):
    """면제 뒤에도 남는 요건의 줄."""
    result = row['결과']
    if result == '부족':
        result += ' %s학점(면제받은 몫도 다른 %s 과목으로 채움)' % (row['부족'], name.replace(' 학점', ''))
    return '면제는 학점 인정이 아님 — 지금 이수한 %s에서 더해지지도 빠지지도 않음 | 기준 %s | %s' % (
        row['학생'],
        row['기준'],
        result,
    )


def exemption_effects(kg, picked, result):
    """→ {요건: 달라지는 것}. 영역을 면제하고 학점은 인정하지 않는 규정을 고른 질문이 아니면 None.
    면제하는 영역, 학점 인정 여부, 남는 요건, 원문이 정하지 않은 것은 그래프에서, 학생의 값은 판정 결과에서 읽는다."""
    rows = {row['요건']: row for row in result.get('요건별') or []}
    rules = _exemption_rules(kg, picked)
    claims = [claim for rule in rules for claim in kg.claims[rule]]
    areas = [
        area
        for rule in rules
        for area in kg.targets(rule, '면제')
        if kg.nodes[area]['kind'] == '영역' and kg.nodes[area]['name'] in rows
    ]
    gives_no_credit = any(c['관계'] == '학점 인정' and c['값'] is False and c['해결'] == '정함' for c in claims)
    if not areas or not gives_no_credit:
        return None

    out = {}
    for area in areas:
        row = rows[kg.nodes[area]['name']]
        out[row['요건']] = (
            '이미 이수해 채움 — 면제로 달라지는 것 없음'
            if row['결과'] == '충족'
            else '필수이수가 면제됨 — 이 영역의 과목을 듣지 않아도 됨'
        )
    kept = {i for rule in rules for i in kg.targets(rule, '유지')}
    requirements = {name: set(ids) for name, ids in my_record.row_ids(kg).items() if name in rows}
    for name, ids in requirements.items():
        if ids & kept:
            out[name] = _kept_line(name, rows[name])
    undecided = {
        claim['세부']
        for claim in claims
        if claim['해결'] == '원문이 정하지 않음'
        and claim['관계'] == '최소 이수학점'
        and any(ids & set(claim['대상']) for ids in requirements.values())
    }
    for detail in sorted(undecided):
        out[detail] = '원문이 정하지 않음'
    return out
