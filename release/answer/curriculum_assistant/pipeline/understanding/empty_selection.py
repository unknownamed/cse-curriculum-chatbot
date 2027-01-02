"""고르기가 항목·과목을 하나도 고르지 않은 질문에 근거를 붙인다. 모델을 부르지 않는다.

고른 것이 없으면 자료에 있는 것도 '없습니다'라고 답하게 된다. 질문 글과 고르기의 풀이에 나온 그래프의 이름으로 항목을 찾는다.
stages/understand가 fill → by_area → asked_requirement → nicknamed → rescue → by_year → blocked → listed 차례로 부르고(각각 붙였으면 True),
stages/compose가 as_query를 부른다. 낱말 목록을 손으로 적지 않고 그래프의 이름에서만 찾는다. 붙인 것은 sel['빈 고르기 채움']·sel['빈 목록 채움']에 남긴다."""

import math
import re

from ..rules import requirement_rules
from . import short_names

MAX_NODES = 4  # 한 번에 붙이는 최대 항목 수
NEED = 4.0  # 항목을 붙이는 데 드는 낱말 무게의 합. 드문 낱말(이름에 쓰인 항목이 다섯 남짓 이하)이 하나는 있어야 넘는다
WHOLE = 5  # 이름 머리를 통째로 볼 때의 최소 글자 수

_WORD = re.compile(r'[가-힣A-Za-z0-9]{3,}')
# 풀이말·토씨가 붙은 꼴과 수량은 무엇을 물었는지 알려 주지 않는다. _FORM은 좁은 색인, _TAIL·_VERB는 넓은 색인에서 뺀다
_FORM = re.compile(r'(?:는|에게|으로|이며|하여)$|^[0-9]+(?:학점|과목)$')
_TAIL = re.compile(r'(?:는|에게|으로|이며|하여|원문|한다|된다|에|을|를)$|^[0-9]+(?:학점|과목)?$')
_VERB = re.compile(r'(?:하지|하면|하여야|하고|하는|되지|되면|되는|않은|않는)$|(?<!제)한$|된$')


def _flat(text):
    """빈칸을 뗀 글."""
    return re.sub(r'\s+', '', str(text or ''))


def _head(node):
    """항목 이름의 머리(':'·'(' 앞)."""
    return re.split(r'[:(]', node['name'])[0]


def _is_empty(sel, *columns):
    """그 칸들에 고른 것이 하나도 없는가."""
    return not any(sel.get(column) for column in columns)


def _program_names(kg):
    """'컴퓨터공학과 단일전공' — 이 교육과정의 어느 질문에나 붙는 말들."""
    return set(_WORD.findall(' '.join(n['name'] for n in kg.concepts if n['kind'] == '전공유형')))


# ---------------- 낱말 색인 ----------------
def _index(kg):
    """요건·규정·영역의 이름 머리에 나오는 낱말: ([(항목 ID, 낱말들)], 낱말 → 쓰인 항목 수)."""
    got = getattr(kg, '_empty_index', None)
    if got:
        return got
    common = _program_names(kg)
    rows = [
        (n['id'], {w for w in _WORD.findall(_head(n)) if not _FORM.search(w)} - common)
        for n in kg.concepts
        if n['kind'] in ('규정', '요건', '영역', '교과 구분', '과목 묶음')
    ]
    kg._empty_index = (rows, _counts(words for _, words in rows))
    return kg._empty_index


def _wide_index(kg):
    """모든 항목의 이름 머리와 표의 칸 이름에 나오는 낱말: ([(항목 ID, 낱말들, 빈칸 뗀 이름 머리)], 낱말 → 쓰인 항목 수).
    이름 머리는 통째로 견줄 만큼 긴 것만 둔다(아니면 '')."""
    got = getattr(kg, '_rescue_index', None)
    if got:
        return got
    texts = ' '.join(str(v) for v in kg.curriculum.values() if isinstance(v, str))
    common = _program_names(kg) | set(_WORD.findall(texts)) | {'교육과정', '학년도'}
    department = _flat(kg.curriculum.get('학과'))  # '컴퓨터공학과 사무실 어디야?'의 '컴퓨터공학'은 학과 이름의 앞부분
    rows = []
    for n in kg.concepts:
        words = {
            w
            for text in _labels(n, {_head(n)})
            for w in _WORD.findall(text)
            if not _TAIL.search(w) and not _VERB.search(w) and not department.startswith(w)
        } - common
        whole = _flat(_head(n))
        usable = len(whole) >= WHOLE and whole not in common and n['kind'] != '전공유형'
        rows.append((n['id'], words, whole if usable else ''))
    kg._rescue_index = (rows, _counts(words for _, words, _ in rows))
    return kg._rescue_index


def _counts(word_sets):
    count = {}
    for words in word_sets:
        for w in words:
            count[w] = count.get(w, 0) + 1
    return count


def _labels(x, out):
    """항목 안의 이름표(label)를 모두 모은다."""
    if isinstance(x, dict):
        if isinstance(x.get('label'), str):
            out.add(x['label'])
        for v in x.values():
            _labels(v, out)
    elif isinstance(x, list):
        for v in x:
            _labels(v, out)
    return out


def _weight(words, count, total):
    """낱말들의 무게 합. 쓰인 항목이 적은 낱말일수록 무겁다."""
    return sum(math.log(1 + total / count[w]) for w in words)


def _best(score, ratio):
    """점수가 높은 항목 MAX_NODES개 가운데 맨 위 점수의 ratio배 이상인 것들."""
    top = sorted(score, key=lambda i: -score[i])[:MAX_NODES]
    return [i for i in top if score[i] >= ratio * score[top[0]]] if top else []


# ---------------- 고르기의 풀이에서 찾기 ----------------
def fill(kg, sel, wide=False):
    """조회하기로 해 놓고 고른 것이 없으면, 풀이에 이름이 적힌 과목과 드문 낱말이 나온 항목을 붙인다.
    wide는 이수 내역이 없는 대화에서 쓴다: 조회문이나 과목 목록만 있는 질문에도 돌고, 설명(연계표·로드맵·배분표) 같은 항목도 붙인다."""
    columns = ('nodes', 'courses') if wide else ('nodes', 'courses', 'cypher', 'list_courses')
    if sel.get('route') != 'LOOKUP' or not _is_empty(sel, *columns):
        return False
    text = sel.get('question_resolved') or ''
    courses = _courses_named(kg, text)
    top = _best(_scores_wide(kg, sel, text) if wide else _scores(kg, text) or _scores_named(kg, text), 0.6)
    if not courses and not top:
        return False
    sel['courses'] = list(dict.fromkeys(list(sel.get('courses') or []) + courses[:3]))
    sel['nodes'] = top
    sel['빈 고르기 채움'] = {'과목': sel['courses'], '항목': top}
    return True


def _courses_named(kg, text):
    """글에 이름이 그대로 나온 과목. 긴 이름 안에 든 짧은 이름은 뺀다."""
    names = {n['name'] for n in kg.courses.values() if len(n['name']) >= 2 and n['name'] in text}
    names = {n for n in names if not any(n != longer and n in longer for longer in names)}
    return [k for k, n in kg.courses.items() if n['name'] in names]


def _scores(kg, text):
    rows, count = _index(kg)
    weights = {i: _weight([w for w in words if w in text], count, len(rows)) for i, words in rows}
    return {i: weight for i, weight in weights.items() if weight}


def _scores_wide(kg, sel, text):
    """이름이 통째로 나온 항목을 먼저 친다. 띄어쓰기는 보지 않는다('졸업 후 진출 분야' = '졸업 후 진출분야')."""
    rows, count = _wide_index(kg)
    flat = _flat(text)
    score = {}
    for i, words, whole in rows:
        weight = _weight([w for w in words if w in text], count, len(rows))
        if whole and whole in flat:
            weight += NEED
        if weight >= NEED:
            score[i] = weight
    return score


def _scores_named(kg, text):
    """이름이 통째로 나온 항목들(설명·규정 …)."""
    flat = _flat(text)
    return {i: NEED + len(whole) for i, _words, whole in _wide_index(kg)[0] if whole and whole in flat}


def by_area(kg, sel):
    """드문 낱말로도 못 찾았으면, 풀이에 이름이 적힌 영역·교과 구분(균형교양·전공필수 …)의 요건·규정 가운데 풀이와 글자가 가장 많이 겹치는 것."""
    if sel.get('route') != 'LOOKUP' or not _is_empty(sel, 'nodes', 'courses', 'cypher', 'list_courses'):
        return False
    text = _flat(sel.get('question_resolved'))
    areas = {_flat(_head(n)) for n in kg.concepts if n['kind'] in ('영역', '교과 구분')}
    said = [name for name in areas if len(name) >= 3 and name in text]
    if not said:
        return False
    asked = _letter_pairs(text)
    score = {
        n['id']: len(_letter_pairs(_flat(_head(n))) & asked)
        for n in kg.concepts
        if n['kind'] in ('영역', '교과 구분', '요건', '규정', '과목 묶음')
        and any(name in _flat(_head(n)) for name in said)
    }
    sel['nodes'] = _best(score, 0.5)
    sel['빈 고르기 채움'] = {'과목': [], '항목': sel['nodes'], '까닭': '풀이에 영역·교과 구분 이름이 있음'}
    return True


def _letter_pairs(text):
    return {text[i : i + 2] for i in range(len(text) - 1)}


def asked_requirement(kg, sel):
    """'26학번인데 졸업하려면 몇 학점?' — 붙인 것이 학생 유형뿐이면 그것은 조건이지 물은 것이 아니다. 풀이가 이름으로 말한 학점 요건을 붙인다.
    다른 요건 이름 없이 졸업만 말했으면 졸업학점이다."""
    if sel.get('route') != 'LOOKUP' or not _is_empty(sel, 'courses', 'cypher', 'list_courses'):
        return False
    had = list(sel.get('nodes') or [])
    only_types = all((kg.nodes.get(i) or {}).get('kind') == '학생 유형' for i in had)
    if had and not (sel.get('빈 고르기 채움') and only_types):
        return False
    text = str(sel.get('question_resolved') or '')
    if '학점' not in text:
        return False
    ids = [i for _, i in requirement_rules.said_requirements(kg, text)]
    if not ids and re.search(r'(?<![가-힣])졸업(?!\s*(?:논문|인증|잔여))', text):
        ids = [i for k, i in requirement_rules.requirement_table(kg).items() if k == '졸업학점']
    if not ids:
        return False
    sel['nodes'] = had + ids[:MAX_NODES]
    sel['빈 고르기 채움'] = {'과목': [], '항목': sel['nodes'], '까닭': '풀이가 말한 학점 요건'}
    return True


def asked_standard(kg, sel):
    """성적표를 넣은 대화의 '(컴공은 전공 몇 학점?) 교양도 그만큼 들어야 돼?' — 규정을 묻는 질문의 풀이가 학점 기준이 얼마인지 물을 때만 asked_requirement와 같이 채운다."""
    text = str(sel.get('question_resolved') or '')
    if (
        sel.get('질문 대상') != '규정'
        or re.search(r'\d\s*학번|부전공|복수|편입|전과', text)
        or not re.search(
            r'학점\s*(?:기준|요건)?(?:은|이|는)?\s*(?:얼마|몇)|몇\s*학점', str(sel.get('question_resolved') or '')
        )
    ):
        return False
    return asked_requirement(kg, sel)


# ---------------- 질문 글에서 찾기 ----------------
def rescue(kg, sel, utterance):
    """'자료에 없음'이나 되묻기로 정하면서 고른 것이 없으면, 질문 글에 나온 항목 이름·표의 칸 이름으로 찾는다('학과권장교과목 뭐들어야해?').
    과목 목록만 청하고 항목을 고르지 않은 질문도 본다 — 목록 칸만으로는 근거가 하나도 붙지 않는다."""
    if sel.get('route') not in ('NO_EVIDENCE', 'CLARIFY') or not _is_empty(sel, 'nodes', 'courses', 'cypher'):
        return False
    top = _by_name(kg, utterance) or _by_value(kg, sel, utterance)
    said = str(utterance or '').strip()
    if not top and sel['route'] == 'NO_EVIDENCE' and len(said) >= 8 and not re.search(r'\s', said):
        # 띄어쓰기가 없는 질문은 낱말의 시작을 볼 수 없어 고르기의 풀이에서 찾는다('교양45학점들으면넘은건졸업잔여로옮겨주나요')
        top = _by_name(kg, str(sel.get('question_resolved') or ''))
    if not top:
        return False
    sel['nodes'] = top
    sel['빈 고르기 채움'] = {'과목': [], '항목': top, '까닭': '질문 글에 항목·칸 이름이 있음'}
    return True


def spelled(kg, text):
    """글의 줄임말을 그래프의 이름으로 푼 것('심화전선' → '심화전공선택')."""
    _names, short, _departments, _kinds = getattr(kg, '_short_names', None) or short_names._build(kg)
    for name, full in short.items():
        text = text.replace(name, full)
    return text


def _by_name(kg, utterance):
    """글에 이름 머리가 통째로 나오거나 드문 낱말이 나온 항목들. 줄임말을 푼 글에서도 찾는다."""
    rows, count = _wide_index(kg)
    said = str(utterance or '')
    score = {}
    for text in dict.fromkeys((said, spelled(kg, said))):
        flat = _flat(text)
        for i, words, whole in rows:
            hit = [w for w in words if w in text]
            weight = _weight(hit, count, len(rows)) if any(_starts(w, text) for w in hit) else 0
            if whole and whole in flat:
                weight += NEED
            if weight >= NEED:
                score[i] = max(weight, score.get(i, 0))
    return _best(score, 0.75)


def _starts(word, text):
    """낱말의 첫머리부터 나왔는가. '봉림소프트웨어전' 속의 '소프트웨어'는 아니다."""
    return re.search(r'(?<![가-힣A-Za-z0-9])' + re.escape(word), text) is not None


def _value_index(kg):
    """항목·과목 이름이 아니라 항목의 값에만 적힌 이름(로드맵의 비교과 프로그램 '봉림소프트웨어전') → 항목들."""
    index = getattr(kg, '_value_index', None)
    if index is not None:
        return index
    names = {_flat(c['name']) for c in kg.courses.values()} | {_flat(_head(n)) for n in kg.nodes.values()}
    department = _flat(kg.curriculum.get('학과'))
    index = {}
    for n in kg.concepts:
        for fact in n.get('facts') or []:
            value = _flat(fact.get('value')) if isinstance(fact.get('value'), str) else ''
            is_name = WHOLE < len(value) <= 20 and re.fullmatch(r'[가-힣A-Za-z]+', value)
            if is_name and value not in names and not department.startswith(value):
                index.setdefault(value, set()).add(n['id'])
    kg._value_index = {value: sorted(ids) for value, ids in index.items() if len(ids) <= MAX_NODES}
    return kg._value_index


def _by_value(kg, sel, utterance):
    """'봉림소프트웨어전 그거 뭐하는거야?' — 질문이나 고르기의 언급에 값이 통째로 나온 항목들."""
    mentions = [m.get('언급') if isinstance(m, dict) else m for m in sel.get('mentions') or []]
    texts = [_flat(t) for t in [utterance, *mentions]]
    found = [i for value, ids in _value_index(kg).items() if any(value in t for t in texts) for i in ids]
    return list(dict.fromkeys(found))[:MAX_NODES]


def nicknamed(kg, sel, utterance):
    """'봉림머시기 그거 몇학년때 하는거야' — 찾지 못한 이름이 항목의 값에만 적힌 이름이거나 그 앞부분이면 그 항목으로."""
    from .confirmation import VAGUE

    lost = [m.get('언급') for m in sel.get('unresolved_mentions') or [] if isinstance(m, dict) and m.get('언급')]
    misread = sel.get('route') == 'OUT_OF_SCOPE' and sel.get('풀이에서 뺀 신분')  # 이름을 다른 전공유형으로 읽어 범위 밖으로 돌린 것
    if not lost or not misread and sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE', 'CLARIFY'):
        return False
    for name in lost:
        flat, stem = _flat(name), _flat(VAGUE.sub('', str(name)))
        hit = {
            value: ids
            for value, ids in _value_index(kg).items()
            # 앞부분으로 찾는 것은 이름 길이의 값만 — '기초 어쩌고'가 긴 규정 문구에 걸리지 않게
            if value == flat or not misread and (stem != flat and len(stem) >= 2 and len(value) <= 8 and value.startswith(stem))
        }
        if len(hit) != 1:
            continue
        value, ids = next(iter(hit.items()))
        chosen = list(sel.get('nodes') or [])
        if set(ids) <= set(chosen):
            return False
        if value == flat and sel['route'] == 'LOOKUP':
            sel['nodes'] = list(dict.fromkeys(list(ids) + chosen))
        else:  # 무슨 말인지 몰라 아무 항목이나 고른 것은 버린다
            sel['nodes'] = list(ids)
        if value != flat:
            before = sel.get('question_resolved')
            sel['question_resolved'] = "%s (학생이 말한 '%s'은 원문의 '%s')" % (str(utterance).strip(), name, value)
            sel['풀이에서 되돌린 이름'] = {'앞': before, '뒤': None}
        sel['route'] = 'LOOKUP'
        sel['빈 고르기 채움'] = {'과목': [], '항목': list(ids), '까닭': '찾지 못한 이름이 항목의 값에 있음'}
        return True
    return False


# ---------------- 학년·학기별 편성 과목 ----------------
_BY_TERM = re.compile(r'(\d학년 (?:\d|계절)학기)$')
_TIMING = ('이수 시기 의무', '요건으로 정함')  # 그래프의 관계 이름 — 그 학기에 꼭 들어야 하는지


def by_year(kg, sel, text):
    """'2학년 때는 뭐 들어야 해?'에 고른 것이 없으면 학년·학기별로 모은 편성 전공 과목 표를 붙인다."""
    if sel.get('route') != 'LOOKUP' or not _is_empty(sel, 'nodes', 'courses', 'cypher'):
        return False
    if not re.search(r'[1-4]\s*학년', '%s %s' % (text or '', sel.get('question_resolved') or '')):
        return False
    hit = [n['id'] for n in kg.concepts if _has_term_column(n)]
    if not hit:
        hit = [i for i in ('IX.MAJOR_BY_TERM',) if i in kg.nodes]
    if not hit:
        return False
    sel['nodes'] = hit[:1]
    sel['빈 고르기 채움'] = {'항목': hit[:1]}
    return True


def _has_term_column(node):
    rows = node.get('member_rows') or node.get('rows') or []
    return any('학년·학기' in (r.get('values') or r) for r in rows if isinstance(r, dict))


def _term_indexes(kg, terms=None):
    """과목을 학년·학기마다 모은 색인 항목들(행 이름이 'N학년 M학기'). terms를 주면 그 학기들의 행이 모두 있는 것만."""
    out = []
    for n in kg.nodes.values():
        if n['kind'] != '설명' or not kg.sources(n['id'], '색인'):
            continue
        labels = {r.get('label') for r in n.get('member_rows') or []}
        if (terms <= labels) if terms else any(_BY_TERM.search(str(x)) for x in labels):
            out.append(n['id'])
    return out


def blocked(kg, sel):
    """'신입생인데 첫 학기에 뭐 들으면 돼?' — 대화에 없는 학년으로 거른다고 막은 조회(query_conditions) 대신 모든 학기의 편성 과목을 준다.
    어느 학기인지는 작성 모델이 질문의 말로 읽는다."""
    by_term = re.search(r'\.편성학[년기]', str(sel.get('cypher') or ''))
    if sel.get('route') != 'LOOKUP' or not sel.get('cypher_blocked') or not by_term:
        return False
    found = _term_indexes(kg)
    if not found:
        return False
    sel['nodes'] = list(dict.fromkeys(list(sel.get('nodes') or []) + found))
    sel['빈 목록 채움'] = found
    sel['막은 조회'] = sel.pop('cypher_blocked')
    sel['cypher'] = None
    return True


def listed(kg, sel):
    """'1학년부터 4학년까지 뭐 들어야 되는지 학기별로'에 학점 배분표만 고른 것처럼, 과목 목록을 청했는데 고른 항목에 딸린 과목이 없으면
    그 표와 같은 학년·학기로 과목을 모은 색인을 함께 붙인다."""
    if (
        sel.get('route') != 'LOOKUP'
        or sel.get('course_list_scope') != '전체'
        or not _is_empty(sel, 'courses', 'cypher')
        or not sel.get('nodes')
    ):
        return False
    nodes = [kg.nodes[i] for i in sel['nodes'] if i in kg.nodes]
    if any(_has_courses(n) for n in nodes):
        return False
    columns = [column for n in nodes for r in n.get('member_rows') or [] for column in r['values']]
    terms = {m.group(1) for m in map(_BY_TERM.search, columns) if m}
    found = [i for i in _term_indexes(kg, terms) if i not in sel['nodes']] if terms else []
    if not found:
        return False
    sel['nodes'] = list(sel['nodes']) + found
    sel['빈 목록 채움'] = found
    return True


def _has_courses(node):
    """과목이 딸린 항목인가(영역·과목 묶음이거나 표의 칸이 목록이다)."""
    if node['kind'] in ('영역', '과목 묶음'):
        return True
    return any(isinstance(v, list) and v for r in node.get('member_rows') or [] for v in r['values'].values())


def as_query(kg, sel, user):
    """프로그램이 찾아 더한 학기별 편성 과목(blocked·listed)을 작성 입력의 '근거'에서 '그래프 조회' 결과로 옮긴 입력을 돌려준다.
    근거로 두면 표마다 되풀이되는 '이수 시기 의무 — 원문이 정하지 않음'을 결론으로 삼아, 있는 목록을 '정해져 있지 않다'고 답한다. 다른 근거의 그 줄도 뺀다."""
    found = [i for i in sel.get('빈 목록 채움') or [] if i in kg.nodes]
    if not found or user.get('그래프 조회') or not isinstance(user.get('근거'), list):
        return user
    names = {kg.nodes[i]['name'] for i in found}
    rest = [_without_timing(item) for item in user['근거'] if item.get('항목') not in names]
    if len(rest) == len(user['근거']):
        return user  # 입력 한도 때문에 이미 빠졌다
    rows = [_term_row(r) for i in found for r in kg.nodes[i].get('member_rows') or []]
    shown = ', '.join('%s(편성표)' % kg.nodes[i]['name'].split(' (')[0] for i in found)
    return {**user, '근거': rest, '그래프 조회': {'조회한 것': shown, '결과 수': len(rows), '결과': rows}}


def _without_timing(item):
    """근거 항목에서 '그 학기에 꼭 들어야 하는지는 원문이 정하지 않음' 줄을 뺀 것."""
    item = dict(item)
    unsettled = item.get('원문이 정하지 않은 것')
    if isinstance(unsettled, list):
        item['원문이 정하지 않은 것'] = [t for t in unsettled if not str(t).startswith(_TIMING)]
        if not item['원문이 정하지 않은 것']:
            item.pop('원문이 정하지 않은 것')
    return item


def _term_row(row):
    courses = [m for v in row['values'].values() if isinstance(v, list) for m in v]
    return {'학년·학기': row['label'], '과목': [re.sub(r', 표기 [^)]*', '', str(m)) for m in courses]}
