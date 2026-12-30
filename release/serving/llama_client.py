"""모델 연결: 고르기와 작성을 같은 Qwen llama-server 하나로 보낸다.


고르기(Selector): 지시문(system) 앞부분 상태를 한 번 저장(/slots save)해 두고 요청마다 복원한 뒤,
  출력 형식(json_schema)에서 서버가 만든 GBNF를 코드 울타리(```json … ```) 허용·공백 한 칸 문법으로 감싸 흘려받는다.
  같은 글자 8번 연속(숫자는 20번, 입력에 그대로 있는 연속은 제외)이 나오면 끊고 반복 억제(DRY)를 켜 한 번 다시 생성한다.
  입력 + 생성 한도가 서버 문맥을 넘으면 보내기 전에 ContextExceeded(답은 정해 둔 안내 — 자르지 않음).
작성(Writer): /apply-template(생각 끔) → /completion(온도 0·시드 42, 출력 형식 → json_schema, 프롬프트 캐시 끔)을 흘려받는다.
  입력 16,384토큰 이상이면 거절(개발과 같이 서버가 센 입력 토큰으로).
시간 예산: 요청 실행기(request_runtime)의 Budget이 있으면 흘려받는 동안 남은 시간을 넘기지 않고, 다 되면 연결을 끊는다(서버 생성도 멈춤)."""

from hashlib import sha256
import io
import json
import re
import socket
import threading
import time

SELECT, WRITE = 'SEMANTIC_QUERY', 'ANSWER_COMPOSITION'
WRITER_LABEL = (
    'gemma4:12b-it-qat'  # 패키지가 작성 요청에 붙이는 모델 이름(서비스 코드 그대로). 실제로는 같은 Qwen 서버가 쓴다
)
WRITER_CONTEXT = 16384
WRITER_SAMPLER = {
    'top_k': 64,
    'top_p': 0.95,
    'min_p': 0.0,
    'repeat_penalty': 1.0,
}  # 온도 0이라 결과에 영향 없음, 개발과 같은 본문을 위해 그대로
STOPS = {'eos': 'stop', 'word': 'stop', 'stop': 'stop', 'limit': 'length'}
SELECTOR_OPTIONS = {
    'temperature',
    'seed',
    'presence_penalty',
    'top_k',
    'top_p',
    'repeat_penalty',
    'num_predict',
    'num_ctx',
}
WRITER_OPTIONS = {'num_ctx', 'num_predict', 'temperature', 'seed', 'presence_penalty'}
# 퇴화 감지: 숫자가 아닌 같은 글자 8번 연속, 같은 숫자 20번 연속(Cypher 정수는 19자리가 한계라 20번은 정상 값이 될 수 없음)
RUN = re.compile(r'([^\s0-9])\1{7,}|([0-9])\2{19,}')
DRY_RETRY = {'dry_multiplier': 0.8, 'dry_base': 1.75, 'dry_allowed_length': 2, 'dry_penalty_last_n': 128}


class ContextExceeded(ValueError):
    """고르기 입력이 서버 문맥에 들어가지 않음(대화가 너무 길거나 붙여 넣은 글이 너무 김). 서비스는 정해 둔 안내로 답한다."""


class Degenerated(RuntimeError):
    pass


def fenced(gbnf):
    """서버가 json_schema에서 만든 GBNF의 root를 울타리 허용으로 감싸고 공백 규칙을 한 칸(' ')만으로 좁힌다."""
    out = [
        (
            ('root0 ::=' + l[len('root ::=') :])
            if l.startswith('root ::=')
            else ('space ::= | " "' if l.startswith('space ::=') else l)
        )
        for l in gbnf.splitlines()
    ]
    if sum(l.startswith('space ::=') for l in out) != 1:
        raise ValueError('GBNF space rule not found')
    if sum(l.startswith('root0 ::=') for l in out) != 1:
        raise ValueError('GBNF root rule not found')
    return 'root ::= root0 | "```" "json"? "\\n" root0 "\\n"? "```"\n' + '\n'.join(out) + '\n'


def strip_fence(text):
    t = text.strip()
    if t.startswith('```'):
        t = t.split('\n', 1)[1] if '\n' in t else ''
        t = t.rstrip()
        if t.endswith('```'):
            t = t[:-3]
    return t.strip()


def degenerate(joined, prompt):
    """같은 글자 연속 가운데 입력에 그대로 있는 것은 옮겨 쓴 것이라 퇴화가 아니다."""
    return any(m.group(0) not in prompt for m in RUN.finditer(joined))


def common_prefix(a, b):
    k = 0
    while k < min(len(a), len(b)) and a[k] == b[k]:
        k += 1
    return a[:k]


class Server:
    """llama-server 하나와의 HTTP. connect는 (method, path, body bytes, timeout)을 받아 http.client.HTTPResponse 비슷한 것을 돌려주는 함수
    (운영: SSH direct-tcpip 채널, 시험: 127.0.0.1 포트). 응답을 다 읽거나 끊으면 close."""

    def __init__(self, connect):
        self.connect = connect

    def call(self, method, path, body=None, timeout=900):
        data = None if body is None else json.dumps(body, ensure_ascii=False).encode('utf-8')
        response = self.connect(method, path, data, timeout)
        try:
            out = response.read()
            if response.status >= 400:
                raise RuntimeError('LLAMA_HTTP_%d:%s' % (response.status, out[:200].decode('utf-8', 'replace')))
            return json.loads(out)
        finally:
            response.close()

    def stream(self, body, budget=None, stop_when=None, on_text=None, on_first=None):
        """/completion 흘려받기. 반환 (마지막 조각 + 이어 붙인 content, 끊었는지). budget이 다 되면 RequestStopped(연결을 닫아 서버 생성도 멈춤).
        stop_when(이어 붙인 최근 글)이 참이면 끊고 (지금까지 글, True)."""
        data = json.dumps(dict(body, stream=True), ensure_ascii=False).encode('utf-8')
        began = time.monotonic()
        timeout = max(0.5, budget.remaining()) if budget else 1800
        try:
            response = self.connect('POST', '/completion', data, timeout)
        except (socket.timeout, TimeoutError):
            if budget:
                budget.check()
            raise
        text, pieces, final = [], 0, None
        try:
            if response.status != 200:
                raise RuntimeError('LLAMA_HTTP_%d' % response.status)
            while True:
                if budget:
                    budget.check()
                try:
                    raw = response.readline()
                except (socket.timeout, TimeoutError):
                    if budget:
                        budget.check()
                    raise
                if not raw:
                    break
                line = raw.decode('utf-8').strip()
                if not line.startswith('data: '):
                    continue
                chunk = json.loads(line[6:])
                text.append(chunk.get('content', ''))
                pieces += 1
                if on_first is not None and chunk.get('content'):  # 첫 글자를 받음(작성이 시작됨)
                    on_first()
                    on_first = None
                if on_text is not None and chunk.get('content'):  # 받은 글을 넘기기만 함(요청 본문은 그대로)
                    on_text(''.join(text))
                if chunk.get('stop'):
                    final = chunk
                    break
                if stop_when is not None and stop_when(''.join(text[-40:])):
                    return {
                        'content': ''.join(text),
                        'aborted_after_tokens': pieces,
                        'seconds': time.monotonic() - began,
                    }, True
        finally:
            response.close()
        if final is None:
            raise RuntimeError('LLAMA_STREAM_ENDED_WITHOUT_FINAL')
        return dict(final, content=''.join(text)), False


class SlotLock:
    """모델 서버의 자리(슬롯 0) 하나를 번갈아 쓰는 잠금. 잡을 때마다 번호가 오르므로, 미리 불러 둔 앞부분 상태가
    그대로인지(그 뒤로 아무도 자리를 쓰지 않았는지)를 번호로 안다. PDF 추출처럼 다른 연결로 자리를 쓰는 쪽도 이 잠금을 잡는다."""

    def __init__(self):
        self._lock, self.turn, self.on_idle = threading.Lock(), 0, None

    def acquire(self, blocking=True, timeout=-1):
        ok = self._lock.acquire(blocking, timeout)
        if ok:
            self.turn += 1
        return ok

    def release(self):
        self._lock.release()

    def locked(self):
        return self._lock.locked()

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc):
        self.release()


class Selector:
    """고르기 제공자: 패키지의 고르기 요청(Ollama /api/chat 꼴 wire) → 같은 llama-server.
    current_budget: 지금 요청의 시간 예산을 돌려주는 함수(없으면 None). context_tokens: 서버 문맥(65536)."""

    def __init__(
        self, server, *, model, current_budget=lambda: None, context_tokens=65536, check_context=True, on_event=None
    ):
        self.server, self.model, self.current_budget = server, model, current_budget
        self.context_tokens, self.check_context = context_tokens, check_context
        self.on_event = on_event or (lambda event: None)
        self.lock = SlotLock()
        self.lock.on_idle = self.restore_ahead
        self.last, self.ahead = None, None  # 마지막에 쓴 앞부분 상태, 미리 불러 둔 것(잠금 번호, 파일)
        self.states = {}  # 지시문 키 → {'file', 'prefix', 'n_saved'}
        self.grammars = {}  # json_schema(정렬 JSON) → 서버가 만든 GBNF
        self.proof = {
            'requests': 0,
            'restored': 0,
            'full_prompt': 0,
            'prefix_saves': [],
            'fence': {'울타리': 0, '울타리 없음': 0},
            'degenerate_events': [],
            'context_refusals': 0,
        }

    def reset(self):
        """서버가 새로 떴을 때: 저장해 둔 앞부분 상태·문법을 버린다(다음 요청이 다시 만든다)."""
        with self.lock:
            self.states.clear()
            self.grammars.clear()
            self.last = self.ahead = None

    def render(self, messages, kwargs):
        return self.server.call('POST', '/apply-template', {'messages': messages, 'chat_template_kwargs': kwargs})[
            'prompt'
        ]

    def prefix_state(self, system, kwargs):
        key = sha256(json.dumps([system, kwargs], ensure_ascii=False).encode('utf-8')).hexdigest()[:16]
        state = self.states.get(key)
        if state is None:
            prefix = common_prefix(
                self.render([system, {'role': 'user', 'content': 'A'}], kwargs),
                self.render([system, {'role': 'user', 'content': 'B'}], kwargs),
            )
            made = self.server.call(
                'POST',
                '/completion',
                {'prompt': prefix, 'n_predict': 0, 'cache_prompt': False, 'id_slot': 0, 'temperature': 0},
            )
            name = 'menu_%s.bin' % key
            saved = self.server.call('POST', '/slots/0?action=save', {'filename': name})
            state = self.states[key] = {'file': name, 'prefix': prefix, 'n_saved': saved.get('n_saved')}
            self.proof['prefix_saves'].append(
                {
                    'key': key,
                    'prefix_chars': len(prefix),
                    'n_saved': saved.get('n_saved'),
                    'prefix_tokens_processed': (made.get('timings') or {}).get('prompt_n'),
                }
            )
        return state

    def restore(self, state):
        back = self.server.call('POST', '/slots/0?action=restore', {'filename': state['file']})
        return back.get('n_restored') == state.get('n_saved')

    def restore_ahead(self, turn):
        """답을 다 쓴 뒤 쉬는 동안 다음 질문이 쓸 앞부분 상태를 미리 불러 둔다(질문마다 약 0.6초). 같은 파일을 같은 자리에
        불러 오는 때만 앞당기므로 서버가 하는 계산과 답은 같다. 그 사이 다른 요청이 자리를 잡았으면 하지 않는다."""
        with self.lock:
            state = self.last
            if self.lock.turn != turn + 1 or not state or state not in self.states.values():
                return
            try:
                if self.restore(state):
                    self.ahead = (self.lock.turn, state['file'])
            except Exception:  # 못 불러 두면 다음 질문이 전처럼 스스로 불러 온다
                self.ahead = None

    def __call__(self, wire, *, model, profile, stage):
        request = json.loads(wire)
        if (
            stage != SELECT
            or model != self.model
            or request.get('model') != model
            or request.get('think') is not False
            or request.get('truncate') is not False
        ):
            raise ValueError('Unexpected model, stage, or request options')
        result = self.chat(request)
        metrics = {k: v for k, v in result.items() if k.endswith(('_duration', '_count')) or k == 'done_reason'}
        return {'message': {'content': result['message']['content']}}, metrics

    def chat(self, request):
        began = time.perf_counter()
        with self.lock:
            msgs = [{'role': m['role'], 'content': m['content']} for m in request['messages']]
            kwargs = {'enable_thinking': request.get('think') is not False}
            prompt = self.render(msgs, kwargs)
            system = [m for m in msgs if m['role'] == 'system']
            state = self.prefix_state(system[0], kwargs) if system else None
            o = request.get('options') or {}
            unknown = sorted(set(o) - SELECTOR_OPTIONS)
            if unknown:
                raise ValueError('LLAMA_OPTION_NOT_FORWARDED:' + ','.join(unknown))
            n_predict = o.get('num_predict', -1)
            if self.check_context:
                self.ensure_fits(prompt, n_predict)
            self.learn_grammar(request.get('format'), o)
            restored = bool(state and prompt.startswith(state['prefix']))
            ahead, self.ahead, self.last = self.ahead, None, state
            early = restored and ahead == (self.lock.turn - 1, state['file'])
            self.proof['restored_ahead'] = self.proof.get('restored_ahead', 0) + bool(early)
            if restored and not early and not self.restore(state):
                restored = False
                self.proof.setdefault('restore_mismatch', 0)
                self.proof['restore_mismatch'] += 1
            body = {
                'prompt': prompt,
                'n_predict': n_predict,
                'temperature': o.get('temperature', 0),
                'cache_prompt': restored,
                'id_slot': 0,
            }
            for key in ('seed', 'presence_penalty', 'top_k', 'top_p', 'repeat_penalty'):
                if key in o:
                    body[key] = o[key]
            body.setdefault('repeat_penalty', 1.0)
            body.setdefault('presence_penalty', 0.0)
            body['frequency_penalty'] = 0.0
            fmt = request.get('format')
            if isinstance(fmt, dict):
                body['json_schema'] = fmt
            if isinstance(fmt, dict) and 'route' in (fmt.get('properties') or {}):
                matching = state if state and prompt.startswith(state['prefix']) else None
                out = self.fenced_completion(body, matching)
            else:
                out = self.server.call('POST', '/completion', body)
            self.proof['requests'] += 1
            self.proof['restored' if restored else 'full_prompt'] += 1
        t = out.get('timings') or {}
        evaluated = out.get('tokens_evaluated') or 0
        return {
            'model': request['model'],
            'message': {'role': 'assistant', 'content': out.get('content', '')},
            'done': True,
            'done_reason': 'length' if out.get('stop_type') == 'limit' else 'stop',
            'prompt_eval_count': t.get('prompt_n'),
            'prompt_eval_cached_count': max(0, evaluated - (t.get('prompt_n') or 0)),
            'eval_count': t.get('predicted_n'),
            'prompt_eval_duration': int((t.get('prompt_ms') or 0) * 1e6),
            'eval_duration': int((t.get('predicted_ms') or 0) * 1e6),
            'total_duration': int((time.perf_counter() - began) * 1e9),
            'load_duration': 0,
        }

    def learn_grammar(self, fmt, options):
        """처음 보는 출력 형식의 문법을 짧은 글로 받아 둔다. 문법은 형식만으로 정해지므로 질문 글로 받은 것과 같고, 질문을 두 번 읽지 않는다(두꺼운 책은 질문마다 형식이 달라 매번 약 4초)."""
        if not isinstance(fmt, dict) or 'route' not in (fmt.get('properties') or {}):
            return
        key = json.dumps(fmt, sort_keys=True, ensure_ascii=False)
        if key in self.grammars:
            self.grammars[key] = self.grammars.pop(key)  # 최근에 쓴 것을 뒤로
            return
        probe = self.server.call(
            'POST',
            '/completion',
            {'prompt': '가', 'n_predict': 1, 'temperature': 0, 'cache_prompt': False, 'id_slot': 0, 'json_schema': fmt},
        )
        self.grammars[key] = probe['generation_settings']['grammar']
        self.ahead = None  # 자리를 썼으므로 미리 불러 둔 상태는 못 쓴다
        while len(self.grammars) > 60:
            del self.grammars[next(iter(self.grammars))]

    def ensure_fits(self, prompt, n_predict):
        """입력 토큰 + 생성 한도가 서버 문맥을 넘으면 보내지 않는다. 토큰은 바이트보다 많을 수 없으므로 바이트로 충분히 작으면 세지 않는다."""
        room = self.context_tokens - (n_predict if n_predict and n_predict > 0 else 0)
        if len(prompt.encode('utf-8')) <= room:
            return
        tokens = len(
            self.server.call('POST', '/tokenize', {'content': prompt, 'add_special': True, 'parse_special': True})[
                'tokens'
            ]
        )
        if tokens > room:
            self.proof['context_refusals'] += 1
            raise ContextExceeded('SELECTOR_INPUT_EXCEEDS_CONTEXT:%d>%d' % (tokens, room))

    def fenced_completion(self, data, state):
        """울타리 허용 문법으로 흘려받기 + 퇴화 안전망."""

        def restore():
            if state and not self.restore(state):
                raise ValueError('P228: prefix restore mismatch')

        key = json.dumps(data['json_schema'], sort_keys=True, ensure_ascii=False)
        if key not in self.grammars:  # 문법만 받고(n_predict 1), 본 생성 전에 다시 복원
            probe = self.server.call('POST', '/completion', dict(data, n_predict=1, cache_prompt=bool(state)))
            self.grammars[key] = probe['generation_settings']['grammar']
            restore()
        body = {k: v for k, v in data.items() if k != 'json_schema'}
        body['grammar'] = fenced(self.grammars[key])
        body['cache_prompt'] = bool(state)
        prompt = str(body.get('prompt') or '')
        budget = self.current_budget()
        out, broke = self.server.stream(body, budget, lambda recent: degenerate(recent, prompt))
        if not broke:
            self.proof['fence']['울타리' if out['content'].lstrip().startswith('```') else '울타리 없음'] += 1
            return dict(out, content=strip_fence(out['content']))
        first = out
        restore()
        second, again = self.server.stream(dict(body, **DRY_RETRY), budget, lambda recent: degenerate(recent, prompt))
        if not again:
            second = dict(second, content=strip_fence(second['content']))
        t = (
            dict(second.get('timings') or {})
            if not again
            else {
                'prompt_n': 0,
                'prompt_ms': 0,
                'predicted_n': second['aborted_after_tokens'],
                'predicted_ms': second['seconds'] * 1000,
            }
        )
        t['predicted_n'] = (t.get('predicted_n') or 0) + first['aborted_after_tokens']
        t['predicted_ms'] = (t.get('predicted_ms') or 0) + first['seconds'] * 1000
        event = {
            '사건': '울타리 허용 생성 퇴화 → 반복 억제(DRY)로 다시 생성' + (' — 다시도 퇴화' if again else ''),
            '첫 생성 끊은 토큰': first['aborted_after_tokens'],
            '첫 생성 끝': first['content'][-60:],
            '첫 생성 초': round(first['seconds'], 2),
        }
        self.proof['degenerate_events'].append(event)
        self.on_event(event)
        if again:
            return {
                'content': second['content'],
                'timings': t,
                'tokens_evaluated': 0,
                'stop_type': 'limit',
                'generation_settings': {},
            }
        return dict(second, timings=t)


class Writer:
    """작성 제공자: 패키지의 작성 요청 → 같은 llama-server. 슬롯 0을 고르기와 같이 쓰므로 Selector와 같은 잠금(lock)을 넘겨받는다."""

    def __init__(self, server, *, lock, current_budget=lambda: None, device='gpu', lease='operating'):
        self.server, self.lock, self.current_budget = server, lock, current_budget
        self.device, self.lease = device, lease
        self.backend = 'llama_qwen_single_operating_schema1'

    def __call__(self, wire, *, model, profile, stage):
        request = json.loads(wire)
        options = request['options']
        if (
            stage != WRITE
            or model != WRITER_LABEL
            or request.get('model') != WRITER_LABEL
            or request.get('think') is not False
            or request.get('truncate') is not False
            or request.get('stream') is not False
            or options.get('num_ctx') != WRITER_CONTEXT
            or set(options) - WRITER_OPTIONS
        ):
            raise ValueError('The writer request differs from the fixed writer contract')
        schema = request.get('format')
        if schema == 'json':
            schema = {'type': 'object'}
        if schema is not None and not isinstance(schema, dict):
            raise ValueError('Unsupported writer output format')
        with self.lock:
            reply, metrics = self.complete(request['messages'], options, schema)
            turn = getattr(self.lock, 'turn', None)
        if getattr(self.lock, 'on_idle', None):
            threading.Thread(target=self.lock.on_idle, args=(turn,), daemon=True).start()
        if schema is not None:
            metrics['output_schema_sha256'] = sha256(json.dumps(schema, sort_keys=True).encode()).hexdigest()
        return reply, metrics

    def complete(self, messages, options, schema):
        started = time.monotonic()
        prompt = self.server.call(
            'POST', '/apply-template', {'messages': messages, 'chat_template_kwargs': {'enable_thinking': False}}
        )['prompt']
        template_seconds = time.monotonic() - started
        limit = options.get('num_predict', -1)
        body = {
            **WRITER_SAMPLER,
            'prompt': prompt,
            'id_slot': 0,
            'cache_prompt': False,
            'stream': False,
            'n_predict': limit if limit and limit > 0 else -1,
            'temperature': options['temperature'],
            'seed': options['seed'],
            'presence_penalty': options['presence_penalty'],
        }
        if schema is not None:
            body['json_schema'] = schema
        started = time.monotonic()
        budget = self.current_budget()
        completion, _ = self.server.stream(
            body,
            budget,
            on_text=(
                getattr(budget, 'text_sink', None)
                if schema is None or getattr(getattr(budget, 'text_sink', None), 'extract', None)
                else None
            ),
            on_first=(lambda: setattr(budget, 'writing', True)) if budget is not None else None,
        )
        generation_seconds = time.monotonic() - started
        timing = completion['timings']
        evaluated = int(completion['tokens_evaluated'])
        if evaluated >= WRITER_CONTEXT:
            raise ValueError('The input alone fills the fixed 16K context')
        content = completion['content']
        if not isinstance(content, str) or completion['stop_type'] not in STOPS:
            raise ValueError('Standalone writer returned no authoritative token completion status')
        metrics = {
            'done_reason': STOPS[completion['stop_type']],
            'prompt_eval_count': timing['prompt_n'],
            'eval_count': timing['predicted_n'],
            'rendered_input_tokens': evaluated,
            'rendered_prompt_sha256': sha256(prompt.encode()).hexdigest(),
            'prompt_eval_duration': round(timing['prompt_ms'] * 1_000_000),
            'eval_duration': round(timing['predicted_ms'] * 1_000_000),
            'backend': self.backend,
            'cache_prompt': False,
            'device': self.device,
            'lease_sha256': self.lease,
            'restored_prefix_tokens': 0,
            'template_tokenize_seconds': template_seconds,
            'prefix_prepare_seconds': 0,
            'slot_restore_seconds': 0,
            'completion_seconds': generation_seconds,
            'n_predict_sent': body['n_predict'],
            'beyond_writer_context': evaluated + timing['predicted_n'] > WRITER_CONTEXT,
        }
        return {'message': {'content': content}}, metrics


def local_connect(port, host='127.0.0.1'):
    """시험용: 이 PC의 포트(개발 서버 중계 등)로 가는 connect 함수."""
    import http.client

    def connect(method, path, data, timeout):
        conn = http.client.HTTPConnection(host, port, timeout=timeout)
        conn.request(method, path, body=data, headers={'Content-Type': 'application/json'} if data is not None else {})
        response = conn.getresponse()
        original = response.close
        response.close = lambda: (original(), conn.close())
        return response

    return connect


def ssh_connect(transport_of, port):
    """운영: 연구실 서버의 127.0.0.1:port로 SSH direct-tcpip 채널을 열어 HTTP 요청 하나를 보낸다. transport_of는 살아 있는 paramiko Transport."""
    from http.client import HTTPResponse

    def connect(method, path, data, timeout):
        channel = transport_of().open_channel('direct-tcpip', ('127.0.0.1', port), ('127.0.0.1', 0), timeout=20)
        channel.settimeout(timeout)
        body = data or b''
        head = (
            '%s %s HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\nContent-Length: %d\r\nConnection: close\r\n\r\n'
            % (method, path, len(body))
        )
        channel.sendall(head.encode() + body)

        class Raw(io.RawIOBase):
            # paramiko의 채널 파일에는 peek이 없어 http.client가 청크 응답(흘려받기)을 줄 단위로 못 읽는다 → 표준 버퍼 리더로 감쌈
            def readable(self):
                return True

            def readinto(self, buffer):
                data = channel.recv(len(buffer))
                buffer[: len(data)] = data
                return len(data)

        class Socket:
            def makefile(self, *args, **kwargs):
                return io.BufferedReader(Raw(), 65536)

        response = HTTPResponse(Socket())
        response.begin()
        original = response.close
        response.close = lambda: (original(), channel.close())
        return response

    return connect
