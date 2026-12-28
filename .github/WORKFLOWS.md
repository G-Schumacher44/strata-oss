# .github — Workflows and Automation

## Workflows

| Workflow | Trigger | What it does |
|---|---|---|
| [`strata-ci.yml`](workflows/strata-ci.yml) | Push/PR to `dev`, `main` | Full test suite, fixture checks across all 3 playgrounds, MCP preflight, generate-schema dry run |
| [`strata-pr.yml`](workflows/strata-pr.yml) | Every PR | **StrataBot** — posts LookML impact analysis as a PR comment, or "No LookML files modified" |
| [`strata-weekly.yml`](workflows/strata-weekly.yml) | Monday 08:00 UTC (or manual) | Runs governance check + outputs against all 3 playgrounds; notification dry run |
| [`release.yml`](workflows/release.yml) | Tag push (`v*.*.*`) | Builds wheel + sdist via hatchling, publishes to PyPI (trusted publishing), then to the official MCP Registry via GitHub OIDC (`mcp-publisher`, pinned and cosign-verified; no manual `mcp-publisher` run), then creates GitHub Release with generated notes |
| [`review-gate.yml`](workflows/review-gate.yml) | PR opened, updated, reopened or marked ready | Runs the `review-pantheon` review action when the repo variable `REVIEW_GATE_ENABLED` is `true`; skips drafts and Dependabot PRs |
| [`setup-oss.yml`](workflows/setup-oss.yml) | Manual (`workflow_dispatch`) | Creates or updates the repo's issue labels and topics |

---

## StrataBot — LookML PR Impact Analysis

`strata-pr.yml` posts an automated comment on every PR. When `.lkml` files changed, it runs
`strata_validation_scope` against the changed files and reports which explores are in the
minimum revalidation set.

**Example comment:**

```
## Strata LookML Impact Analysis

Changed files: `views/orders.view.lkml`, `views/users.view.lkml`

| Explore | Model | Impacted Views |
|---|---|---|
| orders | enterprise | orders, users, inventory |
| orders_daily | enterprise | orders, users |

3 explores in revalidation scope. Run `strata check` before merging.
```

### How it works

1. On PR open/update, diffs changed `.lkml` files against the PR base
2. Runs `scripts/pr_comment.py --repo . --changed <files> --pr <number>`
3. Posts or updates a comment via `GH_TOKEN` (auto-provided — no secrets to configure)

### Enabling StrataBot on your repo

The workflow works in this repo as is. It installs this checkout and runs a script from it, so
to use it elsewhere, install `strata-lookml` from PyPI in the install step and copy
`scripts/pr_comment.py` into your repo.

---

## Required Secrets

| Secret | Used by | Notes |
|---|---|---|
| `GITHUB_TOKEN` | All workflows | Auto-provided by GitHub Actions |
| `CLAUDE_CODE_OAUTH_TOKEN` | `review-gate.yml` | Only when `REVIEW_GATE_ENABLED` is `true` |

The Strata workflows never connect to Looker or BigQuery. They run on the included playground
fixtures and need no secret beyond the auto-provided `GITHUB_TOKEN`.
