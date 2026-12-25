"""Deterministic output artifact generation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from strata_lookml.ir.types import IRGraph
from strata_lookml.l1.coverage import coverage_notes, finding_gaps
from strata_lookml.l1.enrich import analysis_coverage
from strata_lookml.mcp.tools import strata_impact, strata_usage_summary, strata_validation_scope
from strata_lookml.safe_paths import write_text_no_follow

# Written into every directory `write_artifacts` fills. `strata clean` removes a directory under
# ./output only when it carries this marker, so it never deletes an output/ that Strata did not write.
OUTPUT_MARKER = ".strata-output"


def build_artifacts(graph: IRGraph) -> dict[str, Any]:
    """Every artifact by name. One whose check did not run is None (`null` in its file), never
    an empty list, which means the check ran and found nothing."""
    l1 = graph.metadata.get("l1", {})
    ran = analysis_coverage(graph)
    gaps = finding_gaps(graph)
    catalog = [
        {
            "id": node.id,
            "kind": node.kind,
            "name": node.name,
            "source_file": node.source_file,
            "orphan": node.attrs.get("orphan", False),
        }
        for node in sorted(graph.nodes.values(), key=lambda item: item.id)
        if node.kind in {"model", "explore", "view", "field", "pdt", "physical_table"}
    ]
    return {
        "catalog": catalog,
        "dead_code_register": l1["dead_code"] if ran["usage"] else None,
        "pdt_ledger": l1["pdt_ledger"] if ran["usage"] else None,
        "schema_drift": l1["schema_drift"] if ran["schema"] else None,
        # Built from every check: an empty one is "nothing to clean up" only when all of them ran.
        "cleanup_roadmap": cleanup_roadmap(l1) or (None if gaps.keys() - {"unresolved"} else []),
        "not_loaded": [
            item for key in ("unresolved", "not_loaded") for item in graph.metadata.get(key, [])
        ],
        "migration_impact": _migration_impact(graph),
        "validation_scope": _validation_scope(graph),
        "usage_summary": {
            **strata_usage_summary(graph),
            "not_checked": gaps,
            "notes": coverage_notes(graph),
        },
    }


def write_artifacts(graph: IRGraph, output_dir: str | Path) -> dict[str, str]:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    # Neither the marker nor an artifact is written through a symlink: an existing output dir
    # may hold one pointing at a LookML source, and Strata never writes LookML.
    write_text_no_follow(
        out / OUTPUT_MARKER,
        "Written by `strata outputs`; `strata clean` removes this directory.\n",
        what="output marker",
    )
    artifacts = build_artifacts(graph)
    written: dict[str, str] = {}
    for name, payload in artifacts.items():
        path = out / f"{name}.json"
        write_text_no_follow(
            path, json.dumps(payload, indent=2, sort_keys=True) + "\n", what=f"{name} artifact"
        )
        written[name] = str(path)
    return written


def cleanup_roadmap(l1: dict[str, Any]) -> list[dict[str, Any]]:
    """The ordered cleanup actions the L1 facts imply (dead code, PDT cost, schema drift)."""
    items: list[dict[str, Any]] = []
    for record in l1.get("dead_code", []):
        items.append(
            {
                "action": "review_for_deprecation",
                "target": record["name"],
                "kind": record["kind"],
                "evidence_ids": record["evidence_ids"],
            }
        )
    for record in l1.get("pdt_ledger", []):
        if record.get("status") in ("unused", "zombie") and record.get("estimated_cost_usd", 0) > 0:
            items.append(
                {
                    "action": "review_unused_pdt_cost",
                    "target": record["view"],
                    "kind": "pdt",
                    "estimated_cost_usd": record["estimated_cost_usd"],
                    "evidence_ids": record["evidence_ids"],
                }
            )
    for record in l1.get("schema_drift", []):
        items.append(
            {
                "action": "repair_schema_reference",
                "target": record["table"] if record["kind"] == "missing_table" else record["field"],
                "kind": record["kind"],
                "evidence_ids": record["evidence_ids"],
            }
        )
    return items


def _migration_impact(graph: IRGraph) -> list[dict[str, Any]]:
    impact: list[dict[str, Any]] = []
    for table in graph.nodes_by_kind("physical_table"):
        impact.append(strata_impact(graph, table.name))
    return impact


def _validation_scope(graph: IRGraph) -> dict[str, Any]:
    changed = graph.metadata.get("validation_scope_inputs", [])
    return (
        strata_validation_scope(graph, changed)
        if changed
        else {"changed": [], "explores": [], "unmatched": []}
    )
