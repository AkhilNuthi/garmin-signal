import json

from app import settings_store
from app.agent.tools import TOOLS

HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


def rpc(client, path, method, params=None, headers=None):
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
    return client.post(path, json=body, headers={**HEADERS, **(headers or {})})


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_demo_server_initializes_and_lists_every_tool(client, frozen_today):
    init = rpc(client, "/mcp-demo/", "initialize",
               {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}})
    assert init.status_code == 200 and "instructions" in init.json()["result"]
    tools = rpc(client, "/mcp-demo/", "tools/list").json()["result"]["tools"]
    assert {t["name"] for t in tools} == set(TOOLS)
    assert all(t["annotations"]["readOnlyHint"] for t in tools)
    summarize = next(t for t in tools if t["name"] == "summarize_metric")
    assert summarize["inputSchema"]["required"] == ["metric"]  # window, or start and end
    assert {"window", "start", "end"} <= set(summarize["inputSchema"]["properties"])


def test_demo_tool_call_returns_data(client, frozen_today):
    result = rpc(client, "/mcp-demo/", "tools/call",
                 {"name": "summarize_metric", "arguments": {"metric": "steps", "start": "2026-11-10", "end": "2026-11-16"}}).json()["result"]
    assert result["isError"] is False
    assert json.loads(result["content"][0]["text"])["n"] == 7


def test_bad_arguments_come_back_as_a_tool_error(client, frozen_today):
    result = rpc(client, "/mcp-demo/", "tools/call",
                 {"name": "summarize_metric", "arguments": {"metric": "steps", "start": "2026-11-16", "end": "2026-11-10"}}).json()["result"]
    assert result["isError"] is True


def test_private_server_needs_the_agent_token(client, frozen_today):
    assert rpc(client, "/mcp/", "tools/list").status_code == 401
    assert rpc(client, "/mcp/", "tools/list", headers=bearer("wrong")).status_code == 401
    assert rpc(client, "/mcp/", "tools/list", headers=bearer(settings_store.agent_token())).status_code == 200


def test_rotating_the_token_invalidates_the_old_one(client, frozen_today):
    old = client.get("/api/agent/token").json()["token"]
    new = client.post("/api/agent/token/rotate").json()["token"]
    assert old != new
    assert rpc(client, "/mcp/", "tools/list", headers=bearer(old)).status_code == 401
    assert rpc(client, "/mcp/", "tools/list", headers=bearer(new)).status_code == 200


def test_token_endpoint_gives_urls_and_is_live_only(client):
    data = client.get("/api/agent/token").json()
    assert data["mcp_url"].endswith("/mcp/") and data["demo_mcp_url"].endswith("/mcp-demo/")
    assert client.get("/api/agent/token?mode=demo").status_code == 403


def test_foreign_host_is_rejected(client, frozen_today):
    response = rpc(client, "/mcp-demo/", "tools/list", headers={"Host": "evil.example"})
    assert response.status_code in (403, 421)
