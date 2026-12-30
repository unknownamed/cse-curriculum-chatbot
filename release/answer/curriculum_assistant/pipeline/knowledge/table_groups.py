"""표를 묻는 질문에 쓰도록 표의 값을 프로그램이 미리 묶는다(작성 모델이 긴 표를 세거나 겹쳐 보지 않게). 값은 모두 그래프의 그 표에서 읽는다. evidence_expander가 부른다.

crossed   칸 값이 몇 가지뿐인 표(연계성 높음·적음·없음): 행마다·열마다 값별 이름
joined    열이 같은 표들에서 질문이 행을 둘 이상 말하면, 그 행들의 칸 값 짝마다 열 이름
mixed     이수구분이 섞인 과목 표(수강제한 목록 등): 이수구분마다·표의 행마다 과목, 과목 수, 학점 합
areas     '균형교양(4영역)'처럼 영역을 번호로만 적은 칸: 번호가 가리키는 영역 이름과 그 행의 과목
extremes  학기처럼 이어지는 숫자 칸에서 '가장 많은·적은' 것을 물으면 행마다 가장 큰 값·작은 값과 그 칸"""

import os
import re

FEW = 4  # 칸 값이 이보다 많으면 묶지 않음
SMALL = 60  # 과목이 이보다 많은 묶음(교양 영역 전체 등)은 다루지 않음
_HEAD = re.compile(r'^(.+?)(?:과|와)의\s*(\S+)$')


def crossed(kg, nid):
    """행 이름 칸 하나와, 같은 몇 가지 값만 쓰는 칸 셋 이상으로 된 표 → 행마다·열마다 값별 이름. 아니면 None. 예: '연계성이 높은 역량은?'"""
    rows = [r['values'] for r in kg.nodes[nid].get('member_rows') or []]
    cols = list(dict.fromkeys(k for r in rows for k in r))
    if len(rows) < 2 or len(cols) < 4:
        return None
    head, rest = cols[0], cols[1:]
    cells = [r.get(c) for r in rows for c in rest]
    if not all(isinstance(x, str) and x for x in cells + [r.get(head) for r in rows]):
        return None
    kinds, row_names = set(cells), {r[head] for r in rows}
    if len(kinds) > FEW or len(kinds) * 2 > len(cells) or len(row_names) != len(rows) or kinds & row_names:
        return None
    cut = {c: _HEAD.match(c) for c in rest}
    name = {c: (cut[c].group(1) if all(cut.values()) else c) for c in rest}
    order = sorted(kinds, key=cells.index)

    def by_value(pairs):
        """[(이름, 칸 값)…] → {칸 값: [이름…]}."""
        return {v: [n for n, x in pairs if x == v] for v in order if any(x == v for _n, x in pairs)}

    return {
        '항목': kg.name(nid),
        '행마다 칸 값별 이름': {r[head]: by_value([(name[c], r[c]) for c in rest]) for r in rows},
        '열마다 칸 값별 이름': {name[c]: by_value([(r[head], r[c]) for r in rows]) for c in rest},
    }


def _letters(t):
    """글자·숫자만 남긴 글."""
    return re.sub(r'[^0-9A-Za-z가-힣]+', '', str(t))


def _rows_said(rows, question):
    """질문에 나온 행 이름들. 행 이름에 함께 붙은 끝말('…역량')은 질문에서 빠질 수 있다."""
    tail = os.path.commonprefix([r[::-1] for r in rows])[::-1]
    said = []
    for r in rows:
        short = _letters(r[: -len(tail)]) if tail else ''
        if _letters(r) in question or (len(short) >= 2 and short in question):
            said.append(r)
    return said


def joined(groups, question):
    """열 이름이 같은 표들(crossed의 결과)의 행이 질문에 둘이나 셋 나오면 {'학과교육목표4=연계성 적음, 글로벌역량=연계성 적음': ['연구능력'], …}. 아니면 None."""
    question, by_cols = _letters(question), {}
    for g in groups:
        rows, cols = g.get('행마다 칸 값별 이름'), g.get('열마다 칸 값별 이름')
        if rows and cols:
            by_cols.setdefault(tuple(cols), []).extend((r, rows[r]) for r in _rows_said(rows, question))
    for cols, hits in by_cols.items():
        if not 2 <= len(hits) <= 3:
            continue
        out = {}
        for c in cols:
            pair = ', '.join('%s=%s' % (r, next(v for v, names in by.items() if c in names)) for r, by in hits)
            out.setdefault(pair, []).append(c)
        return {'항목': '질문에 나온 행들을 함께 본 칸 값', '칸 값의 짝마다 이름': out}
    return None


def _sum(kg, ids):
    """과목들의 수·학점 합·이름(학수번호). 학점이 없는 과목이 있으면 합은 빼고."""
    attrs = [kg.nodes[c]['attrs'] for c in ids]
    out = {'과목 수': len(ids)}
    if all(isinstance(x.get('credits'), (int, float)) for x in attrs):
        out['학점 합'] = sum(x['credits'] for x in attrs)
    out['과목'] = ['%s(%s)' % (kg.nodes[c]['name'], kg.nodes[c]['attrs'].get('code')) for c in ids]
    return out


def mixed(kg, nid, cids, value_rows=()):
    """이수구분이 둘 이상 섞인 과목 표 → 이수구분마다(표의 행이 과목을 여럿 담으면 행마다도) 과목·과목 수·학점 합. 아니면 None. 예: '수강제한 교양이 몇 과목이야?'"""
    ids = list(dict.fromkeys(cids))
    by = {}
    for c in ids:
        by.setdefault(kg.nodes[c]['attrs'].get('classification'), []).append(c)
    if not 2 <= len(ids) <= SMALL or len(by) < 2 or None in by:
        return None
    out = {'항목': kg.name(nid), '전체 과목 수': len(ids), '이수구분마다': {k: _sum(kg, v) for k, v in by.items()}}
    by_code = {kg.nodes[c]['attrs'].get('code'): c for c in ids}
    names = {kg.nodes[c]['name'] for c in ids}
    lines = {}
    for row in value_rows or ():
        lists = [v for v in row.values() if isinstance(v, list) and v and all(isinstance(x, str) for x in v)]
        codes = next((v for v in lists if all(x in by_code for x in v)), None)
        label = next((v for v in lists if v is not codes and not set(v) & (names | set(by_code))), None)
        if codes and label:
            lines['/'.join(label)] = _sum(kg, [by_code[x] for x in codes])
    if len(lines) > 1:
        out['표의 행마다'] = lines
    return out


_NUMBERED = re.compile(r'^(.+?)\((\d+)영역\)$')


def _area_names(kg):
    """(원문 구분 명칭, 영역 번호) → 영역 이름. 번호는 영역 항목의 '교양 영역' 칸('4. 자연과학…')에서 읽는다."""
    out = {}
    for n in kg.nodes.values():
        if n['kind'] != '영역':
            continue
        f = {x.get('label'): str(x.get('value')) for x in n.get('facts') or []}
        m = re.match(r'(\d+)\.', f.get('교양 영역', ''))
        if m and f.get('원문 구분 명칭'):
            out[(f['원문 구분 명칭'], m.group(1))] = n['name']
    return out


def areas(kg, nid, rows):
    """칸 값이 '균형교양(4영역)' 꼴인 표 → {'균형교양(4영역) = 4번 영역 자연과학기술의이해': [과목명…]}. 그런 칸이 없으면 None."""
    rows = [r for r in rows or [] if isinstance(r, dict)]
    cols = dict.fromkeys(k for r in rows for k in r)
    cell = next((k for k in cols if all(_NUMBERED.match(str(r.get(k) or '')) for r in rows)), None)
    if not cell:
        return None
    title = _area_names(kg)
    out = {}
    for r in rows:
        group, no = _NUMBERED.match(str(r[cell])).groups()
        name = title.get((group, no))
        course = r.get('과목명')
        if not name or not course:
            return None
        out.setdefault('%s = %s번 영역 %s' % (r[cell], no, name), []).append(course)
    return {'항목': kg.name(nid), '영역마다 과목': out}


_MOST = re.compile(r'가장|제일|최다|최댓|최솟')


def extremes(kg, nid, rows, question):
    """숫자만 다른 이름의 칸이 셋 이상 이어지는 표('배분 계획 1학년 1학기' … '4학년 2학기')에서 행마다 가장 큰 값·작은 값과 그 칸.
    질문이 가장 많은·적은 것을 묻지 않았거나 그런 칸이 없으면 None. 예: '전공을 제일 많이 듣는 학기는?'"""
    rows = [r for r in rows or [] if isinstance(r, dict)]
    if not _MOST.search(str(question or '')) or len(rows) < 2:
        return None
    series = {}
    for k in dict.fromkeys(k for r in rows for k in r):
        series.setdefault(re.sub(r'\d+', '#', k), []).append(k)
    out = {}
    for cols in series.values():
        if len(cols) < 3 or not re.search(r'\d', cols[0]):
            continue
        head = os.path.commonprefix(cols)
        head = head[: head.rfind(' ') + 1]  # 칸 이름에 함께 붙은 앞말
        for r in rows:
            numbers = {
                c[len(head) :]: r[c]
                for c in cols
                if isinstance(r.get(c), (int, float)) and not isinstance(r.get(c), bool)
            }
            if len(numbers) >= 2:
                out[_row_name(r)] = _largest_smallest(numbers, blank=len(numbers) < len(cols))
    return {'항목': kg.name(nid), '행마다 가장 큰 값과 가장 작은 값의 칸': out} if out else None


def _row_name(r):
    """행의 글자 칸들을 이은 이름. 약어 풀이 칸은 뒤에 괄호로."""
    words = dict.fromkeys(v for k, v in r.items() if isinstance(v, str) and v != '빈칸' and not k.endswith('풀이'))
    notes = [' (%s)' % v for k, v in r.items() if k.endswith('풀이') and isinstance(v, str)]
    return ' · '.join(words) + ''.join(notes)


def _largest_smallest(numbers, blank):
    """{칸: 수} → '가장 큰 값 …: 칸들 | 가장 작은 값 …: 칸들'. blank: 비어 있는 칸이 있었는가."""
    high, low = max(numbers.values()), min(numbers.values())

    def at(x):
        """그 값을 가진 칸들."""
        return ', '.join(c for c, v in numbers.items() if v == x)

    text = '가장 큰 값 %s: %s | 가장 작은 값 %s: %s' % (high, at(high), low, at(low))
    return text + (' | 빈칸은 견주지 않음' if blank else '')
