"""영어: 이수면제 시험의 점수, 대학영어Ⅰ·Ⅱ를 둘 다 들었을 때.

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
        or not re.search(r'점|면제|인정|되|돼|등급', ' '.join(said[-2:]))
    ):
        return user
    return answer_with(
        user,
        '%s 점수로 영어(글로벌의사소통) 이수가 면제되는지' % named[0],
        '확인할 수 없음 — 면제 기준표(1쪽)에 %s가 없어 몇 점이면 되는지 자료에 적혀 있지 않음' % named[0],
        '%s로도 영어 이수가 면제되는지, 몇 점인지 묻는다' % named[0],
        표에_있는_시험과_기준=table,
    )
