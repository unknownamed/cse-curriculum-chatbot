"""로컬 감시자: 운영 전용 Neo4j · 운영 서비스(로컬 웹) · (기록이 켜졌을 때만) 기록 수집기 · (public일 때만) 공개 터널을 띄우고, 죽으면 다시 띄운다.

사용: operating_supervisor.py --config operating_prepared.private.json [--execute]
      (--execute 없이: 설정·pins만 확인. 띄우는 것은 launch_operating.py가 이 스크립트를 분리된 프로세스로 실행한다)
멈춤: 상태 폴더에 STOP 파일(stop_operating.py가 만든다). 그러면 서비스 → 터널 → 수집기 → Neo4j 순으로 우리가 띄운 프로세스만 끝낸다.
      서버의 모델은 여기서 끄지 않는다(stop_operating.py가 따로 끈다).
터널: 임시 주소(trycloudflare)라 cloudflared가 다시 뜨면 주소가 바뀐다. 그래서 프로세스가 죽었을 때와, 공개 주소 확인이 10분 넘게 계속 실패할 때만 다시 띄운다.
상태: <상태 폴더>/supervisor.private.json (public_url, 각 프로세스 pid·다시 띄운 횟수, model_ready)"""

from pathlib import Path
import argparse, ctypes, json, os, re, socket, subprocess, sys, time, urllib.request

sys.dont_write_bytecode = True
S = Path(__file__).resolve().parent
sys.path.insert(0, str(S))
from common import digest as sha, verify_release


def port_open(port):
    with socket.socket() as s:
        s.settimeout(1)
        try:
            s.connect(('127.0.0.1', port))
            return True
        except OSError:
            return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--config', type=Path, required=True)
    ap.add_argument('--execute', action='store_true')
    a = ap.parse_args()
    cfg = json.loads(a.config.read_bytes())
    verify_release(
        {
            'root': cfg['release_root'],
            'pins': cfg['pins'],
            'pins_sha256': cfg['pins_sha256'],
            'graph_path': cfg['graph_path'],
            'graph_sha256': cfg['graph_sha256'],
            'profile': cfg['profile'],
        }
    )
    cf = Path(cfg['cloudflared'])
    assert not cfg.get('public') or sha(cf) == cfg['cloudflared_sha256']
    for ref in (cfg['inventory'], cfg['remote_guard']):
        assert sha(ref['path']) == ref['sha256'], 'PINNED_FILE_CHANGED'
    if not a.execute:
        print(
            json.dumps(
                {
                    'state': 'PREPARED_ONLY',
                    'model_calls': 0,
                    'servers_started': 0,
                    'tunnels_started': 0,
                    'version': cfg['version'],
                }
            )
        )
        return
    assert cfg.get('remote_prepared') and cfg['expiration_seconds'] is None
    state_root = Path(cfg['state_root'])
    stop = state_root / 'STOP'
    sys.stdout = sys.stderr = (state_root / 'supervisor.log').open(
        'a', encoding='utf-8', buffering=1
    )  # 분리 실행이라 화면이 없다: 오류는 여기 남긴다
    assert state_root.is_dir() and not stop.exists(), 'STATE_FOLDER_STOPPED'
    status = state_root / 'supervisor.private.json'
    flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    python = cfg.get('python') or sys.executable
    local = 'http://127.0.0.1:' + str(cfg['local_port'])
    state = {
        'status': 'STARTING',
        'supervisor_pid': os.getpid(),
        'version': cfg['version'],
        'restarts': {'neo4j': 0, 'service': 0, 'tunnel': 0, 'collector': 0},
        'tunnel_restarts_for_unreachable_address': 0,
        'fixed_expiry_seconds': None,
        'other_processes_modified': False,
        'stop_file': str(stop),
        'started_at': time.time(),
    }
    procs = {}
    logs = []

    def save():
        state['updated_at'] = time.time()
        tmp = status.with_suffix('.tmp')
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding='utf-8')
        for _ in range(40):
            try:
                tmp.replace(status)
                break
            except PermissionError:
                time.sleep(0.05)

    def start(name, argv, env=None, cwd=S):
        if name in procs:
            state['restarts'][name] += 1
        log = state_root / ('%s_%d.log' % (name, state['restarts'][name]))
        handle = log.open('ab')
        logs.append(handle)
        procs[name] = subprocess.Popen(
            argv,
            cwd=cwd,
            stdout=handle,
            stderr=handle,
            stdin=subprocess.DEVNULL,
            creationflags=flags,
            env=dict(os.environ, **(env or {})),
        )
        state[name + '_pid'] = procs[name].pid
        state[name + '_log'] = str(log)
        state[name + '_started_at'] = time.time()
        return log

    def dead(name):
        return name not in procs or procs[name].poll() is not None

    def kill_tree(name):
        """우리가 띄운 그 프로세스와 그 자식만 끝낸다(pid를 지정한 taskkill /T)."""
        if name in procs and procs[name].poll() is None:
            subprocess.run(
                ['taskkill', '/PID', str(procs[name].pid), '/T', '/F'],
                capture_output=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            try:
                procs[name].wait(timeout=20)
            except subprocess.TimeoutExpired:
                pass

    ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)  # 감시자가 도는 동안 PC가 절전으로 들어가지 않게
    neo = cfg['neo4j']
    tunnel_log = None
    public_checked = 0.0
    public_failed_since = None
    try:
        while not stop.exists():
            # ① 운영 전용 Neo4j
            if dead('neo4j'):
                if 'neo4j' not in procs and port_open(neo['bolt_port']):
                    raise RuntimeError('NEO4J_OPERATING_PORT_ALREADY_IN_USE')
                if 'neo4j' in procs:
                    time.sleep(3)
                start('neo4j', neo['argv'], env=neo['env'], cwd=neo['home'])
            state['neo4j_port_open'] = port_open(neo['bolt_port'])
            # ② 운영 서비스(로컬 웹)
            if dead('service'):
                if 'service' in procs:
                    time.sleep(3)
                start('service', [python, '-B', '-X', 'utf8', str(S / 'operating_service.py'), str(a.config.resolve())])
            web = False
            try:
                with urllib.request.urlopen(local + '/api/service-readiness', timeout=3) as response:
                    ready = json.load(response)
                web = ready.get('deployment_id') == cfg['deployment_id']
                state['model_ready'] = bool(web and ready['model_ready'])
                if web:
                    state['version'] = ready.get('version', cfg['version'])
            except Exception:
                state['model_ready'] = False
            # ③ 공개 터널
            if web and cfg.get('public') and dead('tunnel'):
                if 'tunnel' in procs:
                    time.sleep(3)
                tunnel_log = start(
                    'tunnel', [str(cf), 'tunnel', '--url', local, '--no-autoupdate', '--protocol', 'http2']
                )
                public_failed_since = None
                state.pop('public_url', None)
            if tunnel_log is not None:
                urls = re.findall(
                    r'https://[a-z0-9-]+\.trycloudflare\.com', tunnel_log.read_text(encoding='utf-8', errors='replace')
                )
                if urls:
                    state['public_url'] = urls[-1]
            if web and state.get('public_url') and not dead('tunnel') and time.time() - public_checked > 60:
                public_checked = time.time()
                try:
                    with urllib.request.urlopen(state['public_url'] + '/api/service-readiness', timeout=15) as response:
                        ok = json.load(response).get('deployment_id') == cfg['deployment_id']
                except Exception:
                    ok = False
                state['public_ok'] = ok
                state['public_checked_at'] = public_checked
                if ok:
                    public_failed_since = None
                elif public_failed_since is None:
                    public_failed_since = public_checked
                elif (
                    public_checked - public_failed_since > 600
                ):  # 10분 넘게 공개 주소가 안 열림 → 터널을 다시 띄운다(주소가 바뀜)
                    kill_tree('tunnel')
                    state['tunnel_restarts_for_unreachable_address'] += 1
                    public_failed_since = None
            # ④ 기록 수집기(우리 운영 서버에서 기록을 켰을 때만)
            if cfg['records'] and dead('collector'):
                if 'collector' in procs:
                    time.sleep(3)
                start('collector', [python, '-B', '-X', 'utf8', str(S / 'collect_records_loop.py')])
            public_ok = not cfg.get('public') or (not dead('tunnel') and state.get('public_url'))
            state['status'] = 'RUNNING' if web and state.get('model_ready') and public_ok else 'PREPARING_OR_RECOVERING'
            save()
            time.sleep(3)
    except Exception as error:
        state['error'] = (
            type(error).__name__ + ':' + (str(error) if re.fullmatch(r'[A-Z0-9_]{1,60}', str(error)) else '')
        )
    finally:
        stop.touch(exist_ok=True)
        for name, wait in (('service', 40), ('collector', 60)):  # STOP 파일을 보고 스스로 끝난다
            if name in procs:
                try:
                    procs[name].wait(timeout=wait)
                except subprocess.TimeoutExpired:
                    kill_tree(name)
        kill_tree('tunnel')
        kill_tree('neo4j')
        for handle in logs:
            handle.close()
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
        state['status'] = 'STOPPED'
        state['children_alive_after_stop'] = [n for n in procs if procs[n].poll() is None]
        save()


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception:
        import traceback

        traceback.print_exc()
        raise
