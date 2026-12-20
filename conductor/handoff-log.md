# Handoff Log

Current active handoff block only — older entries move to `handoff-archive.md`.

## Date: 2026-12-20 — bughunt/ghost-pdt-detection (PR #56: unmatched PDT builds scoped to the project)

Commit: 3e7250c
  (Latest implementation commit; the PR squash-merges.)
Conductor Mode: Patch — L1 enrichment fix plus its consumers.
Context Budget: low
Context Loaded: AGENTS.md, handoff-log, l1/{looker,replay,fixtures,enrich,types}.py, every `pdt_ledger` consumer (gate.py, outputs/{artifacts,notifications}.py, mcp/tools.py, workbench/{overview,graph,detail}.py, synthesis/slices.py).
Exact Next Steps: twin gate on PR #56, then operator review. Follow-up: a build whose view name matches one of this project's PDTs is still credited to it even when it ran on another project's connection (builds are keyed by view name only).

### What changed

- Branch brought up to date with main (merge, no rebase).
- `PDTBuild.connections`: the Looker provider (`pdt_event_log.connection`, already requested) and replay rows (`connection`) record the connections each view's builds ran on; fixture facts may carry it.
- `_pdt_ledger`: build facts for a view that is not a PDT in the graph are dropped when every connection they ran on is absent from the project's `connection` nodes; the rest get status `unmatched` (was `ghost`). The event log has no field this provider requests that names the LookML project or model, so a shared connection cannot be resolved; `unmatched` says only what the data supports.
- `project_pdt_records` (l1/types.py) is the one filter that keeps `unmatched` rows out of project totals; consumers: workbench overview PDT spend, MCP `strata_usage_summary.pdt_count`, Slack payload cost. gate.py, the cleanup roadmap in outputs/artifacts.py and workbench/graph.py already select by status or by PDT node, so they never saw these rows.

### Gates

pytest 763 passed (761 on main after the merge plus two new tests; the old ghost test was rewritten); ruff check + format --check clean; mypy clean. Negative controls: disabling the connection filter fails both new tests; making `project_pdt_records` a pass-through fails the totals assertions.
