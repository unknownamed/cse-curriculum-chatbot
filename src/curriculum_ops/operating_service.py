"""h15b 운영 서비스: 웹(화면·대화 저장·답 복구) + 질문 줄 세우기 + 연구실 서버의 우리 Qwen llama-server 하나 + 운영 전용 Neo4j.

사용: operating_service.py <설정 파일>      (operating_supervisor.py가 띄우고 죽으면 다시 띄운다. 설정은 prepare_operating.py가 쓴다)
설정의 endpoint:
  {"kind": "ssh"}                 운영. 서버의 우리 감시자(remote_operating_guard.py)를 확인·기동하고 SSH 채널로 llama-server에 보낸다.
  {"kind": "local", "port": N}    점검. 이 PC의 포트(개발 서버 중계 등)로 보낸다 — 서버 프로세스는 건드리지 않는다.

답을 만드는 경로는 판정받은 h15b 최종 서빙과 같다:
  release/answer의 패키지 cons_20261204h15b Service(그래프 c4) → 고르기·작성 = release/serving/llama_client.py(같은 Qwen 서버 하나, 울타리 문법·MTP·퇴화 안전망)
  → 시간 예산(settings.service.turn_seconds, 줄 선 시간 제외)을 넘기면 생성을 끊고 시간 초과 안내.
웹 처리는 판정 실행판 서버(implementation_pv2_v329 server.py)에서 운영 화면이 쓰는 경로만 같은 응답으로 옮겼다(2026-12-11 정리 —
옛 서버 틀이 끌고 오던 모듈 약 440개·카탈로그·공통 그래프 sqlite를 없앰). 파일 올리기·모델 없는 진단·구조화 질의 경로는 운영 화면에 없어 뺐다.
판정 실행과 다른 점(답이 같은 턴에는 영향 없음):
  - 질문 글자 수 상한(settings.service.max_question_chars) — 넘으면 모델을 부르지 않고 나눠 달라고 안내.
  - 대화 턴 한도는 settings.service.conversation_limit_turns(패키지 값 30을 운영 설정으로 덮음).
  - 고르기 입력 + 생성 한도가 서버 문맥(65,536)을 넘으면 보내기 전에 대화 한도 안내(앞 대화를 자르지 않음).
  - 연결이 끊기면 다시 잇기, 방문자별 대화 저장·공개 표시·답 복구, 모델 준비 전 "준비 중" 안내.
  - 운영 기록(질문마다 답 자료·사건 줄)은 settings.service.records가 켜졌을 때만 operating_records.py로 남긴다. 이 저장소에는 그 모듈이 없으므로 false로 둔다.
이 서비스가 멈춰도 서버의 모델은 끄지 않는다(stop_operating.py가 끈다).
"""
from http.cookies import SimpleCookie
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
import hashlib, json, os, re, secrets, shlex, sys, threading, time, uuid
from urllib.error import URLError
from urllib.parse import parse_qs, unquote, urlsplit

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from common import setting_path, SETTINGS, digest, read_json, write_json, inventory  # noqa: E402
import delivery_recovery  # noqa: E402
from public_display import public_display  # noqa: E402

CONFIG = Path(sys.argv[1]).resolve()
info = read_json(CONFIG)
STATE = Path(info['state_root'])
STOP = STATE / 'STOP'
SERVICE = SETTINGS['service']
MODEL = SETTINGS['model']
ENDPOINT = info['endpoint']
# 점검용(로컬 포트에 붙을 때만): 시간 상한을 짧게 해 시간 초과 경로를 실제로 확인한다. 운영(ssh)에서는 settings 값 그대로
TURN_SECONDS = ENDPOINT.get('test_turn_seconds') or SERVICE['turn_seconds'] if ENDPOINT['kind'] == 'local' else SERVICE['turn_seconds']
GRACE_SECONDS = float(SERVICE.get('writing_grace_seconds', 10))   # [12-25] 상한이 됐을 때 이미 답을 쓰고 있으면 더 기다리는 초
state_lock = threading.RLock()
if SERVICE['records']:
    from operating_records import Records  # noqa: E402
    records = Records(STATE, info)
else:
    records = None


def save(**values):
    with state_lock:
        info.update(values, updated_at=time.time())
        write_json(CONFIG, info)


def event(kind, **values):
    """운영 사건 한 줄(기록이 켜졌을 때만)."""
    if records:
        records.event(kind, **values)


# ── 릴리스 불러오기: pins·그래프 확인 뒤에만 import ─────────────────────────────────────────────
F = Path(info['release_root'])
pins = read_json(info['pins'])
assert digest(info['pins']) == info['pins_sha256'], 'PINS_FILE_CHANGED'
assert all(digest(F / name) == h for name, h in pins.items()), 'RELEASE_FILE_CHANGED'
assert digest(info['graph_path']) == info['graph_sha256'], 'GRAPH_CHANGED'
profile = read_json(F / 'profile.json')
assert profile['model'] == MODEL['name'] and profile['think'] is False
sys.path.insert(0, str(F / 'serving'))
sys.path.insert(0, str(F / 'answer'))
from curriculum_assistant.chat_store import ChatStore, RevisionConflict  # noqa: E402
from curriculum_assistant.request_runtime import Runtime, CURRENT, RequestStopped, checkpoint  # noqa: E402
from curriculum_assistant.source_graph import digest as text_digest  # noqa: E402
from curriculum_assistant.pv2 import service as package_service, cypher_graph  # noqa: E402
from curriculum_assistant.pv2 import grad_judge  # noqa: E402   [12-16 졸업 판정]
if SETTINGS['local_tools'].get('pylib'):
    sys.path.append(str(setting_path(SETTINGS['local_tools']['pylib'])))   # PDF 읽기(pymupdf) — pip로 깔았으면 비워 둔다
import llama_client as lc  # noqa: E402

cypher_graph.URI = info['neo4j']['uri']
SNAPSHOT_ID = profile['graph_snapshot_id']       # 대화 저장·화면이 쓰는 자료 판 ID(판정 실행판과 같은 값)
assert SNAPSHOT_ID == info['graph_snapshot_id']
assert package_service.LIMIT_TURNS == 30      # 판정받은 패키지 값
# 대화 턴 한도는 운영 설정값(config/settings.json service.conversation_limit_turns)으로 정한다 — 패키지는 질문마다 이 모듈 값을 읽는다.
# 측정 도구만 설정 파일에 더 큰 값을 넣어 한도를 푼다.
package_service.LIMIT_TURNS = int(info.get('conversation_limit_turns') or SERVICE['conversation_limit_turns'])
OPTIONS = dict(map(tuple, profile['selection_options']))
assert OPTIONS['num_ctx'] == MODEL['context_tokens']
WRITER_CONFIG = profile['answer_writer']
assert WRITER_CONFIG == {'model': lc.WRITER_LABEL, 'num_ctx': lc.WRITER_CONTEXT}
TIMEOUT_TEXT = ('이 질문은 정해진 시간({:g}초) 안에 답을 만들지 못해 답하지 못했습니다. '
                '질문을 짧게 나누거나 바꿔서 다시 물어봐 주세요.')
TOO_LONG_TEXT = ('질문이 너무 깁니다({:,}자 이하). 질문을 나누어 다시 입력해 주세요.').format(SERVICE['max_question_chars'])


# ── 연구실 서버(운영: SSH) ───────────────────────────────────────────────────────────────────
class Remote:
    """서버 SSH 연결 하나를 같이 쓰고, 끊겼으면 다시 잇는다. 접속 정보는 inventory가 읽고 여기서는 보관·기록하지 않는다."""
    CHECK = ("root=pathlib.Path(%r);assert root.parent==pathlib.Path('/var/tmp') and root.resolve()==root and root.stat().st_uid==os.getuid()\n")

    def __init__(self):
        assert digest(info['inventory']['path']) == info['inventory']['sha256'], 'PINNED_FILE_CHANGED'
        assert digest(info['remote_guard']['path']) == info['remote_guard']['sha256'], 'PINNED_FILE_CHANGED'
        self.inv = inventory()
        self.guard = Path(info['remote_guard']['path']).read_bytes()
        self.lock, self.client = threading.RLock(), None
        self.check = self.CHECK % info['remote']

    def transport(self):
        with self.lock:
            live = self.client.get_transport() if self.client else None
            if live is None or not live.is_active():
                if self.client:
                    self.client.close()
                self.client = self.inv.connection()[0]
                self.client.get_transport().set_keepalive(15)
            return self.client.get_transport()

    def command(self, code, timeout=30):
        self.transport()
        result = self.inv.execute(self.client, 'python3 -c ' + shlex.quote(code), timeout=timeout)
        if result['exit']:
            raise RuntimeError('OWN_REMOTE_OPERATION_FAILED')
        return json.loads(result['stdout'])

    def ensure_guard(self):
        """서버의 우리 감시자가 살아 있는지 보고, 없으면(정지 표시가 없을 때만) 올려서 띄운다."""
        status = self.command('import os,pathlib,json\n' + self.check + '''alive=False
if (root/'guard_owner.json').exists():
 o=json.loads((root/'guard_owner.json').read_text());p=pathlib.Path('/proc')/str(o['pid'])
 if p.exists():
  stat=(p/'stat').read_text().rsplit(')',1)[1].split();alive=p.stat().st_uid==o['uid']==os.getuid() and stat[19]==o['start_ticks'] and (p/'cwd').resolve()==root and o.get('guard')==GUARD
print(json.dumps({'alive':alive,'stopped':(root/'stop').exists()}))
'''.replace('GUARD', repr(SETTINGS['remote']['guard_name'][:-3])))
        if status['stopped']:
            raise RuntimeError('OWN_REMOTE_STOP_REQUESTED')
        if not status['alive']:
            import paramiko
            sftp = paramiko.SFTPClient.from_transport(self.transport())
            try:
                with sftp.file(info['remote'] + '/' + SETTINGS['remote']['guard_name'], 'wb') as f:
                    f.write(self.guard)
            finally:
                sftp.close()
            argv = ['python3', info['remote'] + '/' + SETTINGS['remote']['guard_name'], info['remote'], info['gpu_uuid'], str(info['llama']['port']), info['llama_build'],
                    json.dumps(info['guard_settings'], separators=(',', ':'))]
            # 감시자가 스스로 운영 폴더로 옮겨 간다(os.chdir). 'cd … &&'를 붙이면 남는 셸이 SSH 채널을 잡아 명령이 끝나지 않는다(2026-11-20 확인)
            line = 'nohup ' + ' '.join(map(shlex.quote, argv)) + ' >' + shlex.quote(info['remote'] + '/operating_guard.log') + ' 2>&1 < /dev/null &'
            assert self.inv.execute(self.client, line, timeout=10)['exit'] == 0
            save(remote_guard_started_at=time.time())
        return status

    def verify_owner(self):
        """모델 포트를 듣는 것이 기록된 우리 프로세스(UID·시작 시각·그룹·작업 폴더)인지 확인하고 기록을 돌려준다."""
        return self.command('import os,pathlib,json\n' + self.check + '''uid=os.getuid();out={}
out['guard']=json.loads((root/'guard_owner.json').read_text())
o=json.loads((root/'llama_owner.json').read_text());p=pathlib.Path('/proc')/str(o['pid'])
assert o['uid']==uid and o['cwd']==str(root) and o['port']==PORT and p.stat().st_uid==uid and (p/'cwd').resolve()==root
stat=(p/'stat').read_text().rsplit(')',1)[1].split();assert stat[19]==o['start_ticks'] and int(stat[2])==o['pgrp']
inodes=set()
for f in (p/'fd').iterdir():
 try:
  link=os.readlink(f)
  if link.startswith('socket:['):inodes.add(link[8:-1])
 except FileNotFoundError:pass
listeners=[l.split()[9] for l in pathlib.Path('/proc/net/tcp').read_text().splitlines()[1:] if l.split()[1]=='0100007F:'+format(PORT,'04X') and l.split()[3]=='0A']
assert inodes.intersection(listeners)
out['llama_owner']=o
print(json.dumps(out))
'''.replace('PORT', str(info['llama']['port'])))

    def close(self):
        if self.client:
            self.client.close()


if ENDPOINT['kind'] == 'ssh':
    remote = Remote()
    connect = lc.ssh_connect(remote.transport, info['llama']['port'])
elif ENDPOINT['kind'] == 'local':
    remote = None
    connect = lc.local_connect(ENDPOINT['port'])
else:
    raise ValueError('ENDPOINT_KIND')

# ── 모델 연결(고르기·작성 = 같은 서버, 같은 슬롯 → 같은 잠금) ────────────────────────────────────
llama = lc.Server(connect)
selector = lc.Selector(llama, model=MODEL['name'], current_budget=CURRENT.get, context_tokens=MODEL['context_tokens'],
                       check_context=ENDPOINT.get('check_context', True), on_event=lambda e: event('SELECTOR_DEGENERATED', detail=e))
writer = lc.Writer(llama, lock=selector.lock, current_budget=CURRENT.get, device='gpu%s' % info['gpu_index'], lease=info['deployment_id'])


def select(wire, *, model, profile, stage):
    response, metrics = selector(wire, model=model, profile=profile, stage=stage)
    if metrics.get('prompt_eval_cached_count', 0) <= 0:   # 지시문 앞부분 복원(답의 결정성 조건)이 안 됐으면 기록한다(멈추지 않음)
        event('SELECTOR_PREFIX_NOT_RESTORED', cached=metrics.get('prompt_eval_cached_count'))
    return response, dict(metrics, device='gpu%s' % info['gpu_index'], lease_sha256=info['deployment_id'])


providers = {lc.SELECT: select, lc.WRITE: writer}


def live(wire, *, model, profile, stage):
    """판정 실행의 live와 같다: 생각·자르기 끔 확인, 요청 예산에 호출 시작·끝 기록, 단계별 제공자로."""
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
            full = [m for m in (kwargs.get('conversation') or []) if m.get('role') in ('user', 'assistant') and str(m.get('content', '')).strip()]
            reply = self.limit_reply(kwargs.get('conversation_id'), full, sum(m['role'] == 'user' for m in full), began)
            reply['context_limit'] = dict(reply['context_limit'], unit='TOKENS', detail=str(error))
            return reply


service = OperatingService(profile['model'], profile=SimpleNamespace(options=OPTIONS), transport=live,
                           graph_path=Path(info['graph_path']), answer_writer=WRITER_CONFIG)
assert service.graph_sha == info['graph_sha256']

# ── [확장 12-16] 관리자 PDF 확장(시험판). 켜진 확장이 없으면 위 service 하나만 쓰므로 답은 그대로 ─────────────────────
ADMIN_SET = SETTINGS['admin']
sys.path.insert(0, str(setting_path(ADMIN_SET['code_root']).resolve()))
if ADMIN_SET.get('pylib'):
    sys.path.append(str(setting_path(ADMIN_SET['pylib'])))      # PyMuPDF(관리자 추출·쪽 그림만, 맨 뒤에 붙여 다른 모듈을 가리지 않음)
from extlayer.store import Store as ExtStore  # noqa: E402
from extlayer.auth import Auth as AdminAuth  # noqa: E402
from extlayer.serving import Extensions  # noqa: E402
from extlayer.admin_web import Admin  # noqa: E402
from extlayer.yielding import YieldingLLM, SshLine, SocketLine  # noqa: E402
from extlayer.bindings import Bindings, CHANGED_TEXT  # noqa: E402
EXT_STORE = ExtStore(setting_path(ADMIN_SET['store_root']).resolve(), info['graph_path'])
grad_judge.BASE_KG = service.kg      # [12-23 합친 판] 졸업 판정 기준은 늘 기본 그래프


def make_ext_service(path):
    svc = OperatingService(profile['model'], profile=SimpleNamespace(options=OPTIONS), transport=live, graph_path=Path(path), answer_writer=WRITER_CONFIG)
    svc.cypher_driver = service.cypher_driver
    return svc


def warm_ext_service(svc, cid, in_line=False):
    """바뀐 그래프의 고르기 지시문 앞부분 상태를 채점하지 않는 질문 하나로 미리 만든다(방문자가 떠안지 않게)."""
    question = '알고리즘은 몇 학점인가요?'
    started = time.perf_counter()
    runtime = http.query_runtime if in_line else WARMUP_RUNTIME      # [12-28] in_line: 학생 질문과 같은 줄 — 뒤에 온 질문이 기다리는 시간은 30초에 들어가지 않음

    def run():
        ask = lambda: svc.query(question, None, conversation=[], conversation_id='UNSCORED_EXTENSION_PREPARATION')
        if not in_line: return ask()      # 부른 쪽이 EXT.lock을 잡고 있음
        with EXT.lock: return ask()
    budget = runtime.start(str(uuid.uuid4()), run)
    value = runtime.wait(budget) if budget is not None else None
    assert isinstance(value, dict) and value.get('answer_text'), 'EXTENSION_PREPARATION_FAILED'
    event('EXTENSION_WARMED', curriculum=cid, seconds=round(time.perf_counter() - started, 1))


def clean_prefix_states(services):
    """[P248] 바꿔 끼운 뒤, 지금 쓰는 그래프들의 것이 아닌 고르기 앞부분 상태 파일을 우리 운영 폴더에서만 지운다.
    menu_<16자리>.bin 꼴의 보통 파일이고 우리 계정 것일 때만. 옛 그래프로 답하던 질문이 끝난 뒤(EXT.lock)에 목록에서 먼저 뺀다."""
    keep = {hashlib.sha256(json.dumps([{'role': 'system', 'content': s.system}, {'enable_thinking': False}], ensure_ascii=False).encode('utf-8')).hexdigest()[:16] for s in services}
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
        event('EXTENSION_PREFIX_STATES_REMOVED', **done)


def student_busy():
    """[P243] 학생 질문이 처리 중이거나 기다리는가(준비 질문 포함). 추출이 자리를 비킬지 보는 데만 쓴다."""
    q = http.query_runtime.capacity()
    return q['running'] + q['waiting'] > 0 or WARMUP_RUNTIME.capacity()['running'] > 0


def extraction_line():
    return SocketLine(ENDPOINT['port']) if remote is None else SshLine(remote.transport, info['llama']['port'])


EXT = Extensions(EXT_STORE, make_ext_service, service, warm=warm_ext_service, on_event=event, after_swap=clean_prefix_states)
BINDINGS = Bindings(STATE / 'conversation_curricula.sqlite', EXT.base_id, service.graph_sha)
ADMIN = Admin(EXT_STORE, AdminAuth(setting_path(ADMIN_SET['users_file']).resolve()), EXT,
              lambda: YieldingLLM(extraction_line, busy=student_busy, lock=selector.lock, ready=ready.is_set))
ready = threading.Event()
visitors, visitor_lock = {}, threading.Lock()


def ensure_neo4j():
    """운영 전용 Neo4j에 지금 기본 교육과정 그래프(확장이 없으면 c4 그대로)가 올라 있게 한다. [확장 12-16] 학생 질문과 같은 잠금 안에서."""
    with EXT.lock:
        svc = EXT.pick()
        if svc.cypher_driver is None:
            svc.cypher_driver = cypher_graph.connect()
        else:
            svc.cypher_driver.verify_connectivity()
        if service.cypher_driver is None:
            service.cypher_driver = svc.cypher_driver
        marker = cypher_graph.graph_hash(svc.graph_path_used) + ':' + svc.kg.curriculum['id']
        loaded = cypher_graph.ensure_loaded(svc.kg, svc.cypher_driver, marker)
        with svc.cypher_driver.session() as s:
            return {'nodes': s.run('MATCH (n) RETURN count(n) AS n').single()['n'], 'loaded_now': loaded, 'uri': cypher_graph.URI, 'marker': marker}


def ensure_model():
    """서버가 정한 모델·빌드·문맥·슬롯으로 떠 있는지(그리고 운영이면 토큰 세기가 되는지) 확인한다."""
    health, props = llama.call('GET', '/health', timeout=15), llama.call('GET', '/props', timeout=15)
    path = str(props.get('model_path') or '')
    assert health.get('status') == 'ok' and path.endswith(MODEL['blob']) and props.get('build_info') == MODEL['build'], 'LLAMA_SERVER_NOT_READY_OR_MODEL_CHANGED'
    assert props.get('total_slots') == 1 and props['default_generation_settings']['n_ctx'] == MODEL['context_tokens'], 'LLAMA_SETTINGS_DIFFER'
    if selector.check_context:
        assert llama.call('POST', '/tokenize', {'content': '확인', 'add_special': True, 'parse_special': True})['tokens'], 'TOKENIZE_UNAVAILABLE'
    return {'model_path': path, 'build': props.get('build_info'), 'n_ctx': props['default_generation_settings']['n_ctx'], 'slots': props.get('total_slots')}


def warm_up():
    """채점하지 않는 실제 질문 1개: 지시문 앞부분 상태 저장·문법 받기를 방문자가 떠안지 않게 한다."""
    question = '알고리즘은 몇 학점인가요?'
    current = {'request_id': 'unscored-warmup-request', 'message_id': 'unscored-warmup-message', 'text': question, 'content_sha256': text_digest(question)}
    started = time.perf_counter()
    # 준비 질문은 질문 상한(30초)이 아니라 따로 넉넉한 예산으로: 첫 질문은 앞부분 상태 저장(약 16K 토큰 읽기)·문법 받기를 함께 해서 길고,
    # GPU가 붐빌 때 30초를 넘으면 서비스가 영영 준비되지 않는다(12-11 점검에서 상한을 짧게 했을 때 실제로 일어남).
    # 준비 중에는 방문 질문을 받지 않으므로(503) 같은 모델 서버를 두고 다투지 않는다.
    budget = WARMUP_RUNTIME.start(str(uuid.uuid4()), lambda: service.query(question, None, conversation=[], conversation_id='UNSCORED_PROFILE_PREPARATION',
        current_request_binding={'conversation_id': 'UNSCORED_PROFILE_PREPARATION', 'revision': 1, 'current_request': current}))
    value = WARMUP_RUNTIME.wait(budget) if budget is not None else None
    ok = isinstance(value, dict)
    result = {'seconds': round(time.perf_counter() - started, 1), 'answered': ok and bool(value.get('answer_text')) and not value.get('model_failure_fallback'),
              'error': None if ok else type(value).__name__, 'stages': [c.get('stage') for c in value.get('model_calls') or []] if ok else None}
    save(slot_preparation=result)
    assert result['answered'] and result['stages'] == [lc.SELECT, lc.WRITE], 'PREPARATION_QUESTION_FAILED'
    return result


def model_loop():
    prepared_for = None
    while not STOP.exists():
        try:
            owner = None
            if remote:
                remote.ensure_guard()
                owner = remote.verify_owner()['llama_owner']
            model = ensure_model()
            neo = ensure_neo4j()
            identity = (owner['pid'], owner['start_ticks']) if owner else (model['model_path'], model['build'])
            if prepared_for != identity:      # 모델 서버가 새로 떴으면 저장해 둔 앞부분 상태를 버리고 준비 질문부터
                ready.clear()
                save(status='PREPARING_MODEL', model_ready=False)
                selector.reset()
                warm_up()
                prepared_for = identity
            if not ready.is_set():
                event('READY', remote_pid=owner['pid'] if owner else None)
            ready.set()
            save(status='READY', model_ready=True, last_model_error=None, last_model_error_code=None, model_residency=model,
                 neo4j=dict(info['neo4j'], state=neo), remote_owner=owner, selector_proof=selector.proof)
            try:
                EXT.refresh()          # [확장 12-16] 다시 띄웠을 때 켜진 확장을 싣고, 반영 중 실패했으면 다시 시도
            except Exception as error:
                event('EXTENSIONS_REFRESH_FAILED', error=type(error).__name__)
            save(extensions=EXT.state)
        except Exception as error:
            code = str(error) if re.fullmatch(r'[A-Z0-9_: -]{1,80}', str(error)) else None
            if ready.is_set() or info.get('last_model_error_code') != code or info.get('last_model_error') != type(error).__name__:
                event('NOT_READY', error=type(error).__name__, code=code)
            ready.clear()
            save(status='MODEL_RECOVERING_WEB_STAYS_OPEN', model_ready=False, last_model_error=type(error).__name__, last_model_error_code=code, last_model_error_at=time.time())
        for _ in range(20):
            if STOP.exists():
                break
            time.sleep(1)


# ── 웹(공개 화면) ─────────────────────────────────────────────────────────────────────────────
# 판정 실행판 server.py(implementation_pv2_v329)의 Handler 가운데 운영 화면이 쓰는 경로만, 같은 상태 코드·같은 응답 칸으로 옮겼다.
PAGES = {'/': ('web/index.html', 'text/html; charset=utf-8'), '/index.html': ('web/index.html', 'text/html; charset=utf-8'),
         '/chat_persistence.js': ('web/chat_persistence.js', 'text/javascript; charset=utf-8')}
PAGE_BYTES = {path: (F / rel).read_bytes() for path, (rel, _) in PAGES.items()}
OFFICIAL_PDF = Path(info.get('official_pdf') or '')
OFFICIAL_SHA = info.get('official_pdf_sha256') or ''
PDF_BYTES = OFFICIAL_PDF.read_bytes() if OFFICIAL_PDF.is_file() else None
if PDF_BYTES is not None and hashlib.sha256(PDF_BYTES).hexdigest() != OFFICIAL_SHA:
    PDF_BYTES = None                                   # 원문 파일이 바뀌었으면 내보내지 않는다
SOURCE_PATH = re.compile(r'/sources/([^/]+)/([0-9a-f]{64})\.pdf')
BUSY_TEXT = '지금 질문이 몰려 바로 처리하지 못했습니다. 잠시 뒤 다시 질문해 주세요.'


def conversation_before_request(snapshot, request):
    """판정 실행판 server.conversation_before_request와 같다(메시지 ID 보존 없음 — 패키지 supports_message_ids=False).
    저장된 이번 턴(질문·대기 중 답) 한 쌍만 빼고, 글이 있고 대기·전달 불확실이 아닌 앞 메시지를 앞 대화로 준다."""
    messages = snapshot['messages']
    ids = request.get('message_ids')
    if ids is not None:
        rid = request.get('request_id')
        if (not isinstance(ids, dict) or set(ids) != {'user', 'assistant'}
                or any(not isinstance(v, str) or not v for v in ids.values())
                or ids['user'] == ids['assistant'] or not isinstance(rid, str) or not rid):
            raise ValueError('CHAT_QUERY_MESSAGE_BINDING')
        if len(messages) < 2:
            raise ValueError('CHAT_QUERY_MESSAGE_BINDING')
        user, reply = messages[-2:]
        if (user['id'] != ids['user'] or reply['id'] != ids['assistant']
                or user['role'] != 'user' or reply['role'] != 'assistant'
                or user.get('request_id') != rid or reply.get('request_id') != rid
                or user['text'] != request.get('utterance')
                or user.get('pending', False) or user.get('delivery_uncertain', False)
                or reply.get('pending') is not True or reply.get('delivery_uncertain', False)):
            raise ValueError('CHAT_QUERY_MESSAGE_BINDING')
        messages = messages[:-2]
    selected = [m for m in messages if m.get('text', '').strip() and not m.get('pending', False) and not m.get('delivery_uncertain', False)]
    return [{'role': m['role'], 'content': m['text']} for m in selected]


class Handler(BaseHTTPRequestHandler):
    def handle_one_request(self):
        self.visitor = None
        return super().handle_one_request()

    def log_message(self, *args):
        pass                                           # 요청 로그에 학생 입력을 남기지 않는다

    # 방문자: 쿠키의 무작위 값 → 방문자별 대화 저장소(서로 보이지 않음)
    def _visitor_id(self):
        if self.visitor is None:
            cookie = SimpleCookie()
            try:
                cookie.load(self.headers.get('Cookie', ''))
            except Exception:
                pass
            value = cookie.get('curriculum_visitor')
            value = value.value if value else ''
            self.visitor = value if re.fullmatch('[0-9a-f]{64}', value) else secrets.token_hex(32)
        return hashlib.sha256(self.visitor.encode()).hexdigest()

    def _chats(self):
        key = self._visitor_id()
        with visitor_lock:
            if key not in visitors:
                visitors[key] = ChatStore(STATE / 'visitors' / (key + '.sqlite'))
            return visitors[key]

    def end_headers(self):
        self._visitor_id()
        secure = '; Secure' if self.headers.get('X-Forwarded-Proto') == 'https' or 'https' in self.headers.get('Cf-Visitor', '') else ''
        self.send_header('Set-Cookie', 'curriculum_visitor=' + self.visitor + '; Path=/; HttpOnly; SameSite=Lax; Max-Age=31536000' + secure)
        self.send_header('Cache-Control', 'no-store')
        return super().end_headers()

    def _send(self, status, body, mime):
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status, data):
        if isinstance(data, dict) and data.get('error') == 'REQUEST_BUDGET_EXCEEDED' and (data.get('request_metrics') or {}).get('status') == 'TIME_BUDGET':
            spent = (data.get('request_metrics') or {}).get('budget_seconds') or TURN_SECONDS
            data = dict(data, answer_text=TIMEOUT_TEXT.format(spent), answer_status='TIME_LIMIT')     # 시간 예산(질문 하나 처리 상한)이 다 된 턴
            event('TIME_LIMIT', seconds=spent, stage=(data.get('request_metrics') or {}).get('stage'))
        if status >= 400 and isinstance(data, dict):
            data = {k: v for k, v in data.items() if k not in ('detail', 'traceback', 'exception', 'path')}
        self._send(status, json.dumps(data, ensure_ascii=False).encode('utf-8'), 'application/json; charset=utf-8')

    def _admin_here(self):
        """관리자 화면은 기본으로 이 PC에서만 연다. 공개 터널을 지난 요청(Cf-Connecting-Ip가 붙거나 Host가 이 PC가 아님)에는 없는 주소로 보인다."""
        host = (self.headers.get('Host') or '').rsplit(':', 1)[0].strip('[]').lower()
        return bool(ADMIN_SET.get('public')) or (host in ('127.0.0.1', 'localhost') and not self.headers.get('Cf-Connecting-Ip'))

    # ── 읽기 ──
    def do_GET(self):
        if self._admin_here() and ADMIN.handle(self, 'GET'):                 # [확장 12-16] /admin… (로그인 필요)
            return
        path = urlsplit(self.path).path
        if path == '/api/curricula':
            chat = (parse_qs(urlsplit(self.path).query).get('chat') or [None])[0]      # [P254] 이 대화가 어느 교육과정으로 답하는지(이 방문자의 대화만)
            bound = BINDINGS.get(self._visitor_id(), chat) if chat and len(chat) <= 64 else None
            return self._json(200, {'curricula': EXT.curricula(), 'state': {k: EXT.state.get(k) for k in ('status', 'generation')},
                                    'bound': bound and {'curriculum_id': bound['curriculum_id']}})
        if self.path == '/api/chats' or self.path.startswith('/api/chats/'):
            try:
                store = self._chats()
                return self._json(200, {'conversations': store.list()} if self.path == '/api/chats' else store.get(self.path.removeprefix('/api/chats/')))
            except KeyError:
                return self._json(404, {'error': 'CHAT_NOT_FOUND'})
            except ValueError as error:
                return self._json(400, {'error': 'INVALID_INPUT', 'detail': str(error)})
        if self.path.startswith('/api/request/'):
            budget = self.server.query_runtime.find(self.path.rsplit('/', 1)[-1])
            if not budget:
                return self._json(404, {'error': 'NOT_FOUND'})
            snap = budget.snapshot()
            if budget.partial_text and budget.visitor is not None and budget.visitor == self._visitor_id():   # [12-15 흘려 보내기] 같은 방문자에게만
                snap['partial_text'] = budget.partial_text
            return self._json(200, snap)
        if path == '/api/recovered-answer':
            if len(self.path) > 4096:
                return self._json(400, {'error': 'INVALID_INPUT'})
            params = parse_qs(urlsplit(self.path).query)
            ids = delivery_recovery.identifiers(*(params[k][0] if len(params.get(k, ())) == 1 else None for k in ('chat_id', 'request_id', 'user_id', 'assistant_id')))
            result = delivery_recovery.retrieve(str(STATE), self._visitor_id(), self._chats(), ids)
            return self._json(200, result) if result is not None else self._json(404, {'error': 'NOT_FOUND'})
        if self.path == '/api/health':
            runtime = self.server.query_runtime
            return self._json(200, {'status': 'ok', 'snapshot_id': SNAPSHOT_ID, 'course_count': profile['course_count'],
                                    'runtime_identity': self.server.runtime_identity, 'query_ready': runtime.ready(), 'query_queue': runtime.capacity(),
                                    'grad_records': bool(SERVICE.get('grad_records'))})   # [12-25] 성적표 창의 안내 문구가 실제 설정을 따르게
        if self.path == '/api/service-readiness':
            return self._json(200, {'model_ready': ready.is_set(), 'model': MODEL['name'], 'graph_snapshot_id': SNAPSHOT_ID, 'persistent': True,
                                    'deployment_id': info['deployment_id'], 'version': info['version']})
        if self.path == '/api/public-demo':
            return self._json(200, {'available': False})
        if self.path in PAGES:
            return self._send(200, PAGE_BYTES[self.path], PAGES[self.path][1])
        if self.path == '/curriculum.pdf':
            if PDF_BYTES is None:
                return self._json(404, {'error': 'OFFICIAL_SOURCE_DOWNLOAD_UNAVAILABLE'})
            return self._send(200, PDF_BYTES, 'application/pdf')
        if self.path.startswith('/sources/'):
            if OFFICIAL_SHA not in self.path or PDF_BYTES is None:
                return self._json(404, {'error': 'PRIVATE_SOURCE_DOWNLOAD_DISABLED'})
            target = SOURCE_PATH.fullmatch(self.path)
            if not target or unquote(target[1]) != profile['source_document_id'] or target[2] != OFFICIAL_SHA:
                return self._json(404, {'error': 'REGISTERED_SOURCE_NOT_FOUND'})
            return self._send(200, PDF_BYTES, 'application/pdf')
        return self._json(404, {'error': 'NOT_FOUND'})

    # ── 대화 지우기 ──
    def do_DELETE(self):
        if not self.path.startswith('/api/chats/'):
            return self._json(404, {'error': 'NOT_FOUND'})
        try:
            deleted = self._chats().delete(self.path.removeprefix('/api/chats/'))
            if deleted:
                BINDINGS.forget(self._visitor_id(), self.path.removeprefix('/api/chats/'))
                delivery_recovery.forget(str(STATE), self._visitor_id(), self.path.removeprefix('/api/chats/'))   # [12-24 새판코드-5] 답 다시 주기용 사본도 함께
            return self._json(200 if deleted else 404, {'deleted': deleted})
        except ValueError as error:
            return self._json(400, {'error': 'INVALID_INPUT', 'detail': str(error)})

    # ── 쓰기: 대화 저장, 질문, 취소 ──
    def do_POST(self):
        if self._admin_here() and ADMIN.handle(self, 'POST'):                # [확장 12-16]
            return
        if self.path in ('/api/grad/parse', '/api/grad/judge'):   # [12-16 졸업 판정] 모델 없음 — 질문 줄에 세우지 않음
            return self._grad(self.path.rsplit('/', 1)[1])
        is_chat = self.path == '/api/chats' or self.path.startswith('/api/chats/')
        if not is_chat and self.path not in {'/api/query', '/api/cancel'}:
            return self._json(404, {'error': 'NOT_FOUND'})
        if 'application/json' not in self.headers.get('Content-Type', ''):
            return self._json(415, {'error': 'JSON_REQUIRED'})
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= (16_100_000 if is_chat else 2_000_000):
                return self._json(413, {'error': 'INPUT_SIZE_LIMIT'})
            request = json.loads(self.rfile.read(size).decode('utf-8'))
            if not isinstance(request, dict):
                raise ValueError('JSON request must be an object')
            if is_chat:
                return self._chat_write(request)
            runtime = self.server.query_runtime
            if self.path == '/api/cancel':
                budget = runtime.find(request.get('request_id'))
                if budget:
                    if not budget.done.is_set():
                        budget.cancelled.set()
                    return self._json(200, {'status': budget.snapshot()['status'], 'request_metrics': budget.snapshot()})
                return self._json(404, {'error': 'NOT_FOUND'})
            budget = runtime.start(request.get('request_id'), lambda: self._query(request))
            if budget is None:
                return self._json(429, {'error': 'REQUEST_BUSY', 'answer_text': BUSY_TEXT})
            result = runtime.wait(budget)
            if result is None:
                metrics = budget.snapshot()
                cancelled = metrics['status'] == 'CANCELLED'
                return self._json(200, {'error': 'REQUEST_CANCELLED' if cancelled else 'REQUEST_BUDGET_EXCEEDED',
                                        'answer_text': '요청을 취소했습니다.' if cancelled else '질문 처리 시간 또는 호출 한도에 도달했습니다. 졸업 여부나 학점을 판정하지 않았습니다. 질문을 나누어 다시 입력해 주세요.',
                                        'request_metrics': metrics})
            if isinstance(result, Exception):
                raise result
            status, payload = result
            payload['request_metrics'] = budget.snapshot()
            return self._json(status, payload)
        except (ValueError, TypeError, KeyError, json.JSONDecodeError) as error:
            return self._json(400, {'error': 'INVALID_INPUT', 'detail': str(error)})

    # ── [12-16 졸업 판정] 이수 내역 읽기·판정(프로그램, 모델 없음) ──
    def _grad(self, kind):
        if 'application/json' not in self.headers.get('Content-Type', ''):
            return self._json(415, {'error': 'JSON_REQUIRED'})
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 15_000_000:
                return self._json(413, {'error': 'INPUT_SIZE_LIMIT', 'message': '입력이 너무 큽니다(PDF는 10MB 이하).'})
            request = json.loads(self.rfile.read(size).decode('utf-8'))
            if not isinstance(request, dict):
                raise ValueError('JSON request must be an object')
            kg = service.kg
            if kind == 'parse':
                import base64
                if request.get('pdf_base64'):
                    data = base64.b64decode(request['pdf_base64'], validate=True)
                    if not data.startswith(b'%PDF'):
                        return self._json(400, {'error': 'NOT_PDF', 'message': 'PDF 파일이 아닙니다.'})
                    transcript = grad_judge.parse_pdf(data)
                else:
                    transcript = grad_judge.parse_transcript(str(request.get('text') or '')[:400_000])
                jolup = grad_judge.parse_jolup(request['jolup_text']) if request.get('jolup_text') else None
                checked = grad_judge.judge(kg, transcript, jolup)
                self._grad_record('parse', transcript, None, checked)
                return self._json(200, {'transcript': transcript, 'jolup': jolup, 'check': checked.get('읽기 확인'), 'notices': grad_judge.notices(transcript, checked),
                                        'problem_text': grad_judge.problem_text(transcript)})   # [12-22 P271]
            t = request.get('transcript') if isinstance(request.get('transcript'), dict) else {}
            shown = grad_judge.view(dict(t, courses=(t.get('courses') or [])[:400]))   # [12-24 재검토] 화면이 준 그대로(알림용)
            shown.update({k: t[k] for k in ('missed_lines', 'missed_text') if t.get(k)})
            transcript = grad_judge.grad_clean.transcript(kg, shown)                   # 계산은 다듬은 과목으로(대화의 값표와 같은 목록)
            jolup = request.get('jolup') if isinstance(request.get('jolup'), dict) else None
            result = grad_judge.judge(kg, transcript, jolup)
            self._grad_record('judge', transcript, jolup, result)
            return self._json(200, {'judgment': result, 'notices': grad_judge.notices(shown, result)})
        except Exception as error:   # [12-24 성적표입력-11] 영어 오류 글·연결 끊김 대신 정한 안내. 까닭은 서비스 기록에(이수 내역은 적지 않음)
            print('GRAD_INPUT_ERROR', kind, type(error).__name__, file=sys.stderr, flush=True)
            return self._json(400, {'error': 'INVALID_INPUT', 'message': '넣은 내용을 읽는 중 문제가 생겼습니다. 과목 표의 빈칸을 확인하거나 이수 내역을 다시 넣어 주세요.'})

    def _grad_record(self, kind, transcript, jolup, result):
        """시험판만(settings.service.grad_records): 이름·학번 없이 입학연도·학과·과목·성적·판정. 사용자 결정 2026-12-16(테스터 동의, 운영본은 남기지 않음)."""
        if not SERVICE.get('grad_records'):
            return
        row = {'at': time.strftime('%Y-%m-%dT%H:%M:%S'), 'kind': kind, 'visitor': hashlib.sha256(self._visitor_id().encode()).hexdigest()[:12],
               'read_as': transcript.get('read_as'), 'pdf_problem': transcript.get('pdf_problem'), 'department': transcript.get('department'),
               'admission_year': transcript.get('admission_year'), 'course_count': len(transcript.get('courses') or []),
               'courses': transcript.get('courses') if kind == 'judge' else None, 'jolup': jolup,
               'missed_lines': int(transcript.get('missed_lines') or 0),   # [12-22 P276] 줄 수
               'read_check': result.get('읽기 확인'),
               'conclusion': result.get('결론'), 'rows': [{k: r.get(k) for k in ('요건', '결과', '부족')} for r in result.get('요건별') or []]}
        with open(STATE / 'grad_records.private.jsonl', 'a', encoding='utf-8') as f:
            f.write(json.dumps(row, ensure_ascii=False) + '\n')

    def _chat_write(self, request):
        store = self._chats()
        try:
            if self.path.endswith('/clarification/cancel'):
                cid = self.path.removeprefix('/api/chats/').removesuffix('/clarification/cancel')
                store.require(cid)
                if type(request.get('erase_events', False)) is not bool:
                    raise ValueError('CHAT_ERASE_EVENTS_BOOLEAN')
                store.discard_pending(cid, erase_events=request.get('erase_events', False))
                return self._json(200, {'cancelled': True})
            if request.get('expected_snapshot_id', SNAPSHOT_ID) != SNAPSHOT_ID:
                return self._json(409, {'error': 'GRAPH_SNAPSHOT_CHANGED'})
            if self.path == '/api/chats':
                return self._json(201, store.create(title=request.get('title', '새 대화'), graph_snapshot_id=SNAPSHOT_ID))
            cid = self.path.removeprefix('/api/chats/')
            return self._json(200, store.save(cid, expected_revision=request['expected_revision'], title=request['title'], graph_snapshot_id=SNAPSHOT_ID,
                                              snapshot=request['snapshot'], archive_payloads=request.get('archive_payloads'),
                                              return_archive_refs='archive_payloads' in request))
        except RevisionConflict:
            return self._json(409, {'error': 'CHAT_REVISION_CONFLICT'})
        except KeyError as error:
            if error.args == ('CHAT_NOT_FOUND',):
                return self._json(404, {'error': 'CHAT_NOT_FOUND'})
            raise

    # ── 질문 하나(줄 선 차례가 온 뒤 이 함수가 돈다) ──
    def _query(self, request):
        key = self._visitor_id()
        if CURRENT.get() is not None:
            CURRENT.get().visitor = key
        received = time.time()
        mids = request.get('message_ids') or {}
        previous = delivery_recovery.identifiers(request.get('chat_id'), request.get('request_id'), mids.get('user'), mids.get('assistant'))
        if previous:          # 같은 질문을 다시 보낸 것(전달이 끊겼던 것)이면 저장해 둔 답을 돌려준다
            cached = delivery_recovery.retrieve(str(STATE), key, self._chats(), previous, expected_question=request.get('utterance', ''))
            if cached is not None:
                return 200, cached
        chars = len(str(request.get('utterance') or ''))
        if chars > SERVICE['max_question_chars']:
            event('QUERY', visitor=key[:8], request_id=request.get('request_id'), chat_id=request.get('chat_id'), http_status=400, error='QUESTION_TOO_LONG', question_chars=chars)
            return 400, {'error': 'QUESTION_TOO_LONG', 'answer_text': TOO_LONG_TEXT}
        if not ready.is_set():
            event('QUERY', visitor=key[:8], request_id=request.get('request_id'), chat_id=request.get('chat_id'), http_status=503, error='MODEL_PREPARING', question_chars=chars)
            return 503, {'error': 'MODEL_PREPARING', 'answer_text': '모델 연결을 준비하고 있습니다. 잠시 후 다시 질문해 주세요.'}
        status, payload = self._answer(request)
        if records:
            budget = CURRENT.get()      # 차선을 잡은 뒤라 줄 선 시간은 요청 예산이 잰 값
            records.audit(key, request, received, status, payload, SERVICE['queue'], budget.queued_seconds if budget is not None else None)
        displayed = public_display(payload)
        if status == 200 and not displayed.get('error'):
            delivery_recovery.save_reply(str(STATE), key, request, displayed, store=self._chats())
        return status, displayed

    def _answer(self, request):
        """판정 실행판 server.Handler._query의 패키지 경로(operation_service, use_local_llm, 확인 대기 없음)와 같은 응답."""
        try:
            checkpoint('INPUT')
            if request.get('expected_snapshot_id', SNAPSHOT_ID) != SNAPSHOT_ID:
                return 409, {'error': 'GRAPH_SNAPSHOT_CHANGED', 'answer_status': 'REQUEST_PRECONDITION_FAILED_MODEL_NOT_CALLED',
                             'answer_text': '자료 버전이 바뀌었습니다. 저장하지 못한 내용은 보존하고 대화를 다시 불러와 적용 자료를 확인해 주세요.'}
            state = request.get('student_state')
            conversation_id = request.get('chat_id')
            chats = self._chats()
            if conversation_id is not None:
                chats.require(conversation_id)
                pending = chats.pending_for(conversation_id)
                if pending is not None and request.get('clarification_id') != pending['id']:
                    return 409, {'error': 'CLARIFICATION_REPLY_OR_EXPLICIT_CANCEL_REQUIRED',
                                 'answer_text': '이 대화에는 확인을 기다리는 질문이 있습니다. 실제 답변을 보내거나 명시적으로 취소한 뒤 새 질문을 진행해 주세요.'}
            if 'structured_query' in request or not request.get('use_local_llm', True):
                raise ValueError('ONLY_NATURAL_LANGUAGE_MODEL_QUERIES')      # 운영 화면은 보내지 않는 옛 진단 경로
            context = request.get('context') or {}
            if not isinstance(context, dict) or '_clarification_turn' in context:
                raise ValueError('Client cannot invent clarification context')
            if state is not None and context.get('_student_graph_snapshot_id', SNAPSHOT_ID) != SNAPSHOT_ID:
                return 200, {'answer_status': 'STUDENT_STATE_GRAPH_REVIEW_REQUIRED', 'answer_text': '이전 자료 버전에서 적용한 학생 정보입니다. 새 자료에서 확인 후 다시 적용하거나 학생 정보를 비우고 질문해 주세요.'}
            if request.get('clarification_id') is not None:
                return 409, {'error': 'PROTOTYPE_FOLLOWUP_NOT_INTEGRATED', 'answer_text': '기존 확인 대기를 명시적으로 취소하고 확인한 조건을 포함한 전체 질문을 입력해 주세요.'}
            history = {}
            state_graph = context.get('_student_graph_snapshot_id')
            if conversation_id is not None:
                saved = chats.get(conversation_id, include_archives=False)
                history['conversation'] = conversation_before_request(saved['snapshot'], request)
                if state is None and saved['snapshot']['student_state'] is not None:
                    state, state_graph = saved['snapshot']['student_state'], saved['graph_snapshot_id']
            try:
                with EXT.lock:                         # [확장 12-16·12-22] 기본 + 켜진 확장 그래프(없으면 기본 service 그대로)
                    before = history.get('conversation') or []
                    view, changed = BINDINGS.choose(self._visitor_id(), conversation_id, before, request.get('curriculum_id'), EXT.view)
                    if changed:                        # [P247] 대화를 시작한 뒤 자료가 바뀜: 모델을 부르지 않고 새 대화 안내(30턴 안내와 같은 꼴)
                        reply = view['service'].limit_reply(conversation_id, before, sum(m['role'] == 'user' for m in before), time.perf_counter())
                        reply.update(answer_text=CHANGED_TEXT, failure_code='EXTENSION_VERSION_CHANGED', context_limit=dict(reply['context_limit'], unit='EXTENSION_VERSION'))
                    else:
                        other = state is not None and view['curriculum_id'] != EXT.base_id      # [12-23 합친 판] 다른 교육과정 대화에서는 이수 내역을 쓰지 않음
                        if other:
                            state = state_graph = None
                        reply = view['service'].query(request['utterance'], None, student_state=state, conversation_id=conversation_id,
                                                      student_graph_snapshot_id=state_graph, **history)
                reply['extension_generation'] = view['generation']      # [P253] 실제로 답한 판
                if not changed and other:
                    reply['grad_ignored'] = True
                return 200, reply
            except (ValueError, TypeError, KeyError, OSError, TimeoutError) as error:
                if isinstance(error, RequestStopped):
                    raise
                if isinstance(error, (URLError, TimeoutError)):
                    status, answer = 'MODEL_TRANSPORT_FAILED', '모델 서비스에 연결하거나 응답을 받지 못해 답변을 확정하지 않았습니다.'
                elif isinstance(error, OSError):
                    status, answer = 'SERVICE_IO_FAILED', '서비스 연결 또는 자료 읽기에 실패해 답변을 확정하지 않았습니다.'
                else:
                    status, answer = 'MODEL_OR_GRAPH_INTERPRETATION_FAILED', '질문의 의미와 그래프 조회 연결을 확인하지 못해 답변을 확정하지 않았습니다.'
                return 200, {'service_mode': 'LOCAL_GRAPH_PROTOTYPE', 'answer_status': status, **deepcopy(getattr(error, 'completed_interpretation', {})),
                             'answer_text': answer, 'failure_code': str(error) if isinstance(error, ValueError) else type(error).__name__,
                             'model_failure_fallback': False, 'final_screen_measured': False}
        except (ValueError, TypeError, KeyError, json.JSONDecodeError) as error:
            return 400, {'error': 'INVALID_INPUT', 'detail': str(error)}


Q = SERVICE['queue']
assert Q['lanes'] == 1, 'ONE_MODEL_SERVER_ONE_LANE'
ThreadingHTTPServer.allow_reuse_address = False   # 윈도우에서 재사용 옵션은 이미 쓰는 포트에 겹쳐 바인드되게 한다(12-11 점검에서 옛 서버가 요청을 가로챔) → 쓰는 중이면 여기서 실패
ThreadingHTTPServer.request_queue_size = 128           # 동시에 들어오는 연결 대기(판정 실행판 서버와 같은 값)
http = ThreadingHTTPServer(('127.0.0.1', info['local_port']), Handler)
http.timeout, http.daemon_threads = 1, True
WARMUP_RUNTIME = Runtime(seconds=180, max_calls=SERVICE['max_model_calls'], lanes=1, queue_limit=0, queue_seconds=1)
http.query_runtime = Runtime(seconds=TURN_SECONDS, grace=GRACE_SECONDS, max_calls=SERVICE['max_model_calls'], lanes=Q['lanes'], queue_limit=Q['limit'], queue_seconds=Q['seconds'])
http.runtime_identity = {'service_mode': 'PERSISTENT_SELECTED_' + info['version'].upper() + '_PV2', 'answer_writer': MODEL['name'] + ' (same server as selection)',
                         'query_queue': Q, 'provider_parallel': 1, 'model': MODEL['name'], 'graph': SNAPSHOT_ID, 'mode': 'SEMANTIC_QUERY',
                         'full_acceptance_complete': False, 'visitor_conversations_isolated': True, 'fixed_web_expiry_seconds': None,
                         'model_idle_unload_seconds': None, 'known_failures_preserved': True, 'complete_acceptance_verified': False}
save(status='WEB_READY_MODEL_PREPARING', local_pid=os.getpid(), local_url='http://127.0.0.1:%d/' % info['local_port'], model_ready=False, pipeline_sizes=service.sizes)
write_json(STATE / 'deployment_settings.private.json', {
    'version': info['version'], 'deployment_id': info['deployment_id'], 'pins_sha256': info['pins_sha256'], 'graph_snapshot_id': info['graph_snapshot_id'],
    'graph_path_sha256': info['graph_sha256'], 'endpoint': ENDPOINT, 'model': MODEL,
    'selection_options': dict(service.options), 'writer_options': service.writer_options, 'pipeline_sizes': service.sizes, 'service': SERVICE,
    'gpu_index': info['gpu_index'], 'service_started_at': time.time(), 'records': bool(records)}, indent=1)
event('SERVICE_START', pid=os.getpid(), endpoint=ENDPOINT['kind'])
threading.Thread(target=model_loop, daemon=True).start()


def keep_loop():
    """보관 사본 정리 — 다시 오지 않는 방문자의 것도 하루가 지나면 지운다."""
    while not STOP.exists():
        delivery_recovery.sweep(str(STATE))
        time.sleep(3600)


threading.Thread(target=keep_loop, daemon=True).start()
try:
    while not STOP.exists():
        http.handle_request()
finally:
    http.server_close()
    if remote:
        remote.close()
    save(status='STOPPED_LOCAL_SERVICE_REMOTE_MODEL_NOT_TOUCHED', model_ready=False)
