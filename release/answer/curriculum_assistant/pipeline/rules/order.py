"""규칙을 부르는 차례를 정하는 곳. 규칙 자체는 이 폴더의 다른 파일에 있고, 여기에는 여러 규칙을 잇거나 한 번만 쓰는 짧은 규칙만 있다.

read_…: 고르기 모델의 결과(sel)를 읽은 뒤에 부른다. sel을 제자리에서 고친다(stages/understand.py).
note_…·write_…: 작성 모델에 보낼 글(user)을 만든 뒤에 부른다. 고친 글을 돌려주고, 고칠 것이 없으면 받은 그대로 돌려준다(stages/compose.py).

규칙의 차례에는 뜻이 있다. 앞의 규칙이 맞으면 뒤의 규칙은 보지 않으므로, 차례를 바꾸면 답이 달라진다.
함께 쓰는 이름: kg 지식그래프, sel 고르기 결과, q 이번 질문, said 학생이 한 말 전부(마지막이 이번 질문), judged 졸업요건 판정(결과, 과목 표).
"""

import re
from dataclasses import dataclass

from ..added_documents.base_curriculum import base_only, unchanged
from ..graduation import course_lists, transcript_context
from ..understanding import said_courses, short_names
from . import (
    after_answer,
    area_rules,
    carried_rules,
    cohort_rules,
    course_rules,
    credit_rules,
    english_rules,
    field_rules,
    follow_up_rules,
    older_cohort_rules,
    pace_rules,
    plan_rules,
    pointing_rules,
    record_follow_up_rules,
    requirement_rules,
    student_type_rules,
    table_rules,
    transcript_rules,
)
from .shared import (
    AS_MAJOR,
    GRADE_ASK,
    ONE_MORE,
    ORDER,
    SPORT,
    TESTS,
    USUAL_DEPT,
    about_own_record,
    add_row,
    bare,
    courses_in_order,
    flat,
    guarded,
    is_current_curriculum,
    put_first,
)

NOT_ACADEMIC = ('GUARD', 'SERVICE', 'OUT_OF_SCOPE')  # 학사 자료로 답하지 않는 경로


@dataclass
class Reading:
    """read_… 규칙들이 함께 보는 값. 규칙은 sel을 제자리에서 고치고, 뒤의 규칙을 더 보지 않아도 되면 True를 돌려준다."""

    kg: object
    sel: dict
    q: str
    said: list
    answers: list | None
    transcript: bool  # 성적표가 있는 대화인가
    state: dict | None  # 화면에서 받은 이수 내역
    route: str | None  # 이 묶음의 규칙을 부르기 전의 경로

    @property
    def before(self):
        """이번 질문 앞에 학생이 한 말들."""
        return self.said[:-1]

    @property
    def previous(self):
        """바로 앞 질문. 없으면 ''."""
        return self.said[-2] if len(self.said) > 1 else ''

    @property
    def gist(self):
        """고르기가 적은 질문 풀이(앞 규칙이 고쳤으면 고친 것)."""
        return str(self.sel.get('question_resolved') or '')

    @property
    def target(self):
        """질문 대상: 본인 기록·규정·둘 다·다른 사람. 성적표가 없으면 None."""
        return self.sel.get(transcript_context.TARGET_KEY)


def _reading(kg, sel, q, said, transcript, answers=None, state=None):
    """규칙 함수들이 함께 읽을 값을 묶은 것. 지금까지의 질문(said)이 없으면 이번 질문만 있는 것으로 본다."""
    q = str(q or '')
    return Reading(kg, sel, q, [str(x) for x in said or [q]], answers, transcript, state, sel.get('route'))


def _apply_in_order(rules, reading):
    """규칙을 차례대로 부르고, True를 돌려준 규칙에서 멈춘다."""
    for rule in rules:
        if rule(reading):
            return


def _first_change(rules, kg, user, sel, said, judged):
    """규칙을 차례대로 불러 작성 입력을 처음으로 바꾼 것을 쓴다 — (작성 입력, 그 규칙). 아무도 바꾸지 않았으면 (받은 그대로, None)."""
    for rule in rules:
        new = rule(kg, user, sel, said, judged)
        if new is not user:
            return new, rule
    return user, None


def _about_me(sel):
    """질문 대상을 학생 본인의 기록으로 바꾼다."""
    sel[transcript_context.TARGET_KEY] = transcript_context.OWN
    sel['대상을 본인 기록으로'] = True


def _ask_again(sel, gist, **changes):
    """질문 풀이를 새로 적고 조회문을 지운다. 되묻거나 근거가 없다던 경로는 자료로 답하는 경로로 바꾼다."""
    sel.update(
        question_resolved=gist,
        cypher=None,
        cypher_meaning=None,
        list_courses=False,
        course_list_scope='해당없음',
        **changes
    )
    if sel.get('route') in ('CLARIFY', 'NO_EVIDENCE'):
        sel['route_from'] = sel['route']
        sel['route'] = 'LOOKUP'


# ── 고르기 앞: 말로 적은 성적 ──────────────────────────────

_GRADE_LETTERS = {'에이': 'A', '비': 'B', '씨': 'C', '디': 'D'}

_PLUS = re.compile(r'(?<![가-힣A-Za-z])(에이|비|씨|디|[ABCDabcd])\s*(쁠|뿔|플러스|플(?!러))')


def grades(q):
    """성적을 부르는 말을 원문 표기로 바꾼 질문('에이쁠 받은 과목만' → 'A+ 받은 과목만'). 긴 글이면 성적 이야기일 때만."""
    if not isinstance(q, str) or len(q) > 10 and not re.search(r'받|맞|뜬|떴|나온|나왔|과목|학점|성적|개|몇|뭐', q):
        return q
    q = re.sub(
        r'(?<![가-힣A-Za-z])(에이|비|씨|디)\s*(?:제로|영)(?![가-힣]{3})', lambda m: _GRADE_LETTERS[m[1]] + '0', q
    )
    return _PLUS.sub(lambda m: _GRADE_LETTERS.get(m[1], m[1].upper()) + '+', q)


# ── 고르기 뒤: 누구의 학번인가 ──────────────────────────────

_MY_YEAR = re.compile(r'(?<![가-힣])(?:내|제|원래|본래|본인)\s*(?:학번|기준|교육\s*과정)')

_KIN = r'(?:사촌\s*)?(?:형|누나|언니|오빠|동생|친구|선배|후배|동기|삼촌|이모|사촌)'

_YEAR = re.compile(r'(?<!\d)(?:20)?(\d\d)\s*학번')


@base_only()
@guarded(1)
def read_year_first(kg, sel, state, q, said, cohort):
    """질문이 말한 학번이 누구의 것인지 바로잡는다. state는 이 대화에서 기억해 둔 학생 본인의 조건, cohort는 학번으로 학생 유형을 정하는 함수.

    '26학번 기준으로 치면'의 26은 견줄 기준일 뿐 학생의 학번이 아니고, 짧게 이어 묻는 말은 앞 질문이 말한 학번을 이어 받는다.
    """
    if sel.get('route') in ('SERVICE', 'GUARD', 'OUT_OF_SCOPE'):
        return
    slots, own, now = sel.setdefault('slots', {}), (state or {}).get('admission_year'), kg.curriculum['연도']
    from_older_year = type(own) is int and own < now

    if (
        from_older_year
        and re.search(r'(?:20)?26\s*(?:학번|년도?|학년도)?\s*(?:교육\s*과정\s*)?(?:기준|요건|걸로|거로)', q)
        and re.search(r'모자|부족|남[았은는]|얼마|몇|충족|졸업', q)
        and not re.search(r'바꾸|바꿔|적용|선택|갈아', q)
    ):
        sel['본인은 다른 학번'] = own
    if (
        from_older_year
        and slots.get('admission_year') == now
        and (said_courses.asks_current(said) or _MY_YEAR.search(q))
        and not re.search(r'신입생|(?:나|저|제가|내가)\S{0,2}\s*(?:20)?26\s*학번', q)
    ):
        _set_year(kg, sel, cohort, own, state.get('quote') or '', '본인', state.get('quote_turn') or 1)
        sel['학번을 본인 것으로'] = own
        sel['student_condition_records'] = []
        if _MY_YEAR.search(q):
            sel['question_resolved'] = _by_my_year(q, own, said)
        return
    if from_older_year and len(said) > 1 and _MY_YEAR.search(q) and len(flat(q)) <= 16:
        sel['question_resolved'] = _by_my_year(q, own, said)
        return
    if len(said) > 1:
        _same_ask_for_cohort(kg, sel, q, str(said[-2]))
        if not own:
            _year_of_other_person(kg, sel, cohort, q, said)


def _set_year(kg, sel, cohort, year, quote, who, turn):
    """입학연도와 그 학번의 학생 유형을 학생 조건으로 적는다."""
    slots = sel['slots']
    slots.update(admission_year=year, student_type=cohort(kg, year))
    slots.pop('curriculum_year', None)
    if slots['student_type'] is None:
        slots.pop('student_type')
    sel.setdefault('slot_quotes', {})['admission_year'] = [
        {'name': 'admission_year', 'value': year, 'quote': quote, '출처': '대화 상태'}
    ]
    sel['active_student_condition'] = {
        '대상': who,
        '조건 성격': '진술',
        '학생 유형': kg.name(slots['student_type']) if slots.get('student_type') else None,
        '입학연도': year,
        '사용자 원문': quote,
        '사용자 턴': [turn],
    }


def _by_my_year(q, own, said):
    """'내 학번걸로 하면'의 질문 풀이."""
    return '%s — 내 학번(%d학번)에 적용되는 기준으로 앞 질문(%s)에 답해 달라는 말이다' % (
        q.strip(),
        own,
        str(said[-2]).strip() if len(said) > 1 else '',
    )


def _same_ask_for_cohort(kg, sel, q, previous):
    """'(동생 21학번, 전공선택은?) 그럼 26학번은?' — 바로 앞에서 물은 요건을 그 학번에 대해 묻는 것으로 적는다."""
    if not re.fullmatch(r'(?:그럼|그러면|그리고|아)?(?:20)?\d\d학번은\S{0,3}', flat(q)):
        return
    kind = next(
        (
            kind
            for kind, words in (
                ('전공필수', r'전공\s*필수|전필'),
                ('전공선택', r'전공\s*선택|전선'),
                ('교양', r'(?<!기초)(?<!균형)(?<!확대)교양'),
                ('전공', r'전공'),
            )
            if re.search(words, previous)
        ),
        None,
    )
    table = requirement_rules.requirement_table(kg)
    node = kind and (table.get(kind) or table.get(kind + ' 학점'))
    if node and len(flat(previous)) <= 16 and kind not in flat(str(sel.get('question_resolved') or '')):
        sel['question_resolved'] = (
            '%s — 앞 질문(%s)과 같은 것, 곧 %s을 몇 학점 이수해야 하는지 이 학번에 대해 묻는다'
            % (q.strip(), previous.strip(), kind)
        )
        sel['nodes'] = [node] + [n for n in sel.get('nodes') or [] if n not in table.values()]


def _year_of_other_person(kg, sel, cohort, q, said):
    """'(친구가 19학번인데 …) 교양은 몇 학점 들어야 돼?' — 앞 질문이 말한 다른 사람의 학번을 짧은 질문이 이어 받는다."""
    if (
        sel['slots'].get('admission_year') is not None
        or len(flat(q)) > 24
        or _YEAR.search(q)
        or re.search(
            r'신입|(?<![가-힣])(?:나|저|난|전|내|제|우리|저희)(?:는|은|도|가|한테)?(?![가-힣])|26|요즘|지금|단일', q
        )
        or not re.search(r'몇\s*학점|들어야|이수해야|필수|채워야|면제|해야', q)
    ):
        return
    previous = str(said[-2])
    years = set(_YEAR.findall(previous))
    if len(years) != 1 or not re.search(_KIN, previous):
        return
    year = int(next(iter(years)))
    year += 2000 if year < 50 else 1900
    if year < kg.curriculum['연도']:
        _set_year(kg, sel, cohort, year, _YEAR.search(previous)[0], '타인', len(said) - 1)
        sel['앞 질문의 학번을 이음'] = year
        sel['question_resolved'] = '%s — 앞 질문에서 말한 %d학번 학생에게 적용되는 기준을 묻는다' % (q.strip(), year)


# ── 고르기 뒤: 무엇을 물었는가 ──────────────────────────────


@base_only()
def read_asked(kg, sel, q, said, transcript):
    """질문이 부른 요건·과목을 고르기가 빠뜨렸으면 더한다. 성적표가 있는 대화에서는 권장 이수학기만 본다."""
    q = str(q or '')
    course_rules.course_term(kg, sel, q)
    if transcript:
        return
    told = said_courses.told(kg, said, True)
    cohort_rules.as_shown(kg, sel, said)
    requirement_rules.with_total(kg, sel, q)
    said_own_courses = bool(told and told[0]) or bool(sel.get('said_credits') or sel.get('credit_observations'))
    if transcript_rules.no_record(sel, q, said_own_courses):
        return
    if follow_up_rules.not_asked(sel, q, len(said) == 1, kg.courses):
        return
    if not course_rules.short_name(kg, sel, q, said) and not requirement_rules.must_take(kg, sel, q):
        requirement_rules.both_named(kg, sel, q)
    cohort_rules.own_clauses(kg, sel, q)


# '복수전공 붙었는데'처럼 그 전공유형을 이미 하고 있다는 말
_IN_TYPE = r'\s*(?:을|를|에|도)?\s*(?:이번에|올해|지금|현재|막|새로)?\s*(?:붙었|합격(?:했|해|하)|승인\s*(?:됐|났|받)|됐는데|됐어|되었|신청했|하고\s*있|하는\s*중|중인데|중이|시작했|이수\s*중)'

_COUNTS = re.compile(r'학점|요건|졸업|인정|산입|필수|들어야|채워|이수해야')


@base_only()
def read_courses_said(kg, sel, q, said, transcript):
    """질문의 낱말로 분명한 것을 고르기가 좁게 읽었거나 놓쳤으면 고친다."""
    requirement_rules.list_kind(kg, sel, str(q or ''), transcript)
    _apply_in_order(
        (_both_major_kinds, _term_by_its_mark, _already_in_other_type, _nothing_asked),
        _reading(kg, sel, q, said, transcript),
    )


def _both_major_kinds(r):
    """'4학년 1학기 과목 중에 안 들은 거 전필도 같이' — 전공필수만으로 좁힌 조회를 전공 전체로 넓힌다."""
    cypher = str(r.sel.get('cypher') or '')
    if (
        not r.transcript
        or not course_lists._KIND_TOO.search(r.q)
        or re.search(r'만(?![가-힣])', r.q)
        or '편성학' not in cypher
        or len(re.findall(r"이수구분\s*=\s*'전공(?:필수|선택)'", cypher)) != 1
    ):
        return
    r.sel['cypher'] = re.sub(r"(\w+)\.이수구분\s*=\s*'전공(?:필수|선택)'", r"\1.구분 = '전공'", cypher)
    r.sel['question_resolved'] = re.sub(
        r'전공\s*(?:필수|선택)\s*과목', '전공 과목(전공필수와 전공선택 모두)', r.gist, count=1
    )
    r.sel['nodes'] = [n for n in ('A.MAJOR.REQ', 'A.MAJOR.ELECT') if n in r.kg.nodes]
    for asked in r.sel.get('물은 것') or []:
        if re.fullmatch(r'전필|전선|전공\s*필수|전공\s*선택', str(asked.get('과목 언급') or '')):
            asked['과목 언급'] = None


def _term_by_its_mark(r):
    """'개설학기에 이룸이라고 써있는 과목' — 편성표 개설학기 칸에 적힌 글자를 말했으면 그 과목들을 찾게 한다."""
    if r.transcript or r.sel.get('route') not in ('NO_EVIDENCE', 'CLARIFY', 'LOOKUP') or r.sel.get('courses'):
        return
    for mark in course_rules.odd_terms(r.kg):
        if mark in flat(r.q) or mark in flat(r.gist):
            r.sel['개설학기 칸의 글자'] = mark
            r.sel['route'] = 'LOOKUP'
            r.sel.update(cypher=None, cypher_meaning=None, list_courses=False, course_list_scope='해당없음')


def _already_in_other_type(r):
    """'복수전공 붙었는데 전공 몇 학점 채워야 돼?' — 이미 다른 전공유형을 하는 학생이면, 단일전공 요건 대신 그 전공유형 항목을 고른다."""
    if (
        r.transcript
        or r.sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE')
        or not _COUNTS.search(r.q)
        or re.search(
            r'친구|선배|후배|동기|동생|언니|오빠|누나|(?<![가-힣])형|떨어|포기|취소|그만|철회|안\s*(?:하|할)|하면|한다면',
            r.q,
        )
    ):
        return
    for m in re.finditer(student_type_rules.type_words(r.kg), r.q):
        if not re.match(_IN_TYPE, r.q[m.end() :]):
            continue
        node = next(
            (
                i
                for i, n in r.kg.nodes.items()
                if n['kind'] == '전공유형' and not r.kg.applies(i) and flat(m.group())[0] in n['name']
            ),
            None,
        )
        if node:
            r.sel['전공유형을 이미 하는 학생'] = m.group()
            r.sel.update(nodes=[node], courses=[], cypher=None, cypher_meaning=None)
            return


def _nothing_asked(r):
    """'성적표 볼때마다 한숨만 나온다' — 묻는 것이 없는 말이면 졸업 판정을 늘어놓지 않고 말을 받아 준다."""
    if (
        r.transcript
        and r.sel.get('route') == 'CLARIFY'
        and not any(r.sel.get(k) for k in ('nodes', 'courses', 'cypher'))
        and re.search(r'질문(?:이|은|을)?\s*(?:\S+\s+)?(?:없|아니|아님|하지\s*않)|감정', r.gist)
        and not re.search(r'[?？]|졸업|학점|뭐|무엇|몇|언제|어디|어떻|왜|알려|보여|봐\s*줘|해\s*줘', r.q)
    ):
        r.sel['route_from'] = 'CLARIFY'
        r.sel.update(route='SERVICE', **{'질문 대상': '규정'})
        r.sel['묻는 것이 없는 말'] = True


# ── 고르기 뒤: 앞 대화에 이어 묻는 말 ──────────────────────────────

_THIS = re.compile(r'^\s*(?:그럼|그러면|근데)?\s*(?:이거|그거|이건|그건|이\s*과목|그\s*과목|얘|걔)')

_AMONG = re.compile(r'(?:그|이|저)\s*중(?:에|에서|에선)?|거기(?:서|에서)')

_ABILITY = re.compile(r'전공\s*능력|전공\s*기초\s*능력|주체적\s*창의력|팀워크\s*능력|문제\s*해결\s*능력|연구\s*능력')

_MOST = re.compile(
    r'^\s*(?:그럼|그러면|근데)?\s*(?:(?:그|이)\s*중(?:에|에서)?\s*)?(?:제일|젤|가장|최고로)\s*(학점|과목)?\S{0,3}\s*(많|적|큰|작)\S{0,2}\s*(?:건|거|것|게|능력)?\s*(?:은|는|이)?\s*(?:뭐|무엇|어느|어디)?\S{0,5}\s*[?？~.]*\s*$'
)

_LEFT = re.compile(r'남[았은는아]|부족|모자|더\s*(?:들어야|채워야|이수)')

_AS_KIND = re.compile(
    r'(전공\s*선택|전선|전공|교양|자유\s*선택|자선)\s*(?:과목\s*)?(?:으로|로)\s*(?:만\s*)?(?:들어도|들으면|채워도|채우면|채울\s*수|들을\s*수|때워도|해도|이수해도|이수하면)'
)

_IS_COUNTED = re.compile(r'인정\s*(?:되|돼|받|해\s*주|하)')


@base_only()
def read_linked(kg, sel, q, said, state, transcript):
    """줄임말과 앞 대화로 정해지는 대상을 풀이에 적는다: 자유선택, 앞에서 말한 과목의 전공능력, 남은 학점을 채울 방법."""
    if sel.get('route') in NOT_ACADEMIC:
        return
    _apply_in_order(
        (
            _free_elective_by_nickname,
            _what_fills_free_elective,
            _ability_of_that_course,
            _which_ability,
            _top_ability,
            _my_course_counted,
            _fill_what_is_left,
        ),
        _reading(kg, sel, q, said, transcript, state=state),
    )


def _free_nodes(kg):
    """자유선택 규정과 졸업 잔여학점 요건의 항목."""
    return [i for i in ('RU.FREE_ELECTIVE', 'R.GRAD.REMAIN') if i in kg.nodes]


def _free_elective_by_nickname(r):
    """'자선 하나도 안 듣고 졸업할 수 있나' — 자선은 자유선택의 줄임말이다."""
    if (
        re.search(r'(?<![가-힣])자선(?=\s|$|[?？.,!]|은|는|이|도|만|을|를|으로|로|과목|학점|하나)', r.q)
        and not courses_in_order(r.kg, r.q)
        and _free_nodes(r.kg)
        and '교양' not in r.q
        and not re.search(r'자유선택|잔여', flat(r.gist))
        and r.sel.get('route') in ('LOOKUP', 'CLARIFY', 'NO_EVIDENCE')
    ):
        asked = re.sub(r'(?<![가-힣])자선', '자유선택', r.q).strip()
        _ask_again(r.sel, '%s — 자유선택에 대해 묻는다' % asked, nodes=_free_nodes(r.kg), courses=[])
        r.sel['자선을 자유선택으로'] = True
        return True


def _what_fills_free_elective(r):
    """'자유선택은 뭘로 채워?' — 자유선택 규정을 고르지 않았으면 더한다."""
    free = _free_nodes(r.kg)
    if (
        not r.transcript
        and re.search(
            r'(?:자유\s*선택|(?<![가-힣])자선|졸업\s*잔여)[^?.!]{0,16}(?:뭘로|뭐로|무엇으로|무얼로|어떤\s*(?:걸로|과목))',
            r.q,
        )
        and r.sel.get('route') == 'LOOKUP'
        and free
        and free[0] not in (r.sel.get('nodes') or [])
        and not courses_in_order(r.kg, r.q)
    ):
        r.sel['nodes'] = [free[0], *(r.sel.get('nodes') or [])]


def _follows_rule_question(r):
    """앞 질문이 있고, 본인 기록이 아니라 자료를 묻는 말인가."""
    return (
        r.before and r.sel.get('route') in ('LOOKUP', 'CLARIFY', 'NO_EVIDENCE') and r.target != transcript_context.OWN
    )


def _ability_of_that_course(r):
    """'(데이타베이스개론 학수번호도) 이거 전공능력은?' — 앞에서 말한 과목 하나의 전공능력을 묻는 것으로 적는다."""
    if (
        not _follows_rule_question(r)
        or not _THIS.search(r.q)
        or not re.search(r'전공\s*능력', r.q)
        or courses_in_order(r.kg, r.q)
    ):
        return
    courses = next((x for x in (courses_in_order(r.kg, t) for t in reversed(r.before[-4:])) if x), [])
    if len(courses) == 1 and course_rules.abilities(r.kg, courses[0]['attrs']['code'])[0]:
        _ask_ability(r.sel, courses[0], "앞에서 말한 과목 '%s'의 전공능력(주 전공능력·부 전공능력)이 무엇인지 묻는다")
        return True


def _which_ability(r):
    """'(전공능력이 뭐가 있죠) 졸업논문은 그중에 뭐예요' — 이름을 말한 과목의 전공능력을 묻는 것으로 적는다."""
    if not _follows_rule_question(r):
        return
    named = courses_in_order(r.kg, r.q)
    if (
        _AMONG.search(r.q)
        and len(named) == 1
        and not _ABILITY.search(r.q)
        and re.search(r'전공\s*능력', r.previous)
        and re.search(r'뭐|무엇|어떤|종류|몇\s*(?:개|가지)|알려', r.previous)
        and not re.search(r'언제|몇\s*학점|학년|학기|필수', r.q)
        and course_rules.abilities(r.kg, named[0]['attrs']['code'])[0]
    ):
        _ask_ability(r.sel, named[0], "앞에서 말한 전공능력 5가지 가운데 과목 '%s'의 전공능력이 무엇인지 묻는다")
        return True


def _ask_ability(sel, course, gist):
    """이 과목의 전공능력을 묻는 질문으로 바꾼다."""
    code = course['attrs']['code']
    sel['과목의 전공능력'] = code
    _ask_again(sel, gist % course['name'], nodes=[], courses=[code])


def _top_ability(r):
    """'(전공기초능력 과목 몇개? 연구능력은?) 제일 학점 많은 건' — 전공능력 다섯 가지를 견주는 질문으로 적는다."""
    m = _MOST.match(r.q)
    if (
        not _follows_rule_question(r)
        or not m
        or courses_in_order(r.kg, r.q)
        or not _ABILITY.search(r.previous)
        or 'I.COMPETENCY_COURSES' not in r.kg.nodes
        or not re.search(r'몇|학점|과목|개수', ' '.join(r.before[-3:]))
    ):
        return
    by_count = m[1] == '과목' or not m[1] and not re.search(r'학점', ' '.join(r.before[-2:]))
    way = '적' if m[2] in ('적', '작') else '많'
    r.sel['전공능력 가운데'] = ('과목' if by_count else '학점', way)
    _ask_again(
        r.sel,
        '전공능력 5가지 가운데 과목의 %s가 가장 %s은 전공능력이 무엇인지 묻는다'
        % ('수' if by_count else '학점 합계', way),
        nodes=['I.COMPETENCY_COURSES'],
        courses=[],
    )
    return True


def _my_course_counted(r):
    """'1학년 때 들은 인공지능 입문, 컴공도 인정되는 과목 맞나요?' — 이수 내역의 그 과목이 내 졸업 요건에 들어가는지 묻는 것으로 적는다."""
    if not r.transcript or not _IS_COUNTED.search(r.q) or '전공' in r.q or not re.search(r'과목|거|건|맞', r.q):
        return
    mentions = [m.get('언급') if isinstance(m, dict) else m for m in r.sel.get('mentions') or []]
    called = [name for name in mentions if name and flat(name) in flat(r.q)]
    row = next((x for x in (transcript_rules.taken(r.kg, r.state, name) for name in called) if x), None)
    if not row or not row.get('학수번호'):
        return
    code = row['학수번호']
    # 고르기가 이름이 비슷한 다른 과목(전공선택 '인공지능')으로 읽었어도 이수 내역의 그 과목으로 바꾼다
    if (r.sel.get('courses') or []) == [code] and not re.search(r'전공\s*(?:학점|과목|으로)', r.gist):
        return
    r.sel['인정되는지 물은 과목'] = dict(row)
    _ask_again(
        r.sel,
        "이수 내역의 과목 '%s'이 내 졸업 요건에 인정되는 과목인지, 어느 구분에 들어가는지 묻는다" % row['과목명'],
        nodes=[],
        courses=[code] if code in r.kg.courses else [],
    )
    _about_me(r.sel)
    return True


def _fill_what_is_left(r):
    """'(졸업까지 몇 학점 남았어?) 그거 전공으로 들어도 돼?' — 남은 학점을 그 구분의 과목으로 채워도 되는지 묻는 것으로 적는다."""
    m = _AS_KIND.search(r.q)
    if (
        r.transcript
        and m
        and r.before
        and not courses_in_order(r.kg, r.q)
        and not re.search(r'\d', r.q)
        and len(flat(r.q)) <= 22
        and any(_LEFT.search(t) and re.search(r'졸업|학점', t) for t in r.before[-2:])
        and r.sel.get('route') in ('CLARIFY', 'NO_EVIDENCE', 'LOOKUP')
        and not r.sel.get('courses')
    ):
        kind = '교양' if '교양' in m[1] else '자유선택' if '자' in m[1] else '전공'
        r.sel['남은 학점을 이것으로'] = kind
        _ask_again(r.sel, '졸업까지 남은 학점을 %s 과목으로 채워도 되는지 묻는다' % kind, nodes=[], courses=[])
        _about_me(r.sel)
        return True


# ── 고르기 뒤: 앞 질문의 전제, 내가 들은 것 ──────────────────────────────

_TOOK = re.compile(r'(?:들은|들었던|이수한|수강한|딴)\s*(?:거|것|건|게|과목|수업|리스트|목록|애들)')

_ROADMAP = re.compile(r'이수\s*체계도|로드맵')

_ABILITIES = ('전공기초', '주체적창의력', '팀워크', '문제해결', '연구')

_OTHER_ROLE = re.compile(r'(?:부|복수|연계|융합|이중|다)\s*전공|복전|부전(?!공)')

# 다른 전공유형·다른 학과 학생의 이야기가 아니게 되는 말
_BACK_HOME = re.compile(
    r'단일|일반\s*학생|안\s*(?:하|할)|아니(?:면|라)|말고|그만|취소|포기|컴공(?:생|\s*학생)(?:은|이)|컴공(?:에서|에선|은|이)|우리'
)


@base_only()
@guarded(1)
def read_plans(kg, sel, q, said, answers, transcript):
    """앞 질문의 전제를 잇거나 끊고, 내가 들은 과목을 묻는 말을 본인 기록의 질문으로 바로잡는다."""
    if sel.get('route') in NOT_ACADEMIC:
        return
    _apply_in_order(
        (
            _same_foreign_student,
            _one_more_course,
            _how_mine_was_filled,
            _my_courses_of_kind,
            _marked_courses_i_took,
            _drop_earlier_exclusion,
            _roadmap_column,
        ),
        _reading(kg, sel, q, said, transcript, answers=answers),
    )


def _same_foreign_student(r):
    """앞 질문이 다른 전공유형·다른 학과 학생의 이야기라 범위 밖으로 안내했고, 이번 말이 그 학생의 요건을 이어 물으면 같은 안내로 보낸다."""
    if not (
        r.before
        and r.answers
        and re.search(r'안내하지\s*않|안내할\s*수\s*없|안내\s*(?:대상|범위)', str(r.answers[-1]))
        and (
            _OTHER_ROLE.search(r.previous)
            or re.search(
                r'(?<![가-힣])(?:저는|나는|전|난|제가|나|저)\s*(?!컴)[가-힣]{1,8}(?:학?과|학부)(?:인데|이고|생|이에요|예요|임)',
                r.previous,
            )
        )
        and not _OTHER_ROLE.search(r.q)
        and not _BACK_HOME.search(r.q)
        and re.search(
            r'^\s*(?:그럼|그러면)\s*(?:졸업\s*잔여|잔여|교양|기초교양|균형교양|전공|전필|전선|자유\s*선택)\s*(?:학점)?(?:은|는)\s*요?\s*[?？]*$|필수|들어야|이수해야|채워야|필요|해야|맞나|맞아|맞죠|^\s*(?:그럼|그러면|그래서)?\s*(?:총|다\s*해서|전부|모두)?\s*몇\s*(?:학점|과목)',
            r.q,
        )
        and r.target != transcript_context.OWN
        and len(flat(r.q)) <= 30
    ):
        return
    types = [i for i, n in r.kg.nodes.items() if n['kind'] == '전공유형' and not r.kg.applies(i)]
    r.sel['other_type'] = {
        '원래 처리': r.route,
        '전공유형': [r.kg.nodes[i]['name'] for i in types[:1]],
        '앞 질문에서 이음': True,
    }
    r.sel['route'] = 'OUT_OF_SCOPE'
    r.sel['question_resolved'] = '%s — 앞 질문에서 말한 학생(%s)에게 필요한 것인지 이어서 묻는다' % (
        r.q.strip(),
        r.previous.strip(),
    )
    return True


def _one_more_course(r):
    """'교양 하나만 더 들어도 되나?' — 본인의 졸업요건과 견주면 답할 수 있으므로 되묻지 않는다."""
    if (
        r.transcript
        and r.route == 'CLARIFY'
        and not any(r.sel.get(k) for k in ('nodes', 'courses', 'cypher'))
        and about_own_record(r.sel)
        and ONE_MORE.search(r.q)
        and not courses_in_order(r.kg, r.q)
    ):
        r.sel['route'] = 'LOOKUP'
        r.sel['nodes'] = ['R.GRAD.TOTAL']


def _how_mine_was_filled(r):
    """'졸업 잔여학점 18은 저 어떻게 채워진 거예요?' — 규정이 아니라 본인 기록을 물은 말이다."""
    if (
        r.transcript
        and r.target == '규정'
        and r.route == 'LOOKUP'
        and re.search(
            r'(?<![가-힣])(?:저|나|내|제|난|전|저는|나는|제가|내가)(?![가-힣])[^?.!]{0,14}(?:채워진|채웠|채운|찬\s*거|찼)',
            r.q,
        )
    ):
        _about_me(r.sel)


def _my_courses_of_kind(r):
    """'확대교양 들은거 리스트좀' — 그 구분으로 이수한 과목의 목록을 묻는 것으로 적는다."""
    if not (
        r.transcript
        and r.target == '규정'
        and _TOOK.search(r.q)
        and not courses_in_order(r.kg, r.q)
        and re.search(r'교양|전공|전필|전선|균교|기교|자유\s*선택|과목', r.q)
        and not re.search(r'들을|인정|친구|선배|후배|동기|다른\s*(?:과|학과)|아닌|어떻게|뜻|[1-4]\s*학년', r.q)
        and re.search(r'리스트|목록|뭐|알려|보여|뽑|정리|적어|몇', r.q)
        and r.sel.get('list_courses')
    ):
        return
    kinds = (
        ('확대교양', '확대교양'),
        ('균형교양', '균형교양'),
        ('기초교양', '기초교양'),
        ('전공필수', '전공필수'),
        ('전공선택', '전공선택'),
        ('전필', '전공필수'),
        ('전선', '전공선택'),
        ('균교', '균형교양'),
        ('기교', '기초교양'),
        ('교양', '교양'),
        ('전공', '전공'),
    )
    kind = next((kind for word, kind in kinds if word in flat(r.q)), None)
    if not kind:
        return
    item = kind if kind == '확대교양' else kind + ' 학점'
    _about_me(r.sel)
    r.sel['물은 것'] = [{'연산': '과목 목록', '항목': item, '과목 언급': None, '가정': None}]
    r.sel['들은 과목 목록'] = kind
    r.sel.update(
        question_resolved='이수 내역에서 %s으로 이수한 과목의 목록을 알려 달라는 질문이다' % kind,
        list_courses=False,
        course_list_scope='해당없음',
        cypher=None,
        cypher_meaning=None,
    )
    return True


def _marked_courses_i_took(r):
    """'※ 붙은 과목 중 나 들은 거' — 편성표에서 ※ 표시가 붙은 과목을 조회하게 한다."""
    if (
        r.transcript
        and '※' in r.q
        and r.target in (transcript_context.OWN, transcript_context.BOTH)
        and not r.sel.get('cypher')
        and not courses_in_order(r.kg, r.q)
        and re.search(r'들은|들었|이수|안\s*들', r.q)
    ):
        r.sel.update(
            cypher="MATCH (c:과목) WHERE '※' IN c.표시 RETURN c",
            cypher_meaning='전공 편성표에 ※ 표시가 붙은 과목',
            list_courses=True,
            course_list_scope='일부',
        )
        r.sel['표시된 과목 조회'] = True


def _drop_earlier_exclusion(r):
    """'2학기껀?'의 풀이에 남은 앞 질문의 조건('…을 제외한')을, 뺀다던 과목이 그 학기에 열리지 않으면 지운다."""
    read = r.gist
    m = re.search(r'\s*([가-힣A-Za-z0-9Ⅰ-Ⅻ]{2,20})(?:을|를)\s*(?:제외한|뺀)(?:\s*나머지(?:를)?)?', read)
    term = re.search(r'([12])\s*학기', r.q)
    excluded = next((c for c in r.kg.courses.values() if m and c['name'] == m[1]), None)
    if (
        excluded
        and term
        and m[1] not in flat(r.q)
        and term[1] not in re.findall(r'\d', str(excluded['attrs'].get('term')))
    ):
        r.sel['question_resolved'] = read[: m.start()] + read[m.end() :]


def _roadmap_column(r):
    """이수체계도(15쪽 로드맵)의 전공능력 열을 물었는데 편성표의 주·부 전공능력으로 조회했으면, 로드맵의 칸으로 바꾼다."""
    cypher = str(r.sel.get('cypher') or '')
    on_roadmap = _ROADMAP.search(r.q) or (
        _ROADMAP.search(r.gist) and r.before and len(flat(r.q)) <= 14 and _ROADMAP.search(r.previous)
    )
    if (
        '전공능력' not in cypher
        or '로드맵' in cypher
        or '편성' in cypher
        or not on_roadmap
        or re.search(r'부\s*전공능력|\[부\]|\[주\]', r.q)
    ):
        return
    named = [a for a in _ABILITIES if a in flat(r.q)] or [a for a in _ABILITIES if "'%s'" % a in cypher]
    if len(set(named)) != 1:
        return
    ability = named[0]
    r.sel['바꾼 조회'] = cypher
    r.sel.update(
        cypher=(
            "MATCH (c:과목) WHERE c.로드맵배치전공능력 = '%s능력' RETURN c" % ability
            if ability != '주체적창의력'
            else "MATCH (c:과목) WHERE c.로드맵배치전공능력 = '주체적창의력' RETURN c"
        ),
        cypher_meaning='이수체계도(15쪽 교육과정 로드맵)에서 %s 열에 배치된 전공 과목'
        % (ability + ('' if ability == '주체적창의력' else '능력')),
    )


# ── 고르기 뒤: 요건을 채울 방법, 못 들은 과목, 듣는 차례 ──────────────────────────────

_LANGUAGE_TESTS = re.compile(r'토익|토플|텝스|오픽|토스|TOEIC|TOEFL|TEPS|OPI|(?:영어|어학)\s*(?:점수|성적|시험)', re.I)


@base_only()
@guarded(1)
def read_fillings(kg, sel, q, said, answers, transcript):
    """요건을 무엇으로 채울지, 못 들었거나 F로 남은 과목, 그 과목을 듣는 차례를 묻는 말을 알아본다."""
    if sel.get('route') in NOT_ACADEMIC:
        return
    _apply_in_order(
        (
            _kind_to_fill,
            _still_failed,
            _major_not_taken,
            _asks_my_grade,
            _without_other_type,
            _english_test_exempts,
            _same_grade_other_term,
            _which_comes_first,
        ),
        _reading(kg, sel, q, said, transcript, answers=answers),
    )


def _ask_my_record(r, gist=None):
    """본인 기록으로 답하는 질문으로 바꾼다. gist를 주면 질문 풀이도 그것으로 적는다."""
    _about_me(r.sel)
    r.sel['route'] = _personal(r.route)
    r.sel.update(list_courses=False, course_list_scope='해당없음', cypher=None, cypher_meaning=None)
    if gist:
        r.sel['question_resolved'] = gist


def _personal(route):
    """되묻거나 근거가 없다던 경로면 본인 기록으로 답하는 경로."""
    return 'PERSONAL' if route in ('NO_EVIDENCE', 'CLARIFY') else route


def _kind_to_fill(r):
    """'균형교양 뭐 들으면 돼?' — 채우려는 구분을 적어 둔다. 성적표가 있으면 본인 기록도 함께 본다."""
    if not is_current_curriculum(r.kg, r.sel):
        return
    kind = transcript_rules.fill_kind(r.q, r.said, r.gist)
    if not kind:
        return
    r.sel['채울 구분'] = kind
    if r.transcript and r.target not in (transcript_context.OWN, transcript_context.BOTH):
        r.sel[transcript_context.TARGET_KEY] = transcript_context.BOTH
        r.sel['대상을 본인 기록으로'] = True
    return True


def _still_failed(r):
    """F를 받고 다시 듣지 않은 과목을 묻는 말."""
    if r.transcript and transcript_rules.lost_ask(r.q):
        _ask_my_record(r, '성적이 F인 과목 가운데 뒤에 다시 이수하지 않아 F로 남은 과목이 무엇이고 몇 개인지 묻는다')
        r.sel['nodes'] = []
        return True


def _major_not_taken(r):
    """'3학년 전공 중에 못 들은 거 뭐야' — 규정이 아니라 본인 기록을 물은 말이다."""
    if (
        r.transcript
        and r.target == '규정'
        and re.search(r'(?:못|안)\s*(?:들었|들은|듣)', r.q)
        and transcript_rules.level(r.q)
        and re.search(r'전공|전필|전선', r.q)
        and re.search(r'뭐|무엇|머|어떤|알려', r.q)
        and not re.search(r'면\s|면\?', r.q)
    ):
        _ask_my_record(r)
        return True


def _asks_my_grade(r):
    """앞에서 말한 과목의 성적을 짧게 묻거나 과목 이름을 대고 성적을 물으면 본인 기록으로 답한다."""
    follows = r.previous and GRADE_ASK.match(re.sub(r'[?？.~!]', '', flat(r.q)))
    if r.transcript and (follows or transcript_rules.grade_asked_of(r.kg, r.q)):
        r.sel[transcript_context.TARGET_KEY] = transcript_context.OWN
        r.sel['route'] = _personal(r.route)


def _without_other_type(r):
    """'(부전공을 하면 전공은 얼마나 더 들어야 하나요?) 안 하고 그냥 지금대로면요?' — 앞에서 물은 것을 단일전공 그대로일 때로 답하게 한다."""
    if (
        not r.transcript
        or not _OTHER_ROLE.search(r.previous)
        or not re.search(r'안\s*(?:하|할)|말고|그냥|지금대로|이대로|원래대로', r.q)
        or len(flat(r.q)) > 20
        or not re.search(r'얼마나|몇|뭘|뭐', r.previous)
    ):
        return
    ask = re.sub(
        r'^.*?(?:(?:부|복수|연계|융합|이중|다)\s*전공|복전|부전)\S*\s*(?:하게\s*되면|하면|한다면|할\s*경우|하려면|되면)?\s*',
        '',
        r.previous,
    )
    if not ask or not re.search(r'더|남|모자|부족|들어야', ask):
        return
    item = next(
        (
            item
            for item, words in (
                ('전공필수 학점', r'전필|전공\s*필수'),
                ('전공선택 학점', r'전선|전공\s*선택'),
                ('교양 학점', '교양'),
                ('전공 학점', '전공'),
            )
            if re.search(words, ask)
        ),
        '전체',
    )
    r.sel[transcript_context.TARGET_KEY] = transcript_context.OWN
    r.sel['route'] = 'PERSONAL'
    r.sel['물은 것'] = [{'연산': '부족한 것', '항목': item, '과목 언급': None, '가정': None}]
    r.sel['question_resolved'] = (
        '%s — 부전공·복수전공을 하지 않고 단일전공 그대로일 때, 앞에서 물은 "%s"에 답해 달라는 말이다(모자란 학점을 묻는다)'
        % (r.q.strip(), ask.strip())
    )
    return True


def _english_test_exempts(r):
    """'토익 점수 있으면 대학영어 안 들어도 돼?'·'(오픽은요?) 전 IH인데' — 영어 면제 규정을 고르지 않았으면 더한다."""
    if (
        (
            _LANGUAGE_TESTS.search(r.q)
            and re.search(r'면제|대학영어|대영|글로벌|안\s*들어도', r.q)
            or english_rules.opic_grades(r.said)
        )
        and 'RU.ENGLISH' in r.kg.nodes
        and not any(str(n).startswith(('RU.ENGLISH', 'COND.ENGLISH')) for n in r.sel.get('nodes') or [])
        and '졸업' not in r.q
    ):
        r.sel['nodes'] = ['RU.ENGLISH', *(r.sel.get('nodes') or [])]
        r.sel['route'] = 'LOOKUP'
        return True


def _same_grade_other_term(r):
    """'(3학년 1학기에 듣는 전공은?) 2학기는 필수가 뭐예요?' — 앞에서 말한 학년을 이어 그 학년 2학기의 과목을 조회한다."""
    now = re.match(r'\s*(?:그럼|그러면|그리고)?\s*([12])\s*학기\S{0,3}\s', r.q + ' ')
    earlier = re.search(r'([1-4])\s*학년\s*([12])\s*학기', r.previous)
    if not (
        now
        and earlier
        and '학년' not in r.q
        and re.search(r'전공|전필|전선|과목', r.previous)
        and '교양' not in r.q + r.previous
        and not re.search(r'학점|들었|들은|내가|제가', r.q + r.previous)
        and re.search(r'뭐|무엇|머|어떤|알려|있|필수|선택|\S{0,3}요\s*\??\s*$', r.q)
    ):
        return
    grade, term = earlier[1], now[1]
    kind = _major_kind_in(r.q) or _major_kind_in(r.previous)
    r.sel.update(
        cypher="MATCH (c:과목) WHERE c.구분 = '전공'%s AND %s IN c.편성학년 AND '%s학기' IN c.편성학기 RETURN c"
        % (" AND c.이수구분 = '%s'" % kind if kind else '', grade, term),
        cypher_meaning='%s학년 %s학기에 편성된 %s 과목' % (grade, term, kind or '전공'),
        list_courses=True,
        course_list_scope='전체',
        question_resolved='%s학년 %s학기에 편성된 %s 과목이 무엇인지 묻고 있다.' % (grade, term, kind or '전공'),
    )
    return True


def _major_kind_in(text):
    """글이 말한 전공 구분. 말하지 않았으면 None."""
    if re.search(r'필수|전필', text):
        return '전공필수'
    if re.search(r'선택|전선', text):
        return '전공선택'
    return None


def _which_comes_first(r):
    """두 과목 가운데 무엇을 먼저 듣는지 물으면, 편성된 학년·학기를 견줄 과목 둘을 적어 둔다. 하나만 말했으면 앞 대화에서 나머지를 찾는다."""
    if not ORDER.search(r.q) or len(flat(r.q)) > 34 or re.search(r'내가|제가|나는|저는|들었|학기에\s*뭐', r.q):
        return
    ids = [_course_id(r.kg, c) for c in courses_in_order(r.kg, r.q)]
    if len(ids) == 1 and ids[0] and re.search(r'그거|그\s*과목|그것|그건|걔|보다', r.q):
        recent = flat((r.answers or [''])[-1]) + ' ' + flat(r.previous)
        others = _courses_in(r.kg, recent, shortest=3, without=ids[0])
        if len(others) == 1:
            ids += others
    if len(ids) == 2 and all(ids) and all(_has_one_term(r.kg.courses[i]) for i in ids):
        r.sel['여는 때를 견줄 과목'] = ids
        r.sel['route'] = 'LOOKUP'


def _course_id(kg, course):
    """kg.courses에서 이 과목의 키."""
    name = course if isinstance(course, str) else course.get('id')
    return next((i for i, c in kg.courses.items() if i == name or c['id'] == name or c['name'] == name), None)


def _has_one_term(course):
    """편성 학년과 학기가 하나로 정해진 과목인가."""
    return re.fullmatch(r'[1-4]', str(course['attrs'].get('year'))) and re.fullmatch(
        r'[12]', str(course['attrs'].get('term'))
    )


def _courses_in(kg, squeezed, shortest, without=None):
    """빈칸을 뺀 글에 이름이 나온 과목들의 키. 더 긴 과목 이름의 일부일 뿐인 것은 뺀다. shortest는 세는 이름의 가장 짧은 길이."""
    found = [
        i
        for i, c in kg.courses.items()
        if len(flat(c['name'])) >= shortest and flat(c['name']) in squeezed and i != without
    ]
    names = {i: flat(kg.courses[i]['name']) for i in found}
    return [i for i in found if not any(j != i and names[i] in names[j] for j in found)]


# ── 고르기 뒤: 짧은 말, 과목 고르기 ──────────────────────────────

_TERM = re.compile(r'([12])\s*학기(?:에)?\s*(?:만|에만)?')

# 실기가 있는 과목을 찾는 말
_CODING = re.compile(
    r'(?:코딩|실습|실기|프로그래밍)\S{0,3}\s*(?:을|를|이|가)?\s*(?:많이|많은|위주|중심|하는|있는|비중)'
)


@base_only()
@guarded(1)
def read_short(kg, sel, q, said, answers, transcript):
    """짧게 이어 묻는 말의 대상을 앞 대화에서 찾고, 어떤 성격의 과목(쉬운 과목·체육·실기)을 찾는 말을 알아본다."""
    if sel.get('route') in ('GUARD', 'SERVICE') or (kg.curriculum or {}).get('학과') != USUAL_DEPT:
        return
    _apply_in_order(
        (
            _ai_course_clear,
            _only_thanks,
            _only_wants_to_ask,
            _still_other_type,
            _gave_up_other_type,
            _course_of_other_department,
            _outside_scope,
            _easy_courses,
            _sport_courses,
            _practice_courses,
            _next_course_by_nickname,
            _of_that_grade,
            _of_that_term,
        ),
        _reading(kg, sel, q, said, transcript, answers=answers),
    )


def _ai_course_clear(r):
    """AI융합기초를 짧게 물은 말이면 되묻지 않고 자료로 답한다."""
    if r.sel.get('route') == 'CLARIFY' and area_rules.ai_short(r.said):
        r.sel['route'] = 'LOOKUP'


_THANKS = re.compile(r'감사\s*(?:합니다|해요|드려요|드립니다|함다|요)?|고마\S*|고맙\S*|땡큐|ㄱㅅ|ㄳ')

_DECLARED = re.compile(r'(?:겠다|겠네|겠어요|겠네요|야지|구나|군요|네|네요|했다|됐다|대박|헐|굿|와|오)[ㅋㅎ~!.\s]*')


def _only_thanks(r):
    """'헐 바로 알려줘야겠다 고마워요!!' — 묻는 것 없이 고맙다고만 한 말이면 앞 답을 되풀이하지 않고 인사로 받는다."""
    rest = _THANKS.sub('', r.q)
    if (
        rest == r.q
        or r.sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE', 'CLARIFY', 'PERSONAL')
        or len(flat(rest)) > 16
        or not (re.search(_DECLARED.pattern + '$', rest))
        or re.search(r'[?？\d]|근데|그런데|그럼|알려\s*(?:주|줘(?!야))|학점|졸업|성적', rest)
    ):
        return
    r.sel['route_from'] = r.sel['route']
    r.sel.update(
        route='SERVICE',
        nodes=[],
        courses=[],
        slots={},
        slot_quotes={},
        student_condition_records=[],
        question_resolved='도움을 받아 고맙다는 인사이고 묻는 것은 없다. "도움이 되었다니 다행이에요"처럼 학생에게 직접 건네는 말로 짧게 답한다',
    )
    for key in [k for k in r.sel if k in ('cypher', 'active_student_condition') or k.startswith('confirmed')]:
        r.sel.pop(key)
    return True


def _only_wants_to_ask(r):
    """'졸업 쪽 질문좀요' — 물어볼 것이 있다고만 한 말이면 무엇이 궁금한지 되묻는다."""
    m = re.fullmatch(
        r'(?:저|혹시|안녕하세요)?([가-힣]{0,8}?)(?:쪽|관련|관련해서|관련된|에대해|에대해서|에관해|에관해서)?(?:으로|에서)?(?:질문|물어볼거|물어볼것|물어볼게|궁금한거|궁금한게|궁금한점)(?:이|가)?(?:좀요|좀|좀할게요|있어요|있습니다|있는데요|있어|있음|할게요|드려도될까요|해도되나요|해도돼요|해도됨|하나만요|하나요)[?!.~]*',
        flat(r.q),
    )
    if not m or r.transcript or r.sel.get('route') in ('GUARD', 'SERVICE'):
        return
    about = m[1]
    r.sel['route_from'] = r.sel['route']
    r.sel.update(
        route='CLARIFY',
        nodes=[],
        courses=[],
        cypher=None,
        cypher_meaning=None,
        list_courses=False,
        course_list_scope='해당없음',
        question_resolved='%s물어볼 것이 있다고만 했고 아직 무엇을 묻는지 말하지 않았다. 무엇이 궁금한지 되묻는다.'
        % (about + '에 관해 ' if about else ''),
    )
    return True


# 앞 질문이 다른 전공유형 학생의 이야기인가 ('부전공 하는데', '경영학과인데 컴공 복수전공하면')
_IS_OTHER_TYPE = re.compile(
    r'(?:부|복수|연계|융합)\s*전공\s*(?:을|를)?\s*(?:하고\s*있|하는\s*중|하는데|중인데|신청했|합니다|해요)'
    r'|(?:부|복수|연계|융합)\s*전공생(?:인데|이에요|입니다)'
    r'|(?<![가-힣])(?!컴퓨터|컴공)[가-힣]{2,10}(?:학과|학부|공학과|과)\s*(?:인데|이고|이에요|예요|학생)[^?？]{0,12}(?:부|복수|연계|융합)\s*전공'
)


def _still_other_type(r):
    """'(연계전공 하고있는데 전공 총 몇 학점?) 그럼 교양은?' — 다른 전공유형 학생의 요건을 이어 물은 말이면 범위 밖으로 안내한다."""
    asked = bare(r.q)
    if not (
        r.previous
        and r.sel.get('route') != 'OUT_OF_SCOPE'
        and _IS_OTHER_TYPE.search(r.previous)
        and re.match(r'(?:그럼|그러면|그리고)?(?:기초|균형)?(?:교양|전공|전필|전선|졸업)', asked)
        and not re.search(r'단일|컴공|안\s*하|취소|포기|말고', r.q)
        and len(asked) <= 24
    ):
        return
    major_type = flat(re.search(r'(?:부|복수|연계|융합)\s*전공', r.previous)[0])
    _leave_scope(
        r.sel,
        '%s을 하는 학생에게 적용되는 %s 기준을 묻는다. 이 챗봇은 컴퓨터공학과 단일전공 기준만 안내한다'
        % (major_type, '교양' if '교양' in asked else '졸업' if '졸업' in asked else '전공'),
    )
    return True


def _leave_scope(sel, gist):
    """범위 밖 안내로 보낸다."""
    sel.update(
        route='OUT_OF_SCOPE',
        nodes=[],
        cypher=None,
        list_courses=False,
        course_list_scope='해당없음',
        question_resolved=gist,
    )


def _gave_up_other_type(r):
    """'복전 포기하면 지금까지 들은 경영 과목은 날아가나요?' — 그만두면 이미 이수한 과목이 자유선택으로 인정된다는 규정으로 답하게 한다."""
    if not (
        re.search(
            r'(?:(?:부|복수|연계|융합|이중|다)\s*전공|제\s*2\s*전공|복전|부전|교직)\S{0,3}\s*(?:\S+\s+){0,2}?(?:포기|그만|중도|취소|접)',
            r.q,
        )
        and re.search(r'과목|들은|들었|이수한|이수했|딴|날아|버리|버려|인정|옮', r.q)
        and not re.search(r'들으면|들어야|몇\s*학점', r.q)
        and 'RU.FREE_ELECTIVE' in r.kg.nodes
        and 'RU.FREE_ELECTIVE' not in (r.sel.get('nodes') or [])
    ):
        return
    r.sel.update(route='LOOKUP', nodes=['RU.FREE_ELECTIVE'], courses=[], cypher=None, list_courses=False)
    r.sel['중도 포기'] = True
    return True


def _course_of_other_department(r):
    """다른 학과의 전공과목을 들으면 어떻게 되는지 물으면 자유선택 규정으로 답하게 한다."""
    department, later = student_type_rules.other(r.said)
    if department and (not later or AS_MAJOR.match(bare(r.q))):
        r.sel.update(
            route='LOOKUP',
            nodes=['RU.FREE_ELECTIVE'] if 'RU.FREE_ELECTIVE' in r.kg.nodes else r.sel.get('nodes'),
            cypher=None,
        )
        return True


def _outside_scope(r):
    """범위 밖으로 정해진 질문이면 여기서 멈춘다."""
    return r.sel.get('route') == 'OUT_OF_SCOPE'


def _easy_courses(r):
    """'꿀교양 추천좀', '시험 없는 과목 있나' — 자료에 난이도가 없으므로 과목 목록 대신 그렇게 답할 표시를 남긴다."""
    if (
        r.sel.get('list_courses')
        and re.search(
            r'꿀\s*(?:교양|강|과목|수업)|(?:시험|과제|팀플|발표)\s*(?:이|가)?\s*(?:없|안\s*보|적)|학점\s*잘\s*(?:주|나오)|널널',
            r.q,
        )
        and re.search(r'추천|뭐|있|알려|없는\s*(?:건|거|과목)|골라', r.q)
        and r.sel.get('course_list_scope', r.sel.get('list_courses')) not in (False, None, '해당없음')
        and len(bare(r.q)) <= 24
    ):
        r.sel['쉬운 과목'] = True
        r.sel.update(route='LOOKUP', list_courses=False, course_list_scope='해당없음')
        return True


def _sport_courses(r):
    """'2학기에 들을 만한 운동 교양 뭐 있어?' — 개설 학과가 체육인 과목을 말한 학기·학점으로 골라 둔다."""
    if not (
        SPORT.search(r.q)
        and not re.search(r'학수번호|표기|교과목\s*번호|[「『"“‘\']', r.q)
        and not any(SPORT.search(c['name']) and flat(c['name']) in flat(r.q) for c in r.kg.courses.values())
        and re.search(r'교양|균교|인문예술|과목|수업', r.q)
        and re.search(r'있|뭐|무슨|어떤|알려|추천|목록|골라', r.q)
        and not re.search(r'전공|졸업|채|인정|해도|되|돼|동아리', r.q)
        and not (r.transcript and re.search(r'내가|제가|들었|들은', r.q))
    ):
        return
    term = _TERM.search(r.q)
    credits = re.search(r'([123])\s*학점\s*(?:짜리|인|과목|으로)', r.q)
    r.sel['체육 과목'] = [
        i
        for i, c in r.kg.courses.items()
        if c['attrs'].get('related_department') == '체육'
        and (not term or term[1] in _terms(c))
        and (not credits or float(c['attrs'].get('credits') or 0) == float(credits[1]))
    ]
    r.sel['route'] = 'LOOKUP'
    return True


def _practice_courses(r):
    """'코딩 많이 하는 과목 뭐 있어?' — 실기 시간이 있는 전공 과목을 말한 학기·학년으로 골라 둔다."""
    if not (
        _CODING.search(r.q)
        and re.search(r'과목|수업|강의', r.q)
        and re.search(r'추천|뭐|무슨|어떤|알려|있|목록', r.q)
        and not re.search(r'그\s*중|거기|교양|균교|현장|캡스톤|이론|시간|[「『"“]', r.q)
        and not any(flat(c['name']) in flat(r.q) for c in r.kg.courses.values() if len(c['name']) > 3)
    ):
        return
    term, grade = _TERM.search(r.q), re.search(r'([1-4])\s*학년', r.q)
    found = [
        i
        for i, c in r.kg.courses.items()
        if str(c['attrs'].get('classification')).startswith('전공')
        and course_rules.hours(c) > 0
        and (not term or term[1] in _terms(c))
        and (not grade or grade[1] == str(c['attrs'].get('year')))
    ]
    if found:
        r.sel['실기 과목'] = found
        r.sel['route'] = 'LOOKUP'
        return True


def _terms(course):
    """편성표에 적힌 개설학기들('1,2' → ['1', '2'])."""
    return str(course['attrs'].get('term')).split(',')


def _next_course_by_nickname(r):
    """'(객프 2학기에도 열리나) 오소는?' — 앞 질문과 같은 것을 줄임말로 말한 새 과목에 대해 묻는 것으로 바꾼다."""
    if not r.previous or len(bare(r.q)) > 6 or r.transcript:
        return
    suggested = short_names.more_suggestions(re.sub(r'[?？.!~]', '', r.q), r.kg, {})
    names = {re.sub(r'\s*\([^()]*\)$', '', name) for found in suggested.values() for name in found}
    if len(names) != 1:
        return
    name = next(iter(names))
    read = str(r.sel.get('question_resolved'))
    answered = [c for c in r.kg.courses.values() if c['name'] in read]
    answered = [c for c in answered if not any(c is not d and c['name'] in d['name'] for d in answered)]
    if name in read + str(r.sel.get('cypher')) or len(answered) != 1:
        return
    old, new = answered[0], next(c for c in r.kg.courses.values() if c['name'] == name)
    for key in ('question_resolved', 'cypher', 'cypher_meaning'):
        text = r.sel.get(key)
        if isinstance(text, str):
            text = text.replace(old['name'], new['name']).replace(
                str(old['attrs'].get('code')), str(new['attrs'].get('code'))
            )
        r.sel[key] = text
    r.sel['courses'] = [new['id'] if x == old['id'] else x for x in r.sel.get('courses') or []]
    r.sel['mentions'] = [new['name']]
    r.sel['줄임말을 바로잡음'] = new['name']


def _of_that_grade(r):
    """'(코딩 많이 하는 과목?) 3학년거는?' — 앞 답의 과목 목록에서 그 학년 과목만 고른다."""
    m = re.match(
        r'^(?:그럼|그러면|근데|그중에서|그중에|그중)*([1-4])학년(?:거|것|꺼|건|껀|과목)(?:은|는|만)?(?:뭐\S{0,4}|요)?$',
        bare(r.q),
    )
    if not m or not r.answers or re.search(r'학년', r.previous) or r.transcript:
        return
    listed = _courses_in(r.kg, flat(r.answers[-1]), shortest=3)
    grades_listed = {i: str(r.kg.courses[i]['attrs'].get('year')) for i in listed}
    kept = [i for i in listed if grades_listed[i] == m[1]]
    if len(listed) >= 3 and kept and len(set(grades_listed.values())) > 1:
        r.sel['앞 목록에서'] = {'조건': '%s학년 과목' % m[1], '과목': kept}
        r.sel['route'] = 'LOOKUP'
        return True


def _of_that_term(r):
    """'2학기에만 열리는건 뭐임' — 앞 답의 과목 목록에서 그 학기에 열리는 과목만 고른다."""
    m = re.match(
        r'^(?:그럼|그러면|근데|그중에서|그중에|그중|거기서|거기)*([12])학기(에만|만|에)?(?:열리는|여는|개설되는|하는|있는)(?:거|건|것|과목)\S{0,8}$',
        bare(r.q),
    )
    if not m or not r.previous or not r.answers or re.search(r'전공|교양|전필|전선|학년|영역', r.q):
        return
    listed = _courses_in(r.kg, flat(r.answers[-1]), shortest=2)
    if len(listed) < 3:
        return
    only = m[2] in ('에만', '만')
    r.sel['앞 목록에서'] = {
        '조건': '%s학기에%s 열리는 과목' % (m[1], '만' if only else ''),
        '과목': [i for i in listed if (_terms(r.kg.courses[i]) == [m[1]] if only else m[1] in _terms(r.kg.courses[i]))],
    }
    r.sel['route'] = 'LOOKUP'


# ── 고르기 뒤: 앞 답에 나온 과목, 학생의 학과 ──────────────────────────────

_MY_DEPARTMENT = re.compile(
    r'(?<![가-힣])([가-힣]{2,10}(?:학과|학부|공학과|과))\s*(?:인데|이에요|예요|입니다|이고|학생|다니|재학|에요|임)'
)


@base_only()
@guarded(1)
def read_pointed(kg, sel, q, said, answers, state, transcript):
    """뒤의 write_pointed 규칙들이 볼 것(최근 답 둘에 나온 과목, 학생의 학과)을 적어 두고, 되묻지 않아도 되는 말을 자료로 답하게 한다."""
    if sel.get('route') in ('GUARD', 'SERVICE') or (kg.curriculum or {}).get('학과') != USUAL_DEPT:
        return
    if answers:
        sel['가까운 답의 과목'] = _names_in(kg, answers[-1])
    if len(answers or []) > 1:
        sel['그 전 답의 과목'] = _names_in(kg, answers[-2])
    if transcript:
        sel['학생 학과'] = str((state.get('transcript') or {}).get('department') or '')
    _apply_in_order(
        (
            older_cohort_rules.read,
            pace_rules.read,
            _in_their_department,
            _same_student_as_before,
            carried_rules.read,
            pointing_rules.read_partly_named,
            _passed_by_nickname,
            _test_named,
        ),
        _reading(kg, sel, q, said, transcript, answers=answers, state=state),
    )


def _names_in(kg, text):
    """글에 나온 과목 이름(서른 개까지)."""
    return [c['name'] for c in courses_in_order(kg, text)][:30]


def _in_their_department(r):
    """'(기계공학과인데 균형교양 몇 학점?) 제가 컴공 전공수업 들으면 저희 과에서 뭘로 인정돼요?' — 다른 학과의 기준이므로 범위 밖으로 안내한다."""
    if (
        r.transcript
        or not re.search(r'(?:저희|우리|제|내|울)\s*(?:학)?과(?:에서|에선|는|에는|에|로|도)', r.q)
        or r.route == 'OUT_OF_SCOPE'
    ):
        return
    department = next((m[1] for m in map(_MY_DEPARTMENT.search, reversed(r.before)) if m), None)
    if department and not re.search(r'컴퓨터|컴공|친구|타과|다른', department):
        _leave_scope(
            r.sel,
            '%s 학생이 자기 학과에서 어떻게 인정받는지 묻는다. 이 챗봇은 컴퓨터공학과 단일전공 기준만 안내한다'
            % department,
        )
        return True


def _same_student_as_before(r):
    """범위 밖으로 안내한 학생의 요건을 바로 이어 물었으면 범위 밖 안내를 잇는다."""
    gist = pointing_rules.read_same_student(r)
    if gist:
        _leave_scope(r.sel, gist)
        return True


def _passed_by_nickname(r):
    """줄임말로 부른 과목 하나를 들었다고 말했으면 되묻지 않고 그 과목으로 답한다."""
    if (
        r.transcript
        and r.route in ('CLARIFY', 'NO_EVIDENCE')
        and re.search(r'통과|패스|이수|들었|땄|붙었|학점\s*받|합격', r.q)
        and len(flat(r.q)) <= 20
    ):
        courses = course_rules.courses_named_or_short(r.kg, r.q)
        if len(courses) == 1:
            r.sel['줄임말 과목'] = courses[0]['name']
            r.sel['route'] = 'LOOKUP'
            return True


def _test_named(r):
    """영어 시험 이름을 말했으면 되묻지 않고 자료로 답한다."""
    if r.route in ('CLARIFY', 'NO_EVIDENCE') and any(re.search(p, r.q, re.I) for _name, p in TESTS):
        r.sel['route'] = 'LOOKUP'


# ── 작성 입력을 만든 뒤: 늘 붙이는 설명 ──────────────────────────────


@base_only(unchanged(1))
def note_asked(kg, user, sel):
    """성적표에 없는 것, 학생의 학번에만 붙는 조항, 이름이 비슷한 요건의 차이를 덧붙인다."""
    user = transcript_rules.record_note(user, sel)
    user = cohort_rules.own_note(kg, user, sel)
    return requirement_rules.not_same(kg, user, sel)


def with_conditions(kg, note, sel):
    """근거마다 적용 조건과 자료에 없는 것을 표시한다."""
    note = cohort_rules.mark_conditions(kg, note, sel)
    if (sel or {}).get('route') in NOT_ACADEMIC:
        return note
    note = course_rules.per_row(note, sel)
    note = credit_rules.spread(kg, note, sel)
    note = table_rules.unsaid(kg, note, sel)
    note = cohort_rules.released_requirement(note, sel)
    return credit_rules.wasted(note, sel)


@base_only(unchanged(1))
def note_general(kg, user, sel, said):
    """성적표가 없는 대화: 맞는 규칙마다 계산한 값이나 설명을 더한다(하나를 고르는 것이 아니라 차례대로 모두 본다)."""
    q = str(said[-1])
    user = _printed_term_mark(kg, user, sel)
    user = course_rules.most_term(kg, user, sel, said)
    user = course_rules.term_only(user, q)
    user = student_type_rules.transfer_exemption(kg, user, said)
    user = requirement_rules.must(kg, user, sel, said)
    user = area_rules.old_area(kg, user, sel, said)
    user = area_rules.nth_area(kg, user, sel, q)
    user = area_rules.overflow(kg, user, sel, said)
    user = course_rules.sum_(kg, user, sel, q)
    return area_rules.finished(kg, user, sel, said)


def _printed_term_mark(kg, note, sel):
    """'개설학기에 이룸이라고 써있는 과목' — 그 글자가 적힌 과목을 쪽 차례로 적는다."""
    mark = sel.get('개설학기 칸의 글자')
    if not mark:
        return note
    courses = sorted(course_rules.odd_terms(kg).get(mark) or [], key=lambda c: (c['attrs'].get('page') or 0, c['name']))
    names = ', '.join('%s(%s)' % (c['name'], c['attrs'].get('code')) for c in courses)
    return put_first(
        {k: v for k, v in note.items() if k not in ('자료에서 찾지 못한 이름', '처리')},
        {
            '계산': "개설학기 칸에 '%s'이라고 적힌 과목" % mark,
            '답': '%d과목: %s' % (len(courses), names),
            '원문이 정하지 않은 것': "'%s'이 어느 때를 뜻하는지 — 원문에 풀이가 없어 실제로 언제 열리는지는 이 자료로 확인되지 않음"
            % mark,
        },
    )


@base_only(unchanged(1))
def note_own(kg, user, sel, said):
    """성적표가 있는 대화: 맞는 규칙마다 계산한 값이나 설명을 더한다."""
    q = str(said[-1])
    if sel.get('묻는 것이 없는 말'):
        return dict(
            user,
            **{
                '질문 풀이': '%s — 묻는 것은 없는 말이다. "많이 속상하시겠어요"처럼 학생에게 직접 건네는 말로 먼저 받아 주고, 성적표에서 궁금한 것이 있으면 물어보라고 한다. 챗봇이 할 수 있는 일을 늘어놓지 않고, 학생이 무엇을 표현했는지 설명하지 않는다'
                % q.strip(),
                '처리': '학생의 말을 받아 주는 짧은 말로 답한다.',
            }
        )
    user = follow_up_rules.still_if(user, said)
    user = follow_up_rules.few_of(kg, user, sel, said)
    if course_lists._KIND_TOO.search(q) and follow_up_rules.group(user) and not re.search(r'만(?![가-힣])', q):
        user = dict(user, **{'질문 풀이': '%s — 전공필수와 전공선택을 모두 알려 달라는 말이다' % q.strip()})
        sel['전필과 전선을 모두 물음'] = True
    user = course_rules.most_term(kg, user, sel, said)
    user = course_rules.sum_(kg, user, sel, q)
    return course_rules.term_only(user, q)


# ── 작성 입력을 만든 뒤: read_linked가 알아본 것의 값 ──────────────────────────────


@base_only(unchanged(1))
def write_linked(kg, user, sel, said, judged=None):
    """read_linked가 풀이에 적은 질문의 값을 계산해 넣는다."""
    said = [str(x) for x in said or ['']]
    q = said[-1]
    user = course_rules.term_kind(user, q)
    user = course_rules.ability_sum(kg, user, sel, q)
    user = area_rules.restricted(user, sel, q)
    user = _ability_of_course(kg, user, sel)
    user = _ability_with_most(kg, user, sel)
    if not judged:
        return credit_rules.over_ge(kg, user)
    user = _left_credits_with_kind(kg, user, sel, q, judged)
    user = _whether_counted(kg, user, sel, q, judged)
    return area_rules.balance_too(kg, user, sel, said, judged)


def _ability_of_course(kg, user, sel):
    """물은 과목의 주·부 전공능력."""
    code = sel.get('과목의 전공능력')
    if not code:
        return user
    main, sub = map(_ability_words, course_rules.abilities(kg, code))
    return add_row(
        {k: v for k, v in user.items() if k != '자료에서 찾지 못한 이름'},
        {
            '계산': '%s의 전공능력(17~18쪽 편성표)' % kg.courses[code]['name'],
            '답': '주 전공능력 %s%s' % (main, ', 부 전공능력 %s' % sub if sub else ''),
        },
    )


def _ability_words(value):
    """편성표 전공능력 칸의 글. 칸에 '-'만 있으면 ''."""
    return ', '.join(map(str, value)) if isinstance(value, list) else str(value or '').strip('- ')


def _ability_with_most(kg, user, sel):
    """과목 수나 학점이 가장 많은(적은) 전공능력."""
    if not sel.get('전공능력 가운데'):
        return user
    what, way = sel['전공능력 가운데']
    by_ability = {
        fact['label'].replace(' 과목수·학점', ''): fact['value']
        for fact in kg.nodes['I.COMPETENCY_COURSES'].get('facts') or []
        if str(fact.get('label')).endswith('과목수·학점')
        and not fact['label'].startswith('합계')
        and isinstance(fact.get('value'), dict)
    }
    cell = 'parenthesized' if what == '학점' else 'first'
    top = (max if way == '많' else min)(value[cell] for value in by_ability.values())
    names = [ability for ability, value in by_ability.items() if value[cell] == top]
    return add_row(
        {k: v for k, v in user.items() if k != '그래프 조회'},
        {
            '계산': '전공능력 가운데 %s이 가장 %s은 것(16쪽 표)' % ('학점' if what == '학점' else '과목 수', way),
            '답': '%s — %s%s' % (', '.join(names), top, '학점' if what == '학점' else '과목'),
            '전공능력마다': {
                ability: '%s과목 %s학점' % (value['first'], value['parenthesized'])
                for ability, value in by_ability.items()
            },
        },
    )


def _left_credits_with_kind(kg, user, sel, q, judged):
    """졸업까지 남은 학점을 물은 구분의 과목으로 채워도 되는지."""
    kind = sel.get('남은 학점을 이것으로')
    row = kind and credit_rules.fill_with(kg, judged, kind)
    if not row:
        return user
    return add_row(
        user,
        row,
        '%s — 앞 질문의 졸업까지 남은 학점을 %s 과목으로 들어서 채워도 되는지 묻는다. "계산"의 답을 첫 문장의 결론으로 쓰고 되묻지 않는다'
        % (q.strip(), kind),
    )


def _whether_counted(kg, user, sel, q, judged):
    """들은 과목이 졸업 요건에 인정되는지."""
    course = sel.get('인정되는지 물은 과목')
    row = course and transcript_rules.counted(kg, sel, judged)
    if not row:
        return user
    return add_row(
        user,
        row,
        '%s — 내가 들은 %s이 졸업 요건에 인정되는 과목인지 묻는다. "계산"의 답을 첫 문장의 결론으로 쓴다'
        % (q.strip(), course['과목명']),
    )


# ── 작성 입력을 만든 뒤: 처음 맞는 규칙 하나 ──────────────────────────────
# 규칙은 (kg, user, sel, said, judged)를 받아 고친 작성 입력을 돌려주고, 맞지 않으면 받은 user를 그대로 돌려준다.

# 졸업요건 판정이 있을 때
PLAN_OWN = (
    transcript_rules.after_pass,
    transcript_rules.one_more,
    transcript_rules.with_both,
    area_rules.any_area,
    transcript_rules.as_credits,
    transcript_rules.against_plan,
    transcript_rules.how_many,
    transcript_rules.not_yet,
    transcript_rules.must_done,
    transcript_rules.same_one,
    credit_rules.excess,
    credit_rules.excess_ge,
)

# 졸업요건 판정이 없을 때. 받는 인자가 다른 규칙은 같은 꼴로 감싼다.
PLAN_GENERAL = (
    credit_rules.excess,
    credit_rules.excess_ge,
    lambda kg, user, sel, said, judged: credit_rules.whole(kg, user, sel, said),
    lambda kg, user, sel, said, judged: transcript_rules.left_term(kg, user, sel, said),
    lambda kg, user, sel, said, judged: course_rules.busiest(kg, user, sel, said),
    lambda kg, user, sel, said, judged: cohort_rules.still_there(kg, user, sel, said[-1]),
    lambda kg, user, sel, said, judged: table_rules.final_doc(user, sel, said[-1]),
    lambda kg, user, sel, said, judged: cohort_rules.capstone(user, sel, said[-1]),
    lambda kg, user, sel, said, judged: area_rules.limited(user, sel, said),
)


@base_only(unchanged(1))
@guarded(2)
def write_plans(kg, user, sel, said, judged=None):
    """앞으로 들을 계획과 넘긴 학점을 묻는 말의 값을 넣고, 결론이 정해진 답에서 흐린 말을 걷어 낸다."""
    said = [str(x) for x in said or ['']]
    q = said[-1]
    if re.search(r'"계산"의|계산의\s*첫|모두 통과해도', str(user.get('질문 풀이'))):
        return after_answer.firm(user, sel)  # 앞선 규칙이 이미 결론을 정함
    if judged:
        user, _rule = _first_change(PLAN_OWN, kg, user, sel, said, judged)
        user = transcript_rules.named_rows(user, sel)
        if about_own_record(sel):
            user = transcript_rules.zero(kg, user, sel, q)
    else:
        user, _rule = _first_change(PLAN_GENERAL, kg, user, sel, said, None)
        user = cohort_rules.not_mine(user, sel)
    user = area_rules.marked_pick(kg, user, sel, q)
    user = english_rules.english_test(kg, user, sel, q)
    user = english_rules.both_english(kg, user, sel, said)
    user = english_rules.opic(kg, user, sel, said)
    return after_answer.firm(user, sel)


# 졸업요건 판정이 있을 때 FILLING_RULES보다 먼저 본다
FILLING_OWN = (
    transcript_rules.fill,
    area_rules.field,
    transcript_rules.lost,
    transcript_rules.only_fail,
    transcript_rules.grade_of,
    transcript_rules.graded,
    transcript_rules.total_with,
    transcript_rules.without,
    transcript_rules.must_left,
    transcript_rules.not_had,
    transcript_rules.trait_had,
    area_rules.marked,
    transcript_rules.general_status,
)

FILLING_RULES = (
    transcript_rules.fill,
    area_rules.field,
    course_rules.among,
    transcript_rules.retake,
    requirement_rules.recommended,
    area_rules.marked,
    cohort_rules.outside_paren,
    cohort_rules.released_for_me,
    cohort_rules.no_row,
    cohort_rules.paren_year,
    student_type_rules.transfer_ge,
    table_rules.no_gloss,
    cohort_rules.old_value,
    course_rules.count_all,
    course_rules.order,
)


@base_only(unchanged(1))
@guarded(2)
def write_fillings(kg, user, sel, said, judged=None):
    """요건을 채울 과목, 빠진 과목, 학번에 따라 다른 값을 묻는 말의 답을 넣는다."""
    said = [str(x) for x in said or ['']]
    if sel.get('route') in NOT_ACADEMIC or not isinstance(user, dict):
        return user
    rules = dict.fromkeys((FILLING_OWN if judged else ()) + FILLING_RULES)
    user, rule = _first_change(rules, kg, user, sel, said, judged)
    if rule:
        sel['고침'] = rule.__name__
    return user


SHORT_RULES = (
    course_rules.class_arranged,
    course_rules.why_required,
    transcript_rules.own_grade,
    transcript_rules.taken_in_year,
    course_rules.credit_list,
    course_rules.season_credits,
    transcript_rules.failed_must,
    english_rules.both_eng,
    transcript_rules.term_what,
    transcript_rules.some_major,
    credit_rules.two_said,
    credit_rules.left_after,
    credit_rules.fits,
    student_type_rules.transfer_major,
    course_rules.field_least,
    cohort_rules.other_years,
    transcript_rules.fail_now,
    transcript_rules.per_term,
    transcript_rules.share_credits,
    transcript_rules.pass_kind,
    transcript_rules.must_names,
    transcript_rules.next_must,
    transcript_rules.no_year,
    transcript_rules.only_ge,
    transcript_rules.area_after,
    transcript_rules.opens,
    transcript_rules.worry,
    transcript_rules.worst,
    area_rules.ai_field,
    area_rules.sport_ge,
    area_rules.few_areas,
    cohort_rules.old_on_new,
    student_type_rules.other_dept,
    course_rules.easy,
    student_type_rules.transfer_later,
    cohort_rules.cohort_elect,
    cohort_rules.cohort_basic,
    credit_rules.add_up,
    credit_rules.plan_more,
    english_rules.exam,
    course_rules.practice_courses,
    transcript_rules.give_info,
    credit_rules.rest_two,
    credit_rules.short,
    transcript_rules.here_more,
    transcript_rules.twice,
    transcript_rules.other_areas,
    area_rules.sports,
    area_rules.from_before,
    course_rules.goal,
    course_rules.goal_of_university,
    course_rules.when_marked,
    credit_rules.cap_both,
    cohort_rules.same_rule,
    cohort_rules.same_as_now,
    cohort_rules.paren_curr,
    area_rules.limited_more,
    credit_rules.sure,
)


@base_only(unchanged(1))
@guarded(2)
def write_short(kg, user, sel, said, judged=None):
    """짧게 물은 말과 과목 고르기의 답을 넣는다. 맞는 규칙이 없으면 영역 과목의 설명만 덧붙인다."""
    said = [str(x) for x in said or ['']]
    if sel.get('route') in NOT_ACADEMIC or not isinstance(user, dict):
        return user
    user, rule = _first_change(SHORT_RULES, kg, user, sel, said, judged)
    if rule:
        sel['고침'] = rule.__name__
        return user
    return area_rules.field_line(kg, area_rules.some(user, sel, said), sel, said)


# 성적표를 넣은 대화의 이어 묻는 말과 이전 학번의 경과조치. POINTED_RULES보다 먼저 본다
RECORD_RULES = (
    (cohort_rules.credits_compared,)
    + older_cohort_rules.RULES
    + pace_rules.RULES
    + carried_rules.RULES
    + record_follow_up_rules.RULES
    + pointing_rules.RULES
)

# 이어 물은 말을 고르기가 풀어 쓴 문장으로도 찾아볼 규칙. 학생의 말투에 맞춘 다른 규칙은 풀어 쓴 문장에 대면 엉뚱하게 맞는다
_SAME_IN_READING = (
    course_rules.why_zero,
    transcript_rules.per_term,
    credit_rules.two_said,
    credit_rules.short,
    credit_rules.rest_two,
)

_FILLS_REST = re.compile(
    r'(?:졸업\s*잔여|잔여\s*학점|자유\s*선택)[^.?]{0,40}?(전공|교양)\s*(?:과목|학점)?\s*(?:으로|을|를|이|도)?[^.?]{0,32}?(?:대체|대신|채우|채울|충족|메우|메꾸)'
)


def fill_kind_by_reading(sel, said):
    """'(그럼 자유는 >) 그 자유 대신 전공을 하나 더 넣는 건 안 돼?' — 무엇으로 채울지를 말투에서 못 읽었으면 풀어 쓴 문장에서 읽는다."""
    if len(said) < 2 or sel.get('채울 구분'):
        return
    reading = str(sel.get('question_resolved') or '')
    found = _FILLS_REST.search(reading)
    if found and not re.search(r'교양\s*잔여|복수|부전공|초과|넘', reading):
        sel['채울 구분'] = found[1]


@base_only(unchanged(1))
@guarded(2)
def write_by_reading(kg, user, sel, said, judged=None):
    """이어 물은 말에 맞는 규칙이 없었으면, 고르기가 풀어 쓴 문장으로 학기 수·말한 학점의 합을 묻는 규칙을 한 번 더 찾는다."""
    said, reading = [str(x) for x in said or ['']], str(sel.get('question_resolved') or '')
    if sel.get('고침') or len(said) < 2 or not reading or re.search(r'"계산"의', str(user.get('질문 풀이'))):
        return user
    rules = _SAME_IN_READING if re.search(r'왜|이유|까닭', said[-1]) else _SAME_IN_READING[1:]
    user, rule = _first_change(rules, kg, user, sel, [*said[:-1], reading], judged)
    if rule:
        sel['고침'] = rule.__name__
    return user


LAST_RULES = (
    course_rules.moved_term,
    cohort_rules.credits_compared,
    field_rules.by_field,
)


@base_only(unchanged(1))
@guarded(2)
def write_last(kg, user, sel, said, judged=None):
    """앞의 어느 규칙도 답을 정하지 않은 질문에서, 자료에 있는 것을 없다고 답하기 쉬운 물음의 값을 넣는다."""
    if sel.get('고침') or sel.get('route') in NOT_ACADEMIC or not isinstance(user, dict):
        return user
    user, rule = _first_change(LAST_RULES, kg, user, sel, [str(x) for x in said or ['']], judged)
    if rule:
        sel['고침'] = rule.__name__
    return user


POINTED_RULES = (
    *plan_rules.RULES,
    transcript_rules.course_status,
    transcript_rules.the_one_i_took,
    student_type_rules.restricted_i_took,
    student_type_rules.restrict_own,
    transcript_rules.claim,
    transcript_rules.can_then,
    transcript_rules.my_term,
    transcript_rules.with_,
    transcript_rules.after_these,
    transcript_rules.if_fail,
    transcript_rules.least,
    transcript_rules.free_sub,
    course_rules.which_kind,
    course_rules.term_sum,
    english_rules.no_test,
    cohort_rules.old_cap,
    student_type_rules.transfer_now,
    credit_rules.free_after,
    area_rules.credit_area,
    area_rules.area_rank,
    table_rules.printed_total,
    table_rules.major_credits_total,
    requirement_rules.min_adv,
    cohort_rules.two_cohorts,
    course_rules.why_zero,
    table_rules.mark,
    table_rules.mark_meaning,
    requirement_rules.gave_up,
    pace_rules.left_to_graduation,
    pace_rules.planned_until,
)


@base_only(unchanged(1))
@guarded(2)
def write_pointed(kg, user, sel, said, judged=None):
    """콕 집어 물은 것(과목 하나의 상태, 확인을 구하는 말, 표의 표시)의 답을 넣는다."""
    said = [str(x) for x in said or ['']]
    if (
        sel.get('route') in NOT_ACADEMIC
        or not isinstance(user, dict)
        or (kg.curriculum or {}).get('학과') != USUAL_DEPT
    ):
        return user
    user, rule = _first_change(RECORD_RULES + POINTED_RULES, kg, user, sel, said, judged)
    if not rule:
        return user
    sel['고침'] = rule.__name__
    return after_answer.josa_all(kg, user)
