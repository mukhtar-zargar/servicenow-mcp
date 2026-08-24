"""MCP server entry point.

Builds a FastMCP server over the Streamable HTTP transport (required by Copilot
Studio), registers the ServiceNow tools, and exposes a ``/health`` probe for
container platforms. Authentication is per-user OAuth passthrough (see
``auth.py``); the server itself holds no credentials.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from mcp.server.fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse

from .config import Settings, load_settings
from .servicenow import ServiceNowClient
from .tools import register_all

logger = logging.getLogger("servicenow_mcp")


def build_server(settings: Settings | None = None) -> FastMCP:
    """Construct and fully wire the FastMCP server."""
    settings = settings or load_settings()
    client = ServiceNowClient(settings)

    @asynccontextmanager
    async def lifespan(_server: FastMCP):
        logger.info("ServiceNow MCP server starting (instance=%s)", settings.instance_url)
        try:
            yield {}
        finally:
            await client.aclose()
            logger.info("ServiceNow MCP server stopped")

    mcp = FastMCP(
        "servicenow",
        instructions=(
            "Tools for querying a ServiceNow instance (incidents, changes, "
            "service requests, CMDB, knowledge, users/groups) plus deterministic "
            "helpers for correlation, trends, CI impact, similar incidents, and "
            "incident context. All calls run as the signed-in user."
        ),
        stateless_http=True,
        host=settings.host,
        port=settings.port,
        lifespan=lifespan,
    )

    @mcp.custom_route("/health", methods=["GET"])
    async def health(_request: Request) -> JSONResponse:
        return JSONResponse({"status": "ok", "instance": settings.instance_url})

    register_all(mcp, client, settings)
    return mcp


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    server = build_server()
    server.run(transport="streamable-http")


if __name__ == "__main__":
    main()
