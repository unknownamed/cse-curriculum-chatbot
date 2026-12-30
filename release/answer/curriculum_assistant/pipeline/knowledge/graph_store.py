"""지식그래프 파일(graph_v2.private.json)을 읽어 노드·연결·주장·과목 색인을 만든다. 읽기 전용이며 서비스와 거의 모든 단계가 kg로 받아 쓴다."""

from collections import defaultdict
from pathlib import Path
import hashlib
import json


class KG:
    """지식그래프 하나와, 그 안에서 답할 교육과정 하나."""

    def __init__(self, path, curriculum=None):
        """curriculum: 그래프에 실린 교육과정의 id. 주지 않으면 첫째."""
        raw = Path(path).read_bytes()
        self.sha256 = hashlib.sha256(raw).hexdigest()
        g = json.loads(raw)
        self.topics = {t['id']: t for t in g['topics']}
        self.slots = {x['id']: x for x in g.get('slots', [])}  # 조건 칸 정의(값 목록은 그래프가 가진다)
        self.nodes = {n['id']: n for n in g['nodes']}
        # 지시문·안내문에 들어가는 교육과정 이름은 여기서만 온다
        self.curricula = {c['id']: c for c in g['curricula']}
        self.curriculum = self.curricula[curriculum] if curriculum else next(iter(self.curricula.values()))
        self.out, self.inn = defaultdict(list), defaultdict(list)
        for e in g['edges']:
            self.out[e['src_node']].append(e)
            self.inn[e['dst_node']].append(e)
        # 과목 색인의 키는 노드 ID에서 'C.'를 뗀 것. 보통은 학수번호와 같지만, 원문에서 두 과목이 같은 번호(GEA8617)로 인쇄된 곳이 있어 학수번호로 묶지 않는다.
        # 인쇄된 학수번호는 attrs.code에 있다.
        self.courses = {n['id'][2:]: n for n in self.nodes.values() if n['kind'] == '과목'}
        # 노드마다 그 노드를 대상으로 하는 주장(대상·관계·값·조건·근거)
        self.ontology = g.get('ontology') or {}
        self.claims = defaultdict(list)
        for c in g.get('claims', []):
            for t in c['대상']:
                self.claims[t].append(c)
        self.concepts = [n for n in g['nodes'] if n['kind'] != '과목']
        # 계산에 쓰는 항목은 ID가 아니라 역할(attrs.role)로, 조건 표는 조건 칸 이름(attrs.slot)으로 찾는다
        self.roles = {}
        for n in self.concepts:
            if n['attrs'].get('role'):
                self.roles.setdefault(n['attrs']['role'], n['id'])
        self.slot_tables = {n['attrs']['slot']: n['id'] for n in self.concepts if n['attrs'].get('slot')}
        # 이 챗봇 전공유형의 계열
        prog = self.roles.get('program')
        self.program_fields = {e['dst_node'] for e in self.out[prog] if e['type'] == '해당 계열'} if prog else set()

    def column_names(self, nid):
        """과목 노드의 원문 값 칸 이름 {원천 속성 ID: 칸 이름}. 표마다 원문 칸 머리가 달라(교양 표 '이론', 전공 표 '개설 학년') 코드는 속성 ID로 찾고 이름은 그래프에서 읽는다."""
        if not hasattr(self, '_columns'):
            self._columns = {}
        if nid not in self._columns:
            self._columns[nid] = {
                f['source']['property_id']: f['label']
                for f in self.nodes[nid]['facts']
                if f['source'].get('property_id') and not f.get('cited')
            }
        return self._columns[nid]

    def column_value(self, nid, pid):
        """과목 노드의 원천 속성 ID 칸 값. 없으면 None."""
        return next(
            (
                f['value']
                for f in self.nodes[nid]['facts']
                if f['source'].get('property_id') == pid and not f.get('cited')
            ),
            None,
        )

    def applies(self, nid):
        """그 항목이 지금 교육과정에 적용되는가."""
        return self.curriculum['id'] in self.nodes[nid]['applies']

    def by_role(self, role):
        """그 역할을 맡은 항목의 id. 없으면 None."""
        return self.roles.get(role)

    def name(self, nid):
        """항목 이름. 없는 id면 id 그대로."""
        return self.nodes[nid]['name'] if nid in self.nodes else nid

    def targets(self, nid, *types):
        """nid에서 그 관계들로 나가 닿는 항목 id들."""
        return [e['dst_node'] for e in self.out[nid] if e['type'] in types]

    def sources(self, nid, *types):
        """그 관계들로 nid에 닿는 항목 id들."""
        return [e['src_node'] for e in self.inn[nid] if e['type'] in types]

    def topic_path(self, tid):
        """'졸업요건 > 교양'처럼 위 주제부터 이은 이름."""
        t = self.topics[tid]
        return (self.topic_path(t['parent']) + ' > ' if t['parent'] else '') + t['name']
