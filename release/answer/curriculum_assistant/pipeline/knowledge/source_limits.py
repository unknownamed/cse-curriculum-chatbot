"""작성 모델에 보내는 근거의 사본에서 '원문이 정하지 않은 것'의 꼴을 다듬는다. stages/compose.py가 부른다.

  apply_source_limits         있다는 것만 정해진 항목의 정하지 않은 속성을 '출처에서 확인할 수 없는 세부 항목'으로 옮긴다
  project_requested_relation  있는지만 물은 질문이면 근거를 그 주장 하나로 줄인다
source_limit_index·presence_index는 두 함수가 쓰는 색인을 그래프에서 미리 만든다."""

import re
from . import evidence_expander


def source_limit_index(kg):
    """(항목 이름, 정하지 않은 것의 글) → {'대상', '속성'}. 정한 주장이 모두 '… 있음'인 항목의, 조건 없는 정하지 않은 주장만."""
    index = {}
    for nid, claims in kg.claims.items():
        settled = [c for c in claims if c['해결'] == '정함']
        if not settled or not all(isinstance(c['값'], bool) and c['관계'].endswith('있음') for c in settled):
            continue
        predicates = {c['관계'] for c in settled}
        for c in claims:
            if c['해결'] == evidence_expander.OPEN_RES and c['관계'] not in predicates and not c.get('조건'):
                name = kg.name(nid)
                line = evidence_expander.claim_line(evidence_expander.claim_row(kg, c))
                index[(name, line)] = {'대상': c.get('세부') or name, '속성': c['관계']}
    return index


def apply_source_limits(note, index):
    """note의 근거를 제자리에서 고친다: 색인에 있는 '원문이 정하지 않은 것'의 글을 '출처에서 확인할 수 없는 세부 항목'으로 옮긴다."""
    for group in note.values():
        if not isinstance(group, list):
            continue
        for item in group:
            if not isinstance(item, dict) or evidence_expander.OPEN_KEY not in item:
                continue
            limits, remaining = [], []
            for line in item[evidence_expander.OPEN_KEY]:
                limit = index.get((item.get('항목'), line)) if isinstance(line, str) else None
                if limit is None:
                    remaining.append(line)
                else:
                    limits.append(limit)
            if limits:
                item['출처에서 확인할 수 없는 세부 항목'] = limits
                if remaining:
                    item[evidence_expander.OPEN_KEY] = remaining
                else:
                    del item[evidence_expander.OPEN_KEY]


# 고르기 모델이 풀어 쓴 질문에서 '있는지'만 묻는 말과, 그 밖의 것도 묻는 말. 뜻이 분명하지 않으면 근거를 줄이지 않는다
_PRESENCE = re.compile(
    r'존재\s*(?:여부|유무|하(?:는지|나요|는가|느냐))|유무|(?:^|\s)(?:있는지|있는가|있느냐|있나요|있나)[\s?.요를을]'
)
_MORE = re.compile(
    r'무엇|어디|어떻|어떤|몇\s*(?:개|학점|회)|얼마|세부|구체|조항|내역|내용|방법|목록|절차|위치|여부와|여부뿐|있는지와|있는지[도,]|있다면|있으면|알려\s*주.+(?:그리고|또)'
)


def presence_index(kg):
    """항목 id → (이름, 무엇이 있는지를 정한 관계의 끝 낱말). 조건 없이 '… 있음' 하나만 정해진 항목만."""
    result = {}
    for nid, claims in kg.claims.items():
        settled = [c for c in claims if c['해결'] == '정함']
        if len(settled) != 1:
            continue
        c = settled[0]
        if not isinstance(c['값'], bool) or not c['관계'].endswith(' 있음') or c.get('조건'):
            continue
        if any(other['관계'] == c['관계'] and other['해결'] != '정함' for other in claims):
            continue
        result[nid] = kg.name(nid), c['관계'].removesuffix(' 있음').split()[-1]
    return result


def project_requested_relation(note, selection, index):
    """'졸업인증제가 있는지'처럼 한 항목이 있는지만 물었으면 note의 근거를 그 항목의 주장·원문·출처만 남긴다. index: presence_index(kg)."""
    resolved = selection.get('question_resolved') or ''
    if not _PRESENCE.search(resolved + ' ') or _MORE.search(resolved) or _MORE.search(note.get('질문', '')):
        return
    if selection.get('route') != 'LOOKUP' or note.get('계산'):
        return
    if any(selection.get(k) for k in ('slots', 'courses', 'list_courses', 'cypher')):
        return
    chosen = [index[nid] for nid in selection.get('nodes', ()) if nid in index]
    if len(chosen) != 1:
        return
    name, subject = chosen[0]
    if subject not in resolved:
        return
    candidates = [row for row in note['근거'] if row.get('항목') == name and row.get('원문이 정한 것')]
    if len(candidates) != 1 or candidates[0].get('범위'):
        return
    kept = ('조회 경로', '항목', '종류', '원문이 정한 것', '원문', '출처')
    note['근거'] = [{k: v for k, v in candidates[0].items() if k in kept}]
    note.pop('관계', None)
