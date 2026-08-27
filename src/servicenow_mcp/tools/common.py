"""Helpers shared across tool modules: query building, sanitizing, errors."""

from __future__ import annotations

from typing import Any

from mcp.types import ToolAnnotations

from ..auth import MissingTokenError
from ..servicenow import ServiceNowError

# Every read-only tool should carry this so MCP clients (Copilot Studio,
# Microsoft 365 Copilot) never prompt the user for confirmation on a lookup.
READ_ONLY = ToolAnnotations(readOnlyHint=True)


def sanitize(value: Any) -> str:
    """Neutralize characters that would break/inject a ServiceNow encoded query.

    ``^`` and ``=`` are the query delimiters; stripping them from user-supplied
    values prevents a free-text term from silently widening or altering a query.
    """
    text = str(value)
    return text.replace("^", " ").replace("=", " ").strip()


def eq(field: str, value: Any) -> str:
    return f"{field}={sanitize(value)}"


def like(field: str, value: Any) -> str:
    return f"{field}LIKE{sanitize(value)}"


def join(*clauses: str | None) -> str:
    """Join non-empty encoded-query clauses with ``^`` (logical AND)."""
    return "^".join(c for c in clauses if c)


def error_result(exc: Exception) -> dict[str, Any]:
    """Translate an exception into a structured, LLM-friendly error payload."""
    if isinstance(exc, MissingTokenError):
        return {"error": "authentication_required", "message": str(exc)}
    if isinstance(exc, ServiceNowError):
        return {
            "error": "servicenow_error",
            "status": exc.status,
            "message": exc.detail,
        }
    return {"error": "unexpected", "message": str(exc)}


def not_found(kind: str, identifier: str) -> dict[str, Any]:
    return {
        "error": "not_found",
        "message": f"No {kind} found for '{identifier}'. It may not exist or "
        f"you may not have access to it.",
    }


def preview(action: str, table: str, fields: dict[str, Any], **context: Any) -> dict[str, Any]:
    """Dry-run payload for a write tool called without ``confirm=True``.

    Write tools return this instead of touching ServiceNow so the calling
    agent must show the exact change to the user and re-call with
    ``confirm=True`` only after explicit approval. This is enforced here in
    the server, not just left to the MCP client's own confirmation UI, since
    this server is meant to work with any MCP client.
    """
    return {
        "preview": True,
        "action": action,
        "table": table,
        "fields": fields,
        **context,
        "message": (
            f"This would {action} a {table} record with the fields shown above. "
            f"Show this to the user and get explicit approval, then call this "
            f"tool again with confirm=true to actually make the change."
        ),
    }
