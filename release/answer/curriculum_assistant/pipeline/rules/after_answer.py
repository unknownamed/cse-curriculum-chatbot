"""답이 나온 뒤에 하는 일: 칸 이름을 학생 말로 바꾸기, 틀린 문장 빼기, 확인하라는 말 붙이기.

받은 답(글)을 고쳐 돌려주며, 고칠 것이 없으면 그대로 돌려준다. stages/answer.py에서 부른다.
firm·verdict_first·josa_all은 답을 쓰기 전에 작성 입력을 다듬는다.
"""

import re

from ..understanding import said_courses
from . import credit_rules, follow_up_rules, transcript_rules
from ..added_documents.base_curriculum import base_only, unchanged
from .shared import ELSE, JOSA, USUAL, WHAT, with_josa

# 조회용 속성 이름 → 학생이 읽는 말
ANSWER_NAMES = {
    '이론시수': '이론',
    '실기시수': '실기',
    '주전공능력': '주 전공능력',
    '부전공능력': '부 전공능력',
    '주핵심역량': '주 핵심역량',
    '부핵심역량': '부 핵심역량',
    '편성학년': '학년',
    '편성학기': '학기',
    '편성표기': '학년·학기 표기',
    '실습기간_주': '실습 기간(주)',
    'null': '빈칸',
    'None': '빈칸',
}

_NAME = re.compile(
    '(?<![가-힣A-Za-z_])(?:[a-z]\\w*\\.)?('
    + '|'.join(sorted(map(re.escape, ANSWER_NAMES), key=len, reverse=True))
    + ')(가|는|를|와|로)?(?![A-Za-z_])'
)

# 작성 입력의 칸 이름이 답에 그대로 나온 말 → 학생이 읽는 말
_INNER = (
    (re.compile(r'(?:제공된\s*)?그래프\s*조회\s*결과에\s*(?:따르면|의하면)'), '자료에 따르면'),
    (re.compile(r'(?:제공된\s*)?그래프\s*조회\s*결과(?=[\s,])'), '자료에서 찾은 결과'),
    (re.compile(r'\s*\(앞\s*\d+\s*행\)'), ''),
    (re.compile(r'(?<=학기)가므로'), '이므로'),
    (
        re.compile(
            r'프로그램이\s*(?:확정|계산)한\s*(?:값|결과)(?:에\s*(?:따르면|의하면)|으로는|를?\s*보면|을\s*보면)?(?=[\s,])'
        ),
        '말씀하신 값으로 계산하면',
    ),
    (re.compile(r'프로그램이\s*(?:확정|계산)한\s*(?:값|결과)(?=[은는이가])'), '계산한 값'),
    (re.compile(r"질문\s*풀이에\s*(?:따르면|의하면),?\s*|['‘\"“]?계산['’\"”]?\s*칸에\s*(?:따르면|의하면),?\s*"), ''),
    (re.compile(r'질문\s*풀이에서(?:는)?(?=\s)'), '질문에서는'),
)


def answer_names(answer, question=''):
    """답에 나온 조회용 속성·칸 이름을 학생이 읽는 말로 바꾼다('이론시수는' → '이론은'). 학생이 직접 쓴 말은 그대로 둔다."""

    def one(m):
        old, new, josa = m.group(1), ANSWER_NAMES[m.group(1)], m.group(2) or ''
        if old in str(question or ''):
            return m.group(0)
        last = ord(new[-1]) - 0xAC00
        return new + (
            JOSA[josa] if josa and 0 <= last < 11172 and last % 28 and not (josa == '로' and last % 28 == 8) else josa
        )

    if not isinstance(answer, str):
        return answer
    answer = _NAME.sub(one, answer)
    for pat, new in _INNER:
        answer = pat.sub(new, answer)
    return answer


def without_wrong_line(answer, withheld, recheck):
    """긴 답의 곁가지 문장만 이 학번에 적용되지 않는 값을 썼으면, 그 문장을 뺀 답을 돌려준다. 첫 문장이거나 답의 큰 부분이거나 다시 검사해도 걸리면 None(답을 막는다)."""
    if not withheld or any(p['kind'] != 'SUPERSEDED_VALUE_FOR_STUDENT' for p in withheld):
        return None
    out = answer
    for hit in (h for p in withheld for h in p['values']):
        out = _cut_sentence(out, str(hit.get('문장') or '').strip())
        if out is None:
            return None
    if len(out) < 0.7 * len(answer) or recheck(out):
        return None
    return re.sub(r'\n{3,}', '\n\n', out).strip()


_ITEM = re.compile(r'\s*(?:[-*•]|\d+[.)])\s+(\S.*)')
_COUNT = r'(?<![\d.])%s(?=\s*(?:개\s*)?(?:과목|개))'


@base_only(unchanged(1))
def recounted(kg, answer):
    """한 영역의 과목을 빠짐없이 적고 제목의 개수만 잘못 세었으면('전공선택 (35과목)' 아래 34과목) 적은 과목 수로 바로잡는다."""
    if not re.search(_COUNT % r'\d+', answer):
        return answer
    from ..knowledge.evidence_expander import area_courses

    lines, areas = answer.split('\n'), None
    for head, line in enumerate(lines):
        said = re.findall(_COUNT % r'\d+', line)
        items = _items_under(lines, head + 1) if said else []
        if len(items) < 5 or str(len(items)) in said:
            continue
        if areas is None:
            names = {nid: node['name'] for nid, node in kg.nodes.items() if node['kind'] == '과목'}
            areas = [
                {names[c] for c in area_courses(kg, nid) if c in names}
                for nid, node in kg.nodes.items()
                if node['kind'] == '영역'
            ]
        listed = {max((n for n in set().union(*areas) if item.startswith(n)), key=len, default=item) for item in items}
        wrong = [n for n in said if 0 < abs(int(n) - len(items)) <= 3]
        if len(wrong) == 1 and len(listed) == len(items) and listed in areas:
            for k in range(head + 1):  # 제목과 그 앞의 첫 문장
                lines[k] = re.sub(_COUNT % wrong[0], str(len(items)), lines[k])
    return '\n'.join(lines)


def _items_under(lines, start):
    """제목 바로 아래에 이어진 목록의 글들(굵게·코드 표시는 뺌)."""
    found = []
    for line in lines[start:]:
        item = _ITEM.match(line)
        if item:
            found.append(re.sub(r'[*`]', '', item[1]).strip())
        elif line.strip() or found:
            break
    return found


def _cut_sentence(text, wrong):
    """글에서 틀린 문장을 뺀다. 줄에 남는 말이 거의 없으면 줄째 뺀다. 못 찾거나 첫 줄이면 None."""
    at = text.find(wrong[:100])
    if at <= 0 or len(wrong) < 5:
        return None
    start = text.rfind('\n', 0, at) + 1
    if start == 0:
        return None
    end = text.find('\n', at)
    end = len(text) if end < 0 else end
    line = text[start:end]
    rest = (line[: at - start] + line[at - start + len(wrong) :]).rstrip() if len(wrong) < 118 else ''
    return text[:start] + (rest + text[end:] if len(re.sub(r'[\W_]', '', rest)) >= 6 else text[end + 1 :])


@base_only(unchanged(2))
def closing(kg, sel, answer):
    """안내 한 줄을 붙인다: 성적표가 없다는 말이 답에 빠졌을 때, 대화를 지워 달라고 했을 때, 그 학번의 기준이 자료에 없어 2026 기준으로 물을 수 있을 때."""
    if sel.get('성적표 없이 본인 기록을 물음') and not re.search(
        r'성적표|이수\s*내역|이수표|이력이|알\s*수\s*없|계산할\s*수\s*없', answer
    ):
        return (
            answer.rstrip()
            + '\n\n다만 이 대화에는 성적표가 없어, 본인 기록에서 실제로 어떻게 되어 있는지는 확인하지 못했습니다.'
        )
    if sel.get('지워 달라는 말') and '목록' not in answer:
        return answer.rstrip() + '\n\n화면의 대화 목록에서는 그 대화를 직접 삭제하실 수 있습니다.'
    now = kg.curriculum['연도']
    if sel.get('경과조치도 없는 적용연도') and '%d 기준으로' % now not in answer:
        return answer.rstrip() + '\n\n참고로 %d학년도 교육과정의 기준이 궁금하시면 "%d 기준으로 알려줘"라고 물어봐 주세요. 본인에게 실제로 적용되는 기준은 다를 수 있습니다.' % (
            now,
            now,
        )
    return answer


@base_only(unchanged(0))
def after(answer, kg, user, sel, q):
    """작성 모델의 답을 프로그램이 정한 값과 맞춘다: 거꾸로 낸 결론, 빠진 목록·합계, 수강 중인 과목, 끝에 붙일 말."""
    if not answer:
        return answer
    answer = _area_not_done(answer, sel)
    answer = _both_major_kinds(answer, user, sel)
    answer = _still_taking(answer, user)
    total = sel.get('이름으로 말한 과목의 합')
    if total and not re.search(r'(?<!\d)%s\s*학점' % total, answer):
        answer = answer.rstrip() + '\n\n질문에서 말씀하신 과목의 학점을 합치면 %s학점입니다.' % total
    on_record = sel.get('성적표만 센 학점')  # 성적표에 없는 과목을 더한 답에는 성적표 값도 함께 알린다
    if on_record and not re.search(r'(?<!\d)%s\s*학점' % on_record[1], answer):
        answer = answer.rstrip() + '\n\n성적표에 있는 과목만 세면 %s %s학점입니다.' % on_record
    answer = no_field_name(no_paren_credit(answer, user))
    answer = english_note(credit_rules.ask_office(answer, user, sel), sel, user)
    return usual_note(answer, sel)


def _area_not_done(answer, sel):
    """균형교양이 아직 끝나지 않았는데 답이 '네,'로 시작하면, 프로그램이 낸 결론으로 답을 바꾼다."""
    balance = sel.get('균형교양이 끝났는지')
    if not balance or balance['끝남'] or not re.match(r'\s*(?:네|예|맞)[,.\s]', answer):
        return answer
    text = balance['답'].replace(' — ', '니다. ', 1)
    text = text.replace('아직 끝난 것이 아님니다', '아직 끝난 것이 아닙니다')
    text = text.replace('비어 있음.', '비어 있습니다.')
    text = text.replace('남음.', '남습니다.')
    return '아니요, 말씀하신 내용대로라면 ' + text.replace('들어야 함', '들어야 합니다.')


def _both_major_kinds(answer, user, sel):
    """전공필수와 전공선택을 모두 물었는데 한쪽 과목이 답에 하나도 없으면, 그쪽 목록을 끝에 붙인다."""
    if not sel.get('전필과 전선을 모두 물음') or not follow_up_rules.group(user):
        return answer
    _key, must, elective = follow_up_rules.group(user)
    for label, left in (('전공필수', must), ('전공선택', elective)):
        names = [re.sub(r'\(.*$', '', str(x)).strip() for x in left]
        if not any(name in answer for name in names):
            answer = answer.rstrip() + '\n\n%s 가운데 아직 이수하지 않은 과목은 %s입니다.' % (
                label,
                ', '.join(map(str, left)),
            )
    return answer


def _still_taking(answer, user):
    """지금 수강 중인 과목을 답이 이수된 것으로 단정했으면, 그 말을 '수강 중이고 성적이 아직 없다'로 바꾼다."""
    asked = user.get('물은 항목')
    courses = asked.get('과목') if isinstance(asked, dict) else None
    if not isinstance(courses, dict):
        return answer
    for name, state in courses.items():
        if str(state).startswith('수강 중'):
            answer = _mark_taking(answer, name)
    return answer


def _mark_taking(answer, name):
    """그 과목을 이수된 것으로 단정한 첫 문장에서 단정한 부분만 바꾼다."""
    for sentence in re.findall(r'[^.\n]+\.?', answer):
        claim = re.search(
            re.escape(name)
            + r'[^.\n]{0,80}?(?:이수된\s*것으로|이수한\s*것으로|이수\s*완료로|이수\s*처리)\s*\S{0,6}(?:인정|표시|나|잡|처리|되)\S*?(?=며|고|습니다|니다|[,.])',
            sentence,
        )
        for _part in re.split(r'(?<=며),?\s*|(?<=고),\s*|(?<=지만),?\s*', sentence):
            pass  # 하는 일이 없는 반복 — 지워도 답은 같다
        if not claim or re.search(r'않|못|아직|수강\s*중|통과하|되면|아니', claim.group()):
            continue
        rest = sentence[claim.end() :]
        ending = re.match(r'(?:며|고),?\s*|(?:습)?니다\.?\s*', rest)
        tail = rest[ending.end() :] if ending else rest
        fixed = (
            '%s 지금 수강 중이고 성적이 아직 없어 이수된 것으로 나오지 않습니다. 통과하면 이수한 것이 됩니다.'
            % with_josa(name, '은', '는')
        )
        new = sentence[: claim.start()] + fixed + (' ' + tail.lstrip() if tail.strip(' .') else '')
        return answer.replace(sentence, new, 1)
    return answer


def firm(user, sel):
    """'교양 넘긴 학점 잔여로 쳐줘?' — 셈 줄의 답을 '들어감'이라는 결론부터 시작하게 고치고, 근거에서 '정하지 않음' 줄을 뺀다. 학과에 확인하라는 말은 답 끝에 따로 붙는다."""
    rows = []
    found = False
    for row in user.get('계산') or []:
        if (
            isinstance(row, dict)
            and str(row.get('계산')).startswith('기준을 넘겨 이수한')
            and USUAL in str(row.get('답'))
        ):
            text = str(row['답']).replace('(%s)' % USUAL, '').replace('. ' + USUAL, '').replace(USUAL, '').strip()
            row = dict(
                row,
                답=re.sub(
                    r'^(.*?학점까지) 이수한 학점의 졸업 잔여학점.*?계산: 졸업 잔여학점으로 셈함',
                    r'들어감 — \1의 몫은 졸업 잔여학점을 채운 것으로 셈함',
                    text,
                ),
            )
            found = True
        rows.append(row)
    if not found:
        return user
    sel['넘긴 학점으로 셈'] = True
    return dict(user, **{'계산': rows, '근거': [_without_unsettled(item) for item in user.get('근거') or []]})


def _without_unsettled(item):
    """근거 항목에서 잔여학점 인정을 '원문이 정하지 않음'이라고 적은 줄을 뺀 것."""
    if not isinstance(item, dict):
        return item
    unsettled = r'잔여학점 인정: .*(?:원문이 정하지 않음|학과에 확인 필요)'
    return {
        k: [x for x in v if not (isinstance(x, str) and re.match(unsettled, x))] if isinstance(v, list) else v
        for k, v in item.items()
    }


def verdict_first(table, more, q, kg):
    """'도전과창조 하나만 더 들으면 되나' — 말한 과목이 드는 요건의 결론(됨·모자람)을 표의 맨 앞에 둔다."""
    if not more or not re.search(r'되|돼|충족|채워|끝|다\s*차|면\s*(?:요)?\s*[?？.]*\s*$', q):
        return table
    _names, by_name = said_courses._index(kg)
    kinds = {said_courses._fact(by_name[n], '이수구분', '구분') for n in more}
    rows = [r for r in table['요건별'] if r['요건'] in kinds]
    if len(rows) != len(kinds):
        return table
    short = [r for r in rows if r['결과'] != '충족']
    asks_yes_no = bool(re.search(r'되|돼|끝|충족', q))
    text = (
        ('네, 됨' if asks_yes_no else '채움') + ' — %s 기준을 채움' % ', '.join(r['요건'] for r in rows)
        if not short
        else ('아니요, ' if asks_yes_no else '')
        + '아직 모자람 — '
        + ', '.join(
            '%s은 %s학점으로 %s%s'
            % (
                r['요건'],
                r['말씀하신 과목으로 채운 학점'],
                r['결과'],
                '' if '빠진 영역' in r['결과'] or r['요건'] != '균형교양' else '(4개 영역은 모두 채움)',
            )
            for r in short
        )
    )
    return {'이번 질문의 답(첫 문장의 결론)': text, **table}


def paced(text, grad, user):
    """프로그램이 낸 결론이 '아니요'인데 답이 '네,'로 시작하면 그 첫마디를 뺀다."""
    from ..answering.graduation_check import paced_words

    text = paced_words(text, grad, user)
    yes = re.match(r'\s*네[,.]\s+', str(text or ''))
    if not yes or not isinstance(user, dict):
        return text
    table = user.get(said_courses.KEY)
    verdicts = [table.get('이번 질문의 답(첫 문장의 결론)')] if isinstance(table, dict) else []
    verdicts += [r.get('답') for r in (user.get('계산') or [])[:1] if isinstance(r, dict)]
    rest = text[yes.end() :]
    says_no = any(str(x).startswith(('아니요', '아직 모자람')) for x in verdicts)
    denied = _ENOUGH_WITH.search(str(user.get('질문'))) and _FIRST_SAYS_NO.match(rest)
    return rest if says_no or denied else text


# '세 개만 채우면 된다던데 맞아요?'에 '네, … 세 개만 채우는 것은 부족합니다'라고 한 답
_ENOUGH_WITH = re.compile(r'만\s+\S{0,8}(?:면|도)\s*(?:된다|되|돼|충분|끝)')
_FIRST_SAYS_NO = re.compile(r'[^\n]{0,200}?(?:부족합니다|모자랍니다|안\s*됩니다)\.')


# 자료에 없어 '보통 이렇게 본다'로 답했을 때 답 끝에 붙이는 말
USUAL_NOTES = {
    '계열': '컴퓨터공학과를 이공계열로 보는 것은 일반적인 기준이고 교육과정 자료에는 적혀 있지 않으니 학과에 확인하세요.',
    '괄호 연도': '괄호 안 연도를 입학연도로 보는 것은 일반적인 해석이고 교육과정 자료에는 설명이 없으니 학과에 확인하세요.',
}


def _says_ask_office(answer):
    """답이 이미 학과나 학사담당자에게 확인하라고 말했는가."""
    return re.search(r'(?:학과|학사\s*담당자)\S{0,4}\s*(?:\S+\s*)?(?:확인|문의)', answer)


def usual_note(answer, sel):
    """괄호 안 연도처럼 보통의 해석으로 답했으면, 학과에 확인하라는 말을 답 끝에 붙인다."""
    note = USUAL_NOTES.get(sel.get('보통 이렇게 봄'))
    if not note or not answer or _says_ask_office(answer):
        return answer
    return answer.rstrip() + '\n\n' + note


def no_paren_credit(answer, user):
    """묻지 않은 답에서 표의 57(35) 가운데 괄호 안 35(최소전공인정학점)를 뺀다 — 이 값은 뜻이 자료에 없어 물었을 때만 말한다."""
    cell = re.search(r'전공선택\D{0,12}?(\d{2})\((\d{2})\)', str(user))
    asked = ' '.join(str(user.get(k) or '') for k in ('질문', '질문 풀이'))
    if not answer or not cell or re.search(r'괄호|최소\s*전공|(?<!\d)%s(?!\d)' % cell[2], asked):
        return answer
    base, inner = cell[1], cell[2]
    label = r'최소\s*전공\s*인정\s*학점'
    answer = re.sub(
        r'(?<!\d)(%s\s*학점(?:\s*이상)?\**)\s*\((?=[^()]*(?:(?<!\d)%s(?!\d)|%s))[^()]*\)' % (base, inner, label),
        r'\1',
        answer,
    )
    answer = re.sub(
        r'(?<!\d)%s\(%s\)(\**\s*학점(?:\s*기준\s*적용)?)(?:\s*\([^()]*%s[^()]*\))?' % (base, inner, label),
        r'%s\1' % base,
        answer,
    )
    return re.sub(r'(?<!\d)(%s\s*학점)이(?:며|고),\s*%s은\s*%s\s*학점(?=입니다)' % (base, label, inner), r'\1', answer)


def no_field_name(answer):
    """답에서 "'계산' 항목에 따르면"처럼 작성 입력의 칸 이름을 댄 말을 뺀다."""
    return (
        re.sub(
            r"(?:(?:근거\s*|제공된\s*)?자료의\s*)?['\"‘“]계산['\"’”]\s*(?:항목|칸|결과)?(?:에\s*따르면|에\s*의하면),?\s*",
            '',
            answer,
        )
        if answer
        else answer
    )


USUAL_ENGLISH_NOTE = {
    'OPIc 등급': 'OPIc 등급의 높고 낮음은 시험의 일반적인 등급 순서로 본 것이고 교육과정 자료에는 기준 등급(IM1)만 적혀 있으니 학과에 확인하세요.',
    '택1 둘': '더 들은 대학영어 학점을 교양 잔여학점으로 세는 것은 일반적인 기준이고 교육과정 자료에 직접 적혀 있지 않으니 학과에 확인하세요.'
}


def english_note(answer, sel, user):
    """컴퓨터공학과를 이공계열로 봤거나, 택1 영역의 과목을 둘 다 셌거나, OPIc 등급을 견준 답에 학과에 확인하라는 말을 붙인다."""
    if (
        answer
        and sel.get('계열을 보통으로 봄')
        and re.search(r'이공\s*계열', answer)
        and re.search(r'컴퓨터공학과|컴공', answer)
        and not _says_ask_office(answer)
    ):
        return answer.rstrip() + '\n\n' + USUAL_NOTES['계열']
    if answer and sel.get('OPIc 등급을 견줌') and re.search(r'OPIc|오픽', answer) and not _says_ask_office(answer):
        return answer.rstrip() + '\n\n' + USUAL_ENGLISH_NOTE['OPIc 등급']
    if (
        not answer
        or not re.search(
            r'둘 다 이수했을 때 둘 다 인정|1과목만 고르는 영역의 과목을 둘 이상', str((user or {}).get('계산'))
        )
        or not re.search(r'잔여|둘 다[^.]{0,12}인정|모두 학점으로 인정', answer)
    ):
        return answer
    if _says_ask_office(answer):
        return answer
    return answer.rstrip() + '\n\n' + USUAL_ENGLISH_NOTE['택1 둘']


# 받침이 있을 때의 조사 → 없을 때의 조사
_PART = {'을': '를', '은': '는', '이': '가', '과': '와'}


def josa_all(kg, x):
    """과목 이름·구분 뒤의 조사를 받침에 맞춘다('자료구조을' → '자료구조를'). 글·목록·dict를 받아 같은 꼴로 돌려준다."""
    if isinstance(x, str):
        return _names_before_josa(kg).sub(_right_josa, x)
    if isinstance(x, list):
        return [josa_all(kg, v) for v in x]
    if isinstance(x, dict):
        return {k: josa_all(kg, v) if k not in ('질문', '앞 대화') else v for k, v in x.items()}
    return x


def _names_before_josa(kg):
    """조사가 붙은 과목 이름을 찾는 정규식 — 그래프마다 한 번만 만든다."""
    if '_refer_names' not in kg.__dict__:
        names = {c['name'] for c in kg.courses.values()} | {'전공필수', '학과'}
        longest_first = sorted(map(re.escape, names), key=len, reverse=True)
        kg.__dict__['_refer_names'] = re.compile('(%s)(을|은|이|과)(?=[ ,;.)]|$)' % '|'.join(longest_first))
    return kg.__dict__['_refer_names']


def _right_josa(m):
    """이름의 마지막 글자에 받침이 없으면 조사를 바꾼다."""
    last = ord(m[1][-1])
    final = 0xAC00 <= last <= 0xD7A3 and (last - 0xAC00) % 28 or m[1][-1] in '013678ⅠⅢ'  # '현장실습1'은 '일'로 읽는다
    return m[1] + (m[2] if final else _PART[m[2]])


# 한쪽만 말하면 다 채운 것으로 읽혀서 함께 알려 주는 요건
_WITH = {
    '균형교양 학점': ('균형교양 영역',),
    '균형교양 영역': ('균형교양 학점',),
    '전공필수 학점': ('전공필수 과목',),
    '전공필수 과목': ('전공필수 학점',),
    '기초교양 학점': ('미래설계', 'AI융합기초', '열린사고와표현', '글로벌의사소통'),
}


def status(answer, user, sel, q):
    """규정과 본인 기록을 함께 물었는데 답이 규정만 말했으면, 물은 요건의 지금 값을 한 줄로 붙인다."""
    if (
        not answer
        or sel.get('질문 대상') != '둘 다'
        or not WHAT.search(str(q or ''))
        or ELSE.search(str(q or ''))
        or re.search(
            r'이수\s*내역|현재|지금|이미|이수했|이수하셨|들으셨|채우셨|채웠|충족(?:했|하셨|한|된)|남[았은]|부족', answer
        )
    ):
        return answer
    items = (user.get('물은 항목') or {}).get('요건') if isinstance(user.get('물은 항목'), dict) else None
    every_item = user.get('이수 내역') if isinstance(user.get('이수 내역'), dict) else {}
    every_item = every_item.get('요건별') or {}
    now = {k: v.get('지금') for k, v in (items or {}).items() if isinstance(v, dict)}
    for k in list(now):
        for x in _WITH.get(k, ()):
            now.setdefault(x, every_item.get(x))
    parts = [transcript_rules.got_parts(k, v) for k, v in now.items()]
    if not parts or len(parts) > 6 or None in parts:
        return answer
    done, left = [x for ok, x in parts if ok], [x for ok, x in parts if not ok]
    lines = []
    if done:
        lines.append('%s 요건을 채우셨습니다.' % ', '.join(done))
    if left:
        lines.append('아직 남은 것은 %s입니다.' % ', '.join(left))
    return answer.rstrip() + '\n\n넣으신 이수 내역으로는 ' + ' '.join(lines)


def _parts(text):
    """줄마다 나눈 뒤 줄 안을 문장으로 나눈다(앞 빈칸 포함)."""
    return [re.findall(r'.+?(?:[.!?](?=\s|$)|$)', line, re.S) if line.strip() else [line] for line in text.split('\n')]


def _join(rows):
    """_parts로 나눈 것을 다시 한 글로 잇는다."""
    return re.sub(r'\n{3,}', '\n\n', '\n'.join(''.join(r).strip() for r in rows)).strip()


# '그 기준은 자료에 없다'고 말한 문장
_NONE = re.compile(r'(?:기준|요건|교육\s*과정|경과\s*조치)[^.\n]{0,45}?(?:자료|근거)\S{0,3}[^.\n]{0,16}?(?:없|않)')


def cohort(answer, kg, user, sel, q):
    """이전 학번 성적표 대화에서 '내 학번 기준이 자료에 없다'고 한 문장을 빼고, 19쪽 경과조치에 있는 그 학번의 학점을 한 줄로 알린다. 판정하지 않는 것은 그대로다."""
    key = next((k for k in user if k.startswith('이 학번의 19쪽 경과조치 학점')), None)
    year = (sel.get('slots') or {}).get('curriculum_year')
    if not key or not answer or not isinstance(year, int):
        return answer
    credits = re.search(r'(교양\s*\d+)\s*·\s*(전공필수\s*\d+)\s*·\s*(전공선택\s*[\d()]+)', ' '.join(user[key]))
    if not credits:
        return answer
    major, general = re.search(r'\d+(?:\(\d+\))?', credits.group(3)).group(), credits.group(1).split()[-1]
    already_said = re.search(r'교양\S{0,3}\s*(?:학점\s*)?%s(?!\d)' % general, answer) and re.search(
        r'%s' % re.escape(major.split('(')[0]), answer
    )
    rows = _parts(answer)
    wrong = [s for r in rows for s in r if _NONE.search(s) and not re.search(r'총\s*(?:이수\s*)?학점|나머지|세부', s)]
    if not wrong and (already_said or not re.search(r'학번|원래|적용', str(q or ''))):
        return answer
    out = _join([[s for s in r if s not in wrong] for r in rows]) if wrong else answer.strip()
    if not re.search(r'판정하지|판정할\s*수\s*없|판단하지', out):
        out = (
            '이 챗봇은 %d학번 기준으로만 판정하므로, %d학번 기준으로는 졸업 요건 충족 여부를 판정하지 않습니다. '
            % (kg.curriculum['연도'], year)
            + out
        ).strip()
    if already_said and not wrong:
        return out
    elective = re.fullmatch(r'(\d+)(?:\((\d+)\))?', major)
    elective_text = (
        elective.group(1) + '학점' + ('(최소전공인정학점 %s학점)' % elective.group(2) if elective.group(2) else '')
    )
    return (
        out
        + '\n\n%d학번에게 적용되는 학점은 19쪽 경과조치에 교양 %s학점, %s학점, 전공선택 %s으로 나와 있습니다. 졸업에 필요한 총 학점은 그 표에 없어 이 값만으로 판정하지는 않습니다.'
        % (year, general, credits.group(2), elective_text)
    )


# '이수 완료로 잡힙니다'처럼 본인 기록을 단정한 말
_DONE = re.compile(
    r'이수(?:를)?\s*(?:완료|처리|한\s*것|된\s*것)?\S{0,2}\s*(?:상태)?\S{0,2}\s*(?:잡힙니다|잡혀\s*있습니다|처리됩니다|처리되어\s*있습니다|인정됩니다|간주됩니다|되어\s*있습니다)'
)


def unseen(answer, sel):
    """성적표가 없는 대화의 답이 '이수 완료로 잡힙니다'라고 단정했으면, 그 말을 빼고 확인할 수 없다는 말을 맨 앞에 둔다."""
    if not sel.get('성적표 없이 본인 기록을 물음') or not _DONE.search(answer or ''):
        return answer
    rows = []
    for line in _parts(answer):
        keep = []
        for sentence in line:
            claim = _DONE.search(sentence)
            if claim and not re.search(r'없|않|못|만약|되면|이라면|경우', sentence):
                head = re.match(r'(.*?(?:해야|하여야)\s*하)(?:며|고|므로|기\s*때문에)', sentence[: claim.start()], re.S)
                if not head:
                    continue
                sentence = head.group(1)[:-1].rstrip() + ' 합니다.'
            keep.append(sentence)
        rows.append(keep)
    out = re.sub(r'^(?:네|예)[,.]?\s*', '', _join(rows))
    lead = '이 대화에는 성적표가 없어, 본인 기록에 이수 완료로 되어 있는지는 확인할 수 없습니다.'
    out = re.sub(r'(?:다만\s*)?이 대화에는 성적표가 없어[^\n]*확인하지 못했습니다\.', '', out).strip()
    return (lead + ' ' + out).strip()
