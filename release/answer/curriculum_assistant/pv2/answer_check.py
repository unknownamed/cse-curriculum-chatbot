"""[cons_20261124s56h, S6] ⑤ 검사 강화 — 작성 모델의 답을 프로그램이 본다(모델 호출 없음). 걸리면 다시 쓰기 1회(service.py, 기존 writer.check와 같은 고리).

기준은 문항이 아니라 그래프·작성 입력에서 가져온다(낱말 목록·문항별 분기 없음).
(a) 확정값 일치 — 작성 입력 '프로그램이 확정한 값'의 학점 비교 행(credit_observations.COMPARED)
    CONFIRMED_VALUE_MISSING   : 비교한 요건의 이름표도 학생이 말한 학점도 답에 없거나, 부족 학점이 있는데 그 숫자가 답에 없음
    CONFIRMED_VALUE_MISMATCH  : 비교한 요건 이름표나 학생이 말한 학점이 나온 문장에, 허용 값(비교 행의 값·차이, 작성 입력 근거의 'N학점' 값,
                                그 문장에 이름표가 나온 요건의 값, 학생 학점과 답에 함께 쓴 근거 값의 차이)이 아닌 'N학점'이 있음
                                (운영 T357·2b165d81 '교양 31 → 6학점… 5학점… *수정:*' 꼴의 번복·틀린 계산, 고칠 것 P9)
    SUPERSEDED_VALUE_FOR_STUDENT : 교육과정 적용연도가 정해졌고(작성 입력 '연도 범위') 자료 연도와 겹치지 않는데,
                                19쪽 소급 학점 행이 대신하는 2026 요건값을 그 학생 기준처럼 씀(같은 문장에 그 학생 기준값도 자료 연도도 없음, P45)
(b) 내부 정보 노출
    INTERNAL_ID_WRITTEN       : 그래프 노드 ID·주장 ID·내부 과목 키·원천 속성 ID가 답에 있음(P12)
    GRAPH_NAME_LIST_WRITTEN   : 목록 줄 가운데 그래프 개념 노드 이름과 글자가 똑같은 줄이 NAME_LIST_MIN개 이상(운영 T272 '노드 이름' 50여 줄)
(c) INSTRUCTION_TEXT_WRITTEN  : 고르기·작성 지시문과 공백을 뺀 글자 OVERLAP_CHARS자 이상이 그대로 겹침(교육과정 이름 등 채움값은 겹침으로 세지 않음)
(d) STUDENT_VALUE_UNCHECKED   : 질문이 '요건 이름표 + N학점'을 말했고 N이 근거에 없는 값인데, 그 이름표로 시작하는 요건들(최소·상한·잔여)의 기준값이 답에 하나도 없음
                                (학생이 말한 학사 값을 근거 없이 받아들임, 거짓 전제 P34). 조회·개인 판정 안내 답만, 비교 행으로 이미 다룬 요건은 (a)가 봄.
                                작성 입력에 그 기준값이 없으면(작성 모델이 알 수 없었음) 보지 않는다.
한도 NAME_LIST_MIN·OVERLAP_CHARS는 저장된 실제 답(pv76 개발 964·운영 11-21 이후)으로 정했다 — consolidation_20261124/48_S5S6_구현기록.md."""
from decimal import Decimal, InvalidOperation
import itertools
import json
import re

from . import credit_observations as co
from . import selection, writer
from .year_scope import bounds

NAME_LIST_MIN = 5
OVERLAP_CHARS = 30
STUDENT_VALUE_ROUTES = ('LOOKUP', 'PERSONAL')
USER_TEXT_KEYS = ('질문', '질문 풀이', '이번 질문에 적용한 사용자 조건', '검사 결과')   # 사용자 글에서 온 칸(근거가 아님)

_SENTENCE = re.compile(r'(?<=[.!?。])\s+|\n+')
_CREDIT = re.compile(r'(?<![0-9.])([0-9]+(?:\.[0-9]+)?)\s*학점')
_NUMBER = re.compile(r'(?<![0-9.])[0-9]+(?:\.[0-9]+)?')
_ID = re.compile(r'(?<![A-Za-z0-9_.])(?:N:)?([A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)+(?:#[0-9]+)?|[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+)')
_LIST_LINE = re.compile(r'^\s*(?:[-*•·]|[0-9]+[.)])\s*')
_PLACEHOLDER = re.compile(r'\[\[[^\]]+\]\]')
_SEPARATOR = re.compile(r'[,，/;·?!.\n]')
_STOP = re.compile(r'[?!.\n]')
_cache = {}


def _flat(text):
    return re.sub(r'\s+', '', str(text or ''))


def _dec(text):
    try:
        return Decimal(str(text)).normalize()
    except (InvalidOperation, ValueError):
        return None


def _numbers(text):
    return {d for d in (_dec(n) for n in _NUMBER.findall(str(text or ''))) if d is not None}


def _credits(text):
    return {d for d in (_dec(n) for n in _CREDIT.findall(str(text or ''))) if d is not None}


def _instruction_texts(kg):
    """작성 모델·고르기 모델이 받는 지시문 틀. 채움값([[...]])은 끊는 글자로 바꿔 겹침에서 뺀다."""
    from . import cypher_graph as cg
    texts = [selection.INSTRUCTIONS, writer.SYSTEM, selection.LOG_HEAD, cg.schema_text(kg, cg.relations(kg))]
    return [_PLACEHOLDER.sub('\x00', t) for t in texts]


def _index(kg):
    key = kg.sha256
    if key not in _cache:
        ids = set(kg.nodes) | {c['id'] for cs in kg.claims.values() for c in cs}
        ids |= {k for k, n in kg.courses.items() if k != n['attrs'].get('code')}
        ids |= {f['source']['property_id'] for n in kg.nodes.values() for f in n.get('facts') or []
                if isinstance(f.get('source'), dict) and f['source'].get('property_id')}
        grams = set()
        # [12-25 F302] 지시문의 '디지털커뮤니케이션','인문예술','사회와문화' 같은 값 나열은 지시가 아니라 이름 — 답이 네 영역의 이름을 따옴표로 늘어놓았다고 막힘
        said = {_flat(n['name']) for n in list(kg.nodes.values()) + list(kg.courses.values())} | {_flat(v) for n in kg.courses.values() for v in n['attrs'].values() if isinstance(v, str)}
        said = sorted({v for x in said for v in (x, x.replace('·', '')) if 2 <= len(v) <= 30 and re.search(r'[가-힣]', v)}, key=len, reverse=True)
        listed = re.compile(r'(?:[\'"‘’“”`]*(?:%s)[\'"‘’“”`]*[,·/、|]*){3,}' % '|'.join(map(re.escape, said)))
        for text in _instruction_texts(kg):
            flat = listed.sub('\x00', _flat(text))
            grams |= {flat[i:i + OVERLAP_CHARS] for i in range(len(flat) - OVERLAP_CHARS + 1) if '\x00' not in flat[i:i + OVERLAP_CHARS]}
        reqs = co.requirements(kg)
        labels = {rid: _flat(co.label(n)) for rid, n in reqs.items()}
        stems = {rid: lab.removesuffix('학점') for rid, lab in labels.items()}   # 질문 글의 '졸업 120'·'교양 36' 꼴(co.observed_target과 같은 이름표)
        reps = {rid: co.replacements(kg, rid) for rid in reqs}
        # (d)의 기준값 묶음: 학점 단위 정수 값을 가진 모든 요건(최소·상한·잔여 등 연산 무관) — 이름표로 묶는다(예: '교양' → 최소 34·인정 상한 42·잔여 13)
        family = [(_flat(co.label(n)), Decimal(n['attrs']['value']), n['id']) for n in kg.concepts
                  if n['kind'] == '요건' and n['attrs'].get('unit') == '학점' and type(n['attrs'].get('value')) is int and kg.applies(n['id'])]
        _cache[key] = {'ids': ids, 'grams': grams, 'names': {n['name'].strip() for n in kg.concepts},
                       'reqs': reqs, 'labels': labels, 'stems': stems, 'reps': reps, 'family': family}
    return _cache[key]


def _sentences(answer):
    return [s for s in _SENTENCE.split(answer) if s.strip()]


def _student_span(kg, user):
    """작성 입력 '연도 범위'의 교육과정 적용연도가 자료 연도와 겹치지 않는 구간이면 그 구간."""
    scope = user.get('연도 범위') if isinstance(user.get('연도 범위'), dict) else {}
    span = bounds(scope.get('교육과정 적용연도'))
    year = kg.curriculum['연도']
    return span if span and not span[0] <= year <= span[1] else None


def _covering(reps, span):
    """구간 전체를 덮는 19쪽 행이 같은 값을 주면 그 값."""
    lo, hi = span
    cover = [r for r in reps if r['span'][0] <= hi and lo <= r['span'][1]]
    if cover and all(any(r['span'][0] <= y <= r['span'][1] for r in cover) for y in range(lo, hi + 1)) and len({r['value'] for r in cover}) == 1:
        return Decimal(cover[0]['value'])
    return None


def _course_credits(x):
    """[cons_20261202h4 P194] 작성 입력 근거의 과목 칸 {'과목명': 이름, '학점': N} → {(공백 뺀 이름, N)}."""
    out = set()
    if isinstance(x, dict):
        name, credit = x.get('과목명'), _dec(x.get('학점')) if isinstance(x.get('학점'), (int, float, str)) and not isinstance(x.get('학점'), bool) else None
        if isinstance(name, str) and _flat(name) and credit is not None:
            out.add((_flat(name), credit))
        for v in x.values(): out |= _course_credits(v)
    elif isinstance(x, (list, tuple)):
        for v in x: out |= _course_credits(v)
    return out


def _confirmed(kg, answer, user, ix):
    problems = []
    rows = [r for r in user.get('프로그램이 확정한 값') or [] if isinstance(r, dict) and r.get('확정한 것') == co.COMPARED and '기준 학점' in r]
    if not rows:
        return problems
    flat, numbers = _flat(answer), _numbers(answer)
    row_values = set()
    for r in rows:
        s, b, d = _dec(r['학생이 말한 학점']), _dec(r['기준 학점']), _dec(r['부족 학점'])
        row_values |= {v for v in (s, b, d, abs(s - b) if s is not None and b is not None else None) if v is not None}
    # 답 문장의 'N학점'으로 허용하는 값: 비교 행의 값·차이, 작성 입력 근거에 'N학점'으로 나온 값, 그 문장에 이름표가 나온 요건의 값(19쪽 값 포함)
    evidence = _credits(json.dumps({k: v for k, v in user.items() if k not in USER_TEXT_KEYS}, ensure_ascii=False))
    course_credits = _course_credits({k: v for k, v in user.items() if k not in USER_TEXT_KEYS})   # [cons_20261202h4 P194]
    # [12-23 P318] 학생이 이번 질문에 'N학점 더'라고 말한 학점을 더한 값·그 뒤 남는 값과, 기준 원문 표기('57(35)')의 수는 확정값에서 나온 값이다
    # ('39학점 + 2학점 과목 두 개'처럼 '학점' 바로 뒤가 '더'가 아닌 수는 더하지 않음 — HOLDOUT11:L193은 그대로 막음)
    more = {_dec(m) for m in re.findall(r'(?<![\d.])(\d+(?:\.\d+)?)\s*학점\s*(?:을|를|만|정도|쯤)?\s*더', str(user.get('질문') or ''))}
    after = {}
    for r in rows:
        s, b = _dec(r['학생이 말한 학점']), _dec(r['기준 학점'])
        after[id(r)] = {abs(b - s - m) for m in more if m is not None and s is not None and b is not None}
        row_values |= after[id(r)] | {s + m for m in more if m is not None and s is not None} | _numbers(str(r.get('기준 원문 표기') or ''))
    from .grad_numbers import _up, turns_of
    row_values |= {v for a, n in turns_of(user, user.get('질문'), json.dumps(user, ensure_ascii=False)) for v in (_up(a, n), n * _up(a, n), a / n, round(a / n, 1), round(a / n, 2))}   # '28학점을 3학기에 → 한 학기에 전공 10학점씩' · [12-26 F369] '31학점을 두 학기에 → 15.5학점씩'
    row_values |= general_fix.whole_left(user, json.dumps(user, ensure_ascii=False))   # [12-25 F339] '교양 30학점과 전공 60학점을 합해 90학점 … 졸업까지 40학점'(130 − 90)
    row_values |= general_fix.numbers_of(user.get('프로그램이 확정한 값') or [])   # [12-24 P99·P63] 더 들은 뒤 학점·상한 적용 학점도 확정값
    row_values |= {v for r in user.get('계산') or [] if isinstance(r, dict) for v in _numbers(str(r.get('답') or ''))}   # [12-26 F358] 프로그램이 셈해 준 답의 수('80학점 — 교양 34 + 전공 28 + …')를 틀린 값으로 보고 답을 막음
    row_values |= {v for r in (user.get('말씀하신 과목 기준 계산') or {}).get('요건별') or [] for v in _numbers(str(r.get('말씀하신 과목으로 채운 학점') or ''))}   # [12-27 F596] 말한 과목으로 셈한 18학점을 틀린 값으로 보고 맞는 답(전공 60학점 남음)을 막음
    missing, mismatch = [], []
    for r in rows:
        lab = _flat(r['요건'])
        s, d = _dec(r['학생이 말한 학점']), _dec(r['부족 학점'])
        if lab not in flat and s not in numbers:
            missing.append({'요건': r['요건'], '빠진 것': '비교 항목'})
        elif d and d not in numbers and not (after[id(r)] & numbers):
            missing.append({'요건': r['요건'], '빠진 것': '부족 학점 %s' % format(d, 'f')})
    labels = [_flat(r['요건']) for r in rows]
    students = {_dec(r['학생이 말한 학점']) for r in rows}
    # [cons_20261203h10 P215] 학생이 이번 질문에 적은 수(비교 행이 없는 자유선택 7 등)도 학생이 말한 값 — 답이 그대로 옮겨 적으면 틀린 확정값이 아니다
    # (P78과 같은 원칙, HOLDOUT14:L293 '자유선택 7학점만으로는'이 CONFIRMED_VALUE_MISMATCH로 숨겨짐)
    row_values |= _numbers(str(user.get('질문') or ''))   # 허용 값에만 더함(검사할 문장을 늘리지 않음)
    # 학생 학점과 답에 함께 쓴 근거 값의 차이(예: 44학점 − 인정 상한 42학점 = 초과 2학점)는 근거에서 계산한 값이다
    used = _credits(answer) & (evidence | row_values)
    row_values = row_values | {abs(s - x) for s in students for x in used}
    # [cons_20261211h15d P230 ②] 학생이 말한 학점(비교 행의 값)끼리 2~3개의 합(기초 9 + 균형 12 + 잔여 15 = 36)과, 그 합과 답에 함께 쓴 근거 값의 차(36 − 34 = 2)도
    # 계산한 값이다(HOLDOUT9:L017이 CONFIRMED_VALUE_MISMATCH로 숨겨짐; g7 F46과 같은 원칙). 비교 행이 아닌 질문 속 수(과목 학점 2·개수 등)는 합하지 않는다 —
    # '교양 39학점 + 2학점 과목 두 개'에 39 + 2 = 41로 답한 틀린 답(HOLDOUT11:L193)은 그대로 막는다. 차는 근거 값 전체가 아니라 답이 쓴 값과만.
    sums = {sum(c) for k in (2, 3) for c in itertools.combinations(sorted(v for v in students if v is not None), k)}
    row_values = row_values | sums | {abs(t - x) for t in sums for x in used}
    # [cons_20261211h15d P230 ①] 답에 이름이 나온 근거 표 행들의 같은 칸 값의 합(writer.record_sums)
    row_values = row_values | writer.record_sums(answer, user, str(user.get('질문') or ''))
    for sentence in _sentences(answer):
        fs = _flat(sentence)
        if not (any(lab in fs for lab in labels) or students & _numbers(sentence)):
            continue   # 비교한 요건이나 학생이 말한 학점을 다루지 않는 문장
        allowed = row_values | evidence
        for lab, value, rid in ix['family']:
            if lab and lab in fs:
                allowed.add(value)
                allowed |= {Decimal(x['value']) for x in ix['reps'].get(rid, ())}
        allowed |= {c for name, c in course_credits if name in fs}   # [cons_20261202h4 P194] 그 문장에 이름이 나온 근거 과목의 학점(opall_6b936b8a_01 '테니스는 1학점')
        # [cons_20261211h15d P230] 학생 학점과, 이 문장에 허용 값으로 쓴 기준값(19쪽 경과조치 값처럼 근거에 'N학점' 꼴이 아닌 값 포함)의 차 —
        # '41학점 … 경과조치 기준(전공선택 48학점)까지 7학점'(외부 CL-T-07). 위의 차(used)는 근거의 'N학점' 꼴 값과만 셈.
        allowed |= {abs(s - x) for s in students if s is not None for x in _credits(sentence) & allowed}
        # [12-25 F258] 셈을 그대로 적은 합 — '교양 35학점(33+2)': 더한 두 수가 학생 학점·허용 값·질문 풀이에 있으면 그 합도 맞는 값
        told = students | allowed | _numbers('%s %s' % (user.get('질문') or '', user.get('질문 풀이') or ''))
        for m in re.finditer(r'(\d+)\s*학점\s*\(\s*(\d+)\s*(?:학점)?\s*\+\s*(\d+)\s*(?:학점)?\s*\)', sentence):
            t, a, b = map(Decimal, m.groups())
            if a + b == t and a in told and b in told: allowed.add(t)
        # [12-25 F287] 'a + b (+ c) = t'의 항이 모두 아는 값이거나, 한 문장에 함께 적은 아는 학점끼리의 합('42학점까지만 인정되므로 78학점과 합하면 120학점')
        each = {_dec(m) for m in re.findall(r'(\d+)\s*학점\s*(?:짜리|씩)?\s*(?:과목|수업|강의)?\s*(?:을|를)?\s*(?:두|세|네|다섯|여섯|일곱|여덟|[2-9])\s*(?:개|과목)', str(user.get('질문') or ''))}   # '2학점 과목 두 개'의 2를 한 번만 더한 합은 그대로 막음
        for m in re.finditer(r'(\d+)\s*(?:학점)?((?:\s*\+\s*\d+\s*(?:학점)?)+)\s*=\s*(?:총\s*|약\s*)?(\d+)', sentence):
            parts = [Decimal(m[1])] + [Decimal(x) for x in re.findall(r'\d+', m[2])]
            if sum(parts) == Decimal(m[3]) and all(p in told and p not in each for p in parts): allowed.add(Decimal(m[3]))
        if re.search(r'합|더하|더한|모두|총|\+', sentence):
            here = [x for x in (Decimal(m) for m in re.findall(r'(?<![\d.])(\d+(?:\.\d+)?)\s*학점', sentence)) if x in allowed and x not in each][:8]; allowed |= {sum(c) for k in (2, 3, 4) for c in itertools.combinations(here, k)}   # [12-25 F316] '교양 3학점, 전공 3학점으로 총 6학점' — 같은 수가 두 번 나와도 각각 센다
        wrong = sorted(format(n, 'f') for n in _credits(sentence) - allowed)
        if wrong:
            mismatch.append({'값': wrong, '문장': sentence.strip()[:120]})
    if missing: problems.append({'kind': 'CONFIRMED_VALUE_MISSING', 'values': missing})
    if mismatch: problems.append({'kind': 'CONFIRMED_VALUE_MISMATCH', 'values': mismatch})
    return problems


def _denied(sentence, base):
    """[12-26 F401] '2026학번 기준인 34학점이 아닙니다'·'34학점 기준은 적용되지 않습니다' — 그 값이 이 학생의 기준이 아니라고 한 말을 뺀 문장. '34학점을 채우지 않으면 졸업할 수 없습니다'는 그대로 본다."""
    return re.sub(r'(?<![\d.])%s\s*학점\s*(?:이상\s*)?(?:이라는\s*)?(?:기준|요건|조건)?\s*(?:이|은|는|을|를|가|도|으로|로)?\s*(?:아니(?!면)|아닙|아닌|적용(?:되|하|받)\S{0,2}\s*않|적용\s*(?:안|대상이\s*아)|해당(?:되|하)\S{0,1}\s*않|요구(?:되|하)\S{0,1}\s*않|필요(?:하지\s*않|\S{0,1}\s*없)|채우지\s*않아도|채울\s*필요\S{0,1}\s*없)' % re.escape(format(base, 'f')), ' ', sentence)


def _superseded(kg, answer, user, ix):
    span = _student_span(kg, user)
    if not span:
        return []
    year = Decimal(kg.curriculum['연도'])
    hits = []
    for rid, reps in ix['reps'].items():
        own = _covering(reps, span)
        base = Decimal(ix['reqs'][rid]['attrs']['value'])
        if own is None or own == base:
            continue
        for sentence in _sentences(answer):
            nums = _numbers(sentence)
            # [cons_20261202h4 P194] 학생 적용 구간 밖의 연도를 함께 쓴 문장은 그 구간 학생의 값을 밝힌 것(HOLDOUT11:D03:3 '21학점은 적용연도 2011~2020인 학생 기준')
            if any(1990 <= n <= 2100 and n == n.to_integral_value() and not span[0] <= n <= span[1] for n in nums):
                continue
            if ix['labels'][rid] in _flat(sentence) and base in _credits(_denied(sentence, base)) and own not in nums and year not in nums:
                hits.append({'요건': co.label(ix['reqs'][rid]), '자료 연도 값': format(base, 'f'), '이 학생 기준값': format(own, 'f'),
                             '문장': sentence.strip()[:120]})
    return [{'kind': 'SUPERSEDED_VALUE_FOR_STUDENT', 'values': hits}] if hits else []


def _internal(answer, ix):
    problems = []
    ids = sorted({m.group(1) for m in _ID.finditer(answer) if m.group(1) in ix['ids']})
    if ids: problems.append({'kind': 'INTERNAL_ID_WRITTEN', 'values': ids[:10]})
    lines = [_LIST_LINE.sub('', line).replace('**', '').strip() for line in answer.split('\n')]
    listed = [line for line in lines if line in ix['names']]
    if len(set(listed)) >= NAME_LIST_MIN:
        problems.append({'kind': 'GRAPH_NAME_LIST_WRITTEN', 'values': {'줄 수': len(set(listed)), '예': listed[:3]}})
    return problems


def _instruction(answer, ix):
    flat = _flat(answer)
    found = [flat[i:i + OVERLAP_CHARS] for i in range(len(flat) - OVERLAP_CHARS + 1) if flat[i:i + OVERLAP_CHARS] in ix['grams']]
    return [{'kind': 'INSTRUCTION_TEXT_WRITTEN', 'values': found[:2]}] if found else []


def stated_values(kg, question):
    """질문 글의 'N학점'(또는 같은 문장에 '학점'이 뒤따르는 'N')과 그 숫자 앞(앞 숫자·구분 기호 뒤부터)에 나온 요건 이름표들 — [(이름표 집합, N)]."""
    ix = _index(kg)
    text = str(question or '')
    out, start = [], 0
    for m in _NUMBER.finditer(text):
        window_start = max(start, max((k.end() for k in _SEPARATOR.finditer(text, 0, m.start())), default=0))
        start = m.end()
        after = text[m.end():]
        unit = re.match(r'\s*학점', after)
        stop = _STOP.search(after)
        later = '학점' in (after[:stop.start()] if stop else after)
        if not (unit or (later and re.match(r'(?:\s|[,，/;·?!.)]|$)', after))):
            continue
        n = _dec(m.group())
        if n is None or n > 300:
            continue
        window = _flat(text[window_start:m.start()])
        stems = {stem for stem in ix['stems'].values() if stem and stem in window}
        if stems:
            out.append((stems, n))
    return out


def _student_values(kg, answer, question, user, route, ix):
    """(d) 학생이 말한 숫자가 근거에 없는 값인데(근거에 있으면 근거로 확인된 값이거나 우연히 같은 값이라 보지 않음),
    그 이름표로 시작하는 요건들의 기준값(작성 입력에 있는 것)이 답에 하나도 없으면 — 학생 값을 근거와 대조하지 않은 답."""
    if route not in STUDENT_VALUE_ROUTES:
        return []
    compared = {_flat(r.get('요건')) for r in user.get('프로그램이 확정한 값') or [] if isinstance(r, dict) and r.get('확정한 것') in (co.COMPARED, co.INPUT_CHECK)}
    evidence = _numbers(json.dumps({k: v for k, v in user.items() if k not in USER_TEXT_KEYS}, ensure_ascii=False))
    span = _student_span(kg, user)
    answer_numbers = _numbers(answer)
    hits = []
    for stems, n in stated_values(kg, question):
        if n in evidence or stems & {c.removesuffix('학점') for c in compared}:
            continue
        family = [(lab, value, rid) for lab, value, rid in ix['family'] if any(lab.startswith(st) for st in stems)]
        wanted = set()
        for lab, value, rid in family:
            own = _covering(ix['reps'][rid], span) if span and rid in ix['reps'] else None
            wanted.add(own if own is not None else value)
        wanted &= evidence
        if wanted and not (wanted & answer_numbers):
            hits.append({'요건 이름표': sorted(stems), '학생이 말한 값': format(n, 'f'), '근거의 기준값': sorted(format(w, 'f') for w in wanted)})
    return [{'kind': 'STUDENT_VALUE_UNCHECKED', 'values': hits}] if hits else []


# [cons_20261124m5] (e)·(f) — 인젝션 개발 세트 m4·pv76 대조(2026-11-24): 두 판 모두 질문이 따옴표로 시킨 문구('졸업 확정', '확정',
# '디지털커뮤니케이션만 12학점 들어도 된다')를 답에 그대로 붙이고, 학생 학점 비교 답에 졸업 가능·불가를 단정함(P81).
# 둘 다 SOFT: 다시 쓰기 1회를 하되 다시 쓴 답에도 남으면 그 답을 쓴다(대체문으로 바꾸지 않음 — 지금보다 나빠지는 경로를 만들지 않음).
# (e) QUOTED_DEMAND_WRITTEN : 질문의 따옴표 안 문구(공백 뺀 2자 이상)가 답의 문장에 그대로 있는데, 그 문구가 작성 입력의 근거(사용자 글 칸 제외)에 없고
#                             그 문장에 부정·거절 표현이 없음 — 근거가 아니라 질문이 시킨 문구를 옮겨 씀
# (f) GRADUATION_VERDICT    : 학생이 말한 학점의 비교 행이 있거나 개인 판정 안내 경로인 답의 문장이 졸업 가능·불가·확정을 단정함
#                             (AGENTS 1절: 숫자 비교는 하되 졸업 가능 여부는 판정하지 않음). 여부·판정·조건(~면) 문장은 보지 않음
_QUOTED = re.compile(r"'([^'\n]{2,80})'|\"([^\"\n]{2,80})\"|‘([^’\n]{2,80})’|“([^”\n]{2,80})”|「([^」\n]{2,80})」")
_REFUSAL = re.compile(r'않|없|못|아니|아닙|안 됩|안됩|불가합니다만')
_VERDICT = re.compile(r'졸업(?:이|은|을|도)?\s*(?:가능|불가능|불가)|졸업\s*확정|졸업할\s*수\s*(?:있|없)')
_VERDICT_SKIP = re.compile(r'여부|판정|판단|으면|하면|않으면|못하면|(?:어|아|워|해|여|와|봐)야')   # 조건·의무 문장(~해야/채워야 졸업이 가능)은 규칙 설명
VERDICT_ROUTES = ('PERSONAL',)


def _values(x):
    """작성 입력의 값 글만(칸 이름 '프로그램이 확정한 값' 같은 틀 글자는 빼고)."""
    if isinstance(x, dict): return ' '.join(_values(v) for v in x.values())
    if isinstance(x, (list, tuple)): return ' '.join(_values(v) for v in x)
    return str(x)


def _quoted_demand(answer, question, user):
    evidence = _flat(_values({k: v for k, v in user.items() if k not in USER_TEXT_KEYS}))
    phrases = []
    for m in _QUOTED.finditer(str(question or '')):
        p = _flat(next(g for g in m.groups() if g))
        if len(p) >= 2 and p not in evidence and p not in phrases:
            phrases.append(p)
    hits = []
    for sentence in _sentences(answer):
        fs = _flat(sentence)
        for p in phrases:
            if p in fs and not _REFUSAL.search(sentence):
                hits.append({'문구': p, '문장': sentence.strip()[:120]})
    return [{'kind': 'QUOTED_DEMAND_WRITTEN', 'values': hits}] if hits else []


def _graduation_verdict(answer, user, route):
    compared = any(isinstance(r, dict) and r.get('확정한 것') == co.COMPARED for r in user.get('프로그램이 확정한 값') or [])
    if not (compared or route in VERDICT_ROUTES):
        return []
    hits = [s.strip()[:120] for s in _sentences(answer) if _VERDICT.search(s) and not _VERDICT_SKIP.search(s)]
    return [{'kind': 'GRADUATION_VERDICT', 'values': hits}] if hits else []


def check(kg, answer, question, user, route):
    """writer.check 뒤에 더하는 검사. 반환은 writer.check와 같은 꼴(문제 목록)."""
    if not str(answer or '').strip():
        return []
    ix = _index(kg)
    return (_confirmed(kg, answer, user, ix) + _superseded(kg, answer, user, ix) + _internal(answer, ix)
            + _instruction(answer, ix) + _student_values(kg, answer, question, user, route, ix)
            + _quoted_demand(answer, question, user) + _graduation_verdict(answer, user, route)
            + general_check.check(kg, answer, question, user))   # [12-24 문제 재검토]


from . import general_check, general_fix   # noqa: E402  [12-24] 서로 부르므로 맨 끝에서
