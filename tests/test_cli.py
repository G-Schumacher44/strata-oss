"""CLI smoke tests — verifies strata subcommands run and return expected output."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"
ENTERPRISE = REPO_ROOT / "tests" / "lookml" / "enterprise_mono"
ENTERPRISE_USAGE = FIXTURES / "enterprise_usage_facts.json"
ENTERPRISE_SCHEMA = FIXTURES / "enterprise_schema_facts.json"

CLI = [sys.executable, "-m", "strata_lookml.cli.main"]


def run(*args, env_extra=None):
    import os

    env = {**os.environ, **(env_extra or {})}
    return subprocess.run(
        [*CLI, *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )


# ── strata mcp validate ───────────────────────────────────────────────────────


def test_mcp_validate_passes_with_valid_repo(tmp_path):
    result = run("mcp", "validate", env_extra={"STRATA_REPO_PATH": str(FIXTURES)})
    assert result.returncode == 0, result.stderr
    assert "repo path: exists" in result.stdout
    assert "skills:" in result.stdout
    assert "chart templates:" in result.stdout


def test_mcp_validate_fails_on_missing_repo(tmp_path):
    result = run("mcp", "validate", env_extra={"STRATA_REPO_PATH": str(tmp_path / "nonexistent")})
    assert result.returncode == 1
    assert "does not exist" in result.stdout


# ── strata mcp config ─────────────────────────────────────────────────────────


def test_mcp_config_returns_json(tmp_path):
    result = run("mcp", "config", env_extra={"STRATA_REPO_PATH": str(FIXTURES)})
    assert result.returncode == 0, result.stderr
    config = json.loads(result.stdout)
    assert "repo_path" in config
    assert "skills_path" in config
    assert "bq_project" in config
    assert "cost_threshold_gb" in config
    assert config["cost_threshold_gb"] == 100.0


# ── strata query status ───────────────────────────────────────────────────────


def test_query_status_returns_ir_summary():
    result = run(
        "query",
        "status",
        env_extra={
            "STRATA_REPO_PATH": str(FIXTURES),
            "STRATA_USAGE_FIXTURE": str(FIXTURES / "usage_facts.json"),
        },
    )
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["node_counts"]["view"] == 9
    assert data["edge_count"] > 0


# ── strata query field ────────────────────────────────────────────────────────


def test_query_field_returns_field_definition():
    result = run(
        "query",
        "field",
        "customer_extended",
        "email",
        env_extra={"STRATA_REPO_PATH": str(FIXTURES)},
    )
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["type"] == "string"
    assert "sql" in data


def test_query_field_missing_returns_error():
    result = run(
        "query",
        "field",
        "nonexistent_view",
        "nonexistent_field",
        env_extra={"STRATA_REPO_PATH": str(FIXTURES)},
    )
    assert result.returncode != 0 or "not found" in result.stdout + result.stderr


# ── strata query explore ──────────────────────────────────────────────────────


def test_query_explore_returns_deps():
    result = run(
        "query",
        "explore",
        "refined_customer",
        "refined_explore",
        env_extra={"STRATA_REPO_PATH": str(FIXTURES)},
    )
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["base_view"] == "customer_extended"
    assert "joins" in data


# ── strata query orphans ──────────────────────────────────────────────────────


def test_query_orphans_returns_list():
    result = run(
        "query",
        "orphans",
        "--kind",
        "view",
        env_extra={"STRATA_REPO_PATH": str(FIXTURES)},
    )
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert isinstance(data, list)
    names = [d["name"] for d in data]
    assert "orphan_view" in names


# ── strata query impact ───────────────────────────────────────────────────────


def test_query_impact_returns_blast_radius():
    result = run(
        "query",
        "impact",
        "analytics.orders",
        env_extra={"STRATA_REPO_PATH": str(FIXTURES)},
    )
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert "views" in data
    assert "pdt_orders" in data["views"]


# ── strata query scope ────────────────────────────────────────────────────────


def test_query_scope_returns_impacted_explores():
    result = run(
        "query",
        "scope",
        "customer_extended.view.lkml",
        env_extra={"STRATA_REPO_PATH": str(FIXTURES)},
    )
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert "explores" in data
    explore_names = [e["explore"] for e in data["explores"]]
    assert "refined_customer" in explore_names


# ── strata generate-schema --dry-run ──────────────────────────────────────────


# ── strata skill ──────────────────────────────────────────────────────────────


def test_skill_list_shows_catalog():
    result = run("skill", "list")
    assert result.returncode == 0, result.stderr
    assert "lookml_ticket_navigator" in result.stdout
    assert "bq_schema_probe" in result.stdout


def test_skill_show_returns_full_procedure():
    result = run("skill", "lookml_ticket_navigator")
    assert result.returncode == 0, result.stderr
    assert "## Procedure" in result.stdout
    assert "strata_navigate" in result.stdout


def test_skill_missing_exits_nonzero():
    result = run("skill", "no_such_skill_xyz")
    assert result.returncode == 1
    assert "not found" in result.stderr


# ── strata bootstrap repo_path guard ──────────────────────────────────────────


def test_bootstrap_reprompts_on_nonexistent_repo_path(tmp_path):
    import click
    from click.testing import CliRunner

    from strata_lookml.cli.bootstrap import _prompt_repo_path

    @click.command()
    def harness():
        click.echo("RESULT=" + _prompt_repo_path("/nope/does/not/exist", str(tmp_path)))

    # enter bad path -> decline "save anyway" -> enter a valid path
    result = CliRunner().invoke(harness, input=f"/nope/does/not/exist\nn\n{tmp_path}\n")
    assert result.exit_code == 0, result.output
    assert "path does not exist" in result.output
    assert f"RESULT={tmp_path}" in result.output


def test_bootstrap_allows_saving_bad_path_when_confirmed():
    import click
    from click.testing import CliRunner

    from strata_lookml.cli.bootstrap import _prompt_repo_path

    @click.command()
    def harness():
        click.echo("RESULT=" + _prompt_repo_path("/nope/x", "/tmp"))

    # bad path -> explicitly confirm "save anyway" -> keeps it (escape hatch)
    result = CliRunner().invoke(harness, input="/nope/x\ny\n")
    assert result.exit_code == 0, result.output
    assert "RESULT=/nope/x" in result.output


def test_mcp_validate_names_repo_source(tmp_path):
    result = run("mcp", "validate", env_extra={"STRATA_REPO_PATH": str(tmp_path)})
    assert result.returncode == 1  # an empty dir exists but has no .lkml files
    assert "from STRATA_REPO_PATH env" in result.stdout


def test_mcp_validate_bad_env_path_blames_env_not_config(tmp_path):
    missing = tmp_path / "does_not_exist"
    result = run("mcp", "validate", env_extra={"STRATA_REPO_PATH": str(missing)})
    assert result.returncode == 1
    assert "repo path does not exist" in result.stdout
    # remediation must point at the winning source (env), not misdirect to the config
    assert "STRATA_REPO_PATH" in result.stdout
    assert "fix repo_path in ~/.strata/config.json" not in result.stdout


def test_generate_schema_dry_run(tmp_path):
    result = run(
        "generate-schema",
        "--repo",
        str(FIXTURES),
        "--out",
        str(tmp_path / "schema_facts.json"),
        "--dry-run",
    )
    assert result.returncode == 0, result.stderr
    assert "dry-run" in result.stdout.lower() or "dry" in result.stdout.lower()
    assert not (tmp_path / "schema_facts.json").exists()


def test_navigate_chart_survives_hostile_anchor(tmp_path, monkeypatch):
    # Regression: anchor was f-string-interpolated into a YAML spec, so a quote/brace/newline
    # crashed the CLI with a yaml.YAMLError traceback; it also leaked into the output filename.
    from strata_lookml.cli.query import _render_navigate_chart

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    brief = {"views": [{"name": "orders", "field_count": 3}]}
    _render_navigate_chart('proj"id: {x}\n# y/../z', brief, open_browser=False)
    out = list((home / ".strata" / "output").glob("strata_navigate_*.html"))
    assert len(out) == 1
    assert 'proj\\"id' in out[0].read_text(encoding="utf-8")


def test_clean_pycache_removal_follows_repo_not_cwd(tmp_path, monkeypatch):
    # Regression: --repo scoped strata_ir.db cleanup but __pycache__ was always swept from cwd.
    from click.testing import CliRunner

    from strata_lookml.cli.main import strata_cli

    cwd, repo = tmp_path / "cwd", tmp_path / "repo"
    (cwd / "__pycache__").mkdir(parents=True)
    (repo / "__pycache__").mkdir(parents=True)
    monkeypatch.chdir(cwd)
    result = CliRunner().invoke(strata_cli, ["clean", "--repo", str(repo)])
    assert result.exit_code == 0, result.output
    assert not (repo / "__pycache__").exists()
    assert (cwd / "__pycache__").exists()


def test_navigate_chart_writes_under_guarded_output_root(tmp_path, monkeypatch):
    # Regression: the chart went to tempfile.gettempdir() (/var/folders/... on macOS), which
    # strata_render_chart's path guard rejects. It must land under the guard's own root.
    import tempfile

    from strata_lookml.cli.query import _render_navigate_chart

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    outside = tmp_path / "var-folders"  # a non-/tmp tempdir, like macOS
    outside.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(outside))

    brief = {"views": [{"name": "orders", "field_count": 3}]}
    _render_navigate_chart("analytics.orders", brief, open_browser=False)

    assert (home / ".strata" / "output" / "strata_navigate_analytics_orders.html").exists()
    assert not list(outside.iterdir())


def test_navigate_chart_anchor_cannot_break_out_of_the_script_block(tmp_path, monkeypatch):
    # #36 review: once the spec is built as JSON, a quote-plus-"</script>" anchor parses and
    # reaches render_chart's <script>. render_chart's "<" -> \u003c escaping (#35) must hold.
    from strata_lookml.cli.query import _render_navigate_chart

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    payload = 'x"</script><script>alert(1)</script>'
    _render_navigate_chart(payload, {"views": [{"name": "v", "field_count": 1}]}, False)
    (out,) = (home / ".strata" / "output").glob("strata_navigate_*.html")
    html = out.read_text(encoding="utf-8")
    assert "<script>alert(1)" not in html
    assert "\\u003c/script>\\u003cscript>alert(1)" in html


def test_clean_repo_never_deletes_output_inside_the_lookml_repo(tmp_path, monkeypatch):
    # #43 was dropped: Strata writes output/ under the cwd (dashboard default), never under
    # --repo, so a repo's own output/ is user data clean cannot prove it owns.
    from click.testing import CliRunner

    from strata_lookml.cli.main import strata_cli

    cwd, repo = tmp_path / "cwd", tmp_path / "repo"
    (cwd / "output").mkdir(parents=True)
    (repo / "output").mkdir(parents=True)
    (repo / "output" / "keep.txt").write_text("user data", encoding="utf-8")
    monkeypatch.chdir(cwd)
    result = CliRunner().invoke(strata_cli, ["clean", "--repo", str(repo)])
    assert result.exit_code == 0, result.output
    assert (repo / "output" / "keep.txt").exists()
    assert not (cwd / "output").exists()


def test_clean_removes_only_output_dirs_strata_wrote(tmp_path, monkeypatch):
    # `strata clean` used to rmtree ./output whole. It now removes only directories that
    # `strata outputs` marked, never unmarked files, and never follows a symlink.
    from click.testing import CliRunner

    from strata_lookml.cli.main import strata_cli
    from strata_lookml.outputs.artifacts import OUTPUT_MARKER, write_artifacts
    from strata_lookml.pipeline import build_graph

    monkeypatch.chdir(tmp_path)
    graph = build_graph(FIXTURES)
    write_artifacts(graph, "output/proj")
    assert (tmp_path / "output" / "proj" / OUTPUT_MARKER).is_file()
    (tmp_path / "output" / "mine").mkdir()
    (tmp_path / "output" / "notes.txt").write_text("user data", encoding="utf-8")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / OUTPUT_MARKER).write_text("", encoding="utf-8")
    (tmp_path / "output" / "linked").symlink_to(elsewhere)

    result = CliRunner().invoke(strata_cli, ["clean", "--repo", str(tmp_path / "repo")])
    assert result.exit_code == 0, result.output
    assert sorted(p.name for p in (tmp_path / "output").iterdir()) == [
        "linked",
        "mine",
        "notes.txt",
    ]
    assert (elsewhere / OUTPUT_MARKER).exists()

    # Once only Strata's directories are left, output/ itself goes too.
    for leftover in ("mine", "notes.txt", "linked"):
        path = tmp_path / "output" / leftover
        path.rmdir() if path.is_dir() and not path.is_symlink() else path.unlink()
    write_artifacts(graph, "output/proj")
    assert CliRunner().invoke(strata_cli, ["clean"]).exit_code == 0
    assert not (tmp_path / "output").exists()


@pytest.mark.parametrize("name", [".strata-output", "pdt_ledger.json"])
def test_outputs_never_write_through_a_symlink_in_the_out_dir(tmp_path, name):
    # An existing output dir may hold a symlink to a LookML source: Strata never writes LookML.
    from strata_lookml.errors import InvalidInput
    from strata_lookml.outputs.artifacts import write_artifacts
    from strata_lookml.pipeline import build_graph

    source = tmp_path / "orders.view.lkml"
    source.write_text("view: orders {}\n", encoding="utf-8")
    out = tmp_path / "output"
    out.mkdir()
    (out / name).symlink_to(source)
    with pytest.raises(InvalidInput, match="through a symlink"):
        write_artifacts(build_graph(FIXTURES), out)
    assert source.read_text(encoding="utf-8") == "view: orders {}\n"


def _validate_active_slice(tmp_path, index_line):
    from click.testing import CliRunner

    from strata_lookml.cli.validate import validate

    conductor = tmp_path / "conductor"
    conductor.mkdir()
    (conductor / "slice-01.md").write_text("# Slice\n\n## Acceptance Criteria\n- [x] done\n")
    (conductor / "index.md").write_text(f"{index_line}\n")
    result = CliRunner().invoke(validate, ["--project-root", str(tmp_path)])
    return next(line for line in result.output.splitlines() if "Active slice file" in line)


@pytest.mark.parametrize(
    "index_line",
    [
        "Active slice: conductor/slice-01.md",
        "Active slice: conductor/slice-01.md (review — PR open; design source: conductor/x.md)",
        "Active slice: `conductor/slice-01.md` (review)",
    ],
)
def test_validate_active_slice_ignores_path_annotation(tmp_path, index_line):
    line = _validate_active_slice(tmp_path, index_line)

    assert "not found" not in line
    assert "✗" not in line


def test_validate_active_slice_still_fails_on_missing_file(tmp_path):
    line = _validate_active_slice(tmp_path, "Active slice: conductor/gone.md (review)")

    assert "conductor/gone.md not found" in line


# ── strata check (the CI gate) ────────────────────────────────────────────────

THELOOK = REPO_ROOT / "tests" / "lookml" / "thelook"
GCS = REPO_ROOT / "tests" / "lookml" / "gcs_analytics"


def test_check_passes_a_repo_with_findings_by_default():
    """Findings alone never fail the default gate; thelook has dead code and no schema facts."""
    result = run(
        "check",
        "--repo",
        str(THELOOK),
        "--usage-fixture",
        str(FIXTURES / "playground_usage_facts.json"),
    )

    assert result.returncode == 0, result.stderr
    assert "drift not checked" in result.stdout


def test_check_fail_on_drift_names_the_drift_ids():
    result = run(
        "check",
        "--repo",
        str(GCS),
        "--schema-fixture",
        str(FIXTURES / "gcs_schema_facts.json"),
        "--fail-on",
        "drift",
    )

    assert result.returncode == 1
    assert "FAIL [drift] schema:missing_table:acme-analytics.gold_marts.fct_demand_forecast" in (
        result.stderr
    )


def test_check_fails_on_resolution_error(tmp_path):
    (tmp_path / "orders.view.lkml").write_text(
        "view: orders {\n  extends: [gone]\n  dimension: id { sql: ${TABLE}.id ;; }\n}\n",
        encoding="utf-8",
    )

    result = run("check", "--repo", str(tmp_path), "--json")

    assert result.returncode == 1
    failures = json.loads(result.stdout)["failures"]
    assert [(f["category"], f["id"]) for f in failures] == [
        ("integrity", "resolution:view:missing_extends_target:gone")
    ]


def test_check_reports_an_unreadable_file_and_analyses_the_rest(tmp_path):
    (tmp_path / "m.model.lkml").write_text(
        'connection: "c"\ninclude: "*.view.lkml"\nexplore: orders { from: orders_v }\n'
    )
    (tmp_path / "orders.view.lkml").write_text("view: orders_v { sql_table_name: s.orders ;; }\n")
    (tmp_path / "bad.view.lkml").write_text('view: bad {\n  label: "never closed\n}\n')
    (tmp_path / "idle.view.lkml").write_text("view: idle {}\n")

    result = run("check", "--repo", str(tmp_path), "--json")
    assert result.returncode == 1, result.stderr
    report = json.loads(result.stdout)
    assert report["counts"]["integrity"] == 1
    assert report["failures"] == [
        {
            "category": "integrity",
            "id": "resolution:file:parse_error:bad.view.lkml",
            "message": "file parse error: bad.view.lkml (line 2: unterminated string)",
        }
    ]

    lines = run("findings", "--repo", str(tmp_path), "--format", "lines")
    assert lines.stdout.startswith("bad.view.lkml:2: [integrity] ")

    orphans = json.loads(run("query", "orphans", "--repo", str(tmp_path)).stdout)
    assert [o["name"] for o in orphans] == ["idle"]
    assert "(1 could not)" in orphans[0]["reason"]

    # A baseline would go on hiding findings that only the unread file makes true.
    baseline = tmp_path / "baseline.json"
    refused = run("check", "--repo", str(tmp_path), "--write-baseline", str(baseline))
    assert refused.returncode == 2
    assert "bad.view.lkml" in refused.stderr
    assert not baseline.exists()


def test_check_fails_on_a_dir_without_lkml(tmp_path):
    result = run("check", "--repo", str(tmp_path), "--json")

    assert result.returncode == 1
    assert json.loads(result.stdout)["code"] == "invalid_input"


def test_check_fail_on_without_its_fixture_is_a_usage_error():
    """A requested category with no signal would pass by construction; refuse it instead."""
    result = run("check", "--repo", str(GCS), "--fail-on", "drift")

    assert result.returncode == 2
    assert "--fail-on drift needs --schema-fixture" in result.stderr


def test_check_json_is_stable():
    args = (
        "check",
        "--repo",
        str(ENTERPRISE),
        "--usage-fixture",
        str(ENTERPRISE_USAGE),
        "--fail-on",
        "zombie-pdt",
        "--json",
    )
    first, second = run(*args), run(*args)

    assert first.returncode == 1
    assert first.stdout == second.stdout
    payload = json.loads(first.stdout)
    payload.pop("source", None)  # run provenance: present whenever the repo is a git checkout
    assert payload == {
        "passed": False,
        "failures": [
            {
                "category": "zombie-pdt",
                "id": "pdt:pdt_attribution_full_funnel",
                "message": "zombie PDT, 180 builds",
            },
            {
                "category": "zombie-pdt",
                "id": "pdt:pdt_customer_value_score",
                "message": "zombie PDT, 120 builds",
            },
        ],
        "counts": {
            "integrity": 0,
            "unresolved": 0,
            "dead-code": 11,
            "unused-pdt": 0,
            "zombie-pdt": 2,
            "drift": None,
        },
        "notes": [],
    }


# ── strata check --baseline ──────────────────────────────────────────────────

GCS_FACTS = (
    "--usage-fixture",
    str(FIXTURES / "gcs_usage_facts.json"),
    "--schema-fixture",
    str(FIXTURES / "gcs_schema_facts.json"),
)


def _write_gcs_baseline(path):
    result = run("check", "--repo", str(GCS), *GCS_FACTS, "--write-baseline", str(path))
    assert result.returncode == 0, result.stderr
    return json.loads(path.read_text(encoding="utf-8"))


def test_check_baseline_round_trip_passes_fail_on_all(tmp_path):
    baseline = tmp_path / "baseline.json"
    document = _write_gcs_baseline(baseline)
    assert document["version"] == 1
    assert all(ids == sorted(set(ids)) for ids in document["findings"].values())
    assert baseline.read_text(encoding="utf-8").endswith("\n")

    result = run(
        "check",
        "--repo",
        str(GCS),
        *GCS_FACTS,
        "--fail-on",
        "all",
        "--baseline",
        str(baseline),
        "--json",
    )

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["baselined"] == sum(len(ids) for ids in document["findings"].values())
    assert payload["stale_baseline_ids"] == []


def test_check_baseline_fails_only_on_a_new_drift_id(tmp_path):
    baseline = tmp_path / "baseline.json"
    document = _write_gcs_baseline(baseline)
    dropped = document["findings"]["drift"].pop()
    baseline.write_text(json.dumps(document), encoding="utf-8")

    result = run(
        "check",
        "--repo",
        str(GCS),
        *GCS_FACTS,
        "--fail-on",
        "drift",
        "--baseline",
        str(baseline),
        "--json",
    )

    assert result.returncode == 1
    assert [f["id"] for f in json.loads(result.stdout)["failures"]] == [dropped]


def test_check_baseline_stale_id_warns_without_failing(tmp_path):
    baseline = tmp_path / "baseline.json"
    document = _write_gcs_baseline(baseline)
    document["findings"]["drift"].append("schema:gone:nowhere")
    baseline.write_text(json.dumps(document), encoding="utf-8")
    args = (
        "check",
        "--repo",
        str(GCS),
        *GCS_FACTS,
        "--fail-on",
        "all",
        "--baseline",
        str(baseline),
    )

    text, as_json = run(*args), run(*args, "--json")

    assert text.returncode == 0 and as_json.returncode == 0
    assert "WARN stale baseline id (no longer found): schema:gone:nowhere" in text.stderr
    assert json.loads(as_json.stdout)["stale_baseline_ids"] == ["schema:gone:nowhere"]


def test_check_baseline_never_suppresses_integrity(tmp_path):
    (tmp_path / "orders.view.lkml").write_text(
        "view: orders {\n  extends: [gone]\n  dimension: id { sql: ${TABLE}.id ;; }\n}\n",
        encoding="utf-8",
    )
    baseline = tmp_path / "baseline.json"
    integrity_id = "resolution:view:missing_extends_target:gone"
    baseline.write_text(
        json.dumps({"version": 1, "findings": {"drift": [integrity_id]}}), encoding="utf-8"
    )

    result = run("check", "--repo", str(tmp_path), "--baseline", str(baseline), "--json")

    assert result.returncode == 1
    assert [f["id"] for f in json.loads(result.stdout)["failures"]] == [integrity_id]


@pytest.mark.parametrize("content", [None, "not json", '{"version": 2, "findings": {}}', "[]"])
def test_check_bad_baseline_is_a_usage_error(tmp_path, content):
    baseline = tmp_path / "baseline.json"
    if content is not None:
        baseline.write_text(content, encoding="utf-8")

    result = run("check", "--repo", str(GCS), "--baseline", str(baseline))

    assert result.returncode == 2
    assert (
        str(baseline) in result.stderr
    )  # our message names the file, not click's "no such option"


def _write_baseline_to(path):
    return run("check", "--repo", str(GCS), *GCS_FACTS, "--write-baseline", str(path))


def test_write_baseline_refuses_a_lkml_target(tmp_path):
    source = tmp_path / "orders.view.lkml"
    source.write_text("view: orders {}\n", encoding="utf-8")

    result = _write_baseline_to(source)

    assert result.returncode == 2
    assert source.read_text(encoding="utf-8") == "view: orders {}\n"


def test_write_baseline_refuses_a_symlink_to_lkml(tmp_path):
    source = tmp_path / "orders.view.lkml"
    source.write_text("view: orders {}\n", encoding="utf-8")
    link = tmp_path / "baseline.json"
    link.symlink_to(source)

    result = _write_baseline_to(link)

    assert result.returncode == 2
    assert link.is_symlink()
    assert source.read_text(encoding="utf-8") == "view: orders {}\n"


def test_write_baseline_overwrites_a_previous_baseline(tmp_path):
    baseline = tmp_path / "baseline.json"
    _write_gcs_baseline(baseline)
    document = json.loads(baseline.read_text(encoding="utf-8"))
    document["findings"]["drift"].append("schema:gone:nowhere")
    baseline.write_text(json.dumps(document), encoding="utf-8")

    assert _write_baseline_to(baseline).returncode == 0
    assert "schema:gone:nowhere" not in baseline.read_text(encoding="utf-8")
    assert [p.name for p in tmp_path.iterdir()] == ["baseline.json"]


def test_write_baseline_refuses_a_non_baseline_file(tmp_path):
    other = tmp_path / "package.json"
    other.write_text('{"name": "x"}', encoding="utf-8")

    result = _write_baseline_to(other)

    assert result.returncode == 2
    assert other.read_text(encoding="utf-8") == '{"name": "x"}'


# ── S9: the user's project, never Strata's own tree ───────────────────────────


def test_conductor_status_reads_repo_from_env_in_other_cwd(tmp_path, monkeypatch):
    import shutil

    from click.testing import CliRunner

    from strata_lookml.cli.main import strata_cli

    proj, elsewhere = tmp_path / "proj", tmp_path / "elsewhere"
    shutil.copytree(REPO_ROOT / "tests" / "fixtures" / "conductor", proj / "conductor")
    (proj / "conductor" / "slice-99-test-fixture.md").write_text(
        "# Slice 99: Fixture\nStatus: queued\n"
    )
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    monkeypatch.setenv("STRATA_REPO_PATH", str(proj))
    result = CliRunner().invoke(strata_cli, ["conductor", "status"])
    assert result.exit_code == 0, result.output
    assert "slice-99-test-fixture" in result.output
    assert "Slice 99: Fixture" in result.output


def test_conductor_state_active_slice_null_on_bootstrap_template(tmp_path):
    from strata_lookml.bootstrap.plan import apply_plan
    from strata_lookml.cli.conductor import plan_conductor_init
    from strata_lookml.conductor_state import read_status

    apply_plan(plan_conductor_init(tmp_path), tmp_path.resolve())
    assert read_status(tmp_path / "conductor")["active_slice"] is None


def test_conductor_state_ignores_prose_mention(tmp_path):
    from strata_lookml.conductor_state import read_status

    (tmp_path / "index.md").write_text("Avoid history unless the active slice requires history.\n")
    assert read_status(tmp_path)["active_slice"] is None


@pytest.mark.parametrize("active", ["{abs}", "../secret.md", "conductor/../secret", "link.md"])
def test_conductor_state_refuses_a_slice_outside_conductor(tmp_path, active):
    from strata_lookml.conductor_state import read_status

    secret = tmp_path / "secret.md"
    secret.write_text("# SECRET TITLE\nStatus: SECRET\n")
    conductor = tmp_path / "conductor"
    conductor.mkdir()
    (conductor / "link.md").symlink_to(secret)
    (conductor / "index.md").write_text(f"Active slice: {active.format(abs=secret)}\n")
    status = read_status(conductor)
    assert status["title"] is None
    assert status["status"] is None


def test_conductor_state_refuses_symlinked_index_and_handoff(tmp_path):
    from strata_lookml.conductor_state import read_status

    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "slice.md").write_text("# SECRET\n")
    (outside / "index.md").write_text("Active slice: slice.md\n")
    (outside / "handoff.md").write_text("## Date: x\nExact Next Steps: SECRET-STEP\n\n")
    conductor = tmp_path / "conductor"
    conductor.mkdir()
    (conductor / "slice.md").write_text("# Inside\n")
    (conductor / "index.md").symlink_to(outside / "index.md")
    (conductor / "handoff-log.md").symlink_to(outside / "handoff.md")
    status = read_status(conductor)
    assert status["active_slice"] is None
    assert status["latest_handoff"] is None
    assert status["next_steps"] is None


def test_conductor_state_still_reads_files_inside_conductor(tmp_path):
    from strata_lookml.conductor_state import read_status

    (tmp_path / "slice-01.md").write_text("# Slice one\nStatus: active\n")
    (tmp_path / "index.md").write_text("Active slice: conductor/slice-01\n")
    (tmp_path / "handoff-log.md").write_text("## Date: x\nExact Next Steps: next\n\n")
    status = read_status(tmp_path)
    assert (status["title"], status["status"]) == ("Slice one", "active")
    assert status["next_steps"] == "next"
    assert status["latest_handoff"].startswith("## Date: x")


def _validate_output(tmp_path, monkeypatch, project):
    from click.testing import CliRunner

    from strata_lookml.cli.validate import validate

    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("CONDUCTOR_VALIDATION_LOG", raising=False)
    return CliRunner().invoke(validate, ["--project-root", str(project)], env={"CI": "1"}).output


@pytest.mark.parametrize("active", ["{abs}", "../secret.md", "conductor/link.md"])
def test_validate_refuses_an_active_slice_outside_the_project(tmp_path, monkeypatch, active):
    secret = tmp_path / "secret.md"
    secret.write_text("# S\n\n## Acceptance Criteria\n- [ ] SECRET-ITEM\n")
    project = tmp_path / "proj"
    (project / "conductor").mkdir(parents=True)
    (project / "conductor" / "link.md").symlink_to(secret)
    (project / "conductor" / "index.md").write_text(f"Active slice: {active.format(abs=secret)}\n")
    output = _validate_output(tmp_path, monkeypatch, project)
    assert "SECRET-ITEM" not in output
    assert "points outside the project" in output


def test_validate_refuses_a_symlinked_handoff_log(tmp_path, monkeypatch):
    secret = tmp_path / "handoff.md"
    secret.write_text("## Date: 2026-01-02\nCommit: deadbee1\nExact Next Steps: x\n" + "pad " * 20)
    project = tmp_path / "proj"
    (project / "conductor").mkdir(parents=True)
    (project / "conductor" / "handoff-log.md").symlink_to(secret)
    output = _validate_output(tmp_path, monkeypatch, project)
    assert "deadbee1" not in output
    assert "d old" not in output
    assert "points outside the project" in output


def test_validate_survives_a_symlink_loop(tmp_path, monkeypatch):
    project = tmp_path / "proj"
    conductor = project / "conductor"
    conductor.mkdir(parents=True)
    (conductor / "a").symlink_to(conductor / "b")
    (conductor / "b").symlink_to(conductor / "a")
    (conductor / "index.md").symlink_to(conductor / "a")
    (conductor / "handoff-log.md").symlink_to(conductor / "a")
    from click.testing import CliRunner

    from strata_lookml.cli.validate import validate

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("CONDUCTOR_VALIDATION_LOG", raising=False)
    result = CliRunner().invoke(validate, ["--project-root", str(project)], env={"CI": "1"})
    assert not isinstance(result.exception, RuntimeError), result.exception


def test_conductor_status_refuses_a_symlinked_conductor_dir(tmp_path):
    from click.testing import CliRunner

    from strata_lookml.cli.main import strata_cli

    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "handoff-log.md").write_text("## Date: x\nExact Next Steps: SECRET-STEP\n\n")
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "conductor").symlink_to(outside)
    result = CliRunner().invoke(strata_cli, ["conductor", "status", "--repo", str(repo)])
    assert result.exit_code != 0
    assert "SECRET-STEP" not in result.output
    assert "points outside the repo" in result.output


def test_mcp_conductor_status_refuses_a_symlinked_conductor_dir(tmp_path):
    from strata_lookml.errors import InvalidInput
    from strata_lookml.mcp.tools import strata_conductor_status

    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "handoff-log.md").write_text("## Date: x\nExact Next Steps: SECRET-STEP\n\n")
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "conductor").symlink_to(outside)
    with pytest.raises(InvalidInput, match="points outside the repo"):
        strata_conductor_status(repo / "conductor")


def test_cli_and_mcp_conductor_status_agree(tmp_path):
    import shutil

    from click.testing import CliRunner

    from strata_lookml.cli.main import strata_cli
    from strata_lookml.mcp.tools import strata_conductor_status

    shutil.copytree(REPO_ROOT / "tests" / "fixtures" / "conductor", tmp_path / "conductor")
    state = strata_conductor_status(tmp_path / "conductor")
    result = CliRunner().invoke(strata_cli, ["conductor", "status", "--repo", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert state["active_slice"] == "slice-99-test-fixture"
    assert f"Active slice : {state['active_slice']}" in result.output
    assert state["next_steps"] in result.output


def test_validate_check_replay_without_file_fails_in_user_project(tmp_path):
    from click.testing import CliRunner

    from strata_lookml.cli.validate import validate

    result = CliRunner().invoke(
        validate, ["--project-root", str(tmp_path), "--check-replay"], env={"CI": "1"}
    )
    line = next(ln for ln in result.output.splitlines() if "Replay facts valid" in ln)
    assert "✗" in line and "pass --replay" in line


def test_lint_hidden_but_invocable():
    assert "lint" not in run("--help").stdout
    assert "ruff" in run("lint", "--help").stdout.lower()


def test_generate_schema_repo_shows_envvar():
    assert "STRATA_REPO_PATH" in run("generate-schema", "--help").stdout


def test_validate_writes_nothing_into_the_project(tmp_path, monkeypatch):
    import hashlib

    from click.testing import CliRunner

    from strata_lookml.cli.validate import validate

    home, proj = tmp_path / "home", tmp_path / "proj"
    home.mkdir()
    proj.mkdir()
    (proj / "stuff.txt").write_text("x")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("CONDUCTOR_VALIDATION_LOG", raising=False)
    before = sorted(p.relative_to(proj) for p in proj.rglob("*"))
    CliRunner().invoke(validate, ["--project-root", str(proj)], env={"CI": "1"})
    assert sorted(p.relative_to(proj) for p in proj.rglob("*")) == before
    digest = hashlib.sha256(str(proj.resolve()).encode()).hexdigest()[:12]
    log = home / ".strata" / "logs" / f"validation-proj-{digest}.log"
    assert log.read_text().count("\n") == 2  # header + one row
    assert oct(log.stat().st_mode & 0o777) == "0o600"
    assert oct(log.parent.stat().st_mode & 0o777) == "0o700"
