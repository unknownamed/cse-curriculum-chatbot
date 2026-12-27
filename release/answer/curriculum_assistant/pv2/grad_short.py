"""[12-22 P262 x — 사용자 "고치고 다시 재기", 설계 10절] 값표(grad_compute.table(detail, fill))를 같은 값의 짧은 꼴로(한 줄 글). 모델 없음, 값은 계산하지 않고 옮기기만 한다."""
from . import grad_compute as C

HEAD = ('학생이 화면에 넣은 지금 이수 내역으로 계산한 값이다. 앞 대화에 나온 값과 다르면 여기의 값이 지금 값이다. '
        '판정은 학생이 넣은 이수 내역이 맞다는 전제의 결과다.')


def _course(c):
    head = str(c.get('과목명')) + (' ' + c['학수번호'] if c.get('학수번호') else '')
    rest = [('%s학점' % c['학점']) if c.get('학점') is not None else None, ('%s학기' % c['학기']) if c.get('학기') else None, c.get('성적')]
    return head + ' ' + ' '.join(x for x in rest if x)


def _parts(rows, top=True):
    cites = []
    def text(rs):
        out = []
        for r in rs:
            for x in r.get('원문 위치') or []:
                if x not in cites: cites.append(x)
            out.append('%s %s' % (r['이름'], r['학점']) + ('(%s)' % text(r['구성']) if r.get('구성') else ''))
        return ' + '.join(out)
    t = text(rows)
    return t + (' [%s]' % ', '.join(cites) if cites else '')


def least(r):
    """[12-25 T3] 기준을 넘긴 학점을 넣는지만 원문이 정하지 않아 '확인하지 못함'인 요건(졸업 잔여학점)에서, 확실히 세는 학점만으로 모자란 학점. 아니면 None."""
    if r.get('결과') != '확인하지 못함' or '넘긴' not in str(r.get('학생')): return None
    need, have = C._num(r.get('기준')), C._num(r.get('학생'))
    return C.G._num(need - have) if need is not None and have is not None and need > have else None


def verdict(text, rows):
    """[12-25 T3] '확인한 요건은 모두 충족…'인데 확실히 세는 학점만으로는 모자란 요건이 있으면 그것을 앞에."""
    short = [(r['요건'], least(r)) for r in rows or [] if least(r)]
    if not short or not str(text).startswith('확인한 요건은 모두 충족'): return text
    return '%s, 그 밖의 확인한 요건은 모두 충족, 졸업 가능 여부는 정하지 않음' % ', '.join('%s은 자유선택만 세면 %s학점 부족' % x for x in short)


def _row(r):
    """요건 한 줄: 기준 | 학생 값 | 결과 | 부족·빠진 것 | 넘은 학점 | 설명 | 기준값의 구성(엔진 행의 값 그대로)."""
    credit = r.get('빠진 과목 학점') or {}
    few = least(r)
    out = ['기준 %s' % str(r.get('기준')).replace('개 영역에서 영역별 ', '개 영역 모두에서 영역마다 '), '학생 %s' % r.get('학생'), '자유선택만 세면 부족 %s학점' % few if few else str(r.get('결과'))]
    if r.get('부족') is not None: out.append('부족 %s학점' % r['부족'])
    if r.get('빠진 과목'): out.append('빠진 과목 ' + ', '.join(c + ('(%s학점)' % credit[c] if c in credit else '') for c in r['빠진 과목']))
    if r.get('빠진 영역'): out.append('빠진 영역 ' + ', '.join(r['빠진 영역']))
    if r.get('기준보다 넘은 학점'):   # 0이면 적지 않음(기준과 학생 값이 같음)
        out.append('기준보다 넘은 학점 %s' % r['기준보다 넘은 학점'])
    out += ['%s %s' % (k, v if isinstance(v, (str, int, float)) else ', '.join(map(str, v))) for k, v in r.items()
            if k not in ('요건', '기준', '학생', '결과', '부족', '빠진 과목', '빠진 과목 학점', '빠진 영역', '기준보다 넘은 학점', '기준값의 구성(원문)') and v not in (None, '', [])]
    if r.get('기준값의 구성(원문)'): out.append('기준은 %s' % _parts(r['기준값의 구성(원문)']))
    return ' | '.join(out)


def _credit(cell):
    return ' · '.join(['전체 %d과목 %s학점' % (cell['과목 수'], cell['학점 합'])] + ['%s %s' % kv for kv in cell['구분별'].items()])


def _named(cell):
    names = cell.get('과목명') or {}
    return dict({'전체': '%d과목' % cell['과목 수']}, **{k: '%d과목' % n + (': ' + ' / '.join(names[k]) if names.get(k) else '') for k, n in cell['구분별 과목 수'].items()})


def short(tab):
    judged = tab.get('결론') != '판정하지 않음'
    out = {}
    for k, v in tab.items():
        if k == '이 표':
            out['설명'] = HEAD
        elif k == '요건별':
            out[k] = {r['요건']: _row(r) for r in v}
        elif k == '이수구분별 과목':
            out[k] = {g: {'합': '%d과목 %s학점' % (x['과목 수'], x['학점 합']), '과목': [_course(c) for c in x['과목']]} for g, x in v.items()}
        elif k == '확인하지 못한 요건':
            out[k] = {'수': len(v), '항목': ['%s — %s' % (u['요건'], u['이유']) if u.get('이유') else u['요건'] for u in v]}
        elif k in ('확인하지 못한 요건 수', '학점 합계', '구분별 과목 수·학점 합'):
            continue   # 위 '확인하지 못한 요건'과 아래 '구분별 과목 수와 학점'에 같은 값
        elif k == C.TALLY_KEY:
            n, z = v['과목 수'], v['0학점 과목']
            credit = dict(tab.get('학점 합계') or {}); small = tab.get('구분별 과목 수·학점 합') or {}
            if not judged:   # 판정하지 않는 학생: 학점 합은 학기별 칸에서 더한 값이 아니라 과목 묶음 합
                for g, x in tab['이수구분별 과목'].items():
                    big, sm = C.G._cat(g)
                    for key in dict.fromkeys(y for y in (big, sm) if y): credit[key] = C.G._num((credit.get(key) or 0) + x['학점 합'])
            cells = {'성적표의 과목(행)': '%d과목' % n['성적표의 과목(행)'], '학점에 든 과목': '%d과목' % n['학점에 든 과목'], '0학점을 뺀 과목': '%d과목' % n['0학점 과목을 뺀 과목 수']['전체']}
            for g in dict.fromkeys(list(n['구분별']) + [x for x in ('전공기초',) if judged and credit.get(x)]):
                c = credit.get('교양 이수') if g == '교양' and judged else credit.get(g, (small.get(g) or {}).get('학점 합'))
                a, b = n['구분별'].get(g, 0), n['0학점 과목을 뺀 과목 수'].get(g, 0)
                cells[g] = '%d과목 %s학점' % (a, c) + (', 졸업학점 인정 %s학점' % credit['교양 인정'] if g == '교양' and judged else '') + (', 0학점을 빼면 %d과목' % b if a != b else '')
            out['구분별 과목 수와 학점'] = cells
            if z['과목 수']: out['0학점 과목'] = _named(z)
            out['학기별'] = {t: _credit(x) for t, x in v['학기별'].items()}
            out['연도별'] = {t: _credit(x) for t, x in v['연도별'].items()}
            out['성적별'] = {g: _named(x) for g, x in v['성적별'].items()}
        elif k == '결론':
            out[k] = verdict(v, tab.get('요건별'))
        elif k == C.PASS_ALL_KEY:   # [P262 y]
            out[k] = {g: ('%s학점' % x if g == '총 인정 학점' else verdict(x, v.get('요건별')) if g == '결론' else {r['요건']: _row(r) for r in x} if g == '요건별'
                          else '%d과목 %s학점' % (x['과목 수'], x['학점 합'])) for g, x in v.items()}   # [12-23 ③]
        elif k == C.NOW_KEY:   # [12-25 T1] 다른 목록처럼 이수구분별과 합
            by = {}
            for c in v: by.setdefault(c.get('이수구분'), []).append(_course(c) + (' (이미 이수했고 다시 듣는 중)' if c.get('이미 이수') else ''))
            out[k] = dict({'합': '%d과목 %s학점' % (len({c.get('학수번호') or c.get('과목명') for c in v}), C.G._num(sum(c.get('학점') or 0 for c in v)))}, **by)
        elif k == C.FAILED_KEY:   # [12-25 T2]
            out[k] = [' | '.join(x for x in (_course(c), c.get('이수구분'), '뒤에 다시 이수함' if c.get('다시 이수') else '지금 다시 듣는 중' if c.get('다시 듣는 중') else None, c.get('꼭')) if x) for c in v]
        elif k == C.OUTSIDE_KEY:
            out[k] = [_course(c) + (' (뒤에 다시 이수함)' if c.get('다시 이수') else '') + (' (성적표 %s, 편성표 %s)' % (c['성적표'], c['편성표']) if c.get('편성표') else '') for c in v]
        else:
            out[k] = v
    return out
