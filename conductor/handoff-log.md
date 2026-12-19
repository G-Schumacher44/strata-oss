# Handoff Log

Current active handoff block only — older entries move to `handoff-archive.md`.

## Date: 2026-12-18 — release/0.2.0-prep (version 0.2.0; verbatim Apache-2.0 LICENSE + NOTICE)

Commit: (this branch; the PR squash-merges)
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

### Gates

See the PR body for this run's pytest / ruff / build / version-check output.
