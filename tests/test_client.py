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


async def test_create_record_posts_body_and_input_display_value():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.method
        captured["auth"] = request.headers.get("authorization")
        captured["input_display_value"] = request.url.params.get("sysparm_input_display_value")
        captured["body"] = request.content
        return httpx.Response(201, json={"result": {"number": "INC0010002", "sys_id": "abc123"}})

    client = _client(handler)
    result = await client.create_record(
        "usertoken", "incident", {"short_description": "printer down"}
    )
    assert captured["method"] == "POST"
    assert captured["auth"] == "Bearer usertoken"
    assert captured["input_display_value"] == "true"
    assert b"printer down" in captured["body"]
    assert result == {"number": "INC0010002", "sys_id": "abc123"}


async def test_update_record_patches_specific_sys_id():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.method
        captured["url"] = str(request.url).split("?")[0]
        return httpx.Response(200, json={"result": {"number": "INC0010002"}})

    client = _client(handler)
    result = await client.update_record("t", "incident", "abc123", {"state": "Resolved"})
    assert captured["method"] == "PATCH"
    assert captured["url"].endswith("/incident/abc123")
    assert result == {"number": "INC0010002"}


async def test_create_record_403_becomes_servicenow_error():
    client = _client(lambda r: httpx.Response(403, json={"error": {"message": "no create acl"}}))
    with pytest.raises(ServiceNowError) as exc:
        await client.create_record("t", "incident", {"short_description": "x"})
    assert exc.value.status == 403
