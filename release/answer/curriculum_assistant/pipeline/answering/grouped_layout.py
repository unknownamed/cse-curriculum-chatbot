"""'졸업하려면 뭐 더 들어야 해?'처럼 졸업까지 남은 것 전체를 물었을 때, 남은 요건을 전공·교양·졸업 잔여학점으로 묶어 작성 입력에 넣는다.

성적표로 판정한 학생의 질문이고 적을 것이 3줄 이상일 때만 한다. 되는지·몇 학점인지만 묻는 질문은 그대로 둔다. stages/compose.py가 write를 부른다."""

import re

from ..graduation import course_lists, judging, question_focus, requirement_values
from ..rules import transcript_rules

KEY, SHAPE = '졸업까지 남은 것(묶음)', '답의 모양'
_ASKS = re.compile(
    r'뭐|뭘|머가|무슨|무엇|어떤|어느|정리|전부|모두|싹|빠짐|다\s*(?:알려|말해|봐)|판정|충족\s*여부|부족|모자|남은|비는|들어야\s*(?:하|되|할|될)|안\s*되는'
)
_SHORT = re.compile(
    r'몇|얼마|퍼센트|%|왜|때문|제일|가장|더한|합치|합하|(?:돼|되|되나|되는\s*거|되는\s*건가|가능|할\s*수\s*있|맞|끝|괜찮)\S{0,4}\s*[?？]*\s*$'
)
_PASSED = re.compile(
    r'(?:다|모두|전부|싹)\s*(?:붙|통과|패스|따|이수|끝)\S{0,3}면|(?:통과|패스|이수)\s*(?:한다고|했다고)'
)  # '이번 학기 다 붙으면 나 뭐 남아?'
_MAJOR = ('전공필수 과목', '전공필수 학점', '전공선택 학점')
_BASIC = ('미래설계', 'AI융합기초', '열린사고와표현', '글로벌의사소통')
_LIB = (*_BASIC, '기초교양 학점', '균형교양 영역', '균형교양 학점', '교양 잔여학점')


def _whole(sel):
    """고르기가 졸업 요건 전체의 부족·목록·판정을 묻는 질문으로 읽었는가."""
    return any(
        isinstance(o, dict)
        and o.get('항목') == '전체'
        and o.get('연산') in ('부족한 것', '과목 목록', '충족 여부', '전체 판정')
        for o in sel.get('물은 것') or []
    )


def _node(kg, name):
    """이름이 같은 과목."""
    return next((n for n in kg.courses.values() if n['name'] == name), None)


def _course(kg, name, note):
    """'운영체제(3학점, 3학년 1학기, 지금 듣는 중)'처럼 학점·편성 학기·덧붙일 말을 단 과목 이름."""
    n = _node(kg, name)
    credits = '%s학점' % judging._num((n or {}).get('attrs', {}).get('credits') or 0) if n else ''
    details = [x for x in (credits, question_focus._offered(n) if n else '', note) if x]
    return name + ('(%s)' % ', '.join(details) if details else '')


def _line(kg, row, text, now):
    """요건 한 줄을 묶음 안에 적을 글로. text: question_focus.gaps가 적은 말(부족 학점과 지금 듣는 과목까지), now: 지금 듣는 과목들."""
    name = row['요건']
    if name == '전공필수 과목':
        courses = [_course(kg, x, '지금 듣는 중' if x in now else '') for x in row.get('빠진 과목') or []]
        return '전공필수: ' + ', '.join(courses)
    pick = re.match(r'(.+?) 가운데 (\d+)과목', str(row.get('기준') or ''))
    taking = re.search(r'\((지금 듣는 과목을[^)]*)\)\s*$', text)
    if pick:
        nodes = [_node(kg, x.strip()) for x in pick[1].split(',')]
        credits = {judging._num(n['attrs'].get('credits') or 0) for n in nodes if n}
        return '%s: %s 가운데 %s과목%s%s' % (
            name,
            pick[1],
            pick[2],
            '(%s학점)' % credits.pop() if len(credits) == 1 and all(nodes) else '',
            ' — ' + taking[1] if taking else '',
        )
    if name == '균형교양 영역':
        areas = row.get('빠진 영역') or []
        return '균형교양: %s 영역에서 %s1과목 이상%s' % (
            ', '.join(areas),
            '영역마다 ' if len(areas) > 1 else '',
            ' — ' + taking[1] if taking else '',
        )
    return '%s: %s' % (name, text)


def groups(kg, base, then):
    """남은 요건 묶음 → ({제목: 줄들}, 졸업학점에서 남은 양). base: 지금 판정, then: 지금 듣는 과목을 모두 통과했을 때의 판정."""
    lines = question_focus.gaps(kg, base, then)
    rows = {r['요건']: r for r in base.get('요건별') or []}
    after = {r['요건']: r for r in (then or {}).get('요건별') or []}
    out = {}

    def put(total, title, names):
        have = [n for n in names if n in lines]
        if '전공필수 과목' in have and '전공필수 학점' in have:
            have.remove('전공필수 학점')  # 과목마다 학점이 적혀 있음
        if '기초교양 학점' in have and any(n in have for n in _BASIC):
            have.remove('기초교양 학점')
        body = [_line(kg, rows[n], lines[n], question_focus._taking(rows[n], after.get(n))) for n in have]
        taking = re.search(r'\(지금 듣는 과목을[^)]*\)$', lines.get(total) or '')
        if taking:  # 제목과 같은 말은 한 번만
            body = [x.removesuffix(taking[0]) for x in body]
        if total in lines or body:
            left = ' — ' + lines[total] if total in lines else ' — 전체 학점은 채움, 아래만 남음'
            out[title + left] = body or ['과목은 정해져 있지 않음']

    put('전공 학점', '전공', _MAJOR)
    put('교양 학점', '교양', _LIB)
    free = lines.get('졸업 잔여학점')
    if free is not None:
        out['졸업 잔여학점 — ' + (free.split(' — ')[0] if '원문이 정하지' in free else free)] = [
            '자유선택 교과목으로 채움'
        ]
    rest = [n for n in lines if n not in (*_MAJOR, *_LIB, '전공 학점', '교양 학점', '졸업 잔여학점', '졸업학점')]
    if rest:
        out['그 밖의 요건'] = ['%s: %s' % (n, lines[n]) for n in rest]
    return out, lines.get('졸업학점')


def electives(kg, courses):
    """이미 이수했거나 지금 듣는 것을 뺀 전공선택 과목을 편성 학년·학기마다 → {'3학년 1학기': ['운영체제(3)', …]}. 여러 학년에 걸친 과목(현장실습)은 끝에."""
    by_term = {}
    for n in kg.courses.values():
        a = n['attrs']
        if a.get('classification') != '전공선택' or not a.get('year'):
            continue
        grades = [(c.get('성적') or '').strip() for c in course_lists.my_record._find(kg, n, courses)]
        if any(g.upper() in judging.PASS_GRADES or not g for g in grades):
            continue
        by_term.setdefault(question_focus._offered(n), []).append(
            '%s(%s)' % (n['name'], judging._num(a.get('credits') or 0))
        )
    return dict(sorted(by_term.items(), key=lambda x: (len(re.findall(r'\d', x[0].split('학년')[0])) > 1, x[0])))


def _asks_whole(user, sel, asked, q):
    """남은 요건 전체의 목록을 원하는 질문인가. '몇 학점 남았어?'·'전공 빼고 뭐 남았어?'는 아니다."""
    if list(asked) != ['졸업 전체'] or not _whole(sel) or re.search(r'말고|빼고|제외', q):
        return False
    if _SHORT.search(q) and not re.search(r'뭐|뭘|머가|무슨|무엇|어떤|정리', q):
        return False
    return bool(
        _ASKS.search(q) or re.search(r'다시|기준|치고|쳐서', q) and _ASKS.search(str(user.get('질문 풀이') or ''))
    )


def _after_this_term(q, said):
    """'이번 학기 다 붙으면' 또는 그렇게 말한 뒤의 '그러고 나면 뭐 남아?'인가."""
    return bool(
        _PASSED.search(q)
        or re.search(r'^\s*(?:그러고\s*나면|그렇게\s*되면|그러면\s*그|그\s*(?:뒤|다음|후)(?:엔|에는|에)?)', q)
        and any(transcript_rules.PASS.search(str(x)) for x in (said or [])[-4:-1])
    )


def write(kg, user, sel, said, judged, state):
    """남은 것 전체를 물은 질문이면 '물은 항목' 칸을 묶음으로 바꾸고 답의 모양을 더한 작성 입력, 아니면 받은 그대로.
    said: 학생의 글들, judged: (판정 결과, 이수 과목 목록), state: 이수 내역."""
    asked = user.get(question_focus.KEY) if isinstance(user.get(question_focus.KEY), dict) else {}
    q = str((said or [''])[-1])
    if not judged or not _asks_whole(user, sel, asked, q):
        return user
    result, courses = judged[:2]
    whole = asked['졸업 전체']
    if result.get('결론') == '판정하지 않음' or not isinstance(whole, dict):
        return user
    then = requirement_values.after_pass(kg, state, result, courses)
    if then and _after_this_term(q, said):
        base, then, passed = then[0], None, True
    else:
        base, then, passed = result, then[0] if then else None, False
    grouped, short = groups(kg, base, then)
    if sum(len(v) for v in grouped.values()) < 3:
        return user
    cell = {'결론': '부족한 요건 있음', **_amounts(base, then, short, passed), **grouped}
    met = [x['요건'] for x in base.get('요건별') or [] if x['결과'] == '충족' and x['요건'] != '교양 인정 상한']
    if met and re.search(r'판정|충족\s*여부|요건\S*\s*(?:계산|확인)', q):
        cell['이미 채운 요건'] = ', '.join(met)
    needs_elective = any(x.startswith('전공선택') for lines in grouped.values() for x in lines)
    pick = electives(kg, courses) if course_lists.LEFT in whole and needs_elective else {}
    if pick:
        cell['고를 수 있는 전공선택 과목(괄호는 학점, 이 가운데 필요한 학점만큼만 들으면 됨)'] = pick
    unsure = whole.get('원문이 정하지 않아 충족을 가리지 못한 요건')
    if unsure:
        cell['원문이 정하지 않아 충족을 가리지 못한 요건'] = unsure
    out = {k: v for k, v in user.items() if k != question_focus.KEY}
    out[question_focus.KEY] = {KEY: cell}
    out[SHAPE] = (
        '첫 문장에 결론(더 들어야 하는 최소 학점)을 쓴다. 그다음 "%s"의 묶음마다 **묶음 이름 — 남은 양**을 굵은 제목 한 줄로 쓰고, 그 안의 줄을 빠짐없이 "- "로 시작하는 목록으로 쓴다. 묶음과 줄의 값은 그대로 옮기고 합치거나 더하지 않는다. 꼭 들어야 하는 과목과 골라 들으면 되는 과목이 구분되게 쓴다. %s%s'
        % (
            KEY,
            (
                '"이미 채운 요건"은 맨 끝에 한 줄로만 쓴다.'
                if '이미 채운 요건' in cell
                else '이미 채운 요건은 쓰지 않는다.'
            ),
            ' 고를 수 있는 전공선택 과목은 마지막 묶음으로, 학년·학기마다 한 줄에 과목을 이어 쓴다.' if pick else '',
        )
    )
    return out


def _amounts(base, then, short, passed):
    """더 들어야 하는 최소 학점과, 그와 다르면 졸업학점 합계에서 남은 양(short)."""
    least = lambda r: (r.get('모든 요건을 채우는 데 더 들어야 할 학점') or {}).get('최소')
    out = {}
    if passed:
        out['기준'] = '지금 듣는 과목을 모두 통과했을 때'
    if not least(base):
        return out
    credits = '%s학점' % judging._num(least(base))
    later = ''
    if then and least(then) is not None:
        later = '(지금 듣는 과목을 모두 통과하면 그 뒤에 %s학점)' % judging._num(least(then))
    out['모든 요건을 채우려면 더 들어야 하는 최소 학점'] = credits + later
    if short and not short.startswith(credits):
        out['졸업학점 합계만 보면'] = short
    return out


def on(user):
    """묶어 쓰는 모양을 넣은 작성 입력인가."""
    return SHAPE in user
