"""그래프의 과목·표 행·항목 이름으로 만든 색인과, 이름을 견주는 규칙들.

학생이 말한 이름을 자료의 이름과 견줄 때 쓴다(name_linking이 주로 쓰고, 줄인 이름 찾기는 rules·graduation에서도 부른다).
이름·별칭·값은 모두 그래프와 줄임말 파일(course_mentions.abbreviations)에서만 온다. 여기에 과목 이름을 적지 않는다."""

import re

from .course_mentions import PARTICLES, abbreviations

_QUOTES = '『』「」“”‘’"\'·'
TABLE_ROWS_MAX = (
    6  # 행 이름으로 잇는 표의 최대 행 수. 수십 행짜리 큰 표의 흔한 행 이름(졸업학점·3학년 1학기)으로는 잇지 않는다
)
_ROMAN = str.maketrans({'Ⅰ': '1', 'Ⅱ': '2', 'Ⅲ': '3', 'Ⅳ': '4', 'Ⅴ': '5'})
# 과목의 분류 칸으로 잇지 않는 칸: 이름 칸, 영역(영역은 항목 이름으로 잇는다), 개설 학과(값이 기관 이름이다)
VALUE_SKIP = ('name_printed', 'english', 'area', 'related_department')


# ---------------- 이름을 견줄 꼴로 ----------------
def flat(text):
    """빈칸과 따옴표를 뗀 글."""
    out = ''.join(str(text or '').split())
    for quote in _QUOTES:
        out = out.replace(quote, '')
    return out


def letter_places(text):
    """flat이 남기는 글자마다 원래 글에서의 위치."""
    return [i for i, ch in enumerate(text) if not ch.isspace() and ch not in _QUOTES]


def key(text):
    """이름을 견줄 꼴: 빈칸·따옴표·기호를 빼고 로마숫자를 아라비아 숫자로, 영문은 소문자로(대학영어Ⅰ = 대학영어 1 = 대학영어1)."""
    return re.sub(r'[\W_]+', '', flat(text).translate(_ROMAN)).lower()


def forms(text):
    """언급 그대로와, 끝의 조사를 뗀 꼴(자료구조를 → 자료구조)."""
    whole = ' '.join(str(text or '').split())
    bare = [whole[: -len(p)] for p in PARTICLES if whole.endswith(p) and len(whole) > len(p) + 1]
    return list(dict.fromkeys([whole] + bare))


# ---------------- 색인 ----------------
class Index:
    """그래프에서 만든 이름 색인. 그래프 파일 하나에 한 번 만든다(index).

    name·key·eng·alias  과목 이름, 견줄 꼴의 이름, 영문명, 줄임말 → 과목
    rows·concept        작은 표의 행 이름 → (항목, 행 이름), 항목 이름 → 항목
    members             영역·과목 묶음 → 그에 딸린 과목
    values              과목의 분류 칸 값('이룸' 등) → 칸 이름 → 과목
    printed             인쇄 학수번호 → 과목(원문이 한 번호를 두 과목에 인쇄한 곳은 둘 다 — 하나를 고르지 않는다)
    course_keys         (과목, 견줄 꼴의 이름) 차례대로
    departments         과목의 개설 학과 이름
    plain·words         과목 밖의 원문 글, 거기 쓰인 한글 낱말
    near                두 글자로 줄여 부를 만한 과목"""

    def __init__(self, kg):
        self.name, self.key, self.eng, self.alias, self.rows, self.concept = {}, {}, {}, {}, {}, {}
        self.course_keys = [(c, key(kg.courses[c]['name'])) for c in sorted(kg.courses)]
        self._read_course_names(kg)
        self._read_words(kg)
        self._read_rows_and_concepts(kg)
        self._read_members(kg)
        self._read_course_values(kg)

    def _read_course_names(self, kg):
        """과목 이름·영문명·인쇄 학수번호와 줄임말."""
        self.printed = {}
        for code, n in kg.courses.items():
            self.name.setdefault(n['name'], []).append(code)
            for name in (n['name'], n['attrs'].get('name_printed')):
                if name:
                    self.key.setdefault(key(name), set()).add(code)
            if n['attrs'].get('english'):
                self.eng.setdefault(key(n['attrs']['english']), set()).add(code)
            self.printed.setdefault(str(n['attrs']['code']).upper(), []).append(code)
        for form, pairs in abbreviations().items():  # 줄임말 파일의 (학수번호, 과목명)이 그래프와 같을 때만
            codes = [c for c, name in pairs if c in kg.courses and kg.courses[c]['name'] == name]
            if codes:
                self.alias.setdefault(key(form), set()).update(codes)
        self.near = {code for code, n in kg.courses.items() if _often_shortened(n['attrs'])}

    def _read_words(self, kg):
        """과목 밖의 원문 글과 학과 이름 — 그런 말은 줄인 과목 이름으로 읽지 않으려고."""
        self.plain = ' '.join(
            str(x) for n in kg.nodes.values() if n.get('kind') != '과목' for x in (n.get('name'), n.get('attrs'))
        )
        self.words = {key(w) for w in re.findall(r'[가-힣]+', self.plain)}
        printed = [n['attrs'].get('related_department') for n in kg.courses.values()]
        self.departments = {
            key(part)
            for v in printed
            if isinstance(v, str)
            for part in [v, *re.split(r'[,·/\s]+', v)]
            if len(key(part)) >= 2
        }

    def _read_rows_and_concepts(self, kg):
        """작은 표의 행 이름과 항목 이름."""
        for nid, n in kg.nodes.items():
            rows = n.get('member_rows') or []
            if len(rows) > TABLE_ROWS_MAX:
                continue
            for row in rows:
                if len(flat(row.get('label'))) >= 3:
                    self.rows.setdefault(key(row['label']), []).append((nid, row['label']))
        for n in kg.concepts:
            self.concept.setdefault(key(n['name']), n['id'])

    def _read_members(self, kg):
        """영역(과목 —속함→ 영역)과 과목 묶음(묶음 —포함→ 과목)에 딸린 과목."""
        self.members = {}
        for n in kg.concepts:
            into = [e['src_node'] for e in kg.inn[n['id']] if e['type'] == '속함']
            out = [e['dst_node'] for e in kg.out[n['id']] if e['type'] == '포함']
            courses = [x for x in into + out if kg.nodes[x]['kind'] == '과목']
            codes = list(dict.fromkeys(x[2:] for x in courses))  # 과목의 노드 ID는 'C.' + 과목 키
            if codes:
                self.members[n['id']] = codes

    def _read_course_values(self, kg):
        """과목의 분류 칸 값. 이름·번호 칸과 숫자뿐인 값('1,2')은 뺀다."""
        self.values = {}
        for code, n in kg.courses.items():
            for column, v in n['attrs'].items():
                skipped = column in VALUE_SKIP or column.endswith('_note') or column.startswith('code')
                if skipped or not isinstance(v, str):
                    continue
                k = key(v)
                if len(k) >= 2 and not k.isdigit():
                    self.values.setdefault(k, {}).setdefault(column, []).append(code)


def _often_shortened(attrs):
    """두 글자로 줄여 부를 만한 과목인가: 전공, 기초교양, 컴퓨터공학과가 관련 학과인 과목. '한도'를 균형교양 '한반도의평화와통일'로 잇지 않으려는 것."""
    department = attrs.get('related_department')
    return (
        attrs.get('part') == '전공'
        or attrs.get('classification') == '기초교양'
        or (department and '컴퓨터공' in str(department))
    )


_INDEX = {}


def index(kg):
    """그 그래프의 이름 색인(처음 부를 때 만든다)."""
    if kg.sha256 not in _INDEX:
        _INDEX[kg.sha256] = Index(kg)
    return _INDEX[kg.sha256]


# ---------------- 한 글자 다른 이름 ----------------
def one_hangul_apart(a, b):
    """견줄 꼴이 5자 이상으로 길이가 같고 한글 한 글자만 다른가('데이터베이스개론'과 '데이타베이스개론')."""
    a, b = key(a), key(b)
    if not a or not b or len(a) != len(b) or len(a) < 5 or a == b:
        return False
    diff = [(x, y) for x, y in zip(a, b) if x != y]
    return len(diff) == 1 and all('\uac00' <= ch <= '\ud7a3' for ch in diff[0])


# 과목 이름에서 뜻이 같은 한 글자: (서로 바꿔 쓰는 글자들, 바로 앞, 바로 뒤)
_SAME_SENSE = (('의과와및', '', ''), ('개원이총', '', '론'), ('학업', '공', ''), ('습험', '실', ''))


def sounds_alike(a, b):
    """한 글자만 다른 두 이름의 그 글자가 낱자를 하나라도 나누거나 뜻이 같은 글자인가.
    잘못 친 글자나 표기 차이(터·타, 팅·틸)는 낱자를 나눈다. '중국어회화'와 '한국어회화'처럼 다른 말은 나누지 않는다.
    후보가 하나인지는 이 조건을 보기 전에 센다."""
    p, q = key(a), key(b)
    i = next(j for j, (u, v) in enumerate(zip(p, q)) if u != v)
    if any(_same_sense(p, i, q[i], *rule) for rule in _SAME_SENSE):
        return True  # '공학수학1'(공업수학1)·'대학생활과설계'(대학생활의설계)
    return bool(_jamo(p[i]) & _jamo(q[i]))


def _same_sense(name, i, other, same, left, right):
    """name의 i번째 글자와 other가 그 자리에서 서로 바꿔 쓰는 글자인가. 앞뒤 글자를 정하지 않은 규칙은 이름 가운데에서만 본다."""
    return (
        name[i] in same
        and other in same
        and (not left or name[i - 1 : i] == left)
        and (not right or name[i + 1 : i + 2] == right)
        and (left or right or 0 < i < len(name) - 1)
    )


def _jamo(ch):
    """한글 한 글자의 첫·가운데·끝 낱자."""
    n = ord(ch) - 0xAC00
    first, mid, last = n // 588, n % 588 // 28, n % 28
    return {
        'ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ'[first],
        'ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ'[mid],
        ' ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ'[last],
    } - {' '}


# ---------------- 영역을 부르는 말, 줄인 이름 ----------------
_SIDE = re.compile(r'\s*(?:쪽|영역|분야|파트)$')


def area_side(kg, text):
    """'자연과학 쪽'·'인문예술쪽'처럼 '쪽·영역'을 붙인 말이 가리키는 영역 하나의 항목 ID(없으면 None).
    뗀 말이 영역 이름이거나 그 이름 첫 낱말의 앞부분일 때다. 이름이 비슷한 과목으로 잇지 않으려고 과목명 일부보다 먼저 본다."""
    stem = key(_SIDE.sub('', str(text or '')))
    if len(stem) < 2 or stem == key(text):
        return None
    areas = {i: n['name'] for i, n in kg.nodes.items() if n['kind'] == '영역'}
    hit = [i for i, a in areas.items() if key(a) == stem]
    if not hit:  # 첫 낱말 전체('졸업 잔여학점'의 '졸업')는 앞부분으로 보지 않는다
        first = {i: key(a.split()[0]) for i, a in areas.items()}
        hit = [i for i, word in first.items() if word.startswith(stem) and word != stem]
    return hit[0] if len(hit) == 1 else None


def pieces(short, name):
    """short가 name의 이어진 토막들을 앞에서부터 차례로 붙인 꼴이면 가장 적은 토막 수, 아니면 None('컴비전' → 컴퓨터비전은 2).
    첫 토막은 이름의 맨 앞이고, 토막 사이는 한 글자 이상 떨어져 있다."""
    if len(short) < 2 or len(short) >= len(name) or name[0] != short[0]:
        return None
    memo = {}

    def fewest(i, j):
        """short의 i번째부터를 name의 j번째 뒤에서 붙일 때 가장 적은 토막 수."""
        if i == len(short):
            return 0
        if (i, j) in memo:
            return memo[(i, j)]
        best = None
        for start in [0] if not i else range(j, len(name)):
            n = 0
            while i + n < len(short) and start + n < len(name) and name[start + n] == short[i + n]:
                n += 1
                rest = fewest(i + n, start + n + 1)
                if rest is not None and (best is None or rest + 1 < best):
                    best = rest + 1
        memo[(i, j)] = best
        return best

    return fewest(0, 0)


def shortened(ix, k):
    """줄인 이름('대생설') → 과목 목록. 토막 수가 가장 적은 과목이 하나(또는 번호만 다른 한 묶음)일 때만 돌려준다.
    학과 이름을 줄인 말('컴공')과 학과·구분을 부르는 말('소프트웨어학과', '비교과')은 과목으로 읽지 않는다."""
    if not re.fullmatch(r'[가-힣A-Za-z0-9]{2,12}', k or '') or not re.search(r'[가-힣]', k):
        return []
    if any(pieces(k, d) for d in ix.departments):
        return []
    if re.search(r'(?:과|학부|대학|단과대|계열|학번|전공|교양)$', k):
        return []
    hit = {c: (n, name) for c, name in ix.course_keys for n in [pieces(k, name)] if n}
    if len(k) == 2:
        # 두 글자는 이름이 짧고 줄여 부를 만한 과목일 때만. '이수'처럼 원문에 쓰인 낱말은 줄인 과목 이름이 아니다
        if k in ix.plain or any(len(name) > 10 or c not in ix.near for c, (_, name) in hit.items()):
            return []
    else:
        fewest = min((n for n, _ in hit.values()), default=0)
        hit = {c: v for c, v in hit.items() if v[0] == fewest}
    stems = {re.sub(r'[0-9]+$', '', name) for _, name in hit.values()}
    return sorted(hit) if len(stems) == 1 else []
