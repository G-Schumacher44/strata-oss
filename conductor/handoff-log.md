# Handoff Log

Current active handoff block only — older entries move to `handoff-archive.md`.

## Date: 2026-12-21 — fix/test-reliability (issue #102 time caps; Bug Hunt #96 and #57 test guards)

Commit: f595816
  (Latest implementation commit; the PR squash-merges.)
Conductor Mode: Patch — test-only changes, no src/ change.
Context Budget: low
Context Loaded: AGENTS.md, handoff-log, tests/{test_workbench_export,test_bootstrap,conftest,test_l1_synthesis_outputs}.py, .gitmodules, workflows, issues #102, #96, #57.
Exact Next Steps: CI on the PR, then operator review. On merge, #102 closes; #96 and #57 have no open items left except the `strata_find_field` total (see below).

### What changed

- `test_export_size_and_render_time_at_scale` time caps: large 12.5 s → 25 s, very large 72 s → 150 s (about 3x the 2026-11-08 CI timings; 2026-12-20 runs took 12.6 s / 88.5 s with no code change). Byte caps unchanged. A regression like the old 20 copies → 325 s still fails by far.
- `test_rollback_finishes_when_a_restore_fails` skips as root, like `test_restore_keeps_mode_and_uses_atomic_replace` (Bug Hunt #96: root ignores `chmod`, so the rollback path never ran).
- `tests/conftest.py` `pytest_sessionstart` stops the run with "Run: git submodule update --init --recursive" when `tests/lookml/gcs_analytics` or `tests/lookml/thelook` has no `.lkml` files (Bug Hunt #57: a bare clone failed with an unrelated `KeyError`). Every pytest workflow already checks out submodules.
- Not changed: `strata_find_field` still returns `count` = returned matches plus `truncated`, no total (Bug Hunt #57 LOW). Its docstring already says so; adding `total_count` is a small API addition left for the operator.

### Gates

`pytest tests/test_workbench_export.py -k scale` 2 passed (cloud sandbox, Python 3.11, 109 s for both). Full suite with submodules: 778 passed, 2 skipped; 2 sandbox-only failures unrelated to this change (this git does not run the fsmonitor hook, also failing on main here; the venv has no pip for the wheel test). Without submodules the run stops at start with the new message. ruff check + format --check clean.

