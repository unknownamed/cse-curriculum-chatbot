"""2단계 근거: 고른 항목을 지식그래프에서 펼치고, 고르기 모델이 쓴 조회문을 읽기 전용으로 실행한다."""

import time

from ..added_documents import companion_documents, document_mode
from ..knowledge import broken_query, evidence_expander, neo4j_store
from ..rules import follow_up_rules
from . import understand

ANSWERABLE = ('LOOKUP', 'PERSONAL', 'NO_EVIDENCE', 'CLARIFY')  # 자료를 찾아보는 경로


def run(service, turn):
    kg, sel = service.kg, turn.selection
    understand.fill_empty(kg, turn)
    document_mode.nearby(kg, sel, turn.utterance)
    companion_documents.siblings(kg, sel)
    turn.lent = companion_documents.find(kg, service.companions, sel, turn.utterance)
    began = time.perf_counter()
    turn.evidence = _expand(kg, turn)
    turn.timings['expand_seconds'] = round(time.perf_counter() - began, 4)
    if sel['route'] in ANSWERABLE:
        _query(service, turn)
    turn.route = _route(turn)
    sel['answer_route'] = turn.route


def _expand(kg, turn):
    sel = turn.selection
    if sel['route'] in ANSWERABLE:
        evidence = evidence_expander.expand(kg, sel)
    else:
        evidence = {'items': [], 'relations': [], 'computed': [], 'node_ids': []}
    if sel['route'] == 'LOOKUP':
        evidence_expander.named_table_rows(kg, turn.utterance, evidence)
    if turn.lent:
        companion_documents.lend(evidence_expander, turn.lent, evidence, turn.utterance)
    overview = kg.by_role('grad_overview')
    if sel['route'] == 'PERSONAL' and overview and overview not in evidence['node_ids']:
        # 개인 판정을 청한 질문에는 졸업요건 전체를 일반 안내로 붙인다
        wider = {**sel, 'nodes': [overview] + sel['nodes']}
        wider.pop('scope_select', None)
        evidence = evidence_expander.expand(kg, wider)
        if wider.get('scope_select'):
            sel['scope_select'] = wider['scope_select']
        else:
            sel.pop('scope_select', None)
    return evidence


def items_of(evidence):
    """근거의 항목 전부(대조용 묶음에 든 것도)."""
    return evidence['items'] + [item for group in (evidence.get('groups') or {}).values() for item in group]


def other_year_group(evidence):
    """자료 연도와 다른 교육과정을 물었을 때 펼치기가 만든 '…(대조용)' 묶음의 이름."""
    return next((label for label in (evidence.get('groups') or {}) if '대조용' in label), None)


def _query(service, turn):
    """조회 결과는 모델이 쓴 조회문의 결과라 '계산'이 아니라 '그래프 조회' 칸으로 준다. 실행하지 못했으면 결과가 없다고 알린다."""
    sel = turn.selection
    if not sel.get('cypher_blocked') and broken_query.problem(sel.get('cypher')) == broken_query.REPEATED_COLUMNS:
        fixed = broken_query.without_repeated_columns(sel['cypher'])
        if fixed:
            sel['cypher_broken_fixed'] = {
                '원래 쿼리': sel['cypher'],
                '고친 쿼리': fixed,
                '이유': '같은 RETURN 칸 되풀이로 끊김 — 잘린 끝 칸을 빼고 같은 칸을 하나로',
            }
            sel['cypher'] = fixed
    if sel.get('cypher_blocked'):
        turn.query_views = _failed(
            sel.get('cypher_meaning') or sel['cypher'],
            sel['cypher_blocked'].get('이유') or '조회 조건의 학년이 대화에 없음 — 조회하지 않음',
        )
    elif sel.get('cypher') and broken_query.problem(sel['cypher']):
        sel['cypher_broken'] = broken_query.problem(sel['cypher'])
        turn.query_views = _failed(
            sel.get('cypher_meaning') or '그래프 조회',
            '조회 문장이 같은 내용을 되풀이하다 끊겨 실행하지 않음 — 조회 결과가 없음',
        )
    elif sel.get('cypher'):
        began = time.perf_counter()
        _run_query(service, turn)
        turn.timings['cypher_seconds'] = round(time.perf_counter() - began, 4)


def _failed(asked, why):
    return [{'조회한 것': asked, '실패': why}] * 2


def _run_query(service, turn):
    kg, sel = service.kg, turn.selection
    result = _execute(service, sel['cypher'])
    if result and '오류' not in result and result.get('경고'):
        result = broken_query.without_missing_columns(result, kg) or result
    result, expand_again = follow_up_rules.among_rows(kg, sel, result)
    sel['cypher_result'] = result
    if document_mode.after_query(
        kg, sel, turn.utterance, result
    ):  # 올린 자료에서 조회가 0줄이면 낱말로 찾은 항목을 펼친다
        result, expand_again = None, True
    if expand_again:
        sel.pop('scope_select', None)
        turn.evidence = evidence_expander.expand(kg, sel)
        if sel['route'] == 'LOOKUP':
            evidence_expander.named_table_rows(kg, turn.utterance, turn.evidence)
    names = {item.get('항목') for item in items_of(turn.evidence) if isinstance(item, dict)}
    if expand_again and turn.lent:
        companion_documents.lend(evidence_expander, turn.lent, turn.evidence, turn.utterance)
    if result and '오류' not in result and not result.get('경고'):
        try:
            turn.query_views = _views(kg, turn, result, names)
            turn.query_ok = True
        except Exception as error:
            sel['cypher_result'] = dict(result, 펼치기_오류=type(error).__name__)
            turn.query_views = None
    elif result:
        turn.query_views = _failed(
            sel.get('cypher_meaning') or sel['cypher'], '조회를 실행하지 못함 — 조회 결과가 없음'
        )


def _execute(service, query):
    kg = service.kg
    try:
        if service.cypher_driver is None:
            service.cypher_driver = neo4j_store.connect()
        # 같은 Neo4j에 다른 판이 다른 그래프를 올렸을 수 있어 요청마다 확인한다
        neo4j_store.ensure_loaded(
            kg, service.cypher_driver, neo4j_store.graph_hash(service.graph_path_used) + ':' + kg.curriculum['id']
        )
        return neo4j_store.run(service.cypher_driver, query, kg=kg)
    except Exception as error:
        service.cypher_driver = None
        return {'쿼리': query, '오류': 'NEO4J_UNAVAILABLE:' + type(error).__name__}


def _views(kg, turn, result, names):
    sel, evidence = turn.selection, turn.evidence
    views = [
        evidence_expander.query_view(
            kg, sel, result, full=full, year_scope=evidence.get('year_scope'), in_evidence=names, asked=turn.utterance
        )
        for full in (True, False)
    ]
    # 다른 교육과정을 물은 질문이면 조회 결과도 자료 연도의 값이라는 것을 함께 적는다
    status = next(
        (
            item['적용 상태']
            for label, group in (evidence.get('groups') or {}).items()
            if '대조용' in label
            for item in group
            if item.get('적용 상태')
        ),
        None,
    )
    applied = {'적용 상태': status} if status else {}
    if not other_year_group(evidence):
        return views
    head = {
        '항목': '그래프 조회 결과',
        '종류': '조회 결과',
        '조회한 자료': '%d학년도 교육과정 자료' % kg.curriculum['연도'],
        '실행한 조회': sel['cypher'],
    }
    return [{**head, **{k: v for k, v in view.items() if k != '조회한 것'}, **applied} for view in views]


def _route(turn):
    """'근거 없음'으로 골랐어도 고른 항목의 근거나 조회 결과가 있으면 그것으로 답한다."""
    sel, views = turn.selection, turn.query_views
    found = bool(views and (views[0].get('결과 수') or views[0].get('결과')))
    return 'LOOKUP' if sel['route'] == 'NO_EVIDENCE' and (items_of(turn.evidence) or found) else sel['route']
