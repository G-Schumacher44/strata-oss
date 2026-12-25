"""Every way LookML uses a view counts before it is called unused (orphan, dead, unused PDT)."""

from pathlib import Path

from strata_lookml.ir.resolver import build_resolved_graph
from strata_lookml.ir.types import IRGraph
from strata_lookml.l1.enrich import enrich_graph, table_consumers, view_consumer_map
from strata_lookml.l1.types import ContentReference, ExploreUsage, PDTBuild
from strata_lookml.mcp.tools import strata_impact, strata_object, strata_validation_scope
from strata_lookml.workbench.graph import build_graph_data

MODEL = 'connection: "c"\ninclude: "*.view.lkml"\n'


def _graph(tmp_path: Path, **files: str) -> IRGraph:
    for name, text in files.items():
        suffix = "model" if name == "m" else "view"
        (tmp_path / f"{name}.{suffix}.lkml").write_text(text, encoding="utf-8")
    return build_resolved_graph(tmp_path)


def _orphans(graph: IRGraph) -> list[str]:
    return sorted(o["name"] for o in graph.metadata["orphans"])


def _enrich(graph: IRGraph, queried: list[str], builds: tuple[str, ...] = ()) -> dict:
    enrich_graph(
        graph,
        [ExploreUsage("m", name, 100) for name in queried],
        [ContentReference("d1", "dashboard", "m", name) for name in queried],
        [PDTBuild(view, 30, "2026-12-01T00:00:00Z", 1, 450.0) for view in builds],
    )
    l1 = graph.metadata["l1"]
    return {
        "dead": sorted(r["id"] for r in l1["dead_code"]),
        "pdt": {r["view"]: (r["status"], r["used_by_explores"]) for r in l1["pdt_ledger"]},
    }


def test_view_name_sets_an_explores_base_view(tmp_path):
    graph = _graph(
        tmp_path,
        m=MODEL + "explore: sales {\n  view_name: txn\n}\n"
        "explore: aliased {\n  view_name: alias\n  from: lines\n}\n",
        v="view: txn {}\nview: lines {}\nview: alias {}\n",
    )

    assert graph.nodes["explore:m:sales"].attrs["base_view"] == "txn"
    # With both, `from` is the view and `view_name` only what the explore calls it.
    assert graph.nodes["explore:m:aliased"].attrs["base_view"] == "lines"
    assert _orphans(graph) == ["alias"]


def test_sql_table_name_references_keep_a_view_and_its_pdt_in_use(tmp_path):
    graph = _graph(
        tmp_path,
        m=MODEL + "explore: rollup {}\n",
        v='view: raw_events { derived_table: { sql: SELECT 1 AS id ;; persist_for: "1 hour" } }\n'
        "view: stage {\n  derived_table: {\n    sql: SELECT id FROM ${raw_events.SQL_TABLE_NAME} ;;\n"
        '    persist_for: "24 hours"\n  }\n}\n'
        "view: rollup { derived_table: { sql: SELECT id FROM ${stage.SQL_TABLE_NAME} ;; } }\n"
        # A reader nobody reaches keeps nothing alive.
        "view: spare {}\nview: idle { sql_table_name: ${spare.SQL_TABLE_NAME} ;; }\n",
    )

    assert _orphans(graph) == ["idle", "spare"]
    assert view_consumer_map(graph)["raw_events"] == ["m.rollup"]
    # `${spare.SQL_TABLE_NAME}` is another view's table, not the name of a warehouse table.
    assert graph.nodes_by_kind("physical_table") == []

    result = _enrich(graph, ["rollup"], ("stage", "raw_events"))
    assert result["dead"] == ["dead:view:idle", "dead:view:spare"]
    assert result["pdt"]["stage"] == ("used", ["m.rollup"])
    assert result["pdt"]["raw_events"] == ("used", ["m.rollup"])
    assert strata_object(graph, "pdt", "stage")["downstream"] == {"explore": ["m.rollup"]}


def test_a_dead_reader_makes_the_pdt_it_reads_a_zombie(tmp_path):
    graph = _graph(
        tmp_path,
        m=MODEL + "explore: rollup {}\n",
        v='view: stage { derived_table: { sql: SELECT 1 AS id ;; persist_for: "1 hour" } }\n'
        "view: rollup { derived_table: { sql: SELECT id FROM ${stage.SQL_TABLE_NAME} ;; } }\n",
    )

    result = _enrich(graph, [], ("stage",))
    assert result["dead"] == ["dead:explore:m.rollup", "dead:view:rollup", "dead:view:stage"]
    assert result["pdt"]["stage"] == ("zombie", ["m.rollup"])


def test_extends_in_a_refinement_adds_a_parent(tmp_path):
    graph = _graph(
        tmp_path,
        m=MODEL + "explore: fact {}\n",
        v='view: base { dimension: id { label: "base" } }\n'
        "view: mixin { dimension: shared {} }\n"
        'view: fact { extends: [base] dimension: id {\n    label: "fact"\n  } }\n'
        "view: +fact { extends: [mixin] }\nview: +fact { extends: [nowhere] }\n",
    )

    assert _orphans(graph) == []
    assert "field:fact.shared" in graph.nodes
    assert graph.nodes["field:fact.id"].attrs["label"] == "fact"
    assert [(e["type"], e.get("name")) for e in graph.metadata["resolution_errors"]] == [
        ("missing_extends_target", "nowhere")
    ]


def test_an_explore_feeding_a_live_derived_table_is_not_dead(tmp_path):
    files = {
        "m": MODEL + "explore: src {}\nexplore: ndt {}\nexplore: idle {}\n",
        "v": "view: src { sql_table_name: s.src ;; }\nview: idle {}\n"
        "view: ndt {\n  derived_table: {\n    explore_source: src { column: id {} }\n  }\n}\n",
    }
    graph = _graph(tmp_path, **files)
    assert view_consumer_map(graph)["src"] == ["m.ndt", "m.src"]
    assert table_consumers(graph)["src"] == ["m.ndt", "m.src"]
    assert _enrich(graph, ["ndt"])["dead"] == ["dead:explore:m.idle", "dead:view:idle"]

    # Nobody queries the derived table either: then all of it is dead.
    unused = _enrich(build_resolved_graph(tmp_path), ["idle"])
    assert unused["dead"] == [
        "dead:explore:m.ndt",
        "dead:explore:m.src",
        "dead:view:ndt",
        "dead:view:src",
    ]


def test_views_used_by_a_refinement_of_an_imported_object_are_in_use(tmp_path):
    graph = _graph(
        tmp_path,
        m=MODEL + "explore: +imported_explore { join: tiers {} }\n",
        v='view: tiers { derived_table: { sql: SELECT 1 AS id ;; persist_for: "1 hour" } }\n'
        "view: mixin {}\nview: +imported_view { extends: [mixin] }\nview: idle {}\n",
    )

    assert _orphans(graph) == ["idle"]
    result = _enrich(graph, [], ("tiers",))
    assert result["dead"] == ["dead:view:idle"]
    assert result["pdt"]["tiers"] == ("used", [])


def test_impact_and_scope_follow_table_references(tmp_path):
    graph = _graph(
        tmp_path,
        m=MODEL + "explore: rollup {}\nexplore: idle {}\n",
        v="view: stage { derived_table: { sql: SELECT id FROM s.raw ;; } }\nview: idle {}\n"
        "view: rollup { derived_table: { sql: SELECT id FROM ${stage.SQL_TABLE_NAME} ;; } }\n",
    )

    assert strata_impact(graph, "s.raw")["explores"] == ["m.rollup"]
    for changed in ("table:s.raw", "view:stage"):
        scope = strata_validation_scope(graph, [changed])
        assert [item["explore"] for item in scope["explores"]] == ["rollup"]


def test_two_plain_views_of_one_name_do_not_pool_their_extends(tmp_path):
    # Two models of one repo, each including its own pair of files: valid in Looker.
    graph = _graph(
        tmp_path,
        v1="view: a { extends: [b] }\nview: b {}\n",
        v2="view: b { extends: [a] }\nview: a {}\n",
    )

    assert graph.metadata["resolution_errors"] == []


def test_explores_used_by_a_refinement_of_an_imported_object_are_not_dead(tmp_path):
    graph = _graph(
        tmp_path,
        m=MODEL + "explore: src {}\nexplore: feed {}\nexplore: parent {}\nexplore: idle {}\n"
        "explore: +imported_a { join: ndt {} }\nexplore: +imported_b { extends: [parent] }\n",
        v="view: src {}\nview: feed {}\nview: parent {}\nview: idle {}\n"
        "view: ndt { derived_table: { explore_source: src { column: id {} } } }\n"
        "view: +imported_view { derived_table: { explore_source: feed { column: id {} } } }\n",
    )

    assert _enrich(graph, [])["dead"] == ["dead:explore:m.idle", "dead:view:idle"]
    # The workbench graph shows the register's verdict, not one of its own.
    status = {n["data"]["id"]: n["data"].get("status") for n in build_graph_data(graph)["nodes"]}
    assert (status["view:src"], status["view:idle"]) == ("active", "zombie_view")


def test_an_imported_explore_is_not_another_models_explore_of_that_name(tmp_path):
    graph = _graph(
        tmp_path,
        m=MODEL + "explore: +orders { join: tiers {} }\n",
        v="view: orders {}\nview: tiers {}\n",
    )
    (tmp_path / "n.model.lkml").write_text(MODEL + "explore: orders {}\n", encoding="utf-8")

    assert _orphans(graph) == ["orders"]
    assert _orphans(build_resolved_graph(tmp_path)) == []


def test_explore_source_means_the_explore_of_the_querying_model(tmp_path):
    (tmp_path / "n.model.lkml").write_text(MODEL + "explore: src { from: b }\n", encoding="utf-8")
    graph = _graph(
        tmp_path,
        m=MODEL + "explore: src { from: a }\nexplore: ndt {}\n",
        v="view: a {}\n"
        'view: b { derived_table: { sql: SELECT 1 AS id ;; persist_for: "1 hour" } }\n'
        "view: ndt { derived_table: { explore_source: src { column: id {} } } }\n",
    )

    assert table_consumers(graph)["b"] == ["n.src"]
    assert _enrich(graph, ["ndt"], ("b",))["pdt"]["b"] == ("zombie", ["n.src"])


def test_a_refined_imported_view_reads_its_parents_sql_not_the_parents_table(tmp_path):
    persisted = 'view: {} {{ derived_table: {{ sql: {} ;; persist_for: "1 hour" }} }}\n'
    graph = _graph(
        tmp_path,
        m=MODEL + "explore: unrelated {}\n",
        v="view: unrelated {}\n"
        + persisted.format("stage", "SELECT 1 AS id")
        + persisted.format("parent", "SELECT id FROM ${stage.SQL_TABLE_NAME}")
        + "view: +imported_view { extends: [parent] }\n",
    )

    assert _orphans(graph) == []
    pdt = _enrich(graph, ["unrelated"], ("stage", "parent"))["pdt"]
    assert (pdt["stage"][0], pdt["parent"][0]) == ("used", "unused")


def test_a_refined_imported_explore_reads_the_explore_source_of_its_own_model(tmp_path):
    (tmp_path / "n.model.lkml").write_text(MODEL + "explore: src { from: b }\n", encoding="utf-8")
    graph = _graph(
        tmp_path,
        m=MODEL + "explore: src { from: a }\nexplore: +imported { join: ndt {} }\n",
        v="view: a {}\nview: b {}\n"
        "view: ndt { derived_table: { explore_source: src { column: id {} } } }\n",
    )

    assert _enrich(graph, [])["dead"] == ["dead:explore:n.src", "dead:view:b"]
