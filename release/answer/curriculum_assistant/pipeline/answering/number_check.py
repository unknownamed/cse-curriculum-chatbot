"""writer.check가 '근거에 없는 숫자'로 잡은 수 가운데, 작성 입력의 값으로 맞게 셈한 결과를 풀어 준다(모델 없음).

allow()가 문제 목록을 받아 맞는 수를 뺀 목록을 돌려주며, stages/answer.py가 부른다. 인정하는 것:
  적은 식     답을 쓰기 전에 적은 줄('쓸 값과 계산')이나 답의 식. 항이 모두 아는 수(또는 앞 식의 결과)이고 셈이 맞을 때 그 결과
  답 안의 셈  답에 함께 적힌 근거 수 둘의 곱·몫·백분율(적은 자릿수로 반올림)과 과목 수·학기 수의 올림
  해 합계     답에 적힌 연도까지·부터의 '학기별' 학점 합
  학기당      학생이 말한 학점을 말한 학기 수로 나눈 값
  그 밖       '절반'·'3분의 2', 빠진 과목 수, 말한 학점의 합과 졸업까지 남는 학점
항이 근거에 없거나 셈이 틀리면 그대로 문제로 둔다."""

import collections
import json
import re
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_DOWN, ROUND_HALF_UP
from itertools import combinations, permutations

from ..graduation import transcript_context
from ..rules import credit_rules

KIND = 'NUMBER_NOT_IN_EVIDENCE'
NUM = re.compile(r'\d+(?:\.\d+)?')
UNIT = r'\s*(?:학점|과목|개|시수|시간|점|주|회|명|학기|%)?\s*'
EXPR = re.compile(
    r'(\d+(?:\.\d+)?)'
    + UNIT
    + r'((?:[+\-−×x*÷/]\s*\d+(?:\.\d+)?'
    + UNIT
    + r')+)(?:=|≒|≈)\s*(?:약\s*|총\s*)?(\d+(?:\.\d+)?)'
)
SKIP = re.compile(
    r'(?:19|20)\d\d(?:\s*-\s*\d)?\s*(?:학년도|년도|년|학번|학기)|(?<![\d.가-힣A-Za-z])[가-힣A-Za-z][가-힣A-Za-z0-9·Ⅰ-Ⅹ]+|[가-힣]+'
)  # 식에 낀 연도·이름(붙은 숫자까지)·단위
TERM = re.compile(r'([+\-−×x*÷/])\s*(\d+(?:\.\d+)?)')
SKIP_YEAR = re.compile(
    r'(?:19|20)?\d\d\s*(?:학번|학년도|년도|년)|\d\s*학년|(?<![\d.])[12]\s*학기(?!\s*(?:동안|만|안|남))'
)
KOR = {'한': 1, '두': 2, '세': 3, '네': 4, '다섯': 5, '여섯': 6, '일곱': 7, '여덟': 8, '아홉': 9, '열': 10}
_KOR_WORDS = '|'.join(sorted(KOR, key=len, reverse=True))


def _count(word):
    """'두' → 2, '12' → 12."""
    return Decimal(KOR[word]) if word in KOR else Decimal(word)


def _decimals(text):
    """글에 적힌 모든 수."""
    return {Decimal(n) for n in NUM.findall(text)}


def _has(problems):
    """근거에 없는 숫자 문제가 있는가."""
    return any(p.get('kind') == KIND for p in problems)


def _without(problems, fine):
    """근거에 없는 숫자 문제에서 fine(수)이 참인 것을 뺀 목록. 남은 수가 없으면 그 문제도 뺀다."""
    out = [dict(p, values=[v for v in p['values'] if not fine(v)]) if p.get('kind') == KIND else p for p in problems]
    return [p for p in out if p.get('kind') != KIND or p['values']]


def _with_unit(v, units, answer):
    """답에서 그 수 뒤에 단위(units)가 붙어 있는가."""
    return re.search(r'(?<![\d.])' + re.escape(v) + units, answer)


def _same(value, shown):
    """value를 shown이 적힌 자릿수로 반올림(소수면 버림도 — '57 ÷ 18 = 3.16')하면 같은가."""
    d = Decimal(shown)
    step = Decimal(1).scaleb(d.as_tuple().exponent)
    try:
        return value.quantize(step, ROUND_HALF_UP) == d or '.' in shown and value.quantize(step, ROUND_DOWN) == d
    except InvalidOperation:
        return False  # 자릿수가 28을 넘는 수(되풀이해 쓴 소수)는 근거 없는 수로 둔다


def _up(a, b):
    """올림(남은 학점 ÷ 한 과목 학점 → 과목 수). Decimal의 //는 0 쪽으로 자르므로 -(-a // b)는 올림이 아니다."""
    return (a / b).to_integral_value(ROUND_CEILING)


def written(lines, known):
    """적은 줄들에서 항이 모두 아는 수이고 셈이 맞는 식의 결과들."""
    ok, text = set(), '\n'.join(str(x) for x in lines or [])
    known = known | {Decimal(100)}  # 백분율의 100
    # 괄호 속 설명과 이름을 지운 글에서도 찾는다: '34학점 - 2학점(면제분) = 32학점', '2025년(24학점) + 2026년(27학점) = 51학점'
    text += ''.join('\n' + SKIP.sub(' ', re.sub(cut, ' ', text)) for cut in (r'\([^()\n]*\)', r'[()]'))
    for _ in range(3):  # 앞 식의 결과를 쓰는 식까지
        before = len(ok)
        for first, rest, shown in EXPR.findall(text):
            terms = [(op, Decimal(n)) for op, n in TERM.findall(rest)]
            if any(n not in known and n not in ok for n in [Decimal(first)] + [n for _op, n in terms]):
                continue
            groups = _groups(Decimal(first), terms)
            if groups is None or not _same(sum(groups), shown):
                continue
            ok.add(Decimal(shown))
            if len(groups) == 1 and any(op in '÷/' for op, _n in terms) and groups[0] < 100:
                ok.add(_up(groups[0], Decimal(1)))  # '88 ÷ 3 = 29.3, 올림하면 30과목'
        if len(ok) == before:
            break
    return ok


def _groups(first, terms):
    """식을 더할 덩어리들로: 곱·몫을 먼저 셈하고 합·차는 부호를 붙여 남긴다. 0으로 나누면 None."""
    groups = [first]
    for op, n in terms:
        if op in '×x*':
            groups[-1] *= n
        elif op in '÷/':
            if not n:
                return None
            groups[-1] /= n
        else:
            groups.append(-n if op in '-−' else n)
    return groups


def _years(answer, table):
    """답에 적힌 연도마다 그해부터·그해까지의 '학기별' 학점 합."""
    terms = table.get('학기별') if isinstance(table, dict) else None
    per_year = collections.Counter()
    for k, v in terms.items() if isinstance(terms, dict) else ():
        year = re.match(r'(\d{4})', str(k))
        credits = re.search(r'(\d+(?:\.\d+)?)\s*학점', json.dumps(v, ensure_ascii=False))
        if year and credits:
            per_year[int(year[1])] += Decimal(credits[1])
    said = {int(x) for x in re.findall(r'(?<!\d)(?:19|20)\d\d(?!\d)', answer)} & set(per_year)
    since = {sum(c for y, c in per_year.items() if y >= year) for year in said}
    until = {sum(c for y, c in per_year.items() if y <= year) for year in said}
    return since | until


def _confirmed_values(user, key):
    """'프로그램이 확정한 값' 행들의 그 칸 수."""
    return {
        Decimal(str(r[key]))
        for r in (user or {}).get('프로그램이 확정한 값') or []
        if isinstance(r, dict) and re.fullmatch(r'\d+(?:\.\d+)?', str(r.get(key) or ''))
    }


def turns_of(user, q, src):
    """'28학점을 3학기에 나눠 들으면?' → (모자란 학점, 질문이 말한 학기 수·과목 학점)의 짝들."""
    question = SKIP_YEAR.sub(' ', str(q or ''))
    divisors = {
        _count(x)
        for x in re.findall(
            r'(?<![\d.])(\d{1,2}|' + _KOR_WORDS + r')\s*(?:학점\s*(?:짜리|씩|과목|수업)|(?:개\s*)?학기|과목|개|번)',
            question,
        )
    }
    divisors |= _decimals(question) - _confirmed_values(
        user, '학생이 말한 학점'
    )  # 들었다고 말한 학점은 나누는 수가 아님
    short = _confirmed_values(user, '부족 학점') | credit_rules.whole_left(user, src)
    return {(a, n) for a in short for n in divisors if 1 < n <= 30 and a > n}


def _plain(problems, answer, question, user):
    """이수 내역이 없는 대화에서 학생이 말한 수로 맞게 셈한 값을 뺀 목록: 답에 적은 식의 결과, 과목 수·학기 수·백분율로 적은 몫, 질문이 말한 'N학점 과목 몇 개'의 곱."""
    q = str(question or '')
    src = json.dumps(user, ensure_ascii=False) + ' ' + q
    asked = _decimals(SKIP_YEAR.sub(' ', q)) | {
        _count(x) for x in re.findall(r'(' + _KOR_WORDS + r')\s*(?:학기|과목|개|번)', q)
    }
    said, short = _confirmed_values(user, '학생이 말한 학점'), _confirmed_values(user, '부족 학점')
    if not asked and not said:
        return problems
    rows = said | short | _confirmed_values(user, '기준 학점') | _confirmed_values(user, '학생이 말한 학점의 합')
    known = _decimals(src) | asked | rows
    ok = written([answer], known)
    ok |= {
        Decimal(a) * _count(b)
        for a, b in re.findall(r'(\d+)\s*학점\s*(?:짜리|씩)?[^\d.?!]{0,8}?(' + _KOR_WORDS + r'|\d+)\s*(?:개|과목)', q)
    }
    # 겹치지 않는 구분끼리 더한 값(전공 60과 그중 전필 15는 더하지 않음)과 졸업까지 남는 학점(130 − 말한 학점 전부)
    ok |= {sum(c) for k in (2, 3) for c in combinations(sorted(credit_rules.said_apart(user).values()), k)}
    ok |= short | credit_rules.whole_left(user, src)
    turns = turns_of(user, q, src)
    wrote = _decimals(answer)
    for (
        a,
        n,
    ) in turns:  # 모자란 학점을 나눈 과목 수·학점은 올림만(28 ÷ 3 → 10과목). 버린 값은 올린 값을 함께 적었을 때만
        low, up = (a // n), _up(a, n)
        ok |= {up, n * up, abs(n * up - a)}
        if up in wrote:
            ok |= {low, n * low, abs(a - n * low)}
    pool = {n for n in (wrote & known) | asked | rows if 0 < n < 1000}

    def fine(v):
        d = Decimal(v)
        if d in ok or '.' in v and any(_same(a / n, v) for a, n in turns):
            return True
        percent = _with_unit(v, r'\s*(?:%|퍼센트|프로)', answer)
        unit = _with_unit(v, r'\s*(?:과목|학기|번|개)', answer)
        return any(
            (percent and _same(n / m * 100, v))
            or (unit and 1 < m < 20 and (n / m == d or d == d.to_integral_value() and _up(n, m) == d))
            for n, m in permutations(pool, 2)
            if n != d and m != d
        )

    return _without(problems, fine)


_PART = r'(?:절반|(?<![가-힣])반(?=\s|은|을|이|도|의|\(|$)|(\d)\s*분의\s*(\d))'


def _share(problems, answer, question, user):
    """'절반인 65학점'·'3분의 2'처럼 근거 수의 일부를 맞게 적은 수와, 그 수와 답에 적은 근거 수의 차이('절반인 65학점보다 35학점 부족')를 뺀 목록."""
    if not _has(problems) or not re.search(_PART, answer):
        return problems
    known, ok = _decimals(json.dumps(user, ensure_ascii=False) + ' ' + str(question or '')), set()
    said = re.findall(_PART + r'[^\d.!?\n]{0,16}(\d+(?:\.\d+)?)(?!\s*분의)', answer)
    said += [
        (whole, part, v)
        for v, whole, part in re.findall(r'(?<![\d.])(\d+(?:\.\d+)?)\s*학점\S{0,3}\s*(?:\S{1,6}\s*)?' + _PART, answer)
    ]
    for whole, part, v in said:  # '3분의 2' → whole 3, part 2
        ratio = Decimal(part) / Decimal(whole) if whole and int(whole) else Decimal(1) / 2
        if any(_same(n * ratio, v) for n in known if n >= 6):
            ok.add(Decimal(v))
    if not ok:
        return problems
    ok |= {abs(h - v) for h in _decimals(answer) & known for v in ok}
    return _without(problems, lambda v: Decimal(v) in ok)


_LACK = r'(?:미이수|이수하지|수강하지|듣지|남[았은는아]|부족|빠[진졌지져]|안\s*들|못\s*들|비어|채우지|기록\S?\s*없|더\s*(?:이수|들|수강|필요|채|남))'
_DID = r'(?:이수(?:했|하셨|하였)|들(?:었|으셨)|수강(?:했|하셨|하였)|채(?:웠|우셨)|완료(?!\s*(?:해야|하셔야|하여야|하려면|하면|하시|할|해\s|하지))|마(?:쳤|치셨)|끝(?:냈|내셨)|통과(?:했|하셨|하였)|(?<![가-힣])(?:땄|따셨))'  # '8과목 이수했고 졸업논문이 남았습니다'의 8은 못 들은 수가 아니다


def _counts(problems, answer, user):
    """'전공필수 8과목 미이수'처럼 판정이 이름으로만 준 빠진 과목·영역의 수를 바르게 센 것을 뺀 목록. 그 목록의 길이와 같고 못 들은 것이라고 적은 수만."""
    rows = (user or {}).get('학생이 넣은 이수 내역 판정')
    rows = rows.get('판정') if isinstance(rows, dict) else None
    if not isinstance(rows, list) or not _has(problems):
        return problems
    sizes = {
        str(len(r[k]))
        for r in rows
        if isinstance(r, dict)
        for k in ('빠진 과목', '빠진 영역')
        if isinstance(r.get(k), list) and r[k]
    }
    return _without(problems, lambda v: str(v) in sizes and _said_missing(str(v), answer))


def _said_missing(v, answer):
    """답이 그 수를 못 들은 과목·영역 수로 적었는가('8과목이 남았습니다', '앞으로 8과목을 이수하셔야 합니다')."""
    for m in re.finditer(r'(?<![\d.])%s\s*(?:개\s*)?(?:과목|영역|개)' % v, answer):
        tail = re.split(r'[.\n\d]', answer[m.end() : m.end() + 24])[0]
        head = re.split(r'[.\n\d]', answer[max(0, m.start() - 20) : m.start()])[-1]
        lack = re.search(_LACK, tail)
        if lack and not re.search(_DID, tail[: lack.start()]):
            return True
        if re.search(_LACK, head) and not re.search(_DID, tail):
            return True
        if re.search(r'앞으로|추가로|아직|더\s', head + tail) and re.match(
            r'\s*(?:을|를)?\s*(?:추가로|더|모두|다)?\s*(?:이수|수강|들으|들어)\S{0,4}\s*(?:합|해야|하셔야|셔야|야\s)',
            tail,
        ):
            return True
    return False


def _per_term(problems, answer, question, user):
    """'전공 78학점을 여섯 학기 동안 고르게 들으면?' → '학기당 13학점': 학생이 말한 학점을 말한 학기 수로 나눈 값(올림·버림도)을 뺀 목록. 학점이 이번 질문에 없으면 질문 풀이에 적힌 것 가운데 다른 근거에도 있는 것만."""
    q = str(question or '')
    terms = {_count(x) for x in re.findall(r'(?<![\d.가-힣])(\d|' + _KOR_WORDS + r')\s*(?:개\s*)?학기', SKIP_YEAR.sub(' ', q))}
    if not terms or not _has(problems) or not re.search(r'학기\s*당|학기\s*마다|한\s*학기|매\s*학기|씩', answer):
        return problems
    credits = {Decimal(n) for n in re.findall(r'(?<![\d.])(\d{2,3})\s*학점', q)}
    if not credits:
        rest = json.dumps({k: v for k, v in (user or {}).items() if k not in ('질문', '질문 풀이')}, ensure_ascii=False)
        read = re.findall(r'(?<![\d.])(\d{2,3})\s*학점', str((user or {}).get('질문 풀이') or ''))
        credits = {Decimal(n) for n in read if re.search(r'(?<![\d.])%s(?![\d.])' % n, rest)}
    shares = [a / n for a in credits for n in terms if n > 1]
    whole = {x for share in shares for x in (_up(share, Decimal(1)), share // 1)}
    return _without(problems, lambda v: Decimal(v) in whole or any(_same(share, v) and '.' in v for share in shares))


def allow(problems, answer, question, user, notes=None):
    """맞게 셈한 수를 뺀 문제 목록. notes: 답을 쓰기 전에 적은 줄."""
    problems = credit_rules.past_line(_counts(problems, answer, user), user)
    problems = _share(transcript_context.quotients(problems, question, user), answer, question, user)
    problems = _per_term(problems, answer, question, user)
    if not _has(problems):
        return problems
    if notes and _by_term_plan(user):
        problems = _from_term_plan(problems, user, question, notes)
    table = (user or {}).get(transcript_context.TABLE_KEY)
    if not table and notes:  # 표를 주고 식을 먼저 적게 한 질문(rules/pace_table.py)
        known = _decimals(json.dumps(user, ensure_ascii=False) + ' ' + str(question or '')) | {Decimal(i) for i in range(1, 9)}
        ok = written(notes, known)
        problems = _without(problems, lambda v: Decimal(v) in ok)
    if not table:
        return _plain(problems, answer, question, user)
    return _from_record(problems, answer, question, user, notes, table)


def _by_term_plan(user):
    """학기별 배분표와 본인 학점의 표를 준 질문인가(rules/pace_table.py)."""
    rows = (user or {}).get('계산')
    return isinstance(rows, list) and any(isinstance(r, dict) and r.get('계산') == '학기별 배분표와 본인 학점' for r in rows)


def _from_term_plan(problems, user, question, notes):
    """적은 줄에서 식 없이 셈한 수: 적은 두 학점의 합·차('17.25 > 15' → 2.25)와 적은 몫의 반올림('20.67' → 20.7)."""
    known = _decimals(json.dumps(user, ensure_ascii=False) + ' ' + str(question or '')) | {Decimal(i) for i in range(1, 9)}
    ok = written(notes, known)
    credits = {Decimal(n) for n in re.findall(r'(\d+(?:\.\d+)?)\s*학점', '\n'.join(str(x) for x in notes))} & (known | ok)
    pairs = {abs(a - b) for a, b in permutations(credits, 2)} | {a + b for a, b in permutations(credits, 2)}
    return _without(problems, lambda v: Decimal(v) in pairs | ok or '.' in v and any(_same(w, v) for w in ok))


def _from_record(problems, answer, question, user, notes, table):
    """이수 내역 표가 든 질문: 적은 식의 결과, 해 합계, 답에 함께 적힌 근거 수 둘의 곱·몫·백분율을 뺀 목록."""
    src = json.dumps(user, ensure_ascii=False) + ' ' + str(question or '')
    known = _decimals(src) | {Decimal(i) for i in (1, 2, 3, 4)}
    known |= {Decimal(v) for k, v in KOR.items() if re.search(k + r'\s*(?:학기|과목|개|번|학점)', src)}
    known.add(Decimal(len(table.get('학기별') or {}) if isinstance(table, dict) else 0))
    ok = written(notes, known) | _years(answer, table)
    body = re.sub(r'(?m)^\s*\d+[.)]\s', ' ', answer)  # 목록 번호는 셈에 쓰지 않음
    have = _decimals(body) & (known | ok)

    def fine(v):
        d = Decimal(v)
        if d in ok:
            return True
        pool = [n for n in have if n != d and 0 < n < 1000]  # 연도는 셈에 쓰지 않음
        # 백분율은 %가 붙은 수만, 정수로 적은 몫은 나누어떨어질 때만('11학점'이 1/9의 11%와 우연히 맞는 것을 피함)
        percent = _with_unit(v, r'\s*(?:%|퍼센트|프로)', answer)
        whole = d == d.to_integral_value()
        rounded_up = whole and _with_unit(v, r'\s*(?:과목|학기|번|개)', answer)
        return any(
            (a / b == d if whole else _same(a / b, v))
            or (percent and _same(a / b * 100, v))
            or a * b == d
            or (rounded_up and 1 < b < 20 and _up(a, b) == d)
            for a, b in permutations(pool, 2)
        )

    return _without(problems, fine)
