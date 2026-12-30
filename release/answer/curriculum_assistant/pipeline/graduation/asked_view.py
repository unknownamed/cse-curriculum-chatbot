"""물은 항목(asked)의 값을 질문의 말에 맞춘다: 다 통과했을 때의 값을 앞에 두고, 줄임말의 본디 이름을 붙인다."""

import re

from ..rules import requirement_rules

_ALL_PASS = re.compile(r'(?<!둘)(?<!둘\s)(?:다|전부|모두|싹)\s*(?:따|들으|이수하|통과하|붙으|패스하|받으|끝나|끝내)면')
_THIS_TERM = r'(?:이번|요번)\s*학기|지금\s*듣|듣고\s*있|듣는\s*(?:거|것|과목|중)|수강\s*중'
_COUNTED_IN = re.compile(
    r'포함|합치면|합하면|합쳐|더하면|더해|까지\s*(?:하|치|합|더|다)|끝나면|끝내면|통과하면|통과한다|붙으면|패스하면|마치면'
)
_AFTER_THIS_TERM = r'(?:이번|요번)\s*학기\S{0,3}\s*(?:(?:듣는|수강\s*중인|듣고\s*있는|이수\s*(?:예정인?|중인?)|수강\s*(?:예정인?|중인?))\s*)?(?:(?:거|것|과목|학점)\S{0,2}\s*)?(?:(?:다|모두|전부)\s*)?(?:(?:이수|수강|통과)(?:한|를|을)?\s*(?:후|뒤|하면|했을\s*때)|끝나|끝난|끝내|마치|마친|지나|까지|포함|합치|합쳐|더하|통과하)'


def all_passed_first(user, asked, conversation, courses=()):
    """'(이번 학기 듣는 거 다 통과하면? →) 그거 다 따면 130까지 얼마 남는데' — 지금 듣는 과목을 모두 통과했을 때의 값을 앞에 둔다."""
    from .requirement_values import PASS_ALL_KEY

    question = user.get('질문') or ''
    earlier = [m.get('content') or '' for m in conversation or [] if m.get('role') == 'user']
    before = ' '.join(earlier[-3:])
    if (
        re.search(r'빼고|빼면|말고|제외|포함\S{0,2}\s*(?:안|않|하지|말)|안\s*(?:포함|넣)', question)
        or re.search(r'만\s*(?:다\s*)?(?:합|더)', question)
        or not _asks_all_passed(question, before, str(user.get('질문 풀이') or ''))
        or _names_taking(question, courses)
    ):
        return asked
    rows = {}
    for name, value in ((asked or {}).get('요건') or {}).items():
        if isinstance(value, dict) and PASS_ALL_KEY in value:
            value = {
                PASS_ALL_KEY + ' — 이번에 물은 값': value[PASS_ALL_KEY],
                '성적이 나온 과목만 셈한 지금 값': value.get('지금'),
                **{key: text for key, text in value.items() if key not in (PASS_ALL_KEY, '지금')},
            }
        rows[name] = value
    return {**asked, '요건': rows} if rows else asked


def _asks_all_passed(question, before, reading):
    """지금 듣는 과목을 모두 통과했을 때를 물었는가."""
    if (
        _ALL_PASS.search(question)
        and re.search(_THIS_TERM, question + ' ' + before)
        and not re.search(r'전\s*필|전공\s*필수|빠진|남은', question)
    ):
        return True
    # '이번 학기 거까지 합치면?'
    if (
        re.search(_THIS_TERM, question)
        and _COUNTED_IN.search(question)
        and not re.search(r'신청|현재|지금까지|지금은', question)
    ):
        return True
    # '(이번 학기 끝나면 졸업까지 몇 학점 남아? →) 전공만 보면?'
    return bool(
        re.search(_AFTER_THIS_TERM, reading)
        and re.search(_AFTER_THIS_TERM, before)
        and not re.search(r'학기|학년|지금|현재|여태|이제|\d', question)
    )


def _names_taking(question, courses):
    """지금 듣는 과목 하나를 이름으로 말했는가(그 과목만 통과했을 때는 다른 칸이 답한다)."""
    return any(
        (c.get('과목명') or '').split('(')[0] in question
        for c in courses or []
        if len(c.get('과목명') or '') > 1 and not (c.get('성적') or '').strip()
    )


def short_names_used(kg, user, asked):
    """'자선도 알려줘' — 질문에 쓴 줄임말의 본디 이름이 풀이나 물은 항목의 이름에 없으면 {'자선': '자유선택(졸업 잔여학점)'}."""
    from ..understanding import short_names

    question = str(user.get('질문') or '')
    titles = ' '.join((asked or {}).get('요건') or {})
    reading = str(user.get('질문 풀이') or '')
    _names, short, _d, _k = getattr(kg, '_short_names', None) or short_names._build(kg)
    table = requirement_rules.requirement_table(kg)

    def used(word):
        return re.search(
            r'(?<![가-힣])'
            + re.escape(word)
            + r'(?=$|[^가-힣]|(?:은|는|이|가|을|를|도|만|의|이랑|랑|하고|학점|총학점)(?:$|[^가-힣])|(?:은|는|도|이)요)',
            question,
        )

    found = {}
    for word, name in short.items():
        if name not in table or name in question or not used(word) or name in titles and name in reading:
            continue
        label = requirement_rules.co_label(kg, table[name])
        found[word] = name if name == label else '%s(%s)' % (name, label)
    return {'질문에 쓴 줄임말': found} if found and titles else {}
