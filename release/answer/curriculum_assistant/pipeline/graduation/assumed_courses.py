"""남은 과목을 모두 이수했다고 볼 때의 학점 — '전필 다 들으면 전공 총학점은?', '(3학년 전공 과목은? →) 다 들으면 몇 학점 돼?'."""

import re

from . import fill_scenarios, judging
from .course_status import (
    NOT_JUDGED,
    credits_of,
    is_judged,
    is_passed,
    required_majors,
    requirement_rows,
    with_credits,
)

ALL_MUST_KEY = '남은 전공필수를 모두 이수했을 때'
ASKS_ALL_REQUIRED = re.compile(
    r'(?:전공\s*필수|전필|필수)\S{0,2}\s*(?:과목\S{0,2}\s*)?(?:(?:나머지|남은\s*(?:거|것|과목))\S{0,2}\s*)?(?:(?:전부|모두|다|마저|싹)\s*)+(?:들으면|이수하면|채우면|따면|끝내면|통과하면)'
)


def all_required(kg, user, result, courses):
    """남은 전공필수를 모두 이수했을 때의 전공 학점과 총 인정 학점."""
    question = str(user.get('질문') or '')
    says_if = ASKS_ALL_REQUIRED.search(question)
    if not is_judged(result) or not (says_if or _goes_on(question, str(user.get('질문 풀이') or ''))):
        return {}
    supposed = fill_scenarios.supposed(kg, [question]) if says_if else None
    if supposed and ([name for name, _id in supposed[0]] != ['전공필수'] or supposed[1] in ('학점', '무엇')):
        return {}  # 다른 구분도 채운다고 했거나 남는 학점을 물은 것은 fill_scenarios가 답한다
    left = [c for c in required_majors(kg) if not is_passed(kg, c, courses)]
    major = next((r for r in requirement_rows(result) if r['요건'] == '전공 학점'), {})
    had = re.search(r'(\d+)\s*학점', str(major.get('학생') or ''))
    total = (result.get('학점 합계') or {}).get('인정 학점')
    if not left or not had or not total:
        return {}
    more = sum(map(credits_of, left))
    return {
        ALL_MUST_KEY: {
            '답': '남은 전공필수는 모두 %d학점 — 이수하면 전공 %d학점(지금 %s + %d), 총 인정 학점 %d학점(지금 %s + %d)'
            % (more, int(had[1]) + more, had[1], more, total + more, judging._num(total), more),
            '남은 전공필수': list(map(with_credits, left)),
        }
    }


def _goes_on(question, reading):
    """앞에서 전공필수를 다 듣는다고 가정하고 '전공은 몇 학점 돼?'라고 이어 물었는가."""
    return (
        '면' not in question
        and re.search(r'(?:몇|얼마)\s*(?:학점)?\S{0,2}\s*(?:돼|되|됨|될|나와)', question)
        and re.search(
            r'(?:전공\s*필수|전필)\S{0,2}\s*(?:과목\S{0,2}\s*)?(?:모두|다|전부)\s*(?:이수|들)\S*\s*(?:상태|뒤|후|때|경우)',
            reading,
        )
    )


def queried_majors(kg, user, result, courses):
    """조회한 전공 과목들을 모두 이수하면 전공이 몇 학점이 되는지."""
    query = user.get('그래프 조회') or {}
    by_code = {n['attrs'].get('code'): n for n in kg.courses.values()}
    nodes = [
        by_code[row['학수번호']]
        for row in query.get('결과 값에 든 과목') or []
        if isinstance(row, dict) and row.get('학수번호') in by_code
    ]
    had = (result.get('학점 합계') or {}).get('전공')
    if (
        not nodes
        or len(nodes) != query.get('결과 값에 든 과목 수')
        or had is None
        or result.get('결론') == NOT_JUDGED
        or any(not str(n['attrs'].get('classification') or '').startswith('전공') for n in nodes)
    ):
        return {}
    new = [n for n in nodes if not is_passed(kg, n, courses)]
    more = sum(map(credits_of, new))
    row = next((r for r in requirement_rows(result) if r['요건'] == '전공 학점'), {})
    standard = re.search(r'\d+', str(row.get('기준') or ''))
    text = '%s학점 = 지금 %s학점 + 그 과목들 가운데 아직 이수하지 않은 %d과목 %s학점(기준 78학점 이상)'
    if standard:
        text = text.replace('78', standard[0])
    return {
        '조회한 과목을 모두 이수하면 학생의 전공 학점': text
        % (judging._num(had + more), judging._num(had), len(new), judging._num(more))
    }
