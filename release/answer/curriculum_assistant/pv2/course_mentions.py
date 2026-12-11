"""Supply possible course references, without selecting a course or answering the question."""
import json
import re
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def abbreviations():
    return json.loads(Path(__file__).with_name("course_short_forms.json").read_bytes())


# Accept standalone forms and case/topic particles. Never match inside another word.
WORD = re.compile(r"[가-힣0-9ⅠⅡⅢⅣA-Za-z]+")
PARTICLES = ("으로는", "에서는", "에서", "으로", "이랑", "하고", "부터", "까지", "은", "는", "이", "가", "을", "를", "도", "만", "와", "과", "랑", "에", "로")


def suggestions(question, courses):
    index = abbreviations()
    found = {}
    for word in WORD.findall(question):
        forms = [word] + [word[:-len(p)] for p in PARTICLES if word.endswith(p)]
        for form in forms:
            if form not in index or form in found:
                continue
            matches = [f"{name} ({code})" for code, name in index[form]
                       if code in courses and courses[code]["name"] == name]
            if 0 < len(matches) <= 4:
                found[form] = matches
                break
    return found


@lru_cache(maxsize=4)
def title_pattern(names):
    # Longest official title wins over a shorter course title embedded in it.
    titles = "|".join(re.escape(name) for name in sorted(names, key=lambda s: (-len(s), s)))
    particles = "|".join(PARTICLES)
    return re.compile(r"(?<!\w)(?P<title>" + titles + r")(?=(?:" + particles + r")?(?!\w))")


def official_references(question, courses):
    by_name = {}
    for code, node in courses.items():
        by_name.setdefault(node["name"], []).append(code)
    references = {}
    for match in title_pattern(tuple(sorted(by_name))).finditer(question):
        name = match["title"]
        references[name] = ", ".join(sorted(by_name[name]))
    return references
