"""말한 학점을 더 들은 뒤의 값 — '전공 9학점 더 들으면 몇 학점 돼?', '아무 교양이나 6학점만 더 들으면 되지?'.

말은 added_question이 읽고, 졸업까지 남는 학점은 added_left가 구분마다의 기준으로 센다.
여기서는 학점 합계에 더한 값을 만들고, 합계가 차도 그 안의 요건이 남는 때를 함께 밝힌다.
지금 듣는 과목이 있으면 그것까지 통과한 값도 준다."""

import re
from dataclasses import dataclass, replace

from . import added_left, added_question, combined_sums, fill_scenarios, judging, my_record
from .added_question import DONE_IF, NOT_OUR_MAJOR, SUM_OF, Added
from .course_status import (
    credit_cap,
    credits_of,
    is_judged,
    kinds_in,
    least_left,
    requirement_rows,
    topic_particle,
)

PLUS_KEY = '말한 학점을 더 들었을 때'
AFTER_NOW = '답(지금 듣는 과목을 모두 통과하고 그 뒤에 더 들으면)'
_ONLY_NOW = '지금까지 이수한 것에만 더하면'
_WITH_TAKING = '지금 듣는 과목까지 통과하면'
_INNER = '학점만이 아니라 그 안의 요건까지 모두 채우려면'
# 기준에 모자라는지, 채우는지를 물은 꼴
_ASKS_SHORT = r'남|부족|모자|채워|차[나요지]|넘|충족|되|돼|면\s*(?:\S+\s+){0,2}?끝|필요|들어야|이수해야|졸업\s*까지'
_ASKS_FILLED = r'채워|차[나요지]|넘|충족|되|돼|면\s*(?:\S+\s+){0,2}?끝|남|부족|모자|필요|들어야|이수해야|졸업\s*까지'


def note_plus(way):
    """작성 지시에 붙이는 말. 구분마다 센 값을 주어도 모델이 총학점에서 스스로 다시 빼므로, 합계로 센 값과 다른 칸에만 붙인다."""
    cell = way.get(PLUS_KEY)
    if not isinstance(cell, dict):
        return ''
    if AFTER_NOW in cell:
        return (
            ' 이번 질문은 지금 듣는 과목을 모두 통과하고 그 뒤에 말한 학점을 더 들은 때를 묻는다. "%s"의 첫 줄에 그 답이 있다 — 그 값으로 답을 시작한다. 총 인정 학점에 바로 더해 다시 셈하지 않는다.'
            % PLUS_KEY
        )
    if any(str(title).startswith('더 듣기 전에 모자란 요건') for title in cell):
        return (
            ' 이번 질문은 말한 학점을 더 들은 뒤를 묻는다. "%s"의 답이 구분마다의 기준까지 모두 센 값이다 — 그 값으로 답을 시작하고 무엇이 남는지 구분별로 쓴다. 130학점에서 총 인정 학점을 빼서 다시 셈하지 않는다.'
            % PLUS_KEY
        )
    return ''


def after_adding(kg, user, result, after):
    """말한 학점을 더 들은 뒤의 값. 물은 구분의 값을 앞에, 어느 합계인지 말하지 않았으면 다른 쪽의 합계도 한 줄로."""
    question = added_question.sized_to_credits(user.get('질문'))
    if not is_judged(result) or not added_question.asks_after_adding(question):
        return {}
    credits = added_question.credits_said(question)
    if not credits or (result.get('학점 합계') or {}).get('인정 학점') is None:
        return {}
    reading = str(user.get('질문 풀이') or '')
    names = added_question.read_kinds(kg, question, reading)
    if names is None:
        return {}
    later = combined_sums.later(user)
    pair = added_question.inner_kind(kg, question, names)
    inside = _inner_filled(kg, result, after, *pair, credits, later) if pair else {}
    if inside:
        return {PLUS_KEY: inside}
    names = added_question.outer_kind(question, names)
    if len(names) > 1:
        return {}
    if not names and not added_question.says_no_kind(kg, question) and not re.search(r'졸업|총|전체', question):
        return {}  # '인문예술에서 3학점만 들으면 돼?'는 그 영역을 물은 것

    kind = names[0] if names else None
    tail = added_question.after_if(question)
    whole = added_question.asks_whole(question, kind, tail)
    added = Added(
        question=question,
        credits=credits,
        kind=kind,
        about=None if whole else kind,
        after=tail,
        general=added_question.says_general(question),
        cap=credit_cap(kg),
        later=later,
        to_graduate=bool(
            re.search(r'졸업\s*(?:학점|하|할|돼|되|된|이|가능)', '%s %s' % (question, user.get('질문 풀이') or ''))
        ),
    )
    cell = _cell(kg, added, result, after)
    if not cell:
        return {}
    return {PLUS_KEY: {**cell, **_other_side(kg, added, result, after)}}


def _other_side(kg, added, result, after):
    """어느 쪽의 합계인지 말하지 않은 질문에 붙이는 다른 쪽의 합계(구분을 답했으면 총학점, 총학점을 답했으면 그 구분)."""
    if not added.kind or '졸업' in added.question or kinds_in(added.after):
        return {}
    about = None if added.about else added.kind
    side = _cell(kg, replace(added, about=about, to_graduate=False), result, after)
    if not side:
        return {}
    line = next(iter(side.values()))
    if not about and (least_left(result) or 0) > added.credits:
        line = line.replace(', 기준을 채움', ', 학점 합계만 기준을 채움(구분마다 모자란 요건이 더 남아 있음)')
    if _WITH_TAKING in side:
        line += ' (지금 듣는 과목까지 통과하면 %s)' % side[_WITH_TAKING]
    return {'%s만 보면' % added.kind if about else '총학점으로 보면': line}


def now_and_after(now, then, later):
    """지금까지 이수한 것에 더한 값(now)과 지금 듣는 과목까지 통과한 값(then, 없으면 None)의 칸. 물은 때의 값을 앞에."""
    if then is None or then == now:
        return {'답': now}
    if later:
        return {AFTER_NOW: then, _ONLY_NOW: now}
    return {'답(지금까지 이수한 것에 더하면)': now, _WITH_TAKING: then}


# '전공 6학점 더 들으면 전필 다 채워져?'
def _inner_filled(kg, result, after, big, small, credits, later):
    """넓은 구분으로 더 듣는 학점 안에서 좁은 구분이 채워지는지."""
    texts = [_inner_filled_in(kg, res, big, small, credits) for res in ([result, after[0]] if after else [result])]
    if None in texts:
        return {}
    return {'물은 요건': small, **now_and_after(texts[0], texts[1] if after else None, later)}


def _inner_filled_in(kg, result, big, small, credits):
    """전공(교양)을 더 들을 때 그 안의 전공필수(균형교양)가 채워지는지의 글."""
    num = judging._num
    need = combined_sums._need(result, small + ' 학점')
    if need is None:
        return None
    rows = {r['요건']: r for r in requirement_rows(result)}
    zero, missing = [], []
    if small == '전공필수':
        credits_by_name = {c['name']: credits_of(c) for c in kg.courses.values()}
        for name in (rows.get('전공필수 과목') or {}).get('빠진 과목') or []:
            (missing if credits_by_name.get(name) else zero).append(name)
    elif small == '균형교양':
        missing = (rows.get('균형교양 영역') or {}).get('빠진 영역') or []
    lack, what = need[1], '(%s)' % '·'.join(missing) if missing else ''
    if not lack:
        text = '%s 학점은 이미 채움' % small
    elif lack <= credits:
        text = '더 듣는 %s %s학점 안에서 모자란 %s %s학점%s을 먼저 들으면 %s 학점은 채워짐(다른 %s 과목으로 들으면 그대로 모자람)' % (
            big,
            credits,
            small,
            num(lack),
            what,
            small,
            big,
        )
    else:
        text = '더 듣는 %s %s학점을 모두 모자란 %s%s으로 들어도 %s학점이 남음(지금 모자란 %s학점 − %s학점)' % (
            big,
            credits,
            small,
            what,
            num(lack - credits),
            num(lack),
            credits,
        )
    if zero:
        text += '. 0학점 필수 과목 %s도 이수해야 %s가 모두 채워짐' % ('·'.join(zero), small)
    return text


# 한 구분(또는 졸업학점)의 합계에 더한 값
@dataclass
class _Sum:
    """더하기 전후의 합계."""

    requirement: str  # 요건 이름
    now: object  # 지금까지 이수한 학점
    then: object  # 지금 듣는 과목까지 통과한 학점(지금 듣는 과목이 없으면 None)
    add_now: object  # 더 들은 학점 가운데 합계에 더해지는 학점
    add_then: object  # 지금 듣는 과목까지 통과한 뒤에 더해지는 학점
    unit: str  # '학점(기준 60학점 이상)'
    standard: object  # 기준 학점의 숫자, 없으면 None

    def reaches(self):
        """합계로는 기준에 닿는가."""
        return self.standard is not None and max(self.now + self.add_now, (self.then or 0) + self.add_then) >= (
            self.standard
        )


def _sum_of(kg, added, result, after):
    """답할 구분의 합계. 성적표의 합계에 그 구분이 없으면 None."""
    sums = result.get('학점 합계') or {}
    sums_then = after[0].get('학점 합계') or {} if after else {}
    if added.about:
        field, requirement = SUM_OF.get(added.about, (None, None))
    else:
        field, requirement = '인정 학점', '졸업학점'
    if field not in sums:
        return None
    now, then = sums[field], sums_then.get(field)
    if requirement == '졸업 잔여학점':  # 기준을 넘긴 교양·전공도 졸업 잔여학점이다
        now += combined_sums._rest_raw(kg, result, {})[1]
        if then is not None:
            then += combined_sums._rest_raw(kg, after[0], {})[1]
    text = next((r.get('기준') for r in requirement_rows(result) if r['요건'] == requirement), None)
    number = re.search(r'\d+', str(text)) if text else None
    return _Sum(
        requirement=requirement,
        now=now,
        then=then,
        add_now=added.credits if added.about else added.counted(sums),
        add_then=added.credits if added.about else added.counted(sums_then),
        unit=(
            '학점(%s%s)' % ('' if added.about else '졸업학점으로 인정되는 학점, ', '기준 %s' % text) if text else '학점'
        ),
        standard=int(number[0]) if number else None,
    )


def _cell(kg, added, result, after):
    """더한 합계와 남은 학점의 칸. 답할 구분의 합계가 성적표에 없으면 {}."""
    total = _sum_of(kg, added, result, after)
    if not total:
        return {}
    if not added.about and total.standard:
        left = added_left.until_graduation(kg, added, result, after, total.standard)
        if left:
            told, sums_only, before = left
            return {**now_and_after(*told, added.later), **sums_only, **before}
    cell = _sum_lines(added, total)
    cell.update(_beyond_cap(added, result, total))
    cell = _if_all_general(added, result, total, cell)
    cell = _with_inner_needs(added, result, after, total, cell)
    if _asks_any_course(added, result, total):
        cell = _any_course_does(kg, added, result, after, total, cell)
    if _filled_by_taking(added, after, total):
        cell = _nothing_more(added, result, after, total)
    least = least_left(result)
    if not added.about and least and re.search(r'졸업\s*학점\S{0,2}\s*(?:다\s*)?(?:채|차|넘|되|돼)', added.question):
        cell['합계 말고 그 안의 요건까지 모두 채우려면'] = '모자란 요건에 맞는 과목으로 최소 %s학점' % judging._num(
            least
        )
    return cell


def _sum_lines(added, total):
    """'51 + 9 = 60학점(기준 60학점 이상), 기준을 채움'."""
    num = judging._num

    def against_standard(value):
        if not total.standard:
            return ''
        if value < total.standard:
            short = ', 기준까지 %s학점 남음' % num(total.standard - value)
            return short if re.search(_ASKS_SHORT, added.question) else ''
        return ', 기준을 채움' if re.search(_ASKS_FILLED, added.question) else ''

    in_all = total.now + total.add_now
    now = '%s + %s = %s%s%s' % (num(total.now), num(total.add_now), num(in_all), total.unit, against_standard(in_all))
    then = None
    if total.then is not None and total.then != total.now:
        in_all = total.then + total.add_then
        then = '%s + 지금 듣는 과목 %s + %s = %s%s%s' % (
            num(total.now),
            num(total.then - total.now),
            num(total.add_then),
            num(in_all),
            total.unit,
            against_standard(in_all),
        )
    return now_and_after(now, then, added.later)


def _beyond_cap(added, result, total):
    """이미 교양 상한을 넘겨 들은 학생에게는 넘긴 학점까지 센 총 취득학점도."""
    general = (result.get('학점 합계') or {}).get('교양 이수') or 0
    if added.about or added.cap is None or general <= added.cap:
        return {}
    num, earned = judging._num, total.now + general - added.cap
    return {
        '교양 %s학점을 넘긴 %s학점까지 센 총 취득학점으로는'
        % (num(added.cap), num(general - added.cap)): '%s + %s = %s학점(넘긴 학점은 졸업학점에 들어가지 않음)'
        % (num(earned), added.credits, num(earned + added.credits))
    }


def _if_all_general(added, result, total, cell):
    """더 듣는 학점이 모두 교양이면 인정 상한에 걸리는 때."""
    general = (result.get('학점 합계') or {}).get('교양 이수') or 0
    if added.cap is None or added.about and total.requirement != '교양 학점' or general + added.credits <= added.cap:
        return cell
    num, room = judging._num, max(0, added.cap - general)
    title = (
        '더 듣는 학점이 교양이면'
        if added.about
        else '위의 답과 달리 %s학점을 모두 교양으로만 듣는 드문 때' % added.credits
    )
    if added.about or not total.standard:
        line = '교양은 %s학점까지만 졸업학점에 인정되어 앞으로 %s학점까지만 늘어남' % (num(added.cap), num(room))
    else:
        line = '%s + %s = %s학점, 기준까지 %s학점 남음(교양은 %s학점까지만 인정)' % (
            num(total.now),
            num(room),
            num(total.now + room),
            num(max(0, total.standard - total.now - room)),
            num(added.cap),
        )
    if not added.about:
        cell = {
            key: (
                text.replace(' 남음', ' 남음(전공·교양·자유선택을 섞어 들을 때)', 1) if key.startswith('답') else text
            )
            for key, text in cell.items()
        }
    return {**cell, title: line}


def _with_inner_needs(added, result, after, total, cell):
    """합계가 기준에 닿아도 그 안의 요건(빠진 전공필수·영역 등)이 남으면 그것까지 채우는 최소 학점과 이름."""
    need = combined_sums._need(result, total.requirement) if added.about else None
    if (
        not need
        or not need[1]
        or not (total.reaches() or need[1] > need[0])
        or not re.search(
            r'채워|채우|차[나요지?]|차\s|면\s*(?:\S+\s+){0,2}?끝|충족|(?:면|다|이제)\s*(?:되|돼)', added.question
        )
    ):
        return cell
    num = judging._num
    need_then = combined_sums._need(after[0], total.requirement) if after else None
    line = '지금까지 이수한 것에서 모자란 요건에 맞는 과목으로 최소 %s학점' % num(need[1])
    if need_then and need_then[1] != need[1]:
        line += '(지금 듣는 과목을 모두 통과하면 그 뒤에 %s학점)' % num(need_then[1])
    fixed = _fixed_lacks(result, total.requirement)
    fixed_then = _fixed_lacks(after[0], total.requirement) if after else fixed
    if fixed:
        line += ' — 아무 과목이나가 아니라 이것이 그 안에 들어 있어야 함: %s' % ', '.join(fixed)

    def sum_only(key, text):
        with_taking = '지금 듣는 과목까지 통과' in key or '지금 듣는 과목을 모두 통과하고' in key
        if fixed_then if with_taking else fixed:
            return text.replace(', 기준을 채움', ', 학점 합계만 기준을 채움(그 안에 빠진 요건이 있음)')
        return text

    return {key: sum_only(key, text) for key, text in {**cell, _INNER: line}.items()}


def _fixed_lacks(result, requirement):
    """그 구분 안에서 모자란 것 가운데 정해진 과목·영역으로만 채워지는 것. 교양 잔여학점과 전공선택은 어느 과목으로나 채워진다."""
    return [
        lack
        for lack in fill_scenarios._lacks(result, requirement)
        if not re.match(r'(?:교양\s*잔여학점|전공선택|최소전공|심화전공|졸업\s*잔여학점)', lack)
    ]


# '아무 교양이나 1학점 들으면 되는 거야?'
def _asks_any_course(added, result, total):
    """그 구분의 아무 과목으로나 채워지는지를 물었는가. 졸업을 물었으면 졸업학점도 그 학점으로 차는 때만."""
    if (
        not added.about
        or total.standard is None
        or not added_question.ANY_COURSE.search(added.question)
        or not DONE_IF.search(added.question)
        or NOT_OUR_MAJOR.search(added.question)
        or combined_sums._OTHER.search(added.question)
    ):
        return False
    whole = combined_sums._need(result, '졸업학점') if added.to_graduate else None
    return not (whole and whole[0] > added.credits)


def _any_course_does(kg, added, result, after, total, cell):
    """말한 학점으로 그 구분이 모두 채워지고 정해진 과목·영역이 남지 않으면 '맞음 — 어느 것이든 됨'."""
    requirement = total.requirement
    kinds = _general_kinds(kg) if requirement == '교양 학점' else None
    which = '·'.join(kinds) if kinds else '전공선택' if requirement == '전공 학점' else added.about
    cell = dict(cell)
    for key in [k for k in cell if k.startswith('답') or k in (_ONLY_NOW, _WITH_TAKING)]:
        then = after[0] if after and '통과하' in key else result
        need, lacks = combined_sums._need(then, requirement), fill_scenarios._lacks(then, requirement)
        if (
            not need
            or not 0 < need[1] <= added.credits
            or any(not re.match(r'(?:교양\s*잔여학점|전공선택|최소전공|심화전공)', lack) for lack in lacks)
        ):
            continue
        cell[key] = '맞음(%s) — %s 과목이면 어느 것이든 됨. %s%s' % (
            requirement,
            which,
            cell[key],
            '. 그 안에서 모자란 %s도 함께 채워짐' % ', '.join(lacks) if lacks else '',
        )
        if then is result:
            cell.pop(_INNER, None)
    return cell


def _general_kinds(kg):
    """교양 잔여학점을 채울 수 있는 구분(그래프의 값). 없으면 None."""
    return next(
        (
            claim.get('값')
            for node in my_record.row_ids(kg).get('교양 잔여학점') or []
            for claim in kg.claims.get(node) or []
            if claim.get('관계') == '채울 수 있는 구분'
        ),
        None,
    )


# '전필 6학점만 더 들으면 돼?' — 모자란 6학점을 이미 듣고 있는 학생
def _filled_by_taking(added, after, total):
    if (
        not added.about
        or not after
        or total.standard is None
        or not total.now < total.standard <= (total.then or 0)
        or not DONE_IF.search(added.question)
    ):
        return False
    need = combined_sums._need(after[0], total.requirement)
    return bool(need and not need[1]) and not fill_scenarios._lacks(after[0], total.requirement)


def _nothing_more(added, result, after, total):
    """지금 듣는 과목으로 그 구분이 모두 채워지므로 더 들을 것이 없다는 값."""
    num, missing = judging._num, fill_scenarios._lacks(result, total.requirement)
    return {
        AFTER_NOW if added.later else '답': (
            '지금 듣는 과목을 모두 통과하면 %s%s 그것으로 기준과 그 안의 요건까지 모두 채워짐(%s + 지금 듣는 과목 %s = %s%s) — 지금 듣는 과목 말고 이 구분에서 더 들을 것은 없음'
            % (
                added.about,
                topic_particle(added.about),
                num(total.now),
                num(total.then - total.now),
                num(total.then),
                total.unit,
            )
        ),
        '지금까지 이수한 것만 세면': '%s학점으로 %s학점 모자람%s'
        % (
            num(total.now),
            num(total.standard - total.now),
            ' — %s(모두 지금 듣는 과목으로 채워짐)' % ', '.join(missing) if missing else '',
        ),
    }
