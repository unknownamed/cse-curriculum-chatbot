"""이수 내역을 붙여 답할 질문 하나에 필요한 값의 묶음(OwnTurn)과, 대화를 읽는 도우미."""

from dataclasses import dataclass

from . import requirement_values


def past_turns(conversation):
    """앞 대화 → [{'질문', '답'}]"""
    turns, question = [], None
    for message in conversation or []:
        if message.get('role') == 'user':
            question = message.get('content')
        elif message.get('role') == 'assistant' and question is not None:
            turns.append({'질문': question, '답': message.get('content')})
            question = None
    return turns


def without(cells, *names):
    """이름이 names에 든 칸을 뺀 사본."""
    return {k: v for k, v in cells.items() if k not in names}


@dataclass
class OwnTurn:
    """질문 하나. 아래 세 칸(asked·cells·table)이 작성 입력에 들어갈 값이다."""

    kg: object
    sel: dict  # 고르기 결과
    state: dict  # 화면이 보낸 상태
    conversation: list
    user: dict  # 작성 입력의 바탕('질문', '질문 풀이', '근거' …)
    result: dict  # 판정 결과
    courses: list
    after: tuple | None = None  # 지금 듣는 과목을 모두 통과했을 때의 (판정 결과, 과목 목록)
    asked: dict | None = None  # 물은 항목의 값(question_focus.focus)
    cells: dict | None = None  # 물은 것에 바로 답하는 값
    table: dict | None = None  # 이수 내역 값표

    @property
    def question(self):
        return str(self.user.get('질문') or '')

    @property
    def reading(self):
        return str(self.user.get('질문 풀이') or '')

    @property
    def question_and_reading(self):
        return '%s %s' % (self.question, self.reading)

    @property
    def judged(self):
        """이 학생을 판정했는가."""
        return self.result.get('결론') != '판정하지 않음'

    @property
    def admission_year(self):
        """성적표의 입학연도."""
        return (self.result.get('범위') or {}).get('입학연도')

    def said_by(self, role):
        """앞 대화에서 그 사람(user·assistant)이 한 말들."""
        return [str(m.get('content') or '') for m in self.conversation or [] if m.get('role') == role]

    @property
    def previous_question(self):
        """바로 앞 질문. 없으면 빈 글."""
        return (self.said_by('user') or [''])[-1]

    @property
    def recent_talk(self):
        """바로 앞 두 턴의 말."""
        return ' '.join(str(m.get('content') or '') for m in (self.conversation or [])[-4:])

    def read_as(self, reading):
        """질문 풀이를 바꾼다."""
        self.user = {**self.user, '질문 풀이': reading}

    def read_question_as(self, reading):
        """질문 풀이를 바꾼다. reading의 %s 자리에 질문을 넣는다."""
        self.read_as(reading % self.question.strip())

    def pass_all(self):
        """지금 듣는 과목을 모두 통과했을 때의 값을 채운다."""
        self.after = requirement_values.after_pass(self.kg, self.state, self.result, self.courses)
