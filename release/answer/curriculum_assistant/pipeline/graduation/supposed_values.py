"""'데이타통신까지 이수하면 전필 몇 학점이지?' — 가정한 과목·학점을 더하거나 뺀 뒤의 값.

가정은 고르기의 '물은 것'에서 읽고, 비어 있거나 덜 적힌 것은 질문의 글자로 채운다. 셈은 판정 프로그램(requirement_values._suppose)이 한다.
'물은 항목'의 '가정한 결과' 칸이 된다(question_focus.focus)."""

import re

from . import judging, requirement_values
from .open_requirements import open_requirements

CHANGES = ('더할 과목', '뺄 과목', '학점', '이름 없는 과목', '이름 없이 뺄 과목')

# 학점 앞에 적힌 말 → 요건 이름
_PART_WORDS = (
    ('자유선택', '졸업 잔여학점'),
    ('전공선택', '전공선택 학점'),
    ('전공필수', '전공필수 학점'),
    ('균형교양', '균형교양 학점'),
    ('기초교양', '기초교양 학점'),
    ('확대교양', '확대교양'),
)
# '…까지 들으면', '…도 들으면'
_ALSO = re.compile(
    r'(?:까지|마저|도)\s*(?:(?:다|모두|같이|함께|추가로|더|마저)\s*)*(?:들으|이수하|이수한다|수강하|신청하|마치|통과하|따|듣는다|하|채우)\s*면|(?:추가로|같이|함께)\s*(?:들으|이수하|수강하|통과하)\s*면|(?:까지|도)\s*면'
)
_WHEN_IF = re.compile(
    r'들으면|이수하면|수강하면|신청하면|마치면|통과하면|따면|듣는다면|이수한다면|수강한다면|통과한다면|들었을\s*때|이수했을\s*때|(?:들을|이수할|수강할)\s*(?:경우|때)'
)
_IF_TOOK = re.compile(
    r'(?:들으면|이수하면|수강하면|신청하면|마치면|통과하면|따면|들으면은|듣는다면|이수한다면|수강한다면|통과한다면|들었다고\s*치면|(?<!재)(?:들을|이수할|수강할)\s*(?:경우|때))'
)
# 가정한 과목을 듣는다고 말한 것이 아닌 꼴('뭐 들으면', '안 들으면', '빼면')
_NOT_TOOK = re.compile(
    r'(?:뭐|무엇|무슨|어떤|어느|몇\s*(?:과목|개))[^?.]{0,8}(?:들으면|이수하면|수강하면)|(?:안|못)\s*(?:들|이수|수강|통과|신청|따)|(?:듣지|이수하지|수강하지|통과하지)\s*(?:않|못)|빼|면제'
)
# '더 들어도 의미 없는 거 아냐?'
_USE = re.compile(r'의미|소용|쓸모|쓸데|헛수고|도움|필요\s*(?:가\s*)?(?:없|있)')


def _changes(asked):
    """물은 것 하나에 딸린 가정."""
    return asked.get('가정') or {}


def _said_part(asked, text):
    """'자유선택 18학점'이라고 말한 가정이 다른 요건에 이어졌으면, 학점 바로 앞에 적힌 구분을 따른다."""
    rows = _changes(asked).get('학점')
    if not isinstance(rows, list):
        return asked
    fixed = []
    for row in rows:
        named = set()
        if isinstance(row, dict) and row.get('학점') is not None:
            credits = re.escape(str(judging._num(row['학점'])))
            named = {
                item
                for word, item in _PART_WORDS
                if re.search(
                    word + r'\s*(?:교과목|과목)?\s*(?:을|를|으로|은|는)?\s*(?<!\d)%s\s*학점' % credits, text or ''
                )
            }
        same = sum(isinstance(x, dict) and x.get('학점') == row.get('학점') for x in rows) if named else 0
        fixed.append(dict(row, 항목=named.pop()) if len(named) == 1 and same == 1 else row)
    return asked if fixed == rows else dict(asked, 가정=dict(asked['가정'], 학점=fixed))


def _picked_names(kg, sel):
    """고른 과목의 이름."""
    return list(dict.fromkeys(kg.courses[c]['name'] for c in sel.get('courses') or [] if c in kg.courses))


def _with_before(kg, asked, sel, spoken):
    """'(데이타통신 들으면 전필 다 채워?) 심층상담까지 들으면?' — 가정에 심층상담만 들어 있으면, 풀이의 가정 절에 든 앞의 과목도 함께 넣는다."""
    normal = requirement_values._n
    changes = _changes(asked)
    adding = [x for x in changes.get('더할 과목') or [] if isinstance(x, str)]
    reading = str(sel.get('question_resolved') or '')
    found = _WHEN_IF.search(reading)
    if (
        asked.get('연산') != '가정'
        or not adding
        or changes.get('뺄 과목')
        or not found
        or not _ALSO.search(spoken or '')
        or re.search(r'빼|제외|말고|대신', reading[: found.end()])
    ):
        return asked
    clause, said, have = normal(reading[: found.end()]), normal(spoken), {normal(x) for x in adding}
    more = [
        name
        for name in _picked_names(kg, sel)
        if normal(name) in clause
        and normal(name) not in said
        and not any(normal(name) in x or x in normal(name) for x in have)
    ]
    return dict(asked, 가정=dict(changes, **{'더할 과목': (more + adding)[:4]})) if more else asked


def _if_took(kg, sel, spoken):
    """'데이타통신까지 이수하면 …'인데 고르기가 가정을 비워 두었으면, 질문에 이름이 적힌 과목을 들었다고 본다. → 과목 이름들"""
    from ..rules import requirement_rules

    if not _IF_TOOK.search(spoken or '') or _NOT_TOOK.search(spoken or ''):
        return []
    normal = requirement_values._n
    mentioned = dict.fromkeys(str(x.get('언급') if isinstance(x, dict) else x) for x in sel.get('mentions') or [])
    names = [x for x in mentioned if len(normal(x)) > 1 and not requirement_rules.said_requirements(kg, x)]
    if not names:
        names = [name for name in _picked_names(kg, sel) if normal(name) in normal(spoken)]
    return names if len(names) <= 4 else []


def _then(row):
    """가정한 뒤의 값. 범위로 나오면 많은 쪽."""
    return row.get('많으면') or row['가정하면']


def _useful(rows, met, result):
    """'인문예술 하나 더 들어도 의미없는 거 아냐?'의 답: 새로 채워지거나 모자란 학점이 줄어드는 요건이 있는지."""
    from .compact_table import least

    def lack(value, need):
        return value.get('부족') or least(dict(value, 기준=need)) or 0

    less = []
    for row in rows:
        if row['지금'] and row['요건'] not in met:
            now, then = lack(row['지금'], row['기준']), lack(_then(row), row['기준'])
            if now > then:
                less.append('%s(%s → %s학점 부족)' % (row['요건'], judging._num(now), judging._num(then)))
    helps = ['지금 안 채워진 %s 요건이 새로 채워짐' % '·'.join(met)] if met else []
    helps += ['모자란 학점이 줄어듦: ' + ', '.join(less)] if less else []
    if not helps:
        return '새로 채워지거나 모자란 학점이 줄어드는 요건이 없음'
    text = '졸업 요건에 도움이 됨 — ' + '. '.join(helps)
    total = next((r for r in result.get('요건별') or [] if r['요건'] == '졸업학점'), {})
    unchanged = total.get('결과') == '부족' and not any(r['요건'] == '졸업학점' for r in rows)
    if unchanged and total.get('부족'):
        text += '. 다만 졸업학점에서 모자란 %s학점은 줄지 않음' % judging._num(total['부족'])
    return text


def _value(value, need):
    """'12학점(부족, 부족 3학점)'"""
    from .compact_table import least

    free = least(dict(value, 기준=need))
    if free:
        return '%s(%s)' % (value['학생'], '자유선택만 세면 부족 %s학점' % free)
    return '%s(%s)' % (
        value['학생'],
        value['결과'] + (', 부족 %s학점' % value['부족'] if value.get('부족') else ''),
    )


def _change_line(row, basis):
    """바뀌는 요건 하나: '기준 … | 지금 … → 가정하면 …'"""
    then = _value(row['가정하면'], row['기준'])
    if row.get('많으면'):
        then += ' ~ ' + _value(row['많으면'], row['기준'])
    return '기준 %s | %s %s → 가정하면 %s' % (
        row['기준'],
        basis,
        '%s(%s)' % (row['지금']['학생'], row['지금']['결과']) if row['지금'] else '해당 없음',
        then,
    )


def _newly_lacking(rows):
    """가정 때문에 새로 모자라게 되는 요건."""
    from .compact_table import least

    def lacks(value, need):
        return value['결과'] == '부족' or bool(least(dict(value, 기준=need)))

    return [
        r['요건'] for r in rows if r['지금'] and not lacks(r['지금'], r['기준']) and lacks(r['가정하면'], r['기준'])
    ]


def _newly_met(rows):
    """가정하면 새로 채워지는 요건."""
    return [
        r['요건']
        for r in rows
        if r['지금'] and r['지금']['결과'] != '충족' and r['가정하면']['결과'] == '충족' and _then(r)['결과'] == '충족'
    ]


def _suppose(kg, state, result, courses, asked, talk='', asks_use=False):
    """가정 하나 → 처리한 것과 바뀌는 요건(지금 → 가정하면). 더하거나 뺀 것이 없으면 None. asks_use: 도움이 되는지를 물었는가."""
    from .compact_table import verdict

    got = requirement_values._suppose(kg, state, result, courses, asked, talk)
    handled = [x['처리'] for x in got['가정 처리']]
    out = {'가정': ['%s: %s' % (x.get('과목 언급') or x.get('항목'), x['처리']) for x in got['가정 처리']]}
    if not got['계산함'] and not any(k in x for x in handled for k in ('이미 취득', '지금 값 그대로')):
        # 셈하지 못했으면 맞는 과목이 여럿이라는 것만 알린다
        return out if any('하나로' in x or '서로 달라' in x for x in handled) else None

    rows, left_out = got['바뀌는 요건'], got['넣지 못한 것']
    out['바뀌는 요건' + ('(%s 빼고 계산한 값)' % ', '.join(left_out) if left_out else '')] = {
        row['요건']: _change_line(row, got['바탕']) for row in rows
    } or '없음'
    if got['학점 합계의 변화']:
        out['구분별 학점의 변화'] = got['학점 합계의 변화']
    lacking, met = _newly_lacking(rows), _newly_met(rows)
    if lacking:
        out['가정 때문에 새로 모자라게 되는 요건'] = lacking
    if met:
        out['가정하면 새로 채워지는 요건'] = met
    if asks_use and got['계산함'] and not _changes(asked).get('뺄 과목'):
        out = dict({'답': _useful(rows, met, result)}, **out)
    out['가정한 뒤 결론'] = verdict(got['가정한 뒤 결론'], got['가정한 뒤 요건별'])
    if got['계산함']:
        out['가정한 뒤 모자란 요건'] = open_requirements({'요건별': got['가정한 뒤 요건별']})['모자란 요건']
    return out


def supposed_results(kg, sel, state, result, courses, talk, spoken):
    """질문의 가정마다의 결과. 가정이 둘로 나뉘었으면('졸업논문 통과하고 심층상담 들으면') 모두 함께 넣은 값도 준다."""

    def suppose(changes, talk, asks_use=False):
        return _suppose(kg, state, result, courses, {'연산': '가정', '가정': changes}, talk, asks_use)

    text = '%s %s' % (sel.get('question_resolved') or '', spoken or '')
    done, results = [], []
    for asked in sel.get('물은 것') or []:
        if isinstance(asked, dict):
            asked = _with_before(kg, _said_part(asked, text), sel, spoken)
        changes = asked.get('가정') if isinstance(asked, dict) else None
        if asked.get('연산') != '가정' or not changes or not any(changes.get(k) for k in CHANGES) or changes in done:
            continue
        done.append(changes)
        results.append(_suppose(kg, state, result, courses, asked, talk, bool(_USE.search(spoken))))
    if len(done) > 1:
        together = suppose({k: [x for changes in done for x in changes.get(k) or []] for k in CHANGES}, talk)
        results.append(together and dict({'위의 가정을 모두 함께': True}, **together))
    if not done:
        took = _if_took(kg, sel, spoken)
        if took:
            results.append(suppose({'더할 과목': took}, talk))
    return [x for x in results if x]
