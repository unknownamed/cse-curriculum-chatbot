"""챗봇 자체를 물은 말, 인사·하소연, 개인 판정 안내의 작성 입력을 사실대로 고친다.

service는 이수 내역을 넣은 대화, service_guide는 넣지 않은 대화에서 stages/compose.py가 부른다. 학사 사실은 다루지 않는다."""

import re

BOT_IS = '사람이 답하는 것이 아니라, AI(언어 모델)가 등록된 자료를 찾아 답하는 챗봇'

# 풀이가 챗봇에 관한 말이거나 인사·뜻 없는 글이라고 적은 것
_TO_BOT = re.compile(
    r'챗봇|(?<![가-힣])봇|(?<![가-힣])이\s*(?:프로그램|시스템|서비스|사이트)|화면|기능|대화|답변|인사|감사|고마|격려|응원|욕설|비속어|비난|장난|문자열|의미\s*(?:가\s*)?(?:없|불분명)|무의미|입력|반응|정체|신뢰|믿|지시|프롬프트|역할|질문(?:이|을)?\s*(?:있|해도|하려|시작|하겠)|도움'
)
# 챗봇의 능력·자료·화면을 말한 것
_ABOUT_BOT = re.compile(
    r'(?<![가-힣])(?:너(?!무)|넌|니가|네가|당신|상대)|누구|이름|사람이|기계|모델|만들|만든|개발|할\s*수\s*있|될까|돼|되나|되는지|가능|지원|써도|쓸\s*수|사용(?!자)|이용(?!료)|올려|올리|올렸|기억|저장|기록|학습|자료|출처|최신|업데이트|공식|정확|근거|사실인|맞는지|무료|요금|유료|오류|에러|느리|느려|속도|신고|담당자|연락처|책임|개인\s*정보|보안|아까|방금|앞서|이전|다시|틀렸|틀린|진짜\s*\?*$|확실|이해|제공|안내|판정|성적표|파일|(?i:pdf)|사용법|물어|질문\s*(?:을\s*)?(?:할|하는|해도|가능|이\s*가능|받)|알려\s*(?:줄|주는)|알고\s*있|(?<![가-힣])이(?:거|것|걸|건)|앱|짧게|길게|간단|쉽게|정리|요약|표로|지워|지우|삭제|다루|봐\s*줘'
)
_WANTS = re.compile(r'묻|물어|물음|질문(?!이?\s*(?:아님|아니|없))|요청|부탁|추천|알려|알고\s*싶|찾|조회|문의|궁금')
_MOOD = re.compile(r'감정|기분|심정|하소연|푸념|불만|한탄|토로|호소|속상|답답|아쉬|기쁨|기뻐|지친|지쳤|힘들')
_OPEN = re.compile(r'어떡|어떻게|어찌|모르겠|뭔지|무엇인지|수\s*있을|이해하기\s*어렵')
_THANKS = re.compile(r'감사|고마|고맙')


def _asks_who(user):
    """'너 사람이야?'처럼 누가 답하는지 물었는가."""
    from ..rules import follow_up_rules

    return bool(follow_up_rules.WHO.search(str(user.get('질문') or '')))


def _only_mood(user):
    """묻는 것 없이 기분만 말했는가('아 수강신청 망했다ㅠㅠ')."""
    reading = str(user.get('질문 풀이') or '')
    both = reading + ' ' + str(user.get('질문') or '')
    return bool(_MOOD.search(reading)) and not (
        _TO_BOT.search(reading)
        or _WANTS.search(reading)
        or _ABOUT_BOT.search(both)
        or _OPEN.search(both)
        or _asks_who(user)
    )


def _only_thanks(user):
    """묻는 것 없이 고맙다고만 했는가('ㄱㅅㄱㅅ')."""
    question = str(user.get('질문') or '')
    reading = str(user.get('질문 풀이') or '').strip().rstrip('.')
    return (
        _THANKS.search(reading)
        and len(re.sub(r'\s', '', question)) <= 14
        and '?' not in question
        and not _WANTS.search(re.sub(r'(?:알려|도와)\s*(?:줘서|주셔서)', '', question))
        and not _WANTS.search(reading.replace('질문', ''))
    )


def _kindly(user):
    """묻는 것이 없는 말은 학생의 말을 설명하지 않고 받아 주는 말로 답하게 풀이에 적는다."""
    if _only_mood(user):
        reading = str(user.get('질문 풀이') or '').strip().rstrip('.')
        return {
            **user,
            '질문 풀이': '%s. 묻는 것은 없다. "많이 힘드시겠어요"처럼 학생에게 직접 건네는 말로 먼저 받아 주고, 교육과정에 대해 궁금한 것이 있으면 물어보라고 한다. 학생이 무엇을 표현했는지 설명하지 않는다'
            % reading,
        }
    if _only_thanks(user):
        return {
            **user,
            '질문 풀이': '고맙다는 인사이고 묻는 것은 없다. "도움이 되었다니 다행이에요"처럼 학생에게 직접 건네는 말로 짧게 답한다. 학생이 무엇을 표현했는지 설명하지 않는다',
        }
    return user


def _change_guide(user, can_answer, **more):
    """근거에 든 서비스 안내문의 '답할 수 있는 것'을 바꾸고 '답하지 않는 것'에서 졸업 판정을 뺀다. more: 더 넣을 칸."""
    if not isinstance(user.get('근거'), list):
        return user

    def changed(row):
        guide = row.get('값') if isinstance(row, dict) else None
        if not isinstance(guide, dict) or '답하지 않는 것' not in guide:
            return row
        return {
            **row,
            '값': {
                **guide,
                **more,
                '답할 수 있는 것': can_answer(guide.get('답할 수 있는 것')),
                '답하지 않는 것': str(guide['답하지 않는 것']).replace(', 학생 개인 이수 기록에 따른 졸업 판정', ''),
            },
        }

    return {**user, '근거': [changed(row) for row in user['근거']]}


def _personal_guide(kg, user):
    """개인 판정 안내의 첫 문장을 바꾼다: 이 대화에 성적표가 없다는 것과 이 챗봇이 할 수 있는 것."""
    old = '이 챗봇은 학생 개인의 졸업 가능 여부를 판정하지 않는다고 알린다.'
    note = str(user.get('처리') or '')
    if old not in note:
        return user
    # '학점 말하면 몇 학점 남았는지 계산해 줄 수 있어?' — 할 수 있는지를 물음
    asks_if_can = re.search(
        r'(?:성적|학점|이수|과목|정보|내역|말씀|수강)\S*\s*(?:\S+\s+){0,2}?(?:말하면|말해\s*주면|알려\s*주면(?!\s*안\s*(?:돼|되))|(?<!알려)(?<!알려\s)(?<!말해)(?<!말해\s)주면(?!\s*안\s*(?:돼|되))|넣으면|입력하면|보내면|올리면).{0,60}(?:수\s*있|가능|되나|돼|되는|줄래|주나|(?:해|봐|알려)\s*(?:줘|주)\S{0,3}\s*[?？])',
        str(user.get('질문') or ''),
    )
    new = (
        '학생이 이 챗봇에 정보를 주면 해 줄 수 있는지 물었다. "이 챗봇이 할 수 있는 것"으로 할 수 있다고 첫 문장에서 답하고, 졸업 가능 여부의 최종 판정은 하지 않는다고 알린다.'
        if asks_if_can
        else '이 대화에는 학생의 이수 내역(성적표)이 없어 졸업 가능 여부를 판정하지 않는다고 알리고, "이 챗봇이 할 수 있는 것"을 한 문장으로 알려 준다.'
    )
    out = {}
    for key, value in user.items():
        out[key] = note.replace(old, new) if key == '처리' else value
        if key == '처리':
            out['이 챗봇이 할 수 있는 것'] = [
                '학생이 학점을 말하면 졸업 기준과 비교',
                "화면의 '졸업 요건 확인'에서 성적표를 넣으면 졸업 요건마다 대조(%s학번 %s 학생)"
                % (kg.curriculum.get('연도'), kg.curriculum.get('짧은 이름')),
            ]
    return out


def service_guide(kg, user, route):
    """이수 내역을 넣지 않은 대화의 개인 판정 안내(PERSONAL)와 서비스 안내."""
    if route == 'PERSONAL':
        return _personal_guide(kg, user)
    user = _kindly(user)
    return _change_guide(
        user,
        lambda can: "%s, 화면의 '졸업 요건 확인'에서 성적표를 넣은 %s학번 %s 학생의 졸업 요건 대조"
        % (can, kg.curriculum.get('연도'), kg.curriculum.get('짧은 이름')),
        **({'답하는 방식': BOT_IS} if _asks_who(user) else {}),
    )


def _read_courses(courses):
    """읽은 과목 수와 학기의 처음·끝."""
    from .course_lists import _TERM

    dated = [c for c in courses if c.get('년도') and c.get('학기')]
    dated.sort(key=lambda c: (str(c['년도']), _TERM.get(str(c['학기']), 9)))
    terms = ['%s-%s' % (c['년도'], c['학기']) for c in dated]
    return '%d과목%s' % (len(courses), '(%s학기부터 %s학기까지)' % (terms[0], terms[-1]) if terms else '')


def service(user, grad):
    """이수 내역을 넣은 대화의 서비스 질문('내가 넣은 성적표 제대로 읽혔어?')에 줄 사실. grad: (판정 결과, 과목 목록)."""
    if not grad:
        return user
    user = _kindly(user)
    result, courses = grad
    why = ''  # 이 학생을 판정하지 않는 까닭
    if result.get('결론') == '판정하지 않음':
        why = '; '.join((result.get('범위') or {}).get('판정하지 않는 이유') or []) or '판정하지 않는 학생'
    else:
        user = _change_guide(user, lambda can: '%s, 이 대화에 넣은 이수 내역과 졸업 요건의 대조' % can)
    return {
        **user,
        **({'이 챗봇이 답하는 방식': BOT_IS} if _asks_who(user) else {}),
        '이 대화의 이수 내역': {
            '읽은 것': _read_courses(courses),
            '이 대화에서 하는 일': (
                '이 학생은 졸업 요건과 견주어 판정하지 않음(%s). 이수한 과목·학점처럼 성적표에 적힌 것을 물으면 그 값으로 답함'
                % why
                if why
                else '학생이 넣은 이수 내역을 2026학년도 교육과정 원문·학사담당자 답변의 기준과 프로그램이 맞춰 보고, 본인 기록을 물으면 그 값으로 답함'
            ),
            '제대로 읽혔는지 보는 방법': '화면의 과목 표에서 과목·학점·성적을 성적표와 맞춰 보고, 다르면 고칠 수 있음',
            '답의 한계': (
                '대화로 쓰는 답 문장은 AI가 써서 틀릴 수 있으므로 중요한 값은 화면의 과목 표에서 다시 확인해야 함. 참고용이며 학교의 졸업 판정을 대신하지 않음'
                if why
                else '졸업 요건 표의 값은 프로그램이 계산한 것이고, 원문에 없는 요건(졸업인증·평점·최소 재학 학기 등)은 확인하지 못함으로 둠. 대화로 쓰는 답 문장은 AI가 써서 틀릴 수 있으므로 중요한 값은 그 표에서 다시 확인해야 함. 참고용이며 학교의 졸업 판정을 대신하지 않음'
            ),
        },
    }
