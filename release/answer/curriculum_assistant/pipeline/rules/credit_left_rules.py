"""학생이 말한 학점에서 기준까지 남은 학점을 셈한다('전공 60, 교양 30 들었어요. 졸업까지 몇 학점 남았어요?').

said_left가 입구다. 말한 학점은 understanding/said_credits가 읽은 것(sel['said_credits'], 아래에서 heard)만 쓴다.
셈하는 차례: 최소전공·심화전공 나누기 → 구분 하나에서 남은 학점 → '다른 건 다 했다'는 말 → 졸업까지 남은 학점.
다른 파일은 credit_rules를 거쳐 부른다."""

import re
from dataclasses import dataclass
from decimal import Decimal

from ..understanding import credit_observations
from . import requirement_rules
from .shared import USUAL, WITHIN, credit_cap, decimal_text, put_row, with_josa

TO_GRADUATION = '졸업까지 남은 학점'
MAJOR_PARTS = ('전공필수', '전공선택')
THREE_PARTS = ('교양', '전공', '자유선택')  # 졸업학점을 이루는 세 구분
FREE_PART = '졸업 잔여학점(자유선택)'
ZERO = Decimal(0)

_READS_LEFT = re.compile(
    r'졸업(?:까지|하려면|에|하기\s*(?:위해|까지)\S{0,2})\s*(?:(?:남은|남는|부족한|모자란|필요한|더|추가로?|총|앞으로|몇\s*학점\S{0,2}|얼마나?|(?:이수|들어)\S{0,3}\s*(?:할|하는))\s*){1,4}(?:학점|필요|남|부족|모자|들어야|이수해야)'
)

_IF_DONE = re.compile(
    r'(?:통과|패스|이수하|이수한다|따|듣고\s*나|들으|끝나|끝내|마치|채우)\S{0,2}면|(?:들은|이수한|끝난|마친|통과한)\s*(?:후|뒤|다음)|(?:예정|계획|들을|들으려|신청|수강|듣고\s*있|듣는\s*중)[^.!?]*[.,!~\s]+(?:그러면|그럼|그렇게\s*(?:되|하)면)|가능|할\s*수\s*있'
)

_ASKING = re.compile(
    r'[?？]|몇|얼마|얼만|뭐|뭘|뭔|무엇|어떤|무슨|언제|어디|어떻|왜|알려|말해|계산|정리|보여|되나|되냐|되지|되는|돼|될|가능|괜찮|맞[아지나는]|나요|까요?(?![가-힣])|는지|남[았은아는]|부족|모자|충분|끝[나났]'
)

_MET_CLAUSE = re.compile(
    r'(?:교양|균교|기교|확교|전공|전필|전선|자유\s*선택|자선|잔여)\S{0,4}\s*(?:(?:다|모두|전부|이미|싹)\s*)+(?:했|들었|채웠|끝냈|이수했|됐|해서|채워서|들어서|채우고|하고|듣고)\S{0,4}'
)  # '자유선택은 다 했고 …'의 구분은 물은 것이 아님

_WHICH_HOW_MUCH = re.compile(r'(?:뭐|뭘|무엇|무슨|어디|어떤)\S{0,3}\s*(?:\S{1,4}\s+)?(?:얼마|얼만|몇)')


def said_left(kg, note, sel):
    """말한 학점으로 셈한 남은 학점을 '계산' 칸의 맨 앞에 넣고, 질문 풀이를 그 셈에 맞춘다."""
    heard = (sel or {}).get('said_credits') or {}
    note = _explain_other_department(told_only(kg, note, sel), heard)
    out = _with_left_row(kg, note, sel)
    row = out['계산'][0] if out is not note else {}
    if row:
        out = requirement_rules.known_words(out)
    asked, answer = str(row.get('계산') or ''), str(row.get('답'))
    question = str(note.get('질문') or '').strip()
    if asked == TO_GRADUATION:
        out = _explain_gap(out, answer)
        read = _reading_to_graduation(question, heard, answer)
        if not read:
            out = _drop_counted_free(out, answer)
            read = _reading_by_part(question, heard, answer)
    elif asked.endswith('에서 남은 학점') and heard.get('다 채웠는지') and '까지 모두 이수하면' in answer:
        area = re.sub(r'에서 남은 학점$', '', asked)
        out = _with_after_row(out, heard, area)
        read = _reading_enough(question, area)
    else:
        read = None
    read = read or _reading_corrected(question, heard)
    return dict(out, **{'질문 풀이': read}) if read else out


def _confirmed_rows(note):
    """프로그램이 확정해 둔 비교 행들. 없으면 빈 목록."""
    return note.get('프로그램이 확정한 값') or []


def _explain_other_department(note, heard):
    """말한 전공 학점에서 타 학과 전공을 뺐으면, 비교 행의 수가 말한 수와 다른 까닭을 적는다."""
    moved = heard.get('타과로 뺌')
    if not moved:
        return note
    why = (
        '말한 전공 %s학점에서 타 학과 전공 %s학점을 뺀 값(타 학과 전공은 전공이 아니라 졸업 잔여학점의 자유선택으로 셈)'
        % tuple(moved)
    )
    rows = [
        (
            dict(r, **{'학생이 말한 학점의 뜻': why})
            if isinstance(r, dict) and r.get('요건') == '전공' and r.get('학생이 말한 학점')
            else r
        )
        for r in _confirmed_rows(note)
    ]
    return dict(note, **{'프로그램이 확정한 값': rows})


def _explain_gap(note, answer):
    """졸업학점의 비교 행(합계만 본 부족)이 '졸업까지 남은 학점'과 다르면 그 행에 뜻을 적는다."""
    total = re.match(r'(\d+)학점', answer)
    if not total:
        return note
    short = [
        r
        for r in _confirmed_rows(note)
        if isinstance(r, dict) and r.get('요건') == '졸업학점' and r.get('부족 학점') not in (None, '0')
    ]
    if short and short[0]['부족 학점'] != total[1]:
        meaning = (
            '학점 합계만 본 부족. 구분마다의 기준까지 모두 채우려면 %s학점이 남음(계산의 "졸업까지 남은 학점")'
            % total[1]
        )
        rows = [dict(r, **{'이 값의 뜻': meaning}) if r is short[0] else r for r in _confirmed_rows(note)]
        return dict(note, **{'프로그램이 확정한 값': rows})
    return note


def _drop_counted_free(note, answer):
    """총학점에서 자유선택을 셈했으면, 확인하지 못한 요건의 이름에서 졸업 잔여학점을 뺀다."""
    if not re.match(r'(\d+)학점', answer) or '자유선택으로 셈' not in answer:
        return note
    rows = [
        (
            dict(r, **{'이름': [x for x in r['이름'] if not str(x).startswith('졸업 잔여학점')]})
            if isinstance(r, dict)
            and isinstance(r.get('이름'), list)
            and '확인하지 못한 졸업요건' in str(r.get('확정한 것'))
            else r
        )
        for r in _confirmed_rows(note)
    ]
    return dict(note, **{'프로그램이 확정한 값': rows})


def _reading_to_graduation(question, heard, answer):
    """졸업까지 남은 학점이 모두 얼마인지 물은 질문의 풀이. 아니면 None."""
    if '까지 모두 이수하면' in answer and _asks_both_amounts(question, heard):
        taking = ' 듣거나 앞으로 들을' if heard.get('들을') else ' 듣는'
        return '%s — 지금까지 말한 학점으로 졸업까지 몇 학점이 남았는지 묻는다. 지금까지 이수한 것만 셌을 때 남은 학점과, %s 학점까지 모두 이수하면 남는 학점을 함께 답한다' % (
            question,
            '지금' + taking if heard.get('듣는') else '앞으로 들을',
        )
    if re.search(r'졸업\s*까지(?:는|은)?\s*(?:요)?[\s?？!.~]*$', question):
        return '지금까지 말한 학점으로 졸업까지 남은 학점이 모두 몇 학점인지 묻는다'
    return None


def _reading_by_part(question, heard, answer):
    """'뭐가 얼마나 남았어?', '3학점짜리로만 채우면 몇 과목?'의 풀이. 아니면 None."""
    if re.match(r'(\d+)학점', answer) and _WHICH_HOW_MUCH.search(question):
        return (
            '%s — 말한 학점으로 졸업까지 구분마다(전공·교양·졸업 잔여학점) 몇 학점이 남았고 모두 합쳐 몇 학점인지 묻는다'
            % question
        )
    if (
        heard.get('한 과목 학점')
        and ' + ' in answer.split('최소 ')[-1]
        and not re.search(r'교양|균교|기교|확교|전공|전필|전선|자유\s*선택|잔여', _MET_CLAUSE.sub(' ', question))
    ):
        return (
            '%s — 남은 학점을 모두 %d학점짜리 과목으로만 채우면 졸업까지 최소 몇 과목인지 묻는다(남은 구분을 모두 합쳐)'
            % (question, heard['한 과목 학점'])
        )
    return None


def _asks_both_amounts(question, heard):
    """남은 양만 물어, 듣는 학점을 넣은 값과 넣지 않은 값을 함께 답해야 하는 질문인가."""
    asks_amount = re.search(r'몇|얼마|얼만|남[았은아는]|모자|부족|까지\S{0,2}\s*[?？!.~]*\s*$', question)
    return (
        heard.get('물음')
        and (asks_amount or not _ASKING.search(question))
        and not heard.get('한 과목 학점')
        and not heard.get('한 학기 학점')
        and not _IF_DONE.search(question)
        and not _WHICH_HOW_MUCH.search(question)
    )


def _reading_enough(question, area):
    """'이제 전공은 끝난 거지?'의 질문 풀이."""
    return '%s — 이수한 학점에 지금 듣거나 앞으로 들을 학점까지 더한 결과로 %s 더 들을 것이 없는지 묻는다(지금까지 이수한 학점만으로 답하지 않음)' % (
        question,
        area + '은' if area.startswith('전공') else with_josa(area, '은', '는'),
    )


def _reading_corrected(question, heard):
    """'(전공 60 → 지금 듣는 게 전공 9야) 아 아니다 전공 12네' — 고친 것이 듣는 학점이면 그렇다고 적는다. 아니면 None."""
    from ..understanding import said_credits

    plan = heard.get('듣는') or heard.get('들을') or []
    had = {part: credits for part, credits in heard.get('들음') or [] if part}
    if not (
        heard.get('이어받음')
        and len(plan) == 1
        and plan[0][0] in had
        and not heard.get('물음')
        and not heard.get('물은 구분')
        and '?' not in question
        and said_credits.FIXING.match(question)
    ):
        return None
    part, credits = plan[0]
    return '%s — 앞에서 말한 %s %s 학점을 %s학점으로 고쳐 말함(이수한 학점이 아님). 이수한 %s학점에 그 %s학점을 더하면 몇 학점이고 기준까지 몇 학점이 모자란지 답한다' % (
        question,
        '지금 듣는' if heard.get('듣는') else '앞으로 들을',
        part,
        credits,
        had[part],
        credits,
    )


def _with_after_row(note, heard, area):
    """구분을 말하지 않은 듣는 학점이 모두 이 구분에 들어간다고 볼 때의 비교 행을 맨 앞에 더한다('전공 66 들었고 이번에 12 듣는 중')."""
    rows = _confirmed_rows(note)
    base = next((r for r in rows if isinstance(r, dict) and r.get('요건') == area and r.get('학생이 말한 학점')), None)
    plans = [*(heard.get('듣는') or []), *(heard.get('들을') or [])]
    more = sum((Decimal(v) for part, v in plans if part is None), ZERO)
    if not base or not more or any(isinstance(r, dict) and r.get('더한 뒤 학점') for r in rows):
        return note
    now = Decimal(str(base['학생이 말한 학점']))
    after = now + more
    left = max(ZERO, Decimal(str(base['기준 학점'])) - after)
    row = {
        '확정한 것': '더 들은 뒤의 학점과 원문 기준 비교',
        '요건': area,
        '지금 학점': decimal_text(now),
        '더 들을 학점': decimal_text(more),
        '더한 뒤 학점': decimal_text(after),
        **{k: base[k] for k in ('기준 학점', '기준 조건', '기준 교육과정') if k in base},
        '결과': '부족' if left else '충족',
        '부족 학점': decimal_text(left),
        '전제': '지금 듣거나 앞으로 들을 %s학점이 모두 %s 과목이고 모두 이수할 때' % (decimal_text(more), area),
        **({'출처': base['출처']} if base.get('출처') else {}),
    }
    return dict(note, **{'프로그램이 확정한 값': [row, *rows]})


# 묻지 않고 학점만 말한 질문


def told_only(kg, note, sel):
    """학점을 말하기만 한 질문('이번에 18학점 듣고 있어')의 풀이를, 지금까지 말한 학점을 기준과 견주는 말로 적는다."""
    from ..understanding import said_credits

    heard = (sel or {}).get('said_credits') or {}
    question, read = str(note.get('질문') or '').strip(), str(note.get('질문 풀이') or '')
    if (
        not read
        or not heard.get('이어받음')
        or any(heard.get(k) for k in ('물음', '물은 구분', '다 채웠는지', '목표', '나머지 다 함'))
        or _ASKING.search(question)
        or said_credits.FIXING.match(question)
        or not heard.get('이어 말함')
        and _reads_only_said(kg, read, heard)
    ):
        return note
    had, now, plan = (heard.get(k) or [] for k in ('들음', '듣는', '들을'))
    if not had and not heard.get('다 채움'):
        return note
    told = [
        '이수한 학점 %s' % _listed(had, '모두 ') if had else '',
        '다 채웠다는 %s' % '·'.join(heard['다 채움']) if heard.get('다 채움') else '',
        '지금 듣는 학점 %s' % _listed(now) if now else '',
        '앞으로 들을 학점 %s' % _listed(plan) if plan else '',
    ]
    if _covers_graduation(heard):
        too = '와, %s 학점까지 모두 이수하면 몇 학점이 남는지' % ('지금 듣는' if now else '앞으로 들을')
        ask = '이 학점으로 졸업까지 남은 학점이 몇 학점인지%s 묻는 것으로 본다' % (too if now or plan else '')
    else:
        ask = '이 학점으로 그 구분의 기준까지 몇 학점이 모자란지 묻는 것으로 본다'
    read = '%s — 학생이 지금까지 말한 것은 %s이다. %s' % (question, ', '.join(x for x in told if x), ask)
    return dict(note, **{'질문 풀이': read})


def _reads_only_said(kg, read, heard):
    """질문 풀이에 나온 요건이 모두 학생이 말한 구분(또는 그것을 품거나 그 안에 든 구분)인가."""
    said = {
        '졸업 잔여학점' if part == '자유선택' else part
        for k in ('들음', '듣는', '들을')
        for part, _v in heard.get(k) or []
        if part
    } | set(heard.get('다 채움') or [])
    kin = said | {WITHIN.get(a) for a in said} | {a for a, b in WITHIN.items() if b in said} | {'졸업학점'}
    return not {name for name, _i in requirement_rules.said_requirements(kg, read)} - kin


def _listed(credits, head=''):
    """[['전공', '12'], [None, '6']] → '18학점(그중 전공 12학점)'."""
    named = ', '.join('%s %s학점' % (part, v) for part, v in credits if part)
    if not sum((Decimal(v) for part, v in credits if part is None), ZERO):
        return named
    whole = sum((Decimal(v) for _part, v in credits), ZERO)
    return '%s학점%s' % (head + decimal_text(whole), '(그중 %s)' % named if named else '')


def _covers_graduation(heard):
    """총학점, 또는 교양과 전공을 모두 말했는가."""
    parts = {part for part, _v in heard.get('들음') or []} | set(heard.get('다 채움') or [])
    return None in parts or '교양' in parts and ('전공' in parts or set(MAJOR_PARTS) <= parts)


# 셈하기


def _with_left_row(kg, note, sel):
    """말한 학점으로 셈할 수 있으면 그 줄을 '계산' 칸의 맨 앞에 넣은 작성 입력, 아니면 받은 그대로."""
    from ..understanding.student_conditions import need_of

    heard = (sel or {}).get('said_credits')
    rows = [r for r in _confirmed_rows(note) if isinstance(r, dict) and r.get('학생이 말한 학점')]
    if (
        not heard
        or credit_observations.basis(kg, sel)['kind'] != 'current'
        or any('2026' not in str(r.get('기준 교육과정')) or r.get('결과') not in ('부족', '충족') for r in rows)
        or len({r.get('요건') for r in rows}) < len(rows)
    ):
        return note
    need, cap = need_of(kg), credit_cap(kg)
    row = requirement_rules.split_major(kg, note, heard, need)
    if row:
        return put_row(note, row)
    area_rows = _left_in_areas(heard, need, bool(sel.get('말한 과목의 학점 합')))
    if area_rows:
        return dict(note, **{'계산': area_rows + list(note.get('계산') or [])})
    # 묻는 말이 없어도 질문 풀이가 '졸업까지 남은 학점'이면 작성 모델은 그 합을 답하므로 셈해 준다
    reads_left = _covers_graduation(heard) and _READS_LEFT.search(str(note.get('질문 풀이') or ''))
    if not heard['물음'] and not reads_left:
        return note
    row = _left_when_rest_done(heard, need, cap)
    if row:
        return put_row(note, row)
    text = _left_to_graduation(heard, need, cap)
    return put_row(note, {'계산': TO_GRADUATION, '답': text}) if text else note


def _credits(pairs):
    """[(구분, 글자 또는 수)] → [(구분, Decimal)]."""
    return [(part, Decimal(v)) for part, v in pairs]


def _had(heard):
    """구분마다 이수했다고 말한 학점(None은 구분을 말하지 않은 총학점)."""
    return dict(_credits((part, v) for part, v in heard['들음'] if v is not None))


def _total(pairs):
    """[(구분, 학점)]의 학점 합."""
    return sum((v for _part, v in pairs), ZERO)


def _per_term(heard, left):
    """남은 학점을 학기에 나눈 말 — '한 학기에 18학점씩 들으면 몇 학기?' 또는 '4학기 남았는데 한 학기에 몇 학점씩?'. 묻지 않았으면 빈 글자."""
    terms, per_term = heard.get('학기 수'), heard.get('한 학기 학점')
    if per_term and left > 0:
        exact = left / per_term
        whole = int(exact.to_integral_value(rounding='ROUND_CEILING'))
        return '. 한 학기에 %d학점씩 들으면 %d학기가 걸림(%s ÷ %d = %s%s)' % (
            per_term,
            whole,
            decimal_text(left),
            per_term,
            decimal_text(exact.quantize(Decimal('0.1'))),
            '' if exact == whole else ', 올림',
        )
    if not terms or terms < 2 or left <= 0:
        return ''
    average = left / terms
    rounded = average.quantize(Decimal('0.1'))
    return '. 말한 %d개 학기에 고르게 나누면 한 학기에 평균 %s%s학점' % (
        terms,
        '' if average == rounded else '약 ',
        decimal_text(rounded),
    )


def _per_course(heard, parts):
    """'3학점짜리로만 하면 최소 몇 개?' — 구분마다 따로 채워야 하므로 구분마다 올림해 더한다. parts: [(구분, 남은 학점)]. 묻지 않았으면 빈 글자."""
    size = heard.get('한 과목 학점')
    parts = [(part, v) for part, v in _credits(parts) if v > 0]
    if not size or not parts:
        return ''
    counts = [(part, int((v / size).to_integral_value(rounding='ROUND_CEILING'))) for part, v in parts]
    if len(counts) > 1:
        how = '(%s — 구분마다 따로 채워야 하므로 구분마다 올림)' % ' + '.join('%s %d과목' % x for x in counts)
    else:
        left = parts[0][1]
        how = '(%s ÷ %d%s)' % (decimal_text(left), size, '' if left % size == 0 else ', 올림')
    return '. 이 %s학점을 한 과목에 %d학점씩 채우면 최소 %d과목%s' % (
        decimal_text(_total(parts)),
        size,
        sum(n for _part, n in counts),
        how,
    )


# 구분 하나에서 남은 학점


@dataclass
class _AreaCredits:
    """물은 구분 하나의 학점."""

    area: str
    need: dict  # 기준 학점 {구분: 학점}
    got: Decimal  # 이수한 학점
    unsaid: bool  # 이수한 학점을 말하지 않아 0으로 셈
    now: dict  # 전공을 전공필수·전공선택으로 나눠 말했으면 그 둘의 이수 학점
    after: dict  # 지금 듣거나 앞으로 들을 것까지 이수한 뒤의 그 둘
    more: Decimal  # 이 구분이라고 말한, 지금 듣거나 앞으로 들을 학점
    left: Decimal  # 지금 남은 학점
    last: Decimal  # 그것까지 이수한 뒤 남는 학점

    @property
    def apart(self):
        """한쪽이 기준을 넘어 전공필수와 전공선택을 따로 세야 하는가. 넘긴 전공선택은 전공필수를 채우지 않는다."""
        return any(v > self.need[part] for part, v in self.after.items())


def _left_in_areas(heard, need, summed=False):
    """구분을 물었는데 비교 행만으로는 셈이 끝나지 않을 때의 줄들 — '전공 60 들었는데 2학기 남았어. 전공 한 학기에 몇 학점씩?', '전필 6 전선 12 남았어. 전공 몇 학점 남은 거야?'."""
    asked = heard.get('물은 구분')
    if not asked:
        return []
    plans = _credits(heard['듣는'] + heard['들을'])
    needs_sum = any(heard.get(k) for k in ('학기 수', '한 학기 학점', '바꿔 셈', '한 과목 학점', '다 채웠는지'))
    plan_for_part = len(asked) == 1 and any(part is None or WITHIN.get(part) == asked[0] for part, _v in plans)
    if not needs_sum and (summed or not plan_for_part):
        return []
    unnamed = _unnamed_plans(heard, plans)
    rows = []
    for area in asked:
        credits = _area_credits(heard, need, area, plans)
        if credits:
            rows.append({'계산': '%s에서 남은 학점' % area, '답': _area_answer(heard, credits, plans, unnamed)})
    return rows


def _unnamed_plans(heard, plans):
    """구분을 말하지 않은 듣는·들을 학점 가운데 물은 구분에 들어갈 수 있는 몫."""
    if len(heard['물은 구분']) != 1:
        return ZERO
    unnamed = sum((v for part, v in plans if part is None), ZERO)
    area = heard['물은 구분'][0]
    if unnamed and heard.get('몫 나머지') and {area, WITHIN.get(area)} & set(heard.get('몫 구분') or []):
        # '이번 학기에 18학점 듣는데 그중 교양은 3이야'의 나머지 15는 교양이 아니다
        unnamed = max(ZERO, unnamed - Decimal(heard['몫 나머지']))
    return unnamed


def _area_credits(heard, need, area, plans):
    """물은 구분의 학점. 이수한 학점을 모르거나 이미 다 채웠다고 말했으면 None."""
    had, full = _had(heard), heard['다 채움']
    got, now = had.get(area), {}
    if area == '전공' and area not in had and area not in full:
        said = [part for part in MAJOR_PARTS if part in had or part in full]
        if len(said) == 2:
            now = {part: had[part] if part in had else need[part] for part in said}
            got = sum(now.values())
    # '교양 34 전공 78 들었어. 3학점짜리 자유선택 몇 과목 더?'
    unsaid = (
        got is None
        and area == '자유선택'
        and bool(heard.get('한 과목 학점'))
        and bool({'교양', '전공', *MAJOR_PARTS} & set(had))
    )
    if unsaid:
        got = ZERO
    if got is None or need.get(area) is None or area in full:
        return None
    more = sum((v for part, v in plans if part == area or WITHIN.get(part) == area), ZERO)
    left = max(ZERO, need[area] - got)
    after = {part: v + sum((w for p, w in plans if p == part), ZERO) for part, v in now.items()}
    credits = _AreaCredits(area, need, got, unsaid, now, after, more, left, max(ZERO, left - more))
    if credits.apart:
        credits.left = sum(max(ZERO, need[part] - v) for part, v in now.items())
        whole = sum((w for p, w in plans if p == area), ZERO)
        credits.last = max(ZERO, sum(max(ZERO, need[part] - v) for part, v in after.items()) - whole)
    return credits


def _area_answer(heard, credits, plans, unnamed):
    """구분 하나에서 남은 학점의 답."""
    area, last = credits.area, credits.last
    text = _with_named_plans(heard, credits, _area_now(credits))
    if unnamed and last:
        last = max(ZERO, last - unnamed)
        if heard.get('다 채웠는지') and not credits.more:
            text = '지금 듣거나 앞으로 들을 %s학점이 모두 %s 과목이고 그것까지 모두 이수하면 %s. 지금까지 이수한 것만 세면 아직 %s' % (
                decimal_text(unnamed),
                area,
                _reached(credits, unnamed, last),
                text,
            )
        else:
            text += '. 지금 듣거나 앞으로 들을 %s학점(모두 %s이면)까지 이수하면 %s학점' % (
                decimal_text(unnamed),
                area,
                decimal_text(last),
            )
    if credits.now and not any(part == area for part, _v in plans) and not unnamed:
        parts = [(part, max(ZERO, credits.need[part] - v)) for part, v in credits.after.items()]
    else:
        parts = [(area, last)]
    text += _per_term(heard, last) + _per_course(heard, parts)
    inside = _inside_requirements(heard, credits)
    if inside:
        text += '. 학점 합계만 본 값이라, %s을 각각 채웠는지는 말한 학점만으로 알 수 없음' % inside
    if credits.unsaid:
        text += '. 자유선택을 이수한 것이 있으면 그만큼 줄어듦'
    return text


def _area_now(credits):
    """지금까지 이수한 것만 셌을 때 남은 학점."""
    area, need = credits.area, credits.need
    if credits.apart:
        return '%s학점(%s — 전공필수와 전공선택은 따로 채워야 함)' % (
            decimal_text(credits.left),
            _part_by_part(need, credits.now),
        )
    if not credits.left:
        return '없음(기준 %s학점을 채움)' % decimal_text(need[area])
    parts = ' + '.join('%s %s' % (part, decimal_text(max(ZERO, need[part] - v))) for part, v in credits.now.items())
    return '%s학점(기준 %s − 이수한 %s%s)' % (
        decimal_text(credits.left),
        decimal_text(need[area]),
        decimal_text(credits.got),
        ' = %s' % parts if parts else '',
    )


def _part_by_part(need, credits):
    """'전공필수 18학점은 3학점 모자람(기준 21), 전공선택 60학점은 채움(기준 57)'."""
    out = []
    for part, v in credits.items():
        if v >= need[part]:
            state = '채움(기준 %s)' % decimal_text(need[part])
        else:
            state = '%s학점 모자람(기준 %s)' % (decimal_text(need[part] - v), decimal_text(need[part]))
        out.append('%s %s학점은 %s' % (part, decimal_text(v), state))
    return ', '.join(out)


def _with_named_plans(heard, credits, text):
    """이 구분이라고 말한 듣는·들을 학점까지 이수했을 때를 더한 답."""
    more, last = credits.more, credits.last
    if not more:
        return text
    if credits.apart and last:
        return (
            '지금 듣거나 앞으로 들을 %s학점까지 모두 이수하면 그래도 %s학점 모자람(%s). 지금까지 이수한 것만 세면 %s'
            % (
                decimal_text(more),
                decimal_text(last),
                _part_by_part(credits.need, credits.after),
                text,
            )
        )
    if heard.get('다 채웠는지') and credits.left:
        return '지금 듣거나 앞으로 들을 %s학점까지 모두 이수하면 %s. 지금까지 이수한 것만 세면 %s' % (
            decimal_text(more),
            _reached(credits, more, last),
            text,
        )
    return text + '. 지금 듣거나 앞으로 들을 %s학점까지 이수하면 %s학점' % (decimal_text(more), decimal_text(last))


def _reached(credits, more, last):
    """more학점을 더 이수한 뒤 기준을 채우는지."""
    got = credits.got
    sums = tuple(decimal_text(v) for v in (got, more, got + more, credits.need[credits.area]))
    if last:
        return '그래도 %s학점 모자람(%s + %s = %s학점, 기준 %s학점)' % (decimal_text(last), *sums)
    return '학점 합계는 채워짐(%s + %s = %s학점, 기준 %s학점)' % sums


def _inside_requirements(heard, credits):
    """'이제 전공은 끝난 거지?'에 학점 합계만으로 답할 때 함께 밝힐, 그 구분 안의 요건."""
    if not heard.get('다 채웠는지') or any(WITHIN.get(part) == credits.area for part in _had(heard)):
        return ''
    if credits.area == '교양':
        return '기초교양과 균형교양(영역별 과목 포함)'
    must, choice = (credits.need.get(part) for part in MAJOR_PARTS)
    if credits.area == '전공' and must and choice:
        return '전공필수 %s학점(정해진 9과목을 모두 이수)과 전공선택 %s학점' % (
            decimal_text(must),
            decimal_text(choice),
        )
    return ''


# '다른 건 다 했다'고 말했을 때


def _left_when_rest_done(heard, need, cap=None):
    """'전선만 12학점 남았어. 다른 건 다 함. 그럼 몇 학점 더 들으면 졸업이야?' — 말하지 않은 구분은 모두 채운 것으로 세어 셈한 줄. 그런 말이 아니면 None."""
    had, full = _had(heard), set(heard['다 채움'])
    if (
        not heard.get('나머지 다 함')
        or not had
        or None in had
        or heard['목표']
        or any(need.get(part) is None for part in had)
        or any(WITHIN.get(part) in had for part in had)
    ):
        return None
    left = {part: max(ZERO, need[part] - v) for part, v in had.items() if part not in full}
    open_parts = [part for part, v in left.items() if v]
    more = {}
    for part, v in _credits(heard['듣는'] + heard['들을']):
        if part is None and len(open_parts) == 1:
            part = open_parts[0]
        more[part] = more.get(part, 0) + v
    free = _free_not_mentioned(heard, had, need, full, cap)
    unnamed = more.pop(None, 0) if len(open_parts) > 1 else 0  # 남은 구분이 둘 이상인데 어디에 들을지 말하지 않은 학점
    if any(part not in left for part in more) or unnamed and more:
        return None
    after = {part: max(ZERO, v - more.get(part, 0)) for part, v in left.items()}
    last = max(ZERO, sum(after.values()) - unnamed)
    text = _sum_by_part(left)
    if more:
        text = '지금까지 이수한 것만 세면 %s. 지금 듣거나 앞으로 들을 %s까지 모두 이수하면 %s' % (
            text,
            '과 '.join('%s %s학점' % (part, decimal_text(v)) for part, v in more.items()),
            _sum_by_part(after),
        )
    if unnamed:
        text = '지금까지 이수한 것만 세면 %s. 지금 듣거나 앞으로 들을 %s학점이 모두 그 안에 들어가면 %s학점' % (
            text,
            decimal_text(unnamed),
            decimal_text(last),
        )
    text += _per_term(heard, last)
    if not unnamed:
        text += _per_course(heard, list(after.items()))
    text += '. 다른 것은 모두 채웠다고 말한 대로 셈한 값(말한 대로가 아니면 그만큼 늘어남)'
    if free:
        text += '. 졸업 잔여학점(자유선택) %s학점을 아직 이수하지 않았다면 그것까지 더해 %s학점' % (
            decimal_text(free),
            decimal_text(last + free),
        )
    return {'계산': TO_GRADUATION, '답': text}


def _free_not_mentioned(heard, had, need, full, cap):
    """'전공만 18학점 남았어'라고 했을 때 잊었을 수 있는 자유선택의 남은 학점. 따질 필요가 없으면 None."""
    if (
        heard['나머지 다 함'] != '만'
        or None in (need.get('자유선택'), need.get('전공'), need.get('교양'))
        or '자유선택' in had
        or '자유선택' in full
    ):
        return None
    over_major = max(ZERO, had.get('전공', ZERO) - need['전공'])
    over_general = max(ZERO, min(had.get('교양', ZERO), cap or Decimal(999)) - need['교양'])
    return max(ZERO, need['자유선택'] - over_major - over_general)


def _sum_by_part(credits):
    """{'전공': 12, '교양': 3} → '15학점 — 전공 12학점 + 교양 3학점'."""
    parts = ' + '.join(
        '%s %s학점' % (FREE_PART if part == '자유선택' else part, decimal_text(v)) for part, v in credits.items() if v
    )
    return '%s학점%s' % (decimal_text(sum(credits.values())), ' — ' + parts if parts else '')


# 졸업까지 남은 학점


@dataclass
class _Told:
    """학생이 말한 학점."""

    heard: dict
    need: dict  # 기준 학점 {구분: 학점}, None은 졸업학점
    had: dict  # 이수한 학점 {구분: 학점}, None은 구분을 말하지 않은 총학점
    full: set  # 다 채웠다고 말한 구분
    goal: dict  # 채우겠다고 말한 구분의 목표 학점(말하지 않았으면 None)
    now: list  # 지금 듣는 [(구분, 학점)]
    later: list  # 앞으로 들을 [(구분, 학점)]

    @property
    def plans(self):
        """지금 듣는 것과 앞으로 들을 것을 이은 [(구분, 학점)]."""
        return self.now + self.later

    @property
    def plan_groups(self):
        """말한 것만 [('지금 듣는', …), ('앞으로 들을', …)]."""
        return [(name, xs) for name, xs in (('지금 듣는', self.now), ('앞으로 들을', self.later)) if xs]


def _left_to_graduation(heard, need, cap):
    """'교양 30, 전공 60 들었어요. 졸업까지 몇 학점 남은 거야?'의 답. 셈할 수 없으면 None.
    구분마다 모자란 몫을 더한다. 말하지 않은 구분은 이수한 것이 없다고 보고 그렇다고 밝힌다. 기준을 넘긴 교양(상한까지)·전공은 졸업 잔여학점을 채운 것으로 센다."""
    if any(need.get(part) is None for part in (None, *THREE_PARTS)):
        return None
    told = _Told(
        heard,
        need,
        had={part: None if v is None else Decimal(v) for part, v in heard['들음']},
        full=set(heard['다 채움']),
        goal={part: None if v is None else Decimal(v) for part, v in heard['목표']},
        now=_credits(heard['듣는']),
        later=_credits(heard['들을']),
    )
    free = _free_in_total(told)
    if free is not None:
        if free < 0 or told.had.get('자유선택', free) != free:
            return None
        told.had = {**{part: v for part, v in told.had.items() if part}, '자유선택': free}
    if None in told.had:
        return _left_of_total(told)
    parts = _sort_into_three(told)
    skip = set(heard.get('뺄 구분') or [])
    if parts is None or skip - set(THREE_PARTS):
        return None
    said, split, unsaid = parts
    sheet = _Sheet(need, cap, skip)
    text = _left_with_plans(told, sheet, said, split)
    if not text:
        return None
    if told.full:
        full = sorted(told.full)
        text += '. 다 채웠다고 말한 %s은 기준 학점(%s)을 채운 것으로 셈' % (
            '·'.join(full),
            '·'.join('%s %s' % (part, _plain(need[part])) for part in full),
        )
    if free:
        text += '. 말한 총학점에서 교양과 전공을 뺀 %s학점은 자유선택으로 셈' % _plain(free)
    if unsaid == ['자유선택']:
        text += '. 자유선택을 이수한 것이 있으면 그만큼 줄어듦'
    elif unsaid:
        text += '. 말하지 않은 %s은 이수한 것이 없다고 본 값이라, 이수한 것이 있으면 그만큼 줄어듦' % '·'.join(unsaid)
    if sheet.excess_used:
        text += '. ' + USUAL
    return text


def _home(part):
    """전공필수 → 전공처럼, 그 구분이 들어 있는 큰 구분."""
    return WITHIN.get(part, part)


def _plain(value):
    """Decimal이면 '12'·'1.5'처럼 적은 글, 아니면 그대로 글로 바꾼 것."""
    return decimal_text(value) if isinstance(value, Decimal) else str(value)


def _free_in_total(told):
    """'총 95학점 들었는데 그중 교양이 40, 전공이 45예요' — 나머지 10학점은 자유선택이다. 그런 말이 아니면 None."""
    had = told.had
    major = had.get('전공', sum(had[part] for part in MAJOR_PARTS) if set(MAJOR_PARTS) <= set(had) else None)
    if None not in had or '교양' not in had or major is None or told.full or any(not part for part, _v in told.plans):
        return None
    return had[None] - had['교양'] - major


def _left_of_total(told):
    """'총 95학점 들었고 이번 학기에 18학점 듣고 있는데 졸업까지 몇 학점 남아요?' — 총학점만 말했을 때의 답."""
    if told.full or told.goal:
        return None
    goal, had = told.need[None], told.had[None]
    if not told.plans:
        left = max(ZERO, goal - had)
        each = _per_term(told.heard, left) + _per_course(told.heard, [('졸업학점', left)])
        if not each and not told.heard.get('바꿔 셈'):
            return None  # 합계만 말했으면 비교 행으로 충분하다
        return '%s학점(%s − %s)%s. 학점 합계만 본 값이고 교양·전공·졸업 잔여학점의 기준은 구분마다 따로 채워야 함' % (
            _plain(left),
            _plain(goal),
            _plain(had),
            each,
        )

    def left_after(credits):
        """이 학점까지 이수했을 때 졸업학점까지 남는 학점을 적은 말."""
        if credits < goal:
            return '%s학점(%s − %s)' % (_plain(goal - credits), goal, _plain(credits))
        return '없음(말한 학점을 모두 더하면 %s학점으로 졸업학점 %s학점 이상)' % (_plain(credits), goal)

    both = len(told.plan_groups) == 2
    more = _total(told.plans)
    plans = ' '.join(
        '%s %s학점%s' % (name, _plain(_total(xs)), '과' if both and xs is told.now else '')
        for name, xs in told.plan_groups
    ) + ('(모두 %s학점)' % _plain(more) if both else '')
    return '지금까지 이수한 것만 세면 %s. %s까지 모두 이수하면 %s. 학점 합계만 본 값이고 교양·전공·졸업 잔여학점의 기준은 구분마다 따로 채워야 함' % (
        left_after(had),
        plans,
        left_after(had + more),
    )


def _sort_into_three(told):
    """말한 학점을 교양·전공·자유선택으로 모은다 → (세 구분의 학점, 나눠 말한 전공필수·전공선택, 말하지 않은 구분). 모을 수 없는 말(기초교양만 말하는 등)이면 None."""
    had, full, need = told.had, told.full, told.need
    named = set(had) | full
    whole_major = '전공' in named
    parts = set() if whole_major else named & set(MAJOR_PARTS)
    if (
        any(_home(p) not in THREE_PARTS or p in WITHIN and _home(p) not in named and p not in parts for p in named)
        or any(p is not None and _home(p) not in THREE_PARTS for p, _v in told.plans)
        or any(p not in THREE_PARTS and p not in MAJOR_PARTS for p in told.goal)
    ):
        return None
    said = {part: v for part, v in had.items() if part in THREE_PARTS}
    split = None
    if parts:
        split = {p: had[p] if p in had else need[p] if p in full else ZERO for p in MAJOR_PARTS}
        said['전공'] = sum(split[p] for p in parts)
    said.update({part: need[part] for part in full if part in THREE_PARTS})
    if not {'교양', '전공'} & set(said):
        return None
    unsaid = [part for part in THREE_PARTS if part not in said] + [p for p in MAJOR_PARTS if parts and p not in parts]
    unsaid.sort(key=('교양', '전공', '전공필수', '전공선택', '자유선택').index)
    return said, split, unsaid


class _Sheet:
    """세 구분마다 모자란 학점을 세는 셈판. 기준을 넘긴 학점으로 졸업 잔여학점을 채운 적이 있으면 excess_used에 남긴다."""

    def __init__(self, need, cap, skip):
        self.need, self.cap = need, cap
        self.skip = skip  # '자유선택은 빼고'처럼 셈에 넣지 말라고 한 구분
        self.excess_used = 0

    def lacks(self, said, split, loose=0):
        """→ ([(구분, 모자란 학점)], {전공필수·전공선택마다 모자란 학점}).
        split: 나눠 말한 전공필수·전공선택(따로 센다 — 넘긴 전공선택은 전공필수를 채우지 않음), loose: 둘 가운데 어느 쪽인지 말하지 않은 전공 학점."""
        need = self.need
        general = min(said.get('교양', 0), self.cap) if self.cap else said.get('교양', 0)
        general_lack = max(0, need['교양'] - general)
        part_lacks = {part: max(ZERO, need[part] - v) for part, v in (split or {}).items()}
        if split:
            major, major_lack = sum(split.values()) + loose, max(0, sum(part_lacks.values()) - loose)
        else:
            major, major_lack = said.get('전공', 0), max(0, need['전공'] - said.get('전공', 0))
        excess = max(0, general + general_lack - need['교양']) + max(0, major + major_lack - need['전공'])
        free_lack = need['자유선택'] - (said.get('자유선택') or 0)
        self.excess_used = max(self.excess_used, min(excess, max(0, free_lack)))
        lacks = [('교양', general_lack), ('전공', major_lack), (FREE_PART, max(0, free_lack - excess))]
        skipped = {FREE_PART if part == '자유선택' else part for part in self.skip}
        return [(part, v) for part, v in lacks if v and part not in skipped], part_lacks

    def answer(self, said, split, loose=0):
        """남은 학점의 답. 남은 것이 없고 덧붙일 셈도 없으면 None."""
        need = self.need
        lacks, part_lacks = self.lacks(said, split, loose)
        total = sum(v for _part, v in lacks)
        counted = sum(
            min(said[part], self.cap) if self.cap and part == '교양' else said[part]
            for part in THREE_PARTS
            if said.get(part) is not None
        )
        if total <= 0:
            if not self.excess_used or self.skip:
                return None
            return (
                '0학점 — 말한 학점으로 교양 %s·전공 %s·졸업 잔여학점 %s학점의 기준을 모두 채움(합계 %s학점). 전공필수 과목·균형교양 영역처럼 과목으로 정해진 요건은 따로 확인해야 함'
                % (need['교양'], need['전공'], need['자유선택'], _plain(counted))
            )
        apart = split and any(v > need[part] for part, v in split.items())
        inside = ''
        if apart:
            inside = '(%s)' % ', '.join(
                '%s %s' % (part, '%s학점' % _plain(v) if v else '채움') for part, v in part_lacks.items()
            )
        by_part = ' + '.join('%s %s학점%s' % (part, _plain(v), inside if part == '전공' else '') for part, v in lacks)
        text = '%s학점 — %s' % (_plain(total), by_part)
        if self.skip:
            return text + '. 빼고 묻는다고 한 %s은(는) 셈에 넣지 않음' % '·'.join(sorted(self.skip))
        goal = need[None]
        left = goal - counted
        if total == left:
            return '%s학점(%s − %s) — %s' % (_plain(total), _plain(goal), _plain(counted), by_part)
        if left > 0:
            compared = '까지 %s학점이지만' % _plain(left)
        else:
            compared = '을 넘지만' if left < 0 else '을 채우지만'
        return (
            text
            + '. 합계만 보면 졸업학점 %s학점%s' % (_plain(goal), compared)
            + (
                ', 전공필수와 전공선택은 따로 채워야 함'
                if apart
                else ', 교양·전공·졸업 잔여학점의 기준은 구분마다 따로 채워야 함'
            )
        )


def _left_with_plans(told, sheet, said, split):
    """지금까지 이수한 것만 셌을 때와, 듣는·들을 학점과 채우겠다는 목표까지 이수했을 때의 남은 학점."""
    text = sheet.answer(said, split)
    if not text:
        return None
    planned = {}
    for part, v in told.plans:
        home = _home(part) if part else None
        planned[home] = planned.get(home, 0) + v
    if None in planned and told.goal:
        return None
    after, split_after, loose = _after_plans(told, said, split, planned)
    if None in planned:
        if len(planned) > 1:
            return _with_partly_named_plans(told, text, sheet.lacks(after, split_after, loose)[0], planned[None])
        left = Decimal(re.match(r'[\d.]+', text)[0])
        how = '지금 듣거나 앞으로 들을' if len(told.plan_groups) == 2 else told.plan_groups[0][0]
        return '지금까지 이수한 것만 세면 %s. %s %s학점까지 모두 이수하면 %s학점 — 그 학점이 모두 모자란 구분에 들어갈 때의 값(어느 구분인지 말하지 않아 구분마다는 정할 수 없음)' % (
            text,
            how,
            _plain(planned[None]),
            _plain(max(ZERO, left - planned[None])),
        )
    if planned or told.goal:
        text = '지금까지 이수한 것만 세면 %s. %s 모두 이수하면 %s' % (
            text,
            _named_plans(told),
            sheet.answer(after, split_after, loose) or '말한 구분의 학점 기준은 모두 채움',
        )
    lacks, part_lacks = sheet.lacks(after, split_after, loose)
    parts = []
    for part, v in lacks:
        parts += part_lacks.items() if part == '전공' and split_after and not loose else [(part, v)]
    return text + _per_term(told.heard, Decimal(sum(v for _part, v in lacks))) + _per_course(told.heard, parts)


def _after_plans(told, said, split, planned):
    """듣는·들을 학점과 목표까지 이수한 뒤의 (세 구분의 학점, 전공필수·전공선택, 어느 쪽인지 말하지 않은 전공 학점)."""
    need, had, goal = told.need, told.had, told.goal
    loose = sum((v for part, v in told.plans if part == '전공'), ZERO)
    split_after = dict(split) if split else None
    if split:
        for part, v in told.plans:
            if part in split_after:
                split_after[part] += v
        for part, v in goal.items():
            for p in split_after if part == '전공' else [part] if part in split_after else []:
                split_after[p] = max(split_after[p], need[p] if part == '전공' or v is None else v)
    after = dict(said)
    for part, v in planned.items():
        if part:
            after[part] = after.get(part, 0) + v
    for part, v in goal.items():  # '전공 다 채우면'·'전공 78학점 채우면'
        home, aim = _home(part), v if v is not None else need[part]
        if part in THREE_PARTS:
            after[home] = max(after.get(home, 0), aim)
        else:
            now = had.get(part) or (need[part] if part in told.full else 0)
            after[home] = after.get(home, 0) + max(0, aim - now)
    return after, split_after, loose


def _named_plans(told):
    """'지금 듣는 전공 12학점까지 교양 기준까지'처럼, 더 이수한다고 본 것."""

    def by_home(credits):
        """'전공 12학점과 교양 3'처럼 큰 구분으로 묶어 적은 말."""
        homes = dict.fromkeys(_home(part) for part, _v in credits)
        return '학점과 '.join(
            '%s %s' % (home, _plain(sum(v for part, v in credits if _home(part) == home))) for home in homes
        )

    goal, need = told.goal, told.need
    words = []
    if told.plans:
        words.append('%s까지' % '과 '.join('%s %s학점' % (name, by_home(xs)) for name, xs in told.plan_groups))
    if goal and all(v is None or v == need.get(part) for part, v in goal.items()):
        words.append('%s 기준까지' % '·'.join(goal))
    elif goal:
        words.append(
            '·'.join('%s %s학점까지' % (part, _plain(v if v is not None else need[part])) for part, v in goal.items())
        )
    return ' '.join(words)


def _with_partly_named_plans(told, text, lacks, unnamed):
    """'이번 학기에 18학점 듣는데 그중 전공은 12야' — 구분을 말하지 않은 나머지 6학점은 말한 구분이 아닌 곳에 들어간다고 본다."""
    named = {FREE_PART if p == '자유선택' else p for p in told.heard.get('몫 구분') or [] if p in THREE_PARTS}
    elsewhere = min(unnamed, Decimal(told.heard.get('몫 나머지') or 0))
    in_named = sum((v for part, v in lacks if part in named), ZERO)
    in_others = sum((v for part, v in lacks if part not in named), ZERO)
    left = max(ZERO, in_named + max(ZERO, in_others - elsewhere) - (unnamed - elsewhere))

    def each(credits):
        """'전공 12학점 + 교양 3학점'처럼 말한 구분마다 적은 말. 구분을 말하지 않은 것은 맨 뒤."""
        return ' + '.join(
            '구분을 말하지 않은 %s학점' % _plain(v) if part is None else '%s %s학점' % (part, _plain(v))
            for part, v in sorted(credits, key=lambda x: x[0] is None)
        )

    return '지금까지 이수한 것만 세면 %s. %s까지 모두 이수하면 %s학점 — 구분을 말하지 않은 %s학점이 모두 모자란 구분에 들어갈 때의 값' % (
        text,
        '과 '.join('%s %s학점(%s)' % (name, _plain(_total(xs)), each(xs)) for name, xs in told.plan_groups),
        _plain(left),
        _plain(unnamed),
    )
