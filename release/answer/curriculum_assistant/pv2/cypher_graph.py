"""자유 쿼리(2026-11-19): 지식그래프 graph_v2를 Neo4j(로컬, 127.0.0.1)에 옮기고, 27B가 쓴 읽기 전용 Cypher를 실행한다.

- 값은 그래프의 원문 값만 옮긴다(새 사실 없음). 편성 표기 해석은 v319 색인과 같은 표(YEARS·TERMS, 같은지는 tests/offline_fq.py가 확인).
- 노드 레이블은 종류마다 하나(+ 공통 :항목), 관계 유형은 그래프의 관계 이름마다 하나(이름의 공백·괄호는 '_'로).
- 실행은 읽기만: 읽기 트랜잭션(READ 접근)에서, MATCH·OPTIONAL MATCH·WITH·UNWIND로 시작하는 쿼리 한 개, 쓰기·불러오기·프로시저 명령 거부, 5초 제한. 결과는 최대 ROW_LIMIT행.
- schema_text(): 고르기 지시문 뒤에 붙일 스키마 설명(노드 표·속성·관계와 양 끝, 값의 뜻).
"""
from pathlib import Path
import json, re, sys, hashlib
HERE = Path(__file__).resolve().parent
for _p in [HERE] + list(HERE.parents):   # neo4j 드라이버: 워크스페이스의 .harness/tools/pylib
    if (_p / '.harness/tools/pylib').is_dir(): sys.path.insert(0, str(_p / '.harness/tools/pylib')); break
from neo4j import GraphDatabase
import neo4j
from . import expand as _ex

ROW_LIMIT = 60
MAX_ROWS = 500   # 한 쿼리에서 읽는 최대 행 수(넘으면 '끊김'으로 알림)
# 편성 표기 해석: v319 색인(graph_redesign_20261117/graph_ext_v319.py YEARS·TERMS)과 같은 표. 같은지는 tests/offline_fq.py가 확인.
YEARS = {'1': [1], '2': [2], '3': [3], '4': [4], '2.3.4': [2, 3, 4], '전': [1, 2, 3, 4]}
TERMS = {'1': [1], '2': [2], '1,2': [1, 2], '하계동계': ['계절']}
# 교양 과목의 학기 표기(색인은 전공만 다룸): '하계'는 계절학기, '이룸'은 원문 표기 그대로(뜻은 원문에 없음)
TERM_LABEL = {1: '1학기', 2: '2학기', '계절': '계절학기'}
EXTRA_TERMS = {'하계': ['계절'], '이룸': ['이룸']}

TABLE = {'과목': '과목', '규정': '규정', '영역': '영역', '요건': '요건', '경과조치 항목': '경과조치항목', '설명': '설명', '학생 유형': '학생유형',
         '과목 묶음': '과목묶음', '전공유형': '전공유형', '표시 기호': '표시기호', '조건': '조건', '요건 묶음': '요건묶음'}
_id = lambda s: re.sub(r'[^0-9A-Za-z가-힣]+', '_', s).strip('_')
ident = lambda s: _id(s) + ('_관계' if _id(s) in TABLE.values() else '')   # 관계 이름이 노드 표 이름과 같으면(요건·조건) 뒤에 '_관계'
COMMON = [('id', 'STRING'), ('이름', 'STRING'), ('내용', 'STRING'), ('출처', 'STRING')]
CURRICULUM_YEARS = [('적용교육과정시작연도', 'INT64'), ('적용교육과정끝연도', 'INT64')]
PROPS = {
    '과목': [('학수번호', 'STRING'), ('구분', 'STRING'), ('이수구분', 'STRING'), ('영역', 'STRING'), ('학점', 'INT64'), ('이론시수', 'INT64'),
             ('실기시수', 'INT64'), ('실습기간_주', 'INT64'), ('시수', 'INT64'), ('편성학년', 'INT64[]'), ('편성학기', 'STRING[]'), ('편성표기', 'STRING'),
             ('주전공능력', 'STRING[]'), ('부전공능력', 'STRING[]'), ('주핵심역량', 'STRING[]'), ('로드맵', 'STRING[]'), ('표시', 'STRING[]'),
             ('관련학과', 'STRING'), ('영문명', 'STRING')],
    '요건': [('값', 'DOUBLE'), ('단위', 'STRING'), ('기준', 'STRING')],
    '경과조치항목': CURRICULUM_YEARS + [('효과', 'STRING')],
    '규정': CURRICULUM_YEARS,
    '학생유형': [('입학연도', 'INT64'), ('입학연도_미만', 'INT64')],
    '과목묶음': [('골라야하는수', 'STRING')],
}
# 값의 뜻(표기 풀이·단위)만 손으로 적는다. 값 목록은 schema_text가 그래프의 실제 값에서 뽑는다(손으로 적은 값이 실제 값과 달라 결과 0이 되던 문제).
SCHEMA_NOTES = {
    '과목': "영역=교양 영역(전공은 없음); 편성학년: 원문 '2.3.4'→[2,3,4], '전'→[1,2,3,4], 교양은 [](원문에 학년 표기 없음); "
            "편성학기: 원문 '1,2'→['1학기','2학기'], '하계동계'·'하계'→['계절학기'], '이룸'은 원문 표기 그대로; 편성표기=원문 '학년/학기' 그대로; "
            "시수=이론시수+실기시수(실기가 주 단위 기간인 과목은 실기시수·시수 없음, 실습기간_주에 값); 주·부전공능력은 전공 과목만; 로드맵=15쪽 로드맵 배치",
    '요건': '값·단위·기준(이상/이하 등)',
    '경과조치항목': '19쪽 표의 교육과정 적용연도 범위(양끝 포함). 구간 조회는 항목 시작 <= 질문 끝 AND 항목 끝 >= 질문 시작',
    '규정': '19쪽 경과조치 묶음의 교육과정 적용연도 범위만 시작·끝 값 있음',
    '학생유형': '입학연도는 학생 유형의 조건이며 경과조치 표의 교육과정 적용연도와 별개',
}
VALUE_CHARS_MAX = 1000   # 글자·글자 목록 칸의 서로 다른 값을 이어 쓴 길이가 이 이하면 값을 모두 스키마에 적는다(pv24: 400 → 1000 — 관련학과 값 83개·885자가 안 보여 '컴퓨터공학'으로 찾아 0행, 실제 값은 '컴퓨터공'. 영문명 1만 자는 여전히 안 적음)
# 1차 실험(결과_1차.md): 27B가 목록 칸을 = 'x'로, 정수 목록을 '3학년'으로 비교해 0행이 된 쿼리가 많았음 → 칸 형식을 데이터에서 정해 보이고, 쓰는 법 한 줄
USAGE = ("쓰는 법: 형식이 '목록'인 칸은 3 IN c.편성학년, '1학기' IN c.편성학기, size(c.표시) = 0 꼴로 쓴다(= 'x'·CONTAINS 쓰지 않음). 정수 칸·정수 목록은 따옴표 없이 쓴다. "
         "값이 없는 칸은 IS NULL. 값 목록이 적히지 않은 글자 칸(영문명 등)은 CONTAINS로 찾는다. "
         "과목·항목을 찾는 쿼리는 칸을 고르지 말고 노드 자체를 RETURN한다(RETURN c) — 프로그램이 그 과목·항목의 값을 모두 근거로 펼친다. 세거나 합친 값은 그 값을 RETURN한다. "
         "가장 큰·작은 값은 같은 값이 여럿일 수 있으므로 max()·min()으로 구한 값과 같은 것을 모두 RETURN한다.")
TYPE_NAME = {int: '정수', float: '수', str: '글자', bool: '참거짓'}
FORBID = re.compile(r'\b(CREATE|MERGE|INSERT|SET|DELETE|DETACH|REMOVE|DROP|ALTER|LOAD|FOREACH|CALL|USE|GRANT|REVOKE|DENY|TERMINATE|START|STOP|BEGIN|COMMIT|ROLLBACK)\b', re.I)


def _hours(v):
    return v['amount'] if isinstance(v, dict) and v.get('unit') == 'HOUR' else None


def _fact(n, label):
    for f in n['facts']:
        if f['label'] == label: return f['value']
    return None


def _short(v):
    if isinstance(v, (dict, list)): return json.dumps(v, ensure_ascii=False)
    return str(v)


CONTENT_KEYS = ('원문이 정한 것', '값', '값 행', '행', '원문', '원문이 정하지 않은 것')   # v337(pv34): 정한 것·정하지 않은 것·확인 기록 문장 대신 온톨로지 주장
CONTENT_MAX = 6000


def _content(kg, n):
    """내용 = 작성 모델이 받는 그 항목의 근거(값·표의 행·원문·확인 기록)를 글자로. 표와 담당자 답변도 CONTAINS로 찾을 수 있다(pv24까지는 facts만 들어가 31개 항목의 내용이 비어 있었음)."""
    it = _ex.item(kg, n['id'], True)
    return json.dumps({k: it[k] for k in CONTENT_KEYS if k in it}, ensure_ascii=False)[:CONTENT_MAX]


def _src(n):
    return '; '.join(_ex.sources(n))[:300]   # 작성 근거의 출처 표기와 같은 글(PDF n쪽, 학사담당자 답변 a~b줄)


def course_props(kg, n):
    # [cons_20261124h, 고칠 것 P42] 과목표 값은 칸 이름이 아니라 원천 속성 ID로 읽는다(그래프 c4부터 칸 이름이 그 표의 원문 칸 머리라 표마다 다름).
    # Neo4j 속성 이름(이론시수·실기시수·주핵심역량 등)은 고르기 스키마라 바꾸지 않는다 — 바꾸면 고르기 입력이 달라짐(따로 잴 일).
    a = n['attrs']
    years = YEARS.get(a.get('year')) or a.get('years') or []
    terms = TERMS.get(a.get('term')) or EXTRA_TERMS.get(a.get('term')) or a.get('terms') or []
    th, pr = _hours(kg.column_value(n['id'], 'THEORY_LOAD')), kg.column_value(n['id'], 'PRACTICAL_LOAD')
    ph = _hours(pr); weeks = pr['amount'] if isinstance(pr, dict) and pr.get('unit') == 'WEEK' else None
    marks = list(a.get('marks') or [])
    if any(e['type'] == '표시' and kg.nodes[e['src_node']]['id'] == 'MK.STAR' for e in kg.inn[n['id']]): marks.append('*')
    road = ['%s학년 %s' % (r['로드맵 배치 학년'], r['로드맵 배치 학기']) for r in a.get('roadmap') or []]
    lst = lambda v: [str(x) for x in v] if isinstance(v, list) else ([str(v)] if v else [])
    return {'학수번호': a['code'], '구분': a['part'], '이수구분': a['classification'],
            # 영역 값은 그 과목이 '속함'으로 이어진 영역 항목의 이름(메뉴에 보이는 이름과 같은 글자 — 과목표 표기 '자연·과학·기술의이해'와 1쪽 표기가 달라 0행이 되던 것)
            '영역': next((kg.nodes[e['dst_node']]['name'] for e in kg.out[n['id']] if e['type'] == '속함'), a.get('area')) if a.get('area') else None, '학점': a['credits'],
            '이론시수': th, '실기시수': ph, '실습기간_주': weeks, '시수': th + ph if th is not None and ph is not None else None,
            '편성학년': years, '편성학기': [TERM_LABEL.get(t, t) for t in terms], '편성표기': '%s/%s' % (a.get('year') or '-', a.get('term') or '-'),
            '주전공능력': lst(kg.column_value(n['id'], 'MAJOR_COMPETENCY_MAIN')), '부전공능력': lst(kg.column_value(n['id'], 'MAJOR_COMPETENCY_SECONDARY')),
            '주핵심역량': lst(kg.column_value(n['id'], 'CORE_COMPETENCY')),
            '로드맵': road, '표시': sorted(set(marks)), '관련학과': a.get('related_department'), '영문명': a.get('english'),
            **table_props(kg)['values'].get(n['id'], {})}   # [cons_20261216h15p] 과목 행 표(로드맵·권장표 등)의 칸 값


def other_props(n, t):
    a = n.get('attrs') or {}
    if t == '요건': return {'값': float(a['value']) if isinstance(a.get('value'), (int, float)) else None, '단위': a.get('unit'), '기준': a.get('op')}
    if t in ('경과조치항목', '규정'):
        p = {'적용교육과정시작연도': a.get('year_from'), '적용교육과정끝연도': a.get('year_to')}
        if t == '경과조치항목': p['효과'] = a.get('effect')
        return p
    if t == '학생유형': return {'입학연도': a.get('admission_year'), '입학연도_미만': a.get('admission_before')}
    if t == '과목묶음': return {'골라야하는수': None if a.get('choose') is None else str(a.get('choose'))}
    return {}


URI = 'bolt://127.0.0.1:7687'   # 이 PC 안에서만(127.0.0.1) 듣는 개발용 Neo4j(C:/Users/admin/.cache/lab-neo4j/neo4j-community-5.26.33 — 한글 경로에서는 설정 파일을 못 읽어 영문 경로에 둠, 인증 끔)


def connect():
    import logging; logging.getLogger('neo4j.notifications').setLevel(logging.ERROR)   # 경고는 결과의 '경고'로만 남김
    d = GraphDatabase.driver(URI, auth=None); d.verify_connectivity(); return d


def relations(kg):
    pairs = {}
    for s, es in kg.out.items():
        for e in es:
            pairs.setdefault(e['type'], set()).add((TABLE[kg.nodes[s]['kind']], TABLE[kg.nodes[e['dst_node']]['kind']]))
    return [(ident(rt), rt, sorted(ps)) for rt, ps in sorted(pairs.items())]


def node_rows(kg):
    """종류(레이블)별 노드 속성 행. 값이 없는 속성은 넣지 않는다(Neo4j는 null을 저장하지 않음).
    목록 칸 중 그 레이블의 모든 노드에서 값이 1개 이하인 칸은 단일 값으로 바꾼다(데이터로 정함 — 예: 과목의 주전공능력·주핵심역량)."""
    by = {}
    for n in kg.nodes.values():
        t = TABLE[n['kind']]
        p = {'id': n['id'], '이름': n['name'], '내용': _content(kg, n), '출처': _src(n)}
        p.update(course_props(kg, n) if t == '과목' else other_props(n, t))
        by.setdefault(t, []).append(p)
    for t, rows in by.items():
        keys = {k for r in rows for k, v in r.items() if isinstance(v, list)}
        for k in keys:
            if all(not isinstance(r.get(k), list) or len(r[k]) <= 1 for r in rows):
                for r in rows:
                    if isinstance(r.get(k), list): r[k] = r[k][0] if r[k] else None
        by[t] = [{k: v for k, v in r.items() if v is not None} for r in rows]
    return by


def col_type(rows, c):
    """그 칸의 실제 값 형식(정수·글자·정수 목록·글자 목록 …)."""
    kinds = set()
    for r in rows:
        v = r.get(c)
        if v is None: continue
        if isinstance(v, list): kinds.add(('목록', type(v[0]) if v else None))
        else: kinds.add(('값', type(v)))
    lst = [x for x in kinds if x[0] == '목록']
    if lst:
        inner = {x[1] for x in lst if x[1]}
        return (TYPE_NAME.get(inner.pop(), '') if len(inner) == 1 else '') + ' 목록'
    vt = {x[1] for x in kinds}
    return TYPE_NAME.get(vt.pop(), '') if len(vt) == 1 else ''


def build(kg, driver):
    """로컬 개발용 Neo4j의 데이터를 모두 지우고 kg(graph_store.KG)를 올린다. 노드: 종류 레이블 + 공통 레이블 '항목'. 반환: 관계 목록."""
    with driver.session() as s:
        s.run('MATCH (n) DETACH DELETE n').consume()
        s.run('CREATE CONSTRAINT 항목_id IF NOT EXISTS FOR (n:항목) REQUIRE n.id IS UNIQUE').consume()
        by = node_rows(kg)
        for t, rows in by.items():
            s.run('UNWIND $rows AS r CREATE (x:항목:%s) SET x = r' % t, rows=rows).consume()
        rel = {}
        for src, es in kg.out.items():
            for e in es: rel.setdefault(ident(e['type']), []).append({'s': src, 'd': e['dst_node']})
        for name, rows in rel.items():
            s.run('UNWIND $rows AS r MATCH (x:항목 {id: r.s}), (y:항목 {id: r.d}) CREATE (x)-[:%s]->(y)' % name, rows=rows).consume()
        cnt = {'n': s.run('MATCH (n:항목) RETURN count(n) AS n').single()['n'],      # [확장 12-23 P298] 따로 센다(관계 0개인 그래프에서도 확인이 되게)
               'r': s.run('MATCH ()-[r]->() RETURN count(r) AS r').single()['r']}
    assert cnt['n'] == len(kg.nodes) and cnt['r'] == sum(len(v) for v in kg.out.values()), 'NEO4J_LOAD_COUNT_MISMATCH'
    return relations(kg)


def ensure_loaded(kg, driver, graph_sha):
    """Neo4j에 올라 있는 그래프가 이 그래프 파일(해시)과 다르면 다시 올린다. 적재 정보는 :항목이 아닌 노드 하나(:적재정보)에 둔다."""
    with driver.session() as s:
        rec = s.run('MATCH (m:적재정보) RETURN m.graph_sha AS sha').single()
    if rec and rec['sha'] == graph_sha: return False
    build(kg, driver)
    with driver.session() as s:
        s.run('CREATE (:적재정보 {graph_sha: $sha})', sha=graph_sha).consume()
    return True


def schema_text(kg, rels):
    lines = ['# 그래프 스키마 (cypher 칸에 쓰는 Neo4j Cypher용. (레이블) 속성 — 값의 뜻·실제 값 / [:관계] 시작→끝)']
    by = node_rows(kg)
    for kind, t in TABLE.items():
        rows = by.get(t, [])
        cols = [c for c, _ in COMMON + props_of(kg, t)]
        typed = ['%s:%s' % (c, col_type(rows, c)) if c not in ('id', '이름', '내용', '출처') and col_type(rows, c) else c for c in cols]
        vals = []
        for c in cols:
            if c in ('id', '이름', '내용', '출처'): continue
            seen = {}
            for r in rows:
                v = r.get(c)
                for x in (v if isinstance(v, list) else [v]):
                    if isinstance(x, str): seen[x] = 1
            text = ', '.join("'%s'" % x for x in seen)
            if seen and len(text) <= VALUE_CHARS_MAX: vals.append('%s ∈ {%s}' % (c, text))
        note = SCHEMA_NOTES.get(t, '')
        if t == '과목' and table_props(kg)['cols']:   # [cons_20261216h15p] 표 행 칸이 어느 표(메뉴 ID)의 어느 원문 칸인지
            note += '; 과목을 행으로 가진 표의 칸(그 표에 행이 있는 과목만 값, 없으면 IS NULL): ' + ', '.join(
                "%s=%s의 '%s'" % (pr, nid, lab) for pr, (nid, lab) in table_props(kg)['cols'].items())
        lines.append('(%s) %s' % (t, ', '.join(typed)) + (' — ' + note if note else '') + ('; 값: ' + '; '.join(vals) if vals else ''))
    lines.append('모든 노드에 레이블 :항목도 있음. id=메뉴의 ID, 내용=그 항목의 값·표·원문 글자(CONTAINS로 찾기). ' + USAGE)
    for name, rt, ps in rels:
        lines.append('[:%s] %s' % (name, ', '.join('%s→%s' % p for p in ps)))
    return '\n'.join(lines)


def _plain(v):
    if isinstance(v, neo4j.graph.Node):
        d = dict(v); d.pop('내용', None); return d
    if isinstance(v, neo4j.graph.Relationship): return v.type
    if isinstance(v, neo4j.graph.Path): return [_plain(x) for x in v.nodes]
    if isinstance(v, list): return [_plain(x) for x in v]
    if isinstance(v, dict): return {k: _plain(x) for k, x in v.items()}
    return v


# ── 쿼리 실행 (pv25: 독립 코드 검토 2026-11-19 반영 — 글자 리터럴을 가리고 구조를 읽음, 노드 열은 RETURN이 가리키는 변수만, 별칭 정렬·null 정렬 값 처리)
_STR = re.compile(r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"")
_ID = r'[A-Za-z_가-힣][0-9A-Za-z_가-힣]*'
_AGG = re.compile(r'\b(count|sum|avg|min|max|collect|stdev|stdevp|percentilecont|percentiledisc)\s*\(', re.I)
_TAIL = re.compile(r'^(?P<head>.*)\bORDER\s+BY\s+(?P<key>[^,]+?)(?P<dir>\s+(?:ASC|DESC|ASCENDING|DESCENDING))?\s+LIMIT\s+(?P<n>\d+)(?P<rest>\s+RETURN\b.*)?$', re.I | re.S)
# [12-25 F298] 정렬 식이 둘 이상인 'ORDER BY 과목 수 DESC, 학점 DESC, 이름 LIMIT 1' — '가장 많은 것'은 첫 식이 정하고, 뒤의 식은 모델이 하나만 남기려고 붙인 것이라 첫 값이 같은 행을 버린다
_TAIL_MANY = re.compile(r'^(?P<head>.*\bORDER\s+BY\s+)(?P<key>[^,]+?)(?P<dir>\s+(?:ASC|DESC|ASCENDING|DESCENDING))?\s*,(?P<more>(?:(?!\b(?:ORDER|RETURN|WITH|MATCH|LIMIT|SKIP)\b).)*?)\s+LIMIT\s+1(?P<rest>\s+RETURN\b.*)?$', re.I | re.S)
# [12-26 F525] 'WITH 능력, count(c) AS 수 ORDER BY 수 DESC, 능력 RETURN 능력, 수 LIMIT 1' — 정렬이 RETURN 앞에 적힌 같은 조회. 다시 고르거나 합치는 말(WHERE·DISTINCT·집계)이 끼면 뜻이 달라지므로 그대로
_TAIL_EARLY = re.compile(r'\b(?P<sort>ORDER\s+BY\s(?:(?!\b(?:ORDER|RETURN|WITH|MATCH|WHERE|UNWIND|CALL|LIMIT|SKIP)\b).)+?)(?P<back>\bRETURN\b(?:(?!\b(?:ORDER|RETURN|WITH|MATCH|LIMIT|SKIP|UNION|DISTINCT)\b).)+?)(?P<cut>\sLIMIT\s+\d+)\s*$', re.I | re.S)
MANY_TIES = 20   # 이보다 많이 같으면 가장 큰 것을 물은 조회가 아니라 차례를 세운 것으로 보고 모델이 쓴 그대로 둔다
TIE_COL = '__정렬값'
NODE_COL = '__노드'


def _mask(q):
    """글자 리터럴 안을 빈칸으로 바꾼 쿼리(길이·위치 그대로). 키워드·괄호·; 검사는 이것으로 한다 — 리터럴 안의 RETURN·괄호·set 같은 글자를 쿼리 구조로 읽지 않게."""
    return _STR.sub(lambda m: m.group(0)[0] + ' ' * (len(m.group(0)) - 2) + m.group(0)[-1], q)


def _when_pair(q, mq, many):
    """[12-25 F316] 'ORDER BY c.편성학년, c.편성학기 LIMIT 1' — 학년과 학기는 둘을 합쳐야 한 때다. 둘을 묶은 값으로 같은 때를 견준다(학년만 견주면 3학년 1학기 과목을 물은 답에 2학기 과목이 섞인다)."""
    first, second = q[many.start('key'):many.end('key')].strip(), re.split(r',', q[many.start('more'):many.end('more')])[0]
    way2 = re.search(r'\s+(?:ASC|DESC|ASCENDING|DESCENDING)\s*$', second, re.I); key2 = (second[:way2.start()] if way2 else second).strip()
    if not re.search(r'학년$', first) or not re.search(r'학기$', key2) or many.group('rest'): return None
    head, mhead = q[:many.end('head')], mq[:many.end('head')]; at = re.search(r'\bORDER\s+BY\s+$', mhead, re.I); r = re.search(r'\bRETURN\b(?!.*\bRETURN\b)', mhead, re.I | re.S)
    if not at or not r or re.search(r'\b(SKIP|UNION|DISTINCT)\b', mhead[r.end():], re.I) or _AGG.search(mhead[r.end():]): return None
    cols = head[r.end():at.start()]
    def source(k):   # 열 별칭이면 그 열의 식
        m = re.search(r'([\w.가-힣]+)\s+AS\s+%s(?![\w가-힣])' % re.escape(k), cols, re.I)
        return m[1] if m else k if '.' in k else None
    a, z = source(first), source(key2)
    if not a or not z: return None
    return '%s, [%s, %s] AS %s ORDER BY %s%s, %s%s' % (head[:at.start()].rstrip(), a, z, TIE_COL, a, many.group('dir') or '', z, way2.group() if way2 else ''), 1, TIE_COL, MANY_TIES


def _sort_last(q):
    """[12-26 F525] '… ORDER BY 식 RETURN 열 LIMIT n'이면 정렬을 RETURN 뒤로 옮긴 같은 뜻의 조회. RETURN이 새로 붙인 이름이 정렬 식의 이름과 겹치면(다른 값으로 정렬됨) 받은 그대로."""
    m = _TAIL_EARLY.search(_mask(q))
    if not m or _AGG.search(m['back']): return q
    named = {b for a, b in re.findall(r'([^\s,]+)\s+AS\s+(%s)' % _ID, m['back'], re.I) if a != b}
    if named & set(re.findall(_ID, m['sort'])): return q
    part = lambda k: q[m.start(k):m.end(k)].strip()
    return '%s%s %s %s' % (q[:m.start('sort')], part('back'), part('sort'), part('cut'))


def tie_query(q):
    """'… ORDER BY 식 [DESC] LIMIT n [RETURN …]'(정렬 식 하나)이면 (LIMIT을 뺀 쿼리, n, 정렬 값 열 이름)을 돌려준다. 아니면 None.
    정렬 값을 결과에서 읽을 수 있게 정렬 식을 한 열 더한다. 정렬 식이 RETURN의 별칭이거나 집계 뒤 정렬이면 그 열 값을 그대로 읽는다."""
    q = _sort_last(q); mq = _mask(q); m = _TAIL.match(mq); many = None if m else _TAIL_MANY.match(mq)
    if (m or many) and re.search(r'\bRETURN\b', (m or many)['key'], re.I): return None   # 정렬을 옮기지 못한 꼴
    if many and many.group('key').count('(') == many.group('key').count(')'):
        pair = _when_pair(q, mq, many)
        if pair: return pair
        got = tie_query(q[:many.end('dir') if many.group('dir') else many.end('key')] + ' LIMIT 1' + (q[many.start('rest'):many.end('rest')] if many.group('rest') else ''))
        return got[:3] + (MANY_TIES,) if got else None
    if not m or re.search(r'\b(SKIP|UNION)\b', mq, re.I): return None
    head, mhead = q[:m.end('head')], mq[:m.end('head')]
    key = q[m.start('key'):m.end('key')].strip(); direction = m.group('dir') or ''; n = int(m.group('n'))
    rest = q[m.start('rest'):m.end('rest')] if m.group('rest') else None
    if rest:   # WITH x ORDER BY key LIMIT n RETURN …  → WITH x, key AS 정렬값 ORDER BY 정렬값 RETURN …, 정렬값
        w = re.search(r'\bWITH\b(?!.*\bWITH\b)', mhead, re.I | re.S)
        tail = m.group('rest')
        if w and key in set(re.findall(r'\bAS\s+(%s)' % _ID, mhead[w.end():], re.I)) and not _AGG.search(tail) and not re.search(r'\bDISTINCT\b', tail, re.I):   # [12-25 F298] 'WITH 능력, sum(학점) AS 합 ORDER BY 합 DESC LIMIT 1 RETURN …' — 정렬 값이 이미 이름 붙은 열이면 집계를 바꾸지 않고 읽을 수 있다
            return '%s ORDER BY %s%s%s, %s AS %s' % (head.rstrip(), key, direction, rest, key, TIE_COL), n, TIE_COL
        if not w or re.search(r'\bDISTINCT\b', mq[w.end():], re.I) or _AGG.search(mq[w.end():]): return None
        if key in set(re.findall(r'\bAS\s+(%s)' % _ID, mhead[w.end():], re.I)):
            return '%s ORDER BY %s%s%s, %s AS %s' % (head.rstrip(), key, direction, rest, key, TIE_COL), n, TIE_COL
        return '%s, %s AS %s ORDER BY %s%s%s, %s' % (head.rstrip(), key, TIE_COL, TIE_COL, direction, rest, TIE_COL), n, TIE_COL
    r = re.search(r'\bRETURN\b(?!.*\bRETURN\b)', mhead, re.I | re.S)
    if not r: return None
    cols = mhead[r.end():]
    if re.search(r'\bDISTINCT\b', cols, re.I): return None
    aliases = set(re.findall(r'\bAS\s+(%s)' % _ID, cols, re.I))
    if _AGG.search(cols) or key in aliases:   # 집계 뒤 정렬·별칭 정렬은 RETURN한 열로 정렬한다 → 그 열 값을 그대로 읽는다
        return '%s ORDER BY %s%s' % (head.rstrip(), key, direction), n, key
    return '%s, %s AS %s ORDER BY %s%s' % (head.rstrip(), key, TIE_COL, TIE_COL, direction), n, TIE_COL


def with_nodes(q):
    """세거나 합치지 않는 쿼리의 마지막 RETURN에, RETURN이 가리키는 노드 변수(c.학점의 c)를 열로 더한 쿼리(행 수는 그대로). 해당 없으면 None.
    27B가 과목명·학수번호를 RETURN하지 않아도 그 행이 어느 과목·항목인지 프로그램이 알 수 있게 한다. 거르는 데만 쓴 변수는 더하지 않는다."""
    mq = _mask(q)
    r = re.search(r'\bRETURN\b(?!.*\bRETURN\b)', mq, re.I | re.S)
    if not r or re.search(r'\bUNION\b', mq, re.I): return None
    tail = mq[r.end():]
    end = re.search(r'\b(ORDER\s+BY|SKIP|LIMIT)\b', tail, re.I)
    n_items = end.start() if end else len(tail)
    items_m = tail[:n_items]
    if _AGG.search(items_m) or re.search(r'\bDISTINCT\b', items_m, re.I) or items_m.strip() == '*': return None
    bound = list(dict.fromkeys(re.findall(r'\(\s*(%s)\s*(?=[:{)])' % _ID, mq[:r.start()])))
    used = [v for v in bound if re.search(r'(?<![0-9A-Za-z_가-힣.])%s(?![0-9A-Za-z_가-힣(])' % re.escape(v), items_m)]
    if not used: return None
    items, rest = q[r.end():r.end() + n_items], q[r.end() + n_items:]
    add = ', '.join('%s AS %s%d' % (v, NODE_COL, i) for i, v in enumerate(used))
    return '%s %s, %s %s' % (q[:r.end()], items.strip(), add, rest)


def _exec(driver, q, timeout):
    @neo4j.unit_of_work(timeout=timeout)
    def work(tx):
        r = tx.run(q); rows = [rec for _, rec in zip(range(MAX_ROWS + 1), r)]
        return r.keys(), rows, r.consume()
    with driver.session(default_access_mode=neo4j.READ_ACCESS) as s:
        return s.execute_read(work)


def _ids(v, out):
    """결과 값 안의 노드 id를 순서대로 모은다(노드·경로·목록)."""
    if isinstance(v, neo4j.graph.Node):
        if isinstance(v.get('id'), str): out.append(v['id'])
    elif isinstance(v, neo4j.graph.Path): [_ids(x, out) for x in v.nodes]
    elif isinstance(v, list): [_ids(x, out) for x in v]
    elif isinstance(v, dict): [_ids(x, out) for x in v.values()]


def check_query(query):
    """실행해도 되는 읽기 전용 쿼리인가. 반환 (쿼리, None) 또는 (쿼리, 거부 이유)."""
    q = (query or '').strip().rstrip(';').strip()
    mq = _mask(q)
    if chr(92) + 'u' in q.lower(): return q, '읽기 전용 MATCH 쿼리만 실행함(유니코드 이스케이프 거부)'
    if ';' in mq or FORBID.search(mq) or not re.match(r'^\s*(OPTIONAL\s+MATCH|MATCH|UNWIND|WITH)\b', mq, re.I):
        return q, '읽기 전용 MATCH 쿼리만 실행함'
    return q, None


def _run_one(driver, query, timeout=5.0):   # [cons_20261202h2] g22와 같은 이름(조회 고치기 감싸개가 부름)
    """읽기 전용 Cypher 한 개를 읽기 트랜잭션에서 실행. 반환 {'쿼리','결과 수','열','결과','노드','실행'(,'경고','동점 포함','제한','잘림')} 또는 {'쿼리','오류'}. 빈 쿼리는 None.
    '노드' = 행마다 그 행이 가리키는 노드의 id 목록. 'ORDER BY 식 LIMIT n'으로 자른 쿼리는 정렬 값이 없는 행을 빼고 n번째와 정렬 값이 같은 행도 함께 넣는다."""
    q, refused = check_query(query)
    if not q: return None
    if refused: return {'쿼리': q, '오류': refused}
    # 실행 후보: (노드 열 + 동점) → (노드 열) → (동점) → 27B가 쓴 그대로. 고쳐 쓴 쿼리가 실행되지 않으면 다음 후보로.
    qa = with_nodes(q); cands = []
    for label, base in ([('노드 열', qa)] if qa else []) + [('그대로', q)]:
        t = tie_query(base)
        if t: cands.append((label + '+동점', t[0], t))
        cands.append((label, base, None))
    cands.sort(key=lambda c: (not c[0].startswith('노드 열'), c[2] is None))
    tied = None; errors = []
    for i, (label, cq, tq) in enumerate(cands):
        try:
            all_cols, rows, summary = _exec(driver, cq, timeout)
            if tq:
                kcol, n = tq[2], tq[1]
                if kcol not in all_cols: raise KeyError(kcol)
                rows = [r for r in rows if r[kcol] is not None and not (isinstance(r[kcol], list) and None in r[kcol])]   # 정렬 값이 없는 행은 순위에 넣지 않는다(null이 내림차순 맨 앞에 오는 것을 '가장 큰 값'으로 읽지 않게)
                if len(rows) > n:
                    kth = rows[n - 1][kcol]; keep = n
                    while keep < len(rows) and rows[keep][kcol] == kth: keep += 1
                    if len(tq) > 3 and keep > tq[3]: raise ValueError('첫 정렬 값이 같은 행이 많음')   # [12-25 F298]
                    tied = keep - n; rows = rows[:keep]
            executed = label
            break
        except Exception as e:
            tied = None; errors.append(re.sub(r'\s+', ' ', getattr(e, 'message', None) or str(e))[:300])
            if i == len(cands) - 1: return {'쿼리': q, '오류': errors[-1]}
    cols = [c for c in all_cols if c != TIE_COL and not c.startswith(NODE_COL)]
    cut = len(rows) > MAX_ROWS
    rows = rows[:MAX_ROWS]
    out = [{k: _plain(rec[k]) for k in cols} for rec in rows]
    node_ids = []
    for rec in rows:
        ids = []; [_ids(rec[k], ids) for k in all_cols]; node_ids.append(list(dict.fromkeys(ids)))
    warn = sorted({(n.get('title') or n.get('code') or '')[:120] for n in (summary.notifications or []) if 'Unknown' in (n.get('code') or '')})
    res = {'쿼리': q, '결과 수': len(out), '열': list(cols), '결과': out[:ROW_LIMIT], '노드': node_ids[:ROW_LIMIT], '실행': executed}
    if len(out) > ROW_LIMIT: res['잘림'] = '앞 %d행만' % ROW_LIMIT
    if cut: res['끊김'] = '%d행에서 끊음(더 있음)' % MAX_ROWS
    if tied: res['동점 포함'] = tied   # LIMIT에 걸린 값과 같은 행을 이만큼 더 넣음
    if re.search(r'\bLIMIT\b', _mask(q), re.I) and not executed.endswith('+동점'): res['제한'] = '쿼리가 LIMIT으로 행 수를 제한함'
    if warn: res['경고'] = warn   # 없는 레이블·관계·속성 이름(Neo4j 알림) — 결과가 비거나 null일 수 있어 근거로 쓰지 않는다
    from .catalog_result import course_result_codes
    codes = course_result_codes(cols, out, cut, warn)
    if codes:
        res['전체 과목코드'] = codes
    return res



# [cons_20261202h2] 조회 고치기 감싸개 — g22(cons_20261201g4부터)와 같은 코드
_DOMAIN = {}


H7_P = True
# [cons_20261203h7 P201] 원문의 같은 칸에서 나온 두 정수 칸 — course_props가 실기 칸(PRACTICAL_LOAD) 하나를 단위로 나눔(시간 → 실기시수, 주 → 실습기간_주)
SAME_SOURCE = {('과목', '실기시수'): '실습기간_주', ('과목', '실습기간_주'): '실기시수'}
_INT_DOMAIN = {}


def _int_domain(driver, kg=None):
    def get(label, prop):
        key = (id(driver), _graph_key(kg), label, prop)
        if key not in _INT_DOMAIN:
            try:
                _c, rows, _s = _exec(driver, 'MATCH (n:`%s`) WHERE n.`%s` IS NOT NULL RETURN DISTINCT n.`%s` AS v LIMIT 5000' % (label, prop, prop), 5.0)
                _INT_DOMAIN[key] = {r['v'] for r in rows if isinstance(r['v'], int)}
            except Exception:
                _INT_DOMAIN[key] = None
        return _INT_DOMAIN[key]
    return get


H7_G = True
# 바로 뒤(필요하면 'WITH c[, m]'을 거쳐)에서 'WHERE c.p = m'(또는 m = c.p)으로 거르는 꼴만 — 묶은 뒤 스스로 다시 모으는 조회(HOLDOUT11:D24:1)는 그대로
_EXTREME = re.compile(r'\bWITH\s+(\w+)\s*,\s*(min|max)\s*\(\s*\1\.(`?\w+`?)\s*\)\s+AS\s+(\w+)'
                      r'(?=\s+(?:WITH\s+\1(?:\s*,\s*\4)?\s+)?WHERE\s+(?:\1\.\3\s*=\s*\4|\4\s*=\s*\1\.\3)(?!\w))', re.I)


def whole_extreme(query):
    """[cons_20261203h7 G] 'WITH c, min(c.p) AS m' → 'WITH collect(c) AS __allN, min(c.p) AS m UNWIND __allN AS c WITH c, m'. 반환 (조회, 고친 수)."""
    n = [0]

    def f(m):
        n[0] += 1
        v, fn, p, name = m.group(1), m.group(2), m.group(3), m.group(4)
        return 'WITH collect(%s) AS __all%d, %s(%s.%s) AS %s UNWIND __all%d AS %s WITH %s, %s' % (v, n[0], fn, v, p, name, n[0], v, v, name)
    return _EXTREME.sub(f, str(query or '')), n[0]


_HAS_LOAD = re.compile(r'(?:\b(\w+)\.실기시수\s+IS\s+NOT\s+NULL\s+AND\s+)?\b(\w+)\.실기시수\s*(?:>\s*0|<>\s*0|>=\s*1)(?![\d.])', re.I)


_NO_LOAD = re.compile(r'\(\s*(?:(\w+)\.실기시수\s+IS\s+NULL\s+OR\s+(\w+)\.실기시수\s*=\s*0|(\w+)\.실기시수\s*=\s*0\s+OR\s+(\w+)\.실기시수\s+IS\s+NULL)\s*\)', re.I)


_LONE_LOAD = re.compile(r'\b(\w+)\.실기시수\s+IS\s+(NOT\s+)?NULL', re.I)


def with_weeks(query):
    """[12-26 F393] '실습 있는 과목'(실기시수 > 0)에 실기 칸이 주 단위인 현장실습이 빠짐 — 실기 칸 하나를 단위로 나눈 두 칸 가운데 어느 쪽이든 있으면 있는 것. 반환 (조회, 바꿨는가)."""
    q = str(query or ''); cut = re.search(r'\bRETURN\b', q, re.I); head, tail = (q[:cut.start()], q[cut.start():]) if cut else (q, '')
    if '실습기간_주' in head: return q, False
    new = _NO_LOAD.sub(lambda m: '(coalesce(%s.실기시수, 0) = 0 AND coalesce(%s.실습기간_주, 0) = 0)' % (m[1] or m[3], m[1] or m[3]), head)   # 둘 다 없어야 실습이 없는 것
    if len(re.findall('실기시수', q)) == 1: new = _LONE_LOAD.sub(lambda m: '%s.실기시수 %s' % (m[1], '= 0' if not m[2] else '> 0'), new)   # [12-26 F413] 실기 칸이 0인 과목도 값은 있음 — '실습시간 있는 전공'에 0인 과목까지 셈
    if new != head and re.search(r'실기시수\s*=\s*0', new) and '실습기간_주' not in new: new = re.sub(r'(\w+)\.실기시수\s*=\s*0(?![\d.])', lambda m: '(coalesce(%s.실기시수, 0) = 0 AND coalesce(%s.실습기간_주, 0) = 0)' % (m[1], m[1]), new)
    new = _HAS_LOAD.sub(lambda m: '(coalesce(%s.실기시수, 0) > 0 OR coalesce(%s.실습기간_주, 0) > 0)' % (m[2], m[2]), new)   # NOT 안에서도 참·거짓이 정해지게
    return (new + tail, True) if new != head else (q, False)


def same_source(query, int_domain):
    """[cons_20261203h7 P201] 'x.p = N'(정수)의 N이 p 칸 값에 없고 같은 원문 칸에서 나온 다른 칸(SAME_SOURCE) 값에만 있으면 그 칸으로. 반환 (조회, [바꾼 것])."""
    q = str(query or '')
    labels = dict(re.findall(r'\((\w+)\s*:\s*`?(\w+)`?', q))
    changes = []

    def eq(m):
        var, prop, n = m.group(1), m.group(2), int(m.group(3))
        lab = labels.get(var); p2 = SAME_SOURCE.get((lab, prop))
        if not p2: return m.group(0)
        have, other = int_domain(lab, prop), int_domain(lab, p2)
        if have is None or other is None or n in have or n not in other: return m.group(0)
        changes.append({'칸': '%s.%s' % (lab, prop), '원래': n, '바꾼 칸': '%s.%s' % (lab, p2)})
        return '%s.%s = %d' % (var, p2, n)
    out = re.sub(r'\b(\w+)\.`?(\w+)`?\s*=\s*(\d+)(?![\d.])', eq, q)
    return out, changes


def _domain(driver, kg=None):
    def get(label, prop):
        key = (id(driver), _graph_key(kg), label, prop)
        if key not in _DOMAIN:
            vals = None
            try:
                q = 'MATCH (n:`%s`) WHERE n.`%s` IS NOT NULL RETURN DISTINCT n.`%s` AS v LIMIT 5000' % (label, prop, prop)
                _cols, rows, _s = _exec(driver, q, 5.0)
                got = [r['v'] for r in rows]
                vals = set(v for v in got if isinstance(v, str)) if got and all(isinstance(v, str) for v in got) else None
            except Exception:
                vals = None
            _DOMAIN[key] = vals
        return _DOMAIN[key]
    return get


def _name_to_course(kg):
    def get(text):
        if kg is None: return None
        try:
            from .confirm import resolve_name
            r = resolve_name(kg, text)
        except Exception:
            return None
        if r.get('종류') == '과목' and len(r.get('대상') or []) == 1:
            node = kg.nodes.get(r['대상'][0]) or kg.nodes.get('C.' + str(r['대상'][0]))
            return (node or {}).get('name')
        return None
    return get


_COLUMNS = {}


def _columns(driver, kg=None):
    """[cons_20261202h3 P183] 레이블 → {칸: ('one'|'list', 글자 값 집합)} — 그 레이블 스키마 칸(COMMON + PROPS) 가운데 값이 글자이거나 글자 목록인 칸."""
    def get(label):
        key = (id(driver), _graph_key(kg), label)
        if key not in _COLUMNS:
            out = {}
            for prop, _t in COMMON + props_of(kg, label):
                try:
                    q = 'MATCH (n:`%s`) WHERE n.`%s` IS NOT NULL RETURN DISTINCT n.`%s` AS v LIMIT 5000' % (label, prop, prop)
                    _cols, rows, _s = _exec(driver, q, 5.0)
                except Exception:
                    continue
                out.update(column_kind(prop, [r['v'] for r in rows]))
            _COLUMNS[key] = out
        return _COLUMNS[key]
    return get


def column_kind(prop, vals):
    """[P183] 한 칸의 값 목록 → {칸: ('one'|'list', 값 집합)} 또는 {}(글자 칸이 아님). 모델 없는 재생도 node_rows 값으로 같은 함수를 쓴다."""
    if vals and all(isinstance(v, str) for v in vals): return {prop: ('one', set(vals))}
    if vals and all(isinstance(v, list) and all(isinstance(x, str) for x in v) for v in vals): return {prop: ('list', {x for v in vals for x in v})}
    return {}


def run(driver, query, timeout=5.0, kg=None, scope=None):
    """[cons_20261203h7] 조회 고치기 뒤 실행(_run_fixed) + [P208] 학년·학기 칸에 그 값 하나만 인쇄된 행으로 본 결과(다를 때만 '한 값만 인쇄된 행').
    [cons_20261203h11] scope = 고르기가 고른 항목 id 목록 — 그 가운데 과목을 행으로 가진 표가 있으면 그 표의 과목만으로 본 결과(다를 때만 '고른 표의 과목만')."""
    from .query_members import sized
    query = sized(query)   # [12-25 F247]
    res = _run_fixed(driver, query, timeout, kg)
    from . import query_members as qm   # [12-25 P225] 센 값만 돌려준 조회면 그 값에 든 과목
    mem = qm.find(driver, res, timeout, kg); before = res
    query, res = _retry(driver, query, res, timeout, kg, empty=mem == [])   # [12-24 일반질문-2, P314] 0행·오류·경고이거나, 센 과목이 하나도 없을 때만
    if res is not before: mem = qm.find(driver, res, timeout, kg)
    if mem == [] and kg is not None and '오류' not in res:   # [12-25] 센 과목이 0인데 조건에 쓴 값이 그 칸 어디에도 없으면(c.내용 CONTAINS '수강제한') 그 0은 자료의 사실이 아니다
        lost = _absent_value(query, _columns(driver, kg))
        if lost: return {'쿼리': query, '오류': '조건에 쓴 값이 그 칸에 없음 — ' + lost}
    if mem is not None: res = dict(res, **{qm.KEY: mem})
    if res and '오류' not in res and scope and kg is not None: res = _table_scope(driver, res, query, timeout, kg, scope)
    if not H7_A or not res or '오류' in res: return res
    # 학년 칸만·학기 칸만·둘 다 좁힌 조회를 따로(HOLDOUT10:L265 '학년이 딱 2'에 학기까지 좁힌 결과를 써서 학기 '1,2' 과목을 뺌) — 앞 결과와 같은 것은 뺀다
    seen, extra, same = [(res.get('결과'), res.get('노드'))], [], []
    for axes in (('y',), ('t',), ('y', 't')):
        got = single_printed(query, axes)
        if not got: continue
        one = _run_fixed(driver, got[0], timeout, kg)
        if not one or '오류' in one: continue
        key = (one.get('결과'), one.get('노드')); axis = {'축': ''.join(axes), '조건': got[1]}   # [12-25 P208] 어느 칸을 좁힌 결과인지(앞 결과와 같아도 이름을 남김)
        if key in seen:
            if seen.index(key): extra[seen.index(key) - 1]['좁힌 칸'].append(axis)
            elif mem and (m0 := qm.find(driver, one, timeout, kg)) is not None and set(m0) != set(mem):   # 합은 같아도(0학점 과목) 센 과목이 다르면 따로 남긴다
                same.append(dict(one, 조건=got[1], **{'좁힌 칸': [axis], qm.KEY: m0}))
            continue
        seen.append(key); extra.append(dict(one, 조건=got[1], **{'좁힌 칸': [axis]}, **({qm.KEY: m1} if (m1 := qm.find(driver, one, timeout, kg)) is not None else {})))
    if same: res = dict(res, **{'값이 같은 좁힌 결과': same})
    return dict(res, **{'한 값만 인쇄된 행': extra}) if extra else res


def _absent_value(query, columns):
    """x.칸 CONTAINS '값' · x.칸 = '값' · '값' IN x.칸 가운데 그 칸의 어느 값에도 없는 것 하나(없으면 None)."""
    lab = dict(re.findall(r'\((\w+)\s*:\s*`?(\w+)`?', query))
    found = [(v, p, x, True) for v, p, x in re.findall(r"\b(\w+)\.`?(\w+)`?\s+(?i:CONTAINS)\s+'([^']+)'", query)]
    found += [(v, p, x, False) for v, p, x in re.findall(r"\b(\w+)\.`?(\w+)`?\s*=\s*'([^']+)'", query)] + [(v, p, x, False) for x, v, p in re.findall(r"'([^']+)'\s+(?i:IN)\s+(\w+)\.`?(\w+)`?", query)]
    for v, p, x, part in found:
        C = (columns(lab[v]) or {}) if v in lab else {}
        if p in C and not (any(x in d for d in C[p][1]) if part else x in C[p][1]): return "%s '%s'" % (p, x)
    return None


def _retry(driver, query, res, timeout, kg, empty=False):
    """[12-24 P314] 0행·오류·경고로 끝난 조회를 query_retry로 고쳐 한 번 더 실행 — 행이 나오고 오류·경고가 없을 때만 그 결과를 쓴다. 반환 (조회문, 결과)."""
    from . import query_retry as rt
    if kg is None or not (rt.needed(res) or empty): return query, res
    q2, notes = rt.fix(query, kg, lambda t: dict(COMMON + props_of(kg, t)) if t in PROPS else None, _columns(driver, kg))
    if not notes: return query, res
    again = _run_fixed(driver, q2, timeout, kg)
    if rt.needed(again): return query, res
    if empty:   # 고친 조회도 센 과목이 없으면 그대로
        from . import query_members as qm
        if not qm.find(driver, again, timeout, kg): return query, res
    return q2, dict(again, 쿼리=query, **{'고친 조회': dict(again.get('고친 조회') or {}, 다시_조회=notes, 실행한_조회=(again.get('고친 조회') or {}).get('실행한_조회') or q2)})


H7_A = True
TABLE_MAX = 60   # [h11] 과목 수가 이보다 많은 묶음(교양 영역 전체 등)은 '표'로 보지 않음


def table_members(kg, nid):
    """[cons_20261203h11 원표] 항목 nid가 과목을 행으로 가진 표(학과 권장표·로드맵·수강제한 표 등)면 {과목 id: 그 표에서 그 과목 행의 값(이름·번호 칸 뺌)}.
    구성원은 그 항목에서 과목으로 가는 '포함'·'대상 과목' 관계와, 항목의 표 행 가운데 학수번호(또는 하나뿐인 과목 이름)가 과목과 같은 행.
    세트13·14 9턴 — 질문이 고른 표(권장표·이수체계도·수강제한 표)가 아니라 전체 과목이나 다른 표(편성표)의 칸으로 거르고 셈(L229 권장표 균형교양 시수 합 542, L241 로드맵 열 대신 편성표 전공능력)."""
    n = kg.nodes.get(nid)
    if not n or n['kind'] == '과목': return {}
    courses = [c for c in kg.nodes.values() if c['kind'] == '과목']
    codes = {c['attrs'].get('code'): c['id'] for c in courses if c['attrs'].get('code')}
    names = {}
    for c in courses: names.setdefault(c['name'], []).append(c['id'])
    out = {e['dst_node']: {} for e in kg.out[nid] if e['type'] in ('포함', '대상 과목') and kg.nodes[e['dst_node']]['kind'] == '과목'}
    it = _ex.item(kg, nid, True)
    for r in (it.get('행') or []) + (it.get('값 행') or []):
        if not isinstance(r, dict): continue
        hit = next(((k, codes[v]) for k, v in r.items() if isinstance(v, str) and v in codes), None) \
            or next(((k, names[v][0]) for k, v in r.items() if isinstance(v, str) and len(names.get(v, [])) == 1), None)
        if not hit: continue
        cid = hit[1]; nm, code = kg.nodes[cid]['name'], kg.nodes[cid]['attrs'].get('code')
        out[cid] = {k: v for k, v in r.items() if v not in (nm, code)}
    return out


_BASE_COURSE_PROPS = list(PROPS['과목'])   # [cons_20261216h15p] 표 행 칸을 더하기 전의 과목 칸


def table_rows(kg, nid):
    """[cons_20261216h15p] table_members와 같은 짝짓기로, 항목 nid의 표 행 가운데 과목과 이어지는 행을 모두 {과목 id: [행 값(이름·번호 칸 뺌), ...]}로."""
    n = kg.nodes.get(nid)
    if not n or n['kind'] == '과목': return {}
    courses = [c for c in kg.nodes.values() if c['kind'] == '과목']
    codes = {c['attrs'].get('code'): c['id'] for c in courses if c['attrs'].get('code')}
    names = {}
    for c in courses: names.setdefault(c['name'], []).append(c['id'])
    it = _ex.item(kg, nid, True)
    out = {}
    for r in (it.get('행') or []) + (it.get('값 행') or []):
        if not isinstance(r, dict): continue
        hit = next(((k, codes[v]) for k, v in r.items() if isinstance(v, str) and v in codes), None) \
            or next(((k, names[v][0]) for k, v in r.items() if isinstance(v, str) and len(names.get(v, [])) == 1), None)
        if not hit: continue
        cid = hit[1]; nm, code = kg.nodes[cid]['name'], kg.nodes[cid]['attrs'].get('code')
        row = {k: v for k, v in r.items() if v not in (nm, code) and isinstance(v, (str, int, float)) and not isinstance(v, bool)}
        if row: out.setdefault(cid, []).append(row)
    return out


def table_props(kg):
    """[cons_20261216h15p] 과목을 행으로 가진 표(과목 TABLE_MAX개 이하)의 칸 값을 과목 Neo4j 속성으로 — {'cols': {속성: (표 id, 원문 칸)}, 'values': {과목 id: {속성: [값]}}}.
    세트16·17 ② '다른 표를 씀'(L050·L312 로드맵 전공능력 칸, L335·D10 권장표 이수학기·영역·시수): 그래프에는 표의 행 값이 있는데 Neo4j 과목에는 없어 고르기가 그 칸으로 거를 수 없었다.
    속성 이름은 원문 칸 이름에서 공백·기호를 뺀 것(기존 칸·다른 표 칸과 겹치면 _표id). 표·칸 이름은 코드에 적지 않고 그래프의 표 행에서 정한다.
    처음 부를 때 PROPS['과목']에 칸을 더한다(스키마 설명·칸 값 대조가 같은 칸 목록을 쓰게)."""
    got = getattr(kg, '_h15p_table_props', None)
    if got is not None: return got
    used = {c for c, _t in COMMON + _BASE_COURSE_PROPS}   # 앞서 다른 그래프로 더한 칸은 빼고 정함(같은 그래프는 늘 같은 이름)
    cols, values, types = {}, {}, {}
    for nid in sorted(kg.nodes):
        if kg.nodes[nid]['kind'] == '과목' or len(table_members(kg, nid)) > TABLE_MAX: continue
        rows = table_rows(kg, nid)
        if not rows: continue
        labels = sorted({k for rs in rows.values() for r in rs for k in r})
        for lab in labels:
            pr = _id(lab).replace('_', '')
            if pr in used: pr = '%s_%s' % (pr, _id(nid))
            used.add(pr); cols[pr] = (nid, lab)
            for cid, rs in rows.items():
                vs = [r[lab] for r in rs if lab in r]
                if vs: values.setdefault(cid, {})[pr] = vs; types.setdefault(pr, set()).update(type(v) for v in vs)
    props = []   # [확장 12-22 P258] 이 그래프의 표 칸 — 전역 PROPS에 더하지 않는다
    for pr in cols:
        t = types.get(pr, {str})
        props.append((pr, 'INT64[]' if t == {int} else 'DOUBLE[]' if t <= {int, float} else 'STRING[]'))
        if t not in ({int}, {float}, {int, float}):   # 섞인 칸은 글자로
            for cid in values:
                if pr in values[cid]: values[cid][pr] = [str(v) for v in values[cid][pr]]
    kg._h15p_table_props = {'cols': cols, 'values': values, 'props': props}
    return kg._h15p_table_props


def props_of(kg, label):
    """[확장 12-22 P258] 그 그래프의 레이블 칸 목록 = 정해 둔 칸 + (과목이면) 그 그래프의 표 칸."""
    return PROPS.get(label, []) + (table_props(kg)['props'] if label == '과목' and kg is not None else [])


def _graph_key(kg):
    return kg.sha256 if kg is not None else None


def _table_scope(driver, res, query, timeout, kg, scope):
    """[cons_20261203h11 원표] 고른 표마다 쿼리의 과목 변수를 그 표의 과목으로만 묶어 다시 실행 — 앞 결과와 다른 것만 '고른 표의 과목만'에 둔다.
    여러 문장·UNION 쿼리는 건드리지 않는다. 묶는 꼴: 'MATCH (c:과목) WHERE c.id IN [...] WITH c ' + 원래 쿼리(원래 쿼리의 같은 변수는 이미 묶인 c)."""
    m = _mask(query)
    if ';' in m.strip().rstrip(';') or re.search(r'\bUNION\b', m, re.I): return res
    v = re.search(r'\((\w+)\s*:\s*`?과목`?\s*[)\{]', query)
    if not v: return res
    var, extra, seen = v.group(1), [], [(res.get('결과'), res.get('노드'))]
    for nid in dict.fromkeys(scope or []):
        mem = table_members(kg, nid) if nid in kg.nodes else {}
        if not mem or len(mem) > TABLE_MAX or nid in query: continue   # 쿼리가 이미 그 표에서 출발하면 좁힐 것 없음
        q2 = 'MATCH (%s:과목) WHERE %s.id IN [%s] WITH %s ' % (var, var, ', '.join("'%s'" % i for i in sorted(mem)), var) + query.strip().rstrip(';')
        one = _run_fixed(driver, q2, timeout, kg)
        if not one or '오류' in one or (one.get('결과'), one.get('노드')) in seen: continue
        # 그 표의 과목으로 좁히니 아무것도 없거나 셈이 0·없음이면 보이지 않는다(표를 함께 골랐을 뿐 질문이 표 밖 과목을 묻는 턴 — 세트9 D04:3·L305 등)
        if not one.get('결과') or all(all(v in (0, None, []) for v in r.values()) for r in one['결과'] if isinstance(r, dict)): continue
        seen.append((one.get('결과'), one.get('노드'))); extra.append(dict(one, 표=kg.name(nid), 표_id=nid))
    return dict(res, **{'고른 표의 과목만': extra}) if extra else res
_YEAR_IN = re.compile(r'(?<![\w.])([1-4])\s+IN\s+(\w+)\.`?편성학년`?(?![\w(])')
_TERM_IN = re.compile(r"(['\"])(1학기|2학기|계절학기)\1\s+IN\s+(\w+)\.`?편성학기`?(?![\w(])")


def single_printed(query, axes=('y', 't')):
    """[cons_20261203h7 P208] 'N IN c.편성학년'·''k학기' IN c.편성학기' 조건(axes: 'y' 학년·'t' 학기 가운데 바꿀 것)을 '그 칸에 그 값만 인쇄된 행'(c.편성학년 = [N…],
    같은 변수에 여러 번이면 모두 모은 목록)으로 바꾼 조회와 그 조건 이름. 반환 (조회, 이름) 또는 None.
    조건이 AND로만 이어진 쿼리만(OR·NOT·UNION·여러 문장이 있으면 None). 바꿀 조건이 없으면 None.
    원문 편성표의 학년 칸 '2.3.4'·학기 칸 '1,2'는 Neo4j에서 목록([2,3,4]·['1학기','2학기'])이라 IN 조건이 '그 값을 포함하는 행'으로 걸린다."""
    q = str(query or '')
    m = _mask(q)
    if ';' in m.strip().rstrip(';') or re.search(r'\b(?:OR|NOT|UNION|XOR)\b', m, re.I): return None
    years, terms = {}, {}
    if 'y' in axes:
        for n, v in _YEAR_IN.findall(q): years.setdefault(v, set()).add(int(n))
    if 't' in axes:
        for _qt, t, v in _TERM_IN.findall(q): terms.setdefault(v, set()).add(t)
    if not years and not terms: return None
    done = set()

    def yr(mt):
        v = mt.group(2)
        if ('y', v) in done: return 'true'
        done.add(('y', v))
        return '%s.편성학년 = [%s]' % (v, ', '.join(str(x) for x in sorted(years[v])))

    def tm(mt):
        v = mt.group(3)
        if ('t', v) in done: return 'true'
        done.add(('t', v))
        return '%s.편성학기 = [%s]' % (v, ', '.join("'%s'" % x for x in sorted(terms[v])))
    out = q
    if years: out = _YEAR_IN.sub(lambda mt: yr(mt) if mt.group(2) in years else mt.group(0), out)
    if terms: out = _TERM_IN.sub(lambda mt: tm(mt) if mt.group(3) in terms else mt.group(0), out)
    if out == q: return None
    name = ['학년 칸에 %s만' % '.'.join(str(x) for x in sorted(s)) for s in years.values()] + ['학기 칸에 %s만' % '·'.join(sorted(s)) for s in terms.values()]
    return out, ', '.join(name) + ' 인쇄된 행'


def _run_fixed(driver, query, timeout=5.0, kg=None):
    """[g4] 조회 고치기 뒤 실행. 나눈 문장은 각각 실행해 결과를 합친다(열은 차례대로 합집합, 행은 이어 붙임). 고친 내용은 '고친 조회'."""
    from . import query_repair as qr
    if not (query or '').strip(): return None
    q0, moved = same_source(query, _int_domain(driver, kg)) if H7_P else (query, [])   # [cons_20261203h7 P201]
    q0, weeks = with_weeks(q0)   # [12-26 F393]
    stmts, notes = qr.repair(q0, _domain(driver, kg), _name_to_course(kg), _columns(driver, kg))   # [cons_20261202h3 P183] 칸 값 대조
    _q, grouped = whole_extreme(q0) if H7_G else (q0, 0)   # [cons_20261203h7 G]
    if grouped:
        stmts = [whole_extreme(s)[0] for s in stmts]
        notes = dict(notes, **{'최댓값·최솟값': '과목마다 묶던 것을 전체에서 구함(%d곳)' % grouped})
    if moved: notes = dict(notes, **{'값 표기 맞춤': list(notes.get('값 표기 맞춤') or []) + moved})
    if weeks: notes = dict(notes, **{'실기 칸': '시간 단위와 주 단위(현장실습)를 모두 셈'})
    if not notes: return _run_one(driver, query, timeout)
    if len(stmts) == 1:
        res = _run_one(driver, stmts[0], timeout)
        if res is not None: res = dict(res, 쿼리=query, **{'고친 조회': dict(notes, 실행한_조회=stmts[0])})
        return res
    parts = [(s, _run_one(driver, s, timeout)) for s in stmts]
    ok = [(s, r) for s, r in parts if r and '오류' not in r]
    errs = [{'조회': s, '오류': r['오류']} for s, r in parts if r and '오류' in r]
    notes = dict(notes, 실행한_조회=stmts)
    if errs: notes['실패한_부분'] = errs
    if not ok:
        return {'쿼리': query, '오류': errs[0]['오류'] if errs else '빈 조회', '고친 조회': notes}
    cols = []
    for _s, r in ok:
        for c in r['열']:
            if c not in cols: cols.append(c)
    rows, nodes = [], []
    for _s, r in ok:
        for row in r['결과']: rows.append({c: row.get(c) for c in cols})
        nodes += r.get('노드') or []
    res = {'쿼리': query, '결과 수': sum(r['결과 수'] for _s, r in ok), '열': cols, '결과': rows[:ROW_LIMIT], '노드': nodes[:ROW_LIMIT],
           '실행': '나눠 실행 %d' % len(ok), '고친 조회': notes}
    if len(rows) > ROW_LIMIT or any(r.get('잘림') for _s, r in ok): res['잘림'] = '앞 %d행만' % ROW_LIMIT
    if any(r.get('끊김') for _s, r in ok): res['끊김'] = '나눈 조회 가운데 끊긴 것이 있음'
    if any(r.get('제한') for _s, r in ok): res['제한'] = '쿼리가 LIMIT으로 행 수를 제한함'
    warn = sorted({w for _s, r in ok for w in (r.get('경고') or [])})
    if warn: res['경고'] = warn
    codes = [c for _s, r in ok for c in (r.get('전체 과목코드') or [])]
    if codes: res['전체 과목코드'] = list(dict.fromkeys(codes))
    return res

def graph_hash(path):
    # v337: 적재 내용('내용' 칸)은 이 파일과 expand.py의 항목 꼴에도 달려 있으므로 코드도 해시에 넣는다(그래프 파일이 같아도 꼴이 바뀌면 다시 싣기)
    return hashlib.sha256(Path(path).read_bytes() + Path(__file__).read_bytes() + (HERE / 'expand.py').read_bytes()).hexdigest()[:16]
