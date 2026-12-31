"""배분표 견줌 표: 꼴이 정해지지 않은 견주기 질문('드랍하면요?', '두 학기에 나누면?', '어디서 빠진 거예요')에 줄 값.

pace_rules가 이 질문이 견주는 질문이라고 읽으면, 학기마다 그때까지 배분된 학점의 합과 본인 학점을 나란히 둔 표를 만든다.
학생의 가정(더 듣기·빼기·나누기)은 말투가 많아 프로그램이 다 읽지 못하므로, 작성 모델이 표의 값에서 더하고 뺀 식을 먼저 적고 답한다(answering/values_first)."""

import re

from ..graduation import term_plan
from ..graduation.course_status import level_term
from .shared import number_text

KEY = '학기별 배분표와 본인 학점'  # '계산' 줄의 이름
FREE = '졸업 잔여학점(자유선택)'
_ALWAYS = ('전체', '교양', '전공', FREE)
_DETAILS = ('전공필수', '전공선택', '기초교양', '균형교양')
_ROWS = {**{name: rows for name, _pattern, rows, _field in term_plan.KIND_ROWS}, FREE: [('졸업잔여학점', '졸업잔여학점')]}

HOW = (
    '학기별 배분표(권장 계획)와 본인 학점을 견주는 질문이다. "%s"의 값만으로 답한다. '
    '이번 질문이나 앞 대화에서 더 듣거나 빼거나 떨어진다고 한 학점이 있으면 본인 학점에 더하고 뺀 뒤, 물은 때까지의 배분 학점과 뺄셈한다. '
    '여러 학기로 나누면 마지막 학기까지의 배분 학점과 뺀 값을 학기 수로 나눈다. 앞 답의 셈이 표와 다르면 표의 값으로 다시 셈한다. '
    '구분을 말하지 않았으면 총 학점으로 답하고(구분을 모르는 학점을 더했으면 구분별로 나누지 않는다), 어디가 모자라는지 물으면 모자란 구분을 답한다. '
    '"그 학기 하나에 배분된 학점"은 그 학기의 배분만 물었을 때 쓴다. 얼마나 들으면 되는지, 얼마나 줄여도 되는지는 배분표에 맞는 학점으로 답한다. 졸업까지 남은 학점과 섞지 않고, 첫 문장에 물은 것의 결론을 쓴다'
) % KEY

# '그 학기에 몇 학점 들어야 돼', '몇 학점만 들어도 돼'
ASKS_AMOUNT = re.compile(r'(?:몇(?=\s*들)|몇\s*(?:학점|개|과목)|얼마)\S*\s*(?:\S+\s+){0,2}(?:들어야|들으면|들어도|이어야)|몇\s*학점이면')
_UNTIL_NOW = re.compile(r'지금쯤|지금까지|지금껏|딴\s*(?:것|거)만|여태')
_SUPPOSES = re.compile(r'들으면|들어도|빼|통과|붙|떨어|치면|치고|이번(?:에|\s*학기)|(?:듣는|수강)\s*중|듣고\s*있|다음|계절|방학|나[누눠]|씩')
_WHY = re.compile(r'왜(?![가-힣])')
_ROOM = re.compile(r'빠르|빠른|빨라|여유|널널|널럴|앞서')
# 이런 말로 물었을 때만 덧붙이는 설명. 늘 붙이면 짧은 질문에서 결론을 놓친다
_MORE = (
    (ASKS_AMOUNT.pattern, '맞추려고 들을 학점은 그 학기까지의 줄에서 본인 학점에 모자란 값이고, 그 학기 하나의 배분이 아니다'),
    (_UNTIL_NOW.pattern, '지금까지를 물으면 "지금까지 마친 학기로 견준 결론"을 쓴다'),
    (_ROOM.pattern, '총 학점의 차이와 모자란 구분을 함께 답하고, 모자란 구분이 있으면 여유가 있다고만 하지 않는다'),
    (_WHY.pattern, '까닭은 배분보다 적은 구분과 많은 구분으로 설명한다'),
    (r'나[누눠]|씩', '나누면 학기마다 같은 학점으로 나눈 값을 쓴다'),
    (r'(?:원래|계획|짜여)\S*(?:\s+\S+){0,3}\s*(?:많|적)', '나눈 학점이 원래보다 많은지는 같은 학기들에 배분된 학점의 합과 견준다'),
    (r'몇\s*(?:개|과목)|(?:한|두|세|네|다섯|\d)\s*(?:개|과목)|하나|둘(?:\s|만|다|은|을)', '학점을 모르는 과목은 하나를 3학점으로 셈한다'),
)


def how(q):
    """질문 풀이에 붙일 설명."""
    return '. '.join([HOW, *(text for pattern, text in _MORE if re.search(pattern, q))])


OWN_RECORD = (
    '이 학생의 학점과 배분표를 견준 값이 "계산"에 있다. 학점과 견준 결과는 그 값을 쓰고, "이수 내역"은 과목의 이름·학점·성적을 볼 때만 쓴다. '
    '"앞 대화"는 이번 질문이 무엇을 가리키는지 아는 데 쓴다. 졸업할 수 있는지, 졸업까지 무엇이 남았는지는 묻지 않았으면 쓰지 않는다'
)
_COURSE_PARTS = re.compile(r'설명|학생|이수구분별 과목|학기별|수강 중인 과목|학점을 얻지 못한|다시 이수한')


def courses_only(record):
    """이수 내역에서 과목만 남긴다. 졸업 기준과 견준 값이 함께 있으면 '몇 학점 모자란 거야'에 졸업까지 남은 학점을 답한다."""
    if not isinstance(record, dict):
        return record
    return {k: v for k, v in record.items() if _COURSE_PARTS.match(k)}


def planned(kg, name, upto):
    """배분표에서 그 구분을 그 학기까지 더한 학점. 줄이 없으면 None."""
    credits = term_plan.plan(kg) if name == '전체' else term_plan.plan_of(kg, _ROWS[name])
    return sum(credits[:upto]) if credits else None


def _called(name):
    return '총 학점' if name == '전체' else name


def _against(plan, had, ahead):
    """배분과 본인의 차이. ahead: 그때까지 남은 정규 학기 수(이미 지났으면 0 이하)."""
    text = '배분 %s학점' % number_text(plan)
    if had is None:
        return text
    diff = had - plan
    if not diff:
        return text + ' = 본인 %s학점(같음)' % number_text(had)
    if diff > 0:
        return text + ', 본인 %s학점(%s학점 많음)' % (number_text(had), number_text(diff))
    if ahead <= 0:
        return text + ', 본인 %s학점(%s학점 적음)' % (number_text(had), number_text(-diff))
    each = ', %d개 학기로 나누면 학기마다 %s학점' % (ahead, number_text(round(-diff / ahead, 1))) if ahead > 1 else ''
    return text + ', 본인 %s학점(%s학점 더 들으면 맞음%s)' % (number_text(had), number_text(-diff), each)


def _names(standing, asked):
    return [*_ALWAYS, *(k for k in _DETAILS if k in asked or not standing.said and k in standing.had)]


def _so_far(kg, names, had, first):
    """마친 학기까지의 배분과 견주어 적은 구분과 많은 구분."""
    diffs = {k: had[k] - planned(kg, k, first) for k in names if had.get(k) is not None}
    parts = {k: d for k, d in diffs.items() if k != '전체'}
    out = {}
    if '전체' in diffs:
        out['총 학점'] = _by(diffs['전체'])
    out['배분보다 적은 구분'] = ', '.join('%s %s' % (_called(k), _by(d)) for k, d in parts.items() if d < 0) or '없음'
    out['배분보다 많은 구분'] = ', '.join('%s %s' % (_called(k), _by(d)) for k, d in parts.items() if d > 0) or '없음'
    return out


def _by(diff):
    return '같음' if not diff else '%s학점 %s' % (number_text(abs(diff)), '많음' if diff > 0 else '적음')


def _terms_to_show(q, first, aim):
    """표에 넣을 학기. 묻는 때가 분명하면 그 줄만 준다 — 여덟 줄을 모두 주면 다른 학기의 줄을 읽는다."""
    if aim and aim > first:
        return [first, aim]
    if (_UNTIL_NOW.search(q) or _WHY.search(q) and not re.search(r'\d\s*학[년기]', q)) and not _SUPPOSES.search(q):
        return [first]
    if _ROOM.search(q) and not _SUPPOSES.search(q):
        return sorted({first, 8})
    return list(range(1, 9))


def build(kg, standing, asked, one_term, aim=None, q=''):
    """'계산'의 한 줄. standing: 본인 학점, asked: 질문에 나온 구분들, one_term: 학기 하나의 배분도 넣는가(배분을 말한 질문에만), aim: 맞추려는 때(몇째 학기까지), q: 이번 질문."""
    names, first, had = _names(standing, asked), standing.finished, dict(standing.had)
    if '자유선택' in had:
        had[FREE] = had['자유선택']
    row = {'계산': KEY, '지금까지 마친 학기': '%s까지(정규 학기 %d번)' % (level_term(first), first)}
    row['본인 학점'] = {_called(k): '%s학점' % number_text(had[k]) for k in names if had.get(k) is not None}
    if standing.said:
        row['본인 학점의 출처'] = '학생이 말한 값(말하지 않은 구분은 적지 않음)'
    shown = _terms_to_show(q, first, aim)
    row['지금까지 마친 학기로 견준 결론'] = _so_far(kg, names, had, first)
    taking = {k: standing.taking.get('자유선택' if k == FREE else k, 0) for k in names} if standing.taking and first < 8 and shown != [first] else {}
    if taking:
        row['지금 듣는 학점'] = {_called(k): '%s학점' % number_text(v) for k, v in taking.items() if v}
        row['지금 듣는 학점의 셈'] = '아래 표의 %s부터는 지금 듣는 학점을 모두 통과한다고 보고 본인 학점에 넣음' % level_term(first + 1)
    start = first + 1 if taking else first

    def cell(k, n):
        own = had.get(k) if n >= first else None
        return _against(planned(kg, k, n), own if own is None or n == first else own + taking.get(k, 0), n - start)

    row['그 학기까지 배분된 학점의 합'] = {'%s까지' % level_term(n): {_called(k): cell(k, n) for k in names} for n in shown}
    if aim and aim > first:
        lacks = {k: planned(kg, k, aim) - had[k] - taking.get(k, 0) for k in names if had.get(k) is not None}
        row['%s까지 맞추려면 더 들을 학점' % level_term(aim)] = {
            _called(k): '%s학점' % number_text(v) if v > 0 else '없음(이미 %s학점 많음)' % number_text(-v) if v else '없음(딱 맞음)' for k, v in lacks.items()
        }
        ahead = aim - start
        if ahead > 1:
            row['그 학점을 남은 정규 학기 %d번으로 똑같이 나누면' % ahead] = {_called(k): '한 학기 %s학점' % number_text(round(v / ahead, 1)) for k, v in lacks.items() if v > 0}
        row['더 들을 학점의 셈'] = '배분된 학점의 합 − 본인 학점%s. 앞에서 더 듣거나 빼기로 한 학점이 있으면 그만큼 더하고 뺀다' % (' − 지금 듣는 학점' if taking else '')
    if standing.by_term:
        row['학기 하나씩 견준 값(한 학기만 따로 물을 때)'] = {
            level_term(n): _against(planned(kg, '전체', n) - (planned(kg, '전체', n - 1) or 0), own, 0) for n, own in enumerate(standing.by_term, 1)
        }
    if one_term:
        row['그 학기 하나에 배분된 학점'] = {
            level_term(n): ', '.join(
                '%s %s' % (_called(k), number_text(planned(kg, k, n) - planned(kg, k, n - 1)))
                for k in names
                if planned(kg, k, n) - planned(kg, k, n - 1)
            )
            for n in range(1, 9)
        }
    row['배분표의 뜻'] = '학기마다 학점을 나누어 놓은 계획(원문 16쪽). 그 학기에 꼭 채워야 한다는 규정은 자료에 없음'
    return row


def talk(said, answers, turns=3):
    """작성 모델이 '그 상태로'·'아까 그거'를 알 수 있게 주는 앞 대화 몇 턴. 더 앞의 말은 학점을 말한 것만 남긴다."""
    pairs = list(zip(said[:-1], answers or []))
    early = [{'질문': q} for q, _a in pairs[:-turns] if re.search(r'\d\s*학점|(?:교양|전공|총)\s*\d', q)]
    return early + [{'질문': q, '답': re.sub(r'\s+', ' ', str(a))[:260]} for q, a in pairs[-turns:]]
