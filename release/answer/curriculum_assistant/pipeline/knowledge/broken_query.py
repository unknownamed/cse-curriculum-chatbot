"""고르기 모델이 쓴 조회문(Cypher)이 되풀이로 끊겼거나 없는 속성을 돌려 달라고 한 경우."""

import re

from . import neo4j_store, query_repair

QUERY_MAX = 800  # 고르기 출력 형식에서 조회문 칸의 최대 길이
REPEATED_COLUMNS = '같은 RETURN 칸 되풀이'
REPEATED_QUERY = '같은 조회 문 되풀이'
_MISSING_PROPERTY = 'property key is not in the database'
_NAME = r'[A-Za-z_가-힣][0-9A-Za-z_가-힣]*'


def problem(query):
    """칸 끝(800자)까지 같은 내용을 되풀이하다 끊긴 조회문이면 그 종류, 아니면 None. 길기만 한 정상 조회문은 건드리지 않는다."""
    query = str(query or '')
    if len(query) < QUERY_MAX - 5:
        return None
    parts = [p.strip() for p in re.split(r';|\bUNION(?:\s+ALL)?\b', query, flags=re.I) if p.strip()]
    if len(parts) != len(set(parts[:-1])) + 1:
        return REPEATED_QUERY
    for part in parts:
        returned = re.search(r'\bRETURN\b(.*)$', part, flags=re.I | re.S)
        if returned:
            columns = [c.strip() for c in returned.group(1).split(',') if c.strip()][:-1]  # 끝 칸은 잘렸을 수 있어 뺀다
            if len(columns) != len(set(columns)):
                return REPEATED_COLUMNS
    return None


def without_repeated_columns(query):
    """되풀이된 RETURN 칸을 하나로 줄인 조회문. RETURN 앞이 온전하고 문장이 하나일 때만, 못 고치면 None."""
    query = str(query or '')
    masked = query_repair.mask(query)
    returns = list(re.finditer(r'\bRETURN\b', masked, re.I))
    if ';' in masked or re.search(r'\bUNION\b', masked, re.I) or len(returns) != 1:
        return None
    end = returns[0].end()
    head, masked_head = query[:end], masked[:end]
    if re.search(r'\b(?:ORDER\s+BY|SKIP|LIMIT)\b', masked[end:], re.I):
        return None
    unclosed = any(masked_head.count(a) != masked_head.count(b) for a, b in ('()', '[]', '{}'))
    if unclosed or re.search(r"['\"]", query_repair._STR.sub('', head)):
        return None
    columns = query_repair._top_split(query[end:])
    if len(columns) < 3:
        return None
    fixed, changed = query_repair.dedupe_return(
        head + ' ' + ', '.join(c.strip() for c in columns[:-1])
    )  # 끝 칸은 잘렸다
    return fixed if changed else None


def without_missing_columns(result, kg):
    """경고가 모두 '없는 속성'이고 그 속성이 RETURN 칸에만 쓰였으며 값이 모두 비었으면, 그 칸만 뺀 결과. 아니면 None.
    거르기·정렬에 쓴 없는 속성은 결과를 바꿀 수 있어 조회 실패로 둔다."""
    warnings = result.get('경고') or []
    if (
        not warnings
        or not all(_MISSING_PROPERTY in str(w) for w in warnings)
        or not result.get('결과')
        or not result.get('열')
    ):
        return None
    known = {p for kind in neo4j_store.PROPS for p, _type in neo4j_store.props_of(kg, kind)}
    known |= {p for p, _type in neo4j_store.COMMON + neo4j_store.CURRICULUM_YEARS}
    masked = neo4j_store._mask(result.get('쿼리') or '')
    unknown = set(re.findall(r'(?<![0-9A-Za-z_가-힣])' + _NAME + r'\.(' + _NAME + r')', masked)) - known
    if not unknown:
        return None
    dropped = [c for c in result['열'] if '.' in c and c.split('.', 1)[1] in unknown]
    if {c.split('.', 1)[1] for c in dropped} != unknown or len(dropped) == len(result['열']):
        return None
    if any(len(re.findall(r'\.' + re.escape(p) + r'(?![0-9A-Za-z_가-힣])', masked)) != 1 for p in unknown):
        return None
    if any(row.get(c) is not None for row in result['결과'] for c in dropped):
        return None
    out = {k: v for k, v in result.items() if k != '경고'}
    out['열'] = [c for c in result['열'] if c not in dropped]
    out['결과'] = [{k: v for k, v in row.items() if k not in dropped} for row in result['결과']]
    out['뺀 열'] = {'열': dropped, '이유': '그래프에 없는 속성 — 값이 모두 비어 그 열만 뺌', '경고': warnings}
    return out
