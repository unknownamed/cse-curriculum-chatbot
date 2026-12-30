"""추출이 학생 질문에 자리를 비켜 주는 모델 호출.

모델 서버는 하나(슬롯 하나)라 추출이 한 쪽(20~60초)을 만드는 동안 들어온 학생 질문은 줄을 서야 했다. 여기서는
- 추출 쪽만 바꾼다. 학생 질문의 코드 경로·요청·잠금은 그대로다. 추출이 '지금 학생 질문이 있는가'(busy — 질문 실행기의 처리 중·대기 수)를 스스로 본다.
- 질문이 없고 모델이 준비됐을 때만(방금 질문이 있었으면 이어지는 질문이 올 수 있으니 quiet초 더 비켜 있다가) 고르기 잠금을 잡고 생성을 시작한다.
- 생성 중에 질문이 들어오면 연결을 바로 끊는다(서버도 생성을 멈춤 — 30초 상한이 쓰는 방식과 같음) → 잠금을 놓고 → 질문이 끝난 뒤 같은 요청(그 쪽)을 처음부터 다시.
- 양보는 실패가 아니다. 몇 번이든 다시 하고, 기다리는 까닭·양보 횟수·기다린 시간을 관리자 화면에 보인다. 관리자는 추출을 멈출 수 있다(ExtractionCancelled).
온도 0·시드 고정이라 다시 만든 결과는 끊기지 않았을 때와 같은 요청의 결과다."""

from http.client import HTTPException, HTTPResponse
import io
import json
import socket
import threading
import time


class ExtractionCancelled(Exception):
    """관리자가 추출을 멈춤 — 쪽 오류로 삼키지 않고 추출 전체를 끝낸다."""


class Yielded(Exception):
    """학생 질문이 들어와 생성을 끊음(안에서만 씀)."""


class SocketLine:
    """이 PC 포트로 가는 연결 하나(시험용). kill은 다른 실이 불러도 읽기를 바로 깨운다."""

    def __init__(self, port, host='127.0.0.1'):
        self.sock = socket.create_connection((host, port), timeout=20)

    def settimeout(self, seconds):
        self.sock.settimeout(seconds)

    def sendall(self, data):
        self.sock.sendall(data)

    def recv(self, size):
        return self.sock.recv(size)

    def kill(self):
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()


class SshLine:
    """연구실 서버의 127.0.0.1:port로 가는 SSH direct-tcpip 채널 하나(운영 연결과 같은 방식, 채널만 따로)."""

    def __init__(self, transport_of, port):
        self.channel = transport_of().open_channel('direct-tcpip', ('127.0.0.1', port), ('127.0.0.1', 0), timeout=20)

    def settimeout(self, seconds):
        self.channel.settimeout(seconds)

    def sendall(self, data):
        self.channel.sendall(data)

    def recv(self, size):
        return self.channel.recv(size)

    def kill(self):
        self.channel.close()  # paramiko: 닫으면 기다리던 recv가 b''로 바로 돌아온다


def _response(line):
    class Raw(io.RawIOBase):
        def readable(self):
            return True

        def readinto(self, buffer):
            data = line.recv(len(buffer))
            buffer[: len(data)] = data
            return len(data)

    class Holder:
        def makefile(self, *args, **kwargs):
            return io.BufferedReader(Raw(), 65536)

    r = HTTPResponse(Holder())
    r.begin()
    return r


def request(open_line, method, path, body, timeout, on_line=lambda line: None, on_chunk=None):
    """HTTP 요청 하나. on_chunk가 있으면 흘려받기(SSE 'data: ' 줄마다 부름, 참을 돌려주면 끝). 반환: 본문 JSON 또는 None(흘려받기)."""
    line = open_line()
    on_line(line)
    try:
        line.settimeout(timeout)
        data = b'' if body is None else json.dumps(body, ensure_ascii=False).encode('utf-8')
        head = (
            '%s %s HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\nContent-Length: %d\r\nConnection: close\r\n\r\n'
            % (method, path, len(data))
        )
        line.sendall(head.encode() + data)
        r = _response(line)
        if r.status >= 400:
            raise RuntimeError('LLAMA_HTTP_%d:%s' % (r.status, r.read()[:200].decode('utf-8', 'replace')))
        if on_chunk is None:
            return json.loads(r.read())
        while True:
            raw = r.readline()
            if not raw:
                raise ConnectionError('LLAMA_STREAM_ENDED_WITHOUT_FINAL')
            text = raw.decode('utf-8').strip()
            if text.startswith('data: ') and on_chunk(json.loads(text[6:])):
                return None
    finally:
        line.kill()


class YieldingLLM:
    """extractor.run이 부르는 llm(messages, schema, n_predict) → (글, 지표). open_line: 새 연결 하나. busy: 학생 질문(준비 질문 포함)이 처리 중이거나 기다리는가.
    ready: 모델이 준비됐는가. lock: 고르기·작성이 쓰는 잠금(학생 질문과 번갈아)."""

    CONNECTION_RETRIES = 3  # 연결이 끊긴 오류(모델 서버 다시 뜸 등)만 다시 시도. 학생 질문 때문에 비킨 것은 세지 않는다

    def __init__(
        self,
        open_line,
        busy,
        lock,
        ready=lambda: True,
        quiet=2.0,
        poll=0.05,
        report_every=5.0,
        seed=42,
        clock=time.monotonic,
    ):
        self.open_line, self.busy, self.lock, self.ready = open_line, busy, lock, ready
        self.quiet, self.poll, self.report_every, self.seed, self.clock = quiet, poll, report_every, seed, clock
        self.report, self.cancelled = (lambda **k: None), (lambda: False)
        self._seen = None  # 학생 질문(또는 모델 준비 전)을 마지막으로 본 때
        self.stats = {'yields': 0, 'waited_seconds': 0.0, 'connection_retries': 0}

    def bind(self, report, cancelled):
        """report(waiting=…, yields=…, waited=…): 상태가 바뀔 때와 기다리는 동안 report_every초마다. cancelled: 관리자가 멈췄는가."""
        self.report, self.cancelled = report, cancelled
        return self

    def _check(self):
        if self.cancelled():
            raise ExtractionCancelled('CANCELLED')

    def wait_idle(self):
        """질문이 없고 모델이 준비됐으며, 마지막으로 질문을 본 지 quiet초가 지날 때까지. 질문이 없었으면 바로 시작한다."""
        began, shown, waiting = self.clock(), None, False
        while True:
            self._check()
            now = self.clock()
            reason = 'STUDENT' if self.busy() else None if self.ready() else 'MODEL'
            if reason is None:
                if self._seen is None or now - self._seen >= self.quiet:
                    break
            else:
                self._seen, waiting = now, True
                if shown is None or now - shown >= self.report_every:
                    shown = now
                    self.report(
                        waiting=reason,
                        yields=self.stats['yields'],
                        waited=round(self.stats['waited_seconds'] + now - began, 1),
                    )
            time.sleep(self.poll)
        self.stats['waited_seconds'] += self.clock() - began
        if waiting:
            self.report(waiting=None, yields=self.stats['yields'], waited=round(self.stats['waited_seconds'], 1))

    def __call__(self, messages, schema, n_predict):
        broken = 0
        while True:
            self.wait_idle()
            try:
                return self._generate(messages, schema, n_predict)
            except Yielded:
                self._seen = self.clock()
                self.stats['yields'] += 1
                self.report(
                    waiting='STUDENT', yields=self.stats['yields'], waited=round(self.stats['waited_seconds'], 1)
                )
            except (
                OSError,
                EOFError,
                HTTPException,
            ) as error:  # 모델 서버가 잠깐 끊김: 준비를 기다렸다 다시(세 번까지)
                broken += 1
                self.stats['connection_retries'] += 1
                if broken > self.CONNECTION_RETRIES:
                    raise RuntimeError('EXTRACTION_CONNECTION_LOST:' + type(error).__name__) from error

    def _generate(self, messages, schema, n_predict):
        with self.lock:
            if self.busy():
                raise Yielded()
            state = {'line': None, 'stop': None}
            done, guard = threading.Event(), threading.Lock()

            def on_line(line):
                with guard:
                    state['line'] = line
                    if state['stop']:
                        line.kill()

            def watch():
                while not done.wait(self.poll):
                    why = 'CANCEL' if self.cancelled() else 'STUDENT' if self.busy() else None
                    if why:
                        with guard:
                            state['stop'] = why
                            if state['line'] is not None:
                                state['line'].kill()
                        return

            threading.Thread(target=watch, daemon=True, name='extraction-yield').start()
            text, final = [], {}
            try:
                prompt = request(
                    self.open_line,
                    'POST',
                    '/apply-template',
                    {'messages': messages, 'chat_template_kwargs': {'enable_thinking': False}},
                    120,
                    on_line,
                )['prompt']
                body = {
                    'prompt': prompt,
                    'n_predict': n_predict,
                    'temperature': 0,
                    'seed': self.seed,
                    'top_k': 64,
                    'top_p': 0.95,
                    'min_p': 0.0,
                    'repeat_penalty': 1.0,
                    'cache_prompt': False,
                    'id_slot': 0,
                    'stream': True,
                    'json_schema': schema,
                }

                def chunk(c):
                    if c.get('content'):
                        text.append(c['content'])
                    if c.get('stop'):
                        final.update(c)
                    return bool(c.get('stop'))

                request(self.open_line, 'POST', '/completion', body, 900, on_line, chunk)
            except Exception:
                if final:
                    pass  # 다 받은 뒤에 끊긴 것은 버리지 않는다
                elif state['stop'] == 'CANCEL':
                    raise ExtractionCancelled('CANCELLED') from None
                elif state['stop'] == 'STUDENT':
                    raise Yielded() from None
                else:
                    raise
            finally:
                done.set()
        if final.get('stop_type') == 'limit':
            raise ValueError('EXTRACTION_OUTPUT_LIMIT')
        t = final.get('timings') or {}
        return ''.join(text), {
            'prompt_n': t.get('prompt_n'),
            'predicted_n': t.get('predicted_n'),
            'predicted_ms': t.get('predicted_ms'),
        }
