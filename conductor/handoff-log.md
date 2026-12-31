# Handoff Log

Current active handoff block only — older entries move to `handoff-archive.md`.

## Date: 2026-12-31 — fix/review-thread-ids (replies to review threads pass the public-text check)

Commit: 71a358c
  (The implementation commit; the PR squash-merges.)
Conductor Mode: Patch — repository tooling for contributors. The `strata-lookml` package is unchanged.
Context Budget: low
Context Loaded: AGENTS.md, CONTRIBUTING.md, handoff-log.
Exact Next Steps: operator review and merge.

### What changed

- `.claude/hooks/public-text-guard.py` lets a GitHub review thread id through where it only says which thread to act on. In a body, a title or other text it is still stopped, and the rest of the request is checked as before.
- A GraphQL request can write to several repositories. It counts as private only when this folder's repository and every one it names are.
- It also has the newer checks from the maintained copy: files added with `git add -f`, a remote changed before a push, the branch name and commits behind `gh pr create`, and commits and notes published by `gh repo create --push`.

### Gates

ruff and format clean. pytest was not run on the machine used here, because the package's dependencies are not installed there. No package file or test changed.
