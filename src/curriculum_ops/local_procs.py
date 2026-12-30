"""이 PC의 프로세스를 pid로 읽고(명령줄 확인), 우리 것만 끝내는 작은 도구. 운영 묶음의 다른 스크립트가 쓴다."""

import json, os, subprocess

NOWIN = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def describe(pids):
    """{pid: 명령줄} — 살아 있는 것만."""
    pids = [int(p) for p in pids if p]
    if not pids:
        return {}
    script = (
        "Get-CimInstance Win32_Process -Filter \"%s\" | ForEach-Object { [pscustomobject]@{pid=$_.ProcessId; cmd=$_.CommandLine} } | ConvertTo-Json -Compress"
        % ' or '.join('ProcessId=%d' % p for p in pids)
    )
    done = subprocess.run(
        [
            'powershell',
            '-NoProfile',
            '-NonInteractive',
            '-Command',
            '[Console]::OutputEncoding=[Text.Encoding]::UTF8; ' + script,
        ],
        capture_output=True,
        creationflags=NOWIN,
    )
    text = done.stdout.decode('utf-8', 'replace').strip()
    if not text:
        return {}
    rows = json.loads(text)
    rows = rows if isinstance(rows, list) else [rows]
    return {r['pid']: r.get('cmd') or '' for r in rows}


def launch_detached(command_line, cwd):
    """WMI(Win32_Process.Create)로 띄운다 — 이 터미널의 자식이 아니라서 창이 닫혀도 계속 돈다. 반환 pid."""
    env = dict(os.environ, OPERATING_COMMAND_LINE=command_line, OPERATING_CWD=str(cwd))
    script = (
        "$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine=$env:OPERATING_COMMAND_LINE; CurrentDirectory=$env:OPERATING_CWD}; "
        "Write-Output ('{0} {1}' -f $r.ReturnValue, $r.ProcessId)"
    )
    done = subprocess.run(
        ['powershell', '-NoProfile', '-NonInteractive', '-Command', script],
        capture_output=True,
        text=True,
        env=env,
        creationflags=NOWIN,
    )
    code, pid = (done.stdout.strip().split() + ['', ''])[:2]
    if code != '0':
        raise RuntimeError('DETACHED_LAUNCH_FAILED:' + code)
    return int(pid)


def kill_tree(pid):
    subprocess.run(['taskkill', '/PID', str(int(pid)), '/T', '/F'], capture_output=True, creationflags=NOWIN)
