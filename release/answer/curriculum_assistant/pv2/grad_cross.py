"""[12-27 F600~F607] 성적표를 넣은 대화에서 두 조건이 겹친 값(학기×성적, 신청×취득, 영역×과목 이름, 들은 과목×개설 학기, 학점을 못 얻은 과목을 뺌).
값표에는 한 조건씩만 있어 모델이 두 칸을 눈으로 맞추다 다른 학기의 F를 대거나, 원래 들어 있지 않은 W 과목을 또 빼거나, 개설 학기 정보가 없다고 했다. 값은 모두 성적표와 편성표에서 프로그램이 센다."""
import re
from . import grad_judge as G, grad_compute as C, grad_focus as GF, grad_lists as GL
from . import follow_more as FM

_PASSED = lambda c: (c.get('성적') or '').strip().upper() in G.PASS_GRADES
_flat = lambda s: re.sub(r'[\s·]+', '', str(s or ''))
_cr = lambda c: G._num(c.get('학점') or 0)
_name = lambda c: '%s %s학점' % (c.get('과목명'), _cr(c))
_LETTER = re.compile(r'(?<![A-Za-z])(NP|[A-D][+0]|[FWU])(?![A-Za-z0-9+])')
_GOT = r'(?:딴|땄|따낸|취득한|취득|얻은|이수한|인정(?:된|받은)?|받은)'
_BOTH_CREDITS = re.compile(r'신청\S*[^?]{0,16}?%s\s*학점|%s\s*학점[^?]{0,16}?신청|신청\S*[^?]{0,16}?학점[^?]{0,6}?(?:땄|딴|따낸|취득했|취득한|이수했|얻었|인정)' % (_GOT, _GOT))
_BY_AREA = re.compile(r'영역\s*(?:별|마다|대로)|(?:어느|무슨|어떤)\s*영역[^?]{0,10}(?:들었|이수했|몇)')
_OPEN = re.compile(r'열리|열려|열린|개설|개강|편성')
_TOOK = re.compile(r'(?:들은|들었|이수한|이수했|수강한|수강했)')
_FIT = re.compile(r'(?:개설|열리는|편성)\S*\s*(?:학기)?\S*\s*(?:에\s*)?(?:맞|안\s*맞|다른|틀리|어긋)|(?:맞|다른|엉뚱한)\S{0,3}\s*학기')
_ONE_TERM = re.compile(r'한\s*학기(?:에)?만|(?:1|2)\s*학기(?:에)?만|1\s*,\s*2\s*학기\s*말고|(?:둘\s*다|양쪽|두\s*학기)\S{0,3}\s*(?:말고|아니|안)|언제|몇\s*학기|개설\s*학기')
_OUT = re.compile(r'빼|뺀|제외|제하|없는\s*셈')
_IN = re.compile(r'들으면|이수하면|더하|추가|통과|다시\s*들')


def _when(q, read, courses, adm):
    from .grad_narrow import _when as when
    for text in (q, read):
        try: got = when(text, courses, adm)
        except Exception: got = None
        if got: return got
    return None


def _area(c):
    k = str(c.get('이수구분') or ''); m = re.match(r'\s*((?:기초|균형|확대)교양)\s*[-(:·/ ]\s*(.+?)\)?\s*$', k)
    return (m[1], m[2]) if m else None


def by_area(kg, q, read, courses):
    """'제 교양 학점을 영역별로 정리해 줘' — 영역마다 과목 이름과 학점. 들은 것이 없는 영역도 0으로."""
    if not _BY_AREA.search(q) or re.search(r'기준|몇\s*학점\s*(?:들어야|필요)|필요한|남은|부족|모자|안\s*(?:들|채)|빠진|다\s*(?:들었|채웠|채운|끝)|충족', q): return {}
    text = q if re.search(r'교양|균교|기교|균형|기초|확대', q) else read
    only = [k for k, w in (('기초교양', r'기초|기교'), ('균형교양', r'균형|균교'), ('확대교양', r'확대')) if re.search(w, text)]
    if not only and not re.search(r'교양', text): return {}
    got = [(c, _area(c)) for c in C.counted(courses) if _PASSED(c) and '교양' in str(c.get('이수구분') or '')]
    if not got or any(a is None for _c, a in got): return {}
    kinds = only or ['기초교양', '균형교양', '확대교양']; every = {}
    for n in kg.courses.values():
        f = {x.get('label'): x.get('value') for x in n.get('facts') or []}
        if f.get('구분') in kinds and f.get('영역'): every.setdefault(f['구분'], {}).setdefault(_flat(f['영역']), f['영역'])
    out = {}
    for k in kinds:
        rows, mine = {}, {}
        for c, (kind, a) in got:
            if kind == k: mine.setdefault(_flat(a), []).append(c)
        for a, shown in every.get(k, {}).items():
            if a in mine or k != '확대교양': cs = mine.pop(a, []); rows[shown] = '%d과목 %s학점: %s' % (len(cs), C._credits(cs), ', '.join(map(_name, cs))) if cs else '이수한 과목 없음(0학점)'
        for a, cs in mine.items(): rows[_area(cs[0])[1]] = '%d과목 %s학점: %s' % (len(cs), C._credits(cs), ', '.join(map(_name, cs)))
        cs = [c for c, (kind, _a) in got if kind == k]
        if rows: out['%s(모두 %d과목 %s학점)' % (k, len(cs), C._credits(cs))] = rows
    return {'영역별 이수한 과목과 학점': out} if out else {}


def term_grade(q, read, courses, adm):
    """'그 학기에 F 받은 건 다시 들었어요?' — 그 학기의 그 성적 과목과, 뒤에 다시 이수한 기록이 있는지."""
    letters = list(dict.fromkeys(_LETTER.findall(q)))
    if not letters or re.search(r'이상|이하|미만|초과|보다|밑|넘', q) or not re.search(r'학기|학년|때|작년|올해|방학|계절', q): return {}
    w = _when(q, read, courses, adm)
    if not w: return {}
    here = [c for c in courses if w[1](c)]; out = {}
    if not here: return {}
    at = lambda c: (int(c['년도']) if str(c.get('년도') or '').isdigit() else 0, GL._TERM.get(str(c.get('학기')), 9))
    for g in letters:
        cs = [c for c in here if (c.get('성적') or '').strip().upper() == g]; rows = {}
        for c in cs:
            later = [x for x in courses if x is not c and at(x) > at(c) and (x.get('학수번호') and x.get('학수번호') == c.get('학수번호') or _flat(x.get('과목명')) == _flat(c.get('과목명')))]
            rows[_name(c)] = '뒤에 다시 들은 기록: ' + ', '.join('%s학기 %s' % (GF._term(x), x.get('성적') or '지금 듣는 중') for x in later) if later else '뒤에 다시 들은 기록 없음'
        out['%s에 %s를 받은 과목' % (w[0], g)] = rows or '없음'
    return out


def applied(q, read, courses, adm):
    """'2학년 2학기에 신청한 학점이랑 딴 학점' — 성적표에 있는 과목 전부의 학점과, 학점을 얻은 과목의 학점."""
    if not _BOTH_CREDITS.search(q): return {}
    timed = re.search(r'학기|학년|작년|올해|방학|계절', q); w = _when(q, read, courses, adm) if timed else None
    if timed and not w: return {}
    cs = [c for c in courses if not w or w[1](c)]
    if not cs: return {}
    got, lost, now = [c for c in cs if _PASSED(c)], [c for c in cs if (c.get('성적') or '').strip() and not _PASSED(c)], [c for c in cs if not (c.get('성적') or '').strip()]
    row = {'신청한 학점(성적표에 적힌 과목 모두)': '%d과목 %s학점' % (len(cs), C._credits(cs)), '딴(취득한) 학점': '%d과목 %s학점' % (len(got), C._credits(got))}
    if lost: row['학점을 얻지 못한 과목'] = ', '.join('%s(%s)' % (_name(c), c['성적']) for c in lost)
    if now: row['지금 듣는 중이라 성적이 아직 없는 과목'] = ', '.join(map(_name, now))
    return {'신청한 학점과 딴 학점(%s)' % (w[0] if w else '지금까지 모두'): row}


def opened(kg, q, read, before, courses):
    """'내가 들은 교양 중에 한 학기에만 열리는 거 있어?'·'개설학기에 맞게 들은 거지?' — 이수한 과목마다 편성표의 개설 학기."""
    text = '%s %s' % (q, read)
    if not _OPEN.search(q) or not _TOOK.search(q) or re.search(r'안\s*들은|못\s*들은|않은|남은|빠진|앞으로|다음\s*학기|들어야|들을', q) or not (_ONE_TERM.search(q) or _FIT.search(q)): return {}
    look = next((t for t in (q, before, read) if re.search(r'교양|전공|전필|전선', t)), '')
    kind = next((k for k, w in (('전공필수', r'전필|전공\s*필수'), ('전공선택', r'전선|전공\s*선택'), ('기초교양', r'기교|기초\s*교양'), ('균형교양', r'균교|균형\s*교양'), ('확대교양', r'확대\s*교양'), ('교양', r'교양'), ('전공', r'전공')) if re.search(w, look)), '')
    code, name = {n['attrs'].get('code'): n for n in kg.courses.values()}, {_flat(n['name']): n for n in kg.courses.values()}
    cs = [c for c in C.counted(courses) if _PASSED(c) and kind in str(c.get('이수구분') or '')]
    if not cs: return {}
    out, wrong = {}, []
    for c in cs:
        n = code.get(c.get('학수번호')) or name.get(_flat(c.get('과목명'))); t = str(n['attrs'].get('term') or '') if n else None
        key = '편성표에 없는 과목' if n is None else '1학기와 2학기 모두 열림' if t in ('1,2', '1, 2') else '%s학기에만 열림' % t if t in ('1', '2') else '개설 학기 %s' % (t or '적혀 있지 않음')
        out.setdefault(key, []).append(c.get('과목명'))
        if t in ('1', '2') and str(c.get('학기')) in ('1', '2') and str(c.get('학기')) != t: wrong.append('%s(편성표 %s학기, 들은 학기 %s)' % (c.get('과목명'), t, GF._term(c)))
    row = {k: ('%d과목: ' % len(v)) + ', '.join(v) for k, v in sorted(out.items(), key=lambda x: '모두' in x[0])}
    row['편성표의 개설 학기와 다른 학기에 들은 과목'] = ', '.join(wrong) or '없음'
    return {'이수한 %s과목의 개설 학기(편성표)' % (kind + ' ' if kind else ''): row}


def not_in(kg, q, sel, result, courses):
    """'그거(F·W 과목) 다 빼면 인정 학점 몇이야' — 학점을 얻지 못한 과목은 인정 학점에 처음부터 없다. 고르기는 더 듣는 가정으로 읽음."""
    if not _OUT.search(q) or _IN.search(q): return {}
    names = []
    for x in sel.get('물은 것') or []:
        if isinstance(x, dict):
            for k in ('더할 과목', '뺄 과목'): names += [str(n) for n in (x.get('가정') or {}).get(k) or []]
    names = list(dict.fromkeys(names)) or [kg.courses[c]['name'] for c in sel.get('courses') or [] if c in kg.courses]
    if not names: return {}
    held = {n: [c for c in courses if _flat(c.get('과목명')) == _flat(n)] for n in names}
    if not all(held.values()) or any(_PASSED(c) or not (c.get('성적') or '').strip() for v in held.values() for c in v): return {}
    total = next((r for r in result.get('요건별') or [] if r['요건'] == '졸업학점'), None)
    if not total: return {}
    return {'빼고 난 인정 학점': '%s 그대로 — %s은 학점을 얻지 못해(성적 %s) 지금 인정 학점에 처음부터 들어 있지 않으므로 또 빼지 않음' % (re.sub(r'\s*\(.*$', '', '%s학점' % G._num(total.get('학생') if isinstance(total.get('학생'), (int, float)) else re.findall(r'\d+(?:\.\d+)?', str(total.get('학생')))[0])), ', '.join(names), '·'.join(dict.fromkeys(c['성적'] for v in held.values() for c in v)))}


_THAT = re.compile(r'(?<![가-힣])(?:그거|그것|그건|그걸|이거|이건|걔|그\s*과목|그\s*두?\s*개|아까\s*그)')


def carried(kg, sel, q, before, courses):
    """[F606] '(데이타통신 안 들었네요) 그거랑 졸논 듣고 사회와문화 하나 들으면 끝?' — 풀이에는 가리킨 과목이 있는데 가정에는 빠져 셈에 들지 않던 것. 풀이에 온전한 이름이 있고 앞 대화에도 나온, 아직 이수하지 않은 과목만 더한다."""
    if not _THAT.search(q) or not _IN.search(q) and not re.search(r'듣고|듣구|이수하고', q) or _OUT.search(q): return
    asks = [x for x in sel.get('물은 것') or [] if isinstance(x, dict) and ((x.get('가정') or {}).get('더할 과목'))]
    if len(asks) != 1 or (asks[0]['가정'].get('뺄 과목')): return
    read, prior = _flat(sel.get('question_resolved')), _flat(before); more = asks[0]['가정']['더할 과목']; have = {_flat(x) for x in more}
    if not re.search(r'이수하면|들으면|이수할|통과하면|이수했을', str(sel.get('question_resolved') or '')): return
    names = sorted((n['name'] for n in kg.courses.values() if len(_flat(n['name'])) >= 4 and _flat(n['name']) in read and _flat(n['name']) in prior), key=len, reverse=True); keep = []
    for n in names:
        if not any(_flat(n) in _flat(k) for k in keep): keep.append(n)
    new = [n for n in keep if not any(_flat(n) in h or h in _flat(n) for h in have) and not any(_PASSED(c) or not (c.get('성적') or '').strip() for c in courses if _flat(c.get('과목명')) == _flat(n)) and not re.search(re.escape(_flat(n)) + r'(?:은|는)?(?:빼고|제외|말고|외에|이미)', read)]
    if 0 < len(new) <= 3: asks[0]['가정']['더할 과목'] = new + list(more); sel['가정에 이은 과목'] = new


def zero(kg, q, asked, courses):
    """[F607] '0학점짜리는 졸업학점에 영향 없죠?' — 학점은 0이지만 전공필수라 이수 자체가 요건이라는 것까지."""
    if not re.search(r'(?<!\d)0\s*학점', q) or not re.search(r'졸업|요건|영향|상관|의미|안\s*들어도|필요', q): return {}
    must = [n for n in kg.courses.values() if n['attrs'].get('classification') == '전공필수' and str(n['attrs'].get('credits')) in ('0', '0.0')]
    if not must: return {}
    had = {_flat(c.get('과목명')) for c in courses if _PASSED(c)}
    return {'0학점 과목': '학점 합계에는 0으로 들어가 졸업학점 수는 늘지 않음. 다만 0학점이어도 전공필수인 %s은 이수해야 전공필수 과목 요건이 채워짐(이수하지 않으면 졸업 요건 부족) | 이 학생: %s' % ('·'.join(n['name'] for n in must), ', '.join('%s %s' % (n['name'], '이수함' if _flat(n['name']) in had else '아직 이수하지 않음') for n in must))}


_DONE = re.compile(r'땄|딴|들었|들은|들었던|받았|받은|신청(?:했|한|해)|이수(?:했|한(?!\s*다면))|수강(?:했|한(?!\s*다면))|얻은|취득|성적|학점\s*(?:몇|얼마)|망(?:했|친)')
_AHEAD = re.compile(r'들을|들어야|들으면|들으려|들어도|예정|계획|앞으로|남은|남았|열리|열려|편성|개설|이수할|이수하면|수강할|신청할|추천|배분|권장|듣는\s*(?:걸|게|거|것)|듣게|친구|선배|후배|동기')
def absent(q, read, courses, adm):
    """[F616] '3학년 1학기에 몇 학점 땄어?' — 성적표가 2학년 2학기까지인데 다른 학기의 값을 그 학기 값으로 답함. 성적표가 어디까지 있는지로 그 학기가 없다고 알린다."""
    if not _DONE.search(q) or _AHEAD.search(q): return {}
    if re.search(r'안\s*(?:들|듣|이수|한)|(?:전공|전선|전필|교양|과목)\S*\s*(?:중|가운데|에서)', q) or re.search(r'학년', q) and not re.search(r'(?:학기|[1-4]\s*-\s*[12])\s*(?:에|때|땐|엔|는|은|신청|성적|학점|평점)', q): return {}   # '3학년 2학기 전선 중에 안 들은 거'는 편성 학기
    text = q if re.search(r'학년|20\d\d', q) else read if re.search(r'그\s*(?:학기|때|학년)', q) else ''
    text = re.sub(r'(?<![\d.\-])([1-4])\s*-\s*([12])(?![\d.\-]|\s*학년)', r'\1학년 \2학기', text)
    want = set(re.findall(r'([1-4])\s*학년\s*([12])\s*학기', text)); real = sorted({(int(c['년도']), str(c.get('학기'))) for c in courses if str(c.get('년도') or '').isdigit() and str(c.get('학기')) in ('1', '2')})
    if len(want) != 1 or len(set(re.findall(r'([1-4])\s*학년', text))) > 1 or not adm or not real or real[0] != (int(adm), '1') or [t for _y, t in real] != ['1', '2'] * (len(real) // 2) + ['1'] * (len(real) % 2): return {}
    level, term = next(iter(want)); k = len(real)
    if (int(level) - 1) * 2 + int(term) <= k: return {}
    return {'물은 학기가 성적표에 없음': '%s학년 %s학기에 들은 과목은 이 성적표에 없음 — 성적표의 정규 학기는 1학년 1학기(%d-%s)부터 %d학년 %s학기(%d-%s)까지임. 그 학기의 신청·취득 학점과 성적은 알 수 없음' % (level, term, *real[0], (k + 1) // 2, real[-1][1], *real[-1])}


def extra(kg, user, sel, result, courses, before='', way=None, asked=None, answer=''):
    """→ (물은 항목에 더할 칸, 바꿀 풀이 또는 None)"""
    q, read = str(user.get('질문') or ''), str(user.get('질문 풀이') or ''); adm = (result.get('범위') or {}).get('입학연도'); out, new = {}, None
    more = by_area(kg, q, read, courses) if not any('영역마다 이수한 것' in k for k in way or {}) else {}
    if more: out.update(more); new = '%s — 이 학생이 이수한 과목을 영역마다 과목 이름과 학점으로 나누어 알려 달라는 것(듣지 않은 영역이 있으면 그것도)' % q.strip().rstrip('.')
    more = applied(q, read, courses, adm)
    if more: out.update(more); new = '%s — 신청한 학점이 몇 학점이고 그 가운데 딴(취득한) 학점이 몇 학점인지 묻는다' % q.strip()
    more = term_grade(q, read, courses, adm)
    if more: out.update(more)
    more = absent(q, read, courses, adm)
    if more: return more, '%s — 성적표에 없는 학기의 기록을 묻는다. 그 학기 기록이 없다고 답한다' % q.strip()
    more = opened(kg, q, read, before, courses)
    if more: out.update(more); new = '%s — 이수한 과목마다 편성표의 개설 학기가 언제인지, 개설 학기와 맞게 들었는지에 관한 물음' % q.strip()
    more = not_in(kg, q, sel, result, courses)
    if more: out.update(more); new = '%s — 학점을 얻지 못한 과목을 빼면 지금 인정되는 학점이 몇 학점인지 묻는다' % q.strip()
    if not (asked or {}).get('과목'): out.update(zero(kg, q, None, courses))
    more, say = FM.cells(kg, q, read, str(before or ''), courses, adm, asked, answer)   # [12-27 F624~F627]
    if more: out.update(more); new = say or new
    return out, new


DROPS = {'물은 학기가 성적표에 없음': ('졸업 전체', '물은 학기', '요건', '과목', '성적'), '신청한 학점과 딴 학점': ('졸업 전체', '물은 학기'), '빼고 난 인정 학점': ('가정한 결과', '요건', '졸업 전체'), '영역별 이수한 과목과 학점': ()}
def trim(cells, asked):
    """그 칸이 답인 질문에서 답으로 잘못 옮겨지던 칸을 뺀다."""
    for k in cells:
        for name, gone in DROPS.items():
            if k.startswith(name): asked = {a: b for a, b in (asked or {}).items() if a not in gone}
        if '편성된 학년·학기' in k: asked = {a: b for a, b in (asked or {}).items() if not a.startswith('이수한 전공 과목 가운데')}   # [12-27 F626]
        if k == '재수강하면 앞의 이수 기록' or '배분표(원문 16쪽)와 견줌' in k: asked = {a: b for a, b in (asked or {}).items() if a not in ('가정한 결과', '졸업 전체') and not a.startswith('이수한 전공 과목 가운데')}
    return asked
