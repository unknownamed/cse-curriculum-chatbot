"""웹 멈춤 지킴이 — 서비스 프로세스는 살아 있는데 웹(로컬 포트)이 응답하지 않을 때 그 서비스만 다시 띄우게 한다.

생긴 까닭: 운영 서비스가 메모리 부족(MemoryError) 뒤 웹 포트를 닫은 채 살아 있으면,
감시자(operating_supervisor)는 '프로세스가 죽었을 때'만 다시 띄우므로 접속이 계속 안 된다.

하는 일: 10초마다 감시자 상태(supervisor.private.json)의 서비스 pid와 웹 응답(/api/service-readiness)을 본다.
웹이 60초 넘게 연결·응답이 안 되고, 그 pid가 살아 있고, 서비스가 뜬 지 120초가 지났으면 그 pid(와 자식)만 끝낸다(taskkill /PID … /T).
그러면 감시자가 같은 설정으로 서비스를 다시 띄운다(터널·모델·Neo4j·공개 주소는 그대로). 모델 복구 중에도 웹은 열려 있으므로 그때는 건드리지 않는다.
다른 프로세스는 건드리지 않는다. 상태 폴더에 STOP이 생기면(운영을 멈추면) 끝난다.

사용: web_watchdog.py <operating_prepared.private.json 경로> — 한 상태 폴더에 하나만 돈다(web_watchdog.private.json의 pid로 확인)."""

import json
import locale
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

CHECK_EVERY, UNREACHABLE_SECONDS, STARTUP_GRACE = 10, 60, 120
CONSOLE = dict(
    encoding=locale.getencoding(), errors='replace'
)  # 한글 Windows 명령 출력(cp949) — -X utf8에서도 콘솔 코드페이지로 읽음


def alive(pid):
    out = subprocess.run(
        ['tasklist', '/FI', 'PID eq %d' % pid, '/FO', 'CSV', '/NH'],
        capture_output=True,
        **CONSOLE,
        creationflags=subprocess.CREATE_NO_WINDOW
    ).stdout
    return ('"%d"' % pid) in out


def reachable(base):
    try:
        with urllib.request.urlopen(base + '/api/service-readiness', timeout=8) as r:
            return r.status == 200
    except Exception:
        return False


def main():
    cfg = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
    state = Path(cfg['state_root'])
    base = 'http://127.0.0.1:%d' % cfg['local_port']
    me = state / 'web_watchdog.private.json'
    if me.exists():
        other = json.loads(me.read_text(encoding='utf-8')).get('pid')
        if other and other != os.getpid() and alive(other):
            print('ALREADY_RUNNING', other)
            return
    log = (state / 'web_watchdog.log').open('a', encoding='utf-8', buffering=1)
    me.write_text(
        json.dumps({'pid': os.getpid(), 'started_at': time.time(), 'config': sys.argv[1]}, ensure_ascii=False),
        encoding='utf-8',
    )
    log.write('%s START pid=%d base=%s\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), os.getpid(), base))
    down_since, restarts = None, 0
    while not (state / 'STOP').exists():
        time.sleep(CHECK_EVERY)
        try:
            down_since, restarts = step(state, base, log, down_since, restarts)
        except Exception as error:  # 지킴이 자신은 꺼지지 않는다
            log.write('%s ERROR %r\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), error))
    log.write('%s STOP_FILE -> exit\n' % time.strftime('%Y-%m-%d %H:%M:%S'))


def step(state, base, log, down_since, restarts):
    """한 번 보기. 반환 (웹이 안 된 첫 시각 또는 None, 다시 띄운 횟수)."""
    try:
        sup = json.loads((state / 'supervisor.private.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return down_since, restarts
    pid, started = sup.get('service_pid'), sup.get('service_started_at') or 0
    if reachable(base):
        return None, restarts
    down_since = down_since or time.time()
    if (
        not pid
        or not alive(pid)
        or time.time() - started < STARTUP_GRACE
        or time.time() - down_since < UNREACHABLE_SECONDS
    ):
        return down_since, restarts  # 프로세스가 죽었으면 감시자가 다시 띄운다 · 막 뜬 중이면 기다린다
    restarts += 1
    done = subprocess.run(
        ['taskkill', '/PID', str(pid), '/T', '/F'],
        capture_output=True,
        **CONSOLE,
        creationflags=subprocess.CREATE_NO_WINDOW
    )
    log.write(
        '%s WEB_UNREACHABLE %.0fs -> ended service pid=%d (restart %d): %s\n'
        % (
            time.strftime('%Y-%m-%d %H:%M:%S'),
            time.time() - down_since,
            pid,
            restarts,
            (done.stdout + done.stderr).strip().replace('\n', ' | '),
        )
    )
    time.sleep(STARTUP_GRACE)
    return None, restarts


if __name__ == '__main__':
    main()
