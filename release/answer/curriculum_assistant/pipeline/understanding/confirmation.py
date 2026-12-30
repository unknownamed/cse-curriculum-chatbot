"""고르기 결과에서 조건이 분명한 것만 프로그램이 정한다. 모델을 부르지 않는다.

여기서 정하는 것은 이 학생에게 적용되는 교육과정이다(resolve, transfer_curriculum). 근거를 펼치기 전에 정해야 어느 경과조치를 펼칠지 정해진다.
규칙은 코드에 적지 않고 그래프의 주장에서 찾는다. 애매하면 아무것도 정하지 않는다.
정한 값은 문장이 아니라 항목(값·규칙·근거)으로 sel['confirmed']에 남고, 작성 모델에 '프로그램이 확정한 값'으로 간다.

stages/understand가 부른다. 나누어 둔 일도 이 모듈의 이름으로 부를 수 있다:
이름 잇기(name_index, name_linking), 조회문 조건(query_conditions), 편입·전과 가리기(student_types)."""

import copy
import re
from dataclasses import dataclass

from ..knowledge.year_ranges import bounds, mentions
from . import asked_curriculum, name_index, name_linking, query_conditions, student_types
from .student_conditions import year_from_quote
from .student_types import NOT_ADMISSION_NAMES, squeeze

ROUTES = name_linking.ROUTES

# 다른 파일이 confirmation.이름으로 부르는 것들
_NOT_ADMISSION_NAMES = NOT_ADMISSION_NAMES
_norm = squeeze
_affirmed = student_types.affirmed
drop_negated_type = student_types.drop_negated_type
_forms = name_index.forms
_key = name_index.key
index = name_index.index
shortened = name_index.shortened
VAGUE = name_linking.VAGUE
resolve_name = name_linking.resolve_name
check_mentions = name_linking.check_mentions
link_names = name_linking.link_names
dedupe_cypher = query_conditions.dedupe_cypher
align_term = query_conditions.align_term
complete_kind = query_conditions.complete_kind
complete_term_filter = query_conditions.complete_term_filter
unsupported_cypher_grades = query_conditions.unsupported_cypher_grades
aggregate_missing_grade = query_conditions.aggregate_missing_grade


# ---------------- 그래프에서 규칙 찾기 ----------------
def _rule(kg, student_node):
    """그 학생 노드의 '적용 교육과정은 입학연도 교육과정' 주장(조건이 붙지 않은 것). 없으면 None."""
    for c in kg.claims.get('RU.APPLY_YEAR', []):
        if (
            c.get('관계') == '적용 교육과정'
            and c.get('값') == '입학연도 교육과정'
            and c.get('해결') == '정함'
            and not c.get('조건')
            and student_node in c.get('대상', [])
        ):
            return c
    return None


def _exception_spans(kg, claim_id):
    """그 주장의 예외가 다루는 입학연도 구간들(예: 19쪽이 적용 교육과정을 따로 정한 구간)."""
    spans = set()
    for c in (c for cs in kg.claims.values() for c in cs if c.get('예외') == claim_id):
        for target in c.get('대상', []):
            attrs = kg.nodes.get(target, {}).get('attrs', {})
            if 'year_from' in attrs:
                spans.add((attrs['year_from'], attrs['year_to']))
    return sorted(spans)


def _student_rules(kg, student):
    """그 학생 노드에 걸린 주장 둘: 정한 것(조건이 그 학생뿐인 것)과 원문이 정하지 않은 것."""
    settled, unsettled, seen = [], [], set()
    for c in (c for cs in kg.claims.values() for c in cs):
        if c['id'] in seen or student not in c.get('대상', []):
            continue
        seen.add(c['id'])
        kinds = _source_kinds(c.get('근거') or [])
        if c.get('해결') == '정함' and c.get('조건') == [student]:
            rules = [kg.name(t) for t in c.get('대상', []) if t != student and t in kg.nodes]
            settled.append(
                {'관계': c.get('관계'), '값': c.get('값'), '세부': c.get('세부'), '근거': kinds, '_규정': rules}
            )
        elif c.get('해결') == '원문이 정하지 않음' and not c.get('조건'):
            unsettled.append({'관계': c.get('관계'), '세부': c.get('세부'), '근거': kinds})
    return settled, unsettled


def _source_kinds(sources):
    """근거의 출처 종류('원문', '학사담당자 확인')."""
    return sorted({s[0] + (' 확인' if s[0] == '학사담당자' else '') for s in sources})


# ---------------- 입학연도 → 적용 교육과정 ----------------
def resolve(kg, sel, utterance, said=None):
    """'24학번인데 교양 몇 학점?' — 입학연도로 적용 교육과정을 정해 교육과정 연도 칸과 확정값 목록에 적고 그 목록을 돌려준다(못 정하면 []).
    정하는 조건: 자료를 보고 답하는 경로이고, 입학연도가 한 해이고, 학생이 교육과정 연도를 따로 말하지 않았고, 그 입학연도가 이번 질문의 대상의 것이고,
    전과·편입·재입학을 말하지 않았다. 질문 글에서 학번을 직접 읽지는 않는다 — '26학번 말고'처럼 뜻을 읽어야 해서 고르기에 맡긴다."""
    student_types.in_scope_type(kg, sel, utterance, said)
    slots = sel.setdefault('slots', {})
    if sel.get('route') not in ROUTES:
        return []
    text = str(utterance or '')
    again = _drop_table_year(kg, sel, text, said)
    if again is not None:
        return again
    carried = asked_curriculum.carried_year(kg, sel, text, said)
    if carried:
        _drop_carried_year(kg, sel, text, said, carried)
    if slots.get('curriculum_year') is not None:
        if not carried:
            _note_carried_basis(kg, sel, text, said)
        return []
    span = bounds(slots.get('admission_year'))
    if span is None or span[0] != span[1]:
        return []
    question = _Question(kg, sel, text, list(said or []), span[0], kg.curriculum['연도'])
    if any(stop(question) for stop in _STOPS):
        return []
    return _confirm(question)


@dataclass
class _Question:
    """적용 교육과정을 정하려는 질문 하나."""

    kg: object
    sel: dict
    text: str  # 이번 질문 글
    said: list  # 앞 턴의 사용자 글
    year: int  # 입학연도 칸
    source_year: int  # 자료의 교육과정 연도

    @property
    def quote(self):
        """입학연도 칸의 근거로 적힌 말."""
        return ((self.sel.get('slot_quotes') or {}).get('admission_year') or [{}])[0].get('quote') or ''

    @property
    def year_from_before(self):
        """입학연도가 이번 글이 아니라 앞 턴의 말에서 왔는가."""
        return bool(self.quote) and squeeze(self.quote) not in squeeze(self.text)

    @property
    def reading(self):
        """고르기가 풀어 쓴 질문."""
        return str(self.sel.get('question_resolved') or '')

    @property
    def years_in_reading(self):
        return _admission_years(self.reading)

    @property
    def about_new_student(self):
        """바로 앞 질문이 자료 연도에 입학한 학생을 다뤘는가."""
        return self.sel.get('앞 질문이 다룬 새 학번') == self.source_year

    def drop_own_year(self):
        """앞에서 이어 온 내 입학연도와 내 조건을 뺀다."""
        self.sel['slots'].pop('admission_year', None)
        self.sel.pop('active_student_condition', None)

    def ask_about_new_student(self, reason, words):
        """이번 질문의 대상을 자료 연도에 입학한 학생으로 바꾼다. words는 그 학생을 부른 말."""
        self.drop_own_year()
        self.sel['slots']['student_type'] = self.kg.by_role('current_students')
        self.sel['confirm_skipped'] = {
            '이유': reason,
            '뺀 칸': {'입학연도': self.year, '인용': self.quote},
            '대상 연도': self.source_year,
            '사용자 원문': words,
        }

    def leave_unsure(self, reason, records):
        """입학연도가 다른 사람(records)의 것인지 확인되지 않아 정하지 않는다. 앞 턴의 내 연도면 칸에서도 뺀다 — 그대로 두면 내 연도의 근거가 펼쳐진다."""
        self.sel['confirm_skipped'] = {'이유': reason, '사용자 원문': [r.get('사용자 원문') for r in records]}
        if not self.quote or self.year_from_before:
            self.sel['slots'].pop('admission_year', None)
            self.sel['confirm_skipped']['뺀 칸'] = {'입학연도': self.year, '인용': self.quote}


def _full_year(token):
    return int(token if len(token) == 4 else '20' + token)


def _admission_years(text):
    """글이 말한 입학연도들."""
    return {_full_year(t) for _, tokens in mentions(str(text or ''), 'admission_year') for t in tokens}


# ---- 교육과정 연도 칸을 빼고 다시 보기 ----
def _without_curriculum_year(sel):
    """교육과정 연도 칸만 뺀 사본 — 그 칸이 없었다면 무엇이 정해지는지 미리 본다."""
    trial = copy.deepcopy(sel)
    trial['slots'].pop('curriculum_year', None)
    (trial.get('slot_quotes') or {}).pop('curriculum_year', None)
    return trial


def _applied_year(kg, trial, text, said):
    """사본으로 정해 본 이 학생의 적용연도(정해지지 않으면 None)."""
    for item in resolve(kg, trial, text, said):
        if item.get('확정한 것') == '입학연도 기준 교육과정 적용연도':
            return item.get('값')
    return None


def _drop_table_year(kg, sel, text, said):
    """'26 교육과정표엔 34라던데'처럼 표에서 본 연도이면 교육과정 연도 칸을 빼고 다시 정한 결과. 그런 말이 아니면 None."""
    quote = asked_curriculum.seen_in_table(kg, sel, text, said)
    if not quote:
        return None
    from ..knowledge.evidence_expander import either_year

    bare = text
    for phrase, _ in list(mentions(bare, 'curriculum_year')):
        bare = bare.replace(phrase, ' ')
    trial = _without_curriculum_year(sel)
    # 적용연도를 정할 수 없는 구간의 학번이라도, 어느 쪽이든 걸리는 경과조치가 같으면 칸을 뺀다
    if _applied_year(kg, trial, bare, said) is None and not either_year(
        kg, trial.get('confirm_exception_span'), bounds(trial['slots'].get('admission_year'))
    ):
        return None
    sel['표에서 본 연도 뺌'] = {'값': sel['slots'].pop('curriculum_year'), '인용': quote}
    (sel.get('slot_quotes') or {}).pop('curriculum_year', None)
    return resolve(kg, sel, bare, said)


def _drop_carried_year(kg, sel, text, said, quote):
    """앞 질문이 적용되는지 물었을 뿐인 교육과정 연도를 칸에서 뺀다. 빼면 적용연도가 정해질 때만."""
    if _applied_year(kg, _without_curriculum_year(sel), text, said) is not None:
        sel['앞 질문이 물은 적용연도 뺌'] = {'값': sel['slots'].pop('curriculum_year'), '인용': quote}
        (sel.get('slot_quotes') or {}).pop('curriculum_year', None)


def _note_carried_basis(kg, sel, text, said):
    """앞에서 말한 '2026 기준'을 이어 묻는 질문에, 내 학번에 적용되는 연도도 적어 둔다 — 물은 기준의 값 옆에 내 값도 말할 수 있게."""
    quote = asked_curriculum.carried_basis(kg, sel, text, said)
    if not quote:
        return
    mine = _applied_year(kg, _without_curriculum_year(sel), text, said)
    if type(mine) is int and mine != kg.curriculum['연도']:
        sel['confirm_skipped'] = {
            '이유': '앞 질문에서 말한 자료 연도 교육과정 기준을 이어서 물음',
            '인용한 말': quote,
            '본인 적용연도': mine,
            '이어 온 기준': True,
        }


# ---- 정하지 않을 까닭 ----
# 하나라도 참이면 정하지 않는다. 까닭과 뺀 칸은 sel['confirm_skipped']에 남긴다.
# 이 셋이 모두 맞으면(그리고 내 이야기가 아니면) '2026년 기준으로 교양 몇 학점이야?'처럼 자료 연도의 값을 물은 것이다
_MINE_OR_COUNTING = re.compile(
    r'(?<![가-힣])(?:나|내|난|저|제|전)(?:는|가|도|한테)?(?![가-힣])|비교|대충|남은|남았|남아|부족|모자|채웠|채운|들었|들은|이수했|이수한|\d\s*(?:학점|과목)|기준\S{0,2}\s*\d|(?:보면|봐|치면|따지면|판정)'
)
_CREDIT_WORDS = re.compile(r'교양|전공|졸업\s*학점|전필|전선|잔여')
_ASKS_VALUE = re.compile(r'몇|얼마|뭐|무엇|어떤|알려')


def _asks_source_year(q):
    """이번 글이 자료 연도의 교육과정을 직접 말하면 그 기준을 묻는 것이다. 내 학번에 적용되는 연도가 다르면 함께 적어 둔다."""
    phrases = [
        phrase
        for phrase, tokens in mentions(q.text, 'curriculum_year')
        if tokens and all(_full_year(t) == q.source_year for t in tokens)
    ]
    phrases = phrases or [y['말'] for y in q.sel.get('연도로 되돌린 숫자') or [] if y['교육과정'] == q.source_year]
    phrases = phrases or _by_source_year(q)
    if not phrases:
        return False
    slots = q.sel['slots']
    slots['curriculum_year'] = q.source_year
    q.sel['confirm_skipped'] = {'이유': '질문이 자료 연도 교육과정을 직접 물음', '사용자 원문': phrases[0]}
    bare = q.text
    for phrase in phrases:
        bare = bare.replace(phrase, ' ')
    if q.year != q.source_year and bare != q.text:
        trial = _without_curriculum_year(q.sel)
        trial.pop('confirm_skipped', None)
        trial.pop('연도로 되돌린 숫자', None)
        mine = _applied_year(q.kg, trial, bare, q.said)
        if type(mine) is int and mine != q.source_year:
            q.sel['confirm_skipped']['본인 적용연도'] = mine
    return True


def _by_source_year(q):
    """'(나 19학번이야) 2026년 기준으로 교양 몇 학점이야?'의 '2026년 기준'. '19학번인데 2026년 기준으로 …'처럼 다른 학번을 함께 말했으면 내 이야기다."""
    if _MINE_OR_COUNTING.search(q.text) or not _CREDIT_WORDS.search(q.text) or not _ASKS_VALUE.search(q.text):
        return []
    m = re.search(
        r'(?<!\d)(?:%d|%02d)\s*(?:학년도|년도|년|학번)?\s*기준(?!\s*학점)' % (q.source_year, q.source_year % 100),
        q.text,
    )
    others = re.findall(r'(?<!\d)(?:20)?(\d\d)\s*학번', q.text)
    if not m or any(int(x) % 100 != q.source_year % 100 for x in others):
        return []
    return [m.group(0)]


# '그중', '그건', '거기' — 앞 이야기를 이어 가리키는 말('그건 그렇고 …'는 아니다)
_BACK_TO = re.compile(
    r'(?<![가-힣])(?:그\s*중|이\s*중|거기|그\s*(?:과목|세|셋|두|둘|거|것|건|게)|이\s*(?:거|건))(?!의|\s*(?:(?:이랑|랑|와|과|하고|은|는|ㄴ)?\s*)?(?:그렇고|그렇다|됐고|됐어|되었고|아니고|별개|상관없이|치우고|넘어가|나중에(?!\s*(?:들어도|들을\s*수|들으면|듣는|이수해도|이수할\s*수|수강해도|수강할\s*수|신청해도|해도))|알겠|알았|이해|(?:말고|빼고)(?!\s*(?:다른|딴|또|나머지|더|그\s*외|없|뭐|뭘|무엇|무슨|어떤))))'
)
# '24학번 학생이 ' — 풀이의 첫머리에서 학번을 말한 부분
_OLD_HEAD = re.compile(
    r'^\s*(?:20)?\d{2}\s*학번(?:인|으로)?\s*(?:컴퓨터공학과\s*)?(?:단일전공\s*)?(?:복학생|재학생|학부생|학생)?\s*(?:이|가|은|는|의|에게|인)?\s*(?:(?:복학한|재학\s*중인|입학한|해당하는)\s*)?(?:경우|때|기준(?:으로|에서)?|입장에서)?(?:에)?\s*,?\s*'
)
_OWN_OR_YEAR = re.compile(
    r'학번|(?<!\d)\d{2,4}\s*년|(?<![가-힣])(?:나|내|난|저|제|전|저희|우리|본인)(?![가-힣])|(?<![가-힣])(?:나는|내가|나도|저는|제가|저도|나한테|저한테)'
)


def _continues_new_student(q):
    """'(그럼 새내기의 권장 교양은 …) 그중 공업수학 권장 시점은?' — 앞 질문이 다룬 새 학번 학생을 이어 묻는데 고르기가 내 학번으로 되돌려 읽은 것."""
    if not (q.quote and q.about_new_student and q.year != q.source_year and q.years_in_reading <= {q.year}):
        return False
    if not _BACK_TO.search(q.text) or '졸업' in q.text or _OWN_OR_YEAR.search(q.text):
        return False
    rest = _OLD_HEAD.sub('', q.reading, count=1)
    if q.year in _admission_years(rest) or not rest.strip():
        reading = '%s — 앞 질문이 다룬 %d학번 신입생 기준으로 묻는다' % (q.text.strip(), q.source_year)
    else:
        reading = '%d학번 신입생 기준으로 %s' % (q.source_year, rest.strip())
    q.sel['question_resolved'] = reading
    reason = '앞 질문이 다룬 %d학번 학생을 이어 묻는 말 — 내 학번은 쓰지 않음' % q.source_year
    q.ask_about_new_student(reason, '신입생')
    return True


_NEW_STUDENT_ASK = re.compile(
    r'(?:새내기|신입생)(?:들)?(?:의|은|는|이|가)?\s*(?:학과\s*)?(?:권장|추천|필수|교양|전공|졸업|기준)'
)
_NEW_STUDENT_BUT_MINE = re.compile(
    r'(?:안|못)\s*(?:들|이수|했|한)|면제|빠뜨|빠트|놓[치쳤친]|지금이라도|아직|이제라도|들어도|들을\s*수|학번|(?:새내기|신입생)\s*(?:때|시절)|(?<![가-힣])(?:나|내|난|저|제|전)(?:는|가|도)?(?![가-힣])'
)


def _asks_new_student_rule(q):
    """'(19학번인데 …) 그럼 새내기 권장 교양은 뭐야?' — 풀이는 '19학번 학생이 새내기 때'로 읽었지만 새 학번 학생의 것을 물은 것."""
    if not q.year_from_before or q.year == q.source_year or q.years_in_reading != {q.year}:
        return False
    if not _NEW_STUDENT_ASK.search(q.text) or _NEW_STUDENT_BUT_MINE.search(q.text):
        return False
    q.sel['question_resolved'] = '%d학번 신입생 기준으로 묻는다: %s' % (q.source_year, q.text.strip())
    reason = '질문의 대상이 %d학번 신입생 — 앞 턴에서 이어 온 내 학번은 쓰지 않음' % q.source_year
    q.ask_about_new_student(reason, '신입생')
    return True


def _reads_as_new_student(q):
    """'그럼 단전 새내기의 권장 교양은 …' — 풀이의 대상이 자료 연도 학번뿐이고, 앞에서 이어 온 내 학번은 풀이에도 이번 글에도 없다."""
    if not q.year_from_before or q.year == q.source_year:
        return False
    years = q.years_in_reading
    if years != {q.source_year}:
        new_student = (_names_new_student(q.text) or q.about_new_student) and _names_new_student(q.reading)
        if years or _about_me(q) or not new_student:
            return False
    told = re.search(
        r'(?:단전|단일전공|컴공|이번)?\s*(?:새내기|신입생)|(?:20)?%02d\s*학번' % (q.source_year % 100), q.text
    )
    reason = '질문 풀이의 대상이 %d학번 학생 — 앞 턴에서 이어 온 내 학번은 쓰지 않음' % q.source_year
    q.ask_about_new_student(reason, told.group(0).strip() if told else '')
    return True


def _names_new_student(text):
    """새내기·신입생을 말했는가('새내기 때'처럼 지난 이야기는 빼고)."""
    return bool(re.search(r'(?:새내기|신입생)(?!\s*(?:때|시절|적에|이었을|일\s*때))', text))


def _about_me(q):
    """풀이나 이번 글이 본인을 말하는가. '제가 신입생 동생 대신 물어보는데 …'는 아니다."""
    mine = re.search(r'본인|자신', q.reading) or re.search(
        r'(?<![가-힣])(?:나는|내가|나도|저는|제가|저도|난)(?![가-힣])|(?:^|[.,!?~…]\s*|(?<![가-힣])(?:근데|그런데|그럼|그러면|그리고|아|음)\s+)전(?=\s)',
        q.text,
    )
    return bool(mine) and not re.search(
        r'(?:친구|선배|후배|동기|동생|지인|학우|조카|사촌)\S{0,2}\s*(?:대신|부탁|꺼|거|일로)', q.text
    )


_TO_OTHER_PERSON = re.compile(
    r'(?:친구|선배|후배|동기|동생|지인|학우)\S{0,2}(?:에게|한테)(?!서|\s*(?:들|듣|물|배운|배웠|전해|확인)|[^.?!]{0,40}?(?:라고|다고|냐고|다는|라는|고)\s*(?:들었|들은|듣|하던|했|그러|말하|말했|알려|전해))|(?:편입|재입학|전과|입학|복학)(?:한|하는|할)\s*(?:친구|선배|후배|동기|동생|지인|학우)'
)


def _reads_as_other_person(q):
    """풀이의 대상이 다른 사람('2028년에 3학년으로 편입한 친구에게 …')인데 그 사람의 기록이 빠져 앞 턴의 내 학번이 남은 것."""
    reading = q.reading
    if (
        not q.year_from_before
        or re.search(r'본인|자신|(?<![가-힣])(?:나|내|저|제)(?![가-힣])', reading)
        or re.search(r'(?<!\d)(?:%d|%02d)(?!\d)' % (q.year, q.year % 100), reading)
        or not _TO_OTHER_PERSON.search(reading)
    ):
        return False
    q.drop_own_year()
    q.sel['slots'].pop('student_type', None)
    q.sel['confirm_skipped'] = {
        '이유': '질문 풀이의 대상이 다른 사람 — 앞 턴에서 이어 온 내 학번은 쓰지 않음',
        '뺀 칸': {'입학연도': q.year, '인용': q.quote},
    }
    return True


def _others(q, current_too):
    """이번 질문에 나온 다른 사람의 조건 기록. current_too면 앞 턴에 나왔어도 이번 질문의 대상인 사람까지."""
    now = len(q.said) + 1
    return [
        r
        for r in q.sel.get('student_condition_records') or []
        if r.get('대상') == '타인'
        and (now in (r.get('사용자_턴') or []) or (current_too and r.get('이번 질문 대상과 조건이 일치') is True))
    ]


def _record_year(q, record):
    """그 사람의 입학연도(말하지 않았으면 None)."""
    return year_from_quote('admission_year', record.get('입학연도 원문') or '', q.said + [q.text])[0]


def _is_other_person(q):
    """이번 질문의 대상이 다른 사람인데 그 사람의 입학연도(고쳐 말했으면 고친 연도)가 이 칸과 같다고 확인되지 않는다."""
    corrected = q.sel.get('year_corrections') or {}
    records = _others(q, current_too=True)
    if all(corrected.get(y, y) == q.year for y in (_record_year(q, r) for r in records)):
        return False
    q.leave_unsure('이번 질문 대상이 다른 사람 — 입학연도 칸이 그 사람의 것인지 확인되지 않음', records)
    return True


def _came_another_way(q):
    """편입생·전과생·재입학생이면 입학연도로 정하지 않는다. 학생 유형 칸, 이번 질문의 조건 기록, 사용자 글에서 본다(부정한 말은 빼고)."""
    nodes = student_types.type_nodes(q.kg)
    if q.sel['slots'].get('student_type') in {n['id'] for n in nodes}:
        return True
    denied = (q.sel.get('student_type_negated') or {}).get(
        '뺀 유형'
    )  # '전과는 안 했고'를 전과생으로 적은 기록은 보지 않는다
    for r in q.sel.get('student_condition_records') or []:
        kind = r.get('학생 유형')
        if r.get('이번 질문 대상과 조건이 일치') and kind in NOT_ADMISSION_NAMES and not (denied and kind == denied):
            return True
    words = {w for n in nodes for w in student_types.words_of(n)}
    texts = [squeeze(t) for t in student_types.own_turns(q.sel, q.said, q.text)]
    return any(student_types.affirmed(squeeze(w), t, words) for w in words for t in texts)


def _mentions_other_person(q):
    """이번 글에 다른 사람의 조건이 나왔는데 말한 그대로의 입학연도가 이 칸과 다르다."""
    records = _others(q, current_too=False)
    if all(_record_year(q, r) == q.year for r in records):
        return False
    q.leave_unsure('이번 질문에 다른 사람의 조건이 나옴 — 입학연도 칸이 그 사람의 것인지 확인되지 않음', records)
    return True


_STOPS = (
    _asks_source_year,
    _continues_new_student,
    _asks_new_student_rule,
    _reads_as_new_student,
    _reads_as_other_person,
    _is_other_person,
    _came_another_way,
    _mentions_other_person,
)


# ---- 정하기 ----
def _confirm(q):
    """입학연도에 맞는 학생 노드의 규칙으로 적용연도를 정하고 확정값 목록을 돌려준다."""
    kg, sel, slots, year = q.kg, q.sel, q.sel['slots'], q.year
    prior, current = kg.by_role('prior_students'), kg.by_role('current_students')
    current_year = kg.nodes[current]['attrs'].get('admission_year') if current else None
    before = kg.nodes[prior]['attrs'].get('admission_before') if prior else None
    student = current if current_year == year else (prior if before is not None and year < before else None)
    claim = _rule(kg, student) if student is not None else None
    if claim is None:
        return []
    spans = [(lo, hi) for lo, hi in _exception_spans(kg, claim['id']) if lo <= year <= hi]
    if spans:  # 19쪽이 적용 교육과정을 따로 정한 구간 — 까닭을 적어 두면 펼치기가 그 구간의 19쪽 행을 준다
        sel['confirm_exception_span'] = {
            '입학연도': year,
            '19쪽 예외 구간': list(spans[0]),
            '처리': '적용연도를 확정하지 않음 — 그 구간의 19쪽 행을 근거로',
        }
        return []
    slots['curriculum_year'] = year
    item = {
        '확정한 것': '입학연도 기준 교육과정 적용연도',
        '값': year,
        '입학연도': year,
        '조건': '전과·편입·재입학을 밝히지 않음',
        '규칙': kg.name(student) + '의 적용 교육과정 = ' + claim['값'],
        '근거': _source_kinds(claim['근거']),
        # 아래 둘은 기록용이다(작성 모델에는 주지 않는다)
        '근거 위치': [list(x) for x in claim['근거']],
        '근거 주장': claim['id'],
    }
    if claim.get('세부'):
        item['규칙 세부'] = claim['세부']
    # 고르기가 이전 학번 학생을 '2026학번' 유형으로 적었으면 바로잡는다. 이번 글이 2026학번도 말했으면(두 학번 비교) 그대로 둔다
    if slots.get('student_type') == current and student == prior and current_year not in _admission_years(q.text):
        slots['student_type'] = prior
        item['바로잡은 것'] = '학생 유형 칸의 "2026학번"이 확인된 입학연도와 어긋나 이전 학번으로 바꿈'
    if student == prior:
        _add_prior_rules(kg, prior, item)
    sel['confirmed'] = [item]
    return sel['confirmed']


def _add_prior_rules(kg, prior, item):
    """이전 학번 학생에게 걸린 규정의 이름과 원문이 정하지 않은 것을 확정값에 붙인다.
    규정 내용은 근거 항목으로 따로 간다. 여기에 요약하면 그 줄이 결론처럼 쓰여 뜻이 넓어진다."""
    settled, unsettled = _student_rules(kg, prior)
    names = list(dict.fromkeys(name for rule in settled for name in rule['_규정']))
    if names:
        item['함께 볼 근거 항목'] = names
    if unsettled:
        item['원문이 정하지 않은 것'] = unsettled


# ---------------- 편입·전과한 해와 학년 → 적용 교육과정 ----------------
_YEAR_GRADE = re.compile(r'(20\d\d)\s*년\s*도?\s*에?\s*([1-4])\s*학년')


def transfer_curriculum(kg, sel, utterance, said=None):
    """'2028년에 3학년으로 편입하면 몇 년도 교육과정?' — 편입·전과한 해와 학년이 자료에 적힌 것과 모두 맞을 때만 그 교육과정을 확정값으로 준다.
    다른 해·학년은 자료에 값이 없으므로 계산으로 넓히지 않는다. resolve가 정한 것이 있으면 하지 않는다."""
    if sel.get('route') not in ROUTES or sel.get('confirmed'):
        return []
    types = {n['id']: n for n in kg.concepts if n['kind'] == '학생 유형' and n['id'] in ('ST.TRANSFER', 'ST.CHANGE')}
    texts = [str(t or '') for t in student_types.own_turns(sel, said, utterance)]
    told = student_types.types_said(types.values(), [squeeze(t) for t in texts])
    when = {(int(year), int(grade)) for t in texts for year, grade in _YEAR_GRADE.findall(t)}
    if not told or len(when) != 1:
        return []
    year, grade = next(iter(when))
    claim = _transfer_claim(kg, told, year, grade)
    if claim is None:
        return []
    detail = str(claim.get('세부'))
    curriculum = detail.split(':', 1)[0].strip()
    confirmed = [
        {
            '확정한 것': '편입·전과 학생의 적용 교육과정',
            '값': curriculum,
            '조건': '사용자가 밝힌 %s년 %d학년 %s' % (year, grade, '·'.join(types[t]['name'] for t in sorted(told))),
            '규칙': '%s 적용 대상 = %s' % (curriculum, detail.split(':', 1)[-1].strip()),
            '근거': _source_kinds(claim.get('근거') or []),
            '근거 주장': claim['id'],
            '근거 위치': [list(x) for x in claim.get('근거') or []],
        }
    ]
    if not (
        sel.get('nodes') or sel.get('courses') or sel.get('cypher')
    ):  # 고른 것이 없으면 그 유형에 적용되는 규정을 근거로
        sel['nodes'] = sel['transfer_rules'] = [
            n['id']
            for n in kg.concepts
            if n['kind'] == '규정' and kg.applies(n['id']) and told & set(kg.targets(n['id'], '적용 대상'))
        ]
        if len(told) == 1:
            student_types.not_mine(sel, utterance, next(iter(told)))
    sel['confirmed_transfer'] = confirmed
    return confirmed


def _transfer_claim(kg, told, year, grade):
    """말한 유형이 적용 대상이고 세부에 같은 해·학년이 적힌 주장(없으면 None)."""
    for c in (c for cs in kg.claims.values() for c in cs):
        if c.get('관계') != '적용 대상' or c.get('해결') != '정함' or not set(c.get('값') or []) & told:
            continue
        m = _YEAR_GRADE.search(str(c.get('세부') or ''))
        if m and (int(m.group(1)), int(m.group(2))) == (year, grade):
            return c
    return None


# ---------------- 학생이 말한 학점의 요건 ----------------
def add_credit_nodes(kg, sel):
    """'전공 80학점 들었는데'처럼 학생이 말한 실적의 요건을 고른 항목에 더한다. 고르기가 요건을 빠뜨리면 기준과 견주지 못한다. 더한 항목 ID들을 돌려준다."""
    if sel.get('route') not in ('LOOKUP', 'PERSONAL'):
        return []
    nodes = sel.setdefault('nodes', [])
    added = []
    for row in sel.get('credit_observations') or []:
        requirement = row.get('requirement')
        if requirement in kg.nodes and requirement not in nodes:
            nodes.append(requirement)
            added.append(requirement)
    if added:
        sel['credit_nodes_added'] = added
    return added
