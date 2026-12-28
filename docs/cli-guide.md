# Strata CLI Reference

Install with `pip install strata-lookml` (or run any command as `uvx --from strata-lookml strata ...`); from a clone, use `pip install -e .`. Run `strata <command> --help` for full options.

---

## Command Summary

19 commands. Every option is in [reference.md](reference.md#cli), which is generated from the CLI itself.

| Command | What it does |
|---|---|
| `strata ack` | Acknowledge findings by id (stored in `~/.strata/triage/`, never in the repo) |
| `strata auth` | Authenticate with Looker and manage local OAuth tokens |
| `strata bootstrap` | Scaffold Strata into a repo — conductor/, .mcp.json, config |
| `strata build` | Parse LookML and write the IR cache (`~/.strata/cache/`) |
| `strata chart` | Render charts to self-contained HTML |
| `strata check` | Offline governance gates — dead code, drift, PDT, verdict validation |
| `strata clean` | Remove the `output/` directories `strata outputs` wrote, the repo's IR cache entry, legacy in-repo `strata_ir.db`, `__pycache__` |
| `strata conductor` | Manage slice-based agent workflow and handoffs |
| `strata diff` | Findings a branch introduces or fixes, against production usage |
| `strata dashboard` | Alias of `strata workbench`; `--out DIR` writes the workbench as one static, read-only HTML file |
| `strata findings` | List findings with triage status — table, `file:line:` lines for fzf/vim, or JSON |
| `strata generate-schema` | Pull BigQuery INFORMATION_SCHEMA facts for drift checks |
| `strata mcp` | Run, validate, and inspect MCP server configuration |
| `strata outputs` | Write 9 JSON artifacts to an output directory |
| `strata query` | Inspect the IR from the terminal |
| `strata skill` | List bundled skills or print a skill procedure |
| `strata unack` | Withdraw acknowledgements by id |
| `strata validate` | Conductor spine check — handoff format, active slice, replay facts |
| `strata workbench` | Serve the local triage workbench (findings, overview, a page per object) |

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

`--repo` wins, then the `STRATA_REPO_PATH` env var. If neither is set, it depends on the command:

| Commands | Fallback |
|---|---|
| `query`, `findings`, `ack`, `unack`, `validate`, `mcp` | `~/.strata/config.json` → `{ "repo_path": "/path/to/your/lookml" }`, then the current directory |
| `check`, `diff`, `clean`, `bootstrap`, `conductor` | The current directory |
| `build`, `outputs`, `workbench`, `dashboard`, `generate-schema` | None: exits 2 and asks for `--repo` |

`validate` takes `--project-root` instead of `--repo`. `mcp run` and `mcp validate` have no `--repo`.

`strata bootstrap` creates `~/.strata/config.json` during setup.

---

## Environment Variables

| Variable | Used by | Description |
|---|---|---|
| `STRATA_REPO_PATH` | MCP server, CLI | Path to the LookML repo |
| `STRATA_USAGE_FIXTURE` | MCP server, every command with `--usage-fixture` | Usage facts JSON for L1 enrichment |
| `STRATA_SCHEMA_FIXTURE` | MCP server, every command with `--schema-fixture` | Schema facts JSON for drift detection |
| `STRATA_CACHE_PATH` | MCP server, `strata build`, `strata mcp` | Override the IR cache path (default `~/.strata/cache/<repo-name>-<hash>.db`) |
| `STRATA_SKILLS_PATH` | MCP server | Override bundled skills directory |
| `STRATA_CHARTS_PATH` | MCP server | Override bundled chart templates |
| `STRATA_CONDUCTOR_PATH` | MCP server | Override conductor directory path |
| `CONDUCTOR_PROJECT_ROOT` | `strata validate` | Project root for spine validation |
| `STRATA_BQ_PROJECT` | `strata generate-schema`, BQ skills | GCP project for 2-part table names (`dataset.table`); not needed when LookML uses fully-qualified 3-part names — gcloud default project is used otherwise |
| `STRATA_COST_THRESHOLD_GB` | `bq_query_guardrail` (grain_validator, sql_builder, sql_optimizer) | Max GB these skills tell an agent to allow for a dry run (default: 100 GB). No Strata code enforces it, so do not rely on it as a cost limit |
| `STRATA_WORKBENCH_URL` | `strata findings`, `strata check`, `strata workbench`, MCP server | Base URL for links to workbench pages (same as `--workbench-url`) |
| `LOOKER_URL` | `strata auth login` | Looker UI host URL (same as `--looker-url`) |
| `LOOKER_API_URL` | `strata auth login` | Looker API host URL (same as `--api-url`) |
| `CONDUCTOR_VALIDATION_LOG` | `strata validate` | Override the validation log path (default `~/.strata/logs/validation-<repo-name>-<hash>.log`) |
| `STRATA_HANDOFF_TTL_DAYS` | `strata validate` | Max age of handoff log before TTL warning (default: 14) |

---

## Output Artifacts

`strata outputs` writes 9 JSON files per run. One whose check did not run holds `null`; `[]` means the
check ran and found nothing. The output is deterministic: the same repo and facts give the same files.

| File | Content |
|---|---|
| `catalog.json` | Full explore/view/field inventory |
| `usage_summary.json` | Query counts, dead/active totals, period metadata |
| `dead_code_register.json` | Dead explores + orphan views + zombie views with dual evidence |
| `pdt_ledger.json` | All PDTs: build counts, costs, explore backers, status |
| `schema_drift.json` | Missing column/table hits with field → table → source traceability |
| `migration_impact.json` | One entry per physical table: the views, explores and fields that read it |
| `cleanup_roadmap.json` | Cleanup steps in order: dead code, PDTs (with cost), schema drift |
| `not_loaded.json` | Views and explores named in the repo but not declared in it, with file and line |
| `validation_scope.json` | `changed`, `explores` and `unmatched` for the objects in `--validation-scope-fixture`; empty without it |

---

## Exit Codes And Errors

Exit codes: `0` success, `1` failure (not found, invalid input, missing repo or no `.lkml`
files, failed gate), `2` usage error (unknown option, missing argument). Errors go to stderr as
`Error: <message>` with a `Hint: <next step>` line when there is one. Commands that print JSON
(`strata query ...`, `strata build --json`, `strata auth status`) also print the error to stdout
as JSON, so scripts can branch on `code`:

```json
{"error": "field not found: orders.nope", "code": "not_found", "hint": "Search field names with strata_find_field (CLI: strata query find-field)."}
```

`code` is `not_found` or `invalid_input`; `hint` may be `null`. Over MCP the same failures come
back as tool errors (`isError: true`) with the message and hint as text.

---

[← Strata README](../README.md) · [Docs index](./README.md)
