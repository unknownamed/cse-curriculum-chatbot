"""학생이 말한 조건(학번·교육과정 연도, 학생 유형, 학년)을 읽는다. 모델을 부르지 않고, 학생 유형의 이름과 연도는 그래프에서만 읽는다.

고르기는 학생이 쓴 구절을 그대로 옮기기만 하고 값은 여기서 정한다. 그래서 '25학번'을 옮겨 놓고 2026이라고 적는 어긋남이 생기지 않는다.
  year_from_quote         옮긴 구절에서 연도 하나를 읽는다
  cohort                  입학연도 → 그래프의 학번 유형(자료 연도 학번, 이전 학번)
  unsupported_conditions  고르기의 질문 풀이에 학생이 말하지 않은 조건이 들어갔는지 찾는다(strip_conditions가 지운다)
학점 숫자는 said_numbers가 맡는다."""

import re

from ..knowledge.year_ranges import bounds, mentions
from . import said_numbers

# 다른 파일이 student_conditions의 이름으로 부르는 것
_AREA_LABEL, need_of = said_numbers._AREA_LABEL, said_numbers.need_of


def flat(text):
    """줄바꿈과 겹친 빈칸을 한 칸으로."""
    return ' '.join(str(text or '').split())


# ---------------- 연도 ----------------
_BARE_YEAR = re.compile(
    r"(?<![0-9A-Za-z.~\-])[’']?([0-9]{4}|[0-9]{2})(?![0-9.~\-])(?!년?(?:학년|학기|학점|교육과정|졸업|과목|영역|시간|월|일|회|번|점|주|명|개|대|%))"
)


def _full_year(token):
    """'25' → 2025, '2025' → 2025."""
    return int(token if len(token) == 4 else '20' + token)


def json_key(tokens):
    """연도 글자들('24', '2026') → 견줄 때 쓰는 연도 묶음 (2024, 2026)."""
    return tuple(_full_year(x) for x in tokens)


def bare_admission(turn):
    """'학번 잘못 썼어. 2013이야'처럼 학번 말과 연도가 떨어진 글: 학번·입학 말이 있고, 붙여 쓴 학번은 없고, 연도로 읽을 숫자가 하나뿐이면 그 숫자."""
    if not re.search(r'학번|(?<![편재])입학', turn) or any(True for _ in mentions(turn, 'admission_year')):
        return None
    years = {t for t in _BARE_YEAR.findall(turn) if bounds(_full_year(t)) and (len(t) == 2 or t[:2] in ('19', '20'))}
    return years.pop() if len(years) == 1 else None


def year_from_quote(axis, quote, turns):
    """옮긴 구절에서 그 축(admission_year·curriculum_year)의 연도를 읽는다 → (연도 또는 [시작, 끝], 이유). 못 정하면 (None, 이유)."""
    quote = flat(quote)
    if not quote:
        return None, '인용 없음'
    turns = [t for t in map(flat, turns) if quote in t]  # 학생이 정말 쓴 구절일 때만
    found = {json_key(tokens) for t in turns for words, tokens in mentions(t, axis) if words in quote}
    if not found and axis == 'admission_year':
        found = {json_key([year]) for year in map(bare_admission, turns) if year and year in quote}
    if not turns:
        return None, '사용자 글에 없는 인용'
    if not found:
        return None, '인용에 그 축의 연도가 없음'
    if len(found) > 1:
        return None, '연도가 둘 이상'
    years = found.pop()
    value = years[0] if len(years) == 1 else list(years)
    return (value, '인용에서 읽음') if bounds(value) else (None, '연도 범위 밖')


def cohort(kg, year):
    """입학연도 → 그래프의 학번 유형 ID. 자료 연도도 이전 학번도 아니면(아직 없는 학번) None."""
    if type(year) is not int:
        return None
    current, prior = kg.by_role('current_students'), kg.by_role('prior_students')
    if current and kg.nodes[current]['attrs'].get('admission_year') == year:
        return current
    before = kg.nodes[prior]['attrs'].get('admission_before') if prior else None
    return prior if before is not None and year < before else None


def cohort_ids(kg):
    """그래프에 있는 학번 유형 ID들."""
    return [x for x in (kg.by_role('current_students'), kg.by_role('prior_students')) if x]


# ---------------- 학생 유형·학년 ----------------
def value_supported(kg, node_id, texts):
    """그래프 항목(계열·학생 유형 등)의 이름이나 별칭이 학생 글에 있는가. 끝 한 글자를 뗀 꼴(이공계열 ← 이공계, 전과생 ← 전과)과
    묶음 이름의 조각('인문·사회·경영·예체능계열' ← 인문)도 받는다. 그래프 항목이 아니면 판단하지 않는다(True)."""
    node = kg.nodes.get(node_id)
    if not node:
        return True
    name = node['name']
    words = [name] + list(node['attrs'].get('aliases') or [])
    if len(name) > 2:
        words.append(name[:-1])
    words += [
        part for part in re.split(r'[·/()\s]+', name) if len(part) >= 2 and part not in ('해당', '없음', '관련', '학과')
    ]
    said = ' '.join(flat(t) for t in texts if t)
    return any(w and flat(w) in said for w in words)


_GRADE_AFTER = r'(?![0-9]|학기|학점|년|과목|개|시간|명|회|번|쪽|주|%)'


def said_grades(texts):
    """학생 글에 나온 학년 '1'~'4'의 집합. 'N학년'·'N,M학년'·'N~M학년', 학년-학기 줄임 'N-M', '학년이 2.3.4'·'개설학년 N'을 읽는다('2004학년도'의 4는 아님)."""
    text = '|'.join(''.join(str(t).split()) for t in texts if t)
    grades = set()
    for m in re.finditer(r'(?<![0-9])((?:[1-4](?:[,·~∼\-/]|및|와|과|또는)?)+)학년(?!도)', text):
        said, digits = m.group(1), re.findall(r'[1-4]', m.group(1))
        if re.search(r'[~∼\-]', said) and len(digits) == 2:
            grades |= {str(x) for x in range(int(digits[0]), int(digits[-1]) + 1)}
        else:
            grades |= set(digits)
    grades |= set(re.findall(r'(?<![0-9])([1-4])-[12](?![0-9])', text))
    # '학년이 2.3.4'(점·쉼표 목록)는 셋 다, '학년 칸이 정확히 4'처럼 사이 글자 6자까지
    for m in re.finditer(r'학년(?!도)[^0-9|]{0,6}?(?<![0-9])([1-4](?:[.,·][1-4])*)' + _GRADE_AFTER, text):
        grades |= set(re.findall(r'[1-4]', m.group(1)))
    return grades


# ---------------- 질문 풀이에 끼어든 조건 ----------------
def unsupported_conditions(kg, text, turns, own_year=None):
    """고르기의 질문 풀이(text)에 들어간 학생 유형·학번·학년 가운데 학생이 말하지 않은 것. 자료 연도 학번은 기본 전제라 셈하지 않는다.
    own_year(이수 내역의 학번)가 있으면 그 학번은 학생이 말한 것으로 치고, 자료 연도와 다르면 자료 연도 학번도 학생 글에 있는지 본다
    (성적표가 2021학번인데 풀이는 '2026학번 학생에게'라고 적는 일이 있다)."""
    if own_year:
        turns = list(turns) + ['%d학번' % own_year]
    text = flat(text)
    said = ' '.join(flat(t) for t in turns)
    out = _unsaid_types(kg, text, said) + _unsaid_years(kg, text, turns, own_year)
    grades = said_grades(turns)
    for grade in re.findall(r'(?<![0-9])[1-4]학년(?!도)', text):  # '2004학년도' 속의 '4학년'은 학년이 아님
        if grade not in said and grade[0] not in grades:
            out.append(grade)
    return list(dict.fromkeys(out))


def _unsaid_types(kg, text, said):
    """질문 풀이에만 있는 학생 유형 이름."""
    out = []
    current = kg.by_role('current_students')
    for node in kg.concepts:
        if node['kind'] != '학생 유형' or node['id'] == current:
            continue
        words = [node['name']] + list(node['attrs'].get('aliases') or [])
        # 학생 글은 끝 한 글자를 뗀 꼴도 인정(이공계열 ← 이공계, 전과생 ← 전과)
        stems = [node['name'][:-1]] if len(node['name']) > 2 else []
        if any(w and w in text for w in words) and not any(w and w in said for w in words + stems):
            out.append(node['name'])
    return out


def _unsaid_years(kg, text, turns, own_year):
    """질문 풀이에만 있는 학번 말('2024학번')."""
    current = kg.by_role('current_students')
    current_year = kg.nodes[current]['attrs'].get('admission_year') if current else None
    said = set()
    for turn in map(flat, turns):
        said |= {json_key(tokens) for _words, tokens in mentions(turn, 'admission_year')}
        bare = bare_admission(turn)
        if bare:
            said.add(json_key([bare]))
    current_is_given = not own_year or own_year == current_year
    return [
        words
        for words, tokens in mentions(text, 'admission_year')
        if json_key(tokens) not in said and not (current_is_given and json_key(tokens) == (current_year,))
    ]


_TAIL = r'(?:인|이자|이며|이고|으로서|로서|이)?(?:\s*(?:및|,|·)|\s*(?:와|과)(?=\s))?\s*'


def strip_conditions(text, words):
    """질문 풀이에서 학생이 말하지 않은 조건과 바로 뒤의 이음말('인'·'이자'·'및')만 지운다. 지시어를 푼 말(그것 = 고급자료구조)은 남긴다.
    다 지운 뒤에도 그 말이 남으면 None(풀이를 쓰지 않음)."""
    text = str(text or '')
    patterns = [_word_pattern(w) for w in sorted(words, key=len, reverse=True)]
    for word, pattern in zip(sorted(words, key=len, reverse=True), patterns):
        # '2024학번에게 적용되는 …'은 조사까지 지워 '적용되는 …'으로 시작하게
        text = re.sub(r'^\s*' + re.escape(word) + r'(?:에게는|에게|에서|의|은|는|가)\s+(?=\S)', '', text)
        text = re.sub(pattern + _TAIL, '', text)
    text = re.sub(r'^\s*의\s+(?=\S)', '', text)  # '2024학번의 경과조치 …'에서 학번만 지우고 남은 '의'
    text = re.sub(r'[,·]\s*\)', ')', text)  # 괄호 안의 말만 지워 남은 쉼표와 빈 괄호
    text = re.sub(r'\(\s*[,·]\s*', '(', text)
    text = re.sub(r'\s*\(\s*\)', '', text)
    text = re.sub(r'\s{2,}', ' ', text).strip()
    if not text or any(re.search(p, text) for p in patterns):
        return None
    return text


def _word_pattern(word):
    """그 말만 가리키는 정규식('4학년'이 '2004학년도'나 '14학년'에 걸리지 않게)."""
    before = r'(?<![0-9])' if word[:1].isdigit() else ''
    after = '(?!도)' if word.endswith('학년') else ''
    return before + re.escape(word) + after
