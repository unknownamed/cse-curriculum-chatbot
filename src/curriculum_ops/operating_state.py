"""운영 상태 읽기(로컬 프로세스·포트, 서버의 우리 운영 프로세스·GPU). 읽기 전용 — operating_status.py와 stop_operating.py가 같이 쓴다."""

from pathlib import Path
import json, shlex, socket, sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import PREPARED, digest, inventory, read_json  # noqa: E402
import local_procs  # noqa: E402

sys.stdout.reconfigure(encoding='utf-8')
cfg = read_json(PREPARED)
state = Path(cfg['state_root'])
OURS = {
    'supervisor_pid': 'operating_supervisor.py',
    'service_pid': 'operating_service.py',
    'tunnel_pid': 'http://127.0.0.1:%d' % cfg['local_port'],
    'collector_pid': 'collect_records_loop.py',
    'neo4j_pid': 'lab-neo4j-operating',
}


def port_open(port):
    with socket.socket() as s:
        s.settimeout(1)
        try:
            s.connect(('127.0.0.1', port))
            return True
        except OSError:
            return False


def local_status():
    try:
        sup = read_json(state / 'supervisor.private.json')
    except (OSError, ValueError):
        sup = {}
    alive = local_procs.describe([sup.get(k) for k in OURS])
    ours = {k: sup.get(k) for k, mark in OURS.items() if sup.get(k) in alive and mark in alive[sup[k]]}
    return {
        'supervisor_status': sup.get('status'),
        'public_url': sup.get('public_url'),
        'own_alive': ours,
        'stop_file': (state / 'STOP').exists(),
        'ports_open': {str(p): port_open(p) for p in (cfg['local_port'], cfg['neo4j']['bolt_port'])},
    }


STATUS = r'''
import os,pathlib,json,subprocess
root=pathlib.Path(%r);uid=os.getuid()
assert root.parent==pathlib.Path('/var/tmp') and root.stat().st_uid==uid
own=[]
for p in pathlib.Path('/proc').iterdir():
  if not p.name.isdigit():continue
  try:
    if p.stat().st_uid==uid and (p/'cwd').resolve().is_relative_to(root):own.append({'pid':int(p.name),'start_ticks':(p/'stat').read_text().rsplit(')',1)[1].split()[19],'cmd':(p/'cmdline').read_bytes().replace(b'\0',b' ').decode(errors='replace')[:90]})
  except (FileNotFoundError,PermissionError,ProcessLookupError,OSError):pass
rd=lambda n:json.loads((root/n).read_text()) if (root/n).exists() else None
gpu=subprocess.check_output(['nvidia-smi','--id='+%r,'--query-gpu=memory.used,memory.free','--format=csv,noheader,nounits'],text=True).strip()
apps=subprocess.check_output(['nvidia-smi','--id='+%r,'--query-compute-apps=pid,used_memory','--format=csv,noheader,nounits'],text=True).strip()
own_pids={x['pid'] for x in own}
print(json.dumps({'own_processes':own,'stop_file':(root/'stop').exists(),'guard_status':rd('guard_status.json'),
  'guard_owner':rd('guard_owner.json'),'llama_owner':rd('llama_owner.json'),'gpu_used_free_mib':gpu,
  'gpu_apps_own':[a for a in apps.splitlines() if a and int(a.split(',')[0]) in own_pids],'gpu_apps_other_count':sum(1 for a in apps.splitlines() if a and int(a.split(',')[0]) not in own_pids)}))
''' % (cfg['remote'], cfg['gpu_uuid'], cfg['gpu_uuid'])
assert digest(cfg['inventory']['path']) == cfg['inventory']['sha256'], 'PINNED_FILE_CHANGED'
inv = inventory()


def connect():
    return inv.connection()[0]


def remote_status(client):
    return json.loads(inv.execute(client, 'python3 -c ' + shlex.quote(STATUS), timeout=60)['stdout'])
