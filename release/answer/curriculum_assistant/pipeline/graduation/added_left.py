"""말한 학점을 더 들은 뒤 졸업까지 남는 학점 — '12학점 더 들으면 졸업돼?', '전공 9학점 더 들으면 졸업까지 몇 학점 남아?'.

총 인정 학점에 더해 130학점과 견주면 구분마다의 기준이 남은 학생에게 틀린 답이 된다.
그래서 combined_sums.remain으로 구분마다의 기준까지 모두 채우는 데 남는 학점을 센다."""

import re
from dataclasses import dataclass

from . import combined_sums, fill_scenarios, judging
from .added_question import DONE_IF, GRADUATES_IF, NOT_OUR_MAJOR, SUM_OF, says_no_kind
from .course_status import credits_of, requirement_rows


@dataclass
class _Left:
    """더 들은 뒤에 남는 것."""

    least: object  # 최소 학점
    if_excess: object  # 기준을 넘긴 학점이 졸업 잔여학점에 들어간다면
    zero: list  # 0학점 필수 과목
    detail: str  # '(전공필수 3학점 + …)' — 남는 것의 속
    more: str  # ' + 0학점 필수 과목 …'
    basis: str  # '전공 9학점을 더 들은 뒤에'


def until_graduation(kg, added, result, after, standard):
    """((지금까지 이수한 것에 더한 글, 지금 듣는 과목까지 통과한 글), 합계만 센 칸, 더 듣기 전에 모자란 요건 칸).
    졸업까지 남는 것을 묻지 않았거나, 남은 학점만 물었는데 합계로 센 값과 같으면 None."""
    question = added.question
    graduates = _asks_graduation(kg, added)
    if (
        not graduates
        and not re.search(r'남|부족|모자|필요|들어야|이수해야|채워야|졸업\s*까지', question)
        and not re.search(r'졸업\s*학점\S{0,2}\s*(?:다\s*)?(?:채|차|찰|넘|되|돼)|채워|충족', question)
    ):
        return None
    lines = [_lines(kg, added, res, standard, graduates) for res in ([result, after[0]] if after else [result])]
    if None in lines or not graduates and all(same for _text, _sum, same in lines):
        return None
    texts = [text for text, _sum, _same in lines]
    sums = [line for _text, line, _same in lines]
    sums_only = {}
    if all(sums):
        sums_only['학점 합계만 세면'] = (
            sums[0]
            if len(set(sums)) == 1
            else '지금까지 이수한 것에 더하면 %s / 지금 듣는 과목까지 통과하면 %s' % tuple(sums)
        )
    return (texts[0], texts[1] if after else None), sums_only, _lacking_before(kg, added, result, after)


def _asks_graduation(kg, added):
    """남는 학점이 아니라 졸업이 되는지를 물었는가 — '12학점 더 들으면 졸업돼?', '6학점만 더 들으면 되는 거지?'."""
    question = added.question
    if re.search(r'몇\s*학점|얼마|얼만', question):
        return False
    if GRADUATES_IF.search(question):
        return True
    other_major = NOT_OUR_MAJOR.search(question)
    return bool(
        (not added.requirement or other_major)
        and DONE_IF.search(question)
        and (other_major or says_no_kind(kg, question))
        and not re.search(r'(?<!\d)130(?!\d)|총\s*(?:이수\s*)?학점|졸업\s*학점', question)
    )


def _lacking_before(kg, added, result, after):
    """더 듣기 전에 모자란 요건. 더 들은 뒤의 값과 섞이지 않게 답과 따로 적는다."""
    base, when = (after[0], '(지금 듣는 과목을 모두 통과한 뒤)') if after and added.later else (result, '')
    parts = fill_scenarios._left(base)
    if not parts:
        return {}
    return {
        '더 듣기 전에 모자란 요건%s'
        % when: '최소 %s학점 — %s'
        % (judging._num(combined_sums.remain(kg, base)[0]), fill_scenarios._show(parts))
    }


def _lines(kg, added, result, standard, graduates):
    """한 결과에서 (답의 글, 합계만 센 글, 합계로 센 값과 같은가). 셀 수 없으면 None."""
    num, item, parts = judging._num, added.requirement, []
    remain = combined_sums.remain(kg, result, added.credits, item, parts)
    sums = result.get('학점 합계') or {}
    had = sums.get('인정 학점')
    if remain is None or had is None:
        return None
    least, if_excess, zero = remain
    left = _Left(
        least=least,
        if_excess=if_excess,
        zero=zero,
        detail=_detail(item, parts, least, if_excess),
        more=' + 0학점 필수 과목 %s' % '·'.join(zero) if zero else '',
        basis=_basis(kg, added, result),
    )
    if graduates:
        text = _whether_done(added, left, needed_before=combined_sums.remain(kg, result)[0])
    else:
        text = _how_much_left(left)
    if combined_sums.uses_over(kg, result, {item: added.credits} if item else {}):
        text += '. ' + judging.REST_NOTE

    more = added.counted(sums)
    gap = max(0, standard - had - more)
    sum_line = ''
    if graduates or not (gap and least > gap):
        sum_line = '%s — 졸업학점 %s학점%s' % (
            '%s + %s = %s학점' % (num(had), num(more), num(had + more)),
            standard,
            '에 %s학점 모자람' % num(gap) if gap else '을 채움',
        )
        if least > gap:
            sum_line += '. 졸업까지 남는 학점은 이 값이 아니라 위의 답'
    return text, sum_line, least == gap and not (zero and not least)


def _detail(item, parts, least, if_excess):
    """남는 학점의 속 — 구분마다의 학점(더해서 맞을 때만)과, 넘긴 학점이 졸업 잔여학점에 들어갈 때의 값."""
    notes = []
    if item and parts and sum(float(re.search(r'([\d.]+)학점$', part)[1]) for part in parts) == float(least):
        notes.append(' + '.join(parts))
    if if_excess != least:
        notes.append(
            '기준을 넘긴 교양·전공이 졸업 잔여학점에 들어간다면 %s학점 — 들어가는지는 원문이 정하지 않음'
            % judging._num(if_excess)
        )
    return '(%s)' % '. '.join(notes) if notes else ''


def _basis(kg, added, result):
    """무엇을 더 들었다고 보고 센 값인지."""
    num, item, credits = judging._num, added.requirement, added.credits
    if not item:
        return '모자란 요건에 맞는 과목으로만 %s학점을 더 듣는다고 볼 때' % credits
    name, required = item.split(' 학점')[0], _missing_required(kg, item, credits, result)
    field = next((field for field, requirement in SUM_OF.values() if requirement == item), None)
    had = (result.get('학점 합계') or {}).get(field)
    standard = next((r['기준'] for r in requirement_rows(result) if r['요건'] == item), None)
    if had is None or not standard:
        return '%s %s학점%s을 더 들은 뒤에' % (name, credits, required)
    return '%s %s학점%s을 더 들어 이미 이수한 %s학점 + 더 들을 %s학점 = %s학점(기준 %s)이 된 뒤에' % (
        name,
        credits,
        required,
        num(had),
        credits,
        num(had + credits),
        re.sub(r'\([^()]*\)', '', str(standard)).strip(),
    )


def _missing_required(kg, item, credits, result):
    """더 듣는 전공 학점에 들어가야 하는 빠진 전공필수."""
    if item not in ('전공 학점', '전공필수 학점'):
        return ''
    row = next((r for r in requirement_rows(result) if r['요건'] == '전공필수 과목'), {})
    names = row.get('빠진 과목') or []
    missing = [c for c in kg.courses.values() if c['name'] in names and credits_of(c)]
    if not missing:
        return ''
    if sum(map(credits_of, missing)) <= credits:
        return '(빠진 전공필수 %s 포함)' % '·'.join(c['name'] for c in missing)
    return '(빠진 전공필수부터)'


def _whether_done(added, left, needed_before):
    """'12학점 더 들으면 졸업돼?'의 답."""
    if left.least:
        return '아직 모두 채우지는 못함 — %s 최소 %s학점%s%s이 남음' % (
            left.basis,
            judging._num(left.least),
            left.detail,
            left.more,
        )
    if left.zero:
        return '%s 학점은 모두 채워지지만 0학점 필수 과목 %s도 이수해야 확인한 요건이 모두 채워짐(아무 과목이나 %s학점이 아님)' % (
            left.basis,
            '·'.join(left.zero),
            added.credits,
        )
    if needed_before:
        return (
            '모자란 요건에 맞는 과목으로 들어야 확인한 요건이 모두 채워짐(아무 과목이나 %s학점이 아님)' % added.credits
        )
    return '확인한 요건은 이미 모두 채움'


def _how_much_left(left):
    """'전공 9학점 더 들으면 졸업까지 몇 학점 남아?'의 답."""
    if left.least:
        return '졸업까지 최소 %s학점%s%s 남음 — %s 구분마다의 기준까지 모두 채우는 데 남는 학점' % (
            judging._num(left.least),
            left.detail,
            left.more,
            left.basis,
        )
    if left.zero:
        return '0학점 필수 과목 %s만 남음 — %s' % ('·'.join(left.zero), left.basis)
    return '남는 학점 없음 — %s' % left.basis
