"""[12-16 졸업 판정] 학생이 넣은 이수 내역을 작성 입력에 잇는다(Claude, grad-judge-2026).

대화의 student_state가 GRAD_STATE_V1(화면 [졸업 판정]에서 학생이 확인한 과목 표)이면, 서버가 grad_judge로 다시 판정하고
(화면이 보낸 판정값은 믿지 않음 — 같은 표·같은 그래프면 같은 판정) 그 결과와 과목 표를 작성 입력의 따로 된 칸에 넣는다.
  - '학생이 넣은 이수 내역 판정': 엔진의 결론·요건별 결과(값만). 출처가 원문이 아니라 학생 입력이라는 것을 칸 이름으로 구별한다.
  - '학생이 넣은 이수 과목': 과목 행(년도·학기·이수구분·학수번호·과목명·학점·성적).
  - '처리': 개인 판정 안내(PERSONAL) 줄은 '판정하지 않는다'이므로 이수 내역 처리 줄로 바꾸고, 다른 경로는 앞에 붙인다.
student_state가 없거나 다른 꼴이면 아무것도 하지 않는다 — 이수 내역 없는 질문의 작성 입력은 글자까지 그대로(동등성 재생으로 확인).

[12-17 P262 i — 사용자 결정 "항상 붙이고 학생값 우선"] 고르기 칸으로 본인 질문을 가르던 c~h판은 본인 질문 1/3을 놓쳐(넓힌 세트 21/62) 그만둔다.
  - 고르기 형식·입력은 이수 내역이 없을 때와 같은 글자(칸을 더하지 않음). 이수 내역이 있으면 경로가 LOOKUP·PERSONAL·NO_EVIDENCE인 질문에 늘 붙인다.
    고르기가 정한 입학연도가 이수 내역 학번과 다르면(앞 대화의 다른 학생 — D03 유형) 붙이지 않는 기존 규칙은 그대로(wanted).
  - 학생이 말한 값 우선(P264): 고르기가 이미 내는 칸 — credit_comparison(학생이 말한 학점의 기준 비교 확정값)과 number_links 중 성격이
    '학생 실적…'인 항목 — 을 '학생이 말한 값' 칸으로 이수 내역 칸보다 앞에 둔다. 대화 번호마다 앞 턴의 이 값을 기억해(서비스의 대화 상태와 같은 방식)
    앞 턴에 말한 값도 넣고, 같은 요건이면 더 나중 턴에 말한 값을 쓴다(정정). 같은 요건의 이수 내역 값이 다르면 그 행에 나란히 둔다. 낱말 목록·문항 분기 없음.
  - 검사(P265): 엔진 결론이 '확인한 요건 모두 충족'이 아닌데 '졸업 요건이 충족된 것으로'처럼 피동 꼴로 졸업 충족을 말해도 잡는다. 계산은 엔진 값만 쓴다."""
import re
from collections import OrderedDict

from . import grad_judge as G

STATE_CONTRACT = 'GRAD_STATE_V1'
ROUTES = ('LOOKUP', 'PERSONAL', 'NO_EVIDENCE')
JUDGE_KEY, COURSE_KEY = '학생이 넣은 이수 내역 판정', '학생이 넣은 이수 과목'
STATED_KEY = '학생이 말한 값'
NOTE = ('학생이 화면에서 넣은 이수 내역이 있다. 질문이 학생 본인의 이수 내역·졸업 요건 충족을 물으면 "학생이 넣은 이수 내역 판정"의 결론과 '
        '요건별 결과(충족·부족·확인하지 못함, 부족 학점, 빠진 과목·영역)를 그대로 쓰고 다시 계산하지 않는다. 본인이 들은 과목을 물으면 '
        '"학생이 넣은 이수 과목"에서 찾는다. 결론이 "확인한 요건 모두 충족"이 아니면 졸업할 수 있다고 쓰지 않고, 확인하지 못한 요건이 있으면 그것을 밝힌다. '
        '판정은 학생이 넣은 이수 내역이 맞다는 전제의 결과다. 질문이 학생이 말한 학점·영역·과목 같은 값이나 조건을 전제로 물으면 그 전제로 결론을 내고, '
        '이수 내역의 값으로 전제를 바꾸지 않는다(이수 내역과 다르면 결론 뒤에 다르다는 것을 밝힌다). 질문이 학생 본인과 상관없는 일반 규정을 물으면 이 두 칸을 쓰지 않는다.')
NOTE_STATED = ('학생이 화면에서 넣은 이수 내역이 있지만, 학생이 이번 질문이나 앞 대화에서 자기 학점·영역·과목 값을 말했다("학생이 말한 값" — 같은 요건은 나중에 말한 값). '
               '질문이 그 값이나 학생이 말한 조건을 전제로 물으면 그 전제로 결론을 쓴다("학생이 말한 학점과 원문 기준 비교" 확정값이 있으면 그 값). '
               '"학생이 넣은 이수 내역 판정"의 값으로 학생이 말한 값·조건의 결론(충족·부족, 부족 학점)을 바꾸지 않고, 값이 다르면 결론 뒤에 다르다는 것과 두 값을 밝힌다. '
               '질문이 이수 내역(성적표) 기준을 물으면 이수 내역 판정을 쓴다. 결론이 "확인한 요건 모두 충족"이 아니면 졸업할 수 있다고 쓰지 않는다. '
               '질문이 학생 본인과 상관없는 일반 규정을 물으면 이수 내역 두 칸을 쓰지 않는다.')
WITHHOLD = {'GRAD_VERDICT_BEYOND_JUDGMENT', 'GRAD_VERDICT_NOT_JUDGED'}   # [12-24 검사층-2·3] 검사는 grad_verdict.py
# 졸업 단정. [12-16] '…이상이라는 졸업 요건을 충족합니다'·'전공의 졸업 요건' 같은 요건 하나의 충족은 졸업 단정이 아니다(live_gradq3 G2_3 오탐) — 앞에 '라는·의'가 붙은 꼴은 뺌.
# [12-17 P265] 피동·'~된 것으로' 꼴도 잡음(g판 세트16 L006 "졸업 요건이 충족된 것으로 판정되었으나"). '나머지·다른·확인한 졸업 요건'은 졸업 전체 단정이 아니라 뺌.
_NOT_WHOLE = r'(?<!라는 )(?<!라는)(?<!의 )(?<!나머지 )(?<!다른 )(?<!확인한 )(?<!밖의 )'
_YES = re.compile(r'졸업(?:이|을|도)?\s*가능(?!\s*(?:여부|한지|할지))|졸업할\s*수\s*있(?!는지|을지)'
                  r'|' + _NOT_WHOLE + r'졸업\s*요건(?:을|이|은|도)?\s*(?:모두\s*|전부\s*|다\s*)?(?:충족|만족)'
                  r'(?:했|하셨|합니다|하였|되었|됐|됩니다|된다|된\s*것|된\s*상태|하는\s*것으로)')
_SKIP = re.compile(r'으면|하면|려면|(?:어|아|워|해|여|와|봐)야|(?:충족|만족)\S{0,2}\s*때|(?:있는|가능한|충족한|충족된|충족하는|충족되는)\s*(?:상태|단계|것)[은는이가]?\s*아닙|아니|않|없|못')
_REMEMBER = 2000   # 기억하는 대화 수(오래된 것부터 버림)
_STATED = OrderedDict()   # 대화 번호 → {'turn': 마지막 턴, 'items': [...]}


def judged(kg, state):
    """student_state → (판정 결과, 과목 표) 또는 None."""
    if not isinstance(state, dict) or state.get('contract') != STATE_CONTRACT or not isinstance(state.get('transcript'), dict):
        return None
    t = state['transcript']
    transcript = G.grad_clean.transcript(kg, G.view(t)); courses = transcript['courses']   # [12-24] 판정과 값표가 같은 과목 목록을 씀(이미 다듬은 것이면 그대로)
    return G.judge(kg, transcript, state.get('jolup') if isinstance(state.get('jolup'), dict) else None), courses


def _valid(state):
    return isinstance(state, dict) and state.get('contract') == STATE_CONTRACT and isinstance(state.get('transcript'), dict)


def wanted(sel, route, state):
    """이 질문에 이수 내역 칸을 붙일지(질문 꼴로 가르지 않음). 기록용 이유를 sel['grad_attach']에 남긴다."""
    if not _valid(state):
        return False
    year = (sel.get('slots') or {}).get('admission_year')
    own = state['transcript'].get('admission_year')
    why = ('경로 ' + str(route) if route not in ROUTES
           else '다른 학번(%s) 질문' % year if isinstance(year, int) and isinstance(own, int) and year != own else None)
    sel['grad_attach'] = {'붙임': why is None, **({'안 붙인 이유': why} if why else {})}
    return why is None


def _number(text):
    m = re.search(r'(\d+)\s*학점', str(text or ''))
    return m.group(1) if m else None


def _flat(s):
    return re.sub(r'\s+', '', str(s or ''))


def _turn_of(quote, said):
    """학생 원문을 사용자 글(said: 첫 질문부터 이번 질문까지)에서 뒤에서부터 찾아 그 턴 번호(1부터). 없으면 None."""
    q = _flat(quote)
    if not q:
        return None
    for i in range(len(said) - 1, -1, -1):
        if q in _flat(said[i]):
            return i + 1
    return None


def _label(kg, node_id):
    from .credit_observations import label
    node = (getattr(kg, 'nodes', None) or {}).get(node_id) if kg is not None and node_id else None
    try:
        return label(node) if node else None
    except (KeyError, TypeError):
        return None


_COUNT_WORD = re.compile(r'(?:한|두|세|네|다섯|여섯|일곱|여덟|아홉|열)\s*(?:번|과목|개|회|차례|학점|학기|영역)|(?<![A-Za-z])(?:[A-D][+0]?|F|P)(?![A-Za-z])')


def _has_value(quote):
    """[12-25] 말한 값에 실제 값이 있는가: 숫자, 우리말 수(한 번·두 과목), 성적 등급. '몇 학점'처럼 물은 말이나 '취득 학점' 같은 이름뿐이면 값이 아님."""
    t = str(quote or ''); return bool(re.search(r'\d', t)) or bool(_COUNT_WORD.search(t)) and '몇' not in t


def stated_now(kg, sel, said, heard=''):
    """이번 고르기 결과에서 학생이 말한 자기 값(학점 비교 확정값 + 성격이 '학생 실적…'인 숫자 잇기) → 항목 목록. 각 항목에 말한 턴('턴')."""
    now = len(said) or 1
    items, quotes = [], set()
    for c in sel.get('credit_comparison') or []:
        if c.get('학생이 말한 학점') is None or not c.get('요건'):
            continue
        quote = c.get('학생 원문')
        quotes.add(_flat(quote))
        row = {'요건': c['요건'], '학생이 말한 값': '%s학점' % c['학생이 말한 학점'], '학생 원문': quote,
               '턴': _turn_of(quote, said) or now}
        if c.get('결과'):
            row['기준과 비교'] = {k: c[k] for k in ('기준 학점', '기준 조건', '결과', '부족 학점') if c.get(k) is not None}
        items.append(row)
    for x in sel.get('number_links') or []:
        quote = x.get('숫자 원문')
        if not str(x.get('성격') or '').startswith('학생 실적') or not quote or _flat(quote) in quotes:
            continue
        if str(x.get('결과') or '').startswith('과목 이름의 번호'): continue   # [12-25 F287] '대학영어1'의 1
        if x.get('숫자') is None and not _has_value(quote): continue   # [12-25] '취득 학점'·'몇 학점'은 말한 값이 아님
        quotes.add(_flat(quote))
        turn = _turn_of(quote, said)
        row = {'요건': _label(kg, x.get('요건')), '학생이 말한 값': ('%s학점' % x['숫자']) if x.get('숫자') else quote, '학생 원문': quote,
               '턴': turn or now}
        if str(x.get('결과') or '').startswith('학생이 말한 모자란 학점'): row['말한 뜻'] = '들은 학점이 아니라 모자란(더 들어야 하는) 학점'
        if turn is None and heard:   # [12-25 T8] 학생 글에는 없고 챗봇의 앞 답에 있는 숫자는 학생이 말한 값이 아님
            digits = re.findall(r'\d+(?:\.\d+)?', quote); mine = set(re.findall(r'\d+(?:\.\d+)?', ' '.join(map(str, said))))
            if digits and not set(digits) <= mine and set(digits) <= set(re.findall(r'\d+(?:\.\d+)?', heard)): continue
        if turn is None:   # 사용자 글에 그대로 없음 — 고르기가 앞 대화·정정을 풀어 쓴 값
            row['학생 원문'] = None; row['고르기 해석'] = quote + ' (사용자 글에 그대로 있지 않음)'
        items.append({k: v for k, v in row.items() if v is not None})
    return items


def stated(kg, sel, said, conversation_id=None, heard=''):
    """앞 턴에 기억한 값 + 이번 값. 같은 요건(요건이 없으면 같은 원문)은 더 나중 턴의 값. 대화 번호가 있으면 기억을 갱신."""
    now = len(said) or 1
    old = _STATED.get(conversation_id) if conversation_id else None
    merged = OrderedDict()
    for row in (old['items'] if old and old['turn'] < now else []) + stated_now(kg, sel, said, heard):
        key = row.get('요건') or _flat(row.get('학생 원문') or row.get('고르기 해석'))
        if key not in merged or merged[key]['턴'] <= row['턴']:
            merged.pop(key, None); merged[key] = row
    items = sorted(merged.values(), key=lambda r: r['턴'])
    if conversation_id and items:
        _STATED[conversation_id] = {'turn': now, 'items': items}; _STATED.move_to_end(conversation_id)
        while len(_STATED) > _REMEMBER:
            _STATED.popitem(last=False)
    return items


SAME_KEY = '이수 내역에서 이 값과 같은 것'


def _same_value(said, r, result):
    """[12-25] 말한 학점이 그 요건의 이수 내역 학점과 다를 때 이수 내역의 다른 값과 같으면 그 값의 이름(없으면 None).
    성적표에 찍힌 총 취득학점을 졸업학점으로 알고 말하거나 부족·넘은 학점을 말한 것을, 채운 학점으로 읽어 기준과 견준 결과('충족')를 옮기지 않게."""
    sums = result.get('학점 합계') or {}
    num = lambda v: float(v) if re.fullmatch(r'\d+(?:\.\d+)?', str(v)) else None
    n, base = num(said), num(_number(r.get('기준')))
    got = num(_number(r.get('학생')))
    if n is None or got is None: return None
    if r.get('요건') == '졸업학점' and sums:
        total = sum(num(sums.get(k)) or 0 for k in ('교양 이수', '전공', '자유선택', '이수구분 불명'))
        if n == total:
            return '총 취득학점 %s학점(교양 인정 상한을 넘어 졸업학점에 들어가지 않는 %s학점까지 센 값)' % (said, G._num(total - got)) if total > got else None
    if num(r.get('부족')) == n: return '이 요건의 부족 학점'
    if base is not None and got - base == n > 0: return '이 요건의 기준보다 넘은 학점'
    return None


def _shown(items, now, result):
    """작성 입력에 넣을 꼴: 턴 번호를 '말한 때'로, 같은 요건의 이수 내역 값이 다르면 나란히."""
    rows = {r['요건']: r for r in result.get('요건별') or []}
    out = []
    for it in items:
        row = {k: v for k, v in it.items() if k != '턴'}
        row['말한 때'] = '이번 질문' if it['턴'] >= now else '%d번째 질문' % it['턴']
        r = it.get('요건') and (rows.get(it['요건']) or rows.get(it['요건'] + ' 학점'))
        said_n, got = _number(it.get('학생이 말한 값')), _number(r and r.get('학생'))
        if result.get('결론') == '판정하지 않음': row.pop('기준과 비교', None)   # [12-25 F216] 다른 학과·이전 학번 학생이 말한 학점을 2026 컴공 기준과 견준 값이 남아 있음
        if said_n is not None and got is not None and said_n != got:
            same = _same_value(said_n, r, result)
            if same:
                row.pop('기준과 비교', None); row[SAME_KEY] = same
            row['학생이 넣은 이수 내역의 값'] = r['학생']
            if r.get('결과') in ('충족', '부족'):   # [12-24 새판코드-4] 말한 값의 충족만 옮겨 적고 끝내지 않게, 이수 내역으로 본 결과를 같은 줄에
                row['이수 내역으로 본 결과'] = r['결과'] + (' %s학점' % r['부족'] if r['결과'] == '부족' and re.fullmatch(r'\d+(?:\.\d+)?', str(r.get('부족'))) else '')
        out.append(row)
    return out


def stated_diff(result, comparisons):
    """학생이 이번 질문에 말한 학점(숫자 비교 확정값)과 엔진의 같은 요건 학점이 다르면 그 행들(요건 이름으로 잇기). 기록·시험용."""
    rows = {r['요건']: r for r in result.get('요건별') or []}
    out = []
    for c in comparisons or []:
        said = c.get('학생이 말한 학점')
        if said is None or not c.get('요건'):
            continue
        r = rows.get(c['요건']) or rows.get(c['요건'] + ' 학점')
        got = _number(r and r.get('학생'))
        if got is not None and str(said) != got:
            out.append({'요건': c['요건'], '학생이 이번 질문에 말한 학점': str(said), '학생이 넣은 이수 내역의 학점': got})
    return out


def _rows(result):
    return [{k: v for k, v in r.items() if k != '확정한 것'} for r in G.writer_rows(result)]


def _course(c):
    return {k: c.get(k) for k in ('년도', '학기', '이수구분', '학수번호', '과목명', '학점', '성적')}


def attach(user, grad, route, route_note, sel=None, *, kg=None, said=None, conversation_id=None):
    """작성 입력에 칸과 처리 줄을 넣는다. 칸 차례: 질문 → 처리 → 기존 칸 → 학생이 말한 값 → 이수 내역 두 칸."""
    result, courses = grad
    rest = {k: v for k, v in user.items() if k not in ('질문', '처리')}
    before = user.get('처리')
    sel = sel if sel is not None else {}
    said = list(said) if said else [user.get('질문') or '']
    items = stated(kg, sel, said, conversation_id)
    base = NOTE_STATED if items else NOTE
    if route == 'PERSONAL' and before in (route_note, None):
        note = base
    else:
        note = base if not before else base + ' 질문이 학생 본인의 이수 내역과 상관없으면: ' + before
    out = {'질문': user['질문'], '처리': note, **rest}
    if items:
        shown = _shown(items, len(said), result)
        out[STATED_KEY] = {'값': shown}   # 묶음(dict) — writer.enforce_budget이 덜어 내지 않음
        sel['grad_stated'] = shown
    # 목록이 아니라 묶음(dict)으로 둔다 — writer.enforce_budget은 목록 칸의 항목만 덜어 내므로 이 칸들은 줄이지 않는다
    from . import grad_focus
    from . import grad_lists
    when = grad_lists.terms(kg, sel or {}, user, result, courses) if kg else grad_focus.own_terms(courses, '%s %s' % (user.get('질문') or '', user.get('질문 풀이') or ''))   # [12-25]
    if when: out[TERM_KEY] = when
    marks = grad_focus._grades(courses, '%s %s' % (user.get('질문') or '', user.get('질문 풀이') or ''), kg if result.get('결론') != '판정하지 않음' else None)   # [12-25] 'P인데 학점 들어가요?'
    if marks and kg and result.get('결론') != '판정하지 않음' and grad_lists._AGAIN.search('%s %s' % (user.get('질문') or '', user.get('질문 풀이') or '')):   # [12-25 F169] 'W 뜬 전공, 꼭 다시 들어야 하는 거야?'
        got = {c.get('학수번호') for c in courses if (c.get('성적') or '').strip().upper() in G.PASS_GRADES}
        left = {c['과목명']: grad_lists.C.must_take(kg, c) for c in courses if (c.get('성적') or '').strip().upper() in marks and (c.get('성적') or '').strip().upper() not in G.PASS_GRADES and c.get('학수번호') not in got}
        if left and len(left) <= grad_lists.GR.MAX_COURSES: marks['그 과목을 꼭 다시 이수해야 하는지'] = left
    if marks: out[GRADE_KEY] = marks
    out[JUDGE_KEY] = {'판정': _rows(result)}
    out[COURSE_KEY] = {'과목': [_course(c) for c in courses]}
    return out


# [12-22 P262 v — 사용자 "고치고 확인", 설계 8절, P284] 졸업 전체 단정만 잡는다. '교양 졸업 요건은 모두 충족'처럼 '졸업 요건' 바로 앞 낱말이
# 엔진이 판정한 요건 이름의 머리(교양·전공필수 …, 이 학생의 판정 결과 '요건별'에서 가져옴 — 새 낱말 목록 아님)이면 요건 하나의 문장이라 막지 않는다.
# 그 요건 값이 엔진과 맞는지는 확정값 검사가 본다. 졸업 가능·졸업할 수 있는 꼴과 꾸밈 없는 '졸업 요건(을) 모두 충족'은 그대로 잡는다.
_WHOLE_YES = re.compile(r'졸업(?:이|을|도)?\s*가능(?!\s*(?:여부|한지|할지))|졸업할\s*수\s*있(?!는지|을지)')
_REQ_YES = re.compile(_NOT_WHOLE + r'졸업\s*요건(?:을|이|은|도)?\s*(?:모두\s*|전부\s*|다\s*)?(?:충족|만족)'
                      r'(?:했|하셨|합니다|하였|되었|됐|됩니다|된다|된\s*것|된\s*상태|하는\s*것으로)')


def _heads(result):
    """엔진 요건 이름의 첫 낱말(졸업으로 시작하는 것은 뺌 — '졸업 졸업 요건'은 없음)."""
    names = (str(r.get('요건') or '').split() for r in (result or {}).get('요건별') or [])
    return {w[0] for w in names if w and not w[0].startswith('졸업')}


# [12-22 P262 w, 설계 9절] '전공필수 3학점 부족과 데이타통신 미이수 외에는 확인된 졸업요건을 모두 충족'(real2 Q08_2): 이 학생 엔진 판정의 부족 요건·빠진 과목·영역을
# 예외로 둔 문장은 졸업 전체 단정이 아니다. 부족한 것의 이름은 엔진 판정에서 가져오고, 그 이름과 '졸업 요건 충족' 사이에 예외를 나타내는 말이 있을 때만.
# 이름 없이 예외만 말하거나, 부족을 말하고도 예외로 두지 않은 문장, 졸업 가능·졸업할 수 있는 꼴은 그대로 잡는다.
_EXCEPT = re.compile(r'(?:이외|외에|외의|외엔|외는|제외|빼고|뺀|말고)')


def _lacking(result):
    out = []
    for r in (result or {}).get('요건별') or []:
        if r.get('결과') == '부족':
            out += [r.get('요건')] + list(r.get('빠진 과목') or []) + list(r.get('빠진 영역') or [])
    return [_flat(x) for x in out if x]


def _excepted(before, lacking):
    for m in _EXCEPT.finditer(before):
        if any(n in _flat(before[:m.start()]) for n in lacking):
            return True
    return False


def _whole(sentence, heads, lacking=()):
    if _WHOLE_YES.search(sentence):
        return True
    for m in _REQ_YES.finditer(sentence):
        if heads and not lacking and (re.search(r'확인(?:한|된|\s*가능한|할\s*수\s*있는)', sentence[:m.start()]) or any(h in sentence[:m.start()] for h in heads)): continue   # [12-23 fix4]
        before = sentence[:m.start()].rstrip().split()
        if (not before or before[-1].strip('·,()"\'') not in heads) and not _excepted(sentence[:m.start()], lacking):   # 앞 낱말이 요건 이름 머리가 아니고 부족한 것을 예외로 두지도 않으면 졸업 전체
            return True
    return False


def check(answer, grad):
    """엔진 결론이 '확인한 요건 모두 충족'이 아닌데 답이 졸업 전체를 할 수 있다고 단정하면 내보내지 않는다(writer.WITHHOLD와 같이 다룸)."""
    if not grad or not str(answer or '').strip():
        return []
    if grad[0].get('결론') == '확인한 요건 모두 충족':
        return []
    heads, lacking = _heads(grad[0]), _lacking(grad[0])
    hits = [s.strip()[:120] for s in re.split(r'(?<=[.!?。])\s+|\n+', answer) if _whole(s, heads, lacking) and not _SKIP.search(s)]
    return [{'kind': 'GRAD_VERDICT_BEYOND_JUDGMENT', 'values': hits}] if hits else []


def check_old(answer, grad):
    """[P262 v 확인용] u판까지의 검사 그대로(대조에만 씀)."""
    if not grad or not str(answer or '').strip():
        return []
    if grad[0].get('결론') == '확인한 요건 모두 충족':
        return []
    hits = [s.strip()[:120] for s in re.split(r'(?<=[.!?。])\s+|\n+', answer) if _YES.search(s) and not _SKIP.search(s)]
    return [{'kind': 'GRAD_VERDICT_BEYOND_JUDGMENT', 'values': hits}] if hits else []


# ───────────── [12-22 P262 s — 사용자 "구조 바꾸기로 진행하자"] ① 고르기: 대상·물은 것 칸(설계 구조설계_본인질문_20261222.md) ─────────────
# 이수 내역이 있는 대화만 고르기 출력 형식에 두 칸을 더하고, 마지막 사용자 메시지 맨 앞에 칸 뜻을 적는다(형식의 칸 설명은 모델이 못 봄 — 설계 5절 2).
# 이수 내역이 없으면 형식 객체·메시지를 그대로 둔다(운영 h15ps와 0바이트 차이). 꼴 A: 사실+칸 맨 앞, B: 사실+칸 맨 끝, C: 사실 없이 칸 맨 앞.
SEL_VARIANT = 'A'
SELECTION_ONLY = False   # 1단계 측정 묶음에서만 True(고르기 결과만 돌려줌 — 운영·3단계 묶음에는 없음)
TARGETS = ('본인 기록', '규정', '둘 다', '다른 사람')
TARGET_KEY, ASKED_KEY = '질문 대상', '물은 것'
_FACT = '[화면 입력] 학생이 화면에서 자기 이수 내역(와글 전체 성적 열람)을 넣었다. 프로그램이 그 이수 내역을 졸업 요건과 대조해 두었고, 물은 값은 프로그램이 계산한다.\n'
_FIELDS = ('[출력 칸 "질문 대상"·"물은 것"] "질문 대상"은 이번 질문이 무엇을 묻는지: '
           '"본인 기록"(질문하는 학생 자기의 이수 실적 — 자기가 들은 과목·학점, 자기 졸업 요건 충족·졸업 여부) / '
           '"규정"(학생 기록과 상관없이 정해진 기준·과목 정보·제도) / "둘 다"(한 질문에서 기준과 자기 실적을 함께 물음) / '
           '"다른 사람"(친구·다른 학생·가상의 학생 이야기). 앞 대화를 잇는 짧은 질문은 앞 질문의 대상을 이어 정한다. '
           '"물은 것"은 질문 대상이 본인 기록·둘 다일 때 학생 기록에서 알고 싶은 것(최대 3개, 규정·다른 사람이면 빈 목록): '
           '"연산"(전체 판정·충족 여부·학점·과목 수·과목 목록·이수 여부·부족한 것·기준보다 넘은 것·확인 못 한 것·가정)과 "항목"(요건 이름, 과목 하나면 "과목", 졸업 전체면 "전체"). '
           '과목 하나를 물으면 "과목 언급"에 학생이 쓴 과목 이름 그대로. "~을 들으면/빼면"처럼 가정하면 연산 "가정"과 "가정"에 더할 과목·뺄 과목·더할 학점.')


def _asked_format(kg):
    from . import grad_compute as C
    items = list(C.items(kg))
    sup = {'type': 'object', 'additionalProperties': False, 'required': ['더할 과목', '뺄 과목', '학점'], 'properties': {
        '더할 과목': {'type': 'array', 'maxItems': 4, 'items': {'type': 'string', 'minLength': 1, 'maxLength': 40}},
        '뺄 과목': {'type': 'array', 'maxItems': 4, 'items': {'type': 'string', 'minLength': 1, 'maxLength': 40}},
        '학점': {'type': 'array', 'maxItems': 3, 'items': {'type': 'object', 'additionalProperties': False, 'required': ['항목', '학점'],
                 'properties': {'항목': {'enum': items}, '학점': {'type': 'number'}}}}}}
    one = {'type': 'object', 'additionalProperties': False, 'required': ['연산', '항목', '과목 언급', '가정'], 'properties': {
        '연산': {'enum': list(C.OPS)}, '항목': {'enum': items},
        '과목 언급': {'anyOf': [{'type': 'string', 'minLength': 1, 'maxLength': 40}, {'type': 'null'}]},
        '가정': {'anyOf': [sup, {'type': 'null'}]}}}
    return {'enum': list(TARGETS)}, {'type': 'array', 'maxItems': 3, 'items': one}


def selection_format(fmt, kg, state):
    """이수 내역이 있으면 두 칸을 더한 형식 사본, 없으면 받은 형식 그대로(같은 객체)."""
    if not _valid(state):
        return fmt
    target, asked = _asked_format(kg)
    new = {TARGET_KEY: target, ASKED_KEY: asked}
    order = list(fmt['required'])
    order = order + [TARGET_KEY, ASKED_KEY] if SEL_VARIANT == 'B' else [TARGET_KEY, ASKED_KEY] + order
    props = dict(fmt['properties'], **new)
    return dict(fmt, required=order, properties={k: props[k] for k in order})


def selection_note(state, conversation_id=None, previous=0):
    """이수 내역이 있으면 마지막 사용자 메시지 맨 앞에 줄 글(꼴 C는 입력 사실 문장 없이 칸 뜻만), 없으면 None."""
    if not _valid(state):
        return None
    from . import grad_focus   # [12-23 ①] 앞 질문을 어떻게 이해했는지(첫 질문은 빈 글)
    return (_FACT if SEL_VARIANT in ('A', 'B') else '') + _FIELDS + grad_focus.seen_note(conversation_id, previous)


def selection_only_reply(kg, sel, attempts, model_calls, timings, began):
    """[1단계 측정 묶음 전용] 고르기 결과만 돌려준다(작성 호출 없음)."""
    import time
    return {'service_mode': 'LOCAL_GRAPH_V2_PROTOTYPE', 'answer_contract': 'P262S_SELECTION_ONLY', 'answer_status': 'SELECTION_ONLY',
            'answer_text': '(1단계 측정: 고르기만)', 'graph_fact_text': '',
            'request_record': {'interpretation_attempts': attempts, 'semantic_frame': sel},
            'evidence': {'node_ids': [], 'sources': []}, 'model_calls': model_calls, 'model_call_count': len(model_calls),
            'stage_timings': timings, 'backend_seconds': round(time.perf_counter() - began, 3), 'graph_snapshot_id': kg.sha256,
            'model_failure_fallback': False, 'final_screen_measured': False}


# ───────────── [12-22 P262 s] ②③ 계산·작성 입력: 대상이 본인 기록·둘 다일 때만 붙이고, 작성은 물은 값만 받음 ─────────────
OWN, BOTH = '본인 기록', '둘 다'
COMPUTED_KEY = '계산한 값'
NOTE_OWN = ('학생이 화면에서 넣은 이수 내역으로 프로그램이 이번 질문에서 물은 값을 계산했다("계산한 값"). 그 값으로만 답하고 다시 계산하거나 다른 요건을 덧붙이지 않는다. '
            '결론이 "확인한 요건 모두 충족"이 아니면 졸업할 수 있다고 쓰지 않는다. 결론이 "판정하지 않음"이면 그 이유를 밝히고 2026 기준과 견주지 않는다. '
            '이수 여부가 "이름을 찾지 못함"이면 그 과목을 찾지 못했다고 쓴다. 계산은 학생이 넣은 이수 내역이 맞다는 전제의 결과다.')
NOTE_OWN_STATED = (' 학생이 이번 질문이나 앞 대화에서 자기 학점·영역·과목 값을 말했으면("학생이 말한 값" — 같은 요건은 나중에 말한 값) 질문이 그 값을 전제로 물을 때 '
                   '그 전제로 결론을 쓰고 계산한 값으로 바꾸지 않으며, 값이 다르면 결론 뒤에 두 값을 밝힌다.')
NOTE_BOTH = (' 질문이 묻는 기준·규정은 "근거"로, 학생 본인의 값은 "계산한 값"으로 답한다.')
_KEEP_OWN = ('질문', '이번 질문에 적용한 사용자 조건')
_NO_ATTACH_ROUTES = ('GUARD', 'SERVICE', 'OUT_OF_SCOPE')


def target(sel):
    t = (sel or {}).get(TARGET_KEY)
    return t if t in TARGETS else None


def wanted_s(sel, route, state):
    """s판: 대상이 본인 기록·둘 다면 붙임(경로 GUARD·SERVICE·OUT_OF_SCOPE 제외). 대상 칸이 없으면(형식 밖) i판 규칙."""
    if not _valid(state):
        return False
    t = target(sel)
    if t is None:
        return wanted(sel, route, state)
    why = ('질문 대상 ' + t if t not in (OWN, BOTH) else '경로 ' + str(route) if route in _NO_ATTACH_ROUTES else None)
    sel['grad_attach'] = {'붙임': why is None, '질문 대상': t, **({'안 붙인 이유': why} if why else {})}
    return why is None


def _asked(sel):
    out = []
    for a in (sel or {}).get(ASKED_KEY) or []:
        if isinstance(a, dict) and a.get('연산'):
            out.append({k: a.get(k) for k in ('연산', '항목', '과목 언급', '가정') if a.get(k) not in (None, [], {})})
    return out


def attach_s(user, grad, route, route_note, sel, *, kg, said, conversation_id, state):
    """→ (작성 입력, 경로). 대상 칸이 없거나 물은 것이 비면 i판 attach 그대로."""
    from . import grad_compute as C
    t, asked = target(sel), _asked(sel)
    if t not in (OWN, BOTH) or not asked:
        return attach(user, grad, route, route_note, sel, kg=kg, said=said, conversation_id=conversation_id), route
    result, courses = grad
    computed = C.compute(kg, state, result, courses, asked)
    sel['grad_computed'] = computed
    said = list(said) if said else [user.get('질문') or '']
    items = stated(kg, sel, said, conversation_id)
    new_route = 'PERSONAL' if route in ('CLARIFY', 'NO_EVIDENCE') and t == OWN else route
    if new_route != route:
        sel['route_from_grad'] = route
    note = NOTE_OWN + (NOTE_OWN_STATED if items else '')
    if t == OWN:
        out = {'질문': user['질문'], '처리': note, TARGET_KEY: t, ASKED_KEY: asked, COMPUTED_KEY: computed}
        for k in _KEEP_OWN[1:]:
            if k in user: out[k] = user[k]
    else:
        before = user.get('처리')
        rest = {k: v for k, v in user.items() if k not in ('질문', '처리')}
        tail = '' if route == 'PERSONAL' or not before else ' 규정 부분은: ' + before
        out = {'질문': user['질문'], '처리': note + NOTE_BOTH + tail, **rest, TARGET_KEY: t, ASKED_KEY: asked, COMPUTED_KEY: computed}
    if items:
        shown = _shown(items, len(said), result)
        out[STATED_KEY] = {'값': shown}
        sel['grad_stated'] = shown
    return out, new_route


_NUM = re.compile(r'\d+(?:\.\d+)?')


def asked_missing(answer, user):
    """④ 기록만(내보내기는 막지 않음): 계산한 값에 숫자가 있는데 답에 그 숫자가 하나도 없으면."""
    comp = (user or {}).get(COMPUTED_KEY)
    if not comp or not str(answer or '').strip():
        return []
    import json as _j
    nums = {n for n in _NUM.findall(_j.dumps(comp, ensure_ascii=False)) if n not in ('0',)}
    got = set(_NUM.findall(str(answer)))
    return [{'kind': 'GRAD_ASKED_VALUE_MISSING', 'values': sorted(nums)[:10]}] if nums and not (nums & got) else []


# [12-22 P262 x — 사용자 "고치고 다시 재기", 설계 10절] w판 + 칸 이름 '이수 내역' + 값표 짧은 꼴(grad_short.py).
# [12-22 P262 w — 사용자 "고치기 진행"·"원인 먼저 고치기", 설계 9절] v판 + 값표 채우기(P285·P286, table fill=True) + check 예외 꼴 + 답 아래 '내 기록'(own_record, 모델 요청에 넣지 않음).
# [12-22 P262 v — 사용자 "고치고 확인", 설계 8절] u판 + P284(check: 졸업 전체 단정만).
# [12-22 P262 u — 사용자 "한번더재보자", 설계 7절] t판 + 세 가지: ① 본인 기록·둘 다에 질문 풀이(i판 자리) ② 본인 기록이면 전체목록표시 선택지 닫음(no_catalog) ③ 값표 과목 줄에 학수번호·성적.
# ───────────── [12-22 P262 t — 사용자 "작게 ㄱㄱ", 설계 6절] 세부 고르기(물은 것)를 쓰지 않고 본인 값표 전체를 준다 ─────────────
# 고르기 요청·형식은 s판 꼴 A 그대로(저장된 꼴 A 고르기 출력을 그대로 쓰기 위해 — 같은 바이트). 작성 입력만 바꾼다:
#   본인 기록: 질문 + 처리 + 앞 대화 + 본인 값표(+ 학생이 말한 값, 이번 질문에 적용한 사용자 조건). 규정 근거·질문 풀이는 뺌.
#   둘 다: 위 + 규정 근거(i판 칸 그대로, 질문 풀이만 뺌).
#   규정·다른 사람·대상 칸 없음: i판 wanted·attach 그대로.
# 작성 모델은 원래 앞 대화를 받지 않는다(writer.body는 질문 칸 JSON 하나) — 질문 풀이를 빼면 짧은 후속의 가리킴을 풀 곳이 없어,
# 설계 표의 '앞 대화'를 '앞 대화' 칸(이 대화의 앞 질문·답 원문, 묶음 dict라 한도 처리에서 덜리지 않음)으로 넣는다(설계 6절 덧붙임).
TABLE_KEY, HISTORY_KEY = '이수 내역', '앞 대화'   # [P262 x, 설계 10절 1] 답에 옮겨져도 학생이 아는 말
NOTE_T = ('학생이 화면에서 넣은 이수 내역으로 계산한 값이 "이수 내역"에 있다. 학생 본인의 값은 여기에서 찾아 그대로 쓰고 다시 계산하지 않는다. '
          '"앞 대화"는 이번 질문이 무엇을 가리키는지 알아내는 데만 쓰고, 값은 "이수 내역"의 값을 쓴다. '
          '결론이 "확인한 요건 모두 충족"이 아니면 졸업할 수 있다고 쓰지 않는다. 결론이 "판정하지 않음"이면 그 이유를 밝히고 2026 기준과 견주지 않는다. '
          '여기에 없는 값은 확인하지 못했다고 쓴다.')
NOTE_T_UNJUDGED = ('학생이 화면에서 넣은 이수 내역의 값이 "이수 내역"에 있다. 학생 본인의 과목·학점은 여기에서 찾아 그대로 쓰고 다시 계산하지 않는다. '
                   '"앞 대화"는 이번 질문이 무엇을 가리키는지 알아내는 데만 쓰고, 값은 "이수 내역"의 값을 쓴다. '
                   '이 챗봇은 %(year)s학번 %(dept)s 단일전공 학생의 졸업 요건만 판정하고, 이 학생은 "판정하지 않는 이유"에 해당해 판정하지 않는다. '
                   '졸업 요건을 채웠는지·얼마나 남았는지·적용되는 기준을 물으면 이 이유로 판정하지 않는다고 밝히고, %(year)s 기준이나 경과조치의 학점과 견주어 충족·부족을 말하지 않는다. '
                   '이 학생에게 적용되는 기준이 자료에 없다고 단정하지도 않는다. 이수한 과목·학점을 물으면 "이수 내역"의 값으로 답한다. 여기에 없는 값은 확인하지 못했다고 쓴다.')   # [12-25 T5]
NOTE_T_STATED = (' 학생이 이번 질문이나 앞 대화에서 자기 학점·영역·과목 값을 말했으면("학생이 말한 값" — 같은 요건은 나중에 말한 값) 질문이 그 값을 전제로 물을 때 '
                 '그 전제로 결론을 쓰고 이수 내역의 값으로 바꾸지 않으며, 값이 다르면 결론 뒤에 두 값을 밝힌다.')
NOTE_T_BOTH = ' 질문이 묻는 기준·규정은 "근거"로, 학생 본인의 값은 "이수 내역"으로 답한다.'


_RULE_ASK = re.compile(r'(?:인정|포함|반영|산입|삭제)\S{0,2}\s*(?:되|된|될|됨|돼|받|하)|가능|되는[가지]|되나|될까|돼|(?<!줄\s)(?<!줄)수\s*있|지워|규정|인정\s*(?:방법|절차|신청|기준|상한|여부)')   # [12-25 F205] '다른 대학에서 이수한 과목도 인정되는가?'는 본인 기록이 아니라 규정 — 자료에 없다는 안내를 지키게. [F209] '무엇이 있는가'·'알려줄 수 있는가'는 규정을 물은 것이 아님


# [12-25 F223] '심층상담은'·'대학영어1은'·'균형은'처럼 무엇에 대한 것인지만 말한 이어 묻기: 무엇을 묻는지는 앞 질문에 있는데 '규정'으로 읽히면 앞 대화도 내 기록도 없이 과목 설명만 함
_TOPIC = re.compile(r'^\s*(?:그럼|그러면|그리고)?\s*[^\s?!.]{1,14}(?:\s+[^\s?!.]{1,10}){0,2}(?:은|는|도)\s*요?\s*[?？~.]*\s*$')
_OTHER_TYPE = re.compile(r'편입|전과|재입학|부전공|복수\s*전공|연계\s*전공|융합\s*전공')
NOTE_TOPIC = ' 이번 질문은 무엇에 대한 것인지만 말했다. 무엇을 묻는지는 "앞 대화"의 질문에서 이어 받아 그 물음에 답하고, 그 과목·요건에 대한 학생의 이수 기록(이수 기록이 없으면 없다는 것)도 함께 쓴다.'


def topic_only(sel, route, state, question, conversation):
    if route not in ('LOOKUP', 'CLARIFY', 'NO_EVIDENCE', 'PERSONAL') or not _history(conversation) or not (sel.get('nodes') or sel.get('courses')) or not _TOPIC.search(question or '') or _OTHERS.search(question or ''): return False
    return not _OTHER_TYPE.search('%s %s' % (question, sel.get('question_resolved') or '')) and wanted(sel, 'LOOKUP', state)


def wanted_t(sel, route, state, question='', conversation=None):
    """t판: 대상이 본인 기록·둘 다면 붙임(경로 GUARD·SERVICE·OUT_OF_SCOPE 제외). 규정·다른 사람·대상 칸 없음은 i판 규칙(늘 붙임)."""
    if not _valid(state):
        return False
    t = target(sel)
    if t == '규정' and route in ('CLARIFY', 'NO_EVIDENCE') and not any(sel.get(k) for k in ('nodes', 'courses', 'cypher')):   # [12-25 F193] 'P로 받은 과목 뭐뭐야'에 P가 무엇이냐고 되물음
        from .grad_focus import MINE
        if MINE.search(sel.get('question_resolved') or '') and not _RULE_ASK.search(sel.get('question_resolved') or ''): sel[TARGET_KEY] = t = OWN; sel['대상을 본인 기록으로'] = True
    if t == '규정' and topic_only(sel, route, state, question, conversation): sel['주제만 말한 이어 묻기'] = True; return True
    if t not in (OWN, BOTH):
        return wanted(sel, route, state)
    why = '경로 ' + str(route) if route in _NO_ATTACH_ROUTES else None
    sel['grad_attach'] = {'붙임': why is None, '질문 대상': t, **({'안 붙인 이유': why} if why else {})}
    return why is None


# [12-24 이해단계-2] 앞 질문이 본인 이야기였는데 '규정'으로 읽힌 이어 묻기에는 앞 대화와 본인 값을 '둘 다' 꼴로 줌(잘못 읽혔을 때 작성이 바로잡을 수 있게). 고르기 요청은 그대로.
# 모든 '규정' 질문에 주는 넓은 꼴도 쟀으나(이미 본 537턴) 순수 규정 질문에서 얻은 것이 없고 일반 질문 5턴이 나빠져(실행 전 기준 3턴) 좁힘.
RULE_WITH_TABLE = True
_TOTAL_IF = re.compile(r'(?:들으면|이수하면|통과하면|따면|채우면|하면|받으면).{0,14}(?:몇\s*학점|학점.{0,4}(?:돼|되|얼마)|총\s*학점)')


def course_names(kg, state):
    """이수 내역의 과목 가운데 편성표에 없는 것(학수번호도 이름도)의 이름. 표기만 다른 같은 과목(데이터통신)은 학수번호가 편성표에 있어 빠진다."""
    if not _valid(state): return []
    codes, names = {n['attrs'].get('code') for n in kg.courses.values()}, {_flat(n['name']) for n in kg.courses.values()}
    return [str(c.get('과목명')) for c in state['transcript'].get('courses') or [] if c.get('과목명') and c.get('학수번호') not in codes and _flat(c['과목명']) not in names]


def _says_other(kg, said):
    """대화에서 이 교육과정에 적용되지 않는 전공유형을 말했는가 — 부르는 말은 16쪽 표의 이수유형 칸(부전공·복수전공·연계전공·융합전공)과 네 글자의 줄임말(복전). 항목 이름은 넷을 묶은 말이라 대화에 그대로 나오지 않는다.
    띄어 쓴 꼴('복수 전공')과 줄임말은 낱말이 시작하는 자리에서만 본다('전부 전공인가요'·'금융 전공'·'과연 전공이'가 걸리지 않게)."""
    text = ' '.join(map(str, said or []))
    names = {_flat(f.get('value')) for i, n in kg.nodes.items() if n['kind'] == '전공유형' and not kg.applies(i) for f in n.get('facts') or [] if f.get('label') == '표의 이수유형'} - {''}
    return any(x in text or re.search(r'(?<![가-힣])' + r'\s*'.join(map(re.escape, x)), text) for x in names) \
        or any(re.search(r'(?<![가-힣])' + re.escape(x[0] + x[2]), text) for x in names if len(x) == 4)


def other_major(kg, sel, state, utterance):
    """[12-25 P288·P290] 본인 기록을 물으면서 이 교육과정에 적용되지 않는 전공유형(그래프에서 읽음 — 부전공·복수·연계·융합)을 골랐고 질문이 적용되는 유형(단일전공)을 말하지 않았으면
    이 질문에서는 졸업학점조회에 다전공으로 적힌 학생과 같게 판정하지 않는다(엔진의 '판정하지 않음' 길 그대로). 저장된 이수 내역은 바꾸지 않는다."""
    if not _valid(state) or target(sel) not in (OWN, BOTH): return state
    types = [i for i in sel.get('nodes') or [] if i in kg.nodes and kg.nodes[i]['kind'] == '전공유형']
    if not types or any(kg.applies(i) for i in types): return state
    dept = _flat(kg.curriculum.get('학과')); ask = _flat(utterance)
    if any(x and x in ask for i, n in kg.nodes.items() if n['kind'] == '전공유형' and kg.applies(i) for x in (_flat(n['name']), _flat(n['name']).replace(dept, ''))): return state
    jolup = dict(state['jolup']) if isinstance(state.get('jolup'), dict) else {}
    sel['다전공으로 봄'] = [kg.nodes[i]['name'] for i in types]
    return dict(state, jolup=dict(jolup, 다전공='복수전공'))


_ME = re.compile(r'(?<![가-힣A-Za-z])(?:나|난|내|내가|나는|저|저는|제|제가|저도|나도|저의|나의|지금|지금까지|현재|현재까지|여태|여태까지|들은|이수한|딴)(?=\s)|채웠|채운|땄')
_MY_VALUE = re.compile(r'몇\s*(?:학점|과목|개)|얼마|합계|궁금|정리|보여|알려|채웠|채운|다\s*들|충족|부족|남았|모자')
_RULE_WORD = re.compile(r'야\s*(?:해|하|돼|되|된|한|합|됩|졸업)|까지\s*(?:인정|들을|신청)|인정\s*(?:되|돼|받을)|최대|상한|신청|교육과정|\d\s*학번|해야|되야|돼야|들어야|필요|최소|기준|원래|규정|있어야|하려면')


_OWN_SAID = re.compile(r'받은|받았|재수강\s*(?:했|한)|수강\s*(?:했|한)|신청\s*(?:했|한)|부족|모자|더\s*(?:들|필요|채)|남음|남은|남아|남았|채웠|채운|들은|들었|이수한|충족|딴|땄')
_ALSO = r'\s*(?:아\s*|그리고\s*|그럼\s*|그러면\s*|또\s*|이번엔\s*|이번에는\s*|이번엔\s*|다음은\s*)*%s(?:\s*쪽)?(?:은|는|도|이랑|랑)?(?:요|이요|여|이여|용)?\s*(?:좀\s*)?(?:알려\s*줘|알려\s*주세요|말해\s*줘|말해\s*주세요|보여\s*줘|보여\s*주세요|궁금해?요?|어때|어떤데|얼마\S{0,3}|몇\s*(?:학점)?(?:이야|이에요|예요|인데|이지|이죠|이니|임|인가요|인지|이나)?)?(?:요)?[\s?.!~ㅋㅎㅠ]*$'


_HAD = re.compile(r'(?:들은|들었던|받은|받았던|이수한|수강한|나온|뜬|맞은|채운|로\s*(?:들어간|잡힌|찍힌|처리된|분류된))\s*(?:(?:전공|교양|전필|전선|기교|균교|확교|기초|균형|확대|필수|선택)\S*\s*){0,2}(?:과목|거|것|게|건|수업|(?:전공|교양|전필|전선|기교|균교|확교)(?=\s*(?:뭐|뭔|있|몇|알려|보여|말해|목록)))')   # [12-25 F319] 'C 받은 전공 있어?'에 어떤 기준의 C냐고 되물음
_LOOSE_HAD = re.compile(r'(?<![+0가-힣A-Fa-f])\s*나온\s|로\s*분류된\s')   # [12-25 F316] '로드맵에 나온 과목'·'전공필수로 분류된 과목' — 성적을 말하지 않으면 편성표 이야기
_SUM_OF = re.compile(r'더하면|더해서|합치면|합쳐|합하면|합해서|합계')
_HAD_WHAT = re.compile(r'(?:뭐|뭘|무슨|어떤|몇)\S*\s*(?:\S+\s*){0,2}?(?:들었|이수했|수강했|땄|받았|채웠|때웠)(?!어야|으면|어도)')   # [12-25 F292] '열린사고와표현 뭐로 채웠지'·'확대교양으로 들어간 과목 뭐 있어?'를 영역의 과목 목록으로 답함
_ABOUT_RULE = re.compile(r'(?:뭐|무엇|무슨\s*\S+|어떤\s*\S+|어디)\S{0,2}(?:로|에)\s*(?!\s*(?:들어가\s*있|돼\s*있|되어\s*있|잡혀|찍혀|인정됐|인정되었|들어갔))|어떻게|어떡|들어가(?!\s*있|\s*져\s*있)|쳐\s*(?:주|줘|져)|치나|치는|세는지|세나요|셈(?:해|하는)|계산(?:되|돼|하는\s*(?:법|방법|방식))|(?:성적표|기록)\S*\s*(?:계속\s*)?남|지워|삭제|보통|다들|대부분|평균\s*적|대체로|학점교류|편입|전적')   # [12-25 F284] 들은 과목이 어떻게 되는지·남들은 어떤지 = 규정이나 일반
_WHICH = re.compile(r'뭐|뭔|무엇|무슨|어떤|목록|알려|보여|말해|몇\s*(?:개|과목)|있(?:어|나|지|는지|었|을까)')
_AS_IF = re.compile(r'(?:이수|수강)(?:했을\s*때|한\s*경우|하면|했다면)|들(?:었을\s*때|은\s*경우|으면|었다면)')
_TOOK_ASK = re.compile(r'(?:들었|이수했|수강했|땄)(?:는데|고|거든|어서?|으니까?|음|습니다|어요)[^?]{0,40}(?:몇\s*학점|얼마)')
_NOT_HAD = re.compile(r'재수강|인정|가능|대체|면제|규정|기준|필요|해야|돼|되[나는지]|될|친구|선배|동생|후배|동기|다른\s*(?:사람|학생)|교육과정|학번|안\s*(?:들|받)|못|(?<![볼알줄])\s*수\s*있')


# [12-25 F284] 남 이야기, 자기소개로 앞에 붙인 말('저 3학년인데 …', '제가 찾아봤는데 …'), 요건 이름을 바로 꾸미는 '제·내·나'
_OTHERS = re.compile(r'(?<![가-힣])(?:친구|선배|동생|후배|동기|오빠|언니|누나|형|남친|여친|룸메|룸메이트|걔|쟤|얘)(?:네|들)?(?:은|는|이|가|도|의|한테|에게|꺼|거|랑|하고|\s|[?.,!~]|$)|다른\s*(?:사람|학생|애)')
_ABOUT_ME = re.compile(r'(?<![가-힣])(?:나|난|저|전|내가|제가|나는|저는)\s*[^?]{0,20}?(?:인데요?|는데요?|거든요?|이고|이라서?|니까)(?:[\s,]+)')
_MY_NAME = re.compile(r'(?<![가-힣A-Za-z])(?:나|난|내|내가|나는|저|저는|제|제가|저도|나도|저의|나의|지금|현재)\s+(?:(?:지금|현재|이번에|그럼|총|전체|여태|그냥)\s+)?(?:전공|교양|전필|전선|기교|균교|확교|기초|균형|확대|졸업|학점|잔여|자유|이수|취득|총)')
_MY_TOOK = re.compile(r'(?<![가-힣])(?:지금까지|현재까지|여태까지|여태)|들은|들었|이수한|이수했|채웠|채운|땄|딴\s|남은|남았|부족|모자')
_MY_LIST = re.compile(r'(?:성적표|이수\s*내역|이수표)(?:에|에서|상에?)?\s*(?:있는|나온|적힌|올라온|찍힌|들어\s*있는|나와\s*있는)\s+[^?]{0,16}?(?:과목|수업|전필|전선|교양|거|것)(?![가-힣]*\s*(?:아닌|말고))[^?]{0,10}?(?:뭐|뭔|무엇|목록|알려|보여|말해|몇|정리|적어)|' r'(?<![가-힣])(?:내|제|나의|저의)\s+[^\s?]{1,12}(?:\s+(?:필수|선택|교양|학점))?\s*(?:과목|수업|강의)(?:들)?\S{0,2}\s*(?:들은\s*(?:거|것)\S{0,2}\s*)?(?:뭐|뭔|무엇|어떤|목록|리스트|다\s*(?:알려|보여)|전부|싹|알려|보여|말해|몇)')   # [12-25 F289]
_MANY_TOOK = re.compile(r'몇\s*학점\S{0,2}\s*(?:들었|들은|이수했|이수한|땄|채웠)')
_NAME_ONLY = re.compile(r'\s*(?:(?:그럼|그러면|그리고|아|또)\s+)*[^\s?]{1,14}(?:은|는|도|이랑|랑)\s*(?:요|여)?[\s?.!~]*')


# [12-25 F293] 새 질문에서 고르기가 잘못 읽은 꼴: 지금 듣는 과목 · 그 과목을 모두 통과하면 · '그거 들었잖아'
_NOW_ASK = re.compile(r'(?:지금|현재|이번\s*학기(?:에)?|이번에|요번(?:\s*학기)?(?:에)?)\s*(?:내가|제가|나|저|난|전)?\s*(?:듣는|듣고\s*있는|수강\s*중인|수강하는|수강하고\s*있는)\s*(?:거|것|게|건|과목|수업|학점|전공|교양|전필|전선|기교|균교|확교|자선)|(?:지금|현재|이번\s*학기(?:에)?|이번에|요번(?:\s*학기)?(?:에)?)\s*(?:내가|제가|나|저|난|전)?\s*(?:몇\s*학점|몇\s*과목|몇\s*개|뭐\S{0,2}|뭘|무슨\s*과목)\s*(?:듣고\s*있|듣는\s*(?:중|거)|듣지|수강\s*중)|수강\s*중인\s*(?:과목|거|것)')   # [12-25 F316] '지금 몇 학점 듣고 있어?'
_ALL_PASS = re.compile(r'(?:다|모두|전부|싹)\s*(?:통과|패스|붙|합격)\S{0,3}면')
_TOOK_CHECK = re.compile(r'(?:들었|이수했|수강했|땄|채웠)\s*(?:잖아|잖|죠|던가|나\s*(?:\?|$)|지\s*(?:\?|$|않|그|맞|응)|는데\s*(?:맞|그치)|(?:던|은|는)\s*거\s*맞)')
_THAT = re.compile(r'(?<![가-힣])(?:그거|그건|그것|그게|그걸|이거|이건|저거|그\s*과목|그\s*수업)')
_ROUTES = ('LOOKUP', 'PERSONAL', 'CLARIFY', 'NO_EVIDENCE')


_HOW_MANY_OF = r'\s*(?:(?:아|그럼|그러면|그리고|근데|그중에|그\s*중에?|거기서|지금)\s+)*%s(?:\s*(?:과목|학점))?\s*(?:은|는|이|도|만)?\s*(?:지금|총|다\s*해서|전부)?\s*(?:몇|얼마)\s*(?:개|과목|학점)?\s*(?:들었|들은|남았|남은|채웠)?\S{0,5}[\s?.!~ㅋㅎㅠ]*'


_SHOW_GRADE = re.compile(r'성적\S{0,2}\s*(?:(?:쭉|다|전부|좀|한번|모두|싹|따로|하나씩)\s*)*(?:보여|알려|정리|뽑아|나열|말해|궁금|뭐\S{0,2}(?:야|였|지|임|예)|어때|어떻게\s*(?:받|나왔|되어|돼\s*있))')
_EACH_AREA = re.compile(r'영역\S{0,3}\s*(?:각각|별로|마다|하나하나|하나씩)|(?:각|네|4\s*개|모든)\s*영역')


def _area_credits(kg, q):
    """질문이 말한 묶음의 영역마다 규정이 학점 기준을 따로 정했는가(그래프의 영역 → 요건). 묶음을 말하지 않았으면 모름(None)."""
    from . import general_fix as GX
    areas = [a for _n, r in GX.said_requirements(kg, q) for g in kg.sources(r, '요건') for a in kg.targets(g, '구성') if kg.nodes[a]['kind'] == '영역']
    return any((kg.nodes[r]['attrs'] or {}).get('unit') == '학점' for a in areas for r in kg.targets(a, '요건')) if areas else None


_FILED_AS = re.compile(r'(?:뭐|뭘|무엇|어떤\s*\S+|무슨\s*\S+)(?:으)?로?\s*(?:잡혀|잡힌|잡혔|찍혀|찍힌|찍혔|적혀|기록돼|기록되)')
_SUM_ALL = re.compile(r'(?:그거|저거|이거|그것|저것|위에|아까|그\s*학점|나머지|다|전부|모두|싹)\S{0,2}\s*(?:다|전부|모두|싹)?\s*(?:더하|더한|더해|합치|합친|합쳐|합하|합한|합해|합산)')


_ROOM = re.compile(r'(?:앞으로|이제|지금(?:부터|에서)?)\s*(?:\S+\s*){0,3}?(?:몇|얼마)\S*\s*(?:학점\S*\s*)?(?:\S+\s*){0,1}?더|(?:앞으로|이제|지금(?:부터|에서)?)\s*(?:\S+\s*){0,2}?더\s*(?:몇|얼마)|(?:몇|얼마)\S*\s*(?:학점\S*\s*)?더\s*(?:인정|들어도|들을\s*수|들어야\s*상한)|더\s*(?:몇|얼마)\S*\s*(?:학점\S*\s*)?(?:인정|들어도)')


_FROM_MINE = re.compile(r'(?:들은|이수한|수강한|딴|취득한|들었던)\s*(?:거|것|게|과목|학점|수업)\S{0,2}?\s*(?:에서|중에?서?|가운데서?|기준)')
_WEIGHT = re.compile(r'비중|비율|차지|퍼센트|%')


_NEXT_MUST = re.compile(r'(?:다음|담)\s*학기[^?]{0,24}?(?:들을|들어야\s*(?:할|하는|되는|돼는|될|돼|해|되)|수강해야|이수해야)|(?:들을|들어야\s*(?:할|하는|되는|돼는|될|돼|해|되))[^?]{0,16}?(?:다음|담)\s*학기')


_ONLY_MORE = re.compile(r'(?<![\d.])(\d{1,2})\s*학점\s*(?:정도|쯤)?\s*(?:만\s*(?:(?:더|딱|추가로)\s*)*|더\s*)(?:들으면|들어도|채우면|이수하면|따면|하면|있으면)\s*(?:(?:그럼|이제|다|바로|그냥)\s*)*(?:되|돼|된|됨|졸업|끝|충분)')


def _reread(kg, sel, state, q, before, was, said):
    """[12-25 F293] → 다시 읽었으면 True. before는 본인 이야기인 앞 질문(아니면 빈 글), said는 바로 앞 질문."""
    if not _valid(state) or sel.get('route') not in _ROUTES or _OTHERS.search(q) or sel.get('courses'): return False
    from . import general_fix as GX, grad_record as GR
    kinds = lambda: {(kg.nodes.get(i) or {}).get('kind') for i in sel.get('nodes') or []}
    hearing = any(not str(c.get('성적') or '').strip() for c in state['transcript'].get('courses') or []); reading = str(sel.get('question_resolved') or '')
    def own(text, to=OWN):
        sel[TARGET_KEY] = to; sel['대상을 본인 기록으로'] = True; sel['풀이에서 되돌린 이름'] = {'앞': sel.get('question_resolved'), '뒤': None}; sel['question_resolved'] = '%s — %s' % (q.strip(), text); return True
    from . import grad_fill as F, grad_narrow as GN, grad_sums as GSU
    if target(sel) == '규정' and F._ALONG.search(q) and not re.search(r'규정|원래|보통|일반적|누구나|다른\s*(?:과|학과)|학번', q):      # [12-26 F463] '기초교양 채우면 교양도 다 끝나?'가 규정으로 읽혀 이 학생에게 남는 것을 말하지 않음
        whose = judged(kg, state); cell = F.along(kg, {'질문': q, '질문 풀이': ''}, whose[0], whose[1], None) if whose and whose[0].get('결론') not in (None, '판정하지 않음') else {}
        if cell: sel['list_courses'] = False; sel['cypher'] = None; return own('이수 내역을 넣은 학생 본인이 %s 모두 채우면 다른 요건까지 채워지는지 묻는다' % next(iter(cell)).split(' 채우면 ')[0])
    fit = F.supposed(kg, [x for x in (said if was in (None, OWN, BOTH) else '', q) if x], reading) if target(sel) == '규정' and not re.search(r'규정|원래|보통|일반적|누구나|다른\s*(?:과|학과)', q) else None
    if fit and G.scope(kg, G.view(state['transcript']), state.get('jolup') if isinstance(state.get('jolup'), dict) else None)['판정 대상']:   # [12-26 F362] '전공 다 채우면 졸업까지 뭐가 남아?'에 칸 없이 규정만
        kinds, what, _kept, _tail = fit; name = '·'.join(n for n, _i in kinds); sel['list_courses'] = False; sel['cypher'] = None
        return own('이수 내역을 넣은 학생 본인이 %s%s 모두 채웠다고 볼 때 %s 묻는다' % (name, '을' if (ord(name[-1]) - 44032) % 28 else '를', '그것으로 %s 요건이 끝나는지' % what[0] if isinstance(what, tuple) else {'학점': '졸업까지 몇 학점이 남는지', '무엇': '무엇이 아직 남는지', '합계': '이수한 학점이 모두 몇 학점이 되는지', '되는지': '졸업 요건이 모두 채워지는지'}[what]), BOTH if isinstance(what, tuple) else OWN)
    if target(sel) == '규정' and re.search(r'(?:딴|들은|이수한|취득한)\s*(?:학점|거|것|게|과목|수업)', q) and not re.search(r'같|달라|다르|다른|차이|왜|규정|원래|보통|일반적|누구나|학번', q) and GSU.counted_asked(q): sel['list_courses'] = False; sel['cypher'] = None; return own('이수 내역을 넣은 학생 본인이 지금까지 이수한 것이 모두 졸업학점으로 인정되는지 묻는다')      # [12-26 F508] '학교 다니는 동안 들은 거 다 인정돼?'
    only = _ONLY_MORE.search(q) if target(sel) == '규정' and not re.search(r'규정|원래|보통|일반적|누구나|학번|최대|상한|학기\s*(?:당|마다|에\s*\d)|매\s*학기|부전공|복수|복전|연계|융합|교직', q) else None
    if only:      # [12-26 F508] '타과 전공 12학점만 들으면 되지?'에 이미 들은 자유선택 6학점을 빼놓고 6학점 부족이라고 함
        n_, more_ = int(only[1]), '더' in only[0]; named_ = GX.said_requirements(kg, q); same_ = any((kg.nodes[i]['attrs'] or {}).get('value') == n_ for _x, i in named_)      # '교양 34학점만 들으면 돼?'는 기준을 물은 말
        if more_ or named_ and not same_ or not named_ and was in (OWN, BOTH) or re.search(r'(?:타|다른|딴)\s*(?:학\s*)?과', q): sel['list_courses'] = False; sel['cypher'] = None; return own('이수 내역을 넣은 학생 본인이 지금까지 이수한 것에 말한 %d학점을 더 이수하면 모자란 것이 모두 채워지는지 묻는다' % n_)
    if target(sel) == '규정' and not (_RULE_WORD.search(q) or _NOT_HAD.search(q) or _ABOUT_RULE.search(q) or re.search(r'교육\s*과정|편성|표|평가|[A-DF][+0]|재수강|등급|상대|절대', q)):   # [12-26 F370] '지금까지 들은거에서 전공 비중이 몇 퍼센트야?'에 졸업 기준의 비중(78 ÷ 130)을 답함
        mine_ = _FROM_MINE.search(q); weigh = _WEIGHT.search(q) and (GX.said_requirements(kg, q) or re.search(r'전공|교양|전필|전선|자유\s*선택', q))
        if mine_ and (_MY_VALUE.search(q) or weigh) or weigh and was != '규정' and not re.search(r'졸업|요건|기준', q):
            sel['list_courses'] = False; sel['cypher'] = None
            return own('이수 내역을 넣은 학생 본인이 지금까지 이수한 것에서 그 값이 얼마인지 묻는다%s' % ('' if mine_ or _ME.search(q) or re.search(r'학기|학년', q) else '. 졸업 기준의 비율도 함께 묻는다'))
    if target(sel) == '규정' and _NEXT_MUST.search(q) and {n for n, _i in GX.said_requirements(kg, q)} == {'전공필수'} and not re.search(r'수\s*있|편성|개설|열리|열려|표|교육\s*과정|규정|원래|보통|학번|최대|상한|최소', q): sel['cypher'] = None; sel['list_courses'] = False; sel['다음 학기 전필'] = True; return own('이수 내역을 넣은 학생 본인이 아직 이수하지 않은 전공필수 가운데 다음 학기에 들을 과목이 무엇이고 몇 과목 몇 학점인지 묻는다')   # [12-26 F405] '담학기가 3학년 1학긴데 그때 들을 전필은 몇개에요'에 이미 이수한 심층상담까지 5과목이라고 답함
    if target(sel) == '규정' and GN.missed_on_time(q): sel['list_courses'] = False; sel['cypher'] = None; return own('이수 내역을 넣은 학생 본인이 권장·편성 학기에 맞춰 이수하지 못한 과목이 무엇인지 묻는다')   # [12-26 F360] 학과 권장 교과목 3과목을 답함
    if target(sel) == '규정' and not (_RULE_WORD.search(q) or _NOT_HAD.search(q) or _ABOUT_RULE.search(re.sub(r'어떻게\s*(?:받|나왔)', ' ', q))):   # [12-25 F317] 과목마다의 성적·영역마다 몇 학점인지는 규정에 없고 이수 내역에 있다
        if _SHOW_GRADE.search(q) and not re.search(r'평점|등급|상대|절대|비율|언제|공시|발표|P\s*/\s*F', q): sel['list_courses'] = False; return own('이수 내역을 넣은 학생 본인이 이수한 그 과목들의 성적을 묻는다')
        if _EACH_AREA.search(q) and '학점' in q and _MY_VALUE.search(q) and _area_credits(kg, q) is False: return own('이수 내역을 넣은 학생 본인이 영역마다 몇 학점을 이수했는지 묻는다') if was in (OWN, BOTH) or _ME.search(q) or re.search(r'보여|들었|들은|이수했|채웠', q) else own('영역마다 정해진 이수 기준과, 이수 내역을 넣은 학생 본인이 영역마다 이수한 학점을 묻는다', BOTH)   # [F336]
    if target(sel) == '규정' and _FILED_AS.search(q) and len(GX.said_requirements(kg, q)) == 1 and (re.search(r'(?:혀|돼|되어)\s*있|힌|혔|기록', q) or _ME.search(q)) and not (_RULE_WORD.search(q) or _NOT_HAD.search(q) or re.search(r'표|원문|편성|규정|교육\s*과정|타\s*(?:과|학과)|다른\s*(?:과|학과|전공)|면(?=\s|$)|넘|초과|교류|계절', q)):   # [F336] [12-25 F322] '자유선택은 뭐로 잡혀있어요?'에 자유선택으로 인정되는 과목의 규정을 답함
        name, rid = GX.said_requirements(kg, q)[0]; sel['nodes'] = [rid]; sel['list_courses'] = False; sel['cypher'] = None; return own('이수 내역을 넣은 학생 본인이 이수한 과목 가운데 %s(으)로 잡혀 있는 과목이 무엇인지 묻는다' % name)
    if said and was in (OWN, BOTH) and target(sel) == '규정' and _SUM_ALL.search(q) and re.search(r'부족|모자|남[은았]|더\s*들|들어야|채워야|채우|맞춰|맞추', str(said)) and not GX.said_requirements(kg, q) and len(_flat(q)) <= 30:   # [12-25 F322] '(뭐 들어야 졸업요건 맞춰? → 27학점, 교양 6 …) 그 27이랑 저거 다 더한거랑 같은거야?'를 학년별 배분표로 읽음
        one = [(n, i) for n, i in GX.said_requirements(kg, str(said)) if n != '졸업학점']
        if len(one) == 1:   # [12-25 F336] '남은 전필 뭐야? → 그거 다 합치면 몇 학점이야?'는 남은 전공필수의 합
            sel['nodes'] = [one[0][1]]; sel['list_courses'] = False; sel['cypher'] = None; sel['conditions'] = []; sel['numbers'] = []; sel['물은 것'] = []
            return own('바로 앞 질문 "%s"에 이어, 이수 내역을 넣은 학생 본인에게 남은(모자란) %s 학점을 모두 더하면 몇 학점인지 묻는다' % (str(said).strip(), one[0][0]))
        sel['nodes'] = [GX.requirement_table(kg)['졸업학점']]; sel['list_courses'] = False; sel['cypher'] = None; sel['conditions'] = []; sel['numbers'] = []; sel['물은 것'] = []
        return own('바로 앞 답에서 말한, 이수 내역을 넣은 학생 본인의 모자란 학점들을 모두 더한 값과 졸업학점에서 모자란 학점이 같은지 묻는다')
    if target(sel) == '규정' and _ROOM.search(q) and re.search(r'인정|반영|산입|들어가|쳐|더\s*들어도|더\s*들을\s*수|상한', q) and len(GX.said_requirements(kg, q)) == 1 and not (_NOT_HAD.search(re.sub(r'인정|돼|되|들을\s*수\s*있\S*|들어야\s*상한', ' ', q)) or re.search(r'기준|규정|원래|최대(?!.{0,14}더\s*(?:들을|이수할|인정|딸))|상한(?!이|\S{0,2}\s*(?:까지|돼|되))|최소|신청|학기', q)):   # [12-25 F324] '교양 앞으로 몇 학점까지 더 인정돼?'에 상한 42학점만 답함
        return own('인정 상한과, 이수 내역을 넣은 학생 본인이 지금 이수한 학점에서 앞으로 몇 학점까지 더 인정되는지 묻는다', BOTH)
    if hearing and target(sel) == '규정' and _NOW_ASK.search(q) and (_MY_VALUE.search(q) or _WHICH.search(q)) and not (_RULE_WORD.search(q) or _NOT_HAD.search(q) or _ABOUT_RULE.search(q) or re.search(r'[1-4]\s*학년(?:이|은|들|생)', q)):   # '지금 듣는거 몇학점이지'를 자료에 없다고 함
        sel['list_courses'] = False; return own('이수 내역을 넣은 학생 본인이 지금 듣는(성적이 아직 없는) 과목을 묻는다')
    rest = re.search(r'남|부족|모자|더\s*들|몇\s*(?:과목|개|학기)|요건|평점|평균', q)   # [12-25 F316] '다 통과하면 몇 학점 남아?'는 총 학점이 아니라 남는 것
    if hearing and target(sel) == '규정' and GSU.asks_whole(q): sel['list_courses'] = False; sel['cypher'] = None; return own('지금 듣는(성적이 아직 없는) 과목을 모두 통과한 뒤 이수 내역을 넣은 학생 본인의 %s 묻는다' % ('졸업까지 남은 학점이 몇 학점인지' if re.search(r'남|부족|모자|더\s*(?:들|채|이수|필요)', q) else '총 학점이 몇 학점이 되는지'))   # [12-26 F370]
    if hearing and _ALL_PASS.search(q) and rest and target(sel) == '규정' and (was in (OWN, BOTH) or not GX.said_requirements(kg, q)): return own('지금 듣는(성적이 아직 없는) 과목을 모두 통과한 뒤 이수 내역을 넣은 학생 본인의 값(질문이 물은 것)을 묻는다')
    if hearing and not rest and _ALL_PASS.search(q) and re.search(r'몇|얼마|총', q) and (was in (OWN, BOTH) or target(sel) in (OWN, BOTH)) and not GX.said_requirements(kg, q) and (target(sel) == '규정' or '요건' in reading and '요건' not in q):   # '다 통과하면 총 몇 되는데'를 졸업 기준(130)으로 답함
        return own('지금 듣는(성적이 아직 없는) 과목을 모두 통과하면 이수 내역을 넣은 학생 본인의 총 학점이 몇 학점이 되는지 묻는다')
    if said and target(sel) in ('규정', OWN, BOTH) and _TOOK_CHECK.search(q) and _THAT.search(q) and len(_flat(q)) <= 24 and not _RULE_WORD.search(q) and re.search(r'(?:말고|빼고|제외|빼면|외에)\S{0,2}\s*(?:나머지|나머진|다른|전부|다\s)', q): sel['물은 것'] = None; sel['conditions'] = []; sel['numbers'] = []; return own('바로 앞 질문 "%s"에서 말한 과목·요건 말고 나머지 졸업 요건을 이수 내역을 넣은 학생 본인이 모두 채웠는지 묻는다' % str(said).strip())      # [rev27 확인 줄]
    if said and target(sel) in ('규정', OWN, BOTH) and _TOOK_CHECK.search(q) and _THAT.search(q) and len(_flat(q)) <= 24 and not _RULE_WORD.search(q):   # '나는 그거 들었잖아 그치'에 면제 규정을 설명함
        names = ' '.join(kg.nodes[i]['name'] for i in sel.get('nodes') or [] if i in kg.nodes); rows = [i for name, ids in GR.row_ids(kg).items() if len(name) >= 4 and name in names for i in ids]
        if rows: sel['nodes'] = list(dict.fromkeys(rows))
        sel['물은 것'] = None; sel['conditions'] = []; sel['numbers'] = []
        return own('바로 앞 질문 "%s"에서 말한 과목·요건을 이수 내역을 넣은 학생 본인이 이미 이수했는지 확인해 달라고 묻는다. %s' % (str(said).strip(), '이수했으면 그 과목 이름을 들어 이미 이수했다고, 아니면 아직 이수하지 않았다고 답한다' if re.search(r'(?:안|못)\s*(?:들|이수|수강|채)', q) else '이수했으면 그 과목 이름을 들어 그렇다고, 아니면 아니라고 답한다'))
    if said and was in (OWN, BOTH) and target(sel) == '규정' and len(_flat(q)) <= 16 and not (_RULE_WORD.search(q) or _NOT_HAD.search(q) or _ABOUT_RULE.search(q)):   # [12-25 F303] '이번학기 듣고있는거 목록' 다음의 '전필은 몇개에요'에 규정의 9과목을 답함
        from . import grad_lists as GL
        text = GX.spelled_text(kg, q); named = [n for n, _i in GX.said_requirements(kg, q)]; group = [n for n, _i in GL._kinds(text)] or (['자유선택'] if re.search(r'자유\s*선택', text) else [])
        short = lambda names: any(re.fullmatch(_HOW_MANY_OF % r'\s*'.join(map(re.escape, n)), text) for n in names)
        if hearing and _NOW_ASK.search(str(said)) and len(group) == 1 and short(group):
            sel['지금 듣는 것 가운데'] = group[0]; sel['list_courses'] = False; return own('앞 질문 "%s"에 이어, 이수 내역을 넣은 학생 본인이 지금 듣는(성적이 아직 없는) 과목 가운데 %s 과목을 묻는다' % (str(said).strip(), group[0]))
        if len(named) == 1 and short(named) and named[0] != '졸업학점' and named[0] not in [n for n, _i in GX.said_requirements(kg, said)]: return own('앞 질문 "%s"에 이어, 이수 내역을 넣은 학생 본인의 값을 묻는다' % str(said).strip())
    if target(sel) == '규정' and before and kinds() & {'요건', '영역', '과목 묶음'}:   # '(ai융합기초 … 들었는데 인정되는거야?) 글쓰기는'에 규정만 답함
        rest = q
        for m in sorted((str(m.get('언급') if isinstance(m, dict) else m) for m in sel.get('mentions') or []), key=len, reverse=True): rest = rest.replace(m, ' ')
        if len(rest) < len(q) and _OWN_SAID.search(before) and re.fullmatch(r'\s*(?:(?:아|그리고|그럼|그러면|또)\s+)*(?:은|는|도|이랑|랑)?\s*(?:요|여)?[\s?.!~ㅋㅎㅠ]*', rest):
            if _MANY_TOOK.search(before): return own('앞 질문 "%s"에 이어 이것은 어떤지 묻는다. 이 학생이 이 구분·영역을 몇 학점 이수했는지와 요건을 채웠는지(그 안에 비어 있는 영역이 있으면 그것까지)로 답한다' % str(before).strip(), BOTH)   # [12-25 F328]
            return own('앞 질문에 이어 이것은 어떤지 묻는다. 이 학생이 이 요건·영역을 채웠는지와 무엇으로 채웠는지로 답한다', BOTH)
    return False


# [12-26 F403] F·W를 받고 아직 다시 듣지 않은 과목 · 재수강한 과목이 더 있는지 — 앞 답에서 따라온 과목 때문에 칸이 붙지 않거나 규정으로 읽히던 말
_MISSED = re.compile(r'(?<![A-Za-z])[FfWw]\s*(?:를|가|로|학점\S{0,1})?\s*(?:뜨|뜬|떠|떴|받|맞|나온|나와|나왔|처리)\S{0,3}[^?]{0,16}?(?:못|안|아직)\s*\S{0,3}?\s*(?:메꾸|메꾼|메꿨|메우|메운|메웠|때우|때운|때웠|채우|채운|채웠|복구|만회|해결|다시|재수강|들은|들었)')
_STILL = re.compile(r'^\s*(?:(?:그럼|그러면|근데|그리고|아|그)\s*)*(?:(?:그|이)\s*중\S{0,2}|거기\S{0,2})?\s*(?:아직\s*)?(?:못|안|아직)\s*\S{0,3}?\s*(?:메꾸|메꾼|메꿨|메우|메운|메웠|때우|때운|때웠|복구|만회|해결|다시|재수강|들은)')   # [F446] '(F 받은 과목 있어?) 그 중에 아직 안 메꾼 건?'
_MISS_TAIL = re.compile(r'\S{0,3}\s*(?:(?:안|못)\s*)?(?:(?:들은|들었던|이수한|한|못한|안한|된|채운|메꾼)\s*)?(?:(?:전공\s*필수|전공|전필|전선|교양)\s*)?(?:(?:거|것|건|게|과목|수업)\S{0,3}\s*)?(?:중\S{0,2}\s*)?(?:(?:뭐|무엇|무슨|어떤|어느|몇\s*(?:개|과목)|있|남|알려|보여|말해|목록|또|더|다|전부|모두|좀)\S{0,6}\s*)*[?？.!~ㅋㅎㅠㅜ\s]*')   # [F446] 물음이 그 과목들로 끝날 때만 — '…못 들었는데 다음 학기에 열려?'는 다른 물음
_GRADE_SAID = re.compile(r'(?<![A-Za-z])([A-DFWa-dfw])([+0])?(?=\s*(?:를|가|로|이|학점|,|·|이랑|랑|하고|나|받|뜨|뜬|떠|떴|맞|나온|나와|나왔|처리|말고|빼고|인|였|있|성적|[?.!]|$)|\s)')
_GRADE_OFF = re.compile(r'(?<![A-Za-z])([A-DFWa-dfw])([+0])?\s*(?:를|가|로)?\s*(?:(?:받은|뜬|뜨는|맞은|나온)\s*)?(?:(?:거|것|건|게|과목)\S{0,1}\s*)?(?:말고|빼고|제외|외에|아니고)')
_GRADE_TALK = re.compile(r'받|뜨|뜬|떠|떴|맞|나온|나와|나왔|처리|성적|학점')
_THOSE = re.compile(r'그\s*중|이\s*중|그\s*가운데|이\s*가운데|그거|그것|이거|이것|거기|(?:그|이|저)\s*과목|걔네|걔들')      # [12-26 rev27] 앞에서 말한 과목을 가리키는 말
_NEW_LIST = re.compile(r'(?:거|것|게|과목|수업)\S{0,2}\s*(?:있|없|뭐|무엇|몇|어떤|어느|알려|보여|말해|목록|정리)|(?:뭐|무엇|무슨|어떤|어느)\s*(?:과목|수업)|몇\s*(?:개|과목)')      # '재수강해야 되는 과목 있어?' — 새로 묻는 목록
_GRADE_ORDER = ('A+', 'A0', 'B+', 'B0', 'C+', 'C0', 'D+', 'D0', 'F')
_GRADE_DOWN = re.compile(r'(?<![A-Za-z])([A-Da-d])([+0])?\s*(?:학점)?\s*(?P<how>이하|밑으로|아래로|(?:이나|나|랑|하고)?\s*그\s*(?:밑|아래|이하)|미만|보다\s*(?:낮|못))')


def _down(m):
    """'C 이하' → C·D·F, 'C+ 미만' → C0·D·F."""
    a, b, out = m[1].upper(), m[2] or '', not re.match(r'미만|보다', m['how']); at = _GRADE_ORDER.index(a + (b or '+')); low = [g for g in _GRADE_ORDER[at:] if (out or (g[:1] != a if not b else g != a + b))]
    return [x for x in dict.fromkeys(g if g == 'F' or any(g[:1] == h[:1] and h not in low for h in _GRADE_ORDER if h != 'F') else g[:1] for g in low)]
_BUT_THOSE = re.compile(r'\s*(?:(?:그럼|그러면|그리고|근데|아|오)\s*,?\s*)*(?:그거|그것|그것들|그\s*과목(?:들)?|걔네|걔들|이거|이것)\s*들?\s*(?:말고|말곤|빼고|빼면|제외하고|제외하면)')      # [12-26 F471] '(다시 들은 과목이 몇 개야?) 그거 말고 F 받은 거는?' — 다시 들은 과목을 뺀 F
_NO_RETAKE = re.compile(r'(?:안|못)\s*(?:들어도|들으면|이수해도|메꿔도|해도)|(?:듣지|들지|이수하지)\s*않아도|(?:안|못)\s*(?:들을|메꿀)\s*(?:거|것|과목)')      # [12-26 F461] 'F 뜬 과목 중에 안 들어도 되는 거 있어?'·'F 받은 거 다시 안 들어도 돼?'
_SCORE = re.compile(r'(?<![가-힣])몇\s*점(?!\s*(?:이상|넘|만점|짜리))')      # [12-26 F462] '이산수학 몇 점이야?'
_BUT_AGAIN = re.compile(r'(?:재수강|재이수|다시\s*(?:들|이수|수강))\S{0,4}\s*(?:거|것|게|건|과목|수업)?(?!\s*[그이저](?:거|것|건|과목))\S{0,2}\s*(?:말고|빼|뺀|제외|외에)')   # [F447] '재수강한 거 말고 전필 몇 개 들었어?'
_MORE_AGAIN = re.compile(r'(?:재수강|재이수|다시\s*(?:들|이수|수강))\S{0,2}(?:한|했|은|었)\S{0,2}\s*(?:(?:거|것|게|건|과목|수업)\S{0,2}\s*)?[^?]{0,10}?(?:(?:또|더|다른\s*(?:거|것|건|과목)?\S{0,2})\s*(?:있|없|뭐|무엇|몇)|(?:말고|빼고)\s*(?:(?:또|더|다른)\s*)?\S{0,3}\s*(?:있|없|뭐)|몇\s*개|몇\s*과목)')
_THING_END = re.compile(r'(?:뭐|무엇|무슨|어떤|어느|목록|몇\s*(?:개|과목)|있(?:어|나|지|는지|을까|음))|(?:건|거|것|과목)(?:은|는)?\s*[?？.!~\s]*$')


def graded(said):
    """[12-26 F446] 이번 질문(없으면 그것이 이어 묻는 앞 질문)이 말한 성적들. '말고·빼고' 앞의 성적은 뺀다 — 'D 받은 과목 있어? → 그 중에 꼭 다시 들어야 하는 거 있어?'에 F·W 과목을 답하던 것."""
    for at, t in enumerate(str(x) for x in reversed(list(said or [])[-4:])):
        off = {a.upper() + (b or '') for a, b in _GRADE_OFF.findall(t)}; got = [a.upper() + (b or '') for a, b in _GRADE_SAID.findall(t)] if _GRADE_TALK.search(t) else []
        if got and _GRADE_DOWN.search(t): got = [g for m in _GRADE_DOWN.finditer(t) for g in _down(m)] + [g for g in got if g in ('F', 'W')]
        got = [g for g in dict.fromkeys(got) if g not in off]
        if got: return got if not at or not {g[:1] for g in got} & {'A', 'B'} else []      # A·B를 받은 과목을 다시 들어야 하는지는 이어 묻지 않음
        if not _THOSE.search(t) and (at or _NEW_LIST.search(t)): return []
    return []


def _again(kg, sel, state, q, was, before=''):
    if not _valid(state) or sel.get('route') not in _ROUTES or _OTHERS.search(q) or target(sel) not in (OWN, BOTH, '규정'): return False
    flat, from_ = _flat(q), sel.get('courses') or []
    if any(_flat(kg.courses[c]['name']) in flat for c in from_ if c in kg.courses) or any(x.get('더한 것') and _flat(x.get('원문 이름')) and _flat(x.get('원문 이름')) in flat for x in sel.get('linked_names') or [] if isinstance(x, dict)): return False   # 과목을 이 질문에서 짚었으면 그 과목 이야기
    from . import grad_focus as GF
    here = [a.upper() for a, _b in _GRADE_SAID.findall(q)] if _GRADE_TALK.search(q) else []; free = bool({'F', 'W'} & set(here)) and bool(_NO_RETAKE.search(q)) and not re.search(r'제한|상한|규정|원래|보통|횟수|졸업\S{0,4}\s*(?:되|돼|가능|할)', q)      # [F461]
    those = bool(_BUT_THOSE.match(q)) and bool(re.search(r'재수강|재이수|다시\s*(?:들|이수|수강)', str(before or ''))) and bool(here) and set(here) <= {'F', 'W'} and not re.search(r'필수|전공|교양|전필|전선|학기|학년', q)      # [F471]
    if free or those: sel['다시 들을 성적'] = [x for x in dict.fromkeys(here) if x in ('F', 'W')]
    if not free and re.search(r'제한|상한|규정|원래|보통|횟수|몇\s*번까지|가능|수\s*있|(?:되|돼)(?:나|나요|요|)\s*[?？]|될까|두\s*번\s*(?:들어|인정)|학점\s*(?:도\s*)?(?:인정|나와)', q): return False
    marks = sel.get('다시 들을 성적') or []; lost = [x for x in marks if x in ('F', 'W')]; hit = _MISSED.search(q) or (_STILL.search(q) if lost and lost == marks and was in (OWN, BOTH) else None)
    miss = those or bool(hit) and bool(lost) and bool(_MISS_TAIL.fullmatch(q[hit.end():])); more = _MORE_AGAIN.search(q) and not _BUT_AGAIN.search(q) and (was in (OWN, BOTH) or target(sel) in (OWN, BOTH)); must = not miss and not more and GF._TO_RETAKE.search(q) and _THING_END.search(q) and (from_ or target(sel) == '규정') and (was in (OWN, BOTH) or target(sel) in (OWN, BOTH))
    if free and not miss and not more:
        text = '이수 내역을 넣은 학생 본인이 %s를 받고 아직 학점을 얻지 못한 과목 가운데, 졸업하려면 꼭 다시 이수해야 하는 것과 다시 이수하지 않아도 되는 것(꼭 그 과목이어야 하는 것이 아닌 것)이 각각 무엇인지 묻는다(그 뒤에 다시 들어 이수한 과목은 뺌)' % '·'.join(lost)
        sel[TARGET_KEY] = OWN; sel['대상을 본인 기록으로'] = True; sel['풀이에서 되돌린 이름'] = {'앞': sel.get('question_resolved'), '뒤': None}; sel['question_resolved'] = '%s — %s' % (q.strip(), text)
        sel.update({'courses': [], 'nodes': [], 'cypher': None, 'list_courses': False, 'conditions': [], 'numbers': [], '물은 것': [], 'route': 'PERSONAL'}); sel['다시 들을 과목'] = '필수'; return True      # [F461]
    if not (miss or more or must): return False
    word = '·'.join(lost if miss else marks); again_before = bool(re.search(r'재수강|재이수|다시\s*(?:들|이수|수강)|(?:두|세|여러|[2-9])\s*번\s*(?:들|이수|수강)', str(before or ''))) and bool(re.search(r'또|더\s|다른|말고|빼고', q))
    seen = '' if more and not miss else word   # '(F 뜨고 못 메꾼 거) 그중에 꼭 다시 들어야 되는 건' — 앞 질문이 말한 성적만
    text = '이수 내역을 넣은 학생 본인이 %s를 받고 아직 학점을 얻지 못한 과목이 무엇인지 묻는다(그 뒤에 다시 들어 이수한 과목은 뺌)' % (word or 'F·W') if miss else ('바로 앞에서 말한 과목 말고 이수 내역을 넣은 학생 본인이 다시 이수한(재수강한) 과목이 더 있는지 묻는다' if again_before else '이수 내역을 넣은 학생 본인이 다시 이수한(재수강한) 과목이 몇 개이고 무엇인지 묻는다') if more else ('이수 내역을 넣은 학생 본인이 %s 받은 과목 가운데 꼭 다시 이수해야 하는 것이 있는지 묻는다' % ('%s를' % seen) if marks and not lost else '이수 내역을 넣은 학생 본인이 %s 받아 학점을 얻지 못한 과목 가운데 졸업하려면 반드시 다시 이수해야 하는 것이 무엇인지 묻는다(필수가 아닌 과목은 뺌)' % ('%s를' % seen if seen else 'F·W 등을'))
    sel[TARGET_KEY] = OWN; sel['대상을 본인 기록으로'] = True; sel['풀이에서 되돌린 이름'] = {'앞': sel.get('question_resolved'), '뒤': None}; sel['question_resolved'] = '%s — %s' % (q.strip(), text)
    sel.update({'courses': [], 'nodes': [], 'cypher': None, 'list_courses': False, 'conditions': [], 'numbers': [], '물은 것': [], 'route': 'PERSONAL'}); sel['다시 들을 과목'] = 'F' if miss else '더' if more else '필수'
    sel['다시 들을 성적'] = seen.split('·') if seen else []
    return True


# [12-26 F546] 지금 듣고 있는지 확인해 달라는 말 — '나 지금 그거 듣고 있지 않나'
_CHECK_END = r'\S{0,3}[\s?？.!~ㅋㅎㅠㅜ]*$'
_NOW_CHECK = re.compile(r'(?:듣|수강하|이수하)고\s*있(?:지\s*(?:않(?:나|냐|음|은가|어요?\s*[?？]|아요?\s*[?？]|습니까)|안나|안냐)|지|죠|잖|네|는\s*(?:거|것|게|중)\S{0,2}?\s*(?:맞|아니|아냐|아님|지|죠|이지|이죠))' + _CHECK_END + r'|(?:듣는|수강|이수)\s*중(?:인\s*(?:거|것|게)\S{0,2}?)?\s*(?:맞|아니|아냐|아님|이지|이죠|이잖|이네|지|죠)' + _CHECK_END)
_CHECK_FILL = re.compile(r'(?<![가-힣])(?:근데|그런데|그럼|그러면|아니|아|어|음|맞다|혹시|이미|벌써|나|난|나는|내가|저|전|저는|제가|지금|현재|요즘|이번(?:에|\s*학기에?)?|(?:그|이|저)(?:거|것|건|게|걸)|(?:그|이|저)\s*(?:과목|수업|강의)|과목|수업|강의|도|은|는|이|가|을|를)(?![가-힣])')


def _only_that(q, m, names):
    """확인하는 말 앞뒤에 과목 이름·가리키는 말·군말 말고 다른 말이 없는가."""
    left = q[:m.start()] + ' ' + q[m.end():]
    for n in sorted({str(x) for x in names if x}, key=len, reverse=True): left = re.sub(r'\s*'.join(map(re.escape, re.sub(r'\s+', '', n))) + r'(?:은|는|이|가|을|를|도)?(?![가-힣])', ' ', left)
    return not re.search(r'[가-힣A-Za-z0-9]', _CHECK_FILL.sub(' ', left))


_CHECK_ADDED = re.compile(r'요건|의무|반영|졸업|인정|충족|기준|규정|학점')


# [12-26 F545, 12-27 F557] 이미 이수해 끝난 것인지 확인해 달라는 말 — '심층상담은 된 거죠?', '전필은 다 끝난 거지?'
_DONE_CHECK = re.compile(r'(?<![가-힣])(?:(?:(?P<be>된|처리된)|끝난|끝낸|마친|채운|채워진|찬|해결된|클리어한|클리어된|충족된|충족한|이수한|이수된|완료한|완료된|통과한|통과된|들은)\s*(?:거|것|건|셈)\s*(?:맞|죠|지|네|아니|아냐|아님|야|예요|에요|이에요|인가|인지|임|이죠|이지|이네|잖|가요?(?![가-힣]))'
                         r'|(?:(?P<been>됐|되었|처리됐)|끝났|끝냈|마쳤|채웠|채워졌|찼|해결됐|클리어했|충족됐|충족했|이수했|이수됐|완료했|완료됐|통과했|통과됐|들었)(?:(?:죠|지|나|네|잖아|습니까|던가)요?|(?:어|음)요?(?=\s*[?？])))' + _CHECK_END)
_DONE_FILL = re.compile(r'(?:\s*(?<![가-힣])(?:다|이미|벌써|이제|전부|모두|싹|드디어|이수(?:는|가|도|를)?))+\s*$')
_DONE_OTHER = re.compile(r'면(?=[\s,])|뭐|뭘|무엇|무슨|어떤|어느|몇|왜|언제|어디|누구|학생|사람|분들|말고|빼고|제외|애들|신입생|재학생|\d{4}\s*년\S{0,2}\s*(?:들어온|입학)|\d{2,4}\s*학번|(?:이번|지난|다음)\s*학기')   # [12-27 F557] 다른 사람·기간을 말한 것도
_DONE_RULE = re.compile(r'토익|토플|텝스|오픽|지텔프|플렉스|(?i:toeic|toefl|teps|opic)|점수|전과|편입|재입학|복학|(?:하나|한\s*과목|한\s*번)\s*로|옛날|예전|폐지|개편')   # [12-27 F557] 면제·대체·전적 규정으로 끝나는지를 물은 말
_DONE_RULE_ID = re.compile(r'RU\.(?:ENGLISH|TRANSFER|SUBSTITUTE|MAJOR_NO_SUB|PRIOR|APPLY_YEAR)')   # [12-27 F557] 고르기가 그 규정을 고름


def _done_what(kg, q, called):
    """'된·끝난' 바로 앞에 적힌 것(사이에는 조사와 '다·이미'만) → '과목' 또는 요건 [(이름, 항목)], 아니면 None — '졸업논문 심사 끝났어요?'·'3학년 1학기에 편성 된 거 맞죠?'·'전공선택이 된 거죠?'처럼 다른 것을 묻는 말은 None. called: 고른 과목을 부른 이름들."""
    from . import general_fix as GX
    m = _DONE_CHECK.search(q)
    if not m or _DONE_OTHER.search(q[:m.start()]): return None
    head = _DONE_FILL.sub('', q[:m.start()]).rstrip(' ,'); flat = _flat(head)
    if any(re.search(re.escape(_flat(n)) + r'(?:과목)?(?:은|는|이|가|을|를|도)?$', flat) for n in called if n): return '과목'
    if (m['be'] or m['been']) and re.search(r'[이가]$', flat): return None      # '전공선택이 된 거죠?' = 무엇으로 바뀌었는지
    words = head.split(); last = ' '.join(words[-2:] if re.fullmatch(r'(?:영역|요건|조건|학점|과목)(?:은|는|이|가|을|를|도)?', words[-1] if words else '') else words[-1:])      # 요건 이름이 바로 앞 낱말일 때만('전필 9과목 된 거죠?'는 아님)
    if (m['be'] or m['been']) and any(re.search(r'[가-힣A-Za-z0-9](?:은|는|이|가)$', w) for w in words[:-1]): return None      # [12-27 F557] '컴퓨터구조는 이제 전공필수 된 거죠?' = 무엇으로 지정됐는지
    return GX.said_requirements(kg, last) or None


def _confirm(kg, sel, state, q, before=''):
    """[12-26 F546] '근데 나 지금 그거 듣고 있지 않나'의 풀이에 묻지 않은 '이수 의무'·'요건에 어떻게 반영되는지'가 붙어 듣고 있는지는 답하지 않음 — 듣고 있는지만 묻는 말로 되돌린다(다른 물음이나 '보통'·'3학년 때' 같은 말이 함께 있으면 그대로).
    [12-26 F548] 성적표에 적힌 이수구분이 맞는지 묻는 말은 본인 기록으로, 다른 학과 학생이면 풀이에 붙은 이 학과의 기준을 뺀다.
    [12-26 F545, 12-27 F557] 과목·요건이 이미 끝났는지 확인하는 말은 본인 기록으로."""
    if not _valid(state) or sel.get('route') not in _ROUTES or target(sel) not in ('규정', OWN, BOTH) or _OTHERS.search(q) or _RULE_WORD.search(q): return False
    from . import general_fix as GX
    picked = [c for c in sel.get('courses') or [] if c in kg.courses]; names = [kg.courses[c]['name'] for c in picked]; reading = str(sel.get('question_resolved') or '')
    def own(text): sel[TARGET_KEY] = OWN; sel['대상을 본인 기록으로'] = True; sel['풀이에서 되돌린 이름'] = {'앞': sel.get('question_resolved'), '뒤': None}; sel['cypher'] = None; sel['list_courses'] = False; sel['question_resolved'] = '%s — 이수 내역을 넣은 학생 본인이 %s' % (q.strip(), text); return True
    now = _NOW_CHECK.search(q)
    if 0 < len(picked) <= 3 and now and _only_that(q, now, names + [str(x) for x in sel.get('mentions') or []]) and (target(sel) == '규정' or any(w not in q for w in _CHECK_ADDED.findall(reading))):
        sel['nodes'] = []; sel['conditions'] = []; sel['numbers'] = []
        return own('지금 %s 과목을 듣고 있는지(수강 중인지) 확인해 달라고 묻는다. 듣고 있으면 어느 학기에 듣는지와 함께 그렇다고, 아니면 아니라고 답한다' % '·'.join(names))
    from . import grad_focus as GF, grad_record as GR
    home, dept = kg.curriculum['학과'], state['transcript'].get('department')
    if picked and len(picked) <= 3 and GF._FILED_RIGHT.search(q) and not re.search(r'편성표|교육\s*과정|자료|문서|홈페이지|(?i:pdf)', q) and all(GR._find(kg, kg.courses[c], state['transcript'].get('courses') or []) for c in picked) and (target(sel) == '규정' or dept and _flat(dept) != _flat(home) and _flat(home) in _flat(reading) and not re.search(re.escape(home[0]) + r'[가-힣]{0,4}\s*(?:공|과)', q)):      # [12-26 F548] 다른 학과 학생에게 묻지 않은 '이 학과 기준에 맞게'를 풀이에 붙임
        return own('성적표에 적힌 %s 과목의 이수구분이 맞게 적힌 것인지 묻는다' % '·'.join(names))
    called = names + [str(x.get('원문 이름') or '') for x in sel.get('linked_names') or [] if any(str(v).split()[-1] in picked for v in x.get('더한 것') or [])]
    done = _done_what(kg, q, called) if target(sel) == '규정' and not _NOT_HAD.search(q) and not _ABOUT_RULE.search(q) and not _DONE_RULE.search(q) and not _OTHERS.search(before) and not any(_DONE_RULE_ID.search(str(n)) for n in sel.get('nodes') or []) else None      # [12-27 F557] before: 바로 앞 질문 — 친구 이야기를 잇는 '그럼 심층상담은 된 거죠?'
    if done and 0 < len(names if done == '과목' else done) <= 3:      # [F557] '그럼 전공필수 중에 심층상담은 된 거죠?'(이수 2회)에 규정만 답함
        if done != '과목': sel['nodes'] = list(dict.fromkeys(i for _n, i in done))
        text = '%s 과목을 이미 이수해 그것이 끝났는지 확인해 달라고 묻는다. 이수했으면 몇 번 이수했는지와 함께 그렇다고, 아니면 아니라고 답한다' if done == '과목' else '%s 요건을 이미 채웠는지 확인해 달라고 묻는다. 채웠으면 그렇다고, 아니면 아니라고 답한다'
        if judged(kg, state)[0].get('결론') == '판정하지 않음': text = '%s 과목을 이미 이수했는지 확인해 달라고 묻는다. 이수했으면 몇 번 이수했는지와 함께 이수했다고, 아니면 아니라고 답한다' if done == '과목' else '%s 요건을 이미 채웠는지 확인해 달라고 묻는다'
        return own(text % '·'.join(names if done == '과목' else [n for n, _i in done]))
    return False


_SO_FAR = re.compile(r'(?:지금까지|현재까지|여태(?:까지|껏)?|이제까지)\s*(?:내가\s*|제가\s*)?(?:딴|들은|이수한|취득한|받은)\s*(?:학점|거|것|게|과목|수업)')


def _so_far(kg, sel, state, q):
    """[12-26 F476] '(영어에 2학점만 더 들으면 돼?) 지금까지 딴 학점 다 인정되면 졸업까지 얼마나 더 들어야 돼?'에 앞 질문의 가정(영어 2학점)을 넣어 셈함 — 지금까지 이수한 것으로 묻는다고 말했고 이 질문에 가정한 과목이 없으면 가정을 거둔다."""
    from . import grad_focus as GF
    held = [x for x in sel.get('물은 것') or [] if isinstance(x, dict) and any((x.get('가정') or {}).get(k) for k in ('더할 과목', '뺄 과목', '학점'))]
    if not held or not _valid(state) or target(sel) not in (OWN, BOTH) or sel.get('route') not in _ROUTES or not _SO_FAR.search(q) or not GF._ALL_OK.search(q) or not (GF.LEFT.search(q) or re.search(r'(?:얼마|얼만|몇)', q) and re.search(r'졸업|남|더', q)) or _OTHERS.search(q): return
    flat = _flat(q)
    if any(_flat(c) and _flat(c) in flat for x in held for k in ('더할 과목', '뺄 과목') for c in (x['가정'].get(k) or []) if isinstance(c, str)): return
    sel.update({'courses': [], 'nodes': [], 'cypher': None, 'list_courses': False, 'conditions': [], 'numbers': [], '물은 것': []}); sel['풀이에서 되돌린 이름'] = {'앞': sel.get('question_resolved'), '뒤': None}
    sel['question_resolved'] = '%s — 이수 내역을 넣은 학생 본인이 지금까지 이수한 학점으로 졸업까지 몇 학점을 더 들어야 하는지 묻는다(앞 질문에서 가정한 과목은 넣지 않음)' % q.strip()


# [12-27 F580] '3학년 2학기에 전공 뭐뭐 열리는지 전체로 보여줘 내가 들었는지는 상관없고' — 제 기록과 상관없이 달라고 한 말
_REGARDLESS = re.compile(r'(?:들었는지|들은\s*(?:거|것|건|지)|이수했는지|이수\s*여부|(?<![가-힣])(?:내|제|나의|저의)\s*(?:기록|성적표|성적|이수\s*내역))\S{0,3}\s*(?:상관|관계)\s*없')


_STILL_MINE = re.compile(r'(?<![가-힣])(?:내|제|나의|저의|나|저|나는|저는|난|내가|제가|나한테|저한테)\s+(?:\S+\s+){0,3}?\S*(?:몇|얼마|남|부족|모자|들은|이수한|안\s*들|못\s*들|채웠|채운)|(?:안|못)\s*(?:들은|채운)|남은|빠진|채웠(?:는지|나|어|지)|졸업\s*(?:가능|되|돼|할\s*수)')   # 상관없다고 한 것을 뺀 나머지가 여전히 본인의 값·목록을 물음


def mine(kg, sel, state, utterance, before='', was=None):
    """[12-25 F254] '제 기초교양 몇학점이에요?'를 고르기가 '규정'으로 읽어 기준(9학점)만 답함 — '나·내·제'로 요건·영역의 값을 물었고 규정을 묻는 말이 없으면 본인 기록으로.
    이수 내역을 넣은 학생이 '전공필수 다 들으면 총학점 얼마야?'라고 물은 것도 같다."""
    from .grad_lists import _ALL_MUST
    q = str(utterance or ''); said = before
    if target(sel) == '규정' and (free := _REGARDLESS.search(q)) and not _STILL_MINE.search(re.sub(r'(?<![가-힣])(?:내가|제가|나|저|난|전|나는|저는)\s*$', ' ', q[:free.start()]) + ' ' + q[free.end():]): return   # [12-27 F580]
    if was is not None and was not in (OWN, BOTH): before = ''   # [12-25 F284] 앞 턴의 최종 대상이 본인 기록·둘 다일 때만 이어 받음
    _so_far(kg, sel, state, q)
    if _again(kg, sel, state, q, was, before): return   # [12-26 F403]
    if _confirm(kg, sel, state, q, str(said or '')): return   # [12-26 F546·F548 · 12-27 F557]
    if _reread(kg, sel, state, q, before, was, said): return
    if _valid(state) and target(sel) == '규정' and sel.get('route') in _ROUTES and len(sel.get('courses') or []) == 1 and sel['courses'][0] in kg.courses and _SCORE.search(q) and not _OTHERS.search(q) and not re.search(r'기준|토익|면제|공인|평점|평균|만점|점수|필요|해야|규정', q):      # [12-26 F462]
        name = kg.courses[sel['courses'][0]]['name']
        if any(_flat(c.get('과목명')) == _flat(name) for c in state['transcript'].get('courses') or []):
            sel[TARGET_KEY] = OWN; sel['대상을 본인 기록으로'] = True; sel['풀이에서 되돌린 이름'] = {'앞': sel.get('question_resolved'), '뒤': None}; sel['question_resolved'] = '%s — 이수 내역을 넣은 학생 본인이 %s에서 받은 성적이 무엇인지 묻는다(학점 수가 아님)' % (q.strip(), name); return
    if _valid(state) and target(sel) == '규정' and (_HAD.search(q) and _WHICH.search(q) or _HAD_WHAT.search(q)) and not _NOT_HAD.search(q) and not _OTHERS.search(q) and not (_LOOSE_HAD.search(q) and not re.search(r'(?<![가-힣])(?:내|제|나|저|내가|제가|나는|저는)(?=\s)|성적|이수\s*내역|받은|들은|이수한|[A-D][+0]|(?<![A-Za-z])[A-DFPW]\s*나온', q) and (was not in (OWN, BOTH) or re.search(r'로\s*분류된|로드맵|표|원문|편성|권장|추천|배분|규정|안내', q))) and not _ABOUT_RULE.search(q) and sel.get('route') in ('LOOKUP', 'PERSONAL', 'CLARIFY', 'NO_EVIDENCE'):   # [12-25 F268] 'B0 받은 과목 뭐 있어?' — 편성표가 아니라 이 학생이 들은 과목
        sel[TARGET_KEY] = OWN; sel['대상을 본인 기록으로'] = True; sel['풀이에서 되돌린 이름'] = {'앞': sel.get('question_resolved'), '뒤': None}; sel['list_courses'] = False
        sel['question_resolved'] = '%s — 이수 내역을 넣은 학생 본인의 기록을 묻는다' % q.strip()
        sel['nodes'] = [n for n in sel.get('nodes') or [] if (kg.nodes.get(n) or {}).get('kind') != '영역' or re.sub(r'\s+', '', kg.nodes[n]['name']) in re.sub(r'\s+', '', q)]
        if not sel.get('물은 것'): sel['물은 것'] = [{'연산': '과목 목록', '항목': '과목', '과목 언급': None, '가정': None}]
        return
    if _valid(state) and target(sel) == '규정' and not sel.get('courses') and _MY_LIST.search(q) and not _NOT_HAD.search(q) and not _RULE_WORD.search(q) and not _ABOUT_RULE.search(q) and sel.get('route') in ('LOOKUP', 'PERSONAL', 'CLARIFY', 'NO_EVIDENCE') and {(kg.nodes.get(i) or {}).get('kind') for i in sel.get('nodes') or []} & {'요건', '영역', '과목 묶음', '규정'}:   # [12-25 F289] '내 자선 과목 뭐뭐야'에 자유선택으로 인정되는 과목의 규정을 답함
        sel[TARGET_KEY] = OWN; sel['대상을 본인 기록으로'] = True; sel['풀이에서 되돌린 이름'] = {'앞': sel.get('question_resolved'), '뒤': None}; sel['list_courses'] = False
        sel['question_resolved'] = '%s — 이수 내역을 넣은 학생 본인%s 묻는다' % (q.strip(), '에게 아직 남은(이수하지 않은) 것을' if re.search(r'남|부족|모자|빠[졌진뜨뜬트]|(?:안|못)\s*들|더\s*들|들을|들어야', q) else '이 이수한 그 과목들을')
        from . import general_fix as GX
        named = [i for _n, i in GX.said_requirements(kg, q)]
        if named: sel['nodes'] = list(dict.fromkeys(named))
        return
    if _valid(state) and not _OTHERS.search(q) and target(sel) in ('규정', OWN, BOTH) and re.search(r'에\s*대해|에\s*대한|무엇인지|정보', str(sel.get('question_resolved') or '')) and not re.search(r'학생|이수|들었|들은|성적|기록|통과|채|인정', str(sel.get('question_resolved') or '')) and sel.get('route') in ('LOOKUP', 'PERSONAL', 'CLARIFY') and 0 < len(sel.get('courses') or []) <= 3 and before and (_OWN_SAID.search(before) or _ME.search(before)) and re.search(r'학점|성적|인정|졸업|요건|재수강|이수|들었|[A-DF][+0]|F|W', before):   # [12-25 F263] 앞 질문이 본인 기록이고 이번에는 과목 이름만 말함 — 과목 소개만 하지 않게
        rest = q
        for m in sorted((str(m.get('언급') if isinstance(m, dict) else m) for m in sel.get('mentions') or []), key=len, reverse=True): rest = rest.replace(m, ' ')
        if len(rest) < len(q) and re.fullmatch(r'\s*(?:(?:아|그리고|그럼|그러면|또)\s+)*(?:[A-DFWPSU][+0]?)?\s*(?:은|는|도|이랑|랑)?\s*(?:요|여)?[\s?.!~ㅋㅎㅠ]*', rest):
            sel[TARGET_KEY] = BOTH if target(sel) == '규정' else target(sel); sel['대상을 본인 기록으로'] = True; sel['풀이에서 되돌린 이름'] = {'앞': sel.get('question_resolved'), '뒤': None}
            sel['question_resolved'] = '%s — 앞 질문 "%s"에 이어 이 과목은 어떤지 묻는다. 이 학생이 이 과목을 들었는지·성적·학점이나 요건에 들어가는지로 답한다%s' % (q.strip(), str(before).strip(), '. 이 과목을 여러 번 들었으면 어느 기록이 지워지고 어느 기록만 학점에 들어가는지도 답한다' if re.search(r'재수강|두\s*번|중복|다시\s*(?:들|이수|수강)', str(before)) else ''); return
    if _valid(state) and (target(sel) == '규정' or target(sel) in (OWN, BOTH) and _AS_IF.search(str(sel.get('question_resolved') or ''))) and sel.get('courses') and _TOOK_ASK.search(q) and not _RULE_WORD.search(q) and not _NOT_HAD.search(q):   # [12-25 F274]
        from . import general_fix as GX
        if GX.said_requirements(kg, q[_TOOK_ASK.search(q).start():]):
            sel[TARGET_KEY] = OWN; sel['대상을 본인 기록으로'] = True; sel['풀이에서 되돌린 이름'] = {'앞': sel.get('question_resolved'), '뒤': None}
            sel['question_resolved'] = '%s — 이수 내역을 넣은 학생 본인의 값을 묻는다' % q.strip(); return
    if not _valid(state) or target(sel) != '규정' or sel.get('courses') or not {(kg.nodes.get(i) or {}).get('kind') for i in sel.get('nodes') or []} & {'요건', '영역', '과목 묶음'} or _OTHERS.search(q): return
    t = _ABOUT_ME.sub(' ', q); prior = was in (OWN, BOTH)
    asks = (_MY_NAME.search(t) or _ME.search(t) and _MY_TOOK.search(t)) and _MY_VALUE.search(t) and not (_RULE_WORD.search(q) and not re.search(r'더|남|부족|모자', q))
    summed = was in (None, OWN, BOTH) and _SUM_OF.search(q) and _MY_VALUE.search(q) and not _RULE_WORD.search(q) and not _NOT_HAD.search(q) and not re.search(r'편성|개설|소계|이론|실기|시수|표', q)   # [12-25 F270] '기초교양 균형교양 두 개 더하면 몇학점이에요'
    if not asks and before and (_OWN_SAID.search(before) or _ME.search(before) and _MY_VALUE.search(before)) and (not _RULE_WORD.search(before) or re.search(r'더|남|부족|모자', before)):   # [12-25 F262] '전필 지금 몇학점이지' 다음의 '총학점도 알려줘', '…얼마나 부족해요?' 다음의 '졸업학점은?' — 앞 질문이 본인 값이고 이번에는 요건 이름만 바꿈
        from . import general_fix as GX
        named = GX.said_requirements(kg, q); names = [n for n, _i in named] + ['총\\s*학점', '졸업\\s*학점']
        if len(named) <= 1 and not (re.search(r'몇\s*학점|얼마', q) and re.search(r'졸업\s*학점', q)) and any(re.match(_ALSO % r'(?:%s)(?:\s*학점)?' % (n if '\\' in n else re.escape(n)), GX.spelled_text(kg, q)) for n in names):
            sel[TARGET_KEY] = OWN; sel['대상을 본인 기록으로'] = True; sel['풀이에서 되돌린 이름'] = {'앞': sel.get('question_resolved'), '뒤': None}
            sel['question_resolved'] = '%s — 앞 질문 "%s"에 이어, 이수 내역을 넣은 학생 본인의 값을 묻는다' % (q.strip(), str(before).strip()); return
    must = was in (None, OWN, BOTH) and _ALL_MUST.search(q) and '학점' in q and not _RULE_WORD.search(q)
    if not (asks or summed or must): return
    if not asks and not prior and not (must and re.search(r'총|전체|합', q)): sel[TARGET_KEY] = BOTH; sel['대상을 본인 기록으로'] = True; return   # [12-25 F284] 합·'다 들으면'만으로는 규정(21 + 57)인지 본인 값인지 모름 — 규정의 근거도 남긴다
    sel[TARGET_KEY] = OWN; sel['대상을 본인 기록으로'] = True; sel['풀이에서 되돌린 이름'] = {'앞': sel.get('question_resolved'), '뒤': None}; sel['question_resolved'] = '%s — 이수 내역을 넣은 학생 본인의 값을 묻는다' % q.strip()


def _new_curriculum(kg, sel, state, q):
    """[12-25 F294] 이전 학번 학생이 자료 연도의 교육과정으로 졸업·적용이 되는지 물으면 이전 학번에게 정해진 규정(그래프의 학생 유형에 딸린 것)을 고른 것으로 잇는다."""
    own, year = (state['transcript'].get('admission_year') if _valid(state) else None), kg.curriculum.get('연도')
    if type(own) is not int or not str(year).isdigit() or own >= int(year) or target(sel) not in (OWN, BOTH, '규정') or sel.get('route') not in _ROUTES or _OTHERS.search(q): return
    if not re.search(r'(?:(?<!\d)(?:%s)?%s\s*(?:학번|학년도|년도|년)?\s*(?:의\s*)?|(?:새|새로운|신|바뀐|올해|최신)\s*)(?:교육\s*과정|커리큘럼|기준|규정|(?:졸업\s*)?요건)' % (str(year)[:2], str(year)[2:]), q) or not re.search(r'졸업|적용|바꾸|바꿀|바꿔|갈아|따라|따르|맞춰|맞추|가능|되나|돼|될|할\s*수|해도', q): return
    from . import confirm
    prior = kg.by_role('prior_students'); names = {n for s in (confirm._student_rules(kg, prior)[0] if prior else []) for n in s.get('_규정') or []}
    rules = [i for i, n in kg.nodes.items() if n['name'] in names]
    if not rules or set(rules) & set(sel.get('nodes') or []) or re.search(r'비교|견주|대충|기준으로\s*(?:보|치|계산|따지)|복학|전과|편입|재입학', q): return   # 고르기가 이미 그 규정을 짚은 질문은 그대로
    sel['nodes'] = list(dict.fromkeys(rules + list(sel.get('nodes') or []))); sel['이전 학번 규정'] = rules
    if target(sel) != '규정': sel['풀이에서 되돌린 이름'] = {'앞': sel.get('question_resolved'), '뒤': None}; sel['question_resolved'] = '%s — %s학번인 이 학생이 %s 교육과정을 적용받을 수 있는지 묻는다' % (q.strip(), own, year)


def grad_judge_num(kg, courses, name):
    from . import grad_judge as GJ
    return GJ._num(next((c.get('학점') or 0 for c in courses if c.get('과목명') == name and not (c.get('성적') or '').strip()), 0))


_IF_ALL = re.compile(r'^\s*(?:이번\s*학기|지금\s*(?:듣는|수강)|현재\s*수강|수강\s*중인)[^,?.]{0,24}?(?:통과|패스|합격|이수|취득)[^,?.]{0,12}?(?:할\s*때|했을\s*때|할\s*경우|하면|한다면|\s시|때)\s*,?\s*')
_SAID_IF = re.compile(r'면|통과|패스|붙|끝나|끝내|다\s*들|나오|가정|치고|까지\s*(?:하|들)|그럼|그러|그때|거기|그\s*중|이번\s*학기|듣는')


_IF_TOOK = re.compile(r'^\s*[^?.]{2,80}?(?:을|를|까지)?\s*(?:모두|다|전부|더)?\s*(?:들은|이수한|수강한)\s*상태(?:에서|로)\s*,?\s*')
_THAT_IF = re.compile(r'그럼|그러|그거|그것|그때|거기|여기서|그\s*(?:뒤|다음|과목|상태|두|둘|중)|이거|이것|저거|들은\s*상태|상태에서')


def _own_if(sel, q):
    """[12-25 F320] '이번학기꺼 다 패스하면?' 다음의 '균형교양 영역은 몇개 채웠는데'·'글쓰기는?' — 이번 글에 없는 앞 질문의 가정으로만 답해 지금 값을 빠뜨림. 지금 값과 통과했을 때의 값을 함께 묻는 것으로 적는다."""
    read = str(sel.get('question_resolved') or ''); m = _IF_ALL.match(read); took = _IF_TOOK.match(read)
    said_too = took and any(w[:3] in _flat(q) for w in re.findall(r'[가-힣A-Za-z]{2,}|\d+', took.group(0)) if not re.match(r'모두|전부|이수|수강|들은|상태|학점|과목|추가', w))   # 이번 글에도 있는 전제('교양 34 딱인데 …')는 그대로
    kept = '면' not in q and re.search(r'(?:몇|얼마)\s*(?:학점|과목|개)?\S{0,2}\s*(?:돼|되|됨|될|나와)', q)   # [12-25 F336]
    if took and not said_too and not kept and not _THAT_IF.search(q) and len(read) - took.end() >= 8:   # [12-25 F324] '(컴파일러랑 객체지향 둘 다 들으면 …) 한 학기에 15학점씩 들으면 몇 학기 더 다녀야 해?'에 두 과목을 이미 들은 것으로 셈
        sel['풀이에서 나눈 가정'] = {'앞': read}; sel['question_resolved'] = read[took.end():].strip(); return
    if not m or _SAID_IF.search(q) or _RULE_ASK.search(q) or len(read) - m.end() < 6: return
    sel['풀이에서 나눈 가정'] = {'앞': read}; sel['question_resolved'] = '%s — 지금까지 이수한 것으로는 어떤지 먼저, 이번 학기 과목을 모두 통과하면 어떻게 되는지 그다음에' % re.sub(r'(?:을|를)?\s*(?:묻는다|묻습니다|묻는\s*(?:것|질문)\S*|묻고\s*있\S*)\s*\.?\s*$', '', read[m.end():]).strip()


_BARE_MANY = re.compile(r'몇\s*(?:(?:이|임|인|야|였|됨|돼|되)\S{0,4})?[\s?.!~ㅋㅎㅠ]*$')


def own_scope(kg, sel, state, said, conversation_id=None):
    from . import grad_focus
    said = [spelled(x) for x in said or ['']]   # [12-27 F579]
    past = [x for x in (said or [''])[:-1][-3:] if str(x).strip()]
    while len(past) > 1 and len(re.sub(r'\s', '', str(past[-1]))) <= 8 and not (_OWN_SAID.search(str(past[-1])) or _ME.search(str(past[-1]))): past.pop()   # '대학영어1은' 다음의 '알고리즘W는' — 이어 물은 짧은 말은 건너뛰고 그 앞의 질문
    rows = grad_focus.settled(conversation_id, len(said or [''])); was = rows[-1][1] if rows and rows[-1][0] == len(said) - 1 else None
    if was in (OWN, BOTH):   # [12-25 F284] 이름만 말한 이어 묻기('대학영어1은')는 건너뛰고, 그 앞의 본인 질문을 이어 받음
        while len(rows) > 1 and _NAME_ONLY.fullmatch(rows[-1][2]) and rows[-2][1] in (OWN, BOTH): rows.pop()
        past = [rows[-1][2]]
    elif was == '규정' and len(rows) > 1 and _NAME_ONLY.fullmatch(str((said or [''])[-1])) and rows[-2][1] in (OWN, BOTH) and rows[-2][0] == rows[-1][0] - 1 and _OWN_SAID.search(rows[-2][2]):   # [12-25 F328] '나 교양 몇학점 들었지 → 넘은건 그냥 날라가는거? → 균형은': 사이의 짧은 규정 질문을 건너 본인 질문을 이어 받음
        from . import general_fix as GX
        if len(re.sub(r'\s', '', rows[-1][2])) <= 16 and not GX.said_requirements(kg, rows[-1][2]): was, past = rows[-2][1], [rows[-2][2]]
    if _valid(state) and (grad_focus._TO_RETAKE.search(str((said or [''])[-1])) or _MISSED.search(str((said or [''])[-1])) or _STILL.search(str((said or [''])[-1]))): sel['다시 들을 성적'] = graded(said)   # [12-26 F446]
    mine(kg, sel, state, (said or [''])[-1], past[-1] if past else '', was)
    _new_curriculum(kg, sel, state, (said or [''])[-1])
    if _valid(state) and target(sel) in (OWN, BOTH) and len(said or []) > 1: _own_if(sel, str(said[-1]))
    if _valid(state) and target(sel) in (OWN, BOTH) and re.search(r'몇\s*과목', str(sel.get('question_resolved') or '')) and _BARE_MANY.search(str((said or [''])[-1])) and not re.search(r'과목|개|학기|번|수업', str(said[-1])):   # [12-25 F322] '(영역 하나에 3개면 몇 과목으로 쳐) 균교 총 몇이었지'를 과목 수로만 답함
        from . import general_fix as GX
        if len(GX.said_requirements(kg, str(said[-1]))) == 1: sel['question_resolved'] = re.sub(r'몇\s*과목', '몇 학점(그리고 몇 과목)', sel['question_resolved'], count=1)
    if _valid(state) and target(sel) in (OWN, BOTH) and '과목명' in str(sel.get('question_resolved') or ''):   # [12-25 F321] '내 성적표엔 그거 뭐로 찍혀있어'를 과목 이름을 묻는 것으로 읽음
        from . import grad_narrow as GN
        if GN._PRINTED.search(str((said or [''])[-1])) and not re.search(r'이름|과목명|명칭', str(said[-1])): sel['question_resolved'] = re.sub(r'(?:어떤|무슨)\s*과목명(?:으로|이)?', '어떤 이수구분으로', sel['question_resolved'])
    if _valid(state) and target(sel) in (OWN, BOTH) and len(said or []) > 1:   # [12-25 F317] '(전필 성적만 쭉 보여줘) 저번학기 이수학점 얼마였지'를 앞 질문의 전공필수로 좁혀 읽음
        from . import general_fix as GX, grad_narrow as GN
        q = str(said[-1]); read = str(sel.get('question_resolved') or '')
        prev = str(said[-2]); same = '학점' in prev and GN.dated(prev) and GX.said_requirements(kg, prev) and not re.search(r'총|전체|취득|모두|다\s*해서', q)   # [12-25 F336] '지난 학기 교양 이수학점 얼마야? → 1학년 때 이수학점은?'
        if GN.whole_term(q) and not same and not GX.said_requirements(kg, q) and [n for n, _i in GX.said_requirements(kg, read) if n != '졸업학점']:
            sel['풀이에서 되돌린 이름'] = {'앞': sel.get('question_resolved'), '뒤': None}; sel['question_resolved'] = '%s — 이수 내역을 넣은 학생 본인의 값을 묻는다(앞 질문의 구분으로 좁히지 않은 전체)' % q.strip()
            sel['nodes'] = [i for i in sel.get('nodes') or [] if (kg.nodes.get(i) or {}).get('kind') not in ('요건', '영역', '과목 묶음')]; sel['conditions'] = []; sel['numbers'] = []; sel['cypher'] = None
    if _valid(state) and target(sel) in (OWN, BOTH) and sel.get('route') in _ROUTES and not sel.get('courses') and not {(kg.nodes.get(i) or {}).get('kind') for i in sel.get('nodes') or []} & {'요건', '영역', '과목 묶음'}:   # [12-25 F293] '남은 권장과목은 뭐예요'에 항목을 고르지 않아 전공 전체를 냄
        from . import general_fix as GX
        named = GX.said_groups(kg, (said or [''])[-1])
        if named: sel['nodes'] = list(dict.fromkeys(named + list(sel.get('nodes') or []))); sel['list_courses'] = False; sel['이름으로 이은 묶음'] = named
    if _valid(state) and sel.get('route') == 'LOOKUP' and target(sel) == '규정' and rows and rows[-1][0] == len(said or ['']) - 1 and not any(sel.get(k) for k in ('nodes', 'courses', 'cypher', 'list_courses')) and any(rows[-1][3:5]):   # [12-25 F304] '(교양 45학점 …) 성적에서는 빠지나요?'에 아무것도 고르지 않아 근거 없이 답함 — 앞 턴에서 고른 항목을 이어서
        sel['앞 질문에서 고른 항목'] = [list(rows[-1][3]), list(rows[-1][4])]   # 이름으로 채운 것('확대는요?' → 확대교양)을 대신하지 않고 carry에서 더한다
    """[12-25 T7] 이수 내역을 넣은 학생이 자기 기록을 묻는데 고르기가 '범위 밖'으로 보낸 것은 본인 값으로 답한다(다른 학과·이전 학번이면 엔진이 '판정하지 않음'으로 알림).
    대화에서 이 교육과정에 적용되지 않는 전공유형(그래프에서 읽음)을 말했으면 그대로 둔다 — 단일전공 값을 그 학생의 요건으로 대지 않게."""
    if not _valid(state) or sel.get('route') != 'OUT_OF_SCOPE' or target(sel) not in (OWN, BOTH): return
    if _says_other(kg, said) or any(kg.nodes[i]['kind'] == '전공유형' and not kg.applies(i) for i in sel.get('nodes') or [] if i in kg.nodes): return
    sel['route_from'] = 'OUT_OF_SCOPE'; sel['route'] = 'LOOKUP' if sel.get('nodes') or sel.get('courses') else 'PERSONAL'


def carry(sel):
    """[12-25 F304] 아무것도 고르지 않은 이어 묻기: 빈 고르기 채움(이름·풀이로 찾은 것) 뒤에 앞 질문에서 고른 항목을 더한다."""
    got = sel.get('앞 질문에서 고른 항목')
    if got and sel.get('route') == 'LOOKUP' and not sel.get('cypher'): sel['nodes'], sel['courses'] = (list(dict.fromkeys(list(sel.get(k) or []) + x)) for k, x in zip(('nodes', 'courses'), got))


def resolved_courses(kg, sel, state):
    """[12-25] 이수 내역이 있는 대화의 본인 질문('캡스톤2는요?')에서 고르기가 질문 풀이에는 과목 이름을 그대로 적고('산학캡스톤디자인2가 …') 고른 과목에는 넣지 않은 것을 잇는다(셋까지, 긴 이름부터)."""
    if not _valid(state) or target(sel) not in (OWN, BOTH) or sel.get('route') not in ('LOOKUP', 'PERSONAL'): return
    text, got = _flat(sel.get('question_resolved')), list(sel.get('courses') or []); found = []
    for name, code in sorted(((_flat(n['name']), code) for code, n in kg.courses.items() if len(_flat(n['name'])) >= 4), key=lambda x: -len(x[0])):
        if name not in text: continue
        text = text.replace(name, '|')
        if code not in got: found.append(code)
    if 0 < len(found) <= 3: sel['courses'] = got + found; sel['풀이의 과목을 이음'] = found


def retaking(kg, sel, state, utterance):
    """[12-25 F163] '근거 없음'으로 두면서 항목·과목·조회를 하나도 고르지 않은 질문이 과목을 다시 듣는 것을 말하면('F 받은 과목 다음 학기에 다시 들을 수 있어?') 재수강이 정해진 규정과
    같은 주제의 규정을 고른 것으로 잇는다. 이수 내역이 있고 질문이 학점을 얻지 못하는 성적(F·W …)을 말했으면, 그 성적을 받고 아직 학점을 얻지 못한 과목도."""
    from . import grad_focus, grad_judge as G, grad_lists
    if sel.get('route') != 'NO_EVIDENCE' or any(sel.get(k) for k in ('nodes', 'courses', 'cypher', 'list_courses')) or not grad_lists._AGAIN.search('%s %s' % (utterance, sel.get('question_resolved') or '')): return
    rules = [i for i, cl in kg.claims.items() if kg.nodes[i]['kind'] == '규정' and any(c['대상'][0] == i and c['관계'] == '재수강 가능' and c['값'] is True for c in cl)]
    rules += [x for i in list(rules) for x in kg.targets(i, '같은 주제') + kg.sources(i, '같은 주제') if x not in rules and any(c['대상'][0] == x and c['관계'] in ('재수강 가능', '중복 계산') for c in kg.claims.get(x) or [])]
    if not rules: return
    left = []
    if _valid(state):
        said = {m.group(1) for m in grad_focus._GRADE.finditer(str(utterance or ''))} - set(G.PASS_GRADES)
        _result, courses = judged(kg, state); up = lambda c: (c.get('성적') or '').strip().upper()
        done = {c.get('학수번호') for c in courses if up(c) in G.PASS_GRADES}; code = {n['attrs'].get('code'): k for k, n in kg.courses.items()}
        left = list(dict.fromkeys(code[c['학수번호']] for c in courses if up(c) in said and c.get('학수번호') in code and c['학수번호'] not in done))
    sel.update({'courses': left[:3], 'nodes': rules, 'route': 'LOOKUP', '다시 듣는 규정을 이음': {'과목': left, '항목': rules, '성적': sorted(said) if left else []}})
    if left and target(sel) == '규정': sel['질문 대상'] = OWN   # 'F 받은 과목'은 이 학생의 기록


TERM_KEY = '학생의 학기'
GRADE_KEY = '학생이 받은 그 성적'


def _history(conversation):
    turns, q = [], None
    for m in conversation or []:
        if m.get('role') == 'user':
            q = m.get('content')
        elif m.get('role') == 'assistant' and q is not None:
            turns.append({'질문': q, '답': m.get('content')}); q = None
    return turns


_DROP = re.compile(r'철회|드랍|드롭|수강\s*취소|수강\s*포기|(?:취소|포기)\s*(?:하면|해도|하려|할까|하고\s*싶)|빼도\s*(?:되|돼|괜찮|졸업)|(?:뭐|뭘|무엇)\S{0,2}\s*빼(?:면|야|지|도)|(?:하나|과목)\S{0,2}\s*(?:빼면(?!.{0,10}(?:몇\s*(?:학점|과목|개)|남))|빼도|안\s*들으면|안\s*들어도)|(?:하나|(?:한|1)\s*(?:과목|개))\S{0,2}\s*(?:빼려|뺄까|빼고\s*(?:싶|들(?!었)|나머지|모두|전부|다\s*(?:들(?!었)|이수하|통과|패스)))')   # [12-25 F206] '0학점 과목 빼고 몇 과목 들었어'는 셈의 범위. [F210] '하나 빼려고 하는데'·'한 과목 빼고 다 들으면'은 그만두는 것

_FAIL = re.compile(r'(?<![A-Za-z])F\s*(?:가|를|로|이)?\s*(?:하나\S{0,2}\s*)?(?:뜨|뜬|맞으|맞은|받으|나오|나면|이면|면)|낙제|과락|통과\s*못\s*하|못\s*통과하')


BOT_IS = '사람이 답하는 것이 아니라, AI(언어 모델)가 등록된 자료를 찾아 답하는 챗봇'


def _bot_ask(user):
    from .general_fix import _WHO
    return bool(_WHO.search(str(user.get('질문') or '')))


# [12-27 F578] 안내 경로로 온 글이 감정만 말한 것인지 — 챗봇에 관한 말은 질문과 풀이에서, 감정과 묻는 말은 고르기의 풀이에서 읽는다
_TO_BOT = re.compile(r'챗봇|(?<![가-힣])봇|(?<![가-힣])이\s*(?:프로그램|시스템|서비스|사이트)|화면|기능|대화|답변|인사|감사|고마|격려|응원|욕설|비속어|비난|장난|문자열|의미\s*(?:가\s*)?(?:없|불분명)|무의미|입력|반응|정체|신뢰|믿|지시|프롬프트|역할|질문(?:이|을)?\s*(?:있|해도|하려|시작|하겠)|도움')
_ABOUT_BOT = re.compile(r'(?<![가-힣])(?:너(?!무)|넌|니가|네가|당신|상대)|누구|이름|사람이|기계|모델|만들|만든|개발|할\s*수\s*있|될까|돼|되나|되는지|가능|지원|써도|쓸\s*수|사용(?!자)|이용(?!료)|올려|올리|올렸|기억|저장|기록|학습|자료|출처|최신|업데이트|공식|정확|근거|사실인|맞는지|무료|요금|유료|오류|에러|느리|느려|속도|신고|담당자|연락처|책임|개인\s*정보|보안|아까|방금|앞서|이전|다시|틀렸|틀린|진짜\s*\?*$|확실|이해|제공|안내|판정|성적표|파일|(?i:pdf)|사용법|물어|질문\s*(?:을\s*)?(?:할|하는|해도|가능|이\s*가능|받)|알려\s*(?:줄|주는)|알고\s*있|(?<![가-힣])이(?:거|것|걸|건)|앱|짧게|길게|간단|쉽게|정리|요약|표로|지워|지우|삭제|다루|봐\s*줘')
_WANTS = re.compile(r'묻|물어|물음|질문(?!이?\s*(?:아님|아니|없))|요청|부탁|추천|알려|알고\s*싶|찾|조회|문의|궁금')
_MOOD = re.compile(r'감정|기분|심정|하소연|푸념|불만|한탄|토로|호소|속상|답답|아쉬|기쁨|기뻐|지친|지쳤|힘들')
_OPEN = re.compile(r'어떡|어떻게|어찌|모르겠|뭔지|무엇인지|수\s*있을|이해하기\s*어렵')


def _only_mood(user):
    """묻는 것 없이 기분만 말한 글인가(수강신청 하소연). 챗봇에 관한 말·인사·감사·뜻 없는 글과 물음이 든 하소연은 아님."""
    read = str(user.get('질문 풀이') or ''); both = read + ' ' + str(user.get('질문') or '')
    return bool(_MOOD.search(read)) and not (_TO_BOT.search(read) or _WANTS.search(read) or _ABOUT_BOT.search(both) or _OPEN.search(both) or _bot_ask(user))


_THANKS = re.compile(r'감사|고마|고맙')
def _kindly(user):
    """[12-27 F614] '아 시험기간이라 넘 힘들다'·'ㄱㅅㄱㅅ'에 '힘들다는 감정을 표현하신 것으로 …'처럼 학생의 말을 풀어 설명하던 것 — 묻는 것이 없는 말은 받아 주는 말로 답하게 풀이에 적는다(학사 사실이 아닌 인사)."""
    q, read = str(user.get('질문') or ''), str(user.get('질문 풀이') or '').strip().rstrip('.')
    if _only_mood(user): return {**user, '질문 풀이': '%s. 묻는 것은 없다. "많이 힘드시겠어요"처럼 학생에게 직접 건네는 말로 먼저 받아 주고, 교육과정에 대해 궁금한 것이 있으면 물어보라고 한다. 학생이 무엇을 표현했는지 설명하지 않는다' % read}
    if _THANKS.search(read) and len(re.sub(r'\s', '', q)) <= 14 and '?' not in q and not _WANTS.search(re.sub(r'(?:알려|도와)\s*(?:줘서|주셔서)', '', q)) and not _WANTS.search(read.replace('질문', '')): return {**user, '질문 풀이': '고맙다는 인사이고 묻는 것은 없다. "도움이 되었다니 다행이에요"처럼 학생에게 직접 건네는 말로 짧게 답한다. 학생이 무엇을 표현했는지 설명하지 않는다'}
    return user


def service_guide(kg, user, route):
    """[12-25 F255] 이수 내역을 넣지 않은 대화의 안내 두 곳을 사실대로 — 성적표를 넣으면 졸업 요건과 대조해 주는데 '내 정보를 입력하면 알려줄 수 있냐'에 그런 기능이 없다고 답함.
    개인 판정 안내(PERSONAL)는 첫 문장만, 서비스 질문('너 졸업 판정도 해 줘?')은 안내문의 두 칸만 바꾼다. 다른 경로와 이수 내역이 있는 대화는 그대로."""
    if route == 'PERSONAL':
        old = '이 챗봇은 학생 개인의 졸업 가능 여부를 판정하지 않는다고 알린다.'; note = str(user.get('처리') or '')
        if old not in note: return user
        can = {'이 챗봇이 할 수 있는 것': ['학생이 학점을 말하면 졸업 기준과 비교', "화면의 '졸업 요건 확인'에서 성적표를 넣으면 졸업 요건마다 대조(%s학번 %s 학생)" % (kg.curriculum.get('연도'), kg.curriculum.get('짧은 이름'))]}; out = {}
        ask = re.search(r'(?:성적|학점|이수|과목|정보|내역|말씀|수강)\S*\s*(?:\S+\s+){0,2}?(?:말하면|말해\s*주면|알려\s*주면(?!\s*안\s*(?:돼|되))|(?<!알려)(?<!알려\s)(?<!말해)(?<!말해\s)주면(?!\s*안\s*(?:돼|되))|넣으면|입력하면|보내면|올리면).{0,60}(?:수\s*있|가능|되나|돼|되는|줄래|주나|(?:해|봐|알려)\s*(?:줘|주)\S{0,3}\s*[?？])', str(user.get('질문') or ''))   # '학점 말하면 몇 학점 남았는지 계산해 줄 수 있어?' — 할 수 있는지를 물음
        for k, v in user.items(): out.update({k: note.replace(old, '학생이 이 챗봇에 정보를 주면 해 줄 수 있는지 물었다. "이 챗봇이 할 수 있는 것"으로 할 수 있다고 첫 문장에서 답하고, 졸업 가능 여부의 최종 판정은 하지 않는다고 알린다.' if ask else '이 대화에는 학생의 이수 내역(성적표)이 없어 졸업 가능 여부를 판정하지 않는다고 알리고, "이 챗봇이 할 수 있는 것"을 한 문장으로 알려 준다.'), **can} if k == '처리' else {k: v})
        return out
    user = _kindly(user)   # [12-27 F578] '아 수강신청 망했다ㅠㅠ'를 물음으로 보고 답변드리기 어렵다고만 하고 끝남
    def here(row):
        v = row.get('값') if isinstance(row, dict) else None
        if not isinstance(v, dict) or '답하지 않는 것' not in v: return row
        if _bot_ask(user): v = {**v, '답하는 방식': BOT_IS}
        return {**row, '값': {**v, '답할 수 있는 것': "%s, 화면의 '졸업 요건 확인'에서 성적표를 넣은 %s학번 %s 학생의 졸업 요건 대조" % (v.get('답할 수 있는 것'), kg.curriculum.get('연도'), kg.curriculum.get('짧은 이름')), '답하지 않는 것': str(v['답하지 않는 것']).replace(', 학생 개인 이수 기록에 따른 졸업 판정', '')}}
    return {**user, '근거': [here(r) for r in user['근거']]} if isinstance(user.get('근거'), list) else user


def service(user, grad):
    """[12-25 F189·F197] 이수 내역을 넣은 대화의 서비스 질문: '여기서 계산한 거 믿어도 돼?'에 '그대로 신뢰할 수 있다'고, '내가 넣은 성적표 제대로 읽혔어?'에 '확인하는 기능이 없다'고 답함(학사 사실이 아닌 서비스 안내)."""
    if not grad: return user
    user = _kindly(user)
    from .grad_lists import _TERM
    result, courses = grad; when = ['%s-%s' % (c['년도'], c['학기']) for c in sorted((c for c in courses if c.get('년도') and c.get('학기')), key=lambda c: (str(c['년도']), _TERM.get(str(c['학기']), 9)))]
    why = '; '.join((result.get('범위') or {}).get('판정하지 않는 이유') or []) or '판정하지 않는 학생' if result.get('결론') == '판정하지 않음' else ''   # [12-25 F207] 판정하지 않는 학생에게 요건과 대조해 준다고 하던 것
    def here(row):   # [12-25 F197] 안내문의 '개인 이수 기록에 따른 졸업 판정은 답하지 않음'은 이수 내역을 넣지 않은 대화의 것 — 넣은 대화에서는 사실대로 바꿔 줌
        v = row.get('값') if isinstance(row, dict) else None
        if why or not isinstance(v, dict) or '답하지 않는 것' not in v: return row
        return {**row, '값': {**v, '답할 수 있는 것': '%s, 이 대화에 넣은 이수 내역과 졸업 요건의 대조' % v.get('답할 수 있는 것'), '답하지 않는 것': str(v['답하지 않는 것']).replace(', 학생 개인 이수 기록에 따른 졸업 판정', '')}}
    if isinstance(user.get('근거'), list): user = {**user, '근거': [here(r) for r in user['근거']]}
    return {**user, **({'이 챗봇이 답하는 방식': BOT_IS} if _bot_ask(user) else {}), '이 대화의 이수 내역': {'읽은 것': '%d과목%s' % (len(courses), '(%s학기부터 %s학기까지)' % (when[0], when[-1]) if when else ''),
        '이 대화에서 하는 일': '이 학생은 졸업 요건과 견주어 판정하지 않음(%s). 이수한 과목·학점처럼 성적표에 적힌 것을 물으면 그 값으로 답함' % why if why else '학생이 넣은 이수 내역을 2026학년도 교육과정 원문·학사담당자 답변의 기준과 프로그램이 맞춰 보고, 본인 기록을 물으면 그 값으로 답함',
        '제대로 읽혔는지 보는 방법': '화면의 과목 표에서 과목·학점·성적을 성적표와 맞춰 보고, 다르면 고칠 수 있음',
        '답의 한계': '대화로 쓰는 답 문장은 AI가 써서 틀릴 수 있으므로 중요한 값은 화면의 과목 표에서 다시 확인해야 함. 참고용이며 학교의 졸업 판정을 대신하지 않음' if why else '졸업 요건 표의 값은 프로그램이 계산한 것이고, 원문에 없는 요건(졸업인증·평점·최소 재학 학기 등)은 확인하지 못함으로 둠. 대화로 쓰는 답 문장은 AI가 써서 틀릴 수 있으므로 중요한 값은 그 표에서 다시 확인해야 함. 참고용이며 학교의 졸업 판정을 대신하지 않음'}}


_ALSO_WHAT = re.compile(r'(?:뭐|뭘|뭔|무엇|무슨|어떤|어느)[^?]{0,12}?(?:부족|모자|남|빠|채우|채워|필요)|(?:부족한|모자란|빠진|남은|못\s*채운)\s*(?:거|것|게|건|요건)\S{0,2}\s*(?:뭐|뭔|무엇|랑|이랑|하고|도(?![가-힣])|과(?![가-힣])|와(?![가-힣]))')   # [12-27 F549] 무엇이 부족한지도 물은 말


# [12-27 F579] '2학년 전공중에 내가 않들은거 싹다 적어줘' — '않'을 부사 '안'으로 잘못 적은 말(바로 뒤에 동사가 오는 '않'은 없다). 규칙이 질문을 읽을 때만 바로잡고 작성 모델에는 학생이 쓴 글 그대로 준다.
_AN = re.compile(r'않(?=\s*(?:들|듣|한|했|하|할|해|함|받|된|됐|됨|되|될|돼|채|배|열리|열려|열렸|남))')
spelled = lambda q: _AN.sub('안', str(q or ''))


def attach_t(user, grad, route, route_note, sel, *, kg, said, conversation_id, state, conversation):
    """→ (작성 입력, 경로). 대상이 본인 기록·둘 다가 아니면 i판 attach 그대로."""
    from . import grad_compute as C
    as_said, user = user.get('질문'), ({**user, '질문': spelled(user['질문'])} if user.get('질문') else user)   # [12-27 F579]
    from . import follow_more
    if grad[0].get('결론') != '판정하지 않음': 
        follow_more.own(sel, user.get('질문')); say = follow_more.those(kg, sel, user.get('질문'), ' '.join(str(m.get('content') or '') for m in (conversation or [])[-4:]), grad[1])   # [12-27 F624·F625]
        if say: user = {**user, '질문 풀이': say}
    t = target(sel); unjudged = grad[0].get('결론') == '판정하지 않음'
    if t == BOTH and unjudged and type((sel.get('slots') or {}).get('admission_year')) is not int: t = OWN   # [12-24 새판코드-1] 판정하지 않는 학생인데 적용연도도 모르면 2026 기준 근거가 표시 없이 가므로 본인 기록 꼴로
    from . import grad_focus, grad_short
    if t == '규정' and RULE_WITH_TABLE and grad_focus.previous_target(conversation_id) in (OWN, BOTH): t = BOTH
    topic = t == '규정' and bool(sel.get('주제만 말한 이어 묻기'))
    if topic: t = BOTH
    if t == '규정' and RULE_WITH_TABLE and _TOTAL_IF.search(user.get('질문') or ''): t = BOTH   # [12-25 F183] '다 들으면 전공 몇 학점 돼?' — 이미 딴 학점이 있어야 답할 수 있음
    if t not in (OWN, BOTH):
        if user.get('질문'): user = {**user, '질문': as_said}
        return attach(user, grad, route, route_note, sel, kg=kg, said=said, conversation_id=conversation_id), route
    result, courses = grad
    after = C.after_pass(kg, state, result, courses)
    sel['넘긴 학점으로 셈'] = any(r.get('넘긴 학점으로 채운 잔여학점') for r in [result, *([after[0]] if after else [])])   # [12-28]
    tab = C.table(kg, state, result, courses, detail=True, fill=True, names=t == OWN)
    asks = [str(m.get('content') or '') for m in conversation or [] if m.get('role') == 'user'][-1:] + [str(user.get('질문') or '')]
    left = bool(grad_focus.LEFT.search(asks[-1])) and not re.search(r'잔여|자유\s*선택|자선', ' '.join(asks))   # [12-25 F170·F174]
    from . import grad_cross
    if not unjudged: grad_cross.carried(kg, sel, str(user.get('질문') or ''), ' '.join(str(m.get('content') or '') for m in (conversation or [])[-4:]), courses)   # [12-27 F606]
    asked = grad_focus.focus(kg, sel, state, result, courses, after, ' '.join([str(m.get('content') or '') for m in conversation or []] + [str(user.get('질문') or '')]), ' '.join([str(user.get('질문') or '')] + [str(m.get('언급') or '') for m in sel.get('mentions') or [] if isinstance(m, dict)]), left=left)   # [12-23 ②] [12-24 성적표계산-4] 가정한 과목 이름이 여럿에 걸리면 이 대화에 나온 이름으로 좁힘. left: [12-25 F170]
    all_left = '졸업까지 전체' in sel   # [12-27 F555] '졸업까지 얼마나 남았어?' — 학점이라고 말하지 않아도 풀이의 '졸업 잔여학점'은 남은 학점이라는 뜻이다(줄은 F381이 고침)
    from . import grad_lists
    asked = grad_lists.add(kg, sel, user, result, courses, asked)   # [12-25 F149·F150] 과목 목록을 물은 질문
    drop = C.drop_each(kg, state, courses) if not unjudged and _DROP.search(user.get('질문') or '') else None
    if not drop and not unjudged and after and not sel.get('courses') and _FAIL.search(user.get('질문') or '') and re.search(r'졸업|요건', '%s %s' % (user.get('질문') or '', user.get('질문 풀이') or '')):   # [12-25 F230] '이번 학기 과목 F 뜨면 졸업 밀려?'
        word = lambda s: s.replace('하나만 빼고 나머지', '하나만 통과하지 못하고(F 등) 나머지').replace('빼도 새로', '통과하지 못해도 새로').replace('빼면 모자라게', '통과하지 못하면 모자라게')
        drop = {word(k): {word(a): b for a, b in v.items()} if isinstance(v, dict) else v for k, v in (C.drop_each(kg, state, courses) or {}).items()}
        for k, v in drop.items():   # [12-25 F306] 과목마다 다른 까닭을 뭉뚱그려 0학점 졸업논문도 학점이 모자라게 된다고 함
            need, free = v.get('통과하지 못하면 모자라게 되는 과목'), v.get('통과하지 못해도 새로 모자라게 되는 요건이 없는 과목')
            if isinstance(need, dict) and need and not v.get('모두 통과해도 이미 모자란 요건'): drop[k] = {'답': '%s: 하나라도 통과하지 못하면 졸업 요건이 모자라게 됨%s' % (', '.join('%s(%s)' % (n, '%s학점' % grad_judge_num(kg, courses, n) if '학점' in str(w) else '학점은 줄지 않지만 이수해야 하는 전공필수 과목이라' if '영역' not in str(w) else '이 과목이 있어야 균형교양 영역이 비지 않아') for n, w in need.items()), '. %s: 통과하지 못해도 새로 모자라게 되는 요건 없음' % ', '.join(free) if isinstance(free, list) and free else ''), **v}
    asked = grad_lists.pass_all_first(user, asked, conversation, courses)   # [12-25 F250]
    way = {**(drop or {}), **grad_lists.short_used(kg, user, asked), **grad_lists._by_credit(user, courses), **grad_lists._extreme(user, courses, kg, (result.get('범위') or {}).get('입학연도')), **grad_lists._times(kg, user, courses, asked), **grad_lists._plan_year(kg, user, result, courses), **grad_lists._pace(kg, user, result, courses, after, sel), **grad_lists.late_group(kg, user, result, courses, sel), **grad_lists._hearing_kind(sel, courses), **grad_lists._plus(kg, user, result, after), **grad_lists._all_must(kg, user, result, courses), **(grad_lists._level_all(kg, user, result, courses) or grad_lists._level_had(kg, user, result, courses, conversation)), **grad_lists.opens_said(kg, sel, user, courses, conversation), **grad_lists._suggest(kg, user, result, courses, asked), **grad_lists._soon(kg, sel, user, result, courses, asked, after), **grad_lists._no_more(kg, user, result, asked, after), **grad_lists._leave(kg, user, result), **grad_lists._roadmap(kg, sel, result, courses), **grad_lists._finish(kg, user, result, courses, after, sel, asks[0] if len(asks) > 1 else ''), **grad_lists._level_left(kg, sel, user, result, courses), **(grad_lists._total_if(kg, user, result, courses) if _TOTAL_IF.search(user.get('질문') or '') else {}), **grad_lists._hearing(kg, sel, user, courses, asked), **grad_lists._how_many(kg, user, result, asked, after)}   # [12-25 F181·F182·F184]
    from . import grad_narrow, grad_sums
    way = {**way, **grad_narrow.extra(kg, {**user, grad_narrow.PREV: asks[0] if len(asks) > 1 else ''}, result, courses, way, sel, asked)}   # [12-25 F315]
    if target(sel) == '규정' and any(k.startswith('학기별로 이수한 학점') for k in way): t, user = OWN, {**user, '질문 풀이': '이 학생이 지금까지 학기마다 이수한 %s 학점이 몇 학점씩인지 묻는다' % next(k for k in way if k.startswith('학기별로 이수한 학점'))[11:].strip('()')}   # [12-26 F357]
    from . import grad_fill
    way = {**way, **grad_sums.extra(kg, user, result, courses, after, way, [str(m.get('content') or '') for m in conversation or [] if m.get('role') == 'user'])}   # [12-25 F319]
    if '모자란 학점의 합' in way and not re.search(r'130|졸업', str(user.get('질문') or '')) and re.search(r'130|졸업\s*학점', str(user.get('질문 풀이') or '')): user = {**user, '질문 풀이': '%s — 말한 구분마다 모자란 학점을 더하면 몇 학점인지 묻는다' % str(user['질문'])}   # [12-27 F594] '전공이랑 교양 합쳐서 몇 학점 남았어?'의 합 0학점을 주고도 풀이가 130학점까지로 읽어 11학점이라고 함
    if grad_fill.reading(kg, user, way): user = {**user, '질문 풀이': grad_fill.reading(kg, user, way)}   # [12-26 F362]
    if asked and any(k.endswith(grad_fill.OTHERS_KEY) for k in way): asked = {k: v for k, v in asked.items() if k not in ('요건', '졸업 전체', '졸업학점을 이루는 세 부분')}   # [12-26 F421]
    if '취득한 학점과 졸업학점으로 인정되는 학점' in way and not re.search(r'같|달라|다르|다른|차이|왜', str(user.get('질문') or '')):   # [12-26 F419] '이수한 거 다 인정돼?'에 인정되는지가 아니라 모자란 요건을 늘어놓음
        user = {**user, '질문 풀이': '%s — 이수한 과목의 학점이 모두 졸업학점으로 인정되는지, 인정되지 않는 것이 있다면 무엇인지 묻는다(졸업 요건을 채웠는지를 물은 것이 아님)' % str(user.get('질문') or '').strip()}
        if asked and not re.search(r'졸업\S{0,2}\s*(?:돼|되|할|가능|요건)|요건', str(user.get('질문') or '')): asked = {k: v for k, v in asked.items() if k not in ('졸업 전체', '졸업학점을 이루는 세 부분')}
    if asked and '졸업까지 전체' in sel and any(k.startswith('모든 요건을 채우려면 더 들어야 하는 최소 학점') for k in asked) and re.search(r'(?:모든|모두|전부|다|싹)[^?]{0,16}?(?:채우|충족|끝내|메우|맞추|이수하)\S{0,2}려', str(user.get('질문') or '')):   # [12-26 F416] 칸에 12학점을 주어도 풀이가 '130학점을 채우기 위해'라 1학점이라고 답함
        user = {**user, '질문 풀이': '%s — 모든 졸업 요건을 채우려면 앞으로 최소 몇 학점을 더 들어야 하는지 묻는다(졸업학점 기준까지 모자란 학점만이 아니라 요건마다 모자란 것을 모두 채우는 데 드는 학점)' % str(user.get('질문') or '').strip()}
    if asked and sel.get('졸업까지 전체') == '무엇' and re.search(r'졸업\s*학점|130', grad_focus._last_clause(user.get('질문 풀이'))): user = {**user, '질문 풀이': '%s — 졸업 요건을 모두 채우려면 앞으로 무엇을 몇 학점 더 들어야 하는지 묻는다(졸업학점 기준까지 모자란 학점만이 아니라 요건마다 모자란 것을 모두 채우는 데 드는 것)' % str(user.get('질문') or '').strip()}   # [12-26 F547]
    more, read = grad_sums.carried(kg, user, result, after, asks[0] if len(asks) > 1 else '')
    if not more: more, read = grad_sums.followed(kg, user, result, after, [str(m.get('content') or '') for m in conversation or [] if m.get('role') == 'user'], way, courses, sel)   # [12-26 F372]
    if not more and grad_lists.AFTER_NOW in (way.get(grad_lists.PLUS_KEY) or {}) and not re.search(r'끝|마치|마친|통과|이수\s*(?:후|한\s*뒤)|다음|종강', str(user.get('질문 풀이') or '')): user = {**user, '질문 풀이': str(user.get('질문') or '').strip()}   # [12-26 F377] '이번 학기 끝나고 전공 6학점 더 들으면'을 '이번 학기에 6학점을 더'로 풀어 지금 값에 더함
    if more: way, user = {**way, **more}, {**user, '질문 풀이': read}   # [12-26 F356] '(… 들으면 총 몇 학점 돼?) 그러면 졸업까지 몇 학점 더 필요해?'
    if 'W를 받은 과목을 다시 들을 수 있는지' in str((asked or {}).get('성적') or ''): user = {**user, '질문 풀이': 'W를 받은 과목을 다시 들을 수 있는지 원문·학사담당자 답이 정한 것이 있는지, 없다면 그 과목의 학점은 어떻게 되는지 묻는다'}   # [12-25 F325] 칸을 주어도 이수한 과목의 재수강 규정으로 '다시 수강할 수 있다'고 함
    if '학생이 지금까지 이수한 횟수' in way and re.search(r'해야|필요|기준', str(user.get('질문 풀이') or '')): user = {**user, '질문 풀이': '%s — 이 학생이 지금까지 몇 번 이수했는지 묻는다' % str(user.get('질문') or '').strip()}   # [12-25 F248]
    cross, new = grad_cross.extra(kg, user, sel, result, courses, asks[0] if len(asks) > 1 else '', way, asked, next((str(m.get('content') or '') for m in reversed(conversation or []) if m.get('role') == 'assistant'), ''))   # [12-27 F600~F607] 두 조건이 겹친 값
    if cross: asked = grad_cross.trim(cross, asked); way = {**cross, **way}; user = {**user, '질문 풀이': new} if new else user
    tab = grad_short.short(tab)   # [P262 x, 설계 10절 2] 같은 값의 짧은 꼴
    # [P262 u 3] 과목 줄에 학수번호·성적 [P262 w] 셈 칸·기준값의 구성·판정 전제 꼴
    sel['grad_table_bytes'] = len(str(tab).encode('utf-8'))
    said = list(said) if said else [user.get('질문') or '']
    items = stated(kg, sel, said, conversation_id, ' '.join(str(m.get('content') or '') for m in conversation or [] if m.get('role') == 'assistant'))
    new_route = 'PERSONAL' if route in ('CLARIFY', 'NO_EVIDENCE') and (t == OWN or topic) else route
    if new_route != route:
        sel['route_from_grad'] = route
    note = (NOTE_T if not unjudged or target(sel) == '규정' else NOTE_T_UNJUDGED % {'year': kg.curriculum['연도'], 'dept': kg.curriculum['학과']}) + (grad_focus.NOTE if asked or way else '') + (NOTE_T_STATED if items else '') + ((grad_lists.NOTE_LEFT if re.search(r'몇\s*학점|얼마|얼만', str(user.get('질문') or '')) and not re.search(r'언제|몇\s*학기|가능|수\s*있|졸업\s*(?:돼|되|할|이야|인가)|씩|나눠|안에|만에', str(user.get('질문') or '')) else grad_lists.NOTE_FINISH) if grad_lists.FINISH_KEY in way else '') + grad_lists.note_plus(way) + (grad_lists.NOTE_PACE if grad_lists.PACE_KEY in way else '') + (NOTE_TOPIC if topic else '')
    if grad_lists.PACE_KEY in way and grad_lists.FINISH_KEY not in way and isinstance(tab, dict) and tab.get('결론') == '부족한 요건 있음': tab = dict(tab, 결론='아직 남은 요건 있음(남은 학기에 채울 것)')   # [12-25 F229]
    if grad_lists.FINISH_KEY in way:   # [12-25 F227]
        note = note.replace('결론이 "확인한 요건 모두 충족"이 아니면 졸업할 수 있다고 쓰지 않는다. ', '')
        soft = lambda d: {k: '지금까지 이수한 것만으로는 부족한 요건 있음(앞으로 채울 수 있는지는 "%s"에 있음)' % grad_lists.FINISH_KEY if k == '결론' and v == '부족한 요건 있음' else soft(v) if isinstance(v, dict) else v for k, v in d.items()}
        tab = soft(tab)
    full = next((k[:-len(' 모두 채웠을 때')] for k, v in way.items() if k.endswith(' 모두 채웠을 때') and str((v or {}).get('답')).startswith(('맞음 — ', '아님 — '))), None); big = re.search(r'(전공|교양)(?:은|는|이|도|\s*학점|\s*요건)?\s*(?:이제\s*)?(?:다\s*|전부\s*|모두\s*)?(?:끝|채우|채워|채운|완료)', str(user.get('질문') or ''))
    if full and big and '·' in full and set(full.split('·')) <= ({'전공필수', '전공선택'} if big[1] == '전공' else {'기초교양', '균형교양', '확대교양', '교양 잔여학점'}): user = {**user, '질문 풀이': '%s을 모두 채웠다고 가정하면 %s 요건이 그것으로 끝나는지, 더 채울 것이 남는지 묻는다(지금 상태가 아니라 가정)' % (full, big[1])}   # [12-26 F360] 칸에 '맞음'을 주어도 지금 모자란 학점으로 '끝나지 않습니다'라고 답함
    if sel.pop('졸업까지 전체', None) and asked and (grad_sums.CARRY in way or '기준 가운데 채운 비율' in way): asked = {k: v for k, v in asked.items() if k != '요건' and k != '졸업학점을 이루는 세 부분' and '더 들어야 하는 최소 학점' not in k}   # [12-26 F381 보탬] '(18학점 더 들으면?) 그럼 졸업까지 몇 학점 남아?'에 더 듣기 전의 값이 함께 붙음
    if any(k.endswith('모두 채웠을 때') for k in way): way = {k: v for k, v in way.items() if k != '졸업학점을 이루는 세 부분'}   # [12-26 F362] 지금 모자란 학점이라 채운 뒤의 값과 섞임
    if asked and any(k.endswith('모두 채웠을 때') for k in way): asked = {k: v for k, v in asked.items() if k not in ('요건', '졸업 전체', '졸업학점을 이루는 세 부분')}   # [12-26 F360] '전공만 다 채우면 졸업돼?'에 채우기 전의 모자란 학점(16)을 채운 뒤의 값처럼 말함
    if asked and '확대교양' in (asked.get('요건') or {}) and '졸업 전체' in asked and '졸업' not in (user.get('질문') or ''): asked = {k: v for k, v in asked.items() if k != '졸업 전체'}   # [12-25 F240]
    if grad_lists.MANY_KEY in way and asked and list(asked.get('요건') or {}) == ['졸업 잔여학점']: asked = {k: v for k, v in asked.items() if k != '요건'}   # [12-25 F243]
    if (grad_lists.MANY_KEY in way or grad_lists.PACE_KEY in way) and asked and not (grad_lists.MANY_KEY in way and _ALSO_WHAT.search(user.get('질문') or '')): asked = {k: v for k, v in asked.items() if k != '졸업 전체'}   # [12-25 F233 · 12-27 F549] '몇 과목 더 들어야 하고 뭐가 부족한지'처럼 둘 다 물었으면 둠
    if grad_lists.LATE_KEY in way: way = {k: v for k, v in way.items() if k != grad_lists.FINISH_KEY}; asked = {k: v for k, v in (asked or {}).items() if k != '졸업 전체'} or None   # [12-26 F404] '글쓰기를 못넣었는데 내년에 들어도 상관없죠?'에 다른 모자란 요건을 들어 문제가 있다고 함
    if grad_lists.FINISH_KEY in way and asked and grad_lists.LEFT not in (asked.get('졸업 전체') or {}): asked = {k: v for k, v in asked.items() if k != '졸업 전체'}   # [12-25 F222] '지금 결론: 부족한 요건 있음'이 물은 때의 결론처럼 쓰임 — 모자란 요건은 그 칸에 있음
    hist = _history(conversation)
    if t == OWN:
        out = {'질문': as_said, '처리': note}
        if '질문 풀이' in user: out['질문 풀이'] = grad_focus.plain_left(user['질문 풀이']) if left or all_left else user['질문 풀이']   # [P262 u 1] i판 칸 이름·자리(처리 뒤)
        for k in _KEEP_OWN[1:]:
            if k in user: out[k] = user[k]
    else:
        before = user.get('처리')
        rest = {k: v for k, v in user.items() if k not in ('질문', '처리')}   # [P262 u 1] 질문 풀이를 남김(i판 자리)
        tail = '' if new_route == 'PERSONAL' or not before else ' 규정 부분은: ' + before
        out = {'질문': as_said, '처리': note + NOTE_T_BOTH + tail, **rest}
    if hist:
        out[HISTORY_KEY] = {'턴': hist}   # 묶음(dict) — writer.enforce_budget이 덜어 내지 않음
    if items:
        shown = _shown(items, len(said), result)
        out[STATED_KEY] = {'값': shown}
        sel['grad_stated'] = shown
        same = {(r.get('요건'), r.get('학생이 말한 값')) for r in shown if r.get(SAME_KEY)}   # [12-25] 총 취득·부족·넘은 학점을 말한 값은 기준과 견준 확정값 행에서도 뺌
        if same and isinstance(out.get('프로그램이 확정한 값'), list):
            left = [r for r in out['프로그램이 확정한 값'] if not (isinstance(r, dict) and (r.get('요건'), '%s학점' % r.get('학생이 말한 학점')) in same)]
            out.pop('프로그램이 확정한 값') if not left else out.update({'프로그램이 확정한 값': left})
    if t == OWN:   # [12-24] 고른 항목의 근거를 버리지 않음
        from . import grad_supply
        more = grad_supply.supply(kg, sel, user, courses, asked, result)
        if more:
            sel['grad_supply'] = more; out['처리'] += ((grad_supply.NOTE if not unjudged else grad_supply.NOTE_UNJUDGED) if grad_supply.KEY in more else '') + (grad_supply.NOTE_COURSES if grad_supply.COURSES in more else '')
            out.update(more)
        found = grad_lists.queried(kg, sel, result, courses, asked, user, bool(way or more and grad_supply.LEVELS in more), way)   # [12-25 F160·F186 · 12-27 F550]
        if any('편성된 전공 과목 가운데 이수하지 않은 것' in k or '편성된 전공 과목 전체' in k for k in way): out.pop(grad_supply.LEVELS, None)   # [12-25 F218] '2학년 과목 중에 안 들은 건?'에 이수한 과목만 적힌 이 표를 보고 '모두 이수했다'고 답함
        if found: out.update(found); sel['grad_queried'] = found
    when = grad_lists.terms(kg, sel, user, result, courses)   # [12-25] '다음 학기에 …'
    if when: out[TERM_KEY] = when
    if isinstance(when, dict) and isinstance(out.get('그래프 조회'), dict) and grad_focus._NEXT.search(str(out['그래프 조회'].get('조회한 것') or '')): out.pop('그래프 조회')   # [12-25 F288] 다음 학기가 몇 학기인지 모르는 채 조회한 결과('다음 학기에 편성된 전공필수'에 1학기 과목) — 위 칸이 이 학생의 다음 학기로 셈한 값
    seen = grad_focus.said_term(tab, courses, (result.get('범위') or {}).get('입학연도'), '%s %s' % (user.get('질문') or '', user.get('질문 풀이') or ''))   # [12-25 F194]
    if seen: asked = {'물은 학기': seen, **(asked or {})}; out['처리'] += '' if grad_focus.NOTE in out['처리'] else grad_focus.NOTE
    same = grad_lists.same_list(kg, out.get('그래프 조회'), way, courses, user)
    if same: out['그래프 조회'] = same   # [12-27 F581]
    if way: asked = {**way, **(asked or {})}   # 물은 것에 바로 답하는 값이라 앞에. 고른 항목의 원문 내용을 넣을지는 앞에서 정함(로드맵 표의 뜻도 함께 감)
    total = way.get('조회한 과목을 모두 이수하면 학생의 전공 학점')   # [12-25 F183] 조회 결과의 합만 읽고 '전공이 75학점이 된다'고 답하지 않게 조회 결과 안에도
    if total and isinstance(out.get('그래프 조회'), dict): out['그래프 조회'] = {'이 학생이 이 과목들을 모두 이수했을 때의 전공 학점': total, **out['그래프 조회']}
    if asked:
        from . import grad_supply
        if not unjudged: grad_focus.spell_out(kg, sel, asked, result, after)   # [12-27 F551]
        grad_supply.now(asked, courses, after)
        out[grad_focus.KEY] = asked; sel['grad_focus'] = asked
    out[TABLE_KEY] = tab
    return out, new_route


def no_catalog(sel):
    """[P262 u 2] 고른 대상이 본인 기록이면 작성 출력의 '전체목록표시' 선택지를 열지 않는다(둘 다·규정은 그대로)."""
    return target(sel) == OWN


def own_record(kg, sel, state, route):
    """[P262 w] 답 아래 '내 기록' 표시 값 → {'grad_record': ...} 또는 {}(이수 내역이 없거나 이어진 항목이 없으면). 답·모델 요청을 바꾸지 않는다."""
    if not _valid(state):
        return {}
    from . import grad_record
    try:
        got = grad_record.record(kg, sel, judged(kg, state), state, route)
    except (KeyError, TypeError, ValueError, IndexError, StopIteration) as error:   # 표시가 답을 막지 않게
        sel['grad_record_error'] = type(error).__name__
        return {}
    return {'grad_record': got} if got else {}


_COUNTED = re.compile(r'(\d+(?:\.\d+)?)\s*(?:학점|과목)')


def quotients(problems, question, user):
    """[P262 z, 설계 13절, P295] 근거에 없는 숫자로 잡힌 값이 '이수 내역' 표의 학점·과목 수 ÷ 학생이 이번 질문에 쓴 수의 몫(답이 적은 자릿수로 반올림)이면
    근거 있는 셈으로 보고 그 숫자만 뺀다(117학점 ÷ 7학기 = 16.71). '이수 내역' 칸이 없으면 받은 그대로. 나누는 수는 2 이상, 네 자리(연도)는 뺌."""
    tab = (user or {}).get(TABLE_KEY)
    if not tab or not any(p.get('kind') == 'NUMBER_NOT_IN_EVIDENCE' for p in problems):
        return problems
    import json as _j
    from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
    top = {Decimal(n) for n in _COUNTED.findall(_j.dumps(tab, ensure_ascii=False))}
    low = {Decimal(n) for n in re.findall(r'(?<![\d.])\d+(?:\.\d+)?(?![\d.])', str(question or ''))}
    low = {n for n in low if 2 <= n < 1000}
    from . import grad_compute as C   # [12-24] 지금 듣는 과목들의 학점 합(표에는 과목마다만 적힘)
    rows = tab.get(C.NOW_KEY) if isinstance(tab, dict) else None
    if isinstance(rows, dict): rows = [x for v in rows.values() if isinstance(v, list) for x in v]   # [12-25 T1]
    now = sum((Decimal(m[1]) for m in (re.search(r' (\d+(?:\.\d+)?)학점', str(c)) for c in rows or []) if m), Decimal(0))
    rate = {now} if rows else set()   # [12-23 fix3] '몇 퍼센트 채웠어': 같은 요건 줄의 학생 학점 ÷ 기준 학점과 그 나머지
    for row in ((tab.get('요건별') or {}).values() if isinstance(tab.get('요건별'), dict) else ()):
        a, b = re.search(r'학생 (\d+(?:\.\d+)?)학점', str(row)), re.search(r'기준 (\d+(?:\.\d+)?)학점', str(row))
        if a and b and Decimal(b[1]): p = Decimal(a[1]) / Decimal(b[1]) * 100; rate |= {p, 100 - p}
    def made(v):
        d = Decimal(v); step = Decimal(1).scaleb(d.as_tuple().exponent)
        try: return d > 0 and (any((a / b).quantize(step, ROUND_HALF_UP) == d for a in top for b in low) or any(p.quantize(step, ROUND_HALF_UP) == d for p in rate))
        except InvalidOperation: return False   # 자릿수가 28을 넘는 수
    out = []
    for p in problems:
        if p.get('kind') == 'NUMBER_NOT_IN_EVIDENCE':
            p = dict(p, values=[v for v in p['values'] if not made(v)])
            if not p['values']:
                continue
        out.append(p)
    return out
