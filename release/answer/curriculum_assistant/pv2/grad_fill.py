"""[12-26 F362] 말한 구분을 '다 채웠다고 볼 때'의 값 — '전공 다 채우면 졸업까지 몇 학점 남아?', '기초교양이랑 균형교양만 채우면 교양은 끝이야?'.
요건 줄마다 모자란 학점을 빼서 셈하던 것이 묶음의 합계만 찬 학생, 함께 채워지는 교양 잔여학점, 이미 채운 구분에서 판정과 어긋났다.
말한 구분에서 모자란 몫만큼의 과목을 더해 판정 엔진(grad_judge)을 다시 돌리고, 남는 것은 그 판정에서 읽는다.
가정은 '그거 다 합치면 몇 학점이야?'·'그럼 졸업까지 몇 학점 남아?'처럼 바로 이어 묻는 말까지만 이어 간다. 말을 다 읽지 못하면 아무것도 붙이지 않는다. 모델 없음."""
import re

from . import grad_judge as G
from . import grad_sums as S

_INSIDE = {'전공 학점': ('전공필수 학점', '전공선택 학점'), '교양 학점': ('기초교양 학점', '균형교양 학점', '교양 잔여학점')}
_CLASS = {'전공필수 학점': '전공필수', '전공선택 학점': '전공선택', '전공 학점': '전공선택', '기초교양 학점': '기초교양', '균형교양 학점': '균형교양', '교양 잔여학점': '확대교양', '교양 학점': '확대교양', '졸업 잔여학점': '자유선택'}
_n = G._num
OPEN_SET = '(가정) 원문이 정하지 않은 묶음 '   # [12-26 F453] 이수한 과목으로 채워지는지 원문이 정하지 않은 묶음을 셈에서만 채운 줄 — 과목 이름을 붙이면 '남은 과목은 0학점 …'으로 나감


def _rows(res): return {r['요건']: r for r in res.get('요건별') or []}


def fill(kg, result, courses, items):
    """items(요건 줄 이름)를 모두 채웠다고 볼 때 → (다시 판정한 결과, 더 들은 것으로 본 과목 줄들)."""
    base = G.BASE_KG or kg; R, N = G.Rules(base), base.nodes; more, res = [], result; adm = (result.get('범위') or {}).get('입학연도')
    def put(cls, credit, name, code=None): more.append({'년도': None, '학기': None, '이수구분': cls, '학수번호': code or '(가정)%d' % len(more), '과목명': name, '학점': credit or 0, '성적': 'P'})
    def judge(): return G.judge(kg, {'department': None, 'admission_year': adm, 'courses': [*courses, *more], 'wagle_summary': {}})
    passed = [c.get('학수번호') for c in courses if (c.get('성적') or '').strip().upper() in G.PASS_GRADES]
    for item in dict.fromkeys(x for i in items for x in (*_INSIDE.get(i, ()), i)):
        rows = _rows(res); before = len(more)
        if item == '전공필수 학점':
            lacks = (rows.get('전공필수 과목') or {}).get('빠진 과목') or []
            for m in R.members(base.targets(R.a('전공필수'), '필수 이수')[0]):
                if m['name'] not in lacks: continue
                rule = next((r for r in base.sources(m['id'], '대상 과목') if N[r]['attrs'].get('min_count')), None); times = N[rule]['attrs']['min_count'] - passed.count(m['attrs'].get('code')) if rule else 1
                for _ in range(max(1, times)): put('전공필수', m['attrs'].get('credits'), m['name'], m['attrs'].get('code'))
        elif item == '기초교양 학점':
            for aid in base.targets(R.a('기초교양'), '구성'):
                row, sets = rows.get(N[aid]['name']), base.targets(aid, '필수 이수')
                if not row or row['결과'] == '충족' or not sets: continue
                ms, open_ = R.members(sets[0]), row['결과'] == '확인하지 못함'; every = N[sets[0]]['attrs'].get('choose') == '모두'
                for m in [m for m in ms if m['name'] in (row.get('빠진 과목') or [])] if every else [min(ms, key=lambda m: m['attrs'].get('credits') or 0)]: put('기초교양-' + N[aid]['name'], 0 if open_ else m['attrs'].get('credits'), OPEN_SET + N[aid]['name'] if open_ else m['name'], m['attrs'].get('code'))
        elif item == '균형교양 학점':
            for p in base.targets(R.a('균형교양'), '구성'):
                if N[p]['name'] in ((rows.get('균형교양 영역') or {}).get('빠진 영역') or []):
                    put('균형교양-' + N[p]['name'], min([n['attrs']['credits'] for code, n in base.courses.items() if n['attrs'].get('credits') and (R.course_area.get(n['attrs'].get('code')) or R.course_area.get(code)) == p] or [0]), N[p]['name'] + ' 영역 과목')
        if len(more) > before: res = judge(); rows = _rows(res)
        lack = (rows.get(item) or {}).get('부족') or 0
        if item == '졸업 잔여학점': lack = max(0, (S._std(rows.get(item)) or 0) - ((res.get('학점 합계') or {}).get('자유선택') or 0))   # 넘긴 교양·전공으로 갈리는 학생도 자유선택으로 채운 것으로
        if lack:
            cls = _CLASS[item]; put(cls + ('-' + N[base.targets(R.a(cls), '구성')[0]]['name'] if cls == '균형교양' else ''), lack, '(가정) %s %s학점' % (cls, _n(lack))); res = judge()
    return res, more


# ───────── 질문 읽기

_STEM, _PAST, _DONE = r'(?:채우|듣|이수하|끝내|맞추|따|마치|완료하)', r'(?:채웠|들었|이수했|끝냈|맞췄|땄|마쳤|완료했)', r'(?:채운|들은|이수한|끝낸|맞춘|딴|마친|완료한)'
_AS_IF = r'(?:(?:채우|들으|이수하|끝내|맞추|따|마치|완료하)(?!\s*(?:려|자면|지))\S{0,2}면|%s고\s*(?:나면|나서는?|난\s*(?:다음|뒤|후)\S{0,2})|%s을\s*(?:때|경우)(?:에는|에도|에|엔|는|도)?|%s\s*(?:(?:다음|이후|뒤|후(?!기))(?:에는|에도|에|엔|는)?(?!\s*(?:학기|학년|해(?![가-힣])))|상태(?:면|라면|에서|로))|%s)' % (_STEM, _PAST, _DONE, S._SUPPOSE)
_LIST = S._LIST.replace(r'\s*(?:학점|과목|요건)?\s*(?:이랑', r'\s*(?:\d{1,3}\s*)?(?:학점|과목|요건)?\s*(?:이랑')
_ONLY = re.compile(r'(%s)\s*(?:학점|과목|요건)?\s*(?:(?:이\s*)?(?:둘|두\s*(?:개|가지)))?\s*만\s*(?:(?:더|먼저|우선|일단|그냥|이제|마저|다|전부|모두|싹|꽉)\s*)*(?:하\S{0,2}면|%s)' % (_LIST, _AS_IF))
_FULL = re.compile(r'(%s)\s*(?:학점|과목|요건)?\s*(만|도|까지|은|는|을|를)?\s*(?:(?:더|먼저|우선|일단|그냥|이제)\s*)*(?:(?:마저|다|전부|모두|싹|꽉|둘\s*다)\s*)+(?:더\s*)?%s' % (S._WORD, _AS_IF))
_ALSO = re.compile(r'(%s)\s*(?:학점|과목|요건)?\s*(도|까지)\s*(?:마저\s*|더\s*)?%s' % (S._WORD, _AS_IF))   # '(전공 다 채웠다고 치면 뭐뭐 남아?) 교양까지 채우면?'
_THIS_TERM = re.compile(r'(?:(?:이번|요번|다음|담|지난|저번|한|매)\s*학기\S{0,2}\s*(?:듣는\s*|신청한\s*|들을\s*|열리는\s*)?|(?:지금|현재|이번에)\s*(?:듣는|듣고\s*있는|수강하는|수강\s*중인|신청한)\s*)$')   # '이번 학기 전공 다 들으면'은 그 학기의 과목들
_TAKING = re.compile(r'(?:듣는|듣고\s*있는|수강하는|수강\s*중인|신청한|들을|열리는)\s*$')
_LEFT = re.compile(r'남(?:아|는|은|지|나|을|았|게|음|습)|부족|모자|더\s*(?:들어야|채워야|필요|이수해야|들으면|채우면)|(?:뭐|뭘|무엇|무얼|어떤|무슨|몇|얼마)\S*\s*(?:\S+\s+){0,2}?(?:더|들어야|채워야|필요|이수해야|해야)|(?:들어야|채워야|필요한)\s*(?:거|것|게|건|할)')
_CREDITS = re.compile(r'몇\s*학점|얼마')
_SUM = re.compile(r'(?:총|전체|다\s*해서|통틀어|토탈|합쳐서?|합치면|합하면|합해서?)\s*(?:학점\S{0,2}\s*)?(?:몇|얼마)|총\s*(?:이수\s*)?학점|(?:몇\s*학점|얼마)\S{0,2}\s*(?:되|돼)')
_WHAT = re.compile(r'뭐|뭘|무엇|무얼|무슨|어떤|어느')
_BIG = tuple((n, re.compile(p + r'(?:은|는|이|도)?\s*(?:요건\S{0,2}\s*|학점\S{0,2}\s*)?(?:이제\s*)?(?:다\s*|전부\s*|모두\s*)?(?:끝|채우는|채워|채운|완료|충족)'), i) for n, p, i in (('전공', r'(?<!단일)(?<!복수)(?<!부)전공', '전공 학점'), ('교양', r'(?<!기초)(?<!균형)(?<!확대)교양', '교양 학점')))
_THEN = re.compile(r'\s*(?:아\s*|응\s*|네\s*)?(?:그러면|그럼|그렇게(?:\s*(?:하면|되면|채우면|들으면))?|그때(?:는|엔)?|그\s*다음(?:에|엔)?|그러고\s*나면|그래도)\s*')


def _plain(kg, q):
    """'전공 78학점 다 채우면'의 78은 그 구분의 기준이라 뺀다. 다른 수가 남으면 '다 채우면'을 물은 말이 아니다."""
    from . import general_fix as GX
    table = GX.requirement_table(kg); std = {k: (kg.nodes.get(v) or {}).get('attrs', {}).get('value') for k, v in table.items()}; std['자유선택'] = std.get('졸업 잔여학점')
    def cut(m):
        names = [n for n, _i in S._kinds(m[1])]
        return m[1] if len(names) == 1 and std.get(names[0]) == int(m[2]) else m[0]
    return re.sub(r'(%s)[^\s\d]?\s*(\d{1,3})\s*학점' % S._WORD, cut, q)


def read(kg, q):
    """질문이 '다 채운다'고 말한 구분들 → (구분들, '만'·'다'·'도', 그 말의 끝, 다듬은 질문). 없으면 ([], '', 0, 질문)."""
    q = _plain(kg, str(q or '')); m = _ONLY.search(q); how = '만'
    if not m:
        m = _FULL.search(q) or _ALSO.search(q)
        if not m or re.search(r'\d', re.sub(r'130\s*(?:학점)?', '', q)): return [], '', 0, q
        how = '도' if m[2] in ('도', '까지') else '다'
    if (_TAKING if how == '만' else _THIS_TERM).search(q[:m.start()]): return [], '', 0, q   # '다음 학기에 전필만 들으면 끝이지?'는 구분을 채운다는 말
    kinds = S._kinds(m[1] if how != '다' else q[:m.end()]); names = {n for n, _i in kinds}
    return [k for k in kinds if not any(k[0] in S.OVER.get(b, ()) for b in names)], how, m, q


def asks(q, tail, kinds, how, said, reading=''):
    """무엇을 물었는가 → '끝'(그 묶음이 끝나는지)·'학점'·'무엇'·'되는지' 또는 None."""
    if S._OTHER.search(q) or re.search(r'조기\s*졸업|졸업\s*(?:유예|사진|식)|(?:논문|졸업\s*(?:작품|시험|인증))\S{0,3}\s*(?:안|없|면제|대체|필요|꼭|써야|내야|봐야|해야|생략|패스|빼)', q): return None   # [F350] '전공 다 채우면 졸업논문 안 써도 돼?'
    names = {n for n, _i in kinds}; big = next(((n, i) for n, p, i in _BIG if p.search(tail) and names <= S.OVER[n]), None)
    if big: return big
    if re.search(r'학기|계절|방학', q) and '졸업' not in q and not S._ENDS.search(q) and not re.search(r'끝(?:이|나|인|난)', tail): return None   # [F333] '다음 학기에 교양만 들으면 안 돼?'는 졸업 요건을 물은 말이 아니다
    if re.search(r'몇\s*(?:과목|개|학기|학년|년|번)|언제', tail): return None
    left, grad = _LEFT.search(tail), '졸업' in q
    if how == '만' and not re.search(r'졸업|요건', q) and not left and not re.search(r'채우|채웠|채운|끝내|끝냈|끝낸|맞추|맞췄|(?:다|마저|전부|모두|싹|꽉)\s*(?:들으|들었|들은|이수하|이수했|이수한|따|땄|딴)', said) and not re.search(r'끝(?:이|나|인|난)|(?:이제|앞으로|더|남은).*(?:되는|돼는)\s*(?:거|것|건)', q) and not S._ENDS.search(q): return None
    if not re.search(r'[가-힣]', tail):   # '교양까지 채우면?' — 무엇을 묻는지는 풀이에
        return '학점' if _CREDITS.search(reading) and re.search(r'남|부족|모자|더', reading) else '무엇' if re.search(r'부족|남[은는아았]|모자', reading) else '되는지' if re.search(r'졸업|요건', reading) else None
    if left: return '학점' if _CREDITS.search(tail) else '무엇' if _WHAT.search(tail) or re.search(r'목록|정리|알려|보여', tail) else '되는지'
    if _SUM.search(tail) and _CREDITS.search(tail) and not S._kinds(tail) and not re.search(r'졸업\s*(?:까지|하려면|학점|하기)', tail): return '합계'   # '전공 다 채우면 총 몇 학점 돼?'
    if grad and _CREDITS.search(tail) and re.search(r'졸업', tail): return '학점'
    if grad or '졸업' in reading: return '무엇' if _WHAT.search(tail) else '되는지' if re.search(r'졸업|끝|되|돼|충족|가능|충분|완료', tail) else None
    return '되는지' if how == '만' and re.search(r'끝|되|돼|충족|가능|충분', tail) else None


def follow(q):
    """앞의 가정을 그대로 두고 이어 묻는 말 → '학점'·'무엇'·'되는지' 또는 None."""
    q = str(q or '')
    if re.search(r'\d|지금(?!\s*부터)|현재|언제|학기|학년|몇\s*(?:과목|개|번)', q) or S._OTHER.search(q) or re.search(S._IF, S._ALL_OF.sub(' ', q)): return None
    if S._ALL_OF.search(q) and _CREDITS.search(q) and not S._kinds(q): return '학점'
    m = _THEN.match(q)
    if not m or len(re.sub(r'\s', '', q)) > 24 or [n for n, _i in S._kinds(q[m.end():])]: return None
    rest = q[m.end():]
    return '학점' if _CREDITS.search(rest) and (_LEFT.search(rest) or '졸업' in rest) else '무엇' if _LEFT.search(rest) and _WHAT.search(rest) else '되는지' if re.search(r'졸업\S*\s*(?:할|하|되|돼|가능)|끝', rest) else None


_SWAP = re.compile(r'\s*(?:(?:아|응|네|근데|그럼|그러면|그리고|또|만약)\s*)*(%s)\s*(?:학점|과목|요건)?\s*(은|는|이|도|만|까지)?\s*(?:채우면|들으면|하면|이면|면)?\s*(?:은|는)?\s*(?:요|여)?[\s?？!.~]*' % S._LIST)   # [12-26 F372] 구분만 바꿔 이어 묻는 말


def supposed(kg, turns, reading=''):
    """→ (채웠다고 볼 구분들, 물은 것, 앞에서 이어 받았는가, 이번 질문의 끝말) 또는 None. turns: 학생의 질문들(이번 질문이 끝)."""
    now, before, was = str(turns[-1] or ''), [], None
    for q in turns[:-1]:
        kinds, how, m_, q_ = read(kg, q)
        if kinds: was = asks(q_, q_[m_.end():], kinds, how, m_[0]) or was
        if kinds: before = [*before, *(k for k in kinds if k not in before)] if how == '도' and before else [] if how == '도' else kinds
        elif before and _SWAP.fullmatch(q) and not isinstance(was, tuple): sw = _SWAP.fullmatch(q); new = S._kinds(sw[1]); before = [*before, *(k for k in new if k not in before)] if sw[2] in ('도', '까지') else new
        elif before and not follow(q): before = []
    kinds, how, m, q = read(kg, now); sw = _SWAP.fullmatch(now) if before and was and not isinstance(was, tuple) else None
    if sw and (not kinds or not asks(q, q[m.end():], kinds, how, m[0], reading)) and S._kinds(sw[1]):
        new = S._kinds(sw[1]); new = [*before, *(k for k in new if k not in before)] if sw[2] in ('도', '까지') else new; names = {n for n, _i in new}; return [k for k in new if not any(k[0] in S.OVER.get(b, ()) for b in names)], was, False, ''
    if not kinds: return (before, follow(now), True, now) if before and follow(now) else None
    tail = q[m.end():]
    if how == '도':
        if before: kinds = [*before, *(k for k in kinds if k not in before)]
        else:   # 앞 질문의 글자로는 모르고 풀이가 함께 채운다고 읽었을 때
            t = re.search(r'(?:모두|다|전부|함께|같이|까지|도)\s*(?:충족|채우|채운|채웠|이수|끝내|만족)', reading); more = S._kinds(reading[:t.start()]) if t else []
            if len(more) < 2: return None
            kinds = more
        names = {n for n, _i in kinds}; kinds = [k for k in kinds if not any(k[0] in S.OVER.get(b, ()) for b in names)]
    what = asks(q, tail, kinds, how, m[0], reading) or (was if how == '도' and not re.search(r'[가-힣]', tail) and not isinstance(was, tuple) else None)   # '(교양 다 채우면 뭐 남아?) 전공까지 채우면?'
    return (kinds, what, False, tail) if what else None


# ───────── 답

_TOPS = (('교양 학점', '교양'), ('전공 학점', '전공'), ('졸업 잔여학점', '졸업 잔여학점(자유선택)'))


def _lacks(res, top):
    """그 요건 안에서 아직 채워지지 않은 것들의 이름."""
    rows, inner = _rows(res), []
    for k in S._block(res, top)[1:]:
        r = rows[k]
        if r.get('결과') != '부족': continue
        gone = r.get('빠진 과목') or r.get('빠진 영역'); inner.append(k + (' %s 빠짐' % ', '.join(gone) if gone else ' %s학점' % _n(r['부족']) if r.get('부족') else ''))
    return inner


def _left(res):
    """남는 요건 → [(묶음 이름, 학점, 그 안에서 빠진 것들)]. 묶음은 서로 겹치지 않는 셋이라 학점을 더해도 된다."""
    rows, least = _rows(res), res.get('구분마다 더 들어야 하는 최소 학점') or {}; out = []
    for top, name in _TOPS[:2]:
        inner = _lacks(res, top)
        if inner or _val(least.get(top)): out.append((name, _val(least.get(top)), inner))
    lack = max(0, (S._std(rows.get('졸업 잔여학점')) or 0) - _val((res.get('학점 합계') or {}).get('자유선택')))
    if lack: out.append((_TOPS[2][1], lack, []))
    return out


def _val(v): return v if isinstance(v, (int, float)) else float(m[0]) if (m := re.search(r'\d+(?:\.\d+)?', str(v or ''))) else 0


def _least(inner): return '최소 ' if any('영역' in x for x in inner) else ''   # 빠진 영역은 학점이 가장 적은 과목 하나로 셈함


def _show(parts): return ', '.join('%s%s%s' % (n, ' %s%s학점' % (_least(inner), _n(v)) if v else '', '(그 안에서 %s)' % ', '.join(inner) if inner else '') for n, v, inner in parts)


def _todo(kg, res, more, kinds):
    """그 구분을 채우려면 아직 이수해야 하는 것 — '전공필수 6학점(운영체제, 데이타통신) · 전공선택 21학점'."""
    got = {}
    for c in more:
        big, _, sub = str(c['이수구분']).partition('-'); big = '교양 잔여학점' if big == '확대교양' else big; row = got.setdefault(big, [0, []]); row[0] += c['학점']
        if not c['과목명'].startswith('(가정)'): row[1].append(sub or c['과목명'])
    return ' · '.join('%s%s%s' % (k, ' %s학점' % _n(v) if v else '', '(%s)' % ', '.join(dict.fromkeys(names)) if names else '') for k, (v, names) in got.items())


def _text(kg, result, courses, kinds, what, tail):
    """한 판정(지금 또는 지금 듣는 과목까지)에서 그 구분들을 채웠다고 볼 때의 글."""
    if any(i not in _CLASS for _n_, i in kinds): return None
    res, more = fill(kg, result, courses, [i for _n_, i in kinds]); rows = _rows(res)
    if not rows: return None
    name = '·'.join(n for n, _i in kinds); obj = name + ('을' if (ord(name[-1]) - 44032) % 28 else '를'); parts = _left(res); need = res.get('모든 요건을 채우는 데 더 들어야 할 학점') or {}; total, alt = _val(need.get('최소')), _val(need.get('넘긴 학점이 잔여학점에 들어간다면')); whole = _val((rows.get('졸업학점') or {}).get('부족'))
    lack, over = S._rest(kg, res, {}); open_ = 0 < lack <= over; hard = [p for p in parts if not (open_ and p[0] == _TOPS[2][1])]; std = _n(S._std(rows.get('졸업학점')) or 0)
    note = '. 기준을 넘겨 이수한 교양·전공이 졸업 잔여학점에 들어간다면 %s학점(들어가는지는 원문이 정하지 않음)' % _n(alt) if alt != total else '. 합계만 보면 졸업학점 %s학점까지 %s학점' % (std, _n(whole)) if whole != total else ''
    if isinstance(what, tuple):   # '전필이랑 전선만 채우면 전공은 끝이야?'
        big, item = what; mine = [p for p in parts if p[0] == big]; others = [p for p in parts if p[0] != big]; todo = _todo(kg, res, more, kinds); row = rows.get(item) or {}
        if mine: s = '아님 — %s에서 아직 남는 요건: %s' % (big, _show([('%s' % big, mine[0][1], mine[0][2])]))
        elif todo: s = '맞음 — %s 모두 채우면 %s 기준 %s학점을 채움. 그러려면 아직 이수해야 하는 것은 %s이고, 이것을 이수하면 %s은 끝남' % (obj, big, _n(S._std(row) or 0), todo, big)
        else: s = '맞음 — %s은 지금 이미 모두 채움(%s 이수, 기준 %s)' % (big, row.get('학생'), row.get('기준'))
        return s + ('. %s 말고 졸업까지 따로 남는 요건: %s%s' % (big, _show(others), '(기준을 넘긴 교양·전공 %s학점이 졸업 잔여학점에 들어가면 채워지지만, 들어가는지는 원문이 정하지 않음)' % _n(over) if open_ else '') if others else '')
    if what == '합계':
        had, then = ((r.get('학점 합계') or {}).get('인정 학점') for r in (result, res)); add = sum(c['학점'] for c in more)
        if had is None or then is None: return None
        return '%s학점이 됨 — %s 모두 채우려면 %s. 졸업학점으로 인정되는 학점 기준이고, 졸업학점 %s학점까지는 %s' % (_n(then), obj, '%s학점을 더 이수해야 하고, 지금 %s학점에 더하면 %s학점' % (_n(add), _n(had), _n(then)) if add else '더 이수할 학점이 없음(지금 %s학점)' % _n(had), std, '%s학점 남음' % _n(whole) if whole else '채워짐')
    if not hard and not open_: return '확인한 요건은 모두 채워짐(확인하지 못한 요건은 따로 있음)'
    if not hard and what != '학점': return '확정할 수 없음 — ' + S._maybe_rest(lack, over)
    one = S._kinds(tail)
    if len(one) == 1 and what in ('학점', '무엇') and one[0] not in kinds:   # '전공 다 채우면 교양은 몇 학점 남아?'
        n, i = one[0]; top = dict(_TOPS).get(i); hit = next((p for p in parts if p[0] == top), None) if top else None; row = rows.get(i) or {}; gone = [] if top else [x for k in S._block(res, i) for x in rows[k].get('빠진 과목') or rows[k].get('빠진 영역') or ([k] if rows[k].get('결과') == '부족' and rows[k].get('부족') is None else [])]
        if not top and row.get('결과') not in ('부족', '충족'): return None
        s = _show([hit]) + ' 남음' if hit else '%s %s학점 남음' % (n, _n(row['부족'])) if not top and row.get('부족') else '%s에서 남는 것은 없음(이미 채움)' % n
        if gone: s = '%s(%s 빠짐)' % (s if row.get('부족') else '%s에서 아직 남음' % n, ', '.join(dict.fromkeys(gone)))
        return '%s — %s 모두 채운 뒤의 값. 졸업까지 전체로는 %s' % (s, obj, '%s학점 남음(%s)' % (_n(total), ' + '.join('%s %s' % (k, _n(v)) for k, v, _i in parts if v)) if total else '남는 학점이 없음') + (note if total else '')
    least = '최소 ' if any(_least(i) for _k, _v, i in parts) else ''; sums = sum(v for _k, v, _i in parts); split = ': ' + ' + '.join('%s %s' % (k, _n(v)) for k, v, _i in parts if v) if sums == total and sum(1 for p in parts if p[1]) > 1 else ''
    if what == '학점':
        if not total: return '0학점 — %s 모두 채우면 학점은 모두 차지만 아직 남는 요건: %s' % (obj, _show(parts))
        return '%s%s학점 남음 — %s 모두 채운 뒤의 값%s. 그때 남는 요건: %s%s' % (least, _n(total), obj, split, _show(parts), note)
    if what == '무엇': return '남는 요건: %s(%s 모두 채운 뒤에도 남음)%s%s' % (_show(parts), obj, '. 모두 합쳐 %s%s학점' % (least, _n(total)) if total else '', note)
    only = re.search(r'만\s*(?:더\s*)?남', tail); named = {'교양' if n == '교양' or n in S.OVER['교양'] else '전공' if n == '전공' or n in S.OVER['전공'] else _TOPS[2][1] for n, _i in S._kinds(tail)} if only else set()
    if named and named == {k for k, _v, _i in parts}: return '맞음 — %s 모두 채운 뒤에 남는 요건: %s%s' % (obj, _show(parts), note)
    return ('아님 — ' if re.search(r'남(?:는\s*(?:거|것|건)|지|나)', tail) else '안 됨 — ') + '%s 모두 채워도 아직 남는 요건: %s%s%s' % (obj, _show(parts), '. 모두 합쳐 %s%s학점' % (least, _n(total)) if total else '', note)


_ALONG = re.compile(r'(%s)(?!\s*(?:말고|빼고|외))[^?.,\d]{0,14}?(?:채우|들으|이수하|메우|끝내|맞추|따)\S{0,2}면\s*[^?.,\d]{0,8}?(%s)(?:\s*\d{1,3}\s*학점)?[^?.,\d]{0,12}?(?:줄|채워|차(?=나|요|는|지)|늘|해결|빠지|충족|끝|(?:다|모두|전부)\s*(?:돼|되(?:나|는|지|요)|된))' % (S._WORD, S._WORD))


_ALONG_MORE = re.compile(r'\s*(?:(?:그럼|그러면|거기에|거기다|거기서|그리고|또|만약)\s*)*(%s)\s*(?:학점|과목|요건)?\s*(도|까지|은|는)?\s*(?:(?:마저|다|전부|모두|같이|더)\s*)*(?:채우|들으|이수하|메우|끝내|맞추|따)\S{0,2}면\s*(?:은|는)?\s*(?:요|여)?[\s?？!.~]*' % S._LIST)   # '거기에 균교도 채우면?'


def _cap(kg):
    i = kg.by_role('credit_cap') if hasattr(kg, 'by_role') else None; i = i[0] if isinstance(i, (list, tuple)) and i else i
    v = (kg.nodes.get(i) or {}).get('attrs', {}).get('value') if isinstance(i, str) else None
    return _val(v) if v is not None else None


def along(kg, user, result, courses, after, turns=()):
    """[12-26 F396] '기초교양 빠진 거 채우면 그 교양 부족분도 같이 줄어드는 거야?' — 묶음에 드는 구분을 채웠을 때 그 묶음의 값."""
    q = str(user.get('질문') or ''); m = _ALONG.search(q); plus = _ALONG_MORE.fullmatch(q) if not m and turns else None; add_ = []
    back, chain = [str(t) for t in turns], [plus] if plus else []
    while chain and back and not _ALONG.search(back[-1]) and len(chain) < 4 and (more_ := _ALONG_MORE.fullmatch(back[-1])): chain.insert(0, more_); back.pop()   # [12-26 F453 보탬] '(균교 채우면 교양도 끝나?) 기교도 채우면? → 잔여까지 채우면?'
    if chain and back and _ALONG.search(back[-1]):
        q = back[-1]; m = _ALONG.search(q); big_ = (S._kinds(m[2]) or [(None, None)])[0][0]
        for x in chain: got_ = [('교양 잔여학점', '교양 잔여학점')] if big_ == '교양' and re.fullmatch(r'\s*(?:교양\s*)?잔여\s*(?:학점)?', x[1]) else S._kinds(x[1]); add_ = add_ + got_ if x[2] in ('도', '까지') else got_
    if not m or S._OTHER.search(q) or re.search(r'(?:최소|심화)\s*전공', q): return {}
    a, b = S._kinds(q[:m.start(2)]), S._kinds(m[2])
    if plus: a = [*a, *(x for x in add_ if x not in a)] if plus[2] in ('도', '까지') else add_
    if not a or len(a) > 1 and not plus and not (len(a) == 2 and re.search(r'(?:이랑|랑|하고|과|와|,|·|및)\s*(?:\S{1,8}\s*){1,3}$', q[:m.start(2)]) and not re.search(r'말고|빼고|아니라|대신|보다|또는|거나|이나|중', q[:m.start(2)])) or len(b) != 1 or any(x[0] not in S.OVER.get(b[0][0], ()) or x[1] not in _CLASS for x in a): return {}
    part = '·'.join(n for n, _i in a); big, bi = b[0]; end = lambda w, x, y: w + (x if (ord(w[-1]) - 44032) % 28 else y); whole = bool(re.search(r'채워|차(?=나|요|는|지)|해결|충족|끝|(?:다|모두|전부)\s*(?:돼|되|된)', m[0][m.start(2) - m.start():]))
    def one(res0, cs):
        res, more = fill(kg, res0, cs, [i for _n0, i in a]); rest = _show([x for x in _left(res) if x[0] == big]); x, y = _rows(res0).get(bi) or {}, _rows(res).get(bi) or {}; had, then = _val(x.get('학생')), _val(y.get('학생')); add = sum(c['학점'] for c in more)
        if not x or not y or x.get('결과') not in ('부족', '충족'): return None
        lack, left = _val(x.get('부족')), _val(y.get('부족')); names = [c['과목명'] for c in more if not c['과목명'].startswith('(가정)')]; open_ = [c['과목명'][len(OPEN_SET):] for c in more if c['과목명'].startswith(OPEN_SET)]
        no, still = '아님 — ' if whole and rest else '', ' 그래도 남는 것: %s' % rest if rest else ''      # [12-26 F396 보탬] 학점 합계는 찼어도 빠진 필수 과목·영역이 있으면 끝난 것이 아님
        named_ = list(dict.fromkeys([*names, *(str(c.get('이수구분') or '').split('-', 1)[-1] for c in more if '-' in str(c.get('이수구분') or '') and not c['과목명'].startswith('(가정)') and c['과목명'].endswith('영역 과목'))])); named_ = [x for x in named_ if not x.endswith('영역 과목')]      # [rev27 B3] 무엇이 남았는지 이름까지
        if not add: return no + '%s 더 들을 학점이 없어(%s) %s 학점은 그대로.%s' % (end(part, '은', '는'), '남은 과목은 0학점 %s' % ', '.join(names) if names else '학점은 이미 채움%s' % (', 다만 %s 이수한 과목으로 채워지는지 원문이 정하지 않음' % end(', '.join(open_), '은', '는') if open_ else ''), big, still or (' %s까지 이수하면 %s 요건은 모두 채워짐(아직 이수하지 않았으면 끝난 것이 아님)' % (', '.join(names), big) if names else ' %s 요건은 이미 채움' % big))
        if not lack: return (no or '맞음 — ' if whole else '') + '%s 학점 합계는 이미 기준을 채웠고(%s학점), %s %s학점%s을 더 이수하면 %s학점이 됨%s.%s' % (big, _n(had), part, _n(add), '(%s)' % ', '.join(named_) if named_ and len(named_) <= 9 else '', _n(then), '(졸업학점에는 %s학점까지만 인정)' % _n(_cap(kg)) if big == '교양' and _cap(kg) and then > _cap(kg) else '', still)      # [12-26 F473]
        by = [(n, sum(c['학점'] for c in more if str(c.get('이수구분') or '').startswith({'교양 잔여학점': '확대교양'}.get(n, n)))) for n, _i in a]
        sums = ' %s + %s = %s학점,' % (_n(had), ' + '.join('%s %s' % (n, _n(v)) for n, v in by), _n(then)) if len(a) > 1 and sum(v for _x, v in by) == add and had + add == then else ''      # [12-26 F457] 이어 채우는 질문에 마지막에 말한 것만 더해 28 + 2 = 30이라고 답함
        gaps = lambda n, i: list(dict.fromkeys(str(c.get('이수구분') or '').split('-', 1)[-1] for c in more if str(c.get('이수구분') or '').startswith(n + '-') and not c['과목명'].startswith('(가정)'))) if (_rows(res0).get(i) or {}).get('결과') == '충족' else []
        why = lambda n, i: '(%s 학점 합계는 이미 찼지만 %s에서 1과목이 빠져 있어 그 과목이 더 필요함)' % (n, '·'.join(gaps(n, i))) if gaps(n, i) else ''      # [F474]
        if sums: s = '%s 모두 채우면 %s %s학점이 됨(지금 %s + %s). 기준까지 부족은 %s학점에서 %s학점으로 줄어듦' % (end(part, '을', '를'), end(big, '은', '는'), _n(then), _n(had), ' + '.join('%s %s%s' % (n, _n(v), why(n, i)) for (n, v), (_x, i) in zip(by, a)), _n(lack), _n(left))
        if sums: pass
        else: s = '%s %s학점%s을 더 이수하면 %s %s학점에서 %s학점이 되어(%s에서 들은 학점만큼 %s 학점도 늘어남) 부족이 %s학점에서 %s학점으로 줄어듦' % (part, _n(add), why(*a[0]) or ('(%s)' % ', '.join(named_) if named_ and len(named_) <= 9 else '') if len(a) == 1 else '', end(big, '은', '는'), _n(had), _n(then), part, big, _n(lack), _n(left))
        return ('아님, 줄어들지만 다 채워지지는 않음 — ' if whole and rest else '맞음 — ') + s + ('.%s' % still if still and (whole or not left) else '')
    now = one(result, courses)
    return {'%s 채우면 %s에 함께 반영되는 값' % (end(part, '을', '를'), big): S._both(now, one(after[0], after[1]) if after else None, S._thru(user))} if now else {}


def only(kg, user, result, courses, after, turns=()):
    """'전공만 다 채우면 졸업돼?' — 그 구분을 채웠다고 볼 때 그래도 남는 요건. → 칸(없으면 {})."""
    q = str(user.get('질문') or ''); got = supposed(kg, [*turns, q], str(user.get('질문 풀이') or ''))
    if not got or not S._apart(got[0]) and len(got[0]) > 1: return {}
    kinds, what, kept, tail = got; now = _text(kg, result, courses, kinds, what, tail)
    if not now: return {}
    then = _text(kg, after[0], after[1], kinds, what, tail) if after else None; name = '·'.join(n for n, _i in kinds)
    cell = S._both(now, then, S._thru(user)); left = _val((result.get('모든 요건을 채우는 데 더 들어야 할 학점') or {}).get('최소'))
    if kept and what == '학점' and left: cell['채웠다고 보지 않은 지금 값'] = '%s학점 남음' % _n(left)
    return {'%s%s 모두 채웠을 때' % ('앞에서 말한 대로 ' if kept else '', name if len(kinds) > 1 else name + '만'): cell}


_OTHERS_MET = re.compile(r'\s*(?:(?:그럼|그러면|그리고|근데|아|오|응|네)\s*)*(?:나머지|(?:그|이|저)(?:거|것)(?:들)?\s*(?:만\s*)?(?:말고|빼고|외에|제외하고|빼면)|다른\s*(?:거|것|건|요건|조건|부분))\S{0,2}\s*(?:(?:나머지|다른\s*(?:거|것|건|요건)|요건|조건|학점|거|것|이제)\S{0,1}\s*)*'
                         r'(?:(?:다|모두|전부|싹|이미)\s*)*(?:채운|채웠|채워|충족|만족|된|됐|됨|되었|끝난|끝났|끝|한|했|문제\s*없|이상\s*없|괜찮|완료|안\s*부족|부족\s*(?:한\s*(?:거|것|건)\s*)?없)[^?]{0,10}[?？\s!.~]*')
OTHERS_KEY = ' 말고 나머지 졸업 요건'
_BUT_NAMED = re.compile(r'\s*(?:(?:그럼|그러면|그리고|근데|아|오|응|네|나|난|저|전|이제|지금|혹시)\s+)*([^?!.,]{2,20}?)\s*(?:만\s*)?(?:말고|말곤|빼고|빼면|빼곤|빼놓고|제외하고|제외하면|제외하곤|외에)(?:는|은|도)?\s*(?:(?:나머지|다른\s*(?:거|것|건|요건|조건|부분)|요건|조건|졸업\s*요건|이제)(?:은|는|들은|들|도)?\s*)*'
                        r'(?:(?:다|모두|전부|싹|이미)\s*)*(?:채운|채웠|채워|충족|만족|된|됐|됨|되었|끝난|끝났|끝|한|했|문제\s*없|이상\s*없|괜찮|완료)[^?]{0,10}[?？\s!.~]*')   # [12-26 F458] '자유선택 말고 다른 건 다 됐어?'·'전필 빼면 다 한 거야?'


_ALL_LACK = re.compile(r'\s*(?:(?:나|난|저|전|저는|나는|내가|제가|지금|현재|아직|졸업|까지|졸업까지|졸업하려면|졸업하려고|할려면|하려면|근데|그럼|그러면|아|야|혹시|그래서|이제|앞으로|더|졸업\s*요건|요건|조건|중에?)(?:은|는|에|에서|이|가)?\s*)*(?:(?:뭐|뭘|뭔|무엇|어떤\s*(?:거|게|요건))\S{0,2}\s*(?:(?:더|아직|좀|또|제일|가장|얼마나)\s*)*(?:부족|모자|남|빠[졌진]|덜|안\s*(?:채|들)|못\s*(?:채|들)|채워야|들어야|이수해야)\S*(?:\s*(?:돼|되\S*|하\S*|해|있\S*|거\S*|채웠\S*|들었\S*|말해\S*|알려\S*|정리\S*|보여\S*|얘기\S*|가르쳐\S*|좀))*|(?:부족한|모자란|모자라는|남은|빠진|비는|덜\s*채운|안\s*채운|못\s*채운)\s*(?:거|것|게|건|걸|요건|부분|조건)?\S{0,2}\s*(?:(?:뭐|뭔|무엇|있|알려|다|전부|모두|좀|또|더|말해|보여|줘|정리|얘기|가르쳐)\S{0,6}\s*)*)\s*[?？.!~ㅋㅎㅠㅜ\s]*')


def _one_thing(kg, text):
    """과목 하나나 균형교양 영역 하나를 말한 것인가 — 원래 이름이거나, 한 과목으로만 이어지는 줄임말('데통')."""
    from . import confirm as C
    base = G.BASE_KG or kg; flat = re.sub(r'\s|(?:과목|수업|영역)$', '', str(text or ''))
    if any(len(n['name']) >= 3 and re.sub(r'\s', '', n['name']) == flat for n in [*base.courses.values(), *(base.nodes[p] for p in base.targets(G.Rules(base).a('균형교양'), '구성'))]): return True
    if len(flat) < 2: return False
    hit = next((h for f in C._forms(flat) for k in [C._key(f)] for h in [sorted(C.index(base).key.get(k) or []) or C.shortened(C.index(base), k)] if h), []); return len({base.courses[c]['name'] for c in hit if c in base.courses}) == 1


def _but_one(kg, user, result, courses, after, prev, tail):
    """앞에서 과목이나 균형교양 영역을 말했으면(넷까지) 그것만 이수한 것으로 보고 남는 요건을 다시 판정한다. 무엇을 말했는지 모르면 붙이지 않는다."""
    from . import confirm as C
    base = G.BASE_KG or kg; flat = re.sub(r'\s', '', prev); R = G.Rules(base)
    named = sorted({n['name'] for n in base.courses.values() if len(n['name']) >= 3 and n['name'] in flat}, key=len, reverse=True); area = [base.nodes[p]['name'] for p in base.targets(R.a('균형교양'), '구성') if base.nodes[p]['name'] in flat]
    left_, one_ = flat, []
    for x in named:      # [rev27 B16] '고급자료구조' 안의 '자료구조'는 따로 말한 과목이 아님
        if x in left_: one_.append(x); left_ = left_.replace(x, ' ')
    named = one_; seen = left_
    for w in re.findall(r'[가-힣A-Za-z0-9]{2,14}', prev):      # [rev27 확인 줄] '고자구 남았어? → 그거 말고 나머지는 다 채웠지?'
        if re.sub(r'\s', '', w) not in seen: continue
        hit = next((h for f in C._forms(w) for k in [C._key(f)] for h in [sorted(C.index(base).key.get(k) or []) or C.shortened(C.index(base), k)] if h), []); names = {base.courses[c]['name'] for c in hit if c in base.courses}
        if len(names) == 1 and not names & set(named): named = [*named, *names]
    if not 1 <= len(named) + len(area) <= 4: return {}
    name = '·'.join([*sorted(named, key=lambda x: flat.find(x) if x in flat else len(flat)), *area]); adm = (result.get('범위') or {}).get('입학연도')
    def one(res0, cs):
        add = []
        for x in named:
            node = next(n for n in base.courses.values() if n['name'] == x); at = node['attrs']; rule = next((r for r in base.sources(node['id'], '대상 과목') if base.nodes[r]['attrs'].get('min_count')), None)
            done = sum(c.get('학수번호') == at.get('code') and (c.get('성적') or '').strip().upper() in G.PASS_GRADES for c in cs); times = max(1, base.nodes[rule]['attrs']['min_count'] - done) if rule else 1; kind = str(at.get('classification') or ''); kind += '-' + str(at['area']) if at.get('area') and kind in ('기초교양', '균형교양') else ''
            add += [{'년도': None, '학기': None, '이수구분': kind, '학수번호': at.get('code'), '과목명': x, '학점': at.get('credits') or 0, '성적': 'P'}] * times
        for x in area:
            p = next(p for p in base.targets(R.a('균형교양'), '구성') if base.nodes[p]['name'] == x); low = min([n['attrs']['credits'] for code, n in base.courses.items() if n['attrs'].get('credits') and (R.course_area.get(n['attrs'].get('code')) or R.course_area.get(code)) == p] or [0])
            add.append({'년도': None, '학기': None, '이수구분': '균형교양-' + x, '학수번호': '(가정)0', '과목명': x + ' 영역 과목', '학점': low, '성적': 'P'})
        res = G.judge(kg, {'department': None, 'admission_year': adm, 'courses': [*cs, *add], 'wagle_summary': {}}); parts = _left(res); lack, over = S._rest(kg, res, {})
        if not _rows(res): return None
        hard = [p for p in parts if not (0 < lack <= over and p[0] == _TOPS[2][1])]
        if not parts: return '맞음 — %s 말고 나머지 확인한 졸업 요건은 모두 채움%s' % (name, tail)
        if not hard: return '확정할 수 없음 — ' + S._maybe_rest(lack, over)
        return '아님 — %s 말고도 아직 남은 요건: %s%s' % (name, _show(hard), '. ' + S._maybe_rest(lack, over) if len(hard) < len(parts) else '')      # [rev27 B14]
    now = one(result, courses)
    return {name + OTHERS_KEY: S._both(now, one(after[0], after[1]) if after else None, S._thru(user))} if now else {}


def others(kg, user, result, courses, after, turns=()):
    """[12-26 F421] '(전공필수 뭐 남았어?) 나머지는 다 채운 거지?' — 앞에서 말한 구분을 채웠다고 볼 때 남는 요건이 있는가. 풀이가 그 구분을 다시 물은 말로 바뀌어 전공필수 부족만 되풀이함."""
    q, prev = str(user.get('질문') or ''), str((turns or [''])[-1] or '')
    named_ = None if _OTHERS_MET.fullmatch(q) else _BUT_NAMED.fullmatch(q)      # [12-26 F458]
    if named_:
        prev = named_[1]
        parts_ = [p for p in re.split(r'\s*[,·]\s*|\s*(?:이랑|랑|하고|와|과|그리고)\s+', prev) if p.strip()]
        if not S._kinds(prev) and not _one_thing(kg, prev) and not (2 <= len(parts_) <= 4 and all(_one_thing(kg, p) for p in parts_)): return {}      # [12-26 F509] 과목을 둘 이상 말함
    elif not _OTHERS_MET.fullmatch(q) or re.search(r'면(?:\s|[?？]|$)', q) or not re.search(r'부족|모자|남|빠[진졌]|덜|채[웠운]|충족|뭐|다\s', prev): return {}
    kinds = S._kinds(prev); rows = result.get('요건별') or []; lacking = [r['요건'] for r in rows if r.get('결과') == '부족']; open_ = [r['요건'] for r in rows if r.get('결과') == '확인하지 못함']
    tail = '(원문이 정하지 않아 가리지 못한 요건: %s)' % ', '.join(open_) if open_ else ''
    if not kinds:
        if not lacking or S._OTHER.search(prev): return {}
        if not _ALL_LACK.fullmatch(prev): return _but_one(kg, user, result, courses, after, prev, tail)      # [12-26 F454] '데이타통신 아직 남았지? → 나머지는 다 채운 거지?'에 무조건 '맞음'
        return {'모자란 요건%s' % OTHERS_KEY: {'답': '맞음 — 모자란 요건(%s) 말고 나머지 확인한 요건은 모두 채움%s' % (', '.join(lacking), tail)}}
    if any(i not in _CLASS for _n0, i in kinds): return {}
    name = '·'.join(n for n, _i in kinds)
    def one(res0, cs):
        res, _more = fill(kg, res0, cs, [i for _n0, i in kinds]); parts = _left(res); lack, over = S._rest(kg, res, {})
        if not _rows(res): return None
        hard = [p for p in parts if not (0 < lack <= over and p[0] == _TOPS[2][1])]
        if not parts: return '맞음 — %s 말고 나머지 확인한 졸업 요건은 모두 채움%s' % (name, tail)
        if not hard: return '졸업 잔여학점 하나만 확정할 수 없고 그 밖의 확인한 요건은 모두 채움(%s 제외) — %s%s' % (name, S._maybe_rest(lack, over), tail_ if (tail_ := re.sub(r'졸업 잔여학점(?:, )?|, 졸업 잔여학점', '', tail)) and re.search(r': \S', tail_) and not re.search(r': \)', tail_) else '')      # [12-26 F477]
        return '아님 — %s 말고도 아직 남은 요건: %s%s' % (name, _show(hard), '. ' + S._maybe_rest(lack, over) if len(hard) < len(parts) else '')      # [rev27 B14]
    now = one(result, courses)
    return {name + OTHERS_KEY: S._both(now, one(after[0], after[1]) if after else None, S._thru(user))} if now else {}


def _and(names, end=''):
    """['전공필수', '전공선택'] → '전공필수와 전공선택을'(end='을')"""
    tail = lambda n: (ord(n[-1]) - 44032) % 28 if '가' <= n[-1] <= '힣' else 0
    return ''.join(n + ('과 ' if tail(n) else '와 ') for n in names[:-1]) + names[-1] + ('' if not end else '을' if tail(names[-1]) else '를')


def reading(kg, user, cell):
    """앞의 가정을 이어 받은 답이면 질문 풀이에 그 가정을 적는다(풀이에서 빠지면 지금 값으로 답함)."""
    said = str(user.get('질문') or '').strip(); rest = next((k for k in cell if k.endswith(OTHERS_KEY)), None); along_ = next((m for m in (re.fullmatch(r'(.+?)[을를] 채우면 (.+?)에 함께 반영되는 값', k) for k in cell) if m), None)
    if rest: return '%s — %s은 모두 채웠는지 묻는다' % (said, rest)   # [12-26 F421]
    if along_ and '·' in along_[1] and along_[1].replace('·', '') not in re.sub(r'[\s·,]', '', said): return '앞 질문에 이어 %s 함께 모두 채우는 경우를 묻는다(마지막에 말한 것 하나만 더하는 것이 아님). 그렇게 채우면 %s 학점은 모두 얼마가 되고, 그것으로 %s 요건까지 다 채워지는지' % (_and(along_[1].split('·'), '을'), along_[2], along_[2])   # [12-26 F457]
    if along_: return '%s — %s에서 모자란 것을 모두 채우면 %s 학점은 얼마가 되고, 그것으로 %s 요건까지 다 채워지는지 묻는다' % (said, along_[1], along_[2], along_[2])   # [12-26 F417] '(균교 채우면 교양도 끝나?) 기초교양까지 채우면?'의 풀이가 기초교양만 적혀 칸의 32학점 대신 30학점이라고 답함
    name = next((k for k in cell if k.startswith('앞에서 말한 대로 ') and k.endswith(' 모두 채웠을 때')), None)
    if not name: return None
    name = re.sub(r'만$', '', name[len('앞에서 말한 대로 '):-len(' 모두 채웠을 때')]); return '%s — 앞에서 말한 대로 %s%s 모두 채웠다고 볼 때의 값을 묻는다(지금 상태가 아니라 가정)' % (str(user.get('질문') or '').strip(), name, '을' if (ord(name[-1]) - 44032) % 28 else '를')
