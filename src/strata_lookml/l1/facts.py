"""Reading a facts file: any problem is an `InvalidInput` that says what to fix."""

from __future__ import annotations

import json
from pathlib import Path


def bad_facts(kind: str, path: Path, detail: str, hint: str) -> Exception:
    # Imported at raise time: errors.py pulls the MCP SDK into the L0 import graph.
    from strata_lookml.errors import InvalidInput

    return InvalidInput(f"{kind} facts {path} are malformed: {detail}", hint=hint)


def read_facts(kind: str, path: Path, hint: str) -> object:
    """The JSON in `path`."""
    from strata_lookml.errors import InvalidInput

    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise InvalidInput(f"cannot read {kind} facts {path}: {exc.strerror}") from exc
    except ValueError as exc:  # not JSON, or not UTF-8
        raise bad_facts(kind, path, f"not valid JSON ({exc})", hint) from exc
