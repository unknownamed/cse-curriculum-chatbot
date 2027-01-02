"""성적표를 넣은 학생이 자기 기록을 묻는 질문에 대한 규칙: 들은 과목, 남은 요건, 떨어지거나 더 들었을 때, 이번 학기와 다음 학기.

대부분 order.py의 규칙 목록이 부른다. 작성 입력(user), 고르기 결과(sel), 지금까지의 질문(said), 판정 결과(judged = (요건별 판정, 이수한 과목들))를 받는다.
질문이 규칙에 맞으면 프로그램이 셈한 값을 '계산'에 넣은 작성 입력을 돌려주고, 맞지 않으면 받은 그대로 돌려준다.
no_record·fill_kind·lost_ask·level·both는 작성 입력을 만들기 전에 불려 질문의 꼴을 가리거나 고르기 결과를 고친다.
"""

import re
from typing import NamedTuple, Optional

from ..graduation import course_lists, judging, transcript_context
from ..understanding import said_courses, student_conditions
from . import area_rules, course_rules, credit_rules, follow_up_rules
from .shared import (
    ANSWER_FIRST,
    COUNT_WORDS_ALL,
    ELSE,
    GRADE_ASK,
    KIND_ONLY_QUESTION,
    KIND_WORDS,
    ONE_MORE,
    POINT,
    USUAL,
    WHAT,
    about_own_record,
    add_row,
    answer_with,
    area_key,
    bare,
    courses_in_order,
    courses_named,
    credit_sum,
    flat,
    is_judged,
    letter_grade,
    number_or_zero,
    number_text,
    requirement_rows,
    with_josa_any,
)

_RECORD = r'(?:이수\s*(?:표|내역|기록|현황|이력)|성적\s*(?:표|내역|기록|증명서)|취득\s*(?:내역|현황)|수강\s*(?:내역|이력)|이력)'

_HANDED_IN = r'(?:업로드한|업로드했|첨부한|첨부했|올린|올렸|넣은|넣었|제출한|제출했|입력한|입력했|붙여\s*넣은|붙여\s*넣었|보낸|보냈|등록한|등록했)'

_SAYS_HANDED_IN = re.compile(_HANDED_IN + r'.{0,10}?' + _RECORD + '|' + _RECORD + r'\S{0,2}\s*(?:\S+\s+)?' + _HANDED_IN)

_BY_MY_RECORD = re.compile(
    r'(?<![가-힣])(?:제|내|저의|나의|본인|본인의)\s*(?:전체\s*)?'
    + _RECORD
    + r'(?:에\s|\S{0,2}\s*(?:기준|보고|보면|보니|봐|대로|상|에서|에는|으로|로|좀|확인|판정|분석|알려))'
)

_ASKS_HOW_TO_GIVE = re.compile(
    _RECORD
    + r'\S{0,2}\s*(?:\S+\s+)?(?:올리면|넣으면|주면|보내면|첨부하면|업로드하면|입력하면|제출하면|있으면|없으면|없이|없어도)|어떻게\s*(?:넣|올|입력|첨부|업로드)|(?:어디|방법)'
)

_MY_CREDITS = re.compile(
    r'(?<![가-힣])(?:제|내|저의|나의|본인|본인의)\s+(?:지금까지\s*)?(?:(?:총|전체|전공|교양|전공\s*필수|전공\s*선택|전필|전선)\s*){0,2}(?:취득\s*(?:학점|과목)|이수\s*(?:한\s*)?(?:학점|과목)|들은\s*(?:학점|과목))'
)

_ASKS_RULE = re.compile(
    r'최소|기준|상한|최대|제한|얼마나\s*(?:들어야|이수해야)|몇\s*학점\s*(?:이상|들어야|이수해야)|해야|요건'
)


def no_record(sel, q, told):
    """'업로드한 이수표 기준으로 졸업요건 판정해 줘' — 성적표가 없는 대화에서 자기 기록을 물었는가. 물었으면 고르기 결과를 고치고 True.
    요건을 채웠는지를 물었으면 개인 판정 안내로 보내고, 그 밖의 질문은 고른 근거로 답하되 성적표가 없다는 표시를 남긴다.
    told: 학생이 과목이나 학점을 채팅으로 말한 대화인가(그 값으로 셈하는 길이 따로 있음).
    """
    if (
        sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE', 'CLARIFY', 'PERSONAL')
        or _ASKS_HOW_TO_GIVE.search(q)
        or re.search(r'친구|선배|후배|동기', q)
    ):
        return False
    if re.search(r'(?<![A-Za-z])(?:[ABCD][+0]?|F|P|S|NP)(?![A-Za-z])|(?:통과|패스)(?:로|라고)', q):
        return False  # 성적까지 말했으면 그 성적을 이수로 보는지 묻는 말이다
    given = bool(_SAYS_HANDED_IN.search(q) or _BY_MY_RECORD.search(q))
    if not given and (told or not _MY_CREDITS.search(q) or _ASKS_RULE.search(q)):
        return False
    if re.search(
        r'졸업(?!\s*논문)|판정|충족|부족|모자|남[은았는]|이수\s*(?:완료|처리|한\s*(?:걸|것|거|셈))|잡히|잡혀', q
    ):  # 요건을 채웠는지를 물음
        if sel['route'] != 'PERSONAL':
            sel['route_from'] = sel['route']
        sel.update(route='PERSONAL', list_courses=False, course_list_scope='해당없음')
        if not re.search(r'이름|뭐|무엇|어떤|몇', q):
            sel.update(cypher=None, cypher_meaning=None)
    sel['question_resolved'] = q.strip()
    sel['성적표 없이 본인 기록을 물음'] = True
    return True


def record_note(note, sel):
    """'이력에서 0학점인 필수도 완료로 잡히나' — 성적표가 없는 대화면 그 사실을 작성 입력의 '질문' 바로 뒤에 적는다."""
    if not sel.get('성적표 없이 본인 기록을 물음'):
        return note
    out = {}
    for name, value in note.items():
        out[name] = value
        if name == '질문':
            out['이 대화에 없는 것'] = (
                '학생의 성적표(이수 내역). 학생이 말하는 이수표·이력·과목은 이 대화에 들어 있지 않아, 어떤 과목을 이수했는지와 몇 학점을 취득했는지 알 수 없다고 먼저 밝힌다. 이수한 과목의 이름을 말하거나 성적표를 넣으면 그 과목으로 계산해 줄 수 있다'
            )
    return out


def taken(kg, state, call):
    """이수 내역에서 이름에 call이 들어간 과목이 하나뿐이면 그 과목의 줄."""
    word = flat(call)
    rows = [
        c
        for c in ((state or {}).get('transcript') or {}).get('courses') or []
        if len(word) >= 4 and word in flat(c.get('과목명'))
    ]
    return rows[0] if len({c.get('학수번호') for c in rows}) == 1 else None


def counted(kg, sel, judged):
    """'인정되는지 물은 과목'이 졸업 요건 어디에 들어가는지 알리는 계산 한 줄. 판정하지 않는 학생이면 None."""
    asked = sel['인정되는지 물은 과목']
    result, courses = judged
    course = next((c for c in courses if c.get('학수번호') == asked.get('학수번호')), asked)
    kind = str(course.get('이수구분') or '')
    if not was_judged(result) or not kind:
        return None
    if course.get('상태') and course['상태'] != '취득':
        return {
            '계산': '%s이 졸업 요건에 들어가는지' % course['과목명'],
            '답': '아직 들어가지 않음 — %s. 이수하면 %s 학점으로 셈' % (course['상태'], kind),
        }
    group, _dash, area = kind.partition('-')
    row = {
        '계산': '%s이 졸업 요건에 들어가는지' % course['과목명'],
        '답': '인정됨 — %s %s학점으로 졸업학점에 들어감%s'
        % (
            kind,
            number_or_zero(course.get('학점')),
            '' if group.startswith('전공') else '. 전공 학점에 들어가는 과목은 아님',
        ),
    }
    requirement = next((r for name, r in requirement_rows(result).items() if area and flat(name) == flat(area)), None)
    if requirement and requirement.get('결과') == '확인하지 못함':
        row['%s 영역을 채우는지' % area] = '원문이 정하지 않아 확인하지 못함 — ' + str(requirement.get('설명') or '')
    elif requirement:
        row['%s 영역' % area] = requirement.get('결과')
    return row


# 이수 내역을 읽고, 조건을 바꾸어 다시 판정하기
FAILED_GRADES = ('F', 'W', 'NP')


def _entry_year(judged):
    """판정에 쓴 입학연도."""
    return (judged[0].get('범위') or {}).get('입학연도')


def passed_names(judged):
    """이수한 과목 이름들."""
    if not judged:
        return set()
    return {str(c.get('과목명')) for c in judged[1] if letter_grade(c) and letter_grade(c) not in FAILED_GRADES}


def _passed_or_taking(judged):
    """이수했거나 지금 듣는 과목 이름들."""
    return {str(c.get('과목명')) for c in judged[1] if letter_grade(c) not in FAILED_GRADES}


def in_progress(judged):
    """지금 듣는(성적이 아직 없는) 과목의 줄들."""
    return [c for c in judged[1] if not letter_grade(c)] if judged else []


def _judge(kg, judged, courses):
    """judged와 같은 입학연도로 courses를 판정한 결과."""
    return judging.judge(
        kg,
        {'department': None, 'admission_year': _entry_year(judged), 'courses': courses, 'wagle_summary': {}},
    )


def judge_again(kg, judged, adds=(), passing=False):
    """같은 이수 내역에 학점(adds: (이수구분, 학점)들)을 더하거나 지금 듣는 과목을 모두 통과했다고 보고 다시 판정한 결과."""
    courses = [dict(c, 성적='P') if passing and not letter_grade(c) else c for c in judged[1]]
    courses += [
        {
            '년도': None,
            '학기': None,
            '이수구분': kind,
            '학수번호': '(가정)%d' % i,
            '과목명': '(가정) ' + kind,
            '학점': credits,
            '성적': 'P',
        }
        for i, (kind, credits) in enumerate(adds)
    ]
    return _judge(kg, judged, courses)


def judge_changed(kg, judged, adds=(), change=None):
    """같은 이수 내역에 편성표의 과목(adds)을 더하고, 지금 듣는 과목의 성적을 change로 정해 다시 판정한 결과. 더하는 과목을 지금 듣고 있으면 그 줄은 뺀다."""
    courses = [
        dict(c, 성적=change(c)) if change and not letter_grade(c) else c
        for c in judged[1]
        if not any(c.get('학수번호') == x['attrs'].get('code') and not letter_grade(c) for x in adds)
    ] + [transcript_entry(c) for c in adds]
    return _judge(kg, judged, courses)


def transcript_entry(c, grade='P'):
    """편성표의 과목을 이수 내역 한 줄로 바꾼 것."""
    a = c['attrs']
    area = re.sub(r'^\d+\.?', '', str(a.get('area') or ''))
    return {
        '년도': None,
        '학기': None,
        '이수구분': course_rules.kind_of(c) + ('-' + area if area else ''),
        '학수번호': a.get('code'),
        '과목명': c['name'],
        '학점': course_rules.credits_of(c),
        '성적': grade,
    }


def was_judged(result):
    """판정한 결과인가(판정하지 않는 학번·전공유형이면 False)."""
    return result.get('결론') != '판정하지 않음'


# 판정 결과에서 값 꺼내기
def _short_rows(result):
    """부족한 요건의 줄들."""
    return [r for r in result.get('요건별') or [] if r.get('결과') == '부족']


def _short_by(result, name):
    """그 요건에서 모자란 학점. 채웠거나 그런 요건이 없으면 0."""
    return float((requirement_rows(result).get(name) or {}).get('부족') or 0)


def total(result):
    """졸업학점 요건의 줄."""
    return next((r for r in result.get('요건별') or [] if r['요건'] == '졸업학점'), {})


def _missing_required_text(judged):
    """빠진 전공필수 과목. 판정이 적은 글 그대로('졸업논문(0학점)')."""
    return [str(x) for x in (requirement_rows(judged[0]).get('전공필수 과목') or {}).get('빠진 과목') or []]


def missing_required(judged):
    """빠진 전공필수 과목의 이름들."""
    return [re.sub(r'\([^()]*\)$', '', x) for x in _missing_required_text(judged)]


def _without_credits(name):
    """'졸업논문(0학점)' → '졸업논문'."""
    return re.sub(r'\([^()]*학점\)$', '', str(name))


def progress_text(result, name):
    """그 요건의 '들은 학점/기준학점' 글. 숫자를 읽지 못하면 ''."""
    row = requirement_rows(result).get(name) or {}
    needed = re.search(r'\d+', str(row.get('기준')))
    if not needed or not row.get('학생'):
        return ''
    return '%s/%s학점' % (re.sub(r'학점.*$', '', str(row.get('학생'))), needed[0])


def _required_text(result):
    """전공필수를 얼마나 채웠고 무엇이 남았는지의 글."""
    missing = missing_required((result, []))
    return '%s, %s' % (
        progress_text(result, '전공필수 학점'),
        '남은 과목 ' + ', '.join(missing) if missing else '9과목 모두 이수',
    )


def _credits_text(result, kind):
    """그 구분의 학점을 기준과 견준 글('42학점(기준 34학점 이상, 충족)')."""
    row = requirement_rows(result).get(kind + ' 학점') or {}
    return '%s(기준 %s, %s)' % (row.get('학생'), row.get('기준'), _met_or_short(row))


def _met_or_short(row):
    """요건 한 줄의 모자란 학점이나 판정 결과의 글('12학점 부족', '충족')."""
    return '%s학점 부족' % number_text(row['부족']) if row.get('부족') else row.get('결과')


def lacking(result):
    """부족한 요건마다 '전공 학점 12학점 모자람'·'전공필수 과목 운영체제 빠짐' 꼴의 글."""
    return [
        '%s %s'
        % (
            r['요건'],
            (
                '%s학점 모자람' % number_text(r['부족'])
                if r.get('부족')
                else ', '.join(r.get('빠진 과목') or r.get('빠진 영역') or []) + ' 빠짐'
            ),
        )
        for r in _short_rows(result)
    ]


def _liberal_room(kg, result):
    """교양을 졸업학점으로 더 셀 수 있는 학점."""
    return max(0, float(kg.nodes[kg.by_role('credit_cap')]['attrs']['value']) - float(result['학점 합계']['교양 이수']))


def _mark_excess(sel, result):
    """넘긴 학점으로 졸업 잔여학점을 채운 판정이면, 답에 학과 확인 안내를 붙이도록 표시한다."""
    if result.get('넘긴 학점으로 채운 잔여학점'):
        sel['넘긴 학점으로 셈'] = True


def _state(kg, course, judged):
    """이 과목을 '이수함'·'지금 듣는 중'·'아직 이수하지 않음' 가운데 무엇으로 보는지."""
    return course_lists._state_of(kg, course, judged[1])


PASS = re.compile(
    r'(?:이번\s*학기|지금\s*(?:듣|수강|하는)|듣고\s*있는|듣는\s*(?:거|것|과목|중)|수강\s*중)[^?.!]{0,24}?(?:다|모두|전부|까지|포함|합치|합쳐|통과|패스|따면|들으면|끝나면|넣)'
)


def _supposes_passing(said):
    """'이번 학기 과목까지 모두 통과하면'이라는 가정이 최근 두 질문에서 이어지고 있는가."""
    for before in reversed([str(x) for x in said[:-1]][-2:]):
        if PASS.search(before):
            return True
        if re.search(r'지금\s*(?:까지|기준|은)|현재|빼고|말고', before):
            return False
    return False


_ASKS_WHAT_IS_LEFT = re.compile(
    r'(?:뭘|뭐|무엇|무얼|얼마나|얼마|몇\s*학점|몇\s*과목)\S{0,2}\s*(?:를|을)?\s*(?:더|남|모자|부족|들어야|필요)|(?:남은|모자란|부족한)\s*(?:거|것|건|게|학점)'
)


def after_pass(kg, user, sel, said, judged):
    """'(이번 학기 듣는 거 다 통과하면 130 돼?) 그럼 뭘 더 들어야 해?' — 앞의 가정을 이어, 통과한 뒤에도 모자란 요건을 답에 넣는다."""
    q = str(said[-1])
    if (
        not about_own_record(sel)
        or not _supposes_passing(said)
        or not _ASKS_WHAT_IS_LEFT.search(q)
        or re.search(r'지금|현재|이번\s*학기|교양|전공|전필|전선|자유|균형|기초|확대|[1-4]\s*학년|거기|배정|표', q)
        or len(flat(q)) > 24
    ):
        return user
    then = judge_again(kg, judged, passing=True)
    lack = lacking(then)
    left = total(then).get('부족') or 0
    if not was_judged(then) or lack == lacking(judged[0]):
        return user
    how = ''
    if left and all(x.startswith(('졸업학점', '졸업 잔여학점')) for x in lack):
        how = _how_to_fill(kg, then, left)
        sel['넘긴 학점으로 셈'] = True
    row = {
        '계산': '지금 듣는 과목을 모두 통과한 뒤에 더 채워야 하는 것(앞 질문의 가정을 이음)',
        '답': (
            '더 채울 것 없음 — 확인한 요건은 모두 채움'
            if not lack
            else '졸업학점은 %s — 모자란 요건: %s%s'
            % ('%s학점 더 필요' % number_text(left) if left else '채움', ', '.join(lack), how)
        ),
        '참고(지금 듣는 과목을 빼면)': '졸업학점 %s학점 모자람' % number_text(total(judged[0]).get('부족') or 0),
    }
    return add_row(
        user,
        row,
        '%s — 앞 질문처럼 지금 듣는 과목을 모두 통과한다고 보고 더 채워야 하는 것을 묻는다. %s'
        % (q.strip(), ANSWER_FIRST),
    )


def _how_to_fill(kg, result, left):
    """졸업학점만 left학점 모자랄 때 무엇으로 채우면 되는지의 글."""
    room = _liberal_room(kg, result)
    return '. 이 %s학점은 자유선택이나 전공 과목으로 채우면 됨%s' % (
        number_text(left),
        ('(교양은 42학점까지 인정되므로 %s학점까지만)' % number_text(room) if room < left else '(교양 과목으로도 됨)'),
    )


def one_more(kg, user, sel, said, judged):
    """'전공 하나 더 듣는 걸로도 되나요?' — 과목 이름 없이 구분과 개수만 말한 가정. 3학점 과목으로 보고 다시 판정한 결과를 답에 넣는다."""
    q = str(said[-1])
    m = ONE_MORE.search(q)
    if (
        not m
        or not about_own_record(sel)
        or courses_in_order(kg, q)
        or not re.search(r'되|돼|채워|충족|졸업|끝|몇|얼마|면\s*(?:요)?\s*[?？.]*\s*$', q[m.end() :])
        or re.search(r'필수|전필', q)
    ):
        return user
    count = COUNT_WORDS_ALL.get(m[2]) or int(m[2])
    kind = '교양' if '교양' in m[1] else '자유선택' if '자' in m[1] else '전공'
    counted_as = {'전공': '전공선택', '교양': '확대교양', '자유선택': '자유선택'}[kind]
    passing = _supposes_passing(said) or bool(PASS.search(q))
    before = judge_again(kg, judged, passing=passing)
    after = judge_again(kg, judged, [(counted_as, 3 * count)], passing=passing)
    if not was_judged(after):
        return user
    lack = lacking(after)
    row = {
        '계산': '%s%s %d과목(3학점짜리로 보면 %d학점)을 더 들었을 때'
        % ('지금 듣는 과목을 모두 통과하고(앞 질문의 가정을 이음) ' if passing else '', kind, count, 3 * count),
        '답': (
            '됨 — 확인한 요건을 모두 채움(졸업 확정은 아님)'
            if not lack
            else '아직 모자람 — 남는 것: ' + ', '.join(lack)
        )
        + '. 졸업학점은 %s → %s' % (total(before).get('학생'), total(after).get('학생'))
        + ('(기준 %s)' % total(after).get('기준')),
        '과목이 3학점이 아니면': '학점만큼 달라짐',
    }
    _mark_excess(sel, after)
    free = requirement_rows(after).get('졸업 잔여학점')
    if free and free.get('결과') == '충족':
        row['그때의 졸업 잔여학점'] = '충족 — ' + str(free.get('학생'))
        user = _without_free_row(user)
    return add_row({k: ([] if k == '계산' else v) for k, v in user.items()}, row, '%s — %s' % (q.strip(), ANSWER_FIRST))


def _without_free_row(user):
    """'물은 항목'에서 졸업 잔여학점의 지금 값을 뺀 작성 입력. 더 들으면 채워지는 요건을 부족하다고 옮기지 않게 한다."""
    asked = user.get('물은 항목')
    if not isinstance(asked, dict) or not isinstance(asked.get('요건'), dict):
        return user
    rows = {k: v for k, v in asked['요건'].items() if k != '졸업 잔여학점'}
    return dict(user, **{'물은 항목': dict(asked, 요건=rows)})


def with_both(kg, user, sel, said, judged):
    """'(필라테스까지 넣으면 균형교양 다 차?) 총 학점은요?' — 앞에서 가정한 과목까지 넣은 총 학점과 성적표만의 총 학점을 함께 답에 넣는다."""
    q = str(said[-1])
    supposed = (user.get('물은 항목') or {}).get('가정한 결과') if isinstance(user.get('물은 항목'), dict) else None
    if len(said) < 2 or not re.fullmatch(
        r'(?:그럼|그러면|근데)?(?:총|전체|졸업|인정)?학점(?:은|도|이)?(?:그럼|그러면|요|어떻게|몇|얼마|어케|돼|되|나|야|이야|가|까지)*[?？.~]*',
        flat(q),
    ):
        return user
    if not supposed:
        return _total_with_supposed_before(kg, user, said, judged)
    if len(supposed) != 1:
        return user
    changed = supposed[0].get('바뀌는 요건')
    m = re.search(
        r'지금 ([\d.]+)학점.*?가정하면 ([\d.]+)학점(?:\(([^)]*)\))?',
        str((changed or {}).get('졸업학점') if isinstance(changed, dict) else ''),
    )
    if not m:
        return user
    names = ', '.join(str(x).split(':')[0] for x in supposed[0].get('가정') or [])
    return add_row(
        user,
        {
            '계산': '%s까지 넣은 총 인정 학점' % names,
            '답': '%s까지 넣으면 %s학점(%s), 성적표만으로는 %s학점' % (names, m[2], m[3] or '', m[1]),
        },
        '%s — 앞 질문처럼 %s까지 넣었을 때의 총 인정 학점을 묻는다. "계산"의 두 값을 모두 쓴다' % (q.strip(), names),
    )


def _total_with_supposed_before(kg, user, said, judged):
    """고르기가 앞 질문의 가정을 잇지 못했을 때, 앞 질문에서 과목을 읽어 그 과목까지 넣은 총 학점을 답에 넣는다."""
    names = said_courses.supposed(kg, str(said[-2]), [])
    columns = [
        next((c['attrs'] for c in kg.courses.values() if c['attrs'].get('name_printed') == n), None) for n in names
    ]
    if not names or not all(columns) or any(str(c.get('과목명')) in names for c in judged[1]):
        return user
    adds = [(str(a.get('classification') or ''), float(a.get('credits') or 0)) for a in columns]
    now, then = total(judge_again(kg, judged)), total(judge_again(kg, judged, adds))
    if not all(kind for kind, _credits in adds) or not now or not then or now.get('학생') is None:
        return user
    what = ', '.join(names)
    return add_row(
        {k: v for k, v in user.items() if k != '물은 항목'},
        {
            '계산': '%s까지 넣은 총 인정 학점' % what,
            '답': '%s까지 넣으면 %s학점, 지금은 %s학점(졸업 기준 %s)'
            % (what, str(then['학생']).replace('학점', ''), str(now['학생']).replace('학점', ''), then.get('기준')),
        },
        '%s — 앞 질문처럼 %s까지 넣었을 때의 총 인정 학점을 묻는다. "계산"의 값을 쓴다' % (str(said[-1]).strip(), what),
    )


def as_credits(kg, user, sel, said, judged):
    """'(총 몇 과목 더?) 학점으로 치면요?' — 바로 앞에서 센 남은 과목의 최소 학점을 답에 넣는다."""
    if (
        len(said) < 2
        or not re.fullmatch(
            r'(?:그럼|그러면|그거)?학점으로(?:치면|는|하면|따지면|환산하면|계산하면|보면)?(?:요|몇|얼마|는요)?\S{0,8}[?？.~]*',
            flat(said[-1]),
        )
        or not re.search(r'몇\s*(?:과목|개)', str(said[-2]))
    ):
        return user
    short = _short_rows(judged[0])
    if any(r.get('부족') for r in short):
        return user  # 모자란 학점이 따로 있으면 판정이 셈한 값으로 답한다
    credits = _credits_of_missing(kg, short)
    if not credits:
        return user
    least_credits = sum(float(re.match(r'[\d.]+', v)[0]) for v in credits.values())
    return add_row(
        user,
        {
            '계산': '더 들어야 하는 과목의 학점',
            '답': '최소 %s학점 — %s'
            % (number_text(least_credits), ', '.join('%s %s' % pair for pair in credits.items())),
        },
        '%s — 앞에서 말한 더 들어야 하는 과목을 학점으로 세면 몇 학점인지 묻는다. %s'
        % (str(said[-1]).strip(), ANSWER_FIRST),
    )


def _credits_of_missing(kg, short):
    """부족한 요건의 빠진 과목·영역마다의 학점 글 {이름: '3학점'}. 편성표에서 찾지 못하는 것이 있으면 None."""
    by_name, credits = course_rules.by_name(kg), {}
    for name in (_without_credits(x) for r in short for x in r.get('빠진 과목') or []):
        if name not in by_name:
            return None
        credits[name] = '%s학점' % number_text(by_name[name]['attrs'].get('credits'))
    for area in (a for r in short if r['요건'] == '균형교양 영역' for a in r.get('빠진 영역') or []):
        in_area = [
            float(c['attrs']['credits'])
            for c in kg.courses.values()
            if c['attrs'].get('classification') == '균형교양'
            and _area_letters(c['attrs'].get('area')) == _area_letters(area)
            and c['attrs'].get('credits')
        ]
        if not in_area:
            return None
        credits['%s 영역 1과목' % area] = '%s~%s학점(과목마다 다름)' % (
            number_text(min(in_area)),
            number_text(max(in_area)),
        )
    return credits


def _area_letters(area):
    """영역 이름에서 가운뎃점과 빈칸을 뺀 글."""
    return flat(re.sub(r'[·ㆍ・]', '', str(area)))


def how_many(kg, user, sel, said, judged):
    """'졸업하려면 과목 몇 개 더 들어야돼?' — 빠진 과목과 영역을 0학점 과목까지 세어 답에 넣는다. 모자란 학점이 따로 있으면 과목 수로 말할 수 없어 두고 간다."""
    q = str(said[-1])
    if (
        not about_own_record(sel)
        or not re.search(r'(?:몇\s*(?:과목|개)|과목\s*(?:을|이|은)?\s*몇)', q)
        or not re.search(r'더|남', q)
        or re.search(r'교양|전공|전필|전선|영역|균교|기교|자유|학년|학기|면\s', q.replace('하려면', ''))
    ):
        return user
    short = _short_rows(judged[0])
    if not short or any(r.get('부족') for r in short):
        return user
    if not all(r.get('빠진 과목') or r['요건'] == '균형교양 영역' for r in short):
        return user
    missing = [str(x) for r in short for x in r.get('빠진 과목') or []] + [
        str(a) + ' 영역 1과목' for r in short if r['요건'] == '균형교양 영역' for a in r.get('빠진 영역') or []
    ]
    if not missing:
        return user
    return add_row(
        user,
        {
            '계산': '졸업까지 더 이수해야 하는 과목 수',
            '답': '%d과목 — %s' % (len(missing), ', '.join(missing)),
            '참고': '0학점 과목도 꼭 이수해야 하므로 과목 수에 넣음',
        },
        '%s — %s' % (q.strip(), ANSWER_FIRST),
    )


_ABOUT_PLAN = re.compile(r'배정|배분|표(?:에는|에|에선|에서)|들으라고|듣는\s*걸로|돼\s*있|되어\s*있')


def yearly_plan(kg):
    """16쪽 배분표의 졸업학점 총계 {(학년, 학기): 학점}. 표가 없으면 빈 것."""
    claims = kg.claims.get('I.TERM_PLAN') if kg.nodes.get('I.TERM_PLAN') else None
    for claim in claims or []:
        totals = re.search(r'학기별 졸업학점 배분 총계\(([^)]*)\)', str(claim.get('세부')))
        if totals:
            return {
                (int(grade), term): int(credits)
                for grade, by_term in re.findall(r'([1-4])학년 ([\d·]+)', totals[1])
                for term, credits in enumerate(by_term.split('·'), 1)
            }
    return {}


def against_plan(kg, user, sel, said, judged):
    """'(표에는 1학년 때 몇 학점?) 그럼 난 거기서 얼마나 모자라?' — 배분표의 그 학년 학점과 그 학년에 들은 학점을 견주어 답에 넣는다."""
    q = str(said[-1])
    plan = yearly_plan(kg)
    if (
        not plan
        or not about_own_record(sel)
        or len(said) < 2
        or not _ABOUT_PLAN.search(str(said[-2]))
        or not re.search(r'모자|부족|남|채웠|넘', q)
    ):
        return user
    m = re.search(r'([1-4])\s*학년', q) or re.search(r'([1-4])\s*학년', str(said[-2]))
    entered = _entry_year(judged)
    if not m or not entered or re.search(r'학기', str(said[-2]) + q):
        return user
    grade, entered = int(m[1]), int(entered)
    need = plan[(grade, 1)] + plan[(grade, 2)]
    that_year = [c for c in judged[1] if str(c.get('년도')) == str(entered + grade - 1)]
    if not that_year or any(str(c.get('년도') or '').isdigit() and int(c['년도']) < entered for c in judged[1]):
        return user
    passed = sum(float(c.get('학점') or 0) for c in that_year if letter_grade(c) in judging.PASS_GRADES)
    taking = sum(float(c.get('학점') or 0) for c in that_year if not letter_grade(c))
    compared = _against_need(passed, need)
    if taking:
        compared = '지금 듣는 과목까지 모두 통과하면 %s, 지금까지 딴 것만으로는 %s' % (
            _against_need(passed + taking, need),
            compared,
        )
    return add_row(
        {k: v for k, v in user.items() if k != '그래프 조회'},
        {
            '계산': '%d학년에 배분된 학점(16쪽 표)과 %d학년에 들은 학점의 비교' % (grade, grade),
            '답': '표에는 %d학점. %s' % (need, compared),
            '참고': '표의 학점은 배분 계획이고 졸업 요건은 아님',
        },
        '%s — 배분표의 %d학년 학점과 내가 %d학년에 들은 학점을 견주어 묻는다. %s'
        % (q.strip(), grade, grade, ANSWER_FIRST),
    )


def _against_need(credits, need):
    """들은 학점이 배분된 학점보다 모자라는지의 글."""
    if credits < need:
        compared = '%s학점 모자람' % number_text(need - credits)
    elif credits > need:
        compared = '모자라지 않음' + '(%s학점 더 들음)' % number_text(credits - need)
    else:
        compared = '모자라지 않음'
    return '%s학점이라 %s' % (number_text(credits), compared)


_YEAR_TERM = re.compile(r'([1-4])\s*학년\s*([12])\s*학기')


def not_yet(kg, user, sel, said, judged):
    """'(3학년 2학기 전공 중에 안 들은 거) 4학년 1학기꺼는' — 그 학기에 편성된 전공 가운데 이수하지 않은 과목을 답에 넣는다."""
    q, read = str(said[-1]), str(sel.get('question_resolved') or '')
    m = _YEAR_TERM.search(q)
    if (
        not m
        or sel.get(transcript_context.TARGET_KEY) != transcript_context.OWN
        or not re.search(r'(?:이수하지|듣지)\s*않은|안\s*들은|미이수', read)
        or '전공' not in read
        or not re.search(r'편성|개설', read)
        or any(course_lists.MIXED in b for b in (user, user.get('물은 항목')) if isinstance(b, dict))
        or not was_judged(judged[0])
    ):
        return user
    grade, term = m[1], m[2]
    kinds = _major_kinds(*_kinds_named(q + read))
    pool = [
        c
        for c in kg.courses.values()
        if c['attrs'].get('classification') in kinds
        and grade in str(c['attrs'].get('year')).split('.')
        and term in re.findall(r'\d', str(c['attrs'].get('term') or ''))
    ]
    if not pool:
        return user
    names = {kind: [] for kind in kinds}
    for course in pool:
        state = _state(kg, course, judged)
        if state != '이수함':
            names[course['attrs']['classification']].append(
                course['name'] + ('(지금 듣는 중)' if '중' in state else '')
            )
    count = sum(map(len, names.values()))
    what = kinds[0] if len(kinds) == 1 else '전공'
    return add_row(
        user,
        {
            '계산': '%s학년 %s학기에 편성된 %s 과목 가운데 아직 이수하지 않은 것' % (grade, term, what),
            '답': (
                '%d과목 — %s' % (count, ' / '.join('%s: %s' % (k, ', '.join(v) or '없음') for k, v in names.items()))
                if count
                else '없음 — 편성된 %d과목을 모두 이수함' % len(pool)
            ),
        },
        '%s — %s학년 %s학기에 편성된 %s 과목 가운데 내가 아직 이수하지 않은 과목을 묻는다. "계산"의 과목을 빠짐없이 쓴다'
        % (q.strip(), grade, term, what),
    )


def _kinds_named(text):
    """글이 (전공필수를, 전공선택을) 말하는가."""
    return bool(re.search(r'전공\s*필수|전필', text)), bool(re.search(r'전공\s*선택|전선', text))


def _major_kinds(required, elective):
    """전공필수와 전공선택 가운데 하나만 말했으면 그것만, 아니면 둘 다."""
    if required != elective:
        return ['전공필수'] if required else ['전공선택']
    return ['전공필수', '전공선택']


def must_done(kg, user, sel, said, judged):
    """'전필 다 들음?' — 빠진 전공필수를 지금 듣는 과목과 듣지 않은 과목으로 나눠 답에 넣는다."""
    q = str(said[-1])
    if (
        not re.search(r'(?:전필|전공\s*필수)(?:\s*과목)?(?:은|는|을|를)?\s*(?:다|모두|전부)\s*(?:들|이수|끝|했|채)', q)
        or not about_own_record(sel)
        or re.search(r'면|학년|학기|몇', q)
    ):
        return user
    by_name = course_rules.by_name(kg)
    missing = [_without_credits(x) for x in _missing_required_text(judged)]
    if any(name not in by_name for name in missing):
        return user
    taking = [name for name in missing if '중' in _state(kg, by_name[name], judged)]
    rest = [name for name in missing if name not in taking]
    if not taking:
        return user
    return add_row(
        user,
        {
            '계산': '전공필수 과목을 모두 이수했는지',
            '답': '아직 모두는 아님 — %s지금 수강 중%s'
            % (
                with_josa_any(', '.join(taking), '은', '는') + ' ',
                (
                    ', %s 듣지 않음' % with_josa_any(', '.join(rest), '은', '는')
                    if rest
                    else '이고, 통과하면 전공필수를 모두 이수함'
                ),
            ),
        },
        '전공필수 과목을 모두 이수했는지 묻는다. ' + ANSWER_FIRST,
    )


def same_one(kg, user, sel, said, judged):
    """'(현장실습4는 몇 주?) 제가 3학년 1학기에 한 것도 그 과목이에요?' — 그 학기에 이수한, 이름이 비슷한 과목이 같은 과목인지 답에 넣는다."""
    q = str(said[-1])
    m = _YEAR_TERM.search(q)
    entered = _entry_year(judged)
    if (
        not m
        or not entered
        or not re.search(r'(?:그|이|같은)\s*(?:과목|거|것)\s*(?:이에요|예요|인가|맞|이야|임|이죠|인지|야)', q)
    ):
        return user
    word = next(
        (str(x.get('과목 언급')) for x in sel.get('물은 것') or [] if isinstance(x, dict) and x.get('과목 언급')), None
    )
    course = next((c for c in kg.courses.values() if word and flat(c['name']) == flat(word)), None)
    if not course:
        return user
    grade, term, code = m[1], m[2], course['attrs'].get('code')
    without_number = re.sub(r'\d+$', '', flat(course['name']))
    year = str(int(entered) + int(grade) - 1)
    alike = [
        x
        for x in judged[1]
        if str(x.get('년도')) == year
        and str(x.get('학기')).startswith(term)
        and without_number in flat(x.get('과목명'))
    ]
    if len(alike) != 1:
        return user
    took = alike[0]
    same = took.get('학수번호') == code or flat(took.get('과목명')) == flat(course['name'])
    return add_row(
        {k: v for k, v in user.items() if k != '그래프 조회'},
        {
            '계산': '%s학년 %s학기에 이수한 과목이 %s인지' % (grade, term, course['name']),
            '답': (
                '맞음 — %s(%s)' % (course['name'], code)
                if same
                else '아님 — %s학년 %s학기에 이수한 과목은 %s(%s)이고, %s(%s)와 다른 과목'
                % (grade, term, took['과목명'], took.get('학수번호'), course['name'], code)
            ),
        },
        '%s — %s' % (q.strip(), ANSWER_FIRST),
    )


def named_rows(user, sel):
    """'팀워크는?' — 조회한 과목을 이수 여부로 나눈 칸에, 무엇으로 조회했는지를 함께 적는다."""
    condition = str(sel.get('cypher_meaning') or '').strip()
    asked = user.get('물은 항목')
    if not condition or not isinstance(asked, dict):
        return user
    for box in (user, asked):
        by_state = box.get(course_lists.MIXED)
        if isinstance(by_state, dict) and '조회한 조건' not in by_state:
            named = dict(box, **{course_lists.MIXED: {'조회한 조건': condition, **by_state}})
            return named if box is user else dict(user, **{'물은 항목': named})
    return user


_TRAIT_IN_QUERY = re.compile(
    r"c\.(주핵심역량|부핵심역량|핵심역량|주전공능력|부전공능력|로드맵배치전공능력|표시)\s*=\s*'([^']+)'|'([^']+)'\s+IN\s+c\.(핵심역량|부전공능력|표시)"
)


def zero(kg, user, sel, q):
    """'(핵심역량이 의사소통인 전공) 글로벌은요?' — 역량·능력 하나로 조회한 결과가 0줄이면 그런 과목이 없다는 것과, 편성표에 적힌 값들을 답에 넣는다."""
    result, cypher = sel.get('cypher_result') or {}, str(sel.get('cypher') or '')
    m = _TRAIT_IN_QUERY.search(cypher)
    if (
        not m
        or not result
        or '오류' in result
        or result.get('경고')
        or result.get('결과 수') != 0
        or re.search(r'\bOR\b', cypher)
        or len(re.findall(r'\bAND\b', cypher)) > 1
    ):
        return user
    column, value = (m[1], m[2]) if m[1] else (m[4], m[3])
    label = {
        '주핵심역량': '핵심역량',
        '주전공능력': '주 전공능력',
        '부전공능력': '부 전공능력',
        '로드맵배치전공능력': '이수체계도의 전공능력',
    }.get(column, column)
    where = '전공 편성표(17~18쪽)' if '전공' in cypher or column != '핵심역량' else '편성표'
    printed = {str(x) for c in kg.courses.values() for f in c.get('facts') or [] for x in _values(f)}
    if value not in printed and column != '로드맵배치전공능력':
        return user  # 자료에 없는 말로 조회한 것은 0줄이라도 '없다'고 하지 않음
    in_column = sorted(
        {
            str(x)
            for c in course_rules.majors(kg)
            for f in c.get('facts') or []
            if flat(f.get('label')).startswith(flat(label))
            for x in _values(f)
            if x
        }
    )
    row = {
        '계산': '%s에서 %s이 %s인 과목' % (where, label, value),
        '답': '없음(0과목) — %s에 %s이 %s로 적힌 과목이 없음' % (where, label, value),
    }
    if in_column:
        row['%s에 적힌 %s' % (where, label)] = in_column
    return add_row(
        user, row, '%s — %s이 %s인 과목이 있는지, 있으면 들었는지 묻는다. %s' % (q.strip(), label, value, ANSWER_FIRST)
    )


def _values(fact):
    """원문 칸 하나의 값들."""
    return fact['value'] if isinstance(fact.get('value'), list) else [fact.get('value')]


_SUPPOSES_TAKEN = re.compile(r'(?:들었|이수했|수강했|들은)(?:으면|다면|다고\s*치면|상태면|거면)')


def left_term(kg, user, sel, said):
    """'(고급자료구조 컴구 알고리즘 소공 들었으면 뭐 남음?) 남은거 중에 1학기에 들을 수 있는 건' — 앞에서 들었다고 한 과목을 뺀 전공필수 가운데 그 학기에 열리는 것을 답에 넣는다."""
    q = str(said[-1])
    m = re.search(r'([12])\s*학기', q)
    if (
        not m
        or not re.search(r'남은|나머지|안\s*들은|(?:그|이)\s*중', q)
        or re.search(r'학년', q)
        or not re.search(r'전공\s*필수|전필', str(sel.get('question_resolved') or '') + ' '.join(map(str, said[-5:])))
    ):
        return user
    term = m[1]
    had = _said_taken(kg, said)
    by_name = said_courses._index(kg)[1]
    if not any(by_name[n]['attrs'].get('classification') == '전공필수' for n in had):
        return user
    rest = [c for c in kg.courses.values() if c['attrs'].get('classification') == '전공필수' and c['name'] not in had]
    opening = [c['name'] for c in rest if course_lists._opens(c, int(term))]
    return add_row(
        {k: v for k, v in user.items() if k not in ('그래프 조회', '계산')},
        {
            '계산': '들었다고 말씀하신 %s을 뺀 전공필수 가운데 %s학기에 열리는 과목' % ('·'.join(had), term),
            '답': ', '.join(opening) or '없음',
            '남은 전공필수 전체': ['%s(%s학기)' % (c['name'], c['attrs'].get('term')) for c in rest],
        },
        '%s — 남은 전공필수 가운데 %s학기에 들을 수 있는 과목을 묻는다. "계산"의 답에 있는 과목만 답한다'
        % (q.strip(), term),
    )


def _said_taken(kg, said):
    """앞 질문에서 '들었으면'이라고 한 과목 이름들. 없으면 이미 들었다고 말한 과목 이름들."""
    names = []
    for before in map(str, said[:-1]):
        for m in _SUPPOSES_TAKEN.finditer(before):
            clause = re.split(r'[.!?\n]', before[: m.start()])[-1]
            names += [n for n in said_courses._items(kg, clause) or [] if n not in names]
    if names:
        return names
    told = said_courses.told(kg, [str(x) for x in said])
    return list(told[0]) if told else []


# 넘긴 학점으로 남은 졸업학점을 채울 수 있는지
_FILL_VERB = r'(?:채우|채워|채울|때우|때워|떼우|떼워|메꾸|메꿔|메우|메워|퉁|대신|대체|돌리|돌려)'

_FILL_WITH = re.compile(
    r'(?<!복수)(?<!부)(?<!타)(?<!학과 )(?<!학과)(?<!과 )(전공|전선|교양|자유\s*선택)(?!\s*(?:필수|이\s|은\s|는\s|가\s|(?:을|를)(?!\s*더\s*(?:들|듣|이수))))[^?.!,]{0,16}?'
    + _FILL_VERB
    + r'[^?.!]{0,6}?(?:되|돼|됨|가능|괜찮|도\s*[?？]|수\s*있|안\s*(?:되|돼))'
)

_WITH_THIS_TOO = re.compile(
    r'^(?:그럼|그러면|아니면|근데)?(전공|전선|교양|자유선택)(?:과목)?(?:으로는|으로도|으로|은|는|도)(?:안?(?:되|돼|됨|된|가능)\S{0,4}|요|채워\S{0,4}|때워\S{0,4})?[?？.~]*$'
)

_ABOUT_GRADUATION = re.compile(r'졸업\s*(?:잔여|까지|학점|요건)|잔여\s*학점|자유\s*선택|130')

_OTHER_REQUIREMENT_LEFT = re.compile(
    r'(?:교양|균형|기초|확대|전공\s*필수|전필|영역)\S{0,3}\s*(?:학점|과목|요건)?\S{0,2}\s*(?:\d+학점\S?\s*)?(?:부족|모자란|잔여|미이수|빠진)'
)

_LEFT_CREDITS_WITH = re.compile(
    r'(?:남은|모자란|부족한|나머지|잔여)\s*(?:졸업\s*)?(?:학점|거|잔여)\S{0,2}\s*(?:\S+\s+)?(전공|전선|교양)\s*(?:과목)?(?:으로|로|을|를)?\s*더?\s*(?:들어도|들으면|듣는|이수해도|이수하면)[^?.!,]{0,8}?(?:인정|되|돼|괜찮|상관)'
)


def fill_kind(q, said, read):
    """'전공 더 듣는 걸로 때워도 됨?' → '전공'. 모자란 졸업학점을 무엇으로 채워도 되는지 물었으면 그 구분(전공·교양·자유선택), 아니면 None."""
    more = _LEFT_CREDITS_WITH.search(q)
    if more:
        return _major_or_liberal(more[1])
    if re.search(r'(?:전공|전선|교양)\S{0,3}\s*(?:하나도\s*)?(?:안|못)\s*(?:듣|들)', q):
        return None  # '전공 안 듣고 졸업학점 채울 수 있나'는 전공으로 채운다는 말이 아니다
    m = _FILL_WITH.search(q)
    kinds = set(re.findall(r'전공|전선|교양|자유\s*선택|균교|전필', q))
    # '자유선택 18학점 남은 거 전선으로 채워도' — 채울 자리가 자유선택
    into_free = re.search(
        r'자유\s*선택[^?.!]{0,16}?(?:남|모자|부족|비|학점|자리)[^?.!]{0,12}?(전공|전선|교양)\s*(?:과목|학점)?(?:으로|로)',
        q,
    )
    if m and into_free and len(kinds) == 2:
        return _major_or_liberal(into_free[1])
    if m and len(kinds) > 1:
        return None
    if not m:
        m = _WITH_THIS_TOO.match(flat(q))
        if (
            not m
            or len(said) < 2
            or not (
                _FILL_WITH.search(str(said[-2]))
                or _LEFT_CREDITS_WITH.search(str(said[-2]))
                or _WITH_THIS_TOO.match(flat(said[-2]))
            )
        ):
            return None
    if not (
        _ABOUT_GRADUATION.search(read) or len(said) > 1 and _LEFT_CREDITS_WITH.search(str(said[-2]))
    ) or _OTHER_REQUIREMENT_LEFT.search(read.replace('졸업 잔여', '졸업')):
        return None
    return {'전공': '전공', '전선': '전공', '교양': '교양'}.get(flat(m[1]), '자유선택')


def _major_or_liberal(word):
    """'전공'·'전선'·'교양'을 전공과 교양으로."""
    return '교양' if word == '교양' else '전공'


class _Gap(NamedTuple):
    """졸업까지 모자란 학점과 지금 가진 학점. 학생이 말하지 않아 모르는 값은 None."""

    what: str  # 모자란 학점을 부르는 글
    left: Optional[float] = None
    liberal: Optional[float] = None
    major: Optional[float] = None
    other: tuple = ()  # 졸업학점 말고 모자란 요건


def fill(kg, user, sel, said, judged):
    """'(졸업까지 몇 학점 더?) 전공 더 듣는 걸로 때워도 됨?'·'교양으로는?' — 모자란 졸업학점을 물은 구분(sel의 '채울 구분')으로 채울 수 있는지와 그 한도를 답에 넣는다."""
    kind = sel.get('채울 구분')
    if not kind:
        return user
    need = {k: float(v) for k, v in student_conditions.need_of(kg).items() if v is not None}
    cap = float(kg.nodes[kg.by_role('credit_cap')]['attrs']['value'])
    supposed = None
    if judged:
        if not is_judged(judged):
            return user
        passing = _supposes_passing(said)
        result = judge_again(kg, judged, passing=True) if passing else judged[0]
        supposed = _supposed_before(kg, sel, judged)
        if supposed:
            result, passing = supposed
        if not _short_by(result, '졸업 잔여학점'):
            return _fill_when_full(kg, user, sel, (result, judged[1]), kind)
        gap = _gap_on_record(result, passing)
    else:
        gap = _gap_in_talk(said, need, cap)
        if not gap:
            return user
    if kind == '자유선택':
        text = '됨 — %s은 자유선택 과목으로 채움' % gap.what
    elif kind == '전공':
        text = _fill_with_major(need, gap)
    else:
        text = _fill_with_liberal(need, cap, gap)
    if supposed:  # 가정한 것은 '계산' 칸에 이미 적었다
        text = text.replace(supposed[1], '')
    sel['넘긴 학점으로 셈'] = True
    other = list(gap.other)
    apart = [x for x in other if _in_other_group(x, kind)]
    if apart and text.startswith('됨') and re.search(r'전부|모두|다\s|몽땅|싹|올인|만\s*(?:들|채)', str(said[-1])):
        text = '전부는 안 됨 — %s은 %s으로 채울 수 있지만(%s), %s은 그 요건에 맞는 과목으로 따로 채워야 함' % (
            gap.what,
            kind,
            text[4:],
            ', '.join(re.sub(r'\s*(?:모자람|빠짐)$', '', x) for x in apart),
        )
        other = [x for x in other if x not in apart]
    if text.startswith('됨 — ') and kind != '자유선택':
        text = '됨 — %s 과목으로 채울 수 있음. %s' % (kind, text[4:])
    return answer_with(
        {k: v for k, v in user.items() if k != '앞 대화'},  # 앞 답의 말을 따라가 계산과 다르게 답하지 않게 한다
        '%s을 %s 과목으로 채울 수 있는지' % (gap.what, kind),
        text,
        '졸업까지 모자란 학점을 %s으로 채워도 되는지 묻는다' % kind,
        이와_별도로_모자란_요건=other,
    )


def _supposed_before(kg, sel, judged):
    """앞 질문들에서 가정한 과목을 넣은 (판정, 무엇을 가정했는지). 가정한 것이 없으면 None."""
    from ..graduation import situation
    from . import carried_rules

    before = situation.before_this(sel)
    if not before or before.less or before.areas:
        return None
    state = carried_rules.from_situation(kg, before)
    result = carried_rules.judged_then(kg, judged, state)
    return (result, '앞에서 말한 대로 %s까지 들으면 ' % state.text()) if is_judged((result, judged[1])) else None


def _fill_when_full(kg, user, sel, judged, kind):
    """졸업 잔여학점이 이미 찬 학생의 답."""
    row = credit_rules.fill_with(kg, judged, kind)
    if not row:
        return user
    sel['넘긴 학점으로 셈'] = True
    return answer_with(
        user,
        row['계산'],
        str(row['답']).replace('. ' + USUAL, '').replace(USUAL, ''),
        '남은 졸업학점을 %s으로 채워도 되는지 묻는다' % kind,
        별도로_모자란_요건=row.get('졸업학점과 별도로 아직 모자란 요건'),
    )


def _gap_on_record(result, passing):
    """성적표의 판정에서 읽은 모자란 학점. passing은 지금 듣는 과목을 통과한다고 보았는지, 또는 무엇을 가정했는지의 글."""
    left = _short_by(result, '졸업 잔여학점')
    return _Gap(
        what='%s모자란 졸업 잔여학점 %s학점'
        % (passing if isinstance(passing, str) else '지금 듣는 과목을 모두 통과하면 ' if passing else '', number_text(left)),
        left=left,
        liberal=float(result['학점 합계']['교양 이수']),
        major=float(result['학점 합계']['전공']),
        other=tuple(x for x in lacking(result) if not x.startswith(('졸업학점', '졸업 잔여학점'))),
    )


def _gap_in_talk(said, need, cap):
    """성적표가 없을 때, 앞의 세 질문에서 말한 구분별 학점으로 셈한 모자란 학점. 모자라지 않으면 None."""
    recent = reversed([str(x) for x in said[:-1]][-3:])
    told = next((t for t in map(credit_rules.breakdown, recent) if _tells_all_kinds(t)), None)
    if not told:
        return _Gap(what='졸업 잔여학점(자유선택 자리 %s학점)' % number_text(need['자유선택']))
    liberal = float(told['교양'])
    if told.get('전공') is not None:
        major = float(told['전공'])
    else:
        required = need['전공필수'] if told['전공필수'] == '모두' else float(told['전공필수'])
        major = required + float(told['전공선택'])
    left = max(0, need[None] - min(liberal, cap) - major - float(told['자유선택']))
    if not left:
        return None
    return _Gap(what='130학점까지 모자란 %s학점' % number_text(left), left=left, liberal=liberal, major=major)


def _tells_all_kinds(told):
    """말한 학점에 교양·자유선택·전공(또는 전공필수와 전공선택)이 다 있는가."""
    return (
        told
        and told.get('교양') is not None
        and told.get('자유선택') is not None
        and (told.get('전공') is not None or told.get('전공선택') is not None and told.get('전공필수') is not None)
    )


def _fill_with_major(need, gap):
    """전공으로 채울 때의 답."""
    short = max(0, need['전공'] - gap.major) if gap.major is not None else 0
    if short:
        first = '전공 %s학점을 먼저 채우고(%s학점 모자람), ' % (number_text(need['전공']), number_text(short))
    elif gap.major is not None:
        first = '전공 %s학점은 이미 채웠으므로 ' % number_text(need['전공'])
    else:
        first = ''
    return '됨 — %s전공을 %s학점보다 더 들은 학점이 %s을 채운 것으로 셈함' % (
        first,
        number_text(need['전공']),
        gap.what,
    )


def _fill_with_liberal(need, cap, gap):
    """교양으로 채울 때의 답. 교양은 상한(cap)까지만 졸업학점으로 센다."""
    liberal = gap.liberal if gap.liberal is not None else need['교양']
    room = cap - max(liberal, need['교양'])
    first = ''
    if liberal < need['교양']:
        first = '먼저 교양 %s학점을 채우고(%s학점 모자람), ' % (
            number_text(need['교양']),
            number_text(need['교양'] - liberal),
        )
    if room <= 0:
        return (
            '안 됨 — 교양은 %s학점까지만 졸업학점으로 인정되는데 이미 다 채움. %s은 전공이나 자유선택으로 채워야 함'
            % (number_text(cap), gap.what)
        )
    if gap.left is not None and room >= gap.left:
        return '됨 — %s%s은 교양 과목으로 채워도 됨(교양은 %s학점까지 인정)' % (first, gap.what, number_text(cap))
    return '일부만 됨 — %s교양은 %s학점까지만 인정되므로 %s 가운데 %s학점까지만 교양으로 채움%s' % (
        first,
        number_text(cap),
        gap.what,
        number_text(room),
        (
            '. 나머지 %s학점은 전공이나 자유선택으로 채워야 함' % number_text(gap.left - room)
            if gap.left is not None
            else '. 나머지는 전공이나 자유선택으로 채워야 함'
        ),
    )


def _in_other_group(short, kind):
    """이 모자란 요건은 kind의 과목으로 채울 수 없는 것인가."""
    if kind == '전공':
        return short.startswith(('교양', '기초교양', '균형교양', '확대교양'))
    return short.startswith('전공') if kind == '교양' else True


# 성적표에서 고르고 세기
FAILED_WORDS = re.compile(r'(?<![A-Za-z])[Ff](?![A-Za-z])|에프|낙제')

_ASKS_IF_RETAKEN = re.compile(r'다시\s*(?:들|이수)|재수강|남아|남은|남았|아직|메꾼|메운')


def lost_ask(q):
    """'F 받은 게 지금 몇 개나 남아 있나요?' — F를 받고 다시 이수했는지를 묻는가."""
    return bool(
        FAILED_WORDS.search(q)
        and _ASKS_IF_RETAKEN.search(q)
        and re.search(r'몇|뭐|있|어떤|무슨|알려', q)
        and not re.search(r'면(?!\S*면제)|해야|(?:재수강|다시\s*들\S*)\s*(?:되|돼|가능|할\s*수)|필수', q)
    )


def lost(kg, user, sel, said, judged):
    """'F 받은 게 지금 몇 개나 남아 있나요? 다시 들어서 딴 건 빼고요' — F인 과목을 다시 이수하지 않은 것과 이수한 것으로 나눠 답에 넣는다."""
    if not judged or not lost_ask(str(said[-1])):
        return user
    courses = judged[1]
    passed = {str(c.get(k)) for c in courses if letter_grade(c) in judging.PASS_GRADES for k in ('학수번호', '과목명')}
    failed = {}
    for c in courses:
        if letter_grade(c) == 'F':
            failed.setdefault(str(c.get('과목명')), c)
    if not failed:
        return user
    left = [n for n, c in failed.items() if n not in passed and str(c.get('학수번호')) not in passed]
    listed = ', '.join(
        '%s(%s학점, %s)'
        % (n, number_text(failed[n].get('학점') or 0), str(failed[n].get('이수구분') or '').split('-')[0])
        for n in left
    )
    return answer_with(
        user,
        '성적이 F인 과목 가운데 다시 이수하지 않은 것',
        '%d과목 — %s' % (len(left), listed) if left else '없음(0과목)',
        'F를 받고 아직 다시 이수하지 않은 과목을 묻는다',
        **{'F 뒤에 다시 이수해 학점을 얻은 과목': ', '.join(n for n in failed if n not in left)}
    )


def must_left(kg, user, sel, said, judged):
    """'F 과목까지 합쳐서 필수는 몇 개 남은 거예요?' — 빠진 전공필수의 수와 이름, 그 가운데 지금 듣는 것을 답에 넣는다."""
    q = str(said[-1])
    if (
        not is_judged(judged)
        or not about_own_record(sel)
        or not re.search(r'필수|전필', q)
        or not re.search(r'몇\s*(?:개|과목)', q)
        or '남' not in q
        or re.search(r'교양|통과|패스|붙|학년|학기|면\s|전선|선택', q)
    ):
        return user
    missing = _missing_required_text(judged)
    if not missing:
        return user
    taking = {str(c.get('과목명')) for c in in_progress(judged)}
    credits = {c['name']: c['attrs'].get('credits') or 0 for c in kg.courses.values()}
    listed = [
        x if '학점)' in x else '%s(%s학점)' % (x, number_text(credits.get(_without_credits(x), 0))) for x in missing
    ]
    return answer_with(
        user,
        '아직 이수하지 않은 전공필수 과목 수',
        '%d과목 — %s' % (len(listed), ', '.join(listed)),
        '남은 전공필수 과목의 수를 묻는다',
        이_가운데_지금_듣는_중=', '.join(n for n in map(_without_credits, missing) if n in taking),
    )


def _took_one(q, courses):
    """질문에 이름이 나온 이수 과목이 하나뿐이면 그 이름. 다른 이름에 들어 있는 짧은 이름은 빼고 본다."""
    text = flat(q)
    names = {str(c.get('과목명')) for c in courses if len(flat(c.get('과목명'))) >= 3 and flat(c.get('과목명')) in text}
    names = {n for n in names if not any(n != other and flat(n) in flat(other) for other in names)}
    return next(iter(names)) if len(names) == 1 else None


def graded(kg, user, sel, said, judged):
    """'(알고리즘 D+인데 학점은 되나) 공업수학은요 그것도 비슷한데' — 그 과목의 성적으로 학점을 얻었는지 답에 넣는다."""
    q, read = str(said[-1]), str(sel.get('question_resolved') or '')
    if (
        not judged
        or not about_own_record(sel)
        or len(flat(q)) > 24
        or not re.search(r'성적', read)
        or not re.search(
            r'학점(?:으로|이|은|을)?\s*(?:인정|취득|되|얻)|이수(?:한\s*것)?(?:으로)?\s*(?:인정|처리)', read
        )
        or re.search(r'재수강|평점|몇\s*학점', q)
    ):
        return user
    name = _took_one(q, judged[1])
    times = [c for c in judged[1] if str(c.get('과목명')) == name]
    course = next((c for c in times if letter_grade(c) in judging.PASS_GRADES), times[-1] if times else None)
    grade = letter_grade(course) if course else ''
    said_grade = re.search(r'(?<![A-Za-z])([A-DFWP][+0]?)(?![A-Za-z])', q)
    if not grade or said_grade and said_grade[1] != grade:
        return user
    if grade in judging.PASS_GRADES:
        text = '인정됨 — %s은 %s로 이수한 것으로 세고 %s학점을 얻음(이수구분 %s)' % (
            name,
            grade,
            number_text(course.get('학점') or 0),
            course.get('이수구분'),
        )
    else:
        text = '인정되지 않음 — %s은 %s라 학점을 얻지 못함' % (name, grade)
    return answer_with(user, '%s의 성적이 학점으로 인정되는지' % name, text)


_NOT_HAD = re.compile(
    r'(?:안|못)\s*(?:들|듣|이수|딴)|(?:이수|수강)하지\s*(?:않|못)|듣지\s*(?:않|못)|미이수|(?:들은|이수한)\s*(?:거|건|것|게|과목)\S{0,2}\s*(?:빼|말고|제외)'
)


def level(text):
    """글이 말한 (학년, 학기). '3-1 전공' → ('3', '1'), '4학년' → ('4', None), 없으면 None."""
    m = (
        re.search(
            r'(?<![\d.\-])([1-4])\s*-\s*([12])(?![\d.\-])\s*(?:학기\S?\s*)?(?:에\s*)?(?:전공|전필|전선|과목|꺼|거)',
            text,
        )
        or re.search(r'([1-4])\s*학년(?:\s*([12])\s*학기)?', text)
        or re.search(r'(?<![\d.\-])([1-4])\s*-\s*([12])(?![\d.\-])', text)
    )
    return (m[1], m[2]) if m else None


def not_had(kg, user, sel, said, judged):
    """'(4학년 전선 중 들은 거랑 듣는 거 몇 개?) 안들은건'·'(2학년 2학기 전공) 그 학기 전공인데 아직 안 들은 건요?' — 그 학년(학기)에 편성된 전공에서 이수한 과목을 뺀 목록을 답에 넣는다."""
    q, read = str(said[-1]), str(sel.get('question_resolved') or '')
    at = level(q) or level(read)
    both_texts = q + ' ' + read
    if (
        not at
        or not is_judged(judged)
        or not about_own_record(sel)
        or not _NOT_HAD.search(q)
        or not re.search(r'전공|전필|전선', both_texts)
        or re.search(
            r'교양|균교|졸업|괜찮|되나|돼|(?:들|듣)\S{0,2}(?:면|도\s)|몇\s*학점|학점\s*(?:은|이)|언제|왜|(?:들|듣)\S{0,2}(?:든|거나)|로드맵|체계도',
            q,
        )
        or len(flat(q)) > 40
        or len(set(re.findall(r'([1-4])\s*학년', both_texts))) > 1
        or '지금' in read
        and '수강' in read
        and '않' not in read
    ):
        return user
    grade, term = at
    kinds = _major_kinds(*_kinds_not_had(q, read))
    pool = [
        c
        for c in kg.courses.values()
        if c['attrs'].get('classification') in kinds
        and (grade in str(c['attrs'].get('year')).split('.') or '전' in str(c['attrs'].get('year')))
        and (not term or term in re.findall(r'\d', str(c['attrs'].get('term') or '')))
    ]
    if not pool:
        return user
    states = [(c, _state(kg, c, judged)) for c in pool]
    names = {c['id']: c['name'] + ('(%s)' % course_rules.kind_of(c) if _marks_required(c, kinds) else '') for c in pool}
    taking = [names[c['id']] for c, state in states if '중' in state]
    not_taken = [c for c, state in states if state == '아직 이수하지 않음']
    left = [names[c['id']] for c in not_taken if str(c['attrs'].get('year')) == grade]
    in_several_grades = [
        '%s(%s학년)' % (names[c['id']], str(c['attrs']['year']).replace('.', '·'))
        for c in not_taken
        if str(c['attrs'].get('year')) != grade
    ]
    if left:
        text = '%d과목 — %s' % (len(left), ', '.join(left))
    else:
        text = '없음(지금 듣는 과목을 빼면 모두 이수함)' if taking else '없음(모두 이수함)'
    where = '%s학년%s에 편성된 %s' % (
        grade,
        ' %s학기' % term if term else '',
        kinds[0] if len(kinds) == 1 else '전공',
    )
    return answer_with(
        user,
        '%s 과목 가운데 아직 이수하지 않은 것' % where,
        text,
        '%s 과목 가운데 아직 듣지 않은 과목이 무엇인지 묻는다' % where,
        지금_듣는_중=', '.join(taking),
        여러_학년에_함께_편성된_과목_가운데_이수하지_않은_것=', '.join(in_several_grades),
    )


def _kinds_not_had(q, read):
    """안 들은 과목을 묻는 질문이 (전공필수를, 전공선택을) 말하는가. 질문에 전공 이야기가 없으면 질문 풀이에서 읽는다."""
    if re.search(
        r'(?:전필|전공\s*필수|필수|전선|전공\s*선택)\s*(?:(?:도|까지)\s*(?:같이|함께|포함|다)|포함|랑\s*같이)', q
    ):
        return True, True  # '전필도 같이'는 전공 모두
    required = bool(re.search(r'전공\s*필수|전필|(?<!전공)필수', q))
    elective = _kinds_named(q)[1]
    if not required and not elective and '전공' not in q:
        return _kinds_named(read)
    return required, elective


def _marks_required(course, kinds):
    """전공필수와 전공선택을 함께 늘어놓을 때 전공필수 과목인가."""
    return len(kinds) > 1 and course['attrs']['classification'] == '전공필수'


def trait_had(kg, user, sel, said, judged):
    """'나 그 능력이 주인 과목 또 뭐 들었어' — 전공능력 등으로 조회한 과목을 이수 여부로 나눠, 물은 쪽을 답에 넣는다."""
    from . import field_rules

    q = str(said[-1])
    asked = user.get('물은 항목') if isinstance(user.get('물은 항목'), dict) else {}
    if (
        not judged
        or not about_own_record(sel)
        or course_lists.MIXED in user
        or course_lists.MIXED in asked
        or not re.search(r'들[었은]|이수|수강|들었', q)
    ):
        return user
    if any(
        str(r.get('계산')).startswith('편성표') or '0과목' in str(r.get('답'))
        for r in user.get('계산') or []
        if isinstance(r, dict)
    ):
        return user
    codes = dict.fromkeys((sel.get('cypher_result') or {}).get('전체 과목코드') or [])
    courses = [kg.courses[code] for code in codes if code in kg.courses]
    found = course_lists._beyond(kg, sel, courses, judged[1]) if courses else {}
    if not found:
        return user
    by_state = found[course_lists.MIXED]
    condition = str(sel.get('cypher_meaning') or '조회한 조건에 맞는 과목').strip()
    not_taken = bool(_NOT_HAD.search(q))
    names = by_state.get('아직 이수하지 않음' if not_taken else '이수함') or []
    if not names and not not_taken and field_rules.asks_field(sel):
        return user  # 이름에 그 낱말이 든 과목만 조회한 것이라 '없음'이 아닐 수 있다 — field_rules.by_field가 답한다
    return answer_with(
        user,
        '%s — 이 가운데 %s' % (condition, '이수하지 않은 과목' if not_taken else '이수한 과목'),
        '%d과목 — %s' % (len(names), ', '.join(names)) if names else '없음(0과목)',
        None,
        지금_듣는_중=by_state.get('지금 듣는 중'),
    )


_DROP = re.compile(
    r'(?:떨어지|떨어진다|못\s*붙|불합격하|낙제하|(?<![A-Za-z])[Ff]\s*(?:가|를|로)?\s*(?:뜨|맞으|받으|나오)|망하|망치|드랍하|드롭하|빵꾸\s*나|펑크\s*나|패스\s*못\s*하|통과\s*못\s*하)(?:면|시)'
)

_ALL_BUT_THIS = re.compile(
    r'\s*(?:만)?\s*(?:빼고|빼곤|말고|제외하고|제외하면)\s*(?:나머지\S*\s*)?(?:다|전부|모두|싹|나머지)\s*(?:통과|패스|합격|이수|붙)\S*'
)


def only_fail(kg, user, sel, said, judged):
    """'지식재산권법만 떨어지면 뭐가 부족해져요?'·'졸업논문 빼고 다 통과하면 졸업 돼?' — 그 과목만 통과하지 못했을 때 새로 모자라게 되는 요건을 답에 넣는다."""
    q = str(said[-1])
    m = _DROP.search(q) or _ALL_BUT_THIS.search(q)
    if not is_judged(judged) or not m or not re.search(r'부족|모자|졸업|어떻게|어케|되|돼|몇|뭐', q[m.end() :] + ' '):
        return user
    before = flat(q[: m.start()])
    taking = in_progress(judged)
    failing = [c for c in taking if len(flat(c.get('과목명'))) >= 3 and flat(c.get('과목명')) in before]
    if not failing or len(failing) == len(taking) > 1:
        return user
    all_passed = judge_changed(kg, judged, change=lambda c: 'P')
    then = judge_changed(kg, judged, change=lambda c: 'F' if c in failing else 'P')
    if not was_judged(then):
        return user
    lack_anyway, lack = lacking(all_passed), lacking(then)
    new = [x for x in lack if x not in lack_anyway]
    already = [x for x in lack_anyway if x in lack]
    names = ', '.join(str(c['과목명']) for c in failing)
    asks_graduation = '졸업' in q and bool(new or already)
    asked = re.search(r'전공|교양', q)  # '나머지는 다 통과해도 전공 78학점이 안 되는 거죠?' — 물은 구분의 그때 학점도 함께
    row = requirement_rows(then).get(asked[0] + ' 학점') if asked else None
    if new:
        text = '새로 모자라게 되는 것: %s. 졸업학점은 %s(기준 %s)' % (
            ', '.join(new),
            total(then).get('학생'),
            total(then).get('기준'),
        )
    else:
        text = '새로 모자라게 되는 요건 없음 — 졸업학점 %s' % total(then).get('학생')
    return answer_with(
        user,
        '듣는 과목 가운데 %s만 빼고 나머지를 모두 통과했을 때%s'
        % (names, ' 졸업할 수 있는지' if asks_graduation else ''),
        ('안 됨 — ' if asks_graduation else '') + text,
        '%s만 빼고(통과하지 못하고) 나머지를 모두 통과했을 때를 묻는다' % names,
        **({'그때의 %s 학점' % asked[0]: '%s(기준 %s)' % (row.get('학생'), row.get('기준'))} if row else {}),
        이_과목과_관계없이_이미_모자란_것=', '.join(already),
    )


_PARTS_OF = {'교양': ('기초교양', '균형교양', '확대교양'), '전공': ('전공필수', '전공선택')}


def general_status(kg, user, sel, said, judged):
    """'제 교양 이수 현황 좀 알려주세요' — 교양이나 전공의 이수 학점을 그 안의 구분마다 나눠 답에 넣는다."""
    q = str(said[-1])
    kinds = [
        k
        for k in _PARTS_OF
        if re.search(r'(?<!기초)(?<!균형)(?<!확대)(?<!기초 )(?<!균형 )(?<!확대 )' + k + r'(?!\s*(?:필수|선택))', q)
    ]
    if (
        not is_judged(judged)
        or not about_own_record(sel)
        or len(kinds) != 1
        or not re.search(r'현황|상황|상태|어디까지|진행|정리|요약', q)
        or re.search(r'영역|학기|학년|통과|면\s', q)
    ):
        return user
    kind = kinds[0]
    if re.search(
        kind + r'(?:부터|만)\s*(?:\S+\s+)?(?:달[렸려]|들었|했|몰아)', q
    ):  # '전공부터 달렸는데 지금 상황 좀 봐줘'
        read = '%s — 전공·교양·졸업 잔여학점을 모두 넣어 졸업 요건 전체의 지금 상황을 묻는다. 전공 학점과 교양 학점이 각각 몇 학점이고 얼마나 모자란지를 먼저 쓴다'
        sums = judged[0]['학점 합계']
        row = {
            '계산': '졸업 요건 전체의 지금 상황',
            '답': '전공 %s, 교양 %s, 전체 인정 학점 %s학점'
            % (_credits_text(judged[0], '전공'), _credits_text(judged[0], '교양'), number_text(sums['인정 학점'])),
            '모자란 요건': ', '.join(lacking(judged[0])) or '없음',
        }
        return add_row(user, row, read % q.strip())
    sums, requirement = judged[0]['학점 합계'], requirement_rows(judged[0]).get(kind + ' 학점') or {}
    if kind == '교양':
        got = sums['교양 이수']
        starts = (*_PARTS_OF[kind], '교양 잔여', '미래설계', 'AI융합기초', '열린사고와표현', '글로벌의사소통')
    else:
        got = sums['전공']
        starts = (*_PARTS_OF[kind], '전공')
    row = {
        '계산': '%s 이수 현황' % kind,
        '답': '%s %s학점 이수 — %s. 기준 %s'
        % (
            kind,
            number_text(got),
            ', '.join('%s %s학점' % (part, number_text(sums.get(part) or 0)) for part in _PARTS_OF[kind]),
            (
                '%s까지 %s학점 부족' % (requirement.get('기준'), number_text(requirement['부족']))
                if requirement.get('부족')
                else '%s 충족' % requirement.get('기준')
            ),
        ),
    }
    lack = [x for x in lacking(judged[0]) if x.startswith(starts)]
    if lack:
        row['아직 모자란 것'] = ', '.join(lack)
    return add_row(user, row, '%s — %s의 구분마다 이수한 학점까지 빠짐없이 쓴다. %s' % (q.strip(), kind, ANSWER_FIRST))


def total_with(kg, user, sel, said, judged):
    """'(이번 학기 다 붙으면 … 탁구 들은 거 치면 채워져?) 총학점은 그럼 몇이 돼' — 가정한 과목까지 넣은 총 학점을, 듣는 과목을 다 통과한 때와 지금까지 딴 것만 센 때로 나눠 답에 넣는다."""
    text = flat(str(said[-1]))
    if (
        not is_judged(judged)
        or not re.fullmatch(
            r'(?:그럼|그러면|근데)?(?:총|전체|졸업|인정)?학점(?:은|도|이)?(?:그럼|그러면|이제)?(?:요|어떻게|어케|몇|얼마)?\S{0,8}',
            text,
        )
        or re.search(r'교양|전공|남|부족|더', text)
    ):
        return user
    names = list(dict.fromkeys(_supposed_to_add(kg, sel, said)))
    columns = [
        next((c['attrs'] for c in kg.courses.values() if n in (c['name'], c['attrs'].get('name_printed'))), None)
        for n in names
    ]
    if (
        not columns
        or not all(columns)
        or not in_progress(judged)
        or any(str(c.get('과목명')) in names for c in judged[1])
    ):
        return user
    adds = [(str(a['classification']), float(a.get('credits') or 0)) for a in columns]

    def total_credits(adds, passing):
        return str(total(judge_again(kg, judged, adds, passing=passing)).get('학생')).replace('학점', '')

    what = ', '.join(names)
    return answer_with(
        user,
        '%s까지 넣은 총 인정 학점' % what,
        '지금 듣는 과목까지 모두 통과하면 %s학점(%s 없이 %s학점), 지금까지 딴 것만 세면 %s학점(%s 없이 %s학점). 졸업 기준은 %s'
        % (
            total_credits(adds, True),
            what,
            total_credits([], True),
            total_credits(adds, False),
            what,
            total_credits([], False),
            total(judged[0]).get('기준'),
        ),
        '%s까지 넣었을 때의 총 학점을 묻는다. 두 값을 기준과 함께 모두 쓴다' % what,
    )


def _supposed_to_add(kg, sel, said):
    """더 듣는다고 가정한 과목 이름들. 고르기가 읽은 것이 없으면 앞 질문에서 읽는다."""
    names = [
        name
        for asked in sel.get('물은 것') or []
        if isinstance(asked, dict) and isinstance(asked.get('가정'), dict) and not asked['가정'].get('뺄 과목')
        for name in asked['가정'].get('더할 과목') or []
    ]
    if not names and len(said) > 1:
        return said_courses.supposed(kg, str(said[-2]), [])
    return names


def without(kg, user, sel, said, judged):
    """'(4학년 과목 뭐뭐 있어?) 저 그거 하나도 안 듣고 졸업학점 채우는 것도 되나요?' — 그 학년 전공 가운데 꼭 들어야 하는 전공필수와, 전공선택을 다른 학년 과목으로 채울 수 있는지를 답에 넣는다."""
    q, read = str(said[-1]), str(sel.get('question_resolved') or '')
    m = re.search(r'([1-4])\s*학년[^?.!]{0,16}전공', read)
    if (
        not m
        or not is_judged(judged)
        or not re.search(
            r'하나도|전혀|다\s*안|아예|한\s*과목도|(?:전공|과목|그거|그것)\S{0,2}\s*안\s*(?:듣고|들어도|듣고도)', q
        )
        or re.search(r'하나(?!도)|한\s*과목(?!도)|몇\s*(?:개|과목)|일부|만\s*안', q)
        or not re.search(r'안\s*(?:듣|들)|않', q)
        or not re.search(r'졸업|채우|채워', q)
        or re.search(r'교양|학기', q)
    ):
        return user
    grade = m[1]
    not_taken = [c for c in course_rules.majors(kg) if _state(kg, c, judged) != '이수함']
    required = [c for c in not_taken if course_rules.kind_of(c) == '전공필수']
    elective = [c for c in not_taken if course_rules.kind_of(c) == '전공선택']
    must = [c['name'] for c in required if str(c['attrs'].get('year')) == grade]
    need = max(
        _short_by(judged[0], '전공선택 학점'),
        _short_by(judged[0], '전공 학점') - sum(map(course_rules.credits_of, required)),
    )
    in_other_grades = sum(course_rules.credits_of(c) for c in elective if str(c['attrs'].get('year')) != grade)
    if need > in_other_grades:
        text = '전공선택은 %s학점이 모자란데 다른 학년 과목만으로는 %s학점뿐이라 일부는 들어야 함' % (
            number_text(need),
            number_text(in_other_grades),
        )
    elif need:
        text = '나머지 %s학년 전공선택은 안 들어도 됨 — 모자란 전공선택 %s학점은 다른 학년 과목으로 채울 수 있음' % (
            grade,
            number_text(need),
        )
    else:
        text = '나머지 %s학년 전공선택은 안 들어도 됨 — 전공 학점은 이미 채움' % grade
    if must:
        text = '%s은 전공필수라 꼭 이수해야 함. %s' % (', '.join(must), text)
    now = total(judged[0])
    return answer_with(
        user,
        '%s학년에 편성된 전공을 하나도 듣지 않고 졸업학점을 채울 수 있는지' % grade,
        text,
        '%s학년 전공을 듣지 않아도 되는지 묻는다' % grade,
        **{'지금 졸업학점': '%s(기준 %s)' % (now.get('학생'), now.get('기준'))}
    )


def grade_of(kg, user, sel, said, judged):
    """'(컴공 전공은 자료구조 하나뿐이죠?) 성적이 뭐였더라' — 앞에서 말한 한 과목의 성적을 답에 넣는다."""
    if not judged or len(said) < 2 or not GRADE_ASK.match(re.sub(r'[?？.~!]', '', flat(said[-1]))):
        return user
    name = _took_one(str(said[-2]), judged[1])
    times = [c for c in judged[1] if str(c.get('과목명')) == name]
    if not times:
        return user
    grades = [
        '%s — %s(%s-%s학기, %s학점)'
        % (
            name,
            letter_grade(c) or '아직 없음(듣는 중)',
            c.get('년도'),
            c.get('학기'),
            number_text(c.get('학점') or 0),
        )
        for c in times
    ]
    return answer_with(user, '%s의 성적' % name, ', '.join(grades), '앞에서 말한 과목 %s의 성적을 묻는다' % name)


_ASKS_GRADE = re.compile(
    r'(?:성적|점수)\S{0,2}\s*(?:이|은|는|을|를)?\s*(?:뭐|머|뭘|몇|어떻게|어케|얼마|무엇|알려|보여|좀\s*$)|(?:몇\s*점|뭐|뭘|머|얼마|(?:무슨|어떤)\s*(?:성적|학점)|학점\s*몇)\s*(?:을|를)?\s*(?:받았|받은|받음|받앗|나왔|나온|나옴|맞았|떴)'
)


_NOT_OWN_GRADE = re.compile(
    r'재수강|면제|평점|평균|매겨|매기|평가|반영|프로(?!그)|퍼센트|시험|과제|잘\s*받|기준|이상|이하|넘|해야|야\s*(?:돼|되|해)|면\s|공개|언제|비율|처음|첫|번째|마지막|제일|가장|친구|선배|후배|동기|보통|다른|토익|오픽|영어\s*(?:시험|점수)'
)


def grade_asked_of(kg, q):
    """이름을 말하고 본인 성적을 묻는 말이면 그 과목들(셋까지), 아니면 []."""
    if not _ASKS_GRADE.search(q) or _NOT_OWN_GRADE.search(q):
        return []
    courses = course_rules.courses_named_or_short(kg, q)
    return courses if len(courses) <= 3 else []


def own_grade(kg, user, sel, said, judged):
    """'저 자료구조 성적 뭐예요?'·'알고 몇 점 받았더라' — 이름을 말한 과목의 본인 성적을 답에 넣는다. 과목 설명을 묻는 말로 읽혀 '성적 기록이 없다'고 하던 것."""
    courses = grade_asked_of(kg, str(said[-1])) if judged else []
    if not courses:
        return user
    parts = []
    for name in (c['name'] for c in courses):
        times = [c for c in judged[1] if str(c.get('과목명')) == name]
        if not times:
            parts.append('%s: 성적표에 기록이 없음' % name)
        else:
            parts.append(
                '%s: %s'
                % (
                    name,
                    ', '.join(
                        '%s(%s-%s학기)' % (letter_grade(c) or '아직 없음, 듣는 중', c.get('년도'), c.get('학기'))
                        for c in times
                    ),
                )
            )
    names = '·'.join(c['name'] for c in courses)
    return answer_with(user, '성적표에 적힌 %s의 성적' % names, '. '.join(parts), '본인이 받은 %s의 성적을 묻는다' % names)


_TAKEN_IN_YEAR = re.compile(
    r'([1-4])\s*학년\s*(?:때|에|동안)?(?:에)?\s*(?:내가|제가)?\s*(?:들은|들었던|이수한|수강한)\s*(?:거|것|게|과목|수업)?\s*(?:중에?서?|가운데)?\s*(?P<kind>전공\s*필수|전필|전공\s*선택|전선|전공|교양|과목)'
)
_KIND_IN_YEAR = {'전필': '전공필수', '전선': '전공선택'}


def taken_in_year(kg, user, sel, said, judged):
    """'2학년 때 들은 전공 다 말해봐 > 그 중에 필수는?' — 그 학년에 편성된 과목이 아니라, 성적표에서 그때 들은 과목을 답에 넣는다."""
    q, kind = str(said[-1]), None
    m = _TAKEN_IN_YEAR.search(q)
    if not m and len(said) > 1:
        then = re.match(
            r'^(?:그럼|그러면)?(?:그중에서?|그중|거기서|그가운데)(전공필수|전필|필수|전공선택|전선|교양|전공)(?:만|는|은|과목은)?(?:뭐|뭐야|뭐있어|뭐예요|요)?$',
            re.sub(r'[?？.~!]', '', flat(q)),
        )
        m = _TAKEN_IN_YEAR.search(str(said[-2])) if then else None
        kind = {'필수': '전공필수'}.get(then[1], _KIND_IN_YEAR.get(then[1], then[1])) if then else None
    if (
        not judged
        or not m
        or re.search(r'친구|선배|후배|동기|보통|해야|인정|몇\s*학점|성적|평점|못|안\s*들', q)
        or course_rules.courses_named_or_short(kg, q)
    ):
        return user
    year = int(m[1])
    kind = kind or _KIND_IN_YEAR.get(flat(m['kind']), flat(m['kind']))
    terms = sorted({(int(c['년도']), str(c['학기'])) for c in judged[1] if str(c['학기']) in ('1', '2')})
    mine = terms[2 * year - 2 : 2 * year]
    if not mine:
        return user
    first, until = mine[0], terms[2 * year] if len(terms) > 2 * year else (9999, '')

    def when(c):
        return int(c['년도']), {'1': 1, '하계': 1.5, '2': 2, '동계': 2.5}.get(str(c['학기']), 1.5)

    low = (first[0], int(first[1]))
    high = (until[0], int(until[1] or 9))
    rows = [
        c
        for c in judged[1]
        if low <= when(c) < high and (kind == '과목' or kind in str(c.get('이수구분')))
    ]
    listed = ', '.join(
        '%s(%s-%s학기, %s, %s)'
        % (c['과목명'], c['년도'], c['학기'], c.get('이수구분'), letter_grade(c) or '듣는 중')
        for c in sorted(rows, key=when)
    )
    what = '과목' if kind == '과목' else kind + ' 과목'
    return answer_with(
        user,
        '성적표에서 %d학년 때(정규 학기로 %d번째와 %d번째 학기) 들은 %s' % (year, 2 * year - 1, 2 * year, what),
        listed and '%d개 — %s' % (len(rows), listed) or '없음',
        '본인이 %d학년 때 실제로 들은 %s을 묻는다. 그 학년에 편성된 과목이 아니라 성적표에서 들은 과목으로 답한다' % (year, what),
    )


def retake(kg, user, sel, said, judged):
    """'근데 c+도 재수강이 되긴해?' — 재수강은 되지만 어떤 성적까지 되는지는 자료에 없다는 것을 답에 넣는다."""
    q = str(said[-1])
    m = re.search(r'(?<![A-Za-z])([A-Da-d](?:\+|0|쁠|제로)?|[Pp])(?![A-Za-z])', q)
    if (
        not re.search(r'(?:재수강|재이수)[^?.!]{0,14}?(?:되|돼|됨|가능|할\s*수|몇\s*점)|몇\s*점[^?.!]{0,10}?재수강', q)
        or not (m or re.search(r'몇\s*점|(?:무슨|어떤)\s*성적|성적\s*(?:제한|조건|기준)', q))
        or re.search(r'두\s*번|중복|학점\s*(?:은|이|도)|몇\s*번|횟수|F|f|에프|기록|평점|바뀌|지워|해야|할까', q)
    ):
        return user
    grade = m[1].upper() if m else None
    return answer_with(
        user,
        '%s 과목을 재수강할 수 있는지' % (grade or '그 성적의'),
        '재수강 자체는 됨 — 다시 들으면 먼저 이수한 기록은 지워지고 학점은 한 번만 셈(학사담당자 확인). 다만 %s처럼 어떤 성적까지 재수강할 수 있는지, 성적 조건은 자료에 없음'
        % (grade or '몇 점'),
        '그 성적으로도 재수강이 되는지 묻는다',
    )


_HOW_MUCH_MORE_HERE = re.compile(
    r'^(?:그럼|그러면|근데)?(?:거기서|거기|여기서|그쪽은|그쪽|그영역은)?(?:에서|에)?(?:학점은|학점이|학점)?(?:얼마나|몇학점|얼마|몇)(?:이나)?더(?:필요|들어야|들으면|이수|채워)\S{0,10}$'
)


def here_more(kg, user, sel, said, judged):
    """'(균형교양 중 안 들은 영역? > 들은 쪽은 무슨 과목?) 거기서 학점은 얼마나 더 필요해요?' — 앞에서 말한 구분에서 모자란 학점을 답에 넣는다."""
    if not is_judged(judged) or not _HOW_MUCH_MORE_HERE.match(bare(said[-1])) or re.search(r'졸업|총|전체', said[-1]):
        return user
    kind = next(
        (kind for before in reversed(said[:-1][-3:]) for word, kind in KIND_WORDS.items() if word in flat(before)), None
    )
    part = kind and credit_rules.part_row(judged, kind, '남은')
    if not part:
        return user
    credits, others = part[0], part[1]
    return answer_with(
        user,
        '%s에서 더 이수해야 하는 학점' % kind,
        credits,
        '앞에서 말한 %s에서 몇 학점이 더 필요한지 묻는다' % kind,
        **{'학점과 별도로 남은 것': ', '.join(others or [])}
    )


# 성적표에서 두 번 이상 들은 과목
_TWICE = re.compile(
    r'(?:두|2|여러)\s*번\s*(?:이상\s*)?(?:들은|들었|수강|이수|한\s*과목)|재수강\s*(?:한|했던|된)\s*(?:거|것|게|과목|건)|다시\s*들은\s*(?:거|것|게|과목|건)|중복(?:으로|해서)?\s*(?:들은|수강|이수)'
)

_COUNTED_TWICE = re.compile(
    r'(?:두|2)\s*번\s*(?:계산|들어|인정|세|잡|쳐|더해)|중복(?:으로|해서)?\s*(?:계산|들어|인정|세|잡|더해)'
)


def twice(kg, user, sel, said, judged):
    """'내가 두번 들은 과목 있나?'·'학점 두번 계산된건 아니지?' — 성적표에 두 번 이상 나오는 과목과, 그 학점을 한 번만 셌다는 것을 답에 넣는다."""
    q = said[-1]
    asks_which = _TWICE.search(q)
    asks_counted = _COUNTED_TWICE.search(q) and (asks_which or len(said) > 1 and _TWICE.search(said[-2]))
    if (
        not judged
        or not about_own_record(sel)
        or not (asks_which or asks_counted)
        or re.search(r'해야|되나|돼\?|가능|면\s|할까|필수|전필|전공|교양|학년|학기', q)
    ):
        return user
    times = {}
    for c in judged[1]:
        times.setdefault(str(c.get('과목명')), []).append(c)
    repeated = {name: rows for name, rows in times.items() if len(rows) > 1}
    if not repeated:
        return answer_with(user, '두 번 이상 들은 과목', '없음', '성적표에 두 번 이상 나오는 과목을 묻는다')
    with_credits = {name: rows for name, rows in repeated.items() if any(float(c.get('학점') or 0) for c in rows)}
    without_credits = {name: rows for name, rows in repeated.items() if name not in with_credits}
    if asks_counted:
        once = [
            '%s %s학점' % (name, number_text(max(float(c.get('학점') or 0) for c in rows)))
            for name, rows in with_credits.items()
            if any(letter_grade(c) in judging.PASS_GRADES for c in rows)
        ]
        return answer_with(
            user,
            '두 번 이상 들은 과목의 학점이 두 번 계산됐는지',
            '아니요, 한 번씩만 계산됨 — %s' % (', '.join(once) or '두 번 이상 들은 과목은 0학점 과목뿐임'),
            '두 번 들은 과목의 학점이 두 번 세어졌는지 묻는다',
            **{'0학점 과목': _times_text(without_credits)}
        )
    if with_credits:
        text = '%d과목 — %s' % (len(with_credits), _times_text(with_credits))
    else:
        text = '학점이 있는 과목은 없음'
    if without_credits:
        text += '. 0학점 과목으로는 %s' % _times_text(without_credits)
    return answer_with(user, '두 번 이상 들은 과목', text, '성적표에 두 번 이상 나오는 과목을 묻는다')


def _times_text(repeated):
    """'공업수학(2026-1학기 F → 2027-1학기 B+), …' 꼴의 글."""
    return ', '.join('%s(%s)' % (name, ' → '.join(map(_time_text, rows))) for name, rows in repeated.items())


def _time_text(row):
    """이수 내역 한 줄의 학기와 성적."""
    return '%s-%s학기 %s' % (row.get('년도'), row.get('학기'), letter_grade(row) or '수강 중')


def other_areas(kg, user, sel, said, judged):
    """'(사회와문화 들은 거 없나?) 다른 영역들은 괜찮고?' — 앞에서 말한 영역을 뺀 균형교양 영역마다 들은 과목을 답에 넣는다."""
    q = said[-1]
    if (
        not is_judged(judged)
        or len(said) < 2
        or not re.search(r'(?:다른|나머지)\s*(?:세\s*|3\s*개\s*)?영역', q)
        or not re.search(r'괜찮|채[워웠운]|됐|된|충족|문제|다\s*들|어때|있', q)
        or re.search(r'기초|확대', q + said[-2])
    ):
        return user
    areas = list(
        dict.fromkeys(
            area_key(c['attrs'].get('area'))
            for c in kg.courses.values()
            if c['attrs'].get('classification') == '균형교양'
        )
    )
    before = area_key(said[-2])
    said_area = next((a for a in areas if a in before or a[:4] in before), None)
    if not said_area:
        return user
    taken_in = {a: [] for a in areas if a != said_area}
    for c in judged[1]:
        area = area_key(str(c.get('이수구분')).split('-', 1)[-1])
        if (
            area in taken_in
            and str(c.get('이수구분')).startswith('균형교양')
            and letter_grade(c) in judging.PASS_GRADES
        ):
            taken_in[area].append(c['과목명'])
    empty = [a for a, names in taken_in.items() if not names]
    return answer_with(
        user,
        '균형교양에서 %s 말고 나머지 영역을 채웠는지' % said_area,
        (
            '아니요, %s 영역도 비어 있음' % ', '.join(empty)
            if empty
            else '네, 나머지 %d개 영역은 모두 채움' % len(taken_in)
        )
        + ' — '
        + ', '.join('%s: %s' % (a, ', '.join(names) or '없음') for a, names in taken_in.items()),
        '균형교양의 다른 영역들은 채워졌는지 묻는다',
    )


def give_info(kg, user, sel, said, judged):
    """'내 정보를 입력하면 뭘 해야 하는지 알려줄 수 있냐고' — 성적표 PDF를 넣으면 남은 것을 알려 준다는 안내를 답에 넣는다. 성적표가 없는 대화만."""
    q = said[-1]
    if (
        judged
        or not re.search(
            r'(?:내|제|나의|저의)\s*(?:학적\s*|이수\s*|성적\s*)?(?:정보|성적표?|이수\s*내역|기록)\S{0,2}\s*(?:를|을)?\s*(?:주면|드리면|알려\s*주면|알려\s*드리면|입력하면|넣으면|올리면|보여\s*주면)',
            q,
        )
        or not re.search(r'줄\s*수\s*있|알려\s*줘|알려\s*주|돼|되|가능|주나', q)
    ):
        return user
    curriculum = kg.curriculum
    return answer_with(
        user,
        '정보를 주면 더 해야 할 것을 알려 줄 수 있는지',
        "네 — 화면의 '졸업 요건 확인'에 와글 성적표 PDF를 넣으면 졸업 요건마다 채웠는지와 남은 학점·과목을 알려 줌(%s학번 %s 학생)"
        % (curriculum.get('연도'), curriculum.get('짧은 이름')),
        '자기 정보를 주면 앞으로 무엇을 더 해야 하는지 알려 줄 수 있는지 묻는다',
        성적표_없이='들은 과목이나 학점을 대화에 적으면 그 내용으로 기준과 견주어 줌',
    )


# 떨어지거나 통과했을 때, 남은 학기로 나눌 때


def _in_kind(course, kind):
    """이수 내역의 과목이 물은 구분(전공·교양·자유선택)에 드는가. 구분을 말하지 않았으면 모두 든다."""
    classification = str(course.get('이수구분'))
    if kind == '전공':
        return classification.startswith('전공')
    return not kind or kind in classification


_IF_F = re.compile(r'(?:f|에프|낙제|떨어지|망하|못\s*따|과락)\s*(?:나오|받|맞|뜨|나|되|이)?\s*(?:면|으면|라면)', re.I)


def fail_now(kg, user, sel, said, judged):
    """'지금 듣는 전공 둘 다 f면? > 하나만 f면' — 지금 듣는 과목(물은 구분) 가운데 모두나 하나가 F일 때를 다시 판정해 답에 넣는다."""
    q = said[-1]
    context = q if re.search(r'지금|이번\s*학기|듣는|수강\s*중', q) else ' '.join(said[-2:])
    if (
        not is_judged(judged)
        or not about_own_record(sel)
        or not _IF_F.search(q)
        or not re.search(r'지금|이번\s*학기|듣는|수강\s*중', context)
        or courses_in_order(kg, q)
    ):
        return user
    m = re.search(r'전공|교양|자유\s*선택', q) or re.search(r'전공|교양|자유\s*선택', context)
    kind = flat(m[0]) if m else None
    taking = [c for c in in_progress(judged) if _in_kind(c, kind) and float(c.get('학점') or 0) > 0]
    only_one = bool(re.search(r'하나만|한\s*(?:과목|개)만?|하나', q))
    count = re.search(r'(둘|두|셋|세)\s*(?:다|과목|개)', q)
    if (
        not taking
        or only_one
        and len({float(c['학점']) for c in taking}) != 1
        or count
        and not only_one
        and COUNT_WORDS_ALL[count[1]] != len(taking)
    ):
        return user
    failing = {id(c) for c in (taking[:1] if only_one else taking)}
    then = judge_changed(kg, judged, change=lambda c: 'F' if id(c) in failing else 'P')
    all_passed = judge_again(kg, judged, passing=True)
    if not was_judged(then):
        return user
    if only_one:
        what = '%s 가운데 하나(%s학점)' % (', '.join(c['과목명'] for c in taking), number_text(taking[0]['학점']))
    else:
        what = ', '.join('%s(%s학점)' % (c['과목명'], number_text(c['학점'])) for c in taking)
    _mark_excess(sel, then)
    lack = lacking(then)
    other_short = [
        '%s %s' % (name, credit_sum(then, name))
        for name, row in requirement_rows(then).items()
        if row.get('부족') and name.endswith('학점') and name not in ('졸업학점', '전공 학점')
    ]
    return answer_with(
        user,
        '지금 듣는 과목에서 %s만 F를 받고 나머지는 모두 통과했을 때' % what,
        ('모자란 요건이 남음 — ' + ', '.join(lack) if lack else '확인한 요건은 그래도 모두 채움')
        + '. 졸업학점 %s, 전공 %s' % (credit_sum(then, '졸업학점'), credit_sum(then, '전공 학점'))
        + ''.join(', ' + x for x in other_short),
        'F를 받으면 요건이 어떻게 되는지 묻는다',
        **{
            '모두 통과하면': '졸업학점 %s, 전공 %s. 모자란 요건: %s'
            % (
                credit_sum(all_passed, '졸업학점'),
                credit_sum(all_passed, '전공 학점'),
                ', '.join(lacking(all_passed)) or '없음',
            )
        }
    )


_IN_SO_MANY_TERMS = re.compile(
    r'([1-8]|한|두|세|네)\s*학기\s*(?:로|에|동안|만에|안에|면)?\s*(?:고르게|똑같이)?\s*(?:나누|나눠|끝내|끝낼|다\s*들|채우|채울|졸업|하면)'
)


def per_term(kg, user, sel, said, judged):
    """'남은거 7학기로 나누면'·'3학기에 끝내려면?' — 졸업까지 남은 학점 전체를 그 학기 수로 나눈 값을 답에 넣는다."""
    q = said[-1]
    m = _IN_SO_MANY_TERMS.search(q)
    if not m or re.search(r'교양|전공|전필|전선|잔여|계절|조기', q):
        return user
    terms = COUNT_WORDS_ALL.get(m[1]) or int(m[1])
    found = _left_to_divide_on_record(sel, said, judged) if judged else _left_to_divide_said(user, said)
    if not found or not found[0]:
        return user
    left, have = found
    each = left / terms
    if each == int(each):
        text = '%s학점' % number_text(each)
    else:
        text = '약 %.1f학점(학점은 정수이니 %d학점씩이면 넉넉함)' % (each, int(each) + 1)
    return answer_with(
        user,
        '졸업까지 남은 학점을 %d학기로 나눈 한 학기 학점' % terms,
        '한 학기에 %s — 남은 %s학점 ÷ %d학기. 지금 %s, 졸업 기준 130학점' % (text, number_text(left), terms, have),
        '졸업까지 남은 학점 전체를 %d학기로 나누면 한 학기에 몇 학점인지 묻는다' % terms,
        참고='한 학기에 신청할 수 있는 최대 학점은 자료에 없음',
    )


def _left_to_divide_on_record(sel, said, judged):
    """성적표에서 읽은 (남은 졸업학점, 지금 학점 글). 남은 학점을 나누는 질문이 아니거나 교양·전공의 부족이 더 크면 None."""
    if not is_judged(judged) or not about_own_record(sel):
        return None
    if not re.search(r'남은|남는|나머지|모자란|부족한|졸업', said[-1]) and not (
        len(said) > 1 and re.search(r'학기(?:로|에|씩)?\s*(?:나누|나눠)|한\s*학기에\s*(?:몇|얼마)', said[-2])
    ):
        return None
    left = _short_by(judged[0], '졸업학점')
    if _short_by(judged[0], '교양 학점') + _short_by(judged[0], '전공 학점') > left:
        return None
    return left, credit_sum(judged[0], '졸업학점')


def _left_to_divide_said(user, said):
    """성적표가 없을 때, 학생이 말한 학점과 기준을 견준 '프로그램이 확정한 값'에서 읽은 (남은 졸업학점, 지금 학점 글)."""
    if (
        len(said) < 2
        or not re.search(r'학기', said[-2])
        or not re.search(r'몇\s*학점\s*씩|한\s*학기', ' '.join(said[-2:]))
    ):
        return None
    rows = [
        x
        for x in user.get('프로그램이 확정한 값') or []
        if isinstance(x, dict) and x.get('요건') == '졸업학점' and x.get('부족 학점')
    ]
    if len(rows) != 1:
        return None
    return float(rows[0]['부족 학점']), '%s학점' % rows[0]['학생이 말한 학점']


_SHARE_CREDITS = re.compile(
    r'(?<![\d.])(\d{1,3})\s*(?:학점)?(?:을|를|은|이)?\s*(?:남은|앞으로|그냥)?\s*(두|세|네|다섯|여섯|[2-8])\s*(?:개\s*)?학기\s*(?:로|에|동안)?\s*(?:걸쳐|고르게|똑같이|균등하게)?\s*(?:나누|나눠|나눈)'
)
_LEFT_IN_TERMS = re.compile(
    r'(?<![\d.])(\d{1,3})\s*학점\s*(?:이|은|을)?\s*남\S{0,4}.{0,6}?(두|세|네|다섯|여섯|[2-8])\s*학기\s*(?:가|이|는|밖에)?\s*(?:안\s*)?남'
)
_MANY = dict(COUNT_WORDS_ALL, 다섯=5, 여섯=6, 일곱=7, 여덟=8)
_OTHER_TERMS = re.compile(
    r'^(?:그럼|그러면|근데)?(두|세|네|다섯|여섯|[2-8])(?:개)?학기(?:로|에|동안)?(?:나누|나눠들으|하)?(?:면|는|은)(?:요)?$'
)


def share_credits(kg, user, sel, said, judged):
    """'전공선택 57을 세 학기에 나눠 들으면 한 학기에 몇 학점씩이야? > 네 학기면?' — 말한 학점을 말한 학기 수로 나눈 값을 답에 넣는다."""
    q = said[-1]
    m = _SHARE_CREDITS.search(q)
    if m:
        credits, word = int(m[1]), m[2]
    else:
        other = _OTHER_TERMS.match(re.sub(r'[?？.~!]', '', bare(q)))
        before = [_SHARE_CREDITS.search(t) or _LEFT_IN_TERMS.search(t) for t in reversed(said[-4:-1])] if other else []
        m = next(filter(None, before), None)
        if not m:
            return user
        credits, word = int(m[1]), other[1]
    terms = _MANY.get(word) or int(word)
    if not 2 <= credits <= 130:
        return user
    each = credits / terms
    if each == int(each):
        text = '%s학점씩' % number_text(each)
    else:
        text = '%s%s학점씩(학점은 정수이니 한 학기에 %d학점씩이면 넉넉함)' % (
            '' if each * 4 == int(each * 4) else '약 ',
            number_text(round(each, 2)),
            int(each) + 1,
        )
    return answer_with(
        user,
        '%d학점을 %d학기로 고르게 나눈 한 학기 학점' % (credits, terms),
        '한 학기에 %s — %d학점 ÷ %d학기' % (text, credits, terms),
        '%d학점을 %d학기로 나누면 한 학기에 몇 학점인지 묻는다' % (credits, terms),
        참고='한 학기에 신청할 수 있는 최대 학점은 자료에 없음',
    )


_IS_KIND_DONE = re.compile(
    r'^(?:그럼|그러면|근데)?(기초교양|균형교양|교양|전공필수|전필|전공선택|전선|전공)(?:학점)?(?:은|는|도)?(?:그럼|이제)?(?:다)?(?:끝나|끝|채워지|채워져|차|되|돼|몇남|몇학점남|얼마남|남)\S{0,6}$'
)


def pass_kind(kg, user, sel, said, judged):
    """'(지금 듣는 거 다 패스하면 몇 학점? > 전공 몇 남는거야) 교양은 다 끝나?' — 앞의 통과한다는 가정을 이어 그 구분이 채워지는지 답에 넣는다."""
    m = _IS_KIND_DONE.match(bare(said[-1])) or (
        KIND_ONLY_QUESTION.match(bare(said[-1])) if len(said) > 1 and _IS_KIND_DONE.match(bare(said[-2])) else None
    )
    if not m or not is_judged(judged) or not about_own_record(sel) or not _passing_kept(said):
        return user
    kind = KIND_WORDS[m[1]]
    result = judge_again(kg, judged, passing=True)
    then = requirement_rows(result).get(kind + ' 학점')
    now = requirement_rows(judged[0]).get(kind + ' 학점')
    if not then or not now:
        return user
    lack = [x for x in lacking(result) if x.startswith(kind)]
    if kind == '교양':
        lack += [x for x in lacking(result) if re.match(r'기초교양|균형교양|열린|미래|AI융합|글로벌', x)]
    if lack:
        text = '아직 남음 — %s(기준 %s). 모자란 것: %s' % (then['학생'], then['기준'], ', '.join(lack))
    else:
        text = '모두 채움 — %s(기준 %s)' % (then['학생'], then['기준'])
    return answer_with(
        user,
        '지금 듣는 과목을 모두 통과했을 때의 %s(앞 질문의 가정을 이음)' % kind,
        text,
        '앞 질문처럼 지금 듣는 과목을 모두 통과한다고 볼 때 %s이 끝나는지 묻는다' % kind,
        지금까지_딴_것만_세면='%s, %s'
        % (now['학생'], '%s학점 모자람' % number_text(now['부족']) if now.get('부족') else '채움'),
    )


def _passing_kept(said):
    """통과한다는 가정이 짧은 후속 질문들을 거쳐 이어지고 있는가(앞의 네 질문까지)."""
    for before in reversed(said[:-1][-4:]):
        if PASS.search(before):
            return True
        if len(flat(before)) > 16 or re.search(r'지금\s*(?:까지|기준|은)|현재|빼고|말고|f면', before):
            return False
    return False


def must_names(kg, user, sel, said, judged):
    """'(현장실습 빼면 전공 몇인데) 전필 뭐 남음' — 이수하지 않은 전공필수 과목마다 학점과 편성된 때를 답에 넣는다."""
    if (
        not re.match(
            r'^(?:그럼|그러면|근데|아)?(?:전필|전공필수|필수)(?:은|는|이|가)?(?:과목)?(?:이제)?(?:뭐뭐|뭐|머|무엇|어떤거|어떤게|무슨과목)(?:가|이)?(?:더)?(?:남|안들|못들|빠졌|빠진)\S{0,6}$',
            bare(said[-1]),
        )
        or not is_judged(judged)
        or not about_own_record(sel)
    ):
        return user
    names = missing_required(judged)
    if not names:
        return answer_with(
            user,
            '아직 이수하지 않은 전공필수 과목',
            '없음 — 전공필수 9과목을 모두 이수함',
            '남은 전공필수 과목을 묻는다',
        )
    by_name = course_rules.by_name(kg)
    if not all(n in by_name for n in names):
        return user
    taking = {str(c.get('과목명')) for c in in_progress(judged)}
    listed = [
        '%s(%s학점, %s학년 %s학기%s)'
        % (
            n,
            number_text(course_rules.credits_of(by_name[n])),
            by_name[n]['attrs'].get('year'),
            str(by_name[n]['attrs'].get('term')).replace(',', '·'),
            ', 지금 듣는 중' if n in taking else '',
        )
        for n in names
    ]
    return answer_with(
        user,
        '아직 이수하지 않은 전공필수 과목',
        '%d과목 — %s' % (len(listed), ', '.join(listed)),
        '남은 전공필수 과목이 무엇인지 묻는다',
    )


def next_must(kg, user, sel, said, judged):
    """'(다음 학기에 뭐 들으면 좋을까) 전필은 없네?' — '학생의 학기'에 적힌 다음 학기 전공필수를, 들을 차례인 것과 더 위 학년 것으로 나눠 답에 넣는다."""
    if (
        not re.match(
            r'^(?:그럼|그러면|근데)?(?:전필|전공필수)(?:은|는|이|가)?(?:하나도)?없(?:네|어|나|음|는거|는건)\S{0,4}$',
            bare(said[-1]),
        )
        or not is_judged(judged)
        or len(said) < 2
        or not re.search(r'다음\s*학기|담\s*학기', said[-2])
        or not isinstance(user.get('학생의 학기'), dict)
    ):
        return user
    term_note = user['학생의 학기']
    opening = next((str(v) for k, v in term_note.items() if '열리는 것' in k), '')
    above = next((str(v) for k, v in term_note.items() if '위인 과목' in k), '')
    if not opening:
        return user
    due = [
        (name.strip(), when)
        for name, when in re.findall(r'([^,()]+)\(([^()]*)\)', opening)
        if name.strip() not in above
    ]
    higher = [x for x in above.split(' — ')[0].split(', ') if x and x != '없음']
    if due:
        text = '%s만 있음(%s)' % (', '.join(name for name, _when in due), ', '.join(when for _name, when in due))
    else:
        text = '네, 없음'
    if higher or due:
        text += ' — 남은 다른 전공필수는 더 위 학년이나 다른 학기에 편성되어 있어 아직 들을 차례가 아님'
    return answer_with(
        {k: v for k, v in user.items() if k != '학생의 학기'},
        '다음 학기에 들을 차례인 전공필수 과목',
        text,
        '다음 학기에 들을 전공필수가 없는지 묻는다',
        더_위_학년_편성='%s은 그 학기에 열리지만 더 위 학년 과목임' % ', '.join(higher) if higher else None,
    )


def no_year(kg, user, sel, said, judged):
    """'4학년땐 전공 하나도 안들어도 됨?' — 졸업을 말하지 않아도 그 학년 전공을 안 듣고 졸업할 수 있는지로 보고 without의 답을 넣는다."""
    q = said[-1]
    if (
        not is_judged(judged)
        or not re.search(r'[1-4]\s*학년', q)
        or not re.search(r'전공', q)
        or not re.search(r'하나도|전혀|아예|안\s*(?:들어도|듣고)', q)
        or re.search(r'졸업|채우|신입생|친구|선배', q)
    ):
        return user
    read = re.sub(r'학기에는?', '에', str(sel.get('question_resolved') or ''))
    return without(kg, user, dict(sel, question_resolved=read), [*said[:-1], q + ' 졸업하려면'], judged)


def only_ge(kg, user, sel, said, judged):
    """'(4학년땐 전공 안 들어도 됨?) 그럼 교양만 들으면 되네' — 교양만 더 들어 남은 요건을 다 채울 수 있는지를 교양 상한과 전공에 남은 것으로 셈해 답에 넣는다."""
    if not re.match(
        r'^(?:그럼|그러면|이제|그니까)*교양만(?:더|다)?(?:들으면|채우면|하면)(?:되|돼|끝|졸업)\S{0,6}$', bare(said[-1])
    ) or not is_judged(judged):
        return user
    lack = lacking(judged[0])
    if not lack:
        return user
    room = _liberal_room(kg, judged[0])
    left = _short_by(judged[0], '졸업학점')
    major_lack = [x for x in lack if re.match(r'전공필수 과목|전공 학점|전공선택', x)]
    reasons = []
    if left > room:
        reasons.append(
            '교양은 42학점까지만 졸업학점에 들어가 %s학점까지만 더 쓸 수 있는데 졸업까지 %s학점이 모자람(나머지 %s학점은 자유선택이나 전공으로)'
            % (number_text(room), number_text(left), number_text(left - room))
        )
    if major_lack:
        reasons.append('전공에 남은 것: ' + ', '.join(major_lack))
    if reasons:
        text = '교양만으로는 안 됨 — ' + '. '.join(reasons)
    else:
        text = '됨 — 교양 %s학점을 더 들으면 졸업학점까지 채움' % number_text(
            max(left, _short_by(judged[0], '교양 학점'))
        )
    sel['넘긴 학점으로 셈'] = True
    return answer_with(
        user,
        '교양만 더 들어서 졸업 요건을 다 채울 수 있는지',
        text,
        '교양만 들으면 되는지 묻는다',
        교양에서_꼭_채워야_하는_것=', '.join(x for x in lack if not re.match(r'졸업|전공', x)),
    )


def area_after(kg, user, sel, said, judged):
    """'(이번 학기 끝나면 졸업 가능? > 인문예술이 비었다고?) 그럼 계절학기에 하나 들으면 되나' — 통과한다는 가정을 이어, 빠진 영역 한 과목을 더 들었을 때를 다시 판정해 답에 넣는다."""
    q = said[-1]
    if (
        not is_judged(judged)
        or not _supposes_passing(said)
        or not re.search(r'하나\s*(?:만\s*)?(?:더\s*)?(?:들으면|채우면|하면)\s*(?:되|돼|끝|졸업)', q)
        or re.search(r'전공|전필|전선|자유', q)
    ):
        return user
    passed = judge_again(kg, judged, passing=True)
    missing = [str(x) for x in (requirement_rows(passed).get('균형교양 영역') or {}).get('빠진 영역') or []]
    if len(missing) != 1 or not was_judged(passed):
        return user
    area = missing[0]
    kind = next(
        (str(c.get('이수구분')) for c in judged[1] if area_key(area) in area_key(c.get('이수구분'))), '균형교양-' + area
    )
    after = judge_again(kg, judged, [(kind, 1)], passing=True)
    _mark_excess(sel, after)
    lack = lacking(after)
    text = '확인한 요건을 모두 채움' if not lack else '아직 모자람 — ' + ', '.join(lack)
    more = {}
    if '계절' in q:
        seasonal = _seasonal_in(kg, area)
        if seasonal:
            more['계절학기에 편성된 %s 과목' % area] = seasonal
        else:
            text = (
                '계절학기로는 안 됨 — 계절학기에 편성된 %s 과목이 없어 1학기나 2학기에 들어야 함. 그 한 과목을 들으면 '
                % area
                + text
            )
    return answer_with(
        user,
        '지금 듣는 과목을 모두 통과하고 %s 영역 한 과목을 더 들었을 때(앞 질문의 가정을 이음)' % area,
        text + '. 졸업학점 %s' % credit_sum(after, '졸업학점'),
        '%s 과목 하나만 더 들으면 되는지 묻는다' % area,
        **more
    )


def _seasonal_in(kg, area):
    """그 영역의 균형교양 가운데 계절학기에 편성된 과목들의 글."""
    return ', '.join(
        '%s(%s학점, %s)' % (c['name'], number_text(course_rules.credits_of(c)), c['attrs'].get('term'))
        for c in kg.courses.values()
        if area_key(area) in area_key(c['attrs'].get('area'))
        and '균형' in str(c['attrs'].get('classification'))
        and re.search(r'하계|동계', str(c['attrs'].get('term')))
    )


def opens(kg, user, sel, said, judged):
    """'(인문예술이 비었다고? > 계절학기에 하나 들으면 되나) 뭐가 열리는데' — 앞에서 말한 영역에서 앞에서 말한 학기에 열리는 과목을 답에 넣는다."""
    if (
        not re.match(
            r'^(?:그럼|그러면|근데)?(?:거기)?(?:뭐가|뭐|머가|어떤게|어떤과목이|무슨과목이|뭐뭐)(?:열리|열려|열림|개설|있는데|있어|있나)\S{0,5}$',
            bare(said[-1]),
        )
        or len(said) < 2
    ):
        return user
    recent = area_key(' '.join(said[-3:-1]))
    m = re.search(r'계절|여름|겨울|([12])\s*학기', said[-2])
    areas = {
        area_key(c['attrs'].get('area')): re.sub(r'^\d+\.?', '', str(c['attrs'].get('area')))
        for c in kg.courses.values()
        if '균형' in str(c['attrs'].get('classification')) and c['attrs'].get('area')
    }
    said_areas = [key for key in areas if re.sub(r'^\d+\.?', '', key) in recent]
    if not m or len(said_areas) != 1:
        return user
    area, term = said_areas[0], m[1]
    in_area = [c for c in kg.courses.values() if area_key(c['attrs'].get('area')) == area]
    if term:
        courses = [c for c in in_area if term in str(c['attrs'].get('term')).split(',')]
    else:
        courses = [c for c in in_area if re.search(r'하계|동계', str(c['attrs'].get('term')))]
    return area_rules.list_row(
        kg,
        user,
        '%s 영역에서 %s에 열리는 과목' % (areas[area], '%s학기' % term if term else '계절학기(하계·동계)'),
        courses,
        '앞에서 말한 영역과 학기에 열리는 과목을 묻는다',
    )


def worry(kg, user, sel, said, judged):
    """'심층상담 안했는데 큰일난거?' — 그 과목이 꼭 들어야 하는 것인지와 언제 열리는지를 답에 넣는다. 성적표에 없는 과목 하나만 말했을 때."""
    q = said[-1]
    courses = courses_in_order(kg, q)
    if (
        not is_judged(judged)
        or len(courses) != 1
        or not re.search(r'안\s*(?:했|들었|들은)|못\s*(?:했|들었|들은)', q)
        or not re.search(r'큰일|망|괜찮|어떡|어쩌|늦', q)
    ):
        return user
    name, columns = courses[0]['name'], courses[0]['attrs']
    if any(str(x.get('과목명')) == name for x in judged[1]):
        return user
    if columns.get('classification') == '전공필수':
        text = '큰일은 아님 — 졸업 전까지 들으면 됨. 전공필수라 졸업하려면 꼭 들어야 하고(%s학점), %s %s학기에 열림'
    else:
        text = '문제없음 — 꼭 들어야 하는 과목이 아님(%s학점). %s %s학기에 열림'
    return answer_with(
        user,
        '%s 아직 듣지 않은 것이 문제인지' % with_josa_any(name, '을', '를'),
        text
        % (
            number_text(columns.get('credits') or 0),
            '전 학년' if str(columns.get('year')) == '전' else '%s학년' % columns.get('year'),
            str(columns.get('term')).replace(',', '·'),
        ),
        '아직 안 들은 것이 큰 문제인지 묻는다',
    )


_GRADE_RANK = {
    'A+': 9,
    'A0': 8,
    'A': 8,
    'B+': 7,
    'B0': 6,
    'B': 6,
    'C+': 5,
    'C0': 4,
    'C': 4,
    'D+': 3,
    'D0': 2,
    'D': 2,
    'F': 0,
}


def worst(kg, user, sel, said, judged):
    """'(1학년때 들은 전선 > b+ 이상은?) 제일 못본 과목이 뭐야' — 앞의 범위를 잇지 않고, 이수 내역 전체에서 성적이 가장 낮은(높은) 과목을 답에 넣는다."""
    m = re.match(
        r'^(?:그럼|그러면|근데)?(?:내가|나|저|제가)?(?:제일|가장|젤)(못본|낮은|망한|안좋은|안나온|잘본|높은|잘나온|잘받은)(?:과목|거|건|게|성적)\S{0,8}$',
        bare(said[-1]),
    )
    if not m or not is_judged(judged):
        return user
    courses = [c for c in judged[1] if letter_grade(c) in _GRADE_RANK]
    if not courses:
        return user
    highest = bool(re.search(r'잘|높', m[1]))
    ranks = [_GRADE_RANK[letter_grade(c)] for c in courses]
    rank = max(ranks) if highest else min(ranks)
    found = [c for c in courses if _GRADE_RANK[letter_grade(c)] == rank]
    listed = ', '.join(
        '%s(%s-%s학기, %s학점)' % (c['과목명'], c.get('년도'), c.get('학기'), number_text(c.get('학점') or 0))
        for c in found
    )
    return answer_with(
        user,
        '이수 내역 전체에서 성적이 가장 %s 과목' % ('높은' if highest else '낮은'),
        '%s — %s' % (letter_grade(found[0]), listed),
        '성적표 전체에서 묻는다',
    )


_WHAT_IN_TERM = re.compile(
    r'^(?:그럼|그러면|근데)?(?:다음)?([12])학기(?:에는|에|엔|는|때는|땐)(?:그럼|그러면)?(?:뭐|무엇|뭘|머|무슨과목|뭐뭐)(?:를|을)?(?:들어|들으면|들을|듣지|들음)\S{0,8}$'
)


def term_what(kg, user, sel, said, judged):
    """'(남은 전필이 다 2학기꺼야?) 1학기엔 그럼 뭐들어' — 그 학기에 열리는 남은 전공필수와, 전공선택이 모자라면 고를 수 있는 전공선택을 답에 넣는다."""
    m = _WHAT_IN_TERM.match(bare(said[-1]))
    if (
        not m
        or not is_judged(judged)
        or len(said) < 2
        or not re.search(r'전필|전공|전선', ' '.join(said[-4:-1]))
        or re.search(r'영역|균교|균형|인문|사회와|자연', said[-2])
    ):
        return user
    term = m[1]
    opening = [c for c in kg.courses.values() if term in str(c['attrs'].get('term')).split(',')]
    missing, had = missing_required(judged), _passed_or_taking(judged)
    elective = sorted(
        (
            c
            for c in opening
            if course_rules.kind_of(c) == '전공선택' and c['name'] not in had and '현장실습' not in c['name']
        ),
        key=lambda c: str(c['attrs'].get('year')),
    )
    elective_short, liberal_short = _short_by(judged[0], '전공선택 학점'), _short_by(judged[0], '교양 학점')
    text = '남은 전공필수 가운데 %s학기에 열리는 것은 %s' % (
        term,
        ', '.join(c['name'] for c in opening if c['name'] in missing) or '없음',
    )
    if elective_short and elective:
        text += '. 전공선택이 %s학점 모자라므로 %s학기에 열리는 전공선택에서 고르면 됨 — %s' % (
            number_text(elective_short),
            term,
            ', '.join('%s(%s학년)' % (c['name'], c['attrs'].get('year')) for c in elective),
        )
    elif not elective_short:
        text += '. 전공선택 기준은 이미 채움'
    if liberal_short:
        text += '. 교양도 %s학점 모자람' % number_text(liberal_short)
    return answer_with(
        {k: v for k, v in user.items() if k != '학생의 학기'},
        '%s학기에 들을 수 있는 남은 과목' % term,
        text,
        '%s학기에 무엇을 들으면 되는지 묻는다' % term,
    )


_SOME_OF = re.compile(
    r'^(?:그럼|그러면|근데)?(?:그중에서?|거기서|그중)(하나|한|둘|두|셋|세|넷|네|[1-5])(?:개|과목)?(?:만)?(?:더)?(?:들으면|이수하면|채우면)(?:전공)?(?:은|는)?(?:다)?(?:되|돼|끝|어때|어떻게|채워|되나)?\S{0,4}$'
)


def some_major(kg, user, sel, said, judged):
    """'(운체랑 데통 들으면 전공 끝나? > 뭐 더 들어야 > 4학년 1학기꺼로 골라줘) 그 중에 세개 들으면?' — 3학점 전공선택을 그만큼 들었을 때의 전공 학점을, 앞에서 듣는다고 한 과목까지 더한 때와 함께 답에 넣는다."""
    m = None if re.search(r'전선|전공선택|전필', said[-1]) else _SOME_OF.match(bare(said[-1]))
    recent = said[-6:-1]
    if (
        not m
        or not is_judged(judged)
        or len(said) < 2
        or not re.search(r'전공|전선|전필', ' '.join(recent))
        or re.search(r'교양|균교|영역|인문|사회와|자유선택', ' '.join(recent))
    ):
        return user
    count = COUNT_WORDS_ALL.get(m[1]) or int(m[1])
    earlier = _majors_to_take(kg, recent, judged)
    picked = [('전공선택', 3.0)] * count
    only_picked = judge_again(kg, judged, picked)
    if not was_judged(only_picked) or not requirement_rows(only_picked).get('전공 학점'):
        return user
    text = _major_text(only_picked)
    if earlier:
        with_earlier = judge_again(
            kg, judged, picked + [(course_rules.kind_of(c), course_rules.credits_of(c)) for c in earlier]
        )
        text = '앞에서 말한 %s까지 들으면 %s. 그 %d과목만 들으면 %s' % (
            ', '.join(c['name'] for c in earlier),
            _major_text(with_earlier),
            count,
            text,
        )
    still_missing = set(missing_required(judged)) - {c['name'] for c in earlier}
    return answer_with(
        user,
        '3학점 전공선택 %d과목을 들었을 때의 전공 학점' % count,
        text,
        '앞에서 고른 전공선택 가운데 %d과목을 들으면 전공이 채워지는지 묻는다' % count,
        그래도_남는_전공필수=', '.join(sorted(still_missing)) or None,
    )


def _majors_to_take(kg, recent, judged):
    """최근 질문에서 '들으면'이라고 한 전공 과목 가운데 이수하지도 듣고 있지도 않은 것."""
    had, courses = _passed_or_taking(judged), []
    for before in recent:
        if re.search(r'들으면|이수하면|채우면|듣고', before):
            courses += [
                c
                for c in courses_named(kg, before)
                if c['name'] not in had and c not in courses and '전공' in course_rules.kind_of(c)
            ]
    return courses


def _major_text(result):
    """전공 학점과 전공선택이 얼마나 모자란지의 글."""
    left, elective_short = _short_by(result, '전공 학점'), _short_by(result, '전공선택 학점')
    text = '전공 %s — %s' % (
        (requirement_rows(result).get('전공 학점') or {}).get('학생'),
        '%s학점 모자람' % number_text(left) if left else '78학점을 채움',
    )
    return text + (', 전공선택도 %s학점 모자람' % number_text(elective_short) if elective_short else '')


def failed_must(kg, user, sel, said, judged):
    """'f 맞은 전필은 어떻게 해요' — 다시 이수해야 한다는 것과 재수강하면 기록이 어떻게 되는지를 답에 넣는다. 성적표가 없는 대화만."""
    q = said[-1]
    if (
        judged
        or not re.search(r'(?<![A-Za-z])[Ff](?![A-Za-z])|에프', q)
        or not re.search(r'전필|전공\s*필수', q)
        or not re.search(r'어떻게|어떡|다시|재수강|해야', q)
        or re.search(r'학번|평점|성적은', q)
    ):
        return user
    return answer_with(
        user,
        'F를 받은 전공필수 과목을 어떻게 해야 하는지',
        '다시 이수해야 함 — 전공필수 9과목은 모두 이수해야 졸업할 수 있고 다른 과목으로 대체할 수 없음. 재수강할 수 있고, 재수강하면 전에 들은 기록은 지워져 학점이 두 번 셈해지지 않음',
        'F를 받은 전공필수를 어떻게 해야 하는지 묻는다',
        자료에_없는_것='재수강한 과목의 성적 상한',
    )


# 학기와 함께 묻는 질문
_CAN_IN_TERM = re.compile(
    r'(?:([1-4])\s*학년\s*)?([12])\s*학기[^?.!]{0,16}?(?:들을\s*수|들어도|들을\s*(?:까|만)|수강|신청|열리|열려|되나|돼|가능|있)'
)


def can_then(kg, user, sel, said, judged):
    """'(필수 뭐 남음 >) 그거 3학년 1학기에 한번에 다 들을 수 있나요?'·'(운영체제 또 떨어지면 >) 바로 다음 1학기에 다시 들을 수 있어요?' — 앞에서 말한 과목들이 그 학기에 열리는지를 답에 넣는다."""
    q = said[-1]
    m = _CAN_IN_TERM.search(q)
    if not m or re.search(r'같이|함께|교양|균교|전선|학점', q):
        return user
    named = course_rules.courses_named_or_short(kg, q)
    again = re.search(r'다시|재수강', q)
    if again and named:  # '데통 내년 1학기에 다시 들을 수 있나' — 열리는 학기면 앞선 규칙의 답으로 충분하다
        courses = named
        if all(m[2] in course_rules.terms_of(c) for c in courses):
            return user
    elif len(said) < 2 or named or not POINT.search(q):
        return user
    else:
        courses = follow_up_rules.courses_pointed_at(kg, sel, said, judged, left='다시' not in q)
    if not courses or len(courses) > 9 or any(not course_rules.terms_of(c) for c in courses):
        return user
    grade, term = m[1], m[2]
    other_term = '2' if term == '1' else '1'
    opening = [c for c in courses if term in course_rules.terms_of(c)]
    closed = [c for c in courses if term not in course_rules.terms_of(c)]
    higher = [c for c in opening if grade and min(course_rules.years_of(c)) > grade]
    if closed:
        text = '안 됨 — %s학기에 열리지 않는 과목이 있음: %s' % (term, _openings_text(closed))
        if opening:
            text += '. %s학기에 열리는 것: %s' % (term, _openings_text(opening))
        if again and all(course_rules.terms_of(c) == {other_term} for c in closed):
            text += '. 다음에 들을 수 있는 때는 그다음 %s학기' % other_term
    else:
        text = '편성으로는 가능 — %s학기에 열림: %s' % (term, _openings_text(opening))
    names = ', '.join(c['name'] for c in courses)
    return answer_with(
        user,
        '%s을 %s%s학기에 들을 수 있는지' % (names, grade + '학년 ' if grade else '', term),
        text,
        '앞에서 말한 과목(%s)을 %s학기에 들을 수 있는지 묻는다' % (names, term),
        더_위_학년에_편성된_과목=_openings_text(higher) or None,
        자료에_없는_것=None if closed else '한 학기에 신청할 수 있는 최대 학점',
    )


def _openings_text(courses):
    """'운영체제(3학년 2학기), …' 꼴의 글."""
    return ', '.join('%s(%s)' % (c['name'], course_rules.opens_text(c)) for c in courses)


_NOW_IN_TERM = re.compile(
    r'([1-4])학년([12])학(?:긴데|기긴데|기)(?:(?<=긴데)|인데|이에요|이예요|예요|에요|입니다|이야|야|이고|인|올라|복학|됐|되는데|시작)'
)


def my_term(kg, user, sel, said, judged):
    """'이제 2학년 2학긴데 전공필수 뭐 들어야돼 > 전선은?' — 말한 학년·학기에 들을, 아직 이수하지 않은 전공필수나 전공선택을 답에 넣는다."""
    q = said[-1]
    now, follows_up = _term_now(said)
    kind_said = re.search(r'전공\s*필수|전필|전공\s*선택|전선', q)
    if (
        not is_judged(judged)
        or not now
        or not kind_said
        or not follows_up
        and not re.search(r'뭐|무엇|뭘|머|들어야|들을|어떤|무슨|추천|들으면', q)
        or re.search(r'친구|후배|선배|다음', q)
    ):
        return user
    grade, term = now
    kind = '전공필수' if re.search('필', kind_said[0]) else '전공선택'
    had = _passed_or_taking(judged)
    left = [
        c
        for c in course_rules.majors(kg)
        if course_rules.kind_of(c) == kind and c['name'] not in had and term in course_rules.terms_of(c)
    ]
    any_grade = [c for c in left if len(course_rules.years_of(c)) == 4]
    this_grade = [c for c in left if grade in course_rules.years_of(c) and c not in any_grade]
    lower = [c for c in left if max(course_rules.years_of(c)) < grade]
    higher = [c for c in left if min(course_rules.years_of(c)) > grade]
    failed = {str(c.get('과목명')) for c in judged[1] if letter_grade(c) in FAILED_GRADES}
    return answer_with(
        {k: v for k, v in user.items() if k != '학생의 학기'},
        '%s학년 %s학기에 들을, 아직 이수하지 않은 %s' % (grade, term, kind),
        _to_take_text(this_grade, failed) or '%s학년 %s학기에 편성된 것 가운데 남은 %s은 없음' % (grade, term, kind),
        '지금 %s학년 %s학기인 학생이 이번 학기에 들을 %s을 묻는다' % (grade, term, kind),
        **{
            '아래 학년 과목 가운데 %s학기에 열리는 남은 것' % term: _to_take_text(lower, failed),
            '위 학년(나중에 들을) %s학기 과목'
            % term: ', '.join('%s(%s학년)' % (c['name'], min(course_rules.years_of(c))) for c in higher),
            '학년과 관계없이 들을 수 있는 것': _to_take_text(any_grade, failed),
        }
    )


def _term_now(said):
    """((학년, 학기), 앞 질문에서 이어진 것인가). 지금이 몇 학년 몇 학기인지 말한 질문이나, 그 뒤에 구분만 짧게 이어 물은 질문에서 읽는다. 없으면 (None, …)."""
    texts = [bare(t) for t in said[-3:]]
    m = _NOW_IN_TERM.search(texts[-1])
    follows_up = not m and len(texts) > 1 and bool(KIND_ONLY_QUESTION.match(texts[-1]))
    if follows_up:
        m = _NOW_IN_TERM.search(texts[-2])
        if not m and len(texts) > 2 and KIND_ONLY_QUESTION.match(texts[-2]):
            m = _NOW_IN_TERM.search(texts[-3])
    return ((m[1], m[2]) if m else None), follows_up


def _to_take_text(courses, failed):
    """'운영체제(3학점), …' 꼴의 글. 전에 학점을 얻지 못한 과목이면 그것도 적는다."""
    return ', '.join(
        '%s(%s학점%s)'
        % (
            c['name'],
            number_text(course_rules.credits_of(c)),
            ', 전에 F·W라 다시 들어야 학점이 됨' if c['name'] in failed else '',
        )
        for c in courses
    )


# 앞에서 말한 과목을 들었을 때
_TOGETHER = re.compile(r'(?:같이|함께|묶어서)')


def with_(kg, user, sel, said, judged):
    """'(고급자료구조 >) 이번 2학기에 그거랑 같이 들을 만한 필수는요' — 앞에서 말한 과목과 같은 학기에 열리는, 이수하지 않은 전공필수를 답에 넣는다."""
    q = said[-1]
    if not is_judged(judged) or not _TOGETHER.search(q) or not re.search(r'필수|전필', q) or re.search(r'교양|영역', q):
        return user
    pointed = follow_up_rules.courses_pointed_at(kg, sel, said, judged, left=True)
    if not pointed:
        return user
    m = re.search(r'([12])\s*학기', q)
    terms = {m[1]} if m else {t for c in pointed for t in course_rules.terms_of(c)}
    if len(terms) != 1:
        return user
    term = terms.pop()
    by_name = course_rules.by_name(kg)
    skip = {c['name'] for c in pointed} | {str(c.get('과목명')) for c in in_progress(judged)}
    left = [
        by_name[n]
        for n in missing_required(judged)
        if n in by_name and n not in skip and term in course_rules.terms_of(by_name[n])
    ]
    with_credits = [c for c in left if course_rules.credits_of(c)]
    without_credits = [c for c in left if not course_rules.credits_of(c)]
    names = ', '.join(c['name'] for c in pointed)
    return answer_with(
        user,
        '%s학기에 %s과 함께 들을 수 있는, 아직 이수하지 않은 전공필수' % (term, names),
        (
            '%d과목 — %s' % (len(with_credits), ', '.join(map(course_rules.course_text, with_credits)))
            if with_credits
            else '없음'
        ),
        '%s과 같은 학기에 들을 수 있는 남은 전공필수를 묻는다' % names,
        따로_남은_0학점_전공필수=', '.join(map(course_rules.course_text, without_credits)) or None,
    )


_AFTER_TAKING = re.compile(
    r'^(?:그럼|그러면|근데|만약)?(?:이|그|저)?(?:과목)?(둘|셋|넷|두개|세개|네개|두과목|세과목|네과목|그거|그것|그것들|그과목들?|걔네|얘네|거기까지|그것까지|그거까지)(?:를|을)?(?:까지)?(?:다|모두|전부)?(?:들으면|이수하면|따면|통과하면|패스하면)'
)


def after_these(kg, user, sel, said, judged):
    """'(고급자료구조 > 같이 들을 필수는 >) 셋 다 들으면 전필 뭐 남아요' — 앞에서 말한 과목을 더해 다시 판정한 뒤 무엇이 남는지를 답에 넣는다."""
    q = said[-1]
    m = _AFTER_TAKING.match(bare(q))
    if (
        not is_judged(judged)
        or not m
        or len(said) < 2
        or not re.search(r'남|뭐|몇|되|돼|채|끝|부족|모자|졸업', bare(q)[m.end() :])
    ):
        return user
    count = next((number for word, number in COUNT_WORDS_ALL.items() if m[1].startswith(word)), None)
    courses = _these_courses(kg, sel, said, judged, count)
    if not courses or len(courses) > 6 or not any(map(course_rules.credits_of, courses)):
        return user
    then = judge_changed(kg, judged, courses, (lambda c: 'P') if _supposes_passing(said) else None)
    if not was_judged(then):
        return user
    lack, more = lacking(then), {}
    if re.search(r'전필|필수', q):
        text = '전공필수 %s' % _required_text(then)
        more['졸업까지 모자란 다른 요건'] = ', '.join(x for x in lack if not x.startswith('전공필수')) or '없음'
    elif re.search(r'전공|교양|전선|균교', q):
        kind = next(k for k, pattern in _KIND_PATTERNS if re.search(pattern, q))
        row = requirement_rows(then).get(kind + ' 학점')
        if not row:
            return user
        text = '%s %s(기준 %s, %s)' % (kind, row.get('학생'), row.get('기준'), _met_or_short(row))
    else:
        text = '모자란 요건: ' + ', '.join(lack) if lack else '확인한 요건은 모두 채움'
        text += '. 졸업학점 %s' % total(then).get('학생')
    _mark_excess(sel, then)
    names = ', '.join(c['name'] for c in courses)
    return answer_with(
        user,
        '%s을 모두 이수했을 때 남는 것' % names,
        text,
        '앞에서 말한 %s을 모두 들었다고 볼 때 무엇이 남는지 묻는다' % names,
        **more
    )


def _these_courses(kg, sel, said, judged, count):
    """'그거'·'셋 다'가 가리키는 아직 이수하지 않은 과목들. 가까운 답, 앞 질문, 그 전 답의 차례로 보아 말한 수와 맞는 첫 묶음. 없으면 None."""
    by_name, passed = course_rules.by_name(kg), passed_names(judged)
    in_answer = [by_name[n] for n in sel.get('가까운 답의 과목') or [] if n in by_name and n not in passed]
    in_older_answer = [by_name[n] for n in sel.get('그 전 답의 과목') or [] if n in by_name and n not in passed]
    in_question = [
        c for t in said[-3:-1] for c in course_rules.courses_named_or_short(kg, t) if c['name'] not in passed
    ]
    if re.search(r'필수|전필', ' '.join(said[-3:])):
        required = _required_if_any
    else:
        required = list
    groups = [
        required(in_answer),
        in_question,
        required(in_answer) + in_question,
        required(in_answer) + required(in_older_answer),
    ]
    if _TOGETHER.search(said[-2]):  # '그거랑 같이 들을 만한 필수는 > 셋 다 들으면'
        everything = required(in_older_answer) + required(in_question) + required(in_answer)
        groups.insert(0, [c for c in everything if course_rules.credits_of(c)])
    for group in groups:
        courses = list({c['name']: c for c in group}.values())
        if courses and (not count or len(courses) == count):
            return courses
    return None


def _required_if_any(courses):
    """전공필수 과목이 있으면 그것만, 없으면 모두."""
    return [c for c in courses if course_rules.kind_of(c) == '전공필수'] or courses


def if_fail(kg, user, sel, said, judged):
    """'(이번 학기 다 통과하면 >) 운영체제 또 떨어지면요..?' — 듣는 과목 가운데 그 과목만 통과하지 못했을 때 새로 모자라게 되는 요건을 답에 넣는다."""
    q = said[-1]
    m = _DROP.search(q)
    if (
        not is_judged(judged)
        or not m
        or _ALL_BUT_THIS.search(q)
        or str(((user.get('계산') or [{}])[0] or {}).get('계산', '')).startswith('듣는 과목 가운데')
    ):
        return user
    before, after = q[: m.start()], q[m.end() :]
    named = {c['name'] for c in course_rules.courses_named_or_short(kg, before)}
    failing = [c for c in in_progress(judged) if str(c.get('과목명')) in named]
    if not failing or len(flat(after)) > 14 or re.search(r'재수강|다시|언제|몇\s*번', after):
        return user
    failing_ids = {id(c) for c in failing}
    then = judge_changed(kg, judged, change=lambda c: 'F' if id(c) in failing_ids else 'P')
    all_passed = judge_changed(kg, judged, change=lambda c: 'P')
    if not was_judged(then):
        return user
    lack_anyway, lack = lacking(all_passed), lacking(then)
    new = [x for x in lack if x not in lack_anyway]
    more = {}
    if any(str(c.get('이수구분')).startswith('전공필수') for c in failing):
        more['전공필수'] = _required_text(then) + ' — 전공필수는 다른 과목으로 대신할 수 없어 다시 이수해야 함'
    _mark_excess(sel, then)
    names = ', '.join(str(c['과목명']) for c in failing)
    return answer_with(
        user,
        '지금 듣는 과목 가운데 %s만 통과하지 못하고 나머지는 모두 통과했을 때' % names,
        ('모자라게 되는 것: %s' % ', '.join(new) if new else '새로 모자라게 되는 요건 없음')
        + '. 졸업학점 %s(기준 %s)' % (total(then).get('학생'), total(then).get('기준')),
        '%s을 통과하지 못하면 요건이 어떻게 되는지 묻는다' % names,
        이_과목과_관계없이_이미_모자란_것=', '.join(x for x in lack_anyway if x in lack) or None,
        **more
    )


# 성적표에 없는데 들었다는 과목
_SAYS_TOOK = re.compile(
    r'(?<!안\s)(?<!못\s)(?<!안)(?<!못)(?:들었|들엇|이수했|땄|수강했|통과했|패스했)(?!나|었나|는지|니\?)'
)

_ASKS_VALUE = re.compile(r'몇|남|모자|부족|어케|어떻게|되나|돼|채|얼마|뭐|충족|졸업')

_KIND_PATTERNS = (
    ('전공필수', r'전필|전공\s*필수'),
    ('전공선택', r'전선|전공\s*선택'),
    ('균형교양', r'균교|균형\s*교양'),
    ('기초교양', r'기교|기초\s*교양'),
    ('교양', r'교양'),
    ('전공', r'전공'),
)


def _claimed(kg, sel, said, judged):
    """학생이 이미 들었다고 말한, 성적표에 없는 과목. 이름을 직접 말했거나 '그거 … 들었는데'로 앞의 과목을 가리켰을 때."""
    names = {str(c.get('과목명')) for c in judged[1]}
    codes = {c.get('학수번호') for c in judged[1]}
    recent, claimed = said[-5:], []
    for i, text in enumerate(recent):
        for sentence in re.split(r'[.!?\n]+', text):
            m = _SAYS_TOOK.search(sentence)
            if not m or re.search(r'들었으면|들었다면|들었어야|들었던\s*걸로|친구|선배|동기', sentence):
                continue
            courses = course_rules.courses_named_or_short(kg, sentence[: m.end()])
            if not courses and i and re.search(r'그거|그것|그건|그\s*과목', sentence):
                courses = course_rules.courses_named_or_short(kg, recent[i - 1]) or _supposed_courses(kg, sel)
            claimed += [
                c
                for c in courses
                if c['name'] not in names and c['attrs'].get('code') not in codes and c not in claimed
            ]
    return claimed


def _supposed_courses(kg, sel):
    """고르기가 '더할 과목'으로 읽은 과목들."""
    names = {
        re.sub(r'\([^()]*\)$', '', str(x)).strip()
        for asked in sel.get('물은 것') or []
        if isinstance(asked, dict)
        for x in (asked.get('가정') or {}).get('더할 과목') or []
    }
    return [c for c in kg.courses.values() if c['name'] in names]


_NOT_SHOWN = re.compile(r'성적표\S{0,2}\s*(?:안|없|빠[졌져]|누락)|(?:안|않)\s*(?:떠|뜨|나와|나오|보이|올라)')


def _area_with_and_without(claimed, then, now):
    """말한 과목이 드는 요건마다 넣은 값과 성적표만의 값."""
    rows, before = requirement_rows(then), requirement_rows(now)
    kinds = dict.fromkeys(course_rules.kind_of(c) for c in claimed)
    names = [r for k in kinds for r in ('%s 영역' % k, '%s 학점' % k, '%s 과목' % k) if r in rows]
    if not names:
        return None
    text = lambda row: '%s(%s)' % (row.get('학생'), _met_or_short(row) + _missing(row))
    return '%s을 넣으면 %s. 성적표에 있는 것만으로는 %s' % (
        ', '.join(c['name'] for c in claimed),
        ', '.join('%s %s' % (r, text(rows[r])) for r in names),
        ', '.join('%s %s' % (r, text(before[r])) for r in names),
    )


def _missing(row):
    gone = row.get('빠진 영역') or row.get('빠진 과목') or []
    return ', 빠진 것 %s' % '·'.join(gone) if gone else ''


def claim(kg, user, sel, said, judged):
    """'(데통은 왜 없지 작년에 들었는데 >) 그거까지 치면 전필 어케됨'·'통계학도 들었거든 성적표엔 안뜨는데 그거 넣으면 교양 몇학점임' — 들었다고 말한 과목까지 넣은 값과 성적표만의 값을 둘 다 답에 넣는다."""
    q = said[-1]
    if (
        not is_judged(judged)
        or not (_ASKS_VALUE.search(q) or _NOT_SHOWN.search(q))
        or _DROP.search(q)
        or re.search(r'성적표\s*(?:기준)?(?:으로|대로)만|자유\s*선택|왜', q)
        or re.search(r'학기|학년', re.split(_SAYS_TOOK, q)[-1])
    ):
        return user
    claimed = _claimed(kg, sel, said, judged)
    if not claimed or len(claimed) > 5:
        return user
    kind = next((k for k, pattern in _KIND_PATTERNS if re.search(pattern, q)), None)
    asks_all = re.search(r'전체|졸업|전부|남는\s*(?:거|건|것)|뭐\s*(?:가\s*)?남', q)
    named_here = {c['name'] for c in course_rules.courses_named_or_short(kg, q)}
    if (
        not (kind or asks_all or _NOT_SHOWN.search(q))
        or named_here - {c['name'] for c in claimed}
        or not (
            re.search(r'그거|그것|치면|넣으면|더하면|포함|까지|합치|쳐|치고', q)
            or named_here
            or asks_all
            and len(flat(q)) <= 24
        )
    ):
        return user
    then = judge_changed(kg, judged, claimed)
    if not was_judged(then):
        return user
    names = ', '.join(c['name'] for c in claimed)
    if (
        not (kind or asks_all) or kind == '균형교양' and '영역' in q
    ):  # '들었는데요? 성적표에 안 뜨나 봐요' — 그 과목이 드는 영역
        text = _area_with_and_without(claimed, then, judged[0])
        if not text:
            return user
    elif kind and not asks_all:
        if kind != '전공필수' and not requirement_rows(judged[0]).get(kind + ' 학점'):
            return user
        with_claimed, on_record = (
            _required_text(result) if kind == '전공필수' else _credits_text(result, kind)
            for result in (then, judged[0])
        )
        text = '%s을 넣으면 %s %s. 성적표에 있는 것만으로는 %s' % (names, kind, with_claimed, on_record)
    else:
        text = '%s을 넣으면 남는 것: %s. 성적표에 있는 것만으로는: %s' % (
            names,
            ', '.join(lacking(then)) or '없음',
            ', '.join(lacking(judged[0])) or '없음',
        )
    _mark_excess(sel, then)
    return answer_with(
        user,
        '성적표에 없지만 들었다고 한 %s을 넣은 값과 성적표 값' % names,
        text,
        '들었다고 말한 %s까지 넣으면 어떻게 되는지 묻는다. 두 값을 모두 답한다' % names,
        덧붙일_말='성적표에 없는 과목은 말씀하신 내용이 맞을 때의 값임',
    )


def least(kg, user, sel, said, judged):
    """'나머지까지 다 채우려면 최소 몇 학점 들어야 돼요?' — 빠진 전공필수와 영역을 먼저 더하고, 그 뒤에도 모자란 학점을 겹치지 않게 더한 값을 답에 넣는다."""
    q = said[-1]
    if (
        not is_judged(judged)
        or not re.search(r'(?:최소|적어도|최소한)[^?.!]{0,12}몇\s*학점', q)
        or not re.search(r'나머지|남은|더|앞으로|채우', q)
        or re.search(r'전공|전필|전선|교양|영역|학기|평균', q)
    ):
        return user
    base = judged
    if _supposes_passing(said):
        base = (
            judge_changed(kg, judged, change=lambda c: 'P'),
            [dict(c, 성적='P') if not letter_grade(c) else c for c in judged[1]],
        )
    needed = _least_courses(kg, base)
    if needed is None:
        return user
    parts = [text for _course, text in needed]
    adds = [course for course, _text in needed]
    then = judge_changed(kg, base, adds)
    left = _short_by(then, '졸업학점')
    if not was_judged(then) or not adds and not left:
        return user
    rest = max(left, _short_by(then, '교양 학점') + _short_by(then, '전공 학점'))
    if rest:
        parts.append('그 뒤에도 모자란 학점 %s학점%s' % (number_text(rest), '(' + ', '.join(lacking(then)) + ')'))
    return answer_with(
        user,
        '남은 요건을 모두 채우는 데 필요한 최소 학점',
        '%s학점 — %s' % (number_text(sum(map(course_rules.credits_of, adds)) + rest), ' + '.join(parts)),
        '남은 요건을 모두 채우려면 최소 몇 학점을 더 들어야 하는지 묻는다',
        참고='한 과목이 두 요건을 함께 채우는 것을 겹쳐 세지 않은 값',
    )


def _least_courses(kg, judged):
    """꼭 들어야 하는 빠진 과목들의 (과목, 학점 글): 빠진 전공필수와, 빠진 균형교양 영역마다 학점이 가장 적은 과목. 정할 수 없으면 None."""
    by_name, needed = course_rules.by_name(kg), []
    for name in missing_required(judged):
        if name not in by_name:
            return None
        course = by_name[name]
        needed.append((course, '%s %s학점' % (name, number_text(course_rules.credits_of(course)))))
    for row in _short_rows(judged[0]):
        if row['요건'] in ('미래설계', 'AI융합기초', '열린사고와표현', '글로벌의사소통'):
            return None
        if row['요건'] != '균형교양 영역':
            continue
        for area in row.get('빠진 영역') or []:
            in_area = [
                c
                for c in kg.courses.values()
                if course_rules.kind_of(c) == '균형교양'
                and area_key(re.sub(r'^\d+\.?', '', str(c['attrs'].get('area')))) == area_key(area)
                and course_rules.credits_of(c)
                and course_rules.terms_of(c)
            ]
            if not in_area:
                return None
            smallest = min(in_area, key=course_rules.credits_of)
            needed.append(
                (smallest, '%s 영역 1과목 최소 %s학점' % (area, number_text(course_rules.credits_of(smallest))))
            )
    return needed


def free_sub(kg, user, sel, said, judged):
    """'(전공필수·균형교양 영역이 남음 >) 자유선택 많이 들은걸로 그것들 때우면 안되나' — 필수 과목과 교양 영역은 자유선택 학점으로 채울 수 없다는 것을 답에 넣는다."""
    q = said[-1]
    if (
        not re.search(r'자유\s*선택|자선', q)
        or not re.search(r'때[우워]|메[꾸우꿔워]|대체|대신|퉁|채[우워]', q)
        or not (
            re.search(r'그것들?|그거|필수|전필|영역|균교|균형|기초|나머지|남은', q)
            or re.search(r'대체|대신', q)
            and re.search(r'필수|영역', str(sel.get('question_resolved') or ''))
        )
        or re.search(r'자유\s*선택\S{0,3}\s*(?:을|를|은|이|도)?\s*(?:남|모자|부족)|졸업\s*(?:학점|잔여)', q)
    ):
        return user
    if judged:
        return _free_sub_on_record(user, judged)
    if not re.search(r'필수|전필|영역', q):
        return user
    return answer_with(
        user,
        '전공필수나 교양 영역 요건을 자유선택 학점으로 채울 수 있는지',
        '안 됨 — 전공필수는 지정된 9과목을, 교양 영역은 그 영역의 과목을 이수해야 채워짐. 자유선택 학점은 졸업 잔여학점에 들어감',
        '필수 요건을 자유선택으로 대신할 수 있는지 묻는다',
    )


def _free_sub_on_record(user, judged):
    """성적표가 있으면 남은 필수 과목과 교양 영역의 이름까지 적은 답."""
    if not is_judged(judged):
        return user
    lack = [
        x
        for x in lacking(judged[0])
        if x.startswith(('전공필수', '균형교양 영역', '기초교양', '미래설계', 'AI융합기초', '열린사고', '글로벌'))
    ]
    if not lack:
        return user
    return answer_with(
        user,
        '남은 요건(%s)을 자유선택 학점으로 채울 수 있는지' % ', '.join(lack),
        '안 됨 — 전공필수는 지정된 과목을, 교양 영역은 그 영역의 과목을 이수해야 채워지고, 자유선택 학점을 아무리 많이 들어도 대신할 수 없음',
        '남은 필수 과목과 교양 영역을 자유선택 학점으로 대신할 수 있는지 묻는다',
        자유선택_학점이_들어가는_곳='졸업학점(졸업 잔여학점)',
    )


def the_one_i_took(kg, user, sel, said, judged):
    """'표준현장실습 여름에 한 거 몇 학점으로 들어갔어? 전필이야 전선이야?' — 이름이 비슷한 과목 여럿 가운데 성적표에 있는 것 하나로 답한다."""
    q = str(said[-1])
    if (
        not judged
        or not about_own_record(sel)
        and not re.search(r'(?:내가|제가|나|저)\s', q)
        and not re.search(r'(?:한|들은|했던|들었던)\s*(?:거|건|것|게)', q)
        or not re.search(r'(?:한|들은|했던|들었던)\s*(?:거|건|것|게)', q)
        or not re.search(r'몇\s*학점|전필|전선|이수구분|무슨\s*(?:구분|과목)', q)
        or course_rules.courses_named_or_short(kg, q)
    ):
        return user
    said_flat = flat(q)
    family = {re.sub(r'\d+$', '', n) for n in course_rules.by_name(kg) if re.search(r'\d$', n)}
    stems = [s for s in family if len(s) >= 4 and s in said_flat]
    if not stems:
        return user
    stem = max(stems, key=len)
    mine = [c for c in judged[1] if re.fullmatch(re.escape(stem) + r'\d', str(c.get('과목명')))]
    if len({c['과목명'] for c in mine}) != 1 or str(mine[-1]['과목명']) not in course_rules.by_name(kg):
        return user
    course = course_rules.by_name(kg)[str(mine[-1]['과목명'])]
    return answer_with(
        user,
        '성적표에 있는 %s' % course['name'],
        '%s — %s학점, %s(%s)'
        % (course['name'], number_text(mine[-1].get('학점')), course_rules.kind_of(course), _time_text(mine[-1])),
        '이미 들은 %s의 학점과 이수구분을 묻는다' % course['name'],
    )


def course_status(kg, user, sel, said, judged):
    """'자구 나 통과했나' — 줄임말로 부른 과목(sel의 '줄임말 과목')을 통과했는지와 들은 학기를 답에 넣는다."""
    name = sel.get('줄임말 과목')
    if not name or not judged:
        return user
    times = [c for c in judged[1] if str(c.get('과목명')) == name]
    listed = ', '.join(map(_time_text, times))
    if name in passed_names(judged):
        text = '통과함(이수) — %s' % listed
    elif times:
        text = '아직 통과하지 못함 — %s' % listed
    else:
        text = '성적표에 없음 — 듣지 않음'
    course = course_rules.by_name(kg)[name]
    return answer_with(
        user,
        '%s 이수 여부' % name,
        text,
        '%s을 통과했는지 묻는다' % name,
        이수구분='%s, 편성 %s' % (course_rules.kind_of(course), course_rules.opens_text(course)),
        지금_다시_듣는_중='맞음' if len(times) > 1 and any(not letter_grade(c) for c in times) else None,
    )


def both(kg, sel, q):
    """'균형교양은 뭐 들어야 해?' — 성적표를 넣은 학생이 요건·영역에서 들을 것을 물었으면 규정과 자기 기록을 함께 묻는 것으로 고르기 결과를 고친다. 고쳤으면 True."""
    q = str(q or '')
    kinds = {kg.nodes[n]['kind'] for n in sel.get('nodes') or [] if n in kg.nodes}
    if (
        sel.get('질문 대상') != '규정'
        or sel.get('route') != 'LOOKUP'
        or sel.get('courses')
        or not kinds & {'요건', '영역'}
        or not WHAT.search(q)
        or ELSE.search(q)
    ):
        return False
    sel['질문 대상'] = '둘 다'
    sel['대상 고침'] = '규정'
    return True


def got_parts(name, now):
    """물은 항목의 '지금' 글('부족 | 빠진 과목 운영체제')을 (채웠는가, 이름과 값)으로 바꾼 것. 읽지 못하면 None."""
    parts = [x.strip() for x in str(now).split('|')]
    if '충족' in parts:
        m = re.search(r'학생\s*(\d+(?:\.\d+)?학점)', str(now))
        return True, name + ('(%s)' % m.group(1) if m else '')
    if '부족' not in parts:
        return None
    for label in ('빠진 과목', '빠진 영역'):
        missing = next((x[len(label) :].strip() for x in parts if x.startswith(label)), None)
        if missing:
            return False, '%s 중 %s' % (name, missing)
    short = next((x for x in parts if re.fullmatch(r'부족\s*\d+(?:\.\d+)?학점', x)), None)
    if short:
        return False, '%s %s' % (name, short.split()[-1])
    return (False, name) if '학생 이수 기록 없음' in parts else None
