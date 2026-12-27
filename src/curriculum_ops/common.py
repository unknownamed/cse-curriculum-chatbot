"""h15b 운영 묶음 공통 도구: 경로·설정(config/settings.json)·해시·원자적 JSON 쓰기·연구실 서버 접속 도구 불러오기·릴리스 검사."""
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import time

CODE = Path(__file__).resolve().parent            # src/curriculum_ops — 운영 코드
ROOT = CODE.parents[1]                             # 저장소 최상위(어디로 옮겨도 됨 — 바깥 경로는 config/settings.json에)
SETTINGS_FILE = Path(os.environ.get('CURRICULUM_OPS_SETTINGS') or ROOT / 'config/settings.json')    # 시험 때만 환경 변수로 바꿈
SETTINGS = json.loads(SETTINGS_FILE.read_bytes())
RELEASE_DIR = ROOT / 'release'                     # 답 만들기 릴리스(release.json·pins.json으로 고정)
RUNTIME = ROOT / 'runtime'                         # 실행 중 생기는 파일(저장소에 넣지 않음)
PREPARED = RUNTIME / 'operating_prepared.private.json'     # prepare_operating.py가 쓰고 서비스가 상태를 고쳐 씀
CURRENT_STATE = RUNTIME / 'current_state_root.private.txt'


def setting_path(value):
    """설정의 경로: 절대 경로는 그대로, 상대 경로는 저장소 최상위 기준."""
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def read_json(path):
    return json.loads(Path(path).read_bytes())


def write_json(path, value, *, indent=2):
    """다른 프로세스가 읽는 중이어도 깨진 파일이 보이지 않게 임시 파일에 쓴 뒤 바꿔 넣는다(윈도우에서 잠깐 잠겨 있으면 다시 시도)."""
    path = Path(path)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=indent), encoding='utf-8')
    for _ in range(40):
        try:
            tmp.replace(path)
            return
        except PermissionError:
            time.sleep(0.05)
    raise PermissionError('ATOMIC_WRITE_FAILED:' + path.name)


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def inventory():
    """연구실 서버 접속 도구(settings.local_tools.inventory — 해시 고정 파일, 읽기만). 접속 정보는 그 도구가 읽고 여기서는 보관하지 않는다."""
    return load_module('operating_inventory', setting_path(SETTINGS['local_tools']['inventory']))


def gpu_uuid(index):
    return SETTINGS['gpus'][str(index)]


def read_release(folder=RELEASE_DIR):
    """release.json(경로는 그 폴더 기준 상대)을 읽어 절대 경로로 돌려준다."""
    folder = Path(folder).resolve()
    release = read_json(folder / 'release.json')
    return dict(release, **{k: str(folder / release[k]) for k in ('root', 'pins', 'graph_path', 'profile')})


def verify_release(release):
    """릴리스 폴더 검사: pins 파일 해시, 고정한 파일 전부의 해시, 고정하지 않은 코드·화면 파일이 없는지, 그래프·프로필.
    통과하면 (폴더, 프로필)을 돌려준다. 하나라도 다르면 멈춘다(바뀐 릴리스로 운영하지 않음)."""
    root = Path(release['root']).resolve()
    assert digest(release['pins']) == release['pins_sha256'], 'PINS_FILE_CHANGED'
    pins = read_json(release['pins'])
    for name, expected in pins.items():
        assert digest(root / name) == expected, 'RELEASE_FILE_CHANGED:' + name
    for folder in ('answer', 'serving', 'web', 'graph', 'admin'):
        for path in (root / folder).rglob('*'):
            if path.is_file() and '__pycache__' not in path.parts:
                assert path.relative_to(root).as_posix() in pins, 'UNPINNED_FILE:' + path.relative_to(root).as_posix()
    assert digest(release['graph_path']) == release['graph_sha256'] == SETTINGS['release']['graph_sha256'], 'GRAPH_CHANGED'
    profile = read_json(release['profile'])
    options = dict(map(tuple, profile['selection_options']))
    assert profile['model'] == SETTINGS['model']['name'] and profile['think'] is False and options['num_ctx'] == SETTINGS['model']['context_tokens']
    return root, profile
