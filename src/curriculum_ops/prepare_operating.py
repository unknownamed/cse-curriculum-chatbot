"""운영 준비: 서버의 우리 보존 폴더·운영 GPU 확인과 운영 설정 파일 쓰기. 모델을 띄우지 않고, 어떤 프로세스에도 신호를 보내지 않는다.

사용: prepare_operating.py check <GPU 번호> 읽기 전용: 그 GPU의 여유·점유(우리/남), 우리 운영 프로세스, 표시 파일, 포트, 디스크
      prepare_operating.py prepare <GPU 번호> [--public] 운영 조건을 채우면 ① 우리 폴더의 지난 정지 표시(stop)만 지우고
                                                        ② 새 상태 폴더(settings.state_dir/public-queue-<시각>)와 설정 operating_prepared.private.json을 쓴다.
                                                        --public: 감시자가 공개 터널도 띄운다(공개 주소가 필요할 때만).
운영 조건(모두 config/settings.json):
  우리 운영 감시자·모델이 안 떠 있음, 그 GPU에 우리 다른 프로세스(개발 llama-server 포함 — 먼저 개발 임대를 정리) 없음,
  GPU 여유 ≥ 실측 점유 gpu_need_mib + 다른 사용자 몫 gpu_margin_mib(약 1GB), 모델 포트 비어 있음,
  보존 폴더의 Qwen GGUF·llama-server 빌드가 우리 소유로 있고 빌드 해시가 같음. 다른 사용자의 프로세스는 있어도 된다(건드리지 않는다).
릴리스는 이 묶음의 release/(release.json·pins.json으로 고정, 하나라도 바뀌면 멈춤)."""

from pathlib import Path
import json, shlex, socket, sys, time, uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (
    CODE as CODE_DIR,
    CURRENT_STATE,
    PREPARED,
    SETTINGS,
    digest,
    gpu_uuid,
    inventory,
    read_json,
    read_release,
    setting_path,
    verify_release,
    write_json,
)  # noqa: E402
import neo4j_operating  # noqa: E402

M, R, S, T = SETTINGS['model'], SETTINGS['remote'], SETTINGS['service'], SETTINGS['local_tools']
CODE = r'''
import os,pathlib,json,socket,subprocess,hashlib
root=pathlib.Path(__ROOT__);build=pathlib.Path(__BUILD__);uid=os.getuid();gpu=__GPU__
assert uid==__UID__ and root.parent==pathlib.Path('/var/tmp') and root.resolve()==root and root.stat().st_uid==uid
blob=root/'models/blobs'/__BLOB__;server=build/'build/bin/llama-server'
files={'qwen_blob':blob.is_file() and blob.stat().st_uid==uid,'llama_server':server.is_file() and build.stat().st_uid==uid}
files['llama_server_sha256_same']=files['llama_server'] and hashlib.sha256(server.read_bytes()).hexdigest()==__SERVER_SHA__
def alive(name):
    p=root/name
    if not p.exists():return None
    o=json.loads(p.read_text());q=pathlib.Path('/proc')/str(o['pid'])
    if not q.exists():return False
    stat=(q/'stat').read_text().rsplit(')',1)[1].split()
    return q.stat().st_uid==uid and stat[19]==o['start_ticks']
own=[]
for p in pathlib.Path('/proc').iterdir():
    if not p.name.isdigit():continue
    try:
        if p.stat().st_uid==uid and (p/'cwd').resolve().is_relative_to(root):own.append(int(p.name))
    except (FileNotFoundError,PermissionError,ProcessLookupError,OSError):pass
state={'files':files,'guard_alive':alive('guard_owner.json'),'llama_alive':alive('llama_owner.json'),'own_operating_processes':len(own),'stop':(root/'stop').exists(),
       'guard_status':json.loads((root/'guard_status.json').read_text()) if (root/'guard_status.json').exists() else None}
g=[s.strip() for s in subprocess.check_output(['nvidia-smi','--id='+gpu,'--query-gpu=index,memory.free,memory.used','--format=csv,noheader,nounits'],text=True).strip().split(',')]
apps={'ours':0,'other':0};ours_detail=[]
for l in subprocess.check_output(['nvidia-smi','--query-compute-apps=gpu_uuid,pid,used_memory','--format=csv,noheader,nounits'],text=True).splitlines():
    if not l.startswith(gpu):continue
    pid=l.split(',')[1].strip()
    try:
        if os.stat('/proc/'+pid).st_uid!=uid:apps['other']+=1
        else:apps['ours']+=1;ours_detail.append({'pid':int(pid),'cwd':os.readlink('/proc/'+pid+'/cwd'),'mib':int(l.split(',')[2])})
    except OSError:apps['other']+=1
mem=int(next(l.split()[1] for l in pathlib.Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:')))*1024
s=os.statvfs(str(root))
state.update(gpu_index=int(g[0]),gpu_free_mib=int(g[1]),gpu_used_mib=int(g[2]),gpu_apps=apps,ours_on_gpu=ours_detail,mem_available_gib=round(mem/2**30,1),disk_free_gib=round(s.f_bavail*s.f_frsize/2**30,1))
with socket.socket() as so:
    so.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)   # llama-server와 같은 기준: 방금 끈 연결의 TIME_WAIT는 사용 중이 아님, 듣는 프로세스가 있으면 사용 중
    try:so.bind(('127.0.0.1',__PORT__));state['port_free']=True
    except OSError:state['port_free']=False
reasons=[k for k,v in (('files',all(files.values())),('guard_not_running',not state['guard_alive']),('model_not_running',not state['llama_alive']),('no_own_operating_process',not own),
                      ('no_own_process_on_gpu',apps['ours']==0),('gpu_free',state['gpu_free_mib']>=__NEED__),('port_free',state['port_free']),('host_memory',mem>2*17741872132)) if not v]
state['need_mib']=__NEED__;state['ready_to_start']=not reasons;state['not_met']=reasons
if __EXECUTE__:
    assert not reasons,'OPERATING_START_CONDITIONS_NOT_MET'
    removed=[]
    for name in ('stop',):
        p=root/name
        if p.exists():
            assert p.is_file() and not p.is_symlink() and p.stat().st_uid==uid;p.unlink();removed.append(name)
    state['removed_own_markers']=removed
print(json.dumps(state))
'''


def remote(gpu, execute):
    inv = inventory()
    values = {
        '__ROOT__': repr(R['root']),
        '__BUILD__': repr(R['llama_build']),
        '__GPU__': repr(gpu),
        '__UID__': str(R['uid']),
        '__BLOB__': repr(M['blob']),
        '__SERVER_SHA__': repr(M['server_sha256']),
        '__PORT__': str(R['port']),
        '__NEED__': str(M['gpu_need_mib'] + M['gpu_margin_mib']),
        '__EXECUTE__': repr(execute),
    }
    code = CODE
    for key, value in values.items():
        code = code.replace(key, value)
    client = inv.connection()[0]
    try:
        result = inv.execute(client, 'python3 -c ' + shlex.quote(code), timeout=60)
        if result['exit']:
            tail = result['stderr'].strip().splitlines()[-1:] or ['']
            return {'status': 'REMOTE_CHECK_FAILED', 'stderr_tail': tail[0][:200]}
        return json.loads(result['stdout'])
    finally:
        client.close()


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    if len(sys.argv) < 3 or sys.argv[1] not in ('check', 'prepare') or sys.argv[2] not in SETTINGS['gpus']:
        raise SystemExit(__doc__)
    command, index, public = sys.argv[1], sys.argv[2], '--public' in sys.argv
    gpu = gpu_uuid(index)
    if command == 'check':
        state = remote(gpu, False)
        print(json.dumps(state, ensure_ascii=False))
        return 0 if state.get('ready_to_start') else 2
    release = read_release()
    root, profile = verify_release(release)
    pdf = setting_path(T['official_pdf'])
    assert pdf.is_file()
    if public:
        assert digest(T['cloudflared']) == T['cloudflared_sha256']
    guard = CODE_DIR / 'remote_operating_guard.py'
    inv_path = setting_path(T['inventory'])
    neo = neo4j_operating.setup()
    with socket.socket() as s:
        s.bind(('127.0.0.1', S['local_port']))  # 로컬 웹 포트가 지금 비어 있어야 함
    state_remote = remote(gpu, True)
    if state_remote.get('status') == 'REMOTE_CHECK_FAILED':
        print(json.dumps(state_remote))
        return 1
    PREPARED.parent.mkdir(parents=True, exist_ok=True)
    if PREPARED.exists():  # 지난 준비 기록은 지우지 않고 이름을 바꿔 둔다(조건 확인이 통과한 뒤에만)
        PREPARED.replace(PREPARED.with_name(PREPARED.stem + '.' + time.strftime('%Y%m%d-%H%M%S') + '.old.json'))
    state = setting_path(SETTINGS['state_dir']) / (
        'public-queue-' + time.strftime('%Y%m%d-%H%M%S')
    )  # 이름은 기록 수집기(export_tester_records.py)가 찾는 꼴
    state.mkdir(parents=True, exist_ok=False)
    deployment = uuid.uuid4().hex
    config = {
        'status': 'PREPARED',
        'deployment_id': deployment,
        'version': SETTINGS['version'],
        'model': profile['model'],
        'graph_snapshot_id': profile['graph_snapshot_id'],
        'release_root': str(root),
        'profile': release['profile'],
        'pins': release['pins'],
        'pins_sha256': release['pins_sha256'],
        'graph_path': release['graph_path'],
        'graph_sha256': release['graph_sha256'],
        'state_root': str(state),
        'local_port': S['local_port'],
        'python': T['python'],
        'inventory': {'path': str(inv_path), 'sha256': digest(inv_path)},
        'endpoint': {'kind': 'ssh'},
        'gpu_uuid': gpu,
        'gpu_index': state_remote['gpu_index'],
        'remote': R['root'],
        'llama_build': R['llama_build'],
        'llama': {'port': R['port'], 'model_blob': M['blob'], 'build': M['build']},
        'guard_settings': {
            'blob': M['blob'],
            'server_sha256': M['server_sha256'],
            'context': M['context_tokens'],
            'threads': M['threads'],
            'speculative': M['speculative'],
            'need_mib': M['gpu_need_mib'],
            'margin_mib': M['gpu_margin_mib'],
        },
        'remote_guard': {'path': str(guard), 'sha256': digest(guard)},
        'neo4j': {k: neo[k] for k in ('home', 'uri', 'bolt_port', 'http_port', 'argv', 'env')},
        'public': public,
        'cloudflared': T['cloudflared'],
        'cloudflared_sha256': T['cloudflared_sha256'],
        'official_pdf': str(pdf),
        'official_pdf_sha256': digest(pdf),
        'expiration_seconds': None,
        'remote_prepared': True,
        'query_queue': S['queue'],
        'records': S['records'],
        'preparation_method': 'REUSE_OWN_RETAINED_PUBLIC_ROOT_NO_UPLOAD_NO_DOWNLOAD_NO_FIXED_EXPIRY',
        'remote_check_at_preparation': state_remote,
    }
    write_json(
        state / 'deployment_identity.private.json',
        {
            'deployment_id': deployment,
            'model': profile['model'],
            'version': SETTINGS['version'],
            'pins_sha256': release['pins_sha256'],
        },
    )
    write_json(PREPARED, config)
    CURRENT_STATE.write_text(str(state), encoding='utf-8')
    print(
        json.dumps(
            {
                'config': str(PREPARED),
                'state_root': str(state),
                'deployment_id': deployment,
                'version': SETTINGS['version'],
                'gpu_index': state_remote['gpu_index'],
                'public': public,
                'files_pinned': len(read_json(release['pins'])),
                'query_queue': S['queue'],
                'gpu_free_mib': state_remote['gpu_free_mib'],
                'removed_own_markers': state_remote.get('removed_own_markers'),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
