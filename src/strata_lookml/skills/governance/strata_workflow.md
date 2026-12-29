# Strata Workflow Skill

A step-by-step guide for running the full Strata analysis pipeline. Intended for agents
that can execute shell commands and read JSON — no codebase knowledge required.

---

## Prerequisites

- Python virtualenv at `.venv/` (run `python -m venv .venv && pip install -e .` once)
- A LookML repo cloned locally (path = `<REPO_PATH>`)
- Optional: a usage facts JSON file (see §3 below)
- Optional: a schema facts JSON file (see §4 below)

---

## Step 1 — Run the gate

```bash
strata check \
  --repo tests/lookml/gcs_analytics \
  --usage-fixture tests/fixtures/gcs_usage_facts.json \
  --schema-fixture tests/fixtures/gcs_schema_facts.json
```

This runs the integrity gate (unresolved extends, verdict evidence) and prints finding counts. It
writes nothing and runs no tests. Run `strata outputs` (step 3) for the JSON files.

If it fails, stop and report the error. Do not proceed to the dashboard.

---

## Step 2 — View the dashboard

```bash
strata dashboard \
  --repo tests/lookml/gcs_analytics \
  --usage-fixture tests/fixtures/gcs_usage_facts.json \
  --schema-fixture tests/fixtures/gcs_schema_facts.json
```

Opens `http://127.0.0.1:8765/findings` in your browser (the URL printed is the one bound). For a file
you can open without a server, add `--out output/gcs_analytics`. It writes
`output/gcs_analytics/dashboard.html` and starts no server.

If 8765 is busy, `strata dashboard` falls back to the next free port (8766-8785) and prints
the URL it bound. An explicit `--port` that is busy fails with an error instead, so pick another
port or omit the flag.

---

## Step 3 — Run against a different LookML repo

```bash
strata outputs \
  --repo <REPO_PATH> \
  --usage-fixture <USAGE_JSON> \
  --schema-fixture <SCHEMA_JSON> \
  --out output/<REPO_NAME>

strata dashboard \
  --repo <REPO_PATH> \
  --usage-fixture <USAGE_JSON> \
  --schema-fixture <SCHEMA_JSON>
```

Both `--usage-fixture` and `--schema-fixture` are optional. Without them, Strata
runs L0-only (structural analysis, no usage enrichment).

### Repo-agnostic config

Set `STRATA_REPO_PATH` in your shell and every command that reads a repo uses it. Or put the path in
`~/.strata/config.json`:

```json
{ "repo_path": "/path/to/your/lookml" }
```

Only `strata query`, `findings`, `ack`, `unack`, `validate` and `mcp` read that file. `strata check`,
`diff` and `clean` use the current directory instead. `strata build`, `outputs`, `dashboard` and
`generate-schema` need `--repo` or the variable.

---

## Step 4 — Understand the output files

All artifacts land in `output/<repo-name>/`:

| File | What it tells you |
|---|---|
| `catalog.json` | Every model/explore/view/field/PDT/table in the repo |
| `dead_code_register.json` | Views + explores with zero usage (candidates to deprecate) |
| `pdt_ledger.json` | Each PDT: build count, bytes, cost/period, status (used, unused, zombie, missing_build_facts, unmatched) |
| `cleanup_roadmap.json` | Action list in order: deprecate, review PDT cost, repair schema |
| `schema_drift.json` | IR references tables or columns absent from warehouse schema |
| `migration_impact.json` | Per physical table: which views and explores break if it changes |
| `not_loaded.json` | Views and explores the LookML names but the repo does not declare |
| `validation_scope.json` | Minimal explore set to revalidate for a set of changed files |
| `usage_summary.json` | Counts: explores, queries, dead, PDTs, schema drift issues |

---

## Step 5 — Interpret the findings

**Dead code** (`dead_code_register.json`): every record carries both reasons, so read what
`static_reason` says. "not used as an explore base ..." means no explore uses the view. "exists in
resolved IR" only means it was found, and the verdict rests on `usage_reason`. Check the usage
window before you remove it.

**PDT cost** (`pdt_ledger.json`): `status: "unused"` or `"zombie"` with
`estimated_cost_usd > 0` → removal candidate. Confirm with the explore team before deleting.

**Schema drift** (`schema_drift.json`): `missing_table` → LookML points at a table
that is not in your schema facts: dropped, renamed, or not exported.
`missing_column` → a field's SQL references a
column the warehouse doesn't have. Both are silent breakage; fix before the next deploy.

**Migration impact** (`migration_impact.json`): before touching a physical table,
check this file. It lists every view, explore, and field that will break.

---

## Usage Facts Format

If you have Looker System Activity data (or are building a fixture), the usage facts
JSON must follow this schema:

```json
{
  "period": {"start": "YYYY-MM-DD", "end": "YYYY-MM-DD", "days": 30},
  "explore_usage": [
    {"model": "my_model", "explore": "my_explore", "query_count": 120, "last_queried_at": "2026-06-06T08:00:00Z"}
  ],
  "content_references": [
    {"content_id": "dashboard_42", "content_type": "dashboard", "model": "my_model", "explore": "my_explore", "title": "Sales Overview"}
  ],
  "pdt_builds": [
    {"view": "my_pdt", "build_count": 30, "last_built_at": "2026-06-06T04:00:00Z", "bytes_processed": 5200000000, "estimated_cost_usd": 28.0}
  ]
}
```

`period` is optional but strongly recommended — without it the dashboard shows
"period unknown" instead of "last 30 days".

---

## Schema Facts Format

```json
{
  "tables": [
    {"name": "project.dataset.table", "columns": ["col1", "col2", "col3"]}
  ]
}
```

Table names must match the `sql_table_name` values in your LookML (without backticks).

---

## Capability Tiers

Strata is offline-first. It gains additional abilities when external data is available,
but its core never makes HTTP calls.

| Tier | What you provide | What Strata adds |
|---|---|---|
| L0 only | LookML repo | Structural analysis, extends chain, orphans |
| + usage fixture | Usage JSON | Dead code register, PDT ledger, cleanup roadmap |
| + schema fixture | Schema JSON | Schema drift, migration impact |
| + BQ MCP | Agent fetches schema via bq_query → writes schema JSON | Same as above, but live |
| + Looker MCP | Agent fetches usage via Looker API → writes usage JSON | Same as above, but live |
| + Looker live | `strata auth login --looker-url <url>`, then `strata outputs --looker-url <url>` | Usage + cost pulled directly from Looker System Activity (at most 5,000 rows per query; it stops with an error at that limit) |

For BQ schema via MCP: query `INFORMATION_SCHEMA.COLUMNS` in your project, write
the result as schema facts JSON, pass with `--schema-fixture`.

---

## MCP Interactive Investigation

Strata runs as a stdio MCP server (`.mcp.json` in project root). Claude Code loads it
automatically. The MCP tools are read-only queries over the pre-built IR graph.

Start the server manually or via the project config:
```bash
strata mcp run                       # uses STRATA_REPO_PATH env var
STRATA_REPO_PATH=tests/lookml/gcs_analytics \
STRATA_USAGE_FIXTURE=tests/fixtures/gcs_usage_facts.json \
strata mcp run                       # switch playground via env
```

Validate before opening your AI client:
```bash
strata mcp validate
```

### Workflow 1 — Dead Code Audit

```
strata_ir_status          # confirm IR built, check explore/view counts
strata_usage_summary      # dead_code_count > 0 → proceed
strata_dead_code_register # full list: [explore] and [view] kinds
strata_explore_deps       # for each dead explore: verify joins before recommending removal
```

Every record carries both reasons. Read `static_reason`: "not used as an explore base ..." means no
explore uses the view. "exists in resolved IR" only means it was found, and the verdict rests on
`usage_reason`. Check the usage window before you flag it for removal.

### Workflow 2 — PDT Cost Audit

```
strata_usage_summary  # pdt_count, unused_pdt_count
strata_pdt_costs      # sorted by view name: sort by estimated_cost_usd yourself; act on "zombie" and "unused"
```

Two statuses matter:
- `zombie`: every explore that uses the PDT is in the dead code register
- `unused`: no explore uses it

`used_by_explores` lists the consumers. Look them up in the `strata_dead_code_register` output to
confirm they have zero queries before recommending deletion.

enterprise_mono example (synthetic demo fixture): $63,750/30d → ~$765K/yr in zombie compute from 2 PDTs
(`pdt_attribution_full_funnel` backed by `dead_finance_v2`,
`pdt_customer_value_score` backed by `dead_orders_v2`).

### Workflow 3 — Schema Drift Review

```
strata_usage_summary  # schema_drift_count > 0 → proceed
strata_schema_drift   # list: missing_column vs missing_table
strata_query_field    # for each missing_column hit: inspect field SQL to confirm column name
```

`missing_column` records are real drift — the field SQL references `${TABLE}.column_name`
but the warehouse schema doesn't have that column. These are silent breakage.

`missing_table` records mean the table is not in your schema facts: dropped, renamed, or not
exported. Check the warehouse before you dismiss one.

### Workflow 4 — PR Impact / Validation Scope

```
strata_validation_scope(changed=["view:my_view", "explore:my_explore"])
# Returns: explores that must be revalidated before merging
strata_impact(physical_table="project.dataset.table")
# Returns: views, explores, fields that break if this table changes
```

Use `validation_scope` before merging a PR that touches LookML views. Use `impact` before
any warehouse schema migration (column drop, table rename, dataset reorganization).

---

## Available Playgrounds

Three reference repos in `tests/lookml/` with matching fixtures in `tests/fixtures/`:

| Playground | Models | Explores | Focus |
|---|---|---|---|
| `thelook` | 2 | 8 | Basic extends, dead explores, one used and one zombie PDT |
| `gcs_analytics` | 2 | 7 | Gold/silver layer, legacy explores, PDT cost |
| `enterprise_mono` | 19 | 34 | Cross-model extends, zombie PDTs ($765K/yr, synthetic), 3 legacy connections, schema drift |

Run any playground:

```bash
# thelook
strata check --repo tests/lookml/thelook \
  --usage-fixture tests/fixtures/playground_usage_facts.json \
  --schema-fixture tests/fixtures/playground_schema_facts.json

# gcs_analytics
strata check --repo tests/lookml/gcs_analytics \
  --usage-fixture tests/fixtures/gcs_usage_facts.json \
  --schema-fixture tests/fixtures/gcs_schema_facts.json

# enterprise_mono
strata check --repo tests/lookml/enterprise_mono \
  --usage-fixture tests/fixtures/enterprise_usage_facts.json \
  --schema-fixture tests/fixtures/enterprise_schema_facts.json
```

The enterprise_mono playground demonstrates the G4 scenario: two PDTs
(`pdt_customer_value_score` + `pdt_attribution_full_funnel`) running at $63,750/month
backed only by explores with zero queries — $765K/year in zombie compute surfaced
(synthetic demo fixture; illustrative figures).
