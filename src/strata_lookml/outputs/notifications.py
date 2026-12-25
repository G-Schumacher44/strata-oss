"""Notification payload builders for Strata reports."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from strata_lookml.l1.types import project_pdt_records


def load_artifacts(path: str | Path) -> dict[str, Any]:
    root = Path(path)
    return {item.stem: json.loads(item.read_text(encoding="utf-8")) for item in root.glob("*.json")}


def _count(records: list[Any] | None) -> str:
    """An artifact is None when its check did not run, which is not a count of 0."""
    return "not checked" if records is None else str(len(records))


def build_slack_payload(artifacts: dict[str, Any], repo_name: str = "strata") -> dict[str, Any]:
    summary = artifacts.get("usage_summary", {})
    dead = _count(artifacts.get("dead_code_register", []))
    drift = _count(artifacts.get("schema_drift", []))
    cleanup = _count(artifacts.get("cleanup_roadmap", []))
    ledger = artifacts.get("pdt_ledger", [])
    pdt = project_pdt_records(ledger or [])
    total = sum(float(item.get("estimated_cost_usd", 0)) for item in pdt)
    # The ledger lists every PDT; without build facts it has no cost for any of them.
    unpriced = ledger is None or "unused-pdt" in summary.get("not_checked", {})
    cost = "not checked" if unpriced else f"${total:,.2f}"
    text = f"Strata report for {repo_name}: {dead} dead-code, {drift} schema-drift, {cost} PDT cost"
    return {
        "text": text,
        "blocks": [
            {
                "type": "header",
                "text": {"type": "plain_text", "text": f"Strata report: {repo_name}"},
            },
            {
                "type": "section",
                "fields": [
                    {"type": "mrkdwn", "text": f"*Explores:*\n{summary.get('explore_count', 0)}"},
                    {"type": "mrkdwn", "text": f"*Queries:*\n{summary.get('total_queries', 0)}"},
                    {"type": "mrkdwn", "text": f"*Dead code:*\n{dead}"},
                    {"type": "mrkdwn", "text": f"*Schema drift:*\n{drift}"},
                    {"type": "mrkdwn", "text": f"*PDT cost:*\n{cost}"},
                    {"type": "mrkdwn", "text": f"*Cleanup items:*\n{cleanup}"},
                ],
            },
        ],
    }


def build_jira_tickets(
    artifacts: dict[str, Any], project_key: str = "DATA"
) -> list[dict[str, Any]]:
    tickets: list[dict[str, Any]] = []
    for item in artifacts.get("cleanup_roadmap") or []:
        target = item.get("target", "unknown")
        action = item.get("action", "review")
        tickets.append(
            {
                "fields": {
                    "project": {"key": project_key},
                    "summary": f"Strata: {action} {target}",
                    "description": json.dumps(item, indent=2, sort_keys=True),
                    "issuetype": {"name": "Task"},
                    "labels": ["strata", "looker"],
                }
            }
        )
    return tickets
