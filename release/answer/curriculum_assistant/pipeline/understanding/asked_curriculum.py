"""자료 연도(2026)의 교육과정을 말한 이전 학번 학생이 그 교육과정으로 셈해 달라는 것인지 가린다. 모델을 부르지 않는다.

고르기는 '2026 교육과정'이라는 말만 있어도 교육과정 연도 칸에 적는다. 그대로 두면 24학번 학생에게 2026 기준의 값을 답하게 된다.
confirmation.resolve가 적용 교육과정을 정하기 전에 부른다. 셋 모두 연도 칸의 근거로 적힌 말을 돌려주고, 해당하지 않으면 빈 값을 돌려준다.
  seen_in_table  표에서 본 값을 옮겼을 뿐이다('26 교육과정표엔 교양 34라던데 난 28밖에 …') — 연도 칸을 뺀다
  carried_year   앞 질문이 '그 교육과정이 나에게 적용되나'였다 — 연도 칸을 뺀다
  carried_basis  앞 질문에서 말한 '2026 기준으로'를 이어 묻는다 — 연도 칸은 두고 본인 학번의 연도를 함께 적는다"""

import re

from ..knowledge.year_ranges import bounds
from ..rules import shared
from .student_types import squeeze

# ---------------- 그 교육과정에 대해 무엇을 말했나 ----------------
# '2026 교육과정이 저도 적용되나요?'
_APPLY_ASKED = re.compile(
    r'적용(?!\s*(?:받으면|되면|하면|받는다면|된다면|받을\s*경우|될\s*경우|시\s))(?:(?!몇|얼마|뭐|무엇|어떤|무슨|언제)[^?.!\n]){0,24}?(?:\?|나요|까요?(?![가-힣])|는지|인가요?|건가요?|냐(?![가-힣])|니(?![가-힣])|죠(?![가-힣])|[받되하]나(?![가-힣]))'
)
# '24학번인데 2026 교육과정으로 바꿀 수 있어?'
_SWITCH_ASKED = re.compile(
    r'(?:교육\s*과정|커리(?:큘럼)?|요건|기준|학번|년도?|\d\s*(?:꺼|껄|거|걸))\S{0,3}\s*(?:(?:으로|로|를|을)\s*)?(?:(?:그냥|걍|바로|나도|저도)\s*)?(?:바꿀|바꾸는|바꿔|바뀌|갈아\s*[타탈]|따라\s*(?:가|갈)|따르|선택할|고를|옮[겨길]|졸업(?:해|하|할)|가도|가면\s*되|맞추|이야|이에요|예요|인가|인\s*거|맞)(?!면(?!\s*(?:되|돼|안)))(?:(?!몇|얼마|뭐|무엇|어떤|무슨|언제)[^?.!\n]){0,16}(?:\?|나요|까요?(?![가-힣])|는지|냐(?![가-힣])|니(?![가-힣])|죠(?![가-힣]))'
)
# 이미 바꿨거나 적용받고 있다는 말
_APPLIED = re.compile(
    r'(?:바꿨|바뀌었|바꿈|바꾼|변경했|변경됐|변경되었|전환했|전환됐|전환되었|옮겼|갈아탔|따르기로|따르고\s*있|재입학|적용\s*(?:받았|받고\s*있|받는\s*(?:중|상태|학생)|받아(?:요|서|\s*$)|받기로|돼\s*있|되어\s*있|됐|되었|된\s*상태|중))'
)
# '2026으로 하래요'처럼 그 교육과정을 따르라고 들었다는 말
_TOLD_TO_FOLLOW = re.compile(r'(?:으로|로|을|를)\s*(?:하|따르|들으|이수하)(?:래|라고|라던데|라는데)')
# 아래 셋은 빈칸을 뗀 글에서, 교육과정을 말한 바로 뒤를 본다: 옮기거나 적용받는 말, 그 기준으로 셈하거나 견주는 말
_MOVED_TO = re.compile(
    r'^(?:표|안)?(?:(?:으로|로|을|를|에|에다)?(?:나도|저도|난|전)?(?:바꾸|바꿀|바꿔|바꿨|전환|변경|갈아[타탈탄]|넘어[가갈]|옮[기길겨]|맞추|맞춰|맞출)|(?:을|를)?따르|따라가)|적용(?:받으면|받는다면|받았을|받을(?:경우|때)|되면|된다면|될(?:경우|때)|하면|한다면|했을|시(?![가-힣]))'
)
_BY_THAT = re.compile(
    r'기준(?!표)|(?:으로|로)(?:만)?(?:하면|하려|한다|할(?:경우|때)|보면|봤을|볼때|계산|따지|따져|치면|친다|쳐|셈|졸업|판정|들으면)|비교|대비(?![가-힣])|^(?:이|이라)?면'
    r'|(?:하|치|가|되|받|추|르|타)으?면|려면|려는|다면|라면(?!서)|쪽으로|둘다|각각|맞추|맞춰|차이|^에서(?:는|도)?'
)
_IS_MINE = re.compile(r'^(?:이|이라)?(?:래|라고|라던데|라는데|라서|야|에요|예요|인데|거든|니까|대상|생(?!이래)|새내기)')
# 표의 값을 옮긴 말('34라던데', '나와 있네')
_HEARD = re.compile(
    r'던데|라는데|다는데|더라|라네|네(?![가-힣])|래(?![가-힣])|(?:라|다)고\s*(?:하|해|되|돼|나|적|써|쓰|들|있|공지)|(?:라|다)(?:면서|며)|나와|나온|나오|적혀|적힌|써\s*있|쓰여|써진|보니|봤|따르면|돼\s*있|되어\s*있'
)
_REENTER = re.compile(r'다시\s*입학|재입학|자퇴|새로\s*(?:입학|들어)|옮겼|옮긴|바꿨|승인|허가')


def _follows_it(text):
    """그 교육과정을 이미 적용받거나 따르라고 들었다고 말한 글인가."""
    return bool(_APPLIED.search(text) or _TOLD_TO_FOLLOW.search(text))


def _source_year_quote(kg, sel):
    """교육과정 연도 칸이 자료 연도이고 입학연도는 그보다 앞의 한 해일 때, 그 칸의 근거로 적힌 말(아니면 '')."""
    slots, year = sel.get('slots') or {}, kg.curriculum['연도']
    span = bounds(slots.get('admission_year'))
    if slots.get('curriculum_year') != year or span is None or span[0] != span[1] or span[0] >= year:
        return ''
    row = ((sel.get('slot_quotes') or {}).get('curriculum_year') or [{}])[0] or {}
    return str(row.get('quote') or '')


# ---------------- 앞 질문에서 이어 온 연도 ----------------
def carried_year(kg, sel, utterance, said):
    """'24학번인데 2026 교육과정이 적용되나요?' 뒤의 '그럼 교양은요?' — 적용받는다고 말한 것이 아니므로 이번 질문의 조건이 아니다.
    '재입학하면요?'처럼 조건만 바꿔 같은 것을 다시 묻는 말과, 이번 글이 그 연도나 '그 교육과정'을 말한 질문은 그대로 둔다."""
    quote, year, now = _source_year_quote(kg, sel), kg.curriculum['연도'], str(utterance or '')
    if not quote or squeeze(quote) in squeeze(now):
        return None
    if (
        re.search(r'(?<!\d)(?:%d|%02d)(?!\d)' % (year, year % 100), now)
        or re.search(r'면\s*(?:은|는)?\s*(?:요|여|용|은요)?\s*[?.!~]*\s*$', now)
        or re.search(r'(?:그|해당|바뀐|새)\s*(?:교육\s*과정|기준)|(?<![가-힣])거기|(?<![가-힣])그쪽', now)
    ):
        return None
    asked = next((str(t) for t in reversed(said or []) if squeeze(quote) in squeeze(str(t))), '')
    if not (_APPLY_ASKED.search(asked) or _SWITCH_ASKED.search(asked) or _asked_switch(asked, quote)):
        return None
    kinds = {(kg.nodes.get(n) or {}).get('kind') for n in sel.get('nodes') or []}
    return quote if kinds & {'요건', '경과조치 항목'} else None


def _asked_switch(text, quote):
    """'24학번인데 2026 교육과정으로 넘어갈 수 있어?'처럼 그 교육과정을 따를 수 있는지를 예·아니오로 물었는가.
    값이나 과목을 물은 말('2026 교육과정 기준으로 알려줄 수 있어?')과 이미 바꿨다는 말은 아니다."""
    lines = re.split(r'(?<=[?!.\n])', str(text or ''))
    line = next((x for x in lines if squeeze(quote) in squeeze(x)), str(text or '')).strip()
    asks_content = re.search(
        r'몇|얼마|얼만|뭐|뭘|무엇|어떤|무슨|언제|어디|어떻|교양|전공|학점|과목|수업|강의|논문|영역|이수|알려|말해|보여|설명|답(?:해|변)|계산|비교',
        line,
    )
    if asks_content or _APPLIED.search(line):
        return False
    return bool(
        re.search(
            r'\?|나요|까요?(?![가-힣])|는지|(?:냐|니|죠)(?![가-힣])|(?:수\s*있어|수\s*있나|가능(?:해|한가|할까|함|한지)?|되나|돼|싶은데|싶어)\S{0,2}\s*$',
            line,
        )
    )


def carried_basis(kg, sel, utterance, said):
    """'24학번인데 2026 교육과정 기준으로 알려줄 수 있어?' 뒤의 '교양은?' — 앞에서 말한 기준을 이어 묻는 요건.
    그 교육과정을 적용받는다고 말한 학생은 아니다."""
    quote = _source_year_quote(kg, sel)
    if not quote or squeeze(quote) in squeeze(utterance):
        return ''
    turns = [str(t) for t in said or [] if squeeze(quote) in squeeze(str(t))]
    if not turns or any(_follows_it(t) for t in turns):
        return ''
    return quote if any((kg.nodes.get(n) or {}).get('kind') == '요건' for n in sel.get('nodes') or []) else ''


# ---------------- 표에서 본 값 ----------------
def seen_in_table(kg, sel, utterance, said):
    """'(24학번) 26 교육과정표엔 교양 34라던데 난 28밖에 안 들었거든 그럼 6학점 더?' — 표에서 본 값을 함께 옮겼을 뿐이면
    말한 학점은 34가 아니라 그 학번에 적용되는 값과 견준다(담당자 20~25·274~275줄).
    '적용받으면'·'바꾸면'·'2026 기준으로'처럼 그 교육과정으로 셈해 달라는 말, 이미 적용받는 학생, 재입학, 남의 이야기는 그대로 둔다."""
    now, quote = str(utterance or ''), squeeze(_source_year_quote(kg, sel))
    if not quote:
        return None
    told = [
        o
        for o in sel.get('credit_observations') or []
        if o.get('requirement') in kg.nodes and _number_in(str(o.get('amount')), now)
    ]  # 이번 질문에서 말한 실적만
    turns = [str(t) for t in [now] + list(reversed(said or [])) if quote in squeeze(str(t))]
    if not told or not turns or any(_follows_it(t) for t in turns):
        return None
    line = next((s for s in re.split(r'[.?!\n]', turns[0]) if quote in squeeze(s)), turns[0])
    tail = squeeze(line).split(quote, 1)[1]
    if _IS_MINE.search(tail) or _REENTER.search(' '.join(turns)) or _about_other_person(now, told):
        return None
    if not _table_value_said(kg, sel, told, tail) or _MOVED_TO.search(tail):
        return None
    if _BY_THAT.search(tail) and not _HEARD.search(line):
        return None  # '기준으로 교양 34던데'처럼 그 표의 값을 옮긴 말이면 셈해 달라는 말이 아니다
    return quote


def _number_in(number, text):
    return re.search(r'(?<![\d.])%s(?![\d.])' % re.escape(number), text)


def _about_other_person(now, told):
    """남의 이야기에 내 학번이 남은 것인가. '24학번 친구가 …'는 그 친구의 학번이고, '난 28'은 내 실적이다."""
    other = r'(?:%s|룸메|[남여]친|걘|애가|새내기)' % shared.PEOPLE.pattern
    if not re.search(other, now) or re.search(r'\d\s*학번(?:인|의)?\s*' + other, now):
        return False
    return not any(
        re.search(
            r'(?<![가-힣])(?:난|나는?|나도|내가|저는?|저도|제가|전)\s*[^.,?!]{0,14}(?<!\d)%s(?!\d)'
            % re.escape(str(o['amount'])),
            now,
        )
        for o in told
    )


def _table_value_said(kg, sel, told, tail):
    """말한 실적의 요건에 대해 표의 기준값도 함께 말했는가. tail은 교육과정을 말한 뒤의 글."""
    asks = {o['requirement'] for o in told}
    if any(x.get('성격') == '기준 확인' and x.get('요건') in asks for x in sel.get('number_links') or []):
        return True
    for o in told:
        value = kg.nodes[o['requirement']]['attrs'].get('value')
        if type(value) is int and str(value) != str(o['amount']) and _number_in(str(value), tail):
            return True
    return False
