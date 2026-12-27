"""[12-24 재검토 성적표입력-3·5·6] 이수 내역을 계산에 넣기 전에 한 번 다듬는다(모델 없음).

화면에서 고치거나 더한 행은 칸이 비거나 꼴이 다를 수 있다. 셈하는 함수마다 막지 않고, 들어오는 곳(service.query · 화면 판정)에서 한 번 다듬어
판정·값표·'내 기록'·가정 계산이 모두 같은 목록을 쓴다.
  - 과목명·학수번호·학점·성적이 모두 빈 행: 뺀다('과목 추가'를 누르기만 한 것).
  - 학점을 읽지 못한 과목: 셈에서 빼고 '읽지 못한 과목'으로 남겨 판정 결과에 알린다(0학점으로 보지 않음).
  - 학수번호: 대문자·빈칸·분반(-01)을 다듬는다. 없거나 꼴이 아니면 과목명이 교육과정에서 한 과목으로 정해질 때 그 번호로 잇고,
    아니면 행마다 다른 이름을 붙인다(같은 빈칸끼리 서로 지우지 않게).
  - 성적: 대문자, 영문 O로 적은 0, 뒤에 붙은 괄호.
제대로 읽힌 과목은 값이 그대로다(두 번 다듬어도 같음)."""
import re
import unicodedata

UNREAD = '읽지 못한 과목'
BY_NAME = '학수번호 없이 이름으로 이은 과목'
NO_CODE = '(학수번호 없음 %d)'
_CODE = re.compile(r'^([A-Z]{2,4}\d{3,5})(?:-\d{1,3})?$')
_BY_NAME = {}


def code(text):
    m = _CODE.match(re.sub(r'\s+', '', unicodedata.normalize('NFKC', str(text or ''))).upper())
    return m.group(1) if m else None


def grade(text):
    t = re.sub(r'\([^()]*\)$', '', re.sub(r'\s+', '', unicodedata.normalize('NFKC', str(text or ''))).upper())
    if re.fullmatch(r'[-‐-―−]+', t): return ''   # 줄표만 적힌 칸은 빈 칸
    return t[0] + '0' if re.match(r'^[A-D]O$', t) else t


def credits(v):
    if v is None or isinstance(v, bool): return None
    try: x = float(str(v).strip())
    except ValueError: return None
    return (int(x) if x == int(x) else x) if 0 <= x < 100 else None   # NaN·음수·무한대·세 자리 학점(잘못 적은 칸)은 읽지 못한 것


def _names(kg):
    from . import grad_judge as G
    key = getattr(kg, 'sha256', None) or id(kg)
    if key not in _BY_NAME:
        by = {}
        for c in kg.courses.values():
            if c['attrs'].get('code'): by.setdefault(G._n(c['name']), set()).add(c['attrs']['code'])
        _BY_NAME[key] = by
    return _BY_NAME[key]


def courses(kg, rows):
    """과목 행들 → (다듬은 과목, 읽지 못한 과목 [{과목명, 까닭}])."""
    from . import grad_judge as G
    by = _names(G.BASE_KG or kg); out, bad = [], []
    blank = max([int(m.group(1)) for r in rows or [] if isinstance(r, dict) for m in [re.match(r'^\(학수번호 없음 (\d+)\)$', str(r.get('학수번호') or ''))] if m] or [0])   # 이미 붙인 번호 다음부터
    for r in rows or []:
        if not isinstance(r, dict): continue
        name, raw = str(r.get('과목명') or '').strip(), str(r.get('학수번호') or '').strip()
        n, g = credits(r.get('학점')), grade(r.get('성적'))
        if not name and not raw and n is None and not g: continue
        if n is None:
            bad.append({'과목명': name or raw or '(과목명 없음)', '까닭': '학점 칸이 비어 있거나 숫자가 아님'}); continue
        k = code(raw)
        if k is None and not raw.startswith('(학수번호 없음'):
            hit = by.get(G._n(name)) if name else None
            if hit and len(hit) == 1: k = next(iter(hit)); r = dict(r, **{BY_NAME: True})
            elif not raw: blank += 1; k = NO_CODE % blank
        if k and by.get(G._n(name)) and any(o['학수번호'] == k and G._n(o['과목명']) != G._n(name) and by.get(G._n(o['과목명'])) for o in out):   # 원문에서 번호가 겹친 두 과목(GEA8617)이 함께 있으면 뒤의 것은 번호 없는 과목처럼 따로 센다(서로 지우지 않게)
            blank += 1; k = NO_CODE % blank
        out.append(dict(r, 과목명=name or '(과목명 없음)', 학수번호=k or raw, 학점=n, 성적=g))
    return out, bad


def transcript(kg, t):
    """성적표 사본(다듬은 과목 + 읽지 못한 과목). 입학연도가 숫자 글이면 숫자로."""
    rows, bad = courses(kg, t.get('courses')); year = t.get('admission_year'); out = dict(t, courses=rows)
    if isinstance(year, str): out['admission_year'] = int(year) if re.fullmatch(r'(?:19|20)\d\d', year.strip()) else None
    if bad or t.get(UNREAD): out[UNREAD] = [x for x in t.get(UNREAD) or [] if isinstance(x, dict)] + bad
    return out


def state(kg, s):
    """대화 상태(GRAD_STATE_V1)의 성적표만 다듬은 사본. 이수 내역이 없으면 받은 그대로."""
    if not isinstance(s, dict) or not isinstance(s.get('transcript'), dict): return s
    return dict(s, transcript=transcript(kg, s['transcript']))
