"""질문 하나를 처리하는 동안의 값(Turn). 단계마다 앞 단계가 채운 값을 읽고 자기 값을 채운다."""

from dataclasses import dataclass, field

from .graduation import transcript_context


@dataclass
class Turn:
    # 받은 것
    utterance: str  # 이번 질문(성적을 부르는 말은 원문 표기로 바꾼 뒤)
    conversation_id: str | None
    messages: list  # 앞 대화 전체 [{'role', 'content'}]
    received_state: dict | None  # 화면에서 받은 이수 내역(다듬은 뒤, 기준을 바꾸기 전)
    student_state: dict | None  # 계산에 쓰는 이수 내역('2026 기준으로 계산해 줘'라고 하면 기준이 바뀐다)
    asked_as_current: object = None  # 이전 학번 학생이 자료 연도 기준의 계산을 청했으면 그 학번

    # 이해(stages/understand.py)
    remembered: dict | None = None  # 같은 대화에서 기억해 둔 학생 본인의 조건
    selection: dict = field(default_factory=dict)  # 고르기 결과: 경로, 고른 항목·과목, 조회문, 학생 조건
    dropped: list = field(default_factory=list)  # 고르기가 냈지만 그래프에 없어 버린 항목
    attempts: list = field(default_factory=list)  # 고르기 모델의 응답 기록

    # 근거(stages/gather.py)
    lent: list = field(default_factory=list)  # 관리자가 더한 PDF에서 찾은 항목
    evidence: dict = field(default_factory=dict)  # 지식그래프에서 펼친 근거
    query_views: list | None = None  # 그래프 조회 결과를 보여 줄 두 꼴 [자세히, 짧게]
    query_ok: bool = False
    route: str = ''  # 실제로 답할 경로

    # 작성 입력(stages/compose.py)
    note: dict = field(default_factory=dict)  # 작성 모델이 받는 글(질문·근거·계산)
    grad: tuple | None = None  # 졸업요건 판정 (결과, 과목 표) — 본인 기록을 물었을 때만
    catalog: dict | None = None  # 전체 과목 목록을 프로그램이 대신 보여 줄 수 있으면 그 목록
    credit_reports: list = field(default_factory=list)

    # 답(stages/answer.py)
    answer: str = ''
    withheld: list = field(default_factory=list)  # 답을 막은 문제(비어 있으면 답을 내보낸다)
    write_attempts: list = field(default_factory=list)

    # 기록
    model_calls: list = field(default_factory=list)
    timings: dict = field(default_factory=dict)

    @property
    def said(self):
        """학생이 이 대화에서 한 말 전부(마지막이 이번 질문)."""
        return [m['content'] for m in self.messages if m['role'] == 'user'] + [self.utterance]

    @property
    def answers(self):
        """앞에서 한 답."""
        return [m['content'] for m in self.messages if m['role'] == 'assistant']

    @property
    def previous(self):
        """앞 질문의 수."""
        return sum(m['role'] == 'user' for m in self.messages)

    @property
    def has_transcript(self):
        """이 대화에 성적표가 들어 있는가."""
        return transcript_context._valid(self.student_state)

    @property
    def about_me(self):
        """성적표를 넣은 학생이 자기 기록을 물었는가(규정과 함께 물은 것도)."""
        return transcript_context.target(self.selection) in (transcript_context.OWN, transcript_context.BOTH)
