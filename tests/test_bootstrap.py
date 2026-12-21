"""strata bootstrap: non-interactive, plan-then-apply, all-or-nothing (spec S6)."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest
from click.testing import CliRunner

from strata_lookml.bootstrap import plan as plan_mod
from strata_lookml.cli.main import strata_cli as cli

FIXTURES = Path(__file__).parent / "fixtures"
USAGE = FIXTURES / "enterprise_usage_facts.json"
SCHEMA = FIXTURES / "enterprise_schema_facts.json"


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.delenv("STRATA_USAGE_FIXTURE", raising=False)
    monkeypatch.delenv("STRATA_SCHEMA_FIXTURE", raising=False)
    return h


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "lookml_repo"
    r.mkdir()
    (r / "a.view.lkml").write_text("view: a {}\n")
    return r


def snapshot(*roots: Path) -> dict[str, str]:
    out = {}
    for root in roots:
        for p in sorted(root.rglob("*")):
            key = str(p)
            out[key] = hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else "dir"
    return out


def invoke(*args, **kw):
    return CliRunner().invoke(cli, ["bootstrap", *args], **kw)


def test_no_tty_without_yes_exits_2_and_writes_nothing(repo, home):
    before = snapshot(repo, home)
    result = invoke("--repo", str(repo), input="")  # stdin is not a tty
    assert result.exit_code == 2
    assert "--yes" in result.output
    assert snapshot(repo, home) == before


def test_yes_with_fixtures_writes_env_into_both_client_configs(repo, home):
    result = invoke(
        "--repo", str(repo), "--yes", "--usage-fixture", str(USAGE), "--schema-fixture", str(SCHEMA)
    )
    assert result.exit_code == 0, result.output
    for rel in (".mcp.json", ".cursor/mcp.json"):
        env = json.loads((repo / rel).read_text())["mcpServers"]["strata"]["env"]
        assert env["STRATA_REPO_PATH"] == str(repo.resolve())
        assert env["STRATA_USAGE_FIXTURE"] == str(USAGE.resolve())
        assert env["STRATA_SCHEMA_FIXTURE"] == str(SCHEMA.resolve())
    cfg = json.loads((home / ".strata" / "config.json").read_text())
    assert cfg == {"repo_path": str(repo.resolve()), "cost_threshold_gb": 100.0}


def test_yes_flags_set_config_and_keep_existing_default_repo(repo, home):
    (home / ".strata").mkdir()
    (home / ".strata" / "config.json").write_text(json.dumps({"repo_path": "/elsewhere"}))
    result = invoke(
        "--repo", str(repo), "--yes", "--bq-project", "proj", "--cost-threshold-gb", "5"
    )
    assert result.exit_code == 0, result.output
    cfg = json.loads((home / ".strata" / "config.json").read_text())
    assert cfg == {"repo_path": "/elsewhere", "bq_project": "proj", "cost_threshold_gb": 5.0}


def test_failure_on_fourth_write_leaves_no_new_files(repo, home, monkeypatch):
    before = snapshot(repo, home)
    real = plan_mod._replace
    calls = {"n": 0}

    def flaky(src, dst):
        calls["n"] += 1
        if calls["n"] == 4:
            raise OSError("disk full")
        real(src, dst)

    monkeypatch.setattr(plan_mod, "_replace", flaky)
    result = invoke("--repo", str(repo), "--yes")
    assert calls["n"] == 4
    assert result.exit_code == 1
    assert "Nothing was changed" in result.output
    assert snapshot(repo, home) == before  # no files, no leftover dirs, no temp files


def test_failure_restores_overwritten_files(repo, home, monkeypatch):
    (repo / "AGENTS.md").write_text("mine\n")
    before = snapshot(repo, home)
    real = plan_mod._replace
    calls = {"n": 0}

    def flaky(src, dst):
        calls["n"] += 1
        if calls["n"] == 3:
            raise OSError("boom")
        real(src, dst)

    monkeypatch.setattr(plan_mod, "_replace", flaky)
    result = invoke("--repo", str(repo), "--yes", "--force")
    assert result.exit_code == 1
    assert snapshot(repo, home) == before


def test_dry_run_writes_nothing_and_lists_plan(repo, home):
    before = snapshot(repo, home)
    result = invoke("--repo", str(repo), "--dry-run")
    assert result.exit_code == 0, result.output
    assert "would write: .mcp.json" in result.output
    assert ".mcp.json" in result.output and "conductor/index.md" in result.output
    assert "nothing written" in result.output
    assert snapshot(repo, home) == before


def test_mcp_config_client_matches_bootstrap_output(repo, home):
    assert (
        invoke(
            "--repo",
            str(repo),
            "--yes",
            "--usage-fixture",
            str(USAGE),
            "--schema-fixture",
            str(SCHEMA),
        ).exit_code
        == 0
    )
    for client, rel in (("claude", ".mcp.json"), ("cursor", ".cursor/mcp.json")):
        result = CliRunner().invoke(
            cli,
            [
                "mcp", "config", "--client", client, "--repo", str(repo),
                "--usage-fixture", str(USAGE), "--schema-fixture", str(SCHEMA),
            ],
        )  # fmt: skip
        assert result.exit_code == 0, result.output
        assert result.output == (repo / rel).read_text()


def test_conductor_init_still_works_and_is_idempotent(repo, home):
    runner = CliRunner()
    first = runner.invoke(cli, ["conductor", "init", "--repo", str(repo)])
    assert first.exit_code == 0, first.output
    assert (repo / "conductor" / "handoff-log.md").exists()
    assert (repo / "conductor" / "review").is_dir()
    second = runner.invoke(cli, ["conductor", "init", "--repo", str(repo)])
    assert "skip (exists)" in second.output
    assert os.listdir(repo / "conductor" / "templates")


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores file modes")
def test_rollback_finishes_when_a_restore_fails(repo, home):
    cfg_dir = home / ".strata"
    cfg_dir.mkdir()
    cfg = cfg_dir / "config.json"
    cfg.write_text(json.dumps({"repo_path": "/elsewhere"}))
    before_repo = snapshot(repo)
    cfg.chmod(0o400)
    cfg_dir.chmod(0o500)  # the final config write fails; so would restoring it
    try:
        result = invoke("--repo", str(repo), "--yes", "--bq-project", "p")
    finally:
        cfg_dir.chmod(0o700)
        cfg.chmod(0o600)
    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit) and "Write failed" in result.output
    assert snapshot(repo) == before_repo  # everything created this run is gone
    assert json.loads(cfg.read_text()) == {"repo_path": "/elsewhere"}


def test_fixture_env_vars_are_honoured(repo, home, monkeypatch):
    monkeypatch.setenv("STRATA_USAGE_FIXTURE", str(USAGE))
    monkeypatch.setenv("STRATA_SCHEMA_FIXTURE", str(SCHEMA))
    assert invoke("--repo", str(repo), "--yes").exit_code == 0
    env = json.loads((repo / ".mcp.json").read_text())["mcpServers"]["strata"]["env"]
    assert env["STRATA_USAGE_FIXTURE"] == str(USAGE.resolve())
    assert env["STRATA_SCHEMA_FIXTURE"] == str(SCHEMA.resolve())
    result = CliRunner().invoke(cli, ["mcp", "config", "--client", "claude", "--repo", str(repo)])
    assert result.output == (repo / ".mcp.json").read_text()


def test_mcp_config_client_resolves_relative_fixture_paths(repo, home, monkeypatch):
    monkeypatch.chdir(FIXTURES)
    rel = USAGE.name
    result = CliRunner().invoke(
        cli, ["mcp", "config", "--client", "claude", "--repo", str(repo), "--usage-fixture", rel]
    )
    assert result.exit_code == 0, result.output
    env = json.loads(result.output)["mcpServers"]["strata"]["env"]
    assert env["STRATA_USAGE_FIXTURE"] == str(USAGE.resolve())
    assert invoke("--repo", str(repo), "--yes", "--usage-fixture", rel).exit_code == 0
    assert result.output == (repo / ".mcp.json").read_text()


def test_repo_env_var_selects_the_bootstrap_target(repo, home, monkeypatch):
    monkeypatch.setenv("STRATA_REPO_PATH", str(repo))
    monkeypatch.chdir(home)
    assert invoke("--yes").exit_code == 0
    assert (repo / ".mcp.json").exists()
    assert not (home / ".mcp.json").exists()


def _fail_on(monkeypatch, n, exc, after=False):
    real = plan_mod._replace
    calls = {"n": 0}

    def flaky(src, dst):
        calls["n"] += 1
        if calls["n"] == n and not after:
            raise exc
        real(src, dst)
        if calls["n"] == n:
            raise exc

    monkeypatch.setattr(plan_mod, "_replace", flaky)


def test_keyboard_interrupt_rolls_back_and_propagates(repo, home, monkeypatch):
    (repo / "AGENTS.md").write_text("mine\n")
    before = snapshot(repo, home)
    _fail_on(monkeypatch, 3, KeyboardInterrupt())
    result = invoke("--repo", str(repo), "--yes", "--force")
    assert isinstance(result.exception, KeyboardInterrupt) or result.exit_code == 1
    assert snapshot(repo, home) == before


def test_symlinked_config_keeps_link_and_writes_target(repo, home):
    (home / ".strata").mkdir()
    real = home / "dotfiles" / "strata.json"
    real.parent.mkdir()
    real.write_text(json.dumps({"repo_path": "/elsewhere"}))
    link = home / ".strata" / "config.json"
    link.symlink_to(real)
    assert invoke("--repo", str(repo), "--yes", "--bq-project", "p").exit_code == 0
    assert link.is_symlink() and link.resolve() == real.resolve()
    assert json.loads(real.read_text())["bq_project"] == "p"


def test_symlinked_config_survives_failed_run(repo, home, monkeypatch):
    (home / ".strata").mkdir()
    real = home / "dotfiles" / "strata.json"
    real.parent.mkdir()
    original = json.dumps({"repo_path": "/elsewhere"})
    real.write_text(original)
    link = home / ".strata" / "config.json"
    link.symlink_to(real)
    before = snapshot(repo)
    # 13th replace = the config write (gitignore, AGENTS, CLAUDE, 7 conductor, 2 mcp); fail
    # right after it landed so the rollback has to restore through the link
    _fail_on(monkeypatch, 13, KeyboardInterrupt(), after=True)
    invoke("--repo", str(repo), "--yes", "--bq-project", "p")
    assert link.is_symlink() and link.resolve() == real.resolve()
    assert real.read_text() == original
    assert snapshot(repo) == before


def test_repo_option_declares_env_var_everywhere():
    runner = CliRunner()
    for args in (["mcp", "config"], ["bootstrap"], ["conductor", "init"]):
        out = runner.invoke(cli, [*args, "--help"]).output
        assert "STRATA_REPO_PATH" in out, args
    result = runner.invoke(
        cli, ["mcp", "config", "--client", "claude"], env={"STRATA_REPO_PATH": "/tmp"}
    )
    assert json.loads(result.output)["mcpServers"]["strata"]["env"]["STRATA_REPO_PATH"] in (
        "/tmp",
        "/private/tmp",
    )


def test_aliased_destinations_restore_the_original_bytes(repo, home, monkeypatch):
    (repo / "AGENTS.md").write_text("original\n")
    (repo / "CLAUDE.md").symlink_to("AGENTS.md")
    # gitignore, AGENTS (1st write to the shared target), CLAUDE (2nd write to it), then fail
    _fail_on(monkeypatch, 4, OSError("boom"))
    result = invoke("--repo", str(repo), "--yes", "--force")
    assert result.exit_code == 1
    assert (repo / "AGENTS.md").read_text() == "original\n"
    assert (repo / "CLAUDE.md").is_symlink()


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores file modes")
def test_restore_keeps_mode_and_uses_atomic_replace(repo, home, monkeypatch):
    agents = repo / "AGENTS.md"
    agents.write_text("original\n")
    agents.chmod(0o444)
    _fail_on(monkeypatch, 3, OSError("boom"))
    result = invoke("--repo", str(repo), "--yes", "--force")
    assert result.exit_code == 1
    assert agents.read_text() == "original\n"
    assert agents.stat().st_mode & 0o777 == 0o444


@pytest.mark.parametrize(
    "rel", ["CLAUDE.md", "AGENTS.md", ".mcp.json", ".cursor/mcp.json", ".gitignore", "conductor"]
)
@pytest.mark.parametrize("dangling", [True, False])
def test_planted_symlink_out_of_the_repo_is_refused(repo, home, tmp_path, rel, dangling):
    # The target repo is untrusted: a symlink it carries, dangling or not, must not turn a
    # bootstrap write into a write elsewhere on disk.
    outside = tmp_path / "outside" / rel.replace("/", "_")
    outside.parent.mkdir(exist_ok=True)
    if not dangling:
        outside.mkdir() if rel == "conductor" else outside.write_text("theirs\n")
    link = repo / rel
    link.parent.mkdir(exist_ok=True)
    link.symlink_to(outside)
    before = snapshot(repo, home, outside.parent)
    result = invoke("--repo", str(repo), "--yes", "--force")
    assert result.exit_code == 1, result.output
    assert "resolves outside" in result.output
    assert snapshot(repo, home, outside.parent) == before
    assert outside.exists() is not dangling


def test_symlink_loop_is_refused_not_a_crash(repo, home):
    (repo / "CLAUDE.md").symlink_to("CLAUDE.md")
    result = invoke("--repo", str(repo), "--yes", "--force")
    assert result.exit_code == 1, result.output
    assert "resolves outside" in result.output
    assert not isinstance(result.exception, (RuntimeError, OSError))


def test_dry_run_also_refuses_a_planted_symlink(repo, home, tmp_path):
    (repo / ".mcp.json").symlink_to(tmp_path / "elsewhere.json")
    result = invoke("--repo", str(repo), "--dry-run")
    assert result.exit_code == 1
    assert "resolves outside" in result.output


def test_symlink_swapped_in_after_the_plan_check_is_refused_and_rolled_back(
    repo, home, tmp_path, monkeypatch
):
    # A link planted between check_containment and the write must not redirect it.
    outside = tmp_path / "outside.json"
    real_check = plan_mod.check_containment
    calls = []

    def check_then_swap(ops, root):
        real_check(ops, root)
        calls.append(len(ops))
        if len(calls) == 1:  # right after the whole-plan check passed
            (repo / ".mcp.json").symlink_to(outside)

    monkeypatch.setattr(plan_mod, "check_containment", check_then_swap)
    before = snapshot(repo)
    result = invoke("--repo", str(repo), "--yes", "--force")
    assert result.exit_code == 1, result.output
    assert "resolves outside" in result.output
    assert not outside.exists()
    (repo / ".mcp.json").unlink()
    assert snapshot(repo) == before
