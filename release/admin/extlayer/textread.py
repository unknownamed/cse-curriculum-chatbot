"""표 밖의 글을 조항·제목 단위로 원문 그대로 옮긴 후보(모델 없음).

관리자가 고른 '자동으로 넣기'에서 쓴다. 글을 관계·값으로 풀어 쓰지 않으므로 원문에 없는 값이 생기지 않는다(모델로 풀어 쓰게 해 보니 빠뜨리는 내용이 많아 자동으로는 쓸 수 없었다).
나누는 자리는 어느 문서에나 있는 것만 본다: 제목(글자 크기) · '제N조(…)' · 장·절·부칙·별표. 긴 글은 새 항목이나 문장이 끝나는 줄에서 나눈다."""

import re

from .tables import clean, squeeze

LONG, HINT_ALL = 1400, 24000  # 글 묶음 하나의 글자 수 · 메뉴에 싣는 글자 수(한 문서 전체)
ARTICLE = re.compile(r'^제\s*\d+\s*조(?:의\s*\d+)?\s*[(（\[【]([^)）\]】]{1,40})[)）\]】]')
CHAPTER = re.compile(
    r'^(?:제\s*\d+\s*[편장절관]\s*\S.{0,40}|부\s*칙.{0,40}|[\[<〔(]?\s*별\s*[표지]\s*(?:제?\s*\d+(?:호|의\s*\d+)?)?.{0,60})$'
)
ITEM = re.compile(r'^\s*(?:[-–•·ㆍ⋅▸▶▷■□○●◎※*]|\(?\d{1,2}[.)]|[①-⑳]|[가-하][.)])')
END = re.compile(r'(?:[.!?。]|[다함음임됨것])\s*$')


def columns(chars, tabs, width, lines_of):
    """두 단으로 짠 쪽이면 (줄 목록, True): 단마다 따로 줄을 만들고, 읽는 차례를 'sort_y'에 적는다(왼쪽 단 → 오른쪽 단, 단을 가로지르는 줄·표에서 끊음). 한 단이면 (줄 목록, False)."""
    ink = sorted((c for c in chars if c['c'].strip()), key=lambda c: (c['y0'] + c['y1']) / 2)
    rows = []
    for c in ink:
        y = (c['y0'] + c['y1']) / 2
        if rows and y - rows[-1][0] <= 3:
            rows[-1][1].append(c)
        else:
            rows.append([y, [c]])

    def sides(row, x):  # 그 줄이 x 둘레 12pt를 비우는가: 'L'·'R'·'LR' 또는 가로지름 'X'
        if any(c['x0'] < x + 6 and c['x1'] > x - 6 for c in row):
            return 'X'
        return ('L' if any(c['x1'] <= x for c in row) else '') + ('R' if any(c['x0'] >= x for c in row) else '')

    best = None
    for k in range(35, 66):
        x = width * k / 100
        s = [sides(r, x) for _y, r in rows]
        cross = s.count('X')
        ys = {w: [y for (y, _r), t in zip(rows, s) if w in t] for w in 'LR'}
        left, right = len(ys['L']), len(ys['R'])
        both = (
            min(sum(ys[o][0] - 3 <= y <= ys[o][-1] + 3 for y in ys[w]) for w, o in ('LR', 'RL'))
            if left and right
            else 0
        )  # 나란히 놓인 줄 수(두 단의 줄 높이가 어긋나도)
        if (
            both >= 4
            and min(left, right) >= 6
            and cross <= len(rows) * 0.3
            and (best is None or (cross, -both) < best[0])
        ):
            best = ((cross, -both), x, s)
    if best is None:
        return lines_of(chars), False
    _score, x, s = best
    mid = lambda a, b: (a + b) / 2
    wall = sorted(
        [(y, y) for (y, _r), t in zip(rows, s) if t == 'X']
        + [
            (tb['bbox'][1], tb['bbox'][3])
            for tb in tabs
            if not tb.get('box') and tb['bbox'][0] < x - 6 and tb['bbox'][2] > x + 6
        ]
    )
    top = lambda y: sum(a <= y for a, _b in wall)  # 이 높이 위에 있는 가로지르는 것의 수 = 몇 번째 띠인가
    full = {y for (y, _r), t in zip(rows, s) if t == 'X'}
    near = lambda c: min(full, key=lambda y: abs(y - mid(c['y0'], c['y1'])), default=1e9)
    across = [c for c in chars if abs(near(c) - mid(c['y0'], c['y1'])) <= 3]
    rest = [c for c in chars if abs(near(c) - mid(c['y0'], c['y1'])) > 3]
    out = []
    for group, side in (
        (across, 0),
        ([c for c in rest if mid(c['x0'], c['x1']) < x], 0),
        ([c for c in rest if mid(c['x0'], c['x1']) >= x], 1),
    ):
        for ln in lines_of(group):
            ln['sort_y'] = top(mid(ln['y0'], ln['y1'])) * 1e5 + (0 if group is across else side * 5e4) + ln['y0']
            out.append(ln)
    for tb in tabs:
        b = tb['bbox']
        tb['sort_y'] = top(b[1]) * 1e5 + (5e4 if b[0] >= x - 6 else 0) + b[1]
    return sorted(out, key=lambda ln: ln['sort_y']), True


def keep_once(pages):
    """쪽 맨 위·맨 아래 줄 가운데 되풀이되지 않는 글(서식 이름, 앞쪽에서 이어진 문장)은 머리글이 아니라 내용이다. 쪽 번호만 다른 줄은 되풀이로 본다."""
    if len(pages) < 4:
        return
    key = lambda ln: re.sub(r'[\d\s.·․-]+', '', ln['text'])
    count = {}
    for pg in pages:
        for k in {key(ln) for ln in pg['lines'] if ln['kind'] == 'running'}:
            count[k] = count.get(k, 0) + 1
    for pg in pages:
        for ln in pg['lines']:
            if ln['kind'] == 'running' and key(ln) and count[key(ln)] == 1:
                ln['kind'] = 'body'


def _split(lines):
    """[(쪽, 묶음, 글)…]을 LONG 글자 아래로. 새 항목이 시작하거나 문장이 끝난 자리에서만(없으면 줄에서)."""
    out, cur, size = [], [], 0
    for i, ln in enumerate(lines):
        if cur and size + len(ln[2]) > LONG:
            at = next(
                (
                    k
                    for k in range(len(cur) - 1, len(cur) // 2, -1)
                    if ITEM.match(cur[k][2]) or END.search(cur[k - 1][2])
                ),
                len(cur),
            )
            if ITEM.match(ln[2]) or END.search(cur[-1][2]):
                at = len(cur)
            out.append(cur[:at])
            cur = cur[at:]
            size = sum(len(x[2]) for x in cur)
        cur.append(ln)
        size += len(ln[2])
    if cur:
        out.append(cur)
    return out


def _hint(lines, room):
    """줄마다 앞부분을 고르게: 뒤쪽 줄에 무엇이 있는지도 메뉴에서 보이게."""
    out = []
    if sum(len(t) + 1 for t in lines) <= room:
        return ' '.join(lines)
    for i, t in enumerate(lines):
        if room < 12:
            break
        share = max(12, room // (len(lines) - i))
        s = t if len(t) <= share else t[: share - 1].rstrip() + '…'
        out.append(s)
        room -= len(s)
    return ' '.join(out)


def sections(pages):
    """[{'제목', '위 제목', 'lines': [(쪽, 글 묶음 번호, 글)]}] — 글 묶음 번호는 그 쪽의 parts 차례."""
    out, over_said, number = [], None, 0

    def new(title, over):
        out.append({'제목': title, '위 제목': [x for x in over if x], 'lines': []})

    last = None
    for pg in pages:
        for part in pg['parts']:
            here = (part['title'], tuple(part['over']))
            if here != last:
                new(part['title'], part['over'])
                over_said = None
            last = here
            for t in part['text'].split('\n'):
                t = clean(t)
                if not t:
                    continue
                a = ARTICLE.match(t)
                if a:
                    new(
                        re.sub(r'\s+', '', t[: a.start(1) - 1]) + '(' + a[1].strip() + ')',
                        [*part['over'], part['title'], over_said],
                    )
                elif CHAPTER.match(t):
                    over_said = t
                    new(t, [*part['over'], part['title']])
                out[-1]['lines'].append((pg['page'], number, t))
            number += 1
        for ti, tb in enumerate(pg['tables']):  # 줄·칸으로 읽지 못한 표: 줄마다 칸 글을 이어 글로
            if tb.get('box') or tb['read']['ok'] or tb.get('course_rows'):
                continue
            rows = [' | '.join(dict.fromkeys(clean(c) for c in r if c and clean(c))) for r in tb['rows']]
            rows = [r for r in rows if r]
            if rows:
                new((tb['read']['title'] or tb.get('title') or '표'), tb.get('over') or [])
                out[-1]['lines'] = [(pg['page'], None, r) for r in rows]
                out[-1]['표'] = ti
            last = None
    kept = []
    for i, s in enumerate(out):  # 제목 줄뿐인 장·절은 다음 묶음의 위 제목으로 이미 들어 있음
        if (
            len(s['lines']) == 1
            and s['제목']
            and squeeze(s['lines'][0][2]) == squeeze(s['제목'])
            and i + 1 < len(out)
            and s['제목'] in out[i + 1]['위 제목']
        ):
            out[i + 1]['lines'][:0] = s['lines']
            continue
        kept.append(s)
    out = kept
    return [s for s in out if s['lines'] and re.search(r'[가-힣A-Za-z0-9]{2}', ' '.join(x[2] for x in s['lines']))]


def candidates(pages):
    made = []
    for s in sections(pages):
        parts = _split(s['lines'])
        for i, lines in enumerate(parts):
            title = s['제목'] or (lines[0][2][:40] + ('…' if len(lines[0][2]) > 40 else ''))
            made.append(
                {
                    '제목': title + (' (%d/%d)' % (i + 1, len(parts)) if len(parts) > 1 and s['제목'] else ''),
                    '위 제목': s['위 제목'],
                    'lines': lines,
                    '표': s.get('표'),
                }
            )
    seen = {}
    for m in made:
        seen.setdefault(squeeze(m['제목']), []).append(m)
    for same in seen.values():  # 같은 제목이 여럿이면 위 제목이나 쪽을 붙여 가른다
        if len(same) < 2:
            continue
        for m in same:
            up = next((x for x in reversed(m['위 제목']) if squeeze(x) != squeeze(m['제목'])), None)
            m['제목'] = (up + ' > ' if up else '') + m['제목']
        for name in {m['제목'] for m in same}:
            twins = [m for m in same if m['제목'] == name]
            if (
                len({tuple(m['위 제목']) for m in twins}) > 1
            ):  # 위 제목이 서로 다르면(학과마다 같은 제목) 다른 부분을 앞에 붙인다
                common = set.intersection(*[set(m['위 제목']) for m in twins])
                for m in twins:
                    m['제목'] = ' > '.join([x for x in m['위 제목'] if x not in common][-2:] + [m['제목']])
                again = {}
                for m in twins:
                    again.setdefault(m['제목'], []).append(m)
                for group in again.values():
                    if len(group) > 1:
                        for k, m in enumerate(group):
                            m['제목'] = '%s (%d쪽%s)' % (
                                m['제목'],
                                m['lines'][0][0],
                                '-%d' % (k + 1) if sum(x['lines'][0][0] == m['lines'][0][0] for x in group) > 1 else '',
                            )
                continue
            if len(twins) > 1:
                for m in twins:
                    m['제목'] = '%s (%d쪽)' % (name, m['lines'][0][0])
                for t in {m['제목'] for m in twins}:
                    again = [m for m in twins if m['제목'] == t]
                    if len(again) > 1:
                        for k, m in enumerate(again):
                            m['제목'] = '%s-%d)' % (t[:-1], k + 1)
    sizes = [sum(len(x[2]) + 1 for x in m['lines']) for m in made]
    room = LONG * 2  # 다 들어가면 전문을, 넘치면 긴 글부터 같은 길이로 줄여 싣는다
    while room > 40 and sum(min(n, room) for n in sizes) > HINT_ALL:
        room -= 20
    out = []
    for m in made:
        text = '\n'.join(x[2] for x in m['lines'])
        used = {}
        for page, no, t in m['lines']:
            if no is not None:
                used.setdefault((page, no), []).append(t)
        data = {
            '제목': m['제목'],
            '위 제목': m['위 제목'],
            '원문': text,
            '메뉴': _hint([x[2] for x in m['lines']], room),
        }
        out.append(
            {
                'type': 'text',
                'page': m['lines'][0][0],
                'pages': sorted({x[0] for x in m['lines']}),
                'data': data,
                'used': [[p, squeeze(''.join(ts))] for (p, _no), ts in used.items()],
                'from_table': m['표'],
            }
        )
    return out
