# Handoff Log

Current active handoff block only — older entries move to `handoff-archive.md`.

## Date: 2026-12-25 — release/0.3.0 (version change and release notes for 0.3.0)

Commit: 941911d
  (Latest implementation commit; the PR squash-merges.)
Conductor Mode: Patch — version fields and changelog, no code change.
Context Budget: small
Context Loaded: AGENTS.md, handoff-log, CHANGELOG.md, release.yml, pyproject.toml, mcpb/, server.json.
Exact Next Steps: operator review and merge, then the operator pushes the `v0.3.0` tag. The tag publishes to PyPI, the GitHub Release and the MCP registry. If that is on a later day, correct the date in the changelog first.

### What changed

- 0.3.0 in every version field: `pyproject.toml`, `mcpb/manifest.json`, the `strata-lookml==` pin in `mcpb/pyproject.toml` and `server.json` (top level and package), which `release.yml` checks against the tag, and the version of `mcpb/pyproject.toml` itself, which it does not check.
- The changelog's Unreleased notes are now `[0.3.0]`, with a short introduction, one section per kind of change and "Changed" first.
- The README badge says Python 3.11.4+, as `pyproject.toml` has since #103.

### Gates

The version check in `release.yml` passes for 0.3.0. pytest 881 passed. ruff check + format --check clean; mypy clean; `gen_reference.py --check` clean. Two tests fail here and on main alike, because of the machine: `test_rollback_finishes_when_a_restore_fails` and `test_provenance_never_runs_the_repos_fsmonitor_hook`. The scale-timing test and the package build were not run here.
