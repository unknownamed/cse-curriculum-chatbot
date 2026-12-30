"""요건마다 편성표의 과목에서 이수한 것을 뺀 목록과 그 수 — '전공선택 뭐 남았어?', '안 들은 과목 알려줘'.

어느 과목이 어느 요건에 드는지는 그래프의 영역으로 정한다. 과목·요건 이름을 코드에 따로 적지 않는다."""

import re

from . import judging, my_record, question_focus
from .course_status import grade, requirement_rows, with_credits

LEFT = '이수하지 않은 과목(편성표에서 이수한 과목을 뺀 나머지 — 꼭 들어야 한다는 뜻은 아님)'
MUST = '이수하지 않은 과목(편성표에서 이수한 과목을 뺀 나머지)'  # 묶음이 모두 전공필수일 때
COUNT = '편성표 과목 수'
LARGEST_SET = 45  # 이보다 큰 묶음(교양 영역 등)은 이수하지 않은 과목을 물은 때만 싣는다
_NAMES_ONLY = 70  # 이보다 길면 학점 없이 이름만


def _areas(kg, name, only=None):
    """요건 이름이나 영역 이름 → 그래프의 영역들. only가 있으면 그 이름의 영역만(채우지 못한 영역)."""

    def areas_named(names):
        return [i for i, n in kg.nodes.items() if n['kind'] == '영역' and n['name'] in names]

    if only:
        return areas_named(only)
    ids = my_record.row_ids(kg).get(name) or areas_named([name])
    direct = [i for i in ids if kg.nodes[i]['kind'] == '영역']
    return direct or list(
        dict.fromkeys(
            source for i in ids for source in kg.sources(i, '요건', '필수 이수') if kg.nodes[source]['kind'] == '영역'
        )
    )


def course_ids(kg, name, only=None):
    """그 요건에 드는 편성표 과목들."""
    from ..knowledge.evidence_expander import area_courses

    return {course for area in _areas(kg, name, only) for course in area_courses(kg, area)}


def whom_for(kg, node):
    """듣는 학생이 원문에 따로 적힌 과목의 표시(' — 유학생 대상 강좌'). 표시가 없으면 누구나 고를 수 있는 과목으로 읽힌다."""
    who = [kg.nodes[s]['name'] for s in kg.sources(node['id'], '유학생 대상 표시')]
    return ' — %s 대상 강좌' % ', '.join(who) if who else ''


def untaken(kg, name, courses, big=False, only=None, seen=None, done=None):
    """{편성표 과목 수: …, 이수하지 않은 과목: …}. 과목이 딸리지 않은 요건이거나, 묶음이 커서 싣지 않거나(big이면 실음), 이미 실은 묶음(seen)이면 None."""
    ids = course_ids(kg, name, only)
    nodes = [n for n in kg.courses.values() if n['id'] in ids]
    if len(nodes) < 2 or (len(nodes) > LARGEST_SET and not big):
        return None
    if seen is not None:  # '전공필수 학점'과 '전공필수 과목'은 같은 과목들이다
        if ids in seen:
            return None
        seen.append(ids)
    states = {n['id']: _untaken_state(kg, n, courses) for n in nodes}
    left = [(n, states[n['id']]) for n in nodes if states[n['id']] is not None]
    kinds = {n['attrs'].get('classification') for n in nodes}
    # 전공 전체처럼 이수구분이 섞인 묶음은 이수구분 → 학년·학기로 나눈다
    by_kind = len(kinds) > 1 and all(n['attrs'].get('year') for n in nodes)

    total = ('아직 채우지 못한 영역(%s)의 ' % ', '.join(only) if only else '') + _count_line(nodes, states)
    if by_kind:
        total = {'모두': total}
        for kind in sorted(kinds):
            total[kind] = _count_line([n for n in nodes if n['attrs'].get('classification') == kind], states)
    cell = {COUNT: total}
    if left:
        many_areas = len({n['attrs'].get('area') for n in nodes}) > 1
        groups = _grouped(left, by_kind, many_areas, done or {})
        cell[MUST if kinds == {'전공필수'} else LEFT] = {
            key: dict(sorted(group.items())) if by_kind else group for key, group in sorted(groups.items())
        }
    return cell


def _untaken_state(kg, node, courses):
    """이수하지 않은 과목에 붙일 말. 이수했으면 None."""
    rows = my_record._find(kg, node, courses)
    if any(grade(row) in judging.PASS_GRADES for row in rows):
        return None
    if any(not grade(row) for row in rows):
        state = ' — 지금 듣는 중'
    else:
        state = ' — 들었지만 학점을 얻지 못함' if rows else ''
    return state + whom_for(kg, node)


def _count_line(nodes, states):
    """'21과목 = 이수한 과목 9 + 아직 이수하지 않은 과목 12(지금 듣는 과목 2 + 그 밖에 10)'."""
    left = [states[n['id']] for n in nodes if states[n['id']] is not None]
    taking = sum('지금 듣는' in state for state in left)
    return '%d과목 = 이수한 과목 %d + 아직 이수하지 않은 과목 %d%s' % (
        len(nodes),
        len(nodes) - len(left),
        len(left),
        '(지금 듣는 과목 %d + 그 밖에 %d)' % (taking, len(left) - taking) if taking else '',
    )


def _grouped(left, by_kind, many_areas, done):
    """이수하지 않은 과목을 편성 학기(전공)나 영역(교양)으로 묶은 것."""
    groups = {}
    for node, state in left:
        attrs = node['attrs']
        if attrs.get('year'):
            key = question_focus._offered(node)
        elif many_areas:
            filled = done.get(str(attrs.get('area')).replace('·', ''))
            key = attrs.get('area') + {True: '(요건을 이미 채운 영역)', False: '(요건을 아직 못 채운 영역)'}.get(
                filled, ''
            )
        else:
            key = '과목'
        group = groups.setdefault(attrs.get('classification'), {}) if by_kind else groups
        text = node['name'] if len(left) > _NAMES_ONLY else with_credits(node)
        group.setdefault(key, []).append(text + state)
    return groups


def filled_areas(result):
    """{교양 영역 이름: 그 영역의 요건을 채웠는가}. 이미 채운 영역의 다른 과목을 남았다고 하지 않게 표시하는 데 쓴다."""
    filled = {}
    for row in requirement_rows(result):
        if ' 가운데 ' in str(row.get('기준')) or row['요건'] == '미래설계':
            filled[row['요건']] = row['결과'] == '충족'
        if row['요건'] == '균형교양 영역' and row['결과'] in ('충족', '부족'):
            for area in re.findall(r'([가-힣]+) \d+과목', str(row.get('학생'))):
                filled[area] = area not in (row.get('빠진 영역') or [])
    return filled


def overview(kg, result, courses):
    """어느 요건인지 말하지 않고 안 들은 과목을 물었을 때: 모자란 요건마다 들을 수 있는 과목과, 전공선택 과목.
    작은 요건들을 담는 큰 요건(기초교양·전공 학점)은 작은 쪽만 싣는다."""
    rows = requirement_rows(result)
    sets = {row['요건']: course_ids(kg, row['요건']) for row in rows}
    seen, cell = [], {}
    for row in rows:
        name, areas = row['요건'], row.get('빠진 영역')
        holds_smaller = any(ids and ids < sets[name] for ids in sets.values())
        if row['결과'] != '부족' or holds_smaller:
            continue
        if ' 가운데 ' in str(row.get('기준')):
            cell[name] = row['기준']
            continue
        left = untaken(kg, name, courses, big=bool(areas), only=areas, seen=seen)
        if left and (LEFT in left or MUST in left):
            cell[name] = left
        elif left is None and len(sets[name]) == 1 and row.get('빠진 과목'):
            cell[name] = {MUST: list(row['빠진 과목'])}  # 과목이 하나뿐인 요건(미래설계)
    if '전공선택 학점' not in cell:
        electives = untaken(kg, '전공선택 학점', courses, seen=seen)
        if electives and LEFT in electives:
            cell['전공선택 학점'] = electives
    return cell


def names_listed(cell, inside=False):
    """물은 항목 안에 실린 '이수하지 않은 과목'의 줄들."""
    if isinstance(cell, dict):
        return [text for key, value in cell.items() for text in names_listed(value, inside or key in (LEFT, MUST))]
    return list(cell) if inside and isinstance(cell, list) else []
