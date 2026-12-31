"""기준을 넘겨 이수한 학점이 어디에 쓰이는지('교양이 기준보다 많으면 잔여학점으로 넘어가?', '전공을 더 들으면 버려져?').

셈의 뜻: 교양은 인정 상한까지, 전공은 모두 졸업학점에 들어가고, 기준을 넘긴 몫은 졸업 잔여학점(자유선택 자리)을 채운 것으로 센다.
자료에 직접 적힌 셈이 아니어서 이 셈이 든 답에는 학과에 확인하라는 말(OFFICE)을 붙인다.
차례: 넘긴 몫을 물은 질문 → 자유선택을 몇 학점 들어야 하는지 → 답과 근거 다듬기. 다른 파일은 credit_rules를 거쳐 부른다."""

import json
import re

from ..added_documents.base_curriculum import base_only, unchanged
from ..understanding import credit_observations
from . import course_rules, requirement_rules
from .shared import (
    ANSWER_FIRST,
    USUAL,
    add_row,
    credit_cap,
    is_current_curriculum,
    number_or_zero,
    number_text,
    put_row,
    required_credits,
)

UNSETTLED = '원문이 정하지 않음'  # 그래프의 주장에서 원문이 답을 정하지 않은 것의 표시
THREE_PARTS = {'교양', '전공', '자유선택'}

# 전공을 기준보다 더 이수한 몫

_PAST_MAJOR = re.compile(
    r'(?:전공|전선|전필)(?!\s*능력)(?:(?!자유|자선|잔여|졸잔|[?!.,]).){0,24}?(?:넘(?:[는은긴친치쳐쳤게겨겼기어었]|으면)|초과|(?:더|많이)\s*(?:들(?!어야)|듣|이수(?!해야)|수강(?!해야))|보다\s*(?:더\s*)?많)|(?:전공|전선|전필)\s*(?:학점)?(?:이|은|에서)?\s*남는(?!\s*(?:시간|학기|자리|때))'
    r'|(?:넘(?:는|은|긴|친)|초과(?:한|된)?|남는|(?:넘게|넘겨|더|많이)\s*(?:들은|이수한|수강한|채운))\s*(?:\d+\s*학점(?:의|은)?\s*)?(?:전공|전선|전필)'
)

_TO_REST = re.compile(
    r'(?:잔여(?:\s*학점)?|졸잔|자유\s*선택(?:\s*(?:학점|과목|교과목))?|자선)\s*(?:(?:으로|로|에)(?:도|는|만)?\s*(?:\S+\s+){0,2}?(?:들어(?!야)|넘어|넘겨|넘길|인정|쳐|치[는나니지]|처리|산입|포함|계산|돌[리려릴]|빠[지져]|가[나냐요는도면네]|가\s*[?？]|가능|갈|간|되|돼|된|될|대체|채|넣|셀|세[나는]|잡|바꿔|바꾸|옮|쓸|써|쓰)'
    r'|(?:을|를|은|는|이|가|도)?\s*(?:안\s*|못\s*)?(?:대신|대체|채워|채울|채운|채움|채우(?:려|는\s*데|기)|안\s*들어도|없어도|되|돼|된|될|인정|처리|산입|취급)|(?:을|를|은|는)\s*(?:\S+\s+){0,3}?\S+(?:으로|로)(?:도|만)?\s*(?:채|대신|대체))|어디(?:로|에)\s*(?:가|들어|빠|넘어|인정|포함|속)'
)

_NOT_OWN = re.compile(
    r'교양|균교|기교|확교|균형|기초|확대|다른|타\s*(?:과|학과|전공|학부)|딴|복수|복전|부전|연계|융합|다전공|주전공|제\s*2|학과|학부|[가-힣]과\s*전공'
)

_NOT_PAST = re.compile(
    r'(?:전공|전선|전필|전공\s*필수|전공\s*선택)\s*(?:과목|학점)?\s*(?:말고|이?외에|아닌|아니|빼고|제외)|비\s*전공|최소\s*전공|심화\s*전공|(?<!\d)(?:21|24|33|45)(?!\d)|신청|접수|사이트|홈페이지|메뉴|로그인|어디(?:로|에)\s*(?:들어)?가(?:서|야|면)'
)

_OTHERS_MAJOR = re.compile(
    r'(?:다른|타|딴)\s*(?:학?과|학부|전공)|[가-힣]{2,}(?:학과|학부)|[가-힣]과\s*전공|(?:복수|부|연계|융합)\s*전공|비\s*전공|전공(?:\s*과목)?(?:이|가)?\s*아닌|교양'
)

_OWN_DEPT = re.compile(r'(?:우리|저희|본|자기)\s*(?:학과|과)(?:의)?(?=\s|전공|$)|컴공과?|컴퓨터\s*공학과?')


def past_major(kg, note, sel):
    """'전공을 90학점 들으면 넘는 12학점은 졸업 잔여학점으로 들어가요?' — 자기 학과 전공의 기준을 넘긴 몫이 쓰이는 곳을 준다.
    타 학과 전공, 교양을 넘긴 몫(past_least), 몇 학점인지 묻는 말은 다루지 않는다. 자료 연도 교육과정의 학생만."""
    question, read = (
        _OWN_DEPT.sub(' ', re.sub(r'단일\s*전공', ' ', str(note.get(k) or ''))) for k in ('질문', '질문 풀이')
    )
    sel = sel or {}
    if (
        sel.get('route') in ('OUT_OF_SCOPE', 'SERVICE')
        or not _asks_where_major_goes(question, read)
        or credit_observations.basis(kg, sel)['kind'] != 'current'
        or (sel.get('slots') or {}).get('student_type') == kg.by_role('prior_students')
    ):
        return note
    rest = requirement_rules.requirement_table(kg).get('졸업 잔여학점')
    claims = [
        c
        for c in kg.claims.get(rest) or []
        if c.get('관계') == '잔여학점 인정' and '전공' in str(c.get('세부')) and '교양' not in str(c.get('세부'))
    ]
    if len(claims) != 1 or claims[0].get('해결') != UNSETTLED:
        return note
    row = {
        '계산': '기준을 넘겨 이수한 전공 학점이 쓰이는 곳',
        '답': '들어감 — 전공은 이수한 학점을 모두 졸업학점(총 인정 학점)에 세고, %s은 졸업 잔여학점(%s학점)을 채우는 것으로 셈함. 모자라는 만큼만 자유선택으로 채우면 됨. %s'
        % (
            re.sub(r'\s*전공 학점$', ' 전공', str(claims[0]['세부'])),
            kg.nodes[rest]['attrs'].get('value'),
            USUAL,
        ),
    }
    return put_row(note, row)


def _asks_where_major_goes(question, read):
    """기준을 넘긴 자기 학과 전공이 졸업 잔여학점으로 가는지 묻는 말인가."""
    to_rest = _TO_REST.search(question)
    if (
        not to_rest
        or _NOT_OWN.search(question)
        or _NOT_PAST.search(question)
        or _OTHERS_MAJOR.search(read)
        or re.search(r'몇|얼마|얼만|중복|두\s*번|또\s', question)
    ):
        return False
    past = _PAST_MAJOR.search(question)
    if not past:
        # '(전선은?) 넘은 거는 잔여학점으로 쳐줌?' — 이어 묻는 말은 풀이에 무엇을 넘겼는지 있다
        return bool(
            not re.search(r'전공|전선|전필', question)
            and re.search(r'넘[는은긴친치]|초과', question)
            and re.search(r'전공[^.?!]{0,30}?(?:초과|넘[는은긴겨게])', read)
            and not _NOT_OWN.search(read)
        )
    between = question[past.end() : to_rest.start()] if past.end() <= to_rest.start() else ''
    # '전공 더 들었고 자유선택으로 18학점 채웠어'는 둘을 따로 이수했다는 말이다
    return not (
        re.search(r'(?:고|는데|은데|인데|지만|니까?|구)\s', between)
        and not re.search(r'(?:그|이)(?:거|것|건|게|걸)|넘|초과|남는|(?:더|많이)\s*(?:들은|이수한)|나머지', between)
        and not re.search(r'인정|쳐|치[는나니지]|넘|돌|빠|대체|처리|산입|옮|바꾸|바꿔|어디', to_rest[0])
    )


_WASTE = re.compile(r'버려|버리|날아|날라|날리|사라|없어지|소용|낭비|헛')

_OVER_WIDE = re.compile(r'넘[는은긴친치어]|초과|남[는은]|넘게|넘겨|더\s*(?:들|이수)|많이\s*(?:들|이수)')


def wasted(note, sel):
    """'전공 90학점 들으면 남는 12학점은 버려지는거야?' — 전공은 이수한 학점을 모두 졸업학점에 센다는 값을 준다."""
    question = str(note.get('질문') or '')
    if (
        not _WASTE.search(question)
        or not _OVER_WIDE.search(question)
        or not re.search(r'전공|전선', question)
        or _NOT_OWN.search(question)
        or _OTHERS_MAJOR.search(str(note.get('질문 풀이') or ''))
        or (sel or {}).get('route') in ('OUT_OF_SCOPE', 'SERVICE')
        or _find_row(note, lambda name: '졸업학점에 들어가는지' in name)
    ):
        return note
    return put_row(
        note,
        {
            '계산': '기준을 넘겨 이수한 전공 학점이 졸업학점에 들어가는지',
            '답': '들어감(버려지지 않음) — 전공은 이수한 학점을 모두 졸업학점(총 인정 학점)에 셈함(교양과 달리 전공의 인정 상한은 원문에 없음)',
        },
    )


def _find_row(note, matches):
    """'계산' 칸에서 이름이 matches에 맞는 첫 줄."""
    return next((r for r in note.get('계산') or [] if isinstance(r, dict) and matches(str(r.get('계산')))), None)


def _only_this_row(user, row, read):
    """근거와 다른 계산을 빼고 이 줄 하나로 답하게 한다."""
    return add_row({k: v for k, v in user.items() if k not in ('근거', '관계', '계산')}, row, read)


def excess(kg, user, sel, said, judged):
    """'(전공을 15학점 더 들었다) 넘친 건 그냥 버려지는 건가요' — 넘긴 전공이 졸업 잔여학점 자리를 채운다는 값 하나로 답한다."""
    question = str(said[-1])
    if not re.search(
        r'넘[은친긴는치기]|초과|남는\s*(?:학점|거|건)|더\s*들은\s*(?:거|건|것|학점)', question
    ) or not re.search(r'버려|버리|날[아라]|없어|사라|인정|쳐|치[나는]|어떻게|어디|셈|의미|소용|손해|들어가|넘어가', question):
        return user
    if re.search(r'교양|전공|전선|전필', question):
        about = question
    elif re.search(r'(?<!\d)78(?!\d)', question):  # '78 넘는 건 버려지는 건가요?' — 전공 기준 학점을 숫자로만 부른 것
        about = '전공'
    else:  # '이번 학기까지 다 통과하면요?'처럼 무엇인지 적지 않은 질문은 건너뛰고 그 앞을 본다
        about = next(
            (
                str(t)
                for t in reversed(said[-4:-1])
                if re.search(r'교양|전공|전선|전필|균교|기교|자유\s*선택|잔여', str(t))
            ),
            '',
        )
    if not re.search(r'전공|전선', about) or re.search(r'교양|균교|기교|복수|부전공|타\s*과|다른\s*과', about):
        return user
    if not judged and not is_current_curriculum(kg, sel):
        return user
    read = '%s — 기준보다 더 들은 전공 학점이 어떻게 되는지 묻는다. %s' % (question.strip(), ANSWER_FIRST)
    known = _find_row(user, lambda name: '넘겨 이수한 전공 학점이 쓰이는 곳' in name)
    if known:
        return _only_this_row(user, known, read)
    over = None
    if judged and judged[0].get('결론') == '판정하지 않음':
        return user
    if judged:
        requirement = next((r for r in judged[0].get('요건별') or [] if r['요건'] == '전공 학점'), {})
        have = float(judged[0]['학점 합계'].get('전공') or 0)
        need = re.search(r'\d+', str(requirement.get('기준')))
        over = have - float(need[0]) if need else None
    row = {
        '계산': '기준을 넘겨 이수한 전공 학점이 쓰이는 곳',
        '답': '버려지지 않음 — 전공은 이수한 학점이 모두 졸업학점 130에 들어가고, 기준을 넘긴 %s은 졸업 잔여학점(자유선택 자리)을 채운 것으로 셈함'
        % ('전공 %s학점' % number_text(over) if over and over > 0 else '전공 학점'),
    }
    sel['넘긴 학점으로 셈'] = True
    return _only_this_row(user, row, read)


# 교양을 기준보다 더 이수한 몫

_PAST_LEAST = re.compile(
    r'(?:기준|최소|34)\s*(?:학점)?\s*(?:보다|을|를|치)?\s*(?:\S+\s+){0,2}?(?:많|넘|넘치|초과|더\s*(?:들|이수))'
)


def past_least(kg, note, sel):
    """'교양이 기준보다 많으면 그거 잔여학점으로 넘어가?' — 최소 기준을 넘겨 상한까지의 몫과 상한을 넘긴 몫을 나누어 답하게 한다."""
    question = str(note.get('질문') or '')
    if (
        '교양' not in question
        or not _PAST_LEAST.search(question)
        or re.search(r'42|상한|최대|한도|균형|기초|확대|교양\s*잔여', question)
        or not re.search(r'잔여|자유\s*선택|자선', question)
    ):
        return note
    claims = [
        c
        for c in kg.claims.get(requirement_rules.requirement_table(kg).get('졸업 잔여학점')) or []
        if c.get('관계') == '잔여학점 인정' and '교양' in str(c.get('세부'))
    ]
    counted = [c for c in claims if c.get('해결') == UNSETTLED]
    refused = [c for c in claims if c.get('해결') != UNSETTLED and c.get('값') is False]
    if len(counted) != 1 or len(refused) != 1:
        return note
    row = {
        '계산': '기준을 넘겨 이수한 교양 학점이 졸업 잔여학점으로 인정되는지',
        '답': '%s: 졸업 잔여학점으로 셈함(%s) / %s: 졸업 잔여학점으로 인정하지 않음'
        % (counted[0]['세부'], USUAL, refused[0]['세부']),
    }
    read = note.get('질문 풀이')
    bounds = re.findall(r'(\d+)\s*학점', str(counted[0]['세부']))[:2]
    if len(bounds) == 2:
        least, cap = bounds
        read = '교양을 최소 기준 %s학점보다 많이 이수하면 그 넘긴 학점이 졸업 잔여학점으로 인정되는지, %s학점을 넘겨 %s학점까지의 몫과 %s학점을 넘긴 몫으로 나누어 묻는다' % (
            least,
            least,
            cap,
            cap,
        )
    return dict(note, **{'질문 풀이': read, '계산': [row] + list(note.get('계산') or [])})


def excess_ge(kg, user, sel, said, judged):
    """'34 넘은 거 중에 자유선택으로 쳐주는 게 있어?'·'교양도 초과하면 똑같아요?' — 34~42학점의 몫과 42학점을 넘긴 몫을 나누어 답한다."""
    question, resolved = str(said[-1]), str(sel.get('question_resolved') or '')
    if (
        not re.search(r'넘[은친긴는치겨]|초과|34\s*(?:학점)?\s*(?:을|를)?\s*넘', question)
        or re.search(r'성적|평점|지워', question)
        or '교양' not in question + resolved
        or re.search(r'전공|전선|전필|균형|기초|확대|균교|기교', question)
        or not re.search(
            r'버려|버리|날[아라려]|인정|쳐|똑같|같아|같은|자유\s*선택|잔여|어떻게|어디|의미|소용|쓸모|들어가|넣|돌리|대신|세[나어]',
            question,
        )
    ):
        return user
    read = (
        '%s — 기준보다 더 들은 교양 학점이 어떻게 되는지 묻는다. "계산"의 답에 있는 두 몫을 모두 쓴다'
        % question.strip()
    )
    known = _find_row(user, lambda name: name.startswith('기준을 넘겨 이수한 교양'))
    if known:
        return _only_this_row(user, known, read)
    if not judged and not is_current_curriculum(kg, sel):
        return user
    if judged and judged[0].get('결론') == '판정하지 않음':
        return user
    have, mine = _own_general_credits(said, judged)
    sel['넘긴 학점으로 셈'] = True
    over_cap = have and have > 42 and len(said) > 1 and re.search(r'^\s*(?:그|아)?\s*(?:초과|넘[은친긴])', question)
    up_to_cap = re.search(r'34\D{1,12}42\s*(?:학점)?\s*(?:까지|안\s*되|이하|미만|사이)', question)
    if (re.search(r'42|상한', question) or over_cap) and not up_to_cap:
        row = {
            '계산': '교양 42학점을 넘긴 학점이 졸업 잔여학점(자유선택 자리)으로 들어가는지',
            '답': '아니요, 들어가지 않음 — 42학점을 넘긴 몫은 졸업학점에도 잔여학점에도 들어가지 않음(총 취득학점과 성적에는 인정). 34학점을 넘겨 42학점까지의 몫(최대 8학점)은 졸업 잔여학점 자리를 채운 것으로 셈함'
            + mine,
        }
        read = '%s — 교양 42학점을 넘긴 학점이 어떻게 되는지 묻는다. %s' % (question.strip(), ANSWER_FIRST)
    else:
        row = {
            '계산': '교양 34학점을 넘겨 이수한 학점이 쓰이는 곳',
            '답': '42학점까지는 셈함 — 34학점을 넘겨 42학점까지의 몫(최대 8학점)은 졸업학점에 들어가고 졸업 잔여학점(자유선택 자리)을 채운 것으로 셈하며, 42학점을 넘긴 몫은 졸업학점에도 잔여학점에도 들어가지 않음'
            + mine,
        }
    return _only_this_row(user, row, read)


def _own_general_credits(said, judged):
    """이 학생의 교양 학점(성적표, 없으면 이 대화에서 말한 것)과 그것을 두 몫으로 나눈 말. 모르면 (None, '')."""
    if judged:
        have, who = float(judged[0]['학점 합계']['교양 이수']), '이 학생은 교양 %s학점이라'
    else:
        told = [
            re.search(
                r'교양\s*(?:을|은|이|만|학점)?\s*(?:을|은|이)?\s*(\d{2,3})(?!\s*(?:학점)?\s*(?:넘|초과|이상|까지|보다|을\s*넘))',
                str(text),
            )
            for text in reversed(said[-3:])
        ]
        told = next((m for m in told if m), None)
        if not told:
            return None, ''
        have, who = float(told[1]), '교양 %s학점이면'
    if have <= 34:
        return have, ''
    if have > 42:
        over = ', 42학점을 넘긴 %s학점은 졸업학점에 들어가지 않음' % number_text(have - 42)
    else:
        over = ' 42학점을 넘긴 것은 없음'
    kept = ' %s학점은 잔여학점으로 셈하고%s' % (number_text(min(have, 42) - 34), over)
    return have, '. ' + who % number_text(have) + kept


def cap_kept(kg, note, sel):
    """'(교양 45학점 …) 그럼 그 3학점은 성적에서도 빠져요?' — 상한을 넘긴 교양이 총 취득학점과 성적에는 남는다는 줄. 그런 질문이 아니면 None."""
    question, cap = str(note.get('질문') or ''), kg.by_role('credit_cap')
    rules = list(kg.targets(cap, '상한 초과 처리')) if cap else []
    if (
        note.get('물은 항목')
        or not set(rules) & set(sel.get('nodes') or [])
        or credit_observations.basis(kg, sel)['kind'] == 'historical'
        or not re.search(r'성적|평점|총\s*(?:취득\s*)?학점|취득\s*학점|(?<![가-힣])기록', question)
        or not re.search(r'빠|사라|지워|삭제|없어|남[아는]|그대로|안\s*들어|포함|반영|들어가|계산', question)
        or '졸업' in re.sub(r'졸업\s*잔여', '', question)
    ):
        return None
    asks_removed = re.search(r'빠[지져졌진]|사라|지워|삭제|없어|안\s*들어', question) and not re.search(
        r'안\s*(?:빠|사라|지워|없어)|남[아는]', question
    )
    return {
        '계산': '교양 %s학점을 넘긴 학점이 성적·총 취득학점에 남는지' % kg.nodes[cap]['attrs'].get('value'),
        '답': ('아님, 빠지지 않고 남음' if asks_removed else '남음(빠지지 않음)')
        + ' — 총 취득학점과 성적에는 그대로 인정됨. 졸업학점에만 들어가지 않고, 졸업 잔여학점으로도 인정되지 않음',
    }


def over_note(kg, note, sel):
    """1과목만 고르는 기초교양 영역에서 둘 이상 들었으면, 더 들은 학점을 교양 잔여학점에 셀 수 있다는 줄."""
    chosen = sel.get('택1 영역에서 더 들음')
    if not chosen:
        return note
    (area, need), rest = chosen
    return put_row(
        note,
        {
            '계산': '1과목만 고르는 영역의 과목을 둘 이상 이수했을 때',
            '답': '%s 요건은 1과목(%s학점)으로 채워지고, 더 이수한 과목의 학점은 교양 잔여학점(%s학점 이상)을 채우는 데 셀 수 있음'
            % (kg.name(area), need, kg.nodes[rest]['attrs']['value']),
        },
    )


# 자유선택을 몇 학점 들어야 하는지

_ASK_REST = re.compile(
    r'(?:자유\s*선택|자선|(?<!교양 )(?<!교양)잔여\s*(?:학점)?)(?!\s*\d)[^\d?.!]{0,24}(?:몇|얼마|얼만|더|부족|모자|남[았은는아]|필요|채[워우]|들어야|안\s*들)|(?:몇|얼마|얼만)[^?.!]{0,12}(?:자유\s*선택|자선)'
)


def said_rest(kg, user, sel):
    """성적표 없이 학점을 말한 대화: '교양 40 전공 84 들었어요. 자유선택 몇 학점 더?' — 넘긴 교양·전공을 졸업 잔여학점으로 센 값을 주고, 잔여학점의 비교 행도 같은 값으로 맞춘다."""
    heard = (sel or {}).get('said_credits') or {}
    rows = [r for r in user.get('프로그램이 확정한 값') or [] if isinstance(r, dict) and r.get('학생이 말한 학점')]
    if credit_observations.basis(kg, sel)['kind'] != 'current' or any(
        '2026' not in str(r.get('기준 교육과정')) for r in rows
    ):
        return user
    need, cap = required_credits(kg), credit_cap(kg)
    if not THREE_PARTS <= set(need) or not cap or heard.get('목표') or heard.get('다 채움'):
        return user
    had = _said_credits_by_part(user, rows, heard, need)
    over_general = max(0, min(had.get('교양', 0), cap) - need['교양'])
    over_major = max(0, had.get('전공', 0) - need['전공'])
    free, needed = had.get('자유선택', 0), need['자유선택']
    if not over_general + over_major or free >= needed:
        return user  # 자유선택만으로 채웠으면 넘긴 학점을 셀 일이 없다
    counted = free + over_general + over_major
    left = max(0, needed - counted)
    how = ' + '.join(
        text % number_text(v)
        for text, v in (
            ('자유선택 %s', free),
            ('기준을 넘긴 교양 %s', over_general),
            ('기준을 넘긴 전공 %s', over_major),
        )
        if v
    )
    compared = next((r for r in rows if r.get('요건') == '졸업 잔여학점'), None)
    cells = list(user.get('계산') or [])
    more = _free_plans(heard)
    asks = (
        more is not None
        and _ASK_REST.search(str(user.get('질문') or ''))
        and not _find_row(user, lambda name: '졸업까지 남은 학점' in name or '자유선택에서 남은' in name)
    )
    if not asks and not compared:
        return user
    out = dict(user)
    if compared:
        fixed = {k: v for k, v in compared.items() if k != '기준보다 많은 학점'}
        fixed['졸업 잔여학점으로 세는 학점'] = '%s(%s)' % (number_text(counted), how)
        fixed['결과'] = '부족' if left else '충족'
        fixed['부족 학점'] = number_text(left)
        out['프로그램이 확정한 값'] = [fixed if r is compared else r for r in user['프로그램이 확정한 값']]
    if asks:
        missing = [part for part in ('교양', '전공') if part not in had]
        cells.insert(0, _free_needed_row(needed, counted, left, how, more, missing))
        out['질문 풀이'] = (
            '학생이 말한 학점으로 졸업 잔여학점을 채우려면 자유선택을 몇 학점 더 들어야 하는지 묻는다. 답은 계산의 첫 칸에 있다'
        )
    elif USUAL not in json.dumps(cells, ensure_ascii=False):
        state = '%s학점 부족' % number_text(left) if left else '채움'
        row = {
            '계산': '졸업 잔여학점으로 센 학점',
            '답': '%s학점(%s), 기준 %s학점 — %s. %s' % (number_text(counted), how, number_text(needed), state, USUAL),
        }
        cells.insert(0, row)
    out['계산'] = cells
    return out


def _said_credits_by_part(user, rows, heard, need):
    """이 대화에서 이수했다고 말한 학점 {구분: 학점}. 전공필수와 전공선택을 모두 채웠으면 그 합이 전공이다."""
    had = {part: float(v) for part, v in heard.get('들음') or [] if part and v is not None}
    for row in rows:
        part = '자유선택' if row.get('요건') == '졸업 잔여학점' else row.get('요건')
        if part in THREE_PARTS:
            had.setdefault(part, float(row['학생이 말한 학점']))
    for row in user.get('프로그램이 확정한 값') or []:  # '전필 21 전선 69' — 둘을 더한 전공 학점은 합 행에 있다
        if (
            isinstance(row, dict)
            and row.get('요건') == '전공'
            and re.fullmatch(r'[\d.]+', str(row.get('학생이 말한 학점의 합') or ''))
        ):
            had.setdefault('전공', float(row['학생이 말한 학점의 합']))
    if '전공' not in had and all(had.get(part, 0) >= need.get(part, 1e9) for part in ('전공필수', '전공선택')):
        had['전공'] = had['전공필수'] + had['전공선택']
    return had


def _free_plans(heard):
    """지금 듣거나 앞으로 들을 자유선택 학점의 합. 다른 구분을 들을 계획도 말했으면 None."""
    plans = [(part, float(v)) for k in ('듣는', '들을') for part, v in heard.get(k) or []]
    return sum(v for _part, v in plans) if all(part == '자유선택' for part, _v in plans) else None


def _free_needed_row(needed, counted, left, how, more, missing):
    """'자유선택 몇 학점 더?'의 답 한 줄. missing: 학점을 말하지 않은 구분."""
    if left:
        text = '%s학점(기준 %s − %s)' % (number_text(left), number_text(needed), number_text(counted))
    else:
        text = '0학점 — 이미 채움(기준 %s학점, 센 학점 %s)' % (number_text(needed), number_text(counted))
    text += '. 센 학점은 ' + how
    if more:
        text += '. 지금 듣거나 앞으로 들을 자유선택 %s학점까지 이수하면 %s학점' % (
            number_text(more),
            number_text(max(0, left - more)),
        )
    if missing:
        text += '. %s 학점은 말하지 않아 넣지 않은 값' % '·'.join(missing)
    return {'계산': '자유선택으로 더 들어야 하는 학점(졸업 잔여학점)', '답': text + '. ' + USUAL}


_MUST_REST = re.compile(
    r'(?:자유\s*선택|(?<![가-힣])자선)[^\d?.!]{0,14}(?:꼭|반드시|필수|안\s*(?:들|듣|채)|없이|않아도|무조건|줄어|줄일|덜\s*들)|(?:꼭|반드시|무조건)[^\d?.!]{0,10}(?:자유\s*선택|(?<![가-힣])자선)'
)


def rest_rule(kg, user, sel):
    """'자유선택 꼭 들어야 해?'·'자유선택 안 들어도 돼?' — 학점을 말하지 않은 규정 질문에 졸업 잔여학점을 채우는 방법을 준다."""
    question = str(user.get('질문') or '')
    if (
        not _MUST_REST.search(question)
        or ((sel or {}).get('said_credits') or {}).get('들음')
        or credit_observations.basis(kg, sel)['kind'] != 'current'
        or any(isinstance(r, dict) and r.get('학생이 말한 학점') for r in user.get('프로그램이 확정한 값') or [])
    ):
        return user
    need, cap = required_credits(kg), credit_cap(kg)
    if not THREE_PARTS <= set(need) or not cap:
        return user
    general, major, free = need['교양'], need['전공'], need['자유선택']
    total = general + major + free
    if any(float(x) not in (general, major, free, cap, total) for x in re.findall(r'\d+(?:\.\d+)?', question)):
        return user  # 학생이 말한 학점이 있으면 그 셈은 said_rest가 한다
    n = number_text
    row = {
        '계산': '자유선택을 꼭 들어야 하는지',
        '답': '꼭 들어야 하는 것은 아님. 졸업 잔여학점 %s학점을 채워야 하고, 교양·전공을 기준보다 더 들은 만큼 자유선택이 줄어듦. %s'
        % (n(free), USUAL),
        '교양을 더 들으면': '교양 %s학점보다 더 들은 만큼 줄어듦. 교양은 %s학점까지만 인정되므로 최대 %s학점 줄어듦(예: 교양 %s·전공 %s이면 자유선택 %s학점)'
        % (n(general), n(cap), n(cap - general), n(cap), n(major), n(free - cap + general)),
        '전공을 더 들으면': '전공 %s학점보다 더 들은 만큼 줄어듦(예: 교양 %s·전공 %s이면 자유선택 0학점으로 %s학점)'
        % (n(major), n(general), n(major + free), n(total)),
    }
    return put_row(user, row)


def over_ge(kg, user):
    """'교양 많이 들으면 자유선택 줄어들어?' — 교양만 물었으면 rest_rule이 준 줄 대신 교양의 셈 하나만 준다."""
    question = str(user.get('질문') or '')
    cells = user.get('계산') or []
    if (
        not cells
        or not isinstance(cells[0], dict)
        or cells[0].get('계산') != '자유선택을 꼭 들어야 하는지'
        or '교양' not in question
        or re.search(r'전공|전선|전필|\d', question)
    ):
        return user
    need, cap = required_credits(kg), float(credit_cap(kg))
    general, free = need['교양'], need['자유선택']
    n = number_or_zero
    row = {
        '계산': '교양을 %s학점보다 더 들으면 자유선택이 줄어드는지' % n(general),
        '답': '줄어듦 — 교양을 %s학점보다 더 들은 만큼 자유선택을 덜 들어도 됨. 가장 많이 줄여도 %s학점(교양 %s학점까지 들었을 때)이라 자유선택은 %s학점이 남음. %s'
        % (n(general), n(cap - general), n(cap), n(free - cap + general), USUAL),
        '예': {
            '교양 %s학점' % n(credits): '자유선택 %s학점' % n(free - credits + general)
            for credits in (general, general + (cap - general) // 2, cap)
        },
    }
    about_cap = re.compile(r'%s학점|교양' % n(cap))  # 상한을 적은 줄은 이 셈과 뜻이 엇갈려 보이므로 근거에서 뺀다
    evidence = [
        {
            k: [x for x in v if not (isinstance(x, str) and about_cap.search(x))] if isinstance(v, list) else v
            for k, v in item.items()
        }
        for item in user.get('근거') or []
        if isinstance(item, dict) and str(item.get('항목')).startswith('졸업 잔여학점')
    ]
    out = dict(
        user,
        **{
            '계산': [row],
            '근거': evidence,
            '질문 풀이': '교양을 많이 들으면 들어야 하는 자유선택 학점이 줄어드는지 묻는다. "계산"의 답을 첫 문장의 결론으로 쓴다',
        }
    )
    out.pop('관계', None)
    return out


def both_rest(kg, sel, q):
    """'교양 딱 34네 잔여도 딱 맞아?' — 교양 옆에서 말한 '잔여'는 교양 잔여학점일 수도 졸업 잔여학점일 수도 있어 둘 다 고른다. 넘은 학점이 잔여로 가는지 묻는 말은 아니다."""
    table = requirement_rules.rows_of(kg)
    general, graduation = (table.get('교양 잔여학점') or [None])[0], (table.get('졸업 잔여학점') or [None])[0]
    nodes = list(sel.get('nodes') or [])
    asked = [x for x in sel.get('물은 것') or [] if isinstance(x, dict)]
    rest = [x for x in asked if x.get('항목') in ('교양 잔여학점', '졸업 잔여학점')]
    about_me = sel.get('질문 대상') in ('본인 기록', '둘 다')
    one_of_two = about_me and len({x['항목'] for x in rest}) == 1
    if (
        not general
        or not graduation
        or not re.search(r'교양', q)
        or not re.search(r'(?<!졸업)(?<!졸업\s)(?<!교양)(?<!교양\s)잔여', q)
        or re.search(r'전공|전필|전선|자유|자선|졸업|상한|초과|넘|42|18|130|확대|균형|기초', q)
        or (not one_of_two and (about_me and rest or graduation not in nodes or general in nodes))
    ):
        return
    if one_of_two:
        other = '졸업 잔여학점' if rest[0]['항목'] == '교양 잔여학점' else '교양 잔여학점'
        sel['물은 것'] = asked + [dict(rest[0], 항목=other)]
    sel['nodes'] = [n for n in nodes if n not in (general, graduation)] + [general, graduation]
    sel['풀이에서 되돌린 이름'] = {'앞': sel.get('question_resolved'), '뒤': None}
    sel['question_resolved'] = '%s ("잔여"는 교양 잔여학점과 졸업 잔여학점 두 요건으로 나누어 묻는다)' % q.strip()


# 근거와 답 다듬기

_NOT_FOR_REST = re.compile(r'졸업 잔여학점(?:에 중복 산입 불가|은 자유선택 교과목으로 충족)$')

_ONLY_FREE = re.compile(r'^(?:채울 수 있는 구분 — 자유선택|중복 계산: 교양·전공 과목의 졸업 잔여학점)')


def rest_facts(user):
    """넘긴 학점을 센 값을 줄 때는, 그 셈을 뒤집어 읽게 하는 근거('자유선택으로만 채움', '중복 산입 불가')를 뺀다. 중복을 물은 질문은 그대로 둔다."""
    if USUAL not in json.dumps(user.get('계산') or [], ensure_ascii=False) or re.search(
        r'중복|두\s*번|겹', str(user.get('질문'))
    ):
        return user
    evidence = []
    for item in user.get('근거') or []:
        if isinstance(item, dict):
            if _NOT_FOR_REST.search(str(item.get('항목') or '')):
                continue
            item = {
                k: [x for x in v if not (isinstance(x, str) and _ONLY_FREE.match(x))] if isinstance(v, list) else v
                for k, v in item.items()
            }
        evidence.append(item)
    out = dict(user, **{'근거': evidence})
    if user.get('관계'):
        out['관계'] = [
            r
            for r in user['관계']
            if not any(_NOT_FOR_REST.search(str(x)) for x in (r if isinstance(r, list) else [r]))
        ]
    return out


@base_only(unchanged(0))
def open_rest(user, kg=None, sel=None):
    """넘긴 학점으로 졸업 잔여학점을 채운 값을 주고, 같은 것을 '원문이 정하지 않음'이라고 적은 근거는 그 셈과 어긋나 보이지 않게 고친다. 성적표가 없는 대화에만 kg와 sel을 준다."""
    if kg is not None:
        user = rest_rule(kg, said_rest(kg, user, sel), sel)
        user = rest_facts(course_rules.list_size(kg, user, sel))
    from ..graduation import judging

    text = json.dumps(user, ensure_ascii=False, default=str)
    return _say_usual(user) if USUAL in text or judging.REST_NOTE in text else user


def _say_usual(value):
    """근거 안의 '잔여학점 인정: … — 원문이 정하지 않음'을 보통의 셈으로 바꿔 적는다. 자료에 직접 없다는 사실은 남긴다."""
    if isinstance(value, dict):
        return {k: _say_usual(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_say_usual(v) for v in value]
    if not isinstance(value, str):
        return value
    return re.sub(
        r'^(잔여학점 인정: .*?) — 원문이 정하지 않음(?:\s*\[근거:[^\]]*\])?',
        r'\1 — 보통 졸업 잔여학점으로 셈함(자료에 직접 적혀 있지 않아 학과에 확인 필요)',
        value,
    )


_REST_SAID = re.compile(
    r'졸업\s*잔여|자유\s*선택|(?<!교양 )잔여학점|(?:요건|기준)\S{0,2}\s*(?:모두|다|전부)\s*(?:채|충족)|(?:최소|적어도)\s*\d+\s*학점|졸업(?:까지|하려면|하시려면)[^.\n]{0,24}\d\s*학점'
)

OFFICE = '기준보다 더 이수한 교양·전공 학점은 졸업 잔여학점(자유선택 자리)을 채운 것으로 계산했습니다. 교육과정 자료에 직접 적혀 있지 않은 계산이니 학과에 확인하세요.'


def ask_office(answer, user, sel):
    """넘긴 학점으로 졸업 잔여학점을 채운 값이 든 답에만 학과에 확인하라는 말을 붙인다."""
    if (
        not (sel.get('넘긴 학점으로 셈') or USUAL in json.dumps(user, ensure_ascii=False, default=str))
        or re.search(r'(?:학과|학사\s*담당자)\S{0,4}\s*(?:\S+\s*)?(?:확인|문의)', answer)
        or not _REST_SAID.search(answer)
    ):
        return answer
    return answer.rstrip() + '\n\n' + OFFICE


def past_line(problems, user):
    """답 검사: '교양 35~42학점은 잔여학점으로 셉니다'의 35·43은 '34·42학점을 넘긴' 첫 학점이라 근거 밖 숫자로 세지 않는다."""
    rows = str((user or {}).get('계산') or '')
    allowed = {n for n, text in (('35', '34학점을 넘'), ('43', '42학점을 넘')) if text in rows}
    if not allowed:
        return problems
    out = []
    for problem in problems:
        if problem.get('kind') == 'NUMBER_NOT_IN_EVIDENCE':
            left = [v for v in problem.get('values') or [] if str(v) not in allowed]
            if not left:
                continue
            problem = dict(problem, values=left)
        out.append(problem)
    return out
