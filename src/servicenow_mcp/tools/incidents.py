"""Incident lookup and list/filter tools (Tier 1, read-only)."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import Context, FastMCP

from ..auth import get_bearer_token
from ..config import Settings
from ..servicenow import ServiceNowClient
from .common import eq, error_result, join, like, not_found

TABLE = "incident"
FIELDS = [
    "number", "short_description", "description", "state", "priority",
    "urgency", "impact", "category", "subcategory", "assignment_group",
    "assigned_to", "caller_id", "cmdb_ci", "opened_at", "opened_by",
    "sys_updated_on", "resolved_at", "close_code", "close_notes", "sys_id",
]


def register(mcp: FastMCP, client: ServiceNowClient, settings: Settings) -> None:
    @mcp.tool()
    async def get_incident(ctx: Context, number: str) -> dict[str, Any]:
        """Retrieve a single incident by its number (e.g. INC0010001).

        Returns the incident's key fields. Results reflect the signed-in user's
        ServiceNow permissions.
        """
        try:
            token = get_bearer_token(ctx)
            record = await client.get_by_number(token, TABLE, number.strip(), fields=FIELDS)
        except Exception as exc:  # noqa: BLE001 - surfaced as structured error
            return error_result(exc)
        if record is None:
            return not_found("incident", number)
        return {"incident": record}

    @mcp.tool()
    async def list_incidents(
        ctx: Context,
        text: str | None = None,
        state: str | None = None,
        priority: str | None = None,
        assignment_group: str | None = None,
        assigned_to: str | None = None,
        active_only: bool = True,
        opened_within_days: int | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        """List/filter incidents.

        Args:
            text: keyword to match in the short description (contains).
            state: incident state (numeric or display value, e.g. "New").
            priority: priority value (e.g. "1", "2").
            assignment_group: group name the incident is assigned to.
            assigned_to: assignee name.
            active_only: when true (default) only active incidents are returned.
            opened_within_days: only incidents opened in the last N days.
            limit: max records (capped by the server).
        """
        try:
            token = get_bearer_token(ctx)
            clauses = []
            if text:
                clauses.append(like("short_description", text))
            if state:
                clauses.append(eq("state", state))
            if priority:
                clauses.append(eq("priority", priority))
            if assignment_group:
                clauses.append(like("assignment_group.name", assignment_group))
            if assigned_to:
                clauses.append(like("assigned_to.name", assigned_to))
            if active_only:
                clauses.append("active=true")
            if opened_within_days and opened_within_days > 0:
                clauses.append(f"opened_at>=javascript:gs.daysAgoStart({int(opened_within_days)})")

            rows = await client.list_records(
                token,
                TABLE,
                query=join(*clauses),
                fields=FIELDS,
                limit=limit,
                order_by_desc="opened_at",
            )
        except Exception as exc:  # noqa: BLE001
            return error_result(exc)
        return {"count": len(rows), "incidents": rows}
