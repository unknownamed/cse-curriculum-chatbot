"""로컬 감시자(operating_supervisor.py)를 따로 도는 프로세스로 띄운다. 띄운 창을 닫아도 계속 돈다.

사용: launch_operating.py 준비된 설정(operating_prepared.private.json)과 상태 폴더로 띄우고, 공개 주소·모델 준비까지 기다려 결과를 출력
먼저 prepare_operating.py prepare가 끝나 있어야 한다. 이미 감시자가 돌고 있으면 띄우지 않는다.
같은 상태 폴더로 다시 띄울 때(PC를 껐다 켠 뒤 등): 상태 폴더의 STOP 파일이 없어야 한다 — 정지 뒤에는 prepare부터 다시 한다(새 상태 폴더)."""

from pathlib import Path
import datetime, json, socket, sys, time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import local_procs
from common import CURRENT_STATE, PREPARED  # noqa: E402

config_path = PREPARED
cfg = json.loads(config_path.read_bytes())
state = Path(cfg['state_root'])
assert state.is_dir() and not (state / 'STOP').exists(), 'STATE_FOLDER_STOPPED_OR_MISSING'
assert CURRENT_STATE.read_text(encoding='utf-8').strip() == str(state)
status_path = state / 'supervisor.private.json'
if status_path.exists():
    old = json.loads(status_path.read_bytes())
    alive = local_procs.describe([old.get('supervisor_pid')])
    assert not any('operating_supervisor.py' in c for c in alive.values()), 'SUPERVISOR_ALREADY_RUNNING'
for port in (cfg['local_port'], cfg['neo4j']['bolt_port'], cfg['neo4j']['http_port']):
    with socket.socket() as s:
        s.bind(('127.0.0.1', port))  # 우리 포트가 비어 있어야 함(남은 프로세스가 있으면 stop_operating.py로 정리)
python = str(Path(cfg['python']))
script = HERE / 'operating_supervisor.py'
line = '"%s" -B -X utf8 "%s" --config "%s" --execute' % (python, script, config_path)
pid = local_procs.launch_detached(line, HERE)
# 웹 멈춤 지킴이(web_watchdog.py): 서비스가 살아 있는데 웹이 60초 넘게 응답하지 않으면 그 서비스만 끝내 감시자가 다시 띄우게 한다
watchdog_pid = local_procs.launch_detached(
    '"%s" -B -X utf8 "%s" "%s"' % (python, HERE / 'web_watchdog.py', config_path), HERE
)
launch = {
    'config': str(config_path),
    'script': str(script),
    'pid': pid,
    'web_watchdog_pid': watchdog_pid,
    'started_at': datetime.datetime.now().astimezone().isoformat(),
    'method': 'WMI Win32_Process.Create (detached from this session)',
}
(state / ('launch_%s.private.json' % time.strftime('%Y%m%d-%H%M%S'))).write_text(
    json.dumps(launch, ensure_ascii=False, indent=2), encoding='utf-8'
)
print(json.dumps({'launched': True, 'supervisor_pid': pid, 'state_root': str(state)}, ensure_ascii=False), flush=True)
wait = int(sys.argv[1]) if len(sys.argv) > 1 else 900
until = time.time() + wait
last = None
while time.time() < until:
    time.sleep(5)
    try:
        s = json.loads(status_path.read_bytes())
    except (OSError, ValueError):
        continue
    service = {}
    try:
        service = json.loads(config_path.read_bytes())
    except (OSError, ValueError):
        pass
    now = (s.get('status'), service.get('status'))
    if now != last:
        print(
            json.dumps(
                {
                    'supervisor': now[0],
                    'service': now[1],
                    'last_model_error': service.get('last_model_error_code') or service.get('last_model_error'),
                    'at': time.strftime('%H:%M:%S'),
                },
                ensure_ascii=False,
            ),
            flush=True,
        )
        last = now
    if s.get('status') == 'RUNNING':
        print(
            json.dumps(
                {
                    'status': 'RUNNING',
                    'local_url': service.get('local_url'),
                    'public_url': s.get('public_url'),
                    'model_ready': s.get('model_ready'),
                    'preparation': service.get('slot_preparation'),
                },
                ensure_ascii=False,
            )
        )
        raise SystemExit(0)
    if s.get('status') == 'STOPPED':
        print(json.dumps({'status': 'STOPPED', 'error': s.get('error')}))
        raise SystemExit(1)
print(json.dumps({'status': 'NOT_READY_WITHIN_WAIT', 'supervisor': last}))
raise SystemExit(1)
