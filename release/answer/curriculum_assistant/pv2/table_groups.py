"""[12-25] 표를 작성 모델이 눈으로 훑어 세거나 겹쳐 보다 틀리던 두 꼴을 프로그램이 묶어 준다. 값은 모두 그래프의 그 표에서 읽는다(낱말 목록·문항별 분기 없음).
 ① 칸 값이 몇 가지뿐인 표(연계성 높음·적음·없음): 행마다·열마다 값별 이름   ② 이수구분이 섞인 과목 표(수강제한 목록 등): 이수구분마다, 표의 행마다 과목·과목 수·학점 합
 ③ '균형교양(4영역)'처럼 영역을 번호로만 적은 칸: 번호가 가리키는 영역 이름(1쪽 표의 번호)과 그 영역의 행   ④ 열이 같은 표들에서 질문이 행을 둘 이상 말하면 그 행들의 칸 값 짝마다 열 이름
 ⑤ 숫자 칸이 학기처럼 이어지는 표에서 '가장 많은·적은' 칸을 물으면 행마다 가장 큰 값·작은 값과 그 칸"""
import os
import re

FEW = 4        # 칸 값이 이보다 많으면 묶지 않음
SMALL = 60     # 과목이 이보다 많은 묶음(교양 영역 전체 등)은 다루지 않음
_HEAD = re.compile(r'^(.+?)(?:과|와)의\s*(\S+)$')


def crossed(kg, nid):
    """행 이름 칸 하나와, 같은 몇 가지 값만 쓰는 칸 셋 이상으로 된 표 → 묶은 이름. 아니면 None."""
    rows = [r['values'] for r in kg.nodes[nid].get('member_rows') or []]
    cols = list(dict.fromkeys(k for r in rows for k in r))
    if len(rows) < 2 or len(cols) < 4: return None
    head, rest = cols[0], cols[1:]
    cells = [r.get(c) for r in rows for c in rest]
    if not all(isinstance(x, str) and x for x in cells + [r.get(head) for r in rows]): return None
    kinds = set(cells)
    if len(kinds) > FEW or len(kinds) * 2 > len(cells) or len({r[head] for r in rows}) != len(rows) or kinds & {r[head] for r in rows}: return None
    cut = {c: _HEAD.match(c) for c in rest}
    name = {c: (cut[c].group(1) if all(cut.values()) else c) for c in rest}
    order = sorted(kinds, key=cells.index)
    by = lambda pairs: {v: [n for n, x in pairs if x == v] for v in order if any(x == v for _n, x in pairs)}
    return {'항목': kg.name(nid), '행마다 칸 값별 이름': {r[head]: by([(name[c], r[c]) for c in rest]) for r in rows},
            '열마다 칸 값별 이름': {name[c]: by([(r[head], r[c]) for r in rows]) for c in rest}}


def joined(groups, question):
    """열 이름이 같은 표들(crossed)의 행이 질문에 둘 이상 나오면 {'학과교육목표4=연계성 적음, 글로벌역량=연계성 적음': ['연구능력'], …}. 두 목록을 눈으로 겹쳐 보다 틀리던 것(HOLDOUT16:L145·L160). 아니면 None."""
    flat = lambda t: re.sub(r'[^0-9A-Za-z가-힣]+', '', str(t)); q, by_cols = flat(question), {}
    for g in groups:
        rows, cols = g.get('행마다 칸 값별 이름'), g.get('열마다 칸 값별 이름')
        if not rows or not cols: continue
        tail = os.path.commonprefix([r[::-1] for r in rows])[::-1]   # 행 이름에 함께 붙은 끝말('…역량')은 질문에서 빠질 수 있다
        said = [r for r in rows if flat(r) in q or (tail and len(flat(r[:-len(tail)])) >= 2 and flat(r[:-len(tail)]) in q)]
        by_cols.setdefault(tuple(cols), []).extend((r, rows[r]) for r in said)
    for cols, hits in by_cols.items():
        if not 2 <= len(hits) <= 3: continue
        out = {}
        for c in cols: out.setdefault(', '.join('%s=%s' % (r, next(v for v, names in by.items() if c in names)) for r, by in hits), []).append(c)
        return {'항목': '질문에 나온 행들을 함께 본 칸 값', '칸 값의 짝마다 이름': out}
    return None


def _sum(kg, ids):
    a = [kg.nodes[c]['attrs'] for c in ids]
    out = {'과목 수': len(ids)}
    if all(isinstance(x.get('credits'), (int, float)) for x in a): out['학점 합'] = sum(x['credits'] for x in a)
    out['과목'] = ['%s(%s)' % (kg.nodes[c]['name'], kg.nodes[c]['attrs'].get('code')) for c in ids]
    return out


def mixed(kg, nid, cids, value_rows=()):
    """이수구분이 둘 이상 섞인 과목 표 → 이수구분마다(표의 행이 과목을 여럿 담으면 행마다도) 과목·과목 수·학점 합. 아니면 None."""
    ids = list(dict.fromkeys(cids)); by = {}
    for c in ids: by.setdefault(kg.nodes[c]['attrs'].get('classification'), []).append(c)
    if not 2 <= len(ids) <= SMALL or len(by) < 2 or None in by: return None
    out = {'항목': kg.name(nid), '전체 과목 수': len(ids), '이수구분마다': {k: _sum(kg, v) for k, v in by.items()}}
    code = {kg.nodes[c]['attrs'].get('code'): c for c in ids}; names = {kg.nodes[c]['name'] for c in ids}; lines = {}
    for d in value_rows or ():
        lists = [v for v in d.values() if isinstance(v, list) and v and all(isinstance(x, str) for x in v)]
        hit = next((v for v in lists if all(x in code for x in v)), None)
        label = next((v for v in lists if v is not hit and not set(v) & (names | set(code))), None)
        if hit and label: lines['/'.join(label)] = _sum(kg, [code[x] for x in hit])
    if len(lines) > 1: out['표의 행마다'] = lines
    return out


_NUMBERED = re.compile(r'^(.+?)\((\d+)영역\)$')


def areas(kg, nid, rows):
    """칸 값이 '균형교양(4영역)' 꼴인 표 → {'균형교양(4영역) = 4번 영역 자연과학기술의이해': [과목명…]}. 번호와 이름은 그래프의 영역 항목(원문 구분 명칭·교양 영역 칸)에서 읽는다. 없으면 None."""
    rows = [r for r in rows or [] if isinstance(r, dict)]
    cell = next((k for k in dict.fromkeys(k for r in rows for k in r) if rows and all(_NUMBERED.match(str(r.get(k) or '')) for r in rows)), None)
    if not cell: return None
    title = {}
    for n in kg.nodes.values():
        if n['kind'] != '영역': continue
        f = {x.get('label'): str(x.get('value')) for x in n.get('facts') or []}; m = re.match(r'(\d+)\.', f.get('교양 영역', ''))
        if m and f.get('원문 구분 명칭'): title[(f['원문 구분 명칭'], m.group(1))] = n['name']
    out = {}
    for r in rows:
        group, no = _NUMBERED.match(str(r[cell])).groups(); name = title.get((group, no)); course = r.get('과목명')
        if not name or not course: return None
        out.setdefault('%s = %s번 영역 %s' % (r[cell], no, name), []).append(course)
    return {'항목': kg.name(nid), '영역마다 과목': out}


_MOST = re.compile(r'가장|제일|최다|최댓|최솟')


def extremes(kg, nid, rows, question):
    """숫자만 다른 이름의 칸이 셋 이상 이어지는 표('배분 계획 1학년 1학기' … '4학년 2학기')에서 행마다 가장 큰 값·작은 값과 그 칸. 여덟 칸을 눈으로 견주다 틀리던 것(X112_01). 가장 많은·적은 것을 묻지 않았으면 None."""
    rows = [r for r in rows or [] if isinstance(r, dict)]
    if not _MOST.search(str(question or '')) or len(rows) < 2: return None
    series = {}
    for k in dict.fromkeys(k for r in rows for k in r): series.setdefault(re.sub(r'\d+', '#', k), []).append(k)
    out = {}
    for cols in series.values():
        if len(cols) < 3 or not re.search(r'\d', cols[0]): continue
        head = os.path.commonprefix(cols); head = head[:head.rfind(' ') + 1]
        for r in rows:
            got = {c[len(head):]: r[c] for c in cols if isinstance(r.get(c), (int, float)) and not isinstance(r.get(c), bool)}
            if len(got) < 2: continue
            name = ' · '.join(dict.fromkeys(v for k, v in r.items() if isinstance(v, str) and v != '빈칸' and not k.endswith('풀이'))) + ''.join(' (%s)' % v for k, v in r.items() if k.endswith('풀이') and isinstance(v, str))
            hi, lo = max(got.values()), min(got.values()); at = lambda x: ', '.join(c for c, v in got.items() if v == x)
            out[name] = '가장 큰 값 %s: %s | 가장 작은 값 %s: %s' % (hi, at(hi), lo, at(lo)) + (' | 빈칸은 견주지 않음' if len(got) < len(cols) else '')
    return {'항목': kg.name(nid), '행마다 가장 큰 값과 가장 작은 값의 칸': out} if out else None
