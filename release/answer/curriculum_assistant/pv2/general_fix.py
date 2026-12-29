"""[12-24 문제 재검토] 성적표가 없는 질문까지 함께 쓰는 고침 — 모델 호출·고르기 요청은 그대로, 걸리는 턴의 작성 입력만 바뀐다."""
import json
import re
from decimal import Decimal

from . import credit_observations as co

# ── P99·P149: 지금 학점 + 더 들을 학점 ──
AFTER = '더 들은 뒤의 학점과 원문 기준 비교'
CAPPED = '교양 인정 상한을 적용한 학점'
_COUNT = {'하나': 1, '한': 1, '둘': 2, '두': 2, '셋': 3, '세': 3, '넷': 4, '네': 4, '다섯': 5, '여섯': 6, '일곱': 7, '여덟': 8}
_MORE = re.compile(r'(\d+(?:\.\d+)?)\s*학점\s*(짜리|씩)?\s*(?:을|를|만|로|정도|쯤)?\s*(과목|수업)?\s*(?:을|를|만)?\s*(?:(하나|둘|셋|넷|다섯|여섯|일곱|여덟|한|두|세|네|몇|\d+)\s*(과목|개)?)?\s*(?:를|을|만|정도|쯤)?\s*더')


def _more(texts, raw):
    """'교양 6학점 더' → 6, '3학점짜리 두 개 더' → 6. raw(고르기가 옮긴 숫자 원문)의 수와 같은 자리만."""
    want = re.findall(r'\d+(?:\.\d+)?', str(raw))
    for t in reversed([str(x) for x in texts if x]):
        for m in _MORE.finditer(t):
            if want and m.group(1) == want[-1]:
                one, k = Decimal(m.group(1)), m.group(4); n = _COUNT.get(k) or (int(k) if k and k.isdigit() else None)   # [12-25 F285] '3학점 과목 두 개 더'·'3학점 두 과목 더'는 6, '6학점 두 과목 더'는 두 과목을 합해 6
                if k and not n: return None
                return one * (n or 1) if m.group(2) or one <= 3 else one
    return None


_WITHIN = {'전공필수': '전공', '전공선택': '전공', '최소전공': '전공', '심화전공': '전공', '기초교양': '교양', '균형교양': '교양', '확대교양': '교양', '교양잔여': '교양'}


def _heard_plan(heard, label, now):
    """[12-26 F361] 말한 학점(said_credits)에서 이 요건에 더 들을 학점 — '전공 60학점 들었는데 다음 학기에 전공 9학점 들으면'은 '더'가 없어 행이 없었고, 앞에서 물은 가정까지 더하기도 했다."""
    from .student_conditions import _AREA_LABEL
    area = next((a for a, l in _AREA_LABEL.items() if l == label), label); area = None if label == _AREA_LABEL[None] else area
    if dict((a, Decimal(v)) for a, v in heard['들음'] if v is not None).get(area) != now: return None
    plans = [(a, Decimal(v)) for a, v in heard['듣는'] + heard['들을']]
    add = sum((v for a, v in plans if area is None or a == area or _WITHIN.get(a) == area), Decimal(0)); goal = [Decimal(v) for a, v in heard['목표'] if v is not None and a == area]
    return max([add] + [g - now for g in goal])


def after_rows(kg, rows, links, texts, heard=None):
    out = []
    for r in rows:
        if '기준 학점' not in r or '학생이 말한 학점' not in r: continue
        if heard:
            add = _heard_plan(heard, r['요건'], Decimal(r['학생이 말한 학점'])); plan = [add] if add else []
        else:
            asked = [x for x in links or [] if isinstance(x, dict) and x.get('성격') == '가정' and x.get('요건') in kg.nodes and co.label(kg.nodes[x['요건']]) == r['요건']]
            here = [x for x in asked if texts and re.sub(r'\s', '', str(x.get('숫자 원문') or '-')) in re.sub(r'\s', '', str(texts[-1]))]   # 이번 질문의 가정이 있으면 앞 질문의 가정은 더하지 않음
            plan = [_more(texts, x.get('숫자 원문')) for x in here or asked]
        plan = [p for p in plan if p]
        if not plan: continue
        now, add, need = Decimal(r['학생이 말한 학점']), sum(plan), Decimal(r['기준 학점'])
        gap = max(Decimal(0), need - now - add)
        out.append({'확정한 것': AFTER, '요건': r['요건'], '지금 학점': r['학생이 말한 학점'], '더 들을 학점': format(add.normalize(), 'f'),
                    '더한 뒤 학점': format((now + add).normalize(), 'f'), '기준 학점': r['기준 학점'], '기준 조건': r.get('기준 조건'), '기준 교육과정': r.get('기준 교육과정'),
                    '결과': '충족' if not gap else '부족', '부족 학점': format(gap.normalize(), 'f')})
    return out


# ── P63: 말한 학점이 그 영역의 인정 상한을 넘으면 상한 계산도 함께 ──
def cap_rows(kg, observations, selection):
    from . import expand
    if co.basis(kg, selection)['kind'] != 'current': return []
    cap = kg.by_role('credit_cap'); credits, over = [], False
    if not cap or any('credits' == k and v for k, v in (selection.get('slots') or {}).items()): return []   # 고르기가 이미 상한 계산을 부른 턴은 그대로
    for o in observations:
        area = next((a for a in kg.sources(o['requirement'], '요건') if kg.nodes[a]['kind'] == '영역'), None)
        amount = Decimal(o['amount'])
        if area is None or amount % 1: continue
        credits.append({'area': area, 'amount': int(amount)})
        if cap in kg.targets(area, '요건') and amount > kg.nodes[cap]['attrs']['value']: over = True
    if not over: return []
    return [{'확정한 것': CAPPED, **r} for r in expand.credit_compare(kg, credits, [n for n in selection.get('nodes') or []])
            if '교양 인정 상한' in r or '인정 학점 합계' in r]


def numbers_of(rows):
    """검사에 넘길 값 — 위 두 계산의 수는 모두 확정값에서 나온 값."""
    out = set()
    for r in rows:
        if isinstance(r, dict) and r.get('확정한 것') in (AFTER, CAPPED):
            for v in r.values():
                if isinstance(v, (int, str)) and re.fullmatch(r'\d+(?:\.\d+)?', str(v)): out.add(Decimal(str(v)))
    return out


# ── P67: 원문이 이름 앞에 조건을 붙여 적은 과목은 그 표기 그대로 — '(이공계열)자연공학계열을위한인공지능입문' ──
def _conditional(kg):
    """원문 글에 '(조건)과목명'으로 적힌 과목만(그래프가 싣고 있는 원문에서 찾음). 그 과목이 든 묶음·영역도 함께."""
    got = getattr(kg, '_conditional_names', None)
    if got is None:
        import json
        text, names, homes = json.dumps([[n['attrs'], [f.get('value') for f in n.get('facts') or []]] for n in kg.nodes.values()], ensure_ascii=False), {}, set()
        for n in kg.courses.values():
            conds = [kg.name(e['src_node']) for e in kg.inn[n['id']] if e['type'] == '조건부 선택 가능']
            if not conds or not re.search(r'\([^()]{2,24}\)\s*' + re.escape(n['name']), text): continue
            names[n['name']] = '(%s)' % '·'.join(dict.fromkeys(conds))
            up = {e['src_node'] for e in kg.inn[n['id']] if kg.nodes[e['src_node']]['kind'] == '과목 묶음'}
            rules = {e['src_node'] for e in kg.inn[n['id']] if kg.nodes[e['src_node']]['kind'] == '규정'}; up |= {x for r in rules for x in kg.targets(r, '대안') if kg.nodes[x]['kind'] == '과목 묶음'} | rules   # [12-25 F279] 묶음의 대안을 정한 규정
            for _ in range(2): up |= {e['src_node'] for u in list(up) for e in kg.inn[u] if e['type'] in ('필수 이수', '구성') and kg.nodes[e['src_node']]['kind'] == '영역'}
            homes |= up
        got = kg._conditional_names = (names, homes)
    return got


_TOGETHER = re.compile(r'(?:같이|함께|동시에|한\s*학기에|한꺼번에|같은\s*(?:정규\s*)?학기에?)\s*(?:다\s*)?(?:열|개설|들을|들어|들으|듣|수강|신청|이수)|겹치는?\s*학기|학기[가는]?\s*겹')
_TERMS = {'1': ['1학기'], '2': ['2학기'], '1,2': ['1학기', '2학기'], '하계': ['하계 계절학기'], '동계': ['동계 계절학기'], '하계동계': ['하계 계절학기', '동계 계절학기']}


def together(kg, note, sel):
    """[12-25 F253] '운영체제랑 알고리즘이 같이 열리는 학기가 몇 학기야?' — 모델이 만든 조회식이 자기 목록을 세어 1이라 했다. 말한 과목들의 개설 학기가 겹치는지는 프로그램이 정한다."""
    q = str(note.get('질문') or '')
    if not _TOGETHER.search(q) or re.search(r'몇\s*학점|학점\S{0,2}\s*(?:합|얼마)|졸업\s*학점|합치|합\S{0,2}\s*(?:몇|얼마)', q): return note   # [12-25 F285] '같이 들으면 몇 학점이야?'는 학점 합을 물은 것
    flat, found = re.sub(r'\s+', '', q), []
    for c in sorted(kg.courses.values(), key=lambda c: -len(c['name'])):
        n = re.sub(r'\s+', '', c['name'].split('(')[0])
        if len(n) >= 3 and n in flat: found.append((flat.index(n), c)); flat = flat.replace(n, '□' * len(n))
    found = [c for _i, c in sorted(found, key=lambda x: x[0])] if len(found) > 1 else [kg.courses[i] for i in sel.get('courses') or [] if i in kg.courses]
    open_ = {c['name']: _TERMS.get(re.sub(r'\s+', '', str(c['attrs'].get('term') or ''))) for c in found}
    if not 2 <= len(open_) <= 6 or not all(open_.values()): return note
    both = [t for t in next(iter(open_.values())) if all(t in v for v in open_.values())]
    row = {'계산': '말한 과목들이 함께 열리는 학기', '답': '%s — 개설 학기가 겹침' % ', '.join(both) if both else '없음 — 개설 학기가 겹치지 않아 같은 학기에 함께 들을 수 없음', '과목마다 개설 학기': {k: ', '.join(v) for k, v in open_.items()}}
    out = dict(note, **{'계산': [row] + list(note.get('계산') or [])}); rows = (note.get('그래프 조회') or {}).get('결과') if isinstance(note.get('그래프 조회'), dict) else None
    if rows and all(isinstance(r, dict) and all(isinstance(v, (int, float)) for v in r.values()) for r in rows) and not re.search(r'학점', json.dumps(note.get('그래프 조회'), ensure_ascii=False)): out.pop('그래프 조회')   # 센 값만 돌려준 조회는 위 계산이 대신한다
    return out


_ASKS_TERM = re.compile(r'언제|몇\s*학년')
_CELL_PIDS = {'CORE_COMPETENCY': '역량', 'MAJOR_COMPETENCY_MAIN': '능력', 'MAJOR_COMPETENCY_SECONDARY': '능력'}   # 과목 한 줄(expand.course_row)에 없는 과목표 칸 → 그 칸 값 뒤에 붙는 말


def _asked_pids(kg, q):
    """질문이 이름이나 값으로 말한 과목표 칸 {속성 ID: 말한 값}. 값이 다른 이름에도 쓰이는 짧은 말('글로벌'·'의사소통'·'연구')이면 '역량'·'능력'이 붙었을 때만."""
    flat, out = re.sub(r'\s+', '', q), {}
    for pid, tail in _CELL_PIDS.items():
        values = {str(v) for c in kg.courses.values() for v in (kg.column_value(c['id'], pid) or [])}
        said = [v for v in sorted(values) if re.sub(r'\s+', '', v) + tail in flat or len(re.sub(r'\s+', '', v)) >= 5 and re.sub(r'\s+', '', v) in flat]
        if said or ('핵심역량' if tail == '역량' else '전공능력') in flat: out[pid] = said
    return out


def _by_value(kg, sel, pids):
    """고른 영역에서 질문이 말한 칸 값인 과목 — 학기별로 나눠(수를 모델이 세지 않게)."""
    rows = []
    for nid in [n for n in sel.get('nodes') or [] if (kg.nodes.get(n) or {}).get('kind') == '영역'][:2]:
        mem = [kg.nodes[c] for c in dict.fromkeys(kg.sources(nid, '속함', '채울 수 있음')) if (kg.nodes.get(c) or {}).get('kind') == '과목']
        for pid, said in pids.items():
            for v in said:
                hit = [c for c in mem if v in (kg.column_value(c['id'], pid) or [])]; by = {}
                for c in hit: by.setdefault('·'.join(_TERMS.get(re.sub(r'\s+', '', str(c['attrs'].get('term') or ''))) or [str(c['attrs'].get('term') or '-')]), []).append(c['name'])
                if mem and len(hit) <= 45: rows.append({'계산': '%s 과목 가운데 원문 표의 %s 칸이 %s인 것' % (kg.name(nid), re.sub(r'\s*\[.*', '', kg.column_names(mem[0]['id']).get(pid) or '핵심역량'), v), '과목 수': len(hit),
                                                         '개설학기로 나누면': {k: '%d과목: %s' % (len(x), ', '.join(sorted(x))) for k, x in sorted(by.items())}})
    return rows


def asked_cells(kg, note, sel):
    q = str(note.get('질문') or '')
    if '구분' in q:   # [12-25 F275] '이수구분: 전공선택'이 있는 줄의 '구분: 전공'은 뺀다
        def one(x):
            if isinstance(x, list): return [one(v) for v in x]
            if not isinstance(x, dict): return x
            a, b = str(x.get('이수구분') or ''), str(x.get('구분') or '')
            return {k: one(v) for k, v in x.items() if not (k == '구분' and b and a != b and a.startswith(b))}
        note = {k: (v if k in ('질문', '질문 풀이', '처리', '앞 대화') else one(v)) for k, v in note.items()}
    pids = _asked_pids(kg, q); term = _ASKS_TERM.search(q) and '학기' not in q; keys = set()
    def look(x):
        if isinstance(x, list): [look(v) for v in x]
        elif isinstance(x, dict):
            if '과목명' in x or '학수번호' in x: keys.update(re.sub(r'\W', '', k) for k, v in x.items() if v not in (None, '', []))
            [look(v) for v in x.values()]
    look({k: v for k, v in note.items() if k not in ('질문', '질문 풀이', '처리', '앞 대화')})
    pids = {p: v for p, v in pids.items() if not any(('핵심역량' if p == 'CORE_COMPETENCY' else '전공능력') in k for k in keys)}   # 이미 근거나 조회 결과에 그 칸이 있으면 그대로
    if not pids and not term: return note
    extra = _by_value(kg, sel, pids) if not any(v in str(sel.get('question_resolved') or '').replace(' ', '') for x in pids.values() for v in x) else []   # 풀이가 그 값을 빠뜨렸을 때만
    if extra: note = dict(note, **{'계산': extra + list(note.get('계산') or [])})
    by = {c['attrs'].get('code'): c['id'] for c in kg.courses.values()}
    def walk(x):
        if isinstance(x, list): return [walk(v) for v in x]
        if not isinstance(x, dict): return x
        x = {k: walk(v) for k, v in x.items()}; cid = by.get(x.get('학수번호')) if isinstance(x.get('학수번호'), str) else None
        if cid and '과목명' in x:
            col = kg.column_names(cid)
            for pid in pids:
                v = kg.column_value(cid, pid)
                if v and col.get(pid) and not any(re.sub(r'\W', '', col[pid]) in re.sub(r'\W', '', k) for k in x): x[col[pid]] = v[0] if isinstance(v, list) and len(v) == 1 else v
            t = _TERMS.get(re.sub(r'\s+', '', str(x.get('개설학기') or '')))
            if term and t and len(t) > 1 and kg.nodes[cid]['attrs'].get('part') == '교양': x['개설학기'] = '%s(%s 모두)' % (x['개설학기'], '와 '.join(t))
        return x
    return {k: (v if k in ('질문', '질문 풀이', '처리', '앞 대화') else walk(v)) for k, v in note.items()}


_WHOLE = re.compile(r'목록|리스트|뭐|뭔|무엇|무슨|어떤|있어|있나|있는지|있을까|있습|있는가|알려|보여|있음|있냐|있니|있죠|있지|정리|말해|나열|적어(?!도)')   # [12-27 F567] 정리·말해·나열·적어


def whole_rows(kg, note, sel):
    """[12-25 F278] 이 학과에 적용되지 않는 표(학과별 수강제한 교양)를 행을 짚지 않고 통째로 물었을 때 — 행마다의 과목을 첫 줄 '답'으로."""
    q = str(note.get('질문') or ''); cells = note.get('계산') or []
    if not isinstance(cells, list) or not _WHOLE.search(q) or re.search(r'몇|얼마|합|왜|이유|비고', q): return note
    off = {kg.nodes[n]['name'] for n in sel.get('nodes') or [] if n in kg.nodes and not kg.applies(n)}; out, done = [], False
    dept = str(kg.curriculum.get('학과') or '')
    for c in cells:
        lines = c.get('표의 행마다') if isinstance(c, dict) else None
        words = [w for k in lines or {} for w in re.split(r'[/·,]', k) if w]
        kinds = [k for k in (c.get('이수구분마다') or {})] if lines else []
        if lines and c.get('항목') in off and not any(w in q for w in words + kinds) and not re.search(re.escape(dept[:2]) + r'|컴공|우리|(?<![가-힣])(?:나|저|내|제)(?![가-힣])', q):
            text = ' / '.join('%s: %s' % (k, ', '.join(re.sub(r'\([A-Z]{3}\d{4}\)$', '', n) for n in v.get('과목') or [])) for k, v in lines.items() if isinstance(v, dict))
            c = {'항목': c['항목'], '답': '표에 있는 과목 %s개 — %s (%s 행은 없음)' % (c.get('전체 과목 수'), text, dept), **{k: v for k, v in c.items() if k != '항목'}}; done = True
        out.append(c)
    return dict(note, **{'계산': out}) if done else note


_TABLE_ASK = re.compile(r'교과목|과목|학과\s*때문에|(?:학과|(?<![가-힣])과)(?:별(?:로)?|마다)?|수강\s*(?:제한|불가|금지)|수강이|제한(?:이|된|되는|있는)?|금지된|막(?:히는|힌|혀\s*있는|아\s*놓은)|걸(?:린|리는|려\s*있는)|(?:못|안)\s*듣(?:는|게\s*하는)|교양|(?<=[양목])들|균형|확대|기초|목록|리스트|현황|표|전부|전체|모두|총|다|싹|쭉|이름|만|좀'
                        r'|뭔지|뭐뭐|뭐|무엇|무슨|어떤|거|것|게|몇|개|중|에|인지|있(?:어|나|는지|는|음|냐|니|습니까|을까)|요|알려|보여|말해|정리해|적어(?!도)|줘|주세요|줄래|야|이야|임|이에요|예요|이|가|은|는|을|를|의|[\s?？!.,~ㅋㅎ]')   # [12-27 F567] 표 이름의 말과 '목록을 달라'는 말
_OTHER_DEPT = re.compile(r'(?<![가-힣])(?!컴퓨터)[가-힣]{2,}(?:학과|학부|과)\s*(?:학생|재학생)')


def table_itself(kg, note, sel):
    """[12-27 F567] '학과별로 수강제한 걸린 교양 뭐뭐있음?'에 다섯 과목과 학과를 받고도 '컴공 학생에게는 없다'고만 답함 — 이 학과에 적용되지 않는 표를 통째로 물었는데 항목 이름·범위·주장·풀이에 되풀이된 '해당 없음'이 결론이 됨.
    표 이름의 말과 목록·개수를 달라는 말뿐인 질문이면, 적용되지 않는다는 표시를 '이 표에 없는 학과' 한 칸으로 모으고 풀이를 표를 묻는 말로 둔다. 다른 말(자신·불이익·대신 들을 과목·다른 해)이 있거나 풀이가 다른 학과 학생을 말하거나 학생 기록을 물었으면 그대로.
    항목 이름의 '해당 없음'은 이름으로 항목을 찾는 일이 모두 끝난 뒤 table_named가 뗀다."""
    q, read, cells = str(note.get('질문') or ''), str(note.get('질문 풀이') or ''), note.get('계산') or []; flat = re.sub(r'\s+', '', q); count = '몇' in q
    if (sel or {}).get('route') in ('OUT_OF_SCOPE', 'SERVICE') or sel.get('courses') or sel.get('질문 대상') in ('본인 기록', '둘 다', '다른 사람') or not isinstance(cells, list) or not (count or _WHOLE.search(q)) or not re.search(r'교양|과목|목록|표', q) or _TABLE_ASK.sub('', q) or _OTHER_DEPT.search(read): return note
    off = {kg.nodes[n]['name']: n for n in sel.get('nodes') or [] if n in kg.nodes and not kg.applies(n)}
    cell = next((c for c in cells if isinstance(c, dict) and c.get('항목') in off and isinstance(c.get('표의 행마다'), dict)), None)
    if not cell: return note
    name, lines = cell['항목'], cell['표의 행마다']; short = re.sub(r'\s*\([^()]*해당 없음\)\s*$', '', name); rows = [w for k in lines for w in re.split(r'[/·,]', k) if w]
    others = ' '.join(kg.nodes[n]['name'] for n in sel.get('nodes') or [] if n in kg.nodes and n != off[name])
    title = [w for w in re.findall(r'[가-힣]{2,}', short) if w not in rows and w not in ('학생', '교양', '전공', '과목', '교과목') and w not in others]   # 표 이름의 말(학과, 수강제한) — 함께 고른 다른 항목의 이름에도 있는 말은 이 표를 짚은 것이 아님
    if not any(w in flat or len(w) > 3 and w[-2:] in flat for w in title): return note
    dept = str(kg.curriculum.get('학과') or ''); out = {}
    for k, v in note.items():
        if k == '근거' and isinstance(v, list): v = [{a: ([x for x in b if not re.search(r'해당하지 않음$', str(x))] if a == '원문이 정한 것' and isinstance(b, list) else b) for a, b in it.items() if a != '범위'} if isinstance(it, dict) and it.get('항목') == name else it for it in v]
        if k == '계산': v = [dict({a: (re.sub(r'\s*\(%s 행은 없음\)$' % re.escape(dept), '', b) if a == '답' and isinstance(b, str) else b) for a, b in c.items()}, **{'이 표에 없는 학과': dept}) if c is cell else c for c in v]
        out[k] = v
    if read:
        whole = not count and any('답' in c for c in out['계산'] if isinstance(c, dict) and c.get('항목') == name) and not re.search(r'학점|학기|시간|시수|영역|번호|이유|언제|몇|개수|영문', read)
        out['질문 풀이'] = "'%s' 표의 행(%s)마다 적힌 과목을 묻고 있다." % (short, ', '.join(lines)) if whole else re.sub(re.escape(kg.curriculum['짧은 이름']) + r'\s*학생(?:들)?(?:에게|이|은|의|한테)?\s*(?:(?:적용|해당)(?:되는|하는)\s*)?', '', read)
    return out


def table_named(note):
    """[12-27 F567] table_itself가 고른 표의 항목 이름에서 '(… 해당 없음)'을 뗀다."""
    for c in note.get('계산') or []:
        if not isinstance(c, dict) or '이 표에 없는 학과' not in c: continue
        name = c['항목']; short = re.sub(r'\s*\([^()]*해당 없음\)\s*$', '', name); inner = lambda x: json.dumps(x, ensure_ascii=False)[1:-1]
        if short != name: return json.loads(json.dumps(note, ensure_ascii=False).replace(inner(name), inner(short)))
    return note


def row_meaning(note):
    """[12-25 F281] 학기별 배분표의 '전공 › 심화전공 › 소계' 행은 전공 전체 소계인데(그 풀이가 행 맨 끝에 있음) 심화전공만의 소계로 읽어 두 번 더함(X195_04·X264_01) — 풀이가 있는 행은 풀이를 맨 앞에 둔다."""
    out = []
    for it in note.get('근거') or []:
        rows = it.get('행') if isinstance(it, dict) else None
        if isinstance(rows, list) and any(isinstance(r, dict) and r.get('원문 행 명칭 풀이') for r in rows):
            it = {k: ([{'이 행의 뜻': r['원문 행 명칭 풀이'], **{a: b for a, b in r.items() if a != '원문 행 명칭 풀이'}} if isinstance(r, dict) and r.get('원문 행 명칭 풀이') else r for r in v] if k == '행' else v) for k, v in it.items()}
        out.append(it)
    return dict(note, **{'근거': out}) if out else note


def both_asked(note):
    """[12-25 F282] '컴네는 전선인 거지? 이거 핵심역량은 어디 쪽이야?'처럼 한 번에 둘을 물었는데 풀이가 하나만 담으면 답도 하나만 함(X202_01·X135_01) — 물은 것을 글자 그대로 나눠 적는다."""
    parts = [p.strip() for p in re.split(r'(?<=[?？])', str(note.get('질문') or ''))]; asked = [p for p in parts if (p.endswith(('?', '？')) or re.search(r'(?:줘|주세요|주라|줄래|바랍니다|궁금\S{0,4})[\s.!~]*$', p)) and len(re.sub(r'\s|[?？]', '', p)) >= 6]
    if len(asked) < 2: return note
    at = '질문 풀이' if '질문 풀이' in note else '질문'; out = {}
    for k, v in note.items():
        out[k] = v
        if k == at: out['한 번에 물은 것(모두 답할 것)'] = asked
    return out


ADDED = '말한 학점에 물은 과목을 더 들었을 때'
_THEN = re.compile(r'(?:들으면|들어도|이수하면|이수해도|수강하면|신청하면|마치면|따면|채우면|(?:들을|이수할|수강할)\s*(?:경우|때)|(?:들었|이수했|수강했)을\s*(?:경우|때)|들으려|들을\s*건데|들을\s*예정)')


def added(kg, note, sel):
    """[12-25 F290] '지금 교양이 41학점인데 컴퓨터언어를 처음 더 들으면 졸업학점에 추가로 잡히는 건 얼마죠?'에 첫 문장은 2학점, 뒤에서는 1학점이라고 답함 — 말한 학점에 그 과목을 더한 값과 인정되는 몫을 미리 셈."""
    codes = list(dict.fromkeys(c for c in sel.get('courses') or [] if c in kg.courses))
    if '이수 내역' in note or not 1 <= len(codes) <= 3 or not _THEN.search(str(note.get('질문') or '')): return note
    nodes = [kg.courses[c] for c in codes]; part = {n['attrs'].get('part') for n in nodes}; plus = [n['attrs'].get('credits') for n in nodes]
    if len(part) != 1 or not part <= {'교양', '전공'} or any(x is None for x in plus): return note
    part = part.pop(); calc = [r for r in note.get('계산') or [] if isinstance(r, dict)]; rows = [r for r in note.get('프로그램이 확정한 값') or [] if isinstance(r, dict) and r.get('요건') == part and '학생이 말한 학점' in r]
    said = next((r['입력 교양 학점'] for r in calc if part == '교양' and '입력 교양 학점' in r), None)
    if said is None: said = next((r['학생이 말한 학점'] for r in rows), None)
    if said is None: said = next((r['입력 학점'] for r in calc if r.get('영역') == part and '입력 학점' in r), None)
    if said is None: return note
    now, plus = Decimal(str(said)), sum(Decimal(str(x)) for x in plus); then = now + plus; s = lambda x: format(x.normalize(), 'f') + '학점'
    row = {'계산': ADDED, '과목': ', '.join('%s %s학점' % (n['name'], n['attrs']['credits']) for n in nodes), '지금 %s' % part: s(now), '더 들은 뒤 %s' % part: s(then)}
    cap = kg.by_role('credit_cap') if part == '교양' else None
    if cap:
        top = Decimal(str(kg.nodes[cap]['attrs']['value'])); new = min(then, top) - min(now, top)
        row.update({'교양 인정 상한': s(top), '졸업학점에 새로 들어가는 학점': s(new)})
        if new < plus: row['상한을 넘어 졸업학점에 들어가지 않는 학점(총 취득학점에는 들어감)'] = s(plus - new)
    least = next((r['기준 학점'] for r in rows if r.get('기준 학점') not in (None, '')), None)
    if least is not None: gap = max(Decimal(0), Decimal(str(least)) - then); row['%s 기준 %s학점까지' % (part, least)] = '%s 부족' % s(gap) if gap else '충족'
    return dict(note, **{'계산': [row] + list(note.get('계산') or [])})


_YEAR_ASK = re.compile(r'몇\s*학년|언제\s*(?:들|배우|수강|이수|열|개설|편성)|학년에\s*(?:들|배우|열)')


def no_year(kg, note, sel):
    """[12-25 F290] '공수 몇 학점이고 몇 학년에 들어?'에 '1학년 1학기와 2학기에 모두 개설'이라고 지어냄 — 교양 편성표에는 학년 칸이 없다는 것을 그 과목의 값에 적는다."""
    told = '%s %s' % (note.get('질문') or '', note.get('질문 풀이') or '')
    if not _YEAR_ASK.search(told) or re.search(r'권장|추천', told): return note   # 권장 이수학기는 16쪽 권장 표에 학년까지 있음
    names = {kg.courses[c]['name'] for c in sel.get('courses') or [] if c in kg.courses and kg.courses[c]['attrs'].get('part') == '교양' and not kg.courses[c]['attrs'].get('year')}
    if not names or not isinstance(note.get('근거'), list): return note
    out = [dict(x, 값=dict(x['값'], **{'개설 학년': '교양 편성표에 학년 칸이 없음(학기만 적혀 있음)'})) if isinstance(x, dict) and x.get('종류') == '과목' and x.get('항목') in names and isinstance(x.get('값'), dict) and '개설 학년' not in x['값'] else x for x in note['근거']]
    return dict(note, 근거=out)


SEASON = '계절학기에 열리는 과목'
_SEASON = re.compile(r'여름|하계|겨울|동계|계절\s*(?:학기|수업)|계절에|방학')


def season(kg, note, sel):
    """[12-25 F297] 운동 교양을 묻던 대화에서 '여름방학에 들을수있는 교양도 있나'를 운동 교양으로만 읽어 조회가 0건, 없다고 답함 — 질문이 때와 교양·전공만 말했으면 그 계절학기에 열리는 과목 전체를 편성표에서 준다."""
    q = str(note.get('질문') or ''); got = note.get('그래프 조회') if isinstance(note.get('그래프 조회'), dict) else {}
    named = [k for k, pat in _KINDS if re.search(pat, q)]; bare = re.sub(r'(?:기초|균형|확대)\s*교양|전공\s*(?:필수|선택)', ' ', q); kinds = named + [k for k in ('교양', '전공') if k in bare and not any(k in n for n in named)]   # [F338]
      # [12-25 F316] '계절학기에 전공필수 있어?'에 전공 전체를 주지 않는다
    if re.search(r'말고|빼고|안\s*열|안\s*여|몇\s*학점|한도|최대|수강료|정규|필수\s*교양|교양\s*필수', q): return note
    q = re.sub(r'(?:우리|저희|본|울)\s*(?:학과|과)(?:에서|에는|에|는|의)?(?=\s|$)|(?:컴공과?|컴퓨터\s*공학과?)(?:에서|에는|에|는|의)?(?=\s|$)', ' ', q)   # [12-25 F352] '우리 학과 여름 계절학기에 전공 뭐 열려?'에서 칸이 사라짐
    if re.search(r'학과|(?:다른|타|딴)\s*과|[가-힣](?<!교양)(?<!전공)(?<!전필)(?<!전선)(?<!이)과\s+(?:전공|교양)|온라인|비대면|원격|사이버|영어로|외국어로', q): return note   # [12-25 F345] '계절학기에 다른 학과 전공 들을 수 있어?'에 컴공 편성표의 전공을 댐
    pre = re.search(r'(\S+)\s+(?:(?:전공|기초|균형|확대|필수)\s*)?(?:교양|전공)', q)
    if pre and not re.search(r'(?:는|을|한|에|때|엔|도|만|로|뭐|무슨|어떤|이번|요|학기|방학|계절|하계|동계|여름|겨울|수업|이랑|랑|하고|과|와)$', pre[1]): return note   # '영어 교양'·'쉬운 교양' — 다른 조건이 붙은 질문
    if '이수 내역' in note or not _SEASON.search(q) or not kinds or sel.get('courses') or got.get('결과') or re.search(r'들은|들었|이수한|수강한|점심|사무실|언제|기간|신청', q) or not re.search(r'있|뭐|무엇|어떤|목록|알려|열리|열려|열어|여는|개설|추천|들을\s*수', q): return note
    when = [t for t, w in (('하계', r'여름|하계'), ('동계', r'겨울|동계')) if re.search(w, q)] or ['하계', '동계']; rows = {}
    for t in when:
        for k in kinds:
            names = [c['name'] for c in kg.courses.values() if c['attrs'].get('classification' if k in named else 'part') == k and t in str(c['attrs'].get('term') or '')]
            rows['%s 계절학기에 열리는 %s 과목' % (t, k)] = '%d과목: %s' % (len(names), ', '.join(names)) if names else '편성표에 없음'
    calc = [{'계산': SEASON, '답': ' / '.join('%s — %s' % kv for kv in rows.items()), '셈한 곳': '편성표의 개설 학기 칸 전체(앞 대화의 조건을 빼고 셈)'}]
    out = dict(note, **{'계산': calc + list(note.get('계산') or [])}); told = str(note.get('질문 풀이') or ''); new = re.sub(r'([가-힣A-Za-z]+)\s*관련\s*(?=교양|전공)', lambda m: m[0] if m[1] in q else '', told)
    if new != told: out['질문 풀이'] = new
    return out


EACH = '영역마다 하나씩 들었을 때'
_EACH = re.compile(r'(?:하나|한\s*(?:과목|개)|1\s*(?:과목|개))\s*씩|영역\s*(?:별|마다|당)\S{0,2}\s*(?:딱\s*)?(?:하나|한\s*(?:과목|개)|1\s*(?:과목|개))\s*(?:만|이면|면)')
_AREA_WORD = {'한': 1, '두': 2, '세': 3, '네': 4}


def each_area(kg, note, sel):
    """[12-25 F295] '균교는 영역별로 하나씩만 들으면 끝이야?'에 과목 수 요건만 답하고 학점 요건을 빠뜨림, '(테니스 1학점 …) 나머지 세 영역은 3학점짜리 하나씩 들으면 딱 맞나'에 1 + 9를 12로 답함.
    영역별 과목 수 요건과 같은 영역의 학점 요건을 함께 고른 질문에, 하나씩 들었을 때의 학점을 셈해 준다(기준값은 그래프, 과목 학점은 질문·대화에 나온 균형교양 과목)."""
    q = str(note.get('질문') or '')
    if '이수 내역' in note or not _EACH.search(q) or not re.search(r'끝|되|돼|된|충분|채워|채우|맞|다\s|괜찮|해결|넘', q): return note
    for n in sel.get('nodes') or []:
        a = (kg.nodes.get(n) or {}).get('attrs') or {}
        if (kg.nodes.get(n) or {}).get('kind') != '요건' or a.get('unit') != '과목' or '영역별' not in str(a.get('op')): continue
        homes = list(kg.sources(n, '요건')); need = [r for h in homes for r in kg.targets(h, '요건') if kg.nodes[r]['attrs'].get('unit') == '학점' and kg.nodes[r]['attrs'].get('op') == '이상']; areas = [x for h in homes for x in kg.targets(h, '구성') if kg.nodes[x]['kind'] == '영역']
        if not need or not areas: continue
        name, least, total = kg.name(homes[0]), Decimal(str(kg.nodes[need[0]]['attrs']['value'])), len(areas); s = lambda x: format(Decimal(str(x)).normalize(), 'f') + '학점'
        row = {'계산': EACH, '답': '%s 영역마다 1과목씩만으로 끝이 아니라 %s을 합쳐 %s 이상도 함께 채워야 함' % (name, name, s(least)), '영역 수': total}
        m = re.search(r'(?:(나머지|남은)\s*)?(한|두|세|네|[1-4])\s*(?:개\s*)?영역', q); c = re.search(r'(?<!\d)(\d)\s*학점\s*(?:짜리)?\s*(?:과목|수업)?\s*(?:으로|로|을|를)?\s*(?:하나|한\s*(?:과목|개)|1\s*(?:과목|개))\s*씩', q)
        if len(re.findall(r'\d+\s*학점', q)) > (1 if c else 0): return note   # '하나씩 다 들었는데 합치면 10학점이야' — 학생이 합계를 말한 것은 숫자 비교가 다룸
        if c:
            rest_ = bool(m and m.group(1) or not m and re.search(r'나머지|남은|다른\s*영역', q)); k = _AREA_WORD.get(m.group(2)) or int(m.group(2)) if m else total; each = int(c.group(1)); had = []
            if m and k < total or rest_:
                talk = ' '.join(str(t.get('질문') or '') for t in ((note.get('앞 대화') or {}).get('턴') or [])[-2:]) if isinstance(note.get('앞 대화'), dict) else ''
                told = '%s %s %s' % (talk, q, ' '.join(str(x.get('언급') if isinstance(x, dict) else x) for x in sel.get('mentions') or []))
                had = [x for x in kg.courses.values() if x['attrs'].get('classification') == name and len(x['name']) >= 2 and x['name'] in told]; had = [x for x in had if not any(x['name'] != y['name'] and x['name'] in y['name'] for y in had)]
                done = {x['attrs'].get('area') for x in had}
                if not m: k = total - len(done) if len(done) == len(had) else total   # [12-25 F316] '테니스 들었는데 나머지는 3학점짜리 하나씩' — 말한 과목의 영역 수를 뺀 나머지
                if len(had) != total - k: had = []   # 채운 영역 수와 말한 과목 수가 다르면 셈하지 않음
                if rest_ and not had: return dict(note, **{'계산': [row] + list(note.get('계산') or [])})
            if not m or k == total or had:
                then = sum((Decimal(str(x['attrs']['credits'])) for x in had), Decimal(0)) + k * each; gap = least - then
                row['학점 합'] = '%s%d영역 × %d학점 = %s' % (''.join('%s %s + ' % (x['name'], s(x['attrs']['credits'])) for x in had), k, each, s(then)); row['답'] = '%s — %s' % (row['학점 합'], '기준 %s 이상보다 %s 모자람(영역은 모두 채우지만 학점이 부족)' % (s(least), s(gap)) if gap > 0 else '기준 %s 이상을 채움' % s(least))
        return dict(note, **{'계산': [row] + list(note.get('계산') or [])})
    return note


_DID = r'(?:들었|들은|했|한\s*(?:상태|거|게|것)|채웠|채운|이수했|이수한|수강했|수강한|끝냈|끝낸)'
_LEFT_ONLY = re.compile(r'만(?:은|이)?\s*(?:(?:아직|지금|현재|여태|유일하게)\s*(?:도\s*)?)*(?:(?:안|못)\s*%s|(?:이수|수강)\s*(?:를\s*)?(?:안|못)\s*(?:했|한)|미이수|비었|비어\s*(?:있|서)|모자라|부족|(?:남았|남은\s*(?:상태|거|게|것)|남아\s*(?:있|서)|남음))|(?:\s*(?:딱\s*)?하나(?:만)?|\s*밖에\s*(?:안|않))\s*(?:남았|남은|남음|남아)' % _DID
                        + r'|(?:만\s*)?(?:빼(?:고|곤|면)|뺀|말고|제외(?:하고|하면|한)|이?외에|남(?:기고|겨\s*[두놓]고))(?:는|도)?\s*(?:(?:나머지|다른|그\s*외)(?:는|은|도)?\s*)?(?:(?:거|건|것|영역|데|균형\s*교양|균교|기초\s*교양|기교)\S{0,2}\s*)?(?:(?:이미|벌써)\s*)?(?:다|전부|모두|싹)\s*(?:%s|이수함|들음|채움|함(?![가-힣])|끝났|완료)' % _DID
                        + r'|\s*(?:딱\s*)?(?:(?:하나|한\s*과목|1\s*과목)\s*)?만\s*(?:더\s*)?(?:들으면|채우면|이수하면)\s*(?:이제\s*)?(?:다\s*)?(?:끝(?!이\s*아)|완료|다\s*채)')
_listed = lambda v: v if isinstance(v, list) else json.loads(v) if str(v or '').startswith('[') else []
_AREA_JOIN = re.compile(r'(?:이랑|랑|하고|와|과|및|그리고|[,·/+&])\s*$')


def _left_said(q, pat):
    """이것만 남았다고 학생이 제 일을 말한 문장과 그 자리. 다른 사람 이야기, 가정, 확인을 구하는 말, 그대로 묻는 말은 뺀다(F535의 거름을 영역·과목이 함께 씀)."""
    for sent, end in re.findall(r'([^.!?？\n~]+)([.!?？\n~]*)', q):
        m = next(iter(pat.finditer(sent)), None); after = sent[m.end():] if m else ''
        if not m or _PEOPLE.search(sent) or re.match(r'었', after) or re.search(r'맞(?:죠|지|아|나|는|습)', after) or re.fullmatch(r'\s*(?:거|게|건|것)(?:이?지|이?죠|이?네)요?\s*', after) or re.search(r'만약|만일|혹시|가령|치고', sent) or re.match(r'\S{0,2}(?:으면|다면|더라면|다고?\s*(?:치|가정|하면)|을\s*(?:경우|때))|\s*(?:상태|거|것)?(?:하|일|이)?(?:면|라면)(?![가-힣])|\s*(?:거|게|건|것[은이]?)?\s*아[니닌]', after) or re.search('[?？]', end) and re.fullmatch(r'\S{0,5}(?:\s*(?:거|게|건|것)\S{0,4})?\s*', after): continue
        yield sent, m


# [12-26 F535·F536] 자료 연도 교육과정의 요건이 그대로 걸리는 학생인가 — 편입생(균형교양 영역 규칙에서 빠짐)·전과생처럼 유형을 밝혔거나 적용연도가 다르면 아님
_ordinary = lambda kg, sel: co.basis(kg, sel or {})['kind'] == 'current' and ((sel or {}).get('slots') or {}).get('student_type') in (None, kg.by_role('current_students'))


def _head_left(head):
    """부른 영역 말 앞에 남은 글 — 이어 말한 다른 영역('글쓰기랑')을 걷어 낸다."""
    while True:
        j = _AREA_JOIN.search(head)
        if not j: return head
        head = re.sub(r'\S+\s*$', '', head[:j.start()].rstrip())


_ALSO_LEFT = re.compile(r'\S(?<!하나)(?<!무것)(?<!과목)도\s*(?:아직|안\s*(?:들|했|채)|못\s*(?:들|했|채)|남[았은아]|빠[졌진]|빼먹|들어야|해야)')   # 뒤에서 고쳐 말함: '아 글쓰기도 아직이네요'
_BESIDE = r'(?:\s|,|은|는|이|가|도|에서는?|중에서?는?|중|가운데|영역|과목|쪽|저는?|제가|전|나는?|난|내가|이제|지금|아직|현재|그럼|그러면|아|학점|필수|요건|[1-4]\s*학년|때|에)*'


def areas_to_go(kg, note, sel):
    """[12-26 F535] '균교는 디지털커뮤니케이션만 아직 안 들었어'를 거꾸로 읽어 나머지 세 영역을 들어야 한다고 답함 — 하나하나 채워야 하는 영역 묶음에서 학생이 아직 듣지 않았다고 말한 영역을 그대로 적는다.
    영역 이름과 기준은 그래프에서 읽고, 말한 영역을 하나라도 알아듣지 못하면 적지 않는다. '~만 들었어'(반대), 가정, 확인을 구하는 말, 다른 사람 이야기, 편입생처럼 유형을 밝힌 학생은 다루지 않는다. 성적표가 없는 대화만."""
    flat, groups = (lambda t: re.sub(r'[\s·ㆍ・]|(?<=[가-힣])[와의](?=[가-힣])', '', str(t))), []; names = {}
    if not _LEFT_ONLY.search(str(note.get('질문') or '')) or re.search(r'편입|면제|토익|토플|텝스|(?i:toeic|toefl|teps)|신청|정원|마감|자리|줄\s*알|생각했|착각|듣는\s*중|수강\s*중|듣고\s*있', str(note.get('질문'))) or _courses_in(kg, note.get('질문')) or not _ordinary(kg, sel): return note
    for h, n in kg.nodes.items():
        kids = [x for x in kg.targets(h, '구성') if kg.nodes[x]['kind'] == '영역'] if n['kind'] == '영역' else []; own = [kg.nodes[r]['attrs'] for r in kg.targets(h, '요건')] if kids else []
        each = {k: next((a.get('value') for a in (kg.nodes[r]['attrs'] for r in kg.targets(k, '요건')) if a.get('unit') == '학점' and a.get('op') == '이상'), None) for k in kids}; count = next((a.get('value') for a in own if a.get('unit') == '과목' and '영역별' in str(a.get('op'))), None); least = next((a.get('value') for a in own if a.get('unit') == '학점' and a.get('op') == '이상'), None)
        if len(kids) > 1 and least and (count or all(each.values())): groups.append((n['name'], {k: kg.nodes[k]['name'] for k in kids}, each, count, least)); names.update({k: [kg.nodes[k]['name']] + _listed(kg.nodes[k]['attrs'].get('aliases')) for k in kids})
    for sent, m in _left_said(re.sub(r'(%s)(은|는)(?=[가-힣]{2})' % '|'.join([*_SHORT, *_SHORT.values()]), r'\1\2 ', str(note.get('질문') or '')), _LEFT_ONLY):   # [F589] '균교는과학기술쪽만남음'
        for name, kids, each, count, least in groups:
            nick = [k for k, v in _SHORT.items() if v == name] + [x for x in (name.replace('교양', ''),) if x and sum(x in n['name'] for n in kg.nodes.values() if n['kind'] == '영역') == 1]      # 줄임말(균교)과, 다른 영역 이름에 없는 앞말(균형 — '기초'는 AI융합기초와 겹쳐 받지 않음)
            said = bool(re.search('|'.join([r'\s*'.join(name)] + nick), sent)); head, left = sent[:m.start()], []
            while True:
                head = re.sub(r'\s*(?:쪽|영역|분야)?\s*$', '', head); tail = re.search(r'(?:^|(?<=\s)|(?<=[,·/+&]))\S+$', head); hit = None
                for k, full in kids.items():      # 이름 전체('사회와 문화'·'자연·과학·기술의이해'), 없으면 묶음 이름을 말했을 때만 이름의 한 부분('인문'·'디지털')
                    w = next((head[i:] for i in range(len(head)) if (not i or not re.match('[가-힣A-Za-z]', head[i - 1])) and flat(head[i:]) == flat(full)), None)
                    if w: hit = (k, len(head) - len(w)); break
                if not hit and said and tail and len(flat(tail[0])) >= 2 and re.search(r'(?:^|%s)%s$' % ('|'.join([r'\s*'.join(name)] + nick), _BESIDE), _head_left(head[:tail.start()])):
                    part = [k for k in kids if any(flat(v).startswith(flat(tail[0])) or tail[0] in re.split('[와의·]', v) or len(flat(tail[0])) >= 3 and flat(tail[0]) in flat(v) for v in names[k])] or [k for k in kids if (held := [kg.nodes[c]['name'] for c in kg.sources(k, '속함') if (kg.nodes.get(c) or {}).get('kind') == '과목']) and all(flat(tail[0]) in flat(x) for x in held)]; hit = (part[0], tail.start()) if len(part) == 1 else None
                if not hit: left = []; break
                left.append(hit[0]); head = head[:hit[1]].rstrip(); j = _AREA_JOIN.search(head)
                if not j and not any(flat(head).endswith(flat(v)) for v in kids.values()): break      # '디지털커뮤니케이션 인문예술만'처럼 이어 붙여 적은 것까지
                head = head[:j.start()] if j else head
            left = [k for k in kids if k in left]; rest = [v for k, v in kids.items() if k not in left]
            if not left or not rest or _ALSO_LEFT.search(str(note.get('질문') or '').split(sent, 1)[-1]) or _ALSO_LEFT.search(sent[m.end():]) or any(flat(v) in flat(note.get('질문')) for k in names if k not in left for v in names[k] if len(flat(v)) >= 4): continue
            what = '·'.join(kids[k] for k in left)
            need = '%s %s과목 이상을 더 이수하면 영역 요건을 채움. %s은 합쳐 %s학점 이상이어야 하므로, 이미 이수한 %s과 더해 모자라면 그만큼 더 이수해야 함' % ('이 영역에서' if len(left) == 1 else '이 영역들에서 각각', count, name, least, name) if count else '%s%s을 더 이수하면 %s 영역을 모두 채움' % (', '.join('%s %s학점 이상' % (kids[k], each[k]) for k in left), '(합쳐 %s학점 이상)' % sum(each[k] for k in left) if len(left) > 1 else '', name)
            if not re.search(r'남|아직|미이수|제외|빼|안\s*들|이수하지|나머지', str(note.get('질문 풀이') or '')): note = dict(note, **{'질문 풀이': '%s — 학생은 %s에서 %s 영역만 아직 이수하지 않았고 나머지 영역은 이미 이수했다고 말한다. 그 영역만 더 이수하면 되는지, 더 이수해야 하는 것이 무엇인지 묻는다' % (str(note.get('질문') or '').strip(), name, what)})   # [12-27 F597] 풀이가 거꾸로('그 영역만 이수한 상태') 읽으면 셈을 두고도 그대로 틀림
            return dict(note, **{'계산': [{'계산': '아직 이수하지 않았다고 말한 %s 영역' % name, '답': '%s %d개 영역뿐이고 나머지 %d개 영역(%s)은 이미 이수했다고 말함 — %s' % (what, len(left), len(rest), '·'.join(rest), need)}] + list(note.get('계산') or [])})
    return note


_SPLIT = re.compile(r'따로|각각|나눠|나누|나뉘|별도|별개|구분해|합쳐|합치|합산|합해|묶어')


def split_sum(kg, note, sel):
    """[12-25 F322] '최소전공 24랑 심화 33 따로 나눠서 채워야 돼?'에 둘이 각각 독립된 요건이라 합친 57학점으로는 안 된다고 답함 — 두 요건의 합이 따로 요건으로 정해져 있고(그래프의 '합계')
    어느 과목이 어느 몫인지 원문이 정하지 않았으면, 그 둘을 첫 줄 '답'으로."""
    q = str(note.get('질문') or '')
    if not _SPLIT.search(q) or re.search(r'학기|학년|배분|얼마|몇', q): return note
    picked = [i for i in sel.get('nodes') or [] if i in kg.nodes]; reqs = {i for i in picked if kg.nodes[i]['kind'] == '요건'} | {r for i in picked for r in kg.targets(i, '요건')}
    nums = {int(x) for x in re.findall(r'(?<!\d)\d{1,3}(?!\d)', re.sub(r'(?<!\d)(?:20)?\d\d\s*(?:학번|년)|[1-4]\s*학년|[12]\s*학기|\d\s*학점\s*(?:짜리|과목)|\d+\s*(?:과목|개)', ' ', q))}   # [12-25 F345] '26학번인데 …'의 26을 학점으로 셈
    val = lambda i: (kg.nodes[i]['attrs'] or {}).get('value')
    wholes = sorted({t for i in reqs for t in kg.targets(i, '합계')}, key=lambda w: (-len(nums & {val(w), *(val(p) for p in kg.sources(w, '합계'))}), w))   # [12-25 F338] '최소전공이랑 심화전공 합쳐서 78학점 채우면'에 57학점을 댐 — 말한 수가 맞는 합을 먼저
    for whole in wholes:
        parts = kg.sources(whole, '합계'); value = val(whole); hit = nums & {value, *(val(p) for p in parts)}
        if len(parts) < 2 or value is None or nums and nums - {value, *(val(p) for p in parts)} or not (set(parts) <= reqs or hit) or not all(re.sub(r'전공$', '', kg.nodes[p]['name'].split()[0]) in q for p in parts): continue   # [F323] 두 몫을 모두 말한 질문만
        text = next((c.get('세부') for p in parts for c in kg.claims.get(p) or [] if c.get('해결') == '원문이 정하지 않음' and c.get('관계') == '구성 과목' and all(kg.nodes[x]['name'].split()[0] in str(c.get('세부')) for x in parts)), None)
        if not text: continue
        src = next((x.get('출처') for x in note.get('근거') or [] if isinstance(x, dict) and x.get('항목') == kg.name(whole)), None) or []
        def label(p):   # '최소전공 45(전공필수 21 + 전공선택 24)'
            head = kg.nodes[p]['name'].split()[0]; inner = [(kg.nodes[s]['name'].replace(head, '', 1).split()[0], val(s)) for s in sorted(kg.sources(p, '합계'), key=lambda s: val(s) or 0)]
            return '%s %s%s' % (head, val(p), '(%s)' % ' + '.join('%s %s' % x for x in inner) if len(inner) > 1 and sum(v or 0 for _n, v in inner) == val(p) else '')
        ok = bool(re.search(r'합쳐|합치|합산|합해|묶어', q) and re.search(r'되|돼|된|맞|괜찮|인정', q) and not re.search(r'따로|각각|나눠|별도|별개|안\s*(?:되|돼|맞)', q) and (not nums or value in nums))   # [12-25 F343] '합쳐서 78학점 채우면 되는 거야?'에 두 몫도 각각 채워야 한다고 답함
        outer = max((t for x in (whole, *parts) for t in kg.targets(x, '합계') if (val(t) or 0) > value), key=val, default=None)
        if ok and outer and re.search(r'(?<!최소)(?<!심화)(?<!최소\s)(?<!심화\s)전공(?:\S{0,2}\s*(?:다|전부|모두|전체|끝)|\s*학점)', q):   # [12-25 F352] '합쳐서 57학점이면 전공 다 채운 거 맞아?'에 '맞음' — 57은 전공선택만의 합
            return dict(note, **{'계산': [{'계산': '두 기준을 따로 채워야 하는지', '답': '아님 — %s학점은 %s을 합친 값이고, 전공은 전공필수까지 합쳐 %s학점 이상이어야 함' % (value, ' + '.join(label(p) for p in parts), val(outer)), '기준': [kg.nodes[whole]['name'], kg.nodes[outer]['name']]}] + list(note.get('계산') or [])})
        req = next((s for p in parts for s in kg.sources(p, '합계') if '필수' in kg.nodes[s]['name']), None)
        if ok:   # [12-25 F349] '맞음 — … 이면 됨'을 주어도 '24학점과 33학점을 각각 충족해야 합니다'를 덧붙임
            return dict(note, **{'계산': [{'계산': '두 기준을 따로 채워야 하는지', '답': '맞음 — 둘(%s)을 합친 %s학점 이상이면 둘 다 채운 것%s. %s두 몫을 나누어 각각 맞추는 기준은 없음(%s 원문이 정하지 않음)' % (' + '.join(label(p) for p in sorted(parts, key=lambda p: q.find(re.sub(r'전공$', '', kg.nodes[p]['name'].split()[0])))), value, '(학사담당자 확인)' if any('학사담당자' in str(s) for s in src) else '', '그 안에 전공필수 %s학점이 들어 있어야 하고, ' % val(req) if req else '', text), '기준': [kg.nodes[p]['name'] for p in parts] + [kg.nodes[whole]['name']]}] + list(note.get('계산') or [])})
        row = {'계산': '두 기준을 따로 채워야 하는지', '답': '%s둘(%s)을 합친 %s학점 이상%s%s — %s 원문이 정하지 않아, 과목을 나눠 따로 채웠는지 볼 기준이 없음' % ('맞음 — ' if ok else '따로가 아니라 합쳐서 봄 — ' if re.search(r'따로|각각|나눠|나누|나뉘|별도|별개|구분해', q) else '', ' + '.join(label(p) for p in sorted(parts, key=lambda p: q.find(re.sub(r'전공$', '', kg.nodes[p]['name'].split()[0])))), value, '이면 됨' if ok else '으로 봄', '(학사담당자 확인)' if any('학사담당자' in str(s) for s in src) else '', text), '기준': [kg.nodes[p]['name'] for p in parts] + [kg.nodes[whole]['name']]}
        return dict(note, **{'계산': [row] + list(note.get('계산') or [])})
    return note


def _courses_in(kg, text):
    """글에 이름이 적힌 과목을 나온 차례로."""
    flat, found = re.sub(r'\s+', '', str(text or '')), []
    for c in sorted(kg.courses.values(), key=lambda c: -len(c['name'])):
        n = re.sub(r'\s+', '', c['name'].split('(')[0])
        if len(n) >= 3 and n in flat: found.append((flat.index(n), c)); flat = flat.replace(n, '□' * len(n))
    return [c for _i, c in sorted(found, key=lambda x: x[0])]


_SHIFT = r'미리|일찍|앞당겨|당겨서|땡겨|늦게|나중에|몰아서|미뤄|미루|저학년|고학년'
_OTHER_GRADE = re.compile(_SHIFT + r'|[1-4]\s*학년|(?<![\d.\-])[1-4]\s*-\s*[12](?![\d.\-])')
# [12-27 F568] '3-1에 땡겨서 미리 듣는건 안되나'처럼 안 되는지로 묻거나('안 되나·안 돼요·못 듣나'), '들으면·듣게·신청'으로 묻는 말도 허락을 물은 것이다
_MAY_TAKE = re.compile(r'(?:들어도|들으면|들어\s*(?:둬도|놔도|두면|놓으면|버려도)|듣는\s*(?:거|것|게|건|걸)|듣게|(?:수강|이수|신청)(?:해도|하면|하는\s*(?:거|것|게|건|걸)|하게)?|(?:미뤄|당겨|땡겨|옮겨|앞당겨)도)\s*(?:는|은|이|가|도)?\s*(?:안\s*)?(?:돼|되|된|될|됨|됩|괜찮|상관|가능|문제|무방)'
                       r'|(?:들을|(?:수강|이수|신청)할)\s*수\s*(?:는|은|가|도)?\s*(?:있|없|되|돼)|못\s*(?:듣(?:나|냐|니|는|죠|지|습)|들어(?:요|(?=\s*[?？]))|들(?:을까|나요?)|(?:수강|이수|신청)(?:하|해))')
_NOT_ASK = re.compile(r'(?:포기|취소|철회|정정|변경|휴학|복학|전과|편입|재입학|(?:부|복수|융합|연계)\s*전공|부전|복전|인정|졸업|장학금?|자퇴|면제)\s*(?:을|를)?\s*신청|신청이\s*안\s*(?:돼|되|됨|됩)|대신')   # [12-27 F568] 과목을 듣는 신청이 아닌 말

_THAT_COURSE = re.compile(r'(?<![가-힣])(?:그|이|저|요)(?:거|것|건|게|\s*(?:과목|수업|강의|애|중|둘|셋|넷|\d\s*개))|(?<![가-힣])[걔얘]|^\s*(?:(?:그럼|그러면|근데|혹시|아|음)\s+)?[1-4]\s*학년\s*(?:때|에)?(?:도|는)?\s*(?:들어도|들을\s*수|수강|이수)')


def other_grade(kg, note, sel):
    """[12-25 F323] '(3학년 1학기 전공필수 4과목) 그거 4학년 1학기에 몰아서 들어도 돼?'에 '4학년 1학기 목록에 없다'며 판단할 수 없다고 끝남 — 개설 학기가 맞는지는 편성표로 정해지고, 다른 학년에 듣는 것은 원문이 정하지 않았다."""
    q = str(note.get('질문') or '')
    if not _OTHER_GRADE.search(q) or not _MAY_TAKE.search(q) or re.search(r'몇\s*(?:학점|과목|개)|재수강|다시|계절|실습|안\s*들어도|뭐|뭘|무슨|어떤|목록', q): return note
    cs = _courses_in(kg, q) or _courses_in(kg, note.get('질문 풀이')); several = []
    if not cs and _THAT_COURSE.search(q) and (sel or {}).get('route') not in ('OUT_OF_SCOPE', 'SERVICE'):   # [12-26 F534] '(2학년 편성인데 안 들은 전공선택 7과목) 그거 4학년 때 들어도 돼요?'에 2·3·4학년에 걸친 현장실습만 보고 모두 된다고 답함 — 이름 없이 이어진 과목은 고르기가 이은 과목으로 보고, 여러 학년에 걸쳐 편성된 것은 따로 적는다
        cs = [kg.courses[i] for i in (sel or {}).get('courses') or [] if i in kg.courses]; several = [c for c in cs if re.fullmatch(r'[1-4](?:\.[1-4])+', str(c['attrs'].get('year') or ''))]
        if any(not str(c['attrs'].get('classification') or '').startswith('전공') or c not in several and not re.fullmatch(r'[1-4]', str(c['attrs'].get('year') or '')) for c in cs): return note
    cs = [c for c in cs if str(c['attrs'].get('classification') or '').startswith('전공') and re.fullmatch(r'[1-4]', str(c['attrs'].get('year') or '')) and re.fullmatch(r'[12](?:,[12])?', str(c['attrs'].get('term') or ''))]
    if not 0 < len(cs) <= 8: return note
    end = [x.end() for x in _MAY_TAKE.finditer(q)][-1]; said = [x for x in re.finditer(r'([1-4])\s*학년(?:\s*([12])\s*학기)?|(?<![\d.\-])([1-4])\s*-\s*([12])(?![\d.\-])', q) if x.start() < end and not re.match(r'\s*(?:때|에|때는|에는|땐)?\s*(?:과목|편성|전공|전필|전선|꺼|거|수업|못|안|놓[친쳤치]|빼먹|빠[뜨트]|(?:꼭\s*|원래\s*)?(?:들어야|들었어야|들었던|배우는|배웠|이수해야|수강해야|했어야))', q[x.end():])]   # [12-25 F338] '1학년 때 이산수학 못 들었는데 2학년 때 들어도 돼?'의 들을 학년은 2학년
    m = said[-1] if said else None; year, term = ((m[1] or m[3]), (m[2] or m[4])) if m else (None, None)
    me = re.search(r'([1-4])\s*학년\s*(?:인데|이고|이야|이에요|예요|입니다|이라|이면|생(?:인데|이)|인(?=\s))', q)   # [12-25 F345] '저 2학년인데 3학년 알고리즘 들을 수 있어요?'의 3학년은 과목의 학년이고 들을 학년은 2학년
    if me and (not m or year == me[1] and not term or all(str(c['attrs']['year']) == year for c in cs) and me[1] != year and (not re.match(r'\s*(?:에|때|올라|되면|돼서|되어|가서|가면)', q[m.end():]) or re.match(r'\s*(?:에|때)\s*(?:열리|열려|배우|듣|편성|개설|나오|하|있)\S*(?:는|된|던)\s', q[m.end():]))): m, year, term = me, me[1], None   # [12-25 F352] '저 2학년인데 3학년 1학기에 알고리즘 들을 수 있어요?'는 편성된 때 그대로
    if not m and not re.search(_SHIFT, q) or sel.get('route') in ('OUT_OF_SCOPE', 'SERVICE') or _NOT_ASK.search(q): return note   # [12-27 F568]
    if year and all(str(c['attrs']['year']) == year and (not term or term in str(c['attrs']['term']).split(',')) for c in cs): return note
    if several and (not year or term or any(year not in c['attrs']['year'].split('.') for c in several) or any(str(c['attrs']['year']) == year for c in cs)): return note
    at = {}
    for c in cs: at.setdefault('%s학년 %s학기' % (c['attrs']['year'], '·'.join(str(c['attrs']['term']).split(','))), []).append(c['name'])
    if year and all(str(c['attrs']['year']) == year for c in cs):   # [F338] 학년은 같고 학기만 다름
        off = [c for c in cs if term and term not in str(c['attrs']['term']).split(',')]
        return dict(note, **{'계산': [{'계산': '말한 학기에 열리는지', '답': ', '.join('%s: 편성표의 %s학년 %s학기 과목이라 %s학년 %s학기에는 열리지 않음' % (c['name'], c['attrs']['year'], '·'.join(str(c['attrs']['term']).split(',')), year, term) for c in off)}] + list(note.get('계산') or [])})
    where = ', '.join('%s: %s' % ('·'.join(v), k) if len(at) > 1 else '%s 편성표의 %s' % ('·'.join(v) + ':', k) for k, v in at.items())
    off = [c['name'] for c in cs if term and term not in str(c['attrs']['term']).split(',')]
    fits = '' if not term else '. %s학년 %s학기에도 개설 학기(%s학기)는 맞음' % (year, term, term) if not off else '. %s: 편성표에서 %s학기에 열리지 않아 %s학년 %s학기에는 개설 학기가 맞지 않음' % ('·'.join(off), term, year, term)
    row = {'계산': '편성된 학년이 아닌 때에 듣는 것', '답': '%s 과목%s. 편성된 학년이 아닌 때에 듣는 것을 막는 규정도, 된다고 정한 규정도 원문·학사담당자 답에 없음' % (where, fits)}
    if several: row['답'] = '과목마다 다름 — %s / %s' % (row['답'], ' / '.join('%s: 편성 학년(%s학년)에 %s학년이 들어 있음' % ('·'.join(c['name'] for c in several if c['attrs']['year'] == y), y.replace('.', '·'), year) for y in dict.fromkeys(c['attrs']['year'] for c in several)))
    return dict(note, **{'계산': [row] + list(note.get('계산') or [])})


_PAST_LEAST = re.compile(r'(?:기준|최소|34)\s*(?:학점)?\s*(?:보다|을|를|치)?\s*(?:\S+\s+){0,2}?(?:많|넘|넘치|초과|더\s*(?:들|이수))')
_PAST_MAJOR = re.compile(r'(?:전공|전선|전필)(?!\s*능력)(?:(?!자유|자선|잔여|졸잔|[?!.,]).){0,24}?(?:넘(?:[는은긴친치쳐쳤게겨겼기어었]|으면)|초과|(?:더|많이)\s*(?:들(?!어야)|듣|이수(?!해야)|수강(?!해야))|보다\s*(?:더\s*)?많)|(?:전공|전선|전필)\s*(?:학점)?(?:이|은|에서)?\s*남는(?!\s*(?:시간|학기|자리|때))'
                         r'|(?:넘(?:는|은|긴|친)|초과(?:한|된)?|남는|(?:넘게|넘겨|더|많이)\s*(?:들은|이수한|수강한|채운))\s*(?:\d+\s*학점(?:의|은)?\s*)?(?:전공|전선|전필)')
_TO_REST = re.compile(r'(?:잔여(?:\s*학점)?|졸잔|자유\s*선택(?:\s*(?:학점|과목|교과목))?|자선)\s*(?:(?:으로|로|에)(?:도|는|만)?\s*(?:\S+\s+){0,2}?(?:들어(?!야)|넘어|넘겨|넘길|인정|쳐|치[는나니지]|처리|산입|포함|계산|돌[리려릴]|빠[지져]|가[나냐요는도면네]|가\s*[?？]|가능|갈|간|되|돼|된|될|대체|채|넣|셀|세[나는]|잡|바꿔|바꾸|옮|쓸|써|쓰)'
                      r'|(?:을|를|은|는|이|가|도)?\s*(?:안\s*|못\s*)?(?:대신|대체|채워|채울|채운|채움|채우(?:려|는\s*데|기)|안\s*들어도|없어도|되|돼|된|될|인정|처리|산입|취급)|(?:을|를|은|는)\s*(?:\S+\s+){0,3}?\S+(?:으로|로)(?:도|만)?\s*(?:채|대신|대체))|어디(?:로|에)\s*(?:가|들어|빠|넘어|인정|포함|속)')
_NOT_OWN = re.compile(r'교양|균교|기교|확교|균형|기초|확대|다른|타\s*(?:과|학과|전공|학부)|딴|복수|복전|부전|연계|융합|다전공|주전공|제\s*2|학과|학부|[가-힣]과\s*전공')
_NOT_PAST = re.compile(r'(?:전공|전선|전필|전공\s*필수|전공\s*선택)\s*(?:과목|학점)?\s*(?:말고|이?외에|아닌|아니|빼고|제외)|비\s*전공|최소\s*전공|심화\s*전공|(?<!\d)(?:21|24|33|45)(?!\d)|신청|접수|사이트|홈페이지|메뉴|로그인|어디(?:로|에)\s*(?:들어)?가(?:서|야|면)')
_OTHERS_MAJOR = re.compile(r'(?:다른|타|딴)\s*(?:학?과|학부|전공)|[가-힣]{2,}(?:학과|학부)|[가-힣]과\s*전공|(?:복수|부|연계|융합)\s*전공|비\s*전공|전공(?:\s*과목)?(?:이|가)?\s*아닌|교양')
_OWN_DEPT = re.compile(r'(?:우리|저희|본|자기)\s*(?:학과|과)(?:의)?(?=\s|전공|$)|컴공과?|컴퓨터\s*공학과?')


USUAL = '기준을 넘긴 교양·전공 학점으로 졸업 잔여학점을 채우는 셈은 보통 이렇게 하지만 교육과정 자료에 직접 적혀 있지 않아 학과에 확인 필요'   # [12-28 사용자 결정]


def past_major(kg, note, sel):
    """[12-26 F533] '전공을 90학점 들으면 넘는 12학점은 졸업잔여학점으로 들어가요?'에 중복 계산을 하지 않는다는 답과 자유선택 교과목 목록만 보고 인정되지 않는다고 단정함 — 자기 학과 전공의 기준을 넘긴 몫을 졸업 잔여학점으로 치는지는 그래프에 '원문이 정하지 않음'으로 있다.
    타 학과 전공(인정됨)·교양을 넘긴 몫(past_least)·몇 학점인지 묻는 말은 다루지 않는다. 자료 연도 교육과정의 학생만."""
    q, read = (_OWN_DEPT.sub(' ', re.sub(r'단일\s*전공', ' ', str(note.get(k) or ''))) for k in ('질문', '질문 풀이'))
    if (sel or {}).get('route') in ('OUT_OF_SCOPE', 'SERVICE') or not _TO_REST.search(q) or _NOT_OWN.search(q) or _NOT_PAST.search(q) or _OTHERS_MAJOR.search(read) or re.search(r'몇|얼마|얼만|중복|두\s*번|또\s', q) or co.basis(kg, sel or {})['kind'] != 'current' or ((sel or {}).get('slots') or {}).get('student_type') == kg.by_role('prior_students'): return note
    a, b = _PAST_MAJOR.search(q), _TO_REST.search(q); gap = q[a.end():b.start()] if a and a.end() <= b.start() else ''
    if re.search(r'(?:고|는데|은데|인데|지만|니까?|구)\s', gap) and not re.search(r'(?:그|이)(?:거|것|건|게|걸)|넘|초과|남는|(?:더|많이)\s*(?:들은|이수한)|나머지', gap) and not re.search(r'인정|쳐|치[는나니지]|넘|돌|빠|대체|처리|산입|옮|바꾸|바꿔|어디', b[0]): return note   # '전공 더 들었고 자유선택으로 18학점 채웠어' — 따로 이수한 것을 말함
    if not a and (re.search(r'전공|전선|전필', q) or not re.search(r'넘[는은긴친치]|초과', q) or not re.search(r'전공[^.?!]{0,30}?(?:초과|넘[는은긴겨게])', read) or _NOT_OWN.search(read)): return note   # '(전선은?) 넘은 거는 잔여학점으로 쳐줌?' — 이어 묻는 말은 풀이에 무엇을 넘겼는지 있음
    said = kg.claims.get(requirement_table(kg).get('졸업 잔여학점')) or []; rows = [c for c in said if c.get('관계') == '잔여학점 인정' and '전공' in str(c.get('세부')) and '교양' not in str(c.get('세부'))]
    if len(rows) != 1 or rows[0].get('해결') != '원문이 정하지 않음': return note
    fixed = ['채울 수 있는 구분이 %s이라는 것' % '·'.join(map(str, c['값'])) for c in said if c.get('관계') == '채울 수 있는 구분' and c.get('해결') == '정함' and isinstance(c.get('값'), list)] + ['%s을 중복 계산하지 않는다는 것' % c.get('세부') for c in said if c.get('관계') == '중복 계산' and c.get('값') is False]
    row = {'계산': '기준을 넘겨 이수한 전공 학점이 쓰이는 곳', '답': '들어감 — 전공은 이수한 학점을 모두 졸업학점(총 인정 학점)에 세고, %s은 졸업 잔여학점(%s학점)을 채우는 것으로 셈함. 모자라는 만큼만 자유선택으로 채우면 됨. %s' % (re.sub(r'\s*전공 학점$', ' 전공', str(rows[0]['세부'])), kg.nodes[requirement_table(kg).get('졸업 잔여학점')]['attrs'].get('value'), USUAL)}
    return dict(note, **{'계산': [row] + list(note.get('계산') or [])})


def past_least(kg, note, sel):
    """[12-25 F323] '교양이 기준보다 많으면 그거 잔여학점으로 넘어가?'에 42학점을 넘긴 몫만 답함 — 34학점을 넘겨 42학점까지의 몫은 원문이 정하지 않았다."""
    q = str(note.get('질문') or '')
    if '교양' not in q or not _PAST_LEAST.search(q) or re.search(r'42|상한|최대|한도|균형|기초|확대|교양\s*잔여', q) or not re.search(r'잔여|자유\s*선택|자선', q): return note
    rows = [c for c in kg.claims.get(requirement_table(kg).get('졸업 잔여학점')) or [] if c.get('관계') == '잔여학점 인정' and '교양' in str(c.get('세부'))]
    open_, no = [c for c in rows if c.get('해결') == '원문이 정하지 않음'], [c for c in rows if c.get('해결') != '원문이 정하지 않음' and c.get('값') is False]
    if len(open_) != 1 or len(no) != 1: return note
    row = {'계산': '기준을 넘겨 이수한 교양 학점이 졸업 잔여학점으로 인정되는지', '답': '%s: 졸업 잔여학점으로 셈함(%s) / %s: 졸업 잔여학점으로 인정하지 않음' % (open_[0]['세부'], USUAL, no[0]['세부'])}
    least, cap = (re.findall(r'(\d+)\s*학점', str(open_[0]['세부'])) + [None, None])[:2]   # [F325] 칸을 주어도 42학점을 넘긴 몫만 답해 풀이에서 두 몫을 나누어 물음
    read = '교양을 최소 기준 %s학점보다 많이 이수하면 그 넘긴 학점이 졸업 잔여학점으로 인정되는지, %s학점을 넘겨 %s학점까지의 몫과 %s학점을 넘긴 몫으로 나누어 묻는다' % (least, least, cap, cap) if least and cap else note.get('질문 풀이')
    return dict(note, **{'질문 풀이': read, '계산': [row] + list(note.get('계산') or [])})


def _old_rows(note):
    """이전 학번 학생에게 적용되는 19쪽 경과조치 줄들."""
    return [r for x in note.get('근거') or [] if isinstance(x, dict) and x.get('종류') == '원문 표 대조' and isinstance(x.get('값'), dict) for k, v in x['값'].items() if k.startswith('이 연도 구간의') and isinstance(v, list) for r in v if isinstance(r, dict)]


_MAJOR_PART = r'필수|선택|전필|전선|심화|최소\s*전공|졸업\s*학점'
# [12-27 F575] 질문 글에 묻는 말이 없을 때, 풀이가 전공 학점의 크기나 내 기준이 같은지를 물은 꼴
_ASKS_SUM = re.compile(r'전공(?:\s*(?:총|최소|졸업|이수|필요|요구|전체|기준))*\s*학점(?:\s*(?:요건|기준|수|총합|합계|총량))*(?:은|는|이|가|을|를)?\s*(?:(?:각각|총|모두|최소|합쳐서?)\s*)*(?:몇\s*학점(?:인지|이나|이상인지|이\s*필요한지)?|얼마(?:인지|나\s*되는지|나)?|무엇인지)?(?:을|를|도)?\s*(?:묻|문의|질문|알려|확인(?!할\s*수|하는\s*(?:방법|곳)|해\s*주)|궁금)'
                       r'|전공(?:을|은|는|이|과목을)?\s*(?:(?:총|최소|모두|각각|합쳐서?)\s*)*(?:몇\s*학점|얼마나)[^.,]{0,14}(?:하는지|되는지|필요한지|남았는지|인지)'
                       r'|전공\s*\d+\s*학점을?\s*(?:모두\s*|다\s*)?(?:채워야|이수해야|들어야)\s*하는지|전공(?:\s*(?:최소|이수|총))*\s*학점(?:\s*(?:요건|기준))?이\s*[^.,]{0,14}(?:동일한|같은|다른)지')
_NOT_MAJOR_SUM = r'복수|부전공|타과|한\s*학기|학기\s*(?:당|마다)|학점\s*까지\s*(?:들을\s*수|들어도|인정|신청|수강|가능)|(?:과목|수업)\s*(?:하나|당|마다|한\s*개)'   # [12-25 F352] '한 학기에 전공 몇 학점까지 들을 수 있어?'
_NOT_SUM_ASK = re.compile(_NOT_MAJOR_SUM + r'|필수|선택|전필|전선|인정|초과|까지\s*이수할\s*수|최대|(?:다른|타)\s*(?:학과|전공)|이유|왜|학기\s*까지|학년[^.]{0,8}까지')   # [12-27 F575]


def old_major(kg, note, sel):
    """[12-25 F343] '(19학번) 졸업하려면 전공 몇 학점 들어야 돼?'에 표에 전공 합계 칸이 없다는 것만 보고 근거가 없다고 답함 — 전공필수·전공선택 칸이 있으면 그 둘과 더한 값을 첫 줄로.
    [12-27 F575] '(전공 총 몇 학점?) 나 24학번이긴 함'·'전공은요?'처럼 질문 글에 묻는 말이 없으면, 고르기가 전공 합계 요건을 골랐고 풀이도 전공 학점을 묻는다고 적었는지로 안다."""
    q, gist = str(note.get('질문') or ''), re.sub(r'단일\s*전공', ' ', str(note.get('질문 풀이') or '')); table, nodes = requirement_table(kg), sel.get('nodes') or []
    if re.search(_MAJOR_PART + '|' + _NOT_MAJOR_SUM, q): return note
    asked = '전공' in q and re.search(r'몇|얼마|학점', q) and '교양' not in q
    meant = table.get('전공') in nodes and _ASKS_SUM.search(gist) and not _NOT_SUM_ASK.search(gist) and not (_PEOPLE.search(q) and not re.search(r'\d\s*학번', q))   # [12-27 F575] 남의 학번이 없는 남의 이야기는 뺌
    if not asked and not meant: return note
    ge = table.get('교양') in nodes and '교양' in q + gist      # [12-27 F575] '교양이랑 전공 각각 몇 학점' — 고르기가 교양 요건도 골랐으면, 전공만 첫 값으로 주어 교양을 빠뜨리지 않게 같은 줄에 함께
    for r in _old_rows(note):
        v = r.get('원문 값') or {}
        if r.get('효과') != '소급 학점값' or not {'전공필수', '전공선택'} <= set(v): continue
        read = lambda x: re.match(r'\s*(\d+)', str(x.get('본값') if isinstance(x, dict) else x)); a, b = read(v['전공필수']), read(v['전공선택']); extra = v['전공선택'].get('최소전공인정학점') if isinstance(v['전공선택'], dict) else None   # 2021~2024는 '57(35)'
        if not a or not b: continue
        a, b, g = int(a[1]), int(b[1]), read(v['교양']) if ge and '교양' in v else None; row = {'계산': '이 학생이 채워야 하는 %s전공 학점' % ('교양·' if g else ''), '답': '%s모두 %d학점 — 전공필수 %d학점 + 전공선택 %d학점%s(19쪽 표의 두 칸을 더한 값, 표에 전공 합계 칸은 따로 없음)' % ('교양 %s학점, 전공 ' % g[1] if g else '', a + b, a, b, '(최소전공인정학점 %s)' % extra if extra else ''), '기준': [r.get('항목')]}
        return dict(_no_sum_gap(note), **{'계산': [row] + list(note.get('계산') or [])})
    return note


def _no_sum_gap(note):
    """[12-27 F575] 전공 합계를 셈해 준 턴에서는 19쪽 행의 '표에 없는 값(졸업학점·졸업 잔여학점·전공 합계) — 원문이 정하지 않음'에서 전공 합계를 뺀다 — 이 줄을 보고 21과 57을 대면서도 전공 총 학점은 근거가 없다고 답함."""
    def walk(x):
        if isinstance(x, dict): return {k: [re.sub(r'·\s*전공\s*합계(?=[·)])', '', s) if isinstance(s, str) and '표에 없는 값' in s else s for s in v] if k == '원문이 정하지 않은 것' and isinstance(v, list) else walk(v) for k, v in x.items()}
        return [walk(v) for v in x] if isinstance(x, list) else x
    return dict(note, **{'근거': walk(note['근거'])}) if isinstance(note.get('근거'), list) else note


def waived(kg, note, sel):
    """[12-25 F343] '(19학번) 신입생 때 대학생활의설계 안 들었는데 지금이라도 들어야 돼?'에 '기초교양 및 균형교양 이수 의무 면제'를 받고도 정할 수 없다고 답함 — 물은 과목이 면제된 구분에 드는지는 편성표로 정해진다."""
    told = '%s %s' % (note.get('질문') or '', note.get('질문 풀이') or '')
    if not re.search(r'(?:들어|이수해|수강해|채워)야|안\s*(?:들|이수)|못\s*(?:들|이수)|꼭|필수|의무|반드시|면제', told): return note
    for r in _old_rows(note):
        kinds = [k for k in ('기초교양', '균형교양') if k in str(r.get('항목'))]
        if r.get('효과') != '이수 의무 면제' or not kinds: continue
        named = [x['값'] for x in note.get('근거') or [] if isinstance(x, dict) and x.get('종류') == '과목' and isinstance(x.get('값'), dict) and x['값'].get('구분') in kinds]
        if not 1 <= len(named) <= 3: return note
        year = (note.get('연도 범위') or {}).get('교육과정 적용연도')
        row = {'계산': '물은 과목을 꼭 들어야 하는지', '답': '%s의무 아님 — 이 학생의 교육과정 적용연도%s에는 %s의 이수 의무가 면제됨(19쪽 경과조치). %s' % ('%s: ' % '·'.join(str(v.get('과목명')) for v in named) if len(_courses_in(kg, note.get('질문'))) > len(named) else '', '(%s)' % year if year else '', '·'.join(kinds), ', '.join('%s은(는) 편성표에서 %s' % (v.get('과목명'), v['구분']) for v in named)), '기준': [r.get('항목')]}
        return dict(note, **{'계산': [row] + list(note.get('계산') or [])})
    return note


def _per_term(heard, left):
    """[12-26 F366] '전공 48학점, 교양 28학점 들었는데 4학기 남았어. 한 학기에 몇 학점씩 들어야 졸업해?' — 남은 학점을 학생이 말한 학기 수로 나눈 평균."""
    k, per = heard.get('학기 수'), heard.get('한 학기 학점')
    if per and left > 0:   # '한 학기에 18학점씩 들으면 몇 학기 걸려?'
        v = left / per; whole = int(v.to_integral_value(rounding='ROUND_CEILING')); return '. 한 학기에 %d학점씩 들으면 %d학기가 걸림(%s ÷ %d = %s%s)' % (per, whole, format(left.normalize(), 'f'), per, format(v.quantize(Decimal('0.1')).normalize(), 'f'), '' if v == whole else ', 올림')
    if not k or k < 2 or left <= 0: return ''
    v = left / k; return '. 말한 %d개 학기에 고르게 나누면 한 학기에 평균 %s%s학점' % (k, '' if v == v.quantize(Decimal('0.1')) else '약 ', format(v.quantize(Decimal('0.1')).normalize(), 'f'))


def _per_course(heard, parts):
    """[12-26 F407] '3학점짜리로만 하면 최소 몇 개 더 들어야 함'에 남은 학점을 한데 더해 나눔 — 구분마다 따로 채워야 하므로 구분마다 올림한다. parts: [(구분, 남은 학점)]."""
    one = heard.get('한 과목 학점'); parts = [(k, Decimal(v)) for k, v in parts if Decimal(v) > 0]
    if not one or not parts: return ''
    num = [(k, int((v / one).to_integral_value(rounding='ROUND_CEILING'))) for k, v in parts]
    size = lambda v: format(v.normalize(), 'f')      # [12-26 F503] 어느 학점을 나눈 것인지(듣는 학점까지 뺀 뒤) 적지 않아 '40학점을 나눈 11과목'이라고 풀이함
    return '. 이 %s학점을 한 과목에 %d학점씩 채우면 최소 %d과목%s' % (size(sum(v for _k, v in parts)), one, sum(c for _k, c in num), '(%s — 구분마다 따로 채워야 하므로 구분마다 올림)' % ' + '.join('%s %d과목' % x for x in num) if len(num) > 1 else '(%s ÷ %d%s)' % (format(parts[0][1].normalize(), 'f'), one, '' if parts[0][1] % one == 0 else ', 올림'))


def _parts_in(line):   # '5학점 — 교양 1학점 + 졸업 잔여학점(자유선택) 4학점. …' → [(구분, 학점)]
    return re.findall(r'(교양|전공|졸업 잔여학점\(자유선택\)) ([\d.]+)학점', re.split(r'\.\s', str(line or ''))[0].split(' — ')[-1])


def _else_done(heard, need, cap=None):
    """[12-26 F373] '전선만 12학점 남았어 다른건 다함 그럼 몇학점 더 들으면 졸업이야?'(12)를 말하지 않은 구분은 하나도 이수하지 않은 것으로 세어 85라고 셈함."""
    had = {a: Decimal(v) for a, v in heard['들음'] if v is not None}; full = set(heard['다 채움']); n = lambda v: format(v.normalize(), 'f')
    if not heard.get('나머지 다 함') or not had or None in had or heard['목표'] or any(need.get(a) is None for a in had) or any(_WITHIN.get(a) in had for a in had): return None
    left = {a: max(Decimal(0), need[a] - v) for a, v in had.items() if a not in full}; more = {}
    one = [a for a, v in left.items() if v]
    for a, v in heard['듣는'] + heard['들을']: a = one[0] if a is None and len(one) == 1 else a; more[a] = more.get(a, 0) + Decimal(v)      # '전선만 12학점 남았어. 이번 학기에 9학점 들으면?'
    rest = max(Decimal(0), need['자유선택'] - max(Decimal(0), had.get('전공', Decimal(0)) - need['전공']) - max(Decimal(0), min(had.get('교양', Decimal(0)), cap or Decimal(999)) - need['교양'])) if heard['나머지 다 함'] == '만' and None not in (need.get('자유선택'), need.get('전공'), need.get('교양')) and '자유선택' not in had and '자유선택' not in full else None      # '전공만 18학점 남았어'라고 해도 자유선택은 잊기 쉬움
    free = more.pop(None, 0) if len(one) > 1 else 0      # 남은 구분이 둘 이상인데 어디에 들을지 말하지 않은 학점
    if any(a not in left for a in more) or free and more: return None
    say = lambda d: '%s학점%s' % (n(sum(d.values())), ' — ' + ' + '.join('%s %s학점' % ('졸업 잔여학점(자유선택)' if a == '자유선택' else a, n(v)) for a, v in d.items() if v) if any(d.values()) else '')
    text = say(left); last = {a: max(Decimal(0), v - more.get(a, 0)) for a, v in left.items()}
    if more: text = '지금까지 이수한 것만 세면 %s. 지금 듣거나 앞으로 들을 %s까지 모두 이수하면 %s' % (text, '과 '.join('%s %s학점' % (a, n(v)) for a, v in more.items()), say(last))
    if free: text = '지금까지 이수한 것만 세면 %s. 지금 듣거나 앞으로 들을 %s학점이 모두 그 안에 들어가면 %s학점' % (text, n(free), n(max(Decimal(0), sum(last.values()) - free)))
    return {'계산': '졸업까지 남은 학점', '답': text + _per_term(heard, max(Decimal(0), sum(last.values()) - free)) + ('' if free else _per_course(heard, [(a, v) for a, v in last.items()])) + '. 다른 것은 모두 채웠다고 말한 대로 셈한 값(말한 대로가 아니면 그만큼 늘어남)' + ('. 졸업 잔여학점(자유선택) %s학점을 아직 이수하지 않았다면 그것까지 더해 %s학점' % (n(rest), n(max(Decimal(0), sum(last.values()) - free) + rest)) if rest else '')}


def _area_left(heard, need, summed=False):
    """[12-26 F371] 구분 하나를 물었는데 비교 행만으로는 셈이 끝나지 않을 때 — '전공 60 들었는데 2학기 남았어 전공 한 학기에 몇 학점씩?'(18 ÷ 2), '전필 6 전선 12 남았어 전공 몇 학점 남은 거야?'(6 + 12), '교양 3학점 더 들었어'."""
    had = {a: Decimal(v) for a, v in heard['들음'] if v is not None}; n = lambda v: format(v.normalize(), 'f'); out = []
    if not heard.get('물은 구분') or not (heard.get('학기 수') or heard.get('한 학기 학점') or heard.get('바꿔 셈') or heard.get('한 과목 학점') or heard.get('다 채웠는지') or not summed and len(heard['물은 구분']) == 1 and any(k is None or _WITHIN.get(k) == heard['물은 구분'][0] for k, _v in heard['듣는'] + heard['들을'])): return []      # [12-26 F465] '(전필 9 전선 30 → 전선 3학점짜리 네 개 더 들으면?) 그럼 전공은 얼마 남아?'
    plans = [(k, Decimal(v)) for k, v in heard['듣는'] + heard['들을']]; any_ = sum((v for k, v in plans if k is None), Decimal(0)) if len(heard['물은 구분']) == 1 else Decimal(0)
    if any_ and heard.get('몫 나머지') and {heard['물은 구분'][0], _WITHIN.get(heard['물은 구분'][0])} & set(heard.get('몫 구분') or []): any_ = max(Decimal(0), any_ - Decimal(heard['몫 나머지']))      # [12-26 F478] '이번 학기에 18학점 듣는데 그중 교양은 3이야'의 나머지 15는 교양이 아님
    for a in heard['물은 구분']:
        two = [k for k in ('전공필수', '전공선택') if k in had or k in heard['다 채움']] if a == '전공' and a not in had and a not in heard['다 채움'] else []; got = had.get(a)
        val = {k: had[k] if k in had else need[k] for k in two} if len(two) == 2 else {}
        if val: got = sum(val.values())
        blank = got is None and a == '자유선택' and bool(heard.get('한 과목 학점')) and bool({'교양', '전공', '전공필수', '전공선택'} & set(had)); got = Decimal(0) if blank else got   # '교양 34 전공 78 들었어 3학점짜리 자유선택 몇 과목 더?'
        if got is None or need.get(a) is None or a in heard['다 채움']: continue
        left = max(Decimal(0), need[a] - got); more = sum((Decimal(v) for k, v in heard['듣는'] + heard['들을'] if k == a or _WITHIN.get(k) == a), Decimal(0)); last = max(Decimal(0), left - more)
        then = {k: v + sum((w for p, w in plans if p == k), Decimal(0)) for k, v in val.items()}; apart = any(v > need[k] for k, v in then.items())   # [12-26 F439] 전공선택을 넘긴 학점은 전공필수를 채우지 않음 — '전필 18 전선 45 → 지금 듣는게 전선 15'(전필 3이 남음)
        if apart: left = sum(max(Decimal(0), need[k] - v) for k, v in val.items()); last = max(Decimal(0), sum(max(Decimal(0), need[k] - v) for k, v in then.items()) - sum((w for p, w in plans if p == a), Decimal(0)))
        each = lambda d: ', '.join('%s %s학점은 %s' % (k, n(v), '채움(기준 %s)' % n(need[k]) if v >= need[k] else '%s학점 모자람(기준 %s)' % (n(need[k] - v), n(need[k]))) for k, v in d.items())
        text = '%s학점(%s — 전공필수와 전공선택은 따로 채워야 함)' % (n(left), each(val)) if apart else '%s학점(기준 %s − 이수한 %s%s)' % (n(left), n(need[a]), n(got), ' = %s' % ' + '.join('%s %s' % (k, n(max(Decimal(0), need[k] - (had[k] if k in had else need[k])))) for k in two) if len(two) == 2 else '') if left else '없음(기준 %s학점을 채움)' % n(need[a])
        if apart and more and last: text = '지금 듣거나 앞으로 들을 %s학점까지 모두 이수하면 그래도 %s학점 모자람(%s). 지금까지 이수한 것만 세면 %s' % (n(more), n(last), each(then), text)
        elif more and heard.get('다 채웠는지') and left: text = '지금 듣거나 앞으로 들을 %s학점까지 모두 이수하면 %s. 지금까지 이수한 것만 세면 %s' % (n(more), '학점 합계는 채워짐(%s + %s = %s학점, 기준 %s학점)' % (n(got), n(more), n(got + more), n(need[a])) if not last else '그래도 %s학점 모자람(%s + %s = %s학점, 기준 %s학점)' % (n(last), n(got), n(more), n(got + more), n(need[a])), text)      # [12-26 F428] '전공은 그럼 이제 신경 안 써도 되는 거지?'에 지금 값(9학점 부족)만 답함
        elif more: text += '. 지금 듣거나 앞으로 들을 %s학점까지 이수하면 %s학점' % (n(more), n(last))
        if any_ and last and heard.get('다 채웠는지') and not more:      # [12-26 F464]
            last = max(Decimal(0), last - any_); text = '지금 듣거나 앞으로 들을 %s학점이 모두 %s 과목이고 그것까지 모두 이수하면 %s. 지금까지 이수한 것만 세면 아직 %s' % (n(any_), a, '학점 합계는 채워짐(%s + %s = %s학점, 기준 %s학점)' % (n(got), n(any_), n(got + any_), n(need[a])) if not last else '그래도 %s학점 모자람(%s + %s = %s학점, 기준 %s학점)' % (n(last), n(got), n(any_), n(got + any_), n(need[a])), text)
        elif any_ and last: last = max(Decimal(0), last - any_); text += '. 지금 듣거나 앞으로 들을 %s학점(모두 %s이면)까지 이수하면 %s학점' % (n(any_), a, n(last))   # [12-26 F434] '전공 50 들었고 이번에 15 듣고 있어 전공 몇 남아?'
        sep = [(k, max(Decimal(0), need[k] - v)) for k, v in then.items()] if val and not any(p == a for p, _w in plans) and not any_ else [(a, last)]
        tail = {'전공': '전공필수 %s학점(정해진 9과목을 모두 이수)과 전공선택 %s학점' % (n(need['전공필수']), n(need['전공선택'])) if need.get('전공필수') and need.get('전공선택') else '', '교양': '기초교양과 균형교양(영역별 과목 포함)'}.get(a, '') if heard.get('다 채웠는지') and not {k for k in had if _WITHIN.get(k) == a} else ''
        out.append({'계산': '%s에서 남은 학점' % a, '답': text + _per_term(heard, last) + _per_course(heard, sep) + ('. 학점 합계만 본 값이라, %s을 각각 채웠는지는 말한 학점만으로 알 수 없음' % tail if tail else '') + ('. 자유선택을 이수한 것이 있으면 그만큼 줄어듦' if blank else '')})
    return out


_READS_LEFT = re.compile(r'졸업(?:까지|하려면|에|하기\s*(?:위해|까지)\S{0,2})\s*(?:(?:남은|남는|부족한|모자란|필요한|더|추가로?|총|앞으로|몇\s*학점\S{0,2}|얼마나?|(?:이수|들어)\S{0,3}\s*(?:할|하는))\s*){1,4}(?:학점|필요|남|부족|모자|들어야|이수해야)')


def _whole_asked(note, heard):
    """[12-26 F370] '(전필 15 전선 40 들었어요 전공 얼마나 남은거죠) 교양은 34 다 들음' — 묻는 말이 없어도 질문 풀이가 '졸업까지 남은 학점'이면 작성 모델은 그 합을 답한다(41인데 75라고 셈함). 총학점이나 교양·전공을 모두 말했을 때만."""
    k = {a for a, _v in heard['들음']} | set(heard['다 채움'])
    return (None in k or '교양' in k and ('전공' in k or {'전공필수', '전공선택'} <= k)) and bool(_READS_LEFT.search(str(note.get('질문 풀이') or '')))


def _split_major(kg, note, heard, need):
    """[12-26 F370] '전필 21 다 들었고 전선 30 들었어요 최소전공은 채운 건가요?'에 채워지지 않았다고, '심화전공은요?'에 33학점에서 3학점 부족이라고 답함 — 전공선택을 최소전공 몫과 심화전공 몫으로 나눈 값이 없었다."""
    from .said_credits import _SPLIT
    q = str(note.get('질문') or ''); low, deep, must, whole = (need.get(k) for k in ('최소전공', '심화전공', '전공필수', '전공선택')); had = {a: Decimal(v) for a, v in heard['들음'] if v is not None}
    if not _SPLIT.search(q) or None in (low, deep, must, whole) or low - must + deep != whole or re.search(r'차이|뜻|뭐(?:야|예|에|죠|지)|무엇|뭔|왜|합쳐|합하|더하', q) or heard['듣는'] or heard['들을'] or heard['목표'] or {'최소전공', '심화전공'} & (set(had) | set(heard['다 채움'])): return None
    p, e = (need[k] if k in heard['다 채움'] or '전공' in heard['다 채움'] else had.get(k) for k in ('전공필수', '전공선택')); part = low - must; n = lambda v: format(v.normalize(), 'f'); out = []
    if e is None: return None
    if p is not None:
        a, b = max(Decimal(0), must - p), max(Decimal(0), part - e)
        out.append('최소전공 %s학점(전공필수 %s + 전공선택 %s)은 %s' % (n(low), n(must), n(part), '채움(전공필수 %s, 전공선택 %s 가운데 %s)' % (n(p), n(e), n(part)) if not a and not b else '%s학점 부족(%s)' % (n(a + b), ' + '.join('%s %s' % (k, n(v)) for k, v in (('전공필수', a), ('전공선택', b)) if v))))
    got = max(Decimal(0), e - part); out.append('심화전공(전공선택 %s학점)은 %s' % (n(deep), '채움' if got >= deep else '%s학점 부족(최소전공 몫 %s학점을 뺀 나머지 전공선택 %s학점이 들어감)' % (n(deep - got), n(part), n(got)) if got else '%s학점 부족(전공선택 %s학점이 모두 최소전공 몫에 들어감)' % (n(deep), n(e))))
    return {'계산': '최소전공과 심화전공으로 나눠 보면', '답': '. '.join(out) + '. 전공선택을 최소전공 몫부터 채운다고 본 셈이고, 어느 과목이 어느 몫인지는 원문이 정하지 않음'}


_IF_DONE = re.compile(r'(?:통과|패스|이수하|이수한다|따|듣고\s*나|들으|끝나|끝내|마치|채우)\S{0,2}면|(?:들은|이수한|끝난|마친|통과한)\s*(?:후|뒤|다음)|(?:예정|계획|들을|들으려|신청|수강|듣고\s*있|듣는\s*중)[^.!?]*[.,!~\s]+(?:그러면|그럼|그렇게\s*(?:되|하)면)|가능|할\s*수\s*있')
_ASKING = re.compile(r'[?？]|몇|얼마|얼만|뭐|뭘|뭔|무엇|어떤|무슨|언제|어디|어떻|왜|알려|말해|계산|정리|보여|되나|되냐|되지|되는|돼|될|가능|괜찮|맞[아지나는]|나요|까요?(?![가-힣])|는지|남[았은아는]|부족|모자|충분|끝[나났]')


def told_only(kg, note, sel):
    """[12-26 F501] 학점을 말하기만 한 턴('이번에 18학점 듣고 있어')을 고르기가 학생이 말하지 않은 요건을 묻는 말로 지어냄('졸업 잔여학점 18학점 요건을 충족하는지') — 지금까지 말한 학점을 기준과 견주는 말로 적는다."""
    from . import said_credits as SD
    heard, q, read = (sel or {}).get('said_credits') or {}, str(note.get('질문') or '').strip(), str(note.get('질문 풀이') or '')
    if not read or not heard.get('이어받음') or any(heard.get(k) for k in ('물음', '물은 구분', '다 채웠는지', '목표', '나머지 다 함')) or _ASKING.search(q) or SD.FIXING.match(q): return note
    said = {'졸업 잔여학점' if a == '자유선택' else a for k in ('들음', '듣는', '들을') for a, _v in heard.get(k) or [] if a} | set(heard.get('다 채움') or []); kin = said | {_WITHIN.get(a) for a in said} | {a for a, b in _WITHIN.items() if b in said} | {'졸업학점'}
    if not heard.get('이어 말함') and not {name for name, _i in said_requirements(kg, read)} - kin: return note
    def listed(xs, rest=''):   # [['전공', '12'], [None, '6']] → '18학점(그중 전공 12학점)'
        named = ['%s %s학점' % (a, v) for a, v in xs if a]; bare = sum((Decimal(v) for a, v in xs if a is None), Decimal(0)); whole = sum((Decimal(v) for _a, v in xs), Decimal(0)); n = format(whole.normalize(), 'f')
        return ', '.join(named) if not bare else '%s학점%s' % (rest + n, '(그중 %s)' % ', '.join(named) if named else '')
    had, now, plan = (heard.get(k) or [] for k in ('들음', '듣는', '들을')); told = [x for x in ('이수한 학점 %s' % listed(had, '모두 ') if had else '', '다 채웠다는 %s' % '·'.join(heard['다 채움']) if heard.get('다 채움') else '', '지금 듣는 학점 %s' % listed(now) if now else '', '앞으로 들을 학점 %s' % listed(plan) if plan else '') if x]
    k = {a for a, _v in had} | set(heard.get('다 채움') or []); covers = None in k or '교양' in k and ('전공' in k or {'전공필수', '전공선택'} <= k); more = '지금 듣는' if now else '앞으로 들을'
    if not told or not had and not heard.get('다 채움'): return note
    ask = '이 학점으로 졸업까지 남은 학점이 몇 학점인지%s 묻는 것으로 본다' % ('와, %s 학점까지 모두 이수하면 몇 학점이 남는지' % more if now or plan else '') if covers else '이 학점으로 그 구분의 기준까지 몇 학점이 모자란지 묻는 것으로 본다'
    return dict(note, **{'질문 풀이': '%s — 학생이 지금까지 말한 것은 %s이다. %s' % (q, ', '.join(told), ask)})


def said_left(kg, note, sel):
    """[12-26 F376] '(전공 60 …) 교양은 20학점 들었어 졸업까지는?' — 줄여 물은 말을 고르기가 '교양으로 몇 학점이 남았는지'로 풀면 칸(50)이 있어도 교양만 답함."""
    note = told_only(kg, note, sel); moved = ((sel or {}).get('said_credits') or {}).get('타과로 뺌')
    if moved: note = dict(note, **{'프로그램이 확정한 값': [dict(r, **{'학생이 말한 학점의 뜻': '말한 전공 %s학점에서 타 학과 전공 %s학점을 뺀 값(타 학과 전공은 전공이 아니라 졸업 잔여학점의 자유선택으로 셈)' % tuple(moved)}) if isinstance(r, dict) and r.get('요건') == '전공' and r.get('학생이 말한 학점') else r for r in note.get('프로그램이 확정한 값') or []]})      # [rev27 A17]
    out = _said_left(kg, note, sel); first = (out.get('계산') or [{}])[0] if out is not note else {}
    if first: out = _known_words(out)
    total = re.match(r'(\d+)학점', str(first.get('답'))) if isinstance(first, dict) and first.get('계산') == '졸업까지 남은 학점' else None; whole_ = [r for r in out.get('프로그램이 확정한 값') or [] if isinstance(r, dict) and r.get('요건') == '졸업학점' and r.get('부족 학점') not in (None, '0')]
    if total and whole_ and whole_[0]['부족 학점'] != total[1]: out = dict(out, **{'프로그램이 확정한 값': [dict(r, **{'이 값의 뜻': '학점 합계만 본 부족. 구분마다의 기준까지 모두 채우려면 %s학점이 남음(계산의 "졸업까지 남은 학점")' % total[1]}) if r is whole_[0] else r for r in out['프로그램이 확정한 값']]})      # [12-26 F466] '총 98 … 전공 50 교양 36 → 졸업까지 뭐가 얼마나 남았어?'에 32와 34의 관계를 몰라 '학사담당자에게 확인'이라고 답함
    held = (sel or {}).get('said_credits') or {}; how_ = ' 듣거나 앞으로 들을' if held.get('듣는') and held.get('들을') else ' 듣는' if held.get('듣는') else ''
    if isinstance(first, dict) and first.get('계산') == '졸업까지 남은 학점' and '까지 모두 이수하면' in str(first.get('답')) and held.get('물음') and (re.search(r'몇|얼마|얼만|남[았은아는]|모자|부족|까지\S{0,2}\s*[?？!.~]*\s*$', str(note.get('질문') or '')) or not _ASKING.search(str(note.get('질문') or ''))) and not held.get('한 과목 학점') and not held.get('한 학기 학점') and not _IF_DONE.search(str(note.get('질문') or '')) and not re.search(r'(?:뭐|뭘|무엇|무슨|어디|어떤)\S{0,3}\s*(?:\S{1,4}\s+)?(?:얼마|얼만|몇)', str(note.get('질문') or '')):      # [12-26 F502] 풀이가 듣는 학점을 빠뜨리면 칸에 두 값이 있어도 하나만 답함
        return dict(out, **{'질문 풀이': '%s — 지금까지 말한 학점으로 졸업까지 몇 학점이 남았는지 묻는다. 지금까지 이수한 것만 셌을 때 남은 학점과, %s 학점까지 모두 이수하면 남는 학점을 함께 답한다' % (str(note.get('질문') or '').strip(), '지금' + how_ if how_ else '앞으로 들을')})
    if isinstance(first, dict) and first.get('계산') == '졸업까지 남은 학점' and re.search(r'졸업\s*까지(?:는|은)?\s*(?:요)?[\s?？!.~]*$', str(note.get('질문') or '')): return dict(out, **{'질문 풀이': '지금까지 말한 학점으로 졸업까지 남은 학점이 모두 몇 학점인지 묻는다'})
    q, heard, name = str(note.get('질문') or '').strip(), (sel or {}).get('said_credits') or {}, str(first.get('계산') or '') if isinstance(first, dict) else ''
    if total and '자유선택으로 셈' in str(first.get('답')):      # [12-26 F466 보탬] 총학점에서 셈한 자유선택이 있으면 졸업 잔여학점은 '말하지 않아 확인하지 못한 것'이 아니다
        out = dict(out, **{'프로그램이 확정한 값': [dict(r, **{'이름': [x for x in r['이름'] if not str(x).startswith('졸업 잔여학점')]}) if isinstance(r, dict) and isinstance(r.get('이름'), list) and '확인하지 못한 졸업요건' in str(r.get('확정한 것')) else r for r in out.get('프로그램이 확정한 값') or []]})
    if total and re.search(r'(?:뭐|뭘|무엇|무슨|어디|어떤)\S{0,3}\s*(?:\S{1,4}\s+)?(?:얼마|얼만|몇)', q): return dict(out, **{'질문 풀이': '%s — 말한 학점으로 졸업까지 구분마다(전공·교양·졸업 잔여학점) 몇 학점이 남았고 모두 합쳐 몇 학점인지 묻는다' % q})
    if name == '졸업까지 남은 학점' and heard.get('한 과목 학점') and ' + ' in str(first.get('답')).split('최소 ')[-1] and not re.search(r'교양|균교|기교|확교|전공|전필|전선|자유\s*선택|잔여', _MET_CLAUSE.sub(' ', q)): return dict(out, **{'질문 풀이': '%s — 남은 학점을 모두 %d학점짜리 과목으로만 채우면 졸업까지 최소 몇 과목인지 묻는다(남은 구분을 모두 합쳐)' % (q, heard['한 과목 학점'])})      # [12-26 F427] 바로 앞 답이 교양 이야기로 끝나면 풀이가 '교양 부족분만'으로 좁아짐
    if name.endswith('에서 남은 학점') and heard.get('다 채웠는지') and '까지 모두 이수하면' in str(first.get('답')): out = _then_row(out, heard, name[:-len('에서 남은 학점')])
    if name.endswith('에서 남은 학점') and heard.get('다 채웠는지') and '까지 모두 이수하면' in str(first.get('답')): return dict(out, **{'질문 풀이': '%s — 이수한 학점에 지금 듣거나 앞으로 들을 학점까지 더한 결과로 %s 더 들을 것이 없는지 묻는다(지금까지 이수한 학점만으로 답하지 않음)' % (q, re.sub(r'에서 남은 학점$', '은' if name.startswith('전공') else '는' if (ord(name.replace('에서 남은 학점', '')[-1]) - 44032) % 28 == 0 else '은', name))})      # [F428]
    from . import said_credits as SD
    plan = heard.get('듣는') or heard.get('들을') or []; had = {a: v for a, v in heard.get('들음') or [] if a}
    if heard.get('이어받음') and len(plan) == 1 and plan[0][0] in had and not heard.get('물음') and not heard.get('물은 구분') and '?' not in q and SD.FIXING.match(q):      # [12-26 F467] '(전공 60 → 지금 듣는게 전공 9야) 아 아니다 전공 12네'를 이수한 전공이 12라는 말로 읽음
        a, v = plan[0]; return dict(out, **{'질문 풀이': '%s — 앞에서 말한 %s %s 학점을 %s학점으로 고쳐 말함(이수한 학점이 아님). 이수한 %s학점에 그 %s학점을 더하면 몇 학점이고 기준까지 몇 학점이 모자란지 답한다' % (q, '지금 듣는' if heard.get('듣는') else '앞으로 들을', a, v, had[a], v)})
    return out


def _then_row(note, heard, a):
    """[12-26 F464 보탬] '(전공 66 들었고 이번에 12 듣는 중) 이제 전공은 끝난 거지?' — 무엇인지 말하지 않은 듣는 학점은 '더 들은 뒤' 비교 행이 없어, 확정 값에 '부족 12'만 남아 그것을 답함."""
    rows = note.get('프로그램이 확정한 값') or []; base = next((r for r in rows if isinstance(r, dict) and r.get('요건') == a and r.get('학생이 말한 학점')), None); more = sum((Decimal(v) for k, v in [*(heard.get('듣는') or []), *(heard.get('들을') or [])] if k is None), Decimal(0))
    if not base or not more or any(isinstance(r, dict) and r.get('더한 뒤 학점') for r in rows): return note
    n = lambda v: format(v.normalize(), 'f'); got = Decimal(str(base['학생이 말한 학점'])); then = got + more; left = max(Decimal(0), Decimal(str(base['기준 학점'])) - then)
    row = {'확정한 것': '더 들은 뒤의 학점과 원문 기준 비교', '요건': a, '지금 학점': n(got), '더 들을 학점': n(more), '더한 뒤 학점': n(then), **{k: base[k] for k in ('기준 학점', '기준 조건', '기준 교육과정') if k in base}, '결과': '부족' if left else '충족', '부족 학점': n(left), '전제': '지금 듣거나 앞으로 들을 %s학점이 모두 %s 과목이고 모두 이수할 때' % (n(more), a), **({'출처': base['출처']} if base.get('출처') else {})}
    return dict(note, **{'프로그램이 확정한 값': [row, *rows]})


_MET_CLAUSE = re.compile(r'(?:교양|균교|기교|확교|전공|전필|전선|자유\s*선택|자선|잔여)\S{0,4}\s*(?:(?:다|모두|전부|이미|싹)\s*)+(?:했|들었|채웠|끝냈|이수했|됐|해서|채워서|들어서|채우고|하고|듣고)\S{0,4}')      # '자유선택은 다 했고 …'의 구분은 물은 것이 아님
_SHORT_WORD = re.compile(r'(?:전필|전선|기교|균교|확교|교잔|자선|졸잔)(?:과목|학점)?')


def _known_words(note):
    """[12-26 F468] 말한 학점으로 셈한 답에 '자료에서 찾지 못한 이름: 전필'이 함께 가면 '자료에 없다'고 답하기 쉽다 — 이수구분의 줄임말은 뺀다."""
    lost = note.get('자료에서 찾지 못한 이름')
    if not isinstance(lost, list): return note
    keep = [x for x in lost if not _SHORT_WORD.fullmatch(re.sub(r'\s', '', str(x)))]
    return note if len(keep) == len(lost) else {k: (keep if k == '자료에서 찾지 못한 이름' else v) for k, v in note.items() if k != '자료에서 찾지 못한 이름' or keep}


def _said_left(kg, note, sel):
    """[12-25 F343] '교양 30학점, 전공 60학점 들었어요. 졸업까지 몇 학점 남은 거야?'에 구분마다 모자란 학점만 말하고 물은 합계(130 − 90)는 말하지 않음.
    [F352] 졸업까지의 합을 물었을 때만('전공 몇 학점 남았어?'는 그 구분을 물은 말). 말하지 않은 구분은 하나도 이수하지 않은 것으로 세고 그렇다고 밝힌다. 남은 학점은 구분마다 모자란 몫의 합이다 — 기준을 넘긴 학점이 졸업 잔여학점에 들어가는지는 원문이 정하지 않았다.
    [12-26 F361] 말한 학점은 said_credits가 읽은 것만 쓴다(끝까지 읽지 못한 말이 있으면 셈하지 않음)."""
    heard = (sel or {}).get('said_credits'); rows = [r for r in note.get('프로그램이 확정한 값') or [] if isinstance(r, dict) and r.get('학생이 말한 학점')]
    if not heard or co.basis(kg, sel)['kind'] != 'current' or any('2026' not in str(r.get('기준 교육과정')) or r.get('결과') not in ('부족', '충족') for r in rows) or len({r.get('요건') for r in rows}) < len(rows): return note
    from .student_conditions import need_of
    need = need_of(kg); cell = _split_major(kg, note, heard, need)
    if cell: return dict(note, **{'계산': [cell] + list(note.get('계산') or [])})
    cells = _area_left(heard, need, bool(sel.get('말한 과목의 학점 합')))
    if cells: return dict(note, **{'계산': cells + list(note.get('계산') or [])})
    if not heard['물음'] and not _whole_asked(note, heard): return note
    cell = _else_done(heard, need, kg.nodes[kg.by_role('credit_cap')]['attrs'].get('value') if kg.by_role('credit_cap') else None)
    if cell: return dict(note, **{'계산': [cell] + list(note.get('계산') or [])})
    std, ge, major, free = (need.get(k) for k in (None, '교양', '전공', '자유선택')); cap = kg.nodes[kg.by_role('credit_cap')]['attrs'].get('value') if kg.by_role('credit_cap') else None
    if None in (std, ge, major, free): return note
    n = lambda v: format(v.normalize(), 'f') if isinstance(v, Decimal) else str(v); num = lambda v: None if v is None else Decimal(v)
    had = {a: num(v) for a, v in heard['들음']}; full = set(heard['다 채움']); goal = {a: num(v) for a, v in heard['목표']}; first, later = ([(a, num(v)) for a, v in heard[k]] for k in ('듣는', '들을')); plans = first + later
    how = '' if not plans else '지금 듣는' if not later else '앞으로 들을' if not first else '지금 듣거나 앞으로 들을'
    rest_of = None; inner = {a: v for a, v in had.items() if a}; big = inner.get('전공', sum(inner[k] for k in ('전공필수', '전공선택')) if {'전공필수', '전공선택'} <= set(inner) else None)
    if None in had and '교양' in inner and big is not None and not full and all(a for a, _v in plans):   # [12-26 F370] '총 95학점 들었는데 그중 교양이 40, 전공이 45예요' — 나머지 10학점은 자유선택
        rest_of = had[None] - inner['교양'] - big
        if rest_of < 0 or inner.get('자유선택', rest_of) != rest_of: return note
        had = {**inner, '자유선택': rest_of}
    if None in had:   # '총 95학점 들었고 이번 학기에 18학점 듣고 있는데 졸업까지 몇 학점 남아요?'
        if full or goal: return note
        if not plans:   # 합계만 말했으면 비교 행으로 충분 — 학기마다 몇 학점인지 물었을 때만 나눠 준다
            left = max(Decimal(0), std - had[None]); each = _per_term(heard, left) + _per_course(heard, [('졸업학점', left)])
            return dict(note, **{'계산': [{'계산': '졸업까지 남은 학점', '답': '%s학점(%s − %s)%s. 학점 합계만 본 값이고 교양·전공·졸업 잔여학점의 기준은 구분마다 따로 채워야 함' % (n(left), n(std), n(had[None]), each)}] + list(note.get('계산') or [])}) if each or heard.get('바꿔 셈') else note
        more = sum(v for _a, v in plans); each = ' '.join(['%s %s학점%s' % (w, n(sum(v for _a, v in xs)), '과' if xs is first and later else '') for w, xs in (('지금 듣는', first), ('앞으로 들을', later)) if xs]) + ('(모두 %s학점)' % n(more) if first and later else ''); gap = lambda v: '%s학점(%s − %s)' % (n(std - v), std, n(v)) if v < std else '없음(말한 학점을 모두 더하면 %s학점으로 졸업학점 %s학점 이상)' % (n(v), std)
        return dict(note, **{'계산': [{'계산': '졸업까지 남은 학점', '답': '지금까지 이수한 것만 세면 %s. %s까지 모두 이수하면 %s. 학점 합계만 본 값이고 교양·전공·졸업 잔여학점의 기준은 구분마다 따로 채워야 함' % (gap(had[None]), each, gap(had[None] + more))}] + list(note.get('계산') or [])})
    names, home = {'교양', '전공', '자유선택'}, lambda a: _WITHIN.get(a, a); unsaid = []
    parts = {a for a in set(had) | full if a in ('전공필수', '전공선택')} if '전공' not in had and '전공' not in full else set()
    if {a for a in set(had) | full if home(a) not in names or a in _WITHIN and home(a) not in had and home(a) not in full and a not in parts} or any(a is not None and home(a) not in names for a, _v in plans) or any(a not in names and a not in ('전공필수', '전공선택') for a in goal): return note   # 기초교양만 말하는 등 세 구분으로 모을 수 없는 말
    said = {a: v for a, v in had.items() if a in names}
    split = {a: had[a] if a in had else need[a] if a in full else Decimal(0) for a in ('전공필수', '전공선택')} if parts else None; skip = set(heard.get('뺄 구분') or [])
    if parts: said['전공'] = sum(had[a] if a in had else need[a] for a in parts); unsaid = [a for a in ('전공필수', '전공선택') if a not in parts]
    said.update({a: need[a] for a in full if a in names})
    if not {'교양', '전공'} & set(said) or skip - names: return note
    unsaid = [k for k in ('교양', '전공', '자유선택') if k not in said] + unsaid; unsaid.sort(key=('교양', '전공', '전공필수', '전공선택', '자유선택').index); now = {}
    for a, v in plans: k = home(a) if a else None; now[k] = now.get(k, 0) + v
    if None in now and goal: return note
    used = [0]
    def lacks(said, split, loose=0):   # [12-26 F439] 구분마다 모자란 학점 — 전공필수·전공선택을 따로 말했으면 따로 센다(넘긴 전공선택이 전공필수를 채우지 않음)
        ge_, two = min(said.get('교양', 0), cap) if cap else said.get('교양', 0), {a: max(Decimal(0), need[a] - v) for a, v in (split or {}).items()}
        ge_lack, major_lack = max(0, ge - ge_), max(0, sum(two.values()) - loose) if split else max(0, major - said.get('전공', 0)); had_major = sum(split.values()) + loose if split else said.get('전공', 0)
        extra = max(0, ge_ + ge_lack - ge) + max(0, had_major + major_lack - major); used[0] = max(used[0], min(extra, max(0, free - (said.get('자유선택') or 0))))   # [12-28] 기준을 넘긴 교양·전공은 졸업 잔여학점으로 셈
        out = [('교양', ge_lack), ('전공', major_lack), ('졸업 잔여학점(자유선택)', max(0, free - (said.get('자유선택') or 0) - extra))]
        return [(k, v) for k, v in out if v and {'졸업 잔여학점(자유선택)': '자유선택'}.get(k, k) not in skip], two
    def line(said, split=split, loose=0):
        rest = said.get('자유선택'); got = {k: min(v, cap) if cap and k == '교양' else v for k, v in (('교양', said.get('교양')), ('전공', said.get('전공')), ('자유선택', rest)) if v is not None}
        lack, two = lacks(said, split, loose); total, left = sum(v for _k, v in lack), std - sum(got.values())
        if total <= 0: return '0학점 — 말한 학점으로 교양 %s·전공 %s·졸업 잔여학점 %s학점의 기준을 모두 채움(합계 %s학점). 전공필수 과목·균형교양 영역처럼 과목으로 정해진 요건은 따로 확인해야 함' % (ge, major, free, n(sum(got.values()))) if used[0] and not skip else None
        apart = split and any(v > need[a] for a, v in split.items()); part = lambda k: '(%s)' % ', '.join('%s %s' % (a, '%s학점' % n(v) if v else '채움') for a, v in two.items()) if apart and k == '전공' else ''
        text = '%s학점 — %s' % (n(total), ' + '.join('%s %s학점%s' % (k, n(v), part(k)) for k, v in lack))
        if skip: return text + '. 빼고 묻는다고 한 %s은(는) 셈에 넣지 않음' % '·'.join(sorted(skip))
        if total == left: return '%s학점(%s − %s) — %s' % (n(total), n(std), n(sum(got.values())), text.split(' — ', 1)[1])      # [12-26 F502] '… = 36학점을 뺀 값과 같음'의 36을 남은 학점으로 읽음
        head = '. 합계만 보면 졸업학점 %s학점%s' % (n(std), '까지 %s학점이지만' % n(left) if left > 0 else '을 넘지만' if left < 0 else '을 채우지만')
        return text + head + (', 전공필수와 전공선택은 따로 채워야 함' if apart else ', 교양·전공·졸업 잔여학점의 기준은 구분마다 따로 채워야 함')
    text = line(said)
    if not text: return note
    after = dict(said); then = dict(split) if split else None; loose = sum((v for a, v in plans if a == '전공'), Decimal(0))
    for a, v in plans if split else []:
        if a in then: then[a] += v
    for a, v in goal.items() if split else []:
        for b in (then if a == '전공' else [a] if a in then else []): then[b] = max(then[b], need[b] if a == '전공' or v is None else v)
    for k, v in now.items():
        if k: after[k] = after.get(k, 0) + v
    for a, v in goal.items(): k = home(a); after[k] = max(after.get(k, 0), v if v is not None else need[a]) if a in names else after.get(k, 0) + max(0, (v if v is not None else need[a]) - (had.get(a) or (need[a] if a in full else 0)))   # '전공 다 채우면'·'전공 78학점 채우면'
    if None in now and len(now) > 1:   # [12-26 F478] '이번 학기에 18학점 듣는데 그중 전공은 12야' — 나머지 6은 전공이 아닌 구분에
        held = {'졸업 잔여학점(자유선택)' if a == '자유선택' else a for a in heard.get('몫 구분') or [] if a in names}; tied = min(now[None], Decimal(heard.get('몫 나머지') or 0)); lack, _two = lacks(after, then, loose)
        kept, rest_ = (sum((v for k, v in lack if (k in held) == t), Decimal(0)) for t in (True, False)); total_ = max(Decimal(0), kept + max(Decimal(0), rest_ - tied) - (now[None] - tied))
        each = lambda xs: ' + '.join('구분을 말하지 않은 %s학점' % n(v) if k is None else '%s %s학점' % (k, n(v)) for k, v in sorted(xs, key=lambda x: x[0] is None)); sums = [(w, sum((v for _a, v in xs), Decimal(0)), each(xs)) for w, xs in (('지금 듣는', first), ('앞으로 들을', later)) if xs]
        text = '지금까지 이수한 것만 세면 %s. %s까지 모두 이수하면 %s학점 — 구분을 말하지 않은 %s학점이 모두 모자란 구분에 들어갈 때의 값' % (text, '과 '.join('%s %s학점(%s)' % x for x in [(w, n(v), t) for w, v, t in sums]), n(total_), n(now[None]))
    elif None in now:   # 어느 구분인지 말하지 않은 '이번 학기에 15학점 듣고 있는데'
        lack = Decimal(re.match(r'[\d.]+', text)[0]); text = '지금까지 이수한 것만 세면 %s. %s %s학점까지 모두 이수하면 %s학점 — 그 학점이 모두 모자란 구분에 들어갈 때의 값(어느 구분인지 말하지 않아 구분마다는 정할 수 없음)' % (text, how, n(now[None]), n(max(Decimal(0), lack - now[None])))
    elif now or goal:   # [12-26 F360] '…55학점 들었고 이번 학기에 전공 12학점 듣고 있는데 졸업까지 몇 학점 남아요?'
        by = lambda xs: '학점과 '.join('%s %s' % (k, n(sum(v for a, v in xs if home(a) == k))) for k in dict.fromkeys(home(a) for a, _v in xs)); what = '%s까지' % ('과 '.join('%s %s학점' % (w, by(xs)) for w, xs in (('지금 듣는', first), ('앞으로 들을', later)) if xs)) if now else ''
        aim = '%s 기준까지' % '·'.join(goal) if goal and all(v is None or v == need.get(a) for a, v in goal.items()) else '·'.join('%s %s학점까지' % (a, n(v if v is not None else need[a])) for a, v in goal.items())
        text = '지금까지 이수한 것만 세면 %s. %s 모두 이수하면 %s' % (text, ' '.join(x for x in (what, aim) if x), line(after, then, loose) or '말한 구분의 학점 기준은 모두 채움')
    if None not in now: lack, two = lacks(after, then, loose); text += _per_term(heard, Decimal(sum(v for _k, v in lack))) + _per_course(heard, [x for k, v in lack for x in (two.items() if k == '전공' and then and not loose else [(k, v)])])
    if full: text += '. 다 채웠다고 말한 %s은 기준 학점(%s)을 채운 것으로 셈' % ('·'.join(sorted(full)), '·'.join('%s %s' % (a, n(need[a])) for a in sorted(full)))
    if rest_of: text += '. 말한 총학점에서 교양과 전공을 뺀 %s학점은 자유선택으로 셈' % n(rest_of)
    if unsaid: text += '. 말하지 않은 %s은 이수한 것이 없다고 본 값이라, 이수한 것이 있으면 그만큼 줄어듦' % '·'.join(unsaid) if unsaid != ['자유선택'] else '. 자유선택을 이수한 것이 있으면 그만큼 줄어듦'
    if used[0]: text += '. ' + USUAL   # [12-28]
    return dict(note, **{'계산': [{'계산': '졸업까지 남은 학점', '답': text}] + list(note.get('계산') or [])})


_PARTS = {'전공': (('전공필수', r'전공\s*필수|전필'), ('전공선택', r'전공\s*선택|전선')), '교양': (('기초교양', r'기초\s*교양|기교'), ('균형교양', r'균형\s*교양|균교'), ('확대교양', r'확대\s*교양|확교'))}


def parts_enough(kg, note, sel):
    """[12-26 F360] '전필이랑 전선만 채우면 전공은 끝나는 거지?'에 '끝나는 것이 아니라 최소전공 24와 심화전공 33을 각각 …'이라고 답함 — 나눈 구분을 모두 채우면 전체 기준이 되는지 합으로 셈."""
    q = str(note.get('질문') or '')
    m = re.search(r'(?:만|다|모두|전부|마저)\s*(?:다\s*|전부\s*|모두\s*)?(?:채우|채워|들으|들어|이수하|이수해|끝내|따|하|맞추)\S{0,2}(?:면|만)\S{0,2}\s*(전공|교양)(?:은|는|이|도|\s*학점|\s*요건)?\s*(?:이제\s*)?(?:다\s*|전부\s*|모두\s*)?(?:끝|채우|채워|채운|완료|충족|되는|돼|된)', q)
    if not m or re.search(r'\d|따로|각각|나눠|학기|학년|부전공|복수|연계|융합', q) or co.basis(kg, sel)['kind'] != 'current': return note
    if re.search(r'(?<![가-힣])(?:안|못)\s|말고|빼|대신|없이|제외|않|아니', q[:m.start()]) or re.search(r'교양|전공|졸업|몇|얼마', q[m.end():]): return note   # [12-26 F361] '전필 안 듣고 전선만 채우면 전공은 끝나?' · 뒤에 다른 것을 물은 말
    whole = m[1]; named = [k for k, p in _PARTS[whole] if re.search(p, q[:m.start()])]
    if len(named) < 2: return note
    table = requirement_table(kg); val = lambda k: (kg.nodes.get(table.get(k)) or {}).get('attrs', {}).get('value'); nums, total = [val(k) for k in named], val(whole)
    if total is None or any(v is None and k != '확대교양' for k, v in zip(named, nums)): return note
    got = sum(v or 0 for v in nums); text = ' + '.join('%s %s학점' % (k, v) if v is not None else '%s(최소 학점 기준 없음)' % k for k, v in zip(named, nums))
    if got >= total: ans = '맞음 — %s = %s학점으로 %s 기준 %s학점과 같아, 둘을 기준대로 모두 채우면 %s은 끝남(전공필수는 정해진 9과목을 모두 이수)' % (text, got, whole, total, whole) if whole == '전공' else '맞음 — %s = %s학점으로 %s 기준 %s학점을 채움' % (text, got, whole, total)
    else: ans = '아님 — 최소 기준만 채우면 %s = %s학점이라 %s 기준 %s학점까지 %s학점이 더 필요함(교양 잔여학점 — 기초·균형·확대교양 어느 구분의 과목으로나 채움)' % (text, got, whole, total, total - got)
    return dict(note, **{'질문 풀이': '%s을 모두 채웠다고 가정하면 %s 요건이 그것으로 끝나는지, 더 채울 것이 남는지 묻는다' % ('·'.join(named), whole), '계산': [{'계산': '%s을 채우면 %s이 끝나는지' % ('·'.join(named), whole), '답': ans}] + list(note.get('계산') or [])})


def own_year(kg, note, sel):
    """[12-25 F348] '(나 19학번이야) 2026년 기준으로 교양 몇 학점이야?'에 34학점은 맞게 말하고, 내 학번의 값은 자료에 없다고 덧붙임 — 19쪽 경과조치 표에 있다(교양 26)."""
    y, q = (sel.get('confirm_skipped') or {}).get('본인 적용연도'), str(note.get('질문') or ''); on = bool((sel.get('confirm_skipped') or {}).get('이어 온 기준'))
    if on and note.get('질문 풀이'): note = dict(note, **{'질문 풀이': '%s — 앞에서 말한 대로 %s 교육과정 기준으로는 어떤지 묻는다. 그 기준의 값을 답하고, 이 학생 본인에게 적용되는 값이 따로 있으면 덧붙인다(적용받지 않는다는 이유로 값을 알려 주지 않는 것이 아님)' % (q.strip(), kg.curriculum['연도'])})      # [12-26 F504] '24학번인데 2026 교육과정 기준으로 알려줄 수 있어? → 교양은?'에 적용되지 않아 안내할 수 없다고 함
    if type(y) is not int or '학점' not in q and not on: return note
    from . import expand as E
    kinds = [k for k, p in (('교양', r'교양'), ('전공필수', r'전공\s*필수|전필|전공(?!\s*선택)'), ('전공선택', r'전공\s*선택|전선|전공(?!\s*필수)')) if re.search(p, q)]
    for t, m in E.transition_effects(kg, (y, y))[1] if kinds else []:
        if kg.nodes[t]['attrs'].get('effect') != '소급 학점값': continue
        row = E.transition_row(kg, t, m); v = row.get('원문 값') or {}; read = lambda x: str(x.get('본값') if isinstance(x, dict) else x); got = [(k, read(v[k])) for k in kinds if k in v and re.match(r'\d', read(v[k]))]
        if got: return dict(note, **{'계산': list(note.get('계산') or []) + [{'계산': '이 학생 본인에게 적용되는 값(질문이 물은 %d 기준과 다름)' % kg.curriculum['연도'], '답': '%s — %d학년도 교육과정 적용, 19쪽 경과조치 표' % (' · '.join('%s %s학점' % x for x in got), y), '기준': [row.get('항목')]}]})
    return note


_SHORT = {'전필': '전공필수', '전선': '전공선택', '기교': '기초교양', '균교': '균형교양', '확교': '확대교양'}


def short_kind(note):
    """[12-26 F367] '전선은 몇 학점 들어야 해요?'의 풀이가 '전공 학점 총량'(또는 '전공필수')으로 바뀌어 그 값으로 답함 — 질문의 줄임말이 풀이에서 사라졌으면 본말을 붙인다."""
    q, read = str(note.get('질문') or ''), note.get('질문 풀이')
    if not isinstance(read, str): return note
    lost = [(k, v) for k, v in _SHORT.items() if re.search(r'(?<![가-힣])%s(?!\s*(?:업|작업|케이블))' % k, q) and k not in read and v not in re.sub(r'\s', '', read)]
    return dict(note, **{'질문 풀이': '%s (질문의 %s의 줄임말)' % (read, ', '.join("'%s'은 %s" % x for x in lost))}) if lost else note


def mark_conditions(kg, note, sel):
    note = short_kind(note)
    note = waived(kg, old_major(kg, own_year(kg, note, sel), sel), sel)
    note = past_major(kg, past_least(kg, other_grade(kg, parts_enough(kg, split_sum(kg, note, sel), sel), sel), sel), sel)
    note = each_area(kg, no_year(kg, season(kg, added(kg, note, sel), sel), sel), sel); note = together(kg, note, sel); note = asked_cells(kg, note, sel); note = table_itself(kg, whole_rows(kg, note, sel), sel); note = both_asked(row_meaning(note))
    note = _over_note(kg, note, sel); note = direct_rows(kg, note, sel)
    if sel.get('앞 답의 과목'): note = dict(note, **{'계산': [sel['앞 답의 과목']] + list(note.get('계산') or [])})   # [12-25 F256]
    names, homes = _conditional(kg)
    if not names or not homes & set(sel.get('nodes') or []): return note   # 물은 항목에 그 과목이 들어 있을 때만
    pat = re.compile('(?<![)가-힣])(' + '|'.join(re.escape(n) for n in sorted(names, key=len, reverse=True)) + ')')
    def walk(x):
        if isinstance(x, str): return pat.sub(lambda m: names[m.group(1)] + m.group(1), x)
        if isinstance(x, list): return [walk(v) for v in x]
        if isinstance(x, dict): return {k: walk(v) for k, v in x.items()}
        return x
    return {k: (v if k in ('질문', '질문 풀이', '처리', '한 번에 물은 것(모두 답할 것)') else walk(v)) for k, v in note.items()}


# ── P46·P47: 조회용 속성 이름이 답에 그대로 나오면 학생이 읽는 말로(작성 입력은 바꾸지 않음 — 답 글자만) ──
ANSWER_NAMES = {'이론시수': '이론', '실기시수': '실기', '주전공능력': '주 전공능력', '부전공능력': '부 전공능력', '주핵심역량': '주 핵심역량', '부핵심역량': '부 핵심역량',
                '편성학년': '학년', '편성학기': '학기', '편성표기': '학년·학기 표기', '실습기간_주': '실습 기간(주)', 'null': '빈칸', 'None': '빈칸'}
_NAME = re.compile('(?<![가-힣A-Za-z_])(?:[a-z]\\w*\\.)?(' + '|'.join(sorted(map(re.escape, ANSWER_NAMES), key=len, reverse=True)) + ')(가|는|를|와|로)?(?![A-Za-z_])')
_JOSA = {'가': '이', '는': '은', '를': '을', '와': '과', '로': '으로'}


# [12-25 F283] 작성 입력의 칸 이름이 답에 새어 나온 것(2,979턴 가운데 14턴)
_INNER = ((re.compile(r'(?:제공된\s*)?그래프\s*조회\s*결과에\s*(?:따르면|의하면)'), '자료에 따르면'), (re.compile(r'(?:제공된\s*)?그래프\s*조회\s*결과(?=[\s,])'), '자료에서 찾은 결과'), (re.compile(r'\s*\(앞\s*\d+\s*행\)'), ''),
          (re.compile(r'프로그램이\s*(?:확정|계산)한\s*(?:값|결과)(?:에\s*(?:따르면|의하면)|으로는|를?\s*보면|을\s*보면)?(?=[\s,])'), '말씀하신 값으로 계산하면'), (re.compile(r'프로그램이\s*(?:확정|계산)한\s*(?:값|결과)(?=[은는이가])'), '계산한 값'), (re.compile(r"질문\s*풀이에\s*(?:따르면|의하면),?\s*|['‘\"“]?계산['’\"”]?\s*칸에\s*(?:따르면|의하면),?\s*"), ''), (re.compile(r'질문\s*풀이에서(?:는)?(?=\s)'), '질문에서는'))   # [12-25 F313]


def answer_names(answer, question=''):
    """학생이 직접 쓴 말은 그대로 둔다."""
    def one(m):
        old, new, josa = m.group(1), ANSWER_NAMES[m.group(1)], m.group(2) or ''
        if old in str(question or ''): return m.group(0)
        last = ord(new[-1]) - 0xAC00
        return new + (_JOSA[josa] if josa and 0 <= last < 11172 and last % 28 and not (josa == '로' and last % 28 == 8) else josa)
    if not isinstance(answer, str): return answer
    answer = _NAME.sub(one, answer)
    for pat, new in _INNER: answer = pat.sub(new, answer)
    return answer


# ── P109·P154: 완성된 글자·숫자·영문이 하나도 없는 글(자모·기호뿐)은 앞 질문의 되풀이로 풀지 않고 되묻는다 ──
def no_letters(sel, utterance, answers):
    if re.search(r'[가-힣A-Za-z0-9]', str(utterance or '')) or sel.get('route') not in ('LOOKUP', 'PERSONAL', 'NO_EVIDENCE'): return
    if answers and re.search(r'\?\s*$', str(answers[-1]).strip()): return   # 앞 답이 되묻기로 끝났으면 'ㅇㅇ'도 대답이다
    for k in ('cypher', 'cypher_meaning'): sel.pop(k, None)
    sel.update(route='CLARIFY', nodes=[], courses=[], list_courses=False, question_resolved=str(utterance or '')); sel['글자 없는 글'] = True


# ── P153: 경과조치(19쪽)를 묻는데 학생이 학번을 말하지 않았으면 풀이의 '2026학번'도 지운다 ──
_GLOSS = re.compile(r'(?<![A-Za-z0-9])(A\+|B\+|C\+|D\+|[ABCD]0|NP|FA|[PFSUW])\s*\(([^()]{1,20})\)')


def drop_gloss(sel, texts):
    """[12-25] 앞 단계가 질문 풀이에서 성적 글자에 붙인 뜻('P(불합격)'·'P(무학점)')을, 학생이 한 말이 아니면 지운다 — 같은 P를 질문마다 다르게 풀어 답에 그대로 옮겨짐."""
    text = str(sel.get('question_resolved') or ''); said = re.sub(r'\s+', '', ' '.join(map(str, texts or [])))
    new = _GLOSS.sub(lambda m: m.group(0) if re.sub(r'\s+', '', m.group(2)) in said else m.group(1), text)
    if new != text: sel['question_resolved'] = new; sel['성적 글자 풀이 지움'] = text


def unsaid_year(kg, sel, said):
    from . import expand
    year = str(kg.curriculum['연도'])
    if not any(n in kg.nodes and expand.transition_span(kg, n) for n in sel.get('nodes') or []): return
    if re.search(r'(?<!\d)(?:19|20)?\d\d\s*(?:학번|년|학년도)|신입생', ' '.join(str(t) for t in said if t)): return
    slots = sel.get('slots') or {}
    if slots.get('admission_year') or slots.get('curriculum_year'): return
    old = sel.get('question_resolved') or ''
    new = re.sub(year + r'\s*학번\s+기준(?:으로)?\s+|' + year + r'\s*학번\s+(?=(?:창원대\S*\s+)?(?:컴퓨터공학과|컴공|단일\s*전공|학생|신입생))', '', old)   # [12-25 F285] '2026학번이 아닌'·'2026학번과'처럼 조사가 붙은 말은 그대로
    if new != old: sel['question_resolved'] = new; sel['지운 학번'] = year


# [12-26 F383] 질문이 무엇을 묻는가(때·학점·성적·영문명·번호·이수구분) — 왼쪽은 묻는 말, 오른쪽은 풀이가 그것을 담았다고 볼 말
_ASPECT = {'때': (r'언제|몇\s*학년|몇\s*학기|(?:무슨|어느|어떤)\s*(?:학기|학년)|열[려리림]|개설', r'언제|학기|학년|개설|편성|열리|열려|시기|시점|기간|때|연도|날짜|순서'),
           '학점': (r'몇\s*학점|학점\S{0,2}\s*(?:몇|얼마)|(?:몇|얼마)\s*짜리', r'학점|몇|얼마'), '성적': (r'성적(?!표)|평점|몇\s*점|[A-F][+0쁠]', r'성적|평점|점수|등급|[A-F][+0]|평균'),
           '영문명': (r'영어로|영문|영어\s*이름', r'영문|영어'), '번호': (r'학수번호|과목\s*(?:번호|코드)|번호가?\s*뭐', r'번호|코드'),
           '교양': (r'교양|기교|균교|확교', r'교양|기초|균형|확대|영역|졸업|과목|전체|요건|범위'), '전공': (r'전공|전필|전선(?!배)', r'전공|필수|선택|전필|전선|졸업|과목|전체|요건|범위'),
           '이수구분': (r'필수\S{0,2}\s*(?:야|임|인가|이야|예요|에요)|선택\S{0,2}\s*(?:야|임|인가)', r'필수|선택|구분|의무|꼭|반드시')}


def stale_reading(kg, sel, said):
    """이번 질문이 물은 것이 풀이에 하나도 없고, 풀이는 앞 질문이 물은 것(이번에는 묻지 않은 것)을 말하면 풀이를 이번 질문으로 바꾼다. 대상은 고르기가 이은 과목 이름, 없으면 앞 질문을 함께 적는다."""
    q, read = str(said[-1] if said else ''), str(sel.get('question_resolved') or '')
    if len(said) < 2 or not read: return
    has = lambda t, i: {k for k, v in _ASPECT.items() if re.search(v[i], str(t or ''))}
    asked = has(q, 0)
    if not asked or asked & has(read, 1) or not (has(said[-2], 0) - asked) & has(read, 0): return
    names = [n for n in dict.fromkeys(kg.courses[c]['name'] for c in sel.get('courses') or [] if c in kg.courses) if n not in q]
    sel['풀이에서 되돌린 이름'] = {'앞': read, '뒤': None}
    sel['question_resolved'] = '%s — %s' % (', '.join(names), q.strip()) if names else '%s (앞 질문 "%s"에 이어 묻는다)' % (q.strip(), str(said[-2]).strip()[:60])


_HOW_ABOUT = re.compile(r'\s*(?:(?:아|그리고|그럼|그러면|근데|그런데|또|이번엔)\s+)*(?:\s*(?:과목|수업))?(?:은|는|도|이랑|랑)?\s*(?:어때|어떤가|어떤데|어떠)?\s*(?:요|여|인가요)?[\s?.!~ㅋㅎㅠ]*')


def same_ask(sel, said, kg_names=()):
    """[12-25 F277] '공업수학2 영어로 뭐라고 해?' 다음의 '사림아너스디딤돌은 어때' — 과목 이름만 바꿔 물었는데 풀이가 '정보를 묻고 있다'로 넓어지면 앞 질문을 풀이에 적는다."""
    q, read = str(said[-1] if said else ''), str(sel.get('question_resolved') or '')
    if len(said) < 2 or len(sel.get('courses') or []) != 1 or '정보' not in read or '정보' in q: return
    rest = q
    for m in sorted((str(m.get('언급') if isinstance(m, dict) else m) for m in sel.get('mentions') or []), key=len, reverse=True): rest = rest.replace(m, ' ')
    def bare(t):
        for c in sorted(kg_names, key=len, reverse=True): t = t.replace(c, ' ')
        return t
    before = next((str(t).strip() for t in reversed(said[:-1]) if not _HOW_ABOUT.fullmatch(bare(str(t)))), '')   # 잇달아 이름만 바꿔 물었으면('운영체제는?' → '데이타통신은?') 처음 물은 것까지 거슬러 간다
    if not re.search(r'\?|뭐|몇|언제|얼마|어떻게|무슨|어떤|학점|학기|학년|번호|필수|선택|영어|들어|열', before): return
    if len(rest) < len(q) and _HOW_ABOUT.fullmatch(rest) and 4 <= len(before) <= 60:
        sel['question_resolved'] = '%s 앞 질문 "%s"에 이어 같은 것을 이 과목에 대해 묻는다' % (read.rstrip(' .') + '.', before); sel['앞 질문을 이음'] = before


# ── P81·P233: 졸업 여부를 물으며 학점을 말한 턴 — 말하지 않아 비교하지 못한 요건의 이름과 '판정하지 않음'을 값으로 준다(이름은 그래프의 졸업요건 묶음에서) ──
def unconfirmed(kg, rows, sel, route):
    from . import credit_observations as co
    ov = kg.by_role('grad_overview')
    if route != 'PERSONAL' or not ov or ov not in (sel.get('nodes') or []) or not any('학생이 말한 학점' in r for r in rows): return []
    done = {r.get('요건') for r in rows if '학생이 말한 학점' in r or '학생이 말한 학점의 합' in r}; names = []   # [12-25 F285] 합으로 비교한 요건(전공 78)도 비교한 것
    for e in kg.out[ov]:
        n = kg.nodes[e['dst_node']]
        if n['kind'] == '영역': names.append('%s 과목별 이수' % n['name'])
        elif n['kind'] == '요건' and (co.label(n) not in done or n['attrs'].get('unit') != '학점'): names.append(n['name'])   # 과목 수 요건('균형교양 4개 영역…')은 학점을 비교했다고 지우지 않는다
    if not names: return []
    short = [r.get('요건') for r in rows if ('학생이 말한 학점' in r or '학생이 말한 학점의 합' in r) and r.get('결과') == '부족']   # 말한 것 가운데 모자란 것이 있으면 '지금 그대로는 못 채움'까지는 정해진다
    return [{'확정한 것': '학생이 말하지 않아 확인하지 못한 졸업요건', '이름': names,
             **({'말한 학점 그대로일 때': '졸업요건을 아직 채우지 못함(부족한 것: %s)' % ', '.join(dict.fromkeys(short))} if short else {'졸업 가능 여부': '판정하지 않음'})}]


_ALL_IF = re.compile(r'(?:(?<![가-힣])(?:이|그|저|요)(?:거|것)(?:들)?만|(?:남은|남아\s*있는|부족한|모자란|안\s*채운|못\s*채운|빠진|비어\s*있는)\s*(?:거|것|건|걸|게|학점|요건|과목|부분|조건)\S{0,2}|나머지\S{0,2}|(?:졸업\s*)?(?:요건|조건|기준)\S{0,2}|(?<![가-힣])(?:다|전부|모두|싹))\s*(?:(?:다|전부|모두|싹|마저|더|이제|이번에|만)\s*)*'
                     r'(?:채우|채워지|들으|이수하|수강하|하|끝내|끝나|맞추|맞춰지|충족하|충족되|충족시키|해결하|해결되|메우)면')
_GRAD_SURE = re.compile(r'졸업\s*(?:은|이|도|을)?\s*(?:(?:바로|무조건|그냥|진짜|확실히|100\s*%?\s*(?:프로|퍼)?)\s*)*(?:확정|확실|보장|되|돼|된|될|가능|할\s*수\s*있|하는\s*(?:거|것|건)|문제\s*없|이(?:야|지|죠|에요|네|겠)|인(?:가|거|건)|임(?![가-힣]))')
_SOME_PART = re.compile(r'교양|균교|기교|확교|전공|전필|전선|잔여|졸잔|자유\s*선택|자선|영역|심화|논문|현장\s*실습|캡스톤|영어|평점|인증|\d|몇|얼마|얼만|언제|어떻|왜|뭐|뭘|무엇|무슨|어떤|어디|조기|유예|전과|편입|복전|부전|복수|연계|융합|학기|방학|재수강|못\s*(?:채|들|하)|안\s*(?:채우|들으|하)면')


def if_all_done(kg, note, sel, compared):
    """[12-26 F536] '그럼 이거 다 채우면 졸업 확정이지?'에 지금 모자란 학점을 대며 확정되지 않는다고 답함 — 다 채운 뒤를 물은 말이라, 채워도 남는 것(과목·영역 요건, 원문이 정하지 않은 졸업 기준)을 첫 값으로 주고 지금 학점의 비교 행과 그 처리 줄(compared)은 뺀다.
    한 구분·과목만 채운다는 말, 학점을 말하며 묻는 말, 다른 사람·이전 학번·편입생처럼 유형을 밝힌 학생은 다루지 않는다. 성적표가 없는 대화만."""
    q = re.sub(r'단일\s*전공', ' ', str(note.get('질문') or '')); total, ov = requirement_table(kg).get('졸업학점'), kg.by_role('grad_overview')
    if not _ALL_IF.search(q) or not _GRAD_SURE.search(q) or _SOME_PART.search(q) or _PEOPLE.search(q) or _courses_in(kg, q) or not total or not ov or not _ordinary(kg, sel): return note
    opens = [str(c.get('세부') or c.get('관계')) for r in ('이수 의무', '최소 재학 학기') for c in kg.claims.get(total) or [] if c.get('관계') == r and c.get('해결') == '원문이 정하지 않음']
    apart = ['%s 과목별 이수' % n['name'] if n['kind'] == '영역' else n['name'] for n in (kg.nodes[e['dst_node']] for e in kg.out[ov]) if n['kind'] == '영역' or n['kind'] == '요건' and n['attrs'].get('unit') != '학점']
    if not opens or not apart: return note
    all_ = note.get('프로그램이 확정한 값') or []; now = [r for r in all_ if isinstance(r, dict) and ('학생이 말한 학점' in r or '학생이 말한 학점의 합' in r)]; rows = [r for r in all_ if r not in now]
    out = {k: v for k, v in note.items() if k != '프로그램이 확정한 값' and not (k == '처리' and v == compared)}
    if rows: out['프로그램이 확정한 값'] = rows
    short = {str(r.get('요건')): r for r in now if r.get('결과') == '부족' and r.get('부족 학점')}; short = {k: r for k, r in short.items() if not set(r.get('합한 요건') or ['']) <= set(short)}      # 전공필수·전공선택을 따로 적으면 그 합은 적지 않음
    row = {'계산': '다 채우면 졸업이 확정되는지', '답': '확정이라고 할 수 없음 — 학점뿐 아니라 과목 요건(%s)도 모두 채워야 하고, 그래도 원문이 정하지 않아 이 챗봇이 확인할 수 없는 것(%s)이 남음%s' % (', '.join(apart), ', '.join(opens), '. 이 대화의 학점 비교는 학생이 말한 학점을 기준과 견준 것일 뿐임' if now else '')}
    if short: row['채워야 할 학점(말한 학점으로 지금 모자란 것)'] = ', '.join('%s %s학점' % (k, r['부족 학점']) for k, r in short.items())
    return dict(out, **{'계산': [row] + list(note.get('계산') or [])})


_LEFT_OUT = r'\s*(?:학점|요건|과목)?(?:은|는|을|를|도|이|가)?\s*(?:(?:다|모두|전부|이미)\s*)?(?:빼고|빼면|말고|제외|제하|아니고|아니라|(?:끝냈|채웠|들었|이수했|땄|넘었|넘겼|초과했)(?:는데|고|으니|으면|거든|지만)|(?:끝나|끝내|채우|넘으|넘기|초과하)(?:고|면|니))'


def _left_out(label, text):
    # [12-25 F285] '전공필수 빼고 …'·'기교 끝냈는데 다음은?'의 이름은 물은 요건이 아니다
    return re.search(r'(?<![가-힣])' + r'\s*'.join(map(re.escape, label.replace(' ', ''))) + _LEFT_OUT, text)


def _narrower(kg, rid, label, utterance):
    # '최소전공 선택은 몇 학점이야?' — 고른 요건(최소전공 전공선택)이 그 이름보다 좁고, 좁힌 말('선택')을 질문이 했다
    own = co_label(kg, rid); return own != label and own.startswith(label) and any(w in str(utterance).replace(label, ' ') for w in re.findall(r'필수|선택|심화', own[len(label):]))


# ── P82: 질문에 요건 이름이 따로 서 있는데 풀이가 그 이름으로 시작하는 더 좁은 요건 이름으로 바꿔 적었으면 학생이 쓴 이름으로 ──
def asked_names(kg, sel, utterance):
    from . import credit_observations as co
    from .selection_empty import spelled
    text, q = sel.get('question_resolved') or '', str(utterance or '')
    if not text or not q: return
    q = q + ' ' + spelled(kg, q)   # '전선' → '전공선택'
    names = {co.label(n) for n in co.requirements(kg).values()}; new = text
    for long in sorted(names, key=len, reverse=True):
        for short in names:
            rest = long[len(short):].strip()
            if long == short or not long.startswith(short + ' ') or long in q or rest.removesuffix('학점') in q or long not in new: continue
            if any(w in q.replace(short, ' ') for w in re.findall(r'필수|선택|심화', rest)): continue   # [12-25 F285] '최소전공 선택은 몇 학점이야?'
            if short in new.replace(long, ''): continue   # 풀이가 그 이름도 따로 쓰고 있으면(구성을 풀어 적은 것) 그대로 둔다
            if re.search(r'(?<![가-힣A-Za-z0-9])' + re.escape(short) + r'(?=$|[^가-힣A-Za-z0-9]|(?:은|는|이|가|을|를|와|과|의|만|도|에|랑|하고)(?![가-힣]))', q): new = new.replace(long, short)
    if new != text: sel['question_resolved'] = new; sel['풀이에서 되돌린 이름'] = {'앞': text, '뒤': new}


# ── F196: '산학캡스톤 1이랑 2 차이가 뭐야' — 번호 둘을 이어 말했는데 앞 번호 과목만 이음 ──
_PAIR = re.compile(r'(?<![0-9A-Za-z])([1-4]|I{1,3}|IV)\s*(?:이?랑|하고|과|와|,|/|·|및|&)\s*([1-4]|I{1,3}|IV)(?![0-9A-Za-z])(?!학점|과목)(?!\s*(?:학년|학기|번|개|명|년|월|시|분|일|주|차(?!이)|영역|쪽|호))')
_NUM = {'I': '1', 'II': '2', 'III': '3', 'IV': '4'}


def credit_names(kg, members, text):
    """[12-25 F249] '인문예술은 1학점짜리 체육도 돼?'에 과목 수(58)만 보고 근거가 없다고 함 — 영역에서 질문이 말한 학점의 과목 이름."""
    want = {int(x) for x in re.findall(r'(\d)\s*학점\s*(?:짜리|과목)', str(text or ''))}
    if len(want) != 1: return {}
    n = want.pop(); known = [kg.nodes[c] for c in members if (kg.nodes.get(c) or {}).get('kind') == '과목' and kg.nodes[c]['attrs'].get('credits') is not None]
    if len(known) != len(set(members)): return {}   # 학점을 모르는 과목이 섞이면 말하지 않는다
    got = sorted({c['name'] for c in known if c['attrs']['credits'] == n})
    return {'그 가운데 %d학점 과목' % n: got if len(got) <= 25 else '%d과목' % len(got)} if got else {'그 가운데 %d학점 과목' % n: '없음'}


def rows_of(kg):
    """요건 이름 → 그래프 항목. 확장(다른 학과) 그래프에 우리 학과의 영역 이름이 없으면 빈 것."""
    from .grad_record import row_ids
    try: return row_ids(kg)
    except (KeyError, IndexError): return {}


def co_label(kg, rid):
    from . import credit_observations as co
    return co.label(co.requirements(kg)[rid])


def requirement_table(kg):
    """학점 요건의 짧은 이름 → 요건. 졸업 잔여학점은 원문이 '자유선택 교과목'으로 채운다고 정한 요건이라 자유선택으로도 부른다."""
    from . import credit_observations as co
    table = {co.label(n): i for i, n in co.requirements(kg).items()}; rest = next((i for x, i in table.items() if x == '졸업 잔여학점'), None)
    return {**table, **({'자유선택': rest} if rest else {})}


def spelled_text(kg, text):
    from .selection_empty import spelled
    return spelled(kg, str(text or ''))


def named_reading(kg, utterance, reading, label, rid, nodes=()):
    """질문이 말한 요건 이름을 풀이가 다르게 읽었을 때 고친 풀이(고칠 것이 없으면 None). 다른 이름을 품는 넓은 이름('교양'·'전공')은 '영어 교양'처럼 꾸미는 말과 함께 쓰여 다루지 않는다."""
    from . import short_names
    if _left_out(label, spelled_text(kg, utterance)): return None
    table, raw, flat = requirement_table(kg), str(reading or ''), lambda x: re.sub(r'\s+', '', str(x or ''))
    if any(re.search(r'[가-힣]%s|%s[가-힣]' % ((re.escape(label),) * 2), x) for x in table) or flat(label) in flat(raw) or flat(co_label(kg, rid)) in flat(raw): return None
    _n, short, _d, _k = getattr(kg, '_short_names', None) or short_names._build(kg); shorts = [k for k, v in short.items() if v == label and k in str(utterance)]
    if any(k in raw for k in shorts):   # 줄임말을 그대로 두고 괄호에 다른 뜻을 적은 것 — '전선(전공)', '자선(자선교양)'
        new = raw
        for k in shorts: new = re.sub(re.escape(k) + r'\s*\([^)]*\)', label, new)
        return new if new != raw else None
    wrong = [n for n, i in said_requirements(kg, raw) if i != rid and flat(n) not in flat(utterance)]; new = raw   # 낱말로 적힌 이름만('단일전공' 속의 '전공'은 아님)
    whole = not re.search(r'\d{2}\s*(?:학번|학년도|교육과정)|편입|전과|복학|재입학|재수강|면제|졸업대상|초과|계절|통과|경우|만약|(?:이번|다음|지난)\s*학기', raw)   # [12-25 F285] 앞 대화에서 이어 받은 조건이 풀이에 있으면 통째로 바꾸지 않는다
    if not wrong: return spelled_text(kg, utterance).strip() if whole and raw and rid not in nodes and '학점' in raw else None   # '기교 지금 몇학점이지'를 '전체 학점 수'로 읽음
    new = re.sub(_name_pat(wrong[0]), '□', new)
    others = [flat(n['name']) for n in kg.nodes.values() if n['kind'] == '영역' and len(flat(n['name'])) > 3]
    if new == raw or any(re.search(_name_pat(x), new) for x in wrong[1:]) or any(x in flat(new) for x in others): return spelled_text(kg, utterance).strip() if whole else None
    return new.replace('□', label)


def _name_pat(k):
    return r'(?<![가-힣])' + r'\s*'.join(map(re.escape, k.replace(' ', ''))) + r'(?=$|[^가-힣]|(?:은|는|이|가|을|를|도|만|의|에|에서|으로|학점\S{0,2}|총학점\S{0,2}|이랑|랑|하고|요건\S{0,2}|(?:은|는|도|이)(?:요|여|용))(?:$|[^가-힣]))'


def said_requirements(kg, utterance):
    """질문이 낱말로 말한 학점 요건 [(이름, 요건)] — '단일전공' 속의 '전공', '교양잔여' 속의 '교양'은 아님. 줄임말(전선·자선)은 푼 이름으로."""
    text, out, table = spelled_text(kg, utterance), [], requirement_table(kg)
    for k in sorted(table, key=len, reverse=True):
        pat = _name_pat(k)
        if re.search(pat, text):
            text = re.sub(pat, '□', text)
            if table[k] not in [i for _n, i in out]: out.append((k, table[k]))
    return out


def said_groups(kg, utterance):
    """[12-25 F293] 질문이 이름으로 말한 과목 묶음('권장과목' → '학과 권장 교과목(권장 교양) 3과목'). 요건 이름으로 잇는 묶음은 다루지 않는다. 이름은 그래프에서 — '교과목'과 '과목'은 같은 말로 본다."""
    text, out = re.sub(r'\s+', '', str(utterance or '')).replace('교과목', '과목'), []; taken = [re.sub(r'\s+', '', str(k)) for k in requirement_table(kg)]
    for n in kg.nodes.values():
        if n['kind'] != '과목 묶음' or not re.search(r'교?과목|교양', n['name']): continue
        head = [re.sub(r'\s+', '', x).replace('교과목', '과목') for x in re.findall(r'[^()]+', n['name'])][:2]
        names = {re.sub(r'^학과', '', re.sub(r'\d+과목.*$', '', x)) for x in head}
        names = {x for x in names if len(x) >= 4 and re.search(r'(?:과목|교양)$', x) and not any(t in x for t in taken if t not in ('교양', '전공'))}
        if any(re.search(r'(?<![가-힣])%s|(?:내|제|남은|안들은|들은|학과|과)%s' % ((re.escape(x),) * 2), text) for x in names): out.append(n['id'])
    return out


_PLAIN = re.compile(r'(?:20)?\d\d\s*(?:학년도|년도?|학번|교육\s*과정)\S{0,3}|(?<!\d)20\d\d(?!\d)|(?<!\d)\d\d(?=\s*기준)|이상\S{0,5}|듣나\S{0,2}|듣니|더(?=\s)|해(?:도|서)?(?=\s|[?？.!~]|$)|들으\S{0,3}|들어(?:요|도|서)?(?=\s|[?？.!~]|$)|들어야\S*|채우\S{0,3}|따야\S*|수강해야\S*|(?:하|되)(?:나|는|니|려|지|죠)\S{0,4}|할까\S{0,2}|될까\S{0,2}|합니까|됩니\S|한가\S?|인가\S?|(?:돼|되|된)\S{0,2}(?=\s|[?？.!~]|$)|가능\S{0,4}|해요|일단|대략|대충|다들|안녕\S{0,4}|알고\s*싶\S*|(?:교육|교과)\s*과정\S{0,3}|기준\S{0,3}|지금은?|현재|요즘은?|이번|그럼|그러면|그런데|근데|혹시|그래서|그리고|아니|(?:그|이|저|제|내)?\s*(?:친구|후배|선배|동생|동기|지인|학생|사람|애|걔|얘|쟤)(?:도|는|은|가|이|한테|에게)?(?=\s|$)|저는?|나는?|제가|내가|저희|우리|컴공\S{0,3}|컴퓨터공학과\S{0,3}|단일\s*전공\S{0,3}|단전|신입생\S{0,2}|새내기\S{0,2}|졸업\S{0,5}|총|최소한?|적어도|원래|보통|정확히|전체|다\s*해서|이수\S{0,4}|필요\S{0,4}|들어야\S*|채워야\S*|해야\S*|하려면|하는\s*(?:거|지)\S*|되는\s*(?:거|지)\S*|된\s*거\S*|자료\S{0,3}|나와\S*|나오\S*|적혀\S*|있(?:어|나|는|습)\S*|알려\S*|말해\S*|궁금\S*|몇|학점(?!까지)\S{0,6}|얼마\S*|[?？!.~,\s]')


def _only_asks(text, name):   # 남는 글자는 하나까지('영어 전공 몇 학점'의 '영어'는 다른 조건)
    """요건 이름과 '몇 학점', 연도·기준 말고 다른 조건이 없는 질문인가 — [12-25 F352] '한 학기에 교양 몇 학점까지 들을 수 있어?'·'기계공학과는 전공 몇 학점이야?'에 졸업 요건을 댐."""
    return len(_PLAIN.sub('', re.sub(r'(?<![가-힣])' + re.sub(r'\s+', r'\\s*', name) + r'(?:은|는|이|을|를|도)?', ' ', text))) <= 1


def requirements(kg, sel, utterance):
    """[12-25 F244·F245] 고른 요건만으로는 물은 것에 답이 안 되는 두 가지. ① 과목 수 요건만 골랐는데 학점을 말함('4영역에서 하나씩만 들으면 학점 상관없이 끝나?') → 같은 영역의 학점 요건도.
    ② 합계의 한 몫(최소전공 전공선택 24)을 골랐는데 질문은 그 몫의 이름을 말하지 않음('전공선택 최소 학점') → 합계 요건(57)을 앞에."""
    nodes = list(sel.get('nodes') or []); said = '%s %s' % (utterance, sel.get('question_resolved') or ''); add, front = [], []
    words = lambda i: [w for w in re.sub(r'\([^)]*\)', ' ', kg.nodes[i]['name']).split() if not re.search(r'\d', w) and w not in ('이상', '이하', '최소', '실질', '학점')]
    first = next((n for n in nodes if (kg.nodes.get(n) or {}).get('kind') == '요건'), None)
    for n in nodes:
        a = (kg.nodes.get(n) or {}).get('attrs') or {}
        if (kg.nodes.get(n) or {}).get('kind') != '요건': continue
        if a.get('unit') == '과목' and '학점' in str(utterance):
            add += [r for area in kg.sources(n, '요건') for r in kg.targets(area, '요건') if kg.nodes[r]['attrs'].get('unit') == '학점' and kg.nodes[r]['attrs'].get('op') == '이상' and r not in nodes + add]
        if n == first and a.get('unit') == '학점' and '학점' in said and words(n):
            for t in kg.targets(n, '합계'):
                head, own = words(n)[-1], [w for w in words(n) if w not in words(t)]
                if head in words(t) and head in said and own and not any(w in said for w in own) and t not in front and nodes[0] != t: front.append(t)
    named = said_requirements(kg, utterance); flat_ = re.sub(r'\s+', '', str(sel.get('question_resolved') or ''))
    if named and flat_ and not sel.get('courses') and sel.get('질문 대상') not in ('본인 기록', '둘 다') and sel.get('route') in ('LOOKUP', 'NO_EVIDENCE', 'CLARIFY') and re.search(r'몇\s*학점|얼마', str(utterance)) and '학점' not in flat_ and not any(re.sub(r'\s+', '', n) in flat_ for n, _i in named):
        # [12-25 F307] '(26 교육과정으로 바꿔 적용받을 수 있나요?) 그럼 저는 교양 몇 학점이에요?'의 풀이가 앞 질문을 되풀이해 자료에 없다고 답함 — 이번 질문이 말한 요건으로
        quote = str(((((sel.get('slot_quotes') or {}).get('admission_year') or [{}])[0]) or {}).get('quote') or '')
        sel['풀이에서 되돌린 이름'] = {'앞': sel['question_resolved'], '뒤': None}; sel['question_resolved'] = '%s%s' % (quote.strip() + ' 학생 — ' if re.search(r'\d{2}\s*학번\s*$', quote) else '', spelled_text(kg, utterance).strip()); sel['route'] = 'LOOKUP'; sel['nodes'] = nodes = list(dict.fromkeys(i for _n, i in named))
        old = str(((((sel.get('slot_quotes') or {}).get('curriculum_year') or [{}])[0]) or {}).get('quote') or '')
        if old and old not in str(utterance) and quote and (sel.get('slots') or {}).get('admission_year'): sel['slots'].pop('curriculum_year', None); sel['slot_quotes'].pop('curriculum_year', None); sel['적용연도 다시 확정'] = True   # 앞 질문이 물은 교육과정('26 교육과정으로 바꿔 …')은 이 학생의 것이 아님
    if len(named) == 1 and not nodes and not sel.get('courses') and not sel.get('cypher') and sel.get('route') in ('LOOKUP', 'NO_EVIDENCE') and sel.get('질문 대상') not in ('본인 기록', '둘 다') and re.search(re.sub(r'\s+', r'\\s*', named[0][0]) + r'(?:은|는|이|을|를|도)?\s*(?:총|최소한?|적어도|전체|다\s*해서)?\s*(?:이수\s*)?몇\s*학점', spelled_text(kg, utterance)) and _only_asks(spelled_text(kg, utterance), named[0][0]):   # [12-25 F343] '2026년 기준으로 교양 몇 학점이야?'에 아무 항목도 고르지 않음 — 질문이 이름을 말한 요건은 있음
        nodes = [named[0][1]]; sel['nodes'] = nodes; sel['route'] = 'LOOKUP'; first = named[0][1]
    if len(named) == 1:
        label, rid = named[0]; new = None if sel.get('courses') else named_reading(kg, utterance, sel.get('question_resolved'), label, rid, nodes)
        if new:   # ④ [12-25 F260] '전선 몇학점채웠는지'를 전공필수로, '그럼 자선은요?'를 '자선교양'으로 바꿔 읽음 — 질문이 말한 요건으로
            drop = {i for ids in rows_of(kg).values() if rid not in ids for i in ids}; nodes = [rid] + [n for n in nodes if n not in drop and n != rid]; sel['nodes'] = nodes
            sel['풀이에서 되돌린 이름'] = {'앞': sel.get('question_resolved'), '뒤': new}; wrong = [x for x in requirement_table(kg) if x in str(sel.get('question_resolved')) and x not in new]; sel['question_resolved'] = new
            for it in sel.get('물은 것') or []:
                if isinstance(it, dict) and isinstance(it.get('항목'), str):
                    for x in sorted(wrong, key=len, reverse=True): it['항목'] = it['항목'].replace(x, label)
        elif first in requirement_table(kg).values() and rid not in nodes and not front and not _left_out(label, spelled_text(kg, utterance)) and not _narrower(kg, first, label, utterance) and '학점' in said and re.search(r'몇|얼마|최소(?!\s*전공)|합계|궁금|채웠|채운', str(utterance)): front.append(rid)   # ③ '전선은 최소 몇 학점이야?'에 전공 78만 골라 최소전공 전공선택 24를 앞세움
    if re.search(r'필수|꼭|꼮|반드시|무조건|필히', str(utterance)) and re.search(r'들|이수|필수', str(utterance)) and not re.search(r'전공|전필|전선|기초\s*교양|기교|균형|균교|확대|영어|글쓰기|파이썬|인공지능|AI|추천|권장', str(utterance)) and not (re.search(r'\d{2}\s*(?:학번|학년도|년|교육과정)', str(utterance)) and not re.search(r'26\s*(?:학번|학년도|년|교육과정)', str(utterance))) and not sel.get('courses'):   # ⑤ [12-25 F265] 다른 연도의 교육과정을 물은 것은 두고
        rows = rows_of(kg); basic = {i for k in ('기초교양 학점', '미래설계', 'AI융합기초', '열린사고와표현', '글로벌의사소통') for i in rows.get(k) or []}; per_area = [i for i, n in kg.nodes.items() if n['kind'] == '요건' and '영역별' in str(n['attrs'].get('op'))]
        if set(nodes) & basic and not set(nodes) & set(per_area): add += [i for i in per_area if i not in add]
    if add or front: sel['nodes'] = front + [n for n in nodes if n not in front] + add; sel['함께 넣은 요건'] = front + add
    short_gloss(kg, sel, utterance)


def short_gloss(kg, sel, utterance):
    """[12-25 F301] '데통 전선 맞지?'의 풀이가 '전선(선행과목)'이라 선행과목 정보가 없다고 답함 — 질문이 쓴 줄임말에 풀이가 괄호로 다른 뜻을 단 것은 본디 이름으로."""
    from . import short_names
    _n, short, _d, _k = getattr(kg, '_short_names', None) or short_names._build(kg); raw = new = str(sel.get('question_resolved') or '')
    for k, full in short.items():
        if not re.search(_name_pat(k) + r'|(?<![가-힣])%s(?:이야|이에요|이예요|예요|인가|인지|인데|임|이지|이죠|이냐|이니|이라|과목)' % re.escape(k), str(utterance or '')) or full in re.sub(r'\s+', '', raw): continue
        new = re.sub(r'(?<![가-힣])%s\s*\([^()월]{1,24}\)' % re.escape(k), full, new)   # '전기(2월) 졸업'은 줄임말이 아니다
        course = lambda w: any(re.sub(r'\s+', '', c['name']).endswith(re.sub(r'\s+', '', w)) for c in kg.courses.values()) or any(re.sub(r'\s+', '', w) == re.sub(r'\s+', '', str(m.get('언급') if isinstance(m, dict) else m)) for m in sel.get('mentions') or [])
        new = re.sub(r'(?<![가-힣])([가-힣]{2,12})(\s*\(\s*)%s(\s*\))' % re.escape(k), lambda m: m[1] + m[2] + full + m[3] if course(m[1]) else full, new)   # '데이타통신(전선)'의 앞은 과목 이름
    if new != raw: sel['question_resolved'] = new; sel['줄임말 풀이 고침'] = raw


def widen_reading(kg, sel, utterance):
    """[12-25 F266] 우리 학과에 해당하지 않는 규정의 표를 보여 달라는 질문에, 풀이가 질문에 없는 '우리 학과 학생에게 적용되는'을 붙여 목록 대신 해당 없다고만 답함 — 그 말을 뺀다."""
    raw = str(sel.get('question_resolved') or '')
    if re.search(r'적용|해당|우리|저희|컴공|컴퓨터\s*공학|(?<![가-힣])(?:나|내|내가|나는|나도|저|저는|저도|제가)(?![가-힣])', str(utterance or '')): return
    if not any((kg.nodes.get(n) or {}).get('kind') == '규정' and not kg.applies(n) for n in sel.get('nodes') or []): return
    new = re.sub(re.escape(kg.curriculum['짧은 이름']) + r'\s*학생(?:들)?(?:에게|이|한테)?\s*(?:적용되는|해당하는|해당되는)\s*', '', raw)
    if new != raw: sel['question_resolved'] = new; sel['풀이에서 되돌린 이름'] = {'앞': raw, '뒤': new}


def type_rule(kg, sel, utterance):
    """[12-25 F257] '친구가 2023년에 재입학도 했대'에 복학·전과·편입 규정만 골라 재입학 규정이 자료에 없다고 함 — 학생 유형에 걸린 규정을 골랐는데 질문이 말한 유형에는 걸리지 않으면 그 유형의 규정을 더한다."""
    nodes, rel = list(sel.get('nodes') or []), ('적용 대상', '예외 적용 대상')
    linked = {t for n in nodes if (kg.nodes.get(n) or {}).get('kind') == '규정' for r in rel for t in kg.targets(n, r)}
    for t, n in kg.nodes.items() if linked else ():
        if n['kind'] != '학생 유형' or t in linked or len(n['name']) < 3 or not n['name'].endswith('생') or n['name'][:-1] not in str(utterance or '') or re.search(re.escape(n['name'][:-1]) + r'.{0,10}?(?:없|않|아니|안\s*(?:했|하|한))', str(utterance)): continue   # '재입학 없이'·'전과는 안 했고'는 아님
        add = [r for r in kg.sources(t, '예외 적용 대상') if kg.nodes[r]['kind'] == '규정' and r not in nodes]   # 고른 일반 규정의 예외가 따로 있는 유형만
        if 0 < len(add) <= 2: sel['nodes'] = nodes = nodes + add; sel['함께 넣은 학생 유형 규정'] = add


_AMONG = re.compile(r'그\s*중(?:에서)?|이\s*중에서?|거기에?서|[그이]\s*가운데(?:에?서)?')
_KINDS = (('전공필수', r'전공\s*필수|전필'), ('전공선택', r'전공\s*선택|전선'), ('기초교양', r'기초\s*교양'), ('균형교양', r'균형\s*교양|균교'), ('확대교양', r'확대\s*교양|확교'))
_REST = re.compile(r'과목|수업|때|듣는|배우는|거|꺼|것|건|열리는|열리|열려|여는|들어|개설되는|개설|되는|가능한|들을|수|있는|있어|있나|있지|뭐|뭔|무엇|어떤|몇|개|만|에도|도|은|는|이|가|에|인|의|로|을|를|좀|알려|골라|뽑아|남기면|보여|말해|줘|주세요|야|요|적힌|학기|[\s?.,!~]')


_ORDER = ((r'(?:맨\s*)?앞|전자', 0, 2), (r'(?:맨\s*)?뒤|후자', -1, 2), (r'첫\s*번\s*째|첫째|1\s*번\s*째', 0, 0), (r'(?:두|둘)\s*번?\s*째|2\s*번\s*째', 1, 0), (r'(?:세|셋)\s*번?\s*째|3\s*번\s*째', 2, 0), (r'마지막|맨\s*끝', -1, 0))


def _listed_in(kg, text):
    """글에서 과목 이름이 둘 넘게 나온 첫 덩어리(한 문장, 또는 이어진 목록 줄)의 과목들 — 나온 순서대로."""
    lines, blocks = str(text or '').split('\n'), []
    for x in lines:
        if re.match(r'\s*(?:[-*•]|\d+[.)])\s', x): blocks[-1:] = [blocks[-1] + '\n' + x] if blocks and blocks[-1].startswith('- ') else blocks[-1:] + ['- ' + x]
        else: blocks += [s for s in re.split(r'(?<=[다요음됨])\.\s', x) if s.strip()]
    for b in blocks:
        found, left = [], b
        for c in sorted(kg.courses.values(), key=lambda c: -len(c['name'])):
            pat = r'(?<![가-힣A-Za-z0-9])' + r'\s*'.join(map(re.escape, re.sub(r'\s+', '', c['name']))) + r'(?=$|[^가-힣A-Za-z0-9Ⅰ-Ⅻ]|(?:은|는|이|가|을|를|과|와|도|만|의|로|으로|이며|이고|입니다)(?:$|[^가-힣]))'
            m = re.search(pat, left)
            if m: found.append((m.start(), c)); left = re.sub(pat, lambda x: '□' * len(x.group()), left)
        if len(found) > 1: return [c for _i, c in sorted(found, key=lambda x: x[0])]
    return []


def nth(kg, sel, utterance, answers):
    """[12-25 F331] '(해외봉사(1학점)와 현장실습1(3학점)입니다) 뒤에 거는 원래 몇 학년부터 들을 수 있는 거예요?'를 고르기가 앞엣것(해외봉사)으로 읽음 — 순서로 가리킨 과목은 앞 답에 나온 순서로 정한다. 이미 그 과목으로 읽었으면 그대로 둔다."""
    q = str(utterance or '')
    if not answers or sel.get('route') not in ('LOOKUP', 'PERSONAL', 'NO_EVIDENCE', 'CLARIFY'): return
    hit = [(i, only) for pat, i, only in _ORDER if re.search(r'(?<![가-힣0-9])(?:%s)\s*(?:(?:에|엣|의|에\s*있는|에\s*말한|에\s*나온)?\s*(?:거|것|건|게|꺼|걸|과목)(?![가-힣]*(?:말고|빼))|(?:은|는)\s*(?:요)?(?=[\s?.!,]|$))' % pat, q)]
    if len(hit) != 1 or re.search(r'질문|물어|학기|학년도|요건|영역|규정|표', re.sub(r'몇\s*학[년기]\S*', ' ', q)): return
    (i, only), rows = hit[0], _listed_in(kg, answers[-1])
    if len(rows) < 2 or only and len(rows) != only or i >= len(rows): return
    flat = lambda s: re.sub(r'\s+', '', str(s)); course = rows[i]; read = str(sel.get('question_resolved') or '')
    if any(flat(c['name']) in flat(q) for c in kg.courses.values() if len(flat(c['name'])) > 2): return   # 이름을 함께 말했으면 그 이름이 먼저다
    others = [c['name'] for c in rows if c is not course]; code = next(k for k, c in kg.courses.items() if c is course)
    if flat(course['name']) in flat(read) and not any(flat(n) in flat(read) for n in others) and list(sel.get('courses') or []) in ([], [code]): return
    sel['앞 답의 순서로 정한 과목'] = {'앞': read, '과목': course['name']}; sel['courses'] = [code]
    sel['mentions'] = [m for m in sel.get('mentions') or [] if not any(flat(n) in flat(m.get('언급') if isinstance(m, dict) else m) for n in others)] + [{'언급': course['name'], '찾은 곳': '앞 답변'}]
    sel['question_resolved'] = '바로 앞 답에서 말한 과목 가운데 "%s"에 대해 묻는다: %s' % (course['name'], q.strip())


def _practice(kg, a):
    """과목의 실기 칸 값(시간이든 주든) — 없으면 0."""
    v = kg.column_value(kg.courses[a['code']]['id'], 'PRACTICAL_LOAD') if a.get('code') in kg.courses else None
    return (v.get('amount') if isinstance(v, dict) else v) or 0


_SAME_LIST = re.compile(r'(?:도|은|는)\s*(?:그|이|저|거기|여기|같은|위|앞)(?:\s*\S+){0,3}?\s*(?:아니|아냐|아닌|아님|맞|인데|잖|들어가|포함|있지)|왜\s*(?:안|빠|없|빼|제외)|빠졌|빠진\s*거|빠트|안\s*(?:나왔|나와|들어갔|들어가)|없(?:네|는데|던데)')


def left_out(kg, sel, utterance, answers):
    """[12-26 F397] '(2학년 2학기 전공선택 목록) → 고급자료구조도 그 학기 아니에요?'에 학기만 답하고 목록에 없던 까닭(전공필수)을 말하지 않음 — 앞 목록의 과목이 모두 같은데 이 과목만 다른 칸."""
    q = str(utterance or ''); cs = [kg.courses[c] for c in dict.fromkeys(sel.get('courses') or []) if c in kg.courses]
    if len(cs) != 1 or not answers or not _SAME_LIST.search(q) or sel.get('질문 대상') in ('본인 기록', '둘 다') or sel.get('route') != 'LOOKUP': return
    c, rows, odd = cs[0], _listed_in(kg, answers[-1]), []; last = (ord(c['name'][-1]) - 44032) % 28 if '가' <= c['name'][-1] <= '힣' else 0; topic = c['name'] + ('은' if last else '는')
    if len(rows) < 3 or c in rows: return
    val = lambda x, k: x['attrs'].get(k); years = lambda x: set('1234') if str(val(x, 'year')) == '전' else set(str(val(x, 'year') or '').split('.')) - {''}; terms = lambda x: set(re.sub(r'\s', '', str(val(x, 'term') or '')).split(',')) - {''}
    for name, k in (('이수구분', 'classification'), ('영역', 'area')):
        have = {val(r, k) for r in rows}
        if len(have) == 1 and None not in have and val(c, k) != (v := next(iter(have))): odd.append('%s: 목록의 과목은 모두 %s, %s %s' % (name, v, topic, val(c, k) or '없음'))
    say = lambda s, w: '·'.join(x + w if x.isdigit() else x for x in sorted(s))
    for name, f, w in (('개설 학년', years, '학년'), ('개설 학기', terms, '학기')):
        both = set.intersection(*(f(r) for r in rows))
        if both and f(c) and not both & f(c): odd.append('%s: 목록의 과목은 모두 %s, %s %s' % (name, say(both, w), topic, say(f(c), w)))
    if all(_practice(kg, r['attrs']) for r in rows) and not _practice(kg, c['attrs']): odd.append('실기: 목록의 과목은 모두 있음, %s 없음' % topic)
    if odd: sel['앞 목록과 다른 점'] = {'계산': '앞 답의 목록에 %s 없는 까닭' % (c['name'] + ('이' if last else '가')), '답': odd}


def _spots(kg, text):
    """글에 나온 과목 이름의 자리 전부 — (시작, 끝, 과목), 나온 순서대로. 긴 이름을 먼저 찾아 그 안의 짧은 이름은 세지 않는다."""
    out, flat = [], re.sub(r'\s+', '', text)
    for c in sorted((c for c in kg.courses.values() if re.sub(r'\s+', '', c['name']) in flat), key=lambda c: -len(c['name'])):
        pat = r'(?<![가-힣A-Za-z0-9])' + r'\s*'.join(map(re.escape, re.sub(r'\s+', '', c['name']))) + r'(?=$|[^가-힣A-Za-z0-9Ⅰ-Ⅻ]|(?:은|는|이|가|을|를|과|와|도|만|의|로|으로|이며|이고|입니다)(?:$|[^가-힣]))'
        hit = [(m.start(), m.end(), c) for m in re.finditer(pat, text)]
        if hit: out += hit; text = re.sub(pat, lambda x: '□' * len(x.group()), text)
    return sorted(out, key=lambda x: x[0])


_ONE = r'(?:[A-Z]{2,4}\d{4}\s*)?■(?:\s*\([^()]*\))?'   # 과목 이름 하나(앞뒤 학수번호·괄호 속 학기까지)
_ABOUT = re.compile(r'(?P<ns>%s(?:(?:\s*(?:,|·|/|및|그리고|또는|와|과|이랑|랑|하고)\s*)*%s)*)\s*(?:등(?:의\s*과목)?|과목(?:들)?|교과목)?\s*\)?\s*(?:은|는|도)(?![가-힣])' % (_ONE, _ONE))
_NOT_IN = re.compile(r'(?:(?:과목|대상|조건|목록|영역|요건|범위|경우|것|건|거|필수|선택|교양|전공)(?:은|는|이|가|도)?\s*(?:아닙니다|아니에요|아니예요)|(?:해당|포함|속|열리|개설|편성|배정|운영)(?:하|되|(?:돼|되어)\s*있)?지(?:는|도)?\s*않(?:습니다|아요|았습니다)|제외(?:\S{0,2}(?:됩니다|되었습니다|됐습니다|했습니다|입니다))?|빠(?:집니다|졌습니다))[\s.)\]"\'”’*]*$')
_NOT_CREDIT = re.compile(r'(?:학점|합계|합산|계산|평점|성적|집계|총계)\S{0,3}\s*(?:요건|기준|계산|합계)?\S{0,2}\s*$')   # '이수학점에 포함되지 않습니다'는 과목을 뺀 말이 아니다
_TOPIC = re.compile(r'\s*((?:\S+\s+){0,4}?\S*(?<![에서로만지하되리있없듣받맞르루우])(?:은|는))\s')   # 절 앞쪽의 주어('열리는'·'목록에는' 꼴은 아님)
_THOSE = re.compile(r'(?:^|\s)(?:이|그|해당|위)\s*(?:(?:두|세|네|\d+)\s*(?:개\s*)?)?(?:과목|교과목|것)\S*$|^이들?(?:은|는)$')   # 앞에 말한 과목을 다시 가리키는 주어


def _denied(raw, spots):
    """[12-26 F523] '참고로 A, B는 하계와 동계 모두 편성되므로 여름에만 열리는 과목은 아닙니다' — 앞 답이 대상이 아니라고 밝힌 과목(부정으로 끝나는 문장의 주어로만 나온 것)의 이름. '나머지 A, B는 …'처럼 넣었는지 뺐는지 말하지 않은 과목이 있으면 None."""
    names, places, out, unsure, at = {c['name'] for _i, _j, c in spots}, {}, set(), set(), 0
    for line in raw.split('\n'):
        cuts = [0] + [m.end() for m in re.finditer(r'(?<=[다요음됨])\.\s+', line)] + [len(line)]
        for a, b in zip(cuts, cuts[1:]):
            s, here = line[a:b], [(i - at - a, j - at - a, c['name']) for i, j, c in spots if at + a <= i < at + b]
            if not here: continue
            for _i, _j, n in here: places.setdefault(n, set()).add(at + a)
            left = s.find('나머지'); unsure |= {(n, at + a) for i, _j, n in here if 0 <= left < i}
            end = _NOT_IN.search(s)
            if not end or _NOT_CREDIT.search(s[:end.start()]): continue
            text, last = '', 0
            for i, j, _n in here: text += s[last:i] + '■'; last = j
            text = re.sub(r'[*`\'"‘’“”「」]', '', text + s[last:]); said = list(_ABOUT.finditer(text))
            own = _TOPIC.match(text[said[-1].end():].rsplit(',', 1)[1]) if said and ',' in text[said[-1].end():] else None
            if not said or own and not _THOSE.search(own[1]): continue   # '…에만 가능하며, 1학년은 포함되지 않습니다'의 부정은 과목이 아니라 1학년
            first = text[:said[-1].start()].count('■'); out |= {(n, at + a) for _i, _j, n in here[first:first + said[-1]['ns'].count('■')]}
        at += len(line) + 1
    only = lambda marked: {n for n in names if places.get(n) and all((n, p) in marked for p in places[n])}   # 다른 문장에도 나온 과목은 남긴다
    gone = only(out)
    if gone == names: return set()   # 앞 답이 말한 과목이 모두 그 부정의 주어면 그 과목들이 이야기의 대상이다
    return None if only(unsure) - gone and only(unsure) != names else gone


def among(kg, sel, utterance, answers, asked=()):
    """[12-25 F256] '그중에 확대교양은?'·'거기서 1학기에도 가능한 것만 남기면?': 앞 답에 나온 과목을 이수구분·영역·학년·학기·학점으로 거른 것(값은 편성표). 다른 조건이 섞인 질문에는 붙이지 않는다."""
    q = str(utterance or '')
    bare = not _AMONG.search(q) and bool(re.match(r'\s*(?:(?:그럼|그러면|그리고|아)\s+)*[1-4]\s*학년', q)) and len(re.sub(r'\s', '', q)) <= 16   # [12-25 F296] '3학년때 듣는건 뭐뭐임'
    if not answers or not (_AMONG.search(q) or bare) or sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE', 'CLARIFY'): return
    text, found = str(answers[-1]), []; flat = re.sub(r'\s+', '', text)
    for c in sorted((c for c in kg.courses.values() if re.sub(r'\s+', '', c['name']) in flat), key=lambda c: -len(c['name'])):
        pat = r'(?<![가-힣A-Za-z0-9])' + r'\s*'.join(map(re.escape, re.sub(r'\s+', '', c['name']))) + r'(?=$|[^가-힣A-Za-z0-9Ⅰ-Ⅻ]|(?:은|는|이|가|을|를|과|와|도|만|의|로|으로|이며|이고|입니다)(?:$|[^가-힣]))'
        m = re.search(pat, text)
        if m: found.append((m.start(), c)); text = re.sub(pat, lambda x: '□' * len(x.group()), text)
    spots = _spots(kg, str(answers[-1])); denied = _denied(str(answers[-1]), spots)
    if denied is None: return
    if denied:
        head = str(answers[-1])[spots[0][0]:]; head = head[:next((m.end() for m in re.finditer(r'(?<=[다요음됨])\.(?:\s|$)|\n', head)), len(head))]; first = {c['name'] for i, _j, c in spots if i < spots[0][0] + len(head)}
        told = {c['name'] for c in _courses_in(kg, asked[-1] if asked else '')}
        if denied & first or denied & told: denied = set()
    raw, out, after = str(answers[-1]), [c for _i, c in found if c['name'] in denied], None   # [12-26 F523] [12-25 F285] '자료구조를 제외하면 컴퓨터구조와 운영체제가 남습니다' — 앞 답이 뺀 과목은 대상이 아니다
    for i, c in sorted(found, key=lambda x: -x[0]):
        if c in out: continue
        rest = raw[i + len(c['name']):]
        if re.match(r'[^.,\n]{0,12}?(?:아닙니다|아니라|아니고|해당하지\s*않|해당되지\s*않)', rest): return   # 어느 것이 아니라는 말인지 가릴 수 없다
        if re.match(r'[^.,\n]{0,8}?(?:제외|빼면|빼고|뺀|말고)', rest) or after and after[1] in out and re.fullmatch(r'(?:\([^)]*\))?\s*(?:[,·/]|와|과|및|그리고|이랑|랑|하고)?\s*', raw[i + len(c['name']):after[0]]): out.append(c)
        after = (i, c)
    whole = [c for _i, c in sorted(found, key=lambda x: x[0])]
    found, left, tests = [c for c in whole if c not in out], _AMONG.sub(' ', q), []
    if len(found) < 2 or bare and (len(found) < 4 or {c['attrs'].get('classification') for c in found} != {'전공필수'}): return
    if bare: left = re.sub(r'때|듣는|배우는|들어야|하는|해|되|임|그럼|그러면|그리고', ' ', left)
    def take(pat, name, test):
        nonlocal left
        m = re.search(pat, left)
        if m: tests.append((name(m), test(m))); left = left[:m.start()] + ' ' + left[m.end():]
    terms = lambda a: re.sub(r'\s+', '', str(a.get('term') or '')).split(',')
    for k, pat in _KINDS: take(pat, lambda m, k=k: k, lambda m, k=k: lambda a: a.get('classification') == k)
    for area in sorted({str(c['attrs'].get('area') or '') for c in kg.courses.values()} - {''}, key=len, reverse=True): take(r'\s*'.join(map(re.escape, area)), lambda m, area=area: area, lambda m, area=area: lambda a: a.get('area') == area)
    take(r'([12])\s*학기에?만|학기\S?\s*([12])\s*로?만', lambda m: '%s학기에만 열리는 것' % (m[1] or m[2]), lambda m: lambda a, t=(m[1] or m[2]): terms(a) == [t])
    take(r'([12])\s*학기', lambda m: '%s학기에 열리는 것' % m[1], lambda m: lambda a, t=m[1]: t in terms(a))
    take(r'하계|여름|동계|겨울', lambda m: {'여름': '하계', '겨울': '동계'}.get(m[0], m[0]) + ' 계절학기에 열리는 것', lambda m: lambda a, t={'여름': '하계', '겨울': '동계'}.get(m[0], m[0]): t in str(a.get('term') or ''))
    if re.search(r'[1-4]\s*학년', left) and not all(c['attrs'].get('year') for c in found): return   # 교양 과목표에는 학년 칸이 없다
    take(r'([1-4])\s*학년', lambda m: '%s학년 편성' % m[1], lambda m: lambda a, y=m[1]: str(a.get('year')) == '전' or y in str(a.get('year') or '').split('.'))
    take(r'(\d)\s*학점(?:짜리)?', lambda m: '%s학점' % m[1], lambda m: lambda a, n=int(m[1]): a.get('credits') == n)
    take(r'(?:실습|실기)\s*(?:시간|시수|수업)?\s*(?:이|가|도)?\s*(?:있는|있던|들어\s*있는|들어간|포함된|하는)', lambda m: '실기가 있는 것', lambda m: lambda a: bool(_practice(kg, a)))   # [12-26 F397]
    take(r'(?:실습|실기)\s*(?:시간|시수|수업)?\s*(?:이|가|은|는)?\s*(?:없는|안\s*하는)', lambda m: '실기가 없는 것', lambda m: lambda a: not _practice(kg, a))
    if not tests or _REST.sub('', left): return
    if denied and not any(all(t(c['attrs']) for _n, t in tests) for c in found) and any(all(t(c['attrs']) for _n, t in tests) for c in out):   # '그중에 겨울에도 열리는 건?' — 앞 답이 뺀 과목 쪽을 묻는 말
        out = [c for c in out if c['name'] not in denied]; found = [c for c in whole if c not in out]
    got = [c for c in found if all(t(c['attrs']) for _n, t in tests)]; what = ', '.join(n for n, _t in tests)
    if bare and not any(str(c['attrs'].get('year')) != '전' for c in got): return   # 앞 목록에 그 학년의 과목이 없으면 그 학년의 과목을 새로 묻는 것
    kinds = [n for n, _t in tests if n in dict(_KINDS) or n in {str(c['attrs'].get('area') or '') for c in kg.courses.values()}]
    if kinds and (not got and not (_AMONG.search(q) and all(str(c['attrs'].get('classification')).startswith('전공') for c in found) and all(k in ('전공필수', '전공선택') for k in kinds)) or any(re.search(re.escape(k) + r'(?:은|는|이|에서)?[\s*:(]*(?:최소|총|합계)?\s*(?:\d{2}|[6-9])\s*학점', raw) for k in kinds)): return   # 앞 답이 그 이름을 요건으로 말했으면('균형교양 12학점') 요건을 묻는 것
    sel['앞 답의 과목'] = {'계산': '앞 답에 나온 과목 %d개 가운데 %s' % (len(found), what), '답': '%s — %d과목, 합 %g학점' % (', '.join(c['name'] for c in got), len(got), sum(c['attrs'].get('credits') or 0 for c in got)) if got else '없음'}
    sel['앞 답의 과목 거르기'] = {'앞': {k: sel[k] for k in ('question_resolved', 'list_courses') if k in sel}, '과목': [c['id'] for c in got], '뺀 과목': [c['id'] for c in out if c['name'] in denied], '이름으로 거름': bool(kinds)}
    sel['question_resolved'] = '앞 답에 나온 과목 가운데 %s을 묻는다' % (what if what.endswith('것') else what + '인 것')
    if sel.get('list_courses') is True: sel['list_courses'] = False   # 그 영역의 과목 전체를 늘어놓지 않게


def _row_courses(kg, res):
    """조회 결과의 행마다 가리킨 과목 항목(학수번호는 겹치는 과목이 있어 쓰지 않음) — 행마다 과목이 하나씩이 아니거나 일부만 받은 결과면 None."""
    rows = [[i for i in ids if (kg.nodes.get(i) or {}).get('kind') == '과목'] for ids in res.get('노드') or []]
    return [r[0] for r in rows] if rows and all(len(r) == 1 for r in rows) and len(rows) == res.get('결과 수') == len(res.get('결과') or []) and not any(res.get(k) for k in ('오류', '경고', '제한', '잘림', '끊김')) else None


def among_rows(kg, sel, res):
    """[12-26 F524] '(4학년 2학기에 듣는 전공) → 그중에 전필은?'의 풀이를 '앞 답에 나온 과목 가운데 전공필수인 것'으로 바꾸자, 작성이 4학년 2학기를 놓치고 전공필수 9과목을 모두 답함 — 이수구분·영역 이름으로 거를 때 조회가 이미 같은 과목만 찾았으면 모델이 읽은 대로 되돌린다.
    앞 답이 뺀 과목만 덜면 같아지는 조회는 그 행을 뺀다[F523]. (조회 결과, 다시 펼쳐야 하는지)를 돌려준다."""
    mine = sel.get('앞 답의 과목 거르기'); rows = _row_courses(kg, res) if mine and isinstance(res, dict) else None
    if not rows or res.get('앞 답이 뺀 과목') or sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE', 'CLARIFY'): return res, False
    if set(rows) == set(mine['과목']):
        if not mine['이름으로 거름']: return res, False   # 학기·학점으로 거른 것은 그 이름의 과목 전체가 함께 가지 않는다
        sel.update(mine['앞']); mine['조회와 같음'] = sel.pop('앞 답의 과목'); return res, True
    keep = [i for i, c in enumerate(rows) if c not in mine['뺀 과목']]
    if not keep or {rows[i] for i in keep} != set(mine['과목']) or any(res.get(k) for k in ('한 값만 인쇄된 행', '값이 같은 좁힌 결과', '고른 표의 과목만')): return res, False
    cut = dict(res, **{'결과': [res['결과'][i] for i in keep], '노드': [res['노드'][i] for i in keep], '결과 수': len(keep), '앞 답이 뺀 과목': [c for c in rows if c in mine['뺀 과목']]})
    if res.get('전체 과목코드'): cut['전체 과목코드'] = [kg.nodes[rows[i]]['attrs']['code'] for i in keep]
    if sel.get('cypher_meaning'): sel['cypher_meaning'] += ' — 앞 답에 나온 과목만'
    return cut, False


_SHAPE = re.compile(r'\(\s*([A-Za-z_가-힣][\w가-힣]*)?\s*(?::[^(){}]*?)?\s*(\{[^{}]*\})?\s*\)')   # 조회문의 항목 꼴 — (이름:종류 {속성})


def table_shown(kg, note, sel):
    """[12-26 F526] '(핵심역량과 전공능력 연계표) → 글로벌 역량은요?'의 조회가 표의 칸을 속성으로 읽으려다 실패하자, 그 표가 근거에 있는데도 '실패' 알림을 따라 자료에 근거가 없다고 답함.
    표의 행은 그래프 속성이 아니라 근거와 계산으로만 가므로, 표 항목만 id로 집은 조회가 실패했고 프로그램이 그 표를 이미 행마다 풀어 계산에 넣었으면 알림을 주지 않는다(끊긴 조회는 무엇까지 보려 했는지 알 수 없어 그대로)."""
    got, q = note.get('그래프 조회'), str(sel.get('cypher') or '')
    if not isinstance(got, dict) or '실패' not in got or sel.get('cypher_blocked') or sel.get('cypher_broken') or re.search(r'\)\s*<?-\s*[\[\-]|\]\s*-\s*>?\s*\(', q): return note   # 관계를 따라간 조회는 표만 본 것이 아니다
    shapes = _SHAPE.findall(q); held = {v: i for v, m in shapes for i in re.findall(r'\bid\s*:\s*[\'"]([^\'"]+)[\'"]', m)}
    held.update(re.findall(r'([A-Za-z_가-힣][\w가-힣]*)\.id\s*=\s*[\'"]([^\'"]+)[\'"]', q))
    if not shapes or any(v not in held for v, _m in shapes): return note
    read = {c.get('항목') for c in note.get('계산') or [] if isinstance(c, dict) and any(k.startswith('행마다') for k in c)}   # 프로그램이 표를 행마다 풀어 둔 것
    return {k: v for k, v in note.items() if k != '그래프 조회'} if {kg.name(n) for n in held.values()} <= read else note


_BY_YEAR = re.compile(r'[1-4]\s+IN\s+[A-Za-z_]\w*\.`?편성학년|편성학년`?\s*(?:=|CONTAINS)\s*\[?\s*[1-4]|편성학년`?\s*(?:WHERE\s+)?\w*\s*(?:=|IN)\s*\[?\s*[1-4]', re.I)
_ANY = '전학년 과목'   # 편성표 학년 칸이 '전'인 과목(심층상담) — 학년을 정하지 않아 어느 학년의 목록에도 걸린다


def _any_note(cs):
    """전학년 과목들의 개설 학기까지 적은 풀이."""
    terms = '·'.join(sorted({t for c in cs for t in str(c['attrs'].get('term') or '').split(',') if t}))
    return "편성표 학년 칸이 '전' — 학년을 정하지 않고 %s학기에 신청 가능" % terms if re.fullmatch(r'[12](?:·[12])*', terms) else "편성표 학년 칸이 '전' — 학년을 정하지 않음"


def any_year(kg, note, sel):
    """[12-27 F569] '3학년 1학기 전필만 뽑아줘'에 그 학기에 배정된 4과목과 전학년 과목인 심층상담을 한데 세어 '5과목'이라고만 답함 — 학년으로 거른 조회는 학년 칸이 '전'인 과목을 모든 학년에 넣는다.
    그 학년에 배정된 과목과 전학년 과목이 함께 나온 결과는 둘을 나누어 적고, 수는 한 칸에 두 가지로 적는다(작성이 하나만 옮겨 전학년 과목을 빠뜨리지 않게 그 이름도 넣음). 개수만 돌려준 조회는 센 값은 그대로 두고 그 안의 전학년 과목과 뺀 수를 함께 적는다."""
    got = note.get('그래프 조회'); ran = str((sel.get('cypher_result') or {}).get('쿼리') or sel.get('cypher') or '')
    if not isinstance(got, dict) or '실패' in got or got.get('일부만') or not _BY_YEAR.search(ran): return note
    codes = lambda rows: [r.get('학수번호') if isinstance(r, dict) else None for r in rows]; every = lambda c: str(kg.courses[c]['attrs'].get('year')) == '전'
    rows, held = got.get('결과'), got.get('결과 값에 든 과목')
    if isinstance(rows, list) and rows and all(c in kg.courses for c in codes(rows)) and got.get('결과 수') == len(rows):
        free = [r for r in rows if every(r['학수번호'])]; own = [r for r in rows if not every(r['학수번호'])]
        if not free or not own: return note
        only = [o for o in got.get('칸에 그 값 하나만 인쇄된 행만 볼 때') or [] if set(codes(o.get('결과') or [])) != set(codes(own))]   # 전학년 과목만 빠진 좁힌 결과는 새 결과와 같음
        out, named = {}, _ANY + ('인 ' + ', '.join(r['과목명'] for r in free) if len(free) <= 3 and all(r.get('과목명') for r in free) else '')
        for k, v in got.items():
            if k in ('결과의 학년·학기 칸', '칸에 그 값 하나만 인쇄된 행만 볼 때') and not only: continue
            out[k] = '%d과목(%s까지 %d과목)' % (len(own), named, len(rows)) if k == '결과 수' else own if k == '결과' else only if k == '칸에 그 값 하나만 인쇄된 행만 볼 때' else v
            if k == '결과': out['%s(%s, 위 결과에 넣지 않고 따로 적음)' % (_ANY, _any_note([kg.courses[r['학수번호']] for r in free]))] = free
        return dict(note, **{'그래프 조회': out})
    if re.search(r'\bRETURN\b[^;]*\b(?:sum|max|min|avg)\s*\(', ran, re.I) or not re.search(r'\bcount\s*\(', ran, re.I): return note   # [12-27 F569] 개수가 아닌 집계(합·최댓값)는 과목 수와 우연히 같아도 그대로
    if isinstance(held, list) and held and isinstance(rows, list) and len(rows) == 1 and isinstance(rows[0], dict) and all(c in kg.courses for c in codes(held)) and [v for v in rows[0].values()] == [len(held)]:
        free = [kg.courses[c] for c in codes(held) if every(c)]
        if free and len(free) < len(held): return dict(note, **{'그래프 조회': dict(got, **{'그 가운데 %s(%s)' % (_ANY, _any_note(free)): [c['name'] for c in free], _ANY + '을 빼고 센 수': len(held) - len(free)})})
    return note


_MOST = re.compile(r'(?:가장|제일|젤|더)\s*(?:\S+\s+){0,2}?(?:많|적(?!힌|혀|용|합|절|성)|몰|집중|쏠)|최다|몰[려리린]|몰빵|집중[되돼]|쏠[려리린]')
_HOW_MANY = re.compile(r'몇\s*(?:개|과목|가지|갠)|개수|갯수|과목\s*수(?![정강])')
_TAKE = re.compile(r'듣|들[어으을]|수강|이수|필요|채[우워]|(?:개|과목|가지)\s*까지')   # [12-27 F570]
_EACH_TERM = re.compile(r'(?:학기|학년)\s*(?:별|마다|당)|(?:각|매)\s*(?:학기|학년)')
_WHICH = re.compile(r'언제|어디|(?:어느|어떤|무슨|몇|많은|적은|몰린|몰려\s*있는|쏠린|집중된)\s*(?:학년|학기|때|쪽|곳|시기)|(?:열리|편성되|편성된|개설되|개설된|듣|배정된)\S*\s*(?:학년|학기|때|시기)')
_NOT_PLAIN = re.compile(r'학점|실기|실습|이론|시수|시간|능력|역량|로드맵|※|\*|표시|영어|영문|배분|교양|기교|균교|확교|교필|계절|(?:안|못)\s*들|들은|들었|남은|남았|빼고|말고|제외|아닌|체계도|신설|새로\s*(?:생|열)|작년|지난\s*해|내년|후년')   # [12-27 F570]
_PLAN_COLS = {'편성학년', '편성학기', '편성표기', '이수구분', '구분', '이름', '학수번호'}
_PLAN_WORD = re.compile(r'(?:전공|전필|전선|필수|선택|과목|수업|강의|학년|학기|학번|가장|제일|많|적게|적은|적이|편성|개설|배정|배치|열리|열려|언제|어느|어떤|무엇|무슨|어디|개수|갯수|비교|가운데|시기|묻|질문|알려|컴퓨터공학과|컴공|단일전공|교육과정|기준|학생|본인|이수|해당|대한|대해|모두|전체|있|되어|된|하는|듣|들어|수강|집중|몰려|몰린|쏠|정규|각각|부터|까지|몇|씩|마다|종류|구분)[가-힣]*'
                        r'|(?:이|그|의|것|지|수|개|한|때|중|더|덜|각|총|쪽|별|순|와|과|및|또는)(?:이|가|은|는|을|를|의|에|인지|로|도|에서)?')   # 고르기가 고쳐 쓴 풀이가 편성표의 칸만 말하는지 보는 말
_MY_YEAR = re.compile(r'[1-4]\s*학년\s*(?:인데|이에요|예요|이야|입니다|이고|생|재학|이라|학생|이며)')


def _plan_counts(kg, kind):
    """전공 과목(kind가 있으면 그 이수구분)의 편성표 학년·학기 칸 → ({(학년, 학기): [과목]}, [전학년 과목]). 읽지 못하는 칸이 있으면 None."""
    at, free = {}, []
    for c in kg.courses.values():
        a = c['attrs']
        if a.get('part') != '전공' or kind and a.get('classification') != kind: continue
        y, terms = str(a.get('year') or ''), _TERMS.get(re.sub(r'\s+', '', str(a.get('term') or '')))
        if not terms or not re.fullmatch(r'전|[1-4](?:\.[1-4])*', y): return None
        if y == '전': free.append(c); continue
        for k in y.split('.'):
            for t in dict.fromkeys('계절학기' if '계절' in t else t for t in terms): at.setdefault((k, t), []).append(c)
    return at, free


_MOST_TAKEN = re.compile(r'(?:가장|제일|젤)\s*(?:많이|적게)\s*(?:듣|들[어을으]|수강|이수)')   # '전선은 몇 학년에 제일 많이 듣게 배정돼 있어요?'는 학점 배분표가 답
_WHOLE_BEFORE = lambda t: bool(re.search(r'말고|빼고|제외|아니라|아닌', t) or re.search(r'전공', re.sub(r'전공\s*(?:필수|선택)', ' ', t)))   # 앞 질문이 전공 전체를 말했으면 이수구분을 이어 받지 않음
_OFFERED = re.compile(r'열[리려린렸]|편성|개설|배정')   # [12-27 F582]


def by_term(kg, note, sel, asked_before=''):
    """[12-27 F570] '전필이 제일 몰려 있는 학기는 언제임?'에 학기마다 과목을 눈으로 세다 '3학년 2학기: 2개'라고 쓰고 셋을 늘어놓음 — 학년·학기마다의 과목 수, 가장 많은·적은 학기는 편성표에서 프로그램이 세어 준다.
    전공 과목(이수구분까지만 좁힌 것)의 수를 학년·학기로 묻는 질문만(고르기의 풀이가 편성표의 칸 말고 다른 조건을 말하면 넣지 않음). 전학년 과목은 따로 센다. 이 값이 물은 것이면 실패한 조회의 알림은 주지 않는다(F526과 같은 원칙)."""
    q, read, got, cy = str(note.get('질문') or ''), str(note.get('질문 풀이') or ''), note.get('그래프 조회'), str(sel.get('cypher') or '')
    text = q if _MOST.search(q) or _HOW_MANY.search(q) else read if len(re.sub(r'\s', '', q)) <= 12 else ''; most = bool(_MOST.search(text)); each = bool(_EACH_TERM.search(q))
    index = [n for n in sel.get('nodes') or [] if n in kg.nodes and any(re.fullmatch(r'[1-4]학년 [12]학기', str(r.get('label') or '')) for r in kg.nodes[n].get('member_rows') or [])]
    if sel.get('route') not in ('LOOKUP', 'PERSONAL', 'NO_EVIDENCE') or sel.get('cypher_blocked') or not (most and _WHICH.search(text) or _HOW_MANY.search(text)) or _NOT_PLAIN.search(q) or _NOT_PLAIN.search(read) or not (index or '편성학' in cy) or not re.search(r'전공|전필|전선', q + read): return note
    if not all(_PLAN_WORD.fullmatch(w) for w in re.findall(r'[가-힣A-Za-z]+', read)): return note   # '3학년 전공 가운데 팀 프로젝트가 있는 과목 수'처럼 편성표의 칸에 없는 조건
    ids = re.findall(r'\bid\s*(?::|=)\s*[\'"]([^\'"]+)[\'"]', cy)
    if set(re.findall(r'\.\s*`?([가-힣][\w가-힣]*)', cy)) - _PLAN_COLS or any(i not in index and kg.nodes.get(i, {}).get('name') not in ('전공', '전공필수', '전공선택') for i in ids): return note   # 다른 조건으로 좁힌 조회([12-27 F582] 학년·학기 색인 그 자체를 부른 것은 아님)
    kinds = [[k for k, w in _KINDS[:2] if re.search(w, t)] for t in (q, read)]; kinds = kinds[0] or kinds[1]
    if len(kinds) > 1 or kinds and set(re.findall(r'전공(?:필수|선택)', cy)) - set(kinds): return note
    kind = kinds[0] if kinds else None; carried = None
    if most and not kind and not re.search(r'전공|교양|과목|수업|강의', q):   # [12-27 F582] '(전필 총 몇과목이야) 젤 많이 몰려있는 학기는 언제' — 무엇인지 말하지 않은 질문은 앞 질문의 이수구분을 이어 받음
        was = [] if _WHOLE_BEFORE(str(asked_before)) else [k for k, w in _KINDS[:2] if re.search(w, str(asked_before))]; kind = carried = was[0] if len(was) == 1 else None
    by_grade = '학년' in q and not re.search(r'학기|(?<!\d)[1-4]\s*-\s*[12]', q)
    # 전공 전체의 '가장 많은 학기'는 학점 배분표와 답이 다르고, 듣는(들을) 수가 편성된 수와 같은 것은 모두 들어야 하는 전공필수뿐이며, 다른 해의 교육과정은 이 편성표가 아니다
    # [12-27 F582] 전공 전체라도 학년끼리 견주면 과목 수로 답할 말이고('전공과목 제일 적은 학년은?'), 열리는 수를 물은 것은 뒤에 '몰아 들으려고'가 붙어도 편성된 수가 답이다('전선 젤 많이 열리는 학년이 언제에요')
    if most and not kind and not (by_grade and '과목' in q + read) or kind != '전공필수' and _TAKE.search(q) and not (kind and _OFFERED.search(q) and not _MOST_TAKEN.search(q)) or co.basis(kg, sel)['kind'] != 'current' or set(re.findall(r'(20\d\d)\s*(?:년|학년도)', q + ' ' + read)) - {str(kg.curriculum['연도'])}: return note   # [12-27 F570]
    plan = _plan_counts(kg, kind)
    if not plan: return note
    at, free = plan; span = re.search(r'([1-4])\s*학년?\s*(?:부터|에서|~|-)\s*([1-4])\s*학년', q); of = lambda t: set(re.findall(r'(?<![\d.\-])([1-4])\s*(?:학년|-\s*[12](?![\d.\-]))', _MY_YEAR.sub(' ', t)))   # '4학년인데'는 학생의 학년
    years = sorted(set(map(str, range(int(span[1]), int(span[2]) + 1))) if span else of(q) or ({} if most else of(read))); said = set(re.findall(r'([12])\s*학기', q) + re.findall(r'(?<![\d.\-])[1-4]\s*-\s*([12])(?![\d.\-])', q)); failed = not isinstance(got, dict) or '실패' in got
    if most and not years and len(said) == 2 and '학년' not in q or not most and (not years and not each or (said or re.search(r'[12]\s*학기', read)) and not failed): return note   # '1학기랑 2학기 중 어디가 더 많이'는 학년을 나누지 않은 수를 물은 것
    terms = [t for t in ('1학기', '2학기') if len(said) != 1 or t[0] in said]; ys = years or sorted({y for y, _t in at} | set('1234')); free_in = lambda t: [c for c in free if t in _TERMS.get(re.sub(r'\s+', '', str(c['attrs'].get('term') or '')), [])]
    count = lambda own, more: '%d과목' % len(own) + ('(%s까지 %d과목)' % (_ANY, len(own) + len(more)) if more else ''); show = lambda own, more: count(own, more) + (': ' + ', '.join(c['name'] for c in own) if kind and own else '')
    row = {'계산': '학년·학기마다 편성된 %s 과목 수(편성표에서 셈)' % (kind or '전공')}; name = lambda k: '%s학년 %s' % k if isinstance(k, tuple) else '%s학년' % k
    whole = {y: list({c['id']: c for (a, _t), v in at.items() if a == y for c in v}.values()) for y in ys}
    grades = '학년' in q and len(years) != 1 and not re.search(r'학기|(?<!\d)[1-4]\s*-\s*[12]', q)   # 학년끼리 견주거나 학년별로 세는 질문
    cells = whole if grades else {(y, t): at.get((y, t), []) for y in ys for t in terms}; more = lambda k: free if grades else free_in(k[1])
    if grades and kind != '전공필수':   # [12-27 F582] 여러 학년에 편성된 과목(현장실습류)은 학년마다 들어가므로 나누어 적음
        shared = lambda own: [c for c in own if '.' in str(c['attrs'].get('year'))]; plain = count
        count = lambda own, more: plain(own, more) + (' = 그 학년에만 편성된 %d + 여러 학년에 편성된 %d' % (len(own) - len(shared(own)), len(shared(own))) if shared(own) else '')
    row['학년마다' if grades else '학기마다'] = {name(k): show(v, more(k)) for k, v in cells.items()}
    if not grades and any((y, '계절학기') in at for y in ys) and not said: row['계절학기'] = {'%s학년' % y: show(at.get((y, '계절학기'), []), free_in('계절학기')) for y in ys if (y, '계절학기') in at}
    if most:
        low = bool(re.search(r'적|덜', text)); size = {k: len(v) for k, v in cells.items()}; unit = '학년' if grades else '학기'
        def best(n):
            hit = [k for k in size if size[k] == n]; return '%s — %s%s' % (', '.join(map(name, hit)), '각 ' if len(hit) > 1 else '', count(cells[hit[0]], more(hit[0])))
        row['가장 %s %s' % ('적은' if low else '많은', unit)] = best((min if low else max)(size.values()))
        if low and not min(size.values()) and any(size.values()): row['과목이 있는 %s 가운데 가장 적은 %s' % (unit, unit)] = best(min(v for v in size.values() if v))
    elif not said and not grades: row['학년 전체(여러 학기에 걸친 과목은 한 번만 셈)'] = {name(y): count(v, free) for y, v in whole.items()}
    if free: row[_ANY] = '%s(%s, 위 수에 넣지 않고 따로 적음)' % (', '.join(c['name'] for c in free), _any_note(free))
    out = dict(note, **{'계산': [row] + list(note.get('계산') or [])})
    if isinstance(got, dict) and ('실패' in got and not sel.get('cypher_broken') or most and kind and kind not in cy and not any(isinstance(r, dict) and r.get('학수번호') for r in got.get('결과') or [])): out.pop('그래프 조회')   # [12-27 F582] 물은 이수구분으로 거르지 않고 센 값만 돌려준 조회('전선 젤 많이'에 전공 전체 3학년 12과목)
    if carried: out['질문 풀이'] = '%s — 앞 질문에 이어 %s 과목을 물은 것' % (read, carried)
    return out


_ENTERED = re.compile(r'(?<![편재])입학(?=\s*(?:했|한(?![테다])|하고|해서|하여|이에요|예요|이야|이고|이라|인데|입니다|생|$|[,.]))|신입(?:생|학)|새내기|(?:학번|년도?|올해|작년|이번)(?:으로|에)?\s*(?:\S+\s+){0,2}?들어(?:왔|온|와서)')
_OTHER_WAY = re.compile(r'[2-4]\s*학년\s*(?:으로|에)\s*(?:들어|입학|왔|온|오)|(?:다른|타)\s*(?:학교|대학|학과|과)\s*(?:에서|에\s*다니|다니|였|이었|출신)|타대|타과|전적\s*대|전문대|옮[겨긴길기]|다시\s*(?:들어|입학|다니|왔)|자퇴|(?:신입(?:생|학)?|새내기)\S{0,3}\s*(?:아니|아닌)')   # [12-27 F571] 신입 입학이 아닌 길을 돌려 말한 것
_OTHER_ENTRY = re.compile(r'면제|예외|경우|누가|누구|사람|학생마다|안\s*들어도|안\s*해도')
_NEW_COURSE = re.compile(r'들어온(?!\s*(?:신입|학생|1\s*학년|사람|새내기))')   # [12-27 F571] '새로 들어온 교양 과목 있어요?'는 과목 이야기


def entrant(kg, note, sel, said):
    """[12-27 F571] '올해 26학번으로 입학했는데 교양은 최소 몇 학점?'에 편입생만의 조건 줄을 함께 주어 '편입생도 34학점 이상'이라고 묻지도 않은 틀린 말을 덧붙임 — 신입 입학을 밝힌 학생에게
    편입생·전과생·재입학생에게만 걸린 조건 줄과 그 학생 유형 항목은 주지 않는다. 그 유형이 걸린 규정을 고른 질문, 면제·예외·다른 학생을 묻는 질문, 대화에서 편입·전과·재입학을 말한 학생은 그대로 둔다."""
    from . import confirm
    q, act = str(note.get('질문') or ''), sel.get('active_student_condition') or {}; told = ' '.join([q, str(act.get('사용자 원문') or '')])
    for c in kg.courses.values():
        if _ENTERED.search(c['name']): told = told.replace(c['name'], ' ')   # 과목 이름 속 말(신입생역량디딤돌)
    others = {n['name']: i for i, n in kg.nodes.items() if n['kind'] == '학생 유형' and n['name'] in confirm._NOT_ADMISSION_NAMES}; words = [w[:-1] for w in others]; ids = set(others.values())
    if any(_OTHER_WAY.search(str(t or '')) for t in list(said or []) + [q, act.get('사용자 원문')]) or _NEW_COURSE.search(q): return note   # [12-27 F571]
    if not _ENTERED.search(told) or _OTHER_ENTRY.search(q) or _OTHER_ENTRY.search(str(note.get('질문 풀이') or '')) or any(confirm._affirmed(w, confirm._norm(t), words) for w in words for t in list(said or []) + [q, str(note.get('질문 풀이') or '')]): return note
    if (sel.get('slots') or {}).get('student_type') in ids or any(n in ids or ids & {t for t in kg.targets(n, '적용 대상', '예외 적용 대상')} for n in sel.get('nodes') or [] if n in kg.nodes): return note
    only = lambda v: bool(v) and set(v) <= set(others); cond = lambda line: (re.findall(r'\[조건:\s*([^\]]+)\]', line) or [''])[-1]
    def keep(row):
        if isinstance(row, dict): return not only(row.get('적용 조건'))
        return not only([x.strip() for x in cond(str(row)).split(',') if x.strip()])
    items = []
    for it in note.get('근거') or []:
        if not isinstance(it, dict): items.append(it); continue
        if it.get('종류') == '학생 유형' and it.get('항목') in others: continue
        new = {k: [r for r in v if keep(r)] if k in ('원문이 정한 것', '원문이 정하지 않은 것') and isinstance(v, list) else v for k, v in it.items()}
        items.append({k: v for k, v in new.items() if v or not it.get(k)})
    links = [r for r in note.get('관계') or [] if not (isinstance(r, (list, tuple)) and set(map(str, r)) & set(others))]
    if len(items) == len(note.get('근거') or []) and items == note.get('근거') and links == (note.get('관계') or []): return note
    out = dict(note, **{'근거': items})
    if '관계' in note: out['관계'] = links
    return {k: v for k, v in out.items() if k != '관계' or v}


_WHO = re.compile(r'(?<![가-힣])(?:사람|담당자|직원|조교|AI|ai|에이아이|인공지능|챗봇|챗지피티|챗GPT|GPT|gpt|지피티|로봇|봇|기계)(?:님)?(?:이|가|인|이\s*직접|가\s*직접)?\s*(?:답|대답|상담해|응대|쓰는|쓴|하는\s*(?:거|건)|세요|이세요|신가요|이신가요|야|이야|이에요|예요|에요|인가|입니까|임|죠|이죠|지(?=\s|\?|$)|맞(?:아|나|죠|지|습|음))')


_BOT_SELF = re.compile(r'\s*(?:(?:혹시|너|넌|너는|이거|지금|그럼|근데|설마)\s+)*인공지능(?:이)?(?:야|에요|예요|세요|신가요|인가요?|임|죠|지|입니까)\s*[?!.~ㅋㅎ]*\s*')   # '인공지능'은 과목 이름이기도 하다


def about_bot(kg, sel, utterance):
    """[12-25 F310] '(복수전공 …?) 근데 혹시 사람이 답하는 거예요?'를 앞 질문의 범위 밖 안내로 되풀이함 — 챗봇이 누구인지 묻는 말은 챗봇 안내로."""
    q = str(utterance or '')
    if sel.get('route') not in ('OUT_OF_SCOPE', 'NO_EVIDENCE', 'CLARIFY') or not _WHO.search(q) or len(re.sub(r'\s', '', q)) > 25 or re.search(r'(?:아는|다른|주변|옆|어떤|같은)\s*(?:사람|직원|조교)', q) or said_requirements(kg, q) or any(len(c['name']) >= 3 and c['name'] in q for c in kg.courses.values()) and not _BOT_SELF.fullmatch(q): return
    sel['route_from'] = sel['route']; sel['route'] = 'SERVICE'; sel['question_resolved'] = '%s — 이 챗봇에서 사람이 답하는지, 프로그램이 답하는지 묻는다' % q.strip()


_NOT_TYPE = r'(?:생|자|학생)?\s*(?:이|가|은|는|을|를|도)?\s*(?:(?:신청|이수|선택)(?:은|는|을|를|도)?\s*)?(?:(?:신청)?(?:하다가?|했다가?|하려다가?)\s*(?:중간에\s*)?)?(?:아니|아닌|말고|안\s*(?:하|할|해|한|했)|(?:하|할|한)지\s*(?:않|못)|못\s*(?:하|했|해)|포기|취소|없이|없으면|떨어지|떨어져|떨어졌|탈락|그만)'


def other_student(text):
    """다른 학과 학생이라고 말한 글인가 — '저 경영학과인데'·'전자공학과 학생'."""
    return any(not re.search(r'컴퓨터|컴공|(?:우리|저희|본|같은|이|그|무슨|어느|어떤|몇)$|^(?:결|효|성|교|공)$', m[1]) for m in re.finditer(r'(?<![가-힣])([가-힣]{1,10}?)(?:학과|학부|과)\s*(?:인데|이고|이에요|예요|입니다|이라|라서|이야|야(?![가-힣])|(?:\S{1,4}\s*)?학생|생(?![가-힣])|다니|재학|소속)', re.sub(r'우리\s*학과|저희\s*학과|우리\s*과', ' ', str(text or ''))))


def type_words(kg):
    """이 교육과정에 적용되지 않는 전공유형을 이르는 말 — 부전공·부전, 복수전공·복전, 연계·융합전공."""
    names = [x if x.endswith('전공') else x + '전공' for i, n in kg.nodes.items() if n['kind'] == '전공유형' and not kg.applies(i) for x in re.findall(r'[가-힣]{2,3}', (re.search(r'\(([^)]*·[^)]*)\)', n['name']) or ['', re.sub(r'\s+', '', n['name'])])[1])]
    words = list(dict.fromkeys(w for x in names for w in (x, *([x[0] + '전'] if re.fullmatch(r'[가-힣]{1,2}전공', x) else []))))
    return r'(?<![가-힣])(?:%s)' % '|'.join(sorted(map(re.escape, words), key=len, reverse=True))


_MUST_TYPE = r'(?:이나|나|이랑|랑|하고|과|와|도|,|·|/|\s)*(?:은|는|을|를|이|가|도)?\s*(?:(?:꼭|반드시|무조건|굳이|의무로|필수로|필수적으로)\s*(?:\S+\s*)?(?:해야|하는|들어야|이수해야|신청해야|필요)|(?:필수|의무)\s*(?:야|이야|에요|예요|이에요|인가|인지|임|죠|지|냐|인\s*거|사항|$|[?])|(?:해야|이수해야|신청해야)\s*(?:만\s*)?(?:졸업|되|돼|하))'
_NO_TYPE_OK = r'(?:이나|나|이랑|랑|하고|과|와|도|,|·|/|\s)*(?:은|는|을|를|이|가|도)?\s*(?:안\s*(?:해도|하면|하고|듣고도|들어도)|하지\s*않(?:아도|으면|고)|없이도?)\s*(?:\S+\s*){0,2}?(?:졸업|되|돼|괜찮|상관|문제)'


def need_no_type(kg, sel, utterance):
    """[12-26 F346] '부전공 꼭 해야 돼?'·'복수전공 안 해도 졸업돼?'를 다른 전공유형 학생의 요건으로 읽어 안내하지 않음 — 단일전공 학생이 그것 없이 졸업할 수 있는지 물은 말이고, 단일전공 요건은 원문 표에 따로 있다."""
    q = str(utterance or ''); pat = type_words(kg); said = [m.end() for m in re.finditer(pat, q)]
    if not said or sel.get('질문 대상') in ('본인 기록', '둘 다', '다른 사람') or re.search(r'몇|얼마|최소|중인데|하고\s*있|하는\s*중|원\s*전공|주\s*전공|제\s*1\s*전공|부전공생|전공자|※', q) or other_student(q): return False
    if not re.match(_MUST_TYPE, q[said[-1]:]) and not re.match(_NO_TYPE_OK, q[said[-1]:]): return False
    if re.search(r'(?:하는|되는|할|될|한|필수|의무|필요한)\s*(?:과목|학점|수업|강의|요건|조건|기준)|(?:하는|되는|할|될)\s*(?:거|것|게|건)\S{0,1}\s*(?:뭐|뭔|무엇|알려|있)|(?:뭐|뭘|무엇|무슨|어떤)\S{0,2}\s*(?:과목|수업|강의|거|걸|들어|들을|이수|필요|해야)|목록|리스트', re.split(r'(?<=[?!.])', q[said[-1]:])[0]): return False   # [12-26 F443] '부전공 꼭 해야 하는 과목은?'은 부전공 학생의 요건을 물은 말
    top = kg.by_role('grad_overview'); total = {k: kg.nodes[i]['attrs'].get('value') for k, i in requirement_table(kg).items() if k in ('교양', '전공', '졸업 잔여학점', '자유선택')}; ge, major, grad = (kg.nodes[i]['attrs'].get('value') if i in kg.nodes else None for i in ('R.GE.MIN', 'R.MAJOR.TOTAL', 'R.GRAD.REMAIN'))
    if not top or None in (ge, major, grad): return False
    sel['다른 전공유형 없이'] = {'원래 처리': sel.get('route'), '원래 풀이': sel.get('question_resolved'), '답': '예 — 원문의 기본이수 학점구조표에 단일전공의 요건(교양 %s, 전공 %s, 졸업 잔여학점 %s = %s학점)이 따로 정해져 있고, 그 안에 부전공·복수전공·연계전공·융합전공은 없음(하지 않아도 됨)' % (ge, major, grad, ge + major + grad)}
    sel['route'], sel['nodes'], sel['courses'], sel['cypher'], sel['list_courses'] = 'LOOKUP', [top], [], None, False; sel['question_resolved'] = '%s — 컴퓨터공학과 단일전공 학생이 다른 전공유형을 하지 않아도 졸업할 수 있는지 묻는다' % q.strip()
    return True


def not_that_type(kg, sel, utterance):
    """[12-25 F346] '복수전공 아니면 전공 몇 학점 들어야 돼?'를 복수전공 학생의 요건으로 읽어 범위 밖이라고 답함 — 적용되지 않는 전공유형을 '아니면·말고·안 하면'으로만 말했으면 단일전공 학생이 물은 말이다. 질문이 이름을 말한 요건을 근거로."""
    q = str(utterance or '')
    if sel.get('route') != 'OUT_OF_SCOPE' or sel.get('질문 대상') in ('본인 기록', '둘 다', '다른 사람') or not re.search(r'몇|얼마|최소', q) or re.search(r'원\s*전공|주\s*전공|본\s*전공|제\s*1\s*전공|다른\s*(?:학)?과|타\s*과|타\s*학과|(?:컴공|컴퓨터공학과?)(?:을|를|으로)?\s*(?:복수|복전|부전|연계|융합)|인정|옮겨|넘어가|바뀌|전환|※', q): return   # '컴공 부전공 포기할 건데 … 내 원전공'은 다른 학과 학생
    if other_student('%s %s' % (q, sel.get('question_resolved') or '')): return   # [12-26 F358] '저 경영학과인데 복수전공 안 하면 전공 몇 학점 들어야 해요?'
    names = [x if x.endswith('전공') else x + '전공' for i, n in kg.nodes.items() if n['kind'] == '전공유형' and not kg.applies(i) for x in re.findall(r'[가-힣]{2,3}', (re.search(r'\(([^)]*·[^)]*)\)', n['name']) or ['', re.sub(r'\s+', '', n['name'])])[1])]
    words = list(dict.fromkeys(w for x in names for w in (x, *([x[0] + '전'] if re.fullmatch(r'[가-힣]{1,2}전공', x) else [])))); pat = '|'.join(sorted(map(re.escape, words), key=len, reverse=True))
    said = [m.end() for m in re.finditer(r'(?<![가-힣])(?:%s)' % pat, q)]
    if not said or not all(re.match(_NOT_TYPE, q[e:]) or re.match(r'(?:이나|나|이랑|랑|하고|과|와|도|,|·|/)\s*(?:%s)' % pat, q[e:]) for e in said): return
    rest = re.sub(r'(?<![가-힣])(?:%s)' % pat, ' ', q); reqs = said_requirements(kg, rest)
    if not reqs: return
    sel['다른 전공유형이 아니라고 말함'] = {'원래 처리': sel['route'], '원래 풀이': sel.get('question_resolved')}; sel['route'], sel['nodes'], sel['courses'] = 'LOOKUP', list(dict.fromkeys(i for _n, i in reqs)), []
    sel['question_resolved'] = '컴퓨터공학과 단일전공 학생이 묻는다(다른 전공유형을 하지 않는 경우): %s' % q.strip()


def short_type(kg, sel, utterance):
    """[12-25 F308] '나 복전할건데 …'를 복학으로 읽고 단일전공 요건을 그대로 적용된다고 답함 — 이 교육과정에 적용되지 않는 전공유형의 줄임말(복수전공 → 복전, 그래프 이름에서)을 풀이가 다르게 읽었으면 그 유형을 물은 것으로 본다."""
    q, read = str(utterance or ''), re.sub(r'\s+', '', str(sel.get('question_resolved') or ''))
    kinds = [(i, n, x if x.endswith('전공') else x + '전공') for i, n in kg.nodes.items() if n['kind'] == '전공유형' and not kg.applies(i) for x in re.findall(r'[가-힣]{2,3}', (re.search(r'\(([^)]*·[^)]*)\)', n['name']) or ['', re.sub(r'\s+', '', n['name'])])[1])]   # '다른 전공유형(부전공·복수·연계·융합)'
    for i, n, name in kinds:
        if not re.fullmatch(r'[가-힣]{1,2}전공', name): continue
        k = name[0] + '전'; m = re.search(r'(?<![가-힣])%s(?:(?:생|러|자)?(?:은|는|이|가|을|를|도|만|의|으로|로|인데|이면|이라|이고)?(?=$|[^가-힣])|(?=하|할|한|해|했))' % k, q)
        if m and (re.search(r'안\s*(?:하|할|해|한)|(?:하|할|한)지\s*(?:않|못)|않|아니|아닌|(?:생각|관심|계획)\S{0,2}\s*없|못\s*(?:하|했|해)|포기|취소|그만|말고|고민|말까|없이|없으면|떨어지|떨어져|떨어졌|탈락|안\s*되|못\s*되|할지\s*말지|할까\s*말까', re.split(r'건데|는데|인데|(?<!안)(?<!안\s)(?<!못)(?<!못\s)하면|거든|[,.?!]', q[m.end():m.end() + 14])[0]) or re.search(r'단일\s*전공|※', q)): continue   # [12-25 F316] '복전 안할거야 전공 몇학점?'
        if not m or name in read or name in re.sub(r'\s+', '', q): continue
        sel['other_type'] = {'원래 처리': sel.get('route'), '전공유형': [name], '줄임말': k}; sel['route'], sel['nodes'], sel['courses'] = 'OUT_OF_SCOPE', [i], []
        sel['question_resolved'] = '%s — "%s"은 %s을 줄인 말' % (q.strip(), k, name)
        if sel.get('질문 대상') in ('본인 기록', '둘 다'): sel['질문 대상'] = '규정'
        return


_BOTH_TOOK = re.compile(r'(?:둘|셋)\s*다\s*(?:들|이수|수강|하면)|(?:두|세|2|3)\s*(?:개|과목)\s*(?:다|모두|전부)?\s*(?:들|이수|수강)|여러\s*(?:개|과목)\s*(?:들|이수|수강)')


def _choice(kg, nodes):
    """고른 항목에 딸린 '몇 과목 가운데 1과목' 묶음 → [(영역, 요건 학점)]."""
    out = []
    for n in nodes:
        for g in [n] + list(kg.targets(n, '필수 이수')) + [t for a in kg.sources(n, '요건') for t in kg.targets(a, '필수 이수')]:
            if (kg.nodes.get(g) or {}).get('kind') != '과목 묶음' or kg.nodes[g]['attrs'].get('choose') != 1: continue
            for a in kg.sources(g, '필수 이수'):
                need = [kg.nodes[r]['attrs']['value'] for r in kg.targets(a, '요건') if kg.nodes[r]['attrs'].get('unit') == '학점']
                if kg.nodes[a]['kind'] == '영역' and need and (a, need[0]) not in out: out.append((a, need[0]))
    return out


def over_choice(kg, sel, utterance):
    """[12-25 F311] '(AI융합기초 두 과목) 둘 다 들으면 둘 다 기교로 쳐주나'에 요건을 충족한다고만 함 — 1과목만 고르는 영역이면 더 들은 과목이 세어지는 곳(교양 잔여학점과 그 규정)도 근거로."""
    if sel.get('질문 대상') in ('본인 기록', '둘 다') or sel.get('route') != 'LOOKUP' or not _BOTH_TOOK.search(str(utterance or '')): return
    areas, rest = _choice(kg, sel.get('nodes') or []), (rows_of(kg).get('교양 잔여학점') or [])[:1]
    others = [n for n in sel.get('nodes') or [] if (kg.nodes.get(n) or {}).get('kind') == '영역' and n not in [a for a, _v in areas] and any(kg.nodes[r]['attrs'].get('unit') == '학점' for r in kg.targets(n, '요건')) and not any(a in kg.targets(n, '구성') for a, _v in areas)]
    if len(areas) != 1 or not rest or others: return   # '미래설계랑 AI융합기초 둘 다 들어야 해?' = 서로 다른 필수 영역
    sel['택1 영역에서 더 들음'] = (areas[0], rest[0]); sel['nodes'] = list(dict.fromkeys(list(sel['nodes']) + rest + [r for r in kg.targets(rest[0], '세부 규정')]))


def _over_note(kg, note, sel):
    got = sel.get('택1 영역에서 더 들음')
    if not got: return note
    (area, need), rest = got; name = kg.name(area)
    return dict(note, **{'계산': [{'계산': '1과목만 고르는 영역의 과목을 둘 이상 이수했을 때', '답': '%s 요건은 1과목(%s학점)으로 채워지고, 더 이수한 과목의 학점은 교양 잔여학점(%s학점 이상)을 채우는 데 셀 수 있음' % (name, need, kg.nodes[rest]['attrs']['value'])}] + list(note.get('계산') or [])})


def siblings(kg, sel, utterance):
    about_bot(kg, sel, utterance); need_no_type(kg, sel, utterance) or not_that_type(kg, sel, utterance); short_type(kg, sel, utterance); over_choice(kg, sel, utterance)
    widen_reading(kg, sel, utterance)
    type_rule(kg, sel, utterance)
    requirements(kg, sel, utterance)
    import unicodedata
    flat = lambda s: unicodedata.normalize('NFKC', str(s or '')); split = lambda s: re.fullmatch(r'(.*?[^0-9IV\s])\s*([1-4]|I{1,3}|IV)', flat(s))
    m = _PAIR.search(flat(utterance)); codes = sel.get('courses') or []; said = flat(sel.get('question_resolved'))
    if not codes: return
    two = {_NUM.get(v, v) for v in m.groups()} if m else set(); add = []
    for code in codes:
        a = split((kg.courses.get(code) or {}).get('name'))
        if not a: continue
        for c2, node in kg.courses.items():
            b = split(node['name'])
            if not b or b[1] != a[1] or c2 in codes or c2 in add: continue
            both = {_NUM.get(a[2], a[2]), _NUM.get(b[2], b[2])} == two   # '산학캡스톤 1이랑 2'
            if both or re.search(r'(?<![가-힣A-Za-z0-9])' + re.escape(flat(node['name'])) + r'(?![0-9IV])', said): add.append(c2)   # 풀이가 그 과목 이름을 그대로 적음('둘 다 들어야 돼?')
    if add: sel['courses'] = [*codes, *add]; sel['이어 말한 번호의 과목'] = add


# ── [12-25 F339] 학생이 말한 학점의 합: 전공필수는 전공에 이미 들어 있으므로 겹치는 구분은 더하지 않는다 ──
_INSIDE = {'전공필수': '전공', '전공선택': '전공', '최소전공': '전공', '심화전공': '전공', '기초교양': '교양', '균형교양': '교양', '확대교양': '교양', '교양잔여': '교양'}


def said_apart(user):
    """'프로그램이 확정한 값'의 비교 행에서 서로 겹치지 않는 구분의 학점 {구분: 학점}."""
    out = {}
    for r in (user or {}).get('프로그램이 확정한 값') or []:
        v = str(r.get('학생이 말한 학점') or '') if isinstance(r, dict) else ''
        if re.fullmatch(r'\d+(?:\.\d+)?', v): out.setdefault(re.sub(r'\s|학점|이수|합계', '', str(r.get('요건') or '')), Decimal(v))
    whole = next((k for k in out if k in ('졸업', '졸업소요', '총')), None)
    return {whole: out[whole]} if whole else {k: v for k, v in out.items() if _INSIDE.get(k) not in out}


def whole_left(user, text):
    """졸업학점에서 말한 학점을 모두 뺀 값('교양 30, 전공 60 들었어요. 졸업까지 몇 학점?' → 130 − 90). text: 졸업학점 기준이 적힌 글."""
    got = said_apart(user); cap = re.search(r'교양[^.。|]{0,40}?(?:최대|까지)[^0-9]{0,12}(\d{2})\s*학점|(\d{2})\s*학점\s*까지[^.。|]{0,12}인정', text); cap = Decimal(cap[1] or cap[2]) if cap else None
    said = sum(min(v, cap) if k == '교양' and cap and v > cap else v for k, v in got.items()); whole = {Decimal(m) for m in re.findall(r'졸업(?:소요)?학점[^0-9]{0,40}?(\d{3})(?!\d)', text)}
    return {w - said for w in whole if said and w > said}

# ── [12-26 F385~F391] 고르기 결과를 질문 글과 다시 맞춰 보는 것(이수 내역이 있든 없든) ──
_ASK_WORD = re.compile(r"['‘“\"]?(?:뭐|머|모|뭣|무엇|뭔|먼|무슨|어떤|어느|얼마|언제|어디|왜){1,2}(?:가|이|를|을|은|는|야|여|에요|예요|임|지|고|있|꺼|거|것)?['’”\"]?")


def ask_word_names(kg, sel, q):
    """[F385] '전필 머머 있어?'의 '머머'(뭐뭐)를 과목 이름으로 읽어 '그런 과목은 없다'고 답함 — 묻는 말은 이름이 아니다."""
    said = [str(m.get('언급') if isinstance(m, dict) else m) for m in sel.get('mentions') or []]
    odd = [w for w in dict.fromkeys(said) if _ASK_WORD.fullmatch(re.sub(r'\s', '', w)) and w in q]
    if not odd: return
    name = lambda m: str((m.get('언급') or m.get('원문 이름')) if isinstance(m, dict) else m)
    for k in ('mentions', 'unresolved_mentions', 'unsupported_mentions', 'linked_names'):
        if sel.get(k): sel[k] = [m for m in sel[k] if name(m) not in odd]
    if not sel.get('unresolved_mentions'): sel.pop('unresolved_mentions', None)
    odd = [w for w in odd if re.match(r'(?:머|모|뭐){2}', w)]
    if any(w in str(sel.get('question_resolved') or '') for w in odd):
        new = spelled_text(kg, q)
        for w in odd: new = new.replace(w, re.sub(r'^(?:머|모|뭐){2}', '뭐뭐', w))
        if new.strip() == sel['question_resolved']: return
        sel['풀이에서 되돌린 이름'] = {'앞': sel['question_resolved'], '뒤': new.strip()}; sel['question_resolved'] = new.strip()


def whole_named(kg, sel, q):
    """[F386] '최소전공이랑 심화전공이 뭐가 달라요?'에 최소전공의 한 몫(전공선택 24)만 골라 전공필수 21이 든 최소전공 45를 빠뜨림 — 질문이 말한 이름의 요건이 고른 몫의 합계이면 그 요건도."""
    if sel.get('courses') or sel.get('질문 대상') in ('본인 기록', '둘 다') or sel.get('route') != 'LOOKUP': return
    nodes, text = list(sel.get('nodes') or []), spelled_text(kg, q); own = {v: k for k, v in requirement_table(kg).items() if k != '자유선택'}
    if re.search(r'전공\s*(?:선택|필수)|(?<!\d)(?:%s)(?!\d)' % '|'.join(str(kg.nodes[n]['attrs'].get('value')) for n in nodes if n in own) , text): return   # 몫의 이름이나 값(24)을 말한 질문은 그 몫을 물은 것
    for label, rid in said_requirements(kg, q):
        parts = [n for n in nodes if rid in kg.targets(n, '합계') and n in own and own[n].startswith(label + ' ')]
        if (rid in nodes and rid not in (sel.get('함께 넣은 요건') or [])) or not parts or any(re.sub(r'\s', '', own[n]) in re.sub(r'\s', '', text) or re.search(re.escape(label) + r'\S{0,2}\s*(?:선택|필수)', text) for n in parts): continue
        if rid not in nodes: sel['nodes'] = nodes = [rid] + nodes; sel['함께 넣은 요건'] = list(sel.get('함께 넣은 요건') or []) + [rid]
        read = str(sel.get('question_resolved') or '')
        for n in parts: read = read.replace(own[n], label)
        sel['question_resolved'] = read


def own_limit(kg, sel, q):
    """[F387] '예대는 50까지 된다던데 우리도?'에 예술대학 상한만 골라 우리 학과의 상한(42)을 말하지 않고 '제한이 없다'고 함 — 이 교육과정에 적용되지 않는 기준값을 골랐으면 같은 영역의 적용되는 기준값도."""
    nodes = list(sel.get('nodes') or [])
    for n in nodes:
        x = kg.nodes.get(n) or {}
        if x.get('kind') != '요건' or kg.applies(n): continue
        same = lambda r: kg.applies(r) and all(kg.nodes[r]['attrs'].get(k) == x['attrs'].get(k) for k in ('op', 'unit'))
        mates = [r for a in kg.sources(n, '요건') for r in kg.targets(a, '요건') if same(r)]
        if len(mates) == 1 and mates[0] not in nodes: sel['nodes'] = [mates[0]] + nodes; sel['함께 넣은 요건'] = list(sel.get('함께 넣은 요건') or []) + mates; return


def table_said(kg, sel, said):
    """[F388] '로드맵 보면 3학년 2학기엔 …' → '4학년 1학기는?'의 풀이가 로드맵을 잃어 편성표 과목을 답함 — 앞에서 이름을 말한 표를 고르기가 이어 골랐는데 풀이에 없으면 적는다."""
    q, read = str(said[-1] if said else ''), str(sel.get('question_resolved') or '')
    if len(said) < 2 or not read or len(re.sub(r'\s', '', q)) > 14 or re.search(r'편성표|권장표|배분표|구조표|요건|졸업', q): return
    for n in sel.get('nodes') or []:
        x = kg.nodes.get(n) or {}
        word = next((w for w in ('로드맵', '배분표', '연계표') if x.get('kind') == '설명' and w in x['name'].split('(')[0]), None)
        if word and word not in q and word not in read and any(word in str(t) for t in said[-4:-1]):
            table = '교육과정 로드맵' if word == '로드맵' else word; own = re.search(r'[1-4]\s*학년|(?<!\d)[1-4]\s*[-/]\s*[12](?!\d)', q)
            sel['question_resolved'] = '%s에서 %s (앞 질문에 이어 묻는다)' % (table, q.strip()) if own else '%s에서 %s' % (table, read); sel['풀이에서 되돌린 이름'] = {'앞': read, '뒤': sel['question_resolved']}
            cy = str(sel.get('cypher') or '')
            if word == '로드맵' and '로드맵배치' not in cy and re.search(r'\.편성학[년기]', cy):
                cy = re.sub(r"('[12]학기')\s+IN\s+(\w+)\.편성학기", r'\2.로드맵배치학기 = \1', cy); sel['cypher'] = cy.replace('.편성학기', '.로드맵배치학기').replace('.편성학년', '.로드맵배치학년'); sel['로드맵 칸으로 바꾼 조회'] = True
            return


_ORDER_ASK = re.compile(r'(?:뭐|머|무엇|뭘|멀|어느|어떤|무슨)\S{0,3}\s*(?:과목|거|것|걸|게|쪽)?\S{0,2}\s*(?:먼저|부터)|먼저\s*(?:들|이수|수강|배우|해야)|먼저\s*(?:야|이야|에요|예요|이에요|인가|인지|인\s*거|임|맞|지(?![가-힣])|죠|냐)|(?:듣는|이수|수강|들을|배우는|어떤|무슨|어느)\s*순서|순서\S{0,2}\s*(?:어떻게|뭐|알려|맞|가\s*있)|순서\s*대로|선후\s*관계')


def _order_text(at):
    """[12-26 F389] {과목: (학년, 학기들, 적힌 말)} → 앞뒤. 같은 학기에 들을 수 있는 과목끼리는 표로 앞뒤가 정해지지 않는다."""
    say = lambda n: '%s(%s)' % (n, at[n][2]); parts = []; free = False
    for y in sorted({v[0] for v in at.values()}):
        one = {t: [n for n, v in at.items() if v[:2] == (y, (t,))] for t in (1, 2)}; both = [n for n, v in at.items() if v[0] == y and len(v[1]) > 1]
        free = free or any(len(x) > 1 for x in one.values()) or bool(both) and len(both) + len(one[1]) + len(one[2]) > 1
        s = ' → '.join('·'.join(map(say, x)) + (' — 같은 학기라 이 과목들끼리는 앞뒤가 없음' if len(x) > 1 else '') for x in one.values() if x)
        if both: s = (s + ' / ' if s else '') + '·'.join(map(say, both)) + (' — 두 학기 모두 열려 같은 학기에도 들을 수 있으므로 같은 학년 과목과는 앞뒤가 정해지지 않음' if s or len(both) > 1 else '')
        parts.append(s)
    return ('앞뒤가 없음(같은 학기에 들을 수 있음): ' if free and len(at) == 2 else '') + ' → '.join(parts)


def by_order(kg, sel, q):
    """[F389] '빅데이터랑 데이터마이닝 뭐 먼저 들어'에 선수과목 정보가 없다고만 함 — 편성 학년·학기가 다른 과목들이면 그 순서는 원문에 있다."""
    got = [kg.courses[c] for c in dict.fromkeys(sel.get('courses') or []) if c in kg.courses]
    if not 2 <= len(got) <= 6 or not _ORDER_ASK.search(q) or re.search(r'능력|역량|칸', q) or sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE'): return
    at, table = {}, _opening(kg)
    for c in got:
        y, t = str(c['attrs'].get('year') or ''), str(c['attrs'].get('term') or ''); rec = re.fullmatch(r'([1-4])-([12])', str((table.get(c['name']) or {}).get('학과 권장 이수학기') or ''))
        if rec: at[c['name']] = (int(rec[1]), (int(rec[2]),), '%s학년 %s학기, 권장 이수학기' % (rec[1], rec[2])); continue
        if not re.fullmatch(r'[1-4]', y) or not re.fullmatch(r'[12](?:,2)?', t): return   # 여러 학년이나 계절학기에 걸친 과목은 순서를 말할 수 없다
        at[c['name']] = (int(y), tuple(int(x) for x in t.split(',')), '%s학년 %s학기' % (y, t.replace('1,2', '1·2')))
    if len(at) < 2: return
    sel['편성 순서'] = _order_text(at); sel['route_from'] = sel['route']; sel['route'] = 'LOOKUP'


def both_rest(kg, sel, q):
    """[F390] '교양 딱 34네 잔여도 딱 맞아?'를 졸업 잔여학점으로만 답함 — 교양 옆에서 말한 '잔여'는 교양 잔여학점일 수 있으므로 둘 다 알려 준다. 넘은 학점이 잔여로 가는지 묻는 말은 아니다."""
    rows = rows_of(kg); ge, grad = (rows.get('교양 잔여학점') or [None])[0], (rows.get('졸업 잔여학점') or [None])[0]; nodes = list(sel.get('nodes') or []); asked = [x for x in sel.get('물은 것') or [] if isinstance(x, dict)]
    rest = [x for x in asked if x.get('항목') in ('교양 잔여학점', '졸업 잔여학점')]; mine = sel.get('질문 대상') in ('본인 기록', '둘 다'); own = mine and len({x['항목'] for x in rest}) == 1   # '교양 학점'도 함께 고른 턴 포함
    if not ge or not grad or not re.search(r'교양', q) or not re.search(r'(?<!졸업)(?<!졸업\s)(?<!교양)(?<!교양\s)잔여', q) or re.search(r'전공|전필|전선|자유|자선|졸업|상한|초과|넘|42|18|130|확대|균형|기초', q) or (not own and (mine and rest or grad not in nodes or ge in nodes)): return   # 교양 잔여로 읽은 것은 그대로
    if own: sel['물은 것'] = asked + [dict(rest[0], 항목='졸업 잔여학점' if rest[0]['항목'] == '교양 잔여학점' else '교양 잔여학점')]
    sel['nodes'] = [n for n in nodes if n not in (ge, grad)] + [ge, grad]; sel['풀이에서 되돌린 이름'] = {'앞': sel.get('question_resolved'), '뒤': None}
    sel['question_resolved'] = '%s ("잔여"는 교양 잔여학점과 졸업 잔여학점 두 요건으로 나누어 묻는다)' % q.strip()


_REMAINS = re.compile(r'남(?:은|았|아(?!도)|음|냐|나|지|죠|니)|부족|모자|비었|비어|덜\s*(?:들|채)|(?:더|앞으로)\s*(?:\S{1,8}\s+){0,3}?(?:들어야|들으면|이수해야|이수하면|채워야|채우면|필요)|(?:얼마|얼만|몇)[^?]{0,8}남는')
_REST_SAID = re.compile(r'잔여|교잔')
_FREE_WORDS = r'자유\s*(?:교양|학점|롭)|(?:내|제)?\s*(?:맘|마음)대로|원하는|듣고\s*싶은|자율|타\s*학과|구분\s*상관|그\s*외|그\s*밖|이외|다른\s*(?:거|것|건)|(?:일반|기타|그냥)\s*교양|여유|(?:기초|균형|확대|필수|핵심)[^?]{0,12}(?:말고|빼고|빼면|제외|외에)'   # [12-27 F555] 자유롭게 골라 채우는 몫을 물은 말
_PART_OF_GE = re.compile(r'선택\s*교양|교양\s*(?:자유\s*)?선택|자유롭|자유로|골라|아무|나머지|영역|확대|상한|넘[은긴었쳐친는어게]|초과|남는\s*(?:거|것|게|건|학점)|인정|산입|들어가|(?:더\s*들어|채워|이수해|써)도|까지\s*(?:더\s*)?들을\s*수|(?<![가-힣])(?:그거|그건|그것|그게|거기|이거|이건|이것|그\s*(?:학점|요건|부족|남은))|' + _FREE_WORDS + r'|쳐\s*(?:줘|주)|이득|유리|채우면\s*(?:\S+\s*){0,2}(?:남|몇)')   # [12-27 F555]
_FREE_READ = re.compile(r'(?:전공|교양|기초|균형)[^.]{0,16}?(?:제외|빼고|외에|말고)|자유\s*선택(?!\s*\))\s*(?:교과목)?(?:으로|\s*교과목)|자유롭게')   # [12-27 F555] 고르기의 풀이가 그 몫이라고 바르게 적음
_REST_OPS = ('부족한 것', '학점', '충족 여부', '과목 수', '이수 여부')


def left_whole(kg, sel, said):
    """[12-27 F555] '저 교양 얼마나 남았어요?'를 요건 이름 '교양 잔여학점'으로 읽어, 교양에서 모자란 7학점이 아니라 2학점만 답함 — '잔여'가 요건 이름이면서 '남은'이라는 뜻이라 생기는 잘못.
    학생이 '잔여'를 말하지 않고 교양에서 남은·모자란 것을 물었으면 교양 전체(34학점 요건)를 물은 것이다. 교양 전체를 채우면 교양 잔여학점도 채워지므로(잔여 = 교양에서 기초·균형 몫을 뺀 나머지) 그 줄은 전체 줄 안의 채우지 못한 것으로만 보인다.
    교양 안의 다른 구분이나 상한·넘긴 학점·채울 수 있는 과목을 물은 말, 앞에서 말한 잔여학점을 가리키는 말은 그대로 둔다."""
    q = str(said[-1] if said else ''); rows = rows_of(kg); whole, part = rows.get('교양 학점') or [], rows.get('교양 잔여학점') or []
    if not whole or not part or sel.get('질문 대상') not in ('본인 기록', '둘 다') or sel.get('route') in ('GUARD', 'OUT_OF_SCOPE'): return
    asked = [x for x in sel.get('물은 것') or [] if isinstance(x, dict)]; rest = [x for x in asked if x.get('항목') == '교양 잔여학점']; read = str(sel.get('question_resolved') or '')
    if _FREE_READ.search(read): return   # [12-27 F555]
    nodes = list(sel.get('nodes') or []); own = set(nodes) - set(sel.get('함께 넣은 요건') or []); inner = {i for k in ('기초교양 학점', '미래설계', 'AI융합기초', '열린사고와표현', '글로벌의사소통', '균형교양 학점') for i in rows.get(k) or []}
    if any(x.get('연산') not in _REST_OPS or any((x.get('가정') or {}).values()) for x in rest): return
    if own & inner - {i for _n, i in said_requirements(kg, q)} and re.search(r'뭐|뭘|무엇|무슨|어떤|어느\s*(?:것|거|게|요건|부분)', q): return   # '뭐가 모자란 건데요?'에 고르기가 교양 안의 요건을 하나씩 들었으면 그 나열을 그대로 둔다
    if not rest and not re.search(r'(?<![가-힣])교양\s*잔여', read) and not (own & set(part) and not own & set(whole) and all(x.get('항목') in (None, '전체', '교양 학점') for x in asked)): return
    base, need = (str(kg.nodes[i[0]]['attrs'].get('value')) for i in (part, whole))
    def about(text):   # → 이 질문이 교양 전체를 말했는가(True), 다른 요건·과목을 말했는가(False), 아무것도 말하지 않았는가(None)
        s = spelled_text(kg, text); got = [i for _n, i in said_requirements(kg, text)]; ge = bool(re.search(r'(?<!균형)(?<!기초)(?<!확대)교양', re.sub(r'(?:균형|기초|확대)\s*교양', ' ', s)) or re.search(r'(?<!\d)%s(?!\d)' % need, s))
        if ge: return not (set(got) & inner and re.search(r'말고|빼고|빼면|제외|외에|다른|중에|가운데', s))
        return False if got or any(len(c['name']) > 2 and re.sub(r'\s', '', c['name']) in re.sub(r'\s', '', s) for c in kg.courses.values()) else None
    here = about(q); before = [str(t) for t in said[:-1]][::-1]
    if _REST_SAID.search(q) or _PART_OF_GE.search(re.sub(r'전공\s*선택', '전공필수', spelled_text(kg, q))) or re.search(r'(?<!\d)%s(?!\d)' % base, q) or not (_REMAINS.search(q) or _REMAINS.search(read)): return
    if here is None and len(re.sub(r'\s', '', q)) <= 20:   # '(저 교양 다 들었나요?) 얼마나 남았는데요?' — 앞에서 말한 것을 잇는다
        for t in before[:3]:
            if _REST_SAID.search(t): return
            here = about(t)
            if here is not None: break
    if not here or before and _REST_SAID.search(before[0]): return
    out = []
    for x in asked:
        x = dict(x, 항목='교양 학점') if x in rest else x
        if x not in out: out.append(x)
    sel['물은 것'] = out; sel['nodes'] = [i for i in whole if i in nodes][:1] or [whole[0]]; sel['nodes'] += [n for n in nodes if n not in part and n not in sel['nodes']]; sel['남은 전체'] = '교양 학점'
    from .grad_focus import plain_left
    new = plain_left(re.sub(r'(?<![가-힣])교양\s*잔여\s*학점\s*(?:\([^()]*\))?\s*(?=요건|기준)', '교양 학점 ', re.sub(r'((?<![가-힣])교양\s*잔여\s*학점)\s*\([^()]*\)', r'\1', read)))
    if new != read and re.search(r'(?<!\d)%s\s*학점' % base, new): new = '%s — 교양 전체(교양 학점 요건)에서 아직 모자란 것을 묻는다' % spelled_text(kg, q).strip()   # 잔여학점의 기준값(13)이 남으면 물은 말로
    if new != read: sel['풀이에서 되돌린 이름'] = {'앞': read, '뒤': new}; sel['question_resolved'] = new


_FREE_SAID = re.compile(_FREE_WORDS + r'|(?:자유|일반)\s*선택|일선|일반\s*과목|잔여|졸잔|선택|자선|교직|타\s*과|다른\s*(?:학?과|전공)|아무|나머지|남는|넘[은긴었쳐친는어게]|초과|인정|산입|들어가|(?<![가-힣])(?:그거|그건|그것|그게|거기|이거|이건|이것|그\s*(?:학점|요건|부족|남은))')   # [12-27 F555]


def left_grad(kg, sel, said):
    """[12-27 F555] 같은 꼴의 '졸업 잔여학점'(자유선택 18학점 요건) — '졸업 얼마 안 남았나요?'나 첫 질문 '저 얼마나 남았어요?'를 그 요건으로 읽으면 졸업까지 남은 학점이 아니라 자유선택에서 모자란 학점만 답한다.
    이 요건은 졸업학점과 따로 채워야 하므로 좁게 건다: 이번 질문이 졸업까지 남은 양을 물었고(또는 첫 질문이 아무 요건도 말하지 않고 남은 양만 물었고) 자유선택·잔여·다른 요건·과목을 말하지 않았을 때만."""
    q = str(said[-1] if said else ''); rows = rows_of(kg); whole, part = rows.get('졸업학점') or [], rows.get('졸업 잔여학점') or []
    if not whole or not part or sel.get('질문 대상') not in ('본인 기록', '둘 다') or sel.get('route') in ('GUARD', 'OUT_OF_SCOPE') or not _REMAINS.search(q) or _FREE_READ.search(str(sel.get('question_resolved') or '')): return   # [12-27 F555]
    asked = [x for x in sel.get('물은 것') or [] if isinstance(x, dict)]; rest = [x for x in asked if x.get('항목') == '졸업 잔여학점']; nodes = list(sel.get('nodes') or []); own = set(nodes) - set(sel.get('함께 넣은 요건') or [])
    if not (rest and all(x.get('연산') in _REST_OPS and not any((x.get('가정') or {}).values()) for x in rest) or not rest and own and own <= set(part) and all(x.get('항목') in (None, '전체', '졸업학점') for x in asked)): return
    s = spelled_text(kg, q); flat = re.sub(r'\s', '', s)
    if _FREE_SAID.search(s) or re.search(r'(?<!\d)%s(?!\d)' % kg.nodes[part[0]]['attrs'].get('value'), s) or {i for _n, i in said_requirements(kg, q)} - set(whole) or any(len(c['name']) > 2 and re.sub(r'\s', '', c['name']) in flat for c in kg.courses.values()): return
    if not re.search(r'졸업(?!\s*(?:인증|작품|시험))|(?<!\d)%s(?!\d)' % kg.nodes[whole[0]]['attrs'].get('value'), s) and len(said) > 1: return
    out = []
    for x in asked:
        x = dict(x, 항목='졸업학점') if x in rest else x
        if x not in out: out.append(x)
    sel['물은 것'] = out; sel['nodes'] = [whole[0], *(n for n in nodes if n not in part and n != whole[0])]
    from .grad_focus import plain_left
    read = str(sel.get('question_resolved') or ''); new = plain_left(re.sub(r'졸업\s*잔여\s*학점\s*(?:\([^()]*\))?\s*(?=요건|기준)', '졸업학점 ', re.sub(r'(졸업\s*잔여\s*학점)\s*\([^()]*\)', r'\1', read)))
    if new != read: sel['풀이에서 되돌린 이름'] = {'앞': read, '뒤': new}; sel['question_resolved'] = new


_HAN = {'하나': 1, '한': 1, '둘': 2, '두': 2, '셋': 3, '세': 3, '넷': 4, '네': 4, '다섯': 5, '여섯': 6, '일곱': 7, '여덟': 8, '아홉': 9, '열': 10}
_HANS = '|'.join(sorted(_HAN, key=len, reverse=True))
_TIMES = re.compile(r'(?<![\d.~-])(\d{1,2})\s*학점\s*(?:짜리|씩)?(?:은|는|로|만|인|의)?\s*((?:(?!%s)[가-힣]+\s+){0,2})(?:(\d{1,2}|%s)\s*(?:개|과목|강의|수업)|(하나|둘|셋|넷)(?![가-힣]))(?!\s*씩)' % (_HANS, _HANS))


def _each(q):
    """'2학점짜리 교양 다섯 개하고 3학점짜리 네 개' → [(2, 5), (3, 4)]. 다른 학점 수가 함께 있으면(이미 들은 학점·기준) []."""
    got = [(int(m[1]), int(m[3]) if (m[3] or '').isdigit() else _HAN[m[3] or m[4]]) for m in _TIMES.finditer(q)]
    return got if got and not re.search(r'(?<![\d.])\d{1,3}\s*학점(?!\s*(?:이상|기준))', _TIMES.sub(' ', q)) and not re.search(r'몇\s*학기|학기\s*(?:동안|내내|마다)|매\s*학기|\d\s*학기|학년|씩', q) else []


def _said_base(kg, t):
    """'전선 30학점 들었어' → ('전공선택', 30, 요건). 요건 하나와 학점 하나만 말한 때만."""
    nums, names = re.findall(r'(?<![\d.])(\d{1,3})\s*학점', t), list(dict.fromkeys(said_requirements(kg, t)))
    if not names and re.search(r'총|전체|지금까지|현재까지|졸업\s*학점', t) and not re.search(r'교|전공|자유|확대', t): names = [('총학점', i) for i in (rows_of(kg).get('졸업학점') or [])[:1]]
    return (names[0][0], int(nums[0]), names[0][1]) if len(nums) == 1 and len(names) == 1 and not _each(t) and re.search(r'들었|들은|들음|이수|채웠|채움|땄|했', t) and not re.search(r'들으면|더\s*들|남은|부족', t) else None


_PEOPLE = re.compile(r'친구|선배|후배|동기(?!\s*부여)|동생|언니|오빠|누나|(?<![가-힣])형(?:은|이|도|가)|(?<![가-힣])걔')


def times_said(kg, sel, said):
    """[F400] '3학점짜리 교양만 여덟 과목 들으면 모두 몇 학점이야?'에 '근거가 없어 확인할 수 없다'고 하거나 답이 막힘 — 자료를 찾을 것이 아니라 말한 수를 곱해 더하는 물음. 성적표 없는 대화만(있으면 grad_sums가 셈)."""
    q = str(said[-1] if said else ''); now = _each(q)
    if not now or sel.get('질문 대상') or sel.get('route') == 'OUT_OF_SCOPE' or re.search(r'언제|어떤|무슨|추천|있어|있나|되나|인정', q): return
    if re.search(r'(?:개|과목|강의|수업|(?<![가-힣])(?:하나|둘|셋|넷))\S{0,2}\s*(?:중에|중|말고|빼|뺀|못)|(?<!만)(?:빼고|뺀)\s*(?:들으|이수)|드랍|드롭|취소|철회|포기|재수강|떨어|(?<![A-Za-z])F(?![A-Za-z])|에프|미만', q) or re.search(r'(?:\d{1,2}|(?<![가-힣])(?:%s))\s*(?:개|과목|강의|수업)|(?<![가-힣])(?:하나|둘|셋|넷)(?![가-힣])' % _HANS, _TIMES.sub(' ', q)): return   # [12-26 F441] 줄이거나 고르는 말, 다 읽지 못한 과목 수('교양 4개 듣고 전공 5개')
    asks = re.search(r'몇\s*학점|합|총|모두|누적|다\s*해서|몇\s*(?:이|인|이야)|얼마', q); more = re.search(r'(?:거기|여기)(?:에|다|서)|(?<![가-힣])더(?![가-힣])|더하|추가', q); before, base = [], None
    if more:
        for t in reversed(list(said[:-1])):
            e = _each(str(t))
            if e: before = e + before; continue
            base = None if _PEOPLE.search(str(t)) else _said_base(kg, str(t)); break
        if not base and not (before and re.search(r'(?:거기|여기)(?:에|다|서)', q) and len(said) - 1 == 1): return   # 앞에서 말한 학점을 다 읽지 못하면 셈하지 않음
    if not asks and not base: return
    here = list(dict.fromkeys(said_requirements(kg, q))) if base else []; apart = bool(here) and base[0] != '총학점' and not all(k == base[0] or _WITHIN.get(k) == base[0] or _WITHIN.get(base[0]) == k for k, _i in here); wide = bool(here) and bool(base) and not apart and any(_WITHIN.get(base[0]) == k for k, _i in here)   # [F441, rev27 A15] '(전필 12 들었어) 3학점짜리 전선 세 개 더' — 다른 구분의 과목은 앞 구분에 더하지 않음
    words = lambda e: ', '.join('%d학점 × %d과목 = %d학점' % (a, b, a * b) for a, b in e); total = lambda e: sum(a * b for a, b in e); got = (base[1] if base else 0) + total(before + now)
    own = '·'.join(k for k, _i in here if not any(_WITHIN.get(j) == k for j, _x in here)); up = next((k + ' ' for k, _i in here if _WITHIN.get(base[0]) == k), '') if apart else ''   # '전선 세 개 더 들으면 전공 몇 학점이야?'의 전공은 과목의 구분이 아니라 물은 합계
    if apart: row = {'계산': '말한 과목들의 학점 합(실제로 이수했다고 볼 때)', '답': '%s(%s). 앞에서 말한 %s %d학점은 그대로이고(%s 과목이 %s%s 채우지는 않음), 둘을 합치면 %s%d학점' % (words(before + now), own, base[0], base[1], own, base[0], '을' if (ord(base[0][-1]) - 44032) % 28 else '를', up, got)}
    elif base: row = {'계산': '앞에서 말한 학점에 더하면(실제로 이수했다고 볼 때)', '답': '%s %s = %d학점%s' % (base[0], ' + '.join(str(x) for x in [base[1], *(a * b for a, b in before + now)]), got, '(더 듣는 과목이 모두 %s에 드는 과목일 때)' % base[0] if wide else '')}
    else: row = {'계산': '말한 과목들의 학점 합(실제로 이수했다고 볼 때)', '답': words(now) + (', 합하면 %d학점' % total(now) if len(now) > 1 else '') + ('. 앞에서 말한 %d학점과 합치면 모두 %d학점' % (total(before), got) if before else '')}
    kinds = [base[0::2]] if base else list(dict.fromkeys(said_requirements(kg, ' '.join(str(t) for t in said[-1 - (1 if before else 0):])))); ids = [kinds[0][1]] if len(kinds) == 1 else []; need = kg.nodes[ids[0]]['attrs'].get('value') if ids else None
    other = [y for t in said for y in re.findall(r'(?<!\d)(\d{2}|20\d{2})\s*학번', str(t)) if y[-2:] != str(kg.curriculum['연도'])[-2:]]   # 다른 학번의 기준은 여기서 견주지 않음
    if isinstance(need, (int, float)) and not other and not apart: row['%s 기준 %s학점과 견주면' % (kinds[0][0], need)] = '%d학점 모자람' % (need - got) if got < need else '학점 합계는 채움%s' % (' — 그 안의 영역·필수 과목 요건은 따로 채워야 함' if kinds[0][0] in ('교양', '균형교양', '기초교양', '전공', '전공필수') else '')
    add = [i for _k, i in here] + [base[2]] if apart else ids[:1] or (list(rows_of(kg).get('졸업학점') or [])[:1] if not (sel.get('nodes') or sel.get('courses') or sel.get('cypher')) else [])
    sel['nodes'] = [*(sel.get('nodes') or []), *(i for i in add if i not in (sel.get('nodes') or []))]
    if sel.get('route') in ('CLARIFY', 'NO_EVIDENCE'): sel['route_from'] = sel['route']; sel['route'] = 'LOOKUP'
    sel['말한 과목의 학점 합'] = row


_LOST = r'(?:버려|버리|날아|날라|날리|없어|사라|소용|의미\s*없|인정|쳐\s*(?:줘|주))'
_EXCESS_ASK = re.compile(r'(?:남는|넘는|넘은|넘긴|넘친|넘치는|초과(?:한|된|하는|분)?)\S{0,3}\s*(?:\d{1,2}\s*(?:학점)?\S{0,2}\s*|(?:거|건|것|게|학점|부분)\S{0,2}\s*)?[^?]{0,10}?(?:' + _LOST[3:-1] + r'|어디|들어가|옮|잔여|빠|어떻게\s*(?:돼|되|처리|계산|인정)|(?:무슨|어느)\s*학점)|(?:남은|나머지)\S{0,2}\s*(?:\d{1,2}\s*(?:학점)?\S{0,2}\s*|(?:거|건|것|게|학점|부분)\S{0,2}\s*)?(?:그냥\s*|다\s*)?(?:' + _LOST[3:-1] + r'|어디(?:로|에)\s*(?:들어가|가|쓰|쳐|계산|인정|넣|포함)|(?:교양\s*)?잔여\S{0,4}\s*(?:들어가|가|넘어가|쳐|인정|채))')
_AREA_SUM = re.compile(r'(균형\s*교양|균교|기초\s*교양|기교)(?:은|는|이|가|을|를|도|만|에서|으로|로)?\s*(?:(?:총|이미|벌써|다\s*해서|합쳐서?)\s*)*(\d{1,2})(?!\s*(?:과목|개|영역|\d))')
_GE_SUM = re.compile(r'(?<![가-힣])교양(?:은|는|이|가|을|를|도|만)?\s*(?:(?:총|이미|벌써|다\s*해서|합쳐서?)\s*)*(\d{2})(?!\s*(?:과목|개|영역|\d))')


def over_area(kg, sel, said):
    """[12-26 F408] '균교 13인데 남는 1은 버려지는 거?'에 교양 42학점 상한을 넘긴 학점의 규정으로 '인정되지 않는다'고 답함 — 기초·균형교양의 기준을 넘긴 학점은 교양 잔여학점을 채운다(담당자 64~65줄).
    [F440] 말한 교양이 42를 넘거나 넘을 만큼이면 붙이지 않음(넘긴 학점은 졸업학점에 안 들어감 — 원문 1쪽 다). '남은 거 어디서 들어야 돼?'는 더 들을 것을 물은 말."""
    q = str(said[-1] if said else '')
    if sel.get('질문 대상') in ('본인 기록', '둘 다') or sel.get('route') not in ('LOOKUP', 'PERSONAL', 'NO_EVIDENCE') or not _EXCESS_ASK.search(q) or re.search(r'상한|42|전공|졸업\s*잔여|자유\s*선택|(?:들어|채워|이수해)야', q) or co.basis(kg, sel)['kind'] != 'current': return
    src = q if _AREA_SUM.search(q) or len(said) < 2 or re.search(r'교양|균교|기교', q) else str(said[-2])
    got = {_SHORT.get(re.sub(r'\s', '', m[1]), re.sub(r'\s', '', m[1])): int(m[2]) for m in _AREA_SUM.finditer(src)}; rows = rows_of(kg); cap = kg.by_role('credit_cap'); top = kg.nodes[cap]['attrs'].get('value') if cap else None
    need = {k: (rows.get(k + ' 학점') or [])[:1] for k in ('기초교양', '균형교양')}; rest = (rows.get('교양 잔여학점') or [])[:1]
    if not got or not rest or not all(need.values()): return
    std = {k: kg.nodes[i[0]]['attrs'].get('value') for k, i in need.items()}; over = [(k, v) for k, v in got.items() if std.get(k) and v > std[k]]
    if not over or top and (sum(max(std[k], got.get(k, 0)) for k in std) > top or any(int(x) > top for t in said for x in _GE_SUM.findall(str(t)))): return
    off = {cap, *kg.targets(cap, '세부 규정')} if cap else set(); left = kg.nodes[rest[0]]['attrs'].get('value')
    sel['nodes'] = list(dict.fromkeys([i for i in sel.get('nodes') or [] if i not in off] + [need[k][0] for k, _v in over] + rest + list(kg.targets(rest[0], '세부 규정')))); sel['route'] = 'LOOKUP'
    sel['넘긴 구분 학점'] = {'계산': '%s 기준을 넘긴 학점이 쓰이는 곳' % '·'.join(k for k, _v in over), '답': '버려지지 않음 — %s은 교양 잔여학점(%s학점 이상)을 채우는 데 들어감%s' % (', '.join('%s %d학점 가운데 기준 %s학점을 넘긴 %s학점' % (k, v, std[k], v - std[k]) for k, v in over), left, '. 교양은 모두 합쳐 %s학점까지 졸업학점으로 인정됨' % top if top else '')}


def cap_kept(kg, note, sel):
    """[12-26 F442] '(교양 45학점 …) 그럼 그 3학점은 성적에서도 빠져요?' — 42학점을 넘긴 교양은 졸업학점에만 안 들어가고 총 취득학점과 성적에는 남는다(원문 1쪽 다, 담당자 186~187줄). 근거는 있었으나 결론을 못 쓰고 막혔다."""
    q, cap = str(note.get('질문') or ''), kg.by_role('credit_cap'); rules = list(kg.targets(cap, '상한 초과 처리')) if cap else []
    if note.get('물은 항목') or not set(rules) & set(sel.get('nodes') or []) or co.basis(kg, sel)['kind'] == 'historical' or not re.search(r'성적|평점|총\s*(?:취득\s*)?학점|취득\s*학점|(?<![가-힣])기록', q) or not re.search(r'빠|사라|지워|삭제|없어|남[아는]|그대로|안\s*들어|포함|반영|들어가|계산', q) or '졸업' in re.sub(r'졸업\s*잔여', '', q): return None
    v = kg.nodes[cap]['attrs'].get('value')
    return {'계산': '교양 %s학점을 넘긴 학점이 성적·총 취득학점에 남는지' % v, '답': ('아님, 빠지지 않고 남음' if re.search(r'빠[지져졌진]|사라|지워|삭제|없어|안\s*들어', q) and not re.search(r'안\s*(?:빠|사라|지워|없어)|남[아는]', q) else '남음(빠지지 않음)') + ' — 총 취득학점과 성적에는 그대로 인정됨. 졸업학점에만 들어가지 않고, 졸업 잔여학점으로도 인정되지 않음'}


_OUR_COURSES = re.compile(r'(?:우리|저희|컴공|컴퓨터\s*공학)\s*(?:학?과)?\s*(?:에서|가|는|서|꺼|거)?\s*(?:여는|연|열고\s*있는|개설하는|개설한|개설된|열리는|하는|운영하는)\s*(?:과목|수업|강의|거|것|게|건)')


_TWO = r'|두\s*개|둘\s*다|2\s*개|같이\s*(?:전공|하)|병행|투\s*전공|더블|하나\s*더|전공\s*(?:을|를)?\s*(?:추가|하나)'; _CAME = r'|왔|온\s|온지|오게|넘어|갈아|건너|이동|소속|원래|다니다|다녔'      # [rev27 A10] 학생이 돌려 말한 신분
_STATUS = {'부전공': r'부전|부\s*전공|복수|복전|다전공|2\s*전공|제\s*2|이중' + _TWO, '복수전공': r'부전|부\s*전공|복수|복전|다전공|2\s*전공|제\s*2|이중' + _TWO, '연계전공': r'연계|융합|다전공' + _TWO, '융합전공': r'융합|연계|다전공' + _TWO,
           '전과': r'전과|옮|바꾸|바꿔|바꿨|바꾼|바뀌|변경|포기|타\s*(?:학)?과|다른\s*(?:학)?과|들어오|들어온|들어왔|들어가|입학' + _CAME, '편입': r'편입|옮|전문대|타대|방통대|다른\s*(?:대|학교)|들어오|들어온|들어왔|들어가|입학|졸업하고' + _CAME, '재입학': r'재입학|다시|자퇴|제적|입학|돌아|그만|관두|관뒀|복학|휴학'}


def unsaid_status(sel, said, answers):
    """[12-26 F431] '(21학번이면 교양 몇 학점이야?) 전필은?'의 풀이가 '2026 교육과정으로 전과할 경우 …', '봉림소프트웨어전 나가면 …'의 풀이가 '봉림소프트웨어전(부전공)을 …' — 학생도 앞 답도 말하지 않은 신분·전공유형을 풀이에서 뺀다. 이수 내역이 없는 대화만."""
    read = str(sel.get('question_resolved') or '')
    if not read or sel.get('질문 대상') is not None: return
    told = ' '.join(map(str, [*(said or []), *(answers or [])])); new = read
    for w, ok in _STATUS.items():
        if w not in new or re.search(ok, told): continue
        new = re.sub(r'\s*\(\s*%s(?!능력)[^()]{0,12}\)' % w, '', new)
        new = re.sub(r'(?:(?:19|20)\d\d(?:학년도)?\s*교육과정(?:으로|에)\s*)?(?<![가-힣])%s(?:(?:할|한|하는|했을)\s*(?:경우|때|학생|상황)(?:에는|에서|에|의|이|은)?|하면)\s*' % w, '', new)
    if new != read and new.strip(): sel['question_resolved'] = new; sel['풀이에서 뺀 신분'] = read


_GE_TOO = re.compile(r'\s*(?:(?:그럼|그러면|근데|그리고|혹시)\s*)*교양(?:\s*(?:과목|수업|쪽))?(?:(?:은|는|도|엔|에는|에도)?\s*(?:(?:따로|혹시|하나도)\s*)?(?:없|있|안\s*(?:열|해|하)|여는|열어|열리|뭐)\S{0,6}|(?:도|에도)\S{0,2}|(?:은|는|엔|에는)(?:요)?)?\s*[?？!.~]*')      # [rev27 A13] '교양은 몇학점이야'·'교양은 42까지야'는 아님


def our_courses(kg, sel, q, said=()):
    """[12-26 F418] '우리 과에서 여는 과목 뭐 있어?'에 교양까지 모든 과목을 늘어놓음 — 교양을 말하지 않았으면 학과의 전공 교과목 편성표에 있는 과목이다."""
    if said and len(said) > 1 and _OUR_COURSES.search(str(said[-2])) and _GE_TOO.fullmatch(q) and sel.get('route') in ('LOOKUP', 'NO_EVIDENCE') and not sel.get('courses'):      # [12-26 F433] '(우리 과가 여는 수업 알려줘) 교양은 없어요?'에 모든 교양 과목을 늘어놓음
        table = [i for i, n in kg.nodes.items() if n['kind'] == '과목 묶음' and any(f.get('label') == '표에 기재된 개설학과' for f in n.get('facts') or [])]
        if table: sel['nodes'] = table; sel['cypher'] = None      # [12-26 F472] 교양 요건 전체를 근거로 주면 이수 구조만 답함
        sel['학과가 여는 교양'] = True; sel['list_courses'] = False; sel['route'] = 'LOOKUP'; sel['풀이에서 되돌린 이름'] = {'앞': sel.get('question_resolved'), '뒤': None}
        sel['question_resolved'] = '%s — %s가 여는 과목에 교양도 있는지 묻는다' % (q.strip(), kg.curriculum.get('학과')); return
    if sel.get('route') != 'LOOKUP' or not sel.get('list_courses') or sel.get('courses') or sel.get('cypher') or not _OUR_COURSES.search(q) or re.search(r'교양|균교|기교|확교|전공|전필|전선|영역', q): return
    ge, major = (rows_of(kg).get('교양 학점') or [None])[-1], (rows_of(kg).get('전공 학점') or [None])[-1]; nodes = sel.get('nodes') or []
    if ge not in nodes or major not in nodes: return
    sel['nodes'] = [n for n in nodes if n != ge]; sel['풀이에서 되돌린 이름'] = {'앞': sel.get('question_resolved'), '뒤': None}
    sel['question_resolved'] = '%s — %s가 여는 과목(전공 교과목 편성표의 과목)이 무엇인지 묻는다' % (q.strip(), kg.curriculum.get('학과'))


def unsaid_area(kg, sel, said):
    """[12-26 F414] '(ai 교양 추천) 2학기에만 하는 것도 있어?'의 조회에 아무도 말하지 않은 영역 조건이 붙어 다른 영역의 과목이 빠짐 — 이름으로 찾는 조회이고 영역을 이 대화의 질문도 풀이도 말하지 않았으면 그 조건을 뺀다."""
    c = sel.get('cypher')
    if not isinstance(c, str) or not re.search(r'\.이름\s+CONTAINS', c) or re.search(r'\bOR\b[^()]*\.영역|\.영역\s*(?:=|CONTAINS)\s*\'[^\']*\'\s*OR\b|\bNOT\b[^()]{0,20}\.영역', c): return
    m = re.search(r"\s+AND\s+(\w+)\.영역\s*=\s*'([^']+)'|(?<=WHERE)\s+(\w+)\.영역\s*=\s*'([^']+)'\s+AND", c)
    if not m or len(re.findall(r'\.영역', c)) != 1: return
    flat = lambda s: re.sub(r'[^가-힣A-Za-z0-9]', '', str(s or '')); area = flat(m[2] or m[4]); told = flat(' '.join(map(str, said or [])) + ' ' + str(sel.get('question_resolved') or ''))
    if area[:3] in told or '영역' in told: return
    sel['cypher'] = c[:m.start()] + ('' if m[2] else ' ') + c[m.end():]; sel['말하지 않은 영역 조건을 뺌'] = m[2] or m[4]
    if area[:3] in flat(sel.get('cypher_meaning')): sel['cypher_meaning'] = str(sel.get('question_resolved') or '')      # 조회 설명에도 그 영역이 적혀 있음


def called(kg, sel):
    """[12-26 F505] '공학수학1 언제 열려?' — 뜻이 같은 한 글자로 이은 과목(공업수학1)인데 풀이가 학생의 말 그대로라, 근거가 있어도 '다른 과목'이라며 자료에 없다고 답함. 소리가 비슷한 표기(데이터·데이타)는 그대로 둔다."""
    from .query_repair import _KEY, _jamo
    for r in sel.get('linked_names') or []:
        got = [str(x)[3:] for x in r.get('더한 것') or [] if str(x).startswith('과목 ')]; text = str(r.get('원문 이름') or '')
        if len(got) != 1 or got[0] not in kg.courses or '한 글자 다' not in str(r.get('연결 방식')): continue
        name = kg.courses[got[0]]['name']; a, b = _KEY(text), _KEY(name)[:len(_KEY(text))]; gap = [(x, y) for x, y in zip(a, b) if x != y]
        if len(a) != len(b) or len(gap) != 1 or not all('가' <= c <= '힣' for c in gap[0]) or _jamo(gap[0][0]) & _jamo(gap[0][1]): continue
        read = str(sel.get('question_resolved') or '')
        if text in read and name not in read: sel['풀이에서 되돌린 이름'] = {'앞': read, '뒤': None}; sel['question_resolved'] = read.replace(text, "%s(학생이 쓴 이름은 '%s')" % (name, text), 1)
        if text in str(sel.get('cypher_meaning') or ''): sel['cypher_meaning'] = str(sel['cypher_meaning']).replace(text, name)


_KO_COUNT = {'한': 1, '두': 2, '세': 3, '네': 4, '다섯': 5, '여섯': 6, '일곱': 7, '여덟': 8, '아홉': 9, '열': 10}
_SAID_COUNT = re.compile(r'(?<![\d.~∼\-])(\d{1,3}|%s)\s*(번|회|차례|학점)(?!\s*(?:째|짜리|중에|과목|문제))(?!\s*(?:이나|넘게|정도|이상|다|모두|씩|만)?\s*(?:을|를)?\s*(?:(?:들었|했|받았|이수했|채웠|땄|신청했|수강했)(?!다고|다던|다는|다며|다면|대)|(?:들은|받은|이수한|채운|딴)\s))' % '|'.join(_KO_COUNT))


def old_requirement(kg, sel, utterance):
    """[12-26 F516] '(심층상담 몇 번 했지) 그거 6번 해야 된다는 말 있던데'에 6번이라는 규정은 자료에 없다고 답함 — 질문이 말한 횟수·학점이 지금 기준이 아니라, 19쪽 경과조치가 해제한 옛 요건의 값과 같으면(고른 항목에 '과거 요건 해제'로 이어졌거나 그 요건의 이름을 질문이 말함) 그 조항도 근거로.
    학생이 이미 한 횟수('6번 했어')와, 이전 학번·교육과정을 말해 표 대조에 그 조항이 들어가는 질문은 그대로 둔다."""
    slots, year = sel.get('slots') or {}, kg.curriculum['연도']
    if sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE') or any(v is not None and v not in (year, [year, year]) for v in (slots.get('admission_year'), slots.get('curriculum_year'))): return
    said = {(int(n) if n.isdigit() else _KO_COUNT[n], '학점' if u == '학점' else '회') for n, u in _SAID_COUNT.findall(re.sub('|'.join([r'\s*'.join(map(re.escape, re.sub(r'\s+', '', c['name']))) for c in kg.courses.values() if re.search(r'\d$', c['name'])] or ['(?!)']), ' ', str(utterance or '')))}
    if not said: return
    picked = list(sel.get('nodes') or []) + ['C.' + c for c in sel.get('courses') or []]; told = re.sub(r'\s+', '', '%s %s' % (utterance, sel.get('question_resolved') or '')).upper(); add = []
    for t, n in kg.nodes.items():
        if n['kind'] != '경과조치 항목' or t in picked or not kg.applies(t) or '해제' not in str(n['attrs'].get('effect')): continue
        linked = [d for d in kg.targets(t, '경과조치가 같은 대상의 과거 요건 해제') if d in picked]
        for name, value in (n['attrs'].get('values') or {}).items():
            m = re.match(r'\s*(\d+)\s*(회|번|학점)', str(value)); key = (int(m[1]), '학점' if m[2] == '학점' else '회') if m else None
            if key not in said or not linked and re.sub(r'\s+', '', str(name)).upper() not in told: continue
            if any(key[0] == v for d in linked for v in kg.nodes[d]['attrs'].values() if type(v) is int): continue      # 지금 기준과 같은 수
            add.append(t); break
    if add: sel['nodes'] = list(sel.get('nodes') or []) + add; sel['옛 요건의 숫자'] = add


_UNIT_WORD = r'(?:거|건|것|과목|수업|강의|전공\s*필수|전필|전공\s*선택|전선|전공|필수|(?:기초|균형|확대)?\s*교양|기교|균교|확교)'
_LEFT_COURSE = re.compile(r'(?:만(?:은|이)?|\s*(?:딱\s*)?(?:하나|둘|셋|(?:두|세|네|[2-9])\s*(?:개|과목))만?)\s*(?:(?:아직|지금|현재|여태|유일하게)\s*(?:도\s*)?)*(?:(?:안|못)\s*(?:%s|들음|함(?![가-힣])|이수함|남(?:았|은|음|아))|(?:이수|수강)\s*(?:를\s*)?(?:안|못)\s*(?:했|한|함)|미이수|남(?:았|음|은\s*(?:상태|거|게|것)|아\s*(?:있|서)))' % _DID
                          + r'|\s*밖에\s*(?:(?:아직|지금|현재|여태|유일하게)\s*(?:도\s*)?)*(?:안|못)\s*남(?:았|은|음|아)'      # [12-27 F560] '운영체제밖에 안 들었어'는 그것만 들었다는 말
                          + r'|(?:만\s*)?(?:빼(?:고|곤|면)|뺀|말[고곤]|제외(?:하고|하곤|하면|한)|이?외(?:에|엔)|남(?:기고|겨\s*[두놓]고))(?:는|도)?\s*(?:(?:나머지|다른|그\s*외)(?:는|은|도)?\s*)?(?:%s\S{0,2}\s*)?(?:\d{1,2}\s*(?:개|과목)\S?\s*)?(?:(?:이미|벌써)\s*)?(?:싹\s*)?(?:다|전부|모두|싹)\s*(?:%s|이수함|들음|함(?![가-힣])|끝났|완료)' % (_UNIT_WORD, _DID))
_PART_ONLY = re.compile(r'[1-4]\s*학년\s*(?:때|에|거|꺼|과목|까지|동안|전공|교양|전필|전선|[12]\s*학기)|[12]\s*학기(?!\s*째)|학기에|이번|지난|저번|작년|재작년|올해|계절|방학|(?<!\d)[1-4]\s*-\s*[12](?!\d)|[1-3]\s*학년\s*(?:인데|이고|이야|이에요|예요|올라|되|생|마치|끝)|\d\s*학점\s*짜리')      # [12-27 F560]
_NOT_TAKING = re.compile(r'시험|기말|중간고사|과제|퀴즈|장바구니|재수강|교재|전공책|휴강|확실|기억|신청\s*(?:할\s*)?때|신청했|A\s*\+|에이쁠')      # [12-27 F560] 시험·수강신청 이야기는 이수가 아님


def _names_before(kg, head):
    """글 끝에 이어 적은 과목 이름('나 운영체제랑 졸논')을 뒤에서부터 읽는다 → ([학수번호], 그 앞의 글). 하나라도 과목 하나로 정해지지 않으면 ([], 글)."""
    from .confirm import resolve_name
    out, text = [], head
    while True:
        head = re.sub(r'\s*(?:(?:이렇게|딱)\s*)?(?:하나|둘|셋|(?:한|두|세|네|[2-9])\s*(?:개|과목))?\s*$', '', head) if not out else head.rstrip()
        head = re.sub(r'(?<=[가-힣A-Za-z0-9])\s*(?:과목|수업|강의)$', '', head); hit = None
        for i in [m.start() for m in re.finditer(r'(?:(?<=[\s,·/+&])|^)[^\s,·/+&]', head)][-6:]:      # 긴 것부터 — 띄어 쓴 이름('인공지능과 디지털사회')
            r = resolve_name(kg, head[i:])
            if r['종류'] == '과목' and len(r['대상']) == 1 and r['방식'] != '언급 안의 과목명': hit = (i, r['대상'][0]); break
        if not hit: return (out, head) if out and not joined else ([], text)
        out.insert(0, hit[1]); head = head[:hit[0]].rstrip(); j = _AREA_JOIN.search(head); joined = bool(j); head = head[:j.start()] if j else head


def _opens_at(c):
    """원문 편성표의 개설 때 — '3학년 2학기', 교양은 학년 없이 '1학기·2학기'."""
    y, t = str(c['attrs'].get('year') or ''), str(c['attrs'].get('term') or ''); when = '·'.join(_TERMS.get(t, [t] if t else []))
    return ' '.join(x for x in ('전 학년' if y == '전' else '·'.join(y.split('.')) + '학년' if y else '', when) if x)


def only_left(kg, sel, q):
    """[12-27 F560] '나 운영체제랑 졸논 빼고는 다 들었거든. 남은 건 몇 학년 몇 학기에 열려?'를 그 두 과목을 뺀 나머지로 거꾸로 읽어, 이미 들었다는 7과목을 답함 — 이것만 빼고 다 들었다는 말은 그 과목들만 남았다는 말이다(영역은 F535).
    과목 이름을 하나라도 알아듣지 못하면 다루지 않는다. 이수 내역이 있는 대화에서는 이수 여부와 값을 기록이 정하므로 거꾸로 된 풀이만 바로잡는다."""
    from . import grad_context as GC, said_credits as SD
    own = sel.get('질문 대상') is not None
    if sel.get('질문 대상') == '다른 사람' or _NOT_TAKING.search(q) or sel.get('route') not in ('LOOKUP', 'PERSONAL', 'NO_EVIDENCE', 'CLARIFY') or re.search(r'면제|정원|마감|자리|튕|신청\S{0,2}\s*(?:못|실패|놓)|줄\s*알|생각했|착각|듣는\s*중|수강\s*중|듣고\s*있', q): return
    if sel['route'] in ('NO_EVIDENCE', 'CLARIFY') and not any(re.search(_ASPECT[k][0], q) for k in ('때', '학점', '번호', '영문명')): return      # '졸논만 남았는데 휴학해도 돼?' — 과목 정보를 묻지 않았으면 자료에 없는 질문 그대로
    for sent, m in _left_said(q, _LEFT_COURSE):
        if _PART_ONLY.search(sent[:m.end()]) or GC._OTHERS.search(sent) or re.match(r'어야|\s*(?:사람|학생|애(?:들)?|경우)|\s*나요?\s*$', sent[m.end():]): continue      # '1학년 때 이산수학만 못 들었어' — 그때의 일 · '다 들었어야 해?' · '다 들은 사람은'
        codes, before = _names_before(kg, sent[:m.start()]); codes = list(dict.fromkeys(codes))
        if not codes or any(c['id'][2:] not in codes for c in _courses_in(kg, q)): continue      # 다른 과목도 말한 글은 그대로
        cs = [kg.courses[c] for c in codes]; names = [c['name'] for c in cs]; read, cy = str(sel.get('question_resolved') or ''), str(sel.get('cypher') or '')
        sel['courses'] = codes + [c for c in sel.get('courses') or [] if c not in codes]
        if any(n in cy for n in [*names, *(str(c['attrs'].get('code')) for c in cs)]) and re.search(r'\bNOT\b|<>|!=', cy, re.I): sel['거꾸로 뺀 조회'] = cy; sel['cypher'] = sel['cypher_meaning'] = None
        out = re.search(r'제외|빼고|빼면|뺀|말고|이?외(?:에|의)', read); rest = not re.search(r'(?:안|못)(?!\s*남)|미이수', m[0]); after = q[q.index(sent) + m.end():]      # [12-27 F560] rest: 나머지는 다 들었다고도 말함('~만 못 들었어'에는 그 말이 없음)
        asked = {re.sub(r'^.+(?=(?:교양|전공)$)', '', SD.area_of(w[1])) for w in SD._AREAS.finditer(after)} | set(re.findall(r'졸업\s*학점|총\s*학점', after))
        other = read and asked and not any(a in str(c['attrs'].get('classification')) for a in asked for c in cs)      # '졸업논문만 남았는데 교양은 몇 학점이야?' — 다른 구분을 물었으면 고르기의 풀이 그대로
        if not other and (not all(n in read for n in names) or out and not re.search(r'이수했|이수한|이수하였|이수하고|들었|들은|수강했|수강한|마쳤|마친|끝냈|채웠|충족', read[out.end():])):
            sel['풀이에서 되돌린 이름'] = {'앞': read, '뒤': None}; sel['question_resolved'] = '%s — 학생은 %s만 아직 이수하지 않았%s고 말했다%s' % (q.strip(), '·'.join(names), '고 나머지는 이미 이수했다' if rest else '다', '. 이수 여부는 이수 내역의 값을 따른다' if own else '. 남은 과목은 이 %d과목이다' % len(cs) if rest else '')
        if own: return
        group = next((g for g, n in kg.nodes.items() if n['kind'] == '과목 묶음' and n['attrs'].get('choose') == '모두' and kg.applies(g) and len(kg.targets(g, '포함')) > len(cs) and all('C.' + c in kg.targets(g, '포함') for c in codes)), None)
        whole = group and co.basis(kg, sel)['kind'] == 'current' and not (re.search(r'중에|가운데|에서|관련|계열|쪽', before) and not re.search(r'필수|전필', before)); size = len(kg.targets(group, '포함')) if group else 0
        kind = next((k for k in (str(c['attrs'].get('classification')) for c in cs)), '')
        free = [kg.nodes[x]['name'] for x in kg.targets(group, '포함') if x[2:] not in codes and kg.nodes[x]['attrs'].get('credits') == 0] if whole else []
        left = '%s %d과목 가운데 나머지 %d개%s' % (kind, size, size - len(cs), '(0학점인 %s 포함)' % '·'.join(free) if free else '') if whole else '나머지'
        sel['남았다고 말한 과목'] = {'계산': '아직 이수하지 않았다고 말한 과목', '답': ', '.join('%s(%s %s학점, 개설 %s)' % (c['name'], c['attrs'].get('classification'), c['attrs'].get('credits'), _opens_at(c)) for c in cs) + (' — 이 %d과목%s뿐이고, %s는 이미 이수했다고 말함' % (len(cs), '(모두 %s학점)' % sum(c['attrs'].get('credits') or 0 for c in cs) if len(cs) > 1 else '', left) if rest else '')}
        if sel['route'] in ('NO_EVIDENCE', 'CLARIFY'): sel['route_from'] = sel['route']; sel['route'] = 'LOOKUP'
        return


def _doing(tail):
    """[12-27 F561] 신분·전공유형 뒤의 말 — 안 한다('-'), 정하지 않았다('?'), 한다('+')."""
    return '-' if re.search(r'않|안\s*(?:하|할|함|해|한)|못\s*(?:하|했|한|함)|없|말고|아닌|아니|제외|포기|취소|떨어|탈락|실패|관심|그만|중도|접', tail) else '?' if re.search(r'고민|할지|여부|미정|예정|나중|다음', tail) else '+'


def type_back(kg, sel, q, said, answers):
    """[12-27 F561] '복전은 안할건데 경영학과 전공수업은 …'의 풀이가 '복학하지 않고 …', '부전하는 내 동기'의 풀이가 '복학생인 동기' — 이 교육과정에 적용되지 않는 전공유형의 줄임말(그래프 이름에서: 복전 → 복수전공)을 학생이 말하지 않은 신분(그래프의 학생 유형)으로 풀이했으면 본말로 되돌린다.
    그것을 하겠다는 말은 short_type(F308)이 먼저 범위 밖으로 안내하므로, 여기 남는 것은 안 한다고 말한 글이다.
    '복전은 안 하는데 1년 쉬고 가면 …'의 풀이 '복학하면'처럼 실제 신분을 말한 풀이는 그대로 둔다 — 풀이의 신분이 하나이고, 줄임말과 그 신분을 한다·안 한다가 같을 때만."""
    read, told = str(sel.get('question_resolved') or ''), ' '.join(map(str, [*(said or []), *(answers or [])]))
    names = [x if x.endswith('전공') else x + '전공' for i, n in kg.nodes.items() if n['kind'] == '전공유형' and not kg.applies(i) for x in re.findall(r'[가-힣]{2,3}', (re.search(r'\(([^)]*·[^)]*)\)', n['name']) or ['', re.sub(r'\s+', '', n['name'])])[1])]
    types = {n['name'][:-1]: i for i, n in kg.nodes.items() if n['kind'] == '학생 유형' and re.fullmatch(r'[가-힣]{2,3}생', n['name']) and n['name'][:-1] in read}
    if len(types) != 1 or re.search(r'쉬|상근|공익|복무|소집|다시|일본|중국|베트남|몽골|외국|나라|한국어|[가-힣]인(?:인데|이고|이에요|이야)', told): return
    (w, i), = types.items()
    if w in told or re.search(_STATUS.get(w, r'휴학|군대|입대|제대|전역|돌아'), told): return
    for name in names:
        k = name[0] + '전'; short = re.search(r'(?<![가-힣])%s(?!공)(.{0,14})' % k, q)
        if not re.fullmatch(r'[가-힣]{1,2}전공', name) or sel.get('route') == 'OUT_OF_SCOPE' or not short or k in read or name in re.sub(r'\s+', '', read) or _doing(short[1]) != _doing(re.search(w + r'(.{0,14})', read)[1]): continue
        back = lambda t: re.sub(w + r'(?:(를|는|가|와|로)(?![가-힣]))?', lambda m: name + _JOSA.get(m[1], ''), re.sub(w + '생', name + ' 학생', t))
        sel['풀이에서 되돌린 이름'] = {'앞': read, '뒤': None}; sel['question_resolved'] = back(read); sel['nodes'] = [x for x in sel.get('nodes') or [] if x != i]
        if w in str(sel.get('cypher_meaning') or ''): sel['cypher_meaning'] = back(str(sel['cypher_meaning']))
        return


# 다른 학과가 여는 전공과목을 말한 자리 — '경영학과 전공수업'·'다른 과 전공'·'타과 수업'. '다른 전공 과목'은 우리 학과의 다른 전공과목일 수 있어 뺀다
_OUTSIDE = re.compile(r'(?<![가-힣])(?:(?:다른|딴|타)\s*(?:학과|과(?!목|정|제))|타\s*전공|(?P<dept>[가-힣]{2,9}?)(?:학과|공과|과(?=\s*(?:전공|전필|전선))|학(?=\s*전공\s*(?:과목|수업|강의))))(?:\s*에서\s*(?:여는|열리는|하는|듣는|개설(?:하는|한|된))|의)?\s*(?P<what>(?:전공|전필|전선)(?:\s*(?:필수|선택))?\s*(?:과목|수업|강의|거|꺼|것)?|과목|수업|강의|거(?=\s*(?:들|수강|신청))|꺼|것(?=\s*(?:들|수강|신청)))')
_NOT_OUTSIDE = re.compile(r'컴퓨터|컴공|(?:우리|저희|본|같은|이|그|무슨|어느|어떤|몇|해당|각|여러|모든|관련|개설|주관|전|현|문|비교|야간|계약|소속|본인|자기|자신|원래|주전공|학부제|대학|대|입)$|^(?:결|효|성|교|공)$')      # [12-27 F562]
_MAY_HAVE = re.compile(r'들을\s*수|들어도|들으면|들어\s*(?:보|볼)|듣고\s*싶|들으려|듣는\s*(?:거|것|게|건)|수강|신청|막[혀혔힌아]|못\s*(?:듣|들)|안\s*(?:되|돼|된)|가능|인정|쳐\s*(?:줘|주|줌)|들어가|학점으로|이수|잡[혀히]|제한|허용|금지')

_OTHER_CASE = re.compile(r'전과(?!목|정)|편입|재입학|전적대|(?:이전|전|예전|다른|타)\s*(?:학교|대학)(?!\s*교육)|교환\s*학생|사이버|학점\s*은행|청강|시간\S{0,4}\s*겹|출석|(?:상대|절대)\s*평가|장학|등록금|학사\s*경고|계절|원격|온라인')      # [12-27 F562] 단일전공 학생이 정규 학기에 듣는 타 학과 전공의 인정 규정으로 답할 수 없는 것


def outside_major(kg, sel, q):
    """[12-27 F562] '(복전은 안할건데) 경영학과 전공수업은 들을수있음? 막혀있나'·'계절학기에 다른 학과 전공 들을 수 있어?'에 규정이 없다고 답함 — 다른 학과가 여는 전공과목은 자유선택으로 이수할 수 있다는 규정(학사담당자 73~78줄)이 그래프에 있는데 고르기가 고르지 않았다.
    그 규정은 '선택 대상' 값에 다른 학과의 전공과목이 든 것으로 찾는다. 남의 학과 이름에서 나온 학생 조건(계열)과, 이 학과에 해당하지 않는 규정은 뺀다. 다른 학과 학생이 묻는 글과 교양·부전공을 묻는 글은 그대로 둔다. 부전공·복수전공 학생에게 적용되는 것은 범위 밖 안내 그대로."""
    kind = re.search(type_words(kg) + r'(.{0,14})', q)
    if _OTHER_CASE.search(q) or kind and _doing(kind[1]) != '-' or any((kg.nodes.get(n) or {}).get('kind') == '전공유형' and not kg.applies(n) for n in sel.get('nodes') or []): return
    m = next((x for x in _OUTSIDE.finditer(q) if not (x['dept'] and _NOT_OUTSIDE.search(x['dept']))), None)
    if not m or m['dept'] and re.match(m['dept'] + r'학(?!과)', m[0]) and any(re.sub(r'\s', '', c['name']) == m['dept'] + '학' for c in kg.courses.values()) or sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE', 'CLARIFY') or sel.get('courses') or sel.get('질문 대상') in ('본인 기록', '다른 사람') or not _MAY_HAVE.search(q) or other_student(q) or re.search(r'교양|균교|기교|확교|대체|재수강|동일\s*과목|요건|졸업\s*학점|(?:언제|방법|절차|기간)\S{0,3}\s*(?:신청|등록)|(?:신청|등록)\S{0,3}\s*(?:언제|어떻게|방법|절차|기간)|(?:뭐|뭘|무슨|어떤|어느)\S{0,2}\s*(?:들|있|과목|수업|강의|게|거)|추천|목록', q) or _PEOPLE.search(q): return      # 신청 방법·남의 학과 과목 목록은 자료에 없음
    rule = [n for n, cs in kg.claims.items() if kg.applies(n) and (kg.nodes.get(n) or {}).get('kind') == '규정' and any(c.get('관계') == '선택 대상' and any('다른 학과' in str(v) for v in (c['값'] if isinstance(c.get('값'), list) else [c.get('값')])) for c in cs)]
    nodes = list(sel.get('nodes') or [])
    if not rule or set(rule) & {*nodes, *(t for n in nodes for t in kg.targets(n, '세부 규정'))}: return
    flat = lambda t: re.sub(r'\s+', '', str(t or '')); here = flat(m[0]); off = {n for n in nodes if not kg.applies(n)}
    for k, quotes in list((sel.get('slot_quotes') or {}).items()):
        if quotes and all(flat(x.get('quote')) and flat(x['quote']) in here for x in quotes if isinstance(x, dict)): off.add((sel.get('slots') or {}).pop(k, None)); sel['slot_quotes'].pop(k); sel['남의 학과 이름에서 나온 조건'] = k
    sel['nodes'] = rule + [n for n in nodes if n not in off]; sel['다른 학과 전공과목의 규정'] = rule
    for k in ('mentions', 'unresolved_mentions', 'linked_names'):      # 과목 이름이 아니라 '남의 학과의 전공과목'을 이른 말
        if sel.get(k): sel[k] = [x for x in sel[k] if not (flat(x.get('언급') or x.get('원문 이름')) if isinstance(x, dict) else flat(x)) or not ((flat(x.get('언급') or x.get('원문 이름')) if isinstance(x, dict) else flat(x)) in here or here in (flat(x.get('언급') or x.get('원문 이름')) if isinstance(x, dict) else flat(x)))]
    if not sel.get('unresolved_mentions'): sel.pop('unresolved_mentions', None)
    if sel['route'] != 'LOOKUP': sel['route_from'] = sel['route']; sel['route'] = 'LOOKUP'


def year_back(kg, sel, q):
    """[12-27 F563] 고르기가 학점으로 옮긴 교육과정 연도('내 학점 26 기준으로 다시 계산해달라고는 못해?')를 되돌린 뒤(selection.parse), 풀이의 '26학점'과 그 숫자 때문에 고른 경로(말한 학점을 견줌)도 함께 바로잡는다."""
    years, read = [g for g in sel.get('연도로 되돌린 숫자') or [] if g['말'] in q], str(sel.get('question_resolved') or '')
    if any(re.search(r'(?<![\d.])%s\s*(?:학점|점(?!수))' % g['수'], read) and not re.search(r'(?<![\d.])%s\s*(?:학점|점(?!수))' % g['수'], q) for g in years): sel['풀이에서 되돌린 이름'] = {'앞': read, '뒤': None}; sel['question_resolved'] = '%s — %s. 이수한 학점 수가 아니다' % (q.strip(), ', '.join('"%s": 연도를 말한다(%s)' % (g['말'].strip(), g['뜻']) for g in years))
    if years and sel.get('route') == 'PERSONAL' and sel.get('질문 대상') is None and not (sel.get('credit_observations') or sel.get('number_links') or sel.get('said_credits')) and not re.search(r'졸업\s*(?:\S{1,3}\s*)?(?:돼|되|될|가능|할\s*수)|판정', q): sel['route_from'] = 'PERSONAL'; sel['route'] = 'LOOKUP'


_MARKS = '①②③④⑤⑥⑦⑧⑨'


def _axes(kg, nid):
    """두 목록을 견주는 표(연계표) → [(목록 이름, 항목 이름들, {자료의 번호: 항목})] 두 개. 자료의 번호: 이름 끝의 번호('학과 교육목표 4')나 원문 목록의 ①(전공능력). 번호가 없으면 {}."""
    from .table_groups import crossed
    g = crossed(kg, nid); m = g and re.fullmatch(r'(.+?)(?<!학)[와과]\s+(.+?)\s*연계표', re.sub(r'\([^)]*\)|\s*\d+~\d+', '', kg.name(nid)))
    if not m: return []
    flat = lambda t: re.sub(r'\s', '', str(t)); marks = {flat(r.get('label')): _MARKS.index(t[0]) + 1 for n in kg.nodes.values() for r in n.get('member_rows') or [] for t in [str((r.get('values') or {}).get('규정 원문') or '')] if t[:1] and t[0] in _MARKS}
    out = []
    for name, items in zip(m.groups(), (g['행마다 칸 값별 이름'], g['열마다 칸 값별 이름'])):
        got = {i: (lambda e: int(e[0]) if e else marks.get(flat(i)))(re.search(r'\d+$', flat(i))) for i in items}
        out.append((name, list(items), {v: k for k, v in got.items()} if None not in got.values() else {}))
    return out


def by_number(kg, sel, q, said, answers):
    """[12-27 F564] '(학과 교육목표 4가지 → 4번이랑 연계성 높은 전공능력은) 대학 교육목표 중엔 4번이 어디랑 젤 가까워'를 '대학 교육목표 중 4번(소통적 감성인)'으로 읽음 — 대학 교육목표에는 번호가 없다.
    번호가 있는 목록은 자료의 번호를, 번호가 없는 목록은 앞 답이 매긴 번호를 쓴다. 풀이가 어느 쪽 번호도 없는 목록에 번호를 붙였으면, 같은 표에서 번호가 있는 맞은편 목록의 그 번호로 되돌린다.
    질문이 그 목록의 이름을 스스로 말했고, 이 대화에 그 목록의 항목이 늘어놓인 적이 없을 때만 — 늘어놓은 뒤의 '3번'은 그 셋째 항목일 수 있다."""
    if re.search(r'(?:세|네|다섯|[3-5])\s*(?:개|가지)\s*(?:중|가운데)|마지막|첫', q): return
    hit = re.findall(r'(?<![\d.])(\d)\s*번(?!째|\s*(?:이나|이상|까지|만|더|씩|정도|들[었어은을]|했|해야|하[면고는]|재?수강))', q); read = str(sel.get('question_resolved') or '')
    if len(hit) != 1 or not re.search(r'연계|연관|연결|관련|가까|가깝|이어|맞[는닿]|통하', q + read): return
    n, flat, found = int(hit[0]), lambda t: re.sub(r'\s', '', str(t)), []; past = flat(' '.join([*(str(t) for t in said[:-1]), *(str(a) for a in answers or [])]))
    for nid in sel.get('nodes') or []:
        two = _axes(kg, nid) if nid in kg.nodes else []
        for (name, items, nums), (other, _i, theirs) in zip(two, two[::-1]):
            own = [w for w in name.split() if w not in other.split()]; far = [w for w in other.split() if w not in name.split()]; tail = name.split()[-1]
            title = r'\s*'.join(name.split()) if tail in other.split() else r'(?:%s\s*)?%s' % (r'\s*'.join(name.split()[:-1]), tail)
            gloss = re.search(r'(?<!\d)%d\s*번?\s*\(([^)]+)\)' % n, read); bare = [flat(i.split('(')[0]) for i in items]
            head, last = r'\s*'.join(name.split()[:-1]), tail[:2] + r'\s*' + tail[2:]; called = r'%s\s*(?:%s\s*)?%s' % (head, tail[:2], tail[2:]) if tail in other.split() else r'%s|%s\s*표' % (last, tail[2:])
            if not re.search(called, q) or any(sum(re.sub('역량$', '', b) in flat(re.sub(r'\*', '', str(t))) for b in bare) >= 2 for t in [*said, *(answers or [])]): continue      # [12-27 F564]
            if nums or n not in theirs or not (re.search(title + r'\s*(?:중\S*|가운데\S*|의)?\s*%d\s*번' % n, read) or gloss and any(b in flat(gloss[1]) or flat(gloss[1]) in b for b in bare)): continue
            if any(re.search(r'(?:^|\n)[\s*\-]*(?:%d\s*[.)]|%s)[\s*]*%s' % (n, _MARKS[n - 1], r'\s*'.join(b)), str(a)) for a in answers or [] for b in bare): continue      # 앞 답이 번호를 매겨 보여 준 목록
            if any(flat(w) in flat(q) for w in far) or n <= len(items) and (re.search(title + r'\s*%d\s*번' % n, q) or not re.search(r'(?<!%s)%s' % (flat(own[0]) if own else '□', flat(other.split()[-1])), past)): continue      # 맞은편을 물음('대학 교육목표 2번이랑 가까운 학과 목표는?') · '대학 교육목표 3번은'처럼 바로 붙여 부름(셋째 항목일 수 있음) · 앞에서 말한 적 없는 목록
            found.append((name, other, theirs[n]))
    if len(found) != 1: return
    name, other, item = found[0]; item = item if flat(other) in flat(item) else '%s %d번(%s)' % (other, n, item)
    sel['풀이에서 되돌린 이름'] = {'앞': read, '뒤': item}; sel['question_resolved'] = '"%d번"은 %s — %s에는 번호가 없다. %s 가운데 %s 연계되는 것을 묻는다: %s' % (n, item, name, name, _with(item), q.strip())


def _with(w):   # 조사 '과/와' — 숫자로 끝나면 읽는 소리로('4와', '3과')
    last = re.sub(r'\([^)]*\)$', '', w).strip()[-1:]; return w + ('과' if last in '13678' or '가' <= last <= '힣' and (ord(last) - 44032) % 28 else '와')


def recheck(kg, sel, said, answers=()):
    q = str(said[-1] if said else ''); told = sel.get('said_credits') or {}
    if sel.get('route') == 'CLARIFY' and (told.get('물음') or told.get('물은 구분')) and (told.get('들음') or told.get('다 채움')): sel['route_from'] = 'CLARIFY'; sel['route'] = 'PERSONAL'      # [12-26 F469] '(교양 34 전선 45 들었어) 전필은 다 들었고 3학점짜리로만 하면 몇 개 더 들어야 졸업해?' — 말한 학점으로 셈이 되는데 되묻기로 골라 셈 줄이 붙지 않음
    called(kg, sel); stale_reading(kg, sel, said); unsaid_status(sel, said, answers); over_area(kg, sel, said); our_courses(kg, sel, q, said); unsaid_area(kg, sel, said); ask_word_names(kg, sel, q); whole_named(kg, sel, q); own_limit(kg, sel, q); table_said(kg, sel, said); by_order(kg, sel, q); both_rest(kg, sel, q); left_whole(kg, sel, said); left_grad(kg, sel, said); left_out(kg, sel, q, answers); times_said(kg, sel, said); type_back(kg, sel, q, said, answers); outside_major(kg, sel, q); only_left(kg, sel, q); year_back(kg, sel, q); by_number(kg, sel, q, said, answers)      # [12-27 F560~F564] 풀이의 낱말만 바꾸는 것 먼저, 풀이를 새로 쓰는 것은 뒤에


# ── 작성 입력에 더하는 셈 줄 ──
_OPENED_BY = re.compile(r'(?:어느|어떤|무슨|우리|저희|컴공|컴퓨터\s*공학|컴퓨터\s*공)\s*(?:학?과)?\s*(?:에서|가|서|꺼|거)\s*(?:여는|연|열|개설|하는|운영|주관)|(?:개설|주관)\s*학과|(?:우리|저희)\s*(?:학)?과\s*(?:과목|수업)\S{0,3}\s*(?:야|이야|이에요|예요|맞|인가|인지|아니)')


def _opening(kg):
    """'개설학과' 칸이 있는 원문 표(학과 권장 교과목)의 행 — {과목 이름: 칸}. 교양 과목표의 '관련학과' 칸과 다른 표다."""
    if not hasattr(kg, '_opening_dept'):
        out = {}
        for n in kg.nodes.values():
            if n['kind'] != '과목 묶음': continue
            by = {}
            for f in n.get('facts') or []: by.setdefault((f.get('source') or {}).get('subject_id'), {})[f.get('label')] = f.get('value')
            for v in by.values():
                if v.get('과목명') and v.get('표에 기재된 개설학과'): out[v['과목명']] = v
        kg._opening_dept = out
    return kg._opening_dept


def opened_by(kg, note, sel):
    """[F391] '공업수학은 우리 과에서 여는 거예요?'에 교양 표의 관련학과 칸(신소재공)만 보고 아니라고 함 — 학과 권장 교과목 표의 개설학과 칸은 컴퓨터공학과. 두 칸을 함께 적는다."""
    q = str(note.get('질문') or ''); table = _opening(kg)
    if not table or not _OPENED_BY.search(q) and not sel.get('학과가 여는 교양'): return None
    picked = [kg.courses[c] for c in dict.fromkeys(sel.get('courses') or []) if c in kg.courses]; own = [c for c in picked if c['name'] in table]
    if picked and not own: return None
    if not picked and not sel.get('학과가 여는 교양') and (not re.search(r'컴공|컴퓨터|우리|저희', q) or not re.search(r'교양|균교|확교', q) or re.search(r'전공|전필|전선|비교과|자유|자선|실습|졸업', q) or any(n['kind'] == '영역' and len(re.sub(r'\W', '', n['name'])) >= 4 and re.sub(r'\W', '', n['name'])[:5] in re.sub(r'\W', '', q) for n in kg.nodes.values())): return None   # 영역 하나 안에서 묻는 질문은 조회 결과로
    rows = own or [c for c in kg.courses.values() if c['name'] in table]; dept = re.sub(r'학과$', '', str(kg.curriculum.get('학과') or ''))
    if not own:   # 우리 과가 여는 교양 — 원문에 있는 두 칸을 모두
        near = [c['name'] for c in kg.courses.values() if dept and str(c['attrs'].get('related_department') or '') == dept]
        return {'계산': '%s와 이어진 교양 과목(원문의 두 칸)' % kg.curriculum.get('학과'), '답': {'학과 권장 교과목 표의 개설학과 칸이 %s' % kg.curriculum.get('학과'): [c['name'] for c in rows if table[c['name']]['표에 기재된 개설학과'] == kg.curriculum.get('학과')], "교양 과목표의 관련학과 칸이 '%s'" % dept: near}}
    return {'계산': '개설학과(원문의 학과 권장 교과목 표에 있는 칸)', '답': {c['name']: '%s에서 개설' % table[c['name']]['표에 기재된 개설학과'] for c in rows}, '함께 알릴 것': '%s — 관련학과는 개설학과와 다른 칸이고, 원문은 두 칸의 차이를 설명하지 않음' % ', '.join('교양 과목표의 관련학과 칸에는 %s이(가) %s(으)로 적혀 있음' % (c['name'], c['attrs'].get('related_department')) for c in rows)}


def not_ours(kg, note, sel):
    """[F391] '교양 중에 컴공은 수강 못 하는 과목 있어요?'의 첫 문장이 '근거가 없다' — 학과별로 과목을 막는 규정이 이 학과에 해당하지 않으면 그 결론을 값으로."""
    q = str(note.get('질문') or '')
    for c in kg.targets('RU.RESTRICTION', '대상 과목'): q = q.replace(kg.nodes[c]['name'], ' 그 과목 ')   # '행정학의이해'의 '행정'은 학과가 아니라 과목 이름
    for n in sel.get('nodes') or []:
        x = kg.nodes.get(n) or {}
        if x.get('kind') != '규정' or kg.applies(n) or not kg.targets(n, '대상 과목') or not any(c.get('관계') == '컴공 해당' and c.get('값') is False for c in kg.claims.get(n) or []): continue
        who = {str(v) for f in x.get('facts') or [] if f.get('label') == '수강제한 대상 학과 원문' for v in (f['value'] if isinstance(f['value'], list) else [f['value']])}
        if not re.search(r'(?:못|안\s*(?:되|돼)|제한|금지|불가|막)', q) or not re.search(r'컴공|컴퓨터|(?<![가-힣])(?:우리|저희|(?:나|내|저|제|내가|제가|나는|저는|나도|저도|난|전)(?![가-힣]))', q) or re.search(r'표|목록|행(?:에|의|은|이|을|만|\s)|칸|비고', q) or any(re.search(r'(?<![가-힣])%s(?:학|과|대|부|생|전공)' % re.escape(w), q) for w in who): return None
        return {'계산': '%s 학생에게 수강이 막힌 교양 과목' % kg.curriculum['학과'], '답': '없음 — 학과별 수강제한 교양 표에 적힌 학과는 %s뿐이고 %s는 없음' % ('·'.join(sorted(who)), kg.curriculum['학과'])}
    return None


def related_area(kg, note, sel):
    """[F391] '체육 과목만 네 개 들으면 균형교양 끝나는 거예요?'에 체육 과목의 영역이 자료에 없다고 함 — 교양 과목표의 관련학과 칸으로 모은 과목의 영역."""
    q = str(note.get('질문') or '')
    if sel.get('cypher') or sel.get('courses') or not re.search(r'교양|영역|균형|균교|확대|확교', q) or re.search(r'전공|타\s*과|타\s*학과|다른\s*(?:학)?과', q): return None
    by = {}
    for c in kg.courses.values():
        d = str(c['attrs'].get('related_department') or '')
        if re.fullmatch(r'[가-힣]+', d): by.setdefault(d, []).append(c)
    for d, cs in sorted(by.items(), key=lambda x: -len(x[0])):
        if not re.search(r'(?<![가-힣])%s\s*(?:쪽\s*|관련\s*|계열\s*)?(?:과목|수업|교양|강의)' % (re.escape(d) if len(d) > 1 else re.escape(d) + '학'), q): continue
        where = {}
        for c in cs: where.setdefault(' '.join(str(v) for v in (c['attrs'].get('classification'), c['attrs'].get('area')) if v), []).append(c['name'])
        return {'계산': "교양 과목표에서 관련학과 칸이 '%s'인 과목 %d개의 영역" % (d, len(cs)), '답': {k: '%d과목%s' % (len(v), '(전부)' if len(where) == 1 else '') + ': ' + ', '.join(sorted(v)[:25]) for k, v in where.items()}}
    return None


_ONLY_THESE = re.compile(r'(?:계열|학과|학년|학생|학번|학부|[가-힣]생|애들?|사람|과)\s*만\s*(?:들|듣|수강|신청|선택|고를|가능|되는|되나|돼|받)|(?:아니면|아닌\s*(?:사람|학생|애|다른)\S*|다른\s*(?:계열|학년|학기)\S*)\s*(?:\S+\s+){0,2}?(?:못|안\s*(?:되|돼)|들을\s*수|들어도|수강|가능)')


_FIELDS = {'이공': r'공대|공과대|이공|이과|자연계|자연대|컴공|컴퓨터\s*공', '인문': r'문과|인문|사회대|사회계|경영|상경|예체능|예대|미대|음대|체대'}


def _other_field(kg, note, sel):
    """[F398] 계열 표시가 붙은 과목을 그 계열이 아닌 학생이 들으면 어떻게 되는지 묻는 질문인지."""
    q = str(note.get('질문') or ''); mine = [kg.courses[c]['name'] for c in sel.get('courses') or [] if c in kg.courses]
    for n in mine: q = q.replace(n, ' ')
    if not re.search(r'들으면|들어도|들었|듣|이수|수강|신청|인정|골라|선택', q): return False
    who = {k for k, w in _FIELDS.items() if re.search(w, q)}
    for n in sel.get('nodes') or []:
        for c in kg.claims.get(n) or []:
            mark = {k for k in _FIELDS if '표시와 함께' in str(c.get('세부')) and k in str(c.get('세부'))} if c.get('관계') == '선택 대상' else set()
            if mark and who and not who & mark and any(m in (c.get('값') or []) for m in mine): return True
    return False


def only_these(kg, note, sel):
    """[12-26 F398] '자연공학계열을위한인공지능입문은 이공계열만 듣는 거예요?'에 '이공계열 조건이 붙어 있다'로 끝냄 — 표시된 대상이 아닌 학생의 수강을 원문이 정하지 않았으면 그것이 물은 것의 결론."""
    if not _ONLY_THESE.search(str(note.get('질문') or '')) and not _other_field(kg, note, sel): return None
    for n in sel.get('nodes') or []:
        for c in kg.claims.get(n) or []:
            if c.get('관계') == '수강 가능' and c.get('값') is None and c.get('해결') == '원문이 정하지 않음' and '아닌' in str(c.get('세부')): return {'계산': '표시된 대상이 아니어도 들을 수 있는지', '답': '원문이 정하지 않음(%s) — 된다고도 안 된다고도 적혀 있지 않음' % c['세부']}
    return None


def late_ok(kg, note, sel):
    """[12-26 F432] '글쓰기 2학년 때 들어도 돼요?'에 수강 시기를 정한 규정이 없다고만 답함 — 교양 교과목 표에는 개설 학기만 있고 학년은 없다. 1학기·2학기에 열리는지와, 기한을 정한 것이 자료에 없다는 것."""
    from . import grad_lists as GL
    q = str(note.get('질문') or '')
    if note.get('물은 항목') or not GL._LATE_OK.search(q) or re.search(r'졸업\S{0,3}\s*(?:할|하|되|돼|가능|안)|조기|재수강|다시|휴학|전공|전필|전선', q) or co.basis(kg, sel)['kind'] == 'historical': return None
    cs = [kg.courses[c] for c in dict.fromkeys(sel.get('courses') or []) if c in kg.courses]
    if cs and GL.said_course(kg, sel, q):      # [12-26 F460]
        if len(cs) > 3 or any(c['attrs'].get('part') != '교양' or GL._opens(c, 1) is None for c in cs): return None
        return {'계산': '나중 학기에 이수해도 되는지', '답': GL.late_head(q) + ' — %s. 몇 학년·몇 학기까지 이수해야 한다는 기한은 원문·학사담당자 답변에 없음' % ', '.join('%s은(는) %s에 열림' % (c['name'], '1학기와 2학기 모두' if GL._opens(c, 1) and GL._opens(c, 2) else '%d학기' % (1 if GL._opens(c, 1) else 2)) for c in cs)}
    n = GL.late_node(kg, sel.get('nodes')); text = GL.late_text(kg, n) if n else None
    return {'계산': '나중 학기에 이수해도 되는지', '답': '%s — %s: %s' % (GL.late_head(q), n['name'], text)} if text else None


def direct_rows(kg, note, sel):
    rows = [r for r in (cap_kept(kg, note, sel), late_ok(kg, note, sel), opened_by(kg, note, sel), not_ours(kg, note, sel), related_area(kg, note, sel), only_these(kg, note, sel), sel.get('앞 목록과 다른 점')) if r]
    if sel.get('다른 전공유형 없이'): rows.insert(0, {'계산': '다른 전공유형을 하지 않아도 졸업할 수 있는지', '답': sel['다른 전공유형 없이']['답']})
    if sel.get('말한 과목의 학점 합'): rows.insert(0, sel['말한 과목의 학점 합'])
    if sel.get('넘긴 구분 학점'): rows.insert(0, sel['넘긴 구분 학점'])
    if sel.get('남았다고 말한 과목'): rows.insert(0, sel['남았다고 말한 과목'])      # [12-27 F560]
    if sel.get('편성 순서'):
        rows.insert(0, {'계산': '원문 표의 학년·학기 순서', '답': sel['편성 순서'], '선수과목 지정': '원문에 없음'})
    if sel.get('말한 과목의 학점 합'):
        note = _known_words(note)
        if '둘을 합치면' in str(sel['말한 과목의 학점 합'].get('답')): note = dict(note, **{'질문 풀이': '%s — 이번에 말한 과목들이 모두 몇 학점이고, 앞에서 말한 학점과 합치면 몇 학점인지 묻는다' % str(note.get('질문') or '').strip()})      # [12-26 F468]
    return dict(note, **{'계산': rows + list(note.get('계산') or [])}) if rows else note


_marked = mark_conditions
def mark_conditions(kg, note, sel):
    from .general_more import more   # [12-27 F608~F612]
    return more(kg, _marked(kg, note, sel), sel)
