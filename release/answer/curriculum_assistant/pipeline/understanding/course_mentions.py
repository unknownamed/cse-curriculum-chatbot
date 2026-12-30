"""질문에 나온 과목 줄임말의 뜻 후보를 찾는다('운체' → 운영체제). 후보만 알려 주고, 어느 과목인지는 고르기 모델이 문맥으로 정한다."""

import json
import re
from functools import lru_cache
from pathlib import Path

WORD = re.compile(r"[가-힣0-9ⅠⅡⅢⅣA-Za-z]+")
# 줄임말 뒤에 붙는 조사(긴 것부터). 다른 낱말 속에 든 글자는 줄임말로 보지 않는다
PARTICLES = (
    "으로는",
    "에서는",
    "에서",
    "으로",
    "이랑",
    "하고",
    "부터",
    "까지",
    "은",
    "는",
    "이",
    "가",
    "을",
    "를",
    "도",
    "만",
    "와",
    "과",
    "랑",
    "에",
    "로",
)


@lru_cache(maxsize=1)
def abbreviations():
    """줄임말 → [(학수번호, 과목명)] 목록 파일."""
    return json.loads(Path(__file__).with_name("course_short_forms.json").read_bytes())


def suggestions(question, courses):
    """질문의 낱말(조사를 뗀 꼴도) 가운데 목록에 있는 줄임말 → '과목명 (학수번호)'들. 뜻이 넷을 넘으면 후보로 내지 않는다."""
    index = abbreviations()
    found = {}
    for word in WORD.findall(question):
        for form in [word] + [word[: -len(p)] for p in PARTICLES if word.endswith(p)]:
            if form not in index or form in found:
                continue
            matches = [
                f"{name} ({code})" for code, name in index[form] if code in courses and courses[code]["name"] == name
            ]
            if 0 < len(matches) <= 4:
                found[form] = matches
                break
    return found


@lru_cache(maxsize=4)
def title_pattern(names):
    """과목명 전체를 찾는 정규식. 긴 이름을 먼저 맞춰, 긴 이름 속에 든 짧은 과목명으로 잘못 잡지 않는다."""
    titles = "|".join(re.escape(name) for name in sorted(names, key=lambda s: (-len(s), s)))
    particles = "|".join(PARTICLES)
    return re.compile(r"(?<!\w)(?P<title>" + titles + r")(?=(?:" + particles + r")?(?!\w))")
