"""'남은 학점 얼마야?', '졸업하려면 얼마나 더 들어야 해?', '그럼 뭘 들어야 돼?' — 무엇의 남은 학점을 물었는지 가리고 그 값을 적는다."""

import re

from . import judging, my_record, requirement_values

GRADUATION = '졸업학점'
FREE = '졸업 잔여학점'

# '남은 학점', '몇 학점 남아'
LEFT = re.compile(
    r'남은\s*(?:(?!학기)[가-힣]+\s+)?학점|학점\S{0,2}\s*(?:얼마나|얼마|몇|더|아직|총)?\s*남|몇\s*학점\S{0,3}\s*(?:더\s*)?(?:들어야|들으면|이수해야|이수하면|채워야|채우면|따야|필요|모자|부족)'
)
# 요건을 하나도 이르지 않고 졸업까지 더 들어야 할 학점을 묻는 말: '다 채우려면 몇 학점이야?', '졸업하려면 얼마나 더 들어야 해?'
_ALL_LEFT = re.compile(
    r'(?:모든|모두|전부|다|싹)(?![가-힣]*\s*(?:들은|들었|채운|채웠))[^?]{0,20}?(?:채우|끝내|충족|메우|이수하)\S*[^?]{0,14}?(?:몇\s*학점|얼마)|(?:몇\s*학점|얼마)[^?]{0,14}?(?:모든|모두|전부|다|싹)[^?]{0,12}?(?:채워|채우|끝나|끝내|충족)|졸업[^?]{0,16}?얼마나?\S{0,2}\s*(?:더\s*)?(?:들어야|들으면|이수해야|채워야|남았|남아|남은|남음|부족|모자|필요)|얼마나?\S{0,2}\s*(?:더\s*)?(?:들어야|들으면|이수해야|채워야)[^?]{0,10}?졸업'
    r'|졸업\s*(?:까지|(?:가능)?(?:하|할)(?:려면|려고|라면|라믄|기까지))[^?]{0,14}?(?:몇\s*학점|얼마|얼만)|졸업\s*학점\S{0,2}\s*(?:부족한|모자란|모자라는|남은)\s*(?:거|것|게)?\s*(?:몇|얼마)|(?:더|앞으로)\s*(?:더\s*)?(?:들어야|이수해야|채워야|따야)\s*(?:하는|할|되는|될|돼는|댈)\s*(?:총\s*|최소\s*)?학점\S{0,3}\s*(?:몇|얼마|총|어느|$|[?])'
    r'|(?:빠진|부족한|모자란|모자라는|남은|비는|안\s*(?:들은|채운)|못\s*(?:들은|채운))\s*(?:거|것|게|걸|요건|부분)\S{0,2}\s*(?:(?:다|전부|모두|싹)\s*)?(?:들으려|채우려|메꾸려|메우려|끝내려|이수하려)\S*[^?]{0,12}?(?:몇\s*학점|얼마|얼만)'
)
# 전체가 아니라 한 부분이나 조건을 말한 것
_NOT_WHOLE = re.compile(
    r'교양|전공|필수|영역|기초|균형|확대|논문|상담|전필|전선|기교|균교|확교|잔여|자유|자선|학기|학년|과목|씩|각각|어떤|무슨|어느|(?<!\d)(?!130(?!\d))\d|(?<!려)면(?=[\s,?!.]|$)'
)
# 학점이 아닌 다른 것의 양을 물은 앞말('평점 얼마', '등록금 얼마')
_MEASURE = re.compile(
    r'(?:평점(?:\s*평균)?|학점\s*평균|평균|점수|성적|토익|토플|오픽|텝스|등록금|수업료|학비|비용|돈|금액|장학금|지원금|시간|기간|학기|학년|개월|인증|마일리지|포인트|횟수|회수|gpa|GPA)\S{0,2}\s*(?:\S{1,4}\s+){0,2}$'
)
_HOW_MUCH = re.compile(r'(?:얼마|얼만)(?:큼)?나?\s*(걸)?')
# '다 채우려면 실제론 더 들어야 되는 거 아냐?'
_REALLY = re.compile(
    r'(?:모든|모두|전부|다|싹)[^?]{0,16}?(?:채우려|충족하려|끝내려|졸업하려|맞추려)\S*[^?]{0,16}?더\s*(?:들어|들으|들을|이수|필요|채워)'
)
# '지금까지 딴 학점 다 인정되면' — 이수한 학점이 인정되는 것은 원래의 셈이므로 조건으로 치지 않는다
ALL_OK = re.compile(
    r'(?:(?:지금까지|지금|여태(?:까지|껏)?|이제까지|현재까지|내가|제가)\s*)*(?:(?:딴|들은|이수한|취득한|받은)\s*(?:학점|거|것|게|과목)\S{0,2}\s*)?(?:다|전부|모두|싹)\s*인정(?:되면|돼면|된다면|받으면|받는다면|(?:된|받는)다(?:고)?\s*(?:치면|치고|하면))'
)
# '그럼 뭘 들어야 돼'
_TAKE_WHAT = re.compile(
    r'(?<![가-힣])(?:뭐|뭘|머|멀|무엇|무얼|(?:어떤|무슨)\s*(?:거|것|걸|과목|수업))(?:를|을|가|도)?\s*(?:(?:더|이제|지금|앞으로|추가로|그럼)\s*)*(?:들어야|이수해야|수강해야|채워야)'
)
# 구분·때·조건을 함께 말한 물음
_TAKE_PART = re.compile(
    r'영역|인증|면제|학기|학년|내년|올해|방학|계절|추천|부터|먼저|순서|재수강|\d\s*(?:학점|과목|개)|(?<!려)면(?=[\s,?!.]|$)|왜|언제|어디|말고|빼고|대신|가운데|중에'
)
# '뭘 들어야' 앞에 와도 되는 군말
_TAKE_FILL = re.compile(
    r'(?<![가-힣])(?:그럼|그러면|그면|근데|그런데|아니|아|음|그래서|결국|나|난|나는|내가|저|전|저는|제가|이제|지금|앞으로|추가로|더|좀|확실하게|확실히|하려면|할려면|되려면|하기\s*위해(?:서|선|서는)?|졸업(?:을)?\s*(?:하려면|할려면|되려면|하기\s*위해(?:서|선|서는)?|까지)?|요건(?:을)?|모든|다|전부|채우려면|채울려면)(?=\s|$)'
)
# 가정이나 이번 학기 뒤를 말한 것
IF_CLAUSE = re.compile(
    r'(?<!려)(?<!보)(?<!치)(?<!따지)(?<!계산하)(?<!비교하)(?<!말하)면(?=[\s,])(?!\s*(?:되|돼|된|될|됨|끝|충분|다\s*(?:되|돼|채)|졸업))|(?:이번|다음)\s*학기|통과|끝나|마치'
)


def last_clause(text):
    """풀이의 마지막 절(까닭을 적은 앞 절을 뺌)."""
    return re.split(r'므로|때문에|[,.]\s', str(text or '').strip())[-1]


def plain_left(text):
    """학생은 '남은 학점'이라고만 물었는데 풀이가 요건 이름('졸업 잔여학점')으로 바꾼 것을 물은 말로 되돌린다.
    '균형교양 잔여 학점'(남은 균형교양 학점)은 요건 이름이 아니라 그대로 둔다."""
    text = re.sub(r'(?:남은\s*)?졸업\s*잔여\s*학점', '졸업까지 남은 학점', str(text or ''))
    return re.sub(r'(?:남은\s*)?(?<![가-힣])교양\s*잔여\s*학점', '남은 교양 학점', text)


def _asked_rows(sel):
    """고르기의 '물은 것' 줄들."""
    return [asked for asked in sel.get('물은 것') or [] if isinstance(asked, dict)]


def supposes(asked):
    """그 줄에 가정한 과목이나 학점이 있는가."""
    return any((asked.get('가정') or {}).values())


def _other_amount(question):
    """'평점 얼마 넘어야 돼?', '등록금 얼마 더 내야 돼?', '얼마나 걸려?' — 학점이 아닌 다른 것의 양을 물었는가. 앞말이 모르는 말이면 학점으로 본다."""
    return any(m[1] or _MEASURE.search(question[: m.start()]) for m in _HOW_MUCH.finditer(question))


def whole_left(kg, sel, spoken, left, picked, on=()):
    """졸업까지 남은 전체를 물었는가. left: 남은 학점을 물은 말인가, picked: 고른 항목, on: 고른 요건 이름.
    졸업학점·졸업 잔여학점만 골랐으면 그 하나가 아니라 전체를 물은 말일 수 있다('졸업까지 얼마나 남았어')."""
    spoken = str(spoken or '')
    while ALL_OK.search(spoken):
        spoken = ALL_OK.sub(' ' if re.search(r'졸업', spoken) else '졸업까지 ', spoken)
        left = LEFT.search(spoken)
    if _other_amount(spoken):
        return False
    asked = _asked_rows(sel)
    whole_names = (None, '전체', GRADUATION, FREE)

    # '얼마나 더 들으면 졸업할 수 있어?' → '얼마나 더 들어야 졸업…'
    text = re.sub(
        r'(몇\s*학점|얼마나?)(\S{0,3}\s*(?:더\s*)?)(?:들으면|이수하면|채우면|따면)(?=\s*졸업)', r'\1\2들어야', spoken
    )
    if (
        (_REALLY.search(text) or _ALL_LEFT.search(text))
        and set(on) <= set(whole_names)
        and all(a.get('항목') in whole_names and not supposes(a) for a in asked)
        and not _NOT_WHOLE.search(re.sub(r'려면', '려고', text))
    ):
        return True

    text = re.sub(r'(?:몇\s*학점|얼마나?)\S{0,3}\s*(?:더\s*)?(?:들으면|이수하면|채우면|따면)', '몇 학점 들어야', spoken)
    if (
        left
        and not on
        and not asked
        and re.search(r'졸업|(?<!\d)130(?!\d)', text)
        and not _NOT_WHOLE.search(re.sub(r'려면', '려고', text))
    ):  # '졸업까지 남은 학점 계산해줘'
        return True
    overview = kg.by_role('grad_overview') in picked or not picked and any(a.get('항목') == '전체' for a in asked)
    if not overview or any(map(supposes, asked)):
        return False
    return bool(left or _ALL_LEFT.search(text)) and not _NOT_WHOLE.search(text)


def _only_take_what(spoken):
    """다른 대상이나 조건 없이 무엇을 들어야 하는지만 물었는가. '영어 뭐 들어야 돼', '130 채우려면 뭘 들어야 돼'는 아니다."""
    found = _TAKE_WHAT.search(spoken)
    return (
        found
        and not re.search(r'[가-힣A-Za-z0-9※]', _TAKE_FILL.sub(' ', spoken[: found.start()]))
        and re.match(
            r'\s*(?:되|돼|댐|됨|될|하|해|함|한|할|합|만|졸업)\S*(?:\s+(?:졸업|수|있|거|건|것|게|하|되|돼)\S*)*[\s?？!.~ㅋㅎㅠㅜ]*$',
            spoken[found.end() :],
        )
    )


def take_what(kg, sel, spoken, result):
    """'그럼 뭘 들어야 돼' — 졸업하려면 무엇을 들어야 하는지 전체를 물었는가.
    요건을 모두 채우는 데 드는 학점이 졸업학점에서 모자란 학점보다 많을 때만 본다(모자란 학점만 채우면 된다고 답하지 않게)."""
    from ..rules import requirement_rules
    from . import rule_evidence

    reading = sel.get('question_resolved')
    asked_other = any(a.get('항목') not in (None, '전체', GRADUATION, FREE) or supposes(a) for a in _asked_rows(sel))
    short = next((r.get('부족') or 0 for r in result.get('요건별') or [] if r.get('요건') == GRADUATION), 0)
    least = (result.get('모든 요건을 채우는 데 더 들어야 할 학점') or {}).get('최소') or 0
    if asked_other or least <= short:
        return False
    if rule_evidence._other_major(kg, spoken, reading) or '교직' in '%s %s' % (spoken, reading):
        return False
    if not _only_take_what(str(spoken or '')):
        return False
    # 풀이의 마지막 절이 구분이나 과목 이름을 말하면 그것을 물은 것
    clause, ids = last_clause(reading), my_record.row_ids(kg)
    whole = set(ids.get(GRADUATION) or []) | set(ids.get(FREE) or [])
    return (
        '졸업' in '%s %s' % (spoken, clause)
        and not {i for _name, i in requirement_rules.said_requirements(kg, clause)} - whole
        and not any(
            requirement_values._n(node['name']) in requirement_values._n(clause) for node in kg.courses.values()
        )
        and not _TAKE_PART.search(re.sub(r'130\s*학점', ' ', clause))
    )


def asks_really(spoken):
    """'다 채우려면 실제론 더 들어야 되는 거 아냐?'"""
    return bool(_REALLY.search(spoken))


def _first_number(text):
    return int((re.search(r'\d+', str(text or '')) or [0])[0])


def _part_line(need, have, extra, is_free):
    """세 부분 하나의 줄. extra: 졸업 잔여학점으로 세는, 기준을 넘긴 교양·전공 학점."""
    over = have - need
    if over < 0:
        verdict = '%s학점 부족' % judging._num(-over)
    elif over:
        verdict = '%s학점 넘음%s' % (judging._num(over), '(졸업 잔여학점으로 셈)' if extra and not is_free else '')
    else:
        verdict = '딱 맞음'
    line = '기준 %s학점 | 학생 %s학점 | %s' % (need, judging._num(have), verdict)
    if extra and is_free:
        line += ' (자유선택 %s + 기준을 넘긴 교양·전공 %s)' % (judging._num(have - extra), judging._num(extra))
    return line


def _three_parts(result, engine):
    """졸업학점을 이루는 세 부분(교양·전공·자유선택)에서 각각 얼마인지. 세 기준의 합이 졸업학점 기준과 다르면 None."""
    total = result.get('학점 합계') or {}
    have = {'교양 학점': total.get('교양 인정'), '전공 학점': total.get('전공'), FREE: total.get('자유선택')}
    need = {name: _first_number((engine.get(name) or {}).get('기준')) for name in have}
    extra = 0
    if have[FREE] is not None and have[FREE] < need[FREE]:  # 넘긴 몫은 잔여학점으로 셈
        extra = sum(max(0, (have[name] or 0) - need[name]) for name in ('교양 학점', '전공 학점'))
        have[FREE] += extra
    if any(name not in engine or value is None for name, value in have.items()) or sum(need.values()) != _first_number(
        engine[GRADUATION].get('기준')
    ):
        return None
    shown = {} if extra else {FREE: '졸업 잔여학점(자유선택)'}
    return {shown.get(name, name): _part_line(need[name], value, extra, name == FREE) for name, value in have.items()}


def _least_to_take(result, short, left, really):
    """모든 요건을 채우려면 더 들어야 하는 최소 학점의 글. 졸업학점의 부족과 같아 따로 말할 것이 없으면 None."""
    more = result.get('모든 요건을 채우는 데 더 들어야 할 학점') or {}
    low, other = more.get('최소'), more.get('넘긴 학점이 잔여학점에 들어간다면')
    if left and low and low != short:
        text = '%s학점(졸업학점 부족 %s학점보다 큼 — 요건마다 따로 채워야 하기 때문)%s'
        if other in (None, low):
            return text % (low, short, '')
        return text % (
            low,
            short,
            ' | 기준을 넘긴 교양·전공 학점이 졸업 잔여학점에 들어간다면 %s학점(들어가는지는 원문이 정하지 않음)'
            % other,
        )
    if really and low and low == short:
        return '%s학점 — 졸업학점 부족 %s학점과 같음(빠진 과목·영역도 이 학점 안에서 채울 수 있음)' % (low, short)
    return None


def _least_after_passing(kg, passed):
    """지금 듣는 과목을 모두 통과한 뒤에 더 들어야 하는 최소 학점의 글. 셈할 수 없으면 None."""
    from . import combined_sums

    remaining = combined_sums.remain(kg, passed)
    if not remaining:
        return None
    low, other, no_credit = remaining
    credits = lambda value: '%s학점' % judging._num(value)
    if not low:
        text = '0학점 — 확인한 요건의 학점은 모두 채워짐'
    else:
        text = credits(low)
        if other != low:
            text += '(기준을 넘긴 교양·전공 학점이 졸업 잔여학점에 들어간다면 %s — 들어가는지는 원문이 정하지 않음)' % (
                credits(other)
            )
    return text + (' + 0학점 필수 과목 %s' % '·'.join(no_credit) if no_credit else '')


def credit_parts(result, engine, left, really=False, kg=None, after=None):
    """'남은 학점 얼마야?', '넘은 건 어디서 넘은 거야?' → 졸업학점의 세 부분과 더 들어야 하는 최소 학점."""
    parts = _three_parts(result, engine)
    if parts is None:
        return {}
    out = {'졸업학점을 이루는 세 부분': parts}
    least = _least_to_take(result, engine[GRADUATION].get('부족') or 0, left, really)
    if least:
        out['모든 요건을 채우려면 더 들어야 하는 최소 학점'] = least
    then = _least_after_passing(kg, after[0]) if left and after and kg else None
    if then:
        out['지금 듣는 과목을 모두 통과하면 그 뒤에 더 들어야 하는 최소 학점'] = then
    return out


def to_go(result, engine, whole):
    """남은 학점을 물은 요건에서 앞으로 더 들어야 하는 학점(그 안의 채우지 못한 요건 때문에 더 들어야 하는 만큼 포함)."""
    lack = engine[whole].get('부족') or 0
    least = (result.get('구분마다 더 들어야 하는 최소 학점') or {}).get(whole) or 0
    if least <= lack or whole != '교양 학점':
        return '%s학점(남은 학점 전체)' % lack
    return '최소 %s학점 — %s, 그 안의 아직 채워지지 않은 요건을 채울 과목을 들어야 함' % (
        least,
        '합계로는 %s학점 부족하지만' % lack if lack else '교양 합계 기준은 이미 채웠지만',
    )
