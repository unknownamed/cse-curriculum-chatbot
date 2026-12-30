"""웹 서비스가 함께 쓰는 설정과 상태. 실행 설정 파일(첫 인자)을 읽고, 바뀐 상태를 같은 파일에 적는다."""

import sys
import threading
import time
from pathlib import Path

from common import SETTINGS, read_json, write_json

CONFIG = Path(sys.argv[1]).resolve()
info = read_json(CONFIG)
STATE = Path(info['state_root'])
STOP = STATE / 'STOP'
SERVICE = SETTINGS['service']
MODEL = SETTINGS['model']
ENDPOINT = info['endpoint']
# 점검용(로컬 포트에 붙을 때만): 시간 상한을 짧게 해 시간 초과 경로를 실제로 확인한다. 운영(ssh)에서는 settings 값 그대로
TURN_SECONDS = (
    ENDPOINT.get('test_turn_seconds') or SERVICE['turn_seconds']
    if ENDPOINT['kind'] == 'local'
    else SERVICE['turn_seconds']
)
GRACE_SECONDS = float(SERVICE.get('writing_grace_seconds', 10))  # 상한이 됐을 때 이미 답을 쓰고 있으면 더 기다리는 초
state_lock = threading.RLock()

if SERVICE['records']:
    from operating_records import Records  # noqa: E402

    records = Records(STATE, info)
else:
    records = None


def save(**values):
    with state_lock:
        info.update(values, updated_at=time.time())
        write_json(CONFIG, info)


def event(kind, **values):
    """운영 사건 한 줄(기록이 켜졌을 때만)."""
    if records:
        records.event(kind, **values)
