"""학점·과목 요건을 물은 질문의 규칙: 꼭 들어야 하는지, 나눈 구분을 채우면 전체가 끝나는지, 최소전공과 심화전공, 함께 물은 것.

다른 파일은 요건 규칙을 모두 이 모듈에서 부른다. 나눠 둔 것
- requirement_name_rules: 질문이 말한 요건 이름을 그래프의 요건에 잇기
- requirement_left_rules: '얼마나 남았어요?'가 어느 요건의 남은 것인지"""

import re
from decimal import Decimal

from ..understanding import credit_observations
from . import area_rules, cohort_rules
from ..added_documents.base_curriculum import base_only
from .requirement_left_rules import left_grad, left_whole
from .requirement_name_rules import (
    asked_names,
    co_label,
    named_reading,
    requirement_table,
    requirements,
    rows_of,
    said_groups,
    said_requirements,
    short_gloss,
    short_kind,
    spelled_text,
    whole_named,
)
from .shared import (
    MUST,
    WHAT_TAKE,
    answer_with,
    decimal_text,
    flat,
    flat_no_marks,
    number_text,
    ordinary,
    put_row,
    with_josa,
)

__all__ = [
    # 이 파일
    'both_named',
    'known_words',
    'list_kind',
    'min_adv',
    'must',
    'must_take',
    'not_same',
    'parts_enough',
    'recommended',
    'split_major',
    'split_sum',
    'topic',
    'with_total',
    # 요건 이름
    'asked_names',
    'co_label',
    'named_reading',
    'requirement_table',
    'requirements',
    'rows_of',
    'said_groups',
    'said_requirements',
    'short_gloss',
    'short_kind',
    'spelled_text',
    'whole_named',
    # 남은 것
    'left_grad',
    'left_whole',
]

UNSETTLED = '원문이 정하지 않음'  # 그래프의 주장에서 원문이 답을 정하지 않은 것의 표시
UNSETTLED_KIND = '원문이 정하지 않은 것'  # 그런 것을 근거에 적을 때의 종류

# 두 몫과 그 합(최소전공·심화전공)

_SPLIT = re.compile(r'따로|각각|나눠|나누|나뉘|별도|별개|구분해|합쳐|합치|합산|합해|묶어')


def split_sum(kg, note, sel):
    """'최소전공 24랑 심화 33 따로 나눠서 채워야 돼?' — 두 요건의 합이 따로 요건으로 정해져 있고(그래프의 '합계') 어느 과목이 어느 몫인지 원문이 정하지 않았으면, 둘을 합쳐서 본다는 값을 준다."""
    question = str(note.get('질문') or '')
    if not _SPLIT.search(question) or re.search(r'학기|학년|배분|얼마|몇', question):
        return note
    said = _credits_in(question)
    for whole, parts in _sums_asked(kg, sel, question, said):
        undecided = _undecided_courses(kg, parts)
        if not undecided:
            continue
        sources = next(
            (x.get('출처') for x in note.get('근거') or [] if isinstance(x, dict) and x.get('항목') == kg.name(whole)),
            None,
        )
        by_officer = '(학사담당자 확인)' if any('학사담당자' in str(s) for s in sources or []) else ''
        return put_row(note, _split_row(kg, question, said, whole, parts, undecided, by_officer))
    return note


def _value(kg, node):
    """요건의 기준값."""
    return (kg.nodes[node]['attrs'] or {}).get('value')


def _part_word(kg, node):
    """이 몫을 부르는 앞말('최소전공 …' → '최소')."""
    return re.sub(r'전공$', '', kg.nodes[node]['name'].split()[0])


def _credits_in(question):
    """질문이 말한 학점들. 학번·학년·학기·과목 수는 뺀다('26학번인데 …'의 26은 학점이 아니다)."""
    rest = re.sub(
        r'(?<!\d)(?:20)?\d\d\s*(?:학번|년)|[1-4]\s*학년|[12]\s*학기|\d\s*학점\s*(?:짜리|과목)|\d+\s*(?:과목|개)',
        ' ',
        question,
    )
    return {int(x) for x in re.findall(r'(?<!\d)\d{1,3}(?!\d)', rest)}


def _sums_asked(kg, sel, question, said):
    """질문이 두 몫을 모두 말한 합계 요건 → (합계, 몫들). 말한 학점이 맞는 합을 먼저('… 합쳐서 78학점 채우면')."""
    picked = [i for i in sel.get('nodes') or [] if i in kg.nodes]
    chosen = {i for i in picked if kg.nodes[i]['kind'] == '요건'} | {r for i in picked for r in kg.targets(i, '요건')}

    def values(whole):
        return {_value(kg, whole), *(_value(kg, p) for p in kg.sources(whole, '합계'))}

    wholes = sorted(
        {t for i in chosen for t in kg.targets(i, '합계')}, key=lambda whole: (-len(said & values(whole)), whole)
    )
    for whole in wholes:
        parts = kg.sources(whole, '합계')
        if (
            len(parts) >= 2
            and _value(kg, whole) is not None
            and not said - values(whole)
            and (set(parts) <= chosen or said & values(whole))
            and all(_part_word(kg, p) in question for p in parts)
        ):
            yield whole, parts


def _undecided_courses(kg, parts):
    """어느 과목이 어느 몫인지 원문이 정하지 않았다는 말. 그런 표시가 없으면 None."""
    return next(
        (
            c.get('세부')
            for p in parts
            for c in kg.claims.get(p) or []
            if c.get('해결') == UNSETTLED
            and c.get('관계') == '구성 과목'
            and all(kg.nodes[x]['name'].split()[0] in str(c.get('세부')) for x in parts)
        ),
        None,
    )


def _part_label(kg, part):
    """'최소전공 45(전공필수 21 + 전공선택 24)'."""
    head, value = kg.nodes[part]['name'].split()[0], _value(kg, part)
    inner = [
        (kg.nodes[s]['name'].replace(head, '', 1).split()[0], _value(kg, s))
        for s in sorted(kg.sources(part, '합계'), key=lambda s: _value(kg, s) or 0)
    ]
    detail = ''
    if len(inner) > 1 and sum(v or 0 for _n, v in inner) == value:
        detail = '(%s)' % ' + '.join('%s %s' % x for x in inner)
    return '%s %s%s' % (head, value, detail)


def _split_row(kg, question, said, whole, parts, undecided, by_officer):
    """split_sum의 답 한 줄."""
    value = _value(kg, whole)
    merged_is_enough = (
        re.search(r'합쳐|합치|합산|합해|묶어', question)
        and re.search(r'되|돼|된|맞|괜찮|인정', question)
        and not re.search(r'따로|각각|나눠|별도|별개|안\s*(?:되|돼|맞)', question)
        and (not said or value in said)
    )  # '합쳐서 78학점 채우면 되는 거야?'
    in_order = sorted(parts, key=lambda p: question.find(_part_word(kg, p)))
    labels = ' + '.join(_part_label(kg, p) for p in in_order)
    basis = [kg.nodes[p]['name'] for p in parts] + [kg.nodes[whole]['name']]
    if merged_is_enough:
        outer = max(
            (t for x in (whole, *parts) for t in kg.targets(x, '합계') if (_value(kg, t) or 0) > value),
            key=lambda t: _value(kg, t),
            default=None,
        )
        if outer and re.search(
            r'(?<!최소)(?<!심화)(?<!최소\s)(?<!심화\s)전공(?:\S{0,2}\s*(?:다|전부|모두|전체|끝)|\s*학점)', question
        ):  # '합쳐서 57학점이면 전공 다 채운 거 맞아?' — 57은 전공선택만의 합
            text = '아님 — %s학점은 %s을 합친 값이고, 전공은 전공필수까지 합쳐 %s학점 이상이어야 함' % (
                value,
                ' + '.join(_part_label(kg, p) for p in parts),
                _value(kg, outer),
            )
            basis = [kg.nodes[whole]['name'], kg.nodes[outer]['name']]
        else:
            required = next((s for p in parts for s in kg.sources(p, '합계') if '필수' in kg.nodes[s]['name']), None)
            text = '맞음 — 둘(%s)을 합친 %s학점 이상이면 둘 다 채운 것%s. %s두 몫을 나누어 각각 맞추는 기준은 없음(%s 원문이 정하지 않음)' % (
                labels,
                value,
                by_officer,
                '그 안에 전공필수 %s학점이 들어 있어야 하고, ' % _value(kg, required) if required else '',
                undecided,
            )
    else:
        text = '%s둘(%s)을 합친 %s학점 이상%s%s — %s 원문이 정하지 않아, 과목을 나눠 따로 채웠는지 볼 기준이 없음' % (
            '따로가 아니라 합쳐서 봄 — ' if re.search(r'따로|각각|나눠|나누|나뉘|별도|별개|구분해', question) else '',
            labels,
            value,
            '으로 봄',
            by_officer,
            undecided,
        )
    return {'계산': '두 기준을 따로 채워야 하는지', '답': text, '기준': basis}


def split_major(kg, note, heard, need):
    """'전필 21 다 들었고 전선 30 들었어요. 최소전공은 채운 건가요?', '심화전공은요?' — 말한 전공선택을 최소전공 몫부터 채운 것으로 나누어 견준 줄. 그런 질문이 아니면 None.
    heard: said_credits가 읽은 학점, need: 구분마다의 기준 학점."""
    from ..understanding.said_credits import _SPLIT

    question = str(note.get('질문') or '')
    least, deep, must, choice = (need.get(k) for k in ('최소전공', '심화전공', '전공필수', '전공선택'))
    full = heard['다 채움']
    had = {part: Decimal(v) for part, v in heard['들음'] if v is not None}
    if (
        not _SPLIT.search(question)
        or None in (least, deep, must, choice)
        or least - must + deep != choice
        or re.search(r'차이|뜻|뭐(?:야|예|에|죠|지)|무엇|뭔|왜|합쳐|합하|더하', question)
        or heard['듣는']
        or heard['들을']
        or heard['목표']
        or {'최소전공', '심화전공'} & (set(had) | set(full))
    ):
        return None
    had_must, had_choice = (need[k] if k in full or '전공' in full else had.get(k) for k in ('전공필수', '전공선택'))
    if had_choice is None:
        return None
    choice_in_least = least - must  # 최소전공에 드는 전공선택
    out = []
    if had_must is not None:
        out.append(_least_major_line(least, must, choice_in_least, had_must, had_choice))
    out.append(_deep_major_line(deep, choice_in_least, had_choice))
    return {
        '계산': '최소전공과 심화전공으로 나눠 보면',
        '답': '. '.join(out)
        + '. 전공선택을 최소전공 몫부터 채운다고 본 셈이고, 어느 과목이 어느 몫인지는 원문이 정하지 않음',
    }


def _least_major_line(least, must, choice, had_must, had_choice):
    """최소전공(전공필수 must + 전공선택 choice)을 채웠는지."""
    n = decimal_text
    lacks = {'전공필수': max(Decimal(0), must - had_must), '전공선택': max(Decimal(0), choice - had_choice)}
    if any(lacks.values()):
        state = '%s학점 부족(%s)' % (
            n(sum(lacks.values())),
            ' + '.join('%s %s' % (part, n(v)) for part, v in lacks.items() if v),
        )
    else:
        state = '채움(전공필수 %s, 전공선택 %s 가운데 %s)' % (n(had_must), n(had_choice), n(choice))
    return '최소전공 %s학점(전공필수 %s + 전공선택 %s)은 %s' % (n(least), n(must), n(choice), state)


def _deep_major_line(deep, choice_in_least, had_choice):
    """최소전공 몫을 뺀 나머지 전공선택으로 심화전공을 채웠는지."""
    n = decimal_text
    got = max(Decimal(0), had_choice - choice_in_least)
    if got >= deep:
        state = '채움'
    elif got:
        state = '%s학점 부족(최소전공 몫 %s학점을 뺀 나머지 전공선택 %s학점이 들어감)' % (
            n(deep - got),
            n(choice_in_least),
            n(got),
        )
    else:
        state = '%s학점 부족(전공선택 %s학점이 모두 최소전공 몫에 들어감)' % (n(deep), n(had_choice))
    return '심화전공(전공선택 %s학점)은 %s' % (n(deep), state)


def min_adv(kg, user, sel, said, judged):
    """'심화전공이랑 최소전공 합치면 얼마죠' — 두 기준을 더한 값으로 답한다."""
    question = said[-1]
    if (
        judged
        or not re.search(r'심화\s*전공', question)
        or not re.search(r'최소\s*전공', question)
        or not re.search(r'합|더하|총|모두', question)
        or re.search(r'전선|전공\s*선택|학번|차이', question)
    ):
        return user
    least, deep = (kg.nodes.get(i) for i in ('R.MAJOR.MIN45', 'R.MAJOR.ADV'))
    if not least or not deep:
        return user
    least, deep = float(least['attrs']['value']), float(deep['attrs']['value'])
    return answer_with(
        user,
        '최소전공과 심화전공의 학점 합',
        '%s학점 — 최소전공 %s(전공필수 21 + 전공선택 24) + 심화전공 %s(전공선택)'
        % (number_text(least + deep), number_text(least), number_text(deep)),
        '최소전공과 심화전공을 합친 학점을 묻는다',
    )


# 나눈 구분과 전체

_SHORT_WORD = re.compile(r'(?:전필|전선|기교|균교|확교|교잔|자선|졸잔)(?:과목|학점)?')


def known_words(note):
    """'자료에서 찾지 못한 이름'에서 이수구분의 줄임말('전필')을 뺀다. 그대로 두면 '자료에 없다'고 답하기 쉽다."""
    lost = note.get('자료에서 찾지 못한 이름')
    if not isinstance(lost, list):
        return note
    keep = [x for x in lost if not _SHORT_WORD.fullmatch(re.sub(r'\s', '', str(x)))]
    if len(keep) == len(lost):
        return note
    if not keep:
        return {k: v for k, v in note.items() if k != '자료에서 찾지 못한 이름'}
    return {k: (keep if k == '자료에서 찾지 못한 이름' else v) for k, v in note.items()}


_PARTS = {
    '전공': (('전공필수', r'전공\s*필수|전필'), ('전공선택', r'전공\s*선택|전선')),
    '교양': (('기초교양', r'기초\s*교양|기교'), ('균형교양', r'균형\s*교양|균교'), ('확대교양', r'확대\s*교양|확교')),
}


def parts_enough(kg, note, sel):
    """'전필이랑 전선만 채우면 전공은 끝나는 거지?' — 말한 구분의 기준을 더하면 전체 기준이 되는지 답한다."""
    question = str(note.get('질문') or '')
    m = re.search(
        r'(?:만|다|모두|전부|마저)\s*(?:다\s*|전부\s*|모두\s*)?(?:채우|채워|들으|들어|이수하|이수해|끝내|따|하|맞추)\S{0,2}(?:면|만)\S{0,2}\s*(전공|교양)(?:은|는|이|도|\s*학점|\s*요건)?\s*(?:이제\s*)?(?:다\s*|전부\s*|모두\s*)?(?:끝|채우|채워|채운|완료|충족|되는|돼|된)',
        question,
    )
    if (
        not m
        or re.search(r'\d|따로|각각|나눠|학기|학년|부전공|복수|연계|융합', question)
        or credit_observations.basis(kg, sel)['kind'] != 'current'
    ):
        return note
    before, after = question[: m.start()], question[m.end() :]
    if re.search(r'(?<![가-힣])(?:안|못)\s|말고|빼|대신|없이|제외|않|아니', before) or re.search(
        r'교양|전공|졸업|몇|얼마', after
    ):
        return note  # '전필 안 듣고 전선만 채우면 전공은 끝나?' · 뒤에 다른 것을 물은 말
    whole = m[1]
    named = [part for part, pattern in _PARTS[whole] if re.search(pattern, before)]
    if len(named) < 2:
        return note
    table = requirement_table(kg)

    def credits_of(name):
        return (kg.nodes.get(table.get(name)) or {}).get('attrs', {}).get('value')

    values, total = {part: credits_of(part) for part in named}, credits_of(whole)
    if total is None or any(v is None and part != '확대교양' for part, v in values.items()):
        return note
    row = {
        '계산': '%s을 채우면 %s이 끝나는지' % ('·'.join(named), whole),
        '답': _parts_text(whole, total, values),
    }
    read = '%s을 모두 채웠다고 가정하면 %s 요건이 그것으로 끝나는지, 더 채울 것이 남는지 묻는다' % (
        '·'.join(named),
        whole,
    )
    return dict(note, **{'질문 풀이': read, '계산': [row] + list(note.get('계산') or [])})


def _parts_text(whole, total, values):
    """parts_enough의 답. values: 말한 구분마다의 기준 학점(확대교양은 None)."""
    got = sum(v or 0 for v in values.values())
    text = ' + '.join(
        '%s %s학점' % (part, v) if v is not None else '%s(최소 학점 기준 없음)' % part for part, v in values.items()
    )
    if got < total:
        return '아님 — 최소 기준만 채우면 %s = %s학점이라 %s 기준 %s학점까지 %s학점이 더 필요함(교양 잔여학점 — 기초·균형·확대교양 어느 구분의 과목으로나 채움)' % (
            text,
            got,
            whole,
            total,
            total - got,
        )
    if whole == '전공':
        return '맞음 — %s = %s학점으로 %s 기준 %s학점과 같아, 둘을 기준대로 모두 채우면 %s은 끝남(전공필수는 정해진 9과목을 모두 이수)' % (
            text,
            got,
            whole,
            total,
            whole,
        )
    return '맞음 — %s = %s학점으로 %s 기준 %s학점을 채움' % (text, got, whole, total)


# 꼭 들어야 하는 과목

_MUST = re.compile(
    r'(?:꼭|반드시|필수로|무조건|의무로|의무적으로)\s*(?:다\s*)?(?:들어야|들어야만|이수해야|수강해야|해야)'
)

_KIND = re.compile(r'전공|교양|전필|전선|기교|균교|학점|영어|영역|논문|상담|실습|캡스톤')


def must_take(kg, sel, q):
    """'내가 꼭 들어야 하는 건 언제 들을 수 있어?'에 전공필수만 골랐으면 기초교양의 필수 묶음도 더한다. 더했으면 True. 구분이나 다른 학번을 말한 질문은 그대로 둔다."""
    nodes = sel.get('nodes') or []
    if (
        sel.get('route') != 'LOOKUP'
        or not _MUST.search(q)
        or _KIND.search(q)
        or re.search(r'[1-4]\s*학년|학번', q)
        or 'CS.MAJOR_REQ9' not in nodes
        or (sel.get('slots') or {}).get('curriculum_year') not in (None, kg.curriculum['연도'])
        or sel.get('courses')
    ):
        return False
    basic = [
        n
        for n in kg.nodes
        if kg.nodes[n]['kind'] == '과목 묶음'
        and kg.applies(n)
        and n not in nodes
        and any(
            kg.nodes[a]['kind'] == '영역' and 'A.GE.BASIC' in kg.sources(a, '구성') for a in area_rules.areas(kg, n)
        )
    ]
    if not basic or any(
        n.startswith('A.GE') or kg.nodes[n]['kind'] == '과목 묶음' and n != 'CS.MAJOR_REQ9'
        for n in nodes
        if n in kg.nodes
    ):
        return False
    sel['nodes'] = nodes + basic
    sel['question_resolved'] = (
        str(sel.get('question_resolved') or q).rstrip('. ') + ' (전공필수 과목과 기초교양의 영역별 필수 과목 모두)'
    )
    sel['꼭 들을 것에 더함'] = basic
    return True


def must(kg, note, sel, said):
    """'산학캡스톤디자인1도 안 하면 졸업 못 해?'·'26학번인데 한국사 들어야 돼?' — 전공필수와 기초교양의 필수 묶음에 드는 과목인지 답한다."""
    from ..graduation import requirement_values

    question = str(said[-1])
    if (
        not MUST.search(question)
        or WHAT_TAKE.search(question)
        or not ordinary(kg, sel)
        or sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE')
        or re.search(
            r'친구|편입|전과|재수강|F(?![A-Za-z])|면제|토익|토플|텝스|영어\s*점수|실습|합계|시간|시수|\d\s*학점|※|부전공|복수',
            question,
        )
    ):
        return note
    codes = [c for c in sel.get('courses') or [] if c in kg.courses] or _courses_mentioned(kg, sel)
    if not codes or len(codes) > 4:
        return note
    out = {}
    for code in codes:
        course = kg.courses[code]
        reason = requirement_values.must_take(
            kg,
            {'학수번호': code, '이수구분': course['attrs'].get('classification'), '과목명': course['name']},
        )
        if '가운데 1과목' in reason:
            head = '이 과목이 아니어도 되지만 묶음 가운데 1과목은 이수해야 함 — '
        elif reason.startswith('꼭 이 과목이어야'):
            head = '필수가 아님 — '
        else:
            head = ''
        out[course['name']] = head + reason
    if all(not v.startswith(('필수가 아님', '이 과목이 아니어도')) for v in out.values()):
        return note  # 필수인 과목은 근거에 이미 있음
    return put_row(
        note, {'계산': '졸업하려면 꼭 이수해야 하는 과목인지(%s 교육과정)' % kg.curriculum['연도'], '답': out}
    )


def _courses_mentioned(kg, sel):
    """고르기가 언급으로만 적은 말 가운데 이름이 똑같은 과목이 하나뿐인 것."""
    out = []
    for mention in sel.get('mentions') or []:
        word = flat(mention.get('언급'))
        same = [c for c, node in kg.courses.items() if len(word) >= 4 and flat(node['name']) == word]
        if len(same) == 1:
            out += same
    return out


def recommended(kg, user, sel, said, judged):
    """'(학과 권장 교과목) 그거 안 들으면 졸업 못하는 거였음?' — 권장 교과목은 필수가 아니고, 들으면 졸업학점에 들어간다고 답한다."""
    question = str(said[-1])
    if (
        'CS.RECOMMENDED' not in (sel.get('nodes') or [])
        or not re.search(r'안\s*(?:들|듣)|이수하지\s*않', question)
        or not re.search(r'졸업|되|돼|괜찮|문제', question)
    ):
        return user
    asks_if_fine = re.search(r'(?:들어도|들어두|듣고도|않아도)', question)
    return answer_with(
        user,
        '학과 권장 교과목 3과목(컴퓨터개론·컴퓨터프로그래밍·공업수학)을 듣지 않아도 졸업할 수 있는지',
        '%s — 학과가 권장하는 과목이고 졸업 필수 과목이 아님. 듣지 않아도 졸업 요건에 문제가 없고, 들으면 균형교양 학점으로 졸업학점에 들어감'
        % ('네, 듣지 않아도 됨' if asks_if_fine else '아니요, 듣지 않아도 졸업할 수 있음'),
    )


def not_same(kg, note, sel):
    """'학과지정교과목이 학과권장교과목인 거 아님?' — 구성 과목을 원문이 정하지 않은 항목과 과목이 적힌 묶음을 함께 물었으면, 둘이 같은지도 확인되지 않는다는 근거를 더한다."""
    if not re.search(r'권장|추천', flat_no_marks(' '.join(str(note.get(k) or '') for k in ('질문', '질문 풀이')))):
        return note
    _year, clauses = cohort_rules.clauses(kg, sel)

    def undecided(clause):
        """이 항목이 가리키지만 구성 과목이 적혀 있지 않은 교과목의 이름."""
        return next(
            (
                str(c['세부'])
                for c in kg.claims.get(clause) or []
                if c.get('관계') == '구성 과목' and c.get('해결') == UNSETTLED
            ),
            None,
        )

    released = [
        undecided(i)
        for i in clauses
        if '이수 해제' in kg.nodes[i]['name'] and '교과목' in kg.nodes[i]['name'] and undecided(i)
    ]
    groups = [
        n
        for n in set(sel.get('nodes') or [])
        if n in kg.nodes
        and kg.nodes[n]['kind'] == '과목 묶음'
        and any(c.get('관계') == '권장' for c in kg.claims.get(n) or [])
    ]
    if len(released) != 1 or len(groups) != 1:
        return note
    unknown, group = released[0], re.sub(r'\s*\(.*$', '', kg.nodes[groups[0]]['name'])
    row = {
        '항목': '%s %s의 관계' % (with_josa(unknown, '과', '와'), group),
        '종류': UNSETTLED_KIND,
        '내용': '%s이 어떤 과목인지 원문에 적혀 있지 않아, %s 같은 것인지 다른 것인지 이 자료로는 확인되지 않음. 이수 해제는 %s에 대한 것이고, %s은 이와 별개로 필수가 아님'
        % (unknown, with_josa(group, '과', '와'), unknown, group),
    }
    return dict(note, **{'근거': list(note.get('근거') or []) + [row]})


# 함께 물은 것


def _headed_items(kg):
    """설명 항목(교육목표·로드맵·인재상·진출분야…)을 부르는 이름의 마지막 낱말 → 항목."""
    out = {}
    for i, node in kg.nodes.items():
        if node['kind'] == '설명' and i.startswith('I.') and kg.applies(i):
            words = re.sub(r'\s*\(.*$', '', node['name']).split()
            if (
                words
                and '와' not in node['name'].split('(')[0]
                and '연계표' not in node['name']
                and len(words[-1]) >= 3
            ):
                out.setdefault(words[-1], i)
    return out


def both_named(kg, sel, q):
    """'교육목표와 로드맵 그리고 졸업하려는데 필수 과목들 나열해줘' — 이름으로 나란히 말한 항목을 풀이가 빠뜨렸으면 더한다. 더했으면 True."""
    if sel.get('route') != 'LOOKUP' or sel.get('courses') and not sel.get('nodes'):
        return False
    read = flat_no_marks(sel.get('question_resolved'))
    missed = {}
    for word, i in _headed_items(kg).items():
        if (
            i not in (sel.get('nodes') or [])
            and word not in read
            and re.search(
                re.escape(word)
                + r'\s*(?:와|과|랑|이랑|하고|,|및|그리고)|(?:와|과|랑|하고|,|및|그리고)\s*(?:\S+\s+)?'
                + re.escape(word),
                q,
            )
        ):
            missed[word] = i
    if not missed:
        return False
    sel['nodes'] = list(missed.values()) + (sel.get('nodes') or [])
    sel['나란히 물은 것'] = list(missed)
    sel['question_resolved'] = '%s 함께 물은 것: %s.' % (
        str(sel.get('question_resolved') or '').rstrip('. ') + '.',
        ', '.join(missed),
    )
    return True


_TOTAL = re.compile(
    r'(?<!전공)(?<!전공\s)(?<!교양)(?<!교양\s)(?<!필수\s)(?<!선택\s)(?:총\s*(?:몇|이수|졸업)?\s*학점|졸업\s*학점)\S{0,4}?\s*(?:이고|이며|이랑|랑|하고|와|과|,|그리고|\?)'
)


@base_only()
def with_total(kg, sel, q):
    """'졸업하려면 총 몇 학점이고 전공은 얼마나 들어야 해' — 총 학점을 함께 물었는데 전공만 골랐으면 졸업학점 요건을 더한다. 더했으면 True."""
    nodes = sel.get('nodes') or []
    goal = 'R.GRAD.TOTAL'
    if (
        sel.get('route') != 'LOOKUP'
        or goal not in kg.nodes
        or not nodes
        or not _TOTAL.search(q)
        or '졸업' not in q
        or not re.search(r'전공|교양|전필|전선|필수|잔여', _TOTAL.sub(' ', q))
        or any(n.startswith(('R.GRAD', 'G.GRAD')) for n in nodes)
        or (sel.get('slots') or {}).get('curriculum_year') not in (None, kg.curriculum['연도'])
    ):
        return False
    sel['nodes'] = [goal] + nodes
    sel['question_resolved'] = '%s. 졸업에 필요한 총 학점(졸업학점)도 함께 묻는다.' % str(
        sel.get('question_resolved') or q
    ).rstrip('. ')
    sel['함께 물은 총 학점'] = True
    return True


def list_kind(kg, sel, q, transcript):
    """'전선 목록 보여줘' — 목록을 물었는데 학점 요건을 골랐으면, 과목이 달린 그 이수구분의 영역으로 바꾼다. 말한 이수구분이 하나이고 성적표가 없을 때만."""
    if (
        transcript
        or sel.get('route') != 'LOOKUP'
        or not sel.get('list_courses')
        or sel.get('cypher')
        or sel.get('courses')
        or '학점' in q
    ):
        return
    names = [n for n, _i in said_requirements(kg, q)]
    nodes = [i for i in sel.get('nodes') or [] if i in kg.nodes]
    kinds = {c['attrs'].get('classification') for c in kg.courses.values()}
    if len(names) != 1 or names[0] not in kinds or not nodes or any(kg.nodes[i]['kind'] != '요건' for i in nodes):
        return
    areas = [i for i, n in kg.nodes.items() if n['kind'] == '영역' and n['name'].endswith(names[0])]
    if areas:
        sel['nodes'] = areas


def topic(said):
    """질문 풀이에 적을 이번 질문. 앞 질문이 있으면 함께 적는다."""
    question = str(said[-1]).strip()
    if len(said) > 1:
        return '"%s" — 바로 앞 질문 "%s"' % (question, str(said[-2]).strip())
    return '"%s"' % question


def gave_up(kg, user, sel, said, judged):
    """'복전 포기하면 지금까지 들은 경영 과목은 날아가나요?' — 이미 이수한 과목은 자유선택으로 인정된다는 답을 넣는다."""
    if not sel.get('중도 포기'):
        return user
    return answer_with(
        user,
        '부전공·제2전공·교직을 중간에 포기했을 때 이미 이수한 과목',
        '없어지지 않음 — 이미 이수한 교직과목·부전공과목·제2전공과목은 자유선택과목으로 인정됨(학사담당자 확인)',
        '다른 전공유형을 중간에 그만두면 이미 들은 그 과목들이 어떻게 되는지 묻는다',
        덧붙일_말='자유선택과목의 학점은 졸업 잔여학점을 채움',
    )
