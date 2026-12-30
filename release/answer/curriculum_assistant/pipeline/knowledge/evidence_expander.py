"""고른 항목에서 지식그래프의 연결을 따라 근거를 모으고, 조회 결과를 작성 모델이 읽는 꼴로 바꾼다(모델 호출 없음). stages/gather.py가 부른다.

  expand            고르기 결과 → 근거 항목·관계·계산·연도 범위
  query_view        조회 결과(neo4j_store.run) → 작성 입력의 '그래프 조회' 칸
  named_table_rows  질문이 이름을 댄 표의 행을 근거에 더한다

어느 연결을 따라갈지는 노드 종류별 표 RULES 하나로 정한다.
  FULL = 그 항목도 자기 규칙으로 다시 펼친다(깊이 MAX_DEPTH까지)
  ITEM = 항목과 값만 넣고 더 펼치지 않는다
  ROWS = 과목은 따로 항목을 만들지 않고 부모 항목 안에 한 줄 표로 넣는다"""

import json
import re
from dataclasses import dataclass

from ..rules import course_rules
from .year_ranges import AXES, bounds, overlap, show, uncovered
from . import table_groups

MAX_DEPTH = 2
FULL, ITEM, ROWS = 'FULL', 'ITEM', 'ROWS'
RULES = {
    '요건 묶음': [('out', ('포함',), FULL)],
    '전공유형': [('out', ('요건', '권장(필수 아님)'), ITEM), ('out', ('해당 계열',), ITEM)],
    '영역': [
        ('out', ('요건', '필수 이수', '세부 규정', '구성'), FULL),
        ('in', ('면제', '제외', '대신 적용'), ITEM),
        ('out', ('채울 수 있음',), ITEM),
    ],
    '요건': [
        ('out', ('세부 규정', '상한 초과 처리', '합계'), FULL),
        ('in', ('합계',), ITEM),
        ('in', ('면제', '제외', '대신 적용', '유지'), ITEM),
    ],
    '과목 묶음': [
        ('out', ('포함',), ROWS),
        ('out', ('세부 규정',), FULL),
        ('in', ('대안', '면제', '표시'), FULL),
        ('in', ('필수 이수', '권장(필수 아님)'), ITEM),
    ],
    '규정': [
        ('out', ('조건', '함께 적용'), FULL),
        ('out', ('면제', '제외', '대신 적용', '유지', '대안', '적용 대상', '예외 적용 대상'), ITEM),
        ('out', ('대상 과목', '선택 가능'), ROWS),
        ('in', ('세부 규정', '상한 초과 처리', '함께 적용'), ITEM),
        ('out', ('같은 주제',), ITEM),
        ('in', ('같은 주제',), ITEM),
        ('out', ('색인',), ITEM),
        ('out', ('세부 항목',), ITEM),
    ],
    '경과조치 항목': [('in', ('세부 항목',), ITEM)],
    '학생 유형': [
        ('in', ('적용 대상', '예외 적용 대상'), FULL),
        ('out', ('조건부 선택 가능', '유학생 대상 표시'), ROWS),
        ('in', ('해당 계열',), ITEM),
    ],
    '과목': [
        ('out', ('속함', '채울 수 있음'), ITEM),
        ('in', ('포함',), ITEM),
        ('in', ('대상 과목', '선택 가능'), FULL),
        ('in', ('표시', '표기 확인'), ITEM),
        ('in', ('조건부 선택 가능', '유학생 대상 표시'), ITEM),
    ],
    '설명': [('in', ('표시',), ITEM), ('out', ('표기 확인',), ROWS), ('out', ('색인',), FULL)],
    '표시 기호': [('out', ('표시',), ROWS)],
    '조건': [('in', ('조건',), ITEM)],
}
SAME_LEVEL = {'필수 이수'}
# 과목을 펼칠 때 그 과목이 속한 영역·들어 있는 묶음·붙은 표시 기호의 '세부 규정'도 함께 넣는다(전공필수 대체 불가 등. 규정 항목만, 더 펼치지 않음).
# '채울 수 있음'(졸업 잔여학점 등)은 거의 모든 과목에 붙어 있어 넣지 않는다.
COURSE_PARENT = [('out', ('속함',)), ('in', ('포함', '표시'))]
LIST_ROW_LIMIT = 60  # 영역의 과목을 표로 그대로 넣는 최대 줄 수
NAME_LIST_LIMIT = 300  # 그보다 긴 목록은 과목명(학수번호)만 이만큼까지 넣는다
REL_TEXT = {
    '채울 수 있음': '채울 수 있음(앞의 과목 학점이 뒤 항목에 들어갈 수 있음)',
    '합계': '합계(앞이 뒤의 합계에 들어감)',
    '구성': '구성(뒤가 앞의 하위 영역)',
    '포함': '포함(뒤가 앞에 들어 있음)',
}
TABLE_NAMES = {
    '포함': '포함 과목',
    '대상 과목': '대상 과목',
    '선택 가능': '선택 가능 과목',
    '조건부 선택 가능': '조건부 선택 가능 과목',
    '유학생 대상 표시': '유학생 대상 표시 과목',
    '표시': '표시된 과목',
    '표기 확인': '표기 확인 과목',
}
# 과목 한 줄의 칸: (과목 attrs 키, 원천 속성 ID). 작성 모델에 보일 칸 이름은 그래프의 원문 칸 머리(kg.column_names)를 쓴다.
COURSE_FIELDS = [
    ('code', 'COURSE_CODE'),
    ('credits', 'CATALOG_CREDITS'),
    ('classification', 'CLASSIFICATION_SOURCE'),
    ('year', 'PLANNED_YEAR'),
    ('term', 'PLANNED_TERM'),
    ('area', 'GENERAL_AREA'),
]
ROW_PIDS = {
    'COURSE_CODE',
    'COURSE_NAME',
    'PLANNED_YEAR',
    'PLANNED_TERM',
    'CLASSIFICATION_SOURCE',
    'CATALOG_CREDITS',
    'GENERAL_AREA',
}  # 과목 한 줄에 이미 있는 칸(항목 값에 다시 넣지 않음)
SKIP_ATTRS = {
    'aliases',
    'slot',
    'role',
    'cap_area',
    'admission_before',
    'admission_year',
    'name_printed',
    'part',
    'page',
    'code',
    'english',
    'credits',
    'classification',
    'year',
    'term',
    'area',
    'related_department',
    'marks',
    'conditions',
    'table_id',
    'roadmap',
    'standalone',
    'settled',
    'open',
    'menu_hint',
    'outside_scope',
}  # standalone = 그래프 연결 검사용 표시(모델에 주지 않음)


ATTR_LABELS = {
    'value': '기준값',
    'unit': '단위',
    'op': '기준 방식',
    'open': '원문이 정하지 않은 부분',
    'choose': '골라야 하는 과목 수',
    'options': '선택 항목',
    'year_from': '교육과정 적용연도 시작',
    'year_to': '교육과정 적용연도 끝',
    'parenthesized_meaning': '괄호 안 학점의 뜻',
    'effect': '효과',
    'values': '원문 값',
    'clause_range': '경과조치 묶음의 교육과정 적용연도 범위',
    'superseded': '원문 표현 정정',
    'note': '참고',
    'notation': '편성 표기 풀이',
    'basis': '만든 근거',
}
DROP_ATTRS = {'compute'}
UNITS = {'HOUR': '시간', 'WEEK': '주', 'CREDIT': '학점', 'COUNT': '회'}


def _val(v):
    """원문 값을 읽는 글로: 양과 단위는 '15주', 괄호가 든 학점은 '57(35)', 칸 이름은 한국어로."""
    if isinstance(v, dict):
        if set(v) == {'amount', 'unit'}:
            return '%s%s' % (v['amount'], UNITS.get(v['unit'], v['unit']))
        if set(v) == {'first', 'parenthesized'}:
            return '%s(%s)' % (v['first'], v['parenthesized'])
        return {ATTR_LABELS.get(k, k): _val(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_val(x) for x in v]
    return v


def _clip(s, n=400):
    """공백을 하나로 줄이고 n자에서 자른 글."""
    s = re.sub(r'\s+', ' ', str(s)).strip()
    return s if len(s) <= n else s[:n] + '…'


ROW_FACTS = ('THEORY_LOAD', 'PRACTICAL_LOAD')  # 과목 한 줄에도 넣는 원문 값(이론·실기)의 원천 속성 ID


def course_row(kg, cid):
    """과목 한 줄: 과목명, 학수번호, 학점, 이수구분, 편성 학년·학기, 영역, 영문명, 이론·실기, 표시 기호."""
    a = kg.nodes[cid]['attrs']
    col = kg.column_names(cid)
    row = {'과목명': kg.nodes[cid]['name'], **{col[p]: a[k] for k, p in COURSE_FIELDS if a.get(k) not in (None, '')}}
    if a.get('english'):
        row[col['ENGLISH_NAME']] = a['english']
    for f in kg.nodes[cid]['facts']:
        if f['source'].get('property_id') in ROW_FACTS and not f.get('cited') and f['value'] is not None:
            row[f['label']] = _val(f['value'])
    if a.get('marks'):
        row['표시'] = ''.join(a['marks'])
    if a.get('related_department'):
        row['관련학과 칸'] = a['related_department']
    return row


# 조회가 돌려준 칸 가운데 과목 한 줄(course_row)에 같은 값이 이미 있는 것 — 같은 값을 두 가지 표기로 주지 않는다.
# '표시'는 넣지 않는다: 과목 한 줄의 표시는 과목명 끝 인쇄 기호(※)뿐이고 로드맵의 * 표시는 조회 쪽 값에만 있다.
ROW_COVERS = {
    'id',
    '이름',
    '학수번호',
    '학점',
    '이수구분',
    '편성학년',
    '편성학기',
    '편성표기',
    '영역',
    '이론시수',
    '실기시수',
    '실습기간_주',
    '영문명',
    '관련학과',
    '내용',
    '출처',
}
FULL_ITEMS_MAX = 5  # 조회가 찾은 과목 아닌 항목이 이 수 이하이면 항목의 표·원문까지 넣는다(넘으면 항목·값만)
_AGG_ONLY = re.compile(r'count\s*\(', re.I)  # 개수 집계만 본다(sum·min 등은 아님)


def aggregate_only(q):
    """마지막 RETURN의 열이 모두 개수 집계 하나(count(c)·count(DISTINCT c) AS n)인 조회인가 — 결과는 늘 한 행이라
    '결과 수: 1'(행 수)이 개수로 읽힌다. UNION·여러 문장·식 섞인 열은 아니라고 본다."""
    from .neo4j_store import _mask

    masked = _mask(str(q or '')).strip().rstrip(';')
    if ';' in masked or re.search(r'\bUNION\b', masked, re.I):
        return False
    returns = list(re.finditer(r'\bRETURN\b', masked, re.I))
    if not returns:
        return False
    body = re.split(r'\b(?:ORDER\s+BY|SKIP|LIMIT)\b', masked[returns[-1].end() :], flags=re.I)[0]
    body = re.sub(r'^\s*DISTINCT\b', '', body, flags=re.I)
    return all(map(_counts_only, _split_columns(body)))


def _split_columns(body):
    """RETURN 뒤의 글을 괄호 밖 쉼표에서 나눈 열들."""
    columns, depth, current = [], 0, ''
    for ch in body:
        depth += (ch in '([{') - (ch in ')]}')
        if ch == ',' and depth == 0:
            columns.append(current)
            current = ''
        else:
            current += ch
    return [*columns, current]


def _counts_only(column):
    """열 하나가 count(…) 하나뿐인가. count(a) + count(b) 같은 식은 아니다."""
    text = re.sub(r'\s+AS\s+\S+\s*$', '', column.strip(), flags=re.I).strip()
    call = _AGG_ONLY.match(text)
    if not call:
        return False
    depth = 0
    for k in range(call.end() - 1, len(text)):
        depth += (text[k] == '(') - (text[k] == ')')
        if depth == 0:
            break
    return k == len(text) - 1


def _row_nodes(kg, row, ids):
    """결과 한 행이 가리키는 노드들과 그 노드를 가리킨 열들. 돌려준 노드(ids, id가 든 값) + 값이 노드 id·학수번호·과목명과 같은 열 + 이름 열의 값이 항목 이름과 같은 열."""
    if not hasattr(kg, '_name_index'):
        kg._name_index = {n['name']: n['id'] for n in kg.nodes.values()}  # 이름은 그래프에서 겹치지 않는다
    found, used = [i for i in ids if i in kg.nodes], set()
    for k, v in row.items():
        if isinstance(v, dict) and isinstance(v.get('id'), str) and v['id'] in kg.nodes:
            found.append(v['id'])
            used.add(k)
            continue
        if not isinstance(v, str):
            continue
        nid = v if v in kg.nodes else kg.courses[v]['id'] if v in kg.courses else None
        if nid is None:
            named = kg._name_index.get(v)
            if named and (kg.nodes[named]['kind'] == '과목' or k.split('.')[-1] == '이름'):
                nid = named
        if nid:
            found.append(nid)
            used.add(k)
    return list(dict.fromkeys(found)), used


def _show(kg, v):
    """조회가 돌려준 값을 작성 모델이 읽는 꼴로: 노드(collect(c)·경로 안의 노드)는 이름으로, 과목은 이름(학수번호)로."""
    if isinstance(v, dict):
        if isinstance(v.get('id'), str) and v['id'] in kg.nodes:
            n = kg.nodes[v['id']]
            return '%s(%s)' % (n['name'], n['attrs']['code']) if n['kind'] == '과목' else n['name']
        return {k: _show(kg, x) for k, x in v.items()}
    if isinstance(v, list):
        return [_show(kg, x) for x in v]
    return v


# 끔: 빈 칸 알림을 보면 표에 값이 있는데도 답이 '확인할 수 없다'로 흐려진다
SHOW_EMPTY_COLUMNS = False


# 질문이 칸 이름 뒤에 값을 적었으면('학년 칸이 4, 학기 칸이 2', '개설학년 4') 그 칸에 그 값만 인쇄된 행을 물은 것이다. '4학년 2학기'처럼 값이 앞이면 아니다
_NAMED_COL = {
    k: re.compile(
        r'%s(?!도|제|별)\s*(?:칸|란|열)?\s*(?:이|은|는|에|을|를|:|=)?\s*(?:딱|정확히|오직)?\s*[‘\'"“]?\s*(%s(?:\s*[.,·]\s*%s)*)%s\s*[’\'"”]?(?![0-9]|\s*[.,·~\-/]\s*[0-9]|\s*(?:학년|학기|학점|과목|개|명|번|회|월|주|시|이상|이하|부터|까지))'
        % (w, d, d, u)
    )
    for k, w, d, u in (('y', '학년', '[1-4]', ''), ('t', '학기', '[12]', '(?:학기)?'))
}


_EXACT_TERM = re.compile(
    r'(?:정확히|딱)\s*([1-4])\s*학년\s*([12])\s*학기|(?<![0-9,~\-])([1-4])\s*학년\s*([12])\s*학기\s*(?:로만|에만\s*(?:열|개설|편성|배정|배치)|(?:이?라고)?만\s*(?:적힌|찍힌|인쇄|표기))'
)


def asked_printed(res, asked):
    """질문이 학년·학기 칸의 값을 짚었을 때, 조회 결과 가운데 그 칸을 좁힌 것 → (그 결과, 그 조건 이름) 또는 None."""
    wanted = {}
    for key, pattern in _NAMED_COL.items():
        m = pattern.search(str(asked or ''))
        if m:
            wanted[key] = set(re.findall(r'[1-4]', m.group(1)))
    if not wanted:
        m = _EXACT_TERM.search(str(asked or ''))
        if m:
            wanted = {'y': {m.group(1) or m.group(3)}, 't': {m.group(2) or m.group(4)}}
    if not wanted:
        return None
    hits = []
    for narrowed in (res.get('한 값만 인쇄된 행') or []) + (res.get('값이 같은 좁힌 결과') or []):
        for a in narrowed.get('좁힌 칸') or []:
            has = {
                ('y' if part.startswith('학년') else 't'): set(re.findall(r'[1-4]', part))
                for part in a['조건'].split(', ')
            }
            if has and all(wanted.get(k) == v for k, v in has.items()):
                hits.append((len(has), narrowed, a['조건']))
    return max(hits, key=lambda h: h[0])[1:] if hits else None


def query_view(kg, sel, res, full=True, year_scope=None, in_evidence=None, asked=None):
    """조회 결과(neo4j_store.run) → 작성 모델에 주는 꼴. 행이 가리키는 과목은 과목 한 줄(course_row)로, 과목 아닌 항목은 이름으로 적고 항목 자체는 '찾은 항목'에 한 번씩 둔다.
    조회가 조건·정렬에 쓴 과목 칸 가운데 과목 한 줄에 없는 값(주전공능력·로드맵·표시 등)도 보인다. 세거나 합친 값은 돌려준 그대로.
    full=False: 입력 한도를 넘을 때 쓰는 짧은 꼴 — 과목명·학수번호와 조회가 돌려준 값만, 찾은 항목은 이름·종류만."""
    hit = asked_printed(res, asked) if asked else None
    if hit:
        return _printed_view(kg, sel, res, hit, full, year_scope, in_evidence)
    q, moved = _ran_query(res)
    tables = _chosen_tables(kg, sel)
    course = lambda cid: _query_course(kg, cid, q, full, tables)
    result, others = _query_rows(kg, res, course, full)
    view = {'조회한 것': sel.get('cypher_meaning') or sel.get('cypher') or q, '결과 수': res['결과 수'], '결과': result}
    note = _other_table_note(kg, sel, q)
    if note:
        view['조회한 칸'] = note
    view.update(_counted_courses(kg, sel, res, q, course, full))
    if moved:
        view['실제 조회에서 바꾼 조건'] = _moved_conditions(moved)
    view.update(_narrowed_views(kg, sel, res))
    if SHOW_EMPTY_COLUMNS:
        empty = _empty_columns(kg, tables, q)
        if empty:
            view['고른 표와 조회 칸'] = empty
    if aggregate_only(res['쿼리']):
        view.pop('결과 수')  # 개수만 돌려준 한 행의 '결과 수: 1'을 개수로 읽지 않게
    if others:
        view['찾은 항목'] = _found_items(kg, others, set(in_evidence or ()), full)
    if res.get('동점 포함'):
        view['같은 값 포함'] = '정렬 값이 같은 것 %d개를 함께 넣음' % res['동점 포함']
    limits = [res[k] for k in ('제한', '잘림', '끊김') if res.get(k)]
    if limits:
        view['일부만'] = ' / '.join(limits)  # 조건에 맞는 것 전부가 아님
    if year_scope:
        view['연도 범위'] = year_scope
    from . import applicable_years

    log = applicable_years.mark_periods(kg, sel, view)
    if log and isinstance(sel, dict) and full:
        sel.setdefault('scope_select', []).extend(log)
    return view


def _printed_view(kg, sel, res, hit, full, year_scope, in_evidence):
    """질문이 칸 값을 짚은 조회: 그 값만 인쇄된 행이 '결과', 여러 값이 인쇄된 행까지 넣은 결과는 참고 칸."""
    narrowed, name = hit
    kept = {k: v for k, v in narrowed.items() if k not in ('조건', '좁힌 칸')}
    view = query_view(kg, sel, dict(kept, 쿼리=res['쿼리']), full=full, year_scope=year_scope, in_evidence=in_evidence)
    others = ('한 값만 인쇄된 행', '고른 표의 과목만', '값이 같은 좁힌 결과')
    wide = query_view(kg, sel, {k: v for k, v in res.items() if k not in others}, full=False)
    view['결과의 학년·학기 칸'] = name + '(질문이 말한 칸 값)'
    view['여러 값이 인쇄된 칸(학년 2.3.4, 학기 1,2 등)까지 넣으면'] = {
        k: wide[k] for k in ('결과 수', '결과') if k in wide
    }
    return view


def _ran_query(res):
    """(쓴 칸을 찾아볼 조회문, 조회 고치기가 칸을 옮긴 기록들). 칸을 옮겼으면 실제로 실행한 조회문도 이어 붙인다."""
    q = res['쿼리']
    fixed = res.get('고친 조회') or {}
    moved = [x for x in fixed.get('값 표기 맞춤') or [] if isinstance(x, dict) and x.get('바꾼 칸')]
    if moved:
        ran = fixed.get('실행한_조회')
        q = q + '\n' + ('\n'.join(ran) if isinstance(ran, list) else str(ran or ''))
    return q, moved


def _chosen_tables(kg, sel):
    """고른 항목 가운데 과목을 행으로 가진 표(권장표·로드맵·수강제한 표 등) → {표 ID: {과목 ID: 행 값}}."""
    from . import neo4j_store

    out = {}
    for nid in dict.fromkeys(sel.get('nodes') or []):
        members = neo4j_store.table_members(kg, nid) if nid in kg.nodes else None
        if members and len(members) <= neo4j_store.TABLE_MAX:
            out[nid] = members
    return out


def _column(key):
    """'c.학점' 같은 열 이름에서 앞의 변수 이름을 뗀 칸 이름."""
    head, dot, rest = key.partition('.')
    return rest if dot and head.isidentifier() else key


def _single(v):
    """값이 하나뿐인 목록이면 그 값."""
    return v[0] if isinstance(v, list) and len(v) == 1 else v


def _query_course(kg, cid, q, full, tables):
    """조회 결과의 과목 한 줄 + 조회가 쓴 칸의 값 + 고른 표에서 그 과목의 행."""
    from . import neo4j_store

    if full:
        row = course_row(kg, cid)
    else:
        row = {'과목명': kg.nodes[cid]['name'], '학수번호': kg.nodes[cid]['attrs']['code']}
    for name, v in neo4j_store.course_props(kg, kg.nodes[cid]).items():
        if name in ROW_COVERS or v in (None, [], ''):
            continue
        if not re.search(r'\.' + re.escape(name) + r'(?![0-9A-Za-z_가-힣])', q):
            continue
        key = name
        if name in row and row[name] != _single(v) and name in kg.column_names(cid).values():
            # 원문 칸 머리와 조회 칸이 글자는 같고 뜻이 다르면(교양 표 '구분' = 균형교양, 조회 칸 '구분' = 교양·전공) 덮어쓰지 않고 조회문에 쓴 그대로(c.구분) 적는다
            m = re.search(r'[A-Za-z_가-힣][0-9A-Za-z_가-힣]*\.' + re.escape(name) + r'(?![0-9A-Za-z_가-힣])', q)
            key = m.group(0) if m else '.' + name
        row[key] = _single(v)
    in_tables = [dict({'표': kg.name(nid)}, **rows[cid]) for nid, rows in tables.items() if rows.get(cid)]
    if in_tables:
        row['고른 표에서 이 과목의 행'] = in_tables
    return row


def _query_rows(kg, res, course, full):
    """결과의 행마다 읽는 꼴로 바꾼 것과, 행이 가리킨 과목 아닌 항목들. course: 과목 ID → 과목 한 줄."""
    out, others = [], []
    for row, ids in zip(res['결과'], res.get('노드') or [[] for _ in res['결과']]):
        nodes, used = _row_nodes(kg, row, ids)
        courses = [n for n in nodes if kg.nodes[n]['kind'] == '과목']
        items = [n for n in nodes if kg.nodes[n]['kind'] != '과목']
        one = len(courses) == 1
        shown = {}
        if one:
            shown.update(course(courses[0]))
        elif courses:
            shown['과목'] = [course(c) for c in courses]
        if items:
            shown['항목'] = [kg.name(n) for n in items]
            others += items
        for k, v in row.items():
            name = _column(k)
            if k in used or (one and full and '.' in k and name in ROW_COVERS):
                continue  # 과목 한 줄에 이미 있는 값
            if name in shown:
                if shown[name] == _single(v):
                    continue
                name = k
            if name not in shown:
                shown[name] = _show(kg, v)
        out.append(shown)
    return out, list(dict.fromkeys(others))


def _other_table_note(kg, sel, q):
    """질문은 더한 PDF의 다른 표(로드맵 등)를 말했는데 조회는 과목 편성표의 칸을 본 때, 무엇을 보았는지 알리는 글. 아니면 None."""
    common = ('교육과정', '교과목', '과목', '전공', '학과', '학점', '학년', '학기')
    question = str(sel.get('question_resolved') or '')
    tables = []
    for nid in dict.fromkeys(sel.get('nodes') or []):
        n = kg.nodes.get(nid)
        if not n or not n['attrs'].get('menu_hint') or '편성표' in n['name']:
            continue
        if any(w in question for w in re.findall(r'[가-힣A-Za-z]{2,}', n['name']) if w not in common):
            tables.append(n['name'])
    columns = list(dict.fromkeys(re.findall(r'(?<![\w가-힣])[A-Za-z_]\w*\.`?([가-힣][\w가-힣]*)', q)))
    if not tables or not columns:
        return None
    return '과목 편성표의 %s 칸 — 질문이 말한 표(%s)를 본 것이 아님. 그 표의 값은 근거의 그 항목에 있음' % (
        '·'.join(columns),
        ', '.join(tables),
    )


def _counted_courses(kg, sel, res, q, course, full):
    """센 값·합에 든 과목들. 조건에 맞는 과목이 없으면 고른 묶음의 과목마다 조회에 쓴 칸의 값. 조건이 질문과 맞는지 작성 모델이 볼 수 있게 준다."""
    from . import query_members

    members = res.get(query_members.KEY)
    if members:
        detailed = full and len(members) <= query_members.FULL
        rows = [course(c) for c in members] if detailed else query_members.rows(kg, members, q)
        return {'결과 값에 든 과목 수': len(members), '결과 값에 든 과목': rows}
    if full and (members == [] or not res['결과 수']):
        rows = query_members.chosen_columns(kg, sel, q)
        if rows:
            return {'고른 묶음의 과목과 조회에 쓴 칸의 값': rows}
    return {}


def _moved_conditions(moved):
    """고르기 모델이 쓴 칸과 실제로 찾은 칸이 다른 조건들."""
    rows = (
        (
            ('고르기 조회의 칸', x['칸'].split('.', 1)[-1]),
            ('값', x.get('원래')),
            ('실제로 찾은 칸', x['바꾼 칸'].split('.', 1)[-1]),
            ('까닭', '그 값이 고르기 조회의 칸에는 없고 실제로 찾은 칸에 있음'),
        )
        for x in moved
    )
    return [dict(row) for row in dict.fromkeys(rows)]


def _narrowed_views(kg, sel, res):
    """'결과'와 다르게 나온, 조건을 좁힌 결과들: 칸에 그 값 하나만 인쇄된 행만, 고른 표의 과목만. 어느 쪽이 질문 뜻인지는 작성 모델이 정한다."""

    def views(key, results):
        """결과마다 {key: 좁힌 조건·표 이름, 결과 수, 결과}."""
        out = []
        for one in results:
            short = query_view(kg, sel, one, full=False)
            out.append(dict({key: one[key]}, **{k: short[k] for k in ('결과 수', '결과') if k in short}))
        return out

    out = {}
    if res.get('한 값만 인쇄된 행'):
        out['결과의 학년·학기 칸'] = '여러 값이 인쇄된 칸(학년 2.3.4, 학기 1,2 등)도 그 값을 포함하면 넣음'
        out['칸에 그 값 하나만 인쇄된 행만 볼 때'] = views('조건', res['한 값만 인쇄된 행'])
    if res.get('고른 표의 과목만'):
        out['고른 표에 있는 과목만 볼 때'] = views('표', res['고른 표의 과목만'])
    return out


def _empty_columns(kg, tables, q):
    """조회가 쓴 칸 가운데 고른 표의 과목 모두가 비어 있는 칸(그 칸으로는 이 표의 과목을 거를 수 없음)."""
    from . import neo4j_store

    out = []
    for nid, members in tables.items():
        used = [
            p
            for p in neo4j_store.course_props(kg, kg.nodes[next(iter(members))])
            if re.search(r'\.`?' + re.escape(p) + r'`?(?![0-9A-Za-z_가-힣])', q)
        ]
        values = [neo4j_store.course_props(kg, kg.nodes[c]) for c in members]
        columns = [p for p in used if all(v.get(p) in (None, [], '') for v in values)]
        if columns:
            out.append({'표': kg.name(nid), '이 표의 과목 모두 값이 비어 있는 조회 칸': columns})
    return out


def _found_items(kg, found, have, full):
    """조회가 찾은 과목 아닌 항목들. 펼친 근거에 이미 있는 것(have: 항목 이름들)은 이름·종류와 '근거에 있음'만 적는다."""
    out = []
    for n in found:
        name, kind = kg.name(n), kg.nodes[n]['kind']
        if name in have:
            out.append({'항목': name, '종류': kind, '근거에 있음': True})
        elif full:
            out.append(item(kg, n, len(found) <= FULL_ITEMS_MAX))
        elif kg.applies(n):
            out.append({'항목': name, '종류': kind})
        else:
            scope = '%s 학생에게 적용되지 않음' % kg.curriculum['짧은 이름']
            out.append({'항목': oos_text(name), '종류': kind, '범위': scope})
    return out


def sources(n):
    """항목의 출처들: 'PDF 19쪽', 관리자가 올린 PDF는 문서 이름과 쪽, '학사담당자 답변 20~25줄'."""
    out = []
    for f in n['facts']:
        s = f['source']
        if s.get('document') == 'PDF':
            out.append('%s %s쪽' % (s.get('document_label') or 'PDF', s['page']))
        elif s.get('document') == 'REQUIREMENTS':
            out.append('PDF %s쪽 (등록 요건)' % '~'.join(map(str, s.get('pages') or [])))
    out += ['PDF %s쪽' % r['page'] for r in n.get('member_rows') or [] if r.get('page')]
    out += ['학사담당자 답변 %d~%d줄' % tuple(q['lines']) for q in n['staff_quotes']]
    return list(dict.fromkeys(out))


def fact_values(n, vals):
    """원문 값을 이름별로 vals에 넣는다. 같은 이름에 다른 값이 여럿이면(권장 3과목의 학수번호·권장 이수학기 등) 원문 행별 표로 돌려준다."""
    facts = [f for f in n['facts'] if f['status'] != 'REGISTERED']
    distinct = {}
    for f in facts:
        distinct.setdefault(f['label'], set()).add(json.dumps(f['value'], ensure_ascii=False, sort_keys=True))
    rows = {}
    for f in facts:
        if len(distinct[f['label']]) == 1:
            vals.setdefault(f['label'], _val(f['value']))
        else:
            rows.setdefault(f['source'].get('subject_id') or f['label'], {}).setdefault(f['label'], _val(f['value']))
    return list(rows.values())


_SRC_TAG = re.compile(
    r'\s*\((?:p\d+|L\d+|사용자 확인|프로그램 계산)[^)]*\)'
)  # 글 끝의 출처 표기. 지금은 쓰는 곳이 없다
CLAIMS = '원문이 정한 것'
OPEN_KEY = '원문이 정하지 않은 것'
OPEN_RES = '원문이 정하지 않음'
OPEN_VALUE = '원문이 정하지 않음'
_SRC_NAME = {'PDF': '원문', '학사담당자': '학사담당자 확인', '사용자 확인': '사용자 확인', '계산': '프로그램 계산'}


def claim_row(kg, c):
    """주장 하나를 작성 입력 칸으로 — {관계(: 무엇): 값(단위·비교 포함)}, 양상·조건·계산, 근거(원문 PDF가 아닐 때만 — 쪽수는 항목의 '출처' 칸)."""
    v = c.get('값')
    if c['해결'] != '정함':
        v = OPEN_VALUE
    elif isinstance(v, bool):  # 관계마다 뜻이 드러나는 말로
        yes, no = (kg.ontology.get('참거짓 표기', {}).get(c['관계']) or ['예', '아니오'])[:2]
        v = yes if v else no
    elif isinstance(v, str) and v in kg.nodes:
        v = kg.name(v)
    elif isinstance(v, list):
        v = [kg.name(x) if isinstance(x, str) and x in kg.nodes else x for x in v]
    elif isinstance(v, (int, float)):
        v = ('%s%s' % (v, c.get('단위') or '')) + (' ' + c['비교'] if c.get('비교') and c['비교'] != '같음' else '')
    r = {(c['관계'] + ': ' + c['세부']) if c.get('세부') else c['관계']: v}
    if c.get('양상'):
        r['양상'] = c['양상']
    if c.get('조건'):
        r['조건'] = [kg.name(t) for t in c['조건']]
    if c.get('유도'):
        r['계산'] = c['유도']
    other = list(dict.fromkeys(_SRC_NAME[s[0]] for s in c['근거'] if s[0] != 'PDF'))
    if other:
        r['근거'] = other
    return r


def claim_line(r):
    """주장 칸을 한 줄 글로 — '관계: 무엇 — 값 (양상) [조건: …] [계산: …] [근거: …]'. 칸·값을 그대로 늘어놓을 뿐 문장을 지어내지 않는다."""
    (k, v), *rest = list(r.items())
    s = '%s — %s' % (k, ', '.join(map(str, v)) if isinstance(v, list) else v)
    o = dict(rest)
    if o.get('양상'):
        s += ' (%s)' % o['양상']
    if o.get('조건'):
        s += ' [조건: %s]' % ', '.join(o['조건'])
    if o.get('계산'):
        s += ' [계산: %s]' % o['계산']
    if o.get('근거'):
        s += ' [근거: %s]' % ', '.join(o['근거'])
    return s


STUDENT_COND_KINDS = {'학생 유형', '조건'}  # 학생이 밝히는 조건인 노드 종류(전공유형·영역은 이 챗봇의 범위·대상 자체)
MINE = '이 학생의 조건'
MINE_YES = '해당 (사용자 글에서 밝힘)'
MINE_NO = '사용자가 밝히지 않음'
MINE_PART = '일부만 사용자 글에서 밝힘'


def student_nodes(kg, sel):
    """사용자 글로 확인된 이 학생의 조건 노드들: 학생 유형·계열 칸, 값이 든 조건 칸의 조건 표(영어 시험 → 영어 이수면제 조건), 입학연도로 정한 학생 유형(이전 학번·2026학번)."""
    slots = (sel or {}).get('slots') or {}
    out = [slots[k] for k in ('student_type', 'field') if isinstance(slots.get(k), str) and slots[k] in kg.nodes]
    out += [t for k, t in kg.slot_tables.items() if slots.get(k)]
    conf = next(iter((sel or {}).get('confirmed') or []), None)
    for role in ('prior_students', 'current_students'):
        node = kg.by_role(role)
        if conf and node and str(conf.get('규칙', '')).startswith(kg.name(node) + '의 '):
            out.append(node)
    return set(out)


def _mine(kg, condition, student):
    """조건 묶음(조건 노드 ID 튜플)이 이 학생의 조건인지 알리는 글. 학생 조건 종류가 아닌 조건이 섞이면 None(표시하지 않음)."""
    if (
        not condition
        or not student
        or any(kg.nodes.get(t, {}).get('kind') not in STUDENT_COND_KINDS for t in condition)
    ):
        return None
    hit = [t for t in condition if t in student]
    return MINE_YES if len(hit) == len(condition) else MINE_PART if hit else MINE_NO


def claim_rows(kg, nid, seen=None, which=None, group_conditions=False, student=None):
    """그 노드의 주장들을 한 줄 글로. which: '정함'·'원문이 정하지 않음' 가운데 하나만.
    seen(주장 id 집합)을 주면 다른 항목에 이미 넣은 주장은 빼고, 넣은 것을 더한다.
    group_conditions: 조건이 여럿이면 조건 묶음별로 나누고, student(이 학생의 조건 노드 집합)가 있으면 이 학생의 조건인지 표시한다."""
    out = []
    for c in kg.claims.get(nid, []):
        if which and c['해결'] != which:
            continue
        if seen is not None:
            if c['id'] in seen:
                continue
            seen.add(c['id'])
        out.append(claim_row(kg, c))
    if group_conditions and len({tuple(row['조건']) for row in out if row.get('조건')}) > 1:
        return _by_condition(kg, nid, out, student)
    return [claim_line(row) for row in out]


def _by_condition(kg, nid, rows, student):
    """주장 칸들을 조건 묶음별로. student를 주면 이 학생의 조건 → 조건 없음 → 밝히지 않은 조건 차례로 둔다. 면제·의무 가운데 무엇이 앞서는지는 정하지 않는다."""
    groups = {}
    for row in rows:
        content = {key: value for key, value in row.items() if key != '조건'}
        groups.setdefault(tuple(row.get('조건', ())), []).append(claim_line(content))
    mine = {}
    if student:  # 조건은 이름으로 적혀 있어 노드 ID로 되돌려 맞춘다
        ids = {kg.name(t): t for c in kg.claims.get(nid, []) for t in c.get('조건') or []}
        mine = {names: _mine(kg, tuple(ids.get(x, x) for x in names), student) for names in groups}
    rank = {MINE_YES: 0, None: 1, MINE_NO: 2, MINE_PART: 2}
    out = []
    for condition in sorted(groups, key=lambda names: rank[mine.get(names)]):
        if not condition:
            out.append({'별도 조건 표기 없는 내용': groups[condition]})
            continue
        row = {'적용 조건': list(condition)}
        if mine.get(condition):
            row[MINE] = mine[condition]
        row['이 조건의 내용'] = groups[condition]
        out.append(row)
    return out


def item(kg, nid, full, rows_ok=True, claim_seen=None, group_conditions=False, student=None):
    """항목 하나를 작성 입력의 근거로: 항목, 종류, 원문이 정한 것, 값·행, 원문, 원문이 정하지 않은 것, 출처.
    full=False(곁가지 항목)이면 값과 '원문이 정하지 않은 것'만. claim_seen: 다른 항목에 이미 넣은 주장들."""
    n = kg.nodes[nid]
    it = {'항목': n['name'], '종류': n['kind']}
    if not kg.applies(nid):
        it['범위'] = (
            '이 항목의 규정은 %s 학생에게 적용되지 않음 (적힌 과목·값 자체는 원문 사실)' % kg.curriculum['짧은 이름']
        )
    if full:  # 정한 것은 값보다 앞에, 정하지 않은 것은 맨 뒤에 둔다 — 섞으면 정하지 않은 것만 답하기 쉽다
        settled = claim_rows(kg, nid, seen=claim_seen, which='정함', group_conditions=group_conditions, student=student)
        if settled:
            it[CLAIMS] = settled
    if n['kind'] == '과목':
        it['값'] = _course_values(kg, nid, full)
    else:
        it.update(_node_values(kg, n, full and rows_ok))
    if full:
        seen = json.dumps(it, ensure_ascii=False)
        quotes = [_clip(f['source']['quote']) for f in n['facts'] if f['source'].get('quote')]
        quotes += [_clip(q['text'], 600) for q in n['staff_quotes']]
        quotes = [q for q in dict.fromkeys(quotes) if q not in seen]
        if quotes:
            it['원문'] = quotes
    # 조건이 붙은 내용을 보여 주는 항목에는 '정하지 않은 것'을 다른 항목에 이미 넣었어도 함께 둔다 — 조건부 과목을 조건 없이 고를 수 있는 것처럼 쓰지 않게
    conditional = full and any(c.get('조건') for c in kg.claims.get(nid, []) if c['해결'] == '정함')
    opens = claim_rows(kg, nid, seen=None if conditional else claim_seen, which=OPEN_RES)
    if opens:
        it[OPEN_KEY] = opens
    it['출처'] = sources(n)
    return it if kg.applies(nid) else out_of_scope_item(kg, it)


def _course_values(kg, nid, full):
    """과목 항목의 '값': 과목 한 줄 + (full이면 나머지 원문 칸) + 로드맵 배치 + 표기 확인."""
    n = kg.nodes[nid]
    a = n['attrs']
    values = course_row(kg, nid)
    if full:
        values.update(
            {f['label']: _val(f['value']) for f in n['facts'] if f['source'].get('property_id') not in ROW_PIDS}
        )
        if a.get('english'):
            values[kg.column_names(nid)['ENGLISH_NAME']] = a['english']
    for key, label in (
        ('roadmap', '로드맵 배치'),
        ('code_printed', '인쇄된 학수번호'),
        ('english_name_note', '영문명 표기 확인'),
    ):
        if a.get(key):
            values[label] = a[key]
    return values


def _node_values(kg, n, with_rows):
    """과목 아닌 항목의 '값'·'값 행'(같은 이름에 값이 여럿인 표)·'행'(원문 표의 행, with_rows일 때)."""
    vals = {ATTR_LABELS.get(k, k): _val(v) for k, v in n['attrs'].items() if k not in SKIP_ATTRS | DROP_ATTRS}
    if n['attrs'].get('conditions'):
        labels = {'targets': '대상', 'year': '연도', 'grade': '학년'}
        vals['적용 조건'] = [
            {labels.get(k, k): [kg.name(t) for t in x] if k == 'targets' else x for k, x in c.items()}
            for c in n['attrs']['conditions']
        ]
    out = {}
    by_row = fact_values(n, vals)
    if vals:
        out['값'] = vals
    if by_row:
        out['값 행'] = by_row
    if n.get('member_rows') and with_rows:
        # 표의 빈칸은 지우지 않고 '빈칸'으로 둔다(지우면 답이 '명시 없음'이 된다). 모든 행이 빈 열은 뺀다
        columns = {k for r in n['member_rows'] for k, x in r['values'].items() if x is not None}
        out['행'] = [
            {k: (_val(x) if x is not None else '빈칸') for k, x in r['values'].items() if k in columns}
            for r in n['member_rows']
        ]
    return out


# 이 교육과정에 적용되지 않는 항목(kg.applies가 아님: 부전공·복수전공 요건 등)은 다른 학생의 학점 기준값을 작성 입력에 넣지 않는다.
# 넣지 않는 것: '값'·'값 행'의 수, 글 속의 'N학점'. 그대로 두는 것: 과목·학과 목록, 표시의 뜻, '3/3' 같은 과목 표기.
OOS_VALUE = '범위 밖 학생의 기준값이라 넣지 않음'
_OOS_CREDIT = re.compile(r'\d+(?:\.\d+)?\s*학점')
OOS_NOTE = '이 항목은 %s 학생에게 적용되지 않음 — 다른 학생의 학점 기준값은 안내 대상이 아니라 넣지 않음 (적힌 과목·학과 이름은 원문 사실)'


def oos_text(s):
    """글 속의 'N학점'을 가린 글."""
    return _OOS_CREDIT.sub('(%s)' % OOS_VALUE, s) if isinstance(s, str) else s


def out_of_scope_item(kg, it):
    """적용되지 않는 항목에서 학점 기준값을 가린 것. 가릴 값이 없는 항목(수강제한 표·※ 과목 등)은 그대로."""

    def mask(v, in_values):
        """in_values: '값'·'값 행' 안이면 수도 가린다."""
        if isinstance(v, bool):
            return v
        if isinstance(v, (int, float)) and in_values:
            return OOS_VALUE
        if isinstance(v, str):
            return oos_text(v)
        if isinstance(v, list):
            return [mask(x, in_values) for x in v]
        if isinstance(v, dict):
            return {k: mask(x, in_values) for k, x in v.items()}
        return v

    out = {k: mask(v, k in ('값', '값 행')) for k, v in it.items() if k not in ('범위', '출처')}
    if all(out[k] == it[k] for k in out):
        return it
    out['범위'] = OOS_NOTE % kg.curriculum['짧은 이름']
    out['출처'] = it['출처']
    return {k: out[k] for k in it}


class _Walk:
    """고른 항목에서 RULES대로 연결을 따라가며 모은 것."""

    def __init__(self, kg):
        self.kg = kg
        self.order = []  # 넣은 항목 ID(넣은 차례)
        self.full = {}  # 펼친 항목 ID → 펼친 깊이
        self.rows = {}  # (항목 ID, 표 이름) → 그 항목 안에 표로 넣을 과목 ID들
        self.triples = []  # (앞 항목, 관계, 뒤 항목)

    def add(self, nid, how, depth):
        """항목을 넣고, how가 FULL이면 이어진 항목까지 넣는다. 부른 쪽이 이 항목과의 관계를 적어도 되면 True —
        적용되지 않아 넣지 않았거나, 이번에 처음 펼친 항목이면 False(펼친 항목은 자기 연결만 적힌다)."""
        kg = self.kg
        if depth > 0 and not kg.applies(nid):  # 이 교육과정에 적용되지 않는 항목은 직접 고른 때만
            return False
        if nid not in self.order:
            self.order.append(nid)
        if how != FULL or depth > MAX_DEPTH or self.full.get(nid, 99) <= depth:
            return True
        self.full[nid] = depth
        for direction, types, child_how in RULES.get(kg.nodes[nid]['kind'], []):
            for e, other in _linked(kg, nid, direction, types):
                if child_how == ROWS and kg.nodes[other]['kind'] == '과목':
                    self.rows.setdefault((nid, TABLE_NAMES.get(e['type'], e['type'] + ' 과목')), []).append(other)
                    continue
                # 영역의 '필수 이수' 묶음은 그 영역 요건의 일부이므로 단계를 늘리지 않는다
                if self.add(other, child_how, depth + (0 if e['type'] in SAME_LEVEL else 1)):
                    self.triples.append((e['src_node'], e['type'], e['dst_node']))
        if kg.nodes[nid]['kind'] == '과목':
            self._add_parent_rules(nid, depth)
        if kg.nodes[nid]['kind'] == '요건':  # '합계'는 여러 단계 아래까지(전공 78 ← 최소전공 45 ← 전공선택 24)
            for part in sorted(_sum_parts(kg, nid)):
                if self.add(part, ITEM, depth + 1):
                    self.triples.extend((part, '합계', total) for total in kg.targets(part, '합계'))
        return False

    def _add_parent_rules(self, cid, depth):
        """과목이 속한 영역·묶음·표시 기호의 세부 규정."""
        for direction, types in COURSE_PARENT:
            for _edge, parent in _linked(self.kg, cid, direction, types):
                for rule in self.kg.targets(parent, '세부 규정'):
                    if self.add(rule, ITEM, depth + 2):
                        self.triples.append((parent, '세부 규정', rule))

    def add_marked_course(self, cid):
        """묶음의 표 한 줄에 없는 값을 가진 과목: 과목의 값(로드맵 배치 포함)과, 그 과목에 붙은 표시 기호."""
        self.add(cid, ITEM, 0)
        for mark in self.kg.sources(cid, '표시'):
            if self.add(mark, ITEM, 1):
                self.triples.append((mark, '표시', cid))


def _linked(kg, nid, direction, types):
    """nid에서 나가는('out')·들어오는('in') 연결 가운데 그 종류인 것과 맞은편 항목."""
    if direction == 'out':
        return [(e, e['dst_node']) for e in kg.out[nid] if e['type'] in types]
    return [(e, e['src_node']) for e in kg.inn[nid] if e['type'] in types]


@dataclass
class _Years:
    """질문에 나온 연도와 이 자료의 교육과정 연도를 견준 것."""

    source: int  # 자료의 교육과정 연도
    admission: tuple | None  # 입학연도 구간
    applicable: tuple | None  # 교육과정 적용연도 구간
    prior_student: bool  # 이전 학번 학생(전과·편입 같은 다른 유형을 밝히지 않음)
    current_student: bool  # 자료 연도에 입학한 학생
    unrelated: bool  # 자료 연도의 요건이 이 학생에게 적용된다고 볼 수 없음
    has_periods: bool  # 그래프에 적용연도 구간을 가진 항목(경과조치)이 있음


def _years(kg, sel):
    """고르기의 연도·학생 유형 칸으로 만든 _Years."""
    slots = sel.get('slots') or {}
    admission, applicable = bounds(slots.get('admission_year')), bounds(slots.get('curriculum_year'))
    prior, current = kg.by_role('prior_students'), kg.by_role('current_students')
    source = kg.curriculum['연도']
    ordinary = slots.get('student_type') in (None, current, prior)
    prior_student = bool(
        prior and admission and admission[1] < kg.nodes[prior]['attrs']['admission_before'] and ordinary
    )
    current_student = bool(
        current and admission and admission == bounds(kg.nodes[current]['attrs']['admission_year']) and ordinary
    )
    if applicable:
        unrelated = not overlap(applicable, (source, source))
    else:
        unrelated = bool(admission and not current_student)
    has_periods = any(transition_span(kg, n) is not None for n in kg.nodes)
    return _Years(source, admission, applicable, prior_student, current_student, unrelated, has_periods)


def expand(kg, sel):
    """고르기 결과(nodes, courses, slots, list_courses) → 근거 항목·관계·계산·연도 범위. 연도 표시를 붙인 기록은 sel['scope_select']에 더한다."""
    years = _years(kg, sel)
    chosen, roots = _starting_items(kg, sel, years)
    student = student_nodes(kg, sel)
    year_scope = _year_scope(kg, sel, years)
    computed, effects, scope_ids = [], {}, []
    if years.applicable and years.applicable != (years.source, years.source) and years.has_periods:
        block, effects, scope_ids = _transition_block(kg, years.applicable)
        computed.append(block)
    computed += _comparisons(kg, sel, years, roots)
    roots = [r for r in dict.fromkeys(roots) if r in kg.nodes]
    roots, marked = _without_set_members(kg, roots, chosen)

    walk = _Walk(kg)
    for r in roots:
        walk.add(r, FULL, 0)
    if years.prior_student:
        walk.add(kg.by_role('prior_students'), ITEM, 1)
    for c in marked:
        walk.add_marked_course(c)
    for nid in [x for x in walk.order if kg.nodes[x]['kind'] == '영역']:
        computed += _area_courses_view(kg, sel, walk, nid)
    _add_program_field(kg, walk)

    items, reference, dropped = _walk_items(kg, sel, walk, chosen, years, effects, student, computed)
    pairs = table_groups.joined(computed, sel.get('question_resolved') or '')
    if pairs:
        computed.append(pairs)
    items += duty_items(kg, chosen, items)
    relations = [  # 뺀 항목의 요구사항이 관계 이름으로 새어 들어가지 않게 한다
        [kg.name(a), REL_TEXT.get(t, t), kg.name(b)]
        for a, t, b in dict.fromkeys(walk.triples)
        if a not in dropped and b not in dropped
    ]
    groups = {f'{years.source} 교육과정의 요건·규정 (경과조치 대조용)': reference} if reference else {}
    historical_tables = None
    historical = _historical_items(kg, sel, years, chosen, student)
    if historical:  # 이전 학번·다른 적용연도의 질문: 근거를 19쪽 경과조치 표의 대조로 바꾼다
        items, groups, scope_ids = historical
        historical_tables = [r for r in chosen if kg.nodes[r].get('member_rows')]
        relations, computed = [], []
    from . import applicable_years

    log = (
        applicable_years.mark_periods(kg, sel, items, groups, computed)
        + applicable_years.mark_prior_reference(kg, sel, groups)
        + applicable_years.mark_other_year_reference(kg, sel, items, groups)
    )
    if log and isinstance(sel, dict):
        sel.setdefault('scope_select', []).extend(log)
    return {
        'items': items,
        'groups': groups,
        'relations': relations,
        'computed': computed,
        'node_ids': list(dict.fromkeys(walk.order + scope_ids)),
        'root_names': [kg.name(r) for r in roots],
        'selected_tables_for_historical_comparison': historical_tables,
        'year_scope': year_scope,
        'year_scope_sources': sorted({s for t in scope_ids for s in sources(kg.nodes[t])}),
    }


def _starting_items(kg, sel, years):
    """(직접 고른 항목들, 펼치기를 시작할 항목들 — 고른 항목에 학생 유형·계열과 그 학생에게 적용되는 규정을 더한 것)."""
    slots = sel.get('slots') or {}
    roots = list(sel.get('nodes') or []) + ['C.' + c for c in sel.get('courses') or []]
    chosen = [r for r in dict.fromkeys(roots) if r in kg.nodes]
    roots += [slots[k] for k in ('student_type', 'field') if slots.get(k) in kg.nodes]
    if years.prior_student:  # 이전 학번 유형 항목은 나중에 값만 넣는다
        prior = kg.by_role('prior_students')
        roots = [r for r in roots if r != prior]
        roots += [r for r in kg.sources(prior, '적용 대상') if transition_span(kg, r) is None]
    elif years.current_student and (not years.applicable or not years.unrelated):
        roots.append(kg.by_role('current_students'))
    return chosen, roots


def _year_scope(kg, sel, years):
    """작성 입력의 '연도 범위' 칸: 자료 연도, 질문에 나온 입학연도·적용연도, 적용연도를 정한 방법. 연도를 말하지 않았으면 None."""
    if not years.admission and not years.applicable:
        return None
    slots = sel['slots']
    out = {'자료의 교육과정 연도': years.source}
    out.update({label: slots[k] for k, label in AXES.items() if bounds(slots.get(k))})
    out['경과조치 판단 기준'] = AXES['curriculum_year']
    if sel.get('confirmed'):  # 학생이 적용연도를 말한 것이 아니라 입학연도로 정한 값
        out['교육과정 적용연도를 정한 방법'] = _basis(sel['confirmed'][0])
    if not years.applicable:
        both = either_year(kg, sel.get('confirm_exception_span'), years.admission)
        out['교육과정 적용연도'] = (
            either_text(both) + ' — 어느 쪽이든 걸리는 경과조치가 같음' if both else '질문에 제시되지 않음'
        )
    if years.unrelated:
        out['자료의 요건 사용'] = '교육과정 적용연도를 확인하거나 자료 연도의 기준을 설명할 때 참고'
    return out


def _transition_block(kg, applicable):
    """질문의 적용연도를 경과조치 표에 대조한 '계산' 칸 → (칸, {항목 ID: 걸리는 경과조치들}, 경과조치 항목 ID들)."""
    effects, matches, available = transition_effects(kg, applicable)
    coverage = sorted({transition_span(kg, t) for t in available})
    block = {
        '교육과정 적용연도': show(applicable),
        '경과조치 표에서 확인한 항목': [transition_row(kg, t, match) for t, match in matches],
        '경과조치 표에 있는 교육과정 적용연도 구간': [show(s) for s in coverage],
    }
    gaps = uncovered(applicable, coverage)
    if gaps:
        block[OPEN_KEY] = [
            '경과조치: 교육과정 적용연도 %s의 경과조치 — %s (19쪽 표에 이 연도의 행이 없음)'
            % (g[0] if g[0] == g[1] else '%d~%d' % g, OPEN_VALUE)
            for g in gaps
        ]
    return block, effects, available


def _comparisons(kg, sel, years, roots):
    """학생이 말한 영어 성적·학점을 기준과 견준 '계산' 칸들. 견주는 데 쓴 규정·요건을 roots에 더한다."""
    slots, out = sel.get('slots') or {}, []
    if slots.get('english_test') and english_named(kg, slots['english_test']):
        table = kg.slot_tables.get('english_test')  # 그 조건 표를 '조건'으로 쓰는 규정을 펼친다
        roots += kg.sources(table, '조건') if table else []
        if not years.unrelated:  # 시험을 둘 이상 말했으면 모두 견준다(slots에는 마지막 것만 있음)
            quotes = (sel.get('slot_quotes') or {}).get('english_test') or []
            tests = [x['value'] for x in quotes if isinstance(x, dict) and isinstance(x.get('value'), str)]
            for test in dict.fromkeys(tests or [slots['english_test']]):
                out += english_compare(kg, test)
    if (
        slots.get('credits')
        and not years.unrelated
        and not sel.get('list_courses')
        and not sel.get('credit_observations')
    ):
        out += credit_compare(kg, slots['credits'], roots)
    if years.admission or years.applicable:
        for row in out:
            row['비교 기준 교육과정 연도'] = years.source
    return out


def _without_set_members(kg, roots, chosen):
    """고른 과목 묶음의 표에 이미 들어 있는 과목을 roots에서 뺀 것과, 뺐지만 항목으로 남길 과목들
    (직접 골랐고 묶음 표의 한 줄에 없는 값 — 로드맵 배치, 표시 기호 — 을 가진 것)."""
    in_sets = {c for r in roots if kg.nodes[r]['kind'] == '과목 묶음' for c in kg.targets(r, '포함')}
    marked = [
        r
        for r in roots
        if r in in_sets and r in chosen and (kg.nodes[r]['attrs'].get('roadmap') or kg.sources(r, '표시'))
    ]
    return [r for r in roots if r not in in_sets], marked


def _area_courses_view(kg, sel, walk, nid):
    """영역의 과목을 넣는 '계산' 칸들. 목록을 원했고 직접 고른 영역이면 길이에 따라 표(walk.rows)·과목명·과목 수, 아니면 과목 수만."""
    name = {'항목': kg.name(nid)}
    members = kg.sources(nid, '속함', '채울 수 있음')
    listed = sel.get('list_courses') and walk.full.get(nid) == 0
    if listed:
        for index in kg.targets(nid, '색인'):  # 학년·학기별 편성 과목
            walk.add(index, FULL, 1)
    if not members:
        if not listed:
            return []
        # 하위 영역에만 과목이 있는 영역(교양)
        parts = {kg.name(c): sorted(names(kg, area_courses(kg, c))) for c in kg.targets(nid, '구성')}
        if sum(len(v) for v in parts.values()) <= NAME_LIST_LIMIT:
            return [{**name, '하위 영역별 과목': parts}]
        return [{**name, '하위 영역별 과목 수': {k: len(v) for k, v in parts.items()}}]
    if nid not in walk.full:
        return []  # 과목 질문 등에서 곁가지로 들어온 영역은 과목 수를 세지 않는다
    credits = lambda: course_rules.credit_names(kg, members, sel.get('question_resolved'))
    if not listed:
        by_credit = credits() if walk.full[nid] == 0 else {}
        return [{**name, '이 영역에 속하거나 채울 수 있는 과목 수': len(members), **by_credit}]
    if len(members) <= LIST_ROW_LIMIT:
        walk.rows[(nid, '이 영역의 과목')] = members
        return []
    if len(members) <= NAME_LIST_LIMIT:
        return [{**name, **credits(), '과목 수': len(members), '과목명': sorted(names(kg, members))}]
    parts = {kg.name(c): len(area_courses(kg, c)) for c in kg.targets(nid, '구성')}
    return [{**name, '과목 수': len(members), '목록이 길어 나열하지 않음': True, '하위 영역별 과목 수': parts}]


def _add_program_field(kg, walk):
    """계열에 따라 고를 수 있는 과목이나 이 학과의 계열이 근거에 있으면, 이 학과가 어느 계열인지도 넣는다."""
    conditional = any(
        e['type'] == '조건부 선택 가능' and e['src_node'] in kg.program_fields
        for courses in walk.rows.values()
        for c in courses
        for e in kg.inn[c]
    )
    if not conditional and not any(n in kg.program_fields for n in walk.order):
        return
    program = kg.by_role('program')
    for field in kg.program_fields:
        walk.triples.append((program, '해당 계열', field))
        walk.add(program, ITEM, 1)
        walk.add(field, ITEM, 1)


def _kept_tables(kg, rows):
    """같은 과목 표가 여러 항목에 붙었을 때 남길 표들: 가장 큰 것, 크기가 같으면 이 교육과정에 적용되는 항목의 표, 그다음은 먼저 넣은 것."""
    courses = {k: set(v) for k, v in rows.items()}
    keys = list(rows)
    rank = {k: (not kg.applies(k[0]), i) for i, k in enumerate(keys)}

    def covered(k):
        """이 표의 과목을 모두 담은, 남길 차례가 앞선 다른 표가 있는가."""
        return any(
            o != k and courses[k] <= courses[o] and (len(courses[o]) > len(courses[k]) or rank[o] < rank[k])
            for o in keys
        )

    return {k for k in keys if not covered(k)}


def _walk_items(kg, sel, walk, chosen, years, effects, student, computed):
    """따라간 항목들을 근거로 → (이 학생에게 줄 항목들, 자료 연도의 요건이라 대조용으로 줄 항목들, 뺀 항목 ID들). 표를 묶어 센 값은 computed에 더한다."""
    items, reference, dropped = [], [], set()
    kept_tables, seen_claims = _kept_tables(kg, walk.rows), set()
    show_path = chosen and any(other not in chosen for other in walk.order)
    for nid in walk.order:
        n = kg.nodes[nid]
        other_year = (
            years.has_periods
            and years.unrelated
            and n['kind'] in COHORT_KINDS
            and n['topic'] != 'APPLY'
            and kg.applies(nid)
        )
        if other_year and nid not in effects:
            dropped.add(nid)
            continue
        it = item(
            kg,
            nid,
            nid in walk.full,
            rows_ok=walk.full.get(nid, 9) <= 1,
            claim_seen=seen_claims,
            group_conditions=True,
            student=student,
        )
        if nid in chosen:
            computed += _grouped_rows(kg, nid, it, sel)
        if show_path:
            it = {'조회 경로': '질문에서 선택' if nid in chosen else '선택 항목에서 연결', **it}
        if nid in effects:
            it['교육과정 적용연도에 연결된 경과조치'] = [
                {'관계': rel, '항목': kg.name(t), '겹치는 적용연도': show(match)} for rel, t, match in effects[nid]
            ]
        span = transition_span(kg, nid)
        if years.applicable and span:
            shared = overlap(years.applicable, span)
            it['요청한 교육과정과 겹치는 적용연도'] = show(shared) if shared else '겹치지 않음'
        for (owner, label), courses in walk.rows.items():
            if owner != nid or (owner, label) not in kept_tables:
                continue
            it.setdefault('과목', {})[label] = _course_table(kg, courses)
            if nid in chosen and n['kind'] != '영역':  # 이수구분이 섞인 표(수강제한 목록 등)는 이수구분마다·행마다 센다
                group = table_groups.mixed(kg, nid, courses, it.get('값 행'))
                if group:
                    computed.append(group)
        if n['attrs'].get('choose'):
            choice = _choice_courses(kg, nid)
            if choice:
                table = it.setdefault('과목', {})
                table.pop(TABLE_NAMES['포함'], None)
                table['같은 선택 칸의 과목'] = choice
        (reference if other_year else items).append(it)
    return items, reference, dropped


def _grouped_rows(kg, nid, it, sel):
    """직접 고른 표를 묶어 준 '계산' 칸들: 칸 값별 이름(연계표), 가장 큰·작은 칸, 번호로 적은 영역(권장표의 '균형교양(4영역)')."""
    groups = []
    if it.get('행'):
        groups.append(table_groups.crossed(kg, nid))
        groups.append(table_groups.extremes(kg, nid, it['행'], sel.get('question_resolved')))
    if it.get('값 행'):
        groups.append(table_groups.areas(kg, nid, it['값 행']))
    return [g for g in groups if g]


def _course_table(kg, courses):
    """과목 표의 행들. 계열·학생 유형에 따라 고를 수 있는 과목에는 '선택 조건'을 단다."""
    table = []
    for c in dict.fromkeys(courses):
        row = course_row(kg, c)
        conditions = [kg.name(x) for x in kg.sources(c, '조건부 선택 가능')]
        if conditions:
            row['선택 조건'] = conditions
        table.append(row)
    return table


def _choice_courses(kg, nid):
    """'택1' 묶음에 조건부로 대신 고를 수 있는 과목이 있으면, 공통 과목과 한 칸에 모은 행들. 없으면 None."""
    conditional = {}
    for rule in kg.sources(nid, '대안'):
        for course in kg.targets(rule, '선택 가능'):
            conditions = set(kg.sources(course, '조건부 선택 가능')) & set(kg.targets(rule, '적용 대상'))
            if conditions:
                conditional.setdefault(course, set()).update(conditions)
    if not conditional:
        return None
    common, rows = kg.targets(nid, '포함'), []
    for course in dict.fromkeys([*common, *conditional]):
        row = course_row(kg, course)
        if course not in common:
            row['선택 조건'] = [kg.name(c) for c in sorted(conditional[course])]
        rows.append(row)
    return rows


def _historical_items(kg, sel, years, chosen, student):
    """자료 연도의 요건이 적용되지 않는 학생의 질문이면 → (근거 항목들, 대조용 묶음, 경과조치 항목 ID들). 대조할 것이 없으면 None.
    입학연도로 적용연도를 정한 학생이면 고르기의 처리 방식이 근거 없음·개인 판정이어도 대조한다."""
    routes = ('LOOKUP', 'NO_EVIDENCE', 'PERSONAL') if sel.get('confirmed') else ('LOOKUP',)
    if not years.has_periods or not years.unrelated or sel.get('route') not in routes:
        return None
    if not years.applicable and not years.prior_student:
        return None
    historical, cited = historical_evidence(
        kg,
        chosen,
        years.applicable,
        years.admission,
        next(iter(sel.get('confirmed') or []), None),
        exception=sel.get('confirm_exception_span'),
        question=sel.get('question_resolved') or '',
    )
    if not historical:
        return None
    is_cohort = lambda r: kg.nodes[r]['kind'] in COHORT_KINDS
    reference = [
        {**item(kg, r, False), '적용 상태': '자료 연도 기준, 질문 속 교육과정에 적용된다고 확인하지 않음'}
        for r in chosen
        if is_cohort(r) and kg.nodes[r]['topic'] != 'APPLY' and kg.applies(r)
    ]
    own_rules = [
        r for r in chosen if own_rule(kg, r, student)
    ]  # 자료 연도의 요건이 아니라 이 학생에게 직접 걸리는 규정
    seen = set()

    def picked(r):
        """고른 항목. 조건·설명·표시 기호(영어 이수면제 점수표 등)는 내용을 다 주고 어느 교육과정 자료의 값인지 적는다."""
        detailed = lambda: item(kg, r, True, claim_seen=seen, group_conditions=True, student=student)
        if r in own_rules:
            return detailed()
        explains = kg.nodes[r]['kind'] in ('조건', '설명', '표시 기호')
        if not explains or transition_span(kg, r) or not kg.applies(r):
            return item(kg, r, False)
        return {**detailed(), '적용 상태': '%d 교육과정 자료의 값' % years.source}

    items = [historical] + [
        picked(r) for r in chosen if r in own_rules or (not is_cohort(r) and kg.nodes[r]['topic'] != 'APPLY')
    ]
    groups = {f'{years.source} 교육과정 선택 항목 (대조용)': reference} if reference else {}
    return items, groups, cited


TRANSITION_EDGES = (
    '경과조치가 대신함',
    '경과조치가 2026 요건 해제',
    '경과조치가 같은 대상의 과거 요건 해제',
    '경과조치와 관계(원문이 정하지 않음)',
    '경과조치가 이수를 요구함',
    '경과조치가 이수 의무 면제',
)
COHORT_KINDS = {'요건', '규정', '영역', '과목 묶음'}  # 2026 교육과정의 요건·규정을 가진 항목
INHERIT = ('구성', '요건', '필수 이수', '세부 규정')  # 영역에 대한 경과조치는 그 하위 영역·요건·필수 묶음에도 미친다


def transition_span(kg, nid):
    """경과조치 항목의 교육과정 적용연도 구간. 구간이 없는 항목이면 None."""
    a = kg.nodes[nid]['attrs']
    return (a['year_from'], a['year_to']) if 'year_from' in a else None


def duty_items(kg, roots, items):
    """고른 요건만으로는 전체가 드러나지 않는 두 가지를 알린다.
    ① 전체 요건(전공선택 57) 없이 그 몫(최소전공 전공선택 24)만 골랐으면 그 항목에 몫임을 적는다(items를 고친다).
    ② 상위 영역(교양)의 하위 영역 하나만 통째로 골랐고 다른 하위 영역에 '영역별 각 N과목' 의무가 있으면 그 요건 이름을 항목으로 돌려준다."""
    chosen = [r for r in roots or [] if r in kg.nodes]
    _mark_shares(kg, chosen, items)
    areas = {a for a in (_area_of(kg, r) for r in chosen) if a}
    out = []
    for top in {t for a in areas for x in [a, *kg.sources(a, '구성')] for t in kg.sources(x, '구성')}:
        parts = kg.targets(top, '구성')
        whole = [k for k in parts if k in areas or (kg.targets(k, '구성') and set(kg.targets(k, '구성')) <= areas)]
        if top in areas or len(whole) != 1:
            continue
        duty = {}
        for k in parts:
            if k in whole or k in areas or set(kg.targets(k, '구성')) & areas:
                continue
            reqs = [r for r in kg.targets(k, '요건') if kg.applies(r) and not kg.nodes[r].get('applies_not')]
            if any(kg.nodes[r]['attrs'].get('op') == '영역별 이상' for r in reqs) and not set(reqs) & set(chosen):
                duty[kg.name(k)] = [kg.name(r) for r in reqs]
        if duty:
            named = sum(duty.values(), [])
            cited = {
                s for k in parts for r in kg.targets(k, '요건') if kg.name(r) in named for s in sources(kg.nodes[r])
            }
            title = '%s에서 함께 채워야 하는 다른 영역의 의무 요건' % kg.name(top)
            out.append({'항목': title, '종류': '요건', '값': duty, '출처': sorted(cited)})
    return out


def _mark_shares(kg, chosen, items):
    """고른 요건이 고르지 않은 전체 요건의 몫이면 그 항목에 적는다."""
    from ..understanding.credit_observations import label

    for r in chosen:
        if kg.nodes[r]['kind'] != '요건':
            continue
        for total in kg.targets(r, '합계'):
            if total not in chosen and kg.applies(total) and label(kg.nodes[total]) == label(kg.nodes[r]):
                for it in items:
                    if it.get('항목') == kg.name(r):
                        it['이 값의 성격'] = '전체 요건 가운데 한 몫 — 전체 요건: %s' % kg.name(total)


def _area_of(kg, nid):
    """항목이 가리키는 영역: 영역 자신, 요건·필수 묶음이면 그것을 가진 영역. 없으면 None."""
    kind = kg.nodes[nid]['kind']
    if kind == '영역':
        return nid
    owners = kg.sources(nid, '요건') if kind == '요건' else kg.sources(nid, '필수 이수') if kind == '과목 묶음' else []
    return next((a for a in owners if kg.nodes[a]['kind'] == '영역'), None)


def own_rule(kg, nid, student):
    """이 학생에게 직접 걸리는 '적용 교육과정' 규정인가: 주제가 APPLY이고 경과조치 조항이 아니며, 정해진 주장 가운데 조건이 없거나 이 학생의 조건인 것이 있다."""
    if kg.nodes[nid]['topic'] != 'APPLY' or transition_span(kg, nid) is not None or not kg.applies(nid):
        return False
    return any(c['해결'] == '정함' and (not c.get('조건') or set(c['조건']) & student) for c in kg.claims.get(nid, []))


def effective_span(kg, nid):
    """경과조치 항목의 (적용 여부를 가르는 구간, 괄호 연도 또는 None).
    괄호 연도('현장실습 2012~2016')는 뜻을 원문이 정하지 않았으므로 그 항목이 든 묶음의 구간(clause_range)으로 가른다:
    묶음 밖 → 적용되지 않음, 괄호 안 → 해제, 묶음 안이지만 괄호 밖 → 원문이 정하지 않음."""
    own = transition_span(kg, nid)
    clause = kg.nodes[nid]['attrs'].get('clause_range')
    if own and clause and tuple(clause) != own:
        if any(c.get('해결') == OPEN_RES and c.get('관계') == '뜻' for c in kg.claims.get(nid, [])):
            return tuple(clause), own
    return own, None


def transition_effects(kg, applicable):
    """교육과정 적용연도 구간과 겹치는 경과조치 → ({영향받는 항목 ID: [(관계, 경과조치 ID, 겹치는 구간)…]}, [(경과조치 ID, 겹치는 구간)…], 적용연도가 있는 경과조치 ID 전부)."""
    available = [nid for nid, n in kg.nodes.items() if n['kind'] == '경과조치 항목' and transition_span(kg, nid)]
    effects, matches = {}, []
    for t in available:
        match = overlap(applicable, transition_span(kg, t))
        if not match:
            continue
        matches.append((t, match))
        for e in kg.out[t]:
            if e['type'] not in TRANSITION_EDGES:
                continue
            for d in [e['dst_node']] + sorted(descendants(kg, e['dst_node'])):
                effects.setdefault(d, []).append((e['type'], t, match))
    return effects, matches, available


def either_year(kg, exception, admission):
    """19쪽이 적용 교육과정을 따로 정한 학번(2006학번 등)이 어느 쪽 교육과정이든 걸리는 경과조치가 같으면 → (입학연도, 따로 정한 연도, 그 조건).
    걸리는 조항이 하나라도 다르면 None. 어느 연도인지는 정하지 않는다."""
    year = (exception or {}).get('입학연도')
    if type(year) is not int or admission != (year, year):
        return None

    def rules_for(y):
        """그 해에 걸리는 {(경과조치 ID, 괄호 연도 안인가)}."""
        out = set()
        for t, n in kg.nodes.items():
            if n['kind'] != '경과조치 항목' or not transition_span(kg, t):
                continue
            whole, paren = effective_span(kg, t)
            if overlap((y, y), whole) or overlap((y, y), transition_span(kg, t)):
                out.add((t, bool(paren and overlap((y, y), paren))))
        return out

    mine, found = rules_for(year), []
    for t, _in_paren in mine:
        values = kg.nodes[t]['attrs'].get('values') or {}
        m = re.match(r'\s*((?:19|20)\d\d)\s*학년도', str(values.get('적용 교육과정') or ''))
        if m:
            found.append((t, int(m[1]), str(values.get('조건') or '')))
    if len(found) != 1 or found[0][1] == year:
        return None
    rule, other, when = found[0]
    same = {x for x in mine if x[0] != rule} == {x for x in rules_for(other) if x[0] != rule}
    return (year, other, when) if same else None


def either_text(both):
    """either_year의 값을 읽는 글로 — '2012년 2월 이후 졸업대상자이면 2008, 아니면 2006'."""
    return '%s이면 %d, 아니면 %d' % (both[2], both[1], both[0]) if both[2] else '%d 또는 %d' % both[:2]


def descendants(kg, nid):
    """영역의 경과조치가 함께 미치는 하위 항목들(하위 영역·요건·필수 묶음·세부 규정)."""
    out, stack = set(), [nid]
    while stack:
        for e in kg.out[stack.pop()]:
            o = e['dst_node']
            if e['type'] in INHERIT and kg.nodes[o]['kind'] != '과목' and o not in out:
                out.add(o)
                stack.append(o)
    return out


def transition_row(kg, t, match):
    """경과조치 조항 하나를 작성 입력의 행으로. match: 질문의 연도와 겹치는 구간(없으면 None)."""
    a = kg.nodes[t]['attrs']
    span, paren = effective_span(kg, t)
    row = {'항목': kg.name(t), '효과': a.get('effect')}
    if paren:
        row['원문 교육과정 적용연도(이 조항이 든 묶음)'] = show(span)
        row['이 조항에 적힌 괄호 연도(뜻은 원문이 정하지 않음)'] = show(paren)
    else:
        row['원문 교육과정 적용연도'] = show(span)
    if match:
        row['요청과 겹치는 적용연도'] = show(match)
    if a.get('values'):
        row['원문 값'] = _transition_values(kg, t)
    opens = claim_rows(kg, t, which=OPEN_RES)
    if opens:
        row[OPEN_KEY] = opens
    row['출처'] = sources(kg.nodes[t])
    return row


def _transition_values(kg, t):
    """조항의 원문 값. 괄호 안 수의 뜻을 표가 정했으면 '57(35)'를 본값과 괄호 값으로 나눈다."""
    values = dict(kg.nodes[t]['attrs']['values'])
    tables = [kg.nodes[parent]['attrs'] for parent in kg.sources(t, '세부 항목')]
    meanings = {a['parenthesized_meaning'] for a in tables if a.get('parenthesized_meaning')}
    if len(meanings) == 1:
        meaning = meanings.pop()
        for label, cell in values.items():
            m = re.fullmatch(r'(\d+)\s*\(\s*(\d+)\s*\)', str(cell))
            if m:
                values[label] = {'원문 표기': cell, '본값': m[1], meaning: m[2]}
    return values


def transition_subject(kg, row):
    """경과조치 조항이 다루는 주제(같은 주제의 다른 연도 조항을 찾는 열쇠): 주제·적용 범위·효과·값 칸·이어진 항목. 값이나 연결이 없으면 None."""
    node = kg.nodes[row]
    attrs = node['attrs']
    fields = frozenset(attrs.get('values') or {})
    targets = frozenset((e['type'], e['dst_node']) for e in kg.out[row] if e['type'] in TRANSITION_EDGES)
    if fields and targets and attrs.get('effect'):
        return node['topic'], frozenset(node['applies']), attrs['effect'], fields, targets
    return None


def _basis(confirmed):
    """적용연도를 입학연도로 정한 방법. 근거는 종류(학사담당자 확인 등)만 적고 줄 번호는 적지 않는다."""
    return '입학연도 교육과정 규칙(' + ', '.join(confirmed.get('근거') or []) + ') — ' + (confirmed.get('조건') or '')


def historical_evidence(kg, selected, applicable, admission, confirmed=None, exception=None, question=''):
    """질문의 연도를 19쪽 연도별 경과조치 표에 대조한 근거 항목과, 인용한 경과조치 ID들. 대조할 것이 없으면 (None, []).
    confirmed: 입학연도로 적용연도를 정한 기록, exception: 19쪽이 적용 교육과정을 따로 정한 학번이라 정하지 못한 기록.
    둘 가운데 하나가 있으면 고른 항목이 경과조치와 이어지지 않아도 그 연도의 표를 준다."""
    span = applicable or admission
    _, matches, available = transition_effects(kg, span)
    matched, chosen = dict(matches), set(selected)
    linked = {t for t in available if chosen & _affected(kg, t)}
    table_roots = {parent for t in available for parent in kg.sources(t, '세부 항목') if transition_span(kg, parent)}
    targeted = linked | chosen.intersection(available)  # 고른 항목과 같은 주제의 조항들
    if not targeted and not chosen & table_roots and not confirmed and not exception:
        return None, []
    coverage = sorted(table_roots, key=lambda t: transition_span(kg, t))
    covered = [t for t in coverage if overlap(span, transition_span(kg, t))]
    both = None if applicable else either_year(kg, exception, admission)
    lookup = _lookup_head(kg, span, applicable, confirmed, both, coverage, covered)
    # 다른 연도의 조항을 골랐으면 이 연도에서 같은 주제의 조항도 찾는다
    other_period = {transition_subject(kg, t) for t in chosen.intersection(available) if t not in matched} - {None}
    if other_period:
        targeted.update(t for t in matched if transition_subject(kg, t) in other_period)
    if targeted:
        lookup.update(_same_subject_rows(kg, chosen, available, matched, targeted, span, covered, question))
    else:
        lookup.update(_all_rows(kg, matches))
    cited = [t for t in [*coverage, *available] if t in covered or t in targeted or (not targeted and t in matched)]
    return {
        '항목': '연도별 경과조치',
        '종류': '원문 표 대조',
        '값': lookup,
        '출처': sorted({s for t in cited for s in sources(kg.nodes[t])}),
    }, cited


def _affected(kg, t):
    """경과조치 조항이 미치는 항목들(직접 이어진 것과 그 하위 항목)."""
    return {d for x in kg.targets(t, *TRANSITION_EDGES) for d in [x, *descendants(kg, x)]}


def _lookup_head(kg, span, applicable, confirmed, both, coverage, covered):
    """대조 결과의 앞부분: 적용연도와 정한 방법, 그 연도가 드는 표, 표가 다루지 않는 연도. both: either_year의 값."""
    value = show(span)
    if confirmed:
        how = _basis(confirmed)
        compared = '입학연도 기준 적용연도의 표를 대조(전과·편입·재입학을 밝히지 않은 학생)'
    elif applicable:
        how = '질문에 명시됨'
        compared = '질문에 명시된 적용연도의 표를 대조'
    elif both:
        value = either_text(both)
        how = '입학연도와 19쪽 경과조치 — 어느 쪽이든 아래에 걸리는 조항과 값이 같음'
        compared = '두 연도를 모두 표에 대조(걸리는 조항이 같음)'
    else:
        how = '입학연도와 같다고 가정함(확인되지 않음)'
        compared = '교육과정 적용연도 미확인'
    out = {
        '원문 절': '연도별 경과조치',
        '이 학생의 교육과정 적용연도': {'값': value, '정한 방법': how},
        '대조한 방법': compared,
        '이 연도가 드는 19쪽 표': [
            {'구간': show(transition_span(kg, t)), '항목': kg.name(t), '출처': sources(kg.nodes[t])} for t in covered
        ],
    }
    gaps = uncovered(span, [transition_span(kg, t) for t in coverage])
    if gaps:
        out['19쪽 표가 다루는 교육과정 적용연도'] = [show(transition_span(kg, t)) for t in coverage]
        out[OPEN_KEY] = [
            '경과조치: 교육과정 적용연도 %s의 경과조치가 있는지 없는지 — %s (19쪽 표에 이 연도의 행이 없음)'
            % (g[0] if g[0] == g[1] else '%d~%d' % g, OPEN_VALUE)
            for g in gaps
        ]
    return out


def _same_subject_rows(kg, chosen, available, matched, targeted, span, covered, question):
    """고른 항목과 같은 주제의 조항들(targeted)을 이 연도에 걸리는 것·적용 여부를 원문이 정하지 않은 것·다른 연도의 것으로 나눈 칸들."""
    out = {}
    found = [t for t in available if t in targeted and t in matched]
    unsettled = [  # 괄호 연도(뜻을 원문이 정하지 않음) 밖이지만 묶음의 구간 안인 조항
        t
        for t in available
        if t in targeted and t not in matched and effective_span(kg, t)[1] and overlap(span, effective_span(kg, t)[0])
    ]
    if covered and not found:
        out['이 연도 구간 표의 같은 주제 조항'] = '적용 여부를 원문이 정하지 않은 조항만 있음' if unsettled else '없음'
        out['이 연도의 같은 주제 경과조치 효과'] = OPEN_VALUE
        if not unsettled:
            out.update(_no_requirement_note(kg, chosen, question))
    out['이 연도 구간의 같은 주제 조항'] = [transition_row(kg, t, matched[t]) for t in found]
    if unsettled:
        out['적용 여부를 원문이 정하지 않은 같은 주제 조항'] = [transition_row(kg, t, None) for t in unsettled]
    out['같은 주제를 다루는 다른 적용연도의 조항'] = [
        transition_row(kg, t, None) for t in available if t in targeted and t not in matched and t not in unsettled
    ]
    # 학점을 물었으면 고른 주제가 아니어도 이 학생의 학점 기준값을 둔다. '현장실습 4학점 해제'처럼 조항 이름의 '학점'이면 상관없는 표가 섞이므로, 같은 주제 조항이 없거나 질문이 그 행의 칸 이름을 말했을 때만
    credit = [
        transition_row(kg, t, match)
        for t, match in matched.items()
        if t not in targeted
        and kg.nodes[t]['attrs'].get('effect') == '소급 학점값'
        and '학점' in question
        and (not found or _names_a_column(kg, t, question))
    ]
    if credit:
        out['이 연도 구간의 소급 학점 행'] = credit
    return out


# '공업수학 권장 시점은?'과 달리 해야 하는지·몇 번인지를 묻는 말
_ASKS_DUTY = re.compile(
    r'[가-힣]야\s*(?:하|되|돼|됩|할|함|한)|의무|필수|꼭|반드시|요구|횟수|없이|매\s*학기|졸업(?!\s*논문)|(?:요건|대상)(?:인|이)|몇\s*(?:번|회|개|과목)|한\s*번|\d\s*회|안\s*(?:들|해|하|받)'
)


def _no_requirement_note(kg, chosen, question):
    """자료 연도의 요건·규정을 고른 질문에, 그 기준이 이 학번의 기준이 아니라 이 자료로는 알 수 없음을 알리는 칸. 과목도 함께 골랐으면 의무를 물었을 때만."""
    kinds = {kg.nodes[r]['kind'] for r in chosen if not transition_span(kg, r)}
    if not kinds & COHORT_KINDS or not kinds <= COHORT_KINDS | {'과목'}:
        return {}
    if '과목' in kinds and not _ASKS_DUTY.search(question):
        return {}
    note = '이 자료에 없음(%d 교육과정의 기준은 이 학번의 기준이 아님)' % kg.curriculum['연도']
    if '과목' in kinds:
        note += ' — 이수해야 하는지, 몇 번·몇 학점인지 이 자료로는 알 수 없음'
    return {'이 학번 교육과정의 이 주제 요건': note}


def _names_a_column(kg, t, question):
    """질문이 그 조항의 값 칸 이름(교양·전공필수·전공선택 등)이나 '전공'을 말했는가."""
    named = r'(?<![가-힣])%s(?=$|[^가-힣]|(?:은|는|이|가|을|를|와|과|의|만|도|에|랑|이랑|하고|으로|로)(?![가-힣]))'
    columns = [*(kg.nodes[t]['attrs'].get('values') or {}), '전공']
    return any(re.search(named % re.escape(c), question) for c in columns)


def _all_rows(kg, matches):
    """고른 항목과 이어진 조항이 없을 때, 이 연도에 걸리는 조항 전부: 소급 학점 행과 그 밖의 경과조치."""
    attrs = lambda t: kg.nodes[t]['attrs']
    out = {'이 연도 구간의 소급 학점 행': [transition_row(kg, t, m) for t, m in matches if attrs(t).get('values')]}
    rest = [
        transition_row(kg, t, m)
        for t, m in matches
        if not attrs(t).get('values') and '도입문' not in str(attrs(t).get('effect'))  # 도입문은 표의 제목이라 뺀다
    ]
    if rest:
        out['이 연도 구간의 그 밖의 경과조치'] = rest
    return out


def names(kg, cids):
    """과목들의 '이름(학수번호)' 집합. 잔여학점을 채울 수 있는 영역처럼 과목이 아닌 것은 뺀다."""
    return {
        '%s(%s)' % (kg.nodes[c]['name'], kg.nodes[c]['attrs']['code']) for c in cids if kg.nodes[c]['kind'] == '과목'
    }


def area_courses(kg, nid):
    """영역과 그 하위 영역(구성)에 속하거나 채울 수 있는 과목."""
    out = set(kg.sources(nid, '속함', '채울 수 있음'))
    for c in kg.targets(nid, '구성'):
        out |= area_courses(kg, c)
    return out


# 점수 칸이 숫자 하나뿐인 행만 비교한다('Level 2: 65' 같은 칸은 프로그램이 읽지 않음)
_SCORE_CELL = re.compile(r'\s*(\d+(?:\.\d+)?)\s*점?\s*(\([^0-9)]*\))?\s*')


def _cell(row, word):
    """표의 행에서 칸 이름에 word가 든 첫 칸의 값. 없으면 ''."""
    return next((v for k, v in row['values'].items() if word in k), '')


def _compact(s):
    """띄어쓰기와 기호를 빼고 대문자로 맞춘 시험 이름."""
    return re.sub(r'[\s\-_/().:,]+', '', str(s)).upper()


def english_named(kg, text):
    """고르기의 영어 시험 칸에 적힌 글이 정말 시험인가: 표에 있는 시험 이름이 들었거나 '이름 + 점수' 꼴이다. '2012년 2월 졸업대상' 같은 글이면 영어 면제 규정을 펼치지 않는다."""
    letters = lambda s: re.sub(r'[^A-Z]+', '', str(s).upper())
    rows = (kg.nodes.get(kg.slot_tables.get('english_test')) or {}).get('member_rows') or []
    tests = {letters(v) for r in rows for k, v in r['values'].items() if '명칭' in k} - {''}
    return any(name in letters(text) for name in tests) or bool(
        re.fullmatch(r'\s*[^\d\s]+(?:\s+[^\d\s]+)*\s*\d{2,}\s*점?\s*', str(text))
    )


def english_compare(kg, text):
    """'TOEIC 750'처럼 받은 시험·점수를 원문 기준 행과 비교한 줄들. 틀릴 수 없을 때만 비교한다:
    받은 글이 '표의 시험 이름 하나 + 숫자 하나'이고, 그 이름의 행이 하나뿐이며, 그 행의 점수 칸이 숫자 하나일 때. 그 밖에는 표(근거)만 준다."""
    cond = kg.nodes.get(kg.slot_tables.get('english_test'))
    if not cond:
        return []
    num = re.findall(r'\d+(?:\.\d+)?', text)
    key = _compact(re.sub(r'\d+(?:\.\d+)?', ' ', text).replace('점', ' '))
    # 한 칸에 기준이 둘('494(New TEPS: 264)')이면 받은 점수를 그 이름의 기준과, 이름이 겹치면 둘 다와 비교한다
    two = _two_scores(cond)
    if len(num) == 1 and any(key == k for k, _name, _score in two):
        near = [(name, score) for k, name, score in two if k == key or k.endswith(key)]
        unsure = {'어느 시험인지': '질문에 적힌 이름으로는 두 기준 가운데 어느 시험인지 정해지지 않음'}
        return [{**_score_row(name, num[0], score), **(unsure if len(near) > 1 else {})} for name, score in near]
    rows = [r for r in cond.get('member_rows') or [] if _compact(_cell(r, '명칭')) == key]
    if len(rows) == 1 and len(num) == 1:
        score = _SCORE_CELL.fullmatch(str(_cell(rows[0], '점수')))
        if score:
            return [_score_row(str(_cell(rows[0], '명칭')), num[0], score.group(1))]
    return _grade_compare(cond, text)


def _score_row(name, got, standard):
    """받은 점수와 표의 기준 점수(둘 다 숫자 글)를 비교한 줄."""
    if float(got) > float(standard):
        result = '기준 점수보다 높음'
    elif float(got) == float(standard):
        result = '기준 점수와 같음 (표에 이상·초과 표현은 없음)'
    else:
        result = '기준 점수보다 낮음'
    return {'영어 시험': name, '받은 점수': got, '표의 기준 점수': standard, '비교': result}


# '494(New TEPS: 264)' — 앞은 표의 시험 이름, 괄호는 다른 판의 기준
_TWO_CELL = re.compile(r'\s*(\d+(?:\.\d+)?)\s*\(\s*([A-Za-z][A-Za-z \-]*?)\s*:\s*(\d+(?:\.\d+)?)\s*\)\s*')


def _two_scores(cond):
    """한 칸에 기준이 둘인 행 → [(견줄 이름, 보일 이름, 기준 점수)…]."""
    out = []
    for r in cond.get('member_rows') or []:
        name = str(_cell(r, '명칭'))
        m = _TWO_CELL.fullmatch(str(_cell(r, '점수')))
        if m:
            out += [(_compact(name), name, m.group(1)), (_compact(m.group(2)), m.group(2), m.group(3))]
    return out


_GRADE_CELL = re.compile(r'\s*([A-Za-z][A-Za-z0-9]*)\s*(\([^)]*\))?\s*')  # 등급 칸('IM1(Intermediate Mid)')의 등급 글자


def _grade_compare(cond, text):
    """등급으로 적힌 칸(OPIc 'IM1(Intermediate Mid)'): 받은 글이 '표의 시험 이름(행 하나뿐) + 등급'이고 그 등급이 칸의 등급과 같을 때만 '기준 등급과 같음'.
    등급끼리의 높고 낮음은 원문에 순서가 없어 비교하지 않는다."""
    got = _compact(text)
    hits = []
    for r in cond.get('member_rows') or []:
        name = str(_cell(r, '명칭'))
        if _compact(name) and got.startswith(_compact(name)):
            hits.append((len(_compact(name)), name, r))
    if not hits:
        return []
    longest = max(size for size, _name, _row in hits)
    best = [h for h in hits if h[0] == longest]
    if len(best) != 1:
        return []
    size, name, r = best[0]
    cell = _GRADE_CELL.fullmatch(str(_cell(r, '점수')))
    if not cell or not got[size:] or _compact(cell.group(1)) != got[size:]:
        return []
    return [
        {
            '영어 시험': name,
            '받은 성적': str(text).strip(),
            '표의 기준 등급': cell.group(1),
            '비교': '표의 기준 등급과 같음 (등급끼리의 높고 낮음은 프로그램이 비교하지 않음)',
        }
    ]


def _num_req(kg, r):
    """이 교육과정에 적용되는 'N학점' 요건인가."""
    a = kg.nodes[r]['attrs']
    return kg.nodes[r]['kind'] == '요건' and kg.applies(r) and type(a.get('value')) is int and a.get('unit') == '학점'


def _sum_parts(kg, r):
    """'합계' 연결로 r에 들어가는 요건 전체(여러 단계)."""
    out = set()
    for c in kg.sources(r, '합계'):
        out |= {c} | _sum_parts(kg, c)
    return out


def credit_compare(kg, credits, roots):
    """학생이 말한 영역별 학점을 그 영역의 학점 요건과 비교한 줄들. 비교한 요건을 roots에 더한다.
    ① 영역마다: 기준 이상 요건과의 부족 학점 ② 상한 요건: 인정 학점·초과 학점
    ③ 둘 이상 말했거나 다른 학점 요건을 함께 골랐으면: 인정 학점 합계와 그 요건들의 차이
       (말한 영역들의 요건이 '합계' 연결로 모두 들어가는 요건, 그리고 직접 고른 학점 요건)"""
    attrs = lambda r: kg.nodes[r]['attrs']
    out, given, total, compared = [], [], 0, set()
    cap = kg.by_role('credit_cap')
    for c in credits:
        area, amount = c.get('area'), c.get('amount')
        if area not in kg.nodes or type(amount) is not int:
            continue
        counted = amount
        reqs = [r for r in kg.targets(area, '요건') if _num_req(kg, r)]
        minimums = [r for r in reqs if attrs(r).get('op') == '이상']
        whole = max(minimums, key=lambda r: attrs(r)['value']) if minimums else None
        for r in reqs:
            if r == whole:
                given.append(r)
            if r == cap:
                limit = attrs(r)['value']
                counted = min(amount, limit)
                out.append(
                    {
                        '계산': '교양 인정 학점',
                        '입력 교양 학점': amount,
                        '교양 인정 상한': limit,
                        '인정 학점': counted,
                        '상한을 넘는 학점': max(0, amount - limit),
                    }
                )
            elif r == whole:
                out.append({'영역': kg.name(area), '입력 학점': amount, **_shortfall(kg, r, amount)})
        total += counted
        roots += reqs
        compared |= set(reqs)
    if not given:
        return out
    picked = [r for r in roots if r in kg.nodes and _num_req(kg, r) and r not in given and r not in compared]
    covering = [r for r in kg.nodes if _num_req(kg, r) and len(credits) > 1 and set(given) <= _sum_parts(kg, r)]
    for r in dict.fromkeys(covering + picked):
        if attrs(r).get('op') != '이상':
            continue
        capped = total < sum(c.get('amount') or 0 for c in credits)
        title = '말한 학점의 합계와 요건 비교' + (' (교양은 인정 상한까지만 셈)' if capped else '')
        out.append({'계산': title, '인정 학점 합계': total, **_shortfall(kg, r, total)})
    return out


def _shortfall(kg, r, amount):
    """요건 r의 기준과 amount가 모자란 학점."""
    value = kg.nodes[r]['attrs']['value']
    return {'요건': kg.name(r), '기준': value, '부족 학점': max(0, value - amount)}


def named_table_rows(kg, text, evidence):
    """질문이 표의 행 이름을 그대로 말했으면(6행까지) 그 행을 표 이름·쪽과 함께 evidence에 더한다."""
    from ..understanding.course_mentions import title_pattern

    by_label = {}
    comparison_tables = evidence.get('selected_tables_for_historical_comparison')
    for nid, node in kg.nodes.items():
        if comparison_tables is not None and nid not in comparison_tables:
            continue
        if not kg.applies(nid):
            continue
        for row in node.get('member_rows', []):
            label = row['values'].get('원문 행 명칭')
            if isinstance(label, str) and len(label) > 1:
                by_label.setdefault(label, []).append((nid, row))
    labels = {m['title'] for m in title_pattern(tuple(sorted(by_label))).finditer(text)} if by_label else set()
    matches = [(nid, row) for label in sorted(labels) for nid, row in by_label[label]]
    if not 0 < len(matches) <= 6:
        return
    for nid, row in matches:
        data = {'종류': '표의 행', '항목': kg.name(nid), '행': [row['values']], '출처': [f"PDF {row['page']}쪽"]}
        if len(json.dumps(data, ensure_ascii=False)) > 2000:
            continue
        if comparison_tables is None:
            evidence['items'].append(data)
        else:
            group = f"{kg.curriculum['연도']} 교육과정 선택 항목 (대조용)"
            evidence['groups'].setdefault(group, []).append(data)
        if nid not in evidence['node_ids']:
            evidence['node_ids'].append(nid)
