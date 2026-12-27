"""[12-26 F372] 앞 질문의 셈에서 숫자나 물은 것만 바꿔 이어 묻는 말 — '(18학점 더 들으면 졸업까지 몇 학점 남아?) 그럼 21학점 들으면?', '… 그럼 몇 학점 남아?', '(졸업까지 몇 학점 남았어?) 12학점 더 들으면?', '(두 학기에 나눠 들으면 몇 학점씩?) 세 학기면?'.
칸이 없으면 앞 질문의 값이나 더 듣지 않은 지금 값으로 답했다. 학생의 질문들을 차례로 접어 이번 질문을 스스로 온전한 한 문장으로 만든다.
읽지 못한 말이 끼면 접지 않는다(칸 없음 = 전과 같음). 모델 없음."""
import re

from . import grad_sums as S, said_credits as SD

_LEAD = r'\s*(?:(?:아니면|아니|아|응|네|음|오|근데|그럼|그러면|그렇게(?:\s*(?:하면|되면|들으면|이수하면))?|그리고|만약에?|혹시|그래서|그래도|또)\s*,?\s*)*'
_END = r'\s*(?:은요|는요|요|여|욤|어때\S{0,2}|어떨까\S?|어떻게\s*(?:돼|되|될)\S{0,3})?[\s?？!.~…]*'
_NUM = r'(?:\d{1,2}|한|하나|두|둘|세|셋|네|넷|다섯|여섯)'
_IF = r'(?:들으면|들어도|듣는다면|들었을\s*(?:때|경우)|이수하면|이수한다면|채우면|채운다면|따면|딴다면|신청하면|신청한다면|수강하면|수강한다면|추가하면|취득하면|하면|한다면|이면|이라면|면)'
_WHERE = r'(?:(?:(?:이번|요번)\s*학기\S{0,2}|(?:지금|이번에|현재)\s*(?:듣는|수강\s*중인|듣고\s*있는)\s*(?:거|것|과목)\S{0,2})\s*(?:(?:다|모두|전부|무사히)\s*)*(?:끝나|끝내|마치|통과하|듣|이수하)(?:고(?:\s*나서)?|면)|여기서|거기서|거기에|여기에|지금부터|앞으로|(?:다음|담|이번|요번)\s*학기\S{0,2}|막\s*학기\S{0,2}|(?:여름|겨울)?\s*(?:계절\s*학기|계절|방학)\S{0,2})'
_CLAUSE = re.compile(r'(?P<lead>%s)(?P<where>(?:%s\s*)*)(?P<area>%s\s*(?:학점\s*)?(?:으로|만|을|를|은|는|이)?\s*)?(?P<n>\d{1,2}|한|두|세|네|다섯|여섯)\s*(?P<unit>학점|과목|개)?\s*(?P<josa>짜리|을|를|정도|쯤|만|치)?\s*(?:더\s*)?(?:%s(?:은|는|요)?|(?P<bare>은|는))?(?P<rest>.*)' % (_LEAD, _WHERE, S._WORD, _IF), re.S)
_PER = r'(?:(?:(?:한|매|각)\s*)?학기\s*(?:에|당|마다)?\s*(?:평균\s*|최소\s*|대략\s*)?(?:몇\s*학점|얼마)|(?:평균\s*|대략\s*)?(?:몇\s*학점|얼마)(?=\s*씩))\s*(?:씩|정도|쯤|나|을)?\s*(?:(?:들어야|이수해야|들으면|이수하면|하면|듣는|채워야|해야)\s*)?(?:(?:하|해|되|돼|될|된)[가-힣]{0,3}|거야|거예요|건가요?|이야|이에요|예요|이지|이죠|일까요?)?'      # '한 학기에 몇 학점씩 들어야 해'
_TERM_ONLY = re.compile(r'%s(?:(?:그거|그걸|그것|이거|이걸|그\s*학점|(?:남은|나머지|부족한|모자란)\s*(?:거|것|건|걸|학점)?)[을를은는]?\s*)?(?P<n>[1-8]|한|두|세|네|다섯|여섯)\s*(?:개\s*)?학기(?!\s*(?:에|당|마다)?\s*(?:평균\s*|최소\s*|대략\s*)?(?:몇|얼마))\s*(?:에|으로|로|동안|안에|만에|간)?\s*(?:걸쳐\S*\s*)?(?:(?:다|모두|전부)\s*)?(?:나눠서?\s*(?:들으면|이수하면|하면)?|나누면|들으면|(?:들으|이수하|채우|끝내|졸업하|마치)려면|이면|면|은|는)?\s*(?:,?\s*%s)?%s' % (_LEAD, _PER, _END))
_CAN = re.compile(r'%s(?P<n>[1-8]|한|두|세|네|다섯|여섯)\s*(?:개\s*)?학기\s*(?:안|만|동안|이면|더\s*다니면)\S{0,3}\s*(?:(?:졸업|다|모두|전부|전체)\s*(?:요건)?\s*)*(?:채울|들을|끝낼|이수할|마칠|될|할)\s*(?:수\s*있\S{0,4}|까\S?)%s' % (_LEAD, _END))      # '한 학기 만에 다 채울 수 있어?'
_PER_ONLY = re.compile(r'%s(?:앞으로\s*|이제\s*)?%s%s' % (_LEAD, _PER, _END))
_PACE_AT = re.compile(r'%s(?P<w>졸업\s*까지|졸업하려면|%s)\S{0,2}\s*(?:다\s*채우\S*\s*)?(?:몇\s*학기\S{0,2}(?:\s*\S+){0,2})' % (_LEAD, S._WORD))
_PACE_ONLY = re.compile(r'%s(?:앞으로\s*|이제\s*)?(?:(?:한|매|각)\s*)?학기\s*(?:에|당|마다)?\s*(?P<n>\d{1,2})\s*학점\s*씩?\s*(?:만\s*)?%s\s*(?:(?:총|앞으로|최소)\s*)*몇\s*학기\S{0,2}(?:\s*\S+){0,3}' % (_LEAD, _IF))
_KID = {'전공필수': '전공', '전공선택': '전공', '기초교양': '교양', '균형교양': '교양', '확대교양': '교양'}
_WHEN = re.compile(r'\s*(?:(?:이번|요번|다음|다다음|담|막|마지막)\s*학기|(?:여름|겨울)\s*(?:계절\S{0,2}|방학))\S{0,2}(?:\s*(?:(?:다|모두|전부)\s*)*(?:끝나|끝내|마치|통과하|이수하|듣|들으)(?:고|면|면은)(?:\s*(?:나서|나면))?)?\s+')      # '이번 학기 끝나고 전공 6학점 더 들으면'의 때
_AREA_ONLY = re.compile(r'%s(?P<area>%s)\s*(?:학점\s*)?(?:(?:으로|로|을|를)\s*(?:%s|은|는)|이면|이라면)\s*(?:은|는)?%s' % (_LEAD, S._WORD, _IF, _END))      # '(전공 12학점 들으면 졸업까지 몇 학점 남아?) 자유선택으로 들으면?'
_TERMS = re.compile(r'(?:[1-8]|한|두|세|네|다섯|여섯)(?=\s*(?:개\s*)?학기(?!\s*(?:에|당|마다)?\s*(?:평균\s*)?(?:몇|얼마|\d)))')   # '한 학기에 몇 학점씩'의 한 학기는 기간이 아님
_SAID = re.compile(r'(?<![\d.])(\d{1,2})(?=\s*학점\s*(?:을|정도|만|쯤|치)?\s*(?:더\s*|추가로\s*)?%s)' % _IF)
_HOW = re.compile(r'몇\s*학점|얼마|얼만|졸업\s*(?:이야|이에요|예요|인가|이지|이죠|임)|졸업\S*\s*(?:할|하|되|돼|가능)|(?:다|모두)\s*(?:채|차|찰)|충족')
_STILL = re.compile(r'남아|남는|남나|남냐|남니|남을|남지|남음|남게|부족|모자|필요|(?:들어|이수해|채워|따|수강해)야|졸업\S*\s*(?:할\s*수|되|돼|될|가능|이지|이야|이죠|이에요|예요|임|요건)')   # 앞의 가정 뒤를 묻는 말('남았어'는 지금을 물은 말일 수 있어 이어 주는 말이 있을 때만)
_RULE = re.compile(r'최대|최소(?!.*(?:남|부족|모자))|상한|한도|제한|들을\s*수|신청\s*(?:가능|할)|수강\s*신청|인정|기준|규정|원문')   # 규정을 물은 말
_NOW = re.compile(r'지금|현재|아까|원래|안\s*들으면|그냥|언제|학기|학년|몇\s*(?:과목|개|번)|과목|평점|성적|등급|재수강|졸업\s*(?:논문|작품|인증|시험)')


def _ask(q):
    """무엇을 물었는지만 있는 질문(가정·숫자 없음)인가."""
    return not re.search(r'\d', re.sub(r'130\s*(?:학점)?', '', q)) and not re.search(S._IF, S._TERM_OVER.sub(' ', q)) and not S._OTHER.search(q) and not _RULE.search(q) and bool(_HOW.search(q)) and len(re.sub(r'\s', '', q)) <= 34


def fold(turns):
    """학생의 질문들(이번 질문이 끝) → (온전한 한 문장, '숫자'·'물음'·'학기') 또는 (None, None). 이번 질문이 스스로 온전하면 접지 않는다."""
    cur, how, rate = None, None, None      # cur: (가정이 든 앞부분 — 없으면 '', 물은 말). rate: 앞의 '한 학기에 N학점씩 들으면 몇 학기' 질문
    for q in turns:
        q, how = re.sub(r'\s+', ' ', str(q or '')).strip(), None; m = _CLAUSE.fullmatch(q); one = _SAID.findall(q)
        rest = (m['rest'] or '').strip() if m else ''; unit = m['unit'] if m else None; short = bool(m) and (bool(re.fullmatch(_END, rest)) or _ask(rest) and bool(re.search(r'학점|과목|개', unit or '')))
        if m and unit in ('과목', '개') and not re.search(S._IF + r'|이면|면', q[m.end('unit'):]): short = False      # '이번학기 끝나면 4개 다 채우는거지?'의 4개는 영역
        if m and not unit and not (cur and cur[0]) or m and unit not in ('과목', '개') and not m['n'].isdigit(): short = False      # '21이면?'은 앞에 학점을 말했을 때만
        t = _TERM_ONLY.fullmatch(q)
        if t and cur and len(_TERMS.findall(' '.join(cur))) == 1 and re.search(r'나눠|나누|학기\s*(?:안|만|동안|이면|면|더)|씩', ' '.join(cur)):
            cur, how = tuple(_TERMS.sub(t['n'], x) for x in cur), '학기'; continue
        if t and cur and not cur[0] and re.search(r'남|부족|모자|졸업', cur[1]) and not _TERMS.search(cur[1]) and re.search(r'학점|얼마|졸업', cur[1]):   # '(졸업까지 몇 학점 남았어?) 두 학기면?'
            cur, how = ('', '남은 %s %s 학기에 나눠 들으면 한 학기에 몇 학점씩이야?' % (' '.join(_kind(cur[1])) or '학점', t['n'])), '학기'; continue
        t = _CAN.fullmatch(q)
        if t and cur and not cur[0] and '졸업' in cur[1] and not _kind(cur[1]) and not _kind(q):
            cur, how = ('', '%s 학기 안에 졸업할 수 있어?' % t['n']), '학기'; continue
        if cur and not cur[0] and _PER_ONLY.fullmatch(q) and re.search(r'남|부족|모자|졸업', cur[1]) and not _TERMS.search(cur[1]) and re.search(r'학점|얼마|졸업', cur[1]):   # '(졸업까지 몇 학점 남았어?) 그럼 한 학기에 몇 학점씩 들어야 돼?' — 때를 말하지 않으면 4학년 2학기까지로 나눔
            cur, how = ('', '%s 한 학기에 몇 학점씩 들어야 해?' % (' '.join(_kind(cur[1])) + ' 다 채우려면' if _kind(cur[1]) else '졸업하려면')), '학기'; continue
        more = SD.PACE_MORE.fullmatch(q); at = _PACE_AT.fullmatch(q)
        if rate and (more or at):   # '15학점씩이면?'·'졸업까지는 몇 학기 걸려?'·'전공은 몇 학기야?'
            w = (more or at)['w']; rate = re.sub(r'\d{1,2}(?=\s*학점\s*씩)', more['n'], rate) if more and not w else '%s 한 학기에 %s학점씩 들으면 몇 학기 걸려?' % (' '.join(_kind(w)) or '졸업까지', more['n'] if more else re.search(r'(\d{1,2})\s*학점\s*씩', rate)[1])
            cur, how = ('', rate), '학기'; continue
        if re.search(r'\d\s*학점\s*씩', q) and re.search(r'몇\s*학기|언제', q): rate = q
        p = _PACE_ONLY.fullmatch(q)
        if p and cur and not cur[0] and _kind(cur[1]) and '졸업' not in cur[1] and re.search(r'남|부족|모자|들어야|채워야|이수해야|필요', cur[1]) and re.search(r'학점|얼마', cur[1]):   # '(전공 몇 학점 남았어?) 한 학기에 9학점씩 들으면 몇 학기 걸려?'
            cur, how = ('', '%s 한 학기에 %s학점씩 들으면 몇 학기 걸려?' % (' '.join(_kind(cur[1])), p['n'])), '학기'; rate = cur[1]; continue
        swap = _AREA_ONLY.fullmatch(q)
        if swap and cur and cur[0] and len(re.findall(r'\d{1,2}(?=\s*학점)', cur[0])) == 1 and _kind(swap['area']):      # 구분만 바꿈 — 학점은 앞 질문 그대로
            pre = re.sub(r'(?:%s)\s*(?:학점\s*)?(?:으로|로|만|을|를|은|는|이)?\s*(?=\d{1,2}\s*학점)' % S._WORD, '', cur[0]); cur, how = (re.sub(r'(?=(?<!\d)\d{1,2}\s*학점)', swap['area'] + ' ', pre, count=1), cur[1]), '숫자'; continue
        if short and not S._OTHER.search(q):
            asked = rest if _ask(rest) else cur[1] if cur else ''; over = S._TERM_OVER.search(asked) if not _ask(rest) else None      # '(이번 학기 끝나면 몇 학점이야?) 다음 학기에 18학점 더 들으면?'
            if over: asked = re.sub(r'\s+', ' ', asked[:over.start()] + ' ' + asked[over.end():]).strip()
            if asked:
                say = (m['n'] + (unit or '학점') + (m['josa'] if m['josa'] == '짜리' else '')); area = (m['area'] or '').strip(); pre = cur[0] if cur else ''
                if pre and _SAID.search(pre) and unit != '과목' and unit != '개' and not m['where'].strip() and (not area or _kind(area) == _kind(pre)): head = _SAID.sub(m['n'], pre)      # 숫자만 바꿈 — 구분·때는 앞 질문 그대로
                elif area and _kind(asked) and _kind(asked) != _kind(area) and not _ask(rest): cur = None; continue      # '(전공 12학점 더 들으면 전공 몇 학점?) 교양 6학점이면?'
                else: when = _WHEN.match(pre); head = '%s%s%s 더 들으면' % (m['where'] or ('이번 학기 끝나고 ' if over else when[0].strip() + ' ' if when else ''), area + ' ' if area else '', say)
                same = bool(_ask(rest)) and bool(re.search(S._IF, q)) and not (cur and cur[0])
                cur, how = (head, asked), None if same else '숫자'; continue
        full = list(re.finditer(S._IF, q))
        if full and re.search(r'\d\s*학점|(?:\d|한|두|세|네|다섯|여섯)\s*(?:과목|개)', q[:full[-1].end()]) and not S._OTHER.search(q) and not re.search(r'들었|이수했|땄', q[full[-1].end():]):
            cur = (q[:full[-1].end()], q[full[-1].end():].strip()); continue
        if re.search(r'나눠|나누|학기\s*(?:안|만|동안|이면|면)|학점\s*씩', q) and len(_TERMS.findall(q)) == 1: cur = ('', q); continue
        lead = re.match(_LEAD, q); tail = q[lead.end():]
        if cur and cur[0] and _ask(tail) and not _NOW.search(tail) and not re.search(r'들었|이수했|땄|채웠|들은|이수한|딴', tail) and (not S._kinds(tail) or bool(lead[0].strip()) and (_kind(tail) == _kind(cur[0]) or len(_kind(tail)) == len(_kind(cur[0])) == 1 and _KID.get(_kind(tail)[0]) == _kind(cur[0])[0])) and (lead[0].strip() or _STILL.search(tail) or re.search(r'총|전체|다\s*해서|합쳐', tail)):
            cur, how = (cur[0], tail), '물음'; continue
        cur = ('', q) if _ask(q) else None
        if cur and rate and re.search(r'남|부족|모자|들어야|채워야|이수해야|필요', q): rate = '%s 한 학기에 %s학점씩 들으면 몇 학기 걸려?' % ('졸업까지' if '졸업' in q else ' '.join(_kind(q)) or '졸업까지', re.search(r'(\d{1,2})\s*학점\s*씩', rate)[1])      # '(… 몇 학기?) 졸업까지 몇 학점 남았어? → 15학점씩이면?'
    return (('%s %s' % cur).strip(), how) if cur and how else (None, None)


def _kind(text): return [k for k, _i in S._kinds(text)]
