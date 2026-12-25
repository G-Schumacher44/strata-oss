"""Fixture-backed L1 facts for deterministic offline enrichment."""

from __future__ import annotations

import dataclasses
import difflib
from pathlib import Path
from typing import Any

from strata_lookml.l1.facts import bad_facts, read_facts
from strata_lookml.l1.provider import UsageFacts
from strata_lookml.l1.types import ContentReference, ExploreUsage, PDTBuild

_HINT = (
    'expected {"explore_usage": [{"model", "explore", "query_count"}], "content_references": '
    '[{"content_id", "content_type", "model", "explore"}], "pdt_builds": [{"view", '
    '"build_count", "bytes_processed", "estimated_cost_usd"}]}; see "Usage Facts Format" in '
    "docs/runbook.md"
)
_SECTIONS = ("explore_usage", "content_references", "pdt_builds", "period")
# Section -> each required field and the type it must have.
_REQUIRED: dict[str, dict[str, str]] = {
    "explore_usage": {"model": "string", "explore": "string", "query_count": "whole number"},
    "content_references": {
        "content_id": "id",
        "content_type": "string",
        "model": "string",
        "explore": "string",
    },
    "pdt_builds": {
        "view": "string",
        "build_count": "whole number",
        "bytes_processed": "whole number",
        "estimated_cost_usd": "number",
    },
}


def _value(value: Any, expected: str) -> Any:
    """`value` as the expected type, or None. An export may write 9 as 9.0 and an id as a number."""
    if isinstance(value, bool):
        return None
    if expected == "string":
        return value if isinstance(value, str) else None
    if expected == "id":
        return str(value) if isinstance(value, (str, int)) else None
    if expected == "whole number" and isinstance(value, float):
        return int(value) if value.is_integer() else None
    return value if isinstance(value, (int, float)) else None


def _coerce(cls: type, item: dict[str, Any]) -> Any:
    known = {f.name for f in dataclasses.fields(cls)}
    return cls(**{k: v for k, v in item.items() if k in known})


def load_usage_facts(path: str | Path) -> dict[str, Any]:
    provider = FixtureUsageProvider(path)
    facts: dict[str, Any] = UsageFacts.from_provider(provider).to_mapping()
    period = provider.recorded_period()
    if period is not None:
        facts["period"] = period
    return facts


def load_usage_facts_collection(path: str | Path) -> UsageFacts:
    return UsageFacts.from_provider(FixtureUsageProvider(path))


class FixtureUsageProvider:
    """Provider for normalized Strata L1 fixture facts."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._data: dict[str, Any] | None = None

    def explore_usage(self) -> list[ExploreUsage]:
        return [_coerce(ExploreUsage, item) for item in self._load()["explore_usage"]]

    def content_references(self) -> list[ContentReference] | None:
        rows = self._load().get("content_references")
        return None if rows is None else [_coerce(ContentReference, item) for item in rows]

    def pdt_builds(self) -> list[PDTBuild] | None:
        rows = self._load().get("pdt_builds")
        return (
            None
            if rows is None
            else [_coerce(PDTBuild, {"last_built_at": None, **item}) for item in rows]
        )

    def recorded_period(self) -> Any:
        return self._load().get("period")

    def _load(self) -> dict[str, Any]:
        if self._data is None:
            self._data = _checked(self.path, read_facts("usage", self.path, _HINT))
        return self._data


def _checked(path: Path, data: object) -> dict[str, Any]:
    """`data` when it is usable usage facts. Without `explore_usage` every explore would look
    unused, so it must be there; the other sections may be left out, and are then reported as
    not checked. A misspelled section is an error, never a section that was left out."""
    if not isinstance(data, dict):
        raise bad_facts("usage", path, "the top level must be an object", _HINT)
    absent = [name for name in _SECTIONS if name not in data]
    for key in data.keys() - set(_SECTIONS):
        close = difflib.get_close_matches(str(key), absent, n=1, cutoff=0.8)
        if close:
            raise bad_facts("usage", path, f'unknown key "{key}": is it "{close[0]}"?', _HINT)
    if "explore_usage" not in data:
        raise bad_facts("usage", path, '"explore_usage" is missing', _HINT)
    for section, required in _REQUIRED.items():
        rows = data.get(section)
        if rows is None and section != "explore_usage":
            continue
        if not isinstance(rows, list):
            raise bad_facts("usage", path, f'"{section}" must be a list', _HINT)
        for index, row in enumerate(rows):
            if not isinstance(row, dict):
                raise bad_facts("usage", path, f"{section}[{index}] must be an object", _HINT)
            for name, expected in required.items():
                value = _value(row.get(name), expected)
                if value is None:
                    article = "an" if expected == "id" else "a"
                    detail = f'{section}[{index}] needs {article} {expected} "{name}"'
                    raise bad_facts("usage", path, detail, _HINT)
                row[name] = value
    return data
