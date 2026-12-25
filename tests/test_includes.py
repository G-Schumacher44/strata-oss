"""Explores declared outside a model file belong to the models that include that file."""

import json

import pytest
from click.testing import CliRunner

from strata_lookml.cli.main import strata_cli
from strata_lookml.gate import evaluate_gate
from strata_lookml.ir.includes import _matches, files_by_model
from strata_lookml.ir.resolver import build_resolved_graph
from strata_lookml.links import object_path
from strata_lookml.pipeline import build_graph
from strata_lookml.workbench.graph import build_graph_data


def _repo(root, files):
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def _usage(path, queries, builds=()):
    path.write_text(
        json.dumps(
            {
                "explore_usage": [
                    {"model": m, "explore": e, "query_count": n} for m, e, n in queries
                ],
                "content_references": [],
                "pdt_builds": [
                    {
                        "view": view,
                        "build_count": 30,
                        "last_built_at": "2026-12-01T00:00:00Z",
                        "bytes_processed": 1,
                        "estimated_cost_usd": 700.0,
                    }
                    for view in builds
                ],
            }
        )
    )
    return path


def _explores(graph):
    return sorted(node.id for node in graph.nodes_by_kind("explore"))


PATHS = [
    "a/m.view.lkml",
    "a/x/deep.view.lkml",
    "views/orders.view.lkml",
    "views/orders.explore.lkml",
    "views/sub/items.view.lkml",
]


@pytest.mark.parametrize(
    ("pattern", "source", "expected"),
    [
        ("/views/orders.view.lkml", "a/m.model.lkml", ["views/orders.view.lkml"]),
        ("/views/orders.view", "a/m.model.lkml", ["views/orders.view.lkml"]),
        ("m.view", "a/m.model.lkml", ["a/m.view.lkml"]),
        ("../views/orders.view", "a/m.model.lkml", ["views/orders.view.lkml"]),
        ("orders.view", "a/m.model.lkml", []),
        ("/views/*.view", "a/m.model.lkml", ["views/orders.view.lkml"]),
        (
            "/views/orders.*",
            "a/m.model.lkml",
            ["views/orders.explore.lkml", "views/orders.view.lkml"],
        ),
        (
            "/**/*.view.lkml",
            "a/m.model.lkml",
            [
                "a/m.view.lkml",
                "a/x/deep.view.lkml",
                "views/orders.view.lkml",
                "views/sub/items.view.lkml",
            ],
        ),
        ("/views/**/items.view", "a/m.model.lkml", ["views/sub/items.view.lkml"]),
        # A repo of several projects: `/` is the project's root, not the repo's.
        ("/x/deep.view", "a/models/m.model.lkml", ["a/x/deep.view.lkml"]),
        ("//hub/views/orders.view", "a/m.model.lkml", []),
        ("../../outside.view", "a/m.model.lkml", []),
    ],
)
def test_include_patterns(pattern, source, expected):
    assert _matches(pattern, source, PATHS) == expected


def test_nested_includes_come_before_the_file_that_holds_them():
    def parsed(path, *include):
        kind = "model" if path.endswith(".model.lkml") else "lookml"
        return {"path": path, "file_type": kind, "properties": {"include": list(include)}}

    files = [
        parsed("m.model.lkml", "/b.explore", "/c.view"),
        parsed("n.model.lkml", "/m.model"),
        parsed("a.view.lkml", "/b.explore"),  # a cycle: b includes a, a includes b
        parsed("b.explore.lkml", "/a.view"),
        parsed("c.view.lkml"),
    ]

    assert files_by_model(files) == {
        "m.model.lkml": ["a.view.lkml", "b.explore.lkml", "c.view.lkml"],
        "n.model.lkml": [],
    }


def test_an_explore_in_an_included_file_has_its_models_usage(tmp_path):
    repo = _repo(
        tmp_path / "repo",
        {
            "wh.model.lkml": 'connection: "c"\ninclude: "/views/*.view"\ninclude: "/e/*.explore"\n',
            "e/stock.explore.lkml": "explore: stock {}\n",
            "views/stock.view.lkml": "view: stock {\n  derived_table: { sql: SELECT 1 AS id ;; }\n}\n"
            "explore: in_view_file { from: stock }\n",
        },
    )
    usage = _usage(
        tmp_path / "u.json", [("wh", "stock", 250), ("wh", "in_view_file", 9)], ["stock"]
    )

    graph = build_graph(repo, usage)

    assert _explores(graph) == ["explore:wh:in_view_file", "explore:wh:stock"]
    assert graph.nodes["explore:wh:stock"].source_file == "e/stock.explore.lkml"
    assert object_path("explore:wh:stock") == "/explore/wh.stock"
    assert graph.metadata["l1"]["dead_code"] == []
    ledger = graph.metadata["l1"]["pdt_ledger"]
    assert [(r["status"], r["used_by_explores"]) for r in ledger] == [
        ("used", ["wh.in_view_file", "wh.stock"])
    ]
    assert evaluate_gate(graph, set())["notes"] == []


def test_each_including_model_gets_its_own_explore_and_refinements(tmp_path):
    repo = _repo(
        tmp_path / "repo",
        {
            "a.model.lkml": 'include: "/shared.explore"\ninclude: "/only_a.explore"\n'
            "explore: +orders { join: in_a_model {} }\n",
            "b.model.lkml": 'include: "/shared.explore"\n',
            "shared.explore.lkml": "explore: orders { join: accounts {} }\n",
            "only_a.explore.lkml": "explore: +orders { join: from_a_file {} }\n",
        },
    )
    usage = _usage(tmp_path / "u.json", [("a", "orders", 5)])

    graph = build_graph(repo, usage)

    joins = {
        node.id: [join["name"] for join in node.attrs["joins"]]
        for node in graph.nodes_by_kind("explore")
    }
    assert joins == {
        "explore:a:orders": ["accounts", "from_a_file", "in_a_model"],
        "explore:b:orders": ["accounts"],
    }
    assert [r["id"] for r in graph.metadata["l1"]["dead_code"]] == ["dead:explore:b.orders"]


def test_an_explore_no_model_includes_is_not_checked_rather_than_dead(tmp_path):
    # `e` is also declared by a model: the gate used to stop on "explore name is ambiguous".
    repo = _repo(
        tmp_path / "repo",
        {
            "m.model.lkml": 'include: "/e.view"\nexplore: e {}\n',
            "e.view.lkml": "view: e {}\nview: spare {}\n",
            "attic/e.explore.lkml": "explore: e { join: spare {} }\n",
        },
    )
    usage = _usage(tmp_path / "u.json", [("m", "e", 5)])

    graph = build_resolved_graph(repo)
    assert _explores(graph) == ["explore::e", "explore:m:e"]

    result = CliRunner().invoke(
        strata_cli, ["check", "--repo", str(repo), "--usage-fixture", str(usage), "--json"]
    )
    assert result.exit_code == 0, result.output
    report = json.loads(result.stdout)
    assert report["counts"]["dead-code"] == 0
    assert report["notes"] == [
        "usage not checked for 1 explore(s) in files no model includes, nor for what only they "
        "use: e (attic/e.explore.lkml)"
    ]
    text = CliRunner().invoke(
        strata_cli, ["check", "--repo", str(repo), "--usage-fixture", str(usage)]
    )
    assert "NOTE usage not checked for 1 explore(s)" in text.stderr


def test_a_projects_includes_stay_inside_the_project(tmp_path):
    files = {}
    for project, model, explore in (("p1", "a", "x"), ("p2", "b", "y")):
        files[f"{project}/manifest.lkml"] = f'project_name: "{project}"\n'
        files[f"{project}/{model}.model.lkml"] = 'include: "/**/*.explore"\n'
        files[f"{project}/sub/{explore}.explore.lkml"] = f"explore: {explore} {{}}\n"
    graph = build_resolved_graph(_repo(tmp_path, files))

    assert _explores(graph) == ["explore:a:x", "explore:b:y"]


def test_the_workbench_graph_shows_an_explore_no_model_includes_as_unknown(tmp_path):
    repo = _repo(
        tmp_path / "repo",
        {"m.model.lkml": "explore: a {}\n", "attic/e.explore.lkml": "explore: solo {}\n"},
    )
    graph = build_graph(str(repo), str(_usage(tmp_path / "u.json", [("m", "a", 5)])), None)

    status = {n["data"]["id"]: n["data"].get("status") for n in build_graph_data(graph)["nodes"]}
    assert (status["explore:m:a"], status["explore::solo"]) == ("active", "unknown")
