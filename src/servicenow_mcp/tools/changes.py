"""Change request lookup and list/filter tools (Tier 1, read-only)."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import Context, FastMCP

from ..auth import get_bearer_token
from ..config import Settings
from ..servicenow import ServiceNowClient
from .common import READ_ONLY, eq, error_result, join, like, not_found

TABLE = "change_request"
FIELDS = [
    "number", "short_description", "description", "state", "type", "risk",
    "impact", "priority", "category", "assignment_group", "assigned_to",
    "cmdb_ci", "start_date", "end_date", "opened_at", "closed_at",
    "close_code", "sys_id",
]


def register(mcp: FastMCP, client: ServiceNowClient, settings: Settings) -> None:
    @mcp.tool(annotations=READ_ONLY)
    async def get_change_request(ctx: Context, number: str) -> dict[str, Any]:
        """Retrieve a single change request by its number (e.g. CHG0030001)."""
        try:
            token = get_bearer_token(ctx)
            record = await client.get_by_number(token, TABLE, number.strip(), fields=FIELDS)
        except Exception as exc:  # noqa: BLE001
            return error_result(exc)
        if record is None:
            return not_found("change request", number)
        return {"change_request": record}

    @mcp.tool(annotations=READ_ONLY)
    async def list_change_requests(
        ctx: Context,
        text: str | None = None,
        state: str | None = None,
        change_type: str | None = None,
        assignment_group: str | None = None,
        opened_within_days: int | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        """List/filter change requests.

        Args:
            text: keyword to match in the short description (contains).
            state: change state (numeric or display value).
            change_type: "normal", "standard", or "emergency".
            assignment_group: group name the change is assigned to.
            opened_within_days: only changes opened in the last N days.
            limit: max records (capped by the server).
        """
        try:
            token = get_bearer_token(ctx)
            clauses = []
            if text:
                clauses.append(like("short_description", text))
            if state:
                clauses.append(eq("state", state))
            if change_type:
                clauses.append(eq("type", change_type))
            if assignment_group:
                clauses.append(like("assignment_group.name", assignment_group))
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
        return {"count": len(rows), "change_requests": rows}
