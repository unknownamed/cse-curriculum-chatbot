"""연구실 서버에서 실행(표준 라이브러리만): 모델 서버(Qwen llama-server 하나)의 감시자. 다른 사람 프로세스는 건드리지 않는다.

사용: python3 operating_guard_h15b.py <우리 운영 폴더> <GPU UUID> <포트> <llama-server 빌드 폴더> <설정 JSON>
  (우리 운영 폴더에서 nohup으로. 로컬 운영 서비스 operating_service.py가 올리고 띄운다)
설정 JSON: {"blob", "server_sha256", "context", "threads", "speculative": [...], "need_mib", "margin_mib"} — config/settings.json의 model 칸
띄우는 명령줄
  llama-server -m <Qwen GGUF> -c 65536 -np 1 -ngl 999 --device CUDA0 --threads 8 --threads-batch 8 --slot-save-path <운영 폴더>/llama_slots
               --cache-ram 0 --ctx-checkpoints 0 --jinja --no-warmup --spec-type draft-mtp --spec-draft-n-max 3
  (온도 0·시드 42·생각 끔·문법은 요청 쪽이 정한다)
규칙:
  - 죽으면 다시 띄운다. <운영 폴더>/stop 파일이 생기면 끄고 끝낸다.
  - 띄우기 전 GPU 여유 ≥ 실측 점유(need_mib) + 다른 사용자 몫(margin_mib, 약 1GB). 모자라면 기다린다(WAITING_FOR_MEMORY).
  - 실행 중에는 GPU 여유가 줄어도 우리 모델을 내리지 않는다.
    다른 사람 프로세스도 건드리지 않는다. 여유는 상태 기록(free_mib)에만 남긴다.
  - 끌 때는 우리 UID·시작 시각·프로세스 그룹·작업 폴더가 모두 맞는 프로세스에만 신호를 보낸다.
기록(운영 폴더): guard_owner.json(감시자), llama_owner.json(uid·pid·pgrp·start_ticks·cwd·gpu·port), guard_status.json, guard_events.jsonl
"""

import hashlib, json, os, pathlib, signal, subprocess, sys, time, urllib.request

root = pathlib.Path(sys.argv[1])
gpu = sys.argv[2]
port = int(sys.argv[3])
build = pathlib.Path(sys.argv[4])
cfg = json.loads(sys.argv[5])
uid = os.getuid()
GUARD = 'operating_guard_h15b'
assert root.parent == pathlib.Path('/var/tmp') and root.resolve() == root
assert root.stat().st_uid == uid
assert build.parent == pathlib.Path('/var/tmp') and build.stat().st_uid == uid
MODEL = root / 'models/blobs' / cfg['blob']
SERVER = build / 'build/bin/llama-server'
assert MODEL.is_file() and MODEL.stat().st_uid == uid and SERVER.is_file()
assert hashlib.sha256(SERVER.read_bytes()).hexdigest() == cfg['server_sha256'], 'LLAMA_SERVER_BINARY_CHANGED'
os.chdir(root)
for name in ('llama_slots', 'tmp_selector', 'cuda_cache_selector'):
    (root / name).mkdir(exist_ok=True)


def save(name, value):
    p = root / (name + '.tmp')
    p.write_text(json.dumps(value))
    p.replace(root / (name + '.json'))


def note(kind, **values):
    with (root / 'guard_events.jsonl').open('a') as f:
        f.write(json.dumps(dict({'at': round(time.time(), 1), 'kind': kind}, **values)) + '\n')


def ticks_of(pid):
    return (pathlib.Path('/proc') / str(pid) / 'stat').read_text().rsplit(')', 1)[1].split()[19]


def free_memory():
    return int(
        subprocess.check_output(
            ['nvidia-smi', '--id=' + gpu, '--query-gpu=memory.free', '--format=csv,noheader,nounits'], text=True
        ).strip()
    )


save(
    'guard_owner',
    {'uid': uid, 'pid': os.getpid(), 'start_ticks': ticks_of(os.getpid()), 'cwd': str(root), 'guard': GUARD},
)
ARGV = [
    str(SERVER),
    '-m',
    str(MODEL),
    '-c',
    str(cfg['context']),
    '-np',
    '1',
    '-ngl',
    '999',
    '--device',
    'CUDA0',
    '--threads',
    str(cfg['threads']),
    '--threads-batch',
    str(cfg['threads']),
    '--host',
    '127.0.0.1',
    '--port',
    str(port),
    '--slot-save-path',
    str(root / 'llama_slots'),
    '--cache-ram',
    '0',
    '--ctx-checkpoints',
    '0',
    '--jinja',
    '--no-warmup',
    *cfg['speculative'],
]
ENV = {
    'CUDA_VISIBLE_DEVICES': gpu,
    'HIP_VISIBLE_DEVICES': '-1',
    'LD_LIBRARY_PATH': str(build / 'build/bin'),
    'TMPDIR': str(root / 'tmp_selector'),
    'CUDA_CACHE_PATH': str(root / 'cuda_cache_selector'),
    'OMP_NUM_THREADS': str(cfg['threads']),
}
child = None
owner = None
restarts = 0


def start():
    global child, owner
    with (root / 'llama_server.log').open('ab') as log:
        child = subprocess.Popen(
            ARGV,
            cwd=root,
            env=dict(os.environ, **ENV),
            stdout=log,
            stderr=log,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
    owner = {
        'uid': uid,
        'pid': child.pid,
        'pgrp': child.pid,
        'start_ticks': ticks_of(child.pid),
        'cwd': str(root),
        'gpu': gpu,
        'port': port,
        'kind': 'llama',
        'started': time.time(),
        'argv_tail': ARGV[3:],
    }
    save('llama_owner', owner)
    note('STARTED', pid=child.pid)


def healthy():
    try:
        with urllib.request.urlopen('http://127.0.0.1:%d/health' % port, timeout=3) as r:
            return json.load(r).get('status') == 'ok'
    except Exception:
        return False


def stop_own():
    """우리 자식의 프로세스 그룹 구성원 중 UID·시작 시각·그룹·작업 폴더가 맞는 것에만 TERM, 남으면 KILL."""
    global child
    if child is None:
        return
    members = []
    for p in pathlib.Path('/proc').iterdir():
        if not p.name.isdigit():
            continue
        try:
            stat = (p / 'stat').read_text().rsplit(')', 1)[1].split()
            if int(stat[2]) == owner['pgrp'] and p.stat().st_uid == uid:
                members.append((p, stat[19]))
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            pass
    for sig in (signal.SIGTERM, signal.SIGKILL):
        for p, ticks in members:
            try:
                stat = (p / 'stat').read_text().rsplit(')', 1)[1].split()
                if (
                    p.stat().st_uid == uid
                    and stat[19] == ticks
                    and int(stat[2]) == owner['pgrp']
                    and (p / 'cwd').resolve().is_relative_to(root)
                ):
                    os.kill(int(p.name), sig)
            except (FileNotFoundError, ProcessLookupError, PermissionError):
                pass
        try:
            child.wait(timeout=15)
        except subprocess.TimeoutExpired:
            pass
        if not any((p / 'stat').exists() for p, _ in members):
            break
    note('STOPPED', pid=owner['pid'])
    child = None


def status(value, **more):
    save(
        'guard_status',
        dict(
            {
                'status': value,
                'restarts': restarts,
                'fixed_expiry': None,
                'gpu': gpu,
                'port': port,
                'child': owner['pid'] if child is not None else None,
                'updated': time.time(),
                'guard': GUARD,
            },
            **more
        ),
    )


signal.signal(signal.SIGTERM, lambda *_: (root / 'stop').touch())
signal.signal(signal.SIGINT, lambda *_: (root / 'stop').touch())
reason = 'STOP_FILE'
try:
    while not (root / 'stop').exists():
        if child is not None and child.poll() is not None:  # 죽었다: 남은 그룹 구성원을 정리하고 다시 띄운다
            note('DIED', pid=owner['pid'], code=child.returncode)
            stop_own()
            restarts += 1
            time.sleep(5)
        if child is None:
            need = cfg['need_mib'] + cfg['margin_mib']
            free = free_memory()
            if free < need:
                status('WAITING_FOR_MEMORY', free_mib=free, need_mib=need)
                time.sleep(10)
                continue
            start()
            for _ in range(200):  # 다 올라갈 때까지(여유 메모리 확인이 맞도록)
                time.sleep(3)
                if child.poll() is not None or (root / 'stop').exists() or healthy():
                    break
            continue
        status('RUNNING', free_mib=free_memory())
        time.sleep(3)
finally:
    stop_own()
    apps = subprocess.check_output(
        ['nvidia-smi', '--query-compute-apps=pid', '--format=csv,noheader'], text=True
    ).split()
    status(
        'STOPPED', reason=reason, child_on_gpu=bool(owner and str(owner['pid']) in apps), other_processes_stopped=False
    )
