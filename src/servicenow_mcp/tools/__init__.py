"""MCP tool registration.

Each submodule exposes a ``register(mcp, client, settings)`` function that
attaches its tools to the FastMCP instance. ``register_all`` wires them up in
one call from ``server.py``.

Phase 1 registers read-only Tier-1 tools plus the deterministic Tier-2 tools.
Write operations (create/update) are deliberately not registered yet.
"""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from ..config import Settings
from ..servicenow import ServiceNowClient
from . import (
    analytics,
    changes,
    cmdb,
    context,
    correlation,
    directory,
    incidents,
    knowledge,
    requests,
    similar,
)

_MODULES = [
    # Tier 1 — direct retrieval
    incidents,
    changes,
    requests,
    cmdb,
    knowledge,
    directory,
    # Tier 2 — deterministic logic
    correlation,
    analytics,
    similar,
    context,
]


def register_all(mcp: FastMCP, client: ServiceNowClient, settings: Settings) -> None:
    for module in _MODULES:
        module.register(mcp, client, settings)
