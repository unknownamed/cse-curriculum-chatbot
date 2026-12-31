"""2025학번 이전 학생이 자료의 연도(2026) 기준으로 계산해 달라고 한 말을 알아듣고 그 기준으로 셈하게 한다. 모델을 부르지 않는다.

  asks_current, keeps_current, by_button, asked_before  이번 말·앞말·화면 단추에서 청했는지
  as_current_state(성적표 대화), as_current_slots(성적표 없는 대화)  이번 셈에서만 학번을 바꾼다. restore가 되돌린다
  notice  본인에게 실제로 적용되는 교육과정은 다를 수 있다는 안내를 작성 입력에 더한다
service와 stages/understand, stages/compose, stages/answer가 said_courses의 이름으로 부른다."""

import re

from ..added_documents.base_curriculum import base_only, unchanged

NOTICE = '계산 기준 안내'
FLAG = '2026 기준으로 계산'  # 화면의 단추가 성적표에 남기는 표시

# 26학번이 아닌 학번
OTHER_YEAR = re.compile(
    r'(?<!\d)(?:20)?(?=\d\d\s*(?:학번|년도?(?:에)?\s*입학)|(?<=학번은 )\d\d|(?<=학번이 )\d\d)(\d\d)(?!\d)'
)
# '올해 기준으로', '26학번 걸로'
_NEW = r'(?:(?:(?<!\d)(?:20)?26\s*(?:학번|학년도|년도|년)?|올해|금년|이번\s*(?:년도|연도)|최신|새로운|새)\s*(?:신입생(?:들)?|입학생(?:들)?)?\s*(?:거|꺼|것)?\s*(?:의\s*)?(?:(?:교육|교과)\s*과정|졸업\s*(?:요건|기준)|요건|기준)\s*(?:기준)?|(?:(?:20)?26\s*(?:학번|학년도|년도)?|올해|최신)\s*(?:거|꺼|것|걸|껄))\s*(?:으로|로|대로|에\s*맞춰서?|에\s*맞게)'
# '26 기준이라고 치고'
_AS26 = r'(?<!\d)(?:20)?26\s*(?:학번|학년도|년도|년)?\s*(?:(?:교육|교과)\s*과정|졸업\s*(?:요건|기준)|요건)?\s*(?:기준)?\s*이?라(?:고)?\s*(?:치|가정하|생각하)(?:고|면)'
_Y26 = r'(?:(?<!\d)(?:20)?26\s*(?:학번|학년도|년도|년)?(?:\s*(?:신입생|입학생|학생))?)'
_DO = r'(?:판정|계산|셈|비교|따져|확인|체크|돌려|봐\s*(?:줘|주|도|봐)|해\s*(?:줘|주세|주라|달|봐))'
# '2026학번으로 치고 판정해달라'·'2026학번 기준 판정'·'2026학번이었으면 졸업 돼?' — 학번 자체를 바꿔 셈해 달라는 말
_AS_COHORT = (
    _Y26
    + r'\s*(?:(?:교육|교과)\s*과정|(?:졸업\s*)?(?:요건|기준))?\s*(?:인\s*(?:걸|거|것)(?:으)?로|이?라고|이?라|으로|로)\s*(?:그냥\s*|한번\s*|좀\s*)?(?:쳐|치|친|가정|간주|생각|여기|여겨|놓고|두고|하고|해서|바꿔\s*(?:서\s*)?(?:계산|판정|봐))'
    r'|'
    + _Y26
    + r'\s*(?:으로|로)\s*(?:(?:그냥|한번|좀|다시|내|제|졸업\s*(?:요건|판정|여부)|요건|성적표|충족\s*여부)\S{0,2}\s*){0,3}'
    + _DO
    + r'|'
    + _Y26
    + r'\s*(?:(?:교육|교과)\s*과정|(?:졸업\s*)?(?:요건|기준))\s*(?:기준\s*)?(?:(?:그냥|한번|좀|다시|내|제|졸업\s*(?:요건|판정|여부)|성적표|충족\s*여부)\S{0,2}\s*){0,3}(?:판정|계산|셈|비교|따져|돌려|봐\s*(?:줘|주)|해\s*(?:줘|주세|주라|달))'
    r'|'
    + _Y26
    + r'(?:이었으면|이었다면|이였으면|이였다면|였으면|였다면|이면|이라면|이라\s*(?:하|치)면|면)(?=[^.!?\n]*(?:졸업|요건|부족|모자|남[았는아은]|충족|채[웠운우]|판정|계산))'
)
# '26 기준으로 뭐가 부족해?'. 적용·변경이 되는지를 물은 말은 뺀다
_LEFT26 = (
    _Y26
    + r'\s*(?:(?:교육|교과)\s*과정|(?:졸업\s*)?(?:요건|기준))\s*(?:기준\s*)?(?:으로|로)?(?:(?!적용|바뀌|갈아|변경|옮|따라야|선택할|신청)[^.!?\n]){0,25}?(?:남[았은는]|부족|모자|모잘|빠[진졌]|더\s*(?:들|이수|채))'
)
# '26학번 계획표에 대보면 어떤지만 알려주세요'
_BY_PLAN26 = _Y26 + r'\s*(?:학점\s*)?(?:배분표|계획표?)\S{0,2}\s*[^.!?\n]{0,8}?(?:대\s*보|대면|대\s*봐|비교|견주|견줘|보면|맞춰)'
# 2026 기준으로 셈해 달라는 말 모두
_ASK26 = re.compile(
    _LEFT26
    + '|'
    + _BY_PLAN26
    + '|'
    + _AS26
    + '|'
    + _AS_COHORT
    + '|'
    + _NEW
    + r'(?:(?!적용|졸업할|바뀌|갈아|변경|옮|따라야|선택할|신청)[^.!?\n]){0,20}?(?:계산|봐\s*(?:줘|주|도|봐)|보면|치면|따지면|따졌|따져|비교|판정|다시|해\s*(?:줘|주세|봐))'
)
# '26 기준으로 보면 되는 거야?' — 그 기준이 적용되는지 묻는 말
_MAY_ASK = re.compile(
    r'(?:보면|봐도|따지면|치면|하면|계산하면|비교하면)\s*(?:되|돼|맞|괜찮)(?!\s*(?:게|도록))|(?:계산|판정|비교)?해도\s*(?:되|돼|괜찮)|(?:계산|판정)(?:이|을)?\s*(?:되나|되는|돼요|하나요|받)|하는\s*(?:게|거|건가)\s*(?:맞|예|가|야)?|(?:해|봐)야\s*(?:하|해|되|돼)|주는\s*(?:거|건)|바뀌'
)
# 남은 것·채웠는지를 묻는 말
_STILL = re.compile(
    r'부족|모자|모잘|모질|130|남[았은]|채[웠우워]|졸업(?!\s*(?:논문|요건\s*어떻|인증|시험))|충족|더\s*(?:들|이수|필요)|뭐가\s*(?:없|빠)'
)
# 셈할 학점·과목을 알려 주는 말('운영체제랑 알고리즘은 들었어요'). 묻는 말은 뺀다
_GIVES = re.compile(
    r'\d+\s*학점\s*(?:더\s*|도\s*)?(?:있|추가)(?!나|냐|니|는지|어요?\s*\?)|^\s*(?:응|네|넵|ㅇㅇ|웅)(?![가-힣])|\d+\s*(?:학점)?\s*(?:이요|이에요|이야|요)(?![가-힣])|(?:들었|이수했|수강했|땄)(?!는지|나|냐|니|을|으면|다면|던)(?![^.!?\n]{0,6}\?)'
)
# 본인에게 적용되는 기준을 묻는 말
_OWN_BACK = re.compile(
    r'(?:내|제|원래|본인|우리)\s*(?:학번|기준|교육\s*과정)|입학\s*(?:년도|연도)|원래대로|실제(?:로)?\s*(?:저|제|나|내)|진짜\s*(?:제|내)|적용되는'
)
# '26 기준 말고'
_NOT26 = re.compile(_NEW + r'(?:(?!줘|주세|학번|내\s|제\s)[^.!?\n]){0,12}?(?:말고|하지\s*말|아니라|됐고)')
_RULE = re.compile(r'몇\s*(?:학점|과목|학년)|달라[졌지]|(?:학점|과목)\s*맞')
_MINE = re.compile(r'남[았는아은]|부족|모자|모잘|모질|더|(?<![가-힣])(?:저|제|나|내|난|전)(?:가|는|도|\s)')
# 26학번인 다른 사람
_OTHER = re.compile(r'(?:친구|동생|선배|후배|동기|형|누나|언니|오빠)\S*\s*(?:(?:20)?26\s*학번)')
# 본인 학번 기준으로 되돌려 달라는 말
_BACK = re.compile(
    r'(?:내|제|원래|본인)\s*(?:학번|기준|교육\s*과정)(?:\s*(?:기준|교육\s*과정))?\S{0,2}\s*(?:으로|로)|원래대로|(?<!\d)(?:20)?26\s*(?:학번|년도?|학년도)?\s*말고'
)


# ---------------- 청한 말 알아듣기 ----------------
def _asks_if_applies(text):
    """2026 기준으로 셈해 달라는 것이 아니라 그 기준이 적용되는지 물었는가."""
    return bool(_MAY_ASK.search(text) and not re.search(r'안\s*(?:되|돼)', text))


def asks_current(turns):
    """이번 말이 자료 연도(2026) 기준으로 셈해 달라고 하는가. 바로 앞(두 번 안)에서 청하고 이번에 학번·기준을 다시 말하지 않은 이어 묻기도 같다."""
    for back, text in enumerate(reversed([str(x or '') for x in turns][-3:])):
        asks = _ASK26.search(text)
        only_rule = asks and _RULE.search(text) and not _MINE.search(text)  # '26학번은 몇 학점이야?'
        if _NOT26.search(text) or _OTHER.search(text) or only_rule:
            return False
        if asks and not _asks_if_applies(text):
            return True
        if back == 0 and not _STILL.search(text) and not _GIVES.search(text):
            return False  # 이어 묻기는 남은 것·채웠는지를 묻거나, 셈할 학점·과목을 알려 줄 때만
        if (
            _OWN_BACK.search(text)
            or OTHER_YEAR.search(text)
            or re.search(r'(?<!같은 )(?<!그 )(?<!이 )기준|교육\s*과정|친구|선배|후배', text)
        ):
            return False
    return False


def keeps_current(turns):
    """성적표 대화: 앞에서 청한 것이 이번에도 이어지는가 — 물리거나(내 학번 기준·2026 말고) 본인에게 적용되는 기준·경과조치를 물은 말이면 아님."""
    turns = [str(x or '') for x in turns]
    now = turns[-1] if turns else ''
    if asks_current(turns):
        return True
    if _follows_own_rule(turns):
        return False
    if _ASK26.search(now) or _turns_away(now) or re.search(r'교육\s*과정|경과|소급|친구|선배|후배', now):
        return False
    for text in reversed(turns[:-1]):
        asks = _ASK26.search(text)
        if _NOT26.search(text) or _BACK.search(text) and not asks:
            return False
        if asks and not _OTHER.search(text) and not _asks_if_applies(text):
            return True
    return False


def _follows_own_rule(turns):
    """'(원래 제 학번은 교양을 몇 학점 들어야 돼요?) 전공선택은요?' — 바로 앞에서 본인 학번의 기준을 물었고, 이번에는 구분만 바꿔 물었는가."""
    turns = [str(x or '') for x in turns]
    return (
        len(turns) > 1
        and bool(_OWN_BACK.search(turns[-2]))
        and not _ASK26.search(turns[-2])
        and bool(re.search(r'몇\s*학점|얼마|들어야|채워야', turns[-2]))
        and bool(
            re.fullmatch(
                r'\s*(?:그럼\s*|그러면\s*|근데\s*)?(?:전공\s*선택|전선|전공\s*필수|전필|교양)\s*(?:은|는)?\s*(?:요)?\s*[?？~.]*\s*',
                turns[-1],
            )
        )
    )


def _turns_away(text):
    """2026 말고 본인 학번·기준이나 다른 사람을 말했는가."""
    return bool(_NOT26.search(text) or _OWN_BACK.search(text) or OTHER_YEAR.search(text) or _OTHER.search(text))


def asked_before(state, turns):
    """이 대화에서 이미 자료 연도 기준 계산을 청했거나 물렸으면 다시 권하지 않는다."""
    if ((state or {}).get('transcript') or {}).get(FLAG) is True:
        return True
    return any(p.search(str(t)) for t in turns for p in (_ASK26, _NOT26, _BACK))


def by_button(state, turns):
    """화면에서 '2026 기준으로 계산'을 누르고 넣은 성적표. 이번 말이 본인 학번의 기준을 묻거나 물렸으면 아님."""
    if state['transcript'].get(FLAG) is not True:
        return False
    now = str((turns or [''])[-1] or '')
    if _ASK26.search(now):
        return True
    if _turns_away(now) or re.search(r'경과|소급', now) or _follows_own_rule(turns):
        return False
    for text in map(str, reversed(turns[:-1])):  # 가장 가까운 앞말에서 물렸는지 다시 청했는지
        if _NOT26.search(text) or _BACK.search(text):
            return False
        if _ASK26.search(text):
            return True
    return True


# ---------------- 이번 셈에서만 학번 바꾸기 ----------------
@base_only(lambda kg, state, *rest: (state, None))
def as_current_state(kg, state, turns):
    """성적표 대화 → (셈에 쓸 성적표, 원래 학번 또는 None). 학번만 바꾼 사본이고 받은 성적표는 그대로 둔다."""
    if not isinstance(state, dict) or not isinstance(state.get('transcript'), dict):
        return state, None
    year, own = kg.curriculum['연도'], state['transcript'].get('admission_year')
    if type(own) is not int or own >= int(year) or not (by_button(state, turns) or keeps_current(turns)):
        return state, None
    out = dict(state, transcript=dict(state['transcript'], admission_year=year))
    summary = state.get('jolup')
    if isinstance(summary, dict):  # 졸업학점 조회 결과의 적용년도가 남아 있으면 그 연도로 멈추므로 함께 바꾼다
        out['jolup'] = dict(summary, **{k: year for k in ('입학년도', '적용년도') if summary.get(k)})
    return out, own


@base_only()
def as_current_slots(kg, sel, turns):
    """성적표 없는 대화 → 학번 때문에 2026 기준과 견주지 않던 것을 이번 셈에서만 푼다. 원래 학번을 돌려준다(해당하지 않으면 None).
    원래 칸은 sel['학번 칸']에 두었다가 대화 상태에 적을 때 되돌린다."""
    slots = sel.get('slots') or {}
    own = slots.get('admission_year') or slots.get('curriculum_year')
    if sel.get('route') in ('GUARD', 'OUT_OF_SCOPE') or not own or str(own) == str(kg.curriculum['연도']):
        return None
    if not asks_current(turns):
        return None
    prior = kg.by_role('prior_students')
    sel['학번 칸'] = {
        'slots': dict(slots),
        'active_student_condition': sel.get('active_student_condition'),
        'confirmed': sel.get('confirmed'),
    }
    sel['slots'] = {
        k: v
        for k, v in slots.items()
        if k not in ('admission_year', 'curriculum_year') and not (k == 'student_type' and v == prior)
    }
    for column in ('active_student_condition', 'confirmed'):
        sel.pop(column, None)
    return own


def restore(sel):
    """답을 만든 뒤 대화 상태를 적기 전에 원래 학번 칸으로 되돌린다."""
    kept = sel.get('학번 칸')
    if kept:
        sel['slots'] = kept['slots']
        sel.update({k: v for k, v in kept.items() if k != 'slots' and v is not None})
    return sel


# ---------------- 작성 입력의 안내 ----------------
@base_only(unchanged(1))
def notice(kg, note, own, transcript=False):
    """2026 기준으로 셈한 값이라는 것과, 이 학생(own학번)에게 실제로 적용되는 교육과정은 다를 수 있다는 안내를 더한다.
    아직 셈할 학점·과목을 받지 못했으면 계산해 줄 수 있다고 답하게 한다."""
    if not own:
        return note
    year, question = kg.curriculum['연도'], str(note.get('질문') or '')
    asks = _ASK26.search(question)
    if transcript and not asks:
        return note
    if not any(k in note for k in ('이수 내역', '프로그램이 확정한 값', '말씀하신 과목 기준 계산')):
        return dict(
            note,
            **{
                '질문 풀이': '학생(%s학번)은 이 챗봇이 %s 교육과정 기준으로 견주는 계산을 해 줄 수 있는지 묻는다. %s 교육과정이 본인에게 적용되는지를 묻는 말이 아니다. 답은 "해 줄 수 있다"이다'
                % (own, year, year),
                NOTICE: '이 챗봇은 학생이 이수한 학점이나 과목을 알려 주면 %s 교육과정 기준과 견주어 계산해 줌. 아직 학점·과목을 말하지 않아 셈한 값은 없음 — 첫 문장에 계산해 줄 수 있다고 답하고, 이수한 학점이나 과목을 알려 달라고 하며, 이 학생(%s학번)에게 실제로 적용되는 교육과정은 다를 수 있다고 한 문장으로 함께 적음'
                % (year, own),
            },
        )
    reading = str(note.get('질문 풀이') or '')
    if asks or _reads_as_current(reading, year, own):
        reading = '%s 답의 마지막 문장에는 이 학생(%s학번)에게 실제로 적용되는 교육과정은 다를 수 있다고 적는다' % (
            reading.rstrip('. ') + '.',
            own,
        )
    else:
        reading = (
            "%s — 학생(%s학번)은 앞에서 %s 교육과정 기준으로 계산해 달라고 했고, 이번 말도 그 셈에 이어진다. 앞에서 말한 학점·과목과 이번에 말한 것을 모두 넣어 %s 기준으로 셈한 값으로 이번 말에 답한다"
            % (question.strip(), own, year, year)
        )
        first = (note.get('계산') or [{}])[0]
        if str(first.get('계산')) == '졸업까지 남은 학점':  # '아 다시 보니까 전공 70 아니고 73이에요'
            reading += '. "계산"의 답(남은 학점과 구분마다 모자란 학점)을 첫 문장의 결론으로 쓴다'
    return dict(
        note,
        **{
            '질문 풀이': reading,
            NOTICE: '학생이 청한 대로 %s 교육과정 기준으로 셈한 값임. 이 학생(%s학번)에게 실제로 적용되는 교육과정은 다를 수 있음 — 답에 이 말을 한 문장으로 함께 적음'
            % (year, own),
        },
    )


def _reads_as_current(reading, year, own):
    """질문 풀이가 이미 그 연도 기준으로 읽었는가('… 2026 기준 130학점을 채우는지'). 적용되는지를 묻거나 학번을 말한 풀이는 아니다."""
    return bool(
        re.search(r'%s\s*(?:학년도\s*)?(?:교육\s*과정|기준)' % year, reading)
        and not re.search(r'적용(?:되|받|할)|%s\s*학번' % own, reading)
    )
