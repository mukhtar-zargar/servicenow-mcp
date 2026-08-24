"""Helpers shared across tool modules: query building, sanitizing, errors."""

from __future__ import annotations

from typing import Any

from ..auth import MissingTokenError
from ..servicenow import ServiceNowError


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
