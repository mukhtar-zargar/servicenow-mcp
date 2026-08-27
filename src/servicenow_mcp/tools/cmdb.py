"""Configuration Item (CI) lookup + CMDB impact analysis.

``get_configuration_item`` and ``find_configuration_items`` are Tier-1 lookups.
``get_ci_impact`` is a Tier-2 deterministic tool that traverses the
``cmdb_rel_ci`` relationship graph in code (graph traversal belongs here, not
in the LLM).
"""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import Context, FastMCP

from ..auth import get_bearer_token
from ..config import Settings
from ..servicenow import ServiceNowClient
from .common import READ_ONLY, error_result, like, not_found

CI_TABLE = "cmdb_ci"
REL_TABLE = "cmdb_rel_ci"
CI_FIELDS = [
    "name", "sys_class_name", "sys_id", "operational_status", "install_status",
    "short_description", "category", "subcategory", "manufacturer",
    "model_id", "location", "owned_by", "support_group",
]

# Guardrails for graph traversal.
MAX_DEPTH = 4
MAX_NODES = 200


def register(mcp: FastMCP, client: ServiceNowClient, settings: Settings) -> None:
    async def _resolve_ci(token: str, identifier: str) -> dict[str, Any] | None:
        """Resolve a CI by sys_id (32 hex chars) or by exact/like name."""
        ident = identifier.strip()
        if len(ident) == 32 and all(c in "0123456789abcdef" for c in ident.lower()):
            rec = await client.get_by_sys_id(token, CI_TABLE, ident, fields=CI_FIELDS)
            if rec:
                return rec
        rows = await client.list_records(
            token, CI_TABLE, query=f"name={ident}", fields=CI_FIELDS, limit=1
        )
        if rows:
            return rows[0]
        rows = await client.list_records(
            token, CI_TABLE, query=like("name", ident), fields=CI_FIELDS, limit=1
        )
        return rows[0] if rows else None

    @mcp.tool(annotations=READ_ONLY)
    async def get_configuration_item(ctx: Context, name_or_sys_id: str) -> dict[str, Any]:
        """Look up a Configuration Item (CI) by name or sys_id."""
        try:
            token = get_bearer_token(ctx)
            record = await _resolve_ci(token, name_or_sys_id)
        except Exception as exc:  # noqa: BLE001
            return error_result(exc)
        if record is None:
            return not_found("configuration item", name_or_sys_id)
        return {"configuration_item": record}

    @mcp.tool(annotations=READ_ONLY)
    async def find_configuration_items(
        ctx: Context,
        text: str,
        ci_class: str | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        """Search CIs by name (contains), optionally filtered by CI class.

        Args:
            text: substring to match against the CI name.
            ci_class: table/class name to restrict to (e.g. cmdb_ci_server).
            limit: max records (capped by the server).
        """
        try:
            token = get_bearer_token(ctx)
            table = ci_class.strip() if ci_class else CI_TABLE
            rows = await client.list_records(
                token, table, query=like("name", text), fields=CI_FIELDS, limit=limit
            )
        except Exception as exc:  # noqa: BLE001
            return error_result(exc)
        return {"count": len(rows), "configuration_items": rows}

    @mcp.tool(annotations=READ_ONLY)
    async def get_ci_impact(
        ctx: Context,
        name_or_sys_id: str,
        depth: int = 2,
        direction: str = "both",
    ) -> dict[str, Any]:
        """Traverse the CMDB relationship graph to find CIs related to a CI.

        Useful for impact analysis ("what is connected to / depends on this CI").
        Traversal is breadth-first over cmdb_rel_ci and bounded for safety.

        Args:
            name_or_sys_id: the CI to start from (name or sys_id).
            depth: how many relationship hops to follow (1-4).
            direction: "downstream" (this CI's children), "upstream" (its
                parents), or "both" (default). Business meaning depends on the
                CMDB's relationship types, which are returned so results can be
                interpreted correctly.
        """
        try:
            token = get_bearer_token(ctx)
            depth = max(1, min(int(depth), MAX_DEPTH))
            direction = direction.lower().strip()
            if direction not in ("downstream", "upstream", "both"):
                direction = "both"

            root = await _resolve_ci(token, name_or_sys_id)
            if root is None:
                return not_found("configuration item", name_or_sys_id)
            root_id = root["sys_id"]

            visited: set[str] = {root_id}
            related: list[dict[str, Any]] = []
            frontier = [root_id]

            for hop in range(1, depth + 1):
                if not frontier or len(visited) >= MAX_NODES:
                    break
                next_frontier: list[str] = []
                for node_id in frontier:
                    rels = await _relationships(client, token, node_id, direction)
                    for other, rel_type, rel_dir in rels:
                        oid = other.get("value")
                        oname = other.get("display_value")
                        if not oid or oid in visited:
                            continue
                        visited.add(oid)
                        related.append({
                            "sys_id": oid,
                            "name": oname,
                            "relationship": rel_type,
                            "direction": rel_dir,
                            "hops": hop,
                        })
                        next_frontier.append(oid)
                        if len(visited) >= MAX_NODES:
                            break
                frontier = next_frontier

            result: dict[str, Any] = {
                "ci": {"sys_id": root_id, "name": root.get("name"),
                       "class": root.get("sys_class_name")},
                "depth": depth,
                "direction": direction,
                "related_count": len(related),
                "related_cis": related,
            }
            if len(visited) >= MAX_NODES:
                result["truncated"] = (
                    f"Traversal stopped at the {MAX_NODES}-CI safety cap; "
                    f"results may be incomplete."
                )
            return result
        except Exception as exc:  # noqa: BLE001
            return error_result(exc)


async def _relationships(
    client: ServiceNowClient, token: str, ci_sys_id: str, direction: str
) -> list[tuple[dict[str, Any], str, str]]:
    """Return (other_ci, relationship_type, direction) tuples for one CI."""
    out: list[tuple[dict[str, Any], str, str]] = []

    if direction in ("downstream", "both"):
        rows = await client.list_records(
            token, REL_TABLE, query=f"parent={ci_sys_id}",
            fields=["parent", "child", "type"], limit=MAX_NODES, display_value="all",
        )
        for r in rows:
            out.append((_ref(r.get("child")), _ref_display(r.get("type")), "downstream"))

    if direction in ("upstream", "both"):
        rows = await client.list_records(
            token, REL_TABLE, query=f"child={ci_sys_id}",
            fields=["parent", "child", "type"], limit=MAX_NODES, display_value="all",
        )
        for r in rows:
            out.append((_ref(r.get("parent")), _ref_display(r.get("type")), "upstream"))

    return out


def _ref(value: Any) -> dict[str, Any]:
    """Normalize a display_value='all' reference field to {value, display_value}."""
    if isinstance(value, dict):
        return {"value": value.get("value"), "display_value": value.get("display_value")}
    return {"value": value, "display_value": value}


def _ref_display(value: Any) -> str:
    if isinstance(value, dict):
        return value.get("display_value") or value.get("value") or "related to"
    return str(value) if value else "related to"
