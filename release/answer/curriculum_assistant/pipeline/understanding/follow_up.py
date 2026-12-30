"""앞 대화에 기댄 짧은 질문과, 남의 이야기를 본인 이야기로 읽기 쉬운 질문을 바로잡는다. 모델을 부르지 않는다.

고르기 앞에서:     grades, asked(질문 글을 고쳐 고르기에 준다), told_numbers(고르기 출력 형식을 줄인다)
고르기 바로 뒤에:  own_only, of_others(이수 내역이 있는 대화), early(없는 대화)
풀이를 바로잡은 뒤: after(이수 내역이 없는 대화)
이수 내역의 값을 다루는 own·those·cells는 transcript_follow_up에 있고 이 모듈의 이름으로도 부른다.
service와 stages/understand, selection이 부른다. 조건이 분명할 때만 고치고 아니면 그대로 둔다."""

import copy
import re

from ..added_documents.base_curriculum import base_only
from . import transcript_follow_up

own = transcript_follow_up.own
those = transcript_follow_up.those
cells = transcript_follow_up.cells

ACADEMIC = ('LOOKUP', 'NO_EVIDENCE', 'CLARIFY', 'PERSONAL')  # 학사 질문으로 본 경로


def _flat(text):
    """빈칸을 뗀 글."""
    return re.sub(r'\s+', '', str(text or ''))


# ---------------- 고르기 앞 ----------------
_LOW = re.compile(
    r'(?<![A-Za-z])([abcdf])(?=\s*(?:\+|0(?!\d)|제로|플러스|플)?\s*(?:학점)?\s*(?:를|을|가|이)?\s*(?:맞|받|뜨|뜬|떴|떠|나온|나왔))'
)


def grades(q):
    """'나 f맞은거 뭐있지' — 소문자로 적은 성적을 대문자로. 받다·맞다·뜨다가 바로 뒤에 올 때만."""
    return _LOW.sub(lambda m: m[1].upper(), str(q)) if isinstance(q, str) else q


_ONLY_TERM = re.compile(
    r'\s*(?:(?:그럼|그러면|그리고|근데|아)\s*)*([12])\s*학기(?:는|은|엔|에는|에는요|때는)?\s*(?:요|여|용|어때\S*|어떤데\S*)?\s*[?？!.~]*\s*'
)


def asked(q, before):
    """'3학년 1학기에 열리는 전공필수가 뭐예요?' → '2학기는요?' — 학기만 바꾼 물음에 바로 앞 질문의 학년을 붙인 글."""
    m = _ONLY_TERM.fullmatch(str(q or ''))
    if not m or not before:
        return q
    prior = str(before[-1])
    at = set(re.findall(r'([1-4])\s*학년\s*([12])\s*학기', prior))
    if len(at) != 1 or len(set(re.findall(r'([1-4])\s*학년', prior))) != 1:
        return q
    ((year, term),) = at
    return re.sub(r'([12])\s*학기', year + r'학년 \1학기', str(q), count=1) if term != m[1] else q


# 숫자를 말한 글
_COUNTED = re.compile(
    r'\d|(?:한|두|세|네|다섯|여섯|일곱|여덟|아홉|열|스물|스무|서른|마흔|쉰|몇십)\s*(?:과목|학점|번|개|학기|영역|회|점)'
    r'|[일이삼사오육칠팔구십백]{1,4}\s*(?:학점|과목|점|학기|학년|학번|회|급)|오픽|토익|토플|텝스|토스|OPI|TOE|TEPS|[A-Z]{2}',
    re.I,
)
# 자기나 남의 처지(학번·학과·계열·학생 유형·어학 성적·다른 사람)를 말했을 법한 글. 넓게 잡는다
_SITUATED = re.compile(
    r'\d|학번|입학|재학|복학|휴학|편입|전과|신입|졸업(?:생|예정)|부전|복전|복수|다전|이중|연계|융합|자유\s*전공|타과|학과|학부|공학|컴공|계열|이공|자연계|상경|이과|문과|공대|인문|예체능|사범|간호|야간|재직|성인|계약'
    r'|치면|치고|친다|가정|만약|만일|고\s*하면|[라다]면|채우면|채운|외국인|유학|교환|장애|전공생|[가-힣]과(?:생|에서|\s|$)|과\s*(?:인데|이고|학생|다니)|친구|룸메|선배|후배|동기|(?<![가-힣])형|누나|언니|오빠|동생|애들|사람|걔|얘|오픽|토익|토플|텝스|토스|영어|OPI|TOE|TEPS|TOP',
    re.I,
)


def told_numbers(fmt, said):
    """고르기 출력 형식에서, 학생이 한 번도 말하지 않은 것의 칸을 빈 목록으로만 쓰게 한 형식.
    숫자를 말한 적이 없으면 '학생이 말한 숫자' 칸을, 처지를 말한 적이 없으면 학생 조건 칸들을 막는다. 고르기가 말한 적 없는 값을 지어 적지 않고 짧게 끝낸다."""
    columns = (fmt or {}).get('properties') or {}
    if not columns.get('numbers'):
        return fmt
    texts = [str(s or '') for s in said]
    empty = set()
    if not any(_COUNTED.search(t) for t in texts):
        empty |= {'numbers'}
    if not any(_SITUATED.search(t) for t in texts):
        empty |= {'학생 조건 기록', 'conditions'}
    if not empty:
        return fmt
    return dict(fmt, properties={k: dict(v, maxItems=0) if k in empty else v for k, v in columns.items()})


# ---------------- 고르기 바로 뒤 ----------------
_WHO = r'(?:애|친구|사람|학생|선배|후배|동기|분|형|언니|누나|오빠|동생)'
# '편입한 친구는', '친구가 이번에 전과' — 다른 사람의 편입·전과·복학 이야기
_THIRD = re.compile(
    r'(?:편입|전과|재입학|복학|휴학)\S{0,3}\s*'
    + _WHO
    + r'(?:들)?(?:은|는|이|가|도|한테|의)?(?![가-힣])|(?<![가-힣])(?:(?:내|제|우리)\s*)?'
    + _WHO
    + r'(?:들)?(?:은|는|이|가|도|네)?\s*(?:이번에\s*|작년에\s*)?(?:편입|전과|재입학|복학|휴학)'
)
_ME = re.compile(r'(?<![가-힣])(?:나|저|내|제)(?:는|도|가|의|한테|에게)?(?![가-힣])(?!\s*' + _WHO + ')')


def own_only(kg, sel, said=()):
    """이수 내역이 있는 대화에서 고르기의 두 가지 잘못을 바로잡는다.
    '편입한 친구는 교양 면제라던데 맞아?' 뒤의 '그럼 나는?'에 친구의 조건을 본인 조건으로 적은 기록을 빼고,
    '그거 다 들으면'에 가정할 과목 여러 개를 쉼표로 이어 한 칸에 적은 것을 나눈다."""
    _drop_other_persons_type(kg, sel, said)
    _split_joined_courses(kg, sel)


def _drop_other_persons_type(kg, sel, said):
    records = sel.get('학생 조건 기록') or []
    keep = [r for r in records if not _is_other_persons(r, said)]
    if len(keep) == len(records):
        return
    sel['학생 조건 기록'] = keep
    names = [str((kg.nodes.get(str(n).split(':', 1)[-1]) or {}).get('name')) for n in sel.get('nodes') or []]
    if sel.get('질문 대상') != '본인 기록' or not any(re.search(r'편입|전과|재입학', name) for name in names):
        return
    reading = str(sel.get('question_resolved') or '')
    if said and re.search(r'(?:편입|전과|재입학)생(?:으로서|인|이므로|이라)', reading):
        reading = str(said[-1])  # 풀이가 이 학생을 편입생으로 못 박았으면 학생이 한 말로 되돌린다
    sel['question_resolved'] = (
        '%s (학생은 편입·전과·재입학했다고 말한 적이 없음 — 앞에서 나온 다른 사람의 조건을 이 학생에게 적용하지 않음)'
        % reading.strip()
    )


def _is_other_persons(record, said):
    """본인 조건으로 적었지만 다른 사람을 두고 한 말인가. 대화에 남의 편입 이야기가 있고 옮긴 말('나도 고를수있음?')에는 편입·전과·재입학이 없는 것도."""
    quote = str(record.get('사용자 원문') or '')
    if record.get('대상') != '본인':
        return False
    if _THIRD.search(quote) and not _ME.search(quote):
        return True
    typed = re.search(r'편입|전과|재입학', str(record.get('학생 유형') or ''))
    return bool(typed and _THIRD.search(' '.join(said)) and not re.search(r'편입|전과|재입학', quote))


def _split_joined_courses(kg, sel):
    """조각이 모두 과목 이름일 때만 나눈다."""
    names = {_flat(n['name']) for n in kg.courses.values()}
    for item in sel.get('물은 것') or []:
        supposed = item.get('가정') if isinstance(item, dict) else None
        for column in ('더할 과목', '뺄 과목'):
            if not supposed or not any(',' in str(s) for s in supposed.get(column) or []):
                continue
            out = []
            for s in supposed[column]:
                parts = [p.strip() for p in str(s).split(',') if p.strip()]
                out += parts if len(parts) > 1 and all(_flat(p) in names for p in parts) else [s]
            supposed[column] = list(dict.fromkeys(out))


def of_others(sel, q):
    """이수 내역이 있는 대화의 '편입한 애는 교양 안들어도 된다던데 진짜야?' — 이 학생이 아니라 그 학생에게 규정이 적용되는지 묻는다고 풀이를 고친다."""
    if sel.get('질문 대상') == '규정' and _THIRD.search(q) and not _ME.search(q):
        sel['question_resolved'] = (
            '%s — 이 학생 본인이 아니라 질문에 나온 다른 학생에게 그 규정이 적용되는지 묻는다' % q.strip()
        )


_NEW_RULE = re.compile(r'(?<!\d)(?:20)?26\s*(?:학번|학년도|년도|년)?\s*(?:기준|꺼|거|것|껄|걸|교육\s*과정)')
_FOLLOW = re.compile(r'보면|봐도|따르|따라|바꿔|바꾸|적용|갈아|쓰면|써도|맞추|맞춰|옮기|옮겨|선택')
_OTHERS = re.compile(r'친구|선배|후배|동기|언니|오빠|누나|형(?:이|은)|동생')


@base_only()
def early(kg, sel, q, said):
    """'(22학번인데요 …) 26학번 기준이 더 좋아 보이면 그쪽으로 바꿔도 되나요' — 따를 기준으로 말한 26을 학생의 학번으로 읽지 않게,
    기존 재학생이 2026 교육과정을 따를 수 있는지의 규정으로 답하게 한다. 다른 사람이나 편입·전과 이야기, 학점을 셈하는 질문은 그대로 둔다."""
    q = str(q or '')
    years = [int(y) for t in (said or [])[:-1] for y in re.findall(r'(?<!\d)(?:20)?(\d\d)\s*학번', str(t))]
    if not years or years[-1] == 26 or not _NEW_RULE.search(q) or not _FOLLOW.search(q):
        return
    talk = ' '.join(map(str, said))
    if _OTHERS.search(talk) or re.search(r'편입|전과|재입학', talk) or re.search(r'계산|몇\s*학점|얼마', q):
        return
    if sel.get('route') not in ACADEMIC or sel.get('질문 대상') is not None:
        return
    rules = [i for i in ('RU.APPLY_CURRENT', 'RU.APPLY_CHOICE') if i in kg.nodes]
    own_year = 2000 + years[-1]
    if not rules or own_year > 2025:
        return
    slots, quotes = sel.setdefault('slots', {}), sel.setdefault('slot_quotes', {})
    if slots.get('admission_year') == 2026:
        for column in ('admission_year', 'student_type', 'curriculum_year'):
            slots.pop(column, None)
        quotes.pop('admission_year', None)
    sel.update(
        route='LOOKUP',
        nodes=rules,
        courses=[],
        question_resolved='%s — 앞에서 말한 %d학번(기존 재학생)이 2026 교육과정 기준을 대신 따를 수 있는지 묻는다'
        % (q.strip(), own_year),
    )
    sel.pop('cypher', None)
    sel['따를 기준으로 읽은 26'] = own_year


# ---------------- 고르기의 풀이를 바로잡은 뒤 ----------------
@base_only()
def after(kg, sel, q, said, answers, notice):
    """이수 내역이 없는 대화의 질문을 차례로 바로잡는다. notice는 other_major_types.notice."""
    q = str(q or '')
    if _is_thanks(sel, q):
        _greet_back(sel)
        return
    _add_other_department_rule(kg, sel, q)
    _move_other_department_credit(kg, sel, q)
    _add_old_course_rule(kg, sel, q)
    _continue_other_student(kg, sel, q, said, answers, notice)


_THANK = re.compile(r'감사\s*(?:합니다|해요|해용|함다|드려요|드립니다|드려용|요|용|염)?|고마\S*|고맙\S*|ㄱㅅ|땡큐|ㄳ')
_THANK_REST = re.compile(
    r'네|넵|넹|아하|아|오|와|음|정말|진짜|너무|많이|크게|큰|덕분에|답변|친절\S*|도움\S*|되었\S*|됐\S*|잘|알겠\S*|알았\S*|이해\S*|궁금\S*|해결\S*|다|이제|알려\S*|주셔서|주셔|자세히|설명|좋은\s*하루\S*|수고\S*|하세요|보내세요|[~!.,ㅎㅋㅠㅜ^♡♥\s]'
)


def _is_thanks(sel, q):
    """'네 감사합니다 ㅎㅎ'처럼 고맙다는 말뿐인가."""
    return bool(
        _THANK.search(q)
        and not re.search(r'[?？]|그런데|근데|그럼', q)
        and not _THANK_REST.sub('', _THANK.sub('', q)).strip()
        and sel.get('route') in ACADEMIC
    )


def _greet_back(sel):
    """고른 것과 조건을 모두 비우고 인사로 답하게 한다."""
    sel['route_from'] = sel['route']
    sel.update(
        route='SERVICE',
        nodes=[],
        courses=[],
        slots={},
        slot_quotes={},
        student_condition_records=[],
        question_resolved='도움을 받아 고맙다는 인사이고 묻는 것은 없다. "도움이 되었다니 다행이에요"처럼 학생에게 직접 건네는 말로 짧게 답한다',
    )
    for column in list(sel):
        if column in ('cypher', 'active_student_condition') or column.startswith('confirmed'):
            sel.pop(column, None)


_AWAY = re.compile(r'타\s*(?:학)?과|다른\s*(?:학)?과|남의\s*(?:학)?과')


def _add_other_department_rule(kg, sel, q):
    """'타과 전공도 9학점 들은 게 있어요' — 다른 학과 전공과목의 학점을 인정하는 규정을 근거에 더한다."""
    if sel.get('route') not in ('PERSONAL', 'LOOKUP') or sel.get('질문 대상') is not None:
        return
    if not _AWAY.search(q) or not re.search(r'전공|과목|수업', q) or not re.search(r'\d\s*학점', q):
        return
    nodes = sel.get('nodes') or []
    rules = [
        n
        for n, claims in kg.claims.items()
        if kg.applies(n) and (kg.nodes.get(n) or {}).get('kind') == '규정' and any(map(_accepts_other_major, claims))
    ]
    if rules and not set(rules) & set(nodes):
        sel['nodes'] = rules + nodes
        sel['다른 학과 전공과목의 규정'] = rules


def _accepts_other_major(claim):
    return (
        claim.get('관계') == '학점 인정'
        and claim.get('값') is True
        and re.search(r'타\s*학과\s*전공과목', str(claim.get('세부')))
    )


_AWAY_CREDIT = re.compile(
    r'(?:타|다른)\s*(?:학)?과\s*전공|(?<![가-힣])(?!컴퓨터공|컴공)[가-힣]{2,10}(?:학과|학부|과)\s*전공'
)


def _move_other_department_credit(kg, sel, q):
    """'경영학과 전공 6학점 들었는데 졸업학점에 들어가?' — 다른 학과 전공의 학점은 이 학과 전공 요건이 아니라 졸업 잔여학점과 견준다."""
    if not _AWAY_CREDIT.search(q):
        return
    rest = _AWAY_CREDIT.sub(lambda m: re.sub(r'전공$', '', m[0]) + '□', q)  # 다른 학과 전공을 가린 글
    for row in sel.get('credit_observations') or []:
        quote = _flat(row.get('quote'))
        only_there = quote in _flat(q) and quote not in _flat(rest)
        if str(row.get('requirement')).startswith('R.MAJOR') and only_there and 'R.GRAD.REMAIN' in kg.nodes:
            row['requirement'] = 'R.GRAD.REMAIN'


_LOSE = re.compile(r'버리|날아|날라|인정|없어지|없애|소용|쓸모|무효|살아|사라')


def _add_old_course_rule(kg, sel, q):
    """'옛날에 들은 MSC 과목들은 다 버리는 겁니까' — 이수 의무가 없어졌다는 조항만 골랐으면, 이미 들은 과목의 학점을 인정하는 조항을 더한다."""
    nodes = list(sel.get('nodes') or [])
    about_old = re.search(r'MSC|전문\s*교양', q, re.I) and _LOSE.search(q)
    if not about_old or not any('msc' in n.lower() for n in nodes):
        return
    for n in nodes:
        targets = {
            str(x)
            for c in kg.claims.get(n) or []
            if c.get('관계') == '교양학점으로 인정' and c.get('값') is True
            for x in c.get('대상') or []
        }
        for t in targets:
            if t in kg.nodes and t not in sel['nodes'] and '일괄 인정' in kg.nodes[t]['name']:
                sel['nodes'] = [t, *sel['nodes']]
    if len(sel['nodes']) != len(nodes):
        sel['question_resolved'] = '%s — 이미 이수한 MSC·전문교양 과목의 학점이 인정되는지 묻는다' % q.strip()


def _continue_other_student(kg, sel, q, said, answers, notice):
    """'기계공학과 학생인데요 컴공 부전공하려면 …?' 뒤의 '총 몇 학점 듣는지도 궁금해요' — 앞에서 말한 다른 학과 학생의 요건을 이어 묻는 것이면 범위 밖으로 안내한다."""
    if len(said) < 2 or sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE') or len(_flat(q)) > 22:
        return
    if not re.search(r'몇|뭐|무슨|어떤|얼마', q) or re.search(
        r'단일|컴공\s*(?:학생|생)|복수|부전|복전|연계|융합|저는|전\s|제가|우리|일반|원래|기본|\d', q
    ):
        return
    prior = str(said[-2])
    if not re.search(
        r'(?:학과|학부|공학|과)\s*(?:학생|재학|다니|소속|생)\S{0,6}(?:인데|이고|이에요|예요|입니다|이야|인|는데|고\s)',
        prior,
    ) or re.search(r'컴(?:퓨터공학과|공)\s*(?:학생|재학|다니|소속|생)', prior):
        return
    # 앞 질문이 범위 밖이었는가: 앞 질문만 따로 넣어 보거나, 앞 답이 단일전공만 다룬다고 안내했거나
    trial = {
        'slots': copy.deepcopy(sel.get('slots') or {}),
        'question_resolved': prior,
        'route': 'LOOKUP',
        'nodes': [],
        'courses': [],
    }
    notice(kg, trial, prior)
    if trial['route'] != 'OUT_OF_SCOPE' and not re.search(
        r'단일전공[^.]{0,40}(?:만|범위)[^.]{0,90}(?:않|없)', str((answers or [''])[-1])
    ):
        return
    sel['other_type'] = {
        '전공유형': [],
        '다른 학과': True,
        **(trial.get('other_type') or {}),
        '원래 처리': sel['route'],
        '앞 질문에서': True,
    }
    sel.update(
        route='OUT_OF_SCOPE',
        nodes=[],
        courses=[],
        question_resolved='앞에서 말한 다른 학과 학생("%s")에게 요구되는 것을 이어 묻는다: %s'
        % (prior.strip(), q.strip()),
    )
    sel.pop('cypher', None)
