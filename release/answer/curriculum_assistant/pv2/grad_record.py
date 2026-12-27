"""[12-22 P262 w — 사용자 "고치기 진행"·"원인 먼저 고치기", 설계 구조설계_본인질문_20261222.md 9절] 모델 없음.
  row_ids(kg)       엔진 요건 행 이름 → 그 행을 만든 그래프 항목 ID들(grad_judge.judge가 기준을 읽는 자리와 같은 관계를 따라감, 손으로 적은 ID 없음)
  compositions(kg)  엔진 요건 행 이름 → 원문이 나눠 적은 기준값의 구성('합계' 관계, '학점 구성' 주장) + 원문 위치
  record(...)       답 아래 '내 기록' 표시 값. 고르기가 이은 과목(학수번호)·항목(ID)의 성적표·엔진 값만, 질문 글은 보지 않는다. 모델 요청·답 글에 넣지 않는다."""
from . import grad_judge as G
from . import grad_compute as C

MAX_COURSES, MAX_ROWS = 5, 6
_IDS, _PARTS = {}, {}


def _key(kg):
    return getattr(kg, 'sha256', id(kg))


def row_ids(kg):
    if _key(kg) in _IDS: return _IDS[_key(kg)]
    R, N, out = G.Rules(kg), kg.nodes, {}
    def put(name, *ids):
        out.setdefault(name, [])
        out[name] += [i for i in ids if i and i not in out[name]]
    GE, BASIC, BAL, MAJOR, REQ = R.a('교양'), R.a('기초교양'), R.a('균형교양'), R.a('전공'), R.a('전공필수')
    put('졸업학점', kg.targets(kg.by_role('program'), '요건')[0])
    put('교양 학점', R.credit_req(GE), GE)
    put('교양 인정 상한', kg.by_role('credit_cap'))
    put('기초교양 학점', R.credit_req(BASIC), BASIC)
    for aid in kg.targets(BASIC, '구성'):
        sets = kg.targets(aid, '필수 이수')
        if sets: put(N[aid]['name'], aid, R.credit_req(aid), sets[0])
    put('균형교양 학점', R.credit_req(BAL), BAL)
    put('균형교양 영역', next(r for r in kg.targets(BAL, '요건') if N[r]['attrs'].get('op') == '영역별 이상'))
    rem, grem = R.a('교양 잔여학점(선택)'), R.a('졸업 잔여학점')
    put('교양 잔여학점', R.credit_req(rem), rem)
    put('전공 학점', R.credit_req(MAJOR), MAJOR)
    put('전공필수 학점', R.credit_req(REQ), REQ)
    put('전공필수 과목', kg.targets(REQ, '필수 이수')[0])
    el, ad = R.a('최소전공 전공선택'), R.a('심화전공 전공선택')
    put('전공선택 학점', R.sum_req(MAJOR, [R.credit_req(el), R.credit_req(ad)]), el, ad, R.credit_req(el), R.credit_req(ad))
    put('졸업 잔여학점', R.credit_req(grem), grem, *kg.sources(grem, '채울 수 있음'))   # [12-25 P309] 자유선택을 물은 것도 이 줄(담당자 답 66줄: 졸업 잔여학점은 자유선택 교과목)
    _IDS[_key(kg)] = out
    return out


def _title(node):
    """항목 이름에서 기준값 글자('45학점')와 괄호 풀이를 뺀 이름."""
    v = str(node['attrs'].get('value'))
    return ' '.join(node['name'].split('(')[0].replace(v + '학점', '').replace('최소이수학점', '').split())


def compositions(kg):
    if _key(kg) in _PARTS: return _PARTS[_key(kg)]
    R, N, out = G.Rules(kg), kg.nodes, {}
    def parts(rid, seen=()):
        ids = [e['src_node'] for e in kg.inn[rid] if e['type'] == '합계' and e['src_node'] not in seen]
        if not ids:   # 관계가 아니라 주장으로 적힌 구성(기초교양 9 = 1·3·3·2)
            ids = [x for c in kg.claims.get(rid) or [] if c.get('관계') == '학점 구성' and c.get('대상') == [rid] and isinstance(c.get('값'), list) for x in c['값'] if x in N]
        if not ids or sum(R.value(i) or 0 for i in ids) != R.value(rid): return []   # 합이 기준값과 맞을 때만
        rows = []
        for i in ids:
            row = {'이름': _title(N[i]), '학점': R.value(i), '원문 위치': R.cites(i)}
            sub = parts(i, seen + (rid,))
            if sub: row['구성'] = sub
            rows.append(row)
        return rows
    for name, ids in row_ids(kg).items():
        got = parts(ids[0]) if ids else []
        if got: out[name] = got
    _PARTS[_key(kg)] = out
    return out


def _term(c):
    return '-'.join(str(x) for x in (c.get('년도'), c.get('학기')) if x not in (None, '')) or None


def _line(c):
    return {'과목명': c.get('과목명'), '학기': _term(c), '학점': c.get('학점'), '성적': c.get('성적') or '없음'}


def _find(kg, node, courses):
    """그래프 과목 하나 ↔ 성적표 행: 과목명이 같은 행, 없으면 학수번호가 같은 행(행의 과목명이 자료의 다른 과목 이름이면 아님 — 원문 표기 충돌 GEA8617, 성적표 번호 오류)."""
    name, code = C._n(node.get('name')), (node.get('attrs') or {}).get('code')
    hit = [c for c in courses if C._n(c.get('과목명')) == name]
    if hit: return hit
    others = {C._n(x.get('name')) for x in kg.courses.values() if C._n(x.get('name')) != name}
    return [c for c in courses if code and c.get('학수번호') == code and C._n(c.get('과목명')) not in others]


def _show(kg, sel, state):
    year, own = (sel.get('slots') or {}).get('admission_year'), state['transcript'].get('admission_year')
    return sel.get('질문 대상') != '다른 사람' and not (isinstance(year, int) and isinstance(own, int) and year != own)


def record(kg, sel, grad, state, route):
    """→ {'과목': [...]} 또는 {'요건': [...]} 또는 None(이어진 것이 없음·다른 사람·범위 밖·너무 많음)."""
    if not grad or route in ('GUARD', 'SERVICE', 'OUT_OF_SCOPE') or not _show(kg, sel, state): return None
    result, courses = grad
    linked = [kg.courses[x] for x in dict.fromkeys(sel.get('courses') or []) if x in kg.courses]
    if linked and len(linked) <= MAX_COURSES:
        rows = []
        for node in linked:
            hit = _find(kg, node, courses)
            rows += [_line(c) for c in hit] or [{'과목명': node.get('name'), '결과': '이수 내역에 없음'}]
        return {'과목': rows}
    judged = result.get('결론') != '판정하지 않음'
    R, ids = G.Rules(kg), row_ids(kg)
    picked = [x for x in sel.get('nodes') or []]
    engine = {r['요건']: r for r in result.get('요건별') or []}
    rows = []
    for name, own in ids.items():
        if not set(own) & set(picked) or (judged and name not in engine): continue
        took = C._picked(courses, name)
        if judged:
            r = engine[name]
            row = {'요건': name, '기준': r.get('기준'), '내 값': r.get('학생'), '결과': r.get('결과')}
            for k in ('부족', '빠진 과목', '빠진 영역', *(('설명',) if r.get('결과') == '부족' else ())):   # [12-24 성적표계산-1] 부족 숫자 옆에 셈의 뜻
                if r.get(k): row[k] = r[k]
        else:
            row = {'요건': name, '내 값': '%s학점' % C._credits(took)}
        row['들은 과목'] = [_line(c) for c in took]
        if not judged and any(row['들은 과목'] == x['들은 과목'] for x in rows): continue   # 기준이 없으면 같은 과목들의 행은 한 번만
        rows.append(row)
    for p in kg.targets(R.a('균형교양'), '구성'):   # 균형교양의 영역 하나: 그 영역에서 들은 과목(엔진과 같은 영역 잇기)
        if p not in picked: continue
        took = []
        for c in C._picked(courses, '균형교양 학점'):
            a = R.course_area.get(c.get('학수번호'))
            if a not in kg.targets(R.a('균형교양'), '구성'): a = R.area.get(G._n(G._sub(c.get('이수구분')) or ''))
            if a == p: took.append(c)
        row = {'요건': kg.nodes[p]['name'], '내 값': '%d과목 %s학점' % (len(took), C._credits(took)), '들은 과목': [_line(c) for c in took]}
        if judged: row.update({'기준': '1과목 이상', '결과': '충족' if took else '부족'})
        rows.append(row)
    return {'요건': rows} if rows and len(rows) <= MAX_ROWS else None
