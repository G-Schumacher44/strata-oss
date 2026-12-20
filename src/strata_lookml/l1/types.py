"""L1 usage and cost enrichment data structures."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from strata_lookml.ir.types import explore_key


@dataclass(frozen=True)
class ExploreUsage:
    model: str
    explore: str
    query_count: int
    last_queried_at: str | None = None

    @property
    def key(self) -> str:
        return explore_key(self.model, self.explore)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ContentReference:
    content_id: str
    content_type: str
    model: str
    explore: str
    title: str = ""

    @property
    def explore_key(self) -> str:
        return explore_key(self.model, self.explore)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PDTBuild:
    view: str
    build_count: int
    last_built_at: str | None
    bytes_processed: int
    estimated_cost_usd: float
    # Looker connections the builds ran on, sorted; empty when the source reported none.
    # A Looker instance can host several projects, so this is how a build is placed in
    # (or ruled out of) this project when its view is not in the resolved graph.
    connections: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class DeadCodeEvidence:
    id: str
    kind: str
    name: str
    source_file: str
    static_reason: str
    usage_reason: str
    evidence_ids: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# Ledger status for build facts whose view is not a PDT in this project's resolved graph.
# Not "ghost": the event log is instance-wide, so such a view may be a PDT deleted from this
# project or another project's PDT on a shared connection, and the log cannot tell them apart.
PDT_UNMATCHED = "unmatched"


def project_pdt_records(ledger: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Ledger rows that belong to this project: every status but `unmatched`.

    The one place that decides which rows count toward the project's PDT totals.
    """
    return [r for r in ledger if r.get("status") != PDT_UNMATCHED]


@dataclass(frozen=True)
class PDTLedgerRecord:
    view: str
    source_file: str
    build_count: int
    bytes_processed: int
    estimated_cost_usd: float
    used_by_explores: list[str]
    status: str
    evidence_ids: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class SchemaTable:
    name: str
    columns: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class SchemaDriftRecord:
    id: str
    kind: str
    table: str
    source_file: str
    reason: str
    evidence_ids: list[str]
    column: str | None = None
    field: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
