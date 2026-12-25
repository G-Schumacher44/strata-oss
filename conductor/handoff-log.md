# Handoff Log

Current active handoff block only — older entries move to `handoff-archive.md`.

## Date: 2026-12-25 — fix/impact-scope-complete (change impact is complete: tables from SQL, scope through files and inheritance, dimension groups)

Commit: pending (anchored in the next commit)
  (Latest implementation commit; the PR squash-merges.)
Conductor Mode: Patch — resolver, validation scope and field lookups.
Context Budget: medium
Context Loaded: AGENTS.md, handoff-log, ir/{resolver,parser,store}.py, identifiers.py, validation.py, mcp/{tools,server}.py, cli/query.py, l1/schema.py, outputs/pr_report.py, scripts/pr_comment.py, Looker's `dimension_group` reference.
Exact Next Steps: twin gate on the draft PR, then operator review. Merge order with the other four fixes for the 0.2.0 reading problems (fix/parse-one-line-lookml, fix/view-usage-edges, fix/explores-in-included-files, fix/say-not-checked, fix/impact-scope-complete, in that order): each stands alone on main, but all five edit this log and the changelog, and some touch the same functions, so every one after the first needs a small merge. Follow-up: words after FROM or JOIN in SQL comments and strings are still read as tables. A dimension and a dimension group of the same name share one field id, and the dimension wins.

### What changed

- `_derived_sql` hands `_sql_upstreams` the SQL a derived table runs (`sql`, `sql_create`, `create_process`). It used to scan the printed Python dict, where a newline is two characters, and the trigger SQL with it.
- `validation_scope`: a changed view reaches explores through every view that extends it, a changed table only those that read it. `FileIndex` maps a `.lkml` path to all it declares or refines; `explore:` and `model:` are accepted.
- `dimension_group` is a field kind. `field_node` finds the group behind `sent_date` or `days_to_reply`; drift reads `sql_start` and `sql_end` too.
- The `strata-pr` comment uses the same file mapping.
- `IR_FORMAT` 3.

### Gates

pytest 803 passed. ruff check + format --check clean; mypy clean; `gen_reference.py --check` clean; both CONTRIBUTING `strata check` runs exit 0. Two tests fail here and on main at 0077dbb alike, because of the machine: `test_rollback_finishes_when_a_restore_fails` (run as root) and `test_provenance_never_runs_the_repos_fsmonitor_hook` (its positive control: this git does not run the hook). The new tests fail on main.
