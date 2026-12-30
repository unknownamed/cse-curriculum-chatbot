"""질문을 온 차례대로 한 번에 하나씩 처리한다: 줄 세우기, 시간 상한, 취소, 단계별 시간. 학생이 쓴 글은 기록하지 않는다."""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass, field
import os
import threading
import time
import uuid

CURRENT = ContextVar("curriculum_request_budget", default=None)
TOTAL_SECONDS = 150
MAX_MODEL_CALLS = 12


class RequestStopped(TimeoutError):
    pass


@dataclass
class Budget:
    request_id: str
    seconds: float = TOTAL_SECONDS
    max_calls: int = MAX_MODEL_CALLS
    started: float = field(default_factory=time.monotonic)
    cancelled: threading.Event = field(default_factory=threading.Event)
    done: threading.Event = field(default_factory=threading.Event)
    lock: threading.Lock = field(default_factory=threading.Lock)
    stage: str = "INPUT"
    calls: list = field(default_factory=list)
    result: object = None
    stopped: str | None = None
    finished: float | None = None
    queue_ahead: int = 0
    queued_seconds: float = 0.0
    queue_average: float = 0.0
    queue_oldest_started: float | None = None
    queue_lanes: int = 1
    compute: object = None
    holds_compute: bool = False
    text_sink: object = None  # 작성 중 앞부분을 받는 함수(stream_partial.Sink)
    partial_text: str = ""  # 검사를 통과해 화면에 보낼 수 있는 앞부분
    partial_events: list = field(default_factory=list)  # (요청 시작부터 초, 앞부분)
    partial_stopped: bool = False  # 앞부분 검사에 걸려 더 내지 않음
    visitor: object = None  # 앞부분은 같은 방문자에게만
    grace: float = 0.0  # 상한이 됐을 때 이미 답을 쓰고 있으면 더 기다리는 초(쓰다 만 맞는 답을 버리지 않게)
    writing: bool = False  # 작성 모델의 첫 글자를 받았음

    def limit(self):
        return self.seconds + (self.grace if self.writing else 0.0)

    def remaining(self):
        return max(0.0, self.limit() - (time.monotonic() - self.started))

    def check(self):
        if self.cancelled.is_set():
            self.stopped = "CANCELLED"
            raise RequestStopped("REQUEST_CANCELLED")
        if not self.remaining():
            self.stopped = "TIME_BUDGET"
            raise RequestStopped("REQUEST_TIME_BUDGET")

    def enter(self, stage):
        self.check()
        with self.lock:
            self.stage = stage

    def begin_call(self, stage, model):
        self.check()
        with self.lock:
            if len(self.calls) >= self.max_calls:
                self.stopped = "CALL_BUDGET"
                raise RequestStopped("REQUEST_CALL_BUDGET")
            self.stage = stage
            call = {"stage": stage, "model": model, "status": "RUNNING", "started": time.monotonic()}
            self.calls.append(call)
        if self.holds_compute:
            self.holds_compute = False
            self.compute.release()
        return call

    def finish_call(self, call, metrics=None, error=None):
        if self.compute is not None and not self.holds_compute:
            self.compute.acquire()
            self.holds_compute = True
        with self.lock:
            call.update(
                status="FAILED" if error else "COMPLETED", wall_seconds=round(time.monotonic() - call.pop("started"), 3)
            )
            if metrics:
                for key in (
                    "prompt_tokens",
                    "output_tokens",
                    "done_reason",
                    "content_bytes",
                    "empty_content",
                    "think",
                    "num_predict",
                    "load_seconds",
                    "provider_prompt_seconds",
                    "provider_generation_seconds",
                    "provider_total_seconds",
                    "transport_request_sha256",
                ):
                    call[key] = metrics.get(key)
            if error:
                call["error"] = type(error).__name__

    def estimated_wait(self):
        """Rough seconds until a waiting question gets its turn: questions ahead x recent average, minus what the running one has used."""
        if self.stage != "QUEUED" or not self.queue_average:
            return None
        turns = -(-self.queue_ahead // max(1, self.queue_lanes))
        used = (
            min(self.queue_average, time.monotonic() - self.queue_oldest_started) if self.queue_oldest_started else 0.0
        )
        return round(max(1.0, turns * self.queue_average - used), 1)

    def snapshot(self):
        with self.lock:
            calls = [{k: v for k, v in call.items() if k != "started"} for call in self.calls]
            return {
                "request_id": self.request_id,
                "stage": self.stage,
                "elapsed_seconds": round((self.finished or time.monotonic()) - self.started, 3),
                "budget_seconds": self.limit(),
                "model_call_count": len(calls),
                "model_call_limit": self.max_calls,
                "calls": calls,
                "queue_ahead": self.queue_ahead,
                "queued_seconds": self.queued_seconds,
                "estimated_wait_seconds": self.estimated_wait(),
                "status": self.stopped or ("COMPLETED" if self.done.is_set() else "RUNNING"),
                **self.partial_summary(),
            }

    def partial_summary(self):
        if not self.partial_events and not self.partial_stopped:
            return {}
        out = {
            "partial_first_seconds": self.partial_events[0][0] if self.partial_events else None,
            "partial_releases": len(self.partial_events),
            "partial_stopped": self.partial_stopped,
        }
        if os.environ.get("CURRICULUM_PARTIAL_LOG") == "1":  # 시험 때만: 낸 앞부분 전체(최종 답의 앞부분인지 확인용)
            out["partial_log"] = [list(e) for e in self.partial_events]
        return out


def checkpoint(stage):
    budget = CURRENT.get()
    if budget:
        budget.enter(stage)


def _setting(name, default):
    import os

    value = os.environ.get(name)
    if value is None:
        return default
    number = int(value)
    if number < 0:
        raise ValueError(name)
    return number


class Runtime:
    """Bounded generations in arrival order; a cancelled worker retains its lane until it exits.

    `lanes` questions run at once (default 1). Up to `queue_limit` more wait their turn, first come first served, for
    at most `queue_seconds`; with queue_limit 0 a question that arrives while the lanes are full is refused (the
    behaviour before the queue). A waiting question spends no processing budget: its budget starts with its lane.
    The HTTP response deadline is independent of a provider's socket timeout.
    Late provider replies cannot execute the graph or replace a cancelled answer."""

    def __init__(
        self,
        *,
        seconds=TOTAL_SECONDS,
        max_calls=MAX_MODEL_CALLS,
        lanes=None,
        queue_limit=None,
        queue_seconds=None,
        grace=0.0,
    ):
        self.seconds, self.max_calls, self.grace = seconds, max_calls, grace
        self.lanes = _setting('CURRICULUM_QUERY_LANES', 1) if lanes is None else lanes
        self.queue_limit = _setting('CURRICULUM_QUERY_QUEUE_LIMIT', 0) if queue_limit is None else queue_limit
        self.queue_seconds = _setting('CURRICULUM_QUERY_QUEUE_SECONDS', 60) if queue_seconds is None else queue_seconds
        if self.lanes < 1:
            raise ValueError('CURRICULUM_QUERY_LANES')
        self.lock = threading.Lock()
        self.turn = threading.Condition(self.lock)
        self.requests = {}
        self.running = 0
        self.waiting = []
        self.counters = {
            'started': 0,
            'queued': 0,
            'refused': 0,
            'queue_timeout': 0,
            'cancelled_while_queued': 0,
            'longest_queue_seconds': 0.0,
        }
        self.active = []  # budgets that hold a lane now
        self.recent = []  # processing seconds of the last finished questions (for the wait estimate)
        # With more than one lane, only model calls overlap; all other work holds this lock (see Budget.begin_call).
        self.compute = threading.Lock() if self.lanes > 1 else None
        self._active = None

    def _renumber(self):
        # What a waiting question is told: how many are ahead and roughly when its turn comes (recent average).
        average = sum(self.recent) / len(self.recent) if self.recent else 10.0
        oldest = min((b.started for b in self.active), default=None)
        for index, budget in enumerate(self.waiting):
            budget.queue_ahead = index + self.running
            budget.queue_average = average
            budget.queue_oldest_started = oldest
            budget.queue_lanes = self.lanes

    def capacity(self):
        with self.lock:
            return {
                'lanes': self.lanes,
                'queue_limit': self.queue_limit,
                'queue_seconds': self.queue_seconds,
                'running': self.running,
                'waiting': len(self.waiting),
                **self.counters,
            }

    def start(self, request_id, function):
        request_id = request_id or str(uuid.uuid4())
        try:
            if str(uuid.UUID(request_id)) != request_id:
                raise ValueError("REQUEST_ID must be a canonical UUID")
        except (ValueError, TypeError, AttributeError) as error:
            raise ValueError("REQUEST_ID must be a canonical UUID") from error
        with self.lock:
            if request_id in self.requests:
                raise ValueError("REQUEST_ID already used")
            budget = Budget(request_id, self.seconds, self.max_calls, grace=self.grace)
            budget.compute = self.compute
            if self.running >= self.lanes or self.waiting:
                if len(self.waiting) >= self.queue_limit:
                    self.counters['refused'] += 1
                    return None
                budget.stage = "QUEUED"
                self.requests[request_id] = budget
                self.waiting.append(budget)
                self.counters['queued'] += 1
                self._renumber()
                entered = time.monotonic()
                while self.waiting[0] is not budget or self.running >= self.lanes:
                    left = self.queue_seconds - (time.monotonic() - entered)
                    if budget.cancelled.is_set() or left <= 0:
                        self.waiting.remove(budget)
                        self._renumber()
                        self.turn.notify_all()
                        budget.queued_seconds = round(time.monotonic() - entered, 3)
                        budget.finished = time.monotonic()
                        if not budget.cancelled.is_set():
                            # Waited too long: refused like a full line; the id stays used.
                            budget.stopped = "QUEUE_TIMEOUT"
                            budget.done.set()
                            self.counters['queue_timeout'] += 1
                            return None
                        budget.stopped = "CANCELLED"
                        budget.done.set()
                        self.counters['cancelled_while_queued'] += 1
                        return budget
                    self.turn.wait(min(left, 0.2))
                self.waiting.pop(0)
                budget.queued_seconds = round(time.monotonic() - entered, 3)
                self.counters['longest_queue_seconds'] = max(
                    self.counters['longest_queue_seconds'], budget.queued_seconds
                )
                # The processing budget starts with the lane, not with the wait.
                budget.started = time.monotonic()
                budget.stage = "INPUT"
                budget.queue_ahead = 0
            else:
                self.requests[request_id] = budget
            self.running += 1
            self.active.append(budget)
            self.counters['started'] += 1
            self._renumber()
            self._active = budget
            # Retain only bounded, metadata-only completed records.
            for old_id in list(self.requests):
                if len(self.requests) <= 100:
                    break
                if self.requests[old_id].done.is_set():
                    del self.requests[old_id]

        def run():
            token = CURRENT.set(budget)
            if budget.compute is not None:
                budget.compute.acquire()
                budget.holds_compute = True
            try:
                budget.result = function()
                budget.check()
            except RequestStopped:
                pass
            except Exception as error:
                budget.result = error
            finally:
                if budget.stopped:
                    budget.result = None
                if budget.holds_compute:
                    budget.holds_compute = False
                    budget.compute.release()
                CURRENT.reset(token)
                budget.finished = time.monotonic()
                # Readiness becomes true only after the owned worker released its slot.
                with self.lock:
                    self.running -= 1
                    if budget in self.active:
                        self.active.remove(budget)
                    if not budget.stopped:
                        self.recent = (self.recent + [budget.finished - budget.started])[-20:]
                    if self._active is budget:
                        self._active = None
                    budget.done.set()
                    self._renumber()
                    self.turn.notify_all()

        threading.Thread(target=run, daemon=True, name="curriculum-query").start()
        return budget

    def ready(self):
        """Whether a new question would be accepted now (a free lane, or room in the waiting line)."""
        with self.lock:
            if self.running < self.lanes and not self.waiting:
                return True
            return len(self.waiting) < self.queue_limit

    def find(self, request_id):
        with self.lock:
            return self.requests.get(request_id)

    def wait(self, budget):
        while not budget.done.wait(min(0.1, budget.remaining())):
            if budget.cancelled.is_set() or not budget.remaining():
                budget.stopped = "CANCELLED" if budget.cancelled.is_set() else "TIME_BUDGET"
                return None
        if budget.stopped:
            return None
        result = budget.result
        budget.result = None  # registry retains public timing metadata only
        return result
