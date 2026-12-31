"""2026학번보다 앞선 학번(학생 본인이나 선배·동생)에게 19쪽 경과조치가 걸리는지 묻는 말의 규칙.

read는 고르기 결과를 읽은 뒤 order.read_pointed가 부른다 — 졸업 판정이나 범위 밖 안내로 새는 질문을 자료로 답하게 한다.
RULES는 작성 입력을 만든 뒤 order.write_pointed가 부른다. 인자와 돌려주는 값은 cohort_rules.py와 같다.
"""

import re

from ..graduation import transcript_context
from . import cohort_rules
from .shared import answer_with, flat

_YEAR = re.compile(r'(?<!\d)(?:20)?([0-2]\d)\s*학번')

_OTHER_TYPE = re.compile(r'부전공|복수|복전|다전공|편입|전과|재입학|타과|다른\s*(?:과|학과)|연계|융합\s*전공')

# 묻는 요건 → 질문에 있어야 하는 말
_TOPICS = (
    ('경과조치', r'경과\s*조치', r'해당|적용|대상|받[나는을아]|있[나어]|되[나는]'),
    (
        '심층상담',
        r'심층\s*상담',
        r'(?:\d+|여섯)\s*(?:번|회).{0,12}(?:해야|채[우워]|안\s*해|필요|해제|면제)|해제|면제|의무',
    ),
    (
        '캡스톤',
        r'캡스톤|캡디|산캡|capstone',
        r'(?:안\s*들|못\s*들|안\s*하).{0,14}(?:졸업|못|되|돼|걸)|해당|필수|꼭|들어야',
    ),
    (
        '기초·균형교양',
        r'글쓰기|기초\s*교양|균형\s*교양|기교|균교|열린\s*사고|미래\s*설계|AI\s*융합\s*기초',
        r'(?:안|못)\s*(?:들|채).{0,14}(?:걸리|걸려|되|돼|괜찮|문제|졸업)|걸리|걸려|의무|면제|들어야\s*(?:되|돼|하|함|해)',
    ),
)

_SAME_FOR = re.compile(
    r'(?:그럼|그러면|근데)?(?:20)?[0-2]\d학번(?:인)?(?:\S{0,6}?)(?:은|는|도)?(?:요|어때|어떰|마찬가지\S*)?[?？~.]*'
)

_FOR_ME = re.compile(
    r'(?:그럼|그러면|근데)?(?:그거|그것|그건|그게|이거|이건)?(?:는|은|도)?(?:나|저|난|전|나는|저는|제|내)(?:한테|에게)?(?:도|는)?(?:요|같이)?(?:적용|해당|안해도|면제|되|돼|그런|그래|똑같|마찬가지)\S{0,8}'
)


def _topic(text):
    return next(
        (name for name, words, asks in _TOPICS if re.search(words, text, re.I) and re.search(asks, text, re.I)), None
    )


def _asked(q, said, own_year):
    """(묻는 요건, 학번, 본인인가). 이 규칙이 볼 질문이 아니면 None."""
    if _OTHER_TYPE.search(q) or re.search(r'26\s*(?:학번|학년도|기준)|몇\s*(?:번|회)\s*(?:했|들|받)', q):
        return None
    m, topic = _YEAR.search(q), _topic(q)
    if not topic and m and len(said) > 1 and _SAME_FOR.fullmatch(flat(q)):  # '12학번 형은?'
        topic = _topic(said[-2])
    if not topic and len(said) > 1 and _topic(said[-2]) == '경과조치':  # '심층상담 6회 안 해도 되는 그것도?'
        topic = next((name for name, words, _asks in _TOPICS[1:] if re.search(words, q, re.I)), None)
    if not topic and not m and len(said) > 1 and _YEAR.search(said[-2]) and _FOR_ME.fullmatch(flat(q)):
        topic = _topic(said[-2])  # '(19학번 선배는 심층상담 안 해도 된다던데 >) 그거 나한테도 적용돼?'
    if topic in ('경과조치', '기초·균형교양') and re.search(
        r'몇|얼마|계열', q
    ):  # 한 가지 값만 물은 것은 cohort_rules가 답한다
        return None
    if topic == '기초·균형교양' and (re.search(r'뭐|무엇|무슨|어떤|(?<!안 )더\s', q) or not m and own_year == 2025):
        return None
    year = 2000 + int(m[1]) if m else own_year
    return (topic, year, not m) if topic and year else None


def read(r):
    """이전 학번의 경과조치를 물었으면 규정을 묻는 것으로 읽는다. r: order.Reading."""
    if not r.transcript or r.route in ('GUARD', 'SERVICE'):
        return None
    own_year = ((r.state or {}).get('transcript') or {}).get('admission_year')
    asked = _asked(r.q, r.said, own_year if type(own_year) is int else None)
    if not asked or not 2002 <= asked[1] < r.kg.curriculum['연도']:
        return None
    topic, year, own = asked
    r.sel['이전 학번의 경과조치'] = asked
    r.sel.update(
        route='LOOKUP',
        nodes=list(cohort_rules._measures_for(r.kg, year))[:6],
        courses=[],
        cypher=None,
        cypher_meaning=None,
        list_courses=False,
        course_list_scope='해당없음',
        question_resolved='%d학번%s에게 %s에 관한 경과조치가 걸리는지 묻는다'
        % (year, '인 학생 본인' if own else '', topic),
    )
    r.sel[transcript_context.TARGET_KEY] = '규정'
    return True


def duty(kg, user, sel, said, judged):
    """'(24학번) 경과조치라는 거 나도 해당돼?'·'12학번 형은 캡스톤 꼭 들어야 해?'·'19학번 선배도 글쓰기 걸려요?' — 그 학번에 적힌 경과조치를 답에 넣는다."""
    asked = sel.get('이전 학번의 경과조치')
    if not asked:
        return user
    topic, year, own = asked
    if topic == '경과조치' and own and len(said) > 1:
        that = _that_measure(kg, said[:-1], year)
        if that:
            return answer_with(
                user,
                '앞에서 말한 경과조치(%s)가 %d학번에게도 걸리는지' % (that[0], year),
                that[1],
                '앞에서 다른 학번 이야기로 말한 그 경과조치가 %d학번인 학생 본인에게도 걸리는지 묻는다' % year,
                이_학번에_적힌_것=_measures_text(kg, year).replace('해당됨 — ', ''),
            )
    text = {
        '경과조치': _measures_text,
        '심층상담': _counsel_text,
        '캡스톤': _capstone_text,
        '기초·균형교양': _liberal_text,
    }[topic](kg, year)
    return answer_with(
        user,
        '%d학번에게 걸리는 %s' % (year, '경과조치' if topic == '경과조치' else topic + '의 경과조치'),
        text,
        '%d학번에게 그 경과조치가 걸리는지 묻는다. 졸업 요건을 채웠는지는 묻지 않았으니 판정하지 않는다는 말은 쓰지 않는다'
        % year,
    )


def _that_measure(kg, before, year):
    """'(20학번 형이 심층상담 6번 해야 된다던데 >) 그 경과조치 나도 해당됨?' — 바로 앞에서 다른 학번 이야기로 말한 조치와, 그것이 이 학번에도 걸리는지의 글. 없으면 None."""
    text = before[-1]
    other, topic = _YEAR.search(text), _topic(text)
    if not other or 2000 + int(other[1]) == year or topic not in ('심층상담', '캡스톤', '기초·균형교양'):
        return None
    write = {'심층상담': _counsel_text, '캡스톤': _capstone_text, '기초·균형교양': _liberal_text}[topic]
    words = {
        '심층상담': '심층상담',
        '캡스톤': '산학캡스톤디자인2',
        '기초·균형교양': '기초교양 및 균형교양 이수 의무 면제',
    }[topic]
    span = _applies(kg, words)
    if not span or year > _last_year(kg):
        return None
    inside = span[0] <= year <= span[1]
    return topic, '%s — %s' % ('해당됨' if inside else '해당되지 않음', write(kg, year))


_NO_TABLE = (
    '자료에서 확인되지 않음 — 19쪽 경과조치는 2024학년도 교육과정까지만 다루고, %d학번에게 적용되는 내용은 자료에 없음'
)


def _measures_text(kg, year):
    credits, others = cohort_rules._credits_of_cohort(kg, year), cohort_rules._measures_for(kg, year).values()
    if not credits:
        return _NO_TABLE % year
    names = [n for n in others if '적용년도' not in n and not n.startswith('* ( )')]
    return (
        '해당됨 — %d학번은 19쪽 경과조치의 %s 구간에 들어감. 이수 학점은 %s이 소급 적용되고, 그 밖에 적힌 것은 %s'
        % (
            year,
            credits[0],
            ', '.join('%s %d학점' % x for x in credits[1].items()),
            '; '.join(names) or '없음',
        )
    )


def _applies(kg, words):
    """그 경과조치가 적힌 교육과정 연도의 처음과 끝. 자료에 적힌 연도만 본다."""
    years = [
        y
        for y in range(2002, kg.curriculum['연도'])
        if any(words in name for name in cohort_rules._measures_for(kg, y).values())
    ]
    return (years[0], years[-1]) if years else None


def _last_year(kg):
    """경과조치 표가 다루는 마지막 교육과정 연도."""
    return max(y for y in range(2002, kg.curriculum['연도']) if cohort_rules._credits_of_cohort(kg, y))


def _duty_text(kg, year, words, yes, no):
    """그 학번이 구간 안이면 yes, 밖이면 no. 표가 다루지 않는 학번이면 자료에 없다고 한다."""
    if year > _last_year(kg):
        return _NO_TABLE % year
    span = _applies(kg, words)
    if not span:
        return '자료에서 확인되지 않음'
    where = {'처음': span[0], '끝': span[1], '학번': year}
    return (yes if span[0] <= year <= span[1] else no) % where


def _counsel_text(kg, year):
    return _duty_text(
        kg,
        year,
        '심층상담',
        '채우지 않아도 됨 — %(처음)d~%(끝)d 교육과정 적용 학생에게 "심층상담 6회 이상 이수 해제"가 적혀 있고 %(학번)d학번이 여기에 들어감(19쪽)',
        '6회 해제는 %(학번)d학번에게 적힌 것이 아님 — "심층상담 6회 이상 이수 해제"는 %(처음)d~%(끝)d 교육과정 적용 학생에게만 적혀 있고, %(학번)d학번이 드는 구간에는 심층상담이 적혀 있지 않음(19쪽). %(학번)d학번이 몇 번 해야 하는지는 자료에서 확인되지 않음',
    )


def _capstone_text(kg, year):
    return _duty_text(
        kg,
        year,
        '산학캡스톤디자인2',
        '해당됨 — %(처음)d~%(끝)d 교육과정 적용 학생은 Capstone Design2를 이수하지 않았으면 산학캡스톤디자인2를 꼭 이수해야 하고, %(학번)d학번이 여기에 들어감(19쪽)',
        '해당되지 않음 — 산학캡스톤디자인2를 꼭 이수해야 한다는 경과조치는 %(처음)d~%(끝)d 교육과정 적용 학생에게만 적혀 있음(19쪽). %(학번)d학번이 입학할 때의 교육과정에 따로 있던 요건은 자료에 없음',
    )


def _liberal_text(kg, year):
    credits = cohort_rules._credits_of_cohort(kg, year)
    return _duty_text(
        kg,
        year,
        '기초교양 및 균형교양 이수 의무 면제',
        '걸리지 않음 — %(처음)d~%(끝)d 교육과정 적용 학생은 기초교양과 균형교양 이수 의무가 면제되고, %(학번)d학번이 여기에 들어감(19쪽). 교양 학점은 '
        + ('%d학점을 채워야 함' % credits[1]['교양'] if credits else '따로 확인해야 함'),
        '면제가 적혀 있지 않음 — 기초교양·균형교양 이수 의무 면제는 %(처음)d~%(끝)d 교육과정 적용 학생에게만 적혀 있고 %(학번)d학번이 드는 구간에는 없음(19쪽). %(학번)d학번이 입학할 때의 교육과정이 정한 영역 요건은 자료에 없음',
    )


def own_credits(kg, user, sel, said, judged):
    """'(원래 제 학번은 교양을 몇 학점 들어야 돼요?) 전공선택은요?' — 성적표의 학번이 드는 19쪽 구간의 학점을 답에 넣는다."""
    q = said[-1]
    record = user.get('이수 내역') if judged and isinstance(user.get('이수 내역'), dict) else {}
    m = re.search(r'(20\d\d)학번', ' '.join(str(v) for k, v in record.items() if str(k).startswith('학생(')))
    year = int(m[1]) if m else None
    own = r'(?:원래\s*)?(?:제|내|저|나)\s*(?:의\s*)?학번'
    if not year or year >= kg.curriculum['연도'] or len(said) < 2 or not re.search(own, said[-2]):
        return user
    m = re.fullmatch(
        r'(?:그럼|그러면|근데)?(전공선택|전선|전공필수|전필|교양)(?:은|는)?(?:요)?(?:몇학점\S{0,8})?[?？]*', flat(q)
    )
    credits = cohort_rules._credits_of_cohort(kg, year)
    if not m or not credits or not re.search(r'교양|전공|전필|전선', said[-2]):
        return user
    kind = {'전선': '전공선택', '전필': '전공필수'}.get(m[1], m[1])
    return answer_with(
        user,
        '%d학번의 %s 기준 학점' % (year, kind),
        '%d학점 — 19쪽 경과조치의 %s 구간' % (credits[1][kind], credits[0]),
        '앞 질문에 이어 %d학번에게 적용되는 %s 기준 학점을 묻는다' % (year, kind),
    )


# order.py가 이 차례로 부른다
RULES = (duty, own_credits)
