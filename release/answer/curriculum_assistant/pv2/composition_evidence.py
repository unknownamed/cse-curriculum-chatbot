"""Translate absent attributes into source metadata only in the writer's copy of retrieved evidence."""
import re
from . import expand

def source_limit_index(kg):
    index = {}
    for nid, claims in kg.claims.items():
        settled = [c for c in claims if c['해결'] == '정함']
        if not settled or not all(isinstance(c['값'], bool) and c['관계'].endswith('있음') for c in settled):
            continue
        predicates = {c['관계'] for c in settled}
        for c in claims:
            if c['해결'] == expand.OPEN_RES and c['관계'] not in predicates and not c.get('조건'):
                name = kg.name(nid)
                line = expand.claim_line(expand.claim_row(kg, c))
                index[(name, line)] = {'대상': c.get('세부') or name, '속성': c['관계']}
    return index


def apply_source_limits(note, index):
    for group in note.values():
        if not isinstance(group, list):
            continue
        for item in group:
            if not isinstance(item, dict) or expand.OPEN_KEY not in item:
                continue
            limits, remaining = [], []
            for line in item[expand.OPEN_KEY]:
                limit = index.get((item.get('항목'), line)) if isinstance(line, str) else None
                if limit is None:
                    remaining.append(line)
                else:
                    limits.append(limit)
            if limits:
                item['출처에서 확인할 수 없는 세부 항목'] = limits
                if remaining:
                    item[expand.OPEN_KEY] = remaining
                else:
                    del item[expand.OPEN_KEY]



# A conservative projection of the selector's own paraphrase. Missing or mixed
# intent leaves the evidence intact. The model still selects the entity and
# writes the answer; this view supplies only the property it asked to read.
_PRESENCE = re.compile(r'존재\s*(?:여부|유무|하(?:는지|나요|는가|느냐))|유무|(?:^|\s)(?:있는지|있는가|있느냐|있나요|있나)[\s?.요를을]')
_MORE = re.compile(r'무엇|어디|어떻|어떤|몇\s*(?:개|학점|회)|얼마|세부|구체|조항|내역|내용|방법|목록|절차|위치|여부와|여부뿐|있는지와|있는지[도,]|있다면|있으면|알려\s*주.+(?:그리고|또)')


def presence_index(kg):
    result = {}
    for nid, claims in kg.claims.items():
        settled = [c for c in claims if c['해결'] == '정함']
        if len(settled) != 1:
            continue
        c = settled[0]
        if (not isinstance(c['값'], bool) or not c['관계'].endswith(' 있음') or c.get('조건')
                or any(other['관계'] == c['관계'] and other['해결'] != '정함' for other in claims)):
            continue
        result[nid] = kg.name(nid), c['관계'].removesuffix(' 있음').split()[-1]
    return result


def project_requested_relation(note, selection, index):
    resolved = selection.get('question_resolved') or ''
    if not _PRESENCE.search(resolved + ' ') or _MORE.search(resolved) or _MORE.search(note.get('질문', '')):
        return
    if (selection.get('route') != 'LOOKUP' or selection.get('slots') or selection.get('courses')
            or selection.get('list_courses') or selection.get('cypher') or note.get('계산')):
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
    row = candidates[0]
    # Keep the actual claim, its scope and original citation, including a false
    # value if that is what the source says. No academic values are synthesized.
    note['근거'] = [{k: v for k,v in row.items() if k in ('조회 경로','항목','종류','원문이 정한 것','원문','출처')}]
    note.pop('관계', None)
