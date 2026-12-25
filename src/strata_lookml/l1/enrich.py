"""Join L0 IR with L1 usage and PDT cost facts."""

from __future__ import annotations

import weakref
from collections.abc import Callable, Iterable
from datetime import UTC, datetime

from strata_lookml.ir.lineage import Lineage
from strata_lookml.ir.types import IRGraph, explore_key
from strata_lookml.l1.types import (
    PDT_UNMATCHED,
    ContentReference,
    DeadCodeEvidence,
    ExploreUsage,
    PDTBuild,
    PDTLedgerRecord,
)


def enrich_graph(
    graph: IRGraph,
    explore_usage: list[ExploreUsage] | None = None,
    content_references: list[ContentReference] | None = None,
    pdt_builds: list[PDTBuild] | None = None,
    period: dict | None = None,
) -> IRGraph:
    if "l1" in graph.metadata:
        raise RuntimeError(
            "enrich_graph called twice on the same graph — enrich_graph is not idempotent"
        )
    usage = explore_usage or []
    builds = pdt_builds or []
    l1 = {
        "built_at": datetime.now(UTC).isoformat(),
        "period": period,
        "explore_usage": {item.key: item.to_dict() for item in usage},
        "content_references": [item.to_dict() for item in (content_references or [])],
        # None means content facts were never supplied; [] means they were and held no rows.
        # The list above cannot tell the two apart, so the distinction is recorded here.
        "content_checked": content_references is not None,
        "builds_checked": pdt_builds is not None,
        "pdt_builds": {item.view: item.to_dict() for item in builds},
    }
    dead_code_records = _dead_code(graph, usage, content_references)
    l1["dead_code"] = [item.to_dict() for item in dead_code_records]
    dead_explore_keys = {item.name for item in dead_code_records if item.kind == "explore"}
    l1["pdt_ledger"] = [item.to_dict() for item in _pdt_ledger(graph, builds, dead_explore_keys)]
    graph.metadata["l1"] = l1
    return graph


def _dead_code(
    graph: IRGraph,
    usage: list[ExploreUsage],
    content: list[ContentReference] | None,
) -> list[DeadCodeEvidence]:
    usage_by_key = {item.key: item for item in usage}
    # None means content data was not provided — skip the content check entirely.
    # An explicit empty list means data was provided and no explores have content references.
    content_keys: set[str] | None = (
        {item.explore_key for item in content} if content is not None else None
    )
    records: list[DeadCodeEvidence] = []

    for orphan in graph.metadata.get("orphans", []):
        if orphan.get("kind") != "view":
            continue
        usage_reason = (
            "no explore/content usage references this resolved view"
            if content_keys is not None
            else "no explore references this resolved view; content references were not provided"
        )
        records.append(
            DeadCodeEvidence(
                id=f"dead:view:{orphan['name']}",
                kind="view",
                name=orphan["name"],
                source_file=orphan["source_file"],
                static_reason=orphan["reason"],
                usage_reason=usage_reason,
                evidence_ids=[orphan["id"], f"usage:view:{orphan['name']}"],
            )
        )

    explores = {
        node.id: explore_key(node.attrs.get("model", ""), node.name)
        for node in graph.nodes_by_kind("explore")
    }
    # Usage is recorded per `model.explore`. An explore no model includes has no such key, so
    # its missing usage row is not evidence of anything: not checked, so never dead.
    unqueried = {
        node_id
        for node_id, key in explores.items()
        if graph.nodes[node_id].attrs.get("model")
        and (key not in usage_by_key or usage_by_key[key].query_count == 0)
        and content_keys is not None
        and key not in content_keys
    }
    # An explore nobody queries still runs when a derived table built from it
    # (`explore_source`) is read by an explore somebody does query.
    lineage = Lineage(graph)
    fed = lineage.explores_feeding_imported().union(
        *(lineage.explores_feeding(node_id) for node_id in explores.keys() - unqueried)
    )
    dead_explore_keys: set[str] = set()
    for node in graph.nodes_by_kind("explore"):
        key = explores[node.id]
        item = usage_by_key.get(key)
        if node.id in unqueried - fed:
            dead_explore_keys.add(key)
            usage_reason = (
                "no usage row present and no content references in L1 facts"
                if item is None
                else "zero queries and no content references in L1 facts"
            )
            records.append(
                DeadCodeEvidence(
                    id=f"dead:explore:{key}",
                    kind="explore",
                    name=key,
                    source_file=node.source_file,
                    static_reason="explore exists in resolved IR",
                    usage_reason=usage_reason,
                    evidence_ids=[node.id, f"usage:explore:{key}"],
                )
            )

    # Zombie views: views referenced exclusively by dead explores.
    # Distinct from orphan views (no explore reference at all) — these are structurally
    # connected but functionally unreachable because every explore backing them is dead.
    if dead_explore_keys:
        skip = {r.name for r in records if r.kind == "view"}
        # Also in use by a refinement of an imported explore or view, whose usage is not known.
        skip |= lineage.used_by_imported(ancestors=True)
        consumers_by_view = view_consumer_map(graph)  # built once, not per view
        for node in graph.nodes_by_kind("view"):
            if node.name in skip:
                continue
            consumers = consumers_by_view.get(node.name, [])
            if not consumers:
                continue  # orphan — handled above
            if all(exp in dead_explore_keys for exp in consumers):
                records.append(
                    DeadCodeEvidence(
                        id=f"dead:view:{node.name}",
                        kind="view",
                        name=node.name,
                        source_file=node.source_file,
                        static_reason="view exists in resolved IR",
                        usage_reason="all referencing explores have zero queries in L1 facts",
                        evidence_ids=[node.id] + [f"dead:explore:{exp}" for exp in consumers],
                    )
                )

    return records


def _pdt_ledger(
    graph: IRGraph, builds: list[PDTBuild], dead_explore_keys: set[str]
) -> list[PDTLedgerRecord]:
    builds_by_view = {item.view: item for item in builds}
    consumers_by_view = table_consumers(graph)  # built once, not per pdt
    # Read by a refinement of an imported explore or view: in use, by an explore not in the graph.
    imported = Lineage(graph).used_by_imported(ancestors=False)
    records: list[PDTLedgerRecord] = []
    for pdt in graph.nodes_by_kind("pdt"):
        build = builds_by_view.get(pdt.name)
        used_by = consumers_by_view.get(pdt.name, [])
        if build is None:
            records.append(
                PDTLedgerRecord(
                    view=pdt.name,
                    source_file=pdt.source_file,
                    build_count=0,
                    bytes_processed=0,
                    estimated_cost_usd=0.0,
                    used_by_explores=used_by,
                    status="missing_build_facts",
                    evidence_ids=[pdt.id],
                )
            )
            continue
        evidence_ids = [pdt.id, f"pdt_build:{pdt.name}"]
        if pdt.name in imported:
            status = "used"
        elif not used_by:
            status = "unused"
        elif all(exp in dead_explore_keys for exp in used_by):
            # Zombie: real build facts, real consumers, but every consuming explore is
            # itself dead — the PDT keeps rebuilding on schedule to serve nobody.
            # The verdict rests on those explores' dead-code register entries, so cite
            # them (same `dead:explore:` convention the dead-views records use) — a
            # zombie whose evidence trail omits WHY its consumers are dead would be
            # an un-auditable verdict in a tool whose whole contract is dual evidence.
            status = "zombie"
            evidence_ids += [f"dead:explore:{exp}" for exp in used_by]
        else:
            status = "used"
        records.append(
            PDTLedgerRecord(
                view=pdt.name,
                source_file=pdt.source_file,
                build_count=build.build_count,
                bytes_processed=build.bytes_processed,
                estimated_cost_usd=build.estimated_cost_usd,
                used_by_explores=used_by,
                status=status,
                evidence_ids=evidence_ids,
            )
        )

    # Unmatched builds: build facts for a view that is not a PDT in this project's graph.
    # pdt_event_log is instance-wide, so on a Looker instance with several projects most
    # such rows are other projects' PDTs. A build that ran only on connections no model in
    # this project declares is ruled out and dropped. The rest (shared connection, or no
    # connection reported) may be a PDT deleted from this project that keeps rebuilding, or
    # another project's: the log cannot tell which, so they are labelled "unmatched".
    pdt_names = {pdt.name for pdt in graph.nodes_by_kind("pdt")}
    project_connections = {node.name for node in graph.nodes_by_kind("connection")}
    for view_name, build in builds_by_view.items():
        if view_name in pdt_names:
            continue
        if (
            build.connections
            and project_connections
            and project_connections.isdisjoint(build.connections)
        ):
            continue
        records.append(
            PDTLedgerRecord(
                view=view_name,
                source_file="",
                build_count=build.build_count,
                bytes_processed=build.bytes_processed,
                estimated_cost_usd=build.estimated_cost_usd,
                used_by_explores=[],
                status=PDT_UNMATCHED,
                evidence_ids=[f"pdt_build:{view_name}"],
            )
        )
    return records


def table_consumers(graph: IRGraph) -> dict[str, list[str]]:
    """Explores whose queries read each view's OWN table.

    This is the right question for anything tied to a specific view's own
    materialization — above all the PDT ledger: the resolver emits a separate
    `pdt:<view>` node per PDT-bearing view, so an explore targeting a CHILD view
    queries the child's own materialization, never the parent's. Crediting inherited
    consumers to a parent's PDT would hide a genuinely unused/zombie parent PDT behind
    a live child (PR #25 Codex round 4). An explore does read the table of a view its own
    views select from (`${view.SQL_TABLE_NAME}`, `explore_source`). Keys are bare view
    names; values sorted, model-qualified explore keys.
    """
    return _consumers(graph, Lineage.tables_behind)


def view_consumer_map(graph: IRGraph) -> dict[str, list[str]]:
    """Which explores keep this view ALIVE: every view an explore could not do without.

    That is what `table_consumers` counts plus every ancestor (`extends`), because the
    resolver's `_mark_orphans` treats ancestors as used, so orphan/zombie-VIEW verdicts and
    the dashboard's view panel share this derivation (PR #25 rounds 1–2). NOT for PDT consumer
    questions — those are per-materialization and use `table_consumers` (round 4). Two
    questions, two maps, one shared walk (`ir.lineage.Lineage`).
    """
    return _consumers(graph, Lineage.views_behind)


def _consumers(
    graph: IRGraph, behind: Callable[[Lineage, Iterable[str], str], set[str]]
) -> dict[str, list[str]]:
    """The map for one graph, kept until another graph is asked about: the workbench asks once
    per page and `strata outputs` once per table, all of one graph."""
    size = (len(graph.nodes), len(graph.edges))
    kept = _KEPT.get(behind.__name__)
    if kept is not None and kept[0]() is graph and kept[1] == size:
        return kept[2]
    lineage = Lineage(graph)
    explores: dict[tuple[str, str], set[str]] = {}
    for node_id, views in lineage.explore_views.items():
        node = graph.nodes[node_id]
        model = str(node.attrs.get("model", ""))
        for view in views:
            explores.setdefault((view, model), set()).add(explore_key(model, node.name))
    result: dict[str, set[str]] = {}
    for (target, model), keys in explores.items():  # once per view and model, not per explore
        for view in behind(lineage, [target], model):
            result.setdefault(view, set()).update(keys)
    consumers = {view: sorted(keys) for view, keys in result.items()}
    _KEPT[behind.__name__] = (weakref.ref(graph), size, consumers)
    return consumers


_KEPT: dict[str, tuple[weakref.ref[IRGraph], tuple[int, int], dict[str, list[str]]]] = {}


def _explores_using_view(graph: IRGraph, view: str) -> list[str]:
    return view_consumer_map(graph).get(view, [])


def analysis_coverage(graph: IRGraph) -> dict[str, bool]:
    """Which L1 checks actually ran on this graph, read from the marker each enrichment step
    writes: enrich_graph() writes `dead_code` (the usage checks: dead code + PDT ledger), and
    enrich_schema_drift() writes `schema_drift` (its own run-once guard keys on that field).
    An empty finding list means "checked, nothing found" only when its check ran; without
    this, a consumer reads a skipped check's default [] as a clean result. `content` is true
    only when content-reference facts were supplied (even as an empty list); usage facts alone
    do not say which dashboards/Looks view an explore. `builds` is the same for PDT build facts.
    `l1.coverage.finding_gaps` turns these into the finding categories that were not checked."""
    l1 = graph.metadata.get("l1", {})
    return {
        "usage": "dead_code" in l1,
        "schema": "schema_drift" in l1,
        "content": bool(l1.get("content_checked", False)),
        "builds": bool(l1.get("builds_checked", False)),
    }


def evidence_facts(graph: IRGraph) -> dict[str, dict]:
    """Aggregated facts the dashboard's evidence-sentence panel displays: content-reference
    counts per explore (content_references is a flat list — counting per explore is a real
    derivation, not a passthrough) and per-table column facts (column_count is derived from
    the columns list, same reasoning). Derived here, not by the outputs layer — per
    outputs/AGENTS.md, outputs serialize what L1 computed, they do not derive it themselves.
    """
    l1 = graph.metadata.get("l1", {})

    content_reference_counts: dict[str, int] = {}
    for ref in l1.get("content_references", []):
        key = explore_key(ref["model"], ref["explore"])
        content_reference_counts[key] = content_reference_counts.get(key, 0) + 1

    schema_table_facts = {
        name: {
            "column_count": len(rec.get("columns", [])),
            "columns": list(rec.get("columns", [])),
        }
        for name, rec in l1.get("schema_tables", {}).items()
    }

    # The complete per-explore usage evidence, one entry per explore NODE — not per usage
    # row. Live System Activity emits no row for a never-queried explore, so a row-keyed
    # map drops exactly the explores whose dead verdicts most need evidence; row absence
    # is itself the zero-usage fact and is flagged (`no_usage_row`) so the sentence can
    # state it. Derived here, not in outputs (Codex PR #28 r7 — the r5 backfill living in
    # `_build_l1_facts()` recreated the drift this seam exists to prevent).
    explore_usage_evidence: dict[str, dict] = {}
    for key, rec in l1.get("explore_usage", {}).items():
        explore_usage_evidence[key] = {
            "query_count": rec["query_count"],
            "content_reference_count": content_reference_counts.get(key, 0),
        }
    for node in graph.nodes.values():
        if node.kind != "explore":
            continue
        key = explore_key(node.attrs.get("model", ""), node.name)
        explore_usage_evidence.setdefault(
            key,
            {
                "query_count": 0,
                "content_reference_count": content_reference_counts.get(key, 0),
                "no_usage_row": True,
            },
        )

    return {
        "content_reference_counts": content_reference_counts,
        "schema_table_facts": schema_table_facts,
        "explore_usage_evidence": explore_usage_evidence,
    }
