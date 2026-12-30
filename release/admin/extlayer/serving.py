"""답변 쪽 연결: 교육과정마다 '기본 그래프 + 켜진 확장 층' 그래프로 만든 패키지 Service를 들고, 확장이 바뀌면(registry generation)
새 Service를 만들어 준비 질문(채점 안 함)으로 고르기 앞부분 상태를 미리 만든 뒤 바꿔 끼운다. 바꾸는 동안 학생 질문은 옛 Service로 답한다.
확장이 하나도 없으면 기본 교육과정 Service는 처음 만든 것(기본 그래프 파일 그대로) 하나뿐이다.
lock: 학생 질문(service.query)과 준비 질문이 같은 Neo4j(한 번에 그래프 하나)를 번갈아 쓰지 않게 함께 잡는 잠금.
view: 질문 하나가 쓸 Service·그래프 해시·판 번호를 한 번에 잡는다(답하는 사이에 버전이 바뀌어도 답에 붙는 번호는 실제로 쓴 것).
after_swap: 바꿔 끼운 뒤 부르는 일(옛 앞부분 상태 파일 정리). 지금 쓰는 Service들과 처음 Service를 넘긴다. 실패해도 바꿔 끼운 것은 그대로."""

import re, threading, time


def examples(kg):
    """추가 자료의 첫 화면에 보일 물음 셋: 그 자료에 실제로 있는 제목·과목에서 만든다."""
    names = []
    for n in kg.concepts:
        t = re.sub(
            r'^제\d+조(?:의\d+)?\((.+)\)$', r'\1', re.sub(r'\s*\(\d+(?:/\d+|쪽)\)$', '', n['name'].split(' > ')[-1])
        ).strip()
        if (
            2 <= len(t) <= 16
            and re.search(r'[가-힣]{2}', t)
            and not re.search(r'[\d…|:]|목적|부칙|정의|차례|목차', t)
            and t not in names
        ):
            names.append(t)
    pick = names if len(names) <= 3 else [names[len(names) * k // 6] for k in (1, 3, 5)]
    course = next((n['name'] for n in kg.courses.values()), None)
    out = (
        ['%s은 몇 학점이에요?' % course if (ord(course[-1]) - 0xAC00) % 28 else '%s는 몇 학점이에요?' % course]
        if course and re.search(r'[가-힣]$', course)
        else []
    )
    return (out + ["'%s' 내용을 알려 주세요" % t for t in pick])[:3]


class Extensions:
    def __init__(self, store, make_service, base_service, warm=None, on_event=lambda *a, **k: None, after_swap=None):
        self.store, self.make, self.warm, self.event = store, make_service, warm, on_event
        self.after_swap = after_swap
        self.lock = threading.RLock()
        self.base_id = store.base['curricula'][0]['id']
        self.base_service = (
            base_service  # 기본 그래프 파일 그대로의 Service(빼기로 층이 다 빠지면 이것을 다시 씀 → 처음과 같은 객체)
        )
        self.current = {
            'generation': None,
            'services': {self.base_id: base_service},
            'paths': {self.base_id: store.base_path},
            'curricula': [store.base['curricula'][0]],
        }
        self.state = {'status': 'READY', 'generation': None, 'error': None, 'updated': time.time()}
        self._refresh_lock = threading.Lock()
        self.asked = 0.0  # 마지막 학생 질문이 시작된 때(view는 질문 처리만 부른다)
        self._warm_lock = threading.Lock()

    def pick(self, curriculum_id=None):
        return (self._view(curriculum_id) or self._view(None))['service']

    def view(self, curriculum_id=None):
        self.asked = time.time()
        return self._view(curriculum_id)

    def _view(self, curriculum_id=None):
        """지금 켜진 버전에서 그 교육과정의 {'service', 'curriculum_id', 'graph_sha256', 'generation'}(None이면 기본). 없는 교육과정이면 None."""
        cur = self.current
        cid = curriculum_id or self.base_id
        svc = cur['services'].get(cid)
        return (
            None
            if svc is None
            else {'service': svc, 'curriculum_id': cid, 'graph_sha256': svc.graph_sha, 'generation': cur['generation']}
        )

    def curricula(self):
        cur = self.current
        return [
            {
                'id': c['id'],
                '이름': c['이름'],
                '추가 자료': bool(c.get('추가 자료')),
                **(
                    {'일반 문서': bool(c.get('일반 문서')), '예시': examples(cur['services'][c['id']].kg)}
                    if c.get('추가 자료') and c['id'] in cur['services']
                    else {}
                ),
            }
            for c in cur['curricula']
            if not c.get('기존에 더함')
        ]

    def refresh(self, warm=True):
        """registry가 바뀌었으면 Service를 다시 만든다. 이미 같은 generation이면 아무것도 하지 않음."""
        with self._refresh_lock:
            gen = self.store.registry()['generation']
            if gen == self.current['generation']:
                return False
            self.state = {'status': 'BUILDING', 'generation': gen, 'error': None, 'updated': time.time()}
            try:
                gen, paths, curricula = self.store.views()
                services, later = {}, []
                for cid, path in paths.items():
                    if self.current['paths'].get(cid) == path and cid in self.current['services']:
                        services[cid] = self.current['services'][cid]  # 같은 그래프 파일이면 그대로
                        continue
                    if cid == self.base_id and path == self.store.base_path:
                        services[cid] = self.base_service  # 층이 다 빠짐 → 처음 Service 그대로(같은 입력·같은 출력)
                        continue
                    svc = self.make(path)
                    old = self.current['services'].get(cid)
                    if old is not None and hasattr(old, 'dialog'):
                        svc.dialog = old.dialog  # 같은 교육과정의 진행 중 대화 상태(학생 본인 조건)를 잇는다
                    if any(c['id'] == cid and c.get('기존에 더함') for c in curricula):
                        services[cid] = svc
                        continue  # 기본 자료와 함께 찾아볼 뿐 따로 묻지 않음
                    if warm and self.warm and cid != self.base_id:
                        later.append((cid, svc))
                    elif warm and self.warm:
                        with self.lock:
                            self.warm(svc, cid)
                    services[cid] = svc
                services[self.base_id].companions = [
                    services[c['id']].kg for c in curricula if c.get('기존에 더함') and c['id'] in services
                ]
                self.current = {'generation': gen, 'services': services, 'paths': paths, 'curricula': curricula}
                self.state = {
                    'status': 'READY',
                    'generation': gen,
                    'error': None,
                    'updated': time.time(),
                    'graphs': {cid: str(p.name) for cid, p in paths.items()},
                }
                self.event('EXTENSIONS_SWAPPED', generation=gen, curricula=list(paths))
                self.asked = max(self.asked, time.time() - 5)
                if later:
                    threading.Thread(target=self._warm_later, args=(later,), daemon=True).start()
                if self.after_swap:
                    try:
                        self.after_swap(list(services.values()) + [self.base_service])
                    except Exception as error:
                        self.event('EXTENSION_CLEANUP_FAILED', error=type(error).__name__)
                return True
            except Exception as error:
                self.state = {
                    'status': 'FAILED',
                    'generation': gen,
                    'error': '%s: %s' % (type(error).__name__, str(error)[:300]),
                    'updated': time.time(),
                }
                self.event('EXTENSIONS_SWAP_FAILED', generation=gen, error=type(error).__name__)
                raise

    def _busy(self):
        """답을 쓰는 중인가(RLock은 3.14 전에는 locked가 없음)."""
        if self.lock.acquire(blocking=False):
            self.lock.release()
            return False
        return True

    def _warm_later(self, later, quiet=60):
        """준비하지 않아도 답은 같고 첫 질문만 몇 초 느리다. 그래서 학생 질문이 없을 때만, 하나 끝날 때마다 다시 살핀다."""
        with self._warm_lock:
            for cid, svc in later:
                while (self._busy() or time.time() - self.asked < quiet) and self.current['services'].get(cid) is svc:
                    if self._busy():
                        self.asked = (
                            time.time()
                        )  # 답을 쓰는 동안은 한가한 것이 아님(그전에는 긴 답 뒤에 준비 질문이 끼어 다음 질문이 약 16초 기다림)
                    time.sleep(1)
                try:
                    if self.current['services'].get(cid) is svc:
                        self.warm(svc, cid, in_line=True)  # 학생 질문과 같은 줄에 세움(잠금은 줄 안에서)
                except Exception as error:
                    self.event('EXTENSION_WARM_SKIPPED', curriculum=cid, error=type(error).__name__)
                time.sleep(0.5)  # 기다리던 학생 질문이 먼저 잠금을 잡게

    def refresh_async(self):
        def go():
            try:
                self.refresh()
            except Exception:
                pass

        threading.Thread(target=go, daemon=True).start()
