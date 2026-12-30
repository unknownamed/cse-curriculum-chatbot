"""누가 들을 수 있는 교양인지: 계열 표시가 붙은 과목(AI융합기초), 학과별 수강제한, 개설학과와 관련학과.

컴퓨터공학과의 계열은 자료에 적혀 있지 않다. '보통 이공계열로 봄'으로 답할 때는 자료에 없다는 말을 함께 적고, sel['보통 이렇게 봄']에 표시를 남긴다.
차례: 계열 → 수강제한 → 개설학과·관련학과. 다른 파일은 area_rules를 거쳐 부른다."""

import re

from ..graduation import judging
from .shared import (
    USUAL_DEPT,
    USUAL_FIELD,
    add_row,
    answer_with,
    flat,
    letter_grade,
    requirement_rows,
)

UNSETTLED = '원문이 정하지 않음'  # 그래프의 주장에서 원문이 답을 정하지 않은 것의 표시
AI_BASICS = 'R.GE.BASIC.AI'  # AI융합기초 요건

# 계열 표시


def _ai_choices(kg):
    """AI융합기초에서 고르는 과목들 → [(과목 이름들, 대상 계열들)]. 계열 표시가 없으면 대상이 빈 목록."""
    return [
        (c['값'], c.get('조건') or [])
        for c in kg.claims.get(AI_BASICS) or []
        if c.get('관계') == '선택 대상' and isinstance(c.get('값'), list)
    ]


def _is_usual_dept(kg):
    """계열을 '보통 이공계열로 봄'이라고 답할 수 있는 학과의 자료인가."""
    return (kg.curriculum or {}).get('학과') == USUAL_DEPT


_ONLY_THESE = re.compile(
    r'(?:계열|학과|학년|학생|학번|학부|[가-힣]생|애들?|사람|과)\s*만\s*(?:들|듣|수강|신청|선택|고를|가능|되는|되나|돼|받)|(?:아니면|아닌\s*(?:사람|학생|애|다른)\S*|다른\s*(?:계열|학년|학기)\S*)\s*(?:\S+\s+){0,2}?(?:못|안\s*(?:되|돼)|들을\s*수|들어도|수강|가능)'
)

_FIELDS = {
    '이공': r'공대|공과대|이공|이과|자연계|자연대|컴공|컴퓨터\s*공',
    '인문': r'문과|인문|사회대|사회계|경영|상경|예체능|예대|미대|음대|체대',
}


def _other_field(kg, note, sel):
    """계열 표시가 붙은 과목을 그 계열이 아닌 학생이 들으면 어떻게 되는지 묻는 질문인가."""
    question = str(note.get('질문') or '')
    names = [kg.courses[c]['name'] for c in sel.get('courses') or [] if c in kg.courses]
    for name in names:
        question = question.replace(name, ' ')
    if not re.search(r'들으면|들어도|들었|듣|이수|수강|신청|인정|골라|선택', question):
        return False
    student = {field_name for field_name, words in _FIELDS.items() if re.search(words, question)}
    for claim in (c for n in sel.get('nodes') or [] for c in kg.claims.get(n) or []):
        if claim.get('관계') != '선택 대상' or '표시와 함께' not in str(claim.get('세부')):
            continue
        meant = {field_name for field_name in _FIELDS if field_name in str(claim.get('세부'))}
        if meant and student and not student & meant and any(name in (claim.get('값') or []) for name in names):
            return True
    return False


def only_these(kg, note, sel):
    """'자연공학계열을위한인공지능입문은 이공계열만 듣는 거예요?' — 표시된 대상이 아닌 학생의 수강을 원문이 정하지 않았으면 그것을 결론으로 준다. 없으면 None."""
    if not _ONLY_THESE.search(str(note.get('질문') or '')) and not _other_field(kg, note, sel):
        return None
    for claim in (c for n in sel.get('nodes') or [] for c in kg.claims.get(n) or []):
        if (
            claim.get('관계') == '수강 가능'
            and claim.get('값') is None
            and claim.get('해결') == UNSETTLED
            and '아닌' in str(claim.get('세부'))
        ):
            return {
                '계산': '표시된 대상이 아니어도 들을 수 있는지',
                '답': '원문이 정하지 않음(%s) — 된다고도 안 된다고도 적혀 있지 않음' % claim['세부'],
            }
    return None


def marked_pick(kg, user, sel, q):
    """'AI융합기초에서 컴공이 고를 수 있는 과목이 머에요' — 계열 표시가 없는 과목을 답으로, 표시가 붙은 과목은 따로 적는다."""
    if (
        'AI융합기초' not in flat(q)
        or not re.search(r'컴공|컴퓨터공|우리|저희|제가|내가|나는|저는', q)
        or not re.search(r'고를|고르|골라|들을|들어야|선택|택', q)
        or re.search(r'계열|이공|인문', q)
    ):
        return user
    free, with_mark = [], []
    for names, fields in _ai_choices(kg):
        if fields:
            mark = ', '.join(kg.name(i) for i in fields)
            with_mark += ['%s(%s 표시)' % (name, mark) for name in names]
        else:
            free += names
    if not free or not with_mark or (kg.curriculum or {}).get('학과') != '컴퓨터공학과':
        return user
    sel['보통 이렇게 봄'] = '계열'
    return add_row(
        {k: v for k, v in user.items() if k not in ('그래프 조회', '물은 항목')},
        {
            '계산': 'AI융합기초에서 컴퓨터공학과 학생이 고를 수 있는 과목(이 가운데 1과목)',
            '답': '%s — 계열 표시가 없어 누구나 고를 수 있음' % ', '.join(free),
            '계열 표시가 붙은 과목': '%s. 컴퓨터공학과는 보통 이공계열로 보므로 이공계열 표시 과목은 고를 수 있는 것으로 보고, 다른 계열 표시 과목은 대상이 아닌 것으로 봄(컴퓨터공학과의 계열은 자료에 적혀 있지 않음)'
            % ', '.join(with_mark),
        },
        '%s — "계산"의 답에 있는 과목을 고를 수 있는 과목으로 답하고, 계열 표시가 붙은 과목은 따로 적는다' % q.strip(),
    )


def marked(kg, user, sel, said, judged):
    """'자연공학계열을위한인공지능입문 들은걸로 AI융합기초 채워진거 맞아요?' — 계열 표시가 붙은 과목으로 채워지는지, 보통 이공계열로 보는 셈으로 답한다."""
    question = str(said[-1])
    if (
        not _is_usual_dept(kg)
        or not re.search(r'채워|채운|채웠|인정|되|돼|된|됐|됨|맞|충족|들어가', question)
        or re.search(r'면제|몇\s*학점', question)
    ):
        return user
    for names, fields in _ai_choices(kg):
        if not fields:
            continue
        asked = [name for name in names if flat(name) in flat(question)] or [
            name for name in names if judged and _taken_but_unsettled(question, judged, name)
        ]
        if not asked:
            continue
        if '계열' in flat(question).replace(flat(asked[0]), ''):
            return user  # 학생이 계열을 말했으면 근거로 답한다
        targets = [kg.name(i) for i in fields]
        sel['보통 이렇게 봄'] = '계열'
        if USUAL_FIELD in targets:
            text = '보통 채워지는 것으로 봄 — %s은 AI융합기초에서 고르는 과목이고 "%s" 대상으로 적혀 있는데, 컴퓨터공학과는 보통 %s로 봄'
        else:
            text = '보통 채워지지 않는 것으로 봄 — %s은 "%s" 대상으로 적혀 있는데, 컴퓨터공학과는 보통 %s로 봄. 대상이 아닌 계열의 학생이 들었을 때 인정되는지는 자료에 적혀 있지 않음'
        return answer_with(
            user,
            '%s(으)로 AI융합기초가 채워지는지' % asked[0],
            text % (asked[0], ', '.join(targets), USUAL_FIELD)
            + '(컴퓨터공학과의 계열은 교육과정 자료에 적혀 있지 않음)',
            '이 과목으로 AI융합기초가 채워지는지 묻는다',
        )
    return user


def _taken_but_unsettled(question, judged, name):
    """'AI융합기초 채워진 거 맞아요?' — 성적표에서 이 과목을 통과했는데 AI융합기초가 '확인하지 못함'으로 남아 있는가."""
    return (
        'AI융합기초' in flat(question)
        and any(flat(c.get('과목명')) == flat(name) and letter_grade(c) in judging.PASS_GRADES for c in judged[1])
        and (requirement_rows(judged[0]).get('AI융합기초') or {}).get('결과') == '확인하지 못함'
    )


_US = r'(?:컴공|컴퓨터공학과?|우리\s*(?:과|학과)|저희\s*(?:과|학과)?)'


def field(kg, user, sel, said, judged):
    """'컴공이 이공계열이야?', '인공지능입문 두 개 중에 컴공은 뭐 들어?' — 보통 이공계열로 본다고 답한다. 자료에 적혀 있는지를 물은 말은 다루지 않는다."""
    question = str(said[-1])
    if (
        not _is_usual_dept(kg)
        or re.search(r'원문|자료에|찍혀|적혀|써\s*있|명시|표기|나와\s*있', question)
        or len(flat(question)) > 60
    ):
        return user
    if (
        re.search(
            _US
            + r'\S{0,3}\s*(?:은|는|이|가|도)?\s*(?:이공|자연|공학|인문|문과|이과|무슨|어느|어떤)\s*(?:계열|계|쪽)?\S{0,3}\s*(?:이야|야|인가|인지|인거|맞|에\s*(?:들|속)|이에요|예요|임|이지|\?|$)',
            question,
        )
        and re.search(r'계열|이공|이과|문과', question)
        and '과목' not in question
        and '입문' not in question
    ):
        sel['보통 이렇게 봄'] = '계열'
        return answer_with(
            user,
            '컴퓨터공학과의 계열',
            '보통 %s로 봄 — 교육과정 자료에는 컴퓨터공학과의 계열이 적혀 있지 않음' % USUAL_FIELD,
            '컴퓨터공학과가 어느 계열인지 묻는다',
        )
    if (
        '인공지능입문' in flat(question)
        and re.search(r'둘\s*중|두\s*(?:개|과목)?\s*중|중에|어느|어떤|뭐|머|무엇', question)
        and re.search(_US + r'|저는|나는|제가|내가', question)
        and not re.search(r'학점|학기|학년|학수번호|뜻|다른', question)
    ):
        return _which_ai_course(kg, user, sel)
    return user


def _which_ai_course(kg, user, sel):
    """'인공지능입문 두 개 중에 컴공은 뭐 들어?'의 답. 이공계열 표시 과목이나 표시 없는 과목이 자료에 없으면 받은 것을 그대로 돌려준다."""
    choices = _ai_choices(kg)
    by_field = {kg.name(i): names for names, fields in choices for i in fields}
    free = [name for names, fields in choices if not fields for name in names]
    if USUAL_FIELD not in by_field or not free:
        return user
    sel['보통 이렇게 봄'] = '계열'
    return answer_with(
        user,
        '계열별 인공지능입문 가운데 컴퓨터공학과 학생의 과목',
        '둘 가운데서는 %s — "%s" 대상으로 적혀 있고 컴퓨터공학과는 보통 %s로 봄(자료에는 컴퓨터공학과의 계열이 적혀 있지 않음). 꼭 이 과목일 필요는 없고 %s 가운데 하나를 들어도 됨(AI융합기초는 1과목만 이수)'
        % (', '.join(by_field[USUAL_FIELD]), USUAL_FIELD, USUAL_FIELD, ', '.join(free)),
        '계열별 인공지능입문 가운데 어느 것인지 묻는다',
    )


_FIELD_OPEN = re.compile(r'계열: 컴퓨터공학과\(AI융합기초[^)]*\) — 원문이 정하지 않음(?:\s*\[[^\]]*\])*')


def field_line(kg, user, sel, said):
    """'그 중에 컴공은 AI 뭐 들어야 됨?' — 계열이 걸린 질문에서만, 근거의 '계열을 정하지 않음' 줄을 보통 이공계열로 본다는 줄로 바꾼다. 그 줄이 그대로 있으면 고르지 못한다고 답하기 쉽다."""
    if not _is_usual_dept(kg) or not re.search(
        r'계열|융합\s*기초|인공\s*지능|(?<![a-z])ai(?![a-z])', said[-1] + ' ' + str(sel.get('question_resolved')), re.I
    ):
        return user
    question = flat(said[-1])
    for course in kg.courses.values():  # 과목 이름 속의 '계열'은 뺀다
        if '계열' in course['name']:
            question = question.replace(flat(re.sub(r'^\([^)]*\)', '', course['name'])), '')
    if not re.search(r'계열|이공|컴공|컴퓨터공학과|우리과|저희과|우리학과', question) or re.search(
        r'계열학생|원문|자료|적혀|써|피지컬|코드', question
    ):
        return user
    out = {k: (v if k in ('질문', '앞 대화', '질문 풀이') else _replace_open_field(v)) for k, v in user.items()}
    if out == user:
        return user
    sel['계열을 보통으로 봄'] = True
    return out


def _replace_open_field(value):
    """값 안의 '계열: 컴퓨터공학과 — 원문이 정하지 않음'을 모두 바꾼 값."""
    if isinstance(value, dict):
        return {k: _replace_open_field(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_replace_open_field(v) for v in value]
    if not isinstance(value, str):
        return value
    return _FIELD_OPEN.sub(
        '계열: 컴퓨터공학과는 보통 이공계열로 봄 — 이공계열 표시 과목은 고를 수 있고 인문·사회·경영·예체능계열 표시 과목은 대상이 아닌 것으로 봄(컴퓨터공학과의 계열은 자료에 적혀 있지 않아 학과에 확인 필요)',
        value,
    )


def ai_short(said):
    """'(AI융합기초 뭐 들어요?) 인문사회계열 그거 들으면 안되나' — 줄여 말한 계열별 인공지능입문의 온 이름. 그런 말이 아니면 None."""
    question = said[-1]
    names = {'인문사회계열': '인문사회계열을위한인공지능입문', '자연공학계열': '자연공학계열을위한인공지능입문'}
    m = re.search(
        r'(인문사회계열|자연공학계열)(?:을|를)?\s*(?:위한)?\s*(?:인공지능|ai)\s*입문', question, re.I
    ) or re.match(
        r'^(?:그럼|그러면|근데)?\s*(인문사회계열|자연공학계열)\s*(?:꺼|거|것|건|껀|그거|그것)(?:은|는|도|요)*\s*(?:되|돼|(?:들어도|들으면)\s*\S*)?\s*[?？.]*$',
        question,
    )
    if not m or names[m[1]] in flat(question):
        return None
    about_ai = re.search(r'인공지능|ai', question, re.I) or (
        len(said) > 1 and re.search(r'인공지능|(?<![a-z])ai(?![a-z])', said[-2], re.I)
    )
    return names[m[1]] if about_ai else None


def ai_field(kg, user, sel, said, judged):
    """'ai융합기초는 된거지?', '인문사회계열 그거 들으면 안되나' — 소문자나 줄임말로 쓴 것을 온 이름으로 고쳐 marked에 넘긴다."""
    question = said[-1]
    name = ai_short(said)
    if name:
        return marked(kg, user, sel, [*said[:-1], name + ' 들으면 AI융합기초가 채워지나요'], judged)
    if not judged or 'AI융합기초' in flat(question) or 'AI융합기초' not in flat(question).upper():
        return user
    return marked(kg, user, sel, [*said[:-1], re.sub(r'ai', 'AI', question, flags=re.I)], judged)


# 학과별 수강제한


def _restricted_courses(user):
    """작성 입력의 계산 가운데 수강제한 표의 과목을 적은 줄."""
    return next(
        (r for r in user.get('계산') or [] if isinstance(r, dict) and str(r.get('답')).startswith('표에 있는 과목')),
        None,
    )


def not_ours(kg, note, sel):
    """'교양 중에 컴공은 수강 못 하는 과목 있어요?' — 학과별로 과목을 막는 규정이 이 학과에 걸리지 않으면 '없음'을 값으로 준다. 그런 질문이 아니면 None."""
    question = str(note.get('질문') or '')
    for course in kg.targets('RU.RESTRICTION', '대상 과목'):
        question = question.replace(
            kg.nodes[course]['name'], ' 그 과목 '
        )  # '행정학의이해'의 '행정'은 학과가 아니라 과목 이름
    rule = next(
        (
            n
            for n in sel.get('nodes') or []
            if (kg.nodes.get(n) or {}).get('kind') == '규정'
            and not kg.applies(n)
            and kg.targets(n, '대상 과목')
            and any(c.get('관계') == '컴공 해당' and c.get('값') is False for c in kg.claims.get(n) or [])
        ),
        None,
    )
    if not rule:
        return None
    departments = {
        str(v)
        for fact in kg.nodes[rule].get('facts') or []
        if fact.get('label') == '수강제한 대상 학과 원문'
        for v in (fact['value'] if isinstance(fact['value'], list) else [fact['value']])
    }
    if (
        not re.search(r'(?:못|안\s*(?:되|돼)|제한|금지|불가|막)', question)
        or not re.search(
            r'컴공|컴퓨터|(?<![가-힣])(?:우리|저희|(?:나|내|저|제|내가|제가|나는|저는|나도|저도|난|전)(?![가-힣]))',
            question,
        )
        or re.search(r'표|목록|행(?:에|의|은|이|을|만|\s)|칸|비고', question)
        or any(re.search(r'(?<![가-힣])%s(?:학|과|대|부|생|전공)' % re.escape(d), question) for d in departments)
    ):
        return None
    return {
        '계산': '%s 학생에게 수강이 막힌 교양 과목' % kg.curriculum['학과'],
        '답': '없음 — 학과별 수강제한 교양 표에 적힌 학과는 %s뿐이고 %s는 없음'
        % ('·'.join(sorted(departments)), kg.curriculum['학과']),
    }


def restricted(user, sel, q):
    """'학과마다 못듣게 해놓은 교양 뭐뭐에요?' — 다른 학과에 걸린 제한 과목을 물었으면 표의 과목을 모두 답하게 한다."""
    if (
        'RU.RESTRICTION' not in (sel.get('nodes') or [])
        or not re.search(r'(?:학과|과)\s*(?:마다|별)|(?:다른|타)\s*(?:학\s*)?과', q)
        or not re.search(r'뭐|무엇|무슨|어떤|목록|알려|있', q)
    ):
        return user
    row = _restricted_courses(user)
    if not row:
        return user
    return dict(
        user,
        **{
            '계산': [{'계산': '학과별 수강제한 교양 과목', '답': row['답']}],
            '질문 풀이': '%s — 학과마다 정해 둔 수강제한 교양 과목이 무엇인지 묻는다. "계산"의 과목을 어느 학과 학생에게 걸린 것인지와 함께 먼저 모두 적고, 컴퓨터공학과 학생에게 걸린 제한은 없다는 것은 맨 끝에 한 문장으로 덧붙인다'
            % q.strip(),
        },
    )


def limited(user, sel, said):
    """'제한 있는 교양이 또 뭐가 있어요?' — 컴공을 말하지 않고 제한 과목의 목록을 물었으면 표의 과목을 모두 답하게 한다."""
    question = str(said[-1])
    if (
        'RU.RESTRICTION' not in (sel.get('nodes') or [])
        or not re.search(r'제한\s*(?:이\s*)?(?:있는|걸린|된|되는|걸려\s*있는)\s*(?:교양|과목|거|것|게)', question)
        or not re.search(r'뭐|무엇|어떤|목록|알려|있', question)
        or re.search(r'컴공|컴퓨터|우리|저희|나|내가', question)
    ):
        return user
    row = _restricted_courses(user)
    if not row:
        return user
    return dict(
        {k: v for k, v in user.items() if k != '그래프 조회'},
        **{
            '계산': [{'계산': '학과별 수강제한 교양 과목', '답': row['답']}],
            '질문 풀이': '%s — 수강제한이 걸린 교양 과목이 무엇인지 묻는다. "계산"의 과목을 어느 학과 학생에게 걸린 것인지와 함께 모두 적고, 컴퓨터공학과 학생에게 걸린 제한은 없다는 것은 맨 끝에 한 문장으로 덧붙인다'
            % question.strip(),
        },
    )


def limited_more(kg, user, sel, said, judged):
    """'(경영학의이해 들어도 되나요? 못 듣는 과도 있다던데) 그렇게 막아둔 과목이 또 뭐가 있어요?' — 제한이 걸린 과목을 모두 답하게 한다."""
    question = said[-1]
    if (
        'RU.RESTRICTION' not in (sel.get('nodes') or [])
        or len(said) < 2
        or not re.search(r'또|다른|그런|그렇게|이렇게', question)
        or not re.search(r'뭐|무엇|어떤|있', question)
    ):
        return user
    row = _restricted_courses(user)
    if not row:
        return user
    return answer_with(
        user,
        '학과별 수강제한이 걸린 교양 과목',
        re.sub(r'\s*\(컴퓨터공학과 행은 없음\)', '', str(row['답'])),
        '학과별로 수강을 막아 둔 교양 과목이 또 무엇인지 묻는다. 어느 학과 학생에게 걸린 것인지와 함께 과목을 모두 적는다',
        덧붙일_말='컴퓨터공학과 학생에게 걸린 제한은 없음',
    )


# 개설학과와 관련학과

_OPENED_BY = re.compile(
    r'(?:어느|어떤|무슨|우리|저희|컴공|컴퓨터\s*공학|컴퓨터\s*공)\s*(?:학?과)?\s*(?:에서|가|서|꺼|거)\s*(?:여는|연|열|개설|하는|운영|주관)|(?:개설|주관)\s*학과|(?:우리|저희)\s*(?:학)?과\s*(?:과목|수업)\S{0,3}\s*(?:야|이야|이에요|예요|맞|인가|인지|아니)'
)


def opening(kg):
    """'개설학과' 칸이 있는 원문 표(학과 권장 교과목)의 행 — {과목 이름: 칸}. 교양 과목표의 '관련학과' 칸과 다른 표다. 한 번 만들어 kg에 붙여 둔다."""
    if not hasattr(kg, '_opening_dept'):
        out = {}
        for node in kg.nodes.values():
            if node['kind'] != '과목 묶음':
                continue
            rows = {}
            for fact in node.get('facts') or []:
                row = rows.setdefault((fact.get('source') or {}).get('subject_id'), {})
                row[fact.get('label')] = fact.get('value')
            for row in rows.values():
                if row.get('과목명') and row.get('표에 기재된 개설학과'):
                    out[row['과목명']] = row
        kg._opening_dept = out
    return kg._opening_dept


def opened_by(kg, note, sel):
    """'공업수학은 우리 과에서 여는 거예요?' — 학과 권장 교과목 표의 개설학과 칸과 교양 과목표의 관련학과 칸을 함께 적은 줄. 그런 질문이 아니면 None."""
    question, table = str(note.get('질문') or ''), opening(kg)
    if not table or not _OPENED_BY.search(question) and not sel.get('학과가 여는 교양'):
        return None
    picked = [kg.courses[c] for c in dict.fromkeys(sel.get('courses') or []) if c in kg.courses]
    in_table = [c for c in picked if c['name'] in table]
    if in_table:
        return {
            '계산': '개설학과(원문의 학과 권장 교과목 표에 있는 칸)',
            '답': {c['name']: '%s에서 개설' % table[c['name']]['표에 기재된 개설학과'] for c in in_table},
            '함께 알릴 것': '%s — 관련학과는 개설학과와 다른 칸이고, 원문은 두 칸의 차이를 설명하지 않음'
            % ', '.join(
                '교양 과목표의 관련학과 칸에는 %s이(가) %s(으)로 적혀 있음'
                % (c['name'], c['attrs'].get('related_department'))
                for c in in_table
            ),
        }
    if picked or not sel.get('학과가 여는 교양') and not _asks_our_general_courses(kg, question):
        return None
    # 과목을 말하지 않고 우리 과가 여는 교양을 물었으면 원문에 있는 두 칸을 모두
    department = kg.curriculum.get('학과')
    short = re.sub(r'학과$', '', str(department or ''))
    return {
        '계산': '%s와 이어진 교양 과목(원문의 두 칸)' % department,
        '답': {
            '학과 권장 교과목 표의 개설학과 칸이 %s'
            % department: [
                c['name']
                for c in kg.courses.values()
                if c['name'] in table and table[c['name']]['표에 기재된 개설학과'] == department
            ],
            "교양 과목표의 관련학과 칸이 '%s'"
            % short: [
                c['name']
                for c in kg.courses.values()
                if short and str(c['attrs'].get('related_department') or '') == short
            ],
        },
    }


def _asks_our_general_courses(kg, question):
    """우리 과가 여는 교양 과목 전체를 묻는가. 영역 하나 안에서 묻는 질문은 조회 결과로 답하므로 아니다."""
    if (
        not re.search(r'컴공|컴퓨터|우리|저희', question)
        or not re.search(r'교양|균교|확교', question)
        or re.search(r'전공|전필|전선|비교과|자유|자선|실습|졸업', question)
    ):
        return False
    words = re.sub(r'\W', '', question)
    areas = [re.sub(r'\W', '', n['name']) for n in kg.nodes.values() if n['kind'] == '영역']
    return not any(len(name) >= 4 and name[:5] in words for name in areas)


def related_area(kg, note, sel):
    """'체육 과목만 네 개 들으면 균형교양 끝나는 거예요?' — 교양 과목표의 관련학과 칸으로 모은 과목들의 영역을 적은 줄. 그런 질문이 아니면 None."""
    question = str(note.get('질문') or '')
    if (
        sel.get('cypher')
        or sel.get('courses')
        or not re.search(r'교양|영역|균형|균교|확대|확교', question)
        or re.search(r'전공|타\s*과|타\s*학과|다른\s*(?:학)?과', question)
    ):
        return None
    by_department = {}
    for course in kg.courses.values():
        department = str(course['attrs'].get('related_department') or '')
        if re.fullmatch(r'[가-힣]+', department):
            by_department.setdefault(department, []).append(course)
    for department, courses in sorted(by_department.items(), key=lambda x: -len(x[0])):
        if not re.search(
            r'(?<![가-힣])%s\s*(?:쪽\s*|관련\s*|계열\s*)?(?:과목|수업|교양|강의)'
            % (re.escape(department) if len(department) > 1 else re.escape(department) + '학'),
            question,
        ):
            continue
        by_area = {}
        for c in courses:
            area = ' '.join(str(v) for v in (c['attrs'].get('classification'), c['attrs'].get('area')) if v)
            by_area.setdefault(area, []).append(c['name'])
        all_here = '(전부)' if len(by_area) == 1 else ''
        return {
            '계산': "교양 과목표에서 관련학과 칸이 '%s'인 과목 %d개의 영역" % (department, len(courses)),
            '답': {
                area: '%d과목%s' % (len(names), all_here) + ': ' + ', '.join(sorted(names)[:25])
                for area, names in by_area.items()
            },
        }
    return None
