"""성적표를 넣은 학생이 성적표에 없는 과목도 이수했다고 말했을 때, 성적표 기준 값과 그 과목까지 넣은 값을 둘 다 적는다. 모델을 부르지 않는다.

attach_more가 졸업 판정(judged)을 한 번 더 돌려 달라지는 요건의 두 값을 작성 입력에 더한다. stages/compose가 said_courses의 이름으로 부른다.
말한 과목은 성적표에서 확인되지 않은 것이라 한쪽 값만 답하지 않게 질문 풀이와 '물은 항목'에도 두 값을 적는다."""

import re

from ..added_documents.base_curriculum import base_only, unchanged
from ..graduation import transcript_cleanup
from .course_reader import fact, index, kind
from .said_courses_table import described
from .told_courses import LEFT, told

MORE = '성적표에 없는 과목을 더한 셈'


def _flat(text):
    """빈칸을 뗀 글."""
    return re.sub(r'\s+', '', str(text))


@base_only(unchanged(1))
def attach_more(kg, note, sel, said, state, judged, own=None):
    """'성적표엔 없는데 알고리즘도 들었어요. 전필 얼마 남아요?' — 성적표에 한 번도 없는 과목을 이수했다고 말했을 때만 두 값을 적는다.
    judged(kg, state)는 (판정, 센 과목들) 또는 None, own은 2026 기준으로 셈해 달라고 한 학생의 학번."""
    if not said or sel.get('route') in ('GUARD', 'OUT_OF_SCOPE'):
        return note
    got = told(kg, said, bool(own))
    if not got or not got[0]:
        return note
    names, now = got
    q = str(said[-1])
    if not now and not LEFT.search(q):
        return note
    if re.search(r'성적표\s*(?:기준)?(?:으로|대로)만', q):
        return note  # 성적표 값만 청함
    new = _not_in_transcript(kg, state, names)
    if not new:
        return note
    before = judged(kg, dict(state, jolup=None, transcript=dict(state['transcript'], wagle_summary={})))
    after = judged(kg, _with_courses(kg, state, new))
    if not before or not after or len(after[1]) != len(before[1]) + len(new):
        return note
    before, after = _by_requirement(before), _by_requirement(after)
    rows = _changed_rows(before, after)
    if not rows:
        return note
    if not now and re.search(r'(?:끝나|들으|이수하|통과하|마치|채우)면', q):  # '지금 듣는 빅데이터도 끝나면 그땐?'
        return _with_supposed(kg, note, sel, state, judged, new, before, after)
    return _with_both_values(kg, note, q, new, rows, before, after)


def _not_in_transcript(kg, state, names):
    """성적표에 학수번호로도 이름으로도 없는 과목."""
    by_name = index(kg)[1]
    courses = state['transcript'].get('courses') or []
    codes = {str(c.get('학수번호') or '') for c in courses}
    taken = {_flat(c.get('과목명') or '') for c in courses}
    return [n for n in names if by_name[n]['attrs'].get('code') not in codes and _flat(by_name[n]['name']) not in taken]


def _with_courses(kg, state, names):
    """성적표에 과목을 이수한 것으로 더한 사본(받은 성적표는 그대로)."""
    by_name, base = index(kg)[1], state['transcript']
    courses = list(base.get('courses') or []) + [_transcript_row(by_name[n]) for n in names]
    added = dict(state, transcript=dict(base, wagle_summary={}, courses=courses), jolup=None)
    return transcript_cleanup.state(kg, added)


def _transcript_row(node):
    """그 과목을 통과한 것으로 적은 성적표 한 줄."""
    area = fact(node, '영역')
    return {
        '년도': None,
        '학기': None,
        '이수구분': str(kind(node)) + ('-' + re.sub(r'[·ㆍ・]', '', area) if area else ''),
        '학수번호': node['attrs'].get('code'),
        '과목명': node['name'],
        '학점': node['attrs'].get('credits') or 0,
        '설계학점': None,
        '성적': 'P',
    }


def _by_requirement(judgment):
    return {r['요건']: r for r in judgment[0].get('요건별') or []}


def _shown(row):
    """요건 하나의 판정을 적은 글: '18(3학점 부족, 빠진 과목 알고리즘)'."""
    return '%s(%s%s)' % (
        row.get('학생'),
        '%s학점 부족' % row['부족'] if row.get('부족') else row.get('결과'),
        ', 빠진 과목 %s' % ', '.join(row['빠진 과목']) if row.get('빠진 과목') else '',
    )


def _changed_rows(before, after):
    """과목을 넣으면 달라지는 요건과 두 값."""
    return [
        {
            '요건': name,
            '기준': row.get('기준'),
            '두 값': '성적표로는 %s, 말씀하신 과목까지 넣으면 %s' % (_shown(before[name]), _shown(row)),
        }
        for name, row in after.items()
        if name in before and _shown(before[name]) != _shown(row)
    ]


# ---------------- 두 값 적기 ----------------
def _with_both_values(kg, note, q, new, rows, before, after):
    """작성 모델은 질문 풀이와 '물은 항목'의 값을 답으로 옮긴다. 거기에 '가정'·'듣지 않음'이 남아 있으면 한쪽 값만 답하므로 그 자리에도 두 값을 적는다."""
    by_name = index(kg)[1]
    left = [name for name, row in after.items() if row.get('결과') != '충족']
    cell = {
        '성적표에 없는데 이수했다고 말씀하신 과목': [described(by_name[n]) for n in new],
        '달라지는 요건': rows,
        '답할 때': "답에서 물은 요건마다 '두 값'을 줄이지 말고 함께 적음 — 말씀하신 과목은 성적표에서 확인되지 않은 것이라 한쪽 값만 적으면 틀린 답이 됨",
        '말씀하신 과목까지 넣었을 때 남는 요건': left
        or '없음 — 말씀하신 내용이 맞다면 확인한 요건은 모두 충족(졸업 확정은 아님)',
    }
    names = ', '.join(new)
    note = dict(note)
    note['질문 풀이'] = (
        "학생은 성적표에 없는 %s 과목을 이미 이수했다고 말한다(가정이 아님). 이 말을 바탕으로 '%s'라고 했으므로, 물은 것을 성적표 기준 값과 %s까지 넣은 값 두 가지로 묻는다. 답의 첫 문장은 '성적표 기준으로는'으로 시작해 물은 요건이 성적표로는 충족인지, 아니면 몇 학점 모자라고 빠진 과목이 무엇인지(이름까지) 적고, 둘째 문장은 '말씀하신 %s까지 넣으면'으로 시작해 같은 요건이 충족인지, 아니면 몇 학점 모자라고 빠진 과목이 무엇인지(이름까지) 적는다"
        % (names, q.strip(), names, names)
    )
    if isinstance(note.get('물은 항목'), dict):
        note['물은 항목'] = _asked_with_both(note['물은 항목'], new, rows, before, after)
    return dict(note, **{MORE: cell})


def _asked_with_both(asked, new, rows, before, after):
    """'물은 항목'의 과목·요건 칸을 두 값으로 바꾼 사본."""
    asked = dict(asked)
    asked.pop('가정한 결과', None)
    if isinstance(asked.get('과목'), dict):
        asked['과목'] = {
            name: (
                re.sub(r'^이수 내역에 없음 — 듣지 않음', '성적표에는 없으나 이수했다고 말씀하심', str(cell))
                if name in new
                else cell
            )
            for name, cell in asked['과목'].items()
        }
    if isinstance(asked.get('요건'), dict):
        changed = {r['요건']: r for r in rows}
        asked['요건'] = {
            name: _both_values(changed[name], before[name], after[name], cell) if name in changed else cell
            for name, cell in asked['요건'].items()
        }
    return asked


def _both_values(row, before, after, cell):
    """'물은 항목'의 한 요건을 두 값으로. 앞으로 들을 학점은 이름이 비슷한 요건(교양 학점·교양 잔여학점)과 섞이지 않게 붙어 있던 설명까지 옮긴다."""
    out = {'기준': row['기준'], '두 값': row['두 값']}
    more = cell.get('앞으로 더 들어야 하는 학점') if isinstance(cell, dict) else None
    if more:
        out['앞으로 더 들어야 하는 학점'] = '성적표로는 %s학점, 말씀하신 과목까지 넣으면 %s학점%s' % (
            before.get('부족') or 0,
            after.get('부족') or 0,
            ''.join(re.findall(r'\(.*\)', str(more))[:1]),
        )
    return out


# ---------------- 앞으로 이수할 과목까지 넣기 ----------------
def _with_supposed(kg, note, sel, state, judged, new, before, after):
    """앞에서 성적표에 없는 과목을 이수했다고 말한 뒤 '이것도 끝나면'이라고 이어 물음 — 이름이 정확히 맞는 과목만, 앞에서 말한 과목과 함께 넣은 값을 적는다."""
    more = _supposed_courses(kg, sel, new)
    without = _without_courses(kg, state, more) if more else None
    if not without:
        return note
    end = judged(kg, _with_courses(kg, without, new + more))
    if not end or len(end[1]) != len(judged(kg, _with_courses(kg, without, new))[1]) + len(more):
        return note
    said, every = ', '.join(new), ', '.join(new + more)
    values = {
        name: '%s까지 모두 넣으면 %s — 그 전에는 성적표 기준 %s, %s까지만 넣으면 %s'
        % (every, _shown(row), _shown(before[name]), said, _shown(after[name]))
        for name, row in _by_requirement(end).items()
        if name in after and name in before and _shown(after[name]) != _shown(row)
    }
    if not values:
        return note
    asked = note.get('물은 항목')
    of_asked = {k: v for k, v in values.items() if isinstance(asked, dict) and k in (asked.get('요건') or {})}
    keep = of_asked or values
    wanted = '이수 결과가 어떻게 달라지는지'
    if len(keep) < len(values):
        wanted = '%s이 얼마가 되는지만' % ', '.join(keep)
    reading = (
        "학생은 앞에서 성적표에 없는 %s 과목을 이미 이수했다고 말했고, 이번에는 %s까지 이수하면 %s 묻는다. %s 과목을 모두 넣어 셈한 값으로 답한다 — %s. 이 값에는 성적표에서 확인되지 않은 %s 과목이 들어 있다고 함께 적는다"
        % (said, ', '.join(more), wanted, every, '; '.join('%s은 %s' % (k, v) for k, v in keep.items()), said)
    )
    cell = {
        '성적표에 없는데 이수했다고 말씀하신 과목': new,
        '이수한다고 가정한 과목': more,
        '답할 때': "이수 내역의 '성적이 아직 없는 과목을 모두 통과했을 때' 값은 말씀하신 과목이 빠진 값이라 쓰지 않음",
    }
    return dict(note, **{'질문 풀이': reading, '물은 항목': {'요건': keep}, MORE: cell})


def _supposed_courses(kg, sel, new):
    """고르기가 이수한다고 가정한 과목들. 이름이 하나라도 안 맞거나, 빼는 과목·학점 가정이 섞였거나, 이미 말한 과목이면 None."""
    asks = [r for r in sel.get('물은 것') or [] if isinstance(r, dict) and r.get('연산') == '가정']
    supposed = [r.get('가정') or {} for r in asks]
    by_name = index(kg)[1]
    called = dict.fromkeys(str(n) for r in supposed for n in r.get('더할 과목') or [])
    names = [next((k for k in by_name if _flat(k) == _flat(n)), None) for n in called]
    if None in names or any(r.get('뺄 과목') or r.get('학점') for r in supposed) or set(names) & set(new):
        return None
    return names


def _without_courses(kg, state, names):
    """성적이 아직 없는 그 과목들을 뺀 성적표. 이미 성적이 있는 과목(재수강 등)이면 None."""
    codes = {index(kg)[1][n]['attrs'].get('code') for n in names}
    base = state['transcript']
    courses = base.get('courses') or []
    if any(c.get('학수번호') in codes and str(c.get('성적') or '').strip() for c in courses):
        return None
    return dict(state, transcript=dict(base, courses=[c for c in courses if c.get('학수번호') not in codes]))
