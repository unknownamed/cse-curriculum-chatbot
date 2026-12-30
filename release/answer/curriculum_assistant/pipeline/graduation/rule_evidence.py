"""본인 기록 질문의 작성 입력에, 고르기가 고른 항목의 원문 근거와 과목 이수 상태를 더한다. 모델 없음.

본인 기록 질문은 근거가 값표로 바뀌므로, 값표에 없는 규정·표시·과목 묶음을 물은 질문('나 재수강 되는 거야?')은 근거가 사라진다.
supply가 그 원문과 딸린 과목마다의 이수 상태를 칸으로 만들고, by_level은 학생의 전공 과목을 편성 학년으로 나눈다.
now는 물은 요건 줄에 지금 듣는 과목의 이름을 더한다. 모두 transcript_context가 부른다."""

import re
from typing import NamedTuple

from ..rules import student_type_rules
from . import requirement_values
from . import question_focus
from . import judging
from . import my_record

# 더하는 칸의 이름
KEY = '고른 항목의 원문 내용'
COURSES = '고른 항목에 딸린 과목과 학생의 이수 상태'
LEVELS = '편성표의 학년으로 나눈 학생의 전공 과목(들은 때가 아니라 편성된 때)'
LEFT = '아직 이수하지 않은 전공필수의 편성 학년·학기'
CUT = '길이 때문에 넘기지 않은 항목'
NOW = '지금 듣는 과목(성적이 아직 없음)'

# 칸을 어떻게 쓰는지 작성 모델에 알리는 글. 판정하지 않는 학생에게는 이수 내역과 견주라고 하지 않는다
NOTE = ' "고른 항목의 원문 내용"에는 질문이 가리키는 규정·표시·과목 묶음을 원문에서 옮겨 두었다. 질문이 그것을 물으면 이것으로 답하고, 학생이 거기에 해당하는지는 "이수 내역"과 견주어 쓴다.'
NOTE_UNJUDGED = ' "고른 항목의 원문 내용"에는 질문이 가리키는 규정·표시·과목 묶음을 원문에서 옮겨 두었다. 질문이 그것을 물으면 이것으로 답한다.'
NOTE_COURSES = (
    ' "고른 항목에 딸린 과목과 학생의 이수 상태"에는 과목마다 편성표의 학년·학기와 학생이 들었는지를 적어 두었다.'
)

# 과목이 MAX_COURSES보다 많으면 학생 기록에 있는 것만, 원문이 MAX_BYTES보다 길면 뒤의 항목부터 뺀다
MAX_COURSES, MAX_BYTES = 12, 6000
KEEP = ('항목', '원문이 정한 것', '원문이 정하지 않은 것', '적용 상태', '값', '이 연도 구간의 같은 주제 조항')
OTHER_YEARS = '같은 주제를 다루는 다른 적용연도의 조항'

# 편성 학년을 물은 말('2학년 과목'). '4학년 때 들은'은 들은 때라 아니다
_LEVEL_ASK = re.compile(
    r'(?<![\d.])[1-4]\s*학년(?!도)\s*(?:[12]\s*학기\s*)?(?:에\s*)?(?:과목|전공|전필|전선|개설|열리)|(?<![\d.])[1-4]\s*-\s*[12](?![\d.])\s*(?:에|학기|과목)'
)
# 꼭 들어야 하는지 묻는 말: '안 들어도 돼?', '꼭 들어야 해?', '빼도 되지?', '필수야?'
_MUST_ASK = re.compile(
    r'(?:안|않)\s*(?:들어|이수해|수강해|신청해|해|하여)도\s*(?:되|돼|됨|된|댐|괜찮|상관|문제|졸업)|안\s*(?:들으|이수하|수강하)면\s*안\s*(?:되|돼|됨|된|댐)|(?:듣지|들지|이수하지|수강하지|하지)\s*않아도|(?:꼭|꼮|반드시|무조건|굳이|필히)\s*(?:\S+\s+){0,3}?\S*(?:들어야|이수해야|수강해야|해야|들을\s*필요|이수할\s*필요|들어|이수|필요한)|(?:필수|의무)\s*(?:야|임|인가|이야|예요|에요|이에요|인\s*(?:거|건)|과목\S{0,2}\s*(?:야|임|인가|이야|예요|에요|맞))|빼도\s*(?:되|돼|됨|괜찮)'
)
_MUST_END = re.compile(
    r'(?:들어야|이수해야|수강해야)\s*(?:되|돼|하|해|한|함|할|합|됨|댐|만)\S{0,4}\s*(?:(?:과목|거|것|건|게)\S{0,4}\s*)?(?:맞\S{0,3}|아니\S{0,3})?\s*(?:[?？!.~]|$)'
)
# 무엇을·얼마나 들어야 하는지 묻는 말: '뭘 들어야 돼?', '몇 학점 들어야 해?'
_WHICH_TAKE = re.compile(
    r'(?:뭐|뭘|머|멀|무엇|무얼|무슨|어떤|어느|언제|몇|얼마)\S*\s*(?:\S+\s+){0,3}?\S*(?:들어야|이수해야|수강해야)'
)


def _must_ask(q):
    """꼭 들어야 하는지 묻는 말인가."""
    q = str(q or '')
    return bool(_MUST_ASK.search(q) or _MUST_END.search(q) and not _WHICH_TAKE.search(q))


def _other_major(kg, *texts):
    """부전공·복수전공처럼 이 교육과정이 적용되지 않는 전공유형을 한다고 말한 글인가. '부전공 아닌데'는 아니다."""
    return any(
        not re.match(student_type_rules.NOT_TYPE, str(t)[m.end() :])
        for t in texts
        for m in re.finditer(student_type_rules.type_words(kg), str(t or ''))
    )


def _grade(c):
    return (c.get('성적') or '').strip().upper()


# ── 과목 한 줄 ──


def _when(a):
    """편성표의 (학년, 학기)를 말로: ('3학년', '1학기')."""
    year, term = str(a.get('year') or ''), str(a.get('term') or '')
    return '전 학년' if year == '전' else year.replace('.', '·') + '학년', (
        term + '학기' if re.fullmatch(r'[\d,·.]+', term) else term
    )


def _course(kg, node, courses, must=False):
    """→ ('과목명 학점·이수구분 | 편성 | 이수 상태', 이수 내역에 있는가).
    must면 아직 이수하지 않은 과목에 꼭 이수해야 하는지도 적는다('난 부전공 아닌데 그럼 안 들어도 됨?')."""
    attrs, records = node['attrs'], my_record._find(kg, node, courses)
    parts = ['%s %s' % (node['name'], question_focus._catalog(kg, node))]
    placed = []
    if attrs.get('year'):
        placed.append('전 학년' if str(attrs['year']) == '전' else '%s학년' % attrs['year'])
    if attrs.get('term'):
        placed.append('%s학기' % attrs['term'])
    if placed:
        parts.append('편성 ' + ' '.join(placed))
    states = ['%s %s학기' % (question_focus._state(c), question_focus._term(c)) for c in records]
    parts.append(' / '.join(states) or '이수 내역에 없음')
    if must and not any(_grade(c) in judging.PASS_GRADES for c in records):
        need = requirement_values.must_take(
            kg, {'학수번호': attrs.get('code'), '이수구분': attrs.get('classification')}
        )
        if any(not _grade(c) for c in records):
            need = need.replace(
                '이 과목을 이수해야 함(', '이 과목을 이수해야 함 — 지금 듣는 것을 통과하면 이 과목은 채워짐('
            )
        parts.append(need)
    return ' | '.join(x for x in parts if x), bool(records)


# ── 편성 학년으로 나눈 전공 과목: '이수한 전공선택 중 2학년 편성 과목은 몇 개' ──

_EARNED, _TAKING, _NOT_EARNED = 0, 1, 2
_RECORD_NAMES = ('이수함', '지금 듣는 과목(성적이 아직 없음)', '들었지만 학점을 얻지 못함')


class _Record(NamedTuple):
    """전공 과목 하나의 기록. 같은 과목을 여러 번 들었으면 이수함 > 지금 듣는 중 > 학점을 얻지 못함 차례로 하나만."""

    rank: int
    node: dict
    kind: str
    state: str


def by_level(kg, user, courses, result=None):
    """질문이나 질문 풀이가 편성을 말하면, 학생의 전공 과목과 아직 이수하지 않은 전공필수를 편성 학년으로 나눈 칸들. 아니면 None."""
    asked = str(user.get('질문') or '')
    if '편성' not in '%s %s' % (user.get('질문') or '', user.get('질문 풀이') or '') and not _LEVEL_ASK.search(asked):
        return None
    by_code = {n['attrs'].get('code'): n for n in kg.courses.values()}
    records = _major_records(by_code, courses)
    cells = {LEVELS: _taken_by_level(records), LEFT: _left_by_level(by_code, records, result)}
    return {k: v for k, v in cells.items() if v} or None


def _major_records(by_code, courses):
    """학생이 전공으로 들은, 편성표에 있는 과목들 {학수번호: _Record}."""
    counted_ids = {id(c) for c in requirement_values.counted(courses)}
    out = {}
    for c in courses:
        node, grade = by_code.get(c.get('학수번호')), _grade(c)
        big, small = judging._cat(c.get('이수구분'))
        if node is None or not node['attrs'].get('year') or big != '전공':
            continue
        if grade in judging.PASS_GRADES and id(c) not in counted_ids:
            continue
        rank = _EARNED if grade in judging.PASS_GRADES else _NOT_EARNED if grade else _TAKING
        if c['학수번호'] not in out or rank <= out[c['학수번호']].rank:
            out[c['학수번호']] = _Record(rank, node, small or '전공', question_focus._state(c))
    return out


def _taken_by_level(records):
    """{'2학년': {'전공선택 · 이수함': '2과목 6학점: 과목(1학기, A+), …'}}."""
    levels = {}
    for r in records.values():
        year, term = _when(r.node['attrs'])
        label = '%s · %s' % (r.kind, _RECORD_NAMES[r.rank])
        levels.setdefault(year, {}).setdefault(label, []).append(
            (r.node, _with_notes(r.node, term, r.state if r.rank != _TAKING else ''))
        )

    def summary(rows):
        credits = judging._num(sum((node['attrs'].get('credits') or 0) for node, _text in rows))
        return '%d과목 %s학점: %s' % (len(rows), credits, ', '.join(text for _node, text in rows))

    return {year: {label: summary(rows) for label, rows in labels.items()} for year, labels in sorted(levels.items())}


def _left_by_level(by_code, records, result):
    """판정이 빠졌다고 한 전공필수의 편성 학기 {'3학년': '과목(1학기), …'}. 들은 과목과 섞이지 않게 따로 준다."""
    missing = {
        judging._n(name)
        for r in (result or {}).get('요건별') or []
        if r.get('결과') == '부족'
        for name in r.get('빠진 과목') or []
    }
    levels = {}
    for code, node in by_code.items():
        if judging._n(node['name']) not in missing or not node['attrs'].get('year'):
            continue
        year, term = _when(node['attrs'])
        record, state = records.get(code), ''
        if record and record.rank == _TAKING:
            state = '지금 듣는 중'
        elif record and record.rank == _NOT_EARNED:
            state = record.state
        levels.setdefault(year, []).append(_with_notes(node, term, state))
    return {year: ', '.join(texts) for year, texts in sorted(levels.items())}


def _with_notes(node, *notes):
    return '%s(%s)' % (node['name'], ', '.join(x for x in notes if x))


# ── 고른 항목의 원문과 딸린 과목 ──


def supply(kg, sel, user, courses, asked=None, result=None):
    """작성 입력에 더할 칸들. user는 값표로 바꾸기 전의 작성 입력(근거가 든 것), asked는 값표가 이미 값을 준 물은 항목.
    asked가 있으면 있는 값을 두고 규정을 다시 풀어 쓰지 않게, 고르기가 짚은 규정의 원문('재수강 되는 거야 그거?')만 준다."""
    level = by_level(kg, user, courses, result) or {}
    picked = [i for i in sel.get('nodes') or [] if i in kg.nodes]
    if question_focus._AGAIN_MAY.search(str(user.get('질문') or '')):
        ruled = {kg.nodes[i]['name'] for i in picked if kg.nodes[i]['kind'] == '규정'}
    else:
        ruled = {kg.nodes[i]['name'] for i in sel.get('이전 학번 규정') or [] if i in kg.nodes}
    if asked and not ruled:
        return level
    names = {kg.nodes[i]['name']: i for i in picked}
    # '근거'와, 적용연도가 다른 자료의 대조용 묶음에 든 항목들
    items = [it for v in user.values() if isinstance(v, list) for it in v if isinstance(it, dict) and it.get('항목')]
    rules, cut = _within_limit(
        [r for r in _rules(kg, items, picked, names) if not asked or r.get('항목') in ruled],
    )
    out = {KEY: rules} if rules else {}
    if cut:
        out[CUT] = cut
    lines = [] if asked else _course_lines(kg, sel, user, items, names, courses, result)
    if lines:
        out[COURSES] = lines
    out.update(level)
    return out


def _rules(kg, items, picked, names):
    """고른 항목 가운데 값표가 값을 갖지 않는 것(규정·표시·권장 과목·경과조치·학생 유형)의 원문."""
    in_table = {i for ids in my_record.row_ids(kg).values() for i in ids} | {kg.by_role('grad_overview')}
    has_rule = any(kg.nodes[i]['kind'] in ('규정', '경과조치 항목') for i in picked)

    def wanted(item):
        node = names.get(item.get('항목'))
        if node is not None and node not in in_table and kg.nodes[node]['kind'] != '영역':
            return True
        return has_rule and item.get('종류') == '원문 표 대조'

    return [slim for slim in map(_slim, filter(wanted, items)) if len(slim) > 1]


def _slim(item):
    """근거 항목에서 원문이 정한 것과 값만 남긴 것."""
    out = {k: v for k, v in item.items() if k in KEEP}
    if isinstance(out.get('값'), dict):
        out['값'] = {k: v for k, v in out['값'].items() if k != OTHER_YEARS}
    if '원문이 정한 것' not in out and '원문' in item and item.get('종류') == '규정':
        out['원문'] = item['원문']
    return out


def _within_limit(rules):
    """→ (MAX_BYTES 안에 드는 앞의 항목들, 길어서 뺀 항목의 이름들)."""
    cut = []
    while rules and len(str(rules).encode('utf-8')) > MAX_BYTES:
        cut.insert(0, rules.pop().get('항목'))
    return rules, cut


def _course_lines(kg, sel, user, items, names, courses, result):
    """고른 항목에 딸린 과목마다 한 줄. 고르기가 따로 짚은 과목은 물은 항목이 이미 값을 주므로 뺀다."""
    codes = []
    for item in items:
        if item.get('항목') in names and names[item['항목']] != kg.by_role('grad_overview'):
            _codes([item.get('과목'), item.get('값 행')], codes)
    pointed = set(sel.get('courses') or [])
    nodes = [kg.courses[code] for code in codes if code in kg.courses]
    must = (
        bool(result)
        and result.get('결론') not in (None, '판정하지 않음')
        and _must_ask(user.get('질문'))
        and not _other_major(kg, user.get('질문'), user.get('질문 풀이'))
    )
    lines = [_course(kg, node, courses, must) for node in nodes if node.get('id') not in pointed]
    if len(lines) > MAX_COURSES:
        lines = [(text, taken) for text, taken in lines if taken]
    return [text for text, _taken in lines]


def _codes(value, out):
    """값 안 어디에 있든 학수번호를 나온 차례로 out에 모은다."""
    if isinstance(value, dict):
        if value.get('학수번호') and value['학수번호'] not in out:
            out.append(value['학수번호'])
        for v in value.values():
            _codes(v, out)
    elif isinstance(value, list):
        for v in value:
            _codes(v, out)


# ── 물은 요건에 드는 지금 듣는 과목 ──


def now(asked, courses, after):
    """물은 요건 줄(asked['요건'])마다 그 요건에 드는 지금 듣는 과목의 이름을 더한다(asked를 고침).
    after는 듣는 과목을 모두 통과했다고 볼 때의 (판정, 과목들). 이미 이수하고 다시 듣는 과목은 따로 적는다."""
    if not after:
        return
    taking = {c.get('학수번호') for c in courses if not str(c.get('성적') or '').strip()}
    for name, cell in ((asked or {}).get('요건') or {}).items():
        try:
            had, will = requirement_values._picked(courses, name), requirement_values._picked(after[1], name)
        except (KeyError, StopIteration):
            continue
        had_codes = {c.get('학수번호') for c in had}
        new = _taking_names(will, taking - had_codes)
        again = _taking_names(will, taking & had_codes)
        texts = [new] if new else []
        if again:
            texts.append('이미 이수했고 다시 듣는 중: %s' % again)
        if texts:
            cell[NOW] = ' / '.join(texts)


def _taking_names(courses, codes):
    """학수번호가 codes에 드는 과목들의 이름. 앞 기록과 지금 듣는 기록이 있어도 과목마다 한 번만."""
    once = {c.get('학수번호') or c.get('과목명'): c for c in courses if c.get('학수번호') in codes}
    return question_focus._names(list(once.values()))
