"""[12-24 재검토 검사층-1·새판코드-2·성적표계산-5] '근거에 없는 숫자' 검사에서, 이수 내역의 값으로 맞게 셈한 결과를 인정한다(이수 내역 표가 든 질문만, 모델 요청은 그대로).
  적은 식     답을 쓰기 전에 적은 줄('쓸 값과 계산')의 식: 피연산자가 모두 작성 입력·질문의 수(또는 앞 식의 결과)이고 셈이 맞을 때 그 결과
  답 안의 셈  답에 함께 적힌 근거 수 둘의 곱·몫·백분율(답이 적은 자릿수로 반올림)과 'N학점짜리 몇 과목'의 올림
  해 합계     답에 적힌 연도 Y에 대해 '학기별' 칸의 Y부터·Y까지 학점 합
피연산자가 근거에 없거나 셈이 틀리면 그대로 막는다."""
import collections
import json
import re
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_DOWN, ROUND_HALF_UP
from itertools import combinations, permutations

from . import grad_context as G

KIND = 'NUMBER_NOT_IN_EVIDENCE'
NUM = re.compile(r'\d+(?:\.\d+)?')
UNIT = r'\s*(?:학점|과목|개|시수|시간|점|주|회|명|학기|%)?\s*'
EXPR = re.compile(r'(\d+(?:\.\d+)?)' + UNIT + r'((?:[+\-−×x*÷/]\s*\d+(?:\.\d+)?' + UNIT + r')+)(?:=|≒|≈)\s*(?:약\s*|총\s*)?(\d+(?:\.\d+)?)')
SKIP = re.compile(r'(?:19|20)\d\d(?:\s*-\s*\d)?\s*(?:학년도|년도|년|학번|학기)|(?<![\d.가-힣A-Za-z])[가-힣A-Za-z][가-힣A-Za-z0-9·Ⅰ-Ⅹ]+|[가-힣]+')   # 식에 낀 연도·이름(붙은 숫자까지)·단위
TERM = re.compile(r'([+\-−×x*÷/])\s*(\d+(?:\.\d+)?)')
KOR = {'한': 1, '두': 2, '세': 3, '네': 4, '다섯': 5, '여섯': 6, '일곱': 7, '여덟': 8, '아홉': 9, '열': 10}


def _same(value, shown):
    """value를 shown이 적힌 자릿수로 반올림하거나(소수면 버림도 — '57 ÷ 18 = 3.16') 하면 같은가."""
    d = Decimal(shown); step = Decimal(1).scaleb(d.as_tuple().exponent)
    try: return value.quantize(step, ROUND_HALF_UP) == d or '.' in shown and value.quantize(step, ROUND_DOWN) == d
    except InvalidOperation: return False   # 자릿수가 28을 넘는 수(되풀이해 쓴 소수) — 검사가 멈추지 않고 근거 없는 수로 둔다


def _up(a, b):
    """올림(남은 학점 ÷ 한 과목 학점 → 과목 수). Decimal의 //는 0 쪽으로 자르므로 -(-a // b)는 올림이 아니다."""
    return (a / b).to_integral_value(ROUND_CEILING)


def written(lines, known):
    """적은 줄의 맞는 식의 결과."""
    ok, text = set(), '\n'.join(str(x) for x in lines or []); known = known | {Decimal(100)}   # 백분율의 100
    text += ''.join('\n' + SKIP.sub(' ', re.sub(cut, ' ', text)) for cut in (r'\([^()\n]*\)', r'[()]'))   # '34학점 - 2학점(면제분) = 32학점', '2025년(24학점) + 2026년(27학점) = 51학점', '전공선택 60학점 - 표준현장실습 6학점 = 54학점'
    for _ in range(3):
        before = len(ok)
        for a, rest, shown in EXPR.findall(text):
            terms = [(op, Decimal(n)) for op, n in TERM.findall(rest)]
            if any(n not in known and n not in ok for n in [Decimal(a)] + [n for _op, n in terms]): continue
            groups = [Decimal(a)]   # 곱·몫 먼저, 합·차는 나중
            for op, n in terms:
                if op in '×x*': groups[-1] *= n
                elif op in '÷/':
                    if not n: break
                    groups[-1] /= n
                else: groups.append(-n if op in '-−' else n)
            else:
                if _same(sum(groups), shown):
                    ok.add(Decimal(shown))
                    if len(groups) == 1 and any(op in '÷/' for op, _n in terms) and groups[0] < 100: ok.add(_up(groups[0], Decimal(1)))   # '88 ÷ 3 = 29.3, 올림하면 30과목'
        if len(ok) == before: break
    return ok


def _years(answer, tab):
    per = collections.Counter()
    for k, v in ((tab.get('학기별') or {}).items() if isinstance(tab, dict) and isinstance(tab.get('학기별'), dict) else ()):
        y, c = re.match(r'(\d{4})', str(k)), re.search(r'(\d+(?:\.\d+)?)\s*학점', json.dumps(v, ensure_ascii=False))
        if y and c: per[int(y[1])] += Decimal(c[1])
    said = {int(x) for x in re.findall(r'(?<!\d)(?:19|20)\d\d(?!\d)', answer)} & set(per)
    return {sum(c for y, c in per.items() if (y >= Y if up else y <= Y)) for Y in said for up in (0, 1)}


def turns_of(user, q, src):
    """(모자란 학점, 질문이 말한 학기 수·과목 학점)의 짝들."""
    from .general_fix import whole_left
    words = '|'.join(sorted(KOR, key=len, reverse=True)); count = lambda x: Decimal(KOR[x]) if x in KOR else Decimal(x); bare = SKIP_YEAR.sub(' ', str(q or ''))
    value = lambda k: {Decimal(str(r[k])) for r in (user or {}).get('프로그램이 확정한 값') or [] if isinstance(r, dict) and re.fullmatch(r'\d+(?:\.\d+)?', str(r.get(k) or ''))}
    per = {count(x) for x in re.findall(r'(?<![\d.])(\d{1,2}|' + words + r')\s*(?:학점\s*(?:짜리|씩|과목|수업)|(?:개\s*)?학기|과목|개|번)', bare)}
    return {(a, n) for a in value('부족 학점') | whole_left(user, src) for n in {Decimal(x) for x in NUM.findall(bare)} - value('학생이 말한 학점') | per if 1 < n <= 30 and a > n}


def _plain(problems, answer, question, user):
    """[12-25 F287] 이수 내역이 없는 대화에서 학생이 말한 수로 셈한 값: 답에 적은 맞는 식의 결과, 과목 수·학기 수·백분율로 적은 몫, 질문이 말한 'N학점 과목 몇 개'의 곱."""
    q = str(question or ''); src = json.dumps(user, ensure_ascii=False) + ' ' + q; words = '|'.join(sorted(KOR, key=len, reverse=True))
    count = lambda x: Decimal(KOR[x]) if x in KOR else Decimal(x)
    asked = {Decimal(n) for n in NUM.findall(SKIP_YEAR.sub(' ', q))} | {count(x) for x in re.findall(r'(' + words + r')\s*(?:학기|과목|개|번)', q)}
    cells = [r for r in (user or {}).get('프로그램이 확정한 값') or [] if isinstance(r, dict)]; value = lambda k: {Decimal(str(r[k])) for r in cells if re.fullmatch(r'\d+(?:\.\d+)?', str(r.get(k) or ''))}
    rows = value('학생이 말한 학점') | value('기준 학점') | value('부족 학점') | value('학생이 말한 학점의 합')
    if not asked and not value('학생이 말한 학점'): return problems
    known = {Decimal(n) for n in NUM.findall(src)} | asked | rows; ok = written([answer], known)
    ok |= {Decimal(a) * count(b) for a, b in re.findall(r'(\d+)\s*학점\s*(?:짜리|씩)?[^\d.?!]{0,8}?(' + words + r'|\d+)\s*(?:개|과목)', q)}
    # [12-25 F316] 앞에서 말한 학점의 합과 졸업학점까지 남는 값('교양 30, 전공 60 들었어요' → '졸업까지 몇 학점 남은 거야?' 130 − 90), 모자란 학점을 질문이 말한 학기 수·과목 학점으로 나눈 몫과 그 곱
    # [12-25 F339] 겹치지 않는 구분만 더하고(전공 60 + 그중 전필 15는 75가 아님), 졸업학점에서는 말한 학점을 모두 뺀 값만, 나누는 수는 학기 수·과목 학점만(들었다고 말한 20학점은 아님),
    # 모자란 학점을 나눈 과목 수·학점은 올림만 인정한다(28 ÷ 3 → 10과목. 9는 올린 값을 함께 적었을 때만).
    from .general_fix import said_apart, whole_left
    sums = {sum(c) for k in (2, 3) for c in combinations(sorted(said_apart(user).values()), k)}; left = value('부족 학점') | whole_left(user, src); ok |= sums | left
    turns = turns_of(user, q, src); wrote = {Decimal(n) for n in NUM.findall(answer)}
    for a, n in turns:
        low, up = (a // n), _up(a, n); ok |= {up, n * up, abs(n * up - a)}
        if up in wrote: ok |= {low, n * low, abs(a - n * low)}
    pool = {n for n in ({Decimal(n) for n in NUM.findall(answer)} & known) | asked | rows if 0 < n < 1000}
    def fine(v):
        d = Decimal(v)
        if d in ok or '.' in v and any(_same(a / n, v) for a, n in turns): return True
        pct = re.search(r'(?<![\d.])' + re.escape(v) + r'\s*(?:%|퍼센트|프로)', answer); unit = re.search(r'(?<![\d.])' + re.escape(v) + r'\s*(?:과목|학기|번|개)', answer)
        return any(n != d and m != d and (pct and _same(n / m * 100, v) or unit and 1 < m < 20 and (n / m == d or d == d.to_integral_value() and _up(n, m) == d)) for n, m in permutations(pool, 2))
    out = [dict(p, values=[v for v in p['values'] if not fine(v)]) if p.get('kind') == KIND else p for p in problems]
    return [p for p in out if p.get('kind') != KIND or p['values']]


SKIP_YEAR = re.compile(r'(?:19|20)?\d\d\s*(?:학번|학년도|년도|년)|\d\s*학년|(?<![\d.])[12]\s*학기(?!\s*(?:동안|만|안|남))')


_PART = r'(?:절반|(?<![가-힣])반(?=\s|은|을|이|도|의|\(|$)|(\d)\s*분의\s*(\d))'


def _share(problems, answer, question, user):
    """[12-25 F319] '절반'·'3분의 2'라고 적은 수(근거 수의 그만큼)와, 그 수와 답에 적은 근거 수의 차이('절반인 65학점보다 35학점 부족') — 맞는 답이 막히던 것."""
    if not any(p.get('kind') == KIND for p in problems) or not re.search(_PART, answer): return problems
    known, ok = {Decimal(n) for n in NUM.findall(json.dumps(user, ensure_ascii=False) + ' ' + str(question or ''))}, set()
    for a, b, v in re.findall(_PART + r'[^\d.!?\n]{0,16}(\d+(?:\.\d+)?)(?!\s*분의)', answer) + [(a, b, v) for v, a, b in re.findall(r'(?<![\d.])(\d+(?:\.\d+)?)\s*학점\S{0,3}\s*(?:\S{1,6}\s*)?' + _PART, answer)]:
        f = Decimal(b) / Decimal(a) if a and int(a) else Decimal(1) / 2
        if any(_same(n * f, v) for n in known if n >= 6): ok.add(Decimal(v))
    if not ok: return problems
    have = {Decimal(n) for n in NUM.findall(answer)} & known; ok |= {abs(h - v) for h in have for v in ok}
    out = [dict(p, values=[v for v in p['values'] if Decimal(v) not in ok]) if p.get('kind') == KIND else p for p in problems]
    return [p for p in out if p.get('kind') != KIND or p['values']]


_LACK = r'(?:미이수|이수하지|수강하지|듣지|남[았은는아]|부족|빠[진졌지져]|안\s*들|못\s*들|비어|채우지|기록\S?\s*없|더\s*(?:이수|들|수강|필요|채|남))'
_DID = r'(?:이수(?:했|하셨|하였)|들(?:었|으셨)|수강(?:했|하셨|하였)|채(?:웠|우셨)|완료(?!\s*(?:해야|하셔야|하여야|하려면|하면|하시|할|해\s|하지))|마(?:쳤|치셨)|끝(?:냈|내셨)|통과(?:했|하셨|하였)|(?<![가-힣])(?:땄|따셨))'   # [12-25 F339] '8과목 이수했고 졸업논문이 남았습니다'의 8은 못 들은 수가 아니다


def _counts(problems, answer, user):
    """[12-25 F326] 규정 질문에 붙은 판정은 빠진 과목을 이름으로만 주어, 그 수를 바르게 센 답('전공필수 과목 8과목 미이수')이 막힘 — 그 목록의 길이와 같고 못 들은 것이라고 적은 수만 인정한다."""
    rows = (user or {}).get('학생이 넣은 이수 내역 판정'); rows = rows.get('판정') if isinstance(rows, dict) else None
    if not isinstance(rows, list) or not any(p.get('kind') == KIND for p in problems): return problems
    size = {str(len(r[k])) for r in rows if isinstance(r, dict) for k in ('빠진 과목', '빠진 영역') if isinstance(r.get(k), list) and r[k]}; unit = r'(?<![\d.])%s\s*(?:개\s*)?(?:과목|영역|개)'
    def ok(v):
        for m in re.finditer(unit % v, answer) if v in size else ():
            tail, head = re.split(r'[.\n\d]', answer[m.end():m.end() + 24])[0], re.split(r'[.\n\d]', answer[max(0, m.start() - 20):m.start()])[-1]; t = re.search(_LACK, tail)
            if t and not re.search(_DID, tail[:t.start()]) or re.search(_LACK, head) and not re.search(_DID, tail): return True
            if re.search(r'앞으로|추가로|아직|더\s', head + tail) and re.match(r'\s*(?:을|를)?\s*(?:추가로|더|모두|다)?\s*(?:이수|수강|들으|들어)\S{0,4}\s*(?:합|해야|하셔야|셔야|야\s)', tail): return True   # [12-25 F345] '앞으로 8과목을 이수하셔야 합니다'
        return False
    out = [dict(p, values=[v for v in p['values'] if not ok(str(v))]) if p.get('kind') == KIND else p for p in problems]
    return [p for p in out if p.get('kind') != KIND or p['values']]


def allow(problems, answer, question, user, notes=None):
    from . import type_fix
    problems = type_fix.past_line(_counts(problems, answer, user), user)      # [12-29]
    problems = _share(G.quotients(problems, question, user), answer, question, user)
    tab = (user or {}).get(G.TABLE_KEY)
    if not tab and any(p.get('kind') == KIND for p in problems): return _plain(problems, answer, question, user)
    if not tab or not any(p.get('kind') == KIND for p in problems): return problems
    src = json.dumps(user, ensure_ascii=False) + ' ' + str(question or '')
    known = {Decimal(n) for n in NUM.findall(src)} | {Decimal(i) for i in (1, 2, 3, 4)}
    known |= {Decimal(v) for k, v in KOR.items() if re.search(k + r'\s*(?:학기|과목|개|번|학점)', src)}
    known.add(Decimal(len(tab.get('학기별') or {}) if isinstance(tab, dict) else 0))
    ok = written(notes, known) | _years(answer, tab)
    body = re.sub(r'(?m)^\s*\d+[.)]\s', ' ', answer)
    have = {Decimal(n) for n in NUM.findall(body)} & (known | ok)
    bad = {v for p in problems if p.get('kind') == KIND for v in p['values']}
    fine = {v for v in bad if Decimal(v) in ok}
    for v in sorted(bad - fine):
        d = Decimal(v); pool = [n for n in have if n != d and 0 < n < 1000]   # 연도는 셈에 쓰지 않음
        pct = re.search(r'(?<![\d.])' + re.escape(v) + r'\s*(?:%|퍼센트|프로)', answer); whole = d == d.to_integral_value()   # 백분율은 %가 붙은 수만, 정수로 적은 몫은 나누어떨어질 때만('11학점'이 1/9의 11%와 우연히 맞던 것)
        if any((a / b == d if whole else _same(a / b, v)) or (pct and _same(a / b * 100, v)) or a * b == d or (1 < b < 20 and whole and _up(a, b) == d and re.search(r'(?<![\d.])' + re.escape(v) + r'\s*(?:과목|학기|번|개)', answer)) for a, b in permutations(pool, 2)):
            fine.add(v)
    out = []
    for p in problems:
        if p.get('kind') == KIND:
            p = dict(p, values=[v for v in p['values'] if v not in fine])
            if not p['values']: continue
        out.append(p)
    return out
