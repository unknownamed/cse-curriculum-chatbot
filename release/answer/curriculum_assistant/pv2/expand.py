"""[cons_20261124s4h, 2026-11-24] cons_20261124h(그래프 c4 칸 이름) 위에 S4(cons_20261124s4g의 g→s4g 차이)를 얹음 — git merge-file 3방향(바탕 g), 충돌 0, 줄 끝 LF로 맞춤(consolidation_20261124/45_합치기_계획.md 8절).
2단계: 고른 항목에서 그래프 연결을 따라 근거를 모은다(프로그램, 모델 호출 없음).

규칙은 노드 종류별 '어느 연결을 따라가는가' 표 하나뿐이다. 질문별 분기는 없다.
  FULL  = 그 항목도 자기 규칙으로 다시 펼친다(깊이 MAX_DEPTH까지)
  ITEM  = 항목과 값만 넣고 더 펼치지 않는다
  ROWS  = 과목은 따로 항목을 만들지 않고 부모 항목 안에 한 줄 표로 넣는다
[cons_20261124h, 2026-11-24, 고칠 것 P42] cons_20261124g 사본 위에 한 요인: 과목표 값 칸을 칸 이름 글자가 아니라 원천 속성 ID로 찾고,
  작성 입력의 칸 이름은 그래프의 값 칸 이름(그래프 c4부터 원문 칸 머리)을 쓴다 — course_row·item(과목)·query_view(과목 줄), cypher_graph.course_props.
"""
import json, re

from .year_scope import AXES, bounds, overlap, show, uncovered
from . import m7_fixes, table_groups, general_fix

MAX_DEPTH = 2
FULL, ITEM, ROWS = 'FULL', 'ITEM', 'ROWS'
RULES = {
    '요건 묶음': [('out', ('포함',), FULL)],
    '전공유형': [('out', ('요건', '권장(필수 아님)'), ITEM), ('out', ('해당 계열',), ITEM)],
    '영역': [('out', ('요건', '필수 이수', '세부 규정', '구성'), FULL), ('in', ('면제', '제외', '대신 적용'), ITEM), ('out', ('채울 수 있음',), ITEM)],
    '요건': [('out', ('세부 규정', '상한 초과 처리', '합계'), FULL), ('in', ('합계',), ITEM), ('in', ('면제', '제외', '대신 적용', '유지'), ITEM)],
    '과목 묶음': [('out', ('포함',), ROWS), ('out', ('세부 규정',), FULL), ('in', ('대안', '면제', '표시'), FULL), ('in', ('필수 이수', '권장(필수 아님)'), ITEM)],
    '규정': [('out', ('조건', '함께 적용'), FULL), ('out', ('면제', '제외', '대신 적용', '유지', '대안', '적용 대상', '예외 적용 대상'), ITEM),
             ('out', ('대상 과목', '선택 가능'), ROWS), ('in', ('세부 규정', '상한 초과 처리', '함께 적용'), ITEM),
             ('out', ('같은 주제',), ITEM), ('in', ('같은 주제',), ITEM), ('out', ('색인',), ITEM), ('out', ('세부 항목',), ITEM)],
    '경과조치 항목': [('in', ('세부 항목',), ITEM)],
    '학생 유형': [('in', ('적용 대상', '예외 적용 대상'), FULL), ('out', ('조건부 선택 가능', '유학생 대상 표시'), ROWS), ('in', ('해당 계열',), ITEM)],
    '과목': [('out', ('속함', '채울 수 있음'), ITEM), ('in', ('포함',), ITEM), ('in', ('대상 과목', '선택 가능'), FULL), ('in', ('표시', '표기 확인'), ITEM),
             ('in', ('조건부 선택 가능', '유학생 대상 표시'), ITEM)],
    '설명': [('in', ('표시',), ITEM), ('out', ('표기 확인',), ROWS), ('out', ('색인',), FULL)],
    '표시 기호': [('out', ('표시',), ROWS)],
    '조건': [('in', ('조건',), ITEM)],
}
SAME_LEVEL = {'필수 이수'}
# v324(①): 과목을 펼칠 때 그 과목이 속한 영역·들어 있는 묶음·붙은 표시 기호의 '세부 규정'도 함께 넣는다(규정 항목만, 더 펼치지 않음).
# 과목에서 묶음은 ITEM이라 묶음의 세부 규정(전공필수 대체 불가 등)이 끊겼음. '채울 수 있음'(졸업 잔여학점 등)은 거의 모든 과목에 붙어 넣지 않는다.
COURSE_PARENT = [('out', ('속함',)), ('in', ('포함', '표시'))]
LIST_ROW_LIMIT = 60   # 영역 과목 목록을 그대로 넣는 최대 줄 수(전공 43과목은 들어가고 교양 282과목은 안 들어감)
NAME_LIST_LIMIT = 300   # v319: 그보다 긴 목록은 과목명(학수번호)만 이만큼까지 넣는다(교양 282과목 포함, 과목명 목록 약 1만 바이트)
REL_TEXT = {'채울 수 있음': '채울 수 있음(앞의 과목 학점이 뒤 항목에 들어갈 수 있음)', '합계': '합계(앞이 뒤의 합계에 들어감)',
            '구성': '구성(뒤가 앞의 하위 영역)', '포함': '포함(뒤가 앞에 들어 있음)'}
TABLE_NAMES = {'포함': '포함 과목', '대상 과목': '대상 과목', '선택 가능': '선택 가능 과목', '조건부 선택 가능': '조건부 선택 가능 과목',
               '유학생 대상 표시': '유학생 대상 표시 과목', '표시': '표시된 과목', '표기 확인': '표기 확인 과목'}
# [cons_20261124h, 고칠 것 P42] 과목 한 줄의 칸: (과목 attrs 키, 원천 속성 ID). 칸 이름은 그래프의 값 칸 이름(kg.column_names — 그래프 c4부터 그 표의 원문 칸 머리)을 쓴다.
COURSE_FIELDS = [('code', 'COURSE_CODE'), ('credits', 'CATALOG_CREDITS'), ('classification', 'CLASSIFICATION_SOURCE'), ('year', 'PLANNED_YEAR'), ('term', 'PLANNED_TERM'), ('area', 'GENERAL_AREA')]
ROW_PIDS = {'COURSE_CODE', 'COURSE_NAME', 'PLANNED_YEAR', 'PLANNED_TERM', 'CLASSIFICATION_SOURCE', 'CATALOG_CREDITS', 'GENERAL_AREA'}   # 과목 한 줄에 이미 있는 칸(항목 값에 다시 넣지 않음)
SKIP_ATTRS = {'aliases', 'slot', 'role', 'cap_area', 'admission_before', 'admission_year', 'name_printed', 'part', 'page', 'code', 'english', 'credits', 'classification', 'year', 'term', 'area',
              'related_department', 'marks', 'conditions', 'table_id', 'roadmap', 'standalone', 'settled', 'open', 'menu_hint', 'outside_scope'}   # standalone = 그래프 연결 검사용 표시(모델에 주지 않음)


ATTR_LABELS = {'value': '기준값', 'unit': '단위', 'op': '기준 방식', 'open': '원문이 정하지 않은 부분', 'choose': '골라야 하는 과목 수',
               'options': '선택 항목', 'year_from': '교육과정 적용연도 시작', 'year_to': '교육과정 적용연도 끝', 'parenthesized_meaning': '괄호 안 학점의 뜻',
               'effect': '효과', 'values': '원문 값', 'clause_range': '경과조치 묶음의 교육과정 적용연도 범위', 'superseded': '원문 표현 정정', 'note': '참고',
               'notation': '편성 표기 풀이', 'basis': '만든 근거'}
DROP_ATTRS = {'compute'}
UNITS = {'HOUR': '시간', 'WEEK': '주', 'CREDIT': '학점', 'COUNT': '회'}


def _val(v):
    if isinstance(v, dict):
        if set(v) == {'amount', 'unit'}: return '%s%s' % (v['amount'], UNITS.get(v['unit'], v['unit']))
        if set(v) == {'first', 'parenthesized'}: return '%s(%s)' % (v['first'], v['parenthesized'])
        return {ATTR_LABELS.get(k, k): _val(x) for k, x in v.items()}
    if isinstance(v, list): return [_val(x) for x in v]
    return v


def _clip(s, n=400):
    s = re.sub(r'\s+', ' ', str(s)).strip()
    return s if len(s) <= n else s[:n] + '…'


ROW_FACTS = ('THEORY_LOAD', 'PRACTICAL_LOAD')   # 과목 표 한 줄에도 넣는 원문 값(영문명과 함께) — 원천 속성 ID, 칸 이름은 그래프(c4: '이론'·'실기')


def course_row(kg, cid):
    a = kg.nodes[cid]['attrs']; col = kg.column_names(cid)
    row = {'과목명': kg.nodes[cid]['name'], **{col[p]: a[k] for k, p in COURSE_FIELDS if a.get(k) not in (None, '')}}
    if a.get('english'): row[col['ENGLISH_NAME']] = a['english']
    for f in kg.nodes[cid]['facts']:
        if f['source'].get('property_id') in ROW_FACTS and not f.get('cited') and f['value'] is not None: row[f['label']] = _val(f['value'])
    if a.get('marks'): row['표시'] = ''.join(a['marks'])
    if a.get('related_department'): row['관련학과 칸'] = a['related_department']
    return row


# ── 자유 쿼리 결과를 일반 근거와 같은 꼴로 (pv24, pv25에서 독립 코드 검토 반영. 질문별 분기 없음, 모든 쿼리에 같은 규칙)
# 쿼리가 돌려준 칸(Neo4j 속성 이름) 가운데 과목 한 줄(course_row)에 같은 값이 이미 있는 것 — 전체 꼴에서는 같은 값을 두 가지 표기로 주지 않는다.
# '표시'는 넣지 않는다: 과목 한 줄의 표시는 과목명 끝 인쇄 기호(※)뿐이고 로드맵의 * 표시는 쿼리 쪽 값에만 있다.
ROW_COVERS = {'id', '이름', '학수번호', '학점', '이수구분', '편성학년', '편성학기', '편성표기', '영역', '이론시수', '실기시수', '실습기간_주', '영문명', '관련학과', '내용', '출처'}
FULL_ITEMS_MAX = 5   # 쿼리가 찾은 과목 아닌 항목이 이 수 이하이면 항목의 표·원문까지 넣는다(넘으면 항목·값만)
_AGG_ONLY = re.compile(r'count\s*\(', re.I)   # 개수 집계만(sum·min 등 모든 집계로 넓힌 꼴은 세트9·10 재생에서 작성 입력 42턴(목표 2)이 바뀌어 좁힘)


def aggregate_only(q):
    """[cons_20261202h2 ④ T4] 마지막 RETURN의 열이 모두 개수 집계 하나(count(c)·count(DISTINCT c) AS n)인 쿼리인가 — 결과는 늘 한 행이라
    '결과 수: 1'(행 수)이 개수로 읽힌다(HOLDOUT10:D13:3 count(c)=0인데 '1개', L153). UNION·여러 문장·식 섞인 열은 아니라고 본다."""
    from .cypher_graph import _mask
    m = _mask(str(q or '')).strip().rstrip(';')
    if ';' in m or re.search(r'\bUNION\b', m, re.I): return False
    ret = list(re.finditer(r'\bRETURN\b', m, re.I))
    if not ret: return False
    body = re.split(r'\b(?:ORDER\s+BY|SKIP|LIMIT)\b', m[ret[-1].end():], flags=re.I)[0]
    body = re.sub(r'^\s*DISTINCT\b', '', body, flags=re.I)
    items, depth, cur = [], 0, ''
    for ch in body:
        depth += (ch in '([{') - (ch in ')]}')
        if ch == ',' and depth == 0: items.append(cur); cur = ''
        else: cur += ch
    items.append(cur)
    for it in items:
        e = re.sub(r'\s+AS\s+\S+\s*$', '', it.strip(), flags=re.I).strip()
        f = _AGG_ONLY.match(e)
        if not f: return False
        depth = 0
        for k in range(f.end() - 1, len(e)):
            depth += (e[k] == '(') - (e[k] == ')')
            if depth == 0: break
        if k != len(e) - 1: return False   # count(a) + count(b) 같은 식
    return True


def _row_nodes(kg, row, ids):
    """결과 한 행이 가리키는 노드와 그 노드를 가리킨 열. 돌려준 노드(ids·id가 든 맵) + 값이 노드 id·학수번호·과목명과 같은 열 + 이름 열의 값이 항목 이름과 같은 열."""
    if not hasattr(kg, '_name_index'): kg._name_index = {n['name']: n['id'] for n in kg.nodes.values()}   # 이름은 그래프에서 겹치지 않음(생성 검사 X7)
    found, used = [i for i in ids if i in kg.nodes], set()
    for k, v in row.items():
        if isinstance(v, dict) and isinstance(v.get('id'), str) and v['id'] in kg.nodes: found.append(v['id']); used.add(k); continue
        if not isinstance(v, str): continue
        nid = v if v in kg.nodes else kg.courses[v]['id'] if v in kg.courses else None
        if nid is None:
            cand = kg._name_index.get(v)
            if cand and (kg.nodes[cand]['kind'] == '과목' or k.split('.')[-1] == '이름'): nid = cand
        if nid: found.append(nid); used.add(k)
    return list(dict.fromkeys(found)), used


def _show(kg, v):
    """쿼리가 돌려준 값을 작성 모델이 읽는 꼴로: 노드 사전(collect(c)·경로 안의 노드)은 이름으로, 과목은 이름(학수번호)로."""
    if isinstance(v, dict):
        if isinstance(v.get('id'), str) and v['id'] in kg.nodes:
            n = kg.nodes[v['id']]
            return '%s(%s)' % (n['name'], n['attrs']['code']) if n['kind'] == '과목' else n['name']
        return {k: _show(kg, x) for k, x in v.items()}
    if isinstance(v, list): return [_show(kg, x) for x in v]
    return v


H11_EMPTY_NOTE = False


# [12-25 P208] 질문이 칸 이름 뒤에 값을 적었으면('학년 칸이 4, 학기 칸이 2', '개설학년 4') 그 칸에 그 값만 인쇄된 행이 물은 것이다. '4학년 2학기'처럼 값이 앞이면 그대로 둔다
_NAMED_COL = {k: re.compile(r'%s(?!도|제|별)\s*(?:칸|란|열)?\s*(?:이|은|는|에|을|를|:|=)?\s*(?:딱|정확히|오직)?\s*[‘\'"“]?\s*(%s(?:\s*[.,·]\s*%s)*)%s\s*[’\'"”]?(?![0-9]|\s*[.,·~\-/]\s*[0-9]|\s*(?:학년|학기|학점|과목|개|명|번|회|월|주|시|이상|이하|부터|까지))' % (w, d, d, u))
              for k, w, d, u in (('y', '학년', '[1-4]', ''), ('t', '학기', '[12]', '(?:학기)?'))}


_EXACT_TERM = re.compile(r'(?:정확히|딱)\s*([1-4])\s*학년\s*([12])\s*학기|(?<![0-9,~\-])([1-4])\s*학년\s*([12])\s*학기\s*(?:로만|에만\s*(?:열|개설|편성|배정|배치)|(?:이?라고)?만\s*(?:적힌|찍힌|인쇄|표기))')


def asked_printed(res, asked):
    """조회 결과 가운데 질문이 짚은 칸을 좁힌 것 → (그 결과, 그 조건 이름) 또는 None."""
    want = {k: set(re.findall(r'[1-4]', m.group(1))) for k, p in _NAMED_COL.items() for m in [p.search(str(asked or ''))] if m}
    if not want:   # '정확히 3학년 1학기인 행', '3학년 1학기로만 표기된'
        m = _EXACT_TERM.search(str(asked or ''))
        if m: want = {'y': {m.group(1) or m.group(3)}, 't': {m.group(2) or m.group(4)}}
    if not want: return None
    hits = []
    for one in (res.get('한 값만 인쇄된 행') or []) + (res.get('값이 같은 좁힌 결과') or []):
        for a in one.get('좁힌 칸') or []:
            has = {('y' if part.startswith('학년') else 't'): set(re.findall(r'[1-4]', part)) for part in a['조건'].split(', ')}
            if has and all(want.get(k) == v for k, v in has.items()): hits.append((len(has), one, a['조건']))
    return max(hits, key=lambda h: h[0])[1:] if hits else None


def query_view(kg, sel, res, full=True, year_scope=None, in_evidence=None, asked=None):
    """쿼리 결과(cypher_graph.run) → 작성 모델에 주는 꼴. 행이 가리키는 과목은 과목 한 줄(course_row)로, 과목 아닌 항목은 이름으로 적고 항목 자체는 '찾은 항목'에 한 번씩 둔다.
    쿼리가 조건·정렬에 쓴 과목 칸 가운데 과목 한 줄에 없는 값(주전공능력·로드맵·표시 등)도 함께 보인다. 세거나 합친 값은 돌려준 그대로.
    full=False: 입력 한도를 넘을 때 — 과목명·학수번호와 쿼리가 돌려준 값만, 찾은 항목은 이름·종류만."""
    from . import cypher_graph as cg
    hit = asked_printed(res, asked) if asked else None
    if hit:   # [12-25 P208] 물은 칸을 좁힌 결과가 '결과', 여러 값이 인쇄된 행까지 넣은 결과는 참고
        one, name = hit
        keep = {k: v for k, v in one.items() if k not in ('조건', '좁힌 칸')}
        view = query_view(kg, sel, dict(keep, 쿼리=res['쿼리']), full=full, year_scope=year_scope, in_evidence=in_evidence)
        wide = query_view(kg, sel, {k: v for k, v in res.items() if k not in ('한 값만 인쇄된 행', '고른 표의 과목만', '값이 같은 좁힌 결과')}, full=False)
        view['결과의 학년·학기 칸'] = name + '(질문이 말한 칸 값)'
        view['여러 값이 인쇄된 칸(학년 2.3.4, 학기 1,2 등)까지 넣으면'] = {k: wide[k] for k in ('결과 수', '결과') if k in wide}
        return view
    q = res['쿼리']
    # [cons_20261203h6 T1] 조회 고치기가 칸을 옮겼으면 실제로 실행한 조회의 칸도 보인다(HOLDOUT12:L336 부전공능력 → 주핵심역량)
    fixed = res.get('고친 조회') or {}
    moved = [x for x in fixed.get('값 표기 맞춤') or [] if isinstance(x, dict) and x.get('바꾼 칸')]
    if moved:
        ran = fixed.get('실행한_조회')
        q = q + '\n' + ('\n'.join(ran) if isinstance(ran, list) else str(ran or ''))
    strip = lambda k: k.split('.', 1)[1] if '.' in k and k.split('.', 1)[0].isidentifier() else k
    plain = lambda v: v[0] if isinstance(v, list) and len(v) == 1 else v
    # [cons_20261203h11 원표] 고르기가 고른 항목 가운데 과목을 행으로 가진 표(권장표·로드맵·수강제한 표 등) — 결과 과목 옆에 그 표의 행 값을 함께 보인다
    tables = {nid: mem for nid in dict.fromkeys(sel.get('nodes') or []) if nid in kg.nodes
              for mem in [cg.table_members(kg, nid)] if mem and len(mem) <= cg.TABLE_MAX}

    def course(cid):
        r = _course(cid)
        rows = [dict({'표': kg.name(nid)}, **mem[cid]) for nid, mem in tables.items() if mem.get(cid)]
        if rows: r['고른 표에서 이 과목의 행'] = rows
        return r

    def _course(cid):
        r = course_row(kg, cid) if full else {'과목명': kg.nodes[cid]['name'], '학수번호': kg.nodes[cid]['attrs']['code']}
        for p, v in cg.course_props(kg, kg.nodes[cid]).items():   # 쿼리가 쓴 칸의 값(과목 한 줄에 없는 것)
            if p in ROW_COVERS or v in (None, [], '') or not re.search(r'\.' + re.escape(p) + r'(?![0-9A-Za-z_가-힣])', q): continue
            key = p
            if p in r and r[p] != plain(v) and p in kg.column_names(cid).values():
                # [cons_20261124h] 원문 칸 머리가 쿼리 칸 이름과 같은 글자이면(교양 표 '구분' = 균형교양 등 / 쿼리 칸 '구분' = 교양·전공) 덮어쓰지 않고
                # 쿼리에 쓴 이름 그대로(예: c.구분) 둔다 — 결과 행의 같은 이름 칸(아래 '이름이 이미 있으면 쿼리 열 이름')과 같은 규칙.
                # 원문 칸이 아닌 키(예: '표시' — 한 줄은 과목명 끝 인쇄 기호, 쿼리 칸은 로드맵 * 포함)는 g와 같이 쿼리 값으로 둔다
                m = re.search(r'[A-Za-z_가-힣][0-9A-Za-z_가-힣]*\.' + re.escape(p) + r'(?![0-9A-Za-z_가-힣])', q)
                key = m.group(0) if m else '.' + p
            r[key] = plain(v)
        return r

    out, found_others = [], []
    for row, ids in zip(res['결과'], res.get('노드') or [[] for _ in res['결과']]):
        nodes, used = _row_nodes(kg, row, ids)
        courses = [n for n in nodes if kg.nodes[n]['kind'] == '과목']; others = [n for n in nodes if kg.nodes[n]['kind'] != '과목']
        one = len(courses) == 1
        o = {}
        if one: o.update(course(courses[0]))
        elif courses: o['과목'] = [course(c) for c in courses]
        if others: o['항목'] = [kg.name(n) for n in others]; found_others += others
        for k, v in row.items():
            if k in used or (one and full and '.' in k and strip(k) in ROW_COVERS): continue   # 전체 꼴에서만: 과목 한 줄에 이미 있는 값
            if strip(k) in o and o[strip(k)] == plain(v): continue   # 같은 값이 이미 있음
            name = strip(k) if strip(k) not in o else k
            if name not in o: o[name] = _show(kg, v)
        out.append(o)
    view = {'조회한 것': sel.get('cypher_meaning') or sel.get('cypher') or q, '결과 수': res['결과 수'], '결과': out}
    # [12-26 F368] 추가한 PDF: '로드맵 보면 …은 무슨 과목으로'에 로드맵 표가 아니라 편성표의 전공능력 칸으로 찾은 7과목을 로드맵의 과목이라고 답함 — 조회가 무엇을 보았는지 밝힘
    asked = [n['name'] for n in (kg.nodes[i] for i in dict.fromkeys(sel.get('nodes') or []) if i in kg.nodes) if n['attrs'].get('menu_hint') and '편성표' not in n['name']
             and any(w in str(sel.get('question_resolved') or '') for w in re.findall(r'[가-힣A-Za-z]{2,}', n['name']) if w not in ('교육과정', '교과목', '과목', '전공', '학과', '학점', '학년', '학기'))]
    cols = list(dict.fromkeys(re.findall(r'(?<![\w가-힣])[A-Za-z_]\w*\.`?([가-힣][\w가-힣]*)', q)))
    if asked and cols: view['조회한 칸'] = '과목 편성표의 %s 칸 — 질문이 말한 표(%s)를 본 것이 아님. 그 표의 값은 근거의 그 항목에 있음' % ('·'.join(cols), ', '.join(asked))
    from . import query_members as qm
    mem = res.get(qm.KEY)
    if mem:   # [12-25 P225 ②] 센 값·합에 든 과목 — 조건이 질문과 맞는지 작성이 볼 수 있게
        view['결과 값에 든 과목 수'] = len(mem)
        view['결과 값에 든 과목'] = [course(c) for c in mem] if full and len(mem) <= qm.FULL else qm.rows(kg, mem, q)
    elif full and (mem == [] or not res['결과 수']):   # [12-25 P314 ②] 조건에 맞는 과목이 없음: 고른 묶음의 과목마다 조회에 쓴 칸의 값
        rows = qm.chosen_columns(kg, sel, q)
        if rows: view['고른 묶음의 과목과 조회에 쓴 칸의 값'] = rows
    if moved:   # [cons_20261203h6 T1] 고르기 조회('조회한 것')와 실제 조회의 칸이 다름 — 항목·값으로
        view['실제 조회에서 바꾼 조건'] = [dict(t) for t in dict.fromkeys(
            (('고르기 조회의 칸', x['칸'].split('.', 1)[-1]), ('값', x.get('원래')), ('실제로 찾은 칸', x['바꾼 칸'].split('.', 1)[-1]),
             ('까닭', '그 값이 고르기 조회의 칸에는 없고 실제로 찾은 칸에 있음')) for x in moved)]
    ones = res.get('한 값만 인쇄된 행') or []
    if ones:   # [cons_20261203h7 P208] 학년 칸·학기 칸에 그 값 하나만 인쇄된 행으로 본 결과(위 '결과'와 다른 것만, 좁힌 칸 이름과 함께) — 어느 쪽이 질문 뜻인지는 작성이 정함
        view['결과의 학년·학기 칸'] = '여러 값이 인쇄된 칸(학년 2.3.4, 학기 1,2 등)도 그 값을 포함하면 넣음'
        view['칸에 그 값 하나만 인쇄된 행만 볼 때'] = [dict({'조건': o['조건']}, **{k: s[k] for k in ('결과 수', '결과') if k in s})
                                         for o in ones for s in [query_view(kg, sel, o, full=False)]]
    scoped = res.get('고른 표의 과목만') or []
    if scoped:   # [cons_20261203h11 원표] 같은 조회를 고른 표의 과목만으로 본 결과(위 '결과'와 다른 것만) — 어느 쪽이 질문 뜻인지는 작성이 정함
        view['고른 표에 있는 과목만 볼 때'] = [dict({'표': o['표']}, **{k: s[k] for k in ('결과 수', '결과') if k in s})
                                      for o in scoped for s in [query_view(kg, sel, o, full=False)]]
    empty = []
    for nid, mem in tables.items():   # [h11 원표] 조회가 쓴 과목 칸 가운데 그 표의 과목 모두가 비어 있는 칸(그 칸으로는 이 표의 과목을 거를 수 없음)
        used = [p for p in cg.course_props(kg, kg.nodes[next(iter(mem))]) if re.search(r'\.`?' + re.escape(p) + r'`?(?![0-9A-Za-z_가-힣])', q)]
        cols = [p for p in used if all(cg.course_props(kg, kg.nodes[c]).get(p) in (None, [], '') for c in mem)]
        if cols: empty.append({'표': kg.name(nid), '이 표의 과목 모두 값이 비어 있는 조회 칸': cols})
    if empty and H11_EMPTY_NOTE: view['고른 표와 조회 칸'] = empty   # [h11b] 끔: 빈 칸 알림을 보고 표 값이 있는데도 '확인할 수 없다'로 흐림(HOLDOUT13:L075·11:D23:2)
    if aggregate_only(res['쿼리']): view.pop('결과 수')   # [cons_20261202h2 ④ T4] 집계만 돌려준 한 행의 '결과 수: 1'을 개수로 읽지 않게(HOLDOUT10:D13:3)
    found_others = list(dict.fromkeys(found_others))
    if found_others:
        deep = full and len(found_others) <= FULL_ITEMS_MAX
        # [m7 M6-6] 펼친 근거(근거·대조용 묶음)에 이미 있는 항목은 이름·종류와 '근거에 있음'만 — 주장을 한 번 더 펼쳐 같은 줄이 두 번 가던 것
        # (dev2_35029·typedev_92054: 영어 조건 34학점 의무 줄이 두 번, typedev_92010: '이 학번' 열림 주장이 두 번)
        have = set(in_evidence or ()) if m7_fixes.on('M6-6') else set()
        if have.intersection(kg.name(n) for n in found_others): m7_fixes.mark(sel, 'M6-6')
        view['찾은 항목'] = [{'항목': kg.name(n), '종류': kg.nodes[n]['kind'], '근거에 있음': True} if kg.name(n) in have else
                           item(kg, n, deep) if full else
                           {'항목': kg.name(n) if kg.applies(n) else oos_text(kg.name(n)), '종류': kg.nodes[n]['kind'], **({} if kg.applies(n) else {'범위': '%s 학생에게 적용되지 않음' % kg.curriculum['짧은 이름']})}
                           for n in found_others]
    if res.get('동점 포함'): view['같은 값 포함'] = '정렬 값이 같은 것 %d개를 함께 넣음' % res['동점 포함']
    limits = [res[k] for k in ('제한', '잘림', '끊김') if res.get(k)]
    if limits: view['일부만'] = ' / '.join(limits)   # 조건에 맞는 것 전부가 아님
    if year_scope: view['연도 범위'] = year_scope
    from . import scope_select   # [cons_20261124s4] 조회 결과의 찾은 항목에도 같은 표시(고칠 것 P5: dev2_30237의 그래프 조회)
    log = scope_select.mark_periods(kg, sel, view)
    if log and isinstance(sel, dict) and full: sel.setdefault('scope_select', []).extend(log)
    return view


def sources(n):
    out = []
    for f in n['facts']:
        s = f['source']
        if s.get('document') == 'PDF': out.append(('%s %s쪽' % (s['document_label'], s['page'])) if s.get('document_label') else 'PDF %s쪽' % s['page'])   # [확장 12-16] 관리자가 올린 PDF는 문서 이름으로
        elif s.get('document') == 'REQUIREMENTS': out.append('PDF %s쪽 (등록 요건)' % '~'.join(map(str, s.get('pages') or [])))
    out += ['PDF %s쪽' % r['page'] for r in n.get('member_rows') or [] if r.get('page')]
    out += ['학사담당자 답변 %d~%d줄' % tuple(q['lines']) for q in n['staff_quotes']]
    return list(dict.fromkeys(out))


def fact_values(n, vals):
    """원문 값을 이름별로 넣는다. 같은 이름에 다른 값이 여럿이면(권장 3과목의 학수번호·권장 이수학기 등) 원문 행(subject)별 표로 둔다."""
    facts = [f for f in n['facts'] if f['status'] != 'REGISTERED']
    distinct = {}
    for f in facts:
        d = distinct.setdefault(f['label'], [])
        v = json.dumps(f['value'], ensure_ascii=False, sort_keys=True)
        if v not in d: d.append(v)
    rows = {}
    for f in facts:
        if len(distinct[f['label']]) == 1: vals.setdefault(f['label'], _val(f['value']))
        else: rows.setdefault(f['source'].get('subject_id') or f['label'], {}).setdefault(f['label'], _val(f['value']))
    return list(rows.values())


_SRC_TAG = re.compile(r'\s*\((?:p\d+|L\d+|사용자 확인|프로그램 계산)[^)]*\)')   # v336: '(프로그램 계산, …)'도 출처 표기로 뗌   # 문장 끝의 출처 표기(p쪽·L줄)는 작성 모델에 주지 않는다(출처는 '출처' 칸)
CLAIMS = '원문이 정한 것'
CLAIM_DEDUPE = True    # 원인 가르기용 스위치: 같은 주장이 여러 항목에 걸리면 처음 항목에만(True) / 항목마다(False, pv33 문장과 같은 꼴)
CLAIM_SOURCES = True   # 원인 가르기용 스위치: PDF가 아닌 근거 종류를 '[근거: …]'로 붙임(True) / 붙이지 않음(False, pv33과 같음 — 출처는 항목의 '출처' 칸)
OPEN_KEY = '원문이 정하지 않은 것'
OPEN_RES = '원문이 정하지 않음'
OPEN_VALUE = '원문이 정하지 않음'
_SRC_NAME = {'PDF': '원문', '학사담당자': '학사담당자 확인', '사용자 확인': '사용자 확인', '계산': '프로그램 계산'}


def claim_row(kg, c):
    """v337(pv34): 주장 하나를 작성 입력 칸으로 — {관계(: 무엇): 값(단위·비교 포함)}, 양상·조건·계산, 근거(원문 PDF가 아닐 때만 — 쪽수는 항목의 '출처' 칸)."""
    v = c.get('값')
    if c['해결'] != '정함': v = OPEN_VALUE
    elif isinstance(v, bool): v = (kg.ontology.get('참거짓 표기', {}).get(c['관계']) or ['예', '아니오'])[0 if v else 1]   # 관계마다 뜻이 드러나는 말
    elif isinstance(v, str) and v in kg.nodes: v = kg.name(v)
    elif isinstance(v, list): v = [kg.name(x) if isinstance(x, str) and x in kg.nodes else x for x in v]
    elif isinstance(v, (int, float)): v = ('%s%s' % (v, c.get('단위') or '')) + (' ' + c['비교'] if c.get('비교') and c['비교'] != '같음' else '')
    r = {(c['관계'] + ': ' + c['세부']) if c.get('세부') else c['관계']: v}
    if c.get('양상'): r['양상'] = c['양상']
    if c.get('조건'): r['조건'] = [kg.name(t) for t in c['조건']]
    if c.get('유도'): r['계산'] = c['유도']
    other = list(dict.fromkeys(_SRC_NAME[s[0]] for s in c['근거'] if s[0] != 'PDF'))
    if other: r['근거'] = other
    return r


def claim_line(r):
    """v337 고침 2(원인 가르기 V1): 주장 칸을 한 줄 글자로 — '관계: 무엇 — 값 (양상) [조건: …] [계산: …] [근거: …]'. 칸·값 그대로를 한 줄에 놓은 것(사실 문장을 지어내지 않음).
    칸 꼴({관계: 값, …})로 주었더니 작성 모델이 값을 풀어 쓰지 않고 '정하지 않음' 한 줄로 끝내는 답이 늘었음(v337 2차 → V1: S 통과 20→23)."""
    (k, v), *rest = list(r.items())
    s = '%s — %s' % (k, ', '.join(map(str, v)) if isinstance(v, list) else v)
    o = dict(rest)
    if o.get('양상'): s += ' (%s)' % o['양상']
    if o.get('조건'): s += ' [조건: %s]' % ', '.join(o['조건'])
    if o.get('계산'): s += ' [계산: %s]' % o['계산']
    if o.get('근거') and CLAIM_SOURCES: s += ' [근거: %s]' % ', '.join(o['근거'])
    return s


STUDENT_COND_KINDS = {'학생 유형', '조건'}   # [m7 M6-3] 학생이 밝히는 조건인 노드 종류(전공유형·영역 조건은 이 챗봇 범위·대상 자체라 표시하지 않음)
MINE = '이 학생의 조건'
MINE_YES = '해당 (사용자 글에서 밝힘)'
MINE_NO = '사용자가 밝히지 않음'
MINE_PART = '일부만 사용자 글에서 밝힘'


def student_nodes(kg, sel):
    """[m7 M6-2·M6-3] 이 학생에 대해 사용자 글로 확인된 조건 노드: 고르기 칸(학생 유형·계열 — selection.parse가 사용자 글로 대조한 값),
    값이 든 조건 칸의 조건 표(예: 영어 시험 → 영어 이수면제 조건), 확정 단계가 입학연도로 정한 학생(이전 학번·2026학번)."""
    slots = (sel or {}).get('slots') or {}
    out = [slots[k] for k in ('student_type', 'field') if isinstance(slots.get(k), str) and slots[k] in kg.nodes]
    out += [t for k, t in kg.slot_tables.items() if slots.get(k)]
    conf = next(iter((sel or {}).get('confirmed') or []), None)
    for role in ('prior_students', 'current_students'):
        node = kg.by_role(role)
        if conf and node and str(conf.get('규칙', '')).startswith(kg.name(node) + '의 '): out.append(node)
    return set(out)


def _mine(kg, condition, student):
    """조건 묶음(조건 노드 ID 튜플)이 이 학생의 조건인지. 학생 조건 종류가 아닌 조건이 섞이면 None(표시하지 않음)."""
    if not condition or not student or any(kg.nodes.get(t, {}).get('kind') not in STUDENT_COND_KINDS for t in condition): return None
    hit = [t for t in condition if t in student]
    return MINE_YES if len(hit) == len(condition) else MINE_PART if hit else MINE_NO


def claim_rows(kg, nid, only_open=False, seen=None, which=None, group_conditions=False, student=None):
    """그 노드의 주장들. seen(주장 id 집합)을 주면 이미 다른 항목에 넣은 주장은 빼고 넣은 것을 더한다. which: '정함'·'원문이 정하지 않음' 가운데 하나만.
    student(m7 M6-3): 이 학생의 조건 노드 집합 — 조건 묶음으로 나눌 때 묶음마다 '이 학생의 조건' 값을 달고 해당 → 조건 없음 → 밝히지 않음 차례로 둔다.
    같은 대상의 면제·의무 가운데 무엇이 앞서는지는 정하지 않는다(온톨로지 관계 규칙 검토 전 — 표시만)."""
    out = []
    for c in kg.claims.get(nid, []):
        if only_open and c['해결'] == '정함': continue
        if which and c['해결'] != which: continue
        if seen is not None and CLAIM_DEDUPE:
            if c['id'] in seen: continue
            seen.add(c['id'])
        out.append(claim_row(kg, c))
    conditions = {tuple(row['조건']) for row in out if row.get('조건')}
    if group_conditions and len(conditions) > 1:
        groups = {}
        for row in out:
            condition = tuple(row.get('조건', ()))
            content = {key: value for key, value in row.items() if key != '조건'}
            groups.setdefault(condition, []).append(claim_line(content))
        # 조건 튜플은 이름(claim_row가 kg.name으로 바꾼 것) — 노드 ID로 되돌려 이 학생의 조건과 맞춘다
        ids = {kg.name(t): t for c in kg.claims.get(nid, []) for t in c.get('조건') or []}
        mine = {cond: _mine(kg, tuple(ids.get(x, x) for x in cond), student) for cond in groups} if m7_fixes.on('M6-3') and student else {}
        rank = lambda cond: 0 if mine.get(cond) == MINE_YES else 2 if mine.get(cond) in (MINE_NO, MINE_PART) else 1
        order = sorted(groups, key=rank) if mine else list(groups)
        return [{'적용 조건': list(condition), **({MINE: mine[condition]} if mine.get(condition) else {}), '이 조건의 내용': groups[condition]}
                if condition else {'별도 조건 표기 없는 내용': groups[condition]}
                for condition in order]
    return [claim_line(row) for row in out]


def _lines(v):
    return [_SRC_TAG.sub('', str(x)).strip() for x in (v if isinstance(v, list) else [v]) if x]


def item(kg, nid, full, rows_ok=True, claim_seen=None, group_conditions=False, student=None):
    n = kg.nodes[nid]
    it = {'항목': n['name'], '종류': n['kind']}
    if not kg.applies(nid): it['범위'] = '이 항목의 규정은 %s 학생에게 적용되지 않음 (적힌 과목·값 자체는 원문 사실)' % kg.curriculum['짧은 이름']
    # v337 고침 1: pv26~pv33처럼 원문이 정한 주장은 값보다 앞에(직접 고르거나 깊이 펼친 항목만), 정하지 않은 주장은 맨 뒤에 — 섞어 뒤에 두었더니 정하지 않은 것만 답하는 꼴이 늘었음(v337 1차)
    if full:
        settled = claim_rows(kg, nid, seen=claim_seen, which='정함', group_conditions=group_conditions, student=student)
        if settled: it[CLAIMS] = settled
    if n['kind'] == '과목':
        it['값'] = course_row(kg, nid)
        a = n['attrs']
        if full:
            it['값'].update({f['label']: _val(f['value']) for f in n['facts'] if f['source'].get('property_id') not in ROW_PIDS})
            if a.get('english'): it['값'][kg.column_names(nid)['ENGLISH_NAME']] = a['english']
        if a.get('roadmap'): it['값']['로드맵 배치'] = a['roadmap']   # v319: 15쪽 로드맵 표의 이 과목 행
        for k, label in (('code_printed', '인쇄된 학수번호'), ('english_name_note', '영문명 표기 확인')):
            if a.get(k): it['값'][label] = a[k]
    else:
        vals = {ATTR_LABELS.get(k, k): _val(v) for k, v in n['attrs'].items() if k not in SKIP_ATTRS | DROP_ATTRS}
        if n['attrs'].get('conditions'):
            vals['적용 조건'] = [{{'targets': '대상', 'year': '연도', 'grade': '학년'}.get(k, k): ([kg.name(t) for t in x] if k == 'targets' else x) for k, x in c.items()}
                             for c in n['attrs']['conditions']]
        multi = fact_values(n, vals)
        if vals: it['값'] = vals
        if multi: it['값 행'] = multi
        if n.get('member_rows') and full and rows_ok:
            # v319: 표의 빈칸을 지우지 않고 '빈칸'으로 둔다(지우면 작성 모델이 '명시 없음'으로 씀 — 7000). 모든 행이 빈 열은 뺀다
            cols = {k for r in n['member_rows'] for k, x in r['values'].items() if x is not None}
            it['행'] = [{k: (_val(x) if x is not None else '빈칸') for k, x in r['values'].items() if k in cols} for r in n['member_rows']]
    if full:
        seen = json.dumps(it, ensure_ascii=False)
        quotes = [_clip(f['source']['quote']) for f in n['facts'] if f['source'].get('quote')]
        quotes += [_clip(q['text'], 600) for q in n['staff_quotes']]
        quotes = [q for q in dict.fromkeys(quotes) if q not in seen]
        if quotes: it['원문'] = quotes
    # v337(pv34): '정한 것'·'정하지 않은 것' 문장 목록과 확인 기록 대신 온톨로지 주장. pv33과 같게 직접 고르거나 깊이 펼친 항목은 모든 주장,
    # 곁가지 항목은 '원문이 정하지 않음' 주장만(단정을 막는 값). 같은 주장이 여러 항목에 걸리면 먼저 넣은 항목에만
    # [cons_20261124m3 F4] 조건부 내용(적용 조건이 붙은 정한 주장)을 보여 주는 항목에는 그 항목의 '원문이 정하지 않음' 주장을 다른 항목에 이미 넣었어도 함께 둔다.
    # m2 integrated_10015: '컴퓨터공학과의 계열 — 원문이 정하지 않음'이 앞 항목(AI융합기초 최소이수학점)에만 붙고, 이공계열 조건부 과목을 나열한
    # 'AI융합기초 선택 과목 (택1)'에는 빠져 작성이 조건부 과목을 컴공 선택지로 넣음. 조건이 없는 항목은 지금처럼 한 번만(v337 중복 제거)
    conditional = full and any(c.get('조건') for c in kg.claims.get(nid, []) if c['해결'] == '정함')
    opens = claim_rows(kg, nid, seen=None if conditional else claim_seen, which=OPEN_RES)
    if opens: it[OPEN_KEY] = opens
    it['출처'] = sources(n)
    return it if kg.applies(nid) else out_of_scope_item(kg, it)


# [cons_20261215h15i P135·P226·P236] 고르기 정의 줄로 범위 밖 학생 질문을 거르는 방법(h15f·h15h)은 범위 안 질문(수강제한 표·편입생)까지
# 범위 밖으로 보내 두 번 실패 → 펼치기 층에서: 이 교육과정에 적용되지 않는 항목(kg.applies 아님)은 다른 학생의 학점 기준값을 작성 입력에 넣지 않는다.
# 넣지 않는 것: '값'·'값 행'의 수 값, 글 속의 'N학점'. 그대로 두는 것: 과목·학과 목록, 표시의 뜻, '3/3' 같은 과목 표기(학점 기준이 아님).
# 원문 근거: 판정 지침 12-02(범위 밖 학생의 요건 값은 표에 있어도 안내하지 않음), AGENTS 1절. 적용 범위는 그래프 값이라 낱말 목록이 아님.
OOS_VALUE = '범위 밖 학생의 기준값이라 넣지 않음'
_OOS_CREDIT = re.compile(r'\d+(?:\.\d+)?\s*학점')
OOS_NOTE = '이 항목은 %s 학생에게 적용되지 않음 — 다른 학생의 학점 기준값은 안내 대상이 아니라 넣지 않음 (적힌 과목·학과 이름은 원문 사실)'


def oos_text(s):
    return _OOS_CREDIT.sub('(%s)' % OOS_VALUE, s) if isinstance(s, str) else s


def out_of_scope_item(kg, it):
    def mask(v, in_values):
        if isinstance(v, bool): return v
        if isinstance(v, (int, float)) and in_values: return OOS_VALUE
        if isinstance(v, str): return oos_text(v)
        if isinstance(v, list): return [mask(x, in_values) for x in v]
        if isinstance(v, dict): return {k: mask(x, in_values) for k, x in v.items()}
        return v
    out = {k: mask(v, k in ('값', '값 행')) for k, v in it.items() if k not in ('범위', '출처')}
    # [cons_20261215h15i2] 가린 값이 없는 항목(수강제한 표·※ 과목·학생 유형 목록)은 h15d 글자 그대로 — h15i가 이 항목에도 새 범위 문구를 붙여
    # 작성이 학수번호·'3/3'까지 '안내 대상 아님'으로 답함(세트16 D06·17 D11 수강제한 표 대화, 외부 7턴 표현 변화)
    if all(out[k] == it[k] for k in out): return it
    out['범위'] = OOS_NOTE % kg.curriculum['짧은 이름']
    out['출처'] = it['출처']
    return {k: out[k] for k in it}


def expand(kg, sel):
    """sel: 고르기 결과(nodes, courses, slots, list_courses). 반환: 근거 항목·관계·계산."""
    order, full, rows, triples = [], {}, {}, []
    def add(nid, how, depth):
        # 컴공 단일전공 해당 없음 항목은 직접 고른 때만 넣는다
        if depth > 0 and not kg.applies(nid): return False
        if nid not in order: order.append(nid)
        if how != FULL or depth > max_depth or full.get(nid, 99) <= depth: return True
        full[nid] = depth
        for direction, types, child_how in RULES.get(kg.nodes[nid]['kind'], []):
            edges = kg.out[nid] if direction == 'out' else kg.inn[nid]
            for e in edges:
                if e['type'] not in types: continue
                other = e['dst_node'] if direction == 'out' else e['src_node']
                if child_how == ROWS and kg.nodes[other]['kind'] == '과목':
                    rows.setdefault((nid, TABLE_NAMES.get(e['type'], e['type'] + ' 과목')), []).append(other); continue
                # 영역의 '필수 이수' 묶음은 그 영역 요건의 일부이므로 단계를 늘리지 않는다
                if add(other, child_how, depth + (0 if e['type'] in SAME_LEVEL else 1)): triples.append((e['src_node'], e['type'], e['dst_node']))
        if kg.nodes[nid]['kind'] == '과목':
            for direction, types in COURSE_PARENT:
                for e in (kg.out[nid] if direction == 'out' else kg.inn[nid]):
                    if e['type'] not in types: continue
                    parent = e['dst_node'] if direction == 'out' else e['src_node']
                    for e2 in kg.out[parent]:
                        if e2['type'] == '세부 규정' and add(e2['dst_node'], ITEM, depth + 2): triples.append((parent, '세부 규정', e2['dst_node']))
        # v319: 요건의 '합계'는 여러 단계 아래까지 넣는다(전공 78 ← 최소전공 45 ← 전공선택 24가 한 단계만 들어가 24가 빠짐 — 30225)
        if kg.nodes[nid]['kind'] == '요건':
            for c in sorted(_sum_parts(kg, nid)):
                if add(c, ITEM, depth + 1):
                    triples.extend((c, '합계', d) for d in kg.targets(c, '합계'))
    roots = list(sel.get('nodes') or []) + ['C.' + c for c in sel.get('courses') or []]
    explicit_roots = [r for r in dict.fromkeys(roots) if r in kg.nodes]
    slots = sel.get('slots') or {}
    student = student_nodes(kg, sel)   # [m7 M6-2·M6-3] 사용자 글로 확인된 이 학생의 조건
    for k in ('student_type', 'field'):
        if slots.get(k) in kg.nodes: roots.append(slots[k])
    computed, items_only, scope_ids = [], [], []
    admission = bounds(slots.get('admission_year'))
    applicable = bounds(slots.get('curriculum_year'))
    prior, current = kg.by_role('prior_students'), kg.by_role('current_students')
    source_year = kg.curriculum['연도']
    current_span = (source_year, source_year)
    student_type = slots.get('student_type')
    ordinary = student_type in (None, current, prior)
    prior_admission = prior and admission and admission[1] < kg.nodes[prior]['attrs']['admission_before']
    current_admission = current and admission and admission == bounds(kg.nodes[current]['attrs']['admission_year']) and ordinary
    requested_current = bool(applicable and overlap(applicable, current_span))
    unrelated = (
        bool(applicable and not requested_current)
        or bool(admission and not applicable and not current_admission)
    )
    year_scope = None
    effects = {}
    has_periods = any(transition_span(kg, n) is not None for n in kg.nodes)   # [확장 12-23 P302] 적용연도 구간 항목이 없는 교육과정 층에서는 경과조치 대조를 하지 않는다
    if admission or applicable:
        year_scope = {'자료의 교육과정 연도': source_year}
        year_scope.update({label: slots[k] for k, label in AXES.items() if bounds(slots.get(k))})
        year_scope['경과조치 판단 기준'] = AXES['curriculum_year']
        if sel.get('confirmed'):   # 확정 단계(confirm.py): 학생이 말한 적용연도가 아니라 입학연도로 정한 값
            year_scope['교육과정 적용연도를 정한 방법'] = _basis(sel['confirmed'][0])
        if not applicable:
            both = either_year(kg, sel.get('confirm_exception_span'), admission)   # [12-26 F515]
            year_scope['교육과정 적용연도'] = either_text(both) + ' — 어느 쪽이든 걸리는 경과조치가 같음' if both else '질문에 제시되지 않음'
        if unrelated:
            year_scope['자료의 요건 사용'] = '교육과정 적용연도를 확인하거나 자료 연도의 기준을 설명할 때 참고'
        if prior_admission and ordinary:
            roots = [r for r in roots if r != prior]
            items_only.append(prior)
            roots += [r for r in kg.sources(prior, '적용 대상') if transition_span(kg, r) is None]
        elif current_admission and (not applicable or requested_current):
            roots.append(current)
        if applicable and applicable != current_span and has_periods:
            effects, matches, available = transition_effects(kg, applicable)
            scope_ids.extend(available)
            coverage = sorted({transition_span(kg, t) for t in available})
            block = {
                '교육과정 적용연도': show(applicable),
                '경과조치 표에서 확인한 항목': [transition_row(kg, t, match) for t, match in matches],
                '경과조치 표에 있는 교육과정 적용연도 구간': [show(s) for s in coverage],
            }
            gaps = uncovered(applicable, coverage)   # [cons_20261124s4] 칸 이름 대신 '원문이 정하지 않은 것' 줄(고칠 것 P35·P36)
            if gaps:
                block[OPEN_KEY] = ['경과조치: 교육과정 적용연도 %s의 경과조치 — %s (19쪽 표에 이 연도의 행이 없음)'
                                   % (g[0] if g[0] == g[1] else '%d~%d' % g, OPEN_VALUE) for g in gaps]
            computed.append(block)
    comparisons = []
    if slots.get('english_test') and english_named(kg, slots['english_test']):
        table = kg.slot_tables.get('english_test')   # 그 조건 표를 '조건'으로 쓰는 규정을 펼친다
        roots += kg.sources(table, '조건') if table else []
        if not unrelated:
            # [cons_20261202h2 ⑧ E] 시험을 둘 이상 말하면 모두 비교한다 — slots는 같은 이름 조건의 마지막 값만 담음(HOLDOUT9:L105 'OPIc IM1'·'TOEIC 600점' 중 TOEIC만)
            tests = [x['value'] for x in ((sel.get('slot_quotes') or {}).get('english_test') or []) if isinstance(x, dict) and isinstance(x.get('value'), str)]
            for t in dict.fromkeys(tests or [slots['english_test']]): comparisons += english_compare(kg, t)
    if slots.get('credits') and not unrelated and not sel.get('list_courses') and not sel.get('credit_observations'):
        comparisons += credit_compare(kg, slots['credits'], roots)
    if year_scope:
        for row in comparisons: row['비교 기준 교육과정 연도'] = source_year
    computed += comparisons
    roots = [r for r in dict.fromkeys(roots) if r in kg.nodes]
    # 고른 과목 묶음에 이미 들어 있는 과목은 묶음의 과목 표로 충분하므로 따로 펼치지 않는다
    in_sets = {e['dst_node'] for r in roots if kg.nodes[r]['kind'] == '과목 묶음' for e in kg.out[r] if e['type'] == '포함'}
    # [m7 M6-7] 단, 직접 고른 과목이 묶음 표의 한 줄에 없는 값(15쪽 로드맵 배치 attrs.roadmap, 표시 기호의 '표시' 간선)을 가지면 과목 항목을 남긴다
    # (existing396_7330: 운영체제를 전공필수 9과목 묶음과 함께 골라 과목이 빠지면서 '* 필수교과목' 표시·3학년 2학기 로드맵 근거가 사라짐)
    kept_courses = [r for r in roots if r in in_sets and r in explicit_roots and m7_fixes.on('M6-7')
                    and (kg.nodes[r]['attrs'].get('roadmap') or kg.sources(r, '표시'))]
    roots = [r for r in roots if r not in in_sets]
    # v324(②): 고른 항목 수로 깊이를 줄이던 규칙(2개 이하 2단계, 6개 이하 1단계, 그 이상 0단계)을 없앤다 — 항상 MAX_DEPTH.
    # v316 고르기 860턴에서 이 규칙이 바꾼 턴은 27개뿐이고, 없애도 작성 입력 45KB 한도를 넘는 턴 0(최대 37,995바이트 그대로).
    # 입력 크기는 작성 단계의 바이트 한도(writer.NOTE_BUDGET_BYTES, 고른 항목이 아닌 근거부터 줄임)가 따로 지킨다.
    max_depth = MAX_DEPTH
    for r in roots: add(r, FULL, 0)
    for r in items_only: add(r, ITEM, 1)
    for c in kept_courses:   # [m7 M6-7] 과목은 값만(ITEM — 로드맵 배치 포함), 그 과목에 '표시'를 단 표시 기호도 항목·관계로
        add(c, ITEM, 0)
        for mark in kg.sources(c, '표시'):
            if add(mark, ITEM, 1): triples.append((mark, '표시', c))
        m7_fixes.mark(sel, 'M6-7')
    # 영역의 과목 목록: 고르기에서 목록을 원한 경우만(아니면 과목 수만)
    for nid in [x for x in order if kg.nodes[x]['kind'] == '영역']:
        members = kg.sources(nid, '속함', '채울 수 있음')
        if sel.get('list_courses') and full.get(nid) == 0:
            for ix in kg.targets(nid, '색인'): add(ix, FULL, 1)   # v319: 목록을 원하면 영역의 색인(학년·학기별 편성 과목)도
        if not members and sel.get('list_courses') and full.get(nid) == 0:   # 하위 영역에만 과목이 있는 영역(예: 교양)
            # v319: 과목 수만 주던 것을 하위 영역별 과목명 목록으로(7101·7103). 너무 길면 과목 수만
            subs = {kg.name(c): sorted(names(kg, area_courses(kg, c))) for c in kg.targets(nid, '구성')}
            if sum(len(v) for v in subs.values()) <= NAME_LIST_LIMIT: computed.append({'항목': kg.name(nid), '하위 영역별 과목': subs})
            else: computed.append({'항목': kg.name(nid), '하위 영역별 과목 수': {k: len(v) for k, v in subs.items()}})
        if not members: continue
        if nid not in full: continue   # 과목 질문 등에서 곁가지로 들어온 영역은 과목 수를 세지 않는다
        # 과목 나열은 직접 고른 영역만, 그리고 길지 않을 때만. 그 밖에는 과목 수만 준다(작성 모델 입력 한도)
        if sel.get('list_courses') and full[nid] == 0 and len(members) <= LIST_ROW_LIMIT: rows[(nid, '이 영역의 과목')] = members
        elif sel.get('list_courses') and full[nid] == 0 and len(members) <= NAME_LIST_LIMIT:   # v319: 길면 과목명만
            computed.append({'항목': kg.name(nid), **general_fix.credit_names(kg, members, sel.get('question_resolved')), '과목 수': len(members), '과목명': sorted(names(kg, members))})   # [12-25 F322] '사회와문화는 2학점짜리도 있어요?'에 학점 없는 이름 68개만 주어 다른 영역의 과목을 댐
        elif sel.get('list_courses') and full[nid] == 0:
            computed.append({'항목': kg.name(nid), '과목 수': len(members), '목록이 길어 나열하지 않음': True,
                             '하위 영역별 과목 수': {kg.name(c): len(area_courses(kg, c)) for c in kg.targets(nid, '구성')}})
        else: computed.append({'항목': kg.name(nid), '이 영역에 속하거나 채울 수 있는 과목 수': len(members), **(general_fix.credit_names(kg, members, sel.get('question_resolved')) if full[nid] == 0 else {})})   # [12-25 F249]
    # 조건부 과목의 조건이 이 학과 계열이면 그 사실(사용자 확인)을 함께 둔다
    cond = {(e['src_node'], e['dst_node']) for ids in rows.values() for c in ids for e in kg.inn[c] if e['type'] == '조건부 선택 가능'}
    if any(st in kg.program_fields for st, _ in cond) or any(n in kg.program_fields for n in order):
        for f in kg.program_fields:
            prog = kg.by_role('program')
            triples.append((prog, '해당 계열', f)); add(prog, ITEM, 1); add(f, ITEM, 1)
    sets_ = {k: set(v) for k, v in rows.items()}
    # 같은 과목 표가 여러 항목에 붙으면 하나만 남긴다. 같은 크기면 컴공 단일전공에 해당하는 항목의 표를 남긴다
    # (해당 없음 항목에만 표가 남으면 작성 모델이 과목 사실까지 쓰지 않음), 그다음은 먼저 넣은 항목.
    na = lambda k: not kg.applies(k[0])
    rank = lambda k: (na(k), list(rows).index(k))
    keep = {k for k in rows if not any(o != k and sets_[k] <= sets_[o] and (len(sets_[o]) > len(sets_[k]) or rank(o) < rank(k)) for o in rows)}
    items, items_source, dropped_ids = [], [], set()
    seen_claims = set()
    for nid in order:
        n = kg.nodes[nid]
        reference = has_periods and unrelated and n['kind'] in COHORT_KINDS and n['topic'] != 'APPLY' and kg.applies(nid)
        if reference and nid not in effects:
            dropped_ids.add(nid)
            continue
        it = item(kg, nid, nid in full, rows_ok=full.get(nid, 9) <= 1, claim_seen=seen_claims, group_conditions=True, student=student)
        if nid in explicit_roots and it.get('행'):   # [12-25] 칸 값이 몇 가지뿐인 표(연계표)는 값별 이름으로 묶어 준다
            group = table_groups.crossed(kg, nid)
            if group: computed.append(group)
            group = table_groups.extremes(kg, nid, it['행'], sel.get('question_resolved'))   # [12-25 F151]
            if group: computed.append(group)
        if nid in explicit_roots and it.get('값 행'):   # 영역을 번호로만 적은 표(16쪽 권장표의 '균형교양(4영역)')
            group = table_groups.areas(kg, nid, it['값 행'])
            if group: computed.append(group)
        # Keep the selection boundary visible after traversal. Linked evidence remains available.
        if explicit_roots and any(other not in explicit_roots for other in order):
            it = {'조회 경로': '질문에서 선택' if nid in explicit_roots else '선택 항목에서 연결', **it}
        if nid in effects:
            it['교육과정 적용연도에 연결된 경과조치'] = [
                {'관계': rel, '항목': kg.name(t), '겹치는 적용연도': show(match)} for rel, t, match in effects[nid]
            ]
        span = transition_span(kg, nid)
        if applicable and span:
            matches_requested = overlap(applicable, span)
            it['요청한 교육과정과 겹치는 적용연도'] = show(matches_requested) if matches_requested else '겹치지 않음'
        for (owner, label), cids in rows.items():
            if owner == nid and (owner, label) in keep:
                table = []
                for c in dict.fromkeys(cids):
                    r = course_row(kg, c)
                    conds = [kg.name(e['src_node']) for e in kg.inn[c] if e['type'] == '조건부 선택 가능']
                    if conds: r['선택 조건'] = conds
                    table.append(r)
                it.setdefault('과목', {})[label] = table
                if nid in explicit_roots and n['kind'] != '영역':   # [12-25] 이수구분이 섞인 표(수강제한 목록 등)는 이수구분마다·행마다 세어 준다
                    group = table_groups.mixed(kg, nid, cids, it.get('값 행'))
                    if group: computed.append(group)
        # A conditional alternative and the common options belong to one choice.
        # A student-only course marker has no alternative edge to that choice.
        if kg.nodes[nid]['attrs'].get('choose'):
            alternatives = {}
            for rule in kg.sources(nid, '대안'):
                for course in kg.targets(rule, '선택 가능'):
                    conditions = set(kg.sources(course, '조건부 선택 가능')) & set(kg.targets(rule, '적용 대상'))
                    if conditions:
                        alternatives.setdefault(course, set()).update(conditions)
            if alternatives:
                common = kg.targets(nid, '포함')
                choice = []
                for course in dict.fromkeys([*common, *alternatives]):
                    row = course_row(kg, course)
                    if course not in common:
                        row['선택 조건'] = [kg.name(c) for c in sorted(alternatives[course])]
                    choice.append(row)
                table = it.setdefault('과목', {})
                table.pop(TABLE_NAMES['포함'], None)
                table['같은 선택 칸의 과목'] = choice
        (items_source if reference else items).append(it)
    pairs = table_groups.joined(computed, sel.get('question_resolved') or '')
    if pairs: computed.append(pairs)
    items += duty_items(kg, explicit_roots, items)   # [12-24 P127·P128·P133]
    # 현재 자료의 규정이 관계 이름을 통해 다른 교육과정의 요구사항으로 새어 들어가지 않도록 한다.
    rel = [[kg.name(a), REL_TEXT.get(t, t), kg.name(b)] for a, t, b in dict.fromkeys(triples) if a not in dropped_ids and b not in dropped_ids]
    groups = {f'{source_year} 교육과정의 요건·규정 (경과조치 대조용)': items_source} if items_source else {}
    historical_tables = None
    # [cons_20261124e] 확정 단계가 입학연도로 적용연도를 정했으면 고르기의 처리 방식이 근거 없음·개인 판정 안내여도 19쪽 표를 대조한다
    # (det 학번 판정 existing396_5122: '2019학번 심층상담'을 근거 없음으로 골라 표 대조가 빠짐 — 22_det_학번후보_판정.md 확정 층).
    # 근거 없음은 근거 항목이 있으면 작성 단계에서 조회로 바뀌므로(service.py) 이 표가 그 학생의 근거가 된다.
    table_routes = ('LOOKUP', 'NO_EVIDENCE', 'PERSONAL') if sel.get('confirmed') else ('LOOKUP',)
    if has_periods and unrelated and sel.get('route') in table_routes and (applicable or (prior_admission and ordinary)):
        historical, cited = historical_evidence(kg, explicit_roots, applicable, admission,
                                                next(iter(sel.get('confirmed') or []), None),
                                                exception=sel.get('confirm_exception_span'),   # [cons_20261202h2 ⑦ B]
                                                question=sel.get('question_resolved') or '')   # [12-24 P147]
        if historical:
            historical_tables = [r for r in explicit_roots if kg.nodes[r].get('member_rows')]
            current_reference = [
                {**item(kg, r, False), '적용 상태': '자료 연도 기준, 질문 속 교육과정에 적용된다고 확인하지 않음'}
                for r in explicit_roots
                if kg.nodes[r]['kind'] in COHORT_KINDS and kg.nodes[r]['topic'] != 'APPLY' and kg.applies(r)
            ]
            # [m7 M6-2] 고른 '적용 교육과정' 규정(주제 APPLY, 19쪽 묶음·조항 아님) 가운데 조건 없는 정함 주장이나 이 학생 조건의 정함 주장이 있는 것은
            # 2026 요건이 아니라 이 학생에게 직접 걸리는 담당자 규정이므로 깊은 항목으로 남긴다(typedev_92037·92039: 이수 학기 편성표·복학생 입학연도 규정이
            # 표 대조로 갈아 끼우며 사라짐). 다른 학생 유형 조건뿐인 규정(예: 2026학번 경과조치 없음)은 지금처럼 뺀다.
            kept = [r for r in explicit_roots if m7_fixes.on('M6-2') and own_rule(kg, r, student)]
            kept_seen = set()
            # [12-24 P101] 고른 조건·설명·표시 항목(영어 이수면제 시험별 점수 등)의 내용을 버리면 자료에 있는 값을 없다고 답한다(2019학번의 '토플은 몇 점').
            # 내용을 다 주고 어느 교육과정 자료의 값인지만 적는다. 경과조치 조항은 위 표 대조에 내용이 있으므로 지금처럼 이름만.
            def _picked(r):
                if r in kept: return item(kg, r, True, claim_seen=kept_seen, group_conditions=True, student=student)
                if kg.nodes[r]['kind'] not in ('조건', '설명', '표시 기호') or transition_span(kg, r) or not kg.applies(r): return item(kg, r, False)   # 과목·학생 유형은 지금처럼(과목 줄은 따로 들어감)
                return {**item(kg, r, True, claim_seen=kept_seen, group_conditions=True, student=student), '적용 상태': '%d 교육과정 자료의 값' % source_year}
            items = [historical] + [
                _picked(r)
                for r in explicit_roots
                if r in kept or (kg.nodes[r]['kind'] not in COHORT_KINDS and kg.nodes[r]['topic'] != 'APPLY')
            ]
            if kept: m7_fixes.mark(sel, 'M6-2')
            groups = {f'{source_year} 교육과정 선택 항목 (대조용)': current_reference} if current_reference else {}
            rel, computed, scope_ids = [], [], cited
    # [cons_20261124s4] S4 근거 선별: 적용연도 밖 19쪽 조항·괄호 연도·이전 학번에게 간 2026 대조용 항목을 값으로 표시(scope_select.py)
    from . import scope_select
    scope_log = (scope_select.mark_periods(kg, sel, items, groups, computed) + scope_select.mark_prior_reference(kg, sel, groups)
                 + scope_select.mark_other_year_reference(kg, sel, items, groups))
    if scope_log and isinstance(sel, dict): sel.setdefault('scope_select', []).extend(scope_log)
    return {'items': items, 'groups': groups, 'relations': rel, 'computed': computed,
            'node_ids': list(dict.fromkeys(order + scope_ids)), 'root_names': [kg.name(r) for r in roots],
            'selected_tables_for_historical_comparison': historical_tables,
            'year_scope': year_scope, 'year_scope_sources': sorted({s for t in scope_ids for s in sources(kg.nodes[t])})}


TRANSITION_EDGES = ('경과조치가 대신함', '경과조치가 2026 요건 해제', '경과조치가 같은 대상의 과거 요건 해제', '경과조치와 관계(원문이 정하지 않음)',
                    '경과조치가 이수를 요구함', '경과조치가 이수 의무 면제')
COHORT_KINDS = {'요건', '규정', '영역', '과목 묶음'}       # 2026 교육과정의 요건·규정을 가진 항목
INHERIT = ('구성', '요건', '필수 이수', '세부 규정')     # 영역에 대한 경과조치는 그 하위 영역·요건·필수 묶음에도 미친다


def transition_span(kg, nid):
    a = kg.nodes[nid]['attrs']
    return (a['year_from'], a['year_to']) if 'year_from' in a else None


def duty_items(kg, roots, items):
    """[12-24 P127·P128·P133] ① 같은 이름표의 요건 가운데 몫(최소전공 전공선택 24)만 고르고 전체(전공선택 57)를 고르지 않았으면 그 값이 몫임을 항목에 적는다.
    ② 한 상위 영역(교양)의 하위 영역 하나를 통째로 고르고(기초교양, 또는 그 아래 묶음 전부) 형제 영역에 '영역별 각 N과목' 의무가 있는데 고르지 않았으면 그 요건 이름을 한 줄로 더한다."""
    from .credit_observations import label
    chosen = [r for r in roots or [] if r in kg.nodes]
    for r in chosen:
        if kg.nodes[r]['kind'] != '요건': continue
        for total in kg.targets(r, '합계'):
            if total not in chosen and kg.applies(total) and label(kg.nodes[total]) == label(kg.nodes[r]):
                for it in items:
                    if it.get('항목') == kg.name(r): it['이 값의 성격'] = '전체 요건 가운데 한 몫 — 전체 요건: %s' % kg.name(total)
    def area(n):
        k = kg.nodes[n]['kind']
        if k == '영역': return n
        got = kg.sources(n, '요건') if k == '요건' else kg.sources(n, '필수 이수') if k == '과목 묶음' else []
        return next((a for a in got if kg.nodes[a]['kind'] == '영역'), None)
    areas = {a for a in map(area, chosen) if a}
    out = []
    for top in {t for a in areas for x in [a, *kg.sources(a, '구성')] for t in kg.sources(x, '구성')}:
        kids = kg.targets(top, '구성')
        whole = [k for k in kids if k in areas or (kg.targets(k, '구성') and set(kg.targets(k, '구성')) <= areas)]
        if top in areas or len(whole) != 1: continue
        duty = {}
        for k in kids:
            if k in whole or k in areas or set(kg.targets(k, '구성')) & areas: continue
            reqs = [r for r in kg.targets(k, '요건') if kg.applies(r) and not kg.nodes[r].get('applies_not')]
            if any(kg.nodes[r]['attrs'].get('op') == '영역별 이상' for r in reqs) and not set(reqs) & set(chosen): duty[kg.name(k)] = [kg.name(r) for r in reqs]
        if duty: out.append({'항목': '%s에서 함께 채워야 하는 다른 영역의 의무 요건' % kg.name(top), '종류': '요건', '값': duty,
                             '출처': sorted({s for k in kids for r in kg.targets(k, '요건') if kg.name(r) in sum(duty.values(), []) for s in sources(kg.nodes[r])})})
    return out


def own_rule(kg, nid, student):
    """[m7 M6-2] 적용 교육과정 규정(주제 APPLY, 19쪽 묶음·조항 아님, 지금 교육과정에 적용)이고, 정함 주장 가운데 조건이 없거나
    조건이 이 학생의 조건과 겹치는 것이 하나 이상 있는가."""
    if kg.nodes[nid]['topic'] != 'APPLY' or transition_span(kg, nid) is not None or not kg.applies(nid): return False
    return any(c['해결'] == '정함' and (not c.get('조건') or set(c['조건']) & student) for c in kg.claims.get(nid, []))


def effective_span(kg, nid):
    """[cons_20261124s4] (경과조치 묶음 구간 — 적용 여부를 겹침으로 가르는 구간, 괄호 연도 또는 None).
    [m7 M6-4] 반환 차례는 그대로 둔다(겹침 판단은 묶음 구간). 뜻: 묶음 밖 → 적용되지 않음, 괄호 안 → 해제(두 읽기 모두), 묶음 안·괄호 밖 → 원문이 정하지 않음.
    칸 이름은 transition_row·scope_select 가2·가3이 이 뜻대로 단다. s4 때의 설명(반환 = 원문이 정한 적용 구간, 뜻이 원문 미정인 항목 연도):
    항목 연도의 '뜻'에 '원문이 정하지 않음' 주장이 걸린 항목(19쪽 괄호 연도 — 현장실습 2012~2016, 한국사의이해 2014~2017, 주장 TI.T2002_2020.fieldwork#1)은
    그 연도가 적용연도인지 원문이 정하지 않았으므로, 원문이 정한 적용 구간을 그 항목이 든 경과조치 묶음 구간(attrs.clause_range)으로 본다(고칠 것 P8·P25)."""
    own = transition_span(kg, nid)
    a = kg.nodes[nid]['attrs']
    if own and a.get('clause_range') and tuple(a['clause_range']) != own and any(
            c.get('해결') == OPEN_RES and c.get('관계') == '뜻' for c in kg.claims.get(nid, [])):
        return tuple(a['clause_range']), own
    return own, None


def transition_effects(kg, applicable):
    """원문 경과조치 범위와 요청한 교육과정 적용연도의 교집합 및 연결을 찾는다."""
    available = [nid for nid, n in kg.nodes.items() if n['kind'] == '경과조치 항목' and transition_span(kg, nid)]
    effects, matches = {}, []
    for t in available:
        match = overlap(applicable, transition_span(kg, t))
        if not match:
            continue
        matches.append((t, match))
        for e in kg.out[t]:
            if e['type'] not in TRANSITION_EDGES: continue
            for d in [e['dst_node']] + sorted(descendants(kg, e['dst_node'])):
                effects.setdefault(d, []).append((e['type'], t, match))
    return effects, matches, available


def either_year(kg, exception, admission):
    """[12-26 F515] '(선배는 06학번) 선배도 교양 26이에요?'에 26이 맞다면서 '적용연도가 확인되지 않았다'고 덧붙임 — 19쪽이 적용 교육과정을 따로 정한 구간의 학번도, 입학연도와 그 따로 정한 연도에 걸리는 경과조치가 (따로 정한 조항 말고) 모두 같으면 어느 쪽인지 몰라도 값이 정해진다.
    그럴 때만 (입학연도, 따로 정한 연도, 그 조건)을 돌려준다. 걸리는 조항이 하나라도 다르면 None — 지금처럼 확인되지 않음으로 둔다. 어느 연도인지는 정하지 않는다."""
    year = (exception or {}).get('입학연도')
    if type(year) is not int or admission != (year, year): return None
    def hit(y):
        out = set()
        for t, n in kg.nodes.items():
            if n['kind'] != '경과조치 항목' or not transition_span(kg, t): continue
            whole, paren = effective_span(kg, t)
            if overlap((y, y), whole) or overlap((y, y), transition_span(kg, t)): out.add((t, bool(paren and overlap((y, y), paren))))
        return out
    mine, found = hit(year), []
    for t, _p in mine:
        v = kg.nodes[t]['attrs'].get('values') or {}
        m = re.match(r'\s*((?:19|20)\d\d)\s*학년도', str(v.get('적용 교육과정') or ''))
        if m: found.append((t, int(m[1]), str(v.get('조건') or '')))
    if len(found) != 1 or found[0][1] == year: return None
    (rule, other, when) = found[0]
    return (year, other, when) if {x for x in mine if x[0] != rule} == {x for x in hit(other) if x[0] != rule} else None


def either_text(both):
    """either_year의 값을 읽는 글로 — '2012년 2월 이후 졸업대상자이면 2008, 아니면 2006'."""
    return '%s이면 %d, 아니면 %d' % (both[2], both[1], both[0]) if both[2] else '%d 또는 %d' % both[:2]


def descendants(kg, nid):
    out, stack = set(), [nid]
    while stack:
        for e in kg.out[stack.pop()]:
            o = e['dst_node']
            if e['type'] in INHERIT and kg.nodes[o]['kind'] != '과목' and o not in out: out.add(o); stack.append(o)
    return out


def transition_row(kg, t, match):
    a = kg.nodes[t]['attrs']
    det, paren = effective_span(kg, t)
    row = {'항목': kg.name(t), '효과': a.get('effect')}
    if paren and m7_fixes.on('M6-4'):
        # [m7 M6-4] 괄호 안(원문에 적힌 학년도)은 괄호를 해제 대상 적용년도로 읽든 요건이 있던 연도로 읽든 해제되는 구간이고,
        # 열린 것은 묶음 구간 가운데 괄호 밖 연도뿐이다(05_판정규칙 R2) — s4는 묶음 구간을 '원문 적용연도', 괄호를 '뜻 미정'으로 뒤바꿔 보였음(dev2_30017)
        from .scope_select import PAREN_KEY_M7, SPAN_KEY_M7, OUTSIDE_KEY_M7
        row[PAREN_KEY_M7] = show(paren)
        row[SPAN_KEY_M7] = show(det)
        row[OUTSIDE_KEY_M7] = OPEN_VALUE
    elif paren:   # [cons_20261124s4] 괄호 연도는 적용연도라고 적지 않는다(뜻은 원문이 정하지 않음) — 묶음 구간을 따로
        row['원문 교육과정 적용연도(이 조항이 든 묶음)'] = show(det)
        row['이 조항에 적힌 괄호 연도(뜻은 원문이 정하지 않음)'] = show(paren)
    else:
        row['원문 교육과정 적용연도'] = show(det)
    if match:
        row['요청과 겹치는 적용연도'] = show(match)
    if a.get('values'):
        values = dict(a['values'])
        meanings = {kg.nodes[parent]['attrs']['parenthesized_meaning']
                    for parent in kg.sources(t, '세부 항목')
                    if kg.nodes[parent]['attrs'].get('parenthesized_meaning')}
        if len(meanings) == 1:
            meaning = meanings.pop()
            for label, cell in values.items():
                match_cell = re.fullmatch(r'(\d+)\s*\(\s*(\d+)\s*\)', str(cell))
                if match_cell:
                    values[label] = {'원문 표기': cell, '본값': match_cell[1], meaning: match_cell[2]}
        row['원문 값'] = values
    opens = claim_rows(kg, t, which=OPEN_RES)   # v337: 경과조치 항목의 정하지 않은 것도 주장으로
    if opens: row[OPEN_KEY] = opens
    row['출처'] = sources(kg.nodes[t])
    return row


def transition_subject(kg, row):
    node = kg.nodes[row]
    attrs = node['attrs']
    fields = frozenset(attrs.get('values') or {})
    targets = frozenset((e['type'], e['dst_node']) for e in kg.out[row] if e['type'] in TRANSITION_EDGES)
    if fields and targets and attrs.get('effect'):
        return node['topic'], frozenset(node['applies']), attrs['effect'], fields, targets
    return None


def _basis(confirmed):
    """확정 단계(confirm.py)가 남긴 근거의 종류만(예: 학사담당자 확인). 줄 번호는 기록(sel['confirmed'])에만 둔다(독립 검토: 답에 새는 것 막기)."""
    return '입학연도 교육과정 규칙(' + ', '.join(confirmed.get('근거') or []) + ') — ' + (confirmed.get('조건') or '')


def historical_evidence(kg, selected, applicable, admission, confirmed=None, exception=None, question=''):
    """Keep the requested effect independent of other rows in the matching table.
    confirmed: 확정 단계가 입학연도로 정한 적용연도(있으면 '질문에 명시된'이 아니라 '입학연도 기준으로 확정한'으로 적는다)."""
    span = applicable or admission
    _, matches, available = transition_effects(kg, span)
    directly_selected = set(selected)
    # [cons_20261202h2 ⑦ C] 경과조치 대상의 하위 항목(구성·요건·필수 이수·세부 규정 — transition_effects가 효과를 넓히는 INHERIT와 같은 규칙)을 고른 턴도 그 조항과 잇는다
    # (HOLDOUT9:D11:3 — 균형교양의 '요건' R.GE.BAL.AREAS를 골라 '기초교양 및 균형교양 이수 의무 면제'(대상 A.GE.BAL) 조항이 표 대조에 없었음)
    linked = {t for t in available if directly_selected.intersection(
        {d for x in kg.targets(t, *TRANSITION_EDGES) for d in [x, *descendants(kg, x)]})}
    table_roots = {
        parent for t in available for parent in kg.sources(t, '세부 항목')
        if transition_span(kg, parent)
    }
    chosen_tables = directly_selected & table_roots
    chosen_effects = directly_selected.intersection(available)
    # A row selected alongside a broad table is corroborating context when a
    # separate selected topic already identifies its own transition effect.
    # [cons_20261204h15 E] 고르기가 직접 고른 행은 지우지 않는다(옛: 다른 고른 주제에 이어진 행이 있으면 같은 표의 직접 고른 행을 '보조 맥락'으로 지움 —
    # HOLDOUT15:L229 현장실습·한국사를 함께 물었는데 현장실습 해제 행이 빠짐)
    targeted = linked | chosen_effects
    # [cons_20261124e] 확정된 학생은 고른 항목이 경과조치와 이어지지 않아도 그 연도의 표 대조(해당 표·표가 다루지 않는 연도·소급 학점 행)를 준다
    # (dev2_30203 '2025학번 경과조치': 2026 규정만 골라 '2025는 표에 없음'이 입력에 없었음).
    # [cons_20261202h2 ⑦ B] exception: 확정 단계가 19쪽 예외 구간이라 확정하지 않은 단일 학번 — 그 구간의 행(예외 행·소급 학점 행)을 아래 else 갈래로 준다(적용연도는 '미확인' 그대로)
    if not targeted and not chosen_tables and not confirmed and not exception:
        return None, []

    matched = dict(matches)
    coverage = sorted(table_roots, key=lambda t: transition_span(kg, t))
    covered = [t for t in coverage if overlap(span, transition_span(kg, t))]
    # [cons_20261124s4] 칸 이름을 뜻이 바로 읽히는 이름·값으로(고칠 것 P35·P36: '원문 표가 다루지 않는 대조 연도'·'대조 기준'이 답에 옮겨지거나
    # '경과조치가 없다'로 거꾸로 읽힘). 표 밖 연도는 칸 이름이 아니라 다른 항목과 같은 '원문이 정하지 않은 것' 줄로 준다.
    gaps = uncovered(span, [transition_span(kg, t) for t in coverage])
    both = None if applicable else either_year(kg, exception, admission)   # [12-26 F515]
    lookup = {
        '원문 절': '연도별 경과조치',
        '이 학생의 교육과정 적용연도': ({'값': show(span), '정한 방법': _basis(confirmed)} if confirmed
                                else {'값': show(span), '정한 방법': '질문에 명시됨'} if applicable
                                else {'값': either_text(both), '정한 방법': '입학연도와 19쪽 경과조치 — 어느 쪽이든 아래에 걸리는 조항과 값이 같음'} if both
                                else {'값': show(span), '정한 방법': '입학연도와 같다고 가정함(확인되지 않음)'}),
        '대조한 방법': ('입학연도 기준 적용연도의 표를 대조(전과·편입·재입학을 밝히지 않은 학생)' if confirmed
                    else '질문에 명시된 적용연도의 표를 대조' if applicable
                    else '두 연도를 모두 표에 대조(걸리는 조항이 같음)' if both else '교육과정 적용연도 미확인'),
        '이 연도가 드는 19쪽 표': [
            {'구간': show(transition_span(kg, t)), '항목': kg.name(t), '출처': sources(kg.nodes[t])}
            for t in covered
        ],
    }
    if gaps:
        lookup['19쪽 표가 다루는 교육과정 적용연도'] = [show(transition_span(kg, t)) for t in coverage]
        lookup[OPEN_KEY] = ['경과조치: 교육과정 적용연도 %s의 경과조치가 있는지 없는지 — %s (19쪽 표에 이 연도의 행이 없음)'
                            % (show(g) if not isinstance(show(g), list) else '%d~%d' % g, OPEN_VALUE) for g in gaps]
    # A selected row identifies both its period and the measures it describes. For a
    # different requested year keep the original as comparison evidence, and find
    # that year's row for precisely the same measures and graph relation targets.
    other_period = {transition_subject(kg, t) for t in chosen_effects if t not in matched}
    other_period.discard(None)
    if other_period:
        targeted.update(t for t in matched if transition_subject(kg, t) in other_period)
    if targeted:
        found = [t for t in available if t in targeted and t in matched]
        # [cons_20261124s4] 괄호 연도(뜻 원문 미정) 항목은 묶음 구간 안이면 '다른 적용연도'가 아니라 적용 여부가 원문 미정인 조항(고칠 것 P8·P25)
        open_period = [t for t in available if t in targeted and t not in matched
                       and effective_span(kg, t)[1] and overlap(span, effective_span(kg, t)[0])]
        if covered and not found:
            lookup['이 연도 구간 표의 같은 주제 조항'] = '적용 여부를 원문이 정하지 않은 조항만 있음' if open_period else '없음'
            lookup['이 연도의 같은 주제 경과조치 효과'] = OPEN_VALUE
            own_kinds = [r for r in directly_selected if not transition_span(kg, r)]   # [12-25] 앞 턴의 경과조치 조항을 함께 골랐어도(심층상담 규정 + 다른 연도의 해제 조항) 2026 규정은 이 학번의 기준이 아니다
            kinds = {kg.nodes[r]['kind'] for r in own_kinds}   # [12-25 F309] 규정과 그 과목을 함께 고른 턴도('22학번인데 심층상담도 해야 하나요'에 '의무가 없습니다'·'1회 이상'으로 단정)
            if not open_period and kinds & COHORT_KINDS and (kinds <= COHORT_KINDS or kinds <= COHORT_KINDS | {'과목'} and re.search(r'[가-힣]야\s*(?:하|되|돼|됩|할|함|한)|의무|필수|꼭|반드시|요구|횟수|없이|매\s*학기|졸업(?!\s*논문)|(?:요건|대상)(?:인|이)|몇\s*(?:번|회|개|과목)|한\s*번|\d\s*회|안\s*(?:들|해|하|받)', question)):   # '공업수학 권장 시점은?'처럼 의무를 묻지 않은 것은 그대로
                lookup['이 학번 교육과정의 이 주제 요건'] = '이 자료에 없음(%d 교육과정의 기준은 이 학번의 기준이 아님)' % kg.curriculum['연도'] + (' — 이수해야 하는지, 몇 번·몇 학점인지 이 자료로는 알 수 없음' if '과목' in kinds else '')
        lookup['이 연도 구간의 같은 주제 조항'] = [transition_row(kg, t, matched[t]) for t in found]
        if open_period:
            lookup['적용 여부를 원문이 정하지 않은 같은 주제 조항'] = [transition_row(kg, t, None) for t in open_period]
        lookup['같은 주제를 다루는 다른 적용연도의 조항'] = [   # 적용되지 않음 표시는 scope_select(가)가 붙임
            transition_row(kg, t, None) for t in available if t in targeted and t not in matched and t not in open_period
        ]
        # [12-24 P147] 고른 항목이 앞 턴의 다른 조항이어도(2008학번: Capstone 조항을 고른 채 이수학점을 물음) 이 학생의 학점 기준값은 늘 근거에 둔다
        # (질문에 그 기준값의 단위 '학점'이 있을 때만 — 학점과 무관한 물음의 근거는 그대로)
        # [12-25] 질문의 '학점'이 고른 조항 이름의 일부('현장실습 4학점 해제', 'MSC 30학점')면 상관없는 표가 섞인다 — 같은 주제 조항이 없거나, 질문이 그 행의 칸 이름(교양·전공필수·전공선택 등)을 말했을 때만
        def named(t):
            cols = [c for c in kg.nodes[t]['attrs'].get('values') or {}] + ['전공']
            return any(re.search(r'(?<![가-힣])%s(?=$|[^가-힣]|(?:은|는|이|가|을|를|와|과|의|만|도|에|랑|이랑|하고|으로|로)(?![가-힣]))' % re.escape(c), question) for c in cols)
        credit = [transition_row(kg, t, match) for t, match in matches if t not in targeted and kg.nodes[t]['attrs'].get('effect') == '소급 학점값' and '학점' in question and (not found or named(t))]
        if credit: lookup['이 연도 구간의 소급 학점 행'] = credit
    else:
        lookup['이 연도 구간의 소급 학점 행'] = [
            transition_row(kg, t, match) for t, match in matches if kg.nodes[t]['attrs'].get('values')
        ]
        # [12-24 P118·P125] 값 칸이 없는 조항(기 이수 교과목의 교양 인정, 기초·균형교양 의무 면제, 상한 초과분 인정, 학과지정 교과목 해제)도 이 학생의 경과조치다.
        # 표 도입문은 아래 행들의 제목이라 뺀다.
        rest = [transition_row(kg, t, match) for t, match in matches if not kg.nodes[t]['attrs'].get('values') and '도입문' not in str(kg.nodes[t]['attrs'].get('effect'))]
        if rest: lookup['이 연도 구간의 그 밖의 경과조치'] = rest
    cited = [t for t in [*coverage, *available] if t in covered or t in targeted or (not targeted and t in matched)]
    return {
        '항목': '연도별 경과조치',
        '종류': '원문 표 대조',
        '값': lookup,
        '출처': sorted({s for t in cited for s in sources(kg.nodes[t])}),
    }, cited


def names(kg, cids):
    return {'%s(%s)' % (kg.nodes[c]['name'], kg.nodes[c]['attrs']['code']) for c in cids if kg.nodes[c]['kind'] == '과목'}   # 영역(잔여학점을 채울 수 있는 영역 등)은 뺌


def area_courses(kg, nid):
    """영역과 그 하위 영역(구성)에 속하거나 채울 수 있는 과목."""
    out = set(kg.sources(nid, '속함', '채울 수 있음'))
    for c in kg.targets(nid, '구성'): out |= area_courses(kg, c)
    return out


def reach(kg, nid, depth):
    """펼치기 규칙의 연결로 depth 단계 안에 닿는 노드(과목 표 제외)."""
    seen, frontier = set(), {nid}
    for _ in range(depth):
        nxt = set()
        for x in frontier:
            for direction, types, _how in RULES.get(kg.nodes[x]['kind'], []):
                for e in (kg.out[x] if direction == 'out' else kg.inn[x]):
                    if e['type'] in types:
                        o = e['dst_node'] if direction == 'out' else e['src_node']
                        if kg.nodes[o]['kind'] != '과목' and o not in seen: nxt.add(o)
        seen |= nxt; frontier = nxt
    return seen


_SCORE_CELL = re.compile(r'\s*(\d+(?:\.\d+)?)\s*점?\s*(\([^0-9)]*\))?\s*')   # 점수 칸이 숫자 하나뿐인 행만 비교한다('Level 2: 65', '494(New TEPS: 264)' 같은 칸은 프로그램이 읽지 않음)


def english_named(kg, text):
    """[12-25] 고르기가 영어 시험 칸에 시험이 아닌 말('2012년 2월 졸업대상', '학과 교육목표2와 연계성 높음')을 적은 질문에 영어 면제 규정이 딸려 오던 것 —
    표에 있는 시험 이름이 들었거나 '이름 + 점수' 꼴일 때만 그 표를 펼친다."""
    letters = lambda s: re.sub(r'[^A-Z]+', '', str(s).upper())
    rows = (kg.nodes.get(kg.slot_tables.get('english_test')) or {}).get('member_rows') or []
    names = {letters(v) for r in rows for k, v in r['values'].items() if '명칭' in k} - {''}
    return any(n in letters(text) for n in names) or bool(re.fullmatch(r'\s*[^\d\s]+(?:\s+[^\d\s]+)*\s*\d{2,}\s*점?\s*', str(text)))


def english_compare(kg, text):
    """'TOEIC 750'처럼 받은 시험·점수를 원문 기준 행과 비교한다. 틀릴 수 없을 때만 계산한다(pv25, 독립 검토: 'TOEIC Speaking 140'을 TOEIC 700과 비교하던 것 등):
    받은 글이 '표의 시험 이름 하나 + 숫자 하나'이고, 그 이름의 행이 하나뿐이며, 그 행의 점수 칸이 숫자 하나일 때만. 그 밖에는 계산하지 않고 표(근거)만 준다."""
    cond = kg.nodes.get(kg.slot_tables.get('english_test'))
    if not cond: return []
    norm = lambda s: re.sub(r'[\s\-_/().:,]+', '', str(s)).upper()
    num = re.findall(r'\d+(?:\.\d+)?', text)
    key = norm(re.sub(r'\d+(?:\.\d+)?', ' ', text).replace('점', ' '))
    rows = [r for r in cond.get('member_rows') or [] if norm(next((v for k, v in r['values'].items() if '명칭' in k), '')) == key]
    two = _two_scores(cond, norm)   # [12-25] 한 칸에 기준이 둘('494(New TEPS: 264)')이면 받은 점수를 그 이름의 기준과, 이름이 겹치면 둘 다와 비교한다
    if len(num) == 1 and any(key == k for k, _n, _s in two):
        near = [(n, s) for k, n, s in two if k == key or k.endswith(key)]
        a = float(num[0])
        return [{'영어 시험': n, '받은 점수': num[0], '표의 기준 점수': s, '비교': '기준 점수보다 높음' if a > float(s) else '기준 점수와 같음 (표에 이상·초과 표현은 없음)' if a == float(s) else '기준 점수보다 낮음',
                 **({'어느 시험인지': '질문에 적힌 이름으로는 두 기준 가운데 어느 시험인지 정해지지 않음'} if len(near) > 1 else {})} for n, s in near]
    if len(rows) != 1 or len(num) != 1: return _grade_compare(cond, text, norm)
    cell = _SCORE_CELL.fullmatch(str(next((v for k, v in rows[0]['values'].items() if '점수' in k), '')))
    if not cell: return _grade_compare(cond, text, norm)
    a, b = float(num[0]), float(cell.group(1))
    name = str(next((v for k, v in rows[0]['values'].items() if '명칭' in k), ''))
    return [{'영어 시험': name, '받은 점수': num[0], '표의 기준 점수': cell.group(1),
             '비교': '기준 점수보다 높음' if a > b else '기준 점수와 같음 (표에 이상·초과 표현은 없음)' if a == b else '기준 점수보다 낮음'}]


_TWO_CELL = re.compile(r'\s*(\d+(?:\.\d+)?)\s*\(\s*([A-Za-z][A-Za-z \-]*?)\s*:\s*(\d+(?:\.\d+)?)\s*\)\s*')   # '494(New TEPS: 264)' — 앞은 표의 시험 이름, 괄호는 다른 판의 기준


def _two_scores(cond, norm):
    """한 칸에 기준이 둘인 행 → [(견줄 이름, 보일 이름, 기준 점수)…]."""
    out = []
    for r in cond.get('member_rows') or []:
        name = str(next((v for k, v in r['values'].items() if '명칭' in k), '')); m = _TWO_CELL.fullmatch(str(next((v for k, v in r['values'].items() if '점수' in k), '')))
        if m: out += [(norm(name), name, m.group(1)), (norm(m.group(2)), m.group(2), m.group(3))]
    return out


_GRADE_CELL = re.compile(r'\s*([A-Za-z][A-Za-z0-9]*)\s*(\([^)]*\))?\s*')   # 등급 칸('IM1(Intermediate Mid)')의 등급 글자


def _grade_compare(cond, text, norm):
    """[cons_20261202h2 ⑧ E] 등급으로 적힌 칸(OPIc 'IM1(Intermediate Mid)'): 받은 글이 '표의 시험 이름(행 하나뿐) + 등급'이고 그 등급 글자가 칸의 등급과 같을 때만
    '기준 등급과 같음'. 등급끼리의 높고 낮음은 원문에 순서가 없어 계산하지 않는다(다르면 비교 행을 만들지 않고 표만 근거로). HOLDOUT9:L105."""
    t = norm(text)
    hits = []
    for r in cond.get('member_rows') or []:
        name = str(next((v for k, v in r['values'].items() if '명칭' in k), ''))
        if norm(name) and t.startswith(norm(name)): hits.append((len(norm(name)), name, r))
    if not hits: return []
    best = [h for h in hits if h[0] == max(x[0] for x in hits)]
    if len(best) != 1: return []
    size, name, r = best[0]
    cell = _GRADE_CELL.fullmatch(str(next((v for k, v in r['values'].items() if '점수' in k), '')))
    if not cell or not t[size:] or norm(cell.group(1)) != t[size:]: return []
    return [{'영어 시험': name, '받은 성적': str(text).strip(), '표의 기준 등급': cell.group(1),
             '비교': '표의 기준 등급과 같음 (등급끼리의 높고 낮음은 프로그램이 비교하지 않음)'}]


def _num_req(kg, r):
    a = kg.nodes[r]['attrs']
    return kg.nodes[r]['kind'] == '요건' and kg.applies(r) and type(a.get('value')) is int and a.get('unit') == '학점'


def _sum_parts(kg, r):
    """'합계' 연결로 r에 들어가는 요건 전체(여러 단계)."""
    out = set()
    for c in kg.sources(r, '합계'): out |= {c} | _sum_parts(kg, c)
    return out


def credit_compare(kg, credits, roots):
    """사용자가 말한 영역별 학점을 그 영역의 학점 요건(그래프 값)과 비교한다(프로그램 계산, 모델 호출 없음).
    ① 영역마다: 기준 이상 요건과의 부족 학점 ② 상한 요건(credit_cap 역할): 인정 학점·초과 학점
    ③ 둘 이상 말했거나 다른 학점 요건을 함께 골랐으면: 인정 학점 합계와 그 요건들의 차이
       (말한 영역들의 요건이 '합계' 연결로 모두 들어가는 요건, 그리고 직접 고른 학점 요건)"""
    out, given, total, auto = [], [], 0, set()
    cap = kg.by_role('credit_cap')
    for c in credits:
        area, amount = c.get('area'), c.get('amount')
        if area not in kg.nodes or type(amount) is not int: continue
        counted = amount
        reqs = [r for r in kg.targets(area, '요건') if _num_req(kg, r)]
        mins = [r for r in reqs if kg.nodes[r]['attrs'].get('op') == '이상']
        whole = max(mins, key=lambda r: kg.nodes[r]['attrs']['value']) if mins else None
        for r in reqs:
            if r != cap and r != whole: continue
            a = kg.nodes[r]['attrs']
            if r == whole: given.append(r)
            if r == cap:
                counted = min(amount, a['value'])
                out.append({'계산': '교양 인정 학점', '입력 교양 학점': amount, '교양 인정 상한': a['value'], '인정 학점': counted,
                            '상한을 넘는 학점': max(0, amount - a['value'])})
            elif a.get('op') == '이상':
                out.append({'영역': kg.name(area), '입력 학점': amount, '요건': kg.name(r), '기준': a['value'], '부족 학점': max(0, a['value'] - amount)})
        total += counted
        roots += reqs; auto |= set(reqs)
    if not given: return out
    picked = [r for r in roots if r in kg.nodes and _num_req(kg, r) and r not in given and r not in auto]
    covering = [r for r in kg.nodes if _num_req(kg, r) and len(credits) > 1 and set(given) <= _sum_parts(kg, r)]
    for r in dict.fromkeys(covering + picked):
        a = kg.nodes[r]['attrs']
        if a.get('op') != '이상': continue
        out.append({'계산': '말한 학점의 합계와 요건 비교' + (' (교양은 인정 상한까지만 셈)' if total < sum(c.get('amount') or 0 for c in credits) else ''),
                    '인정 학점 합계': total, '요건': kg.name(r), '기준': a['value'], '부족 학점': max(0, a['value'] - total)})
    return out

def named_table_rows(kg, text, evidence):
    """Read table rows matching a named subject; retain the table and page for each cell."""
    from .course_mentions import title_pattern
    by_label = {}
    comparison_tables = evidence.get('selected_tables_for_historical_comparison')
    for nid, node in kg.nodes.items():
        if comparison_tables is not None and nid not in comparison_tables:
            continue
        if not kg.applies(nid):
            continue
        for row in node.get('member_rows', []):
            label = row['values'].get('원문 행 명칭')
            if isinstance(label, str) and len(label) > 1:
                by_label.setdefault(label, []).append((nid, row))
    labels = {m['title'] for m in title_pattern(tuple(sorted(by_label))).finditer(text)} if by_label else set()
    matches = [(nid, row) for label in sorted(labels) for nid, row in by_label[label]]
    if not 0 < len(matches) <= 6:
        return
    for nid, row in matches:
        data = {'종류': '표의 행', '항목': kg.name(nid), '행': [row['values']], '출처': [f"PDF {row['page']}쪽"]}
        if len(json.dumps(data, ensure_ascii=False)) > 2000:
            continue
        if comparison_tables is None:
            evidence['items'].append(data)
        else:
            year = kg.curriculum['연도']
            group = f'{year} 교육과정 선택 항목 (대조용)'
            evidence['groups'].setdefault(group, []).append(data)
        if nid not in evidence['node_ids']:
            evidence['node_ids'].append(nid)
