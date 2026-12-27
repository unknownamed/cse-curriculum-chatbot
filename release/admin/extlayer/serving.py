"""답변 쪽 연결: 교육과정마다 '기본 그래프 + 켜진 확장 층' 그래프로 만든 패키지 Service를 들고, 확장이 바뀌면(registry generation)
새 Service를 만들어 준비 질문(채점 안 함)으로 고르기 앞부분 상태를 미리 만든 뒤 바꿔 끼운다. 바꾸는 동안 학생 질문은 옛 Service로 답한다.
확장이 하나도 없으면 기본 교육과정 Service는 처음 만든 것(기본 그래프 파일 그대로) 하나뿐이다.
lock: 학생 질문(service.query)과 준비 질문이 같은 Neo4j(한 번에 그래프 하나)를 번갈아 쓰지 않게 함께 잡는 잠금.
view(): 질문 하나가 쓸 Service·그래프 해시·판 번호를 한 번에 잡는다(P253 — 답하는 사이에 버전이 바뀌어도 답에 붙는 번호는 실제로 쓴 것).
after_swap: 바꿔 끼운 뒤 부르는 일(옛 앞부분 상태 파일 정리, P248). 지금 쓰는 Service들과 처음 Service를 넘긴다. 실패해도 바꿔 끼운 것은 그대로."""
import threading, time


class Extensions:
    def __init__(self, store, make_service, base_service, warm=None, on_event=lambda *a, **k: None, after_swap=None):
        self.store, self.make, self.warm, self.event = store, make_service, warm, on_event
        self.after_swap = after_swap
        self.lock = threading.RLock()
        self.base_id = store.base['curricula'][0]['id']
        self.base_service = base_service      # 기본 그래프 파일 그대로의 Service(빼기로 층이 다 빠지면 이것을 다시 씀 → 처음과 같은 객체)
        self.current = {'generation': None, 'services': {self.base_id: base_service}, 'paths': {self.base_id: store.base_path},
                        'curricula': [store.base['curricula'][0]]}
        self.state = {'status': 'READY', 'generation': None, 'error': None, 'updated': time.time()}
        self._refresh_lock = threading.Lock()

    def pick(self, curriculum_id=None):
        return (self.view(curriculum_id) or self.view(None))['service']

    def view(self, curriculum_id=None):
        """지금 켜진 버전에서 그 교육과정의 {'service', 'curriculum_id', 'graph_sha256', 'generation'}(None이면 기본). 없는 교육과정이면 None."""
        cur = self.current
        cid = curriculum_id or self.base_id
        svc = cur['services'].get(cid)
        return None if svc is None else {'service': svc, 'curriculum_id': cid, 'graph_sha256': svc.graph_sha, 'generation': cur['generation']}

    def curricula(self):
        return [{'id': c['id'], '이름': c['이름'], '추가 자료': bool(c.get('추가 자료'))} for c in self.current['curricula']]

    def refresh(self, warm=True):
        """registry가 바뀌었으면 Service를 다시 만든다. 이미 같은 generation이면 아무것도 하지 않음."""
        with self._refresh_lock:
            gen = self.store.registry()['generation']
            if gen == self.current['generation']:
                return False
            self.state = {'status': 'BUILDING', 'generation': gen, 'error': None, 'updated': time.time()}
            try:
                gen, paths, curricula = self.store.views()
                services = {}
                for cid, path in paths.items():
                    if self.current['paths'].get(cid) == path and cid in self.current['services']:
                        services[cid] = self.current['services'][cid]      # 같은 그래프 파일이면 그대로
                        continue
                    if cid == self.base_id and path == self.store.base_path:
                        services[cid] = self.base_service                    # 층이 다 빠짐 → 처음 Service 그대로(같은 입력·같은 출력)
                        continue
                    svc = self.make(path)
                    old = self.current['services'].get(cid)
                    if old is not None and hasattr(old, 'dialog'):
                        svc.dialog = old.dialog      # 같은 교육과정의 진행 중 대화 상태(학생 본인 조건)를 잇는다
                    if warm and self.warm:
                        with self.lock:
                            self.warm(svc, cid)
                    services[cid] = svc
                self.current = {'generation': gen, 'services': services, 'paths': paths, 'curricula': curricula}
                self.state = {'status': 'READY', 'generation': gen, 'error': None, 'updated': time.time(),
                              'graphs': {cid: str(p.name) for cid, p in paths.items()}}
                self.event('EXTENSIONS_SWAPPED', generation=gen, curricula=list(paths))
                if self.after_swap:
                    try:
                        self.after_swap(list(services.values()) + [self.base_service])
                    except Exception as error:
                        self.event('EXTENSION_CLEANUP_FAILED', error=type(error).__name__)
                return True
            except Exception as error:
                self.state = {'status': 'FAILED', 'generation': gen, 'error': '%s: %s' % (type(error).__name__, str(error)[:300]), 'updated': time.time()}
                self.event('EXTENSIONS_SWAP_FAILED', generation=gen, error=type(error).__name__)
                raise

    def refresh_async(self):
        def go():
            try:
                self.refresh()
            except Exception:
                pass
        threading.Thread(target=go, daemon=True).start()
