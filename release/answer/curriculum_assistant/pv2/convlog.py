"""대화 기록표(v333, pv30). 사용자 2026-11-21 "앞의 맥락을 어느정도 정제하거나 답변을 기준으로 맥락을 정제해서 참고하면안됨" → "이걸하면 될거같은데".
앞 대화 전체를 턴마다 한 줄로: 물음 요지, 물음·답의 과목과 영역, 물음의 입학연도·교육과정 적용연도·학년·학기.
모델을 부르지 않고 글자에서만 뽑는다(같은 대화면 늘 같은 표). 이름 찾기는 그래프의 과목명·학수번호·영역명(별칭 포함)을 긴 이름부터, 찾은 자리는 지워서 짧은 이름이 겹쳐 잡히지 않게."""
import re

from .year_scope import AXES, mentions

GRADE = re.compile(r'(?<![\d])([1-4])\s*학년')
TERM = re.compile(r'(?<![\d])([12])\s*학기|(여름|겨울|하계|동계)\s*(?:학기|계절)?')
CODE = re.compile(r'(?<![A-Za-z])([A-Z]{3}\d{4})')
norm = lambda s: re.sub(r'\s+', '', s)


class Names:
    def __init__(self, kg):
        pairs = [(n['name'], 'C:' + code) for code, n in kg.courses.items()]
        for n in kg.concepts:
            if n['kind'] == '영역':
                pairs += [(n['name'], 'A:' + n['id'])] + [(a, 'A:' + n['id']) for a in n['attrs'].get('aliases') or []]
        self.pairs = sorted({(norm(a), k) for a, k in pairs if len(norm(a)) >= 2}, key=lambda t: -len(t[0]))
        self.kg = kg

    def label(self, key):
        kind, x = key.split(':', 1)
        return self.kg.courses[x]['name'] if kind == 'C' else self.kg.nodes[x]['name']

    def find(self, text):
        s = norm(text); found = []
        for code in CODE.findall(text):
            if code in self.kg.courses: found.append((s.find(code), 'C:' + code))
        for name, key in self.pairs:
            i = s.find(name)
            while i >= 0:
                found.append((i, key)); s = s[:i] + '#' * len(name) + s[i + len(name):]; i = s.find(name)
        out = []
        for _, k in sorted(found):
            if k not in out: out.append(k)
        return out


def line(names, i, q, a, max_names=10):
    qn, an = names.find(q), names.find(a or '')
    fmt = lambda ks: ', '.join(names.label(k) for k in ks[:max_names]) + (' 외 %d' % (len(ks) - max_names) if len(ks) > max_names else '')
    cond = [f'{label} "{quote}"' for axis, label in AXES.items() for quote, _ in mentions(q, axis)]
    cond += ['%s학년' % g for g in GRADE.findall(q)] + [(t[0] + '학기') if t[0] else t[1] for t in TERM.findall(q)]
    gist = re.sub(r'\s+', ' ', q).strip()
    gist = gist if len(gist) <= 60 else gist[:57] + '…'
    parts = ['%d번째 물음 "%s"' % (i, gist)]
    if qn: parts.append('물음에 나온 것: ' + fmt(qn))
    if cond: parts.append('물음의 조건: ' + ', '.join(dict.fromkeys(cond)))
    if an: parts.append('답에 나온 것: ' + fmt(an))
    return ' / '.join(parts)


def table(kg, history, names=None):
    """history = [{'role','content'}…] 앞 대화 전체(이번 질문 제외). 질문·답 쌍마다 한 줄."""
    names = names or Names(kg)
    msgs = [m for m in history if m.get('role') in ('user', 'assistant')]
    pairs, q = [], None
    for m in msgs:
        if m['role'] == 'user':
            if q is not None: pairs.append((q, ''))
            q = m['content']
        elif q is not None: pairs.append((q, m['content'])); q = None
    if q is not None: pairs.append((q, ''))
    return [line(names, i, q, a) for i, (q, a) in enumerate(pairs, 1)]
