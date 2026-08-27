"""Knowledge article retrieval (Tier 1, read-only)."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import Context, FastMCP

from ..auth import get_bearer_token
from ..config import Settings
from ..servicenow import ServiceNowClient
from .common import READ_ONLY, error_result, join, like, not_found

TABLE = "kb_knowledge"
FIELDS = [
    "number", "short_description", "text", "kb_category", "kb_knowledge_base",
    "workflow_state", "published", "author", "sys_view_count", "sys_id",
]


def register(mcp: FastMCP, client: ServiceNowClient, settings: Settings) -> None:
    @mcp.tool(annotations=READ_ONLY)
    async def search_knowledge(
        ctx: Context,
        text: str,
        published_only: bool = True,
        limit: int | None = None,
    ) -> dict[str, Any]:
        """Search knowledge articles by keyword.

        Matches the query against article titles (short description). Only
        published, active articles are returned by default.

        Args:
            text: keyword(s) to search for.
            published_only: restrict to published articles (default true).
            limit: max articles (capped by the server).
        """
        try:
            token = get_bearer_token(ctx)
            clauses = [like("short_description", text), "active=true"]
            if published_only:
                clauses.append("workflow_state=published")
            rows = await client.list_records(
                token,
                TABLE,
                query=join(*clauses),
                fields=FIELDS,
                limit=limit,
                order_by_desc="sys_view_count",
            )
        except Exception as exc:  # noqa: BLE001
            return error_result(exc)
        return {"count": len(rows), "articles": rows}

    @mcp.tool(annotations=READ_ONLY)
    async def get_knowledge_article(ctx: Context, number: str) -> dict[str, Any]:
        """Retrieve the full text of a knowledge article by number (e.g. KB0010001)."""
        try:
            token = get_bearer_token(ctx)
            record = await client.get_by_number(token, TABLE, number.strip(), fields=FIELDS)
        except Exception as exc:  # noqa: BLE001
            return error_result(exc)
        if record is None:
            return not_found("knowledge article", number)
        return {"article": record}
