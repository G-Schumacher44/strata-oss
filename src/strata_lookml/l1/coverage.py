"""What a run could not check, so no surface shows a skipped check as a clean result."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable

from strata_lookml.ir.types import IRGraph
from strata_lookml.l1.enrich import analysis_coverage

_RELATION_NOUNS = {
    "extends": "extends targets",
    "base_view": "explore base views",
    "join": "joined views",
    "refinement": "refined views or explores",
}


def finding_gaps(graph: IRGraph) -> dict[str, str]:
    """Each finding category that was not checked, and why."""
    coverage = analysis_coverage(graph)
    gaps: dict[str, str] = {}
    if not coverage["usage"]:
        gaps.update(dict.fromkeys(("dead-code", "unused-pdt", "zombie-pdt"), "no usage facts"))
    elif not coverage["builds"]:
        reason = "the usage facts have no pdt_builds"
        gaps.update(dict.fromkeys(("unused-pdt", "zombie-pdt"), reason))
    elif not coverage["content"]:
        # A zombie is a PDT whose explores are all dead, and no explore was checked for that.
        gaps["zombie-pdt"] = "the usage facts have no content_references"
    if not coverage["schema"]:
        gaps["drift"] = "no schema facts"
    if graph.metadata.get("not_loaded") and not graph.metadata.get("unresolved"):
        gaps["unresolved"] = "the repo imports projects that Strata does not load"
    return gaps


def fully_checked(graph: IRGraph, categories: Iterable[str]) -> frozenset[str]:
    """The categories in which a finding that is no longer reported is really gone. Without
    content references `dead-code` holds unused views only, so an absent id there says nothing."""
    skipped = set(finding_gaps(graph))
    if not analysis_coverage(graph)["content"]:
        skipped.add("dead-code")
    return frozenset(set(categories) - skipped)


def not_loaded_ids(graph: IRGraph) -> frozenset[str]:
    """Ids of the findings this run would report if the missing names could not be an imported
    project's: absent here, but not fixed. A missing `extends` target is an integrity failure."""
    return frozenset(
        f"resolution:{item['kind']}:missing_extends_target:{item['name']}"
        if item["relation"] == "extends"
        else item["id"]
        for item in graph.metadata.get("not_loaded", [])
    )


def gaps_text(gaps: dict[str, str]) -> str:
    """`dead-code, unused-pdt (no usage facts); drift (no schema facts)`, or ""."""
    by_reason: dict[str, list[str]] = {}
    for category, reason in gaps.items():
        by_reason.setdefault(reason, []).append(category)
    return "; ".join(f"{', '.join(names)} ({reason})" for reason, names in by_reason.items())


def coverage_notes(graph: IRGraph) -> list[str]:
    """What the checks that did run could still not cover, one sentence each: a count of 0
    beside it is not a clean result."""
    notes: list[str] = []
    coverage = analysis_coverage(graph)
    if coverage["usage"] and not coverage["content"]:
        notes.append(
            "dead-code covers unused views only: explores were not checked, because the usage "
            "facts have no content_references"
        )
    loose = sorted(
        f"{n.name} ({n.source_file})"
        for n in graph.nodes_by_kind("explore")
        if not n.attrs.get("model")
    )
    if loose and "dead_code" in graph.metadata.get("l1", {}):
        shown = ", ".join(loose[:5]) + (f" and {len(loose) - 5} more" if len(loose) > 5 else "")
        notes.append(
            f"usage not checked for {len(loose)} explore(s) in files no model includes, nor for "
            f"what only they use: {shown}"
        )
    imported = graph.metadata.get("imported_projects", [])
    missing = Counter(item["relation"] for item in graph.metadata.get("not_loaded", []))
    if missing:
        parts = ", ".join(f"{_RELATION_NOUNS[relation]} ({n})" for relation, n in missing.items())
        notes.append(
            f"{missing.total()} name(s) are not in this repo and may come from the imported "
            f"project(s) {', '.join(imported)}, which Strata does not load: {parts} "
            "(`strata outputs` lists them in not_loaded.json)"
        )
    return notes
