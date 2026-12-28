"""관리자가 올린 PDF를 답에 쓰는 두 가지(12-28). 모델 호출은 늘지 않는다.
① 두꺼운 자료: 항목 목록이 모델 입력에 다 들어가지 않으면, 질문과 낱말이 겹치는 항목만 추려 질문 앞에 보인다.
② 기존 자료에 더한 PDF: 기본 자료의 고르기는 그대로 하고, 기본 자료에 없는 것을 물었을 때만 더한 PDF에서 찾아 근거에 넣는다.
   더한 PDF에 걸리지 않는 질문은 모델에 보내는 글이 더하기 전과 똑같다."""
import copy, math, re

from . import plain_doc

MENU_LIMIT, SHOWN, PEEK = 72000, 40, 170      # 목록을 통째로 보이는 글자 수 한도 · 추려 보일 항목 수 · 항목마다 보일 앞부분 글자 수
PLUS = '기존에 더함'
HEAD = '[이 질문과 낱말이 겹치는 항목 — 항목이 많은 자료라 관련 있는 것만 추렸다. nodes에는 여기 있는 ID만 적는다 (ID | 이름 | 종류 | 앞부분)]'
GUIDE = "'자료'가 적힌 근거는 기본 교육과정이 아니라 추가로 넣은 문서의 내용이다. 이 근거로 답할 때는 어느 자료의 내용인지 이름을 한 번 밝힌다. 묻는 것과 맞지 않는 근거는 쓰지 않는다."
_END = re.compile(r'(?:이에요|예요|인가요|인데|에서는|에서|에게|으로는|으로|부터|까지|이랑|이나|라는|이란|은|는|이|가|을|를|의|에|로|도|만|과|와|나|란|랑|요|야)$')


def _flat(s): return re.sub(r'\s+', '', str(s)).lower()


def _scores(kg, weights):
    """{항목 ID: 점수}: 드문 낱말일수록, 이름에 있을수록 높고, 긴 글은 조금 낮춘다(plain_doc.nearby와 같은 셈)."""
    rows = plain_doc._index(kg); total = max(len(rows), 1); seen = {p: sum(p in r[0] for r in rows.values()) for p in weights}
    w = {p: math.log(1 + total / n) * weights[p] for p, n in seen.items() if n}
    return {i: s for i, r in rows.items() if (s := sum(w[p] * (1.5 if p in r[2] else 1) for p in w if p in r[0]) / (0.7 + 0.3 * min(r[1], 6000) / 1500)) > 0}, seen


def _asked(text): return plain_doc._pairs(plain_doc._ASKING.sub(' ', str(text)))


# ── ① 두꺼운 자료 ──
def hide(kg, menu):
    """목록이 한도를 넘는 추가 자료면 고정 목록에서 항목·과목을 뺀다(기본 자료는 언제나 그대로)."""
    if kg.curriculum.get('추가 자료') and len(menu(kg)) > MENU_LIMIT: kg.hidden = {n['id'] for n in kg.concepts} | {n['id'] for n in kg.courses.values()}


def shown(kg, rows):
    away = getattr(kg, 'hidden', None)
    return [n for n in rows if n['id'] not in away] if away else rows


def shortlist(kg, req, utterance, asked_before):
    if not getattr(kg, 'hidden', None): return req
    weights = {}
    for text, share in [(t, 0.4) for t in asked_before[-2:]] + [(utterance, 1)]:
        for p in _asked(text): weights[p] = max(share, weights.get(p, 0))
    score, _seen = _scores(kg, weights); best = sorted(score, key=lambda i: -score[i])[:SHOWN]
    def line(i):
        n = kg.nodes[i]; hint = re.sub(r'\s+', ' ', str(n['attrs'].get('menu_hint') or '') or ' '.join(str(f.get('value') or '') for f in n['facts'][:1]))
        return 'N:%s | %s | %s' % (i, n['name'], n['kind']) + (' | ' + hint[:PEEK] if hint.strip() else '')
    req = dict(req, messages=[*req['messages'][:-1], dict(req['messages'][-1])], format=copy.deepcopy(req['format']))
    req['messages'][-1]['content'] = HEAD + '\n' + ('\n'.join(line(i) for i in best) or '(없음)') + '\n\n' + req['messages'][-1]['content']
    req['format']['properties']['nodes'] = {'type': 'array', 'items': {'enum': ['N:' + i for i in best]}, 'maxItems': 12} if best else {'type': 'array', 'maxItems': 0, 'items': {'type': 'string'}}
    for k in ('cypher', 'cypher_meaning'): req['format']['properties'][k] = {'type': 'null'}      # 과목마다 어느 학과인지 적혀 있지 않아 과목 조회로는 학과를 가를 수 없음(편성표 항목으로 답함)
    return req


def siblings(kg, sel):
    """두꺼운 자료에서 한 제목 아래 표가 나뉘어 있으면('편성표'와 '편성표 (표 2)') 고른 표의 짝도 함께 준다. 개수만 적은 표를 고르고 목록이 없다고 하던 것(D6)."""
    if not getattr(kg, 'hidden', None) or sel.get('route') != 'LOOKUP': return
    title = lambda i: re.sub(r' \(표 \d+\)$', '', kg.nodes[i]['name']); picked = [i for i in sel.get('nodes') or [] if i in kg.nodes and i not in (sel.get('낱말로 더 찾은 항목') or [])]
    heads = {title(i) for i in picked}; more = [n['id'] for n in kg.concepts if n['id'] not in (sel.get('nodes') or []) and title(n['id']) in heads and ' > ' in n['name']][:2]
    if more: sel['nodes'] = [*sel['nodes'], *more]; sel['같은 제목의 표'] = more


# ── ② 기존 자료에 더한 PDF ──
# 어느 글에나 나오는 말(무엇을 묻는지 가리키지 않음)
_COMMON = set("""있어 있나 있는 있다 없다 없어 없는 위해 중에 중에서 가장 것을 것으로 것이 많은 많이 전부 모든 모두 이번 다음 먼저 전에 외에 위에 안에 부터 까지 가능한 가능 해당 포함 포함된 항목 구체적 경우 정도 관련 관하여 대하여 대한 대해 통해 따라 따르 다른 같은 동일한 어떤 어느 무슨 무엇 얼마 언제 어디 어떻게 어떡해 그럼 그거 그건 그게 이거 이건 이게 저는 제가 나는 내가 우리 사람 학생 학생들 자료 내용 정보 기준 기준으로 조건 방법 절차 사항 결과 이유 근거 판정 확인 완료 상태 내역 높은 낮은 최대 최소 이상 이하 이내 이전 이후 동안 하나 둘다 각각 전체 일부 별도 추가 필요 필요한 알려 알려줘 말해 궁금 질문 답변 물은 받는 받을 받아 하는 하면 해야 되어 되는 되면 된다 않는 않고 않은 써야 들어야 들으면 들은 듣는 여는 열리는 고를 담당 시간 과에서 학교 대학 대학교 학과 학년 학기 과목 수업 이번학기 다음학기 지금 현재 올해 내년 작년 정말 진짜 혹시 보통 그냥 다시 바로 아직 이미 계속 새로 처음 마지막 신청 제출 적용 사용 안내 설명 규정 별표 범위 계획 본인 학사 있을 요건 졸업요건 재학생 문서 이름 목적 정의 기타 종류""".split())
_TAIL = re.compile(r'(?:하면|되면|했다|됐다|했는데|한다|하는데|하기|되기|한거|된거|하면요|했다가|하려면|하|되|한|할|된|될|는|했|됐|않|없|있|려면|으면|이면|려고|지만|거나|어야|아야|해야|어요|아요|해요|나요|까요|습니다|합니다|입니다|이어|면서|도록|하지|되지|하게|하고|하는|하여|해서|으니|니까)$')


def _terms(text):
    """묻는 말 속의 낱말(두 글자 이상, 조사와 어느 글에나 나오는 말은 뺌)."""
    out = set()
    for w in re.findall(r'[가-힣]{2,}|[A-Za-z]{2,}', str(text)):
        w = w.lower()
        while len(w) > 2 and w not in _COMMON and (_END.search(w) or _TAIL.search(w)):
            cut = _END.sub('', w) if _END.search(w) else _TAIL.sub('', w)
            if len(cut) < 2: break
            w = cut
        if w not in _COMMON and not _TAIL.search(w): out.add(w)
    return out


def _core(kg, w, part=0.05):
    """기본 자료가 늘 다루는 말인가(항목 스무 개 가운데 하나보다 자주 나옴: 전공·학점·이수·교육과정 …). 이런 말만으로는 더한 PDF를 묻는 것으로 보지 않는다."""
    return sum(w in _node_text(kg, n['id']) for n in kg.concepts) > len(kg.concepts) * part


def find(kg, others, sel, utterance):
    """[(더한 PDF, 항목 ID들)]. 기본 자료가 답할 거리를 찾았으면, 그 PDF의 이름이나 그 PDF의 제목에 있고 기본 자료는 잘 다루지 않는 말을 했을 때만. 못 찾았으면 낱말이 뚜렷하게 겹치는 항목도."""
    if not others or sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE', 'OUT_OF_SCOPE', 'CLARIFY'): return []
    text = str(utterance) + ' ' + str(sel.get('question_resolved') or ''); weights = dict.fromkeys(_asked(text), 1); found = []      # 모델이 풀어 쓴 문장의 말은 기본 자료가 못 찾았을 때만 씀
    empty = sel['route'] in ('NO_EVIDENCE', 'OUT_OF_SCOPE') or not (sel.get('nodes') or sel.get('courses') or sel.get('cypher'))
    for o in others:
        pairs, _seen = _scores(o, weights); rows = list(o.concepts) + list(o.courses.values()); total = max(len(rows), 1); title = {n['id']: _flat(n['name']) for n in rows}
        def spread(ws):      # 그 PDF에 없는 긴 말은 앞부분으로 본다(이의신청 → 이의)
            out = set()
            for w in ws: out |= {w} if len(w) < 4 or any(w in _node_text(o, i) for i in title) else {w[:2]} - _COMMON if sel['route'] == 'NO_EVIDENCE' else set()
            return out
        words, said = spread(_terms(text)), spread(_terms(utterance)); core = {w for w in words | said if _core(kg, w)}
        holds = {w: {i for i in title if w in _node_text(o, i)} for w in words | said}; heads = {w: {n['id'] for n in rows if re.search(r'(?<![가-힣a-z])' + re.escape(w), str(n['name']).lower())} for w in words | said}
        worth = {w: math.log(1 + total / len(h)) for w, h in holds.items() if h}; named = _flat(o.curriculum['이름']) in _flat(text) or any(w in said and w not in core for w in _title_words(o))
        score = {i: pairs.get(i, 0) + sum(v * (4 if i in heads[w] else 1) * (0.5 if w in core else 1) for w, v in worth.items() if i in holds[w]) for i in title}
        near = set() if empty else {w for w in _terms(' '.join(kg.nodes[i]['name'] for i in (sel.get('nodes') or [])[:2] if i in kg.nodes)) if w in words and not _core(kg, w)}      # 학생이 풀어 말한 것을 모델이 알아들은 말: 풀어 쓴 문장에도, 고른 항목의 이름에도 있는 것('같은 과목 다시 듣기' → 재수강)
        picked = [set(_terms(kg.nodes[i]['name'])) for i in (sel.get('nodes') or [])[:2] if i in kg.nodes]
        if not empty and len(picked) == 2: near |= {w for w in picked[0] & picked[1] if not _core(kg, w) and any(re.search(r'(?<![가-힣a-z])' + re.escape(w), str(n['name']).lower()) for n in rows)}      # 고른 두 항목이 모두 그 말의 것이면 그것을 묻는 것
        holds.update({w: {i for i in title if w in _node_text(o, i)} for w in near - set(holds)}); heads.update({w: {n['id'] for n in rows if re.search(r'(?<![가-힣a-z])' + re.escape(w), str(n['name']).lower())} for w in near - set(heads)})
        worth.update({w: math.log(1 + total / len(holds[w])) for w in near if holds[w]})
        use = words if sel['route'] == 'NO_EVIDENCE' else {w for w in said | near if empty or not any(w in _flat(c['name']) for c in kg.courses.values())}      # 기본 자료의 과목 이름은 기본 자료가 답한다
        def fits(i):
            own = {w for w in use if i in heads[w] and w not in core}; rare = {w for w in use if i in holds[w] and len(holds[w]) <= max(3, total * 0.2)}
            return bool(own) or named and bool(rare) or empty and sel['route'] != 'OUT_OF_SCOPE' and (len(rare) >= 2 and not rare <= core or any(len(holds[w]) <= 3 and w not in core for w in rare))
        best = [i for i in sorted(score, key=lambda i: -score[i]) if fits(i)][:4 if empty else 2]
        if best and not empty:      # 모델이 알아들은 말이 제목인 조문도 하나 더('제적됐다가 다시 들어오려면' → 재입학)
            extra = sorted({i for w in words if w in heads and 0 < len(heads[w]) <= 3 and not _core(kg, w, 0.15) for i in heads[w]} - set(best), key=lambda i: -score[i])[:1]; best = best + extra
        if best: found.append((o, best + plain_doc.legends(o, best)))
    if found:
        sel['더한 PDF에서 찾은 항목'] = [i for _o, ids in found for i in ids]
        if empty and sel['route'] != 'LOOKUP': sel['route_from'], sel['route'] = sel['route'], 'LOOKUP'
    return found


def _node_text(o, i):
    if getattr(o, '_flat_rows', None) is None: o._flat_rows = {}
    if i not in o._flat_rows:
        n = o.nodes[i]; o._flat_rows[i] = _flat(' '.join([n['name'], str(n['attrs'].get('menu_hint') or '')] + [str(f.get('value') or '') for f in n['facts']] + [str(c.get(k) or '') for c in o.claims.get(i, []) for k in ('세부', '값')]))
    return o._flat_rows[i]


def _title_words(o):
    """PDF 이름에서 그 문서를 가리키는 말('학사운영', '현장실습'). 어느 문서에나 붙는 말은 뺀다."""
    return {w.lower() for w in re.findall(r'[가-힣]{3,}|[A-Za-z]{3,}', o.curriculum['이름']) if w not in ('교육과정', '학년도', '창원대학교', '국립창원대학교', '사용설명서', '설명서', '안내서', '대학교', '컴퓨터공학과', '단일전공', '규정집', '운영규정')}


def lend(expander, found, ev, utterance):
    """찾은 항목의 근거를 기본 근거 뒤에 붙인다(값마다 어느 자료인지 적음)."""
    for o, ids in found:
        got = expander.expand(o, {'route': 'LOOKUP', 'nodes': ids, 'courses': [], 'slots': {}, 'question_resolved': utterance}); expander.named_table_rows(o, utterance, got)
        for it in got['items'] + [x for g in (got.get('groups') or {}).values() for x in g]:
            ev['items'].append({'항목': it.get('항목'), '자료': o.curriculum['이름'], **{k: v for k, v in it.items() if k != '항목'}})
            if ev.get('root_names') is not None: ev['root_names'] = [*ev['root_names'], it.get('항목')]
    return ev


def tell(user, found):
    if not found or not any(isinstance(x, dict) and x.get('자료') for x in user.get('근거') or []): return user
    return {**user, '추가 자료 안내': GUIDE}
