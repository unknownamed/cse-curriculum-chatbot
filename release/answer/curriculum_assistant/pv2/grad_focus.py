"""[12-23 — 사용자 "고쳐서 재기", 설계 fix_20261223/설계_기준_실행전.md 2절 ①②④] 이수 내역이 있는 대화만. 모델 없음, 새 낱말 목록 없음.
  remember / seen_note  앞 질문을 어떻게 이해했는지(질문 풀이·질문 대상·고른 항목 이름)를 대화마다 기억해 다음 고르기에 함께 준다.
  focus                 고르기가 이은 항목·과목의 값과, 가정한 과목·학점으로 다시 판정한 값(엔진 값 그대로) — 작성 입력에서 표 앞에 둔다.
  seed                  성적표의 학번(컴퓨터공학과, 자료 연도와 다를 때)을 본인 학번으로."""
import re
from collections import OrderedDict

from . import grad_judge as G
from . import grad_compute as C
from . import grad_record as GR

KEY = '물은 항목'
NOTE = (' "물은 항목"에는 질문이 가리키는 과목·요건의 값을 따로 뽑아 두었다. 질문이 그것을 물으면 이 값으로 답하고, 다른 것을 물으면 "이수 내역"에서 찾는다.')
SEEN_ON = False
SEEN_TURNS, SEEN_NAMES, MAX_LIST = 5, 4, 12
_SEEN, _TARGETS, _REMEMBER = OrderedDict(), OrderedDict(), 2000
# [12-23 2차] 요건의 구성(엔진 요건 이름): 묶는 요건을 물으면 그 안에서 채워지지 않은 요건도 함께 준다(교양 학점은 찼는데 영역이 빈 경우, 전공필수 학점만 있고 남은 과목이 없는 경우)
PARTS = {'기초교양 학점': ('미래설계', 'AI융합기초', '열린사고와표현', '글로벌의사소통'), '균형교양 학점': ('균형교양 영역',), '전공필수 학점': ('전공필수 과목',)}
PARTS['교양 학점'] = ('기초교양 학점', *PARTS['기초교양 학점'], '균형교양 학점', *PARTS['균형교양 학점'], '교양 잔여학점')
PARTS['전공 학점'] = ('전공필수 학점', *PARTS['전공필수 학점'], '전공선택 학점')
OPEN_KEY, AGAIN = '이 요건 안에서 아직 채워지지 않은 것', '앞에 들은 기록 — 뒤에 다시 이수해 지워짐(학점은 뒤의 기록으로 한 번만 인정)'
SEEN_HEAD = ('[앞 질문을 이렇게 이해했다 — 프로그램 기록] 이번 질문이 "그거·거기·그럼"처럼 앞을 가리키거나 대상을 생략했을 때 무엇을 가리키는지 푸는 데 쓴다. '
             '이번 질문이 새 대상이나 조건을 말하면 그것을 따르고, 앞 질문의 학번·가정은 이번 질문이 이어 말할 때만 쓴다.')


def remember(kg, sel, conversation_id, turn):
    if conversation_id:   # [12-24] 앞 질문의 대상(성적표가 있는 대화만 불림) — SEEN_ON과 무관하게 최근 둘만
        _TARGETS[conversation_id] = [r for r in _TARGETS.get(conversation_id) or [] if r[0] < turn][-1:] + [(turn, sel.get('질문 대상'))]; _TARGETS.move_to_end(conversation_id)
        while len(_TARGETS) > _REMEMBER: _TARGETS.popitem(last=False)
    if not SEEN_ON or not conversation_id or sel.get('route') == 'GUARD': return
    names = [kg.nodes[x]['name'] for x in sel.get('nodes') or [] if x in kg.nodes] + [kg.courses[x]['name'] for x in sel.get('courses') or [] if x in kg.courses]
    row = {'턴': turn, '풀이': sel.get('question_resolved'), '대상': sel.get('질문 대상'), '항목': list(dict.fromkeys(names))[:SEEN_NAMES]}
    rows = [r for r in _SEEN.get(conversation_id) or [] if r['턴'] < turn] + [row]
    _SEEN[conversation_id] = rows[-SEEN_TURNS:]; _SEEN.move_to_end(conversation_id)
    while len(_SEEN) > _REMEMBER: _SEEN.popitem(last=False)


_FINAL = OrderedDict()   # [12-25 F284] 대화 번호 → 최근 네 턴의 (턴, 프로그램이 고친 뒤의 대상, 질문)


def settle(conversation_id, turn, sel, utterance):
    """[12-25 F284] 이어 묻는 말을 본인 질문으로 읽을지 정할 때 앞 질문의 글자('들은·남은'은 규정을 묻는 말에도 나온다) 대신 그 턴의 최종 대상을 보려고 적어 둔다."""
    if not conversation_id: return
    _FINAL[conversation_id] = [r for r in _FINAL.get(conversation_id) or [] if r[0] < turn][-3:] + [(turn, sel.get('질문 대상'), str(utterance or ''), list(sel.get('nodes') or []), list(sel.get('courses') or []))]; _FINAL.move_to_end(conversation_id)
    while len(_FINAL) > _REMEMBER: _FINAL.popitem(last=False)


def settled(conversation_id, turn):
    return [r for r in _FINAL.get(conversation_id) or [] if r[0] < turn] if conversation_id else []


def previous_target(conversation_id):
    """바로 앞 질문을 고르기가 무엇을 묻는 질문으로 읽었는지(본인 기록·규정·둘 다·다른 사람). 이번 질문은 이미 적혀 있어 끝에서 둘째 줄."""
    rows = _TARGETS.get(conversation_id) or [] if conversation_id else []
    return rows[-2][1] if len(rows) > 1 else None


def seen_note(conversation_id, previous):
    rows = [r for r in _SEEN.get(conversation_id) or [] if r['턴'] <= previous and r.get('풀이')] if SEEN_ON and conversation_id else []
    if not rows: return ''
    return '\n' + SEEN_HEAD + ''.join('\n%d번째 질문: %s' % (r['턴'], ' / '.join(x for x in (
        r['풀이'], '대상 ' + r['대상'] if r.get('대상') else '', '항목 ' + ', '.join(r['항목']) if r['항목'] else '') if x)) for r in rows)


def seed(kg, sel, state, student_state):
    """dialog_state.apply에만 줄 상태(기억에는 넣지 않음 — 성적표를 바꾸거나 빼면 따라 바뀌게)."""
    t = (student_state or {}).get('transcript') if isinstance(student_state, dict) and student_state.get('contract') == 'GRAD_STATE_V1' else None
    if not isinstance(t, dict) or (state or {}).get('admission_year') or sel.get('질문 대상') == '다른 사람': return state
    year, dept = t.get('admission_year'), t.get('department')
    if type(year) is not int or year == kg.curriculum['연도'] or not dept or G._n(dept) != G._n(kg.curriculum['학과']): return state
    return dict(state or {}, admission_year=year, quote='화면에 넣은 이수 내역의 학번', quote_turn=0)


def own_year(student_state):
    """화면에 넣은 이수 내역의 학번(없으면 None)."""
    t = (student_state or {}).get('transcript') if isinstance(student_state, dict) and student_state.get('contract') == 'GRAD_STATE_V1' else None
    return t.get('admission_year') if isinstance(t, dict) and type(t.get('admission_year')) is int else None


def _term(c):
    return '-'.join(str(x) for x in (c.get('년도'), c.get('학기')) if x not in (None, ''))


def _state(c):
    g = (c.get('성적') or '').strip().upper()
    if g in G.PASS_GRADES: return '이수함(성적 %s)' % c.get('성적')
    if not g: return '수강 중(성적이 아직 없음)'
    return '학점을 얻지 못함(성적 %s)' % c.get('성적')


def _catalog(kg, node):
    a = node.get('attrs') or {}
    return ' '.join(str(x) for x in ('%s학점' % a['credits'] if a.get('credits') is not None else None, a.get('classification'), a.get('area')) if x)


_RIGHT = re.compile(r'(?:찍[혀힌혔히]|잡[혀힌혔]|적[혀힌혔]|기록|나와|나오|떠\s*있|뜨|되어\s*있|돼\s*있|돼있|이던데|이라던데)[^?.!]{0,14}(?:맞(?:아|나|는|음|죠|지|을까|습|냐)|정상|이상(?:한|해|하)|잘못|오류|틀[린리렸]|왜)|\d\s*학점(?:이|인\s*(?:거|것|게|건))?\s*(?:맞(?:아|나|는|음|죠|지|을까|습|냐)|정상|이상(?:한|해|하)|잘못|오류)|왜\s*(?:\S{1,6}\s*)?\d\s*학점(?:으로|이야|이에요|이지|임|이죠|인가|인\s*(?:거|건))')


def _as_listed(kg, node, hit, spoken):
    """[12-25 F329] '저 캡스톤디자인1이 0학점으로 찍혀 있는데 이거 맞아요?'에 이수 내역의 값만 있어 확인하지 못했다고 답함 — 적힌 학점이 맞는지를 물으면 편성표의 학점을 나란히 적는다."""
    want = (node.get('attrs') or {}).get('credits')
    if not hit or want is None or '학점' not in spoken or '인정' in spoken or not _RIGHT.search(spoken): return ''
    same = all(float(c.get('학점') or 0) == float(want) for c in hit)
    return ' | %s년 %s 편성표에는 %s — 성적표에 적힌 학점%s' % (kg.curriculum['연도'], kg.curriculum['학과'], _catalog(kg, node), '과 같으므로 맞게 적힌 것임' if same else '과 다름')


_CLASS = r'(?:전공\s*필수|전공\s*선택|전필|전선|전공|기초\s*교양|균형\s*교양|확대\s*교양|기교|균교|확교|교양|자유\s*선택|자선)'
_FILED = r'\s*(?:과목\s*)?(?:으)?로\s*(?:만\s*)?(?:돼|되어|찍혀|적혀|잡혀|기록돼|기록되어|표시돼|표시되어|분류돼|분류되어|처리돼|처리되어|나와|들어가)'
_FILED_RIGHT = re.compile(_CLASS + _FILED + r'\s*있\S{0,5}[\s,.]*(?:(?:이거|이게|이건|그거|그게|그건|혹시|진짜)\s*)*(?:맞|제대로|올바르|정상|이상(?:한|해|하)|잘못|오류|틀[린리렸])')


def _as_filed(kg, node, hit, spoken, dept, judged):
    """[12-26 F548] '제 성적표엔 그게 자유선택으로 돼 있던데 맞게 들어간 거예요?'(다른 학과 학생이 이수한 이 학과의 전공 과목)에 이 학과 편성표의 전공선택과 견주어 맞지 않는다고 답함 — 성적표에 적힌 이수구분이 맞는지를 물으면,
    다른 학과 학생에게는 다른 학과의 전공과목이라는 것과 그래프의 자유선택 인정 규정(단일 전공 학생이 이수한 타 학과 전공과목)을, 같은 학과 학생에게는 편성표의 이수구분을 나란히 적는다. 다른 학과 학생의 이수구분은 판정하지 않는다."""
    want, home = str((node.get('attrs') or {}).get('classification') or ''), kg.curriculum['학과']; got = list(dict.fromkeys(str(c.get('이수구분') or '') for c in hit if c.get('이수구분'))); head = lambda x: C._n(str(x).split('-')[0])
    if not want or not got or not _FILED_RIGHT.search(spoken or ''): return ''
    if not dept or C._n(dept) == C._n(home) or '전공' not in want:
        same = all(head(x) == head(want) for x in got); return ' | %s년 %s 편성표에는 %s — 성적표에 적힌 이수구분%s' % (kg.curriculum['연도'], home, want, ('과 같으므로 맞게 적힌 것임' if judged else '과 같음') if same else '과 다름')
    rule = next((c for i in GR.row_ids(kg).get('졸업 잔여학점') or [] for c in kg.claims.get(i) or [] if c.get('관계') == '학점 인정' and c.get('값') is True and re.search(r'(?:타|다른)\s*학과', str(c.get('세부') or ''))), None); free = '자유선택'
    said = '. 규정: %s(%s 확인)%s' % (rule['세부'], (rule.get('근거') or [['원문']])[0][0], ' — 단일전공 학생이면 성적표의 %s이 이 규정과 맞음(단일전공인지는 성적표로 확인할 수 없음)' % free if all(head(x) == free for x in got) else ' — 단일전공인지는 성적표로 확인할 수 없음') if rule else ''
    return ' | 적힌 이수구분이 맞는지: %s의 전공 과목이라 %s 학생에게는 다른 학과의 전공과목임%s. 다른 학과 학생의 이수구분은 이 챗봇이 판정하지 않으며, %s 편성표의 %s은 %s 학생의 이수구분이라 견주지 않음' % (home, dept, said, home, want, home)


def _offered(node):
    """편성표의 학년·학기(교양은 학기만)."""
    from . import grad_supply
    a = node.get('attrs') or {}; year, term = grad_supply._when(a)
    return ' '.join(x for x in (year if a.get('year') else '', term if a.get('term') else '') if x)


_GRADE = re.compile(r'(?<![A-Za-z0-9])(A\+|B\+|C\+|D\+|[ABCD]0|NP|FA|[PFSUW])(?![A-Za-z0-9+])')


_MEANING = re.compile(r'뜻|의미|줄임말|약자')


_ORDER = ('A+', 'A0', 'B+', 'B0', 'C+', 'C0', 'D+', 'D0', 'F')
_RANGE = re.compile(r'(?<![A-Za-z0-9])([ABCD])([+0]?)\s*(?:학점|성적)?\s*(?:보다\s*)?(이하|밑|아래|미만|낮|못한|이상|위|초과|높)')
_IF_GOT = re.compile(r'(?:나오|나왔|받|뜨|맞|떨어지|나)\S{0,2}면|(?:나온|받는|뜬|맞는)다|[FW]\s*이?면')


def _erased(courses):
    """뒤에 다시 이수해 지워진 취득 기록의 id — 학점은 뒤의 기록으로 한 번만 인정."""
    kept = {id(c) for c in C.counted(courses)}; return {id(c) for c in courses if (c.get('성적') or '').strip().upper() in G.PASS_GRADES and id(c) not in kept}


def _old(cs):
    return ' | 뒤에 다시 이수해 지워진 기록 %d과목(학점으로 세지 않음): %s' % (len(cs), ', '.join('%s %s' % (c.get('과목명'), c['성적']) for c in cs)) if cs else ''


def _span(courses, text):
    """[12-25 F176] 'B0 밑으로 받은 건?'·'C+ 이하'·'B 이상' → ({범위 이름: 그 성적의 과목}, 범위의 기준이 된 성적). B0만 짚어 B0 과목을 대던 것."""
    out, base, gone = {}, set(), _erased(courses)   # [12-25 F202]
    for m in _RANGE.finditer(str(text or '')):
        top, low = (_ORDER.index(m.group(1) + (m.group(2) or s)) for s in '+0'); word = m.group(3); base |= set(_ORDER[top:low + 1])
        got = _ORDER[top:] if word == '이하' else _ORDER[:low + 1] if word == '이상' else _ORDER[:top] if word in ('위', '초과', '높') else _ORDER[low + 1:]
        cs = [c for c in courses if (c.get('성적') or '').strip().upper() in got]; old = [c for c in cs if id(c) in gone]; cs = [c for c in cs if id(c) not in gone]
        key = '%s%s %s(%s)' % (m.group(1), m.group(2), {'이하': '이하', '이상': '이상', '위': '초과', '초과': '초과', '높': '초과'}.get(word, '미만'), '·'.join(got) or '해당하는 성적 없음')
        if key in out: continue   # [12-25 F217] 풀이에 같은 범위가 또 나오면 표시가 다른 범위에 붙던 것
        out[key] = '없음(0과목)' if not cs else '%d과목 %s학점: %s' % (len(cs), C._credits(cs), ', '.join('%s %s' % (c.get('과목명'), c['성적']) for c in cs) if len(cs) <= MAX_LIST else '과목 이름은 "성적별"에 있음')
        lost = [c for c in cs if (c.get('성적') or '').strip().upper() not in G.PASS_GRADES]
        out[key] += (' | 이 가운데 학점을 얻지 못한 것 %d과목: %s' % (len(lost), ', '.join('%s %s' % (c.get('과목명'), c['성적']) for c in lost)) if lost else '') + _old(old)
    return out, base


def _grades(courses, text, kg=None):
    """[12-25] 질문이 성적 글자(P·F·A+ …)를 말하면, 이 성적표에서 그 성적을 어떻게 세었는지와 그 과목. 고르기가 P를 '불합격·무학점·통과'로 그때그때 다르게 풀던 것."""
    out, base = _span(courses, text); gone = _erased(courses)
    for g in dict.fromkeys(m.group(1) for m in _GRADE.finditer(str(text or ''))):
        if g in base: continue
        cs = [c for c in courses if (c.get('성적') or '').strip().upper() == g]
        if _IF_GOT.search(str(text or '')) and g in ('F', 'W'):   # [12-25 F177] '이번 학기에 하나 F 나오면 어떻게 돼?'
            had = {c.get('학수번호') for c in courses if (c.get('성적') or '').strip().upper() in G.PASS_GRADES}; now = [c for c in courses if not (c.get('성적') or '').strip() and c.get('학수번호') not in had]
            if kg and now and len(now) <= MAX_LIST: out['지금 듣는 과목에서 %s를 받으면' % g] = {'%s %s학점' % (c.get('과목명'), G._num(c.get('학점') or 0)): '학점을 얻지 못함. ' + C.must_take(kg, c).replace('이 과목을 이수해야 함', '이 과목을 다시 이수해야 함') for c in now}
            if not cs: out[g] = '학점을 얻지 못하는 성적(받으면 그 과목의 학점은 졸업 요건에 들어가지 않음) | 이 성적표에는 이 성적의 과목이 없음'
        if not cs and g not in out and re.search(re.escape(g) + r'(?![A-Za-z0-9+])\s*(?:학점|성적)?\s*(?:을|를|이|가|로|은|는|도)?\s*(?:받은|받았|뜬|떴|맞은|나온|나왔|인\s|과목|있)', str(text or '')) and not _MEANING.search(str(text or '')): out[g] = '없음(0과목) — 이 성적표에 이 성적의 과목이 없음'      # [12-26 F506] 'A+ 받은 과목 몇 개야?'에 확인하지 못했다고 함
        if not cs: continue
        old = [c for c in cs if id(c) in gone]; cs = [c for c in cs if id(c) not in gone]; by = {}   # [12-25 F202] 'D0 받은 과목'에 다시 이수해 지워진 기록까지 학점으로 세던 것
        for c in cs: by.setdefault(c.get('과목명'), []).append(c)
        ok = g in G.PASS_GRADES
        names = ', '.join('%s%s %s학점' % (n, '(%d회)' % len(v) if len(v) > 1 else '', C._credits(v)) for n, v in by.items()) if len(by) <= MAX_LIST else '과목 이름은 "성적별"에 있음'
        out[g] = '%s | %s' % ('학점을 얻은 성적(이수한 것으로 셈)' if ok else '학점을 얻지 못한 성적(학점에 넣지 않음)', '%d과목 %s학점: %s' % (len(by), C._credits(cs), names) if cs else '지금 이 성적으로 세는 과목 없음(0과목)') + _old(old)
        if g == 'W' and _AGAIN_MAY.search(str(text or '')) and not re.search(r'다시\s*(?:들|이수|수강)\S{0,2}야', str(text or '')): out['W를 받은 과목을 다시 들을 수 있는지'] = '정한 내용이 원문·학사담당자 답에 없음(재수강할 수 있는 성적 기준도 없음). W로는 학점을 얻지 못했으므로, 그 과목의 학점은 이수해야 졸업 요건에 들어감'   # [12-25 F323] 이수한 과목의 재수강 규정을 들어 '다시 수강할 수 있다'고 함
    if set(out) & {'P', 'S', 'NP', 'U'}: out['과목마다 어떤 성적으로 나오는지'] = '원문이 정하지 않음 — 위는 이 학생의 기록'
    if out and _MEANING.search(str(text or '')): out['표기의 뜻풀이'] = '%s가 무엇의 줄임말이고 무슨 뜻인지는 원문·담당자 답변에 없음 — 위는 이 성적표의 학점을 세는 방법' % '·'.join(g for g in out if _GRADE.search(g))   # [12-25 F168] 'W가 정확히 뭔뜻인데'에 세는 방법을 뜻풀이처럼 답함
    return out


_WHEN = re.compile(r'(?:이번|요번|다음|담|지난|저번|직전)\s*학기|올해|내년|작년')


_TO_RETAKE = re.compile(r'(?:재수강|재이수|다시\s*(?:들|이수|수강))\S{0,3}\s*(?:해야|어야|야\s*(?:하|되|돼|할|될)|할\s*과목|될\s*과목|필요)')
_DID_AGAIN = re.compile(r'(?:재수강|재이수|다시\s*(?:들|이수|수강))\S{0,2}(?:한|했|은|었)')   # [12-25 F289]
_AGAIN_SAID = re.compile(r'재수강|재이수|다시\s*(?:들|듣|이수|수강)')
_AGAIN_MAY = re.compile(r'(?:재수강|재이수)\s*(?:이|은|도)?\s*(?:되|돼|가능|할\s*수|해도|하면)|다시\s*(?:들|듣|이수|수강)(?!\S{0,2}야)\S{0,3}\s*(?:수\s*있|되|돼|가능)')   # [12-25 F192] 해도 되는지를 물은 것 — 이미 다시 들은 기록이 아님
MINE = re.compile(r'(?<![A-Za-z])(?:[A-DFPSUW][+0]?|NP)\s*(?:성적|학점)?\s*(?:로|를|을|이|가)?\s*(?:받은|맞은|나온|뜬)|(?:들은|이수한|수강한)\s*(?:과목|거|것|교양|전공)')
_YEAR_TERM = re.compile(r'([1-4])\s*학년\s*([12])\s*학기|(?<![\d.\-])([1-4])\s*-\s*([12])(?![\d.\-])')


def said_term(tab, courses, adm, text):
    """[12-25 F194] '(2학년 2학기 때 몇 학점?) 그 학기 전공만 치면?'에 2026-2학기 값을 읽음 — 학년·학기를 성적표의 학기로 잇고 그 학기 줄을 함께."""
    m = _YEAR_TERM.search(text)
    if not m or not adm or re.search(r'안\s*들|못\s*들|듣지\s*않|미이수|편성|개설|열리|열려|배치|로드맵|들어야|들을|끝|마치|마쳤|까지|지금|학기\s*(?:인데|이고|이야|이라|라서|재학|다니)', text): return None
    y, t = (int(v) for v in ((m[1], m[2]) if m[1] else (m[3], m[4]))); k = (y - 1) * 2 + t
    real = sorted({(int(c['년도']), int(c['학기'])) for c in courses if str(c.get('년도') or '').isdigit() and str(c.get('학기')) in ('1', '2')})
    if not real or real[0] != (int(adm), 1) or k > len(real) or real[k - 1][1] != t: return None
    key = '%d-%d' % real[k - 1]; line = (tab.get('학기별') or {}).get(key) if isinstance(tab.get('학기별'), dict) else None
    there = [c for c in courses if '%s-%s' % (c.get('년도'), c.get('학기')) == key]; old = [c for c in there if id(c) in _erased(courses)]   # [12-25 F203] 학기별 줄은 지워진 기록을 뺀 값이라 '몇 과목 몇 학점 들었어'와 어긋남
    got = [c for c in there if (c.get('성적') or '').strip().upper() in G.PASS_GRADES]
    if old and isinstance(line, str):   # [F219] '재수강한 거 빼면 몇 학점이야?'에 이미 뺀 값에서 또 뺌 — 이수한 수를 먼저, 뺀 값을 나중에
        return {'%d학년 %d학기' % (y, t): '이 성적표의 %s학기 — 그 학기에 이수한 것은 %d과목 %s학점. 그 가운데 뒤에 다시 이수해 지워진 %s을(를) 빼면(지금 학점으로 세는 것) %s' % (key, len(got), C._credits(got), ', '.join('%s %s %s학점' % (c.get('과목명'), c['성적'], G._num(c.get('학점') or 0)) for c in old), line)}
    return {'%d학년 %d학기' % (y, t): '이 성적표의 %s학기%s' % (key, ' — ' + line if isinstance(line, str) else '')}


LEFT = re.compile(r'남은\s*(?:(?!학기)[가-힣]+\s+)?학점|학점\S{0,2}\s*(?:얼마나|얼마|몇|더|아직|총)?\s*남|몇\s*학점\S{0,3}\s*(?:더\s*)?(?:들어야|들으면|이수해야|이수하면|채워야|채우면|따야|필요|모자|부족)')   # '남은 학점'·'몇 학점 남아'


# [12-26 F381] 요건을 하나도 이르지 않고 졸업까지 더 들어야 할 학점을 묻는 말 — '다 채우려면 몇 학점이야?', '졸업하려면 얼마나 더 들어야 해?'
_ALL_LEFT = re.compile(r'(?:모든|모두|전부|다|싹)(?![가-힣]*\s*(?:들은|들었|채운|채웠))[^?]{0,20}?(?:채우|끝내|충족|메우|이수하)\S*[^?]{0,14}?(?:몇\s*학점|얼마)|(?:몇\s*학점|얼마)[^?]{0,14}?(?:모든|모두|전부|다|싹)[^?]{0,12}?(?:채워|채우|끝나|끝내|충족)|졸업[^?]{0,16}?얼마나?\S{0,2}\s*(?:더\s*)?(?:들어야|들으면|이수해야|채워야|남았|남아|남은|남음|부족|모자|필요)|얼마나?\S{0,2}\s*(?:더\s*)?(?:들어야|들으면|이수해야|채워야)[^?]{0,10}?졸업'
                       r'|졸업\s*(?:까지|(?:가능)?(?:하|할)(?:려면|려고|라면|라믄|기까지))[^?]{0,14}?(?:몇\s*학점|얼마|얼만)|졸업\s*학점\S{0,2}\s*(?:부족한|모자란|모자라는|남은)\s*(?:거|것|게)?\s*(?:몇|얼마)|(?:더|앞으로)\s*(?:더\s*)?(?:들어야|이수해야|채워야|따야)\s*(?:하는|할|되는|될|돼는|댈)\s*(?:총\s*|최소\s*)?학점\S{0,3}\s*(?:몇|얼마|총|어느|$|[?])'
                       r'|(?:빠진|부족한|모자란|모자라는|남은|비는|안\s*(?:들은|채운)|못\s*(?:들은|채운))\s*(?:거|것|게|걸|요건|부분)\S{0,2}\s*(?:(?:다|전부|모두|싹)\s*)?(?:들으려|채우려|메꾸려|메우려|끝내려|이수하려)\S*[^?]{0,12}?(?:몇\s*학점|얼마|얼만)')   # [12-26 F381 보탬]
_NOT_WHOLE = re.compile(r'교양|전공|필수|영역|기초|균형|확대|논문|상담|전필|전선|기교|균교|확교|잔여|자유|자선|학기|학년|과목|씩|각각|어떤|무슨|어느|(?<!\d)(?!130(?!\d))\d|(?<!려)면(?=[\s,?!.]|$)')


_MEASURE = re.compile(r'(?:평점(?:\s*평균)?|학점\s*평균|평균|점수|성적|토익|토플|오픽|텝스|등록금|수업료|학비|비용|돈|금액|장학금|지원금|시간|기간|학기|학년|개월|인증|마일리지|포인트|횟수|회수|gpa|GPA)\S{0,2}\s*(?:\S{1,4}\s+){0,2}$')
_HOW_MUCH = re.compile(r'(?:얼마|얼만)(?:큼)?나?\s*(걸)?')


def _other_amount(q):
    """[12-26 F448] '졸업하려면 평점 얼마 넘어야 돼?'·'졸업까지 등록금 얼마 더 내야 돼?' — 학점이 아닌 다른 것의 양을 물은 것이면 남은 학점을 물은 것이 아님. '얼마나 걸려'는 기간. [rev27 B10] 앞말이 '정확히·솔직히·뭐'처럼 모르는 말이면 남은 학점으로 본다."""
    q = str(q or ''); return any(m[1] or _MEASURE.search(q[:m.start()]) for m in _HOW_MUCH.finditer(q))


_REALLY = re.compile(r'(?:모든|모두|전부|다|싹)[^?]{0,16}?(?:채우려|충족하려|끝내려|졸업하려|맞추려)\S*[^?]{0,16}?더\s*(?:들어|들으|들을|이수|필요|채워)')   # [12-26 F395] '다 채우려면 실제론 더 들어야 되는 거 아냐?'


_ALL_OK = re.compile(r'(?:(?:지금까지|지금|여태(?:까지|껏)?|이제까지|현재까지|내가|제가)\s*)*(?:(?:딴|들은|이수한|취득한|받은)\s*(?:학점|거|것|게|과목)\S{0,2}\s*)?(?:다|전부|모두|싹)\s*인정(?:되면|돼면|된다면|받으면|받는다면|(?:된|받는)다(?:고)?\s*(?:치면|치고|하면))')      # [12-26 F459] 이수한 학점이 인정되는 것은 원래의 셈이므로 조건으로 치지 않는다 — '지금까지 딴 학점 다 인정되면 졸업까지 얼마나 더 들어야 돼?'에 칸이 없어 모델이 스스로 더하다 시간을 넘김


def _whole_left(kg, sel, spoken, left, picked, on=()):
    """on: 고른 요건 줄 이름. 졸업학점·졸업 잔여학점만 골랐으면 그 하나가 아니라 졸업까지 남은 전체를 물은 말일 수 있다('졸업까지 얼마나 남았어'를 졸업 잔여학점 12로만 답함)."""
    asked = [a for a in sel.get('물은 것') or [] if isinstance(a, dict)]; top = (None, '전체', '졸업학점', '졸업 잔여학점')
    said = re.sub(r'(몇\s*학점|얼마나?)(\S{0,3}\s*(?:더\s*)?)(?:들으면|이수하면|채우면|따면)(?=\s*졸업)', r'\1\2들어야', str(spoken or ''))   # '얼마나 더 들으면 졸업할 수 있어?'
    if _ALL_OK.search(str(spoken or '')):
        spoken = _ALL_OK.sub('졸업까지 ' if not re.search(r'졸업', str(spoken)) else ' ', str(spoken)); return _whole_left(kg, sel, spoken, LEFT.search(spoken), picked, on)      # [F459]
    if _other_amount(spoken): return False
    if (_REALLY.search(said) or _ALL_LEFT.search(said)) and set(on) <= set(top) and all(a.get('항목') in top and not any((a.get('가정') or {}).values()) for a in asked) and not _NOT_WHOLE.search(re.sub(r'려면', '려고', said)): return True
    q = re.sub(r'(?:몇\s*학점|얼마나?)\S{0,3}\s*(?:더\s*)?(?:들으면|이수하면|채우면|따면)', '몇 학점 들어야', str(spoken or ''))
    if left and not on and not asked and re.search(r'졸업|(?<!\d)130(?!\d)', q) and not _NOT_WHOLE.search(re.sub(r'려면', '려고', q)): return True   # '졸업까지 남은 학점 계산해줘'
    if not (kg.by_role('grad_overview') in picked or not picked and any(a.get('항목') == '전체' for a in asked)) or any(v for a in asked for v in (a.get('가정') or {}).values()): return False
    return bool(left or _ALL_LEFT.search(q)) and not _NOT_WHOLE.search(q)


_TAKE_WHAT = re.compile(r'(?<![가-힣])(?:뭐|뭘|머|멀|무엇|무얼|(?:어떤|무슨)\s*(?:거|것|걸|과목|수업))(?:를|을|가|도)?\s*(?:(?:더|이제|지금|앞으로|추가로|그럼)\s*)*(?:들어야|이수해야|수강해야|채워야)')
_TAKE_PART = re.compile(r'영역|인증|면제|학기|학년|내년|올해|방학|계절|추천|부터|먼저|순서|재수강|\d\s*(?:학점|과목|개)|(?<!려)면(?=[\s,?!.]|$)|왜|언제|어디|말고|빼고|대신|가운데|중에')
_TAKE_FILL = re.compile(r'(?<![가-힣])(?:그럼|그러면|그면|근데|그런데|아니|아|음|그래서|결국|나|난|나는|내가|저|전|저는|제가|이제|지금|앞으로|추가로|더|좀|확실하게|확실히|하려면|할려면|되려면|하기\s*위해(?:서|선|서는)?|졸업(?:을)?\s*(?:하려면|할려면|되려면|하기\s*위해(?:서|선|서는)?|까지)?|요건(?:을)?|모든|다|전부|채우려면|채울려면)(?=\s|$)')


def take_what(kg, sel, spoken, result):
    """[12-26 F547] '(교양 더 들으면 해결돼? → 아니요) 그럼 뭘 들어야 돼' — 고르기가 고른 것이 없어 칸이 없고 풀이는 '졸업학점 130학점 기준을 충족하기 위해'라, 졸업학점에서 모자란 4학점만 더 들으면 된다고 답함(요건마다 채우려면 12학점).
    고르기가 고른 것이 없거나 졸업학점뿐이고(다른 것을 골랐으면 그대로), 구분·때·조건·'130 채우려면'을 말하지 않고 졸업하려면 무엇을 들어야 하는지 물었으며, 졸업학점에서 모자란 학점보다 요건을 모두 채우는 데 드는 학점이 많으면 졸업까지 전체를 물은 것으로 본다."""
    asked = [a for a in sel.get('물은 것') or [] if isinstance(a, dict)]; read = _last_clause(sel.get('question_resolved')); short = next((r.get('부족') or 0 for r in result.get('요건별') or [] if r.get('요건') == '졸업학점'), 0)
    if any(a.get('항목') not in (None, '전체', '졸업학점', '졸업 잔여학점') or any((a.get('가정') or {}).values()) for a in asked) or ((result.get('모든 요건을 채우는 데 더 들어야 할 학점') or {}).get('최소') or 0) <= short: return False
    from . import grad_supply as GSU
    if GSU._other_major(kg, spoken, sel.get('question_resolved')) or '교직' in '%s %s' % (spoken, sel.get('question_resolved')): return False
    m = _TAKE_WHAT.search(str(spoken or ''))
    if not m or re.search(r'[가-힣A-Za-z0-9※]', _TAKE_FILL.sub(' ', str(spoken)[:m.start()])) or not re.match(r'\s*(?:되|돼|댐|됨|될|하|해|함|한|할|합|만|졸업)\S*(?:\s+(?:졸업|수|있|거|건|것|게|하|되|돼)\S*)*[\s?？!.~ㅋㅎㅠㅜ]*$', str(spoken)[m.end():]): return False   # 다른 대상이나 조건을 함께 말한 물음('영어 뭐 들어야 돼'·'130 채우려면 뭘 들어야 돼')은 그대로
    from . import general_fix as GX
    ids = GR.row_ids(kg); part = {i for _n, i in GX.said_requirements(kg, read)} - set(ids.get('졸업학점') or []) - set(ids.get('졸업 잔여학점') or [])   # 풀이가 구분·과목 이름을 말하면 그것을 물은 것(이름은 그래프에서)
    return '졸업' in '%s %s' % (spoken, read) and not part and not any(C._n(n['name']) in C._n(read) for n in kg.courses.values()) and not _TAKE_PART.search(re.sub(r'130\s*학점', ' ', read))


def _last_clause(text): return re.split(r'므로|때문에|[,.]\s', str(text or '').strip())[-1]


def plain_left(text):
    """[12-25 F174] 학생은 '남은 학점'이라고만 물었는데 고르기의 풀이가 요건 이름('졸업 잔여학점')으로 바꾼 것을 물은 말로 되돌린다."""
    return re.sub(r'(?:남은\s*)?(?<![가-힣])교양\s*잔여\s*학점', '남은 교양 학점', re.sub(r'(?:남은\s*)?졸업\s*잔여\s*학점', '졸업까지 남은 학점', str(text or '')))   # [12-27 F555] '균형교양 잔여 학점'(남은 균형교양 학점)은 요건 이름이 아님


_COUNT = re.compile(r'몇\s*학기\S{0,2}\s*(?:더\s*)?(?:남|다녔|다닌|다니|다녀|들었|했|됐|지났)|몇\s*학기째')   # '졸업까지 몇 학기 남았어'
_NEXT = re.compile(r'(?:다음|담)\s*학기')   # 몇 학년 몇 학기인지는 그다음 학기를 물은 때만 붙인다


def own_terms(courses, text, adm=None):
    """[12-25] '다음 학기'처럼 지금을 기준으로 한 때를 말한 질문: 성적표의 마지막 정규 학기와 그다음 정규 학기. 없으면 None. adm: 성적표의 학번(입학연도)."""
    count = '휴학' not in str(text or '') and _COUNT.search(str(text or '')); got = _terms(courses, adm) if _WHEN.search(str(text or '')) or count else None
    if not got: return None
    (y, t), n, now, last, after = got if _NEXT.search(str(text or '')) or count else (*got[:3], None, None); nth = lambda p: ', 정규 학기로 %d번째 = %s' % p if p else ''
    more = ' | 정규 학기로 센 것: %d개 학기째%s. 교육과정 편성표의 마지막 학기는 4학년 2학기(8번째) — 그때까지 남은 정규 학기 %d개. 최소 재학 학기 수는 원문이 정하지 않음' % (last[0], '를 듣는 중' if now else '까지 마침', 8 - last[0]) if count and last else ''   # [12-25 F175]
    return '성적표의 마지막 정규 학기 %d-%d학기(%s%s) | 휴학하지 않으면 그다음 정규 학기는 %d-%d학기, 곧 %d학기%s' % (y, t, '지금 듣는 중 — 성적이 아직 없는 과목이 있음' if now else '성적이 모두 나옴', nth(last), n[0], n[1], n[1], nth(after).replace(', ', '(', 1) + ')' if after else '') + more


def _more_said(text):
    """'세 과목 더'·'6학점 더'·'3학점짜리 두 개 더' → 더 듣겠다는 학점(과목은 3학점으로 셈). 말하지 않았으면 0, 읽지 못하면 None."""
    from .general_fix import _COUNT
    q = str(text or ''); num = lambda x: _COUNT.get(x) or (int(x) if str(x).isdigit() else None); words = r'(\d{1,2}|%s|몇)' % '|'.join(sorted(_COUNT, key=len, reverse=True))
    if not re.search(r'더|추가', q): return 0
    a = re.search(r'(\d{1,2})\s*학점\s*(짜리|씩)?', q); b = re.search(words + r'\s*(?:과목|개|강의)', q)
    if a and b and (a[2] or int(a[1]) <= 3): return int(a[1]) * num(b[1]) if num(b[1]) else None
    if a: return int(a[1]) if len(re.findall(r'\d{1,2}\s*학점', q)) == 1 else None
    if b: return 3 * num(b[1]) if num(b[1]) else None
    return 0


def _terms(courses, adm=None):
    """→ (마지막 정규 학기, 그다음 정규 학기, 지금 듣는 중인가, 마지막이 (몇 번째, 'N학년 M학기'), 다음이 (…)) 또는 None.
    [12-25 F153] 몇 학년 몇 학기인지는 성적표의 정규 학기 수로 센다('다음 학기 2026-2학기'만 주자 1학년에게 2학년 2학기 편성 과목을 알려 줌). 입학 첫 학기부터 있는 성적표이고 학기 순서가 맞을 때만."""
    real = sorted({(int(c['년도']), int(c['학기'])) for c in courses if str(c.get('년도') or '').isdigit() and str(c.get('학기')) in ('1', '2')})
    if not real: return None
    y, t = real[-1]; now = any(not (c.get('성적') or '').strip() for c in courses if (str(c.get('년도')), str(c.get('학기'))) == (str(y), str(t)))
    n = (y, 2) if t == 1 else (y + 1, 1); k = len(real)
    def plan(i, term): return (i, '%d학년 %d학기' % ((i + 1) // 2, term)) if adm and real[0] == (int(adm), 1) and i <= 8 and (i - 1) % 2 + 1 == term else None
    return (y, t), n, now, plan(k, t), plan(k + 1, n[1])


def _names(cs):
    return ', '.join('%s %s학점' % (c.get('과목명'), G._num(c.get('학점') or 0)) for c in cs) if 0 < len(cs) <= MAX_LIST else None


def _after_text(row):
    from .grad_short import _row
    return _row({k: v for k, v in row.items() if k not in ('근거', '확정한 것', '설명')}).split(' | ', 1)[1]   # 기준은 '지금' 칸에 있음


_PART_WORDS = (('자유선택', '졸업 잔여학점'), ('전공선택', '전공선택 학점'), ('전공필수', '전공필수 학점'), ('균형교양', '균형교양 학점'), ('기초교양', '기초교양 학점'), ('확대교양', '확대교양'))


def _said_part(ask, text):
    """[12-25 F231] 풀이에 '자유선택 18학점'이라고 적고도 가정의 항목을 '교양 학점'으로 이음 — 그 학점 바로 앞의 말이 구분 이름이면 그 이름을 따른다."""
    rows = (ask.get('가정') or {}).get('학점')
    if not isinstance(rows, list): return ask
    new = []
    for r in rows:
        hit = {item for word, item in _PART_WORDS if isinstance(r, dict) and r.get('학점') is not None and re.search(word + r'\s*(?:교과목|과목)?\s*(?:을|를|으로|은|는)?\s*(?<!\d)%s\s*학점' % re.escape(str(G._num(r['학점']))), text or '')}
        same = sum(1 for x in rows if isinstance(x, dict) and x.get('학점') == (r or {}).get('학점')) if isinstance(r, dict) else 0
        new.append(dict(r, 항목=hit.pop()) if len(hit) == 1 and same == 1 else r)
    return ask if new == rows else dict(ask, 가정=dict(ask['가정'], 학점=new))


_ALSO = re.compile(r'(?:까지|마저|도)\s*(?:(?:다|모두|같이|함께|추가로|더|마저)\s*)*(?:들으|이수하|이수한다|수강하|신청하|마치|통과하|따|듣는다|하|채우)\s*면|(?:추가로|같이|함께)\s*(?:들으|이수하|수강하|통과하)\s*면|(?:까지|도)\s*면')
_WHEN_IF = re.compile(r'들으면|이수하면|수강하면|신청하면|마치면|통과하면|따면|듣는다면|이수한다면|수강한다면|통과한다면|들었을\s*때|이수했을\s*때|(?:들을|이수할|수강할)\s*(?:경우|때)')


def _with_before(kg, ask, sel, spoken):
    """[12-26 F379] '(데이타통신 들으면 전필 다 채워?) 심층상담까지 들으면?' — 풀이는 '데이타통신과 심층상담을 모두 이수하면'인데 고르기의 가정에는 심층상담만 들어 데이타통신을 빼고 셈함. 풀이의 가정 절에 든 과목을 함께 넣는다."""
    a = ask.get('가정') or {}; add = [x for x in a.get('더할 과목') or [] if isinstance(x, str)]; text = str(sel.get('question_resolved') or ''); m = _WHEN_IF.search(text)
    if ask.get('연산') != '가정' or not add or a.get('뺄 과목') or not m or not _ALSO.search(spoken or '') or re.search(r'빼|제외|말고|대신', text[:m.end()]): return ask
    clause, had, told = C._n(text[:m.end()]), {C._n(x) for x in add}, C._n(spoken)
    more = [n for n in dict.fromkeys(kg.courses[c]['name'] for c in sel.get('courses') or [] if c in kg.courses) if C._n(n) in clause and C._n(n) not in told and not any(C._n(n) in x or x in C._n(n) for x in had)]
    return dict(ask, 가정=dict(a, **{'더할 과목': (more + add)[:4]})) if more else ask


_IF_TOOK = re.compile(r'(?:들으면|이수하면|수강하면|신청하면|마치면|통과하면|따면|들으면은|듣는다면|이수한다면|수강한다면|통과한다면|들었다고\s*치면|(?<!재)(?:들을|이수할|수강할)\s*(?:경우|때))')
_NOT_TOOK = re.compile(r'(?:뭐|무엇|무슨|어떤|어느|몇\s*(?:과목|개))[^?.]{0,8}(?:들으면|이수하면|수강하면)|(?:안|못)\s*(?:들|이수|수강|통과|신청|따)|(?:듣지|이수하지|수강하지|통과하지)\s*(?:않|못)|빼|면제')


def _if_took(kg, sel, spoken):
    """[12-25 F291] '데이타통신까지 이수하면 전공필수 몇 학점이지'에 고르기가 가정을 비워 두어(여섯 번 가운데 여섯 번) 계산 칸이 없었고, 한 번은 21학점(기준)을 답함 — 질문에 이름이 적힌 과목을 들었다고 보고 셈한다."""
    from . import general_fix as GX
    if not _IF_TOOK.search(spoken or '') or _NOT_TOOK.search(spoken or ''): return []
    names = [m for m in dict.fromkeys(str(x.get('언급') if isinstance(x, dict) else x) for x in sel.get('mentions') or []) if len(C._n(m)) > 1 and not GX.said_requirements(kg, m)]
    if not names: names = [n for n in dict.fromkeys(kg.courses[c]['name'] for c in sel.get('courses') or [] if c in kg.courses) if C._n(n) in C._n(spoken)]
    return names if len(names) <= 4 else []


_USE = re.compile(r'의미|소용|쓸모|쓸데|헛수고|도움|필요\s*(?:가\s*)?(?:없|있)')


def _of_use(rows, met, result):
    """[12-25 F327] '인문예술 하나 더 들어도 어차피 교양 넘쳐서 의미없는거 아냐?'에 졸업학점이 늘지 않는 것만 보고 '졸업 요건 충족에는 도움이 되지 않는다'고 답함 — 더 들으면 새로 채워지거나 모자란 학점이 줄어드는 요건이 있는지를 엔진 결과로 먼저 적는다."""
    from .grad_short import least
    lack = lambda c, need: c.get('부족') or least(dict(c, 기준=need)) or 0
    less = ['%s(%s → %s학점 부족)' % (r['요건'], *(G._num(lack(c, r['기준'])) for c in (r['지금'], r.get('많으면') or r['가정하면']))) for r in rows if r['지금'] and r['요건'] not in met and lack(r['지금'], r['기준']) > lack(r.get('많으면') or r['가정하면'], r['기준'])]
    total = next((r for r in result.get('요건별') or [] if r['요건'] == '졸업학점'), {}); still = total.get('결과') == '부족' and not any(r['요건'] == '졸업학점' for r in rows)
    out = [x for x in ('지금 안 채워진 %s 요건이 새로 채워짐' % '·'.join(met) if met else '', '모자란 학점이 줄어듦: ' + ', '.join(less) if less else '') if x]
    return ('졸업 요건에 도움이 됨 — ' + '. '.join(out) if out else '새로 채워지거나 모자란 학점이 줄어드는 요건이 없음') + ('. 다만 졸업학점에서 모자란 %s학점은 줄지 않음' % G._num(total['부족']) if out and still and total.get('부족') else '')


def _suppose(kg, state, result, courses, ask, talk='', use=False):
    """가정한 과목·학점을 더하거나 뺀 값: 처리한 것과 바뀌는 요건(지금 → 가정하면). 더하거나 뺀 것이 없으면 None."""
    got = C._suppose(kg, state, result, courses, ask, talk)
    out = {'가정': ['%s: %s' % (x.get('과목 언급') or x.get('항목'), x['처리']) for x in got['가정 처리']]}
    if not got['계산함'] and not any(k in x['처리'] for x in got['가정 처리'] for k in ('이미 취득', '지금 값 그대로')):   # 계산하지 못함: 후보가 여럿인 것만 알림
        return out if any('하나로' in x['처리'] or '서로 달라' in x['처리'] for x in got['가정 처리']) else None
    from .grad_short import least, verdict   # [12-25 T3]
    def one(c, need=None):
        few = least(dict(c, 기준=need)); return '%s(%s)' % (c['학생'], '자유선택만 세면 부족 %s학점' % few if few else c['결과'] + (', 부족 %s학점' % c['부족'] if c.get('부족') else ''))
    out['바뀌는 요건' + ('(%s 빼고 계산한 값)' % ', '.join(got['넣지 못한 것']) if got['넣지 못한 것'] else '')] = {r['요건']: '기준 %s | %s %s → 가정하면 %s' % (
        r['기준'], got['바탕'], '%s(%s)' % (r['지금']['학생'], r['지금']['결과']) if r['지금'] else '해당 없음',
        one(r['가정하면'], r['기준']) + (' ~ ' + one(r['많으면'], r['기준']) if r.get('많으면') else '')) for r in got['바뀌는 요건']} or '없음'
    if got['학점 합계의 변화']: out['구분별 학점의 변화'] = got['학점 합계의 변화']
    low = lambda c, need: c['결과'] == '부족' or bool(least(dict(c, 기준=need)))   # [12-25 P320] 가정 때문에 달라진 요건의 이름
    new = [r['요건'] for r in got['바뀌는 요건'] if r['지금'] and not low(r['지금'], r['기준']) and low(r['가정하면'], r['기준'])]
    met = [r['요건'] for r in got['바뀌는 요건'] if r['지금'] and r['지금']['결과'] != '충족' and r['가정하면']['결과'] == '충족' and (r.get('많으면') or r['가정하면'])['결과'] == '충족']
    if new: out['가정 때문에 새로 모자라게 되는 요건'] = new
    if met: out['가정하면 새로 채워지는 요건'] = met
    if use and got['계산함'] and not (ask.get('가정') or {}).get('뺄 과목'): out = dict({'답': _of_use(got['바뀌는 요건'], met, result)}, **out)
    out['가정한 뒤 결론'] = verdict(got['가정한 뒤 결론'], got['가정한 뒤 요건별'])
    if got['계산함']: out['가정한 뒤 모자란 요건'] = _open({'요건별': got['가정한 뒤 요건별']})['모자란 요건']
    return out


def _exempt(kg, picked, result):
    """[12-25] 이수 면제 규정을 고른 질문(본인): 면제가 이 학생의 값에서 바꾸는 것과 바꾸지 않는 것. 규정이 면제하는 영역('면제' 관계), 학점 인정 여부('학점 인정' 주장),
    면제 뒤에도 남는 요건('유지' 관계), 원문이 정하지 않은 것(주장)을 그래프에서 읽고 학생 값은 엔진 줄에서 읽는다."""
    rows = {r['요건']: r for r in result.get('요건별') or []}; rules = [i for i in sorted(picked) if i in kg.nodes and kg.nodes[i]['kind'] == '규정']
    rules += [x for i in list(rules) for x in kg.targets(i, '함께 적용') + kg.sources(i, '함께 적용') if x not in rules]
    out = {}
    areas = [a for r in rules for a in kg.targets(r, '면제') if kg.nodes[a]['kind'] == '영역' and kg.nodes[a]['name'] in rows]
    credit = [c for r in rules for c in kg.claims[r] if c['관계'] == '학점 인정' and c['값'] is False and c['해결'] == '정함']
    if not areas or not credit: return None
    for a in areas:
        r = rows[kg.nodes[a]['name']]
        out[r['요건']] = '이미 이수해 채움 — 면제로 달라지는 것 없음' if r['결과'] == '충족' else '필수이수가 면제됨 — 이 영역의 과목을 듣지 않아도 됨'
    keep = {i for r in rules for i in kg.targets(r, '유지')}
    for name, ids in GR.row_ids(kg).items():
        if not set(ids) & keep or name not in rows: continue
        r = rows[name]
        out[name] = '면제는 학점 인정이 아님 — 지금 이수한 %s에서 더해지지도 빠지지도 않음 | 기준 %s | %s' % (r['학생'], r['기준'], r['결과'] + (' %s학점(면제받은 몫도 다른 %s 과목으로 채움)' % (r['부족'], name.replace(' 학점', '')) if r['결과'] == '부족' else ''))
    open_ = {c['세부'] for r in rules for c in kg.claims[r] if c['해결'] == '원문이 정하지 않음' and c['관계'] == '최소 이수학점' and any(set(ids) & set(c['대상']) and n in rows for n, ids in GR.row_ids(kg).items())}
    for t in sorted(open_): out[t] = '원문이 정하지 않음'
    return out


def _unlisted(kg, courses, spoken):
    """[12-25 P287] 이번 질문이나 고르기의 언급에 이름이 그대로 나온, 편성표에 없는 내 과목 {이름: [기록]}(긴 이름부터 — 다른 이름 안의 글자로 세이지 않게)."""
    text, out = C._n(spoken), {}
    listed, codes = {C._n(n['name']) for n in kg.courses.values()}, {n['attrs'].get('code') for n in kg.courses.values()}
    for c in sorted(courses, key=lambda c: -len(C._n(c.get('과목명')))):
        k = C._n(c.get('과목명'))
        if len(k) < 3 or k in listed or c.get('학수번호') in codes: continue
        if c['과목명'] in out: out[c['과목명']].append(c)
        elif k in text: out[c['과목명']] = [c]; text = text.replace(k, '|')
    return out


_FREE_ONLY = '자유선택만 세면 %s학점 부족 — 기준을 넘긴 교양·전공 학점이 들어가는지는 원문이 정하지 않음. 자유선택 교과목을 %s학점 더 들으면 그와 상관없이 채워짐'


def _open(result):
    """졸업 전체를 물었을 때: 모자란 요건과, 있으면 원문이 정하지 않아 충족을 가리지 못한 요건([12-24 성적표계산-6] 앞의 것만 주면 '나머지는 모두 충족'이라고 답함)."""
    from .grad_short import least   # [12-25 T3]
    rows = result.get('요건별') or []; unsure = [r['요건'] for r in rows if r['결과'] == '확인하지 못함' and not least(r)]
    return dict({'모자란 요건': [r['요건'] + ('(%s)' % (_FREE_ONLY % (least(r), least(r))) if least(r) else '') for r in rows if r['결과'] == '부족' or least(r)]}, **({'원문이 정하지 않아 충족을 가리지 못한 요건': unsure} if unsure else {}))


def _taking(row, then):
    """빠진 과목 가운데 지금 듣고 있어 통과하면 채워지는 것. then = 지금 듣는 과목을 모두 통과했을 때의 같은 요건 줄(없으면 None)."""
    return [x for x in (row or {}).get('빠진 과목') or [] if x not in (then.get('빠진 과목') or [])] if then else []


def _mark(text, row, then):
    """[12-27 F552] '전필 중에 아직 안 들은 거 있어?'에 지금 듣는 졸업논문을 구분 없이 '아직 이수하지 않은 과목'이라고만 답함 — '빠진 과목' 줄에는 표시가 없고 다른 칸에만 있어 그 줄만 옮기면 구분이 사라짐. 이름 바로 옆에 적는다."""
    for x in _taking(row, then): text = re.sub(r'((?:빠진 과목 |, )%s\([\d.]+학점)\)' % re.escape(x), r'\1, 지금 듣는 중)', text)
    return text


def gaps(kg, base, then=None):
    """[12-27 F551] 모자란 요건마다 무엇이 얼마나 모자란지: {'졸업학점': '16학점 부족', '전공필수 과목': '데이타통신(3학점), 졸업논문(0학점, 지금 듣는 중) 빠짐', '균형교양 영역': '사회와문화 영역 빠짐'}.
    '졸업까지 뭐가 모자란지 봐주세요'에 요건 이름만 주자, 요건마다 기준·학생·부족을 세 줄로 옮기다 앞 칸 16줄에 걸려 빠진 전공필수 이름을 적지 못함. 한 줄로 몰아 적다 글자 수에서 끊기지 않게 요건마다 칸을 나눈다.
    then = 지금 듣는 과목을 모두 통과했을 때의 결과. 목록을 하나 더 주면 요건 수가 두 배가 되어 앞 칸 줄 수에 걸리므로 같은 칸에 함께 적는다."""
    from .grad_short import least
    rest, out, left = {r['요건']: r for r in (then or {}).get('요건별') or []}, {}, gaps(kg, then) if then else {}
    for r in base.get('요건별') or []:
        few = least(r); credit = C._missing_credits(kg, r).get('빠진 과목 학점') or {}; now = _taking(r, rest.get(r['요건']))
        if r['결과'] != '부족' and not few: continue
        name = lambda x: x + ('(%s)' % ', '.join(['%s학점' % G._num(credit[x])] * (x in credit) + ['지금 듣는 중'] * (x in now)) if x in credit or x in now else '')
        out[r['요건']] = _FREE_ONLY % (few, few) if few else ', '.join(name(x) for x in r['빠진 과목']) + ' 빠짐' if r.get('빠진 과목') \
            else ', '.join(r['빠진 영역']) + ' 영역 빠짐' if r.get('빠진 영역') else '%s학점 부족' % G._num(r['부족']) if r.get('부족') else re.sub(r'\s*이수$', '', str(r.get('기준') or '')) + ' 빠짐'
        if then and not (now and r['요건'] in left):   # 이름 옆의 '지금 듣는 중'으로 이미 갈리는 줄은 되풀이하지 않음
            more = left.get(r['요건']) or ('채워짐' if (rest.get(r['요건']) or {}).get('결과') == '충족' else '원문이 정하지 않아 가리지 못함')
            out[r['요건']] += '(지금 듣는 과목을 모두 통과해도 그대로)' if more == out[r['요건']] else '(지금 듣는 과목을 모두 통과하면 %s)' % more
    return out


def spell_out(kg, sel, asked, result, after):
    """[12-27 F551] 졸업까지 무엇이 부족한지를 물었고(고르기의 '물은 것'이 전체의 부족한 것) 그 답이 '졸업 전체' 칸뿐이면, 모자란 요건을 이름만이 아니라 요건마다 무엇이 얼마나 모자란지로 바꾼다.
    다른 칸이 답을 주는 질문(몇 학점·몇 과목·가정)은 그대로 — 서로 겹치는 부족 학점을 더할 거리만 늘어난다."""
    if list(asked or {}) != ['졸업 전체'] or not any(isinstance(o, dict) and o.get('연산') == '부족한 것' and o.get('항목') == '전체' for o in sel.get('물은 것') or []): return
    cell = asked['졸업 전체']
    bare = lambda c: any('(' not in str(x) for x in (c or {}).get('모자란 요건') or [])   # 이름만 있는 요건이 하나라도 있을 때(자유선택만 모자란 줄은 이미 다 적혀 있음)
    if bare(cell): cell['모자란 요건'] = gaps(kg, result, after[0] if after else None)


def _parts(result, engine, left, same=False, kg=None, after=None):
    """[12-25 F178] '남은 학점 얼마야?'·'넘은 건 어디서 넘은 거야?' — 졸업학점을 이루는 세 부분(교양·전공·자유선택)에서 각각 얼마인지. 안쪽 요건(균형교양 등)의 넘은 학점까지 더해 설명하던 것. 세 기준의 합이 졸업학점 기준과 같을 때만."""
    num = lambda v: int((re.search(r'\d+', str(v or '')) or [0])[0]); total = result.get('학점 합계') or {}
    got = {'교양 학점': total.get('교양 인정'), '전공 학점': total.get('전공'), '졸업 잔여학점': total.get('자유선택')}
    extra = sum(max(0, (got[n] or 0) - num((engine.get(n) or {}).get('기준'))) for n in ('교양 학점', '전공 학점')) if got['졸업 잔여학점'] is not None and got['졸업 잔여학점'] < num((engine.get('졸업 잔여학점') or {}).get('기준')) else 0   # [12-28] 넘긴 몫은 잔여학점으로 셈
    if extra: got['졸업 잔여학점'] += extra
    if any(n not in engine or v is None for n, v in got.items()) or sum(num(engine[n].get('기준')) for n in got) != num(engine['졸업학점'].get('기준')): return {}
    def line(name, have):
        need = num(engine[name].get('기준')); d = have - need
        return '기준 %s학점 | 학생 %s학점 | %s' % (need, G._num(have), '%s학점 부족' % G._num(-d) if d < 0 else '%s학점 넘음%s' % (G._num(d), '(졸업 잔여학점으로 셈)' if extra and name != '졸업 잔여학점' else '') if d else '딱 맞음') + (' (자유선택 %s + 기준을 넘긴 교양·전공 %s)' % (G._num(have - extra), G._num(extra)) if extra and name == '졸업 잔여학점' else '')
    out = {'졸업학점을 이루는 세 부분': {({} if extra else {'졸업 잔여학점': '졸업 잔여학점(자유선택)'}).get(n, n): line(n, v) for n, v in got.items()}}
    more = result.get('모든 요건을 채우는 데 더 들어야 할 학점') or {}; low, alt, short = more.get('최소'), more.get('넘긴 학점이 잔여학점에 들어간다면'), engine['졸업학점'].get('부족') or 0
    if left and low and low != short:
        out['모든 요건을 채우려면 더 들어야 하는 최소 학점'] = '%s학점(졸업학점 부족 %s학점보다 큼 — 요건마다 따로 채워야 하기 때문)%s' % (low, short, ' | 기준을 넘긴 교양·전공 학점이 졸업 잔여학점에 들어간다면 %s학점(들어가는지는 원문이 정하지 않음)' % alt if alt not in (None, low) else '')
    elif same and low and low == short: out['모든 요건을 채우려면 더 들어야 하는 최소 학점'] = '%s학점 — 졸업학점 부족 %s학점과 같음(빠진 과목·영역도 이 학점 안에서 채울 수 있음)' % (low, short)
    if left and after and kg:   # [12-26 F381 보탬] 수강 중인 학생에게 지금 기준만 주어 '통과하면 2학점만 부족'으로 읽힘
        from . import grad_sums as GSU
        got = GSU.remain(kg, after[0])
        if got:
            low2, alt2, zero = got; n = lambda v: '%s학점' % G._num(v)
            out['지금 듣는 과목을 모두 통과하면 그 뒤에 더 들어야 하는 최소 학점'] = (n(low2) + ('(기준을 넘긴 교양·전공 학점이 졸업 잔여학점에 들어간다면 %s — 들어가는지는 원문이 정하지 않음)' % n(alt2) if alt2 != low2 else '') if low2 else '0학점 — 확인한 요건의 학점은 모두 채워짐') + (' + 0학점 필수 과목 %s' % '·'.join(zero) if zero else '')
    return out


_IF_CLAUSE = re.compile(r'(?<!려)(?<!보)(?<!치)(?<!따지)(?<!계산하)(?<!비교하)(?<!말하)면(?=[\s,])(?!\s*(?:되|돼|된|될|됨|끝|충분|다\s*(?:되|돼|채)|졸업))|(?:이번|다음)\s*학기|통과|끝나|마치')


def _to_go(result, engine, whole):
    """[12-25 F170·F199] 남은 학점을 물은 요건에서 앞으로 더 들어야 하는 학점(그 안의 채우지 못한 요건 때문에 더 들어야 하는 만큼 포함)."""
    lack = engine[whole].get('부족') or 0; least = (result.get('구분마다 더 들어야 하는 최소 학점') or {}).get(whole) or 0
    return '%s학점(남은 학점 전체)' % lack if least <= lack or whole != '교양 학점' else '최소 %s학점 — %s, 그 안의 아직 채워지지 않은 요건을 채울 과목을 들어야 함' % (least, '합계로는 %s학점 부족하지만' % lack if lack else '교양 합계 기준은 이미 채웠지만')   # [12-25 F199]


def focus(kg, sel, state, result, courses, after=None, talk='', spoken='', left=False):
    """→ 물은 항목의 값(dict) 또는 None. after = C.after_pass(...)(성적이 아직 없는 과목을 모두 통과한 엔진 결과·과목) 또는 None."""
    from .grad_short import _row
    judged, out = result.get('결론') != '판정하지 않음', {}
    outside = C.outside_major(kg, courses)
    why = '판정하지 않음(%s) — 기준과 견주지 않음' % '; '.join((result.get('범위') or {}).get('판정하지 않는 이유') or [])
    linked = [kg.courses[x] for x in dict.fromkeys(sel.get('courses') or []) if x in kg.courses]
    if linked and len(linked) <= GR.MAX_COURSES:
        out['과목'] = {}; kept = [id(c) for c in C.counted(courses)]
        grade = lambda c: (c.get('성적') or '').strip().upper()
        def again(c):
            if grade(c) in G.PASS_GRADES: return ' | ' + AGAIN if id(c) not in kept else ''
            done = any(grade(x) in G.PASS_GRADES and x.get('학수번호') == c.get('학수번호') for x in courses)   # [12-25 T2]
            must = C.must_take(kg, c) if judged and not done else ''
            if must and not (c.get('성적') or '').strip(): must = must.replace('이 과목을 이수해야 함(', '이 과목을 이수해야 함 — 지금 듣는 것을 통과하면 이 과목은 채워짐(')   # [12-25 F259] '이번 학기 끝나면 그거 채운 걸로 되나요?'
            return ' | ' + must if must else ''
        for node in linked:
            hit = GR._find(kg, node, courses); right = _as_listed(kg, node, hit, spoken) or _as_filed(kg, node, hit, spoken, (state.get('transcript') or {}).get('department') if isinstance(state, dict) else None, judged)   # [12-26 F548]
            done = any(grade(c) in G.PASS_GRADES for c in hit); when = _offered(node)   # [12-25] 아직 이수하지 않은 과목은 언제 열리는지도
            out['과목'][node['name']] = ' / '.join('%s | %s학기 | %s학점 | 성적표 이수구분 %s' % (_state(c), _term(c), G._num(c.get('학점') or 0), c.get('이수구분')) + again(c) for c in hit) + (' | 편성 ' + when if hit and when and not done else '') + right \
                or '이수 내역에 없음 — 듣지 않음 | 편성표 ' + _catalog(kg, node) + (', 편성 ' + when if when else '') + (' | ' + C.must_take(kg, {'학수번호': node['attrs'].get('code'), '이수구분': node['attrs'].get('classification')}) if judged else '')   # [12-25 P322]
    mine = _unlisted(kg, courses, spoken)   # [12-25 P287] 편성표에 없는 내 과목을 이름으로 물은 것
    if mine and len(mine) + len(out.get('과목') or {}) <= GR.MAX_COURSES:
        for name, hit in mine.items():
            out.setdefault('과목', {})[name] = ' / '.join('%s | %s학기 | %s학점 | 성적표 이수구분 %s' % (_state(c), _term(c), G._num(c.get('학점') or 0), c.get('이수구분')) for c in hit) + ' | %s년 %s 편성표에 없는 과목' % (kg.curriculum['연도'], kg.curriculum['학과'])
    marks = _grades(courses, '%s %s' % (spoken, sel.get('question_resolved') or ''), kg if judged else None)
    marks = {g: v for g, v in marks.items() if not str(v).startswith('없음(0과목)') or str(sel.get('질문 대상') or '') != '규정'} if marks else marks
    if marks: out['성적'] = marks
    picked = set(sel.get('nodes') or [])
    if judged and re.search(r'몇\s*(?:학점|과목|개)|얼마', spoken or '') and not any(set(own) & picked for own in GR.row_ids(kg).values()):   # [12-25 F291] 고르기가 요건을 하나도 잇지 않았는데 질문이 요건 이름을 말함('데이타통신 들으면 전필 몇 학점 돼?')
        from . import general_fix as GX
        picked |= {i for _n, i in GX.said_requirements(kg, spoken)}; ids = GR.row_ids(kg)
        if picked & set(ids.get('전공필수 학점') or []) and re.search(r'몇\s*(?:과목|개)|과목\s*수', spoken): picked |= set(ids.get('전공필수 과목') or [])   # '전필 과목수로는 몇개 들은걸로 쳐'
    on = {n for n, own in GR.row_ids(kg).items() if set(own) & picked}
    if '교양 인정 상한' in on and not re.search(r'교양|상한|인정|[기균확]교|교잔', spoken) and on - {'교양 인정 상한'} <= {'졸업학점', '졸업 잔여학점'} and _whole_left(kg, sel, spoken, left, picked, on - {'교양 인정 상한'}): on -= {'교양 인정 상한'}; picked -= set(GR.row_ids(kg).get('교양 인정 상한') or [])   # [12-26 F416] '(교양 넘친 건 버려져?) 다 채우려면 최소 얼마나 더 들어?' — 앞 질문에서 따라온 상한
    if judged and not out.get('과목') and on <= {'졸업학점', '졸업 잔여학점'} and _whole_left(kg, sel, spoken, left, picked, on): sel['졸업까지 전체'] = not on; picked |= set(GR.row_ids(kg).get('졸업학점') or []); left = True   # [12-26 F381]
    if judged and not out.get('과목') and picked <= set(GR.row_ids(kg).get('졸업학점') or []) and '졸업까지 전체' not in sel and take_what(kg, sel, spoken, result): sel['졸업까지 전체'] = '무엇'; picked |= {kg.by_role('grad_overview'), *(GR.row_ids(kg).get('졸업학점') or [])}; left = True   # [12-26 F547]
    engine = {r['요건']: r for r in result.get('요건별') or []}
    later = {r['요건']: r for r in (after[0].get('요건별') or [])} if after else {}
    rows = {}; R0 = G.Rules(kg); cap_value = kg.nodes[kg.by_role('credit_cap')]['attrs'].get('value') if kg.by_role('credit_cap') else None
    split = [o['세부'] for o in R0.opens(R0.credit_req(R0.a('최소전공 전공선택')), '구성 과목')] if judged else []
    split = split[0] + ' — 원문이 정하지 않아 나눠 세지 않고 둘을 합친 기준으로만 견줌' if split else None
    from .grad_lists import wanted   # [12-27 F552] 빠진 과목의 이름이 답이 되는 질문(부족한 것·충족 여부·과목 목록, 전공필수의 과목 수·이수 여부)에만
    naming = wanted(sel) or any(isinstance(o, dict) and (o.get('연산') in ('부족한 것', '충족 여부', '전체 판정') or o.get('연산') in ('과목 수', '이수 여부') and str(o.get('항목') or '').startswith('전공필수')) for o in sel.get('물은 것') or [])
    doing = lambda n: later.get(n) if naming else None
    def cell(name, took, took_after=None, row=None):
        c = {'지금': _mark(_row(C._missing_credits(kg, {k: v for k, v in row.items() if k not in ('근거', '확정한 것')})), row, doing(name)) if row else '%d과목 %s학점' % (C._count(took), C._credits(took))}
        if not judged: c['판정'] = why
        if _names(took): c['들은 과목'] = _names(took)
        if after:
            c[C.PASS_ALL_KEY] = _after_text(later[name]) if row and name in later else '%d과목 %s학점' % (C._count(took_after), C._credits(took_after))
        if outside and name.startswith('전공'): c[C.OUTSIDE_KEY] = ', '.join('%s %s학점(성적표 %s)' % (x['과목명'], G._num(x.get('학점') or 0), x['성적표']) for x in outside)
        if judged and name in ('졸업학점', '전공 학점'): c['졸업학점에 들어가는 학점'] = '전공은 들은 학점 모두(전공 인정 상한은 원문에 없음), 교양은 %s학점까지, 자유선택은 들은 학점 모두' % cap_value   # [12-25]
        if judged and name == '전공선택 학점' and split: c['최소전공·심화전공 몫'] = split
        if row and '잔여' in name and row.get('부족'): c['앞으로 더 들어야 하는 학점'] = '%s학점("%s"은 요건 이름이지 남은 학점이라는 뜻이 아님)' % (row['부족'], name)   # [12-25] '교양잔여 몇 남았어요'에 이수한 11을 남은 학점이라고 답함
        inner = {n: _mark(_row(C._missing_credits(kg, {k: v for k, v in engine[n].items() if k not in ('근거', '확정한 것')})), engine[n], doing(n)) for n in PARTS.get(name, ()) if judged and n in engine and engine[n]['결과'] != '충족'}   # [12-27 F552]
        if inner: c[OPEN_KEY] = inner
        if judged and row and not inner and row.get('결과') == '충족' and not row.get('부족') and name in ('기초교양 학점', '균형교양 학점', '전공 학점', '전공필수 학점', '전공선택 학점', '교양 잔여학점', '졸업 잔여학점') and re.search(r'비었|비어|비는|부족|모자|남[았은는]|덜\s*(?:들|채)|더\s*(?:들(?!은|었)|채|필요|해야)', spoken):   # [12-25 F271] 잔여학점은 [12-26 F422] '교양 잔여는 얼마나 남았어?'에 넘친 2학점을 남은 학점이라고 답함
            more = [int(m[0]) for m in (re.search(r'\d+', str(row.get(k) or '')) for k in ('학생', '기준')) if m] if '잔여' in name else []; c['앞으로 더 들어야 하는 학점'] = '0학점 — 이미 채움' + ('(기준보다 %d학점 많음)' % (more[0] - more[1]) if len(more) == 2 and more[0] > more[1] else '')
        rows[name] = c
    for name, own in GR.row_ids(kg).items():
        if not set(own) & picked or (judged and name not in engine): continue
        cell(name, C._picked(courses, name), C._picked(after[1], name) if after else None, engine.get(name) if judged else None)
    cap = kg.nodes[kg.by_role('credit_cap')]['attrs'].get('value') if kg.by_role('credit_cap') else None
    over = cap is not None and any(((r.get('학점 합계') or {}).get('교양 이수') or 0) > cap for r in [result] + ([after[0]] if after else [])) and any('교양' in n for n in rows)   # 상한을 넘긴 학생이 교양 요건을 물으면 상한도
    if judged and cap is not None and (kg.by_role('credit_cap') in picked or over) and '교양 인정 상한' not in rows:   # [12-25 P309] 판정 줄이 없는 요건이라 빠지던 것
        plus = _more_said(spoken)   # [12-25 F286] '교양 세 과목 더 들어도 상관없어?'
        def room(r):
            n = (r.get('학점 합계') or {}).get('교양 이수') or 0
            if plus and n <= cap:
                t = n + plus; return '교양 %s학점 이수 | 말한 %s학점을 더하면 %s학점 | %s' % (n, G._num(plus), G._num(t), '상한을 넘지 않아 모두 졸업학점으로 인정' if t <= cap else '상한을 %s학점 넘음 — 넘긴 만큼은 졸업학점에 들어가지 않음. 앞으로 %s학점까지만 인정' % (G._num(t - cap), G._num(cap - n)))
            return '교양 %s학점 이수 | 졸업학점으로 인정 %s학점 | %s' % (n, G._num(min(n, cap)), '상한을 넘긴 %s학점은 졸업학점에 넣지 않음' % G._num(n - cap) if n > cap else (('상관없음 — ' if plus == 0 and re.search(r'상관|괜찮|문제', spoken or '') and cap - n >= 3 else '') + '상한을 넘지 않음 — 앞으로 %s학점까지는 더 들어도 모두 졸업학점으로 인정' if re.search(r'넘|초과|상한|많이|상관', spoken or '') else '상한까지 %s학점 남음') % G._num(cap - n))   # [12-25 F252]
        rows['교양 인정 상한'] = dict({'기준': '교양은 %s학점까지 졸업학점에 인정' % cap, '지금': room(result)}, **({C.PASS_ALL_KEY: room(after[0])} if after else {}))
    if judged and re.search(r'넘|초과|남는', spoken or ''):   # [12-25 F226] '균형 12 넘친 건 어디로 가?'에 교양 42학점 상한 규칙을 끌어와 '졸업학점에 들어가지 않는다'고 함
        tot, rest, num = result.get('학점 합계') or {}, engine.get('교양 잔여학점') or {}, lambda s: int((re.search(r'(\d+)\s*학점', str(s or '')) or [0, 0])[1])
        for name, part in (('기초교양 학점', '기초교양'), ('균형교양 학점', '균형교양')):
            more = (tot.get(part) or 0) - num((engine.get(name) or {}).get('기준'))
            if name in rows and rest and num((engine.get(name) or {}).get('기준')) and more > 0 and cap is not None and (tot.get('교양 이수') or 0) <= cap:
                rows[name]['기준을 넘긴 학점'] = '%s학점 — 없어지지 않고 교양 잔여학점(기준 %s)으로 셈. 지금 교양 잔여학점 %s, %s' % (G._num(more), rest.get('기준'), rest.get('학생'), '부족 %s학점' % G._num(rest['부족']) if rest.get('부족') else rest.get('결과'))
    R = G.Rules(kg)
    areas = [(p, '균형교양 학점', kg.targets(R.a('균형교양'), '구성')) for p in kg.targets(R.a('균형교양'), '구성')] + \
            [(p, '확대교양', kg.targets(R.a('확대교양'), '구성')) for p in kg.targets(R.a('확대교양'), '구성')]
    for p, item, group in areas:
        if p not in picked: continue
        def of(cs):
            got = []
            for c in C._picked(cs, item):
                a = R.course_area.get(c.get('학수번호'))
                if (a if a in group else R.area.get(G._n(G._sub(c.get('이수구분')) or ''))) == p: got.append(c)   # 엔진과 같은 영역 잇기
            return got
        cell(kg.nodes[p]['name'], of(courses), of(after[1]) if after else None)
    if R.a('확대교양') in picked: cell('확대교양', C._picked(courses, '확대교양'), C._picked(after[1], '확대교양') if after else None)
    if judged and '확대교양' in rows and '교양 학점' in engine and '교양 학점' not in rows:   # [12-25 F240]
        rows['확대교양']['확대교양만의 최소 학점'] = '없음 — 교양 학점에 함께 셈. 지금 교양 학점: %s' % ', '.join(str(x) for x in ('기준 %s' % engine['교양 학점'].get('기준'), '학생 %s' % engine['교양 학점'].get('학생'), '부족 %s학점(기초·균형·확대 어느 교양으로든 채움)' % G._num(engine['교양 학점']['부족']) if engine['교양 학점'].get('부족') else '충족'))
    for name in list(rows):   # 따로 고른 요건이면 되풀이하지 않는다
        if OPEN_KEY in rows[name]:
            rows[name][OPEN_KEY] = {k: v for k, v in rows[name][OPEN_KEY].items() if k not in rows}
            if not rows[name][OPEN_KEY]: del rows[name][OPEN_KEY]
    for part, whole in (('교양 잔여학점', '교양 학점'), ('졸업 잔여학점', '졸업학점')) if judged and left else ():   # [12-25 F170] '교양 몇 학점 남아?'를 요건 이름 '교양 잔여학점'으로 이은 것 — 남은 학점 전체를 재는 요건을 앞에
        if part in rows and whole not in rows and whole in engine:
            cell(whole, C._picked(courses, whole), C._picked(after[1], whole) if after else None, engine[whole]); rows = {whole: rows.pop(whole), **rows}
            rows[whole]['앞으로 더 들어야 하는 학점'] = _to_go(result, engine, whole)
    whole = sel.get('남은 전체')   # [12-27 F555] 요건 이름 '교양 잔여학점'에서 되돌린 질문 — 그 줄은 따로 오르지 않으므로 남은 학점 전체를 여기에. 가정이나 이번 학기 뒤를 물은 말이면 지금 값을 앞세우지 않는다
    if judged and whole in rows and whole in engine and '앞으로 더 들어야 하는 학점' not in rows[whole] and not _IF_CLAUSE.search(spoken or '') and not any(any((a.get('가정') or {}).values()) for a in sel.get('물은 것') or [] if isinstance(a, dict)):
        rows[whole]['앞으로 더 들어야 하는 학점'] = _to_go(result, engine, whole) if OPEN_KEY in rows[whole] or engine[whole].get('부족') else '0학점 — 이미 채움'
    if not picked and not out.get('과목'):   # [12-25 T4] 고른 항목·과목이 하나도 없으면 고르기가 '물은 것'에 적은 요건으로
        for ask in sel.get('물은 것') or []:
            name = ask.get('항목') if isinstance(ask, dict) else None
            if name == '전체' and ask.get('연산') in ('학점', '과목 수') and not re.search(r'\d\s*(?:년|학기)', str(sel.get('question_resolved') or '')): name = '졸업학점'   # 때를 숫자로 정한 질문('2025년부터')의 답은 전체 합이 아님
            if not name or name in rows or name in C.EXTRA_ITEMS and name != '확대교양' or (judged and name not in engine and name != '확대교양'): continue
            cell(name, C._picked(courses, name), C._picked(after[1], name) if after else None, engine.get(name) if judged else None)
    if judged and '졸업학점' in engine and '졸업학점' not in rows and len(rows) < GR.MAX_ROWS and not out.get('과목') and re.search(r'(?:총|전체)\s*(?:이수|인정|취득)?\s*학점|졸업\s*학점', spoken):   # [12-25 F267] '그러면 총 학점?' — 질문이 말한 총 학점의 줄이 없었음
        from . import general_fix as GX
        if all(n == '졸업학점' for n, _i in GX.said_requirements(kg, spoken)):
            cell('졸업학점', C._picked(courses, '졸업학점'), C._picked(after[1], '졸업학점') if after else None, engine['졸업학점']); rows = {'졸업학점': rows.pop('졸업학점'), **rows}
    sums = result.get('학점 합계') or {}; cut = (sums.get('교양 이수') or 0) - (sums.get('교양 인정') or 0)
    if judged and cut > 0 and '졸업학점' in rows and sums.get('인정 학점') is not None and re.search(r'(?:총|전체)\s*(?:이수|취득)?\s*학점|(?:이수|취득|들은|딴)\S{0,2}\s*(?:총\s*)?학점|학점\s*(?:총|전부|다\s*합)|몇\s*학점\S{0,2}\s*(?:들었|땄|이수했|취득했)', spoken) and not re.search(r'[1-4]\s*학년|학기|방학|퍼센트|프로(?![그젝])|%|비율|교양|전공|전필|전선|자유|기초|균형|확대|기교|균교|확교|영역', spoken):   # [12-26 F420] '총학점 몇이야?'에 인정 학점(105)만 '총 취득학점'이라고 답함
        rows['졸업학점']['취득한 총학점과 그 가운데 인정되는 학점'] = '취득한 총학점 %s학점, 졸업학점으로 인정되는 것은 %s학점(교양은 %s학점까지만 인정되어 %s학점은 들어가지 않음)' % tuple(G._num(v) for v in (sums['인정 학점'] + cut, sums['인정 학점'], sums['교양 인정'], cut))
    if rows and len(rows) <= GR.MAX_ROWS: out['요건'] = rows
    told = '%s %s' % (spoken, sel.get('question_resolved') or '')
    if judged and (left and '졸업학점' in rows and not re.search(r'교양|전공|전필|전선', spoken) or re.search(r'졸업학점[^.]{0,20}(?:초과|넘)', told) and not re.search(r'상한|42', told) and '부족' not in engine.get('졸업학점', {})): out.update(_parts(result, engine, left, bool(_REALLY.search(spoken)), kg, after))   # [12-25 F178]
    must = judged and not out.get('과목') and sel.get('다시 들을 과목') != '더' and (sel.get('다시 들을 과목') in ('F', '필수') or _TO_RETAKE.search('%s %s' % (spoken, sel.get('question_resolved') or '')))   # [12-25 F180] '재수강해야 되는 과목 있어?' — 이미 다시 들은 기록이 아니라 앞으로 다시 들을 것
    if must:
        ok = {c.get('학수번호') for c in courses if (c.get('성적') or '').strip().upper() in G.PASS_GRADES}; now = {c.get('학수번호') for c in courses if not (c.get('성적') or '').strip()}
        marks = sel.get('다시 들을 성적') or []; said_ = lambda c: not marks or any(c['성적'].strip().upper() == g or len(g) == 1 and c['성적'].strip().upper()[:1] == g for g in marks)
        fail = {c['과목명']: '%s학기 %s%s — %s' % (_term(c), c['성적'], ', 지금 다시 듣는 중' if c.get('학수번호') in now else '', C.must_take(kg, c)) for c in courses if (c.get('성적') or '').strip() and c.get('학수번호') not in ok and said_(c)}
        word = '·'.join(marks) or 'F·W 등'; kept = {id(c) for c in C.counted(courses)}
        passed = [c for c in courses if marks and (c.get('성적') or '').strip().upper() in G.PASS_GRADES and said_(c)]   # [12-26 F446] 'D 받은 거 꼭 다시 들어야 돼?'
        got_ = '·'.join(g for g in marks if g not in ('F', 'W')) or word; must_ = [k for k, v in fail.items() if '이 과목을 이수해야 함' in v]
        if passed: out['%s 성적으로 이수한 과목(다시 이수해야 하는지)' % got_] = {'답': ('이 성적으로 이수한 과목은 학점을 얻어 다시 이수하지 않아도 됨. 그 성적을 받은 과목 가운데 졸업하려면 꼭 다시 이수해야 하는 것은 %s' % ('학점을 얻지 못한 %s' % ', '.join('%s(%s)' % (k, fail[k].split('학기 ')[1].split(' ')[0].rstrip(',')) for k in must_) if must_ else '없음(학점을 얻지 못한 %s은 꼭 그 과목이어야 하는 것이 아님)' % ', '.join(fail))) if fail else '꼭 다시 이수해야 하는 과목은 없음 — 학점을 얻은 과목이라 이수한 것으로 셈', '과목': {'%s(%s학기 %s)' % (c['과목명'], _term(c), c['성적']): '학점을 얻어 이수함' if id(c) in kept else '그 뒤에 다시 이수해 이 기록은 지워지고 뒤 기록으로 이수함' for c in passed[:MAX_LIST]}}
        if fail and sel.get('다시 들을 과목'): need = [k for k, v in fail.items() if '이 과목을 이수해야 함' in v]; out['%s을 받고 아직 학점을 얻지 못한 과목' % word if word != 'F' else 'F를 받고 아직 학점을 얻지 못한 과목'] = '%d과목: %s | 그 가운데 졸업하려면 반드시 그 과목을 이수해야 하는 것: %s' % (len(fail), ', '.join(fail), ', '.join(need) or '없음')
        if fail or not passed: out['학점을 얻지 못한 채 남은 과목(졸업하려면 다시 이수해야 하는지)'] = fail or '없음 — %s을 받고 아직 학점을 얻지 못한 과목이 없음' % word
    twice = C.retaken(courses) if not must and not out.get('과목') and not _AGAIN_MAY.search(spoken) and _AGAIN_SAID.search('%s %s' % (spoken, sel.get('question_resolved') or '')) else []   # [12-25 F172] '재수강 전 성적은 뭐였지?'
    if twice and len(twice) <= GR.MAX_COURSES:
        def record(name):
            hit = [c for c in courses if c.get('과목명') == name]; kept = {id(c) for c in C.counted(courses)}
            return ' → '.join('%s학기 %s(%s)' % (_term(c), c.get('성적') or '성적 없음', '이 기록으로 인정' if id(c) in kept else '지워짐') for c in hit)
        out['다시 이수한 과목의 앞뒤 기록'] = {n: record(n) for n in twice}
    if not twice and not must and not out.get('과목') and _DID_AGAIN.search(spoken) and not _AGAIN_MAY.search(spoken) and not re.search(r'(?:들|했|이수했|수강했)\S{0,2}(?:다면|으면|면)', spoken):   # [12-25 F289] '재수강한 과목 있어?'에 학기마다 이수한 심층상담을 재수강으로 답함
        had = {c.get('학수번호') for c in courses if (c.get('성적') or '').strip()}; now = [c.get('과목명') for c in courses if not (c.get('성적') or '').strip() and c.get('학수번호') in had and c.get('학점')]; many = {}
        for c in [*C.counted(courses), *(c for c in courses if not (c.get('성적') or '').strip())]:
            if not c.get('학점'): many[c.get('과목명')] = many.get(c.get('과목명'), 0) + 1
        many = {k: v for k, v in many.items() if v > 1}
        out['다시 이수한(재수강한) 과목'] = dict({'답': '없음 — 같은 과목을 다시 이수해 앞 기록을 대신한 것이 없음'}, **({'지금 다시 듣는 중': ', '.join(now)} if now else {}), **({'재수강으로 세지 않은 것': ', '.join('%s %d번(0학점 과목을 여러 학기에 듣는 것이라 앞 기록을 대신하지 않음)' % x for x in many.items())} if many else {}))
    free = _exempt(kg, picked, result) if judged else None
    if free: out['면제받으면'] = free
    if kg.by_role('grad_overview') in picked:
        out['졸업 전체'] = {'지금 결론': result.get('결론') if judged else why}
        if judged: out['졸업 전체'].update(_open(result))
        if judged and after:
            out['졸업 전체'][C.PASS_ALL_KEY] = dict({'결론': after[0].get('결론')}, **_open(after[0]))
    if judged:
        done, sup = [], []
        for ask in sel.get('물은 것') or []:
            if isinstance(ask, dict): ask = _with_before(kg, _said_part(ask, '%s %s' % (sel.get('question_resolved') or '', spoken or '')), sel, spoken)   # [12-25 F231]
            a = ask.get('가정') if isinstance(ask, dict) else None
            if ask.get('연산') != '가정' or not a or not any(a.get(k) for k in ('더할 과목', '뺄 과목', '학점')) or a in done: continue
            done.append(a); got = _suppose(kg, state, result, courses, ask, talk, bool(_USE.search(spoken)))
            if got: sup.append(got)
        if len(done) > 1:   # [12-24 확인 성적표계산 3-3] 한 질문의 가정이 둘로 나뉘면('졸업논문 통과하고 심층상담 들으면') 함께 넣은 값도
            both = {k: [x for a in done for x in a.get(k) or []] for k in ('더할 과목', '뺄 과목', '학점')}
            got = _suppose(kg, state, result, courses, {'연산': '가정', '가정': both}, talk)
            if got: sup.append(dict({'위의 가정을 모두 함께': True}, **got))
        took = [] if sup or done else _if_took(kg, sel, spoken)
        if took:
            got = _suppose(kg, state, result, courses, {'연산': '가정', '가정': {'더할 과목': took}}, talk)
            if got: sup.append(got)
        if sup: out['가정한 결과'] = sup
    return out or None
