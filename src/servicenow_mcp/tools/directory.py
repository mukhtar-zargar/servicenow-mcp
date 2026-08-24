"""User and group lookup (Tier 1, read-only)."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import Context, FastMCP

from ..auth import get_bearer_token
from ..config import Settings
from ..servicenow import ServiceNowClient
from .common import error_result, join, like

USER_TABLE = "sys_user"
USER_FIELDS = [
    "name", "user_name", "email", "title", "department", "location",
    "manager", "phone", "mobile_phone", "active", "sys_id",
]
GROUP_TABLE = "sys_user_group"
GROUP_FIELDS = ["name", "description", "email", "manager", "active", "sys_id"]


def register(mcp: FastMCP, client: ServiceNowClient, settings: Settings) -> None:
    @mcp.tool()
    async def lookup_user(ctx: Context, query: str, limit: int | None = None) -> dict[str, Any]:
        """Find users by name, username, or email (contains match).

        Args:
            query: text to match against name, user_name, or email.
            limit: max users (capped by the server).
        """
        try:
            token = get_bearer_token(ctx)
            q = join(
                like("name", query)
                + f"^OR{like('user_name', query)}"
                + f"^OR{like('email', query)}"
            )
            rows = await client.list_records(
                token, USER_TABLE, query=q, fields=USER_FIELDS, limit=limit
            )
        except Exception as exc:  # noqa: BLE001
            return error_result(exc)
        return {"count": len(rows), "users": rows}

    @mcp.tool()
    async def lookup_group(ctx: Context, query: str, limit: int | None = None) -> dict[str, Any]:
        """Find groups by name or description (contains match)."""
        try:
            token = get_bearer_token(ctx)
            q = like("name", query) + f"^OR{like('description', query)}"
            rows = await client.list_records(
                token, GROUP_TABLE, query=q, fields=GROUP_FIELDS, limit=limit
            )
        except Exception as exc:  # noqa: BLE001
            return error_result(exc)
        return {"count": len(rows), "groups": rows}
