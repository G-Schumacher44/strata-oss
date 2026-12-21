"""One parser for conductor state, shared by `strata conductor status` and MCP."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from strata_lookml.errors import InvalidInput
from strata_lookml.safe_paths import resolves_within

# Line-anchored on purpose: prose that merely mentions "active slice" is not state.
_ACTIVE_SLICE = re.compile(r"^[ \t]*(?:[-*][ \t]+)?Active slice:[ \t]*(.+)$", re.IGNORECASE | re.M)


def _active_slice(index_text: str) -> str | None:
    m = _ACTIVE_SLICE.search(index_text)
    if not m:
        return None
    # The value may be annotated ("path.md (review — PR open)") or backticked: first token only.
    value = m.group(1).split()[0].strip("`") if m.group(1).strip() else ""
    return None if not value or value.lower().startswith("none") else value


def _contained_file(path: Path, root: Path) -> Path | None:
    """Return `path` only if it is a file that resolves inside `root` (already resolved)."""
    # Everything under conductor/ comes from the analysed repo, so it is untrusted: an
    # absolute path, `..` or a symlink must not let a read escape conductor/.
    try:
        is_file = path.is_file()
    except OSError:
        return None
    return path if is_file and resolves_within(path, root) else None


def _slice_file(conductor_dir: Path, active: str) -> Path | None:
    root = conductor_dir.resolve()
    rel = active.removeprefix("conductor/")
    for candidate in (conductor_dir / rel, conductor_dir / f"{rel}.md"):
        if _contained_file(candidate, root):
            return candidate
    return None


def read_status(conductor_dir: str | Path) -> dict[str, Any]:
    """Return active_slice, title, status, mode, next_steps, latest_handoff.

    Every key is always present; unknown values are None. `active_slice` is None unless
    index.md has a line-anchored `Active slice: <path>` that is not `none`.
    """
    conductor_dir = Path(conductor_dir)
    result: dict[str, Any] = {
        "active_slice": None,
        "title": None,
        "status": None,
        "mode": None,
        "next_steps": None,
        "latest_handoff": None,
    }

    # conductor/ itself may be a symlink planted by the analysed repo: it must resolve inside its
    # parent (the repo), or every containment check below would be relative to the escape.
    try:
        root = conductor_dir.resolve()
        escaped = not root.is_relative_to(conductor_dir.parent.resolve())
    except (OSError, RuntimeError):
        escaped = True
    if escaped:
        raise InvalidInput("conductor/ points outside the repo; refusing to read it")
    index_path = _contained_file(conductor_dir / "index.md", root)
    if index_path:
        result["active_slice"] = _active_slice(index_path.read_text(encoding="utf-8"))

    active = result["active_slice"]
    slice_path = _slice_file(conductor_dir, active) if active else None
    if slice_path:
        lines = slice_path.read_text(encoding="utf-8").splitlines()
        result["title"] = lines[0].lstrip("# ").strip() if lines else slice_path.name
        result["status"] = next(
            (ln.split(":", 1)[1].strip() for ln in lines if ln.startswith("Status:")), None
        )
        mode_line = next((ln for ln in lines if "conductor_mode:" in ln), None)
        result["mode"] = mode_line.split(":", 1)[1].strip() if mode_line else None

    handoff_path = _contained_file(conductor_dir / "handoff-log.md", root)
    if handoff_path:
        content = handoff_path.read_text(encoding="utf-8")
        # Split on block headers — the most recent block is first.
        blocks = re.split(r"(?=^## Date:)", content, flags=re.MULTILINE)
        latest = next((b.strip() for b in blocks if b.strip().startswith("## Date:")), "")
        if latest:
            m = re.search(r"Exact Next Steps:\s*(.+?)(?:\n\n|$)", latest, re.DOTALL)
            if m:
                result["next_steps"] = m.group(1).strip()[:500]
            result["latest_handoff"] = "\n".join(latest.splitlines()[:20])
    return result
