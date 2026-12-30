"""관리자 로그인. 비밀번호는 코드·저장소·설정에 두지 않는다: 사용자가 set_admin_password.py로 직접 정하고, 상태 폴더의
admin_users.private.json에 scrypt 해시(소금·비용 값 포함)만 남는다. 세션은 메모리에만(서비스를 다시 띄우면 다시 로그인).
- 로그인 실패: 같은 접속 주소·같은 이름에서 10분에 5번 넘게 틀리면 10분 동안 거절.
  주소를 바꿔 가며 맞혀 보는 것도 막게 같은 이름은 모든 주소를 합쳐 1시간에 20번까지만 받는다.
- 세션 쿠키 curriculum_admin: HttpOnly, SameSite=Strict, Path=/admin, 8시간. 쓰기 요청은 X-CSRF-Token 머리 값이 세션 값과 같아야 함."""

import hashlib, hmac, json, os, secrets, threading, time
from pathlib import Path

SCRYPT = {'n': 2**14, 'r': 8, 'p': 1, 'dklen': 32}
SESSION_SECONDS = 8 * 3600
FAIL_WINDOW, FAIL_LIMIT = 600, 5
NAME_WINDOW, NAME_LIMIT = 3600, 20
PASSWORD_MIN = 10  # config/settings.json의 admin.password_min으로 바꿀 수 있다
NAME_OK = set('abcdefghijklmnopqrstuvwxyz0123456789_-.')


def hash_password(password, salt=None, params=SCRYPT):
    salt = salt or secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode('utf-8'), salt=salt, maxmem=64 * 1024 * 1024, **params)
    return {'scheme': 'scrypt', 'params': params, 'salt': salt.hex(), 'hash': dk.hex()}


def verify_password(password, record):
    if not record or record.get('scheme') != 'scrypt':
        return False
    dk = hashlib.scrypt(
        password.encode('utf-8'), salt=bytes.fromhex(record['salt']), maxmem=64 * 1024 * 1024, **record['params']
    )
    return hmac.compare_digest(dk.hex(), record['hash'])


def valid_name(name):
    return isinstance(name, str) and 2 <= len(name) <= 32 and set(name) <= NAME_OK


def set_password(users_file, name, password, minimum=PASSWORD_MIN):
    """사용자가 직접 실행하는 명령(set_admin_password.py)에서만 부른다."""
    if not valid_name(name):
        raise ValueError('관리자 이름은 영문 소문자·숫자·_-. 2~32자')
    if len(password) < minimum:
        raise ValueError('비밀번호는 %d자 이상' % minimum)
    users_file = Path(users_file)
    users_file.parent.mkdir(parents=True, exist_ok=True)
    users = json.loads(users_file.read_text(encoding='utf-8')) if users_file.exists() else {}
    users[name] = dict(hash_password(password), updated_at=time.strftime('%Y-%m-%d %H:%M:%S'))
    tmp = users_file.with_name(users_file.name + '.tmp')
    tmp.write_text(json.dumps(users, indent=1), encoding='utf-8')
    os.replace(tmp, users_file)


class Auth:
    def __init__(self, users_file):
        self.users_file = Path(users_file)
        self.sessions, self.fails, self.lock = {}, {}, threading.Lock()

    def _users(self):
        return json.loads(self.users_file.read_text(encoding='utf-8')) if self.users_file.exists() else {}

    def configured(self):
        return bool(self._users())

    def many(self):
        return len(self._users()) > 1

    def login(self, name, password, addr):
        if not name:  # 이름을 안 적으면 하나뿐인 계정으로 본다(잠금도 그 계정 이름으로 센다)
            names = list(self._users())
            name = names[0] if len(names) == 1 else ''
        now = time.time()
        key = (addr, name)
        with self.lock:
            recent = [t for t in self.fails.get(key, []) if now - t < FAIL_WINDOW]
            self.fails[key] = recent
            every = self.fails[(None, name)] = [t for t in self.fails.get((None, name), []) if now - t < NAME_WINDOW]
            if len(recent) >= FAIL_LIMIT or len(every) >= NAME_LIMIT:
                return None, 'LOCKED'
        ok = valid_name(name) and isinstance(password, str) and verify_password(password, self._users().get(name))
        with self.lock:
            if not ok:
                self.fails.setdefault(key, []).append(now)
                self.fails.setdefault((None, name), []).append(now)
                return None, 'BAD_LOGIN'
            self.fails.pop(key, None)
            token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
            self.sessions[hashlib.sha256(token.encode()).hexdigest()] = {
                'user': name,
                'csrf': csrf,
                'expires': now + SESSION_SECONDS,
            }
            return {'token': token, 'csrf': csrf, 'user': name}, None

    def session(self, token):
        if not token:
            return None
        with self.lock:
            s = self.sessions.get(hashlib.sha256(token.encode()).hexdigest())
            if s and s['expires'] > time.time():
                return s
            return None

    def logout(self, token):
        with self.lock:
            self.sessions.pop(hashlib.sha256((token or '').encode()).hexdigest(), None)
