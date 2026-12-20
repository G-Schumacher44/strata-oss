import subprocess
import sys
from pathlib import Path

from strata_lookml.ir.builder import build_raw_graph
from strata_lookml.ir.parser import parse_repo
from strata_lookml.ir.resolver import _sql_upstreams, build_resolved_graph, resolve_graph
from strata_lookml.ir.store import load_ir, save_ir

FIXTURES = Path(__file__).parent / "fixtures"
ROOT = Path(__file__).resolve().parents[1]


def test_three_level_chain():
    graph = build_resolved_graph(FIXTURES)

    fields = {
        node.attrs["field_name"]: node
        for node in graph.nodes_by_kind("field")
        if node.attrs.get("view") == "chain_final"
    }
    assert set(fields) == {"id", "base_only", "middle_only", "final_only", "final_count"}
    assert fields["base_only"].attrs["sql"] == "UPPER(${TABLE}.base_only)"
    assert fields["final_only"].attrs["resolution_chain"] == [
        "chain_base",
        "chain_middle",
        "chain_final",
    ]


def test_orphan_detection():
    graph = build_resolved_graph(FIXTURES)

    orphans = graph.metadata["orphans"]
    assert {orphan["name"] for orphan in orphans} == {"orphan_view", "pdt_orders"}


def test_refinement():
    graph = build_resolved_graph(FIXTURES)
    explore = graph.get_node("explore:refined_explore:refined_customer")

    assert explore is not None
    assert explore.attrs["resolution_chain"] == ["refined_customer", "+refined_customer"]
    joins = {join["name"]: join for join in explore.attrs["joins"]}
    assert set(joins) == {"simple", "chain_final"}
    assert explore.attrs["body"]["label"] == "Refined Customer"


def test_cycle_detection_reports_without_crashing(tmp_path):
    (tmp_path / "cycle.view.lkml").write_text(
        """
view: cycle_a {
  extends: [cycle_b]
  dimension: id { sql: ${TABLE}.id ;; }
}

view: cycle_b {
  extends: [cycle_a]
  dimension: id { sql: ${TABLE}.id ;; }
}
""",
        encoding="utf-8",
    )

    graph = resolve_graph(build_raw_graph(parse_repo(tmp_path), tmp_path))

    cycle_errors = [e for e in graph.metadata["resolution_errors"] if e["type"] == "extends_cycle"]
    assert len(cycle_errors) == 1, (
        f"expected exactly 1 extends_cycle error, got {len(cycle_errors)}: {cycle_errors}"
    )


def test_store_round_trip(tmp_path):
    graph = build_resolved_graph(FIXTURES)
    cache = tmp_path / "ir.db"

    save_ir(graph, cache)
    loaded = load_ir(cache)

    assert loaded.node_counts() == graph.node_counts()
    assert loaded.metadata["orphans"] == graph.metadata["orphans"]


def test_build_ir_cli_writes_cache(tmp_path):
    cache = tmp_path / "fixture_ir.db"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "strata_lookml.cli.main",
            "build",
            "--repo",
            str(FIXTURES),
            "--cache",
            str(cache),
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert cache.exists()
    assert load_ir(cache).node_counts()["view"] == 9


def test_sql_upstreams_backtick_quoted_bq_tables():
    """Backtick-quoted BigQuery table names (project-id.dataset.table) must be
    detected as upstreams — the unquoted-identifier regex misses them because
    hyphens in project names are not word characters."""
    sql = """
        SELECT customer_id, COUNT(*) AS cnt
        FROM `acme-analytics.silver.int_orders` o
        JOIN `acme-analytics.gold.fct_revenue` r ON o.customer_id = r.customer_id
        GROUP BY 1
    """
    result = _sql_upstreams(sql)
    assert "acme-analytics.silver.int_orders" in result
    assert "acme-analytics.gold.fct_revenue" in result


def test_sql_upstreams_unquoted_tables_unaffected():
    """Existing behaviour for unquoted identifiers must not regress."""
    sql = "SELECT customer_id FROM analytics.orders GROUP BY customer_id"
    assert _sql_upstreams(sql) == ["analytics.orders"]


def test_sql_upstreams_cte_not_treated_as_upstream():
    """CTE names must not appear as physical upstreams."""
    sql = """
        WITH ranked AS (SELECT id FROM analytics.events)
        SELECT * FROM ranked
    """
    result = _sql_upstreams(sql)
    assert "ranked" not in result
    assert "analytics.events" in result


def test_sql_upstreams_backtick_per_part_quoting_and_view_refs():
    # #33 review: per-part quoting yielded only the project, and a backticked ${view} LookML
    # reference became a phantom physical table.
    sql = """
        SELECT * FROM `acme-analytics`.silver.`int_orders` o
        JOIN `${customers.SQL_TABLE_NAME}` c ON o.id = c.id
    """
    assert _sql_upstreams(sql) == ["acme-analytics.silver.int_orders"]


def test_per_part_quoted_table_mints_one_node_for_view_and_pdt(tmp_path):
    # Twin review: sql_table_name only trimmed outer backticks while PDT upstreams dropped
    # them all, so one per-part-quoted table became two physical_table nodes.
    (tmp_path / "t.view.lkml").write_text(
        "view: orders {\n"
        "  sql_table_name: `acme-analytics`.silver.`int_orders` ;;\n"
        "  dimension: id { sql: ${TABLE}.id ;; }\n"
        "}\n"
        "view: orders_pdt {\n"
        "  derived_table: { sql: SELECT id FROM `acme-analytics`.silver.`int_orders` ;; }\n"
        "  dimension: id { sql: ${TABLE}.id ;; }\n"
        "}\n",
        encoding="utf-8",
    )
    graph = build_resolved_graph(tmp_path)
    tables = [n for n in graph.nodes if n.startswith("physical_table:")]
    assert tables == ["physical_table:acme-analytics.silver.int_orders"]


def test_sql_upstreams_backtick_quoted_cte_is_not_a_table():
    sql = "WITH `ranked` AS (SELECT id FROM analytics.events) SELECT * FROM `ranked`"
    assert _sql_upstreams(sql) == ["analytics.events"]


def test_cycle_reached_through_a_non_member_reports_only_the_members(tmp_path):
    # aa_child sorts first, so the DFS enters the cycle through it; it is not part of the cycle.
    (tmp_path / "cycle.view.lkml").write_text(
        """
view: aa_child {
  extends: [b_view]
  dimension: id { sql: ${TABLE}.id ;; }
}

view: b_view {
  extends: [c_view]
  dimension: id { sql: ${TABLE}.id ;; }
}

view: c_view {
  extends: [b_view]
  dimension: id { sql: ${TABLE}.id ;; }
}
""",
        encoding="utf-8",
    )

    graph = resolve_graph(build_raw_graph(parse_repo(tmp_path), tmp_path))

    cycle_errors = [e for e in graph.metadata["resolution_errors"] if e["type"] == "extends_cycle"]
    assert len(cycle_errors) == 1, cycle_errors
    assert sorted(cycle_errors[0]["chain"]) == ["b_view", "c_view"]


def test_complete_directed_graph_reports_all_distinct_cycles(tmp_path):
    # Three views each extending the other two form a complete bidirectional extends graph.
    # nx.simple_cycles finds 5 elementary circuits on a 3-node complete digraph:
    #   three 2-node digons (a-b, b-c, a-c) and two distinct 3-node triangles.
    # The old dedup-by-sorted-membership key collapsed the two triangles into one because
    # they share the same node set.  The fix suppresses DFS-guard duplicates at the source
    # (by trusting nx.simple_cycles to be exhaustive) so all 5 cycles are preserved.
    (tmp_path / "complete.view.lkml").write_text(
        """
view: a_view {
  extends: [b_view, c_view]
  dimension: id { sql: ${TABLE}.id ;; }
}

view: b_view {
  extends: [c_view, a_view]
  dimension: id { sql: ${TABLE}.id ;; }
}

view: c_view {
  extends: [a_view, b_view]
  dimension: id { sql: ${TABLE}.id ;; }
}
""",
        encoding="utf-8",
    )

    graph = resolve_graph(build_raw_graph(parse_repo(tmp_path), tmp_path))

    cycle_errors = [e for e in graph.metadata["resolution_errors"] if e["type"] == "extends_cycle"]
    assert len(cycle_errors) == 5, (
        f"expected 5 distinct elementary cycles from a complete 3-node digraph, "
        f"got {len(cycle_errors)}: {cycle_errors}"
    )
