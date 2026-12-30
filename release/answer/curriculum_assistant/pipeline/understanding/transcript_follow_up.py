"""이수 내역을 넣은 대화에서 앞말에 기댄 질문에 답할 값을 이수 내역과 자료로 계산한다. 모델을 부르지 않는다.

  own    본인 값을 알아야 답할 수 있는데 규정 질문으로 읽힌 것을 고친다(transcript_context)
  those  '그거 다 따면'의 '그거'에 앞 대화의 과목을 넣는다(transcript_context)
  cells  질문이 물은 값을 '이름 → 값'의 칸으로 만든다(crossed_conditions). 맡는 질문은 아래 함수마다 적었다
이수 내역(courses)의 한 줄은 {'학수번호', '과목명', '이수구분', '학점', '성적', '년도', '학기'}이고, 성적이 비어 있으면 지금 듣는 과목이다."""

import re

from ..graduation import course_lists, judging, question_focus


def _flat(text):
    """빈칸을 뗀 글."""
    return re.sub(r'\s+', '', str(text or ''))


def _grade(course):
    return (course.get('성적') or '').strip()


def _passed(course):
    return _grade(course).upper() in judging.PASS_GRADES


# ---------------- 고르기 결과 고치기 ----------------
_DIFF = re.compile(
    r'(?:총|전체)?\s*(?:취득|이수|딴|들은)\S*\s*(?:학점)?\S*.{0,8}(?:졸업|인정)\S*.{0,14}(?:다르|다른|달라|차이|왜|같)'
)
_IF = re.compile(r'(?:들으면|따면|이수하면|통과하면|듣고\s*나면)')
_THOSE = re.compile(r'(?<![가-힣])(?:그거|그것|그걸|이거|이걸|걔|그\s*(?:과목|두|세|네|\d)|거기|저거)')
_FULL = re.compile(r'(?:다|모두|전부|끝|완료)\s*(?:차|채워|충족|끝|돼|되)|영역|몇\s*학점')


def own(sel, q):
    """'총 취득학점이랑 졸업학점이 왜 달라?', '그거 들으면 다 채워져?' — 내 값을 알아야 답이 되는 물음인데 규정 질문으로 읽힌 것을 고친다."""
    q = str(q or '')
    if sel.get('질문 대상') != '규정' or sel.get('route') != 'LOOKUP':
        return
    if re.search(r'친구|선배|후배|동기|보통|일반적|원칙', q):
        return
    my_share = re.search(r'배분', q) and re.search(r'(?<![가-힣])(?:저|제가|제|내가|내|나)(?![가-힣])|들은\s*편', q)
    if _DIFF.search(q) or my_share:
        sel['질문 대상'] = '본인 기록'
    elif _asks_if_taken(q):
        sel['질문 대상'] = '둘 다'
    else:
        return
    sel['대상 고침'] = '규정'


def _asks_if_taken(q):
    """'그거 다 따면 전필 몇학점이야' — 가리킨 과목을 들으면 얼마나 차는지 물었는가."""
    return bool(_THOSE.search(q) and _IF.search(q) and _FULL.search(q))


def those(kg, sel, q, before, courses):
    """'3학년 2학기 전필은 뭐들으면됨' 뒤의 '그거 다 따면 전필 몇학점이야' — 고르기가 가정할 과목을 비웠으면,
    풀이와 앞 대화에 모두 이름이 나온 아직 이수하지 않은 과목을 넣고 고친 질문 풀이를 돌려준다(해당하지 않으면 None)."""
    q = str(q or '')
    if sel.get('질문 대상') not in ('본인 기록', '둘 다') or not _asks_if_taken(q):
        return None
    if re.search(r'빼|제외|말고|안\s*들', q):
        return None
    asks = sel.get('물은 것') or []
    if any(isinstance(x, dict) and any((x.get('가정') or {}).values()) for x in asks):
        return None
    done = {_flat(c.get('과목명')) for c in courses if _passed(c) or not _grade(c)}
    named = _names_in_both(kg, _flat(sel.get('question_resolved')), _flat(before))
    names = [n for n in named if _flat(n) not in done]
    if not 0 < len(names) <= 4:
        return None
    sel['질문 대상'] = '본인 기록'
    supposed = {'더할 과목': names, '뺄 과목': [], '학점': []}
    sel['물은 것'] = [*asks, {'연산': '가정', '항목': '전체', '과목 언급': '', '가정': supposed}]
    sel['가정에 이은 과목'] = names
    return '%s — 지금까지 이수한 것에 %s까지 이수하면 어떻게 되는지 묻는다("가정한 결과"의 값)' % (
        q.strip(),
        '·'.join(sorted(names)),
    )


def _names_in_both(kg, reading, prior):
    """두 글에 모두 나온 과목명(네 글자 이상, 긴 이름부터). 긴 이름 안에 든 짧은 이름은 뺀다."""
    both = {
        n['name']
        for n in kg.courses.values()
        if len(_flat(n['name'])) >= 4 and _flat(n['name']) in reading and _flat(n['name']) in prior
    }
    keep = []
    for name in sorted(both, key=len, reverse=True):
        if not any(_flat(name) in _flat(longer) for longer in keep):
            keep.append(name)
    return keep


# ---------------- 물은 값의 칸 ----------------
def cells(kg, q, read, before, courses, adm, asked, answer=''):
    """(물은 항목에 더할 칸들, 바꿀 질문 풀이 또는 None). before는 바로 앞 질문, answer는 바로 앞 답, adm은 입학연도, asked는 이미 만든 칸들."""
    out = {
        **rest_of(q, answer, courses, kg),
        **placed(q, before, courses, kg),
        **weeks(q, asked, kg),
        **balance(q, asked),
        **level_plan(q, before, courses, adm, kg),
        **again(q, kg),
    }
    reading = next((text % q.strip() for name in out for part, text in READ if part in name), None)
    return out, reading


_REST = re.compile(
    r'(?:거기|그\s*중|이\s*중|여기|저기|그\s*(?:과목|목록))(?:서|에서|에|들)?(?:\s*(?:에서|중에서?))?\s*(?:내가|제가|나는|저는|나|저)?\s*(?:아직\s*)?(?:안|못)\s*(?:들은|들었|이수한|한)|(?:거기|그\s*중|이\s*중)\S*\s*\S{0,6}\s*(?:이수하지|듣지)\s*않은'
)


def rest_of(q, answer, courses, kg):
    """'4학년 2학기에 열리는 전선 뭐있어' 뒤의 '거기서 내가 안들은거만' — 바로 앞 답이 든 과목을 들은 것·지금 듣는 것·듣지 않은 것으로 가른다."""
    if not answer or not _REST.search(q) or re.search(r'[1-4]\s*학년|[12]\s*학기|전공|교양|전필|전선|영역', q):
        return {}
    found = _courses_in(kg, _flat(answer))
    if not 2 <= len(found) <= 30:
        return {}
    had, now, never = [], [], []
    for n in found:
        mine = [c for c in courses if _is_course(c, n)]
        if any(_passed(c) for c in mine):
            had.append(n['name'])
        elif any(not _grade(c) for c in mine):
            now.append(n['name'])
        else:
            never.append(n['name'])
    shown = {'듣지 않은 과목(답)': _count_and_names(never)}
    if now:
        shown['지금 듣고 있어 듣지 않은 것으로 세지 않는 과목'] = _count_and_names(now)
    shown['이미 이수한 과목'] = _count_and_names(had)
    return {'바로 앞 답에서 든 과목 가운데': shown}


def _is_course(taken, node):
    """이수 내역의 한 줄이 그 과목인가."""
    return taken.get('학수번호') == node['attrs'].get('code') or _flat(taken.get('과목명')) == _flat(node['name'])


def _courses_in(kg, text):
    """빈칸 뗀 글에 이름이 나온 과목들(나온 차례대로, 긴 이름을 먼저 본다)."""
    left, found = text, []
    for n in sorted(kg.courses.values(), key=lambda n: -len(_flat(n['name']))):
        name = _flat(n['name'])
        if len(name) >= 3 and name in left:
            found.append((left.index(name), n))
            left = left.replace(name, '·' * len(name))
    return [n for _, n in sorted(found, key=lambda t: t[0])]


def _count_and_names(names):
    return '%d과목%s' % (len(names), ': ' + ', '.join(names) if names else '')


_NOW = re.compile(r'(?:지금|현재|요즘)\s*(?:듣|수강)|이번\s*학기|듣고\s*있는|수강\s*중')
_LAST = re.compile(r'작년|지난\s*해')
_PLACE = re.compile(
    r'(?:[1-4]|몇)\s*학년(?:\s*[12]\s*학기)?\s*(?:편성\s*)?(?:과목|거|것|꺼|전공|수업)\s*(?:이에요|예요|이야|야|인가|인지|맞|들|이죠|죠|임)'
)


def placed(q, before, courses, kg):
    """'지금 듣는 전공들 다 2학년 1학기 과목이에요?', 이어서 '작년에 들은 전공은요?' — 그 과목들이 편성된 학년·학기."""
    follows = bool(re.fullmatch(r'.*(?:은|는)\s*(?:요|여|용)?\s*[?？.!~]*\s*', q)) and _PLACE.search(before)
    now = bool(_NOW.search(q))
    if not (now or _LAST.search(q)) or not re.search(r'전공|과목|수업', q) or not (_PLACE.search(q) or follows):
        return {}
    years = [int(c['년도']) for c in courses if str(c.get('년도') or '').isdigit()]
    if not years:
        return {}
    last_year = max(years) - 1
    major = '전공' in q or (follows and '전공' in before and '교양' not in q)
    rows = [c for c in courses if (not _grade(c) if now else str(c.get('년도')) == str(last_year))]
    if major:
        rows = [c for c in rows if '전공' in str(c.get('이수구분') or '')]
    terms = _offered_terms(kg, rows)
    if not terms:
        return {}
    at = set(re.findall(r'([1-4])\s*학년(?:\s*([12])\s*학기)?', q))
    if len(at) == 1:
        terms = {'답': _all_in_term(terms, *next(iter(at))), **terms}
    when = '지금 듣는' if now else '작년(%d년)에 들은' % last_year
    return {'%s %s과목이 편성된 학년·학기' % (when, '전공 ' if major else ''): terms}


def _offered_terms(kg, rows):
    """과목 이름 → 편성된 학년·학기. 하나라도 편성표에서 찾지 못하면 빈 dict."""
    terms = {}
    for c in rows:
        node = next((n for n in kg.courses.values() if _is_course(c, n)), None)
        offered = question_focus._offered(node) if node is not None else None
        if not offered:
            return {}
        terms[node['name']] = offered
    return terms


def _all_in_term(terms, year, term):
    """그 과목들이 모두 물은 학년(·학기)에 열리는지의 답."""

    def fits(offered):
        return offered.startswith(year + '학년') and (not term or term in offered.split('학년')[1])

    where = '%s학년%s' % (year, ' %s학기' % term if term else '')
    misses = ['%s(%s)' % (name, offered) for name, offered in terms.items() if not fits(offered)]
    if misses:
        return '%s에 편성되지 않은 과목이 있음: %s' % (where, ', '.join(misses))
    both = [name for name, offered in terms.items() if term and '1,2' in offered]
    also = '(그 가운데 %s은 다른 학기에도 열림)' % ', '.join(both) if both else ''
    return '예, %d과목 모두 %s에 열리는 과목임%s' % (len(terms), where, also)


def weeks(q, asked, kg):
    """'표준현장실습1 … 그게 몇 주짜리였죠?' — 편성표의 실기 칸이 주 단위인 과목의 기간."""
    if not re.search(r'몇\s*주|기간|얼마\s*동안|며칠|몇\s*(?:달|개월)', q):
        return {}
    out = {}
    for name in (asked or {}).get('과목') or {}:
        node = next((n for n in kg.courses.values() if n['name'] == name), None)
        values = [f.get('value') for f in (node or {}).get('facts') or [] if f.get('label') == '실기']
        period = next((v for v in values if isinstance(v, dict) and v.get('unit') == 'WEEK'), None)
        if period:
            out[name] = '%s주' % judging._num(period['amount'])
    return {'실습 기간(편성표 실기 칸)': out} if out else {}


def balance(q, asked):
    """'균교 12학점 채웠으니까 그건 끝이지' — 학점은 채웠지만 빈 영역이 있으면 아직 아니라고 답할 칸."""
    if re.search(r'더\s*(?:들|하|채)|면(?![가-힣])', q) or not re.search(r'균형\s*교양|균교', q):
        return {}
    if not re.search(r'끝|다\s*(?:채|됐|된|한|했)|충족|완료|해결|됐(?:지|네|죠|나)|된\s*거', q):
        return {}
    rows = (asked or {}).get('요건') or {}
    credits, areas = _current(rows, '균형교양 학점'), _current(rows, '균형교양 영역')
    missing = re.search(r'빠진 영역 ([^|]+)', areas)
    if '| 충족' not in credits or '부족' not in areas:
        return {}
    shown = missing[1].strip() + ' 영역' if missing else '빠진 영역의'
    text = '아직 아님 — 12학점 기준은 채웠지만 네 영역 모두에서 1과목 이상이어야 하는데 %s 과목이 없음' % shown
    return {'균형교양을 다 채웠는지': text} if missing else {}


def _current(rows, name):
    """요건 칸의 '지금' 값(글)."""
    row = rows.get(name)
    return str((row.get('지금') if isinstance(row, dict) else row) or '')


def level_plan(q, before, courses, adm, kg):
    """'1학년 표준 학점 배분이랑 비교하면 저 많이 들은 편이에요?' — 16쪽 학점배분구조표의 그 학년 합과 이 학생이 그 학년에 취득한 학점."""
    kind = next((k for k in ('전공', '교양') if k in q), '')
    only_kind = re.fullmatch(
        r'\s*(?:그럼|그러면)?\s*(전공|교양)(?:만|은|는|으로|쪽)\S{0,2}(?:\s*(?:보면|따지면|치면)\S{0,2})?\s*[?？.!~]*\s*',
        q,
    )
    if only_kind and '배분' in before:  # '전공만 보면요?'
        q = '%s %s' % (before, kind)
    levels = set(re.findall(r'([1-4])\s*학년', q))
    if '배분' not in q or not re.search(r'비교|견주|보다|많|적(?:게|은|나|어)|맞게|편(?:이|인)', q):
        return {}
    if len(levels) != 1 or not adm or len(re.findall('전공|교양', q)) > 1:
        return {}
    if re.search(r'학기|전필|전선|기초|균형', q):
        return {}
    plan = _credit_plan(kg, kind)
    level = int(next(iter(levels)))
    if len(plan) != 8 or not _attended_every_term(courses, int(adm), level):
        return {}
    year = int(adm) + level - 1
    got = sum(
        float(c.get('학점') or 0)
        for c in courses
        if str(c.get('년도')) == str(year) and _passed(c) and kind in str(c.get('이수구분') or '')
    )
    first, second = plan[2 * level - 2 : 2 * level]
    return _plan_cell(kind + ' ' if kind else '', level, year, first, second, got)


def _credit_plan(kg, kind):
    """학점 배분표의 여덟 학기 값(전공이나 교양만, 또는 전체)."""
    if not kind:
        return course_lists._plan(kg)
    return course_lists._plan_of(kg, next(r[2] for r in course_lists._KIND_ROWS if r[0] == kind))


def _attended_every_term(courses, admitted, level):
    """입학한 해부터 그 학년까지 한 학기도 거르지 않았는가 — 휴학했으면 연도로 학년을 알 수 없다."""
    terms = {
        (int(c['년도']), str(c.get('학기')))
        for c in courses
        if str(c.get('년도') or '').isdigit() and str(c.get('학기')) in ('1', '2')
    }
    attended = sorted(t for t in terms if t[0] <= admitted + level - 1)
    return attended == [(admitted + i, term) for i in range(level) for term in '12']


def _plan_cell(kind, level, year, first, second, got):
    """배분표와 견준 한 칸. kind는 '전공 '·'교양 ' 또는 ''."""
    num = judging._num
    gap = got - first - second
    compared = '배분표와 같음'
    if gap:
        compared = '배분표보다 %s학점 %s' % (num(abs(gap)), '많음' if gap > 0 else '적음')
    name = '%d학년 %s학점 배분표(원문 16쪽)와 견줌' % (level, kind)
    return {
        name: '배분표 1학기 %s + 2학기 %s = %s학점 | 이 학생이 %d학년(%d년)에 취득한 %s학점 %s학점 | %s'
        % (num(first), num(second), num(first + second), level, year, kind, num(got), compared)
    }


def again(q, kg):
    """'그 F 받은 과목 다시 들으면 앞의 건 어떻게 돼요?' — 재수강하면 앞의 기록이 어떻게 되는지. 그래프에 그 규정이 있을 때만."""
    if not re.search(r'다시\s*(?:들|이수|수강)|재수강', q) or not re.search(
        r'(?:앞|전|원래|처음|기존|먼저|예전|옛|그\s*[A-F])\S*\s*(?:들은\s*|받은\s*)?(?:의\s*)?(?:건|거|것|게|기록|성적|학점|점수)\S{0,2}\s*(?:어떻게|어케|어찌|없어|남|삭제|지워|사라)',
        q,
    ):
        return {}
    if not any(
        c.get('관계') == '중복 계산' and c.get('값') is False and '재수강' in str(c.get('세부'))
        for c in kg.claims.get('RU.GE_RETAKE') or []
    ):
        return {}
    return {
        '재수강하면 앞의 이수 기록': '먼저 이수한 과목은 삭제되고 학점은 중복해서 세지 않음(새로 이수한 것만 셈). 평점이나 성적표에 앞의 성적이 어떻게 남는지는 원문·학사담당자 답변에 없음'
    }


# 만든 칸의 이름에 앞의 글이 있으면 질문 풀이를 뒤의 글로 바꾼다
READ = (
    (
        '바로 앞 답에서 든 과목 가운데',
        '%s — 바로 앞 답에서 든 과목 가운데 이 학생이 아직 듣지 않은 과목만 알려 달라는 것',
    ),
    ('편성된 학년·학기', '%s — 그 과목들이 각각 몇 학년 몇 학기에 편성된 과목인지 묻는다'),
    ('균형교양을 다 채웠는지', '%s — 균형교양 요건(12학점과 네 영역)을 모두 끝냈는지 묻는다'),
    ('학점 배분표(원문 16쪽)와 견줌', '%s — 이 학생이 그 학년에 취득한 학점이 배분표보다 많은지 적은지 묻는다'),
    ('재수강하면 앞의 이수 기록', '%s — 재수강하면 먼저 이수한 기록이 어떻게 되는지 묻는다'),
)
