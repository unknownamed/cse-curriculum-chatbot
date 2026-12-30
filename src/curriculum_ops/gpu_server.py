"""GPU 서버와의 SSH 연결. 모델을 지키는 감시자를 올려 띄우고, 모델 포트를 여는 것이 우리 프로세스인지 확인한다."""

import json
import shlex
import threading
import time
from pathlib import Path

import service_state
from common import SETTINGS, digest, inventory


# 연구실 서버(운영: SSH)
class Remote:
    """서버 SSH 연결 하나를 같이 쓰고, 끊겼으면 다시 잇는다. 접속 정보는 inventory가 읽고 여기서는 보관·기록하지 않는다."""

    CHECK = "root=pathlib.Path(%r);assert root.parent==pathlib.Path('/var/tmp') and root.resolve()==root and root.stat().st_uid==os.getuid()\n"

    def __init__(self):
        assert (
            digest(service_state.info['inventory']['path']) == service_state.info['inventory']['sha256']
        ), 'PINNED_FILE_CHANGED'
        assert (
            digest(service_state.info['remote_guard']['path']) == service_state.info['remote_guard']['sha256']
        ), 'PINNED_FILE_CHANGED'
        self.inv = inventory()
        self.guard = Path(service_state.info['remote_guard']['path']).read_bytes()
        self.lock, self.client = threading.RLock(), None
        self.check = self.CHECK % service_state.info['remote']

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
                with sftp.file(service_state.info['remote'] + '/' + SETTINGS['remote']['guard_name'], 'wb') as f:
                    f.write(self.guard)
            finally:
                sftp.close()
            argv = [
                'python3',
                service_state.info['remote'] + '/' + SETTINGS['remote']['guard_name'],
                service_state.info['remote'],
                service_state.info['gpu_uuid'],
                str(service_state.info['llama']['port']),
                service_state.info['llama_build'],
                json.dumps(service_state.info['guard_settings'], separators=(',', ':')),
            ]
            # 감시자가 스스로 운영 폴더로 옮겨 간다(os.chdir). 'cd … &&'를 붙이면 남는 셸이 SSH 채널을 잡아 명령이 끝나지 않는다
            line = (
                'nohup '
                + ' '.join(map(shlex.quote, argv))
                + ' >'
                + shlex.quote(service_state.info['remote'] + '/operating_guard.log')
                + ' 2>&1 < /dev/null &'
            )
            assert self.inv.execute(self.client, line, timeout=10)['exit'] == 0
            service_state.save(remote_guard_started_at=time.time())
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
'''.replace('PORT', str(service_state.info['llama']['port'])))

    def close(self):
        if self.client:
            self.client.close()
