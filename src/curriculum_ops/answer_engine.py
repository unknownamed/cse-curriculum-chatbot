"""답 엔진: 고정한 릴리스를 확인해 불러오고, 모델·Neo4j·관리자가 더한 PDF를 이어 질문에 답할 준비를 한다."""

import hashlib
import json
import re
import sys
import threading
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

import gpu_server
import service_state
from common import SETTINGS, digest, read_json, setting_path

# 릴리스 불러오기: pins·그래프 확인 뒤에만 import
RELEASE = Path(service_state.info['release_root'])
pins = read_json(service_state.info['pins'])
assert digest(service_state.info['pins']) == service_state.info['pins_sha256'], 'PINS_FILE_CHANGED'
assert all(digest(RELEASE / name) == h for name, h in pins.items()), 'RELEASE_FILE_CHANGED'
assert digest(service_state.info['graph_path']) == service_state.info['graph_sha256'], 'GRAPH_CHANGED'
profile = read_json(RELEASE / 'profile.json')
assert profile['model'] == service_state.MODEL['name'] and profile['think'] is False
sys.path.insert(0, str(RELEASE / 'serving'))
sys.path.insert(0, str(RELEASE / 'answer'))
from curriculum_assistant.request_runtime import CURRENT, Runtime  # noqa: E402
from curriculum_assistant.source_graph import digest as text_digest  # noqa: E402
from curriculum_assistant.pipeline import service as package_service  # noqa: E402
from curriculum_assistant.pipeline.graduation import judging  # noqa: E402
from curriculum_assistant.pipeline.knowledge import neo4j_store  # noqa: E402

if SETTINGS['local_tools'].get('pylib'):
    sys.path.append(str(setting_path(SETTINGS['local_tools']['pylib'])))  # PDF 읽기(pymupdf) — pip로 깔았으면 비워 둔다
import llama_client as lc  # noqa: E402

neo4j_store.URI = service_state.info['neo4j']['uri']
SNAPSHOT_ID = profile['graph_snapshot_id']  # 대화 저장·화면이 쓰는 자료 판 ID
assert SNAPSHOT_ID == service_state.info['graph_snapshot_id']
assert package_service.LIMIT_TURNS == 30  # 측정할 때 쓴 값
# 대화 턴 한도는 운영 설정값(config/settings.json service.conversation_limit_turns)으로 정한다 — 패키지는 질문마다 이 모듈 값을 읽는다.
# 측정 도구만 설정 파일에 더 큰 값을 넣어 한도를 푼다.
package_service.LIMIT_TURNS = int(
    service_state.info.get('conversation_limit_turns') or service_state.SERVICE['conversation_limit_turns']
)
OPTIONS = dict(map(tuple, profile['selection_options']))
assert OPTIONS['num_ctx'] == service_state.MODEL['context_tokens']
WRITER_CONFIG = profile['answer_writer']
assert WRITER_CONFIG == {'model': lc.WRITER_LABEL, 'num_ctx': lc.WRITER_CONTEXT}

# 질문을 한 번에 하나씩 처리하는 줄. 준비 질문은 넉넉한 시간으로 따로 처리한다
QUEUE = service_state.SERVICE['queue']
assert QUEUE['lanes'] == 1, 'ONE_MODEL_SERVER_ONE_LANE'
QUESTIONS = Runtime(
    seconds=service_state.TURN_SECONDS,
    grace=service_state.GRACE_SECONDS,
    max_calls=service_state.SERVICE['max_model_calls'],
    lanes=QUEUE['lanes'],
    queue_limit=QUEUE['limit'],
    queue_seconds=QUEUE['seconds'],
)
WARMUP_RUNTIME = Runtime(
    seconds=180, max_calls=service_state.SERVICE['max_model_calls'], lanes=1, queue_limit=0, queue_seconds=1
)
ready = threading.Event()  # 모델과 Neo4j가 준비됐는가

if service_state.ENDPOINT['kind'] == 'ssh':
    remote = gpu_server.Remote()
    connect = lc.ssh_connect(remote.transport, service_state.info['llama']['port'])
elif service_state.ENDPOINT['kind'] == 'local':
    remote = None
    connect = lc.local_connect(service_state.ENDPOINT['port'])
else:
    raise ValueError('ENDPOINT_KIND')

# 모델 연결(고르기·작성 = 같은 서버, 같은 슬롯 → 같은 잠금)
llama = lc.Server(connect)
selector = lc.Selector(
    llama,
    model=service_state.MODEL['name'],
    current_budget=CURRENT.get,
    context_tokens=service_state.MODEL['context_tokens'],
    check_context=service_state.ENDPOINT.get('check_context', True),
    on_event=lambda e: service_state.event('SELECTOR_DEGENERATED', detail=e),
)
writer = lc.Writer(
    llama,
    lock=selector.lock,
    current_budget=CURRENT.get,
    device='gpu%s' % service_state.info['gpu_index'],
    lease=service_state.info['deployment_id'],
)


def select(wire, *, model, profile, stage):
    response, metrics = selector(wire, model=model, profile=profile, stage=stage)
    if (
        metrics.get('prompt_eval_cached_count', 0) <= 0
    ):  # 지시문 앞부분 복원(답의 결정성 조건)이 안 됐으면 기록한다(멈추지 않음)
        service_state.event('SELECTOR_PREFIX_NOT_RESTORED', cached=metrics.get('prompt_eval_cached_count'))
    return response, dict(
        metrics, device='gpu%s' % service_state.info['gpu_index'], lease_sha256=service_state.info['deployment_id']
    )


providers = {lc.SELECT: select, lc.WRITE: writer}


def live(wire, *, model, profile, stage):
    """패키지가 부르는 모델 호출: 생각·자르기 끔 확인, 요청 예산에 호출 시작·끝 기록, 단계별 제공자로."""
    request = json.loads(wire)
    if request['think'] is not False or request['truncate'] is not False:
        raise ValueError('Selection and writing must disable thinking and truncation')
    budget = CURRENT.get()
    call = budget.begin_call(stage, model)
    try:
        response, metrics = providers[stage](wire, model=model, profile=profile, stage=stage)
    except Exception as error:
        budget.finish_call(call, error=error)
        raise
    budget.finish_call(call, metrics=metrics)
    return response, metrics


class OperatingService(package_service.Service):
    """패키지 Service 그대로. 고르기 입력이 서버 문맥을 넘을 때만 패키지의 대화 한도 안내와 같은 꼴로 답한다(모델 생성 없음, 앞 대화 자르지 않음)."""

    def query(self, utterance, graph=None, **kwargs):
        began = time.perf_counter()
        try:
            return super().query(utterance, graph, **kwargs)
        except lc.ContextExceeded as error:
            full = [
                m
                for m in (kwargs.get('conversation') or [])
                if m.get('role') in ('user', 'assistant') and str(m.get('content', '')).strip()
            ]
            reply = self.limit_reply(kwargs.get('conversation_id'), full, sum(m['role'] == 'user' for m in full), began)
            reply['context_limit'] = dict(reply['context_limit'], unit='TOKENS', detail=str(error))
            return reply


service = OperatingService(
    profile['model'],
    profile=SimpleNamespace(options=OPTIONS),
    transport=live,
    graph_path=Path(service_state.info['graph_path']),
    answer_writer=WRITER_CONFIG,
)
assert service.graph_sha == service_state.info['graph_sha256']

# 관리자 PDF 확장. 켜진 확장이 없으면 위 service 하나만 쓰므로 답은 그대로
ADMIN_SET = SETTINGS['admin']
sys.path.insert(0, str(setting_path(ADMIN_SET['code_root']).resolve()))
if ADMIN_SET.get('pylib'):
    sys.path.append(
        str(setting_path(ADMIN_SET['pylib']))
    )  # PyMuPDF(관리자 추출·쪽 그림만, 맨 뒤에 붙여 다른 모듈을 가리지 않음)
from extlayer.store import Store as ExtStore  # noqa: E402
from extlayer.auth import Auth as AdminAuth  # noqa: E402
from extlayer.serving import Extensions  # noqa: E402
from extlayer.admin_web import Admin  # noqa: E402
from extlayer.yielding import YieldingLLM, SshLine, SocketLine  # noqa: E402
from extlayer.bindings import Bindings  # noqa: E402

EXT_STORE = ExtStore(setting_path(ADMIN_SET['store_root']).resolve(), service_state.info['graph_path'])
judging.BASE_KG = service.kg  # 졸업 판정 기준은 늘 기본 그래프


def make_ext_service(path):
    svc = OperatingService(
        profile['model'],
        profile=SimpleNamespace(options=OPTIONS),
        transport=live,
        graph_path=Path(path),
        answer_writer=WRITER_CONFIG,
    )
    svc.cypher_driver = service.cypher_driver
    return svc


def warm_ext_service(svc, cid, in_line=False):
    """바뀐 그래프의 고르기 지시문 앞부분 상태를 채점하지 않는 질문 하나로 미리 만든다(방문자가 떠안지 않게)."""
    question = '알고리즘은 몇 학점인가요?'
    started = time.perf_counter()
    runtime = (
        QUESTIONS if in_line else WARMUP_RUNTIME
    )  # in_line: 학생 질문과 같은 줄 — 뒤에 온 질문이 기다리는 시간은 30초에 들어가지 않음

    def run():
        ask = lambda: svc.query(question, None, conversation=[], conversation_id='UNSCORED_EXTENSION_PREPARATION')
        if not in_line:
            return ask()  # 부른 쪽이 EXT.lock을 잡고 있음
        with EXT.lock:
            return ask()

    budget = runtime.start(str(uuid.uuid4()), run)
    value = runtime.wait(budget) if budget is not None else None
    assert isinstance(value, dict) and value.get('answer_text'), 'EXTENSION_PREPARATION_FAILED'
    service_state.event('EXTENSION_WARMED', curriculum=cid, seconds=round(time.perf_counter() - started, 1))


def clean_prefix_states(services):
    """바꿔 끼운 뒤, 지금 쓰는 그래프들의 것이 아닌 고르기 앞부분 상태 파일을 우리 운영 폴더에서만 지운다.
    menu_<16자리>.bin 꼴의 보통 파일이고 우리 계정 것일 때만. 옛 그래프로 답하던 질문이 끝난 뒤(EXT.lock)에 목록에서 먼저 뺀다."""
    keep = {
        hashlib.sha256(
            json.dumps(
                [{'role': 'system', 'content': s.system}, {'enable_thinking': False}], ensure_ascii=False
            ).encode('utf-8')
        ).hexdigest()[:16]
        for s in services
    }
    with EXT.lock, selector.lock:
        for old in [k for k in selector.states if k not in keep]:
            del selector.states[old]
    if remote is None:
        return
    done = remote.command('import os,pathlib,json,re,stat\n' + remote.check + '''d=root/'llama_slots';n=b=0
if d.is_dir() and not d.is_symlink():
 for f in d.iterdir():
  m=re.fullmatch(r'menu_([0-9a-f]{16})[.]bin',f.name)
  if not m or m[1] in KEEP:continue
  s=f.lstat()
  if stat.S_ISREG(s.st_mode) and s.st_uid==os.getuid():
   f.unlink();n+=1;b+=s.st_size
print(json.dumps({'removed':n,'bytes':b}))
'''.replace('KEEP', repr(sorted(keep))))
    if done['removed']:
        service_state.event('EXTENSION_PREFIX_STATES_REMOVED', **done)


def student_busy():
    """학생 질문이 처리 중이거나 기다리는가(준비 질문 포함). 추출이 자리를 비킬지 보는 데만 쓴다."""
    q = QUESTIONS.capacity()
    return q['running'] + q['waiting'] > 0 or WARMUP_RUNTIME.capacity()['running'] > 0


def extraction_line():
    return (
        SocketLine(service_state.ENDPOINT['port'])
        if remote is None
        else SshLine(remote.transport, service_state.info['llama']['port'])
    )


EXT = Extensions(
    EXT_STORE,
    make_ext_service,
    service,
    warm=warm_ext_service,
    on_event=service_state.event,
    after_swap=clean_prefix_states,
)
BINDINGS = Bindings(service_state.STATE / 'conversation_curricula.sqlite', EXT.base_id, service.graph_sha)
ADMIN = Admin(
    EXT_STORE,
    AdminAuth(setting_path(ADMIN_SET['users_file']).resolve()),
    EXT,
    lambda: YieldingLLM(extraction_line, busy=student_busy, lock=selector.lock, ready=ready.is_set),
)


def ensure_neo4j():
    """운영 전용 Neo4j에 지금 기본 교육과정 그래프(확장이 없으면 기본 그래프 그대로)가 올라 있게 한다. 학생 질문과 같은 잠금 안에서."""
    with EXT.lock:
        svc = EXT.pick()
        if svc.cypher_driver is None:
            svc.cypher_driver = neo4j_store.connect()
        else:
            svc.cypher_driver.verify_connectivity()
        if service.cypher_driver is None:
            service.cypher_driver = svc.cypher_driver
        marker = neo4j_store.graph_hash(svc.graph_path_used) + ':' + svc.kg.curriculum['id']
        loaded = neo4j_store.ensure_loaded(svc.kg, svc.cypher_driver, marker)
        with svc.cypher_driver.session() as s:
            return {
                'nodes': s.run('MATCH (n) RETURN count(n) AS n').single()['n'],
                'loaded_now': loaded,
                'uri': neo4j_store.URI,
                'marker': marker,
            }


def ensure_model():
    """서버가 정한 모델·빌드·문맥·슬롯으로 떠 있는지(그리고 운영이면 토큰 세기가 되는지) 확인한다."""
    health, props = llama.call('GET', '/health', timeout=15), llama.call('GET', '/props', timeout=15)
    path = str(props.get('model_path') or '')
    assert (
        health.get('status') == 'ok'
        and path.endswith(service_state.MODEL['blob'])
        and props.get('build_info') == service_state.MODEL['build']
    ), 'LLAMA_SERVER_NOT_READY_OR_MODEL_CHANGED'
    assert (
        props.get('total_slots') == 1
        and props['default_generation_settings']['n_ctx'] == service_state.MODEL['context_tokens']
    ), 'LLAMA_SETTINGS_DIFFER'
    if selector.check_context:
        assert llama.call('POST', '/tokenize', {'content': '확인', 'add_special': True, 'parse_special': True})[
            'tokens'
        ], 'TOKENIZE_UNAVAILABLE'
    return {
        'model_path': path,
        'build': props.get('build_info'),
        'n_ctx': props['default_generation_settings']['n_ctx'],
        'slots': props.get('total_slots'),
    }


def warm_up():
    """채점하지 않는 실제 질문 1개: 지시문 앞부분 상태 저장·문법 받기를 방문자가 떠안지 않게 한다."""
    question = '알고리즘은 몇 학점인가요?'
    current = {
        'request_id': 'unscored-warmup-request',
        'message_id': 'unscored-warmup-message',
        'text': question,
        'content_sha256': text_digest(question),
    }
    started = time.perf_counter()
    # 준비 질문은 질문 상한(30초)이 아니라 따로 넉넉한 예산으로: 첫 질문은 앞부분 상태 저장(약 16K 토큰 읽기)·문법 받기를 함께 해서 길고,
    # GPU가 붐빌 때 30초를 넘으면 서비스가 영영 준비되지 않는다.
    # 준비 중에는 방문 질문을 받지 않으므로(503) 같은 모델 서버를 두고 다투지 않는다.
    budget = WARMUP_RUNTIME.start(
        str(uuid.uuid4()),
        lambda: service.query(
            question,
            None,
            conversation=[],
            conversation_id='UNSCORED_PROFILE_PREPARATION',
            current_request_binding={
                'conversation_id': 'UNSCORED_PROFILE_PREPARATION',
                'revision': 1,
                'current_request': current,
            },
        ),
    )
    value = WARMUP_RUNTIME.wait(budget) if budget is not None else None
    ok = isinstance(value, dict)
    result = {
        'seconds': round(time.perf_counter() - started, 1),
        'answered': ok and bool(value.get('answer_text')) and not value.get('model_failure_fallback'),
        'error': None if ok else type(value).__name__,
        'stages': [c.get('stage') for c in value.get('model_calls') or []] if ok else None,
    }
    service_state.save(slot_preparation=result)
    assert result['answered'] and result['stages'] == [lc.SELECT, lc.WRITE], 'PREPARATION_QUESTION_FAILED'
    return result


def model_loop():
    prepared_for = None
    while not service_state.STOP.exists():
        try:
            owner = None
            if remote:
                remote.ensure_guard()
                owner = remote.verify_owner()['llama_owner']
            model = ensure_model()
            neo = ensure_neo4j()
            identity = (owner['pid'], owner['start_ticks']) if owner else (model['model_path'], model['build'])
            if prepared_for != identity:  # 모델 서버가 새로 떴으면 저장해 둔 앞부분 상태를 버리고 준비 질문부터
                ready.clear()
                service_state.save(status='PREPARING_MODEL', model_ready=False)
                selector.reset()
                warm_up()
                prepared_for = identity
            if not ready.is_set():
                service_state.event('READY', remote_pid=owner['pid'] if owner else None)
            ready.set()
            service_state.save(
                status='READY',
                model_ready=True,
                last_model_error=None,
                last_model_error_code=None,
                model_residency=model,
                neo4j=dict(service_state.info['neo4j'], state=neo),
                remote_owner=owner,
                selector_proof=selector.proof,
            )
            try:
                EXT.refresh()  # 다시 띄웠을 때 켜진 확장을 싣고, 반영 중 실패했으면 다시 시도
            except Exception as error:
                service_state.event('EXTENSIONS_REFRESH_FAILED', error=type(error).__name__)
            service_state.save(extensions=EXT.state)
        except Exception as error:
            code = str(error) if re.fullmatch(r'[A-Z0-9_: -]{1,80}', str(error)) else None
            if (
                ready.is_set()
                or service_state.info.get('last_model_error_code') != code
                or service_state.info.get('last_model_error') != type(error).__name__
            ):
                service_state.event('NOT_READY', error=type(error).__name__, code=code)
            ready.clear()
            service_state.save(
                status='MODEL_RECOVERING_WEB_STAYS_OPEN',
                model_ready=False,
                last_model_error=type(error).__name__,
                last_model_error_code=code,
                last_model_error_at=time.time(),
            )
        for _ in range(20):
            if service_state.STOP.exists():
                break
            time.sleep(1)
