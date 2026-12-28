"""[12-24] 그래프 이름에서 규칙으로 뽑는 줄임말(full4c와 같음). 성적표 대화의 이어 묻는 질문에만."""
import re
from functools import lru_cache
from .course_mentions import PARTICLES, WORD


# [12-23 fix2] 목록에 없는 줄임말 — 이름에서 규칙으로만 뽑는다(낱말을 손으로 적지 않음).
#   과목: 컴퓨터공학과 편성표 과목 하나에만 맞는 2~4글자(첫 글자가 같고 나머지 글자가 차례로 나옴). 그래프의 이름·학과 이름에 이미 있는 말은 뺀다.
#   영역·구분: 두 글자 낱말 둘로 된 이름의 첫 글자(전공필수 → 전필, 전공선택 → 전선). 이수 내역이 있는 대화에서만 준다.
def _follows(form, name):
    i = 0
    for ch in name:
        if i < len(form) and ch == form[i]: i += 1
    return i == len(form) and name[0] == form[0] and form != name


@lru_cache(maxsize=4)
def _more_index(names, items, department, known):
    short = {}
    for x in items:
        if re.fullmatch(r"[가-힣]{4}", x): short.setdefault(x[0] + x[2], []).append(x)
    return names, {k: v[0] for k, v in short.items() if len(v) == 1 and k not in known}, department, known


def more_suggestions(question, kg, found, items=False):
    names, short, department, known = getattr(kg, "_short_names", None) or _build(kg)
    out = {}
    for word in WORD.findall(question):
        for form in [word] + [word[:-len(p)] for p in PARTICLES if word.endswith(p)]:
            if form in found or form in out: break
            if items and form in short:
                out[form] = [short[form]]; break
            if not re.fullmatch(r"[가-힣]{2,4}", form) or form in known or _follows(form, department): continue
            hit = [(c, n) for c, n in names if _follows(form, n)]
            if len({n for _, n in hit}) == 1:
                out[form] = ["%s (%s)" % (n, c) for c, n in hit]; break
    return out


def _build(kg):
    names = tuple((n["attrs"]["code"], n["name"]) for n in kg.courses.values() if G_major(n))
    items = tuple(dict.fromkeys(w for n in kg.nodes.values() if n.get("kind") in ("영역", "교과 구분") for w in n["name"].split()))
    words, listed = set(), {x for _, x in names}
    for n in list(kg.nodes.values()) + list(kg.courses.values()):
        words.update(w[:k] for w in WORD.findall(n["name"]) for k in range(2, 5) if n["name"] not in listed)
    kg._short_names = _more_index(names, items, kg.curriculum["학과"], frozenset(words))
    return kg._short_names


def G_major(node):
    return str(node["attrs"].get("classification") or "").startswith("전공")
