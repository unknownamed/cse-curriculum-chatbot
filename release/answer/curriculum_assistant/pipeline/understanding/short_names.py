"""줄임말 목록(course_short_forms.json)에 없는 줄임말을 그래프의 이름에서 규칙으로 찾는다('전필' → 전공필수, '운체' → 운영체제).

과목: 컴퓨터공학과 편성표의 과목 하나에만 맞는 2~4글자(첫 글자가 같고 나머지 글자가 차례로 나옴). 그래프의 이름과 학과 이름에 이미 있는 말은 뺀다.
영역·구분: 두 글자 낱말 둘로 된 이름의 첫 글자끼리(전공필수 → 전필, 전공선택 → 전선)."""

import re

from .course_mentions import PARTICLES, WORD


def more_suggestions(question, kg, found, items=False):
    """질문에 나온 줄임말 → 뜻하는 이름들. 이미 찾은 말(found)은 뺀다. items면 영역·구분의 줄임말도 찾는다."""
    names, short, department, known = getattr(kg, "_short_names", None) or _build(kg)
    out = {}
    for word in WORD.findall(question):
        for form in [word] + [word[: -len(p)] for p in PARTICLES if word.endswith(p)]:
            if form in found or form in out:
                break
            if items and form in short:
                out[form] = [short[form]]
                break
            if not re.fullmatch(r"[가-힣]{2,4}", form) or form in known or _follows(form, department):
                continue
            courses = [(code, name) for code, name in names if _follows(form, name)]
            if len({name for _code, name in courses}) == 1:
                out[form] = ["%s (%s)" % (name, code) for code, name in courses]
                break
    return out


def _follows(form, name):
    """form이 name의 첫 글자로 시작하고 나머지 글자도 차례로 나오는가('운체' ← '운영체제')."""
    i = 0
    for ch in name:
        if i < len(form) and ch == form[i]:
            i += 1
    return i == len(form) and name[0] == form[0] and form != name


def _build(kg):
    """(전공 과목 (학수번호, 이름)들, {영역·구분 줄임말: 이름}, 학과 이름, 줄임말이 아닌 말들) — 그래프마다 한 번만 만든다."""
    names = tuple((n["attrs"]["code"], n["name"]) for n in kg.courses.values() if _is_major(n))
    short = {}
    parts = [w for n in kg.nodes.values() if n.get("kind") in ("영역", "교과 구분") for w in n["name"].split()]
    for name in dict.fromkeys(parts):
        if re.fullmatch(r"[가-힣]{4}", name):
            short.setdefault(name[0] + name[2], []).append(name)
    known, majors = set(), {name for _code, name in names}
    for n in list(kg.nodes.values()) + list(kg.courses.values()):
        if n["name"] not in majors:
            known.update(w[:k] for w in WORD.findall(n["name"]) for k in range(2, 5))
    short = {k: v[0] for k, v in short.items() if len(v) == 1 and k not in known}
    kg._short_names = names, short, kg.curriculum["학과"], frozenset(known)
    return kg._short_names


def _is_major(node):
    return str(node["attrs"].get("classification") or "").startswith("전공")
