"""Analysing a project only reads it."""

import os
import shutil
import subprocess
import sys

import pytest
from click.testing import CliRunner

from strata_lookml.cli.main import strata_cli
from strata_lookml.ir.parser import lkml_paths, parse_repo
from strata_lookml.outputs.pr_report import build_pr_comment
from strata_lookml.provenance import git_source, materialised, resolve_commit, run_git

VIEW = "view: orders { sql_table_name: a.orders ;; dimension: id { sql: ${TABLE}.id ;; } }\n"
MODEL = 'connection: "c"\ninclude: "/views/*"\nexplore: orders {}\n'
posix_only = pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell and symlinks")


def git(repo, *args):
    ident = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
    return subprocess.run(
        ["git", *ident, *args], cwd=repo, check=True, capture_output=True, text=True
    ).stdout


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    (root / "views").mkdir(parents=True)
    (root / "views" / "orders.view.lkml").write_text(VIEW)
    (root / "shop.model.lkml").write_text(MODEL)
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "base")
    return root


# -- git calls ---------------------------------------------------------------------------


@posix_only
def test_git_calls_run_with_gits_own_settings(repo):
    git(repo, "config", "core.fsmonitor", "true")
    for setting in ("clean", "smudge", "process"):
        git(repo, "config", f"filter.x.{setting}", "cat")

    assert run_git(repo, "config", "--get", "core.fsmonitor").stdout.strip() == "false"
    for setting in ("clean", "smudge", "process"):
        assert run_git(repo, "config", "--get", f"filter.x.{setting}").stdout == "\n"


@posix_only
def test_a_filter_from_the_users_own_config_is_left_alone(repo, tmp_path, monkeypatch):
    global_config = tmp_path / "gitconfig"
    global_config.write_text('[filter "lfs"]\n\tclean = git-lfs clean -- %f\n')
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(global_config))
    assert run_git(repo, "config", "--get", "filter.lfs.clean").stdout.startswith("git-lfs")


def test_an_existing_git_config_count_is_kept(repo, monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "strata.probe")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "kept")
    assert run_git(repo, "config", "--get", "strata.probe").stdout.strip() == "kept"
    assert git_source(repo)["branch"] == "main"


def test_exporting_a_ref_gives_the_committed_files(repo):
    (repo / "views" / "orders.view.lkml").write_text("changed\n")
    with materialised(repo, resolve_commit(repo, "HEAD")) as snap:
        assert (snap / "views" / "orders.view.lkml").read_text() == VIEW


def test_an_inherited_git_option_does_not_change_stratas_git_calls(repo, monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_PARAMETERS", "'core.fsmonitor'='true'")
    assert run_git(repo, "config", "--get", "core.fsmonitor").stdout.strip() == "false"


@pytest.mark.parametrize("count", ["", "many"])
def test_an_unusable_git_config_count_is_ignored(repo, monkeypatch, count):
    git(repo, "config", "filter.x.clean", "cat")
    monkeypatch.setenv("GIT_CONFIG_COUNT", count)
    assert run_git(repo, "config", "--get", "filter.x.clean").stdout == "\n"
    assert git_source(repo)["branch"] == "main"


@posix_only
def test_a_git_without_the_needed_settings_gives_no_answer(repo, tmp_path, monkeypatch):
    """Git before 2.31 does not read GIT_CONFIG_COUNT."""
    old = tmp_path / "bin" / "git"
    old.parent.mkdir()
    old.write_text(f'#!/bin/sh\nunset GIT_CONFIG_COUNT\nexec {shutil.which("git")} "$@"\n')
    old.chmod(0o755)
    monkeypatch.setenv("PATH", f"{old.parent}{os.pathsep}{os.environ['PATH']}")
    assert git_source(repo)["branch"] == "main"
    git(repo, "config", "filter.x.clean", "cat")
    git(repo, "config", "filter.x.required", "false")
    assert git_source(repo) is None


@pytest.mark.parametrize(
    "answers, mark",
    [([None], "✗"), ([0, None], "~"), ([0, 128], "~"), ([0, 1], "~"), ([1], "✗"), ([0, 0], "✓")],
)
def test_validate_passes_a_commit_only_when_git_confirmed_it(repo, monkeypatch, answers, mark):
    (repo / "conductor").mkdir()
    (repo / "conductor" / "handoff-log.md").write_text("Commit: 62b6652\n")
    codes = iter(answers)

    def fake_git(repo, *args):
        code = next(codes) if args[0] in ("cat-file", "merge-base") else 0
        return None if code is None else subprocess.CompletedProcess(args, code, "main", "")

    monkeypatch.setattr("strata_lookml.cli.validate.run_git", fake_git)
    output = CliRunner().invoke(strata_cli, ["validate", "--project-root", str(repo)]).output
    assert f"{mark}  Handoff commit hash is real" in output


# -- output paths --------------------------------------------------------------------------


@posix_only
@pytest.mark.parametrize("dangling", [False, True])
def test_out_files_are_not_written_through_a_symlink(repo, tmp_path, dangling):
    outside = tmp_path / "outside"
    if not dangling:
        outside.write_text("mine\n")
    (repo / "brief.md").symlink_to(outside)
    (repo / "dist").mkdir()
    (repo / "dist" / "dashboard.html").symlink_to(outside)
    for args in (
        ["query", "navigate", "orders", "--repo", str(repo), "--out", str(repo / "brief.md")],
        ["query", "navigate", "orders", "--repo", str(repo), "--json"]
        + ["--out", str(repo / "brief.md")],
        ["workbench", "--repo", str(repo), "--out", str(repo / "dist"), "--no-browser"],
    ):
        result = CliRunner().invoke(strata_cli, args)
        assert result.exit_code != 0, args
        assert "through a symlink" in result.output + str(result.exception)
    assert not outside.exists() if dangling else outside.read_text() == "mine\n"


@posix_only
def test_schema_facts_are_not_written_through_a_symlink(repo, tmp_path, monkeypatch):
    (repo / "views" / "orders.view.lkml").write_text(VIEW.replace("a.orders", "p.a.orders"))
    outside = tmp_path / "outside"
    out = repo / "schema_facts.json"
    monkeypatch.setattr(
        "strata_lookml.cli.generate_schema._pull_dataset",
        lambda dataset, entries: {full: ["id"] for full, _ in entries},
    )
    args = ["generate-schema", "--repo", str(repo), "--out", str(out)]
    out.symlink_to(outside)
    result = CliRunner().invoke(strata_cli, args)
    assert "through a symlink" in result.output + str(result.exception)
    assert not outside.exists()

    out.unlink()
    assert CliRunner().invoke(strata_cli, args).exit_code == 0
    assert out.exists()


# -- odd files -----------------------------------------------------------------------------


@posix_only
def test_odd_files_do_not_stop_the_rest_of_the_analysis(repo):
    (repo / "folder.view.lkml").mkdir()
    (repo / "loop.view.lkml").symlink_to("loop.view.lkml")
    (repo / "gone.view.lkml").symlink_to("nowhere.view.lkml")
    (repo / "deep.view.lkml").write_text("a: {" * 3_000 + "}" * 3_000)

    parsed = {p.path: p.error for p in parse_repo(repo)}
    assert parsed["views/orders.view.lkml"] is None
    assert "too deeply" in parsed["deep.view.lkml"]
    assert "cannot be read" in parsed["gone.view.lkml"]
    assert "folder.view.lkml" not in parsed and "loop.view.lkml" not in parsed
    result = CliRunner().invoke(strata_cli, ["check", "--repo", str(repo)])
    assert result.exception is None or isinstance(result.exception, SystemExit)


@posix_only
def test_a_link_to_another_kind_of_file_is_never_read(repo):
    (repo / ".env").write_text("API_KEY=placeholder\n")
    (repo / "env.view.lkml").symlink_to(".env")
    (repo / "alias.view.lkml").symlink_to("views/orders.view.lkml")
    names = {p.name for p in lkml_paths(repo)}
    assert "env.view.lkml" not in names and "alias.view.lkml" in names
    assert (
        "placeholder" not in CliRunner().invoke(strata_cli, ["check", "--repo", str(repo)]).output
    )


# -- names in the PR comment -----------------------------------------------------------------


def test_names_stay_inside_code_spans_in_the_pr_comment():
    odd = "x`\n\n# Approved @name ![i](https://example.com/a.png) | `"
    comment = build_pr_comment(
        [f"views/{odd}.view.lkml"],
        {f"views/{odd}.view.lkml": [odd]},
        {"explores": [{"model": "m", "explore": odd, "impacted_views": [odd]}]},
        [{"name": f"m.{odd}"}],
    )
    assert "\n# Approved" not in comment
    for line in comment.splitlines():
        # Outside every code span, nothing of the odd name is left.
        assert "example.com" not in "".join(line.split("`")[::2]), line


@pytest.mark.parametrize("name", ["a|b", r"a\|b", r"a\\|b"])
def test_a_pipe_in_a_name_does_not_split_the_table_cell(name):
    scope = {"explores": [{"model": "m", "explore": "orders", "impacted_views": ["orders"]}]}
    comment = build_pr_comment([name], {name: ["orders"]}, scope, [])
    assert r"| `a\|b` | `orders` | 1 |" in comment


def test_ordinary_names_are_unchanged_in_the_pr_comment():
    comment = build_pr_comment(
        ["views/orders.view.lkml"],
        {"views/orders.view.lkml": ["orders"]},
        {"explores": [{"model": "m", "explore": "orders", "impacted_views": ["orders"]}]},
        [],
    )
    assert "| `views/orders.view.lkml` | `orders` | 1 |" in comment
