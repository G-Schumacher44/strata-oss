# scripts/

Helper scripts invoked by CI workflows and locally for maintenance tasks.
Not part of the installable package — all user-facing functionality lives in `strata` CLI.

## Scripts

| Script | Used by | What it does |
|---|---|---|
| `gen_reference.py` | `tests/test_docs_consistency.py` | Writes `docs/reference.md` (full CLI tree + MCP tool list + counts) from introspection; `--check` exits 1 if the committed file is stale. Rerun after changing any help string or tool docstring. |
| `pr_comment.py` | `.github/workflows/strata-pr.yml` | **StrataBot backend.** Detects changed `.lkml` files in a PR, runs `strata_validation_scope`, posts a formatted markdown impact comment via `gh`. |
| `notify.py` | CI / manual | Builds Slack and Jira notification payloads from `strata outputs` artifacts. Requires `--dry-run`, which prints them; sending is not implemented. |
| `generate_schema_facts.py` | Manual | Queries BigQuery `INFORMATION_SCHEMA.COLUMNS` for tables referenced in a LookML repo and writes `schema_facts.json`. Predecessor to `strata generate-schema` CLI. |
| `test_mcp_live.py` | Manual | Governance investigation driver — calls 10 of the MCP tools against a playground and prints a human-readable findings report. Its expected dead-code counts for `enterprise_mono` (the default) and `gcs_analytics` are out of date, so those two runs exit 1; `thelook` passes. |
| `check_dashboard_js_syntax.py` | `.github/workflows/strata-ci.yml` | Writes the workbench static export from fixture data and runs `node --check` on each inline `<script>` in it and on every hand-written workbench script (`assets/js/*.js`). Catches page-fatal JS syntax errors the Python test suite can't see. Requires `node` on `PATH`; skips (exit 0) if absent. |

## Running

```bash
# StrataBot — posts PR impact comment (requires GH_TOKEN)
python scripts/pr_comment.py --repo . --changed views/orders.view.lkml --pr 42

# Notifications dry run
python scripts/notify.py --artifacts output/enterprise_mono --dry-run

# Schema facts refresh
python scripts/generate_schema_facts.py \
  --repo tests/lookml/enterprise_mono \
  --out tests/fixtures/enterprise_schema_facts.json \
  --dry-run

# MCP tool smoke run
python scripts/test_mcp_live.py --playground thelook
```

## Adding scripts

Scripts here are one-off tools and CI glue. If a script becomes a regular user-facing
operation, promote it to a `strata <command>` CLI subcommand instead.
