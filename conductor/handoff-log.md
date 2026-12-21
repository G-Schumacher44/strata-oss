# Handoff Log

Current active handoff block only — older entries move to `handoff-archive.md`.

## Date: 2026-12-21 — fix/export-time-cap-102 (issue #102: export render-time cap flaky on CI)

Commit: (this commit; the PR squash-merges)
Conductor Mode: Patch — one test constant plus its comment.
Context Budget: low
Context Loaded: AGENTS.md, handoff-log, tests/test_workbench_export.py, issue #102.
Exact Next Steps: CI on the PR, then operator review. Closing #102 waits on the merge.

### What changed

- `test_export_size_and_render_time_at_scale` time caps: large 12.5 s → 25 s, very large 72 s → 150 s (about 3x the 2026-11-08 CI timings; 2026-12-20 runs took 12.6 s / 88.5 s with no code change). Byte caps unchanged. A regression like the old 20 copies → 325 s still fails by far.

### Gates

`pytest tests/test_workbench_export.py -k scale` 2 passed (cloud sandbox, Python 3.11, 109 s for both); ruff check + format --check clean.

