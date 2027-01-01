"""영어: 이수면제 시험의 점수와 OPIc 등급, 대학영어Ⅰ·Ⅱ를 둘 다 들었을 때.

모두 작성 입력(user)을 받아, 맞는 질문이면 프로그램이 정한 답을 맨 앞에 넣은 새 작성 입력을, 아니면 받은 그대로를 돌려준다.
order.py의 note_…·write_…가 차례대로 부른다.
"""

import re

from . import follow_up_rules
from .shared import ANSWER_FIRST, TESTS, add_row, answer_with, bare, flat, letter_grade

_TEST = re.compile(
    r'토익|토플|텝스|오픽|토스|TOEIC|TOEFL|TEPS|OPI|(?:공인\s*)?(?:영어|어학)\s*(?:점수|성적|시험)', re.I
)


def english_test(kg, user, sel, q):
    """'토익 점수가 있어야 졸업되나요' — 영어 점수는 이수 면제 조건으로만 나오고, 졸업인증으로 요구되는지는 자료가 정하지 않았다는 답을 넣는다."""
    test = _TEST.search(q)
    if (
        not test
        or '졸업' not in q
        or not re.search(r'있어야|필요|해야|따야|내야|제출|되나|돼|없으면|필수|요건|조건|안\s*(?:봐|따|내)', q)
        or re.search(r'면제|대학영어|몇\s*점|영문', q)
    ):
        return user
    if any('졸업' in str(r.get('계산')) for r in user.get('계산') or [] if isinstance(r, dict)):
        return user
    test_name = re.sub(r'\s+', ' ', test[0])
    return add_row(
        user,
        {
            '계산': '졸업하려면 %s 점수가 필요한지' % test_name,
            '답': '자료에서 확인되지 않음 — 자료의 졸업 학점 요건에는 영어 점수 기준이 없고, 영어 점수는 대학영어(글로벌의사소통) 이수를 면제받는 조건으로만 나옴. 졸업인증으로 영어 점수를 요구하는지는 자료에 적혀 있지 않음',
        },
        '%s — %s. 필요 없다고 단정하지 않는다' % (q.strip(), ANSWER_FIRST),
    )


def both_english(kg, user, sel, said):
    """'대학영어2도 같이 들으면 둘 다 인정돼요?' — 하나는 택1을 채우고 하나는 교양을 더 들은 것이라는 답을 넣는다."""
    q = str(said[-1])
    recent = q + ' ' + (str(said[-2]) if len(said) > 1 else '')
    if (
        not re.search(r'대학영어|대영', flat(recent))
        or not re.search(
            r'둘\s*(?:다|모두)|두\s*(?:과목|개)\s*(?:다|모두)|[2Ⅱ]\s*(?:도|까지)|4\s*학점|모두|하나\s*더|1\s*,\s*2|1이랑\s*2',
            q,
        )
        or not re.search(r'인정|들어가|쳐|세|셈|채', q)
        or re.search(r'면제|점수', q)
    ):
        return user
    has_record = any('이수 내역' in k for k in user)
    if not has_record and re.search(r'기초\s*교양|기교|9\s*학점', q) and re.search(r'다|모두|4\s*학점|둘', q):
        return answer_with(
            user,
            '대학영어Ⅰ·Ⅱ를 둘 다 이수했을 때 기초교양에 들어가는 학점',
            '아니요, 기초교양에는 한 과목(2학점)만 들어감 — 글로벌의사소통은 택1이라 한 과목이 채우고, 나머지 한 과목(2학점)은 교양을 더 들은 것이 되어 교양 잔여학점(13학점)에 들어감',
            '대학영어 두 과목의 4학점이 모두 기초교양 요건에 들어가는지 묻는다',
        )
    return add_row(
        dict(
            user,
            근거=[_without_extra_english(item) for item in user.get('근거') or []],
            계산=[
                row
                for row in user.get('계산') or []
                if has_record or '어디' in q or '하나만' not in str(row) and '1과목만 고르는' not in str(row)
            ],
        ),
        {
            '계산': '대학영어Ⅰ·Ⅱ를 둘 다 이수했을 때 둘 다 인정되는지',
            '답': '둘 다 학점으로 인정됨 — 한 과목(2학점)은 글로벌의사소통(택1)을 채우고, 나머지 한 과목(2학점)은 교양을 더 들은 것이 되어 교양 잔여학점(13학점)에 들어감',
        },
        '%s — %s' % (q.strip(), ANSWER_FIRST),
    )


def _without_extra_english(item):
    """근거 항목에서 '더 이수한 대학영어' 줄을 뺀 것 — 이 답과 겹치는 줄이다."""
    if not isinstance(item, dict):
        return item
    return {
        k: ([x for x in v if not (isinstance(x, str) and '더 이수한 대학영어' in x)] if isinstance(v, list) else v)
        for k, v in item.items()
    }


# 이수면제 시험을 이르는 말
_SPEAK = re.compile(r'토스(?!트)|토익\s*스피킹|토익스피킹|toeic\s*speaking', re.I)
_TEPS = re.compile(r'(뉴\s*|new\s*|신\s*)?(?:텝스|teps)', re.I)


def _score_after(test, q):
    """시험 이름 바로 뒤에 말한 두세 자리 점수. 없으면 None."""
    return next((int(x) for x in re.findall(r'(?<!\d)(\d{2,3})(?!\d)', q[test.search(q).end() :])), None)


def exam(kg, user, sel, said, judged):
    """'토스는 몇'·'텝스 300' — 줄임말(토스 = 토익 스피킹)의 면제 기준, 또는 New TEPS와 이전 TEPS 기준 사이에 든 점수의 답을 넣는다."""
    q = said[-1]
    recent = ' '.join(said[-3:])
    node = kg.nodes.get('COND.ENGLISH')
    if (
        not node
        or not re.search(r'면제|대영|대학\s*영어|영어|토익|오픽|토플|점수', recent)
        or len(flat(q)) > 24
        or re.search(r'졸업|각각|교양|학점|맞|flex|플렉스|opic|오픽|토플|지텔프', q, re.I)
    ):
        return user
    cutoffs = {
        str(r['values'].get('면제 표의 영어시험 명칭')): str(r['values'].get('면제 표의 성적·점수 원문'))
        for r in node.get('member_rows') or []
        if isinstance(r.get('values'), dict)
    }
    if _SPEAK.search(q) and not re.search(r'토익(?!\s*스피킹)|텝스|오픽|토플', q) and 'TOEIC Speaking' in cutoffs:
        need = int(re.search(r'\d+', cutoffs['TOEIC Speaking'])[0])
        got = _score_after(_SPEAK, q)
        text = '%s 이상' % cutoffs['TOEIC Speaking']
        if got:
            text = ('면제됨' if got >= need else '면제 안 됨') + ' — 말한 점수 %d, 기준 %s' % (got, text)
        return answer_with(
            user,
            '토익 스피킹(TOEIC Speaking, 줄여서 토스)의 대학영어 이수면제 기준',
            text,
            '영어 이수면제에서 토익 스피킹 기준을 묻는다. 토스는 토익 스피킹의 줄임말이다',
        )
    teps = _TEPS.search(q)
    got = _score_after(_TEPS, q) if teps else None
    teps_cutoffs = re.search(r'(\d+)\D+(\d+)', cutoffs.get('TEPS', ''))
    if teps and not teps[1] and got and teps_cutoffs and int(teps_cutoffs[2]) <= got < int(teps_cutoffs[1]):
        return answer_with(
            user,
            '텝스 %d점으로 대학영어 이수면제가 되는지' % got,
            '어느 텝스인지에 따라 다름 — New TEPS 성적이면 기준 %s점을 넘어 면제되고, 이전 TEPS 성적이면 기준 %s점에 못 미쳐 면제되지 않음'
            % (teps_cutoffs[2], teps_cutoffs[1]),
            '이 텝스 점수로 영어 이수면제가 되는지 묻는다',
            면제되면='학점이 인정되는 것은 아니므로 그만큼 다른 교양을 더 들어 교양 34학점을 채워야 함',
        )
    return user


_OPIC = re.compile(r'오픽|opic', re.I)
# OPIc 등급(낮은 것부터). 이 차례는 시험의 일반적인 등급 차례이고, 자료에는 기준 등급(IM1)만 적혀 있다.
_OPIC_ORDER = ('NL', 'NM', 'NH', 'IL', 'IM1', 'IM2', 'IM3', 'IH', 'AL')
_OPIC_NAMES = {'N': 'Novice', 'I': 'Intermediate', 'A': 'Advanced', 'L': 'Low', 'M': 'Mid', 'H': 'High'}
_GRADE_WORDS = (
    (r'아이\s*엠\s*(?:원|일)', 'IM1'),
    (r'아이\s*엠\s*(?:투|이(?!\s*에요|예요|야|요|고|면|라|나|니|지))', 'IM2'),
    (r'아이\s*엠\s*(?:쓰리|삼)', 'IM3'),
    (r'아이\s*엠|인터미디[엇어]트?\s*미드|intermediate\s*mid', 'IM'),
    (r'아이\s*에이치|인터미디[엇어]트?\s*하이|intermediate\s*high', 'IH'),
    (r'아이\s*엘(?!츠|티)|인터미디[엇어]트?\s*로우?|intermediate\s*low', 'IL'),
    (r'에이\s*엘(?!츠|티)|어드밴스드?\s*로우?|advanced\s*low', 'AL'),
    (r'노비스\s*하이|novice\s*high', 'NH'),
    (r'노비스\s*미드|novice\s*mid', 'NM'),
    (r'노비스\s*로우?|novice\s*low', 'NL'),
)
_OPIC_GRADE = re.compile(r'(?<![A-Za-z])(NL|NM|NH|IL|IM\s*-?\s*[123](?!\d)|IM|IH|AL)(?![A-Za-z])', re.I)


def opic_grades(said):
    """이번 질문에서 말한 OPIc 등급들. 시험 이름이 이번 질문에 없으면 가장 가까운 앞 질문의 시험으로 보고, 어디에도 없으면 영어 면제를 말하는 대화로 보일 때만 OPIc로 본다."""
    grades = _grades_in(said[-1])
    if not grades and len(said) > 1 and _OPIC.search(said[-1]) and not _named_test(said[:-1]):
        grades = _grades_in(said[-2])  # '(IM2 받았는데 영어 빼도 돼?) 아 시험은 오픽이요'
    test = _named_test(said)
    if not test:  # 기준표에서 이런 등급을 쓰는 시험은 OPIc뿐
        recent = ' '.join(said[-3:])
        known = grades != ['IL'] and ('영어' in recent or any(re.match(r'IM\d', g) for g in grades))  # IL은 표의 이룸 표시이기도 함
        if known or re.search(r'면제|대학\s*영어|대영', recent):
            test = 'OPIc'
    if not _OPIC.search(test) or _SPEAK.search(test):
        return []  # 토익 스피킹도 같은 이름의 등급을 쓴다
    return grades


def _grades_in(text):
    """글에 나온 등급 이름들(IM2, 아이엠투, intermediate high)."""
    for words, grade in _GRADE_WORDS:
        text = re.sub(words, ' %s' % grade, text, flags=re.I)
    return list(dict.fromkeys(re.sub(r'[\s-]', '', g).upper() for g in _OPIC_GRADE.findall(text)))


def _named_test(said):
    """최근 세 질문 가운데 시험 이름을 말한 가장 가까운 질문. 없으면 ''."""
    return next((x for x in reversed(said[-3:]) if _TEST.search(x) or _SPEAK.search(x)), '')


def _grade_name(grade):
    """'IH' → 'IH(Intermediate High)'."""
    return '%s(%s %s)' % (grade, _OPIC_NAMES[grade[0]], _OPIC_NAMES[grade[1]])


def opic(kg, user, sel, said):
    """'오픽 IM2인데 면제돼?' — 말한 등급이 면제 기준표의 등급보다 높은지 낮은지 견준 답을 넣는다."""
    grades = opic_grades(said)
    ladder = re.search(r'단계|순서|올리|올려|(?:한|두|세|[1-3])\s*(?:칸|등급|계단)|오르면|올라가면|올랐', said[-1])
    if not grades and ladder and len(said) > 1:
        # '(IL인데) 한 단계만 올리면 돼요? > 두 단계면?' — 앞의 세 질문까지 거슬러 등급을 찾는다
        grades = next(filter(None, (opic_grades(said[: len(said) - k]) for k in range(1, min(4, len(said))))), [])
    node = kg.nodes.get('COND.ENGLISH')
    if not grades or not node:
        return user
    if '졸업' in said[-1] and not re.search(r'면제|영어\s*(?:수업|과목|안)|대학\s*영어|대영', said[-1]):
        return user
    need = next(
        (
            re.match(r'[A-Z]+\d?', str(r['values'].get('면제 표의 성적·점수 원문')))[0]
            for r in node.get('member_rows') or []
            if isinstance(r.get('values'), dict) and r['values'].get('면제 표의 영어시험 명칭') == 'OPIc'
        ),
        None,
    )
    if need not in _OPIC_ORDER:
        return user
    if grades == [need] and re.search(r'옆|괄호|표기|글자|인쇄|(?:칸|행)(?:에|의)', said[-1]):
        return user  # 등급이 아니라 표에 적힌 글자를 물음
    at = _OPIC_ORDER.index(need)
    verdicts, climbed = [], False
    for grade in grades:
        if grade == 'IM':
            verdicts.append('숫자 없는 IM: IM1·IM2·IM3 가운데 무엇이든 면제됨(IM1은 기준과 같고 IM2·IM3은 기준보다 높음)')
            continue
        below = at - _OPIC_ORDER.index(grade)
        if not below:
            verdicts.append('%s: 기준 등급과 같아 면제됨' % _grade_name(grade))
        elif below < 0:
            verdicts.append('%s: 기준(%s)보다 높은 등급이라 면제됨' % (_grade_name(grade), need))
        else:
            after = _after_steps(grade, said[-1], at) if ladder else []
            climbed = climbed or bool(after)
            verdicts += after  # 몇 단계 오르면 되는지 물었으면 그 결론이 먼저
            verdicts.append('%s%s: 기준(%s)보다 낮은 등급이라 면제 안 됨' % ('지금 등급 ' if after else '', _grade_name(grade), need))
            if ladder:
                verdicts.append('%s에서 %d단계 올리면 %s이 되어 면제됨' % (grade, below, need))
    if grades != [need]:
        sel['OPIc 등급을 견줌'] = True
    row = {'계산': '말한 OPIc 등급으로 대학영어(글로벌의사소통) 이수가 면제되는지', '답': '. '.join(verdicts)}
    if len(grades) > 1 or ladder:
        row['OPIc 등급 차례(낮은 것부터)'] = ' < '.join(map(_grade_name, _OPIC_ORDER))
    if '편입' in ' '.join(said[-3:]):
        row['편입생이면'] = '교양 이수 의무가 없어 영어 성적과 관계없이 대학영어를 듣지 않아도 됨'
    else:
        row['면제되면'] = '학점이 인정되는 것은 아니므로 그만큼 다른 교양을 더 들어 교양 34학점을 채워야 함'
    return add_row(
        user,
        row,
        '%s — 말한 시험은 OPIc, 등급은 %s이다. %s%s'
        % (said[-1].strip(), ', '.join(grades), '그만큼 오른 등급으로 면제되는지 묻는다. ' if climbed else '', ANSWER_FIRST),
    )


_STEPS = {'한': 1, '두': 2, '세': 3, '1': 1, '2': 2, '3': 3}


def _after_steps(grade, q, at):
    """'(NH인데) 두 칸 오르면 그땐 됨?' — 말한 만큼 올랐을 때의 등급과 면제 여부. 몇 단계인지 말하지 않았으면 []."""
    m = re.search(r'(한|두|세|[1-3])\s*(?:칸|단계|등급|계단)', q)
    if not m:
        return []
    then = min(_OPIC_ORDER.index(grade) + _STEPS[m[1]], len(_OPIC_ORDER) - 1)
    verdict = '기준 등급 이상이라 면제됨' if then >= at else '아직 기준보다 낮아 면제 안 됨'
    return ['%s에서 %s단계 오르면 %s: %s' % (grade, _STEPS[m[1]], _grade_name(_OPIC_ORDER[then]), verdict)]


def both_eng(kg, user, sel, said, judged):
    """'대영 둘다 들었는데'처럼 두 과목을 모두 들었다고만 말한 글에, 하나는 택1이고 하나는 교양을 더 들은 것이라는 답을 넣는다. 성적표가 있으면 두 과목을 실제로 이수했을 때만."""
    if not re.match(
        r'^(?:나는|난|저는|나|저)?(?:대영|대학영어)(?:1,?2|ⅠⅡ|Ⅰ,Ⅱ|1이랑2|12)?(?:은|는|을|를)?(?:둘다|둘모두|두개다|두과목다|모두|다)(?:들었|이수했|했)(?:는데|어|음|어요|는데요|는데어떻게돼|는데괜찮아|는데괜찮나|는데상관없어|는데상관없나)\S{0,3}$',
        bare(said[-1]),
    ):
        return user
    if (
        judged
        and sum('대학영어' in str(c.get('과목명')) and letter_grade(c) not in ('F', 'W', 'NP', '') for c in judged[1])
        < 2
    ):
        return user
    return answer_with(
        user,
        '대학영어Ⅰ·Ⅱ를 둘 다 이수했을 때 둘 다 인정되는지',
        '둘 다 학점으로 인정됨 — 한 과목(2학점)은 글로벌의사소통(택1)을 채우고, 나머지 한 과목(2학점)은 교양을 더 들은 것이 되어 교양 잔여학점(13학점)에 들어감',
        '대학영어 두 과목을 모두 들은 것이 어떻게 셈해지는지 묻는다',
    )


def no_test(kg, user, sel, said, judged):
    """'(토스 130) 아이엘츠는 몇 점이면 돼요?' — 면제 기준표에 없는 시험이면 확인할 수 없다는 답과 표에 있는 시험의 기준을 넣는다."""
    q = said[-1]
    named = [n for n, p in TESTS if re.search(p, q, re.I)]
    table = next(
        (
            str(c['값'])
            for c in follow_up_rules.claims(kg, 'RU.ENGLISH') + follow_up_rules.claims(kg, 'COND.ENGLISH')
            if isinstance(c, dict) and c.get('관계') == '면제 기준 점수'
        ),
        '',
    )
    if (
        not named
        or not table
        or any(n.lower() in table.lower() for n in named)
        or not re.search(r'점|면제|인정|되|돼|등급|대학\s*영어|대영|영어', ' '.join(said[-2:]))
    ):
        return user
    return answer_with(
        user,
        '%s 점수로 영어(글로벌의사소통) 이수가 면제되는지' % named[0],
        '확인할 수 없음 — 면제 기준표(1쪽)에 %s가 없어 몇 점이면 되는지 자료에 적혀 있지 않음' % named[0],
        '%s로도 영어 이수가 면제되는지, 몇 점인지 묻는다' % named[0],
        표에_있는_시험과_기준=table,
    )
