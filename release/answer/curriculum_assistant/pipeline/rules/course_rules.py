"""과목 하나나 여럿에 대한 규칙: 언제 열리는지, 몇 학점인지, 무엇을 먼저 듣는지, 실기 시간, 전공능력, 과목 이름.

대부분 order.py의 규칙 목록과 stages/compose.py가 부른다. 작성 입력을 받아 편성표에서 셈한 값을 '계산'에 더해 돌려주고, 맞지 않으면 받은 그대로 돌려준다.
고르기 결과(sel)를 받는 함수는 고르기가 잘못 읽은 과목 이름과 경로를 제자리에서 고친다.
파일 끝의 짧은 함수들(credits_of, years_of, course_text …)은 과목 하나의 편성표 칸을 읽는 도우미로, 다른 규칙 파일도 함께 쓴다.
"""

import json
import re
from collections import Counter

from ..graduation import course_lists
from ..knowledge import query_repair
from ..understanding import credit_observations
from . import area_rules, requirement_rules, transcript_rules
from .shared import (
    ANSWER_FIRST,
    CREDIT_Q,
    KINDS,
    ORDER,
    PEOPLE,
    TERMS,
    WITHIN,
    add_row,
    answer_with,
    area_key,
    bare,
    courses_in_order,
    courses_named,
    flat,
    flat_no_marks,
    number_text,
    put_first,
    to_json,
    with_josa_any,
)


def conditional(kg):
    """원문이 이름 앞에 조건을 붙여 적은 과목('(이공계열)자연공학계열을위한인공지능입문'). ({과목 이름: '(조건)'}, 그 과목이 든 묶음·규정·영역)을 돌려준다."""
    found = getattr(kg, '_conditional_names', None)
    if found is None:
        found = kg._conditional_names = _find_conditional(kg)
    return found


def _find_conditional(kg):
    """conditional이 돌려줄 값을 그래프에서 찾은 것."""
    printed = json.dumps(
        [[n['attrs'], [f.get('value') for f in n.get('facts') or []]] for n in kg.nodes.values()], ensure_ascii=False
    )
    names, homes = {}, set()
    for course in kg.courses.values():
        conditions = [kg.name(e['src_node']) for e in kg.inn[course['id']] if e['type'] == '조건부 선택 가능']
        if conditions and re.search(r'\([^()]{2,24}\)\s*' + re.escape(course['name']), printed):
            names[course['name']] = '(%s)' % '·'.join(dict.fromkeys(conditions))
            homes |= _homes_of(kg, course)
    return names, homes


def _homes_of(kg, course):
    """과목이 든 과목 묶음과 규정, 그 규정이 대안으로 정한 묶음, 그것들을 요구하는 영역(두 단계 위까지)."""
    around = [e['src_node'] for e in kg.inn[course['id']]]
    rules = {i for i in around if kg.nodes[i]['kind'] == '규정'}
    homes = {i for i in around if kg.nodes[i]['kind'] == '과목 묶음'} | rules
    homes |= {i for rule in rules for i in kg.targets(rule, '대안') if kg.nodes[i]['kind'] == '과목 묶음'}
    for _ in range(2):
        homes |= {
            e['src_node']
            for i in list(homes)
            for e in kg.inn[i]
            if e['type'] in ('필수 이수', '구성') and kg.nodes[e['src_node']]['kind'] == '영역'
        }
    return homes


_TOGETHER = re.compile(
    r'(?:같이|함께|동시에|한\s*학기에|한꺼번에|같은\s*(?:정규\s*)?학기에?)\s*(?:다\s*)?(?:열|개설|들을|들어|들으|듣|수강|신청|이수)|겹치는?\s*학기|학기[가는]?\s*겹'
)


def together(kg, note, sel):
    """'운영체제랑 알고리즘이 같이 열리는 학기가 몇 학기야?' — 말한 과목들의 개설 학기가 겹치는지."""
    q = str(note.get('질문') or '')
    if not _TOGETHER.search(q) or re.search(
        r'몇\s*학점|학점\S{0,2}\s*(?:합|얼마)|졸업\s*학점|합치|합\S{0,2}\s*(?:몇|얼마)', q
    ):
        return note  # '같이 들으면 몇 학점이야?'는 학점 합을 물은 것
    courses = courses_in_order(kg, q)
    if len(courses) < 2:
        courses = [kg.courses[i] for i in sel.get('courses') or [] if i in kg.courses]
    terms = {c['name']: _term_names(c) for c in courses}
    if not 2 <= len(terms) <= 6 or not all(terms.values()):
        return note
    shared = [t for t in next(iter(terms.values())) if all(t in own for own in terms.values())]
    out = put_first(
        note,
        {
            '계산': '말한 과목들이 함께 열리는 학기',
            '답': (
                '%s — 개설 학기가 겹침' % ', '.join(shared)
                if shared
                else '없음 — 개설 학기가 겹치지 않아 같은 학기에 함께 들을 수 없음'
            ),
            '과목마다 개설 학기': {name: ', '.join(own) for name, own in terms.items()},
        },
    )
    if _only_counts(note.get('그래프 조회')):
        out.pop('그래프 조회')  # 위 계산이 대신한다
    return out


def _term_names(course):
    """개설 학기 칸을 읽은 학기 이름들('1,2' → ['1학기', '2학기']). 읽지 못하는 칸이면 None."""
    return TERMS.get(flat(course['attrs'].get('term')))


def _only_counts(result):
    """조회가 센 값만 돌려주었는가(학점 조회는 아님)."""
    rows = result.get('결과') if isinstance(result, dict) else None
    return (
        rows
        and all(isinstance(r, dict) and all(isinstance(v, (int, float)) for v in r.values()) for r in rows)
        and not re.search(r'학점', json.dumps(result, ensure_ascii=False))
    )


_ASKS_TERM = re.compile(r'언제|몇\s*학년')

_TALK = ('질문', '질문 풀이', '처리', '앞 대화')  # 작성 입력에서 근거가 아닌 칸

_CELL_PIDS = {
    'CORE_COMPETENCY': '역량',
    'MAJOR_COMPETENCY_MAIN': '능력',
    'MAJOR_COMPETENCY_SECONDARY': '능력',
}  # 근거의 과목 한 줄에 싣지 않는 과목표 칸 → 그 칸 값 뒤에 붙는 말


def _asked_columns(kg, q):
    """질문이 이름이나 값으로 말한 과목표 칸 {속성 ID: 말한 값}. 다른 과목 이름에도 쓰이는 짧은 값('글로벌'·'연구')은 '역량'·'능력'이 붙었을 때만 센다."""
    asked, columns = flat(q), {}
    for pid, tail in _CELL_PIDS.items():
        values = {str(v) for c in kg.courses.values() for v in (kg.column_value(c['id'], pid) or [])}
        said = [v for v in sorted(values) if flat(v) + tail in asked or len(flat(v)) >= 5 and flat(v) in asked]
        if said or ('핵심역량' if tail == '역량' else '전공능력') in asked:
            columns[pid] = said
    return columns


def asked_cells(kg, note, sel):
    """질문이 말한 과목표 칸(핵심역량·전공능력)이 근거에 없으면 그 과목의 줄에 채워 넣는다. '언제'를 물었으면 두 학기에 열리는 교양에 '모두'를 붙인다."""
    q = str(note.get('질문') or '')
    if '구분' in q:
        note = {k: (v if k in _TALK else _without_broad_kind(v)) for k, v in note.items()}
    columns = _asked_columns(kg, q)
    asks_when = _ASKS_TERM.search(q) and '학기' not in q
    shown = _cells_shown({k: v for k, v in note.items() if k not in _TALK})
    columns = {
        pid: said
        for pid, said in columns.items()
        if not any(('핵심역량' if pid == 'CORE_COMPETENCY' else '전공능력') in cell for cell in shown)
    }
    if not columns and not asks_when:
        return note
    read = str(sel.get('question_resolved') or '').replace(' ', '')
    if not any(value in read for said in columns.values() for value in said):
        found = area_rules.by_value(kg, sel, columns)
        if found:
            note = dict(note, **{'계산': found + list(note.get('계산') or [])})
    ids = {c['attrs'].get('code'): c['id'] for c in kg.courses.values()}
    return {k: (v if k in _TALK else _fill_cells(kg, v, columns, ids, asks_when)) for k, v in note.items()}


def _without_broad_kind(value):
    """'이수구분: 전공선택'이 있는 줄에서 '구분: 전공'을 뺀 것."""
    if isinstance(value, list):
        return [_without_broad_kind(v) for v in value]
    if not isinstance(value, dict):
        return value
    kind, broad = str(value.get('이수구분') or ''), str(value.get('구분') or '')
    repeated = broad and kind != broad and kind.startswith(broad)
    return {k: _without_broad_kind(v) for k, v in value.items() if not (k == '구분' and repeated)}


def _cells_shown(value):
    """근거의 과목 줄들에 이미 적힌 칸 이름."""
    if isinstance(value, list):
        return set().union(*map(_cells_shown, value))
    if not isinstance(value, dict):
        return set()
    cells = set().union(*map(_cells_shown, value.values()))
    if '과목명' in value or '학수번호' in value:
        cells |= {re.sub(r'\W', '', k) for k, v in value.items() if v not in (None, '', [])}
    return cells


def _fill_cells(kg, value, columns, ids, asks_when):
    """근거의 과목 줄마다 물은 칸을 채운 것."""
    if isinstance(value, list):
        return [_fill_cells(kg, v, columns, ids, asks_when) for v in value]
    if not isinstance(value, dict):
        return value
    line = {k: _fill_cells(kg, v, columns, ids, asks_when) for k, v in value.items()}
    course = ids.get(line.get('학수번호')) if isinstance(line.get('학수번호'), str) else None
    if not course or '과목명' not in line:
        return line
    names = kg.column_names(course)
    for pid in columns:
        cell, name = kg.column_value(course, pid), names.get(pid)
        if cell and name and not any(re.sub(r'\W', '', name) in re.sub(r'\W', '', k) for k in line):
            line[name] = cell[0] if isinstance(cell, list) and len(cell) == 1 else cell
    terms = TERMS.get(flat(line.get('개설학기')))
    if asks_when and terms and len(terms) > 1 and kg.nodes[course]['attrs'].get('part') == '교양':
        line['개설학기'] = '%s(%s 모두)' % (line['개설학기'], '와 '.join(terms))
    return line


def both_asked(note):
    """'컴네는 전선인 거지? 이거 핵심역량은 어디 쪽이야?' — 한 번에 둘 이상 물었으면 물은 것을 글자 그대로 나눠 적어, 하나만 답하지 않게 한다."""
    parts = [p.strip() for p in re.split(r'(?<=[?？])', str(note.get('질문') or ''))]
    asked = [
        p
        for p in parts
        if (p.endswith(('?', '？')) or re.search(r'(?:줘|주세요|주라|줄래|바랍니다|궁금\S{0,4})[\s.!~]*$', p))
        and len(re.sub(r'\s|[?？]', '', p)) >= 6
    ]
    if len(asked) < 2:
        return note
    after = '질문 풀이' if '질문 풀이' in note else '질문'
    out = {}
    for key, value in note.items():
        out[key] = value
        if key == after:
            out['한 번에 물은 것(모두 답할 것)'] = asked
    return out


_YEAR_ASK = re.compile(r'몇\s*학년|언제\s*(?:들|배우|수강|이수|열|개설|편성)|학년에\s*(?:들|배우|열)')


def no_year(kg, note, sel):
    """'공수 몇 학점이고 몇 학년에 들어?' — 교양 편성표에는 학년 칸이 없다는 것을 그 과목의 값에 적어, 학년을 지어내지 않게 한다."""
    asked = '%s %s' % (note.get('질문') or '', note.get('질문 풀이') or '')
    if not _YEAR_ASK.search(asked) or re.search(r'권장|추천', asked):
        return note  # 권장 이수학기는 16쪽 권장 표에 학년까지 있음
    courses = [kg.courses[c] for c in sel.get('courses') or [] if c in kg.courses]
    names = {c['name'] for c in courses if c['attrs'].get('part') == '교양' and not c['attrs'].get('year')}
    if not names or not isinstance(note.get('근거'), list):
        return note
    return dict(note, 근거=[_say_no_grade(entry) if _is_course(entry, names) else entry for entry in note['근거']])


def _is_course(entry, names):
    """이 이름의 과목을 적은, 개설 학년이 없는 근거인가."""
    return (
        isinstance(entry, dict)
        and entry.get('종류') == '과목'
        and entry.get('항목') in names
        and isinstance(entry.get('값'), dict)
        and '개설 학년' not in entry['값']
    )


def _say_no_grade(entry):
    """개설 학년이 빈 과목 줄에, 교양 편성표에는 학년 칸이 없다는 것을 적은 것."""
    return dict(entry, 값=dict(entry['값'], **{'개설 학년': '교양 편성표에 학년 칸이 없음(학기만 적혀 있음)'}))


SEASON = '계절학기에 열리는 과목'

_SEASON = re.compile(r'여름|하계|겨울|동계|계절\s*(?:학기|수업)|계절에|방학')


def season(kg, note, sel):
    """'여름방학에 들을 수 있는 교양도 있나' — 때와 교양·전공만 말한 질문이면, 앞 대화의 조건을 빼고 그 계절학기에 열리는 과목 전체를 편성표에서 적는다."""
    q = str(note.get('질문') or '')
    named = [kind for kind, words in KINDS if re.search(words, q)]
    rest = re.sub(r'(?:기초|균형|확대)\s*교양|전공\s*(?:필수|선택)', ' ', q)
    kinds = named + [part for part in ('교양', '전공') if part in rest and not any(part in kind for kind in named)]
    if re.search(r'말고|빼고|안\s*열|안\s*여|몇\s*학점|한도|최대|수강료|정규|필수\s*교양|교양\s*필수', q):
        return note
    # '우리 학과 여름 계절학기에 전공 뭐 열려?'의 '우리 학과'는 조건이 아니다
    q = re.sub(
        r'(?:우리|저희|본|울)\s*(?:학과|과)(?:에서|에는|에|는|의)?(?=\s|$)|(?:컴공과?|컴퓨터\s*공학과?)(?:에서|에는|에|는|의)?(?=\s|$)',
        ' ',
        q,
    )
    result = note.get('그래프 조회') if isinstance(note.get('그래프 조회'), dict) else {}
    if (
        _narrower_than_season(q)
        or '이수 내역' in note
        or not _SEASON.search(q)
        or not kinds
        or sel.get('courses')
        or result.get('결과')
        or re.search(r'들은|들었|이수한|수강한|점심|사무실|언제|기간|신청', q)
        or not re.search(r'있|뭐|무엇|어떤|목록|알려|열리|열려|열어|여는|개설|추천|들을\s*수', q)
    ):
        return note
    seasons = [name for name, words in (('하계', r'여름|하계'), ('동계', r'겨울|동계')) if re.search(words, q)]
    answers = []
    for name in seasons or ['하계', '동계']:
        for kind in kinds:
            courses = [
                c['name']
                for c in kg.courses.values()
                if c['attrs'].get('classification' if kind in named else 'part') == kind
                and name in str(c['attrs'].get('term') or '')
            ]
            answers.append(
                '%s — %s'
                % (
                    '%s 계절학기에 열리는 %s 과목' % (name, kind),
                    '%d과목: %s' % (len(courses), ', '.join(courses)) if courses else '편성표에 없음',
                )
            )
    out = put_first(
        note,
        {
            '계산': SEASON,
            '답': ' / '.join(answers),
            '셈한 곳': '편성표의 개설 학기 칸 전체(앞 대화의 조건을 빼고 셈)',
        },
    )
    read = str(note.get('질문 풀이') or '')
    without_topic = re.sub(r'([가-힣A-Za-z]+)\s*관련\s*(?=교양|전공)', lambda m: m[0] if m[1] in q else '', read)
    if without_topic != read:
        out['질문 풀이'] = without_topic
    return out


def _narrower_than_season(q):
    """때와 교양·전공 말고 다른 조건이 있는가 — '다른 학과 전공', '영어 교양', '쉬운 교양'."""
    if re.search(
        r'학과|(?:다른|타|딴)\s*과|[가-힣](?<!교양)(?<!전공)(?<!전필)(?<!전선)(?<!이)과\s+(?:전공|교양)|온라인|비대면|원격|사이버|영어로|외국어로',
        q,
    ):
        return True
    before_kind = re.search(r'(\S+)\s+(?:(?:전공|기초|균형|확대|필수)\s*)?(?:교양|전공)', q)
    return before_kind and not re.search(
        r'(?:는|을|한|에|때|엔|도|만|로|뭐|무슨|어떤|이번|요|학기|방학|계절|하계|동계|여름|겨울|수업|이랑|랑|하고|과|와)$',
        before_kind[1],
    )


_SHIFT = r'미리|일찍|앞당겨|당겨서|땡겨|늦게|나중에|몰아서|미뤄|미루|저학년|고학년'

_OTHER_GRADE = re.compile(_SHIFT + r'|[1-4]\s*학년|(?<![\d.\-])[1-4]\s*-\s*[12](?![\d.\-])')

# 들어도 되는지 묻는 말. '3-1에 땡겨서 미리 듣는건 안되나'처럼 안 되는지로 묻는 말도 넣는다
_MAY_TAKE = re.compile(
    r'(?:들어도|들으면|들어\s*(?:둬도|놔도|두면|놓으면|버려도)|듣는\s*(?:거|것|게|건|걸)|듣게|(?:수강|이수|신청)(?:해도|하면|하는\s*(?:거|것|게|건|걸)|하게)?|(?:미뤄|당겨|땡겨|옮겨|앞당겨)도)\s*(?:는|은|이|가|도)?\s*(?:안\s*)?(?:돼|되|된|될|됨|됩|괜찮|상관|가능|문제|무방)'
    r'|(?:들을|(?:수강|이수|신청)할)\s*수\s*(?:는|은|가|도)?\s*(?:있|없|되|돼)|못\s*(?:듣(?:나|냐|니|는|죠|지|습)|들어(?:요|(?=\s*[?？]))|들(?:을까|나요?)|(?:수강|이수|신청)(?:하|해))'
)

_NOT_ASK = re.compile(
    r'(?:포기|취소|철회|정정|변경|휴학|복학|전과|편입|재입학|(?:부|복수|융합|연계)\s*전공|부전|복전|인정|졸업|장학금?|자퇴|면제)\s*(?:을|를)?\s*신청|신청이\s*안\s*(?:돼|되|됨|됩)|대신'
)  # 과목을 듣는 신청이 아닌 말

_THAT_COURSE = re.compile(
    r'(?<![가-힣])(?:그|이|저|요)(?:거|것|건|게|\s*(?:과목|수업|강의|애|중|둘|셋|넷|\d\s*개))|(?<![가-힣])[걔얘]|^\s*(?:(?:그럼|그러면|근데|혹시|아|음)\s+)?[1-4]\s*학년\s*(?:때|에)?(?:도|는)?\s*(?:들어도|들을\s*수|수강|이수)'
)


def other_grade(kg, note, sel):
    """'그거 4학년 1학기에 몰아서 들어도 돼?' — 편성된 학년이 아닌 때에 들어도 되는지. 그 학기에 열리는지는 편성표로 정하고, 다른 학년에 듣는 것은 원문이 정하지 않았다고 적는다."""
    q = str(note.get('질문') or '')
    if (
        not _OTHER_GRADE.search(q)
        or not _MAY_TAKE.search(q)
        or re.search(r'몇\s*(?:학점|과목|개)|재수강|다시|계절|실습|안\s*들어도|뭐|뭘|무슨|어떤|목록', q)
    ):
        return note
    courses, in_several_grades = _majors_to_move(kg, note, sel, q)
    if not 0 < len(courses) <= 8:
        return note
    said_when, grade, term = _when_to_take(q, courses)
    if (
        not said_when
        and not re.search(_SHIFT, q)
        or sel.get('route') in ('OUT_OF_SCOPE', 'SERVICE')
        or _NOT_ASK.search(q)
    ):
        return note
    if grade and all(_grade_of(c) == grade and (not term or term in _terms_printed(c)) for c in courses):
        return note  # 편성된 때 그대로
    if in_several_grades and (
        not grade
        or term
        or any(grade not in _grade_of(c).split('.') for c in in_several_grades)
        or any(_grade_of(c) == grade for c in courses)
    ):
        return note
    if grade and all(_grade_of(c) == grade for c in courses):
        return put_first(note, _not_open_that_term(courses, grade, term))
    return put_first(note, _in_other_grade(courses, in_several_grades, grade, term))


def _grade_of(course):
    """편성표 학년 칸의 글('2', '3.4', '전')."""
    return str(course['attrs'].get('year') or '')


def _terms_printed(course):
    """편성표 개설학기 칸의 학기들('1,2' → ['1', '2'])."""
    return str(course['attrs'].get('term')).split(',')


def _majors_to_move(kg, note, sel, q):
    """옮겨 들으려는 전공 과목 (한 학년에 편성된 것, 여러 학년에 편성된 것). 이름이 없으면('그거 4학년 때 들어도 돼요?') 고르기가 이은 과목으로 본다."""
    courses = courses_in_order(kg, q) or courses_in_order(kg, note.get('질문 풀이'))
    several = []
    if not courses and _THAT_COURSE.search(q) and (sel or {}).get('route') not in ('OUT_OF_SCOPE', 'SERVICE'):
        courses = [kg.courses[i] for i in (sel or {}).get('courses') or [] if i in kg.courses]
        several = [c for c in courses if re.fullmatch(r'[1-4](?:\.[1-4])+', _grade_of(c))]
        if any(
            not kind_of(c).startswith('전공') or c not in several and not re.fullmatch(r'[1-4]', _grade_of(c))
            for c in courses
        ):
            return [], []
    if not courses and re.search(r'미뤄|미루', q):  # '3-1에 네 개는 빡센데 하나만 4학년으로 미뤄도 돼?'
        named = by_name(kg)
        said = [m.get('언급') if isinstance(m, dict) else m for m in (sel or {}).get('mentions') or []]
        courses = [named[x] for x in said if x in named]
    in_one = [
        c
        for c in courses
        if kind_of(c).startswith('전공')
        and re.fullmatch(r'[1-4]', _grade_of(c))
        and re.fullmatch(r'[12](?:,[12])?', str(c['attrs'].get('term') or ''))
    ]
    return in_one, several


def _when_to_take(q, courses):
    """들으려는 때 (때를 말했는가, 학년, 학기). 학생의 지금 학년이나 과목이 편성된 학년을 말한 것은 들으려는 때가 아니다."""
    end = [m.end() for m in _MAY_TAKE.finditer(q)][-1]
    # '1학년 때 이산수학 못 들었는데 2학년 때 들어도 돼?'의 들을 학년은 2학년
    said = [
        m
        for m in re.finditer(r'([1-4])\s*학년(?:\s*([12])\s*학기)?|(?<![\d.\-])([1-4])\s*-\s*([12])(?![\d.\-])', q)
        if m.start() < end
        and not re.match(
            r'\s*(?:때|에|때는|에는|땐)?\s*(?:과목|편성|전공|전필|전선|꺼|거|수업|못|안|놓[친쳤치]|빼먹|빠[뜨트]|(?:꼭\s*|원래\s*)?(?:들어야|들었어야|들었던|배우는|배웠|이수해야|수강해야|했어야))',
            q[m.end() :],
        )
    ]
    last = said[-1] if said else None
    grade, term = ((last[1] or last[3]), (last[2] or last[4])) if last else (None, None)
    me = re.search(r'([1-4])\s*학년\s*(?:인데|이고|이야|이에요|예요|입니다|이라|이면|생(?:인데|이)|인(?=\s))', q)
    if not me:
        return bool(last), grade, term
    # '저 2학년인데 3학년 알고리즘 들을 수 있어요?'의 3학년은 과목의 학년이고 들을 학년은 2학년
    if (
        not last
        or grade == me[1]
        and not term
        or all(_grade_of(c) == grade for c in courses)
        and me[1] != grade
        and (
            not re.match(r'\s*(?:에|때|올라|되면|돼서|되어|가서|가면)', q[last.end() :])
            or re.match(r'\s*(?:에|때)\s*(?:열리|열려|배우|듣|편성|개설|나오|하|있)\S*(?:는|된|던)\s', q[last.end() :])
        )
    ):
        return True, me[1], None
    return True, grade, term


def _not_open_that_term(courses, grade, term):
    """학년은 편성표와 같고 학기만 다른 과목들."""
    closed = [c for c in courses if term and term not in _terms_printed(c)]
    return {
        '계산': '말한 학기에 열리는지',
        '답': ', '.join(
            '%s: 편성표의 %s학년 %s학기 과목이라 %s학년 %s학기에는 열리지 않음'
            % (c['name'], _grade_of(c), '·'.join(_terms_printed(c)), grade, term)
            for c in closed
        ),
    }


def _in_other_grade(courses, in_several_grades, grade, term):
    """편성된 학년이 아닌 때에 듣는 것에 대해 자료가 말하는 것."""
    printed = {}
    for c in courses:
        when = '%s학년 %s학기' % (_grade_of(c), '·'.join(_terms_printed(c)))
        printed.setdefault(when, []).append(c['name'])
    where = ', '.join(
        ('%s: %s' % ('·'.join(names), when) if len(printed) > 1 else '%s 편성표의 %s' % ('·'.join(names) + ':', when))
        for when, names in printed.items()
    )
    closed = [c['name'] for c in courses if term and term not in _terms_printed(c)]
    only = {t for c in courses for t in _terms_printed(c)}
    if not term and grade and len(only) == 1:
        fits = '. %s학기에만 열리므로 %s학년에 듣는다면 %s학년 %s학기' % (*only, grade, grade, *only)
    elif not term:
        fits = ''
    elif closed:
        fits = '. %s: 편성표에서 %s학기에 열리지 않아 %s학년 %s학기에는 개설 학기가 맞지 않음' % (
            '·'.join(closed),
            term,
            grade,
            term,
        )
    else:
        fits = '. %s학년 %s학기에도 개설 학기(%s학기)는 맞음' % (grade, term, term)
    answer = (
        '%s 과목%s. 편성된 학년이 아닌 때에 듣는 것을 막는 규정도, 된다고 정한 규정도 원문·학사담당자 답에 없음'
        % (where, fits)
    )
    if in_several_grades:
        answer = '과목마다 다름 — %s / %s' % (
            answer,
            ' / '.join(
                '%s: 편성 학년(%s학년)에 %s학년이 들어 있음'
                % (
                    '·'.join(c['name'] for c in in_several_grades if _grade_of(c) == grades),
                    grades.replace('.', '·'),
                    grade,
                )
                for grades in dict.fromkeys(map(_grade_of, in_several_grades))
            ),
        )
    return {'계산': '편성된 학년이 아닌 때에 듣는 것', '답': answer}


def credit_names(kg, members, text):
    """'인문예술은 1학점짜리 체육도 돼?' — 영역에서 질문이 말한 학점의 과목 이름(많으면 과목 수). 학점을 모르는 과목이 섞였으면 {}."""
    said = {int(x) for x in re.findall(r'(\d)\s*학점\s*(?:짜리|과목)', str(text or ''))}
    if len(said) != 1:
        return {}
    credits = said.pop()
    known = [
        kg.nodes[c]
        for c in members
        if (kg.nodes.get(c) or {}).get('kind') == '과목' and kg.nodes[c]['attrs'].get('credits') is not None
    ]
    if len(known) != len(set(members)):
        return {}
    names = sorted({c['name'] for c in known if c['attrs']['credits'] == credits})
    if not names:
        shown = '없음'
    elif len(names) <= 25:
        shown = names
    else:
        shown = '%d과목' % len(names)
    return {'그 가운데 %d학점 과목' % credits: shown}


def practice_value(kg, a):
    """과목의 실기 칸 값(시간이든 주든). 없으면 0."""
    if a.get('code') not in kg.courses:
        return 0
    value = kg.column_value(kg.courses[a['code']]['id'], 'PRACTICAL_LOAD')
    return (value.get('amount') if isinstance(value, dict) else value) or 0


_BY_YEAR = re.compile(
    r'[1-4]\s+IN\s+[A-Za-z_]\w*\.`?편성학년|편성학년`?\s*(?:=|CONTAINS)\s*\[?\s*[1-4]|편성학년`?\s*(?:WHERE\s+)?\w*\s*(?:=|IN)\s*\[?\s*[1-4]',
    re.I,
)

_ANY = '전학년 과목'  # 편성표 학년 칸이 '전'인 과목(심층상담) — 학년을 정하지 않아 어느 학년의 목록에도 걸린다


def _any_note(courses):
    """전학년 과목들이 언제 열리는지까지 적은 풀이."""
    terms = '·'.join(sorted({t for c in courses for t in str(c['attrs'].get('term') or '').split(',') if t}))
    return (
        "편성표 학년 칸이 '전' — 학년을 정하지 않고 %s학기에 신청 가능" % terms
        if re.fullmatch(r'[12](?:·[12])*', terms)
        else "편성표 학년 칸이 '전' — 학년을 정하지 않음"
    )


def any_year(kg, note, sel):
    """'3학년 1학기 전필만 뽑아줘' — 학년으로 거른 조회에는 학년 칸이 '전'인 과목(심층상담)이 늘 섞이므로, 그 학년에 배정된 과목과 전학년 과목을 나누어 적는다."""
    result = note.get('그래프 조회')
    ran = str((sel.get('cypher_result') or {}).get('쿼리') or sel.get('cypher') or '')
    if not isinstance(result, dict) or '실패' in result or result.get('일부만') or not _BY_YEAR.search(ran):
        return note
    rows = result.get('결과')
    if (
        isinstance(rows, list)
        and rows
        and all(code in kg.courses for code in _codes(rows))
        and result.get('결과 수') == len(rows)
    ):
        split = _split_rows(kg, result, rows)
    elif re.search(r'\bRETURN\b[^;]*\b(?:sum|max|min|avg)\s*\(', ran, re.I) or not re.search(
        r'\bcount\s*\(', ran, re.I
    ):
        split = None  # 개수가 아닌 집계(합·최댓값)는 과목 수와 우연히 같아도 그대로 둔다
    else:
        split = _split_count(kg, result, rows)
    return dict(note, **{'그래프 조회': split}) if split else note


def _codes(rows):
    """조회 결과 줄마다의 학수번호. 과목 줄이 아니면 None."""
    return [r.get('학수번호') if isinstance(r, dict) else None for r in rows]


def _in_every_grade(kg, code):
    """학년 칸이 '전'(모든 학년)인 과목인가."""
    return str(kg.courses[code]['attrs'].get('year')) == '전'


def _split_rows(kg, result, rows):
    """과목 줄을 돌려준 조회에서 전학년 과목을 따로 적은 것. 나눌 것이 없으면 None."""
    free = [r for r in rows if _in_every_grade(kg, r['학수번호'])]
    own = [r for r in rows if not _in_every_grade(kg, r['학수번호'])]
    if not free or not own:
        return None
    narrowed_key = '칸에 그 값 하나만 인쇄된 행만 볼 때'
    # 전학년 과목만 빠진 좁힌 결과는 새 결과와 같으므로 뺀다
    narrowed = [o for o in result.get(narrowed_key) or [] if set(_codes(o.get('결과') or [])) != set(_codes(own))]
    # 결과 수에도 이름을 넣어, 수만 옮겨 적어도 전학년 과목이 빠지지 않게 한다
    called = _ANY
    if len(free) <= 3 and all(r.get('과목명') for r in free):
        called += '인 ' + ', '.join(r['과목명'] for r in free)
    out = {}
    for key, value in result.items():
        if key in ('결과의 학년·학기 칸', narrowed_key) and not narrowed:
            continue
        if key == '결과 수':
            value = '%d과목(%s까지 %d과목)' % (len(own), called, len(rows))
        elif key == '결과':
            value = own
        elif key == narrowed_key:
            value = narrowed
        out[key] = value
        if key == '결과':
            when = _any_note([kg.courses[r['학수번호']] for r in free])
            out['%s(%s, 위 결과에 넣지 않고 따로 적음)' % (_ANY, when)] = free
    return out


def _split_count(kg, result, rows):
    """개수만 돌려준 조회에 전학년 과목과 그것을 뺀 수를 더한 것. 나눌 것이 없으면 None."""
    counted = result.get('결과 값에 든 과목')
    if not (
        isinstance(counted, list)
        and counted
        and isinstance(rows, list)
        and len(rows) == 1
        and isinstance(rows[0], dict)
        and all(code in kg.courses for code in _codes(counted))
        and list(rows[0].values()) == [len(counted)]
    ):
        return None
    free = [kg.courses[code] for code in _codes(counted) if _in_every_grade(kg, code)]
    if not free or len(free) == len(counted):
        return None
    return dict(
        result,
        **{
            '그 가운데 %s(%s)' % (_ANY, _any_note(free)): [c['name'] for c in free],
            _ANY + '을 빼고 센 수': len(counted) - len(free),
        }
    )


_MOST = re.compile(
    r'(?:가장|제일|젤|더)\s*(?:\S+\s+){0,2}?(?:많|적(?!힌|혀|용|합|절|성)|몰|집중|쏠)|최다|몰[려리린]|몰빵|집중[되돼]|쏠[려리린]'
)

_HOW_MANY = re.compile(r'몇\s*(?:개|과목|가지|갠)|개수|갯수|과목\s*수(?![정강])')

_TAKE = re.compile(r'듣|들[어으을]|수강|이수|필요|채[우워]|(?:개|과목|가지)\s*까지')

_EACH_TERM = re.compile(r'(?:학기|학년)\s*(?:별|마다|당)|(?:각|매)\s*(?:학기|학년)')

_WHICH = re.compile(
    r'언제|어디|(?:어느|어떤|무슨|몇|많은|적은|몰린|몰려\s*있는|쏠린|집중된)\s*(?:학년|학기|때|쪽|곳|시기)|(?:열리|편성되|편성된|개설되|개설된|듣|배정된)\S*\s*(?:학년|학기|때|시기)'
)

_NOT_PLAIN = re.compile(
    r'학점|실기|실습|이론|시수|시간|능력|역량|로드맵|※|\*|표시|영어|영문|배분|교양|기교|균교|확교|교필|계절|(?:안|못)\s*들|들은|들었|남은|남았|빼고|말고|제외|아닌|체계도|신설|새로\s*(?:생|열)|작년|지난\s*해|내년|후년'
)

_PLAN_COLS = {'편성학년', '편성학기', '편성표기', '이수구분', '구분', '이름', '학수번호'}

_PLAN_WORD = re.compile(
    r'(?:전공|전필|전선|필수|선택|과목|수업|강의|학년|학기|학번|가장|제일|많|적게|적은|적이|편성|개설|배정|배치|열리|열려|언제|어느|어떤|무엇|무슨|어디|개수|갯수|비교|가운데|시기|묻|질문|알려|컴퓨터공학과|컴공|단일전공|교육과정|기준|학생|본인|이수|해당|대한|대해|모두|전체|있|되어|된|하는|듣|들어|수강|집중|몰려|몰린|쏠|정규|각각|부터|까지|몇|씩|마다|종류|구분)[가-힣]*'
    r'|(?:이|그|의|것|지|수|개|한|때|중|더|덜|각|총|쪽|별|순|와|과|및|또는)(?:이|가|은|는|을|를|의|에|인지|로|도|에서)?'
)  # 질문 풀이가 편성표의 칸만 말할 때 쓰는 말들

_MY_YEAR = re.compile(r'[1-4]\s*학년\s*(?:인데|이에요|예요|이야|입니다|이고|생|재학|이라|학생|이며)')


def _plan_counts(kg, kind):
    """전공 과목(kind가 있으면 그 이수구분)의 편성표 학년·학기 칸 → ({(학년, 학기): [과목]}, [전학년 과목]). 읽지 못하는 칸이 있으면 None."""
    at, free = {}, []
    for c in kg.courses.values():
        if c['attrs'].get('part') != '전공' or kind and c['attrs'].get('classification') != kind:
            continue
        grades, terms = _grade_of(c), _term_names(c)
        if not terms or not re.fullmatch(r'전|[1-4](?:\.[1-4])*', grades):
            return None
        if grades == '전':
            free.append(c)
            continue
        for grade in grades.split('.'):
            for term in dict.fromkeys('계절학기' if '계절' in t else t for t in terms):
                at.setdefault((grade, term), []).append(c)
    return at, free


_MOST_TAKEN = re.compile(
    r'(?:가장|제일|젤)\s*(?:많이|적게)\s*(?:듣|들[어을으]|수강|이수)'
)  # '전선은 몇 학년에 제일 많이 듣게 배정돼 있어요?'는 학점 배분표가 답


def _about_all_majors(text):
    """앞 질문이 전공 전체를 말했거나 무엇을 뺐는가. 그러면 이수구분을 이어 받지 않는다."""
    return re.search(r'말고|빼고|제외|아니라|아닌', text) or re.search(
        r'전공', re.sub(r'전공\s*(?:필수|선택)', ' ', text)
    )


_OFFERED = re.compile(r'열[리려린렸]|편성|개설|배정')


def by_term(kg, note, sel, asked_before=''):
    """'전필이 제일 몰려 있는 학기는 언제임?' — 학년·학기마다의 전공 과목 수와 가장 많은(적은) 때를 편성표에서 세어 적는다.

    전공 과목(이수구분까지만 좁힌 것)의 수를 학년·학기로 묻는 질문만 받는다. 질문 풀이가 편성표의 칸 말고 다른 조건을 말하면 넣지 않는다.
    asked_before: 앞 질문. 이번 질문이 무엇을 세는지 말하지 않았으면 여기서 이수구분을 이어 받는다.
    """
    q, read = str(note.get('질문') or ''), str(note.get('질문 풀이') or '')
    counted = q if _MOST.search(q) or _HOW_MANY.search(q) else read if len(flat(q)) <= 12 else ''
    most = bool(_MOST.search(counted))
    if not _about_plan_only(kg, sel, q, read, counted, most):
        return note
    kinds = _plan_kind(q, read, str(sel.get('cypher') or ''), most, str(asked_before))
    if kinds is None:
        return note
    kind, carried = kinds
    by_grade = '학년' in q and not re.search(r'학기|(?<!\d)[1-4]\s*-\s*[12]', q)
    if not _count_answers(kg, sel, q, read, kind, most, by_grade):
        return note
    plan = _plan_counts(kg, kind)
    if not plan:
        return note
    result = note.get('그래프 조회')
    failed = not isinstance(result, dict) or '실패' in result
    grades = _grades_asked(q, read, most)
    terms = set(re.findall(r'([12])\s*학기', q) + re.findall(r'(?<![\d.\-])[1-4]\s*-\s*([12])(?![\d.\-])', q))
    if most:
        if not grades and len(terms) == 2 and '학년' not in q:
            return note  # '1학기랑 2학기 중 어디가 더 많이'는 학년을 나누지 않은 수를 물은 것
    elif not grades and not _EACH_TERM.search(q) or (terms or re.search(r'[12]\s*학기', read)) and not failed:
        return note
    extreme = ('적은' if re.search(r'적|덜', counted) else '많은') if most else None
    out = put_first(note, _plan_row(plan, kind, grades, terms, by_grade and len(grades) != 1, extreme))
    if _count_replaces(result, sel, most and kind):
        out.pop('그래프 조회')
    if carried:
        out['질문 풀이'] = '%s — 앞 질문에 이어 %s 과목을 물은 것' % (read, carried)
    return out


def _about_plan_only(kg, sel, q, read, counted, most):
    """전공 과목의 수를 편성표의 학년·학기 칸만으로 묻는 질문인가."""
    cypher = str(sel.get('cypher') or '')
    # 학년·학기마다 과목을 적은 색인 항목
    index = [
        n
        for n in sel.get('nodes') or []
        if n in kg.nodes
        and any(
            re.fullmatch(r'[1-4]학년 [12]학기', str(r.get('label') or '')) for r in kg.nodes[n].get('member_rows') or []
        )
    ]
    if (
        sel.get('route') not in ('LOOKUP', 'PERSONAL', 'NO_EVIDENCE')
        or sel.get('cypher_blocked')
        or not (most and _WHICH.search(counted) or _HOW_MANY.search(counted))
        or _NOT_PLAIN.search(q)
        or _NOT_PLAIN.search(read)
        or not (index or '편성학' in cypher)
        or not re.search(r'전공|전필|전선', q + read)
    ):
        return False
    if not all(_PLAN_WORD.fullmatch(w) for w in re.findall(r'[가-힣A-Za-z]+', read)):
        return False  # '3학년 전공 가운데 팀 프로젝트가 있는 과목 수'처럼 편성표의 칸에 없는 조건
    if set(re.findall(r'\.\s*`?([가-힣][\w가-힣]*)', cypher)) - _PLAN_COLS:
        return False  # 다른 칸으로도 좁힌 조회
    ids = re.findall(r'\bid\s*(?::|=)\s*[\'"]([^\'"]+)[\'"]', cypher)
    return all(i in index or kg.nodes.get(i, {}).get('name') in ('전공', '전공필수', '전공선택') for i in ids)


def _plan_kind(q, read, cypher, most, asked_before):
    """셀 이수구분 (이수구분 또는 None, 앞 질문에서 이어 받은 이수구분 또는 None). 하나로 정해지지 않으면 None."""
    kinds = _major_kinds(q) or _major_kinds(read)
    if len(kinds) > 1 or kinds and set(re.findall(r'전공(?:필수|선택)', cypher)) - set(kinds):
        return None
    if kinds:
        return kinds[0], None
    carried = None
    if most and not re.search(r'전공|교양|과목|수업|강의', q) and not _about_all_majors(asked_before):
        before = _major_kinds(asked_before)
        carried = before[0] if len(before) == 1 else None
    return carried, carried


def _major_kinds(text):
    """글이 말한 전공 이수구분들(전공필수·전공선택)."""
    return [kind for kind, words in KINDS[:2] if re.search(words, text)]


def _count_answers(kg, sel, q, read, kind, most, by_grade):
    """편성된 과목 수가 물은 것의 답이 되는가."""
    if most and not kind and not (by_grade and '과목' in q + read):
        return False  # 전공 전체의 '가장 많은 학기'는 학점 배분표가 답이다. 학년끼리 과목 수를 견줄 때만 센다
    if kind != '전공필수' and _TAKE.search(q) and not (kind and _OFFERED.search(q) and not _MOST_TAKEN.search(q)):
        return False  # 듣는 수가 편성된 수와 같은 것은 모두 들어야 하는 전공필수뿐이다
    other_years = set(re.findall(r'(20\d\d)\s*(?:년|학년도)', q + ' ' + read)) - {str(kg.curriculum['연도'])}
    return credit_observations.basis(kg, sel)['kind'] == 'current' and not other_years


def _grades_asked(q, read, most):
    """질문이 말한 학년들. 말하지 않았으면 (가장 많은 때를 물은 것이 아닐 때만) 질문 풀이에서 찾는다."""
    span = re.search(r'([1-4])\s*학년?\s*(?:부터|에서|~|-)\s*([1-4])\s*학년', q)
    if span:
        return [str(grade) for grade in range(int(span[1]), int(span[2]) + 1)]
    return sorted(_grades_in(q) or (() if most else _grades_in(read)))


def _grades_in(text):
    """글이 말한 학년들. '4학년인데'처럼 학생의 학년을 말한 것은 뺀다."""
    return set(re.findall(r'(?<![\d.\-])([1-4])\s*(?:학년|-\s*[12](?![\d.\-]))', _MY_YEAR.sub(' ', text)))


def _plan_row(plan, kind, grades_said, terms_said, by_grade, extreme):
    """학년·학기마다의 과목 수. by_grade면 학년끼리, 아니면 학기끼리 나눈다. extreme('많은'·'적은')이면 그 때도 적는다."""
    at, free = plan
    grades = grades_said or sorted({grade for grade, _term in at} | set('1234'))
    whole = {
        grade: list({c['id']: c for (y, _term), courses in at.items() if y == grade for c in courses}.values())
        for grade in grades
    }
    if by_grade:
        cells = whole
    else:
        terms = [t for t in ('1학기', '2학기') if len(terms_said) != 1 or t[0] in terms_said]
        cells = {(grade, term): at.get((grade, term), []) for grade in grades for term in terms}
    split = by_grade and kind != '전공필수'

    def count(cell):
        return _count_text(cells[cell], free if by_grade else _free_in(free, cell[1]), split)

    row = {'계산': '학년·학기마다 편성된 %s 과목 수(편성표에서 셈)' % (kind or '전공')}
    row['학년마다' if by_grade else '학기마다'] = {
        _cell_name(cell): count(cell) + _names_text(kind, courses) for cell, courses in cells.items()
    }
    if not by_grade and not terms_said and any((grade, '계절학기') in at for grade in grades):
        row['계절학기'] = {
            '%s학년' % grade: _count_text(at[grade, '계절학기'], _free_in(free, '계절학기'), split)
            + _names_text(kind, at[grade, '계절학기'])
            for grade in grades
            if (grade, '계절학기') in at
        }
    if extreme:
        sizes = [len(courses) for courses in cells.values()]
        unit = '학년' if by_grade else '학기'

        def cells_of_size(size):
            hit = [cell for cell in cells if len(cells[cell]) == size]
            return '%s — %s%s' % (', '.join(map(_cell_name, hit)), '각 ' if len(hit) > 1 else '', count(hit[0]))

        row['가장 %s %s' % (extreme, unit)] = cells_of_size((min if extreme == '적은' else max)(sizes))
        if extreme == '적은' and not min(sizes) and any(sizes):
            row['과목이 있는 %s 가운데 가장 적은 %s' % (unit, unit)] = cells_of_size(min(n for n in sizes if n))
    elif not terms_said and not by_grade:
        row['학년 전체(여러 학기에 걸친 과목은 한 번만 셈)'] = {
            _cell_name(grade): _count_text(courses, free, split) for grade, courses in whole.items()
        }
    if free:
        row[_ANY] = '%s(%s, 위 수에 넣지 않고 따로 적음)' % (', '.join(c['name'] for c in free), _any_note(free))
    return row


def _cell_name(cell):
    """(학년, 학기)나 학년의 이름."""
    return '%s학년 %s' % cell if isinstance(cell, tuple) else '%s학년' % cell


def _free_in(free, term):
    """전학년 과목 가운데 그 학기에 열리는 것."""
    return [c for c in free if term in (_term_names(c) or [])]


def _count_text(own, free, split):
    """과목 수. split이면 여러 학년에 편성된 과목(현장실습류)을 나누어 적는다."""
    text = '%d과목' % len(own) + ('(%s까지 %d과목)' % (_ANY, len(own) + len(free)) if free else '')
    shared = [c for c in own if '.' in str(c['attrs'].get('year'))] if split else []
    if shared:
        text += ' = 그 학년에만 편성된 %d + 여러 학년에 편성된 %d' % (len(own) - len(shared), len(shared))
    return text


def _names_text(kind, courses):
    """이수구분 하나를 물었으면 수 뒤에 붙일 과목 이름들."""
    return ': ' + ', '.join(c['name'] for c in courses) if kind and courses else ''


def _count_replaces(result, sel, most_of_kind):
    """프로그램이 센 값이 조회 결과를 대신하는가: 실패한 조회의 알림이거나, 물은 이수구분으로 거르지 않고 센 값만 돌려준 조회."""
    if not isinstance(result, dict):
        return False
    if '실패' in result and not sel.get('cypher_broken'):
        return True
    return (
        most_of_kind
        and most_of_kind not in str(sel.get('cypher') or '')
        and not any(isinstance(r, dict) and r.get('학수번호') for r in result.get('결과') or [])
    )


# '뭐', '머머', '무엇이'처럼 묻는 말
_ASK_WORD = re.compile(
    r"['‘“\"]?(?:뭐|머|모|뭣|무엇|뭔|먼|무슨|어떤|어느|얼마|언제|어디|왜){1,2}(?:가|이|를|을|은|는|야|여|에요|예요|임|지|고|있|꺼|거|것)?['’”\"]?"
)


def ask_word_names(kg, sel, q):
    """'전필 머머 있어?' — 묻는 말('머머')을 과목 이름으로 읽은 것을 고르기 결과에서 지운다."""
    said = [str(m.get('언급') if isinstance(m, dict) else m) for m in sel.get('mentions') or []]
    ask_words = [w for w in dict.fromkeys(said) if _ASK_WORD.fullmatch(flat(w)) and w in q]
    if not ask_words:
        return
    for key in ('mentions', 'unresolved_mentions', 'unsupported_mentions', 'linked_names'):
        if sel.get(key):
            sel[key] = [m for m in sel[key] if _mentioned(m) not in ask_words]
    if not sel.get('unresolved_mentions'):
        sel.pop('unresolved_mentions', None)
    doubled = [w for w in ask_words if re.match(r'(?:머|모|뭐){2}', w)]
    if any(w in str(sel.get('question_resolved') or '') for w in doubled):
        read = requirement_rules.spelled_text(kg, q)
        for w in doubled:
            read = read.replace(w, re.sub(r'^(?:머|모|뭐){2}', '뭐뭐', w))
        read = read.strip()
        if read != sel['question_resolved']:
            sel['풀이에서 되돌린 이름'] = {'앞': sel['question_resolved'], '뒤': read}
            sel['question_resolved'] = read


def _mentioned(mention):
    """고르기가 적은 언급 하나에서 학생이 쓴 말."""
    return str((mention.get('언급') or mention.get('원문 이름')) if isinstance(mention, dict) else mention)


_ORDER_ASK = re.compile(
    r'(?:뭐|머|무엇|뭘|멀|어느|어떤|무슨)\S{0,3}\s*(?:과목|거|것|걸|게|쪽)?\S{0,2}\s*(?:먼저|부터)|먼저\s*(?:들|이수|수강|배우|해야)|먼저\s*(?:야|이야|에요|예요|이에요|인가|인지|인\s*거|임|맞|지(?![가-힣])|죠|냐)|(?:듣는|이수|수강|들을|배우는|어떤|무슨|어느)\s*순서|순서\S{0,2}\s*(?:어떻게|뭐|알려|맞|가\s*있)|순서\s*대로|선후\s*관계'
)


def _order_text(at):
    """{과목: (학년, 학기들, 적힌 때)}를 '가(1학년 2학기) → 나(2학년 1학기)'로 적은 글. 같은 학기에 들을 수 있는 과목끼리는 앞뒤가 정해지지 않는다."""

    def names(courses):
        return '·'.join('%s(%s)' % (name, at[name][2]) for name in courses)

    parts = []
    unordered = False
    for grade in sorted({when[0] for when in at.values()}):
        by_term = [[n for n, when in at.items() if when[:2] == (grade, (term,))] for term in (1, 2)]
        both_terms = [n for n, when in at.items() if when[0] == grade and len(when[1]) > 1]
        in_grade = len(both_terms) + sum(map(len, by_term))
        unordered = unordered or any(len(x) > 1 for x in by_term) or bool(both_terms) and in_grade > 1
        text = ' → '.join(
            names(x) + (' — 같은 학기라 이 과목들끼리는 앞뒤가 없음' if len(x) > 1 else '') for x in by_term if x
        )
        if both_terms:
            alone = not text and len(both_terms) == 1
            text = (text + ' / ' if text else '') + names(both_terms)
            if not alone:
                text += ' — 두 학기 모두 열려 같은 학기에도 들을 수 있으므로 같은 학년 과목과는 앞뒤가 정해지지 않음'
        parts.append(text)
    head = '앞뒤가 없음(같은 학기에 들을 수 있음): ' if unordered and len(at) == 2 else ''
    return head + ' → '.join(parts)


def by_order(kg, sel, q):
    """'빅데이터랑 데이터마이닝 뭐 먼저 들어' — 말한 과목들의 편성 학년·학기 순서를 적어 둔다. 선수과목은 자료에 없어도 편성 순서는 있다."""
    courses = [kg.courses[c] for c in dict.fromkeys(sel.get('courses') or []) if c in kg.courses]
    if (
        not 2 <= len(courses) <= 6
        or not _ORDER_ASK.search(q)
        or re.search(r'능력|역량|칸', q)
        or sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE')
    ):
        return
    at, recommended = {}, area_rules.opening(kg)
    for c in courses:
        term = str(c['attrs'].get('term') or '')
        advised = re.fullmatch(
            r'([1-4])-([12])', str((recommended.get(c['name']) or {}).get('학과 권장 이수학기') or '')
        )
        if advised:
            at[c['name']] = (
                int(advised[1]),
                (int(advised[2]),),
                '%s학년 %s학기, 권장 이수학기' % (advised[1], advised[2]),
            )
        elif re.fullmatch(r'[1-4]', _grade_of(c)) and re.fullmatch(r'[12](?:,2)?', term):
            at[c['name']] = (
                int(_grade_of(c)),
                tuple(int(x) for x in term.split(',')),
                '%s학년 %s학기' % (_grade_of(c), term.replace('1,2', '1·2')),
            )
        else:
            return  # 여러 학년이나 계절학기에 걸친 과목은 순서를 말할 수 없다
    if len(at) < 2:
        return
    sel['편성 순서'] = _order_text(at)
    sel['route_from'] = sel['route']
    sel['route'] = 'LOOKUP'


_COUNT_NAMES = {
    '하나': 1,
    '한': 1,
    '둘': 2,
    '두': 2,
    '셋': 3,
    '세': 3,
    '넷': 4,
    '네': 4,
    '다섯': 5,
    '여섯': 6,
    '일곱': 7,
    '여덟': 8,
    '아홉': 9,
    '열': 10,
}

_COUNT_NAME = '|'.join(sorted(_COUNT_NAMES, key=len, reverse=True))

_TIMES = re.compile(
    r'(?<![\d.~-])(\d{1,2})\s*학점\s*(?:짜리|씩)?(?:은|는|로|만|인|의)?\s*((?:(?!%s)[가-힣]+\s+){0,2})(?:(\d{1,2}|%s)\s*(?:개|과목|강의|수업)|(하나|둘|셋|넷)(?![가-힣]))(?!\s*씩)'
    % (_COUNT_NAME, _COUNT_NAME)
)


def _credits_each(q):
    """'2학점짜리 교양 다섯 개하고 3학점짜리 네 개' → [(2, 5), (3, 4)]. 다른 학점 수가 함께 있으면(이미 들은 학점·기준) []."""
    said = [
        (int(m[1]), int(m[3]) if (m[3] or '').isdigit() else _COUNT_NAMES[m[3] or m[4]]) for m in _TIMES.finditer(q)
    ]
    if re.search(r'(?<![\d.])\d{1,3}\s*학점(?!\s*(?:이상|기준))', _TIMES.sub(' ', q)) or re.search(
        r'몇\s*학기|학기\s*(?:동안|내내|마다)|매\s*학기|\d\s*학기|학년|씩', q
    ):
        return []
    return said


def _said_base(kg, text):
    """'전선 30학점 들었어' → ('전공선택', 30, 요건 항목). 요건 하나와 학점 하나만 말한 때만."""
    numbers = re.findall(r'(?<![\d.])(\d{1,3})\s*학점', text)
    named = list(dict.fromkeys(requirement_rules.said_requirements(kg, text)))
    if (
        not named
        and re.search(r'총|전체|지금까지|현재까지|졸업\s*학점', text)
        and not re.search(r'교|전공|자유|확대', text)
    ):
        named = [('총학점', i) for i in (requirement_rules.rows_of(kg).get('졸업학점') or [])[:1]]
    if (
        len(numbers) == 1
        and len(named) == 1
        and not _credits_each(text)
        and re.search(r'들었|들은|들음|이수|채웠|채움|땄|했', text)
        and not re.search(r'들으면|더\s*들|남은|부족', text)
    ):
        kind, node = named[0]
        return kind, int(numbers[0]), node
    return None


def times_said(kg, sel, said):
    """'3학점짜리 교양만 여덟 과목 들으면 모두 몇 학점이야?' — 말한 학점과 과목 수를 곱해 더한다. '거기에 더'면 앞에서 말한 학점에 더한다. 성적표 없는 대화만."""
    q = str(said[-1] if said else '')
    now = _credits_each(q)
    if (
        not now
        or sel.get('질문 대상')
        or sel.get('route') == 'OUT_OF_SCOPE'
        or re.search(r'언제|어떤|무슨|추천|있어|있나|되나|인정', q)
        or _not_only_adding(q)
    ):
        return
    before, base = [], None
    if re.search(r'(?:거기|여기)(?:에|다|서)|(?<![가-힣])더(?![가-힣])|더하|추가', q):
        before, base = _said_earlier(kg, said)
        if not base and not (before and re.search(r'(?:거기|여기)(?:에|다|서)', q) and len(said) == 2):
            return  # 앞에서 말한 학점을 다 읽지 못하면 셈하지 않음
    if not base and not re.search(r'몇\s*학점|합|총|모두|누적|다\s*해서|몇\s*(?:이|인|이야)|얼마', q):
        return
    here = list(dict.fromkeys(requirement_rules.said_requirements(kg, q))) if base else []
    # '(전필 12 들었어) 3학점짜리 전선 세 개 더' — 다른 구분의 과목은 앞 구분에 더하지 않음
    apart = (
        bool(here)
        and base[0] != '총학점'
        and not all(kind == base[0] or WITHIN.get(kind) == base[0] or WITHIN.get(base[0]) == kind for kind, _i in here)
    )
    row = _credit_sum_row(before, now, base, here, apart)
    if base:
        kinds = [base[0::2]]
    else:
        recent = ' '.join(str(t) for t in said[-1 - (1 if before else 0) :])
        kinds = list(dict.fromkeys(requirement_rules.said_requirements(kg, recent)))
    if len(kinds) == 1 and not apart:
        got = (base[1] if base else 0) + _credit_total(before + now)
        row.update(_against_requirement(kg, kinds[0], got, said))
    if apart:
        nodes = [i for _kind, i in here] + [base[2]]
    elif len(kinds) == 1:
        nodes = [kinds[0][1]]
    elif sel.get('nodes') or sel.get('courses') or sel.get('cypher'):
        nodes = []
    else:
        nodes = list(requirement_rules.rows_of(kg).get('졸업학점') or [])[:1]
    chosen = sel.get('nodes') or []
    sel['nodes'] = [*chosen, *(i for i in nodes if i not in chosen)]
    if sel.get('route') in ('CLARIFY', 'NO_EVIDENCE'):
        sel['route_from'] = sel['route']
        sel['route'] = 'LOOKUP'
    sel['말한 과목의 학점 합'] = row


def _not_only_adding(q):
    """과목을 줄이거나 고르는 말이 있거나, 학점을 말하지 않은 과목 수('교양 4개 듣고 전공 5개')가 남아 있는가."""
    return re.search(
        r'(?:개|과목|강의|수업|(?<![가-힣])(?:하나|둘|셋|넷))\S{0,2}\s*(?:중에|중|말고|빼|뺀|못)|(?<!만)(?:빼고|뺀)\s*(?:들으|이수)|드랍|드롭|취소|철회|포기|재수강|떨어|(?<![A-Za-z])F(?![A-Za-z])|에프|미만',
        q,
    ) or re.search(
        r'(?:\d{1,2}|(?<![가-힣])(?:%s))\s*(?:개|과목|강의|수업)|(?<![가-힣])(?:하나|둘|셋|넷)(?![가-힣])'
        % _COUNT_NAME,
        _TIMES.sub(' ', q),
    )


def _said_earlier(kg, said):
    """앞에서 말한 것 ([(학점, 과목 수)], 이미 들은 학점 또는 None). 과목 수로 말한 것이 이어지는 데까지 거슬러 본다."""
    before = []
    for text in reversed(list(said[:-1])):
        text = str(text)
        each = _credits_each(text)
        if not each:
            return before, None if PEOPLE.search(text) else _said_base(kg, text)
        before = each + before
    return before, None


def _credit_total(each):
    """(학점, 과목 수)들의 학점 합."""
    return sum(credits * count for credits, count in each)


def _credit_sum_row(before, now, base, here, apart):
    """말한 과목들의 학점 합. base: 앞에서 말한 (구분, 학점, 요건 항목), here: 이번 질문이 말한 [(구분, 요건 항목)], apart: 둘의 구분이 다른가."""

    def words(each):
        return ', '.join('%d학점 × %d과목 = %d학점' % (credits, n, credits * n) for credits, n in each)

    if not base:
        answer = words(now)
        if len(now) > 1:
            answer += ', 합하면 %d학점' % _credit_total(now)
        if before:
            answer += '. 앞에서 말한 %d학점과 합치면 모두 %d학점' % (
                _credit_total(before),
                _credit_total(before + now),
            )
        return {'계산': '말한 과목들의 학점 합(실제로 이수했다고 볼 때)', '답': answer}
    kind, credits, _node = base
    total = credits + _credit_total(before + now)
    if apart:
        own = '·'.join(k for k, _i in here if not any(WITHIN.get(other) == k for other, _x in here))
        # '전선 세 개 더 들으면 전공 몇 학점이야?'의 전공은 과목의 구분이 아니라 물은 합계
        asked_total = next((k + ' ' for k, _i in here if WITHIN.get(kind) == k), '')
        return {
            '계산': '말한 과목들의 학점 합(실제로 이수했다고 볼 때)',
            '답': '%s(%s). 앞에서 말한 %s %d학점은 그대로이고(%s 과목이 %s%s 채우지는 않음), 둘을 합치면 %s%d학점'
            % (
                words(before + now),
                own,
                kind,
                credits,
                own,
                kind,
                '을' if (ord(kind[-1]) - 44032) % 28 else '를',
                asked_total,
                total,
            ),
        }
    wider = any(WITHIN.get(kind) == k for k, _i in here)
    return {
        '계산': '앞에서 말한 학점에 더하면(실제로 이수했다고 볼 때)',
        '답': '%s %s = %d학점%s'
        % (
            kind,
            ' + '.join(str(x) for x in [credits, *(c * n for c, n in before + now)]),
            total,
            '(더 듣는 과목이 모두 %s에 드는 과목일 때)' % kind if wider else '',
        ),
    }


def _against_requirement(kg, requirement, got, said):
    """말한 학점을 그 요건의 기준과 견준 칸. 기준 값이 없거나 다른 학번을 말했으면 {}."""
    kind, node = requirement
    need = kg.nodes[node]['attrs'].get('value')
    this_year = str(kg.curriculum['연도'])[-2:]
    years = [y for t in said for y in re.findall(r'(?<!\d)(\d{2}|20\d{2})\s*학번', str(t))]
    if not isinstance(need, (int, float)) or any(y[-2:] != this_year for y in years):
        return {}
    if got < need:
        compared = '%d학점 모자람' % (need - got)
    else:
        more_inside = kind in ('교양', '균형교양', '기초교양', '전공', '전공필수')
        compared = '학점 합계는 채움%s' % (' — 그 안의 영역·필수 과목 요건은 따로 채워야 함' if more_inside else '')
    return {'%s 기준 %s학점과 견주면' % (kind, need): compared}


_OUR_COURSES = re.compile(
    r'(?:우리|저희|컴공|컴퓨터\s*공학)\s*(?:학?과)?\s*(?:에서|가|는|서|꺼|거)?\s*(?:여는|연|열고\s*있는|개설하는|개설한|개설된|열리는|하는|운영하는)\s*(?:과목|수업|강의|거|것|게|건)'
)

_GE_TOO = re.compile(
    r'\s*(?:(?:그럼|그러면|근데|그리고|혹시)\s*)*교양(?:\s*(?:과목|수업|쪽))?(?:(?:은|는|도|엔|에는|에도)?\s*(?:(?:따로|혹시|하나도)\s*)?(?:없|있|안\s*(?:열|해|하)|여는|열어|열리|뭐)\S{0,6}|(?:도|에도)\S{0,2}|(?:은|는|엔|에는)(?:요)?)?\s*[?？!.~]*'
)  # '교양은 몇학점이야'·'교양은 42까지야'는 아님


def our_courses(kg, sel, q, said=()):
    """'우리 과에서 여는 과목 뭐 있어?' — 교양을 말하지 않았으면 학과의 전공 교과목 편성표에 있는 과목을 묻는 것으로 읽는다. 이어서 '교양은 없어요?'라고 물으면 학과가 여는 교양이 있는지를 묻는 것으로 읽는다."""
    if (
        said
        and len(said) > 1
        and _OUR_COURSES.search(str(said[-2]))
        and _GE_TOO.fullmatch(q)
        and sel.get('route') in ('LOOKUP', 'NO_EVIDENCE')
        and not sel.get('courses')
    ):
        table = [
            i
            for i, n in kg.nodes.items()
            if n['kind'] == '과목 묶음' and any(f.get('label') == '표에 기재된 개설학과' for f in n.get('facts') or [])
        ]
        if table:
            sel['nodes'] = table
            sel['cypher'] = None
        sel['학과가 여는 교양'] = True
        sel['list_courses'] = False
        sel['route'] = 'LOOKUP'
        _reread(sel, '%s — %s가 여는 과목에 교양도 있는지 묻는다' % (q.strip(), kg.curriculum.get('학과')))
        return
    if (
        sel.get('route') != 'LOOKUP'
        or not sel.get('list_courses')
        or sel.get('courses')
        or sel.get('cypher')
        or not _OUR_COURSES.search(q)
        or re.search(r'교양|균교|기교|확교|전공|전필|전선|영역', q)
    ):
        return
    requirements = requirement_rules.rows_of(kg)
    ge = (requirements.get('교양 학점') or [None])[-1]
    major = (requirements.get('전공 학점') or [None])[-1]
    nodes = sel.get('nodes') or []
    if ge in nodes and major in nodes:
        sel['nodes'] = [n for n in nodes if n != ge]
        _reread(
            sel,
            '%s — %s가 여는 과목(전공 교과목 편성표의 과목)이 무엇인지 묻는다' % (q.strip(), kg.curriculum.get('학과')),
        )


def _reread(sel, read):
    """질문 풀이를 바꾸고 앞의 풀이를 기록으로 남긴다."""
    sel['풀이에서 되돌린 이름'] = {'앞': sel.get('question_resolved'), '뒤': None}
    sel['question_resolved'] = read


def called(kg, sel):
    """'공학수학1 언제 열려?' — 뜻이 같은 한 글자로 이은 과목(공업수학1)이면, 풀이에 원문의 이름을 적어 다른 과목으로 여기지 않게 한다. 소리가 비슷한 표기(데이터·데이타)는 그대로 둔다."""
    for link in sel.get('linked_names') or []:
        codes = [str(x)[3:] for x in link.get('더한 것') or [] if str(x).startswith('과목 ')]
        if len(codes) != 1 or codes[0] not in kg.courses or '한 글자 다' not in str(link.get('연결 방식')):
            continue
        said, name = str(link.get('원문 이름') or ''), kg.courses[codes[0]]['name']
        if not _one_letter_apart(said, name):
            continue
        read = str(sel.get('question_resolved') or '')
        if said in read and name not in read:
            _reread(sel, read.replace(said, "%s(학생이 쓴 이름은 '%s')" % (name, said), 1))
        if said in str(sel.get('cypher_meaning') or ''):
            sel['cypher_meaning'] = str(sel['cypher_meaning']).replace(said, name)


def _one_letter_apart(said, name):
    """이름의 앞부분과 한 글자만 다르고, 그 두 글자의 소리(자모)가 하나도 겹치지 않는가."""
    said = query_repair._KEY(said)
    name = query_repair._KEY(name)[: len(said)]
    different = [(x, y) for x, y in zip(said, name) if x != y]
    if len(said) != len(name) or len(different) != 1:
        return False
    x, y = different[0]
    return '가' <= x <= '힣' and '가' <= y <= '힣' and not query_repair._jamo(x) & query_repair._jamo(y)


def opens_at(c):
    """원문 편성표의 개설 때('3학년 2학기'). 학년 칸이 없는 교양은 학기만('1학기·2학기')."""
    grades, term = _grade_of(c), str(c['attrs'].get('term') or '')
    if grades == '전':
        grade_text = '전 학년'
    else:
        grade_text = '·'.join(grades.split('.')) + '학년' if grades else ''
    term_text = '·'.join(TERMS.get(term, [term] if term else []))
    return ' '.join(x for x in (grade_text, term_text) if x)


def late_ok(kg, note, sel):
    """'글쓰기 2학년 때 들어도 돼요?' — 그 교양이 열리는 학기와, 이수 기한을 정한 것이 자료에 없다는 것. 물은 것이 아니면 None."""
    q = str(note.get('질문') or '')
    if (
        note.get('물은 항목')
        or not course_lists._LATE_OK.search(q)
        or re.search(r'졸업\S{0,3}\s*(?:할|하|되|돼|가능|안)|조기|재수강|다시|휴학|전공|전필|전선', q)
        or credit_observations.basis(kg, sel)['kind'] == 'historical'
    ):
        return None
    courses = [kg.courses[c] for c in dict.fromkeys(sel.get('courses') or []) if c in kg.courses]
    if courses and course_lists.said_course(kg, sel, q):
        if len(courses) > 3 or any(
            c['attrs'].get('part') != '교양' or course_lists._opens(c, 1) is None for c in courses
        ):
            return None
        opens = ', '.join('%s은(는) %s에 열림' % (c['name'], _regular_terms(c)) for c in courses)
        return {
            '계산': '나중 학기에 이수해도 되는지',
            '답': course_lists.late_head(q)
            + ' — %s. 몇 학년·몇 학기까지 이수해야 한다는 기한은 원문·학사담당자 답변에 없음' % opens,
        }
    node = course_lists.late_node(kg, sel.get('nodes'))
    text = course_lists.late_text(kg, node) if node else None
    if not text:
        return None
    return {
        '계산': '나중 학기에 이수해도 되는지',
        '답': '%s — %s: %s' % (course_lists.late_head(q), node['name'], text),
    }


def _regular_terms(course):
    """정규학기 가운데 과목이 열리는 때."""
    first, second = course_lists._opens(course, 1), course_lists._opens(course, 2)
    return '1학기와 2학기 모두' if first and second else '%d학기' % (1 if first else 2)


def _is_number(value):
    """조회 결과의 값이 수인가."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def per_row(note, sel):
    """조회문이 과목마다 묶은 채 sum·max를 부른 결과를 바로잡는다: 줄마다 자기 학점이 '합계'로 붙었으면 합을 내어 적고, 가장 큰(작은) 것을 물었으면 그 줄만 남긴다."""
    result = note.get('그래프 조회')
    cypher = str((sel.get('cypher_result') or {}).get('쿼리') or sel.get('cypher') or '')
    rows = result.get('결과') if isinstance(result, dict) else None
    if (
        not isinstance(rows, list)
        or len(rows) < 2
        or not all(isinstance(r, dict) and _is_number(r.get('학점')) and r.get('과목명') for r in rows)
        or '값을 줄인' in str(result)[:200]
        or result.get('결과 수') not in (None, len(rows))
    ):
        return note
    summed = _summed(cypher, result, rows)
    if summed:
        return dict(note, **{'그래프 조회': summed})
    m = re.search(r'\b(max|min)\s*\(\s*(\w+(?:\.`?학점`?)?)\s*\)', cypher, re.I)
    if (
        m
        and ('학점' in m[2] or re.search(r'\.`?학점`?\s+AS\s+%s\b' % re.escape(m[2]), cypher, re.I))
        and re.search(r'가장|제일|최대|최소|최고', str(result.get('조회한 것')) + str(note.get('질문 풀이')))
    ):
        extreme = (max if m[1].lower() == 'max' else min)(r['학점'] for r in rows)
        kept = [r for r in rows if r['학점'] == extreme]
        if len(kept) < len(rows):
            return dict(note, **{'그래프 조회': dict(result, **{'결과 수': len(kept), '결과': kept})})
    return note


def _summed(cypher, result, rows):
    """sum(학점)이 줄마다 자기 학점으로 나온 결과에서 그 칸을 빼고 합계를 적은 것. 그런 결과가 아니면 None."""
    for m in re.finditer(r'\bsum\s*\(\s*\w+\.`?학점`?\s*\)\s+AS\s+`?([\w가-힣]+)`?', cypher, re.I):
        name = m[1]
        if all(r.get(name) == r['학점'] for r in rows) and len({r['과목명'] for r in rows}) == len(rows):
            total = to_json(sum(r['학점'] for r in rows))
            return dict(
                _without_key({k: v for k, v in result.items() if k != '결과'}, name),
                **{
                    '이 과목들의 학점 합계': '%s학점(%d과목)' % (total, len(rows)),
                    '결과': [{k: v for k, v in r.items() if k != name} for r in rows],
                }
            )
    return None


def _without_key(value, key):
    """안쪽까지 그 칸을 모두 뺀 것."""
    if isinstance(value, dict):
        return {k: _without_key(v, key) for k, v in value.items() if k != key}
    return [_without_key(v, key) for v in value] if isinstance(value, list) else value


def short_name(kg, sel, q, said):
    """'(고자구가 어떤 과목이야?) 자구는?' — 줄임말이 과목 하나로 이어졌으면, 줄임말의 뜻이 아니라 그 과목에 대해 앞 질문과 같은 것을 묻는 것으로 읽는다. 바꿨으면 True."""
    links = [
        x for x in sel.get('linked_names') or [] if x.get('연결 방식') == '별칭' and len(x.get('더한 것') or []) == 1
    ]
    if len(links) != 1 or sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE', 'CLARIFY'):
        return False
    code, short = str(links[0]['더한 것'][0]).split()[-1], str(links[0]['원문 이름'])
    if (
        code not in kg.courses
        or not re.search(r'약칭|줄임말|약자|약어|가리키', str(sel.get('question_resolved') or ''))
        or re.search(r'줄임|약자|약칭|뜻|뭐의|무슨\s*말', q)
        or len(flat_no_marks(q)) > len(flat_no_marks(short)) + 6
    ):
        return False
    name = kg.courses[code]['name']
    previous = str(said[-2]).strip() if len(said) > 1 else ''
    sel['question_resolved'] = "%s(줄여서 '%s')에 대해 %s" % (
        name,
        short,
        '앞 질문 "%s"과 같은 것을 묻는다.' % previous if previous else '어떤 과목인지 묻는다.',
    )
    sel['route'] = 'LOOKUP'
    sel['courses'] = [code]
    sel['nodes'] = []
    sel['줄임말로 부른 과목'] = name
    return True


def course_term(kg, sel, q):
    """'공수 몇 학점이고 몇 학년이 들어' — 편성표에 학년이 없는 과목이면, 권장 이수학기를 적은 과목 묶음을 함께 고른다. 더했으면 True."""
    if (
        sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE')
        or not re.search(r'학년|학기|언제|시기', q)
        or re.search(r'개설|열리|열려|열림', q)
        and not re.search(r'학년', q)
    ):
        return False  # 개설 학기만 물었으면 편성표로 답함
    groups = []
    for code in sel.get('courses') or []:
        course = kg.courses.get(code)
        if course and not course['attrs'].get('year'):
            groups += [i for i in kg.sources(course['id'], '포함') if _recommends_term(kg, i, course['name'])]
    groups = [i for i in dict.fromkeys(groups) if i not in (sel.get('nodes') or [])]
    if not groups:
        return False
    sel['nodes'] = (sel.get('nodes') or []) + groups
    sel['권장 이수학기를 찾은 묶음'] = groups
    return True


def _recommends_term(kg, group, name):
    """이 묶음에 그 과목의 권장 이수학기가 적혀 있는가."""
    return any(
        claim.get('관계') == '권장 이수학기' and claim.get('값') and name in str(claim['값'])
        for claim in kg.claims.get(group) or []
    )


def odd_terms(kg):
    """개설학기 칸에 학기(1·2·하계·동계)가 아닌 글자가 인쇄된 과목들 {글자: [과목]}."""
    out = {}
    for c in kg.courses.values():
        term = flat(c['attrs'].get('term'))
        if term and re.sub(r'[12,·]|하계|동계', '', term):
            out.setdefault(term, []).append(c)
    return out


def term_only(note, q):
    """'1학기에 열리는 과목' — '1학기만'이라고 하지 않았으면 두 학기에 열리는 과목도 답이므로, 그 학기만 인쇄된 행을 따로 센 결과를 뺀다."""
    result = note.get('그래프 조회')
    key = '칸에 그 값 하나만 인쇄된 행만 볼 때'
    if (
        not isinstance(result, dict)
        or key not in result
        or not re.search(r'[12]\s*학기\s*(?:에|때)?\S{0,2}\s*(?:\S+\s+)?(?:열|개설|들을\s*수|편성|하는)', q)
        or re.search(r'학기\s*에?\s*만|전용|한\s*학기|둘\s*다|[12]\s*학기\S{0,2}\s*[12]\s*학기', q)
    ):
        return note
    kept = [o for o in result[key] if not re.fullmatch(r'학기 칸에 [12]학기만 인쇄된 행', str(o.get('조건')))]
    if len(kept) == len(result[key]):
        return note
    return dict(note, **{'그래프 조회': {k: (kept if k == key else v) for k, v in result.items() if k != key or kept}})


_SUM = re.compile(r'합치면|합쳐서?|합하면|더하면|다\s*해서|둘이\s*(?:합|몇)|총\s*몇\s*학점|합이|합은')


def sum_(kg, note, sel, q):
    """'고급자료구조랑 컴퓨터구조 합치면 몇 학점?' — 이름으로 말한 과목들의 학점 합."""
    m = _SUM.search(q)
    if (
        not m
        or not re.search(r'학점', q[m.start() :])
        or re.search(r'남|부족|모자|졸업|들으면|전공은|교양은', q[m.start() :])
    ):
        return note
    named = [x.get('언급') for x in sel.get('mentions') or [] if x.get('찾은 곳') == '사용자 글']
    courses = [kg.courses[c] for c in sel.get('courses') or [] if c in kg.courses]
    if (
        not 2 <= len(courses) <= 8
        or len(named) != len(courses)
        or any(not isinstance(c['attrs'].get('credits'), (int, float)) for c in courses)
    ):
        return note
    total = sum(c['attrs']['credits'] for c in courses)
    sel['이름으로 말한 과목의 합'] = total
    return dict(
        put_first(
            note,
            {
                '계산': '질문이 말한 %d과목의 학점 합' % len(courses),
                '답': '%s = %s학점'
                % (' + '.join('%s %s' % (c['name'], c['attrs']['credits']) for c in courses), total),
            },
        ),
        **{
            '질문 풀이': '%s — 합은 말한 %d과목(%s)만의 학점 합을 묻는 것이다'
            % (q.strip(), len(courses), ', '.join(c['name'] for c in courses))
        }
    )


def most_term(kg, note, sel, said):
    """'(전필 총 몇과목이야) 젤 많은 학기는?' — 학점을 말하지 않았으면 과목 수로 읽어, 앞 질문의 이수구분이 가장 많이 편성된 학기를 적는다."""
    q, read = str(said[-1]), str(note.get('질문 풀이') or '')
    before = str(said[-2]) if len(said) > 1 else ''
    counted = _counted_by_term(note)
    kind = _counted_kind(counted)
    if kind and kind not in read and '전공' not in q and '학점' not in q and _MOST.search(q + ' ' + read):
        return dict(
            note, **{'질문 풀이': '%s — 앞 질문에 이어 %s 과목이 가장 많이 편성된 학기를 묻는다' % (q.strip(), kind)}
        )
    kinds = [] if _about_all_majors(before) else _major_kinds(before)
    if (
        not counted
        and len(kinds) == 1
        and '학기' in q
        and _MOST.search(q)
        and len(flat(q)) <= 14
        and not re.search(r'학점|전공|교양|과목|수업|강의|[12]\s*학기|학년', q)
    ):
        rows = _count_by_term(kg, sel, kinds[0], '적은' if re.search(r'적|덜', q) else '많은')
        if rows:
            return dict(
                {k: v for k, v in note.items() if k not in ('그래프 조회', '자료에서 찾지 못한 이름')},
                **{'질문 풀이': _asks_extreme_term(q, kinds[0]), '계산': rows}
            )
    if (
        '학점' in q
        or '학기' not in q
        or not _MOST.search(q)
        or '학점' not in read
        or len(flat(q)) > 14
        or any('학기마다' in r for r in note.get('계산') or [] if isinstance(r, dict))
    ):
        return note
    # '학점이 많이 배정된 학기'로 풀린 것을 과목 수로 고쳐 읽고 센다
    by_courses = re.sub(
        r'(?:많은|적은)\s*학점이\s*(?:배정|배치|편성)된', lambda m: m[0].replace('학점이', '과목이'), read
    )
    new = by_term(kg, dict(note, **{'질문 풀이': by_courses}), sel, before)
    if new.get('계산') == note.get('계산'):
        return note
    return {k: v for k, v in new.items() if k != '그래프 조회'}


def _counted_by_term(note):
    """by_term이 가장 많은 학기까지 적은 계산 줄. 없으면 None."""
    return next(
        (r for r in note.get('계산') or [] if isinstance(r, dict) and '학기마다' in r and '가장 많은 학기' in r), None
    )


def _counted_kind(counted):
    """그 계산이 센 이수구분. 전공 전체를 셌거나 계산이 없으면 None."""
    m = re.search(r'편성된 (전공필수|전공선택) 과목 수', str((counted or {}).get('계산')))
    return m and m[1]


def _asks_extreme_term(q, kind):
    """가장 많이(적게) 편성된 학기를 묻는다는 질문 풀이."""
    return '%s — 앞 질문에 이어 %s 과목이 가장 %s 학기를 묻는다' % (
        q.strip(),
        kind,
        '적은' if re.search(r'적|덜', q) else '많이 편성된',
    )


def _count_by_term(kg, sel, kind, extreme):
    """그 이수구분을 학기마다 센 계산 줄들."""
    index = [
        i
        for i, n in kg.nodes.items()
        if any(re.fullmatch(r'[1-4]학년 [12]학기', str(x.get('label') or '')) for x in n.get('member_rows') or [])
    ]
    ask = '%s 과목이 가장 %s 학기' % (kind, extreme)
    return by_term(
        kg,
        {'질문': ask + '는 언제', '질문 풀이': ask},
        dict(sel, route='LOOKUP', nodes=index[:1], courses=[], cypher='', cypher_blocked=None),
        '',
    ).get('계산')


def list_size(kg, user, sel):
    """이수구분 하나의 과목 목록을 물었으면('전공선택 과목 다 알려줘') 목록에 있는 과목 수를 세어 적는다."""
    if not (sel or {}).get('list_courses') or sel.get('cypher') or sel.get('courses'):
        return user
    named = [kind for kind, _i in requirement_rules.said_requirements(kg, str(user.get('질문') or ''))]
    evidence = user.get('근거') or []
    if len(named) != 1 or not all(isinstance(e, dict) and isinstance(e.get('과목') or {}, dict) for e in evidence):
        return user
    lists = [(e.get('과목') or {}).get('이 영역의 과목') for e in evidence]
    lists = [courses for courses in lists if isinstance(courses, list) and len(courses) > 12]
    if len(lists) != 1 or {c.get('이수구분') for c in lists[0] if isinstance(c, dict)} != {named[0]}:
        return user
    return put_first(
        user,
        {
            '계산': '%s 과목 수' % lists[0][0]['이수구분'],
            '답': '%d과목(목록에 있는 과목을 프로그램이 셈)' % len(lists[0]),
        },
    )


def abilities(kg, code):
    """과목의 편성표 전공능력 칸 (주, 부). 칸이 없으면 None."""
    course = kg.nodes.get('C.' + code) or kg.courses.get(code) or {}
    cells = {f.get('label'): f.get('value') for f in course.get('facts') or []}

    def cell(rank):
        return next((cells[name] for name in cells if rank in name and '전공능력' in flat(name)), None)

    return cell('주'), cell('부')


def term_kind(user, q):
    """'(전공필수 몇과목이야) 제일 많이 몰려있는 학기는?' — 전공필수를 센 계산이 있으면, 전공 전체를 학기마다 적은 근거를 빼고 센 이수구분으로 답하게 한다."""
    counted = _counted_by_term(user)
    kind = _counted_kind(counted)
    if not kind or re.search(r'전공|전필|전선|학점|교양', q) or not _MOST.search(q) or '학기' not in q:
        return user
    fewest = re.search(r'적|덜', q)
    return dict(
        user,
        **{
            '근거': [
                e
                for e in user.get('근거') or []
                if not (isinstance(e, dict) and str(e.get('항목')).startswith('학년·학기별 편성 전공 과목'))
            ],
            '질문 풀이': _asks_extreme_term(q, kind),
            '계산': [dict(counted, **({} if fewest else {'답': counted['가장 많은 학기']}))],
        }
    )


def ability_sum(kg, user, sel, q):
    """'문제해결능력 과목은 몇학점이야?' — 부 전공능력까지 더한 조회를 빼고, 과목마다 주 전공능력 하나로 센 16쪽 표의 값을 준다."""
    cypher = str(sel.get('cypher') or '')
    text = q + ' ' + str(user.get('질문 풀이') or '')
    if (
        '부전공능력' not in cypher
        or not re.search(r'sum\s*\(', cypher, re.I)
        or re.search(r'편성|로드맵|표시|이수구분|이름|영역|학수번호', cypher)
        or re.search(r'부\s*전공|\[부\]|주\s*전공\s*능력|모두\s*포함|관련|학년|학기|표시|칸|필수|선택|※', q)
        or 'I.COMPETENCY_COURSES' not in kg.nodes
    ):
        return user
    by_ability = {
        f['label'].replace(' 과목수·학점', ''): f['value']
        for f in kg.nodes['I.COMPETENCY_COURSES'].get('facts') or []
        if str(f.get('label')).endswith('과목수·학점') and not f['label'].startswith('합계')
    }
    named = [k for k in by_ability if flat(k) in flat(q)] or [k for k in by_ability if flat(k) in flat(text)]
    if len(named) != 1 or courses_in_order(kg, q):
        return user
    counted = by_ability[named[0]]
    return add_row(
        {k: x for k, x in user.items() if k != '그래프 조회'},
        {
            '계산': '%s 전공 과목의 수와 학점 합계(16쪽 표, 주 전공능력으로 셈)' % named[0],
            '답': '%s과목, 모두 %s학점' % (counted['first'], counted['parenthesized']),
        },
    )


_BUSY = re.compile(r'(?:제일|젤|가장|최고로?)\s*(빡\S*|많\S*|힘든|바쁜|무거\S*|적\S*|널널\S*|가벼\S*|편한|쉬운)')


def busiest(kg, user, sel, said):
    """'(1학년 1학기에 몇 학점 들으라고 돼 있어?) 젤 빡센 학기는?' — 배분 학점이 가장 많은(적은) 학기."""
    q = str(said[-1])
    m = _BUSY.search(q)
    plan = transcript_rules.yearly_plan(kg)
    if (
        not m
        or '학기' not in q
        or not plan
        or 'I.TERM_PLAN' not in (sel.get('nodes') or [])
        or not any(re.search(r'학점|배분|배정', str(t)) for t in said[-4:])
        or re.search(r'전공|교양|전필|전선|과목', q)
    ):
        return user
    fewest = re.match(r'적|널널|가벼|편|쉬', m[1])
    way = '적은' if fewest else '많은'
    credits = (min if fewest else max)(plan.values())
    terms = ['%d학년 %d학기' % when for when, planned in plan.items() if planned == credits]
    return add_row(
        {k: v for k, v in user.items() if k not in ('계산', '근거', '관계')},
        {
            '계산': '배분 학점이 가장 %s 학기(16쪽 표)' % way,
            '답': ('%s — 각각 %d학점' if len(terms) > 1 else '%s — %d학점') % (', '.join(terms), credits),
            '학기마다': {'%d학년 %d학기' % when: '%d학점' % planned for when, planned in plan.items()},
            '참고': '표에 있는 것은 학점 배분이고, 얼마나 힘든지는 자료에 없음',
        },
        '%s — 표에서 들어야 할 학점이 가장 %s 학기를 묻는다. %s' % (q.strip(), way, ANSWER_FIRST),
    )


def among(kg, user, sel, said, judged):
    """'(2학년 2학기 전공 10과목) 거기서 전필은 뭐야' — 앞 답의 과목 가운데서 고른 계산이 있으면 그 값만 남긴다."""
    row = next(
        (
            r
            for r in user.get('계산') or []
            if isinstance(r, dict) and re.match(r'앞 답에 나온 과목 \d+개 가운데', str(r.get('계산')))
        ),
        None,
    )
    if (
        not row
        or judged
        or not re.match(
            r'\s*(?:그럼|그러면)?\s*(?:거기서?|거기에서|그\s*중에?서?|이\s*중에?서?|그\s*가운데|여기서)', str(said[-1])
        )
        or len(flat(said[-1])) > 20
    ):
        return user
    return answer_with(user, row['계산'], row['답'], '앞 답에 나온 과목 가운데서만 고르라는 말이다')


_ALL = re.compile(r'다\s*(?:해서|합쳐|합해)|전부|모두|총|통틀어|전체')


def count_all(kg, user, sel, said, judged):
    """'컴공 전공과목 다해서 몇개 열려?' — 편성표에 있는 그 구분의 과목 수."""
    q = str(said[-1])
    m = re.search(r'(전공\s*필수|전필|전공\s*선택|전선|균형\s*교양|기초\s*교양|확대\s*교양|전공|교양)', q)
    if (
        not m
        or not re.search(r'몇\s*(?:개|과목)', q)
        or not re.search(r'열리|열려|개설|있', q)
        or not _ALL.search(q)
        or re.search(r'학년|학기|영역|능력|역량|들었|들은|들어야|이수|남|내가|제가|나는|졸업|계열|원격|실습|학점', q)
    ):
        return user
    kind = {'전필': '전공필수', '전선': '전공선택'}.get(flat(m[1]), flat(m[1]))
    if kind == '전공':
        courses = majors(kg)
    elif kind == '교양':
        courses = [c for c in kg.courses.values() if kind_of(c).endswith('교양')]
    else:
        courses = [c for c in kg.courses.values() if c['attrs'].get('classification') == kind]
    if not courses:
        return user
    by_kind = Counter(c['attrs']['classification'] for c in courses)
    by_opening = Counter(_opening_name(c) for c in courses)
    return answer_with(
        user,
        '교육과정 편성표에 있는 %s 과목 수' % kind,
        '%d과목%s' % (len(courses), ' — ' + _counts_text(by_kind) if len(by_kind) > 1 else ''),
        '편성표에 %s 과목이 모두 몇 개 있는지 묻는다' % kind,
        개설_학기별=_counts_text(by_opening),
    )


def _opening_name(course):
    """개설 학기 칸을 읽은 이름. 두 학기에 다 열리면 '1·2학기 모두'."""
    term = str(course['attrs'].get('term'))
    names = {'1': '1학기', '2': '2학기', '1,2': '1·2학기 모두'}
    return names.get(term, '계절학기(하계·동계)' if '계' in term else term)


def _counts_text(counts):
    """{이름: 과목 수}를 늘어놓은 글."""
    return ', '.join('%s %d과목' % item for item in counts.items())


def order(kg, user, sel, said, judged):
    """'(딥러닝 과목 있어?) 인공지능은 그거보다 먼저 열려여?' — 두 과목이 편성된 학년·학기의 앞뒤."""
    pair = sel.get('여는 때를 견줄 과목')
    if not pair:
        return user
    q = str(said[-1])
    a, b = (kg.courses[i] for i in pair)
    when_a, when_b = _first_opening(a), _first_opening(b)
    fact = '먼저' if when_a < when_b else '나중에' if when_a > when_b else '같은 때에'
    asked = ORDER.search(q)[1]
    if re.match(r'먼저|빨리|일찍|앞', asked):
        guess = '먼저'
    else:
        guess = '나중에' if re.match(r'늦|나중|뒤', asked) else '같은 때에'
    if re.search(r'보다|같은\s*학기|같이|동시에', q):
        conclusion = '네' if fact == guess else '아니요'
    elif when_a != when_b:
        conclusion = '%s 먼저' % (a if when_a < when_b else b)['name']
    else:
        conclusion = '같은 때에 열림'
    return answer_with(
        user,
        '%s, %s 가운데 편성표에서 먼저 열리는 것' % (a['name'], b['name']),
        '%s — %s %s, %s %s에 편성되어 %s %s 열림'
        % (
            conclusion,
            with_josa_any(a['name'], '은', '는'),
            _printed_opening(a),
            with_josa_any(b['name'], '은', '는'),
            _printed_opening(b),
            with_josa_any(a['name'], '이', '가'),
            fact,
        ),
        '두 과목 %s, %s 가운데 어느 것이 먼저 열리는지, 곧 편성된 학년·학기의 앞뒤를 묻는다' % (a['name'], b['name']),
    )


def _first_opening(course):
    """처음 열리는 (학년, 학기)."""
    return str(course['attrs'].get('year')).split('.')[0], _terms_printed(course)[0]


def _printed_opening(course):
    """편성표에 적힌 대로의 '3·4학년 1·2학기'."""
    return '%s학년 %s학기' % (
        str(course['attrs']['year']).replace('.', '·'),
        str(course['attrs']['term']).replace(',', '·'),
    )


def goal(kg, user, sel, said, judged):
    """'국제적 감각 그건 전공능력으로 치면 뭐랑 젤 관련있어?' — 그 말이 나오는 학과 교육목표와 연계성이 높은 전공능력."""
    q = said[-1]
    node, links = kg.nodes.get('I.GOALS'), kg.nodes.get('I.LINK_GOAL_COMP')
    if (
        not node
        or not links
        or not re.search(r'전공\s*능력|능력', q + ' ' + str(sel.get('question_resolved')))
        or 'I.LINK_GOAL_COMP' not in (sel.get('nodes') or [])
    ):
        return user
    goals = next(
        (
            f['value']
            for f in node.get('facts') or []
            if f.get('label') == '설명 항목' and isinstance(f.get('value'), list)
        ),
        [],
    )
    named = [
        number for number, text in enumerate(goals, 1) if any(flat(w)[:3] in flat(q) for w in _telling_words(text))
    ]
    if len(named) != 1 or re.search(r'교육\s*목표\s*\d|\d\s*번', q):
        return user
    number = named[0]
    row = next((r for r in links.get('member_rows') or [] if str(number) in str(r.get('label'))), None)
    if not row:
        return user
    strength = {re.sub(r'(?:능력)?과의\s*연계성$', '', k): str(v) for k, v in row['values'].items() if '연계성' in k}
    return answer_with(
        user,
        '이 말이 든 학과 교육목표와 관련이 가장 큰 전공능력',
        '%s — 학과 교육목표 %d("%s")에 나오는 말이고, 이 목표와 연계성이 높은 전공능력임'
        % (', '.join(ability for ability, v in strength.items() if '높음' in v), number, goals[number - 1]),
        '앞에서 말한 교육목표가 어느 전공능력과 가장 관련 있는지 묻는다',
        연계성이_적은_전공능력=', '.join(ability for ability, v in strength.items() if '적음' in v),
    )


def _telling_words(goal_text):
    """교육목표 문장에서 다른 목표와 구별되는 낱말."""
    return [
        w
        for w in re.findall(r'[가-힣A-Z]{2,}', goal_text)
        if not re.search(r'인력|인재|양성|있는|갖춘|기반|정보|기술|사회|올바르', w)
    ]


def hours(c):
    """일주일 실기 시간. 실기 칸이 시간이 아니거나(현장실습은 주) 없으면 0."""
    practice = next((f['value'] for f in c.get('facts') or [] if f.get('label') == '실기'), None)
    return float(practice['amount']) if isinstance(practice, dict) and practice.get('unit') == 'HOUR' else 0


def goal_of_university(kg, user, sel, said, judged):
    """'학과 교육목표 중에 국제적 감각 들어간 거, 대학 교육목표 중엔 뭐랑 관련 깊어?' — 그 말이 나오는 학과 교육목표와 연계성이 높은 대학 교육목표."""
    q = said[-1]
    node, links = kg.nodes.get('I.GOALS'), kg.nodes.get('I.LINK_UNIV_GOAL')
    if (
        not node
        or not links
        or not re.search(r'대학(?:교|의)?\s*(?:교육\s*)?목표', q)
        or re.search(r'전공\s*능력|교육\s*목표\s*\d|\d\s*번', q)
    ):
        return user
    goals = next(
        (f['value'] for f in node.get('facts') or [] if f.get('label') == '설명 항목' and isinstance(f['value'], list)),
        [],
    )
    named = [
        number for number, text in enumerate(goals, 1) if any(flat(w)[:3] in flat(q) for w in _telling_words(text))
    ]
    if len(named) != 1:
        return user
    number = named[0]
    column = '학과 교육목표 %d과의 연계성' % number
    strength = {row['label']: str(row['values'].get(column)) for row in links.get('member_rows') or []}
    close = [name for name, value in strength.items() if '높음' in value]
    if not close:
        return user
    return answer_with(
        user,
        '이 말이 든 학과 교육목표와 관련이 가장 큰 대학 교육목표',
        '%s — 학과 교육목표 %d("%s")에 나오는 말이고, 이 목표와 연계성이 높은 대학 교육목표임'
        % (', '.join(close), number, goals[number - 1]),
        '그 말이 든 학과 교육목표가 어느 대학 교육목표와 가장 관련 있는지 묻는다',
        연계성이_적은_대학_교육목표=', '.join(name for name, value in strength.items() if '적음' in value),
    )


def when_marked(kg, user, sel, said, judged):
    """'융합프로젝트2는 몇 학기에 열려요?' — 개설학기 칸에 학기가 아닌 글자('이룸')만 적힌 과목이면, 적힌 그대로를 결론으로 답한다."""
    q = said[-1]
    if (
        judged
        or not re.search(r'언제|(?:몇|어느|무슨|어떤)\s*학기|열리|열려|열어|개설', q)
        or re.search(r'신청|며칠|날짜|몇\s*월', q)
    ):
        return user
    courses = courses_named_or_short(kg, q)
    marks = {c['id']: mark for mark, those in odd_terms(kg).items() for c in those}
    if not courses or len(courses) > 3 or any(c['id'] not in marks for c in courses):
        return user
    return answer_with(
        user,
        '편성표에 적힌 개설학기',
        ', '.join("%s: 개설학기 칸에 '%s'으로 적혀 있음" % (c['name'], marks[c['id']]) for c in courses)
        + ' — 1학기·2학기 같은 학기는 적혀 있지 않음',
        '언제 열리는지 묻는다. 칸에 적힌 글자를 첫 문장에 쓴다',
        자료에_없는_것="'%s'이 어느 때를 뜻하는지의 풀이" % marks[courses[0]['id']],
    )


def practice_courses(kg, user, sel, said, judged):
    """'코딩 많이하는 과목 추천좀' — 편성표에 실기 시간이 있는 전공 과목."""
    ids = sel.get('실기 과목')
    if ids is None:
        return user
    courses = [kg.courses[i] for i in ids]
    listed = ', '.join(
        '%s(%s학년 %s학기, 실기 %s시간)'
        % (
            c['name'],
            c['attrs'].get('year'),
            str(c['attrs'].get('term')).replace(',', '·'),
            number_text(hours(c)),
        )
        for c in courses
    )
    return answer_with(
        user,
        '실기 시간이 있는 전공 과목',
        '%d과목 — %s' % (len(courses), listed),
        '코딩·실습을 많이 하는 과목을 묻는다. 실기 시간이 있는 전공 과목을 알려 준다',
        자료의_한계='과목마다 코딩을 얼마나 하는지는 자료에 없고, 편성표의 실기 시간으로 고른 것임',
    )


def easy(kg, user, sel, said, judged):
    """'꿀교양 추천해주세요', '시험 없는건요' — 난이도·시험 자료가 없다고 답하고 고를 수 있는 기준을 알려 준다."""
    if not sel.get('쉬운 과목'):
        return user
    return answer_with(
        user,
        '시험·과제·난이도로 과목을 고를 수 있는지',
        '자료에 없음 — 시험 유무, 과제, 난이도, 성적 주는 방식, 강의평은 자료에 없어 그 기준으로는 고를 수 없음. 대신 영역·학점·개설 학기로는 골라 줄 수 있음(예: 1학점 교양, 2학기에 여는 인문예술 과목)',
        '쉬운 과목이나 시험 없는 과목을 골라 달라고 한다',
    )


def field_least(kg, user, sel, said, judged):
    """'현장학습 최소학점' — 현장실습 과목 가운데 가장 적은 학점. 꼭 이수해야 하는 학점은 없다는 것도 적는다."""
    q = said[-1]
    if (
        judged
        or not re.search(r'현장\s*(?:학습|실습)', q)
        or not re.search(r'최소\s*학점|최소\S{0,3}\s*몇\s*학점|제일\s*(?:적은|작은)\s*학점', q)
        or re.search(r'\d{2}\s*학번|교육과정|해제|의무', ' '.join(said[-2:]))
    ):
        return user
    courses = [c for c in kg.courses.values() if '현장실습' in c['name'] and c['attrs'].get('credits')]
    if not courses:
        return user
    by_credits = {}
    for c in courses:
        by_credits.setdefault(float(c['attrs']['credits']), []).append(c['name'])
    fewest = min(by_credits)
    return answer_with(
        user,
        '현장실습 과목의 최소 학점',
        '가장 적은 것은 %s학점(%s). 꼭 이수해야 하는 최소 학점은 없음 — 현장실습은 전공선택이라 안 들어도 됨'
        % (number_text(fewest), ', '.join(by_credits[fewest])),
        '현장실습(현장학습) 과목의 최소 학점을 묻는다',
        과목별_학점=' / '.join('%s학점: %s' % (number_text(k), ', '.join(v)) for k, v in sorted(by_credits.items())),
    )


_CREDIT_ASK = re.compile(r'(?:뭐|무엇|뭘|머|어떤|무슨|목록|알려|추천|있[어나는음]|종류|만\s*(?:요|ㄱㄱ|보여))')


def credit_list(kg, user, sel, said, judged):
    """'1학점짜리는 뭐있어요', '(1학점짜리는 뭐있어요) 그중에 디지털커뮤니케이션 영역은' — 그 학점의 과목 목록."""
    q = said[-1]
    areas = {
        _area_key_of(c)
        for c in kg.courses.values()
        if '균형' in str(c['attrs'].get('classification')) and c['attrs'].get('area')
    }

    def areas_in(text):
        return [area for area in areas if area in area_key(text)]

    asked = q  # 학점을 말한 질문
    if (
        not CREDIT_Q.search(q)
        and len(said) > 1
        and re.match(r'^(?:그중에서?|그중|거기서)', bare(q))
        and (areas_in(q) or re.search(r'[12]\s*학기', q))
        and not re.search(r'전공|전필|전선|졸업', q)
    ):
        asked = said[-2]
    if (
        not CREDIT_Q.search(asked)
        or not _CREDIT_ASK.search(asked)
        or len(CREDIT_Q.findall(asked)) != 1
        or re.search(
            r'들으면|들었|들은|내가|내\s|제가|나는|나\s|채[우워]|인정|졸업|하면|부족|모자|남|해도|들어도|하나만|쳐|돼|되나|되|체육|운동|실습|몇\s*(?:개|과목)|왜|이상|이하|말고|빼고|[~\-]',
            asked + ' ' + q,
        )
    ):
        return user
    part = _part_asked(asked, ' '.join(said[-3:]), bool(areas_in(q)))
    area = areas_in(q) or areas_in(asked)
    if not part or re.search(r'기초|확대|최소|심화', asked + q) or len(area) > 1:
        return user
    credits = float(CREDIT_Q.search(asked)[1])
    term = re.search(r'([12])\s*학기', q) or re.search(r'([12])\s*학기', asked)
    only = term and re.search(r'[12]\s*학기\s*(?:에|에서)?\s*만', q + ' ' + asked)
    courses = [
        c
        for c in kg.courses.values()
        if credits_of(c) == credits
        and _in_part(c, part, asked)
        and (not area or _area_key_of(c) == area[0])
        and (not term or (_terms_printed(c) == [term[1]] if only else term[1] in _terms_printed(c)))
    ]
    if len(courses) > 45:
        return user
    what = '%s학점 %s 과목%s%s' % (
        number_text(credits),
        part,
        '(%s 영역)' % area[0] if area else '',
        ', %s학기%s' % (term[1], '에만 열림' if only else '') if term else '',
    )
    if part == '전공' or area:
        return area_rules.list_row(kg, user, what, courses, '%s학점짜리 과목이 무엇인지 묻는다' % number_text(credits))
    return answer_with(
        user,
        what,
        '모두 %d과목' % len(courses) if courses else '없음',
        '%s학점짜리 교양이 무엇인지 묻는다. 구분마다 과목 이름을 모두 쓴다' % number_text(credits),
        구분별_과목=_names_by_kind(courses),
    )


def _names_by_kind(courses):
    """{'균형교양 인문예술(3과목)': ['과목 이름(열리는 학기)', …]}."""
    names = {}
    for c in courses:
        kind = (str(c['attrs'].get('classification')), _area_name(c))
        names.setdefault(' '.join(x for x in kind if x), []).append('%s(%s)' % (c['name'], _short_terms(c)))
    return {'%s(%d과목)' % (kind, len(listed)): listed for kind, listed in names.items()}


def _area_name(course):
    """영역 칸의 글에서 앞의 번호를 뺀 것."""
    return re.sub(r'^\d+\.?', '', str(course['attrs'].get('area') or ''))


def _area_key_of(course):
    """영역 이름을 견줄 때 쓰는, 번호와 기호를 뺀 글."""
    return area_key(re.sub(r'^\d+\.?', '', str(course['attrs'].get('area'))))


def _short_terms(course):
    """개설 학기 칸을 읽은 짧은 이름. 계절학기는 적힌 그대로."""
    term = str(course['attrs'].get('term'))
    return {'1': '1학기', '2': '2학기', '1,2': '1·2학기'}.get(term, term)


def _part_asked(asked, recent, area_said):
    """물은 것이 교양인지 전공인지. 질문이 말하지 않았으면 최근 대화에서 찾고, 어느 쪽인지 정해지지 않으면 None."""
    ge_words, major_words = r'교양|균교|기교', r'전공|전선|전필'
    ge = area_said or re.search(ge_words, asked) or not re.search(major_words, asked) and re.search(ge_words, recent)
    major = re.search(major_words, asked) or not ge and re.search(major_words, recent)
    if bool(ge) == bool(major):
        return None
    return '교양' if ge else '전공'


def _in_part(course, part, asked):
    """그 과목이 교양(전공)인가. 질문이 전필·전선을 말했으면 그 이수구분만."""
    kind = str(course['attrs'].get('classification'))
    if part == '전공' and re.search('전필|전선', asked):
        return '전필' in asked and kind == '전공필수' or '전선' in asked and kind == '전공선택'
    return part in kind


def season_credits(kg, user, sel, said, judged):
    """'계절학기 학점도 졸업에 들어가?' — 들어간다는 것과, 계절학기 과목의 이수구분·학점 예."""
    q = said[-1]
    if (
        not re.search(r'계절\s*(?:학기)?|여름\s*학기|겨울\s*학기', q)
        or not re.search(r'졸업|인정|들어가|쳐|포함', q)
        or re.search(r'최대|몇\s*학점까지|채우면|채울|현장|\d\s*학점|타\s*(?:대|학교)|다른\s*(?:대|학교)', q)
        or courses_in_order(kg, q)
    ):
        return user
    courses = [
        c
        for c in kg.courses.values()
        if re.search(r'하계|동계', str(c['attrs'].get('term'))) and float(c['attrs'].get('credits') or 0)
    ]
    if not courses:
        return user
    return answer_with(
        user,
        '계절학기에 들은 학점이 졸업학점에 들어가는지',
        '들어감 — 편성표에 계절학기(하계·동계)로 편성된 과목도 이수구분과 학점이 정해져 있고, 계절학기 학점을 졸업학점에서 빼는 규정은 자료에 없음',
        '계절학기 학점도 졸업학점으로 세는지 묻는다',
        계절학기_편성_예=', '.join(
            '%s(%s %s학점)' % (c['name'], c['attrs'].get('classification'), number_text(c['attrs'].get('credits')))
            for c in courses[:4]
        ),
        자료에_없는_것='계절학기에 신청할 수 있는 최대 학점',
    )


def majors(kg):
    """전공 과목 전부."""
    return [c for c in kg.courses.values() if str(c['attrs'].get('classification')).startswith('전공')]


def kind_of(c):
    """과목의 이수구분. 없으면 ''."""
    return str(c['attrs'].get('classification') or '')


def credits_of(c):
    """과목의 학점. 없으면 0."""
    return float(c['attrs'].get('credits') or 0)


def years_of(c):
    """편성된 학년들. 학년 칸이 없거나 '전'이면 네 학년 모두."""
    return set(re.findall(r'[1-4]', _grade_of(c))) or {'1', '2', '3', '4'}


def terms_of(c):
    """열리는 정규학기들({'1', '2'}의 일부)."""
    return {x for x in str(c['attrs'].get('term') or '').split(',') if x in ('1', '2')}


def opens_text(c):
    """편성된 때('3학년 2학기', '전 학년 1·2학기')."""
    grades, terms = years_of(c), terms_of(c)
    return '%s %s' % (
        '전 학년' if len(grades) == 4 else '·'.join(sorted(grades)) + '학년',
        '·'.join(sorted(terms)) + '학기' if terms else str(c['attrs'].get('term')),
    )


def course_text(c):
    """'자료구조(2학년 1학기, 3학점)' 꼴의 글."""
    return '%s(%s, %s학점)' % (c['name'], opens_text(c), number_text(credits_of(c)))


def major_by_letters(kg, word):
    """네 글자 전공 과목의 첫·셋째 글자('자구' → 자료구조) — 그렇게 줄어드는 과목이 하나일 때만."""
    found = [c for c in majors(kg) if re.fullmatch(r'[가-힣]{4}', c['name']) and c['name'][0] + c['name'][2] == word]
    return found[0] if len(found) == 1 else None


_TAIL = re.compile(r'(?:이랑|랑|하고|까지|부터|이나|나|과|와|은|는|이|가|을|를|도|만)$')

_NOT_NAME = re.compile(
    r'^(?:인지|교육|전공|전체|이수|졸업|영어|학점|수강|과목|이번|다음|그거|그것|필수|선택|교양|지금|나머지)$'
)


def courses_named_or_short(kg, text):
    """글에 나온 과목. 온 이름과 줄임말에 더해, 첫·셋째 글자로 줄인 전공 과목('자구')도 찾는다."""
    found = list(courses_named(kg, text))
    for word in re.findall(r'(?<![가-힣A-Za-z])[가-힣]{2,5}(?![가-힣])', str(text)):
        for short in (word, _TAIL.sub('', word)):
            course = major_by_letters(kg, short) if len(short) == 2 and not _NOT_NAME.match(short) else None
            if course:
                if course not in found:
                    found.append(course)
                break
    return found


def by_name(kg):
    """{과목 이름: 과목}."""
    return {c['name']: c for c in kg.courses.values()}


_KIND_ASK = re.compile(
    r'(전필|전공\s*필수|필수|전선|전공\s*선택)(?:은|는|이|가|인\s*(?:거|건|것|과목)\S?)?\s*(?:원래\s*)?(?:뭐|무엇|뭔|어떤|있|누구|몇)'
)


def which_kind(kg, user, sel, said, judged):
    """'(운체 데통 영상처리 담았는데) 이 중에 전필은 뭐예요?' — 앞에서 말한 과목 가운데 그 이수구분인 것. 앞에서 학년만 말했으면('거기 필수는 뭐 있는데') 그 학년에 편성된 과목."""
    q = said[-1]
    m = _KIND_ASK.search(q)
    if (
        len(said) < 2
        or not m
        or not re.match(
            r'^(?:그럼|그러면|근데)?(?:이중에?서?|그중에?서?|여기서|여기중에?|거기|거기서|거기에|거기중에?서?|이것들중에?|그것들중에?|이가운데|그가운데|그학년|그학기)',
            bare(q),
        )
        or re.search(r'교양|학점|안\s*들|남', q)
    ):
        return user
    kind = '전공필수' if '필' in m[1] else '전공선택'
    previous = said[-2]
    named = courses_named_or_short(kg, previous)
    if len(named) >= 2 and not re.match(r'^(?:그럼|그러면|근데)?(?:거기|그학년|그학기)', bare(q)):
        return _kind_among(user, named, kind)
    grade, term = re.search(r'([1-4])\s*학년', previous), re.search(r'([12])\s*학기', previous)
    if named or not grade or re.search(r'\d\s*학년.*\d\s*학년', previous) or re.search(r'교양|균교', previous):
        return user
    return _kind_in_grade(kg, user, kind, grade[1], term and term[1])


def _kind_among(user, courses, kind):
    """앞에서 말한 과목들 가운데 이 이수구분인 것."""
    chosen = [c for c in courses if kind_of(c) == kind]
    others = [c for c in courses if kind_of(c) != kind]
    return answer_with(
        user,
        '앞에서 말한 과목(%s) 가운데 %s' % (', '.join(c['name'] for c in courses), kind),
        '%d과목 — %s' % (len(chosen), ', '.join(c['name'] for c in chosen)) if chosen else '없음',
        '앞에서 말한 과목 가운데 %s이 무엇인지 묻는다' % kind,
        나머지=', '.join('%s(%s)' % (c['name'], kind_of(c)) for c in others) or None,
    )


def _kind_in_grade(kg, user, kind, grade, term):
    """그 학년(학기)에 편성된 이 이수구분의 과목. 전학년 과목은 따로 적는다."""
    courses = [
        c for c in majors(kg) if kind_of(c) == kind and grade in years_of(c) and (not term or term in terms_of(c))
    ]
    own = [c for c in courses if len(years_of(c)) < 4]
    every_grade = [c for c in courses if len(years_of(c)) == 4]
    term_text = ' %s학기' % term if term else ''
    return answer_with(
        user,
        '%s학년%s에 편성된 %s' % (grade, term_text, kind),
        '%d과목 — %s' % (len(own), ', '.join(map(course_text, own))) if own else '없음',
        '%s학년%s에 편성된 %s이 무엇인지 묻는다' % (grade, term_text, kind),
        학년과_관계없이_편성된_것=', '.join(map(course_text, every_grade)) or None,
    )


def term_sum(kg, user, sel, said, judged):
    """'(3학년 2학기 전선만 골라줘) 현장실습 빼고 그 학기 전필까지 다 들으면 몇 학점' — 그 학기에 편성된 과목의 학점 합."""
    q = said[-1]
    near = said[-2] if len(said) > 1 else ''
    grade_here, term_here = re.search(r'([1-4])\s*학년', q), re.search(r'([12])\s*학기', q)
    grade = grade_here or re.search(r'([1-4])\s*학년', near)
    term = term_here or re.search(r'([12])\s*학기', near)
    if (
        judged
        or not grade
        or not term
        or not re.search(r'(?:다|모두|전부|싹)\s*(?:들|이수|합|더)', q)
        or not re.search(r'몇\s*학점|학점\s*(?:이|은)?\s*(?:몇|얼마|총)', q)
        or re.search(r'교양|균교|졸업|\d\s*학점', q)
        or courses_named_or_short(kg, re.sub(r'현장\s*실습', '', q))
        or not (grade_here and term_here)
        and not re.search(r'그\s*학기|거기|그때|그거|까지', q)
    ):
        return user
    kinds = _kinds_to_sum(q, near)
    if not kinds:
        return user
    without_field = re.search(r'(?:표준\s*)?현장\s*실습\S{0,3}\s*(?:은|는|을)?\s*(?:빼|제외|말고|없이)', q)
    courses = [c for c in majors(kg) if kind_of(c) in kinds and grade[1] in years_of(c) and term[1] in terms_of(c)]
    chosen = [c for c in courses if '현장실습' not in c['name']]
    if not chosen or len(chosen) < len(courses) and not without_field:
        return user
    return answer_with(
        user,
        '%s학년 %s학기에 편성된 %s의 학점 합%s'
        % (grade[1], term[1], '과 '.join(sorted(kinds)), '(현장실습 제외)' if without_field else ''),
        '%s학점 — %s'
        % (
            number_text(sum(map(credits_of, chosen))),
            ', '.join('%s %s' % (c['name'], number_text(credits_of(c))) for c in chosen),
        ),
        '그 학기에 편성된 과목을 모두 들으면 몇 학점인지 묻는다',
    )


def _kinds_to_sum(q, previous):
    """더할 이수구분들. '전필까지'처럼 더하는 말이면 앞 질문이 말한 이수구분도 넣는다."""
    if re.search(r'전공(?!\s*(?:필수|선택))', q):
        return {'전공필수', '전공선택'}
    adds = re.search(r'까지|도|포함|합', q)
    return {
        kind
        for kind, words in (('전공필수', r'전필|전공\s*필수|필수'), ('전공선택', r'전선|전공\s*선택'))
        if re.search(words, q) or re.search(words, previous) and adds
    }


_CLASS_ARRANGED = (('분반 수', r'분반'), ('정원', r'(?<![가-힣])(?:수강\s*|최대\s*)?정원(?!\s*교수)'), ('강의실', r'강의실'), ('수업 요일과 시간', r'무슨\s*요일|몇\s*교시'))


def class_arranged(kg, user, sel, said, judged):
    """'그 수업 이번 학기에 몇 분반 열려요?' — 분반·정원·강의실·요일은 자료에 없다고 답한다. 개설 학기로 바꿔 답하거나 수를 지어내던 것."""
    q = said[-1]
    asked = [name for name, pattern in _CLASS_ARRANGED if re.search(pattern, q)]
    if not asked or len(flat(q)) > 40 or re.search(r'학년\s*정원|입학', q) or re.search(r'대체|대신', str(sel.get('question_resolved') or '')):
        return user
    courses = courses_named_or_short(kg, q) or [
        by_name(kg)[m['언급']]
        for m in sel.get('mentions') or []
        if isinstance(m, dict) and m.get('언급') in by_name(kg)
    ]
    what = '·'.join(asked)
    who = courses[0]['name'] + '의 ' if len(courses) == 1 else ''
    return answer_with(
        user,
        '%s%s' % (who, what),
        '자료에 없음 — 교육과정 자료에는 과목의 학점·이수구분·편성 학년과 학기만 있고 %s에 대한 내용은 없음' % what,
        '%s%s에 대해 묻는다' % (who, what),
        편성='%s, %s' % (kind_of(courses[0]), opens_text(courses[0])) if len(courses) == 1 else None,
    )


_WHY_REQUIRED = re.compile(
    r'왜\s*(?:꼭\s*|굳이\s*)?(?:전공\s*)?(?:필수|전필)\s*(?:예요|에요|이에요|야|임|이야|인가|인지|인\s*거|죠|지|냐|로|과목)|(?:필수|전필)(?:인|로\s*(?:정한|넣은|한))\s*(?:이유|까닭)'
)


def why_required(kg, user, sel, said, judged):
    """'심층상담은 왜 필수예요?' — 필수로 정한 까닭은 자료에 없고, 적혀 있는 것은 전공필수로 지정됐다는 것뿐이라고 답한다. '필수라서 필수'라고 하던 것."""
    q = said[-1]
    courses = courses_named_or_short(kg, q)
    if not courses and re.search(r'(?:전필|전공\s*필수)\S{0,4}\s*왜\s*(?:이렇게\s*)?(?:9|아홉|많)|왜\s*(?:전필|전공\s*필수)\S{0,4}\s*(?:이렇게\s*)?(?:9|아홉|많)', q):
        return answer_with(
            user,
            '전공필수를 9과목으로 정한 까닭',
            '자료에 없음 — 적혀 있는 것은 전공필수 9과목(21학점)을 모두 이수해야 한다는 것뿐임',
            '전공필수가 왜 9과목이나 되는지 묻는다',
        )
    if not _WHY_REQUIRED.search(q) or len(courses) != 1 or kind_of(courses[0]) != '전공필수' or re.search(r'안\s|모자|부족', q):
        return user
    name = courses[0]['name']
    return answer_with(
        user,
        '%s을 필수로 정한 까닭' % name,
        '자료에 없음 — 적혀 있는 것은 %s이 전공필수로 지정되어 있어 반드시 이수해야 한다는 것뿐임' % name,
        '%s을 왜 필수로 정했는지 묻는다' % name,
        편성='%s학점, %s' % (number_text(credits_of(courses[0])), opens_text(courses[0])),
    )


def why_zero(kg, user, sel, said, judged):
    """'산학캡스톤디자인1은 왜 0학점이에요?' — 까닭은 자료에 없다고 답한다."""
    q = said[-1]
    courses = courses_named_or_short(kg, q) or [
        by_name(kg)[m['언급']]
        for m in sel.get('mentions') or []
        if isinstance(m, dict) and m.get('언급') in by_name(kg)
    ]
    if (
        not re.search(r'왜|이유|까닭|어째서', q)
        or not re.search(r'0\s*학점|영\s*학점|학점이\s*없', q)
        or len(courses) != 1
        or credits_of(courses[0])
        or re.search(r'들어야|이수해야|필수', q)
    ):
        return user
    course = courses[0]
    return answer_with(
        user,
        '%s이 0학점인 까닭' % course['name'],
        '자료에 없음 — 편성표에 0학점으로 적혀 있을 뿐, 왜 0학점인지는 적혀 있지 않음',
        '%s이 왜 0학점인지 묻는다' % course['name'],
        편성='%s, %s' % (kind_of(course), opens_text(course)),
    )


# 풀이에서 읽는 꼴: '고급자료구조를 내년 1학기에 다시 수강할 수 있는지', '운영체제를 4학년 2학기에 이수해도 늦지 않은지'
_MOVE_ASKED = re.compile(
    r'(?:(?P<grade>[1-4])\s*학년\s*)?(?<!\d)(?P<term>[12])\s*학기(?:\([^)]*\))?(?:로|에)(?:도)?\s+(?!(?:편성된|개설된|배정된|배치된|개설되는|편성되는|열리는)\s)'
    r'[^.]{0,30}?(?:옮|미루|미뤄|보내|넘기|넘겨|당기|당겨|변경|수강|이수|들|개설|편성|열리)'
    r'[^.]{0,30}?(?:있는지|되는지|가능한지|괜찮은지|않은지|않는지|열리는지|허용|가능\s*여부)'
)
_FROM_TERM = re.compile(r'([1-4])\s*학년\s*([12])\s*학기')
_MOVED = re.compile(r'(?<!\d)(?P<term>[12])\s*학기(?:로|에)\s*(?:미루|미뤄|옮기|옮겨(?![질지])|당기|당겨|땡기|땡겨|늦추|늦춰|빼)')
_MOVES = re.compile(r'미루|미뤄|미룰|넘기|넘겨|넘길|옮기|옮겨|옮길|당기|당겨|당길|땡기|땡겨|늦')


def moved_term(kg, user, sel, said, judged=None):
    """'3-1에 네 개요? 하나만 2학기로 미루면 안 되나요?', '운영체제를 4학년 2학기에 들으면 늦나요?' — 말한 전공 과목이 그 학기에 열리는지."""
    q, reading = said[-1], str(sel.get('question_resolved') or '')
    move, grade = _MOVED.search(q), None
    if not move or re.search(r'[1-4]\s*학년', q[: move.end()]):
        move = _MOVE_ASKED.search(reading)
        grade = move and move['grade']
    if (
        not move
        or sel.get('route') not in ('LOOKUP', 'PERSONAL', 'NO_EVIDENCE')
        or re.search(r'계절|교양|(?:과목|수업)이\s*있는지|어떤|무엇|무슨|목록|몇', reading)
    ):
        return user
    courses = [c for c in _courses_to_move(kg, sel, q, reading, move) if _in_one_grade(c)]
    if not 0 < len(courses) <= 8:
        return user
    term = move['term']
    closed = [c for c in courses if term not in _terms_printed(c)]
    opened = [c for c in courses if term in _terms_printed(c)]
    if opened and move.re is _MOVE_ASKED and (
        not grade or len(courses) > 1 or not _open_case_asked(q, reading, opened[0], grade)
    ):
        return user  # '객체지향은 2학기에도 열려?'는 편성표 그대로 답하면 된다
    parts = []
    if closed:
        other = '2' if term == '1' else '1'
        parts.append(
            '안 됨 — %s: 편성표에서 %s학기에만 열려 %s학기에는 들을 수 없음. 미루면 그다음에 열리는 %s학기에 들어야 함'
            % ('·'.join(c['name'] for c in closed), other, term, other)
        )
    if opened and grade:
        c = opened[0]
        parts.append(
            '들을 수 있음 — %s: 편성은 %s학년 %s학기이고 %s학기에 열리는 과목이라 %s학년 %s학기에도 개설 학기가 맞음'
            % (c['name'], _grade_of(c), '·'.join(_terms_printed(c)), term, grade, term)
        )
    elif opened:
        parts.append('들을 수 있음 — %s: 편성표에서 %s학기에도 열림' % ('·'.join(c['name'] for c in opened), term))
    return answer_with(
        user,
        '말한 학기에 열리는지',
        '. '.join(parts),
        '과목을 %s학기에 들을 수 있는지 묻는다' % term,
        자료에_없는_것='편성된 학년이 아닌 해에 듣는 것을 막는 규정도, 된다고 정한 규정도 없음',
    )


def _in_one_grade(course):
    """편성 학년과 학기가 하나로 정해진 전공 과목인가."""
    return (
        kind_of(course).startswith('전공')
        and re.fullmatch(r'[1-4]', _grade_of(course))
        and re.fullmatch(r'[12](?:,[12])?', str(course['attrs'].get('term') or ''))
    )


def _courses_to_move(kg, sel, q, reading, move):
    """옮겨 들으려는 과목: 풀이나 질문이 이름을 댄 것, '3학년 1학기에 편성된 전공필수 과목 중 하나', 방금 조회한 과목의 차례로 찾는다."""
    named = courses_in_order(kg, reading) if move.re is _MOVE_ASKED else []
    named = named or courses_in_order(kg, q) or [kg.courses[c] for c in sel.get('courses') or [] if c in kg.courses]
    if named:
        return named
    at = _FROM_TERM.search(reading[: move.start()] if move.re is _MOVE_ASKED else reading)
    if at and '전공' in reading:
        kind = '전공필수' if '필수' in reading else '전공'
        return [
            c
            for c in kg.courses.values()
            if (_grade_of(c), str(c['attrs'].get('term'))) == at.groups() and kind_of(c).startswith(kind)
        ]
    codes = (sel.get('cypher_result') or {}).get('전체 과목코드') or []
    return [kg.courses[c] for c in codes if c in kg.courses] if move.re is _MOVED else []


def _open_case_asked(q, reading, course, grade):
    """그 학기에 열리는 과목을 편성된 학년이 아닌 때에 들어도 되는지 물은 것인가. '2학기에 이수하면 졸업 요건이 충족되는지'는 요건을 다시 세어야 하는 말이다."""
    return _grade_of(course) != grade and (bool(_MOVES.search(q)) or not re.search(r'충족|졸업|학점', reading))
