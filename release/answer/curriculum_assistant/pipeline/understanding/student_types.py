"""편입생·전과생·재입학생을 말했는지 가리고, 그에 따라 학생 유형 칸을 바로잡는다.

이 학생들은 입학연도의 교육과정을 따르지 않으므로, 적용 교육과정을 정하기 전에 본다(confirmation과 stages/understand가 부른다).
유형 이름과 다른 부름말은 그래프의 학생 유형 노드에서 온다."""

import re

NOT_ADMISSION_NAMES = ('편입생', '전과생', '재입학생')  # 입학연도의 교육과정이 아닌 학생(그래프의 학생 유형 이름)


def squeeze(text):
    """빈칸을 모두 뗀 글."""
    return ''.join(str(text or '').split())


# ---------------- 유형을 말했는가 ----------------
_NEG_TAIL = (
    r'(?:은|는|이|가|도|을|를)?(?:같은(?:건|거|것)(?:은|도)?|(?:해|한|했던|해본)?본?적(?:은|이|도)?|경험(?:은|이|도)?|이력(?:은|이|도)?|사실(?:은|이|도)?)?'
    r'(?:전혀|절대|따로|딱히)?(?:없|아니|아님|안했|안함|안한|안해|않)'
)


def type_nodes(kg):
    """편입생·전과생·재입학생 노드들."""
    return [n for n in kg.concepts if n['kind'] == '학생 유형' and n['name'] in NOT_ADMISSION_NAMES]


def words_of(node):
    """그 유형을 부르는 말들: 이름, '생'을 뗀 말(편입·전과·재입학), 다른 부름말."""
    names = [node['name'], node['name'][:-1]] + list(node.get('attrs', {}).get('aliases') or [])
    return [w for w in names if w]


def affirmed(word, text, words):
    """빈칸 뗀 글에 word가 '그 학생이다'라는 뜻으로 나왔는가. words는 함께 볼 유형 낱말 전부.
    '전과 같은 건 없어'·'편입도 전과도 아니야'·'재입학은 안 했어'처럼 부정한 말은 빼고, '전과목'은 전과로 보지 않는다."""
    others = '|'.join(sorted({re.escape(squeeze(w)) for w in words if w}, key=len, reverse=True))
    joined = r'생?(?:(?:이나|나|·|,|/|이랑|랑|과|와|및|도)(?:%s)생?)*' % others
    for m in re.finditer(re.escape(word), text):
        rest = text[m.end() :]
        if word == '전과' and rest.startswith('목'):
            continue
        if not re.match(joined + _NEG_TAIL, rest):
            return True
    return False


def types_said(nodes, texts):
    """글들이 말한 유형의 항목 ID(두 글자 이상의 부름말만 본다)."""
    words = {n['id']: [w for w in words_of(n) if len(squeeze(w)) >= 2] for n in nodes}
    every = {w for ws in words.values() for w in ws}
    return {i for i, ws in words.items() if any(affirmed(squeeze(w), t, every) for w in ws for t in texts)}


def own_turns(sel, said, utterance):
    """학생 유형을 가릴 때 볼 사용자 글(차례대로). 이번 질문이 본인 이야기면 다른 사람의 조건을 말한 턴은 빼고, 다른 사람 이야기면 모든 턴."""
    turns = list(said or []) + [str(utterance or '')]
    now = len(turns)
    records = sel.get('student_condition_records') or []
    others = [r for r in records if r.get('대상') == '타인']
    if any(now in (r.get('사용자_턴') or []) or r.get('이번 질문 대상과 조건이 일치') is True for r in others):
        return turns
    # 이번 질문과 맞는 본인 기록이 있으면 그 턴들과 이번 질문만 본다(고르기가 친구 기록을 다시 적지 않아도 친구 이야기를 한 턴이 빠진다)
    mine = _turns_of(r for r in records if r.get('대상') == '본인' and r.get('이번 질문 대상과 조건이 일치') is True)
    if mine:
        return [t for i, t in enumerate(turns, 1) if i == now or i in mine]
    theirs, rest = _turns_of(others), _turns_of(r for r in records if r.get('대상') != '타인')
    return [t for i, t in enumerate(turns, 1) if i == now or i not in theirs or i in rest]


def _turns_of(records):
    return {t for r in records for t in r.get('사용자_턴') or []}


# ---------------- 학생 유형 칸 바로잡기 ----------------
def drop_negated_type(kg, sel, utterance, said=None, cohort=None):
    """'편입도 전과도 안 했어'를 고르기가 편입생으로 적었으면 그 유형을 뺀다. 입학연도가 있으면 그 연도의 학생 유형(cohort)으로 바꾼다.
    그 유형을 부르는 말이 부정으로만 나왔을 때만이다. 뺀 기록은 sel['student_type_negated']에."""
    slots = sel.get('slots') or {}
    node = kg.nodes.get(slots.get('student_type') or '')
    if not node or node['name'] not in NOT_ADMISSION_NAMES:
        return
    every = {w for n in type_nodes(kg) for w in words_of(n)}
    mine = set(words_of(node))
    active = sel.get('active_student_condition') or {}
    quotes = [
        r.get('사용자 원문')
        for r in sel.get('student_condition_records') or []
        if r.get('이번 질문 대상과 조건이 일치') and r.get('학생 유형') == node['name']
    ]
    texts = [t for t in map(squeeze, [utterance, *quotes, active.get('사용자 원문')]) if t]
    mentioned = [w for w in mine if any(squeeze(w) in t for t in texts)]
    if not mentioned or any(affirmed(squeeze(w), t, every) for w in mine for t in texts):
        return
    year = slots.get('admission_year')
    new = cohort(kg, year) if cohort and type(year) is int else None
    if new:
        slots['student_type'] = new
    else:
        slots.pop('student_type', None)
    if active.get('학생 유형') == node['name']:
        active['학생 유형'] = kg.name(new) if new else None
    sel['student_type_negated'] = {
        '뺀 유형': node['name'],
        '바꾼 유형': kg.name(new) if new else None,
        '부정 언급': mentioned,
    }


def in_scope_type(kg, sel, utterance, said=None):
    """'친구가 컴공 편입생인데 걔도 균형 네 영역 다 돌아야 해?'처럼 범위 밖으로 골랐지만 편입생·전과생·재입학생 규정이 자료에 있으면 그 근거로 답하게 한다.
    함께 고른 항목이 모두 이 교육과정의 것이고, 그 가운데 학생이 말한 유형에 적용되는 규정이 있을 때다."""
    nodes = [n for n in sel.get('nodes') or [] if n in kg.nodes]
    if sel.get('route') != 'OUT_OF_SCOPE' or not nodes or not all(kg.applies(n) for n in nodes):
        return
    texts = [squeeze(t) for t in list(said or []) + [str(utterance or '')]]
    told = types_said(type_nodes(kg), texts)
    rules = [n for n in nodes if kg.nodes[n]['kind'] == '규정' and told & set(kg.targets(n, '적용 대상'))]
    if not rules:
        return
    sel['route'] = 'LOOKUP'
    sel['route_from'] = 'OUT_OF_SCOPE'
    sel['in_scope_type'] = [kg.name(n) for n in rules]
    not_mine(sel, utterance, next(iter(told & {t for n in rules for t in kg.targets(n, '적용 대상')})))


def not_mine(sel, utterance, student_type):
    """이번 질문의 대상이 편입생·전과생·재입학생으로 정해졌으면, 앞 턴에서 이어 온 내 입학연도와 내 조건을 뺀다."""
    slots = sel.setdefault('slots', {})
    quote = ((sel.get('slot_quotes') or {}).get('admission_year') or [{}])[0].get('quote') or ''
    if not quote or squeeze(quote) not in squeeze(utterance):
        slots.pop('admission_year', None)
        slots['student_type'] = student_type
        sel.pop('active_student_condition', None)
