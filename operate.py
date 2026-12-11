"""h15b 운영 한 곳 진입점 — 사람이 PowerShell에서 직접 실행한다(에이전트 없이).

  python operate.py status                     지금 상태(읽기 전용): 로컬 감시자·웹·Neo4j·공개 주소, 서버의 우리 모델·GPU
  python operate.py check <GPU>                그 GPU로 운영할 수 있는지(읽기 전용): 여유 메모리, 우리/남의 점유, 포트, 서버 폴더
  python operate.py start <GPU> [--public]     릴리스 검사 → 준비(설정·상태 폴더) → 감시자 기동 → 모델 준비까지 기다림
                                               --public: 임시 공개 주소(trycloudflare)도 띄움(공개는 필요할 때만)
  python operate.py verify [--local]           떠 있는 운영에 실제 질문 1개·답 복구·방문자 격리·대화 다시 열기 확인
  python operate.py stop [--local-only|--remote-only]   우리가 띄운 것만 멈춤(기본: 로컬 + 서버 모델)

<GPU>는 config/settings.json의 gpus에 적은 GPU 번호. 모든 설정은 config/settings.json(예시: config/settings.example.json).
"""
from pathlib import Path
import subprocess, sys

HERE = Path(__file__).resolve().parent / 'src/curriculum_ops'
sys.path.insert(0, str(HERE))
from common import SETTINGS, read_release, verify_release  # noqa: E402

PY = SETTINGS['local_tools']['python']


def run(script, *args):
    return subprocess.call([PY, '-B', '-X', 'utf8', str(HERE / script), *args], cwd=HERE)


def main(argv):
    if not argv or argv[0] not in ('status', 'check', 'start', 'verify', 'stop'):
        raise SystemExit(__doc__)
    command, rest = argv[0], argv[1:]
    if command == 'status':
        return run('operating_status.py')
    if command == 'verify':
        return run('verify_operating.py', *rest)
    if command == 'stop':
        return run('stop_operating.py', '--execute', *rest)
    if not rest or rest[0] not in SETTINGS['gpus']:
        raise SystemExit('GPU 번호(%s)를 주세요.\n' % ', '.join(SETTINGS['gpus']) + __doc__)
    if command == 'check':
        return run('prepare_operating.py', 'check', rest[0])
    root, profile = verify_release(read_release())          # 릴리스 파일이 바뀌었으면 여기서 멈춤
    print('릴리스 확인: %s (그래프 %s…)' % (root, profile['graph_snapshot_id'][:12]), flush=True)
    code = run('prepare_operating.py', 'prepare', rest[0], *(['--public'] if '--public' in rest else []))
    if code:
        return code
    return run('launch_operating.py')


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
