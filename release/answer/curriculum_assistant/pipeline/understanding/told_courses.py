"""학생의 말 전부에서 이수했다고 말한 과목을 읽는다('저는 운영체제랑 알고리즘 들었어요'). 모델을 부르지 않는다.

알아듣지 못한 말·가정·묻는 말·정정·다른 사람 이야기가 섞이면 그 대화는 셈하지 않는다(None) — 틀린 값을 내지 않으려는 것이다.
said_courses(성적표 없는 대화)와 courses_beyond_transcript(성적표에 없는 과목)가 부른다."""

import re

from .course_reader import _DID, _JOIN, index, kind, mentions_course, names_in
from .current_year_request import OTHER_YEAR

# '지금까지 들은 과목은 …' — 뒤에 과목을 늘어놓는 말
_LISTED = re.compile(
    r'(?:(?:지금까지|여태까지|여태|현재까지|이미|제가|내가|저는|난|나는|저|나)\s*)*(?:들은|이수한|수강한)\s*(?:과목|거|것|건|게|전공|전필|전선|교양|균교|기교|수업)(?:들)?(?:은|는|이|가)?\s*[:：]?\s*'
)
# 이런 말이 섞이면 누가 무엇을 이수했는지 알 수 없어 셈하지 않는다(다른 사람·취소·낙제·가정)
_STOP = re.compile(
    r'친구|선배|후배|(?<![가-힣])(?:우리\s*)?(?:동기|형|누나|오빠|언니|동생|걔|얘)(?=[은는이가도의들한]|\s)|룸메|애들|사람|편입|(?<!도)전과|재입학|복수\s*전공|부전공|복전|연계|융합\s*전공|타\s*과|타\s*학과|다른\s*(?:과|학과)|재수강|철회|취소|포기|낙제|(?<![A-Za-z])[Ff]\s*(?:받|맞|떴|나|였|여서|예요|이에요|학점)|드[랍롭]|과락|그만\s*[두뒀]|청강|학점[은을이]?\s*(?:도\s*)?못\s*(?:받|땄)|남친|여친|정정|아니다|아니\s|잘못\s*(?:말|썼)|만약|(?<!기업)가정|계절\s*학기|교환\s*학생'
)
# 남은 것·채웠는지를 묻는 말
LEFT = re.compile(
    r'남[았은는아]|부족|모자|빠[졌진]|빼먹|채[웠우워]|더\s*(?:필요|들|이수|해)|뭐(?:가|를)?\s*(?:더|필요|안)|뭘|안\s*들|졸업|충족|얼마나|얼마\s*(?:더|나)|몇\s*(?:학점|과목|개)|끝|다\s*(?:된|됐|들은|한)'
)
_GROUP = re.compile(r'전공|전필|전선|교양|균교|기교|균형|기초|필수|선택|과목|수업|학년.*다')
_COUNT = re.compile(r'(하나|둘|셋|넷|다섯|한|두|세|네|[1-9])\s*(?:개|과목)')
_NUM = {'하나': '1', '한': '1', '둘': '2', '두': '2', '셋': '3', '세': '3', '넷': '4', '네': '4', '다섯': '5'}
# '전공필수는 다 채웠어요' — 과목 없이 다 했다고만 한 말
_CLAIM = re.compile(
    r'(?:전공|전필|전선|교양|균교|기교|필수|선택)[^.?!\n]{0,8}(?:다|모두|전부|\d+\s*학점|\d+\s*과목)\s*(?:채웠|땄|끝냈|끝났)(?:어요|어|습니다|고|는데|음|지만)(?!요?\s*\?)|(?:하나|한\s*과목|\d\s*(?:과목|개))만\s*남았(?!\s*(?:나|는지)|[가-힣]*\s*\?)'
)
_BUT = r'(?:만|은|는)?\s*(?:빼고는?|빼곤|말고는?|말곤|제외하고는?)\s*(?:나머지(?:는)?\s*)?'
_ALL_BUT = re.compile(
    r'^\s*(?:(?:저|전|나|난|제가|내가|일단|저는|나는)\s+)?(?:(?:전필|전공\s*필수)(?:\s*과목)?(?:들)?(?:은|는|을|를)?\s*(?P<a>[^,]+?)%s(?:다|모두|전부|싹)|(?P<b>[^,]+?)%s(?:전필|전공\s*필수)(?:\s*과목)?(?:들)?(?:은|는|을|를)?\s*(?:다|모두|전부|싹))\s*$'
    % (_BUT, _BUT)
)
_IF = re.compile(
    r'(?:^|[,.!\n])?\s*(?:(?:그럼|그러면|그러면은|이제|만약에?|혹시|여기서|거기에|여기에|앞으로|다음\s*학기에?|제가|내가)\s*)*(?P<x>[^,.!?\n]{2,40}?)\s*(?:(?:하나|둘|두\s*개|둘\s*다|다|만|더|까지|추가로)\s*)*(?:들으면|이수하면|듣고\s*나면|끝내면|추가하면)'
)


# '취업핵심역량개발 그거 들으면'의 '그거' — 앞에 적은 과목을 다시 가리키는 말
_THAT = re.compile(r'(?<=\S)\s*(?:그거|그것|이거|그\s*과목|이\s*과목)(?:를|을|만|도)?\s*$')

# '그중에 미래설계법 들으면'의 '그중에'
_AMONG = re.compile(r'^\s*(?:그\s*중에?서?|그\s*가운데서?|거기서?|거기에다?가?|여기서?|여기에다?가?)\s+')


def supposed(kg, text, names):
    """'컴퓨터프로그래밍 들으면 이제 사회와문화만 남는 거죠?' — 말한 과목에 더해 앞으로 들을 과목. 이름을 끝까지 알아들을 때만."""
    m = _IF.search(str(text))
    got = names_in(kg, _THAT.sub('', _AMONG.sub('', m['x']))) if m else None
    return [n for n in got or [] if n not in names]


class _Unsure(Exception):
    """이수한 과목을 분명히 알 수 없어 이 대화를 셈하지 않는다."""


class _Told:
    """지금까지 읽은 과목 이름(got)과, 이번 말에서 새로 말했는지(now)."""

    def __init__(self):
        self.got, self.now = [], False

    def add(self, names, last):
        self.got += [n for n in names if n not in self.got]
        self.now = self.now or bool(names) and last


def told(kg, turns, any_year=False):
    """학생의 말 전부 → (이수했다고 말한 과목 이름들, 이번 말에서 새로 말했나). 셈하면 안 되는 대화는 None. any_year: 이전 학번 학생이 2026 기준 셈을 청한 대화."""
    so_far = _Told()
    try:
        for at, turn in enumerate(turns):
            _read_turn(kg, str(turn or ''), at == len(turns) - 1, any_year, so_far)
    except _Unsure:
        return None
    return so_far.got, so_far.now


def _read_turn(kg, text, last, any_year, so_far):
    """말 하나를 문장마다 읽는다. last는 이번 말인가."""
    did, listed = _DID.search(text), _LISTED.search(text)
    if _STOP.search(text) and (last or so_far.got or did or listed):
        raise _Unsure
    if not any_year and any(m.group(1) != '26' for m in OTHER_YEAR.finditer(text)):
        raise _Unsure
    if (so_far.got or did or listed) and _CLAIM.search(text):
        raise _Unsure
    if (so_far.got or did) and re.search(
        r'[가-힣]{2,}(?:은|는|도)?\s*(?:패스|[ABCP][+0]?)\s*(?:했|받)', text
    ):  # '컴구는 패스 받았어요'
        raise _Unsure
    for sentence in re.split(r'[.!\n~…]+|(?<=\?)', text):
        verbs = _taken_verbs(kg, sentence)
        begin = 0
        for m in verbs:
            _read_part(kg, sentence[begin : m.start()], m.group(0), sentence[m.end() :], last, so_far)
            begin = m.end()
        if verbs:
            _check_added_course(kg, sentence[begin:])
        else:
            _check_course_line(kg, sentence, text, so_far)
            _read_list(kg, sentence, last, so_far)


def _taken_verbs(kg, sentence):
    """문장에서 이수했다고 한 자리들. '심층상담도 작년에 했는데'의 '했'은 앞이 과목 이름일 때만."""
    out = []
    for m in _DID.finditer(sentence):
        before = sentence[out[-1].end() if out else 0 : m.start()]
        if not m.group(0).startswith('했') or names_in(kg, before):
            out.append(m)
    return out


def _read_part(kg, part, verb, after, last, so_far):
    """'운영체제랑 알고리즘은 | 들었어요 | 뒤의 말' 한 토막에서 과목을 읽어 so_far에 더한다."""
    if re.match(r'\s*(?:안|못)\s*(?:들|이수|수강)|\s*말았', after):
        raise _Unsure  # '들었어 안 들었어?'
    rest = _all_but(kg, part)
    if rest:
        if re.match(r'\s*(?:요)?\s*\?', after):
            raise _Unsure  # '전필은 운영체제 빼고 다 들었어?'는 묻는 말
        so_far.add(rest, last)
        return
    if re.search(
        r'빼고|말고|제외|외에|나머지|다고|라고|듣고\s*있|듣는\s*중|수강\s*중|\d\s*학점|(?:교양|전공|전필|전선)\s*\d',
        part,
    ):
        raise _Unsure
    if away := re.search(r'(?:(?<![가-힣])아직\s*)?(?<![가-힣])(?:안|못|덜)\s*$', part):
        _check_not_taken(kg, part[: away.start()], so_far.got)
        return
    names = names_in(kg, part)
    if names is None:
        if _talks_of_course(kg, part):
            raise _Unsure
        return
    if not names and _GROUP.search(part) or any(_NUM.get(x, x) != str(len(names)) for x in _COUNT.findall(part)):
        raise _Unsure  # 묶음만 말했거나 말한 개수와 다름
    if _is_question(verb, after):
        raise _Unsure  # '나 운영체제 들었어?'
    so_far.add(names, last)


def _all_but(kg, part):
    """'전필 과목은 졸업논문 빼고 다 들었고' → 말한 과목을 뺀 전공필수 모두. 뺀 과목을 끝까지 알아듣고 모두 전공필수일 때만."""
    m = _ALL_BUT.match(part)
    if not m:
        return None
    left_out, by_name = names_in(kg, m['a'] or m['b']), index(kg)[1]
    if not left_out or any(kind(by_name[n]) != '전공필수' for n in left_out):
        return None
    return [n['name'] for n in kg.courses.values() if kind(n) == '전공필수' and n['name'] not in left_out]


# 묶음 이름 → 그 묶음에 드는 이수구분의 글
_GROUP_KINDS = (
    (r'전필|전공\s*필수', '전공필수'),
    (r'전선|전공\s*선택', '전공선택'),
    (r'전공(?!\s*(?:필수|선택))', '전공'),
    (r'교양|균교|기교', '교양'),
)


def _check_not_taken(kg, part, got):
    """'알고리즘은 안 들었어'는 이수로 세지 않는다. '전필은 하나도 안 들었는데'처럼 앞에서 말한 과목과 어긋나면 셈하지 않는다."""
    rest = re.sub(r'아직|하나도|한\s*과목도|한\s*개도|전혀', ' ', part)
    names, by_name = names_in(kg, rest), index(kg)[1]
    if rest != part:
        for group, wanted in _GROUP_KINDS:
            if re.search(group, rest) and any(re.search(wanted, str(kind(by_name[n]))) for n in got):
                raise _Unsure
    if names is None or set(names) & set(got):
        raise _Unsure


def _talks_of_course(kg, part):
    """끝까지 알아듣지 못한 토막이 과목 이야기인가. '친구 얘기 들었어'처럼 이수와 무관한 '듣다'면 아니다."""
    return mentions_course(kg, part) or not re.search(r'얘기|이야기|소문|소식|설명|조언|말씀|말을|음악|노래', part)


def _is_question(verb, after):
    """'들었어?'·'들었죠?'처럼 묻는 말인가. '들었거든요?'는 말한 것이다."""
    if not re.search(r'거든요?$', verb) and re.match(r'\s*(?:요|죠|지)?\s*(?:(?:나|내가|저|제가)\s*)?\?', after):
        return True
    return bool(re.search(r'(?:지|죠|잖아)요?$', verb) and '?' in after[:2])


def _check_added_course(kg, after):
    """'운영체제 들었어 알고리즘도' — 이수했다는 말 뒤에 과목을 덧붙였으면 셈하지 않는다."""
    if re.match(r'(?:%s|\s)*\S+도\s*(?:요)?\s*(?:$|했|땄|패스)' % _JOIN, after) and mentions_course(kg, after):
        raise _Unsure


def _check_course_line(kg, sentence, text, so_far):
    """이수했다는 말이 없는 문장이 앞에서 말한 과목을 정정하거나, 과목 이름만 적은 줄이면 셈하지 않는다."""
    if so_far.got and re.search(r'빼|아직|듣는|듣고|들을(?!\s*수)|예정|(?<![A-Za-z])[Ff](?![A-Za-z])', sentence):
        flat = re.sub(r'\s+', '', sentence).lower()
        if {name for called, name in index(kg)[0].items() if called in flat} & set(so_far.got):
            raise _Unsure
    if _LISTED.search(sentence) or not (_DID.search(text) or so_far.got):
        return
    line = re.sub(r'(?:도요|이요|요)?\s*$|(?:은|는|도)?\s*(?:패스|했|땄|[ABCP][+0]?\s*받).*$', '', sentence)
    if names_in(kg, line) and mentions_course(kg, sentence) and not re.search(r'\?|남|뭐|언제', sentence):
        raise _Unsure


def _read_list(kg, sentence, last, so_far):
    """'지금까지 들은 과목: 운영체제, 알고리즘' — 늘어놓은 과목을 읽는다."""
    m = _LISTED.search(sentence)
    if not m or re.search(r'(?:안|못|덜)\s*$', sentence[: m.start()]):
        return
    if re.search(r'뭐|무엇|몇|어디|어떤|알려|보여', sentence):
        return
    names = names_in(kg, sentence[m.end() :])
    if names is None:
        raise _Unsure
    so_far.add(names, last)
