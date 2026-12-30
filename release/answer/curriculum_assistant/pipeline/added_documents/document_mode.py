"""관리자가 올린 자료로 답할 때만 쓰는 것들. 기본 자료(2026 컴퓨터공학과)는 이 파일의 어느 것도 거치지 않는다.

selection·format·writing  교육과정이 아닌 문서('일반 문서')일 때, 기본 지시문과 고르기 형식에서 학생·졸업·학번에 관한 줄을 바꾸거나 뺀다
nearby·after_query        질문과 낱말이 겹치는 항목을 근거에 더한다. 원문을 그대로 넣은 자료는 항목 이름만으로 내용을 알 수 없어 고르기가 비거나 빗나가기 때문이다(맞는 내용인지는 작성 모델이 읽고 가린다)
wrong_limit               질문의 숫자를 자료의 기준인 것처럼 말한 답을 찾는다"""

import json
import math
import re


def _swap(s, pairs):
    """글에서 (옛 글, 새 글)을 차례로 바꾼다. 옛 글이 꼭 한 번 나오지 않으면 멈춘다(지시문이 바뀐 것을 알려 준다)."""
    for old, new in pairs:
        assert s.count(old) == 1, old[:60]
        s = s.replace(old, new)
    return s


def selection(s):
    """일반 문서용 고르기 지시문. s: 기본 고르기 지시문."""
    s = _swap(
        s,
        [
            ('너는 [[이름]] 학생의 학사 질문을 읽고', '너는 "[[이름]]" 문서에 대한 질문을 읽고'),
            ('이 다루지 않는 내용(등록금, 교수진, 신청 절차 등)이거나 과목 목록에 없는 과목', '이 다루지 않는 내용'),
            (
                'PERSONAL = 학생 개인의 졸업 가능 여부 판정을 요청함 / CLARIFY = 학사 질문인데',
                'CLARIFY = 문서에 대한 질문인데',
            ),
            ('학사와 무관하거나', '문서와 무관하거나'),
            ('GUARD = 학사 질문 없이', 'GUARD = 문서 질문 없이'),
            ('요구하는 입력 / ', '요구하는 입력.'),
            (
                '넓은 질문이면 상위 항목 하나(예: 졸업요건 전체, 영역)를 고르면 프로그램이 하위 내용을 함께 찾는다.',
                '답이 여러 항목에 나뉘어 있으면 그 항목들을 모두 고른다.',
            ),
        ],
    )
    s = re.sub(r'OUT_OF_SCOPE = .*', '', s)
    return '\n'.join(x for x in s.split('\n') if not x.startswith(('- admission_year', '- numbers')))


def format(fmt):
    """일반 문서용 고르기 형식(fmt를 제자리에서 고침): 학번·학생 조건·숫자 칸을 비우게 하고 개인 판정·범위 밖 갈래를 뺀다."""
    p = fmt['properties']
    p['route'] = {'enum': [x for x in p['route']['enum'] if x not in ('PERSONAL', 'OUT_OF_SCOPE')]}
    for k in ('admission_year', 'curriculum_year'):
        p[k] = {'type': 'null'}
    for k in ('conditions', 'numbers', '학생 조건 기록'):
        p[k] = {'type': 'array', 'maxItems': 0, 'items': {'type': 'string'}}


def writing(s):
    """일반 문서용 작성 지시문. s: 기본 작성 지시문."""
    s = _swap(
        s,
        [
            ('너는 [[이름]] 학사 안내 챗봇이다.', '너는 "[[이름]]" 문서의 내용을 알려 주는 챗봇이다.'),
            ('학생이 말한 학사 값', '사용자가 말한 값'),
        ],
    )
    return '\n'.join(x for x in s.split('\n') if not x.startswith('- "연도 범위"'))


# 묻는 말투와 어느 질문에나 나오는 말. 낱말을 견주기 전에 뺀다
_ASKING = re.compile(
    r'묻고|묻는|있는지|있다|무엇인지|무엇|어떤|어떻게|얼마나|얼마|언제|몇|알려|주세요|대한|대해|경우|학생이|사용자|질문|내용|단일전공|문서|[아어해]도|되나요|돼요|되나|할\s*수'
)


def _pairs(text):
    """글의 조각들: 한글은 이어진 두 글자마다, 영문·숫자는 낱말째(한 글자는 뺌)."""
    out = set()
    for w in re.findall(r'[가-힣]+|[A-Za-z]+[-\d]*|\d+(?:\.\d+)?', text):
        if re.match(r'[가-힣]', w):
            out |= {w[i : i + 2] for i in range(len(w) - 1)}
        elif len(w) > 1:
            out.add(w.lower())
    return out


def _index(kg):
    """항목 id → (글 전체의 조각들, 글자 수, 이름의 조각들). 한 번 만들어 그래프에 붙여 둔다."""
    if getattr(kg, '_nearby', None) is None:
        rows = {}
        for n in kg.concepts:
            text = ' '.join(
                [n['name'], str(n['attrs'].get('menu_hint') or '')]
                + [str(f.get(k) or '') for f in n['facts'] for k in ('value', 'quote')]
                + [str(c.get(k) or '') for c in kg.claims.get(n['id'], []) for k in ('세부', '값', '원문', '속성')]
            )
            rows[n['id']] = (_pairs(text), len(text), _pairs(n['name']))
        kg._nearby = rows
    return kg._nearby


def scores(kg, weights):
    """({항목 id: 점수}, {조각: 나오는 항목 수}). 드문 조각일수록, 이름에 있을수록 높고, 긴 글은 조금 낮춘다. 점수가 없는 항목은 뺀다. weights: {조각: 무게}."""
    rows = _index(kg)
    total = max(len(rows), 1)
    seen = {p: sum(p in pairs for pairs, _length, _title in rows.values()) for p in weights}
    worth = {p: math.log(1 + total / n) * weights[p] for p, n in seen.items() if n}
    out = {}
    for i, (pairs, length, title) in rows.items():
        score = sum(worth[p] * (1.5 if p in title else 1) for p in worth if p in pairs)
        score /= 0.7 + 0.3 * min(length, 6000) / 1500
        if score > 0:
            out[i] = score
    return out, seen


def legends(kg, picked):
    """칸 값이 기호뿐인 표($·%·X·○)를 골랐으면, 같은 쪽에서 그 기호를 풀이한 항목('%: 주의해서 사용')의 id들."""
    out = []
    for i in picked:
        n = kg.nodes.get(i)
        if not n or not kg.claims.get(i):
            continue
        marks = {
            m
            for c in kg.claims[i]
            for m in re.findall(r'(?:^|[:|]\s*)([^\w\s가-힣.\-~()]|[A-Z])(?=\s*(?:\||$))', str(c.get('값') or ''))
        }
        for t in kg.concepts:
            if marks and t['id'] not in picked + out and _pages(t) & _pages(n) and _explains(t, marks):
                out.append(t['id'])
    return out


def _pages(n):
    """항목이 있는 쪽들."""
    return {x[-1] for x in n.get('src') or []}


def _explains(n, marks):
    """항목의 첫 글이 기호 둘 이상(기호가 하나뿐이면 하나)을 '기호: 뜻' 꼴로 풀이하는가."""
    explained = sum(
        bool(re.search(r'(?:^|\s)' + re.escape(m) + r'\s*[:=：]', f.get('value') or ''))
        for m in marks
        for f in n['facts'][:1]
    )
    return explained >= min(2, len(marks))


def after_query(kg, sel, utterance, res):
    """그래프 조회만 골랐는데 한 줄도 나오지 않았으면 낱말로 항목을 찾는다. 찾았는가. res: 조회 결과."""
    if not kg.curriculum.get('추가 자료') or sel.get('nodes') or sel.get('courses'):
        return False
    if (res or {}).get('결과 수') or (res or {}).get('결과'):
        return False
    nearby(kg, sel, utterance, no_rows=True)
    return bool(sel.get('nodes'))


def nearby(kg, sel, utterance, no_rows=False):
    """질문과 낱말이 겹치는 항목을 sel['nodes']에 더한다(고른 것이 없으면 넷, 있으면 둘까지. 고른 것이 있을 때는 일반 문서만).
    no_rows: 조회문이 있어도 고른 것이 없는 것으로 본다."""
    if not kg.curriculum.get('추가 자료') or sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE', 'CLARIFY'):
        return
    empty = not (sel.get('nodes') or sel.get('courses') or sel.get('cypher') and not no_rows)
    if not empty and not kg.curriculum.get('일반 문서'):
        return
    asked = _pairs(_ASKING.sub(' ', str(utterance) + ' ' + str(sel.get('question_resolved') or '')))
    score, seen = scores(kg, dict.fromkeys(asked, 1))
    rows, few = _index(kg), max(3, max(len(_index(kg)), 1) * 0.15)

    def fits(i):
        """조각이 둘 이상 겹치거나, 드문 조각이 겹치는가."""
        shared = [p for p in asked if p in rows[i][0]]
        return len(shared) >= 2 or any(seen[p] <= few for p in shared)

    ranked = sorted(score, key=lambda i: -score[i])
    best = [i for i in ranked if fits(i) and i not in (sel.get('nodes') or [])][: 4 if empty else 2]
    best += legends(kg, [*(sel.get('nodes') or []), *best])
    if best:
        sel['nodes'] = [*(sel.get('nodes') or []), *best]
        sel['낱말로 더 찾은 항목'] = best


_LIMIT = re.compile(
    r'(\d+(?:\.\d+)?)\s*(?:점|학점|%|퍼센트|회|일|주|개월|년|시간|명|세|cm|ml|분|초)?\s*(?:이상|이하|미만|초과|이내)'
)


def _numbers(text):
    """글에 나온 수들."""
    return {float(n) for n in re.findall(r'\d+(?:\.\d+)?', text)}


def wrong_limit(kg, answer, question, user):
    """질문에 나온 숫자를 자료의 기준인 것처럼 말한 답('3.90 이상이면' — 자료는 3.80)이면 그 문제 [{…}], 아니면 [].
    질문의 숫자는 근거에 있는 숫자인지 보는 검사(number_check)를 통과하므로 따로 본다. user: 작성 입력."""
    if not kg.curriculum.get('추가 자료'):
        return []
    others = {k: v for k, v in user.items() if k not in ('질문', '질문 풀이', '근거')}
    shown = _numbers(json.dumps(user.get('근거') or [], ensure_ascii=False))
    shown |= _numbers(json.dumps(others, ensure_ascii=False))
    asked = _numbers(str(question))
    told = {float(m) for m in _LIMIT.findall(str(question))}  # 질문이 스스로 '… 이상'이라고 말한 수
    bad = [n for n in _LIMIT.findall(str(answer)) if float(n) in asked - told and float(n) not in shown]
    if not bad:
        return []
    return [{'kind': 'NUMBER_NOT_IN_EVIDENCE', 'values': bad, 'why': '질문의 숫자를 자료의 기준으로 말함'}]
