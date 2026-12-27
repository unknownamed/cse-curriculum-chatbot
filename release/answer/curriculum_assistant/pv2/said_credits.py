"""[12-26 F361 · F371] 성적표가 없는 대화에서 학생이 말한 학점을 한 곳에서 읽는다 — (구분, 학점, 상태).
전에는 숫자 연결·이어받기·'더 들은 뒤' 비교·'졸업까지 남은 학점' 셈이 저마다 따로 읽어, 한쪽은 '듣는 중'으로 다른 쪽은 '이수함'으로 셈하거나 말없이 빠뜨렸다.
[F371] 말투마다 낱말을 더하는 대신 다시 짬: ① 남은 기간·졸업논문처럼 학점이 아닌 말을 먼저 가리고 ② 풀이말은 동사 줄기 × 끝바꿈으로 읽고 ③ 나란히 말한 학점은 바로 뒤 학점의 풀이말을 함께 쓰고
④ 구분 이름이나 숫자가 하나라도 읽히지 않은 채 남으면 셈하지 않는다(읽지 못한 구분을 0학점으로 셈하지 않음). 모델 호출 없음, 기준값은 그래프에서만."""
import copy as _copy
import re
import unicodedata
from decimal import Decimal

PAST, NOW, SET, IF, GOAL, SHORT, RULE, ASK, PART, SUM, AFTER, UNK = '들음', '듣는', '예정', '가정', '목표', '모자람', '기준', '물음', '일부', '합', '끝난 뒤', '모름'
_NAME = {'전필': '전공필수', '전선': '전공선택', '기교': '기초교양', '균교': '균형교양', '확교': '확대교양', '자선': '자유선택', '자유': '자유선택', '졸업잔여': '자유선택', '잔여': '자유선택'}
AREA = r'(기초\s*교양|기교|균형\s*교양|균교|확대\s*교양|확교|교양\s*잔여|교양|전공\s*필수|전필|전공\s*선택|전선|최소\s*전공|심화\s*전공|전공|자유\s*선택|자선|자유(?=\s*(?:(?:는|은|가|이|도|를)\s*)?(?:(?:총|이미|벌써|지금|현재|아직|딱|겨우)\s*)?\d)|졸업\s*잔여|잔여)'
_AREAS = re.compile(AREA)
_J = r'(?:으로|에서|은|는|이|가|을|를|도|만|의|로|에)?'
_AND = r'(?:이랑|랑|하고|과|와|,|·|/|\+|및|도|이고|은|는)'
_SUMWORD = r'(?:다\s*)?(?:합쳐서?|합해서?|합치면|합하면|더해서|더하면|합이|합은|통틀어|도합|합계)|다\s*해서'
_FILL = r'(?:' + _SUMWORD + r'|총|모두|전부|다|이미|벌써|지금까지|현재까지|여태까지|여태|지금|현재|딱|겨우|고작|대략|대충|약|한(?=\s*\d)|추가로|이번에|이제|아직|(?:들은|이수한|딴|채운)\s*(?:거|것|건|게|학점)(?:은|는|이|만)?)'
_N = r'(?<![\d.])(\d{1,3}(?:\.\d+)?)'
_NOT_CREDIT = r'(?!\d|\.\d)(?!\s*(?:학|과목|개|%|퍼|점|명|번|주|이상|이하|년|시간|쪽|영역|월|일(?!\s*때)|등|살|세(?![가-힣])|[~∼\-]))'
_TOOK = r'(?:들었|들음|이수했|이수함|이수|땄|채웠|인데|이고|이야|됐|돼|되)'
MENTION = re.compile(r'(?:' + AREA + r'\s*' + _J + r'\s*(?:(?:과목|학점|이수\s*학점|이수|쪽)' + _J + r'\s*)?(?:' + _FILL + r'\s*){0,3})?' + _N + r'\s*학점'
                     r'|' + AREA + r'\s*' + _J + r'\s*(?:(?:이수\s*)?학점' + _J + r'\s*)?(?:' + _FILL + r'\s*){0,3}' + _N + _NOT_CREDIT +
                     r'|(?:총|지금까지|여태까지|현재까지)\s*' + _N + _NOT_CREDIT + r'(?=\s*' + _TOOK + r')'
                     r'|(?:총\s*(?:이수\s*|취득\s*)?학점|(?:이수|취득)\s*학점)\s*(?:은|는|이|가)?\s*' + _N + _NOT_CREDIT +
                     r'|(?P<bare>(?<![\d가-힣.])(?P<n>\d{2,3}))' + _NOT_CREDIT + r'(?=\s*(?:들었|들음|이수했|이수함|땄|밖에\s*(?:안|못)))'
                     r'|(?P<cop>(?<![\d가-힣.\-/~])(?P<n4>(?:2[7-9]|[3-9]\d|1[0-3]\d)))' + _NOT_CREDIT + r'(?=\s*(?:인데|이고|이구|[고구](?=[\s,.~!]|$)|이야|야(?![가-힣])|임(?![가-힣])|이[에예][요여용염]|예요|입니[다당]|이네|이?구나|이?군요?(?![가-힣])|이거든|이?던데|이?더라|이당|이었|이요|요(?![가-힣])|이라\s*(?:함|고\s*(?:나|뜨|떠|적))|인\s*(?:듯|것\s*같)|[이일]\s*(?:걸|듯)|이려나|(?:쯤|정도)\s*(?:돼|됨|됐|될|이|임|인|들었|들은|들음|야(?![가-힣]))|되면|이면|/\s*130(?!\d)))'
                     r'|(?P<fix>(?<=\x00)(?P<n5>\d{1,3}(?:\.\d+)?))' + _NOT_CREDIT +   # '22 아니고 27야' — 고쳐 말한 수
                     r'|(?P<of>(?:(?<=중)|(?<=중\s)|(?<=중에\s)|(?<=중에서\s))(?P<n3>\d{1,3}))' + _NOT_CREDIT +
                                         r'|(?P<term>(?:(?<=학기)|(?<=학기\s)|(?<=학기에\s)|(?<=학기엔\s)|(?<=계절\s))(?P<n2>\d{1,2}))' + _NOT_CREDIT + r'(?=\s*(?:들|듣|신청|수강|이수|,|까지|(?:이랑|하고|그리고)?\s*(?:이번|다음|담)\s*학기|$))'   # '이번 학기 18 다음 학기 18 들으면'
                     r'|(?P<cur>(?:(?<=이번에\s)|(?<=요번에\s)|(?<=지금\s)|(?<=지금은\s)|(?<=현재\s))(?P<n6>\d{1,2}))' + _NOT_CREDIT + r'(?=\s*(?:듣(?!고\s*나)|수강|신청|들을|들으면|들어(?![가-힣])))'   # [12-26 F434] '이번에 15 듣고 있어'
                     r'|(?P<back>(?<![\d가-힣.])(?P<n7>\d{1,3}))' + _NOT_CREDIT + r'(?=\s*(?:은|는|이|가)\s*' + AREA + r'\s*(?:이고|고(?=[\s,])|인데|이에요|예요|입니다|이야|야(?![가-힣])|임(?![가-힣])|이거든))')   # '나머지 9는 자유선택이야'
_OTHER_TYPE = re.compile(r'(?:부|복수|연계|융합|이중|타|제\s*2)\s*전공|(?:타|다른)\s*(?:과|학과)|다전공|복전|부전(?!공)')
_REST_FREE = re.compile(r'(?:나머지|나머진|그\s*외|이외)(?:는|은|엔|에는|에|도)?\s*(?:학점\S{0,1}\s*)?(?:(?:다|모두|전부|싹)\s*)*(?:타\s*과|타\s*학과|다른\s*(?:과|학과)|딴\s*과|(?!컴퓨터|컴공|우리|저희)[가-힣]{2,7}학과)\s*(?:의\s*)?(?:전공|과목|수업|거|것|학점)\S{0,2}\s*(?:이에요|예요|이야|야|입니다|임|이고|이요|들었\S*|들은\s*거\S*|인데\S?|에요|고)?(?![가-힣])')   # [12-26 F409] '101학점이고 교양 34 전공 58 나머진 다 타과전공' — 다른 과 전공은 자유선택
_OUTSIDE = re.compile(r'(?:타|다른|딴)\s*(?:학\s*)?과\s*(?:의\s*)?(?:전공(?:\s*(?:과목|수업))?|과목|수업)')


def outside(raw):
    """[12-26 F435] '타과전공 9 들었는데'·'나머지 9는 타과전공이야' — 숫자 옆에 말한 타 학과 과목은 자유선택(담당자 77~78줄)으로 읽는다. 글자 수는 그대로 둔다."""
    def put(m):
        a, b = raw[:m.start()], raw[m.end():]
        after = re.match(r'\s*(?:은|는|이|가|을|를|도|만|으로|로)?\s*(?:(?:학점\S?|총|이미|지금|벌써|현재|딱|겨우|들은\s*(?:거|게|것|건)\S?)\s*)*\d{1,2}(?!\d)(?!\s*(?:개|과목|번|학기|학년))', b)
        before = re.search(r'(?<![\d.])\d{1,2}\s*(?:학점)?\s*(?:은|는|이|가)?\s*(?:(?:다|모두|전부)\s*)?$', a) and re.match(r'\s*(?:이고|인데|이야|이에요|예요|입니다|야(?![가-힣])|임(?![가-힣])|이거든|이요|이다)', b)
        return '자유선택'.ljust(len(m[0])) if after or before else m[0]
    return _OUTSIDE.sub(put, raw)


_PERSON = re.compile(r'친구|선배|후배|동기(?!\s*부여)|동생|언니|오빠|누나|(?<![가-힣])형(?:은|이|도|가)|(?<![가-힣])걔')
_OTHER_SUBJ = re.compile(r'(?:친구|선배|후배|동기|동생|언니|오빠|누나|(?<![가-힣])형|(?<![가-힣])걔)(?:들)?(?:은|는|이|가|도)(?![가-힣])')
_ME = re.compile(r'(?<![가-힣])(?:나|난|나는|나도|내|내가|저|저는|저도|전(?=\s)|제|제가)(?![가-힣])')
# ── 학점이 아닌 말: 남은 기간·졸업논문·학년 소개·이번 학기를 뺀다는 말
_COUNT = r'(?<![\d.])(\d{1,2}|한|두|세|네|다섯|여섯|일곱|여덟)'
TERM_COUNT = {'한': 1, '두': 2, '세': 3, '네': 4, '다섯': 5, '여섯': 6, '일곱': 7, '여덟': 8, '하나': 1, '둘': 2, '셋': 3, '넷': 4}
_SPAN = re.compile(r'(?:(?:앞으로|이제|지금부터|남은)\s*)*' + _COUNT + r'\s*(?:개\s*)?(학기|학년|년|개월|달)\s*(?:정도|쯤|이나)?\s*(?:이|가|은|는|만|밖에|도)?\s*(?:더\s*|안\s*)*'
                   r'(?:남[가-힣]*(?:\s*(?:상태|셈)[가-힣]*)?|동안|안에는?|안으로|만에|이내에?|다니[가-힣]*|다녀[가-힣]*|다닐[가-힣]*(?:\s*(?:거|건|예정|생각)[가-힣]*)?)'
                   r'|남은\s*학기\s*(?:가|는|은|수는?|수가)?\s*' + _COUNT + r'\s*(?:개\s*)?(학기)\s*(?:야|인데|이고|이야|이에요|예요|임|뿐)?[가-힣]{0,2}'
                   r'|(?:(?:남은|나머지|모자란|부족한)\s*(?:거|것|건|걸|게|학점)\S{0,2}\s*|(?:그거|그것|그걸|그\s*학점|이거|이걸)\S{0,1}\s*)?' + _COUNT + r'\s*(?:개\s*)?(학기)\s*(?:에|로|으로)\s*(?:걸쳐|나눠|나누|나뉘|고르게|똑같이|균등)[가-힣]*(?:\s*(?:들으면|들어야|이수하면|하면|채우면))?'
                   r'|' + _COUNT + r'\s*(?:개\s*)?(학기)\s*(?:이)?면(?![가-힣])')
EACH_TERM = re.compile(r'(?:(?:한|매|1)\s*학기|학기\s*(?:당|마다|별로?))\s*(?:에는|에|엔|마다|당)?\s*(?:(?:최소|적어도|평균|대략|보통|대충)\s*(?:으로|로)?\s*)*(?=몇|얼마|얼만)|(?:몇\s*학점|얼마\S{0,2})\s*씩')
_THESIS = re.compile(r'졸업\s*(?:논문|작품|시험|프로젝트|과제)\S{0,2}\s*(?:(?:아직|이미|벌써|다|안|못|이번에|곧|이제)\s*){0,3}(?:(?:썼|쓰고\s*있|쓰는\s*중|쓸\s*(?:예정|거)|냈|통과|합격|끝냈|끝났|제출|봤|했|준비)[가-힣]*(?:\s*(?:중|예정|상태)[가-힣]*)?|아직(?:이|임|요)[가-힣]*)|졸업\s*(?:논문|작품|시험)\S{0,2}\s*아직[가-힣]*')
_PROFILE = re.compile(r'(?:20)?\d\d\s*학번\S{0,4}|[1-6]\s*학년(?:\s*[12]\s*학기)?\s*(?:째|생)?\s*(?:이고|인데요?|이야|이에요|예요|입니다|임(?![가-힣])|이라\S{0,2}|(?:을|를|까지)?\s*(?:마쳤|마치고|끝났|끝내|끝냈|끝난|마친)[가-힣]*|재학\S{0,4}|다니[가-힣]*|올라[가-힣]*|됐[가-힣]*)')
_NOWTERM = r'(?:(?:이번|요번)\s*학기|(?:지금|현재|이번에|요번에)?\s*(?:듣는|듣고\s*있는|수강\s*중인|수강하는|신청한)\s*(?:거|것|과목|학점|수업)(?:들)?)'
_EXCEPT_NOW = re.compile(r'(?:이번\s*학기\S{0,1}\s*)?' + _NOWTERM + r'\S{0,2}?\s*(?:은|는|을|를)?\s*(?:빼고|빼면|말고|제외하고|제외하면|제외)(?![가-힣])')
_AFTER_NOW = re.compile(r'(?:(?:이번|요번)\s*학기\S{0,1}\s*)?' + _NOWTERM + r'\S{0,1}\s*(?:(?:다|모두|전부|무사히)\s*)*(?:(?:끝나|끝내|마치|마무리하|지나|통과하|패스하|듣고\s*나|들으|이수하)\S{0,1}면|(?:까지|도|를|을)?\s*(?:(?:다|모두|전부)\s*)?(?:포함하|합치|합하|더하|치|하|들으|이수하|통과하)면|(?:까지|도|를|을)?\s*포함(?:해서|하여|해)?|까지)\s*(?:(?:그럼|이제|총|전체|전부|합쳐서|합해서|다\s*해서|다)\s*)*$|종강\s*(?:하면|하고\s*나면|후에?)\s*(?:(?:그럼|이제|총|전체|전부)\s*)*$')
_NOW_HEAD = re.compile(r'(?:(?:지금|현재|이번에|요번에|(?:이번|요번)\s*학기(?:에는?|엔)?)\s*)?(?:듣는|듣고\s*있는|수강\s*중인|수강하는|신청한|신청해\s*(?:놓은|둔))\s*(?:게|건|거는|거|것은|것|과목(?:은|이)?|학점(?:은|이)?|수업(?:은|이)?)\s*(?:(?:총|모두|합쳐서?|합해서?|다\s*해서)\s*)*$')   # [12-26 F406] '지금 듣는게 교양3 전공9거든' — 이미 들은 학점으로 읽어 앞에서 말한 학점을 지움
_SET_HEAD = re.compile(r'(?:(?:다음|담|오는)\s*학기(?:에는?|엔)?\s*)?(?:들을|신청할|수강할|이수할|들으려는|신청하려는)\s*(?:게|건|거는|거|것은|것|과목(?:은|이)?|학점(?:은|이)?)\s*(?:(?:총|모두|합쳐서?|합해서?|다\s*해서)\s*)*$')
_AFTER_NEXT = re.compile(r'(?:다음|담|오는)\s*학기\S{0,1}\s*(?:(?:끝나|끝내|마치|지나|듣고\s*나)\S{0,1}면|까지\s*(?:(?:다|모두|전부)\s*)?(?:들으면|하면|치면|합치면|포함하면))\s*(?:(?:그럼|총|전체)\s*)*$')
_LEFT_HEAD = re.compile(r'(?:(?:남은|남아\s*있는|부족한|모자란|모자라는|(?:앞으로\s*)?(?:더\s*)?(?:들어야|채워야|이수해야)\s*(?:할|하는|되는|될))\s*(?:거|것|게|건|걸|학점|과목)\S{0,2}|(?<![가-힣])남은)\s*(?:(?:총|지금|아직|이제)\s*)*$')
_END = re.compile(r'[?!\n]+|\.(?!\d)|$')
_CUT = re.compile(r'몇|얼마|얼만|뭐|뭘|무엇|무슨|어느\s*정도|졸업(?!\s*잔여)')
_ASK_HEAD = re.compile(r'(?:남은|남아\s*있는|부족한|모자란|필요한|(?:더\s*)?(?:들어야|채워야|이수해야)\s*(?:할|하는|되는))\s*(?:이수\s*)?(?:학점|거|것|게|건|걸)|' + _CUT.pattern)
_FRAME = re.compile(r'(?P<now>(?:이번|요번)\s*학기|올해)(?!\s*까지)|(?P<next>(?:다음|담|다다음|그\s*다음|남은|마지막|막)\s*학기|내년|내후년|앞으로)(?!\s*까지)'
                    r'|(?P<season>(?:(?:이번|요번|오는|다음|담|올해|내년)\s*)?(?:(?:여름|겨울|하계|동계)(?:\s*(?:방학|학기|계절(?:\s*학기)?))?|계절(?:\s*학기)?|방학)(?:\s*(?:때|동안|에는|에|엔|으로|로)(?![가-힣]))?)(?!\s*(?:학기\s*)?까지)'
                    r'|(?P<past>(?:지난|저번|직전|첫)\s*(?:학기|여름|겨울|방학)|[1-4]\s*학년(?:\s*[12]\s*학기)?\s*(?:때|에|동안)|작년|재작년|20\d\d\s*(?:년|학년도)\s*(?:에|[12]\s*학기)|[12]\s*학기(?:에|때))(?!\s*까지)'
                    r'|(?P<today>지금|현재|요즘)(?!\s*까지)|(?P<had>(?:지금|현재|이제|여태|이번\s*학기|저번\s*학기|지난\s*학기|(?:재)?작년|지난\s*해|[1-4]\s*학년(?:\s*[12]\s*학기)?)\s*까지)')
# ── 풀이말: 동사 줄기 × 끝바꿈
_DO = r'(?:이수|수강|취득|완료|달성)'
_OK = r'(?:되|돼|된|될|됩|끝|충분|충족|졸업(?:이|인|임|할\s*수|가능|돼|된|이에요))'
_PASTV = (r'들었|(?:따|들어|채워)\s*(?:놨|놓았|뒀|두었)|들은(?!\s*지)|들음(?![가-힣])|들어서|땄|딴(?![가-힣])|땀(?![가-힣])|채웠|채운|채움(?![가-힣])|받았|받은|받음(?![가-힣])|찍었|찍은|찍음|모았|모은|쌓았|쌓은|끝냈|끝낸|끝냄|끝났(?!을)|끝남(?![가-힣])|마쳤|마친|마침(?![가-힣])|'
          + _DO + r'\s*(?:했|하였|한(?![가-힣])|함(?![가-힣])|됐|된(?![가-힣])|됨|완료|끝)|(?:완료|모음|클리어)(?![가-힣])|뿐(?=이|인|임|$|\s)|들어\s*(?:놨|놓은|놓았|둔|뒀)|(?:인정|취득)\s*(?:됐|됨|된|받았|받은|받음)|맞췄|맞춤(?![가-힣])|넘(?:겼|었|김(?![가-힣]))|초과(?:했|함)|했(?=고|는데|어|습|음|지만|거든|네|구|으니|다|던|지)|함(?![가-힣])|(?:으)?로\s*(?:다시\s*)?(?:고칠|고쳐|정정|바꿀|바꿔|수정|계산|해\s*(?:줘|봐)|치고|쳐)')
_PRED = re.compile('|'.join((
    r'(?P<short>(?:더\s*)?(?:(?:밖에\s*)?안\s*남(?:았|음|은)|남(?:았|음|아(?!\s*있는)|고|는데|는(?!\s*(?:학|거|것|건))|네|지|습)|남은\s*(?:상태|거\s*(?:야|지|예|임|고|라|맞|아니|아냐)|건데|셈)|부족|모자(?:라|란|랐|람)|모질라|덜\s*(?:들|채|이수|따))|(?:만\s*)?더\s*(?:들으면|채우면|이수하면|따면|하면)\s*(?:다\s*)?' + _OK + r'|더\s*(?:들어야|채워야|이수해야|따야|필요)|만\s*(?:들으면|채우면|이수하면|따면|하면)\s*(?:다\s*)?' + _OK + ')',
    r'(?P<rule>(?:들으면|채우면|이수하면|따면)\s*(?:다\s*)?' + _OK + r'|(?:되|될|채우|채울|맞추|맞출|넘으|넘기|넘길|만들|찍으)(?:려면|라면|려고)|들어야(?!지)|채워야|이수해야|따야|필요|이상|이하|기준|최소)',
    r'(?P<minus>빼(?:면|야|고|줘|서)|제외하(?:면|고))',
    r'(?P<no>(?:안|못)\s*(?:들었|들은|채웠|채운|이수|땄|들음)|빠져|취소|철회|드랍|드롭|포기)',
    r'(?P<now>듣고(?!\s*(?:나|싶|서))(?:\s*(?:있|잇)|요?(?![가-힣]))|듣는\s*(?:중|거|것|건|과목|상태)|듣는데|듣습니다|듣는다(?!면|고|\s*(?:치|하)면)|듣(?:네|거든|구)|들어요?(?![가-힣])|(?:이수|수강)\s*(?:중|하고\s*있|하는\s*중|하는데)|(?:수강\s*)?신청\s*(?:했|함(?![가-힣])|해\s*(?:놨|놓|둠|둔|뒀)|완료|한\s*(?:상태|거|것))|담아\s*(?:놨|놓|뒀|둠)|담았|넣었|넣음|넣어\s*(?:놨|놓)|잡았|짜\s*놨)',
    r'(?P<set>(?:들을|이수할|수강할|신청할|채울|딸|취득할|넣을|추가할)\s*(?:예정|거|건|것|계획|생각|꺼|껀|게|려|까\s*(?:하|생각|해|봐|싶|고)|듯|참)|들으려|들을라|(?:이수|수강|신청|취득|추가)\s*하려|따려|채우려(?!면)|(?:듣|신청하|이수하|수강하|채우)기로|들어야지|예정|계획(?:이|임|인)|추가(?:로)?\s*(?:돼|된|될|됩|되(?!면)|할)|추가(?=\s*(?:$|[?.!,~])))',
    r'(?P<if>들으면|들으믄|듣게\s*되면|듣는다면|듣는다고?\s*(?:치|하)면|들었다고?\s*(?:치|하)면|(?:이수|취득|수강|신청|추가|달성)\s*(?:하면|한다면|되면|했다고?\s*(?:치|하)면)|따면|딴다면|채우면|채운다면|넣으면|보태면|더하면|하면|추가면|들어도|이수해도|들을\s*(?:때|경우|시)|듣고\s*나(?:면|서))',
    r'(?P<past>' + _PASTV + r'|있(?=어|고|는데|음|습|거든|네|다|지|구))')))
_ASKING = re.compile(r'\s*(?:(?:는\s*)?(?:거|건|것)(?:야|예요|에요|지|죠|맞\S*|인가요?|가요?)?|나요?|냐|니|ㄹ까요?|까요?|어요?|아요?|요|죠|지요?|니까|습니까|는지|던가|ㄴ가요?|가요?|이야|이에요|야|예요)?\s*(?:맞\S*\s*)?(?:\?|$)')
_Q_END = re.compile(r'\s*(?:는\s*(?:거|건|것)(?:야|예요|에요|지|죠|맞\S*|가요?)?|(?:건가|것인가|거냐|거니|걸까)\S{0,2}|나요?|냐|니|까요?|죠|지요?|니까|습니까|는지|던가|가요?)\s*$')
_COP = re.compile(r'\s*(?:정도|쯤|가량)?\s*(?:밖에\s*(?:안\s*(?:되|돼|들)\S{0,3}|못\s*들\S{0,3}|없\S{0,2})|(?:이고|[고구](?=[\s,.~!]|$)|인데[요용염]?|이?[에예][요여용염욤]|입니[다당]|이?란다(?![가-힣])|이?여(?![가-힣])|이얏|이야|야(?![가-힣])|이지요?(?![가-힣]|만)|이죠|임(?![가-힣])|이며|이구|이래(?![가-힣])|이라서?|이니까?|이거든|거든요?(?![가-힣])|이요|이네|이었|였|해서|인\s*(?:상태|거|것|셈)\S{0,2}(?:\s*같\S{0,3})?|이?래(?![가-힣])|이?라고\s*(?:나오|나와|나옴|뜨|떠|뜸|적혀|(?:되어|돼)\s*있)\S{0,3}|이?더라\S{0,3}|인\s*듯\S{0,2}|인가\s*봐\S{0,1}|인가(?![가-힣])|이?구나(?![가-힣])|이?군요?(?![가-힣])|[일이]\s*(?:걸|껄|거야|거예요|거에요|겁니다|듯|텐데|지도\s*몰라)\S{0,2}|이?던데\S{0,1}|이?(?:당|얌|얍)(?![가-힣])|요(?![가-힣])|이?려나(?![가-힣])|이었나(?![가-힣])|[ㅇㅋㅎㄱ]+|이?라네\S{0,1}|이?라(?:는|던)데\S{0,1}))')
_SAME = re.compile(AREA + r'\s*' + _J + r'\s*(?:(?:학점|거|것|건)' + _J + r'\s*)?(?:(?:아까|전에|위에|앞에|처음에|방금|원래)\S{0,2}\s*(?:말한\s*)?(?:거|것|대로|거랑|것과)?\s*)*(?:그대로|똑같|같(?:아|고|음)|변함\s*없|안\s*바뀌|맞(?:아(?![가-힣])|고|음|습|았|는데))[가-힣]{0,3}')   # '교양은 아까 그대로'
_NOT_THAT = re.compile(r'(?<![\d.])(\d{1,3}(?:\.\d+)?)\s*(?:학점)?\s*(?:이|가)?\s*(?:아니고|아니라|아니구|아니라고)\s*,?\s*(?=(?:' + AREA + r'\s*' + _J + r'\s*)?\d{1,3})')   # '전공 70 아니고 75야'
_COP2 = re.compile(r'\s*(?:정도|쯤|가량)?\s*(?:이|가)?\s*(?:됐|되었|되는데|되고|된다(?!면)|돼(?:요|서|있)?(?![가-힣])|됨(?![가-힣])|된\s*(?:상태|거|것)\S{0,2}|될\s*(?:걸|껄|거야|거예요|거에요|듯)\S{0,1}|맞(?:을\s*(?:걸|껄|거야|거예요|거에요|듯|텐데)|음|는\s*듯)\S{0,1})')
_BARE = re.compile(r'\s*(?:정도|쯤|가량)?\s*(?:이랑|랑|하고|과|와|에다가?|에|으로|로|이|가|은|는|을|를|도|만|취득|이수|찍었는데|찍었고|네요?|이지만|지만)?\s*[,.·…/+&~!;:)(ㅠㅜㅋㅎ]*\s*(?:(?:그리고|또|이제|근데|그럼|그러면|그런데|총|다|해서|합쳐서?|합해서?|모두|도합|합계|전부|나머지|더하면|더해서)\s*)*[,.·)]*\s*')
_COP_IF = re.compile(r'\s*(?:정도|쯤)?\s*(?:(?:이|가)?\s*되면|이면|이라면|라면|면(?![가-힣])|일\s*(?:때|경우))')
_ALL = r'(?:다|모두|전부|꽉|완전히|싹|마저|올)'
_LIST = AREA + r'(?:\s*' + _AND + r'?\s*(?:또\s*)?' + AREA + r')*'
_DONE = r'(?:' + _PASTV + r'|끝(?:났|남(?![가-힣])|난|마쳤)?|됐|되었|됨(?![가-힣])|돼\s*있|된\s*(?:상태|거|것)|찼|참(?![가-힣])|이수(?![가-힣])|완료|클리어|충족|만족)'
FULL = re.compile(r'(?:남은\s*|나머지\s*)?' + _LIST + r'\s*' + _J + r'\s*(?:둘\s*)?(?:(?:(?:졸업\s*)?(?:학점|요건|기준|쪽|과목)|\d+\s*(?:과목|개)|(?:필요한|들어야\s*(?:할|하는))\s*(?:거|것|건|과목|학점))' + _J + r'\s*)?(?P<near>거의|얼추|대충|아직)?\s*(?:(?:이미|벌써|일단|이제|진작|그럼|그러면)\s*)*'
                  r'(?:(?:' + _ALL + r'\s*){1,2}' + _DONE + r'|(?P<alone>채웠|채움(?![가-힣])|끝(?:냈|났|남(?![가-힣])|냄(?![가-힣])|이|인|임|(?![가-힣]))|(?:이수\s*)?완료|올\s*클(?:리어)?|클리어|충족|만족|충분(?:해|하|함)|맞췄|맞춤(?![가-힣])|초과(?:했|함|해서|하고|로)|넘(?:겼|김)|넘게\s*(?:들었|이수했)|(?:더\s*)?안\s*들어도\s*(?:되|돼|된)|(?:더\s*(?:이상\s*)?)?(?:(?:신경|걱정)\S{0,1}\s*(?:안\s*(?:써도|해도)|쓰지\s*않아도|하지\s*않아도|꺼도)|그만\s*들어도)\s*(?:되|돼|된|될)|(?:더\s*)?안\s*남았|남은\s*(?:거|것|게|학점)\S{0,1}\s*없)'
                  r'|(?P<if>' + _ALL + r'\s*(?:들으면|이수하면|따면|채우면|끝내면|하면|마치면|들을\s*(?:때|경우|예정|거|건|계획|생각)|채울\s*(?:때|경우|예정|거|건|계획|생각)|들어도|채워도)|채우면|끝내면|마치면))')
NONE = re.compile(AREA + r'\s*' + _J + r'\s*(?:(?:학점|과목)' + _J + r'\s*)?(?:(?:아직\s*(?:하나도\s*)?|하나도\s*|전혀\s*|아예\s*)(?:안|못)\s*(?:들었|들은|이수했|이수한|채웠|들음)|안\s*(?:들었(?!으면|는지)|들음(?![가-힣])|이수했(?!으면|는지))|(?:(?:아직|하나도|전혀|아예)\s*)?없(?=어|고|음|는데|습|다|네|지))')
THAT = re.compile(r'(?:그거|그것|이거|이것|저거|그\s*과목들?|이\s*과목들?|그\s*학점|그렇게|이렇게|이번\s*학기(?:\s*(?:거|것))?|(?:지금\s*)?듣는\s*(?:거|것|과목))(?:까지|도|를|을|만)?\s*(?:(?:다|모두|전부|까지)\s*)?(?:들으면|이수하면|따면|마치면|끝나면|끝내면|하면|합치면|합하면|포함하면|더하면)')
_HEADER = re.compile(r'(?:전공|교양)\s*(?:은|는|이|가|에서|쪽은)?\s*$|(?:(?:이번|요번|다음|담)\s*학기|지금|현재)\S{0,2}\s*$')
_THEN = re.compile(r'\d\s*(?:학점)?\s*(?:을|를|은|는)?\s*(듣고|이수하고|채우고|따고)\s+(?=' + AREA + r'\s*' + _J + r'\s*(?:' + _FILL + r'\s*){0,2}\d)')
_TOPPED = re.compile(r'\s*(?:까지|도|을|를|이랑|랑|하고)?\s*(?:다\s*|모두\s*|전부\s*)?(?:합치면|합하면|더하면|보태면|포함하면|포함해서|포함하여|합쳐서|합해서|더해서)')
_TAKEN_NOW = re.compile(r'(?:지금\s*|현재\s*)?(?:듣는|듣고\s*있는|수강하는|수강\s*중인|신청한)\s*$')
_AREA_BACK = re.compile(r'\s*(?:은|는|이|가)?\s*' + AREA + r'\s*(?:이고|고(?=[\s,])|인데요?|이에요|예요|입니다|이야|야(?![가-힣])|임(?![가-힣])|이며|이구|이었|였)')
_MANY = re.compile(r'\s*(?:짜리|씩)\s*(?P<area>' + AREA[1:-1] + r')?\s*(?:과목|수업|강의)?\s*(?P<many>하나|한|둘|두|셋|세|넷|네|다섯|여섯|\d{1,2})\s*(?:개|과목|번)?')
_ADD = re.compile(r'학점\s*(?:도|까지)|추가|거기|여기에|또(?!는)|그리고|그\s*(?:다음|담)\s*(?:학기|해)|이어서|(?:교양|전공|전필|전선|자유\s*선택|자선)도')
_MORE = re.compile(r'(?<![가-힣])(?:더|추가로|추가)(?![가-힣])')
_SUM_BEFORE = re.compile(r'들으면|이수하면|따면|하면|까지|포함|합쳐|합치|합하|더하|되면|마치면|끝나면|들어서|들어(?![가-힣])')
_BREAKS = re.compile(r'\d\s*[~∼]\s*\d|최대\s*\d|재수강|(?<!짜리)(?<!짜리\s)(?<!\d)(?<!짜리\s교양\s)(?<!짜리\s전공\s)(?:\d{1,2}|(?<![가-힣])(?:한|두|세|네|다섯|여섯)|몇)\s*(?:과목|개)(?!\s*(?:영역|구분|학기))|부전공|편입|전과(?![가-힣])|[A-F][+0]?\s*(?:학점|\d)|보다\s*\d')
_DONE = r'(?:함(?![가-힣])|했(?!을)|한(?=\s*(?:상태|거))|채웠|채움|채운|들었|들음|들은|이수|끝(?!나면|내면)|완료|충족|됐|됨|돼|찼)'
ELSE_DONE = re.compile(r'(?:나머지|나머진|나머질|다른|딴|그\s*외|이외)\s*(?:의\s*)?(?:거|것|건|게|걸|구분|요건|학점|과목|영역|부분|쪽)?\s*(?:들)?(?:은|는|엔|에는|에|도|이|가|를)?\s*(?:이미|벌써|일단|이제)?\s*(?:(?:다|모두|전부|싹)\s*)+' + _DONE + r'|(?:나머지|나머진|다른\s*(?:거|것|건)|딴\s*(?:거|것|건))\S{0,1}\s*(?:끝났|끝냈|완료|충족)')   # [12-26 F373] '전선만 12학점 남았어 다른건 다함'
_BUT_ALL = re.compile(r'\s*(?:나머지\S{0,1}\s*)?(?:(?:다|모두|전부|싹)\s*)+' + _DONE + r'\S{0,4}')   # '교양 6학점 빼고 다 채웠어'
_LEFTOVER = re.compile(r'(?<![가-힣])(?:못|안|덜)(?![가-힣])|못\s*들|안\s*들|빼고|빼면|말고|제외|대신|듣는|듣고|수강|신청|들으면|들을|채우면|(?:이번|요번|다음|담)\s*학기(?!\s*까지)|계절|방학|거의')
_LEAD = re.compile(r'(?:는데|인데|고|서|요|니까|지만|면|다|까지|에|때|학기|방학|계절)$|^(?:나는|저는|내가|제가|나도|저도|그럼|그러면|근데|그런데|혹시|만약|만약에|그리고|다시|이미|벌써|지금|현재|이제|여태|모두|전부|합쳐|겨우|고작|대략|대충|추가로|우선|일단|아직|신입생|안녕하세요|교수님|학년)$')
_FIX = {'엇': '었', '햇': '했', '됏': '됐', '웟': '웠', '땃': '땄', '앗': '았', '잇': '있'}
_TYPO = re.compile(r'(?<=[가-힣])(?<!무)(?:엇|앗)(?=[어고는음습네지구거던다])|(?:햇|됏|웟|땃)(?=[어고는음습네지구거던다으])|잇(?=[어고는음습네지구거던다])')
_LOOSE_CREDIT = re.compile(r'(?<![\d.\-~/])(?:[3-9]\d|1[0-3]\d)(?![\d.\-~/])(?!\s*(?:학번|학년|학기|년|월|일|시|분|번|세|살|명|주|차|%|퍼|점대|쪽|페이지))')
_LOOSE_NUMBER = re.compile(r'(?<![\d.])\d{1,3}(?:\.\d+)?(?![\d.])(?!\s*(?:학번|학년|학기|년|월|일|시|분|번|세|살|명|주|차|%|퍼|점대))')
_SPLIT = re.compile(r'(?:최소|심화)\s*전공\S{0,3}(?:\s*(?:학점|요건|쪽)\S{0,2})?(?:\s*(?:다|얼마나|이미|벌써|이제))*(?:\s*(?:채운|채웠|채워|끝|된|됐|충족|남)\S{0,6})?')   # [F370] 전공선택을 최소전공 몫과 심화전공 몫으로 나눠 물음
# ── 묻는 말
_ASKED = re.compile(r'몇|얼마|얼만|뭐|뭘|무엇|무슨|어느\s*정도|(?:남은|남아\s*있는|부족한|모자란|필요한|(?:들어야|채워야|이수해야)\s*(?:할|하는|되는))\s*(?:이수\s*)?(?:학점|거|것|게|건|걸)')
_NEEDS = re.compile(r'남|더|부족|모자|필요|(?:들어|이수해|채워|따|수강해)야|(?:들으|이수하|채우|따|수강하)면|졸업\s*(?:학점)?\s*(?:때|할\s*때|하기|전|하는\s*(?:데|때))?\s*까지(?:는|은|만)?\s*(?:총\s*)?(?:몇|얼마|얼만)|졸업\s*(?:하려면|할려면|할라면|하는데|학점\S{0,1})\s*(?:총\s*)?(?:몇|얼마|얼만)')
_OTHER_ASK = re.compile(r'과목|몇\s*학[기년]|언제|걸[려릴리]|등록|휴학|복학|자퇴|재수강|평점|성적|경고|시험|논문|작품|인증|토익|영어|신청|최대|상한|제한|교류|인정|조기|유예|연기|순서|먼저|뭐부터|추천|수업|강의|교수|시간표|장학|전과|편입|부전공|복수|이중|융합|다전공|학번|재학|학위|뜻|의미|무슨\s*말|왜|차이|배분|권장|편성|이론|실습|시수|빼고|빼면|말고|제외|대신|영역|들을\s*수|비중|비율|퍼센트|%|프로(?![그젝세필])')
_SHIFT = re.compile(r'학생(?!증)|사람|라면|다면|경우|보통|원래|규정|기준|누구|다른|우리\s*과|다\s*전공')


_INSIDE = {'전공필수': '전공', '전공선택': '전공', '최소전공': '전공', '심화전공': '전공', '기초교양': '교양', '균형교양': '교양', '확대교양': '교양', '교양잔여': '교양'}


def area_of(word):
    w = re.sub(r'\s', '', word or '')
    return _NAME.get(w, w) or None


def _together(names):   # 나란히 말한 구분을 합친 학점의 구분('교양 전공 합쳐서 90학점') → 구분 또는 None(총학점), 셈할 수 없으면 ''
    s = set(names)
    if '교양' in s and '전공' in s or '교양' in s and {'전공필수', '전공선택'} <= s: return None
    if s == {'전공필수', '전공선택'} or s == {'최소전공', '심화전공'}: return '전공'
    if {'기초교양', '균형교양'} <= s and s <= {'기초교양', '균형교양', '확대교양', '교양잔여'}: return '교양'
    return next(iter(s)) if len(s) == 1 else ''


def _sent(t, at):   # 이 자리가 든 문장의 끝(물음표 자리 포함)
    m = _END.search(t, at); return m.start(), m[0]


def _last_end(t, at):
    return max([m.end() for m in _END.finditer(t[:at]) if m[0]] + [0])


def _asked_after(t, at):
    """풀이말 바로 뒤가 묻는 끝인가 — '되는 거지?'·'되나요'. 뒤에 말이 더 이어지면('되고 전공은…') 묻는 말이 아니다."""
    end, mark = _sent(t, at); rest = t[at:end]
    return bool(_ASKING.fullmatch(rest + ('?' if '?' in mark else ''))) and ('?' in mark or bool(_Q_END.fullmatch(rest)))


_ONLY = re.compile(r'\s*(?:(?:아니다|아니야|아니요|아니|아|앗|엇|참|근데|잠깐만?|미안|죄송\S{0,2})[\s,.!~]+)*(?P<n>\d{1,3})\s*(?:학점)?\s*(?:이야|야|이네요?|네요?|이에요|예요|에요|이요|요|임|입니다|이었\S{0,3}|였\S{0,3}|이다|다|이지|지)?[\s.!~ㅋㅎㅠㅜ]*')   # '아니 12야' — 바로 앞에서 말한 학점 하나를 고쳐 말함


def _amount(m):
    """학점 말 하나 → (구분 글자, 학점)."""
    if any(m[k] for k in ('bare', 'term', 'cop', 'of', 'fix', 'cur', 'back')): return None, Decimal(next(m[k] for k in ('n', 'n2', 'n3', 'n4', 'n5', 'n6', 'n7') if m[k]))
    g = m.groups(); return (g[0] or g[2]), Decimal(next(x for x in (g[1], g[3], g[4], g[5]) if x))


def read(text, need=None):
    """한 질문 → {'글', '학점': [{'글자','구분','학점','상태','때','자리','끝'}], '묻는 말', '남은 말', '읽음'}. need: {구분 또는 None(졸업): 원문 기준 학점}."""
    said = unicodedata.normalize('NFC', str(text or '')); need = need or {}
    said_ = re.sub(r'(?<=\d)일(?=\s*(?:걸|껄|거야|거예요|거에요|겁니다|듯|텐데|지도))', '이', re.sub(r'[~～](?!\s*\d)', ' ', said))      # [12-26 F511] '전공은 46~'·'전공은 46일걸'(날짜가 아님) — 글자 수는 그대로
    raw = outside(_TYPO.sub(lambda m: _FIX[m[0]], said_))   # '들엇는데'·'햇어' — 글자 수가 같은 오타만 바로잡아 읽음(인용은 쓴 그대로)
    out = {'글': raw, '타과 전공': [m.start() for m in _OUTSIDE.finditer(said) if '전공' in m[0] and raw[m.start():m.end()].startswith('자유선택')], '학점': [], '묻는 말': '', '남은 말': '', '읽음': not (_OTHER_TYPE.search(_REST_FREE.sub(' ', raw)) or _BREAKS.search(raw)), '한 학기에': bool(EACH_TERM.search(raw))}
    mask, blank, items = [False] * len(raw), [False] * len(raw), out['학점']; wrong = []
    def eat(a, b, away=False):
        for i in range(a, b):
            mask[i] = True
            if away: blank[i] = True
    # ① 학점이 아닌 말을 가림
    for m in _SPAN.finditer(raw):
        g = [x for x in m.groups() if x]
        if g[1] in ('학기', '년', '학년'): k = TERM_COUNT.get(g[0]) or int(g[0]); out['학기 수'] = k if g[1] == '학기' else 2 * k
        eat(m.start(), m.end(), True)
    for m in list(EACH_TERM.finditer(raw)): a, b = (m.end() - 1, m.end()) if m[0].endswith('씩') else (m.start(), m.end()); eat(a, b, True)
    for m in _REST_FREE.finditer(raw): eat(m.start(), m.end(), True); out['나머지 자유선택'] = True
    for m in _THESIS.finditer(raw):   # '졸업논문은 아직 안 썼어요. 졸업까지 몇 학점 남아요?' — 묻는 말이 아니라 알리는 말
        if '?' not in _sent(raw, m.end())[1] or re.search(r'졸업(?!\s*잔여)|몇|얼마', raw[m.end():_sent(raw, m.end())[0]]): eat(m.start(), m.end(), True)
    for r in (_PROFILE, _EXCEPT_NOW):
        for m in r.finditer(raw): eat(m.start(), m.end(), True)
    for m in _NOT_THAT.finditer(raw): eat(m.start(), m.start(2) if m[2] else m.end(), True); wrong.append((m.end() if not m[2] else m.end(2), Decimal(m[1])))
    for m in _SAME.finditer(raw):   # 고쳐 말하면서 다른 구분은 그대로라고 함
        if '?' not in _sent(raw, m.end())[1]: eat(m.start(), m.end(), True)
    for m in _THEN.finditer(raw):
        if re.search(r'(?:이번|요번)에\s*(?:총\s*)?\d{1,2}$', raw[:m.start() + 1]): continue      # [12-26 F478]
        eat(m.start(1), m.end(1), True)   # '교양 30 듣고 전공 60 들었어'의 듣고는 뒤 학점의 풀이말을 함께 씀
    t = ''.join(' ' if b else c for c, b in zip(raw, blank))
    for at, _v in wrong:
        if t[at - 1:at] == ' ' and not re.search(AREA + r'\s*' + _J + r'\s*$', t[:at]): t = t[:at - 1] + '\x00' + t[at:]   # 앞에 구분 이름이 있으면('전공 70 아니고 75') 그 이름과 이어 읽음
    found = list(MENTION.finditer(t)); frames = list(_FRAME.finditer(t)); preds = []; heads = []
    whole = [m for m in list(FULL.finditer(t)) + list(NONE.finditer(t)) if not any(m.start() < x.end() and x.start() < m.end() for x in found)]
    whole = [m for m in whole if m.re is not NONE or not any(x is not m and x.re is FULL and x.start() < m.end() and m.start() < x.end() for x in whole)]
    # ② 학점 말마다 상태
    for k, m in enumerate(found):
        w, n = _amount(m); s, e = m.start(), m.end(); nx = found[k + 1] if k + 1 < len(found) else None; prev_end = found[k - 1].end() if k else 0
        slash = re.match(r'\s*/\s*(\d{2,3})(?:\s*학점)?(?![\d.])', t[e:])   # '교양 30/34', '90/130'
        if slash and Decimal(slash[1]) == need.get(area_of(w)): eat(e, e + slash.end()); e += slash.end()
        many = _MANY.match(t, e); flags_times = False   # '3학점짜리 두 개' → 6학점
        if many: n *= TERM_COUNT.get(many['many']) or int(many['many']); eat(e, many.end()); e = many.end(); w = w or many['area']
        elif re.match(r'\s*씩', t[e:]) or re.search(r'(?:(?:한|매|1)\s*학기|학기\s*(?:당|마다))\s*(?:에|마다)?\s*$|각각\s*$', t[:s]):   # '두 학기 동안 18학점씩', '이번 학기랑 다음 학기에 18학점씩'
            times = out.get('학기 수') or (2 if re.search(r'이번\s*학기\S{0,2}\s*(?:,|와|과|랑|하고)?\s*(?:다음|담)\s*학기', t[:s]) else None); g = re.search(_COUNT + r'\s*(?:개\s*)?학기', t[e:]); times = times or g and (TERM_COUNT.get(g[1]) or int(g[1]))
            c0 = re.search(r'(?:(?:한|매|1)\s*학기|학기\s*(?:당|마다))\s*(?:에|마다)?\s*$|각각\s*$', t[:s]); c0 and eat(c0.start(), s)
            if times: flags_times = True; n *= times; b = re.match(r'\s*(?:씩)?\s*(?:' + _COUNT + r'\s*(?:개\s*)?학기(?:동안|를|만|간)?)?', t[e:]); eat(e, e + b.end()); e += b.end(); out['학기 수'] = None; f0 = re.search(r'이번\s*학기\S{0,2}\s*(?=(?:다음|담)\s*학기)', t[:s]); f0 and eat(f0.start(), f0.end())
            else: out['읽음'] = False
        side = re.search(r'(' + AREA + r'(?:\s*' + _AND + r'?\s*' + AREA + r')*)\s*(?:' + _AND + r'|둘)?\s*$', t[prev_end:s]) if w else None   # '교양이랑 전공 합쳐서 90학점'
        if side and re.search(_SUMWORD + r'|총|모두|전부|다', re.sub(AREA, '', m[0])):
            w = _together([area_of(a) for a in _AREAS.findall(side[1])] + [area_of(w)]); eat(prev_end + side.start(), s); s = prev_end + side.start(); out['합쳐 말함'] = True
            if w == '': out['읽음'] = False
            w = w or None
        up = re.search(r'(전공|교양)\s*(?:은|는|이|가|에서|에서는|쪽은)?\s*$', t[prev_end:s]) if w and not side else re.search(r'^(전공|교양)\s*(?:은|는|이|가)?\s*$', side[0]) if side and not out.get('합쳐 말함') else None   # '전공은 전필 15 전선 45' — 묶음 이름
        if up and area_of(up[1]) in ('전공', '교양') and _INSIDE.get(area_of(w)) == area_of(up[1]): b = (prev_end + (side.start() if side else up.start())); eat(b, s)
        w = w or next((x['구분'] for x in items[-1:] if x['상태'] == RULE and re.fullmatch(r'\s*(?:중에?서?|가운데)\s*(?:(?:이미|벌써|지금|현재|지금까지)\s*)?', t[x['끝']:s])), None)
        end, mark = _sent(t, e); cut = _CUT.search(t, e, end); lim = cut.start() if cut else end
        p = _PRED.search(t, e, end); p = p if p and p.start() < lim else None; f = next((x for x in frames if x.start() >= e and x.start() < lim), None)
        own = next((x for x in reversed(frames) if x.end() <= s and x.start() >= max([_last_end(t, s)] + [y.end() for y in preds if y.end() <= s])), None)
        if f and (p is None or f.start() < p.start()):
            if p is None or any(f.end() <= x.start() < p.start() for x in found): p = None   # 다음 말의 때('교양 30학점 전공 60학점, 이번 학기에 전공 9학점 듣고 있는데')
            else: own = f   # '전공 9학점 이번 학기에 듣고 있는데'
        stop = min([x.start() for x in whole if x.start() >= e], default=None)   # '전공 60 교양 끝' — 뒤의 '다 채웠다'는 말은 이 학점의 풀이말이 아님
        if stop is not None and nx and nx.start() < stop: stop = None
        if stop is not None: lim = min(lim, stop); p = p if p and p.start() < stop else None; f = f if f and f.start() < stop else None
        when = own.lastgroup if own else None; how, tail = None, t[e:end]; back = None if w or side else _AREA_BACK.match(tail)
        if back and nx and e + back.start(1) >= nx.start(): back = None
        if back: w = back[1]; eat(e, e + back.end())
        by_time = PAST if when in (None, 'today', 'had') else {'now': NOW, 'next': SET, 'season': SET}.get(when, PART)
        cop_if, cop = _COP_IF.match(tail), _COP.match(tail) or _COP2.match(tail); flags = {}
        among = re.match(r'\s*(?:중에?서?|가운데)(?![가-힣])\s*', tail); gap = t[e:nx.start()] if nx else ''
        late = bool(nx and nx.start() < lim and (p is None or p.start() >= nx.start()) and not (f and f.start() < nx.start()))   # 풀이말이 바로 뒤 학점의 것
        if re.match(r'\s*(?:을|를|은|는|만)?\s*' + _COUNT + r'\s*(?:개\s*)?학기\s*(?:에|로|으로)\s*(?:걸쳐|나눠|나누|나뉘)', raw[e:]): how = ASK   # '40학점을 두 학기에 나눠 들으면'의 40은 들은 학점이 아님
        elif back: how = by_time; flags['맨말'] = when is None
        elif among and nx and nx.start() - e - among.end() <= 12 and n != need.get(area_of(w)) and _amount(nx)[1] < n: how = by_time if by_time in (NOW, SET) else PAST      # [12-26 F478] '이번 학기 18학점 가운데 전공 12야'의 18은 듣는 학점
        elif among or re.search(r'졸업\s*(?:이수\s*|소요\s*)?학점\S{0,1}\s*$', t[:s]) and not w and n == need.get(None): how = RULE
        elif _TOPPED.match(tail) and (when in ('now', 'next', 'season') or _TAKEN_NOW.search(t[:s])): how = SET if when in ('next', 'season') else NOW; b = _TAKEN_NOW.search(t[:s]); b and eat(b.start(), b.end())
        elif '?' in mark and re.fullmatch(r'\s*(?:이|가|은|을|를)?\s*(?:다\s*)?(?:채워지|채워져|채워질|넘|되|돼|될|가능)\S{0,6}(?:\s\S{1,4})?\s*', tail): how = ASK; flags['충분한지'] = True
        elif cop_if:
            enough = bool(re.match(r'\s*(?:되|돼|충분|끝)', tail[cop_if.end():])) and '되면' not in cop_if[0]; how = (ASK if _asked_after(t, e + cop_if.end() + 1) else RULE) if enough else PAST; eat(e, e + cop_if.end()); flags.update({'충분한지': True} if enough else {}, 이면=True)
            if how == PAST and when in ('now', 'next', 'season'): how = AFTER if '되면' in cop_if[0] else NOW if when == 'now' else SET; flags.pop('이면')
        elif '?' in mark and re.match(r'\s*(?:은|는|이|가|을|를)\s+(?:\S+\s+){0,2}?(?:뭐|뭘|무엇|무슨|어떤|어떻|어떡|왜|어디|언제|어느)', tail) and not (p and p.lastgroup in ('past', 'now', 'set')): how = ASK
        elif re.match(r'\s*(?:이|가)?\s*(?:맞(?!을\s*(?:걸|껄|거|듯|텐)|음|는\s*듯)|아니)', tail) or not tail.strip() and '?' in mark or cop and _asked_after(t, e + cop.end()) and '?' in mark and not re.match(r'\s*(?:인데|이고|이며)', tail): how = IF if own and when in ('now', 'next', 'season') or re.search(r'(?:추가로|거기에|여기에|또)\s*$', t[:s]) else ASK
        elif re.fullmatch(r'\s*(?:을|를|만)?\s*더\S{0,1}\s*', tail): how = IF; eat(e, end)
        elif cop: how = by_time; eat(e, e + cop.end()); flags['맨말'] = when is None
        elif late and _BARE.fullmatch(_HEADER.sub('', gap)) and not (n == need.get(area_of(w)) and re.fullmatch(r'\s*(?:까지|까진|까지는|에서)\s*', gap)): how = '이음'
        elif p and not (nx and p.start() >= nx.start()):   # 다음 학점 뒤의 풀이말은 이 학점의 것이 아님
            g = p.lastgroup; more = '더' in t[e:p.end()]
            if g in ('rule', 'short') and '면' in p[0] and re.search(r'졸업(?!이|인|임)', p[0]) and (when in ('now', 'next', 'season') or more or flags_times): g = 'if'; p = re.compile(r'(?:만\s*)?(?:더\s*)?[가-힣]+면').match(t, p.start())
            preds.append(p); eat(p.start(), p.end()); word = re.sub(r'\s', '', p[0]); only = bool(re.search(r'만(?![가-힣])', t[e:p.end()])) or t[e:p.end()].lstrip().startswith('만')
            if g == 'past' and word in ('듣고', '들어', '들어요') and re.search(r'(?:이번|요번)에\s*(?:총\s*)?$', t[prev_end:s]): g = 'now'      # [12-26 F478] '이번에 18학점 듣고 전공은 12야'
            if g == 'past':
                plus = bool(_MORE.search(t[max(s - 5, 0):p.start()])); how = PAST if when in (None, 'today', 'had') or plus and when != 'now' and when != 'next' else NOW if when == 'now' else PART
                if when == 'now' and own[0].startswith('올해'): how = PAST; plus = True   # '작년까지 80학점 들었고 올해 30학점 들었어요' — 올해 이미 들은 것
                if plus and how == PAST: flags['더함'] = True
            elif g == 'now': how = SET if when in ('next', 'season') else PAST if when == 'had' and own[0].startswith(('작년', '재작년', '지난')) else NOW
            elif g == 'set': how = NOW if when == 'now' and '추가' in word else SET; flags.update({'보탬': True} if '추가' in word else {})
            elif g == 'if': how = GOAL if ('채우' in word or '채운' in word) and not more else NOW if when == 'now' and not more else IF
            elif g == 'short': flags.update({'만': True} if re.search(r'만(?![가-힣])|뿐|밖에', t[s:p.end()]) and not re.match(AREA + r'\s*(?:은|는)(?![가-힣])', t[s:e]) else {}); how = (ASK if only else IF) if '면' in word and _asked_after(t, p.end()) else ASK if _asked_after(t, p.end()) and '?' in mark else SHORT; flags.update({'덜': True} if word.startswith('덜들') else {'남은지': 2 if '졸업' in word or '졸업' in t[:s] else 1} if how == ASK and not w else {})
            elif g == 'rule': how = ASK if _asked_after(t, p.end()) else RULE; flags.update({'충분한지': True} if '면' in word else {})
            elif g == 'minus' and p[0].endswith('고') and _BUT_ALL.match(t, p.end()): how = SHORT; flags['만'] = True; b = _BUT_ALL.match(t, p.end()); eat(b.start(), b.end())
            elif g == 'minus': how = PAST; n = -n; flags.update({'더함': True, '뺌': True})   # '전공 3학점 빼면?'
            else: how = PART; flags['안 들음'] = True   # '교양 6학점 못 들었어'
        else:   # 풀이말이 없음('교양 30 전공 60, 졸업까지 몇 학점?') — 모르는 말이 이어지면 읽지 못한 것('교양 50학점까지 졸업학점으로 인정되지?')
            gap = t[e:min([lim] + ([nx.start()] if nx else []))]; same = n == need.get(area_of(w))
            if f and f.start() >= e: gap = gap[:max(0, f.start() - e)]
            g = re.search(AREA + r'\s*(?:으로|로)?\s*$', gap)
            if nx and g and area_of(g[1]) == area_of(_amount(nx)[0]): gap = gap[:g.start()]   # '교양 34 자유선택으로 졸업잔여 15야'
            how = RULE if re.match(r'\s*(?:짜리|씩)', gap) or same and (re.fullmatch(r'\s*(?:은|는|까지|까진|까지는|에서)\s*', gap) or '?' in mark and re.search(r'채워야|들어야|이수해야|따로|별개|별도|각각', t[e:end]) and not re.search(_PASTV, t[:end])) else UNK if not _BARE.fullmatch(gap) else by_time
            flags['맨말'] = when is None and how == by_time
        if how == PAST and not w and n < 30 and not m['of']:   # '교직 3학점도 들었어'·'이산수학 3학점 들었는데' — 무엇의 학점인지 모르는 말이 바로 앞에 있으면 총학점으로 읽지 않음
            b = re.search(r'([가-힣A-Za-z]{2,})\s*$', ''.join(' ' if x else c for c, x in zip(t[prev_end:s], mask[prev_end:s]))); how = UNK if b and not _LEAD.search(b[1]) else how
        if how == PAST and re.match(r'\s*(?:도(?![가-힣])|(?:을|를)?\s*또\s)', tail): flags['도'] = True
        if how == IF and re.match(r'\s*까지', tail) and need.get(area_of(w)) and n > need[area_of(w)] / 2: how = GOAL   # '전공 70학점까지 들으면'
        # 앞에 붙은 말이 정하는 상태: '이번 학기 끝나면 108학점이야'(그때의 합계), '남은 게 전공 18 교양 4인데'(모자란 학점) — 나란히 이어 말한 학점에도
        near = t[prev_end:s]; joined = bool(heads) and bool(_BARE.fullmatch(near)); h = _AFTER_NOW.search(t[:s]); h2 = _AFTER_NEXT.search(t[:s]); l = _LEFT_HEAD.search(t[:s]); head = None
        if h and p and p.lastgroup == 'past' and re.search(r'까지\s*$', h[0]) and not re.search(r'듣|신청|수강', h[0]): h = None   # '이번 학기까지 교양 30 전공 60 들었는데'
        if h and h.start() >= prev_end and not _TAKEN_NOW.search(t[:s]): head = ('뒤', 'now'); eat(h.start(), s)
        elif h2 and h2.start() >= prev_end: head = ('뒤', 'next'); eat(h2.start(), s)
        elif l and l.start() >= prev_end and not (p and p.lastgroup in ('past', 'if', 'now', 'set') and how != '이음'): head = ('남음', None); eat(l.start(), s)
        elif joined: head = heads[-1]
        elif not (p and p.lastgroup in ('past', 'if') and how != '이음'):
            for kind, pat in ((NOW, _NOW_HEAD), (SET, _SET_HEAD)):
                b = pat.search(t[:s])
                if b and b.start() >= prev_end and not _asked_after(t, e) and not re.search(r'까지\s*$', t[prev_end:b.start()]): head = ('기준' if kind == SET and n == need.get(area_of(w)) and (n >= 30 or re.search(r'졸업|원래|기준|이래|래요|라던데|라고', t[_last_end(t, s):end])) else '듣는 것', kind); eat(b.start(), s); break   # [12-26 F436] '이수할 학점은 전공 78 교양 34이래'는 기준을 되풀이한 말
        heads.append(head)
        items.append({'글자': said[s:e].strip(), '구분': area_of(w), '학점': n, '상태': how, '때': when, '자리': s, '끝': e, **flags, **({'전체': True} if among else {}), **({'구분 모름': 1 if m['bare'] or m['cop'] or m['fix'] else 2} if not w and (how in (PAST, AFTER, SHORT, '이음') or head and head[0] == '뒤') and not m['of'] and not re.search(r'총|전체|합|모두|전부|까지|통틀|이수\s*학점|취득\s*학점', m[0] + t[max(prev_end, s - 6):s]) else {}), **({'앞말': head} if head else {})}); eat(s, e)
        fixed = next((v for at, v in wrong if at <= s + len(m[0]) and s - at <= 12), None)
        if fixed is not None: items[-1]['고치기 전'] = fixed
        if own: eat(own.start(), own.end())
    # ③ 나란히 말한 학점은 바로 뒤 학점의 상태를 함께 씀
    for x, y in reversed(list(zip(items, items[1:]))):
        if x['상태'] != '이음': continue
        x['상태'] = PAST if y['상태'] in (SUM, AFTER) or y.get('전체') else y['상태']
        for k in ('충분한지', '더함', '이면', '뺌', '맨말'):
            if y.get(k): x[k] = y[k]
    for x in items: x['상태'] = PAST if x['상태'] == '이음' else x['상태']
    for x in items:
        head = x.pop('앞말', None)
        if head and head[0] == '남음' and x['상태'] in (PAST, NOW): x['상태'] = SHORT
        elif head and head[0] == '기준': x['상태'] = RULE if x['학점'] == need.get(x['구분']) else UNK
        elif head and head[0] == '듣는 것' and x['상태'] in (PAST, NOW, SET, UNK) and not x.get('더함'): x['상태'] = head[1]; x['때'] = 'now' if head[1] == NOW else 'next'
        elif head and head[0] == '뒤' and x['상태'] in (PAST, NOW, SET, IF, SHORT) and not x.get('더함') and not x.get('보탬'):
            if x['상태'] == SHORT and need.get(x['구분']) is not None: x['학점'] = need[x['구분']] - x['학점']
            x['상태'] = AFTER; x['때'] = head[1]
    # [12-26 F478] '이번에 6학점 듣는데 다 전공이야'·'이번 학기 18학점 듣는데 전공 12고 나머지는 교양이야'
    for pat in (_ALL_OF, _REST_OF):
        for m in pat.finditer(t):
            if any(mask[i] for i in range(m.start(), m.end()) if t[i] != ' ') or _asked_after(t, m.end()): continue
            near = [x for x in items if x['끝'] <= m.start()]; whole_ = next((x for x in reversed(near) if x['구분'] is None and x['상태'] in (NOW, SET)), None)
            if whole_ is None or pat is _ALL_OF and near[-1] is not whole_ or pat is _REST_OF and near[-1] is whole_: continue
            whole_['구분' if pat is _ALL_OF else '나머지 구분'] = area_of(m[1]); whole_.pop('구분 모름', None); eat(m.start(), m.end())
    # '이번 학기에 9학점 듣는데 이것까지 하면 총 100학점이야' — 앞에서 말한 듣는·들을 학점까지 더한 합
    for i, x in enumerate(items):
        before = [y for y in items[:i] if y['상태'] in (NOW, SET, IF)]; tail = t[x['끝']:_sent(t, x['끝'])[0]]; mark = _sent(t, x['끝'])[1]
        if x['상태'] in (PAST, NOW, SET, UNK, AFTER) and before and items[i - 1] in before and _SUM_BEFORE.search(t[items[i - 1]['끝']:x['자리']]) and (_COP.match(tail) or re.match(r'\s*(?:이|가)?\s*(?:되|돼|된|됐|됨)', tail)):
            x['상태'] = ASK if re.match(r'\s*(?:이|가)?\s*(?:되|돼|될)\S{0,3}\s*(?:\?|$)', tail + mark) else SUM
    # ④ '교양은 다 들었고'·'자유선택은 없어'
    for m in whole:
        tail = t[m.end():_sent(t, m.end())[0]]; asked = _asked_after(t, m.end()) and ('?' in _sent(t, m.end())[1] or not re.search(r'(?:지|죠|지요)\s*$', tail)) or bool(re.match(r'\s*(?:는|은)?\s*(?:거|건|것)?\s*(?:인\s*)?줄\s*(?:만\s*)?알', tail)); none = m.re is NONE; names = [area_of(m[1])] if none else [area_of(a) for a in _AREAS.findall(m[0])]
        if not none and m['if'] and len(set(names)) > 1 and re.search(r'(?:으로|로)(?:만)?\s*(?:(?:다|모두|전부)\s*)*(?:채우|끝내|들으|이수하)', m[0]): out['읽음'] = False; eat(m.start(), m.end()); continue
        if not none and (m['near'] or re.match(r'\s*(?:야|해야|하려|려|기|지\s*(?:못|않))', t[m.end():])): out['읽음'] = False
        for a in dict.fromkeys(names): items.append({'글자': m[0].strip(), '구분': a, '학점': Decimal(0) if none else None, '상태': ASK if asked and (none or not m['if']) else GOAL if not none and m['if'] else PAST, '때': None, '자리': m.start(), '끝': m.end()})
        eat(m.start(), m.end()); g = re.match(r'[가-힣]{1,5}(?:\s*(?:상태|거|것)[가-힣]{0,3})?', t[m.end():]); g and eat(m.end(), m.end() + g.end())
    items.sort(key=lambda x: x['자리'])
    for m in THAT.finditer(t):
        if not any(x['자리'] < m.end() and m.start() < x['끝'] for x in items) and not all(mask[m.start():m.end()]): out['앞의 것'] = True; eat(m.start(), m.end())   # '그거 다 들으면 졸업까지 몇 학점 남아?'
    # ⑤ 묻는 말: '졸업·몇·얼마·뭐·남은 학점'부터 문장 끝(또는 다음 학점 말)까지, 바로 앞의 구분 이름·때도 함께
    at = 0; ask_at = len(t)
    while True:
        c = _ASK_HEAD.search(t, at)
        if not c: break
        if mask[c.start()]: at = max(c.end(), c.start() + 1); continue
        end = _sent(t, c.start())[0]; end = min([end] + [x['자리'] for x in items if x['자리'] > c.start()]); a = c.start(); b = re.search(r'(?:' + AREA + r'(?:\s*' + _AND + r'?\s*' + AREA + r')*\s*' + _J + r'|(?:이번|요번|다음|담|막|마지막)\s*학기\S{0,2})\s*$', t[:a])
        if b and not any(mask[i] and t[i] != ' ' for i in range(b.start(), a)): a = b.start()
        out['묻는 말'] += ' ' + t[a:end]; ask_at = a; eat(a, end); at = max(end, c.end())
    for m in re.finditer(AREA + r'(?:\s*' + _AND + r'?\s*' + AREA + r')*\s*(?:은|는|이|가|도)?\s*(?:요?|(?:이제\s*|그럼\s*)?(?:다\s*)?(?:채워|채우|채운|끝|충족|되|돼|될|충분|남)\S{0,6}(?:\s*(?:거|건|수\s*있)\S{0,4})?)\s*(?=\?)', t):   # '그럼 교양은?'·'전공은 다 채워?'
        if not any(mask[m.start():m.end()]): out['묻는 말'] += ' ' + m[0]; eat(m.start(), m.end())
    for f in frames:
        if f.lastgroup in ('today', 'had'): eat(f.start(), f.end())
    b = ELSE_DONE.search(t)
    if b and not _asked_after(t, b.end()): out['나머지 다 함'] = True; g = re.match(r'[가-힣]{0,4}', t[b.end():]); eat(b.start(), b.end() + g.end())
    total = re.search(r'(?<![\d.])%s\s*(?:학점)?\s*(?:까지|에서|중에?서?|(?:되|채우|맞추|찍으)려면)' % need.get(None), t)
    if total and not any(x['자리'] <= total.start() < x['끝'] for x in items): out['졸업 기준'] = True; eat(total.start(), total.end())   # '130까지 얼마 남았어?'
    out['남은 말'] = ' '.join(''.join(' ' if x else c for c, x in zip(t, mask)).split())
    mine, others = [m.start() for m in _ME.finditer(t)], [m.start() for m in _OTHER_SUBJ.finditer(t)]; of = lambda p: max((a for a in others if a <= p), default=-1) > max((a for a in mine if a <= p), default=-1)
    if mine and others and len({of(x['자리']) for x in items}) == 2:   # [F370] '나 교양 20 전공 33 들었는데 친구는 교양 30 전공 50 들었대. 난 몇 학점 남았어?'
        out['나눔'] = True; out['남을 물음'] = of(ask_at)
        for x in items: x.update({'남의 말': True} if of(x['자리']) else {})
    left = _SPLIT.sub(' ', out['남은 말'])
    if any(x['상태'] in (PART, UNK) or x['상태'] == RULE and x['학점'] != need.get(x['구분']) for x in items) or _LEFTOVER.search(left) or _AREAS.search(left) or _LOOSE_NUMBER.search(left): out['읽음'] = False
    one = _ONLY.fullmatch(raw)
    if one and not items: items.append({'글자': one['n'], '구분': None, '학점': Decimal(one['n']), '상태': PAST, '때': None, '자리': one.start('n'), '끝': one.end('n'), '맨말': True, '외톨이': 1})
    elif one and len(items) == 1 and items[0]['구분'] is None: items[0]['외톨이'] = 2
    return out


_TOTAL_ASK = re.compile(r'총\s*(?:이수\s*)?학점|졸업\s*(?:이수\s*|소요\s*)?학점(?:은|이)?\s*(?:총\s*)?(?:몇|얼마|얼만)')   # '졸업에 필요한 총 학점은 몇 학점이에요?' — 기준을 물은 말

_PACE = re.compile(r'(?:(?:앞으로|이제|만약에?)\s*)*(?:(?:한|매|각)\s*)?학기\s*(?:에|당|마다)?\s*(?:평균\s*)?(?P<per>\d{1,2})\s*학점\s*(?:씩)?\s*(?:만\s*)?(?:(?:계속|꾸준히)\s*)?(?:들으면|듣는다면|듣게\s*되면|듣는다고?\s*(?:치|하)면|(?:이수|수강|신청)(?:하면|한다면|한다고\s*(?:치|하)면)|채우면|채운다면|하면|한다면|이면|이라면|면)\s*,?\s*')
_HOW_LONG = re.compile(r'(?:졸업\s*(?:까지|하려면|하는\s*데|하기까지|할\s*때까지)\s*)?(?:(?:총|앞으로|최소)\s*)*몇\s*학기\S{0,2}\s*(?:(?:더|정도)\s*)*(?:(?:걸[리려릴린]|남[았아는])\S{0,4}|(?:다녀야|들어야|다니면|들으면|필요)\S*(?:\s*(?:하|해|되|돼|될|졸업)\S{0,4})?|(?:만에|안에|후에|뒤에|이면|면)\s*(?:졸업|되|돼|끝)\S{0,5}(?:\s*(?:수\s*있\S{0,3}|가능\S{0,3}))?|이야|이에요|예요)?|언제\S{0,2}\s*(?:졸업|끝)\S{0,6}(?:\s*(?:수\s*있\S{0,3}|돼\S{0,2}|되\S{0,3}))?')


PACE_MORE = re.compile(r'\s*(?:(?:아니면|아니|아|그럼|그러면|그리고|근데|만약에?|혹시|또)\s*,?\s*)*(?:(?P<w>졸업\s*까지|' + AREA + r')\s*(?:학점\s*)?(?:만|은|는|을|를)?\s*)?(?:(?:한|매|각)\s*)?(?:학기\s*(?:에|당|마다)?\s*)?(?P<n>\d{1,2})\s*학점\s*씩\s*(?:들으면|듣는다면|이수하면|수강하면|하면|이면|이라면|면|은|는)?\s*(?:은|는)?\s*(?:요|여|욤)?[\s?？!.~]*')
PACE_ASK = re.compile(r'몇\s*학기\S{0,2}\s*(?:(?:더|정도)\s*)*(?:걸[리려릴린]|남[았아는은]|다녀|들어야|필요|만에|이면|면)|(?:졸업\s*(?:까지|하려면|하는\s*데)|' + AREA + r')\S{0,2}\s*(?:(?:총|앞으로|최소|이제|다\s*채우\S*)\s*)*몇\s*학기(?!\S{0,2}\s*(?:들|이수|수강|차))')


_UNIT = re.compile(r'(?:(?:앞으로|이제|만약에?|전부|모두|다)\s*)*(?:(?P<per>[1-9])\s*학점\s*(?:짜리\s*(?:(?:과목|수업|강의|거|것)\s*)?(?:으로만|로만|으로|로|만|씩)?|과목\s*(?:으로만|으로|로만|만))|(?:(?:한|1)\s*)?과목\s*(?:당|마다|하나에|하나당)\s*(?:평균\s*)?(?P<per2>[1-9])\s*학점(?:\s*씩)?)\s*(?:(?:이라고?|라고?|으로|로)?\s*(?:하면|치면|잡으면|들으면|채우면|이수하면|하려면|채우려면|들으려면|한다\s*치면|간다\s*치면|한다면|듣는다면|가정하면|계산하면|이라면|이면|면))?\s*,?\s*')
_MANY_ASK = re.compile(r'(?:(?:최소|적어도|그럼|대충|총|모두|앞으로)\s*)*몇\s*(?:개|과목|강의|수업)\S{0,2}(?:\s*(?:더|추가로|정도))*(?:\s*(?:들어야|이수해야|필요|남|채워야|하면|들으면|되|돼|하|할|함|해|졸업|끝)\S{0,5})*')
_BY_TERM = re.compile(r'(?:한|매|이번|요번|다음|담|저번|지난|각|1)\s*학기|학기\s*(?:당|마다|에)|계절|방학')
_NOT_LEFT = re.compile(r'장학|조기|하루|일주일|시간표|재수강|친구|선배|후배|동생|언니|오빠|누나|부전공|복수|연계|융합|다전공|복전')   # [12-26 F438] 졸업까지 남은 과목 수를 물은 것이 아닌 말


def asked_area(t):
    """그 질문이 남은 학점을 물은 구분 하나(없거나 여럿이거나 졸업까지면 None)."""
    s = re.split(r'(?<=[.?!\n])\s*|(?<=는데)[\s,]+|(?<=인데)[\s,]+|(?<=어)[\s,]+(?=\S+\s*몇)', str(t or '').strip()); s = next((x for x in reversed(s) if re.search(r'몇\s*학점|얼마|얼만|남|부족|모자|들어야|채워야', x)), '')
    a = {area_of(x) for x in _AREAS.findall(s)}; return a.pop() if len(a) == 1 and '졸업' not in s else None


def per_course(t, before=None):
    """[12-26 F407] '3학점짜리로만 하면 최소 몇 개 더 들어야 함' → ('졸업까지 몇 학점 남았어?'로 바꾼 질문, 3). 구분을 말했으면 그 구분의 남은 학점으로."""
    m, k = _UNIT.search(t), _MANY_ASK.search(t)
    asked = re.split(r'(?<=[.?!\n])\s*|(?<=있어)\s+|(?<=중이야)\s+', t[:min(m.start(), k.start())])[-1] + t[min(m.start(), k.start()):] if m and k else ''      # [rev27 A8] '이번 학기에 전공 9 듣고 있어. 3학점짜리로만 하면 몇 개'
    if not m or not k or _NOT_LEFT.search(t) or _BY_TERM.search(asked) and not re.search(r'졸업|끝나|끝내|채우|채워|남은', asked) or re.search(r'있|열리|열려|개설|종류|안내|목록|어떤|무슨|뭐', t[min(m.start(), k.start()):]): return t, None, []
    a, b = (m, k) if m.start() < k.start() else (k, m); head, tail = t[:a.start()], t[a.end():b.start()] + ' ' + k[0] + ' ' + t[b.end():]
    if re.search(r'\d', tail) or not re.search(r'들어야|이수해야|채워야|필요|남|더|졸업|끝|(?:하|들으|치|잡으|채우|이수하|이라|이)면|로만|으로만', t[m.start('per') if m['per'] else m.start():]): return t, None, []
    goal = re.search(AREA + r'(?:은|는|을|를|도)?\s*(?:학점\S{0,2}\s*|기준\S{0,2}\s*|요건\S{0,2}\s*)?(?:(?:다|모두|전부|마저)\s*)*(?:채우|끝내|마치|이수하)려(?:면|고\s*하면)\s*$', head); head = head[:goal.start()] if goal else head      # [12-26 F510] '전공 60 들었는데 전공 다 채우려면 3학점짜리로 몇 개'
    skip = [area_of(x) for x in re.findall(AREA + r'(?:은|는|을|를)?\s*(?:빼고|말고|빼면|제외하고|제외하면)', head)]; head = re.sub(AREA + r'(?:은|는|을|를)?\s*(?:빼고|말고|빼면|제외하고|제외하면)', ' ', head) if skip else head   # '교양은 빼고 3학점짜리로 몇 개'
    keep = bool(re.search(r'\d', head) or FULL.search(head) or NONE.search(head) or ELSE_DONE.search(head))   # [12-26 F438] '전필은 다 들었고 3학점짜리로만 하면 몇 개' — 숫자가 없어도 채웠다는 말은 남김
    areas = {area_of(x) for x in _AREAS.findall(tail)} or ({area_of(x) for x in _AREAS.findall(head)} if '졸업' not in tail and not skip and not (keep and not re.search(r'\d', head)) else set())
    last = re.split(r'(?<=[는은인한던]데)\s+|(?<=[가-힣]고)\s+|(?<=[어아요음함야])\s+|\s*[,.?!~\n]\s*', head.strip())[-1]      # [12-26 F510] '전공 9학점 듣는 중인데 졸업까지 3학점짜리로 몇 개 더 들어야 돼?' — 앞 절의 전공이 아니라 졸업까지를 물은 말
    if '졸업' in last and not _AREAS.search(last) and not _AREAS.search(tail): areas = set()
    if goal and not _AREAS.search(tail): areas = {area_of(goal[1])}
    if len(areas) > 1 and {area_of(x) for x in _AREAS.findall(tail)}: return t, None, []
    if not areas and '졸업' not in t and not skip and not keep and asked_area(before): areas = {asked_area(before)}      # [rev27 A7]
    return (head if keep else '') + (' %s 몇 학점 남았어?' % areas.pop() if len(areas) == 1 and '졸업' not in tail else ' 졸업까지 몇 학점 남았어?'), int(m['per'] or m['per2']), skip


def pace(turns):
    """질문마다 pace_one을 적용한다 — 사이에 낀 '한 학기에 9학점씩 들으면 몇 학기 걸려?' 때문에 뒤의 '교양은 20학점 들었어 졸업까지는?'이 읽히지 않던 것도 풀린다."""
    out, per, rate, pers = [str(x) for x in turns], None, None, set()      # rate: 앞에서 말한 (한 학기 학점, 물은 쪽), pers: 지금까지 '한 학기에 N학점씩'으로 말한 수
    for i, t in enumerate(out):
        more = PACE_MORE.fullmatch(t)
        if rate and more: t = '한 학기에 %s학점씩 들으면 %s몇 학기 걸려?' % (more['n'], '%s ' % more['w'] if more['w'] else rate[1])      # '15학점씩이면?'·'교양은 6학점씩 들으면?'
        elif rate and not _PACE.search(t) and PACE_ASK.search(t): t = '한 학기에 %s학점씩 들으면 %s' % (rate[0], t)      # '졸업까지는 몇 학기 걸려?'
        elif rate and not _PACE.search(t):      # '(한 학기에 6학점씩이면 몇 학기?) 전공은 36학점 들었어 졸업까지는? → 15학점씩 들으면?' — 물은 쪽이 바뀜
            w = re.search(r'졸업\s*(?:까지|하려면)', t) or re.search(AREA + r'\S{0,2}\s*(?:학점\S{0,2}\s*)?(?:(?:앞으로|이제|더|총)\s*)*(?:몇\s*학점|얼마|얼만)', t); rate = (rate[0], '졸업까지 ' if '졸업' in w[0] and not w.groups() else w[1] + ' ') if w else rate
        new, per = pace_one(out[:i] + [t])
        if per: a = re.search(AREA + r' 몇 학점 남았어\?$', new[-1]); rate = (per, a[1] + ' ' if a else '졸업까지 '); pers.add(per); out[i] = new[-1]
    return out, per, pers


def pace_one(turns):
    """[12-26 F374] '(교양 30 전공 75) 그럼 한 학기에 18학점씩 들으면 몇 학기 걸려?' → (그 말을 '졸업까지 몇 학점 남았어?'로 바꾼 질문들, 18). 그런 말이 없으면 (그대로, None)."""
    t = str(turns[-1]); m = _PACE.search(t); w = _HOW_LONG.search(t, m.end()) if m else None
    if not w: return turns, None
    head, mid = t[:m.start()], t[m.end():w.start()]; a = _AREAS.search(mid) or re.search(r'(?:^|[\s,.?!])%s\s*(?:학점)?(?:은|는|만)?\s*$' % AREA, head)      # '전공 한 학기에 9학점씩 들으면 몇 학기 걸려?'
    if a and a.re is not _AREAS: head = head[:a.start()]
    left = r'(?:몇\s*학점|얼마)\S*\s*(?:더\s*)?(?:남|부족|모자|들어야|채워야|이수해야|필요)'; prev = str(turns[-2]) if len(turns) > 1 else ''
    if not a and '졸업' not in t and prev: a = re.search(AREA + r'\S{0,2}\s*(?:학점\S{0,2}\s*)?(?:(?:앞으로|이제|더)\s*)*' + left, prev) or (_AREAS.search(prev) if len({area_of(x) for x in _AREAS.findall(prev)}) == 1 and re.search(left, prev) else None) if '졸업' not in prev else None      # '(전공 몇 학점 남았어?) 한 학기에 9학점씩 들으면 몇 학기 걸려?'
    word = next((x for x in a.groups() if x), None) if a else None
    return [*turns[:-1], ' '.join((head + ' ' + ('' if word else mid) + ' ' + ('%s 몇 학점 남았어?' % word if word else '졸업까지 몇 학점 남았어?')).split())], int(m['per'])


def asks_left(r):
    """졸업까지 남은 학점의 합을 뚜렷이 묻는가('전공 몇 학점 남았어?'는 그 구분을 물은 말)."""
    q = r['묻는 말']
    if any(x.get('남은지') == 2 for x in r['학점']): return True   # '교양 30 전공 60이면 22학점 남은 거 맞아?'
    if re.fullmatch(r'\s*졸업\s*까지(?:는|은)?(?:\s*요)?\s*', q): return True   # '(전공 몇 학점 남았어?) 졸업까지는?'
    if _AREAS.search(q) or _OTHER_ASK.search(q) or not _ASKED.search(q): return False
    if r.get('한 학기에') and r.get('학기 수'): return True   # [F370] '남은 거 두 학기에 나눠 들으면 한 학기에 몇 학점씩이야?'
    if _TOTAL_ASK.search(q) and not re.search(r'남|더|부족|모자', q): return False
    return ('졸업' in q or bool(r.get('졸업 기준'))) and bool(_NEEDS.search(q))


def asks_rest(r):
    """[F371] 구분을 말하지 않고 남은 것·졸업을 묻는가('총 몇 학점 남았어?'·'뭐 더 들어야 돼?'·'졸업 가능해?'). 말한 것이 총학점이거나 교양과 전공을 모두 담을 때만 '졸업까지 남은 학점'으로 읽는다."""
    q = r['묻는 말']
    if _AREAS.search(q) or _AREAS.search(_SPLIT.sub(' ', r['남은 말'])) or _OTHER_ASK.search(q) or _TOTAL_ASK.search(q) and not re.search(r'남|더|부족|모자', q): return False
    if any(x.get('남은지') for x in r['학점']): return True
    return '졸업' in q or bool(r.get('졸업 기준')) or bool(_ASKED.search(q)) and bool(re.search(r'남|더|부족|모자|필요|(?:들어|이수해|채워|따|수강해)야', q)) or bool(r.get('한 학기에'))


def _plain(text):   # 앞에서 말한 학점과 한데 셈해도 되는 군말만 남았는가('만약 …한 학생이라면'은 다른 사람 이야기)
    return not (_SHIFT.search(text) or _OTHER_ASK.search(text) or _AREAS.search(text) or _LOOSE_NUMBER.search(text))


_ONE_TERM = 24   # 한 학기에 들을 만한 크기인가 — 말뜻(듣는 학점인지 들은 학점인지)을 가르는 데만 쓰는 어림값


_DONE_WORD = re.compile(r'이수한|이수했|들은\s*(?:거|건|것|게|학점)|들었던|딴\s*(?:거|건|것|게|학점)|채운\s*(?:거|건|것|게|학점)|지금까지|여태|이미|벌써|저번\s*학기까지|지난\s*학기까지')      # [rev27 A4] '아 이수한 전공은 21이야'


def _name_bare(reads, need):
    """'(전공 몇 학점 들어야 돼?) 나 60 들었어' — 구분 없이 말한 학점은 같은 질문에서 견주거나 물은 구분, 없으면 바로 앞 질문이 학점을 물은 구분 하나로 읽는다. 숫자만 말한 것(1)을 정할 수 없으면 읽지 못한 것, '60학점'(2)은 총학점."""
    def named(r):   # 이 질문이 학점을 물은 구분
        q = r['묻는 말']; a = {area_of(x) for x in _AREAS.findall(q)} if q and not _OTHER_ASK.search(q) and re.search(r'학점|얼마|남|들어야|채워야|부족', q) else set()
        return a or {x['구분'] for x in r['학점'] if x['상태'] in (ASK, RULE) and x['구분']}
    said = lambda q: [y for y in q['학점'] if y['상태'] not in (ASK, RULE) and y['학점'] is not None and not y.get('남의 말')]
    def rest(i):   # 앞에서 말한 학점과 그것으로 남은 학점 — {구분 또는 None(졸업): 학점}
        before = _copy.deepcopy(reads[:i]); _shares(before); had = {y['구분']: y['학점'] for q in before for y in said(q) if y['상태'] == PAST}; left = {a: need[a] - v for a, v in had.items() if need.get(a) is not None}
        if need.get(None) is not None and None not in had: left[None] = need[None] - sum((min(v, need[a]) for a, v in had.items() if need.get(a) is not None and a not in _INSIDE), Decimal(0))
        return had, left
    for i, r in enumerate(reads):
        if i and r['학점'] and reads[i - 1]['묻는 말'].strip() and not re.search(r'총|합(?:쳐|해|하|계)|들었|들은|들음|이수|땄|채웠', r['글']):      # [12-26 F511] '(전공 45 들었는데 전공 몇 학점 남았어?) 그럼 33이네' — 앞 답의 남은 학점을 되받은 말
            had, left = rest(i); echo = [id(x) for x in r['학점'] if x['상태'] == PAST and x.get('맨말') and not x.get('외톨이') and x['학점'] is not None and (left.get(x['구분']) == x['학점'] and re.match(r'\s*(?:학점)?\s*(?:이?네|이?구나|이?군)', r['글'][x['끝']:]) if x['구분'] else x['학점'] in left.values())]
            if had and echo: r['학점'] = [x for x in r['학점'] if id(x) not in echo]; r['되받음'] = True
        for x in r['학점']:
            alone = x.pop('외톨이', None)
            if alone:   # [12-26 F434] '(지금 듣는게 전공 9야) 아니 12야'
                back = next((said(q) for q in reversed(reads[:i]) if said(q)), []); had, left = rest(i)      # [rev27 A6] '(교양 20 들었어 교양 몇 학점 남았어?) 14네'
                if had and x['학점'] in left.values(): r['학점'] = [y for y in r['학점'] if y is not x]; r['읽음'] = True; r['남은 말'] = ''; continue
                if len(back) == 1 and (back[0]['상태'] != PAST or alone == 2 or x['학점'] * 2 >= back[0]['학점']): x.update({'구분': back[0]['구분'], '상태': back[0]['상태'], '때': back[0].get('때')}); x.pop('구분 모름', None); r['읽음'] = True; r['남은 말'] = ''; continue
                if alone == 1: r['읽음'] = False; continue
            hard = x.pop('구분 모름', None)
            if x.get('고치기 전') is not None and not x['구분']:
                same = {y['구분'] for q in reads[:i] for y in q['학점'] if y['학점'] == x['고치기 전'] and y['상태'] == PAST}
                if len(same) == 1: x['구분'] = same.pop(); continue
                r['읽음'] = False; continue
            if not hard: continue
            if x['상태'] == AFTER:   # '전공 60인데 이번 학기 끝나면 69학점이야'
                here = {y['구분'] for y in r['학점'] if y is not x and y['상태'] == PAST}
                if len(here) == 1: x['구분'] = here.pop(); continue
            total = r['묻는 말'] and '졸업' in r['묻는 말'] or r.get('졸업 기준'); names = named(r) if hard == 1 else {y['구분'] for y in r['학점'] if y['상태'] in (ASK, RULE) and y['구분']}
            if not names and not total and i: names = named(reads[i - 1]); total = not names and '졸업' in reads[i - 1]['묻는 말']
            fit = [a for a in names if need.get(a) is None or abs(x['학점'] or 0) <= need[a]]
            if len(names) == 1 and fit: x['구분'] = fit[0]
            elif hard == 1 and not total: r['읽음'] = False
        # [12-26 F434] '(교양 30 전공 60 들었어 → 지금 듣는게 전공 9야) 아 아니다 전공 12네'·'교양은 3이고' — 때·동사 없이 이어 말한 학점은 바로 앞에서 말하던 듣는·들을 학점이다. 이미 들었다고 말한 학점보다 작을 때만(크면 그 학점을 고쳐 말한 것)
        mine = said(r); back = next((said(q) for q in reversed(reads[:i]) if said(q)), []) if mine and all(x['상태'] == PAST and x.get('맨말') and x['구분'] for x in mine) and not _DONE_WORD.search(r['글']) else []
        if back and all(y['상태'] in (NOW, SET, IF) for y in back):
            old = {y['구분']: y['학점'] for q in reads[:i] for y in said(q) if y['상태'] == PAST}
            fix = bool(FIXING.match(r['글']) or re.search(r'아니다|아니네|아냐|정정|잘못', r['글'])); whole = next((y['학점'] for y in back if y['구분'] is None), None); kept = Decimal(0)
            for q in reversed(reads[:i]) if whole is None and all(y.get('이어 말함') for y in back) else ():      # [12-26 F511] '이번에 15학점 듣고 있어 → 전공은 9고 → 교양은 6' — 앞에서 나눠 말하고 남은 몫
                z = [y for y in said(q) if y['상태'] == back[0]['상태']]; top = next((y['학점'] for y in z if y['구분'] is None), None)
                if top is not None: whole = top - kept; break
                if not z or not all(y.get('이어 말함') for y in z): break
                kept += sum((y['학점'] for y in z), Decimal(0))
            here = {x['구분'] for x in mine}; load = sum((x['학점'] for x in mine), Decimal(0)); more = Decimal(0) if whole is not None else sum((y['학점'] for y in back if y['구분'] not in here), Decimal(0))
            sure = lambda x: x['구분'] in old and x['학점'] < old[x['구분']] or fix and any(y['구분'] == x['구분'] for y in back) or whole is not None and set(old) == {None} and x['학점'] * 2 <= old[None]      # [rev27 A1~A5] 들은 학점을 아직 말하지 않은 구분이면 그것을 채워 말한 것 · [12-26 F501] 총학점만 말한 뒤 '이번에 18학점 듣고 있어 → 전공은 12야'는 그 18학점의 몫
            weak = bool(re.match(r'\s*(?:아|앗|참|아\s*참|아\s*맞다)[\s,.!~]+', r['글'])); near = lambda x: x['구분'] in old and (fix and x['학점'] * 2 > old[x['구분']] or weak and x['학점'] * 3 > old[x['구분']] * 2) and all(abs(x['학점'] - old[x['구분']]) <= abs(x['학점'] - y['학점']) for y in back if y['구분'] == x['구분'])      # [12-26 F511] '(교양 16 … 이번에 교양 3 듣는 중이야) 아니다 교양은 19야' — 이미 들은 16을 고쳐 말함
            if all(map(sure, mine)) and not any(map(near, mine)) and load + more <= _ONE_TERM and (whole is None or load <= whole):
                for x in mine: y = next((y for y in back if y['구분'] == x['구분']), back[0]); x['상태'] = y['상태']; x['때'] = y.get('때'); x['이어 말함'] = True
            elif kept and whole is not None: r['읽음'] = False      # 나눠 말한 몫의 합이 듣는 학점을 넘음 — 무엇을 말한 것인지 모름
    _shares(reads); _moved(reads)


_IS = r'\s*(?:과목|수업|학점)?(?:이고|고(?=[\s,])|인데요?|이에요|예요|입니다|이야|야(?![가-힣])|임(?![가-힣])|이며|이구|으로|로(?![가-힣])|\s*(?=$|[,.!~]))'
_ALL_OF = re.compile(r'(?<![가-힣])(?:(?:이게|그게|그거|이거)\s*)?(?:다|모두|전부|싹)\s*' + AREA + _IS)
_REST_OF = re.compile(r'(?:나머지|나머진)(?:는|은|가)?\s*(?:(?:다|모두|전부|싹)\s*)?' + AREA + _IS)
_AMONG = re.compile(r'(?:그|이)\s*(?:중|가운데|안)(?:에서?|엔|에는|에선)?(?![가-힣])|(?:중|가운데)(?:에서?|엔|에는)?(?![가-힣])|거기서')
_WHOLE_WORD = re.compile(r'총|합쳐|합해|합하|합치|합계|합이|도합|통틀|모두|전부|다\s*해서')


_OUT_OF = re.compile(r'(?:중에?|가운데|거기서|거기에서|데)(?:서|는|도)?\S{0,1}\s*,?\s*(?:(?:그\s*중에?|거기서|거기에서|가운데)(?:서)?\s*)?$')


def _moved(reads):
    """[rev27 A17] '전공 60 들었는데 9는 타과전공이야'·'전공 60 중에 타과전공이 9야' — 타 학과 전공은 자유선택이므로(담당자 77~78줄) 앞에서 말한 전공 학점에서 뺀다. '전공 60 들었고 타과전공 9 들었어'는 따로 말한 것."""
    for i, r in enumerate(reads):
        for y in r['학점']:
            if y['구분'] != '자유선택' or y['상태'] != PAST or not y['학점'] or not any(y['자리'] <= at <= y['끝'] + 4 for at in r.get('타과 전공') or []): continue
            z = next((z for z in reversed(r['학점']) if z['끝'] <= y['자리'] and z['상태'] == PAST and z['학점']), None); gap = r['글'][z['끝']:y['자리']] if z else r['글'][:y['자리']]
            if z is None and i and re.fullmatch(r'\s*(?:근데\s*)?(?:그\s*중에?|거기서|거기에서)(?:서)?\s*', gap): z = next((z for z in reversed(reads[i - 1]['학점']) if z['상태'] == PAST and z['학점']), None)
            elif not _OUT_OF.search(gap): z = None
            if z and z['구분'] == '전공' and not z.get('더함') and not z.get('타과로 뺌') and z['학점'] > y['학점']: z['타과로 뺌'] = (z['학점'], y['학점']); z['학점'] -= y['학점']


def _shares(reads):
    """[12-26 F478] 듣는·들을 학점의 합('이번 학기에 18학점 듣는데')에 이어 그 안의 구분별 학점('그중 전공은 12야')을 말한 것 — 몫은 합과 같은 때의 학점이고, 합에는 몫을 뺀 나머지만 남긴다(x['몫']).
    '그중' 없이 말했으면 이미 들었다고 말한 그 구분의 학점보다 작거나, 몫들의 합이 맞아떨어지거나, 합을 '…는데'로 이어 풀어 말한 때만."""
    ok = lambda y: y['상태'] not in (ASK, RULE) and y['학점'] is not None and not y.get('남의 말') and not y.get('더함') and not y.get('보탬')
    rows = [(i, y) for i, r in enumerate(reads) for y in r['학점'] if y['상태'] not in (ASK, RULE)]; rest = [(i, y) for i, y in rows if y.get('나머지 구분')]
    for k, (i, x) in enumerate(rows):
        if x['상태'] not in (NOW, SET) or not ok(x) or x.get('몫'): continue
        of = lambda y: bool(y['구분']) and (x['구분'] is None or _INSIDE.get(y['구분']) == x['구분']); text = reads[i]['글']
        # 몫을 먼저 말하고 합을 말함('이번 학기에 전공 12 교양 6 총 18학점 들어')
        head = []
        for j, y in reversed(rows[:k]):
            if j != i or not ok(y) or not of(y) or y['상태'] != x['상태'] or _FRAME.search(text[y['끝']:x['자리']]): break
            head.append(y)
        whole = sum((y['학점'] for y in head), Decimal(0))
        if head and whole <= x['학점'] and (whole == x['학점'] or _WHOLE_WORD.search(x['글자'] + text[head[0]['끝']:x['자리']])): x['몫'] = whole; x['몫 구분'] = [y['구분'] for y in head]; continue
        parts = []; at = last = None
        for j, y in rows[k + 1:]:
            if at is None: at = last = j
            if j != last and not (parts and parts[-1].get('이어 말함') and y.get('이어 말함') and j == last + 1) or at > i + 1 or not ok(y) or not of(y) or not (y['상태'] == x['상태'] or y['상태'] == PAST and y.get('맨말')): break
            parts.append(y); last = j
        if at == i + 1 and parts and not parts[-1].get('이어 말함') and all(y['상태'] == PAST and y.get('맨말') for y in parts):      # [12-26 F511] '이번에 15학점 듣고 있어 → 전공은 9고 → 교양은 6' — 이어진 턴에 나눠 말한 몫의 합이 꼭 맞을 때만
            more = [y for j, y in rows[k + 1 + len(parts):] if j == at + 1]; more = more if more and all(ok(y) and of(y) and y['상태'] == PAST and y.get('맨말') for y in more) else []
            if more and sum((y['학점'] for y in parts + more), Decimal(0)) == x['학점'] and len({y['구분'] for y in parts + more}) == len(parts + more): parts += more
        if not parts: continue
        gap = text[x['끝']:parts[0]['자리']] if at == i else reads[at]['글'][:parts[0]['자리']]; share = sum((y['학점'] for y in parts), Decimal(0))
        if share > x['학점']: continue
        among = bool(x.get('전체') or _AMONG.search(gap)); bigger = lambda y: any(z['상태'] == PAST and z['학점'] is not None and z['구분'] == y['구분'] and z['학점'] > y['학점'] for _j, z in rows[:k])
        if not among and (_FRAME.search(gap) or _ADD.search(gap + parts[0]['글자']) or not (all(map(bigger, parts)) or len(parts) > 1 and share == x['학점'] or at == i and re.search(r'데\S{0,1}\s*,?\s*$', gap) or all(y['상태'] == x['상태'] for y in parts))): continue
        for y in parts: y['상태'] = x['상태']; y['때'] = x.get('때')
        x['몫'] = share; x['몫 구분'] = [y['구분'] for y in parts]
    for i, x in rest:
        if not x.get('몫'): reads[i]['읽음'] = False


_DONE_ASK = re.compile(r'끝(?:난|났|이|인|낸|나(?:는|나|지))|다\s*(?:채운|채웠|채워|한|했|들은|들었|된|됐|되는)|충분|(?:안|그만)\s*(?:들어도|해도)')      # [12-26 F464] '전공 66 들었고 이번에 12 듣는 중이야 → 이제 전공은 끝난 거지?'


FIXING = re.compile(r'\s*(?:(?:아|앗|어|엇|음|근데|헐)\s*,?\s*)*(?:아니|아냐|아님|잘못|정정|다시\s*보니|착각)')      # [12-26 F470] 앞에서 말한 학점을 고쳐 말함


def state(turns, need):
    """지금까지 말한 것을 모아 → None(읽지 못했거나 셈할 것이 없음) 또는
    {'들음': {구분 또는 None: 학점}, '다 채움': [구분], '듣는': [(구분, 학점)], '들을': [(구분, 학점)], '목표': {구분: 학점}, '물음': 졸업까지 남은 학점을 물었나, '이어받음': 앞 질문에서 가져온 것이 있나, '학점 말': [...], '학기 수'}.
    같은 구분을 다시 말하면 나중 말이 맞다('교양 30 전공 50 들었는데 졸업까지…' → '아 전공은 60이야'). '교양 3학점 더 들었어'는 앞에서 말한 학점에 더한다."""
    turns = [str(x) for x in turns][-30:]      # [12-26 F511] 7턴까지만 보면 더 앞에서 말한 학점이 빠져 '말하지 않은 교양'으로 셈
    if not turns: return None
    reads = [read(t, need) for t in turns]; _name_bare(reads, need); cur = reads[-1]; add = bool(_ADD.search(cur['글']))
    for i, r in enumerate(reads):   # '교양 3학점도 들었어'·'전공 3학점 덜 들었어' — 앞에서 같은 구분을 말했으면 그 학점에 더하거나 뺌
        for x in r['학점']:
            old = next((y['학점'] for q in reversed(reads[:i]) for y in q['학점'] if y['구분'] == x['구분'] and y['상태'] == PAST and y['학점'] is not None and not y.get('남의 말')), None)
            if old is None or x['학점'] is None: continue
            if x.get('도') and x['상태'] == PAST and x['학점'] <= old: x['더함'] = True
            elif x.get('덜') and x['상태'] == SHORT: x.update({'상태': PAST, '학점': -x['학점'], '더함': True, '뺌': True})
            elif x['상태'] == SHORT and need.get(x['구분']) is not None and need[x['구분']] - x['학점'] != old: r['읽음'] = False   # 앞에서 말한 학점과 맞지 않는 '남은 학점'
    split = bool(_SPLIT.search(cur['글'])) and not any(x['구분'] in ('최소전공', '심화전공') for x in cur['학점']); theirs = lambda r: bool(_PERSON.search(r['글'])) and not r.get('나눔')
    if not cur['읽음'] or cur.get('남을 물음') or theirs(cur) and len(turns) > 1: return None
    own = lambda r: [x for x in r['학점'] if x['상태'] not in (ASK, RULE) and not x.get('남의 말')]
    got = own(cur); here = asks_left(cur); rest = asks_rest(cur); had, since, full, now, plan, goal, plus, after = {}, {}, [], [], [], {}, [], []
    for x in got if len(turns) > 1 and len(got) == 1 and got[0].get('이면') and got[0]['상태'] == PAST and got[0]['구분'] else []:
        old = next((y['학점'] for r in reversed(reads[:-1]) for y in own(r) if y['구분'] == x['구분'] and y['상태'] == PAST and y['학점'] is not None), None)
        if old is not None and x['학점'] < old:
            if x['학점'] * 2 > old or need.get(x['구분']) is None or old + x['학점'] > need[x['구분']]: return None
            x['상태'] = IF
    target = list(dict.fromkeys(area_of(a) for a in _AREAS.findall(cur['묻는 말']))) if not _OTHER_ASK.search(cur['묻는 말']) else []; asked_area = []
    enough = list(dict.fromkeys(x['구분'] for x in cur['학점'] if x['상태'] == ASK and x['학점'] is None and x['구분'])) if not got else []
    if enough and len(enough) == len(cur['학점']) and not (here or rest or split): target = target or enough   # [12-26 F406]
    elif not got and (not (here or rest or split or target) or any(x['상태'] == ASK for x in cur['학점'])): return None
    else: enough = []
    apart_ask = not here and (bool(target) or bool(re.search(r'괜찮|상관\s*없|문제\s*(?:없|되|돼|될)', cur['남은 말'])))   # '(졸업까지 몇 학점 남았어?) 그중 전공은 몇 학점 더 들어야 해?'·'확대교양이 10학점인데 괜찮은 건가요?' — 졸업까지의 합을 이어 물은 것이 아님
    def else_done():   # 말하지 않은 구분은 모두 채웠다고 말했나 — '전선만 12학점 남았어'·'나머지는 다 했어'
        if any(r.get('나머지 다 함') for r in reads): return '말함'
        short = [x for r in reads for x in own(r) if x['상태'] == SHORT]; areas = {x['구분'] for x in short}
        return '만' if short and short[-1].get('만') and all(a in areas or v is None or need.get(a) is None or v >= need[a] for a, v in had.items()) else ''      # '교양 4학점만 더 들으면 되고 전공은 18학점 남았어'·'… 전공은 60 들었어'의 '만'은 그 학점만
    def whole():   # 앞 질문을 더 보지 않아도 졸업까지 셈할 수 있나
        k = set(had) | set(full); return bool(k and else_done()) or None in k or '교양' in k and ('전공' in k or {'전공필수', '전공선택'} <= k)
    def fits(h):   # 총학점과 그 안의 구분별 학점이 서로 맞나('99학점 들었고 그중에 전공이 60')
        return None not in h or len(h) == 1 or sum((n for a, n in h.items() if a and not (a in ('전공필수', '전공선택') and '전공' in h)), Decimal(0)) <= h[None] and not set(h) - {None, '교양', '전공', '자유선택', '전공필수', '전공선택'}
    settled = set()
    def put(items, at):
        """한 질문에서 말한 것을 합친다. 뒤(가까운) 질문이 먼저 들어가 있고, 앞 질문의 것은 비어 있는 구분만 채운다. 한데 셈할 수 없으면 False."""
        nonlocal had, full, now, plan, goal
        fresh = at == len(turns) - 1; plans = [dict(x, 학점=x['학점'] - x['몫'], 구분=x.get('나머지 구분') or x['구분']) if x.get('몫') else x for x in items if x['상태'] in (NOW, SET, IF) and x['학점'] != x.get('몫')]; h, f = {}, []
        for x in items:
            a, n = x['구분'], x['학점']
            if x['상태'] == PAST and n is None: f.append(a)
            elif x['상태'] == PAST and x.get('더함'): plus.append((a, n, at))
            elif x['상태'] == AFTER: after.append((a, n, at, x['때']))
            elif x['상태'] == PAST:
                if a in h and h[a] != n: return False
                h[a] = n
            elif x['상태'] == SHORT:
                if need.get(a) is None or n > need[a] or a in h and h[a] != need[a] - n: return False
                h[a] = need[a] - n
            elif x['상태'] == SUM:
                inside = sum((y['학점'] for y in plans if y['자리'] < x['자리'] and (a is None or y['구분'] == a)), Decimal(0))
                if a in h:
                    if h[a] + inside != n: return False
                    continue
                if not inside or inside > n: return False
                h[a] = n - inside
        if not fresh:
            if None in had: h = {}; f = []   # 합계를 새로 말함
            elif (set(had) | set(full)) and None in h:
                if whole() and (full or '자유선택' in had or not fits({**h, **had})): h.pop(None)   # [12-26 F437] '나 총 98학점 들었어 → 그중 전공 50이고 교양은 36이야' — 서로 맞으면 총학점도 함께 둠(나머지는 자유선택)
                elif not whole() and (full or not fits({**h, **had})): return False   # 앞에서 말한 합계와 구분별 학점이 서로 맞지 않음
            h = {a: n for a, n in h.items() if a not in had and a not in full and not (a == '전공' and {'전공필수', '전공선택'} <= set(had) | set(full))}
        elif not fits(h): return False
        for a in h: since[a] = at
        had = {**h, **had}; full = [a for a in f if a not in full and a not in had] + full
        first = [(x['구분'], x['학점'], x['때']) for x in plans if x['상태'] == NOW]; later = [(x['구분'], x['학점'], x['때'], x['상태']) for x in plans if x['상태'] != NOW]
        if settled: first = [x for x in first if x[0] not in settled]; later = [x for x in later if x[0] not in settled]      # [12-26 F470] 뒤에서 고쳐 말한 구분
        if FIXING.match(turns[at]) and plans: settled.update(x['구분'] for x in plans)
        if fresh: now, plan = first, later; goal = {x['구분']: x['학점'] for x in items if x['상태'] == GOAL}; return True
        for x in first:
            same = [y for y in now if y[0] == x[0]]
            if same and not add:
                if any(y[1] == x[1] for y in same): continue   # 같은 말을 다시 함
                if '더' in cur['글'] and any(y['상태'] in (NOW, SET, IF) for y in cur['학점']): return False
                continue
            now = [x] + now
        keep = [x for x in later if x[3] == SET or not plan and not goal or add or x[2] == 'now' and any(y[2] == 'next' for y in plan)]
        plan = [x for x in keep if add or not any(x[:2] == y[:2] for y in plan)] + plan
        if not plan and not goal: goal = {x['구분']: x['학점'] for x in items if x['상태'] == GOAL}
        return True
    if put(got, len(turns) - 1) is False: return None
    asked, taken, said, apart, other, loose = here, False, [], False, None, rest; covers = lambda xs: bool({None} & {x['구분'] for x in xs}) or '교양' in {x['구분'] for x in xs} and bool({'전공', '전공필수'} & {x['구분'] for x in xs})
    plain = _plain(_SPLIT.sub(' ', cur['남은 말'])); terms = cur.get('학기 수')
    for at in range(len(turns) - 2, -1, -1):
        r = reads[at]; t = r['글']; items = own(r); real = [x for x in items if x['상태'] != UNK]
        if cur['한 학기에'] and not terms: terms = r.get('학기 수')
        if not target and not asked_area and not apart and not _OTHER_ASK.search(r['묻는 말']): asked_area = list(dict.fromkeys(area_of(a) for a in _AREAS.findall(r['묻는 말'])))
        if not real:   # 자기 학점을 말하지 않은 질문
            if not r['읽음'] and _LOOSE_CREDIT.search(r['남은 말']):   # '나 지금 60인데'처럼 무엇의 학점인지 읽지 못한 수
                if whole() and not plus: break
                return None
            if not r['읽음'] and '?' not in t and not r['묻는 말'].strip() and not re.search(r'추천|알려|보여|골라|찾아|짜|과목|수업|강의|있|열리|궁금|부탁', t) and any(x['상태'] == UNK and x['구분'] and (x['학점'] or 0) >= 10 for x in items):      # [12-26 F511] 학점을 말했는데 읽지 못한 턴 — 빼고 셈하면 틀린 값이 됨
                if whole() and not plus: break
                return None
            if any(x['상태'] == ASK for x in r['학점']) and r['읽음'] and not had: continue
            if not plain: continue
            if asks_left(r) and not _PERSON.search(t): asked = asked or not apart; continue
            if asks_rest(r) and not _PERSON.search(t): loose = loose or not apart; continue
            if not r['묻는 말'].strip() and '?' not in t and len(t.strip()) <= 20 and (r.get('되받음') or not re.search(r'\d', t)) and not re.search(r'추천|알려|보여|골라|찾아|짜|말해|설명|정리|과목|수업|강의|있|열리|궁금|부탁', t): continue      # [12-26 F511] '아 그렇구나'·'40이구나' — 맞장구는 앞 질문을 끊지 않음
            if not here and not ((rest or target) and not got): break
            apart = True; continue   # 사이에 다른 것을 물었어도, 지금 '졸업까지'를 물으면 앞에서 말한 학점을 씀
        who = theirs(r)
        if r.get('남을 물음'): break
        if other is not None and who != other: break   # 친구 이야기와 내 이야기를 섞지 않음
        if who and _ME.search(cur['글']): asked = asked or asks_left(r) and not apart; break   # '(친구가 … 졸업까지 몇 학점 남아?) 나는 전공 50학점인데?' — 물은 것만 잇는다
        if not r['읽음'] or not plain:
            if whole() and not plus: break
            return None
        if apart: items = [x for x in items if x['상태'] not in (IF, GOAL)]
        if put(items, at) is False: return None
        other = who; asked = asked or (asks_left(r) or asks_rest(r) and covers(items)) and not apart; taken = taken or bool(items); said = items + said
    for a, n, at in plus:   # '교양 3학점 더 들었어' — 그보다 앞에서(또는 함께) 말한 학점에 더함
        hit = False
        if a is None and None not in had and len(had) == 1 and not full: a = next(iter(had))   # '(교양 24학점 들었어) 아 3학점 더 들었다'
        for k in {a, None}:
            if k in had and since[k] <= at: had[k] += n; hit = True
        if any(v < 0 for v in had.values()): return None
        if not hit and a not in full and not (a in had): return None   # 무엇에 더하는지 모름
    for a, n, at, when in after:   # '지금 90학점인데 이번 학기 끝나면 108학점이야'
        base = had.get(a) if a in had else sum((v for k, v in had.items() if k and not (k in ('전공필수', '전공선택') and '전공' in had)), Decimal(0)) if a is None and had and whole() and not full else None
        if base is None:
            if a in full or None in had: return None
            had[a] = n; since[a] = at
        elif n < base: return None
        elif n > base: (now if when == 'now' else plan).append((a, n - base, when, NOW))
    if enough and not now and not plan: return None   # 듣는·들을 학점이 없으면 비교 행으로 충분함
    if not had and not full or cur.get('앞의 것') and not now and not plan: return None   # '그거'가 가리키는 학점을 모름
    if not target and not here and not whole() and (not cur['묻는 말'].strip() or rest and re.search(r'몇|얼마|얼만|학점', cur['묻는 말'])): target = [a for a in asked_area if a in had] or (list(had) if rest and len(had) == 1 and None not in had else [])   # '얼마나 남았어?'가 가리키는 구분
    if not target and cur['한 학기에'] and terms and not whole() and got and all(x['상태'] == SHORT and x['구분'] for x in got): target = [x['구분'] for x in got]   # '전공 18학점 남았는데 두 학기면 한 학기에 몇 학점씩?'
    return {'들음': had, '다 채움': full, '듣는': [x[:2] for x in now], '들을': [x[:2] for x in plan], '목표': goal, '물음': (asked or loose and whole()) and not apart_ask, '이어 말함': any(x.get('이어 말함') for x in cur['학점']), '이어받음': taken, '학점 말': said + got, '학기 수': terms if cur['한 학기에'] else None,
            '몫 구분': sorted({a for x in said + got for a in x.get('몫 구분') or [] if x['학점'] != x.get('몫')}), '몫 나머지': sum((x['학점'] - x['몫'] for x in said + got if x.get('몫') and not x.get('나머지 구분') and x['상태'] in (NOW, SET)), Decimal(0)),
            '나머지 다 함': else_done(), '다 채웠는지': bool(enough) or bool(target and (now or plan) and _DONE_ASK.search(cur['글'])), '물은 구분': target, '바꿔 셈': bool(plus or after) or any(r.get('합쳐 말함') for r in reads) or any(x['상태'] == SHORT for x in said + got)}


def _apart_people(t, need): return bool(read(t, need).get('나눔'))


def aside(x, turns, need=None):
    """이 학점이 지금까지 들은 학점이 아니라 그 일부나 뺄 것인가('전공 3학점 빼면?'·'(교양 24학점 들었어) 계절학기에 교양 3학점 들었어') — 기준과 견줄 수가 아님."""
    if x.get('뺌'): return True
    if x['상태'] not in (PART, UNK) and not x.get('안 읽음'): return False
    reads = [read(t, need) for t in turns]; _name_bare(reads, need or {})
    if x['상태'] == PAST and x['학점'] is not None and any(_COP.match(r['글'], y['끝']) for r in reads for y in r['학점'] if y['글자'] == x['글자'] and y['학점'] == x['학점']) and any(y['상태'] == PAST and y['구분'] == x['구분'] and y['학점'] is not None and y['학점'] < 2 * x['학점'] for r in reads for y in r['학점'] if y['글자'] != x['글자']): return False
    return any(y['상태'] == PAST and y['구분'] == x['구분'] and y['학점'] is not None and y['학점'] > x['학점'] for r in reads for y in r['학점'])


def find(quote, turns, need=None):
    """고르기가 옮긴 숫자 원문이 가리키는 학점 말(가까운 질문부터) — 찾지 못하면 None."""
    q = re.sub(r'\s', '', unicodedata.normalize('NFKC', str(quote or '')))
    if not re.search(r'\d', q): return None
    turns = [str(x) for x in turns]; reads = [read(t, need) for t in turns]; _name_bare(reads, need or {})
    for t, r in reversed(list(zip(turns, reads))):
        for x in r['학점']:
            w = re.sub(r'\s', '', x['글자'])
            if x['학점'] is not None and (q == w or q in w or w in q) and re.findall(r'\d+(?:\.\d+)?', q)[-1:] == re.findall(r'\d+(?:\.\d+)?', w)[-1:]: return dict(x, **({} if r['읽음'] else {'안 읽음': True}), **({'남의 말': True} if _PERSON.search(t) and not _apart_people(t, need) else {}))
            if x.get('고치기 전') is not None and re.sub(r'\s', '', unicodedata.normalize('NFKC', t)).find(q) >= 0 and Decimal(re.findall(r'\d+(?:\.\d+)?', q)[-1]) == x['고치기 전']: return dict(x, **{'학점': x['고치기 전'], '고친 말': True})   # '전공 78 아니고 75야?'의 78
    return None
