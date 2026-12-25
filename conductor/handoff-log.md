# Handoff Log

Current active handoff block only — older entries move to `handoff-archive.md`.

## Date: 2026-12-25 — fix/explores-in-included-files (explores in included files belong to the models that include them)

Commit: 1954469
  (Latest implementation commit; the PR squash-merges.)
Conductor Mode: Patch — resolver: `include` is followed for explores.
Context Budget: medium
Context Loaded: AGENTS.md, handoff-log, ir/{resolver,parser,store}.py, l1/enrich.py, gate.py, synthesis/slices.py, mcp/tools.py, workbench/graph.py, Looker's `include` reference.
Exact Next Steps: merge fix/say-not-checked and fix/impact-scope-complete in that order; each needs a small merge with main first. Follow-up: views stay one global namespace (two models that include different views of one name still share one node).

### What changed

- `ir/includes.py` (new): `files_by_model` resolves relative and `/` paths, `*`, `**`, a missing `.lkml` and nested includes. The root of a `/` path is the nearest folder with a `manifest.lkml`, else the repo root.
- `_resolve_explores` gives each model the explores and refinements of every file it includes. An explore in a file no model includes stays model-less.
- A model-less explore is never dead, shows as unknown in the workbench graph, and `strata check` names it in `notes` (new key in `--json`).
- `explore_node_deps` reads a node directly, so a model-less explore no longer stops the gate as an ambiguous name.
- `IR_FORMAT` 3.

### Gates

pytest 796 passed. ruff check + format --check clean; mypy clean; `gen_reference.py --check` clean; both CONTRIBUTING `strata check` runs exit 0. Two tests fail here and on main at 0077dbb alike, because of the machine: `test_rollback_finishes_when_a_restore_fails` (run as root) and `test_provenance_never_runs_the_repos_fsmonitor_hook` (its positive control: this git does not run the hook). The new tests fail on main.
