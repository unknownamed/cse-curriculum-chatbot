"""[12-29] 처음 보는 질문에서 틀린 유형(P424~P429). pick: 고르기 해석 뒤(type_fix 다음) / write: 작성 입력(type_fix 다음). 조건이 분명한 턴만 다루고, 아니면 받은 그대로 돌려준다."""
import re

from . import general_fix as GX, grad_judge as G, grad_lists as GL, link_fix as LF, said_courses as SC, type_fix as TF
from .grad_context import OWN, BOTH, TARGET_KEY

_flat, _n, _ANS = LF._flat, TF._n, TF._ANS
_KEEP = ('질문', '처리', '앞 대화', '이수 내역', '답하는 순서', '학생의 학기')


# [12-29 사용자] 자료에도 학사담당자 답에도 없지만 보통 이렇게 보는 것. 그래프에 넣지 않고 '학사담당자 확인'으로 적지 않으며, 답 끝에 학과에 확인하라는 말을 붙인다.
USUAL_FIELD, USUAL_DEPT = '이공계열', '컴퓨터공학과'
USUAL = {'계열': '컴퓨터공학과를 이공계열로 보는 것은 일반적인 기준이고 교육과정 자료에는 적혀 있지 않으니 학과에 확인하세요.',
         '괄호 연도': '괄호 안 연도를 입학연도로 보는 것은 일반적인 해석이고 교육과정 자료에는 설명이 없으니 학과에 확인하세요.'}


def note(answer, sel):
    """답 끝에 붙이는 말 — 답이 이미 학과에 확인하라고 했으면 그대로."""
    t = USUAL.get(sel.get('보통 이렇게 봄'))
    return answer if not t or not answer or re.search(r'(?:학과|학사\s*담당자)\S{0,4}\s*(?:\S+\s*)?(?:확인|문의)', answer) else answer.rstrip() + '\n\n' + t


def no_paren_credit(answer, user):
    """'전공선택: 57학점 (이 중 최소 35학점이 전공으로 인정됨)' — 표의 57(35)에서 괄호는 '최소전공인정학점'이라고만 적혀 있고 뜻이 없는데, 묻지 않은 답에 붙여 지어낸 풀이까지 함(12-29 사용자). 묻지 않았으면 57학점만 남긴다."""
    m = re.search(r'전공선택\D{0,12}?(\d{2})\((\d{2})\)', str(user)); asked = ' '.join(str(user.get(k) or '') for k in ('질문', '질문 풀이'))
    if not answer or not m or re.search(r'괄호|최소\s*전공|(?<!\d)%s(?!\d)' % m[2], asked): return answer
    a, b = m[1], m[2]; name = r'최소\s*전공\s*인정\s*학점'
    answer = re.sub(r'(?<!\d)(%s\s*학점(?:\s*이상)?\**)\s*\((?=[^()]*(?:(?<!\d)%s(?!\d)|%s))[^()]*\)' % (a, b, name), r'\1', answer)
    answer = re.sub(r'(?<!\d)%s\(%s\)(\**\s*학점(?:\s*기준\s*적용)?)(?:\s*\([^()]*%s[^()]*\))?' % (a, b, name), r'%s\1' % a, answer)
    return re.sub(r'(?<!\d)(%s\s*학점)이(?:며|고),\s*%s은\s*%s\s*학점(?=입니다)' % (a, name, b), r'\1', answer)


def no_field_name(answer):
    """'근거 자료의 '계산' 항목에 따르면' — 작성 입력의 칸 이름이 답에 나옴."""
    return re.sub(r"(?:(?:근거\s*|제공된\s*)?자료의\s*)?['\"‘“]계산['\"’”]\s*(?:항목|칸|결과)?(?:에\s*따르면|에\s*의하면),?\s*", '', answer) if answer else answer


def _say(user, calc, ans, read=None, **more):
    """작성 입력을 프로그램이 정한 값 하나로 좁힌다."""
    keep = {k: v for k, v in user.items() if k in _KEEP}; q = str(user.get('질문') or '').strip()
    return dict(keep, **{'질문 풀이': '%s — %s%s' % (q, (read + '. ') if read else '', _ANS), '계산': [dict({'계산': calc, '답': ans}, **{k.replace('_', ' '): v for k, v in more.items() if v})]})


def _rows(result): return {r['요건']: r for r in result.get('요건별') or []}
def _ok(judged): return bool(judged) and judged[0].get('결론') != '판정하지 않음'
def _grade(c): return (c.get('성적') or '').strip().upper()
def _now(kg, sel): return (sel.get('slots') or {}).get('admission_year') in (None, kg.curriculum['연도'])


# ── 넘긴 학점으로 남은 졸업학점을 채울 수 있는지(P424) ──
_VERB = r'(?:채우|채워|채울|때우|때워|떼우|떼워|메꾸|메꿔|메우|메워|퉁|대신|대체|돌리|돌려)'
_WITH = re.compile(r'(?<!복수)(?<!부)(?<!타)(?<!학과 )(?<!학과)(?<!과 )(전공|전선|교양|자유\s*선택)(?!\s*(?:필수|이\s|은\s|는\s|가\s|(?:을|를)(?!\s*더\s*(?:들|듣|이수))))[^?.!,]{0,16}?' + _VERB + r'[^?.!]{0,6}?(?:되|돼|됨|가능|괜찮|도\s*[?？]|수\s*있|안\s*(?:되|돼))')
_TOO = re.compile(r'^(?:그럼|그러면|아니면|근데)?(전공|전선|교양|자유선택)(?:과목)?(?:으로는|으로도|으로|은|는|도)(?:안?(?:되|돼|됨|된|가능)\S{0,4}|요|채워\S{0,4}|때워\S{0,4})?[?？.~]*$')
_GRAD = re.compile(r'졸업\s*(?:잔여|까지|학점|요건)|잔여\s*학점|자유\s*선택|130')
_OTHER_GAP = re.compile(r'(?:교양|균형|기초|확대|전공\s*필수|전필|영역)\S{0,3}\s*(?:학점|과목|요건)?\S{0,2}\s*(?:\d+학점\S?\s*)?(?:부족|모자란|잔여|미이수|빠진)')
_MORE = re.compile(r'(?:남은|모자란|부족한|나머지|잔여)\s*(?:졸업\s*)?(?:학점|거|잔여)\S{0,2}\s*(?:\S+\s+)?(전공|전선|교양)\s*(?:과목)?(?:으로|로|을|를)?\s*더?\s*(?:들어도|들으면|듣는|이수해도|이수하면)[^?.!,]{0,8}?(?:인정|되|돼|괜찮|상관)')
def _fill_kind(q, said, read):
    more = _MORE.search(q)   # '전공 78 다 채웠는데 남은 졸업학점 전공으로 더 들어도 인정돼요?'
    if more: return '교양' if more[1] == '교양' else '전공'
    if re.search(r'(?:전공|전선|교양)\S{0,3}\s*(?:하나도\s*)?(?:안|못)\s*(?:듣|들)', q): return None   # '전공 안 듣고 졸업학점 채울 수 있나' — 전공으로 채운다는 말이 아님
    m = _WITH.search(q); others = set(re.findall(r'전공|전선|교양|자유\s*선택|균교|전필', q))
    into = re.search(r'자유\s*선택[^?.!]{0,16}?(?:남|모자|부족|비|학점|자리)[^?.!]{0,12}?(전공|전선|교양)\s*(?:과목|학점)?(?:으로|로)', q)   # '자유선택 18학점 남은 거 전선으로 채워도' — 채울 자리가 자유선택
    if m and into and len(others) == 2: return '교양' if into[1] == '교양' else '전공'
    if m and len(others) > 1: return None
    if not m:
        m = _TOO.match(_flat(q))
        if not m or len(said) < 2 or not (_WITH.search(str(said[-2])) or _MORE.search(str(said[-2])) or _TOO.match(_flat(said[-2]))): return None
    if not (_GRAD.search(read) or len(said) > 1 and _MORE.search(str(said[-2]))) or _OTHER_GAP.search(read.replace('졸업 잔여', '졸업')): return None
    return {'전공': '전공', '전선': '전공', '교양': '교양'}.get(_flat(m[1]), '자유선택')


def _fill(kg, user, sel, said, judged):
    """'(졸업까지 몇 학점 더?) 전공 더 듣는 걸로 때워도 됨?'·'교양으로는?' — '중복 산입 불가' 규정만 보고 전공·교양으로는 못 채운다고 답함."""
    kind = sel.get('채울 구분')
    if not kind: return user
    from .student_conditions import need_of
    need = {k: float(v) for k, v in need_of(kg).items() if v is not None}; cap = float(kg.nodes[kg.by_role('credit_cap')]['attrs']['value']); base = ''
    if judged:
        if not _ok(judged): return user
        result = TF._again(kg, judged, passing=True) if TF._on_pass(said) else judged[0]; base = '지금 듣는 과목을 모두 통과하면 ' if result is not judged[0] else ''
        rows = _rows(result); left = float((rows.get('졸업 잔여학점') or {}).get('부족') or 0); ge, major = float(result['학점 합계']['교양 이수']), float(result['학점 합계']['전공'])
        if not left:
            row = LF._fill_with(kg, (result, judged[1]), kind)
            if not row: return user
            sel['넘긴 학점으로 셈'] = True; return _say(user, row['계산'], str(row['답']).replace('. ' + GX.USUAL, '').replace(GX.USUAL, ''), '남은 졸업학점을 %s으로 채워도 되는지 묻는다' % kind, 별도로_모자란_요건=row.get('졸업학점과 별도로 아직 모자란 요건'))
        other = [x for x in TF._lacks(result) if not x.startswith(('졸업학점', '졸업 잔여학점'))]; what = '%s모자란 졸업 잔여학점 %s학점' % (base, _n(left))
    else:
        got = next((g for g in (TF._breakdown(t) for t in reversed([str(x) for x in said[:-1]][-3:])) if g and g.get('교양') is not None and g.get('자유선택') is not None and (g.get('전공') is not None or g.get('전공선택') is not None and g.get('전공필수') is not None)), None)
        other, what = [], '졸업 잔여학점(자유선택 자리 %s학점)' % _n(need['자유선택']); left, ge, major = None, None, None
        if got:
            ge = float(got['교양']); major = float(got['전공']) if got.get('전공') is not None else (need['전공필수'] if got['전공필수'] == '모두' else float(got['전공필수'])) + float(got['전공선택'])
            left = max(0, need[None] - min(ge, cap) - major - float(got['자유선택'])); what = '130학점까지 모자란 %s학점' % _n(left)
            if not left: return user
    if kind == '자유선택': text = '됨 — %s은 자유선택 과목으로 채움' % what
    elif kind == '전공':
        gap = max(0, need['전공'] - major) if major is not None else 0
        text = '됨 — %s전공을 %s학점보다 더 들은 학점이 %s을 채운 것으로 셈함' % ('전공 %s학점을 먼저 채우고(%s학점 모자람), ' % (_n(need['전공']), _n(gap)) if gap else '전공 %s학점은 이미 채웠으므로 ' % _n(need['전공']) if major is not None else '', _n(need['전공']), what)
    else:
        room = cap - max(ge if ge is not None else need['교양'], need['교양']); first = '먼저 교양 %s학점을 채우고(%s학점 모자람), ' % (_n(need['교양']), _n(need['교양'] - ge)) if ge is not None and ge < need['교양'] else ''
        if room <= 0: text = '안 됨 — 교양은 %s학점까지만 졸업학점으로 인정되는데 이미 다 채움. %s은 전공이나 자유선택으로 채워야 함' % (_n(cap), what)
        elif left is not None and room >= left: text = '됨 — %s%s은 교양 과목으로 채워도 됨(교양은 %s학점까지 인정)' % (first, what, _n(cap))
        else: text = '일부만 됨 — %s교양은 %s학점까지만 인정되므로 %s 가운데 %s학점까지만 교양으로 채움%s' % (first, _n(cap), what, _n(room), '. 나머지 %s학점은 전공이나 자유선택으로 채워야 함' % _n(left - room) if left is not None else '. 나머지는 전공이나 자유선택으로 채워야 함')
    sel['넘긴 학점으로 셈'] = True
    apart = [x for x in other if (x.startswith(('교양', '기초교양', '균형교양', '확대교양')) if kind == '전공' else x.startswith('전공') if kind == '교양' else True)]
    if apart and text.startswith('됨') and re.search(r'전부|모두|다\s|몽땅|싹|올인|만\s*(?:들|채)', str(said[-1])): text = '전부는 안 됨 — %s은 %s으로 채울 수 있지만(%s), %s은 그 요건에 맞는 과목으로 따로 채워야 함' % (what, kind, text[4:], ', '.join(re.sub(r'\s*(?:모자람|빠짐)$', '', x) for x in apart)); other = [x for x in other if x not in apart]
    if text.startswith('됨 — ') and kind != '자유선택': text = '됨 — %s 과목으로 채울 수 있음. %s' % (kind, text[4:])
    user = {k: v for k, v in user.items() if k != '앞 대화'}   # 앞 답의 '자유선택 교과목으로만'을 따라가 계산과 거꾸로 답함
    return _say(user, '%s을 %s 과목으로 채울 수 있는지' % (what, kind), text, '졸업까지 모자란 학점을 %s으로 채워도 되는지 묻는다' % kind, 이와_별도로_모자란_요건=other)


# ── 성적표에서 고르고 세기(P426) ──
_FAILED = re.compile(r'(?<![A-Za-z])[Ff](?![A-Za-z])|에프|낙제')
_LOST = re.compile(r'다시\s*(?:들|이수)|재수강|남아|남은|남았|아직|메꾼|메운')
def _lost_ask(q): return bool(_FAILED.search(q) and _LOST.search(q) and re.search(r'몇|뭐|있|어떤|무슨|알려', q) and not re.search(r'면(?!\S*면제)|해야|(?:재수강|다시\s*들\S*)\s*(?:되|돼|가능|할\s*수)|필수', q))
def _lost(kg, user, sel, said, judged):
    """'F 받은 게 지금 몇 개나 남아 있나요? 다시 들어서 딴 건 빼고요' — 뒤에 다시 이수한 F까지 셈하고 W 과목을 섞음."""
    q = str(said[-1])
    if not judged or not _lost_ask(q): return user
    cs = judged[1]; got = {str(c.get(k)) for c in cs if _grade(c) in G.PASS_GRADES for k in ('학수번호', '과목명')}; f = [c for c in cs if _grade(c) == 'F']; seen = {}
    for c in f: seen.setdefault(str(c.get('과목명')), c)
    left = [n for n, c in seen.items() if n not in got and str(c.get('학수번호')) not in got]; done = [n for n in seen if n not in left]
    if not f: return user
    return _say(user, '성적이 F인 과목 가운데 다시 이수하지 않은 것', ('%d과목 — %s' % (len(left), ', '.join('%s(%s학점, %s)' % (n, _n(seen[n].get('학점') or 0), str(seen[n].get('이수구분') or '').split('-')[0]) for n in left)) if left else '없음(0과목)'), 'F를 받고 아직 다시 이수하지 않은 과목을 묻는다', **{'F 뒤에 다시 이수해 학점을 얻은 과목': ', '.join(done)})


def _must_left(kg, user, sel, said, judged):
    """'F 과목까지 합쳐서 필수는 몇 개 남은 거예요?' — 남은 전공필수 5과목을 '학점을 얻지 못한 과목 5개'로 답함."""
    q = str(said[-1])
    if not _ok(judged) or sel.get(TARGET_KEY) not in (OWN, BOTH) or not re.search(r'필수|전필', q) or not re.search(r'몇\s*(?:개|과목)', q) or '남' not in q or re.search(r'교양|통과|패스|붙|학년|학기|면\s|전선|선택', q): return user
    r = _rows(judged[0]).get('전공필수 과목') or {}; gone = [str(x) for x in r.get('빠진 과목') or []]
    if not gone: return user
    cs = [(x, re.sub(r'\([^()]*학점\)$', '', x)) for x in gone]; on = {str(c.get('과목명')) for c in judged[1] if not _grade(c)}
    say = [x if '학점)' in x else '%s(%s학점)' % (x, _n(next((k['attrs'].get('credits') or 0 for k in kg.courses.values() if k['name'] == n), 0))) for x, n in cs]
    return _say(user, '아직 이수하지 않은 전공필수 과목 수', '%d과목 — %s' % (len(say), ', '.join(say)), '남은 전공필수 과목의 수를 묻는다', 이_가운데_지금_듣는_중=', '.join(n for _x, n in cs if n in on))


def _took_one(q, courses):
    f = _flat(q); hit = {str(c.get('과목명')) for c in courses if len(_flat(c.get('과목명'))) >= 3 and _flat(c.get('과목명')) in f}; hit = {n for n in hit if not any(n != m and _flat(n) in _flat(m) for m in hit)}
    return next(iter(hit)) if len(hit) == 1 else None


def _graded(kg, user, sel, said, judged):
    """'(알고리즘 D+인데 학점은 되나) 공업수학은요 그것도 비슷한데' — D0의 뜻이 없다고 확인하지 못했다고 함. 성적표에 이수로 셈한 과목이다."""
    q, read = str(said[-1]), str(sel.get('question_resolved') or '')
    if not judged or sel.get(TARGET_KEY) not in (OWN, BOTH) or len(_flat(q)) > 24 or not re.search(r'성적', read) or not re.search(r'학점(?:으로|이|은|을)?\s*(?:인정|취득|되|얻)|이수(?:한\s*것)?(?:으로)?\s*(?:인정|처리)', read) or re.search(r'재수강|평점|몇\s*학점', q): return user
    name = _took_one(q, judged[1]); mine = [c for c in judged[1] if str(c.get('과목명')) == name]; c = next((c for c in mine if _grade(c) in G.PASS_GRADES), mine[-1] if mine else None)
    mark = re.search(r'(?<![A-Za-z])([A-DFWP][+0]?)(?![A-Za-z])', q)
    if not c or not _grade(c) or mark and mark[1] != _grade(c): return user
    if _grade(c) in G.PASS_GRADES: text = '인정됨 — %s은 %s로 이수한 것으로 세고 %s학점을 얻음(이수구분 %s)' % (name, _grade(c), _n(c.get('학점') or 0), c.get('이수구분'))
    else: text = '인정되지 않음 — %s은 %s라 학점을 얻지 못함' % (name, _grade(c))
    return _say(user, '%s의 성적이 학점으로 인정되는지' % name, text)


_NOT_HAD = re.compile(r'(?:안|못)\s*(?:들|듣|이수|딴)|(?:이수|수강)하지\s*(?:않|못)|듣지\s*(?:않|못)|미이수')
def _level(text):
    m = re.search(r'(?<![\d.\-])([1-4])\s*-\s*([12])(?![\d.\-])\s*(?:학기\S?\s*)?(?:에\s*)?(?:전공|전필|전선|과목|꺼|거)', text) or re.search(r'([1-4])\s*학년(?:\s*([12])\s*학기)?', text) or re.search(r'(?<![\d.\-])([1-4])\s*-\s*([12])(?![\d.\-])', text)
    return (m[1], m[2]) if m else None
def _not_had(kg, user, sel, said, judged):
    """'(4학년 전선 중 들은 거랑 듣는 거 몇 개?) 안들은건'·'(2학년 2학기 전공) 그 학기 전공인데 아직 안 들은 건요?' — 편성표에서 이수한 과목을 뺀 목록을 받지 못함."""
    q, read = str(said[-1]), str(sel.get('question_resolved') or ''); at = _level(q) or _level(read); ask = q + ' ' + read
    if not at or not _ok(judged) or sel.get(TARGET_KEY) not in (OWN, BOTH) or not _NOT_HAD.search(q) or not re.search(r'전공|전필|전선', ask) or re.search(r'교양|균교|졸업|괜찮|되나|돼|(?:들|듣)\S{0,2}(?:면|도\s)|몇\s*학점|학점\s*(?:은|이)|언제|왜|(?:들|듣)\S{0,2}(?:든|거나)|로드맵|체계도', q) or len(_flat(q)) > 40: return user
    if len({m for m in re.findall(r'([1-4])\s*학년', ask)}) > 1: return user
    y, t = at; must, elect = bool(re.search(r'전공\s*필수|전필|(?<!전공)필수', q)), bool(re.search(r'전공\s*선택|전선', q))
    if re.search(r'(?:전필|전공\s*필수|필수|전선|전공\s*선택)\s*(?:(?:도|까지)\s*(?:같이|함께|포함|다)|포함|랑\s*같이)', q): must = elect = True   # '전필도 같이' = 전공 모두
    if not must and not elect and '전공' not in q: must, elect = bool(re.search(r'전공\s*필수|전필', read)), bool(re.search(r'전공\s*선택|전선', read))
    kinds = ['전공필수'] if must and not elect else ['전공선택'] if elect and not must else ['전공필수', '전공선택']
    pool = [c for c in kg.courses.values() if c['attrs'].get('classification') in kinds and (y in str(c['attrs'].get('year')).split('.') or '전' in str(c['attrs'].get('year'))) and (not t or t in re.findall(r'\d', str(c['attrs'].get('term') or '')))]
    if not pool: return user
    st = {c['id']: GL._state_of(kg, c, judged[1]) for c in pool}; name = lambda c: c['name'] + ('(%s)' % c['attrs']['classification'] if len(kinds) > 1 and c['attrs']['classification'] == '전공필수' else '')
    only = [c for c in pool if str(c['attrs'].get('year')) == y]; many = [c for c in pool if c not in only]
    left = [name(c) for c in only if st[c['id']] == '아직 이수하지 않음']; on = [name(c) for c in pool if '중' in st[c['id']]]; wide = ['%s(%s학년)' % (name(c), str(c['attrs']['year']).replace('.', '·')) for c in many if st[c['id']] == '아직 이수하지 않음']
    where = '%s학년%s에 편성된 %s' % (y, ' %s학기' % t if t else '', '·'.join(kinds) if len(kinds) == 1 else '전공')
    if '지금' in read and '수강' in read and '않' not in read: return user
    return _say(user, '%s 과목 가운데 아직 이수하지 않은 것' % where, '%d과목 — %s' % (len(left), ', '.join(left)) if left else '없음(지금 듣는 과목을 빼면 모두 이수함)' if on else '없음(모두 이수함)', '%s 과목 가운데 아직 듣지 않은 과목이 무엇인지 묻는다' % where, 지금_듣는_중=', '.join(on), 여러_학년에_함께_편성된_과목_가운데_이수하지_않은_것=', '.join(wide))


def _trait_had(kg, user, sel, said, judged):
    """'나 그 능력이 주인 과목 또 뭐 들었어' — 전공능력으로 조회한 과목이 물은 항목에 붙지 않아 1과목뿐이라고 답함."""
    q = str(said[-1]); box = user.get('물은 항목') if isinstance(user.get('물은 항목'), dict) else {}
    if not judged or sel.get(TARGET_KEY) not in (OWN, BOTH) or GL.MIXED in user or GL.MIXED in box or not re.search(r'들[었은]|이수|수강|들었', q): return user
    if any(str(r.get('계산')).startswith('편성표') or '0과목' in str(r.get('답')) for r in user.get('계산') or [] if isinstance(r, dict)): return user
    nodes = [kg.courses[c] for c in dict.fromkeys((sel.get('cypher_result') or {}).get('전체 과목코드') or []) if c in kg.courses]; got = GL._beyond(kg, sel, nodes, judged[1]) if nodes else {}
    if not got: return user
    v = got[GL.MIXED]; had = v.get('이수함') or []; what = str(sel.get('cypher_meaning') or '조회한 조건에 맞는 과목').strip(); want = '아직 이수하지 않음' if _NOT_HAD.search(q) else '이수함'; hit = v.get(want) or []
    return _say(user, '%s — 이 가운데 %s' % (what, '이수한 과목' if want == '이수함' else '이수하지 않은 과목'), '%d과목 — %s' % (len(hit), ', '.join(hit)) if hit else '없음(0과목)', None, 지금_듣는_중=v.get('지금 듣는 중'))


_DROP = re.compile(r'(?:떨어지|떨어진다|못\s*붙|불합격하|낙제하|(?<![A-Za-z])[Ff]\s*(?:가|를|로)?\s*(?:뜨|맞으|받으|나오)|망하|망치|드랍하|드롭하|빵꾸\s*나|펑크\s*나|패스\s*못\s*하|통과\s*못\s*하)(?:면|시)')
_ALL_BUT = re.compile(r'\s*(?:만)?\s*(?:빼고|빼곤|말고|제외하고|제외하면)\s*(?:나머지\S*\s*)?(?:다|전부|모두|싹|나머지)\s*(?:통과|패스|합격|이수|붙)\S*')
def _only_fail(kg, user, sel, said, judged):
    """'지식재산권법만 떨어지면 뭐가 부족해져요?' — 떨어지는 것을 '통과한다'로 읽어 지금 모자란 것을 모두 늘어놓음."""
    q = str(said[-1])
    at = _DROP.search(q) or _ALL_BUT.search(q)   # '졸업논문 빼고 다 통과하면 졸업 돼?'도 같은 셈
    if not _ok(judged) or not at or not re.search(r'부족|모자|졸업|어떻게|어케|되|돼|몇|뭐', q[at.end():] + ' '): return user
    head = _flat(q[:at.start()]); on = [c for c in judged[1] if not _grade(c)]; hit = [c for c in on if len(_flat(c.get('과목명'))) >= 3 and _flat(c.get('과목명')) in head]
    if not hit or len(hit) == len(on) and len(on) > 1: return user
    result, courses = judged; adm = (result.get('범위') or {}).get('입학연도'); go = lambda cs: G.judge(kg, {'department': None, 'admission_year': adm, 'courses': cs, 'wagle_summary': {}})
    all_ = go([dict(c, 성적='P') if not _grade(c) else c for c in courses]); then = go([dict(c, 성적='F' if c in hit else 'P') if not _grade(c) else c for c in courses])
    if then.get('결론') == '판정하지 않음': return user
    a, b = TF._lacks(all_), TF._lacks(then); new = [x for x in b if x not in a]; names = ', '.join(str(c['과목명']) for c in hit); same = [x for x in a if x in b]
    ask = '졸업' in q and bool(new or same)   # '졸업논문만 빼고 다 패스하면 졸업 가능?'
    return _say(user, '듣는 과목 가운데 %s만 빼고 나머지를 모두 통과했을 때%s' % (names, ' 졸업할 수 있는지' if ask else ''), ('안 됨 — ' if ask else '') + ('새로 모자라게 되는 것: %s. 졸업학점은 %s(기준 %s)' % (', '.join(new), TF._total(then).get('학생'), TF._total(then).get('기준')) if new else '새로 모자라게 되는 요건 없음 — 졸업학점 %s' % TF._total(then).get('학생')),
                '%s만 빼고(통과하지 못하고) 나머지를 모두 통과했을 때를 묻는다' % names, 이_과목과_관계없이_이미_모자란_것=', '.join(same))


_PART = {'교양': ('기초교양', '균형교양', '확대교양'), '전공': ('전공필수', '전공선택')}
def _status(kg, user, sel, said, judged):
    """'제 교양 이수 현황 좀 알려주세요' — 확대교양 학점을 빠뜨림. 구분마다의 학점을 함께 준다."""
    q = str(said[-1]); kinds = [k for k in _PART if re.search(r'(?<!기초)(?<!균형)(?<!확대)(?<!기초 )(?<!균형 )(?<!확대 )' + k + r'(?!\s*(?:필수|선택))', q)]
    if not _ok(judged) or sel.get(TARGET_KEY) not in (OWN, BOTH) or len(kinds) != 1 or not re.search(r'현황|상황|상태|어디까지|진행|정리|요약', q) or re.search(r'영역|학기|학년|통과|면\s', q): return user
    k = kinds[0]; s, r = judged[0]['학점 합계'], _rows(judged[0]).get(k + ' 학점') or {}; gone = [x for x in TF._lacks(judged[0]) if any(x.startswith(p) for p in (*_PART[k], '교양 잔여' if k == '교양' else '전공', *(('미래설계', 'AI융합기초', '열린사고와표현', '글로벌의사소통') if k == '교양' else ())))]
    row = {'계산': '%s 이수 현황' % k, '답': '%s %s학점 이수 — %s. 기준 %s' % (k, _n(s['교양 이수' if k == '교양' else '전공']), ', '.join('%s %s학점' % (p, _n(s.get(p) or 0)) for p in _PART[k]), '%s까지 %s학점 부족' % (r.get('기준'), _n(r['부족'])) if r.get('부족') else '%s 충족' % r.get('기준'))}
    if gone: row['아직 모자란 것'] = ', '.join(gone)
    return LF._row(user, row, '%s — %s의 구분마다 이수한 학점까지 빠짐없이 쓴다. %s' % (q.strip(), k, _ANS))


def _total_with(kg, user, sel, said, judged):
    """'(이번 학기 다 붙으면 … 탁구 들은 거 치면 채워져?) 총학점은 그럼 몇이 돼' — 지금까지 딴 것만 센 값을 기준을 밝히지 않고 답함."""
    q = str(said[-1]); f = _flat(q)
    if not _ok(judged) or not re.fullmatch(r'(?:그럼|그러면|근데)?(?:총|전체|졸업|인정)?학점(?:은|도|이)?(?:그럼|그러면|이제)?(?:요|어떻게|어케|몇|얼마)?\S{0,8}', f) or re.search(r'교양|전공|남|부족|더', f): return user
    add = [n for o in sel.get('물은 것') or [] if isinstance(o, dict) and isinstance(o.get('가정'), dict) and not o['가정'].get('뺄 과목') for n in o['가정'].get('더할 과목') or []]
    if not add and len(said) > 1: add = SC.supposed(kg, str(said[-2]), [])
    cs = [next((c['attrs'] for c in kg.courses.values() if n in (c['name'], c['attrs'].get('name_printed'))), None) for n in dict.fromkeys(add)]
    if not cs or not all(cs) or not any(not _grade(c) for c in judged[1]) or any(str(c.get('과목명')) in add for c in judged[1]): return user
    adds = [(str(c['classification']), float(c.get('credits') or 0)) for c in cs]; num = lambda p, a: str(TF._total(TF._again(kg, judged, a, passing=p)).get('학생')).replace('학점', ''); what = ', '.join(dict.fromkeys(add))
    return _say(user, '%s까지 넣은 총 인정 학점' % what, '지금 듣는 과목까지 모두 통과하면 %s학점(%s 없이 %s학점), 지금까지 딴 것만 세면 %s학점(%s 없이 %s학점). 졸업 기준은 %s' % (num(True, adds), what, num(True, []), num(False, adds), what, num(False, []), TF._total(judged[0]).get('기준')), '%s까지 넣었을 때의 총 학점을 묻는다. 두 값을 기준과 함께 모두 쓴다' % what)


def _without(kg, user, sel, said, judged):
    """'(4학년 과목 뭐뭐 있어?) 저 그거 하나도 안 듣고 졸업학점 채우는 것도 되나요?' — 더할 과목·뺄 과목을 반씩 섞어 안 된다고 답함."""
    q, read = str(said[-1]), str(sel.get('question_resolved') or ''); m = re.search(r'([1-4])\s*학년[^?.!]{0,16}전공', read)
    if not m or not _ok(judged) or not re.search(r'하나도|전혀|다\s*안|아예|한\s*과목도|(?:전공|과목|그거|그것)\S{0,2}\s*안\s*(?:듣고|들어도|듣고도)', q) or re.search(r'하나(?!도)|한\s*과목(?!도)|몇\s*(?:개|과목)|일부|만\s*안', q) or not re.search(r'안\s*(?:듣|들)|않', q) or not re.search(r'졸업|채우|채워', q) or re.search(r'교양|학기', q): return user
    y = m[1]; pool = [c for c in kg.courses.values() if str(c['attrs'].get('classification')).startswith('전공') and str(c['attrs'].get('year')) == y]; out = [c for c in pool if GL._state_of(kg, c, judged[1]) != '이수함']
    must = [c['name'] for c in out if c['attrs']['classification'] == '전공필수']; rows = _rows(judged[0]); gap = float((rows.get('전공 학점') or {}).get('부족') or 0); need = float((rows.get('전공선택 학점') or {}).get('부족') or 0); need = max(need, gap - sum(float(c['attrs'].get('credits') or 0) for c in kg.courses.values() if c['attrs'].get('classification') == '전공필수' and GL._state_of(kg, c, judged[1]) != '이수함'))
    rest = sum(float(c['attrs'].get('credits') or 0) for c in kg.courses.values() if c['attrs'].get('classification') == '전공선택' and str(c['attrs'].get('year')) != y and GL._state_of(kg, c, judged[1]) != '이수함')
    if need > rest: free = '전공선택은 %s학점이 모자란데 다른 학년 과목만으로는 %s학점뿐이라 일부는 들어야 함' % (_n(need), _n(rest))
    elif need: free = '나머지 %s학년 전공선택은 안 들어도 됨 — 모자란 전공선택 %s학점은 다른 학년 과목으로 채울 수 있음' % (y, _n(need))
    else: free = '나머지 %s학년 전공선택은 안 들어도 됨 — 전공 학점은 이미 채움' % y
    return _say(user, '%s학년에 편성된 전공을 하나도 듣지 않고 졸업학점을 채울 수 있는지' % y, ('%s은 전공필수라 꼭 이수해야 함. %s' % (', '.join(must), free) if must else free), '%s학년 전공을 듣지 않아도 되는지 묻는다' % y, **({'지금 졸업학점': '%s(기준 %s)' % (TF._total(judged[0]).get('학생'), TF._total(judged[0]).get('기준'))}))


_GRADE_ASK = re.compile(r'^(?:그거|그과목|그건|그럼|근데|아)*(?:내|제|나)?(?:성적|점수)(?:은|이|도)?(?:뭐|머|몇|어떻게|어케|얼마|무엇)\S{0,10}$|^(?:그거|그과목|그건)(?:은|이)?(?:몇점|뭐받|성적)\S{0,10}$')
def _grade_of(kg, user, sel, said, judged):
    """'(컴공 전공은 자료구조 하나뿐이죠?) 성적이 뭐였더라' — 앞에서 말한 한 과목의 성적을 물었는데 전 과목의 성적 분포를 답함."""
    if not judged or len(said) < 2 or not _GRADE_ASK.match(re.sub(r'[?？.~!]', '', _flat(said[-1]))): return user
    name = _took_one(str(said[-2]), judged[1]); mine = [c for c in judged[1] if str(c.get('과목명')) == name]
    if not mine: return user
    return _say(user, '%s의 성적' % name, ', '.join('%s — %s(%s-%s학기, %s학점)' % (name, _grade(c) or '아직 없음(듣는 중)', c.get('년도'), c.get('학기'), _n(c.get('학점') or 0)) for c in mine), '앞에서 말한 과목 %s의 성적을 묻는다' % name)


# ── 규정·편성표(P425·P427·P428) ──
def _retake(kg, user, sel, said, judged):
    """'근데 c+도 재수강이 되긴해?' — 전공필수만 재수강된다고 적혀 있다며 교양은 확인할 수 없다고 함. 재수강하면 먼저 이수한 기록을 지운다는 답은 과목을 가리지 않는다."""
    q = str(said[-1]); m = re.search(r'(?<![A-Za-z])([A-Da-d](?:\+|0|쁠|제로)?|[Pp])(?![A-Za-z])', q)
    if not re.search(r'(?:재수강|재이수)[^?.!]{0,14}?(?:되|돼|됨|가능|할\s*수|몇\s*점)|몇\s*점[^?.!]{0,10}?재수강', q) or not (m or re.search(r'몇\s*점|(?:무슨|어떤)\s*성적|성적\s*(?:제한|조건|기준)', q)) or re.search(r'두\s*번|중복|학점\s*(?:은|이|도)|몇\s*번|횟수|F|f|에프|기록|평점|바뀌|지워|해야|할까', q): return user
    return _say(user, '%s 과목을 재수강할 수 있는지' % (m[1].upper() if m else '그 성적의'), '재수강 자체는 됨 — 다시 들으면 먼저 이수한 기록은 지워지고 학점은 한 번만 셈(학사담당자 확인). 다만 %s처럼 어떤 성적까지 재수강할 수 있는지, 성적 조건은 자료에 없음' % (m[1].upper() if m else '몇 점'), '그 성적으로도 재수강이 되는지 묻는다')


def _recommended(kg, user, sel, said, judged):
    """'(학과 권장 교과목) 그거 안들으면 졸업 못하는거였음?' — 필수가 아니라면서 졸업학점에도 들어가지 않는다고 덧붙임."""
    q = str(said[-1])
    if 'CS.RECOMMENDED' not in (sel.get('nodes') or []) or not re.search(r'안\s*(?:들|듣)|이수하지\s*않', q) or not re.search(r'졸업|되|돼|괜찮|문제', q): return user
    yes = bool(re.search(r'(?:들어도|들어두|듣고도|않아도)', q))
    return _say(user, '학과 권장 교과목 3과목(컴퓨터개론·컴퓨터프로그래밍·공업수학)을 듣지 않아도 졸업할 수 있는지', '%s — 학과가 권장하는 과목이고 졸업 필수 과목이 아님. 듣지 않아도 졸업 요건에 문제가 없고, 들으면 균형교양 학점으로 졸업학점에 들어감' % ('네, 듣지 않아도 됨' if yes else '아니요, 듣지 않아도 졸업할 수 있음'))


def _marked(kg, user, sel, said, judged):
    """'자연공학계열을위한인공지능입문 들은걸로 AI융합기초 채워진거 맞아요?' — 확인하지 못하는 까닭(계열 표시)을 말하지 않음."""
    q = str(said[-1])
    if (kg.curriculum or {}).get('학과') != USUAL_DEPT: return user   # 다른 학과 자료의 계열은 알지 못함
    if not re.search(r'채워|채운|채웠|인정|되|돼|된|됐|됨|맞|충족|들어가', q) or re.search(r'면제|몇\s*학점', q): return user
    for c in kg.claims.get('R.GE.BASIC.AI') or []:
        if c.get('관계') != '선택 대상' or not c.get('조건') or not isinstance(c.get('값'), list): continue
        hit = [x for x in c['값'] if _flat(x) in _flat(q)] or ([x for x in c['값'] if judged and 'AI융합기초' in _flat(q) and any(_flat(k.get('과목명')) == _flat(x) and _grade(k) in G.PASS_GRADES for k in judged[1]) and (_rows(judged[0]).get('AI융합기초') or {}).get('결과') == '확인하지 못함'])
        if hit and '계열' in _flat(q).replace(_flat(hit[0]), ''): return user   # 학생이 계열을 말했으면 근거로 답한다
        if hit:
            who = [kg.name(i) for i in c['조건']]; sel['보통 이렇게 봄'] = '계열'
            text = ('보통 채워지는 것으로 봄 — %s은 AI융합기초에서 고르는 과목이고 "%s" 대상으로 적혀 있는데, 컴퓨터공학과는 보통 %s로 봄' if USUAL_FIELD in who else '보통 채워지지 않는 것으로 봄 — %s은 "%s" 대상으로 적혀 있는데, 컴퓨터공학과는 보통 %s로 봄. 대상이 아닌 계열의 학생이 들었을 때 인정되는지는 자료에 적혀 있지 않음') % (hit[0], ', '.join(who), USUAL_FIELD)
            return _say(user, '%s(으)로 AI융합기초가 채워지는지' % hit[0], text + '(컴퓨터공학과의 계열은 교육과정 자료에 적혀 있지 않음)', '이 과목으로 AI융합기초가 채워지는지 묻는다')
    return user


def _field(kg, user, sel, said, judged):
    """'컴공이 이공계열이야?'·'인공지능입문 두 개 중에 컴공은 뭐 들어?' — 자료에 계열이 없다고만 하고 끝냄(12-29 사용자)."""
    q = str(said[-1]); f = _flat(q)
    if (kg.curriculum or {}).get('학과') != USUAL_DEPT or re.search(r'원문|자료에|찍혀|적혀|써\s*있|명시|표기|나와\s*있', q) or len(f) > 60: return user
    us = r'(?:컴공|컴퓨터공학과?|우리\s*(?:과|학과)|저희\s*(?:과|학과)?)'
    if re.search(us + r'\S{0,3}\s*(?:은|는|이|가|도)?\s*(?:이공|자연|공학|인문|문과|이과|무슨|어느|어떤)\s*(?:계열|계|쪽)?\S{0,3}\s*(?:이야|야|인가|인지|인거|맞|에\s*(?:들|속)|이에요|예요|임|이지|\?|$)', q) and re.search(r'계열|이공|이과|문과', q) and '과목' not in q and '입문' not in q:
        sel['보통 이렇게 봄'] = '계열'; return _say(user, '컴퓨터공학과의 계열', '보통 %s로 봄 — 교육과정 자료에는 컴퓨터공학과의 계열이 적혀 있지 않음' % USUAL_FIELD, '컴퓨터공학과가 어느 계열인지 묻는다')
    if '인공지능입문' in f and re.search(r'둘\s*중|두\s*(?:개|과목)?\s*중|중에|어느|어떤|뭐|머|무엇', q) and re.search(us + r'|저는|나는|제가|내가', q) and not re.search(r'학점|학기|학년|학수번호|뜻|다른', q):
        by = {kg.name(i): c['값'] for c in kg.claims.get('R.GE.BASIC.AI') or [] if c.get('관계') == '선택 대상' and c.get('조건') and isinstance(c.get('값'), list) for i in c['조건']}; free = [x for c in kg.claims.get('R.GE.BASIC.AI') or [] if c.get('관계') == '선택 대상' and not c.get('조건') and isinstance(c.get('값'), list) for x in c['값']]
        if USUAL_FIELD in by and free: sel['보통 이렇게 봄'] = '계열'; return _say(user, '계열별 인공지능입문 가운데 컴퓨터공학과 학생의 과목', '둘 가운데서는 %s — "%s" 대상으로 적혀 있고 컴퓨터공학과는 보통 %s로 봄(자료에는 컴퓨터공학과의 계열이 적혀 있지 않음). 꼭 이 과목일 필요는 없고 %s 가운데 하나를 들어도 됨(AI융합기초는 1과목만 이수)' % (', '.join(by[USUAL_FIELD]), USUAL_FIELD, USUAL_FIELD, ', '.join(free)), '계열별 인공지능입문 가운데 어느 것인지 묻는다')
    return user


_RELEASE = re.compile(r'해제|해당|면제|적용|해야|들어가|들어도|구간|걸려|걸리|의무|필요|안\s*(?:들|듣|해)|못\s*(?:채|들|했)|풀리|풀렸')
def _outside_paren(kg, user, sel, said, judged):
    """'(05학번) 현장실습 4학점 해제도 저한테 해당돼요?' — 해당된다/확정할 수 없다를 엇갈려 답함(P423). 괄호 연도를 보통 입학연도로 보면 정해진다(12-29 사용자)."""
    q, v = str(said[-1]), _clauses(user) or {}; y = (sel.get('slots') or {}).get('admission_year'); read = q + ' ' + str(sel.get('question_resolved') or '')
    if type(y) is not int or y >= kg.curriculum['연도'] or not v or v.get('이 연도 구간의 같은 주제 조항') or not _RELEASE.search(read) or re.search(r'설계|MSC|전문\s*교양|심층|캡스톤|capstone|학과\s*지정|전공|뜻|의미|기준이|입학\S*\s*기준|몇\s*학년도|몇\s*학번|어느\s*(?:학번|학년도|해)|언제', q, re.I): return user
    hit = [(n, p) for n in kg.nodes.values() if str(n.get('id')).startswith('TI.') for p in [re.search(r'\((\d{4})~(\d{4})학년도\)', str(n.get('name')))] if p and any(w in _flat(read) and w in _flat(n['name']) for w in ('현장실습', '한국사'))]
    if len(hit) != 1 or int(hit[0][1][1]) <= y <= int(hit[0][1][2]) or str(y) not in q + ' '.join(str(x) for x in said) and str(y)[2:] not in q + ' '.join(str(x) for x in said): return user
    n, p = hit[0]; name = re.sub(r'^\[[^\]]*\]\s*|\s*(?:이수\s*)?해제\(.*$', '', str(n['name'])).strip(); sel['보통 이렇게 봄'] = '괄호 연도'
    return _say(user, '%d학번이 "%s" 해제 대상인지' % (y, name), '보통 해제 대상이 아닌 것으로 봄 — 해제 조항에 적힌 연도(%s~%s학년도)를 보통 입학연도로 보는데 %d년 입학은 그 안에 들지 않음. 이 연도의 뜻은 교육과정 자료에 설명이 없고, %d학번이 이 요건을 실제로 채워야 하는지도 자료에 적혀 있지 않음' % (p[1], p[2], y, y), '이 해제가 %d학번에게도 해당되는지 묻는다' % y)


def _among(kg, user, sel, said, judged):
    """'(2학년 2학기 전공 10과목) 거기서 전필은 뭐야' — 앞 답의 과목에서 고른 값을 받고도 전공필수 9과목을 모두 늘어놓음."""
    row = next((r for r in user.get('계산') or [] if isinstance(r, dict) and re.match(r'앞 답에 나온 과목 \d+개 가운데', str(r.get('계산')))), None)
    if not row or judged or not re.match(r'\s*(?:그럼|그러면)?\s*(?:거기서?|거기에서|그\s*중에?서?|이\s*중에?서?|그\s*가운데|여기서)', str(said[-1])) or len(_flat(said[-1])) > 20: return user
    return _say(user, row['계산'], row['답'], '앞 답에 나온 과목 가운데서만 고르라는 말이다')


def _clauses(user):
    e = next((x for x in user.get('근거') or [] if isinstance(x, dict) and x.get('항목') == '연도별 경과조치' and isinstance(x.get('값'), dict)), None); return e['값'] if e else None


def _released(kg, user, sel, said, judged):
    """'(19학번) 심층상담도 두 번밖에 안 했어요' — 6회 요건이 해제됐는데 충족을 판단할 수 없다고 유보하거나 2026 기준과 견줌."""
    q, v = str(said[-1]), _clauses(user) or {}; y = (sel.get('slots') or {}).get('admission_year')
    if type(y) is not int or y >= kg.curriculum['연도'] or not re.search(r'해야|돼야|그대로|밖에|안\s*(?:했|해|들|채)|못\s*(?:했|들|채)|괜찮|되나|되는|필요|남|면제|해제|아직|채워|들어야|의무|필수', q): return user
    if re.search(r'언제|몇\s*(?:번|회)\s*(?:해|들|받|이수)|왜|뜻|무슨|어떤|뭔지|뭐(?:예|에|야|지|임|냐|\s*말)|무엇|말하는', q) or re.search(r'한국사|현장\s*실습|캡스톤|capstone|후속|전필|전공\s*(?:필수|선택)|전선', q, re.I): return user   # 요건을 둘 이상 견주거나 뜻을 묻는 것은 근거로 답한다
    word = next((k for k in ('심층상담', 'MSC', '전문교양', '설계학점', '학과지정') if k.lower() in _flat(q).lower()), None)
    if not word: return user
    hit = [c for c in v.get('이 연도 구간의 같은 주제 조항') or [] if c.get('효과') == '이수 해제' and word in _flat(c.get('항목')) and not re.search(r'\(\d{4}~\d{4}학년도\)', str(c.get('항목')))]
    if len(hit) != 1: return user
    name = re.sub(r'^\[[^\]]*\]\s*|\s*(?:이수\s*)?해제$', '', str(hit[0]['항목'])).strip(); cnt = re.search(r'(한|두|세|네|다섯|\d+)\s*(?:번|회)\s*밖에', q)
    return _say(user, '%d학번이 %s 요건을 채워야 하는지' % (y, word), '채우지 않아도 됨 — %d학번이 드는 교육과정에서 "%s" 요건은 해제됨(19쪽 경과조치)%s' % (y, name, '. %s만 했어도 이 요건 때문에 문제가 되지 않음' % re.sub(r'\s*밖에$', '', cnt[0]) if cnt else ''), '예전 교육과정의 %s 요건이 그대로인지 묻는다' % word)


def _no_row(kg, user, sel, said, judged):
    """'(23학번은 해제) 25학번 후배도 똑같아?' — 19쪽 표에 2025 행이 없는 것을 '적용 대상이 아니다'로 단정함."""
    q, v = str(said[-1]), _clauses(user); y = (sel.get('slots') or {}).get('admission_year')
    if not v or type(y) is not int or v.get('이 연도가 드는 19쪽 표') != [] or y >= kg.curriculum['연도'] or not re.search(r'똑같|같[아은나]|마찬가지|(?:학번|후배|동생|친구|형|누나|걔|애)\S{0,2}도\s*(?:그래|그런|되|돼|해제|적용|안|\?*$)', q) or re.search(r'19\s*쪽|줄|행|구간|칸|가져', q): return user
    return _say(user, '%d학번에게도 같은지' % y, '자료에서 확인되지 않음 — 19쪽 경과조치는 2024학년도 교육과정까지만 다루고 %d학년도 교육과정의 내용은 자료에 없어, 같다고도 다르다고도 할 수 없음' % y, '앞에서 말한 것이 %d학번에게도 같은지 묻는다' % y)


def _paren_year(kg, user, sel, said, judged):
    """'2012~2016학년도라고 돼 있던데 입학한 해를 말하는 거예요?' — 괄호 속 연도의 뜻은 자료에 풀이가 없는데 입학연도라고 단정함(사용자 결정 12-27)."""
    q = str(said[-1]); span = r'(?:20)?(\d\d)\s*[~∼～\-]\s*(?:20)?(\d\d)'; m = re.search(span, q)
    if not m and re.search(r'괄호|(?:그|저|이)\s*(?:연도|년도|학년도|기간)', q): m = re.search(r'\(' + span + r'\s*학년도\)|(?<!\d)' + span + r'\s*학년도', str(sel.get('question_resolved') or '') + ' ' + ' '.join(str(x) for x in said[-2:-1])); m = m and [None, m[1] or m[3], m[2] or m[4]]   # '그 괄호 연도는 입학년도 기준이야?' — 연도를 다시 적지 않음
    if not re.search(r'입학|학번|졸업|들은\s*해|이수한\s*해|무슨|뜻|말하는|기준|의미', q): return user
    if not m and re.search(r'몇\s*학번\s*(?:부터|까지|에서|이|한테|에게|대상|만)|(?:어느|어떤|무슨)\s*학번|대상\s*학번|학번\s*(?:범위|구간)', q):   # '현장실습 4학점 해제는 몇 학번부터 몇 학번까지예요?'
        read = _flat(q + ' ' + str(sel.get('question_resolved') or '')); hit = [(n, p) for n in kg.nodes.values() if str(n.get('id')).startswith('TI.') for p in [re.search(r'\((\d{4})~(\d{4})학년도\)', str(n.get('name')))] if p and any(w in read and w in _flat(n['name']) for w in ('현장실습', '한국사'))]
        if len(hit) != 1 or not re.search(r'해제|면제|안\s*(?:해|들)', read): return user
        n, p = hit[0]; sel['보통 이렇게 봄'] = '괄호 연도'; return _say(user, '"%s"의 대상 학번' % re.sub(r'^\[[^\]]*\]\s*', '', n['name']), '보통 %s학번부터 %s학번까지로 봄 — 표에는 괄호 안에 %s~%s학년도라고만 적혀 있고, 이 연도를 보통 입학연도로 봄(교육과정 자료에는 설명이 없음)' % (p[1][2:], p[2][2:], p[1], p[2]), '이 해제가 어느 학번에게 해당되는지 묻는다')
    for n in kg.nodes.values():
        p = re.search(r'\((\d{4})~(\d{4})학년도\)', str(n.get('name'))) if str(n.get('id')).startswith('TI.') else None
        if p and m and (p[1][2:], p[2][2:]) == (m[1], m[2]): sel['보통 이렇게 봄'] = '괄호 연도'; return _say(user, '괄호 안의 "%s~%s학년도"가 무엇의 연도인지' % (p[1], p[2]), '보통 입학연도로 봄 — 다만 표에는 "%s"라고만 적혀 있고, 무엇의 연도인지 교육과정 자료에는 설명이 없음' % re.sub(r'^\[[^\]]*\]\s*', '', n['name']), '괄호 안 연도의 뜻을 묻는다')
    return user


def _transfer_ge(kg, user, sel, said, judged):
    """'(3학년으로 편입하면 어떤 교육과정?) 교양은 처음부터 다 들어야 하나요?' — 앞에서 말한 편입을 잇지 못하고 34학점을 채우라고 답함."""
    q = str(said[-1]); back = [str(x) for x in said[:-1]][-2:]
    if judged or not re.search(r'교양', q) or not re.search(r'들어야|이수해야|채워야|해야|필요|몇|얼마|의무|안\s*들어도', q) or not ('편입' in q or back and '편입' in back[-1]) or re.search(r'신입|편입\S{0,3}\s*(?:말고|아니|안\s|않|한\s*적)|구별|문구|차이|전적|인정|단일전공\s*학생|일반', q): return user
    if 'RU.TRANSFER_GE' not in kg.nodes: return user
    return _say(user, '편입생이 교양을 이수해야 하는지', '아니요 — 편입생은 교양 이수 의무가 없음(1쪽)', '편입한 학생이 교양을 들어야 하는지 묻는다')


def _no_gloss(kg, user, sel, said, judged):
    """'개설학기에 이룸이라고 써있는건 뭔말이야' — 풀이가 없는 표기인데 정규 학기가 아닌 별도 기간이라고 뜻을 지어냄."""
    q = str(said[-1])
    if not re.search(r'뭔|뭐|무슨|뜻|의미|언제|무엇|머', q): return user
    marks = {str(c['attrs'].get('term')) for c in kg.courses.values() if c['attrs'].get('term')}; t = next((t for t in marks if re.fullmatch(r'[가-힣]{2,}', t) and not re.search(r'하계|동계', t) and t in q), None)
    if not t: return user
    return _say(user, '개설학기 칸의 "%s"이 무슨 뜻인지' % t, '자료에 풀이가 없어 확인되지 않음', None, **{'"%s"이라고 적힌 과목' % t: ', '.join(c['name'] for c in kg.courses.values() if str(c['attrs'].get('term')) == t)})


def _old_value(kg, user, sel, said, judged):
    """'선배는 교양도 26만 채우면 된다던데 그것도 아닌 거죠?' — 26은 19쪽 이전 교육과정 값인데 자료에 없는 값이라고 덧붙임."""
    q = str(said[-1]); m = re.search(r'(교양|전공\s*필수|전필|전공\s*선택|전선)\D{0,6}(\d{2})(?!\d|\s*학번)\s*(?:학점)?\s*(?:만|이면|까지만|으로|이\s)', q)
    if not m or not _now(kg, sel) or not re.search(r'선배|다던데|라던데|다는데|라는데|고\s*들었|누가|친구|형|누나|언니|오빠', q): return user
    k = {'전필': '전공필수', '전선': '전공선택'}.get(_flat(m[1]), _flat(m[1])); spans = []
    for n in kg.nodes.values():
        p = re.search(r'교육과정 적용년도 (\d{4})~(\d{4})(.*)', str(n.get('name')))
        if p and re.search(r'%s %s(?!\d)' % (k, m[2]), p[3]): spans.append((int(p[1]), int(p[2])))
    from .student_conditions import need_of
    need = need_of(kg).get(k)
    if not spans or need is None or float(need) == float(m[2]): return user
    return _say(user, '2026학번이 %s을 %s학점만 이수하면 되는지' % (k, m[2]), '아니요 — 2026학번은 %s %s학점 이상' % (k, _n(need)), '들은 말이 맞는지 묻는다', **{'%s %s학점이 나온 곳' % (k, m[2]): '%d~%d학년도 교육과정을 적용받는 이전 학번의 기준(19쪽)' % (min(a for a, _b in spans), max(b for _a, b in spans))})


_ALL = re.compile(r'다\s*(?:해서|합쳐|합해)|전부|모두|총|통틀어|전체')
def _count_all(kg, user, sel, said, judged):
    """'컴공 전공과목 다해서 몇개 열려?' — '열리다'를 조건이 열린다는 말로 읽어 규정이 없다고 답함."""
    q = str(said[-1]); m = re.search(r'(전공\s*필수|전필|전공\s*선택|전선|균형\s*교양|기초\s*교양|확대\s*교양|전공|교양)', q)
    if not m or not re.search(r'몇\s*(?:개|과목)', q) or not re.search(r'열리|열려|개설|있', q) or not _ALL.search(q) or re.search(r'학년|학기|영역|능력|역량|들었|들은|들어야|이수|남|내가|제가|나는|졸업|계열|원격|실습|학점', q): return user
    k = {'전필': '전공필수', '전선': '전공선택'}.get(_flat(m[1]), _flat(m[1])); pool = [c for c in kg.courses.values() if (str(c['attrs'].get('classification')).startswith('전공') if k == '전공' else str(c['attrs'].get('classification')).endswith('교양') if k == '교양' else c['attrs'].get('classification') == k)]
    if not pool: return user
    by, term = {}, {}
    for c in pool: by[c['attrs']['classification']] = by.get(c['attrs']['classification'], 0) + 1; t = str(c['attrs'].get('term')); t = {'1': '1학기', '2': '2학기', '1,2': '1·2학기 모두'}.get(t, '계절학기(하계·동계)' if '계' in t else t); term[t] = term.get(t, 0) + 1
    return _say(user, '교육과정 편성표에 있는 %s 과목 수' % k, '%d과목%s' % (len(pool), ' — ' + ', '.join('%s %d과목' % x for x in by.items()) if len(by) > 1 else ''), '편성표에 %s 과목이 모두 몇 개 있는지 묻는다' % k, 개설_학기별=', '.join('%s %d과목' % x for x in term.items()))


_ORDER = re.compile(r'(먼저|빨리|일찍|앞|늦게|나중에|뒤에|같은\s*학기|같이|동시에)\S{0,2}\s*(?:에\s*)?(?:열|나오|나와|개설|듣|들|배우|배워|있)')
def _order(kg, user, sel, said, judged):
    """'(딥러닝 과목 있어?) 인공지능은 그거보다 먼저 열려여?' — 열리는 때를 물었는데 선행과목 관계가 없다고 답함."""
    pair = sel.get('여는 때를 견줄 과목')
    if not pair: return user
    a, b = (kg.courses[i] for i in pair); key = lambda c: (str(c['attrs'].get('year')).split('.')[0], str(c['attrs'].get('term')).split(',')[0]); w = _ORDER.search(str(said[-1]))[1]; when = lambda c: '%s학년 %s학기' % (str(c['attrs']['year']).replace('.', '·'), str(c['attrs']['term']).replace(',', '·'))
    ka, kb = key(a), key(b); rel = '먼저' if ka < kb else '나중에' if ka > kb else '같은 때에'; want = '먼저' if re.match(r'먼저|빨리|일찍|앞', w) else '나중에' if re.match(r'늦|나중|뒤', w) else '같은 때에'
    return _say(user, '%s, %s 가운데 편성표에서 먼저 열리는 것' % (a['name'], b['name']), '%s — %s %s, %s %s에 편성되어 %s %s 열림' % (('네' if rel == want else '아니요') if re.search(r'보다|같은\s*학기|같이|동시에', str(said[-1])) else '%s 먼저' % (a if ka < kb else b)['name'] if ka != kb else '같은 때에 열림', TF._josa(a['name'], '은', '는'), when(a), TF._josa(b['name'], '은', '는'), when(b), TF._josa(a['name'], '이', '가'), rel), '두 과목 %s, %s 가운데 어느 것이 먼저 열리는지, 곧 편성된 학년·학기의 앞뒤를 묻는다' % (a['name'], b['name']))


# ── 고르기 해석 뒤 ──
_TESTS = re.compile(r'토익|토플|텝스|오픽|토스|TOEIC|TOEFL|TEPS|OPI|(?:영어|어학)\s*(?:점수|성적|시험)', re.I)
def _pick(kg, sel, q, said, answers, transcript):
    q = str(q or ''); route = sel.get('route'); said = [str(x) for x in said or [q]]; read = str(sel.get('question_resolved') or ''); prev = said[-2] if len(said) > 1 else ''
    if route in ('GUARD', 'SERVICE', 'OUT_OF_SCOPE'): return
    def own(what=None): sel[TARGET_KEY] = OWN; sel['대상을 본인 기록으로'] = True; sel['route'] = 'PERSONAL' if route in ('NO_EVIDENCE', 'CLARIFY') else route; sel.update(list_courses=False, course_list_scope='해당없음', cypher=None, cypher_meaning=None, **({'question_resolved': what} if what else {}))
    if _now(kg, sel):
        kind = _fill_kind(q, said, read)
        if kind:
            sel['채울 구분'] = kind
            if transcript and sel.get(TARGET_KEY) not in (OWN, BOTH): sel[TARGET_KEY] = BOTH; sel['대상을 본인 기록으로'] = True
            return
    if transcript:
        if _lost_ask(q): own('성적이 F인 과목 가운데 뒤에 다시 이수하지 않아 F로 남은 과목이 무엇이고 몇 개인지 묻는다'); sel['nodes'] = []; return
        if sel.get(TARGET_KEY) == '규정' and re.search(r'(?:못|안)\s*(?:들었|들은|듣)', q) and _level(q) and re.search(r'전공|전필|전선', q) and re.search(r'뭐|무엇|머|어떤|알려', q) and not re.search(r'면\s|면\?', q): own(); return
        if _GRADE_ASK.match(re.sub(r'[?？.~!]', '', _flat(q))) and prev: sel[TARGET_KEY] = OWN; sel['route'] = 'PERSONAL' if route in ('NO_EVIDENCE', 'CLARIFY') else route
        # '(부전공을 하면 전공은 얼마나 더 들어야 하나요?) 안 하고 그냥 지금대로면요?' — 앞에서 물은 것을 부전공 없이
        if TF._OTHER_ROLE.search(prev) and re.search(r'안\s*(?:하|할)|말고|그냥|지금대로|이대로|원래대로', q) and len(_flat(q)) <= 20 and re.search(r'얼마나|몇|뭘|뭐', prev):
            ask = re.sub(r'^.*?(?:(?:부|복수|연계|융합|이중|다)\s*전공|복전|부전)\S*\s*(?:하게\s*되면|하면|한다면|할\s*경우|하려면|되면)?\s*', '', prev); kind = next((k for k, p in (('전공필수 학점', r'전필|전공\s*필수'), ('전공선택 학점', r'전선|전공\s*선택'), ('교양 학점', '교양'), ('전공 학점', '전공')) if re.search(p, ask)), '전체')
            if ask and re.search(r'더|남|모자|부족|들어야', ask): sel[TARGET_KEY] = OWN; sel['route'] = 'PERSONAL'; sel['물은 것'] = [{'연산': '부족한 것', '항목': kind, '과목 언급': None, '가정': None}]; sel['question_resolved'] = '%s — 부전공·복수전공을 하지 않고 단일전공 그대로일 때, 앞에서 물은 "%s"에 답해 달라는 말이다(모자란 학점을 묻는다)' % (q.strip(), ask.strip()); return
    if _TESTS.search(q) and re.search(r'면제|대학영어|대영|글로벌|안\s*들어도', q) and 'RU.ENGLISH' in kg.nodes and not any(str(n).startswith(('RU.ENGLISH', 'COND.ENGLISH')) for n in sel.get('nodes') or []) and '졸업' not in q: sel['nodes'] = ['RU.ENGLISH', *(sel.get('nodes') or [])]; sel['route'] = 'LOOKUP'; return
    # '(3학년 1학기에 듣는 전공은?) 2학기는 필수가 뭐예요?' — 앞에서 말한 학년을 놓치고 2학년으로 조회
    m, p = re.match(r'\s*(?:그럼|그러면|그리고)?\s*([12])\s*학기\S{0,3}\s', q + ' '), re.search(r'([1-4])\s*학년\s*([12])\s*학기', prev)
    if m and p and '학년' not in q and re.search(r'전공|전필|전선|과목', prev) and '교양' not in q + prev and not re.search(r'학점|들었|들은|내가|제가', q + prev) and re.search(r'뭐|무엇|머|어떤|알려|있|필수|선택|\S{0,3}요\s*\??\s*$', q):
        kind = '전공필수' if re.search(r'필수|전필', q) else '전공선택' if re.search(r'선택|전선', q) else '전공필수' if re.search(r'필수|전필', prev) else '전공선택' if re.search(r'선택|전선', prev) else None
        sel.update(cypher="MATCH (c:과목) WHERE c.구분 = '전공'%s AND %s IN c.편성학년 AND '%s학기' IN c.편성학기 RETURN c" % (" AND c.이수구분 = '%s'" % kind if kind else '', p[1], m[1]), cypher_meaning='%s학년 %s학기에 편성된 %s 과목' % (p[1], m[1], kind or '전공'), list_courses=True, course_list_scope='전체', question_resolved='%s학년 %s학기에 편성된 %s 과목이 무엇인지 묻고 있다.' % (p[1], m[1], kind or '전공')); return
    if _ORDER.search(q) and len(_flat(q)) <= 34 and not re.search(r'내가|제가|나는|저는|들었|학기에\s*뭐', q):
        here = [c for c in GX._courses_in(kg, q)]; here = [c if isinstance(c, str) else c.get('id') for c in here]; ids = [next((i for i, c in kg.courses.items() if i == x or c['id'] == x or c['name'] == x), None) for x in here]
        if len(ids) == 1 and ids[0] and re.search(r'그거|그\s*과목|그것|그건|걔|보다', q):
            t = _flat((answers or [''])[-1]) + ' ' + _flat(prev); got = [i for i, c in kg.courses.items() if len(_flat(c['name'])) >= 3 and _flat(c['name']) in t and i != ids[0]]; got = [i for i in got if not any(j != i and _flat(kg.courses[i]['name']) in _flat(kg.courses[j]['name']) for j in got)]
            if len(got) == 1: ids += got
        if len(ids) == 2 and all(ids) and all(re.fullmatch(r'[1-4]', str(kg.courses[i]['attrs'].get('year'))) and re.fullmatch(r'[12]', str(kg.courses[i]['attrs'].get('term'))) for i in ids): sel['여는 때를 견줄 과목'] = ids; sel['route'] = 'LOOKUP'


OWN_ROWS = (_fill, _field, _lost, _only_fail, _grade_of, _graded, _total_with, _without, _must_left, _not_had, _trait_had, _marked, _status)
ROWS = (_fill, _field, _among, _retake, _recommended, _marked, _outside_paren, _released, _no_row, _paren_year, _transfer_ge, _no_gloss, _old_value, _count_all, _order)
def _write(kg, user, sel, said, judged=None):
    said = [str(x) for x in said or ['']]
    if sel.get('route') in ('GUARD', 'SERVICE', 'OUT_OF_SCOPE') or not isinstance(user, dict): return user
    for f in dict.fromkeys((OWN_ROWS if judged else ()) + ROWS):
        new = f(kg, user, sel, said, judged)
        if new is not user: sel['고침'] = f.__name__; return new
    return user


def _safe(f):
    import copy, functools, os
    @functools.wraps(f)
    def run(*a, **k):
        if os.environ.get('PV2_STRICT'): return f(*a, **k)
        at = 2 if f is _write else 1; sel = a[at]; before = copy.deepcopy(sel)
        try: return f(*a, **k)
        except Exception as error:
            sel.clear(); sel.update(before); sel['reach_fix 오류'] = '%s: %s' % (type(error).__name__, str(error)[:120])
            return a[1] if f is _write else None
    return run


write, pick = _safe(_write), _safe(_pick)
