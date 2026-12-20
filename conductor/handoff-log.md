# Handoff Log

Current active handoff block only — older entries move to `handoff-archive.md`.

## Date: 2026-12-18 — release/0.2.0-prep (version 0.2.0; verbatim Apache-2.0 LICENSE + NOTICE)

Commit: c35dab1 + review fixups
  (Latest implementation commit; the PR squash-merges.)
Post-merge: resolve the landed anchor with `gh pr view <n> --json mergeCommit`.
Conductor Mode: release prep — no code change.
Context Budget: low
Context Loaded: AGENTS.md, handoff-log, CHANGELOG, pyproject.toml, mcpb/{pyproject.toml,manifest.json}, server.json, .github/workflows/release.yml (tag-vs-version check), README licensing section, docs/testing.md.
Exact Next Steps: philosopher + pre-PR + pre-release reviews, PR into main, twin gate. Merge and the `v0.2.0` tag (which publishes to PyPI and the MCP registry) are the operator's.

### What changed

- Version 0.2.0 in all six fields: `pyproject.toml`; `mcpb/pyproject.toml` version and its `strata-lookml==` pin; `mcpb/manifest.json`; `server.json` top-level and `packages[0].version`.
- CHANGELOG: `[0.2.0] - 2026-12-18` under Unreleased. 0.1.9 (2026-11-03) was prepared but never published to PyPI, so its section is retitled as shipped in 0.2.0 and the link refs now compare v0.1.8...v0.2.0.
- LICENSE replaced with the verbatim apache.org LICENSE-2.0.txt (leading blank line removed). The old file was a reworded Apache 2.0 (licensee ~77% similar), so GitHub showed the license as Other.
- New NOTICE carries the copyright line. Root `THIRD_PARTY_LICENSES` renamed `THIRD_PARTY_NOTICES` (licensee otherwise reads the repo as NOASSERTION); the `src/strata_lookml/assets/` copy keeps its name. README, docs/testing.md and the sdist include updated; NOTICE added to the sdist include and to `license-files`.

- Security (second commit, from an audit): `_slice_file` refuses an `Active slice:` path that resolves outside `conductor/` (absolute, `..`, symlink; test in tests/test_cli.py); release.yml hardened (read-only default permissions, write only on github-release, no persisted checkout credentials, SHA-pinned actions, pinned hatchling and mcpb). Five lower findings deferred to a follow-up PR.
- Security (third commit): the same containment now covers `index.md` and `handoff-log.md` in conductor_state (shared `_contained_file`) and every conductor read in `strata validate` (`inside()`; outside paths fail with "points outside the project"); five new tests in tests/test_cli.py fail without the fix. Review: `read_status` itself refuses a symlinked-out `conductor/`, so the CLI and the MCP tool both do (fourth commit, after the PR twin gate caught the MCP path); validate survives symlink loops (RuntimeError on 3.11/3.12). Follow-up: consolidate validate onto conductor_state's parser/helper (validate bounds to the project, status to conductor/), and the deferred `.github/workflows` listing.

### Gates

pytest 761 passed at the fourth commit (748 before the security commits; local venv, not root; submodules initialised; pip + hatchling in the venv for the wheel test); ruff check + format --check clean on src/ tests/ scripts/; `python -m build` OK: wheel `dist-info/licenses/` has LICENSE + NOTICE, sdist has LICENSE, NOTICE, THIRD_PARTY_NOTICES; the release.yml tag check logic passes for 0.2.0 over all six fields; LICENSE diffs byte-equal to apache.org LICENSE-2.0.txt minus its leading blank line.
Reviews (pre-PR): socrates GO-with-changes, diogenes LEAN, plato COHERENT, artemis SHIP, pre-release GO-with-changes; none blocking. Applied: NOTICE added to the package file lists in README and docs/testing.md.
Open (operator): `docs/security-hardening.md:6` says "as of 0.1.9" (re-verify the write table before restating it for 0.2.0); the root THIRD_PARTY_NOTICES and the packaged assets/THIRD_PARTY_LICENSES are identical but nothing keeps them in sync; PyPI Trusted Publisher config for release.yml/env `pypi` can't be checked from the repo; first MCP registry listing.
