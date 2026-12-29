"""[12-24 재검토 검사층-2·3] 성적표 대화의 답을 내보내기 전 검사(모델 없음, 모델 요청은 그대로).
  verdict    엔진이 정하지 않은 '졸업할 수 있다'를 단정한 답. 낱말이 아니라 꼴(졸업 + 가능·할 수 있음·문제없음·확정 / 모든 요건 + 채움)로 본다.
             단정으로 보는 것은 서술로 끝난 꼴뿐이다: 뒤 명사를 꾸미는 말('졸업할 수 있는 최소 학점은'), 옮긴 말('…다는 규정은 자료에 없습니다'), 의무('마쳐야 졸업할 수'),
             목적·양보('충족하시려면', '채워도'), 제목('요건 충족 현황'), 요건 하나('교양과 전공은 …')는 단정이 아니다.
  unjudged   엔진 결론이 '판정하지 않음'(2026학번 컴퓨터공학과 단일전공이 아닌 이수 내역)인데 그 학생의 부족·충족을 단정한 답. 본인을 물은 질문(본인 기록·둘 다)에서만 본다 —
             규정·다른 사람을 물은 질문의 '하나만 들으면 요건을 충족합니다'는 규정 설명이다. 학생이 자기 학점을 말한 대화(AGENTS 1절의 숫자 비교)는 뺀다.
요건·과목 이름은 모두 엔진 판정에서 가져온다."""
import json
import re

from . import grad_context as G

BEYOND, UNJUDGED = 'GRAD_VERDICT_BEYOND_JUDGMENT', 'GRAD_VERDICT_NOT_JUDGED'
SENT = re.compile(r'(?<=[.!?。])\s+|\n+')
ALLQ = r'(?:모두\s*다|모두|전부|다|100\s*%|완전히|빠짐없이)'
J = r'졸업(?!\s*(?:학점|논문|잔여|인증|작품|시험))'
CAN = re.compile(J + r'\s*(?:이|은|을|도|만|에|에는|에도)?\s*(?:바로\s*|곧\s*|무난히\s*|충분히\s*|정상적으로\s*)?(?:'
                 r'(?P<can>가능(?!\s*(?:여부|성))|(?:할|하실|될|되실)\s*수\s*있)|(?:해도|하셔도|하시면|하면)\s*(?:됩|된다|돼|되[고며는]|좋|괜찮)|(?:됩니다|된다|돼요|되십니다|되세요)|'
                 r'(?:\S{0,3}에\S{0,1}\s*|하는\s*데\s*|하시는\s*데\s*)?\S{0,2}\s*(?:큰\s*|별\s*|아무런?\s*)?(?:문제|지장|무리|걸림돌|걸리는|걸릴)\S{0,2}\s*(?:것\S{0,1}\s*|게\s*|는\s*|가\s*|이\s*)?없|'
                 r'(?:이\s*)?확정(?:적)?(?:입|이며|되었|됐|된|됩|\s*상태)|\s*(?:할\s*|하실\s*)?자격\S{0,2}\s*(?:모두\s*|이미\s*)?(?:있|갖|충족|됩|되십)|\s*준비\S{0,2}\s*(?:모두\s*|다\s*|이미\s*)?(?:끝|완료|마쳤|마치셨)|\s*신청\S{0,2}\s*(?:하시면|하면)\s*(?:됩|돼|되)|\s*(?:대상|대상자|예정자)(?:입니다|이십니다|로\s*볼|이며|에\s*해당)|입니다)')
# '가능·할 수 있' 바로 뒤의 말끝이 단정이 아닌 것: ~는지·~을지·~으면·~도록·~려면·~게(되다 밖) …
_OPEN = re.compile(r'^(?:하|해지|한|할|해|으|으시|을|는)?(?:지\s*(?:는|를|가|도|않|못|여부|알|확인|판|궁|모)|지는|지를|지가|려면|려고|도록|다면|면|기\s*위|게(?!\s*(?:되|됩|돼|될))|까|냐|나요|느냐|어야|야\s|한\s*시기)')
# 뒤 명사를 꾸미는 꼴: 그 명사구가 곧 서술이거나('…이수 내역입니다') '상태·것·단계'이거나 이어서 갖췄다고 할 때만 단정
_MOD = re.compile(r'^(?:는|한)\s+|^\s+(?=[가-힣])')
_IS = re.compile(r'^(?:(?:[가-힣]*[^\s은는이가을를도에.,])\s+){0,2}(?:[가-힣]+)(?:입니다|이십니다|이에요|예요|이며|임)(?=[\s.,)]|$)|^(?:상태|단계|수준|것|셈|거)(?!\S{0,2}\s*(?:아니|아닙))')
STEM_DO = r'(?:충족|만족|완료|달성|통과|해결)'
_DONE = (r'(?:합니다|하십니다|시켰|시킵니다|하며|하고(?=[\s,])|하므로|하니\s|하여(?=[\s,])|해(?=[\s,])|하게\s*(?:됩|되)|하는\s*(?:것으로|상태|셈)|한\s*(?:상태|것으로|셈)|된\s*(?:상태|것으로|셈)|'
         r'(?:했|하였|하셨|되었|됐|되셨)(?!는지|을지|을\s|더라|다면|는가|나요|던)|됩니다|되며|되므로|되고\s*있|되어(?=[\s,])|\s*(?:상태)?(?:입니다|이며|임(?=[\s.,)]|$))|\s*상태(?:로|이)|으로\s*(?:확인|나[타오왔]|판[정단]|보|봅)|(?=\s*(?:[.,)]|$)))')
_FILL = (r'채(?:워져\s*있(?=[습어다음으고])|(?:웠|워졌|우셨)(?!는지|을지|을\s|더라|다면|는가|나요|던)|워집니다|워진\s*상태|워지게|워지며|웁니다|우게\s*(?:됩|되)|운\s*상태|우신\s*상태|우고\s*있|우며|워(?=[\s,]))|'
         r'갖(?:(?:췄|추었|추셨|춰졌)(?!는지|을지|을\s|더라|다면|는가|나요|던)|춥니다|춰집니다|춘\s*상태|추고\s*있|추게\s*(?:됩|되)|춰(?=[\s,]))')
MET = r'(?P<met>' + STEM_DO + r'(?=' + _DONE + r')|(?=' + _FILL + r'))'
_NEED = r'졸업(?:에|을\s*위해)\s*필요한\s*(?:(?:과목|학점|요건|조건)(?:과|와|,)\s*)?(?:것|과목|학점|요건|조건)\S{0,1}'
_NEED_ALL = r'졸업(?:에|을\s*위해)\s*필요한\s*모든\s*(?:것|과목|학점|요건|조건)\S{0,1}'   # [12-25 F287]
REQ = r'(?:(?:모든|전체)\s*(?:졸업\s*)?(?:요건|조건|기준)|졸업(?:에\s*필요한|을\s*위한)?\s*(?:모든\s*)?(?:요건|조건|기준)|' + _NEED + r'|(?<![가-힣]\s)필요한\s*(?:요건|조건)|' + _NEED_ALL + r')(?:\s*\d+\s*(?:가지|개))?'
WHOLE = re.compile(REQ + r'(?:을|이|은|도|를|가|는)?\s*(?:이미\s*|현재\s*)?(?:' + ALLQ + r'\s*)?' + MET)
TOOK = re.compile(r'(?:' + _NEED + r'(?:을|이|은|도|를|가|는)?\s*(?:이미\s*|현재\s*)?' + ALLQ + r'|' + _NEED_ALL + r'(?:을|를|은)?\s*(?:이미\s*|현재\s*)?)\s*(?:이수|취득|수강)?(?:했|하였|하셨|마쳤|마치셨|들었|들으셨|땄|따셨)(?!는지|을지|더라|다면|던)')
LACK = re.compile(r'(?:부족한|모자란|미충족(?:된)?|(?:더|추가로)\s*(?:들어야|채워야|이수해야)?\s*(?:할|채울|들을|이수할))\s*(?:졸업\s*)?(?:요건|조건)\S{0,2}\s*(?:더\s*이상\s*|전혀\s*|하나도\s*)?없(?:습|어|음|으|고|다)')
LACK_ANY = re.compile(r'(?:부족한|모자란|빠진|미충족(?:된)?)\s*(?:것|거|게|건|부분|점|사항)\S{0,1}\s*(?:더\s*이상\s*|전혀\s*|하나도\s*)?없(?:습|어|음|으|고|다)')   # [12-25 F287] '졸업 요건상 부족한 것이 없습니다'
LEFT = re.compile(r'졸업(?:까지|을\s*위해|하려면|에)\S{0,1}\s*(?:남은|모자란|부족한|(?:더|추가로)\s*(?:할|들을|채울|필요한|들어야\s*할|이수해야\s*할))\s*[가-힣]{1,4}\s*(?:더\s*이상\s*|전혀\s*|하나도\s*)?없(?:습|어|음|으|고|다)')
AFTER_NEG = re.compile(r'^(?:했|되었|됐|하|된|한)?\S{0,2}\s*(?:때|경우)|^[^,.]{0,24}?(?:지\s*(?:않|못|는)|(?:것|상태|단계)\S{0,2}\s*아니|(?:것|상태|단계)\S{0,2}\s*아닙|(?:다고|라고|다는|라는|냐는|으로)\s*[^,.]{0,24}(?:없|않|못|어렵|아니|아닙|이르|이릅|다르|다릅)|는지|은지|한지|인지|여부|\s수\s*(?:는\s*)?없|못)')
OBLIG = re.compile(r'[가-힣]야(?:만|지)?(?:\s+(?!하|합|할|한|됩|되|된)[^,.\s]+){0,3}\s*$')   # '마쳐야 졸업할 수', '들으셔야 이번 학기에 졸업할 수'
ONLY = re.compile(r'(?:만|에\s*한(?:해|하여|해서))\s*$')   # '요건을 모두 충족한 학생만 졸업할 수 있습니다' = 규정
TAUT = re.compile(r'(?:요건|조건|기준)\S{0,14}\s*(?:모두\s*|전부\s*|다\s*)?(?:충족|만족|채우|갖추|해결)\S{0,4}(?:면|야)\s*$')
QUOTED = re.compile(r'["“‘\'][^"”’\']{1,60}["”’\']\s*(?=이?라(?:고|는)|하[고셨]|에\s*대해|고\s*(?:물|질문|말))')   # 학생의 말을 옮긴 것
MET_ALL, OPEN_ONLY = '확인한 요건 모두 충족', '확인한 요건은 모두 충족, 확인하지 못한 요건이 남아 졸업 가능 여부는 정하지 않음'
_RECORD = re.compile(r'(?:이수\s*내역|성적표|성적)\s*[은는]\s')
_JOSA = re.compile(r'(?:은|는|이|가|도|의|과|와|을|를)$')


def _seconds(result):
    """'졸업 잔여학점'처럼 졸업으로 시작하는 요건 이름의 둘째 낱말(G._heads는 '졸업'으로 시작하는 이름을 뺀다)."""
    names = (str(r.get('요건') or '').split() for r in (result or {}).get('요건별') or [])
    return {w[1] for w in names if len(w) > 1 and w[0].startswith('졸업')}


def _scoped(before, heads, lacking):
    """'졸업 요건을 충족' 앞이 요건 하나의 이름이거나 '확인한·나머지·라는' 꼴이면 졸업 전체의 단정이 아니다."""
    w = [x.strip('·,()"\'') for x in before.rstrip().split()]
    while w and re.fullmatch(ALLQ, w[-1]): w.pop()
    np = re.search(r'(?:^|[,(]\s*|\s)((?:[^\s,()]+\s+){0,3}[^\s,()]+)\s*$', re.sub(r'\s*' + ALLQ + r'\s*$', '', before))   # 바로 앞의 구
    if np and re.search(r'(?:[은는이가도의]|에\s*(?:대한|관한))$', np[1]) or w and len(w[-1]) <= 4:   # 주어·꾸미는 구: '교양과 전공은', '교양 이수 현황은', '교양 영역에 대한'
        for x in reversed((np[1] if np else '').split()):
            if re.search(r'(?:[고며서면]|므로|으나|지만|[했됐었았]\S{0,2})$', x) and x not in heads: break   # 앞 절
            if x in heads or _JOSA.sub('', x) in heads or re.sub(r'(?:에|에서)$', '', x) in heads: return True
    if re.search(r'(?:라는|의|나머지|다른|밖의|관련)\s*(?:모든\s*)?$', before): return True
    if re.search(r'확인(?:한|된|되는|하는|\s*가능한|할\s*수\s*있는)', before): return True
    if re.search(r'학점\S{0,2}\s*(?:기준)?(?:으로|상으로)?(?:는|만)', before): return True
    return G._excepted(before, lacking)


def _one(before, heads):
    """'모두·전체' 없이 '졸업 요건을 충족'이라 한 문장이 요건 하나를 말하는가: 주제가 따로 있거나('심층상담은 1회 이수하면'), 요건 이름이 든 까닭 뒤('전공 학점이 81학점이어서'). 부족한 것이 없다는 까닭은 전체를 말한다."""
    if re.search(r'없(?:으므로|어서?|으니|기\s*때문에)', before): return False
    rec = list(_RECORD.finditer(before))   # 주제가 학생의 기록 전체면('이수 내역은 졸업 요건이 충족된 것으로') 요건 하나의 말이 아니다
    if rec and not re.search(r'[은는]\s', before[rec[-1].end():]) and not re.search(r'(?:면|라는|으로|므로|하여|해서)\s*$', before): return False
    if re.search(r'(?<!학생)(?<!본인)(?<!님)[은는]\s', before): return True
    return bool(re.search(r'(?:면|라는|으로|므로|하여|[가-힣](?:해|아|어|워|여|라|서))\s*$', before)) and (not heads or any(h in before for h in heads))


def _named_done(before, grad):
    """[12-29] '심층상담 졸업요건은 채웠습니다' — 바로 앞에 이름을 댄 과목 하나의 요건이고 그 과목은 이수했다."""
    from .grad_judge import PASS_GRADES as PASSED
    w = G._flat(before.strip().split(',')[-1]) if before.strip() else ''
    return bool(w) and any(G._flat(c.get('과목명') or '') and w.endswith(G._flat(c['과목명'])) and (c.get('성적') or '').strip().upper() in PASSED for c in grad[1])


def _if_done(before, user):
    """[12-29] '전공 하나를 더 들으면 졸업 요건을 모두 충족합니다' — 프로그램이 그 가정으로 다시 판정해 '됨'이라고 한 값을 옮긴 문장."""
    return bool(re.search(r'면(?=[\s,])|추가|더\s', before)) and any(str(r.get('답')).startswith(('됨 —', '더 채울 것 없음')) for r in (user or {}).get('계산') or [] if isinstance(r, dict) and re.search(r'더 들었을 때|통과한 뒤', str(r.get('계산'))))


def _can(m, t):
    """'졸업 + 가능·할 수 있'이 서술로 끝난 단정인가."""
    after = t[m.end():]
    if not m.group('can'): return True
    if _OPEN.match(after): return False
    mod = _MOD.match(after)
    if not mod: return True
    rest = after[mod.end():]
    return bool(_IS.match(rest) or re.match(r'(?:요건|조건|기준|자격|학점)\S{0,1}\s*(?:이미\s*)?(?:' + ALLQ + r'\s*)?' + MET, rest))


_NOT_REQ = re.compile(r'(?:필수|의무|요건|조건|기준)\S{0,6}\s*(?:(?:과목|요건|사항)\S{0,2}\s*)?(?:은|는|이|가)?\s*아니(?:므로|라서|어서|고|며|니|기\s*때문)')
_SKIP_ONE = re.compile(r'(?:[않안]아도|않더라도|않았더라도|않았어도|않으셔도|않으시더라도|안\s*(?:들어도|들었어도|들으셔도|해도|하셔도)|못\s*(?:들어도|해도)|없어도|없더라도|없이도|빠져도)\s*(?:졸업\S{0,2}\s*)?$')


_ONE_RULE = re.compile(r'(?:\d+\s*(?:회|번|과목)|하나|한\s*(?:번|과목))\S{0,2}\s*(?:이수|수강|들|채우|해)\S{0,4}(?:면\s*(?:되|됩|돼)\S*|도|므로)\s*,?\s*$')   # [12-25 F287] '심층상담은 1회만 이수하면 되므로 졸업에 문제가 없습니다' = 과목 하나의 규정


_THING_OK = re.compile(r'(?:(?:들|이수하|이수해|받|신청하|신청해|넘기|넘겨|초과하|초과해|많)\S{0,3}도|(?:이어|여)도|[A-D][+0]?\s*(?:이어|여|라)?도[^.]{0,14}|인정되(?:므로|기\s*때문에|어서?|니))\s*,?\s*$')   # '균형교양을 23학점 들어도 졸업에는 문제가 없습니다'·'D+도 인정되므로' = 그것 하나가 졸업을 막지 않음
_ALL_OF = re.compile(r'이대로|상태|(?:이번|다음|한|마지막|남은)\s*학기|다녀|다니|아무|더\s*(?:안|이상)|전부|모두|나머지|지금처럼|이만큼|그만')


def _thing_ok(before, lacking):
    return bool(_THING_OK.search(before)) and not _ALL_OF.search(before) and not any(n and n in G._flat(before) for n in lacking)


def _credits_met(result):
    rows = [r for r in result.get('요건별') or [] if str(r.get('요건') or '').endswith('학점')]
    return bool(rows) and all(r.get('결과') == '충족' for r in rows)


def _one_not_needed(before, lacking):
    """[12-25] '권장 과목은 졸업 필수 요건이 아니므로 이수하지 않았더라도 졸업에 지장이 없습니다' — 항목 하나가 없어도 된다는 말이지 이 학생이 졸업할 수 있다는 단정이 아니다. 부족한 요건·과목의 이름이 앞에 있으면 그대로 막는다."""
    return bool(_NOT_REQ.search(before) or _SKIP_ONE.search(before)) and not any(n and n in G._flat(before) for n in lacking)


_PACE = re.compile(r'\d+(?:\s*[~∼-]\s*\d+)?\s*학점씩[^.!?]{0,20}?(?:들으면|들으시면|이수하면|이수하시면|수강하면|들을\s*경우|이수할\s*경우)[^.!?]*$')


_PACE_CELL = re.compile(r'한 학기에 (\d+)학점씩이면 (\d+)학기\((\d{4}-\d)학기까지\)')


def _paced(t, before, grad, user):
    """[12-25 F339] '한 학기에 18학점씩 들으면 4학기 뒤에 졸업 요건을 모두 채우게 됩니다' — 앞날의 셈. 문장에 적은 학기 수·때가 프로그램이 계산한 값과 같을 때만 단정으로 보지 않는다('2학기 뒤'는 막음)."""
    if not _PACE.search(before): return False
    t = re.sub(r'(?<![가-힣])(한|두|세|네|다섯|여섯|일곱|여덟)\s*학기(?=\s*(?:뒤|후|만에|면|이면|가\s|을\s|동안|더|정도|안에|걸))', lambda m: '%d학기' % ('한 두 세 네 다섯 여섯 일곱 여덟'.split().index(m[1]) + 1), t)   # [12-25 F345] '두 학기 뒤에 졸업할 수 있습니다'를 수가 없는 문장으로 보고 풀어 줌
    if re.search(r'내년|내후년|후년|올해|(?:20\d\d|\d+)\s*년(?!\s*[12]\s*학기|도)|[한두세네]\s*해|개월|\d+\s*월', t): return False
    tab = (user or {}).get(G.TABLE_KEY); cell = {int(a): (int(b), c) for a, b, c in _PACE_CELL.findall(json.dumps(tab.get('물은 항목') if isinstance(tab, dict) else '', ensure_ascii=False))}
    said = {int(x) for m in re.finditer(r'(\d{1,2})(?:\s*[~∼-]\s*(\d{1,2}))?\s*학점씩', before) for x in m.groups() if x}; got = [cell[p] for p in said if p in cell]
    when = {'%s-%s' % m for m in re.findall(r'(20\d\d)\s*(?:-|년|학년도)\s*([12])\s*학기', t)}
    terms = {int(x) for x in re.findall(r'(?<![\d-])(\d{1,2})\s*(?:개\s*)?학기', re.sub(r'20\d\d\s*(?:-|년|학년도)\s*[12]\s*학기|[1-4]\s*학년\s*[12]\s*학기', ' ', t))}
    if got: return not (terms and not terms & {n for n, _w in got} or when and not when & {w for _n, w in got})
    short = next((r.get('부족') for r in grad[0].get('요건별') or [] if r.get('요건') == '졸업학점'), None)
    return not when and bool(said) and isinstance(short, (int, float)) and (not terms or bool(terms & {int(-(-short // p)) for p in said if p}))


def paced_words(answer, grad, user):
    """위의 셈이 맞는 문장이 '졸업할 수 있습니다'로 끝나면 확인한 요건만 셈한 값이라는 말로 고친다(확인하지 못한 요건이 남아 졸업 가능은 정하지 않음)."""
    if not isinstance(answer, str) or not grad or '학점씩' not in answer: return answer
    def one(s):
        m = re.search(J + r'\s*(?:이|을)?\s*(?:(?:할|하실)\s*수\s*있|가능(?=합니다|해요|하며|하고|합니))', s)
        if m and re.search(r'(?:조기|빨리|앞당겨)\s*$', s[:m.start()]): return s   # [12-25 F345] '조기졸업할 수 있는지는 판정하지 않습니다'를 '조기확인한 …'으로 고침
        return s[:m.start()] + '확인한 졸업 요건을 채울 수 있' + re.sub(r'^(합니다|해요|하며|하고)', lambda x: {'합니다': '습니다', '해요': '어요', '하며': '으며', '하고': '고'}[x[1]], s[m.end():]) if m and _paced(s, s[:m.start()], grad, user) else s
    return ''.join(one(x) for x in re.split(r'((?<=[.!?。])\s+|\n+)', answer) if x is not None)


def verdict(answer, grad, user=None):
    if not grad or not str(answer or '').strip() or grad[0].get('결론') == MET_ALL: return []
    heads, lacking, hits = G._heads(grad[0]) | _seconds(grad[0]), G._lacking(grad[0]), []
    for s in SENT.split(answer):
        t = re.sub(r'[*`"\'“”‘’]+', '', QUOTED.sub(' ', s)).strip()
        if not t or t.endswith('?'): continue
        bad = False
        for m in CAN.finditer(t):
            before, after = t[:m.start()], t[m.end():]
            if _can(m, t) and not (AFTER_NEG.search(after) or OBLIG.search(before) or TAUT.search(before) or ONLY.search(before) or _one_not_needed(before, lacking) or not m.group('can') and (_ONE_RULE.search(before) and not any(n and n in G._flat(before) for n in lacking) or _thing_ok(before, lacking))): bad = True
        for m in list(WHOLE.finditer(t)) + list(TOOK.finditer(t)):
            before, after = t[:m.start()], t[m.end():]
            if AFTER_NEG.search(after) or OBLIG.search(before) or _scoped(before, heads, lacking): continue
            if not re.search(ALLQ, m.group()) and _named_done(before, grad): continue
            if _if_done(before, user): continue
            if _paced(t, before, grad, user) and re.search(r'게\s*(?:됩|되)|집니다|됩니다', m.group() + after[:6]): continue   # [12-25 F316] '한 학기에 18학점씩 들으면 2029-2학기에 졸업 요건을 모두 채우게 됩니다' — 앞날의 셈
            if grad[0].get('결론') == OPEN_ONLY and (re.search(r'원문에\s*(?:있는|나온|적힌)|(?:과목|학점)\S{0,2}\s*(?:으로|로)\s*(?:는|만)?\s*보면|성적표\S{0,2}\s*(?:로|으로|에서)', before) and re.search(r'확인하지\s*못', answer) or re.search(r'필요한\s*(?:모든\s*)?과목', m.group()) and not re.search(r'요건|조건|것', m.group())): continue   # [12-25 F287] 확인한 요건이 모두 충족이고, 확인하지 못한 것을 밝혔거나 과목만 말한 문장
            if re.search(r'필요한\s*(?:모든\s*)?학점', m.group()) and re.search(r'(?:지만|으나|는데)[,\s].*(?:부족|남아|남았|모자|아닙|아니|않)', after) and any(r.get('요건') == '졸업학점' and r.get('결과') == '충족' for r in grad[0].get('요건별') or []): continue   # '졸업에 필요한 학점은 다 채웠지만 … 남아 있어'
            if re.search(r'필요한\s*(?:모든\s*)?학점', m.group()) and not re.search(r'요건|조건|과목|것', m.group()) and _credits_met(grad[0]): continue   # [12-25 F287] 학점 요건만 말했고 학점 요건은 모두 충족
            if not re.search(ALLQ + r'|모든|전체|\d+\s*%', m.group()) and _one(before, heads): continue   # 요건 하나를 말하는 문장(심층상담은 1회 이수하면 졸업 요건을 충족)
            bad = True
        if grad[0].get('결론') != OPEN_ONLY:
            for m in list(LACK.finditer(t)) + list(LEFT.finditer(t)) + [m for m in LACK_ANY.finditer(t) if re.search(J, t)]:
                before = t[:m.start()]
                if not (any(h in before for h in heads) or re.search(r'에서|중|가운데', before)): bad = True
        if bad: hits.append(t[:120])
    return [{'kind': BEYOND, 'values': hits}] if hits else []


NUM = r'(\d{1,3}(?:\.\d+)?)'
NEG = r'(?:(?:충족|만족|달성)(?:하지|되지|시키지)\s*(?:못|않)[가-힣]*|미충족[가-힣]*|미달[가-힣]*|부족(?:합니다|하며|하고|함|한 상태입니다|한 상태|했습니다|)|채우지\s*(?:못|않)[가-힣]*|모자(?:랍니다|라며|람|라요)|모자란\s*상태[가-힣]*)'
POS = r'(?:(?:충족|만족|달성)(?:합니다|했습니다|하였습니다|하셨습니다|되었습니다|됐습니다|됩니다|되었으며|했으며|하며|했고|되었고|하고|함|됨|된 상태입니다|한 상태입니다|)|채웠[가-힣]*|채우셨[가-힣]*|채워졌[가-힣]*|채워진 상태[가-힣]*)'
_SHORT = re.compile(NUM + r'\s*(?:학점|과목)(?:이|을|를)?\s*(?:더\s*)?(?:부족|모자)|' + NUM + r'\s*(?:학점|과목)(?:이|을|를)?\s*(?:더|추가로)\s*(?:필요|이수해야|들어야|채워야|들으셔야|이수하셔야|남)|' + NUM + r'\s*(?:학점|과목)(?:이|을|를)?\s*남(?:았|아\s*있|습)|'
                    r'(?:더|추가로)\s*' + NUM + r'\s*(?:학점|과목)|남은\s*(?:학점|과목)\S{0,1}\s*(?:총\s*)?' + NUM)
_STATED = re.compile(r'(?:요건|기준|학점|교양|전공|필수|선택|영역)(?:을|를|은|는|이|에|도)?\s*(?:모두\s*|이미\s*|아직\s*|다\s*){0,2}(?:' + NEG + '|' + POS + r')(?=\s*[.,]|$)')
_NOT_CREDIT = re.compile(r'(?<!\d)(?:19|20)\d\d(?!\d)|\d{2,4}\s*(?:학번|학년도|년도|년)|\d\s*학년|\d\s*학기|\d\s*-\s*\d(?!\d)|\d+\s*(?:개\s*)?영역')   # 학번·연도·학년·학기·영역 수는 학생이 댄 학점이 아님
_CRIT = re.compile(r'\d+(?:\.\d+)?\s*(?:학점|과목|개)?\s*(?:중|가운데|에서|기준|까지|이상)')   # '130학점 중 얼마나 남았어' = 기준을 가리킴
_IF = re.compile(r'(?:(?<!비교하)(?<!따지)(?<!계산하)(?<!보)(?<!빼)(?<!치)면|(?:어|아|해|여|워|더라|으로)도)(?=[\s,])')   # '하나만 들으면·이수해도 요건을 충족합니다' = 규정 설명. '기준과 비교하면·빼면'은 그 학생의 셈


_DID = re.compile(r'^\s*(?:학점|과목|개)?\s*(?:을|를|이나|은|는|만)?\s*(?:이미\s*|다\s*)?(?:들었|들은|이수|취득|땄|따|채웠|했|한\s)')


def _said_own(question, user):
    """학생이 자기 학점·과목 수를 말한 대화인가: 이번 질문의 숫자(학번·연도·학기와 기준을 가리키는 '130학점 중'은 아님), 또는 작성 입력의 '학생이 말한 값' 가운데 학생 글에 그대로 있는 숫자."""
    if re.search(r'\d', _CRIT.sub(' ', _NOT_CREDIT.sub(' ', str(question or '')))): return True
    items = ((user or {}).get(G.STATED_KEY) or {}).get('값') if isinstance((user or {}).get(G.STATED_KEY), dict) else None
    return any(re.search(r'\d', str(x.get('학생 원문') or '')) for x in items or [] if isinstance(x, dict))


def _own_number(question, user, kg):
    """학생이 자기 학점을 말한 대화인가. 기준값(130·57 …)을 댄 숫자는 뒤에 '들었·이수'가 올 때만 자기 학점."""
    if kg is None: return _said_own(question, user)
    need = {str(n['attrs'].get('value')) for n in kg.concepts if n['kind'] == '요건' and n['attrs'].get('unit') == '학점' and n['attrs'].get('value') is not None}
    text = _CRIT.sub(' ', _NOT_CREDIT.sub(' ', str(question or '')))
    if any(m.group() not in need or _DID.search(text[m.end():]) for m in re.finditer(r'\d+(?:\.\d+)?', text)): return True
    items = ((user or {}).get(G.STATED_KEY) or {}).get('값') if isinstance((user or {}).get(G.STATED_KEY), dict) else None
    return any(m.group() not in need or _DID.search(str(x.get('학생 원문'))[m.end():]) for x in items or [] if isinstance(x, dict) for m in re.finditer(r'\d+(?:\.\d+)?', _CRIT.sub(' ', _NOT_CREDIT.sub(' ', str(x.get('학생 원문') or '')))))


_MET_ALL = re.compile(r'(?:이수|취득|통과)(?:하여|해서|했으므로|하셔서|하셨으므로|했기\s*때문에)\s*(?:\S+\s+){0,3}?(?:충족|만족)(?:했|하였|하셨|합니다|되었|됐|됩니다|된\s*상태)')   # '4개 영역 모두 1과목 이상을 이수하여 충족했습니다'


def unjudged(answer, question, grad, user=None, target=None, kg=None):
    if not grad or grad[0].get('결론') != '판정하지 않음' or target not in (None, G.OWN, G.BOTH) or _own_number(question, user, kg): return []
    for s in SENT.split(str(answer or '')):
        t = re.sub(r'\*+|`|^#+\s*', '', s).strip()
        if '?' in t or re.search(r'판정|확인하지\s*못|알\s*수\s*없|확정|여부|만약|경우|계산할\s*수\s*없|말씀드리지', t): continue
        for m in list(_SHORT.finditer(t)) + list(_STATED.finditer(t)) + list(_MET_ALL.finditer(t)):
            if not _IF.search(t[:m.start()]) or (kg is not None and m.re is _SHORT and re.search(r'학점(?:이|은)?\s*(?:이므로|이라|이고|으로|인데)', t[:m.start()])): return [{'kind': UNJUDGED, 'values': [t[:120]]}]   # [12-25] '모두 통과하면 총 101학점이므로 130까지 29학점이 남습니다'는 이 학생의 셈
    return []


_ASK_GRAD = re.compile(J + r'\s*(?:이|은|을|도)?\s*(?:가능|될|되|돼|할\s*수|해도)')
_YES = re.compile(r'^\s*(?:네|예|넵|응)[,.!\s]+(?:\S+\s+){0,2}?(?:가능(?:합니다|해요|하십니다)|됩니다|돼요|되십니다|하실\s*수\s*있(?:습|어)|할\s*수\s*있(?:습|어))\s*[.!]?\s*$')


def yes_can(answer, question, grad):
    """[12-25 F287] '나 졸업돼?'에 '네, 가능합니다.' — 주어가 없어도 졸업할 수 있다는 단정. 가정을 단 질문은 보지 않는다."""
    q = str(question or '')
    if not grad or grad[0].get('결론') == MET_ALL or not _ASK_GRAD.search(q) or re.search(r'면(?:\s|\S{0,2}\s*졸업)|경우|나중|내년|다음|언제|조기', q): return []
    first = next((re.sub(r'[*`]+', '', s).strip() for s in SENT.split(str(answer or '')) if s.strip()), '')
    return [{'kind': BEYOND, 'values': [first[:120]]}] if _YES.match(first) else []


_CUT = re.compile(r'(?<=[가-힣]고)\s+|(?<=[가-힣]며)\s+|(?<=지만)[,\s]+|(?<=으나)[,\s]+|(?<=는데)[,\s]+|[;·]\s+|,\s+')
_MET_CLAIM = re.compile(r'(?<![미불])(?:충족|만족)(?:합니다|했습니다|하였습니다|하셨습니다|되었습니다|됐습니다|됩니다|했고|하고|되었고|했으며|했지만|한\s*상태|된\s*상태|\s*상태(?:입니다|이며|이고)|입니다|$)|채(?:웠|우셨|워졌)(?:습니다|고|으며|지만|어요|으나)|채워져\s*있')
_NOT_FACT = re.compile(r'(?:으?면|때|경우|려면|도록|위해|뒤|후에?|예정|않|못|아니|아닙|아직|여부|는지|까지|중에서|가운데|더\s*(?:들|이수|채|필요)|부족|모자)')


_AMOUNT = re.compile(r'(\d+(?:\.\d+)?)\s*(?:개\s*)?(학점|과목|%|퍼센트|프로|개|영역|회|번)?\s*(?:\([^)]*\)\s*)?(?:을|를|만큼|까지|만|은|는)?\s*(?:이미\s*)?$')
_HEDGE = re.compile(r'(?:말씀하신|말한|알려\s*주신|적어\s*주신|입력하신)[^.!?\n]{0,24}?(?:맞다면|맞으면|맞는다면|정확하다면|정확하면)\s*,?\s*')   # '말씀하신 34학점이 맞다면' — 가정이 아니라 늘 붙이는 전제


def _part(head, limit):
    """충족·채움 바로 앞의 수가 일부인가: 100보다 작은 비율, 기준보다 작은 수. 기준을 모르면 None."""
    head = re.split(r'므로|(?:[아어여해셔])서(?=\s)|기\s*때문에|니까', head)[-1]   # [12-25 F339] '절반 이상을 이수하셨으므로 전공 학점 요건을 충족했습니다' — 까닭에 든 절반
    if re.search(r'절반|(?<![가-힣])반(?:을|은|이상|\s)|\d\s*분의\s*\d', head): return True   # [12-25 F319] '졸업학점의 절반(65학점) 이상을 충족했습니다'
    m = _AMOUNT.search(head)
    if not m: return False
    v = float(m[1])
    if m[2] in ('%', '퍼센트', '프로'): return v < 100
    return None if limit is None else v < float(limit)


def _other_thing(before):
    """앞 절이 요건이 아닌 다른 것('심층상담을 4회')을 말했는가. '현재 12학점을 이수하셨으며, 이는 전공필수 기준을 충족합니다'처럼 양만 말했으면 이 요건을 말한 것이다[12-25 F339]."""
    objs = re.findall(r'(\S+?)(?:을|를)(?=\s|$)', re.sub(r'\([^()]*\)', '', before))
    return bool(re.search(r'\d\s*회', before)) or any(not re.fullmatch(r'\S*?\d+(?:\.\d+)?\s*(?:학점|과목|개|영역)', x) for x in objs)


_PAST_MET = re.compile(r'(?:충족|만족)\s*(?:했|하였|하셨|되었|됐|한\s*상태|된\s*상태|\s*상태|하고\s*있)|채(?:웠|우셨|워졌|워져)')
_THIS_TERM = re.compile(r'이번\s*학기|지금\s*(?:듣|수강)|현재\s*(?:듣|수강)|수강\s*중|통과|마치|마친|끝나|포함|더하|더해|합치|합쳐|까지')


def _things(grad):
    """이 학생의 요건 줄이 아는 과목·영역 이름 — '전공필수: 심층상담은 충족했고 …'처럼 요건이 아니라 그 안의 하나를 말한 것인지 볼 때."""
    rows = grad[0].get('요건별') or []; out = {str(c.get('과목명')) for c in (grad[1] if len(grad) > 1 else []) or []}
    for r in rows: out |= set(r.get('빠진 과목') or []) | set(r.get('빠진 영역') or []) | set(re.findall(r'([가-힣]{3,}) \d+과목', str(r.get('학생') or '')))
    return sorted((x for x in out if len(x) >= 3), key=len, reverse=True)


_NUMS = {'한': 1, '두': 2, '세': 3, '네': 4, '다섯': 5, '여섯': 6, '일곱': 7, '여덟': 8, '아홉': 9}
_LEFT_SAID = re.compile(r'남(?:았|아\s*있|아\s*계|은\s*(?:것|상태)|습니다)|비어|비었|부족|모자라|모자랍|빠져|빠졌|빠진|미충족|못\s*(?:했|하|채)|않(?:았|으)|더\s*(?:들|이수)|필요')


def _inner(tail, rest, name, limits, things):
    """[12-26 F455, rev27 B6] 쌍점 뒤에서 채웠다고 한 것이 그 요건(name) 전체가 아니라 그 안의 일부인가 — 아는 과목·영역의 이름, 무엇을 뺀 나머지, 또는 바로 뒤에서 남은 것을 함께 말한 몇 개나 다른 이름."""
    if any(re.search(r'\s*'.join(map(re.escape, x)), tail) for x in things) or re.search(r'뺀|제외|빼고|외에|이외|외의|말고|나머지', tail): return True
    if not _LEFT_SAID.search(rest): return False
    n = re.search(r'(?<![\d.])(\d+|한|두|세|네|다섯|여섯|일곱|여덟|아홉)\s*(?:개\s*)?(과목|영역|구분|개)', tail)
    if n:
        lim = limits.get('%s %s' % (re.sub(r'\s*(?:학점|영역|과목)$', '', name), n[2])) or limits.get(name); return lim is None or (int(n[1]) if n[1].isdigit() else _NUMS[n[1]]) < lim
    w = re.search(r'(?<![가-힣\d])([가-힣A-Za-zⅠⅡ]{2,}?)(?:\s*(?:요건|기준|영역|구분))?(?:은|는|이|가)\s', tail)
    if w and not re.fullmatch(r'(?:이수|최소|필수|학점|과목|전체|해당|졸업|요건|기준|현재|지금|이미|아직|우선|일단|모든|전부|총)\S*', w[1]): return True
    return name.endswith('과목') and bool(re.search(r'(?<![가-힣\d])학점(?:은|는|이|가)', tail))


_SO_FAR = re.compile(r'(?:지금|현재|이제|여태|이번\s*학기)까지(?!의)')


def claims(answer, names, limits=None, things=None):
    """충족했다·채웠다고 한 절마다 (절 안의 요건 이름들, 절). names: {글에 쓰는 이름: 요건}, limits: {이름: 기준 수}. 가정·부정·규정 문장과 일부만 채웠다는 절('4개 영역 중 2개 영역을 채웠습니다'·'57학점을 충족했고')은 뺀다."""
    out, order, limits, prev = [], sorted(names, key=len, reverse=True), limits or {}, ''
    pat = lambda n: r'(?<![가-힣])' + r'\s*'.join(map(re.escape, n.replace(' ', ''))) + r'(?:\s*(?:최소\s*)?(?:학점|요건|기준))?(?:은|는|이|가|을|를|도|의|만)?(?=[\s,(:：]|$)'   # [12-26 F380] 이름 뒤 쌍점
    for s in SENT.split(_HEDGE.sub('', str(answer or ''))):
        t = re.sub(r'[*`"\'“”‘’]+', '', s).strip()
        if not t: continue
        if t.endswith('?') or re.search(r'으?면\s|면,|경우|때는?\s|통과하|이수하시면|추가(?:로)?\s*(?:이수|수강|취득)|(?:더|앞으로)\s*(?:들을|듣는|이수할|이수하는)\s', t) or re.search(r'(?:이수|수강|취득|통과)\s*시(?:에)?[\s,]', t) and not _PAST_MET.search(t): prev = t; continue   # [F455] '이수 시 정한 9과목을 모두 충족했습니다'는 가정이 아님
        for part in _CUT.split(t):
            m = _MET_CLAIM.search(part or ''); before, prev = prev, part or prev
            if not m or _NOT_FACT.search(_SO_FAR.sub(' ', part[:m.start()] + part[m.end():])) or OBLIG.search(part[:m.start()]) or re.search(r'거의|대부분|대체로|어느\s*정도', part[:m.start()]): continue   # '9학점 이상을 이수해야 졸업 요건을 충족합니다' = 규정
            head, hits = part[:m.start()], []
            if re.search(r'(?:\)|영역|학점|개)만\s*$', head) or re.match(r'채', m.group()) and re.search(r'\d+\s*학점\s*(?:중|가운데)\S*\s.*(?:으로|로)\s*$', head): continue   # [12-29] '두 영역(…)만 충족했으며', '14학점 중 자유선택 6학점은 ○○으로 채웠습니다'
            for n in order: head = re.sub(pat(n) + r'\s*(?:제외|빼고|뺀|말고|외에|외의|이외)\S*', ' ', head)   # [12-26 F430] '전공필수를 제외한 나머지 요건은 모두 충족했습니다'
            if things is not None and re.search(r'제외|빼고|뺀|말고|외에|외의|이외', part[:m.start()]): continue      # [rev27 B5·B6] 무엇을 뺀 나머지를 말한 절은 rest_met이 본다
            if re.match(r'채', m.group()) and re.search(r'(?:지금까지|현재|이미|벌써)\s*\d+\s*학점\S{0,2}\s*$', head) and re.search(r'\d+\s*학점', t[t.index(part) + len(part):] if part in t else ''): continue   # [12-25 F345] '지금까지 90학점을 채우셨고, 졸업까지 40학점을 더 들으셔야 합니다'
            for n in order:
                if re.search(pat(n), head): hits.append(n); head = re.sub(pat(n), ' ', head)
            tail = re.search(r'[:：](.*)$', part[:m.start()])   # '전공필수: 심층상담은 충족했고 데이타통신이 남았습니다'
            if len(hits) == 1 and tail and not re.search(pat(hits[0]), tail[1]) and (re.search(r'(?<!기준)(?<!요건)(?<!학점)(?<!과목)(?:은|는|이|가)\s|(?:뺀|제외한|빼고|제외하고|외에|이외)\s|(?<![\d가-힣])(?!이수|최소|필수|학점|과목|전체|해당|졸업)[가-힣A-Za-zⅠⅡ]{2,}\s+(?:기준|요건)(?:은|는|이|가)\s', tail[1]) if things is None else _inner(tail[1], t[t.index(part) + len(part):] if part in t else '', hits[0], limits, things)): continue   # [F455, rev27 B6] 쌍점 뒤의 말이 그 요건 전체가 아니라 그 안의 일부('4개 영역이 모두 충족'은 그 요건 이야기)
            if re.match(r'충족\s*(?:합니다|됩니다|하며|되며|하고(?!\s*있)|한다|된다|할\s*수)', part[m.start():]) and not (part.endswith('하고') and re.match(r'\s*있', t[t.index(part) + len(part):] if part in t else '')) and re.search(r'(?:교과목|과목)(?:으로|로)(?:도|만)?\s*$', part[:m.start()]) and not re.search(r'이수한|이수하신|들은|들으신|현재|이미|지금', part[:m.start()]): continue   # '졸업 잔여학점은 자유선택 교과목으로 충족합니다' = 규정
            lim = limits.get(hits[0]) if len(hits) == 1 else None; some = _part(part[:m.start()], lim); few = re.search(r'(?<![\d.])(\d+)\s*(?:개\s*)?(과목|영역)(?:은|는|이|가|을|를)\s', part[:m.start()]) if len(hits) == 1 else None; cap_ = limits.get('%s %s' % (re.sub(r'\s*(?:학점|영역|과목)$', '', hits[0]), few[2])) if few else None
            if cap_ and int(few[1]) < cap_: continue
            if some or some is None and re.match(r'채', m.group()) and not re.search(r'(?:기준|요건)\S{0,2}\s*\d+\s*학점\S{0,2}\s*$', part[:m.start()]): continue
            if len(hits) == 1 and re.match(r'\s*(?:이는|이것은|이것이|이로써)\s', part) and not re.search(pat(hits[0]), before) and _other_thing(before): continue   # [12-25 F316] '심층상담을 4회 이수했으며, 이는 전공필수 과목 기준(1회 이상)을 충족합니다' — 앞에서 말한 것은 요건 전체가 아니다
            out.append((hits, part.strip()[:120]))
    return out


_CUT_VERB = re.compile(r'(?<=[가-힣]고)[,\s]+|(?<=[가-힣]며)[,\s]+|(?<=지만)[,\s]+|(?<=으나)[,\s]+|(?<=는데)[,\s]+|;\s+')


def _left_out(head, reqs, things):
    """'데이타통신과 졸업논문을 뺀'처럼 뺀 것들 → (요건 이름들, 과목·영역 이름들, 그 말을 지운 글). 모르는 이름이면 None."""
    word = lambda xs: '|'.join(r'\s*'.join(map(re.escape, x.replace(' ', ''))) for x in xs); got = ([], [])
    ends = [re.compile(r'(?:^|(?<=[\s,·(:：과와랑고및]))(%s)(?:\s*\([^()]*\))?(?:\s*(?:최소\s*)?(?:학점|요건|기준|과목|영역))?\s*$' % word(xs)) if xs else None for xs in (reqs, things)]; flat = lambda x: re.sub(r'\s', '', x)
    while (b := re.search(r'\s*(?:만\s*)?(?:을|를|은|는)?\s*(?:제외|빼고|뺀|말고|외에|외의|이외)\S*', head)):
        a, any_ = head[:b.start()], False
        while (hit := next(((i, m) for i, p in enumerate(ends) if p for m in [p.search(a)] if m), None)):
            i, m = hit; got[i].append(next(x for x in (reqs, things)[i] if flat(x) == flat(m[1]))); any_ = True; a = re.sub(r'(?:과|와|,|·|및|이랑|랑|하고|그리고)\s*$', '', a[:m.start()])
        if not any_: return None
        head = a + ' ' + head[b.end():]
    return got[0], got[1], head


def rest_met(answer, result, things):
    """[12-26 rev27 B5] '전공필수를 제외한 나머지 요건은 모두 충족했습니다' — 뺀 것(과 그것 때문에 부족한 윗 요건) 말고도 부족한 요건이 있고 답이 그것을 따로 말하지 않았으면 사실과 다름."""
    from . import grad_sums as S
    rows = {str(r.get('요건') or ''): r for r in result.get('요건별') or []}; short = lambda k: re.sub(r'\s*(?:학점|영역|과목)$', '', k) if k != '졸업학점' else k; order = sorted({*rows, *map(short, rows)} - {'졸업 잔여', '교양 잔여'}, key=len, reverse=True); out = []
    pat = lambda n: r'(?<![가-힣])' + r'\s*'.join(map(re.escape, n.replace(' ', ''))) + r'(?:\s*(?:최소\s*)?(?:학점|요건|기준|과목|영역))?'; of = lambda n: [k for k in rows if k == n or short(k) == n]; text = str(answer or '')
    for s in SENT.split(_HEDGE.sub('', text)):
        t = re.sub(r'(?:제외하|빼놓으|빼놓|빼)(?:면|고는|고)(?=[\s,])', '뺀', re.sub(r'[*`"\'“”‘’]+', '', s).strip())      # '전공필수를 빼면 나머지는 모두 충족'은 가정이 아님
        if not t or t.endswith('?') or re.search(r'으?면\s|면,|경우|때는?\s|통과하|이수하시면|(?:더|앞으로)\s*(?:들을|듣는|이수할)\s', t): continue
        for part in _CUT_VERB.split(t):
            m = _MET_CLAIM.search(part or '')
            if not m or not re.search(r'제외|빼고|뺀|말고|외에|외의|이외', part[:m.start()]) or _NOT_FACT.search(_SO_FAR.sub(' ', part[:m.start()] + part[m.end():])) or OBLIG.search(part[:m.start()]) or re.search(r'거의|대부분|대체로|어느\s*정도', part[:m.start()]): continue
            read = _left_out(part[:m.start()], order, things)
            if not read: continue
            gone, some, head = {k for n in read[0] for k in of(n)}, set(read[1]), read[2]
            for k, r in rows.items():      # 뺀 과목·영역 때문에 부족한 줄
                lost = set(r.get('빠진 과목') or r.get('빠진 영역') or [])
                if some and lost and lost <= some: gone.add(k)
            scope = {k for n in order if re.search(pat(n) + r'(?![가-힣])|' + pat(n) + r'(?:은|는|이|가|을|를|도|의|만)(?=[\s,:：]|$)', head) for x in of(n) for k in S._block(result, x) or [x]}
            if not scope and not re.search(r'요건|조건|나머지|모두|전부|전체|(?<![가-힣])다\s*$', head): continue
            rest_ = re.search(r'나머지\s*(?:[1-3]|한|두|세)?\s*(?:개\s*)?영역', part[:m.start()]); lost_ = (rows.get('균형교양 영역') or {}).get('빠진 영역')   # [12-29] '사회와문화 영역을 제외한 나머지 3개 영역은 모두 충족' — 요건이 아니라 균형교양 영역 이야기
            if rest_ and lost_ and not re.search(r'요건|학점', part[rest_.start():m.start()]) and all(re.sub(r'[^가-힣]', '', str(x)) in re.sub(r'[^가-힣]', '', part[:rest_.start()]) for x in lost_): continue
            cover = {*gone, *(k for g in gone for k in S._block(result, g)), '졸업학점', *(k for k in rows if set(S._block(result, k)) & gone)}
            left = [k for k in (scope or rows) if rows[k].get('결과') == '부족' and k not in cover and (k.endswith('학점') or not re.search(r'(?<![가-힣])학점\s*(?:요건|기준)', head))]; other = text.replace(part.strip(), ' ')
            left = [k for k in left if not any(w in other for w in (short(k), *(rows[k].get('빠진 과목') or rows[k].get('빠진 영역') or ())))]
            if left: out.append((left[0], part.strip()[:120]))
    return out


def met_names(answer, names, limits=None, things=None):
    """절마다 주어로 말한 요건 이름을 찾아, 그 요건을 채웠다고 했으면 그 이름. 다른 이름이 함께 든 절은 보지 않는다."""
    return [(hits[0], s) for hits, s in claims(answer, names, limits, things) if len(hits) == 1]


_PAST = re.compile(r'(?:충족|만족)\s*(?:했|하였|하셨|되었|됐|한\s*상태|된\s*상태|\s*상태|하고\s*있)|채(?:웠|우셨|워졌|워져)|이미|현재|지금')


def _hypo(question, user):
    """더 들은 뒤를 물은 질문인가 — 그때 '충족됩니다'는 지금 부족한 요건이 그 뒤에 채워진다는 말이다."""
    return bool(re.search(r'으면|하면|되면|따면|우면|이면|라면|다면|끝나면|들어도|해도', str(question or ''))) or any(re.search(r'더 들었을 때|더 들으면|채웠을 때', str(k)) for k in ((user or {}).get('물은 항목') or {}))


def _lack_after(user):
    """[12-26 F455] 이번 학기 과목을 모두 통과해도 부족한 요건 이름들 — '네, 이번 학기로 전공필수 과목이 모두 충족됩니다'를 막는 데."""
    asked = (user or {}).get('물은 항목'); reqs = asked.get('요건') if isinstance(asked, dict) else None
    return {n for n, cell in (reqs if isinstance(reqs, dict) else {}).items() if isinstance(cell, dict) for k, v in cell.items() if str(k).startswith('성적이 아직 없는 과목을 모두 통과했을 때') and '이번에 물은 값' in str(k) and '부족' in str(v)}


_AFTER = []


def _still_lack(answer, grad, state, kg):
    """[rev27 B5] 지금 듣는 과목을 모두 통과해도 부족한 요건 이름들(엔진) — 답이 이번 학기 뒤를 말할 때만 셈한다."""
    if not state or kg is None or not grad or len(grad) < 2 or not re.search(r'이번\s*학기|지금\s*(?:듣|수강)|현재\s*(?:듣|수강)|수강\s*중|통과', str(answer or '')): return set()
    hit = next((x for x in _AFTER if x[0] is grad[0]), None)
    if hit is None:
        from . import grad_compute as C
        try: got = C.after_pass(kg, state, grad[0], grad[1])
        except Exception: got = None
        hit = (grad[0], {str(r.get('요건')) for r in (got[0].get('요건별') or []) if r.get('결과') == '부족'} if got else set()); _AFTER.append(hit); del _AFTER[:-8]
    return hit[1]


def _met_after(user, answer):
    """[12-26 F402] 이번에 물은 값이 '지금 듣는 과목을 모두 통과했을 때'이고 그 칸이 충족인 요건 이름들 — 답이 그 조건을 밝혔을 때만."""
    asked = (user or {}).get('물은 항목'); reqs = asked.get('요건') if isinstance(asked, dict) else None
    if not isinstance(reqs, dict) or not re.search(r'이번\s*학기|지금\s*(?:듣|수강)|수강\s*중|성적이\s*아직|모두\s*통과|이수\s*(?:후|한\s*뒤)|끝나|마치', str(answer or '')): return set()
    return {n for n, cell in reqs.items() if isinstance(cell, dict) for k, v in cell.items() if str(k).startswith('성적이 아직 없는 과목을 모두 통과했을 때') and '이번에 물은 값' in str(k) and '충족' in str(v) and '부족' not in str(v)}


_TOOK = re.compile(r'(?<![가-힣])(?:이미|현재|벌써|총|각각|걸쳐서?|필수|이상|성적(?:으로)?|(?:이수|통과|수강)(?:하여|해서?|하셔서|되어서?|돼서?|한|하신|했으므로|하였으므로|하셨으므로)?|이수해야\s*하는)(?![가-힣])|(?<![A-Za-z])[PA-D][+0]?(?![A-Za-z0-9+])(?:\s*(?:학점|등급)?으로)?|\d{4}\s*(?:학년도|년도|년|-)?|\d\s*학기(?:에|와|과|부터|까지)?|(?:\d+|(?<![가-힣])(?:한|두|세|네))\s*(?:회|번|차례)(?:에|를|나|씩|로)?|\([^()]*\)|[\s,]+')   # 과목 하나를 언제·몇 번 이수했다는 말
_COND = r'(?:(?:필수\s*)?(?:\d+\s*(?:회|번)\s*이상(?:의)?\s*)?(?:필수\s*)?(?:이수\s*)?(?:요건|기준|조건)\s*(?:\([^()]*(?:회|번)[^()]*\))?)'      # '요건', '1회 이상 이수 조건', '이수 기준(1회 이상)'
_LACK = re.compile(r'부족|모자|남(?:아|았|은)|빠[진졌]|미이수|미충족|아직|(?:이수|들어|채워|수강)\S{0,2}야|지\s*(?:않|못)(?:았|으셨|했|하셨)|\d\s*(?:과목|학점)\s*(?:중|가운데)|나머지')   # [12-27 F556] 요건 전체에서 모자란 것이 있다는 말
_CLEAR = re.compile(r'없|지\s*않(?:아|으셔)도|안\s*\S{1,4}\s*도|걱정|끝|마무리|통과\s*(?:입|이|했)|완료|해결|신경')   # [12-27 F556] '남은 전공필수는 없습니다'·'더 이수하지 않으셔도 됩니다'
_NONE_LEFT = re.compile(r'(?:더|남은|부족한|모자란|빠진|추가로|추가)\s[^.!?\n]{0,24}?(?:과목|요건|학점|것|거)\S{0,2}\s[^.!?\n]{0,10}?없')


def _one_part(name, clause, asked, grad, answer=''):
    """[12-27 F556] 요건 전체가 아니라 그 안의 과목(영역) 하나를 채웠다는 절인가 — '심층상담은 전공필수 요건을 충족했습니다'는 학생이 물은 과목의 몫을 채웠다는 맞는 말인데, 요건 이름만 보고 전공필수 전체를 채웠다는 틀린 말로 막았다.
    절이 '(요건 이름 중) 과목은 (언제 몇 번 이수하여) (요건 이름의 요건을) 충족했습니다' 꼴에 온전히 맞고, 그 과목이 이수 내역에서 통과해 그 요건에 세는 것이며, 학생이 이번에 그것을 이름으로 물었고 요건 전체를 물은 것이 아니며, 답의 다른 곳에서 요건 전체를 말했으면 그것이 모자라다는 말일 때만.
    asked: 이번 질문과 그 풀이."""
    from . import grad_compute as C
    word = lambda x: r'\s*'.join(map(re.escape, re.sub(r'\s', '', x))); things = _things(grad); own = re.sub(r'\s*(?:학점|영역|과목)$', '', name)
    if not things: return False
    one = '(?:%s)' % '|'.join(map(word, things)); many = r'%s(?:\s*(?:과|와|·|,|및|이랑|랑|하고)\s*%s)*' % (one, one); base = r'(?<![가-힣])%s(?:\s*(?:과목|영역))?' % word(own); req = base + r'(?:\s*(?:이수\s*)?(?:요건|기준|조건))?'
    of = base + r'(?:\s*\d+\s*(?:과목|영역))?\s*(?:중(?:에서|에)?|가운데|인|의)?(?:\s*(?:하나|한\s*과목)인)?\s*'      # '전공필수 (9과목 중 하나인) 심층상담'
    who = r'(?:(?P<one>%s)(?:\s*(?:과목|영역))?\s*(?:\([^()]*\))?(?:(?:은|는|도)(?=[\s,])|(?P<ga>이|가)(?=\s))|(?P<it>(?:이|이것|(?:이|해당)\s*과목)(?:은|는)))' % many      # '이는'은 바로 앞에서 말한 과목
    what = r'(?:%s(?:\s*(?:이수\s*)?(?:요건|기준))?\s*(?:에서|의|중)?\s*)?(?:(?P<area>%s)\s*(?:영역)?\s*(?:의\s*)?)?%s?(?:을|를)?' % (base, one, _COND)
    m = re.fullmatch(r'(?:답\s*:\s*)?(?:(?:네|예|넵|맞습니다)[,.]?\s*)?(?:%s)?%s(?P<mid>.*?)(?<![가-힣])%s\s*(?:이미\s*)?(?:%s)(?:입니다|이며|이고)?[^가-힣]*' % (of, who, what, _MET_CLAIM.pattern), clause)
    if not m or _TOOK.sub('', m['mid']) or m['ga'] and re.sub(r'\s|이미', '', m['mid']) or '므로' in m['mid'] and not re.search(r'\d\s*(?:회|번)\s*이상', clause): return False      # 주어와 요건 사이에 다른 말이 있음
    plain = re.sub(r'[*`"\'“”‘’]+', '', str(answer or '')); at = plain.find(clause); before = ' '.join(SENT.split(plain[:at])[-3:]) if at > 0 else ''
    named = lambda s: [x for x in things if re.search(r'(?<![가-힣A-Za-z])%s' % word(x), s) and not any(x != y and x in y and re.search(word(y), s) for y in things)]; said = named(m['one'] or before) + named(m['area'] or ''); courses = (grad[1] if len(grad) > 1 else []) or []; text = [str(a or '') for a in asked]
    counts = lambda x, k, r: bool(re.search(r'%s\s*[1-9]\d*과목' % word(x), str(r.get('학생') or ''))) and x not in (r.get('빠진 영역') or []) or any(str(c.get('과목명')) == x for c in C._picked(courses, k))
    rows = [(k, r) for r in grad[0].get('요건별') or [] for k in [str(r.get('요건') or '')] if re.search(r'(?:과목|영역)$', k) and re.sub(r'\s*(?:영역|과목)$', '', k) == own]      # 과목·영역 하나하나로 채우는 요건(전공필수 과목, 균형교양 영역)만 — 학점 합으로 채우는 요건은 과목 하나의 몫을 따로 채웠다고 할 수 없다
    if m['area'] and m['one'] and any(str(c.get('과목명')) == x and not re.sub(r'[^가-힣]', '', str(c.get('이수구분') or '')).endswith(re.sub(r'[^가-힣]', '', m['area'])) for x in named(m['one']) for c in courses): return False      # 그 영역의 과목이 아님
    if not said or not all(any(counts(x, k, r) for k, r in rows) for x in said) or not any(re.search(word(x), a) for x in said for a in text) or m['one'] and not all(any(re.search(word(x), a) for a in text) for x in named(m['one'])): return False
    part = r'%s(?=%s)|%s\s*(?:중(?:에서|에)?|가운데|(?:으로|로))(?=[\s,])|%s(?:\s*(?:과목|영역))?\s*(?:은|는|이|가|도)\s*(?:이미\s*)?%s' % (of, one, req, many, req); whole = lambda s: re.search(req, re.sub(part, ' ', s))
    if any(whole(a) for a in text): return False      # '심층상담 들었는데 전공필수 다 채운 거예요?'
    others = [c.strip() for s in SENT.split(plain) for c in _CUT.split(s) if c and c.strip()[:120] != clause]
    return not any(_NONE_LEFT.search(c) and not re.search(one, c) or whole(c) and (_CLEAR.search(c) or not _LACK.search(c)) for c in others)   # [12-27 F556] 요건 전체를 말한 다른 절은 모자라다는 말일 때만


def said_met(answer, grad, hypo=False, after=(), lack=(), asked=()):
    """[12-25 F287] '전공선택은 다 채웠습니다'인데 엔진은 부족 — 요건 하나의 결과를 거꾸로 말한 답."""
    if not grad or grad[0].get('결론') in (None, '판정하지 않음'): return []
    rows = {str(r.get('요건') or ''): r.get('결과') for r in grad[0].get('요건별') or []}; names, limits = {}, {}
    first = {str(r.get('요건') or ''): re.search(r'\d+', str(r.get('기준') or '')) for r in grad[0].get('요건별') or []}
    late, still = set(), set()      # 이번 학기를 마치면 채워지는 이름 / 마쳐도 부족한 이름
    for full, state in rows.items():
        short = re.sub(r'\s*(?:학점|영역|과목)$', '', full) if full not in ('졸업학점',) else full
        if short not in ('졸업 잔여', '교양 잔여'): names.setdefault(short, []).append(state)
        names.setdefault(full, [state])
        for n in {short, full}:
            if full in after: late.add(n)
            if full in lack: still.add(n)
            if first[full]: limits[n] = max(limits.get(n, 0), int(first[full][0]))   # '전공필수'는 21학점·9과목 둘 다의 이름이라 큰 쪽
    things = _things(grad); said = met_names(answer, names, limits, things)
    if still: said += [x for x in met_names(re.sub(r'(?:이번\s*학기|지금|현재)\S{0,2}\s*(?:(?:듣는|듣고\s*있는|수강하는|수강\s*중인)\s*)?(?:(?:모든\s*)?과목\S{0,3}\s*)?(?:(?:모두|다|까지)\s*)*(?:마치|마친|끝나|끝낸|통과|이수)\S*\s*(?:뒤|후)?(?:에|에는)?,?\s*', '', str(answer)), names, limits, things) if x[0] in still and x not in said]
    met_ok = lambda n, s: n in late and not re.search(r'현재|지금까지|이미|벌써', str(answer)) and not (_PAST_MET.search(s) and not _THIS_TERM.search(s) and not _THIS_TERM.search(str(answer).split(s[:20])[0]))   # [12-26 F402, F455] 앞에 '이번 학기까지 마치면'이라는 말이 없는 '모두 충족했습니다'는 지금 이야기
    def of(n, s):      # [rev27 B6] '전공필수는 21학점을 모두'는 학점 줄, '전공필수 9과목을 모두'는 과목 줄
        own = [k for k in rows if k == n or k != '졸업학점' and re.sub(r'\s*(?:학점|영역|과목)$', '', k) == n]; unit = re.search(r'\d\s*(학점|과목|영역)(?:을|를|이|가|은|는)?\s*(?:(?:모두|다|전부|이미)\s*)*(?:충족|만족|채)', s); return [k for k in own if unit and k.endswith(unit[1])] or own
    bad = [(n, s) for n, s in said if all(rows[k] == '부족' for k in of(n, s)) and not met_ok(n, s) and (any(k in lack for k in of(n, s)) or not (hypo and not _PAST.search(s))) and not _one_part(n, s, asked, grad, answer)]; bad += [x for x in rest_met(answer, grad[0], things) if x not in bad]      # [12-26 F378] '전공필수 과목인 데이타통신(3학점)은 추가 이수하는 6학점에 포함되어 충족됩니다'(맞는 답)를 막음
    return [{'kind': 'SHORTFALL_SAID_MET', 'values': [{'요건': n, '문장': s} for n, s in bad[:4]]}] if bad else []


_NO_JUDGMENT = [{'결론': '판정하지 않음', '요건별': []}]


def check(answer, grad, question, user=None, target=None, state=None, kg=None):
    """state: 이 대화의 이수 내역. 규정·다른 사람을 물은 턴에는 판정(grad)이 없지만 '그 친구도 졸업 요건을 모두 채웠습니다'도 정하지 않은 단정이다(12-25)."""
    if not grad and state: return verdict(answer, _NO_JUDGMENT)
    return verdict(answer, grad, user) + yes_can(answer, question, grad) + said_met(answer, grad, _hypo(question, user), _met_after(user, answer), _lack_after(user) | _still_lack(answer, grad, state, kg), (question, (user or {}).get('질문 풀이'))) + unjudged(answer, question, grad, user, target, kg)


_COMPARED = re.compile(r'기준|넘(?:었|습|지|는|어)|부족|모자라|충족|미달|채웠|채우')


def scope_line(text, grad, kg, t):
    """[12-25 F239] 판정하지 않는 이수 내역인데 기준과 견준 말만 하고 그 말을 빠뜨린 답이면 서비스 범위를 한 줄 덧붙인다(학사 사실이 아닌 안내 문장)."""
    if not text or not grad or grad[0].get('결론') != '판정하지 않음' or t not in ('본인 기록', '둘 다') and not (t == '규정' and re.search(r'(?:학생|현재|지금|이수하셨|이수했|들으셨)[^.\n]{0,60}(?:충족|채웠|채우셨|부족|모자|넘[었는어습])', text)) or not _COMPARED.search(text) or re.search(r'판정\S{0,2}\s*수행하지|판정하지|판정할\s*수\s*없|판정\S{0,2}\s*(?:안|않|못)|판정\s*대상이?\s*아', text): return text
    return text.rstrip() + '\n\n이 챗봇은 %s 단일전공 학생의 졸업 요건만 판정합니다. 위 숫자는 넣으신 이수 내역이 요건을 채웠는지 판정한 것이 아닙니다.' % ('%s학번 %s' % (kg.curriculum['연도'], kg.curriculum['학과']))


def only_year(result):
    """[12-27 F634] 판정하지 않는 까닭이 이전 학번이라는 것뿐인가(학과·편입·전과·다전공이 아님)."""
    sc = (result or {}).get('범위') or {}; why = sc.get('판정하지 않는 이유') or []
    return bool(why) and type(sc.get('입학연도')) is int and type(sc.get('기준 학번')) is int and sc['입학연도'] < sc['기준 학번'] and all(re.match(r'\d{4}학번 — |적용 교육과정이 ', str(x)) for x in why)


def actual_line(text, grad, kg, own):
    """[12-27 F634] 학생이 청해서 자료 연도 기준으로 계산한 답에 '실제 적용 기준은 다를 수 있다'가 빠졌으면 한 줄 덧붙인다(사용자 결정 12-27, 학사 사실이 아닌 안내 문장)."""
    if not text or not own or not grad or not re.search(r'충족|부족|남[았는은습]|기준|더\s*(?:들|이수|필요)|졸업|채[웠우워]', text) or grad[0].get('결론') == '판정하지 않음' or re.search(r'다를\s*수|다릅니다|%s\s*학번' % own, text): return text
    return text.rstrip() + '\n\n%s 교육과정 기준으로 계산한 값이며, %s학번에게 실제로 적용되는 기준은 다를 수 있습니다.' % (kg.curriculum['연도'], own)


def offer_line(text, grad, kg):
    """[12-27 F634] 이전 학번이라 판정하지 않는다고 답했으면, 원하면 자료 연도 기준으로 계산해 준다고 한 줄 알린다(안내 문장)."""
    if not text or not grad or grad[0].get('결론') != '판정하지 않음' or not only_year(grad[0]) or not re.search(r'판정\S{0,2}\s*수행하지|판정하지|판정할\s*수\s*없|견주지|단일전공 학생의 졸업 요건만 판정', text) or re.search(r'기준으로\s*(?:계산|판정)해\s*(?:줘|달라)', text): return text
    return text.rstrip() + '\n\n원하시면 "%s 기준으로 계산해 줘"라고 말씀해 주세요. 그 기준으로 계산해 드립니다.' % kg.curriculum['연도']


def notice(withheld, grad, kg):
    """판정하지 않는 이수 내역이라 막은 답이면, 값이 안 맞았다는 안내 대신 서비스 범위와 엔진의 이유를 알린다(학사 사실이 아닌 안내 문장)."""
    if not withheld or not grad or grad[0].get('결론') != '판정하지 않음' or any(p.get('kind') not in (UNJUDGED, BEYOND) for p in withheld): return None
    sc = grad[0].get('범위') or {}; why = sc.get('판정하지 않는 이유') or sc.get('확인하지 못한 전제') or []
    why = ' / '.join(str(x) for x in ([why] if isinstance(why, str) else why))
    return ('넣으신 이수 내역은 졸업 요건의 충족·부족을 판정하지 않습니다%s. %s들은 과목과 학점, %s의 기준은 따로 물어보시면 알려 드립니다.'
            % (' (%s)' % why if why else '', '"%s 기준으로 계산해 줘"라고 하시면 그 기준으로 계산해 드립니다. ' % kg.curriculum['연도'] if only_year(grad[0]) else '', kg.curriculum['이름']))
