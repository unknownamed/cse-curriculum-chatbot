"""원문 PDF의 칸을 그대로 옮긴 그래프(칸 값과 쪽·위치). 근거 화면이 원문 자리를 보여 줄 때 쓴다.

등록된 PDF 칸을 정해진 규칙으로 옮긴 값만 들어간다. 학생의 말을 해석하거나 이름만 보고 요건을 만들지 않는다.
여기에 없다는 것은 아직 옮기지 않았다는 뜻이지, 그런 규정이 없다는 뜻이 아니다.
"""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
import sqlite3


def canonical(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value: object) -> str:
    from .frozen_snapshot import cached_digest

    cached = cached_digest(value, canonical)
    if cached is not None:
        return cached
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def select_source_text(raw: str, selection: dict):
    """Literal, unique source selections; never parse a user's question."""
    if (
        not isinstance(selection, dict)
        or set(selection) not in ({"quote"}, {"quote", "value_quote"}, {"quote", "value_quotes"})
        or not isinstance(selection.get("quote"), str)
        or not selection["quote"].strip()
    ):
        raise ValueError("Invalid literal source selection")
    compact = "".join(raw.split())
    quote = "".join(selection["quote"].split())
    if compact.count(quote) != 1:
        raise ValueError("Source quotation is missing or not unique in its region")
    actual_quote = re.search(r"\s*".join(map(re.escape, quote)), raw)
    if actual_quote is None:
        raise ValueError("Source quotation cannot be located in the actual text")
    values = selection.get("value_quotes", [selection.get("value_quote", selection["quote"])])
    if not isinstance(values, list) or not values or not all(isinstance(v, str) and v.strip() for v in values):
        raise ValueError("Source value quotations must be nonempty literal strings")
    normalized = []
    for value in values:
        key = "".join(value.split())
        if quote.count(key) != 1:
            raise ValueError("Selected value is missing or ambiguous inside the source quotation")
        if key.isdigit() and not re.search(
            r"(?<!\d)" + r"\s*".join(map(re.escape, key)) + r"(?!\d)", actual_quote.group()
        ):
            raise ValueError("Cannot extract part of a longer source number")
        normalized.append(key)
    if len(set(normalized)) != len(normalized):
        raise ValueError("Duplicate source value selections")
    return values if "value_quotes" in selection else values[0]


def project_source_text(raw: str, selection: dict, prop: dict):
    if prop["transform"] == "ENUM_MAP":
        raise ValueError("Text symbol semantics require the verified legend path")
    selected = select_source_text(raw, selection)
    if isinstance(selected, list):
        return [project_cell(v, prop["transform"], prop.get("mapping")) for v in selected]
    return project_cell(selected, prop["transform"], prop.get("mapping"))


def source_text_name(raw: str, definition: dict) -> str:
    """Disambiguate a repeated literal label with its registered surrounding quote."""
    name = definition["name_quote"]
    selected = select_source_text(raw, definition.get("name_selection", {"quote": name}))
    if not isinstance(selected, str) or "".join(selected.split()) != "".join(name.split()):
        raise ValueError("Selected text subject name differs from its registered literal label")
    return name


def source_text_regions(definition: dict) -> list[dict]:
    if not isinstance(definition.get("context_region"), dict):
        raise ValueError("Text subject has no registered primary region")
    regions = [definition["context_region"], *definition.get("property_regions", [])]
    if len({r["context_id"] for r in regions}) != len(regions):
        raise ValueError("Duplicate owned text region identity")
    return regions


def source_text_property(definition: dict, property_id: str):
    if property_id not in definition.get("property_selections", {}):
        raise ValueError("Text property has no registered source selector")
    entry = definition["property_selections"][property_id]
    primary = definition["context_region"]["context_id"]
    if isinstance(entry, dict) and "source_context_id" in entry:
        if set(entry) != {"source_context_id", "selection"}:
            raise ValueError("A regional source selector cannot include extra fields")
        context_id, selection = entry["source_context_id"], entry["selection"]
    else:
        context_id, selection = primary, entry
    if context_id not in {r["context_id"] for r in source_text_regions(definition)}:
        raise ValueError("Property selector escapes its owned registered regions")
    return context_id, selection


def source_text_auxiliary_refs(definition: dict, source_context_id: str) -> list[str]:
    refs = list(definition.get("source_context_refs", []))
    primary = definition["context_region"]["context_id"]
    if source_context_id != primary:
        refs.append(primary)
    binding = definition.get("layout_binding", {})
    refs.extend(binding[key] for key in sorted(binding) if binding[key] != source_context_id)
    return list(dict.fromkeys(refs))


def validate_text_regions(definition: dict, contexts: dict) -> None:
    regions = source_text_regions(definition)
    for region in regions:
        context = contexts.get(region["context_id"])
        if (
            not context
            or context["kind"] != "TEXT_REGION"
            or context["pdf_page"] != region["pdf_page"]
            or context["bbox"] != region["bbox"]
            or context.get("source_grid_cell") != region.get("source_grid_cell")
            or "".join(context["raw_text"].split()) != "".join(region["expected_text"].split())
        ):
            raise ValueError("Text region differs from its registered definition")
    binding = definition.get("layout_binding")
    if binding is None:
        return
    allowed = {"row_context_id", "column_context_id", "row_group_context_id"}
    if (
        not isinstance(binding, dict)
        or not binding
        or not set(binding).issubset(allowed)
        or not set(binding).intersection({"row_context_id", "column_context_id"})
        or "row_group_context_id" in binding
        and "row_context_id" not in binding
    ):
        raise ValueError("Unsupported spatial source binding")
    owned = {region["context_id"] for region in regions}
    if any(ref not in owned or not contexts[ref].get("source_grid_cell") for ref in binding.values()):
        raise ValueError("Spatial axes need owned physical source grid cells")
    primary = contexts[definition["context_region"]["context_id"]]
    axes = [contexts[ref] for ref in binding.values()]
    if any(axis["pdf_page"] != primary["pdf_page"] for axis in axes):
        raise ValueError("Spatial source axes must be on the subject page")
    course = primary["bbox"]
    eps = 1e-4
    if "row_context_id" in binding:
        row = contexts[binding["row_context_id"]]["bbox"]
        if course[1] < row[1] - eps or course[3] > row[3] + eps or row[2] > course[0] + eps:
            raise ValueError("Subject region lies outside its source row/column intersection")
    if "column_context_id" in binding:
        column = contexts[binding["column_context_id"]]["bbox"]
        if course[0] < column[0] - eps or course[2] > column[2] + eps or column[3] > course[1] + eps:
            raise ValueError("Subject region lies outside its source row/column intersection")
    if "row_group_context_id" in binding:
        group = contexts[binding["row_group_context_id"]]["bbox"]
        if group[1] > row[1] + eps or group[3] < row[3] - eps or group[2] > row[0] + eps:
            raise ValueError("Source row does not belong to its declared row group")


def assertion_concept_target(snapshot: dict, assertion: dict):
    prop = next(p for p in snapshot["properties"] if p["property_id"] == assertion["property_id"])
    if not prop.get("target_concept_by_value"):
        return prop.get("target_concept_id")
    value = assertion["value"]
    matches = [
        c["concept_id"]
        for c in snapshot.get("concepts", [])
        if isinstance(value, str) and "".join(c["label"].split()) == "".join(value.split())
    ]
    if len(matches) != 1 or assertion["status"] != "SOURCE_VERIFIED":
        raise ValueError("Literal property value has no unique verified source concept")
    return matches[0]


def project_cell(raw: str | None, transform: str, mapping: dict | None = None) -> object:
    """Small source transformations; their parameters live in projection data."""
    if raw is not None and not isinstance(raw, str):
        raise ValueError("Source cell must be text or empty")
    if transform not in {
        "JOIN_LINES",
        "FIRST_LINE",
        "COMPACT_TEXT",
        "UNSIGNED_INTEGER",
        "INTEGER_OR_LITERAL",
        "PARENTHESIZED_PAIR",
        "SLASH_LABELS",
        "HOURS_OR_WEEKS",
        "ENUM_MAP",
    }:
        raise ValueError("Unsupported source transformation")
    if transform == "ENUM_MAP":
        if not isinstance(mapping, dict) or not mapping or not all(isinstance(k, str) for k in mapping):
            raise ValueError("Explicit source symbol mapping is required")
        if raw is None:
            raise ValueError("Missing physical source cell cannot be mapped as a blank symbol")
        key = "".join(raw.split())
        if key not in mapping:
            raise ValueError("Unknown source symbol cannot be inferred")
        return deepcopy(mapping[key])
    if raw is None or not raw.strip():
        return None
    if transform == "JOIN_LINES":
        return " ".join(raw.split())
    if transform == "FIRST_LINE":
        return next(line.strip() for line in raw.splitlines() if line.strip())
    compact = "".join(raw.split())
    if transform == "COMPACT_TEXT":
        return compact
    if transform == "INTEGER_OR_LITERAL":
        return int(compact) if re.fullmatch(r"\d+", compact) else compact
    if transform == "PARENTHESIZED_PAIR":
        match = re.fullmatch(r"(\d+)\((\d+)\)", compact)
        if not match:
            raise ValueError("Source cell is not an explicit parenthesized numeric pair")
        return {"first": int(match[1]), "parenthesized": int(match[2])}
    if transform == "UNSIGNED_INTEGER":
        if not re.fullmatch(r"\d+", compact):
            raise ValueError("Source cell is not an unsigned integer")
        return int(compact)
    if transform == "SLASH_LABELS":
        values = compact.split("/")
        if not all(values):
            raise ValueError("Empty competency label")
        return values
    match = re.fullmatch(r"(\d+)(주)?", compact)
    if not match:
        raise ValueError("Unsupported load cell; no unit inference or conversion")
    return {"amount": int(match[1]), "unit": "WEEK" if match[2] else "HOUR"}


def physical_cell(table, row: int, column: int):
    """Resolve only the physical PDF cell covering this logical grid position."""
    if table.rows[row].cells[column] is not None:
        return row, column, table.rows[row].cells[column]
    starts_x = sorted({box[0] for box in table.cells})
    starts_y = sorted({box[1] for box in table.cells})
    ends_x = starts_x[1:] + [max(box[2] for box in table.cells)]
    ends_y = starts_y[1:] + [max(box[3] for box in table.cells)]
    x, y = (starts_x[column] + ends_x[column]) / 2, (starts_y[row] + ends_y[row]) / 2
    boxes = [box for box in table.cells if box[0] <= x < box[2] and box[1] <= y < box[3]]
    if len(boxes) != 1:
        raise ValueError("Missing cell has no unique geometric source span")
    anchors = [
        (r, c) for r, source_row in enumerate(table.rows) for c, box in enumerate(source_row.cells) if box == boxes[0]
    ]
    if len(anchors) != 1:
        raise ValueError("Merged cell has no unique physical anchor")
    return *anchors[0], boxes[0]


def source_path(table, rows, row, columns):
    evidence, labels = [], []
    for column in columns:
        r, c, box = physical_cell(table, row, column)
        raw = rows[r][c]
        evidence.append(
            {
                "column_index": column,
                "anchor_row_index": r,
                "anchor_column_index": c,
                "raw_text": raw,
                "bbox": list(box),
            }
        )
        if raw and raw.strip():
            label = " ".join(raw.split())
            if not labels or "".join(label.split()) != "".join(labels[-1].split()):
                labels.append(label)
    return " / ".join(labels), evidence


def validate_snapshot(snapshot: dict) -> None:
    if snapshot.get("schema_version") != 1:
        raise ValueError("Unknown source graph schema")
    for name in ("corpus_id", "document_id"):
        if not isinstance(snapshot.get(name), str) or not snapshot[name]:
            raise ValueError("Missing source identity")
    document = snapshot["document"]
    if (
        type(document.get("pages")) is not int
        or document["pages"] < 1
        or not re.fullmatch(r"[0-9a-f]{64}", document.get("sha256", ""))
    ):
        raise ValueError("Invalid source document pin")
    properties = snapshot["properties"]
    if not properties or len({p["property_id"] for p in properties}) != len(properties):
        raise ValueError("Duplicate or missing property definitions")
    by_property = {p["property_id"]: p for p in properties}
    for prop in properties:
        if "layout_axis" in prop and prop["layout_axis"] not in {
            "row_context_id",
            "column_context_id",
            "row_group_context_id",
        }:
            raise ValueError("Unsupported property source-axis contract")
        if (
            "target_concept_by_value" in prop
            and prop["target_concept_by_value"] is not True
            or prop.get("target_concept_by_value")
            and prop.get("target_concept_id")
        ):
            raise ValueError("Ambiguous source concept targeting contract")
        if prop["transform"] == "ENUM_MAP":
            project_cell(next(iter(prop.get("mapping", {"": None}))), prop["transform"], prop.get("mapping"))
        else:
            project_cell(None, prop["transform"])
        if not prop.get("label") or not prop.get("description"):
            raise ValueError("A property needs source semantics")
    subjects = {s["subject_id"] for s in snapshot["subjects"]}
    by_subject = {s["subject_id"]: s for s in snapshot["subjects"]}
    if len(subjects) != len(snapshot["subjects"]):
        raise ValueError("Duplicate source subject")
    cells = {c["cell_id"]: c for c in snapshot["cells"]}
    if len(cells) != len(snapshot["cells"]):
        raise ValueError("Duplicate source cell")
    for cell in cells.values():
        if (
            cell["document_id"] != snapshot["document_id"]
            or cell["document_sha256"] != document["sha256"]
            or type(cell["pdf_page"]) is not int
            or not 1 <= cell["pdf_page"] <= document["pages"]
        ):
            raise ValueError("Source cell escapes the pinned document")
        box = cell.get("bbox")
        if (
            not isinstance(box, list)
            or len(box) != 4
            or not all(type(n) in (int, float) for n in box)
            or box[0] >= box[2]
            or box[1] >= box[3]
        ):
            raise ValueError("Source cell needs an exact PDF bounding box")
        if any(
            type(cell.get(key)) is not int or cell[key] < 0
            for key in ("table_index", "row_index", "column_index", "subject_column")
        ):
            raise ValueError("Invalid table coordinates")
    seen = set()
    contexts = {c["context_id"]: c for c in snapshot.get("source_contexts", [])}
    concepts = {c["concept_id"]: c for c in snapshot.get("concepts", [])}
    if len(contexts) != len(snapshot.get("source_contexts", [])) or len(concepts) != len(snapshot.get("concepts", [])):
        raise ValueError("Duplicate context or concept identity")
    for context in contexts.values():
        if (
            context["document_id"] != snapshot["document_id"]
            or context["document_sha256"] != document["sha256"]
            or type(context["pdf_page"]) is not int
            or not 1 <= context["pdf_page"] <= document["pages"]
            or context["kind"] not in {"TEXT_REGION", "TABLE_CELL"}
        ):
            raise ValueError("Context evidence escapes the pinned source")
    for concept in concepts.values():
        if not concept.get("source_context_refs") or not set(concept["source_context_refs"]).issubset(contexts):
            raise ValueError("Concept has no actual source header evidence")
    for subject in by_subject.values():
        if subject.get("concept_id"):
            concept = concepts.get(subject["concept_id"])
            if not concept or "".join(subject["name_raw"].split()) != "".join(concept["label"].split()):
                raise ValueError("Subject concept identity differs from its source label")
    for assertion in snapshot["assertions"]:
        key = (assertion["subject_id"], assertion["property_id"])
        if key in seen or key[0] not in subjects or key[1] not in by_property:
            raise ValueError("Duplicate or unregistered property assertion")
        seen.add(key)
        if "source_context_id" in assertion:
            subject = by_subject[key[0]]
            context = contexts.get(assertion["source_context_id"])
            definition = snapshot.get("text_projections", {}).get(subject.get("projection_id"), {})
            registered_context, selection = source_text_property(definition, key[1])
            if (
                "cell_id" in assertion
                or not context
                or registered_context != assertion["source_context_id"]
                or selection != assertion.get("selection")
                or subject.get("source_context_id") != definition["context_region"]["context_id"]
            ):
                raise ValueError("Text assertion escapes its registered subject/context")
            axis = by_property[key[1]].get("layout_axis")
            if axis and registered_context != definition.get("layout_binding", {}).get(axis):
                raise ValueError("Text property source differs from its registered layout axis")
            expected = project_source_text(context["raw_text"], assertion["selection"], by_property[key[1]])
            if canonical(expected) != canonical(assertion["value"]) or assertion["status"] != "SOURCE_VERIFIED":
                raise ValueError("Text assertion does not reproduce its selected source value")
            if assertion.get("context_refs", []) != source_text_auxiliary_refs(
                definition, registered_context
            ) or not set(assertion.get("context_refs", [])).issubset(contexts):
                raise ValueError("Text assertion auxiliary context is missing")
            if by_property[key[1]].get("target_concept_by_value"):
                assertion_concept_target(snapshot, assertion)
            continue
        cell = cells.get(assertion["cell_id"])
        if not cell or cell["subject_id"] != key[0] or cell["property_id"] != key[1]:
            raise ValueError("Source assertion is linked to a different cell")
        subject = by_subject[key[0]]
        if any(cell[k] != subject[k] for k in ("pdf_page", "table_index", "row_index", "subject_column")) or cell.get(
            "source_subject_raw", cell["subject_id"]
        ) != subject.get("source_subject_raw", subject["subject_id"]):
            raise ValueError("Source property is linked to a different subject row")
        projection = snapshot.get("source_projections", {}).get(cell.get("projection_id"))
        if snapshot.get("source_projections") and not projection:
            raise ValueError("Source cell has no registered projection")
        column = projection["property_columns"].get(key[1]) if projection else by_property[key[1]]["column_index"]
        if cell["column_index"] != column or cell["column_label"] != by_property[key[1]]["label"]:
            raise ValueError("Source cell differs from the property column contract")
        prop = by_property[key[1]]
        if prop.get("layout_axis"):
            raise ValueError("Spatial-axis property requires regional source evidence")
        refs = assertion.get("context_refs", [])
        if not set(refs).issubset(contexts):
            raise ValueError("Assertion context evidence is missing")
        if prop["transform"] == "ENUM_MAP" and (
            not refs or not any(contexts[r]["kind"] == "TEXT_REGION" for r in refs)
        ):
            raise ValueError("Symbol semantics require explicit legend evidence")
        if prop["transform"] == "ENUM_MAP":
            for symbol, value in prop["mapping"].items():
                source_label = prop.get("mapping_source_labels", {}).get(symbol, symbol)
                if (
                    not isinstance(value, str)
                    or not source_label
                    or not any(
                        "".join((source_label + ":" + value).split()) in "".join(contexts[r]["raw_text"].split())
                        for r in refs
                        if contexts[r]["kind"] == "TEXT_REGION"
                    )
                ):
                    raise ValueError("Symbol mapping does not reproduce the actual legend pair")
        target = prop.get("target_concept_id")
        if target and (
            target not in concepts
            or "".join(concepts[target]["label"].split()) != "".join(prop["target_label"].split())
        ):
            raise ValueError("Relation target concept differs from source semantics")
        if target and not any(
            contexts[r]["kind"] == "TABLE_CELL"
            and all(contexts[r].get(k) == cell[k] for k in ("pdf_page", "table_index", "column_index"))
            and "".join(contexts[r]["raw_text"].split()) == "".join(prop["target_label"].split())
            for r in concepts[target]["source_context_refs"]
        ):
            raise ValueError("Relation target is not the actual source column header")
        expected = project_cell(cell["raw_text"], prop["transform"], prop.get("mapping"))
        if canonical(assertion["value"]) != canonical(expected) or assertion["status"] != (
            "SOURCE_FIELD_EMPTY" if expected is None else "SOURCE_VERIFIED"
        ):
            raise ValueError("Property value does not reproduce the source cell")
        if prop.get("target_concept_by_value"):
            assertion_concept_target(snapshot, assertion)
    if snapshot.get("coverage", {}).get("complete") is not False:
        raise ValueError("Cell projections alone cannot certify complete document ingestion")
    from .source_scope import definitions as scope_definitions

    scope_definitions(snapshot)


def verify_document_cells(pdf_path: Path, snapshot: dict) -> None:
    """Check raw cells and their subjects against the actual pinned PDF."""
    import pdfplumber

    if hashlib.sha256(pdf_path.read_bytes()).hexdigest() != snapshot["document"]["sha256"]:
        raise ValueError("Source PDF differs from the pinned document")
    with pdfplumber.open(pdf_path) as pdf:
        if len(pdf.pages) != snapshot["document"]["pages"]:
            raise ValueError("Source PDF page count differs")
        cache = {}
        extracted = {}

        def source_table(page, index):
            if page not in cache:
                cache[page] = pdf.pages[page - 1].find_tables()
            key = (page, index)
            table = cache[page][index]
            if key not in extracted:
                extracted[key] = table.extract()
            return table, extracted[key]

        checked_headers = set()
        for context in snapshot.get("source_contexts", []):
            if context["kind"] == "TEXT_REGION":
                actual = pdf.pages[context["pdf_page"] - 1].crop(context["bbox"]).extract_text() or ""
                if context.get("source_grid_cell"):
                    grid = context["source_grid_cell"]
                    if not isinstance(grid, dict) or set(grid) != {"table_index", "row", "column"}:
                        raise ValueError("Invalid physical source grid locator")
                    if any(type(value) is not int or value < 0 for value in grid.values()):
                        raise ValueError("Physical source grid coordinates must be nonnegative integers")
                    table, _ = source_table(context["pdf_page"], grid["table_index"])
                    if grid["row"] >= len(table.rows) or grid["column"] >= len(table.rows[0].cells):
                        raise ValueError("Physical source grid coordinates escape the table")
                    _, _, box = physical_cell(table, grid["row"], grid["column"])
                    if list(box) != context["bbox"]:
                        raise ValueError("Source region differs from the actual physical grid cell")
            else:
                table, rows = source_table(context["pdf_page"], context["table_index"])
                r, c = context["row_index"], context["column_index"]
                box = table.rows[r].cells[c]
                if box is None or list(box) != context["bbox"]:
                    raise ValueError("Context header source box differs")
                actual = rows[r][c]
            if "".join((actual or "").split()) != "".join(context["raw_text"].split()):
                raise ValueError("Context legend or header differs from actual PDF")
        for concept in snapshot.get("concepts", []):
            contexts = {c["context_id"]: c for c in snapshot["source_contexts"]}
            if any(
                "".join(contexts[r]["raw_text"].split()) != "".join(concept["label"].split())
                for r in concept["source_context_refs"]
            ):
                raise ValueError("Concept label differs from its source headers")
        for cell in snapshot["cells"]:
            projection = snapshot.get("source_projections", {}).get(cell.get("projection_id"))
            if not projection:
                continue
            page, index = cell["pdf_page"], cell["table_index"]
            key = (cell["projection_id"], page, index)
            if key in checked_headers:
                continue
            checked_headers.add(key)
            config = projection["tables"]
            _, rows = source_table(page, index)
            if (
                page not in config["pages"]
                or len(rows[0]) != config["column_count"]
                or rows[0][config["subject_column"]] != config["subject_header"]
            ):
                raise ValueError("Source table differs from its registered projection")
            for check in config["header_checks"]:
                if "".join((rows[check["row"]][check["column"]] or "").split()) != check["text"]:
                    raise ValueError("Source header differs from projection semantics")
        for subject in snapshot["subjects"]:
            page = subject["pdf_page"]
            if type(page) is not int or not 1 <= page <= snapshot["document"]["pages"]:
                raise ValueError("Subject escapes the pinned document")
            if subject.get("source_context_id"):
                context = next(
                    (c for c in snapshot.get("source_contexts", []) if c["context_id"] == subject["source_context_id"]),
                    None,
                )
                definition = snapshot.get("text_projections", {}).get(subject["projection_id"], {})
                if (
                    not context
                    or page != context["pdf_page"]
                    or subject["name_raw"] != definition.get("name_quote")
                    or subject["source_context_id"] != definition["context_region"]["context_id"]
                    or subject.get("layout_binding") != definition.get("layout_binding")
                    or subject.get("source_aliases", []) != definition.get("source_aliases", [])
                ):
                    raise ValueError("Text subject identity/context is invalid")
                validate_text_regions(definition, {c["context_id"]: c for c in snapshot["source_contexts"]})
                source_text_name(context["raw_text"], definition)
                for alias in subject.get("source_aliases", []):
                    if (
                        not isinstance(alias, str)
                        or not alias.strip()
                        or "".join(alias.split()) not in "".join(context["raw_text"].split())
                    ):
                        raise ValueError("Text subject alias is not a literal source expression")
                if subject.get("display_label") != project_cell(subject["name_raw"], "JOIN_LINES"):
                    raise ValueError("Text subject label is not a literal source label")
                continue
            table, rows = source_table(page, subject["table_index"])
            r, c = subject["row_index"], subject["name_column"]
            if (
                rows[r][c] != subject["name_raw"]
                or list(table.rows[r].cells[c]) != subject["name_bbox"]
                or rows[r][subject["subject_column"]] != subject.get("source_subject_raw", subject["subject_id"])
            ):
                raise ValueError("Saved subject name differs from the actual PDF table")
            if subject.get("source_path_columns"):
                label, path_evidence = source_path(table, rows, r, subject["source_path_columns"])
                if subject.get("display_label") != label or subject.get("source_path_evidence") != path_evidence:
                    raise ValueError("Subject path label differs from actual source cells")
            elif "display_label" in subject and subject["display_label"] != project_cell(
                subject["name_raw"], subject.get("display_label_transform", "JOIN_LINES")
            ):
                raise ValueError("Subject display label is not a source projection")
        for cell in snapshot["cells"]:
            page = cell["pdf_page"]
            table, rows = source_table(page, cell["table_index"])
            r, c = cell["row_index"], cell["column_index"]
            anchor = cell.get("anchor_row_index", r)
            anchor_column = cell.get("anchor_column_index", c)
            if (
                type(anchor) is not int
                or not 0 <= anchor <= r
                or type(anchor_column) is not int
                or not 0 <= anchor_column <= c
            ):
                raise ValueError("Invalid merged source anchor")
            physical_row, physical_column, box = physical_cell(table, r, c)
            if (anchor, anchor_column) != (physical_row, physical_column) or (
                (anchor != r or anchor_column != c) and cell.get("shared_source_cell") is not True
            ):
                raise ValueError("Saved merged anchor does not geometrically match the actual source cell")
            if (
                rows[anchor][anchor_column] != cell["raw_text"]
                or list(box) != cell["bbox"]
                or rows[r][cell["subject_column"]] != cell.get("source_subject_raw", cell["subject_id"])
            ):
                raise ValueError("Saved cell or subject differs from the actual PDF table")


class SourceGraph:
    """An immutable graph revision with checked HAS_PROPERTY/SUPPORTED_BY links."""

    def __init__(self, path: Path, snapshot: dict, source_pdf: Path):
        validate_snapshot(snapshot)
        verify_document_cells(source_pdf, snapshot)
        self.snapshot = deepcopy(snapshot)
        self.snapshot_id = digest(snapshot)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        try:
            self._initialize()
        except Exception:
            self.db.close()
            raise

    def _expected(self) -> tuple[list[tuple], list[tuple]]:
        s = self.snapshot
        nodes = [(s["document_id"], "SourceDocument", canonical(s["document"]))]
        nodes += [("SUBJECT:" + item["subject_id"], "SourceSubject", canonical(item)) for item in s["subjects"]]
        nodes += [
            ("PROPERTY:" + item["property_id"], "PropertyDefinition", canonical(item)) for item in s["properties"]
        ]
        nodes += [(item["cell_id"], "SourceCell", canonical(item)) for item in s["cells"]]
        nodes += [
            ("CONTEXT:" + item["context_id"], "SourceContext", canonical(item)) for item in s.get("source_contexts", [])
        ]
        nodes += [("CONCEPT:" + item["concept_id"], "SourceConcept", canonical(item)) for item in s.get("concepts", [])]
        edges = [
            ("CONTEXT:" + c["context_id"] + ":DOCUMENT", "IN_DOCUMENT", "CONTEXT:" + c["context_id"], s["document_id"])
            for c in s.get("source_contexts", [])
        ]
        for concept in s.get("concepts", []):
            edges += [
                (
                    "CONCEPT:" + concept["concept_id"] + ":SOURCE:" + ref,
                    "SUPPORTED_BY_CONTEXT",
                    "CONCEPT:" + concept["concept_id"],
                    "CONTEXT:" + ref,
                )
                for ref in concept["source_context_refs"]
            ]
        edges += [
            (
                "SUBJECT:" + subject["subject_id"] + ":CONCEPT",
                "REPRESENTS_CONCEPT",
                "SUBJECT:" + subject["subject_id"],
                "CONCEPT:" + subject["concept_id"],
            )
            for subject in s["subjects"]
            if subject.get("concept_id")
        ]
        properties = {p["property_id"]: p for p in s["properties"]}
        for i, assertion in enumerate(s["assertions"]):
            aid = "ASSERTION:" + str(i)
            nodes.append((aid, "PropertyAssertion", canonical(assertion)))
            source_node = (
                "CONTEXT:" + assertion["source_context_id"]
                if "source_context_id" in assertion
                else assertion["cell_id"]
            )
            edges += [
                (aid + ":SUBJECT", "HAS_PROPERTY", "SUBJECT:" + assertion["subject_id"], aid),
                (aid + ":PROPERTY", "OF_PROPERTY", aid, "PROPERTY:" + assertion["property_id"]),
                (aid + ":SOURCE", "SUPPORTED_BY", aid, source_node),
            ]
            edges += [
                (aid + ":CONTEXT:" + ref, "SUPPORTED_BY_CONTEXT", aid, "CONTEXT:" + ref)
                for ref in assertion.get("context_refs", [])
            ]
            target = assertion_concept_target(s, assertion)
            if target:
                edges.append((aid + ":TARGET", "TARGETS_CONCEPT", aid, "CONCEPT:" + target))
        edges += [
            (cell["cell_id"] + ":DOCUMENT", "IN_DOCUMENT", cell["cell_id"], s["document_id"]) for cell in s["cells"]
        ]
        from .source_scope import expected_rows as scope_rows

        scope_nodes, scope_edges = scope_rows(s)
        nodes.extend(scope_nodes)
        edges.extend(scope_edges)
        return sorted(nodes), sorted(edges)

    def _initialize(self) -> None:
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS nodes(id TEXT PRIMARY KEY, kind TEXT NOT NULL, payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS edges(id TEXT PRIMARY KEY, kind TEXT NOT NULL,
                src TEXT NOT NULL REFERENCES nodes(id), dst TEXT NOT NULL REFERENCES nodes(id));
            CREATE INDEX IF NOT EXISTS edge_subject ON edges(src,kind);
        """)
        expected_nodes, expected_edges = self._expected()
        saved = self.db.execute("SELECT value FROM metadata WHERE key='snapshot_id'").fetchone()
        if saved:
            if saved[0] != self.snapshot_id:
                raise ValueError("Source graph snapshot collision; use a new path")
        else:
            # Existing partial databases are not silently overwritten or repaired.
            if (
                self.db.execute("SELECT COUNT(*) FROM nodes").fetchone()[0]
                or self.db.execute("SELECT COUNT(*) FROM edges").fetchone()[0]
            ):
                raise ValueError("Partial source graph cannot be silently repaired")
            with self.db:
                self.db.executemany("INSERT INTO nodes VALUES (?,?,?)", expected_nodes)
                self.db.executemany("INSERT INTO edges VALUES (?,?,?,?)", expected_edges)
                self.db.execute("INSERT INTO metadata VALUES ('snapshot_id',?)", (self.snapshot_id,))
        actual_nodes = [tuple(row) for row in self.db.execute("SELECT id,kind,payload FROM nodes ORDER BY id")]
        actual_edges = [tuple(row) for row in self.db.execute("SELECT id,kind,src,dst FROM edges ORDER BY id")]
        if actual_nodes != expected_nodes or actual_edges != expected_edges:
            raise ValueError("Source graph content differs from its immutable snapshot")
        if (
            self.db.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
            or self.db.execute("PRAGMA foreign_key_check").fetchall()
        ):
            raise ValueError("Invalid source graph database")
        # Serving connections cannot mutate the evidence after validation.
        self.db.execute("PRAGMA query_only=ON")

    def close(self) -> None:
        self.db.close()

    def query_reference_scopes(self, *, subject_id):
        from .source_scope import query_reference_scopes

        return query_reference_scopes(self, subject_id=subject_id)

    def select_reference_scopes(self, *, axis, year):
        from .source_scope import select_reference_scopes

        return select_reference_scopes(self, axis=axis, year=year)

    def match_property(self, *, corpus_id: str, property_id: str, value: object) -> list[dict]:
        """Exact data lookup. Duplicate codes return all source entries."""
        if corpus_id != self.snapshot["corpus_id"]:
            raise ValueError("Explicit source corpus does not match this graph")
        if property_id not in {p["property_id"] for p in self.snapshot["properties"]}:
            raise ValueError("Unregistered match property")
        rows = self.db.execute(
            """
            SELECT s.payload FROM nodes s
            JOIN edges e ON e.src=s.id AND e.kind='HAS_PROPERTY'
            JOIN nodes a ON a.id=e.dst AND a.kind='PropertyAssertion'
            JOIN edges p ON p.src=a.id AND p.kind='OF_PROPERTY'
            WHERE s.kind='SourceSubject' AND p.dst=?
              AND json_extract(a.payload,'$.status')='SOURCE_VERIFIED'
              AND json_extract(a.payload,'$.value') IS NOT NULL
            ORDER BY s.id
        """,
            ("PROPERTY:" + property_id,),
        ).fetchall()
        results = []
        for row in rows:
            subject = json.loads(row["payload"])
            item = self.query(corpus_id=corpus_id, subject_id=subject["subject_id"], property_ids=[property_id])[
                "items"
            ][0]
            if canonical(item["value"]) == canonical(value):
                results.append({"subject": subject, "match": item})
        return results

    def query(self, *, corpus_id: str, subject_id: str, property_ids: list[str]) -> dict:
        if corpus_id != self.snapshot["corpus_id"]:
            raise ValueError("Explicit source corpus does not match this graph")
        if (
            not isinstance(property_ids, list)
            or not property_ids
            or len(property_ids) > 100
            or not all(isinstance(p, str) for p in property_ids)
            or len(set(property_ids)) != len(property_ids)
        ):
            raise ValueError("Bounded unique property IDs are required")
        known = {p["property_id"] for p in self.snapshot["properties"]}
        subject = self.db.execute(
            "SELECT payload FROM nodes WHERE id=? AND kind='SourceSubject'", ("SUBJECT:" + subject_id,)
        ).fetchone()
        items = []
        for prop in property_ids:
            if prop not in known:
                items.append({"property_id": prop, "status": "UNSUPPORTED_PROPERTY"})
                continue
            if not subject:
                items.append({"property_id": prop, "status": "ENTITY_NOT_IN_CURRENT_INGESTION"})
                continue
            rows = self.db.execute(
                """
                SELECT a.id assertion_id, a.payload assertion, c.payload cell, e.id subject_edge,
                       p.id property_edge, sc.id source_edge, d.id document_edge
                FROM edges e JOIN nodes a ON a.id=e.dst AND a.kind='PropertyAssertion'
                JOIN edges p ON p.src=a.id AND p.kind='OF_PROPERTY'
                JOIN edges sc ON sc.src=a.id AND sc.kind='SUPPORTED_BY'
                JOIN nodes c ON c.id=sc.dst AND c.kind IN ('SourceCell','SourceContext')
                JOIN edges d ON d.src=c.id AND d.kind='IN_DOCUMENT'
                WHERE e.src=? AND e.kind='HAS_PROPERTY' AND p.dst=? AND d.dst=?
            """,
                ("SUBJECT:" + subject_id, "PROPERTY:" + prop, self.snapshot["document_id"]),
            ).fetchall()
            if not rows:
                items.append({"property_id": prop, "status": "INGESTION_NOT_VERIFIED"})
                continue
            if len(rows) != 1:
                raise ValueError("Ambiguous source assertion")
            row = rows[0]
            assertion, cell = json.loads(row["assertion"]), json.loads(row["cell"])
            if "source_context_id" in assertion:
                cell["selection"] = deepcopy(assertion["selection"])
                cell["column_label"] = next(p["label"] for p in self.snapshot["properties"] if p["property_id"] == prop)
            item = {
                "property_id": prop,
                "status": assertion["status"],
                "value": assertion["value"],
                "evidence": cell,
                "relationship_ids": [row[k] for k in ("subject_edge", "property_edge", "source_edge", "document_edge")],
            }
            extra = self.db.execute(
                """SELECT e.id,e.kind,n.id node_id,n.payload FROM edges e JOIN nodes n ON n.id=e.dst
                WHERE e.src=? AND e.kind IN ('SUPPORTED_BY_CONTEXT','TARGETS_CONCEPT') ORDER BY e.id""",
                (row["assertion_id"],),
            ).fetchall()
            for link in extra:
                item["relationship_ids"].append(link["id"])
                payload = json.loads(link["payload"])
                if link["kind"] == "TARGETS_CONCEPT":
                    item["relation_target"] = payload
                else:
                    item.setdefault("evidence_contexts", []).append(payload)
                    document_edge = self.db.execute(
                        "SELECT id FROM edges WHERE src=? AND kind='IN_DOCUMENT'", (link["node_id"],)
                    ).fetchone()
                    item["relationship_ids"].append(document_edge["id"])
            items.append(item)
        return {
            "corpus_id": corpus_id,
            "snapshot_id": self.snapshot_id,
            "subject_id": subject_id,
            "subject": json.loads(subject[0]) if subject else None,
            "items": items,
            "coverage": deepcopy(self.snapshot["coverage"]),
        }

    def sum_quantities(self, *, corpus_id: str, subject_ids: list[str], property_id: str, unit: str) -> dict:
        """Explicit unit selection; periods cannot be added to hours implicitly."""
        if (
            not isinstance(subject_ids, list)
            or not subject_ids
            or len(subject_ids) > 1000
            or not all(isinstance(s, str) for s in subject_ids)
            or len(set(subject_ids)) != len(subject_ids)
            or unit not in {"HOUR", "WEEK"}
        ):
            raise ValueError("Bounded unique subjects and an explicit supported unit are required")
        prop = next((p for p in self.snapshot["properties"] if p["property_id"] == property_id), None)
        if not prop or prop["transform"] != "HOURS_OR_WEEKS":
            raise ValueError("SUM requires a registered quantity property")
        included, excluded, missing = [], [], []
        for subject in subject_ids:
            item = self.query(corpus_id=corpus_id, subject_id=subject, property_ids=[property_id])["items"][0]
            entry = {"subject_id": subject, **item}
            if item["status"] != "SOURCE_VERIFIED":
                missing.append(entry)
            elif item["value"]["unit"] != unit:
                excluded.append(entry)
            else:
                included.append(entry)
        total = sum(item["value"]["amount"] for item in included)
        return {
            "corpus_id": corpus_id,
            "snapshot_id": self.snapshot_id,
            "operation": "SUM",
            "property_id": property_id,
            "unit": unit,
            "status": "INCOMPLETE_SOURCE" if missing else "SOURCE_DERIVED",
            "value": None if missing else total,
            "known_sum": total,
            "included": included,
            "excluded_different_unit": excluded,
            "missing": missing,
            "printed_document_total_used": False,
            "user_confirmation_used_as_source_value": False,
        }
