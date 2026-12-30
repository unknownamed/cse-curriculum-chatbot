"""학생이 말한 이름을 그래프의 과목·표·항목에 잇는다. 모델을 부르지 않는다.

  check_mentions  고르기가 옮긴 이름(언급)이 정말 학생 글이나 앞 답에 있는지 가린다(selection이 고르기 출력을 읽을 때)
  resolve_name    이름 하나를 자료의 대상에 잇는다(이 폴더 밖에서도 부른다)
  link_names      언급과 질문 글에 그대로 나온 이름을 모두 이어 고르기 결과에 더한다(stages/understand)
이름·별칭은 그래프와 줄임말 파일에서만 온다(name_index). 모델이 고른 항목은 빼지 않고 더하기만 한다."""

import re
from dataclasses import dataclass, field

from . import name_index
from .course_mentions import PARTICLES
from .name_index import TABLE_ROWS_MAX, area_side, flat, forms, key, letter_places
from .name_index import one_hangul_apart, shortened, sounds_alike

ROUTES = ('LOOKUP', 'PERSONAL', 'NO_EVIDENCE', 'CLARIFY')  # 자료를 보고 답하는 경로(서비스 안내·범위 밖은 아니다)
PART_MAX = 6  # 과목명의 일부·분류 칸 값으로 잇는 최대 과목 수. 넘으면 너무 넓어 잇지 않는다
# 글에 그대로 없어도 고르기의 해석으로 받는 연결(잘못 친 이름이나 '그거' 같은 말을 풀어 쓴 이름)
STRONG = ('학수번호', '과목명', '정규화 과목명', '영문명', '별칭')

_CODE = re.compile(r'[A-Za-z]{3}[0-9]{3,4}')
_CODE_WORD = re.compile(r'(?<![A-Za-z0-9])[A-Za-z]{3}[0-9]{3,4}(?![0-9])')
_NUM_TAIL = re.compile(r'^(.*?)([0-9]+)$')
_HANGUL = re.compile(r'[가-힣A-Za-z0-9]')
_UNIT = re.compile(r'^(?:[0-9]|학점|학년|학기|회|시간|주|개|과목|명|점|%)')
VAGUE = re.compile(
    r'\s*(?:머시기|뭐시기|머시깽이|뭐시깽이|거시기|어쩌고(?:\s*저쩌고)?|어쩌구(?:\s*저쩌구)?|뭐더라|뭐였더라|뭐였지|어쩌구|블라블라)\S{0,2}$'
)


# ---------------- 이름 하나 잇기 ----------------
@dataclass
class _Name:
    """이을 이름 하나."""

    kg: object
    ix: name_index.Index
    text: str
    forms: list  # 그대로와, 끝의 조사를 뗀 꼴
    whole: str  # 그대로를 견줄 꼴로


def _found(kind, targets, how):
    return {'종류': kind, '대상': targets, '방식': how}


def resolve_name(kg, text):
    """이름 하나 → {'종류': '과목'|'표'|'항목'|None, '대상': [...], '방식': 어떻게 이었는지}.
    대상은 과목이면 과목 키, 표면 (항목 ID, 행 이름), 항목이면 항목 ID. 앞의 방법으로 찾으면 뒤의 방법은 보지 않는다."""
    whole_forms = forms(text)
    name = _Name(kg, name_index.index(kg), text, whole_forms, key(whole_forms[0]))
    for find in _WHOLE_NAME:
        hit = find(name)
        if hit:
            return hit
    name.forms = _without_false_particle(name)
    for find in _PART_OF_NAME:
        hit = find(name)
        if hit:
            return hit
    return _found(None, [], '찾지 못함')


def _by_code(name):
    """'CDA0013' — 인쇄 학수번호. '컴퓨터프로그래밍(GEA7261)'처럼 이름에 번호가 붙은 것도."""
    printed = name.ix.printed
    for f in name.forms:
        if _CODE.fullmatch(f) and f.upper() in printed:
            return _found('과목', sorted(printed[f.upper()]), '학수번호')
    inside = [c for code in _CODE.findall(str(name.text or '')) for c in sorted(printed.get(code.upper(), []))]
    return _found('과목', list(dict.fromkeys(inside)), '언급 안의 학수번호') if inside else None


def _by_course_name(name):
    """'대학영어 1' — 과목명 그대로, 띄어쓰기·기호·로마숫자만 다른 이름, 영문명, 줄임말의 차례로."""
    ix = name.ix
    for f in name.forms:
        if f in ix.name:
            return _found('과목', sorted(ix.name[f]), '과목명')
    for f in name.forms:
        k = key(f)
        if k and k in ix.key:
            return _found('과목', sorted(ix.key[k]), '정규화 과목명')
        if k and k in ix.eng:
            return _found('과목', sorted(ix.eng[k]), '영문명')
    for f in name.forms:
        k = key(f)
        if k and k in ix.alias:
            return _found('과목', sorted(ix.alias[k]), '별칭')
    return None


def _by_area(name):
    """'자연과학 쪽' — 영역."""
    for f in name.forms:
        area = area_side(name.kg, f)
        if area:
            return _found('항목', [area], '영역 이름')
    return None


def _by_one_letter_off(name):
    """'데이터베이스개론' → 데이타베이스개론. 한글 한 글자만 다른 과목이 하나로 정해질 때."""
    ix = name.ix
    for f in name.forms:
        near = {c for other, codes in ix.key.items() if one_hangul_apart(f, other) for c in codes}
        if len(near) != 1:
            continue
        # '한국어 말하기 중급'은 한국어말하기1(중급)·2(중급) — 번호만 뺀 이름이 같은 과목이 있으면 한 글자 다른 과목 대신 그 과목들
        k = key(f)
        same = sorted({c for c, other in ix.course_keys if other != k and re.sub(r'[0-9]', '', other) == k})
        if same:
            return _found('과목', same, '숫자 뺀 과목명')
        if any(
            one_hangul_apart(f, other) and sounds_alike(f, other)
            for other, codes in ix.key.items()
            if near & set(codes)
        ):
            return _found('과목', sorted(near), '한 글자 다른 과목명')
    return None


def _by_row(name):
    """작은 표의 행 이름."""
    for f in name.forms:
        k = key(f)
        if k and k in name.ix.rows:
            return _found('표', name.ix.rows[k], '표 행')
    return None


def _by_concept(name):
    """'균형교양' — 요건·영역·묶음 같은 항목 이름. 딸린 과목이 몇 개 안 되면 그 과목도 함께 적는다."""
    for f in name.forms:
        k = key(f)
        if k and k in name.ix.concept:
            hit = _found('항목', [name.ix.concept[k]], '항목 이름')
            members = name.ix.members.get(name.ix.concept[k]) or []
            if 0 < len(members) <= PART_MAX:
                hit['소속 과목'] = members
            return hit
    return None


def _by_course_value(name):
    """'이룸학기' — 과목의 분류 칸 값과 같은 말이면 그 값을 가진 과목."""
    for f in name.forms:
        k = key(f)
        if k and k in name.ix.values:
            columns = name.ix.values[k]
            codes = sorted({c for cs in columns.values() for c in cs})
            how = '과목 칸 값(%s)' % ', '.join(sorted(columns))
            if len(codes) <= PART_MAX:
                return _found('과목', codes, how)
            return _found(None, codes, '%s 후보 %d개 — 너무 넓어 잇지 않음' % (how, len(codes)))
    return None


def _by_each_word(name):
    """'자료구조랑 알고리즘' — 여러 낱말이면 낱말마다 과목명과 같은지. 붙은 글자 안의 과목명('인공지능개론'의 인공지능)은 잇지 않는다."""
    words = [w for w in re.split(r'[\s,/]+', ' '.join(str(name.text or '').split())) if w]
    if len(words) < 2:
        return None
    hit = []
    for word in words:
        same = next((key(f) for f in forms(word) if key(f) in name.ix.key), None)
        if same is not None:
            hit += sorted(name.ix.key[same])
    return _found('과목', list(dict.fromkeys(hit)), '언급 안의 과목명') if hit else None


def _by_department(name):
    """'행정' — 다른 학과 이름이면 이름에 그 글자가 든 과목으로 잇지 않는다."""
    if any(key(f) in name.ix.departments for f in name.forms):
        return _found('항목', [], '관련 학과 이름')
    return None


def _without_false_particle(name):
    """'비교과'·'경영학과'의 끝 '과'는 조사가 아니다 — '비교'·'경영학'이 든 과목으로 잇지 않게 뗀 꼴을 뺀다."""
    whole = name.whole
    if len(name.forms) > 1 and whole.endswith('과') and (whole.endswith('학과') or whole in name.ix.words):
        return name.forms[:1]
    return name.forms


def _by_part(name):
    """'캡스톤디자인' → 산학캡스톤디자인1·2. 과목명(없으면 영문명)의 일부."""
    ix = name.ix
    for f in name.forms:
        k = key(f)
        if len(k) < 2:
            continue
        part = [c for c, other in ix.course_keys if k in other]
        if not part and len(k) >= 4 and k.isascii():
            part = sorted({c for other, codes in ix.eng.items() if k in other for c in codes})
        few = 0 < len(part) <= PART_MAX
        # '자연과학'·'심화'는 과목 이름의 일부이면서 영역 이름의 앞부분이다 — 영역으로 읽는다
        area = area_side(name.kg, f + ' 쪽') if few else None
        if area:
            return _found('항목', [area], '영역 이름 앞부분')
        if len(part) == 1 and not dict(ix.course_keys)[part[0]].startswith(k):
            # '과학글쓰기' — 사회과학글쓰기의 가운데 글자이면서 과학기술글쓰기를 줄인 말
            more = [c for c in shortened(ix, k) if c not in part]
            if more:
                return _found('과목', more + part, '줄인 과목명 또는 과목명 일부')
        if few:
            return _found('과목', part, '과목명 일부')
        if part:
            return _found(None, part, '과목명 일부(후보 %d개 — 너무 넓어 잇지 않음)' % len(part))
    return None


def _by_part_and_number(name):
    """'캡스톤2' — 이름에 '캡스톤'이 있고 끝 번호가 2인 과목."""
    for f in name.forms:
        m = _NUM_TAIL.match(key(f))
        if not m or len(m.group(1)) < 2:
            continue
        stem, number = m.groups()
        part = []
        for c, other in name.ix.course_keys:
            tail = _NUM_TAIL.match(other)
            if stem in other and tail and tail[2] == number:
                part.append(c)
        if 0 < len(part) <= PART_MAX:
            return _found('과목', part, '과목명 일부 + 번호')
    return None


def _by_part_one_letter_off(name):
    """과목명의 일부와 한글 한 글자만 다르고 그런 과목이 하나일 때."""
    for f in name.forms:
        k = key(f)
        if len(k) < 5 or name.whole.endswith('학과'):
            continue
        near = {}  # 과목 → 한 글자만 다른 토막들
        for c, other in name.ix.course_keys:
            for i in range(len(other) - len(k) + 1):
                if one_hangul_apart(k, other[i : i + len(k)]):
                    near.setdefault(c, []).append(other[i : i + len(k)])
        if len(near) == 1 and any(sounds_alike(k, piece) for found in near.values() for piece in found):
            return _found('과목', sorted(near), '과목명 일부(한 글자 다름)')
    return None


def _by_dropping_vague(name):
    """'캡스톤 머시기' — 이름 끝에 붙인 얼버무린 말을 빼고 다시 잇는다."""
    for f in name.forms:
        bare = VAGUE.sub('', f).strip()
        if bare != f and len(key(bare)) >= 2:
            hit = resolve_name(name.kg, bare)
            if hit['종류'] and hit['대상']:
                return dict(hit, 방식=hit['방식'] + '(얼버무린 말을 뺌)')
    return None


def _by_shortening(name):
    """'컴비전' → 컴퓨터비전, '대생설' → 대학생활의설계."""
    for f in name.forms:
        hit = shortened(name.ix, key(f))
        if hit:
            return _found('과목', hit, '줄인 과목명')
    return None


def _by_department_word(name):
    """'컴과'·'기계공학부' — 학과를 부르는 말이거나 '과'로 끝나는 원문 낱말. 잇지 않되 찾지 못한 이름으로 알리지도 않는다."""
    whole = name.whole
    if not whole:
        return None
    ours = key(name.kg.curriculum.get('학과') or '')
    if re.search(r'(?:학과|학부)$', whole) or (
        whole.endswith('과') and (whole in name.ix.words or name_index.pieces(whole, ours))
    ):
        return _found('항목', [], '학과를 부르는 말 또는 원문에 쓰인 낱말')
    return None


# 이름 전체로 찾는 방법과, 이름의 일부로 찾는 방법. 차례대로 해 본다
_WHOLE_NAME = (
    _by_code,
    _by_course_name,
    _by_area,
    _by_one_letter_off,
    _by_row,
    _by_concept,
    _by_course_value,
    _by_each_word,
    _by_department,
)
_PART_OF_NAME = (
    _by_part,
    _by_part_and_number,
    _by_part_one_letter_off,
    _by_dropping_vague,
    _by_shortening,
    _by_department_word,
)


# ---------------- 고르기의 언급이 정말 나온 말인지 ----------------
_IN_USER, _IN_ANSWER, _INTERPRETED = '사용자 글', '앞 답변', '고르기 해석(글에 그대로 없음)'


def check_mentions(kg, mentions, turns, answers=()):
    """고르기의 언급이 학생 글·앞 답에 실제로 있는지 견준다. (남긴 언급 기록, 버린 언급)을 돌려준다.
    글에 그대로 없으면 과목명·별칭 등 확실한 연결(STRONG)이 되는 이름만 '고르기 해석'으로 남긴다."""
    user, answered = [key(t) for t in turns], [key(t) for t in answers]
    kept, dropped, seen = [], [], set()
    for mention in mentions:
        if not isinstance(mention, str) or not mention.strip():
            continue
        name = ' '.join(mention.split())
        if '→' in name:
            name = _side_of_arrow(kg, name, user)
        if not name or name in seen:
            continue
        seen.add(name)
        where = _where_said(kg, name, user, answered)
        if where:
            kept.append({'언급': name, '찾은 곳': where})
            continue
        pieces = _said_pieces(kg, name, user, seen)
        seen.update(piece['언급'] for piece in pieces)
        kept += pieces
        if not pieces:
            dropped.append(name)
    return kept, dropped


def _appears(name, texts):
    """이름(조사 뗀 꼴 포함)이 그 글들 가운데 하나에 있는가."""
    return any(key(f) in t for f in forms(name) if key(f) for t in texts)


def _is_strong(kg, name):
    return resolve_name(kg, name)['방식'] in STRONG


def _side_of_arrow(kg, name, user):
    """고르기가 줄임말 후보 줄을 그대로 옮긴 '공수 → 공업수학 (GEA7301)'에서 쓸 쪽. 왼쪽은 학생이 쓴 말, 오른쪽은 그 해석이다.
    왼쪽이 학생 글에 있고 그 말로 과목이 정해지면 왼쪽, 아니면 오른쪽(끝의 학수번호는 뗌)."""
    left, right = (' '.join(p.split()) for p in name.split('→', 1))
    right = re.sub(r'\s*\(\s*[A-Za-z]{3}[0-9]{3,4}\s*\)\s*$', '', right).strip()
    if left and _appears(left, user) and _is_strong(kg, left):
        return left
    return right or left


def _where_said(kg, name, user, answered):
    """언급을 찾은 곳(없으면 None)."""
    if _appears(name, user):
        return _IN_USER
    if _appears(name, answered):
        return _IN_ANSWER
    if _code_and_name(kg, name, user):
        return _IN_USER
    return _INTERPRETED if _is_strong(kg, name) else None


def _code_and_name(kg, mention, user):
    """'CDA0013 프로그래밍언어론'처럼 고르기가 학생이 말한 학수번호 뒤에 과목명을 붙여 적은 언급인가.
    번호가 학생 글에 있고 나머지가 그 번호 과목의 이름이면 참."""
    printed = name_index.index(kg).printed
    codes = list(dict.fromkeys(c.upper() for c in _CODE_WORD.findall(str(mention or ''))))
    if len(codes) != 1 or codes[0] not in printed or not any(key(codes[0]) in t for t in user):
        return False
    rest = key(_CODE_WORD.sub(' ', str(mention)))
    courses = [kg.courses[c] for c in printed[codes[0]]]
    names = {key(name) for n in courses for name in (n['name'], n['attrs'].get('name_printed')) if name}
    return not rest or rest in names


def _said_pieces(kg, name, user, seen):
    """'공학수학(공업수학)'·'자구, 자료구조'처럼 덧붙여 적은 언급의 조각 가운데 남길 것들."""
    if not re.search(r'[(),]', name):
        return []
    parts = (' '.join(x.split()) for x in re.split(r'[(),]', name))
    kept = []
    for part in [p for p in parts if len(p) >= 2 and p not in seen]:
        if _appears(part, user):
            kept.append({'언급': part, '찾은 곳': _IN_USER})
        elif _is_strong(kg, part):
            kept.append({'언급': part, '찾은 곳': _INTERPRETED})
    return kept


# ---------------- 질문 글에 그대로 나온 이름 ----------------
def _direct_names(kg, utterance):
    """질문 글에 그대로 나온 과목명(3글자 이상)·작은 표의 행 이름·학수번호·영문명. 긴 이름 안에 든 짧은 이름은 뺀다."""
    original = str(utterance or '')
    text = flat(original)
    ix = name_index.index(kg)
    hits = _course_names_in(kg, original, text) + _row_names_in(kg, text)
    for m in _CODE_WORD.finditer(text):
        if m.group(0).upper() in ix.printed:
            hits.append((m.start(), m.end(), m.group(0)))
    found = list(dict.fromkeys(name for _, _, name in sorted(_longest(hits))))
    # 'calculus1' → Calculus 1: 영문 낱말 덩이가 한 과목의 영문명과 같으면(띄어쓰기·대소문자·로마숫자는 보지 않음)
    for m in re.finditer(r'[A-Za-zⅠ-Ⅴ][A-Za-z0-9Ⅰ-Ⅴ]*(?:[ \t\-][A-Za-z0-9Ⅰ-Ⅴ]+)*', original):
        k = key(m.group(0))
        if k and len(ix.eng.get(k) or ()) == 1 and m.group(0) not in found:
            found.append(m.group(0))
    return found


def _course_names_in(kg, original, text):
    """(시작, 끝, 과목명)들. '현장실습 4학점'처럼 이름 뒤에 띄어 쓴 수량은 현장실습4로 읽지 않는다."""
    places = letter_places(original)
    hits = []
    for n in kg.courses.values():
        name = flat(n['name'])
        if len(name) < 3:
            continue
        i = text.find(name)
        while i >= 0:
            if not (name[-1].isdigit() and _is_quantity(original, places, text, i + len(name))):
                hits.append((i, i + len(name), n['name']))
            i = text.find(name, i + 1)
    return hits


def _is_quantity(original, places, text, end):
    """숫자로 끝난 일치가 실은 '이름 + 띄어 쓴 수량'인가. places는 text의 글자마다 original에서의 위치.
    숫자 앞이 띄어져 있고 바로 뒤에 숫자·단위가 오면 수량이다('현장실습 4학점'). '공업수학1 학점'과 '현장실습4 들었어'는 이름이다."""
    number_at = places[end - 1]
    return number_at > 0 and original[number_at - 1].isspace() and bool(_UNIT.match(text[end:]))


def _row_names_in(kg, text):
    """(시작, 끝, 행 이름)들."""
    hits = []
    for n in kg.nodes.values():
        rows = n.get('member_rows') or []
        if len(rows) > TABLE_ROWS_MAX:
            continue
        for row in rows:
            label = flat(row.get('label'))
            if len(label) >= 3 and label in text:
                i = text.find(label)
                hits.append((i, i + len(label), row.get('label')))
    return hits


def _longest(hits):
    """더 긴 일치 안에 들어가는 짧은 일치를 뺀다."""
    keep = []
    for hit in sorted(hits, key=lambda h: h[1] - h[0], reverse=True):
        if not any(start <= hit[0] and hit[1] <= end for start, end, _ in keep):
            keep.append(hit)
    return keep


# ---------------- 고르기 결과에 잇기 ----------------
@dataclass
class _Links:
    """이은 결과. 고르기 결과에 남길 기록들."""

    linked: list = field(default_factory=list)  # 이름마다 한 줄
    candidates: list = field(default_factory=list)  # 한 이름이 여러 과목에 이어진 것
    unresolved: list = field(default_factory=list)  # 자료에서 찾지 못한 이름
    broad: list = field(default_factory=list)  # 맞는 과목이 너무 많아 잇지 않은 이름


def link_names(kg, sel, utterance, own=()):
    """고르기의 언급과 질문 글에 그대로 나온 이름을 자료에 잇는다. own은 이수 내역에 있는 과목명.
    sel에 남기는 것: courses(과목), nodes(표), linked_names(이은 기록), name_candidates(같은 이름 후보), unresolved_mentions(찾지 못한 이름)."""
    if sel.get('route') not in ROUTES:
        return []
    sel.setdefault('courses', [])
    sel.setdefault('nodes', [])
    mentioned = [(m['언급'], m.get('찾은 곳', '고르기 언급')) for m in sel.get('mentions') or []]
    # 질문 글에서 직접 찾은 이름은 언급이 이미 덮은 것을 뺀다('인공지능개론'을 언급했으면 그 안의 '인공지능'은 잇지 않음)
    covered = [key(text) for text, _ in mentioned]
    names = mentioned + [(t, '질문 글') for t in _direct_names(kg, utterance) if not any(key(t) in c for c in covered)]
    results = [resolve_name(kg, text) for text, _ in names]
    _keep_transcript_names(kg, names, results, own)
    _drop_quantities(kg, names, results, str(utterance or ''))
    _narrow_parts(names, results, utterance)
    links = _Links()
    for i, (text, where) in enumerate(names):
        after = (*names[i + 1], results[i + 1]) if i + 1 < len(names) else None
        links.linked.append(_link(kg, sel, links, text, where, results[i], after))
    for column, rows in (
        ('linked_names', links.linked),
        ('name_candidates', links.candidates),
        ('unresolved_mentions', links.unresolved),
        ('broad_mentions', links.broad),
    ):
        if rows:
            sel[column] = rows
    return links.linked


def _keep_transcript_names(kg, names, results, own):
    """이수 내역에 있는 과목명은 편성표의 한 글자 다른 과목으로 잇지 않는다(경영학원론을 경제학원론으로)."""
    mine = {key(x) for x in own}
    for i, (text, _) in enumerate(names):
        if key(text) not in mine:
            continue
        hit = results[i]
        if hit['방식'] == '한 글자 다른 과목명' or (
            hit['종류'] is None and any(one_hangul_apart(text, name) for name in name_index.index(kg).key)
        ):
            results[i] = _found('항목', [], '이수 내역의 과목명 그대로(편성표에 없음)')


def _drop_quantities(kg, names, results, original):
    """언급 '현장실습 4'가 현장실습4에 이어졌는데 질문 글은 '현장실습 4학점'이면 숫자를 떼고 다시 잇는다."""
    for i, (text, _) in enumerate(names):
        m = re.match(r'^(.*\S)\s+([0-9]+)$', text)
        if not m or results[i]['종류'] != '과목' or results[i]['방식'] not in ('과목명', '정규화 과목명'):
            continue
        at = original.find(text)
        if at >= 0 and _UNIT.match(flat(original[at + len(text) :])):
            again = resolve_name(kg, m.group(1))
            results[i] = dict(again, 방식='%s(뒤 숫자 %s는 수량 — 이름만 이음)' % (again['방식'], m.group(2)))


def _narrow_parts(names, results, utterance):
    """과목명의 일부로 이은 것을 다시 본다. 질문 글에서 다른 낱말 안의 글자였으면 잇지 않고,
    후보가 여럿인데 바로 뒤 언급이 그 말의 해석이면('디지털사회' 뒤의 '인공지능과디지털사회') 그 후보로 좁힌다."""
    for i, (text, _) in enumerate(names):
        hit = results[i]
        if hit['종류'] != '과목' or not hit['방식'].startswith('과목명 일부'):
            continue
        word = re.sub(r'\s+[0-9]+$', '', text) if '수량' in hit['방식'] else text
        if not _standalone(word, utterance):
            how = '%s(질문 글에서 다른 낱말 안의 글자 — 잇지 않음)' % hit['방식']
            results[i] = _found(None, hit['대상'], how)
            continue
        if len(hit['대상']) < 2 or i + 1 >= len(names):
            continue
        (next_text, next_where), following = names[i + 1], results[i + 1]
        both = [c for c in hit['대상'] if c in following['대상']]
        interpreted = next_where.startswith('고르기 해석') and following['종류'] == '과목'
        if interpreted and following['방식'] in STRONG and both and len(both) < len(hit['대상']):
            how = '%s(바로 뒤 고르기 해석 %s로 좁힘)' % (hit['방식'], next_text)
            results[i] = _found('과목', both, how)


def _standalone(mention, utterance):
    """질문 글에서 언급(조사 뗀 꼴 포함)이 낱말로 서 있는가: 앞이 글자가 아니고, 뒤가 글자가 아니거나 조사.
    질문 글에 그대로 없으면(앞 턴의 말이나 고르기의 해석) 가리지 않는다(True)."""
    text = ' '.join(str(utterance or '').split())
    found = False
    for f in forms(mention):
        i = text.find(f)
        while i >= 0:
            found = True
            before = text[i - 1] if i else ' '
            if not _HANGUL.match(before) and _word_ends(text[i + len(f) :]):
                return True
            i = text.find(f, i + 1)
    return not found


def _word_ends(rest):
    """낱말 바로 뒤의 글이 글자로 이어지지 않는가(조사만 붙은 것은 끝난 것으로 본다)."""
    if not rest or not _HANGUL.match(rest[0]):
        return True
    return any(rest.startswith(p) and (len(rest) == len(p) or not _HANGUL.match(rest[len(p)])) for p in PARTICLES)


def _link(kg, sel, links, text, where, hit, after):
    """이름 하나의 결과를 고르기 결과에 더하고 기록 한 줄을 돌려준다. after는 바로 뒤 이름의 (이름, 찾은 곳, 결과)."""
    record = {'원문 이름': text, '찾은 곳': where, '연결 방식': hit['방식'], '더한 것': []}
    members = hit.get('소속 과목') if hit['종류'] == '항목' else None
    if members:  # 영역·묶음 이름이면 딸린 과목을 근거에
        record['더한 것'] = ['과목 ' + c for c in members]
        record['연결 방식'] = '항목 이름(소속 과목 %d개를 함께 이음)' % len(members)
        _add_new(sel['courses'], members)
    elif hit['종류'] == '과목':
        record['더한 것'] = ['과목 ' + c for c in hit['대상']]
        _add_new(sel['courses'], hit['대상'])
        if len(hit['대상']) > 1:
            courses = [kg.courses[c] for c in hit['대상']]
            shown = ['%s (%s)' % (n['name'], n['attrs']['code']) for n in courses]
            links.candidates.append({'언급': text, '후보': shown})
    elif hit['종류'] == '표':
        tables = [nid for nid, _ in hit['대상']]
        record['더한 것'] = [kg.name(nid) for nid in tables]
        _add_new(sel['nodes'], tables)
    elif hit['종류'] == '항목':
        pass  # 항목은 고르기가 직접 고른다 — 더하지 않고, 찾지 못한 이름으로도 알리지 않는다
    elif hit['대상']:
        links.broad.append({'언급': text, '후보 수': len(hit['대상'])})
    else:
        _note_unresolved(sel, links, record, after)
    return record


def _add_new(target, items):
    for x in items:
        if x not in target:
            target.append(x)


def _note_unresolved(sel, links, record, after):
    """찾지 못한 이름을 적는다. 바로 뒤 언급이 그 말의 해석이거나(고르기는 줄임말 바로 뒤에 뜻하는 과목명을 적는다) 숫자 비교에 이미 쓴 말이면 적지 않는다."""
    text, where = record['원문 이름'], record['찾은 곳']
    if after and after[1].startswith('고르기 해석') and after[2]['종류'] == '과목':
        record['연결 방식'] = '원문 표기(바로 뒤 언급 %s로 해석됨)' % after[0]
    elif any(
        row.get('요건') and ''.join(str(row.get('숫자 원문') or '').split()) == ''.join(text.split())
        for row in sel.get('number_links') or []
    ):
        record['연결 방식'] = '숫자 비교에 이미 이음'
    elif where != '질문 글':
        links.unresolved.append({'언급': text, '찾은 곳': where})
