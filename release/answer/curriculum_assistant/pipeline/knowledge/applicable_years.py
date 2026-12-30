"""펼친 근거 가운데 학생에게 적용되지 않는 연도의 것을 값으로 표시한다. evidence_expander가 만든 근거를 stages/gather.py가 작성 입력으로 넘기기 전에 제자리에서 고친다.

  mark_periods               학생의 교육과정 적용연도와 겹치지 않는 19쪽 경과조치 조항에 '적용되지 않음'을, 괄호 연도의 뜻이 열린 조항에는 그 결과를 붙인다
  mark_prior_reference       이전 학번으로 확정한 학생에게 대조용으로 보이는 2026 항목의 '적용 상태'를 바꾼다
  mark_other_year_reference  확정 없이 이전 연도 교육과정을 물은 질문에서, 대조용 2026 항목이 그 연도의 값이 아님을 적는다
돌려주는 것은 바꾼 곳의 기록이고 모델에 보내지 않는다.

19쪽 조항에는 연도가 둘 있다: 그 조항이 든 묶음의 구간(원문이 정한 적용 구간)과, 조항에 따로 적힌 괄호 안 연도(현장실습·한국사의이해 — 뜻은 원문이 정하지 않음).
괄호 안 연도의 학생은 뜻을 어느 쪽으로 읽어도 그 해제를 받고, 묶음 안이지만 괄호 밖인 학생은 원문으로 정해지지 않는다."""

OPEN_KEY = '원문이 정하지 않은 것'
APPLY_KEY = '대조한 교육과정 적용연도에 적용'
PAREN_KEY = '이 조항에 적힌 괄호 연도(뜻은 원문이 정하지 않음)'
SPAN_KEY = '원문 교육과정 적용연도(이 조항이 든 묶음)'
OPEN_VALUE = '원문이 정하지 않음'


def _bounds(v):
    """연도 값 → (시작, 끝). 연도 구간이 아니면 None."""
    if type(v) is int:
        return (v, v)
    if isinstance(v, (list, tuple)) and len(v) == 2 and all(type(x) is int for x in v) and v[0] <= v[1]:
        return (v[0], v[1])
    return None


def _show(s):
    """모델에 보일 꼴: 한 해면 그 수, 아니면 [시작, 끝]."""
    return s[0] if s[0] == s[1] else [s[0], s[1]]


def _meets(a, b):
    """두 구간이 겹치는가."""
    return a[0] <= b[1] and b[0] <= a[1]


def period_index(kg):
    """경과조치 조항 이름 → (id, 원문이 정한 적용 구간, 뜻이 열린 괄호 연도 또는 None)."""
    from .evidence_expander import effective_span

    out = {}
    for n in kg.nodes.values():
        if n['kind'] == '경과조치 항목' and 'year_from' in n['attrs']:
            span, paren = effective_span(kg, n['id'])
            out[n['name']] = (n['id'], span, paren)
    return out


def prior_rule(kg):
    """'2026 기준은 이전 학번에 적용되지 않음' 규정에서 조건이 이전 학번뿐인 주장의 (값, 근거 종류들). 없으면 None."""
    rule, prior = kg.by_role('prior_not_applicable'), kg.by_role('prior_students')
    for c in kg.claims.get(rule, []) if rule else []:
        if c.get('해결') == '정함' and c.get('조건') == [prior]:
            kinds = sorted({s[0] + (' 확인' if s[0] == '학사담당자' else '') for s in c.get('근거') or []})
            return c['값'], kinds
    return None


def mark_periods(kg, sel, *parts):
    """parts(근거의 dict·list) 안 어디에 있든 19쪽 조항에 학생의 적용연도로 본 결과를 붙인다. 예: '2020학번인데 한국사 들어야 해?'"""
    log = []
    span = _bounds((sel.get('slots') or {}).get('curriculum_year'))
    index = period_index(kg)
    how = '입학연도로 확정한' if sel.get('confirmed') else '질문에 명시된'

    def mark(x, path):
        """항목 하나. 조회 결과의 '근거에 있음' 표시는 근거 쪽 항목이 이미 표시를 받으므로 건너뛴다."""
        hit = index.get(x.get('항목')) if isinstance(x.get('항목'), str) else None
        if not hit or x.get('근거에 있음'):
            return
        nid, own, paren = hit
        if paren and _name_year_columns(x, own, paren):
            log.append({'규칙': '가3', '항목': nid, '자리': path})
        if not span:
            return
        if not _meets(span, own):
            rule, removed = '가', _not_applied(x, span, own, how)
        elif paren and paren[0] <= span[0] and span[1] <= paren[1]:
            rule, removed = '가4', _within_paren(x, span, own, paren, how, kg.nodes[nid]['attrs'].get('effect'))
        elif paren and not _meets(span, paren):
            rule, removed = '가2', _outside_paren(x, span, own, paren, how)
        else:
            return
        log.append({'규칙': rule, '항목': nid, '자리': path, '뺀 칸': removed})

    def walk(x, path):
        if isinstance(x, dict):
            mark(x, path)
            for k, v in x.items():
                if k != APPLY_KEY:
                    walk(v, path + '/' + k)
        elif isinstance(x, list):
            for i, v in enumerate(x):
                walk(v, '%s[%d]' % (path, i))

    for i, p in enumerate(parts):
        walk(p, str(i))
    return log


def _name_year_columns(x, own, paren):
    """'값'에 괄호 연도가 '교육과정 적용연도 시작·끝'으로 들어 있으면, 괄호 연도와 묶음 구간을 다른 이름의 칸으로 바로잡는다. 고쳤는지."""
    values = x.get('값') if isinstance(x.get('값'), dict) else None
    if not values:
        return False
    keys = [k for k in ('교육과정 적용연도 시작', '교육과정 적용연도 끝') if k in values]
    if not keys or [values[k] for k in keys] != list(paren)[: len(keys)]:
        return False
    for k in keys:
        values.pop(k)
    values[PAREN_KEY] = _show(paren)
    values.setdefault(SPAN_KEY, _show(own))
    return True


def _drop(x, keys):
    """x에서 있는 칸만 빼고, 뺀 칸 이름들."""
    removed = [k for k in keys if k in x]
    for k in removed:
        x.pop(k)
    return removed


def _abbreviations(x):
    """'원문이 정하지 않은 것' 가운데 약어 풀이가 없다는 말. 적용연도와 상관없어서 남긴다(지우면 작성 모델이 뜻을 지어낸다)."""
    return [v for v in x.get(OPEN_KEY) or [] if str(v).startswith('약어 풀이')]


def _not_applied(x, span, own, how):
    """조항의 구간이 학생의 적용연도와 겹치지 않는다. 뺀 칸 이름들을 돌려준다."""
    words = _abbreviations(x)
    removed = _drop(x, (OPEN_KEY, '대조한 연도에 대한 근거 권한', '요청한 교육과정과 겹치는 적용연도'))
    if words:
        x[OPEN_KEY] = words
    x[APPLY_KEY] = {
        '결과': '적용되지 않음',
        '대조한 적용연도': _show(span),
        '적용연도를 정한 방법': how,
        '이 조항의 원문 교육과정 적용연도': _show(own),
    }
    return removed


def _within_paren(x, span, own, paren, how, effect):
    """학생의 적용연도가 괄호 연도 안이라 해제가 적용된다: 뜻이 열려 있다는 말을 빼고 결과를 값으로. 뺀 칸 이름들을 돌려준다."""
    words = _abbreviations(x)
    removed = _drop(x, (OPEN_KEY, PAREN_KEY, '대조한 연도에 대한 근거 권한'))
    if words:
        x[OPEN_KEY] = words
    values = x.get('값') if isinstance(x.get('값'), dict) else None
    if values and PAREN_KEY in values:
        values['이 조항에 적힌 연도'] = values.pop(PAREN_KEY)
    x[APPLY_KEY] = {
        '결과': effect or '적용됨',
        '대조한 적용연도': _show(span),
        '적용연도를 정한 방법': how,
        '이 조항에 적힌 연도': _show(paren),
        SPAN_KEY: _show(own),
    }
    return removed


def _outside_paren(x, span, own, paren, how):
    """학생의 적용연도가 묶음 안이지만 괄호 연도 밖이라 원문으로 정해지지 않는다. 뺀 칸 이름들을 돌려준다."""
    removed = _drop(x, ('대조한 연도에 대한 근거 권한', '요청한 교육과정과 겹치는 적용연도'))
    x[APPLY_KEY] = {
        '결과': '원문이 정하지 않음',
        '대조한 적용연도': _show(span),
        '적용연도를 정한 방법': how,
        SPAN_KEY: _show(own),
        PAREN_KEY: _show(paren),
        '대조한 적용연도가 괄호 연도 안에 드는가': '들지 않음',
    }
    return removed


def _years_text(s):
    """연도 값 → '2024' 또는 '2008~2011'."""
    if not isinstance(s, (list, tuple)):
        return str(s)
    return '%s~%s' % (s[0], s[1]) if s[0] != s[1] else str(s[0])


def mark_other_year_reference(kg, sel, items, groups):
    """확정 없이 이전 연도 교육과정을 물었고 19쪽 표를 대조한 근거가 첫 항목인 턴에서, 대조용 항목의 '적용 상태'를 '자료 연도의 값이고 물은 연도의 값은 자료에 없음'으로. 예: '2024 교육과정 필수교양은?'"""
    if sel.get('confirmed'):
        return []
    span = _bounds((sel.get('slots') or {}).get('curriculum_year'))
    source_year = kg.curriculum['연도']
    if not span or span[1] >= source_year:
        return []
    if any(_meets(span, (c['연도'], c['연도'])) for c in kg.curricula.values() if type(c.get('연도')) is int):
        return []
    table = items[0] if items and isinstance(items[0], dict) and items[0].get('종류') == '원문 표 대조' else None
    if not table:
        return []
    status = '%d 교육과정의 값 — 질문의 %s 교육과정에 대한 같은 항목의 값은 이 자료에 없음(%s)' % (
        source_year,
        _years_text(_show(span)),
        _table_authority(table.get('값') or {}),
    )
    log = []
    for label, its in (groups or {}).items():
        if '대조용' not in label:
            continue
        for it in its:
            if '적용 상태' not in it:
                continue
            it['적용 상태'] = status
            log.append({'규칙': '나2', '항목': it.get('항목'), '자리': 'groups/' + label})
    return log


def _table_authority(looked):
    """19쪽 표의 어느 구간 조항이 그 연도의 근거인지. looked: 표 대조 항목의 값."""
    covered = looked.get('이 연도가 드는 19쪽 표') or []
    pages = sorted({s.replace('PDF ', '') for row in covered for s in row.get('출처') or []})
    where = '%s %s 표' % ('·'.join(pages), looked.get('원문 절', '')) if pages else looked.get('원문 절', '')
    spans = [row['구간'] for row in covered]
    if not spans:
        return '%s에도 이 연도의 행이 없음' % where
    return '%s의 %s 구간 조항만 그 연도의 근거' % (where, '·'.join(_years_text(s) for s in spans))


def mark_prior_reference(kg, sel, groups):
    """이전 학번으로 확정한 학생에게 대조용으로 보이는 2026 항목의 '적용 상태'를 '이 학생에게 적용되지 않음'으로 바꾸고 '원문이 정하지 않은 것'을 뺀다.
    그 연도의 경과조치가 항목을 대신하면 무엇이 대신하는지 적는다('적용 안 됨'만 적으면 작성 모델이 두 규정이 부딪친다고 답한다)."""
    conf = next(iter(sel.get('confirmed') or []), None)
    prior = kg.by_role('prior_students')
    rule = prior_rule(kg)
    if not (conf and rule and prior and str(conf.get('규칙', '')).startswith(kg.name(prior))):
        return []
    if (sel.get('slots') or {}).get('student_type') not in (None, prior):
        return []
    log = []
    for label, its in (groups or {}).items():
        if '대조용' not in label:
            continue
        replaced = _replaced(kg, sel)
        for it in its:
            had = OPEN_KEY in it
            it.pop(OPEN_KEY, None)
            it['적용 상태'] = '이 학생에게 적용되지 않음 — %s (%s)' % (rule[0], ', '.join(rule[1]))
            by = replaced.get(it.get('항목'))
            if by:
                it['적용 상태'] = "이 학생에게 적용되지 않음 — 경과조치 '%s'이 이 항목을 대신함" % "'·'".join(by)
            log.append(
                {'규칙': '나', '항목': it.get('항목'), '자리': 'groups/' + label, '뺀 칸': [OPEN_KEY] if had else []}
            )
    return log


def _replaced(kg, sel):
    """학생의 적용연도에 드는 19쪽 조항이 '대신함'으로 이어진 2026 항목 → {항목 이름: [조항 이름…]}."""
    span = _bounds((sel.get('slots') or {}).get('curriculum_year'))
    out = {}
    if not span:
        return out
    for nid, own, _paren in period_index(kg).values():
        if not _meets(span, own):
            continue
        for t in kg.targets(nid, '경과조치가 대신함'):
            out.setdefault(kg.name(t), []).append(kg.name(nid))
    return out
