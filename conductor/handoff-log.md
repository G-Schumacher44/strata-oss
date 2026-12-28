# Handoff Log

Current active handoff block only — older entries move to `handoff-archive.md`.

## Date: 2026-12-28 — release/0.3.1 (fixes and version change for 0.3.1)

Commit: 356a35c
  (Latest implementation commit; the PR squash-merges.)
Conductor Mode: Patch — small fixes with tests, no new command or option.
Context Budget: medium
Context Loaded: AGENTS.md, handoff-log, provenance.py, safe_paths.py, ir/parser.py, l1/looker.py, pr_report.py, validate.py.
Exact Next Steps: operator review and merge, then the operator pushes the `v0.3.1` tag the same day. The tag publishes to PyPI, the GitHub Release and the MCP registry.

### What changed

- `provenance.py`: one `run_git` for every call on the analysed repo, used by `validate` too.
- `safe_paths.write_text_no_follow` now writes the `--out` files and new conductor slices.
- `validate` fails or warns when git could not check the handoff commit.
- `provenance.py` gives no answer when git cannot apply its settings (before Git 2.31, on a project with its own filters).
- The parser skips links to files that are not LookML and carries on past unreadable ones.
- A live query at the row limit is an error.
- `strata-ci.yml` runs with a read-only token.
- 0.3.1 in every version field that `release.yml` checks: `pyproject.toml`, `mcpb/manifest.json`, `mcpb/pyproject.toml` (and its `strata-lookml==` pin) and `server.json`.

### Gates

New `tests/test_analysed_checkout.py`. pytest 906 passed. ruff, format, mypy and `gen_reference.py --check` clean. Five tests fail on the machine used here and on main alike, and pass in CI: one in `test_bootstrap.py`, one in `test_diff.py`, one in `test_workbench_triage_post.py` and the two package-version tests in `test_mcp_server.py`.
