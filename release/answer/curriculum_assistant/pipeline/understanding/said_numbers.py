"""고르기가 질문에서 옮겨 적은 숫자를 원문 요건에 잇는다. 모델을 부르지 않고, 기준값과 이름은 그래프에서만 읽는다.

고르기는 '전공 60학점'처럼 학생이 쓴 글자와 성격(KINDS)만 적는다. 값과 요건은 여기서 정한다.
  year_numbers  '26 기준으로'의 26처럼 학점이 아니라 연도로 쓴 수를 가려낸다
  heard         성적표가 없는 대화에서 학생이 말한 학점(said_credits)과 견주어 숫자의 성격을 바로잡는다
  bind_numbers  숫자를 요건 하나에 이어 '기준과 비교할 학점'과 '영역 학점 계산'으로 나눈다
부르는 곳은 selection.parse, 기준과 견주는 일은 credit_observations가 한다."""

import re
import unicodedata
from decimal import Decimal

from ..rules import requirement_rules
from . import said_credits

KINDS = ['학생 실적(기준과 비교)', '학생 실적(인정 학점)', '기준 확인', '가정']
RECORD, CREDITED, RULE_CHECK, SUPPOSED = KINDS
OTHER_UNITS = ('학년', '학기', '회', '번', '시간', '점', '과목', '영역', '주', '명', '개', '년', '%')
QUALIFIERS = ('최소', '실질', '소계', '최대', '상한')  # 영역 이름이 아니라 기준의 꼴을 가리키는 말
CREDIT = re.compile(r'([0-9]+(?:\.[0-9]+)?)\s*학점')
NUMBER = re.compile(r'(?<![0-9.])([0-9]+(?:\.[0-9]+)?)(?![0-9.])')

# 학생이 부르는 구분 → 요건 이름표
_AREA_LABEL = {
    None: '졸업학점',
    '자유선택': '졸업 잔여학점',
    '교양잔여': '교양 잔여학점',
    '심화전공': '심화전공 전공선택',
}


def _norm(text):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', str(text or '')))


# ---------------- 요건 이름표 ----------------
def requirement_nodes(kg):
    """연결 대상: 단위 학점·정수 기준의 '이상' 요건(credit_observations.requirements) + 교양 인정 상한(역할 credit_cap)."""
    from . import credit_observations

    out = dict(credit_observations.requirements(kg))
    cap = kg.by_role('credit_cap')
    if cap and kg.applies(cap):
        out[cap] = kg.nodes[cap]
    return out


def labels(kg):
    """{요건 ID: 고르기에 보여 주는 이름표('전공필수 학점')}."""
    from . import credit_observations

    out = {}
    for key, node in requirement_nodes(kg).items():
        if node['attrs'].get('op') == '이상':
            out[key] = credit_observations.label(node)
        else:
            out[key] = re.split(r'\s+[0-9]', node['name'], maxsplit=1)[0]
    return out


def need_of(kg):
    """학생이 부르는 구분 → 원문 기준 학점(None = 졸업학점)."""
    table = requirement_rules.requirement_table(kg)
    areas = (
        None,
        '교양',
        '전공',
        '전공필수',
        '전공선택',
        '자유선택',
        '기초교양',
        '균형교양',
        '교양잔여',
        '최소전공',
        '심화전공',
    )
    out = {}
    for area in areas:
        node = kg.nodes.get(table.get(_AREA_LABEL.get(area, area))) or {}
        value = node.get('attrs', {}).get('value')
        if value is not None:
            out[area] = Decimal(str(value))
    return out


def amount(text):
    """옮긴 글의 숫자 → (학점, 어떻게 읽었나) 또는 (None, 못 읽은 까닭)."""
    text = unicodedata.normalize('NFKC', text)
    credits = CREDIT.findall(text)
    if credits:
        return (Decimal(credits[0]), '학점') if len(credits) == 1 else (None, '학점 숫자 둘 이상')
    numbers = NUMBER.findall(text)
    if len(numbers) != 1:
        return None, '숫자 없음' if not numbers else '숫자 둘 이상'
    after = text[text.find(numbers[0]) + len(numbers[0]) :].lstrip()
    if after.startswith(OTHER_UNITS):
        return None, '다른 단위'
    return Decimal(numbers[0]), '단위 생략(요건 단위 학점으로 읽음)'


def link_area(names, word):
    """영역을 부른 말('교양') → (그 말과 이름표가 같거나 그 말이 든 요건들, 이은 방식). names는 labels(kg)."""
    word = _norm(word).removesuffix('학점')
    if not word or word in QUALIFIERS:
        return [], '영역 말 없음'
    bare = {key: _norm(name).removesuffix('학점') for key, name in names.items()}
    exact = [key for key, name in bare.items() if name == word]
    if exact:
        return exact, '이름표 일치'
    if len(word) < 2:
        return [], '영역 말이 너무 짧음'
    return [key for key, name in bare.items() if word in name], '이름표 일부'


# ---------------- 연도로 쓴 두 자리 수 ----------------
# '26학번'·'25 교육과정'은 뒤의 말이 연도를 정하고, '26 기준으로'·'24 꺼로'는 학점의 기준일 수도 있어 이 대화에서 학생이 그 수를 무엇으로 써 왔는지로 정한다
_YEAR_UNIT = r"\s*(?:학번|학년도|년도|년생|년(?!\s*(?:동안|간|째|만|뒤|후|전))|교육\s*과정|커리)"
_YEAR_BASIS = r"\s*(?:기준|버전|[꺼거껄걸](?:로|\s*기준)|것으로|으?로\s*(?:바꾸|바꿔|바꿀|옮기|옮겨|갈아|넘어|변경|전환|적용|계산|치면|하면|보면|졸업))"
# 한 학기에 듣는 양·과목 수·남은 양을 말한 글의 수는 학점일 수 있음
_LOAD = re.compile(
    r"(?:한|이번|다음|매|지난|저번)\s*학기|신청|학점\s*짜리|몇\s*(?:과목|학기|개)|남은\s*(?:거|것|학점|건|게)|총\s*이수|이수\s*학점|들었다\s*치|끝(?:난|나|낸)|다\s*(?:된|채운|채웠)"
)


def year_numbers(numbers, turns, answers, year, read=''):
    """'(22학번인데 26 교육과정 기준으로 졸업해도 돼? …) 내 학점 26 기준으로 다시 계산해 달라고는 못해?'의 26은 이수한 26학점이 아니라 2026 교육과정이다.
    → [(고르기의 숫자 칸 또는 None(풀이에만 학점으로 적음), {'말', '수', '뜻', '교육과정': 이번 질문이 말한 교육과정 연도 또는 None})]. 그 글의 그 수가 모두 연도의 꼴로만 쓰였을 때만.
    """
    turns, answers = [str(t) for t in turns], [str(a) for a in answers or []]
    if not turns:
        return []
    asked = [(m, str(m.get('숫자 원문') or '')) for m in numbers or [] if isinstance(m, dict)]
    asked += [(None, n) for n in _credits_only_in_reading(read, asked, turns[-1])]
    out = []
    for m, raw in asked:
        found = re.findall(r'(?<![\d.])\d{2}(?![\d.])', raw)
        if len(found) != 1 or re.search(found[0] + r'\s*(?:학점|점)', raw):
            continue
        at = len(turns) - 1
        if m:
            at = next((i for i in range(len(turns) - 1, -1, -1) if _norm(raw) in _norm(turns[i])), None)
        meaning = _year_meaning(found[0], turns, answers, at, year) if at is not None else None
        if meaning:
            out.append((m, meaning))
    return out


def _credits_only_in_reading(read, asked, question):
    """고르기의 질문 풀이(read)에만 '26학점'이라고 적힌 두 자리 수."""
    held = ' '.join(raw for _m, raw in asked)
    return [
        n
        for n in dict.fromkeys(re.findall(r'(?<![\d.])(\d{2})\s*(?:학점|점(?!수))', str(read or '')))
        if not re.search(r'(?<![\d.])%s(?![\d.])' % n, held)
        and not re.search(r'(?<![\d.])%s\s*(?:학점|점(?!수))' % n, question)
    ]


def _year_meaning(number, turns, answers, at, year):
    """at번째 질문의 두 자리 수가 연도로 쓰였으면 그 뜻, 아니면 None."""
    text = turns[at]
    uses = [
        (x, re.match(_YEAR_UNIT, text[x.end() :]), re.match(_YEAR_BASIS, text[x.end() :]))
        for x in re.finditer(r'(?<![\d.])%s(?![\d.])' % number, text)
    ]
    if not uses or not all(unit or basis for _x, unit, basis in uses):
        return None  # '26학번인 나도 26만 들으면 되겠네?'
    without_unit = [x for x, unit, _basis in uses if not unit]
    if without_unit:  # 연도 말이 붙지 않은 '26 기준으로'
        if not 0 < int(number) <= year % 100:
            return None
        if any(re.search(said_credits.AREA + r'\S{0,3}\s*$', text[: x.start()]) for x in without_unit):
            return None  # '교양 26 기준으로'
        if not _used_as_year(number, turns[: at + 1], answers[:at]) or _LOAD.search(text):
            return None
    x, unit, basis = uses[-1]
    said = unit or basis
    about_curriculum = basis or (
        re.search('교육|커리', unit[0])
        or not re.search('학번|년생', unit[0])
        and re.match(_YEAR_BASIS, text[x.end() + unit.end() :])
    )
    rest = text[x.end() + said.end() :]
    denied = re.match(
        r'[가-힣]{0,2}\s*(?:말[고구]|아니[고라])', rest
    )  # '26 기준 말고 22 기준으로'의 26은 묻는 연도가 아님
    asks_curriculum = about_curriculum and at == len(turns) - 1 and not denied
    return {
        '말': number + said[0] + (denied or re.match(r'[가-힣]*', rest))[0],
        '수': number,
        '뜻': '20%s%s' % (number, unit[0]) if unit else '%d 교육과정 기준' % (2000 + int(number)),
        '교육과정': 2000 + int(number) if asks_curriculum else None,
    }


def _used_as_year(number, turns, answers):
    """이 대화에서 그 수를 연도로 써 왔는가. 학생이 한 번이라도, 또는 바로 앞 답이 학점으로 말했으면('2022학번은 교양 26학점입니다') 연도로 보지 않는다."""

    def as_year(text):
        return re.search(r'(?<!\d)20%s(?!\d)|(?<![\d.])%s%s' % (number, number, _YEAR_UNIT), text)

    def as_credit(text):
        return re.search(
            r'(?<![\d.])%s\s*(?:학점|점(?!수))|%s\S{0,3}\s*%s(?![\d.]|%s)'
            % (number, said_credits.AREA, number, _YEAR_UNIT),
            text,
        )

    if answers and as_credit(answers[-1]) or any(as_credit(t) for t in turns):
        return False
    return any(as_year(t) for t in turns)


# ---------------- 말한 학점과 견주기 ----------------
_DROPPED = object()  # 비교에서 뺄 숫자


def heard(kg, numbers, turns):
    """학생이 말한 학점을 한 곳(said_credits)에서 읽어 비교와 셈이 같은 값을 쓰게 한다. 성적표가 없는 대화에서만 쓴다.
    → (비교에 쓸 숫자, 지금까지 말한 학점 또는 None). 앞 질문에서 말한 학점('전공 50학점 들었는데 졸업까지 얼마나 남았나요?' → '교양은 28학점 들었어요')은 이어 쓰고,
    기준을 물은 수('교양은 34학점이에요?')와 듣는·들을 학점은 이수한 학점으로 비교하지 않는다."""
    return _Heard(kg, numbers, turns).result()


class _Heard:
    """대화에서 읽은 학점(state)과 고르기가 옮긴 숫자(numbers)를 견주는 동안의 값."""

    def __init__(self, kg, numbers, turns):
        self.written = ' '.join(str(t) for t in turns)  # 학생이 쓴 그대로의 글
        # '한 학기에 18학점씩 몇 학기?', '3학점짜리로 몇 개?'를 남은 학점 질문으로 바꾼 글
        self.turns, self.per_term, self.per_term_said = said_credits.pace(turns)
        self.per_course, self.skipped = None, []
        asked = [str(t) for t in self.turns]
        for i, question in enumerate(asked):
            self.turns[i], self.per_course, self.skipped = said_credits.per_course(
                question, asked[i - 1] if i else None
            )
        self.need = need_of(kg)
        self.state = said_credits.state(self.turns, self.need)
        self.said = [x for x in (self.state or {}).get('학점 말', []) if x['학점'] is not None]
        self.numbers = [m for m in numbers or [] if not self._is_per_term(m) and not self._is_per_course(m)]
        self.compared = []  # 비교에 쓴 숫자마다 대화에서 읽은 학점 말(못 찾았으면 None)

    def result(self):
        out = [m for m in map(self._settle, as_said(self.numbers, self.turns)) if m is not _DROPPED]
        if any(x is None or not self._is_said(x) for x in self.compared):
            self.state = (
                None  # 고르기가 이 대화에서 읽지 못한 학점을 실적으로 옮김 — 어느 쪽이 맞는지 모르므로 셈하지 않음
            )
        state = self.state
        if not state:
            return out, None
        if state['물음'] or state['듣는'] or state['들을'] or state['목표'] or state['물은 구분']:
            out = self._missing_records() + out
            if state['물음'] and None in state['들음']:
                out = [dict(m, 총학점=True) if self._is_total(m) else m for m in out]
        self._name_planned_area()
        return out, self._summary()

    # ---------------- 숫자 하나 ----------------
    def _is_per_term(self, m):
        """'한 학기에 9학점씩'의 9 — 이번 말이든 앞에서 옮겨 온 말이든 이수한 학점이 아님."""
        if not self.per_term_said or not isinstance(m, dict):
            return False
        raw = str(m.get('숫자 원문'))
        found = re.fullmatch(r'\D*(\d{1,2})\s*학점\D*', raw)
        if not found or int(found[1]) not in self.per_term_said:
            return False
        credits = int(found[1])
        if credits == self.per_term and not m.get('영역 원문'):
            return True
        if re.search(r'(?<![\d.])' + re.escape(re.sub(r'\s', '', raw)), re.sub(r'\s', '', ' '.join(self.turns))):
            return False  # 다른 말에 그대로 있는 학점
        area = _area_said(m)
        return not any(y['학점'] == credits and y['구분'] == area for y in self.said)

    def _is_per_course(self, m):
        """'3학점짜리로만 하면 몇 개'의 3."""
        return bool(
            self.per_course
            and self.state
            and isinstance(m, dict)
            and re.fullmatch(r'\D*%d\s*학점\S*' % self.per_course, str(m.get('숫자 원문') or ''))
        )

    def _is_said(self, x):
        return any(y['학점'] == x['학점'] and y['구분'] == x['구분'] for y in self.said)

    def _settle(self, m):
        """숫자 칸 하나의 성격을 대화에서 읽은 뜻으로 바로잡는다. 비교할 것이 아니면 _DROPPED."""
        if not isinstance(m, dict) or m.get('성격') != RECORD:
            return m
        x = said_credits.find(m.get('숫자 원문'), self.turns, self.need)
        if x is None and self.state:
            x = self._same_amount(m)
            if x:
                m = dict(m, **_literal(x, self.turns))
        if x is None:
            if _written(
                m, self.written
            ):  # '이번에 15 듣는데 9는 전공'을 고르기가 더해 적은 '전공 65'는 학생이 한 말이 아님
                self.compared.append(None)
            return m
        if (
            x.get('타과로 뺌')
            or x['구분'] == '자유선택'
            and re.search(r'타\s*(?:학\s*)?과|다른|딴', str(m.get('영역 원문')))
        ):
            m = {k: v for k, v in m.items() if k not in ('영역 원문', '영역 해석')}
            m = dict(m, **_literal(x, self.turns))
        kind = self._kind(x)
        if kind == RECORD:
            self.compared.append(x)
            return self._with_area(m, x)
        return kind if kind is _DROPPED else dict(m, 성격=kind)

    def _same_amount(self, m):
        """고르기가 '전공 70 아니고 75야'를 '전공 75'로, '전필이랑 전선 합쳐서 50학점'을 '전공 50학점'으로 옮겼을 때 — 구분과 수가 같은 말한 학점."""
        area, credits = _area_said(m), amount(str(m.get('숫자 원문')))[0]
        alike = [y for y in reversed(self.said) if y['학점'] == credits and y['구분'] == area]
        taken = [y for y in alike if y['상태'] == said_credits.PAST and not y.get('더함')]
        return next(iter(taken or alike), None)

    def _kind(self, x):
        """대화에서 읽은 학점 말 → 숫자 칸의 성격, 비교하지 않을 말이면 _DROPPED."""
        state, status = self.state, x['상태']
        if status in (said_credits.ASK, said_credits.RULE) and not x.get('충분한지'):
            return RULE_CHECK
        if x.get('고친 말') or x.get('안 들음'):
            return _DROPPED  # '전공 70 아니고 75야'의 70, '교양은 6학점 안 들었어'의 6
        if (
            status == said_credits.SHORT
            or said_credits.aside(x, self.turns, self.need)
            or state
            and (status in (said_credits.AFTER, said_credits.SUM) or x.get('더함'))
        ):
            # '전필 6 전선 12 남았어'의 6·12, '이번 학기 끝나면 108학점'의 108, '교양 3학점 더 들었어'의 3은 지금까지 들은 학점이 아님 — 셈한 칸으로만 줌
            return _DROPPED
        if not state:
            return RECORD
        if status in (said_credits.NOW, said_credits.SET, said_credits.IF, said_credits.GOAL):
            return SUPPOSED
        if status == said_credits.PAST and state['들음'].get(x['구분'], x['학점']) != x['학점']:
            return RULE_CHECK  # 뒤에서 고쳐 말한 학점
        if x.get('남의 말') and not self._is_said(x):
            return RULE_CHECK  # '선배가 자유선택 18학점 들었다는데 …' 뒤에 내 학점을 물음
        return RECORD

    def _with_area(self, m, x):
        """'전공 78학점 중에 60학점 들었어'·'전공 70 아니고 75학점이야' — 숫자 옆에 구분이 없거나 고르기가 넓게 옮겼으면 읽은 구분을 적는다."""
        if not x['구분'] or x['상태'] != said_credits.PAST:
            return m
        in_quote = said_credits._AREAS.search(x['글자'])
        area = str(m.get('영역 원문') or '')
        if area:
            wrong = (
                self.state
                and in_quote
                and said_credits.area_of(area) != x['구분']
                and _norm(area) in _norm(in_quote[1])
                and said_credits.area_of(in_quote[1]) == x['구분']
            )
        else:
            wrong = not said_credits._AREAS.search(str(m.get('숫자 원문')))
        if not wrong:
            return m
        return {**m, '영역 원문': _area_word(x, self.turns), '영역 해석': _AREA_LABEL.get(x['구분'], x['구분'])}

    def _is_total(self, m):
        """구분 없이 말한 총학점과 같은 수인가."""
        return (
            isinstance(m, dict)
            and m.get('성격') == RECORD
            and not m.get('영역 원문')
            and amount(str(m.get('숫자 원문')))[0] == self.state['들음'][None]
        )

    # ---------------- 고르기가 빠뜨린 학점 ----------------
    def _missing_records(self):
        """앞에서 말했지만 고르기가 옮기지 않은 들은 학점(물은 구분과 관계있는 것만)."""
        have = {(x['구분'], x['학점']) for x in self.compared}
        areas = self._areas_in_play()
        rows = []
        for x in self.said:
            key = (x['구분'], x['학점'])
            if (
                (areas is None or x['구분'] in areas)
                and x['상태'] == said_credits.PAST
                and self.state['들음'].get(x['구분']) == x['학점']
                and key not in have
            ):
                have.add(key)
                rows.insert(0, {'성격': RECORD, **_literal(x, self.turns)})
        return rows

    def _areas_in_play(self):
        """이번 셈에 관계있는 구분들. 졸업까지를 물었으면 None(모두)."""
        state = self.state
        areas = {a for k in ('듣는', '들을') for a, _v in state[k]}
        areas |= set(state['목표']) | set(state['물은 구분'] or [])
        if state['물음'] or not areas or None in areas:
            return None
        groups = said_credits._INSIDE
        return areas | {groups.get(a) for a in areas} | {a for a, group in groups.items() if group in areas}

    def _name_planned_area(self):
        """'(균형교양 9학점 들었어) 3학점짜리 하나 더 들으면?' — 구분을 말하지 않은 더 들을 학점은, 말한 구분이 하나뿐이고 고르기도 그 구분으로 읽었을 때 그 구분으로."""
        state = self.state
        known = {*state['들음'], *state['다 채움']}
        area = next(iter(known)) if len(known) == 1 else None
        if not area or state['물음'] or '졸업' in str(self.turns[-1]):
            return
        label = _AREA_LABEL.get(area, area)
        for m in self.numbers:
            x = said_credits.find(m.get('숫자 원문'), self.turns, self.need) if isinstance(m, dict) else None
            if (
                not x
                or x['구분'] is not None
                or x['상태'] not in (said_credits.NOW, said_credits.SET, said_credits.IF)
                or label
                not in (
                    m.get('영역 해석'),
                    _AREA_LABEL.get(said_credits.area_of(m.get('영역 원문')), m.get('영역 원문')),
                )
            ):
                continue
            for key in ('듣는', '들을'):
                state[key] = [(area, v) if a is None and v == x['학점'] else (a, v) for a, v in state[key]]

    def _summary(self):
        """작성 입력과 셈 규칙(rules/credit_rules)이 읽는 꼴. 학점은 글자로 적는다."""
        state = self.state
        out = {
            '들음': [[a, _plain(v)] for a, v in state['들음'].items()],
            '다 채움': state['다 채움'],
            '듣는': [[a, _plain(v)] for a, v in state['듣는']],
            '들을': [[a, _plain(v)] for a, v in state['들을']],
            '목표': [[a, _plain(v)] for a, v in state['목표'].items()],
            '물음': state['물음'],
            '나머지 다 함': state['나머지 다 함'],
            '한 학기 학점': self.per_term,
            '한 과목 학점': self.per_course,
        }
        if self.skipped:
            out['뺄 구분'] = self.skipped
        out['다 채웠는지'] = state.get('다 채웠는지')
        if state.get('이어 말함'):
            out['이어 말함'] = True
        for key in ('이어받음', '학기 수', '물은 구분', '바꿔 셈'):
            out[key] = state[key]
        moved = next((x['타과로 뺌'] for x in self.said if x.get('타과로 뺌')), None)
        if moved:
            out['타과로 뺌'] = [_plain(v) for v in moved]
        if state.get('몫 나머지'):
            out['몫 구분'], out['몫 나머지'] = state['몫 구분'], _plain(state['몫 나머지'])
        return out


def _plain(value):
    return None if value is None else format(value.normalize(), 'f')


def _area_said(m):
    """숫자 칸의 글에 나온 구분."""
    word = said_credits._AREAS.search(str(m.get('영역 원문') or m.get('숫자 원문') or ''))
    return said_credits.area_of(word[1]) if word else None


def _written(m, text):
    """고르기가 옮긴 수가 학생이 쓴 글에 있는가."""
    numbers = re.findall(r'\d+(?:\.\d+)?', str(m.get('숫자 원문') or ''))
    return not numbers or any(re.search(r'(?<![\d.])%s(?!\d|\.\d)' % re.escape(x), text) for x in numbers)


def _literal(x, turns):
    """읽은 학점 말을 학생이 쓴 글자 그대로 — 비교는 사용자 글에 있는 말만 받는다."""
    word = said_credits._AREAS.search(x['글자'])
    number = None
    if x.get('고치기 전') is not None:  # '전공 70 아니고 75'에서는 75만
        number = re.search(r'\d+(?:\.\d+)?(?:\s*학점)?\s*$', x['글자'])
    outside = (  # '타과전공 9'의 전공은 우리 전공 학점이 아님
        word
        and x['구분']
        and said_credits.area_of(word[1]) != x['구분']
        and re.search(r'타\s*(?:학\s*)?과|다른|딴|학과', x['글자'])
    )
    if outside:
        area = None
    else:
        area = word[1] if word else _area_word(x, turns)
    out = {
        '숫자 원문': number[0].strip() if number else x['글자'],
        '영역 원문': area,
        '영역 해석': _AREA_LABEL.get(x['구분'], x['구분']) if x['구분'] else None,
    }
    if amount(out['숫자 원문'])[0] != x['학점']:
        out['읽은 학점'] = x['학점']  # '3학점짜리 두 개'
    return out


def _area_word(x, turns):
    """숫자 바로 앞에 구분을 쓰지 않은 학점('전공 78학점 중에 60학점')의 구분을 학생이 쓴 말."""
    if not x['구분']:
        return None
    for text in reversed(turns):
        for word in said_credits._AREAS.findall(str(text)):
            if said_credits.area_of(word) == x['구분']:
                return word
    return None


def as_said(numbers, turns):
    """고르기가 조사를 떼고 옮긴 '교양 28학점' → 학생이 쓴 '교양은 28학점'. 그대로 두면 '사용자 글에 없음'으로 비교에서 빠진다. 성적표가 없는 대화에서만 쓴다."""
    return [
        {**m, '숫자 원문': _as_said(m.get('숫자 원문'), turns)} if isinstance(m, dict) else m for m in numbers or []
    ]


def _as_said(raw, turns):
    """글에 옮긴 그대로 있거나 찾지 못하면 옮긴 그대로."""
    parts = re.fullmatch(r'\s*([가-힣]+(?:\s[가-힣]+)?)\s*(\d+(?:\.\d+)?)(\s*학점)?\s*', str(raw or ''))
    if not parts or any(_norm(raw) in _norm(t) for t in turns):
        return raw
    pattern = re.compile(
        r'\s*'.join(re.escape(c) for c in _norm(parts[1]))
        + r'\s*(?:학점)?(?:은|는|이|가|을|를|도|만|으로)?\s*'
        + re.escape(parts[2])
        + r'(?![\d.])'
        + (r'\s*학점' if parts[3] else '')
    )
    found = next(filter(None, map(pattern.search, reversed(turns))), None)
    return found[0] if found else raw


# ---------------- 숫자를 요건에 잇기 ----------------
LEFT_CREDITS = '학생이 말한 모자란 학점 — 들은 학점으로 비교하지 않음'
IN_COURSE_NAME = '과목 이름의 번호 — 비교하지 않음'
_LEFT_AFTER = r'(?:만|정도|쯤|이나|이|가|은|는|을|를)?(?:더|아직)?(?:남|모자라|모자란|모자랄|부족|덜|못채|더?(?:들어야|필요|채워야|이수해야|따야))'


def bind_numbers(kg, numbers, turns, list_courses=False):
    """고르기의 숫자 칸 → (기준과 비교할 행, 영역 학점 계산 행, 연결 기록).
    '전공 60학점'(학생 실적)은 전공 요건과의 비교로, '교양 45학점이면 몇 학점 인정돼?'(인정 학점)는 그 영역의 학점 계산으로 간다."""
    if list_courses:
        return [], [], [{'결과': '과목 목록 요청 — 숫자 비교 안 함'}] if numbers else []
    return _Binder(kg, numbers or [], turns).result()


class _Binder:
    def __init__(self, kg, numbers, turns):
        self.kg, self.turns = kg, turns
        self.numbers = [m for m in numbers if isinstance(m, dict)]
        self.users = [_norm(t) for t in turns]
        self.names = labels(kg)
        self.by_name = {_norm(name): key for key, name in self.names.items()}
        self.observed = {}  # 요건 → 기준과 비교할 행
        self.credits = {}  # 영역 → 학점(다른 숫자가 겹치면 None)
        self.also = []  # 인정 상한에 이은 숫자를 함께 견줄 최소 요건
        self.records = []
        taken = [
            _norm(m.get('숫자 원문'))
            for m in self.numbers
            if m.get('성격') == RECORD and m.get('숫자 원문') and '학점' in str(m.get('숫자 원문'))
        ]
        self.has_taken = any(self._in_text(raw) and not self._is_planned(raw) for raw in taken)

    def result(self):
        for m in self.numbers:
            record = {'숫자 원문': m.get('숫자 원문') or '', '성격': m.get('성격')}
            self.records.append(record)
            record['결과'] = self._bind(m, record)
        if (
            self.observed
        ):  # 다른 요건도 함께 견주는 질문에서만('교양 45학점이면 몇 학점 인정돼?'처럼 상한만 물은 것은 그대로)
            for row in self.also:
                self.observed.setdefault(row['requirement'], row)
        rows = [
            {'requirement': o['requirement'], 'amount': format(o['amount'], 'f'), 'quote': o['quote']}
            for o in self.observed.values()
            if not o.get('ambiguous')
        ]
        credits = [{'area': a, 'amount': v} for a, v in self.credits.items() if v is not None]
        return rows, credits, self.records

    def _in_text(self, word):
        return any(word in text for text in self.users)

    def _is_planned(self, raw):
        """지금 듣거나 앞으로 들을 학점."""
        status = (said_credits.find(raw, self.turns) or {}).get('상태')
        return status in (said_credits.NOW, said_credits.SET, said_credits.IF, said_credits.GOAL)

    def _bind(self, m, record):
        """숫자 하나를 요건에 잇고 '결과' 글을 돌려준다. 이은 과정은 record에 적는다."""
        raw, kind = record['숫자 원문'], record['성격']
        if not raw or not self._in_text(_norm(raw)):
            return '사용자 글에 없음'
        value, how = (m['읽은 학점'], '학점') if m.get('읽은 학점') is not None else amount(raw)
        record['숫자 읽기'] = how
        if value is None:
            return '숫자를 읽지 못함'
        record['숫자'] = format(value, 'f')
        if how != '학점' and _in_course_name(self.kg, raw, self.users):
            return IN_COURSE_NAME
        found, way = self._requirements(m)
        if (
            not found
            and way in ('영역 말 없음', '영역 말이 너무 짧음')
            and kind == RECORD
            and (how == '학점' and value >= 50 or m.get('총학점'))
        ):  # 영역을 말하지 않은 '100학점 들었어'
            found, way = [self._graduation_total()], '영역 말 없는 학점 → 졸업학점'
        record['연결'] = way
        record['후보'] = found
        if len(found) != 1:
            return '요건 후보 %d개 — 비교하지 않음' % len(found)
        key = found[0]
        record['요건'] = key
        if kind == RECORD and _is_shortfall(raw, self.users):
            return LEFT_CREDITS  # '9학점 남았는데'의 9
        if kind not in (RECORD, CREDITED):
            return '%s — 비교하지 않음' % (kind or '성격 없음')
        if kind == RECORD and self.has_taken and self._is_planned(raw):
            return '지금 듣거나 앞으로 들을 학점 — 이수한 학점만 비교'
        if kind == RECORD and self._is_minimum(key):
            return self._observe(key, value, raw)
        return self._count_area(m, key, value, raw)

    def _is_minimum(self, key):
        return self.kg.nodes[key]['attrs'].get('op') == '이상'

    def _requirements(self, m):
        """숫자 칸의 영역 말과 고르기의 영역 해석으로 요건 후보를 고른다 → (요건들, 이은 방식)."""
        found, way = [], '영역 말 없음'
        area = m.get('영역 원문')
        if area and self._in_text(_norm(area)):
            found, way = link_area(self.names, area)
        pick = self.by_name.get(_norm(m.get('영역 해석'))) if m.get('영역 해석') else None
        if pick and _norm(area or '') in ('자유선택', '자선') and '잔여' not in str(m.get('영역 해석')):
            pick = None  # 졸업 잔여학점을 말한 '자유선택 7학점'을 AI융합기초 3학점과 견주지 않게
        if not pick:
            return found, way
        # 해석이 영역 말을 품은 더 좁은 요건이면(교양 → 교양 졸업학점 인정 상한) 해석을 따른다 — 같은 영역 안에서 어느 기준인지는 고르기가 읽은 뜻
        narrower = area and _norm(area) in _norm(self.names[pick])
        if not narrower and (len(found) == 1 or found and pick not in found):
            return found, way
        chosen_from = '(후보 중)' if pick in found else '(영역 안 좁힘)' if narrower and found else ''
        return [pick], '고르기 해석' + chosen_from

    def _graduation_total(self):
        """값이 가장 큰 '이상' 요건 = 졸업학점."""
        minimums = [k for k, n in requirement_nodes(self.kg).items() if n['attrs'].get('op') == '이상']
        return max(minimums, key=lambda k: self.kg.nodes[k]['attrs']['value'])

    def _observe(self, key, value, raw):
        if key in self.observed and self.observed[key]['amount'] != value:
            self.observed[key]['ambiguous'] = True
            return '같은 요건에 다른 숫자 — 비교하지 않음'
        self.observed.setdefault(key, {'requirement': key, 'amount': value, 'quote': raw})
        return '기준과 비교'

    def _count_area(self, m, key, value, raw):
        """인정 학점이거나 상한 요건에 이은 숫자 → 그 영역의 최소·상한·합계 계산(펼치기의 credit_compare)."""
        kg = self.kg
        area = next((a for a in kg.sources(key, '요건') if kg.nodes[a]['kind'] == '영역'), None)
        if area is None or value % 1:
            return '영역 없음·소수 — 비교하지 않음'
        if area in self.credits and self.credits[area] != int(value):
            self.credits[area] = None
            return '같은 영역에 다른 숫자 — 비교하지 않음'
        self.credits.setdefault(area, int(value))
        # '교양34'를 인정 상한으로 이었어도, 학생이 쓴 영역 말과 이름이 같은 '이상' 요건(최소 34학점)과 함께 견준다
        word = m.get('영역 원문')
        base = link_area(self.names, word)[0] if word and m.get('성격') == RECORD else []
        if len(base) == 1 and base[0] != key and self._is_minimum(base[0]):
            self.also.append({'requirement': base[0], 'amount': value, 'quote': raw})
        return '영역 학점 계산(%s)' % kg.name(area)


def _is_shortfall(raw, users):
    """'전공 9학점 남았는데'·'3학점만 남았고' — 들은 학점이 아니라 모자란 학점."""
    if re.search(r'남|모자|부족', raw):
        return True
    pattern = r'(?<!\d)' + re.escape(_norm(raw)) + '(' + _LEFT_AFTER + ')?'
    uses = [m for text in users for m in re.finditer(pattern, text)]
    return bool(uses) and all(m[1] for m in uses)


def _in_course_name(kg, raw, users):
    """'대학영어1 F인데'의 1 — 단위 없는 숫자가 번호가 붙은 과목 이름의 일부로만 나오면 학점이 아니다."""
    number = _norm(raw)
    if not re.fullmatch(r'\d', number):
        return False
    plain_names = [re.sub(r'\(.*?\)', '', c['name']) for c in kg.courses.values()]
    stems = [re.sub(r'[\dIVX]+$', '', _norm(n)) for n in plain_names if re.search(r'[\dIVXⅠ-Ⅹ]+$', n.strip())]
    stems = [s for s in stems if len(s) >= 2]

    def is_name(word):
        return len(word) >= 2 and any(
            s.startswith(word) or word.endswith(s) or len(word) >= 3 and word in s for s in stems
        )

    uses = [m for text in users for m in re.finditer(r'([가-힣A-Za-z]*)(?<!\d)' + number + r'(?!\d)', text)]
    return bool(uses) and all(is_name(m[1]) for m in uses)
