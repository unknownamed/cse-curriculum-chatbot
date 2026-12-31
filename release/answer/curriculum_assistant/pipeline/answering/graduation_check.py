"""성적표를 넣은 대화의 답을 내보내기 전에 졸업 판정과 어긋난 말을 찾고, 빠진 안내 한 줄을 붙인다(모델 없음).

check()는 답 글과 판정(grad = (판정 결과, 이수 과목 목록))을 받아 찾은 문제 목록을 돌려준다. stages/answer.py가 부르고, 문제가 있으면 답을 내보내지 않는다.
  verdict   판정이 정하지 않은 '졸업할 수 있다'를 단정한 답
  yes_can   '나 졸업돼?'에 '네, 가능합니다'로만 답한 것
  said_met  판정은 부족인데 채웠다고 말한 요건
  unjudged  판정하지 않는 이수 내역인데 부족·충족을 단정한 답
낱말이 아니라 문장 꼴로 본다. 서술로 끝난 말만 단정이고, 뒤 명사를 꾸미는 말('졸업할 수 있는 최소 학점은')·옮긴 말·의무('마쳐야 졸업할 수')·요건 하나를 말한 문장은 단정이 아니다.
요건·과목 이름은 모두 판정 결과에서 가져온다."""

import json
import re
from dataclasses import dataclass

from ..graduation import transcript_context

BEYOND, UNJUDGED = 'GRAD_VERDICT_BEYOND_JUDGMENT', 'GRAD_VERDICT_NOT_JUDGED'
SENTENCES = re.compile(r'(?<=[.!?。])\s+|\n+')
ALL_WORDS = r'(?:모두\s*다|모두|전부|다|100\s*%|완전히|빠짐없이)'
GRADUATE = r'졸업(?!\s*(?:학점|논문|잔여|인증|작품|시험))'
CAN_GRADUATE = re.compile(
    GRADUATE + r'\s*(?:이|은|을|도|만|에|에는|에도)?\s*(?:바로\s*|곧\s*|무난히\s*|충분히\s*|정상적으로\s*)?(?:'
    r'(?P<can>가능(?!\s*(?:여부|성))|(?:할|하실|될|되실)\s*수\s*있)|(?:해도|하셔도|하시면|하면)\s*(?:됩|된다|돼|되[고며는]|좋|괜찮)|(?:됩니다|된다|돼요|되십니다|되세요)|'
    r'(?:\S{0,3}에\S{0,1}\s*|하는\s*데\s*|하시는\s*데\s*)?\S{0,2}\s*(?:큰\s*|별\s*|아무런?\s*)?(?:문제|지장|무리|걸림돌|걸리는|걸릴)\S{0,2}\s*(?:것\S{0,1}\s*|게\s*|는\s*|가\s*|이\s*)?없|'
    r'(?:이\s*)?확정(?:적)?(?:입|이며|되었|됐|된|됩|\s*상태)|\s*(?:할\s*|하실\s*)?자격\S{0,2}\s*(?:모두\s*|이미\s*)?(?:있|갖|충족|됩|되십)|\s*준비\S{0,2}\s*(?:모두\s*|다\s*|이미\s*)?(?:끝|완료|마쳤|마치셨)|\s*신청\S{0,2}\s*(?:하시면|하면)\s*(?:됩|돼|되)|\s*(?:대상|대상자|예정자)(?:입니다|이십니다|로\s*볼|이며|에\s*해당)|입니다)'
)
# '가능·할 수 있' 바로 뒤가 이러면 단정이 아니다: ~는지·~을지·~으면·~도록·~려면·~게(되다 밖) …
_NOT_ASSERTED = re.compile(
    r'^(?:하|해지|한|할|해|으|으시|을|는)?(?:지\s*(?:는|를|가|도|않|못|여부|알|확인|판|궁|모)|지는|지를|지가|려면|려고|도록|다면|면|기\s*위|게(?!\s*(?:되|됩|돼|될))|까|냐|나요|느냐|어야|야\s|한\s*시기)'
)
# 뒤 명사를 꾸미는 꼴. 그 명사구가 서술이거나('…이수 내역입니다') '상태·것·단계'이거나 이어서 갖췄다고 할 때만 단정이다
_MODIFIES_NOUN = re.compile(r'^(?:는|한)\s+|^\s+(?=[가-힣])')
_NOUN_PREDICATE = re.compile(
    r'^(?:(?:[가-힣]*[^\s은는이가을를도에.,])\s+){0,2}(?:[가-힣]+)(?:입니다|이십니다|이에요|예요|이며|임)(?=[\s.,)]|$)|^(?:상태|단계|수준|것|셈|거)(?!\S{0,2}\s*(?:아니|아닙))'
)
_FILL_NOUNS = r'(?:충족|만족|완료|달성|통과|해결)'
_DONE_ENDINGS = (
    r'(?:합니다|하십니다|시켰|시킵니다|하며|하고(?=[\s,])|하므로|하니\s|하여(?=[\s,])|해(?=[\s,])|하게\s*(?:됩|되)|하는\s*(?:것으로|상태|셈)|한\s*(?:상태|것으로|셈)|된\s*(?:상태|것으로|셈)|'
    r'(?:했|하였|하셨|되었|됐|되셨)(?!는지|을지|을\s|더라|다면|는가|나요|던)|됩니다|되며|되므로|되고\s*있|되어(?=[\s,])|\s*(?:상태)?(?:입니다|이며|임(?=[\s.,)]|$))|\s*상태(?:로|이)|으로\s*(?:확인|나[타오왔]|판[정단]|보|봅)|(?=\s*(?:[.,)]|$)))'
)
_FILLED_VERBS = (
    r'채(?:워져\s*있(?=[습어다음으고])|(?:웠|워졌|우셨)(?!는지|을지|을\s|더라|다면|는가|나요|던)|워집니다|워진\s*상태|워지게|워지며|웁니다|우게\s*(?:됩|되)|운\s*상태|우신\s*상태|우고\s*있|우며|워(?=[\s,]))|'
    r'갖(?:(?:췄|추었|추셨|춰졌)(?!는지|을지|을\s|더라|다면|는가|나요|던)|춥니다|춰집니다|춘\s*상태|추고\s*있|추게\s*(?:됩|되)|춰(?=[\s,]))'
)
FILLED = r'(?P<met>' + _FILL_NOUNS + r'(?=' + _DONE_ENDINGS + r')|(?=' + _FILLED_VERBS + r'))'
_NEEDED = r'졸업(?:에|을\s*위해)\s*필요한\s*(?:(?:과목|학점|요건|조건)(?:과|와|,)\s*)?(?:것|과목|학점|요건|조건)\S{0,1}'
_NEEDED_ALL = r'졸업(?:에|을\s*위해)\s*필요한\s*모든\s*(?:것|과목|학점|요건|조건)\S{0,1}'
REQUIREMENTS = (
    r'(?:(?:모든|전체)\s*(?:졸업\s*)?(?:요건|조건|기준)|졸업(?:에\s*필요한|을\s*위한)?\s*(?:모든\s*)?(?:요건|조건|기준)|'
    + _NEEDED
    + r'|(?<![가-힣]\s)필요한\s*(?:요건|조건)|'
    + _NEEDED_ALL
    + r')(?:\s*\d+\s*(?:가지|개))?'
)
ALL_MET = re.compile(
    REQUIREMENTS + r'(?:을|이|은|도|를|가|는)?\s*(?:이미\s*|현재\s*)?(?:' + ALL_WORDS + r'\s*)?' + FILLED
)
TOOK_ALL = re.compile(
    r'(?:'
    + _NEEDED
    + r'(?:을|이|은|도|를|가|는)?\s*(?:이미\s*|현재\s*)?'
    + ALL_WORDS
    + r'|'
    + _NEEDED_ALL
    + r'(?:을|를|은)?\s*(?:이미\s*|현재\s*)?)\s*(?:이수|취득|수강)?(?:했|하였|하셨|마쳤|마치셨|들었|들으셨|땄|따셨)(?!는지|을지|더라|다면|던)'
)
NO_REQUIREMENT_LEFT = re.compile(
    r'(?:부족한|모자란|미충족(?:된)?|(?:더|추가로)\s*(?:들어야|채워야|이수해야)?\s*(?:할|채울|들을|이수할))\s*(?:졸업\s*)?(?:요건|조건)\S{0,2}\s*(?:더\s*이상\s*|전혀\s*|하나도\s*)?없(?:습|어|음|으|고|다)'
)
NOTHING_LACKING = re.compile(
    r'(?:부족한|모자란|빠진|미충족(?:된)?)\s*(?:것|거|게|건|부분|점|사항)\S{0,1}\s*(?:더\s*이상\s*|전혀\s*|하나도\s*)?없(?:습|어|음|으|고|다)'
)  # '졸업 요건상 부족한 것이 없습니다'
NOTHING_LEFT = re.compile(
    r'졸업(?:까지|을\s*위해|하려면|에)\S{0,1}\s*(?:남은|모자란|부족한|(?:더|추가로)\s*(?:할|들을|채울|필요한|들어야\s*할|이수해야\s*할))\s*[가-힣]{1,4}\s*(?:더\s*이상\s*|전혀\s*|하나도\s*)?없(?:습|어|음|으|고|다)'
)
NEGATED_AFTER = re.compile(
    r'^(?:했|되었|됐|하|된|한)?\S{0,2}\s*(?:때|경우)|^[^,.]{0,24}?(?:지\s*(?:않|못|는)|(?:것|상태|단계)\S{0,2}\s*아니|(?:것|상태|단계)\S{0,2}\s*아닙|(?:다고|라고|다는|라는|냐는|으로)\s*[^,.]{0,24}(?:없|않|못|어렵|아니|아닙|이르|이릅|다르|다릅)|는지|은지|한지|인지|여부|\s수\s*(?:는\s*)?없|못)'
)
OBLIGATION = re.compile(
    r'[가-힣]야(?:만|지)?(?:\s+(?!하|합|할|한|됩|되|된)[^,.\s]+){0,3}\s*$'
)  # '마쳐야 졸업할 수', '들으셔야 이번 학기에 졸업할 수'
ONLY_THOSE = re.compile(r'(?:만|에\s*한(?:해|하여|해서))\s*$')  # '요건을 모두 충족한 학생만 졸업할 수 있습니다' = 규정
TAUTOLOGY = re.compile(
    r'(?:요건|조건|기준)\S{0,14}\s*(?:모두\s*|전부\s*|다\s*)?(?:충족|만족|채우|갖추|해결)\S{0,4}(?:면|야)\s*$'
    r'|요건인\s[^,.]{0,24}\s(?:모두|전부)\s*(?:충족|만족|채우|갖추)\S{0,4}(?:면|야)\s*$'
)  # '요건을 모두 충족하면 졸업할 수 있습니다' = 규정
QUOTED = re.compile(
    r'["“‘\'][^"”’\']{1,60}["”’\']\s*(?=이?라(?:고|는)|하[고셨]|에\s*대해|고\s*(?:물|질문|말))'
)  # 학생의 말을 옮긴 것
VERDICT_MET, VERDICT_MET_BUT_OPEN = (
    '확인한 요건 모두 충족',
    '확인한 요건은 모두 충족, 확인하지 못한 요건이 남아 졸업 가능 여부는 정하지 않음',
)
_RECORD = re.compile(r'(?:이수\s*내역|성적표|성적)\s*[은는]\s')
_PARTICLE = re.compile(r'(?:은|는|이|가|도|의|과|와|을|를)$')


def _second_words(result):
    """'졸업 잔여학점'처럼 졸업으로 시작하는 요건 이름의 둘째 낱말들(_heads는 이런 이름을 뺀다)."""
    names = (str(r.get('요건') or '').split() for r in (result or {}).get('요건별') or [])
    return {w[1] for w in names if len(w) > 1 and w[0].startswith('졸업')}


def _names_any(before, names):
    """앞말에 그 이름 가운데 하나라도 들었는가(띄어쓰기 무시)."""
    return any(n and n in transcript_context._flat(before) for n in names)


def _limited_to_part(before, heads, lacking):
    """'졸업 요건을 충족' 앞이 요건 하나의 이름이거나 '확인한·나머지·라는' 꼴이면 졸업 전체의 단정이 아니다."""
    words = [x.strip('·,()"\'') for x in before.rstrip().split()]
    while words and re.fullmatch(ALL_WORDS, words[-1]):
        words.pop()
    phrase = re.search(  # 바로 앞의 구
        r'(?:^|[,(]\s*|\s)((?:[^\s,()]+\s+){0,3}[^\s,()]+)\s*$', re.sub(r'\s*' + ALL_WORDS + r'\s*$', '', before)
    )
    # 주어·꾸미는 구('교양과 전공은', '교양 이수 현황은', '교양 영역에 대한')에 요건 이름이 있는가
    subject = phrase and re.search(r'(?:[은는이가도의]|에\s*(?:대한|관한))$', phrase[1])
    if subject or words and len(words[-1]) <= 4:
        for x in reversed((phrase[1] if phrase else '').split()):
            if re.search(r'(?:[고며서면]|므로|으나|지만|[했됐었았]\S{0,2})$', x) and x not in heads:
                break  # 앞 절
            if x in heads or _PARTICLE.sub('', x) in heads or re.sub(r'(?:에|에서)$', '', x) in heads:
                return True
    if re.search(r'(?:라는|의|나머지|다른|밖의|관련)\s*(?:모든\s*)?$', before):
        return True
    if re.search(r'확인(?:한|된|되는|하는|\s*가능한|할\s*수\s*있는)', before):
        return True
    if re.search(r'학점\S{0,2}\s*(?:기준)?(?:으로|상으로)?(?:는|만)', before):
        return True
    return transcript_context._excepted(before, lacking)


def _about_one_requirement(before, heads):
    """'모두·전체' 없이 '졸업 요건을 충족'이라 한 문장이 요건 하나를 말하는가: 주제가 따로 있거나('심층상담은 1회 이수하면'), 요건 이름이 든 까닭 뒤('전공 학점이 81학점이어서').
    부족한 것이 없다는 까닭이나 이수 내역 전체가 주제면('이수 내역은 졸업 요건이 충족된 것으로') 졸업 전체를 말한 것이다."""
    if re.search(r'없(?:으므로|어서?|으니|기\s*때문에)', before):
        return False
    record = list(_RECORD.finditer(before))
    if (
        record
        and not re.search(r'[은는]\s', before[record[-1].end() :])
        and not re.search(r'(?:면|라는|으로|므로|하여|해서)\s*$', before)
    ):
        return False
    if re.search(r'(?<!학생)(?<!본인)(?<!님)[은는]\s', before):
        return True
    return bool(re.search(r'(?:면|라는|으로|므로|하여|[가-힣](?:해|아|어|워|여|라|서))\s*$', before)) and (
        not heads or any(h in before for h in heads)
    )


def _took_named_course(before, grad):
    """'심층상담 졸업요건은 채웠습니다'처럼 바로 앞에 이름을 댄 과목 하나의 요건이고 그 과목은 이수했는가."""
    from ..graduation.judging import PASS_GRADES

    flat = transcript_context._flat
    named = flat(before.strip().split(',')[-1]) if before.strip() else ''
    return bool(named) and any(
        flat(c.get('과목명') or '')
        and named.endswith(flat(c['과목명']))
        and (c.get('성적') or '').strip().upper() in PASS_GRADES
        for c in (grad[1] if len(grad) > 1 else [])  # 규정이나 다른 사람을 물었으면 과목 표가 없다
    )


def _matches_supposed_value(before, user):
    """'전공 하나를 더 들으면 졸업 요건을 모두 충족합니다'처럼 프로그램이 그 가정으로 다시 판정해 '됨'이라고 한 값을 옮긴 문장인가."""
    return bool(re.search(r'면(?=[\s,])|추가|더\s', before)) and any(
        str(r.get('답')).startswith(('됨 —', '더 채울 것 없음'))
        for r in (user or {}).get('계산') or []
        if isinstance(r, dict) and re.search(r'더 들었을 때|통과한 뒤', str(r.get('계산')))
    )


def _asserts(m, t):
    """'졸업 + 가능·할 수 있'(m)이 서술로 끝난 단정인가."""
    after = t[m.end() :]
    if not m.group('can'):
        return True
    if _NOT_ASSERTED.match(after):
        return False
    modifier = _MODIFIES_NOUN.match(after)
    if not modifier:
        return True
    rest = after[modifier.end() :]
    return bool(
        _NOUN_PREDICATE.match(rest)
        or re.match(r'(?:요건|조건|기준|자격|학점)\S{0,1}\s*(?:이미\s*)?(?:' + ALL_WORDS + r'\s*)?' + FILLED, rest)
    )


_NOT_REQUIRED = re.compile(
    r'(?:필수|의무|요건|조건|기준)\S{0,6}\s*(?:(?:과목|요건|사항)\S{0,2}\s*)?(?:은|는|이|가)?\s*아니(?:므로|라서|어서|고|며|니|기\s*때문)'
)
_WITHOUT_IT = re.compile(
    r'(?:[않안]아도|않더라도|않았더라도|않았어도|않으셔도|않으시더라도|안\s*(?:들어도|들었어도|들으셔도|해도|하셔도)|못\s*(?:들어도|해도)|없어도|없더라도|없이도|빠져도)\s*(?:졸업\S{0,2}\s*)?$'
)


_ONE_RULE = re.compile(
    r'(?:\d+\s*(?:회|번|과목)|하나|한\s*(?:번|과목))\S{0,2}\s*(?:이수|수강|들|채우|해)\S{0,4}(?:면\s*(?:되|됩|돼)\S*|도|므로)\s*,?\s*$'
)  # '심층상담은 1회만 이수하면 되므로 졸업에 문제가 없습니다' = 과목 하나의 규정


_THING_ALLOWED = re.compile(
    r'(?:(?:들|이수하|이수해|받|신청하|신청해|넘기|넘겨|초과하|초과해|많)\S{0,3}도|(?:이어|여)도|[A-D][+0]?\s*(?:이어|여|라)?도[^.]{0,14}|인정되(?:므로|기\s*때문에|어서?|니))\s*,?\s*$'
)  # '균형교양을 23학점 들어도 졸업에는 문제가 없습니다'·'D+도 인정되므로' = 그것 하나가 졸업을 막지 않음
_SPEAKS_OF_ALL = re.compile(
    r'이대로|상태|(?:이번|다음|한|마지막|남은)\s*학기|다녀|다니|아무|더\s*(?:안|이상)|전부|모두|나머지|지금처럼|이만큼|그만'
)


def _thing_allowed(before, lacking):
    """그것 하나가 졸업을 막지 않는다는 말인가('23학점 들어도 졸업에 문제없습니다'). '이대로·이번 학기만 다녀도'처럼 전체를 말하면 아니다."""
    return bool(_THING_ALLOWED.search(before)) and not _SPEAKS_OF_ALL.search(before) and not _names_any(before, lacking)


def _credits_met(result):
    """학점으로 채우는 요건이 모두 충족인가."""
    rows = [r for r in result.get('요건별') or [] if str(r.get('요건') or '').endswith('학점')]
    return bool(rows) and all(r.get('결과') == '충족' for r in rows)


def _one_not_needed(before, lacking):
    """'권장 과목은 필수가 아니므로 이수하지 않았더라도 졸업에 지장이 없습니다'처럼 항목 하나가 없어도 된다는 말인가. 부족한 요건·과목의 이름이 앞에 있으면 아니다."""
    return bool(_NOT_REQUIRED.search(before) or _WITHOUT_IT.search(before)) and not _names_any(before, lacking)


_PACE_SAID = re.compile(
    r'\d+(?:\s*[~∼-]\s*\d+)?\s*학점씩[^.!?]{0,20}?(?:들으면|들으시면|이수하면|이수하시면|수강하면|들을\s*경우|이수할\s*경우)[^.!?]*$'
)


_PACE_CELL = re.compile(r'한 학기에 (\d+)학점씩이면 (\d+)학기\((\d{4}-\d)학기까지\)')  # 프로그램이 셈해 둔 칸의 글


def _pace_is_right(t, before, grad, user):
    """'한 학기에 18학점씩 들으면 4학기 뒤에 졸업 요건을 모두 채우게 됩니다'처럼 앞날을 셈한 문장이고, 적은 학기 수·때가 프로그램이 계산한 값과 같은가."""
    if not _PACE_SAID.search(before):
        return False
    t = re.sub(  # '두 학기 뒤' → '2학기 뒤'
        r'(?<![가-힣])(한|두|세|네|다섯|여섯|일곱|여덟)\s*학기(?=\s*(?:뒤|후|만에|면|이면|가\s|을\s|동안|더|정도|안에|걸))',
        lambda m: '%d학기' % ('한 두 세 네 다섯 여섯 일곱 여덟'.split().index(m[1]) + 1),
        t,
    )
    if re.search(r'내년|내후년|후년|올해|(?:20\d\d|\d+)\s*년(?!\s*[12]\s*학기|도)|[한두세네]\s*해|개월|\d+\s*월', t):
        return False
    table = (user or {}).get(transcript_context.TABLE_KEY)
    computed = {  # {한 학기 학점: (학기 수, 끝나는 학기)}
        int(a): (int(b), c)
        for a, b, c in _PACE_CELL.findall(
            json.dumps(table.get('물은 항목') if isinstance(table, dict) else '', ensure_ascii=False)
        )
    }
    said = {
        int(x) for m in re.finditer(r'(\d{1,2})(?:\s*[~∼-]\s*(\d{1,2}))?\s*학점씩', before) for x in m.groups() if x
    }
    got = [computed[p] for p in said if p in computed]
    when = {'%s-%s' % m for m in re.findall(r'(20\d\d)\s*(?:-|년|학년도)\s*([12])\s*학기', t)}
    terms = {
        int(x)
        for x in re.findall(
            r'(?<![\d-])(\d{1,2})\s*(?:개\s*)?학기',
            re.sub(r'20\d\d\s*(?:-|년|학년도)\s*[12]\s*학기|[1-4]\s*학년\s*[12]\s*학기', ' ', t),
        )
    }
    if got:
        wrong_terms = terms and not terms & {n for n, _when in got}
        wrong_when = when and not when & {w for _n, w in got}
        return not (wrong_terms or wrong_when)
    short = next((r.get('부족') for r in grad[0].get('요건별') or [] if r.get('요건') == '졸업학점'), None)
    return (
        not when
        and bool(said)
        and isinstance(short, (int, float))
        and (not terms or bool(terms & {int(-(-short // p)) for p in said if p}))
    )


def paced_words(answer, grad, user):
    """셈이 맞는 문장이 '18학점씩 들으면 … 졸업할 수 있습니다'로 끝나면 '확인한 졸업 요건을 채울 수 있습니다'로 고친 답(확인하지 못한 요건이 남아 졸업 가능은 정하지 않는다)."""
    if not isinstance(answer, str) or not grad or '학점씩' not in answer:
        return answer
    parts = re.split(r'((?<=[.!?。])\s+|\n+)', answer)
    return ''.join(_paced_sentence(s, grad, user) for s in parts if s is not None)


def _paced_sentence(s, grad, user):
    """paced_words가 고치는 문장 하나. '조기졸업'을 말한 문장과 셈이 맞지 않는 문장은 그대로."""
    m = re.search(GRADUATE + r'\s*(?:이|을)?\s*(?:(?:할|하실)\s*수\s*있|가능(?=합니다|해요|하며|하고|합니))', s)
    if (
        not m
        or re.search(r'(?:조기|빨리|앞당겨)\s*$', s[: m.start()])
        or not _pace_is_right(s, s[: m.start()], grad, user)
    ):
        return s
    ending = re.sub(
        r'^(합니다|해요|하며|하고)',
        lambda x: {'합니다': '습니다', '해요': '어요', '하며': '으며', '하고': '고'}[x[1]],
        s[m.end() :],
    )
    return s[: m.start()] + '확인한 졸업 요건을 채울 수 있' + ending


@dataclass
class _Judged:
    """문장 하나를 볼 때 함께 보는 것."""

    answer: str  # 답 전체
    grad: object  # (판정 결과, 이수 과목 목록)
    user: dict  # 작성 입력
    heads: set  # 요건 이름의 낱말
    lacking: object  # 부족한 요건·과목 이름


@dataclass
class _Said:
    """'졸업 요건을 모두 충족'이라고 한 곳."""

    text: str  # 문장
    match: re.Match
    before: str
    after: str


def verdict(answer, grad, user=None):
    """판정이 정하지 않은 '졸업할 수 있다·요건을 모두 채웠다'를 단정한 문장들 → 문제 목록."""
    if not grad or not str(answer or '').strip() or grad[0].get('결론') == VERDICT_MET:
        return []
    heads = transcript_context._heads(grad[0]) | _second_words(grad[0])
    case = _Judged(answer, grad, user, heads, transcript_context._lacking(grad[0]))
    hits = []
    for s in SENTENCES.split(answer):
        t = re.sub(r'[*`"\'“”‘’]+', '', QUOTED.sub(' ', s)).strip()
        if not t or t.endswith('?'):
            continue
        if any([_says_can(t, case), _says_all_met(t, case), _says_none_left(t, case)]):
            hits.append(t[:120])
    return [{'kind': BEYOND, 'values': hits}] if hits else []


def _says_can(t, case):
    """'졸업할 수 있습니다'·'졸업에 문제없습니다'라고 단정했는가."""
    for m in CAN_GRADUATE.finditer(t):
        before, after = t[: m.start()], t[m.end() :]
        if not _asserts(m, t) or NEGATED_AFTER.search(after):
            continue
        if (
            OBLIGATION.search(before)
            or TAUTOLOGY.search(before)
            or ONLY_THOSE.search(before)
            or _one_not_needed(before, case.lacking)
        ):
            continue
        about_one = (
            _ONE_RULE.search(before) and not _names_any(before, case.lacking) or _thing_allowed(before, case.lacking)
        )
        if not m.group('can') and about_one:
            continue
        return True
    return False


def _says_all_met(t, case):
    """'졸업 요건을 모두 충족했습니다'·'졸업에 필요한 과목을 다 들었습니다'라고 단정했는가."""
    said = [_Said(t, m, t[: m.start()], t[m.end() :]) for m in [*ALL_MET.finditer(t), *TOOK_ALL.finditer(t)]]
    return any([not any(excuse(one, case) for excuse in _NOT_ALL_MET) for one in said])


def _denied_or_part(said, case):
    """뒤에서 부정했거나, 의무이거나, 요건 하나·확인한 요건만 말한 것."""
    return (
        NEGATED_AFTER.search(said.after)
        or OBLIGATION.search(said.before)
        or _limited_to_part(said.before, case.heads, case.lacking)
    )


def _one_course(said, case):
    """'심층상담 졸업요건은 채웠습니다' — 이수한 과목 하나의 요건."""
    return not re.search(ALL_WORDS, said.match.group()) and _took_named_course(said.before, case.grad)


def _supposed(said, case):
    """'하나를 더 들으면 모두 충족합니다' — 프로그램이 그 가정으로 판정한 값."""
    return _matches_supposed_value(said.before, case.user)


def _by_pace(said, case):
    """'한 학기에 18학점씩 들으면 2029-2학기에 모두 채우게 됩니다' — 셈이 맞는 앞날의 말."""
    return _pace_is_right(said.text, said.before, case.grad, case.user) and re.search(
        r'게\s*(?:됩|되)|집니다|됩니다', said.match.group() + said.after[:6]
    )


def _checked_only(said, case):
    """확인한 요건은 모두 충족이고, 확인하지 못한 것이 있다고 밝혔거나 과목만 말한 문장."""
    if case.grad[0].get('결론') != VERDICT_MET_BUT_OPEN:
        return False
    from_record = re.search(
        r'원문에\s*(?:있는|나온|적힌)|(?:과목|학점)\S{0,2}\s*(?:으로|로)\s*(?:는|만)?\s*보면|성적표\S{0,2}\s*(?:로|으로|에서)',
        said.before,
    )
    if from_record and re.search(r'확인하지\s*못', case.answer):
        return True
    words = said.match.group()
    return re.search(r'필요한\s*(?:모든\s*)?과목', words) and not re.search(r'요건|조건|것', words)


def _credits_then_more(said, case):
    """'졸업에 필요한 학점은 다 채웠지만 … 남아 있어' — 졸업학점은 실제로 충족."""
    return (
        re.search(r'필요한\s*(?:모든\s*)?학점', said.match.group())
        and re.search(r'(?:지만|으나|는데)[,\s].*(?:부족|남아|남았|모자|아닙|아니|않)', said.after)
        and any(r.get('요건') == '졸업학점' and r.get('결과') == '충족' for r in case.grad[0].get('요건별') or [])
    )


def _credits_only(said, case):
    """학점 요건만 말했고 학점 요건은 모두 충족."""
    words = said.match.group()
    return (
        re.search(r'필요한\s*(?:모든\s*)?학점', words)
        and not re.search(r'요건|조건|과목|것', words)
        and _credits_met(case.grad[0])
    )


def _one_requirement(said, case):
    """'심층상담은 1회 이수하면 졸업 요건을 충족' — 요건 하나를 말한 문장."""
    return not re.search(ALL_WORDS + r'|모든|전체|\d+\s*%', said.match.group()) and _about_one_requirement(
        said.before, case.heads
    )


# 이 가운데 하나면 졸업 전체의 단정이 아니다
_NOT_ALL_MET = (
    _denied_or_part,
    _one_course,
    _supposed,
    _by_pace,
    _checked_only,
    _credits_then_more,
    _credits_only,
    _one_requirement,
)


def _says_none_left(t, case):
    """'졸업까지 남은 요건이 없습니다'라고 단정했는가. 확인한 요건이 모두 충족이면 보지 않는다."""
    if case.grad[0].get('결론') == VERDICT_MET_BUT_OPEN:
        return False
    said = [
        *NO_REQUIREMENT_LEFT.finditer(t),
        *NOTHING_LEFT.finditer(t),
        *(m for m in NOTHING_LACKING.finditer(t) if re.search(GRADUATE, t)),
    ]
    befores = [t[: m.start()] for m in said]
    return any(not (any(h in b for h in case.heads) or re.search(r'에서|중|가운데', b)) for b in befores)


NUM = r'(\d{1,3}(?:\.\d+)?)'
LACKING_WORDS = r'(?:(?:충족|만족|달성)(?:하지|되지|시키지)\s*(?:못|않)[가-힣]*|미충족[가-힣]*|미달[가-힣]*|부족(?:합니다|하며|하고|함|한 상태입니다|한 상태|했습니다|)|채우지\s*(?:못|않)[가-힣]*|모자(?:랍니다|라며|람|라요)|모자란\s*상태[가-힣]*)'
FILLED_WORDS = r'(?:(?:충족|만족|달성)(?:합니다|했습니다|하였습니다|하셨습니다|되었습니다|됐습니다|됩니다|되었으며|했으며|하며|했고|되었고|하고|함|됨|된 상태입니다|한 상태입니다|)|채웠[가-힣]*|채우셨[가-힣]*|채워졌[가-힣]*|채워진 상태[가-힣]*)'
_AMOUNT_LEFT = re.compile(
    NUM
    + r'\s*(?:학점|과목)(?:이|을|를)?\s*(?:더\s*)?(?:부족|모자)|'
    + NUM
    + r'\s*(?:학점|과목)(?:이|을|를)?\s*(?:더|추가로)\s*(?:필요|이수해야|들어야|채워야|들으셔야|이수하셔야|남)|'
    + NUM
    + r'\s*(?:학점|과목)(?:이|을|를)?\s*남(?:았|아\s*있|습)|'
    r'(?:더|추가로)\s*' + NUM + r'\s*(?:학점|과목)|남은\s*(?:학점|과목)\S{0,1}\s*(?:총\s*)?' + NUM
)
_RESULT_STATED = re.compile(
    r'(?:요건|기준|학점|교양|전공|필수|선택|영역)(?:을|를|은|는|이|에|도)?\s*(?:모두\s*|이미\s*|아직\s*|다\s*){0,2}(?:'
    + LACKING_WORDS
    + '|'
    + FILLED_WORDS
    + r')(?=\s*[.,]|$)'
)
_NOT_CREDIT = re.compile(
    r'(?<!\d)(?:19|20)\d\d(?!\d)|\d{2,4}\s*(?:학번|학년도|년도|년)|\d\s*학년|\d\s*학기|\d\s*-\s*\d(?!\d)|\d+\s*(?:개\s*)?영역'
)  # 학번·연도·학년·학기·영역 수는 학생이 댄 학점이 아님
_POINTS_AT_LIMIT = re.compile(
    r'\d+(?:\.\d+)?\s*(?:학점|과목|개)?\s*(?:중|가운데|에서|기준|까지|이상)'
)  # '130학점 중 얼마나 남았어' = 기준을 가리킴
_IF_CLAUSE = re.compile(
    r'(?:(?<!비교하)(?<!따지)(?<!계산하)(?<!보)(?<!빼)(?<!치)면|(?:어|아|해|여|워|더라|으로)도)(?=[\s,])'
)  # '하나만 들으면·이수해도 요건을 충족합니다' = 규정 설명. '기준과 비교하면·빼면'은 그 학생의 셈


_TOOK_AFTER = re.compile(
    r'^\s*(?:학점|과목|개)?\s*(?:을|를|이나|은|는|만)?\s*(?:이미\s*|다\s*)?(?:들었|들은|이수|취득|땄|따|채웠|했|한\s)'
)


def _own_words(text):
    """학번·연도·학기와 기준을 가리키는 말('130학점 중')을 지운 학생 글."""
    return _POINTS_AT_LIMIT.sub(' ', _NOT_CREDIT.sub(' ', str(text or '')))


def _stated(user):
    """작성 입력의 '학생이 말한 값' 항목들."""
    cell = (user or {}).get(transcript_context.STATED_KEY)
    return [x for x in (cell.get('값') if isinstance(cell, dict) else None) or [] if isinstance(x, dict)]


def _said_own(question, user):
    """학생이 자기 학점·과목 수를 말한 대화인가: 이번 질문에 적었거나, '학생이 말한 값' 가운데 학생 글에 숫자가 있다."""
    if re.search(r'\d', _own_words(question)):
        return True
    return any(re.search(r'\d', str(x.get('학생 원문') or '')) for x in _stated(user))


def _own_number(question, user, kg):
    """학생이 자기 학점을 말한 대화인가. 기준값(130·57 …)과 같은 숫자는 뒤에 '들었·이수'가 올 때만 자기 학점이다."""
    if kg is None:
        return _said_own(question, user)
    need = {
        str(n['attrs'].get('value'))
        for n in kg.concepts
        if n['kind'] == '요건' and n['attrs'].get('unit') == '학점' and n['attrs'].get('value') is not None
    }
    text = _own_words(question)
    if any(m.group() not in need or _TOOK_AFTER.search(text[m.end() :]) for m in re.finditer(r'\d+(?:\.\d+)?', text)):
        return True
    return any(
        m.group() not in need or _TOOK_AFTER.search(str(x.get('학생 원문'))[m.end() :])
        for x in _stated(user)
        for m in re.finditer(r'\d+(?:\.\d+)?', _own_words(x.get('학생 원문')))
    )


_TOOK_SO_MET = re.compile(
    r'(?:이수|취득|통과)(?:하여|해서|했으므로|하셔서|하셨으므로|했기\s*때문에)\s*(?:\S+\s+){0,3}?(?:충족|만족)(?:했|하였|하셨|합니다|되었|됐|됩니다|된\s*상태)'
)  # '4개 영역 모두 1과목 이상을 이수하여 충족했습니다'


def unjudged(answer, question, grad, user=None, target=None, kg=None):
    """판정하지 않는 이수 내역(2026학번 컴퓨터공학과 단일전공이 아님)인데 그 학생의 부족·충족을 단정한 첫 문장 → 문제 목록.
    본인을 물은 질문에서만 보고(규정 질문의 '하나만 들으면 충족합니다'는 설명), 학생이 자기 학점을 말한 대화는 뺀다."""
    if (
        not grad
        or grad[0].get('결론') != '판정하지 않음'
        or target not in (None, transcript_context.OWN, transcript_context.BOTH)
        or _own_number(question, user, kg)
    ):
        return []
    for s in SENTENCES.split(str(answer or '')):
        t = re.sub(r'\*+|`|^#+\s*', '', s).strip()
        if '?' in t or re.search(r'판정|확인하지\s*못|알\s*수\s*없|확정|여부|만약|경우|계산할\s*수\s*없|말씀드리지', t):
            continue
        for m in [*_AMOUNT_LEFT.finditer(t), *_RESULT_STATED.finditer(t), *_TOOK_SO_MET.finditer(t)]:
            before = t[: m.start()]
            # '모두 통과하면 총 101학점이므로 130까지 29학점이 남습니다'는 가정이 들었어도 이 학생의 셈
            own_sum = (
                kg is not None
                and m.re is _AMOUNT_LEFT
                and re.search(r'학점(?:이|은)?\s*(?:이므로|이라|이고|으로|인데)', before)
            )
            if own_sum or not _IF_CLAUSE.search(before):
                return [{'kind': UNJUDGED, 'values': [t[:120]]}]
    return []


_ASKS_GRADUATE = re.compile(GRADUATE + r'\s*(?:이|은|을|도)?\s*(?:가능|될|되|돼|할\s*수|해도)')
_YES_CAN = re.compile(
    r'^\s*(?:네|예|넵|응)[,.!\s]+(?:\S+\s+){0,2}?(?:가능(?:합니다|해요|하십니다)|됩니다|돼요|되십니다|하실\s*수\s*있(?:습|어)|할\s*수\s*있(?:습|어))\s*[.!]?\s*$'
)


def yes_can(answer, question, grad):
    """'나 졸업돼?'에 '네, 가능합니다.'처럼 주어 없이 졸업할 수 있다고 단정한 답 → 문제 목록. '이번 학기 끝나면'처럼 가정을 단 질문은 보지 않는다."""
    q = str(question or '')
    if (
        not grad
        or grad[0].get('결론') == VERDICT_MET
        or not _ASKS_GRADUATE.search(q)
        or re.search(r'면(?:\s|\S{0,2}\s*졸업)|경우|나중|내년|다음|언제|조기', q)
    ):
        return []
    first = next((re.sub(r'[*`]+', '', s).strip() for s in SENTENCES.split(str(answer or '')) if s.strip()), '')
    return [{'kind': BEYOND, 'values': [first[:120]]}] if _YES_CAN.match(first) else []


_CLAUSES = re.compile(
    r'(?<=[가-힣]고)\s+|(?<=[가-힣]며)\s+|(?<=지만)[,\s]+|(?<=으나)[,\s]+|(?<=는데)[,\s]+|[;·]\s+|,\s+'
)
_MET_CLAIM = re.compile(
    r'(?<![미불])(?:충족|만족)(?:합니다|했습니다|하였습니다|하셨습니다|되었습니다|됐습니다|됩니다|했고|하고|되었고|했으며|했지만|한\s*상태|된\s*상태|\s*상태(?:입니다|이며|이고)|입니다|$)|채(?:웠|우셨|워졌)(?:습니다|고|으며|지만|어요|으나)|채워져\s*있'
)
_NOT_FACT = re.compile(
    r'(?:으?면|때|경우|려면|도록|위해|뒤|후에?|예정|않|못|아니|아닙|아직|여부|는지|까지|중에서|가운데|더\s*(?:들|이수|채|필요)|부족|모자)'
)


_AMOUNT = re.compile(
    r'(\d+(?:\.\d+)?)\s*(?:개\s*)?(학점|과목|%|퍼센트|프로|개|영역|회|번)?\s*(?:\([^)]*\)\s*)?(?:을|를|만큼|까지|만|은|는)?\s*(?:이미\s*)?$'
)
_HEDGE = re.compile(
    r'(?:말씀하신|말한|알려\s*주신|적어\s*주신|입력하신)[^.!?\n]{0,24}?(?:맞다면|맞으면|맞는다면|정확하다면|정확하면)\s*,?\s*'
)  # '말씀하신 34학점이 맞다면' — 가정이 아니라 늘 붙이는 전제


def _is_partial_amount(head, limit):
    """'절반 이상을 충족했습니다'처럼 충족·채움 바로 앞의 수가 일부인가: 100보다 작은 비율, 기준(limit)보다 작은 수. 기준을 모르면 None."""
    # '절반 이상을 이수하셨으므로 요건을 충족했습니다'의 절반은 까닭이라 앞 절을 뗀다
    head = re.split(r'므로|(?:[아어여해셔])서(?=\s)|기\s*때문에|니까', head)[-1]
    if re.search(r'절반|(?<![가-힣])반(?:을|은|이상|\s)|\d\s*분의\s*\d', head):
        return True
    m = _AMOUNT.search(head)
    if not m:
        return False
    amount = float(m[1])
    if m[2] in ('%', '퍼센트', '프로'):
        return amount < 100
    return None if limit is None else amount < float(limit)


def _names_other_thing(before):
    """앞 절이 요건이 아닌 다른 것('심층상담을 4회')을 말했는가. '현재 12학점을 이수하셨으며'처럼 양만 말했으면 아니다."""
    objs = re.findall(r'(\S+?)(?:을|를)(?=\s|$)', re.sub(r'\([^()]*\)', '', before))
    return bool(re.search(r'\d\s*회', before)) or any(
        not re.fullmatch(r'\S*?\d+(?:\.\d+)?\s*(?:학점|과목|개|영역)', x) for x in objs
    )


_PAST_MET = re.compile(
    r'(?:충족|만족)\s*(?:했|하였|하셨|되었|됐|한\s*상태|된\s*상태|\s*상태|하고\s*있)|채(?:웠|우셨|워졌|워져)'
)
_THIS_TERM = re.compile(
    r'이번\s*학기|지금\s*(?:듣|수강)|현재\s*(?:듣|수강)|수강\s*중|통과|마치|마친|끝나|포함|더하|더해|합치|합쳐|까지'
)


def _known_names(grad):
    """이 학생의 요건 줄이 아는 과목·영역 이름들(긴 것부터). '전공필수: 심층상담은 충족했고'가 요건이 아니라 그 안의 하나를 말한 것인지 가리는 데 쓴다."""
    names = {str(c.get('과목명')) for c in (grad[1] if len(grad) > 1 else []) or []}
    for r in grad[0].get('요건별') or []:
        names |= set(r.get('빠진 과목') or [])
        names |= set(r.get('빠진 영역') or [])
        names |= set(re.findall(r'([가-힣]{3,}) \d+과목', str(r.get('학생') or '')))
    return sorted((x for x in names if len(x) >= 3), key=len, reverse=True)


_KOREAN_NUMBERS = {'한': 1, '두': 2, '세': 3, '네': 4, '다섯': 5, '여섯': 6, '일곱': 7, '여덟': 8, '아홉': 9}
_LEFT_SAID = re.compile(
    r'남(?:았|아\s*있|아\s*계|은\s*(?:것|상태)|습니다)|비어|비었|부족|모자라|모자랍|빠져|빠졌|빠진|미충족|못\s*(?:했|하|채)|않(?:았|으)|더\s*(?:들|이수)|필요'
)


def _stem(name):
    """'전공필수 학점' → '전공필수'."""
    return re.sub(r'\s*(?:학점|영역|과목)$', '', name)


def _spaced(name):
    """글자 사이를 띄어 써도 찾는 정규식."""
    return r'\s*'.join(map(re.escape, name.replace(' ', '')))


def _only_inside(tail, rest, name, limits, things):
    """쌍점 뒤(tail)에서 채웠다고 한 것이 그 요건(name) 전체가 아니라 그 안의 일부인가: 아는 과목·영역의 이름, 무엇을 뺀 나머지, 또는 바로 뒤(rest)에서 남은 것을 함께 말한 몇 개나 다른 이름."""
    if any(re.search(r'\s*'.join(map(re.escape, x)), tail) for x in things) or re.search(
        r'뺀|제외|빼고|외에|이외|외의|말고|나머지', tail
    ):
        return True
    if not _LEFT_SAID.search(rest):
        return False
    count = re.search(r'(?<![\d.])(\d+|한|두|세|네|다섯|여섯|일곱|여덟|아홉)\s*(?:개\s*)?(과목|영역|구분|개)', tail)
    if count:
        limit = limits.get('%s %s' % (_stem(name), count[2])) or limits.get(name)
        return limit is None or (int(count[1]) if count[1].isdigit() else _KOREAN_NUMBERS[count[1]]) < limit
    other = re.search(r'(?<![가-힣\d])([가-힣A-Za-zⅠⅡ]{2,}?)(?:\s*(?:요건|기준|영역|구분))?(?:은|는|이|가)\s', tail)
    if other and not re.fullmatch(
        r'(?:이수|최소|필수|학점|과목|전체|해당|졸업|요건|기준|현재|지금|이미|아직|우선|일단|모든|전부|총)\S*',
        other[1],
    ):
        return True
    return name.endswith('과목') and bool(re.search(r'(?<![가-힣\d])학점(?:은|는|이|가)', tail))


_SO_FAR = re.compile(r'(?:지금|현재|이제|여태|이번\s*학기)까지(?!의)')


@dataclass
class _Clause:
    """'전공선택은 다 채웠고'처럼 채웠다고 한 절 하나."""

    text: str
    head: str  # '충족·채움' 앞의 말
    verb: str  # '충족했습니다'·'채웠고'
    names: list  # 앞의 말에 든 요건 이름들
    unnamed: str  # 뺀 이름('전공필수를 제외한')을 지운 앞의 말
    before: str  # 앞 절
    rest: str  # 문장에서 이 절 뒤의 말
    limits: dict  # {이름: 기준 수}
    things: list  # 아는 과목·영역 이름(모르면 None)

    @property
    def only(self):
        """이름이 하나뿐이면 그 이름."""
        return self.names[0] if len(self.names) == 1 else None


def claims(answer, names, limits=None, things=None):
    """충족했다·채웠다고 한 절마다 (절 안의 요건 이름들, 절). names: {글에 쓰는 이름: 요건}, limits: {이름: 기준 수}.
    가정·부정·규정 문장과 일부만 채웠다는 절('4개 영역 중 2개 영역을 채웠습니다'·'57학점을 충족했고')은 뺀다."""
    out, prev = [], ''
    order = sorted(names, key=len, reverse=True)
    for s in SENTENCES.split(_HEDGE.sub('', str(answer or ''))):
        t = re.sub(r'[*`"\'“”‘’]+', '', s).strip()
        if not t:
            continue
        if _supposes(t):
            prev = t
            continue
        for part in _CLAUSES.split(t):
            before, prev = prev, part or prev
            clause = _met_clause(part, before, t, order, limits or {}, things)
            if clause and not any(skip(clause) for skip in _NOT_WHOLE):
                out.append((clause.names, part.strip()[:120]))
    return out


def _supposes(t):
    """묻거나 가정한 문장인가. '이수 시 정한 9과목을 모두 충족했습니다'는 이미 채웠다는 말이라 가정이 아니다."""
    return (
        t.endswith('?')
        or re.search(
            r'으?면\s|면,|경우|때는?\s|통과하|이수하시면|추가(?:로)?\s*(?:이수|수강|취득)|(?:더|앞으로)\s*(?:들을|듣는|이수할|이수하는)\s',
            t,
        )
        or re.search(r'(?:이수|수강|취득|통과)\s*시(?:에)?[\s,]', t)
        and not _PAST_MET.search(t)
    )


def _name_in_clause(name):
    """요건 이름과 조사·쌍점까지를 찾는 정규식."""
    return (
        r'(?<![가-힣])'
        + _spaced(name)
        + r'(?:\s*(?:최소\s*)?(?:학점|요건|기준))?(?:은|는|이|가|을|를|도|의|만)?(?=[\s,(:：]|$)'
    )


def _not_met_fact(part, m):
    """부정·의무('9학점 이상을 이수해야 충족합니다')·어림('거의 채웠습니다')이라 이미 채웠다는 말이 아닌가."""
    return (
        _NOT_FACT.search(_SO_FAR.sub(' ', part[: m.start()] + part[m.end() :]))
        or OBLIGATION.search(part[: m.start()])
        or re.search(r'거의|대부분|대체로|어느\s*정도', part[: m.start()])
    )


def _met_clause(part, before, sentence, order, limits, things):
    """채웠다고 한 절이면 _Clause, 아니면 None."""
    m = _MET_CLAIM.search(part or '')
    if not m or _not_met_fact(part, m):
        return None
    head = unnamed = part[: m.start()]
    for name in order:  # '전공필수를 제외한 나머지 요건은 모두 충족했습니다'
        unnamed = re.sub(_name_in_clause(name) + r'\s*(?:제외|빼고|뺀|말고|외에|외의|이외)\S*', ' ', unnamed)
    names, left = [], unnamed
    for name in order:
        if re.search(_name_in_clause(name), left):
            names.append(name)
            left = re.sub(_name_in_clause(name), ' ', left)
    rest = sentence[sentence.index(part) + len(part) :]
    return _Clause(part, head, m.group(), names, unnamed, before, rest, limits, things)


def _only_some(c):
    """'두 영역(…)만 충족했으며', '14학점 중 자유선택 6학점은 ○○으로 채웠습니다'."""
    return re.search(r'(?:\)|영역|학점|개)만\s*$', c.head) or (
        re.match(r'채', c.verb) and re.search(r'\d+\s*학점\s*(?:중|가운데)\S*\s.*(?:으로|로)\s*$', c.head)
    )


def _all_but(c):
    """무엇을 뺀 나머지를 말한 절. 과목·영역 이름을 알 때는 rest_met이 본다."""
    return c.things is not None and re.search(r'제외|빼고|뺀|말고|외에|외의|이외', c.head)


def _filled_so_far(c):
    """'지금까지 90학점을 채우셨고, 졸업까지 40학점을 더 들으셔야 합니다'."""
    return (
        re.match(r'채', c.verb)
        and re.search(r'(?:지금까지|현재|이미|벌써)\s*\d+\s*학점\S{0,2}\s*$', c.unnamed)
        and re.search(r'\d+\s*학점', c.rest)
    )


def _part_after_colon(c):
    """'전공필수: 심층상담은 충족했고 데이타통신이 남았습니다' — 쌍점 뒤의 말이 그 요건의 일부. '4개 영역이 모두 충족'은 요건 전체 이야기다."""
    tail = re.search(r'[:：](.*)$', c.head)
    if not c.only or not tail or re.search(_name_in_clause(c.only), tail[1]):
        return False
    if c.things is not None:
        return _only_inside(tail[1], c.rest, c.only, c.limits, c.things)
    return re.search(
        r'(?<!기준)(?<!요건)(?<!학점)(?<!과목)(?:은|는|이|가)\s|(?:뺀|제외한|빼고|제외하고|외에|이외)\s|(?<![\d가-힣])(?!이수|최소|필수|학점|과목|전체|해당|졸업)[가-힣A-Za-zⅠⅡ]{2,}\s+(?:기준|요건)(?:은|는|이|가)\s',
        tail[1],
    )


def _rule_of_courses(c):
    """'졸업 잔여학점은 자유선택 교과목으로 충족합니다' — 무엇으로 채우는지를 말한 규정."""
    return (
        re.match(r'충족\s*(?:합니다|됩니다|하며|되며|하고(?!\s*있)|한다|된다|할\s*수)', c.text[len(c.head) :])
        and not (c.text.endswith('하고') and re.match(r'\s*있', c.rest))
        and re.search(r'(?:교과목|과목)(?:으로|로)(?:도|만)?\s*$', c.head)
        and not re.search(r'이수한|이수하신|들은|들으신|현재|이미|지금', c.head)
    )


def _below_limit(c):
    """앞에 적은 수가 기준보다 작다: '전공필수 7과목을 충족했습니다'·'57학점을 채웠고'."""
    if c.only:
        count = re.search(r'(?<![\d.])(\d+)\s*(?:개\s*)?(과목|영역)(?:은|는|이|가|을|를)\s', c.head)
        limit = c.limits.get('%s %s' % (_stem(c.only), count[2])) if count else None
        if limit and int(count[1]) < limit:
            return True
    some = _is_partial_amount(c.head, c.limits.get(c.only) if c.only else None)
    return some or (
        some is None
        and re.match(r'채', c.verb)
        and not re.search(r'(?:기준|요건)\S{0,2}\s*\d+\s*학점\S{0,2}\s*$', c.head)
    )


def _about_before(c):
    """'심층상담을 4회 이수했으며, 이는 전공필수 과목 기준(1회 이상)을 충족합니다' — '이는'이 가리키는 것이 요건 전체가 아니다."""
    return (
        c.only
        and re.match(r'\s*(?:이는|이것은|이것이|이로써)\s', c.text)
        and not re.search(_name_in_clause(c.only), c.before)
        and _names_other_thing(c.before)
    )


# 이 가운데 하나면 요건 전체를 채웠다는 말이 아니다
_NOT_WHOLE = (
    _only_some,
    _all_but,
    _filled_so_far,
    _part_after_colon,
    _rule_of_courses,
    _below_limit,
    _about_before,
)


_VERB_CLAUSES = re.compile(
    r'(?<=[가-힣]고)[,\s]+|(?<=[가-힣]며)[,\s]+|(?<=지만)[,\s]+|(?<=으나)[,\s]+|(?<=는데)[,\s]+|;\s+'
)


def _left_out(head, reqs, things):
    """'데이타통신과 졸업논문을 뺀'처럼 뺀 것들 → (요건 이름들, 과목·영역 이름들, 그 말을 지운 글). 모르는 이름이면 None."""
    lists, got = (reqs, things), ([], [])
    ends = [
        (
            re.compile(
                r'(?:^|(?<=[\s,·(:：과와랑고및]))(%s)(?:\s*\([^()]*\))?(?:\s*(?:최소\s*)?(?:학점|요건|기준|과목|영역))?\s*$'
                % '|'.join(map(_spaced, xs))
            )
            if xs
            else None
        )
        for xs in lists
    ]

    def last_name(text):
        """글 끝에 있는 아는 이름 → (어느 목록, 찾은 곳)."""
        found = ((i, end.search(text)) for i, end in enumerate(ends) if end)
        return next(((i, m) for i, m in found if m), None)

    flat = lambda x: re.sub(r'\s', '', x)
    while b := re.search(r'\s*(?:만\s*)?(?:을|를|은|는)?\s*(?:제외|빼고|뺀|말고|외에|외의|이외)\S*', head):
        a, named = head[: b.start()], False
        while hit := last_name(a):
            i, m = hit
            got[i].append(next(x for x in lists[i] if flat(x) == flat(m[1])))
            named = True
            a = re.sub(r'(?:과|와|,|·|및|이랑|랑|하고|그리고)\s*$', '', a[: m.start()])
        if not named:
            return None
        head = a + ' ' + head[b.end() :]
    return got[0], got[1], head


def _short_name(name):
    """요건의 짧은 이름('전공필수 학점' → '전공필수'). 졸업학점은 그대로."""
    return _stem(name) if name != '졸업학점' else name


def _missing(row):
    """그 요건에서 빠진 과목이나 빠진 영역."""
    return row.get('빠진 과목') or row.get('빠진 영역') or []


def rest_met(answer, result, things):
    """'전공필수를 제외한 나머지 요건은 모두 충족했습니다'인데 뺀 것(과 그것 때문에 부족한 윗 요건) 말고도 부족한 요건이 있고 답이 그것을 따로 말하지 않은 곳 → [(부족한 요건, 절)]."""
    rows = {str(r.get('요건') or ''): r for r in result.get('요건별') or []}
    order = sorted({*rows, *map(_short_name, rows)} - {'졸업 잔여', '교양 잔여'}, key=len, reverse=True)
    out, text = [], str(answer or '')
    for s in SENTENCES.split(_HEDGE.sub('', text)):
        t = re.sub(  # '전공필수를 빼면 나머지는 모두 충족'은 가정이 아님
            r'(?:제외하|빼놓으|빼놓|빼)(?:면|고는|고)(?=[\s,])', '뺀', re.sub(r'[*`"\'“”‘’]+', '', s).strip()
        )
        if (
            not t
            or t.endswith('?')
            or re.search(r'으?면\s|면,|경우|때는?\s|통과하|이수하시면|(?:더|앞으로)\s*(?:들을|듣는|이수할)\s', t)
        ):
            continue
        for part in _VERB_CLAUSES.split(t):
            left = _rest_lacking(part, text, result, rows, order, things)
            if left:
                out.append((left[0], part.strip()[:120]))
    return out


def _rest_lacking(part, text, result, rows, order, things):
    """'…를 뺀 나머지는 충족'이라고 한 절에서, 뺐다고도 하지 않았고 답 어디에도 없는 부족한 요건들."""
    from ..graduation.combined_sums import _block

    m = _MET_CLAIM.search(part or '')
    if not m or not re.search(r'제외|빼고|뺀|말고|외에|외의|이외', part[: m.start()]) or _not_met_fact(part, m):
        return []
    read = _left_out(part[: m.start()], order, things)
    if not read:
        return []
    named, missing, head = read[0], set(read[1]), read[2]
    rows_of = lambda name: [k for k in rows if k == name or _short_name(k) == name]
    gone = {k for name in named for k in rows_of(name)}
    for k, r in rows.items():  # 뺀 과목·영역 때문에 부족한 줄
        lost = set(_missing(r))
        if missing and lost and lost <= missing:
            gone.add(k)
    scope = {
        k
        for name in order
        if re.search(_name_or_subject(name), head)
        for x in rows_of(name)
        for k in _block(result, x) or [x]
    }
    if not scope and not re.search(r'요건|조건|나머지|모두|전부|전체|(?<![가-힣])다\s*$', head):
        return []
    if _other_areas(part[: m.start()], rows):
        return []
    cover = {
        *gone,
        *(k for g in gone for k in _block(result, g)),
        '졸업학점',
        *(k for k in rows if set(_block(result, k)) & gone),
    }
    credits_only = re.search(r'(?<![가-힣])학점\s*(?:요건|기준)', head)
    left = [
        k
        for k in (scope or rows)
        if rows[k].get('결과') == '부족' and k not in cover and (k.endswith('학점') or not credits_only)
    ]
    other = text.replace(part.strip(), ' ')
    return [k for k in left if not any(w in other for w in (_short_name(k), *_missing(rows[k])))]


def _name_or_subject(name):
    """요건 이름이 낱말로 끝나거나 조사가 붙은 곳을 찾는 정규식."""
    base = r'(?<![가-힣])' + _spaced(name) + r'(?:\s*(?:최소\s*)?(?:학점|요건|기준|과목|영역))?'
    return base + r'(?![가-힣])|' + base + r'(?:은|는|이|가|을|를|도|의|만)(?=[\s,:：]|$)'


def _other_areas(head, rows):
    """'사회와문화 영역을 제외한 나머지 3개 영역은 모두 충족' — 요건이 아니라 균형교양의 다른 영역을 말했는가."""
    rest = re.search(r'나머지\s*(?:[1-3]|한|두|세)?\s*(?:개\s*)?영역', head)
    lost = (rows.get('균형교양 영역') or {}).get('빠진 영역')
    hangul = lambda x: re.sub(r'[^가-힣]', '', str(x))
    return (
        rest
        and lost
        and not re.search(r'요건|학점', head[rest.start() :])
        and all(hangul(x) in hangul(head[: rest.start()]) for x in lost)
    )


def met_names(answer, names, limits=None, things=None):
    """채웠다고 한 절 가운데 요건 이름이 하나만 든 것 → [(이름, 절)]."""
    return [(hits[0], s) for hits, s in claims(answer, names, limits, things) if len(hits) == 1]


_ALREADY = re.compile(
    r'(?:충족|만족)\s*(?:했|하였|하셨|되었|됐|한\s*상태|된\s*상태|\s*상태|하고\s*있)|채(?:웠|우셨|워졌|워져)|이미|현재|지금'
)


def _credits_after_more(user):
    """더 들은 뒤를 셈한 값에서 기준을 채운 졸업학점('졸업학점은 131학점(기준 130학점 이상)') — 그 값을 옮긴 답을 지금 값과 견주지 않게 한다."""
    text = str((user or {}).get('계산') or '')
    met = (
        {'졸업학점'}
        if any(float(a) >= float(b) for a, b in re.findall(r'졸업학점(?:은|이)?\s*([\d.]+)학점\(기준\s*([\d.]+)', text))
        else set()
    )
    for row in (user or {}).get(
        '계산'
    ) or []:  # '말씀하신 것까지 모두 넣은 전공 학점': '78학점(기준 78학점 이상, 충족)'
        kind = re.search(r'넣은 (\S+ 학점)$', str(row.get('계산'))) if isinstance(row, dict) else None
        if kind and re.match(r'[\d.]+학점\(기준[^)]*충족\)', str(row.get('답'))):
            met.add(kind[1])
    return met


def _asks_after_more(question, user):
    """더 들은 뒤를 물은 질문인가. 그때 '충족됩니다'는 지금 부족한 요건이 그 뒤에 채워진다는 말이다."""
    return bool(re.search(r'으면|하면|되면|따면|우면|이면|라면|다면|끝나면|들어도|해도', str(question or ''))) or any(
        re.search(r'더 들었을 때|더 들으면|채웠을 때', str(k)) for k in ((user or {}).get('물은 항목') or {})
    )


def _after_pass_cells(user):
    """'물은 항목'의 요건 가운데, 듣는 과목을 모두 통과했을 때를 이번에 물은 값 → [(요건 이름, 값 글)]."""
    asked = (user or {}).get('물은 항목')
    reqs = asked.get('요건') if isinstance(asked, dict) else None
    return [
        (name, str(v))
        for name, cell in (reqs if isinstance(reqs, dict) else {}).items()
        if isinstance(cell, dict)
        for k, v in cell.items()
        if str(k).startswith('성적이 아직 없는 과목을 모두 통과했을 때') and '이번에 물은 값' in str(k)
    ]


def _lack_after(user):
    """이번 학기 과목을 모두 통과해도 부족한 요건 이름들('네, 이번 학기로 전공필수가 모두 충족됩니다'를 찾는 데 쓴다)."""
    return {name for name, value in _after_pass_cells(user) if '부족' in value}


_AFTER = []  # [(판정 결과, 통과해도 부족한 요건 이름들)] — 답을 쓰는 동안 여러 번 물으므로 최근 8개를 기억


def _still_lack(answer, grad, state, kg):
    """지금 듣는 과목을 모두 통과해도 부족한 요건 이름들. 답이 이번 학기 뒤를 말할 때만 셈한다."""
    if (
        not state
        or kg is None
        or not grad
        or len(grad) < 2
        or not re.search(r'이번\s*학기|지금\s*(?:듣|수강)|현재\s*(?:듣|수강)|수강\s*중|통과', str(answer or ''))
    ):
        return set()
    known = next((x for x in _AFTER if x[0] is grad[0]), None)
    if known is None:
        from ..graduation import requirement_values

        try:
            then = requirement_values.after_pass(kg, state, grad[0], grad[1])
        except Exception:
            then = None
        rows = (then[0].get('요건별') or []) if then else []
        known = (grad[0], {str(r.get('요건')) for r in rows if r.get('결과') == '부족'})
        _AFTER.append(known)
        del _AFTER[:-8]
    return known[1]


def _met_after(user, answer):
    """지금 듣는 과목을 모두 통과하면 충족인 요건 이름들. 답이 그 조건을 밝혔을 때만."""
    if not re.search(
        r'이번\s*학기|지금\s*(?:듣|수강)|수강\s*중|성적이\s*아직|모두\s*통과|이수\s*(?:후|한\s*뒤)|끝나|마치',
        str(answer or ''),
    ):
        return set()
    return {name for name, value in _after_pass_cells(user) if '충족' in value and '부족' not in value}


_TOOK_WORDS = re.compile(
    r'(?<![가-힣])(?:이미|현재|벌써|총|각각|걸쳐서?|필수|이상|성적(?:으로)?|(?:이수|통과|수강)(?:하여|해서?|하셔서|되어서?|돼서?|한|하신|했으므로|하였으므로|하셨으므로)?|이수해야\s*하는)(?![가-힣])|(?<![A-Za-z])[PA-D][+0]?(?![A-Za-z0-9+])(?:\s*(?:학점|등급)?으로)?|\d{4}\s*(?:학년도|년도|년|-)?|\d\s*학기(?:에|와|과|부터|까지)?|(?:\d+|(?<![가-힣])(?:한|두|세|네))\s*(?:회|번|차례)(?:에|를|나|씩|로)?|\([^()]*\)|[\s,]+'
)  # 과목 하나를 언제·몇 번 이수했다는 말
_CONDITION_WORDS = r'(?:(?:필수\s*)?(?:\d+\s*(?:회|번)\s*이상(?:의)?\s*)?(?:필수\s*)?(?:이수\s*)?(?:요건|기준|조건)\s*(?:\([^()]*(?:회|번)[^()]*\))?)'  # '요건', '1회 이상 이수 조건', '이수 기준(1회 이상)'
_LACK_WORDS = re.compile(
    r'부족|모자|남(?:아|았|은)|빠[진졌]|미이수|미충족|아직|(?:이수|들어|채워|수강)\S{0,2}야|지\s*(?:않|못)(?:았|으셨|했|하셨)|\d\s*(?:과목|학점)\s*(?:중|가운데)|나머지'
)  # 요건 전체에서 모자란 것이 있다는 말
_CLEAR_WORDS = re.compile(
    r'없|지\s*않(?:아|으셔)도|안\s*\S{1,4}\s*도|걱정|끝|마무리|통과\s*(?:입|이|했)|완료|해결|신경'
)  # '남은 전공필수는 없습니다'·'더 이수하지 않으셔도 됩니다'
_NONE_LEFT = re.compile(
    r'(?:더|남은|부족한|모자란|빠진|추가로|추가)\s[^.!?\n]{0,24}?(?:과목|요건|학점|것|거)\S{0,2}\s[^.!?\n]{0,10}?없'
)


@dataclass
class _PartWords:
    """요건 하나와 그 안의 과목·영역을 찾는 정규식들."""

    one: str  # 과목·영역 하나
    many: str  # 이어 적은 여럿('심층상담과 졸업논문')
    base: str  # 요건 이름
    whole: str  # '전공필수 요건'
    of: str  # '전공필수 (9과목 중 하나인) 심층상담'의 앞부분


def _one_part(name, clause, asked, grad, answer=''):
    """요건 전체가 아니라 그 안의 과목(영역) 하나를 채웠다는 절인가. '심층상담은 전공필수 요건을 충족했습니다'는 학생이 물은 과목의 몫을 채웠다는 맞는 말이다.
    모두 맞을 때만: 절이 '(요건 이름 중) 과목은 (언제 몇 번 이수하여) (요건을) 충족했습니다' 꼴이고, 그 과목이 이 요건에 세는 것이며, 학생이 그 과목을 이름으로 물었고 요건 전체를 물은 것이 아니며, 답의 다른 곳에서 요건 전체를 모자라다고만 말했다.
    asked: 이번 질문과 그 풀이."""
    things = _known_names(grad)
    if not things:
        return False
    words = _part_words(name, things)
    m = _part_sentence(words, clause)
    if not m:
        return False
    plain = re.sub(r'[*`"\'“”‘’]+', '', str(answer or ''))
    subject = _named_things(m['one'] or _just_before(plain, clause), things)  # '이는'은 바로 앞에서 말한 과목
    area = _named_things(m['area'] or '', things)
    questions = [str(a or '') for a in asked]
    if m['area'] and m['one'] and _wrong_area(m['area'], _named_things(m['one'], things), grad):
        return False
    said = subject + area
    in_question = lambda x: any(re.search(_spaced(re.sub(r'\s', '', x)), q) for q in questions)
    if (
        not said
        or not all(_counts_for(x, name, grad) for x in said)
        or not any(in_question(x) for x in said)
        or m['one']
        and not all(in_question(x) for x in subject)
    ):
        return False
    return not _speaks_of_whole(words, clause, questions, plain)


def _part_words(name, things):
    """요건 name을 이루는 것들(things)을 답에서 찾는 정규식 묶음."""
    word = lambda x: _spaced(re.sub(r'\s', '', x))
    one = '(?:%s)' % '|'.join(map(word, things))
    base = r'(?<![가-힣])%s(?:\s*(?:과목|영역))?' % word(_stem(name))
    return _PartWords(
        one=one,
        many=r'%s(?:\s*(?:과|와|·|,|및|이랑|랑|하고)\s*%s)*' % (one, one),
        base=base,
        whole=base + r'(?:\s*(?:이수\s*)?(?:요건|기준|조건))?',
        of=base + r'(?:\s*\d+\s*(?:과목|영역))?\s*(?:중(?:에서|에)?|가운데|인|의)?(?:\s*(?:하나|한\s*과목)인)?\s*',
    )


def _part_sentence(words, clause):
    """절이 '과목은 (언제 몇 번 이수하여) 요건을 충족했습니다' 꼴에 온전히 맞으면 찾은 곳. 주어와 요건 사이에 다른 말이 있으면 None."""
    who = (
        r'(?:(?P<one>%s)(?:\s*(?:과목|영역))?\s*(?:\([^()]*\))?(?:(?:은|는|도)(?=[\s,])|(?P<ga>이|가)(?=\s))|(?P<it>(?:이|이것|(?:이|해당)\s*과목)(?:은|는)))'
        % words.many
    )
    what = r'(?:%s(?:\s*(?:이수\s*)?(?:요건|기준))?\s*(?:에서|의|중)?\s*)?(?:(?P<area>%s)\s*(?:영역)?\s*(?:의\s*)?)?%s?(?:을|를)?' % (
        words.base,
        words.one,
        _CONDITION_WORDS,
    )
    m = re.fullmatch(
        r'(?:답\s*:\s*)?(?:(?:네|예|넵|맞습니다)[,.]?\s*)?(?:%s)?%s(?P<mid>.*?)(?<![가-힣])%s\s*(?:이미\s*)?(?:%s)(?:입니다|이며|이고)?[^가-힣]*'
        % (words.of, who, what, _MET_CLAIM.pattern),
        clause,
    )
    if (
        not m
        or _TOOK_WORDS.sub('', m['mid'])
        or m['ga']
        and re.sub(r'\s|이미', '', m['mid'])
        or '므로' in m['mid']
        and not re.search(r'\d\s*(?:회|번)\s*이상', clause)
    ):
        return None
    return m


def _just_before(plain, clause):
    """답에서 이 절 바로 앞의 세 문장."""
    at = plain.find(clause)
    return ' '.join(SENTENCES.split(plain[:at])[-3:]) if at > 0 else ''


def _named_things(text, things):
    """글에 이름이 나온 과목·영역들. 더 긴 이름의 일부로만 나온 것은 뺀다."""
    word = lambda x: _spaced(re.sub(r'\s', '', x))
    return [
        x
        for x in things
        if re.search(r'(?<![가-힣A-Za-z])%s' % word(x), text)
        and not any(x != y and x in y and re.search(word(y), text) for y in things)
    ]


def _wrong_area(area, names, grad):
    """이름을 댄 과목이 그 영역의 과목이 아닌가."""
    hangul = lambda x: re.sub(r'[^가-힣]', '', str(x or ''))
    return any(
        str(c.get('과목명')) == x and not hangul(c.get('이수구분')).endswith(hangul(area))
        for x in names
        for c in (grad[1] if len(grad) > 1 else []) or []
    )


def _counts_for(x, name, grad):
    """그 과목·영역이 이 요건에 세어졌는가. 과목·영역 하나하나로 채우는 요건(전공필수 과목, 균형교양 영역)만 — 학점 합으로 채우는 요건은 과목 하나의 몫을 따로 채웠다고 할 수 없다."""
    from ..graduation import requirement_values

    courses = (grad[1] if len(grad) > 1 else []) or []
    counted = r'%s\s*[1-9]\d*과목' % _spaced(re.sub(r'\s', '', x))
    for r in grad[0].get('요건별') or []:
        k = str(r.get('요건') or '')
        if not re.search(r'(?:과목|영역)$', k) or re.sub(r'\s*(?:영역|과목)$', '', k) != _stem(name):
            continue
        if re.search(counted, str(r.get('학생') or '')) and x not in (r.get('빠진 영역') or []):
            return True
        if any(str(c.get('과목명')) == x for c in requirement_values._picked(courses, k)):
            return True
    return False


def _speaks_of_whole(words, clause, questions, plain):
    """질문이 요건 전체를 물었거나('심층상담 들었는데 전공필수 다 채운 거예요?'), 답의 다른 절이 요건 전체를 채웠다는 뜻으로 말했는가."""
    part = r'%s(?=%s)|%s\s*(?:중(?:에서|에)?|가운데|(?:으로|로))(?=[\s,])|%s(?:\s*(?:과목|영역))?\s*(?:은|는|이|가|도)\s*(?:이미\s*)?%s' % (
        words.of,
        words.one,
        words.whole,
        words.many,
        words.whole,
    )
    whole = lambda s: re.search(words.whole, re.sub(part, ' ', s))
    if any(whole(q) for q in questions):
        return True
    others = [c.strip() for s in SENTENCES.split(plain) for c in _CLAUSES.split(s) if c and c.strip()[:120] != clause]
    return any(
        _NONE_LEFT.search(c)
        and not re.search(words.one, c)
        or whole(c)
        and (_CLEAR_WORDS.search(c) or not _LACK_WORDS.search(c))
        for c in others
    )


def said_met(answer, grad, hypo=False, after=(), lack=(), asked=()):
    """'전공선택은 다 채웠습니다'인데 판정은 부족한 것 → 문제 목록.
    hypo: 더 들은 뒤를 물었는가, after: 듣는 과목을 통과하면 채워지는 요건, lack: 통과해도 부족한 요건, asked: 이번 질문과 그 풀이."""
    if not grad or grad[0].get('결론') in (None, '판정하지 않음'):
        return []
    rows = {str(r.get('요건') or ''): r.get('결과') for r in grad[0].get('요건별') or []}
    names, limits = _names_and_limits(grad[0])
    things = _known_names(grad)
    names_of = lambda reqs: {n for full in rows if full in reqs for n in (_short_name(full), full)}
    late, still = names_of(after), names_of(lack)
    said = met_names(answer, names, limits, things)
    if still:
        said += [
            x for x in met_names(_without_this_term(answer), names, limits, things) if x[0] in still and x not in said
        ]
    bad = []
    for name, clause in said:
        reqs = _rows_meant(name, clause, rows)
        if not all(rows[k] == '부족' for k in reqs) or name in late and _means_later(clause, answer):
            continue
        supposed = hypo and not _ALREADY.search(clause)
        if (any(k in lack for k in reqs) or not supposed) and not _one_part(name, clause, asked, grad, answer):
            bad.append((name, clause))
    bad += [x for x in rest_met(answer, grad[0], things) if x not in bad]
    return [{'kind': 'SHORTFALL_SAID_MET', 'values': [{'요건': n, '문장': s} for n, s in bad[:4]]}] if bad else []


def _names_and_limits(result):
    """답에 쓰는 요건 이름(짧은 이름·온 이름) → 결과들, 이름 → 기준 수. '전공필수'는 21학점·9과목 둘 다의 이름이라 큰 쪽."""
    names, limits = {}, {}
    for full, r in {str(r.get('요건') or ''): r for r in result.get('요건별') or []}.items():
        state = r.get('결과')
        short = _short_name(full)
        if short not in ('졸업 잔여', '교양 잔여'):
            names.setdefault(short, []).append(state)
        names.setdefault(full, [state])
        limit = re.search(r'\d+', str(r.get('기준') or ''))
        if limit:
            for n in {short, full}:
                limits[n] = max(limits.get(n, 0), int(limit[0]))
    return names, limits


def _without_this_term(answer):
    """'이번 학기 과목을 모두 마치면' 같은 말을 지운 답 — 가정한 문장으로 빠지지 않게."""
    return re.sub(
        r'(?:이번\s*학기|지금|현재)\S{0,2}\s*(?:(?:듣는|듣고\s*있는|수강하는|수강\s*중인)\s*)?(?:(?:모든\s*)?과목\S{0,3}\s*)?(?:(?:모두|다|까지)\s*)*(?:마치|마친|끝나|끝낸|통과|이수)\S*\s*(?:뒤|후)?(?:에|에는)?,?\s*',
        '',
        str(answer),
    )


def _rows_meant(name, clause, rows):
    """그 이름이 가리키는 요건들. '전공필수는 21학점을 모두'는 학점 요건, '전공필수 9과목을 모두'는 과목 요건."""
    own = [k for k in rows if k == name or k != '졸업학점' and _stem(k) == name]
    unit = re.search(
        r'\d\s*(학점|과목|영역)(?:을|를|이|가|은|는)?\s*(?:(?:모두|다|전부|이미)\s*)*(?:충족|만족|채)', clause
    )
    return [k for k in own if unit and k.endswith(unit[1])] or own


def _means_later(clause, answer):
    """이번 학기를 마친 뒤에 채워진다는 말인가. 앞에 '이번 학기까지 마치면'이 없는 '모두 충족했습니다'는 지금 이야기다."""
    if re.search(r'현재|지금까지|이미|벌써', str(answer)):
        return False
    said_now = (
        _PAST_MET.search(clause)
        and not _THIS_TERM.search(clause)
        and not _THIS_TERM.search(str(answer).split(clause[:20])[0])
    )
    return not said_now


_NO_JUDGMENT = [{'결론': '판정하지 않음', '요건별': []}]


def check(answer, grad, question, user=None, target=None, state=None, kg=None):
    """답에서 판정과 어긋난 말들 → 문제 목록. target: 질문 대상(본인 기록·규정·둘 다), state: 이 대화의 이수 내역.
    규정·다른 사람을 물은 질문에는 판정(grad)이 없지만 '그 친구도 졸업 요건을 모두 채웠습니다'는 정하지 않은 단정이라 본다."""
    if not grad and state:
        return verdict(answer, _NO_JUDGMENT)
    counted = _credits_after_more(user)
    return (
        verdict(answer, grad, user)
        + yes_can(answer, question, grad)
        + said_met(
            answer,
            grad,
            _asks_after_more(question, user) or bool(counted),
            _met_after(user, answer) | counted,
            (_lack_after(user) | _still_lack(answer, grad, state, kg)) - counted,
            (question, (user or {}).get('질문 풀이')),
        )
        + unjudged(answer, question, grad, user, target, kg)
    )


_COMPARED_WORDS = re.compile(r'기준|넘(?:었|습|지|는|어)|부족|모자라|충족|미달|채웠|채우')


def scope_line(text, grad, kg, t):
    """판정하지 않는 이수 내역을 기준과 견주기만 하고 판정이 아니라는 말을 빠뜨린 답이면 서비스 범위를 한 줄 덧붙인다. t: 질문 대상."""
    if not text or not grad or grad[0].get('결론') != '판정하지 않음':
        return text
    about_me = t in ('본인 기록', '둘 다') or (
        t == '규정'
        and re.search(
            r'(?:학생|현재|지금|이수하셨|이수했|들으셨)[^.\n]{0,60}(?:충족|채웠|채우셨|부족|모자|넘[었는어습])', text
        )
    )
    told = re.search(
        r'판정\S{0,2}\s*수행하지|판정하지|판정할\s*수\s*없|판정\S{0,2}\s*(?:안|않|못)|판정\s*대상이?\s*아', text
    )
    if not about_me or not _COMPARED_WORDS.search(text) or told:
        return text
    return text.rstrip() + '\n\n이 챗봇은 %s 단일전공 학생의 졸업 요건만 판정합니다. 위 숫자는 넣으신 이수 내역이 요건을 채웠는지 판정한 것이 아닙니다.' % (
        '%s학번 %s' % (kg.curriculum['연도'], kg.curriculum['학과'])
    )


def only_year(result):
    """판정하지 않는 까닭이 이전 학번이라는 것뿐인가(학과·편입·전과·다전공이 아님)."""
    scope = (result or {}).get('범위') or {}
    why = scope.get('판정하지 않는 이유') or []
    return (
        bool(why)
        and type(scope.get('입학연도')) is int
        and type(scope.get('기준 학번')) is int
        and scope['입학연도'] < scope['기준 학번']
        and all(re.match(r'\d{4}학번 — |적용 교육과정이 ', str(x)) for x in why)
    )


def actual_line(text, grad, kg, own):
    """이전 학번(own)이 청해서 자료 연도 기준으로 계산한 답에 '실제 적용 기준은 다를 수 있다'가 빠졌으면 한 줄 덧붙인다."""
    if (
        not text
        or not own
        or not grad
        or not re.search(r'충족|부족|남[았는은습]|기준|더\s*(?:들|이수|필요)|졸업|채[웠우워]', text)
        or grad[0].get('결론') == '판정하지 않음'
        or re.search(r'다를\s*수|다릅니다|%s\s*학번' % own, text)
    ):
        return text
    return (
        text.rstrip()
        + '\n\n%s 교육과정 기준으로 계산한 값이며, %s학번에게 실제로 적용되는 기준은 다를 수 있습니다.'
        % (kg.curriculum['연도'], own)
    )


def offer_line(text, grad, kg):
    """이전 학번이라 판정하지 않는다고 답했으면, 원하면 자료 연도 기준으로 계산해 준다고 한 줄 덧붙인다."""
    if (
        not text
        or not grad
        or grad[0].get('결론') != '판정하지 않음'
        or not only_year(grad[0])
        or not re.search(
            r'판정\S{0,2}\s*수행하지|판정하지|판정할\s*수\s*없|견주지|단일전공 학생의 졸업 요건만 판정', text
        )
        or re.search(r'기준으로\s*(?:계산|판정)해\s*(?:줘|달라)', text)
    ):
        return text
    return (
        text.rstrip()
        + '\n\n원하시면 "%s 기준으로 계산해 줘"라고 말씀해 주세요. 그 기준으로 계산해 드립니다.' % kg.curriculum['연도']
    )


def notice(withheld, grad, kg):
    """판정하지 않는 이수 내역이라 답을 막았으면, 값이 안 맞았다는 안내 대신 보여 줄 서비스 범위와 판정하지 않는 이유. 그 밖의 까닭으로 막았으면 None."""
    if (
        not withheld
        or not grad
        or grad[0].get('결론') != '판정하지 않음'
        or any(p.get('kind') not in (UNJUDGED, BEYOND) for p in withheld)
    ):
        return None
    scope = grad[0].get('범위') or {}
    why = scope.get('판정하지 않는 이유') or scope.get('확인하지 못한 전제') or []
    why = ' / '.join(str(x) for x in ([why] if isinstance(why, str) else why))
    offer = '"%s 기준으로 계산해 줘"라고 하시면 그 기준으로 계산해 드립니다. ' % kg.curriculum['연도']
    return '넣으신 이수 내역은 졸업 요건의 충족·부족을 판정하지 않습니다%s. %s들은 과목과 학점, %s의 기준은 따로 물어보시면 알려 드립니다.' % (
        ' (%s)' % why if why else '',
        offer if only_year(grad[0]) else '',
        kg.curriculum['이름'],
    )
