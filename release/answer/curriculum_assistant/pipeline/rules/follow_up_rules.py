"""이어 묻는 말: 앞 답의 목록에서 고르기, 순서나 '그거'로 가리킨 과목, 앞 질문의 전제, 어긋난 질문 풀이.

대부분 고르기 결과(sel)를 제자리에서 고친다(order.py의 read_…와 stages/understand.py에서 부름).
among_rows는 그래프 조회 결과를, still_if·few_of는 작성 입력(user)을 받아 고친 것을 돌려준다.
recheck는 다른 규칙 모듈까지 포함해, 고르기의 풀이를 마지막으로 바로잡는 차례를 적은 곳이다.
"""

import re

from . import (
    area_rules,
    cohort_rules,
    course_rules,
    credit_rules,
    requirement_rules,
    student_type_rules,
    table_rules,
    transcript_rules,
)
from .shared import ASPECT, COUNT_PATTERN, KINDS, POINT, STATUS, count_word, courses_in_order, flat, flat_no_marks


def no_letters(sel, utterance, answers):
    """완성된 글자·숫자·영문이 하나도 없는 글(자모·기호뿐)이면 앞 질문을 되풀이해 풀지 않고 되묻게 한다. 앞 답이 물음으로 끝났으면 'ㅇㅇ'도 대답이므로 그대로 둔다."""
    if re.search(r'[가-힣A-Za-z0-9]', str(utterance or '')) or sel.get('route') not in (
        'LOOKUP',
        'PERSONAL',
        'NO_EVIDENCE',
    ):
        return
    if answers and re.search(r'\?\s*$', str(answers[-1]).strip()):
        return  # 앞 답이 되묻기로 끝났으면 'ㅇㅇ'도 대답이다
    for k in ('cypher', 'cypher_meaning'):
        sel.pop(k, None)
    sel.update(route='CLARIFY', nodes=[], courses=[], list_courses=False, question_resolved=str(utterance or ''))
    sel['글자 없는 글'] = True


# 풀이가 성적 글자 뒤 괄호에 붙인 뜻 — 'P(불합격)'
_GRADE_GLOSS = re.compile(r'(?<![A-Za-z0-9])(A\+|B\+|C\+|D\+|[ABCD]0|NP|FA|[PFSUW])\s*\(([^()]{1,20})\)')


def drop_gloss(sel, texts):
    """질문 풀이가 성적 글자에 붙인 뜻('P(불합격)')을 학생이 한 말이 아니면 지운다 — 지어낸 뜻이 답에 옮겨지지 않게."""
    read = str(sel.get('question_resolved') or '')
    spoken = re.sub(r'\s+', '', ' '.join(map(str, texts or [])))
    new = _GRADE_GLOSS.sub(lambda m: m.group(0) if re.sub(r'\s+', '', m.group(2)) in spoken else m.group(1), read)
    if new != read:
        sel['question_resolved'] = new
        sel['성적 글자 풀이 지움'] = read


def stale_reading(kg, sel, said):
    """풀이가 이번에 물은 것은 빠뜨리고 앞 질문이 물은 것만 말하면, 풀이를 이번 질문으로 바꾼다. 대상은 고르기가 이은 과목 이름, 없으면 앞 질문을 함께 적는다."""
    q, read = str(said[-1] if said else ''), str(sel.get('question_resolved') or '')
    if len(said) < 2 or not read:
        return
    aspects = lambda t, i: {k for k, v in ASPECT.items() if re.search(v[i], str(t or ''))}
    asked = aspects(q, 0)
    if not asked or asked & aspects(read, 1) or not (aspects(said[-2], 0) - asked) & aspects(read, 0):
        return
    names = [
        n
        for n in dict.fromkeys(kg.courses[c]['name'] for c in sel.get('courses') or [] if c in kg.courses)
        if n not in q
    ]
    sel['풀이에서 되돌린 이름'] = {'앞': read, '뒤': None}
    sel['question_resolved'] = (
        '%s — %s' % (', '.join(names), q.strip())
        if names
        else '%s (앞 질문 "%s"에 이어 묻는다)' % (q.strip(), str(said[-2]).strip()[:60])
    )


# 과목 이름을 뺀 나머지가 '…은 어때?'뿐인 말
_HOW_ABOUT = re.compile(
    r'\s*(?:(?:아|그리고|그럼|그러면|근데|그런데|또|이번엔)\s+)*(?:\s*(?:과목|수업))?(?:은|는|도|이랑|랑)?\s*(?:어때|어떤가|어떤데|어떠)?\s*(?:요|여|인가요)?[\s?.!~ㅋㅎㅠ]*'
)


def same_ask(sel, said, kg_names=()):
    """'공업수학2 영어로 뭐라고 해?' 다음의 '사림아너스디딤돌은 어때' — 과목 이름만 바꿔 물었는데 풀이가 '정보를 묻는다'로 넓어졌으면 앞 질문을 풀이에 적는다."""
    q, read = str(said[-1] if said else ''), str(sel.get('question_resolved') or '')
    if len(said) < 2 or len(sel.get('courses') or []) != 1 or '정보' not in read or '정보' in q:
        return
    rest = q
    for m in sorted(
        (str(m.get('언급') if isinstance(m, dict) else m) for m in sel.get('mentions') or []), key=len, reverse=True
    ):
        rest = rest.replace(m, ' ')

    def bare(t):
        for c in sorted(kg_names, key=len, reverse=True):
            t = t.replace(c, ' ')
        return t

    earlier = next(
        (str(t).strip() for t in reversed(said[:-1]) if not _HOW_ABOUT.fullmatch(bare(str(t)))), ''
    )  # 잇달아 이름만 바꿔 물었으면('운영체제는?' → '데이타통신은?') 처음 물은 것까지 거슬러 간다
    if not re.search(r'\?|뭐|몇|언제|얼마|어떻게|무슨|어떤|학점|학기|학년|번호|필수|선택|영어|들어|열', earlier):
        return
    if len(rest) < len(q) and _HOW_ABOUT.fullmatch(rest) and 4 <= len(earlier) <= 60:
        sel['question_resolved'] = '%s 앞 질문 "%s"에 이어 같은 것을 이 과목에 대해 묻는다' % (
            read.rstrip(' .') + '.',
            earlier,
        )
        sel['앞 질문을 이음'] = earlier


# '그중에'처럼 앞 답의 목록을 가리키는 말
_AMONG = re.compile(r'그\s*중(?:에서)?|이\s*중에서?|거기에?서|[그이]\s*가운데(?:에?서)?')

# '실습 들어간 것만'처럼 '그중에' 없이 앞 목록을 좁히는 말
_PRACTICE_ONLY = re.compile(
    r'\s*(?:그럼|그러면|근데)?\s*(?:실습|실기)\s*(?:시간|수업)?\s*(?:이|가|도)?\s*(?:있는|들어\s*있는|들어간|포함된|하는|없는)\s*(?:거|것|과목|건|걸로)?\s*만?\s*(?:은|는|요|뭐\S{0,4}|알려\S*|골라\S*|보여\S*)?\s*[?？~.!]*\s*$'
)

# 조건을 다 읽은 뒤에 남아도 되는 말. 다른 말이 남으면 읽지 못한 조건이 있는 것이다
_FILTER_WORDS = re.compile(
    r'과목|수업|때|듣는|배우는|거|꺼|것|건|열리는|열리|열려|여는|들어|개설되는|개설|되는|가능한|들을|수|있는|있어|있나|있지|뭐|뭔|무엇|어떤|몇|개|만|에도|도|은|는|이|가|에|인|의|로|을|를|좀|알려|골라|뽑아|남기면|보여|말해|줘|주세요|야|요|적힌|학기|[\s?.,!~]'
)

# (순서를 이르는 말, 목록에서의 자리, 과목 수 — 0이면 몇 개든)
_ORDER = (
    (r'(?:맨\s*)?앞|전자', 0, 2),
    (r'(?:맨\s*)?뒤|후자', -1, 2),
    (r'첫\s*번\s*째|첫째|1\s*번\s*째', 0, 0),
    (r'(?:두|둘)\s*번?\s*째|2\s*번\s*째', 1, 0),
    (r'(?:세|셋)\s*번?\s*째|3\s*번\s*째', 2, 0),
    (r'마지막|맨\s*끝', -1, 0),
)


def _listed_in(kg, text):
    """글에서 과목 이름이 둘 넘게 나온 첫 덩어리(한 문장, 또는 이어진 목록 줄)의 과목들 — 나온 순서대로."""
    blocks = []
    for line in str(text or '').split('\n'):
        if not re.match(r'\s*(?:[-*•]|\d+[.)])\s', line):
            blocks += [s for s in re.split(r'(?<=[다요음됨])\.\s', line) if s.strip()]
        elif blocks and blocks[-1].startswith('- '):
            blocks[-1] += '\n' + line
        else:
            blocks.append('- ' + line)
    for block in blocks:
        found = _first_spots(kg, block)
        if len(found) > 1:
            return [c for _start, c in sorted(found, key=lambda x: x[0])]
    return []


def nth(kg, sel, utterance, answers):
    """'(해외봉사와 현장실습1입니다) 뒤에 거는 몇 학년부터 들어요?' — 순서로 가리킨 과목을 앞 답에 나온 순서로 정한다. 이미 그 과목으로 읽었으면 그대로 둔다."""
    q = str(utterance or '')
    if not answers or sel.get('route') not in ('LOOKUP', 'PERSONAL', 'NO_EVIDENCE', 'CLARIFY'):
        return
    pointed = [
        (place, size)
        for words, place, size in _ORDER
        if re.search(
            r'(?<![가-힣0-9])(?:%s)\s*(?:(?:에|엣|의|에\s*있는|에\s*말한|에\s*나온)?\s*(?:거|것|건|게|꺼|걸|과목)(?![가-힣]*(?:말고|빼))|(?:은|는)\s*(?:요)?(?=[\s?.!,]|$))'
            % words,
            q,
        )
    ]
    if len(pointed) != 1 or re.search(r'질문|물어|학기|학년도|요건|영역|규정|표', re.sub(r'몇\s*학[년기]\S*', ' ', q)):
        return
    (place, size), listed = pointed[0], _listed_in(kg, answers[-1])
    if len(listed) < 2 or size and len(listed) != size or place >= len(listed):
        return
    course = listed[place]
    read = str(sel.get('question_resolved') or '')
    if any(flat(c['name']) in flat(q) for c in kg.courses.values() if len(flat(c['name'])) > 2):
        return  # 이름을 함께 말했으면 그 이름을 따른다
    others = [c['name'] for c in listed if c is not course]
    code = next(k for k, c in kg.courses.items() if c is course)
    if (
        flat(course['name']) in flat(read)
        and not any(flat(name) in flat(read) for name in others)
        and list(sel.get('courses') or []) in ([], [code])
    ):
        return
    sel['앞 답의 순서로 정한 과목'] = {'앞': read, '과목': course['name']}
    sel['courses'] = [code]
    sel['mentions'] = [
        m
        for m in sel.get('mentions') or []
        if not any(flat(name) in flat(m.get('언급') if isinstance(m, dict) else m) for name in others)
    ] + [{'언급': course['name'], '찾은 곳': '앞 답변'}]
    sel['question_resolved'] = '바로 앞 답에서 말한 과목 가운데 "%s"에 대해 묻는다: %s' % (course['name'], q.strip())


# '그것도 그 학기 아니에요?'·'왜 빠졌어?'
_WHY_NOT_LISTED = re.compile(
    r'(?:도|은|는)\s*(?:그|이|저|거기|여기|같은|위|앞)(?:\s*\S+){0,3}?\s*(?:아니|아냐|아닌|아님|맞|인데|잖|들어가|포함|있지)|왜\s*(?:안|빠|없|빼|제외)|빠졌|빠진\s*거|빠트|안\s*(?:나왔|나와|들어갔|들어가)|없(?:네|는데|던데)'
)


def left_out(kg, sel, utterance, answers):
    """'(2학년 2학기 전공선택 목록) 고급자료구조도 그 학기 아니에요?' — 앞 목록의 과목은 모두 같은데 이 과목만 다른 칸(전공필수)을 찾아 sel에 적는다."""
    q = str(utterance or '')
    named = [kg.courses[c] for c in dict.fromkeys(sel.get('courses') or []) if c in kg.courses]
    if (
        len(named) != 1
        or not answers
        or not _WHY_NOT_LISTED.search(q)
        or sel.get('질문 대상') in ('본인 기록', '둘 다')
        or sel.get('route') != 'LOOKUP'
    ):
        return
    course, listed = named[0], _listed_in(kg, answers[-1])
    if len(listed) < 3 or course in listed:
        return
    odd = _odd_cells(kg, course, listed)
    if odd:
        sel['앞 목록과 다른 점'] = {
            '계산': '앞 답의 목록에 %s 없는 까닭' % (course['name'] + ('이' if _has_final(course['name']) else '가')),
            '답': odd,
        }


def _has_final(name):
    """이름의 마지막 글자에 받침이 있는가."""
    return '가' <= name[-1] <= '힣' and (ord(name[-1]) - 44032) % 28 != 0


def _odd_cells(kg, course, listed):
    """목록의 과목이 모두 같은 값인데 이 과목만 다른 칸: 이수구분, 영역, 개설 학년·학기, 실기."""
    topic = course['name'] + ('은' if _has_final(course['name']) else '는')
    odd = []
    for label, key in (('이수구분', 'classification'), ('영역', 'area')):
        values = {c['attrs'].get(key) for c in listed}
        mine = course['attrs'].get(key)
        if len(values) == 1 and None not in values and mine not in values:
            odd.append('%s: 목록의 과목은 모두 %s, %s %s' % (label, values.pop(), topic, mine or '없음'))
    for label, offered, unit in (('개설 학년', _years, '학년'), ('개설 학기', _terms, '학기')):
        shared_by_all = set.intersection(*(offered(c) for c in listed))
        mine = offered(course)
        if shared_by_all and mine and not shared_by_all & mine:
            odd.append(
                '%s: 목록의 과목은 모두 %s, %s %s' % (label, _joined(shared_by_all, unit), topic, _joined(mine, unit))
            )
    if all(course_rules.practice_value(kg, c['attrs']) for c in listed) and not course_rules.practice_value(
        kg, course['attrs']
    ):
        odd.append('실기: 목록의 과목은 모두 있음, %s 없음' % topic)
    return odd


def _years(course):
    """개설 학년의 집합. '전' 학년이면 1~4 모두."""
    year = course['attrs'].get('year')
    return set('1234') if str(year) == '전' else set(str(year or '').split('.')) - {''}


def _terms(course):
    """개설 학기의 집합."""
    return set(re.sub(r'\s', '', str(course['attrs'].get('term') or '')).split(',')) - {''}


def _joined(values, unit):
    """{'1', '2'} → '1학기·2학기'. 숫자가 아닌 값(하계)에는 단위를 붙이지 않는다."""
    return '·'.join(x + unit if x.isdigit() else x for x in sorted(values))


def _spots_by_name(kg, text):
    """과목마다 글에 나온 자리 — [[(시작, 끝, 과목), …], …]. 긴 이름을 먼저 찾고 지워서, 그 안에 든 짧은 이름은 세지 않는다."""
    out, squeezed = [], re.sub(r'\s+', '', text)
    named = [c for c in kg.courses.values() if re.sub(r'\s+', '', c['name']) in squeezed]
    for course in sorted(named, key=lambda c: -len(c['name'])):
        pattern = (
            r'(?<![가-힣A-Za-z0-9])'
            + r'\s*'.join(map(re.escape, re.sub(r'\s+', '', course['name'])))
            + r'(?=$|[^가-힣A-Za-z0-9Ⅰ-Ⅻ]|(?:은|는|이|가|을|를|과|와|도|만|의|로|으로|이며|이고|입니다)(?:$|[^가-힣]))'
        )
        spots = [(m.start(), m.end(), course) for m in re.finditer(pattern, text)]
        if spots:
            out.append(spots)
            text = re.sub(pattern, lambda m: '□' * len(m.group()), text)
    return out


def course_spots(kg, text):
    """글에 나온 과목 이름의 자리 전부 — (시작, 끝, 과목), 나온 순서대로."""
    return sorted((spot for spots in _spots_by_name(kg, text) for spot in spots), key=lambda x: x[0])


def _first_spots(kg, text):
    """과목마다 글에 처음 나온 자리 — [(시작, 과목)], 이름이 긴 것부터."""
    return [(spots[0][0], spots[0][2]) for spots in _spots_by_name(kg, text)]


_ONE_COURSE = r'(?:[A-Z]{2,4}\d{4}\s*)?■(?:\s*\([^()]*\))?'  # 과목 이름 하나(앞뒤 학수번호·괄호 속 학기까지)

# 문장의 주어로 놓인 과목들 — 'A, B는'
_COURSES_AS_SUBJECT = re.compile(
    r'(?P<ns>%s(?:(?:\s*(?:,|·|/|및|그리고|또는|와|과|이랑|랑|하고)\s*)*%s)*)\s*(?:등(?:의\s*과목)?|과목(?:들)?|교과목)?\s*\)?\s*(?:은|는|도)(?![가-힣])'
    % (_ONE_COURSE, _ONE_COURSE)
)

# 대상이 아니라는 말로 끝나는 문장
_ENDS_NEGATIVE = re.compile(
    r'(?:(?:과목|대상|조건|목록|영역|요건|범위|경우|것|건|거|필수|선택|교양|전공)(?:은|는|이|가|도)?\s*(?:아닙니다|아니에요|아니예요)|(?:해당|포함|속|열리|개설|편성|배정|운영)(?:하|되|(?:돼|되어)\s*있)?지(?:는|도)?\s*않(?:습니다|아요|았습니다)|제외(?:\S{0,2}(?:됩니다|되었습니다|됐습니다|했습니다|입니다))?|빠(?:집니다|졌습니다))[\s.)\]"\'”’*]*$'
)

_NOT_CREDIT = re.compile(
    r'(?:학점|합계|합산|계산|평점|성적|집계|총계)\S{0,3}\s*(?:요건|기준|계산|합계)?\S{0,2}\s*$'
)  # '이수학점에 포함되지 않습니다'는 과목을 뺀 말이 아니다

_TOPIC = re.compile(
    r'\s*((?:\S+\s+){0,4}?\S*(?<![에서로만지하되리있없듣받맞르루우])(?:은|는))\s'
)  # 절 앞쪽의 주어('열리는'·'목록에는' 꼴은 아님)

_THOSE = re.compile(
    r'(?:^|\s)(?:이|그|해당|위)\s*(?:(?:두|세|네|\d+)\s*(?:개\s*)?)?(?:과목|교과목|것)\S*$|^이들?(?:은|는)$'
)  # 앞에 말한 과목을 다시 가리키는 주어


def _sentences(text):
    """줄마다 문장으로 나눈 것 — (글에서의 시작 자리, 문장)."""
    line_start = 0
    for line in text.split('\n'):
        cuts = [0] + [m.end() for m in re.finditer(r'(?<=[다요음됨])\.\s+', line)] + [len(line)]
        for start, end in zip(cuts, cuts[1:]):
            yield line_start + start, line[start:end]
        line_start += len(line) + 1


def _denied(answer, spots):
    """앞 답이 대상이 아니라고 밝힌 과목의 이름 — '참고로 A, B는 하계와 동계 모두 편성되므로 여름에만 열리는 과목은 아닙니다'의 A, B.

    '나머지 A, B는 …'처럼 넣었는지 뺐는지 말하지 않은 과목이 있으면 None.
    """
    names = {c['name'] for _start, _end, c in spots}
    places, denied, unsure = {}, set(), set()  # 이름 → 나온 문장들, (이름, 문장)의 집합 둘
    for at, sentence in _sentences(answer):
        here = [(i - at, j - at, c['name']) for i, j, c in spots if at <= i < at + len(sentence)]
        if not here:
            continue
        for _start, _end, name in here:
            places.setdefault(name, set()).add(at)
        rest_at = sentence.find('나머지')
        unsure |= {(name, at) for start, _end, name in here if 0 <= rest_at < start}
        denied |= {(name, at) for name in _denied_in(sentence, here)}

    def only_in(marked):
        """나온 문장마다 그렇게 말한 과목 — 다른 문장에도 나온 과목은 뺀다."""
        return {n for n in names if places.get(n) and all((n, at) in marked for at in places[n])}

    gone = only_in(denied)
    if gone == names:
        return set()  # 앞 답이 말한 과목이 모두 그 부정의 주어면 그 과목들이 이야기의 대상이다
    return None if only_in(unsure) - gone and only_in(unsure) != names else gone


def _denied_in(sentence, here):
    """부정으로 끝나는 문장에서 그 부정의 주어인 과목 이름들. here는 문장 속 과목의 (시작, 끝, 이름)."""
    ending = _ENDS_NEGATIVE.search(sentence)
    if not ending or _NOT_CREDIT.search(sentence[: ending.start()]):
        return []
    text, last = '', 0
    for start, end, _name in here:
        text += sentence[last:start] + '■'
        last = end
    text = re.sub(r'[*`\'"‘’“”「」]', '', text + sentence[last:])
    subjects = list(_COURSES_AS_SUBJECT.finditer(text))
    if not subjects:
        return []
    after = text[subjects[-1].end() :]
    own = _TOPIC.match(after.rsplit(',', 1)[1]) if ',' in after else None
    if own and not _THOSE.search(own[1]):
        return []  # '…에만 가능하며, 1학년은 포함되지 않습니다'의 부정은 과목이 아니라 1학년
    first = text[: subjects[-1].start()].count('■')
    return [name for _start, _end, name in here[first : first + subjects[-1]['ns'].count('■')]]


def among(kg, sel, utterance, answers, asked=()):
    """'그중에 확대교양은?'·'거기서 1학기에도 가능한 것만 남기면?' — 앞 답에 나온 과목을 이수구분·영역·학년·학기·학점으로 거른 결과를 sel에 적는다(값은 편성표). 읽지 못한 조건이 섞인 질문은 그대로 둔다."""
    q = str(utterance or '')
    year_only = _asks_year_only(q)
    if (
        not answers
        or not (_AMONG.search(q) or year_only or _PRACTICE_ONLY.match(q))
        or sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE', 'CLARIFY')
    ):
        return
    answer = str(answers[-1])
    denied = _denied_for_filter(kg, answer, asked)
    if denied is None:
        return
    found = _first_spots(kg, answer)
    excluded = _excluded(answer, found, denied)
    if excluded is None:
        return
    whole = [c for _start, c in sorted(found, key=lambda x: x[0])]
    listed = [c for c in whole if c not in excluded]
    if len(listed) < 2 or (
        year_only and (len(listed) < 4 or {c['attrs'].get('classification') for c in listed} != {'전공필수'})
    ):
        return
    left = _AMONG.sub(' ', q)
    if year_only:
        left = re.sub(r'때|듣는|배우는|들어야|하는|해|되|임|그럼|그러면|그리고', ' ', left)
    tests = _filters(kg, left, listed)
    if not tests:
        return

    def passes(course):
        return all(test(course['attrs']) for _label, test in tests)

    if denied and not any(map(passes, listed)) and any(map(passes, excluded)):
        # '그중에 겨울에도 열리는 건?' — 앞 답이 뺀 과목 쪽을 묻는 말
        excluded = [c for c in excluded if c['name'] not in denied]
        listed = [c for c in whole if c not in excluded]
    picked = [c for c in listed if passes(c)]
    if year_only and not any(str(c['attrs'].get('year')) != '전' for c in picked):
        return  # 앞 목록에 그 학년의 과목이 없으면 그 학년의 과목을 새로 묻는 것
    kinds = _kinds_in(kg, tests)
    if kinds and _asks_requirement(q, answer, kinds, listed, picked):
        return
    what = ', '.join(label for label, _test in tests)
    sel['앞 답의 과목'] = {
        '계산': '앞 답에 나온 과목 %d개 가운데 %s' % (len(listed), what),
        '답': (
            '%s — %d과목, 합 %g학점'
            % (', '.join(c['name'] for c in picked), len(picked), sum(c['attrs'].get('credits') or 0 for c in picked))
            if picked
            else '없음'
        ),
    }
    sel['앞 답의 과목 거르기'] = {
        '앞': {k: sel[k] for k in ('question_resolved', 'list_courses') if k in sel},
        '과목': [c['id'] for c in picked],
        '뺀 과목': [c['id'] for c in excluded if c['name'] in denied],
        '이름으로 거름': bool(kinds),
    }
    sel['question_resolved'] = '앞 답에 나온 과목 가운데 %s을 묻는다' % (
        what if what.endswith('것') else what + '인 것'
    )
    if sel.get('list_courses') is True:
        sel['list_courses'] = False  # 그 영역의 과목 전체를 늘어놓지 않게


def _asks_year_only(q):
    """'3학년때 듣는건 뭐뭐임'처럼 '그중에' 없이 학년만 짧게 물었는가."""
    return (
        not _AMONG.search(q)
        and bool(re.match(r'\s*(?:(?:그럼|그러면|그리고|아)\s+)*[1-4]\s*학년', q))
        and len(re.sub(r'\s', '', q)) <= 16
    )


def _denied_for_filter(kg, answer, asked):
    """앞 답이 대상이 아니라고 밝힌 과목(가릴 수 없으면 None). 첫 문장에 나왔거나 학생이 이름을 말한 과목이 섞였으면, 그 과목이 이야기의 대상이므로 빈 집합."""
    spots = course_spots(kg, answer)
    denied = _denied(answer, spots)
    if not denied:
        return denied
    head = answer[spots[0][0] :]
    head = head[: next((m.end() for m in re.finditer(r'(?<=[다요음됨])\.(?:\s|$)|\n', head)), len(head))]
    first = {c['name'] for start, _end, c in spots if start < spots[0][0] + len(head)}
    told = {c['name'] for c in courses_in_order(kg, asked[-1] if asked else '')}
    return set() if denied & first or denied & told else denied


def _excluded(answer, found, denied):
    """앞 답이 뺀 과목들 — '자료구조를 제외하면 …'. '…이 아니라'처럼 무엇이 아니라는 말인지 가릴 수 없으면 None."""
    excluded, following = [c for _start, c in found if c['name'] in denied], None
    for start, course in sorted(found, key=lambda x: -x[0]):  # 'A와 B를 제외하면'을 읽으려고 뒤에서부터 본다
        if course in excluded:
            continue
        end = start + len(course['name'])
        rest = answer[end:]
        if re.match(r'[^.,\n]{0,12}?(?:아닙니다|아니라|아니고|해당하지\s*않|해당되지\s*않)', rest):
            return None
        if (
            re.match(r'[^.,\n]{0,8}?(?:제외|빼면|빼고|뺀|말고)', rest)
            or following
            and following[1] in excluded
            and re.fullmatch(r'(?:\([^)]*\))?\s*(?:[,·/]|와|과|및|그리고|이랑|랑|하고)?\s*', answer[end : following[0]])
        ):
            excluded.append(course)
        following = (start, course)
    return excluded


def _filters(kg, left, listed):
    """질문에서 읽은 조건들 — [(조건 이름, 과목 칸을 받아 맞는지 보는 함수)]. 읽지 못한 말이 남으면 None."""
    tests = []

    def take(rules):
        """맞는 말마다 조건을 하나 더하고, 그 말을 질문에서 지운다."""
        nonlocal left
        for pattern, make in rules:
            m = re.search(pattern, left)
            if m:
                tests.append(make(m))
                left = left[: m.start()] + ' ' + left[m.end() :]

    areas = {str(c['attrs'].get('area') or '') for c in kg.courses.values()} - {''}
    take((pattern, _by_kind(kind)) for kind, pattern in KINDS)
    take((r'\s*'.join(map(re.escape, area)), _by_area(area)) for area in sorted(areas, key=len, reverse=True))
    take(
        (
            (r'([12])\s*학기에?만|학기\S?\s*([12])\s*로?만', _by_only_term),
            (r'([12])\s*학기', _by_term),
            (r'하계|여름|동계|겨울', _by_season),
        )
    )
    if re.search(r'[1-4]\s*학년', left) and not all(c['attrs'].get('year') for c in listed):
        return None  # 교양 과목표에는 학년 칸이 없다
    take(
        (
            (r'([1-4])\s*학년', _by_year),
            (r'(\d)\s*학점(?:짜리)?', _by_credits),
            (
                r'(?:실습|실기)\s*(?:시간|시수|수업)?\s*(?:이|가|도)?\s*(?:있는|있던|들어\s*있는|들어간|포함된|하는)',
                lambda m: ('실기가 있는 것', lambda attrs: bool(course_rules.practice_value(kg, attrs))),
            ),
            (
                r'(?:실습|실기)\s*(?:시간|시수|수업)?\s*(?:이|가|은|는)?\s*(?:없는|안\s*하는)',
                lambda m: ('실기가 없는 것', lambda attrs: not course_rules.practice_value(kg, attrs)),
            ),
        )
    )
    return None if _FILTER_WORDS.sub('', left) else tests


# 조건 하나를 만드는 함수들: 질문에서 찾은 말(m) → (조건 이름, 과목 칸을 받아 맞는지 보는 함수)
def _by_kind(kind):
    return lambda m: (kind, lambda attrs: attrs.get('classification') == kind)


def _by_area(area):
    return lambda m: (area, lambda attrs: attrs.get('area') == area)


def _offered_terms(attrs):
    """과목 칸에 적힌 개설 학기들."""
    return re.sub(r'\s+', '', str(attrs.get('term') or '')).split(',')


def _by_only_term(m):
    term = m[1] or m[2]
    return '%s학기에만 열리는 것' % term, lambda attrs: _offered_terms(attrs) == [term]


def _by_term(m):
    return '%s학기에 열리는 것' % m[1], lambda attrs: m[1] in _offered_terms(attrs)


def _by_season(m):
    season = {'여름': '하계', '겨울': '동계'}.get(m[0], m[0])
    return season + ' 계절학기에 열리는 것', lambda attrs: season in str(attrs.get('term') or '')


def _by_year(m):
    def test(attrs):
        return str(attrs.get('year')) == '전' or m[1] in str(attrs.get('year') or '').split('.')

    return '%s학년 편성' % m[1], test


def _by_credits(m):
    return '%s학점' % m[1], lambda attrs: attrs.get('credits') == int(m[1])


def _kinds_in(kg, tests):
    """조건 가운데 이수구분·영역의 이름인 것."""
    areas = {str(c['attrs'].get('area') or '') for c in kg.courses.values()}
    return [label for label, _test in tests if label in dict(KINDS) or label in areas]


def _asks_requirement(q, answer, kinds, listed, picked):
    """과목을 거르는 말이 아니라 그 이름의 요건을 묻는 말인가 — 맞는 과목이 없거나, 앞 답이 그 이름을 요건으로 말했으면('균형교양 12학점') 요건이다."""
    only_majors = (
        _AMONG.search(q)
        and all(str(c['attrs'].get('classification')).startswith('전공') for c in listed)
        and all(k in ('전공필수', '전공선택') for k in kinds)
    )
    if not picked and not only_majors:
        return True
    return any(
        re.search(re.escape(k) + r'(?:은|는|이|에서)?[\s*:(]*(?:최소|총|합계)?\s*(?:\d{2}|[6-9])\s*학점', answer)
        for k in kinds
    )


def _row_courses(kg, result):
    """조회 결과의 행마다 가리킨 과목 항목. 행마다 과목이 하나씩이 아니거나 일부만 받은 결과면 None. 겹치는 과목이 있어 학수번호는 쓰지 않는다."""
    rows = [[i for i in ids if (kg.nodes.get(i) or {}).get('kind') == '과목'] for ids in result.get('노드') or []]
    return (
        [r[0] for r in rows]
        if rows
        and all(len(r) == 1 for r in rows)
        and len(rows) == result.get('결과 수') == len(result.get('결과') or [])
        and not any(result.get(k) for k in ('오류', '경고', '제한', '잘림', '끊김'))
        else None
    )


def among_rows(kg, sel, res):
    """among이 거른 과목과 그래프 조회 결과를 맞춰 본다 — (조회 결과, 다시 펼쳐야 하는지).

    '(4학년 2학기에 듣는 전공) 그중에 전필은?'처럼 이수구분·영역 이름으로 걸렀는데 조회가 이미 같은 과목만 찾았으면, 모델이 읽은 풀이(4학년 2학기가 든 것)로 되돌린다.
    앞 답이 뺀 과목만 덜면 같아지는 조회는 그 행을 뺀다.
    """
    filtered = sel.get('앞 답의 과목 거르기')
    found = _row_courses(kg, res) if filtered and isinstance(res, dict) else None
    if not found or res.get('앞 답이 뺀 과목') or sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE', 'CLARIFY'):
        return res, False
    if set(found) == set(filtered['과목']):
        if not filtered['이름으로 거름']:
            return res, False  # 학기·학점으로 거른 것은 그 이름의 과목 전체가 함께 가지 않는다
        sel.update(filtered['앞'])
        filtered['조회와 같음'] = sel.pop('앞 답의 과목')
        return res, True
    keep = [i for i, c in enumerate(found) if c not in filtered['뺀 과목']]
    if (
        not keep
        or {found[i] for i in keep} != set(filtered['과목'])
        or any(res.get(k) for k in ('한 값만 인쇄된 행', '값이 같은 좁힌 결과', '고른 표의 과목만'))
    ):
        return res, False
    trimmed = dict(
        res,
        **{
            '결과': [res['결과'][i] for i in keep],
            '노드': [res['노드'][i] for i in keep],
            '결과 수': len(keep),
            '앞 답이 뺀 과목': [c for c in found if c in filtered['뺀 과목']],
        },
    )
    if res.get('전체 과목코드'):
        trimmed['전체 과목코드'] = [kg.nodes[found[i]]['attrs']['code'] for i in keep]
    if sel.get('cypher_meaning'):
        sel['cypher_meaning'] += ' — 앞 답에 나온 과목만'
    return trimmed, False


WHO = re.compile(
    r'(?<![가-힣])(?:사람|담당자|직원|조교|AI|ai|에이아이|인공지능|챗봇|챗지피티|챗GPT|GPT|gpt|지피티|로봇|봇|기계)(?:님)?(?:이|가|인|이\s*직접|가\s*직접)?\s*(?:답|대답|상담해|응대|쓰는|쓴|하는\s*(?:거|건)|세요|이세요|신가요|이신가요|야|이야|이에요|예요|에요|인가|입니까|임|죠|이죠|지(?=\s|\?|$)|맞(?:아|나|죠|지|습|음))'
)

_BOT_SELF = re.compile(
    r'\s*(?:(?:혹시|너|넌|너는|이거|지금|그럼|근데|설마)\s+)*인공지능(?:이)?(?:야|에요|예요|세요|신가요|인가요?|임|죠|지|입니까)\s*[?!.~ㅋㅎ]*\s*'
)  # '인공지능'은 과목 이름이기도 하다


def about_bot(kg, sel, utterance):
    """'근데 혹시 사람이 답하는 거예요?' — 챗봇이 누구인지 묻는 말을 챗봇 안내(SERVICE)로 보낸다."""
    q = str(utterance or '')
    if (
        sel.get('route') not in ('OUT_OF_SCOPE', 'NO_EVIDENCE', 'CLARIFY')
        or not WHO.search(q)
        or len(re.sub(r'\s', '', q)) > 25
        or re.search(r'(?:아는|다른|주변|옆|어떤|같은)\s*(?:사람|직원|조교)', q)
        or requirement_rules.said_requirements(kg, q)
        or any(len(c['name']) >= 3 and c['name'] in q for c in kg.courses.values())
        and not _BOT_SELF.fullmatch(q)
    ):
        return
    sel['route_from'] = sel['route']
    sel['route'] = 'SERVICE'
    sel['question_resolved'] = '%s — 이 챗봇에서 사람이 답하는지, 프로그램이 답하는지 묻는다' % q.strip()


def unsaid_status(sel, said, answers):
    """'2026 교육과정으로 전과할 경우 …'처럼 학생도 앞 답도 말하지 않은 신분·전공유형을 질문 풀이에서 뺀다. 이수 내역이 없는 대화에서만."""
    read = str(sel.get('question_resolved') or '')
    if not read or sel.get('질문 대상') is not None:
        return
    told = ' '.join(map(str, [*(said or []), *(answers or [])]))
    new = read
    for status, evidence in STATUS.items():
        if status not in new or re.search(evidence, told):
            continue
        new = re.sub(r'\s*\(\s*%s(?!능력)[^()]{0,12}\)' % status, '', new)
        new = re.sub(
            r'(?:(?:19|20)\d\d(?:학년도)?\s*교육과정(?:으로|에)\s*)?(?<![가-힣])%s(?:(?:할|한|하는|했을)\s*(?:경우|때|학생|상황)(?:에는|에서|에|의|이|은)?|하면)\s*'
            % status,
            '',
            new,
        )
    if new != read and new.strip():
        sel['question_resolved'] = new
        sel['풀이에서 뺀 신분'] = read


def recheck(kg, sel, said, answers=()):
    """고르기가 질문을 어긋나게 읽은 것을 바로잡는 규칙들을 차례대로 부른다. 풀이의 낱말만 바꾸는 것이 먼저, 풀이를 새로 쓰는 것이 뒤다."""
    q = str(said[-1] if said else '')
    told = sel.get('said_credits') or {}
    if (
        sel.get('route') == 'CLARIFY'
        and (told.get('물음') or told.get('물은 구분'))
        and (told.get('들음') or told.get('다 채움'))
    ):
        # '교양 34 전선 45 들었어, 몇 개 더 들어야 졸업해?' — 말한 학점으로 셈이 되면 되묻지 않는다
        sel['route_from'] = 'CLARIFY'
        sel['route'] = 'PERSONAL'
    course_rules.called(kg, sel)
    stale_reading(kg, sel, said)
    unsaid_status(sel, said, answers)
    area_rules.over_area(kg, sel, said)
    course_rules.our_courses(kg, sel, q, said)
    area_rules.unsaid_area(kg, sel, said)
    course_rules.ask_word_names(kg, sel, q)
    requirement_rules.whole_named(kg, sel, q)
    student_type_rules.own_limit(kg, sel, q)
    table_rules.table_said(kg, sel, said)
    course_rules.by_order(kg, sel, q)
    credit_rules.both_rest(kg, sel, q)
    requirement_rules.left_whole(kg, sel, said)
    requirement_rules.left_grad(kg, sel, said)
    left_out(kg, sel, q, answers)
    course_rules.times_said(kg, sel, said)
    student_type_rules.type_back(kg, sel, q, said, answers)
    student_type_rules.outside_major(kg, sel, q)
    area_rules.only_left(kg, sel, q)
    cohort_rules.year_back(kg, sel, q)
    table_rules.by_number(kg, sel, q, said, answers)


_ASKS_ERASE = re.compile(
    r'(?:대화|채팅|기록|내역|내용|톡|질문|답변|이거|지금까지)\S{0,3}\s*(?:좀|다|전부|모두|싹)?\s*(?:지워|삭제|초기화|리셋|없애|날려)'
)

_ARITHMETIC = re.compile(
    r'[A-Za-z0-9.]+(?:[+\-*/×÷xX][A-Za-z0-9.]+)+(?:=|은|는|의)?(?:답|값|정답|결과)?(?:은|는|이|가)?(?:뭐|무엇|얼마|몇|알려|계산)?\S{0,5}'
)

_BARE_QUESTION_WORD = re.compile(
    r'(?:그래서|그럼|근데|저기|음|아니)?(?:총|전부|다|모두|대체|도대체)?(?:몇개|몇번|뭐|뭔데|무엇|언제|왜|어디|누구)(?:이|가|에|야|요|에요|예요|이에요|인가요|인가|이야|죠|지|임|냐|니|인데|서)*'
)


def not_asked(sel, q, first, courses):
    """'기록 다 지워'·'2+3은 뭐야'는 챗봇 안내로, 첫 질문이 '몇 개요?'뿐이면 되묻기로 보낸다. 그렇게 했으면 True."""
    squeezed = flat_no_marks(q)
    if sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE', 'CLARIFY', 'PERSONAL', 'SERVICE'):
        return False
    asks_erase = (
        _ASKS_ERASE.search(q) and len(squeezed) <= 18 and not re.search(r'학점|과목|이수|성적|재수강|수강|학번|F', q)
    )
    asks_sum = (
        _ARITHMETIC.fullmatch(squeezed)
        and not re.search(r'\d[.\-]\d', squeezed)
        and not re.search(r'학점|IM|IH|AL', squeezed)
    )
    if asks_erase or asks_sum:
        if sel['route'] != 'SERVICE':
            sel['route_from'] = sel['route']
        sel.update(
            route='SERVICE',
            nodes=[],
            courses=[],
            slots={},
            slot_quotes={},
            student_condition_records=[],
            credit_observations=[],
            cypher=None,
            cypher_meaning=None,
            list_courses=False,
            course_list_scope='해당없음',
            question_resolved=(
                '대화 기록을 지워 달라는 말이고 학사 질문은 아니다. 챗봇이 말로 지우지는 못하고, 화면의 대화 목록에서 그 대화를 삭제할 수 있다.'
                if asks_erase
                else '학사와 관계없는 계산 문제이고 학사 질문은 아니다. 계산한 값은 쓰지 않고, 학사 질문만 답한다고 알린다.'
            ),
        )
        if asks_erase:
            sel['지워 달라는 말'] = True
        return True
    if first and _BARE_QUESTION_WORD.fullmatch(squeezed):
        sel['route_from'] = sel['route']
        sel.update(
            route='CLARIFY',
            nodes=[],
            courses=[],
            cypher=None,
            cypher_meaning=None,
            list_courses=False,
            course_list_scope='해당없음',
            question_resolved='첫 질문이 "%s"뿐이라 무엇을 묻는지 대상이 없다.' % q.strip(),
        )
        return True
    return False


# '이번 학기 듣는 거 다 따면'
_SAYS_IF_ALL_PASSED = re.compile(
    r'(?:이번|요번)\s*학기[^?.]{0,14}?(?:다|모두|전부|싹)\s*(?:따|통과|패스|이수|들|끝)\S{0,3}면|(?:듣는|듣고\s*있는|수강\s*중인)\s*(?:거|것|과목)\S{0,2}\s*(?:다|모두|전부|싹)\s*(?:따|통과|패스|이수|들|끝)\S{0,3}면'
)

_IF_PASSED = '성적이 아직 없는 과목을 모두 통과했을 때'

_IF_ALL_PASSED = '이번 학기에 듣는 과목을 모두 통과했을 때'


def still_if(user, said):
    """'이번학기 듣는거 다 따면 졸업돼?' 다음의 '뭐가 부족한데' — 앞 질문의 전제를 이어, 모두 통과해도 모자란 요건만 남긴 작성 입력을 돌려준다."""
    q = str(said[-1])
    whole = (user.get('물은 항목') or {}).get('졸업 전체') if isinstance(user.get('물은 항목'), dict) else None
    if (
        len(said) < 2
        or not _SAYS_IF_ALL_PASSED.search(str(said[-2]))
        or not isinstance(whole, dict)
        or len(flat(q)) > 16
        or re.search(r'지금|현재|여태|다음|학기|\d', q)
        or not re.search(r'부족|모자|남|안\s*되|왜|뭐|뭘', q)
    ):
        return user
    lacking, left = whole.get('모자란 요건'), {}
    if not isinstance(lacking, dict):
        return user
    for k, v in lacking.items():
        after_pass = re.search(r'통과(?:하면|해도)\s*([^)]+)\)', str(v))
        if not after_pass:
            return user
        if '채워' in after_pass[1]:
            continue
        left[k] = re.sub(r'\(.*$', '', str(v)).strip() if '그대로' in after_pass[1] else after_pass[1].strip()
    row = {'%s에도 모자란 요건 — 이번에 물은 값' % _IF_ALL_PASSED: left or '없음'}
    out = {k: v for k, v in user.items()}
    out['물은 항목'] = {
        '졸업 전체': row,
        **{k: v for k, v in user['물은 항목'].items() if k not in ('졸업 전체', '요건')},
    }
    out['질문 풀이'] = (
        '%s — 앞 질문 "%s"에 이어, 이번 학기에 듣는 과목을 모두 통과해도 모자란 것이 무엇인지 묻는다. "이번 학기 과목을 모두 통과해도"라고 밝히고 그 값만 답한다'
        % (q.strip(), str(said[-2]).strip())
    )
    return out


def few_of(kg, user, sel, said):
    """'(안 들은 전선 목록) 그중에 두개 들으면 전공은 다 차?' — 말한 개수만큼 더 들었을 때의 학점을, 지금 듣는 과목을 넣은 것과 뺀 것으로 나누어 셈한다."""
    q = str(said[-1])
    m = re.search(
        r'(?:그\s*중|이\s*중|거기|저\s*중)\S{0,2}\s*(?:아무거나\s*)?'
        + COUNT_PATTERN
        + r'\s*(?:개|과목)?\S{0,1}\s*(?:만\s*)?(?:더\s*)?(?:들으면|이수하면|하면|채우면)',
        q,
    )
    rows = (user.get('물은 항목') or {}).get('요건') if isinstance(user.get('물은 항목'), dict) else None
    if not m or not isinstance(rows, dict):
        return user
    kind, credit = _kind_and_credit(kg, user, sel, q)
    if not credit:
        return user
    count = count_word(m[1])
    asked = q[m.end() :]
    if re.search(r'전공(?!\s*선택)', asked) and str(kind).startswith('전공'):
        name = '전공 학점'
    elif re.search(r'전선|전공\s*선택', asked):
        name = '%s 학점' % kind
    else:
        return user
    cell = _credits_with_more(rows.get(name), count, count * credit)
    if not cell:
        return user
    if name == '전공 학점':
        must = (rows[name].get('이 요건 안에서 아직 채워지지 않은 것') or {}).get('전공필수 과목')
        missing = re.search(r'빠진 과목 ([^|]+)', str(must or ''))
        if missing:
            cell['학점과 별도로 남는 것'] = '전공필수 %s' % missing[1].strip()
    sel['몇 과목 더 들었을 때'] = cell
    return dict(
        user,
        **{
            '물은 항목': {'%d과목을 더 들었을 때의 %s — 이번에 물은 값' % (count, name): cell},
            '질문 풀이': '%s — 앞에 나온 과목 가운데 %d과목(과목마다 %s학점)을 더 들으면 %s이 다 차는지 묻는다. 물은 항목의 두 값을 전제와 함께 모두 답한다'
            % (q.strip(), count, credit, name),
        },
    )


def _kind_and_credit(kg, user, sel, q):
    """앞에 나온 과목들의 이수구분과 과목마다의 학점. 과목마다 달라 하나로 정해지지 않으면 (None, None)."""
    picked = [kg.courses[c]['attrs'] for c in sel.get('courses') or [] if c in kg.courses]
    kinds = {a.get('classification') for a in picked}
    credits = [a.get('credits') for a in picked if '.' not in str(a.get('year'))]
    if not credits:  # '거기서 세개 더 들으면 전선은 채워져?' — 고르기가 과목은 적지 않고 이수구분만 고른 때
        kind = '전공선택' if re.search(r'전선|전공\s*선택', q + str(user.get('질문 풀이') or '')) else None
        kinds = {kind}
        credits = [
            c['attrs'].get('credits')
            for c in kg.courses.values()
            if kind
            and c['attrs'].get('classification') == kind
            and '.' not in str(c['attrs'].get('year'))
            and c['attrs'].get('credits')
        ]
    if len(set(credits)) != 1 or len(kinds) != 1:
        return None, None
    return kinds.pop(), credits[0]


def _credits_with_more(row, count, plus):
    """요건 줄(지금 학점·기준)에 plus학점을 더한 셈 — {전제: '45 + 6 = 51학점, 기준 57학점을 …'}. 줄을 읽을 수 없으면 None."""
    if not isinstance(row, dict):
        return None
    need, now = (re.search(p, str(row.get('지금'))) for p in (r'기준 (\d+)학점', r'학생 (\d+)학점'))
    passed = re.search(r'학생 (\d+)학점', str(row.get(_IF_PASSED) or ''))
    if not need or not now:
        return None

    def total(have):
        after = have + plus
        verdict = '채움' if after >= int(need[1]) else '채우지 못함(%d학점 모자람)' % (int(need[1]) - after)
        return '%d + %d = %d학점, 기준 %s학점을 %s' % (have, plus, after, need[1], verdict)

    if not passed or passed[1] == now[1]:
        return {'성적이 나온 과목만 세고 %d과목(%d학점)을 더 이수하면' % (count, plus): total(int(now[1]))}
    return {
        '지금 듣는 과목까지 모두 통과하고 %d과목(%d학점)을 더 이수하면' % (count, plus): total(int(passed[1])),
        '지금 듣는 과목을 빼고(성적이 나온 과목만) %d과목(%d학점)을 더 이수하면' % (count, plus): total(int(now[1])),
    }


def group(user):
    """'물은 항목' 가운데 전공필수·전공선택으로 나눈 과목 목록 — (칸 이름, 전공필수 과목들, 전공선택 과목들). 없으면 None."""
    asked = user.get('물은 항목')
    for key, value in (asked or {}).items() if isinstance(asked, dict) else ():
        if isinstance(value, dict):
            must, elective = (
                next((x for name, x in value.items() if name.startswith(kind)), None)
                for kind in ('전공필수', '전공선택')
            )
            if isinstance(must, list) and isinstance(elective, list) and must and elective:
                return key, must, elective
    return None


def courses_pointed_at(kg, sel, said, judged=None, left=False):
    """이번 말이 가리키는 과목: 이번 말에 나온 이름 → 앞 질문에 나온 이름 → 앞 답에 나온 과목. left면 아직 이수하지 않은 것만."""
    by_name, passed = course_rules.by_name(kg), transcript_rules.passed_names(judged)

    def keep(courses):
        return [c for c in courses if not left or c['name'] not in passed]

    named = keep(course_rules.courses_named_or_short(kg, said[-1]))
    if named:
        return named
    if not POINT.search(said[-1]):
        return []
    previous = said[-2] if len(said) > 1 else ''
    before = keep(course_rules.courses_named_or_short(kg, previous))
    if before:
        return before
    answered = keep([by_name[n] for n in sel.get('가까운 답의 과목') or [] if n in by_name])
    if re.search(r'전필|필수', previous):
        return [c for c in answered if course_rules.kind_of(c) == '전공필수'] or answered
    if re.search(r'전선|전공\s*선택', previous):
        return [c for c in answered if course_rules.kind_of(c) == '전공선택'] or answered
    return answered


def claims(kg, i):
    """그래프 항목에 적힌 주장들. 없으면 빈 목록."""
    return kg.claims.get(i) or []
