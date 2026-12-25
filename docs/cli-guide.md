# Strata CLI Reference

Install with `pip install strata-lookml` (or run any command as `uvx --from strata-lookml strata ...`); from a clone, use `pip install -e .`. Run `strata <command> --help` for full options.

---

## Command Summary

The complete command and option list is generated from the CLI itself: see [reference.md](reference.md#cli).

---

## Common Workflows

### First-time setup on a new repo
```bash
pip install strata-lookml          # or run each command via: uvx --from strata-lookml strata ...
strata bootstrap --repo /path/to/your/lookml
strata mcp validate
```

### Run offline governance check (the CI gate)
```bash
strata check \
  --repo /path/to/your/lookml \
  --usage-fixture /path/to/usage_facts.json \
  --schema-fixture /path/to/schema_facts.json
```

Fails (exit 1) on integrity only by default: missing repo or no `.lkml`, a file that cannot be
parsed (named with its line; the rest is still analysed), unresolved `extends`, a verdict that breaks the evidence contract. Findings are counted; `--fail-on` makes them fail:

```bash
strata check --repo . --schema-fixture schema_facts.json --fail-on drift
strata check --repo . --usage-fixture usage_facts.json --fail-on dead-code,zombie-pdt --json
```

`--fail-on` takes `orphan-view`, `unresolved` (both need no facts), `dead-code`, `unused-pdt`, `zombie-pdt`, `drift`, `all` or `none`. A
category without its fixture is a usage error (exit 2). `--json` prints
`{passed, failures: [{category, id, message}], counts, notes}`; `notes` says what a loaded check
could not cover, such as explores in files no model includes.

### Build IR cache (so MCP server loads instantly)
```bash
strata build \
  --repo /path/to/your/lookml \
  --usage-fixture /path/to/usage_facts.json
```

### Generate full output artifacts
```bash
strata outputs \
  --repo /path/to/your/lookml \
  --usage-fixture /path/to/usage_facts.json \
  --schema-fixture /path/to/schema_facts.json \
  --out output/my-repo
```

### Run against a playground to try it
```bash
strata check \
  --repo tests/lookml/enterprise_mono \
  --usage-fixture tests/fixtures/enterprise_usage_facts.json \
  --schema-fixture tests/fixtures/enterprise_schema_facts.json
```

### Render a chart
```bash
strata chart bar data.json --title "Revenue by Region" --open
strata chart list                   # see available templates
strata chart scatter usage.csv --open
```

### Navigate a ticket — find where things live in LookML
```bash
# Any anchor: BQ table, field name, view, explore, or .lkml file path
strata query navigate "project.dataset.orders"         # bq_table → impact blast radius
strata query find-field "user_id" --kind dimension     # field → find_field search
strata query navigate "orders"                         # view/explore → source + explore graph
strata query navigate "orders.lkml"                    # file → all views in that file

# Add ticket text to get change-type inference and "what to touch" guidance
strata query navigate "revenue" --ticket "add gross_margin_pct measure"

# Targets are cited as file:line where resolvable (e.g. orders.view.lkml:88)

# Machine-readable output for scripting
strata query navigate "revenue" --json | jq '.explores'

# Write the brief as a portable markdown artifact
strata query navigate "revenue" --ticket "add gross_margin_pct measure" --out brief.md

# Render a bar chart of field counts per affected view
strata query navigate "project.dataset.orders" --chart --open
```

### Find a field by name, SQL, or tag
```bash
strata query find-field "revenue"                     # search name + sql + label + description
strata query find-field "gross_revenue" --kind measure
strata query find-field "orders.created_date"         # finds the dimension group that makes it
strata query find-field "pii"                         # finds tags containing "pii"
```

### Map all views to their BQ tables
```bash
strata query view-sources                             # all views
strata query view-sources --model em_finance_reporting  # scoped to one model's explores
```

### Start the MCP server manually (for debugging)
```bash
STRATA_REPO_PATH=/path/to/your/lookml \
STRATA_USAGE_FIXTURE=/path/to/usage_facts.json \
strata mcp run
```

### Clean up generated artifacts
```bash
strata clean
strata clean --repo /path/to/your/lookml   # the repo's ~/.strata/cache entry, plus legacy
                                           # strata_ir.db + __pycache__ swept inside the repo;
                                           # output/ is only ever cleaned in the cwd, and only
                                           # the directories `strata outputs` wrote there
```

---

## Configuration

Strata resolves config in this order for most commands:

1. `STRATA_REPO_PATH` env var
2. `~/.strata/config.json` → `{ "repo_path": "/path/to/your/lookml" }`
3. Current working directory

`strata bootstrap` creates `~/.strata/config.json` during setup.

---

## Environment Variables

| Variable | Used by | Description |
|---|---|---|
| `STRATA_REPO_PATH` | MCP server, CLI | Path to the LookML repo |
| `STRATA_USAGE_FIXTURE` | MCP server | Usage facts JSON for L1 enrichment |
| `STRATA_SCHEMA_FIXTURE` | MCP server | Schema facts JSON for drift detection |
| `STRATA_CACHE_PATH` | MCP server, `strata build`, `strata mcp` | Override the IR cache path (default `~/.strata/cache/<repo-name>-<hash>.db`) |
| `STRATA_SKILLS_PATH` | MCP server | Override bundled skills directory |
| `STRATA_CHARTS_PATH` | MCP server | Override bundled chart templates |
| `STRATA_CONDUCTOR_PATH` | MCP server | Override conductor directory path |
| `CONDUCTOR_PROJECT_ROOT` | `strata validate` | Project root for spine validation |
| `STRATA_BQ_PROJECT` | `strata generate-schema`, BQ skills | GCP project for 2-part table names (`dataset.table`); not needed when LookML uses fully-qualified 3-part names — gcloud default project is used otherwise |
| `STRATA_COST_THRESHOLD_GB` | `bq_query_guardrail` (grain_validator, sql_builder, sql_optimizer) | Max GB before dry-run halts on actual SQL queries — does not apply to INFORMATION_SCHEMA metadata calls (default: 100 GB) |
| `STRATA_HANDOFF_TTL_DAYS` | `strata validate` | Max age of handoff log before TTL warning (default: 14) |

---

## Output Artifacts

`strata outputs` writes 9 JSON files per run. One whose check did not run holds `null`; `[]` means the
check ran and found nothing.

| File | Content |
|---|---|
| `catalog.json` | Full explore/view/field inventory |
| `usage_summary.json` | Query counts, dead/active totals, period metadata |
| `dead_code_register.json` | Dead explores + orphan views + zombie views with dual evidence |
| `pdt_ledger.json` | All PDTs: build counts, costs, explore backers, status |
| `schema_drift.json` | Missing column/table hits with field → table → source traceability |
| `migration_impact.json` | Blast radius per explore (fields, joins, content) |
| `cleanup_roadmap.json` | Prioritized cleanup steps with cost/risk labels |
| `not_loaded.json` | Views and explores named in the repo but not declared in it, with file and line |
| `validation_scope.json` | What was and wasn't validated, offline tier, fixture period |

---

[← Strata README](../README.md) · [Docs index](./README.md)
