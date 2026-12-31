"""학생의 말 토막에서 과목 이름을 끝까지 알아듣는다('운영체제랑 알고리즘은' → [운영체제, 알고리즘]). 모델을 부르지 않는다.

알아듣지 못한 말이 하나라도 남으면 None을 돌려준다 — 일부만 셈해 틀린 값을 내지 않으려는 것이다.
이름은 그래프의 과목명과 확인된 줄임말에서만 읽고, 하나의 과목에만 맞을 때만 받는다.
said_courses, current_year_request, courses_beyond_transcript가 쓴다."""

import re

from .course_mentions import abbreviations
from .short_names import more_suggestions

# 과목 이름 뒤에 붙는 조사·어미
_JOIN = r'(?:이랑|랑|하고|이고|이며|와|과|은|는|이|가|을|를|도|만|까지|에서는|에서|으로|로|의|요|이요|인데|이야|야|예요|이에요|입니다|이랑은|정도)'
# 이수했다는 말. 가정('들었으면')·묻는 말('들었나')·부정은 넣지 않는다
_DID = re.compile(
    r'(?:(?<![만힘])들었(?!었?나요?(?![가-힣])|어야|어도|더라면|다\s*생각|다고\s*(?:치|하면|해도|생각|나와|나오|되|돼|했|뜨|떠)|던|나(?![가-힣])|니(?![가-힣])|냐|는지|을|으면|다면|다\s*(?:치|쳐|가정|하면)|던)|이수했(?!나요?(?![가-힣])|어야|어도|더라면|다\s*생각|다고\s*(?:치|하면|해도|생각|나와|나오|되|돼|했|뜨|떠)|던|냐|는지|을|으면|다면|다\s*(?:치|쳐|가정|하면))|수강했(?!나요?(?![가-힣])|어야|어도|더라면|다\s*생각|다고\s*(?:치|하면|해도|생각|나와|나오|되|돼|했|뜨|떠)|던|냐|는지|을|으면|다면|다\s*(?:치|쳐|가정|하면))|끝냈(?!나|냐|는지|을|으면|다면)|들음(?!\s*(?:되|돼|된|안|끝))|이수함|수강함|(?:이수|수강)\s*완료(?!\s*(?:예정|못|안|하면|할|하려|하고\s*나면|되면|시))|(?<![가-힣])했(?=는데|어|습니다|고|음|거든|네요|지만)|(?:들은|이수한|수강한)\s*(?:게|거|것|과목)(?:이|가|도)?\s*(?:있(?=는데|어요|습니다|음|거든|지만|고)|누락|빠졌|빠져|안\s*(?:떠|뜨|떴|보|나오|나와|올라)))[가-힣]*'
)
# 과목 이름 사이에 와도 뜻이 달라지지 않는 말
_FILL_WORDS = r'(?:(?:빠뜨렸|깜빡했|빼먹었)(?:네요|어요|는데|네|어)|(?:20)?\d\d\s*학번|복학생|재학생|(?:(?:여름|겨울)\s*)?방학\s*(?:때|에|동안)|(?:성적표|성적|이수\s*내역|내역|여기|목록|거기)(?:에는|에|엔|에선|에서)?\s*(?:아직\s*)?(?:없는데|없지만|없어도|없|안\s*(?:나와\s*있|나오|나왔|떴|뜨|보이|올라왔|올라갔|찍혔|적혔|들어갔)(?:는데|지만)|빠졌는데|빠져\s*있는데|누락됐는데|누락되었는데|누락돼\s*있는데|안\s*(?:떠|뜨)\s*있는데)|분명(?:히)?|확실히|틀림없이|진짜(?:로)?|사실|실은|추가로|따로|더|지금까지|여태까지|여태|현재까지|현재|지금|이미|벌써|일단|우선|그리고|또|및|그럼|근데|아|음|어|네|응|ㅇㅇ|저는|저도|저|제가|나는|나도|난|나|내가|전|다|모두|전부|각각|이렇게|요렇게|이거|총|딱|만|과목|수업|강의|안녕하세요|안녕|이번에|작년에|재작년에|저번에|(?:지난|저번|이번)\s*학기(?:에|까지)?|[1-4]\s*학년\s*(?:때|에|까지)?|[12]\s*학기\s*(?:때|에|까지)?|(?:하나|둘|셋|넷|한|두|세|네|다섯|[1-9])\s*(?:개|과목)?|(?:20)?26\s*학번|컴공|컴퓨터공학과|신입생|전공\s*필수|전공\s*선택|전공|전필|전선|교양|균형\s*교양|균교|균형|기초\s*교양|기교|기초|확대\s*교양|확교|확대|중에|중|에서|영역|쪽|인데|이고|이에요|이야|예요|입니다|이요|요)'
_FILL = re.compile(r'(?:한|두|세|\d+)\s*(?:번|회)(?:씩|이나|은)?|' + _FILL_WORDS)
# 과목 이름 바로 뒤에 와야 하는 꼴
_AFTER_NAME = re.compile(r'(?:%s)*(?:%s)?(?![가-힣A-Za-z0-9])' % (_JOIN, _DID.pattern))
_JOINS = re.compile(r'(?:%s)*(?![가-힣A-Za-z0-9])' % _JOIN)
_FILLER = re.compile(r'(?:%s)(?:%s)*(?![가-힣A-Za-z0-9])' % (_FILL.pattern, _JOIN))
_LAST_JOIN = re.compile(r'(?:%s)$' % _JOIN)


def _flat(text):
    """빈칸을 뗀 글."""
    return re.sub(r'\s+', '', str(text))


def fact(node, *labels):
    """과목의 사실 가운데 그 이름의 첫 값. 앞에 적은 이름을 먼저 찾는다."""
    for label in labels:
        for f in node.get('facts') or []:
            if f.get('label') == label:
                return f['value']
    return None


def kind(node):
    """과목의 이수구분('전공필수' 등)."""
    return fact(node, '이수구분', '구분')


def index(kg):
    """(부르는 말 → 과목명, 과목명 → 그래프의 과목). 한 과목에만 맞는 말만 담고, 처음 한 번만 만든다."""
    if not hasattr(kg, '_said_index'):
        names = {}
        _add_full_names(kg, names)
        _add_abbreviations(kg, names)
        _add_single_course_areas(kg, names)
        _add_database_names(kg, names)
        for name in list(names):
            names.setdefault(name.replace('데이타', '데이터'), names[name])
        only = {called: next(iter(courses)) for called, courses in names.items() if len(courses) == 1}
        kg._said_index = only, {n['name']: n for n in kg.courses.values()}
    return kg._said_index


def _add_full_names(kg, names):
    """과목명과, '대학영어1'처럼 숫자로 적은 이름, 괄호를 뗀 이름."""
    for n in kg.courses.values():
        full = _flat(n['name']).lower()
        with_digits = full.replace('ⅰ', '1').replace('ⅱ', '2').replace('ⅲ', '3')
        for called in (full, with_digits, re.sub(r'\([^()]*\)', '', full)):
            names.setdefault(called, set()).add(n['name'])


def _add_abbreviations(kg, names):
    """확인된 줄임말 가운데 이 교육과정의 한 과목만 뜻하는 것."""
    for form, hits in abbreviations().items():
        real = {name for code, name in hits if code in kg.courses and kg.courses[code]['name'] == name}
        if len(real) == 1 and len(form) >= 2 and form.lower() not in names:
            names[form.lower()] = real
            names.setdefault(form.lower().replace('ⅰ', '1').replace('ⅱ', '2'), real)  # '대영1'


def _add_single_course_areas(kg, names):
    """과목이 하나뿐인 기초교양 영역의 이름은 그 과목을 뜻한다('미래설계 들었어' → 대학생활의설계)."""
    areas = {}
    for n in kg.courses.values():
        if kind(n) == '기초교양' and fact(n, '영역'):
            areas.setdefault(_flat(fact(n, '영역')).lower(), set()).add(n['name'])
    for area, courses in areas.items():
        if len(courses) == 1:
            names.setdefault(area, courses)


def _add_database_names(kg, names):
    """'디비'는 데이터베이스 과목."""
    found = [n['name'] for n in kg.courses.values() if '데이타베이스' in n['name']]
    if len(found) == 1:
        for called in ('디비', 'db', '디비개', '디비개론'):
            names.setdefault(called, {found[0]})


def names_in(kg, text):
    """이수를 말한 토막 → 과목 이름들. 알아듣지 못한 말이 있으면 None."""
    names, by_name = index(kg)
    text, out, at = str(text), [], 0
    sizes = sorted({len(called) for called in names}, reverse=True)
    while at < len(text):
        if not re.match(r'[가-힣A-Za-z0-9Ⅰ-Ⅹ]', text[at]):
            at += 1
            continue
        name, end = _called_at(names, sizes, text, at)
        if name:
            if _names_second_part_too(name, text[end:]):
                return None
            joins = _JOINS.match(text[end:])
            at = end + (joins.end() if joins else 0)
        elif filler := _FILLER.match(text[at:]):
            at += filler.end()
            continue
        else:
            word = re.match(r'[가-힣A-Za-z0-9Ⅰ-Ⅹ]+', text[at:]).group(0)
            name = (
                _shortened(kg, by_name, word)
                or _name_ending(by_name, word)
                or _name_start(by_name, word)
                or _basic_initials(kg, word)
                or (_major_first_letters(by_name, word) if out else None)
            )
            if not name:
                return None
            at += len(word)
        if name not in out:
            out.append(name)
    return out


def _called_at(names, sizes, text, at):
    """그 자리에서 시작하는 가장 긴 이름과 끝난 자리. '한국사의 이해'처럼 띄어 쓴 이름도 한 이름으로 본다. 없으면 (None, at)."""
    for size in sizes:
        end, got = at, ''
        while end < len(text) and len(got) < size:
            if not text[end].isspace():
                got += text[end]
            end += 1
        if len(got) == size and got.lower() in names and _AFTER_NAME.match(text[end:]):
            return names[got.lower()], end
    return None, at


def _names_second_part_too(name, after):
    """'대학영어1,2'인가 — 둘째 과목을 말없이 빼지 않으려고 알아듣지 못한 것으로 친다."""
    return bool(
        re.search(r'[1Ⅰ]$', re.sub(r'\([^()]*\)$', '', name))
        and re.match(r'(?:\s*[,·/&]\s*|\s+|(?:이랑|랑|와|과|하고)\s*)[2Ⅱ](?!\d|\s*(?:학|개|과목|년))', after)
    )


def _shortened(kg, by_name, word):
    """규칙으로 찾은 줄임말의 과목명. 그 글자가 여러 과목명에 들어 있으면 None."""
    found = {re.sub(r'\s*\([^()]*\)$', '', x) for v in more_suggestions(word, kg, {}).values() for x in v}
    if len(found) != 1 or next(iter(found)) not in by_name:
        return None
    stem = _LAST_JOIN.sub('', word)
    return next(iter(found)) if sum(stem in _flat(n) for n in by_name) < 2 else None


def _name_ending(by_name, word):
    """'그래픽스' — 이름의 뒷부분으로 한 과목뿐인 말의 과목명. 아니면 None."""
    stem = _LAST_JOIN.sub('', word)
    if len(stem) < 3 or sum(stem in _flat(n) for n in by_name) != 1:
        return None
    return next((n for n in by_name if _flat(n).endswith(stem) and _flat(n) != stem), None)


def _name_start(by_name, word):
    """'인공지능시대의파이썬' — 이름의 앞부분(여섯 글자 이상)으로 한 과목뿐인 말의 과목명. 아니면 None."""
    stem = _LAST_JOIN.sub('', word)
    found = [n for n in by_name if len(stem) >= 6 and _flat(n).startswith(stem)]
    return found[0] if len(found) == 1 else None


def _basic_initials(kg, word):
    """'대생설' — 세 글자가 차례로 나오는 과목이 교육과정 전체에서 기초교양 하나뿐일 때의 과목명. '인지입'처럼 두 과목에 맞으면 None."""
    stem = _LAST_JOIN.sub('', word)
    if not re.fullmatch(r'[가-힣]{3}', stem):
        return None
    in_order = re.compile('.*'.join(stem))
    found = [n for n in kg.courses.values() if in_order.search(_flat(n['name']))]
    if len(found) != 1 or kind(found[0]) != '기초교양' or not found[0]['name'].startswith(stem[0]):
        return None
    return found[0]['name']


def _major_first_letters(by_name, word):
    """'컴구 알고 자구'의 '알고' — 다른 과목과 나란히 말한 두 글자가 한 전공 과목의 첫 두 글자일 때만 그 과목명."""
    found = [n for n in by_name if len(word) == 2 and _flat(n).startswith(word)]
    return found[0] if len(found) == 1 and str(kind(by_name[found[0]])).startswith('전공') else None


def mentions_course(kg, text):
    """세 글자 이상으로 부른 과목이 하나라도 나오는가."""
    text = _flat(text).lower()
    return any(len(called) >= 3 and called in text for called in index(kg)[0])
