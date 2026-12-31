"""앞으로 들을 계획을 여러 질문에 걸쳐 더하고 빼는 셈('나머지 세 영역은 3학점짜리 하나씩 > 거기에 탁구까지 > 테니스만 빼면?').

성적표 없는 대화만 다룬다. 성적표가 있는 대화는 graduation/situation.py가 상황을 이어 셈한다.
계획은 따로 기억하지 않고 앞 질문들에서 다시 읽는다. 기준값과 과목의 학점·영역은 그래프에서 읽는다."""

import math
import re

from . import area_done_rules, course_rules
from .shared import answer_with, credit_cap, is_current_curriculum, number_text, required_credits

_TURNS_BACK = 5
_TAKES_OUT = re.compile(r'빼|말고|제외|안\s*(?:듣|들|하)|취소|대신')
_COUNT = r'(한|두|세|네|[1-4])'
_ONE_EACH = re.compile(
    r'(?:나머지|남은)\s*%s\s*(?:개\s*)?영역[^.?!]*?(\d)\s*학점\s*(?:짜리)?[^.?!]*?하나\s*씩' % _COUNT
)
_ONLY_THIS_SIZE = re.compile(r'(\d)\s*학점\s*짜리\s*(?:과목)?\s*(?:으로만|로만|만|으로|로)')
_HOW_MANY = re.compile(r'몇\s*(?:과목|개)')
_GOALS = (('심화전공', r'심화'), ('전공선택', r'전선|전공\s*선택'), ('전공', r'전공'))
_ALREADY_TOOK = re.compile(r'들었|이수했|땄|들은|이수한|남[았은]')


def _change(kg, text):
    """이 말이 (더하는 과목들, 빼는 과목들)."""
    courses = course_rules.courses_named_or_short(kg, text)
    return ([], courses) if _TAKES_OUT.search(text) else (courses, [])


def _after_changes(kg, start, texts, belongs=lambda c: True):
    """처음 과목들에 뒤의 말들을 차례로 더하고 뺀 과목들. 맨 끝의 말이 아무것도 바꾸지 않으면 None."""
    plan = list(start)
    for text in texts:
        before = list(plan)
        more, less = _change(kg, text)
        plan = [c for c in plan if c not in less] + [c for c in more if c not in plan and belongs(c)]
        changed = plan != before
    return plan if changed else None


def _credits(c):
    return float(c['attrs'].get('credits') or 0)


def _sum_text(courses):
    return ' + '.join('%s %s학점' % (c['name'], number_text(_credits(c))) for c in courses)


def _started(said, matches):
    """계획을 처음 말한 질문의 자리. 마지막 질문이거나 너무 앞이면 None."""
    at = next((i for i in range(len(said) - 2, max(-1, len(said) - 2 - _TURNS_BACK), -1) if matches(said[i])), None)
    return at


def one_each_and_more(kg, user, sel, said, judged):
    """'(테니스 >) 나머지 세 영역은 3학점짜리 하나씩 > 거기에 탁구까지' — 앞 계획에 더하거나 뺀 뒤의 균형교양 학점."""
    if judged or len(said) < 2 or not is_current_curriculum(kg, sel):
        return user
    at = _started(said, _ONE_EACH.search)
    balance = area_done_rules._balance(kg)
    if at is None or not balance or not balance[2]:
        return user
    name, areas, least = balance[0], balance[1], float(balance[2])
    plan = _ONE_EACH.search(said[at])
    rest, each = area_done_rules._AREA_WORD.get(plan[1]) or int(plan[1]), float(plan[2])
    balanced = lambda c: str(c['attrs'].get('classification')) == name
    start = [c for c in course_rules.courses_named_or_short(kg, ' '.join(said[max(0, at - 2) : at + 1])) if balanced(c)]
    if len({c['attrs'].get('area') for c in start}) != len(areas) - rest:
        return user  # 말한 과목과 나머지 영역 수가 맞지 않으면 셈하지 않는다
    now = _after_changes(kg, start, said[at + 1 :], balanced)
    if now is None:
        return user
    total = sum(map(_credits, now)) + rest * each
    filled = len({c['attrs'].get('area') for c in now}) + rest
    parts = ' + '.join(x for x in (_sum_text(now), '나머지 %d영역 × %s학점' % (rest, number_text(each))) if x)
    short = least - total
    if filled < len(areas):
        verdict = '영역 %d개가 비어 요건을 못 채움' % (len(areas) - filled)
    elif short > 0:
        verdict = '기준 %s학점에 %s학점 모자람(네 영역은 모두 채움)' % (number_text(least), number_text(short))
    else:
        verdict = '말씀하신 대로 들으면 %s %s학점과 네 영역을 모두 채움' % (name, number_text(least))
    return answer_with(
        {k: v for k, v in user.items() if k != '앞 대화'},
        '앞에서 말한 계획에 이번에 더하거나 뺀 것까지 넣은 %s 학점' % name,
        '%s학점 — %s. %s' % (number_text(total), parts, verdict),
        '앞에서 말한 계획에서 과목을 더하거나 빼면 %s 요건을 채우는지 묻는다' % name,
    )


def _goal(text):
    return next((kind for kind, words in _GOALS if re.search(words, text)), None)


def _goal_credits(kg, kind):
    need = required_credits(kg)
    if kind == '심화전공':
        return next(
            (
                float(n['attrs']['value'])
                for n in kg.nodes.values()
                if str(n.get('name')).startswith('심화전공')
                and n['attrs'].get('unit') == '학점'
                and n['attrs'].get('value')
            ),
            None,
        )
    return need.get(kind)


def how_many_of_size(kg, user, sel, said, judged):
    """'3학점짜리로만 채우면 전선 몇 과목이야 > 현장실습4 하나 하면 몇 과목으로 줄어' — 기준 학점을 그 크기의 과목으로 채울 때의 과목 수."""
    if judged or not is_current_curriculum(kg, sel) or _ALREADY_TOOK.search(' '.join(said[-3:])):
        return user
    asks = lambda t: _ONLY_THIS_SIZE.search(t) and _HOW_MANY.search(t) and _goal(t)
    first = bool(asks(said[-1]))
    at = len(said) - 1 if first else _started(said, asks)
    if at is None:
        return user
    kind, size = _goal(said[at]), float(_ONLY_THIS_SIZE.search(said[at])[1])
    goal = _goal_credits(kg, kind)
    major = lambda c: str(c['attrs'].get('classification')).startswith('전공선택' if kind != '전공' else '전공')
    done = [] if first else _after_changes(kg, [], said[at + 1 :], major)
    if not goal or not size or done is None:
        return user
    left = goal - sum(map(_credits, done))
    if left <= 0:
        return user
    count = math.ceil(left / size)
    if done:
        text = '%s학점짜리 %d과목(%s까지 세면 모두 %d과목) — %s 기준 %s학점에서 %s을 빼면 %s학점 남음, %s ÷ %s' % (
            number_text(size),
            count,
            '·'.join(c['name'] for c in done),
            count + len(done),
            kind,
            number_text(goal),
            _sum_text(done),
            number_text(left),
            number_text(left),
            number_text(size),
        )
    else:
        text = '%d과목 — %s 기준 %s학점 ÷ %s학점' % (count, kind, number_text(goal), number_text(size))
    return answer_with(
        {k: v for k, v in user.items() if k != '앞 대화'},
        '%s을 %s학점짜리 과목으로 채울 때의 과목 수' % (kind, number_text(size)),
        text,
        '%s 기준 학점을 %s학점짜리 과목으로만 채우면 몇 과목인지 묻는다' % (kind, number_text(size)),
    )


_PART_CREDITS = re.compile(
    r'(전공|교양|자유\s*선택|자선)(?:은|는|을|를|이|가|도|만)?\s*(\d{1,3})(?!\s*(?:학번|년|학기|과목|개|\d))(?:\s*학점)?\s*(까지|더)?'
)
_ONE_MORE = re.compile(
    r'(전공|교양|자유\s*선택|자선)(?:을|를|은|만)?\s*(?:과목(?:을)?\s*)?(?:하나|한\s*과목)\s*(?:만\s*)?더'
)
_LEFT_TO_GRADUATE = re.compile(r'얼마|몇\s*학점|남[았은는아]|모자|부족|졸업')
_ONLY_CHANGES = re.compile(
    r'(?:면|채우면|들으면|되면)(?:요|은|은요|는|는요)?\s*[?？~.]*\s*$|되겠|되는\s*거|채워지|끝나|졸업'
)
_OTHER_MATTER = re.compile(
    r'학번|복수|부전공|복전|편입|전과|전필|전선|필수|심화|기초|균형|균교|확대|왜|언제|성적|넘[은는친]|초과|버려'
)


def _part(word):
    return '자유선택' if word.startswith('자') else word


def _credits_said(texts):
    """차례로 말한 {구분: 학점}과, 맨 끝 말에서 바뀐 것이 있는지, 3학점으로 본 과목이 있는지."""
    got, changed, guessed = {}, False, False
    for text in texts:
        before = dict(got)
        for m in _PART_CREDITS.finditer(text):
            part, credits = _part(m[1]), float(m[2])
            got[part] = got.get(part, 0) + credits if m[3] == '더' else credits
        for m in _ONE_MORE.finditer(text):
            got[_part(m[1])] = got.get(_part(m[1]), 0) + 3
            guessed = True
        changed = got != before
    return got, changed, guessed


def credits_changed(kg, user, sel, said, judged):
    """'교양 38 전공 80 자선 6 들었어요 얼마 남아요 > 교양을 44까지 들으면요? > 전공을 하나 더 들으면 되겠네요?' — 학점을 바꿔 말할 때마다 졸업까지 남은 학점을 다시 셈한다."""
    if judged or len(said) < 2 or not is_current_curriculum(kg, sel) or not kg.by_role('credit_cap'):
        return user
    both = lambda t: {'전공', '교양'} <= {_part(m[1]) for m in _PART_CREDITS.finditer(t)}
    at = _started(said, lambda t: both(t) and _LEFT_TO_GRADUATE.search(t))
    if at is None or any(_OTHER_MATTER.search(t) for t in said[at:]) or not _ONLY_CHANGES.search(said[-1]):
        return user
    got, changed, guessed = _credits_said(said[at:])
    earlier = _credits_said(said[at:-1])[0]
    # '다음 학기에 전공만 15학점 들으면요?'의 15는 바꿔 말한 합계가 아니라 더 들을 학점이다
    if not changed or '학기' in said[-1] or any(got[k] < earlier.get(k, 0) for k in got):
        return user
    need, cap = required_credits(kg), float(credit_cap(kg))
    goal, free = sum(need[k] for k in ('교양', '전공', '자유선택')), got.get('자유선택', 0)
    counted = got['전공'] + min(got['교양'], cap) + free
    left = goal - counted
    lacks = ['%s %s학점' % (k, number_text(need[k] - got[k])) for k in ('전공', '교양') if need[k] > got[k]]
    if left > 0:  # 전공·교양 기준에 모자란 학점보다 적을 수 없다
        left = max(left, sum(max(0, need[k] - got[k]) for k in ('전공', '교양')))
    if left <= 0 and lacks:
        verdict = '졸업학점 %s학점은 넘지만 %s이 모자람' % (number_text(goal), ', '.join(lacks))
    elif left <= 0:
        verdict = '네, 졸업학점 %s학점을 채움' % number_text(goal)
    else:
        verdict = '졸업학점 %s학점까지 %s학점 남음' % (number_text(goal), number_text(left))
        verdict += '(그 가운데 %s은 꼭 채워야 함)' % ', '.join(lacks) if lacks else ''
    parts = ['전공 %s' % number_text(got['전공'])]
    parts.append(
        '교양 %s%s' % (number_text(got['교양']), '(%s까지 인정)' % number_text(cap) if got['교양'] > cap else '')
    )
    parts += ['자유선택 %s' % number_text(free)] if free else []
    sel['넘긴 학점으로 셈'] = True
    return answer_with(
        {k: v for k, v in user.items() if k != '앞 대화'},
        '바꿔 말한 학점으로 다시 셈한 졸업까지 남은 학점',
        '%s — %s = %s학점%s'
        % (verdict, ' + '.join(parts), number_text(counted), '(더 듣는 과목은 3학점으로 봄)' if guessed else ''),
        '앞에서 말한 학점을 이렇게 바꾸면 졸업까지 얼마나 남는지 묻는다',
        따로_확인할_것='전공필수 9과목과 교양 영역별 과목은 학점과 별도로 채워야 함',
    )


RULES = (one_each_and_more, how_many_of_size, credits_changed)
