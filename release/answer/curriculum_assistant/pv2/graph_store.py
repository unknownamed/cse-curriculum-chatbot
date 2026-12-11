"""지식그래프 v2(graph_v2.private.json)를 읽어 노드·연결·과목 색인을 만든다. 읽기 전용."""
from collections import defaultdict
from pathlib import Path
import hashlib, json


class KG:
    def __init__(self, path, curriculum=None):
        raw = Path(path).read_bytes()
        self.sha256 = hashlib.sha256(raw).hexdigest()
        g = json.loads(raw)
        self.topics = {t['id']: t for t in g['topics']}
        self.slots = {x['id']: x for x in g.get('slots', [])}   # 조건 칸 정의(값 목록은 그래프가 가진다)
        self.nodes = {n['id']: n for n in g['nodes']}
        # 적용 범위 축(pv25): 그래프의 교육과정 등록부에서 하나를 고른다(지금은 하나뿐). 프로그램의 지시문·안내문에 들어가는 교육과정 이름은 여기서만 온다.
        self.curricula = {c['id']: c for c in g['curricula']}
        self.curriculum = self.curricula[curriculum] if curriculum else next(iter(self.curricula.values()))
        self.out, self.inn = defaultdict(list), defaultdict(list)
        for e in g['edges']:
            self.out[e['src_node']].append(e); self.inn[e['dst_node']].append(e)
        # [cons_20261124g] 과목 색인 키 = 노드 ID에서 'C.'를 뗀 것. 보통은 학수번호와 같다.
        # 그래프 c3(사용자 확인 제거)에서는 원문 인쇄값대로 두 과목이 GEA8617을 함께 쓴다(10쪽 수식없는물리로보는세상, 13쪽 융합프로젝트Ⅰ).
        # 학수번호로 묶으면 한 과목이 사라지므로, 뒤 행은 노드 ID(GEA8617.GENERAL_CATALOG_13_0_6)를 키로 쓴다. 인쇄 학수번호는 attrs.code 그대로.
        self.courses = {n['id'][2:]: n for n in self.nodes.values() if n['kind'] == '과목'}
        # v337(pv34): 온톨로지 주장 층 — 노드마다 그 노드를 대상으로 하는 주장(대상·관계·값·조건·근거). 문장 목록 칸은 없다
        self.ontology = g.get('ontology') or {}
        self.claims = defaultdict(list)
        for c in g.get('claims', []):
            for t in c['대상']: self.claims[t].append(c)
        self.concepts = [n for n in g['nodes'] if n['kind'] != '과목']
        # 계산 역할(그래프 attrs.role)과 조건 표(attrs.slot): 프로그램은 항목 ID가 아니라 이 색인으로 항목을 찾는다
        self.roles = {}
        for n in self.concepts:
            if n['attrs'].get('role'): self.roles.setdefault(n['attrs']['role'], n['id'])
        self.slot_tables = {n['attrs']['slot']: n['id'] for n in self.concepts if n['attrs'].get('slot')}
        # 이 챗봇 전공유형의 계열(c2까지는 사용자 확인으로 연결된 '해당 계열'. c3부터는 원문이 정하지 않아 연결이 없고 빈 집합)
        prog = self.roles.get('program')
        self.program_fields = {e['dst_node'] for e in self.out[prog] if e['type'] == '해당 계열'} if prog else set()

    def column_names(self, nid):
        """[cons_20261124h, 고칠 것 P42] 과목 노드의 원문 값 칸 이름 — {원천 속성 ID: 칸 이름}.
        칸 이름은 그래프가 가진다(값 칸 facts의 label; 그래프 c4부터 그 표의 원문 칸 머리 — 교양 표 '이론'·'개설학기'·'핵심역량',
        전공 표 '개설 학년'·'핵심역량 [주]'·'전공능력 [부]' 등, 정의는 그래프 ontology '과목표 칸'). 코드는 칸 이름을 글자로 적지 않고 속성 ID로 찾는다."""
        if not hasattr(self, '_columns'): self._columns = {}
        if nid not in self._columns:
            self._columns[nid] = {f['source']['property_id']: f['label'] for f in self.nodes[nid]['facts']
                                  if f['source'].get('property_id') and not f.get('cited')}
        return self._columns[nid]

    def column_value(self, nid, pid):
        """과목 노드의 원천 속성 ID 칸 값(없으면 None)."""
        return next((f['value'] for f in self.nodes[nid]['facts'] if f['source'].get('property_id') == pid and not f.get('cited')), None)

    def applies(self, nid):
        """그 항목이 지금 교육과정에 적용되는가(옛 scope != 'NA'와 같은 값)."""
        return self.curriculum['id'] in self.nodes[nid]['applies']

    def by_role(self, role):
        return self.roles.get(role)

    def name(self, nid):
        return self.nodes[nid]['name'] if nid in self.nodes else nid

    def targets(self, nid, *types):
        return [e['dst_node'] for e in self.out[nid] if e['type'] in types]

    def sources(self, nid, *types):
        return [e['src_node'] for e in self.inn[nid] if e['type'] in types]

    def topic_path(self, tid):
        t = self.topics[tid]
        return (self.topic_path(t['parent']) + ' > ' if t['parent'] else '') + t['name']
