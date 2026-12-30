"""더 들어야 하는 과목 수 — '전선은 몇 과목 더 들으면 돼?', '앞으로 몇 과목 들어야 졸업해?', '전공 다 채우려면 몇 학기 걸려?'.

모자란 학점을 3학점짜리 과목으로 센다. 요건들은 서로를 담고 있어(전공 안의 전공필수) 요건마다의 부족을
더하면 안 된다. 졸업 전체의 과목 수는 겹치지 않는 세 구분(교양·전공·자유선택)으로만 나누어 더한다."""

import re
from dataclasses import dataclass

from . import combined_sums, judging, question_focus
from .course_status import (
    EACH_LEAST_KEY,
    IF_EXCESS_KEY,
    LEAST_KEY,
    SAYS_NOT_YET,
    courses_for,
    credit_cap,
    credits_of,
    least_left,
    required_majors,
    requirement_rows,
)

MANY_KEY = '졸업까지 더 들어야 하는 과목 수'
# '앞으로 몇 과목 들어야 졸업해?'
_FROM_NOW_ON = re.compile(r'앞으로[^?]{0,14}몇\s*(?:과목|개)[^?]{0,8}(?:들어야|들으면|이수|필요|채워야|남)')
# '앞으로 몇 과목 F 받으면 …'은 졸업까지 남은 과목 수가 아니다
_NOT_UNTIL_GRADUATION = re.compile(
    r'(?<![A-Za-z])F(?![A-Za-z])|에프|낙제|떨어|재수강|졸업\s*(?:작품|논문|인증|시험|생)|씩|들었는지'
)
# 과목이 아니라 요건의 개수를 물은 꼴
_COUNTS_REQUIREMENTS = re.compile(
    r'요건[^?]{0,8}몇\s*(?:개|가지)|몇\s*(?:개|가지)[^?]{0,6}요건|(?:부족한|못\s*채운)\s*(?:요건|거|게|것)[^?]{0,6}몇\s*(?:개|가지)(?!\s*(?:더\s*)?(?:들|이수|채))'
)
_SUM_ONLY = re.compile(r'까지만|합계|총\s*학점|130')  # 졸업학점 합계만 물은 말
# '남은 학기동안 채워야될 과목갯수 대충이라도 뽑아줘'
_COUNT_LEFT = re.compile(r'(?:채워야|들어야|이수해야|남은|남았)[^?.!]{0,12}과목\s*(?:갯수|개수|수)(?![가-힣]{2})')
_ZERO_CREDIT_TOO = '. 0학점 전공필수 %s은(는) 이 과목 수에 들지 않으므로 이와 따로 이수해야 함'


def courses_needed(kg, user, result, asked, after=None):
    """모자란 학점을 과목 수로. 졸업 전체를 물었으면 구분마다의 과목 수를 더한 값, 학기 수를 물었으면 학기로도 센다."""
    question, asked = user.get('질문') or '', asked or {}
    names = list(asked.get('요건') or ({'졸업학점': 1} if '졸업 전체' in asked else {}))
    whole = _asks_whole(question, names)
    if whole:
        names = ['졸업학점']
    in_terms = bool(re.search(r'몇\s*학기', question) and re.search(r'걸|채우|채워|필요', question))
    if _COUNTS_REQUIREMENTS.search(question) or not (in_terms or _asks_count(question, asked, whole)):
        return {}
    zero = _zero_credit_required(kg, after[0] if after else result)
    needs, texts = {}, {}
    for row in requirement_rows(result):
        name = row['요건']
        if name not in names or not name.endswith('학점') or name.startswith('전공필수'):
            continue
        need = _need(result, row)
        if need:
            needs[name], texts[name] = need, _as_courses(kg, result, row, need, zero)
    if texts and in_terms:
        return {'모자란 학점을 과목 수와 학기로': {**texts, **_as_terms(max(needs.values()))}}
    if list(texts) == ['졸업학점'] and (whole or not asked.get('요건')):
        need = needs['졸업학점']
        if after and least_left(after[0]) is not None:
            return {MANY_KEY: _whole_after(kg, result, after[0], need, zero)}
        return {MANY_KEY: _whole_now(kg, result, need, zero)}
    if texts and after:
        _add_after(texts, needs, after[0])
    return {'모자란 학점을 과목 수로': texts} if texts else {}


# 무엇을 물었는가
def _asks_whole(question, names):
    """요건 하나가 아니라 졸업까지의 과목 수를 물었는가."""
    if '졸업' not in question:
        return False
    if names == ['졸업 잔여학점']:
        return not re.search(r'잔여|자유|자선', question)
    return names == ['졸업학점'] and '학점' not in question and not _SUM_ONLY.search(question)


def _asks_count(question, asked, whole):
    """앞으로 더 들을 과목의 수를 물었는가."""
    if not re.search(r'몇\s*(?:과목|개)|과목\s*(?:갯수|개수|수)(?![가-힣]{2})', question):
        return False
    if _COUNT_LEFT.search(question) or SAYS_NOT_YET.search(question) or re.search(r'더|모자라|부족', question):
        return True
    return bool(
        _FROM_NOW_ON.search(question)
        and not _NOT_UNTIL_GRADUATION.search(question)
        and (whole or '졸업' in question and '졸업 전체' in asked)
    )


# 요건 하나
def _need(result, row):
    """그 요건과 그 안의 요건까지 채우는 최소 학점."""
    return max(row.get('부족') or 0, (result.get(EACH_LEAST_KEY) or {}).get(row['요건']) or 0)


def _as_courses(kg, result, row, need, zero):
    """모자란 학점과 과목 수. 합계만 채울 때와 그 안의 요건까지 채울 때가 다르면 둘 다 적는다."""
    num, whole, lack = judging._num, row['요건'] == '졸업학점', row.get('부족') or 0
    count = courses_for(need)
    if need == lack:
        text = '%s학점 부족' % num(need)
    else:
        text = '합계만 보면 %s | 그 안의 요건까지 모두 채우려면 최소 %s학점 더 필요(요건마다 따로 채워야 함)' % (
            '%s학점 부족 → 3학점짜리 과목으로 %d과목' % (num(lack), courses_for(lack)) if lack else '이미 채움',
            num(need),
        )
        by_kind = _courses_by_kind(kg, result) if whole else None
        count = by_kind.count if by_kind else count
    text = '%s → 3학점짜리 과목으로 %d과목(과목의 학점이 다르면 달라짐)' % (text, count)
    if whole and zero:
        text += '. 0학점 전공필수 %s은(는) 따로 이수' % zero
    if_excess = (result.get(LEAST_KEY) or {}).get(IF_EXCESS_KEY)
    if whole and if_excess not in (None, need):
        text += (
            '. 기준을 넘긴 교양·전공 학점이 졸업 잔여학점에 들어간다면 %s학점(들어가는지는 원문이 정하지 않음)'
            % num(if_excess)
        )
    return text


def _as_terms(most):
    """'한 학기에 2과목(6학점)씩이면 4학기, …'"""
    return {
        '학기로 치면(가장 많이 모자란 %s학점 기준)'
        % judging._num(most): ', '.join(
            '한 학기에 %d과목(%d학점)씩이면 %d학기' % (count, 3 * count, -(-most // (3 * count)))
            for count in (2, 3, 4, 5)
        ),
        '한 학기에 들을 수 있는 학점의 상한': '원문에 없음',
    }


def _add_after(texts, needs, then_result):
    """지금 듣는 과목을 모두 통과하면 달라지는 요건에는 그때의 값을 앞에 붙인다."""
    rows = {r['요건']: r for r in requirement_rows(then_result)}
    for name in list(texts):
        then = _need(then_result, {'요건': name, **rows.get(name, {})})
        if then == needs[name]:
            continue
        texts[name] = '지금 듣는 과목을 모두 통과하면 %s | 이수한 것만으로는 %s' % (
            (
                '%s학점 더 필요 → 3학점짜리 과목으로 %d과목' % (judging._num(then), courses_for(then))
                if then
                else '더 들을 과목 없음'
            ),
            texts[name],
        )


def _missing_required(result):
    return [
        name
        for row in requirement_rows(result)
        if row['요건'] == '전공필수 과목'
        for name in row.get('빠진 과목') or []
    ]


def _zero_credit_required(kg, result):
    """빠진 전공필수 가운데 0학점 과목의 이름들(학점으로 세는 과목 수에 들지 않는다)."""
    zero = {c['name'] for c in required_majors(kg) if not credits_of(c)}
    return ', '.join(name for name in _missing_required(result) if name in zero)


# 졸업 전체
@dataclass
class _ByKind:
    """모든 요건을 채우는 과목 수를 겹치지 않는 세 구분으로 나눈 것."""

    count: int
    parts: list  # '전공 5과목(15학점)'
    required: list  # 그 안에 들어가야 하는 전공필수
    general: list  # 그 안에 들어가야 하는 교양

    def fixed(self):
        """그 안에 꼭 들어가야 하는 것."""
        return (['전공필수 ' + ', '.join(self.required)] if self.required else []) + self.general


def _whole_now(kg, result, need, zero):
    """졸업까지의 과목 수(지금 듣는 과목이 없는 학생)."""
    num, by_kind = judging._num, _courses_by_kind(kg, result)
    count = by_kind.count if by_kind else courses_for(need)
    cell = {'답(3학점짜리 과목으로 셈)': _count_line(by_kind, need) + '. 과목의 학점이 다르면 달라짐' + _zero_too(zero)}
    if by_kind and by_kind.fixed():
        cell['그 안에 꼭 들어가야 하는 것'] = by_kind.fixed()
    lack = next((r.get('부족') or 0 for r in requirement_rows(result) if r['요건'] == '졸업학점'), 0)
    if lack and courses_for(lack) != count:
        cell['졸업학점 합계만 채우려면(그 안의 요건은 따로 남음)'] = '%d과목(%s학점 부족)' % (
            courses_for(lack),
            num(lack),
        )
    if_excess = (result.get(LEAST_KEY) or {}).get(IF_EXCESS_KEY)
    if if_excess not in (None, need):
        fewer = _courses_by_kind(kg, result, need - if_excess)
        cell['기준을 넘긴 교양·전공 학점이 졸업 잔여학점에 들어간다면(들어가는지는 원문이 정하지 않음)'] = (
            '최소 %d과목(%s학점)' % (fewer.count if fewer else courses_for(if_excess), num(if_excess))
        )
    return cell


def _whole_after(kg, result, then_result, need, zero):
    """졸업까지의 과목 수를 지금 듣는 과목을 모두 통과한 뒤로 센 값."""
    then, missing = least_left(then_result), _missing_required(then_result)
    now, rest = _courses_by_kind(kg, result), _courses_by_kind(kg, then_result) if then else None
    if then:
        line = _count_line(rest, then) + '. 3학점짜리 과목으로 셈 — 과목의 학점이 다르면 달라짐' + _zero_too(zero)
    else:
        line = '학점으로는 0과목' if missing else '0과목'
    cell = {'답(지금 듣는 과목을 모두 통과하면)': line}
    if rest and rest.fixed():
        cell['그 안에 꼭 들어가야 하는 것'] = rest.fixed()
    if missing and not then:
        cell['그래도 남는 전공필수'] = missing
    cell['지금 듣는 과목을 빼고 이수한 것만으로 세면'] = '최소 %d과목(%s학점)' % (
        now.count if now else courses_for(need),
        judging._num(need),
    )
    return cell


def _zero_too(zero):
    return _ZERO_CREDIT_TOO % zero if zero else ''


def _count_line(by_kind, need):
    """'최소 9과목(25학점) = 교양 1과목(1학점) + 전공 5과목(15학점) + 자유선택 3과목(9학점). …'. 구분마다 나눌 수 없으면 전체를 3학점으로 나눈 수."""
    num = judging._num
    if not by_kind:
        return '최소 %d과목(%s학점). 한 과목이 여러 요건을 함께 채우므로 요건마다 모자란 학점을 더한 값이 아님' % (
            courses_for(need),
            num(need),
        )
    if len(by_kind.parts) > 1:
        parts = ' = %s. 구분끼리 겹치지 않아 이 합이' % ' + '.join(by_kind.parts)
    else:
        parts = ', 모두 %s.' % by_kind.parts[0].rsplit(' ', 1)[0]
    return (
        '최소 %d과목(%s학점)%s 모든 요건을 채우는 수이고, 요건마다 모자란 학점은 이 안에 들어 있어 따로 더하지 않음'
        % (by_kind.count, num(need), parts)
    )


def _courses_by_kind(kg, result, excess=0):
    """모든 요건을 채우는 데 드는 학점을 교양·전공·자유선택의 과목 수로. 나눌 수 없으면 None.
    구분마다 따로 올림한다(교양 7학점과 자유선택 4학점은 3과목 + 2과목). 3학점씩 들어 넘치는 학점은 자유선택에 들어간다.
    excess는 자유선택 가운데 기준을 넘긴 학점으로 채워질 수 있는 몫이다."""
    needed = []
    if not combined_sums.remain(kg, result, 0, None, needed) or not needed:
        return None
    zero = {c['name'] for c in kg.courses.values() if not c['attrs'].get('credits')}
    required = [name for name in _missing_required(result) if name not in zero]
    basic, areas, fixed_credits = _fixed_general(kg, result)
    at_least = {
        '교양': _at_least(result, '기초교양 학점', basic) + _at_least(result, '균형교양 학점', areas),
        '전공': len(required),
    }
    total, parts, spare = 0, [], 0
    for text in needed:
        name, credits = re.fullmatch(r'(.+) (\d+(?:\.\d+)?)학점', text).groups()
        credits, free = float(credits), '자유선택' in name
        if free:
            credits = max(0, credits - excess - spare)
        count = max(int(courses_for(credits)), at_least.get(name, 0))
        taken = 3 * count
        if name == '교양':
            # 꼭 들어야 하는 교양은 그 과목의 학점(미래설계 1학점 등)으로, 나머지는 3학점으로
            fixed = sum(fixed_credits)
            count = max(count, len(fixed_credits) + int(courses_for(max(0, credits - fixed))))
            taken = fixed + 3 * (count - len(fixed_credits))
        if name in at_least:
            spare += min(taken - credits, _room(kg, result, name, credits))
        total += count
        if count:
            parts.append('%s %d과목(%s학점)' % ('자유선택' if free else name, count, judging._num(credits)))
    return _ByKind(total, parts, required, basic + areas)


def _at_least(result, item, fixed):
    """그 교양 구분을 채우는 최소 과목 수 — 학점으로 센 수와 꼭 들어야 하는 것의 수 가운데 큰 쪽."""
    return max(int(courses_for((combined_sums._need(result, item) or (0, 0))[1])), len(fixed))


def _fixed_general(kg, result):
    """꼭 들어야 하는 교양: (기초교양의 모자란 요건들, 균형교양의 빠진 영역들, 그 과목마다의 학점)."""
    rows = {r['요건']: r for r in requirement_rows(result)}
    lacking = [name for name in question_focus.PARTS['기초교양 학점'] if (rows.get(name) or {}).get('결과') == '부족']
    basic = ['%s(%s)' % (name, rows[name].get('기준')) for name in lacking]
    areas = ['%s 영역 1과목' % area for area in (rows.get('균형교양 영역') or {}).get('빠진 영역') or []]
    credits = []
    for name in lacking:
        standard = str(rows[name].get('기준'))
        named = [float(credits_of(c)) for c in kg.courses.values() if c['name'] in standard]
        credits.append(max(named or [3]))
    return basic, areas, credits + [3] * len(areas)


def _room(kg, result, name, credits):
    """그 구분에서 넘치게 들어도 졸업학점으로 인정되는 학점. 교양에만 상한이 있다."""
    cap = credit_cap(kg)
    if name == '전공' or cap is None:
        return float('inf')
    return max(0, cap - ((result.get('학점 합계') or {}).get('교양 이수') or 0) - credits)
