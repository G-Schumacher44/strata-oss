# Strata — Playgrounds and Testing

Three offline playgrounds ship with the repo. Every finding in the README is sourced from actual
output artifacts against these playgrounds. No Looker instance, no BigQuery credentials required.

> **Synthetic data:** `gcs_analytics` and `enterprise_mono` are synthetic fixtures authored for
> Strata, and every dollar figure in these docs comes from those fixtures. The figures are
> illustrative, not measurements of any real warehouse.

---

## The Playgrounds

| | thelook | gcs_analytics | enterprise_mono |
|---|---|---|---|
| **Purpose** | Parser + resolver baseline | L1 enrichment + drift | Enterprise stress test |
| **Models** | 2 | 2 | 19 |
| **Explores** | 8 | 7 | 34 |
| **PDTs** | 2 | 2 | 5 |
| **Cross-model extends** | No | No | Yes |
| **Schema fixtures** | Yes | Yes | Yes |
| **Legacy clusters** | No | No | Yes (3 decommissioned models) |

Each playground ships with matching fixture JSON files in `tests/fixtures/` that simulate
Looker System Activity API responses.

**Fixture provenance.** `thelook` is a git submodule pointing at a fork of Google's public,
archived `looker-open-source/thelook` demo repo (which carries no license file), extended with
Strata playground files. It is used only as a test fixture and is not redistributed in the PyPI
package (the sdist and wheel include only `src/`, `README.md`, `LICENSE`, `NOTICE`,
`THIRD_PARTY_NOTICES` and `pyproject.toml`). No license to its upstream contents is claimed. `gcs_analytics` and
`enterprise_mono` are synthetic fixtures authored for Strata.

---

## Running the Playgrounds

`thelook` and `gcs_analytics` are git submodules. If you cloned without `--recurse-submodules`, run
`git submodule update --init --recursive` first.

`strata check` gates integrity and prints each playground's finding counts. The scenario
assertions (each playground still shows the dead code, PDT and drift findings it was built to
show) are pytest cases: `python -m pytest tests/test_scenarios.py`.

```bash
# gcs_analytics (default — L1 enrichment, PDT cost, schema drift)
strata check \
  --repo tests/lookml/gcs_analytics \
  --usage-fixture tests/fixtures/gcs_usage_facts.json \
  --schema-fixture tests/fixtures/gcs_schema_facts.json

# thelook (structural baseline — parse, resolve, extends)
strata check \
  --repo tests/lookml/thelook \
  --usage-fixture tests/fixtures/playground_usage_facts.json \
  --schema-fixture tests/fixtures/playground_schema_facts.json

# enterprise_mono (full stress test — cross-model, zombie PDTs, drift at scale)
strata check \
  --repo tests/lookml/enterprise_mono \
  --usage-fixture tests/fixtures/enterprise_usage_facts.json \
  --schema-fixture tests/fixtures/enterprise_schema_facts.json

# Generate full output artifacts (catalog, dead code, PDT ledger, drift, roadmap)
strata outputs \
  --repo tests/lookml/enterprise_mono \
  --usage-fixture tests/fixtures/enterprise_usage_facts.json \
  --schema-fixture tests/fixtures/enterprise_schema_facts.json \
  --out output/enterprise_mono
```

---

## Developer Testing and Linting

Strata maintains a strict linting and type-checking standard.

### Local Checks

Before pushing changes, run the commands CI runs:

```bash
ruff check src/ tests/ scripts/
ruff format --check src/ tests/ scripts/
mypy src/strata_lookml --ignore-missing-imports
```

1. **Ruff check**: Catches style violations, unused imports, and common bugs.
2. **Ruff format**: Checks the formatting.
3. **Mypy**: Validates type safety across `src/strata_lookml`.

To auto-fix style and format issues:

```bash
ruff check --fix src/ tests/ scripts/
ruff format src/ tests/ scripts/
```

### Pre-commit

We use `pre-commit` to ensure all commits meet these standards. Install the hooks locally:

```bash
pip install pre-commit
pre-commit install
```

### CI Pipeline

Our GitHub Actions workflow (`strata-ci.yml`) executes the following on every push and PR:
- `ruff check src/ tests/ scripts/`
- `ruff format --check src/ tests/ scripts/`
- `mypy src/strata_lookml --ignore-missing-imports`
- `python -m pytest`
- `strata check` and `strata outputs` on the three playgrounds, plus smaller smoke steps

---

## Scenario 1 — Structural (thelook)

**What it proves:** LookML parse, graph build, extends/refinement resolution, orphan detection.

**Expected:** 0 resolution errors. Every deterministic verdict has evidence. `strata check` also
counts 1 `unresolved` name: `order_items_extended` is based on a view that is not declared.

**Findings:**
- 6 dead items: 4 dead explores + 1 orphan view + 1 zombie view
- 1 zombie PDT: `pdt_daily_revenue`, $432 in the synthetic usage fixture
- 1 schema drift hit on `analytics.marketing_campaigns` (2-part name, ambiguous BQ project mapping)

---

## Scenario 2 — L1 Enrichment (gcs_analytics)

**What it proves:** Usage fixtures enrich the IR with dead-code evidence, PDT costs, schema
drift, and period metadata without any live dependency.

**Expected:** 9 output artifacts under `output/gcs_analytics/`.

**Findings:**
- 6 dead items: 2 dead explores + 2 orphan views + 2 zombie views
- 1 unused PDT: `pdt_retention_signals` — $156/30d (synthetic demo fixture), no explore backer
- 1 schema drift hit: `fct_demand_forecast` is missing from the schema fixture

---

## Scenario 3 — Enterprise at Scale (enterprise_mono)

**What it proves:** Cross-model extends chains, zombie PDT cost visibility, schema drift
across legacy views, legacy connection clusters, and dead-explore detection at scale.

**Expected:**
- 34 explores across 19 models, 0 resolution errors
- 6 dead explores (3 legacy_redshift + 2 zombie-PDT-backer + 1 broken connection)
- 5 zombie views
- 2 zombie PDTs: $63,750/30d (~$765K/year; synthetic demo fixture), backed exclusively by dead explores
- 14 schema drift hits across 3 legacy tables

---

## Full Findings

See [`docs/testing-findings.md`](./testing-findings.md) for the complete findings including:
- Full dead code registers per playground
- PDT ledger detail
- Schema drift column-by-column breakdown
- Agentic Haiku benchmark results (~15K tokens per playground, 3/3 autonomous pass)
- CTE false positive analysis and fix
- Risk surface coverage matrix
- Known gaps

---

## Live Looker (opt-in)

Offline CI must pass without this. For live mode:

```bash
strata auth login --looker-url https://your-instance.looker.com
strata outputs --repo /path/to/your/lookml --looker-url https://your-instance.looker.com
```

Token stored at `~/.strata/tokens.json` (file 0600, directory 0700). Looker URLs must be
`https://`; `http://` is accepted only for `localhost`/`127.0.0.1`. Looker OAuth is not yet
validated against a live instance — see [Security Hardening](./security-hardening.md#looker-oauth).

---

[← Strata README](../README.md) · [Docs index](./README.md)
