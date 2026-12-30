"""학생이 '이것만 남았다'고 말한 영역이나 과목('균교는 디지털커뮤니케이션만 아직 안 들었어', '운영체제랑 졸논 빼고는 다 들었거든').

이런 말은 거꾸로(그것만 들었다) 읽히기 쉬워, 남은 것이 무엇인지 프로그램이 정해 준다.
영역은 areas_to_go, 과목은 only_left가 맡고, 문장을 거르는 일(_left_said)은 함께 쓴다. 다른 파일은 area_rules를 거쳐 부른다."""

import json
import re
from dataclasses import dataclass

from ..understanding import credit_observations
from . import course_rules
from .shared import ASPECT, KIND_ABBREVIATIONS, PEOPLE, courses_in_order, ordinary, put_row

# 두 규칙이 함께 쓰는 것

_DID = r'(?:들었|들은|했|한\s*(?:상태|거|게|것)|채웠|채운|이수했|이수한|수강했|수강한|끝냈|끝낸)'

_AREA_JOIN = re.compile(r'(?:이랑|랑|하고|와|과|및|그리고|[,·/+&])\s*$')


def _left_said(question, pattern):
    """이것만 남았다고 학생이 제 일을 말한 문장과 그 자리. 다른 사람 이야기, 가정, 확인을 구하는 말, 그대로 묻는 말은 뺀다."""
    for sentence, end in re.findall(r'([^.!?？\n~]+)([.!?？\n~]*)', question):
        m = pattern.search(sentence)
        after = sentence[m.end() :] if m else ''
        if (
            not m
            or PEOPLE.search(sentence)
            or re.match(r'었', after)
            or re.search(r'맞(?:죠|지|아|나|는|습)', after)
            or re.fullmatch(r'\s*(?:거|게|건|것)(?:이?지|이?죠|이?네)요?\s*', after)
            or re.search(r'만약|만일|혹시|가령|치고', sentence)
            or re.match(
                r'\S{0,2}(?:으면|다면|더라면|다고?\s*(?:치|가정|하면)|을\s*(?:경우|때))|\s*(?:상태|거|것)?(?:하|일|이)?(?:면|라면)(?![가-힣])|\s*(?:거|게|건|것[은이]?)?\s*아[니닌]',
                after,
            )
            or re.search('[?？]', end)
            and re.fullmatch(r'\S{0,5}(?:\s*(?:거|게|건|것)\S{0,4})?\s*', after)
        ):
            continue
        yield sentence, m


# 남은 영역

_LEFT_ONLY = re.compile(
    r'만(?:은|이)?\s*(?:(?:아직|지금|현재|여태|유일하게)\s*(?:도\s*)?)*(?:(?:안|못)\s*%s|(?:이수|수강)\s*(?:를\s*)?(?:안|못)\s*(?:했|한)|미이수|비었|비어\s*(?:있|서)|모자라|부족|(?:남았|남은\s*(?:상태|거|게|것)|남아\s*(?:있|서)|남음))|(?:\s*(?:딱\s*)?하나(?:만)?|\s*밖에\s*(?:안|않))\s*(?:남았|남은|남음|남아)'
    % _DID
    + r'|(?:만\s*)?(?:빼(?:고|곤|면)|뺀|말고|제외(?:하고|하면|한)|이?외에|남(?:기고|겨\s*[두놓]고))(?:는|도)?\s*(?:(?:나머지|다른|그\s*외)(?:는|은|도)?\s*)?(?:(?:거|건|것|영역|데|균형\s*교양|균교|기초\s*교양|기교)\S{0,2}\s*)?(?:(?:이미|벌써)\s*)?(?:다|전부|모두|싹)\s*(?:%s|이수함|들음|채움|함(?![가-힣])|끝났|완료)'
    % _DID
    + r'|\s*(?:딱\s*)?(?:(?:하나|한\s*과목|1\s*과목)\s*)?만\s*(?:더\s*)?(?:들으면|채우면|이수하면)\s*(?:이제\s*)?(?:다\s*)?(?:끝(?!이\s*아)|완료|다\s*채)'
)

_ALSO_LEFT = re.compile(
    r'\S(?<!하나)(?<!무것)(?<!과목)도\s*(?:아직|안\s*(?:들|했|채)|못\s*(?:들|했|채)|남[았은아]|빠[졌진]|빼먹|들어야|해야)'
)  # 뒤에서 고쳐 말함: '아 글쓰기도 아직이네요'

_BESIDE = r'(?:\s|,|은|는|이|가|도|에서는?|중에서?는?|중|가운데|영역|과목|쪽|저는?|제가|전|나는?|난|내가|이제|지금|아직|현재|그럼|그러면|아|학점|필수|요건|[1-4]\s*학년|때|에)*'


@dataclass
class _AreaGroup:
    """안의 영역을 하나하나 채워야 하는 영역 묶음(균형교양, 기초교양)."""

    name: str
    areas: dict  # 영역 → 이름
    credits: dict  # 영역 → 그 영역의 최소 학점(없으면 None)
    courses_each: int | None  # 영역마다 들어야 하는 과목 수(없으면 None)
    least: float  # 묶음 전체의 최소 학점
    called: str  # 묶음을 부르는 말의 식


def _join_words(text):
    """띄어쓰기와 가운뎃점, 이름 속의 '와'·'의'를 뺀 글('사회와 문화' = '사회문화')."""
    return re.sub(r'[\s·ㆍ・]|(?<=[가-힣])[와의](?=[가-힣])', '', str(text))


def _least_credits(kg, area):
    """이 영역의 최소 학점 요건 값."""
    attrs = (kg.nodes[r]['attrs'] for r in kg.targets(area, '요건'))
    return next((a.get('value') for a in attrs if a.get('unit') == '학점' and a.get('op') == '이상'), None)


def _area_groups(kg):
    """그래프에서 찾은 _AreaGroup들."""
    out = []
    for i, node in kg.nodes.items():
        kids = [x for x in kg.targets(i, '구성') if kg.nodes[x]['kind'] == '영역'] if node['kind'] == '영역' else []
        if len(kids) < 2:
            continue
        credits, least = {k: _least_credits(kg, k) for k in kids}, _least_credits(kg, i)
        own = [kg.nodes[r]['attrs'] for r in kg.targets(i, '요건')]
        courses_each = next(
            (a.get('value') for a in own if a.get('unit') == '과목' and '영역별' in str(a.get('op'))), None
        )
        if least and (courses_each or all(credits.values())):
            names = {k: kg.nodes[k]['name'] for k in kids}
            out.append(_AreaGroup(node['name'], names, credits, courses_each, least, _called(kg, node['name'])))
    return out


def _called(kg, name):
    """묶음을 부르는 말: 온 이름, 줄임말(균교), 다른 영역 이름에 없는 앞말(균형 — '기초'는 AI융합기초와 겹쳐 받지 않음)."""
    words = [r'\s*'.join(name)] + [short for short, full in KIND_ABBREVIATIONS.items() if full == name]
    head = name.replace('교양', '')
    if head and sum(head in n['name'] for n in kg.nodes.values() if n['kind'] == '영역') == 1:
        words.append(head)
    return '|'.join(words)


def _aliases(kg, area):
    """영역의 이름과, 그래프에 적힌 다른 이름들."""
    value = kg.nodes[area]['attrs'].get('aliases')
    if not isinstance(value, list):
        value = json.loads(value) if str(value or '').startswith('[') else []
    return [kg.nodes[area]['name']] + value


def areas_to_go(kg, note, sel):
    """'균교는 디지털커뮤니케이션만 아직 안 들었어' — 아직 듣지 않았다고 말한 영역과 앞으로 채울 것을 적는다.
    영역 이름과 기준은 그래프에서 읽고, 말한 영역을 하나라도 알아듣지 못하면 적지 않는다. '~만 들었어'(반대), 가정, 확인을 구하는 말, 다른 사람 이야기, 편입생처럼 유형을 밝힌 학생은 다루지 않는다. 성적표가 없는 대화만.
    """
    question = str(note.get('질문') or '')
    if (
        not _LEFT_ONLY.search(question)
        or re.search(
            r'편입|면제|토익|토플|텝스|(?i:toeic|toefl|teps)|신청|정원|마감|자리|줄\s*알|생각했|착각|듣는\s*중|수강\s*중|듣고\s*있',
            question,
        )
        or courses_in_order(kg, question)
        or not ordinary(kg, sel)
    ):
        return note
    groups = _area_groups(kg)
    names = {k: _aliases(kg, k) for group in groups for k in group.areas}
    spaced = re.sub(
        r'(%s)(은|는)(?=[가-힣]{2})' % '|'.join([*KIND_ABBREVIATIONS, *KIND_ABBREVIATIONS.values()]),
        r'\1\2 ',
        question,
    )  # '균교는과학기술쪽만남음'
    for sentence, m in _left_said(spaced, _LEFT_ONLY):
        for group in groups:
            found = _areas_before(kg, group, names, sentence[: m.start()], bool(re.search(group.called, sentence)))
            left = [k for k in group.areas if k in found]
            if (
                not left
                or len(left) == len(group.areas)
                or _ALSO_LEFT.search(question.split(sentence, 1)[-1])
                or _ALSO_LEFT.search(sentence[m.end() :])
                or _says_other_area(names, left, question)
            ):
                continue
            return _areas_left_note(note, question, group, left)
    return note


def _areas_before(kg, group, names, head, says_group):
    """'만 남았어' 앞에 이어 적은 영역들('인문예술이랑 디지털쪽'). 하나라도 알아듣지 못하면 []. says_group: 문장이 묶음의 이름을 말했는가."""
    left = []
    while True:
        head = re.sub(r'\s*(?:쪽|영역|분야)?\s*$', '', head)
        hit = _full_name_at_end(group, head)
        if not hit and says_group:  # 묶음 이름을 말했을 때만 이름의 한 부분('인문'·'디지털')도 받는다
            hit = _partial_name_at_end(kg, group, names, head)
        if not hit:
            return []
        area, start = hit
        left.append(area)
        head = head[:start].rstrip()
        join = _AREA_JOIN.search(head)
        if join:
            head = head[: join.start()]
        elif not any(_join_words(head).endswith(_join_words(name)) for name in group.areas.values()):
            return left  # '디지털커뮤니케이션 인문예술만'처럼 이어 붙여 적은 것까지 읽었다


def _full_name_at_end(group, head):
    """글 끝에 온 이름으로 적은 영역('사회와 문화', '자연·과학·기술의이해')과 그 시작 자리."""
    for area, name in group.areas.items():
        for i in range(len(head)):
            if (not i or not re.match('[가-힣A-Za-z]', head[i - 1])) and _join_words(head[i:]) == _join_words(name):
                return area, i
    return None


def _partial_name_at_end(kg, group, names, head):
    """글 끝 낱말이 한 영역의 이름 일부이거나 그 영역 과목 이름에 모두 든 말이면 (영역, 시작 자리)."""
    tail = re.search(r'(?:^|(?<=\s)|(?<=[,·/+&]))\S+$', head)
    word = _join_words(tail[0]) if tail else ''
    if len(word) < 2 or not re.search(
        r'(?:^|%s)%s$' % (group.called, _BESIDE), _without_joined_words(head[: tail.start()])
    ):
        return None

    def in_name(area):
        return any(
            _join_words(name).startswith(word)
            or tail[0] in re.split('[와의·]', name)
            or len(word) >= 3
            and word in _join_words(name)
            for name in names[area]
        )

    def in_every_course(area):
        courses = [
            kg.nodes[c]['name'] for c in kg.sources(area, '속함') if (kg.nodes.get(c) or {}).get('kind') == '과목'
        ]
        return bool(courses) and all(word in _join_words(x) for x in courses)

    found = [k for k in group.areas if in_name(k)] or [k for k in group.areas if in_every_course(k)]
    return (found[0], tail.start()) if len(found) == 1 else None


def _without_joined_words(head):
    """부른 영역 말 앞에 남은 글에서, 이어 말한 다른 영역('글쓰기랑')을 걷어 낸다."""
    while True:
        join = _AREA_JOIN.search(head)
        if not join:
            return head
        head = re.sub(r'\S+\s*$', '', head[: join.start()].rstrip())


def _says_other_area(names, left, question):
    """남았다고 읽은 것 말고 다른 영역의 이름도 말했는가."""
    text = _join_words(question)
    return any(
        _join_words(name) in text
        for area, called in names.items()
        if area not in left
        for name in called
        if len(_join_words(name)) >= 4
    )


def _areas_left_note(note, question, group, left):
    """areas_to_go가 돌려줄 작성 입력."""
    name = group.name
    what = '·'.join(group.areas[k] for k in left)
    rest = [area_name for k, area_name in group.areas.items() if k not in left]
    if group.courses_each:
        need = '%s %s과목 이상을 더 이수하면 영역 요건을 채움. %s은 합쳐 %s학점 이상이어야 하므로, 이미 이수한 %s과 더해 모자라면 그만큼 더 이수해야 함' % (
            '이 영역에서' if len(left) == 1 else '이 영역들에서 각각',
            group.courses_each,
            name,
            group.least,
            name,
        )
    else:
        need = '%s%s을 더 이수하면 %s 영역을 모두 채움' % (
            ', '.join('%s %s학점 이상' % (group.areas[k], group.credits[k]) for k in left),
            '(합쳐 %s학점 이상)' % sum(group.credits[k] for k in left) if len(left) > 1 else '',
            name,
        )
    if not re.search(r'남|아직|미이수|제외|빼|안\s*들|이수하지|나머지', str(note.get('질문 풀이') or '')):
        # 풀이가 거꾸로('그 영역만 이수한 상태') 읽으면 값을 주어도 틀리므로 풀이도 바꾼다
        note = dict(
            note,
            **{
                '질문 풀이': '%s — 학생은 %s에서 %s 영역만 아직 이수하지 않았고 나머지 영역은 이미 이수했다고 말한다. 그 영역만 더 이수하면 되는지, 더 이수해야 하는 것이 무엇인지 묻는다'
                % (question.strip(), name, what)
            },
        )
    row = {
        '계산': '아직 이수하지 않았다고 말한 %s 영역' % name,
        '답': '%s %d개 영역뿐이고 나머지 %d개 영역(%s)은 이미 이수했다고 말함 — %s'
        % (what, len(left), len(rest), '·'.join(rest), need),
    }
    return put_row(note, row)


# 남은 과목

_UNIT_WORD = (
    r'(?:거|건|것|과목|수업|강의|전공\s*필수|전필|전공\s*선택|전선|전공|필수|(?:기초|균형|확대)?\s*교양|기교|균교|확교)'
)

_LEFT_COURSE = re.compile(
    r'(?:만(?:은|이)?|\s*(?:딱\s*)?(?:하나|둘|셋|(?:두|세|네|[2-9])\s*(?:개|과목))만?)\s*(?:(?:아직|지금|현재|여태|유일하게)\s*(?:도\s*)?)*(?:(?:안|못)\s*(?:%s|들음|함(?![가-힣])|이수함|남(?:았|은|음|아))|(?:이수|수강)\s*(?:를\s*)?(?:안|못)\s*(?:했|한|함)|미이수|남(?:았|음|은\s*(?:상태|거|게|것)|아\s*(?:있|서)))'
    % _DID
    + r'|\s*밖에\s*(?:(?:아직|지금|현재|여태|유일하게)\s*(?:도\s*)?)*(?:안|못)\s*남(?:았|은|음|아)'  # '운영체제밖에 안 들었어'는 그것만 들었다는 말
    + r'|(?:만\s*)?(?:빼(?:고|곤|면)|뺀|말[고곤]|제외(?:하고|하곤|하면|한)|이?외(?:에|엔)|남(?:기고|겨\s*[두놓]고))(?:는|도)?\s*(?:(?:나머지|다른|그\s*외)(?:는|은|도)?\s*)?(?:%s\S{0,2}\s*)?(?:\d{1,2}\s*(?:개|과목)\S?\s*)?(?:(?:이미|벌써)\s*)?(?:싹\s*)?(?:다|전부|모두|싹)\s*(?:%s|이수함|들음|함(?![가-힣])|끝났|완료)'
    % (_UNIT_WORD, _DID)
)

_PART_ONLY = re.compile(
    r'[1-4]\s*학년\s*(?:때|에|거|꺼|과목|까지|동안|전공|교양|전필|전선|[12]\s*학기)|[12]\s*학기(?!\s*째)|학기에|이번|지난|저번|작년|재작년|올해|계절|방학|(?<!\d)[1-4]\s*-\s*[12](?!\d)|[1-3]\s*학년\s*(?:인데|이고|이야|이에요|예요|올라|되|생|마치|끝)|\d\s*학점\s*짜리'
)

_NOT_TAKING = re.compile(
    r'시험|기말|중간고사|과제|퀴즈|장바구니|재수강|교재|전공책|휴강|확실|기억|신청\s*(?:할\s*)?때|신청했|A\s*\+|에이쁠'
)  # 시험·수강신청 이야기는 이수가 아님


def only_left(kg, sel, q):
    """'나 운영체제랑 졸논 빼고는 다 들었거든. 남은 건 몇 학년 몇 학기에 열려?' — 말한 과목들만 남은 것으로 고르기 결과를 바로잡는다.
    과목 이름을 하나라도 알아듣지 못하면 다루지 않는다. 이수 내역이 있는 대화에서는 이수 여부와 값을 기록이 정하므로 거꾸로 된 풀이만 바로잡는다."""
    from ..graduation import transcript_context

    has_record = sel.get('질문 대상') is not None
    if (
        sel.get('질문 대상') == '다른 사람'
        or _NOT_TAKING.search(q)
        or sel.get('route') not in ('LOOKUP', 'PERSONAL', 'NO_EVIDENCE', 'CLARIFY')
        or re.search(
            r'면제|정원|마감|자리|튕|신청\S{0,2}\s*(?:못|실패|놓)|줄\s*알|생각했|착각|듣는\s*중|수강\s*중|듣고\s*있', q
        )
    ):
        return
    if sel['route'] in ('NO_EVIDENCE', 'CLARIFY') and not any(
        re.search(ASPECT[k][0], q) for k in ('때', '학점', '번호', '영문명')
    ):
        return  # '졸논만 남았는데 휴학해도 돼?' — 과목 정보를 묻지 않았으면 자료에 없는 질문 그대로
    for sentence, m in _left_said(q, _LEFT_COURSE):
        if (
            _PART_ONLY.search(sentence[: m.end()])
            or transcript_context._OTHERS.search(sentence)
            or re.match(r'어야|\s*(?:사람|학생|애(?:들)?|경우)|\s*나요?\s*$', sentence[m.end() :])
        ):
            continue  # '1학년 때 이산수학만 못 들었어' — 그때의 일 · '다 들었어야 해?' · '다 들은 사람은'
        codes, before = _names_before(kg, sentence[: m.start()])
        codes = list(dict.fromkeys(codes))
        if not codes or any(c['id'][2:] not in codes for c in courses_in_order(kg, q)):
            continue  # 다른 과목도 말한 글은 그대로
        courses = [kg.courses[c] for c in codes]
        rest_done = not re.search(r'(?:안|못)(?!\s*남)|미이수', m[0])  # 나머지는 다 들었다고도 말했는가
        sel['courses'] = codes + [c for c in sel.get('courses') or [] if c not in codes]
        _drop_inverted_query(sel, courses)
        after = q[q.index(sentence) + m.end() :]
        _fix_inverted_reading(sel, q, courses, after, rest_done, has_record)
        if has_record:
            return
        sel['남았다고 말한 과목'] = _left_courses_row(kg, sel, codes, before, rest_done)
        if sel['route'] in ('NO_EVIDENCE', 'CLARIFY'):
            sel['route_from'] = sel['route']
            sel['route'] = 'LOOKUP'
        return


def _names_before(kg, head):
    """글 끝에 이어 적은 과목 이름('나 운영체제랑 졸논')을 뒤에서부터 읽는다 → ([학수번호], 그 앞의 글). 하나라도 과목 하나로 정해지지 않으면 ([], 글)."""
    out, text, joined = [], head, False
    head = re.sub(r'\s*(?:(?:이렇게|딱)\s*)?(?:하나|둘|셋|(?:한|두|세|네|[2-9])\s*(?:개|과목))?\s*$', '', head)
    while True:
        head = re.sub(r'(?<=[가-힣A-Za-z0-9])\s*(?:과목|수업|강의)$', '', head)
        hit = _course_at_end(kg, head)
        if not hit:
            return (out, head) if out and not joined else ([], text)
        start, code = hit
        out.insert(0, code)
        head = head[:start].rstrip()
        join = _AREA_JOIN.search(head)
        joined = bool(join)
        if join:
            head = head[: join.start()].rstrip()


def _course_at_end(kg, text):
    """글 끝의 과목 이름 하나 → (시작 자리, 학수번호). 띄어 쓴 이름('인공지능과 디지털사회')이 있어 긴 것부터 여섯 낱말까지 본다."""
    from ..understanding.confirmation import resolve_name

    starts = [m.start() for m in re.finditer(r'(?:(?<=[\s,·/+&])|^)[^\s,·/+&]', text)]
    for i in starts[-6:]:
        found = resolve_name(kg, text[i:])
        if found['종류'] == '과목' and len(found['대상']) == 1 and found['방식'] != '언급 안의 과목명':
            return i, found['대상'][0]
    return None


def _drop_inverted_query(sel, courses):
    """남은 과목을 '제외'한 조회문은 거꾸로 읽은 것이므로 버린다."""
    query = str(sel.get('cypher') or '')
    words = [*(c['name'] for c in courses), *(str(c['attrs'].get('code')) for c in courses)]
    if any(w in query for w in words) and re.search(r'\bNOT\b|<>|!=', query, re.I):
        sel['거꾸로 뺀 조회'] = query
        sel['cypher'] = sel['cypher_meaning'] = None


def _fix_inverted_reading(sel, q, courses, after, rest_done, has_record):
    """풀이가 남은 과목을 빠뜨렸거나 그 과목을 뺀 나머지를 물은 것으로 읽었으면 바로잡는다. after: 남았다고 말한 뒤의 글."""
    from ..understanding import said_credits

    read, names = str(sel.get('question_resolved') or ''), [c['name'] for c in courses]
    asked = {
        re.sub(r'^.+(?=(?:교양|전공)$)', '', said_credits.area_of(m[1])) for m in said_credits._AREAS.finditer(after)
    } | set(re.findall(r'졸업\s*학점|총\s*학점', after))
    if read and asked and not any(a in str(c['attrs'].get('classification')) for a in asked for c in courses):
        return  # '졸업논문만 남았는데 교양은 몇 학점이야?' — 다른 구분을 물었으면 고르기의 풀이 그대로
    excluded = re.search(r'제외|빼고|빼면|뺀|말고|이?외(?:에|의)', read)
    if all(name in read for name in names) and (
        not excluded
        or re.search(
            r'이수했|이수한|이수하였|이수하고|들었|들은|수강했|수강한|마쳤|마친|끝냈|채웠|충족', read[excluded.end() :]
        )
    ):
        return
    if has_record:
        tail = '. 이수 여부는 이수 내역의 값을 따른다'
    else:
        tail = '. 남은 과목은 이 %d과목이다' % len(courses) if rest_done else ''
    sel['풀이에서 되돌린 이름'] = {'앞': read, '뒤': None}
    sel['question_resolved'] = '%s — 학생은 %s만 아직 이수하지 않았%s고 말했다%s' % (
        q.strip(),
        '·'.join(names),
        '고 나머지는 이미 이수했다' if rest_done else '다',
        tail,
    )


def _left_courses_row(kg, sel, codes, before, rest_done):
    """남았다고 말한 과목과 그 개설 시기. before: 과목 이름 앞의 글."""
    courses = [kg.courses[c] for c in codes]
    text = ', '.join(
        '%s(%s %s학점, 개설 %s)'
        % (c['name'], c['attrs'].get('classification'), c['attrs'].get('credits'), course_rules.opens_at(c))
        for c in courses
    )
    if rest_done:
        text += ' — 이 %d과목%s뿐이고, %s는 이미 이수했다고 말함' % (
            len(courses),
            '(모두 %s학점)' % sum(c['attrs'].get('credits') or 0 for c in courses) if len(courses) > 1 else '',
            _other_courses(kg, sel, codes, before),
        )
    return {'계산': '아직 이수하지 않았다고 말한 과목', '답': text}


def _other_courses(kg, sel, codes, before):
    """남은 과목이 모두 이수해야 하는 묶음(전공필수 9과목)에 들면 '전공필수 9과목 가운데 나머지 7개', 아니면 '나머지'."""
    group = next(
        (
            i
            for i, node in kg.nodes.items()
            if node['kind'] == '과목 묶음'
            and node['attrs'].get('choose') == '모두'
            and kg.applies(i)
            and len(kg.targets(i, '포함')) > len(codes)
            and all('C.' + c in kg.targets(i, '포함') for c in codes)
        ),
        None,
    )
    if (
        not group
        or credit_observations.basis(kg, sel)['kind'] != 'current'
        or re.search(r'중에|가운데|에서|관련|계열|쪽', before)
        and not re.search(r'필수|전필', before)
    ):
        return '나머지'
    members = kg.targets(group, '포함')
    no_credit = [
        kg.nodes[x]['name'] for x in members if x[2:] not in codes and kg.nodes[x]['attrs'].get('credits') == 0
    ]
    return '%s %d과목 가운데 나머지 %d개%s' % (
        str(kg.courses[codes[0]]['attrs'].get('classification')),
        len(members),
        len(members) - len(codes),
        '(0학점인 %s 포함)' % '·'.join(no_credit) if no_credit else '',
    )
