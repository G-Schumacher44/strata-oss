# Handoff Log

Current active handoff block only — older entries move to `handoff-archive.md`.

## Date: 2026-12-20 — fix/low-audit-findings (five low findings deferred from the 0.2.0 audit)

Commit: e382b5e
  (Latest implementation commit; the PR squash-merges.)
Conductor Mode: Patch — five independent hardening fixes, one PR.
Context Budget: medium
Context Loaded: AGENTS.md, handoff-log, bootstrap/plan.py, cli/{bootstrap,conductor,main,validate}.py, conductor_state.py, safe_paths.py, viz/render.py (+ the inline Vega bundles), provenance.py, outputs/artifacts.py, .github/workflows/{strata-pr,strata-weekly}.yml, docs/security-hardening.md.
Exact Next Steps: twin gate on the PR, then operator review. Follow-up filed: #101 (validate's git calls bypass the hardened prefix). PR #56 also rewrites this handoff block; whichever lands second resolves the handoff-log/archive conflict.

### What changed

- (a) `apply_plan(ops, root)` refuses the whole plan before any write when a contained op resolves outside the target repo (`check_containment`; `--dry-run` runs it too). `FileOp.contain=False` only on `~/.strata/config.json`. One containment test, `safe_paths.resolves_within`, now also backs `conductor_state._contained_file` and `validate`'s `inside()`. It treats a symlink loop as outside on every version: 3.13 `resolve()` no longer raises on a loop, so any symlink left in the result counts.
- (b) Chart files open with mode 0600. `CHART_CSP` meta: `default-src 'none'`, inline script + `'unsafe-eval'` (Vega compiles expressions with `Function`), inline style, `img-src data: blob:`. Checked in headless Chrome: the chart renders with a `calculate` transform under the policy, and the same page without `'unsafe-eval'` renders no marks (so the meta is enforced).
- (c) `_GIT_PREFIX` adds `-c core.fsmonitor=false`.
- (d) strata-pr.yml: changed files go `git diff -z` → NUL file in `$RUNNER_TEMP` → `mapfile -d ''` array. Base SHA and PR number go through `env:`. strata-weekly.yml: `id-token: write` removed (no OIDC step in the workflow).
- (e) `write_artifacts` writes `.strata-output`. `strata clean` removes `./output` when it is marked, or else its marked child directories (never symlinks), then `./output` if empty. `requires-python >=3.11.4` in both pyprojects and the mcpb manifest.

- PR review round 1 (CI Artemis + Codex): `safe_paths.write_text_no_follow` is now the one O_NOFOLLOW writer. The chart (`mode=0o600`, applied with fchmod, so an existing 0644 chart is tightened too) and `write_artifacts` (the marker and every JSON artifact; before this, the JSON writes followed symlinks) both use it.
- PR review round 2 (CI Artemis): `apply_plan` re-checks containment on the resolved path of each write just before writing, so a symlink swapped in after the plan check is refused and the run rolls back. The remaining window is between that realpath and the `os.replace`, in parent directories only (`os.replace` onto a final-component link replaces the link). Closing it fully would need openat-style traversal, which is out of proportion for a local CLI.

### Gates

pytest 782 passed (762 on main at d5736b0; +20: 15 bootstrap containment incl. a symlink swapped in after the plan check, 1 fsmonitor, 1 chart mode/CSP, 1 clean ownership, 2 outputs-no-symlink); ruff check + format --check clean; mypy clean; `gen_reference.py --check` clean. Touched suites (bootstrap, cli, diff) also pass on Python 3.11.14. Negative controls: disabling `check_containment` fails 14 tests; reverting to 0o644 fails the chart test; dropping the fsmonitor flag fails its test (that test has its own positive control, which shows a plain `git status` runs the hook); treating every output/ child as owned fails the clean test. The workflow change is only exercised by this PR's own strata-pr run.
