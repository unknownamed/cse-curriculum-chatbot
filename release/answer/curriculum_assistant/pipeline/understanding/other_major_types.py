"""단일전공이 아닌 학생(부전공·복수전공·연계·융합전공)이나 다른 학과 학생의 요건을 묻는 질문을 범위 밖 안내로 돌린다. 모델을 부르지 않는다.

그대로 두면 단일전공의 값을 그 학생의 요건으로 답하게 된다. stages/understand가 고르기 뒤에 notice를 부른다.
전공유형의 이름과 이 교육과정에 적용되는지는 그래프에서 읽는다. 단일전공 학생이 견주어 묻거나 자기 경우를 묻는 말은 두고 답한다.
정한 까닭은 sel['other_type']에 남긴다."""

import re

from ..rules import student_type_rules

OWN_RECORD = ('본인 기록', '둘 다')  # 이수 내역을 넣은 학생 본인에 대한 질문


def notice(kg, sel, utterance):
    """범위 밖 안내로 돌릴 질문이면 처리 방식(route)을 바꾼다."""
    text = str(utterance or '')
    if sel.get('질문 대상') in OWN_RECORD:
        if sel.get('route') in ('LOOKUP', 'NO_EVIDENCE', 'PERSONAL', 'CLARIFY'):
            _notice_what_if(kg, sel, text)
        return
    if sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE'):
        return
    if _other_department(text) and not _names_other_departments(kg, sel):
        sel['other_type'] = {'원래 처리': sel['route'], '전공유형': [], '다른 학과': True}
        sel['route'] = 'OUT_OF_SCOPE'
        return
    types = [i for i in sel.get('nodes') or [] if i in kg.nodes and kg.nodes[i]['kind'] == '전공유형']
    if not types:
        types = _asked_type(kg, sel, text)
    if not types or any(kg.applies(i) for i in types):
        return
    if _says_not_doing(kg, sel, text, types):
        sel['nodes'] = [n for n in sel['nodes'] if n not in types]
        sel['뺀 전공유형'] = types
        return
    if _names_our_type(kg, text):
        return
    sel['other_type'] = {'원래 처리': sel['route'], '전공유형': [kg.nodes[i]['name'] for i in types]}
    sel['route'] = 'OUT_OF_SCOPE'


def _flat(text):
    """빈칸을 뗀 글."""
    return ''.join(str(text or '').split())


def _other_types(kg):
    """이 교육과정에 적용되지 않는 전공유형의 (항목 ID, 이름)들. 이름은 항목 이름의 괄호 안에서 읽는다('…(부·복수·연계)' → 부전공, 복수전공, 연계전공)."""
    for i, n in kg.nodes.items():
        if n['kind'] != '전공유형' or kg.applies(i):
            continue
        inside = re.search(r'\(([^)]*·[^)]*)\)', n['name'])
        for x in re.findall(r'[가-힣]{2,3}', inside[1] if inside else ''):
            yield i, x if x.endswith('전공') else x + '전공'


def _asked_type(kg, sel, text):
    """고르기가 전공유형 항목을 고르지 않았을 때, 말로 물은 전공유형."""
    found = _doing(kg, sel, text)
    if found or _our_side(kg, text):
        return found
    return _doing(kg, sel, _long(kg, text), can_take=True)


def _long(kg, text):
    """'복전하는 사람도 졸논 들어야돼?' — 줄인 전공유형(복전·부전)을 제 이름으로 푼 글."""
    out = text
    for _, name in _other_types(kg):
        if len(name) <= 4:
            out = re.sub(r'(?<![가-힣])%s전(?!공)' % name[0], name, out)
    return out


# ---------------- 그 전공유형 학생의 요건을 물었는가 ----------------
_NEED = re.compile(r'들어야|이수해야|이수하여야|채워야|필요|몇학점|이수하는')
# '경영 복전하면 경영학의이해 못 들어?' — 들을 수 있는지도 그 유형의 기준을 물은 말이다('복수전공을 이수할 수 있는지'처럼 전공유형 자체를 묻는 말은 아니다)
_CAN_TAKE = re.compile(
    r'(?<!전공)(?<!전공을)(?:수강(?:신청)?|이수)(?:이|을|를)?(?:할수(?:있|없)|가능|불가|제한|금지)|들을수(?:있|없)'
)
# '저도', '컴공생은' — 자기나 단일전공 학생을 함께 말한 것
_OURS_TOO = re.compile(
    r'(?<![가-힣])(?:저|나|본인)도(?![가-힣])|(?:컴공생|컴공\s*학생|컴퓨터공학과\s*(?:단일전공\s*)?학생|단일전공\s*(?:학생|생)|일반\s*학생)(?:도|이|가|은|는)'
)


def _doing(kg, sel, text, can_take=False):
    """'부전공 하면 그거 말고 또 뭐 들어야 돼요?' — 풀이가 '(그 전공유형)을 할 경우 … 이수해야 하는지'이면 그 유형의 [항목 ID], 아니면 [].
    can_take면 들을 수 있는지 물은 말도 본다. 표시(※)의 뜻이나 표시된 과목을 묻는 질문, 부전공을 그만둔 학생의 질문은 아니다."""
    reading, said = _flat(sel.get('question_resolved')), _flat(text)
    if re.search(r'표시|※|포기|중도|그만|취소', reading + said):
        return []
    if not (_NEED.search(reading) or (can_take and _CAN_TAKE.search(reading))):
        return []
    for i, name in _other_types(kg):
        if name in said and not _asks_as_ours(name, text, reading) and _reads_as_doing(name, reading):
            return [i]
    return []


def _asks_as_ours(name, text, reading):
    """단일전공 학생이 물은 말인가: '복수전공 아니면 전공 몇 학점?', '부전공생만 듣는 과목을 저도 들어야 해요?'.
    '복수전공 하면 저는 전공 몇 학점?'처럼 본인이 그 유형을 한다고 말한 것은 아니다."""
    said = _flat(text)
    if re.search(name + r'(?:학생|생|자)?(?:이|가|을|를)?(?:아닌|아니|말고|제외|빼고|안하)', said):
        return True
    if re.search(name + r'(?:학생|생|자)?(?:이|가|을|를)?(?:아닌|아니|말고|제외|하지않)', reading):
        return True
    ours, at = _OURS_TOO.search(text), re.search(r'\s*'.join(name), text)
    if not ours or not at or not 0 <= ours.start() - at.end() <= 34:
        return False
    return not re.search(
        name
        + r'(?:을|를|으로|로)?(?:신청)?(?:하면|하려면|한다면|할때|하게되면|하고싶|하는데|하는중|하고있|했는데|했어|했거든|할건데|할거라|할거거든|할예정|하려는데|하려고|중인데|중이|신청했|신청할|합격|됐는데|된상태)',
        said,
    )


def _reads_as_doing(name, reading):
    """풀이가 '부전공생은 …', '부전공을 할 경우 …', '부전공으로 경영학을 이수하는 …' 꼴인가."""
    return any(
        re.search(name + tail, reading)
        for tail in (
            r'(?:을|를|으로|로)?(?:신청)?(?:한|하는|할|중인|했던)?(?:학생|생|자|이수자|신청자)(?:이|가|은|는|의|에게|도|들)',
            r'(?:을|를|으로|로)?(?:할|하는|하면|하려면|한다면|이수할|이수하는|이수하면|이수하려면|신청할|신청하면)(?!지)',
            r'(?:으로|로)[가-힣]{2,12}?(?:을|를)?(?:이수|신청|병행)?(?:할|하는|하면|하고있|하려면|한다면|중인)(?!지)',
        )
    )


# ---------------- 단일전공 학생의 질문 ----------------
_FOLK = r'(?:친구|선배|후배|동기|동생|언니|오빠|누나|형|애|사람|학생|분|생|자)(?:들|님)?'
_HEARD = r'(?:다|라|자|냐)(?:던데|는데|길래|더라|던|며|면서|고\s*(?:하|했|해|들|그))|(?:[된한간본온란]|있|없|이)대(?:요|서)?(?![가-힣])|래(?:요|서)(?![가-힣])'
_MYSELF = r'(?<![가-힣])(?:(?:나|저|우리|저희|본인)(?:는|도|은|한테|에게)?|난|전|우린|저흰|내가|제가|(?:컴공|컴퓨터\s*공학과|단일\s*전공)\S{0,3})(?![가-힣])'


def _our_side(kg, text):
    """전공유형을 말했지만 단일전공 학생이 자기 경우를 묻는 말인가:
    하지 않는다('복전 생각 없는데'), 그 사람들만 되는지('복전하는 사람만 …'), 그 사람과 견주기('복전하는 친구는 …던데 나는?'),
    그 사람이 전한 말이 맞는지('복전하는 선배가 …다던데 진짜야?')."""
    doing = r'\s*(?:을|를)?\s*(?:하고\s*있는|신청한|이수하는|하려는|하는|한|할|중인)?\s*'
    for m in re.finditer(student_type_rules.type_words(kg), text):
        rest, before = text[m.end() :], text[: m.start()]
        not_doing = (
            re.match(student_type_rules.NOT_TYPE, rest)
            or re.match(doing + r'(?:생각|계획|마음|예정|의향|관심)\S{0,2}\s*(?:없|아니|아닌|안)', rest)
            or re.match(
                doing + r'(?:거|것|건|게|경우|%s)(?:이|가|은|는|을|를)?\s*(?:아니|아닌|말고|빼고|제외|외에)' % _FOLK,
                rest,
            )
        )
        only_them = re.match(doing + _FOLK + r'만(?![가-힣])', rest)
        told_by_them = re.match(doing + _FOLK + r'(?:이|가)\s', rest) and re.search(_HEARD, rest)
        if not_doing or only_them or told_by_them:
            return True
        other = re.match(doing + _FOLK + r'(?:은|는|이|가|도|의|처럼|이랑|랑|하고|과|와|보다)?(?=\s)', rest)
        about_other = other or re.search(
            r'(?:친구|선배|후배|동기|동생|언니|오빠|누나|애)(?:들|님)?(?:은|는|이|가|도)\s+(?:\S+\s+)?$', before
        )
        if about_other and re.search(_MYSELF, rest[other.end() :] if other else rest):
            return True
    return False


def _says_not_doing(kg, sel, text, types):
    """'복수전공 안 하면 전공 몇 학점?' — 다른 전공유형을 함께 골랐지만 모두 하지 않는다고 말했고, 단일전공의 요건도 골랐다."""
    said = [m.end() for m in re.finditer(student_type_rules.type_words(kg), text)]
    if not said or not all(re.match(student_type_rules.NOT_TYPE, text[end:]) for end in said):
        return False
    if student_type_rules.other_student(text):
        return False
    return any(
        n in kg.nodes and n not in types and kg.applies(n) and kg.nodes[n]['kind'] == '요건'
        for n in sel.get('nodes') or []
    )


def _names_our_type(kg, text):
    """이 교육과정에 적용되는 전공유형('단일전공')을 말해 견주어 물었는가."""
    department = _flat(kg.curriculum.get('학과'))
    names = [_flat(n['name']) for i, n in kg.nodes.items() if n['kind'] == '전공유형' and kg.applies(i)]
    return any(x and x in _flat(text) for name in names for x in (name, name.replace(department, '')))


# ---------------- 다른 학과 학생 ----------------
_PERSON = re.compile(
    r'(?<![가-힣])([가-힣]{1,10}?)(?:학과|학부|과)\s*(?:에\s*)?(?:다니는\s*)?(?:친구|동기|선배|후배|동생|학생|학우|사람|애)(?:들|님|분)?\s*(?:도|은|는|의|한테도|한테는|에게도|에게는|경우)(?![가-힣])'
)


def _other_department(text):
    """'영문과 친구도 이 기준 똑같이 적용돼?' — 다른 학과 사람에게 요건이 적용되는지 묻는 말인가.
    '기계과 친구는 60이라는데 우리는?'처럼 그 사람 말을 전하며 우리 쪽을 묻는 말은 아니다."""
    m = _PERSON.search(text)
    if not m or re.search(
        r'컴퓨터|컴공|(?:우리|저희|본|같은|이|그|무슨|어느|어떤|몇|한)$|^(?:결|효|성|교|공|학|사|전|컴|울|본|자)$', m[1]
    ):
        return False
    rest = text[m.end() :]
    asks_need = re.search(
        r'적용|들어야|이수해야|채워야|따야|필요|몇\s*학점|똑같|같은\s*(?:기준|조건|요건)|졸업\s*(?:요건|학점|조건)|면제',
        rest,
    )
    asks_us = re.search(
        r'(?<![가-힣])(?:우리|저희|나|난|내|저|전|제|컴공|컴퓨터공학과)(?:는|은|도|가|이|한테|에게|의)?(?![가-힣])|(?:그러|라|다|냐|자)(?:던데|는데|길래|고\s*(?:하|했|해|들|그))|(?:대요|래요|대서|래서)',
        rest,
    )
    return bool(asks_need) and not asks_us


def _names_other_departments(kg, sel):
    """학과별 수강제한·야간학과 예외처럼 원문이 다른 학과를 말한 규정을 골랐는가 — 그대로 답한다."""
    return any(
        (kg.nodes.get(n) or {}).get('kind') == '규정' and (kg.targets(n, '대상 과목') or not kg.applies(n))
        for n in sel.get('nodes') or []
    )


# ---------------- 이수 내역을 넣은 학생이 '복전하면?'을 물을 때 ----------------
def _notice_what_if(kg, sel, text):
    """'복전하면 이 남은 학점 줄어?' — 아직 하지 않는 전공유형을 하면 무엇이 달라지는지 물으면 규정 질문으로 바꿔 범위 밖을 안내한다."""
    found = _what_if(kg, text)
    if found:
        names = [kg.nodes[i]['name'] for i in found]
        sel['other_type'] = {'원래 처리': sel['route'], '전공유형': names, '하면': True}
        sel['route'], sel['질문 대상'], sel['nodes'], sel['courses'] = 'OUT_OF_SCOPE', '규정', found, []


def _what_if(kg, text):
    """'하면 달라지는지'를 물은 전공유형의 [항목 ID], 아니면 []. 이미 그 유형을 하고 있다는 학생은 여기서 다루지 않는다."""
    if re.search(r'포기|취소|그만|중도|표시|※|단일\s*전공', text):
        return []
    for i, name in _other_types(kg):
        words = [r'\s*'.join(name)] + ([name[0] + '전'] if len(name) == 4 else [])
        m = re.search(
            r'(?<![가-힣])(?:%s)(?:으로|로|을|를|도|까지)?\s*(?:신청|시작|추가|병행|선택|이수|같이|함께|붙여서?)?\s*(?:하면|한다면|하게\s*되면|들어가면|신청하면|되면|붙이면|할\s*경우|하는\s*경우|할\s*때)'
            % '|'.join(words),
            text,
        )
        if m and re.search(
            r'줄|달라|바뀌|변하|변해|늘|빠지|없어|면제|그대로|똑같|몇|얼마|어떻게|어케|어떡|안\s*(?:해|들|채)|필요|들어야|채워야|해야',
            text[m.end() :],
        ):
            return [i]
    return []
