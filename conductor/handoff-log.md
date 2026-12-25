# Handoff Log

Current active handoff block only — older entries move to `handoff-archive.md`.

## Date: 2026-12-25 — fix/view-usage-edges (every way a view is used counts before it is called unused)

Commit: pending (anchored in the next commit)
  (Latest implementation commit; the PR squash-merges.)
Conductor Mode: Patch — resolver, L1 enrichment and its consumers.
Context Budget: medium
Context Loaded: AGENTS.md, handoff-log, ir/{resolver,types,store}.py, l1/enrich.py, mcp/tools.py, validation.py, workbench/graph.py, tests on orphans, zombies and the PDT ledger.
Exact Next Steps: twin gate on the draft PR, then operator review. Merge order with the other four fixes for the 0.2.0 reading problems (fix/parse-one-line-lookml, fix/view-usage-edges, fix/explores-in-included-files, fix/say-not-checked, fix/impact-scope-complete, in that order): each stands alone on main, but all five edit this log and the changelog, and some touch the same functions, so every one after the first needs a small merge. Follow-up: an explore that only other explores extend is still called dead when nobody queries it by name.

### What changed

- `ir/lineage.py` (new) is the one walk over use edges. The orphan check, the dead-code register, the PDT ledger, impact and scope all read it.
- The resolver emits `view→sql_table_ref`, `explore→sql_table_ref` and `view→explore_source`; an explore's base view is `from`, else `view_name`, else its name; `extends` in a refinement adds a parent (a second plain declaration of a name does not).
- An `explore_source` means the explore of the querying model when there is one, else every explore of that name.
- Refinements of objects the repo does not declare (an imported project's) count as uses: `graph.metadata["used_by_imported"]`.
- `table_consumers` replaces `direct_view_consumers`: whose own table is read, so inherited consumers still do not hide an unused parent PDT.
- The workbench graph takes zombie views from the register instead of deriving them again.
- `IR_FORMAT` 3.

### Gates

pytest 789 passed. ruff check + format --check clean; mypy clean; `gen_reference.py --check` clean; both CONTRIBUTING `strata check` runs exit 0. Two tests fail here and on main at 0077dbb alike, because of the machine: `test_rollback_finishes_when_a_restore_fails` (run as root) and `test_provenance_never_runs_the_repos_fsmonitor_hook` (its positive control: this git does not run the hook). The new tests fail on main.
