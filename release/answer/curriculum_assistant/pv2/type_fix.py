"""[12-29] 처음 보는 질문에서 틀린 유형(P413~P422). early: 학번 칸(확정 전) / pick: 고르기 해석 뒤 / write: 작성 입력. 조건이 분명한 턴만 다루고, 아니면 받은 그대로 돌려준다."""
import copy, re
from decimal import Decimal

from . import general_fix as GX, grad_judge as G, link_fix as LF, said_courses as SC
from . import grad_lists as GL
from .grad_context import OWN, BOTH, TARGET_KEY
from .grad_lists import MIXED

_flat = LF._flat
_n = lambda v: '%g' % float(v)
_ANS = '"계산"의 답을 첫 문장의 결론으로 쓴다'
_NUMS = {'한': 1, '하나': 1, '두': 2, '둘': 2, '세': 3, '셋': 3, '네': 4, '넷': 4}


def _josa(w, a, b): c = ord(str(w)[-1]); return w + (a if 0xAC00 <= c <= 0xD7A3 and (c - 0xAC00) % 28 else b)


# ── 고르기 앞: 말로 적은 성적 ──
_PLUS = re.compile(r'(?<![가-힣A-Za-z])(에이|비|씨|디|[ABCDabcd])\s*(쁠|뿔|플러스|플(?!러))')
def grades(q):
    """'에이쁠 받은 과목만'을 A학점으로 읽던 것 — 성적을 부르는 말을 원문 표기(A+)로. 성적 이야기일 때만."""
    if not isinstance(q, str) or len(q) > 10 and not re.search(r'받|맞|뜬|떴|나온|나왔|과목|학점|성적|개|몇|뭐', q): return q
    q = re.sub(r'(?<![가-힣A-Za-z])(에이|비|씨|디)\s*(?:제로|영)(?![가-힣]{3})', lambda m: {'에이': 'A', '비': 'B', '씨': 'C', '디': 'D'}[m[1]] + '0', q)
    return _PLUS.sub(lambda m: {'에이': 'A', '비': 'B', '씨': 'C', '디': 'D'}.get(m[1], m[1].upper()) + '+', q)


# ── 확정 전: 학번 ──
_MY_YEAR = re.compile(r'(?<![가-힣])(?:내|제|원래|본래|본인)\s*(?:학번|기준|교육\s*과정)')
_KIN = r'(?:사촌\s*)?(?:형|누나|언니|오빠|동생|친구|선배|후배|동기|삼촌|이모|사촌)'
_YEAR = re.compile(r'(?<!\d)(?:20)?(\d\d)\s*학번')
def _early(kg, sel, state, q, said, cohort):
    """'(18학번인데 …) 전공 60 들었거든 26학번 기준으로 치면' → '내 학번걸로 하면': 기준으로 부른 26을 학생의 학번으로 적던 것. 그리고 앞 질문에서 말한 다른 사람의 학번을 짧은 질문이 이어 받지 못한 것."""
    if sel.get('route') in ('SERVICE', 'GUARD', 'OUT_OF_SCOPE'): return
    slots, own, now = sel.setdefault('slots', {}), (state or {}).get('admission_year'), kg.curriculum['연도']
    def put(year, quote, who, turn):
        slots.update(admission_year=year, student_type=cohort(kg, year)); slots.pop('curriculum_year', None)
        if slots['student_type'] is None: slots.pop('student_type')
        sel.setdefault('slot_quotes', {})['admission_year'] = [{'name': 'admission_year', 'value': year, 'quote': quote, '출처': '대화 상태'}]
        sel['active_student_condition'] = {'대상': who, '조건 성격': '진술', '학생 유형': kg.name(slots['student_type']) if slots.get('student_type') else None, '입학연도': year, '사용자 원문': quote, '사용자 턴': [turn]}
    if type(own) is int and own < now and re.search(r'(?:20)?26\s*(?:학번|년도?|학년도)?\s*(?:교육\s*과정\s*)?(?:기준|요건|걸로|거로)', q) and re.search(r'모자|부족|남[았은는]|얼마|몇|충족|졸업', q) and not re.search(r'바꾸|바꿔|적용|선택|갈아', q): sel['본인은 다른 학번'] = own
    if type(own) is int and own < now and slots.get('admission_year') == now and (SC.asks_current(said) or _MY_YEAR.search(q)) and not re.search(r'신입생|(?:나|저|제가|내가)\S{0,2}\s*(?:20)?26\s*학번', q):
        put(own, state.get('quote') or '', '본인', state.get('quote_turn') or 1); sel['학번을 본인 것으로'] = own; sel['student_condition_records'] = []
        if _MY_YEAR.search(q): sel['question_resolved'] = '%s — 내 학번(%d학번)에 적용되는 기준으로 앞 질문(%s)에 답해 달라는 말이다' % (q.strip(), own, str(said[-2]).strip() if len(said) > 1 else '')
        return
    if type(own) is int and own < now and len(said) > 1 and _MY_YEAR.search(q) and len(_flat(q)) <= 16: sel['question_resolved'] = '%s — 내 학번(%d학번)에 적용되는 기준으로 앞 질문(%s)에 답해 달라는 말이다' % (q.strip(), own, str(said[-2]).strip()); return   # 학번은 맞게 읽었는데 풀이가 '2026 기준 대비'로 남던 것
    if len(said) > 1 and re.fullmatch(r'(?:그럼|그러면|그리고|아)?(?:20)?\d\d학번은\S{0,3}', _flat(q)):   # '(동생 21학번, 전공선택은?) 그럼 26학번은?' — 처음에 물은 교양으로 돌아감
        prev, read = str(said[-2]), str(sel.get('question_resolved') or ''); kind = next((k for k, p in (('전공필수', r'전공\s*필수|전필'), ('전공선택', r'전공\s*선택|전선'), ('교양', r'(?<!기초)(?<!균형)(?<!확대)교양'), ('전공', r'전공')) if re.search(p, prev)), None)
        table = GX.requirement_table(kg); rid = kind and (table.get(kind) or table.get(kind + ' 학점'))
        if rid and len(_flat(prev)) <= 16 and kind not in _flat(read): sel['question_resolved'] = '%s — 앞 질문(%s)과 같은 것, 곧 %s을 몇 학점 이수해야 하는지 이 학번에 대해 묻는다' % (q.strip(), prev.strip(), kind); sel['nodes'] = [rid] + [n for n in sel.get('nodes') or [] if n not in table.values()]
    if len(said) > 1 and slots.get('admission_year') is None and not own and len(_flat(q)) <= 24 and not _YEAR.search(q) and not re.search(r'신입|(?<![가-힣])(?:나|저|난|전|내|제|우리|저희)(?:는|은|도|가|한테)?(?![가-힣])|26|요즘|지금|단일', q) and re.search(r'몇\s*학점|들어야|이수해야|필수|채워야|면제|해야', q):
        prev = str(said[-2]); ys = set(_YEAR.findall(prev))
        if len(ys) == 1 and re.search(_KIN, prev):
            y = int(next(iter(ys))); y += 2000 if y < 50 else 1900
            if y < now: put(y, _YEAR.search(prev)[0], '타인', len(said) - 1); sel['앞 질문의 학번을 이음'] = y; sel['question_resolved'] = '%s — 앞 질문에서 말한 %d학번 학생에게 적용되는 기준을 묻는다' % (q.strip(), y)


# ── 고르기 해석 뒤 ──
_TOOK = re.compile(r'(?:들은|들었던|이수한|수강한|딴)\s*(?:거|것|건|게|과목|수업|리스트|목록|애들)')
_ROAD = re.compile(r'이수\s*체계도|로드맵')
_ABIL = ('전공기초', '주체적창의력', '팀워크', '문제해결', '연구')
_OTHER_ROLE = re.compile(r'(?:부|복수|연계|융합|이중|다)\s*전공|복전|부전(?!공)')
_BACK_HOME = re.compile(r'단일|일반\s*학생|안\s*(?:하|할)|아니(?:면|라)|말고|그만|취소|포기|컴공(?:생|\s*학생)(?:은|이)|컴공(?:에서|에선|은|이)|우리')


def _pick(kg, sel, q, said, answers, transcript):
    q = str(q or ''); route = sel.get('route'); read = str(sel.get('question_resolved') or '')
    if route in ('GUARD', 'SERVICE', 'OUT_OF_SCOPE'): return
    before = [str(x) for x in (said or [])[:-1]]
    # 앞 질문이 다른 전공유형 학생의 이야기(답이 범위 밖 안내)였고 이번 말이 그 학생의 요건을 이어 물음
    if before and answers and re.search(r'안내하지\s*않|안내할\s*수\s*없|안내\s*(?:대상|범위)', str(answers[-1])) and (_OTHER_ROLE.search(before[-1]) or re.search(r'(?<![가-힣])(?:저는|나는|전|난|제가|나|저)\s*(?!컴)[가-힣]{1,8}(?:학?과|학부)(?:인데|이고|생|이에요|예요|임)', before[-1])) and not _OTHER_ROLE.search(q) and not _BACK_HOME.search(q) \
            and re.search(r'필수|들어야|이수해야|채워야|필요|해야|맞나|맞아|맞죠|^\s*(?:그럼|그러면|그래서)?\s*(?:총|다\s*해서|전부|모두)?\s*몇\s*(?:학점|과목)', q) and sel.get(TARGET_KEY) != OWN and len(_flat(q)) <= 30:
        types = [i for i, n in kg.nodes.items() if n['kind'] == '전공유형' and not kg.applies(i)]
        sel['other_type'] = {'원래 처리': route, '전공유형': [kg.nodes[i]['name'] for i in types[:1]], '앞 질문에서 이음': True}; sel['route'] = 'OUT_OF_SCOPE'
        sel['question_resolved'] = '%s — 앞 질문에서 말한 학생(%s)에게 필요한 것인지 이어서 묻는다' % (q.strip(), before[-1].strip()); return
    if transcript:
        named = GX._courses_in(kg, q)
        if route == 'CLARIFY' and not any(sel.get(k) for k in ('nodes', 'courses', 'cypher')) and _own(sel) and _ONE_MORE.search(q) and not named:   # '교양 하나만 더 들어도 되나?' — 본인 졸업요건과 견주면 되는데 되물음
            sel['route'] = 'LOOKUP'; sel['nodes'] = ['R.GRAD.TOTAL']
        if sel.get(TARGET_KEY) == '규정' and route == 'LOOKUP' and re.search(r'(?<![가-힣])(?:저|나|내|제|난|전|저는|나는|제가|내가)(?![가-힣])[^?.!]{0,14}(?:채워진|채웠|채운|찬\s*거|찼)', q): sel[TARGET_KEY] = OWN; sel['대상을 본인 기록으로'] = True   # '졸업 잔여학점 18은 저 어떻게 채워진 거예요?'
        if sel.get(TARGET_KEY) == '규정' and _TOOK.search(q) and not named and re.search(r'교양|전공|전필|전선|균교|기교|자유\s*선택|과목', q) and not re.search(r'들을|인정|친구|선배|후배|동기|다른\s*(?:과|학과)|아닌|어떻게|뜻|[1-4]\s*학년', q) and re.search(r'리스트|목록|뭐|알려|보여|뽑|정리|적어|몇', q) and sel.get('list_courses'):   # '확대교양 들은거 리스트좀'
            name = next((k + ' 학점' if '교양' in k or '전공' in k else k for k in ('확대교양', '균형교양', '기초교양', '전공필수', '전공선택') if k in _flat(q)), None) or next((v for k, v in (('전필', '전공필수 학점'), ('전선', '전공선택 학점'), ('균교', '균형교양 학점'), ('기교', '기초교양 학점'), ('교양', '교양 학점'), ('전공', '전공 학점')) if k in _flat(q)), None)
            if name:
                sel[TARGET_KEY] = OWN; sel['대상을 본인 기록으로'] = True; sel['물은 것'] = [{'연산': '과목 목록', '항목': '확대교양' if name.startswith('확대') else name, '과목 언급': None, '가정': None}]; sel['들은 과목 목록'] = name.split()[0]
                sel.update(question_resolved='이수 내역에서 %s으로 이수한 과목의 목록을 알려 달라는 질문이다' % name.split()[0], list_courses=False, course_list_scope='해당없음', cypher=None, cypher_meaning=None); return
        if '※' in q and sel.get(TARGET_KEY) in (OWN, BOTH) and not sel.get('cypher') and not named and re.search(r'들은|들었|이수|안\s*들', q):   # '※ 붙은 과목 중 나 들은 거'
            sel.update(cypher="MATCH (c:과목) WHERE '※' IN c.표시 RETURN c", cypher_meaning='전공 편성표에 ※ 표시가 붙은 과목', list_courses=True, course_list_scope='일부'); sel['표시된 과목 조회'] = True
    m = re.search(r'\s*([가-힣A-Za-z0-9Ⅰ-Ⅻ]{2,20})(?:을|를)\s*(?:제외한|뺀)(?:\s*나머지(?:를)?)?', read); t = re.search(r'([12])\s*학기', q); gone = next((c for c in kg.courses.values() if m and c['name'] == m[1]), None)
    if gone and t and m[1] not in _flat(q) and t[1] not in re.findall(r'\d', str(gone['attrs'].get('term'))): sel['question_resolved'] = read[:m.start()] + read[m.end():]; read = sel['question_resolved']   # '2학기껀'에 1학기 과목을 뺀다는 앞 질문의 조건이 남음
    cy = str(sel.get('cypher') or '')
    if '전공능력' in cy and '로드맵' not in cy and '편성' not in cy and (_ROAD.search(q) or _ROAD.search(read) and before and len(_flat(q)) <= 14 and _ROAD.search(before[-1])) and not re.search(r'부\s*전공능력|\[부\]|\[주\]', q):   # 이수체계도(15쪽)의 열을 물었는데 편성표의 주·부 전공능력으로 조회
        hit = [a for a in _ABIL if a in _flat(q)] or [a for a in _ABIL if "'%s'" % a in cy]
        if len(set(hit)) == 1:
            sel['바꾼 조회'] = cy; sel.update(cypher="MATCH (c:과목) WHERE c.로드맵배치전공능력 = '%s능력' RETURN c" % hit[0] if hit[0] != '주체적창의력' else "MATCH (c:과목) WHERE c.로드맵배치전공능력 = '주체적창의력' RETURN c", cypher_meaning='이수체계도(15쪽 교육과정 로드맵)에서 %s 열에 배치된 전공 과목' % (hit[0] + ('' if hit[0] == '주체적창의력' else '능력')))


# ── 작성 입력 ──
def _own(sel): return sel.get(TARGET_KEY) in (OWN, BOTH)


def _again(kg, judged, adds=(), passing=False):
    """같은 이수 내역에 학점을 더하거나(이수구분, 학점) 지금 듣는 과목을 모두 통과했다고 보고 다시 판정한 요건별 줄."""
    result, courses = judged
    cs = [dict(c, 성적='P') if passing and not (c.get('성적') or '').strip() else c for c in courses]
    cs += [{'년도': None, '학기': None, '이수구분': k, '학수번호': '(가정)%d' % i, '과목명': '(가정) ' + k, '학점': v, '성적': 'P'} for i, (k, v) in enumerate(adds)]
    return G.judge(kg, {'department': None, 'admission_year': (result.get('범위') or {}).get('입학연도'), 'courses': cs, 'wagle_summary': {}})


_BIG = ('졸업학점', '교양 학점', '전공 학점', '전공필수 학점', '전공필수 과목', '전공선택 학점', '기초교양 학점', '균형교양 학점', '균형교양 영역', '교양 잔여학점', '졸업 잔여학점')
def _lacks(result):
    out = []
    for r in result.get('요건별') or []:
        if r.get('결과') != '부족': continue
        out.append('%s %s' % (r['요건'], '%s학점 모자람' % _n(r['부족']) if r.get('부족') else ', '.join(r.get('빠진 과목') or r.get('빠진 영역') or []) + ' 빠짐'))
    return out


def _total(result): return next((r for r in result.get('요건별') or [] if r['요건'] == '졸업학점'), {})
def _ge_room(kg, result): return max(0, float(kg.nodes[kg.by_role('credit_cap')]['attrs']['value']) - float(result['학점 합계']['교양 이수']))


_PASS = re.compile(r'(?:이번\s*학기|지금\s*(?:듣|수강|하는)|듣고\s*있는|듣는\s*(?:거|것|과목|중)|수강\s*중)[^?.!]{0,24}?(?:다|모두|전부|까지|포함|합치|합쳐|통과|패스|따면|들으면|끝나면|넣)')
def _on_pass(said):
    """앞 대화가 '이번 학기 과목까지 모두 통과하면'을 바탕으로 이어지고 있는가(최근 두 질문)."""
    for t in reversed([str(x) for x in said[:-1]][-2:]):
        if _PASS.search(t): return True
        if re.search(r'지금\s*(?:까지|기준|은)|현재|빼고|말고', t): return False
    return False


_MORE_ASK = re.compile(r'(?:뭘|뭐|무엇|무얼|얼마나|얼마|몇\s*학점|몇\s*과목)\S{0,2}\s*(?:를|을)?\s*(?:더|남|모자|부족|들어야|필요)|(?:남은|모자란|부족한)\s*(?:거|것|건|게|학점)')
def _after_pass(kg, user, sel, said, judged):
    """'(이번 학기 듣는 거 다 통과하면 130 돼?) 그럼 뭘 더 들어야 해?' — 앞의 가정이 풀려 지금 값으로 답함."""
    q = str(said[-1])
    if not _own(sel) or not _on_pass(said) or not _MORE_ASK.search(q) or re.search(r'지금|현재|이번\s*학기|교양|전공|전필|전선|자유|균형|기초|확대|[1-4]\s*학년|거기|배정|표', q) or len(_flat(q)) > 24: return user
    then = _again(kg, judged, passing=True); lack, now = _lacks(then), _lacks(judged[0]); left = _total(then).get('부족') or 0
    if then.get('결론') == '판정하지 않음' or lack == now: return user
    how = ''
    if left and [x for x in lack if not x.startswith(('졸업학점', '졸업 잔여학점'))] == []:
        room = _ge_room(kg, then); how = '. 이 %s학점은 자유선택이나 전공 과목으로 채우면 됨%s' % (_n(left), '(교양은 42학점까지 인정되므로 %s학점까지만)' % _n(room) if room < left else '(교양 과목으로도 됨)')
    row = {'계산': '지금 듣는 과목을 모두 통과한 뒤에 더 채워야 하는 것(앞 질문의 가정을 이음)', '답': '더 채울 것 없음 — 확인한 요건은 모두 채움' if not lack else '졸업학점은 %s — 모자란 요건: %s%s' % ('%s학점 더 필요' % _n(left) if left else '채움', ', '.join(lack), how), '참고(지금 듣는 과목을 빼면)': '졸업학점 %s학점 모자람' % _n(_total(judged[0]).get('부족') or 0)}
    if how: sel['넘긴 학점으로 셈'] = True
    return LF._row(user, row, '%s — 앞 질문처럼 지금 듣는 과목을 모두 통과한다고 보고 더 채워야 하는 것을 묻는다. %s' % (q.strip(), _ANS))


_ONE_MORE = re.compile(r'(전공\s*선택|전선|전공|교양|자유\s*선택|자선)\s*(?:과목\s*)?(하나|한|둘|두|셋|세|[1-4])\s*(?:과목|개)?\s*(?:만|정도)?\s*(?:더\s*)?(?:만\s*)?(?:들|듣|이수|추가|하(?=[면고])|넣|채우|신청)')
def _one_more(kg, user, sel, said, judged):
    """'전공 하나 더 듣는 걸로도 되나요?' — 과목 이름 없이 구분과 개수만 말한 가정. 3학점 과목으로 보고 다시 판정한다."""
    q = str(said[-1]); m = _ONE_MORE.search(q)
    if not m or not _own(sel) or GX._courses_in(kg, q) or not re.search(r'되|돼|채워|충족|졸업|끝|몇|얼마|면\s*(?:요)?\s*[?？.]*\s*$', q[m.end():]) or re.search(r'필수|전필', q): return user
    n = _NUMS.get(m[2]) or int(m[2]); kind = '교양' if '교양' in m[1] else '자유선택' if '자' in m[1] else '전공'; base = _on_pass(said) or bool(_PASS.search(q))
    then = _again(kg, judged, passing=base); after = _again(kg, judged, [({'전공': '전공선택', '교양': '확대교양', '자유선택': '자유선택'}[kind], 3 * n)], passing=base)
    if after.get('결론') == '판정하지 않음': return user
    lack = _lacks(after); a, b = _total(then), _total(after)
    row = {'계산': '%s%s %d과목(3학점짜리로 보면 %d학점)을 더 들었을 때' % ('지금 듣는 과목을 모두 통과하고(앞 질문의 가정을 이음) ' if base else '', kind, n, 3 * n),
           '답': ('됨 — 확인한 요건을 모두 채움(졸업 확정은 아님)' if not lack else '아직 모자람 — 남는 것: ' + ', '.join(lack)) + '. 졸업학점은 %s → %s' % (a.get('학생'), b.get('학생')) + ('(기준 %s)' % b.get('기준')), '과목이 3학점이 아니면': '학점만큼 달라짐'}
    if after.get('넘긴 학점으로 채운 잔여학점'): sel['넘긴 학점으로 셈'] = True
    left = next((x for x in after.get('요건별') or [] if x.get('요건') == '졸업 잔여학점'), None); asked = user.get('물은 항목')
    if left and left.get('결과') == '충족':      # 지금 값('자유선택 15 | 부족')을 옮겨 '여전히 부족'이라고 하던 것
        row['그때의 졸업 잔여학점'] = '충족 — ' + str(left.get('학생'))
        if isinstance(asked, dict) and isinstance(asked.get('요건'), dict): user = dict(user, **{'물은 항목': dict(asked, 요건={k: v for k, v in asked['요건'].items() if k != '졸업 잔여학점'})})
    return LF._row({k: ([] if k == '계산' else v) for k, v in user.items()}, row, '%s — %s' % (q.strip(), _ANS))


def _with_both(kg, user, sel, said, judged):
    """'(필라테스까지 넣으면 균형교양 다 차?) 총 학점은요?' — 가정한 값과 지금 값이 함께 있는데 지금 값만 답함."""
    q = str(said[-1]); got = (user.get('물은 항목') or {}).get('가정한 결과') if isinstance(user.get('물은 항목'), dict) else None
    if len(said) < 2 or not re.fullmatch(r'(?:그럼|그러면|근데)?(?:총|전체|졸업|인정)?학점(?:은|도|이)?(?:그럼|그러면|요|어떻게|몇|얼마|어케|돼|되|나|야|이야|가|까지)*[?？.~]*', _flat(q)): return user
    if not got:   # 앞 질문의 가정을 고르기가 잇지 못함
        prev = str(said[-2]); names = SC.supposed(kg, prev, [])
        cs = [next((c['attrs'] for c in kg.courses.values() if c['attrs'].get('name_printed') == n), None) for n in names]
        if not names or not all(cs) or any(str(c.get('과목명')) in names for c in judged[1]): return user
        adds = [(str(c.get('classification') or ''), float(c.get('credits') or 0)) for c in cs]
        a, b = _total(_again(kg, judged)), _total(_again(kg, judged, adds))
        if not all(k for k, _ in adds) or not a or not b or a.get('학생') is None: return user
        what = ', '.join(names); return LF._row({k: v for k, v in user.items() if k != '물은 항목'}, {'계산': '%s까지 넣은 총 인정 학점' % what, '답': '%s까지 넣으면 %s학점, 지금은 %s학점(졸업 기준 %s)' % (what, str(b['학생']).replace('학점', ''), str(a['학생']).replace('학점', ''), b.get('기준'))}, '%s — 앞 질문처럼 %s까지 넣었을 때의 총 인정 학점을 묻는다. "계산"의 값을 쓴다' % (q.strip(), what))
    if len(got) != 1: return user
    m = re.search(r'지금 ([\d.]+)학점.*?가정하면 ([\d.]+)학점(?:\(([^)]*)\))?', str((got[0].get('바뀌는 요건') or {}).get('졸업학점') if isinstance(got[0].get('바뀌는 요건'), dict) else ''))
    if not m: return user
    names = ', '.join(str(x).split(':')[0] for x in got[0].get('가정') or [])
    return LF._row(user, {'계산': '%s까지 넣은 총 인정 학점' % names, '답': '%s까지 넣으면 %s학점(%s), 성적표만으로는 %s학점' % (names, m[2], m[3] or '', m[1])}, '%s — 앞 질문처럼 %s까지 넣었을 때의 총 인정 학점을 묻는다. "계산"의 두 값을 모두 쓴다' % (q.strip(), names))


def _any_area(kg, user, sel, said, judged):
    """'(교양이 6학점 부족) 꼭 들어야 하는 영역이 남아 있나요, 아무거나 들어도 되나요?' — 영역을 다 채웠는데 확대교양만 된다고 답함."""
    q = str(said[-1])
    if not re.search(r'아무\s*거나|아무\s*과목|꼭\s*들어야\s*(?:하는|되는)\s*(?:영역|게|거|것)|정해진\s*(?:영역|과목)|상관\s*없', q) or not re.search(r'교양|영역', ' '.join(map(str, said[-2:]))) or re.search(r'전공|전필|전선|자유|확대|균형|기초|균교|기교', q): return user
    rows = {r['요건']: r for r in judged[0].get('요건별') or []}; ge = rows.get('교양 학점') or {}
    miss = ['%s(%s)' % (k, ', '.join(rows[k].get('빠진 영역') or []) or rows[k].get('기준')) for k in ('미래설계', 'AI융합기초', '열린사고와표현', '글로벌의사소통', '균형교양 영역') if (rows.get(k) or {}).get('결과') == '부족']
    if judged[0].get('결론') == '판정하지 않음' or not ge: return user
    left = ge.get('부족') or 0
    text = '꼭 들어야 하는 영역이 남아 있음 — %s. 이것을 채운 뒤의 나머지는 기초교양·균형교양·확대교양 어느 것이나 됨' % ', '.join(miss) if miss else '꼭 들어야 하는 영역은 남아 있지 않음 — %s' % ('남은 교양 %s학점은 기초교양·균형교양·확대교양 어느 과목으로나 채울 수 있음' % _n(left) if left else '교양 학점도 이미 모두 채움')
    return LF._row({k: v for k, v in user.items() if k not in ('계산', '근거', '관계')}, {'계산': '교양에서 꼭 들어야 하는 영역이 남아 있는지', '답': text}, '%s — 남은 교양 학점을 특정 영역으로 채워야 하는지 묻는다. %s' % (q.strip(), _ANS))


def _as_credits(kg, user, sel, said, judged):
    """'(총 몇 과목 더?) 학점으로 치면요?' — 바로 앞에서 센 남은 과목의 최소 학점."""
    q = _flat(said[-1])
    if len(said) < 2 or not re.fullmatch(r'(?:그럼|그러면|그거)?학점으로(?:치면|는|하면|따지면|환산하면|계산하면|보면)?(?:요|몇|얼마|는요)?\S{0,8}[?？.~]*', q) or not re.search(r'몇\s*(?:과목|개)', str(said[-2])): return user
    rows = [r for r in judged[0].get('요건별') or [] if r.get('결과') == '부족']; more = {}; area = [a for r in rows if r['요건'] == '균형교양 영역' for a in r.get('빠진 영역') or []]
    if any(r.get('부족') for r in rows): return user   # 모자란 학점이 따로 있으면 엔진이 셈한 값으로 답한다
    gone = [c for r in rows for c in r.get('빠진 과목') or []]; by = {c['name']: c for c in kg.courses.values()}
    for x in gone:
        name = re.sub(r'\([^()]*학점\)$', '', str(x)); c = by.get(name)
        if not c: return user
        more[name] = '%s학점' % _n(c['attrs'].get('credits'))
    low = 0
    for a in area:
        cr = [float(c['attrs']['credits']) for c in kg.courses.values() if c['attrs'].get('classification') == '균형교양' and _flat(re.sub(r'[·ㆍ・]', '', str(c['attrs'].get('area')))) == _flat(re.sub(r'[·ㆍ・]', '', a)) and c['attrs'].get('credits')]
        if not cr: return user
        low += min(cr); more['%s 영역 1과목' % a] = '%s~%s학점(과목마다 다름)' % (_n(min(cr)), _n(max(cr)))
    if not more: return user
    total = sum(float(re.match(r'[\d.]+', v)[0]) for v in more.values())
    return LF._row(user, {'계산': '더 들어야 하는 과목의 학점', '답': '최소 %s학점 — %s' % (_n(total), ', '.join('%s %s' % kv for kv in more.items()))}, '%s — 앞에서 말한 더 들어야 하는 과목을 학점으로 세면 몇 학점인지 묻는다. %s' % (str(said[-1]).strip(), _ANS))


def _how_many(kg, user, sel, said, judged):
    """'졸업하려면 과목 몇 개 더 들어야돼?' — 0학점 과목(졸업논문·심층상담)을 빼고 셈."""
    q = str(said[-1])
    if not _own(sel) or not re.search(r'(?:몇\s*(?:과목|개)|과목\s*(?:을|이|은)?\s*몇)', q) or not re.search(r'더|남', q) or re.search(r'교양|전공|전필|전선|영역|균교|기교|자유|학년|학기|면\s', q.replace('하려면', '')): return user
    rows = [r for r in judged[0].get('요건별') or [] if r.get('결과') == '부족']
    if not rows or any(r.get('부족') for r in rows): return user
    gone = [str(x) for r in rows for x in r.get('빠진 과목') or []]; area = [str(a) + ' 영역 1과목' for r in rows if r['요건'] == '균형교양 영역' for a in r.get('빠진 영역') or []]
    if len([r for r in rows if r.get('빠진 과목') or r['요건'] == '균형교양 영역']) != len(rows) or not gone + area: return user
    return LF._row(user, {'계산': '졸업까지 더 이수해야 하는 과목 수', '답': '%d과목 — %s' % (len(gone + area), ', '.join(gone + area)), '참고': '0학점 과목도 꼭 이수해야 하므로 과목 수에 넣음'}, '%s — %s' % (q.strip(), _ANS))


_PLAN_ASK = re.compile(r'배정|배분|표(?:에는|에|에선|에서)|들으라고|듣는\s*걸로|돼\s*있|되어\s*있')
def _plan(kg):
    """16쪽 배분표의 졸업학점 총계 줄 {(학년, 학기): 학점}."""
    n = kg.nodes.get('I.TERM_PLAN')
    for c in (kg.claims.get('I.TERM_PLAN') or []) if n else []:
        m = re.search(r'학기별 졸업학점 배분 총계\(([^)]*)\)', str(c.get('세부')))
        if m: return {(int(y), t + 1): int(v) for y, vs in re.findall(r'([1-4])학년 ([\d·]+)', m[1]) for t, v in enumerate(vs.split('·'))}
    return {}


def _against_plan(kg, user, sel, said, judged):
    """'(표에는 1학년 때 몇 학점?) 그럼 난 거기서 얼마나 모자라?' — 배분표의 그 학년 학점과 그 학년에 들은 학점의 비교를 모델이 스스로 셈해 틀림."""
    q = str(said[-1]); plan = _plan(kg)
    if not plan or not _own(sel) or len(said) < 2 or not _PLAN_ASK.search(str(said[-2])) or not re.search(r'모자|부족|남|채웠|넘', q): return user
    y = re.search(r'([1-4])\s*학년', q) or re.search(r'([1-4])\s*학년', str(said[-2])); adm = (judged[0].get('범위') or {}).get('입학연도')
    if not y or not adm or re.search(r'학기', str(said[-2]) + q): return user
    y = int(y[1]); need = plan[(y, 1)] + plan[(y, 2)]; mine = [c for c in judged[1] if str(c.get('년도')) == str(int(adm) + y - 1)]
    if not mine or any(str(c.get('년도') or '').isdigit() and int(c['년도']) < int(adm) for c in judged[1]): return user
    ok = sum(float(c.get('학점') or 0) for c in mine if (c.get('성적') or '').strip().upper() in G.PASS_GRADES); on = sum(float(c.get('학점') or 0) for c in mine if not (c.get('성적') or '').strip())
    say = lambda v: '%s학점이라 %s' % (_n(v), '%s학점 모자람' % _n(need - v) if v < need else '모자라지 않음' + ('(%s학점 더 들음)' % _n(v - need) if v > need else ''))
    return LF._row({k: v for k, v in user.items() if k != '그래프 조회'}, {'계산': '%d학년에 배분된 학점(16쪽 표)과 %d학년에 들은 학점의 비교' % (y, y), '답': '표에는 %d학점. %s' % (need, ('지금 듣는 과목까지 모두 통과하면 %s, 지금까지 딴 것만으로는 %s' % (say(ok + on), say(ok))) if on else say(ok)), '참고': '표의 학점은 배분 계획이고 졸업 요건은 아님'},
                   '%s — 배분표의 %d학년 학점과 내가 %d학년에 들은 학점을 견주어 묻는다. %s' % (q.strip(), y, y, _ANS))


_MY_TERM = re.compile(r'([1-4])\s*학년\s*([12])\s*학기')
def _not_yet(kg, user, sel, said, judged):
    """'(3학년 2학기 전공 중에 안 들은 거) 4학년 1학기꺼는' — 그 학기에 편성된 전공 가운데 이수하지 않은 과목을 받지 못함."""
    q, read = str(said[-1]), str(sel.get('question_resolved') or ''); m = _MY_TERM.search(q)
    if not m or sel.get(TARGET_KEY) != OWN or not re.search(r'(?:이수하지|듣지)\s*않은|안\s*들은|미이수', read) or '전공' not in read or not re.search(r'편성|개설', read) or any(MIXED in b for b in (user, user.get('물은 항목')) if isinstance(b, dict)) or judged[0].get('결론') == '판정하지 않음': return user
    y, t = m[1], m[2]
    pool = [c for c in kg.courses.values() if str(c['attrs'].get('classification')).startswith('전공') and y in str(c['attrs'].get('year')).split('.') and t in re.findall(r'\d', str(c['attrs'].get('term') or ''))]
    ask = q + read; kinds = ['전공필수'] if re.search(r'전공\s*필수|전필', ask) and not re.search(r'전공\s*선택|전선', ask) else ['전공선택'] if re.search(r'전공\s*선택|전선', ask) and not re.search(r'전공\s*필수|전필', ask) else ['전공필수', '전공선택']
    pool = [c for c in pool if c['attrs']['classification'] in kinds]
    if not pool: return user
    out, what = {k: [] for k in kinds}, kinds[0] if len(kinds) == 1 else '전공'
    for c in pool:
        s = GL._state_of(kg, c, judged[1])
        if s != '이수함': out[c['attrs']['classification']].append(c['name'] + ('(지금 듣는 중)' if '중' in s else ''))
    n = sum(map(len, out.values()))
    return LF._row(user, {'계산': '%s학년 %s학기에 편성된 %s 과목 가운데 아직 이수하지 않은 것' % (y, t, what), '답': '%d과목 — %s' % (n, ' / '.join('%s: %s' % (k, ', '.join(v) or '없음') for k, v in out.items())) if n else '없음 — 편성된 %d과목을 모두 이수함' % len(pool)}, '%s — %s학년 %s학기에 편성된 %s 과목 가운데 내가 아직 이수하지 않은 과목을 묻는다. "계산"의 과목을 빠짐없이 쓴다' % (q.strip(), y, t, what))


def _must_done(kg, user, sel, said, judged):
    """'전필 다 들음?' — 지금 듣고 있는 것까지 밝힌다."""
    q = str(said[-1])
    if not re.search(r'(?:전필|전공\s*필수)(?:\s*과목)?(?:은|는|을|를)?\s*(?:다|모두|전부)\s*(?:들|이수|끝|했|채)', q) or not _own(sel) or re.search(r'면|학년|학기|몇', q): return user
    r = next((r for r in judged[0].get('요건별') or [] if r['요건'] == '전공필수 과목'), None); by = {c['name']: c for c in kg.courses.values()}
    gone = [re.sub(r'\([^()]*학점\)$', '', str(x)) for x in (r or {}).get('빠진 과목') or []]
    if not gone or any(x not in by for x in gone): return user
    now = [x for x in gone if '중' in GL._state_of(kg, by[x], judged[1])]; rest = [x for x in gone if x not in now]
    if not now: return user
    return LF._row(user, {'계산': '전공필수 과목을 모두 이수했는지', '답': '아직 모두는 아님 — %s지금 수강 중%s' % (_josa(', '.join(now), '은', '는') + ' ', ', %s 듣지 않음' % _josa(', '.join(rest), '은', '는') if rest else '이고, 통과하면 전공필수를 모두 이수함')}, '전공필수 과목을 모두 이수했는지 묻는다. ' + _ANS)


def _same_one(kg, user, sel, said, judged):
    """'(현장실습4는 몇 주?) 제가 3학년 1학기에 한 것도 그 과목이에요?' — 이름이 비슷한 다른 과목."""
    q = str(said[-1]); m = _MY_TERM.search(q); adm = (judged[0].get('범위') or {}).get('입학연도')
    if not m or not adm or not re.search(r'(?:그|이|같은)\s*(?:과목|거|것)\s*(?:이에요|예요|인가|맞|이야|임|이죠|인지|야)', q): return user
    word = next((str(x.get('과목 언급')) for x in sel.get('물은 것') or [] if isinstance(x, dict) and x.get('과목 언급')), None)
    c = next((c for c in kg.courses.values() if word and _flat(c['name']) == _flat(word)), None); from . import grad_focus as GF
    if not c: return user
    terms = GF._terms(judged[1], adm); core = re.sub(r'\d+$', '', _flat(c['name']))
    want = str(int(adm) + int(m[1]) - 1); mine = [x for x in judged[1] if str(x.get('년도')) == want and str(x.get('학기')).startswith(m[2]) and core in _flat(x.get('과목명'))]
    if len(mine) != 1: return user
    same = mine[0].get('학수번호') == c['attrs'].get('code') or _flat(mine[0].get('과목명')) == _flat(c['name'])
    return LF._row({k: v for k, v in user.items() if k != '그래프 조회'}, {'계산': '%s학년 %s학기에 이수한 과목이 %s인지' % (m[1], m[2], c['name']), '답': '맞음 — %s(%s)' % (c['name'], c['attrs'].get('code')) if same else '아님 — %s학년 %s학기에 이수한 과목은 %s(%s)이고, %s(%s)와 다른 과목' % (m[1], m[2], mine[0]['과목명'], mine[0].get('학수번호'), c['name'], c['attrs'].get('code'))}, '%s — %s' % (q.strip(), _ANS))


def _named_rows(user, sel):
    """조회한 조건에 맞는 과목을 이수 여부로 나눈 칸에, 무엇으로 조회했는지 적는다('팀워크는?'에 그런 분류가 없다고 답함)."""
    what = str(sel.get('cypher_meaning') or '').strip(); ask = user.get('물은 항목')
    if not what or not isinstance(ask, dict): return user
    for box in (user, ask):
        v = box.get(MIXED)
        if isinstance(v, dict) and '조회한 조건' not in v:
            new = dict(box, **{MIXED: {'조회한 조건': what, **v}}); return new if box is user else dict(user, **{'물은 항목': new})
    return user


_TRAIT = re.compile(r"c\.(주핵심역량|부핵심역량|핵심역량|주전공능력|부전공능력|로드맵배치전공능력|표시)\s*=\s*'([^']+)'|'([^']+)'\s+IN\s+c\.(핵심역량|부전공능력|표시)")
def _zero(kg, user, sel, q):
    """'(핵심역량이 의사소통인 전공) 글로벌은요?' — 조회가 0줄인데 자료에 핵심역량 정보가 없다고 답함."""
    res, cy = sel.get('cypher_result') or {}, str(sel.get('cypher') or ''); got = _TRAIT.search(cy)
    if not got or not res or '오류' in res or res.get('경고') or res.get('결과 수') != 0 or re.search(r'\bOR\b', cy) or len(re.findall(r'\bAND\b', cy)) > 1: return user
    key, val = (got[1], got[2]) if got[1] else (got[4], got[3]); name = {'주핵심역량': '핵심역량', '주전공능력': '주 전공능력', '부전공능력': '부 전공능력', '로드맵배치전공능력': '이수체계도의 전공능력'}.get(key, key)
    where = '전공 편성표(17~18쪽)' if '전공' in cy or key != '핵심역량' else '편성표'
    known = sorted({str(x) for c in kg.courses.values() for f in c.get('facts') or [] if _flat(f.get('label')).startswith(_flat(name)) and str(c['attrs'].get('classification')).startswith('전공') for x in (f['value'] if isinstance(f.get('value'), list) else [f.get('value')]) if x})
    row = {'계산': '%s에서 %s이 %s인 과목' % (where, name, val), '답': '없음(0과목) — %s에 %s이 %s로 적힌 과목이 없음' % (where, name, val)}
    if not any(val == str(x) for c in kg.courses.values() for f in c.get('facts') or [] for x in (f['value'] if isinstance(f.get('value'), list) else [f.get('value')])) and key != '로드맵배치전공능력': return user   # 자료에 없는 말로 조회한 것은 0줄이라도 '없다'고 하지 않음
    if known: row['%s에 적힌 %s' % (where, name)] = known
    return LF._row(user, row, '%s — %s이 %s인 과목이 있는지, 있으면 들었는지 묻는다. %s' % (q.strip(), name, val, _ANS))


def _excess(kg, user, sel, said, judged):
    """'(전공을 15학점 더 들었다) 넘친 건 그냥 버려지는 건가요' — 교양 42학점 상한 규정만 보고 전공을 넘긴 학점도 세지 않는다고 답함."""
    q = str(said[-1])
    if not re.search(r'넘[은친긴는치기]|초과|남는\s*(?:학점|거|건)|더\s*들은\s*(?:거|건|것|학점)', q) or not re.search(r'버려|버리|날[아라]|없어|사라|인정|쳐|치[나는]|어떻게|어디|셈|의미|소용|손해|들어가|넘어가', q): return user
    ctx = q if re.search(r'교양|전공|전선|전필', q) else str(said[-2]) if len(said) > 1 else ''
    if not re.search(r'전공|전선', ctx) or re.search(r'교양|균교|기교|복수|부전공|타\s*과|다른\s*과', ctx): return user
    if (sel.get('slots') or {}).get('admission_year') not in (None, kg.curriculum['연도']) and not judged: return user
    there = next((r for r in user.get('계산') or [] if isinstance(r, dict) and '넘겨 이수한 전공 학점이 쓰이는 곳' in str(r.get('계산'))), None)
    if there: return LF._row({k: v for k, v in user.items() if k not in ('근거', '관계', '계산')}, there, '%s — 기준보다 더 들은 전공 학점이 어떻게 되는지 묻는다. %s' % (q.strip(), _ANS))
    over = None
    if judged:
        r = next((r for r in judged[0].get('요건별') or [] if r['요건'] == '전공 학점'), {}); have = float(judged[0]['학점 합계'].get('전공') or 0); need = re.search(r'\d+', str(r.get('기준'))); over = have - float(need[0]) if need else None
        if judged[0].get('결론') == '판정하지 않음': return user
    elif (sel.get('slots') or {}).get('admission_year') not in (None, kg.curriculum['연도']): return user
    row = {'계산': '기준을 넘겨 이수한 전공 학점이 쓰이는 곳', '답': '버려지지 않음 — 전공은 이수한 학점이 모두 졸업학점 130에 들어가고, 기준을 넘긴 %s은 졸업 잔여학점(자유선택 자리)을 채운 것으로 셈함' % ('전공 %s학점' % _n(over) if over and over > 0 else '전공 학점')}
    sel['넘긴 학점으로 셈'] = True
    return LF._row({k: v for k, v in user.items() if k not in ('근거', '관계', '계산')}, row, '%s — 기준보다 더 들은 전공 학점이 어떻게 되는지 묻는다. %s' % (q.strip(), _ANS))


def _excess_ge(kg, user, sel, said, judged):
    """'34 넘은 거 중에 자유선택으로 쳐주는 게 있어?'·'교양도 초과하면 똑같아요?' — 42학점을 넘긴 몫의 규정만 보고 34~42학점의 몫도 없다고 답함."""
    q, read = str(said[-1]), str(sel.get('question_resolved') or '')
    if not re.search(r'넘[은친긴는치겨]|초과', q) or re.search(r'성적|평점|지워', q) or '교양' not in q + read or re.search(r'전공|전선|전필|균형|기초|확대|균교|기교', q) or not re.search(r'버려|버리|날[아라려]|인정|쳐|똑같|같아|같은|자유\s*선택|잔여|어떻게|어디|의미|소용|들어가|넣|돌리|대신|세[나어]', q): return user
    there = next((r for r in user.get('계산') or [] if isinstance(r, dict) and str(r.get('계산')).startswith('기준을 넘겨 이수한 교양')), None)
    if there: return LF._row({k: v for k, v in user.items() if k not in ('근거', '관계', '계산')}, there, '%s — 기준보다 더 들은 교양 학점이 어떻게 되는지 묻는다. "계산"의 답에 있는 두 몫을 모두 쓴다' % q.strip())
    if not judged and (sel.get('slots') or {}).get('admission_year') not in (None, kg.curriculum['연도']): return user
    mine, have, who = '', None, '이 학생은 교양 %s학점이라'
    if judged:
        if judged[0].get('결론') == '판정하지 않음': return user
        have = float(judged[0]['학점 합계']['교양 이수'])
    told = next((m for t in [q, *[str(x) for x in reversed(said[:-1][-2:])]] for m in [re.search(r'교양\s*(?:을|은|이|만|학점)?\s*(?:을|은|이)?\s*(\d{2,3})(?!\s*(?:학점)?\s*(?:넘|초과|이상|까지|보다|을\s*넘))', t)] if m), None)
    if not judged and told: have = float(told[1]); who = '교양 %s학점이면'
    if have is not None:
        if have > 34: mine = '. ' + who % _n(have) + ' %s학점은 잔여학점으로 셈하고%s' % (_n(min(have, 42) - 34), ', 42학점을 넘긴 %s학점은 졸업학점에 들어가지 않음' % _n(have - 42) if have > 42 else ' 42학점을 넘긴 것은 없음')
    sel['넘긴 학점으로 셈'] = True
    if re.search(r'42|상한', q) or have and have > 42 and len(said) > 1 and re.search(r'^\s*(?:그|아)?\s*(?:초과|넘[은친긴])', q):   # 42학점을 넘긴 몫을 물음
        return LF._row({k: v for k, v in user.items() if k not in ('근거', '관계', '계산')}, {'계산': '교양 42학점을 넘긴 학점이 졸업 잔여학점(자유선택 자리)으로 들어가는지', '답': '아니요, 들어가지 않음 — 42학점을 넘긴 몫은 졸업학점에도 잔여학점에도 들어가지 않음(총 취득학점과 성적에는 인정). 34학점을 넘겨 42학점까지의 몫(최대 8학점)은 졸업 잔여학점 자리를 채운 것으로 셈함' + mine}, '%s — 교양 42학점을 넘긴 학점이 어떻게 되는지 묻는다. %s' % (q.strip(), _ANS))
    return LF._row({k: v for k, v in user.items() if k not in ('근거', '관계', '계산')}, {'계산': '교양 34학점을 넘겨 이수한 학점이 쓰이는 곳', '답': '42학점까지는 셈함 — 34학점을 넘겨 42학점까지의 몫(최대 8학점)은 졸업 잔여학점(자유선택 자리)을 채운 것으로 셈하고, 42학점을 넘긴 몫은 졸업학점에도 잔여학점에도 들어가지 않음' + mine}, '%s — 기준보다 더 들은 교양 학점이 어떻게 되는지 묻는다. "계산"의 답에 있는 두 몫을 모두 쓴다' % q.strip())


def _not_mine(user, sel):
    """'(18학번) 전공 60 들었거든 26학번 기준으로 치면 얼마나 모자라' — 계산해 주되 본인에게 적용되는 기준은 다를 수 있다고 밝힘(사용자 결정 12-27)."""
    own = sel.get('본인은 다른 학번')
    if not own or '다를 수' in str(user): return user
    return dict(user, **{'질문 풀이': '%s — 답의 마지막 문장에는 "이 값은 2026 교육과정 기준이고, %d학번인 본인에게 실제로 적용되는 기준은 다를 수 있습니다."라고 쓴다' % (str(user.get('질문 풀이') or user.get('질문') or '').strip(), own)})


def _firm(user, sel):
    """넘긴 학점을 잔여학점으로 치는지 물은 답이 '자료에 없어 확인이 필요하다'로 시작함 — 결론을 앞에 두고, 학과에 확인하라는 말은 답 끝에 프로그램이 붙인다."""
    cells = user.get('계산') or []; out = []; hit = False
    for r in cells:
        if isinstance(r, dict) and str(r.get('계산')).startswith('기준을 넘겨 이수한') and GX.USUAL in str(r.get('답')):
            t = str(r['답']).replace('(%s)' % GX.USUAL, '').replace('. ' + GX.USUAL, '').replace(GX.USUAL, '').strip(); r = dict(r, 답=re.sub(r'^(.*?학점까지) 이수한 학점의 졸업 잔여학점.*?계산: 졸업 잔여학점으로 셈함', r'들어감 — \1의 몫은 졸업 잔여학점을 채운 것으로 셈함', t)); hit = True
        out.append(r)
    if not hit: return user
    sel['넘긴 학점으로 셈'] = True
    def trim(e): return {k: ([x for x in v if not (isinstance(x, str) and re.match(r'잔여학점 인정: .*(?:원문이 정하지 않음|학과에 확인 필요)', x))] if isinstance(v, list) else v) for k, v in e.items()} if isinstance(e, dict) else e
    return dict(user, **{'계산': out, '근거': [trim(e) for e in user.get('근거') or []]})


# ── 성적표 없는 대화 ──
_PART = re.compile(r'(교양|전공\s*필수|전필|전공\s*선택|전선|자유\s*선택|자선|졸업\s*잔여(?:학점)?|전공)\s*(?:학점\s*)?(?:은|는|이|을|를|에|만)?\s*(?:딱\s*)?(\d{1,3})(?!\s*(?:과목|개|회|번|학번|학년|학기|년))\s*(?:학점)?')
_ALL_MUST = re.compile(r'(?:전필|전공\s*필수)\s*(?:은|는|이|을|를)?\s*(?:(?:9|아홉)\s*(?:과목|개)\S{0,2}\s*)?(?:(?:균형\s*교양|균교)?\s*(?:네\s*|4\s*개\s*)?영역\S{0,2}\s*)?(?:다|모두|전부|싹)')
_NO_FREE = re.compile(r'(?:자유\s*선택|자선)\s*(?:은|는|을|를|과목)?\s*(?:따로\s*)?(?:들은\s*(?:거|건|것|게)(?:은|는)?\s*)?(?:하나도\s*)?(?:없|안\s*(?:듣|들|해도|하고|했)|0)')
def _breakdown(text):
    """한 글에서 구분마다 말한 이수 학점 → {'교양','전공','전공필수','전공선택','자유선택': 학점}. 괄호 안(교양의 속)은 뺀다. 같은 구분을 두 번 말하면 None."""
    bare = re.sub(r'\([^()]*\)', ' ', str(text)); out = {}
    if re.search(r'남[았은]|부족|모자|더\s*들어야|친구|선배|후배|동기', bare.split('?')[0]) and not re.search(r'들었|이수했|채웠', bare): return {}
    for m in _PART.finditer(bare):
        k = _flat(m[1]); k = {'전필': '전공필수', '전선': '전공선택', '자선': '자유선택', '졸업잔여학점': '자유선택', '졸업잔여': '자유선택'}.get(k, k)
        if re.match(r'\s*(?:이상|까지|기준|넘|중)', bare[m.end():]): return {}
        if k in out: return None
        out[k] = int(m[2])
    if _NO_FREE.search(bare): out['자유선택'] = 0
    if '전공필수' not in out and _ALL_MUST.search(bare): out['전공필수'] = '모두'
    return out


def _parts(said):
    """최근 말에서 구분별 학점. 이번 말이 앞의 값을 일부만 바꾼 가정이면('만약 자유선택은 안 듣고 전선을 75 들었으면') 앞 값에 덮어쓴다."""
    now = _breakdown(said[-1])
    if not now: return None, False
    if re.search(r'만약|만일|대신|(?:들었|이수했|바꾸|하)\S{0,2}면|그럼|그러면', str(said[-1])):
        for t in reversed(said[:-1][-3:]):
            old = _breakdown(t)
            if old and len(old) >= 3: return dict(old, **now), True
    return now, False


def _whole(kg, user, sel, said):
    """'교양 34, 전필 9과목 전부, 전선 57, 자유선택 18 들었어. 졸업돼?' — 구분을 모두 말했는데 몇 개만 견주고 나머지를 확인되지 않았다고 답함."""
    q = str(said[-1]); got, carried = _parts([str(x) for x in said])
    if not got or not re.search(r'졸업|130|몇\s*학점|얼마나|부족|모자|남|충족|되|돼|된|됐|으면\s*\?*$', q) or sel.get('route') not in ('LOOKUP', 'PERSONAL', 'CLARIFY') or (sel.get('slots') or {}).get('admission_year') not in (None, kg.curriculum['연도']): return user
    if re.search(r'(?:더한|합한|합친)\s*(?:거|것|값)|편입|전과(?!목)|재입학|복수|부전공|듣는\s*중|이번\s*학기|신청', ' '.join(map(str, said[-2:]))): return user
    from .student_conditions import need_of
    need = {k: float(v) for k, v in need_of(kg).items() if v is not None}; must = got.get('전공필수'); all_must = must == '모두'
    if all_must: must = need['전공필수']
    major = got.get('전공') if got.get('전공') is not None else must + got['전공선택'] if must is not None and got.get('전공선택') is not None else None
    if got.get('교양') is None or major is None or got.get('자유선택') is None: return user
    if must is not None and got.get('전공선택') is not None and got.get('전공') not in (None, must + got['전공선택']): return user
    cap = float(kg.nodes[kg.by_role('credit_cap')]['attrs']['value']); ge, free = got['교양'], got['자유선택']; total = min(ge, cap) + major + free; left = max(0, 130 - total); left = max(0, need['졸업'] - total) if '졸업' in need else left
    over = max(0, min(ge, cap) - need['교양']) + max(0, major - need['전공']); rest = max(0, need['자유선택'] - free - over)
    lack = [('교양', max(0, need['교양'] - ge)), ('전공', max(0, need['전공'] - major))] + ([('전공필수', max(0, need['전공필수'] - must))] if must is not None else []) + ([('전공선택', max(0, need['전공선택'] - got['전공선택']))] if got.get('전공선택') is not None else [])
    lack = [(k, v) for k, v in lack if v]; add = '교양 %s%s + 전공 %s%s + 자유선택 %s = %s학점' % (_n(ge), '(42까지 인정)' if ge > cap else '', _n(major), '(전공필수 %s + 전공선택 %s)' % (_n(must), _n(got['전공선택'])) if must is not None and got.get('전공선택') is not None else '', _n(free), _n(total))
    joined = ' '.join(map(str, said[-2:] if carried else [q])); inner = re.search(r'(?:네|4)\s*(?:개\s*)?영역\s*(?:은|을|을)?\s*(?:다|모두|전부)|영역\s*(?:은|을|도)?\s*(?:다|모두|전부)\s*(?:채|들|했)', joined); basic = re.search(r'기초\s*(?:교양)?\s*(\d+)', joined); bal = re.search(r'균형\s*(?:교양)?\s*(\d+)', joined)
    unsaid = ([] if inner else ['균형교양 4개 영역']) + ([] if basic else ['기초교양 영역별 과목']) + ([] if all_must else ['전공필수 9과목(졸업논문·심층상담 포함)'])
    inside = basic and int(basic[1]) < 9 or bal and int(bal[1]) < 12
    must_more = next((v for k, v in lack if k == '교양'), 0) + max(next((v for k, v in lack if k == '전공'), 0), sum(v for k, v in lack if k in ('전공필수', '전공선택')))
    if left and must_more > left: text = '%s학점 더 필요 — %s. 합계로는 130학점까지 %s학점이 모자라지만 %s이 모자라서 그만큼은 들어야 함' % (_n(must_more), add, _n(left), ', '.join('%s %s학점' % (k, _n(v)) for k, v in lack))
    elif left:
        room = max(0, cap - ge); text = '%s학점 더 필요 — %s, 졸업학점 130학점까지 %s학점 모자람' % (_n(left), add, _n(left))
        text += '. 구분별로는 ' + ', '.join('%s %s학점' % (k, _n(v)) for k, v in lack + ([('졸업 잔여학점(자유선택)', rest)] if rest and sum(v for _k, v in lack) + rest == left else [])) + '이 모자람' if lack else '. 교양·전공 기준은 채웠으므로 남은 %s학점은 전공이나 자유선택으로 채우면 됨%s' % (_n(left), '(교양은 42학점까지 인정되므로 %s학점까지만)' % _n(room) if room < left else '(교양도 됨)')
    elif lack or rest: text = '아직 모자람 — 졸업학점은 채웠지만(%s) %s 모자람' % (add, ', '.join('%s %s학점' % (k, _n(v)) for k, v in lack) or '졸업 잔여학점 %s학점' % _n(rest))
    else: text = ('말씀하신 학점 가운데 졸업학점으로 인정되는 것은 %s학점 — 교양은 42학점까지만 인정되므로 말씀하신 교양 %s학점에서 %s학점은 빠짐. ' % (_n(total), _n(ge), _n(ge - cap)) if ge > cap else '') + '말씀하신 내용이 맞다면 %s요건은 모두 충족 — %s' % ('확인한 학점 ' if unsaid or inside else '', add) + ('(교양 34·전공 78·전공필수 21·전공선택 57·졸업학점 130 모두 채움)' if not unsaid else '. 말씀에 없어 따로 확인할 것: ' + ', '.join(unsaid))
    text = text.replace('까지 인정되므로 0학점까지만)', '까지 인정되어 더 들어도 안 됨)')
    row = {'계산': '말씀하신 구분별 학점을 모두 더해 졸업 요건과 견준 것', '답': text}
    if inside: return user
    if over and need['자유선택'] > free: sel['넘긴 학점으로 셈'] = True; row['졸업 잔여학점'] = '자유선택 %s + 기준을 넘긴 교양·전공 %s = %s학점(기준 %s학점)' % (_n(free), _n(over), _n(free + over), _n(need['자유선택']))
    if not left and not lack and not rest: row['덧붙일 말'] = '학점 요건을 견준 값이고 졸업 확정은 아님'
    keep = {k: v for k, v in user.items() if k in ('질문', '처리', '앞 대화')}
    return dict(keep, **{'질문 풀이': '%s — 말한 학점으로 졸업 요건이 채워지는지 묻는다. %s' % (q.strip(), _ANS), '계산': [row]})


def supposed(kg, said, names):
    """앞으로 들을 과목: 이번 말의 '~ 들으면'·'~ 하나만 더 들으면'·'~으로 메꿔도'와, 바로 앞 말에서 더 듣겠다고 하고 '그럼 남는 …'으로 이은 과목."""
    q = str(said[-1]); now = SC.supposed(kg, q, names)
    if not now and re.search(r'까지|되면|끝나면|들으면|통과|패스', q):   # [12-29] '소공이랑 디비는 이번 학기에 듣는 중이에요. 그것까지 되면요?'
        on = re.search(r'(?:^|[,.!?\n])\s*(?P<x>[^,.!?\n]{2,40}?)\s*(?:듣는\s*중|듣고\s*있|수강\s*중)', q); got = SC._items(kg, on['x']) if on else None
        now = [n for n in got or [] if n not in names]
    if not now:
        m = re.search(r'(?P<x>[^,.!?\s]{2,20}(?:\s+[^,.!?\s]{2,20}){0,2}?)\s*(?:으로|로)\s*(?:메꾸|메꿔|메우|메워|채우|채워|때우|때워|떼우|떼워)', q)
        for k in range(3) if m else ():
            w = ' '.join(m['x'].split()[k:]); got = SC._items(kg, w) if w else None
            if got: now = [n for n in got if n not in names]; break
    if now and len(said) > 1 and (re.match(r'\s*(?:그럼|그러면|거기에|남는|나머지|그러고)', q) or re.search(r'까지|도\s*(?:들|이수|하|추가)', q)): now = [*[n for n in SC.supposed(kg, str(said[-2]), names) if n not in now], *now]
    return now


def goes_on(kg, said, names):
    """'(균형교양 몇 학점 남아?) 통계학 들으면?' — 남은 것을 물은 말에 짧게 이은 가정."""
    return len(said) > 1 and len(_flat(said[-1])) <= 24 and bool(SC._LEFT.search(str(said[-2])) or re.search(r'채운|찼|차나|충족|만족', str(said[-2]))) and bool(supposed(kg, said, names))


def verdict_first(table, more, q, kg):
    """'도전과창조 하나만 더 들으면 되나'에 1학점이 모자란데 '네, 충족합니다'로 시작함 — 그 과목이 드는 요건의 결론을 맨 앞에 둔다."""
    if not more or not re.search(r'되|돼|충족|채워|끝|다\s*차|면\s*(?:요)?\s*[?？.]*\s*$', q): return table
    _i, by = SC._index(kg); kinds = {SC._fact(by[n], '이수구분', '구분') for n in more}; rows = [r for r in table['요건별'] if r['요건'] in kinds]
    if len(rows) != len(kinds): return table
    bad = [r for r in rows if r['결과'] != '충족']
    ask = bool(re.search(r'되|돼|끝|충족', q)); text = ('네, 됨' if ask else '채움') + ' — %s 기준을 채움' % ', '.join(r['요건'] for r in rows) if not bad else ('아니요, ' if ask else '') + '아직 모자람 — ' + ', '.join('%s은 %s학점으로 %s%s' % (r['요건'], r['말씀하신 과목으로 채운 학점'], r['결과'], '' if '빠진 영역' in r['결과'] or r['요건'] != '균형교양' else '(4개 영역은 모두 채움)') for r in bad)
    return {'이번 질문의 답(첫 문장의 결론)': text, **table}


_IF_HAD = re.compile(r'(?:들었|이수했|수강했|들은)(?:으면|다면|다고\s*치면|상태면|거면)')
def _left_term(kg, user, sel, said):
    """'(고급자료구조 컴구 알고리즘 소공 들었으면 뭐 남음?) 남은거 중에 1학기에 들을 수 있는 건' — 앞에서 들었다고 한 과목을 빼지 않은 1학기 전공필수를 답함."""
    q = str(said[-1]); m = re.search(r'([12])\s*학기', q)
    if not m or not re.search(r'남은|나머지|안\s*들은|(?:그|이)\s*중', q) or re.search(r'학년', q) or not re.search(r'전공\s*필수|전필', str(sel.get('question_resolved') or '') + ' '.join(map(str, said[-5:]))): return user
    had, _by = [], SC._index(kg)[1]
    for t in map(str, said[:-1]):
        for x in _IF_HAD.finditer(t):
            got = SC._items(kg, re.split(r'[.!?\n]', t[:x.start()])[-1]); had += [n for n in got or [] if n not in had]
    if not had: got = SC.told(kg, [str(x) for x in said]); had = list(got[0]) if got else []
    if not had: return user
    from .grad_lists import _opens
    rest = [c for c in kg.courses.values() if c['attrs'].get('classification') == '전공필수' and c['name'] not in had]; hit = [c['name'] for c in rest if _opens(c, int(m[1]))]
    if not any(_by[n]['attrs'].get('classification') == '전공필수' for n in had): return user
    return LF._row({k: v for k, v in user.items() if k not in ('그래프 조회', '계산')}, {'계산': '들었다고 말씀하신 %s을 뺀 전공필수 가운데 %s학기에 열리는 과목' % ('·'.join(had), m[1]), '답': ', '.join(hit) or '없음', '남은 전공필수 전체': ['%s(%s학기)' % (c['name'], c['attrs'].get('term')) for c in rest]}, '%s — 남은 전공필수 가운데 %s학기에 들을 수 있는 과목을 묻는다. "계산"의 답에 있는 과목만 답한다' % (q.strip(), m[1]))


_BUSY = re.compile(r'(?:제일|젤|가장|최고로?)\s*(빡\S*|많\S*|힘든|바쁜|무거\S*|적\S*|널널\S*|가벼\S*|편한|쉬운)')
def _busiest(kg, user, sel, said):
    """'(1학년 1학기에 몇 학점 들으라고 돼 있어?) 젤 빡센 학기는?' — 배분 학점이 가장 많은 학기."""
    q = str(said[-1]); m = _BUSY.search(q); plan = _plan(kg)
    if not m or '학기' not in q or not plan or 'I.TERM_PLAN' not in (sel.get('nodes') or []) or not any(re.search(r'학점|배분|배정', str(t)) for t in said[-4:]) or re.search(r'전공|교양|전필|전선|과목', q): return user
    few = bool(re.match(r'적|널널|가벼|편|쉬', m[1])); top = (min if few else max)(plan.values()); hit = ['%d학년 %d학기' % k for k, v in plan.items() if v == top]
    return LF._row({k: v for k, v in user.items() if k not in ('계산', '근거', '관계')}, {'계산': '배분 학점이 가장 %s 학기(16쪽 표)' % ('적은' if few else '많은'), '답': '%s — 각각 %d학점' % (', '.join(hit), top) if len(hit) > 1 else '%s — %d학점' % (hit[0], top), '학기마다': {'%d학년 %d학기' % k: '%d학점' % v for k, v in plan.items()}, '참고': '표에 있는 것은 학점 배분이고, 얼마나 힘든지는 자료에 없음'}, '%s — 표에서 들어야 할 학점이 가장 %s 학기를 묻는다. %s' % (q.strip(), '적은' if few else '많은', _ANS))


_TEST = re.compile(r'토익|토플|텝스|오픽|토스|TOEIC|TOEFL|TEPS|OPI|(?:공인\s*)?(?:영어|어학)\s*(?:점수|성적|시험)', re.I)
def _english_test(kg, user, sel, q):
    """'토익 점수가 있어야 졸업되나요'에 필요 없다고 단정함 — 영어 점수는 이수 면제 조건으로만 나오고, 졸업인증이 요구되는지는 자료가 정하지 않았다."""
    m = _TEST.search(q)
    if not m or '졸업' not in q or not re.search(r'있어야|필요|해야|따야|내야|제출|되나|돼|없으면|필수|요건|조건|안\s*(?:봐|따|내)', q) or re.search(r'면제|대학영어|몇\s*점|영문', q): return user
    if any('졸업' in str(r.get('계산')) for r in user.get('계산') or [] if isinstance(r, dict)): return user
    w = re.sub(r'\s+', ' ', m[0])
    return LF._row(user, {'계산': '졸업하려면 %s 점수가 필요한지' % w, '답': '자료에서 확인되지 않음 — 자료의 졸업 학점 요건에는 영어 점수 기준이 없고, 영어 점수는 대학영어(글로벌의사소통) 이수를 면제받는 조건으로만 나옴. 졸업인증으로 영어 점수를 요구하는지는 자료에 적혀 있지 않음'}, '%s — %s. 필요 없다고 단정하지 않는다' % (q.strip(), _ANS))


def _both_english(kg, user, sel, said):
    """'대학영어2도 같이 들으면 둘 다 인정돼요?' — 하나는 택1을 채우고 하나는 교양을 더 들은 것(12-29 사용자, 앞의 12-27 결정을 바꿈)."""
    q = str(said[-1]); ctx = q + ' ' + (str(said[-2]) if len(said) > 1 else '')
    if not re.search(r'대학영어|대영', _flat(ctx)) or not re.search(r'둘\s*(?:다|모두)|두\s*(?:과목|개)\s*(?:다|모두)|[2Ⅱ]\s*(?:도|까지)|4\s*학점|모두|하나\s*더|1\s*,\s*2|1이랑\s*2', q) or not re.search(r'인정|들어가|쳐|세|셈|채', q) or re.search(r'면제|점수', q): return user
    trim = lambda e: {k: ([x for x in v if not (isinstance(x, str) and '더 이수한 대학영어' in x)] if isinstance(v, list) else v) for k, v in e.items()} if isinstance(e, dict) else e
    return LF._row(dict(user, 근거=[trim(e) for e in user.get('근거') or []], 계산=[r for r in user.get('계산') or [] if any('이수 내역' in k for k in user) or '어디' in q or '하나만' not in str(r) and '1과목만 고르는' not in str(r)]), {'계산': '대학영어Ⅰ·Ⅱ를 둘 다 이수했을 때 둘 다 인정되는지', '답': '둘 다 학점으로 인정됨 — 한 과목(2학점)은 글로벌의사소통(택1)을 채우고, 나머지 한 과목(2학점)은 교양을 더 들은 것이 되어 교양 잔여학점(13학점)에 들어감'}, '%s — %s' % (q.strip(), _ANS))


def _still_there(kg, user, sel, q):
    """02~07학번이 이제 졸업하는 경우: 2012년 2월은 이미 지났으므로 2008학년도 교육과정으로 결론을 낸다."""
    y = (sel.get('slots') or {}).get('admission_year')
    if type(y) is not int or not 2002 <= y <= 2007 or not re.search(r'이제|이번에|올해|내년|곧|아직|졸업하려|졸업할|복학|재입학|지금', q) or not re.search(r'(?:년도|연도|교육\s*과정|기준)', q): return user
    return LF._row(user, {'계산': '%d학번으로 이제 졸업하는 학생의 교육과정 적용연도' % y, '답': '2008학년도 교육과정 — 2002~2007 교육과정 학생 가운데 2012년 2월 이후 졸업대상자는 2008학년도 교육과정을 적용(19쪽)하는데, 이제 졸업하면 2012년 2월 이후임'}, '%s — %s' % (q.strip(), _ANS))


def _capstone(user, sel, q):
    """'11학번인데 캡스톤2 안 들어도 되나요?'에 '들어야 한다'고 해 놓고 두 과목이 같은지에 따라 달라질 수 있다고 유보함 — 묻는 것은 들어야 하는지다."""
    y = (sel.get('slots') or {}).get('admission_year')
    if type(y) is not int or not 2002 <= y <= 2012 or not re.search(r'캡스톤|캡디|산캡|capstone', q, re.I) or not re.search(r'안\s*들어도|들어야|이수해야|필수|꼭|해야', q) or re.search(r'같은|똑같|1\s*(?:은|는|도)|언제|몇', q): return user
    return LF._row(user, {'계산': '%d학번이 산학캡스톤디자인2를 들어야 하는지' % y, '답': '들어야 함 — 2002~2012 교육과정 적용 학생이 Capstone Design2를 이수하지 않았으면 산학캡스톤디자인2를 꼭 이수해야 함(19쪽). 옛 Capstone Design2를 이미 이수했다면 이 규정에 걸리지 않음'}, '%s — %s' % (q.strip(), _ANS))


def _final_doc(user, sel, q):
    """'교육과정 최종 확정된 거 맞아요?'에 묻지 않은 판본 유보를 붙임."""
    if sel.get('nodes') != ['RU.DOC_FINAL'] or not re.search(r'확정|최종', q) or re.search(r'판본|파일|버전|pdf|PDF|같은', q): return user
    keep = [dict(e, 항목=re.sub(r'\s*\([^()]*판본[^()]*\)', '', str(e.get('항목')))) if isinstance(e, dict) else e for e in user.get('근거') or []]
    return LF._row(dict(user, 근거=keep), {'계산': '교육과정이 최종 확정된 것인지', '답': '확정됨 — 학사담당자가 최종 확정본이라고 확인함', '나중에 바뀔 수 있는지': '자료에 적혀 있지 않음'}, '%s — %s' % (q.strip(), _ANS))


def _marked_pick(kg, user, sel, q):
    """'AI융합기초에서 컴공이 고를 수 있는 과목이 머에요'에 다른 계열 표시가 붙은 과목까지 고를 수 있다고 답함 — 계열 표시가 없는 과목만 확실하고, 표시가 붙은 과목은 컴공의 계열이 자료에 없다."""
    if 'AI융합기초' not in _flat(q) or not re.search(r'컴공|컴퓨터공|우리|저희|제가|내가|나는|저는', q) or not re.search(r'고를|고르|골라|들을|들어야|선택|택', q) or re.search(r'계열|이공|인문', q): return user
    free, marked = [], []
    for c in kg.claims.get('R.GE.BASIC.AI') or []:
        if c.get('관계') == '선택 대상' and isinstance(c.get('값'), list): (marked if c.get('조건') else free).extend('%s(%s 표시)' % (x, ', '.join(kg.name(i) for i in c['조건'])) if c.get('조건') else x for x in c['값'])
    if not free or not marked or (kg.curriculum or {}).get('학과') != '컴퓨터공학과': return user
    sel['보통 이렇게 봄'] = '계열'
    return LF._row({k: v for k, v in user.items() if k not in ('그래프 조회', '물은 항목')}, {'계산': 'AI융합기초에서 컴퓨터공학과 학생이 고를 수 있는 과목(이 가운데 1과목)', '답': '%s — 계열 표시가 없어 누구나 고를 수 있음' % ', '.join(free), '계열 표시가 붙은 과목': '%s. 컴퓨터공학과는 보통 이공계열로 보므로 이공계열 표시 과목은 고를 수 있는 것으로 보고, 다른 계열 표시 과목은 대상이 아닌 것으로 봄(컴퓨터공학과의 계열은 자료에 적혀 있지 않음)' % ', '.join(marked)}, '%s — "계산"의 답에 있는 과목을 고를 수 있는 과목으로 답하고, 계열 표시가 붙은 과목은 따로 적는다' % q.strip())


def _limited(user, sel, said):
    """'제한 있는 교양이 또 뭐가 있어요?' — 수강제한 교양의 목록을 물었는데 컴공은 제한이 없다고만 답함."""
    q = str(said[-1])
    if 'RU.RESTRICTION' not in (sel.get('nodes') or []) or not re.search(r'제한\s*(?:이\s*)?(?:있는|걸린|된|되는|걸려\s*있는)\s*(?:교양|과목|거|것|게)', q) or not re.search(r'뭐|무엇|어떤|목록|알려|있', q) or re.search(r'컴공|컴퓨터|우리|저희|나|내가', q): return user
    row = next((r for r in user.get('계산') or [] if isinstance(r, dict) and str(r.get('답')).startswith('표에 있는 과목')), None)
    if not row: return user
    return dict({k: v for k, v in user.items() if k != '그래프 조회'}, **{'계산': [{'계산': '학과별 수강제한 교양 과목', '답': row['답']}], '질문 풀이': '%s — 수강제한이 걸린 교양 과목이 무엇인지 묻는다. "계산"의 과목을 어느 학과 학생에게 걸린 것인지와 함께 모두 적고, 컴퓨터공학과 학생에게 걸린 제한은 없다는 것은 맨 끝에 한 문장으로 덧붙인다' % q.strip()})


def _write(kg, user, sel, said, judged=None):
    said = [str(x) for x in said or ['']]; q = said[-1]
    if re.search(r'"계산"의|계산의\s*첫|모두 통과해도', str(user.get('질문 풀이'))): return _firm(user, sel)   # 앞선 고침이 이미 결론을 정함
    if judged:
        for f in (_after_pass, _one_more, _with_both, _any_area, _as_credits, _against_plan, _how_many, _not_yet, _must_done, _same_one, _excess, _excess_ge):
            new = f(kg, user, sel, said, judged)
            if new is not user: user = new; break
        user = _named_rows(user, sel)
        if _own(sel): user = _zero(kg, user, sel, q)
    else:
        for new in (lambda: _excess(kg, user, sel, said, None), lambda: _excess_ge(kg, user, sel, said, None), lambda: _whole(kg, user, sel, said), lambda: _left_term(kg, user, sel, said), lambda: _busiest(kg, user, sel, said), lambda: _still_there(kg, user, sel, q), lambda: _final_doc(user, sel, q), lambda: _capstone(user, sel, q), lambda: _limited(user, sel, said)):
            got = new()
            if got is not user: user = got; break
        user = _not_mine(user, sel)
    user = _marked_pick(kg, user, sel, q)
    return _firm(_both_english(kg, _english_test(kg, user, sel, q), sel, said), sel)


def paced(text, grad, user):
    """'네, 4개 영역은 모두 충족하지만 1학점 부족합니다' — 프로그램이 낸 결론이 '아니요'인데 답이 '네,'로 시작하면 그 첫마디만 뺀다."""
    from .grad_verdict import paced_words
    text = paced_words(text, grad, user); m = re.match(r'\s*네[,.]\s+', str(text or ''))
    if not m or not isinstance(user, dict): return text
    said = user.get(SC.KEY); ends = [said.get('이번 질문의 답(첫 문장의 결론)')] if isinstance(said, dict) else []
    ends += [r.get('답') for r in (user.get('계산') or [])[:1] if isinstance(r, dict)]
    return text[m.end():] if any(str(x).startswith(('아니요', '아직 모자람')) for x in ends) else text


def past_line(problems, user):
    """'교양 35~42학점은 잔여학점으로 셉니다' — 34·42를 '넘긴' 첫 학점(35·43)을 쓴 것은 같은 뜻이다."""
    rows = str((user or {}).get('계산') or ''); ok = {n for n, k in (('35', '34학점을 넘'), ('43', '42학점을 넘')) if k in rows}
    if not ok: return problems
    out = []
    for p in problems:
        if p.get('kind') == 'NUMBER_NOT_IN_EVIDENCE':
            left = [v for v in p.get('values') or [] if str(v) not in ok]
            if not left: continue
            p = dict(p, values=left)
        out.append(p)
    return out


def _safe(f):
    """고침 하나가 뜻밖의 글에서 오류를 내도 그 질문은 고치기 전 값으로 답한다(시험 때는 PV2_STRICT로 드러냄)."""
    import copy, functools, os
    @functools.wraps(f)
    def run(*a, **k):
        if os.environ.get('PV2_STRICT'): return f(*a, **k)
        at = 2 if f is _write else 1; sel = a[at]; before = copy.deepcopy(sel)
        try: return f(*a, **k)
        except Exception as error:
            sel.clear(); sel.update(before); sel['type_fix 오류'] = '%s: %s' % (type(error).__name__, str(error)[:120])
            return a[1] if f is _write else None
    return run


write, pick, early = _safe(_write), _safe(_pick), _safe(_early)
