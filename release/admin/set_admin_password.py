"""관리자 계정의 비밀번호를 사용자가 직접 정하는 명령(에이전트가 대신 실행하거나 비밀번호를 정하지 않는다).

  python set_admin_password.py [관리자 이름] [사용자 파일]      (이름을 안 적으면 admin, 이미 한 명 있으면 그 이름)

사용자 파일 기본값: 저장소 최상위의 runtime/extensions/admin_users.private.json(시험판·운영 묶음의 runtime 폴더 — 저장소·공개 묶음에 넣지 않음).
비밀번호는 화면에 보이지 않게 두 번 입력받고, scrypt 해시(소금 포함)만 파일에 쓴다. 같은 이름이면 비밀번호를 바꾼다.
"""
import getpass, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extlayer.auth import PASSWORD_MIN, set_password  # noqa: E402


def main(argv):
    root = Path(__file__).resolve().parents[2]; settings = root / 'config/settings.json'
    admin = (json.loads(settings.read_text(encoding='utf-8')).get('admin') or {}) if settings.exists() else {}
    if argv and argv[0] in ('-h', '--help'):
        raise SystemExit(__doc__)
    users = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parents[2] / 'runtime/extensions/admin_users.private.json'
    if len(argv) < 2 and admin.get('users_file'): users = root / admin['users_file']      # 설정에 적힌 위치(절대 경로면 그대로)
    have = list(json.loads(users.read_text(encoding='utf-8'))) if users.exists() else []
    name = argv[0] if argv else have[0] if len(have) == 1 else 'admin'
    minimum = int(admin.get('password_min') or PASSWORD_MIN)
    first = getpass.getpass('새 비밀번호(%d자 이상): ' % minimum)
    if first != getpass.getpass('한 번 더: '):
        raise SystemExit('두 입력이 다릅니다. 바꾸지 않았습니다.')
    set_password(users, name, first, minimum)
    print('저장했습니다: %s (이름 %s, 해시만 저장)' % (users, name))


if __name__ == '__main__':
    main(sys.argv[1:])
