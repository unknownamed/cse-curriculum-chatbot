"""[12-28] 졸업까지 남은 것 전체를 물은 답이 요건 8~12개를 한 문단에 늘어놓아 읽기 어려움(사용자 "가독성이 떨어진다"). 남은 것을 전공·교양·졸업 잔여학점으로 묶어 주고 묶음마다 목록으로 쓰게 한다.
성적표로 판정한 학생이 남은 것 전체를 물었고 적을 것이 3줄 이상일 때만 — 되는지·몇 학점인지만 묻는 질문은 그대로 둔다."""
import re
from . import grad_compute as C, grad_focus as GF, grad_judge as G, grad_lists as GL, type_fix

KEY, SHAPE = '졸업까지 남은 것(묶음)', '답의 모양'
_ASKS = re.compile(r'뭐|뭘|머가|무슨|무엇|어떤|어느|정리|전부|모두|싹|빠짐|다\s*(?:알려|말해|봐)|판정|충족\s*여부|부족|모자|남은|비는|들어야\s*(?:하|되|할|될)|안\s*되는')
_SHORT = re.compile(r'몇|얼마|퍼센트|%|왜|때문|제일|가장|더한|합치|합하|(?:돼|되|되나|되는\s*거|되는\s*건가|가능|할\s*수\s*있|맞|끝|괜찮)\S{0,4}\s*[?？]*\s*$')
_PASSED = re.compile(r'(?:다|모두|전부|싹)\s*(?:붙|통과|패스|따|이수|끝)\S{0,3}면|(?:통과|패스|이수)\s*(?:한다고|했다고)')   # '이번 학기 다 붙으면 나 뭐 남아?'
_MAJOR = ('전공필수 과목', '전공필수 학점', '전공선택 학점')
_BASIC = ('미래설계', 'AI융합기초', '열린사고와표현', '글로벌의사소통')
_LIB = (*_BASIC, '기초교양 학점', '균형교양 영역', '균형교양 학점', '교양 잔여학점')


def _whole(sel):
    return any(isinstance(o, dict) and o.get('항목') == '전체' and o.get('연산') in ('부족한 것', '과목 목록', '충족 여부', '전체 판정') for o in sel.get('물은 것') or [])


def _node(kg, name):
    return next((n for n in kg.courses.values() if n['name'] == name), None)


def _course(kg, name, note):
    n = _node(kg, name); bits = [x for x in ('%s학점' % G._num((n or {}).get('attrs', {}).get('credits') or 0) if n else '', GF._offered(n) if n else '', note) if x]
    return name + ('(%s)' % ', '.join(bits) if bits else '')


def _line(kg, row, text, now):
    """요건 한 줄 → 묶음 안의 줄들. text = grad_focus.gaps가 적은 말(부족 학점·지금 듣는 과목까지)."""
    name = row['요건']
    if name == '전공필수 과목': return ['전공필수: ' + ', '.join(_course(kg, x, '지금 듣는 중' if x in now else '') for x in row.get('빠진 과목') or [])]
    m = re.match(r'(.+?) 가운데 (\d+)과목', str(row.get('기준') or ''))
    if m:
        pick = [_node(kg, x.strip()) for x in m[1].split(',')]; cr = {G._num(n['attrs'].get('credits') or 0) for n in pick if n}
        tail = re.search(r'\((지금 듣는 과목을[^)]*)\)\s*$', text)
        return ['%s: %s 가운데 %s과목%s%s' % (name, m[1], m[2], '(%s학점)' % cr.pop() if len(cr) == 1 and all(pick) else '', ' — ' + tail[1] if tail else '')]
    if name == '균형교양 영역': return ['균형교양: %s 영역에서 %s1과목 이상%s' % (', '.join(row.get('빠진 영역') or []), '영역마다 ' if len(row.get('빠진 영역') or []) > 1 else '', ''.join(' — ' + x for x in re.findall(r'\((지금 듣는 과목을[^)]*)\)\s*$', text)))]
    return ['%s: %s' % (name, text)]


def groups(kg, base, then):
    lines = GF.gaps(kg, base, then); rows = {r['요건']: r for r in base.get('요건별') or []}; after = {r['요건']: r for r in (then or {}).get('요건별') or []}; out = {}
    def put(total, title, names):
        have = [n for n in names if n in lines]
        if '전공필수 과목' in have and '전공필수 학점' in have: have.remove('전공필수 학점')   # 과목마다 학점이 적혀 있음
        if '기초교양 학점' in have and any(n in have for n in _BASIC): have.remove('기초교양 학점')
        body = [x for n in have for x in _line(kg, rows[n], lines[n], GF._taking(rows[n], after.get(n)))]
        tail = re.search(r'\(지금 듣는 과목을[^)]*\)$', lines.get(total) or '')
        if tail: body = [x[:-len(tail[0])] if x.endswith(tail[0]) else x for x in body]   # 제목과 같은 말은 한 번만
        if total in lines or body: out[title + (' — ' + lines[total] if total in lines else ' — 전체 학점은 채움, 아래만 남음')] = body or ['과목은 정해져 있지 않음']
    put('전공 학점', '전공', _MAJOR); put('교양 학점', '교양', _LIB)
    if '졸업 잔여학점' in lines: out['졸업 잔여학점 — ' + (lines['졸업 잔여학점'] if '원문이 정하지' not in lines['졸업 잔여학점'] else lines['졸업 잔여학점'].split(' — ')[0])] = ['자유선택 교과목으로 채움']
    rest = [n for n in lines if n not in (*_MAJOR, *_LIB, '전공 학점', '교양 학점', '졸업 잔여학점', '졸업학점')]
    if rest: out['그 밖의 요건'] = ['%s: %s' % (n, lines[n]) for n in rest]
    return out, lines.get('졸업학점')


def electives(kg, courses):
    """들을 수 있는 전공선택 과목을 편성 학년·학기마다 한 줄로."""
    by = {}
    for n in kg.courses.values():
        a = n['attrs']
        if a.get('classification') != '전공선택' or not a.get('year') or any((c.get('성적') or '').strip().upper() in G.PASS_GRADES or not (c.get('성적') or '').strip() for c in GL.GR._find(kg, n, courses)): continue
        by.setdefault(GF._offered(n), []).append('%s(%s)' % (n['name'], G._num(a.get('credits') or 0)))
    return dict(sorted(by.items(), key=lambda x: (len(re.findall(r'\d', x[0].split('학년')[0])) > 1, x[0])))   # 학년 순, 여러 학년에 걸친 과목(현장실습)은 끝에


def write(kg, user, sel, said, judged, state):
    asked = user.get(GF.KEY) if isinstance(user.get(GF.KEY), dict) else {}; q = str((said or [''])[-1])
    if not judged or list(asked) != ['졸업 전체'] or not _whole(sel) or not (_ASKS.search(q) or re.search(r'다시|기준|치고|쳐서', q) and _ASKS.search(str(user.get('질문 풀이') or ''))) or re.search(r'말고|빼고|제외', q) or _SHORT.search(q) and not re.search(r'뭐|뭘|머가|무슨|무엇|어떤|정리', q): return user
    result, courses = judged[:2]
    if result.get('결론') == '판정하지 않음' or not isinstance(asked['졸업 전체'], dict): return user
    then = C.after_pass(kg, state, result, courses); base = result; all_pass = bool(then and (_PASSED.search(q) or re.search(r'^\s*(?:그러고\s*나면|그렇게\s*되면|그러면\s*그|그\s*(?:뒤|다음|후)(?:엔|에는|에)?)', q) and any(type_fix._PASS.search(str(x)) for x in (said or [])[-4:-1])))   # [12-29]
    if all_pass: base, then = then[0], None
    got, short = groups(kg, base, then[0] if then else None)
    if sum(len(v) for v in got.values()) < 3: return user
    low = lambda r: (r.get('모든 요건을 채우는 데 더 들어야 할 학점') or {}).get('최소')
    cell = {'결론': '부족한 요건 있음'}
    if all_pass: cell['기준'] = '지금 듣는 과목을 모두 통과했을 때'
    if low(base): cell['모든 요건을 채우려면 더 들어야 하는 최소 학점'] = '%s학점%s' % (G._num(low(base)), '(지금 듣는 과목을 모두 통과하면 그 뒤에 %s학점)' % G._num(low(then[0])) if then and low(then[0]) is not None else '')
    if short and low(base) and not short.startswith('%s학점' % G._num(low(base))): cell['졸업학점 합계만 보면'] = short
    cell.update(got)
    met = [x['요건'] for x in base.get('요건별') or [] if x['결과'] == '충족' and x['요건'] != '교양 인정 상한'] if re.search(r'판정|충족\s*여부|요건\S*\s*(?:계산|확인)', q) else []
    if met: cell['이미 채운 요건'] = ', '.join(met)
    pick = electives(kg, courses) if GL.LEFT in asked['졸업 전체'] and any(x.startswith('전공선택') for v in got.values() for x in v) else {}
    if pick: cell['고를 수 있는 전공선택 과목(괄호는 학점, 이 가운데 필요한 학점만큼만 들으면 됨)'] = pick
    unsure = asked['졸업 전체'].get('원문이 정하지 않아 충족을 가리지 못한 요건')
    if unsure: cell['원문이 정하지 않아 충족을 가리지 못한 요건'] = unsure
    out = {k: v for k, v in user.items() if k != GF.KEY}
    out[GF.KEY] = {KEY: cell}
    out[SHAPE] = '첫 문장에 결론(더 들어야 하는 최소 학점)을 쓴다. 그다음 "%s"의 묶음마다 **묶음 이름 — 남은 양**을 굵은 제목 한 줄로 쓰고, 그 안의 줄을 빠짐없이 "- "로 시작하는 목록으로 쓴다. 묶음과 줄의 값은 그대로 옮기고 합치거나 더하지 않는다. 꼭 들어야 하는 과목과 골라 들으면 되는 과목이 구분되게 쓴다. %s%s' % (KEY, '"이미 채운 요건"은 맨 끝에 한 줄로만 쓴다.' if met else '이미 채운 요건은 쓰지 않는다.', ' 고를 수 있는 전공선택 과목은 마지막 묶음으로, 학년·학기마다 한 줄에 과목을 이어 쓴다.' if pick else '')
    return out


def on(user):
    return SHAPE in user
