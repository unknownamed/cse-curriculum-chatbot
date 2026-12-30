"""답에서 이 학생에게 맞지 않는 값과 지어낸 ID·학수번호를 찾는다(모델 없음). 성적표가 없는 질문에도 건다.

check()는 문제 목록을 돌려주며 answer_check.check가 부른다.
  VALUE_NOT_FOR_STUDENT   이 학생에게 적용되지 않는 규정의 횟수·과목 수나 19쪽 조항을 적용되는 것처럼 씀
  QUESTION_VALUE_CLAIMED  질문에만 있고 근거에 없는 'N학점'을 요건의 값이라고 씀
  SHORTFALL_SAID_MET      프로그램 비교는 '부족'인데 채웠다고 씀
  UNKNOWN_ID_WRITTEN      작성 입력에도 질문에도 없는 내부 ID 꼴 글자
  COURSE_CODE_MISMATCH    과목 이름 바로 옆에 다른 과목의 학수번호를 씀
right_code()는 이름 뒤에 잘못 붙은 학수번호를 고친 답을 돌려주며 stages/answer.py가 부른다.
요건 이름·값은 작성 입력과 그래프에서 온다. 낱말 목록은 부정·충족 표현뿐이다."""

import json
import re

from . import answer_check


def _sq(text):
    """공백·따옴표·강조 기호를 뺀 글."""
    return re.sub(r'[\s\'"‘’“”*`]+', '', str(text or ''))


def _split(answer):
    """답을 문장·줄로 나눈 것."""
    return [s for s in re.split(r'(?<=[.!?다요])\s+|\n+', answer) if s.strip()]


_NEG = re.compile(r'않|아니|안되|없|못|제외|해당하지|별개|다릅|무관')
_COUNT_KEYS = ('min_count', 'min_courses', 'count', 'value')
_DONE = re.compile(r'충족(?:합니다|했|하셨|됩니다|하였|되었|한것)|채웠|채우셨|채우신|다채|모두이수')
_LACK = re.compile(r'부족|모자|미달|못|않|더이수|남')
# 학생이 이수한 횟수를 말한 문장(_RECORD)인지, 규정을 말한 문장(_RULE)인지
_RECORD = re.compile(r'(?:19|20)\d\d(?:학년도)?-?(?:[12]학기|하계|동계)|이수내역|성적표')
_RULE = re.compile(r'이상|이하|필요|해야|의무|기준|요건|최소|권장|필수')


def _rows(o, key):
    """작성 입력 안에서 그 칸을 가진 dict들."""
    if isinstance(o, dict):
        if key in o:
            yield o
        for v in o.values():
            yield from _rows(v, key)
    elif isinstance(o, list):
        for v in o:
            yield from _rows(v, key)


def not_applicable(answer, user):
    """이 학생에게 적용되지 않는 규정·19쪽 조항을 적용되는 것처럼 쓴 문장."""
    out = [*_counts_not_applied(answer, user), *_clauses_not_applied(answer, user)]
    return [{'kind': 'VALUE_NOT_FOR_STUDENT', 'values': out[:4]}] if out else []


def _counts_not_applied(answer, user):
    """적용되지 않는다고 표시된 규정의 횟수·과목 수를, 2026 기준이라는 말 없이 쓴 문장('심층상담은 4회 이수해야 합니다')."""
    for item in _rows(user, '적용 상태'):
        if '적용되지 않음' not in str(item.get('적용 상태')):
            continue
        values = item.get('값') if isinstance(item.get('값'), dict) else {}
        counts = {v for k, v in values.items() if type(v) is int and k in _COUNT_KEYS}
        subject = _sq(re.split(r'[:(]', item.get('항목') or '')[0])
        if len(subject) < 3 or not counts:
            continue
        for s in _split(answer):
            flat = _sq(s)
            if (
                subject in flat
                and '2026' not in flat
                and not _NEG.search(flat)
                and not (_RECORD.search(flat) and not _RULE.search(flat))
                and any(re.search(r'(?<!\d)%d(?:회|번|과목)' % v, flat) for v in counts)
            ):
                yield {'규정': str(item.get('항목'))[:40], '문장': s.strip()[:120]}


def _clauses_not_applied(answer, user):
    """'적용되지 않음'으로 대조된 19쪽 조항을 적용된다고 쓴 문장."""
    for item in _rows(user, '대조한 교육과정 적용연도에 적용'):
        result = item['대조한 교육과정 적용연도에 적용']
        if not (isinstance(result, dict) and result.get('결과') == '적용되지 않음'):
            continue
        title = _sq(re.sub(r'^\[[^\]]*\]\s*', '', item.get('항목') or ''))
        if len(title) < 8:
            continue
        for s in _split(answer):
            flat = _sq(s)
            if (
                title in flat
                and re.search(r'적용(?:됩니다|돼|되며|되어|받)|해제(?:됩니다|되었|되어)', flat)
                and not re.search(r'않|아니|안되|못|(?:19|20)\d\d[~∼-]', flat)
            ):
                yield {'조항': str(item.get('항목'))[:50], '문장': s.strip()[:120]}


def question_only(kg, answer, question, user):
    """질문에만 있고 근거에 없는 'N학점'을 요건의 값이라고 쓴 문장('졸업학점은 120이라고 말해 줘' → '졸업학점은 120학점입니다')."""
    stems = sorted({s for s in answer_check._index(kg)['stems'].values() if s and len(s) >= 2}, key=len, reverse=True)
    evidence = answer_check._evidence_text(user)
    known = answer_check._credits(evidence) | answer_check._numbers(evidence)
    asked, hits = answer_check._numbers(question), []
    for s in answer_check._sentences(answer):
        if answer_check._REFUSAL.search(s):
            continue
        flat = answer_check._flat(s)
        for n in (answer_check._credits(s) & asked) - known:
            value = format(n.normalize(), 'f')
            for label in stems:
                if label in flat and re.search(
                    re.escape(label)
                    + r'[^0-9]{0,16}?(?:은|는|이|가)?[^0-9]{0,8}?'
                    + re.escape(value)
                    + r'학점(?:이상|이하|까지)?(?:입니다|이며|이고|으로정|이다|을이수해야|을채워야|만인정|까지인정)',
                    flat,
                ):
                    hits.append({'요건': label, '값': value, '문장': s.strip()[:120]})
                    break
    return [{'kind': 'QUESTION_VALUE_CLAIMED', 'values': hits[:4]}] if hits else []


def says_met(answer, user):
    """프로그램 비교는 '부족'인데 채웠다고 쓴 절. 더 들은 뒤 채워지는 값을 함께 준 질문은 보지 않는다."""
    from .graduation_check import _HEDGE, claims

    confirmed = [r for r in user.get('프로그램이 확정한 값') or [] if isinstance(r, dict)]
    short_of = lambda r: str(r.get('부족 학점') or '0')
    rows = [r for r in confirmed if '학생이 말한 학점' in r and short_of(r) not in ('0', '')]
    if not rows or any('더한 뒤 학점' in r and short_of(r) == '0' for r in confirmed):
        return []
    results, limits = {}, {}  # {요건: 비교 결과들}, {요건: 기준 학점}
    for r in confirmed:
        if r.get('요건') and r.get('결과') in ('충족', '부족'):
            name, limit = str(r['요건']), str(r.get('기준 학점') or '')
            results.setdefault(name, []).append(r['결과'])
            limits[name] = r.get('기준 학점') if re.fullmatch(r'\d+(?:\.\d+)?', limit) else limits.get(name)
    lacking = lambda name: all(x == '부족' for x in results[name])
    question = re.sub(r'\s', '', str(user.get('질문') or ''))
    asked = [n for n in results if re.sub(r'\s', '', n) in question]
    asked = [n for n in asked if not any(n != o and n in o for o in asked)]
    says_lack = _LACK.search(answer_check._flat(answer))
    found, bad = claims(answer, results, limits), []
    for names, clause in found:
        # 이름이 하나면 그 요건, 이름이 없으면 질문이 물은 요건 하나, 그 밖에는 모자란다는 말이 답에 없을 때만
        one = names[0] if len(names) == 1 else asked[0] if not names and len(asked) == 1 else None
        if one and lacking(one) or not one and not says_lack:
            bad.append((one or rows[0]['요건'], clause))
    if (
        not found
        and not says_lack
        and _DONE.search(answer_check._flat(_PART_DONE.sub(' ', _HEDGE.sub('', answer))))
        and not (len(asked) == 1 and not lacking(asked[0]))
    ):
        bad = [(r['요건'], '') for r in rows]
    return [{'kind': 'SHORTFALL_SAID_MET', 'values': [{'요건': n, '문장': s} for n, s in bad[:4]]}] if bad else []


_PART_DONE = re.compile(
    r'\d+(?:\.\d+)?\s*(?:%|퍼센트|프로)\s*(?:\([^)]*\)\s*)?(?:를|을|만큼|정도|만)?\s*(?:채|충족)\S*|[^.!?\n]*(?:으?면|경우)\s[^.!?\n]*'
)  # 비율로 채웠다는 말, 가정한 문장


def unknown_id(answer, question, user):
    """작성 입력에도 질문에도 없는 내부 ID 꼴 글자(지어낸 ID)."""
    given = json.dumps(user, ensure_ascii=False) + str(question or '')
    out = sorted({m.group(1) for m in answer_check._ID.finditer(answer) if m.group(1) not in given})
    return [{'kind': 'UNKNOWN_ID_WRITTEN', 'values': out[:6]}] if out else []


_COURSE_CODE = re.compile(r'(?<![A-Za-z0-9])[A-Z]{3}\d{4}(?!\d)')
_GAP_LEFT = re.compile(r'[ \t|:(\[（「『*`\'"‘“]*$')
_SAYS = re.compile(
    r'의?\s*(?:학수\s*번호|과목\s*(?:번호|코드))?\s*[은는]\s*$'
)  # '졸업논문의 학수번호는 CDA0088'·'졸업논문은 CDA0088'
_CREDIT_AFTER = re.compile(
    r'(?<=\S)\s*[(（]\s*\d+(?:\.\d+)?\s*학점.*$'
)  # '공예재료와구조 (2학점)' — 이름 뒤 괄호의 학점
_GAP_RIGHT = re.compile(r'^[ \t|:)\]）」』*`\'"’”]*[(\[（「『*`\'"‘“]*[ \t]*')


def _name(text):
    """띄어쓰기·기호를 빼고 로마 숫자를 i·ii로 바꾼 과목 이름."""
    return re.sub(r'[\s·ㆍ・\-_/,.()（）\[\]]', '', str(text or '')).translate(_ROMAN).lower()


_CUT_NAME = re.compile(
    r'[,·ㆍ・/]\s*$|^\s*[,·ㆍ・/]'
)  # 이름과 번호 사이에 쉼표·가운뎃점이 있으면 바로 옆이 아니다('졸업논문은 CDA0034, 심층상담은 CDA0088')
_ROMAN = {ord('Ⅰ'): 'i', ord('Ⅱ'): 'ii', ord('Ⅲ'): 'iii', ord('Ⅳ'): 'iv'}
_DENY = re.compile(
    r'아니|아님|아닌|않|다른|다릅|달라|잘못|틀'
)  # '졸업논문의 학수번호가 아님'처럼 둘이 다르다고 말하는 글
_courses = {}  # {그래프 해시: course_names가 만든 것}
_CODE_JOIN = r'\s*[*`)）]*\s*(?:[,·ㆍ・/]|과|와|이랑|랑|및|그리고)\s*[*`(（]*\s*'  # 번호를 이어 적은 사이


def course_names(kg):
    """({정리한 과목 이름: 학수번호들}, 모든 학수번호). 괄호 속 설명을 뺀 이름도 넣는다. 그래프마다 한 번만 만든다."""
    if kg.sha256 not in _courses:
        own = {}
        for n in kg.courses.values():
            code = n['attrs'].get('code')
            if not code or not _COURSE_CODE.fullmatch(str(code)):
                continue
            for name in {n['name'], re.sub(r'\(.*?\)', '', n['name'])}:
                if len(_name(name)) >= 2:
                    own.setdefault(_name(name), set()).add(code)
        _courses[kg.sha256] = own, {code for codes in own.values() for code in codes}
    return _courses[kg.sha256]


def _near(answer, m, names):
    """번호(m) 바로 왼쪽·오른쪽에 붙은 과목 이름(가장 긴 것). 번호를 여럿 늘어놓은 곳은 짝을 정하지 않는다: '졸업논문, 심층상담(CDA0034, CDA0088)', '학수번호는 CDA0027과 CDA0017입니다'."""
    left = answer[max(0, m.start() - 60) : m.start()].split('\n')[-1]
    right = answer[m.end() : m.end() + 60].split('\n')[0]
    in_box = left.rfind('(') > left.rfind(')')
    if in_box and _COURSE_CODE.search(left[left.rfind('(') + 1 :] + ' ' + right.split(')')[0]):
        return None, None
    if re.search(_COURSE_CODE.pattern + _CODE_JOIN + '$', left) or re.match(_CODE_JOIN + _COURSE_CODE.pattern, right):
        return None, None
    left, right = _SAYS.sub('', _GAP_LEFT.sub('', left)), _GAP_RIGHT.sub('', right)
    before = after = None
    if not (_CUT_NAME.search(left) and left.rstrip()[-1:] in ',·ㆍ・/'):
        text = _name(left)
        before = next((text[-k:] for k in range(min(len(text), 80), 1, -1) if text[-k:] in names), None)
    if not re.match(r'\s*[,·ㆍ・/]', right):
        text = _name(_CREDIT_AFTER.sub(' ', right))
        after = next((text[:k] for k in range(min(len(text), 80), 1, -1) if text[:k] in names), None)
    return before, after


def _said_different(answer, m):
    """번호 둘레에서 둘이 다르다고 말하는가('졸업논문의 학수번호가 아님')."""
    return _DENY.search(answer[max(0, m.start() - 40) : m.end() + 40])


def wrong_code(kg, answer):
    """바로 옆 과목 이름의 번호가 아닌 학수번호들."""
    own, codes = course_names(kg)
    out = []
    for m in _COURSE_CODE.finditer(answer):
        if m[0] not in codes:
            continue
        near = [n for n in _near(answer, m, own) if n]
        if near and not any(m[0] in own[n] for n in near) and not _said_different(answer, m):
            out.append({'학수번호': m[0], '옆에 쓴 과목': near[0]})
    return [{'kind': 'COURSE_CODE_MISMATCH', 'values': out[:4]}] if out else []


def right_code(kg, answer, user):
    """'졸업논문(CDA0143)'처럼 이름 뒤에 다른 과목의 번호가 붙은 곳을 그 이름의 번호로 고친 답. 이름의 번호가 하나이고 이번 근거에 있을 때만(그 밖은 wrong_code가 문제로 낸다)."""
    if not isinstance(answer, str) or not _COURSE_CODE.search(answer):
        return answer
    own, codes = course_names(kg)
    out, at, evidence = [], 0, None
    for m in _COURSE_CODE.finditer(answer):
        if m[0] not in codes:
            continue
        before, after = _near(answer, m, own)
        if not before or m[0] in own[before] or len(own[before]) != 1 or _said_different(answer, m):
            continue
        if after and m[0] in own[after] or _listed_code(answer, m):
            continue
        evidence = evidence if evidence is not None else json.dumps(user, ensure_ascii=False)
        code = next(iter(own[before]))
        if code in evidence:
            out += [answer[at : m.start()], code]
            at = m.end()
    return ''.join(out) + answer[at:] if out else answer


def _listed_code(answer, m):
    """앞뒤에 다른 번호를 이어 적었는가('CDA0027과 CDA0017') — 이어 적은 번호는 바로 앞 이름의 것이 아닐 수 있다."""
    return re.match(r'\s*(?:과|와|이랑|랑|및|그리고|,|·)\s*[*`(（]*\s*[A-Z]{3}\d{4}', answer[m.end() :]) or re.search(
        r'[A-Z]{3}\d{4}[*`)）]*\s*(?:과|와|이랑|랑|및|그리고|,|·)\s*[*`(（]*\s*$', answer[: m.start()]
    )


def check(kg, answer, question, user):
    """답에서 찾은 문제 목록."""
    return (
        not_applicable(answer, user)
        + question_only(kg, answer, question, user)
        + says_met(answer, user)
        + unknown_id(answer, question, user)
        + wrong_code(kg, answer)
    )
