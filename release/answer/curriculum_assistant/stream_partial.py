"""답 흘려 보내기(2026-12-15 시험, 사용자 "시험판에서 해 보기"): 작성 모델이 쓰는 동안, 검사를 통과한 앞부분만 화면에 미리 보낸다.

- 모델에 보내는 요청·최종 답·최종 검사는 그대로다(서버는 이미 흘려받고 있었고, 받은 글을 여기로 넘기기만 한다).
- 앞부분은 낱말이 끝난 곳(빈칸 앞)에서, 서식 기호(**, `)의 짝이 맞고 표가 끝난 곳까지만 낸다(화면 서식이 중간에 깨지지 않게).
- 내기 전에 최종과 같은 검사(writer.check + answer_check.check)를 그 앞부분에 돌려, 답을 막는 문제(writer.WITHHOLD)가 있는 동안은
  더 내지 않고 다음 낱말이 온 뒤 다시 본다. 최종 답이 막히면 화면은 최종 응답(확인하지 못했다는 안내)으로 바뀐다.
"""
import re
import time

from .request_runtime import CURRENT

# 문장 끝: 글자·닫는 괄호 뒤의 . ! ? 다음에 빈칸·줄바꿈(숫자 뒤 마침표 '1. ', '3.5'는 끊지 않음)
SENTENCE_END = re.compile(r'(?<=[가-힣A-Za-z)\]」』"\'%])[.!?](?=\s)')


LONE_MARK = re.compile(r'(?:[-*+>]|\d+[.)])')


def cut(text, unit=None):
    """내보낼 수 있는 가장 긴 앞부분의 길이(0이면 아직 없음). text는 앞 빈칸을 뗀 글.
    unit='word'(기본): 빈칸·줄바꿈 앞에서(낱말이 다 끝난 곳 — 숫자·학수번호가 반쯤 나간 채 검사받지 않게).
    unit='sentence': 줄 끝·문장 끝에서만."""
    unit = unit or UNIT
    if unit == 'sentence':
        marks = {m.end() for m in re.finditer(r'\n', text)} | {m.end() for m in SENTENCE_END.finditer(text)}
    else:
        marks = {m.start() for m in re.finditer(r'\s', text)}
    for end in sorted(marks, reverse=True):
        head = text[:end].rstrip()
        if not head or head.count('**') % 2 or head.count('`') % 2:
            continue
        last = head.rsplit('\n', 1)[-1].lstrip()
        if last.startswith('|') or (unit != 'sentence' and '\n' not in text[end:] and last.startswith('#')):
            continue   # 표는 다음 줄이 시작된 뒤에 통째로, 제목 줄은 줄이 끝난 뒤에
        if LONE_MARK.fullmatch(last):
            continue   # [12-15 v1.5.1] 목록·인용 기호만 있는 줄에서 끊으면 화면 끝에 빈 '•'·'*'가 보였음 — 그 줄에 글이 나온 뒤에
        return len(head)
    return 0


UNIT = 'word'


class Sink:
    def __init__(self, budget, problems, withhold, extract=None):
        self.budget, self.problems, self.withhold, self.extract = budget, problems, withhold, extract
        self.shown, self.stopped = 0, False   # stopped는 쓰지 않음(기록 칸 이름만 유지)

    def __call__(self, text):
        if self.stopped:
            return
        body = (self.extract(text) if self.extract else text).lstrip()   # [12-24] 두 칸으로 받을 때는 답 칸만
        end = cut(body)
        if end <= self.shown:
            return
        head = body[:end]
        try:
            bad = [p for p in self.problems(head) if p.get('kind') in self.withhold]
        except Exception:      # 검사가 앞부분에서 실패하면 더 내지 않는다(최종 검사는 그대로 돈다)
            bad = [{'kind': 'PARTIAL_CHECK_ERROR'}]
        if bad:   # [12-24 검사층-8] '졸업 가능 여부는'의 앞부분처럼 다음 낱말이 와야 풀리는 것이 있어, 멈추지 않고 이 앞부분만 내지 않는다(진짜 문제면 뒤에도 계속 걸려 나가지 않음)
            self.budget.partial_stopped = True
            return
        self.budget.partial_stopped = False
        self.shown = end
        self.budget.partial_text = head
        self.budget.partial_events.append((round(time.monotonic() - self.budget.started, 3), head))


def attach(problems, withhold, extract=None):
    """작성 호출 직전에 부른다. problems(앞부분) → 최종과 같은 검사의 문제 목록."""
    budget = CURRENT.get()
    if budget is None:
        return None
    budget.text_sink = Sink(budget, problems, withhold, extract)
    return budget


def detach(budget):
    if budget is not None:
        budget.text_sink = None
