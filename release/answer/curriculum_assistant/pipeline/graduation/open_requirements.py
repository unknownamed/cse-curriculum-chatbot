"""아직 채워지지 않은 요건을 글로 적는다: 모자란 요건의 목록(open_requirements), 요건마다 무엇이 얼마나 모자란지(gaps)."""

import re

from . import judging, requirement_values

_FREE_ONLY = '자유선택만 세면 %s학점 부족 — 기준을 넘긴 교양·전공 학점이 들어가는지는 원문이 정하지 않음. 자유선택 교과목을 %s학점 더 들으면 그와 상관없이 채워짐'


def _free_only(credits):
    return _FREE_ONLY % (credits, credits)


def open_requirements(result):
    """졸업 전체를 물었을 때의 모자란 요건과, 원문이 정하지 않아 충족을 가리지 못한 요건(있을 때만)."""
    from .compact_table import least

    lacking, unsure = [], []
    for row in result.get('요건별') or []:
        free = least(row)  # 자유선택만 세었을 때 모자란 학점
        if row['결과'] == '부족' or free:
            lacking.append(row['요건'] + ('(%s)' % _free_only(free) if free else ''))
        elif row['결과'] == '확인하지 못함':
            unsure.append(row['요건'])
    out = {'모자란 요건': lacking}
    if unsure:
        out['원문이 정하지 않아 충족을 가리지 못한 요건'] = unsure
    return out


def taking(row, then):
    """빠진 과목 가운데 지금 듣고 있어 통과하면 채워지는 것. then: 지금 듣는 과목을 모두 통과했을 때의 같은 요건 줄(없으면 None)."""
    return [x for x in (row or {}).get('빠진 과목') or [] if x not in (then.get('빠진 과목') or [])] if then else []


def mark_taking(text, row, then):
    """요건 줄의 '빠진 과목' 이름 바로 옆에 '지금 듣는 중'을 적는다."""
    for name in taking(row, then):
        text = re.sub(r'((?:빠진 과목 |, )%s\([\d.]+학점)\)' % re.escape(name), r'\1, 지금 듣는 중)', text)
    return text


def _gap(kg, row, free, taking_now):
    """요건 하나에서 모자란 것."""
    if free:
        return _free_only(free)
    if row.get('빠진 과목'):
        credits = requirement_values._missing_credits(kg, row).get('빠진 과목 학점') or {}

        def named(course):
            notes = ['%s학점' % judging._num(credits[course])] if course in credits else []
            notes += ['지금 듣는 중'] if course in taking_now else []
            return course + ('(%s)' % ', '.join(notes) if notes else '')

        return ', '.join(map(named, row['빠진 과목'])) + ' 빠짐'
    if row.get('빠진 영역'):
        return ', '.join(row['빠진 영역']) + ' 영역 빠짐'
    if row.get('부족'):
        return '%s학점 부족' % judging._num(row['부족'])
    return re.sub(r'\s*이수$', '', str(row.get('기준') or '')) + ' 빠짐'


def gaps(kg, base, then=None):
    """→ {'졸업학점': '16학점 부족', '전공필수 과목': '데이타통신(3학점), 졸업논문(0학점, 지금 듣는 중) 빠짐', '균형교양 영역': '사회와문화 영역 빠짐'}.
    then: 지금 듣는 과목을 모두 통과했을 때의 결과. 목록을 하나 더 만들지 않고 같은 칸에 함께 적는다."""
    from .compact_table import least

    then_rows = {row['요건']: row for row in (then or {}).get('요건별') or []}
    then_gaps = gaps(kg, then) if then else {}
    out = {}
    for row in base.get('요건별') or []:
        name, free = row['요건'], least(row)
        if row['결과'] != '부족' and not free:
            continue
        then_row = then_rows.get(name)
        taking_now = taking(row, then_row)
        text = _gap(kg, row, free, taking_now)
        if then and not (
            taking_now and name in then_gaps
        ):  # 이름 옆의 '지금 듣는 중'으로 이미 갈리는 줄은 되풀이하지 않는다
            if then_gaps.get(name) == text:
                text += '(지금 듣는 과목을 모두 통과해도 그대로)'
            else:
                met = '채워짐' if (then_row or {}).get('결과') == '충족' else '원문이 정하지 않아 가리지 못함'
                text += '(지금 듣는 과목을 모두 통과하면 %s)' % (then_gaps.get(name) or met)
        out[name] = text
    return out


def spell_out(kg, sel, asked, result, after):
    """졸업까지 무엇이 부족한지를 물었고 답이 '졸업 전체' 칸뿐이면, 이름만 적힌 모자란 요건을 요건마다 무엇이 얼마나 모자란지로 바꾼다.
    다른 칸이 답을 주는 질문(몇 학점·몇 과목·가정)은 그대로 둔다."""
    if list(asked or {}) != ['졸업 전체'] or not any(
        isinstance(row, dict) and row.get('연산') == '부족한 것' and row.get('항목') == '전체'
        for row in sel.get('물은 것') or []
    ):
        return
    cell = asked['졸업 전체']
    if any('(' not in str(x) for x in (cell or {}).get('모자란 요건') or []):
        cell['모자란 요건'] = gaps(kg, result, after[0] if after else None)
