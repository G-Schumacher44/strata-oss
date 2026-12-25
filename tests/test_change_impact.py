"""Change impact is complete: tables read from the SQL itself, scope through inheritance and
files, and dimension groups as fields."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from click.testing import CliRunner

from strata_lookml.cli.main import strata_cli
from strata_lookml.errors import NotFound
from strata_lookml.ir.resolver import build_resolved_graph
from strata_lookml.ir.types import IRGraph
from strata_lookml.l1.schema import SchemaFacts, enrich_schema_drift
from strata_lookml.l1.types import SchemaTable
from strata_lookml.mcp.tools import (
    strata_find_field,
    strata_impact,
    strata_object,
    strata_query_field,
    strata_validation_scope,
)


def build(root: Path, files: dict[str, str]) -> IRGraph:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return build_resolved_graph(root)


def upstreams(graph: IRGraph, view: str) -> set[str]:
    return {
        edge.target.removeprefix("physical_table:")
        for edge in graph.edges
        if edge.relation == "pdt→upstream" and edge.source == f"pdt:{view}"
    }


def explores(graph: IRGraph, *changed: str) -> list[str]:
    scope = strata_validation_scope(graph, list(changed))
    assert scope["unmatched"] == []
    return [f"{item['model']}.{item['explore']}" for item in scope["explores"]]


# --- tables come from the SQL a derived table runs -------------------------------------------


def test_a_table_on_the_line_after_from_is_an_upstream(tmp_path):
    graph = build(
        tmp_path,
        {
            "m.model.lkml": "explore: rollup {}\n",
            "rollup.view.lkml": """view: rollup {
  derived_table: {
    sql:
      WITH prep AS
      (SELECT id FROM shop.first)
      SELECT p.id FROM
        shop.second AS x JOIN prep p ON p.id = x.id ;;
  }
}
""",
        },
    )

    # `prep` is a WITH name whose bracket starts on the next line, not a table.
    assert upstreams(graph, "rollup") == {"shop.first", "shop.second"}
    assert strata_impact(graph, "shop.second")["explores"] == ["m.rollup"]


def test_only_the_sql_that_fills_a_derived_table_names_its_upstreams(tmp_path):
    graph = build(
        tmp_path,
        {
            "views.view.lkml": """view: triggered {
  derived_table: {
    sql: SELECT EXTRACT(DAY FROM
      created_at), TRIM(LEADING '0' FROM code) FROM shop.orders (NOLOCK), UNNEST(items) JOIN
      UNNEST(tags) ON TRUE ;;
    sql_trigger_value: SELECT MAX(id) FROM shop.trigger_log ;;
  }
}
view: stepped {
  derived_table: {
    create_process: {
      sql_step: CREATE TABLE x AS SELECT * FROM shop.step_one ;;
      sql_step: INSERT INTO x SELECT * FROM shop.step_two ;;
    }
  }
}
view: created {
  derived_table: { sql_create: CREATE TABLE y AS SELECT * FROM shop.source ;; }
}
view: native {
  derived_table: { explore_source: orders { column: id { field: orders.id } } }
}
""",
        },
    )

    assert upstreams(graph, "triggered") == {"shop.orders"}
    assert upstreams(graph, "stepped") == {"shop.step_one", "shop.step_two"}
    assert upstreams(graph, "created") == {"shop.source"}
    assert upstreams(graph, "native") == set()


# --- scope -----------------------------------------------------------------------------------

SCOPE_REPO = {
    "models/shop.model.lkml": """connection: "wh"
explore: leaf {}
explore: other {}
""",
    "models/second.model.lkml": """connection: "wh"
explore: base_x { from: other }
explore: child_x { extends: [base_x] }
""",
    "views/shared.view.lkml": """view: root {
  sql_table_name: shop.root ;;
  dimension: id {}
}
view: unrelated { sql_table_name: shop.unrelated ;; }
""",
    "views/leaf.view.lkml": """view: leaf {
  extends: [root]
  sql_table_name: shop.leaf ;;
}
""",
    "views/leaf_extra.view.lkml": "view: +leaf { dimension: note {} }\n",
    "views/other.view.lkml": "view: other { sql_table_name: shop.other ;; }\n",
}


def test_a_changed_view_reaches_the_explores_over_views_that_extend_it(tmp_path):
    graph = build(tmp_path, SCOPE_REPO)

    scope = strata_validation_scope(graph, ["view:root"])

    assert scope["explores"] == [
        {
            "model": "shop",
            "explore": "leaf",
            "impacted_views": ["root"],
            "changed_inputs": ["view:root"],
        }
    ]


def test_a_changed_table_reaches_only_the_explores_that_read_it(tmp_path):
    graph = build(tmp_path, SCOPE_REPO)

    # `leaf` extends `root` but reads a table of its own.
    assert explores(graph, "table:shop.root") == []
    assert strata_impact(graph, "shop.root")["explores"] == []
    assert explores(graph, "table:shop.leaf") == ["shop.leaf"]


@pytest.mark.parametrize(
    "path",
    [
        "views/leaf_extra.view.lkml",
        "leaf_extra.view.lkml",
        "./views/leaf_extra.view.lkml",
        "{above}/views/leaf_extra.view.lkml",
        "{root}/views/leaf_extra.view.lkml",
    ],
)
def test_a_refinement_file_changes_the_view_it_refines(tmp_path, path):
    graph = build(tmp_path, SCOPE_REPO)

    path = path.format(above=f"{tmp_path.parent.name}/{tmp_path.name}", root=tmp_path)
    scope = strata_validation_scope(graph, [path])

    assert scope["changed"] == [{"kind": "view", "name": "leaf"}]
    assert [item["explore"] for item in scope["explores"]] == ["leaf"]


def test_a_file_changes_every_view_in_it_whatever_the_file_is_called(tmp_path):
    graph = build(tmp_path, SCOPE_REPO)

    scope = strata_validation_scope(graph, ["views/shared.view.lkml", "view:root"])

    assert scope["changed"] == [
        {"kind": "view", "name": "root"},
        {"kind": "view", "name": "unrelated"},
    ]
    assert [item["explore"] for item in scope["explores"]] == ["leaf"]


def test_a_path_that_names_one_file_exactly_is_not_every_file_of_that_name(tmp_path):
    graph = build(
        tmp_path,
        {
            "m.model.lkml": "explore: a {}\nexplore: b {}\n",
            "v.view.lkml": "view: a {}\n",
            "sub/v.view.lkml": "view: b {}\n",
        },
    )

    assert explores(graph, "v.view.lkml") == ["m.a"]
    assert explores(graph, "sub/v.view.lkml") == ["m.b"]
    # Not in the graph: another file of that name says nothing about it.
    gone = strata_validation_scope(graph, ["other/v.view.lkml"])
    assert gone["unmatched"] == [{"kind": "view", "name": "v"}]


def test_explores_and_model_files_are_accepted(tmp_path):
    graph = build(tmp_path, SCOPE_REPO)

    assert explores(graph, "explore:leaf") == ["shop.leaf"]
    assert explores(graph, "explore:shop.leaf") == ["shop.leaf"]
    # An explore that extends the changed one changes with it.
    assert explores(graph, "explore:second.base_x") == ["second.base_x", "second.child_x"]
    assert explores(graph, "models/shop.model.lkml") == ["shop.leaf", "shop.other"]
    assert explores(graph, "model:second") == ["second.base_x", "second.child_x"]
    missing = strata_validation_scope(graph, ["explore:nope", "model:nope", "gone.view.lkml"])
    assert missing["unmatched"] == [
        {"kind": "explore", "name": "nope"},
        {"kind": "model", "name": "nope"},
        {"kind": "view", "name": "gone"},
    ]


def test_the_pr_comment_covers_model_and_explore_files(tmp_path):
    build(tmp_path, SCOPE_REPO)
    script = Path(__file__).resolve().parents[1] / "scripts" / "pr_comment.py"

    result = subprocess.run(
        [sys.executable, str(script), "--repo", str(tmp_path), "--dry-run"]
        + ["--changed", "models/shop.model.lkml", "views/leaf_extra.view.lkml"],
        capture_output=True,
        text=True,
        check=True,
    )

    assert "| `models/shop.model.lkml` | `model:shop` | 2 |" in result.stdout
    assert "| `views/leaf_extra.view.lkml` | `leaf` | 1 |" in result.stdout
    assert "- `shop.other` — via `model:shop`" in result.stdout


# --- dimension groups ------------------------------------------------------------------------

EVENTS = {
    "m.model.lkml": "explore: events {}\n",
    "events.view.lkml": """view: events {
  sql_table_name: shop.events ;;
  dimension_group: sent {
    type: time
    timeframes: [raw, date, week]
    sql: ${TABLE}.sent_ts ;;
  }
  dimension_group: first_seen { sql: ${TABLE}.seen_ts ;; }
  dimension_group: to_reply {
    type: duration
    intervals: [hour, day]
    sql_start: ${TABLE}.asked_ts ;;
    sql_end: ${TABLE}.replied_ts ;;
  }
}
""",
}


def test_a_dimension_group_is_a_field(tmp_path):
    graph = build(tmp_path, EVENTS)

    group = strata_query_field(graph, "events", "sent")

    assert group["type"] == "time"
    assert group["sql"] == "${TABLE}.sent_ts"
    assert group["dimension_group"] == "sent"
    assert group["fields"] == ["sent_raw", "sent_date", "sent_week"]
    assert strata_impact(graph, "shop.events")["fields"] == [
        "events.first_seen",
        "events.sent",
        "events.to_reply",
    ]


@pytest.mark.parametrize(
    ("field", "group"),
    [
        ("sent_date", "sent"),
        ("first_seen_day_of_week", "first_seen"),  # no `timeframes`: every one is made
        ("hours_to_reply", "to_reply"),
    ],
)
def test_the_fields_a_group_makes_find_the_group(tmp_path, field, group):
    graph = build(tmp_path, EVENTS)

    assert strata_query_field(graph, "events", field)["dimension_group"] == group
    assert strata_object(graph, "field", f"events.{field}")["name"] == f"events.{group}"
    assert [m["field"] for m in strata_find_field(graph, f"events.{field}")["matches"]] == [group]


@pytest.mark.parametrize("field", ["sent_year", "sent_", "date_sent", "minutes_to_reply"])
def test_a_field_the_group_does_not_make_is_not_found(tmp_path, field):
    graph = build(tmp_path, EVENTS)

    with pytest.raises(NotFound):
        strata_query_field(graph, "events", field)


def test_a_fragment_does_not_find_every_group_by_what_it_makes(tmp_path):
    graph = build(tmp_path, EVENTS)

    assert strata_find_field(graph, "week")["matches"] == []
    assert [m["field"] for m in strata_find_field(graph, "sent_week")["matches"]] == ["sent"]


def test_find_field_can_ask_for_dimension_groups(tmp_path):
    build(tmp_path, EVENTS)

    result = CliRunner().invoke(
        strata_cli,
        ["query", "find-field", "replied_ts", "--kind", "dimension_group", "--repo", str(tmp_path)],
    )

    assert result.exit_code == 0, result.output
    matches = json.loads(result.output)["matches"]
    assert [(m["field"], m["type"]) for m in matches] == [("to_reply", "dimension_group")]


def test_schema_drift_reads_dimension_group_columns(tmp_path):
    graph = build(tmp_path, EVENTS)

    enrich_schema_drift(graph, SchemaFacts([SchemaTable("shop.events", ["seen_ts", "asked_ts"])]))

    drift = graph.metadata["l1"]["schema_drift"]
    assert [(item["field"], item["column"]) for item in drift] == [
        ("events.to_reply", "replied_ts"),
        ("events.sent", "sent_ts"),
    ]


def test_a_child_view_overrides_part_of_an_inherited_group(tmp_path):
    graph = build(
        tmp_path,
        {
            **EVENTS,
            "child.view.lkml": """view: child {
  extends: [events]
  dimension_group: sent { timeframes: [month] }
}
""",
        },
    )

    child = strata_query_field(graph, "child", "sent_month")
    assert child["sql"] == "${TABLE}.sent_ts"
    assert child["type"] == "time"


@pytest.mark.parametrize("hint", ["(NOLOCK)", "(updlock, index(ix))", "WITH (NOLOCK)"])
def test_a_table_hint_does_not_turn_a_table_into_a_function(tmp_path, hint):
    sql = f"SELECT * FROM orders {hint} JOIN UNNEST(tags) ON TRUE"
    graph = build(tmp_path, {"v.view.lkml": f"view: v {{ derived_table: {{ sql: {sql} ;; }} }}\n"})

    assert upstreams(graph, "v") == {"orders"}


def test_a_changed_explore_reaches_one_that_extends_it_from_another_model(tmp_path):
    graph = build(
        tmp_path,
        {
            "a.model.lkml": "explore: shared {}\nexplore: both {}\n",
            "b.model.lkml": "explore: child { extends: [shared] view_name: shared }\n"
            "explore: both {}\nexplore: own { extends: [both] view_name: shared }\n",
            "v.view.lkml": "view: shared {}\nview: both {}\n",
        },
    )

    def scope(changed):
        found = strata_validation_scope(graph, [changed])["explores"]
        return sorted(f"{item['model']}.{item['explore']}" for item in found)

    assert scope("explore:a.shared") == ["a.shared", "b.child"]
    # `own` extends the `both` of its own model, not this one.
    assert scope("explore:a.both") == ["a.both"]
