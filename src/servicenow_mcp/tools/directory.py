"""User and group lookup (Tier 1, read-only)."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import Context, FastMCP

from ..auth import get_bearer_token
from ..config import Settings
from ..servicenow import ServiceNowClient
from .common import READ_ONLY, error_result, join, like

USER_TABLE = "sys_user"
USER_FIELDS = [
    "name", "user_name", "email", "title", "department", "location",
    "manager", "phone", "mobile_phone", "active", "sys_id",
]
GROUP_TABLE = "sys_user_group"
GROUP_FIELDS = ["name", "description", "email", "manager", "active", "sys_id"]

# Resolves the session's own user via an inline server-side script evaluated
# as part of the encoded query — the same mechanism already used elsewhere in
# this codebase for relative date filters (e.g. javascript:gs.daysAgoStart()).
# Deliberately NOT using the "/sys_user/me" pseudo-sys_id some blogs describe:
# it isn't consistently supported and returns a plain 404 when it isn't.
_CURRENT_USER_QUERY = "sys_id=javascript:gs.getUserID()"


async def current_user(
    client: ServiceNowClient, token: str, fields: list[str] | None = None
) -> dict[str, Any] | None:
    """Resolve the ServiceNow user behind the calling session's token."""
    rows = await client.list_records(
        token, USER_TABLE, query=_CURRENT_USER_QUERY, fields=fields or USER_FIELDS, limit=1
    )
    return rows[0] if rows else None


def register(mcp: FastMCP, client: ServiceNowClient, settings: Settings) -> None:
    @mcp.tool(annotations=READ_ONLY)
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

    @mcp.tool(annotations=READ_ONLY)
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

    @mcp.tool(annotations=READ_ONLY)
    async def get_current_user(ctx: Context) -> dict[str, Any]:
        """Look up the ServiceNow identity of whoever is signed in right now.

        Resolves the real ServiceNow account behind the current session's
        token — not the display name the calling chat client happens to show,
        which may differ from the person's actual ServiceNow username.
        """
        try:
            token = get_bearer_token(ctx)
            record = await current_user(client, token)
        except Exception as exc:  # noqa: BLE001
            return error_result(exc)
        if record is None:
            return {
                "error": "not_found",
                "message": "Could not resolve the current user's ServiceNow profile.",
            }
        return {"current_user": record}
