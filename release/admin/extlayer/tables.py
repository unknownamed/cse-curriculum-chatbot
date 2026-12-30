"""표를 줄·칸 그대로 읽기.

- 합친 칸은 칸 테두리(좌표)로 가린다: 한 칸이 걸친 줄·칸 번호를 모두 구해, 그 값을 걸친 줄·칸에 모두 준다. 글자가 없는 칸은 '빈 칸'이다.
- 머리는 칸 바탕색으로 정한다: 맨 위에서 이어지는 바탕색 줄 = 칸 이름, 맨 왼쪽에서 이어지는 바탕색 칸 = 줄 이름. 표 제목·칸 이름의 낱말 목록은 쓰지 않는다.
- 제목은 표 바로 위에 있는, 본문보다 큰 글자의 줄이다. 없으면 앞에서 마지막으로 나온 제목을 쓴다.
- 정하지 못하면 추측하지 않고 '읽지 못한 표'와 그 까닭을 남긴다. 관리자가 제목·머리 줄 수·줄 이름 칸 수를 적으면 같은 방법으로 읽는다."""

import collections
import re

BLANK = '빈 칸'
SEP, PATH = ' | ', ' > '
RELATION = '칸 값'
NOTE_RELATION = '내용'  # 제목과 표 사이에 인쇄된 글(기호 풀이·단위)을 글자 그대로
EDGE = 2.0  # 같은 테두리로 보는 차이(pt)
STRIP = 8.0  # 이보다 좁고 글자가 없는 바깥 띠는 칸이 아니다(pt)
ENUM = re.compile(
    r'^\s*(?:제?\d{1,2}(?:-\d{1,2})?\s*[.)장절]|[Ⅰ-Ⅻ]+\s*\.?|[가-하]\s*[.)]|\(\d{1,2}\)|[①-⑳]|[■□▣◆◇●○◎▶▷▪❍❚▮▌*]+)\s*'
)

SENTENCE = re.compile(r'(?:[.。]|[가-힣][다함임됨음])\s*[)」”’]?$')  # 문장으로 끝나는 줄


def clean(s):
    return re.sub(r'\s+', ' ', str(s or '')).strip()


# 쪽의 글자를 눈에 보이는 줄로
def visual_lines(chars, gap=3.0):
    """글자(자리·글자·크기·글꼴) → 줄 [{x0,y0,x1,y1,text,size,font}]. 같은 높이라도 글자 크기의 gap배 넘게 떨어지면 다른 줄로 나눈다(제목 오른쪽의 기호 풀이)."""
    rows = []
    for c in sorted((c for c in chars if c['c'].strip()), key=lambda c: (c['y0'] + c['y1']) / 2):
        mid, high = (c['y0'] + c['y1']) / 2, c['y1'] - c['y0']
        if rows and mid - rows[-1][0] <= max(high, rows[-1][1]) * 0.35:
            rows[-1][2].append(c)
        else:
            rows.append((mid, high, [c]))
    out = []
    for _mid, _high, cs in rows:
        cs.sort(key=lambda c: c['x0'])
        part = []
        for c in cs + [None]:
            if part and (c is None or c['x0'] - max(p['x1'] for p in part[-3:]) > gap * c['size']):
                text, right = '', None
                for p in part:
                    if right is not None and p['x0'] - right > p['size'] * 0.2:
                        text += ' '
                    text += p['c']
                    right = max(p['x1'], right or p['x1'])
                lead = [p['size'] for p in part if re.match(r'[가-힣A-Za-z]', p['c'])][:3]
                out.append(
                    {
                        'lead': min(lead) if len(lead) == 3 else 0,
                        'x0': part[0]['x0'],
                        'y0': min(p['y0'] for p in part),
                        'x1': right,
                        'y1': max(p['y1'] for p in part),
                        'text': text,
                        'size': collections.Counter(p['size'] for p in part).most_common(1)[0][0],
                        'font': collections.Counter(p['font'] for p in part).most_common(1)[0][0],
                    }
                )
                part = []
            if c is not None:
                part.append(c)
    return out


def page_chars(page):
    return [
        {
            'x0': ch['bbox'][0],
            'y0': ch['bbox'][1],
            'x1': ch['bbox'][2],
            'y1': ch['bbox'][3],
            'c': ch['c'],
            'size': round(sp['size'], 1),
            'font': sp['font'],
        }
        for b in page.get_text('rawdict')['blocks']
        for line in b.get('lines', [])
        for sp in line['spans']
        for ch in sp['chars']
    ]


# 칸 테두리 → 줄·칸 격자
def _edges(values):
    out = []
    for v in sorted(values):
        if not out or v - out[-1] > EDGE:
            out.append(v)
    return out


def _at(edges, v):
    return min(range(len(edges)), key=lambda i: abs(edges[i] - v))


def fills_of(drawn):
    """바탕색 상자(그린 차례대로): [(x0,y0,x1,y1, 색 — 흰색이면 None)]."""
    return [
        (
            g['rect'].x0,
            g['rect'].y0,
            g['rect'].x1,
            g['rect'].y1,
            tuple(round(c, 1) for c in g['fill']) if min(g['fill']) < 0.97 else None,
        )
        for g in drawn
        if g.get('fill') and g['type'] in ('f', 'fs') and min(g['rect'].width, g['rect'].height) > 4
    ]


def _segments(drawn, dotted, fills):
    """인쇄된 칸선만: 가로 [(y, x0, x1)], 세로 [(x, y0, y1)]. 바탕색 상자의 테두리는 선이 아니다(제목 막대·쪽 장식이 표와 이어지는 것을 막음). 흰 선은 바탕색 위에 있을 때만 보이는 선이다."""
    hs, vs = [], []

    def add(x0, y0, x1, y1, color):
        x0, x1, y0, y1 = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
        if max(x1 - x0, y1 - y0) < 3 or min(x1 - x0, y1 - y0) > 1.5:
            return  # 점·빗금
        if color is not None and min(color) > 0.97:
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            seen = [f[4] for f in fills if f[0] - 1 <= cx <= f[2] + 1 and f[1] - 1 <= cy <= f[3] + 1]
            if not (seen and any(seen)):
                return
        if x1 - x0 >= y1 - y0:
            hs.append(((y0 + y1) / 2, x0, x1))
        else:
            vs.append(((x0 + x1) / 2, y0, y1))

    for g in drawn:
        if 's' in g['type']:
            for it in g['items']:
                if it[0] == 'l':
                    add(it[1].x, it[1].y, it[2].x, it[2].y, g.get('color'))
                elif it[0] == 're':
                    q = it[1]
                    if min(q.width, q.height) <= 1.5:
                        add(q.x0, q.y0, q.x1, q.y1, g.get('color'))
                        continue
                    for e in (
                        (q.x0, q.y0, q.x1, q.y0),
                        (q.x0, q.y1, q.x1, q.y1),
                        (q.x0, q.y0, q.x0, q.y1),
                        (q.x1, q.y0, q.x1, q.y1),
                    ):
                        add(*e, g.get('color'))
        elif g['type'] == 'f':
            for it in g['items']:  # 가는 상자로 그린 선
                if it[0] == 're' and min(it[1].width, it[1].height) <= 1.5:
                    add(it[1].x0, it[1].y0, it[1].x1, it[1].y1, g.get('fill'))
    for (x0, y0), (x1, y1) in dotted or []:
        add(x0, y0, x1, y1, None)
    return hs, vs


def _runs(segs):
    """같은 자리의 선 조각을 잇는다: (자리, 처음, 끝)."""
    out = []
    for at, a, b in sorted(segs):
        near = [o for o in out if abs(o[0] - at) <= 1.0 and a <= o[2] + EDGE and b >= o[1] - EDGE]
        if near:
            o = near[0]
            o[1], o[2] = min(o[1], a), max(o[2], b)
            for x in near[1:]:
                o[1], o[2] = min(o[1], x[1]), max(o[2], x[2])
                out.remove(x)
        else:
            out.append([at, a, b])
    return out


def within(a, b, slack=-1):
    """상자 a가 상자 b 안에 있음(slack < 0이면 테두리에서 떨어져서, > 0이면 그만큼 넘어도)."""
    return (
        a[0] >= b[0] - slack
        and a[1] >= b[1] - slack
        and a[2] <= b[2] + slack
        and a[3] <= b[3] + slack
        and tuple(a[:4]) != tuple(b[:4])
    )


def lattice(drawn, dotted=None):
    """인쇄된 칸선 → 표마다 칸 상자 목록 [[(x0,y0,x1,y1), …], …](위에서 아래로).
    닿아 있는 선끼리 한 표로 묶고, 선이 없는 이웃 자리를 한 칸으로 합친다. 네모로 떨어지지 않는 칸은 네모로 넓혀 겹치게 두어 grid의 holes에 걸리게 한다(추측해서 나누지 않음)."""
    tints = fills_of(drawn)
    hs, vs = _segments(drawn, dotted, tints)
    hs, vs = _runs(hs), _runs(vs)
    group = list(range(len(hs) + len(vs)))

    def root(i):
        while group[i] != i:
            group[i] = group[group[i]]
            i = group[i]
        return i

    for i, (y, a, b) in enumerate(hs):
        for j, (x, c, d) in enumerate(vs):
            if a - EDGE <= x <= b + EDGE and c - EDGE <= y <= d + EDGE:
                group[root(i)] = root(len(hs) + j)
    members = collections.defaultdict(lambda: ([], []))
    for i in range(len(group)):
        members[root(i)][i >= len(hs)].append((hs + vs)[i])
    out = []
    whole = [
        (min(h[1] for h in H), min(v[1] for v in V), max(h[2] for h in H), max(v[2] for v in V))
        for H, V in members.values()
        if len(H) >= 2 and V
    ]
    for H, V in members.values():
        if len(H) < 2 or not V:
            continue
        xs, ys = _edges([v[0] for v in V]), _edges([h[0] for h in H])
        x0, x1, y0, y1 = min(h[1] for h in H), max(h[2] for h in H), min(v[1] for v in V), max(v[2] for v in V)
        if xs[0] - x0 > STRIP:
            xs.insert(0, x0)  # 왼쪽·오른쪽 테두리를 그리지 않은 표
        if x1 - xs[-1] > STRIP:
            xs.append(x1)
        if ys[0] - y0 > STRIP:
            ys.insert(0, y0)
        if y1 - ys[-1] > STRIP:
            ys.append(y1)
        # 선 없이 바탕색만으로 갈린 경계(짙은 이름 칸과 흰 값 칸 사이): 표 안에 든 바탕색 상자의 테두리 자리를 더하고, 두 자리의 바탕색이 다르면 갈린 것으로 본다
        own = [t for t in whole if within(t, (min(xs), min(ys), max(xs), max(ys)))]  # 이 표의 칸 안에 든 다른 표
        inner = [
            f
            for f in tints
            if not any(within(f, t, 1) for t in own)
            and f[0] >= xs[0] - EDGE
            and f[2] <= xs[-1] + EDGE
            and f[1] >= ys[0] - EDGE
            and f[3] <= ys[-1] + EDGE
        ]
        for f in inner:
            for edges, v in ((xs, f[0]), (xs, f[2]), (ys, f[1]), (ys, f[3])):
                if min(abs(v - e) for e in edges) > EDGE * 2:
                    edges.append(v)
                    edges.sort()
        tint = lambda x, y: next((f[4] for f in reversed(inner) if f[0] <= x <= f[2] and f[1] <= y <= f[3]), None)
        tones = {
            (r, k): tint((xs[k] + xs[k + 1]) / 2, (ys[r] + ys[r + 1]) / 2)
            for r in range(len(ys) - 1)
            for k in range(len(xs) - 1)
        }
        head = tones.get((0, 0))
        split = (
            lambda a, b: tones[a] != tones[b] and head is not None and head in (tones[a], tones[b])
        )  # 머리 칸과 같은 색일 때만(본문의 강조색은 칸을 가르지 않음)
        n, m = len(ys) - 1, len(xs) - 1
        if n < 1 or m < 1:
            continue
        cover = (
            lambda segs, at, a, b: sum(max(0, min(b, e) - max(a, s)) for p, s, e in segs if abs(p - at) <= EDGE)
            >= (b - a) * 0.6
        )
        cell = {(r, k): (r, k) for r in range(n) for k in range(m)}

        def top(q):
            while cell[q] != q:
                q = cell[q]
            return q

        for r in range(n):
            for k in range(m):
                if k + 1 < m and not split((r, k), (r, k + 1)) and not cover(V, xs[k + 1], ys[r], ys[r + 1]):
                    cell[top((r, k + 1))] = top((r, k))
                if r + 1 < n and not split((r, k), (r + 1, k)) and not cover(H, ys[r + 1], xs[k], xs[k + 1]):
                    cell[top((r + 1, k))] = top((r, k))
        areas = collections.defaultdict(list)
        for q in cell:
            areas[top(q)].append(q)
        out.append(
            [
                (
                    xs[min(k for _r, k in qs)],
                    ys[min(r for r, _k in qs)],
                    xs[max(k for _r, k in qs) + 1],
                    ys[max(r for r, _k in qs) + 1],
                )
                for qs in areas.values()
            ]
        )
    return sorted(out, key=lambda t: (min(b[1] for b in t), min(b[0] for b in t)))


def grid(boxes, fills):
    """boxes: [(x0,y0,x1,y1, 글자)] → {'cells': [{r0,r1,c0,c1,text,shade}], 'rows', 'cols', 'xs', 'ys', 'holes'}. holes = 어느 칸에도 들지 않거나 두 칸이 겹친 자리 수."""
    xs, ys = _edges([v for b in boxes for v in (b[0], b[2])]), _edges([v for b in boxes for v in (b[1], b[3])])
    cells, taken = [], collections.Counter()
    for x0, y0, x1, y1, text in sorted(boxes, key=lambda b: (b[1], b[0])):
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        tone = [f[4] for f in fills if f[0] - 1 <= cx <= f[2] + 1 and f[1] - 1 <= cy <= f[3] + 1]
        c = {
            'r0': _at(ys, y0),
            'r1': _at(ys, y1),
            'c0': _at(xs, x0),
            'c1': _at(xs, x1),
            'text': clean(text),
            'tone': tone[-1] if tone else None,
        }
        c['shade'] = c['tone'] is not None
        if c['r0'] == c['r1'] or c['c0'] == c['c1']:
            continue  # 테두리 두께만 한 칸
        cells.append(c)
        for r in range(c['r0'], c['r1']):
            for k in range(c['c0'], c['c1']):
                taken[(r, k)] += 1
    n, m = len(ys) - 1, len(xs) - 1
    for k in (0, m - 1):  # 표를 둘러싼 테두리와 표 사이의 빈 띠(글자 한 자도 못 들어가는 너비, 글자 없음)는 칸이 아니다
        if (
            m > 2
            and xs[k + 1] - xs[k] <= STRIP
            and all(not c['text'] for c in cells if c['c0'] <= k < c['c1'] and c['c1'] - c['c0'] == 1)
            and all(c['c1'] - c['c0'] == 1 for c in cells if c['c0'] <= k < c['c1'])
        ):
            keep = [b for b in boxes if not (xs[k] - EDGE <= b[0] and b[2] <= xs[k + 1] + EDGE)]
            return grid(keep, fills)
    return {
        'cells': cells,
        'rows': n,
        'cols': m,
        'xs': [round(x, 1) for x in xs],
        'ys': [round(y, 1) for y in ys],
        'holes': sum(taken[(r, k)] != 1 for r in range(n) for k in range(m)),
    }


def _slots(g):
    at = {}
    for i, c in enumerate(g['cells']):
        for r in range(c['r0'], c['r1']):
            for k in range(c['c0'], c['c1']):
                at[(r, k)] = i
    return at


def _join(g, ids, sep):
    """칸 번호들을 차례로 이은 이름(같은 칸이 걸쳐 되풀이된 것은 한 번, 글자 없는 칸은 뺌)."""
    return sep.join(g['cells'][i]['text'] for i in dict.fromkeys(ids) if g['cells'][i]['text'])


def _unique(g, at, hr, hc):
    """줄 이름이 서로 달라질 때까지 오른쪽 칸을 더한 줄 이름 칸 수(끝까지 겹치면 처음 값)."""
    n, m = g['rows'], g['cols']
    texts = lambda k: [
        tuple(g['cells'][i]['text'] for i in dict.fromkeys(at[(r, x)] for x in range(k))) for r in range(hr, n)
    ]
    for k in range(hc, m):
        if k > hc and any(g['cells'][at[(r, k - 1)]]['c1'] > k for r in range(hr, n)):
            break  # 값 자리까지 걸친 칸이 있는 자리는 이름 칸이 아니다
        if len(set(texts(k))) == n - hr:
            return k
    return hc


def heads(g):
    """(머리 줄 수, 줄 이름 칸 수, 까닭). 정하지 못하면 (None, None, 까닭)."""
    at, n, m = _slots(g), g['rows'], g['cols']
    if g['holes']:
        return None, None, '칸 테두리가 줄·칸으로 맞아떨어지지 않음(%d자리)' % g['holes']
    row0 = collections.Counter(g['cells'][at[(0, k)]]['tone'] for k in range(m)).most_common(1)[0][0]
    shade = (
        lambda r, k: row0 is not None and g['cells'][at[(r, k)]]['tone'] == row0
    )  # 첫 줄과 같은 바탕색 = 이름 칸(합계 줄·강조 줄의 다른 색은 이름이 아님)
    hr = 0
    while hr < n and all(shade(hr, k) for k in range(m) if (hr, k) != (0, 0)):
        hr += 1
    hr = (
        max([hr] + [g['cells'][at[(r, k)]]['r1'] for r in range(hr) for k in range(m)]) if hr else 0
    )  # 아래로 걸친 머리 칸이 있으면 그 끝까지
    if hr >= n:
        return None, None, '모든 줄의 바탕색이 같아 머리 줄을 가릴 수 없음'
    if not hr:
        # 칸 이름이 없는 '이름 | 내용' 표: 왼쪽 글자가 줄 이름, 나머지 글자가 값(칸 이름을 붙이지 않음). 바탕색이 섞였거나(두 표가 한 표로 잡힌 것 등), 이름이 빈 줄이 있거나, 수만 든 칸이 있으면(칸 이름이 있어야 뜻이 서므로) 읽지 않는다
        left = [g['cells'][at[(r, 0)]] for r in range(n)]
        if (
            m > 1
            and not any(c['shade'] for c in g['cells'])
            and all(c['text'] and c['c1'] == 1 for c in left)
            and (m == 2 or not any(re.fullmatch(r'[\d.,()~\-]+', c['text']) for c in g['cells']))
        ):
            return 0, _unique(g, at, 0, 1), None
        return None, None, '바탕색으로 가려지는 머리 줄이 없음'
    hc = 0
    while hc < m - 1 and sum(shade(r, hc) for r in range(hr, n)) * 2 > n - hr:
        hc += 1  # 과반 — '유의사항'처럼 이름 칸에 바탕색이 없는 줄이 섞여도
    if not hc:
        hc = min(g['cells'][at[(0, 0)]]['c1'], m - 1) if hr else 1  # 왼쪽 위 머리 칸이 걸친 만큼
        hc = _unique(g, at, hr, hc)
    return hr, hc, None


def read(g, hr, hc, header=None):
    """머리 줄 수·줄 이름 칸 수로 줄마다 {'name': 줄 이름, 'path': [..], 'cells': [[칸 이름, 값]]}. header: 앞쪽에서 이어진 표의 칸 이름(머리 줄이 다시 인쇄되지 않은 때)."""
    at, m = _slots(g), g['cols']
    cols = header or [
        _join(g, [at[(r, k)] for r in range(hr)], ' ') or ('이름 없는 칸' if hr else '') for k in range(m)
    ]
    out = []
    for r in range(hr, g['rows']):
        first = at[(r, 0)]
        ids = [
            i for i in (at[(r, k)] for k in range(hc)) if i == first or g['cells'][i]['c1'] <= hc
        ]  # 줄 이름 자리에서 시작해 값 자리까지 걸친 칸은 값이다
        cells, last = [], None
        for k in range(
            1, hc
        ):  # 줄 이름으로 쓴 칸도 제 칸 이름이 따로 있으면 '칸 이름: 값'으로 함께 남긴다(예: 인정 기준: 700점)
            i = at[(r, k)]
            if (
                hr
                and cols[k]
                and i in ids
                and i != first
                and (header or at[(hr - 1, k)] != at[(hr - 1, 0)])
                and at[(r, k - 1)] != i
            ):
                cells.append([cols[k], g['cells'][i]['text'] or BLANK])
        if hr and cols[0] and re.fullmatch(r'[\d.,~]+', g['cells'][first]['text'] or ''):
            same = [k for k in range(hc) if cols[k] == cols[0] and at[(hr - 1, k)] == at[(hr - 1, 0)]] or [0]
            cells.insert(
                0,
                [
                    cols[0],
                    (
                        ' / '.join(dict.fromkeys([g['cells'][first]['text']]))
                        if len(same) == 1
                        else ' / '.join(g['cells'][i]['text'] or BLANK for i in dict.fromkeys(at[(r, k)] for k in same))
                    ),
                ],
            )
        named = len(cells)
        for k in range(hc, m):
            i = at[(r, k)]
            text = g['cells'][i]['text'] or BLANK
            if i in ids:
                continue  # 줄 이름 칸이 오른쪽까지 걸친 줄
            if (
                m - hc > 1 and g['cells'][i]['c0'] <= hc and g['cells'][i]['c1'] == m
            ):  # 값 자리 전체를 합친 칸: 어느 한 칸의 값이 아니므로 칸 이름을 붙이지 않는다
                cells[named:] = [['', text]]
                break
            same_head = (
                last is not None
                and cols[k] == cols[k - 1]
                and hr
                and all(at[(h, k)] == at[(h, k - 1)] for h in range(hr))
            )
            if last == i and len(cells) > named:
                cells[-1][0] += '' if same_head else ', ' + cols[k]  # 옆으로 합친 값: 걸친 칸 이름을 모두 적는다
            elif same_head and len(cells) > named:
                cells[-1][1] += ' / ' + text  # 한 머리 아래 나뉜 칸
            else:
                cells.append([cols[k], text])
            last = i
        path = [g['cells'][i]['text'] for i in dict.fromkeys(ids) if g['cells'][i]['text']]
        out.append({'row': r, 'name': PATH.join(path), 'path': path, 'cells': cells, 'named': named})
    return cols, out


def inner_text(rd):
    """칸 안에 든 표 → 그 자리에 놓을 글: [줄 이름 — 칸 이름: 값, …; …]."""
    return (
        '['
        + '; '.join(
            '%s — %s' % (r['name'], ', '.join('%s: %s' % (a, b) if a else b for a, b in r['cells'][r['named'] :]))
            for r in rd['rows']
        )
        + ']'
    )


def value_text(cells):
    return SEP.join('%s: %s' % (a, b) if a else b for a, b in cells)


# 제목
def strip_enum(s):
    t = ENUM.sub('', clean(s))
    t2 = ENUM.sub('', t)
    return t2 or t or clean(s)


def enum_kind(s):
    """줄 머리 번호의 꼴: '가.'·'1.'·'(1)'·'①'·기호 — 숫자·글자만 다르고 꼴이 같으면 같은 값."""
    m = ENUM.match(s or '')
    return (
        re.sub(
            r'[가-하]',
            '가',
            re.sub(r'[①-⑳]', '①', re.sub(r'[Ⅰ-Ⅻ]+', 'Ⅰ', re.sub(r'\d+', '1', re.sub(r'\s', '', m[0])))),
        )
        if m
        else None
    )


def outline(pages):
    """쪽마다 표 밖 줄을 [{..., 'kind': 'running'|'head'|'body'}]로 나누고 본문 크기를 돌려준다.
    제목 = 본문 글자 크기(글자 수가 가장 많은 크기)의 1.1배 이상. 쪽 머리글 = 여러 쪽의 같은 높이에 되풀이되는 맨 위·맨 아래 줄."""
    count = collections.Counter()
    for pg in pages:
        for c in pg['chars']:
            if c['c'].strip():
                count[c['size']] += 1
    body = count.most_common(1)[0][0] if count else 0
    ends = collections.Counter()
    for pg in pages:
        for ln in pg['lines']:
            if ln['y1'] < pg['height'] * 0.12 or ln['y0'] > pg['height'] * 0.92:
                ends[round(ln['y0'] / 4)] += 1
    for pg in pages:
        for ln in pg['lines']:
            edge = ln['y1'] < pg['height'] * 0.12 or ln['y0'] > pg['height'] * 0.92
            k = round(ln['y0'] / 4)
            if edge and (
                len(pages) == 1
                and ln['size'] < body * 1.1
                or len(pages) > 1
                and sum(ends[x] for x in (k - 1, k, k + 1)) >= max(2, len(pages) * 0.5)
            ):
                ln['kind'] = 'running'
            elif (
                ln['size'] >= body * 1.1
                and len(re.sub(r'\W', '', ln['text'])) >= 2
                and not clean(ln['text']).startswith('※')
            ):
                ln['kind'] = 'head'  # ※로 시작하는 큰 글자 줄은 일러두는 글
            else:
                ln['kind'] = 'body'
        # 큰 글자로 찍힌 문장(여러 줄이면 이어서 봄)은 제목이 아니라 글이다
        heads_, run = [ln for ln in pg['lines'] if ln['kind'] == 'head'], []
        for ln, after in zip(heads_, heads_[1:] + [None]):
            run.append(ln)
            if (
                after is not None
                and after['size'] == ln['size']
                and 0 <= after['y0'] - ln['y0'] < ln['size'] * 2.2
                and not ENUM.match(after['text'])
            ):
                continue
            if SENTENCE.search(clean(run[-1]['text'])):
                for x in run:
                    x['kind'] = 'body'
                run[0]['breaks'] = enum_kind(
                    run[0]['text']
                )  # '다. …인정한다.'처럼 번호가 붙은 문장은 앞의 같은 번호 꼴 제목(나.)에서 벗어난다
            run = []
    return body


def place(pages):
    """쪽·표 차례로 제목과 표 위 글을 붙이고, 표 밖 글을 제목 단위로 나눈다.
    표마다 'title'(번호를 뗀 제목)·'title_printed'·'over'(위 제목)·'note'(제목과 표 사이 글). 반환: 글 묶음 [{page, title, over, text}].
    표 밖 줄마다 갈 곳을 함께 적는다(leftover가 씀): 'to' = 'table'(표 제목·바로 위 제목) | 'note'(표 위 글, 'table' = 표 번호) | 'part'(글 묶음, 'part' = 묶음 번호) | 'head'(제목) | 'running'.
    """
    parts, stack = [], []  # stack: [(크기, 제목, 인쇄 글자, 높이, 줄들)]
    used = collections.Counter()
    before = None
    for pg in pages:
        if before is not None and pg['page'] != before + 1:
            stack.clear()  # 골라 올린 쪽이 끊긴 자리 — 앞 학과의 제목을 잇지 않음
        before = pg['page']
        for ln in pg['lines']:
            ln['to'] = ln['kind'] if ln['kind'] != 'body' else 'part'
        at = lambda o, y: o.get('sort_y', y)  # 두 단으로 짠 쪽의 읽는 차례(자동으로 넣기에서만 적힘)
        items = [(at(ln, ln['y0']), 0, ln) for ln in pg['lines'] if ln['kind'] != 'running'] + [
            (at(tb, tb['bbox'][1]), 1, tb) for tb in pg['tables'] if not tb.get('box')
        ]
        items.sort(key=lambda x: (round(x[0]), x[1]))
        cur, fresh = None, False

        def flush():
            if cur and cur['lines']:
                for ln in cur['from']:
                    ln['part'] = len(parts)
                parts.append(
                    {'page': pg['page'], 'title': cur['title'], 'over': cur['over'], 'text': '\n'.join(cur['lines'])}
                )

        def begin():
            t = stack[-1][1] if stack else None
            return {'title': t, 'over': [s[1] for s in stack[:-1]], 'lines': [], 'from': []}

        cur = begin()
        for y, what, x in items:
            if what == 0 and x['kind'] == 'head':
                flush()
                same_line = (
                    fresh
                    and cur is not None
                    and not cur['lines']
                    and stack
                    and abs(stack[-1][3] - x['y0']) < x['size'] * 1.9
                    and stack[-1][0] == x['size']
                    and not ENUM.match(x['text'])
                )
                if same_line:  # 두 줄로 나뉘어 찍힌 제목
                    s = stack.pop()
                    stack.append(
                        (s[0], s[1] + ' ' + clean(x['text']), s[2] + ' ' + clean(x['text']), x['y0'], s[4] + [x])
                    )
                else:
                    while stack and stack[-1][0] <= x['size'] + 0.05:
                        stack.pop()
                    stack.append((x['size'], strip_enum(x['text']), clean(x['text']), x['y0'], [x]))
                cur, fresh = begin(), True
            elif what == 0:
                level = next(
                    (
                        i
                        for i, s in enumerate(stack)
                        if x.get('breaks') and enum_kind(s[2]) == x['breaks'] and abs(s[0] - x['size']) <= 0.5
                    ),
                    None,
                )
                if level is not None:
                    flush()
                    del stack[level:]
                    cur = begin()
                cur['lines'].append(clean(x['text']))
                cur['from'].append(x)
            else:
                x['title'] = stack[-1][1] if stack else None
                x['title_printed'] = stack[-1][2] if stack else None
                x['over'] = [s[1] for s in stack[:-1]]
                for ln in (ln for s in stack[-2:] for ln in s[4]):
                    ln['to'] = 'table'
                x['direct'] = fresh  # 제목과 표 사이에 다른 표가 없음
                x['note'] = (
                    clean(' '.join(cur['lines']))
                    if fresh and cur['lines'] and sum(map(len, cur['lines'])) <= 120
                    else None
                )
                if x['note']:
                    for ln in cur['from']:
                        ln.update(to='note', table=next(i for i, t in enumerate(pg['tables']) if t is x))
                    cur['lines'], cur['from'] = [], []
                flush()
                cur, fresh = begin(), False
        flush()
    return parts


# 문서의 표 전부
def read_all(pages):
    """grid가 있는 표마다 'read' = {'ok', 'why', 'title', 'hr', 'hc', 'cols', 'rows'}를 붙인다. 앞쪽 표가 이어진 것(제목 없이 시작, 칸 자리가 같음)은 앞 표의 제목·칸 이름을 잇는다."""
    prev = None
    for pg in pages:
        for ti, tb in enumerate(pg['tables']):
            if tb.get('box'):
                continue
            g = tb['grid']
            hr, hc, why = heads(g)
            same = lambda a, b: len(a) == len(b) and all(abs(x - y) <= 3 for x, y in zip(a, b))
            cont = (
                prev is not None
                and ti == 0
                and not tb['direct']
                and prev[1]['page'] == pg['page'] - 1
                and prev[2]
                and same(prev[0]['grid']['xs'], g['xs'])
            )
            header = None
            if cont and hr in (None, 0) and not g['holes'] and prev[0]['read']['ok']:
                hr, hc, why, header = 0, prev[0]['read']['hc'], None, prev[0]['read']['cols']
            title = tb['title']
            if why is None and not title:
                why = '표 위에 제목이 없음'
            if why is None and tb.get('inner_why'):
                why = '칸 안에 든 표를 읽지 못함(%s)' % tb['inner_why']
            rd = {'ok': why is None, 'why': why, 'title': title, 'hr': hr, 'hc': hc, 'cols': None, 'rows': []}
            if why is None:
                rd['cols'], rd['rows'] = read(g, hr, hc, header)
            tb['read'] = rd
            prev = (tb, pg, ti == max(i for i, t in enumerate(pg['tables']) if not t.get('box')))


def redo(tb, title, hr, hc):
    """관리자가 정한 제목·머리 줄 수·줄 이름 칸 수로 다시 읽는다."""
    g = tb['grid']
    if g['holes']:
        raise ValueError('TABLE_GRID_BROKEN')
    if not clean(title):
        raise ValueError('TABLE_TITLE_REQUIRED')
    if not (0 <= hr < g['rows'] and 1 <= hc < g['cols']):
        raise ValueError('TABLE_HEAD_RANGE')
    cols, rows = read(g, hr, hc)
    return {'ok': True, 'why': None, 'title': clean(title), 'hr': hr, 'hc': hc, 'cols': cols, 'rows': rows}


def own_labels(tabs):
    for tb in tabs:
        g, rd = tb['grid'], tb['read']
        for r in rd['rows']:
            cs = sorted((c for c in g['cells'] if c['r0'] <= r['row'] < c['r1']), key=lambda c: c['c0'])
            if len(cs) < 4 or len(cs) % 2:
                continue
            names, values = cs[::2], cs[1::2]
            if not all(
                re.search(r'[가-힣A-Za-z]', c['text']) and not re.search(r'\d', c['text']) for c in names
            ) or not all(re.fullmatch(r'[\d.,]+\s*(?:학점|과목|시간)?', c['text'].strip()) for c in values):
                continue
            if any(c['c1'] - c['c0'] > 1 for c in names[1:]):
                r['cells'] = [[clean(a['text']), clean(b['text'])] for a, b in zip(names, values)]
                r['name'] = ' · '.join(n for n, _v in r['cells'])
                r['path'] = [r['name']]


def tell_apart(tabs):
    """같은 제목의 표가 서로 다른 위 제목 아래에 있으면 다른 부분만 앞에 붙인다('사회학과 > 학점배분구조표'). 붙인 표에는 'apart'."""
    same = {}
    for tb in tabs:
        if tb['read']['title']:
            same.setdefault(squeeze(tb['read']['title']), []).append(tb)
    for group in same.values():
        chains = [tuple(tb.get('over') or ()) for tb in group]
        if len(set(chains)) < 2:
            continue
        common = set.intersection(*map(set, chains))
        for tb, chain in zip(group, chains):
            own = [x for x in chain if x not in common][-2:]
            if own:
                tb['read']['title'] = ' > '.join([*own, tb['read']['title']])
                tb['apart'] = True


def number_titles(reads):
    """같은 제목 아래 칸 이름이 다른 표가 더 있으면 '(표 2)'를 붙여 두 표의 줄이 한 항목에 섞이지 않게 한다. reads: 줄을 남기는 표들의 'read'."""
    names = {}
    for i, rd in enumerate(reads):
        if not rd['title']:
            continue
        seen = names.setdefault(rd['title'], [])
        key = tuple(rd['cols']) if rd['cols'] else ('못 읽음', i)
        if key not in seen:
            seen.append(key)
        if seen.index(key):
            rd['title'] = '%s (표 %d)' % (rd['title'], seen.index(key) + 1)


# 줄 → 후보
def corner(g, hr, hc):
    """줄 이름 칸들의 머리 글자(예: '교육과정 적용연도', '학과 · 이수유형')."""
    at = _slots(g)
    names = [_join(g, [at[(r, k)] for r in range(hr)], ' ') for k in range(hc)] if hr else []
    return ' · '.join(dict.fromkeys(x for x in names if x)) or None


def printed_row(g, r):
    """그 줄에서 시작하는 칸의 인쇄 글자(원문 인용)."""
    return ' '.join(
        c['text'] for c in sorted((c for c in g['cells'] if c['r0'] == r and c['text']), key=lambda c: c['c0'])
    )


def row_claims(tb, page, index, scope, only=None):
    """읽은 표 하나 → 주장 후보들(대상 = 표 제목, 관계 = 칸 값, 세부 = 줄 이름, 값 = '칸 이름: 값' 나열). only: 이 줄들만."""
    rd, g = tb['read'], tb['grid']
    outside = outside_rows(rd, scope)
    out = []
    base = {'대상': rd['title'] or '', '대상 종류': '설명', '단위': None, '비교': '같음', '양상': '사실', '조건': []}
    mark = lambda **k: dict(
        {'index': index, 'over': (tb.get('over') or [None])[-1], 'corner': corner(g, rd['hr'], rd['hc'])}, **k
    )
    if tb.get('note') and only is None:
        out.append(
            {
                'type': 'claim',
                'page': page,
                'table': mark(row=None),
                'data': dict(base, 관계=NOTE_RELATION, 세부='표 위에 인쇄된 글', 값=tb['note'], 원문=tb['note']),
            }
        )
    for r in rd['rows']:
        if only is not None and r['row'] not in only:
            continue
        t = mark(row=r['row'], cells=r['cells'], outside=r['row'] in outside)
        out.append(
            {
                'type': 'claim',
                'page': page,
                'table': t,
                'data': dict(
                    base,
                    관계=RELATION,
                    세부=r['name'] or None,
                    값=value_text(r['cells']),
                    원문=printed_row(g, r['row']) or r['name'],
                ),
            }
        )
    return out


# 읽지 않은 글
squeeze = lambda s: re.sub(r'\s+', '', str(s or ''))
LEFT_WHY = {
    'running': '쪽 머리글·바닥글',
    'head': '아래에 표도 글 후보도 없는 제목',
    'part': '후보로 뽑히지 않은 글',
    'note': '표 위에 인쇄된 글(이 표의 후보에 들어가지 않음)',
    'gap': '표 안이지만 칸에 들지 않는 글자',
    'row': '편성표에서 과목이 아닌 줄(줄·칸으로 읽지 못함)',
}


def leftover(source, tables, cands):
    """쪽의 글자마다 갈 곳 하나: 표 · 글 후보 · 읽지 않은 글. source = 추출이 남긴 쪽별 {'page', 'chars'(쪽의 글자 수), 'cells'(칸 안 글자 수), 'lines': [{'text','to','part','table'}]}.
    지금 후보로 다시 세므로, 관리자가 후보를 고쳐 빠진 글도 나온다(지운 후보의 글은 이미 본 것이라 다시 내지 않는다).
    반환 (읽지 않은 글 [{'page','why','lines'}], 쪽별 글자 수 [{'page','표','글 후보','읽지 않은 글','쪽'}])."""
    kind = {(t['page'], t['index']): t['kind'] for t in tables}
    out, count, by = [], [], {}
    for c in cands:
        for p in {c['page'], *(c.get('pages') or [])}:
            by.setdefault(p, []).append(c)
    for src in source:
        cands = by.get(src['page'], [])  # 그 쪽의 후보만
        mine = [c['data'] for c in cands if c['page'] == src['page'] and c['type'] == 'claim' and not c.get('table')]
        quotes = [q for q in (squeeze(d.get('원문')) for d in mine) if q]
        quotes += [
            t
            for c in cands
            if c['type'] == 'text' and c['status'] != 'deleted'
            for p, t in c['used']
            if p == src['page'] and t
        ]  # 원문 그대로 넣은 글
        words = ' '.join(
            [squeeze(x) for d in mine for v in d.values() for x in (v if isinstance(v, list) else [v])]
            + [
                squeeze(x)
                for c in cands
                if c['type'] == 'text' and src['page'] in c['pages']
                for x in (c['data']['제목'], *c['data']['위 제목'])
            ]
        )
        n = {'표': src['cells'], '글 후보': 0, '읽지 않은 글': 0}
        left = {}

        def drop(why, text):
            left.setdefault(why, []).append(text)

        parts = {}
        for ln in src['lines']:
            size, to = len(squeeze(ln['text'])), ln['to']
            if to == 'part':
                parts.setdefault(ln.get('part'), []).append(ln)
            elif to == 'table' or to == 'note' and kind.get((src['page'], ln['table'])) == '줄·칸 그대로':
                n['표'] += size
            elif to == 'head' and squeeze(strip_enum(ln['text'])) in words:
                n['글 후보'] += size
            else:
                n['읽지 않은 글'] += size
                drop(LEFT_WHY[to], ln['text'])
                if to == 'row':
                    n['표'] -= size
        for lines in parts.values():
            whole = ''.join(squeeze(ln['text']) for ln in lines)
            used = bytearray(len(whole))
            for q in quotes:
                at = whole.find(q)
                while at >= 0:
                    used[at : at + len(q)] = b'\1' * len(q)
                    at = whole.find(q, at + len(q))
            at = 0
            for ln in lines:
                keep, piece = [], ''
                for ch in ln['text']:
                    if ch.isspace():
                        piece += ch
                        continue
                    if used[at]:
                        n['글 후보'] += 1
                        keep.append(piece)
                        piece = ''
                    else:
                        n['읽지 않은 글'] += 1
                        piece += ch
                    at += 1
                text = ' … '.join(clean(x) for x in [*keep, piece] if re.search(r'\w', x))
                if text:
                    drop(LEFT_WHY['part'], text)  # 문장 부호·글머리 기호만 남은 것은 글자 수에만 넣는다
        assert sum(n.values()) == src['chars'], ('PAGE_CHARS_NOT_PLACED', src['page'], n, src['chars'])
        out += [{'page': src['page'], 'why': why, 'lines': lines} for why, lines in left.items()]
        count.append(dict(n, page=src['page'], 쪽=src['chars']))
    return out, count


HINT = 300
CONTENT, CONTENT_ALL, CONTENT_ROW = (
    400,
    12000,
    15,
)  # 메뉴의 내용 단서: 표마다 글자 수 · 한 층 전체 글자 수 · 줄마다 적어도


def content_hint(rows, tables=1):
    """메뉴의 '내용' 단서: 줄마다 낱말이 든 칸 값의 앞부분. rows = [(줄 이름, [값…])], tables = 이 층에서 단서를 붙이는 표 수.
    모든 표에 같은 글자 수를 주고 줄마다 고르게 나눈다. 짧은 줄이 남긴 몫은 뒤의 줄이 쓴다."""
    texts = [
        (
            name,
            ' / '.join(
                dict.fromkeys(v for v in (clean(x) for x in values) if v != BLANK and re.search(r'[가-힣A-Za-z]{2}', v))
            ),
        )
        for name, values in rows
    ]
    texts = [(name, t) for name, t in texts if t]
    room, out = min(CONTENT, CONTENT_ALL // max(tables, 1)), []
    for i, (name, t) in enumerate(texts):
        if room < CONTENT_ROW:
            return ' · '.join(out) + ' 외 %d' % (len(texts) - i) if out else ''
        share = max(CONTENT_ROW, room // (len(texts) - i))
        s = t if len(t) <= share else t[: share - 1].rstrip() + '…'
        out.append(s)
        room -= len(s)
    return ' · '.join(out)


def menu_hint(over, corner_text, rows, cols, content=''):
    """고르기 메뉴에서 표 이름 뒤에 붙는 글: 위 제목·줄 이름·칸 이름·내용 앞부분(원문 글자만)."""

    def cut(names):
        s, n = '', 0
        for x in names:
            if s and len(s) + len(x) > HINT:
                return '%s 외 %d' % (s, len(names) - n)
            s += ('·' if s else '') + x
            n += 1
        return s

    out = []
    if over:
        out.append('위 제목: ' + over)
    if rows:
        out.append('줄%s: %s' % ('(%s)' % corner_text if corner_text else '', cut(rows)))
    if cols:
        out.append('칸: ' + cut(cols))
    if content:
        out.append('내용: ' + content)
    return '표 — ' + ' / '.join(out)


# 올린 범위와 다른 줄
def outside_rows(rd, scope):
    """줄 이름 칸 가운데 올린 범위의 전공유형(또는 학과)이 그대로 적힌 칸이 있으면, 그 칸은 범위를 가르는 칸이다. 그 칸의 글자가 올린 범위와 다른 줄 번호들."""
    key = lambda s: re.sub(r'\s+', '', s)
    out = set()
    for want in (scope.get('전공유형'), scope.get('학과')):
        if not want:
            continue
        depth = {i for r in rd['rows'] for i, p in enumerate(r['path']) if key(p) == key(want)}
        for i in depth:
            out |= {r['row'] for r in rd['rows'] if len(r['path']) > i and key(r['path'][i]) != key(want)}
    return out
