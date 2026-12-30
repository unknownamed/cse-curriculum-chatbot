"""release/의 파일을 고친 뒤 해시를 다시 적는다: python tools/update_pins.py"""

import hashlib
import json
from pathlib import Path

RELEASE = Path(__file__).resolve().parents[1] / 'release'
SKIP = ('pins.json', 'release.json')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')


def main():
    files = [
        p for p in sorted(RELEASE.rglob('*')) if p.is_file() and p.name not in SKIP and '__pycache__' not in p.parts
    ]
    write(RELEASE / 'pins.json', {p.relative_to(RELEASE).as_posix(): digest(p) for p in files})
    release = json.loads((RELEASE / 'release.json').read_bytes())
    release['pins_sha256'] = digest(RELEASE / 'pins.json')
    if digest(RELEASE / release['graph_path']) != release['graph_sha256']:
        print('지식그래프가 바뀌었습니다. release.json과 config/settings.json의 graph_sha256도 직접 고치세요.')
    write(RELEASE / 'release.json', release)
    print('고정한 파일', len(files))


if __name__ == '__main__':
    main()
