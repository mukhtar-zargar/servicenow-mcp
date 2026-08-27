import httpx

from servicenow_mcp.config import Settings
from servicenow_mcp.servicenow import ServiceNowClient
from servicenow_mcp.tools.directory import current_user

SETTINGS = Settings(instance_url="https://dev12345.service-now.com")


def _client(handler) -> ServiceNowClient:
    transport = httpx.MockTransport(handler)
    return ServiceNowClient(SETTINGS, http=httpx.AsyncClient(transport=transport))


async def test_current_user_uses_inline_script_query_not_me_pseudo_id():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["query"] = request.url.params.get("sysparm_query")
        return httpx.Response(
            200, json={"result": [{"name": "System Administrator", "sys_id": "abc"}]}
        )

    client = _client(handler)
    record = await current_user(client, "usertoken")
    assert captured["query"] == "sys_id=javascript:gs.getUserID()"
    assert record["name"] == "System Administrator"


async def test_current_user_none_when_no_match():
    client = _client(lambda r: httpx.Response(200, json={"result": []}))
    assert await current_user(client, "t") is None
