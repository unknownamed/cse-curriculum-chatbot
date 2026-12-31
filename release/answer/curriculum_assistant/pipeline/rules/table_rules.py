"""원문 표와 표시를 묻는 질문: 학과별 수강제한 표, 연계표, 배분표, 합계 칸의 괄호, ※ 표시, 풀이가 없는 표기.

두 자리에서 쓴다. 고르기 뒤에는 고르기 결과(sel)의 질문 풀이를 바로잡고(table_said, by_number),
작성 입력을 만든 뒤에는 표의 값을 읽기 쉽게 고치거나 답을 맨 앞에 넣어 돌려준다. 맞는 질문이 아니면 받은 그대로 둔다.
"""

import json
import re

from . import area_rules, course_rules, credit_rules, follow_up_rules, requirement_rules
from .shared import ANSWER_FIRST, add_row, answer_with, bare, flat, put_row

# 목록을 달라는 말
_ASKS_LIST = re.compile(
    r'목록|리스트|뭐|뭔|무엇|무슨|어떤|있어|있나|있는지|있을까|있습|있는가|알려|보여|있음|있냐|있니|있죠|있지|정리|말해|나열|적어(?!도)'
)


def whole_rows(kg, note, sel):
    """'학과별로 수강제한 걸린 교양 뭐 있어?' — 이 학과에 적용되지 않는 표를 통째로 물었으면, 행마다의 과목을 그 계산 칸의 '답'으로 적는다."""
    q = str(note.get('질문') or '')
    cells = note.get('계산') or []
    if not isinstance(cells, list) or not _ASKS_LIST.search(q) or re.search(r'몇|얼마|합|왜|이유|비고', q):
        return note
    foreign = {kg.nodes[n]['name'] for n in sel.get('nodes') or [] if n in kg.nodes and not kg.applies(n)}
    dept = str(kg.curriculum.get('학과') or '')
    if re.search(re.escape(dept[:2]) + r'|컴공|우리|(?<![가-힣])(?:나|저|내|제)(?![가-힣])', q):
        return note
    out, done = [], False
    for cell in cells:
        lines = cell.get('표의 행마다') if isinstance(cell, dict) else None
        if lines and cell.get('항목') in foreign and not _names_row(cell, q):
            text = ' / '.join(
                '%s: %s' % (k, ', '.join(re.sub(r'\([A-Z]{3}\d{4}\)$', '', n) for n in v.get('과목') or []))
                for k, v in lines.items()
                if isinstance(v, dict)
            )
            cell = {
                '항목': cell['항목'],
                '답': '표에 있는 과목 %s개 — %s (%s 행은 없음)' % (cell.get('전체 과목 수'), text, dept),
                **{k: v for k, v in cell.items() if k != '항목'},
            }
            done = True
        out.append(cell)
    return dict(note, **{'계산': out}) if done else note


def _names_row(cell, q):
    """질문이 표의 행 이름(학과)이나 이수구분을 짚었는가."""
    rows = [w for k in cell['표의 행마다'] for w in re.split(r'[/·,]', k) if w]
    return any(w in q for w in rows + list(cell.get('이수구분마다') or {}))


# 표 이름의 말과 목록·개수를 달라는 말 — 질문에서 이것을 빼고 남는 말이 없으면 표를 통째로 물은 것이다
_TABLE_WORDS = re.compile(
    r'교과목|과목|학과\s*때문에|(?:학과|(?<![가-힣])과)(?:별(?:로)?|마다)?|수강\s*(?:제한|불가|금지)|수강이|제한(?:이|된|되는|있는)?|금지된|막(?:히는|힌|혀\s*있는|아\s*놓은)|걸(?:린|리는|려\s*있는)|(?:못|안)\s*듣(?:는|게\s*하는)|교양|(?<=[양목])들|균형|확대|기초|목록|리스트|현황|표|전부|전체|모두|총|다|싹|쭉|이름|만|좀'
    r'|뭔지|뭐뭐|뭐|무엇|무슨|어떤|거|것|게|몇|개|중|에|인지|있(?:어|나|는지|는|음|냐|니|습니까|을까)|요|알려|보여|말해|정리해|적어(?!도)|줘|주세요|줄래|야|이야|임|이에요|예요|이|가|은|는|을|를|의|[\s?？!.,~ㅋㅎ]'
)

_OTHER_DEPT = re.compile(r'(?<![가-힣])(?!컴퓨터)[가-힣]{2,}(?:학과|학부|과)\s*(?:학생|재학생)')


def table_itself(kg, note, sel):
    """'학과별로 수강제한 걸린 교양 뭐뭐있음?' — 이 학과에 적용되지 않는 표를 통째로 물었으면 표의 내용이 답이 되게 한다.

    항목·범위·주장에 되풀이된 '이 학과에는 해당 없음'을 '이 표에 없는 학과' 한 칸으로 모으고, 질문 풀이를 표를 묻는 말로 바꾼다.
    항목 이름의 '해당 없음'은 이름으로 항목을 찾는 일이 모두 끝난 뒤 table_named가 뗀다.
    """
    if not _asks_whole_table(note, sel):
        return note
    foreign = {kg.nodes[n]['name']: n for n in sel.get('nodes') or [] if n in kg.nodes and not kg.applies(n)}
    cell = next(
        (
            c
            for c in note.get('계산') or []
            if isinstance(c, dict) and c.get('항목') in foreign and isinstance(c.get('표의 행마다'), dict)
        ),
        None,
    )
    if not cell or not _names_table(kg, note, sel, cell, foreign[cell['항목']]):
        return note
    dept = str(kg.curriculum.get('학과') or '')
    out = dict(note, **{'계산': [_with_dept_apart(c, dept) if c is cell else c for c in note['계산']]})
    if isinstance(note.get('근거'), list):
        out['근거'] = [_without_not_ours(item, cell['항목']) for item in note['근거']]
    if note.get('질문 풀이'):
        out['질문 풀이'] = _table_reading(kg, out, cell)
    return out


def _asks_whole_table(note, sel):
    """표 이름의 말과 목록·개수를 달라는 말뿐인 질문인가. 다른 말이 섞였거나 학생 기록·다른 학과 학생을 물었으면 아니다."""
    q, read = str(note.get('질문') or ''), str(note.get('질문 풀이') or '')
    return not (
        (sel or {}).get('route') in ('OUT_OF_SCOPE', 'SERVICE')
        or sel.get('courses')
        or sel.get('질문 대상') in ('본인 기록', '둘 다', '다른 사람')
        or not isinstance(note.get('계산') or [], list)
        or not ('몇' in q or _ASKS_LIST.search(q))
        or not re.search(r'교양|과목|목록|표', q)
        or _TABLE_WORDS.sub('', q)
        or _OTHER_DEPT.search(read)
    )


def _names_table(kg, note, sel, cell, node):
    """질문이 이 표의 이름을 말했는가 — 함께 고른 다른 항목의 이름에도 있는 말은 이 표를 짚은 것이 아니다."""
    asked = re.sub(r'\s+', '', str(note.get('질문') or ''))
    rows = [w for k in cell['표의 행마다'] for w in re.split(r'[/·,]', k) if w]
    others = ' '.join(kg.nodes[n]['name'] for n in sel.get('nodes') or [] if n in kg.nodes and n != node)
    title = [
        w
        for w in re.findall(r'[가-힣]{2,}', _short_name(cell['항목']))
        if w not in rows and w not in ('학생', '교양', '전공', '과목', '교과목') and w not in others
    ]
    return any(w in asked or len(w) > 3 and w[-2:] in asked for w in title)


def _short_name(name):
    """항목 이름에서 끝의 '(… 해당 없음)'을 뗀 것."""
    return re.sub(r'\s*\([^()]*해당 없음\)\s*$', '', name)


def _without_not_ours(item, name):
    """그 표의 근거 항목에서 범위 칸과 '… 해당하지 않음' 줄을 뺀 것. 다른 항목은 그대로."""
    if not isinstance(item, dict) or item.get('항목') != name:
        return item
    return {
        k: (
            [x for x in v if not re.search(r'해당하지 않음$', str(x))]
            if k == '원문이 정한 것' and isinstance(v, list)
            else v
        )
        for k, v in item.items()
        if k != '범위'
    }


def _with_dept_apart(cell, dept):
    """'답'에서 '(… 행은 없음)'을 떼고, 이 학과가 표에 없다는 것을 따로 한 칸에 적은 계산 칸."""
    no_row = r'\s*\(%s 행은 없음\)$' % re.escape(dept)
    return dict(
        {k: re.sub(no_row, '', v) if k == '답' and isinstance(v, str) else v for k, v in cell.items()},
        **{'이 표에 없는 학과': dept}
    )


def _table_reading(kg, note, cell):
    """표를 묻는 말로 바꾼 질문 풀이. 학점·개수처럼 다른 것을 물었으면 '우리 학과 학생에게 적용되는'만 뺀다."""
    read, name = str(note['질문 풀이']), cell['항목']
    whole = (
        '몇' not in str(note.get('질문') or '')
        and any('답' in c for c in note['계산'] if isinstance(c, dict) and c.get('항목') == name)
        and not re.search(r'학점|학기|시간|시수|영역|번호|이유|언제|몇|개수|영문', read)
    )
    if whole:
        return "'%s' 표의 행(%s)마다 적힌 과목을 묻고 있다." % (_short_name(name), ', '.join(cell['표의 행마다']))
    return re.sub(
        re.escape(kg.curriculum['짧은 이름'])
        + r'\s*학생(?:들)?(?:에게|이|은|의|한테)?\s*(?:(?:적용|해당)(?:되는|하는)\s*)?',
        '',
        read,
    )


def table_named(note):
    """table_itself가 고른 표의 항목 이름에서 '(… 해당 없음)'을 뗀다. 작성 입력 전체에서 같은 이름을 함께 바꾼다."""
    for cell in note.get('계산') or []:
        if not isinstance(cell, dict) or '이 표에 없는 학과' not in cell:
            continue
        name = cell['항목']
        short = _short_name(name)
        inner = lambda x: json.dumps(x, ensure_ascii=False)[1:-1]
        if short != name:
            return json.loads(json.dumps(note, ensure_ascii=False).replace(inner(name), inner(short)))
    return note


def row_meaning(note):
    """배분표에서 '원문 행 명칭 풀이'가 있는 행은 그 풀이를 행의 맨 앞에 둔다 — '전공 › 심화전공 › 소계'가 전공 전체의 소계라는 것을 먼저 읽게."""
    out = []
    for item in note.get('근거') or []:
        rows = item.get('행') if isinstance(item, dict) else None
        if isinstance(rows, list) and any(isinstance(r, dict) and r.get('원문 행 명칭 풀이') for r in rows):
            item = dict(item, 행=[_meaning_first(r) for r in rows])
        out.append(item)
    return dict(note, **{'근거': out}) if out else note


def _meaning_first(row):
    """행의 풀이를 '이 행의 뜻'이라는 이름으로 맨 앞에 옮긴 것."""
    if not isinstance(row, dict) or not row.get('원문 행 명칭 풀이'):
        return row
    return {'이 행의 뜻': row['원문 행 명칭 풀이'], **{k: v for k, v in row.items() if k != '원문 행 명칭 풀이'}}


# 조회문의 항목 꼴 — (이름:종류 {속성})
_NODE_PATTERN = re.compile(r'\(\s*([A-Za-z_가-힣][\w가-힣]*)?\s*(?::[^(){}]*?)?\s*(\{[^{}]*\})?\s*\)')


def table_shown(kg, note, sel):
    """표 항목만 id로 집은 조회가 실패했지만 그 표가 이미 행마다 풀려 '계산'에 있으면, 실패 알림('그래프 조회')을 뺀다.

    표의 행은 그래프 속성이 아니라 근거와 계산으로 가므로 답할 근거는 있다. 도중에 끊긴 조회와 관계를 따라간 조회는 무엇까지 보려 했는지 알 수 없어 그대로 둔다.
    """
    result, cypher = note.get('그래프 조회'), str(sel.get('cypher') or '')
    if (
        not isinstance(result, dict)
        or '실패' not in result
        or sel.get('cypher_blocked')
        or sel.get('cypher_broken')
        or re.search(r'\)\s*<?-\s*[\[\-]|\]\s*-\s*>?\s*\(', cypher)
    ):
        return note  # 관계를 따라간 조회는 표만 본 것이 아니다
    patterns = _NODE_PATTERN.findall(cypher)
    node_ids = {v: i for v, m in patterns for i in re.findall(r'\bid\s*:\s*[\'"]([^\'"]+)[\'"]', m)}
    node_ids.update(re.findall(r'([A-Za-z_가-힣][\w가-힣]*)\.id\s*=\s*[\'"]([^\'"]+)[\'"]', cypher))
    if not patterns or any(v not in node_ids for v, _m in patterns):
        return note
    expanded = {
        c.get('항목') for c in note.get('계산') or [] if isinstance(c, dict) and any(k.startswith('행마다') for k in c)
    }  # 프로그램이 표를 행마다 풀어 둔 것
    return (
        {k: v for k, v in note.items() if k != '그래프 조회'}
        if {kg.name(n) for n in node_ids.values()} <= expanded
        else note
    )


def table_said(kg, sel, said):
    """'로드맵 보면 3학년 2학기엔 …' 다음의 '4학년 1학기는?' — 앞에서 이름을 말한 표가 풀이에 빠졌으면 적고, 로드맵이면 조회도 로드맵의 학년·학기 칸을 보게 바꾼다."""
    q, read = str(said[-1] if said else ''), str(sel.get('question_resolved') or '')
    if (
        len(said) < 2
        or not read
        or len(re.sub(r'\s', '', q)) > 14
        or re.search(r'편성표|권장표|배분표|구조표|요건|졸업', q)
    ):
        return
    for n in sel.get('nodes') or []:
        node = kg.nodes.get(n) or {}
        word = next(
            (
                w
                for w in ('로드맵', '배분표', '연계표')
                if node.get('kind') == '설명' and w in node['name'].split('(')[0]
            ),
            None,
        )
        if word and word not in q and word not in read and any(word in str(t) for t in said[-4:-1]):
            table = '교육과정 로드맵' if word == '로드맵' else word
            says_term = re.search(r'[1-4]\s*학년|(?<!\d)[1-4]\s*[-/]\s*[12](?!\d)', q)
            sel['question_resolved'] = (
                '%s에서 %s (앞 질문에 이어 묻는다)' % (table, q.strip()) if says_term else '%s에서 %s' % (table, read)
            )
            sel['풀이에서 되돌린 이름'] = {'앞': read, '뒤': sel['question_resolved']}
            cypher = str(sel.get('cypher') or '')
            if word == '로드맵' and '로드맵배치' not in cypher and re.search(r'\.편성학[년기]', cypher):
                cypher = re.sub(r"('[12]학기')\s+IN\s+(\w+)\.편성학기", r'\2.로드맵배치학기 = \1', cypher)
                sel['cypher'] = cypher.replace('.편성학기', '.로드맵배치학기').replace('.편성학년', '.로드맵배치학년')
                sel['로드맵 칸으로 바꾼 조회'] = True
            return


_MARKS = '①②③④⑤⑥⑦⑧⑨'


def _axes(kg, nid):
    """두 목록을 견주는 표(연계표)면 [(목록 이름, 항목 이름들, {자료의 번호: 항목})] 두 개, 아니면 [].

    자료의 번호는 이름 끝의 번호('학과 교육목표 4')나 원문 목록의 ①(전공능력)이다. 번호가 없는 목록이면 {}.
    """
    from ..knowledge.table_groups import crossed

    table = crossed(kg, nid)
    title = table and re.fullmatch(
        r'(.+?)(?<!학)[와과]\s+(.+?)\s*연계표', re.sub(r'\([^)]*\)|\s*\d+~\d+', '', kg.name(nid))
    )
    if not title:
        return []
    marked = _marked_labels(kg)
    out = []
    for name, items in zip(title.groups(), (table['행마다 칸 값별 이름'], table['열마다 칸 값별 이름'])):
        numbers = {}
        for item in items:
            last = re.search(r'\d+$', flat(item))
            numbers[item] = int(last[0]) if last else marked.get(flat(item))
        by_number = {n: item for item, n in numbers.items()} if None not in numbers.values() else {}
        out.append((name, list(items), by_number))
    return out


def _marked_labels(kg):
    """원문 목록에서 ①②③으로 번호를 매긴 항목 → 그 번호."""
    out = {}
    for node in kg.nodes.values():
        for row in node.get('member_rows') or []:
            text = str((row.get('values') or {}).get('규정 원문') or '')
            if text[:1] and text[0] in _MARKS:
                out[flat(row.get('label'))] = _MARKS.index(text[0]) + 1
    return out


def by_number(kg, sel, q, said, answers):
    """'대학 교육목표 중엔 4번이 어디랑 젤 가까워' — 번호가 없는 목록에 번호를 붙여 읽은 풀이를, 같은 표에서 번호가 있는 맞은편 목록(학과 교육목표 4)의 그 번호로 되돌린다.

    질문이 그 목록의 이름을 스스로 말했고, 이 대화에 그 목록의 항목이 늘어놓인 적이 없을 때만 바꾼다 — 늘어놓은 뒤의 '3번'은 그 셋째 항목일 수 있다.
    """
    if re.search(r'(?:세|네|다섯|[3-5])\s*(?:개|가지)\s*(?:중|가운데)|마지막|첫', q):
        return
    said_numbers = re.findall(
        r'(?<![\d.])(\d)\s*번(?!째|\s*(?:이나|이상|까지|만|더|씩|정도|들[었어은을]|했|해야|하[면고는]|재?수강))', q
    )
    read = str(sel.get('question_resolved') or '')
    if len(said_numbers) != 1 or not re.search(r'연계|연관|연결|관련|가까|가깝|이어|맞[는닿]|통하', q + read):
        return
    n, found = int(said_numbers[0]), []
    for nid in sel.get('nodes') or []:
        two = _axes(kg, nid) if nid in kg.nodes else []
        for (name, items, numbers), (other, _items, other_numbers) in zip(two, two[::-1]):
            if numbers or n not in other_numbers:
                continue
            if (
                _calls_list(name, other, q)
                and not _listed_before(items, [*said, *(answers or [])])
                and _reading_put_number(name, other, items, n, read)
                and not _numbered_by_answer(items, n, answers)
                and not _means_that_list(name, other, items, n, q, said, answers)
            ):
                found.append((name, other, other_numbers[n]))
    if len(found) != 1:
        return
    name, other, item = found[0]
    item = item if flat(other) in flat(item) else '%s %d번(%s)' % (other, n, item)
    sel['풀이에서 되돌린 이름'] = {'앞': read, '뒤': item}
    sel['question_resolved'] = '"%d번"은 %s — %s에는 번호가 없다. %s 가운데 %s 연계되는 것을 묻는다: %s' % (
        n,
        item,
        name,
        name,
        _with_and(item),
        q.strip(),
    )


def _calls_list(name, other, q):
    """질문이 이 목록을 이름으로 불렀는가 — 두 목록의 끝말이 같으면('대학 교육목표'·'학과 교육목표') 앞말까지 있어야 한다."""
    head, tail = r'\s*'.join(name.split()[:-1]), name.split()[-1]
    if tail in other.split():
        return re.search(r'%s\s*(?:%s\s*)?%s' % (head, tail[:2], tail[2:]), q)
    return re.search(r'%s|%s\s*표' % (tail[:2] + r'\s*' + tail[2:], tail[2:]), q)


def _bare_items(items):
    """괄호 앞까지의 항목 이름(빈칸 없이)."""
    return [flat(item.split('(')[0]) for item in items]


def _listed_before(items, texts):
    """이 대화의 어느 말에 목록의 항목이 둘 이상 나왔는가."""
    return any(
        sum(re.sub('역량$', '', item) in flat(re.sub(r'\*', '', str(t))) for item in _bare_items(items)) >= 2
        for t in texts
    )


def _title_pattern(name, other):
    """목록 이름의 정규식. 끝말이 맞은편과 다르면 앞말은 없어도 된다."""
    tail = name.split()[-1]
    if tail in other.split():
        return r'\s*'.join(name.split())
    return r'(?:%s\s*)?%s' % (r'\s*'.join(name.split()[:-1]), tail)


def _reading_put_number(name, other, items, n, read):
    """질문 풀이가 번호 없는 이 목록에 번호를 붙였는가 — '대학 교육목표 중 4번' 또는 '4번(소통적 감성인)'."""
    if re.search(_title_pattern(name, other) + r'\s*(?:중\S*|가운데\S*|의)?\s*%d\s*번' % n, read):
        return True
    gloss = re.search(r'(?<!\d)%d\s*번?\s*\(([^)]+)\)' % n, read)
    return bool(gloss) and any(b in flat(gloss[1]) or flat(gloss[1]) in b for b in _bare_items(items))


def _numbered_by_answer(items, n, answers):
    """앞 답이 이 목록에 번호를 매겨 보여 주었는가."""
    return any(
        re.search(r'(?:^|\n)[\s*\-]*(?:%d\s*[.)]|%s)[\s*]*%s' % (n, _MARKS[n - 1], r'\s*'.join(item)), str(a))
        for a in answers or []
        for item in _bare_items(items)
    )


def _means_that_list(name, other, items, n, q, said, answers):
    """번호가 맞은편 목록의 것이 아닐 수 있는가: 맞은편을 이름으로 말했거나('대학 교육목표 2번이랑 가까운 학과 목표는?'),
    '대학 교육목표 3번은'처럼 바로 붙여 불렀거나(셋째 항목일 수 있음), 맞은편을 앞에서 말한 적이 없을 때."""
    own = [w for w in name.split() if w not in other.split()]
    if any(flat(w) in flat(q) for w in other.split() if w not in name.split()):
        return True
    if n > len(items):
        return False
    if re.search(_title_pattern(name, other) + r'\s*%d\s*번' % n, q):
        return True
    past = flat(' '.join([*(str(t) for t in said[:-1]), *(str(a) for a in answers or [])]))
    before = flat(own[0]) if own else '□'
    return not re.search(r'(?<!%s)%s' % (before, flat(other.split()[-1])), past)


def _with_and(word):
    """조사 '과/와'를 붙인다. 숫자로 끝나면 읽는 소리에 맞춘다('4와', '3과')."""
    last = re.sub(r'\([^)]*\)$', '', word).strip()[-1:]
    return word + ('과' if last in '13678' or '가' <= last <= '힣' and (ord(last) - 44032) % 28 else '와')


def direct_rows(kg, note, sel):
    """질문에 바로 답이 되는 셈·대조 줄을 '계산'의 맨 앞에 넣는다 — '편성 순서'·'말한 과목의 학점 합'처럼 고르기 뒤에 정해 둔 것이 먼저다."""
    found = [
        credit_rules.cap_kept(kg, note, sel),
        course_rules.late_ok(kg, note, sel),
        area_rules.opened_by(kg, note, sel),
        area_rules.not_ours(kg, note, sel),
        area_rules.related_area(kg, note, sel),
        area_rules.only_these(kg, note, sel),
        sel.get('앞 목록과 다른 점'),
    ]
    order, no_other_type = sel.get('편성 순서'), sel.get('다른 전공유형 없이')
    rows = [
        order and {'계산': '원문 표의 학년·학기 순서', '답': order, '선수과목 지정': '원문에 없음'},
        sel.get('남았다고 말한 과목'),
        sel.get('넘긴 구분 학점'),
        sel.get('말한 과목의 학점 합'),
        no_other_type and {'계산': '다른 전공유형을 하지 않아도 졸업할 수 있는지', '답': no_other_type['답']},
        *found,
    ]
    rows = [row for row in rows if row]
    if sel.get('말한 과목의 학점 합'):
        note = requirement_rules.known_words(note)
        if '둘을 합치면' in str(sel['말한 과목의 학점 합'].get('답')):
            note = dict(
                note,
                **{
                    '질문 풀이': '%s — 이번에 말한 과목들이 모두 몇 학점이고, 앞에서 말한 학점과 합치면 몇 학점인지 묻는다'
                    % str(note.get('질문') or '').strip()
                }
            )
    return dict(note, **{'계산': rows + list(note.get('계산') or [])}) if rows else note


_ASKS_MEANING = re.compile(
    r'뭐(?:예|에|야|지|죠|임|냐|래|ㅇ|\s*\?)|뭔(?:지|가|데|\s*(?:뜻|말|의미|숫자))|무엇|무슨|뜻|의미|왜|어떤\s*(?:값|숫자|수)'
)


def unsaid(kg, note, sel):
    """'144 옆 괄호의 102는 뭐예요?' — 원문이 뜻을 풀이하지 않은 값이면 확인할 수 없다고 답하고, 맞춰 본 셈은 참고로만 적는다."""
    q = str(note.get('질문') or '')
    if not _ASKS_MEANING.search(q):
        return note
    said_numbers = set(re.findall(r'(?<![\d.])\d{2,}(?![\d.])', q))
    claims = [c for n in sel.get('nodes') or [] for c in kg.claims.get(n) or []]
    glosses = {
        c['id']: c
        for c in claims
        if c.get('관계') == '뜻'
        and c.get('해결') == '원문이 정하지 않음'
        and re.search(r'괄호', str(c.get('세부')))
        and said_numbers & set(re.findall(r'\d{2,}', str(c.get('세부'))))
    }
    if len(glosses) != 1:
        return note
    gloss = next(iter(glosses.values()))
    numbers = said_numbers & set(re.findall(r'\d{2,}', str(gloss['세부'])))
    equal_sums = [
        re.sub(r'\s*\([^()]*\)\s*$', '', str(x['세부']))
        for x in claims
        if str(x.get('값')) in numbers and x.get('해결') == '정함' and x.get('유도')
    ]

    note = dict(
        note,
        **{
            '근거': [
                dict(e, **{k: _without_sums(x, numbers) for k, x in e.items()}) if isinstance(e, dict) else e
                for e in note.get('근거') or []
            ]
        }
    )  # 맞춰 본 셈은 아래 답에만 한 번 적는다. 근거에도 있으면 원문이 적은 뜻처럼 읽힌다
    return put_row(
        note,
        {
            '계산': '%s의 뜻' % gloss['세부'],
            '답': '원문에 뜻풀이가 없어 확인할 수 없음%s'
            % (
                '(참고: %s과 값이 같다는 것은 프로그램이 맞춰 본 셈이고, 원문이 적은 뜻이 아님)' % equal_sums[0]
                if equal_sums
                else ''
            ),
        },
    )


def _without_sums(lines, numbers):
    """근거 줄에서 이 숫자를 맞춰 본 계산 줄('[계산…')을 뺀 것."""
    if not isinstance(lines, list):
        return lines
    return [
        x
        for x in lines
        if not (isinstance(x, str) and '[계산' in x and any(re.search(r'(?<!\d)%s(?!\d)' % n, x) for n in numbers))
    ]


def final_doc(user, sel, q):
    """'교육과정 최종 확정된 거 맞아요?' — 학사담당자가 확인한 결론만 답에 넣는다. 특정 파일이나 판본을 물은 것이면 그대로 둔다."""
    if (
        sel.get('nodes') != ['RU.DOC_FINAL']
        or not re.search(r'확정|최종', q)
        or re.search(r'판본|파일|버전|pdf|PDF|같은', q)
    ):
        return user
    keep = [
        dict(e, 항목=re.sub(r'\s*\([^()]*판본[^()]*\)', '', str(e.get('항목')))) if isinstance(e, dict) else e
        for e in user.get('근거') or []
    ]
    return add_row(
        dict(user, 근거=keep),
        {
            '계산': '교육과정이 최종 확정된 것인지',
            '답': '확정됨 — 학사담당자가 최종 확정본이라고 확인함',
            '나중에 바뀔 수 있는지': '자료에 적혀 있지 않음',
        },
        '%s — %s' % (q.strip(), ANSWER_FIRST),
    )


def no_gloss(kg, user, sel, said, judged):
    """'개설학기에 이룸이라고 써있는건 뭔말이야' — 자료에 풀이가 없는 개설학기 표기면, 확인되지 않는다는 답과 그렇게 적힌 과목을 준다."""
    q = str(said[-1])
    if not re.search(r'뭔|뭐|무슨|뜻|의미|언제|무엇|머', q):
        return user
    terms = {str(c['attrs'].get('term')) for c in kg.courses.values() if c['attrs'].get('term')}
    term = next(
        (t for t in terms if re.fullmatch(r'[가-힣]{2,}', t) and not re.search(r'하계|동계', t) and t in q), None
    )
    if not term:
        return user
    return answer_with(
        user,
        '개설학기 칸의 "%s"이 무슨 뜻인지' % term,
        '자료에 풀이가 없어 확인되지 않음',
        None,
        **{
            '"%s"이라고 적힌 과목'
            % term: ', '.join(c['name'] for c in kg.courses.values() if str(c['attrs'].get('term')) == term)
        }
    )


_SUM_OF_CREDITS = re.compile(
    r'(?:그럼|그러면|그리고|그거|그건|전공)*(?:전부|모두|다|총)?학점(?:으로|은|을|도)?(?:전부|모두|다|총)?(?:더하면|합하면|합치면|더한거|합은|합계|합이)\S{0,8}'
)


def major_credits_total(kg, user, sel, said, judged):
    """'(컴공 전공과목 다 해서 몇 개야? > 필수랑 선택 각각은?) 학점으로 다 더하면?' — 편성표에 있는 전공 과목의 학점을 모두 더해 답한다."""
    before = ' '.join(said[-3:-1])
    if (
        judged
        or not _SUM_OF_CREDITS.fullmatch(bare(said[-1]))
        or not re.search(r'전공', before)
        or not re.search(r'몇\s*(?:개|과목)|과목\s*수', before)
        or re.search(r'교양|균교|학년|학기|들었|이수', before)
    ):
        return user
    parts = {}
    for course in kg.courses.values():
        kind = str(course['attrs'].get('classification'))
        if kind.startswith('전공'):
            count, credits = parts.get(kind, (0, 0))
            parts[kind] = count + 1, credits + (course['attrs'].get('credits') or 0)
    return answer_with(
        user,
        '전공 편성표에 있는 과목의 학점을 모두 더한 값',
        '%g학점 — %s'
        % (
            sum(credits for _count, credits in parts.values()),
            ' + '.join('%s %d과목 %g학점' % (kind, *parts[kind]) for kind in sorted(parts, reverse=True)),
        ),
        '앞에서 개수를 물은 전공 과목들의 학점을 모두 더하면 얼마인지 묻는다',
        참고='편성표에 있는 과목을 모두 더한 값이고, 졸업에 필요한 전공 학점(78학점)과 다름',
    )


def printed_total(kg, user, sel, said, judged):
    """'학점 다 더하면 144 맞아? 어디선 102라던데' — 합계 칸에 함께 적힌 두 수가 각각 무엇과 맞는지 답한다."""
    q = said[-1]
    if (
        judged
        or not re.search(r'(?<!\d)102(?!\d)', q)
        or not re.search(r'학점|전공|합', ' '.join(said[-2:]))
        or 'I.CATALOG_TOTALS' not in kg.nodes
    ):
        return user
    if not any(isinstance(c, dict) and c.get('값') == 102 for c in follow_up_rules.claims(kg, 'I.CATALOG_TOTALS')):
        return user
    return answer_with(
        user,
        '전공 편성표의 학점 합계',
        '144학점이 맞음 — 18쪽 합계 칸에 144와 괄호 (102)가 함께 적혀 있음. 102는 현장실습·표준현장실습 6과목(42학점)을 뺀 합과 같은 값',
        '전공 과목 학점의 합이 144인지, 102는 무엇인지 묻는다',
        자료에_없는_것='괄호 102의 뜻풀이',
    )


def mark_meaning(kg, user, sel, said, judged):
    """'컴공만 하는 애들한테 그 과목 옆에 붙은 ※ 표시는 무슨 의미예요?' — 단일전공 학생에게는 별도 의미가 없다고 답한다."""
    q = said[-1]
    if (
        not re.search(r'※|당구장', q)
        or not re.search(r'무슨|뭔|뭐|뜻|의미|왜', q)
        or not re.search(r'단일|컴공만|저희|우리|저한테|나한테|저는|나는', q)
        or re.search(r'과목\s*(?:이|은|는)?\s*(?:뭐|무엇|어떤|몇)|들어야', q)
        or any('※' in str(x.get('항목')) for x in user.get('근거') or [] if isinstance(x, dict))  # 근거로 답할 수 있다
    ):
        return user
    return answer_with(
        user,
        '※ 표시가 단일전공 학생에게 뜻하는 것',
        '단일전공 학생에게는 별도 의미가 없음(학사담당자 확인)',
        '※ 표시가 단일전공 학생에게 무슨 뜻인지 묻는다',
        덧붙일_말='단일전공 학생에게 필수인 과목인지는 ※가 아니라 이수구분(전공필수·전공선택)으로 정해짐',
    )


def mark(kg, user, sel, said, judged):
    """'(※ 표시를 물은 뒤) 컴구랑 운체에도 그거 있던데 선택이야?' — 필수인지는 ※가 아니라 이수구분으로 정해진다고 답한다."""
    q = said[-1]
    courses = [c for c in course_rules.courses_named_or_short(kg, q) if course_rules.kind_of(c).startswith('전공')]
    if (
        len(said) < 2
        or not re.search(r'※|별표|당구장', said[-2])
        or not courses
        or not re.search(r'선택|필수|들어야|안\s*들', q)
        or re.search(r'부전공|복수', q)
    ):
        return user
    return answer_with(
        user,
        '%s의 이수구분' % ', '.join(c['name'] for c in courses),
        '; '.join(
            '%s은 %s'
            % (
                c['name'],
                course_rules.kind_of(c)
                + (
                    '라서 단일전공 학생도 꼭 이수해야 함'
                    if course_rules.kind_of(c) == '전공필수'
                    else '이라 꼭 이수해야 하는 과목은 아님'
                ),
            )
            for c in courses
        ),
        '그 과목이 단일전공 학생에게 필수인지 선택인지 묻는다',
        덧붙일_말='필수인지는 이수구분으로 정해지고, ※ 표시는 단일전공 학생에게 별도 의미가 없음',
    )
