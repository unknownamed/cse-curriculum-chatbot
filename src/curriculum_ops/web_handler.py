"""화면과 API의 경로: 화면 파일, 대화 저장, 질문, 성적표 읽기와 판정, 끊긴 답 다시 주기."""

import hashlib
import json
import re
import secrets
import sys
import threading
import time
from copy import deepcopy
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.error import URLError
from urllib.parse import parse_qs, unquote, urlsplit

import answer_engine
import delivery_recovery
import service_state
from public_display import public_display
from curriculum_assistant.chat_store import ChatStore, RevisionConflict
from curriculum_assistant.request_runtime import CURRENT, RequestStopped, checkpoint
from curriculum_assistant.pipeline.graduation import judging, transcript_cleanup
from extlayer.bindings import CHANGED_TEXT

TIMEOUT_TEXT = (
    '이 질문은 정해진 시간({:g}초) 안에 답을 만들지 못해 답하지 못했습니다. '
    '질문을 짧게 나누거나 바꿔서 다시 물어봐 주세요.'
)
TOO_LONG_TEXT = ('질문이 너무 깁니다({:,}자 이하). 질문을 나누어 다시 입력해 주세요.').format(
    service_state.SERVICE['max_question_chars']
)
BUSY_TEXT = '지금 질문이 몰려 바로 처리하지 못했습니다. 잠시 뒤 다시 질문해 주세요.'

# 웹(공개 화면)
# 화면과 API의 경로
MIME = {
    '.html': 'text/html; charset=utf-8',
    '.css': 'text/css; charset=utf-8',
    '.js': 'text/javascript; charset=utf-8',
    '.svg': 'image/svg+xml',
    '.jpg': 'image/jpeg',
}
# 화면 파일(release/web 아래 전부)은 시작할 때 읽어 둔다: 주소 → (내용, 종류)
PAGES = {
    '/' + p.relative_to(answer_engine.RELEASE / 'web').as_posix(): (p.read_bytes(), MIME[p.suffix])
    for p in (answer_engine.RELEASE / 'web').rglob('*')
    if p.is_file()
}
PAGES['/'] = PAGES['/index.html']
OFFICIAL_PDF = Path(service_state.info.get('official_pdf') or '')
OFFICIAL_SHA = service_state.info.get('official_pdf_sha256') or ''
PDF_BYTES = OFFICIAL_PDF.read_bytes() if OFFICIAL_PDF.is_file() else None
if PDF_BYTES is not None and hashlib.sha256(PDF_BYTES).hexdigest() != OFFICIAL_SHA:
    PDF_BYTES = None  # 원문 파일이 바뀌었으면 내보내지 않는다
SOURCE_PATH = re.compile(r'/sources/([^/]+)/([0-9a-f]{64})\.pdf')
chat_stores, chat_stores_lock = {}, threading.Lock()  # 방문자 → 그 방문자의 대화 저장소


def conversation_before_request(snapshot, request):
    """저장된 대화에서 이번 질문 앞의 대화를 꺼낸다.
    저장된 이번 턴(질문·대기 중 답) 한 쌍만 빼고, 글이 있고 대기·전달 불확실이 아닌 앞 메시지를 앞 대화로 준다."""
    messages = snapshot['messages']
    ids = request.get('message_ids')
    if ids is not None:
        rid = request.get('request_id')
        if (
            not isinstance(ids, dict)
            or set(ids) != {'user', 'assistant'}
            or any(not isinstance(v, str) or not v for v in ids.values())
            or ids['user'] == ids['assistant']
            or not isinstance(rid, str)
            or not rid
        ):
            raise ValueError('CHAT_QUERY_MESSAGE_BINDING')
        if len(messages) < 2:
            raise ValueError('CHAT_QUERY_MESSAGE_BINDING')
        user, reply = messages[-2:]
        if (
            user['id'] != ids['user']
            or reply['id'] != ids['assistant']
            or user['role'] != 'user'
            or reply['role'] != 'assistant'
            or user.get('request_id') != rid
            or reply.get('request_id') != rid
            or user['text'] != request.get('utterance')
            or user.get('pending', False)
            or user.get('delivery_uncertain', False)
            or reply.get('pending') is not True
            or reply.get('delivery_uncertain', False)
        ):
            raise ValueError('CHAT_QUERY_MESSAGE_BINDING')
        messages = messages[:-2]
    selected = [
        m
        for m in messages
        if m.get('text', '').strip() and not m.get('pending', False) and not m.get('delivery_uncertain', False)
    ]
    return [{'role': m['role'], 'content': m['text']} for m in selected]


class Handler(BaseHTTPRequestHandler):
    def handle_one_request(self):
        self.visitor = None
        return super().handle_one_request()

    def log_message(self, *args):
        pass  # 요청 로그에 학생 입력을 남기지 않는다

    # 방문자: 쿠키의 무작위 값 → 방문자별 대화 저장소(서로 보이지 않음)
    def _visitor_id(self):
        if self.visitor is None:
            cookie = SimpleCookie()
            try:
                cookie.load(self.headers.get('Cookie', ''))
            except Exception:
                pass
            value = cookie.get('curriculum_visitor')
            value = value.value if value else ''
            self.visitor = value if re.fullmatch('[0-9a-f]{64}', value) else secrets.token_hex(32)
        return hashlib.sha256(self.visitor.encode()).hexdigest()

    def _chats(self):
        key = self._visitor_id()
        with chat_stores_lock:
            if key not in chat_stores:
                chat_stores[key] = ChatStore(service_state.STATE / 'visitors' / (key + '.sqlite'))
            return chat_stores[key]

    def end_headers(self):
        self._visitor_id()
        secure = (
            '; Secure'
            if self.headers.get('X-Forwarded-Proto') == 'https' or 'https' in self.headers.get('Cf-Visitor', '')
            else ''
        )
        self.send_header(
            'Set-Cookie',
            'curriculum_visitor=' + self.visitor + '; Path=/; HttpOnly; SameSite=Lax; Max-Age=31536000' + secure,
        )
        self.send_header('Cache-Control', 'no-store')
        return super().end_headers()

    def _send(self, status, body, mime):
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status, data):
        if (
            isinstance(data, dict)
            and data.get('error') == 'REQUEST_BUDGET_EXCEEDED'
            and (data.get('request_metrics') or {}).get('status') == 'TIME_BUDGET'
        ):
            spent = (data.get('request_metrics') or {}).get('budget_seconds') or service_state.TURN_SECONDS
            data = dict(
                data, answer_text=TIMEOUT_TEXT.format(spent), answer_status='TIME_LIMIT'
            )  # 시간 예산(질문 하나 처리 상한)이 다 된 턴
            service_state.event('TIME_LIMIT', seconds=spent, stage=(data.get('request_metrics') or {}).get('stage'))
        if status >= 400 and isinstance(data, dict):
            data = {k: v for k, v in data.items() if k not in ('detail', 'traceback', 'exception', 'path')}
        self._send(status, json.dumps(data, ensure_ascii=False).encode('utf-8'), 'application/json; charset=utf-8')

    def _admin_here(self):
        """관리자 화면은 기본으로 이 PC에서만 연다. 공개 터널을 지난 요청(Cf-Connecting-Ip가 붙거나 Host가 이 PC가 아님)에는 없는 주소로 보인다."""
        host = (self.headers.get('Host') or '').rsplit(':', 1)[0].strip('[]').lower()
        return bool(answer_engine.ADMIN_SET.get('public')) or (
            host in ('127.0.0.1', 'localhost') and not self.headers.get('Cf-Connecting-Ip')
        )

    # 읽기
    def do_GET(self):
        if self._admin_here() and answer_engine.ADMIN.handle(self, 'GET'):  # /admin… (로그인 필요)
            return
        path = urlsplit(self.path).path
        if path == '/api/curricula':
            chat = (parse_qs(urlsplit(self.path).query).get('chat') or [None])[
                0
            ]  # 이 대화가 어느 교육과정으로 답하는지(이 방문자의 대화만)
            bound = answer_engine.BINDINGS.get(self._visitor_id(), chat) if chat and len(chat) <= 64 else None
            return self._json(
                200,
                {
                    'curricula': answer_engine.EXT.curricula(),
                    'state': {k: answer_engine.EXT.state.get(k) for k in ('status', 'generation')},
                    'bound': bound and {'curriculum_id': bound['curriculum_id']},
                },
            )
        if self.path == '/api/chats' or self.path.startswith('/api/chats/'):
            try:
                store = self._chats()
                return self._json(
                    200,
                    (
                        {'conversations': store.list()}
                        if self.path == '/api/chats'
                        else store.get(self.path.removeprefix('/api/chats/'))
                    ),
                )
            except KeyError:
                return self._json(404, {'error': 'CHAT_NOT_FOUND'})
            except ValueError as error:
                return self._json(400, {'error': 'INVALID_INPUT', 'detail': str(error)})
        if self.path.startswith('/api/request/'):
            budget = self.server.query_runtime.find(self.path.rsplit('/', 1)[-1])
            if not budget:
                return self._json(404, {'error': 'NOT_FOUND'})
            snap = budget.snapshot()
            if (
                budget.partial_text and budget.visitor is not None and budget.visitor == self._visitor_id()
            ):  # 같은 방문자에게만
                snap['partial_text'] = budget.partial_text
            return self._json(200, snap)
        if path == '/api/recovered-answer':
            if len(self.path) > 4096:
                return self._json(400, {'error': 'INVALID_INPUT'})
            params = parse_qs(urlsplit(self.path).query)
            ids = delivery_recovery.identifiers(
                *(
                    params[k][0] if len(params.get(k, ())) == 1 else None
                    for k in ('chat_id', 'request_id', 'user_id', 'assistant_id')
                )
            )
            result = delivery_recovery.retrieve(str(service_state.STATE), self._visitor_id(), self._chats(), ids)
            return self._json(200, result) if result is not None else self._json(404, {'error': 'NOT_FOUND'})
        if self.path == '/api/health':
            runtime = self.server.query_runtime
            return self._json(
                200,
                {
                    'status': 'ok',
                    'snapshot_id': answer_engine.SNAPSHOT_ID,
                    'course_count': answer_engine.profile['course_count'],
                    'runtime_identity': self.server.runtime_identity,
                    'query_ready': runtime.ready(),
                    'query_queue': runtime.capacity(),
                    'grad_records': bool(service_state.SERVICE.get('grad_records')),
                },
            )  # 성적표 창의 안내 문구가 실제 설정을 따르게
        if self.path == '/api/service-readiness':
            return self._json(
                200,
                {
                    'model_ready': answer_engine.ready.is_set(),
                    'model': service_state.MODEL['name'],
                    'graph_snapshot_id': answer_engine.SNAPSHOT_ID,
                    'persistent': True,
                    'deployment_id': service_state.info['deployment_id'],
                    'version': service_state.info['version'],
                },
            )
        if self.path == '/api/public-demo':
            return self._json(200, {'available': False})
        if self.path in PAGES:
            return self._send(200, *PAGES[self.path])
        if self.path == '/curriculum.pdf':
            if PDF_BYTES is None:
                return self._json(404, {'error': 'OFFICIAL_SOURCE_DOWNLOAD_UNAVAILABLE'})
            return self._send(200, PDF_BYTES, 'application/pdf')
        if self.path.startswith('/sources/'):
            if OFFICIAL_SHA not in self.path or PDF_BYTES is None:
                return self._json(404, {'error': 'PRIVATE_SOURCE_DOWNLOAD_DISABLED'})
            target = SOURCE_PATH.fullmatch(self.path)
            if (
                not target
                or unquote(target[1]) != answer_engine.profile['source_document_id']
                or target[2] != OFFICIAL_SHA
            ):
                return self._json(404, {'error': 'REGISTERED_SOURCE_NOT_FOUND'})
            return self._send(200, PDF_BYTES, 'application/pdf')
        return self._json(404, {'error': 'NOT_FOUND'})

    # 대화 지우기
    def do_DELETE(self):
        if not self.path.startswith('/api/chats/'):
            return self._json(404, {'error': 'NOT_FOUND'})
        try:
            deleted = self._chats().delete(self.path.removeprefix('/api/chats/'))
            if deleted:
                answer_engine.BINDINGS.forget(self._visitor_id(), self.path.removeprefix('/api/chats/'))
                delivery_recovery.forget(
                    str(service_state.STATE), self._visitor_id(), self.path.removeprefix('/api/chats/')
                )  # 답 다시 주기용 사본도 함께
            return self._json(200 if deleted else 404, {'deleted': deleted})
        except ValueError as error:
            return self._json(400, {'error': 'INVALID_INPUT', 'detail': str(error)})

    # 쓰기: 대화 저장, 질문, 취소
    def do_POST(self):
        if self._admin_here() and answer_engine.ADMIN.handle(self, 'POST'):
            return
        if self.path in ('/api/grad/parse', '/api/grad/judge'):  # 모델 없음 — 질문 줄에 세우지 않음
            return self._grad(self.path.rsplit('/', 1)[1])
        is_chat = self.path == '/api/chats' or self.path.startswith('/api/chats/')
        if not is_chat and self.path not in {'/api/query', '/api/cancel'}:
            return self._json(404, {'error': 'NOT_FOUND'})
        if 'application/json' not in self.headers.get('Content-Type', ''):
            return self._json(415, {'error': 'JSON_REQUIRED'})
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= (16_100_000 if is_chat else 2_000_000):
                return self._json(413, {'error': 'INPUT_SIZE_LIMIT'})
            request = json.loads(self.rfile.read(size).decode('utf-8'))
            if not isinstance(request, dict):
                raise ValueError('JSON request must be an object')
            if is_chat:
                return self._chat_write(request)
            runtime = self.server.query_runtime
            if self.path == '/api/cancel':
                budget = runtime.find(request.get('request_id'))
                if budget:
                    if not budget.done.is_set():
                        budget.cancelled.set()
                    return self._json(
                        200, {'status': budget.snapshot()['status'], 'request_metrics': budget.snapshot()}
                    )
                return self._json(404, {'error': 'NOT_FOUND'})
            budget = runtime.start(request.get('request_id'), lambda: self._query(request))
            if budget is None:
                return self._json(429, {'error': 'REQUEST_BUSY', 'answer_text': BUSY_TEXT})
            result = runtime.wait(budget)
            if result is None:
                metrics = budget.snapshot()
                cancelled = metrics['status'] == 'CANCELLED'
                return self._json(
                    200,
                    {
                        'error': 'REQUEST_CANCELLED' if cancelled else 'REQUEST_BUDGET_EXCEEDED',
                        'answer_text': (
                            '요청을 취소했습니다.'
                            if cancelled
                            else '질문 처리 시간 또는 호출 한도에 도달했습니다. 졸업 여부나 학점을 판정하지 않았습니다. 질문을 나누어 다시 입력해 주세요.'
                        ),
                        'request_metrics': metrics,
                    },
                )
            if isinstance(result, Exception):
                raise result
            status, payload = result
            payload['request_metrics'] = budget.snapshot()
            return self._json(status, payload)
        except (ValueError, TypeError, KeyError, json.JSONDecodeError) as error:
            return self._json(400, {'error': 'INVALID_INPUT', 'detail': str(error)})

    # 이수 내역 읽기·판정(프로그램, 모델 없음)
    def _grad(self, kind):
        if 'application/json' not in self.headers.get('Content-Type', ''):
            return self._json(415, {'error': 'JSON_REQUIRED'})
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 15_000_000:
                return self._json(413, {'error': 'INPUT_SIZE_LIMIT', 'message': '입력이 너무 큽니다(PDF는 10MB 이하).'})
            request = json.loads(self.rfile.read(size).decode('utf-8'))
            if not isinstance(request, dict):
                raise ValueError('JSON request must be an object')
            kg = answer_engine.service.kg
            if kind == 'parse':
                import base64

                if request.get('pdf_base64'):
                    data = base64.b64decode(request['pdf_base64'], validate=True)
                    if not data.startswith(b'%PDF'):
                        return self._json(400, {'error': 'NOT_PDF', 'message': 'PDF 파일이 아닙니다.'})
                    transcript = judging.parse_pdf(data)
                else:
                    transcript = judging.parse_transcript(str(request.get('text') or '')[:400_000])
                jolup = judging.parse_jolup(request['jolup_text']) if request.get('jolup_text') else None
                checked = judging.judge(kg, transcript, jolup)
                self._grad_record('parse', transcript, None, checked)
                return self._json(
                    200,
                    {
                        'transcript': transcript,
                        'jolup': jolup,
                        'check': checked.get('읽기 확인'),
                        'notices': judging.notices(transcript, checked),
                        'problem_text': judging.problem_text(transcript),
                    },
                )
            t = request.get('transcript') if isinstance(request.get('transcript'), dict) else {}
            shown = judging.view(dict(t, courses=(t.get('courses') or [])[:400]))  # 화면이 준 그대로(알림용)
            shown.update({k: t[k] for k in ('missed_lines', 'missed_text') if t.get(k)})
            transcript = transcript_cleanup.transcript(kg, shown)  # 계산은 다듬은 과목으로(대화의 값표와 같은 목록)
            jolup = request.get('jolup') if isinstance(request.get('jolup'), dict) else None
            result = judging.judge(kg, transcript, jolup)
            self._grad_record('judge', transcript, jolup, result)
            return self._json(200, {'judgment': result, 'notices': judging.notices(shown, result)})
        except Exception as error:  # 영어 오류 글·연결 끊김 대신 정한 안내. 까닭은 서비스 기록에(이수 내역은 적지 않음)
            print('GRAD_INPUT_ERROR', kind, type(error).__name__, file=sys.stderr, flush=True)
            return self._json(
                400,
                {
                    'error': 'INVALID_INPUT',
                    'message': '넣은 내용을 읽는 중 문제가 생겼습니다. 과목 표의 빈칸을 확인하거나 이수 내역을 다시 넣어 주세요.',
                },
            )

    def _grad_record(self, kind, transcript, jolup, result):
        """settings.service.grad_records를 켰을 때만: 이름·학번 없이 입학연도·학과·과목·성적·판정. 기본은 꺼 둔다(남기지 않음)."""
        if not service_state.SERVICE.get('grad_records'):
            return
        row = {
            'at': time.strftime('%Y-%m-%dT%H:%M:%S'),
            'kind': kind,
            'visitor': hashlib.sha256(self._visitor_id().encode()).hexdigest()[:12],
            'read_as': transcript.get('read_as'),
            'pdf_problem': transcript.get('pdf_problem'),
            'department': transcript.get('department'),
            'admission_year': transcript.get('admission_year'),
            'course_count': len(transcript.get('courses') or []),
            'courses': transcript.get('courses') if kind == 'judge' else None,
            'jolup': jolup,
            'missed_lines': int(transcript.get('missed_lines') or 0),  # 줄 수
            'read_check': result.get('읽기 확인'),
            'conclusion': result.get('결론'),
            'rows': [{k: r.get(k) for k in ('요건', '결과', '부족')} for r in result.get('요건별') or []],
        }
        with open(service_state.STATE / 'grad_records.private.jsonl', 'a', encoding='utf-8') as f:
            f.write(json.dumps(row, ensure_ascii=False) + '\n')

    def _chat_write(self, request):
        store = self._chats()
        try:
            if self.path.endswith('/clarification/cancel'):
                cid = self.path.removeprefix('/api/chats/').removesuffix('/clarification/cancel')
                store.require(cid)
                if type(request.get('erase_events', False)) is not bool:
                    raise ValueError('CHAT_ERASE_EVENTS_BOOLEAN')
                store.discard_pending(cid, erase_events=request.get('erase_events', False))
                return self._json(200, {'cancelled': True})
            if request.get('expected_snapshot_id', answer_engine.SNAPSHOT_ID) != answer_engine.SNAPSHOT_ID:
                return self._json(409, {'error': 'GRAPH_SNAPSHOT_CHANGED'})
            if self.path == '/api/chats':
                return self._json(
                    201,
                    store.create(title=request.get('title', '새 대화'), graph_snapshot_id=answer_engine.SNAPSHOT_ID),
                )
            cid = self.path.removeprefix('/api/chats/')
            return self._json(
                200,
                store.save(
                    cid,
                    expected_revision=request['expected_revision'],
                    title=request['title'],
                    graph_snapshot_id=answer_engine.SNAPSHOT_ID,
                    snapshot=request['snapshot'],
                    archive_payloads=request.get('archive_payloads'),
                    return_archive_refs='archive_payloads' in request,
                ),
            )
        except RevisionConflict:
            return self._json(409, {'error': 'CHAT_REVISION_CONFLICT'})
        except KeyError as error:
            if error.args == ('CHAT_NOT_FOUND',):
                return self._json(404, {'error': 'CHAT_NOT_FOUND'})
            raise

    # 질문 하나(줄 선 차례가 온 뒤 이 함수가 돈다)
    def _query(self, request):
        key = self._visitor_id()
        if CURRENT.get() is not None:
            CURRENT.get().visitor = key
        received = time.time()
        mids = request.get('message_ids') or {}
        previous = delivery_recovery.identifiers(
            request.get('chat_id'), request.get('request_id'), mids.get('user'), mids.get('assistant')
        )
        if previous:  # 같은 질문을 다시 보낸 것(전달이 끊겼던 것)이면 저장해 둔 답을 돌려준다
            cached = delivery_recovery.retrieve(
                str(service_state.STATE), key, self._chats(), previous, expected_question=request.get('utterance', '')
            )
            if cached is not None:
                return 200, cached
        chars = len(str(request.get('utterance') or ''))
        if chars > service_state.SERVICE['max_question_chars']:
            service_state.event(
                'QUERY',
                visitor=key[:8],
                request_id=request.get('request_id'),
                chat_id=request.get('chat_id'),
                http_status=400,
                error='QUESTION_TOO_LONG',
                question_chars=chars,
            )
            return 400, {'error': 'QUESTION_TOO_LONG', 'answer_text': TOO_LONG_TEXT}
        if not answer_engine.ready.is_set():
            service_state.event(
                'QUERY',
                visitor=key[:8],
                request_id=request.get('request_id'),
                chat_id=request.get('chat_id'),
                http_status=503,
                error='MODEL_PREPARING',
                question_chars=chars,
            )
            return 503, {
                'error': 'MODEL_PREPARING',
                'answer_text': '모델 연결을 준비하고 있습니다. 잠시 후 다시 질문해 주세요.',
            }
        status, payload = self._answer(request)
        if service_state.records:
            budget = CURRENT.get()  # 차선을 잡은 뒤라 줄 선 시간은 요청 예산이 잰 값
            service_state.records.audit(
                key,
                request,
                received,
                status,
                payload,
                service_state.SERVICE['queue'],
                budget.queued_seconds if budget is not None else None,
            )
        displayed = public_display(payload)
        if status == 200 and not displayed.get('error'):
            delivery_recovery.save_reply(str(service_state.STATE), key, request, displayed, store=self._chats())
        return status, displayed

    def _answer(self, request):
        """패키지에 질문을 넘기고 화면이 쓰는 꼴의 응답을 만든다."""
        try:
            checkpoint('INPUT')
            if request.get('expected_snapshot_id', answer_engine.SNAPSHOT_ID) != answer_engine.SNAPSHOT_ID:
                return 409, {
                    'error': 'GRAPH_SNAPSHOT_CHANGED',
                    'answer_status': 'REQUEST_PRECONDITION_FAILED_MODEL_NOT_CALLED',
                    'answer_text': '자료 버전이 바뀌었습니다. 저장하지 못한 내용은 보존하고 대화를 다시 불러와 적용 자료를 확인해 주세요.',
                }
            state = request.get('student_state')
            conversation_id = request.get('chat_id')
            chats = self._chats()
            if conversation_id is not None:
                chats.require(conversation_id)
                pending = chats.pending_for(conversation_id)
                if pending is not None and request.get('clarification_id') != pending['id']:
                    return 409, {
                        'error': 'CLARIFICATION_REPLY_OR_EXPLICIT_CANCEL_REQUIRED',
                        'answer_text': '이 대화에는 확인을 기다리는 질문이 있습니다. 실제 답변을 보내거나 명시적으로 취소한 뒤 새 질문을 진행해 주세요.',
                    }
            if 'structured_query' in request or not request.get('use_local_llm', True):
                raise ValueError('ONLY_NATURAL_LANGUAGE_MODEL_QUERIES')  # 운영 화면은 보내지 않는 옛 진단 경로
            context = request.get('context') or {}
            if not isinstance(context, dict) or '_clarification_turn' in context:
                raise ValueError('Client cannot invent clarification context')
            if (
                state is not None
                and context.get('_student_graph_snapshot_id', answer_engine.SNAPSHOT_ID) != answer_engine.SNAPSHOT_ID
            ):
                return 200, {
                    'answer_status': 'STUDENT_STATE_GRAPH_REVIEW_REQUIRED',
                    'answer_text': '이전 자료 버전에서 적용한 학생 정보입니다. 새 자료에서 확인 후 다시 적용하거나 학생 정보를 비우고 질문해 주세요.',
                }
            if request.get('clarification_id') is not None:
                return 409, {
                    'error': 'PROTOTYPE_FOLLOWUP_NOT_INTEGRATED',
                    'answer_text': '기존 확인 대기를 명시적으로 취소하고 확인한 조건을 포함한 전체 질문을 입력해 주세요.',
                }
            history = {}
            state_graph = context.get('_student_graph_snapshot_id')
            if conversation_id is not None:
                saved = chats.get(conversation_id, include_archives=False)
                history['conversation'] = conversation_before_request(saved['snapshot'], request)
                if state is None and saved['snapshot']['student_state'] is not None:
                    state, state_graph = saved['snapshot']['student_state'], saved['graph_snapshot_id']
            try:
                with answer_engine.EXT.lock:  # 기본 + 켜진 확장 그래프(없으면 기본 service 그대로)
                    before = history.get('conversation') or []
                    view, changed = answer_engine.BINDINGS.choose(
                        self._visitor_id(),
                        conversation_id,
                        before,
                        request.get('curriculum_id'),
                        answer_engine.EXT.view,
                    )
                    if changed:  # 대화를 시작한 뒤 자료가 바뀜: 모델을 부르지 않고 새 대화 안내(30턴 안내와 같은 꼴)
                        reply = view['service'].limit_reply(
                            conversation_id, before, sum(m['role'] == 'user' for m in before), time.perf_counter()
                        )
                        reply.update(
                            answer_text=CHANGED_TEXT,
                            failure_code='EXTENSION_VERSION_CHANGED',
                            context_limit=dict(reply['context_limit'], unit='EXTENSION_VERSION'),
                        )
                    else:
                        other = (
                            state is not None and view['curriculum_id'] != answer_engine.EXT.base_id
                        )  # 다른 교육과정 대화에서는 이수 내역을 쓰지 않음
                        if other:
                            state = state_graph = None
                        reply = view['service'].query(
                            request['utterance'],
                            None,
                            student_state=state,
                            conversation_id=conversation_id,
                            student_graph_snapshot_id=state_graph,
                            **history,
                        )
                reply['extension_generation'] = view['generation']  # 실제로 답한 판
                if not changed and other:
                    reply['grad_ignored'] = True
                return 200, reply
            except (ValueError, TypeError, KeyError, OSError, TimeoutError) as error:
                if isinstance(error, RequestStopped):
                    raise
                if isinstance(error, (URLError, TimeoutError)):
                    status, answer = (
                        'MODEL_TRANSPORT_FAILED',
                        '모델 서비스에 연결하거나 응답을 받지 못해 답변을 확정하지 않았습니다.',
                    )
                elif isinstance(error, OSError):
                    status, answer = (
                        'SERVICE_IO_FAILED',
                        '서비스 연결 또는 자료 읽기에 실패해 답변을 확정하지 않았습니다.',
                    )
                else:
                    status, answer = (
                        'MODEL_OR_GRAPH_INTERPRETATION_FAILED',
                        '질문의 의미와 그래프 조회 연결을 확인하지 못해 답변을 확정하지 않았습니다.',
                    )
                return 200, {
                    'service_mode': 'LOCAL_GRAPH_PROTOTYPE',
                    'answer_status': status,
                    **deepcopy(getattr(error, 'completed_interpretation', {})),
                    'answer_text': answer,
                    'failure_code': str(error) if isinstance(error, ValueError) else type(error).__name__,
                    'model_failure_fallback': False,
                    'final_screen_measured': False,
                }
        except (ValueError, TypeError, KeyError, json.JSONDecodeError) as error:
            return 400, {'error': 'INVALID_INPUT', 'detail': str(error)}
