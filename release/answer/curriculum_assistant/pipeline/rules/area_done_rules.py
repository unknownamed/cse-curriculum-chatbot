"""교양 영역이 채워졌는지, 더 들은 학점이 어디로 가는지('균교는 영역별로 하나씩만 들으면 끝이야?', '체육도 균교로 쳐줘?').

기준값과 영역 이름은 그래프에서 읽고, 셈은 학생이 말한 과목이나 성적표(judged)로 한다.
차례: 성적표 없이 답하는 규칙 → 성적표가 있어야 하는 규칙. 다른 파일은 area_rules를 거쳐 부른다."""

import re
from decimal import Decimal

from ..understanding import credit_observations
from . import requirement_rules, transcript_rules
from .shared import (
    ANSWER_FIRST,
    COUNT_PATTERN,
    COUNT_WORDS_ALL,
    KIND_ABBREVIATIONS,
    MUST,
    SPORT,
    WHAT_TAKE,
    add_row,
    answer_with,
    area_key,
    count_word,
    courses_in_order,
    credit_cap,
    credit_sum,
    decimal_text,
    flat,
    is_judged,
    number_or_zero,
    number_text,
    ordinary,
    put_row,
    requirement_rows,
    with_josa,
)

# 영역마다 하나씩 들을 때

EACH = '영역마다 하나씩 들었을 때'

_EACH = re.compile(
    r'(?:하나|한\s*(?:과목|개)|1\s*(?:과목|개))\s*씩|영역\s*(?:별|마다|당)\S{0,2}\s*(?:딱\s*)?(?:하나|한\s*(?:과목|개)|1\s*(?:과목|개))\s*(?:만|이면|면)'
)

_AREA_WORD = {'한': 1, '두': 2, '세': 3, '네': 4}


def _with_unit(credits):
    """'3학점'."""
    return decimal_text(Decimal(str(credits))) + '학점'


def each_area(kg, note, sel):
    """'균교는 영역별로 하나씩만 들으면 끝이야?', '(테니스 1학점 …) 나머지 세 영역은 3학점짜리 하나씩 들으면 딱 맞나' — 영역마다 1과목씩 들었을 때의 학점을 기준과 견준다.
    영역별 과목 수 요건을 고른 질문만. 기준값은 그래프, 과목 학점은 질문과 대화에 나온 과목에서 읽는다."""
    question = str(note.get('질문') or '')
    if (
        '이수 내역' in note
        or not _EACH.search(question)
        or not re.search(r'끝|되|돼|된|충분|채워|채우|맞|다\s|괜찮|해결|넘', question)
    ):
        return note
    found = next((x for x in (_per_area_requirement(kg, n) for n in sel.get('nodes') or []) if x), None)
    if not found:
        return note
    name, least, area_count = found
    credits_each = re.search(
        r'(?<!\d)(\d)\s*학점\s*(?:짜리)?\s*(?:과목|수업)?\s*(?:으로|로|을|를)?\s*(?:하나|한\s*(?:과목|개)|1\s*(?:과목|개))\s*씩',
        question,
    )
    if len(re.findall(r'\d+\s*학점', question)) > (1 if credits_each else 0):
        return note  # '하나씩 다 들었는데 합치면 10학점이야' — 학생이 합계를 말한 것은 숫자 비교가 다룸
    row = {
        '계산': EACH,
        '답': '%s 영역마다 1과목씩만으로 끝이 아니라 %s을 합쳐 %s 이상도 함께 채워야 함'
        % (name, name, _with_unit(least)),
        '영역 수': area_count,
    }
    plan = _plan_one_each(kg, note, sel, name, area_count) if credits_each else None
    if plan:
        already, areas = plan
        each = int(credits_each[1])
        total = sum((Decimal(str(c['attrs']['credits'])) for c in already), Decimal(0)) + areas * each
        row['학점 합'] = '%s%d영역 × %d학점 = %s' % (
            ''.join('%s %s + ' % (c['name'], _with_unit(c['attrs']['credits'])) for c in already),
            areas,
            each,
            _with_unit(total),
        )
        if total < least:
            compared = '기준 %s 이상보다 %s 모자람(영역은 모두 채우지만 학점이 부족)' % (
                _with_unit(least),
                _with_unit(least - total),
            )
        else:
            compared = '기준 %s 이상을 채움' % _with_unit(least)
        row['답'] = '%s — %s' % (row['학점 합'], compared)
        if total < least:  # 결론이 뒤에 있으면 '네'로 시작한 뒤 모자란다고 쓴다
            row['답'] = '아니요, %s 모자람 — %s. %s' % (_with_unit(least - total), row['학점 합'], compared)
    return put_row(note, row)


def _per_area_requirement(kg, node):
    """영역별 과목 수 요건이면 (영역 묶음의 이름, 묶음의 최소 학점, 영역 수). 아니면 None."""
    attrs = (kg.nodes.get(node) or {}).get('attrs') or {}
    if (
        (kg.nodes.get(node) or {}).get('kind') != '요건'
        or attrs.get('unit') != '과목'
        or '영역별' not in str(attrs.get('op'))
    ):
        return None
    homes = list(kg.sources(node, '요건'))
    credits = [
        kg.nodes[r]['attrs']
        for home in homes
        for r in kg.targets(home, '요건')
        if kg.nodes[r]['attrs'].get('unit') == '학점' and kg.nodes[r]['attrs'].get('op') == '이상'
    ]
    areas = [x for home in homes for x in kg.targets(home, '구성') if kg.nodes[x]['kind'] == '영역']
    if not credits or not areas:
        return None
    return kg.name(homes[0]), Decimal(str(credits[0]['value'])), len(areas)


def _plan_one_each(kg, note, sel, name, area_count):
    """'나머지 세 영역은 3학점짜리 하나씩' → (이미 들은 과목들, 하나씩 들을 영역 수). 말한 것만으로 셈할 수 없으면 None."""
    question = str(note.get('질문') or '')
    said = re.search(r'(?:(나머지|남은)\s*)?(한|두|세|네|[1-4])\s*(?:개\s*)?영역', question)
    if said:
        areas, says_rest = _AREA_WORD.get(said[2]) or int(said[2]), bool(said[1])
    else:
        areas, says_rest = area_count, bool(re.search(r'나머지|남은|다른\s*영역', question))
    if areas == area_count and not says_rest:
        return [], areas
    already = _courses_told(kg, note, sel, name)
    if not said:  # '테니스 들었는데 나머지는 3학점짜리 하나씩' — 말한 과목의 영역 수를 뺀 나머지
        done = {c['attrs'].get('area') for c in already}
        areas = area_count - len(done) if len(done) == len(already) else area_count
    if not already or len(already) != area_count - areas:
        return None  # 채운 영역 수와 말한 과목 수가 다르면 셈하지 않는다
    return already, areas


def _courses_told(kg, note, sel, name):
    """이번 질문과 앞 두 질문에 이름이 나온 이 구분의 과목."""
    before = note.get('앞 대화')
    turns = (before.get('턴') or [])[-2:] if isinstance(before, dict) else []
    told = '%s %s %s' % (
        ' '.join(str(t.get('질문') or '') for t in turns),
        str(note.get('질문') or ''),
        ' '.join(str(x.get('언급') if isinstance(x, dict) else x) for x in sel.get('mentions') or []),
    )
    named = [
        c
        for c in kg.courses.values()
        if c['attrs'].get('classification') == name and len(c['name']) >= 2 and c['name'] in told
    ]
    return [c for c in named if not any(c['name'] != other['name'] and c['name'] in other['name'] for other in named)]


# 말한 영역으로 끝났는지


def _balance(kg):
    """영역마다 1과목 이상이 필요한 교양 묶음(균형교양) → (이름, 영역들, 최소 학점)."""
    for i, node in kg.nodes.items():
        areas = [x for x in kg.targets(i, '구성') if kg.nodes[x]['kind'] == '영역'] if node['kind'] == '영역' else []
        if len(areas) < 2:
            continue
        own = [kg.nodes[r]['attrs'] for r in kg.targets(i, '요건')]
        if any(a.get('unit') == '과목' and '영역별' in str(a.get('op')) for a in own):
            least = next((a['value'] for a in own if a.get('unit') == '학점' and a.get('op') == '이상'), None)
            return node['name'], areas, least
    return None


_AREA = (
    (r'디지털\s*커뮤니케이션|디지털커뮤|디지털|디커', 0),
    (r'인문\s*예술|인문', 1),
    (r'사회\s*(?:와|과)?\s*문화|사회', 2),
    (r'자연\s*[·,]?\s*과학(?:\s*[·,]?\s*기술)?(?:의?\s*이해)?|과학\s*기술(?:의?\s*이해)?|자연|과학', 3),
)

_SAY = re.compile('|'.join('(?P<a%d>%s)' % (i, p) for p, i in _AREA))

_HEARD = re.compile(r'들었|들음|들은|이수했|이수함|이수한|수강했|했(?:어|음|는데|고)|들어서|들어놨')

_NOT_HEARD = re.compile(
    r'(?:안|못|덜)\s*(?:들|이수|했)|미이수|남[았은음]|비었|빼고|제외|말고|아직|들으면|들을|들어야|예정|듣는\s*중|수강\s*중'
)

_DONE_ASK = re.compile(
    r'끝|완료|클리어|충족|채운|채웠|다\s*(?:된|됐|찬|참|함|한)|(?:된|됐)\s*(?:거|건)|(?:되|돼|될|차|찼)\S{0,3}\s*[?？]|맞[지죠나아]|괜찮'
)


def _areas_said(kg, said):
    """들었다고 말한 균형교양 영역 → ({영역 번호: 과목 수}, 과목마다 학점). 한 토막이라도 알아듣지 못하면 None."""
    counts, credits_each = {}, None
    for text in map(str, said):
        ends = [m.end() for m in _HEARD.finditer(text)]
        if not ends:
            continue
        text, rest = (
            text[: ends[-1]],
            text[ends[-1] :],
        )  # 들었다고 말한 데까지만('… 들었는데 뭐 더 들어야 돼'의 뒤는 물음)
        hits = list(_SAY.finditer(text))
        if not hits:
            continue
        if (
            _SAY.search(rest)
            and _NOT_HEARD.search(rest)
            or _NOT_HEARD.search(re.sub(r'(?:안|못)\s*들었(?:나|는지)', '', text))
            or re.search(r'친구|선배|후배|편입|면제|F\b|재수강|만약|치면|가정', text)
            or courses_in_order(kg, text)
        ):
            return None
        each = re.search(r'(\d)\s*학점\s*(?:씩|짜리)', text + rest)
        credits_each = int(each[1]) if each else credits_each
        for i, m in enumerate(hits):
            area = int(m.lastgroup[1])
            until_next = text[m.end() : hits[i + 1].start() if i + 1 < len(hits) else len(text)]
            count = re.search(
                r'(?<!\d)' + COUNT_PATTERN + r'\s*(?:개|과목)|(?<![가-힣])(하나|둘|셋|넷|다섯)(?![가-힣])', until_next
            )
            counts[area] = max(counts.get(area, 0), count_word(count[1] or count[2]) if count else 1)
    return (counts, credits_each) if counts else None


def finished(kg, note, sel, said):
    """'인문예술 2개랑 자연과학 1개 들었어' → '하나 더 들으면 12학점이니까 끝?' — 들었다고 말한 영역을 세어 균형교양이 끝났는지 답한다."""
    group, question = _balance(kg), str(said[-1])
    if (
        not group
        or not ordinary(kg, sel)
        or not _DONE_ASK.search(question)
        or re.search(r'졸업|전공|기초|기교|확대|총\s*학점', question)
        or not re.search(r'균형|균교|영역', ' '.join(map(str, said[-4:])))
    ):
        return note
    name, areas, least = group
    heard = _areas_said(kg, said)
    more = re.search(
        r'(?<![가-힣\d])'
        + COUNT_PATTERN
        + r'\s*(?:과목|개|영역)?\s*(?:만\s*)?(?:더\s*)?(?:들으면|이수하면|채우면|하면)|'
        + COUNT_PATTERN
        + r'\s*(?:개|과목)?\s*더',
        re.sub(r'\d\s*학점\s*짜리\s*', '', question),
    )
    if not heard or not more and re.search(r'들으면|이수하면|채우면', question):
        return note
    counts, credits_each = heard
    adding = count_word(more[1] or more[2]) if more else 0
    names = [kg.nodes[a]['name'] for a in areas]
    empty = [area_name for i, area_name in enumerate(names) if i not in counts]
    listed = '%s %d개 영역' % ('·'.join(names[i] for i in sorted(counts)), len(counts))
    done = len(empty) <= adding
    if done:
        text = _finished_text(said, listed, empty, counts, credits_each, adding, least)
        if not text:
            return note
    else:
        text = '아직 끝난 것이 아님 — 말씀하신 과목은 %s뿐이라, %s%s 영역이 비어 있음. 영역마다 1과목 이상이어야 하므로 %s 최소 %d과목을 더 들어야 함' % (
            listed,
            '%d과목을 더 들어도 %d개 영역이 남음. 지금 ' % (adding, len(empty) - adding) if adding else '',
            '·'.join(empty),
            '이 영역들에서' if len(empty) > 1 else '이 영역에서',
            len(empty),
        )
    sel['균형교양이 끝났는지'] = {'끝남': done, '답': text}
    out = _without_compared(note, None if done else name)
    out['질문 풀이'] = '%s — 말한 과목으로 %s 끝나는지 묻는다. "계산"의 답을 첫 문장의 결론으로 쓴다' % (
        question.strip(),
        with_josa(name, '이', '가'),
    )
    return put_row(out, {'계산': '학생이 말한 과목으로 본 %s' % name, '답': text, '전제': '말씀하신 내용이 맞다면'})


def _finished_text(said, listed, empty, counts, credits_each, adding, least):
    """영역이 모두 차는 때의 답. 학점을 알 수 없거나 모자라면, 또는 다 찬 뒤에 더 듣는다는 말이면 None."""
    before = ' '.join(map(str, said[:-1] if adding else said))
    told = re.search(r'(\d+)\s*학점', re.sub(r'\d\s*학점\s*(?:씩|짜리)', '', before))
    if credits_each:
        now = credits_each * sum(counts.values())
    elif told:
        now = int(told[1])
    else:
        return None
    total = now + (credits_each or 3) * adding
    if total < least or adding and not empty:
        return None
    return '%s — 말씀하신 과목이 %s이고 %s합쳐 %d학점으로 %s학점 이상과 4개 영역을 모두 채움' % (
        '%s 영역에서 %d학점짜리로 들으면 끝남' % ('·'.join(empty), credits_each or 3) if empty else '끝남',
        listed,
        '이것까지 ' if adding else '',
        total,
        least,
    )


def _without_compared(note, name):
    """'자료에서 찾지 못한 이름'과, name을 주면 그 요건의 비교 행을 뺀 작성 입력. 남은 비교 행이 없으면 '처리'도 뺀다."""
    out = {k: v for k, v in note.items() if k != '자료에서 찾지 못한 이름'}
    if name and isinstance(out.get('프로그램이 확정한 값'), list):
        out['프로그램이 확정한 값'] = [
            r for r in out['프로그램이 확정한 값'] if not (isinstance(r, dict) and r.get('요건') == name)
        ]
    if not out.get('프로그램이 확정한 값'):
        out.pop('프로그램이 확정한 값', None)
        out.pop('처리', None)
    return out


def few_areas(kg, user, sel, said, judged):
    """'(균형교양을 한 영역에서 12학점 다 들어도 되나) 두 과목씩 두 영역은' — 네 영역이 모두 필요하다고 답한다."""
    question = said[-1]
    m = re.search(r'(한|하나|두|둘|세|셋|[1-3])\s*(?:개\s*)?영역', question)
    if (
        not m
        or judged
        or not re.search(r'균형\s*교양|균교', ' '.join(said[-2:]) + str(sel.get('question_resolved')))
        or re.search(r'면제|편입|부족|남|안\s*들었|동시|겹|나머지|다른|하나씩|한\s*과목씩\s*네', question)
        or len(flat(question)) > 26
        or not re.search(r'과목\s*씩|만|몰아|다\s*들|학점', question)
    ):
        return user
    count = {'한': 1, '하나': 1, '두': 2, '둘': 2, '세': 3, '셋': 3}.get(m[1]) or int(m[1])
    return answer_with(
        user,
        '균형교양을 %d개 영역에서만 들어도 되는지' % count,
        '안 됨 — 4개 영역(디지털커뮤니케이션, 인문예술, 사회와문화, 자연과학기술의이해)에서 영역마다 1과목 이상 들어야 해서 나머지 %d개 영역이 빔. 학점은 합해서 12학점 이상'
        % (4 - count),
        '%d개 영역에서만 들으면 균형교양 요건이 채워지는지 묻는다' % count,
    )


# 영역에 대한 규정

_WHERE = re.compile(
    r'어디(?:로|에)|어느\s*(?:칸|쪽|영역|학점|구분|걸로|거로)|(?:뭐|뭘|무엇|무슨\s*학점|어떤\s*학점)(?:으)?로|어떻게\s*(?:쳐|처리|인정|계산|되)'
)

_OVER = re.compile(r'더\s*(?:들|이수|수강)|추가로|초과|넘[으는긴겨]|남는|남은|넘치')


def overflow(kg, note, sel, said):
    """'균형교양 12학점 채웠는데 하나 더 들으면 어디로 들어가나' — 교양 잔여학점에 들어간다고 답한다(졸업 잔여학점이 아니다)."""
    question = str(said[-1])
    rest = 'R.GE.REMAIN'
    if (
        rest not in kg.nodes
        or not _WHERE.search(question)
        or not _OVER.search(question)
        or re.search(r'전공|타과|다른\s*과|42|상한|표|적혀|나와|쪽', question)
        or not ordinary(kg, sel)
    ):
        return note
    text = flat(question + ' ' + str(note.get('질문 풀이') or ''))
    text = text.replace('균교', '균형교양').replace('기교', '기초교양')
    kind = next((k for k in ('균형교양', '기초교양', '확대교양') if k in text), None)
    fillers = next((c['값'] for c in kg.claims.get(rest) or [] if c.get('관계') == '채울 수 있는 구분'), [])
    if not kind or kind not in fillers:
        return note
    cap = credit_cap(kg)
    return put_row(
        note,
        {
            '계산': '%s 기준을 채운 뒤 더 들은 %s 학점이 들어가는 곳' % (kind, kind),
            '답': '교양 잔여학점 %s학점(교양 34학점 가운데 기초교양·균형교양 기준을 뺀 나머지)에 들어감. 교양 잔여학점은 %s으로 채움'
            % (kg.nodes[rest]['attrs']['value'], '·'.join(fillers))
            + (', 교양 전체는 %s학점까지 인정' % cap if cap else ''),
            '아닌 것': '졸업 잔여학점은 자유선택 교과목으로 채우는 다른 칸임',
        },
    )


_BOTH_TOOK = re.compile(
    r'(?:둘|셋)\s*다\s*(?:들|이수|수강|하면)|(?:두|세|2|3)\s*(?:개|과목)\s*(?:다|모두|전부)?\s*(?:들|이수|수강)|여러\s*(?:개|과목)\s*(?:들|이수|수강)'
)


def _pick_one_areas(kg, nodes):
    """고른 항목에 딸린 '여러 과목 가운데 1과목' 묶음의 영역들 → [(영역, 최소 학점)]."""
    out = []
    for n in nodes:
        groups = [
            n,
            *kg.targets(n, '필수 이수'),
            *(t for area in kg.sources(n, '요건') for t in kg.targets(area, '필수 이수')),
        ]
        for group in groups:
            node = kg.nodes.get(group) or {}
            if node.get('kind') != '과목 묶음' or node['attrs'].get('choose') != 1:
                continue
            for area in kg.sources(group, '필수 이수'):
                own = [kg.nodes[r]['attrs'] for r in kg.targets(area, '요건')]
                least = [a['value'] for a in own if a.get('unit') == '학점']
                if kg.nodes[area]['kind'] == '영역' and least and (area, least[0]) not in out:
                    out.append((area, least[0]))
    return out


def over_choice(kg, sel, utterance):
    """'(AI융합기초 두 과목) 둘 다 들으면 둘 다 기교로 쳐주나' — 1과목만 고르는 영역이면 더 들은 과목이 세어지는 곳(교양 잔여학점과 그 규정)도 근거로 고른다."""
    if (
        sel.get('질문 대상') in ('본인 기록', '둘 다')
        or sel.get('route') != 'LOOKUP'
        or not _BOTH_TOOK.search(str(utterance or ''))
    ):
        return
    nodes = sel.get('nodes') or []
    areas = _pick_one_areas(kg, nodes)
    rest = (requirement_rules.rows_of(kg).get('교양 잔여학점') or [])[:1]
    picked = [a for a, _least in areas]
    others = [
        n
        for n in nodes
        if (kg.nodes.get(n) or {}).get('kind') == '영역'
        and n not in picked
        and any(kg.nodes[r]['attrs'].get('unit') == '학점' for r in kg.targets(n, '요건'))
        and not any(a in kg.targets(n, '구성') for a in picked)
    ]
    if len(areas) != 1 or not rest or others:
        return  # '미래설계랑 AI융합기초 둘 다 들어야 해?'는 서로 다른 필수 영역
    sel['택1 영역에서 더 들음'] = (areas[0], rest[0])
    sel['nodes'] = list(dict.fromkeys([*nodes, *rest, *kg.targets(rest[0], '세부 규정')]))


_LOST = r'(?:버려|버리|날아|날라|날리|없어|사라|소용|의미\s*없|인정|쳐\s*(?:줘|주))'

_EXCESS_ASK = re.compile(
    r'(?:남는|넘는|넘은|넘긴|넘친|넘치는|초과(?:한|된|하는|분)?)\S{0,3}\s*(?:\d{1,2}\s*(?:학점)?\S{0,2}\s*|(?:거|건|것|게|학점|부분)\S{0,2}\s*)?[^?]{0,10}?(?:'
    + _LOST[3:-1]
    + r'|어디|들어가|옮|잔여|빠|어떻게\s*(?:돼|되|처리|계산|인정)|(?:무슨|어느)\s*학점)|(?:남은|나머지)\S{0,2}\s*(?:\d{1,2}\s*(?:학점)?\S{0,2}\s*|(?:거|건|것|게|학점|부분)\S{0,2}\s*)?(?:그냥\s*|다\s*)?(?:'
    + _LOST[3:-1]
    + r'|어디(?:로|에)\s*(?:들어가|가|쓰|쳐|계산|인정|넣|포함)|(?:교양\s*)?잔여\S{0,4}\s*(?:들어가|가|넘어가|쳐|인정|채))'
)

_AREA_SUM = re.compile(
    r'(균형\s*교양|균교|기초\s*교양|기교)(?:은|는|이|가|을|를|도|만|에서|으로|로)?\s*(?:(?:총|이미|벌써|다\s*해서|합쳐서?)\s*)*(\d{1,2})(?!\s*(?:과목|개|영역|\d))'
)

_GE_SUM = re.compile(
    r'(?<![가-힣])교양(?:은|는|이|가|을|를|도|만)?\s*(?:(?:총|이미|벌써|다\s*해서|합쳐서?)\s*)*(\d{2})(?!\s*(?:과목|개|영역|\d))'
)


def over_area(kg, sel, said):
    """'균교 13인데 남는 1은 버려지는 거?' — 기초·균형교양의 기준을 넘긴 학점은 교양 잔여학점을 채운다는 근거와 값을 고르기 결과에 넣는다.
    말한 교양이 상한(42학점)을 넘거나 넘을 만큼이면 넣지 않는다(상한을 넘긴 학점은 졸업학점에 들어가지 않는다). '남은 거 어디서 들어야 돼?'는 더 들을 것을 물은 말이라 다루지 않는다."""
    question = str(said[-1] if said else '')
    if (
        sel.get('질문 대상') in ('본인 기록', '둘 다')
        or sel.get('route') not in ('LOOKUP', 'PERSONAL', 'NO_EVIDENCE')
        or not _EXCESS_ASK.search(question)
        or re.search(r'상한|42|전공|졸업\s*잔여|자유\s*선택|(?:들어|채워|이수해)야', question)
        or credit_observations.basis(kg, sel)['kind'] != 'current'
    ):
        return
    rows = requirement_rules.rows_of(kg)
    need = {kind: (rows.get(kind + ' 학점') or [])[:1] for kind in ('기초교양', '균형교양')}
    rest = (rows.get('교양 잔여학점') or [])[:1]
    told = _area_credits_told(question, said)
    if not told or not rest or not all(need.values()):
        return
    least = {kind: kg.nodes[row[0]]['attrs'].get('value') for kind, row in need.items()}
    over = [(kind, credits) for kind, credits in told.items() if least.get(kind) and credits > least[kind]]
    cap = credit_cap(kg)
    if (
        not over
        or cap
        and (
            sum(max(least[kind], told.get(kind, 0)) for kind in least) > cap
            or any(int(x) > cap for text in said for x in _GE_SUM.findall(str(text)))
        )
    ):
        return
    cap_node = kg.by_role('credit_cap')
    about_cap = {cap_node, *kg.targets(cap_node, '세부 규정')} if cap_node else set()
    sel['nodes'] = list(
        dict.fromkeys(
            [
                *(i for i in sel.get('nodes') or [] if i not in about_cap),
                *(need[kind][0] for kind, _credits in over),
                *rest,
                *kg.targets(rest[0], '세부 규정'),
            ]
        )
    )
    sel['route'] = 'LOOKUP'
    sel['넘긴 구분 학점'] = {
        '계산': '%s 기준을 넘긴 학점이 쓰이는 곳' % '·'.join(kind for kind, _credits in over),
        '답': '버려지지 않음 — %s은 교양 잔여학점(%s학점 이상)을 채우는 데 들어감%s'
        % (
            ', '.join(
                '%s %d학점 가운데 기준 %s학점을 넘긴 %s학점' % (kind, credits, least[kind], credits - least[kind])
                for kind, credits in over
            ),
            kg.nodes[rest[0]]['attrs'].get('value'),
            '. 교양은 모두 합쳐 %s학점까지 졸업학점으로 인정됨' % cap if cap else '',
        ),
    }


def _area_credits_told(question, said):
    """말한 기초·균형교양의 학점 {구분: 학점}. 이번 질문이 교양을 말하지 않았으면 바로 앞 질문에서 읽는다."""
    here = _AREA_SUM.search(question) or len(said) < 2 or re.search(r'교양|균교|기교', question)
    out = {}
    for m in _AREA_SUM.finditer(question if here else str(said[-2])):
        kind = re.sub(r'\s', '', m[1])
        out[KIND_ABBREVIATIONS.get(kind, kind)] = int(m[2])
    return out


def nth_area(kg, note, sel, q):
    """권장 교과목 표의 '균형교양(4영역)'이 무엇인지 — 영역 개수가 아니라 1쪽 표의 영역 번호라고 답한다(그 과목들이 속한 영역으로 확인)."""
    m = re.search(r'균형\s*교양\S{0,2}\s*\(?\s*([1-4])\s*영역', q)
    group = _balance(kg)
    if not m or not group or not re.search(r'표|권장|적혀|써\s*있|쓰여', q) or 'CS.RECOMMENDED' not in kg.nodes:
        return note
    area = group[1][int(m[1]) - 1]
    inside = [
        kg.nodes[c]['name']
        for c in kg.targets('CS.RECOMMENDED', '포함')
        if c in kg.nodes and area in kg.targets(c, '속함')
    ]
    if not inside:
        return note
    out = put_row(
        note,
        {
            '계산': "권장 교과목 표의 '균형교양(%s영역)'이 가리키는 영역" % m[1],
            '답': '균형교양의 %s번째 영역인 %s(영역이 %s개라는 뜻이 아님)' % (m[1], kg.nodes[area]['name'], m[1]),
            '그렇게 적힌 과목': inside,
        },
    )
    if re.search(r'영역(?:인|에\s*(?:드는|속한|있는))?\s*(?:건|거|것|과목)', q):
        return out  # 과목을 물음
    out['질문 풀이'] = (
        "권장 교과목 표에 '균형교양(%s영역)'이라고 적힌 것이 균형교양의 어느 영역을 가리키는지 묻는다" % m[1]
    )
    return out


def old_area(kg, note, sel, said):
    """'19학번인데 균형교양 영역별로 들어야 돼?' — 이전 학번에게 교양 영역 요건이 걸리는지 19쪽 경과조치로 답한다.
    2002~2020은 이수 의무 면제, 2021~2025는 영역에 대한 내용이 없어 확인되지 않는다."""
    question = str(said[-1])
    year = (credit_observations.basis(kg, sel) or {}).get('year') or (sel.get('slots') or {}).get('admission_year')
    if not isinstance(year, int) or not re.search(r'영역|기초\s*교양|균형\s*교양|균교|기교', question):
        return note
    exempt = any(
        c.get('관계') == '이수 의무' and c.get('값') is False and '균형교양' in str(c.get('세부'))
        for c in kg.claims.get('RU.T2002_2020') or []
    )
    if exempt and 2002 <= year <= 2020 and MUST.search(question) and not WHAT_TAKE.search(question):
        out = put_row(
            note,
            {
                '계산': '%d학번이 기초교양·균형교양을 이수해야 하는지' % year,
                '답': '이수 의무가 면제됨(19쪽 2002~2020 경과조치: 기초교양 및 균형교양 이수 의무 면제). 영역별로 1과목씩 들어야 할 의무도 없음',
            },
        )
        out['질문 풀이'] = '%s — "계산"의 답을 첫 문장의 결론으로 쓴다' % question.strip()
        return out
    if (
        not 2021 <= year <= 2025
        or not (MUST.search(question) or re.search(r'그대로|적용|똑같', question))
        or re.search(r'26\s*(?:년|학년도)?\s*(?:교육\s*과정|기준)(?:으로|이면|에선)', question)
    ):
        return note
    if year <= 2024 and any(
        '영역' in str(c.get('세부')) for c in kg.claims.get('RU.T2021_2024') or [] if c.get('해결') == '정함'
    ):
        return note
    in_rules = (
        '이 학번 구간(2021~2024)의 교양·전공 학점만 있고 영역별 이수에 대한 내용이 없음'
        if year <= 2024
        else '이 학번에 대한 내용이 없음'
    )
    return put_row(
        note,
        {
            '계산': '%d학번에게 균형교양·기초교양의 영역별 이수 요건이 적용되는지' % year,
            '답': '이 자료로는 확인되지 않음 — 1쪽의 영역별 이수 요건은 %s 교육과정의 것이고, 19쪽 경과조치에는 %s'
            % (kg.curriculum['연도'], in_rules),
        },
    )


def sport_ge(kg, user, sel, said, judged):
    """'체육도 균교로 쳐줘?', '교양 2는 체육 두개로 때워도 돼?' — 체육 과목은 모두 균형교양 인문예술 영역이라 인정된다고 답한다. 성적표가 있으면 더 들은 뒤의 교양 학점도."""
    question = said[-1]
    if (
        not SPORT.search(question)
        or not re.search(r'쳐|인정|때[우워]|채[우워운]|되|돼|들어가', question)
        or re.search(r'전공|전필|전선|자유|동아리|학수번호', question)
        or any(SPORT.search(c['name']) and flat(c['name']) in flat(question) for c in kg.courses.values())
    ):
        return user
    courses = [c for c in kg.courses.values() if c['attrs'].get('related_department') == '체육']
    if not courses or not all(
        '균형' in str(c['attrs'].get('classification')) and '인문예술' in area_key(c['attrs'].get('area'))
        for c in courses
    ):
        return user
    credits = sorted({number_text(c['attrs'].get('credits') or 0) for c in courses})
    return answer_with(
        user,
        '체육 과목이 균형교양으로 인정되는지',
        '인정됨 — 체육 과목 %d개는 모두 균형교양 인문예술 영역이고 %s학점임. 영역마다 1과목 이상이면 되고 3학점이 아니어도 인정되므로 체육 한 과목으로 인문예술 영역이 채워짐. 균형교양 12학점 이상과 나머지 세 영역은 따로 채워야 함'
        % (len(courses), '·'.join(credits)),
        '체육 과목으로 교양을 채울 수 있는지 묻는다',
        **(_general_with_sports(kg, judged, question, credits) if judged and is_judged(judged) else {}),
    )


def _general_with_sports(kg, judged, question, credits):
    """이 학생의 교양 학점과, 말한 수만큼 체육 과목을 더 들었을 때의 교양 학점. credits: 체육 과목의 학점 종류."""
    general = requirement_rows(judged[0])['교양 학점']
    out = {
        '학생의 교양': '교양 학점 %s(기준 %s)%s'
        % (
            general['학생'],
            general['기준'],
            ', %s학점 모자람' % number_text(general['부족']) if general.get('부족') else '',
        )
    }
    m = re.search(r'(하나|한|둘|두|셋|세|[1-5])\s*(?:개|과목)', question)
    if not m:
        return out
    count = COUNT_WORDS_ALL.get(m[1]) or int(m[1])
    after = transcript_rules.judge_again(kg, judged, [('균형교양-인문예술', float(credits[0]))] * count)
    general = requirement_rows(after)['교양 학점']
    name = '체육 %d과목(1학점짜리로 보면)을 더 들으면' if len(credits) > 1 else '체육 %d과목을 더 들으면'
    out[name % count] = '교양 학점 %s(%s)%s' % (
        general['학생'],
        '채움' if not general.get('부족') else '%s학점 모자람' % number_text(general['부족']),
        '. 졸업학점은 %s' % credit_sum(after, '졸업학점'),
    )
    return out


# 성적표가 있는 대화

_CREDIT_ONLY = re.compile(r'^(?:그럼|그러면|근데)?학점(?:은|도)?(?:요|다차|다차요)?[?？~.]*$')

_FILL_ASK = re.compile(r'다\s*(?:차|채|끝|충족|되|돼)|채워|충족|끝나')


def balance_too(kg, user, sel, said, judged):
    """'(컴퓨터프로그래밍 들으면 균형교양 네 영역 다 차?) 학점은?' — 과목 학점과, 그 과목까지 들었을 때의 구분 학점을 함께 답한다."""
    if len(said) < 2 or not _CREDIT_ONLY.match(flat(said[-1])) or not _FILL_ASK.search(str(said[-2])):
        return user
    codes = [c for c in sel.get('courses') or [] if c in kg.courses]
    if len(codes) != 1:
        return user
    name, attrs = kg.courses[codes[0]]['name'], kg.courses[codes[0]]['attrs']
    kind = attrs.get('classification')
    result, taken = judged
    row = next((r for r in result.get('요건별') or [] if r['요건'] == '%s 학점' % kind), None)
    if (
        not row
        or kind not in [n for n, _i in requirement_rules.said_requirements(kg, str(said[-2]))]
        or any(c.get('학수번호') == attrs.get('code') for c in taken)
    ):
        return user
    n = number_or_zero
    now, need = float(result['학점 합계'].get(kind) or 0), float(re.search(r'\d+', row['기준'])[0])
    then = now + float(attrs['credits'])
    return add_row(
        user,
        {
            '계산': '%s을 들었을 때의 %s 학점' % (name, kind),
            '답': '지금 %s학점 + %s %s학점 = %s학점, 기준 %s학점을 %s'
            % (
                n(now),
                name,
                n(attrs['credits']),
                n(then),
                n(need),
                '채움' if then >= need else '채우지 못함(%s학점 모자람)' % n(need - then),
            ),
            '과목 학점': '%s %s학점' % (name, n(attrs['credits'])),
        },
        '학점은? — 앞 질문 "%s"에 이어, %s을 들으면 %s 학점도 다 차는지 묻는다. "계산"의 답을 첫 문장의 결론으로 쓰고 과목 학점도 함께 말한다'
        % (str(said[-2]).strip(), name, kind),
    )


def any_area(kg, user, sel, said, judged):
    """'(교양이 6학점 부족) 꼭 들어야 하는 영역이 남아 있나요, 아무거나 들어도 되나요?' — 비어 있는 영역이 있는지와 남은 학점을 무엇으로 채우는지 답한다."""
    question = str(said[-1])
    if (
        not re.search(
            r'아무\s*거나|아무\s*과목|꼭\s*들어야\s*(?:하는|되는)\s*(?:영역|게|거|것)|정해진\s*(?:영역|과목)|상관\s*없',
            question,
        )
        or not re.search(r'교양|영역', ' '.join(map(str, said[-2:])))
        or re.search(r'전공|전필|전선|자유|확대|균형|기초|균교|기교', question)
    ):
        return user
    rows = {r['요건']: r for r in judged[0].get('요건별') or []}
    general = rows.get('교양 학점') or {}
    if judged[0].get('결론') == '판정하지 않음' or not general:
        return user
    empty = [
        '%s(%s)' % (name, ', '.join(rows[name].get('빠진 영역') or []) or rows[name].get('기준'))
        for name in ('미래설계', 'AI융합기초', '열린사고와표현', '글로벌의사소통', '균형교양 영역')
        if (rows.get(name) or {}).get('결과') == '부족'
    ]
    left = general.get('부족') or 0
    if empty:
        text = (
            '꼭 들어야 하는 영역이 남아 있음 — %s. 이것을 채운 뒤의 나머지는 기초교양·균형교양·확대교양 어느 것이나 됨'
            % ', '.join(empty)
        )
    else:
        text = '꼭 들어야 하는 영역은 남아 있지 않음 — %s' % (
            '남은 교양 %s학점은 기초교양·균형교양·확대교양 어느 과목으로나 채울 수 있음' % number_text(left)
            if left
            else '교양 학점도 이미 모두 채움'
        )
    return add_row(
        {k: v for k, v in user.items() if k not in ('계산', '근거', '관계')},
        {'계산': '교양에서 꼭 들어야 하는 영역이 남아 있는지', '답': text},
        '%s — 남은 교양 학점을 특정 영역으로 채워야 하는지 묻는다. %s' % (question.strip(), ANSWER_FIRST),
    )
