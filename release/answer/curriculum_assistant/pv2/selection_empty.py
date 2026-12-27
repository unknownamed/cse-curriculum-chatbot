"""[12-23 fix2 P318] 조회하기로(LOOKUP) 해 놓고 항목·과목을 하나도 고르지 않은 경우의 안전장치(모델 없음).
  질문 풀이에 그대로 적힌 과목 이름과, 그래프 항목 이름에 드물게 나오는 낱말이 풀이에 있는 항목을 근거로 붙인다.
  낱말 목록을 손으로 적지 않는다 — 그래프 이름에서만. 무엇을 붙였는지 sel['빈 고르기 채움']에 남긴다."""
import math
import re

MAX_NODES = 4
_WORD = re.compile(r'[가-힣A-Za-z0-9]{3,}')   # 주제어: 이름 머리(':'·'(' 앞)의 세 글자 이상
_FORM = re.compile(r'(?:는|에게|으로|이며|하여)$|^[0-9]+(?:학점|과목)$')   # 풀이말·토씨가 붙은 꼴과 수량은 주제어가 아님


def _index(kg):
    got = getattr(kg, '_empty_index', None)
    if got: return got
    mine = set(_WORD.findall(' '.join(n['name'] for n in kg.concepts if n['kind'] == '전공유형')))   # '컴퓨터공학과 단일전공' — 늘 붙는 말
    rows = []
    for n in kg.concepts:
        if n['kind'] not in ('규정', '요건', '영역', '교과 구분', '과목 묶음'): continue
        rows.append((n['id'], {w for w in _WORD.findall(re.split(r'[:(]', n['name'])[0]) if not _FORM.search(w)} - mine))
    df = {}
    for _, ws in rows:
        for w in ws: df[w] = df.get(w, 0) + 1
    kg._empty_index = (rows, df)
    return kg._empty_index


def fill(kg, sel, wide=False):
    """wide([12-25 P223]): 조회문만 있는 턴에도 돌고, 설명(연계표·로드맵·배분표)·조건·표시 기호도 붙인다 — 이수 내역이 없는 대화용."""
    if sel.get('route') != 'LOOKUP' or any(sel.get(k) for k in ('nodes', 'courses') + (() if wide else ('cypher', 'list_courses'))): return False
    text = sel.get('question_resolved') or ''
    names = sorted({n['name'] for n in kg.courses.values() if len(n['name']) >= 2 and n['name'] in text}, key=len, reverse=True)
    names = [n for i, n in enumerate(names) if not any(n in m for m in names[:i])]
    courses = [k for k, n in kg.courses.items() if n['name'] in names]
    rows, df = _wide_index(kg) if wide else _index(kg); score = {}
    named = {i for i, _ws, whole in rows if whole and whole in _flat(text)} if wide and sel.get('list_courses') and not sel.get('cypher') else set()   # [12-25 F148] 목록만 청한 턴은 이름이 통째로 나온 항목을 먼저
    if wide: rows = [(i, ws) for i, ws, _h in rows]
    for i, ws in rows:
        hit = [w for w in ws if w in text]
        s = sum(math.log(1 + len(rows) / df[w]) for w in hit)
        if i in named: s += NEED
        if s and (not wide or s >= NEED): score[i] = s
    top = sorted(score, key=lambda i: -score[i])[:MAX_NODES]
    top = [i for i in top if score[i] >= 0.6 * score[top[0]]] if top else []
    if not courses and not top: return False
    sel['courses'] = list(dict.fromkeys(list(sel.get('courses') or []) + courses[:3])); sel['nodes'] = top
    sel['빈 고르기 채움'] = {'과목': sel['courses'], '항목': top}
    return True


def by_area(kg, sel):
    """[12-26 F399] 조회하기로 해 놓고 아무것도 고르지 않았고 드문 낱말로도 못 찾은 턴 — 풀이에 이름이 적힌 영역·교과 구분(균형교양·전공필수…)의 요건·규정 가운데 풀이와 글자가 가장 많이 겹치는 것."""
    if sel.get('route') != 'LOOKUP' or any(sel.get(k) for k in ('nodes', 'courses', 'cypher', 'list_courses')): return False
    text = _flat(sel.get('question_resolved')); head = lambda n: _flat(re.split(r'[:(]', n['name'])[0]); pairs = lambda s: {s[i:i + 2] for i in range(len(s) - 1)}
    names = {head(n) for n in kg.concepts if n['kind'] in ('영역', '교과 구분')}; hit = [w for w in names if len(w) >= 3 and w in text]
    if not hit: return False
    asked = pairs(text); score = {n['id']: len(pairs(head(n)) & asked) for n in kg.concepts if n['kind'] in ('영역', '교과 구분', '요건', '규정', '과목 묶음') and any(w in head(n) for w in hit)}
    top = sorted(score, key=lambda i: -score[i])[:MAX_NODES]; top = [i for i in top if score[i] >= 0.5 * score[top[0]]]
    sel['nodes'] = top; sel['빈 고르기 채움'] = {'과목': [], '항목': top, '까닭': '풀이에 영역·교과 구분 이름이 있음'}
    return True


def asked_requirement(kg, sel):
    """[12-26 F512] 조회하기로 해 놓고 고른 것이 없는 턴에 채우기가 '26학번'(학생 유형)만 붙였으면, 그것은 조건이지 물은 것이 아니다('안녕 → 26학번인데 졸업하려면 몇 학점?'에 자료가 없다고 답함). 풀이가 이름으로 말한 학점 요건을 붙인다.
    '졸업하려면 총 몇 학점'처럼 다른 요건 이름 없이 졸업만 말했으면 졸업학점이다."""
    if sel.get('route') != 'LOOKUP' or any(sel.get(k) for k in ('courses', 'cypher', 'list_courses')): return False
    had = list(sel.get('nodes') or [])
    if had and not (sel.get('빈 고르기 채움') and all((kg.nodes.get(i) or {}).get('kind') == '학생 유형' for i in had)): return False
    text = str(sel.get('question_resolved') or '')
    if '학점' not in text: return False
    from . import general_fix
    ids = [i for _n, i in general_fix.said_requirements(kg, text)]
    if not ids and re.search(r'(?<![가-힣])졸업(?!\s*(?:논문|인증|잔여))', text): ids = [i for k, i in general_fix.requirement_table(kg).items() if k == '졸업학점']
    if not ids: return False
    sel['nodes'] = had + ids[:MAX_NODES]; sel['빈 고르기 채움'] = {'과목': [], '항목': sel['nodes'], '까닭': '풀이가 말한 학점 요건'}
    return True


def by_year(kg, sel, text):
    """[12-25 F234] '2학년 때는 뭐 들어야 해?'를 조회하기로 해 놓고 아무것도 고르지 않음 → 학년·학기별로 모은 편성 전공 과목 표를 붙인다."""
    if sel.get('route') != 'LOOKUP' or any(sel.get(k) for k in ('nodes', 'courses', 'cypher')) or not re.search(r'[1-4]\s*학년', '%s %s' % (text or '', sel.get('question_resolved') or '')): return False
    hit = [n['id'] for n in kg.concepts if any('학년·학기' in (r.get('values') or r) for r in n.get('member_rows') or n.get('rows') or [] if isinstance(r, dict))] or [i for i in ('IX.MAJOR_BY_TERM',) if i in kg.nodes]
    if not hit: return False
    sel['nodes'] = hit[:1]; sel['빈 고르기 채움'] = {'항목': hit[:1]}
    return True


# ── [12-24 P107·P52] '자료에 없음'·'되묻기'로 내면서 항목도 과목도 조회도 고르지 않은 질문 ──
# 질문 글에 그래프 항목의 이름이나 표의 칸 이름이 있으면 그 항목을 근거로 붙인다 — 자료에 있는 것을 없다고 답하지 않게.
#   (가) 항목 이름 머리가 띄어쓰기를 빼고 통째로 있음('학과권장교과목').  (나) 이름·칸 이름의 드문 낱말이 질문의 낱말 첫머리부터 있음('최소전공학점 제도').
#   줄임말(전선·전필·균교)은 그래프 이름에서 규칙으로 만든 짝(short_names)으로 풀어 본다('심화전선' → '심화전공선택'). 낱말을 손으로 적지 않는다.
NEED = 4.0        # 드문 낱말(이름에 쓰인 항목이 다섯 남짓 이하)이 하나는 있어야 넘는 무게
WHOLE = 5         # 이름 머리를 통째로 볼 때의 최소 글자 수
_TAIL = re.compile(r'(?:는|에게|으로|이며|하여|원문|한다|된다|에|을|를)$|^[0-9]+(?:학점|과목)?$')
_flat = lambda s: re.sub(r'\s+', '', str(s or ''))
_VERB = re.compile(r'(?:하지|하면|하여야|하고|하는|되지|되면|되는|않은|않는)$|(?<!제)한$|된$')   # [12-26 F399] '이수하지'·'이수한'은 무엇을 물었는지 알려 주지 않음


def _labels(x, out):
    if isinstance(x, dict):
        if isinstance(x.get('label'), str): out.add(x['label'])
        for v in x.values(): _labels(v, out)
    elif isinstance(x, list):
        for v in x: _labels(v, out)
    return out


def _wide_index(kg):
    got = getattr(kg, '_rescue_index', None)
    if got: return got
    c = kg.curriculum
    mine = set(_WORD.findall(' '.join(n['name'] for n in kg.concepts if n['kind'] == '전공유형'))) | set(_WORD.findall(' '.join(str(v) for v in c.values() if isinstance(v, str)))) | {'교육과정', '학년도'}; dept = _flat(c.get('학과'))   # [12-25 F316] '컴퓨터공학과 사무실 어디야?'의 '컴퓨터공학'은 학과 이름의 앞부분
    rows = []
    for n in kg.concepts:
        head = re.split(r'[:(]', n['name'])[0]
        words = {w for t in _labels(n, {head}) for w in _WORD.findall(t) if not _TAIL.search(w) and not _VERB.search(w) and not dept.startswith(w)} - mine
        whole = _flat(head)
        rows.append((n['id'], words, whole if len(whole) >= WHOLE and whole not in mine and n['kind'] != '전공유형' else ''))
    df = {}
    for _, ws, _h in rows:
        for w in ws: df[w] = df.get(w, 0) + 1
    kg._rescue_index = (rows, df)
    return kg._rescue_index


def spelled(kg, text):
    """질문 글의 줄임말을 그래프 이름으로 푼 글 — '심화전선' → '심화전공선택'."""
    from . import short_names
    _n, short, _d, _k = getattr(kg, '_short_names', None) or short_names._build(kg)
    for k, full in short.items(): text = text.replace(k, full)
    return text


def _starts(word, text):
    """낱말 첫머리부터 있으면 참 — '봉림소프트웨어전' 속의 '소프트웨어', '졸업학점에' 속의 '학점에'는 아님."""
    return re.search(r'(?<![가-힣A-Za-z0-9])' + re.escape(word), text) is not None


def _by_name(kg, utterance):
    """질문 글에 이름(머리 통째 또는 드문 낱말)이 나온 항목 — 무게가 큰 것부터 MAX_NODES개."""
    rows, df = _wide_index(kg); score = {}
    for text in dict.fromkeys((str(utterance or ''), spelled(kg, str(utterance or '')))):
        flat = _flat(text)
        for i, ws, whole in rows:
            hit = [w for w in ws if w in text]
            s = sum(math.log(1 + len(rows) / df[w]) for w in hit) if any(_starts(w, text) for w in hit) else 0
            if whole and whole in flat: s += NEED
            if s >= NEED: score[i] = max(s, score.get(i, 0))
    top = sorted(score, key=lambda i: -score[i])[:MAX_NODES]
    return [i for i in top if score[i] >= 0.75 * score[top[0]]] if top else []


def _by_value(kg, sel, utterance):
    """[12-25 F299] '봉림소프트웨어전 그거 뭐하는거야?' — 항목·과목 이름이 아니라 항목의 값(로드맵의 비교과 프로그램 칸)에만 적힌 이름. 질문이나 고르기의 언급에 그 값이 통째로 있으면 그 항목."""
    index = getattr(kg, '_value_index', None)
    if index is None:
        index = {}; own = {_flat(c['name']) for c in kg.courses.values()} | {_flat(re.split(r'[:(]', n['name'])[0]) for n in kg.nodes.values()}
        for n in kg.concepts:
            for f in n.get('facts') or []:
                v = _flat(f.get('value')) if isinstance(f.get('value'), str) else ''
                if WHOLE < len(v) <= 20 and re.fullmatch(r'[가-힣A-Za-z]+', v) and v not in own and not _flat(kg.curriculum.get('학과')).startswith(v): index.setdefault(v, set()).add(n['id'])
        kg._value_index = index = {k: sorted(v) for k, v in index.items() if len(v) <= MAX_NODES}
    texts = [_flat(utterance)] + [_flat(m.get('언급') if isinstance(m, dict) else m) for m in sel.get('mentions') or []]
    return list(dict.fromkeys(i for v, ids in index.items() if any(v in t for t in texts) for i in ids))[:MAX_NODES]


def nicknamed(kg, sel, utterance):
    """[12-26 F412] '봉림머시기 그거 몇학년때 하는거야'·'봉림소프트웨어전 그거 꼭 나가야 됨?' — 찾지 못한 이름이 항목의 값(로드맵의 비교과 프로그램 칸)에만 적힌 이름이면 그 항목으로."""
    from .confirm import VAGUE
    lost = [m.get('언급') for m in sel.get('unresolved_mentions') or [] if isinstance(m, dict) and m.get('언급')]
    if not lost or sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE', 'CLARIFY'): return False
    _by_value(kg, sel, '')      # 값 색인을 만들어 둠
    for name in lost:
        flat, stem = _flat(name), _flat(VAGUE.sub('', str(name)))
        hit = {v: ids for v, ids in kg._value_index.items() if v == flat or stem != flat and len(stem) >= 2 and len(v) <= 8 and v.startswith(stem)}   # 앞부분으로 찾는 것은 이름 길이의 값만('기초 어쩌고'가 '기초교양및균형교양이수의무면제'에 걸리지 않게)
        if len(hit) != 1: continue
        value, ids = next(iter(hit.items()))
        if set(ids) <= set(sel.get('nodes') or []): return False
        if value != flat or sel['route'] != 'LOOKUP': sel['nodes'] = list(ids)      # 뜻을 몰라 아무 항목이나 고른 것은 버림
        else: sel['nodes'] = list(dict.fromkeys(list(ids) + list(sel.get('nodes') or [])))
        if value != flat: was = sel.get('question_resolved'); sel['question_resolved'] = "%s (학생이 말한 '%s'은 원문의 '%s')" % (str(utterance).strip(), name, value); sel['풀이에서 되돌린 이름'] = {'앞': was, '뒤': None}
        sel['route'] = 'LOOKUP'; sel['빈 고르기 채움'] = {'과목': [], '항목': list(ids), '까닭': '찾지 못한 이름이 항목의 값에 있음'}
        return True
    return False


def rescue(kg, sel, utterance):
    """[12-25 F148] 과목 목록만 청하고(list_courses) 항목은 고르지 않은 턴도 — 목록 칸만으로는 근거가 하나도 붙지 않는다('학과권장교과목 뭐들어야해?'에 '자료에 없다'고 답함)."""
    if sel.get('route') not in ('NO_EVIDENCE', 'CLARIFY') or any(sel.get(k) for k in ('nodes', 'courses', 'cypher')): return False
    top = _by_name(kg, utterance) or _by_value(kg, sel, utterance)
    if not top and sel['route'] == 'NO_EVIDENCE' and len(str(utterance or '').strip()) >= 8 and not re.search(r'\s', str(utterance).strip()): top = _by_name(kg, str(sel.get('question_resolved') or ''))   # [12-26 F410] 띄어쓰기가 하나도 없는 질문('교양45학점들으면넘은건졸업잔여로옮겨주나요')은 글에서 낱말의 시작을 볼 수 없어 고르기의 풀이로
    if not top: return False
    sel['nodes'] = top; sel['빈 고르기 채움'] = {'과목': [], '항목': top, '까닭': '질문 글에 항목·칸 이름이 있음'}
    return True


_BY_TERM = re.compile(r'(\d학년 (?:\d|계절)학기)$')


def _term_indexes(kg, terms=None):
    """과목을 학년·학기마다 모은 색인 항목(행 이름이 'N학년 M학기')."""
    out = []
    for n in kg.nodes.values():
        if n['kind'] != '설명' or not kg.sources(n['id'], '색인'): continue
        labels = {r.get('label') for r in n.get('member_rows') or []}
        if (terms <= labels) if terms else any(_BY_TERM.search(str(x)) for x in labels): out.append(n['id'])
    return out


def blocked(kg, sel):
    """[12-25 F156] 과목을 편성 학년·학기로 찾는 조회를 '대화에 없는 학년'이라 막은 턴('신입생인데 첫 학기에 뭐 들으면 돼?'): 조회 실패만 알리지 않고 학년·학기별 편성 과목 색인을 근거로 준다.
    지어낸 학년으로 거르지 않으면서(모든 학기를 줌) 어느 학기인지는 질문의 말로 작성 모델이 읽는다."""
    if sel.get('route') != 'LOOKUP' or not sel.get('cypher_blocked') or not re.search(r'\.편성학[년기]', str(sel.get('cypher') or '')): return False
    found = _term_indexes(kg)
    if not found: return False
    sel['nodes'] = list(dict.fromkeys(list(sel.get('nodes') or []) + found)); sel['빈 목록 채움'] = found
    sel['막은 조회'] = sel.pop('cypher_blocked'); sel['cypher'] = None
    return True


def listed(kg, sel):
    """[12-25 F148] 과목 목록 전체를 청했는데 고른 항목에 과목이 하나도 딸리지 않은 턴: 고른 표가 학년·학기로 짜여 있으면 같은 학년·학기로 과목을 모은 색인을 함께 붙인다
    ('1학년부터 4학년까지 뭐 들어야 되는지 학기별로'에 학점 배분표만 가서 '과목 목록이 없다'고 답함). 표의 칸 이름과 색인의 행 이름이 같은 학년·학기를 쓰는지로만 정한다."""
    if sel.get('route') != 'LOOKUP' or sel.get('course_list_scope') != '전체' or sel.get('courses') or sel.get('cypher') or not sel.get('nodes'): return False
    nodes = [kg.nodes[i] for i in sel['nodes'] if i in kg.nodes]
    if any(n['kind'] in ('영역', '과목 묶음') or any(isinstance(v, list) and v for r in n.get('member_rows') or [] for v in r['values'].values()) for n in nodes): return False
    terms = {m.group(1) for n in nodes for r in n.get('member_rows') or [] for k in r['values'] for m in [_BY_TERM.search(k)] if m}
    if not terms: return False
    found = [i for i in _term_indexes(kg, terms) if i not in sel['nodes']]
    if not found: return False
    sel['nodes'] = list(sel['nodes']) + found; sel['빈 목록 채움'] = found
    return True


_TIMING = ('이수 시기 의무', '요건으로 정함')   # 그래프의 관계 이름 — 그 학기에 꼭 들어야 하는지


def as_query(kg, sel, user):
    """[12-25 F156] 프로그램이 찾아 더한 학기별 편성 과목(blocked·listed)은 '그래프 조회' 결과 칸으로 준다. 근거 항목으로 주면 표마다 되풀이되는 '이수 시기 의무 — 원문이 정하지 않음'을 결론으로 삼아
    있는 목록을 '정해져 있지 않다'고 답했다(같은 유형 네 질문에 여덟 가지 꼴을 보내 비교 — check/try_notes_out.jsonl). 이 턴에서는 그 줄도 뺀다(결과의 이름이 '편성 전공 과목'이라 들어야 할 의무로 적지 않음)."""
    found = [i for i in sel.get('빈 목록 채움') or [] if i in kg.nodes]
    if not found or user.get('그래프 조회') or not isinstance(user.get('근거'), list): return user
    names, rest = {kg.nodes[i]['name'] for i in found}, []
    for i in user['근거']:
        if i.get('항목') in names: continue
        open_ = i.get('원문이 정하지 않은 것'); i = dict(i)
        if isinstance(open_, list):
            open_ = [t for t in open_ if not str(t).startswith(_TIMING)]; i['원문이 정하지 않은 것'] = open_
            if not open_: i.pop('원문이 정하지 않은 것')
        rest.append(i)
    if len(rest) == len(user['근거']): return user   # 입력 한도로 이미 빠진 턴
    rows = [{'학년·학기': r['label'], '과목': [re.sub(r', 표기 [^)]*', '', str(m)) for v in r['values'].values() if isinstance(v, list) for m in v]} for i in found for r in kg.nodes[i].get('member_rows') or []]
    return dict(user, 근거=rest, **{'그래프 조회': {'조회한 것': ', '.join('%s(편성표)' % kg.nodes[i]['name'].split(' (')[0] for i in found), '결과 수': len(rows), '결과': rows}})
