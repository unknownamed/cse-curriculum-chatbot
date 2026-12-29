"""[12-28] 다시 물어 진짜 틀렸다고 확인한 유형(사용자 "ㄱㄱ"). 고르기 요청은 그대로이고, 조건이 분명한 턴만 고른 항목·작성 입력·답 끝을 바로잡는다.
pick: 고르기 해석 뒤 / note: 성적표 없는 대화의 작성 입력 / own: 성적표 대화의 작성 입력 / after: 답이 나온 뒤."""
import json, re

from . import credit_observations as co, general_fix as GX
from .grad_lists import _KIND_TOO as _BOTH_KIND   # '전선까지'·'전필도 같이' — 그 구분도 넣어서 모두라는 말

_flat = lambda t: re.sub(r'\s+', '', str(t or ''))
_NUM = {'하나': 1, '한': 1, '둘': 2, '두': 2, '셋': 3, '세': 3, '넷': 4, '네': 4, '다섯': 5}
_N = r'(\d+|하나|한|둘|두|셋|세|넷|네|다섯)'
_num = lambda x: int(x) if str(x).isdigit() else _NUM[x]
_josa = lambda w, a, b: w + (a if (ord(w[-1]) - 0xAC00) % 28 else b)


def _rows(note, row): return dict(note, **{'계산': [row] + list(note.get('계산') or [])})


# ── 고르기 해석 뒤 ──
def _odd_terms(kg):
    """개설학기 칸에 학기(1·2·하계·동계)가 아닌 글자가 인쇄된 과목들 {글자: [과목]}."""
    out = {}
    for c in kg.courses.values():
        t = _flat(c['attrs'].get('term'))
        if t and re.sub(r'[12,·]|하계|동계', '', t): out.setdefault(t, []).append(c)
    return out


_IN_TYPE = r'\s*(?:을|를|에|도)?\s*(?:이번에|올해|지금|현재|막|새로)?\s*(?:붙었|합격(?:했|해|하)|승인\s*(?:됐|났|받)|됐는데|됐어|되었|신청했|하고\s*있|하는\s*중|중인데|중이|시작했|이수\s*중)'
_COUNTS = re.compile(r'학점|요건|졸업|인정|산입|필수|들어야|채워|이수해야')
_WHERE = re.compile(r'어디(?:로|에)|어느\s*(?:칸|쪽|영역|학점|구분|걸로|거로)|(?:뭐|뭘|무엇|무슨\s*학점|어떤\s*학점)(?:으)?로|어떻게\s*(?:쳐|처리|인정|계산|되)')
_OVER = re.compile(r'더\s*(?:들|이수|수강)|추가로|초과|넘[으는긴겨]|남는|남은|넘치')


def pick(kg, sel, q, said, transcript):
    q = str(q or ''); list_kind(kg, sel, q, transcript); read = str(sel.get('question_resolved') or ''); cy = str(sel.get('cypher') or '')
    if transcript and _BOTH_KIND.search(q) and not re.search(r'만(?![가-힣])', q) and '편성학' in cy and len(re.findall(r"이수구분\s*=\s*'전공(?:필수|선택)'", cy)) == 1:   # '4학년 1학기 과목 중에 안 들은 거 전필도 같이' — 전필만으로 좁힌 조회
        sel['cypher'] = re.sub(r"(\w+)\.이수구분\s*=\s*'전공(?:필수|선택)'", r"\1.구분 = '전공'", cy); sel['question_resolved'] = re.sub(r'전공\s*(?:필수|선택)\s*과목', '전공 과목(전공필수와 전공선택 모두)', read, count=1); sel['nodes'] = [n for n in ('A.MAJOR.REQ', 'A.MAJOR.ELECT') if n in kg.nodes]
        for a in sel.get('물은 것') or []:
            if re.fullmatch(r'전필|전선|전공\s*필수|전공\s*선택', str(a.get('과목 언급') or '')): a['과목 언급'] = None
    if not transcript and sel.get('route') in ('NO_EVIDENCE', 'CLARIFY', 'LOOKUP') and not sel.get('courses'):
        for t in _odd_terms(kg):   # '개설학기에 이룸이라고 써있는 과목' — 자료에 있는데 없다고 함
            if t in _flat(q) or t in _flat(read): sel['개설학기 칸의 글자'] = t; sel['route'] = 'LOOKUP'; sel.update(cypher=None, cypher_meaning=None, list_courses=False, course_list_scope='해당없음')
    if not transcript and sel.get('route') in ('LOOKUP', 'NO_EVIDENCE') and _COUNTS.search(q) and not re.search(r'친구|선배|후배|동기|동생|언니|오빠|누나|(?<![가-힣])형|떨어|포기|취소|그만|철회|안\s*(?:하|할)|하면|한다면', q):   # '복수전공 붙었는데 …' — 단일전공 규칙으로 결론을 냄
        for m in re.finditer(GX.type_words(kg), q):
            if not re.match(_IN_TYPE, q[m.end():]): continue
            node = next((i for i, n in kg.nodes.items() if n['kind'] == '전공유형' and not kg.applies(i) and _flat(m.group())[0] in n['name']), None)
            if node: sel['전공유형을 이미 하는 학생'] = m.group(); sel.update(nodes=[node], courses=[], cypher=None, cypher_meaning=None); break
    if transcript and sel.get('route') == 'CLARIFY' and not any(sel.get(k) for k in ('nodes', 'courses', 'cypher')) and re.search(r'질문(?:이|은|을)?\s*(?:\S+\s+)?(?:없|아니|아님|하지\s*않)|감정', read) and not re.search(r'[?？]|졸업|학점|뭐|무엇|몇|언제|어디|어떻|왜|알려|보여|봐\s*줘|해\s*줘', q):   # '성적표 볼때마다 한숨만 나온다' — 묻지 않은 졸업 판정을 늘어놓음
        sel['route_from'] = 'CLARIFY'; sel.update(route='SERVICE', **{'질문 대상': '규정'}); sel['묻는 것이 없는 말'] = True


# ── 성적표 없는 대화의 작성 입력 ──
def _balance(kg):
    """영역마다 1과목 이상이 필요한 교양 묶음: (이름, {영역 id: 부르는 이름들}, 최소 학점)."""
    for h, n in kg.nodes.items():
        kids = [x for x in kg.targets(h, '구성') if kg.nodes[x]['kind'] == '영역'] if n['kind'] == '영역' else []
        if len(kids) < 2: continue
        own = [kg.nodes[r]['attrs'] for r in kg.targets(h, '요건')]
        if any(a.get('unit') == '과목' and '영역별' in str(a.get('op')) for a in own): return n['name'], kids, next((a['value'] for a in own if a.get('unit') == '학점' and a.get('op') == '이상'), None)
    return None


_AREA = ((r'디지털\s*커뮤니케이션|디지털커뮤|디지털|디커', 0), (r'인문\s*예술|인문', 1), (r'사회\s*(?:와|과)?\s*문화|사회', 2), (r'자연\s*[·,]?\s*과학(?:\s*[·,]?\s*기술)?(?:의?\s*이해)?|과학\s*기술(?:의?\s*이해)?|자연|과학', 3))
_SAY = re.compile('|'.join('(?P<a%d>%s)' % (i, p) for p, i in _AREA))
_HEARD = re.compile(r'들었|들음|들은|이수했|이수함|이수한|수강했|했(?:어|음|는데|고)|들어서|들어놨')
_NOT_HEARD = re.compile(r'(?:안|못|덜)\s*(?:들|이수|했)|미이수|남[았은음]|비었|빼고|제외|말고|아직|들으면|들을|들어야|예정|듣는\s*중|수강\s*중')
_DONE_ASK = re.compile(r'끝|완료|클리어|충족|채운|채웠|다\s*(?:된|됐|찬|참|함|한)|(?:된|됐)\s*(?:거|건)|(?:되|돼|될|차|찼)\S{0,3}\s*[?？]|맞[지죠나아]|괜찮')


def _areas_said(kg, said):
    """학생이 들었다고 말한 균형교양 영역별 (과목 수, 과목마다 학점) — 한 토막이라도 알아듣지 못하면 None."""
    got, credit = {}, None
    for t in said:
        t = str(t); at = [m.end() for m in _HEARD.finditer(t)]; rest = t[at[-1]:] if at else ''; t = t[:at[-1]] if at else t; hits = list(_SAY.finditer(t))   # 들었다고 말한 데까지만('… 들었는데 뭐 더 들어야 돼'의 뒤는 물음)
        if not hits or not at: continue
        if _SAY.search(rest) and _NOT_HEARD.search(rest): return None
        if _NOT_HEARD.search(re.sub(r'(?:안|못)\s*들었(?:나|는지)', '', t)) or re.search(r'친구|선배|후배|편입|면제|F\b|재수강|만약|치면|가정', t) or GX._courses_in(kg, t): return None
        each = re.search(r'(\d)\s*학점\s*(?:씩|짜리)', t + rest); credit = int(each[1]) if each else credit
        for i, m in enumerate(hits):
            k = int(m.lastgroup[1]); tail = t[m.end():hits[i + 1].start() if i + 1 < len(hits) else len(t)]
            n = re.search(r'(?<!\d)' + _N + r'\s*(?:개|과목)|(?<![가-힣])(하나|둘|셋|넷|다섯)(?![가-힣])', tail)
            got[k] = max(got.get(k, 0), _num(n[1] or n[2]) if n else 1)
    return (got, credit) if got else None


def _finished(kg, note, sel, said):
    """'인문예술 2개랑 자연과학 1개' → '하나 더 들으면 12학점이니까 끝?' — 말한 영역을 프로그램이 세어 끝났는지 정한다."""
    b = _balance(kg); q = str(said[-1]); whole = ' '.join(map(str, said[-4:]))
    if not b or not GX._ordinary(kg, sel) or not _DONE_ASK.search(q) or re.search(r'졸업|전공|기초|기교|확대|총\s*학점', q) or not re.search(r'균형|균교|영역', whole): return note
    name, kids, least = b; got = _areas_said(kg, said)
    if not got: return note
    heard, credit = got; names = [kg.nodes[k]['name'] for k in kids]
    more = re.search(r'(?<![가-힣\d])' + _N + r'\s*(?:과목|개|영역)?\s*(?:만\s*)?(?:더\s*)?(?:들으면|이수하면|채우면|하면)|' + _N + r'\s*(?:개|과목)?\s*더', re.sub(r'\d\s*학점\s*짜리\s*', '', q)); add = _num(more[1] or more[2]) if more else 0
    if not more and re.search(r'들으면|이수하면|채우면', q): return note
    if add: heard = {k: v for k, v in heard.items()}
    gone = [n for i, n in enumerate(names) if i not in heard]; sums = re.search(r'(\d+)\s*학점', re.sub(r'\d\s*학점\s*(?:씩|짜리)', '', ' '.join(map(str, said[:-1] if add else said)))); now = credit * sum(heard.values()) if credit else int(sums[1]) if sums else None
    list_ = '%s %d개 영역' % ('·'.join(names[i] for i in sorted(heard)), len(heard))
    if len(gone) > add:
        ans = '아직 끝난 것이 아님 — 말씀하신 과목은 %s뿐이라, %s%s 영역이 비어 있음. 영역마다 1과목 이상이어야 하므로 %s 최소 %d과목을 더 들어야 함' % (list_, '%d과목을 더 들어도 %d개 영역이 남음. 지금 ' % (add, len(gone) - add) if add else '', '·'.join(gone), '이 영역들에서' if len(gone) > 1 else '이 영역에서', len(gone)); done = False
    elif now is None: return note
    else:
        total = now + (credit or 3) * add
        if total < least: return note
        done = True; ans = '%s — 말씀하신 과목이 %s이고 %s합쳐 %d학점으로 %s학점 이상과 4개 영역을 모두 채움' % ('%s 영역에서 %d학점짜리로 들으면 끝남' % ('·'.join(gone), credit or 3) if gone else '끝남', list_, '이것까지 ' if add else '', total, least)
        if add and not gone: return note
    note = {k: v for k, v in note.items() if k != '자료에서 찾지 못한 이름'}
    if isinstance(note.get('프로그램이 확정한 값'), list) and not done: note['프로그램이 확정한 값'] = [r for r in note['프로그램이 확정한 값'] if not (isinstance(r, dict) and r.get('요건') == name)]
    if not note.get('프로그램이 확정한 값'): note.pop('프로그램이 확정한 값', None); note.pop('처리', None)
    sel['균형교양이 끝났는지'] = {'끝남': done, '답': ans}
    note['질문 풀이'] = '%s — 말한 과목으로 %s 끝나는지 묻는다. "계산"의 답을 첫 문장의 결론으로 쓴다' % (q.strip(), _josa(name, '이', '가'))
    return _rows(note, {'계산': '학생이 말한 과목으로 본 %s' % name, '답': ans, '전제': '말씀하신 내용이 맞다면'})


def _overflow(kg, note, sel, said):
    """'균형교양 12학점 채웠는데 하나 더 들으면 어디로 들어가나' — 교양 잔여학점을 두고 졸업 잔여학점이라고 함."""
    q = str(said[-1]); text = q + ' ' + str(note.get('질문 풀이') or ''); goal, free = 'R.GE.REMAIN', 'R.GRAD.REMAIN'
    if goal not in kg.nodes or not _WHERE.search(q) or not _OVER.search(q) or re.search(r'전공|타과|다른\s*과|42|상한|표|적혀|나와|쪽', q) or not GX._ordinary(kg, sel): return note
    kind = next((k for k in ('균형교양', '기초교양', '확대교양') if k in _flat(text).replace('균교', '균형교양').replace('기교', '기초교양')), None)
    if not kind: return note
    fill = next((c['값'] for c in kg.claims.get(goal) or [] if c.get('관계') == '채울 수 있는 구분'), []); v = kg.nodes[goal]['attrs']['value']
    if kind not in fill: return note
    cap = kg.nodes[kg.by_role('credit_cap')]['attrs'].get('value') if kg.by_role('credit_cap') else None
    return _rows(note, {'계산': '%s 기준을 채운 뒤 더 들은 %s 학점이 들어가는 곳' % (kind, kind), '답': '교양 잔여학점 %s학점(교양 34학점 가운데 기초교양·균형교양 기준을 뺀 나머지)에 들어감. 교양 잔여학점은 %s으로 채움' % (v, '·'.join(fill)) + (', 교양 전체는 %s학점까지 인정' % cap if cap else ''), '아닌 것': '졸업 잔여학점은 자유선택 교과목으로 채우는 다른 칸임'})


_MUST = re.compile(r'(?:꼭|반드시|무조건|필수로?|의무)\S{0,3}\s*(?:\S+\s+)?(?:들|이수|해야|인가|야|임|에요|예요)|(?:안|못)\s*(?:들으면|하면|들어도|해도)|(?:들어야|이수해야|해야)\s*(?:돼|되|하|해|함|됨|만)|필수(?:야|임|예요|에요|인가|인지|냐|죠|지)')
_WHAT_TAKE = re.compile(r'(?:뭐|뭘|무엇|무슨|어떤|어느|언제|몇|얼마|어디)')


def _must(kg, note, sel, said):
    """'산학캡스톤디자인1도 안 하면 졸업 못 해?'·'26학번인데 한국사 들어야 돼?'에 확인할 수 없다고 함 — 꼭 이수해야 하는 과목은 전공필수와 기초교양의 필수 묶음으로 다 정해져 있다."""
    from . import grad_compute as C
    q = str(said[-1])
    if not _MUST.search(q) or _WHAT_TAKE.search(q) or not GX._ordinary(kg, sel) or sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE') or re.search(r'친구|편입|전과|재수강|F(?![A-Za-z])|면제|토익|토플|텝스|영어\s*점수|실습|합계|시간|시수|\d\s*학점|※|부전공|복수', q): return note
    codes = [c for c in sel.get('courses') or [] if c in kg.courses]
    if not codes:
        for x in sel.get('mentions') or []:
            w = _flat(x.get('언급')); hit = [c for c, n in kg.courses.items() if len(w) >= 4 and _flat(n['name']) == w]
            if len(hit) == 1: codes += hit
    if not codes or len(codes) > 4: return note
    out = {}
    for c in codes:
        a = kg.courses[c]['attrs']; m = C.must_take(kg, {'학수번호': c, '이수구분': a.get('classification'), '과목명': kg.courses[c]['name']})
        out[kg.courses[c]['name']] = ('이 과목이 아니어도 되지만 묶음 가운데 1과목은 이수해야 함 — ' if '가운데 1과목' in m else '필수가 아님 — ' if m.startswith('꼭 이 과목이어야') else '') + m
    if all(not v.startswith(('필수가 아님', '이 과목이 아니어도')) for v in out.values()): return note   # 필수인 과목은 근거에 이미 있음
    return _rows(note, {'계산': '졸업하려면 꼭 이수해야 하는 과목인지(%s 교육과정)' % kg.curriculum['연도'], '답': out})


def _transfer(kg, note, said):
    """편입생이 교양 면제인데 '다만 34학점을 충족해야'라고 덧붙임 — 학생이 말하지 않은 영어 면제 조건의 줄."""
    whole = ' '.join(map(str, said))
    if '편입' not in whole or re.search(r'영어|토익|토플|텝스|면제', whole): return note
    out = []
    for r in note.get('근거') or []:
        rules = r.get('원문이 정한 것') if isinstance(r, dict) else None
        met = isinstance(rules, list) and any(isinstance(x, dict) and str(x.get('이 학생의 조건')).startswith('해당') and '면제' in str(x.get('이 조건의 내용')) for x in rules)
        if met: r = dict(r, **{'원문이 정한 것': [x for x in rules if not (isinstance(x, dict) and '밝히지 않음' in str(x.get('이 학생의 조건')))]})
        out.append((r, met))
    if not any(m for _r, m in out): return note
    return dict(note, **{'근거': [r for r, _m in out if not (isinstance(r, dict) and '영어 이수면제' in str(r.get('항목')))]})


def _term_only(note, q):
    """'1학기에 열리는 과목'에서 1·2학기 과목을 '1학기 전용이 아니라'며 뺌 — '1학기만'이라고 하지 않았으면 그 학기에 열리는 과목은 모두 답이다."""
    got = note.get('그래프 조회'); key = '칸에 그 값 하나만 인쇄된 행만 볼 때'
    if not isinstance(got, dict) or key not in got or not re.search(r'[12]\s*학기\s*(?:에|때)?\S{0,2}\s*(?:\S+\s+)?(?:열|개설|들을\s*수|편성|하는)', q) or re.search(r'학기\s*에?\s*만|전용|한\s*학기|둘\s*다|[12]\s*학기\S{0,2}\s*[12]\s*학기', q): return note
    keep = [o for o in got[key] if not re.fullmatch(r'학기 칸에 [12]학기만 인쇄된 행', str(o.get('조건')))]
    if len(keep) == len(got[key]): return note
    return dict(note, **{'그래프 조회': {k: (keep if k == key else v) for k, v in got.items() if k != key or keep}})


def _nth_area(kg, note, sel, q):
    """권장 교과목 표의 '균형교양(4영역)'을 네 영역 전부로 답함 — 그 표의 숫자는 1쪽 표의 영역 번호다(그 과목들이 속한 영역으로 확인)."""
    m = re.search(r'균형\s*교양\S{0,2}\s*\(?\s*([1-4])\s*영역', q); b = _balance(kg)
    if not m or not b or not re.search(r'표|권장|적혀|써\s*있|쓰여', q) or 'CS.RECOMMENDED' not in kg.nodes: return note
    kid = b[1][int(m[1]) - 1]; inside = [kg.nodes[c]['name'] for c in kg.targets('CS.RECOMMENDED', '포함') if c in kg.nodes and kid in kg.targets(c, '속함')]
    if not inside: return note
    row = _rows(note, {'계산': "권장 교과목 표의 '균형교양(%s영역)'이 가리키는 영역" % m[1], '답': '균형교양의 %s번째 영역인 %s(영역이 %s개라는 뜻이 아님)' % (m[1], kg.nodes[kid]['name'], m[1]), '그렇게 적힌 과목': inside})
    if re.search(r'영역(?:인|에\s*(?:드는|속한|있는))?\s*(?:건|거|것|과목)', q): return row   # 과목을 물음
    return dict(row, **{'질문 풀이': "권장 교과목 표에 '균형교양(%s영역)'이라고 적힌 것이 균형교양의 어느 영역을 가리키는지 묻는다" % m[1]})


def _old_area(kg, note, sel, said):
    """2021~2024 교육과정 학생에게 영역별 이수도 그대로인지 — 그 구간의 경과조치에는 학점만 있고 영역 요건은 없다."""
    y = (co.basis(kg, sel) or {}).get('year') or (sel.get('slots') or {}).get('admission_year'); q = str(said[-1])
    free = next((c for c in kg.claims.get('RU.T2002_2020') or [] if c.get('관계') == '이수 의무' and c.get('값') is False and '균형교양' in str(c.get('세부'))), None)
    if free and isinstance(y, int) and 2002 <= y <= 2020 and re.search(r'영역|기초\s*교양|균형\s*교양|균교|기교', q) and _MUST.search(q) and not _WHAT_TAKE.search(q):   # '19학번인데 균형교양 영역별로 들어야 돼?'에 근거가 없다고 시작함
        return dict(_rows(note, {'계산': '%d학번이 기초교양·균형교양을 이수해야 하는지' % y, '답': '이수 의무가 면제됨(19쪽 2002~2020 경과조치: 기초교양 및 균형교양 이수 의무 면제). 영역별로 1과목씩 들어야 할 의무도 없음'}), **{'질문 풀이': '%s — "계산"의 답을 첫 문장의 결론으로 쓴다' % q.strip()})
    if not isinstance(y, int) or not 2021 <= y <= 2025 or not re.search(r'영역|기초\s*교양|균형\s*교양|균교|기교', q) or not (_MUST.search(q) or re.search(r'그대로|적용|똑같', q)) or re.search(r'26\s*(?:년|학년도)?\s*(?:교육\s*과정|기준)(?:으로|이면|에선)', q): return note
    if y <= 2024 and any('영역' in str(c.get('세부')) for c in kg.claims.get('RU.T2021_2024') or [] if c.get('해결') == '정함'): return note
    return _rows(note, {'계산': '%d학번에게 균형교양·기초교양의 영역별 이수 요건이 적용되는지' % y, '답': '이 자료로는 확인되지 않음 — 1쪽의 영역별 이수 요건은 %s 교육과정의 것이고, 19쪽 경과조치에는 %s' % (kg.curriculum['연도'], '이 학번 구간(2021~2024)의 교양·전공 학점만 있고 영역별 이수에 대한 내용이 없음' if y <= 2024 else '이 학번에 대한 내용이 없음')})


_SUM = re.compile(r'합치면|합쳐서?|합하면|더하면|다\s*해서|둘이\s*(?:합|몇)|총\s*몇\s*학점|합이|합은')


def _sum(kg, note, sel, q):
    """'고급자료구조랑 컴퓨터구조 합치면 몇 학점?'에 전공필수 전체 21학점을 답함 — 이름으로 말한 과목의 학점 합."""
    m = _SUM.search(q)
    if not m or not re.search(r'학점', q[m.start():]) or re.search(r'남|부족|모자|졸업|들으면|전공은|교양은', q[m.start():]): return note
    named = [x.get('언급') for x in sel.get('mentions') or [] if x.get('찾은 곳') == '사용자 글']; cs = [kg.courses[c] for c in sel.get('courses') or [] if c in kg.courses]
    if not 2 <= len(cs) <= 8 or len(named) != len(cs) or any(not isinstance(c['attrs'].get('credits'), (int, float)) for c in cs): return note
    total = sum(c['attrs']['credits'] for c in cs); sel['이름으로 말한 과목의 합'] = total
    return dict(_rows(note, {'계산': '질문이 말한 %d과목의 학점 합' % len(cs), '답': '%s = %s학점' % (' + '.join('%s %s' % (c['name'], c['attrs']['credits']) for c in cs), total)}), **{'질문 풀이': '%s — 합은 말한 %d과목(%s)만의 학점 합을 묻는 것이다' % (q.strip(), len(cs), ', '.join(c['name'] for c in cs))})


def _printed(kg, note, sel):
    t = sel.get('개설학기 칸의 글자')
    if not t: return note
    cs = sorted(_odd_terms(kg).get(t) or [], key=lambda c: (c['attrs'].get('page') or 0, c['name']))
    out = {k: v for k, v in note.items() if k not in ('자료에서 찾지 못한 이름', '처리')}
    return _rows(out, {'계산': "개설학기 칸에 '%s'이라고 적힌 과목" % t, '답': '%d과목: %s' % (len(cs), ', '.join('%s(%s)' % (c['name'], c['attrs'].get('code')) for c in cs)), '원문이 정하지 않은 것': "'%s'이 어느 때를 뜻하는지 — 원문에 풀이가 없어 실제로 언제 열리는지는 이 자료로 확인되지 않음" % t})


def _most_term(kg, note, sel, said):
    """'(전필 총 몇과목이야) 젤 많은 학기는?'을 '학점이 배정된 학기'로 풀면 편성표로 세는 길(by_term)에 들어가지 못함 — 학점이라고 말하지 않았으면 과목 수로 읽는다."""
    q, read = str(said[-1]), str(note.get('질문 풀이') or ''); have = next((r for r in note.get('계산') or [] if isinstance(r, dict) and '학기마다' in r and '가장 많은 학기' in r), None)
    kind = re.search(r'편성된 (전공필수|전공선택) 과목 수', str((have or {}).get('계산')))
    if kind and kind[1] not in read and '전공' not in q and '학점' not in q and GX._MOST.search(q + ' ' + read): return dict(note, **{'질문 풀이': '%s — 앞 질문에 이어 %s 과목이 가장 많이 편성된 학기를 묻는다' % (q.strip(), kind[1])})   # 센 것은 전공필수인데 풀이가 '전공 과목'이라 전공 전체로 답함
    before = str(said[-2]) if len(said) > 1 else ''; kinds = [] if GX._WHOLE_BEFORE(before) else [k for k, w in GX._KINDS[:2] if re.search(w, before)]
    if not have and len(kinds) == 1 and '학기' in q and GX._MOST.search(q) and len(_flat(q)) <= 14 and not re.search(r'학점|전공|교양|과목|수업|강의|[12]\s*학기|학년', q):   # '(전필 다 알려줘) 제일 몰려있는 학기는?' — 이어 받은 말이 없는 질문은 앞 질문의 이수구분을 묻는 것
        index = [i for i, n in kg.nodes.items() if any(re.fullmatch(r'[1-4]학년 [12]학기', str(x.get('label') or '')) for x in n.get('member_rows') or [])]; ask = '%s 과목이 가장 %s 학기' % (kinds[0], '적은' if re.search(r'적|덜', q) else '많은')
        new = GX.by_term(kg, {'질문': ask + '는 언제', '질문 풀이': ask}, dict(sel, route='LOOKUP', nodes=index[:1], courses=[], cypher='', cypher_blocked=None), '')
        if new.get('계산'): return dict({k: v for k, v in note.items() if k not in ('그래프 조회', '자료에서 찾지 못한 이름')}, **{'질문 풀이': '%s — 앞 질문에 이어 %s 과목이 가장 %s 학기를 묻는다' % (q.strip(), kinds[0], '적은' if '적은' in ask else '많이 편성된'), '계산': new['계산']})
    if '학점' in q or '학기' not in q or not GX._MOST.search(q) or '학점' not in read or len(_flat(q)) > 14 or any('학기마다' in r for r in note.get('계산') or [] if isinstance(r, dict)): return note
    new = GX.by_term(kg, dict(note, **{'질문 풀이': re.sub(r'(?:많은|적은)\s*학점이\s*(?:배정|배치|편성)된', lambda m: m[0].replace('학점이', '과목이'), read)}), sel, said[-2] if len(said) > 1 else '')
    return {k: v for k, v in new.items() if k != '그래프 조회'} if new.get('계산') != note.get('계산') else note


def note(kg, user, sel, said):
    q = str(said[-1])
    user = _printed(kg, user, sel); user = _most_term(kg, user, sel, said); user = _term_only(user, q); user = _transfer(kg, user, said)
    user = _must(kg, user, sel, said); user = _old_area(kg, user, sel, said); user = _nth_area(kg, user, sel, q); user = _overflow(kg, user, sel, said); user = _sum(kg, user, sel, q)
    return _finished(kg, user, sel, said)


# ── 성적표 대화의 작성 입력 ──
_IF_ALL = re.compile(r'(?:이번|요번)\s*학기[^?.]{0,14}?(?:다|모두|전부|싹)\s*(?:따|통과|패스|이수|들|끝)\S{0,3}면|(?:듣는|듣고\s*있는|수강\s*중인)\s*(?:거|것|과목)\S{0,2}\s*(?:다|모두|전부|싹)\s*(?:따|통과|패스|이수|들|끝)\S{0,3}면')
_THEN = '성적이 아직 없는 과목을 모두 통과했을 때'
_THEN_KEY = '이번 학기에 듣는 과목을 모두 통과했을 때'


def _still_if(user, said):
    """'이번학기 듣는거 다 따면 졸업돼?' → '뭐가 부족한데'에 지금 값으로 답함 — 앞 질문의 전제를 이어 받는다."""
    q = str(said[-1]); whole = (user.get('물은 항목') or {}).get('졸업 전체') if isinstance(user.get('물은 항목'), dict) else None
    if len(said) < 2 or not _IF_ALL.search(str(said[-2])) or not isinstance(whole, dict) or len(_flat(q)) > 16 or re.search(r'지금|현재|여태|다음|학기|\d', q) or not re.search(r'부족|모자|남|안\s*되|왜|뭐|뭘', q): return user
    lack, left = whole.get('모자란 요건'), {}
    if not isinstance(lack, dict): return user
    for k, v in lack.items():
        m = re.search(r'통과(?:하면|해도)\s*([^)]+)\)', str(v))
        if not m: return user
        if '채워' in m[1]: continue
        left[k] = re.sub(r'\(.*$', '', str(v)).strip() if '그대로' in m[1] else m[1].strip()
    row = {'%s에도 모자란 요건 — 이번에 물은 값' % _THEN_KEY: left or '없음'}
    out = {k: v for k, v in user.items()}; out['물은 항목'] = {'졸업 전체': row, **{k: v for k, v in user['물은 항목'].items() if k not in ('졸업 전체', '요건')}}
    out['질문 풀이'] = '%s — 앞 질문 "%s"에 이어, 이번 학기에 듣는 과목을 모두 통과해도 모자란 것이 무엇인지 묻는다. "이번 학기 과목을 모두 통과해도"라고 밝히고 그 값만 답한다' % (q.strip(), str(said[-2]).strip())
    return out


def _few_of(kg, user, sel, said):
    """'(4-2 전선 가운데 안 들은 것) 그중에 두개 들으면 전공은 다 차?' — 늘어놓은 과목을 다 듣는 것으로 셈하고, 지금 듣는 과목을 넣은 결과를 말하지 않음."""
    q = str(said[-1]); m = re.search(r'(?:그\s*중|이\s*중|거기|저\s*중)\S{0,2}\s*(?:아무거나\s*)?' + _N + r'\s*(?:개|과목)?\S{0,1}\s*(?:만\s*)?(?:더\s*)?(?:들으면|이수하면|하면|채우면)', q); rows = (user.get('물은 항목') or {}).get('요건') if isinstance(user.get('물은 항목'), dict) else None
    if not m or not isinstance(rows, dict): return user
    n = _num(m[1]); cr = {kg.courses[c]['attrs'].get('credits') for c in sel.get('courses') or [] if c in kg.courses}; kinds = {kg.courses[c]['attrs'].get('classification') for c in sel.get('courses') or [] if c in kg.courses}
    usual = [kg.courses[c]['attrs'].get('credits') for c in sel.get('courses') or [] if c in kg.courses and '.' not in str(kg.courses[c]['attrs'].get('year'))]
    if not usual:   # '(안 들은 전선 목록) 거기서 세개 더 들으면 전선은 채워져?' — 과목은 적지 않고 이수구분만 고름
        kind = '전공선택' if re.search(r'전선|전공\s*선택', q + str(user.get('질문 풀이') or '')) else None
        usual = [c['attrs'].get('credits') for c in kg.courses.values() if kind and c['attrs'].get('classification') == kind and '.' not in str(c['attrs'].get('year')) and c['attrs'].get('credits')]; kinds = {kind}
    if not usual or len(set(usual)) != 1 or not usual[0] or len(kinds) != 1: return user
    plus = n * usual[0]; tail = q[m.end():]; kind = next(iter(kinds)); name = '전공 학점' if re.search(r'전공(?!\s*선택)', tail) and str(kind).startswith('전공') else '%s 학점' % kind if re.search(r'전선|전공\s*선택', tail) else None; row = rows.get(name) if name else None
    if not isinstance(row, dict): return user
    std, now = (re.search(p, str(row.get('지금'))) for p in (r'기준 (\d+)학점', r'학생 (\d+)학점')); then = re.search(r'학생 (\d+)학점', str(row.get(_THEN) or ''))
    if not std or not now: return user
    say = lambda have: '%d + %d = %d학점, 기준 %s학점을 %s' % (have, plus, have + plus, std[1], '채움' if have + plus >= int(std[1]) else '채우지 못함(%d학점 모자람)' % (int(std[1]) - have - plus))
    cell = {'지금 듣는 과목까지 모두 통과하고 %d과목(%d학점)을 더 이수하면' % (n, plus): say(int(then[1]))} if then and then[1] != now[1] else {}
    cell['지금 듣는 과목을 빼고(성적이 나온 과목만) %d과목(%d학점)을 더 이수하면' % (n, plus) if cell else '성적이 나온 과목만 세고 %d과목(%d학점)을 더 이수하면' % (n, plus)] = say(int(now[1])); must = (row.get('이 요건 안에서 아직 채워지지 않은 것') or {}).get('전공필수 과목') if name == '전공 학점' else None
    gone = re.search(r'빠진 과목 ([^|]+)', str(must or ''))
    if gone: cell['학점과 별도로 남는 것'] = '전공필수 %s' % gone[1].strip()
    sel['몇 과목 더 들었을 때'] = cell
    return dict(user, **{'물은 항목': {'%d과목을 더 들었을 때의 %s — 이번에 물은 값' % (n, name): cell}, '질문 풀이': '%s — 앞에 나온 과목 가운데 %d과목(과목마다 %s학점)을 더 들으면 %s이 다 차는지 묻는다. 물은 항목의 두 값을 전제와 함께 모두 답한다' % (q.strip(), n, usual[0], name)})


def _group(user):
    """물은 항목 가운데 전공필수·전공선택으로 나눈 과목 목록."""
    for k, v in (user.get('물은 항목') or {}).items() if isinstance(user.get('물은 항목'), dict) else ():
        if isinstance(v, dict):
            must, opt = (next((x for a, x in v.items() if a.startswith(w)), None) for w in ('전공필수', '전공선택'))
            if isinstance(must, list) and isinstance(opt, list) and must and opt: return k, must, opt
    return None


def own(kg, user, sel, said):
    q = str(said[-1])
    if sel.get('묻는 것이 없는 말'): return dict(user, **{'질문 풀이': '%s — 묻는 것은 없는 말이다. "많이 속상하시겠어요"처럼 학생에게 직접 건네는 말로 먼저 받아 주고, 성적표에서 궁금한 것이 있으면 물어보라고 한다. 챗봇이 할 수 있는 일을 늘어놓지 않고, 학생이 무엇을 표현했는지 설명하지 않는다' % q.strip(), '처리': '학생의 말을 받아 주는 짧은 말로 답한다.'})
    user = _few_of(kg, _still_if(user, said), sel, said)
    if _BOTH_KIND.search(q) and _group(user) and not re.search(r'만(?![가-힣])', q): user = dict(user, **{'질문 풀이': '%s — 전공필수와 전공선택을 모두 알려 달라는 말이다' % q.strip()}); sel['전필과 전선을 모두 물음'] = True
    return _term_only(_sum(kg, _most_term(kg, user, sel, said), sel, q), q)


# ── 답이 나온 뒤 ──
_COUNTED = re.compile(r'이수(?:된|한|하신)?\s*(?:것으로|걸로|처리|완료)|이수\s*(?:완료|처리)|이수(?:했|하셨|되었|됐)|인정(?:되|됩)')


_REST_SAID = re.compile(r'졸업\s*잔여|자유\s*선택|(?<!교양 )잔여학점|(?:요건|기준)\S{0,2}\s*(?:모두|다|전부)\s*(?:채|충족)|(?:최소|적어도)\s*\d+\s*학점|졸업(?:까지|하려면|하시려면)[^.\n]{0,24}\d\s*학점')
OFFICE = '기준보다 더 이수한 교양·전공 학점은 졸업 잔여학점(자유선택 자리)을 채운 것으로 계산했습니다. 교육과정 자료에 직접 적혀 있지 않은 계산이니 학과에 확인하세요.'


def list_kind(kg, sel, q, transcript):
    """[12-28] '전선 목록 보여줘' — 학점 요건(전공선택 57학점)으로 이어져 과목이 하나도 따라오지 않아 자료에 목록이 없다고 답함. 목록을 물었고 질문이 말한 이수구분이 하나면 과목이 달린 그 이수구분의 영역으로 돌린다."""
    if transcript or sel.get('route') != 'LOOKUP' or not sel.get('list_courses') or sel.get('cypher') or sel.get('courses') or '학점' in q: return
    names = [n for n, _i in GX.said_requirements(kg, q)]; nodes = [i for i in sel.get('nodes') or [] if i in kg.nodes]; kinds = {c['attrs'].get('classification') for c in kg.courses.values()}
    if len(names) != 1 or names[0] not in kinds or not nodes or any(kg.nodes[i]['kind'] != '요건' for i in nodes): return
    areas = [i for i, n in kg.nodes.items() if n['kind'] == '영역' and n['name'].endswith(names[0])]
    if areas: sel['nodes'] = areas


_ASK_REST = re.compile(r'(?:자유\s*선택|자선|(?<!교양 )(?<!교양)잔여\s*(?:학점)?)(?!\s*\d)[^\d?.!]{0,24}(?:몇|얼마|얼만|더|부족|모자|남[았은는아]|필요|채[워우]|들어야|안\s*들)|(?:몇|얼마|얼만)[^?.!]{0,12}(?:자유\s*선택|자선)')


def said_rest(kg, user, sel):
    """[12-28] 성적표 없이 말한 학점: '교양 40 전공 84 들었어요 자유선택 몇 학점 더?'에 18이라고 함 — 기준을 넘긴 교양(인정 상한까지)·전공은 졸업 잔여학점을 채운 것으로 세고, 잔여학점 비교 행도 같은 값으로 맞춘다."""
    from . import general_fix as GX, credit_observations as CO
    from .student_conditions import need_of
    heard = (sel or {}).get('said_credits') or {}; rows = [r for r in user.get('프로그램이 확정한 값') or [] if isinstance(r, dict) and r.get('학생이 말한 학점')]
    if CO.basis(kg, sel)['kind'] != 'current' or any('2026' not in str(r.get('기준 교육과정')) for r in rows): return user
    had = {a: float(v) for a, v in heard.get('들음') or [] if a and v is not None}
    for r in rows:
        k = '자유선택' if r.get('요건') == '졸업 잔여학점' else r.get('요건')
        if k in ('교양', '전공', '자유선택'): had.setdefault(k, float(r['학생이 말한 학점']))
    for r in user.get('프로그램이 확정한 값') or []:      # '전필 21 전선 69' — 둘을 더한 전공 학점은 합 행에 있음
        if isinstance(r, dict) and r.get('요건') == '전공' and re.fullmatch(r'[\d.]+', str(r.get('학생이 말한 학점의 합') or '')): had.setdefault('전공', float(r['학생이 말한 학점의 합']))
    need = {k: float(v) for k, v in need_of(kg).items() if v is not None}; cap = kg.nodes[kg.by_role('credit_cap')]['attrs'].get('value') if kg.by_role('credit_cap') else None
    if not {'교양', '전공', '자유선택'} <= set(need) or not cap or heard.get('목표') or heard.get('다 채움'): return user
    big = had.get('전공')
    if big is None and had.get('전공필수', 0) >= need.get('전공필수', 1e9) and had.get('전공선택', 0) >= need.get('전공선택', 1e9): big = had['전공필수'] + had['전공선택']
    n = lambda v: '%g' % v; ge = max(0, min(had.get('교양', 0), cap) - need['교양']); ma = max(0, (big or 0) - need['전공']); over = ge + ma
    if not over or had.get('자유선택', 0) >= need['자유선택']: return user      # 자유선택만으로 채웠으면 넘긴 학점을 셀 일이 없음
    got = had.get('자유선택', 0); left = max(0, need['자유선택'] - got - over); out = dict(user); q = str(user.get('질문') or '')
    how = ' + '.join(x for x in ('자유선택 %s' % n(got) if got else '', '기준을 넘긴 교양 %s' % n(ge) if ge else '', '기준을 넘긴 전공 %s' % n(ma) if ma else '') if x)
    mark = [r for r in rows if r.get('요건') == '졸업 잔여학점']; cells = list(user.get('계산') or [])
    if mark: out['프로그램이 확정한 값'] = [dict({k: v for k, v in r.items() if k != '기준보다 많은 학점'}, **{'졸업 잔여학점으로 세는 학점': '%s(%s)' % (n(got + over), how), '결과': '부족' if left else '충족', '부족 학점': n(left)}) if r is mark[0] else r for r in user['프로그램이 확정한 값']]
    plans = [(a, float(v)) for k in ('듣는', '들을') for a, v in heard.get(k) or []]; ask = _ASK_REST.search(q) and not any('졸업까지 남은 학점' in str(c.get('계산')) or '자유선택에서 남은' in str(c.get('계산')) for c in cells if isinstance(c, dict)) and all(a == '자유선택' for a, _v in plans)
    if ask:
        more = sum(v for _a, v in plans); miss = [k for k in ('교양', '전공') if k not in had and not (k == '전공' and big)]
        text = ('%s학점(기준 %s − %s)' % (n(left), n(need['자유선택']), n(got + over)) if left else '0학점 — 이미 채움(기준 %s학점, 센 학점 %s)' % (n(need['자유선택']), n(got + over))) + '. 센 학점은 ' + how
        if more: text += '. 지금 듣거나 앞으로 들을 자유선택 %s학점까지 이수하면 %s학점' % (n(more), n(max(0, left - more)))
        if miss: text += '. %s 학점은 말하지 않아 넣지 않은 값' % '·'.join(miss)
        cells = [{'계산': '자유선택으로 더 들어야 하는 학점(졸업 잔여학점)', '답': text + '. ' + GX.USUAL}] + cells
        out['질문 풀이'] = '학생이 말한 학점으로 졸업 잔여학점을 채우려면 자유선택을 몇 학점 더 들어야 하는지 묻는다. 답은 계산의 첫 칸에 있다'
    elif mark and GX.USUAL not in json.dumps(cells, ensure_ascii=False): cells = [{'계산': '졸업 잔여학점으로 센 학점', '답': '%s학점(%s), 기준 %s학점 — %s. %s' % (n(got + over), how, n(need['자유선택']), '%s학점 부족' % n(left) if left else '채움', GX.USUAL)}] + cells
    out['계산'] = cells
    return out if ask or mark else user


_MUST_REST = re.compile(r'(?:자유\s*선택|(?<![가-힣])자선)[^\d?.!]{0,14}(?:꼭|반드시|필수|안\s*(?:들|듣|채)|없이|않아도|무조건|줄어|줄일|덜\s*들)|(?:꼭|반드시|무조건)[^\d?.!]{0,10}(?:자유\s*선택|(?<![가-힣])자선)')


def rest_rule(kg, user, sel):
    """[12-28] '자유선택 꼭 들어야 해?'·'자유선택 안 들어도 돼?'에 필수인지 아닌지를 흐리게 답함 — 말한 학점이 없는 규정 물음에는 채우는 방법을 값으로 준다."""
    from . import general_fix as GX, credit_observations as CO
    from .student_conditions import need_of
    q = str(user.get('질문') or '')
    if not _MUST_REST.search(q) or ((sel or {}).get('said_credits') or {}).get('들음') or CO.basis(kg, sel)['kind'] != 'current' or any(isinstance(r, dict) and r.get('학생이 말한 학점') for r in user.get('프로그램이 확정한 값') or []): return user
    need = {k: '%g' % float(v) for k, v in need_of(kg).items() if v is not None}
    if not {'교양', '전공', '자유선택'} <= set(need): return user
    cap = kg.nodes[kg.by_role('credit_cap')]['attrs'].get('value') if kg.by_role('credit_cap') else None
    if not cap: return user
    g, m, f, cap = float(need['교양']), float(need['전공']), float(need['자유선택']), float(cap); n = lambda v: '%g' % v
    if any(float(x) not in (g, m, f, cap, g + m + f) for x in re.findall(r'\d+(?:\.\d+)?', q)): return user      # 학생이 말한 학점이 있으면 그 셈은 said_rest가 함
    cell = {'계산': '자유선택을 꼭 들어야 하는지', '답': '꼭 들어야 하는 것은 아님. 졸업 잔여학점 %s학점을 채워야 하고, 교양·전공을 기준보다 더 들은 만큼 자유선택이 줄어듦. %s' % (n(f), GX.USUAL),
            '교양을 더 들으면': '교양 %s학점보다 더 들은 만큼 줄어듦. 교양은 %s학점까지만 인정되므로 최대 %s학점 줄어듦(예: 교양 %s·전공 %s이면 자유선택 %s학점)' % (n(g), n(cap), n(cap - g), n(cap), n(m), n(f - cap + g)),
            '전공을 더 들으면': '전공 %s학점보다 더 들은 만큼 줄어듦(예: 교양 %s·전공 %s이면 자유선택 0학점으로 %s학점)' % (n(m), n(g), n(m + f), n(g + m + f))}
    return dict(user, **{'계산': [cell] + list(user.get('계산') or [])})


def list_size(kg, user, sel):
    """[12-28] 전공선택 34과목을 모두 적고도 '총 35개'라고 함 — 목록 하나를 물은 답에 프로그램이 센 수를 준다."""
    if not (sel or {}).get('list_courses') or sel.get('cypher') or sel.get('courses'): return user
    from . import general_fix as GX
    names = [n for n, _i in GX.said_requirements(kg, str(user.get('질문') or ''))]
    if len(names) != 1: return user
    got = [(e, k, v) for e in user.get('근거') or [] if isinstance(e, dict) for k, v in (e.get('과목') or {}).items() if k == '이 영역의 과목' and isinstance(v, list) and len(v) > 12] if all(isinstance(e, dict) and isinstance(e.get('과목') or {}, dict) for e in user.get('근거') or []) else []
    if len(got) != 1 or {c.get('이수구분') for c in got[0][2] if isinstance(c, dict)} != {names[0]}: return user
    return dict(user, **{'계산': [{'계산': '%s 과목 수' % got[0][2][0]['이수구분'], '답': '%d과목(목록에 있는 과목을 프로그램이 셈)' % len(got[0][2])}] + list(user.get('계산') or [])})


_NOT_FOR_REST = re.compile(r'졸업 잔여학점(?:에 중복 산입 불가|은 자유선택 교과목으로 충족)$'); _ONLY_FREE = re.compile(r'^(?:채울 수 있는 구분 — 자유선택|중복 계산: 교양·전공 과목의 졸업 잔여학점)')


def rest_facts(user):
    """[12-28] 넘긴 학점을 세는 셈과 함께 주면 '자유선택으로만 채울 수 있다'·'중복 산입 불가'만 옮겨 적어 셈을 뒤집는다 — 학점만 말한 대화의 그 셈에서는 두 줄을 뺀다(같은 학점을 두 번 세지 않는 것은 셈이 이미 지킴)."""
    from . import general_fix as GX
    if GX.USUAL not in json.dumps(user.get('계산') or [], ensure_ascii=False) or re.search(r'중복|두\s*번|겹', str(user.get('질문'))): return user
    keep = lambda e: not (isinstance(e, dict) and _NOT_FOR_REST.search(str(e.get('항목') or '')))
    trim = lambda e: {k: [x for x in v if not (isinstance(x, str) and _ONLY_FREE.match(x))] if isinstance(v, list) else v for k, v in e.items()} if isinstance(e, dict) else e
    out = dict(user, **{'근거': [trim(e) for e in user.get('근거') or [] if keep(e)]})
    if user.get('관계'): out['관계'] = [r for r in user['관계'] if not any(_NOT_FOR_REST.search(str(x)) for x in (r if isinstance(r, list) else [r]))]
    return out


def open_rest(user, kg=None, sel=None):
    """[12-28] 넘긴 학점으로 잔여학점을 채운 셈을 준 턴에서, 같은 것을 '원문이 정하지 않음'이라고 적은 근거 줄이 셈과 어긋나 보이지 않게 — 자료에 직접 없다는 사실은 남긴다."""
    if kg is not None: user = rest_facts(list_size(kg, rest_rule(kg, said_rest(kg, user, sel), sel), sel))   # 성적표 없는 대화
    from . import general_fix as GX, grad_judge as GJ
    text = json.dumps(user, ensure_ascii=False, default=str)
    if GX.USUAL not in text and GJ.REST_NOTE not in text: return user
    def turn(v):
        if isinstance(v, dict): return {k: turn(x) for k, x in v.items()}
        if isinstance(v, list): return [turn(x) for x in v]
        return re.sub(r'^(잔여학점 인정: .*?) — 원문이 정하지 않음(?:\s*\[근거:[^\]]*\])?', r'\1 — 보통 졸업 잔여학점으로 셈함(자료에 직접 적혀 있지 않아 학과에 확인 필요)', v) if isinstance(v, str) else v
    return turn(user)


def _ask_office(answer, user, sel):
    """[12-28] 넘긴 학점으로 잔여학점을 채운 값이 들어간 답에만 학과에 확인하라는 말을 붙인다."""
    from . import general_fix as GX
    if not (sel.get('넘긴 학점으로 셈') or GX.USUAL in json.dumps(user, ensure_ascii=False, default=str)) or re.search(r'(?:학과|학사\s*담당자)\S{0,4}\s*(?:\S+\s*)?(?:확인|문의)', answer) or not _REST_SAID.search(answer): return answer
    return answer.rstrip() + '\n\n' + OFFICE


def after(answer, kg, user, sel, q):
    if not answer: return answer
    b = sel.get('균형교양이 끝났는지')
    if b and not b['끝남'] and re.match(r'\s*(?:네|예|맞)[,.\s]', answer): answer = '아니요, 말씀하신 내용대로라면 ' + b['답'].replace(' — ', '니다. ', 1).replace('아직 끝난 것이 아님니다', '아직 끝난 것이 아닙니다').replace('비어 있음.', '비어 있습니다.').replace('남음.', '남습니다.').replace('들어야 함', '들어야 합니다.')
    if sel.get('전필과 전선을 모두 물음') and _group(user):
        _k, must, opt = _group(user); bare = lambda x: re.sub(r'\(.*$', '', str(x)).strip()
        for label, xs in (('전공필수', must), ('전공선택', opt)):
            if not any(bare(x) in answer for x in xs): answer = answer.rstrip() + '\n\n%s 가운데 아직 이수하지 않은 과목은 %s입니다.' % (label, ', '.join(map(str, xs)))
    now = (user.get('물은 항목') or {}).get('과목') if isinstance(user.get('물은 항목'), dict) else None
    for name, v in (now or {}).items() if isinstance(now, dict) else ():   # 지금 듣는 과목을 이수된 것으로 단정함
        if not str(v).startswith('수강 중'): continue
        for s in re.findall(r'[^.\n]+\.?', answer):
            for part in re.split(r'(?<=며),?\s*|(?<=고),\s*|(?<=지만),?\s*', s):
                pass
            m = re.search(re.escape(name) + r'[^.\n]{0,80}?(?:이수된\s*것으로|이수한\s*것으로|이수\s*완료로|이수\s*처리)\s*\S{0,6}(?:인정|표시|나|잡|처리|되)\S*?(?=며|고|습니다|니다|[,.])', s)
            if m and not re.search(r'않|못|아직|수강\s*중|통과하|되면|아니', m.group()):
                rest = s[m.end():]; end = re.match(r'(?:며|고),?\s*|(?:습)?니다\.?\s*', rest); tail = rest[end.end():] if end else rest
                fixed = '%s 지금 수강 중이고 성적이 아직 없어 이수된 것으로 나오지 않습니다. 통과하면 이수한 것이 됩니다.' % _josa(name, '은', '는'); answer = answer.replace(s, s[:m.start()] + fixed + (' ' + tail.lstrip() if tail.strip(' .') else ''), 1); break
    total = sel.get('이름으로 말한 과목의 합')
    if total and not re.search(r'(?<!\d)%s\s*학점' % total, answer): answer = answer.rstrip() + '\n\n질문에서 말씀하신 과목의 학점을 합치면 %s학점입니다.' % total
    from . import reach_fix, stu_fix
    return reach_fix.note(stu_fix.note(_ask_office(reach_fix.no_field_name(reach_fix.no_paren_credit(answer, user)), user, sel), sel, user), sel)
