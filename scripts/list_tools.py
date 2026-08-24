"""Print a catalog of every tool this MCP server exposes — name, description,
and input schema — similar in spirit to a Swagger/OpenAPI tool list.

Does not require a running server or a ServiceNow connection; it builds the
server in-process and reads its tool registry directly.

Usage:
    SERVICENOW_INSTANCE_URL=https://dummy.service-now.com \
        .venv/Scripts/python scripts/list_tools.py [--json]
"""

from __future__ import annotations

import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from servicenow_mcp.config import Settings  # noqa: E402
from servicenow_mcp.server import build_server  # noqa: E402


async def catalog() -> list[dict]:
    # A placeholder instance URL is fine — listing tools needs no network call.
    settings = Settings(instance_url="https://placeholder.service-now.com")
    server = build_server(settings)
    tools = await server.list_tools()
    return [
        {
            "name": t.name,
            "description": (t.description or "").strip(),
            "input_schema": t.inputSchema,
        }
        for t in sorted(tools, key=lambda x: x.name)
    ]


def main() -> None:
    # Windows consoles often default to a non-UTF-8 codepage; tool docstrings
    # can contain characters (e.g. em dashes) that would otherwise mangle.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    entries = asyncio.run(catalog())

    if "--json" in sys.argv:
        print(json.dumps(entries, indent=2))
        return

    print(f"{len(entries)} tools\n" + "=" * 40)
    for e in entries:
        print(f"\n## {e['name']}")
        if e["description"]:
            print(e["description"])
        props = (e["input_schema"] or {}).get("properties", {})
        required = set((e["input_schema"] or {}).get("required", []))
        if props:
            print("\nParameters:")
            for pname, pschema in props.items():
                ptype = pschema.get("type", "any")
                mark = "required" if pname in required else "optional"
                print(f"  - {pname} ({ptype}, {mark})")


if __name__ == "__main__":
    main()
