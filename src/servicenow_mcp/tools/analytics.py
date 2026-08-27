"""Trend / analytics tools (Tier 2, deterministic).

Aggregation is done server-side by ServiceNow's Aggregate API (COUNT / GROUP
BY). We never pull raw rows to count them in the agent.
"""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import Context, FastMCP

from ..auth import get_bearer_token
from ..config import Settings
from ..servicenow import ServiceNowClient
from .common import READ_ONLY, error_result, join

_ALLOWED_GROUP_BY = {
    "category", "subcategory", "priority", "urgency", "impact", "state",
    "assignment_group", "assigned_to", "close_code", "opened_by", "caller_id",
}


def register(mcp: FastMCP, client: ServiceNowClient, settings: Settings) -> None:
    @mcp.tool(annotations=READ_ONLY)
    async def get_incident_trends(
        ctx: Context,
        group_by: str,
        opened_within_days: int | None = 30,
        active_only: bool = False,
        priority: str | None = None,
    ) -> dict[str, Any]:
        """Aggregate incident counts grouped by a field (server-side).

        Args:
            group_by: field to group by. One of: category, subcategory,
                priority, urgency, impact, state, assignment_group,
                assigned_to, close_code, opened_by, caller_id.
            opened_within_days: restrict to incidents opened in the last N days
                (default 30). Pass 0/None for all time.
            active_only: restrict to active incidents.
            priority: restrict to a specific priority value.
        """
        try:
            token = get_bearer_token(ctx)
            field = group_by.strip()
            if field not in _ALLOWED_GROUP_BY:
                return {
                    "error": "invalid_group_by",
                    "message": f"group_by must be one of: {sorted(_ALLOWED_GROUP_BY)}",
                }

            clauses = []
            if opened_within_days and opened_within_days > 0:
                clauses.append(f"opened_at>=javascript:gs.daysAgoStart({int(opened_within_days)})")
            if active_only:
                clauses.append("active=true")
            if priority:
                clauses.append(f"priority={priority}")

            result = await client.aggregate(
                token, "incident", query=join(*clauses), group_by=field, count=True
            )
            groups = _normalize_groups(result)
            return {
                "group_by": field,
                "filters": {
                    "opened_within_days": opened_within_days,
                    "active_only": active_only,
                    "priority": priority,
                },
                "total": sum(g["count"] for g in groups),
                "groups": groups,
            }
        except Exception as exc:  # noqa: BLE001
            return error_result(exc)


def _normalize_groups(result: Any) -> list[dict[str, Any]]:
    """Flatten the Aggregate API's grouped response into [{group, count}]."""
    groups: list[dict[str, Any]] = []
    rows = result if isinstance(result, list) else [result]
    for row in rows:
        if not isinstance(row, dict):
            continue
        gb = row.get("groupby_fields") or []
        label = None
        if gb and isinstance(gb, list) and isinstance(gb[0], dict):
            label = gb[0].get("display_value") or gb[0].get("value")
        count_raw = (row.get("stats") or {}).get("count", "0")
        try:
            count = int(count_raw)
        except (TypeError, ValueError):
            count = 0
        groups.append({"group": label if label not in (None, "") else "(empty)", "count": count})
    groups.sort(key=lambda g: g["count"], reverse=True)
    return groups
