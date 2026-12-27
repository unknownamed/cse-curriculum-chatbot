"""Bind earned-credit observations to exact student text and graph requirements.

[cons_20261124s56h, S5 — 고칠 것 P18·P45] 프로그램이 최종 답 문장을 만들던 경로(offer·accepted·display·confirmation,
작성 모델에 JSON 상수만 쓰게 하는 형식 제약)를 없앴다. 이제 비교 행(요건·학생이 말한 학점·기준 학점·결과·부족 학점·출처)을
작성 입력의 '프로그램이 확정한 값'에 넣고(attach), 문장은 작성 모델이 쓴다(AGENTS 3절 ④).
비교 기준 교육과정(basis): 학생의 교육과정 적용연도가 정해졌고 자료 연도(2026)와 겹치지 않으면 2026 요건과 비교하지 않는다.
그 연도의 값을 원문이 주면(19쪽 소급 학점 행이 '경과조치가 대신함'으로 그 요건을 대신하고, 행의 칸 이름이 요건 이름표와 같을 때) 그 값과 비교한다."""

from decimal import Decimal, InvalidOperation
import re
import unicodedata

from .year_scope import bounds


CREDIT = re.compile(r"(?<![\d.\-])([0-9]+(?:\.[0-9]+)?)\s*학점")
BARE_VALUE = re.compile(r"(?<![\d.\-])([0-9]+(?:\.[0-9]+)?)\s*$")
UNIT_HEADER = re.compile(r"(?<![0-9가-힣])학점\s*(?:으로는|으로|이|은|을)?\s*[:：]?\s*")
VALUE_BOUNDARY = re.compile(r"^\s*(?:$|[,，/;·]|[?!]|\.(?![0-9])|이에요|예요|입니다|이고)")
SEPARATOR = re.compile(r"\s*[,，/;·]\s*")
QUALIFIER = re.compile(r"\s+(?:최소이수학점|최소|실질|소계)$")
COMPARED = "학생이 말한 학점과 원문 기준 비교"
INPUT_CHECK = "학생이 말한 학점의 입력 확인"
REPLACES = "경과조치가 대신함"      # 그래프 관계: 19쪽 경과조치 행 → 그 행이 값을 대신하는 2026 요건
RETRO_EFFECT = "소급 학점값"         # 그래프 경과조치 항목의 효과(attrs.effect)
SUM_COMPARED = "학생이 말한 학점의 합과 원문 기준 비교"   # [cons_20261202h2 ③ T3]
SUMS = "합계"                      # 그래프 관계: 앞 요건이 뒤 요건의 합계에 들어감


def label(node):
    prefix = re.split(r"\s+[0-9]", node["name"], maxsplit=1)[0]
    return QUALIFIER.sub("", prefix)


def requirements(graph):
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
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))


def shared_unit_values(claims, user_turns):
    """Read model-quoted, consecutive values under one explicit credit unit."""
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
                quotes = [q for q in candidates if turn.startswith(q, pos)
                          and VALUE_BOUNDARY.match(turn[pos + len(q):])]
                if len(quotes) != 1:
                    break
                quote = quotes[0]
                result[quote] = candidates[quote]
                separator = SEPARATOR.match(turn, pos + len(quote))
                if not separator:
                    break
                pos = separator.end()
    return result


def quoted_amount(quotation, user_turns, shared=None):
    if not isinstance(quotation, str) or not quotation.strip() or not any(quotation in turn for turn in user_turns):
        return None
    tokens = CREDIT.findall(unicodedata.normalize("NFKC", quotation))
    if not tokens:
        return (shared or {}).get(quotation)
    return Decimal(tokens[0]) if len(tokens) == 1 else None


def observed_target(nodes, quotation):
    target_text = normalized(quotation)
    labels = {
        key: normalized(label(node)).removesuffix("학점")
        for key, node in nodes.items()
    }
    found = {key: len(name) for key, name in labels.items() if name and name in target_text}
    if not found:
        return None
    winners = [key for key, size in found.items() if size == max(found.values())]
    return winners[0] if len(winners) == 1 else None


def bind(graph, claims, user_turns, is_course_list):
    """Use the exact credit token in each accepted quote as the observation value."""
    nodes = requirements(graph)
    observations = {}
    ambiguous = set()
    if is_course_list:
        return []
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
        for key, row in observations.items() if key not in ambiguous
    ]


def unsupported_fractions(graph, observations):
    """An integer-credit catalog cannot sum to fractional earned credits."""
    fractions = [row for row in observations if Decimal(row["amount"]) % 1]
    if not fractions:
        return []
    values = [course["attrs"].get("credits") for course in graph.courses.values()]
    if not values or any(type(v) not in (int, float) or not Decimal(str(v)).is_finite()
                         or Decimal(str(v)) % 1 for v in values):
        return []
    return fractions


def _span_text(span):
    return str(span[0]) if span[0] == span[1] else '%d~%d' % span


def _lead_number(cell):
    """19쪽 칸 값 '26'·'57(35)'의 본값(앞 숫자). 숫자로 시작하지 않으면 None."""
    found = re.match(r"\s*([0-9]+)(?![0-9])", str(cell))
    return int(found.group(1)) if found else None


def replacements(graph, requirement):
    """19쪽 소급 학점 행 가운데 이 요건을 '경과조치가 대신함'으로 대신하는 행과 그 칸의 원문 값.
    칸은 행의 원문 값 칸(attrs.values) 가운데 칸 이름이 요건 이름표(label)와 같은 것 하나(그래프 값끼리 대조, 낱말 목록 없음)."""
    want = normalized(label(graph.nodes[requirement]))
    out = []
    for edge in graph.inn.get(requirement, ()):
        if edge["type"] != REPLACES:
            continue
        row = graph.nodes[edge["src_node"]]
        attrs = row["attrs"]
        if attrs.get("effect") != RETRO_EFFECT or "year_from" not in attrs:
            continue
        cells = [v for k, v in (attrs.get("values") or {}).items() if normalized(k) == want]
        if len(cells) == 1 and _lead_number(cells[0]) is not None:
            out.append({"row": row["id"], "span": (attrs["year_from"], attrs["year_to"]),
                        "value": _lead_number(cells[0]), "printed": str(cells[0])})
    return out


def leaves(graph, requirement, nodes=None, seen=frozenset()):
    """그래프 '합계' 관계를 끝까지 따라간 몫들(전공 → 전공필수·최소전공 전공선택·심화전공 전공선택)."""
    nodes = requirements(graph) if nodes is None else nodes
    parts = [p for p in graph.sources(requirement, SUMS) if p in nodes and requirement not in seen]
    return set().union(*[leaves(graph, p, nodes, seen | {requirement}) for p in parts]) if parts else {requirement}


def replaced_sum(graph, requirement):
    """[12-27 F575] '(22학번) 전공 60 들었는데 얼마나 더?'에 19쪽 표에 전공 합계 칸이 없어 비교하지 않음 — 그 요건을 이루는 몫 전부를 같은 19쪽 행의 칸들이 빠짐도 겹침도 없이 대신하면(전공필수 21 + 전공선택 57) 그 칸들의 합.
    칸 하나라도 없으면 셈하지 않는다(졸업학점처럼 표가 몫을 다 주지 않는 요건)."""
    nodes = requirements(graph)
    whole = leaves(graph, requirement, nodes)
    if len(whole) < 2 or replacements(graph, requirement):
        return []
    rows = {}
    for rid in nodes:
        part = leaves(graph, rid, nodes)
        if rid != requirement and part < whole:
            for r in replacements(graph, rid):
                rows.setdefault(r["row"], []).append((part, rid, r))
    out = []
    for row, cells in rows.items():
        if sum(len(part) for part, _rid, _r in cells) == len(whole) == len(set().union(*[part for part, _rid, _r in cells])):
            out.append({"row": row, "span": cells[0][2]["span"], "value": sum(r["value"] for _part, _rid, r in cells),
                        "printed": " + ".join("%s %s" % (label(nodes[rid]), r["printed"]) for _part, rid, r in cells), "sum": True})
    return out


def basis(graph, selection):
    """비교 기준 교육과정. expand.expand의 '자료 연도 요건과 무관(unrelated)' 판단과 같은 규칙이다.
    - 교육과정 적용연도가 정해졌고(학생이 말함 또는 확정 단계가 입학연도로 정함) 자료 연도와 겹치지 않으면 'historical'
    - 입학연도만 있고 그 학생이 자료 연도 학번(전과·편입 등 다른 유형 아님)이 아니면 'unknown'(적용연도 미확인). 19쪽이 적용연도를 따로 정한 구간의 학번은 두 연도에 걸리는 조항이 같으면 'historical'
    - 그 밖(연도를 말하지 않음, 2026학번, 2026을 포함한 적용연도)은 'current'"""
    slots = selection.get("slots") or {}
    year = graph.curriculum["연도"]
    applicable = bounds(slots.get("curriculum_year"))
    admission = bounds(slots.get("admission_year"))
    current, prior = graph.by_role("current_students"), graph.by_role("prior_students")
    if applicable:
        if applicable[0] <= year <= applicable[1]:
            return {"kind": "current"}
        return {"kind": "historical", "span": applicable,
                "how": "입학연도로 확정" if selection.get("confirmed") else "학생이 말한 교육과정 적용연도"}
    if admission:
        ordinary = slots.get("student_type") in (None, current, prior)
        cur = graph.nodes[current]["attrs"].get("admission_year") if current else None
        if not (ordinary and admission == (cur, cur)):
            from .expand import either_text, either_year
            both = either_year(graph, selection.get("confirm_exception_span"), admission)   # [12-26 F515] 입학연도와 19쪽이 따로 정한 연도의 조항이 모두 같으면 어느 쪽인지 몰라도 기준값이 정해진다
            return {"kind": "historical", "span": tuple(sorted(both[:2])), "text": either_text(both), "how": "입학연도와 19쪽이 따로 정한 연도의 기준값이 같음"} if both else {"kind": "unknown"}
    return {"kind": "current"}


def comparisons(graph, observations, selection=None):
    """학생이 말한 학점(observations)을 비교 기준 교육과정의 기준값과 비교한 행(문장이 아니라 값).
    '출처'는 기준값이 나온 그래프 항목의 출처다. 행 전체는 기록(sel['credit_comparison'])에, 같은 행이 작성 입력에 간다."""
    from .expand import sources
    from .said_credits import _OTHER_TYPE
    read = str((selection or {}).get("question_resolved") or "")
    single = not (_OTHER_TYPE.search(read) or re.search(r"최소\s*전공", read))   # [12-27 F575] 복수전공 학생 등이 말한 전공 학점은 단일전공 합계와 견주지 않음
    base = basis(graph, selection or {})
    year = graph.curriculum["연도"]
    rows = []
    for obs in observations:
        rid = obs["requirement"]
        node = graph.nodes[rid]
        attrs = node["attrs"]
        row = {"확정한 것": COMPARED, "요건": label(node), "학생이 말한 학점": obs["amount"], "학생 원문": obs["quote"]}
        standard, printed, where, origin = None, None, None, None
        if base["kind"] == "current":
            standard, where, origin = attrs["value"], "%d 교육과정" % year, node
        elif base["kind"] == "historical":
            lo, hi = base["span"]
            cover = [r for r in replacements(graph, rid) or (replaced_sum(graph, rid) if single else []) if r["span"][0] <= hi and lo <= r["span"][1]]   # [12-27 F575]
            inside = all(any(r["span"][0] <= y <= r["span"][1] for r in cover) for y in range(lo, hi + 1))
            if cover and inside and len({r["value"] for r in cover}) == 1:
                standard = cover[0]["value"]
                printed = cover[0]["printed"] if cover[0]["printed"] != str(standard) else None
                origin = graph.nodes[cover[0]["row"]]
                where = "교육과정 적용연도 %s (%s, 19쪽 경과조치 %s 행%s)" % (
                    base.get("text") or _span_text(base["span"]), base["how"], ", ".join(_span_text(r["span"]) for r in cover), "의 두 칸을 프로그램이 더한 값" if cover[0].get("sum") else "")
            else:
                row.update({"결과": "비교하지 않음", "이유": "교육과정 적용연도 %s의 이 요건 기준값을 자료(19쪽 경과조치)가 주지 않음 — "
                            "%d 교육과정 기준은 이 학생의 적용 기준이 아니므로 비교하지 않음" % (base.get("text") or _span_text(base["span"]), year)})
        else:
            row.update({"결과": "비교하지 않음", "이유": "이 학생의 교육과정 적용연도를 확인하지 못해 기준값을 정할 수 없음 — "
                        "%d 교육과정 기준이 이 학생에게 적용되는지 확인하지 않음" % year})
        if standard is not None:
            gap = max(Decimal(0), Decimal(standard) - Decimal(obs["amount"]))
            row.update({"기준 학점": standard, "기준 조건": attrs.get("op"), "기준 교육과정": where})
            if printed:
                row["기준 원문 표기"] = printed
            row.update({"결과": "충족" if not gap else "부족", "부족 학점": format(gap.normalize(), "f")})
            over = Decimal(obs["amount"]) - Decimal(standard)   # [cons_20261204h15 S] 기준을 넘은 만큼(HOLDOUT15:D16:1 '세 칸 차이')
            if over > 0:
                row["기준보다 많은 학점"] = format(over.normalize(), "f")
            row["출처"] = sources(origin)
        rows.append(row)
    if base["kind"] == "current":
        rows += sum_rows(graph, observations)   # [cons_20261202h2 ③ T3]
    return rows


def sum_rows(graph, observations):
    """[cons_20261202h2 ③ T3] 학생이 말한 요건들이 그래프 '합계' 관계(여러 단계)로 한 상위 요건의 구성 전부이면 그 합과 상위 요건 기준을 비교한 행.
    상위 요건을 학생이 직접 말했으면 만들지 않는다. 구성 가운데 하나라도 말하지 않았으면 만들지 않는다(빠진 몫을 짐작하지 않음).
    HOLDOUT10:L190·L287(교양·전공·졸업잔여 → 졸업학점 130)은 그래프 c4에 그 '합계' 관계가 없어 이 규칙으로는 행이 생기지 않는다(그래프 쪽 일)."""
    from .expand import sources
    nodes = requirements(graph)
    said = {o["requirement"]: Decimal(o["amount"]) for o in observations if o.get("requirement") in nodes}

    def cover(r, seen):
        parts = [p for p in graph.sources(r, SUMS) if p in nodes]
        if not parts or r in seen:
            return None
        got = []
        for p in parts:
            if p in said:
                got.append(p)
                continue
            sub = cover(p, seen | {r})
            if sub is None:
                return None
            got += sub
        return got

    def leaves(r, seen):
        parts = [p for p in graph.sources(r, SUMS) if p in nodes and r not in seen]
        return set().union(*[leaves(p, seen | {r}) for p in parts]) if parts else {r}

    rows = []
    for rid, node in nodes.items():
        if rid in said:
            continue
        used = cover(rid, frozenset())
        if not used:   # [12-25 F251] '전필 15, 전선 30 들었어. 전공 몇 학점 더?' — 전공선택 57이 최소전공 24와 심화전공 33을 함께 덮는 꼴
            whole = leaves(rid, frozenset())
            part = [p for p in said if leaves(p, frozenset()) <= whole]
            used = part if len(whole) > 1 and sum(len(leaves(p, frozenset())) for p in part) == len(whole) == len(set().union(*[leaves(p, frozenset()) for p in part])) else None
        if not used or len(used) < 2 or len(set(used)) != len(used):
            continue
        total = sum(said[p] for p in used)
        gap = max(Decimal(0), Decimal(node["attrs"]["value"]) - total)
        rows.append({"확정한 것": SUM_COMPARED, "요건": label(node), "합한 요건": [label(nodes[p]) for p in used],
                     "학생이 말한 학점의 합": format(total.normalize(), "f"), "기준 학점": node["attrs"]["value"], "기준 조건": node["attrs"].get("op"),
                     "기준 교육과정": "%d 교육과정" % graph.curriculum["연도"], "결과": "충족" if not gap else "부족",
                     "부족 학점": format(gap.normalize(), "f"), "출처": sources(node)})
    return rows


def input_checks(graph, invalid):
    """과목 학점이 모두 정수인 교육과정에서 소수 학점을 말한 입력 — 확정값 행(문장이 아님)."""
    return [{"확정한 것": INPUT_CHECK, "요건": label(graph.nodes[row["requirement"]]), "학생이 말한 학점": row["amount"],
             "학생 원문": row["quote"], "결과": "다시 확인 필요",
             "이유": "이 교육과정에 실린 과목의 이수학점은 모두 정수(프로그램이 과목 표에서 확인)"} for row in invalid]


def attach(note, rows, checks, instruction, keep_resolved=False):
    """작성 입력에 비교 행을 확정값으로 넣는다. 고르기의 질문 풀이는 학생이 말하지 않은 학점의 근거가 아니므로 뺀다(h판 비교 경로와 같음).
    '처리'(instruction)는 질문 바로 뒤에 둔다(writer.note의 칸 차례와 같음). 개인 판정 안내의 처리 줄은 이것으로 바뀐다."""
    rest = {k: v for k, v in note.items() if k not in ("질문", "질문 풀이", "처리")}
    out = {"질문": note["질문"], **({"질문 풀이": note["질문 풀이"]} if keep_resolved and note.get("질문 풀이") else {}), "처리": instruction, **rest}   # [12-24 P149] 이어 묻는 질문은 풀이가 없으면 앞 조건을 알 길이 없음
    out.setdefault("프로그램이 확정한 값", [])
    out["프로그램이 확정한 값"] = list(out["프로그램이 확정한 값"]) + list(rows) + list(checks)
    return out
