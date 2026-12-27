"""[12-27 F608~F612] 모든 대화의 작성 입력에 더하는 다섯 가지 — 그래프에 이미 있는 값인데 물은 꼴로 주지 않아 작성이 놓치던 것. 새 사실은 만들지 않는다."""
import re

_num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
_show = lambda v: '%g' % v


def _put(note, row): return dict(note, **{'계산': [row] + list(note.get('계산') or [])})


def per_row(note, sel):
    """[F608] 조회문이 과목마다 묶은 채 sum·max를 불러, 과목 줄마다 자기 학점이 '합계'로 붙거나('total_credits': 3) 가장 큰 것만 고르지 못하고 모두 돌려준 것. 합은 프로그램이 내고, 가장 큰(작은) 줄만 남긴다."""
    got = note.get('그래프 조회'); q = str((sel.get('cypher_result') or {}).get('쿼리') or sel.get('cypher') or '')
    rows = got.get('결과') if isinstance(got, dict) else None
    if not isinstance(rows, list) or len(rows) < 2 or not all(isinstance(r, dict) and _num(r.get('학점')) and r.get('과목명') for r in rows) or '값을 줄인' in str(got)[:200]: return note
    if got.get('결과 수') not in (None, len(rows)): return note
    for m in re.finditer(r'\bsum\s*\(\s*\w+\.`?학점`?\s*\)\s+AS\s+`?([\w가-힣]+)`?', q, re.I):
        if all(r.get(m[1]) == r['학점'] for r in rows) and len({r['과목명'] for r in rows}) == len(rows):
            bare = lambda v: {k: bare(x) for k, x in v.items() if k != m[1]} if isinstance(v, dict) else [bare(x) for x in v] if isinstance(v, list) else v
            got = bare({k: v for k, v in got.items() if k != '결과'})
            return dict(note, **{'그래프 조회': dict(got, **{'이 과목들의 학점 합계': '%s학점(%d과목)' % (_show(sum(r['학점'] for r in rows)), len(rows)), '결과': [{k: v for k, v in r.items() if k != m[1]} for r in rows]})})
    m = re.search(r'\b(max|min)\s*\(\s*(\w+(?:\.`?학점`?)?)\s*\)', q, re.I)
    if m and ('학점' in m[2] or re.search(r'\.`?학점`?\s+AS\s+%s\b' % re.escape(m[2]), q, re.I)) and re.search(r'가장|제일|최대|최소|최고', str(got.get('조회한 것')) + str(note.get('질문 풀이'))):
        top = (max if m[1].lower() == 'max' else min)(r['학점'] for r in rows); keep = [r for r in rows if r['학점'] == top]
        if len(keep) < len(rows): return dict(note, **{'그래프 조회': dict(got, **{'결과 수': len(keep), '결과': keep})})
    return note


_WHEN = re.compile(r'(?:몇|어느|무슨|어떤)\s*(?:학년|학기)|언제|(?:학년|학기)\s*(?:별|마다)')
_PLAN = (('심화전공', r'심화\s*전공', '전공 / 심화 전공 / 전공선택'), ('최소전공 전공선택', r'최소\s*전공', '전공 / 최소 전공 / 전공선택'), ('기초교양', r'기초\s*교양|기교', '교양 / 기초교양'), ('균형교양', r'균형\s*교양|균교', '교양 / 균형교양'),
         ('교양 잔여학점', r'교양\s*잔여', '교양 / 잔여학점'), ('졸업 잔여학점', r'졸업\s*잔여|졸잔|자유\s*선택|자선', '졸업잔여학점'))
def spread(kg, note, sel):
    """[F610] '심화전공 33학점은 몇 학년 때 들으라고 돼 있어?' — 학점 구분을 언제 이수하도록 배분했는지는 16쪽 배분표에 있는데, 고르기가 과목 편성표만 골라 '정해져 있지 않다'고 함."""
    q = str(note.get('질문') or '')
    if 'I.TERM_PLAN' in (sel.get('nodes') or []) or 'I.TERM_PLAN' not in kg.nodes or sel.get('courses') or sel.get('route') not in ('LOOKUP', 'PERSONAL', 'NO_EVIDENCE') or not _WHEN.search(q) or re.search(r'과목\s*(?:은|이|들|중|목록)|(?:무슨|어떤)\s*과목|열리|열려|개설|편성|바꿀|신청|까지', q): return note
    if str((sel.get('slots') or {}).get('admission_year') or kg.curriculum['연도']) != str(kg.curriculum['연도']): return note
    hit = [(n, lab) for n, w, lab in _PLAN if re.search(w, q)]; rows = {r['label']: r['values'] for r in kg.nodes['I.TERM_PLAN'].get('member_rows') or []}
    if len(hit) != 1 or hit[0][1] not in rows: return note
    v = {k[len('배분 계획 '):]: x for k, x in rows[hit[0][1]].items() if k.startswith('배분 계획 ') and x}
    if not v: return note
    return _put(note, {'계산': '16쪽 학년·학기별 학점 배분표에서 %s을 이수하도록 배분한 학기' % hit[0][0], '답': '%s (모두 %s학점). 표의 배분 계획이고, 그 학기에 꼭 이수해야 한다는 규정은 아님' % (', '.join('%s %s학점' % (k, _show(x)) for k, x in v.items()), _show(sum(v.values())))})


_MEANS = re.compile(r'뭐(?:예|에|야|지|죠|임|냐|래|ㅇ|\s*\?)|뭔(?:지|가|데|\s*(?:뜻|말|의미|숫자))|무엇|무슨|뜻|의미|왜|어떤\s*(?:값|숫자|수)')
def unsaid(kg, note, sel):
    """[F611] '144 옆 괄호의 102는 뭐예요?' — 원문이 풀이하지 않았다고 그래프에 적혀 있는데, 함께 준 맞춰 본 계산을 원문의 뜻처럼 답함."""
    q = str(note.get('질문') or '')
    if not _MEANS.search(q): return note
    said = set(re.findall(r'(?<![\d.])\d{2,}(?![\d.])', q)); here = [c for n in sel.get('nodes') or [] for c in kg.claims.get(n) or []]
    hit = {c['id']: c for c in here if c.get('관계') == '뜻' and c.get('해결') == '원문이 정하지 않음' and re.search(r'괄호', str(c.get('세부'))) and said & set(re.findall(r'\d{2,}', str(c.get('세부'))))}
    if len(hit) != 1: return note
    c = next(iter(hit.values())); v = said & set(re.findall(r'\d{2,}', str(c['세부'])))
    same = [re.sub(r'\s*\([^()]*\)\s*$', '', str(x['세부'])) for x in here if str(x.get('값')) in v and x.get('해결') == '정함' and x.get('유도')]
    def _bare(xs): return [x for x in xs if not (isinstance(x, str) and '[계산' in x and any(re.search(r'(?<!\d)%s(?!\d)' % n, x) for n in v))] if isinstance(xs, list) else xs
    note = dict(note, **{'근거': [dict(e, **{k: _bare(x) for k, x in e.items()}) if isinstance(e, dict) else e for e in note.get('근거') or []]})   # 맞춰 본 셈은 아래 답에만 한 번 — 근거에 있으면 원문의 뜻처럼 옮김
    return _put(note, {'계산': '%s의 뜻' % c['세부'], '답': '원문에 뜻풀이가 없어 확인할 수 없음%s' % ('(참고: %s과 값이 같다는 것은 프로그램이 맞춰 본 셈이고, 원문이 적은 뜻이 아님)' % same[0] if same else '')})


_WASTE = re.compile(r'버려|버리|날아|날라|날리|사라|없어지|소용|낭비|헛')
_OVER = re.compile(r'넘[는은긴친치어]|초과|남[는은]|넘게|넘겨|더\s*(?:들|이수)|많이\s*(?:들|이수)')
def wasted(note, sel):
    """[F615] '전공 90학점 들으면 남는 12학점은 버려지는거야?' — F609는 '어디로 가'에만 걸려, 잔여학점 규정만 보고 판단할 수 없다고 함."""
    q = str(note.get('질문') or ''); F = general_fix()
    if not _WASTE.search(q) or not _OVER.search(q) or not re.search(r'전공|전선', q) or F._NOT_OWN.search(q) or F._OTHERS_MAJOR.search(str(note.get('질문 풀이') or '')) or (sel or {}).get('route') in ('OUT_OF_SCOPE', 'SERVICE'): return note
    if any('졸업학점에 들어가는지' in str(r.get('계산')) for r in note.get('계산') or [] if isinstance(r, dict)): return note
    return _put(note, {'계산': '기준을 넘겨 이수한 전공 학점이 졸업학점에 들어가는지', '답': '들어감(버려지지 않음) — 전공은 이수한 학점을 모두 졸업학점(총 인정 학점)에 셈함(교양과 달리 전공의 인정 상한은 원문에 없음)'})


def general_fix():
    from . import general_fix as F
    return F


_NONE = re.compile(r'(?:아예|전혀|한\s*번도|하나도|완전히?|그냥)\s*(?:안\s*(?:들|이수|받|해)|듣지\s*않|이수하지\s*않)|(?:안\s*(?:들어|이수해|받아|해)도|듣지\s*않아도|이수하지\s*않아도)\s*(?:되|돼|괜찮|상관)')
def released(note, sel):
    """[F612] '(심층상담 6회 해제) 그럼 아예 안 들어도 되는 건가요?' — 해제된 것은 그 요건이고, 해제된 뒤 남는 요건은 원문이 정하지 않았다."""
    if not _NONE.search(str(note.get('질문') or '')) or re.search(r'\d\s*(?:번|회)|여섯\s*번', str(note.get('질문') or '')): return note
    for row in note.get('근거') or []:
        for x in ((row.get('값') if isinstance(row, dict) and isinstance(row.get('값'), dict) else {}) or {}).get('이 연도 구간의 같은 주제 조항') or []:
            open_ = [t for t in x.get('원문이 정하지 않은 것') or [] if '해제 뒤' in str(t)]
            if x.get('효과') == '이수 해제' and len(open_) == 1:
                what = ', '.join('%s %s' % kv for kv in (x.get('원문 값') or {}).items())
                return _put(note, {'계산': '해제된 뒤 한 번도 이수하지 않아도 되는지', '답': '원문이 정하지 않음 — 해제된 것은 "%s 이수" 요건임(이 요건은 채우지 않아도 됨). 해제된 뒤 따로 남는 이수 요건이 있는지는 적혀 있지 않아, 아예 이수하지 않아도 된다고도 이수해야 한다고도 확인할 수 없음' % what})
    return note


def more(kg, note, sel):
    if (sel or {}).get('route') in ('OUT_OF_SCOPE', 'GUARD', 'SERVICE'): return note
    return wasted(released(unsaid(kg, spread(kg, per_row(note, sel), sel), sel), sel), sel)
