"""Run provenance and ref materialisation: which git ref an analysis covers.

Read-only git only (`rev-parse`, `symbolic-ref`, `status --porcelain`, `archive`): nothing here
writes to the user's repo, its `.git`, its refs or its worktrees.
"""

from __future__ import annotations

import os
import secrets
import subprocess
import tarfile
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

_GIT_TIMEOUT = 30
# `git status` refreshes and rewrites .git/index when file stat info changed (a touched mtime);
# optional locks off makes every call here a pure read. Set as both flag and env, belt and braces.
# `-c` for the file-system monitor, because it also wins over options from a parent git command.
_GIT_PREFIX = ["git", "--no-optional-locks", "-c", "core.fsmonitor=false"]


def _git_env(repo: Path) -> dict[str, str]:
    """The environment for a git call on `repo`, which may not be the user's own project.

    Git runs offline and without the filters set in the repo. Filters from the user's global config,
    such as Git LFS, still apply. Raises SubprocessError when git cannot be set up this way.
    """
    count = os.environ.get("GIT_CONFIG_COUNT", "")
    start = int(count) if count.isdecimal() else 0
    env = {
        **os.environ,
        "GIT_CONFIG_COUNT": str(start),
        "GIT_OPTIONAL_LOCKS": "0",
        "GIT_NO_LAZY_FETCH": "1",
        "GIT_ALLOW_PROTOCOL": "",
    }
    overrides = _filter_overrides(repo, env)
    token = secrets.token_hex(8)
    if overrides:
        overrides.append(("strata.applied", token))
    # GIT_CONFIG_* rather than `-c`: a filter's name can contain "=", which `-c` would split on.
    for i, (key, value) in enumerate(overrides, start):
        env[f"GIT_CONFIG_KEY_{i}"] = key
        env[f"GIT_CONFIG_VALUE_{i}"] = value
    env["GIT_CONFIG_COUNT"] = str(start + len(overrides))
    if overrides and _read_config(repo, env, "--get", "strata.applied").stdout.strip() != token:
        raise subprocess.SubprocessError("this project needs git 2.31 or later")
    return env


def _read_config(repo: Path, env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [*_GIT_PREFIX, "-C", str(repo), "config", *args],
        env=env,
        capture_output=True,
        text=True,
        errors="surrogateescape",
        timeout=_GIT_TIMEOUT,
        check=False,
    )


def _filter_overrides(repo: Path, env: dict[str, str]) -> list[tuple[str, str]]:
    """Settings that switch off each filter defined in the repo's own config."""
    proc = _read_config(
        repo, env, "--null", "--show-scope", "--name-only", "--get-regexp", r"^filter\."
    )
    if proc.returncode not in (0, 1):  # 1 is no match
        raise subprocess.SubprocessError(proc.stderr.strip() or "git config failed")
    fields = proc.stdout.split("\0")
    names = {
        key.removeprefix("filter.").rpartition(".")[0]
        for scope, key in zip(fields[::2], fields[1::2], strict=False)
        if scope in ("local", "worktree")
    }
    return [
        (f"filter.{name}.{setting}", value)
        for name in sorted(names)
        for setting, value in (
            ("clean", ""),
            ("smudge", ""),
            ("process", ""),
            ("required", "false"),
        )
    ]


def run_git(repo: Path, *args: str) -> subprocess.CompletedProcess[str] | None:
    """A read-only git call on `repo`, or None when git is absent or does not finish."""
    try:
        return subprocess.run(
            [*_GIT_PREFIX, "-C", str(repo), *args],
            env=_git_env(repo),
            capture_output=True,
            text=True,
            timeout=_GIT_TIMEOUT,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None


def _git(repo: Path, *args: str) -> str | None:
    """stdout of a read-only git call, or None when git is absent, fails, or `repo` is no checkout."""
    proc = run_git(repo, *args)
    return proc.stdout if proc is not None and proc.returncode == 0 else None


def git_source(repo: str | Path) -> dict[str, Any] | None:
    """`{commit, branch, dirty}` for the checkout containing `repo`; None when not a git checkout.

    `branch` is "detached" on a detached HEAD. `dirty` covers tracked and untracked changes under
    `repo` itself (a LookML project can be a subdirectory of a larger checkout). A submodule counts
    when it is on another commit, not when files inside it have uncommitted edits.
    """
    root = Path(repo)
    commit = _git(root, "rev-parse", "HEAD")
    if commit is None:
        return None
    branch = _git(root, "symbolic-ref", "--short", "-q", "HEAD")
    status = _git(
        root,
        *("status", "--porcelain", "--untracked-files=normal", "--ignore-submodules=dirty"),
        *("--", "."),
    )
    return {
        "commit": commit.strip(),
        "branch": branch.strip() if branch and branch.strip() else "detached",
        "dirty": bool(status and status.strip()),
    }


def resolve_commit(repo: str | Path, ref: str) -> str:
    """The commit `ref` names in `repo`; InvalidInput (with a hint) when it does not resolve."""
    from strata_lookml.errors import InvalidInput

    if _git(Path(repo), "rev-parse", "--show-toplevel") is None:
        raise InvalidInput(
            f"not a git checkout: {repo}", hint="`strata diff` compares refs of a git repository."
        )
    # A ref that begins with "-" must never reach git as an option.
    commit = (
        None
        if ref.startswith("-")
        else _git(Path(repo), "rev-parse", "--verify", f"{ref}^{{commit}}")
    )
    if commit is None:
        raise InvalidInput(
            f"unknown git ref: {ref}",
            hint="Pass a branch, tag or commit that exists locally (try `git fetch` for a remote ref).",
        )
    return commit.strip()


def _extract_filter(member: tarfile.TarInfo, dest: str) -> tarfile.TarInfo | None:
    """`tarfile.data_filter`, except a link that points outside the export is skipped, not fatal.

    The IR parser (`lkml_paths`) already ignores a symlinked .lkml that resolves outside the
    repo, so an out-of-project link can never be analysed either way: dropping it keeps a stray
    `link -> /etc/hosts` from aborting the whole export. Any other rejection (an absolute or
    `..` path, a device file, ...) still raises.
    """
    try:
        return tarfile.data_filter(member, dest)
    except (tarfile.AbsoluteLinkError, tarfile.LinkOutsideDestinationError):
        if member.issym() or member.islnk():
            return None
        raise


@contextmanager
def materialised(repo: str | Path, commit: str) -> Iterator[Path]:
    """The LookML project at `commit`, exported read-only into a temp dir that is removed on exit.

    `git archive <commit>` streamed into a tar extraction under the system temp: no worktree, ref
    or file is created in the user's repo. `git archive` leaves submodule contents out and
    honours `export-ignore` attributes. Run from `repo`, it exports `repo`'s own subtree, so a
    LookML project below the checkout root comes out rooted at the temp dir.
    """
    from strata_lookml.errors import InvalidInput

    root = Path(repo)
    with tempfile.TemporaryDirectory(prefix="strata-diff-") as tmp:
        try:
            proc = subprocess.Popen(
                [*_GIT_PREFIX, "-C", str(root), "archive", "--format=tar", commit],
                env=_git_env(root),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise InvalidInput(f"git is not available: {exc}") from exc
        assert proc.stdout is not None and proc.stderr is not None
        try:
            with tarfile.open(fileobj=proc.stdout, mode="r|") as tar:
                tar.extractall(tmp, filter=_extract_filter)
        except (tarfile.TarError, OSError) as exc:
            proc.kill()
            raise InvalidInput(f"could not export {commit[:7]} from git: {exc}") from exc
        finally:
            proc.stdout.close()
            err = proc.stderr.read().decode(errors="replace").strip()
            proc.stderr.close()
            code = proc.wait()
        if code != 0:
            raise InvalidInput(f"git archive failed for {commit[:7]}: {err}")
        yield Path(tmp)
