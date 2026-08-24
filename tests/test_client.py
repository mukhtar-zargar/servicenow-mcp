import httpx
import pytest

from servicenow_mcp.config import Settings
from servicenow_mcp.servicenow import ServiceNowClient, ServiceNowError

SETTINGS = Settings(instance_url="https://dev12345.service-now.com", max_limit=50)


def _client(handler) -> ServiceNowClient:
    transport = httpx.MockTransport(handler)
    return ServiceNowClient(SETTINGS, http=httpx.AsyncClient(transport=transport))


async def test_list_records_forwards_token_and_query():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["auth"] = request.headers.get("authorization")
        captured["query"] = request.url.params.get("sysparm_query")
        captured["limit"] = request.url.params.get("sysparm_limit")
        return httpx.Response(200, json={"result": [{"number": "INC001"}]})

    client = _client(handler)
    rows = await client.list_records(
        "usertoken", "incident", query="active=true", limit=999
    )
    assert rows == [{"number": "INC001"}]
    assert captured["auth"] == "Bearer usertoken"
    assert captured["query"] == "active=true"
    # limit clamped to max_limit (50)
    assert captured["limit"] == "50"


async def test_get_by_number_returns_single_record():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params.get("sysparm_query") == "number=INC0010001"
        return httpx.Response(200, json={"result": [{"number": "INC0010001"}]})

    client = _client(handler)
    rec = await client.get_by_number("t", "incident", "INC0010001")
    assert rec["number"] == "INC0010001"


async def test_get_by_number_none_when_empty():
    client = _client(lambda r: httpx.Response(200, json={"result": []}))
    assert await client.get_by_number("t", "incident", "INC404") is None


async def test_403_becomes_servicenow_error():
    client = _client(lambda r: httpx.Response(403, json={"error": {"message": "no acl"}}))
    with pytest.raises(ServiceNowError) as exc:
        await client.list_records("t", "incident")
    assert exc.value.status == 403


async def test_aggregate_passes_group_by():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["group_by"] = request.url.params.get("sysparm_group_by")
        captured["count"] = request.url.params.get("sysparm_count")
        return httpx.Response(200, json={"result": [
            {"groupby_fields": [{"field": "category", "value": "network",
                                 "display_value": "Network"}],
             "stats": {"count": "7"}},
        ]})

    client = _client(handler)
    result = await client.aggregate("t", "incident", group_by="category")
    assert captured["group_by"] == "category"
    assert captured["count"] == "true"
    assert result[0]["stats"]["count"] == "7"


async def test_get_by_sys_id_404_returns_none():
    client = _client(lambda r: httpx.Response(404, json={"error": {"message": "nope"}}))
    assert await client.get_by_sys_id("t", "cmdb_ci", "abc") is None
