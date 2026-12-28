import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from strata_lookml.l1.looker import (
    ROW_LIMIT,
    LiveLookerNotConfigured,
    LookerAPIError,
    LookerQueryRunner,
    LookerSystemActivityProvider,
    LookerToken,
    load_token,
    save_token,
)
from strata_lookml.pipeline import build_graph_with_provider

FIXTURES = Path(__file__).parent / "fixtures"
ROOT = Path(__file__).resolve().parents[1]


class FakeRunner:
    def __init__(self) -> None:
        self.calls = []

    def run_inline_query(self, model, explore, fields, filters=None):
        self.calls.append((model, explore, fields, filters))
        if explore == "history":
            return [
                {
                    "query.model": "test_model",
                    "query.view": "customer",
                    "history.query_run_count": "2",
                    "history.created_time": "2026-06-02T12:00:00Z",
                },
                {
                    "model": "test_model",
                    "explore": "customer",
                    "query_count": 3,
                    "created_at": "2026-06-03T12:00:00Z",
                },
            ]
        if explore == "content_usage":
            return [
                {
                    "content_id": "dash_1",
                    "content_type": "dashboard",
                    "model": "test_model",
                    "explore": "customer",
                    "title": "Exec",
                }
            ]
        if explore == "pdt_event_log":
            return [
                {
                    "view": "pdt_orders",
                    "bytes_processed": 1_000_000_000_000,
                    "built_at": "2026-06-03T01:00:00Z",
                }
            ]
        return []


def test_looker_provider_maps_system_activity_rows():
    provider = LookerSystemActivityProvider(FakeRunner(), days=7)
    facts = {item.key: item for item in provider.explore_usage()}

    assert facts["test_model.customer"].query_count == 5
    assert facts["test_model.customer"].last_queried_at == "2026-06-03T12:00:00Z"
    assert provider.content_references()[0].content_id == "dash_1"
    assert provider.pdt_builds()[0].estimated_cost_usd == 5.0


class MultiProjectPDTRunner(FakeRunner):
    """pdt_event_log rows from a shared instance, keyed by the provider's requested fields."""

    def run_inline_query(self, model, explore, fields, filters=None):
        if explore != "pdt_event_log":
            return super().run_inline_query(model, explore, fields, filters)
        self.calls.append((model, explore, fields, filters))
        return [
            {
                "pdt_event_log.view_name": view,
                "pdt_event_log.created_time": "2026-06-03T01:00:00Z",
                "pdt_event_log.connection": connection,
                "pdt_event_log.bytes_processed": 1_000_000_000,
            }
            for view, connection in [
                ("pdt_orders", "analytics_readonly"),
                ("other_project_pdt", "finance_warehouse"),
                ("other_project_pdt", "finance_warehouse"),
            ]
        ]


def test_looker_pdt_builds_carry_connections_and_scope_to_the_project():
    runner = MultiProjectPDTRunner()
    builds = {b.view: b for b in LookerSystemActivityProvider(runner, days=7).pdt_builds()}
    assert "pdt_event_log.connection" in runner.calls[-1][2]
    assert builds["other_project_pdt"].connections == ["finance_warehouse"]
    assert builds["other_project_pdt"].build_count == 2

    graph = build_graph_with_provider(
        FIXTURES, LookerSystemActivityProvider(MultiProjectPDTRunner(), days=7)
    )
    views = {r["view"] for r in graph.metadata["l1"]["pdt_ledger"]}
    assert "pdt_orders" in views
    assert "other_project_pdt" not in views


def test_build_graph_with_looker_provider_contract():
    graph = build_graph_with_provider(FIXTURES, LookerSystemActivityProvider(FakeRunner(), days=30))

    assert graph.metadata["l1"]["explore_usage"]["test_model.customer"]["query_count"] == 5
    assert graph.metadata["l1"]["pdt_ledger"][0]["view"] == "pdt_orders"


def test_looker_provider_period_propagates_actual_query_window():
    """Codex PR #28: `strata dashboard --looker-url --days N` queries a real N-day
    window, but UsageFacts.to_mapping() dropped `period` entirely, so
    build_graph_with_provider()'s live usage sentences claimed an unknown window. Use a
    non-30 days value so a hardcoded default couldn't fake this passing."""
    days = 45
    provider = LookerSystemActivityProvider(FakeRunner(), days=days)

    graph = build_graph_with_provider(FIXTURES, provider)

    period = graph.metadata["l1"]["period"]
    assert period["days"] == days
    start, end = date.fromisoformat(period["start"]), date.fromisoformat(period["end"])
    assert (end - start).days == days


def test_missing_token_fails_fast(tmp_path):
    with pytest.raises(LiveLookerNotConfigured, match="token file not found"):
        LookerSystemActivityProvider.from_config(
            "https://example.looker.com", token_path=tmp_path / "missing.json"
        )


def test_token_status_redacts_secret(tmp_path):
    path = tmp_path / "tokens.json"
    save_token(
        LookerToken(access_token="abcdef1234567890", looker_url="https://example.looker.com"), path
    )

    token = load_token(path)
    assert token.access_token == "abcdef1234567890"
    assert token.redacted()["access_token"] == "...7890"


def test_strata_auth_status_cli(tmp_path):
    path = tmp_path / "tokens.json"
    save_token(
        LookerToken(access_token="abcdef1234567890", looker_url="https://example.looker.com"), path
    )
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "strata_lookml.cli.main",
            "auth",
            "status",
            "--token-path",
            str(path),
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["access_token"] == "...7890"


@pytest.mark.parametrize("rows", [ROW_LIMIT - 1, ROW_LIMIT])
def test_a_result_cut_off_at_the_row_limit_is_refused(monkeypatch, rows):
    """A used explore past the limit would be reported as dead code."""
    runner = LookerQueryRunner("https://looker.example.com")
    monkeypatch.setattr(runner, "post_json", lambda path, payload: [{"n": 1}] * rows)
    if rows < ROW_LIMIT:
        assert len(runner.run_inline_query("m", "history", ["n"])) == rows
    else:
        with pytest.raises(LookerAPIError, match="incomplete"):
            runner.run_inline_query("m", "history", ["n"])
