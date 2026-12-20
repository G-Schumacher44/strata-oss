"""The guards for where Strata reads and writes files.

`resolves_within` is the one containment test for paths that come from an analysed repo.
`check_write_destination` guards files Strata replaces at a user-named path (baseline, IR cache).

Strata is read-only toward LookML. A write destination that is a symlink, a LookML source
file, a directory, or an existing file Strata did not write is refused before anything is
written, so a mistyped `--cache` / `--write-baseline` can never clobber a source file.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

LOOKML_SUFFIXES = frozenset({".lkml", ".lookml"})


def resolves_within(path: Path, root: Path) -> bool:
    """True only if `path`, with every symlink followed, lands inside `root` (already resolved).

    A dangling symlink is followed to where it points. Anything that cannot be resolved is
    outside: a symlink loop (RuntimeError on 3.11/3.12; 3.13 returns the path with the loop
    left in it, so any symlink still in the result counts) or an embedded NUL (ValueError).
    """
    try:
        resolved = path.resolve()
        if any(p.is_symlink() for p in (resolved, *resolved.parents)):
            return False
        return resolved.is_relative_to(root)
    except (OSError, RuntimeError, ValueError):
        return False


def check_write_destination(path: Path, *, what: str, is_ours: Callable[[Path], bool]) -> Path:
    """The resolved destination, or `InvalidInput` if writing `what` there could clobber a file.

    Refuses a symlink final component, a `.lkml`/`.lookml` resolved path, a directory, and an
    existing file for which `is_ours` is false (it is not a previous `what` Strata wrote).
    """
    # Imported at raise time: errors.py pulls the MCP SDK, which must stay out of the L0
    # import graph (test_l0_no_network_imports).
    from strata_lookml.errors import InvalidInput

    if path.is_symlink():
        raise InvalidInput(f"refusing to write the {what} through a symlink: {path}")
    target = path.resolve()
    if target.suffix.lower() in LOOKML_SUFFIXES:
        raise InvalidInput(f"refusing to overwrite a LookML file with the {what}: {path}")
    if target.is_dir():
        raise InvalidInput(f"{what} destination is a directory: {path}")
    if target.exists() and not is_ours(target):
        raise InvalidInput(f"refusing to overwrite {path}: it is not a previous Strata {what}")
    return target


def write_text_no_follow(path: Path, text: str, *, what: str, mode: int | None = None) -> None:
    """Write `text` to `path`, refusing a symlink at the final component (`InvalidInput`).

    A guessable path (a shared /tmp, an output dir in a repo) could be pre-created as a symlink
    that redirects the write; O_NOFOLLOW turns that into an error. With `mode`, the file gets
    it whether it was just created or already existed (open's mode only applies on creation).
    """
    from strata_lookml.errors import InvalidInput

    # Where O_NOFOLLOW is unavailable (Windows) the lstat check is the only guard (best effort:
    # it leaves a check-then-open window, but it is no worse than the platform allows).
    if not hasattr(os, "O_NOFOLLOW") and path.is_symlink():
        raise InvalidInput(f"refusing to write the {what} through a symlink: {path}")
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags, 0o666 if mode is None else mode)
    except OSError as exc:
        if path.is_symlink():
            raise InvalidInput(f"refusing to write the {what} through a symlink: {path}") from exc
        raise
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        if mode is not None and hasattr(os, "fchmod"):
            os.fchmod(handle.fileno(), mode)
        handle.write(text)
