"""답 만드는 흐름 시험(모델·서버 없이). 가짜 모델이 정해 둔 글을 돌려주고, 프로그램이 근거를 찾고 셈하고 검사하는 부분을 본다.
실행: python -m unittest discover -s tests
"""

import json
import re
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / 'release'
sys.path.insert(0, str(RELEASE / 'answer'))

from curriculum_assistant.pipeline import service as pipeline  # noqa: E402
from curriculum_assistant.pipeline.graduation import judging  # noqa: E402

PROFILE = json.loads((RELEASE / 'profile.json').read_bytes())


def selection(**values):
    """고르기 모델이 내는 글. 아무것도 고르지 않은 꼴에서 필요한 칸만 채운다."""
    empty = {
        '학생 조건 기록': [],
        'question_resolved': '',
        'admission_year': None,
        'curriculum_year': None,
        'conditions': [],
        'mentions': [],
        'nodes': [],
        'list_courses': '해당없음',
        'numbers': [],
        'cypher_meaning': None,
        'cypher': None,
        'route': 'LOOKUP',
    }
    return json.dumps({**empty, **values}, ensure_ascii=False)


class FakeModel:
    """요청을 적어 두고 준비한 글을 차례로 돌려준다."""

    def __init__(self, *texts):
        self.texts, self.requests = list(texts), []

    def __call__(self, wire, *, model, profile, stage):
        self.requests.append(json.loads(wire))
        return {'message': {'content': self.texts.pop(0)}}, {}


def ask(question, *texts, **more):
    model = FakeModel(*texts)
    service = pipeline.Service(
        PROFILE['model'],
        profile=SimpleNamespace(options=dict(map(tuple, PROFILE['selection_options']))),
        transport=model,
        graph_path=RELEASE / 'graph/graph_v2.private.json',
        answer_writer=PROFILE['answer_writer'],
    )
    return service.query(question, conversation=[], conversation_id='test', **more), model


def course(name, kind, credits, grade='A0', year=2026, term='1학기', code=''):
    return {
        '년도': year,
        '학기': term,
        '이수구분': kind,
        '학수번호': code,
        '과목명': name,
        '학점': credits,
        '성적': grade,
    }


class AnswerFlowTest(unittest.TestCase):
    QUESTION = '알고리즘은 몇 학점이에요?'
    PICKED = dict(question_resolved='알고리즘의 학점을 묻는다.', mentions=['알고리즘 -> 알고리즘'])

    def test_two_model_calls_and_answer(self):
        reply, model = ask(self.QUESTION, selection(**self.PICKED), '알고리즘은 3학점입니다.')
        self.assertEqual(len(model.requests), 2)
        self.assertEqual(reply['answer_status'], 'ANSWERED')
        self.assertEqual(reply['answer_text'], '알고리즘은 3학점입니다.')
        self.assertIn('알고리즘', json.dumps(model.requests[1], ensure_ascii=False))
        self.assertTrue(reply['evidence']['sources'], '답에는 원문 위치가 붙어야 한다')

    def test_number_outside_evidence_is_withheld(self):
        reply, _ = ask(self.QUESTION, selection(**self.PICKED), '알고리즘은 77학점입니다.')
        self.assertTrue(reply['answer_generation']['answer_withheld'])
        self.assertNotIn('77', reply['answer_text'])

    def test_credits_shared_over_said_terms(self):
        """말한 학점을 말한 학기 수로 나눈 값은 내보내고, 말하지 않은 수로 나눈 값은 막는다."""
        question = '전공 78학점을 여섯 학기 동안 고르게 들으면 학기마다 몇 학점이에요?'
        picked = selection(question_resolved='전공 78학점을 6개 학기에 나누면 한 학기에 몇 학점인지 묻는다.')
        reply, _ = ask(question, picked, '학기당 13학점씩 이수하면 됩니다.')
        self.assertEqual(reply['answer_text'], '학기당 13학점씩 이수하면 됩니다.')
        reply, _ = ask(question, picked, '학기당 14.5학점씩 이수하면 됩니다.')
        self.assertTrue(reply['answer_generation']['answer_withheld'])

    def test_course_moved_to_other_term(self):
        """과목을 다른 학기에 들어도 되는지 물으면 편성표의 개설 학기로 정한 답이 작성 입력에 들어간다."""
        picked = selection(question_resolved='알고리즘을 3학년 2학기에 수강할 수 있는지 묻는다.', mentions=['알고리즘'])
        _, model = ask('알고리즘을 3학년 2학기로 미뤄도 돼요?', picked, '알고리즘은 1학기에만 열립니다.')
        self.assertIn('안 됨 — 알고리즘: 편성표에서 1학기에만 열려', str(model.requests[1]))
        picked = selection(question_resolved='알고리즘을 4학년 1학기에 수강할 수 있는지 묻는다.', mentions=['알고리즘'])
        _, model = ask('알고리즘을 4학년 1학기로 미뤄도 돼요?', picked, '알고리즘은 1학기에 열립니다.')
        self.assertIn('들을 수 있음 — 알고리즘', str(model.requests[1]))

    def test_broken_selection_does_not_crash(self):
        reply, _ = ask(self.QUESTION, '깨진 출력', '무엇이 궁금한지 조금 더 알려 주세요.')
        self.assertEqual(reply['answer_status'], 'CLARIFICATION_ASKED')

    def test_long_conversation_is_not_cut(self):
        service_reply, model = None, FakeModel()
        service = pipeline.Service(
            PROFILE['model'],
            profile=SimpleNamespace(options={}),
            transport=model,
            graph_path=RELEASE / 'graph/graph_v2.private.json',
            answer_writer=PROFILE['answer_writer'],
        )
        before = [
            {'role': role, 'content': '앞 대화'}
            for _ in range(pipeline.LIMIT_TURNS)
            for role in ('user', 'assistant')
        ]
        service_reply = service.query(self.QUESTION, conversation=before, conversation_id='test')
        self.assertEqual(service_reply['answer_status'], 'CONVERSATION_CONTEXT_LIMIT')
        self.assertEqual(model.requests, [])


class GraduationTest(unittest.TestCase):
    """성적표 판정은 모델 없이 프로그램이 한다. 과목은 지어낸 것이다."""

    @classmethod
    def setUpClass(cls):
        from curriculum_assistant.pipeline.knowledge.graph_store import KG

        cls.kg = KG(RELEASE / 'graph/graph_v2.private.json', None)

    def judge(self, courses, year=2026):
        return judging.judge(
            self.kg, {'department': '컴퓨터공학과', 'admission_year': year, 'courses': courses, 'wagle_summary': {}}
        )

    def test_missing_requirements_are_listed(self):
        result = self.judge([course('알고리즘', '전공필수', 3), course('운영체제', '전공필수', 3, grade='F')])
        rows = {row['요건']: row for row in result['요건별']}
        self.assertEqual(rows['졸업학점']['결과'], '부족')
        missing = ' '.join(rows['전공필수 과목']['빠진 과목'])
        self.assertIn('운영체제', missing, 'F를 받은 과목은 들은 것으로 세지 않는다')
        self.assertNotIn('알고리즘', missing)

    def test_other_cohort_is_not_judged(self):
        self.assertEqual(self.judge([course('알고리즘', '전공필수', 3)], year=2022)['결론'], '판정하지 않음')


class WebFilesTest(unittest.TestCase):
    def test_every_linked_file_exists(self):
        web = RELEASE / 'web'
        page = (web / 'index.html').read_text(encoding='utf-8')
        linked = re.findall(r'(?:src|href)="(/(?:css|js|img)/[^"]+)"', page)
        self.assertTrue(linked)
        for name in linked:
            self.assertTrue((web / name.lstrip('/')).is_file(), name)


if __name__ == '__main__':
    unittest.main()
