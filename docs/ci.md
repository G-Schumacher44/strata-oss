# Strata in CI

Run `strata check` on every pull request to stop broken LookML, and optionally new dead code, zombie PDTs
or schema drift, before it merges. It needs no Looker login.

## The gate

```bash
strata check --repo . --usage-fixture usage_facts.json --schema-fixture schema_facts.json
```

No Looker instance, no credentials, no flaky API calls. By default the gate fails only on
integrity: a missing repo or no `.lkml` files, a file that cannot be parsed (the rest is still
analysed), an unresolved `extends` (missing target or cycle), or a verdict that breaks the evidence contract. Dead code, unused and zombie PDTs, and
schema drift are counted and printed; add `--fail-on` to make any of them fail the build:

```bash
strata check --repo . --schema-fixture schema_facts.json --fail-on drift
strata check --repo . --usage-fixture usage_facts.json --schema-fixture schema_facts.json --fail-on all
```

Categories: `orphan-view`, `unresolved`, `dead-code`, `unused-pdt`, `zombie-pdt`, `drift`
(comma-separated), or `all` / `none` (default). `orphan-view` (a view nothing uses) and
`unresolved` (a view or explore that is named but not declared) need no facts; with usage facts
the unused views are listed under `dead-code` instead. The usage categories need
`--usage-fixture` and `drift` needs `--schema-fixture`; asking for one without its facts is a
usage error, never a silent pass. In a repo that includes files from another project
(`include: "//project/..."`), a name this repo does not declare is noted as not loaded, not
reported as a failure, where the model that reads it also includes such a file. Elsewhere it is
reported as usual.
Exit codes: `0` passed, `1` gate failed, `2` usage error. `--json` prints
`{"passed", "failures": [{"category", "id", "message"}], "counts", "notes"}`; `counts` has every
category, `null` where it was not checked, and `notes` says what a loaded check could not
cover.

**Adopting on a legacy repo.** Record today's findings once, commit the file, and gate on new
ones only:

```bash
strata check --repo . --usage-fixture usage_facts.json --schema-fixture schema_facts.json \
  --write-baseline strata-baseline.json          # commit strata-baseline.json
strata check --repo . --usage-fixture usage_facts.json --schema-fixture schema_facts.json \
  --fail-on all --baseline strata-baseline.json  # fails only on findings not in the baseline
```

The baseline is JSON (`{"version": 1, "findings": {category: [sorted ids]}}`), sorted so it
diffs cleanly. Baselined ids are subtracted before `--fail-on` applies. Ids that no longer
exist are listed as stale (a warning, and `stale_baseline_ids` in `--json`; never a failure) so
you can regenerate and shrink the file. Integrity failures are never baselined. A missing or
unparseable baseline is a usage error (exit `2`). With `--baseline`, `--json` also reports
`baselined`, the number of findings it suppressed.

**What does my branch change?** In Looker dev mode your work is a git branch, and Strata
analyses whatever is checked out; usage evidence always comes from production. `strata diff`
compares two refs against the same fixtures and classifies every finding id as new, fixed or
unchanged:

```bash
strata diff main --usage-fixture usage_facts.json                  # main vs your working tree
strata diff origin/main my-branch --usage-fixture usage_facts.json --fail-on-new --json
```

`--fail-on-new` exits `1` if the head introduces any finding (a CI check for "does this PR add
dead code?"). `--json` prints `{"base": {"ref", "commit"}, "head": {...}, "new": [records],
"fixed": [records], "unchanged_count", "not_checked", "notes"}`. `not_checked` names each category
that had no facts, which is not the same as clean. Refs are exported read-only with `git archive`
into a temp directory, so nothing is created in your repo; `git archive` leaves out submodule
contents. Every `strata check --json` and `strata build` also records the analysed
`source: {commit, branch, dirty}` when the repo is a git checkout. A submodule counts as dirty when it
is on another commit, not when files inside it have uncommitted edits.

When Strata runs Git on your project it ignores some of that project's Git settings. Filters from your
global config, such as Git LFS, still apply. A project that sets its own filters needs Git 2.31 or
later.

## The workflows in this repo

Strata ships two decoupled CI workflows: a **hard gate** that blocks the build on
test failures, and a **soft gate** that posts advisory PR review without breaking it.

### PR comment bot (soft gate)

`strata-pr.yml` runs on **every PR** and posts a single, self-updating comment with
impact analysis — which explores break, validation scope, blast radius — plus the
Conductor spine check (`strata validate`). The comment is upserted in place on each
push (no duplicate comments), and a failing `strata validate` is surfaced in the
comment **without** failing the build, so quick human fixes aren't blocked.

```yaml
# .github/workflows/strata-pr.yml  (included in repo)
on:
  pull_request:
```

See [`.github/workflows/strata-pr.yml`](../.github/workflows/strata-pr.yml) and
[`scripts/pr_comment.py`](../scripts/pr_comment.py) for the full workflow.

### Test pipeline (hard gate)

`strata-ci.yml` runs lint (`ruff`), types (`mypy`), the test suite (`pytest`), and
offline `strata check` / `strata outputs` across the bundled playgrounds. `strata check` gates
integrity; the playground scenarios (each still shows its dead code, PDT and drift findings)
are pytest cases in `tests/test_scenarios.py`.

```yaml
# .github/workflows/strata-ci.yml
- name: Strata offline analysis
  run: |
    strata check \
      --repo . \
      --usage-fixture usage_facts.json \
      --schema-fixture schema_facts.json \
      --fail-on drift
```

Exits 0 if the gate passes, 1 if it fails. No Looker instance, no credentials, no flaky API calls.

---

[← Strata README](../README.md) · [Docs index](./README.md)
