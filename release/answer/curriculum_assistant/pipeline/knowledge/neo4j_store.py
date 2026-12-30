"""지식그래프를 이 PC의 Neo4j에 싣고, 고르기 모델이 쓴 읽기 전용 조회문을 고쳐서 실행한다. stages/gather.py가 ensure_loaded와 run을 부른다.

- 값은 그래프의 원문 값만 싣는다. 노드 레이블은 종류마다 하나(+ 공통 :항목), 관계 유형은 그래프의 관계 이름마다 하나(이름의 공백·괄호는 '_'로).
- 읽기 트랜잭션에서 MATCH·OPTIONAL MATCH·WITH·UNWIND로 시작하는 조회 한 개만 실행한다. 쓰기·불러오기·프로시저 명령은 거부, 5초 제한, 결과는 최대 ROW_LIMIT행.
- run은 조회문을 고쳐(query_repair·query_retry) 실행하고, 센 값에 든 과목(query_members)과 조건을 좁힌 결과를 함께 돌려준다.
- schema_text는 고르기 지시문 뒤에 붙일 스키마 설명(노드의 칸·값·관계)을 만든다."""

import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for _p in [HERE] + list(HERE.parents):  # neo4j 드라이버를 작업 폴더의 도구 모음에서도 찾는다
    if (_p / '.harness/tools/pylib').is_dir():
        sys.path.insert(0, str(_p / '.harness/tools/pylib'))
        break
import neo4j
from neo4j import GraphDatabase

from . import evidence_expander

ROW_LIMIT = 60
MAX_ROWS = 500  # 한 조회에서 읽는 최대 행 수(넘으면 '끊김'으로 알림)
# 전공 편성표의 학년·학기 표기 → 값
YEARS = {'1': [1], '2': [2], '3': [3], '4': [4], '2.3.4': [2, 3, 4], '전': [1, 2, 3, 4]}
TERMS = {'1': [1], '2': [2], '1,2': [1, 2], '하계동계': ['계절']}
TERM_LABEL = {1: '1학기', 2: '2학기', '계절': '계절학기'}
# 교양 과목에만 있는 학기 표기. '이룸'은 원문 표기 그대로(뜻은 원문에 없음)
EXTRA_TERMS = {'하계': ['계절'], '이룸': ['이룸']}

TABLE = {
    '과목': '과목',
    '규정': '규정',
    '영역': '영역',
    '요건': '요건',
    '경과조치 항목': '경과조치항목',
    '설명': '설명',
    '학생 유형': '학생유형',
    '과목 묶음': '과목묶음',
    '전공유형': '전공유형',
    '표시 기호': '표시기호',
    '조건': '조건',
    '요건 묶음': '요건묶음',
}


def _id(name):
    """기호·공백을 '_'로 바꾼 이름."""
    return re.sub(r'[^0-9A-Za-z가-힣]+', '_', name).strip('_')


def ident(relation):
    """관계 이름 → Neo4j 관계 유형. 노드 레이블과 같으면(요건·조건) 뒤에 '_관계'를 붙인다."""
    return _id(relation) + ('_관계' if _id(relation) in TABLE.values() else '')


COMMON = [('id', 'STRING'), ('이름', 'STRING'), ('내용', 'STRING'), ('출처', 'STRING')]
CURRICULUM_YEARS = [('적용교육과정시작연도', 'INT64'), ('적용교육과정끝연도', 'INT64')]
PROPS = {
    '과목': [
        ('학수번호', 'STRING'),
        ('구분', 'STRING'),
        ('이수구분', 'STRING'),
        ('영역', 'STRING'),
        ('학점', 'INT64'),
        ('이론시수', 'INT64'),
        ('실기시수', 'INT64'),
        ('실습기간_주', 'INT64'),
        ('시수', 'INT64'),
        ('편성학년', 'INT64[]'),
        ('편성학기', 'STRING[]'),
        ('편성표기', 'STRING'),
        ('주전공능력', 'STRING[]'),
        ('부전공능력', 'STRING[]'),
        ('주핵심역량', 'STRING[]'),
        ('로드맵', 'STRING[]'),
        ('표시', 'STRING[]'),
        ('관련학과', 'STRING'),
        ('영문명', 'STRING'),
    ],
    '요건': [('값', 'DOUBLE'), ('단위', 'STRING'), ('기준', 'STRING')],
    '경과조치항목': CURRICULUM_YEARS + [('효과', 'STRING')],
    '규정': CURRICULUM_YEARS,
    '학생유형': [('입학연도', 'INT64'), ('입학연도_미만', 'INT64')],
    '과목묶음': [('골라야하는수', 'STRING')],
}
# 값의 뜻(표기 풀이·단위)만 적는다. 실제 값 목록은 schema_text가 그래프에서 뽑는다.
SCHEMA_NOTES = {
    '과목': "영역=교양 영역(전공은 없음); 편성학년: 원문 '2.3.4'→[2,3,4], '전'→[1,2,3,4], 교양은 [](원문에 학년 표기 없음); "
    "편성학기: 원문 '1,2'→['1학기','2학기'], '하계동계'·'하계'→['계절학기'], '이룸'은 원문 표기 그대로; 편성표기=원문 '학년/학기' 그대로; "
    "시수=이론시수+실기시수(실기가 주 단위 기간인 과목은 실기시수·시수 없음, 실습기간_주에 값); 주·부전공능력은 전공 과목만; 로드맵=15쪽 로드맵 배치",
    '요건': '값·단위·기준(이상/이하 등)',
    '경과조치항목': '19쪽 표의 교육과정 적용연도 범위(양끝 포함). 구간 조회는 항목 시작 <= 질문 끝 AND 항목 끝 >= 질문 시작',
    '규정': '19쪽 경과조치 묶음의 교육과정 적용연도 범위만 시작·끝 값 있음',
    '학생유형': '입학연도는 학생 유형의 조건이며 경과조치 표의 교육과정 적용연도와 별개',
}
VALUE_CHARS_MAX = 1000  # 글자·글자 목록 칸의 서로 다른 값을 이어 쓴 길이가 이 이하면 값을 모두 스키마에 적는다
# 칸의 형식에 맞는 비교를 쓰게 하는 설명(목록 칸에 '='를 걸면 0행이 된다)
USAGE = (
    "쓰는 법: 형식이 '목록'인 칸은 3 IN c.편성학년, '1학기' IN c.편성학기, size(c.표시) = 0 꼴로 쓴다(= 'x'·CONTAINS 쓰지 않음). 정수 칸·정수 목록은 따옴표 없이 쓴다. "
    "값이 없는 칸은 IS NULL. 값 목록이 적히지 않은 글자 칸(영문명 등)은 CONTAINS로 찾는다. "
    "과목·항목을 찾는 쿼리는 칸을 고르지 말고 노드 자체를 RETURN한다(RETURN c) — 프로그램이 그 과목·항목의 값을 모두 근거로 펼친다. 세거나 합친 값은 그 값을 RETURN한다. "
    "가장 큰·작은 값은 같은 값이 여럿일 수 있으므로 max()·min()으로 구한 값과 같은 것을 모두 RETURN한다."
)
TYPE_NAME = {int: '정수', float: '수', str: '글자', bool: '참거짓'}
FORBID = re.compile(
    r'\b(CREATE|MERGE|INSERT|SET|DELETE|DETACH|REMOVE|DROP|ALTER|LOAD|FOREACH|CALL|USE|GRANT|REVOKE|DENY|TERMINATE|START|STOP|BEGIN|COMMIT|ROLLBACK)\b',
    re.I,
)


def _hours(v):
    """시간 단위로 적힌 이론·실기 칸의 수. 아니면 None."""
    return v['amount'] if isinstance(v, dict) and v.get('unit') == 'HOUR' else None


CONTENT_KEYS = ('원문이 정한 것', '값', '값 행', '행', '원문', '원문이 정하지 않은 것')  # '내용' 칸에 싣는 근거 칸
CONTENT_MAX = 6000


def _content(kg, n):
    """'내용' 칸: 작성 모델이 받는 그 항목의 근거(값·표의 행·원문)를 한 글로. 조회문이 CONTAINS로 찾을 수 있다."""
    it = evidence_expander.item(kg, n['id'], True)
    return json.dumps({k: it[k] for k in CONTENT_KEYS if k in it}, ensure_ascii=False)[:CONTENT_MAX]


def _src(n):
    """'출처' 칸: 근거의 출처 표기와 같은 글(PDF n쪽, 학사담당자 답변 a~b줄)."""
    return '; '.join(evidence_expander.sources(n))[:300]


def _texts(v):
    """칸 값을 글자 목록으로."""
    if isinstance(v, list):
        return [str(x) for x in v]
    return [str(v)] if v else []


def course_props(kg, n):
    """과목의 Neo4j 칸 값. 편성표 값은 원문 칸 이름(표마다 다름)이 아니라 원천 속성 ID로 읽는다. 칸 이름은 고르기 모델이 보는 스키마라 바꾸면 모델 입력이 달라진다."""
    a, nid = n['attrs'], n['id']
    years = YEARS.get(a.get('year')) or a.get('years') or []
    terms = TERMS.get(a.get('term')) or EXTRA_TERMS.get(a.get('term')) or a.get('terms') or []
    theory, practice = _hours(kg.column_value(nid, 'THEORY_LOAD')), kg.column_value(nid, 'PRACTICAL_LOAD')
    practice_hours = _hours(practice)
    practice_weeks = practice['amount'] if isinstance(practice, dict) and practice.get('unit') == 'WEEK' else None
    area = a.get('area') or None
    if area:  # 메뉴에 보이는 영역 항목의 이름으로(과목표의 표기는 '자연·과학·기술의이해'처럼 조금 다르다)
        area = next((kg.name(t) for t in kg.targets(nid, '속함')), area)
    marks = list(a.get('marks') or [])
    if 'MK.STAR' in kg.sources(nid, '표시'):
        marks.append('*')
    return {
        '학수번호': a['code'],
        '구분': a['part'],
        '이수구분': a['classification'],
        '영역': area,
        '학점': a['credits'],
        '이론시수': theory,
        '실기시수': practice_hours,
        '실습기간_주': practice_weeks,
        '시수': theory + practice_hours if theory is not None and practice_hours is not None else None,
        '편성학년': years,
        '편성학기': [TERM_LABEL.get(t, t) for t in terms],
        '편성표기': '%s/%s' % (a.get('year') or '-', a.get('term') or '-'),
        '주전공능력': _texts(kg.column_value(nid, 'MAJOR_COMPETENCY_MAIN')),
        '부전공능력': _texts(kg.column_value(nid, 'MAJOR_COMPETENCY_SECONDARY')),
        '주핵심역량': _texts(kg.column_value(nid, 'CORE_COMPETENCY')),
        '로드맵': ['%s학년 %s' % (r['로드맵 배치 학년'], r['로드맵 배치 학기']) for r in a.get('roadmap') or []],
        '표시': sorted(set(marks)),
        '관련학과': a.get('related_department'),
        '영문명': a.get('english'),
        **table_props(kg)['values'].get(nid, {}),
    }


def other_props(n, t):
    """과목이 아닌 노드의 Neo4j 칸 값. t: 레이블."""
    a = n.get('attrs') or {}
    if t == '요건':
        return {
            '값': float(a['value']) if isinstance(a.get('value'), (int, float)) else None,
            '단위': a.get('unit'),
            '기준': a.get('op'),
        }
    if t in ('경과조치항목', '규정'):
        p = {'적용교육과정시작연도': a.get('year_from'), '적용교육과정끝연도': a.get('year_to')}
        if t == '경과조치항목':
            p['효과'] = a.get('effect')
        return p
    if t == '학생유형':
        return {'입학연도': a.get('admission_year'), '입학연도_미만': a.get('admission_before')}
    if t == '과목묶음':
        return {'골라야하는수': None if a.get('choose') is None else str(a.get('choose'))}
    return {}


URI = 'bolt://127.0.0.1:7687'  # 이 PC 안에서만 듣는 Neo4j(인증 끔)


def connect():
    """Neo4j 드라이버. 연결되지 않으면 예외."""
    import logging

    logging.getLogger('neo4j.notifications').setLevel(logging.ERROR)  # 경고는 결과의 '경고'로만 남긴다
    driver = GraphDatabase.driver(URI, auth=None)
    driver.verify_connectivity()
    return driver


def relations(kg):
    """그래프의 관계마다 (Neo4j 관계 유형, 관계 이름, [(시작 레이블, 끝 레이블)…])."""
    pairs = {}
    for src, edges in kg.out.items():
        for e in edges:
            ends = TABLE[kg.nodes[src]['kind']], TABLE[kg.nodes[e['dst_node']]['kind']]
            pairs.setdefault(e['type'], set()).add(ends)
    return [(ident(name), name, sorted(ends)) for name, ends in sorted(pairs.items())]


def node_rows(kg):
    """레이블 → 노드마다의 칸 값. 값이 없는 칸은 넣지 않는다(Neo4j는 null을 저장하지 않음).
    그 레이블의 모든 노드에서 값이 1개 이하인 목록 칸(과목의 주전공능력 등)은 단일 값으로 바꾼다."""
    by_label = {}
    for n in kg.nodes.values():
        label = TABLE[n['kind']]
        row = {'id': n['id'], '이름': n['name'], '내용': _content(kg, n), '출처': _src(n)}
        row.update(course_props(kg, n) if label == '과목' else other_props(n, label))
        by_label.setdefault(label, []).append(row)
    for label, rows in by_label.items():
        for k in {k for r in rows for k, v in r.items() if isinstance(v, list)}:
            if any(isinstance(r.get(k), list) and len(r[k]) > 1 for r in rows):
                continue
            for r in rows:
                if isinstance(r.get(k), list):
                    r[k] = r[k][0] if r[k] else None
        by_label[label] = [{k: v for k, v in r.items() if v is not None} for r in rows]
    return by_label


def col_type(rows, c):
    """그 칸의 실제 값 형식(정수·글자·정수 목록·글자 목록 …)."""
    values = [r[c] for r in rows if r.get(c) is not None]
    lists = [v for v in values if isinstance(v, list)]
    if lists:
        inner = {type(v[0]) for v in lists if v}
        return (TYPE_NAME.get(inner.pop(), '') if len(inner) == 1 else '') + ' 목록'
    types = {type(v) for v in values}
    return TYPE_NAME.get(types.pop(), '') if len(types) == 1 else ''


def build(kg, driver):
    """Neo4j의 데이터를 모두 지우고 kg(graph_store.KG)를 싣는다. 노드는 종류 레이블 + 공통 레이블 '항목'. 실은 수가 다르면 예외. 돌려주는 것은 관계 목록(relations)."""
    with driver.session() as s:
        s.run('MATCH (n) DETACH DELETE n').consume()
        s.run('CREATE CONSTRAINT 항목_id IF NOT EXISTS FOR (n:항목) REQUIRE n.id IS UNIQUE').consume()
        for label, rows in node_rows(kg).items():
            s.run('UNWIND $rows AS r CREATE (x:항목:%s) SET x = r' % label, rows=rows).consume()
        ends = {}
        for src, edges in kg.out.items():
            for e in edges:
                ends.setdefault(ident(e['type']), []).append({'s': src, 'd': e['dst_node']})
        for name, rows in ends.items():
            s.run(
                'UNWIND $rows AS r MATCH (x:항목 {id: r.s}), (y:항목 {id: r.d}) CREATE (x)-[:%s]->(y)' % name, rows=rows
            ).consume()
        nodes = s.run('MATCH (n:항목) RETURN count(n) AS n').single()['n']
        edges = s.run('MATCH ()-[r]->() RETURN count(r) AS r').single()['r']
    assert nodes == len(kg.nodes) and edges == sum(len(v) for v in kg.out.values()), 'NEO4J_LOAD_COUNT_MISMATCH'
    return relations(kg)


def ensure_loaded(kg, driver, graph_sha):
    """Neo4j에 실린 그래프가 graph_sha와 다르면 다시 싣는다(실었으면 True). 무엇을 실었는지는 :항목이 아닌 노드 하나(:적재정보)에 적어 둔다."""
    with driver.session() as s:
        rec = s.run('MATCH (m:적재정보) RETURN m.graph_sha AS sha').single()
    if rec and rec['sha'] == graph_sha:
        return False
    build(kg, driver)
    with driver.session() as s:
        s.run('CREATE (:적재정보 {graph_sha: $sha})', sha=graph_sha).consume()
    return True


_NO_VALUE_COLUMNS = ('id', '이름', '내용', '출처')  # 스키마 설명에 형식·값을 적지 않는 칸


def schema_text(kg, rels):
    """고르기 지시문에 붙일 스키마 설명: 레이블마다 칸·형식·뜻·실제 값, 관계마다 시작→끝. rels: relations(kg)."""
    lines = ['# 그래프 스키마 (cypher 칸에 쓰는 Neo4j Cypher용. (레이블) 속성 — 값의 뜻·실제 값 / [:관계] 시작→끝)']
    by_label = node_rows(kg)
    for label in TABLE.values():
        rows = by_label.get(label, [])
        columns = [c for c, _type in COMMON + props_of(kg, label)]
        typed = []
        for c in columns:
            kind = '' if c in _NO_VALUE_COLUMNS else col_type(rows, c)
            typed.append('%s:%s' % (c, kind) if kind else c)
        note = SCHEMA_NOTES.get(label, '')
        if label == '과목' and table_props(kg)['cols']:  # 표에서 온 칸이 어느 표(메뉴 ID)의 어느 원문 칸인지
            note += '; 과목을 행으로 가진 표의 칸(그 표에 행이 있는 과목만 값, 없으면 IS NULL): ' + ', '.join(
                "%s=%s의 '%s'" % (prop, nid, column) for prop, (nid, column) in table_props(kg)['cols'].items()
            )
        values = _value_lists(rows, columns)
        lines.append(
            '(%s) %s' % (label, ', '.join(typed))
            + (' — ' + note if note else '')
            + ('; 값: ' + '; '.join(values) if values else '')
        )
    lines.append(
        '모든 노드에 레이블 :항목도 있음. id=메뉴의 ID, 내용=그 항목의 값·표·원문 글자(CONTAINS로 찾기). ' + USAGE
    )
    for name, _relation, ends in rels:
        lines.append('[:%s] %s' % (name, ', '.join('%s→%s' % p for p in ends)))
    return '\n'.join(lines)


def _value_lists(rows, columns):
    """글자 칸마다 '칸 ∈ {실제 값들}'. 이어 쓴 길이가 VALUE_CHARS_MAX를 넘는 칸은 뺀다."""
    out = []
    for c in columns:
        if c in _NO_VALUE_COLUMNS:
            continue
        cells = [r.get(c) for r in rows]
        seen = dict.fromkeys(x for v in cells for x in (v if isinstance(v, list) else [v]) if isinstance(x, str))
        text = ', '.join("'%s'" % x for x in seen)
        if seen and len(text) <= VALUE_CHARS_MAX:
            out.append('%s ∈ {%s}' % (c, text))
    return out


def _plain(v):
    """조회가 돌려준 값을 보통 값으로: 노드는 칸 값(긴 글 '내용'은 뺌), 관계는 이름, 경로는 노드 목록."""
    if isinstance(v, neo4j.graph.Node):
        d = dict(v)
        d.pop('내용', None)
        return d
    if isinstance(v, neo4j.graph.Relationship):
        return v.type
    if isinstance(v, neo4j.graph.Path):
        return [_plain(x) for x in v.nodes]
    if isinstance(v, list):
        return [_plain(x) for x in v]
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    return v


_STR = re.compile(r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"")
_ID = r'[A-Za-z_가-힣][0-9A-Za-z_가-힣]*'
_AGG = re.compile(r'\b(count|sum|avg|min|max|collect|stdev|stdevp|percentilecont|percentiledisc)\s*\(', re.I)
# '… ORDER BY 식 [DESC] LIMIT n [RETURN …]'
_TAIL = re.compile(
    r'^(?P<head>.*)\bORDER\s+BY\s+(?P<key>[^,]+?)(?P<dir>\s+(?:ASC|DESC|ASCENDING|DESCENDING))?\s+LIMIT\s+(?P<n>\d+)(?P<rest>\s+RETURN\b.*)?$',
    re.I | re.S,
)
# 정렬 식이 둘 이상인 'ORDER BY 과목 수 DESC, 학점 DESC, 이름 LIMIT 1' — '가장 많은 것'은 첫 식이 정한다. 뒤의 식은 하나만 남기려고 붙은 것이라 그대로 두면 첫 값이 같은 행을 버린다
_TAIL_MANY = re.compile(
    r'^(?P<head>.*\bORDER\s+BY\s+)(?P<key>[^,]+?)(?P<dir>\s+(?:ASC|DESC|ASCENDING|DESCENDING))?\s*,(?P<more>(?:(?!\b(?:ORDER|RETURN|WITH|MATCH|LIMIT|SKIP)\b).)*?)\s+LIMIT\s+1(?P<rest>\s+RETURN\b.*)?$',
    re.I | re.S,
)
# 'WITH 능력, count(c) AS 수 ORDER BY 수 DESC, 능력 RETURN 능력, 수 LIMIT 1' — 정렬이 RETURN 앞에 적힌 같은 조회. 다시 고르거나 합치는 말(WHERE·DISTINCT·집계)이 끼면 뜻이 달라지므로 그대로
_TAIL_EARLY = re.compile(
    r'\b(?P<sort>ORDER\s+BY\s(?:(?!\b(?:ORDER|RETURN|WITH|MATCH|WHERE|UNWIND|CALL|LIMIT|SKIP)\b).)+?)(?P<back>\bRETURN\b(?:(?!\b(?:ORDER|RETURN|WITH|MATCH|LIMIT|SKIP|UNION|DISTINCT)\b).)+?)(?P<cut>\sLIMIT\s+\d+)\s*$',
    re.I | re.S,
)
MANY_TIES = 20  # 이보다 많이 같으면 '가장 큰 것'이 아니라 차례를 세운 조회로 보고 받은 그대로 실행한다
TIE_COL = '__정렬값'  # 정렬 값을 읽으려고 더한 열
NODE_COL = '__노드'  # 행이 가리키는 노드를 알려고 더한 열


def _mask(q):
    """글자 리터럴 안을 빈칸으로 바꾼 조회문(길이·위치 그대로). 리터럴 안의 RETURN·괄호·set 같은 글자를 조회문의 구조로 읽지 않게 한다."""
    return _STR.sub(lambda m: m.group(0)[0] + ' ' * (len(m.group(0)) - 2) + m.group(0)[-1], q)


def _when_pair(q, mq, many):
    """'ORDER BY c.편성학년, c.편성학기 LIMIT 1'이면 학년과 학기를 묶은 값으로 같은 때를 견주는 조회(tie_query의 값). 아니면 None.
    학년만 견주면 '3학년 1학기 과목'을 물은 답에 2학기 과목이 섞인다. mq: _mask(q), many: _TAIL_MANY가 맞은 것."""
    first = q[many.start('key') : many.end('key')].strip()
    second = re.split(r',', q[many.start('more') : many.end('more')])[0]
    direction = re.search(r'\s+(?:ASC|DESC|ASCENDING|DESCENDING)\s*$', second, re.I)
    second = (second[: direction.start()] if direction else second).strip()
    if not re.search(r'학년$', first) or not re.search(r'학기$', second) or many.group('rest'):
        return None
    head, mhead = q[: many.end('head')], mq[: many.end('head')]
    sort = re.search(r'\bORDER\s+BY\s+$', mhead, re.I)
    ret = re.search(r'\bRETURN\b(?!.*\bRETURN\b)', mhead, re.I | re.S)
    if not sort or not ret:
        return None
    after = mhead[ret.end() :]
    if re.search(r'\b(SKIP|UNION|DISTINCT)\b', after, re.I) or _AGG.search(after):
        return None
    columns = head[ret.end() : sort.start()]

    def source(key):
        """정렬 식이 열 별칭이면 그 열의 식."""
        m = re.search(r'([\w.가-힣]+)\s+AS\s+%s(?![\w가-힣])' % re.escape(key), columns, re.I)
        return m[1] if m else key if '.' in key else None

    year, term = source(first), source(second)
    if not year or not term:
        return None
    return (
        '%s, [%s, %s] AS %s ORDER BY %s%s, %s%s'
        % (
            head[: sort.start()].rstrip(),
            year,
            term,
            TIE_COL,
            year,
            many.group('dir') or '',
            term,
            direction.group() if direction else '',
        ),
        1,
        TIE_COL,
        MANY_TIES,
    )


def _sort_last(q):
    """'… ORDER BY 식 RETURN 열 LIMIT n'이면 정렬을 RETURN 뒤로 옮긴 같은 뜻의 조회. RETURN이 새로 붙인 이름이 정렬 식의 이름과 겹치면(다른 값으로 정렬됨) 받은 그대로."""
    m = _TAIL_EARLY.search(_mask(q))
    if not m or _AGG.search(m['back']):
        return q
    named = {b for a, b in re.findall(r'([^\s,]+)\s+AS\s+(%s)' % _ID, m['back'], re.I) if a != b}
    if named & set(re.findall(_ID, m['sort'])):
        return q
    part = lambda k: q[m.start(k) : m.end(k)].strip()
    return '%s%s %s %s' % (q[: m.start('sort')], part('back'), part('sort'), part('cut'))


def tie_query(q):
    """'… ORDER BY 식 [DESC] LIMIT n [RETURN …]'이면 (LIMIT을 뺀 조회, n, 정렬 값 열 이름[, 같은 값의 한도]). 아니면 None.
    '가장 많은 능력은?'에 LIMIT 1로 하나만 남기면 같은 값을 버리므로, 잘린 뒤의 같은 값까지 넣으려고 정렬 값을 결과에서 읽게 한다."""
    q = _sort_last(q)
    mq = _mask(q)
    m = _TAIL.match(mq)
    many = None if m else _TAIL_MANY.match(mq)
    if (m or many) and re.search(r'\bRETURN\b', (m or many)['key'], re.I):
        return None  # 정렬을 옮기지 못한 꼴
    if many and many.group('key').count('(') == many.group('key').count(')'):
        pair = _when_pair(q, mq, many)
        if pair:
            return pair
        got = tie_query(  # 첫 정렬 식만 남긴 조회로
            q[: many.end('dir') if many.group('dir') else many.end('key')]
            + ' LIMIT 1'
            + (q[many.start('rest') : many.end('rest')] if many.group('rest') else '')
        )
        return got[:3] + (MANY_TIES,) if got else None
    if not m or re.search(r'\b(SKIP|UNION)\b', mq, re.I):
        return None
    head, mhead = q[: m.end('head')], mq[: m.end('head')]
    key = q[m.start('key') : m.end('key')].strip()
    direction = m.group('dir') or ''
    n = int(m.group('n'))
    if m.group('rest'):
        return _tie_before_return(head, mhead, mq, key, direction, n, q[m.start('rest') : m.end('rest')], m['rest'])
    ret = re.search(r'\bRETURN\b(?!.*\bRETURN\b)', mhead, re.I | re.S)
    if not ret:
        return None
    columns = mhead[ret.end() :]
    if re.search(r'\bDISTINCT\b', columns, re.I):
        return None
    aliases = set(re.findall(r'\bAS\s+(%s)' % _ID, columns, re.I))
    if _AGG.search(columns) or key in aliases:  # RETURN한 열로 정렬하므로 그 열 값을 그대로 읽는다
        return '%s ORDER BY %s%s' % (head.rstrip(), key, direction), n, key
    return '%s, %s AS %s ORDER BY %s%s' % (head.rstrip(), key, TIE_COL, TIE_COL, direction), n, TIE_COL


def _tie_before_return(head, mhead, mq, key, direction, n, rest, mrest):
    """'WITH … ORDER BY 식 LIMIT n RETURN …' 꼴의 tie_query. rest: RETURN부터 끝까지. mhead·mq·mrest는 글자 리터럴을 가린 것."""
    with_ = re.search(r'\bWITH\b(?!.*\bWITH\b)', mhead, re.I | re.S)
    if not with_:
        return None
    named = key in set(re.findall(r'\bAS\s+(%s)' % _ID, mhead[with_.end() :], re.I))
    by_name = '%s ORDER BY %s%s%s, %s AS %s' % (head.rstrip(), key, direction, rest, key, TIE_COL), n, TIE_COL
    if named and not _AGG.search(mrest) and not re.search(r'\bDISTINCT\b', mrest, re.I):
        return by_name  # 정렬 값이 이미 이름 붙은 열이면 앞의 집계를 바꾸지 않고 읽을 수 있다
    if re.search(r'\bDISTINCT\b', mq[with_.end() :], re.I) or _AGG.search(mq[with_.end() :]):
        return None
    if named:
        return by_name
    return (
        '%s, %s AS %s ORDER BY %s%s%s, %s' % (head.rstrip(), key, TIE_COL, TIE_COL, direction, rest, TIE_COL),
        n,
        TIE_COL,
    )


def with_nodes(q):
    """세거나 합치지 않는 조회의 마지막 RETURN에, RETURN이 가리키는 노드 변수(c.학점의 c)를 열로 더한 조회(행 수는 그대로). 해당 없으면 None.
    모델이 학점만 RETURN해도 그 행이 어느 과목인지 알 수 있다. 거르는 데만 쓴 변수는 더하지 않는다."""
    mq = _mask(q)
    ret = re.search(r'\bRETURN\b(?!.*\bRETURN\b)', mq, re.I | re.S)
    if not ret or re.search(r'\bUNION\b', mq, re.I):
        return None
    tail = mq[ret.end() :]
    end = re.search(r'\b(ORDER\s+BY|SKIP|LIMIT)\b', tail, re.I)
    cut = ret.end() + (end.start() if end else len(tail))  # RETURN 열이 끝나는 자리
    masked = mq[ret.end() : cut]
    if _AGG.search(masked) or re.search(r'\bDISTINCT\b', masked, re.I) or masked.strip() == '*':
        return None
    bound = list(dict.fromkeys(re.findall(r'\(\s*(%s)\s*(?=[:{)])' % _ID, mq[: ret.start()])))
    used = [v for v in bound if re.search(r'(?<![0-9A-Za-z_가-힣.])%s(?![0-9A-Za-z_가-힣(])' % re.escape(v), masked)]
    if not used:
        return None
    nodes = ', '.join('%s AS %s%d' % (v, NODE_COL, i) for i, v in enumerate(used))
    return '%s %s, %s %s' % (q[: ret.end()], q[ret.end() : cut].strip(), nodes, q[cut:])


def _exec(driver, q, timeout):
    """읽기 트랜잭션에서 실행 → (열 이름들, 행들(MAX_ROWS + 1까지), 실행 요약)."""

    @neo4j.unit_of_work(timeout=timeout)
    def work(tx):
        result = tx.run(q)
        rows = [record for _, record in zip(range(MAX_ROWS + 1), result)]
        return result.keys(), rows, result.consume()

    with driver.session(default_access_mode=neo4j.READ_ACCESS) as s:
        return s.execute_read(work)


def _ids(v, out):
    """결과 값 안의 노드 id를 순서대로 out에 모은다(노드·경로·목록)."""
    if isinstance(v, neo4j.graph.Node):
        if isinstance(v.get('id'), str):
            out.append(v['id'])
        return
    inside = ()
    if isinstance(v, neo4j.graph.Path):
        inside = v.nodes
    elif isinstance(v, list):
        inside = v
    elif isinstance(v, dict):
        inside = v.values()
    for x in inside:
        _ids(x, out)


def check_query(query):
    """실행해도 되는 읽기 전용 조회인가 → (다듬은 조회문, 거부 이유 또는 None)."""
    q = (query or '').strip().rstrip(';').strip()
    mq = _mask(q)
    if chr(92) + 'u' in q.lower():
        return q, '읽기 전용 MATCH 쿼리만 실행함(유니코드 이스케이프 거부)'
    if ';' in mq or FORBID.search(mq) or not re.match(r'^\s*(OPTIONAL\s+MATCH|MATCH|UNWIND|WITH)\b', mq, re.I):
        return q, '읽기 전용 MATCH 쿼리만 실행함'
    return q, None


def _run_one(driver, query, timeout=5.0):
    """읽기 전용 조회 한 개를 실행 → {'쿼리','결과 수','열','결과','노드','실행'(,'경고','동점 포함','제한','잘림','끊김')} 또는 {'쿼리','오류'}. 빈 조회는 None.
    '노드' = 행마다 그 행이 가리키는 노드의 id 목록. 'ORDER BY 식 LIMIT n'으로 자른 조회는 n번째와 정렬 값이 같은 행도 넣는다."""
    q, refused = check_query(query)
    if not q:
        return None
    if refused:
        return {'쿼리': q, '오류': refused}
    for label, text, tie in _candidates(q):  # 고쳐 쓴 조회가 실행되지 않으면 다음 후보로
        try:
            columns, rows, summary = _exec(driver, text, timeout)
            rows, tied = _with_ties(columns, rows, tie) if tie else (rows, None)
            break
        except Exception as e:
            error = re.sub(r'\s+', ' ', getattr(e, 'message', None) or str(e))[:300]
    else:
        return {'쿼리': q, '오류': error}
    return _result(q, label, columns, rows, summary, tied)


def _candidates(q):
    """실행해 볼 차례대로 (이름, 조회문, tie_query의 값 또는 None): 노드 열 + 동점 → 노드 열 → 동점 → 모델이 쓴 그대로."""
    out = []
    noded = with_nodes(q)
    for label, text in ([('노드 열', noded)] if noded else []) + [('그대로', q)]:
        tie = tie_query(text)
        if tie:
            out.append((label + '+동점', tie[0], tie))
        out.append((label, text, None))
    return out


def _with_ties(columns, rows, tie):
    """LIMIT을 뺀 조회의 행들에서 n번째와 정렬 값이 같은 행까지 → (행들, 더 넣은 수 또는 None). 정렬 값이 없는 행은 뺀다(null이 내림차순 맨 앞에 온다)."""
    n, key = tie[1], tie[2]
    if key not in columns:
        raise KeyError(key)
    rows = [r for r in rows if r[key] is not None and not (isinstance(r[key], list) and None in r[key])]
    if len(rows) <= n:
        return rows, None
    last, keep = rows[n - 1][key], n
    while keep < len(rows) and rows[keep][key] == last:
        keep += 1
    if len(tie) > 3 and keep > tie[3]:
        raise ValueError('첫 정렬 값이 같은 행이 많음')
    return rows[:keep], keep - n


def _result(q, label, columns, rows, summary, tied):
    """실행한 행들을 _run_one의 결과 꼴로. label: 실행한 후보의 이름."""
    from .query_codes import course_result_codes

    shown = [c for c in columns if c != TIE_COL and not c.startswith(NODE_COL)]
    cut = len(rows) > MAX_ROWS
    rows = rows[:MAX_ROWS]
    out = [{k: _plain(record[k]) for k in shown} for record in rows]
    node_ids = []
    for record in rows:
        ids = []
        for k in columns:
            _ids(record[k], ids)
        node_ids.append(list(dict.fromkeys(ids)))
    warnings = sorted(  # 없는 레이블·관계·칸 이름. 결과가 비거나 null일 수 있어 근거로 쓰지 않는다
        {
            (n.get('title') or n.get('code') or '')[:120]
            for n in (summary.notifications or [])
            if 'Unknown' in (n.get('code') or '')
        }
    )
    res = {
        '쿼리': q,
        '결과 수': len(out),
        '열': list(shown),
        '결과': out[:ROW_LIMIT],
        '노드': node_ids[:ROW_LIMIT],
        '실행': label,
    }
    if len(out) > ROW_LIMIT:
        res['잘림'] = '앞 %d행만' % ROW_LIMIT
    if cut:
        res['끊김'] = '%d행에서 끊음(더 있음)' % MAX_ROWS
    if tied:
        res['동점 포함'] = tied
    if re.search(r'\bLIMIT\b', _mask(q), re.I) and not label.endswith('+동점'):
        res['제한'] = '쿼리가 LIMIT으로 행 수를 제한함'
    if warnings:
        res['경고'] = warnings
    codes = course_result_codes(shown, out, cut, warnings)
    if codes:
        res['전체 과목코드'] = codes
    return res


# 칸의 실제 값들을 한 번만 읽는다. 열쇠: (드라이버, 그래프, 레이블[, 칸])
_DOMAIN = {}


def _distinct_values(driver, label, prop):
    """그 칸에 실제로 있는 서로 다른 값들."""
    q = 'MATCH (n:`%s`) WHERE n.`%s` IS NOT NULL RETURN DISTINCT n.`%s` AS v LIMIT 5000' % (label, prop, prop)
    _names, rows, _summary = _exec(driver, q, 5.0)
    return [r['v'] for r in rows]


# 원문의 실기 칸 하나를 단위로 나눈 두 칸(시간 → 실기시수, 주 → 실습기간_주)
SAME_SOURCE = {('과목', '실기시수'): '실습기간_주', ('과목', '실습기간_주'): '실기시수'}
_INT_DOMAIN = {}


def _int_domain(driver, kg=None):
    """(레이블, 칸) → 그 칸의 정수 값 집합(읽지 못하면 None)인 함수."""

    def get(label, prop):
        key = (id(driver), _graph_key(kg), label, prop)
        if key not in _INT_DOMAIN:
            try:
                _INT_DOMAIN[key] = {v for v in _distinct_values(driver, label, prop) if isinstance(v, int)}
            except Exception:
                _INT_DOMAIN[key] = None
        return _INT_DOMAIN[key]

    return get


# 바로 뒤(필요하면 'WITH c[, m]'을 거쳐)에서 'WHERE c.p = m'(또는 m = c.p)으로 거르는 꼴만. 묶은 뒤 스스로 다시 모으는 조회는 그대로 둔다
_EXTREME = re.compile(
    r'\bWITH\s+(\w+)\s*,\s*(min|max)\s*\(\s*\1\.(`?\w+`?)\s*\)\s+AS\s+(\w+)'
    r'(?=\s+(?:WITH\s+\1(?:\s*,\s*\4)?\s+)?WHERE\s+(?:\1\.\3\s*=\s*\4|\4\s*=\s*\1\.\3)(?!\w))',
    re.I,
)


def whole_extreme(query):
    """과목마다 묶여 늘 자기 값이 되는 'WITH c, min(c.p) AS m'을 전체에서 구하게 고친 조회와 고친 수.
    → 'WITH collect(c) AS __all1, min(c.p) AS m UNWIND __all1 AS c WITH c, m'."""
    count = 0

    def replace(m):
        nonlocal count
        count += 1
        var, func, prop, name = m.groups()
        return 'WITH collect(%s) AS __all%d, %s(%s.%s) AS %s UNWIND __all%d AS %s WITH %s, %s' % (
            var,
            count,
            func,
            var,
            prop,
            name,
            count,
            var,
            var,
            name,
        )

    fixed = _EXTREME.sub(replace, str(query or ''))
    return fixed, count


# 조회문에서 실기시수를 보는 꼴: 있음(> 0) · 없음(NULL이거나 0) · NULL인지만
_HAS_LOAD = re.compile(
    r'(?:\b(\w+)\.실기시수\s+IS\s+NOT\s+NULL\s+AND\s+)?\b(\w+)\.실기시수\s*(?:>\s*0|<>\s*0|>=\s*1)(?![\d.])', re.I
)
_NO_LOAD = re.compile(
    r'\(\s*(?:(\w+)\.실기시수\s+IS\s+NULL\s+OR\s+(\w+)\.실기시수\s*=\s*0|(\w+)\.실기시수\s*=\s*0\s+OR\s+(\w+)\.실기시수\s+IS\s+NULL)\s*\)',
    re.I,
)
_LONE_LOAD = re.compile(r'\b(\w+)\.실기시수\s+IS\s+(NOT\s+)?NULL', re.I)
_NO_PRACTICE = '(coalesce(%s.실기시수, 0) = 0 AND coalesce(%s.실습기간_주, 0) = 0)'  # 둘 다 없어야 실습이 없는 것


def with_weeks(query):
    """'실습 있는 과목'(실기시수 > 0)에 실기가 주 단위인 현장실습이 빠지지 않게, 실기시수 조건을 실습기간_주까지 보게 고친 조회와 고쳤는지.
    이미 실습기간_주를 쓴 조회는 그대로 둔다."""
    q = str(query or '')
    cut = re.search(r'\bRETURN\b', q, re.I)
    head, tail = (q[: cut.start()], q[cut.start() :]) if cut else (q, '')
    if '실습기간_주' in head:
        return q, False
    new = _NO_LOAD.sub(lambda m: _NO_PRACTICE % (m[1] or m[3], m[1] or m[3]), head)
    if len(re.findall('실기시수', q)) == 1:  # 실기 칸에 0이 적힌 과목도 값은 있으므로 IS NOT NULL을 '> 0'으로
        new = _LONE_LOAD.sub(lambda m: '%s.실기시수 %s' % (m[1], '> 0' if m[2] else '= 0'), new)
    if new != head and re.search(r'실기시수\s*=\s*0', new) and '실습기간_주' not in new:
        new = re.sub(r'(\w+)\.실기시수\s*=\s*0(?![\d.])', lambda m: _NO_PRACTICE % (m[1], m[1]), new)
    new = _HAS_LOAD.sub(  # coalesce로 적어 NOT 안에서도 참·거짓이 정해지게
        lambda m: '(coalesce(%s.실기시수, 0) > 0 OR coalesce(%s.실습기간_주, 0) > 0)' % (m[2], m[2]), new
    )
    return (new + tail, True) if new != head else (q, False)


def same_source(query, int_domain):
    """'c.실기시수 = 4'의 4가 그 칸 값에 없고 같은 원문 칸에서 나온 다른 칸(SAME_SOURCE) 값에만 있으면 그 칸으로 고친 조회와 [바꾼 것]."""
    q = str(query or '')
    labels = dict(re.findall(r'\((\w+)\s*:\s*`?(\w+)`?', q))
    changes = []

    def replace(m):
        var, prop, n = m.group(1), m.group(2), int(m.group(3))
        label = labels.get(var)
        other = SAME_SOURCE.get((label, prop))
        if not other:
            return m.group(0)
        have, other_have = int_domain(label, prop), int_domain(label, other)
        if have is None or other_have is None or n in have or n not in other_have:
            return m.group(0)
        changes.append({'칸': '%s.%s' % (label, prop), '원래': n, '바꾼 칸': '%s.%s' % (label, other)})
        return '%s.%s = %d' % (var, other, n)

    return re.sub(r'\b(\w+)\.`?(\w+)`?\s*=\s*(\d+)(?![\d.])', replace, q), changes


def _domain(driver, kg=None):
    """(레이블, 칸) → 그 칸의 글자 값 집합(글자 칸이 아니거나 읽지 못하면 None)인 함수."""

    def get(label, prop):
        key = (id(driver), _graph_key(kg), label, prop)
        if key not in _DOMAIN:
            try:
                values = _distinct_values(driver, label, prop)
            except Exception:
                values = []
            _DOMAIN[key] = set(values) if values and all(isinstance(v, str) for v in values) else None
        return _DOMAIN[key]

    return get


def _name_to_course(kg):
    """학생·모델이 쓴 과목 이름 → 그래프의 과목 이름(하나로 정해지지 않으면 None)인 함수."""

    def get(text):
        if kg is None:
            return None
        try:
            from ..understanding.confirmation import resolve_name

            found = resolve_name(kg, text)
        except Exception:
            return None
        if found.get('종류') == '과목' and len(found.get('대상') or []) == 1:
            nid = found['대상'][0]
            node = kg.nodes.get(nid) or kg.nodes.get('C.' + str(nid))
            return (node or {}).get('name')
        return None

    return get


_COLUMNS = {}


def _columns(driver, kg=None):
    """레이블 → {칸: ('one'|'list', 글자 값 집합)}인 함수. 값이 글자이거나 글자 목록인 칸만."""

    def get(label):
        key = (id(driver), _graph_key(kg), label)
        if key not in _COLUMNS:
            out = {}
            for prop, _type in COMMON + props_of(kg, label):
                try:
                    values = _distinct_values(driver, label, prop)
                except Exception:
                    continue
                out.update(column_kind(prop, values))
            _COLUMNS[key] = out
        return _COLUMNS[key]

    return get


def column_kind(prop, vals):
    """한 칸의 값 목록 → {칸: ('one'|'list', 값 집합)}. 글자 칸이 아니면 {}."""
    if vals and all(isinstance(v, str) for v in vals):
        return {prop: ('one', set(vals))}
    if vals and all(isinstance(v, list) and all(isinstance(x, str) for x in v) for v in vals):
        return {prop: ('list', {x for v in vals for x in v})}
    return {}


def run(driver, query, timeout=5.0, kg=None, scope=None):
    """조회문을 고쳐 실행한 결과(_run_fixed)에 '센 과목'과, 조건을 좁혔을 때 달라지는 결과를 더한 것.
    '한 값만 인쇄된 행'은 학년·학기 칸에 그 값 하나만 인쇄된 행으로 본 결과. scope(고른 항목 id들)를 주면 그 가운데 과목 표의 과목만으로 본 '고른 표의 과목만'도."""
    from . import query_members

    query = query_members.sized(query)
    res = _run_fixed(driver, query, timeout, kg)
    members = query_members.find(driver, res, timeout, kg)
    first = res
    query, res = _retry(driver, query, res, timeout, kg, empty=members == [])
    if res is not first:
        members = query_members.find(driver, res, timeout, kg)
    if (
        members == [] and kg is not None and '오류' not in res
    ):  # 조건에 쓴 값이 그 칸에 없어서 센 0은 자료의 사실이 아니다
        lost = _absent_value(query, _columns(driver, kg))
        if lost:
            return {'쿼리': query, '오류': '조건에 쓴 값이 그 칸에 없음 — ' + lost}
    if members is not None:
        res = dict(res, **{query_members.KEY: members})
    if res and '오류' not in res and scope and kg is not None:
        res = _table_scope(driver, res, query, timeout, kg, scope)
    if not res or '오류' in res:
        return res
    return _with_single_printed(driver, res, query, timeout, kg, members)


def _with_single_printed(driver, res, query, timeout, kg, members):
    """학년 칸만·학기 칸만·둘 다 '그 값 하나만 인쇄된 행'으로 좁힌 조회의 결과를 더한 res. 앞 결과와 같은 것은 어느 칸을 좁혔는지만 남긴다."""
    from . import query_members

    seen, different, same = [(res.get('결과'), res.get('노드'))], [], []
    for axes in (('y',), ('t',), ('y', 't')):
        narrowed = single_printed(query, axes)
        if not narrowed:
            continue
        text, name = narrowed
        one = _run_fixed(driver, text, timeout, kg)
        if not one or '오류' in one:
            continue
        key, axis = (one.get('결과'), one.get('노드')), {'축': ''.join(axes), '조건': name}
        if key in seen and seen.index(key) > 0:
            different[seen.index(key) - 1]['좁힌 칸'].append(axis)
        elif key in seen:
            counted = query_members.find(driver, one, timeout, kg) if members else None
            if counted is not None and set(counted) != set(members):  # 합은 같아도(0학점 과목) 센 과목이 다르면 남긴다
                same.append(dict(one, 조건=name, **{'좁힌 칸': [axis], query_members.KEY: counted}))
        else:
            seen.append(key)
            row = dict(one, 조건=name, **{'좁힌 칸': [axis]})
            counted = query_members.find(driver, one, timeout, kg)
            if counted is not None:
                row[query_members.KEY] = counted
            different.append(row)
    if same:
        res = dict(res, **{'값이 같은 좁힌 결과': same})
    return dict(res, **{'한 값만 인쇄된 행': different}) if different else res


def _absent_value(query, columns):
    """x.칸 CONTAINS '값' · x.칸 = '값' · '값' IN x.칸 가운데 그 칸의 어느 값에도 없는 것 하나를 "칸 '값'"으로(없으면 None)."""
    labels = dict(re.findall(r'\((\w+)\s*:\s*`?(\w+)`?', query))
    partly = re.findall(r"\b(\w+)\.`?(\w+)`?\s+(?i:CONTAINS)\s+'([^']+)'", query)
    equal = re.findall(r"\b(\w+)\.`?(\w+)`?\s*=\s*'([^']+)'", query)
    member = [(v, p, x) for x, v, p in re.findall(r"'([^']+)'\s+(?i:IN)\s+(\w+)\.`?(\w+)`?", query)]
    for i, (var, prop, value) in enumerate(partly + equal + member):
        known = (columns(labels[var]) or {}) if var in labels else {}
        if prop not in known:
            continue
        values = known[prop][1]
        there = any(value in x for x in values) if i < len(partly) else value in values
        if not there:
            return "%s '%s'" % (prop, value)
    return None


def _retry(driver, query, res, timeout, kg, empty=False):
    """0행·오류·경고로 끝났거나 센 과목이 하나도 없는(empty) 조회를 query_retry로 고쳐 한 번 더 실행 → (조회문, 결과).
    행이 나오고 오류·경고가 없을 때만 새 결과를 쓴다."""
    from . import query_members, query_retry

    if kg is None or not (query_retry.needed(res) or empty):
        return query, res
    types = lambda label: dict(COMMON + props_of(kg, label)) if label in PROPS else None
    fixed, notes = query_retry.fix(query, kg, types, _columns(driver, kg))
    if not notes:
        return query, res
    again = _run_fixed(driver, fixed, timeout, kg)
    if query_retry.needed(again):
        return query, res
    if empty and not query_members.find(driver, again, timeout, kg):  # 고친 조회도 센 과목이 없으면 그대로
        return query, res
    repaired = again.get('고친 조회') or {}
    repaired = dict(repaired, 다시_조회=notes, 실행한_조회=repaired.get('실행한_조회') or fixed)
    return fixed, dict(again, 쿼리=query, **{'고친 조회': repaired})


TABLE_MAX = 60  # 과목 수가 이보다 많은 묶음(교양 영역 전체 등)은 '표'로 보지 않는다


def table_members(kg, nid):
    """항목 nid가 과목을 행으로 가진 표(권장표·로드맵·수강제한 표 등)면 {과목 id: 그 표에서 그 과목 행의 값(이름·번호 칸 뺌)}. 아니면 {}.
    '포함'·'대상 과목'으로 이어진 과목과, 표의 행에 나온 과목을 모은다."""
    n = kg.nodes.get(nid)
    if not n or n['kind'] == '과목':
        return {}
    out = {t: {} for t in kg.targets(nid, '포함', '대상 과목') if kg.nodes[t]['kind'] == '과목'}
    out.update(_course_rows(kg, nid))
    return out


def _course_rows(kg, nid):
    """항목의 표 행 가운데 학수번호나 하나뿐인 과목 이름으로 과목과 이어지는 것 → [(과목 id, 이름·번호 칸을 뺀 행 값)…]."""
    codes, names = {}, {}
    for c in kg.nodes.values():
        if c['kind'] == '과목':
            if c['attrs'].get('code'):
                codes[c['attrs']['code']] = c['id']
            names.setdefault(c['name'], []).append(c['id'])
    it = evidence_expander.item(kg, nid, True)
    out = []
    for row in (it.get('행') or []) + (it.get('값 행') or []):
        if not isinstance(row, dict):
            continue
        cells = [v for v in row.values() if isinstance(v, str)]
        cid = next((codes[v] for v in cells if v in codes), None)
        cid = cid or next((names[v][0] for v in cells if len(names.get(v, [])) == 1), None)
        if cid:
            own = kg.nodes[cid]['name'], kg.nodes[cid]['attrs'].get('code')
            out.append((cid, {k: v for k, v in row.items() if v not in own}))
    return out


_BASE_COURSE_PROPS = list(PROPS['과목'])  # 정해 둔 과목 칸(그래프의 표에서 오는 칸은 뺌)


def table_rows(kg, nid):
    """항목 nid의 표 행 가운데 과목과 이어지는 행을 모두 {과목 id: [행의 글·수 칸 값, …]}로."""
    n = kg.nodes.get(nid)
    if not n or n['kind'] == '과목':
        return {}
    out = {}
    for cid, row in _course_rows(kg, nid):
        row = {k: v for k, v in row.items() if isinstance(v, (str, int, float)) and not isinstance(v, bool)}
        if row:
            out.setdefault(cid, []).append(row)
    return out


def table_props(kg):
    """과목을 행으로 가진 표(과목 TABLE_MAX개 이하)의 칸을 과목의 Neo4j 칸으로 → {'cols': {칸: (표 id, 원문 칸)}, 'values': {과목 id: {칸: [값]}}, 'props': [(칸, 자료형)]}.
    '권장표에서 3학년에 듣는 과목'을 조회문이 거를 수 있게 한다. 칸 이름은 원문 칸 이름에서 공백·기호를 뺀 것이고, 이미 있는 이름이면 뒤에 _표id를 붙인다."""
    done = getattr(kg, '_h15p_table_props', None)
    if done is not None:
        return done
    used = {c for c, _type in COMMON + _BASE_COURSE_PROPS}
    cols, values, types = {}, {}, {}
    for nid in sorted(kg.nodes):
        if kg.nodes[nid]['kind'] == '과목' or len(table_members(kg, nid)) > TABLE_MAX:
            continue
        rows = table_rows(kg, nid)
        for label in sorted({k for course_rows in rows.values() for r in course_rows for k in r}):
            prop = _id(label).replace('_', '')
            if prop in used:
                prop = '%s_%s' % (prop, _id(nid))
            used.add(prop)
            cols[prop] = (nid, label)
            for cid, course_rows in rows.items():
                cells = [r[label] for r in course_rows if label in r]
                if cells:
                    values.setdefault(cid, {})[prop] = cells
                    types.setdefault(prop, set()).update(type(v) for v in cells)
    props = []
    for prop in cols:
        kinds = types.get(prop, {str})
        props.append((prop, 'INT64[]' if kinds == {int} else 'DOUBLE[]' if kinds <= {int, float} else 'STRING[]'))
        if not kinds <= {int, float}:  # 수와 글자가 섞인 칸은 글자로
            for row in values.values():
                if prop in row:
                    row[prop] = [str(v) for v in row[prop]]
    kg._h15p_table_props = {'cols': cols, 'values': values, 'props': props}
    return kg._h15p_table_props


def props_of(kg, label):
    """그 그래프에서 레이블이 가진 칸 목록: 정해 둔 칸 + (과목이면) 표에서 온 칸."""
    return PROPS.get(label, []) + (table_props(kg)['props'] if label == '과목' and kg is not None else [])


def _graph_key(kg):
    """그래프를 구별하는 값(파일 해시)."""
    return kg.sha256 if kg is not None else None


def _table_scope(driver, res, query, timeout, kg, scope):
    """고른 표마다 조회의 과목 변수를 그 표의 과목으로만 묶어 다시 실행하고, 앞 결과와 다른 것만 '고른 표의 과목만'에 더한 res.
    'MATCH (c:과목) WHERE c.id IN [...] WITH c ' + 원래 조회 꼴로 묶는다. 여러 문장·UNION 조회는 그대로 둔다."""
    masked = _mask(query)
    if ';' in masked.strip().rstrip(';') or re.search(r'\bUNION\b', masked, re.I):
        return res
    course = re.search(r'\((\w+)\s*:\s*`?과목`?\s*[)\{]', query)
    if not course:
        return res
    var, extra, seen = course.group(1), [], [(res.get('결과'), res.get('노드'))]
    for nid in dict.fromkeys(scope or []):
        members = table_members(kg, nid) if nid in kg.nodes else {}
        if not members or len(members) > TABLE_MAX or nid in query:
            continue  # 조회가 이미 그 표에서 출발하면 좁힐 것이 없다
        ids = ', '.join("'%s'" % i for i in sorted(members))
        narrowed = 'MATCH (%s:과목) WHERE %s.id IN [%s] WITH %s ' % (var, var, ids, var) + query.strip().rstrip(';')
        one = _run_fixed(driver, narrowed, timeout, kg)
        if not one or '오류' in one or (one.get('결과'), one.get('노드')) in seen:
            continue
        rows = [r for r in one.get('결과') or [] if isinstance(r, dict)]
        if not one.get('결과') or all(v in (0, None, []) for r in rows for v in r.values()):
            continue  # 좁히니 아무것도 없거나 센 값이 0이면 보이지 않는다
        seen.append((one.get('결과'), one.get('노드')))
        extra.append(dict(one, 표=kg.name(nid), 표_id=nid))
    return dict(res, **{'고른 표의 과목만': extra}) if extra else res


_YEAR_IN = re.compile(r'(?<![\w.])([1-4])\s+IN\s+(\w+)\.`?편성학년`?(?![\w(])')
_TERM_IN = re.compile(r"(['\"])(1학기|2학기|계절학기)\1\s+IN\s+(\w+)\.`?편성학기`?(?![\w(])")


def single_printed(query, axes=('y', 't')):
    """'3 IN c.편성학년'·''1학기' IN c.편성학기' 조건(axes: 'y' 학년·'t' 학기 가운데 바꿀 것)을 '그 칸에 그 값만 인쇄된 행'(c.편성학년 = [3])으로 바꾼 조회와 그 조건 이름.
    원문의 '2.3.4'·'1,2'가 목록으로 실려 있어 IN 조건은 여러 값이 인쇄된 행도 찾는다. 바꿀 조건이 없거나 조건이 AND로만 이어지지 않은 조회(OR·NOT·UNION·여러 문장)면 None."""
    q = str(query or '')
    masked = _mask(q)
    if ';' in masked.strip().rstrip(';') or re.search(r'\b(?:OR|NOT|UNION|XOR)\b', masked, re.I):
        return None
    years, terms = {}, {}  # 변수 → 조건에 건 값들
    if 'y' in axes:
        for n, var in _YEAR_IN.findall(q):
            years.setdefault(var, set()).add(int(n))
    if 't' in axes:
        for _quote, term, var in _TERM_IN.findall(q):
            terms.setdefault(var, set()).add(term)
    if not years and not terms:
        return None
    out = _exact_once(_YEAR_IN, 2, years, '%s.편성학년 = [%s]', str, q)
    out = _exact_once(_TERM_IN, 3, terms, '%s.편성학기 = [%s]', "'%s'".__mod__, out)
    if out == q:
        return None
    names = ['학년 칸에 %s만' % '.'.join(str(x) for x in sorted(s)) for s in years.values()]
    names += ['학기 칸에 %s만' % '·'.join(sorted(s)) for s in terms.values()]
    return out, ', '.join(names) + ' 인쇄된 행'


def _exact_once(pattern, group, wanted, form, literal, q):
    """변수(pattern의 group번째)마다 처음 나온 조건은 '칸 = [모은 값들]'로, 같은 변수의 다음 조건은 true로 바꾼 조회."""
    done = set()

    def replace(m):
        var = m.group(group)
        if var not in wanted:
            return m.group(0)
        if var in done:
            return 'true'
        done.add(var)
        return form % (var, ', '.join(map(literal, sorted(wanted[var]))))

    return pattern.sub(replace, q)


def _run_fixed(driver, query, timeout=5.0, kg=None):
    """조회문을 고쳐 실행한 결과. 고친 내용은 '고친 조회' 칸에 적는다. 여러 문장으로 나뉘면 각각 실행해 합친다."""
    if not (query or '').strip():
        return None
    statements, notes = _fixed_statements(driver, query, kg)
    if not notes:
        return _run_one(driver, query, timeout)
    if len(statements) == 1:
        res = _run_one(driver, statements[0], timeout)
        if res is not None:
            res = dict(res, 쿼리=query, **{'고친 조회': dict(notes, 실행한_조회=statements[0])})
        return res
    parts = [(s, _run_one(driver, s, timeout)) for s in statements]
    ok = [r for _s, r in parts if r and '오류' not in r]
    errors = [{'조회': s, '오류': r['오류']} for s, r in parts if r and '오류' in r]
    notes = dict(notes, 실행한_조회=statements)
    if errors:
        notes['실패한_부분'] = errors
    if not ok:
        return {'쿼리': query, '오류': errors[0]['오류'] if errors else '빈 조회', '고친 조회': notes}
    return _joined(query, ok, notes)


def _fixed_statements(driver, query, kg):
    """고친 문장들과 고친 내용(없으면 빈 dict)."""
    from . import query_repair

    fixed, moved = same_source(query, _int_domain(driver, kg))
    fixed, weeks = with_weeks(fixed)
    statements, notes = query_repair.repair(fixed, _domain(driver, kg), _name_to_course(kg), _columns(driver, kg))
    _whole, grouped = whole_extreme(fixed)
    if grouped:
        statements = [whole_extreme(s)[0] for s in statements]
        notes = dict(notes, **{'최댓값·최솟값': '과목마다 묶던 것을 전체에서 구함(%d곳)' % grouped})
    if moved:
        notes = dict(notes, **{'값 표기 맞춤': list(notes.get('값 표기 맞춤') or []) + moved})
    if weeks:
        notes = dict(notes, **{'실기 칸': '시간 단위와 주 단위(현장실습)를 모두 셈'})
    return statements, notes


def _joined(query, parts, notes):
    """나눠 실행한 결과들을 하나로: 열은 차례대로 합집합, 행은 이어 붙임."""
    columns = list(dict.fromkeys(c for r in parts for c in r['열']))
    rows = [{c: row.get(c) for c in columns} for r in parts for row in r['결과']]
    nodes = [ids for r in parts for ids in r.get('노드') or []]
    res = {
        '쿼리': query,
        '결과 수': sum(r['결과 수'] for r in parts),
        '열': columns,
        '결과': rows[:ROW_LIMIT],
        '노드': nodes[:ROW_LIMIT],
        '실행': '나눠 실행 %d' % len(parts),
        '고친 조회': notes,
    }
    if len(rows) > ROW_LIMIT or any(r.get('잘림') for r in parts):
        res['잘림'] = '앞 %d행만' % ROW_LIMIT
    if any(r.get('끊김') for r in parts):
        res['끊김'] = '나눈 조회 가운데 끊긴 것이 있음'
    if any(r.get('제한') for r in parts):
        res['제한'] = '쿼리가 LIMIT으로 행 수를 제한함'
    warnings = sorted({w for r in parts for w in r.get('경고') or []})
    if warnings:
        res['경고'] = warnings
    codes = [c for r in parts for c in r.get('전체 과목코드') or []]
    if codes:
        res['전체 과목코드'] = list(dict.fromkeys(codes))
    return res


def graph_hash(path):
    """실린 그래프가 지금 것인지 견줄 값. '내용' 칸은 이 파일과 evidence_expander.py의 항목 꼴에도 달려 있어 두 파일도 넣는다."""
    return hashlib.sha256(
        Path(path).read_bytes() + Path(__file__).read_bytes() + (HERE / 'evidence_expander.py').read_bytes()
    ).hexdigest()[:16]
