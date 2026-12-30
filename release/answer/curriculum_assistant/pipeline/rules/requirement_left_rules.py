"""성적표가 있는 학생이 '얼마나 남았어요?'라고 물었을 때 어느 요건의 남은 것인지.

'잔여'는 요건 이름(교양 잔여학점, 졸업 잔여학점)이면서 '남은'이라는 뜻이라, 고르기가 '교양 얼마나 남았어요?'를 교양 잔여학점으로 읽곤 한다.
학생이 '잔여'를 말하지 않았으면 전체(교양 학점, 졸업학점)를 물은 것으로 고쳐 놓는다. 다른 파일은 requirement_rules를 거쳐 부른다."""

import re

from .requirement_name_rules import rows_of, said_requirements, spelled_text
from .shared import about_own_record, flat

_REMAINS = re.compile(
    r'남(?:은|았|아(?!도)|음|냐|나|지|죠|니)|부족|모자|비었|비어|덜\s*(?:들|채)|(?:더|앞으로)\s*(?:\S{1,8}\s+){0,3}?(?:들어야|들으면|이수해야|이수하면|채워야|채우면|필요)|(?:얼마|얼만|몇)[^?]{0,8}남는'
)

_REST_SAID = re.compile(r'잔여|교잔')

_FREE_WORDS = r'자유\s*(?:교양|학점|롭)|(?:내|제)?\s*(?:맘|마음)대로|원하는|듣고\s*싶은|자율|타\s*학과|구분\s*상관|그\s*외|그\s*밖|이외|다른\s*(?:거|것|건)|(?:일반|기타|그냥)\s*교양|여유|(?:기초|균형|확대|필수|핵심)[^?]{0,12}(?:말고|빼고|빼면|제외|외에)'  # 자유롭게 골라 채우는 몫을 물은 말

_PART_OF_GE = re.compile(
    r'선택\s*교양|교양\s*(?:자유\s*)?선택|자유롭|자유로|골라|아무|나머지|영역|확대|상한|넘[은긴었쳐친는어게]|초과|남는\s*(?:거|것|게|건|학점)|인정|산입|들어가|(?:더\s*들어|채워|이수해|써)도|까지\s*(?:더\s*)?들을\s*수|(?<![가-힣])(?:그거|그건|그것|그게|거기|이거|이건|이것|그\s*(?:학점|요건|부족|남은))|'
    + _FREE_WORDS
    + r'|쳐\s*(?:줘|주)|이득|유리|채우면\s*(?:\S+\s*){0,2}(?:남|몇)'
)

_FREE_READ = re.compile(
    r'(?:전공|교양|기초|균형)[^.]{0,16}?(?:제외|빼고|외에|말고)|자유\s*선택(?!\s*\))\s*(?:교과목)?(?:으로|\s*교과목)|자유롭게'
)  # 고르기의 풀이가 그 몫이라고 바르게 적음

_REST_OPS = ('부족한 것', '학점', '충족 여부', '과목 수', '이수 여부')


def left_whole(kg, sel, said):
    """'저 교양 얼마나 남았어요?'를 '교양 잔여학점'으로 읽었으면 교양 전체(34학점 요건)에서 모자란 것으로 고친다.
    교양 전체를 채우면 교양 잔여학점도 채워지므로(잔여 = 교양에서 기초·균형 몫을 뺀 나머지) 잔여학점은 전체 줄 안에서만 보인다.
    교양 안의 다른 구분이나 상한·넘긴 학점·채울 수 있는 과목을 물은 말, 앞에서 말한 잔여학점을 가리키는 말은 그대로 둔다."""
    question = str(said[-1] if said else '')
    rows = rows_of(kg)
    whole, part = rows.get('교양 학점') or [], rows.get('교양 잔여학점') or []
    read = str(sel.get('question_resolved') or '')
    if not whole or not part or not _asks_own_record(sel) or _FREE_READ.search(read):
        return
    inner = {
        i
        for name in ('기초교양 학점', '미래설계', 'AI융합기초', '열린사고와표현', '글로벌의사소통', '균형교양 학점')
        for i in rows.get(name) or []
    }
    if not _read_as_general_rest(kg, sel, question, set(whole), set(part), inner):
        return
    least, need = (str(kg.nodes[i[0]]['attrs'].get('value')) for i in (part, whole))
    if (
        _REST_SAID.search(question)
        or _PART_OF_GE.search(re.sub(r'전공\s*선택', '전공필수', spelled_text(kg, question)))
        or re.search(r'(?<!\d)%s(?!\d)' % least, question)
        or not (_REMAINS.search(question) or _REMAINS.search(read))
        or not _about_whole_general(kg, said, inner, need)
    ):
        return
    nodes = list(sel.get('nodes') or [])
    _rename_asked(sel, '교양 잔여학점', '교양 학점')
    sel['nodes'] = [i for i in whole if i in nodes][:1] or [whole[0]]
    sel['nodes'] += [n for n in nodes if n not in part and n not in sel['nodes']]
    sel['남은 전체'] = '교양 학점'
    from ..graduation.question_focus import plain_left

    new = plain_left(
        re.sub(
            r'(?<![가-힣])교양\s*잔여\s*학점\s*(?:\([^()]*\))?\s*(?=요건|기준)',
            '교양 학점 ',
            re.sub(r'((?<![가-힣])교양\s*잔여\s*학점)\s*\([^()]*\)', r'\1', read),
        )
    )
    if new != read and re.search(r'(?<!\d)%s\s*학점' % least, new):  # 잔여학점의 기준값(13)이 남으면 물은 말로
        new = '%s — 교양 전체(교양 학점 요건)에서 아직 모자란 것을 묻는다' % spelled_text(kg, question).strip()
    _set_reading(sel, read, new)


def _asks_own_record(sel):
    """성적표를 넣은 학생이 자기 기록을 물었고 답할 수 있는 질문인가."""
    return about_own_record(sel) and sel.get('route') not in ('GUARD', 'OUT_OF_SCOPE')


def _asked_items(sel):
    """고르기가 물은 것으로 적은 항목들."""
    return [x for x in sel.get('물은 것') or [] if isinstance(x, dict)]


def _only_remaining(items):
    """남은 것·충족 여부만 물은 항목들인가(가정이나 다른 연산이 없다)."""
    return all(x.get('연산') in _REST_OPS and not any((x.get('가정') or {}).values()) for x in items)


def _own_nodes(sel):
    """고르기가 스스로 고른 항목(프로그램이 함께 넣은 요건은 뺀다)."""
    return set(sel.get('nodes') or []) - set(sel.get('함께 넣은 요건') or [])


def _rename_asked(sel, old, new):
    """'물은 것'의 항목 이름을 바꾸고 같아진 것은 하나로 합친다."""
    out = []
    for item in _asked_items(sel):
        item = dict(item, 항목=new) if item.get('항목') == old else item
        if item not in out:
            out.append(item)
    sel['물은 것'] = out


def _set_reading(sel, read, new):
    """질문 풀이를 고치고 고치기 전 것을 남긴다."""
    if new != read:
        sel['풀이에서 되돌린 이름'] = {'앞': read, '뒤': new}
        sel['question_resolved'] = new


def _read_as_general_rest(kg, sel, question, whole, part, inner):
    """고르기가 이 질문을 교양 잔여학점으로 읽었는가. inner: 교양 안의 다른 요건들."""
    asked, own = _asked_items(sel), _own_nodes(sel)
    rest = [x for x in asked if x.get('항목') == '교양 잔여학점']
    if not _only_remaining(rest):
        return False
    if own & inner - {i for _n, i in said_requirements(kg, question)} and re.search(
        r'뭐|뭘|무엇|무슨|어떤|어느\s*(?:것|거|게|요건|부분)', question
    ):
        return False  # '뭐가 모자란 건데요?'에 고르기가 교양 안의 요건을 하나씩 들었으면 그 나열을 그대로 둔다
    return bool(
        rest
        or re.search(r'(?<![가-힣])교양\s*잔여', str(sel.get('question_resolved') or ''))
        or own & part
        and not own & whole
        and all(x.get('항목') in (None, '전체', '교양 학점') for x in asked)
    )


def _about_whole_general(kg, said, inner, need):
    """이 대화에서 교양 전체를 말하고 있는가. 짧은 말은 앞에서 말한 것을 잇는다('(저 교양 다 들었나요?) 얼마나 남았는데요?')."""
    question = str(said[-1])
    before = [str(text) for text in said[:-1]][::-1]
    about = _names_general(kg, question, inner, need)
    if about is None and len(re.sub(r'\s', '', question)) <= 20:
        for text in before[:3]:
            if _REST_SAID.search(text):
                return False
            about = _names_general(kg, text, inner, need)
            if about is not None:
                break
    return about and not (before and _REST_SAID.search(before[0]))


def _names_general(kg, text, inner, need):
    """이 말이 교양 전체를 말했으면 True, 다른 요건·과목을 말했으면 False, 아무것도 말하지 않았으면 None."""
    spelled = spelled_text(kg, text)
    named = [i for _n, i in said_requirements(kg, text)]
    if re.search(r'(?<!균형)(?<!기초)(?<!확대)교양', re.sub(r'(?:균형|기초|확대)\s*교양', ' ', spelled)) or re.search(
        r'(?<!\d)%s(?!\d)' % need, spelled
    ):
        return not (set(named) & inner and re.search(r'말고|빼고|빼면|제외|외에|다른|중에|가운데', spelled))
    return False if named or _names_course(kg, spelled) else None


def _names_course(kg, text):
    """세 글자 이상인 과목 이름이 든 말인가."""
    text = flat(text)
    return any(len(c['name']) > 2 and flat(c['name']) in text for c in kg.courses.values())


_FREE_SAID = re.compile(
    _FREE_WORDS
    + r'|(?:자유|일반)\s*선택|일선|일반\s*과목|잔여|졸잔|선택|자선|교직|타\s*과|다른\s*(?:학?과|전공)|아무|나머지|남는|넘[은긴었쳐친는어게]|초과|인정|산입|들어가|(?<![가-힣])(?:그거|그건|그것|그게|거기|이거|이건|이것|그\s*(?:학점|요건|부족|남은))'
)


def left_grad(kg, sel, said):
    """'졸업 얼마 안 남았나요?'나 첫 질문 '저 얼마나 남았어요?'를 '졸업 잔여학점'(자유선택 18학점 요건)으로 읽었으면 졸업학점에서 남은 것으로 고친다.
    두 요건은 따로 채워야 하므로 좁게 건다: 졸업까지 남은 양을 물었고(또는 첫 질문이 아무 요건도 말하지 않고 남은 양만 물었고) 자유선택·잔여·다른 요건·과목을 말하지 않았을 때만."""
    question = str(said[-1] if said else '')
    rows = rows_of(kg)
    whole, part = rows.get('졸업학점') or [], rows.get('졸업 잔여학점') or []
    read = str(sel.get('question_resolved') or '')
    if (
        not whole
        or not part
        or not _asks_own_record(sel)
        or not _REMAINS.search(question)
        or _FREE_READ.search(read)
        or not _read_as_graduation_rest(sel, set(part))
    ):
        return
    text = spelled_text(kg, question)
    total, least = (kg.nodes[i[0]]['attrs'].get('value') for i in (whole, part))
    if (
        _FREE_SAID.search(text)
        or re.search(r'(?<!\d)%s(?!\d)' % least, text)
        or {i for _n, i in said_requirements(kg, question)} - set(whole)
        or _names_course(kg, text)
    ):
        return
    says_graduation = re.search(r'졸업(?!\s*(?:인증|작품|시험))|(?<!\d)%s(?!\d)' % total, text)
    if not says_graduation and len(said) > 1:
        return
    nodes = list(sel.get('nodes') or [])
    _rename_asked(sel, '졸업 잔여학점', '졸업학점')
    sel['nodes'] = [whole[0], *(n for n in nodes if n not in part and n != whole[0])]
    from ..graduation.question_focus import plain_left

    new = plain_left(
        re.sub(
            r'졸업\s*잔여\s*학점\s*(?:\([^()]*\))?\s*(?=요건|기준)',
            '졸업학점 ',
            re.sub(r'(졸업\s*잔여\s*학점)\s*\([^()]*\)', r'\1', read),
        )
    )
    _set_reading(sel, read, new)


def _read_as_graduation_rest(sel, part):
    """고르기가 이 질문을 졸업 잔여학점으로만 읽었는가."""
    asked, own = _asked_items(sel), _own_nodes(sel)
    rest = [x for x in asked if x.get('항목') == '졸업 잔여학점']
    if rest:
        return _only_remaining(rest)
    return bool(own) and own <= part and all(x.get('항목') in (None, '전체', '졸업학점') for x in asked)
