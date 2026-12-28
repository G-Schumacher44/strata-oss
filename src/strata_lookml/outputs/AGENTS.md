# Outputs Layer

**Entry point:** `build_artifacts(graph)` and `write_artifacts(graph, out_dir)`

---

## What this layer is

Takes an enriched `IRGraph` (L0 + L1) and produces deterministic JSON artifacts and
notification and PR comment text. No analysis happens here — it serializes what L0/L1 computed.

## Hard constraints

- **Deterministic.** Given the same `IRGraph`, output must be identical every run.
  No timestamps, no random ordering, no non-deterministic sets in output JSON.
- **No LLM calls.** Pure serialization and HTML templating.
- **No graph mutation.** This layer reads `graph` — it never modifies `metadata`.

## The 9 artifacts

`build_artifacts(graph)` returns a dict with these keys:

| Artifact | Source in graph.metadata |
|---|---|
| `catalog` | All IR nodes — views, explores, fields, PDTs, physical tables |
| `dead_code_register` | `l1.dead_code` — explores + zombie views with dual evidence |
| `pdt_ledger` | `l1.pdt_ledger` — PDT build cost, status, explore backers |
| `schema_drift` | `l1.schema_drift` — column-level drift hits |
| `usage_summary` | Aggregated counts from `l1` |
| `cleanup_roadmap` | Remediation items: dead code, then PDTs, then schema drift |
| `migration_impact` | Per physical table: the views, explores and fields that read it |
| `not_loaded` | Views and explores the LookML names but the repo does not declare |
| `validation_scope` | Changed → impacted explore set (populated if `validation_scope_inputs` set) |

`write_artifacts(graph, out_dir)` calls `build_artifacts` then writes each to `out_dir/<name>.json`.

## Files

| File | Responsibility |
|---|---|
| `artifacts.py` | `build_artifacts()`, `write_artifacts()` — the 9 JSON outputs |
| `notifications.py` | `build_slack_payload()`, `build_jira_tickets()` — notification payloads |
| `pr_report.py` | `build_pr_comment()` — markdown PR impact comment (used by StrataBot) |

## Dashboard

The HTML views are the workbench (`strata_lookml/workbench/`): the live server and its static
export (`workbench/export.py`, `strata workbench --out`) render the same pages. Nothing in this
package builds HTML.
