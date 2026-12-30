"""질문이 말한 학점 요건('교양 학점', '전공선택', '졸업 잔여학점' …)을 그래프의 요건에 잇는다.

앞쪽은 요건 이름을 찾는 도구, 뒤쪽은 고르기 결과(sel)가 질문이 말한 요건과 다르면 고쳐 놓는 규칙이다.
다른 파일은 requirement_rules를 거쳐 부른다."""

import re

from ..understanding import credit_observations
from .shared import KIND_ABBREVIATIONS, about_own_record, flat

# 요건 이름


def rows_of(kg):
    """요건 이름 → 그래프 항목. 확장(다른 학과) 그래프에 우리 학과의 영역 이름이 없으면 빈 것."""
    from ..graduation.my_record import row_ids

    try:
        return row_ids(kg)
    except (KeyError, IndexError):
        return {}


def co_label(kg, rid):
    """학점 요건 하나의 짧은 이름."""
    return credit_observations.label(credit_observations.requirements(kg)[rid])


def requirement_table(kg):
    """학점 요건의 짧은 이름 → 요건. 졸업 잔여학점은 원문이 '자유선택 교과목'으로 채운다고 정한 요건이라 자유선택으로도 부른다."""
    table = {credit_observations.label(n): i for i, n in credit_observations.requirements(kg).items()}
    rest = table.get('졸업 잔여학점')
    return {**table, **({'자유선택': rest} if rest else {})}


def spelled_text(kg, text):
    """줄임말을 본말로 푼 글('전선' → '전공선택')."""
    from ..understanding.empty_selection import spelled

    return spelled(kg, str(text or ''))


def _short_words(kg):
    """줄임말 → 본말('전선' → '전공선택')."""
    from ..understanding import short_names

    return (getattr(kg, '_short_names', None) or short_names._build(kg))[1]


def _name_pattern(name):
    """이름이 낱말로 서 있는 곳을 찾는 식. 뒤에는 조사만 온다."""
    return (
        r'(?<![가-힣])'
        + r'\s*'.join(map(re.escape, name.replace(' ', '')))
        + r'(?=$|[^가-힣]|(?:은|는|이|가|을|를|도|만|의|에|에서|으로|학점\S{0,2}|총학점\S{0,2}|이랑|랑|하고|요건\S{0,2}|(?:은|는|도|이)(?:요|여|용))(?:$|[^가-힣]))'
    )


def said_requirements(kg, utterance):
    """질문이 낱말로 말한 학점 요건 [(이름, 요건)] — '단일전공' 속의 '전공', '교양잔여' 속의 '교양'은 아님. 줄임말(전선·자선)은 푼 이름으로."""
    text, out, table = spelled_text(kg, utterance), [], requirement_table(kg)
    for name in sorted(table, key=len, reverse=True):
        pattern = _name_pattern(name)
        if re.search(pattern, text):
            text = re.sub(pattern, '□', text)
            if table[name] not in [i for _n, i in out]:
                out.append((name, table[name]))
    return out


def said_groups(kg, utterance):
    """질문이 이름으로 말한 과목 묶음('권장과목' → '학과 권장 교과목(권장 교양) 3과목'). 요건 이름으로 잇는 묶음은 다루지 않는다. 이름은 그래프에서 — '교과목'과 '과목'은 같은 말로 본다."""
    text = flat(utterance).replace('교과목', '과목')
    taken = [name for name in map(flat, requirement_table(kg)) if name not in ('교양', '전공')]
    out = []
    for node in kg.nodes.values():
        if node['kind'] != '과목 묶음' or not re.search(r'교?과목|교양', node['name']):
            continue
        heads = [flat(x).replace('교과목', '과목') for x in re.findall(r'[^()]+', node['name'])][:2]
        names = {re.sub(r'^학과', '', re.sub(r'\d+과목.*$', '', x)) for x in heads}
        names = {
            x for x in names if len(x) >= 4 and re.search(r'(?:과목|교양)$', x) and not any(name in x for name in taken)
        }
        if any(
            re.search(r'(?<![가-힣])%s|(?:내|제|남은|안들은|들은|학과|과)%s' % ((re.escape(x),) * 2), text)
            for x in names
        ):
            out.append(node['id'])
    return out


_LEFT_OUT = r'\s*(?:학점|요건|과목)?(?:은|는|을|를|도|이|가)?\s*(?:(?:다|모두|전부|이미)\s*)?(?:빼고|빼면|말고|제외|제하|아니고|아니라|(?:끝냈|채웠|들었|이수했|땄|넘었|넘겼|초과했)(?:는데|고|으니|으면|거든|지만)|(?:끝나|끝내|채우|넘으|넘기|초과하)(?:고|면|니))'


def _left_out(label, text):
    """'전공필수 빼고 …', '기교 끝냈는데 다음은?' — 말한 이름이 물은 요건이 아닌가."""
    return re.search(r'(?<![가-힣])' + r'\s*'.join(map(re.escape, label.replace(' ', ''))) + _LEFT_OUT, text)


def _narrower(kg, rid, label, utterance):
    """'최소전공 선택은 몇 학점이야?' — 고른 요건(최소전공 전공선택)이 말한 이름보다 좁고, 좁힌 말('선택')을 질문이 했는가."""
    own = co_label(kg, rid)
    return (
        own != label
        and own.startswith(label)
        and any(w in str(utterance).replace(label, ' ') for w in re.findall(r'필수|선택|심화', own[len(label) :]))
    )


# 질문 풀이를 질문이 말한 이름으로


def short_kind(note):
    """질문의 줄임말이 풀이에서 사라졌으면('전선은 몇 학점?' → '전공 학점 총량') 풀이 끝에 본말을 붙인다."""
    question, read = str(note.get('질문') or ''), note.get('질문 풀이')
    if not isinstance(read, str):
        return note
    lost = [
        (short, full)
        for short, full in KIND_ABBREVIATIONS.items()
        if re.search(r'(?<![가-힣])%s(?!\s*(?:업|작업|케이블))' % short, question)
        and short not in read
        and full not in re.sub(r'\s', '', read)
    ]
    if not lost:
        return note
    return dict(note, **{'질문 풀이': '%s (질문의 %s의 줄임말)' % (read, ', '.join("'%s'은 %s" % x for x in lost))})


def asked_names(kg, sel, utterance):
    """질문에 요건 이름이 따로 서 있는데 풀이가 그 이름으로 시작하는 더 좁은 요건 이름으로 바꿔 적었으면 학생이 쓴 이름으로 되돌린다."""
    from ..understanding.empty_selection import spelled

    text, question = sel.get('question_resolved') or '', str(utterance or '')
    if not text or not question:
        return
    question = question + ' ' + spelled(kg, question)  # '전선' → '전공선택'
    names = {credit_observations.label(n) for n in credit_observations.requirements(kg).values()}
    new = text
    for long in sorted(names, key=len, reverse=True):
        for short in names:
            if _narrowed_in_reading(long, short, question, new):
                new = new.replace(long, short)
    if new != text:
        sel['question_resolved'] = new
        sel['풀이에서 되돌린 이름'] = {'앞': text, '뒤': new}


def _narrowed_in_reading(long, short, question, read):
    """질문은 short('최소전공')라고만 했는데 풀이(read)가 long('최소전공 전공선택')으로 적었는가."""
    rest = long[len(short) :].strip()
    if (
        long == short
        or not long.startswith(short + ' ')
        or long in question
        or rest.removesuffix('학점') in question
        or long not in read
    ):
        return False
    if any(w in question.replace(short, ' ') for w in re.findall(r'필수|선택|심화', rest)):
        return False  # '최소전공 선택은 몇 학점이야?'
    if short in read.replace(long, ''):
        return False  # 풀이가 그 이름도 따로 쓰고 있으면(구성을 풀어 적은 것) 그대로 둔다
    return re.search(
        r'(?<![가-힣A-Za-z0-9])'
        + re.escape(short)
        + r'(?=$|[^가-힣A-Za-z0-9]|(?:은|는|이|가|을|를|와|과|의|만|도|에|랑|하고)(?![가-힣]))',
        question,
    )


def named_reading(kg, utterance, reading, label, rid, nodes=()):
    """질문이 말한 요건(이름 label, 항목 rid)을 풀이(reading)가 다르게 읽었을 때 고친 풀이. 고칠 것이 없으면 None.
    다른 이름을 품는 넓은 이름('교양'·'전공')은 '영어 교양'처럼 꾸미는 말과 함께 쓰여 다루지 않는다."""
    if _left_out(label, spelled_text(kg, utterance)):
        return None
    table, raw = requirement_table(kg), str(reading or '')
    if (
        any(re.search(r'[가-힣]%s|%s[가-힣]' % ((re.escape(label),) * 2), x) for x in table)
        or flat(label) in flat(raw)
        or flat(co_label(kg, rid)) in flat(raw)
    ):
        return None
    shorts = [k for k, v in _short_words(kg).items() if v == label and k in str(utterance)]
    if any(k in raw for k in shorts):  # 줄임말을 그대로 두고 괄호에 다른 뜻을 적은 것 — '전선(전공)', '자선(자선교양)'
        new = raw
        for k in shorts:
            new = re.sub(re.escape(k) + r'\s*\([^)]*\)', label, new)
        return new if new != raw else None
    # 앞 대화에서 이어받은 조건이 풀이에 있으면 풀이를 통째로 바꾸지 않는다
    replaceable = not re.search(
        r'\d{2}\s*(?:학번|학년도|교육과정)|편입|전과|복학|재입학|재수강|면제|졸업대상|초과|계절|통과|경우|만약|(?:이번|다음|지난)\s*학기',
        raw,
    )
    wrong = [n for n, i in said_requirements(kg, raw) if i != rid and flat(n) not in flat(utterance)]
    if not wrong:  # '기교 지금 몇학점이지'를 '전체 학점 수'로 읽은 것
        whole_credits = replaceable and raw and rid not in nodes and '학점' in raw
        return spelled_text(kg, utterance).strip() if whole_credits else None
    # 낱말로 적힌 이름만 바꾼다('단일전공' 속의 '전공'은 아님)
    new = re.sub(_name_pattern(wrong[0]), '□', raw)
    areas = [flat(n['name']) for n in kg.nodes.values() if n['kind'] == '영역' and len(flat(n['name'])) > 3]
    if new == raw or any(re.search(_name_pattern(x), new) for x in wrong[1:]) or any(x in flat(new) for x in areas):
        return spelled_text(kg, utterance).strip() if replaceable else None
    return new.replace('□', label)


def short_gloss(kg, sel, utterance):
    """'데통 전선 맞지?' — 질문이 쓴 줄임말에 풀이가 괄호로 다른 뜻('전선(선행과목)')을 달았으면 본말로 바꾼다."""
    raw = new = str(sel.get('question_resolved') or '')

    def is_course(word):
        return any(flat(c['name']).endswith(flat(word)) for c in kg.courses.values()) or any(
            flat(word) == re.sub(r'\s+', '', str(m.get('언급') if isinstance(m, dict) else m))
            for m in sel.get('mentions') or []
        )

    for short, full in _short_words(kg).items():
        if not re.search(
            _name_pattern(short)
            + r'|(?<![가-힣])%s(?:이야|이에요|이예요|예요|인가|인지|인데|임|이지|이죠|이냐|이니|이라|과목)'
            % re.escape(short),
            str(utterance or ''),
        ) or full in re.sub(r'\s+', '', raw):
            continue
        new = re.sub(
            r'(?<![가-힣])%s\s*\([^()월]{1,24}\)' % re.escape(short), full, new
        )  # '전기(2월) 졸업'은 줄임말이 아니다
        new = re.sub(
            r'(?<![가-힣])([가-힣]{2,12})(\s*\(\s*)%s(\s*\))' % re.escape(short),
            lambda m, full=full: m[1] + m[2] + full + m[3] if is_course(m[1]) else full,
            new,
        )  # '데이타통신(전선)'의 앞은 과목 이름
    if new != raw:
        sel['question_resolved'] = new
        sel['줄임말 풀이 고침'] = raw


# 고른 요건을 질문이 말한 요건으로

_PLAIN = re.compile(
    r'(?:20)?\d\d\s*(?:학년도|년도?|학번|교육\s*과정)\S{0,3}|(?<!\d)20\d\d(?!\d)|(?<!\d)\d\d(?=\s*기준)|이상\S{0,5}|듣나\S{0,2}|듣니|더(?=\s)|해(?:도|서)?(?=\s|[?？.!~]|$)|들으\S{0,3}|들어(?:요|도|서)?(?=\s|[?？.!~]|$)|들어야\S*|채우\S{0,3}|따야\S*|수강해야\S*|(?:하|되)(?:나|는|니|려|지|죠)\S{0,4}|할까\S{0,2}|될까\S{0,2}|합니까|됩니\S|한가\S?|인가\S?|(?:돼|되|된)\S{0,2}(?=\s|[?？.!~]|$)|가능\S{0,4}|해요|일단|대략|대충|다들|안녕\S{0,4}|알고\s*싶\S*|(?:교육|교과)\s*과정\S{0,3}|기준\S{0,3}|지금은?|현재|요즘은?|이번|그럼|그러면|그런데|근데|혹시|그래서|그리고|아니|(?:그|이|저|제|내)?\s*(?:친구|후배|선배|동생|동기|지인|학생|사람|애|걔|얘|쟤)(?:도|는|은|가|이|한테|에게)?(?=\s|$)|저는?|나는?|제가|내가|저희|우리|컴공\S{0,3}|컴퓨터공학과\S{0,3}|단일\s*전공\S{0,3}|단전|신입생\S{0,2}|새내기\S{0,2}|졸업\S{0,5}|총|최소한?|적어도|원래|보통|정확히|전체|다\s*해서|이수\S{0,4}|필요\S{0,4}|들어야\S*|채워야\S*|해야\S*|하려면|하는\s*(?:거|지)\S*|되는\s*(?:거|지)\S*|된\s*거\S*|자료\S{0,3}|나와\S*|나오\S*|적혀\S*|있(?:어|나|는|습)\S*|알려\S*|말해\S*|궁금\S*|몇|학점(?!까지)\S{0,6}|얼마\S*|[?？!.~,\s]'
)


def _only_asks(text, name):
    """요건 이름과 '몇 학점', 연도·기준 말고 다른 조건이 없는 질문인가. '한 학기에 교양 몇 학점까지 들을 수 있어?'·'기계공학과는 전공 몇 학점이야?'는 아니다.
    남는 글자는 하나까지('영어 전공 몇 학점'의 '영어'는 다른 조건)."""
    without_name = re.sub(r'(?<![가-힣])' + re.sub(r'\s+', r'\\s*', name) + r'(?:은|는|이|을|를|도)?', ' ', text)
    return len(_PLAIN.sub('', without_name)) <= 1


def requirements(kg, sel, utterance):
    """고른 요건이 질문이 말한 요건과 다르거나 그것만으로 답이 안 되면 고친다. 고치는 차례:
    함께 볼 요건을 더함 → 풀이가 놓친 요건으로 바꿈 → 빈 고르기를 채움 → 다르게 읽은 요건을 되돌림 → 영역별 과목 요건을 더함 → 줄임말 풀이."""
    said = '%s %s' % (utterance, sel.get('question_resolved') or '')
    first = next((n for n in sel.get('nodes') or [] if _kind(kg, n) == '요건'), None)
    add, front = _companions(kg, list(sel.get('nodes') or []), first, said, utterance)
    named = said_requirements(kg, utterance)
    if named:
        _use_named_when_unread(kg, sel, utterance, named)
    if len(named) == 1:
        first = _fill_empty_selection(kg, sel, utterance, named[0]) or first
        front += _use_named_when_misread(kg, sel, utterance, named[0], first, front, said)
    nodes = list(sel.get('nodes') or [])
    add += [i for i in _areas_of_must(kg, sel, utterance, nodes) if i not in add]
    if add or front:
        sel['nodes'] = front + [n for n in nodes if n not in front] + add
        sel['함께 넣은 요건'] = front + add
    short_gloss(kg, sel, utterance)


def _kind(kg, node):
    """그래프 항목의 종류('요건', '영역' …). 없는 항목이면 None."""
    return (kg.nodes.get(node) or {}).get('kind')


def _name_words(kg, node):
    """요건 이름에서 뜻이 있는 낱말(괄호·숫자·'이상'·'학점'은 뺀다)."""
    return [
        w
        for w in re.sub(r'\([^)]*\)', ' ', kg.nodes[node]['name']).split()
        if not re.search(r'\d', w) and w not in ('이상', '이하', '최소', '실질', '학점')
    ]


def _companions(kg, nodes, first, said, utterance):
    """고른 요건만으로는 답이 안 될 때 함께 볼 요건 → (뒤에 더할 것, 앞에 둘 것). first: 고른 것 가운데 첫 요건.
    뒤: 과목 수 요건만 골랐는데 학점을 말함('4영역에서 하나씩만 들으면 학점 상관없이 끝나?') → 같은 영역의 학점 요건.
    앞: 합계의 한 몫(최소전공 전공선택 24)을 골랐는데 그 몫의 이름은 말하지 않음('전공선택 최소 학점') → 합계 요건(57)."""
    add, front = [], []
    for n in nodes:
        if _kind(kg, n) != '요건':
            continue
        attrs = kg.nodes[n].get('attrs') or {}
        if attrs.get('unit') == '과목' and '학점' in str(utterance):
            add += [
                r
                for area in kg.sources(n, '요건')
                for r in kg.targets(area, '요건')
                if kg.nodes[r]['attrs'].get('unit') == '학점'
                and kg.nodes[r]['attrs'].get('op') == '이상'
                and r not in nodes + add
            ]
        if n == first and attrs.get('unit') == '학점' and '학점' in said and _name_words(kg, n):
            for whole in kg.targets(n, '합계'):
                shared_words = _name_words(kg, whole)
                head = _name_words(kg, n)[-1]
                own = [w for w in _name_words(kg, n) if w not in shared_words]
                if (
                    head in shared_words
                    and head in said
                    and own
                    and not any(w in said for w in own)
                    and whole not in front
                    and nodes[0] != whole
                ):
                    front.append(whole)
    return add, front


def _slot_quote(sel, slot):
    """고르기가 이 조건(입학연도·교육과정 연도)을 읽은 학생의 말."""
    quotes = (sel.get('slot_quotes') or {}).get(slot) or [{}]
    return str((quotes[0] or {}).get('quote') or '')


def _use_named_when_unread(kg, sel, utterance, named):
    """'(26 교육과정으로 바꿔 적용받을 수 있나요?) 그럼 저는 교양 몇 학점이에요?' — 풀이가 앞 질문을 되풀이해 이번에 물은 요건이 없으면, 이번 질문이 말한 요건으로 바꾼다."""
    read = flat(sel.get('question_resolved'))
    if (
        not read
        or sel.get('courses')
        or about_own_record(sel)
        or sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE', 'CLARIFY')
        or not re.search(r'몇\s*학점|얼마', str(utterance))
        or '학점' in read
        or any(flat(n) in read for n, _i in named)
    ):
        return
    admission = _slot_quote(sel, 'admission_year')
    sel['풀이에서 되돌린 이름'] = {'앞': sel['question_resolved'], '뒤': None}
    sel['question_resolved'] = '%s%s' % (
        admission.strip() + ' 학생 — ' if re.search(r'\d{2}\s*학번\s*$', admission) else '',
        spelled_text(kg, utterance).strip(),
    )
    sel['route'] = 'LOOKUP'
    sel['nodes'] = list(dict.fromkeys(i for _n, i in named))
    asked_year = _slot_quote(sel, 'curriculum_year')
    if asked_year and asked_year not in str(utterance) and admission and (sel.get('slots') or {}).get('admission_year'):
        # 앞 질문이 물은 교육과정('26 교육과정으로 바꿔 …')은 이 학생의 것이 아니다
        sel['slots'].pop('curriculum_year', None)
        sel['slot_quotes'].pop('curriculum_year', None)
        sel['적용연도 다시 확정'] = True


def _fill_empty_selection(kg, sel, utterance, named):
    """'2026년 기준으로 교양 몇 학점이야?'에 아무 항목도 고르지 않았으면 질문이 이름을 말한 요건을 넣고 그 요건을 돌려준다. 아니면 None."""
    label, rid = named
    if (
        sel.get('nodes')
        or sel.get('courses')
        or sel.get('cypher')
        or sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE')
        or about_own_record(sel)
        or not re.search(
            re.sub(r'\s+', r'\\s*', label)
            + r'(?:은|는|이|을|를|도)?\s*(?:총|최소한?|적어도|전체|다\s*해서)?\s*(?:이수\s*)?몇\s*학점',
            spelled_text(kg, utterance),
        )
        or not _only_asks(spelled_text(kg, utterance), label)
    ):
        return None
    sel['nodes'] = [rid]
    sel['route'] = 'LOOKUP'
    return rid


def _use_named_when_misread(kg, sel, utterance, named, first, front, said):
    """질문이 말한 요건 하나를 풀이가 다른 요건으로 읽었으면('전선 몇학점채웠는지' → 전공필수) sel을 그 요건으로 되돌린다.
    풀이는 맞는데 다른 요건을 골랐으면('전선은 최소 몇 학점이야?'에 전공 78) 말한 요건을 앞에 두도록 돌려준다."""
    label, rid = named
    nodes = list(sel.get('nodes') or [])
    new = None
    if not sel.get('courses'):
        new = named_reading(kg, utterance, sel.get('question_resolved'), label, rid, nodes)
    if new:
        others = {i for ids in rows_of(kg).values() if rid not in ids for i in ids}
        sel['nodes'] = [rid] + [n for n in nodes if n not in others and n != rid]
        before = sel.get('question_resolved')
        sel['풀이에서 되돌린 이름'] = {'앞': before, '뒤': new}
        wrong = [x for x in requirement_table(kg) if x in str(before) and x not in new]
        sel['question_resolved'] = new
        for item in sel.get('물은 것') or []:
            if isinstance(item, dict) and isinstance(item.get('항목'), str):
                for x in sorted(wrong, key=len, reverse=True):
                    item['항목'] = item['항목'].replace(x, label)
        return []
    if (
        first in requirement_table(kg).values()
        and rid not in nodes
        and not front
        and not _left_out(label, spelled_text(kg, utterance))
        and not _narrower(kg, first, label, utterance)
        and '학점' in said
        and re.search(r'몇|얼마|최소(?!\s*전공)|합계|궁금|채웠|채운', str(utterance))
    ):
        return [rid]
    return []


def _areas_of_must(kg, sel, utterance, nodes):
    """'꼭 들어야 하는 교양이 뭐야?'에 기초교양 요건을 골랐으면 함께 볼 영역별 과목 요건. 구분을 말했거나 다른 연도의 교육과정을 물었으면 없다."""
    text = str(utterance)
    if (
        not re.search(r'필수|꼭|꼮|반드시|무조건|필히', text)
        or not re.search(r'들|이수|필수', text)
        or re.search(r'전공|전필|전선|기초\s*교양|기교|균형|균교|확대|영어|글쓰기|파이썬|인공지능|AI|추천|권장', text)
        or re.search(r'\d{2}\s*(?:학번|학년도|년|교육과정)', text)
        and not re.search(r'26\s*(?:학번|학년도|년|교육과정)', text)
        or sel.get('courses')
    ):
        return []
    rows = rows_of(kg)
    basic = {
        i
        for name in ('기초교양 학점', '미래설계', 'AI융합기초', '열린사고와표현', '글로벌의사소통')
        for i in rows.get(name) or []
    }
    per_area = [i for i, n in kg.nodes.items() if n['kind'] == '요건' and '영역별' in str(n['attrs'].get('op'))]
    return per_area if set(nodes) & basic and not set(nodes) & set(per_area) else []


def whole_named(kg, sel, q):
    """'최소전공이랑 심화전공이 뭐가 달라요?'에 최소전공의 한 몫(전공선택 24)만 골랐으면, 질문이 말한 이름의 요건(최소전공 45)도 넣는다."""
    if sel.get('courses') or about_own_record(sel) or sel.get('route') != 'LOOKUP':
        return
    nodes, text = list(sel.get('nodes') or []), spelled_text(kg, q)
    names = {i: name for name, i in requirement_table(kg).items() if name != '자유선택'}
    if re.search(
        r'전공\s*(?:선택|필수)|(?<!\d)(?:%s)(?!\d)'
        % '|'.join(str(kg.nodes[n]['attrs'].get('value')) for n in nodes if n in names),
        text,
    ):
        return  # 몫의 이름이나 값(24)을 말한 질문은 그 몫을 물은 것
    for label, rid in said_requirements(kg, q):
        parts = [n for n in nodes if rid in kg.targets(n, '합계') and n in names and names[n].startswith(label + ' ')]
        if (
            (rid in nodes and rid not in (sel.get('함께 넣은 요건') or []))
            or not parts
            or any(
                re.sub(r'\s', '', names[n]) in re.sub(r'\s', '', text)
                or re.search(re.escape(label) + r'\S{0,2}\s*(?:선택|필수)', text)
                for n in parts
            )
        ):
            continue
        if rid not in nodes:
            sel['nodes'] = nodes = [rid] + nodes
            sel['함께 넣은 요건'] = list(sel.get('함께 넣은 요건') or []) + [rid]
        read = str(sel.get('question_resolved') or '')
        for n in parts:
            read = read.replace(names[n], label)
        sel['question_resolved'] = read
