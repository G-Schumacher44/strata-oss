"""The `strata check` gate over a resolved IR graph: integrity always, findings on request."""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from strata_lookml.errors import InvalidInput
from strata_lookml.ir.types import IRGraph, explore_key
from strata_lookml.l1.coverage import coverage_notes, finding_gaps, fully_checked
from strata_lookml.safe_paths import check_write_destination
from strata_lookml.synthesis.slices import build_explore_slice
from strata_lookml.synthesis.verdicts import deterministic_verdict, validate_verdict

INTEGRITY = "integrity"
# Opt-in finding categories, each with the facts its signal is computed from (None: the LookML
# alone). `orphan-view` is the part of dead code that needs no facts: a view nothing uses. With
# usage facts the same views are in `dead-code`, under the same ids, and are listed only there.
FINDING_CATEGORIES: dict[str, str | None] = {
    "orphan-view": None,
    "unresolved": None,
    "dead-code": "usage",
    "unused-pdt": "usage",
    "zombie-pdt": "usage",
    "drift": "schema",
}

BASELINE_VERSION = 1


class BaselineError(ValueError):
    """A baseline file that cannot be read or is not a baseline."""


def _rows(records: list[dict[str, Any]]) -> list[dict[str, str]]:
    return [{k: r[k] for k in ("category", "id", "message")} for r in records]


def _integrity_failures(graph: IRGraph) -> list[dict[str, str]]:
    return _rows(_integrity_records(graph))


def _short_table(table: str, parts: int) -> str:
    """The trailing `parts` dot-separated segments of a table name (drops project/dataset)."""
    return ".".join(table.split(".")[-parts:])


def _record(
    graph: IRGraph,
    category: str,
    finding_id: str,
    message: str,
    label: str,
    subject_id: str,
    source_file: str | None,
    evidence_ids: list[str],
    cost_usd: float | None = None,
    cited_id: str | None = None,
) -> dict[str, Any]:
    subject = graph.get_node(subject_id)
    # Both coordinates come from ONE node: the cited one, else the subject.
    cited = graph.get_node(cited_id) if cited_id else subject
    record: dict[str, Any] = {
        "category": category,
        "id": finding_id,
        "message": message,
        "label": label,
        "subject_id": subject_id,
        "source_file": cited.source_file
        if cited_id and cited
        else source_file or (subject.source_file if subject else None),
        "source_line": cited.attrs.get("source_line") if cited else None,
        "evidence_ids": list(evidence_ids),
    }
    if cost_usd is not None:
        record["cost_usd"] = cost_usd
    return record


def _table_referrer(graph: IRGraph, table_id: str) -> str | None:
    """The node a missing table is cited from: a view reading it (`view\u2192physical_table`) or a
    PDT whose SQL reads it (`pdt\u2192upstream`), first by (source_file, source_line, id).

    A table node has no line of its own, and its `source_file` is whichever view created it
    first, so its coordinates are never mixed with the referrer's.
    """
    sources = {
        e.source
        for e in graph.edges
        if e.target == table_id and e.relation in ("view\u2192physical_table", "pdt\u2192upstream")
    }
    nodes = [n for n in map(graph.get_node, sources) if n is not None]

    def order(node: Any) -> tuple[str, int, str]:
        return (node.source_file or "", node.attrs.get("source_line") or 10**9, node.id)

    return min(nodes, key=order).id if nodes else None


def _integrity_records(graph: IRGraph) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for error in graph.metadata.get("resolution_errors", []):
        subject = error.get("name") or "\u2192".join(error.get("chain", []))
        reason = error["type"].replace("_", " ")
        message = f"{error['kind']} {reason}: {subject}"
        if error.get("detail"):
            at = f"line {error['source_line']}: " if error.get("source_line") else ""
            message += f" ({at}{error['detail']})"
        # A missing extends target is cited where it is extended, a parse error where it is. A
        # cycle has no one place, so no subject node, file or line: None rather than a guess.
        records.append(
            {
                "category": INTEGRITY,
                "id": f"resolution:{error['kind']}:{error['type']}:{subject}",
                "message": message,
                "label": f"{subject}: {reason}",
                "subject_id": None,
                "source_file": error.get("source_file"),
                "source_line": error.get("source_line"),
                "evidence_ids": [],
            }
        )
    for node in graph.nodes_by_kind("explore"):
        explore_slice = build_explore_slice(graph, node.attrs["model"], node.name)
        verdict = deterministic_verdict(explore_slice)
        for message in validate_verdict(verdict, explore_slice["evidence_ids"]):
            records.append(
                _record(
                    graph,
                    INTEGRITY,
                    node.id,
                    message,
                    f"{node.name}: {message}",
                    node.id,
                    None,
                    explore_slice["evidence_ids"],
                )
            )
    return records


def finding_records(graph: IRGraph) -> list[dict[str, Any]]:
    """Every finding as a full record, integrity failures first, then the opt-in categories.

    The one source the gate and baseline project from.

    `{category, id, message, label, subject_id, source_file, source_line, evidence_ids,
    cost_usd?}`: `subject_id` is the IR node the finding is about (resolves via `graph.get_node`),
    `label` the short per-category display string (the full `id` stays the key), `cost_usd` only
    on PDT findings. Integrity records (ids as the gate reports them) have a `subject_id` only
    for explore failures; resolution errors carry no node, and a cycle no file or line either.
    Categories whose facts were not loaded contribute no records. Duplicate ids
    yield one record each (two fields of one name can miss the same column); the baseline
    de-duplicates, ids are never changed.
    """
    return _integrity_records(graph) + _opt_in_records(graph)


def findings_by_node(records: list[dict[str, Any]]) -> dict[str, list[str]]:
    """Each IR node's finding ids (sorted, unique), from `finding_records` output.

    A finding sits on its `subject_id`; a table also carries the column drift on it (that
    record's subject is the field, but its evidence names the table). The one rule
    `strata_object` and the workbench index both read.
    """
    by_node: dict[str, set[str]] = {}
    for record in records:
        nodes = {record["subject_id"]} if record["subject_id"] else set()
        nodes |= {
            "physical_table:" + e.removeprefix("schema_table:")
            for e in record["evidence_ids"]
            if e.startswith("schema_table:")
        }
        for node_id in nodes:
            by_node.setdefault(node_id, set()).add(record["id"])
    return {node_id: sorted(ids) for node_id, ids in by_node.items()}


def _orphan_id(orphan: dict[str, Any]) -> str:
    return f"dead:view:{orphan['name']}"


_UNRESOLVED_WORDS = {
    "extends": "extends",
    "base_view": "is based on",
    "join": "joins",
    "refinement": "refines",
}


def _static_records(graph: IRGraph) -> list[dict[str, Any]]:
    """The findings that need no facts."""
    records: list[dict[str, Any]] = []
    if "dead_code" not in graph.metadata.get("l1", {}):
        for orphan in graph.metadata.get("orphans", []):
            records.append(
                _record(
                    graph,
                    "orphan-view",
                    _orphan_id(orphan),
                    orphan["reason"],
                    orphan["name"],
                    orphan["id"],
                    orphan["source_file"],
                    [orphan["id"]],
                )
            )
    # In a repo that imports a project these are "not loaded", not findings (`finding_gaps`).
    if not graph.metadata.get("imported_projects"):
        for item in graph.metadata.get("unresolved", []):
            verb = _UNRESOLVED_WORDS[item["relation"]]
            user = item["used_by"].replace(":", " ", 1).replace(":", ".")
            records.append(
                {
                    "category": "unresolved",
                    "id": item["id"],
                    "message": f"{user} {verb} {item['kind']} {item['name']}, which is not declared",
                    "label": f"{item['name']}: not declared",
                    "subject_id": item["used_by"] if item["used_by"] in graph.nodes else None,
                    "source_file": item["source_file"],
                    "source_line": item.get("source_line"),
                    "evidence_ids": [item["used_by"]] if item["used_by"] in graph.nodes else [],
                }
            )
    return records


def _opt_in_records(graph: IRGraph) -> list[dict[str, Any]]:
    l1 = graph.metadata.get("l1", {})
    explore_ids = {
        explore_key(n.attrs.get("model", ""), n.name): n.id for n in graph.nodes_by_kind("explore")
    }
    records = _static_records(graph)
    for r in l1.get("dead_code", []):
        subject_id = (
            explore_ids.get(r["name"], "") if r["kind"] == "explore" else f"view:{r['name']}"
        )
        records.append(
            _record(
                graph,
                "dead-code",
                r["id"],
                r["usage_reason"],
                r["name"],
                subject_id,
                r["source_file"],
                r["evidence_ids"],
            )
        )
    for status in ("unused", "zombie"):
        for r in l1.get("pdt_ledger", []):
            if r["status"] != status:
                continue
            records.append(
                _record(
                    graph,
                    f"{status}-pdt",
                    f"pdt:{r['view']}",
                    f"{status} PDT, {r['build_count']} builds",
                    r["view"],
                    f"pdt:{r['view']}",
                    r["source_file"],
                    r["evidence_ids"],
                    cost_usd=r["estimated_cost_usd"],
                )
            )
    for r in l1.get("schema_drift", []):
        if r["kind"] == "missing_column":
            label = f"{r['field']} \u2190 {_short_table(r['table'], 1)}.{r['column']}"
            subject_id = r["evidence_ids"][0]
            cited_id = None
        else:
            label = _short_table(r["table"], 2)
            subject_id = f"physical_table:{r['table']}"
            cited_id = _table_referrer(graph, subject_id)
        records.append(
            _record(
                graph,
                "drift",
                r["id"],
                r["reason"],
                label,
                subject_id,
                r["source_file"],
                r["evidence_ids"],
                cited_id=cited_id,
            )
        )
    return records


def findings_by_category(graph: IRGraph) -> dict[str, list[dict[str, str]] | None]:
    """Every finding category's `{category, id, message}` rows, or None where it was not checked
    (`finding_gaps`). `orphan-view` is left out once usage facts put its views in `dead-code`."""
    gaps = finding_gaps(graph)
    findings: dict[str, list[dict[str, str]] | None] = {
        c: None if c in gaps else [] for c in FINDING_CATEGORIES
    }
    if "dead-code" not in gaps:
        del findings["orphan-view"]
    for record in _opt_in_records(graph):
        rows = findings[record["category"]]
        if rows is not None:
            rows.extend(_rows([record]))
    return findings


def baselined_ids(baseline: Mapping[str, set[str]], category: str) -> set[str]:
    """The ids `baseline` accepts in `category`. Unused views keep their id when loading usage
    facts moves them between `orphan-view` and `dead-code`, so a baseline of either covers both."""
    ids = set(baseline.get(category, ()))
    if category in ("orphan-view", "dead-code"):
        for other in ("orphan-view", "dead-code"):
            ids |= {i for i in baseline.get(other, ()) if i.startswith("dead:view:")}
    return ids


def baseline_document(graph: IRGraph) -> dict[str, Any]:
    """The baseline for the graph's current findings: sorted, de-duplicated ids per category.

    Only categories whose facts were loaded appear; integrity failures are never baselined.
    """
    findings = findings_by_category(graph)
    return {
        "version": BASELINE_VERSION,
        "findings": {
            c: sorted({f["id"] for f in records})
            for c, records in sorted(findings.items())
            if records is not None
        },
    }


def _is_baseline(path: Path) -> bool:
    try:
        load_baseline(path)
    except BaselineError:
        return False
    return True


def write_baseline(graph: IRGraph, path: Path) -> int:
    """Write the baseline file atomically (indented, trailing newline: diff-friendly).

    Refuses (`InvalidInput`, before any write) a symlink, a LookML-suffixed path, a directory,
    or an existing file that is not a prior baseline (`safe_paths.check_write_destination`).
    Also refuses while a file cannot be read: what that file uses looks unused until it is fixed,
    and a baseline would go on hiding it. Returns the id count.
    """
    unread = [
        str(error["name"])
        for error in graph.metadata.get("resolution_errors", [])
        if error["type"] == "parse_error"
    ]
    if unread:
        raise InvalidInput(
            f"no baseline written: {len(unread)} file(s) could not be read ({', '.join(unread[:3])}"
            f"{', ...' if len(unread) > 3 else ''}), so findings may be false.",
            hint="Fix the files `strata check` names, then write the baseline.",
        )
    target = check_write_destination(path, what="baseline", is_ours=_is_baseline)
    document = baseline_document(graph)
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".strata-baseline-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(document, indent=2, sort_keys=True) + "\n")
        os.replace(tmp, target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return sum(len(ids) for ids in document["findings"].values())


def load_baseline(path: Path) -> dict[str, set[str]]:
    """The baselined ids per finding category; `BaselineError` if the file is not a baseline."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BaselineError(f"cannot read baseline {path}: {exc}") from exc
    found = document.get("findings") if isinstance(document, dict) else None
    if not isinstance(document, dict) or document.get("version") != BASELINE_VERSION:
        raise BaselineError(f"{path} is not a version {BASELINE_VERSION} Strata baseline")
    if not isinstance(found, dict):
        raise BaselineError(f"{path}: 'findings' must be an object of category -> ids")
    baseline: dict[str, set[str]] = {}
    for category, ids in found.items():
        if category not in FINDING_CATEGORIES:
            raise BaselineError(f"{path}: unknown category {category!r}")
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
            raise BaselineError(f"{path}: {category!r} must be a list of id strings")
        baseline[category] = set(ids)
    return baseline


def evaluate_gate(
    graph: IRGraph, fail_on: set[str], baseline: dict[str, set[str]] | None = None
) -> dict[str, Any]:
    """The gate result: `{passed, failures, counts, notes}`.

    Integrity failures always fail; a finding category fails only when named in `fail_on`.
    `counts` has every category; a finding category whose facts were not loaded is null.
    `notes` says what a loaded check still could not cover (`coverage_notes`).

    With a `baseline`, known finding ids are subtracted before `fail_on` applies, so only new
    findings fail; integrity is never subtracted. The result then also carries `baselined` (the
    findings it suppressed) and `stale_baseline_ids` (baselined ids no longer found, in
    categories whose facts were loaded; a warning, never a failure).
    """
    integrity = _integrity_failures(graph)
    findings = findings_by_category(graph)
    known = baseline or {}
    baselined = 0
    failures = list(integrity)
    orphans = {_orphan_id(o) for o in graph.metadata.get("orphans", [])}
    for category in sorted(fail_on):
        rows = findings.get(category) or []
        if category == "orphan-view" and category not in findings and "dead-code" not in fail_on:
            rows = [r for r in findings["dead-code"] or [] if r["id"] in orphans]
        accepted = baselined_ids(known, category)
        for finding in rows:
            if finding["id"] in accepted:
                baselined += 1
            else:
                failures.append(finding)
    failures.sort(key=lambda f: (f["category"], f["id"], f["message"]))
    counts: dict[str, int | None] = {INTEGRITY: len(integrity)}
    counts.update({c: None if r is None else len(r) for c, r in findings.items()})
    result: dict[str, Any] = {
        "passed": not failures,
        "failures": failures,
        "counts": counts,
        "notes": coverage_notes(graph),
    }
    if baseline is not None:
        result["baselined"] = baselined
        checked = fully_checked(graph, FINDING_CATEGORIES)
        found = {c: {f["id"] for f in rows or []} for c, rows in findings.items()}
        unused_views = found.get("orphan-view", set()) | found["dead-code"]
        result["stale_baseline_ids"] = sorted(
            {
                i
                for c in known.keys() & checked
                for i in known[c]
                - (unused_views if c in ("orphan-view", "dead-code") else found[c])
            }
        )
    return result
