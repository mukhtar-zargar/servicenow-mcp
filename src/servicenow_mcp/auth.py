"""Per-user OAuth token passthrough.

Copilot Studio (and other MCP clients) authenticate each *user* via OAuth 2.0
and attach that user's ServiceNow access token as the request's ``Authorization:
Bearer <token>`` header. We extract it here and forward it verbatim to
ServiceNow, so ServiceNow enforces the signed-in user's own ACLs. The server
never stores or brokers user credentials.
"""

from __future__ import annotations

from mcp.server.fastmcp import Context


class MissingTokenError(Exception):
    """Raised when a call arrives without a usable Bearer token."""


def get_bearer_token(ctx: Context) -> str:
    """Extract the caller's ServiceNow Bearer token from the HTTP request.

    Relies on FastMCP exposing the underlying Starlette request via the tool's
    :class:`~mcp.server.fastmcp.Context`. Raises :class:`MissingTokenError` with
    a caller-friendly message if no valid token is present.
    """
    request = getattr(ctx.request_context, "request", None)
    if request is None:
        raise MissingTokenError(
            "No HTTP request context is available; this server must be reached "
            "over the Streamable HTTP transport with a per-user OAuth token."
        )

    header = request.headers.get("authorization")
    if not header or not header.lower().startswith("bearer "):
        raise MissingTokenError(
            "Missing or malformed Authorization header. Sign in to ServiceNow "
            "so the agent can act on your behalf."
        )

    token = header.split(" ", 1)[1].strip()
    if not token:
        raise MissingTokenError("Authorization header contained an empty Bearer token.")
    return token
