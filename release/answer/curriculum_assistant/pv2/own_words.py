"""[12-27 밤] 실제로 틀렸다고 확인한 세 가지(사용자 "ㄱㄱ"): 지시로 두 번 안 고쳐진 문장을 답이 나온 뒤 프로그램이 바로잡고, 내 기록이 있는데 규정만 답하던 물음은 둘 다로 읽는다."""
import re

_WHAT = re.compile(r'(?:뭐|뭘|뭣|무엇|무슨|어떤|어느)\S{0,3}\s*(?:\S{1,6}\s+){0,2}(?:들어야|이수해야|채워야|해야)')
_ELSE = re.compile(r'친구|선배|후배|동기|동생|(?<![가-힣])형|언니|오빠|누나|걔|애들|학생들|신입생|편입|전과|부전공|복수|복전|연계|융합전공|보통|일반적|원칙|원래|다른\s*사람|\d\s*학번|학년|학기')


def both(kg, sel, q):
    """[F649] 성적표를 넣고 '균형교양은 뭐 들어야 해?'라고 하면 규정만 말하고 이미 채운 것을 말하지 않음 — 요건·영역에서 들을 것을 묻는 말은 규정과 내 기록을 함께 묻는 것이다."""
    q = str(q or ''); kinds = {kg.nodes[n]['kind'] for n in sel.get('nodes') or [] if n in kg.nodes}
    if sel.get('질문 대상') != '규정' or sel.get('route') != 'LOOKUP' or sel.get('courses') or not kinds & {'요건', '영역'} or not _WHAT.search(q) or _ELSE.search(q): return False
    sel['질문 대상'] = '둘 다'; sel['대상 고침'] = '규정'
    return True


_WITH = {'균형교양 학점': ('균형교양 영역',), '균형교양 영역': ('균형교양 학점',), '전공필수 학점': ('전공필수 과목',), '전공필수 과목': ('전공필수 학점',), '기초교양 학점': ('미래설계', 'AI융합기초', '열린사고와표현', '글로벌의사소통')}   # 한쪽만 말하면 다 채운 것으로 읽히는 요건


def _got(name, now):
    """물은 항목의 '지금' 글에서 (채움?, 이름과 값) — 값은 이수표 계산 그대로."""
    parts = [x.strip() for x in str(now).split('|')]
    if '충족' in parts:
        m = re.search(r'학생\s*(\d+(?:\.\d+)?학점)', str(now)); return True, name + ('(%s)' % m.group(1) if m else '')
    if '부족' in parts:
        gone = next((x[len('빠진 과목'):].strip() for x in parts if x.startswith('빠진 과목')), None) or next((x[len('빠진 영역'):].strip() for x in parts if x.startswith('빠진 영역')), None); left = next((x for x in parts if re.fullmatch(r'부족\s*\d+(?:\.\d+)?학점', x)), None)
        if gone: return False, '%s 중 %s' % (name, gone)
        if left: return False, '%s %s' % (name, left.split()[-1])
        if '학생 이수 기록 없음' in parts: return False, name
    return None


def status(answer, user, sel, q):
    """[F649] 둘 다로 읽었는데 답이 규정만 말하고 내 기록을 빠뜨리면, 물은 요건의 지금 값을 한 줄로 붙인다."""
    if not answer or sel.get('질문 대상') != '둘 다' or not _WHAT.search(str(q or '')) or _ELSE.search(str(q or '')) or re.search(r'이수\s*내역|현재|지금|이미|이수했|이수하셨|들으셨|채우셨|채웠|충족(?:했|하셨|한|된)|남[았은]|부족', answer): return answer
    asked = (user.get('물은 항목') or {}).get('요건') if isinstance(user.get('물은 항목'), dict) else None
    every = user.get('이수 내역') if isinstance(user.get('이수 내역'), dict) else {}; every = every.get('요건별') or {}
    now = {k: v.get('지금') for k, v in (asked or {}).items() if isinstance(v, dict)}
    for k in list(now):
        for x in _WITH.get(k, ()): now.setdefault(x, every.get(x))
    got = [_got(k, v) for k, v in now.items()]
    if not got or len(got) > 6 or None in got: return answer
    done, left = [x for ok, x in got if ok], [x for ok, x in got if not ok]; said = []
    if done: said.append('%s 요건을 채우셨습니다.' % ', '.join(done))
    if left: said.append('아직 남은 것은 %s입니다.' % ', '.join(left))
    return answer.rstrip() + '\n\n넣으신 이수 내역으로는 ' + ' '.join(said)


def _parts(text):
    """문단은 두고 문단 안을 문장으로 나눈다(앞 빈칸 포함)."""
    return [re.findall(r'.+?(?:[.!?](?=\s|$)|$)', line, re.S) if line.strip() else [line] for line in text.split('\n')]


def _join(rows): return re.sub(r'\n{3,}', '\n\n', '\n'.join(''.join(r).strip() for r in rows)).strip()


_NONE = re.compile(r'(?:기준|요건|교육\s*과정|경과\s*조치)[^.\n]{0,45}?(?:자료|근거)\S{0,3}[^.\n]{0,16}?(?:없|않)')


def cohort(answer, kg, user, sel, q):
    """[F650] 이전 학번 성적표 대화에서 '내 학번 기준'이 자료에 없다고 함 — 19쪽에 그 학번의 소급 학점은 있다. 그 문장을 빼고 값을 한 줄로 알린다. 판정하지 않는 것은 그대로."""
    key = next((k for k in user if k.startswith('이 학번의 19쪽 경과조치 학점')), None); y = (sel.get('slots') or {}).get('curriculum_year')
    if not key or not answer or not isinstance(y, int): return answer
    got = re.search(r'(교양\s*\d+)\s*·\s*(전공필수\s*\d+)\s*·\s*(전공선택\s*[\d()]+)', ' '.join(user[key]))
    if not got: return answer
    major, core = re.search(r'\d+(?:\(\d+\))?', got.group(3)).group(), got.group(1).split()[-1]
    has = re.search(r'교양\S{0,3}\s*(?:학점\s*)?%s(?!\d)' % core, answer) and re.search(r'%s' % re.escape(major.split('(')[0]), answer)
    rows = _parts(answer); wrong = [s for r in rows for s in r if _NONE.search(s) and not re.search(r'총\s*(?:이수\s*)?학점|나머지|세부', s)]
    if not wrong and (has or not re.search(r'학번|원래|적용', str(q or ''))): return answer
    out = _join([[s for s in r if s not in wrong] for r in rows]) if wrong else answer.strip()
    if not re.search(r'판정하지|판정할\s*수\s*없|판단하지', out): out = ('이 챗봇은 %d학번 기준으로만 판정하므로, %d학번 기준으로는 졸업 요건 충족 여부를 판정하지 않습니다. ' % (kg.curriculum['연도'], y) + out).strip()
    if has and not wrong: return out
    m = re.fullmatch(r'(\d+)(?:\((\d+)\))?', major); opt = m.group(1) + '학점' + ('(최소전공인정학점 %s학점)' % m.group(2) if m.group(2) else '')
    return out + '\n\n%d학번에게 적용되는 학점은 19쪽 경과조치에 교양 %s학점, %s학점, 전공선택 %s으로 나와 있습니다. 졸업에 필요한 총 학점은 그 표에 없어 이 값만으로 판정하지는 않습니다.' % (y, core, got.group(2), opt)


_DONE = re.compile(r'이수(?:를)?\s*(?:완료|처리|한\s*것|된\s*것)?\S{0,2}\s*(?:상태)?\S{0,2}\s*(?:잡힙니다|잡혀\s*있습니다|처리됩니다|처리되어\s*있습니다|인정됩니다|간주됩니다|되어\s*있습니다)')


def unseen(answer, sel):
    """[F651] 성적표가 없는데 '이수 완료로 잡힙니다'라고 단정함 — 그 말만 빼고, 확인할 수 없다는 말을 맨 앞에 둔다."""
    if not sel.get('성적표 없이 본인 기록을 물음') or not _DONE.search(answer or ''): return answer
    rows = []
    for r in _parts(answer):
        keep = []
        for s in r:
            m = _DONE.search(s)
            if m and not re.search(r'없|않|못|만약|되면|이라면|경우', s):
                head = re.match(r'(.*?(?:해야|하여야)\s*하)(?:며|고|므로|기\s*때문에)', s[:m.start()], re.S)
                if not head: continue
                s = head.group(1)[:-1].rstrip() + ' 합니다.'
            keep.append(s)
        rows.append(keep)
    out = re.sub(r'^(?:네|예)[,.]?\s*', '', _join(rows)); lead = '이 대화에는 성적표가 없어, 본인 기록에 이수 완료로 되어 있는지는 확인할 수 없습니다.'
    out = re.sub(r'(?:다만\s*)?이 대화에는 성적표가 없어[^\n]*확인하지 못했습니다\.', '', out).strip()
    return (lead + ' ' + out).strip()
