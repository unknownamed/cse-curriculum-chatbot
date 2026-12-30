"""관리자가 올린 PDF를 답에 쓰는 두 가지 일. 모델 호출은 늘지 않는다.

두꺼운 자료(hide·shown·shortlist·siblings): 항목 목록이 모델 입력에 다 들어가지 않으면, 질문과 낱말이 겹치는 항목만 추려 질문 앞에 보인다.
기본 자료에 더한 PDF(find·lend·tell): 고르기는 기본 자료로 하고, 기본 자료에 없는 것을 물었을 때만 더한 PDF에서 찾아 근거에 넣는다.
  더한 PDF에 걸리지 않는 질문은 모델에 보내는 글이 더하기 전과 똑같다."""

import copy
import math
import re

from . import document_mode

MENU_LIMIT = 72000  # 목록을 통째로 보이는 글자 수 한도
SHOWN = 40  # 추려 보일 항목 수
PEEK = 170  # 항목마다 보일 앞부분 글자 수
HEAD = '[이 질문과 낱말이 겹치는 항목 — 항목이 많은 자료라 관련 있는 것만 추렸다. nodes에는 여기 있는 ID만 적는다 (ID | 이름 | 종류 | 앞부분)]'
GUIDE = "'자료'가 적힌 근거는 기본 교육과정이 아니라 추가로 넣은 문서의 내용이다. 이 근거로 답할 때는 어느 자료의 내용인지 이름을 한 번 밝힌다. 묻는 것과 맞지 않는 근거는 쓰지 않는다."
_END = re.compile(
    r'(?:이에요|예요|인가요|인데|에서는|에서|에게|으로는|으로|부터|까지|이랑|이나|라는|이란|은|는|이|가|을|를|의|에|로|도|만|과|와|나|란|랑|요|야)$'
)


def _flat(s):
    """띄어쓰기를 뺀 소문자 글."""
    return re.sub(r'\s+', '', str(s)).lower()


def _asked(text):
    """묻는 말투를 뺀 글의 두 글자 조각들(document_mode의 낱말 견주기에 씀)."""
    return document_mode._pairs(document_mode._ASKING.sub(' ', str(text)))


# 두꺼운 자료
def hide(kg, menu):
    """목록이 한도를 넘는 추가 자료면 고정 목록에서 항목·과목을 뺀다(기본 자료는 언제나 그대로). menu(kg): 고르기 모델에 보일 목록 글."""
    if kg.curriculum.get('추가 자료') and len(menu(kg)) > MENU_LIMIT:
        kg.hidden = {n['id'] for n in kg.concepts} | {n['id'] for n in kg.courses.values()}


def shown(kg, rows):
    """rows에서 고정 목록에 보일 노드만."""
    away = getattr(kg, 'hidden', None)
    return [n for n in rows if n['id'] not in away] if away else rows


def shortlist(kg, req, utterance, asked_before):
    """목록을 뺀 자료면, 질문(과 바로 앞 두 질문)에 낱말이 겹치는 항목 목록을 질문 앞에 붙이고 그 항목만 고를 수 있게 한 고르기 요청. 아니면 req 그대로."""
    if not getattr(kg, 'hidden', None):
        return req
    weights = {}
    for text, share in [(t, 0.4) for t in asked_before[-2:]] + [(utterance, 1)]:
        for p in _asked(text):
            weights[p] = max(share, weights.get(p, 0))
    score, _seen = document_mode.scores(kg, weights)
    best = sorted(score, key=lambda i: -score[i])[:SHOWN]
    lines = '\n'.join(_menu_line(kg.nodes[i]) for i in best) or '(없음)'
    question = dict(req['messages'][-1])
    question['content'] = HEAD + '\n' + lines + '\n\n' + question['content']
    req = dict(req, messages=[*req['messages'][:-1], question], format=copy.deepcopy(req['format']))
    fields = req['format']['properties']
    if best:
        fields['nodes'] = {'type': 'array', 'items': {'enum': ['N:' + i for i in best]}, 'maxItems': 12}
    else:
        fields['nodes'] = {'type': 'array', 'maxItems': 0, 'items': {'type': 'string'}}
    for k in ('cypher', 'cypher_meaning'):  # 과목마다 어느 학과인지 적혀 있지 않아 과목 조회로는 학과를 가를 수 없다
        fields[k] = {'type': 'null'}
    return req


def _menu_line(n):
    """추린 목록의 한 줄: ID | 이름 | 종류 | 앞부분."""
    hint = str(n['attrs'].get('menu_hint') or '') or ' '.join(str(f.get('value') or '') for f in n['facts'][:1])
    hint = re.sub(r'\s+', ' ', hint)
    return 'N:%s | %s | %s' % (n['id'], n['name'], n['kind']) + (' | ' + hint[:PEEK] if hint.strip() else '')


def siblings(kg, sel):
    """두꺼운 자료에서 한 제목 아래 표가 나뉘어 있으면('편성표'와 '편성표 (표 2)') 고른 표의 짝도 둘까지 함께 고른다. 개수만 적은 표를 고르면 목록이 빠지기 때문이다."""
    if not getattr(kg, 'hidden', None) or sel.get('route') != 'LOOKUP':
        return

    def title(i):
        """'(표 2)'를 뺀 이름."""
        return re.sub(r' \(표 \d+\)$', '', kg.nodes[i]['name'])

    picked = [i for i in sel.get('nodes') or [] if i in kg.nodes and i not in (sel.get('낱말로 더 찾은 항목') or [])]
    titles = {title(i) for i in picked}
    more = [
        n['id']
        for n in kg.concepts
        if n['id'] not in (sel.get('nodes') or []) and title(n['id']) in titles and ' > ' in n['name']
    ][:2]
    if more:
        sel['nodes'] = [*sel['nodes'], *more]
        sel['같은 제목의 표'] = more


# 기본 자료에 더한 PDF
# 어느 글에나 나오는 말(무엇을 묻는지 가리키지 않음)
_COMMON = set(
    """있어 있나 있는 있다 없다 없어 없는 위해 중에 중에서 가장 것을 것으로 것이 많은 많이 전부 모든 모두 이번 다음 먼저 전에 외에 위에 안에 부터 까지 가능한 가능 해당 포함 포함된 항목 구체적 경우 정도 관련 관하여 대하여 대한 대해 통해 따라 따르 다른 같은 동일한 어떤 어느 무슨 무엇 얼마 언제 어디 어떻게 어떡해 그럼 그거 그건 그게 이거 이건 이게 저는 제가 나는 내가 우리 사람 학생 학생들 자료 내용 정보 기준 기준으로 조건 방법 절차 사항 결과 이유 근거 판정 확인 완료 상태 내역 높은 낮은 최대 최소 이상 이하 이내 이전 이후 동안 하나 둘다 각각 전체 일부 별도 추가 필요 필요한 알려 알려줘 말해 궁금 질문 답변 물은 받는 받을 받아 하는 하면 해야 되어 되는 되면 된다 않는 않고 않은 써야 들어야 들으면 들은 듣는 여는 열리는 고를 담당 시간 과에서 학교 대학 대학교 학과 학년 학기 과목 수업 이번학기 다음학기 지금 현재 올해 내년 작년 정말 진짜 혹시 보통 그냥 다시 바로 아직 이미 계속 새로 처음 마지막 신청 제출 적용 사용 안내 설명 규정 별표 범위 계획 본인 학사 있을 요건 졸업요건 재학생 문서 이름 목적 정의 기타 종류""".split()
)
_TAIL = re.compile(
    r'(?:하면|되면|했다|됐다|했는데|한다|하는데|하기|되기|한거|된거|하면요|했다가|하려면|하|되|한|할|된|될|는|했|됐|않|없|있|려면|으면|이면|려고|지만|거나|어야|아야|해야|어요|아요|해요|나요|까요|습니다|합니다|입니다|이어|면서|도록|하지|되지|하게|하고|하는|하여|해서|으니|니까)$'
)


def _terms(text):
    """묻는 말 속의 낱말(두 글자 이상, 조사·끝말과 어느 글에나 나오는 말은 뺌)."""
    out = set()
    for w in re.findall(r'[가-힣]{2,}|[A-Za-z]{2,}', str(text)):
        w = w.lower()
        while len(w) > 2 and w not in _COMMON and (_END.search(w) or _TAIL.search(w)):
            cut = _END.sub('', w) if _END.search(w) else _TAIL.sub('', w)
            if len(cut) < 2:
                break
            w = cut
        if w not in _COMMON and not _TAIL.search(w):
            out.add(w)
    return out


def _core(kg, w, part=0.05):
    """기본 자료가 늘 다루는 말인가(항목 가운데 part보다 많은 곳에 나옴: 전공·학점·이수·교육과정 …). 이런 말만으로는 더한 PDF를 묻는 것으로 보지 않는다."""
    return sum(w in _node_text(kg, n['id']) for n in kg.concepts) > len(kg.concepts) * part


def find(kg, others, sel, utterance):
    """더한 PDF들(others)에서 답할 거리를 찾아 [(그 PDF의 그래프, 항목 id들)]. 없으면 빈 목록. 예: '현장실습 신청은 언제까지야?'
    기본 자료가 답할 거리를 찾았으면 그 PDF의 이름이나 제목에 있고 기본 자료는 잘 다루지 않는 말을 했을 때만, 못 찾았으면 낱말이 뚜렷하게 겹치는 항목도 찾는다.
    못 찾았던 질문에서 찾으면 sel의 route를 LOOKUP으로 바꾼다."""
    if not others or sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE', 'OUT_OF_SCOPE', 'CLARIFY'):
        return []
    empty = sel['route'] in ('NO_EVIDENCE', 'OUT_OF_SCOPE') or not (
        sel.get('nodes') or sel.get('courses') or sel.get('cypher')
    )
    found = []
    for other in others:
        ids = _Search(kg, other, sel, utterance, empty).best()
        if ids:
            found.append((other, ids + document_mode.legends(other, ids)))
    if found:
        sel['더한 PDF에서 찾은 항목'] = [i for _other, ids in found for i in ids]
        if empty and sel['route'] != 'LOOKUP':
            sel['route_from'], sel['route'] = sel['route'], 'LOOKUP'
    return found


class _Search:
    """더한 PDF 하나에서 질문의 낱말로 항목을 찾는 일. empty: 기본 자료가 답할 거리를 못 찾았는가."""

    def __init__(self, kg, other, sel, utterance, empty):
        self.kg, self.other, self.sel, self.empty = kg, other, sel, empty
        self.rows = list(other.concepts) + list(other.courses.values())
        self.total = max(len(self.rows), 1)
        self.ids = dict.fromkeys(n['id'] for n in self.rows)
        self.holds = {}  # 낱말 → 그 말이 나오는 항목들
        self.heads = {}  # 낱말 → 이름의 낱말이 그 말로 시작하는 항목들
        text = str(utterance) + ' ' + str(sel.get('question_resolved') or '')
        self.words = self._known(_terms(text))  # 질문과 모델이 풀어 쓴 문장의 말
        self.said = self._known(_terms(utterance))  # 학생이 쓴 말
        self.core = {w for w in self.words | self.said if _core(kg, w)}
        self._look_up(self.words | self.said)
        self.named = _flat(other.curriculum['이름']) in _flat(text) or any(
            w in self.said and w not in self.core for w in _title_words(other)
        )
        self.score = self._scores(text)
        near = self._understood()
        self._look_up(near)
        if sel['route'] == 'NO_EVIDENCE':
            self.use = self.words
        else:  # 기본 자료의 과목 이름은 기본 자료가 답한다
            courses = [_flat(c['name']) for c in kg.courses.values()]
            self.use = {w for w in self.said | near if empty or not any(w in name for name in courses)}

    def _known(self, words):
        """그 PDF에 없는 긴 말은, 기본 자료에 근거가 없던 질문이면 앞 두 글자로 본다(이의신청 → 이의). 아니면 뺀다."""
        out = set()
        for w in words:
            if len(w) < 4 or any(w in _node_text(self.other, i) for i in self.ids):
                out |= {w}
            elif self.sel['route'] == 'NO_EVIDENCE':
                out |= {w[:2]} - _COMMON
        return out

    def _look_up(self, words):
        """낱말마다 나오는 항목과 이름에 있는 항목을 적어 둔다."""
        for w in words:
            if w not in self.holds:
                self.holds[w] = {i for i in self.ids if w in _node_text(self.other, i)}
                self.heads[w] = {n['id'] for n in self.rows if _starts_word(w, n)}

    def _scores(self, text):
        """항목마다 점수: 글자 조각 점수 + 낱말 점수(드문 말일수록, 이름에 있으면 네 배, 기본 자료가 늘 다루는 말은 절반)."""
        pairs, _seen = document_mode.scores(self.other, dict.fromkeys(_asked(text), 1))
        worth = {w: math.log(1 + self.total / len(ids)) for w, ids in self.holds.items() if ids}
        return {
            i: pairs.get(i, 0)
            + sum(
                v * (4 if i in self.heads[w] else 1) * (0.5 if w in self.core else 1)
                for w, v in worth.items()
                if i in self.holds[w]
            )
            for i in self.ids
        }

    def _understood(self):
        """학생이 풀어 말한 것을 모델이 알아들은 말: 풀어 쓴 문장에도 고른 항목의 이름에도 있는 말('같은 과목 다시 듣기' → 재수강)과,
        고른 두 항목 이름에 모두 있고 이 PDF의 제목에도 있는 말."""
        if self.empty:
            return set()
        names = [self.kg.nodes[i]['name'] for i in (self.sel.get('nodes') or [])[:2] if i in self.kg.nodes]
        near = {w for w in _terms(' '.join(names)) if w in self.words and not _core(self.kg, w)}
        if len(names) == 2:
            both = _terms(names[0]) & _terms(names[1])
            near |= {w for w in both if not _core(self.kg, w) and any(_starts_word(w, n) for n in self.rows)}
        return near

    def _fits(self, i):
        """항목 i를 근거로 쓸 만한가."""
        own = {w for w in self.use if i in self.heads[w] and w not in self.core}
        rare = {w for w in self.use if i in self.holds[w] and len(self.holds[w]) <= max(3, self.total * 0.2)}
        if own or self.named and rare:
            return True
        if not self.empty or self.sel['route'] == 'OUT_OF_SCOPE':
            return False
        if len(rare) >= 2 and not rare <= self.core:
            return True
        return any(len(self.holds[w]) <= 3 and w not in self.core for w in rare)

    def best(self):
        """쓸 만한 항목 가운데 점수가 높은 것들(기본 자료가 답할 거리를 못 찾았으면 넷, 찾았으면 둘까지)."""
        ranked = sorted(self.score, key=lambda i: -self.score[i])
        best = [i for i in ranked if self._fits(i)][: 4 if self.empty else 2]
        if not best or self.empty:
            return best
        # 모델이 알아들은 말이 제목인 조문도 하나 더('제적됐다가 다시 들어오려면' → 재입학)
        titled = {
            i
            for w in self.words
            if w in self.heads and 0 < len(self.heads[w]) <= 3 and not _core(self.kg, w, 0.15)
            for i in self.heads[w]
        }
        return best + sorted(titled - set(best), key=lambda i: -self.score[i])[:1]


def _starts_word(w, n):
    """노드 이름의 어느 낱말이 w로 시작하는가."""
    return bool(re.search(r'(?<![가-힣a-z])' + re.escape(w), str(n['name']).lower()))


def _node_text(kg, i):
    """항목의 이름·값·주장을 이은 글(띄어쓰기 없음). 한 번 만든 것은 그래프에 붙여 둔다."""
    if getattr(kg, '_flat_rows', None) is None:
        kg._flat_rows = {}
    if i not in kg._flat_rows:
        n = kg.nodes[i]
        kg._flat_rows[i] = _flat(
            ' '.join(
                [n['name'], str(n['attrs'].get('menu_hint') or '')]
                + [str(f.get('value') or '') for f in n['facts']]
                + [str(c.get(k) or '') for c in kg.claims.get(i, []) for k in ('세부', '값')]
            )
        )
    return kg._flat_rows[i]


# 문서 이름에 있어도 어느 문서인지 가리키지 않는 말
_ANY_TITLE = (
    '교육과정',
    '학년도',
    '창원대학교',
    '국립창원대학교',
    '사용설명서',
    '설명서',
    '안내서',
    '대학교',
    '컴퓨터공학과',
    '단일전공',
    '규정집',
    '운영규정',
)


def _title_words(kg):
    """PDF 이름에서 그 문서를 가리키는 말('학사운영', '현장실습')."""
    words = re.findall(r'[가-힣]{3,}|[A-Za-z]{3,}', kg.curriculum['이름'])
    return {w.lower() for w in words if w not in _ANY_TITLE}


def lend(expander, found, ev, utterance):
    """찾은 항목의 근거를 기본 근거 ev 뒤에 붙인다. 항목마다 '자료' 칸에 어느 PDF의 것인지 적는다. expander: evidence_expander 모듈."""
    for other, ids in found:
        sel = {'route': 'LOOKUP', 'nodes': ids, 'courses': [], 'slots': {}, 'question_resolved': utterance}
        got = expander.expand(other, sel)
        expander.named_table_rows(other, utterance, got)
        for it in got['items'] + [x for g in (got.get('groups') or {}).values() for x in g]:
            rest = {k: v for k, v in it.items() if k != '항목'}
            ev['items'].append({'항목': it.get('항목'), '자료': other.curriculum['이름'], **rest})
            if ev.get('root_names') is not None:
                ev['root_names'] = [*ev['root_names'], it.get('항목')]
    return ev


def tell(user, found):
    """더한 PDF의 근거가 들어 있으면 그 쓰는 법(GUIDE)을 붙인 작성 입력. 아니면 user 그대로."""
    if not found or not any(isinstance(x, dict) and x.get('자료') for x in user.get('근거') or []):
        return user
    return {**user, '추가 자료 안내': GUIDE}
