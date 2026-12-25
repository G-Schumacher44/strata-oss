"""A check that did not run is never shown as a check that found nothing."""

import json
import subprocess
from pathlib import Path

import pytest
from click.testing import CliRunner

from strata_lookml.cli.main import strata_cli
from strata_lookml.errors import InvalidInput
from strata_lookml.gate import evaluate_gate, finding_records, load_baseline, write_baseline
from strata_lookml.l1.coverage import finding_gaps
from strata_lookml.l1.fixtures import load_usage_facts
from strata_lookml.mcp.tools import pdt_costs_envelope, strata_usage_summary
from strata_lookml.outputs import build_artifacts
from strata_lookml.outputs.notifications import build_slack_payload
from strata_lookml.pipeline import build_graph
from strata_lookml.triage import TriageStore, triage_rows

FIXTURES = Path(__file__).parent / "fixtures"
MONO = Path(__file__).parent / "lookml" / "enterprise_mono"

ONE_ORPHAN = {
    "m.model.lkml": 'connection: "c"\ninclude: "*.view.lkml"\nexplore: orders {}\n',
    "v.view.lkml": "view: orders { sql_table_name: s.orders ;; }\nview: lonely {}\n",
}
USED = {"explore_usage": [{"model": "m", "explore": "orders", "query_count": 9}]}


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))


def _repo(tmp_path, files):
    root = tmp_path / "repo"
    root.mkdir()
    for name, text in files.items():
        (root / name).write_text(text, encoding="utf-8")
    return root


def _facts(tmp_path, data, name="usage.json"):
    path = tmp_path / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _strata(*args):
    return CliRunner().invoke(strata_cli, [str(a) for a in args])


# ── no facts at all: every first run ─────────────────────────────────────────


def test_findings_without_facts_lists_unused_views_and_names_the_skipped_checks(tmp_path):
    repo = _repo(tmp_path, ONE_ORPHAN)

    result = _strata("findings", "--repo", repo, "--format", "lines")
    assert result.exit_code == 0, result.output
    assert result.stdout.startswith("v.view.lkml:2: [orphan-view] lonely")
    assert "(dead:view:lonely)" in result.stdout
    assert (
        "Not checked: dead-code, unused-pdt, zombie-pdt (no usage facts); drift (no schema facts)"
        in result.stderr
    )

    check = json.loads(_strata("check", "--repo", repo, "--json").stdout)
    assert check["counts"] == {
        "integrity": 0,
        "orphan-view": 1,
        "unresolved": 0,
        "dead-code": None,
        "unused-pdt": None,
        "zombie-pdt": None,
        "drift": None,
    }
    assert _strata("check", "--repo", repo, "--fail-on", "orphan-view").exit_code == 1


def test_an_unused_view_is_one_finding_with_or_without_usage_facts(tmp_path):
    repo = _repo(tmp_path, ONE_ORPHAN)
    usage = _facts(tmp_path, {**USED, "content_references": []})
    bare, enriched = build_graph(repo), build_graph(repo, usage)

    assert [(r["category"], r["id"]) for r in finding_records(bare)] == [
        ("orphan-view", "dead:view:lonely")
    ]
    assert [(r["category"], r["id"]) for r in finding_records(enriched)] == [
        ("dead-code", "dead:view:lonely")
    ]
    assert "orphan-view" not in evaluate_gate(enriched, set())["counts"]
    failures = evaluate_gate(enriched, {"orphan-view", "dead-code"})["failures"]
    assert [f["id"] for f in failures] == ["dead:view:lonely"]
    assert not evaluate_gate(enriched, {"orphan-view"})["passed"]

    # A baseline written without usage facts still covers the view once they are loaded.
    write_baseline(bare, tmp_path / "baseline.json")
    known = load_baseline(tmp_path / "baseline.json")
    assert known == {"orphan-view": {"dead:view:lonely"}, "unresolved": set()}
    result = evaluate_gate(enriched, {"dead-code"}, known)
    assert (result["passed"], result["stale_baseline_ids"]) == (True, [])
    assert evaluate_gate(bare, {"orphan-view"}, {"dead-code": {"dead:view:lonely"}})["passed"]


def test_artifacts_of_a_check_that_did_not_run_are_null_not_empty(tmp_path):
    artifacts = build_artifacts(build_graph(_repo(tmp_path, ONE_ORPHAN)))

    for name in ("dead_code_register", "pdt_ledger", "schema_drift", "cleanup_roadmap"):
        assert artifacts[name] is None, name
    assert artifacts["usage_summary"]["not_checked"]["drift"] == "no schema facts"
    assert (
        "not checked dead-code, not checked schema-drift, not checked PDT cost"
        in (build_slack_payload(artifacts)["text"])
    )


def test_diff_names_the_skipped_checks(lookml_git_repo):
    result = _strata("diff", "HEAD", "--repo", lookml_git_repo)
    assert result.exit_code == 0, result.output
    assert "Not checked: dead-code" in result.stderr
    report = json.loads(_strata("diff", "HEAD", "--repo", lookml_git_repo, "--json").stdout)
    assert report["not_checked"]["dead-code"] == "no usage facts"


def test_diff_does_not_call_a_finding_fixed_because_it_is_no_longer_checked(
    lookml_git_repo, tmp_path
):
    view = lookml_git_repo / "v.view.lkml"
    view.write_text(view.read_text() + "view: child { extends: [typo] }\n")
    model = lookml_git_repo / "m.model.lkml"
    model.write_text(model.read_text() + "explore: child { join: nowhere {} }\n")
    _git(lookml_git_repo, "add", ".")
    _git(lookml_git_repo, "commit", "-qm", "two undeclared names")
    model.write_text('include: "//hub/other.view"\n' + model.read_text())

    usage = _facts(tmp_path, USED)
    args = ("diff", "HEAD", "--repo", lookml_git_repo, "--usage-fixture", usage)
    report = json.loads(_strata(*args, "--json").stdout)

    assert report["fixed"] == []
    assert "unresolved" in report["not_checked"]
    assert len(report["notes"]) == 2
    text = _strata(*args)
    assert "NOTE dead-code covers unused views only" in text.stderr


@pytest.fixture
def lookml_git_repo(tmp_path):
    repo = _repo(tmp_path, ONE_ORPHAN)
    for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "x"]):
        _git(repo, *args)
    return repo


def _git(repo, *args):
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run(["git", *identity, *args], cwd=repo, check=True)


# ── usage facts with a slip in them ──────────────────────────────────────────


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({"explores_usage": [], "content_references": []}, 'is it "explore_usage"?'),
        ({**USED, "content_reference": []}, 'is it "content_references"?'),
        ({"content_references": []}, '"explore_usage" is missing'),
        ([], "the top level must be an object"),
        ({"explore_usage": {}}, '"explore_usage" must be a list'),
        ({"explore_usage": ["m.orders"]}, "explore_usage[0] must be an object"),
        (
            {"explore_usage": [{"model": "m", "explore": "orders"}]},
            'explore_usage[0] needs a whole number "query_count"',
        ),
        (
            {"explore_usage": [{"model": "m", "explore": "orders", "query_count": "5"}]},
            'explore_usage[0] needs a whole number "query_count"',
        ),
        ({**USED, "pdt_builds": [{"view": "v"}]}, 'needs a whole number "build_count"'),
    ],
)
def test_malformed_usage_facts_say_what_is_wrong(tmp_path, data, message):
    with pytest.raises(InvalidInput) as error:
        load_usage_facts(_facts(tmp_path, data))
    assert message in str(error.value)


def test_unreadable_facts_files_are_errors_not_tracebacks(tmp_path):
    repo = _repo(tmp_path, ONE_ORPHAN)
    (tmp_path / "broken.json").write_text("{")

    for option in ("--usage-fixture", "--schema-fixture"):
        for name in ("absent.json", "broken.json"):
            result = _strata("check", "--repo", repo, option, tmp_path / name)
            assert result.exit_code == 1
            assert result.stderr.startswith("Error: "), result.stderr


def test_a_build_row_may_leave_out_when_it_was_last_built(tmp_path):
    row = {"view": "v", "build_count": 1, "bytes_processed": 2, "estimated_cost_usd": 0.5}
    facts = load_usage_facts(_facts(tmp_path, {**USED, "pdt_builds": [row], "generated_at": "x"}))
    assert facts["pdt_builds"][0].last_built_at is None
    assert facts["content_references"] is None


def test_whole_floats_and_numeric_ids_from_an_export_are_accepted(tmp_path):
    usage = {"model": "m", "explore": "orders", "query_count": 9.0}
    content = {"content_id": 42, "content_type": "look", "model": "m", "explore": "orders"}
    build = {"view": "v", "build_count": 1, "bytes_processed": 1.2e9, "estimated_cost_usd": 1}
    facts = load_usage_facts(
        _facts(
            tmp_path,
            {"explore_usage": [usage], "content_references": [content], "pdt_builds": [build]},
        )
    )

    assert repr(facts["explore_usage"][0].query_count) == "9"
    assert facts["content_references"][0].content_id == "42"
    assert repr(facts["pdt_builds"][0].bytes_processed) == "1200000000"


def test_leaving_out_content_references_is_not_a_clean_result(tmp_path):
    full = json.loads((FIXTURES / "enterprise_usage_facts.json").read_text(encoding="utf-8"))
    everything = build_graph(MONO, _facts(tmp_path, full))
    del full["content_references"]
    partial = build_graph(MONO, _facts(tmp_path, full))

    # The demo has dead explores and zombie PDTs; without content facts neither is checked.
    counts = evaluate_gate(everything, set())["counts"]
    assert counts["dead-code"] and counts["zombie-pdt"]
    result = evaluate_gate(partial, set())
    assert result["counts"]["zombie-pdt"] is None
    assert result["counts"]["unused-pdt"] is not None
    assert "explores were not checked" in result["notes"][0]

    # So a known dead explore that is no longer listed is neither fixed nor stale.
    known = {"dead-code": {"dead:explore:em_legacy_v2.dead_finance_v2"}}
    assert evaluate_gate(partial, set(), known)["stale_baseline_ids"] == []
    store = TriageStore.open(MONO, partial)
    assert [r.status for r in triage_rows(partial, known, store) if r.id in known["dead-code"]] == [
        "not_checked"
    ]

    refused = _strata(
        "check", "--repo", MONO, "--usage-fixture", tmp_path / "usage.json", "--fail-on", "all"
    )
    assert refused.exit_code == 2


def test_missing_build_facts_leave_the_pdt_checks_unchecked(tmp_path):
    graph = build_graph(
        _repo(tmp_path, ONE_ORPHAN), _facts(tmp_path, {**USED, "content_references": []})
    )
    assert finding_gaps(graph)["unused-pdt"] == "the usage facts have no pdt_builds"
    assert "not checked PDT cost" in build_slack_payload(build_artifacts(graph))["text"]
    costs = pdt_costs_envelope(graph)
    assert (costs["usage_checked"], costs["builds_checked"]) == (True, False)
    assert "pdt_builds" in costs["hint"]
    assert "pdt_builds" in strata_usage_summary(graph)["hint"]
    # Nothing to clean up is only a result when every check ran.
    assert build_artifacts(graph)["cleanup_roadmap"] is not None  # the unused view
    clean = {**ONE_ORPHAN, "v.view.lkml": "view: orders { sql_table_name: s.orders ;; }\n"}
    for name, text in clean.items():
        (tmp_path / "repo" / name).write_text(text)
    graph = build_graph(tmp_path / "repo", tmp_path / "usage.json")
    assert build_artifacts(graph)["cleanup_roadmap"] is None


# ── names that are not declared in the repo ──────────────────────────────────

NAMES = {
    "m.model.lkml": 'connection: "c"\ninclude: "*.view.lkml"\n'
    "explore: v {\n  join: typo_view {}\n}\nexplore: ghost {}\nexplore: named { view_name: v }\n"
    "explore: template { extension: required }\n",
    "v.view.lkml": "view: v {}\n\nview: +absent {\n  dimension: extra {}\n}\n",
}


def test_an_undeclared_name_is_a_finding(tmp_path):
    repo = _repo(tmp_path, NAMES)

    rows = json.loads(_strata("findings", "--repo", repo, "--format", "json").stdout)
    assert [(r["category"], r["message"], r["source_file"], r["source_line"]) for r in rows] == [
        (
            "unresolved",
            "explore m.ghost is based on view ghost, which is not declared",
            "m.model.lkml",
            6,
        ),
        (
            "unresolved",
            "explore m.v joins view typo_view, which is not declared",
            "m.model.lkml",
            3,
        ),
        ("unresolved", "v.view.lkml refines view absent, which is not declared", "v.view.lkml", 3),
    ]
    assert _strata("check", "--repo", repo).exit_code == 0
    assert _strata("check", "--repo", repo, "--fail-on", "unresolved").exit_code == 1


def test_a_name_that_an_imported_project_may_declare_is_not_loaded_not_a_failure(tmp_path):
    files = {
        "m.model.lkml": 'connection: "c"\ninclude: "//hub/base.view"\ninclude: "*.view.lkml"\n'
        "explore: v {}\nexplore: hub_explore { join: hub_view {} }\n",
        "v.view.lkml": "view: v {\n  extends: [base]\n}\nview: +hub_view {}\n",
    }
    repo = _repo(tmp_path, files)

    result = _strata("check", "--repo", repo, "--json")
    assert result.exit_code == 0, result.output
    report = json.loads(result.stdout)
    assert (report["counts"]["integrity"], report["counts"]["unresolved"]) == (0, None)
    assert report["notes"] == [
        "4 name(s) are not in this repo and may come from the imported project(s) hub, which "
        "Strata does not load: extends targets (1), explore base views (1), joined views (1), "
        "refined views or explores (1) (`strata outputs` lists them in not_loaded.json)"
    ]
    listed = build_artifacts(build_graph(repo))["not_loaded"]
    assert [(i["name"], i["source_file"], i["source_line"]) for i in listed] == [
        ("base", "v.view.lkml", 1),
        ("hub_explore", "m.model.lkml", 5),
        ("hub_view", "m.model.lkml", 5),
        ("hub_view", "v.view.lkml", 4),
    ]

    # `--fail-on all` has to stay usable in a repo that always has an import.
    assert _strata("check", "--repo", repo, "--fail-on", "unresolved").exit_code == 0

    # Without the import the same missing parent still fails the gate.
    (repo / "m.model.lkml").write_text(files["m.model.lkml"].replace("//hub/", "/hub/"))
    assert _strata("check", "--repo", repo).exit_code == 1


def test_every_explore_that_extends_a_missing_one_is_listed(tmp_path):
    repo = _repo(
        tmp_path,
        {
            "m.model.lkml": 'include: "//hub/base.explore"\n'
            "explore: a { extends: [hub] view_name: v }\nexplore: b { extends: [hub] view_name: v }\n",
            "v.view.lkml": "view: v {}\n",
        },
    )

    listed = build_artifacts(build_graph(repo))["not_loaded"]
    assert [(i["used_by"], i["source_line"]) for i in listed] == [
        ("explore:m:a", 2),
        ("explore:m:b", 3),
    ]


def test_an_acknowledged_missing_parent_is_not_fixed_by_adding_an_import(tmp_path):
    files = {
        "m.model.lkml": 'include: "*.view.lkml"\nexplore: v {}\n',
        "v.view.lkml": "view: v { extends: [base] }\n",
    }
    repo = _repo(tmp_path, files)
    failure = "resolution:view:missing_extends_target:base"
    TriageStore.open(repo, build_graph(repo)).acknowledge([failure])

    (repo / "m.model.lkml").write_text('include: "//hub/x.view"\n' + files["m.model.lkml"])
    graph = build_graph(repo)
    store = TriageStore.open(repo, graph)
    assert {r.id: r.status for r in triage_rows(graph, None, store)}[failure] == "not_checked"
    assert "first_absent_at" not in store.observe()["ids"][failure]


def test_a_refinement_of_another_models_explore_is_unresolved(tmp_path):
    repo = _repo(
        tmp_path,
        {
            "a.model.lkml": 'include: "*.view.lkml"\nexplore: orders {}\n',
            "b.model.lkml": 'include: "*.view.lkml"\nexplore: +orders { label: "B" }\n',
            "v.view.lkml": "view: orders {}\n",
        },
    )

    assert [(u["relation"], u["source_file"]) for u in _unresolved(repo)] == [
        ("refinement", "b.model.lkml")
    ]


def test_an_import_in_one_model_does_not_excuse_a_missing_name_elsewhere(tmp_path):
    repo = _repo(
        tmp_path,
        {
            "a.model.lkml": 'include: "//hub/x.view"\ninclude: "a.view.lkml"\n'
            "explore: a { join: hub_view {} }\n",
            "a.view.lkml": "view: a { extends: [hub_base] }\n",
            "b.model.lkml": 'include: "b.view.lkml"\nexplore: b { join: lost {} }\n',
            "b.view.lkml": "view: b { extends: [typo_b] }\n",
            "loose.view.lkml": "view: loose { extends: [typo_loose] }\n",
        },
    )

    graph = build_graph(repo)
    failures = [r["id"] for r in finding_records(graph) if r["category"] == "integrity"]
    assert failures == [
        "resolution:view:missing_extends_target:typo_b",
        "resolution:view:missing_extends_target:typo_loose",
    ]
    report = json.loads(_strata("check", "--repo", repo, "--json").stdout)
    assert report["counts"]["unresolved"] == 1
    assert "2 name(s) are not in this repo" in report["notes"][0]
    assert [u["name"] for u in graph.metadata["unresolved"]] == ["lost"]
    assert [u["name"] for u in graph.metadata["not_loaded"]] == ["hub_base", "hub_view"]
    assert _strata("check", "--repo", repo, "--fail-on", "unresolved").exit_code == 1


def test_a_baselined_name_that_is_now_not_loaded_is_not_stale(tmp_path):
    files = {
        "a.model.lkml": 'include: "v.view.lkml"\nexplore: v { join: hub_view {} }\n',
        "b.model.lkml": 'include: "v.view.lkml"\nexplore: v { join: lost {} }\n',
        "v.view.lkml": "view: v {}\n",
    }
    repo = _repo(tmp_path, files)
    path = tmp_path / "baseline.json"
    write_baseline(build_graph(repo), path)

    (repo / "a.model.lkml").write_text('include: "//hub/x.view"\n' + files["a.model.lkml"])
    result = evaluate_gate(build_graph(repo), {"unresolved"}, load_baseline(path))
    assert (result["passed"], result["counts"]["unresolved"]) == (True, 1)
    assert result["stale_baseline_ids"] == []


def _unresolved(repo):
    return build_graph(repo).metadata["unresolved"]


def test_asking_for_orphan_views_with_usage_facts_says_where_they_went(tmp_path):
    repo, usage = _repo(tmp_path, ONE_ORPHAN), _facts(tmp_path, USED)

    result = _strata(
        "findings", "--repo", repo, "--usage-fixture", usage, "--category", "orphan-view"
    )
    assert "unused views are in the dead-code category" in result.stderr
