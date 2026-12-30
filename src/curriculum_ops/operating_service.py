"""웹 서비스: 화면과 API, 대화 저장, 질문 줄 세우기, GPU 서버의 llama-server와 Neo4j 연결.

사용: operating_service.py <설정 파일> (operating_supervisor.py가 띄우고 죽으면 다시 띄운다. 설정은 prepare_operating.py가 쓴다)
설정의 endpoint:
  {"kind": "ssh"} 운영. 서버의 우리 감시자(remote_operating_guard.py)를 확인·기동하고 SSH 채널로 llama-server에 보낸다.
  {"kind": "local", "port": N} 점검. 이 PC의 포트(개발 서버 중계 등)로 보낸다 — 서버 프로세스는 건드리지 않는다.

답은 release/answer의 pipeline.Service가 만든다. 모델 요청은 release/serving/llama_client.py가 보낸다.
질문 하나의 시간 상한(settings.service.turn_seconds, 줄 선 시간 제외)을 넘기면 생성을 끊고 안내한다.
여기서 정하는 것:
  - 질문 글자 수 상한(settings.service.max_question_chars) — 넘으면 모델을 부르지 않고 나눠 달라고 안내.
  - 대화 턴 한도는 settings.service.conversation_limit_turns(패키지 값 30을 운영 설정으로 덮음).
  - 고르기 입력 + 생성 한도가 서버 문맥(65,536)을 넘으면 보내기 전에 대화 한도 안내(앞 대화를 자르지 않음).
  - 연결이 끊기면 다시 잇기, 방문자별 대화 저장·공개 표시·답 복구, 모델 준비 전 "준비 중" 안내.
  - 운영 기록(질문마다 답 자료·사건 줄)은 settings.service.records가 켜졌을 때만 operating_records.py로 남긴다. 이 저장소에는 그 모듈이 없으므로 false로 둔다.
이 서비스가 멈춰도 서버의 모델은 끄지 않는다(stop_operating.py가 끈다)."""

import os
import sys
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import answer_engine  # noqa: E402
import delivery_recovery  # noqa: E402
import service_state  # noqa: E402
import web_handler  # noqa: E402
from common import write_json  # noqa: E402

ThreadingHTTPServer.allow_reuse_address = (
    False  # 윈도우에서 재사용 옵션은 이미 쓰는 포트에 겹쳐 바인드되게 한다 → 쓰는 중이면 여기서 실패
)
ThreadingHTTPServer.request_queue_size = 128  # 동시에 들어오는 연결 대기
http = ThreadingHTTPServer(('127.0.0.1', service_state.info['local_port']), web_handler.Handler)
http.timeout, http.daemon_threads = 1, True
http.query_runtime = answer_engine.QUESTIONS
http.runtime_identity = {
    'service_mode': 'PERSISTENT_SELECTED_' + service_state.info['version'].upper() + '_PV2',
    'answer_writer': service_state.MODEL['name'] + ' (same server as selection)',
    'query_queue': answer_engine.QUEUE,
    'provider_parallel': 1,
    'model': service_state.MODEL['name'],
    'graph': answer_engine.SNAPSHOT_ID,
    'mode': 'SEMANTIC_QUERY',
    'full_acceptance_complete': False,
    'visitor_conversations_isolated': True,
    'fixed_web_expiry_seconds': None,
    'model_idle_unload_seconds': None,
    'known_failures_preserved': True,
    'complete_acceptance_verified': False,
}
service_state.save(
    status='WEB_READY_MODEL_PREPARING',
    local_pid=os.getpid(),
    local_url='http://127.0.0.1:%d/' % service_state.info['local_port'],
    model_ready=False,
    pipeline_sizes=answer_engine.service.sizes,
)
write_json(
    service_state.STATE / 'deployment_settings.private.json',
    {
        'version': service_state.info['version'],
        'deployment_id': service_state.info['deployment_id'],
        'pins_sha256': service_state.info['pins_sha256'],
        'graph_snapshot_id': service_state.info['graph_snapshot_id'],
        'graph_path_sha256': service_state.info['graph_sha256'],
        'endpoint': service_state.ENDPOINT,
        'model': service_state.MODEL,
        'selection_options': dict(answer_engine.service.options),
        'writer_options': answer_engine.service.writer_options,
        'pipeline_sizes': answer_engine.service.sizes,
        'service': service_state.SERVICE,
        'gpu_index': service_state.info['gpu_index'],
        'service_started_at': time.time(),
        'records': bool(service_state.records),
    },
    indent=1,
)
service_state.event('SERVICE_START', pid=os.getpid(), endpoint=service_state.ENDPOINT['kind'])


def keep_loop():
    """보관 사본 정리 — 다시 오지 않는 방문자의 것도 하루가 지나면 지운다."""
    while not service_state.STOP.exists():
        delivery_recovery.sweep(str(service_state.STATE))
        time.sleep(3600)


threading.Thread(target=answer_engine.model_loop, daemon=True).start()
threading.Thread(target=keep_loop, daemon=True).start()
try:
    while not service_state.STOP.exists():
        http.handle_request()
finally:
    http.server_close()
    if answer_engine.remote:
        answer_engine.remote.close()
    service_state.save(status='STOPPED_LOCAL_SERVICE_REMOTE_MODEL_NOT_TOUCHED', model_ready=False)
