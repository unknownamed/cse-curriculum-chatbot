"""[cons_20261124s4] S4 근거 선별 — 적용연도 밖 근거를 값으로 표시한다(2026-11-24, 설계 consolidation_20261124/28_S3S4_설계.md 1절).

펼치기 결과(expand.expand의 반환, expand.query_view의 조회 결과 꼴)를 작성 입력이 되기 전에 고친다. 문장은 코드에 적지 않고 그래프 값으로만 적는다.
  가  교육과정 적용연도가 정해진 학생(확정 단계가 정했거나 질문에 명시 — slots.curriculum_year)에게, 원문이 정한 적용 구간이 그 연도와 겹치지 않는
      19쪽 경과조치 항목은 근거 어디에 있든 '대조한 교육과정 적용연도에 적용' 값(적용되지 않음·두 구간)을 붙이고, 그 구간 학생에 대한
      '원문이 정하지 않은 것'(예: "해제 뒤 이 학번에 남는 요건")과 '대조한 연도에 대한 근거 권한'·'요청한 교육과정과 겹치는 적용연도'를 뺀다.
      고칠 것 P5(existing396_6162, dev2_30237, op2022_50a48165_01).
  가2 항목 연도의 '뜻'에 '원문이 정하지 않음' 주장이 걸린 항목(19쪽 괄호 연도 — 현장실습·한국사의이해)은 원문이 정한 적용 구간을 그 항목이 든 묶음
      구간(attrs.clause_range)으로 본다(expand.effective_span). 묶음 안·괄호 연도 밖이면 '결과': '원문이 정하지 않음'과 두 구간을 붙이고 미정 주장은 남긴다.
      고칠 것 P8·P25.
  가3 항목 꼴(expand.item)의 '값'에 괄호 연도가 '교육과정 적용연도 시작·끝'으로 들어간 칸의 이름을 바로잡는다(표 대조 행은 expand.transition_row가 직접 함).
  나  확정 단계가 이전 학번으로 정한 학생에게 가는 자료 연도 대조용 묶음(groups의 '…(대조용)')의 항목은 '적용 상태'를 그래프 주장(역할 prior_not_applicable
      규정의, 조건이 이전 학번뿐인 정함 주장)의 값·근거 종류로 바꾸고 '원문이 정하지 않은 것'을 뺀다. 고칠 것 P26.
  나2 [m7 M6-1] 확정 없이 질문이 자료 연도보다 앞선 교육과정 적용연도를 밝혔고(slots.curriculum_year), 그래프 교육과정 등록부에 그 연도가 없고,
      19쪽 표 대조가 근거에 있는 턴 — 대조용 항목의 '적용 상태'를 '자료 연도의 값이며 질문 연도의 같은 항목 값은 이 자료에 없음(표 대조 조항만 그 연도의 근거)'으로.
      값은 등록부(연도)·표 대조 항목(원문 절·구간·출처)에서 읽는다. integrated_10018·tester18_10018('2024 교육과정 필수교양').
  [m7 M6-4] 가2·가3의 칸 이름: 괄호 안(원문에 적힌 학년도) = 이 해제가 확실한 구간(괄호를 해제 대상 적용년도로 읽든 요건이 있던 연도로 읽든 해제),
      묶음 구간 = 겹침 판단 구간, 묶음 안·괄호 밖 = 원문이 정하지 않음. s4 이름은 이 둘을 뒤바꿔 보였다(dev2_30017). 가2의 판정은 그대로.
반환: 바꾼 곳 기록(sel['scope_select']에 남김 — 작성 입력에는 넣지 않음).
"""
from . import m7_fixes

OPEN_KEY = '원문이 정하지 않은 것'
APPLY_KEY = '대조한 교육과정 적용연도에 적용'
PAREN_KEY = '이 조항에 적힌 괄호 연도(뜻은 원문이 정하지 않음)'
SPAN_KEY = '원문 교육과정 적용연도(이 조항이 든 묶음)'
PAREN_KEY_M7 = '이 해제가 확실한 교육과정 적용연도(괄호 연도)'
SPAN_KEY_M7 = '경과조치 묶음 구간'
OUTSIDE_KEY_M7 = '묶음 구간 가운데 괄호 밖 연도'
OPEN_VALUE = '원문이 정하지 않음'


def _keys():
    """(괄호 연도 칸, 묶음 구간 칸, 괄호 밖 칸 또는 None) — M6-4 스위치에 따라."""
    return (PAREN_KEY_M7, SPAN_KEY_M7, OUTSIDE_KEY_M7) if m7_fixes.on('M6-4') else (PAREN_KEY, SPAN_KEY, None)


def _bounds(v):
    if type(v) is int: return (v, v)
    if isinstance(v, (list, tuple)) and len(v) == 2 and all(type(x) is int for x in v) and v[0] <= v[1]: return (v[0], v[1])
    return None


def _show(s):
    return s[0] if s[0] == s[1] else [s[0], s[1]]


def _meets(a, b):
    return a[0] <= b[1] and b[0] <= a[1]


def period_index(kg):
    """경과조치 항목 이름 → (ID, 원문이 정한 적용 구간, 뜻이 원문 미정인 항목 연도 또는 None) — expand.effective_span과 같은 규칙."""
    from .expand import effective_span
    out = {}
    for n in kg.nodes.values():
        if n['kind'] == '경과조치 항목' and 'year_from' in n['attrs']:
            det, paren = effective_span(kg, n['id'])
            out[n['name']] = (n['id'], det, paren)
    return out


def prior_rule(kg):
    """역할 prior_not_applicable 규정에 달린, 조건이 이전 학번 학생 유형뿐인 정함 주장의 (값, 근거 종류)."""
    rule, prior = kg.by_role('prior_not_applicable'), kg.by_role('prior_students')
    for c in kg.claims.get(rule, []) if rule else []:
        if c.get('해결') == '정함' and c.get('조건') == [prior]:
            kinds = sorted({s[0] + (' 확인' if s[0] == '학사담당자' else '') for s in c.get('근거') or []})
            return c['값'], kinds
    return None


def mark_periods(kg, sel, *parts):
    """가·가2·가3 — parts(dict·list)를 제자리에서 고친다."""
    log = []
    span = _bounds((sel.get('slots') or {}).get('curriculum_year'))
    idx = period_index(kg)
    how = '입학연도로 확정한' if sel.get('confirmed') else '질문에 명시된'

    paren_key, span_key, outside_key = _keys()

    def fix(x, path):
        hit = idx.get(x.get('항목')) if isinstance(x.get('항목'), str) else None
        if not hit or x.get('근거에 있음'): return   # [m7 M6-6] 조회 블록의 '근거에 있음' 표시는 근거 쪽 항목이 이미 표시를 받음
        nid, det, paren = hit
        vals = x.get('값') if isinstance(x.get('값'), dict) else None
        if paren and vals:   # 가3: 항목 꼴의 괄호 연도 칸
            keys = [k for k in ('교육과정 적용연도 시작', '교육과정 적용연도 끝') if k in vals]
            if keys and [vals[k] for k in keys] == list(paren)[:len(keys)]:
                for k in keys: vals.pop(k)
                vals[paren_key] = _show(paren); vals.setdefault(span_key, _show(det))
                if outside_key: vals[outside_key] = OPEN_VALUE
                log.append({'규칙': '가3', '항목': nid, '자리': path})
        if not span: return
        if not _meets(span, det):
            removed = [k for k in (OPEN_KEY, '대조한 연도에 대한 근거 권한', '요청한 교육과정과 겹치는 적용연도') if k in x]
            words = [v for v in x.get(OPEN_KEY) or [] if str(v).startswith('약어 풀이')]   # [12-24 일반질문-5] 원문이 약어를 풀이하지 않았다는 것은 적용연도와 상관없음(지우면 작성이 뜻을 지어냄)
            for k in removed: x.pop(k)
            if words: x[OPEN_KEY] = words
            x[APPLY_KEY] = {'결과': '적용되지 않음', '대조한 적용연도': _show(span), '적용연도를 정한 방법': how,
                            '이 조항의 원문 교육과정 적용연도': _show(det)}
            log.append({'규칙': '가', '항목': nid, '자리': path, '뺀 칸': removed})
        elif paren and paren[0] <= span[0] and span[1] <= paren[1]:
            # [12-25 P87·P169·P224] 물은 연도가 괄호 연도 안: 괄호를 해제 대상 연도로 읽든 요건이 있던 연도로 읽든 이 해제가 적용된다(05_판정규칙 R2) — 뜻이 열려 있다는 말을 빼고 결과를 값으로
            words = [v for v in x.get(OPEN_KEY) or [] if str(v).startswith('약어 풀이')]
            removed = [k for k in (OPEN_KEY, paren_key, '대조한 연도에 대한 근거 권한') if k in x]
            for k in removed: x.pop(k)
            if words: x[OPEN_KEY] = words
            if vals and paren_key in vals: vals['이 조항에 적힌 연도'] = vals.pop(paren_key)
            x[APPLY_KEY] = {'결과': kg.nodes[nid]['attrs'].get('effect') or '적용됨', '대조한 적용연도': _show(span), '적용연도를 정한 방법': how,
                            '이 조항에 적힌 연도': _show(paren), span_key: _show(det)}
            log.append({'규칙': '가4', '항목': nid, '자리': path, '뺀 칸': removed})
        elif paren and not _meets(span, paren):
            removed = [k for k in ('대조한 연도에 대한 근거 권한', '요청한 교육과정과 겹치는 적용연도') if k in x]
            for k in removed: x.pop(k)
            x[APPLY_KEY] = {'결과': '원문이 정하지 않음', '대조한 적용연도': _show(span), '적용연도를 정한 방법': how,
                            span_key: _show(det), paren_key: _show(paren), '대조한 적용연도가 괄호 연도 안에 드는가': '들지 않음'}   # [12-25] '그 문구에 들어가?'의 답
            log.append({'규칙': '가2', '항목': nid, '자리': path, '뺀 칸': removed})

    def walk(x, path):
        if isinstance(x, dict):
            fix(x, path)
            for k, v in x.items():
                if k != APPLY_KEY: walk(v, path + '/' + k)
        elif isinstance(x, list):
            for i, v in enumerate(x): walk(v, '%s[%d]' % (path, i))
    for i, p in enumerate(parts): walk(p, str(i))
    return log


def mark_other_year_reference(kg, sel, items, groups):
    """나2 [m7 M6-1] — groups를 제자리에서 고친다. 표 대조 항목(expand.historical_evidence, 종류 '원문 표 대조')이 근거 첫 항목일 때만."""
    if not m7_fixes.on('M6-1') or sel.get('confirmed'): return []
    span = _bounds((sel.get('slots') or {}).get('curriculum_year'))
    source_year = kg.curriculum['연도']
    if not span or span[1] >= source_year: return []
    if any(_meets(span, (c['연도'], c['연도'])) for c in kg.curricula.values() if type(c.get('연도')) is int): return []
    table = items[0] if items and isinstance(items[0], dict) and items[0].get('종류') == '원문 표 대조' else None
    if not table: return []
    look = table.get('값') or {}
    covered = look.get('이 연도가 드는 19쪽 표') or []
    pages = sorted({s.replace('PDF ', '') for row in covered for s in row.get('출처') or []})
    where = '%s %s 표' % ('·'.join(pages), look.get('원문 절', '')) if pages else look.get('원문 절', '')
    spans = [row['구간'] for row in covered]
    show = lambda s: str(s) if not isinstance(s, (list, tuple)) else '%s~%s' % (s[0], s[1]) if s[0] != s[1] else str(s[0])
    basis = ('%s의 %s 구간 조항만 그 연도의 근거' % (where, '·'.join(show(s) for s in spans))) if spans else '%s에도 이 연도의 행이 없음' % where
    status = '%d 교육과정의 값 — 질문의 %s 교육과정에 대한 같은 항목의 값은 이 자료에 없음(%s)' % (source_year, show(_show(span)), basis)
    log = []
    for label, its in (groups or {}).items():
        if '대조용' not in label: continue
        for it in its:
            if '적용 상태' not in it: continue
            it['적용 상태'] = status
            log.append({'규칙': '나2', '항목': it.get('항목'), '자리': 'groups/' + label})
    if log: m7_fixes.mark(sel, 'M6-1')
    return log


def mark_prior_reference(kg, sel, groups):
    """나 — groups를 제자리에서 고친다."""
    conf = next(iter(sel.get('confirmed') or []), None)
    prior = kg.by_role('prior_students')
    rule = prior_rule(kg)
    if not (conf and rule and prior and str(conf.get('규칙', '')).startswith(kg.name(prior))): return []
    if (sel.get('slots') or {}).get('student_type') not in (None, prior): return []
    log = []
    for label, its in (groups or {}).items():
        if '대조용' not in label: continue
        for it in its:
            had = OPEN_KEY in it
            it.pop(OPEN_KEY, None)
            it['적용 상태'] = '이 학생에게 적용되지 않음 — %s (%s)' % (rule[0], ', '.join(rule[1]))
            swap = _replaced(kg, sel).get(it.get('항목'))   # [12-25] 이 연도의 경과조치가 그 항목을 대신하면 무엇이 대신하는지 — '적용 안 됨'만 적으면 작성이 두 규정이 부딪친다고 답함(HOLDOUT17:D02:6)
            if swap: it['적용 상태'] = "이 학생에게 적용되지 않음 — 경과조치 '%s'이 이 항목을 대신함" % "'·'".join(swap)
            log.append({'규칙': '나', '항목': it.get('항목'), '자리': 'groups/' + label, '뺀 칸': [OPEN_KEY] if had else []})
    return log


def _replaced(kg, sel):
    """확정한 적용연도에 드는 19쪽 조항이 '대신함'으로 이어진 2026 항목 → {항목 이름: [조항 이름…]}."""
    span = _bounds((sel.get('slots') or {}).get('curriculum_year')); out = {}
    if not span: return out
    for nid, det, _paren in period_index(kg).values():
        if not _meets(span, det): continue
        for t in kg.targets(nid, '경과조치가 대신함'): out.setdefault(kg.name(t), []).append(kg.name(nid))
    return out
