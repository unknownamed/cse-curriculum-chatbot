"""기본 그래프 + 켜진 확장 층 → 교육과정별 그래프 보기.

규칙
- 켜진 층이 없는 교육과정은 None을 돌려준다 → 서비스는 기본 그래프 파일을 그대로 쓴다(글자까지 같은 입력).
- 기본 교육과정(그래프 등록부의 첫 줄, 지금 CE.2026.SINGLE)에 붙는 층: 기본 그래프 전체 + 층의 새 항목·연결·주장.
  층이 기존 항목에 붙인 원문 값(node_facts)은 그 항목의 facts 뒤에 덧붙인다(기존 값은 고치지 않음).
- 새 교육과정(다른 학과·연도·전공유형) 층: 그 교육과정에 적용되는 항목만 담은 보기. 고르기 메뉴의 길이가 교육과정 하나 크기로 유지된다. 기본 교육과정 항목은 넣지 않는다.
- 등록부 글(지시문·안내문에 들어가는 '이름'·'안내')은 그 교육과정 줄에서 온다. 기본 교육과정에 층이 붙으면 '자료' 안내에 추가 자료 이름을 덧붙인다."""

from copy import deepcopy
import hashlib, json
from pathlib import Path

LAYER_CONTRACT = 'PDF_EXTENSION_LAYER_V1'
META_KEYS = (
    'contract',
    'source_catalog_sha256',
    'staff_md_sha256',
    'spec_sha256',
    'transition_table_sha256',
    'slots',
    'ontology',
)


def base_curriculum_id(base):
    return base['curricula'][0]['id']


def curriculum_entry(scope, title, base):
    """관리자가 입력한 범위(학과·연도·전공유형)로 등록부 한 줄. 기본 교육과정과 같은 범위면 기본 줄을 그대로 쓴다."""
    b = base['curricula'][0]
    if scope.get('문서'):  # 교육과정이 아닌 문서: 학과·연도 대신 이름 하나
        name = scope['문서'].strip()
        more = {'기존에 더함': True} if scope.get('더하기') else {}  # 학생이 고르는 자료 목록에는 보이지 않음(serving)
        return {
            'id': ('XADD.%s' if more else 'XDOC.%s') % hashlib.sha256(name.encode()).hexdigest()[:8].upper(),
            '학과': name,
            '연도': int(scope['연도']),
            '전공유형': '문서',
            '이름': name,
            '짧은 이름': name,
            '줄임': name,
            '범위 밖 학생': '이 문서와 무관한 대상',
            '안내': {
                '자료': '관리자가 추가한 자료: %s' % title,
                '답할 수 있는 것': '"%s"에 적힌 내용' % name,
                '답하지 않는 것': '이 문서에 없는 내용',
            },
            '근거 없음 자료': name,
            '추가 자료': True,
            '일반 문서': True,
            **more,
        }
    if not scope.get('따로') and (scope['학과'], int(scope['연도']), scope['전공유형']) == (
        b['학과'],
        b['연도'],
        b['전공유형'],
    ):
        return deepcopy(b)
    dept, year, kind = scope['학과'].strip(), int(scope['연도']), scope['전공유형'].strip()
    code = 'X%s.%d.%s' % (
        hashlib.sha256(dept.encode()).hexdigest()[:6].upper(),
        year,
        hashlib.sha256(kind.encode()).hexdigest()[:4].upper(),
    )
    name = '%d학년도 %s %s' % (year, dept, kind)
    if (dept, year, kind) == (b['학과'], b['연도'], b['전공유형']):
        code += '.PDF'
        name += ' (올린 PDF만)'  # 기본 자료와 섞지 않고 따로
    return {
        'id': code,
        '학과': dept,
        '연도': year,
        '전공유형': kind,
        '이름': name,
        '짧은 이름': '%s %s' % (dept, kind),
        '줄임': '%s %s' % (dept, kind),
        '범위 밖 학생': '%s 학생이 아닌 학생(다른 학과·다른 전공유형 학생)' % ('%s %s' % (dept, kind)),
        '안내': {
            '자료': '관리자가 추가한 자료: %s' % title,
            '답할 수 있는 것': '%s 학생에 대해 추가 자료(%s)에 적힌 요건·과목·규정' % (name, title),
            '답하지 않는 것': '추가 자료에 없는 내용, 다른 학과·전공유형 학생의 요건, 학생 개인 이수 기록에 따른 졸업 판정',
        },
        '근거 없음 자료': '관리자가 추가한 자료(%s)' % title,
        '추가 자료': True,
    }


def _append_material(entry, titles):
    entry = deepcopy(entry)
    if titles and not entry.get('추가 자료'):
        extra = ', '.join(titles)
        entry['안내'] = dict(entry['안내'], 자료=entry['안내']['자료'] + ' · 관리자가 추가한 자료: ' + extra)
        entry['근거 없음 자료'] = entry['근거 없음 자료'] + ' · 추가 자료(' + extra + ')'
    return entry


def compose(base, layers, curriculum_id):
    """그 교육과정의 그래프 보기(dict). 그 교육과정에 켜진 층이 없으면 None."""
    mine = [l for l in layers if l['curriculum']['id'] == curriculum_id]
    if not mine:
        return None
    base_id = base_curriculum_id(base)
    if curriculum_id == base_id:
        g = deepcopy(base)
        g['curricula'] = [_append_material(base['curricula'][0], [l['title'] for l in mine])] + deepcopy(
            base['curricula'][1:]
        )
    else:
        g = {k: deepcopy(base[k]) for k in META_KEYS if k in base}
        g.update(topics=[], nodes=[], edges=[], claims=[], curricula=[deepcopy(mine[0]['curriculum'])])
    nodes = {n['id']: n for n in g['nodes']}
    for l in mine:
        assert l.get('contract') == LAYER_CONTRACT, 'LAYER_CONTRACT'
        g['topics'].append(deepcopy(l['topic']))
        for n in l['nodes']:
            if n['id'] in nodes:
                raise ValueError('LAYER_NODE_ID_TAKEN:' + n['id'])
            n = deepcopy(n)
            g['nodes'].append(n)
            nodes[n['id']] = n
        for nid, facts in (l.get('node_facts') or {}).items():
            if nid not in nodes:
                raise ValueError('LAYER_MERGE_TARGET_MISSING:' + nid)
            nodes[nid]['facts'] = nodes[nid]['facts'] + deepcopy(facts)
        g['edges'] += deepcopy(l['edges'])
        g['claims'] += deepcopy(l['claims'])
    if 'claims_sha256' in base:
        g['claims_sha256'] = hashlib.sha256(
            json.dumps(g['claims'], ensure_ascii=False, sort_keys=True).encode()
        ).hexdigest()
    g['extension_layers'] = [{'layer_id': l['layer_id'], 'title': l['title'], 'sha256': layer_digest(l)} for l in mine]
    return g


def layer_digest(layer):
    return hashlib.sha256(json.dumps(layer, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def curricula(base, layers):
    """등록된 교육과정 목록(기본 + 켜진 층의 새 교육과정), 차례 유지."""
    out = [deepcopy(base['curricula'][0])]
    for l in layers:
        if all(c['id'] != l['curriculum']['id'] for c in out):
            out.append(deepcopy(l['curriculum']))
    return out


def write_views(base_path, layers, out_dir):
    """교육과정마다 쓸 그래프 파일 경로. 층이 없는 교육과정(기본)은 기본 그래프 파일 경로 그대로."""
    base_path = Path(base_path)
    base = json.loads(base_path.read_bytes())
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {}
    for c in curricula(base, layers):
        g = compose(base, layers, c['id'])
        if g is None:
            paths[c['id']] = base_path
            continue
        raw = json.dumps(g, ensure_ascii=False, indent=1).encode('utf-8')
        p = out_dir / ('%s.%s.json' % (c['id'], hashlib.sha256(raw).hexdigest()[:16]))
        if not p.exists():
            tmp = p.with_suffix('.tmp')
            tmp.write_bytes(raw)
            tmp.replace(p)
        paths[c['id']] = p
    return paths
