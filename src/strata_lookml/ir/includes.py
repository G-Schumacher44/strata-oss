"""Which files each model includes, following `include` the way Looker does.

A path is relative to the file that holds the `include`, or to the project root when it starts
with `/`. `*` matches within one folder and `**` any depth. `.lkml` may be left out. An included
file's own includes count too. `//project/...` names an imported project, which is not here.
"""

from __future__ import annotations

import posixpath
import re
from collections.abc import Collection
from functools import lru_cache
from typing import Any


def files_by_model(parsed_files: list[dict[str, Any]]) -> dict[str, list[str]]:
    """Model file path -> the non-model files it reaches, each after the files it includes
    itself: the order Looker applies them in. A wildcard's matches are in path order."""
    paths = {str(p["path"]): p for p in parsed_files if p.get("file_type") != "model"}
    # A repo may hold several projects; each has its manifest.lkml in its root folder.
    roots = {
        posixpath.dirname(path) for path in paths if posixpath.basename(path) == "manifest.lkml"
    }
    direct = {
        str(p["path"]): _included_by(p, list(paths), roots)
        for p in parsed_files
        if p.get("properties", {}).get("include")
    }

    def reach(model_path: str) -> list[str]:
        ordered: list[str] = []
        seen = {model_path}
        # An explicit stack: (file, its includes still to visit).
        stack = [(model_path, iter(direct.get(model_path, ())))]
        while stack:
            path, pending = stack[-1]
            child = next((c for c in pending if c not in seen), None)
            if child is not None:
                seen.add(child)
                stack.append((child, iter(direct.get(child, ()))))
                continue
            stack.pop()
            if path != model_path:
                ordered.append(path)
        return ordered

    return {
        str(p["path"]): reach(str(p["path"])) for p in parsed_files if p.get("file_type") == "model"
    }


def _included_by(parsed: dict[str, Any], paths: list[str], roots: set[str]) -> list[str]:
    source = str(parsed["path"])
    include = parsed["properties"]["include"]
    found: dict[str, None] = {}
    for pattern in include if isinstance(include, list) else [include]:
        for path in _matches(str(pattern).strip(), source, paths, roots):
            if path != source:
                found.setdefault(path)
    return list(found)


def _matches(pattern: str, source: str, paths: list[str], roots: Collection[str] = ()) -> list[str]:
    if not pattern or pattern.startswith("//"):
        return []
    if not pattern.startswith("/"):
        candidates = [posixpath.normpath(posixpath.join(posixpath.dirname(source), pattern))]
    else:
        # The project root is the nearest folder above the including file that has a manifest.
        # With no manifest it is the repo root, or else the first folder down towards the
        # including file where the path exists.
        folders = posixpath.dirname(source).split("/") if posixpath.dirname(source) else []
        above = ["/".join(folders[:depth]) for depth in range(len(folders) + 1)]
        project = [folder for folder in above if folder in roots][-1:]
        candidates = [posixpath.join(folder, pattern.lstrip("/")) for folder in project or above]
    for candidate in candidates:
        regex = _regex(candidate)
        hits = [p for p in paths if regex.fullmatch(p) or regex.fullmatch(p.removesuffix(".lkml"))]
        if hits:
            return sorted(hits)
    return []


@lru_cache(maxsize=4096)
def _regex(pattern: str) -> re.Pattern[str]:
    out = ""
    for part in re.split(r"(\*\*/|\*+)", pattern):
        if part == "**/":
            out += "(?:.*/)?"
        elif part == "*":
            out += "[^/]*"
        elif part.startswith("*"):
            out += ".*"
        else:
            out += re.escape(part)
    return re.compile(out)
