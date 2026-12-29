"""교육과정이 아닌 문서(등록부 '일반 문서')로 답할 때의 지시문과 고르기 형식. 기본 지시문에서 학생·졸업·학번에 관한 줄만 바꾸거나 뺀다(12-28).
기본 교육과정과 다른 학과의 교육과정은 이 파일을 쓰지 않는다."""
import json, math, re


def _swap(s, pairs):
    for a, b in pairs:
        assert s.count(a) == 1, a[:60]
        s = s.replace(a, b)
    return s


def selection(s):
    s = _swap(s, [
        ('너는 [[이름]] 학생의 학사 질문을 읽고', '너는 "[[이름]]" 문서에 대한 질문을 읽고'),
        ('이 다루지 않는 내용(등록금, 교수진, 신청 절차 등)이거나 과목 목록에 없는 과목', '이 다루지 않는 내용'),
        ('PERSONAL = 학생 개인의 졸업 가능 여부 판정을 요청함 / CLARIFY = 학사 질문인데', 'CLARIFY = 문서에 대한 질문인데'),
        ('학사와 무관하거나', '문서와 무관하거나'), ('GUARD = 학사 질문 없이', 'GUARD = 문서 질문 없이'),
        ('요구하는 입력 / ', '요구하는 입력.'), ('넓은 질문이면 상위 항목 하나(예: 졸업요건 전체, 영역)를 고르면 프로그램이 하위 내용을 함께 찾는다.', '답이 여러 항목에 나뉘어 있으면 그 항목들을 모두 고른다.')])
    s = re.sub(r'OUT_OF_SCOPE = .*', '', s)
    return '\n'.join(x for x in s.split('\n') if not x.startswith(('- admission_year', '- numbers')))


def format(fmt):
    p = fmt['properties']
    p['route'] = {'enum': [x for x in p['route']['enum'] if x not in ('PERSONAL', 'OUT_OF_SCOPE')]}
    for k in ('admission_year', 'curriculum_year'): p[k] = {'type': 'null'}
    for k in ('conditions', 'numbers', '학생 조건 기록'): p[k] = {'type': 'array', 'maxItems': 0, 'items': {'type': 'string'}}


def writing(s):
    s = _swap(s, [('너는 [[이름]] 학사 안내 챗봇이다.', '너는 "[[이름]]" 문서의 내용을 알려 주는 챗봇이다.'), ('학생이 말한 학사 값', '사용자가 말한 값')])
    return '\n'.join(x for x in s.split('\n') if not x.startswith('- "연도 범위"'))


# ── 낱말로 더 찾기: 관리자가 올린 자료에서만 ──
# 원문을 그대로 넣은 자료는 항목 이름만으로 내용을 다 알 수 없어, 고르기가 비거나 빗나가는 일이 있다. 질문과 낱말이 겹치는 항목을 근거에 더한다(모델 호출 없음).
# 맞는 내용인지는 작성 모델이 근거를 읽고 가린다. 기본 자료(2026 컴퓨터공학과)는 쓰지 않는다.
_ASKING = re.compile(r'묻고|묻는|있는지|있다|무엇인지|무엇|어떤|어떻게|얼마나|얼마|언제|몇|알려|주세요|대한|대해|경우|학생이|사용자|질문|내용|단일전공|문서|[아어해]도|되나요|돼요|되나|할\s*수')


def _pairs(text):
    out = set()
    for w in re.findall(r'[가-힣]+|[A-Za-z]+[-\d]*|\d+(?:\.\d+)?', text):
        if re.match(r'[가-힣]', w): out |= {w[i:i + 2] for i in range(len(w) - 1)}
        elif len(w) > 1: out.add(w.lower())
    return out


def _index(kg):
    if getattr(kg, '_nearby', None) is None:
        rows = {}
        for n in kg.concepts:
            text = ' '.join([n['name'], str(n['attrs'].get('menu_hint') or '')] + [str(f.get(k) or '') for f in n['facts'] for k in ('value', 'quote')] + [str(c.get(k) or '') for c in kg.claims.get(n['id'], []) for k in ('세부', '값', '원문', '속성')])
            rows[n['id']] = (_pairs(text), len(text), _pairs(n['name']))
        kg._nearby = rows
    return kg._nearby


def legends(kg, picked):
    """칸 값이 기호뿐인 표($·%·X·○)를 골랐으면 같은 쪽에서 그 기호를 풀이한 글('%: 주의해서 사용')도 함께 준다."""
    out, page = [], lambda n: {x[-1] for x in n.get('src') or []}
    for i in picked:
        n = kg.nodes.get(i)
        if not n or not kg.claims.get(i): continue
        marks = {m for c in kg.claims[i] for m in re.findall(r'(?:^|[:|]\s*)([^\w\s가-힣.\-~()]|[A-Z])(?=\s*(?:\||$))', str(c.get('값') or ''))}
        for t in kg.concepts:
            if marks and t['id'] not in picked + out and page(t) & page(n) and sum(bool(re.search(r'(?:^|\s)' + re.escape(m) + r'\s*[:=：]', f.get('value') or '')) for m in marks for f in t['facts'][:1]) >= min(2, len(marks)): out.append(t['id'])
    return out


def after_query(kg, sel, utterance, res):
    """그래프 조회만 골랐는데 한 줄도 나오지 않았으면 낱말로 찾는다(기본 자료는 그대로)."""
    if not kg.curriculum.get('추가 자료') or sel.get('nodes') or sel.get('courses') or (res or {}).get('결과 수') or (res or {}).get('결과'): return False
    nearby(kg, sel, utterance, no_rows=True); return bool(sel.get('nodes'))


def nearby(kg, sel, utterance, no_rows=False):
    if not kg.curriculum.get('추가 자료') or sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE', 'CLARIFY'): return
    empty = not (sel.get('nodes') or sel.get('courses') or sel.get('cypher') and not no_rows)
    if not empty and not kg.curriculum.get('일반 문서'): return
    rows = _index(kg); asked = _pairs(_ASKING.sub(' ', str(utterance) + ' ' + str(sel.get('question_resolved') or '')))
    seen = {p: sum(p in r[0] for r in rows.values()) for p in asked}; total = max(len(rows), 1); weight = {p: math.log(1 + total / n) for p, n in seen.items() if n}
    score = {i: sum(weight[p] * (1.5 if p in r[2] else 1) for p in asked if p in r[0]) / (0.7 + 0.3 * min(r[1], 6000) / 1500) for i, r in rows.items()}
    best = [i for i in sorted(score, key=lambda i: -score[i]) if score[i] > 0 and (sum(p in rows[i][0] for p in asked) >= 2 or any(p in rows[i][0] and seen[p] <= max(3, total * 0.15) for p in asked)) and i not in (sel.get('nodes') or [])][:4 if empty else 2]
    best += legends(kg, [*(sel.get('nodes') or []), *best])
    if best: sel['nodes'] = [*(sel.get('nodes') or []), *best]; sel['낱말로 더 찾은 항목'] = best


def only_base(said_courses, follow_more, asked_more, real_fix, link_fix, type_fix, reach_fix, stu_fix):
    """기본 교육과정(2026 컴퓨터공학과 단일전공)의 요건 항목을 전제로 셈하는 함수들은 관리자가 올린 자료에서는 건너뛴다(그 자료에는 그 항목이 없어 멈추거나 빗나감).
    기본 자료에서는 원래 함수를 그대로 부른다."""
    def skip(module, name, back):
        run = getattr(module, name)
        def call(*a, **k):
            kg = next((x for x in a if hasattr(x, 'curriculum')), None) or k.get('kg')
            return back(*a) if kg is not None and kg.curriculum.get('추가 자료') else run(*a, **k)
        setattr(module, name, call)
    nothing = lambda *a: None; second = lambda kg, x, *r: x; first = lambda x, *r: x
    for m, names, back in ((said_courses, ('attach', 'notice', 'attach_more'), second), (said_courses, ('as_current_state',), lambda kg, x, *r: (x, None)), (said_courses, ('as_current_slots',), nothing),
                           (follow_more, ('early', 'after'), nothing), (asked_more, ('fix', 'with_total'), nothing), (asked_more, ('note', 'cohort_credits'), second), (asked_more, ('every_area', 'closing'), lambda kg, sel, x, *r: x),
                           (real_fix, ('pick',), nothing), (real_fix, ('note', 'own'), second), (real_fix, ('open_rest', 'after'), first), (link_fix, ('pick',), nothing), (link_fix, ('write',), second), (type_fix, ('early', 'pick'), nothing), (type_fix, ('write',), second), (reach_fix, ('pick',), nothing), (reach_fix, ('write',), second), (stu_fix, ('pick',), nothing), (stu_fix, ('write',), second)):
        for n in names: skip(m, n, back)


_LIMIT = re.compile(r'(\d+(?:\.\d+)?)\s*(?:점|학점|%|퍼센트|회|일|주|개월|년|시간|명|세|cm|ml|분|초)?\s*(?:이상|이하|미만|초과|이내)')


def wrong_limit(kg, answer, question, user):
    """질문에 나온 숫자를 자료의 기준인 것처럼 말한 답('3.90 이상이면' — 자료는 3.80). 질문의 숫자는 근거 숫자 검사를 통과하므로 따로 본다. 올린 자료에서만."""
    if not kg.curriculum.get('추가 자료'): return []
    num = lambda t: {float(n) for n in re.findall(r'\d+(?:\.\d+)?', t)}
    shown = num(json.dumps(user.get('근거') or [], ensure_ascii=False)) | num(json.dumps({k: v for k, v in user.items() if k not in ('질문', '질문 풀이', '근거')}, ensure_ascii=False)); asked = num(str(question)); told = {float(m) for m in _LIMIT.findall(str(question))}
    bad = [n for n in _LIMIT.findall(str(answer)) if float(n) in asked - told and float(n) not in shown]
    return [{'kind': 'NUMBER_NOT_IN_EVIDENCE', 'values': bad, 'why': '질문의 숫자를 자료의 기준으로 말함'}] if bad else []


def with_limits(answer_check):
    run = answer_check.check
    answer_check.check = lambda kg, answer, question, user, route: run(kg, answer, question, user, route) + (wrong_limit(kg, answer, question, user) if str(answer or '').strip() else [])
