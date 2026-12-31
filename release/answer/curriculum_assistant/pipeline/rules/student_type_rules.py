"""학생 유형: 편입·전과, 다른 학과 학생, 부전공·복수전공, 다른 학과의 전공과목.

두 자리에서 쓴다. 고르기 뒤에는 고르기 결과(sel)를 제자리에서 고쳐 단일전공 학생의 질문과 범위 밖 질문을 가르고,
작성 입력(user)을 만든 뒤에는 맞는 질문이면 프로그램이 정한 답을 넣어 돌려준다(아니면 받은 그대로).
"""

import re

from . import requirement_rules
from .shared import AS_MAJOR, JOSA, PEOPLE, STATUS, answer_with, bare, flat


def widen_reading(kg, sel, utterance):
    """'학과별 수강제한 표 보여줘' — 이 학과에 해당하지 않는 규정을 골랐는데 풀이에 '우리 학과 학생에게 적용되는'이 덧붙었으면 그 말을 뺀다."""
    raw = str(sel.get('question_resolved') or '')
    if re.search(
        r'적용|해당|우리|저희|컴공|컴퓨터\s*공학|(?<![가-힣])(?:나|내|내가|나는|나도|저|저는|저도|제가)(?![가-힣])',
        str(utterance or ''),
    ):
        return
    if not any((kg.nodes.get(n) or {}).get('kind') == '규정' and not kg.applies(n) for n in sel.get('nodes') or []):
        return
    new = re.sub(
        re.escape(kg.curriculum['짧은 이름']) + r'\s*학생(?:들)?(?:에게|이|한테)?\s*(?:적용되는|해당하는|해당되는)\s*',
        '',
        raw,
    )
    if new != raw:
        sel['question_resolved'] = new
        sel['풀이에서 되돌린 이름'] = {'앞': raw, '뒤': new}


# 신분·전공유형 뒤에 붙어 '그것이 아니다·안 한다'가 되는 말
NOT_TYPE = r'(?:생|자|학생)?\s*(?:이|가|은|는|을|를|도)?\s*(?:(?:신청|이수|선택)(?:은|는|을|를|도)?\s*)?(?:(?:신청)?(?:하다가?|했다가?|하려다가?)\s*(?:중간에\s*)?)?(?:아니|아닌|말고|안\s*(?:하|할|해|한|했)|(?:하|할|한)지\s*(?:않|못)|못\s*(?:하|했|해)|포기|취소|없이|없으면|떨어지|떨어져|떨어졌|탈락|그만)'


def other_student(text):
    """다른 학과 학생이라고 말한 글인가 — '저 경영학과인데'·'전자공학과 학생'."""
    return any(
        not re.search(r'컴퓨터|컴공|(?:우리|저희|본|같은|이|그|무슨|어느|어떤|몇)$|^(?:결|효|성|교|공)$', m[1])
        for m in re.finditer(
            r'(?<![가-힣])([가-힣]{1,10}?)(?:학과|학부|과)\s*(?:인데|이고|이에요|예요|입니다|이라|라서|이야|야(?![가-힣])|(?:\S{1,4}\s*)?학생|생(?![가-힣])|다니|재학|소속)',
            re.sub(r'우리\s*학과|저희\s*학과|우리\s*과', ' ', str(text or '')),
        )
    )


def _foreign_types(kg):
    """이 교육과정에 적용되지 않는 전공유형 — [(항목 id, 이름)]. 항목 '다른 전공유형(부전공·복수·연계·융합)'에서 부전공·복수전공·연계전공·융합전공이 나온다."""
    out = []
    for i, n in kg.nodes.items():
        if n['kind'] != '전공유형' or kg.applies(i):
            continue
        listed = re.search(r'\(([^)]*·[^)]*)\)', n['name'])
        for word in re.findall(r'[가-힣]{2,3}', listed[1] if listed else re.sub(r'\s+', '', n['name'])):
            out.append((i, word if word.endswith('전공') else word + '전공'))
    return out


def _type_pattern(kg):
    """그 전공유형의 이름과 줄임말(복수전공·복전)을 찾는 정규식 — 긴 말부터."""
    words = {}
    for _i, name in _foreign_types(kg):
        words[name] = True
        if re.fullmatch(r'[가-힣]{1,2}전공', name):
            words[name[0] + '전'] = True
    return '|'.join(sorted(map(re.escape, words), key=len, reverse=True))


def type_words(kg):
    """이 교육과정에 적용되지 않는 전공유형을 이르는 말의 정규식 — 부전공·부전, 복수전공·복전, 연계·융합전공."""
    return r'(?<![가-힣])(?:%s)' % _type_pattern(kg)


# '…꼭 해야 돼?'
_ASKS_IF_REQUIRED = r'(?:이나|나|이랑|랑|하고|과|와|도|,|·|/|\s)*(?:은|는|을|를|이|가|도)?\s*(?:(?:꼭|반드시|무조건|굳이|의무로|필수로|필수적으로)\s*(?:\S+\s*)?(?:해야|하는|들어야|이수해야|신청해야|필요)|(?:필수|의무)\s*(?:야|이야|에요|예요|이에요|인가|인지|임|죠|지|냐|인\s*거|사항|$|[?])|(?:해야|이수해야|신청해야)\s*(?:만\s*)?(?:졸업|되|돼|하))'

# '…안 해도 졸업돼?'
_ASKS_IF_SKIPPABLE = r'(?:이나|나|이랑|랑|하고|과|와|도|,|·|/|\s)*(?:은|는|을|를|이|가|도)?\s*(?:안\s*(?:해도|하면|하고|듣고도|들어도)|하지\s*않(?:아도|으면|고)|없이도?)\s*(?:\S+\s*){0,2}?(?:졸업|되|돼|괜찮|상관|문제)'


def need_no_type(kg, sel, utterance):
    """'부전공 꼭 해야 돼?'·'복수전공 안 해도 졸업돼?' — 단일전공 학생이 그것 없이 졸업할 수 있는지 물은 말이면, 단일전공 요건으로 정한 답을 sel에 적고 True."""
    q = str(utterance or '')
    ends = [m.end() for m in re.finditer(type_words(kg), q)]
    if (
        not ends
        or sel.get('질문 대상') in ('본인 기록', '둘 다', '다른 사람')
        or re.search(r'몇|얼마|최소|중인데|하고\s*있|하는\s*중|원\s*전공|주\s*전공|제\s*1\s*전공|부전공생|전공자|※', q)
        or other_student(q)
    ):
        return False
    after = q[ends[-1] :]
    if not re.match(_ASKS_IF_REQUIRED, after) and not re.match(_ASKS_IF_SKIPPABLE, after):
        return False
    if re.search(
        r'(?:하는|되는|할|될|한|필수|의무|필요한)\s*(?:과목|학점|수업|강의|요건|조건|기준)|(?:하는|되는|할|될)\s*(?:거|것|게|건)\S{0,1}\s*(?:뭐|뭔|무엇|알려|있)|(?:뭐|뭘|무엇|무슨|어떤)\S{0,2}\s*(?:과목|수업|강의|거|걸|들어|들을|이수|필요|해야)|목록|리스트',
        re.split(r'(?<=[?!.])', after)[0],
    ):
        return False  # '부전공 꼭 해야 하는 과목은?'은 부전공 학생의 요건을 물은 말
    overview = kg.by_role('grad_overview')
    general, major, rest = (
        kg.nodes[i]['attrs'].get('value') if i in kg.nodes else None
        for i in ('R.GE.MIN', 'R.MAJOR.TOTAL', 'R.GRAD.REMAIN')
    )
    if not overview or None in (general, major, rest):
        return False
    sel['다른 전공유형 없이'] = {
        '원래 처리': sel.get('route'),
        '원래 풀이': sel.get('question_resolved'),
        '답': '예 — 원문의 기본이수 학점구조표에 단일전공의 요건(교양 %s, 전공 %s, 졸업 잔여학점 %s = %s학점)이 따로 정해져 있고, 그 안에 부전공·복수전공·연계전공·융합전공은 없음(하지 않아도 됨)'
        % (general, major, rest, general + major + rest),
    }
    sel['route'], sel['nodes'], sel['courses'] = 'LOOKUP', [overview], []
    sel['cypher'], sel['list_courses'] = None, False
    sel['question_resolved'] = (
        '%s — 컴퓨터공학과 단일전공 학생이 다른 전공유형을 하지 않아도 졸업할 수 있는지 묻는다' % q.strip()
    )
    return True


def not_that_type(kg, sel, utterance):
    """'복수전공 아니면 전공 몇 학점 들어야 돼?' — 전공유형을 '아니면·말고·안 하면'으로만 말했으면 단일전공 학생의 질문이므로, 범위 밖 안내 대신 질문이 이름을 말한 요건을 고른다."""
    q, reading = str(utterance or ''), str(sel.get('question_resolved') or '')
    if (
        sel.get('route') != 'OUT_OF_SCOPE'
        or sel.get('질문 대상') in ('본인 기록', '둘 다')
        or sel.get('질문 대상') == '다른 사람'
        and not re.search(r'단일\s*전공', str(sel.get('question_resolved') or ''))
        or not re.search(r'몇|얼마|최소', q + reading)
        or re.search(
            r'원\s*전공|주\s*전공|본\s*전공|제\s*1\s*전공|다른\s*(?:학)?과|타\s*과|타\s*학과|(?:컴공|컴퓨터공학과?)(?:을|를|으로)?\s*(?:복수|복전|부전|연계|융합)|인정|옮겨|넘어가|바뀌|전환|※',
            q,
        )
    ):
        return  # '컴공 부전공 포기할 건데 … 내 원전공'은 다른 학과 학생
    if other_student('%s %s' % (q, sel.get('question_resolved') or '')):
        return  # '저 경영학과인데 복수전공 안 하면 전공 몇 학점 들어야 해요?'
    pattern = _type_pattern(kg)
    ends = [m.end() for m in re.finditer(type_words(kg), q)]
    if not ends or not all(
        re.match(NOT_TYPE, q[end:]) or re.match(r'(?:이나|나|이랑|랑|하고|과|와|도|,|·|/)\s*(?:%s)' % pattern, q[end:])
        for end in ends
    ):
        return
    requirements = requirement_rules.said_requirements(kg, re.sub(type_words(kg), ' ', q))
    if not requirements and not re.search(
        r'몇|얼마|최소', q
    ):  # '그럼 부전공 안 하는 후배면요?' — 무엇을 묻는지는 풀이에 있다
        requirements = requirement_rules.said_requirements(kg, re.sub(r'단일\s*전공|' + type_words(kg), ' ', reading))
        q = reading
    if not requirements:
        return
    sel['다른 전공유형이 아니라고 말함'] = {'원래 처리': sel['route'], '원래 풀이': sel.get('question_resolved')}
    sel['route'], sel['nodes'], sel['courses'] = 'LOOKUP', list(dict.fromkeys(i for _n, i in requirements)), []
    sel['question_resolved'] = '컴퓨터공학과 단일전공 학생이 묻는다(다른 전공유형을 하지 않는 경우): %s' % q.strip()


def short_type(kg, sel, utterance):
    """'나 복전할건데 …' — 풀이가 전공유형의 줄임말(복전 = 복수전공)을 복학처럼 다르게 읽었으면, 그 유형을 물은 것으로 보고 범위 밖 안내로 보낸다."""
    q, read = str(utterance or ''), re.sub(r'\s+', '', str(sel.get('question_resolved') or ''))
    for i, name in _foreign_types(kg):
        if not re.fullmatch(r'[가-힣]{1,2}전공', name):
            continue
        short = name[0] + '전'
        m = re.search(
            r'(?<![가-힣])%s(?:(?:생|러|자)?(?:은|는|이|가|을|를|도|만|의|으로|로|인데|이면|이라|이고)?(?=$|[^가-힣])|(?=하|할|한|해|했))'
            % short,
            q,
        )
        if not m or _gives_up(q[m.end() : m.end() + 14]) or re.search(r'단일\s*전공|※', q):
            continue  # '복전 안할거야 전공 몇학점?'은 단일전공 학생의 질문
        if name in read or name in re.sub(r'\s+', '', q):
            continue
        sel['other_type'] = {'원래 처리': sel.get('route'), '전공유형': [name], '줄임말': short}
        sel['route'], sel['nodes'], sel['courses'] = 'OUT_OF_SCOPE', [i], []
        sel['question_resolved'] = '%s — "%s"은 %s을 줄인 말' % (q.strip(), short, name)
        if sel.get('질문 대상') in ('본인 기록', '둘 다'):
            sel['질문 대상'] = '규정'
        return


def _gives_up(after):
    """전공유형 바로 뒤의 말이 그것을 하지 않거나 정하지 않았다는 말인가."""
    clause = re.split(r'건데|는데|인데|(?<!안)(?<!안\s)(?<!못)(?<!못\s)하면|거든|[,.?!]', after)[0]
    return re.search(
        r'안\s*(?:하|할|해|한)|(?:하|할|한)지\s*(?:않|못)|않|아니|아닌|(?:생각|관심|계획)\S{0,2}\s*없|못\s*(?:하|했|해)|포기|취소|그만|말고|고민|말까|없이|없으면|떨어지|떨어져|떨어졌|탈락|안\s*되|못\s*되|할지\s*말지|할까\s*말까',
        clause,
    )


def own_limit(kg, sel, q):
    """'예대는 50까지 된다던데 우리도?' — 이 교육과정에 적용되지 않는 기준값(예술대학 상한)을 골랐으면, 같은 영역의 우리 기준값도 함께 고른다."""
    nodes = list(sel.get('nodes') or [])
    for n in nodes:
        node = kg.nodes.get(n) or {}
        if node.get('kind') != '요건' or kg.applies(n):
            continue
        ours = [
            r
            for area in kg.sources(n, '요건')
            for r in kg.targets(area, '요건')
            if kg.applies(r) and all(kg.nodes[r]['attrs'].get(k) == node['attrs'].get(k) for k in ('op', 'unit'))
        ]
        if len(ours) == 1 and ours[0] not in nodes:
            sel['nodes'] = [ours[0]] + nodes
            sel['함께 넣은 요건'] = list(sel.get('함께 넣은 요건') or []) + ours
            return


def _stance(after):
    """신분·전공유형 뒤의 말이 안 한다는 뜻이면 '-', 정하지 않았다는 뜻이면 '?', 한다는 뜻이면 '+'."""
    if re.search(
        r'않|안\s*(?:하|할|함|해|한)|못\s*(?:하|했|한|함)|없|말고|아닌|아니|제외|포기|취소|떨어|탈락|실패|관심|그만|중도|접',
        after,
    ):
        return '-'
    return '?' if re.search(r'고민|할지|여부|미정|예정|나중|다음', after) else '+'


def type_back(kg, sel, q, said, answers):
    """'복전은 안할건데 …'의 풀이가 '복학하지 않고 …'이면 '복수전공하지 않고 …'로 되돌린다 — 전공유형의 줄임말을 학생이 말하지 않은 신분으로 읽은 풀이다.

    그 전공유형을 하겠다는 말은 short_type이 먼저 범위 밖으로 안내하므로, 여기 남는 것은 안 한다고 말한 글이다.
    '1년 쉬고 가면'을 '복학하면'으로 읽은 것처럼 실제 신분을 말한 풀이는 그대로 둔다: 풀이의 신분이 하나이고, 줄임말과 그 신분을 한다·안 한다가 같을 때만 바꾼다.
    """
    read, told = str(sel.get('question_resolved') or ''), ' '.join(map(str, [*(said or []), *(answers or [])]))
    statuses = {
        n['name'][:-1]: i
        for i, n in kg.nodes.items()
        if n['kind'] == '학생 유형' and re.fullmatch(r'[가-힣]{2,3}생', n['name']) and n['name'][:-1] in read
    }
    if len(statuses) != 1 or re.search(
        r'쉬|상근|공익|복무|소집|다시|일본|중국|베트남|몽골|외국|나라|한국어|[가-힣]인(?:인데|이고|이에요|이야)', told
    ):
        return
    ((status, status_node),) = statuses.items()
    if status in told or re.search(STATUS.get(status, r'휴학|군대|입대|제대|전역|돌아'), told):
        return
    for _i, name in _foreign_types(kg):
        short = name[0] + '전'
        m = re.search(r'(?<![가-힣])%s(?!공)(.{0,14})' % short, q)
        if (
            not re.fullmatch(r'[가-힣]{1,2}전공', name)
            or sel.get('route') == 'OUT_OF_SCOPE'
            or not m
            or short in read
            or name in re.sub(r'\s+', '', read)
            or _stance(m[1]) != _stance(re.search(status + r'(.{0,14})', read)[1])
        ):
            continue
        sel['풀이에서 되돌린 이름'] = {'앞': read, '뒤': None}
        sel['question_resolved'] = _status_to_type(read, status, name)
        sel['nodes'] = [n for n in sel.get('nodes') or [] if n != status_node]
        if status in str(sel.get('cypher_meaning') or ''):
            sel['cypher_meaning'] = _status_to_type(str(sel['cypher_meaning']), status, name)
        return


def _status_to_type(text, status, name):
    """글의 신분(복학·복학생)을 전공유형의 이름으로 바꾸고 조사를 맞춘다."""
    return re.sub(
        status + r'(?:(를|는|가|와|로)(?![가-힣]))?',
        lambda m: name + JOSA.get(m[1], ''),
        re.sub(status + '생', name + ' 학생', text),
    )


# 다른 학과가 여는 전공과목을 말한 자리 — '경영학과 전공수업'·'다른 과 전공'·'타과 수업'. '다른 전공 과목'은 우리 학과의 다른 전공과목일 수 있어 뺀다
_OUTSIDE = re.compile(
    r'(?<![가-힣])(?:(?:다른|딴|타)\s*(?:학과|과(?!목|정|제))|타\s*전공|(?P<dept>[가-힣]{2,9}?)(?:학과|공과|과(?=\s*(?:전공|전필|전선))|학(?=\s*전공\s*(?:과목|수업|강의))))(?:\s*에서\s*(?:여는|열리는|하는|듣는|개설(?:하는|한|된))|의)?\s*(?P<what>(?:전공|전필|전선)(?:\s*(?:필수|선택))?\s*(?:과목|수업|강의|거|꺼|것)?|과목|수업|강의|거(?=\s*(?:들|수강|신청))|꺼|것(?=\s*(?:들|수강|신청)))'
)

# '…학과' 앞에 있어도 다른 학과 이름이 아닌 말
_NOT_OUTSIDE = re.compile(
    r'컴퓨터|컴공|(?:우리|저희|본|같은|이|그|무슨|어느|어떤|몇|해당|각|여러|모든|관련|개설|주관|전|현|문|비교|야간|계약|소속|본인|자기|자신|원래|주전공|학부제|대학|대|입)$|^(?:결|효|성|교|공)$'
)

# 들어도 되는지, 인정되는지 묻는 말
_MAY_HAVE = re.compile(
    r'들을\s*수|들어도|들으면|들어\s*(?:보|볼)|듣고\s*싶|들으려|듣는\s*(?:거|것|게|건)|수강|신청|막[혀혔힌아]|못\s*(?:듣|들)|안\s*(?:되|돼|된)|가능|인정|쳐\s*(?:줘|주|줌)|들어가|학점으로|이수|잡[혀히]|제한|허용|금지'
)

# 단일전공 학생이 정규 학기에 듣는 타 학과 전공의 인정 규정으로 답할 수 없는 질문
_OTHER_RULES = re.compile(
    r'전과(?!목|정)|편입|재입학|전적대|(?:이전|전|예전|다른|타)\s*(?:학교|대학)(?!\s*교육)|교환\s*학생|사이버|학점\s*은행|청강|시간\S{0,4}\s*겹|출석|(?:상대|절대)\s*평가|장학|등록금|학사\s*경고|계절|원격|온라인'
)


def outside_major(kg, sel, q):
    """'경영학과 전공수업은 들을수있음?'·'다른 과 전공 들어도 돼?' — 다른 학과의 전공과목을 자유선택으로 이수할 수 있다는 규정을 고른 항목에 더한다.

    그 규정은 '선택 대상' 값에 다른 학과의 전공과목이 든 것으로 찾는다. 남의 학과 이름에서 나온 학생 조건(계열)과 이 학과에 해당하지 않는 규정은 뺀다.
    다른 학과 학생이 묻는 글과 교양·부전공을 묻는 글은 그대로 둔다.
    """
    if _about_foreign_type(kg, sel, q):
        return
    m = next((x for x in _OUTSIDE.finditer(q) if not (x['dept'] and _NOT_OUTSIDE.search(x['dept']))), None)
    if not m or _is_course_name(kg, m) or not _asks_to_take(sel, q):
        return
    rules = [
        n
        for n, claims in kg.claims.items()
        if kg.applies(n) and (kg.nodes.get(n) or {}).get('kind') == '규정' and any(map(_lets_other_dept, claims))
    ]
    nodes = list(sel.get('nodes') or [])
    if not rules or set(rules) & {*nodes, *(t for n in nodes for t in kg.targets(n, '세부 규정'))}:
        return
    here = flat(m[0])
    drop = {n for n in nodes if not kg.applies(n)} | _drop_dept_conditions(sel, here)
    sel['nodes'] = rules + [n for n in nodes if n not in drop]
    sel['다른 학과 전공과목의 규정'] = rules
    for key in (
        'mentions',
        'unresolved_mentions',
        'linked_names',
    ):  # 과목 이름이 아니라 '남의 학과의 전공과목'을 이른 말
        if sel.get(key):
            sel[key] = [x for x in sel[key] if not _names_outside(x, here)]
    if not sel.get('unresolved_mentions'):
        sel.pop('unresolved_mentions', None)
    if sel['route'] != 'LOOKUP':
        sel['route_from'] = sel['route']
        sel['route'] = 'LOOKUP'


def _about_foreign_type(kg, sel, q):
    """부전공·복수전공처럼 다른 규정이 걸린 질문인가. 그 전공유형을 안 한다고 말한 것은 아니다."""
    named_type = re.search(type_words(kg) + r'(.{0,14})', q)
    return (
        _OTHER_RULES.search(q)
        or named_type
        and _stance(named_type[1]) != '-'
        or any((kg.nodes.get(n) or {}).get('kind') == '전공유형' and not kg.applies(n) for n in sel.get('nodes') or [])
    )


def _is_course_name(kg, m):
    """'…학 전공수업'으로 찾은 말이 학과가 아니라 과목 이름인가."""
    return (
        m['dept']
        and re.match(m['dept'] + r'학(?!과)', m[0])
        and any(re.sub(r'\s', '', c['name']) == m['dept'] + '학' for c in kg.courses.values())
    )


def _asks_to_take(sel, q):
    """우리 학과 학생이 다른 학과의 전공과목을 들어도 되는지 묻는 말인가. 신청 방법과 남의 학과 과목 목록은 자료에 없어 아니다."""
    return not (
        sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE', 'CLARIFY')
        or sel.get('courses')
        or sel.get('질문 대상') in ('본인 기록', '다른 사람')
        or not _MAY_HAVE.search(q)
        or other_student(q)
        or re.search(
            r'교양|균교|기교|확교|대체|재수강|동일\s*과목|요건|졸업\s*학점|(?:언제|방법|절차|기간)\S{0,3}\s*(?:신청|등록)|(?:신청|등록)\S{0,3}\s*(?:언제|어떻게|방법|절차|기간)|(?:뭐|뭘|무슨|어떤|어느)\S{0,2}\s*(?:들|있|과목|수업|강의|게|거)|추천|목록',
            q,
        )
        or PEOPLE.search(q)
    )


def _lets_other_dept(claim):
    """이 주장이 '다른 학과의 전공과목을 고를 수 있다'는 것인가."""
    value = claim['값'] if isinstance(claim.get('값'), list) else [claim.get('값')]
    return claim.get('관계') == '선택 대상' and any('다른 학과' in str(v) for v in value)


def _drop_dept_conditions(sel, here):
    """학생 조건 가운데 남의 학과 이름(here)에서만 나온 것을 지우고, 지운 값들을 돌려준다."""
    dropped = set()
    for key, quotes in list((sel.get('slot_quotes') or {}).items()):
        if quotes and all(flat(x.get('quote')) and flat(x['quote']) in here for x in quotes if isinstance(x, dict)):
            dropped.add((sel.get('slots') or {}).pop(key, None))
            sel['slot_quotes'].pop(key)
            sel['남의 학과 이름에서 나온 조건'] = key
    return dropped


def _names_outside(mention, here):
    """고르기가 적은 언급이 남의 학과의 전공과목을 이른 말(here)인가."""
    word = flat(mention.get('언급') or mention.get('원문 이름')) if isinstance(mention, dict) else flat(mention)
    return word and (word in here or here in word)


def transfer_exemption(kg, note, said):
    """편입생이 교양을 물었으면, 학생이 말하지 않은 조건(영어 시험 면제 등)의 줄을 근거에서 뺀다 — 교양 이수가 면제인데 '34학점을 채워야 한다'는 말이 붙지 않게."""
    told = ' '.join(map(str, said))
    if '편입' not in told or re.search(r'영어|토익|토플|텝스|면제', told):
        return note
    out, found = [], False
    for item in note.get('근거') or []:
        rules = item.get('원문이 정한 것') if isinstance(item, dict) else None
        if isinstance(rules, list) and any(map(_exempts_student, rules)):
            found = True
            kept = [x for x in rules if not (isinstance(x, dict) and '밝히지 않음' in str(x.get('이 학생의 조건')))]
            item = dict(item, **{'원문이 정한 것': kept})
        out.append(item)
    if not found:
        return note
    return dict(
        note, **{'근거': [x for x in out if not (isinstance(x, dict) and '영어 이수면제' in str(x.get('항목')))]}
    )


def _exempts_student(rule):
    """이 학생의 조건에 해당하는 면제 줄인가."""
    return (
        isinstance(rule, dict)
        and str(rule.get('이 학생의 조건')).startswith('해당')
        and '면제' in str(rule.get('이 조건의 내용'))
    )


def transfer_ge(kg, user, sel, said, judged):
    """'(편입하면 어떤 교육과정?) 교양은 처음부터 다 들어야 하나요?' — 앞에서 말한 편입을 이어, 편입생은 교양 이수 의무가 없다는 답을 넣는다."""
    q = str(said[-1])
    before = [str(x) for x in said[:-1]][-2:]
    if (
        judged
        or not re.search(r'교양', q)
        or not re.search(r'들어야|이수해야|채워야|해야|필요|몇|얼마|의무|안\s*들어도', q)
        or not ('편입' in q or before and '편입' in before[-1])
        or re.search(
            r'신입|편입\S{0,3}\s*(?:말고|아니|안\s|않|한\s*적)|구별|문구|차이|전적|인정|단일전공\s*학생|일반', q
        )
    ):
        return user
    if 'RU.TRANSFER_GE' not in kg.nodes:
        return user
    return answer_with(
        user,
        '편입생이 교양을 이수해야 하는지',
        '아니요 — 편입생은 교양 이수 의무가 없음(1쪽)',
        '편입한 학생이 교양을 들어야 하는지 묻는다',
    )


def transfer_later(kg, user, sel, said, judged):
    """'(편입생인데 전공은 몇 학점?) 27년에 3학년으로 들어왔어요' — 2025학년도 교육과정을 따르는 편입·전과생에게, 2026 교육과정이 적용되지 않는다는 답을 넣는다.

    전과생·편입생은 들어온 해의 그 학년 학생이 따르는 교육과정을 적용받는다(학사담당자 확인).
    """
    q = said[-1]
    kind = re.search(r'편입|전과', ' '.join(said[-3:]))
    y = re.search(r'(?<!\d)(?:20)?(2\d)\s*(?:년도?|학년도)', q)
    grade = re.search(r'([234])\s*학년', q)
    if (
        judged
        or not kind
        or not y
        or not grade
        or not re.search(r'(?:들어|편입|전과|입학|왔|갔|했|가려|하려|예정|할)', q)
    ):
        return user
    if not any(str(n.get('id')) == 'RU.APPLY_YEAR' for n in kg.nodes.values()):
        return user
    now = kg.curriculum['연도']
    year = 2000 + int(y[1])
    base = year - int(grade[1]) + 1
    if base != 2025:
        return user  # 2028년도 3학년(2026 교육과정)은 근거만으로 답할 수 있다
    who = kind[0] + '생'
    more = {'편입생의 교양': '교양 이수 의무 없음'} if who == '편입생' else {}
    text = '%d 교육과정이 아님 — %s은 들어온 해의 그 학년 학생이 따르는 교육과정을 적용받고, %d년도의 %s학년은 %d학년도 교육과정을 따르는 학년임(학사담당자 확인). %s' % (
        now,
        who,
        year,
        grade[1],
        base,
        '그 교육과정의 전공·졸업 학점은 자료에 없어 확인되지 않으며, 앞에서 말한 %d 교육과정의 학점은 이 학생에게 적용되는 값이 아님'
        % now,
    )
    return answer_with(
        user,
        '%d년도에 %s학년으로 %s한 학생에게 적용되는 교육과정' % (year, grade[1], kind[0]),
        text,
        '%d년도에 %s학년으로 %s한 학생에게 어느 기준이 적용되는지 앞 질문에 이어 말한다' % (year, grade[1], kind[0]),
        **more
    )


# '나는 전자과꺼 들어도 돼?' — 컴퓨터공학과 학생이 다른 학과의 과목을 듣는 말
_TAKES_OTHER_DEPT = re.compile(
    r'^(?:그럼|그러면|근데|반대로)?(?:나는|난|저는|전|내가|제가|저|나)?([가-힣]{2,8}?(?:학과|학부|과))(?:에서여는|에서하는|의)?(?:꺼|거|것|껀|건|전공과목|전공수업|전공|과목|수업)(?:을|를|도)?(?:들어도|듣는건|듣는거|들을수|수강해도|수강)\S{0,8}$'
)


def other(said):
    """컴퓨터공학과 학생인 자기가 다른 학과의 전공을 들어도 되는지 물은 말이면 (그 학과, 앞 질문에서 물었는지), 아니면 (None, False)."""
    for back, text in enumerate(reversed(said[-2:])):
        found = _TAKES_OTHER_DEPT.match(bare(text))
        if found and not re.search(r'컴공|컴퓨터|친구|선배|후배|부전공|복수|우리|다른|타과|타학', bare(text)):
            return found[1], bool(back)
    return None, False


def other_dept(kg, user, sel, said, judged):
    """'나는 전자과꺼 들어도 되고?'·'저 경영학과 전공 들어도 돼요?' — 다른 학과의 전공과목은 자유선택으로 인정된다는 답을 넣는다. 이어서 '전선으로 들어가?'라고 물으면 그 구분으로 답한다."""
    dept, asked_before = other(said)
    if not dept:
        return user
    fact = '단일전공 학생이 다른 학과 전공과목을 이수하면 자유선택 과목으로 인정되고, 그 학점은 졸업 잔여학점(18학점)에 들어감'
    if asked_before:
        as_kind = AS_MAJOR.match(bare(said[-1]))
        if not as_kind:
            return user
        return answer_with(
            user,
            '%s 전공과목이 %s으로 인정되는지' % (dept, as_kind[1]),
            ('인정됨 — ' if as_kind[1] == '자유선택' else '%s으로는 인정되지 않음 — ' % as_kind[1]) + fact,
            '앞에서 말한 %s 전공과목을 컴퓨터공학과 학생이 들었을 때를 묻는다' % dept,
        )
    return answer_with(
        user,
        '컴퓨터공학과 학생이 %s 전공과목을 들었을 때' % dept,
        '들으면 자유선택 과목으로 인정됨 — %s. 전공 학점으로는 들어가지 않음' % fact,
        '컴퓨터공학과 학생인 내가 %s 과목을 들어도 되는지 묻는다' % dept,
        참고='%s에서 수강 인원·자격을 제한하는지는 자료에 없음' % dept,
    )


def transfer_major(kg, user, sel, said, judged):
    """'(편입생인데) 전선은?'·'그러면 뭐를 필수로 하면 되는데?' — 면제되는 것은 교양뿐이고 전공 요건은 그대로라는 답을 넣는다."""
    asked = bare(said[-1])
    recent = ' '.join(said[-5:])
    if (
        judged
        or '편입' not in recent
        or re.search(r'전과생|신입생|재학생|26학번|2026학번', asked)
        or len(asked) > 30
        or re.search(r'(?:20)?2[5-9]\s*년', recent)
    ):
        return user
    if not (
        re.match(
            r'^(?:그럼|그러면|근데)?(?:편입생(?:은|도|이)?)?(?:전선|전공선택|전필|전공필수|전공)(?:은|는|도)?(?:요|들어야\S{0,6}|다들어야\S{0,8}|몇학점\S{0,8}|그대로\S{0,6})?$',
            asked,
        )
        or re.match(
            r'^(?:그럼|그러면|근데)?(?:전선|전공선택|전필|전공필수|전공)(?:은|는|도)?(?:요)?[?]?(?:편입생\S{0,2})?(?:좀|조금)?(?:빼주|면제|줄여주|덜들|안들어도)',
            asked,
        )
        or re.search(r'(?:뭐|무엇)\S{0,2}(?:필수|꼭|해야|들어야)|필수로\S{0,6}(?:뭐|하면|들)', asked)
        and not re.search(r'교양|영어|과목이름|언제|몇학기', asked)
    ):
        return user
    return answer_with(
        user,
        '편입생이 이수해야 하는 것',
        '전공 요건은 그대로 이수해야 함 — 편입생에게 없는 것은 교양 이수 의무이고 전공을 줄여 주는 규정은 자료에 없음. 2028년도에 3학년으로 편입해 2026 교육과정을 적용받으면 전공 78학점(전공필수 9과목 21학점, 전공선택 57학점)과 졸업학점 130학점',
        '편입생이 전공을 포함해 무엇을 이수해야 하는지 묻는다',
        다른_해에_편입하면='들어온 해의 그 학년 교육과정을 적용받는데, 그 학점은 자료에서 확인되지 않을 수 있음',
        자료에_없는_것='이전 학교에서 들은 학점을 얼마나 인정받는지',
    )


def restricted_i_took(kg, user, sel, said, judged):
    """'학과별로 수강 제한 걸린 교양 목록에 있는 거 나 들은 적 있어?' — 2쪽 수강제한 표의 과목 가운데 이수한 것."""
    q = str(said[-1])
    if (
        not judged
        or not re.search(r'(?:수강\s*)?제한', q)
        or not re.search(r'들은|들었|이수한|수강한', q)
        or 'RU.RESTRICTION' not in kg.nodes
    ):
        return user
    listed = {kg.name(c) for c in kg.targets('RU.RESTRICTION', '대상 과목')}
    mine = [n for n in dict.fromkeys(str(c.get('과목명')) for c in judged[1]) if n in listed]
    return answer_with(
        user,
        '학과별 수강제한 표(2쪽)에 있는 교양 가운데 성적표에 있는 과목',
        '%s — %s' % ('있음' if mine else '없음', ', '.join(mine) or '표의 과목을 들은 기록이 없음'),
        '수강제한이 걸린 교양 가운데 본인이 들은 것이 있는지 묻는다',
        덧붙일_말='이 제한은 표에 적힌 학과 학생에게만 해당하고 컴퓨터공학과는 표에 없음',
    )


def restrict_own(kg, user, sel, said, judged):
    """'(경영학과 성적표) 확대교양의 경영학의이해 저도 들을 수 있어요?' — 성적표에 적힌 학과가 2쪽 수강제한 표에 있는지로 답한다."""
    dept = str(sel.get('학생 학과') or '')
    q = said[-1]
    if (
        not dept
        or '컴퓨터공학' in dept
        or not re.search(r'들을\s*수|들어도|수강|신청|되|돼', q)
        or 'RU.RESTRICTION' not in kg.nodes
    ):
        return user
    limited_depts = None
    for fact in kg.nodes['RU.RESTRICTION'].get('facts') or []:
        if fact['label'] == '수강제한 대상 학과 원문':
            limited_depts = fact['value']
        elif fact['label'] == '수강제한 표의 과목명 목록' and limited_depts:
            named = [n for n in fact['value'] if flat(n) in flat(q)]
            if not named:
                continue
            is_limited = any(x and x in dept for w in limited_depts for x in re.split(r'[/·,]', str(w)))
            return answer_with(
                user,
                '%s 학생이 %s을 들을 수 있는지' % (dept, ', '.join(named)),
                (
                    '들을 수 없음 — 2쪽 수강제한 표에서 %s은 %s 학과 학생의 수강을 제한한 교양 과목임'
                    % (', '.join(named), '·'.join(map(str, limited_depts)))
                    if is_limited
                    else '이 과목의 수강제한은 %s 학과 학생에게만 적힌 것이고 %s는 표에 없음'
                    % ('·'.join(map(str, limited_depts)), dept)
                ),
                '%s 학생이 그 과목을 들을 수 있는지 묻는다' % dept,
            )
    return user


def transfer_now(kg, user, sel, said, judged):
    """'올해 3학년으로 편입했는데 전 어느 교육과정 따라가요' — 들어온 해와 학년으로 어느 해 입학생의 교육과정인지 셈해 답한다."""
    q = said[-1]
    kind = re.search(r'편입|전과', q)
    grade = re.search(r'([234])\s*학년', q)
    now = int(kg.curriculum['연도'])
    said_year = re.search(r'(?<!\d)(?:20)?(2\d)\s*(?:년도?|학년도)', q)
    relative = re.search(r'올해|작년|내년|이번', q)
    year = (
        2000 + int(said_year[1])
        if said_year
        else now + {'올해': 0, '이번': 0, '작년': -1, '내년': 1}[relative[0]] if relative else None
    )
    if (
        judged
        or not kind
        or not grade
        or not year
        or not re.search(r'교육과정|기준|적용|요건|따라', q)
        or 'RU.APPLY_YEAR' not in kg.nodes
        or re.search(r'친구|선배', q)
    ):
        return user
    base = year - int(grade[1]) + 1
    who = kind[0] + '생'
    if base == now:
        return answer_with(
            user,
            '%d년에 %s학년으로 %s한 학생에게 적용되는 교육과정' % (year, grade[1], kind[0]),
            '%d학년도 교육과정 — %d년의 %s학년은 %d학번이고, %s은 들어온 해의 그 학년 학생이 따르는 교육과정을 적용받음(학사담당자 확인)'
            % (now, year, grade[1], now, who),
            '%d년에 %s학년으로 %s하는 학생이 어느 교육과정을 따르는지 묻는다' % (year, grade[1], kind[0]),
        )
    if base > now:
        return user
    return answer_with(
        user,
        '%d년에 %s학년으로 %s한 학생에게 적용되는 교육과정' % (year, grade[1], kind[0]),
        '%d학년도 입학생이 따르는 교육과정 — %s은 들어온 해의 그 학년 학생이 따르는 교육과정을 적용받음(학사담당자 확인). %d 교육과정은 적용되지 않음'
        % (base, who, now),
        '%d년에 %s학년으로 %s한 학생이 어느 교육과정을 따르는지 묻는다' % (year, grade[1], kind[0]),
        참고='%d 교육과정은 %d년도에 3학년으로 들어오는 학생부터' % (now, now + 2),
        자료에_없는_것='%d학년도 교육과정의 자세한 내용' % base if base == 2025 else None,
    )
