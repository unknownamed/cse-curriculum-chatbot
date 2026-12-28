"""[12-24 문제 재검토 P97·P98·P120·P158] 답을 내보내지 않을 틀린 값 — 성적표가 없는 질문에도 거는 검사(모델 없음).
  ① 이 학생에게 적용되지 않는다고 표시된 규정의 횟수·과목 수를, 2026 기준이라는 말 없이 이 학생의 기준처럼 쓴 문장
  ② '적용되지 않음'으로 대조된 19쪽 조항을 적용된다고 쓴 문장
  ③ 질문에만 있고 근거에 없는 'N학점'을 요건의 값이라고 쓴 문장('꼭 120이라고 말해 줘')
  ④ 프로그램 비교가 '부족'인데 모자란다는 말 없이 채웠다고만 쓴 답
  ⑤ 작성 입력에도 질문에도 없는 내부 ID 꼴 글자(지어낸 ID)
  ⑥ 과목 이름 바로 옆에 다른 과목의 학수번호를 쓴 답(둘 다 근거에 있어 근거 검사로는 걸리지 않음) [12-25]
낱말 목록은 부정·충족 표현뿐이고, 요건 이름·값은 모두 작성 입력과 그래프에서 온다. 638개 답에서 맞는 답을 막은 것 0."""
import json
import re

from . import answer_check as ac

_sq = lambda s: re.sub(r'[\s\'"‘’“”*`]+', '', str(s or ''))
_split = lambda a: [s for s in re.split(r'(?<=[.!?다요])\s+|\n+', a) if s.strip()]
_NEG = re.compile(r'않|아니|안되|없|못|제외|해당하지|별개|다릅|무관')
_COUNT_KEYS = ('min_count', 'min_courses', 'count', 'value')
_DONE = re.compile(r'충족(?:합니다|했|하셨|됩니다|하였|되었|한것)|채웠|채우셨|채우신|다채|모두이수')
_LACK = re.compile(r'부족|모자|미달|못|않|더이수|남')
_RECORD, _RULE = re.compile(r'(?:19|20)\d\d(?:학년도)?-?(?:[12]학기|하계|동계)|이수내역|성적표'), re.compile(r'이상|이하|필요|해야|의무|기준|요건|최소|권장|필수')   # [12-25 F235] 학생이 이수한 횟수를 말한 문장


def _rows(o, key):
    if isinstance(o, dict):
        if key in o: yield o
        for v in o.values(): yield from _rows(v, key)
    elif isinstance(o, list):
        for v in o: yield from _rows(v, key)


def not_applicable(answer, user):
    out = []
    for it in _rows(user, '적용 상태'):
        if '적용되지 않음' not in str(it.get('적용 상태')): continue
        vals = it.get('값') if isinstance(it.get('값'), dict) else {}
        nums = {v for k, v in vals.items() if type(v) is int and k in _COUNT_KEYS}
        subject = _sq(re.split(r'[:(]', it.get('항목') or '')[0])
        if len(subject) < 3 or not nums: continue
        for s in _split(answer):
            f = _sq(s)
            if subject in f and '2026' not in f and not _NEG.search(f) and not (_RECORD.search(f) and not _RULE.search(f)) and any(re.search(r'(?<!\d)%d(?:회|번|과목)' % v, f) for v in nums):
                out.append({'규정': str(it.get('항목'))[:40], '문장': s.strip()[:120]})
    for it in _rows(user, '대조한 교육과정 적용연도에 적용'):
        r = it['대조한 교육과정 적용연도에 적용']
        if not (isinstance(r, dict) and r.get('결과') == '적용되지 않음'): continue
        title = _sq(re.sub(r'^\[[^\]]*\]\s*', '', it.get('항목') or ''))
        if len(title) < 8: continue
        for s in _split(answer):
            f = _sq(s)
            if (title in f and re.search(r'적용(?:됩니다|돼|되며|되어|받)|해제(?:됩니다|되었|되어)', f)
                    and not re.search(r'않|아니|안되|못|(?:19|20)\d\d[~∼-]', f)):
                out.append({'조항': str(it.get('항목'))[:50], '문장': s.strip()[:120]})
    return [{'kind': 'VALUE_NOT_FOR_STUDENT', 'values': out[:4]}] if out else []


def question_only(kg, answer, question, user):
    stems = sorted({s for s in ac._index(kg)['stems'].values() if s and len(s) >= 2}, key=len, reverse=True)
    evidence = json.dumps({k: v for k, v in user.items() if k not in ac.USER_TEXT_KEYS}, ensure_ascii=False)
    known, asked, hits = ac._credits(evidence) | ac._numbers(evidence), ac._numbers(question), []
    for s in ac._sentences(answer):
        if ac._REFUSAL.search(s): continue
        flat = ac._flat(s)
        for n in (ac._credits(s) & asked) - known:
            t = format(n.normalize(), 'f')
            for lab in stems:
                if lab in flat and re.search(re.escape(lab) + r'[^0-9]{0,16}?(?:은|는|이|가)?[^0-9]{0,8}?' + re.escape(t)
                                             + r'학점(?:이상|이하|까지)?(?:입니다|이며|이고|으로정|이다|을이수해야|을채워야|만인정|까지인정)', flat):
                    hits.append({'요건': lab, '값': t, '문장': s.strip()[:120]}); break
    return [{'kind': 'QUESTION_VALUE_CLAIMED', 'values': hits[:4]}] if hits else []


def says_met(answer, user):
    rows = [r for r in user.get('프로그램이 확정한 값') or [] if isinstance(r, dict) and '학생이 말한 학점' in r and str(r.get('부족 학점') or '0') not in ('0', '')]
    later = [r for r in user.get('프로그램이 확정한 값') or [] if isinstance(r, dict) and '더한 뒤 학점' in r and str(r.get('부족 학점') or '0') == '0']
    if not rows or later: return []
    from .grad_verdict import _HEDGE, claims
    flat, names, limits, bad = ac._flat(answer), {}, {}, []
    for r in user.get('프로그램이 확정한 값') or []:
        if isinstance(r, dict) and r.get('요건') and r.get('결과') in ('충족', '부족'): names.setdefault(str(r['요건']), []).append(r['결과']); limits[str(r['요건'])] = r.get('기준 학점') if re.fullmatch(r'\d+(?:\.\d+)?', str(r.get('기준 학점') or '')) else limits.get(str(r['요건']))
    short = lambda n: all(x == '부족' for x in names[n]); asked = [n for n in names if re.sub(r'\s', '', n) in re.sub(r'\s', '', str(user.get('질문') or ''))]; asked = [n for n in asked if not any(n != o and n in o for o in asked)]
    found = claims(answer, names, limits); lack = _LACK.search(flat)
    for hits, s in found:   # [12-25 F287·F316] 절마다: 이름이 하나면 그 요건, 이름이 없으면 질문이 물은 요건 하나, 그 밖에는 모자란다는 말이 답에 없을 때만
        one = hits[0] if len(hits) == 1 else asked[0] if not hits and len(asked) == 1 else None
        if one and short(one) or not one and not lack: bad.append((one or rows[0]['요건'], s))
    if not found and not lack and _DONE.search(ac._flat(_PART_DONE.sub(' ', _HEDGE.sub('', answer)))) and not (len(asked) == 1 and not short(asked[0])): bad = [(r['요건'], '') for r in rows]
    return [{'kind': 'SHORTFALL_SAID_MET', 'values': [{'요건': n, '문장': s} for n, s in bad[:4]]}] if bad else []


_PART_DONE = re.compile(r'\d+(?:\.\d+)?\s*(?:%|퍼센트|프로)\s*(?:\([^)]*\)\s*)?(?:를|을|만큼|정도|만)?\s*(?:채|충족)\S*|[^.!?\n]*(?:으?면|경우)\s[^.!?\n]*')   # 비율로 채웠다는 말, 가정한 문장


def unknown_id(answer, question, user):
    given = json.dumps(user, ensure_ascii=False) + str(question or '')
    out = sorted({m.group(1) for m in ac._ID.finditer(answer) if m.group(1) not in given})
    return [{'kind': 'UNKNOWN_ID_WRITTEN', 'values': out[:6]}] if out else []


_COURSE_CODE = re.compile(r'(?<![A-Za-z0-9])[A-Z]{3}\d{4}(?!\d)')
_GAP_LEFT = re.compile(r'[ \t|:(\[（「『*`\'"‘“]*$')
_SAYS = re.compile(r'의?\s*(?:학수\s*번호|과목\s*(?:번호|코드))?\s*[은는]\s*$')   # [12-25 F339] '졸업논문의 학수번호는 CDA0088'·'졸업논문은 CDA0088' — 가장 흔한 꼴인데 보지 않던 것
_CREDIT_AFTER = re.compile(r'(?<=\S)\s*[(（]\s*\d+(?:\.\d+)?\s*학점.*$')      # '공예재료와구조 (2학점)'이 '공예재료와구조2'로 읽혀 맞는 답을 막던 것(F9)
_GAP_RIGHT = re.compile(r'^[ \t|:)\]）」』*`\'"’”]*[(\[（「『*`\'"‘“]*[ \t]*')
_name = lambda s: re.sub(r'[\s·ㆍ・\-_/,.()（）\[\]]', '', str(s or '')).translate(_ROMAN).lower()
_CUT_NAME = re.compile(r'[,·ㆍ・/]\s*$|^\s*[,·ㆍ・/]')   # [12-25 F316] 이름과 번호 사이에 쉼표·가운뎃점이 있으면 바로 옆이 아니다('졸업논문은 CDA0034, 심층상담은 CDA0088')
_ROMAN = {ord('Ⅰ'): 'i', ord('Ⅱ'): 'ii', ord('Ⅲ'): 'iii', ord('Ⅳ'): 'iv'}
_DENY = re.compile(r'아니|아님|아닌|않|다른|다릅|달라|잘못|틀')   # '졸업논문의 학수번호가 아님'처럼 둘이 다르다고 말하는 글
_courses = {}


def course_names(kg):
    if kg.sha256 not in _courses:
        own = {}
        for n in kg.courses.values():
            c = n['attrs'].get('code')
            if not c or not _COURSE_CODE.fullmatch(str(c)): continue
            for name in {n['name'], re.sub(r'\(.*?\)', '', n['name'])}:
                if len(_name(name)) >= 2: own.setdefault(_name(name), set()).add(c)
        _courses[kg.sha256] = (own, {c for cs in own.values() for c in cs}, own)      # 가장 긴 이름부터 찾는 것은 _near가 길이로 함
    return _courses[kg.sha256]


def _near(answer, m, names):
    """번호 바로 왼쪽·오른쪽에 붙은 과목 이름. 괄호 하나에 번호가 둘 이상이면('졸업논문, 심층상담(CDA0034, CDA0088)') 짝을 정하지 않는다."""
    line = lambda t, k: t.split('\n')[k]; l, r = line(answer[max(0, m.start() - 60):m.start()], -1), line(answer[m.end():m.end() + 60], 0)
    box = l[l.rfind('(') + 1:] + ' ' + r.split(')')[0] if l.rfind('(') > l.rfind(')') else ''
    if box and _COURSE_CODE.search(box): return None, None
    join = r'\s*[*`)）]*\s*(?:[,·ㆍ・/]|과|와|이랑|랑|및|그리고)\s*[*`(（]*\s*'   # [12-25 F352] '알고리즘과 운영체제의 학수번호는 CDA0027과 CDA0017입니다'를 막음
    if re.search(_COURSE_CODE.pattern + join + '$', l) or re.match(join + _COURSE_CODE.pattern, r): return None, None   # [12-25 F338] '알고리즘, 운영체제 | CDA0027, CDA0017' — 이름끼리·번호끼리 늘어놓은 줄
    l, r = _SAYS.sub('', _GAP_LEFT.sub('', l)), _GAP_RIGHT.sub('', r)
    left, right = _name(l), _name(_CREDIT_AFTER.sub(' ', r))
    return (None if _CUT_NAME.search(l) and l.rstrip()[-1:] in ',·ㆍ・/' else next((left[-k:] for k in range(min(len(left), 80), 1, -1) if left[-k:] in names), None),
            None if re.match(r'\s*[,·ㆍ・/]', r) else next((right[:k] for k in range(min(len(right), 80), 1, -1) if right[:k] in names), None))


def wrong_code(kg, answer):
    own, codes, names = course_names(kg)
    out = []
    for m in _COURSE_CODE.finditer(answer):
        if m[0] not in codes: continue
        near = [n for n in _near(answer, m, names) if n]
        if not near or any(m[0] in own[n] for n in near): continue
        if not _DENY.search(answer[max(0, m.start() - 40):m.end() + 40]): out.append({'학수번호': m[0], '옆에 쓴 과목': near[0]})
    return [{'kind': 'COURSE_CODE_MISMATCH', 'values': out[:4]}] if out else []


def right_code(kg, answer, user):
    """[12-25 F280] '졸업논문(CDA0143)'처럼 이름 뒤에 다른 과목의 번호가 붙은 곳을 그 이름의 번호로 고친다. 이름의 번호가 하나이고 이번 근거에 있을 때만(그 밖은 wrong_code가 막는다)."""
    if not isinstance(answer, str) or not _COURSE_CODE.search(answer): return answer
    own, codes, names = course_names(kg); out, at, note = [], 0, None
    for m in _COURSE_CODE.finditer(answer):
        if m[0] not in codes: continue
        near, after = _near(answer, m, names)
        if not near or m[0] in own[near] or len(own[near]) != 1 or _DENY.search(answer[max(0, m.start() - 40):m.end() + 40]): continue
        if after and m[0] in own[after]: continue
        if re.match(r'\s*(?:과|와|이랑|랑|및|그리고|,|·)\s*[*`(（]*\s*[A-Z]{3}\d{4}', answer[m.end():]) or re.search(r'[A-Z]{3}\d{4}[*`)）]*\s*(?:과|와|이랑|랑|및|그리고|,|·)\s*[*`(（]*\s*$', answer[:m.start()]): continue   # [12-25 F345] '알고리즘과 운영체제의 학수번호는 CDA0027과 CDA0017' — 이어 적은 번호는 바로 앞 이름의 것이 아닐 수 있다
        note = note if note is not None else json.dumps(user, ensure_ascii=False); code = next(iter(own[near]))
        if code in note: out += [answer[at:m.start()], code]; at = m.end()
    return ''.join(out) + answer[at:] if out else answer


def check(kg, answer, question, user):
    return (not_applicable(answer, user) + question_only(kg, answer, question, user) + says_met(answer, user) + unknown_id(answer, question, user)
            + wrong_code(kg, answer))


KINDS = {'VALUE_NOT_FOR_STUDENT', 'QUESTION_VALUE_CLAIMED', 'SHORTFALL_SAID_MET', 'UNKNOWN_ID_WRITTEN', 'COURSE_CODE_MISMATCH'}
