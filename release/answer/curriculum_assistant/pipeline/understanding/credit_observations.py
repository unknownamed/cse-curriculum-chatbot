"""학생이 말한 학점을 요건의 기준값과 견준다('교양 36학점 들었는데 충분해?'). 모델을 부르지 않는다.

문장이 아니라 견준 결과의 행(요건·말한 학점·기준·결과·부족한 학점·출처)을 만들어 작성 모델의 '프로그램이 확정한 값'에 넣는다(stages/compose).
견줄 기준은 그 학생에게 적용되는 교육과정의 값이다(basis). 이전 학번이면 자료 연도(2026)의 값이 아니라 19쪽 경과조치가 준 값과 견주고,
그 값이 자료에 없거나 어느 교육과정인지 모르면 견주지 않는다.
요건의 이름(label)과 학점 요건 목록(requirements)은 rules·graduation에서도 쓴다."""

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from ..knowledge.year_ranges import bounds
from .credit_words import OTHER_TYPE

QUALIFIER = re.compile(r"\s+(?:최소이수학점|최소|실질|소계)$")
COMPARED = "학생이 말한 학점과 원문 기준 비교"
SUM_COMPARED = "학생이 말한 학점의 합과 원문 기준 비교"
INPUT_CHECK = "학생이 말한 학점의 입력 확인"
REPLACES = "경과조치가 대신함"  # 그래프 관계: 19쪽 경과조치 행 → 그 행이 값을 대신하는 요건
RETRO_EFFECT = "소급 학점값"  # 그래프 경과조치 항목의 효과(attrs.effect)
SUMS = "합계"  # 그래프 관계: 앞 요건이 뒤 요건의 합계에 들어감


# ---------------- 학점 요건 ----------------
def label(node):
    """요건 이름에서 숫자부터 뒤와 '최소이수학점' 같은 꼬리말을 뗀 것('전공 78학점 이상' → '전공')."""
    prefix = re.split(r"\s+[0-9]", node["name"], maxsplit=1)[0]
    return QUALIFIER.sub("", prefix)


def requirements(graph):
    """'몇 학점 이상' 꼴의 요건들(항목 ID → 노드)."""
    return {
        node["id"]: node
        for node in graph.concepts
        if node["kind"] == "요건"
        and node["attrs"].get("unit") == "학점"
        and node["attrs"].get("op") == "이상"
        and type(node["attrs"].get("value")) is int
        and graph.applies(node["id"])
    }


def normalized(text):
    """빈칸을 떼고 전각·호환 글자를 보통 글자로 바꾼 글."""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))


def leaves(graph, requirement, nodes=None, seen=frozenset()):
    """그 요건의 합계를 이루는 가장 작은 몫들(전공 → 전공필수·최소전공 전공선택·심화전공 전공선택). 나뉘지 않으면 자기 자신."""
    nodes = requirements(graph) if nodes is None else nodes
    parts = [p for p in graph.sources(requirement, SUMS) if p in nodes and requirement not in seen]
    return set().union(*[leaves(graph, p, nodes, seen | {requirement}) for p in parts]) if parts else {requirement}


# ---------------- 이전 학번에 적용되는 값 ----------------
def _span_text(span):
    return str(span[0]) if span[0] == span[1] else '%d~%d' % span


def _lead_number(cell):
    """19쪽 칸 값 '26'·'57(35)'의 앞 숫자. 숫자로 시작하지 않으면 None."""
    found = re.match(r"\s*([0-9]+)(?![0-9])", str(cell))
    return int(found.group(1)) if found else None


def replacements(graph, requirement):
    """이 요건의 값을 대신하는 19쪽 소급 학점 행들: 행 ID(row), 적용연도 구간(span), 값(value), 인쇄된 글(printed).
    칸 이름이 요건 이름(label)과 같은 칸의 값을 쓴다."""
    want = normalized(label(graph.nodes[requirement]))
    out = []
    for edge in graph.inn.get(requirement, ()):
        row = graph.nodes[edge["src_node"]]
        attrs = row["attrs"]
        if edge["type"] != REPLACES or attrs.get("effect") != RETRO_EFFECT or "year_from" not in attrs:
            continue
        cells = [v for k, v in (attrs.get("values") or {}).items() if normalized(k) == want]
        value = _lead_number(cells[0]) if len(cells) == 1 else None
        if value is not None:
            span = (attrs["year_from"], attrs["year_to"])
            out.append({"row": row["id"], "span": span, "value": value, "printed": str(cells[0])})
    return out


def replaced_sum(graph, requirement):
    """'(22학번) 전공 60 들었는데 얼마나 더?' — 19쪽 표에 전공 합계 칸은 없지만 그 몫(전공필수·전공선택) 칸이 같은 행에 빠짐없이 있으면 더한 값.
    칸이 하나라도 없으면 셈하지 않는다(졸업학점처럼 표가 몫을 다 주지 않는 요건). 꼴은 replacements와 같고 sum이 붙는다."""
    nodes = requirements(graph)
    whole = leaves(graph, requirement, nodes)
    if len(whole) < 2 or replacements(graph, requirement):
        return []
    rows = {}  # 행 ID → (덮는 몫, 요건, 그 칸)들
    for part_id in nodes:
        part = leaves(graph, part_id, nodes)
        if part_id != requirement and part < whole:
            for cell in replacements(graph, part_id):
                rows.setdefault(cell["row"], []).append((part, part_id, cell))
    out = []
    for row, cells in rows.items():
        if _covers_exactly([part for part, _, _ in cells], whole):
            shown = ["%s %s" % (label(nodes[part_id]), cell["printed"]) for _, part_id, cell in cells]
            total = sum(cell["value"] for _, _, cell in cells)
            span = cells[0][2]["span"]
            out.append({"row": row, "span": span, "value": total, "printed": " + ".join(shown), "sum": True})
    return out


def _covers_exactly(parts, whole):
    """몫들이 빠짐도 겹침도 없이 전체를 이루는가."""
    return sum(len(part) for part in parts) == len(whole) == len(set().union(*parts))


# ---------------- 어느 교육과정의 값과 견줄지 ----------------
def basis(graph, selection):
    """견줄 교육과정. 근거를 펼칠 때 자료 연도의 요건을 이 학생과 무관하다고 보는 규칙(evidence_expander)과 같다.
    current     연도를 말하지 않았거나 2026학번이거나 적용연도가 자료 연도를 포함한다
    historical  적용연도가 정해졌고 자료 연도와 겹치지 않는다. span(적용연도)과 how(어떻게 정했는지)가 붙는다
    unknown     입학연도만 있고 어느 교육과정인지 확인되지 않았다"""
    slots = selection.get("slots") or {}
    year = graph.curriculum["연도"]
    applicable, admission = bounds(slots.get("curriculum_year")), bounds(slots.get("admission_year"))
    if applicable:
        if applicable[0] <= year <= applicable[1]:
            return {"kind": "current"}
        how = "입학연도로 확정" if selection.get("confirmed") else "학생이 말한 교육과정 적용연도"
        return {"kind": "historical", "span": applicable, "how": how}
    if not admission or _is_current_student(graph, slots, admission):
        return {"kind": "current"}
    from ..knowledge.evidence_expander import either_text, either_year

    # 19쪽이 적용연도를 따로 정한 구간의 학번도, 입학연도와 그 연도에 걸리는 조항이 같으면 어느 쪽인지 몰라도 기준값이 정해진다
    both = either_year(graph, selection.get("confirm_exception_span"), admission)
    if not both:
        return {"kind": "unknown"}
    return {
        "kind": "historical",
        "span": tuple(sorted(both[:2])),
        "text": either_text(both),
        "how": "입학연도와 19쪽이 따로 정한 연도의 기준값이 같음",
    }


def _is_current_student(graph, slots, admission):
    """자료 연도에 입학한 보통 학생인가(전과생·편입생 등은 아니다)."""
    current, prior = graph.by_role("current_students"), graph.by_role("prior_students")
    year = graph.nodes[current]["attrs"].get("admission_year") if current else None
    return slots.get("student_type") in (None, current, prior) and admission == (year, year)


# ---------------- 견주기 ----------------
@dataclass
class _Standard:
    """견줄 기준값 하나."""

    value: int
    where: str  # 어느 교육과정의 값인지
    origin: dict  # 값이 나온 그래프 노드
    printed: str = None  # 원문에 인쇄된 글(값과 다를 때만)


def comparisons(graph, observations, selection=None):
    """학생이 말한 학점들(observations)을 기준값과 견준 행들. 말한 요건을 더해 상위 요건을 견줄 수 있으면 그 행도 붙인다."""
    base = basis(graph, selection or {})
    read = str((selection or {}).get("question_resolved") or "")
    # 복수전공 학생 등이 말한 전공 학점은 단일전공의 합계와 견주지 않는다
    single = not (OTHER_TYPE.search(read) or re.search(r"최소\s*전공", read))
    rows = [_compare(graph, base, obs, single) for obs in observations]
    if base["kind"] == "current":
        rows += sum_rows(graph, observations)
    return rows


def _compare(graph, base, obs, single):
    """말한 학점 하나를 견준 행. 견줄 기준이 없으면 그 까닭을 적은 행."""
    from ..knowledge.evidence_expander import sources

    node = graph.nodes[obs["requirement"]]
    row = {"확정한 것": COMPARED, "요건": label(node), "학생이 말한 학점": obs["amount"], "학생 원문": obs["quote"]}
    year = graph.curriculum["연도"]
    if base["kind"] == "current":
        standard = _Standard(node["attrs"]["value"], "%d 교육과정" % year, node)
    elif base["kind"] == "historical":
        standard = _historical_standard(graph, base, obs["requirement"], single)
        reason = (
            "교육과정 적용연도 %s의 이 요건 기준값을 자료(19쪽 경과조치)가 주지 않음 — "
            "%d 교육과정 기준은 이 학생의 적용 기준이 아니므로 비교하지 않음"
        ) % (base.get("text") or _span_text(base["span"]), year)
    else:
        standard = None
        reason = (
            "이 학생의 교육과정 적용연도를 확인하지 못해 기준값을 정할 수 없음 — "
            "%d 교육과정 기준이 이 학생에게 적용되는지 확인하지 않음"
        ) % year
    if standard is None:
        row.update({"결과": "비교하지 않음", "이유": reason})
        return row
    if standard.value is None:
        return row
    over = Decimal(obs["amount"]) - Decimal(standard.value)
    gap = max(Decimal(0), -over)
    op = node["attrs"].get("op")
    row.update({"기준 학점": standard.value, "기준 조건": op, "기준 교육과정": standard.where})
    if standard.printed:
        row["기준 원문 표기"] = standard.printed
    row.update({"결과": "충족" if not gap else "부족", "부족 학점": format(gap.normalize(), "f")})
    if over > 0:
        row["기준보다 많은 학점"] = format(over.normalize(), "f")
    row["출처"] = sources(standard.origin)
    return row


def _historical_standard(graph, base, requirement, single):
    """이전 교육과정을 적용받는 학생의 기준값. 적용연도 전체를 19쪽 행들이 덮고 그 값이 하나일 때만(아니면 None)."""
    lo, hi = base["span"]
    rows = replacements(graph, requirement) or (replaced_sum(graph, requirement) if single else [])
    cover = [r for r in rows if r["span"][0] <= hi and lo <= r["span"][1]]
    every_year = all(any(r["span"][0] <= y <= r["span"][1] for r in cover) for y in range(lo, hi + 1))
    if not cover or not every_year or len({r["value"] for r in cover}) != 1:
        return None
    first = cover[0]
    where = "교육과정 적용연도 %s (%s, 19쪽 경과조치 %s 행%s)" % (
        base.get("text") or _span_text(base["span"]),
        base["how"],
        ", ".join(_span_text(r["span"]) for r in cover),
        "의 두 칸을 프로그램이 더한 값" if first.get("sum") else "",
    )
    printed = first["printed"] if first["printed"] != str(first["value"]) else None
    return _Standard(first["value"], where, graph.nodes[first["row"]], printed)


def sum_rows(graph, observations):
    """'전필 21, 전선 57 들었어' — 말한 요건들이 한 상위 요건(전공)의 몫 전부이면 그 합을 상위 요건의 기준과 견준 행.
    상위 요건을 학생이 직접 말했거나 몫 가운데 하나라도 말하지 않았으면 만들지 않는다(빠진 몫을 짐작하지 않는다)."""
    from ..knowledge.evidence_expander import sources

    nodes = requirements(graph)
    said = {o["requirement"]: Decimal(o["amount"]) for o in observations if o.get("requirement") in nodes}
    rows = []
    for rid, node in nodes.items():
        if rid in said:
            continue
        used = _said_parts(graph, nodes, said, rid) or _said_leaves(graph, nodes, said, rid)
        if not used or len(used) < 2 or len(set(used)) != len(used):
            continue
        total = sum(said[p] for p in used)
        gap = max(Decimal(0), Decimal(node["attrs"]["value"]) - total)
        rows.append(
            {
                "확정한 것": SUM_COMPARED,
                "요건": label(node),
                "합한 요건": [label(nodes[p]) for p in used],
                "학생이 말한 학점의 합": format(total.normalize(), "f"),
                "기준 학점": node["attrs"]["value"],
                "기준 조건": node["attrs"].get("op"),
                "기준 교육과정": "%d 교육과정" % graph.curriculum["연도"],
                "결과": "충족" if not gap else "부족",
                "부족 학점": format(gap.normalize(), "f"),
                "출처": sources(node),
            }
        )
    return rows


def _said_parts(graph, nodes, said, requirement, seen=frozenset()):
    """합계 관계를 따라 내려가며 모은, 학생이 말한 몫들. 말하지 않은 몫이 있으면 None."""
    parts = [p for p in graph.sources(requirement, SUMS) if p in nodes]
    if not parts or requirement in seen:
        return None
    got = []
    for part in parts:
        below = [part] if part in said else _said_parts(graph, nodes, said, part, seen | {requirement})
        if below is None:
            return None
        got += below
    return got


def _said_leaves(graph, nodes, said, requirement):
    """말한 요건들이 가장 작은 몫까지 내려가면 빠짐없이 전체를 이루는 꼴('전필 15, 전선 30' — 전공선택이 두 몫을 함께 덮는다)."""
    whole = leaves(graph, requirement, nodes)
    below = {p: leaves(graph, p, nodes) for p in said}
    used = [p for p in said if below[p] <= whole]
    return used if len(whole) > 1 and _covers_exactly([below[p] for p in used], whole) else None


# ---------------- 말한 학점이 이상할 때 ----------------
def unsupported_fractions(graph, observations):
    """소수로 말한 학점들('교양 33.5학점'). 과목의 학점이 모두 정수인 교육과정에서만 가린다."""
    fractions = [row for row in observations if Decimal(row["amount"]) % 1]
    if not fractions:
        return []
    values = [course["attrs"].get("credits") for course in graph.courses.values()]
    if not values or any(
        type(v) not in (int, float) or not Decimal(str(v)).is_finite() or Decimal(str(v)) % 1 for v in values
    ):
        return []
    return fractions


def input_checks(graph, invalid):
    """소수 학점처럼 다시 확인해야 할 입력의 행들."""
    return [
        {
            "확정한 것": INPUT_CHECK,
            "요건": label(graph.nodes[row["requirement"]]),
            "학생이 말한 학점": row["amount"],
            "학생 원문": row["quote"],
            "결과": "다시 확인 필요",
            "이유": "이 교육과정에 실린 과목의 이수학점은 모두 정수(프로그램이 과목 표에서 확인)",
        }
        for row in invalid
    ]


# ---------------- 작성 입력에 넣기 ----------------
def attach(note, rows, checks, instruction, keep_resolved=False):
    """작성 입력에 견준 행들을 확정값으로 넣고 '처리' 줄(instruction)을 바꾼 새 입력을 돌려준다.
    고르기의 질문 풀이는 학생이 말하지 않은 학점의 근거가 아니므로 뺀다. 이어 묻는 질문은 풀이가 없으면 앞 조건을 알 길이 없어 남긴다(keep_resolved)."""
    out = {"질문": note["질문"]}
    if keep_resolved and note.get("질문 풀이"):
        out["질문 풀이"] = note["질문 풀이"]
    out["처리"] = instruction
    out.update((k, v) for k, v in note.items() if k not in ("질문", "질문 풀이", "처리"))
    out["프로그램이 확정한 값"] = list(out.get("프로그램이 확정한 값", [])) + list(rows) + list(checks)
    return out


# ---------------- 학생 글에서 말한 학점 직접 읽기 ----------------
# 지금은 부르는 곳이 없다. 말한 학점은 고르기가 옮긴 숫자에서 읽는다(said_numbers).
CREDIT = re.compile(r"(?<![\d.\-])([0-9]+(?:\.[0-9]+)?)\s*학점")
BARE_VALUE = re.compile(r"(?<![\d.\-])([0-9]+(?:\.[0-9]+)?)\s*$")
UNIT_HEADER = re.compile(r"(?<![0-9가-힣])학점\s*(?:으로는|으로|이|은|을)?\s*[:：]?\s*")
VALUE_BOUNDARY = re.compile(r"^\s*(?:$|[,，/;·]|[?!]|\.(?![0-9])|이에요|예요|입니다|이고)")
SEPARATOR = re.compile(r"\s*[,，/;·]\s*")


def bind(graph, claims, user_turns, is_course_list):
    """고르기가 적은 실적(요건·옮긴 말·학점) 가운데 옮긴 말이 정말 그 요건의 학점인 것만. 같은 요건을 다른 값으로 두 번 말했으면 뺀다."""
    if is_course_list:
        return []
    nodes = requirements(graph)
    observations, ambiguous = {}, set()
    shared = shared_unit_values(claims, user_turns)
    for item in claims:
        if not isinstance(item, dict):
            continue
        key, quote, value = (item.get(field) for field in ("requirement", "quote", "amount"))
        if not isinstance(key, str) or key not in nodes or type(value) not in (int, float):
            continue
        exact = quoted_amount(quote, user_turns, shared)
        if exact is None or observed_target(nodes, quote) != key:
            continue
        try:
            if not Decimal(str(value)).is_finite():
                continue
        except InvalidOperation:
            continue
        if key in observations and observations[key]["amount"] != exact:
            ambiguous.add(key)
        observations[key] = {"requirement": key, "amount": exact, "quote": quote}
    return [
        {"requirement": row["requirement"], "amount": format(row["amount"], "f"), "quote": row["quote"]}
        for key, row in observations.items()
        if key not in ambiguous
    ]


def quoted_amount(quotation, user_turns, shared=None):
    """옮긴 말 속의 학점 하나. 학생 글에 없는 말이거나 학점이 둘 이상이면 None."""
    if not isinstance(quotation, str) or not quotation.strip() or not any(quotation in turn for turn in user_turns):
        return None
    tokens = CREDIT.findall(unicodedata.normalize("NFKC", quotation))
    if not tokens:
        return (shared or {}).get(quotation)
    return Decimal(tokens[0]) if len(tokens) == 1 else None


def shared_unit_values(claims, user_turns):
    """'학점은 교양 30, 전공 60'처럼 단위를 앞에 한 번만 적고 늘어놓은 값들(옮긴 말 → 학점)."""
    candidates = {}
    for claim in claims:
        quote = claim.get("quote") if isinstance(claim, dict) else None
        if not isinstance(quote, str):
            continue
        token = BARE_VALUE.search(quote)
        if token and len(re.findall(r"[0-9]+(?:\.[0-9]+)?", quote)) == 1:
            candidates[quote] = Decimal(token.group(1))
    result = {}
    for turn in user_turns:
        for header in UNIT_HEADER.finditer(turn):
            pos = header.end()
            while pos < len(turn):
                quotes = [
                    q for q in candidates if turn.startswith(q, pos) and VALUE_BOUNDARY.match(turn[pos + len(q) :])
                ]
                if len(quotes) != 1:
                    break
                quote = quotes[0]
                result[quote] = candidates[quote]
                separator = SEPARATOR.match(turn, pos + len(quote))
                if not separator:
                    break
                pos = separator.end()
    return result


def observed_target(nodes, quotation):
    """옮긴 말이 부르는 요건 하나. 이름이 가장 길게 맞는 것이 둘 이상이면 None."""
    target_text = normalized(quotation)
    labels = {key: normalized(label(node)).removesuffix("학점") for key, node in nodes.items()}
    found = {key: len(name) for key, name in labels.items() if name and name in target_text}
    if not found:
        return None
    winners = [key for key, size in found.items() if size == max(found.values())]
    return winners[0] if len(winners) == 1 else None
