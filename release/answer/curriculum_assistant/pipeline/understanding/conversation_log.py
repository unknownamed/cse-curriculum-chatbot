"""대화 기록표: 앞 대화를 턴마다 한 줄로 줄인 것(물음 요지, 물음과 답에 나온 과목·영역, 물음의 연도·학년·학기).
앞 대화가 고르기 모델에 원문으로 주는 창보다 길 때만 쓴다(stages/understand). 모델을 부르지 않고 글자에서만 뽑아 같은 대화면 늘 같은 표가 나온다."""

import re

from ..knowledge.year_ranges import AXES, mentions

GRADE = re.compile(r'(?<![\d])([1-4])\s*학년')
TERM = re.compile(r'(?<![\d])([12])\s*학기|(여름|겨울|하계|동계)\s*(?:학기|계절)?')
CODE = re.compile(r'(?<![A-Za-z])([A-Z]{3}\d{4})')


def _norm(text):
    return re.sub(r'\s+', '', text)


class Names:
    """그래프의 과목명·학수번호·영역명(별칭 포함)을 글에서 찾는다."""

    def __init__(self, kg):
        pairs = [(n['name'], 'C:' + code) for code, n in kg.courses.items()]
        for n in kg.concepts:
            if n['kind'] == '영역':
                pairs += [(name, 'A:' + n['id']) for name in [n['name']] + (n['attrs'].get('aliases') or [])]
        # 긴 이름부터 찾고 찾은 자리는 지워, 짧은 이름이 겹쳐 잡히지 않게 한다
        self.pairs = sorted({(_norm(a), k) for a, k in pairs if len(_norm(a)) >= 2}, key=lambda t: -len(t[0]))
        self.kg = kg

    def label(self, key):
        kind, x = key.split(':', 1)
        return self.kg.courses[x]['name'] if kind == 'C' else self.kg.nodes[x]['name']

    def find(self, text):
        """글에 나온 이름의 키('C:학수번호'·'A:영역 ID')를 나온 차례대로."""
        plain = _norm(text)
        found = [(plain.find(code), 'C:' + code) for code in CODE.findall(text) if code in self.kg.courses]
        for name, key in self.pairs:
            i = plain.find(name)
            while i >= 0:
                found.append((i, key))
                plain = plain[:i] + '#' * len(name) + plain[i + len(name) :]
                i = plain.find(name)
        return list(dict.fromkeys(key for _at, key in sorted(found)))


def table(kg, history, names=None):
    """앞 대화 전체([{'role', 'content'}…], 이번 질문 제외) → 질문·답 쌍마다 한 줄."""
    names = names or Names(kg)
    pairs = []  # [질문, 답]
    for message in history:
        if message.get('role') == 'user':
            pairs.append([message['content'], None])
        elif message.get('role') == 'assistant' and pairs and pairs[-1][1] is None:
            pairs[-1][1] = message['content']
    return [_line(names, i, question, answer) for i, (question, answer) in enumerate(pairs, 1)]


def _line(names, number, question, answer):
    gist = re.sub(r'\s+', ' ', question).strip()
    if len(gist) > 60:
        gist = gist[:57] + '…'
    parts = ['%d번째 물음 "%s"' % (number, gist)]
    asked, answered = names.find(question), names.find(answer or '')
    conditions = _conditions(question)
    if asked:
        parts.append('물음에 나온 것: ' + _listed(names, asked))
    if conditions:
        parts.append('물음의 조건: ' + ', '.join(dict.fromkeys(conditions)))
    if answered:
        parts.append('답에 나온 것: ' + _listed(names, answered))
    return ' / '.join(parts)


def _conditions(question):
    """물음에 적힌 입학연도·교육과정 연도·학년·학기."""
    out = [f'{label} "{quote}"' for axis, label in AXES.items() for quote, _years in mentions(question, axis)]
    out += ['%s학년' % grade for grade in GRADE.findall(question)]
    return out + [term + '학기' if term else season for term, season in TERM.findall(question)]


def _listed(names, keys, most=10):
    text = ', '.join(names.label(k) for k in keys[:most])
    return text + (' 외 %d' % (len(keys) - most) if len(keys) > most else '')
