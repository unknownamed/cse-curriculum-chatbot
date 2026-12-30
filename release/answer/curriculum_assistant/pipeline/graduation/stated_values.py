"""학생이 대화에서 말한 자기 값('교양은 30학점 들었어')을 이수 내역과 나란히 둔다.

고르기 결과의 학점 비교(credit_comparison)와 '학생 실적' 숫자(number_links)에서 말한 값을 모으고, 대화마다 기억해 앞 질문에서 말한 값도 잇는다.
같은 요건을 두 번 말했으면 나중 값을 쓴다. 작성 입력의 '학생이 말한 값' 칸이 된다."""

import re
from collections import OrderedDict

from . import judging
from .question_target import flat

STATED_KEY = '학생이 말한 값'
SAME_KEY = '이수 내역에서 이 값과 같은 것'
_REMEMBER = 2000  # 기억하는 대화 수(오래된 것부터 버림)
_STATED = OrderedDict()  # 대화 번호 → {'turn': 마지막 턴, 'items': [...]}
_NUMBER = r'\d+(?:\.\d+)?'
_COUNT_WORD = re.compile(
    r'(?:한|두|세|네|다섯|여섯|일곱|여덟|아홉|열)\s*(?:번|과목|개|회|차례|학점|학기|영역)|(?<![A-Za-z])(?:[A-D][+0]?|F|P)(?![A-Za-z])'
)


def _credits_in(text):
    """'30학점' → '30'."""
    found = re.search(r'(\d+)\s*학점', str(text or ''))
    return found.group(1) if found else None


def _turn_of(quote, said):
    """그 말을 한 질문의 번호(1부터, 뒤에서부터 찾음). 학생 글에 그대로 없으면 None."""
    quote = flat(quote)
    if not quote:
        return None
    for i in range(len(said) - 1, -1, -1):
        if quote in flat(said[i]):
            return i + 1
    return None


def _label(kg, node_id):
    """요건 항목의 이름."""
    from ..understanding.credit_observations import label

    node = (getattr(kg, 'nodes', None) or {}).get(node_id) if kg is not None and node_id else None
    try:
        return label(node) if node else None
    except (KeyError, TypeError):
        return None


def _has_value(quote):
    """말한 값에 실제 값(숫자, '두 과목' 같은 우리말 수, 성적 등급)이 있는가. '몇 학점'이나 '취득 학점'은 값이 아니다."""
    text = str(quote or '')
    return bool(re.search(r'\d', text)) or bool(_COUNT_WORD.search(text)) and '몇' not in text


def _compared_credits(sel, said, now):
    """기준과 견준 학점('전공 80학점 들었는데') → 말한 값의 줄들."""
    rows = []
    for compared in sel.get('credit_comparison') or []:
        if compared.get('학생이 말한 학점') is None or not compared.get('요건'):
            continue
        quote = compared.get('학생 원문')
        row = {
            '요건': compared['요건'],
            '학생이 말한 값': '%s학점' % compared['학생이 말한 학점'],
            '학생 원문': quote,
            '턴': _turn_of(quote, said) or now,
        }
        if compared.get('결과'):
            row['기준과 비교'] = {
                k: compared[k] for k in ('기준 학점', '기준 조건', '결과', '부족 학점') if compared.get(k) is not None
            }
        rows.append(row)
    return rows


def _only_heard(quote, said, heard):
    """학생 글에는 없고 챗봇의 앞 답에만 있는 숫자인가."""
    digits = re.findall(_NUMBER, quote)
    spoken = set(re.findall(_NUMBER, ' '.join(map(str, said))))
    return digits and not set(digits) <= spoken and set(digits) <= set(re.findall(_NUMBER, heard))


def _linked_number(kg, link, said, now, heard):
    """고르기가 요건에 이은 학생의 숫자 하나 → 말한 값의 줄. 챗봇의 답에서 온 숫자면 None."""
    quote, result = link.get('숫자 원문'), str(link.get('결과') or '')
    turn = _turn_of(quote, said)
    row = {
        '요건': _label(kg, link.get('요건')),
        '학생이 말한 값': ('%s학점' % link['숫자']) if link.get('숫자') else quote,
        '학생 원문': quote,
        '턴': turn or now,
    }
    if result.startswith('학생이 말한 모자란 학점'):
        row['말한 뜻'] = '들은 학점이 아니라 모자란(더 들어야 하는) 학점'
    if turn is None and heard and _only_heard(quote, said, heard):
        return None
    if turn is None:  # 고르기가 앞 대화나 정정을 풀어 쓴 값
        row['학생 원문'] = None
        row['고르기 해석'] = quote + ' (사용자 글에 그대로 있지 않음)'
    return {k: v for k, v in row.items() if v is not None}


def _stated_now(kg, sel, said, heard=''):
    """이번 고르기 결과에서 학생이 말한 자기 값들. 줄마다 말한 질문의 번호('턴')를 적는다."""
    now = len(said) or 1
    rows = _compared_credits(sel, said, now)
    quotes = {flat(row['학생 원문']) for row in rows}
    for link in sel.get('number_links') or []:
        quote = link.get('숫자 원문')
        if not str(link.get('성격') or '').startswith('학생 실적') or not quote or flat(quote) in quotes:
            continue
        if str(link.get('결과') or '').startswith('과목 이름의 번호'):  # '대학영어1'의 1
            continue
        if link.get('숫자') is None and not _has_value(quote):
            continue
        quotes.add(flat(quote))
        row = _linked_number(kg, link, said, now, heard)
        if row:
            rows.append(row)
    return rows


def stated(kg, sel, said, conversation_id=None, heard=''):
    """앞 질문까지 기억한 값과 이번 값을 합친 줄들(말한 차례대로). 대화 번호가 있으면 기억을 고친다. heard: 챗봇이 앞에서 한 답."""
    now = len(said) or 1
    old = _STATED.get(conversation_id) if conversation_id else None
    merged = OrderedDict()
    for row in (old['items'] if old and old['turn'] < now else []) + _stated_now(kg, sel, said, heard):
        key = row.get('요건') or flat(row.get('학생 원문') or row.get('고르기 해석'))
        if key not in merged or merged[key]['턴'] <= row['턴']:
            merged.pop(key, None)
            merged[key] = row
    items = sorted(merged.values(), key=lambda row: row['턴'])
    if conversation_id and items:
        _STATED[conversation_id] = {'turn': now, 'items': items}
        _STATED.move_to_end(conversation_id)
        while len(_STATED) > _REMEMBER:
            _STATED.popitem(last=False)
    return items


def _as_number(value):
    return float(value) if re.fullmatch(_NUMBER, str(value)) else None


def _meant(said, row, result):
    """말한 학점이 채운 학점이 아니라 이수 내역의 다른 값(총 취득학점, 부족 학점, 기준보다 넘은 학점)과 같으면 그 값의 이름, 아니면 None.
    총 취득학점을 졸업학점으로 알고 말한 값을 채운 학점으로 읽어 '충족'이라고 하지 않게 한다."""
    sums = result.get('학점 합계') or {}
    value, base = _as_number(said), _as_number(_credits_in(row.get('기준')))
    got = _as_number(_credits_in(row.get('학생')))
    if value is None or got is None:
        return None
    if row.get('요건') == '졸업학점' and sums:
        total = sum(_as_number(sums.get(k)) or 0 for k in ('교양 이수', '전공', '자유선택', '이수구분 불명'))
        if value == total:
            if total <= got:
                return None
            return '총 취득학점 %s학점(교양 인정 상한을 넘어 졸업학점에 들어가지 않는 %s학점까지 센 값)' % (
                said,
                judging._num(total - got),
            )
    if _as_number(row.get('부족')) == value:
        return '이 요건의 부족 학점'
    if base is not None and got - base == value > 0:
        return '이 요건의 기준보다 넘은 학점'
    return None


def _result_text(row):
    """이수 내역으로 본 그 요건의 결과: '충족' 또는 '부족 3학점'."""
    if row['결과'] == '부족' and re.fullmatch(_NUMBER, str(row.get('부족'))):
        return row['결과'] + ' %s학점' % row['부족']
    return row['결과']


def shown(items, now, result):
    """작성 입력에 넣을 꼴. 같은 요건의 이수 내역 값이 말한 값과 다르면 두 값을 나란히 적는다."""
    requirements = {r['요건']: r for r in result.get('요건별') or []}
    out = []
    for item in items:
        row = {k: v for k, v in item.items() if k != '턴'}
        row['말한 때'] = '이번 질문' if item['턴'] >= now else '%d번째 질문' % item['턴']
        name = item.get('요건')
        own = name and (requirements.get(name) or requirements.get(name + ' 학점'))
        said, got = _credits_in(item.get('학생이 말한 값')), _credits_in(own and own.get('학생'))
        if result.get('결론') == '판정하지 않음':  # 이 학생에게는 자료 연도의 기준을 대지 않는다
            row.pop('기준과 비교', None)
        if said is not None and got is not None and said != got:
            meant = _meant(said, own, result)
            if meant:
                row.pop('기준과 비교', None)
                row[SAME_KEY] = meant
            row['학생이 넣은 이수 내역의 값'] = own['학생']
            if own.get('결과') in ('충족', '부족'):
                row['이수 내역으로 본 결과'] = _result_text(own)
        out.append(row)
    return out
