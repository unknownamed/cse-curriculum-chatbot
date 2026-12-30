"""확장 층·후보의 온톨로지 명세 검사. 명세는 기본 그래프와 같은 ontology_spec.py를 쓰고,
기본 PDF 전용 규칙(O13 쪽 1~19)만 그 확장 PDF의 쪽 수로 바꾼다. 확장에는 '사용자 확인' 근거를 쓰지 않는다."""

from . import ontology_spec as O

NODE_KINDS = (
    '과목',
    '규정',
    '영역',
    '요건',
    '경과조치 항목',
    '설명',
    '학생 유형',
    '과목 묶음',
    '전공유형',
    '표시 기호',
    '조건',
    '요건 묶음',
)  # neo4j_store.TABLE의 종류
CLAIM_KINDS = tuple(k for k in NODE_KINDS if k != '과목')  # 주장이 새로 만드는 대상 종류(과목은 표에서만 만든다)
SOURCE_KIND = 'PDF'
EXT_STATUS = 'ADMIN_APPROVED_EXTRACTION'
SOURCE_ONLY, SOURCE_ONLY_STATUS = (
    '규정 원문 출처',
    'REGISTERED',
)  # 출처(문서·쪽)만 남기는 값: 답 코드가 REGISTERED 값은 근거 값으로 보이지 않고 출처만 읽는다. 이름은 고르기 메뉴가 빼는 머리(selection.TABLE_SKIP)로 시작
COURSE_ATTRS = ('code', 'part', 'classification', 'credits')


def check_claim(c, nodes, pages):
    """주장 하나의 문제 목록(빈 목록이면 통과)."""
    probs = [p for p in O.check_claim(c, nodes) if p[0] != 'O13_PDF_PAGE']
    for s in c.get('근거') or []:
        if s[0] != SOURCE_KIND:
            probs.append(('E1_SOURCE_NOT_EXTENSION_PDF', c.get('id'), s))
        elif not (isinstance(s[1], int) and 1 <= s[1] <= pages):
            probs.append(('E2_PAGE_OUT_OF_DOCUMENT', c.get('id'), s))
    if c.get('해결', '정함') == '정함' and c.get('값') is None:
        probs.append(('E3_SETTLED_WITHOUT_VALUE', c.get('id')))
    return probs


def check_node(n, curriculum_id):
    probs = []
    if n.get('kind') not in NODE_KINDS:
        probs.append(('N1_KIND', n.get('id'), n.get('kind')))
    if not str(n.get('name') or '').strip():
        probs.append(('N2_NAME', n.get('id')))
    if n.get('applies') != ([] if (n.get('attrs') or {}).get('outside_scope') else [curriculum_id]):
        probs.append(('N3_APPLIES', n.get('id'), n.get('applies')))
    for f in n.get('facts') or []:
        s = f.get('source') or {}
        if (
            s.get('document') != SOURCE_KIND
            or not s.get('document_label')
            or f.get('status') != (SOURCE_ONLY_STATUS if f.get('label') == SOURCE_ONLY else EXT_STATUS)
        ):
            probs.append(('N4_FACT_SOURCE', n.get('id'), f.get('label')))
    if n.get('kind') == '과목':
        a = n.get('attrs') or {}
        if any(a.get(k) in (None, '') for k in COURSE_ATTRS):
            probs.append(('N5_COURSE_ATTRS', n.get('id')))
        if not isinstance(a.get('credits'), int) or isinstance(a.get('credits'), bool):
            probs.append(('N6_COURSE_CREDITS', n.get('id'), a.get('credits')))
        if not n['id'].startswith('C.'):
            probs.append(('N7_COURSE_ID', n.get('id')))
        if str(a.get('code') or '').startswith(
            'N'
        ):  # selection.NODE_HEAD 'N:'와 첫 글자가 겹치면 고르기 메뉴 규칙(_check_heads)이 깨짐
            probs.append(('N8_COURSE_CODE_HEAD', n.get('id')))
    return probs


def check_layer(layer, view):
    """합친 그래프 보기(view)에서 그 층의 노드·연결·주장을 검사. 문제 목록."""
    nodes = {n['id']: n for n in view['nodes']}
    pages = layer['document']['pages']
    cid = layer['curriculum']['id']
    probs = []
    for n in layer['nodes']:
        probs += check_node(n, cid)
    for e in layer['edges']:
        if e['src_node'] not in nodes or e['dst_node'] not in nodes:
            probs.append(('L1_EDGE_END', e))
    for c in layer['claims']:
        probs += check_claim(c, nodes, pages)
    return probs
