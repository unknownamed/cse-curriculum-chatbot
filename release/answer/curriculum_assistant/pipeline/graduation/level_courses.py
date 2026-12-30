"""'3학년 전공 중에 안 들은 거', '2학년 전필 다 들었어?'처럼 편성 학년(학기)으로 전공 과목을 물은 성적표 질문의 값.

편성표에서 그 학년의 전공 과목을 골라 성적표와 견준다. 함수마다 '물은 항목'에 더할 칸 하나를 dict로 내고,
맡은 질문이 아니면 {}를 낸다. transcript_context가 course_lists를 거쳐 부른다."""

import re

from . import combined_sums, my_record
from .course_status import grade, is_judged, is_passed, is_required, opens

NOT_TAKEN_TITLE = '에 편성된 전공 과목 가운데 이수하지 않은 것'

SAYS_MISSED = re.compile(r'안\s*들|못\s*들|안\s*한|못\s*한|빠진|빠졌|빼먹|놓친|놓쳤|밀린|남은|남았')
_SAYS_NOT_TAKEN = re.compile(r'(?:이수|수강)하지\s*(?:않|못)|듣지\s*(?:않|못)|미이수|안\s*들|남은')
_EXCEPT_MISSED = re.compile(
    r'(?:안|못)\s*들은\s*(?:거|것|과목|건)?\s*(?:말고|빼고|제외)'
)  # '안 들은 거 말고 들은 것만'
_TAKEN_OR_NOT = re.compile(
    r'(?:들었든|이수했든|듣든)\s*(?:지\s*)?(?:안|못|말)\s*(?:들었든|이수했든|했든|듣든|들었던|든|았든)|(?:이수|수강)\s*여부\S{0,2}\s*(?:상관|관계)\s*없'
)  # '내가 들었든 안 들었든 2학년 전공과목 싹 다 보여줘'
_OTHER_LEVEL = re.compile(r'말고|빼고|빼면|제외|이외|외에|다른\s*(?:학년|학기)')
_ALL_TAKEN = re.compile(r'(?:다|모두|전부|싹)\s*(?:들었|이수했|이수한|들은|끝냈|끝낸|땄|채웠|했|한\s*(?:거|건|게))')

# '전선까지 다' — 그 구분도 넣어서 모두라는 말(그 구분만이라는 말이 아니다)
KIND_TOO = re.compile(
    r'(?:전공\s*필수|전필|전공\s*선택|전선)\s*(?:과목)?\s*(?:까지(?!\s*만)(?!\s*(?:는|은)?\s*(?:(?:다|모두|전부|싹)\s*)?(?:들었|들은|이수했|이수한|했|한\s*(?:상태|거)|끝냈|끝낸|채웠|채운))|도\s*(?:같이|함께|포함))'
)
# 목록이 답이 아니라 과목의 학점을 더하거나 견주어야 하는 말
NEEDS_CREDITS = re.compile(
    r'학점|채우|채워|충족|넘[어으나는]|(?:다|모두|전부)\s*(?:들으면|듣고|듣는다면|이수하면)|(?<!\d)\d{2,3}(?!\d)|제일|가장'
)
LEVEL_OF = re.compile(
    r'([1-4])\s*학년\s*(?:([12])\s*학기\s*(?:에\s*(?=편성|배정|있는|열리는))?)?(?:에\s*(?=편성|배정))?(?:편성|배정|과목|전공|전필|전선|꺼|거|것|수업)'
)


def _attempt_note(kg, node, courses):
    """이수하지 않은 과목 이름 뒤에 붙이는 말 — 지금 듣는 중인지, 들었지만 학점을 얻지 못했는지."""
    rows = my_record._find(kg, node, courses)
    if any(not grade(row) for row in rows):
        return ', 지금 듣는 중'
    return ', 들었지만 학점을 얻지 못함' if rows else ''


# '1학년 때 들어야 하는데 안 들은 거 있어?'
def missed(kg, sel, user, result, courses):
    """그 학년에 편성된 전공 과목 가운데 이수하지 않은 것 — '3학년 과목 중에 빠진 거'."""
    question, full = _question_or_reading(user)
    place = _place_text(question, full)
    years = list(
        dict.fromkeys(
            re.findall(
                r'([1-4])\s*학년\s*(?:[12]\s*학기\s*)?(?:때|에|과목|거|꺼|것|전공|전필|전선|편성|수업|동안)', place
            )
        )
    )
    if (
        len(years) != 1
        or sel.get('courses')
        or _EXCEPT_MISSED.search(question)
        or not SAYS_MISSED.search(question)
        or re.search(r'이상|이하|까지', KIND_TOO.sub(' ', question))
        or not is_judged(result)
    ):
        return {}
    year = years[0]
    terms = set(re.findall(r'[1-4]\s*학년\s*([12])\s*학기', place))
    term = next(iter(terms)) if len(terms) == 1 else None
    with_taken = bool(_TAKEN_OR_NOT.search(question))
    by_kind, has_required = _by_kind(kg, courses, year, term, with_taken)

    only = _only_kind(question)
    shown = {kind: names for kind, names in by_kind.items() if only in (None, kind)}
    title = '%s학년%s%s' % (year, ' %s학기' % term if term else '', NOT_TAKEN_TITLE)
    count = _count_line(shown)
    if with_taken:
        return {title.replace(NOT_TAKEN_TITLE, '에 편성된 전공 과목 전체(이수한 것까지)'): {**count, **shown}}
    if only:
        return {title: {**count, only: by_kind.get(only) or '없음'}}
    return {
        title: {
            **count,
            '전공필수(모두 이수해야 함)': by_kind.get('전공필수')
            or ('없음 — 모두 이수함' if has_required else '없음 — 이 학년에 편성된 전공필수가 없음'),
            '전공선택(골라 듣는 과목 — 꼭 들어야 하는 것은 아님)': by_kind.get('전공선택') or '없음 — 모두 이수함',
            '교양': '편성표에 학년이 적혀 있지 않음',
        }
    }


def _question_or_reading(user):
    """(견줄 질문, 질문 풀이). '(아직 안 들은 전선) 그중에 3학년 1학기에 열리는 거는?'은 안 들었다는 말이 풀이에만 있어 풀이로 읽는다."""
    question, full = user.get('질문') or '', str(user.get('질문 풀이') or '')
    if (
        not SAYS_MISSED.search(question)
        and re.search(r'그\s*중|이\s*중|거기', question)
        and _SAYS_NOT_TAKEN.search(full)
    ):
        question = full.replace('이수하지 않은', '안 들은').replace('편성된', '편성')
    return question, full


def _place_text(question, full):
    """학년·학기를 읽을 글. 질문이 학년을 말하지 않고 풀이가 정했으면 풀이, 아니면 질문."""
    if (
        not _SAYS_NOT_TAKEN.search(full)
        or _OTHER_LEVEL.search(question)
        or NEEDS_CREDITS.search(question)
        or re.search(r'[1-4]\s*학년', question)
    ):
        return question
    # '(저 이번에 3학년 올라갑니다) 1학기 전공 중에서 제가 안 들은 과목들이 뭔가요?' — 풀이의 학기가 질문과 같을 때
    said_terms = set(re.findall(r'(?<!학년 )(?<!학년)([12])\s*학기', question))
    placed = set(re.findall(r'([1-4])\s*학년\s*([12])\s*학기', full))
    same_term = (
        not re.search(r'[1-4]\s*학년|(?:다음|이번|지난|저번)\s*학기|\d{2,4}\s*[-년]', question)
        and len(placed) == 1
        and said_terms == {next(iter(placed))[1]}
        and _SAYS_NOT_TAKEN.search(question)
    )
    # '(3-1에 전필 뭐뭐 있지) 그 학기 전공 중에 나 아직 안 한 거 다 말해줘'
    points_back = re.search(r'(?:그|이|저|같은|해당)\s*(?:학기|학년)|(?:그|이)\s*중|거기', question)
    return full if same_term or points_back else question


def _only_kind(question):
    """전공필수·전공선택 가운데 하나만 물었으면 그 이름 — '3학년 1학기 전선 중에 안 들은 거'."""
    said = [
        kind
        for kind, pattern in (('전공필수', r'전공\s*필수|전필'), ('전공선택', r'전공\s*선택|전선'))
        if re.search(pattern, question)
    ]
    return said[0] if len(said) == 1 and not KIND_TOO.search(question) else None


def _by_kind(kg, courses, year, term, with_taken):
    """그 학년(학기)에 편성된 과목 → ({전공필수|전공선택: ['이름(학기, 상태)']}, 전공필수가 편성돼 있는가). 여러 학년에 걸친 과목(심층상담 '전', 현장실습 '2.3.4')도 넣는다."""
    by_kind, has_required = {}, False
    for node in kg.courses.values():
        attrs = node['attrs']
        if term and not opens(node, int(term)):
            continue
        if str(attrs.get('year')) != '전' and year not in str(attrs.get('year')).split('.'):
            continue
        has_required = is_required(node) or has_required
        taken = is_passed(kg, node, courses)
        if taken and not with_taken:
            continue
        by_kind.setdefault('전공필수' if is_required(node) else '전공선택', []).append(
            '%s(%s%s%s)'
            % (
                node['name'],
                _other_years(attrs, year),
                str(attrs.get('term')).replace('하계동계', '하계·동계') + '학기',
                ', 이수함' if taken else _attempt_note(kg, node, courses),
            )
        )
    return by_kind, has_required


def _other_years(attrs, year):
    """물은 학년에만 편성된 과목이 아니면 그 표시."""
    if str(attrs.get('year')) == year:
        return ''
    if attrs.get('year') == '전':
        return '전 학년 편성, '
    return '%s학년 편성, ' % str(attrs['year']).replace('.', '·')


def _count_line(shown):
    """목록이 두 과목 이상이면 맨 앞에 두는 과목 수. 목록을 옮기는 답이 몇 과목인지 다시 세지 않게 한다."""
    if sum(map(len, shown.values())) <= 1:
        return {}
    taking = sum(name.endswith(', 지금 듣는 중)') for names in shown.values() for name in names)
    parts = ' = ' + ' + '.join('%s %d' % (kind, len(shown[kind])) for kind in ('전공필수', '전공선택') if kind in shown)
    return {
        '과목 수': '%d과목%s%s'
        % (
            sum(map(len, shown.values())),
            parts if len(shown) > 1 else '',
            ' — 이 가운데 지금 듣는 중 %d과목' % taking if taking else '',
        )
    }


def listed(cells):
    """missed가 만든 칸에 실린 과목들('이름(학기, 상태)')."""
    return [
        name
        for title, cell in (cells or {}).items()
        if str(title).endswith(NOT_TAKEN_TITLE) and isinstance(cell, dict)
        for names in cell.values()
        if isinstance(names, list)
        for name in names
    ]


# '3학년 전필 다 들었어?'
def took_all(kg, user, result, courses):
    """그 학년(학기)에 편성된 과목 가운데 몇 과목을 이수했고 무엇이 빠졌는지."""
    question = str(user.get('질문') or '')
    years = list(dict.fromkeys(re.findall(r'([1-4])\s*학년', question)))
    terms = set(re.findall(r'[1-4]\s*학년\s*([12])\s*학기', question))
    term = next(iter(terms)) if len(terms) == 1 else None
    kinds = [name for name, _item in combined_sums._kinds(question)]
    if (
        len(years) != 1
        or not _ALL_TAKEN.search(question)
        or not is_judged(result)
        or not set(kinds) <= {'전공', '전공필수', '전공선택'}
        or not (kinds or re.search(r'과목|거|꺼|것', question))
        or re.search(r'이상|이하|까지|몇|학점|재수강|성적|들었을|으면|다면|친구|선배|후배|말고|빼고|언제', question)
    ):
        return {}
    year = years[0]
    asked = [k for k in ('전공필수', '전공선택') if k in kinds or not set(kinds) & {'전공필수', '전공선택'}]
    conclusions, details = [], {}
    for kind in asked:
        conclusion, details[kind] = _took_all_of(kg, courses, kind, year, term)
        conclusions.append(conclusion)
    any_year = [
        node
        for node in kg.courses.values()
        if str(node['attrs'].get('year')) == '전'
        and node['attrs'].get('classification') in asked
        and not is_passed(kg, node, courses)
    ]
    cell = {'답': '. '.join(conclusions), **details}
    if any_year and '전공필수' in asked:
        cell['학년이 정해지지 않은 전공필수 가운데 아직 이수하지 않은 것'] = ', '.join(c['name'] for c in any_year)
    title = '%s학년%s에 편성된 %s 과목을 모두 이수했는지' % (year, ' %s학기' % term if term else '', '·'.join(asked))
    return {title: cell}


def _took_all_of(kg, courses, kind, year, term):
    """한 구분의 (결론, 몇 과목 가운데 몇 과목을 이수했고 무엇이 빠졌는지)."""
    pool = [
        node
        for node in kg.courses.values()
        if node['attrs'].get('classification') == kind
        and str(node['attrs'].get('year')) == year
        and (not term or opens(node, int(term)))
    ]
    if not pool:
        return (
            '%s 과목은 그때 편성된 것이 없음' % kind,
            '%s학년%s에 편성된 %s 과목 없음' % (year, ' %s학기' % term if term else '', kind),
        )
    left = [node for node in pool if not is_passed(kg, node, courses)]
    label = '전공필수 과목' if kind == '전공필수' else '전공선택 과목'
    if left:
        conclusion = '%s은 모두 이수하지는 않음(%d과목 가운데 %d과목 이수)' % (label, len(pool), len(pool) - len(left))
    else:
        conclusion = '%s은 모두 이수함' % label
    names = [
        '%s(%s학기%s)' % (node['name'], node['attrs'].get('term'), _attempt_note(kg, node, courses)) for node in left
    ]
    detail = '%d과목 가운데 %d과목 이수%s' % (
        len(pool),
        len(pool) - len(left),
        ' — 이수하지 않은 것: ' + ', '.join(names) if left else ' — 모두 이수함',
    )
    if left and kind == '전공선택':
        detail += '(골라 듣는 과목이라 모두 들어야 하는 것은 아님)'
    return conclusion, detail


# '제가 들은 전공 중에 2학년 편성 과목이 몇 개예요?'
def taken_of_level(kg, user, result, courses, conversation):
    """이수한 전공 과목을 편성 학년으로 — 이어 묻는 '그중 필수는요?', '1학년 과목은요?'도 맡는다.
    전 학년 편성(심층상담)이나 여러 학년 편성(현장실습)은 그 학년 과목으로 세지 않고 따로 적는다."""
    question, full = user.get('질문') or '', user.get('질문 풀이') or ''
    said = LEVEL_OF.findall(question) or LEVEL_OF.findall(full)
    years = list(dict.fromkeys(year for year, _term in said))
    terms = {term for _year, term in said}  # '2학년 2학기 과목만'
    if len(years) != 1 or len(terms) != 1 or not _asks_taken_of_level(question, full, conversation):
        return {}
    year, term = years[0], next(iter(terms))
    required, elective, any_year, many_years = [], [], [], []
    for node in kg.courses.values():
        attrs = node['attrs']
        years_said = str(attrs.get('year') or '')
        if not str(attrs.get('classification') or '').startswith('전공') or not is_passed(kg, node, courses):
            continue
        if term and not opens(node, int(term)):
            continue
        if years_said == year:
            both_terms = term and ',' in str(attrs.get('term'))
            (required if is_required(node) else elective).append(
                node['name'] + ('(1·2학기 편성)' if both_terms else '')
            )
        elif years_said == '전':
            any_year.append(node['name'])
        elif year in years_said.split('.'):
            many_years.append('%s(%s학년 편성)' % (node['name'], years_said.replace('.', '·')))
    if not (required or elective or any_year or many_years):
        return {}

    def part(kind, names):
        return '%s %d과목%s' % (kind, len(names), '(%s)' % ', '.join(names) if names else '')

    cell = {
        '답': '%d과목 — %s, %s'
        % (len(required) + len(elective), part('전공필수', required), part('전공선택', elective))
    }
    if any_year:
        cell['전 학년 편성이라 %s학년 과목으로 세지 않은 것' % year] = any_year
    if many_years:
        cell['여러 학년 편성이라 따로 적은 것'] = many_years
    return {'이수한 전공 과목 가운데 %s학년%s 편성' % (year, ' %s학기' % term if term else ''): cell}


def _asks_taken_of_level(question, full, conversation):
    """들은 과목을 편성 학년으로 물었는가. 다른 조건이 섞였거나 스스로 온전한 편성표 질문이면 아니다."""
    asked_before = [m for m in conversation or [] if m.get('role') == 'user'][-2:]
    before = ' '.join(m.get('content') or '' for m in asked_before)
    if (
        SAYS_MISSED.search(question)
        or _SAYS_NOT_TAKEN.search(full)
        or re.search(r'교양|기교|균교|확교|빼고|말고|제외|재수강|성적|[A-DF]\s*(?:\+|0)|\d\s*학점', question)
        or re.search(r'학[년기]\s*(?:때|동안)|학[년기]에\s*(?:들|이수|수강)|이상|이하|까지', question + full)
        or not re.search(r'들은|들었|이수한|이수했|수강한', '%s %s %s' % (question, full, before))
    ):
        return False
    # '4학년 전공선택 과목 목록 알려주세요'
    asks_table = (
        not re.search(r'들은|들었|이수한|이수했|수강한', question)
        and not re.search(r'들은|이수한|수강한', full)
        and re.search(r'목록|알려|뭐\S{0,2}\s*있|어떤|무슨', question)
    )
    return not asks_table
