"""운영 상태 보기(읽기 전용). 아무것도 띄우거나 끄지 않는다.

사용: operating_status.py 로컬(감시자 상태·공개 주소·우리 프로세스·포트)과 서버(우리 운영 프로세스·감시자 상태·운영 GPU 점유)를 JSON 한 줄로"""

from pathlib import Path
import json, sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import operating_state as st

sys.stdout.reconfigure(encoding='utf-8')
client = st.connect()
try:
    remote = st.remote_status(client)
finally:
    client.close()
service = {
    k: st.cfg.get(k)
    for k in (
        'status',
        'version',
        'model_ready',
        'last_model_error',
        'last_model_error_code',
        'slot_preparation',
        'updated_at',
    )
}
print(json.dumps({'local': st.local_status(), 'service': service, 'remote': remote}, ensure_ascii=False))
