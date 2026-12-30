"""운영을 멈추고(우리 것만) 정리됐는지 확인한다.

사용: stop_operating.py 읽기 전용: 지금 상태(로컬 프로세스·서버의 우리 운영 프로세스·GPU)
      stop_operating.py --execute 로컬(웹·터널·Neo4j·수집기·감시자)과 서버 모델(Qwen llama-server 하나)까지 모두 멈춤 → VERIFIED_OPERATING_STOPPED
      stop_operating.py --execute --local-only 로컬만 멈춤(서버 모델은 그대로 — 곧 다시 띄울 때)
      stop_operating.py --execute --remote-only 서버 모델만 멈춤
방법: 로컬은 상태 폴더의 STOP 파일 → 감시자가 자기가 띄운 프로세스를 끝내고 끝남. 남은 것이 있으면 기록된 pid 중 명령줄이 우리 것인 것만 끝낸다.
      서버는 우리 운영 폴더의 stop 파일 → 감시자(remote_operating_guard.py)가 자기 자식 그룹(UID·시작 시각·작업 폴더 확인)을 끄고 끝남.
      다른 사람의 프로세스·개발 lease·개발 llama-server·개발용 Neo4j는 건드리지 않는다. 서버의 폴더·모델 파일·기록은 지우지 않는다.
다시 띄우기: prepare_operating.py prepare <GPU 번호> [--public] → launch_operating.py. 공개 주소는 새로 바뀐다."""

from pathlib import Path
import json, shlex, sys, time

S = Path(__file__).resolve().parent
sys.path.insert(0, str(S))
import local_procs
from operating_state import cfg, state, inv, STATUS, local_status

execute = '--execute' in sys.argv
do_local = '--remote-only' not in sys.argv
do_remote = '--local-only' not in sys.argv
client = inv.connection()[0] if do_remote or not execute else None
run = lambda code, t=60: json.loads(inv.execute(client, 'python3 -c ' + shlex.quote(code), timeout=t)['stdout'])
out = {'time': time.time(), 'execute': execute, 'local': do_local, 'remote': do_remote}
try:
    out['before'] = {'local': local_status(), 'remote': run(STATUS) if client else None}
    print('BEFORE', json.dumps(out['before'], ensure_ascii=False))
    if not execute:
        raise SystemExit(0)
    if do_local:
        (state / 'STOP').touch()
        for _ in range(40):
            time.sleep(3)
            now = local_status()
            if not now['own_alive']:
                break
        for key, pid in now['own_alive'].items():  # 감시자가 못 끝낸 우리 프로세스(pid와 명령줄이 모두 맞는 것만)
            local_procs.kill_tree(pid)
        time.sleep(2)
        out['after_local'] = local_status()
    if do_remote:
        run(
            'import pathlib,os,json;root=pathlib.Path(%r);assert root.stat().st_uid==os.getuid();(root/"stop").touch();print(json.dumps({"own_stop":True}))'
            % cfg['remote']
        )
        for _ in range(40):
            time.sleep(4)
            after = run(STATUS)
            if not after['own_processes']:
                break
        out['after_remote'] = after
    local_ok = not do_local or (
        not out['after_local']['own_alive'] and not any(out['after_local']['ports_open'].values())
    )
    remote_ok = not do_remote or (
        not out['after_remote']['own_processes']
        and not out['after_remote']['gpu_apps_own']
        and (out['after_remote']['guard_status'] or {}).get('status') == 'STOPPED'
    )
    out['status'] = (
        (
            'VERIFIED_OPERATING_STOPPED'
            if do_local and do_remote
            else 'VERIFIED_LOCAL_STOPPED_REMOTE_MODELS_KEPT' if do_local else 'VERIFIED_REMOTE_MODELS_STOPPED'
        )
        if local_ok and remote_ok
        else 'NOT_VERIFIED'
    )
    out['root_and_model_files_kept'] = True
    print('AFTER', json.dumps({k: out.get(k) for k in ('after_local', 'after_remote')}, ensure_ascii=False))
    (state / ('stop_%s.private.json' % time.strftime('%Y%m%d-%H%M%S'))).write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8'
    )
    print(out['status'])
finally:
    if client:
        client.close()
