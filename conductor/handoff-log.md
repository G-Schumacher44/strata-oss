# Handoff Log

Current active handoff block only — older entries move to `handoff-archive.md`.

## Date: 2026-12-31 — fix/review-thread-ids (replies to review threads pass the public-text check)

Commit: 310acc6
  (The last of four implementation commits; the PR squash-merges.)
Conductor Mode: Patch — repository tooling for contributors. The `strata-lookml` package is unchanged.
Context Budget: low
Context Loaded: AGENTS.md, CONTRIBUTING.md, handoff-log.
Exact Next Steps: operator review and merge.

### What changed

- `.claude/hooks/public-text-guard.py` lets a GitHub review thread id through where it only says which thread to act on. In a body, a title or other text it is still stopped, and the rest of the request is checked as before.
- A destination counts as private only when the hook can confirm it is. Anything else gets the full check for public text.
- It reads more of the usual ways to write a commit, a push or a comment.
- When a command is more than a few plain steps, its whole text has to be clean, and the message says what to do.
- It also has the newer checks from the maintained copy: files added with `git add -f`, the branch name and commits behind `gh pr create`, commits and notes published by `gh repo create --push`, and the name that `gh repo create` takes from the folder.

### Gates

ruff check and format clean. pytest and mypy were left to CI, because the package's dependencies are not installed on the machine used here. No package file or test changed.
