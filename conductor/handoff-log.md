# Handoff Log

Current active handoff block only — older entries move to `handoff-archive.md`.

## Date: 2026-12-28 — chore/public-text-check (a check before Claude Code posts here)

Commit: fe427d8
  (The first implementation commit; review fixes follow it, and the PR squash-merges.)
Conductor Mode: Patch — repository tooling for contributors. The `strata-lookml` package is unchanged.
Context Budget: low
Context Loaded: AGENTS.md, CONTRIBUTING.md, handoff-log.
Exact Next Steps: operator review and merge.

### What changed

- `.claude/hooks/public-text-guard.py` stops a commit, push or post from Claude Code that holds a local path, a key, a link to a Claude session or the name of a private repository.
- Review fixes: the hook also reads files that the same command writes and commits, the commits behind `gh pr create`, and the messages that `--fill` publishes. Allowed paths no longer match longer names. It also reads heredocs, `printf` text, release files and gists the way the shell sends them, the lines a merge commit adds itself, the branches and tags that push settings send, the new names of renamed files, branches or tags made in the same command, and every address a remote pushes to. A commit from a private remote isn't trusted when the push goes to a public one. It stops a change that makes a repository public, through `gh repo edit` or the API. It follows `--git-dir` and git's `push.followTags`, and reads the names of new files.
- `.claude/rules/public-text.md` is a short writing rule for what a script can't judge.
- `.pre-commit-config.yaml` skips `.claude/`, and CONTRIBUTING.md says what the hook does and how to let text through.

### Gates

ruff and format clean, both `strata check` runs exit 0, and `strata validate` passes. pytest passes except two tests that also fail on main on the machine used here: one each in `test_bootstrap.py` and `test_diff.py`.
