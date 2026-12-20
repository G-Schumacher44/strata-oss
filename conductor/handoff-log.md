# Handoff Log

Current active handoff block only — older entries move to `handoff-archive.md`.

## Date: 2026-12-19 — chore/dependabot-config (weekly Dependabot for pip and GitHub Actions)

Commit: 75242fa
  (Latest implementation commit; the PR squash-merges.)
Post-merge: resolve the landed anchor with `gh pr view <n> --json mergeCommit`.
Conductor Mode: patch — CI config only, no code change.
Context Budget: low
Context Loaded: AGENTS.md, handoff-log, pyproject.toml, mcpb/pyproject.toml, .gitmodules, .github/workflows (action pins), repo labels.
Exact Next Steps: CI + review gate on #98; operator merges (and adds the DCO sign-off CONTRIBUTING asks for, if wanted). After merge, Dependabot's first run opens grouped pip and actions PRs on Mondays.

### What changed

- New `.github/dependabot.yml`: `pip` at `/` and `github-actions` at `/`, weekly on Mondays, 5 open PRs max each; minor+patch pip bumps grouped, all action bumps grouped. `mcp` semver-major ignored (pyproject keeps `mcp<3` as policy). `mcpb/` skipped (its only dependency is the exact `strata-lookml` pin the release bumps). Fixture submodules under `tests/lookml/` not tracked. No custom labels, so Dependabot uses its default `dependencies` label.
- `review-gate.yml` skips PRs opened by `dependabot[bot]` (operator decision 2026-12-20): Dependabot runs can't read the repo's Claude token, and it stays out of an automated path fed by upstream text, so bumps merge on tests plus the operator's merge. A job skipped by its `if:` reports success to the required `review` check.
- The 0.2.0 release block moved to `handoff-archive.md`.

### Gates

`.github/dependabot.yml` parses as YAML (safe_load). No code or test change.
Open (operator): handoff convention (#48) and Commit-anchor convention (#23); #57/#96 Bug Hunt findings wait on draft PRs #56/#95.
