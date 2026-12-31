"""앞에서 말하거나 물은 학점을 짧게 이어 묻는 질문('(졸업까지 몇 학점 남음?) 전공은', '합쳐서', '10학점 더 들으면 졸업돼?').

규칙마다 (kg, user, sel, said, judged)를 받아, 맡은 질문이면 값 하나로 좁힌 작성 입력을, 아니면 받은 user를 그대로 돌려준다.
said: 이 대화에서 학생이 한 말(마지막이 이번 질문), judged: 성적표로 판정한 (결과, 과목 표) 또는 None.
차례: 성적표가 있는 대화 → 말한 학점만 있는 대화 → 두 학번 견주기. 다른 파일은 credit_rules를 거쳐 부른다."""

import re
from dataclasses import dataclass

from . import transcript_rules
from .shared import (
    COUNT_WORDS_ALL,
    KIND_ONLY_QUESTION,
    KIND_WORDS,
    SPORT,
    answer_with,
    bare,
    courses_in_order,
    credit_cap,
    flat,
    is_judged,
    letter_grade,
    number_text,
    requirement_rows,
    required_credits,
)

# 학점만 견준 답에 함께 밝히는 것
CHECK_COURSES = '전공필수 9과목, 기초교양 영역별 과목, 균형교양 4개 영역을 모두 이수했는지'

# 성적표가 있는 대화

_LACK = re.compile(r'남[았은는아음]|부족|모자|더\s*(?:필요|들|이수|채)|채워야')

_OVER = re.compile(r'넘[어었은긴친는]|넘겼|초과')

_HAVE = re.compile(r'몇\s*학점\s*(?:들었|땄|이수|했|돼|이야|이에요|인가)|(?:들은|이수한|딴)\s*학점|지금까지\s*몇')


def short(kg, user, sel, said, judged):
    """'(졸업까지 몇 학점 남음? >) 교양은' — 앞에서 물은 것(남은·넘은·들은 학점)을 그 구분에 대해 답한다."""
    m = KIND_ONLY_QUESTION.match(bare(said[-1]))
    if not m or not is_judged(judged) or len(said) < 2:
        return user
    measure, before = _measure(said)
    if (
        not measure
        or re.search(r'면\s|면\?|들으면|통과|패스|붙', ' '.join(said[-3:]))
        or re.search(r'친구|선배|후배|신입생', before)
    ):
        return user
    kind = KIND_WORDS[m[1]]
    got = part_row(judged, kind, measure)
    if not got:
        return user
    text, missing = got
    more = {}
    if measure == '남은':
        taking = [c for c in judged[1] if not letter_grade(c) and str(c.get('이수구분')).startswith(kind)]
        if taking:
            more['지금 듣는 과목'] = (
                ', '.join('%s %s학점' % (c['과목명'], number_text(c.get('학점') or 0)) for c in taking)
                + ' — 위 값에는 넣지 않음'
            )
        if missing:
            more['학점과 별도로 남은 것'] = ', '.join(missing)
    return answer_with(
        user,
        '%s 학점 가운데 %s 것' % (kind, measure),
        text,
        '앞에서 물은 것(%s)을 %s에 대해 이어 묻는다' % (before.strip(), kind),
        **more
    )


def _measure(said):
    """앞에서 무엇을 물었는지 가장 가까운 질문부터 찾는다 → ('넘은'·'남은'·'들은', 그 질문)."""
    for text in reversed(said[:-1][-3:]):
        for measure, pattern in (('넘은', _OVER), ('남은', _LACK), ('들은', _HAVE)):
            if pattern.search(text):
                return measure, text
        if not KIND_ONLY_QUESTION.match(bare(text)):
            return None, None
    return None, None


def part_row(judged, kind, how):
    """한 구분의 남은·넘은·들은 학점 → (답, 학점과 별도로 빠진 것). 기준 학점이 없으면 None."""
    result = judged[0]
    if not result.get('학점 합계'):  # 졸업요건을 판정하지 않는 학생
        return None
    have = float(result['학점 합계'].get('교양 이수' if kind == '교양' else kind) or 0)
    need = re.search(r'\d+', str((requirement_rows(result).get(kind + ' 학점') or {}).get('기준')))
    if need is None:
        return None
    need = float(need[0])
    missing = [x for x in transcript_rules.lacking(result) if x.startswith(kind) and '학점' not in x.split('(')[0]]
    now = (kind, number_text(have), number_text(need))
    if how == '남은' and have < need:
        text = '%s학점 남음 — %s %s학점 이수, 기준 %s학점' % (number_text(need - have), *now)
    elif how == '남은':
        text = '남은 학점 없음 — %s %s학점 이수, 기준 %s학점을 채움' % now
    elif how == '넘은' and have > need:
        text = '%s학점 넘음 — %s %s학점 이수, 기준 %s학점' % (number_text(have - need), *now)
    elif how == '넘은':
        text = '넘은 학점 없음 — %s %s학점 이수, 기준 %s학점' % now
    else:
        text = '%s학점 — %s 이수 학점(기준 %s학점)' % (number_text(have), kind, number_text(need))
    return text, missing


def _courses_to_add(kg, said, judged):
    """앞 질문에서 채우려고 말한 과목(이름 또는 '체육 두 개') → [(이수구분, 학점, 이름)]."""
    for text in reversed(said[:-1][-2:]):
        if not re.search(r'채[워우]|때[워우]|메[꾸우꿔워]|들으면|넣으면', text):
            continue
        taken = {str(x.get('과목명')) for x in judged[1]}
        courses = [c for c in courses_in_order(kg, text + ' ') if c['name'] not in taken]
        # 과목 이름 찾기는 세 글자부터라, 두 글자인 체육 과목('축구', '요가')은 따로 찾는다
        courses += [
            c
            for c in kg.courses.values()
            if len(c['name']) == 2
            and c['attrs'].get('related_department') == '체육'
            and c['name'] in text
            and c not in courses
        ]
        if courses:
            return [_course_to_add(c) for c in courses]
        count = re.search(r'(하나|한|둘|두|셋|세|[1-5])\s*(?:개|과목)', text)
        if SPORT.search(text) and count:
            return [('균형교양-인문예술', 1.0, '체육')] * (COUNT_WORDS_ALL.get(count[1]) or int(count[1]))
        return []
    return []


def _course_to_add(course):
    """성적표에 더할 과목 (이수구분-영역, 학점, 이름)."""
    attrs = course['attrs']
    area = '-' + re.sub(r'^\d+\.?', '', str(attrs.get('area'))) if attrs.get('area') else ''
    return str(attrs.get('classification')) + area, float(attrs.get('credits') or 0), course['name']


_LEFT_ALL = re.compile(
    r'^(?:그럼|그러면|근데)?(?:이제)?(?:졸업까지|졸업하려면|총|전체)?(?:남는|남은)?(?:건|거는|것은|거|학점은|학점이)?(?:이제)?(?:몇학점|얼마나|얼마)(?:이나)?(?:더)?(?:남|이야|이에요|인데|들어야|필요|돼|야)\S{0,6}$'
)


def left_after(kg, user, sel, said, judged):
    """'(교양 2학점 남은 거 축구 요가로 채워도 돼?) 그럼 졸업까지 몇 학점 남아?' — 앞에서 말한 과목을 넣어 다시 판정한다."""
    if len(said) < 2 or not is_judged(judged) or not _LEFT_ALL.match(bare(said[-1])):
        return user
    adds = _courses_to_add(kg, said, judged)
    if not adds:
        return user
    now = transcript_rules.judge_again(kg, judged)
    then = transcript_rules.judge_again(kg, judged, [(kind, credits) for kind, credits, _name in adds])
    left_now, left_then = (float(transcript_rules.total(x).get('부족') or 0) for x in (now, then))
    if then.get('결론') == '판정하지 않음':
        return user
    names = list(dict.fromkeys(name for _kind, _credits, name in adds))
    what = ', '.join(names) if len(names) == len(adds) else '%s %d과목' % (names[0], len(adds))
    if then.get('넘긴 학점으로 채운 잔여학점'):
        sel['넘긴 학점으로 셈'] = True
    return answer_with(
        user,
        '앞에서 말한 %s까지 들은 뒤 졸업까지 남는 학점' % what,
        '%s학점 — 지금 %s학점이 남았고 %s(%s학점)을 들으면 %s학점이 남음'
        % (
            number_text(left_then),
            number_text(left_now),
            what,
            number_text(sum(credits for _kind, credits, _name in adds)),
            number_text(left_then),
        ),
        '앞 질문의 과목을 들었다고 볼 때 졸업까지 남는 학점을 묻는다',
        그때_남는_것=', '.join(transcript_rules.lacking(then)),
    )


def fits(kg, user, sel, said, judged):
    """'(졸업까지 17학점) 마지막 학기에 다 들을 수 있는 양이야?' — 신청 한도는 자료에 없다고 하고, 배분 계획에서 가장 많은 학기와 견준 것을 참고로 준다."""
    question = said[-1]
    if (
        not is_judged(judged)
        or not re.search(
            r'(?:마지막|한|다음|이번|1)학기(?:에|안에|만에|로)?(?:\S{0,6})?다(?:들을수|채울수|끝낼수|듣는게|들어도)',
            bare(question),
        )
        or re.search(r'교양|전공|전필|전선', question)
        or courses_in_order(kg, question)
    ):
        return user
    left = float(transcript_rules.total(judged[0]).get('부족') or 0)
    adds = _courses_to_add(kg, said, judged)
    if not adds and len(said) > 2:
        adds = _courses_to_add(kg, said[:-1], judged)
    added = sum(credits for _kind, credits, _name in adds)
    plan = transcript_rules.yearly_plan(kg)
    if not left or not plan:
        return user
    busiest = max(plan.values())
    must = requirement_rows(judged[0]).get('전공필수 과목') or {}
    return answer_with(
        user,
        '졸업까지 남은 학점을 한 학기에 다 들을 수 있는지',
        '자료로는 정할 수 없음 — 한 학기에 신청할 수 있는 최대 학점이 자료에 없음. 남은 학점은 %s학점%s이고, 16쪽 배분 계획에서 가장 많은 학기가 %s학점이라 %s'
        % (
            number_text(left),
            '(앞에서 말한 과목 %s학점 포함)' % number_text(added) if added else '',
            number_text(busiest),
            '그보다 많지는 않음' if left <= busiest else '그보다 많음',
        ),
        '남은 학점이 한 학기에 들을 수 있는 양인지 묻는다',
        **{
            '그 학기에 열려야 하는 남은 전공필수': ', '.join(map(str, must.get('빠진 과목') or [])),
            '참고': '배분 계획은 계획표이고 신청 한도가 아님',
        }
    )


# 말한 학점만 있는 대화


@dataclass
class _Spoken:
    """이어진 말에 나온 전공·교양 학점을 졸업학점과 견준 것."""

    major: float
    general: float
    need: dict
    cap: float

    @property
    def total(self):
        """졸업학점(교양·전공·자유선택 기준의 합)."""
        return self.need['교양'] + self.need['전공'] + self.need['자유선택']

    @property
    def counted(self):
        """졸업학점에 들어가는 학점(교양은 상한까지)."""
        return self.major + min(self.general, self.cap)

    @property
    def left(self):
        """졸업학점까지 남은 학점."""
        return max(0, self.total - self.counted)

    @property
    def meets_both(self):
        """전공과 교양의 기준을 모두 채웠는가."""
        return self.major >= self.need['전공'] and self.general >= self.need['교양']

    @property
    def cap_mark(self):
        """교양이 상한을 넘었을 때 붙이는 말. 넘지 않았으면 빈 글자."""
        return '(42까지 인정)' if self.general > self.cap else ''


def _spoken(kg, said):
    """이번 말까지 이어진 말에서 전공·교양 학점(가정이든 이수든) — '전공 90학점 들으면 … > 교양은 34만 들으면 되고?'. 둘 다 말하지 않았으면 None."""
    got = {}
    for text in said[-4:]:
        for part, credits in re.findall(r'(전공|교양)(?:은|는|을|이|도|만)?\s*(\d{2,3})(?!\s*(?:학번|년))', text):
            got[part] = float(credits)
    if len(got) < 2 or not kg.by_role('credit_cap'):
        return None
    return _Spoken(got['전공'], got['교양'], required_credits(kg), float(credit_cap(kg)))


def _other_student(said):
    """이전 학번이나 다른 전공유형·편입·전과 이야기가 섞인 말인가."""
    return re.search(r'학번|복수|부전공|편입|전과', ' '.join(said))


def rest_two(kg, user, sel, said, judged):
    """'(전공 90 들으면 > 교양은 34만?) 그럼 90 34 하면 6 남는 거 맞지' — 넘긴 학점까지 센 남은 학점으로 답한다. 이어서 '그 6은 아무거나 들어도 돼?'도 같은 셈으로 답한다."""
    question = said[-1]
    if judged or len(said) < 2 or _other_student(said[-4:]):
        return user
    spoken = _spoken(kg, said)
    if not spoken or not spoken.meets_both:
        return user
    asks_left = re.search(r'남[는은았아음]|더\s*(?:들|필요|채)|모자|부족', question)
    asks_what = re.search(r'아무\s*(?:거|것|과목)|뭘로|뭐로|무엇으로|무슨\s*과목|어떤\s*과목', question)
    left, both = spoken.left, (spoken.major, spoken.general)
    numbers = [float(x) for x in re.findall(r'(?<!\d)\d{1,3}(?!\d)', question)]
    if asks_what and left in numbers and re.search(r'되|돼|채|들', question):
        sel['넘긴 학점으로 셈'] = True
        return answer_with(
            user,
            '남은 %s학점(졸업 잔여학점)을 무엇으로 채울 수 있는지' % number_text(left),
            '자유선택 과목(다른 학과 전공과목, 교직·군사학 과목 등)으로 채우면 되고, 전공을 더 듣거나 교양을 합계 42학점까지 더 들은 학점도 보통 졸업 잔여학점으로 셈',
            '앞에서 셈한 남은 학점을 아무 과목으로 채워도 되는지 묻는다',
            따로_채워야_하는_것='전공필수 9과목과 기초교양·균형교양 영역별 과목은 이 학점과 별도로 이수해야 함',
        )
    if asks_left and not asks_what and all(x in numbers for x in both):
        guessed = [x for x in numbers if x not in (*both, spoken.total, 0)]
        verdict = '네, 맞음 — ' if guessed == [left] else '아니요 — ' if guessed else ''
        total = number_text(spoken.total)
        sel['넘긴 학점으로 셈'] = True
        return answer_with(
            user,
            '전공 %s학점과 교양 %s학점을 들으면 졸업학점까지 남는 학점' % tuple(map(number_text, both)),
            verdict
            + '%s, 졸업학점 %s학점까지 %s학점 남음'
            % (
                '전공 %s + 교양 %s%s = %s학점'
                % (*map(number_text, both), spoken.cap_mark, number_text(spoken.total - left)),
                total,
                number_text(left),
            ),
            '두 구분의 학점을 더하면 졸업까지 몇 학점이 남는지 묻는다',
            졸업_잔여학점='기준을 넘긴 전공·교양 학점은 보통 졸업 잔여학점을 채운 것으로 셈',
        )
    return user


_ADD_UP = re.compile(
    r'^(?:그럼|그러면|그거|그걸|이거|다|모두|전부|싹)*(?:합쳐서|합치면|합하면|더하면|합계는?|총합은?|합은)(?:얼마|몇학점|몇|총)?\S{0,4}$'
)


def add_up(kg, user, sel, said, judged):
    """'(전선 몇 학점? > 전필은 > 교양 > 잔여는) 합쳐서' — 앞에서 하나씩 물은 구분의 기준을 모두 더한다."""
    if judged or len(said) < 3 or not _ADD_UP.match(bare(said[-1])) or re.search(r'\d', ' '.join(said[-6:])):
        return user
    need = required_credits(kg)
    asked = {part for part in _parts_asked_before(said) if part in need}
    if '교양' in asked:
        asked -= {'기초교양', '균형교양'}
    if '전공' in asked:
        asked -= {'전공필수', '전공선택'}
    if len(asked) < 2:
        return user
    parts = [p for p in ('교양', '기초교양', '균형교양', '전공', '전공필수', '전공선택', '자유선택') if p in asked]
    covers_all = {'교양', '자유선택'} <= asked and ('전공' in asked or {'전공필수', '전공선택'} <= asked)
    return answer_with(
        user,
        '앞에서 물은 구분의 기준 학점을 더한 값',
        '%s학점%s — %s'
        % (
            number_text(sum(need[p] for p in parts)),
            '(졸업학점과 같음)' if covers_all else '',
            ' + '.join('%s %s' % ('졸업 잔여학점' if p == '자유선택' else p, number_text(need[p])) for p in parts),
        ),
        '앞에서 하나씩 물은 구분의 학점을 모두 더하면 얼마인지 묻는다',
    )


def _parts_asked_before(said):
    """바로 앞에서 잇달아 짧게 물은 구분들."""
    out = []
    for text in reversed(said[:-1][-6:]):
        if len(flat(text)) > 16:
            break
        parts = [KIND_WORDS[word] for word in KIND_WORDS if word in flat(text)]
        if re.search(r'잔여|자유\s*선택|자선', text) and '교양' not in text:
            parts.append('자유선택')
        if re.match(r'균형', text):
            parts.append('균형교양')
        if not parts:
            break
        out += parts
    return out


def plan_more(kg, user, sel, said, judged):
    """'교양 40 전공 80 들었는데 10학점 더 들으면 졸업되는 거야?', 이어서 '교양으로는?'·'전공으로는?' — 말한 전공·교양이 모두 기준을 넘었을 때 남은 학점으로 답한다."""
    if judged or _other_student(said[-4:]):
        return user
    text = ' '.join(said[-4:])
    if re.search(r'자유\s*선택|자선|잔여', text) or re.search(r'전필|전선|전공\s*(?:필수|선택)|기초|균형|균교', text):
        return user
    spoken = _spoken(kg, said)
    if not spoken or not spoken.meets_both:
        return user
    question, before = said[-1], ' '.join(said[-3:-1])
    more = re.search(r'(\d{1,2})\s*학점\s*(?:만\s*)?더', question)
    if more and re.search(r'졸업|되|돼|끝|채', question):
        answer = _if_more_credits(user, spoken, float(more[1]))
    elif (
        len(said) > 1
        and spoken.left
        and re.match(
            r'^(?:그럼|그러면|근데)?(?:그|남은)?(?:\d{1,2}학점)?(?:은|을|도)?(?:다)?(?:전공|전선)(?:으로는?|과목으로는?|으로만?다?채워도)\S{0,8}$',
            bare(question),
        )
        and re.search(r'더\s*(?:들|이수)|채[워우]|남', before)
    ):
        answer = _fill_left_with_major(user, spoken)
    elif (
        len(said) > 1
        and spoken.left
        and re.match(r'^(?:그럼|그러면|근데)?교양(?:으로는?|과목으로는?|으로채워도)\S{0,8}$', bare(question))
        and re.search(r'채[워우]|메[꾸우]|더\s*(?:들|이수)|남', before)
    ):
        answer = _fill_left_with_general(user, spoken)
    else:
        return user
    sel['넘긴 학점으로 셈'] = True
    return answer


def _general_plus_major(spoken):
    """'교양 40 + 전공 80'."""
    return '교양 %s%s + 전공 %s' % (number_text(spoken.general), spoken.cap_mark, number_text(spoken.major))


def _if_more_credits(user, spoken, more):
    """'10학점 더 들으면 졸업되는 거야?'의 답."""
    left, total = spoken.left, number_text(spoken.total)
    text = '졸업학점은 채워짐 — ' if more >= left else '아직 모자람 — '
    text += '%s + 더 들을 %s = %s학점, 졸업학점 %s학점' % (
        _general_plus_major(spoken),
        number_text(more),
        number_text(spoken.counted + more),
        total,
    )
    if more < left:
        text += '까지 %s학점 남음' % number_text(left - more)
    return answer_with(
        user,
        '말한 학점에 %s학점을 더 들으면 졸업학점이 채워지는지' % number_text(more),
        text,
        '%s학점을 더 들으면 졸업할 수 있는지 묻는다' % number_text(more),
        따로_확인할_것=CHECK_COURSES,
        덧붙일_말='학점을 견준 값이고 졸업 확정은 아님',
    )


def _fill_left_with_major(user, spoken):
    """'전공으로는?'의 답."""
    left = number_text(spoken.left)
    return answer_with(
        user,
        '남은 %s학점을 전공으로 채울 수 있는지' % left,
        '가능 — 전공은 기준(78학점)을 넘겨 들은 학점도 졸업학점에 들어가고 보통 졸업 잔여학점을 채운 것으로 셈. %s + 전공 %s 더 = %s학점'
        % (_general_plus_major(spoken), left, number_text(spoken.total)),
        '남은 학점을 전공 과목으로 채워도 되는지 묻는다',
        따로_확인할_것=CHECK_COURSES,
    )


def _fill_left_with_general(user, spoken):
    """'교양으로는?'의 답. 상한까지 남은 자리만큼만 된다."""
    room, had = max(0, spoken.cap - spoken.general), number_text(spoken.general)
    if not room:
        text = '안 됨 — 교양은 42학점까지만 인정되는데 이미 %s학점을 들었음' % had
    elif room < spoken.left:
        text = '%s학점까지만 가능 — 교양은 42학점까지 인정되고 이미 %s학점을 들었음. 나머지 %s학점은 전공이나 자유선택으로 채워야 함' % (
            number_text(room),
            had,
            number_text(spoken.left - room),
        )
    else:
        text = '가능 — 교양은 42학점까지 인정되므로 앞으로 %s학점까지 더 셀 수 있음' % number_text(room)
    return answer_with(
        user,
        '남은 %s학점을 교양으로 채울 수 있는지' % number_text(spoken.left),
        text,
        '남은 학점을 교양으로 채워도 되는지 묻는다',
    )


_HOW_MUCH_LEFT = re.compile(r'(?:얼마나|얼마|몇\s*학점)\s*(?:을|를|이|가)?\s*(?:더|남|모자|부족|채워)')


def _asks_left_with_both(said):
    """'교양 38 전공 84 들었으면 130 채우려면 얼마나 더 들어야 돼요? > 만약 교양을 46까지 들어버린 상태면요?' — 말한 학점에서 졸업까지 남은 학점을 묻거나, 앞에서 그렇게 묻고 학점만 바꿔 말했는가."""
    credits = [set(re.findall(r'(전공|교양)(?:은|는|을|이|도|만)?\s*\d{2,3}(?!\s*(?:학번|년))', text)) for text in said]
    if _HOW_MUCH_LEFT.search(said[-1]):
        return len(credits[-1]) == 2
    return bool(
        len(said) > 1
        and credits[-1]
        and len(credits[-2]) == 2
        and _HOW_MUCH_LEFT.search(said[-2])
        and re.search(r'(?:면|라면|은|는)(?:요|은|은요|는요)?\s*[?？~.]*\s*$', said[-1])
    )


def two_said(kg, user, sel, said, judged):
    """'전공 60 교양 34 들었는데 전공만 더 들으면 졸업돼? > 몇 학점 더 들어야 되는데' — 전공 기준까지가 아니라 졸업까지 더 들어야 하는 학점으로 답한다."""
    question, text = said[-1], ' '.join(said[-4:])
    now = str(kg.curriculum['연도'] % 100)
    own = re.sub(r'(?<!\d)(?:20)?%s\s*학번' % now, '', text)
    if judged or re.search(
        r'학번|복수|부전공|편입|전과|자유\s*선택|자선|잔여|전필|전선|전공\s*(?:필수|선택)|기초|균형|균교|남[았은]|친구|선배',
        own,
    ):
        return user
    major_only = re.search(r'전공만\s*(?:더\s*)?(?:들으면|듣고|채우면)', question) and re.search(
        r'졸업|되|돼|끝', question
    )
    asks_amount = re.match(
        r'^(?:그럼|그러면|근데|총)*(?:몇학점|얼마나|얼마)(?:을|를)?(?:더)(?:들어야|들으면|필요|채워야|이수)\S{0,8}$',
        bare(question),
    )
    asks_amount = asks_amount or _asks_left_with_both(said)
    spoken = _spoken(kg, said)
    if not spoken or not (major_only or asks_amount) or not re.search(r'들었|이수|채웠|땄|했', text):
        return user
    general_lack = max(0, spoken.need['교양'] - spoken.general)
    major_lack = max(0, spoken.need['전공'] - spoken.major)
    needed = max(spoken.left, general_lack + major_lack)
    if not needed:
        return user
    sel['넘긴 학점으로 셈'] = True
    now = '전공 %s + 교양 %s%s = %s학점' % (
        number_text(spoken.major),
        number_text(spoken.general),
        spoken.cap_mark,
        number_text(spoken.counted),
    )
    if major_only:
        text = _with_major_only(spoken, now, needed, general_lack, major_lack)
        return answer_with(
            user,
            '전공만 더 들어 졸업학점을 채울 수 있는지',
            text,
            '전공만 더 들으면 되는지 묻는다',
            따로_확인할_것=CHECK_COURSES,
        )
    lacks = ['%s %s학점' % (k, number_text(v)) for k, v in (('전공', major_lack), ('교양', general_lack)) if v]
    how = '. 그 가운데 꼭 채울 것은 %s' % ', '.join(lacks) if lacks else ''
    rest = needed - general_lack - major_lack
    if rest:
        how += '이고, ' if lacks else '. '
        how += '나머지 %s학점은 자유선택이나 전공을 더 들어 채움(교양은 42학점까지)' % number_text(rest)
    return answer_with(
        user,
        '말한 학점에서 졸업까지 더 들어야 하는 학점',
        '%s학점 — 지금 %s, 졸업학점 %s학점%s' % (number_text(needed), now, number_text(spoken.total), how),
        '졸업까지 몇 학점을 더 들어야 하는지 묻는다',
        따로_확인할_것=CHECK_COURSES,
    )


def _with_major_only(spoken, now, needed, general_lack, major_lack):
    """'전공만 더 들으면 졸업돼?'의 답."""
    if general_lack:
        head = '안 됨 — 교양이 %s학점 모자라 교양도 들어야 함. ' % number_text(general_lack)
    else:
        head = '학점으로는 됨 — 전공을 %s학점 더 들으면 졸업학점 %s학점이 채워짐. ' % (
            number_text(needed),
            number_text(spoken.total),
        )
    not_enough = ''
    if not general_lack and major_lack and needed > major_lack:
        not_enough = '. 전공 기준(78학점)만 채우는 %s학점으로는 모자람' % number_text(major_lack)
    return head + '지금 %s이고 %s학점이 더 필요함%s' % (now, number_text(needed), not_enough)


def free_after(kg, user, sel, said, judged):
    """'전공을 90학점 들으면 자유선택은 얼마나 더 들어야 되나요?' — 넘긴 전공·교양 학점만큼 줄어든 자유선택을 답한다."""
    question = said[-1]
    major = re.search(r'전공\s*(?:을|만|은)?\s*(\d{2,3})\s*(?:학점)?', question)
    general = re.search(r'교양\s*(?:을|은|도)?\s*(\d{2})', question)
    if (
        judged
        or not major
        or not re.search(r'자유\s*선택|자선|잔여', question)
        or not re.search(r'얼마|몇|남|더|안\s*(?:들|듣)', question)
        or _other_student(said[-3:])
        or re.search(r'자유\s*선택\S{0,2}\s*\d|들었|이수했', question)
    ):
        return user
    need, cap = required_credits(kg), float(credit_cap(kg))
    major_credits = float(major[1])
    general_credits = float(general[1]) if general else need['교양']
    over = major_credits - need['전공']
    if over <= 0 or general_credits < need['교양']:
        return user
    left = max(0, need['자유선택'] - over - (min(general_credits, cap) - need['교양']))
    sel['넘긴 학점으로 셈'] = True
    return answer_with(
        user,
        '전공 %s학점·교양 %s학점을 들었을 때 더 들어야 하는 자유선택 학점'
        % (number_text(major_credits), number_text(general_credits)),
        ('%s학점' % number_text(left) if left else '더 들을 것 없음(0학점)')
        + ' — 전공은 기준 %s학점을 %s학점 넘고, 넘긴 학점은 보통 졸업 잔여학점 %s학점을 채운 것으로 셈%s'
        % (
            number_text(need['전공']),
            number_text(over),
            number_text(need['자유선택']),
            '' if general else '. 교양을 기준 %s학점만 들었을 때의 값' % number_text(general_credits),
        ),
        '전공을 %s학점 들으면 자유선택을 얼마나 들어야 하는지 묻는다' % number_text(major_credits),
    )


# 두 학번 견주기

_SAME = re.compile(r'똑같|같[아은나]|마찬가지|다른가|달라|차이')


def cap_both(kg, user, sel, said, judged):
    """'(18학번인데 교양을 상한보다 많이 들었어요) 26학번 후배도 똑같아요?' — 상한을 넘긴 교양의 처리가 두 학번에서 다르다는 것을 답한다."""
    question, text = said[-1], ' '.join(said[-2:])
    now = kg.curriculum['연도']
    years = {2000 + int(y) for y in re.findall(r'(?<!\d)(?:20)?([0-2]\d)\s*학번', text)}
    if re.search(r'신입생|신입', question):
        years.add(now)
    years = sorted(years)
    if (
        len(said) < 2
        or not _SAME.search(question)
        or len(years) != 2
        or years[1] != now
        or not 2002 <= years[0] <= 2020
        or not re.search(r'교양', text)
        or not re.search(r'상한|넘|초과|42', text)
        or not any('교양 최대 상한 학점 초과 시 잔여학점으로 인정' in str(n.get('name')) for n in kg.nodes.values())
    ):
        return user
    return answer_with(
        user,
        '교양 상한을 넘긴 학점의 처리가 두 학번에서 같은지',
        '아니요, 다름 — %d학번은 교양 상한을 넘긴 학점이 잔여학점으로 인정되고(19쪽 경과조치), %d학번은 42학점을 넘긴 교양이 졸업학점에도 졸업 잔여학점에도 들어가지 않고 총 취득학점과 성적에만 남음(1쪽)'
        % tuple(years),
        '앞에서 말한 교양 상한을 넘긴 학점의 처리가 %d학번에게도 같은지 묻는다' % years[1],
    )
