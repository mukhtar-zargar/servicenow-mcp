"""Service request lookup tools (Tier 1, read-only).

Handles both the request header (``sc_request``, REQ...) and the requested item
(``sc_req_item``, RITM...), routing by the number's prefix.
"""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import Context, FastMCP

from ..auth import get_bearer_token
from ..config import Settings
from ..servicenow import ServiceNowClient
from .common import READ_ONLY, error_result, like, not_found

REQ_FIELDS = [
    "number", "short_description", "request_state", "stage", "priority",
    "opened_at", "opened_by", "requested_for", "approval", "sys_id",
]
RITM_FIELDS = [
    "number", "short_description", "cat_item", "stage", "state", "priority",
    "opened_at", "opened_by", "requested_for", "assignment_group",
    "assigned_to", "request", "sys_id",
]


def register(mcp: FastMCP, client: ServiceNowClient, settings: Settings) -> None:
    @mcp.tool(annotations=READ_ONLY)
    async def get_service_request(ctx: Context, number: str) -> dict[str, Any]:
        """Retrieve a service request by number.

        Accepts a request header number (REQ...) or a requested-item number
        (RITM...); the correct table is chosen automatically.
        """
        try:
            token = get_bearer_token(ctx)
            num = number.strip().upper()
            if num.startswith("RITM"):
                record = await client.get_by_number(token, "sc_req_item", num, fields=RITM_FIELDS)
                key = "requested_item"
            elif num.startswith("REQ"):
                record = await client.get_by_number(token, "sc_request", num, fields=REQ_FIELDS)
                key = "service_request"
            else:
                # Unknown prefix: try requested item first, then the header.
                record = await client.get_by_number(token, "sc_req_item", num, fields=RITM_FIELDS)
                key = "requested_item"
                if record is None:
                    record = await client.get_by_number(token, "sc_request", num, fields=REQ_FIELDS)
                    key = "service_request"
        except Exception as exc:  # noqa: BLE001
            return error_result(exc)
        if record is None:
            return not_found("service request", number)
        return {key: record}

    @mcp.tool(annotations=READ_ONLY)
    async def list_service_requests(
        ctx: Context,
        text: str | None = None,
        requested_for: str | None = None,
        opened_within_days: int | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        """List requested items (RITM) with optional filters.

        Args:
            text: keyword to match in the short description (contains).
            requested_for: name of the person the item was requested for.
            opened_within_days: only items opened in the last N days.
            limit: max records (capped by the server).
        """
        try:
            token = get_bearer_token(ctx)
            clauses = []
            if text:
                clauses.append(like("short_description", text))
            if requested_for:
                clauses.append(like("requested_for.name", requested_for))
            if opened_within_days and opened_within_days > 0:
                clauses.append(f"opened_at>=javascript:gs.daysAgoStart({int(opened_within_days)})")

            rows = await client.list_records(
                token,
                "sc_req_item",
                query="^".join(clauses),
                fields=RITM_FIELDS,
                limit=limit,
                order_by_desc="opened_at",
            )
        except Exception as exc:  # noqa: BLE001
            return error_result(exc)
        return {"count": len(rows), "requested_items": rows}
