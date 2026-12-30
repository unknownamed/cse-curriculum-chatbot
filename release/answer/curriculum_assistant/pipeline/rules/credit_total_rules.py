"""학생이 말한 학점으로 졸업되는지 물었을 때('교양 34, 전필 전부, 전선 57, 자유선택 18 들었어. 졸업돼?').

졸업 가능 여부는 판정하지 않는다. 말한 것을 기준과 견준 값과, 말하지 않아 확인하지 못한 요건을 함께 준다.
다른 파일은 credit_rules를 거쳐 부른다."""

import re
from dataclasses import dataclass

from ..understanding import credit_observations
from . import requirement_rules
from .shared import (
    ANSWER_FIRST,
    PEOPLE,
    answer_with,
    courses_in_order,
    credit_cap,
    flat,
    is_current_curriculum,
    number_text,
    ordinary,
    required_credits,
)

GRADUATION_CREDITS = 130

# 구분마다의 학점을 모두 말했을 때

_PART = re.compile(
    r'(교양|전공\s*필수|전필|전공\s*선택|전선|자유\s*선택|자선|졸업\s*잔여(?:학점)?|전공)\s*(?:학점\s*)?(?:은|는|이|을|를|에|만)?\s*(?:딱\s*)?(\d{1,3})(?!\s*(?:과목|개|회|번|학번|학년|학기|년))\s*(?:학점)?'
)

_ALL_MUST = re.compile(
    r'(?:전필|전공\s*필수)\s*(?:은|는|이|을|를)?\s*(?:(?:9|아홉)\s*(?:과목|개)\S{0,2}\s*)?(?:(?:균형\s*교양|균교)?\s*(?:네\s*|4\s*개\s*)?영역\S{0,2}\s*)?(?:다|모두|전부|싹)'
)

_NO_FREE = re.compile(
    r'(?:자유\s*선택|자선)\s*(?:은|는|을|를|과목)?\s*(?:따로\s*)?(?:들은\s*(?:거|건|것|게)(?:은|는)?\s*)?(?:하나도\s*)?(?:없|안\s*(?:듣|들|해도|하고|했)|0)'
)

_FULL_NAMES = {
    '전필': '전공필수',
    '전선': '전공선택',
    '자선': '자유선택',
    '졸업잔여학점': '자유선택',
    '졸업잔여': '자유선택',
}


def breakdown(text):
    """한 글에서 구분마다 말한 이수 학점 → {'교양', '전공', '전공필수', '전공선택', '자유선택': 학점}. 전공필수를 '다' 들었다고 하면 '모두'.
    괄호 안(교양의 속)은 뺀다. 이수한 학점이 아니면 {}, 같은 구분을 두 번 말하면 None."""
    text = re.sub(r'\([^()]*\)', ' ', str(text))
    if re.search(r'남[았은]|부족|모자|더\s*들어야|친구|선배|후배|동기', text.split('?')[0]) and not re.search(
        r'들었|이수했|채웠', text
    ):
        return {}
    out = {}
    for m in _PART.finditer(text):
        part = flat(m[1])
        part = _FULL_NAMES.get(part, part)
        if re.match(r'\s*(?:이상|까지|기준|넘|중)', text[m.end() :]):
            return {}
        if part in out:
            return None
        out[part] = int(m[2])
    if _NO_FREE.search(text):
        out['자유선택'] = 0
    if '전공필수' not in out and _ALL_MUST.search(text):
        out['전공필수'] = '모두'
    return out


def _latest_breakdown(said):
    """최근 말에서 구분별 학점 → (학점, 앞 말을 이었는가). 앞의 값을 일부만 바꾼 가정이면('만약 자유선택은 안 듣고 전선을 75 들었으면') 앞 값에 덮어쓴다."""
    now = breakdown(said[-1])
    if not now:
        return None, False
    if re.search(r'만약|만일|대신|(?:들었|이수했|바꾸|하)\S{0,2}면|그럼|그러면', str(said[-1])):
        for text in reversed(said[:-1][-3:]):
            before = breakdown(text)
            if before and len(before) >= 3:
                return dict(before, **now), True
    return now, False


@dataclass
class _Compared:
    """말한 구분별 학점을 기준과 견준 것."""

    general: float  # 교양
    major: float
    must: float | None  # 전공필수(말하지 않았으면 None)
    choice: float | None  # 전공선택(말하지 않았으면 None)
    free: float  # 자유선택
    need: dict
    cap: float

    @property
    def total(self):
        """졸업학점으로 인정되는 합계(교양은 상한까지)."""
        return min(self.general, self.cap) + self.major + self.free

    @property
    def left(self):
        """졸업학점까지 남은 학점."""
        return max(0, GRADUATION_CREDITS - self.total)

    @property
    def excess(self):
        """기준을 넘겨 졸업 잔여학점을 채우는 데 셀 교양·전공 학점."""
        return max(0, min(self.general, self.cap) - self.need['교양']) + max(0, self.major - self.need['전공'])

    @property
    def free_lack(self):
        """넘긴 교양·전공까지 세고도 모자란 졸업 잔여학점."""
        return max(0, self.need['자유선택'] - self.free - self.excess)

    @property
    def lacks(self):
        """기준에 모자란 구분 {구분: 모자란 학점}."""
        had = {'교양': self.general, '전공': self.major, '전공필수': self.must, '전공선택': self.choice}
        gaps = {part: max(0, self.need[part] - v) for part, v in had.items() if v is not None}
        return {part: v for part, v in gaps.items() if v}

    @property
    def lacks_text(self):
        """모자란 구분을 이어 적은 말."""
        return _credits_list(self.lacks.items())

    @property
    def sum_text(self):
        """'교양 34 + 전공 78(전공필수 21 + 전공선택 57) + 자유선택 18 = 130학점'."""
        inside = ''
        if self.must is not None and self.choice is not None:
            inside = '(전공필수 %s + 전공선택 %s)' % (number_text(self.must), number_text(self.choice))
        return '교양 %s%s + 전공 %s%s + 자유선택 %s = %s학점' % (
            number_text(self.general),
            '(42까지 인정)' if self.general > self.cap else '',
            number_text(self.major),
            inside,
            number_text(self.free),
            number_text(self.total),
        )


def _credits_list(parts):
    """'교양 4학점, 전공 18학점'."""
    return ', '.join('%s %s학점' % (part, number_text(v)) for part, v in parts)


def whole(kg, user, sel, said):
    """'교양 34, 전필 9과목 전부, 전선 57, 자유선택 18 들었어. 졸업돼?' — 구분을 모두 말했으면 다 더해 졸업 요건과 견준 값 하나로 답한다."""
    question = str(said[-1])
    got, carried = _latest_breakdown([str(x) for x in said])
    if (
        not got
        or not re.search(r'졸업|130|몇\s*학점|얼마나|부족|모자|남|충족|되|돼|된|됐|으면\s*\?*$', question)
        or sel.get('route') not in ('LOOKUP', 'PERSONAL', 'CLARIFY')
        or not is_current_curriculum(kg, sel)
        or re.search(
            r'(?:더한|합한|합친)\s*(?:거|것|값)|편입|전과(?!목)|재입학|복수|부전공|듣는\s*중|이번\s*학기|신청',
            ' '.join(map(str, said[-2:])),
        )
    ):
        return user
    compared = _compare(kg, got)
    if not compared:
        return user
    unsaid, too_few = _course_requirements_unsaid(
        ' '.join(map(str, said[-2:] if carried else [question])), got.get('전공필수') == '모두'
    )
    if too_few:
        return user
    row = {
        '계산': '말씀하신 구분별 학점을 모두 더해 졸업 요건과 견준 것',
        '답': _compared_text(compared, unsaid),
    }
    needed = compared.need['자유선택']
    if compared.excess and needed > compared.free:
        sel['넘긴 학점으로 셈'] = True
        row['졸업 잔여학점'] = '자유선택 %s + 기준을 넘긴 교양·전공 %s = %s학점(기준 %s학점)' % (
            number_text(compared.free),
            number_text(compared.excess),
            number_text(compared.free + compared.excess),
            number_text(needed),
        )
    if not compared.left and not compared.lacks and not compared.free_lack:
        row['덧붙일 말'] = '학점 요건을 견준 값이고 졸업 확정은 아님'
    return dict(
        {k: v for k, v in user.items() if k in ('질문', '처리', '앞 대화')},
        **{
            '질문 풀이': '%s — 말한 학점으로 졸업 요건이 채워지는지 묻는다. %s' % (question.strip(), ANSWER_FIRST),
            '계산': [row],
        }
    )


def _compare(kg, got):
    """breakdown의 결과를 기준과 견준다. 교양·전공·자유선택 가운데 모르는 것이 있거나 말한 수끼리 맞지 않으면 None."""
    need = required_credits(kg)
    must, choice = got.get('전공필수'), got.get('전공선택')
    if must == '모두':
        must = need['전공필수']
    major = got.get('전공')
    if must is not None and choice is not None:
        if major not in (None, must + choice):
            return None
        major = must + choice if major is None else major
    if got.get('교양') is None or major is None or got.get('자유선택') is None:
        return None
    return _Compared(got['교양'], major, must, choice, got['자유선택'], need, float(credit_cap(kg)))


def _course_requirements_unsaid(text, all_must):
    """→ (학점만으로는 알 수 없는데 학생이 말하지 않은 과목 요건, 말한 기초·균형교양 학점이 기준에 모자라는가)."""
    areas = re.search(
        r'(?:네|4)\s*(?:개\s*)?영역\s*(?:은|을|을)?\s*(?:다|모두|전부)|영역\s*(?:은|을|도)?\s*(?:다|모두|전부)\s*(?:채|들|했)',
        text,
    )
    basic = re.search(r'기초\s*(?:교양)?\s*(\d+)', text)
    balanced = re.search(r'균형\s*(?:교양)?\s*(\d+)', text)
    unsaid = []
    if not areas:
        unsaid.append('균형교양 4개 영역')
    if not basic:
        unsaid.append('기초교양 영역별 과목')
    if not all_must:
        unsaid.append('전공필수 9과목(졸업논문·심층상담 포함)')
    return unsaid, bool(basic and int(basic[1]) < 9 or balanced and int(balanced[1]) < 12)


def _compared_text(c, unsaid):
    """견준 결과의 답. 구분마다 모자란 몫이 합계의 부족보다 크면 그 몫을, 아니면 합계의 부족을 앞에 쓴다."""
    lacks = c.lacks
    by_part = lacks.get('교양', 0) + max(lacks.get('전공', 0), lacks.get('전공필수', 0) + lacks.get('전공선택', 0))
    if c.left and by_part > c.left:
        return '%s학점 더 필요 — %s. 합계로는 130학점까지 %s학점이 모자라지만 %s이 모자라서 그만큼은 들어야 함' % (
            number_text(by_part),
            c.sum_text,
            number_text(c.left),
            c.lacks_text,
        )
    if c.left:
        text = '%s학점 더 필요 — %s, 졸업학점 130학점까지 %s학점 모자람' % (
            number_text(c.left),
            c.sum_text,
            number_text(c.left),
        )
        return text + _where_to_fill(c)
    if lacks or c.free_lack:
        return '아직 모자람 — 졸업학점은 채웠지만(%s) %s 모자람' % (
            c.sum_text,
            c.lacks_text or '졸업 잔여학점 %s학점' % number_text(c.free_lack),
        )
    text = ''
    if c.general > c.cap:
        text = '말씀하신 학점 가운데 졸업학점으로 인정되는 것은 %s학점 — 교양은 42학점까지만 인정되므로 말씀하신 교양 %s학점에서 %s학점은 빠짐. ' % (
            number_text(c.total),
            number_text(c.general),
            number_text(c.general - c.cap),
        )
    text += '말씀하신 내용이 맞다면 %s요건은 모두 충족 — %s' % ('확인한 학점 ' if unsaid else '', c.sum_text)
    if unsaid:
        return text + '. 말씀에 없어 따로 확인할 것: ' + ', '.join(unsaid)
    return text + '(교양 34·전공 78·전공필수 21·전공선택 57·졸업학점 130 모두 채움)'


def _where_to_fill(c):
    """합계에서 모자란 학점을 어느 구분으로 채워야 하는지."""
    if c.lacks:
        parts = list(c.lacks.items())
        if c.free_lack and sum(c.lacks.values()) + c.free_lack == c.left:
            parts.append(('졸업 잔여학점(자유선택)', c.free_lack))
        return '. 구분별로는 ' + _credits_list(parts) + '이 모자람'
    room = max(0, c.cap - c.general)
    if room < c.left:
        general = '(교양은 42학점까지 인정되므로 %s학점까지만)' % number_text(room)
        general = general.replace('까지 인정되므로 0학점까지만)', '까지 인정되어 더 들어도 안 됨)')
    else:
        general = '(교양도 됨)'
    return '. 교양·전공 기준은 채웠으므로 남은 %s학점은 전공이나 자유선택으로 채우면 됨%s' % (
        number_text(c.left),
        general,
    )


def sure(kg, user, sel, said, judged):
    """'(교양 36 전공 80 자유선택 14, 전필·영역 다 채움) 그럼 졸업 확정이네 ㅋㅋ' — 앞에서 말한 학점으로 요건이 모두 찼으면, 그렇다는 것과 확정은 아니라는 것을 함께 답한다."""
    question = said[-1]
    if (
        judged
        or len(said) < 2
        or len(flat(question)) > 20
        or not re.search(r'확정|졸업\s*(?:이네|각|가능|되는|된|하는)|끝난|다\s*된', question)
    ):
        return user
    before = whole(kg, user, dict(sel, route='LOOKUP'), said[:-1])
    row = (before.get('계산') or [{}])[0] if before is not user else {}
    text = str(row.get('답') or '')
    if '요건은 모두 충족' not in text:
        return user
    return answer_with(
        user,
        '말씀하신 내용으로 졸업이 확정되는지',
        '확정은 아님 — ' + text,
        '말한 내용으로 졸업이 확정되는지 묻는다',
        확정이라고_할_수_없는_까닭='학점과 과목 요건만 견준 값이고, 자료에 없는 요건(평점, 졸업 심사 절차 등)은 확인할 수 없음',
        졸업_잔여학점=row.get('졸업 잔여학점'),
    )


# 졸업 여부를 물으며 일부만 말했을 때


def _is_compared(row):
    """'프로그램이 확정한 값' 가운데 말한 학점(또는 그 합)을 기준과 견준 줄인가."""
    return '학생이 말한 학점' in row or '학생이 말한 학점의 합' in row


def unconfirmed(kg, rows, sel, route):
    """졸업 여부를 물으며 학점을 말한 질문에, 말하지 않아 비교하지 못한 요건의 이름을 준다. 말한 것 가운데 모자란 것이 있으면 '지금 그대로는 못 채움'까지, 없으면 판정하지 않는다고 적는다."""
    overview = kg.by_role('grad_overview')
    if (
        route != 'PERSONAL'
        or not overview
        or overview not in (sel.get('nodes') or [])
        or not any('학생이 말한 학점' in r for r in rows)
    ):
        return []
    done = {r.get('요건') for r in rows if _is_compared(r)}
    names = []
    for edge in kg.out[overview]:
        node = kg.nodes[edge['dst_node']]
        if node['kind'] == '영역':
            names.append('%s 과목별 이수' % node['name'])
        elif node['kind'] == '요건' and (
            credit_observations.label(node) not in done or node['attrs'].get('unit') != '학점'
        ):
            names.append(node['name'])  # 과목 수 요건('균형교양 4개 영역…')은 학점을 비교했다고 지우지 않는다
    if not names:
        return []
    row = {'확정한 것': '학생이 말하지 않아 확인하지 못한 졸업요건', '이름': names}
    short = [r.get('요건') for r in rows if _is_compared(r) and r.get('결과') == '부족']
    if short:
        row['말한 학점 그대로일 때'] = '졸업요건을 아직 채우지 못함(부족한 것: %s)' % ', '.join(dict.fromkeys(short))
    else:
        row['졸업 가능 여부'] = '판정하지 않음'
    return [row]


_ALL_IF = re.compile(
    r'(?:(?<![가-힣])(?:이|그|저|요)(?:거|것)(?:들)?만|(?:남은|남아\s*있는|부족한|모자란|안\s*채운|못\s*채운|빠진|비어\s*있는)\s*(?:거|것|건|걸|게|학점|요건|과목|부분|조건)\S{0,2}|나머지\S{0,2}|(?:졸업\s*)?(?:요건|조건|기준)\S{0,2}|(?<![가-힣])(?:다|전부|모두|싹))\s*(?:(?:다|전부|모두|싹|마저|더|이제|이번에|만)\s*)*'
    r'(?:채우|채워지|들으|이수하|수강하|하|끝내|끝나|맞추|맞춰지|충족하|충족되|충족시키|해결하|해결되|메우)면'
)

_GRAD_SURE = re.compile(
    r'졸업\s*(?:은|이|도|을)?\s*(?:(?:바로|무조건|그냥|진짜|확실히|100\s*%?\s*(?:프로|퍼)?)\s*)*(?:확정|확실|보장|되|돼|된|될|가능|할\s*수\s*있|하는\s*(?:거|것|건)|문제\s*없|이(?:야|지|죠|에요|네|겠)|인(?:가|거|건)|임(?![가-힣]))'
)

_SOME_PART = re.compile(
    r'교양|균교|기교|확교|전공|전필|전선|잔여|졸잔|자유\s*선택|자선|영역|심화|논문|현장\s*실습|캡스톤|영어|평점|인증|\d|몇|얼마|얼만|언제|어떻|왜|뭐|뭘|무엇|무슨|어떤|어디|조기|유예|전과|편입|복전|부전|복수|연계|융합|학기|방학|재수강|못\s*(?:채|들|하)|안\s*(?:채우|들으|하)면'
)


def if_all_done(kg, note, sel, compared):
    """'그럼 이거 다 채우면 졸업 확정이지?' — 다 채워도 남는 것(과목·영역 요건, 원문이 정하지 않은 졸업 기준)을 첫 값으로 준다. 지금 학점의 비교 행과 그 처리 줄(compared)은 뺀다.
    한 구분·과목만 채운다는 말, 학점을 말하며 묻는 말, 다른 사람·이전 학번·편입생처럼 유형을 밝힌 학생은 다루지 않는다. 성적표가 없는 대화만."""
    question = re.sub(r'단일\s*전공', ' ', str(note.get('질문') or ''))
    total, overview = requirement_rules.requirement_table(kg).get('졸업학점'), kg.by_role('grad_overview')
    if (
        not _ALL_IF.search(question)
        or not _GRAD_SURE.search(question)
        or _SOME_PART.search(question)
        or PEOPLE.search(question)
        or courses_in_order(kg, question)
        or not total
        or not overview
        or not ordinary(kg, sel)
    ):
        return note
    unsettled = [
        str(c.get('세부') or c.get('관계'))
        for relation in ('이수 의무', '최소 재학 학기')
        for c in kg.claims.get(total) or []
        if c.get('관계') == relation and c.get('해결') == '원문이 정하지 않음'
    ]
    by_course = []
    for node in (kg.nodes[edge['dst_node']] for edge in kg.out[overview]):
        if node['kind'] == '영역':
            by_course.append('%s 과목별 이수' % node['name'])
        elif node['kind'] == '요건' and node['attrs'].get('unit') != '학점':
            by_course.append(node['name'])
    if not unsettled or not by_course:
        return note
    rows = note.get('프로그램이 확정한 값') or []
    now = [r for r in rows if isinstance(r, dict) and _is_compared(r)]
    others = [r for r in rows if r not in now]
    out = {k: v for k, v in note.items() if k != '프로그램이 확정한 값' and not (k == '처리' and v == compared)}
    if others:
        out['프로그램이 확정한 값'] = others
    row = {
        '계산': '다 채우면 졸업이 확정되는지',
        '답': '확정이라고 할 수 없음 — 학점뿐 아니라 과목 요건(%s)도 모두 채워야 하고, 그래도 원문이 정하지 않아 이 챗봇이 확인할 수 없는 것(%s)이 남음%s'
        % (
            ', '.join(by_course),
            ', '.join(unsettled),
            '. 이 대화의 학점 비교는 학생이 말한 학점을 기준과 견준 것일 뿐임' if now else '',
        ),
    }
    short = _short_of(now)
    if short:
        row['채워야 할 학점(말한 학점으로 지금 모자란 것)'] = short
    return dict(out, **{'계산': [row] + list(note.get('계산') or [])})


def _short_of(rows):
    """비교 행에서 모자란 것만 '교양 4학점, 전공 18학점'으로. 전공필수·전공선택을 따로 적으면 그 합은 적지 않는다."""
    short = {str(r.get('요건')): r for r in rows if r.get('결과') == '부족' and r.get('부족 학점')}
    return ', '.join(
        '%s %s학점' % (name, r['부족 학점'])
        for name, r in short.items()
        if not set(r.get('합한 요건') or ['']) <= set(short)
    )
