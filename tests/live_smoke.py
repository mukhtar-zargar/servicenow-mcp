"""Manual live smoke test against a running server (not part of pytest).

Usage: start the server, then run this script. Verifies the Streamable HTTP
transport, tool discovery, and the OAuth token-passthrough behavior.
"""

import asyncio
import json

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

BASE = "http://localhost:8000"


async def call_tool(headers, name, args):
    async with streamablehttp_client(f"{BASE}/mcp", headers=headers) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            result = await session.call_tool(name, args)
            payload = result.content[0].text if result.content else "<empty>"
            return len(tools.tools), payload


async def main():
    # 1) health probe
    async with httpx.AsyncClient() as c:
        h = await c.get(f"{BASE}/health")
        print("HEALTH:", h.status_code, h.json())

    # 2) no auth header -> authentication_required
    n, payload = await call_tool({}, "get_incident", {"number": "INC0010001"})
    print(f"\nTOOLS DISCOVERED: {n}")
    print("NO-TOKEN CALL:", payload)
    assert "authentication_required" in payload, "expected auth error without token"

    # 3) with a bearer token -> extracted + forwarded to ServiceNow
    #    (dev123 is unreachable, so we expect a servicenow_error, proving the
    #     token reached the forwarding path)
    n, payload = await call_tool(
        {"Authorization": "Bearer fake-user-token"},
        "get_incident", {"number": "INC0010001"},
    )
    print("WITH-TOKEN CALL:", payload)
    data = json.loads(payload)
    assert data.get("error") == "servicenow_error", "expected forward attempt to ServiceNow"

    print("\nSMOKE TEST PASSED: transport + discovery + auth passthrough all verified.")


if __name__ == "__main__":
    asyncio.run(main())
