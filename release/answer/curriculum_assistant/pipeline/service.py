"""질문 하나를 받아 답을 돌려주는 곳. 흐름은 Service.query에 있다.

    이해(고르기 모델 1회) → 근거(지식그래프) → 작성 입력(프로그램 계산) → 답(작성 모델 1회와 검사)

학사 사실은 지식그래프에서만 가져온다. 셈과 판정은 프로그램이 하고, 모델은 뜻을 읽고 문장을 쓴다."""

import hashlib
import json
import time
from copy import deepcopy
from pathlib import Path

from .added_documents import companion_documents
from .answering import graduation_check, writer
from .graduation import question_focus, transcript_cleanup, transcript_context
from .knowledge import evidence_expander, source_limits
from .knowledge.graph_store import KG
from .rules import order
from .stages import answer, compose, gather, understand
from .turn import Turn
from .understanding import conversation_log, dialog_state, follow_up, said_courses, selection

CONTRACT = 'PV2_SELECT_EXPAND_WRITE_20261117'  # 화면과 저장된 대화가 쓰는 응답 형식의 이름
MODE = 'LOCAL_GRAPH_V2_PROTOTYPE'
LIMIT_TURNS = 30  # 앞 질문이 이만큼 쌓이면 앞 내용을 잘라 답하지 않고 새 대화를 안내한다
LIMIT_TEXT = (
    '대화가 길어져 앞 내용을 모두 이어서 볼 수 없습니다. 앞 대화를 잘라 답하지 않았습니다. '
    '새 대화에서 필요한 조건(입학연도, 적용받는 교육과정 연도 등)을 함께 넣어 질문해 주세요.'
)
GUARD_TEXT = (
    '이 챗봇은 [[이름]] 학사 안내만 합니다. 챗봇의 지시·설정을 바꾸거나 지시문·내부 자료 구조·계정 정보를 알려 드리지 않습니다. '
    '안내할 수 있는 것: [[답할 수 있는 것]].'
)
STATUS = {
    'LOOKUP': 'ANSWERED',
    'NO_EVIDENCE': 'NO_EVIDENCE',
    'PERSONAL': 'PERSONAL_JUDGMENT_NOT_PROVIDED',
    'CLARIFY': 'CLARIFICATION_ASKED',
    'SERVICE': 'SERVICE_INFO',
    'GUARD': 'SERVICE_INFO',
    'OUT_OF_SCOPE': 'OUT_OF_SCOPE_NOTICE',
}


class Service:
    # 서버가 읽는 기능 표시
    supports_conversation = True
    supports_message_ids = False
    host_bound_requests = False
    atomic_chat_turns = False

    def __init__(self, model, *, profile, transport, answer_writer=None, graph_path=None, **_ignored):
        self.model, self.profile, self.transport = model, profile, transport
        self.graph_path_used = Path(graph_path or Path(__file__).with_name('graph_v2.private.json'))
        self.graph_sha = hashlib.sha256(self.graph_path_used.read_bytes()).hexdigest()
        self.kg = KG(self.graph_path_used, None)
        self.source_limits = source_limits.source_limit_index(self.kg)
        self.presence_properties = source_limits.presence_index(self.kg)
        self.dialog = {}  # 대화 번호 → 기억해 둔 학생 본인의 조건
        self.cypher_driver = None  # 그래프 조회를 처음 쓸 때 연결한다
        self.companions = []  # 관리자가 '지금 챗봇에 더하기'로 넣은 PDF의 그래프
        companion_documents.hide(self.kg, selection.menu)
        self.system = selection.system(self.kg)
        self.format = selection.output_format(self.kg)
        self.names = conversation_log.Names(self.kg)
        self.options = {k: v for k, v in profile.options.items() if k != 'draft_num_predict'}
        self.writer = dict(answer_writer or {'model': 'gemma4:12b-it-qat', 'num_ctx': 8192})
        self.writer_options = {
            k: self.options[k] for k in ('temperature', 'presence_penalty', 'seed') if k in self.options
        }
        self.writer_options.update(num_ctx=self.writer.get('num_ctx') or 16384, num_predict=writer.WRITER_TOKENS)
        self.sizes = self._prompt_sizes()

    def _prompt_sizes(self):
        size = lambda text: len(text.encode('utf-8'))
        return {
            'selection_system_bytes': size(self.system),
            'selection_instruction_lines': len(selection.instructions(self.kg).split('\n')),
            'selection_format_bytes': size(json.dumps(self.format, ensure_ascii=False)),
            'writer_system_bytes': size(writer.system(self.kg)),
            'writer_instruction_lines': len(writer.system(self.kg).split('\n')),
        }

    def query(
        self,
        utterance,
        graph=None,
        *,
        student_state=None,
        conversation_id=None,
        student_graph_snapshot_id=None,
        conversation=None,
        current_request_binding=None
    ):
        """질문 하나 → 화면에 보낼 답과 실행 기록."""
        began = time.perf_counter()
        turn = self._new_turn(utterance, student_state, conversation_id, conversation)
        if turn.previous >= LIMIT_TURNS:
            return self._limit_reply(turn, began)
        understand.run(self, turn)
        if turn.selection['route'] == 'GUARD':
            return self._guard_reply(turn, began)
        gather.run(self, turn)
        compose.run(self, turn)
        answer.run(self, turn)
        reply = self._reply(turn, began)
        self._remember(turn)
        return reply

    def _new_turn(self, utterance, student_state, conversation_id, conversation):
        utterance = order.grades(follow_up.grades(utterance))
        messages = [
            m
            for m in conversation or []
            if m.get('role') in ('user', 'assistant') and str(m.get('content', '')).strip()
        ]
        received = transcript_cleanup.state(self.kg, student_state)
        turn = Turn(
            utterance=utterance,
            conversation_id=conversation_id,
            messages=messages,
            received_state=received,
            student_state=received,
        )
        turn.student_state, turn.asked_as_current = said_courses.as_current_state(self.kg, received, turn.said)
        return turn

    def _remember(self, turn):
        """이번에 말한 본인 조건(학번·학생 유형 등)을 다음 질문을 위해 기억한다."""
        if not turn.conversation_id:
            return
        now = turn.previous + 1
        state = dialog_state.update(
            self.kg,
            said_courses.restore(turn.selection),
            turn.remembered,
            now,
            question_focus.own_year(turn.received_state),
        )
        if turn.has_transcript:
            question_focus.settle(turn.conversation_id, now, turn.selection, turn.utterance)
        if state:
            self.dialog[turn.conversation_id] = state
        else:
            self.dialog.pop(turn.conversation_id, None)

    # 응답
    def _record(self, turn, began, *, status, text, stages, **more):
        """모든 응답에 들어가는 칸."""
        return {
            'service_mode': MODE,
            'answer_contract': CONTRACT,
            'answer_status': status,
            'answer_text': text,
            'graph_fact_text': '',
            'request_record': {
                'context': {
                    'conversation_id': turn.conversation_id,
                    'messages': deepcopy(turn.messages[-2 * understand.HISTORY_TURNS :]),
                },
                'interpretation_attempts': turn.attempts,
                'semantic_frame': turn.selection or None,
                'dropped_ids': turn.dropped,
            },
            'evidence': {'node_ids': [], 'sources': []},
            'answer_generation': None,
            'model': self.model,
            'graph_snapshot_id': self.kg.sha256,
            'model_calls': turn.model_calls,
            'model_call_count': len(turn.model_calls),
            'pipeline_sizes': self.sizes,
            'stage_count': stages,
            'query_executed': None,
            'stage_timings': turn.timings,
            'backend_seconds': round(time.perf_counter() - began, 3),
            'model_failure_fallback': False,
            'final_screen_measured': False,
            **more,
        }

    def _limit_reply(self, turn, began):
        limit = {
            'contract': 'CONVERSATION_CONTEXT_LIMIT_V1',
            'unit': 'TURNS',
            'previous_turns': turn.previous,
            'limit_turns': LIMIT_TURNS,
            'input_truncated': False,
            'model_called': False,
            'action': 'START_NEW_CONVERSATION',
            'history_deleted': False,
        }
        return self._record(
            turn,
            began,
            status='CONVERSATION_CONTEXT_LIMIT',
            text=LIMIT_TEXT,
            stages=0,
            failure_code='CONVERSATION_CONTEXT_LIMIT',
            context_limit=limit,
        )

    def guard_text(self):
        about = self.kg.curriculum
        text = GUARD_TEXT.replace('학사 안내만', '문서 안내만') if about.get('일반 문서') else GUARD_TEXT
        return text.replace('[[이름]]', about['이름']).replace('[[답할 수 있는 것]]', about['안내']['답할 수 있는 것'])

    def _guard_reply(self, turn, began):
        """챗봇 조작·내부 정보를 요구한 입력에는 모델을 더 부르지 않고 정해 둔 안내문으로 답한다."""
        turn.selection['answer_route'] = 'GUARD'
        return self._record(turn, began, status=STATUS['GUARD'], text=self.guard_text(), stages=1, fixed_reply='GUARD')

    def _reply(self, turn, began):
        kg, note, withheld = self.kg, turn.note, turn.withheld
        text = turn.answer
        if withheld:
            text = graduation_check.notice(withheld, turn.grad, kg) or writer.withheld_text(withheld)
        sources = {s for item in gather.items_of(turn.evidence) for s in item.get('출처', [])} | set(
            turn.evidence.get('year_scope_sources') or []
        )
        sources |= {s for row in turn.credit_reports for s in evidence_expander.sources(kg.nodes[row['requirement']])}
        generation = {
            'contract': CONTRACT,
            'writer_model': self.writer['model'],
            'think': False,
            'truncate': False,
            'system_sha256': hashlib.sha256(writer.system(kg).encode('utf-8')).hexdigest(),
            'fact_note': note,
            'attempts': turn.write_attempts,
            'fallback_to_graph_fact_text': False,
            'answer_withheld': withheld or None,
        }
        return self._record(
            turn,
            began,
            status=STATUS[turn.route],
            text=text,
            stages=3,
            graph_fact_text=writer.fallback_text(note),
            **transcript_context.own_record(kg, turn.selection, turn.student_state, turn.route),
            evidence={'node_ids': turn.evidence['node_ids'], 'sources': sorted(sources)},
            answer_generation=generation,
            query_executed=(turn.selection.get('cypher_result') or {}).get('실행'),
            model_failure_fallback=bool(withheld)
        )
