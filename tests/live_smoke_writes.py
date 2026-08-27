"""Manual live smoke test for the confirm-gated write tools (not part of pytest).

Verifies: confirm=false returns a preview (no ServiceNow call attempted beyond
the sys_id lookup for update/note tools); confirm=true attempts the real write
(and fails against a fake instance, proving it actually tried).
"""

import asyncio
import json

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

BASE = "http://localhost:8001"
HEADERS = {"Authorization": "Bearer fake-user-token"}


async def call(name, args):
    async with streamablehttp_client(f"{BASE}/mcp", headers=HEADERS) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(name, args)
            return result.content[0].text if result.content else "<empty>"


async def main():
    preview_payload = await call(
        "create_incident", {"short_description": "printer on fire"}
    )
    print("CREATE (no confirm):", preview_payload)
    data = json.loads(preview_payload)
    assert data.get("preview") is True, "expected a dry-run preview, not an execution"
    assert data["fields"]["short_description"] == "printer on fire"

    confirmed_payload = await call(
        "create_incident", {"short_description": "printer on fire", "confirm": True}
    )
    print("\nCREATE (confirm=true):", confirmed_payload)
    data2 = json.loads(confirmed_payload)
    assert data2.get("error") == "servicenow_error", "expected a real (failed) attempt, not a preview"

    print("\nSMOKE TEST PASSED: confirm=false previews, confirm=true actually attempts the write.")


if __name__ == "__main__":
    asyncio.run(main())
