# Handoff Log

Current active handoff block only — older entries move to `handoff-archive.md`.

## Date: 2026-12-25 — fix/say-not-checked (a check that did not run says so)

Commit: pending (anchored in the next commit)
  (Latest implementation commit; the PR squash-merges.)
Conductor Mode: Patch — coverage reporting across the gate, findings, diff, outputs and the workbench.
Context Budget: medium
Context Loaded: AGENTS.md, handoff-log, l1/{enrich,fixtures,schema,provider,types}.py, gate.py, triage.py, diff.py, outputs/, cli/{check,diff,findings}.py, workbench findings and overview, docs/{runbook,cli-guide}.md.
Exact Next Steps: twin gate on the draft PR, then operator review. Merge order with the other four fixes for the 0.2.0 reading problems (fix/parse-one-line-lookml, fix/view-usage-edges, fix/explores-in-included-files, fix/say-not-checked, fix/impact-scope-complete, in that order): each stands alone on main, but all five edit this log and the changelog, and some touch the same functions, so every one after the first needs a small merge. For review: G16 (a dead-code id that is gone counts as fixed) now needs content references; without them it is `not_checked`, because explores were not checked at all. Follow-up: loading imported projects is not part of this.

### What changed

- `l1/coverage.py` (new) is the one source for what was not checked and why; `strata check`, `findings`, `diff`, `outputs`, triage and the workbench read it.
- New opt-in categories, both without facts: `orphan-view` (same ids as `dead-code`, which takes them over once usage facts load) and `unresolved` (a view or explore that is named but not declared).
- In a repo that includes `//project/...`, undeclared names are "not loaded" (`not_loaded.json`), and a missing `extends` target no longer fails the gate.
- `l1/fixtures.py` validates usage facts: misspelled or missing sections and wrong types are errors. Whole floats and numeric content ids are accepted.
- An artifact whose check did not run is `null`. `strata diff` does not call a finding fixed when the head was not checked for it.
- `IR_FORMAT` 3.

### Gates

pytest 801 passed. ruff check + format --check clean; mypy clean; `gen_reference.py --check` clean; both CONTRIBUTING `strata check` runs exit 0. Two tests fail here and on main at 0077dbb alike, because of the machine: `test_rollback_finishes_when_a_restore_fails` (run as root) and `test_provenance_never_runs_the_repos_fsmonitor_hook` (its positive control: this git does not run the hook). The new tests fail on main.
