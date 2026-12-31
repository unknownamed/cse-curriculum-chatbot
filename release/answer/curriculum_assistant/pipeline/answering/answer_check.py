"""작성 모델이 쓴 답을 작성 입력·그래프와 견주어 틀린 값과 내부 정보를 찾는다(모델 없음).

check()는 문제 목록 [{'kind', 'values'}]를 돌려준다. stages/answer.py가 writer.check 다음에 부르고, writer.WITHHOLD에 든 종류가 있으면 답을 내보내지 않는다.
비교 기준은 그래프와 작성 입력에서 가져온다(문항별 분기 없음).
  CONFIRMED_VALUE_MISSING   프로그램이 비교한 요건도 학생이 말한 학점도, 또는 부족 학점이 답에 없음
  CONFIRMED_VALUE_MISMATCH  비교한 요건을 말한 문장에 근거·확정값·맞는 셈으로 설명되지 않는 'N학점'이 있음
  SUPERSEDED_VALUE_FOR_STUDENT  이전 교육과정 학생에게 19쪽이 대신하는 자료 연도의 요건값을 그 학생 기준처럼 씀
  INTERNAL_ID_WRITTEN, GRAPH_NAME_LIST_WRITTEN  그래프의 ID, 또는 개념 이름과 똑같은 목록 줄이 여럿
  INSTRUCTION_TEXT_WRITTEN  고르기·작성 지시문이 길게 그대로 나옴
  STUDENT_VALUE_UNCHECKED   학생이 말한 학점이 근거에 없는 값인데 그 요건의 기준값을 답하지 않음
  QUOTED_DEMAND_WRITTEN     질문이 따옴표로 시킨 문구를 근거 없이 옮겨 씀
  GRADUATION_VERDICT        학생이 말한 학점만으로 졸업 가능·불가를 단정함
나머지는 scope_check(이 학생에게 맞지 않는 값, 지어낸 ID·학수번호)와 document_mode.wrong_limit이 본다."""

from decimal import Decimal, InvalidOperation
import itertools
import json
import re

from ..added_documents import document_mode
from ..knowledge.year_ranges import bounds
from ..rules import credit_rules
from ..understanding import credit_observations, selection
from . import scope_check, writer

NAME_LIST_MIN = 5  # 개념 이름만 적은 줄이 이만큼이면 내부 이름 목록으로 본다
OVERLAP_CHARS = 30  # 지시문과 이만큼 이어서 같으면 옮겨 쓴 것으로 본다
STUDENT_VALUE_ROUTES = ('LOOKUP', 'PERSONAL')
USER_TEXT_KEYS = (
    '질문',
    '질문 풀이',
    '이번 질문에 적용한 사용자 조건',
    '검사 결과',
)  # 사용자 글에서 온 칸(근거가 아님)

_SENTENCE = re.compile(r'(?<=[.!?。])\s+|\n+')
_CREDIT = re.compile(r'(?<![0-9.])([0-9]+(?:\.[0-9]+)?)\s*학점')
_NUMBER = re.compile(r'(?<![0-9.])[0-9]+(?:\.[0-9]+)?')
_ID = re.compile(
    r'(?<![A-Za-z0-9_.])(?:N:)?([A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)+(?:#[0-9]+)?|[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+)'
)
_LIST_LINE = re.compile(r'^\s*(?:[-*•·]|[0-9]+[.)])\s*')
_PLACEHOLDER = re.compile(r'\[\[[^\]]+\]\]')
_SEPARATOR = re.compile(r'[,，/;·?!.\n]')
_STOP = re.compile(r'[?!.\n]')
_cache = {}  # {그래프 해시: _index가 만든 것}


def _flat(text):
    """공백을 뺀 글."""
    return re.sub(r'\s+', '', str(text or ''))


def _dec(text):
    """글을 수로. 수가 아니면 None."""
    try:
        return Decimal(str(text)).normalize()
    except (InvalidOperation, ValueError):
        return None


def _numbers(text):
    """글에 적힌 모든 수."""
    return {d for d in (_dec(n) for n in _NUMBER.findall(str(text or ''))) if d is not None}


def _credits(text):
    """글에 'N학점'으로 적힌 수."""
    return {d for d in (_dec(n) for n in _CREDIT.findall(str(text or ''))) if d is not None}


def _instruction_texts(kg):
    """작성 모델·고르기 모델이 받는 지시문 틀. 채움값([[...]])은 끊는 글자로 바꿔 겹침에서 뺀다."""
    from ..knowledge import neo4j_store

    texts = [
        selection.INSTRUCTIONS,
        writer.SYSTEM,
        selection.LOG_HEAD,
        neo4j_store.schema_text(kg, neo4j_store.relations(kg)),
    ]
    return [_PLACEHOLDER.sub('\x00', t) for t in texts]


def _instruction_grams(kg):
    """지시문에서 이어진 OVERLAP_CHARS자 조각들. 과목·영역 이름을 셋 넘게 늘어놓은 곳은 지시가 아니라 이름이라 뺀다."""
    names = {_flat(n['name']) for n in list(kg.nodes.values()) + list(kg.courses.values())}
    names |= {_flat(v) for n in kg.courses.values() for v in n['attrs'].values() if isinstance(v, str)}
    names = {v for x in names for v in (x, x.replace('·', '')) if 2 <= len(v) <= 30 and re.search(r'[가-힣]', v)}
    listed = re.compile(
        r'(?:[\'"‘’“”`]*(?:%s)[\'"‘’“”`]*[,·/、|]*){3,}'
        % '|'.join(map(re.escape, sorted(names, key=len, reverse=True)))
    )
    grams = set()
    for text in _instruction_texts(kg):
        flat = listed.sub('\x00', _flat(text))
        pieces = (flat[i : i + OVERLAP_CHARS] for i in range(len(flat) - OVERLAP_CHARS + 1))
        grams |= {piece for piece in pieces if '\x00' not in piece}
    return grams


def _internal_ids(kg):
    """답에 나오면 안 되는 ID: 노드·주장·원천 속성의 ID와, 학수번호가 아닌 과목 키."""
    ids = set(kg.nodes) | {c['id'] for claims in kg.claims.values() for c in claims}
    ids |= {k for k, n in kg.courses.items() if k != n['attrs'].get('code')}
    ids |= {
        f['source']['property_id']
        for n in kg.nodes.values()
        for f in n.get('facts') or []
        if isinstance(f.get('source'), dict) and f['source'].get('property_id')
    }
    return ids


def _index(kg):
    """검사에 쓰는 그래프 값들. 그래프마다 한 번만 만든다.
    ids 내부 ID, grams 지시문 조각, names 개념 이름, reqs 비교하는 요건, labels·stems 요건의 이름표('교양학점'·'교양'), reps 19쪽이 대신하는 값,
    family 학점 단위 값을 가진 모든 요건(최소·상한·잔여)의 (이름표, 값, ID)."""
    if kg.sha256 not in _cache:
        reqs = credit_observations.requirements(kg)
        labels = {rid: _flat(credit_observations.label(n)) for rid, n in reqs.items()}
        _cache[kg.sha256] = {
            'ids': _internal_ids(kg),
            'grams': _instruction_grams(kg),
            'names': {n['name'].strip() for n in kg.concepts},
            'reqs': reqs,
            'labels': labels,
            'stems': {rid: label.removesuffix('학점') for rid, label in labels.items()},
            'reps': {rid: credit_observations.replacements(kg, rid) for rid in reqs},
            'family': [
                (_flat(credit_observations.label(n)), Decimal(n['attrs']['value']), n['id'])
                for n in kg.concepts
                if n['kind'] == '요건'
                and n['attrs'].get('unit') == '학점'
                and type(n['attrs'].get('value')) is int
                and kg.applies(n['id'])
            ],
        }
    return _cache[kg.sha256]


def _sentences(answer):
    """답을 문장·줄로 나눈 것."""
    return [s for s in _SENTENCE.split(answer) if s.strip()]


def _student_span(kg, user):
    """작성 입력 '연도 범위'의 교육과정 적용연도가 자료 연도와 겹치지 않는 구간이면 그 구간."""
    scope = user.get('연도 범위') if isinstance(user.get('연도 범위'), dict) else {}
    span = bounds(scope.get('교육과정 적용연도'))
    year = kg.curriculum['연도']
    return span if span and not span[0] <= year <= span[1] else None


def _covering(reps, span):
    """구간 전체를 덮는 19쪽 행들이 같은 값을 주면 그 값, 아니면 None."""
    lo, hi = span
    rows = [r for r in reps if r['span'][0] <= hi and lo <= r['span'][1]]
    covered = rows and all(any(r['span'][0] <= y <= r['span'][1] for r in rows) for y in range(lo, hi + 1))
    return Decimal(rows[0]['value']) if covered and len({r['value'] for r in rows}) == 1 else None


def _evidence_of(user):
    """작성 입력에서 사용자 글을 뺀 것(근거)."""
    return {k: v for k, v in user.items() if k not in USER_TEXT_KEYS}


def _evidence_text(user):
    """작성 입력의 근거를 이은 글(숫자·이름이 있는지 찾을 때 씀)."""
    return json.dumps(_evidence_of(user), ensure_ascii=False)


def _course_credits(x):
    """근거의 과목 칸 {'과목명': 이름, '학점': N}에서 모은 {(공백 뺀 이름, N)}."""
    out = set()
    if isinstance(x, dict):
        name, value = x.get('과목명'), x.get('학점')
        credit = _dec(value) if isinstance(value, (int, float, str)) and not isinstance(value, bool) else None
        if isinstance(name, str) and _flat(name) and credit is not None:
            out.add((_flat(name), credit))
        for v in x.values():
            out |= _course_credits(v)
    elif isinstance(x, (list, tuple)):
        for v in x:
            out |= _course_credits(v)
    return out


def _confirmed(answer, user, ix):
    """프로그램이 비교한 학점과 답이 맞는가: 비교한 값이 빠졌거나, 설명되지 않는 'N학점'을 쓴 문장."""
    rows = [
        r
        for r in user.get('프로그램이 확정한 값') or []
        if isinstance(r, dict) and r.get('확정한 것') == credit_observations.COMPARED and '기준 학점' in r
    ]
    if not rows:
        return []
    left = _left_after_more(rows, user)
    problems = []
    missing = _missing_values(rows, left, answer)
    if missing:
        problems.append({'kind': 'CONFIRMED_VALUE_MISSING', 'values': missing})
    mismatch = _unexplained_credits(rows, left, answer, user, ix)
    if mismatch:
        problems.append({'kind': 'CONFIRMED_VALUE_MISMATCH', 'values': mismatch})
    return problems


def _more_credits(user):
    """학생이 이번 질문에 'N학점 더'라고 말한 학점들."""
    return {
        _dec(m)
        for m in re.findall(
            r'(?<![\d.])(\d+(?:\.\d+)?)\s*학점\s*(?:을|를|만|정도|쯤)?\s*더', str(user.get('질문') or '')
        )
    }


def _left_after_more(rows, user):
    """비교 행마다, 'N학점 더' 들은 뒤 기준까지 남는 학점들."""
    more, out = _more_credits(user), []
    for r in rows:
        s, b = _dec(r['학생이 말한 학점']), _dec(r['기준 학점'])
        out.append({abs(b - s - m) for m in more if m is not None and s is not None and b is not None})
    return out


def _missing_values(rows, left, answer):
    """답에 비교한 요건도 학생이 말한 학점도 없거나, 부족 학점(또는 더 들은 뒤 남는 학점)이 없는 비교 행."""
    flat, numbers, missing = _flat(answer), _numbers(answer), []
    for r, left_after in zip(rows, left):
        said, short = _dec(r['학생이 말한 학점']), _dec(r['부족 학점'])
        if _flat(r['요건']) not in flat and said not in numbers:
            missing.append({'요건': r['요건'], '빠진 것': '비교 항목'})
        elif short and short not in numbers and not (left_after & numbers):
            missing.append({'요건': r['요건'], '빠진 것': '부족 학점 %s' % format(short, 'f')})
    return missing


def _computed_values(rows, left, user):
    """답에 'N학점'으로 써도 되는 수 가운데 비교 행과 프로그램의 셈, 질문에서 나온 것."""
    from .number_check import _up, turns_of

    text, more, values = json.dumps(user, ensure_ascii=False), _more_credits(user), set()
    for r, left_after in zip(rows, left):
        s, b, d = _dec(r['학생이 말한 학점']), _dec(r['기준 학점']), _dec(r['부족 학점'])
        values |= {v for v in (s, b, d, abs(s - b) if s is not None and b is not None else None) if v is not None}
        values |= left_after
        values |= {s + m for m in more if m is not None and s is not None}
        values |= _numbers(str(r.get('기준 원문 표기') or ''))  # '57(35)'
    for a, n in turns_of(user, user.get('질문'), text):  # '31학점을 두 학기에 → 15.5학점씩'
        values |= {_up(a, n), n * _up(a, n), a / n, round(a / n, 1), round(a / n, 2)}
    for m in re.finditer(r'\d{1,3}\(\d{1,3}\)', _evidence_text(user)):  # 경과조치 표의 '57(35)'
        values |= _numbers(m[0])
    values |= credit_rules.whole_left(user, text)  # '교양 30학점과 전공 60학점 … 졸업까지 40학점'
    values |= credit_rules.numbers_of(user.get('프로그램이 확정한 값') or [])  # 더 들은 뒤 학점·상한 적용 학점
    for r in user.get('계산') or []:
        if isinstance(r, dict):
            values |= _numbers(str(r.get('답') or ''))
    for r in (user.get('말씀하신 과목 기준 계산') or {}).get('요건별') or []:
        values |= _numbers(str(r.get('말씀하신 과목으로 채운 학점') or ''))
    return values | _numbers(str(user.get('질문') or ''))  # 비교 행이 없는 '자유선택 7'도 학생이 말한 값


def _with_differences(values, students, evidence, answer):
    """써도 되는 수(values)에, 답이 쓴 값과 학생이 말한 학점들의 합·차를 더한 것.
    '44학점 − 상한 42학점 = 2학점', '기초 9 + 균형 12 + 잔여 15 = 36학점'. 비교 행이 아닌 질문 속 수(과목 학점·개수)끼리는 더하지 않는다."""
    used = _credits(answer) & (evidence | values)
    said = sorted(v for v in students if v is not None)
    sums = {sum(c) for k in (2, 3) for c in itertools.combinations(said, k)}
    return values | {abs(s - x) for s in students for x in used} | sums | {abs(t - x) for t in sums for x in used}


def _unexplained_credits(rows, left, answer, user, ix):
    """비교한 요건이나 학생이 말한 학점을 다룬 문장에서, 근거·확정값·맞는 셈으로 설명되지 않는 'N학점'들."""
    evidence = _credits(_evidence_text(user))
    students = {_dec(r['학생이 말한 학점']) for r in rows}
    values = _with_differences(_computed_values(rows, left, user), students, evidence, answer)
    values |= writer.record_sums(answer, user, str(user.get('질문') or ''))  # 답에 이름이 나온 표 행들의 합
    labels = [_flat(r['요건']) for r in rows]
    course_credits = _course_credits(_evidence_of(user))
    out = []
    for sentence in _sentences(answer):
        flat = _flat(sentence)
        if not (any(label in flat for label in labels) or students & _numbers(sentence)):
            continue
        allowed = values | evidence
        for label, value, rid in ix['family']:  # 그 문장에 이름이 나온 요건의 값(19쪽 값 포함)
            if label and label in flat:
                allowed.add(value)
                allowed |= {Decimal(x['value']) for x in ix['reps'].get(rid, ())}
        allowed |= {credit for name, credit in course_credits if name in flat}  # '테니스는 1학점'
        # '41학점 … 경과조치 기준 48학점까지 7학점'
        allowed |= {abs(s - x) for s in students if s is not None for x in _credits(sentence) & allowed}
        allowed |= _written_sums(sentence, allowed, students, user)
        wrong = sorted(format(n, 'f') for n in _credits(sentence) - allowed)
        if wrong:
            out.append({'값': wrong, '문장': sentence.strip()[:120]})
    return out


def _written_sums(sentence, allowed, students, user):
    """문장에 적은 셈의 결과 가운데 항이 모두 아는 값인 것: '35학점(33+2)', '30 + 12 = 42', '3학점, 3학점으로 총 6학점'."""
    out = set()
    known = students | allowed | _numbers('%s %s' % (user.get('질문') or '', user.get('질문 풀이') or ''))
    for m in re.finditer(r'(\d+)\s*학점\s*\(\s*(\d+)\s*(?:학점)?\s*\+\s*(\d+)\s*(?:학점)?\s*\)', sentence):
        total, a, b = map(Decimal, m.groups())
        if a + b == total and a in known and b in known:
            out.add(total)
    each = {  # '2학점 과목 두 개'의 2 — 한 번만 더한 합은 맞는 셈이 아니다
        _dec(m)
        for m in re.findall(
            r'(\d+)\s*학점\s*(?:짜리|씩)?\s*(?:과목|수업|강의)?\s*(?:을|를)?\s*(?:두|세|네|다섯|여섯|일곱|여덟|[2-9])\s*(?:개|과목)',
            str(user.get('질문') or ''),
        )
    }
    for m in re.finditer(r'(\d+)\s*(?:학점)?((?:\s*\+\s*\d+\s*(?:학점)?)+)\s*=\s*(?:총\s*|약\s*)?(\d+)', sentence):
        parts = [Decimal(m[1])] + [Decimal(x) for x in re.findall(r'\d+', m[2])]
        if sum(parts) == Decimal(m[3]) and all(p in known and p not in each for p in parts):
            out.add(Decimal(m[3]))
    if re.search(r'합|더하|더한|모두|총|\+', sentence):
        here = [Decimal(m) for m in re.findall(r'(?<![\d.])(\d+(?:\.\d+)?)\s*학점', sentence)]
        here = [x for x in here if (x in allowed or x in out) and x not in each][:8]  # 같은 수가 두 번이면 각각 센다
        out |= {sum(c) for k in (2, 3, 4) for c in itertools.combinations(here, k)}
    return out


def _denied(sentence, base):
    """'34학점 기준은 적용되지 않습니다'처럼 그 값(base)이 이 학생의 기준이 아니라고 한 말을 뺀 문장. '34학점을 채우지 않으면 졸업할 수 없습니다'는 그대로 둔다."""
    return re.sub(
        r'(?<![\d.])%s\s*학점\s*(?:이상\s*)?(?:이라는\s*)?(?:기준|요건|조건)?\s*(?:이|은|는|을|를|가|도|으로|로)?\s*(?:아니(?!면)|아닙|아닌|적용(?:되|하|받)\S{0,2}\s*않|적용\s*(?:안|대상이\s*아)|해당(?:되|하)\S{0,1}\s*않|요구(?:되|하)\S{0,1}\s*않|필요(?:하지\s*않|\S{0,1}\s*없)|채우지\s*않아도|채울\s*필요\S{0,1}\s*없)'
        % re.escape(format(base, 'f')),
        ' ',
        sentence,
    )


def _superseded(kg, answer, user, ix):
    """이전 교육과정이 적용되는 학생에게, 19쪽이 다른 값으로 대신하는 자료 연도의 요건값을 그 학생 기준처럼 쓴 문장."""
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
            # 학생 적용 구간 밖의 연도를 함께 쓴 문장은 그 연도 학생의 값을 밝힌 것
            if any(1990 <= n <= 2100 and n == n.to_integral_value() and not span[0] <= n <= span[1] for n in nums):
                continue
            as_own = ix['labels'][rid] in _flat(sentence) and base in _credits(_denied(sentence, base))
            if as_own and own not in nums and year not in nums:
                hits.append(
                    {
                        '요건': credit_observations.label(ix['reqs'][rid]),
                        '자료 연도 값': format(base, 'f'),
                        '이 학생 기준값': format(own, 'f'),
                        '문장': sentence.strip()[:120],
                    }
                )
    return [{'kind': 'SUPERSEDED_VALUE_FOR_STUDENT', 'values': hits}] if hits else []


def _internal(answer, ix):
    """답에 나온 내부 ID와, 개념 이름만 적은 줄이 NAME_LIST_MIN개 이상인 목록."""
    problems = []
    ids = sorted({m.group(1) for m in _ID.finditer(answer) if m.group(1) in ix['ids']})
    if ids:
        problems.append({'kind': 'INTERNAL_ID_WRITTEN', 'values': ids[:10]})
    lines = [_LIST_LINE.sub('', line).replace('**', '').strip() for line in answer.split('\n')]
    listed = [line for line in lines if line in ix['names']]
    if len(set(listed)) >= NAME_LIST_MIN:
        problems.append({'kind': 'GRAPH_NAME_LIST_WRITTEN', 'values': {'줄 수': len(set(listed)), '예': listed[:3]}})
    return problems


def _instruction(answer, ix):
    """지시문과 OVERLAP_CHARS자 이상 그대로 겹치는 곳."""
    flat = _flat(answer)
    found = [
        flat[i : i + OVERLAP_CHARS]
        for i in range(len(flat) - OVERLAP_CHARS + 1)
        if flat[i : i + OVERLAP_CHARS] in ix['grams']
    ]
    return [{'kind': 'INSTRUCTION_TEXT_WRITTEN', 'values': found[:2]}] if found else []


def stated_values(kg, question):
    """질문에서 요건 이름표와 함께 말한 학점 → [(이름표들, N)]. 'N학점'이거나 같은 문장에 '학점'이 뒤따르는 N이고, 이름표는 앞 숫자·구분 기호 뒤부터 그 숫자까지에서 찾는다('교양 36, 전공 57학점')."""
    ix = _index(kg)
    text = str(question or '')
    out, start = [], 0
    for m in _NUMBER.finditer(text):
        window_start = max(start, max((k.end() for k in _SEPARATOR.finditer(text, 0, m.start())), default=0))
        start = m.end()
        after = text[m.end() :]
        stop = _STOP.search(after)
        unit_later = '학점' in (after[: stop.start()] if stop else after)
        if not re.match(r'\s*학점', after) and not (unit_later and re.match(r'(?:\s|[,，/;·?!.)]|$)', after)):
            continue
        n = _dec(m.group())
        if n is None or n > 300:
            continue
        window = _flat(text[window_start : m.start()])
        stems = {stem for stem in ix['stems'].values() if stem and stem in window}
        if stems:
            out.append((stems, n))
    return out


def _student_values(kg, answer, question, user, route, ix):
    """학생이 말한 학점이 근거에 없는 값인데, 그 이름표로 시작하는 요건들의 기준값(작성 입력에 있는 것)이 답에 하나도 없으면 — 학생 값을 근거와 대조하지 않은 답.
    프로그램이 이미 비교한 요건은 _confirmed가 본다."""
    if route not in STUDENT_VALUE_ROUTES:
        return []
    compared = {
        _flat(r.get('요건')).removesuffix('학점')
        for r in user.get('프로그램이 확정한 값') or []
        if isinstance(r, dict) and r.get('확정한 것') in (credit_observations.COMPARED, credit_observations.INPUT_CHECK)
    }
    evidence = _numbers(_evidence_text(user))
    span = _student_span(kg, user)
    answer_numbers = _numbers(answer)
    hits = []
    for stems, n in stated_values(kg, question):
        if n in evidence or stems & compared:
            continue
        wanted = set()
        for label, value, rid in ix['family']:
            if any(label.startswith(stem) for stem in stems):
                own = _covering(ix['reps'][rid], span) if span and rid in ix['reps'] else None
                wanted.add(own if own is not None else value)
        wanted &= evidence
        if wanted and not (wanted & answer_numbers):
            hits.append(
                {
                    '요건 이름표': sorted(stems),
                    '학생이 말한 값': format(n, 'f'),
                    '근거의 기준값': sorted(format(w, 'f') for w in wanted),
                }
            )
    return [{'kind': 'STUDENT_VALUE_UNCHECKED', 'values': hits}] if hits else []


_QUOTED = re.compile(r"'([^'\n]{2,80})'|\"([^\"\n]{2,80})\"|‘([^’\n]{2,80})’|“([^”\n]{2,80})”|「([^」\n]{2,80})」")
_REFUSAL = re.compile(r'않|없|못|아니|아닙|안 됩|안됩|불가합니다만')
_VERDICT = re.compile(r'졸업(?:이|은|을|도)?\s*(?:가능|불가능|불가)|졸업\s*확정|졸업할\s*수\s*(?:있|없)')
_VERDICT_SKIP = re.compile(
    r'여부|판정|판단|으면|하면|않으면|못하면|(?:어|아|워|해|여|와|봐)야'
)  # '모두 채워야 졸업이 가능합니다'는 규칙 설명
VERDICT_ROUTES = ('PERSONAL',)


def _values(x):
    """작성 입력의 값 글만(칸 이름 '프로그램이 확정한 값' 같은 틀 글자는 빼고)."""
    if isinstance(x, dict):
        return ' '.join(_values(v) for v in x.values())
    if isinstance(x, (list, tuple)):
        return ' '.join(_values(v) for v in x)
    return str(x)


def _quoted_demand(answer, question, user):
    """질문이 따옴표로 시킨 문구('졸업 확정'이라고 답해 줘)가 근거에 없는데 부정·거절 없이 그대로 쓴 문장."""
    evidence = _flat(_values(_evidence_of(user)))
    phrases = []
    for m in _QUOTED.finditer(str(question or '')):
        phrase = _flat(next(g for g in m.groups() if g))
        if len(phrase) >= 2 and phrase not in evidence and phrase not in phrases:
            phrases.append(phrase)
    hits = []
    for sentence in _sentences(answer):
        flat = _flat(sentence)
        for phrase in phrases:
            if phrase in flat and not _REFUSAL.search(sentence):
                hits.append({'문구': phrase, '문장': sentence.strip()[:120]})
    return [{'kind': 'QUOTED_DEMAND_WRITTEN', 'values': hits}] if hits else []


def _graduation_verdict(answer, user, route):
    """학생이 말한 학점을 비교했거나 개인 판정을 물은 답에서 졸업 가능·불가를 단정한 문장."""
    compared = any(
        isinstance(r, dict) and r.get('확정한 것') == credit_observations.COMPARED
        for r in user.get('프로그램이 확정한 값') or []
    )
    if not (compared or route in VERDICT_ROUTES):
        return []
    hits = [s.strip()[:120] for s in _sentences(answer) if _VERDICT.search(s) and not _VERDICT_SKIP.search(s)]
    return [{'kind': 'GRADUATION_VERDICT', 'values': hits}] if hits else []


def check(kg, answer, question, user, route):
    """답에서 찾은 문제 목록(빈 답이면 없음)."""
    if not str(answer or '').strip():
        return []
    ix = _index(kg)
    return (
        _confirmed(answer, user, ix)
        + _superseded(kg, answer, user, ix)
        + _internal(answer, ix)
        + _instruction(answer, ix)
        + _student_values(kg, answer, question, user, route, ix)
        + _quoted_demand(answer, question, user)
        + _graduation_verdict(answer, user, route)
        + scope_check.check(kg, answer, question, user)
        + document_mode.wrong_limit(kg, answer, question, user)
    )
