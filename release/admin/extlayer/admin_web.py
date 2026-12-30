"""관리자 화면의 경로(/admin…). 학생 화면과 주소·쿠키가 따로이고, 로그인해야 쓸 수 있다.

GET /admin 관리자 화면(로그인 안 했으면 로그인 칸만 보임)
POST /admin/api/login {user, password} → 세션 쿠키 + CSRF 값
POST /admin/api/logout
GET /admin/api/state 확장 목록·켜진 층·답변에 쓰는 판·교육과정·최근 기록
POST /admin/api/upload PDF 본문 그대로(Content-Type application/pdf), 머리 X-File-Name·X-Scope(URL 인코딩한 JSON {학과, 연도, 전공유형, 쪽(쓸 쪽만 고를 때 '265-269')})
GET /admin/api/ext/<id> 확장 하나(meta + 후보)
GET /admin/api/ext/<id>/page/<n>.png 쪽 그림
GET /admin/api/ext/<id>/text/<n> 쪽 글자(후보 원문 대조에 쓰는 글자)
POST /admin/api/ext/<id>/extract 추출 시작(따로 실, 로컬 모델) — 본문(선택) {table_mode: program|mixed|llm, claims: true|false}
POST /admin/api/ext/<id>/auto 읽기 → 승인 → 반영을 한 번에(모델 없음: 표는 줄·칸 그대로, 글은 원문 그대로)
POST /admin/api/ext/<id>/cancel 추출 멈추기(추출 전 상태로 돌아감, 앞서 뽑아 둔 후보는 그대로)
POST /admin/api/ext/<id>/review {cid, action: approve|delete|restore|edit, data}
POST /admin/api/ext/<id>/open {page, data: {대상, 대상 종류, 관계, 세부, 조건, 원문}} '원문이 정하지 않음' 주장을 후보로 더함
POST /admin/api/ext/<id>/bulk {action: approve|delete, page, kind}
POST /admin/api/ext/<id>/apply 반영: 지금 버전의 PDF들 + 이 PDF로 새 그래프 버전을 만들어 켬
POST /admin/api/ext/<id>/remove PDF별 빼기: 지금 버전에서 이 PDF만 뺀 새 버전을 만들어 켬
GET /admin/api/versions 그래프 버전 목록(지우지 않음)
POST /admin/api/version/<V0000>/activate 되돌리기: 그 버전을 그대로 다시 켬(새 버전 안 만듦)
쓰기 요청은 모두 X-CSRF-Token 머리가 세션 값과 같아야 한다."""

from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import unquote
import json, re, threading

from .ontology_spec import REL
from .validate import CLAIM_KINDS

HERE = Path(__file__).resolve().parent
COOKIE = 'curriculum_admin'
VERSION_PATH = re.compile(r'/admin/api/version/(V\d{4,6})/activate')
EXT_PATH = re.compile(
    r'/admin/api/ext/([A-Za-z0-9]{1,40})(?:/(extract|auto|cancel|review|bulk|open|table|apply|remove|page/(\d{1,5})\.png|text/(\d{1,5})))?'
)


class Admin:
    def __init__(self, store, auth, extensions, llm_factory, html_path=HERE / 'admin.html'):
        self.store, self.auth, self.ext, self.llm_factory = store, auth, extensions, llm_factory
        self.html = Path(html_path).read_bytes()
        self.jobs = {}

    # 응답
    def _send(self, h, status, body, mime, cookie=None):
        h.send_response(status)
        h.send_header('Content-Type', mime)
        h.send_header('Content-Length', str(len(body)))
        h.send_header('X-Frame-Options', 'DENY')
        h.send_header(
            'Content-Security-Policy',
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; frame-ancestors 'none'",
        )
        h.send_header('Referrer-Policy', 'no-referrer')
        if cookie is not None:
            secure = (
                '; Secure'
                if h.headers.get('X-Forwarded-Proto') == 'https' or 'https' in h.headers.get('Cf-Visitor', '')
                else ''
            )
            h.send_header(
                'Set-Cookie',
                '%s=%s; Path=/admin; HttpOnly; SameSite=Strict; Max-Age=%d%s'
                % (COOKIE, cookie, 28800 if cookie else 0, secure),
            )
        h.end_headers()
        h.wfile.write(body)
        return True

    def _json(self, h, status, data, cookie=None):
        return self._send(
            h, status, json.dumps(data, ensure_ascii=False).encode('utf-8'), 'application/json; charset=utf-8', cookie
        )

    def _token(self, h):
        c = SimpleCookie()
        try:
            c.load(h.headers.get('Cookie', ''))
        except Exception:
            return None
        return c[COOKIE].value if COOKIE in c else None

    def _addr(self, h):
        return h.headers.get('Cf-Connecting-Ip') or h.client_address[0]

    def _body(self, h, limit):
        size = int(h.headers.get('Content-Length', '0'))
        if not 0 < size <= limit:
            raise ValueError('INPUT_SIZE_LIMIT')
        return h.rfile.read(size)

    # 경로
    def handle(self, h, method):
        path = h.path.split('?', 1)[0]
        if not (path == '/admin' or path.startswith('/admin/')):
            return False
        try:
            return self._route(h, method, path)
        except KeyError as error:
            return self._json(h, 404, {'error': str(error).strip("'")})
        except ValueError as error:
            return self._json(h, 400, {'error': str(error)[:500]})

    def _route(self, h, method, path):
        if method == 'GET' and path in ('/admin', '/admin/'):
            return self._send(h, 200, self.html, 'text/html; charset=utf-8')
        if method == 'POST' and path == '/admin/api/login':
            req = json.loads(self._body(h, 4096))
            got, err = self.auth.login(str(req.get('user') or ''), req.get('password'), self._addr(h))
            if err:
                self.store.audit(str(req.get('user') or '')[:32], 'login_failed', None, reason=err)
                return self._json(
                    h,
                    429 if err == 'LOCKED' else 401,
                    {'error': err, 'configured': self.auth.configured(), 'need_name': self.auth.many()},
                )
            self.store.audit(got['user'], 'login', None)
            return self._json(h, 200, {'user': got['user'], 'csrf': got['csrf']}, cookie=got['token'])
        token = self._token(h)
        s = self.auth.session(token)
        if s is None:
            return self._json(
                h, 401, {'error': 'LOGIN_REQUIRED', 'configured': self.auth.configured(), 'need_name': self.auth.many()}
            )
        user = s['user']
        if method == 'POST' and h.headers.get('X-CSRF-Token') != s['csrf']:
            return self._json(h, 403, {'error': 'CSRF'})
        if method == 'GET' and path == '/admin/api/session':
            return self._json(h, 200, {'user': user, 'csrf': s['csrf']})
        if method == 'POST' and path == '/admin/api/logout':
            self.auth.logout(token)
            self.store.audit(user, 'logout', None)
            return self._json(h, 200, {'ok': True}, cookie='')
        if method == 'GET' and path == '/admin/api/state':
            return self._json(
                h,
                200,
                {
                    'user': user,
                    'extensions': self.store.list(),
                    'registry': self.store.registry(),
                    'serving': self.ext.state,
                    'versions': self.store.versions()[::-1],
                    'curricula': self.ext.curricula(),
                    'audit': self.store.audit_tail(200)[::-1],
                    'claim_words': {'kinds': CLAIM_KINDS, 'relations': list(REL)},
                    'base_curriculum': {
                        k: self.store.base['curricula'][0][k] for k in ('id', '학과', '연도', '전공유형', '이름')
                    },
                },
            )
        if method == 'POST' and path == '/admin/api/upload':
            data = self._body(h, 101 * 1024 * 1024)
            name = unquote(h.headers.get('X-File-Name') or 'document.pdf')
            scope = json.loads(unquote(h.headers.get('X-Scope') or '{}'))
            return self._json(h, 200, self.store.upload(user, name, data, scope))
        if method == 'GET' and path == '/admin/api/versions':
            return self._json(h, 200, {'versions': self.store.versions()[::-1], 'registry': self.store.registry()})
        mv = VERSION_PATH.fullmatch(path)
        if mv and method == 'POST':
            reg = self.store.rollback(user, mv.group(1))
            self.ext.refresh_async()
            return self._json(h, 200, {'registry': reg})
        m = EXT_PATH.fullmatch(path)
        if not m:
            return self._json(h, 404, {'error': 'NOT_FOUND'})
        ext_id, action, page, text_page = m.group(1), m.group(2), m.group(3), m.group(4)
        if method == 'GET' and action is None:
            return self._json(
                h,
                200,
                {
                    'meta': self.store.meta(ext_id),
                    'candidates': self.store.candidates(ext_id),
                    'active': ext_id in self.store.registry()['active'],
                    'tables': [
                        {k: v for k, v in t.items() if k != 'grid'} for t in self.store.tables(ext_id)['tables']
                    ],
                    'unread': self.store.tables(ext_id)['unread'],
                    'left': self.store.left(ext_id),
                },
            )
        if method == 'GET' and text_page:
            self.store.meta(ext_id)
            return self._json(h, 200, {'page': int(text_page), 'text': self.store.page_text(ext_id, int(text_page))})
        if method == 'GET' and page:
            p = self.store._dir(ext_id) / 'pages' / ('p%d.png' % int(page))
            if not p.exists():
                raise KeyError('PAGE_NOT_FOUND')
            return self._send(h, 200, p.read_bytes(), 'image/png')
        if method != 'POST':
            return self._json(h, 405, {'error': 'METHOD'})
        req = (
            json.loads(self._body(h, 200_000) or b'{}')
            if action in ('review', 'bulk', 'open', 'table')
            or action == 'extract'
            and int(h.headers.get('Content-Length', '0') or 0) > 0
            else {}
        )
        if action == 'extract':
            self.store.meta(ext_id)
            if ext_id in self.jobs and self.jobs[ext_id].is_alive():
                raise ValueError('EXTRACTION_RUNNING')
            llm = self.llm_factory()
            opts = {
                'table_mode': str(req.get('table_mode') or 'program'),
                'claims_on': req.get('claims', True) is not False,
            }
            t = threading.Thread(target=self._extract, args=(user, ext_id, llm, opts), daemon=True)
            self.jobs[ext_id] = t
            t.start()
            return self._json(h, 202, {'started': True})
        if action == 'auto':
            self.store.meta(ext_id)
            if any(t.is_alive() for t in self.jobs.values()):
                raise ValueError('EXTRACTION_RUNNING')
            if ext_id in self.store.registry()['active']:
                raise ValueError('EXTRACTION_NOT_ALLOWED_WHILE_LIVE')
            self.store.update_meta(ext_id, auto={'state': 'running'})
            t = threading.Thread(target=self._auto, args=(user, ext_id), daemon=True)
            self.jobs[ext_id] = t
            t.start()
            return self._json(h, 202, {'started': True})
        if action == 'cancel':
            self.store.cancel_extract(user, ext_id)
            return self._json(h, 202, {'stopping': True})
        if action == 'open':
            return self._json(h, 200, self.store.add_open(user, ext_id, req.get('page') or 0, req.get('data')))
        if action == 'table':
            return self._json(
                h,
                200,
                {
                    'done': self.store.review_table(
                        user,
                        ext_id,
                        int(req.get('page') or 0),
                        int(req.get('index') if req.get('index') is not None else -1),
                        str(req.get('action')),
                        title=req.get('title'),
                        hr=req.get('hr'),
                        hc=req.get('hc'),
                    )
                },
            )
        if action == 'review':
            return self._json(
                h, 200, self.store.review(user, ext_id, str(req.get('cid')), str(req.get('action')), req.get('data'))
            )
        if action == 'bulk':
            page_no = int(req['page']) if req.get('page') is not None else None
            return self._json(
                h, 200, {'done': self.store.review_bulk(user, ext_id, str(req.get('action')), page_no, req.get('kind'))}
            )
        if action == 'apply':
            reg = self.store.apply(user, ext_id)
            self.ext.refresh_async()
            return self._json(h, 200, {'registry': reg})
        if action == 'remove':
            reg = self.store.remove(user, ext_id)
            self.ext.refresh_async()
            return self._json(h, 200, {'registry': reg})
        return self._json(h, 404, {'error': 'NOT_FOUND'})

    def _auto(self, user, ext_id):
        """올린 PDF 하나를 끝까지: 읽기 → 승인 → 반영. 어디서 멈췄는지는 meta의 auto에 남긴다."""
        try:
            self.store.extract(user, ext_id, None, table_mode='program', claims_on=False, text_mode=True)
            if self.store.meta(ext_id)['status'] != 'extracted':
                raise ValueError('CANCELLED')
            put, left = self.store.approve_all(user, ext_id)
            if not put:
                raise ValueError('NO_TEXT_IN_PDF')
            self.store.update_meta(ext_id, auto={'state': 'applying', 'put': put, 'left': left})
            self.store.apply(user, ext_id)
            self.ext.refresh()
            self.store.update_meta(ext_id, auto={'state': 'done', 'put': put, 'left': left})
        except Exception as error:
            said = str(error)[:300] if isinstance(error, ValueError) else type(error).__name__
            self.store.update_meta(ext_id, auto={'state': 'failed', 'error': said})
            self.store.audit(user, 'auto_failed', ext_id, error=said)

    def _extract(self, user, ext_id, llm, opts):
        try:
            self.store.extract(user, ext_id, llm, **opts)
        except Exception:
            pass  # 실패는 meta(status failed)와 기록에 남음
