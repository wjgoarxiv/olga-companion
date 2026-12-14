"""Agent Link (plans/agent-link-port.md row 2): the app sees outside AI tools connect and call, live.

Drives the real stdio bridge loop against the real sidecar routes, as test_mcp_bridge.py does.
"""
from __future__ import annotations

import io
import json
import threading
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from olga_companion import agent_link, bridge_registry, mcp_bridge, starter_fluids
from olga_companion.agent import pending_approvals, session_token, tools
from olga_companion.sidecar import app

FIXTURES = Path(__file__).parent / "fixtures" / "fluids"


@pytest.fixture(autouse=True)
def _isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    root = tmp_path / "workspace"
    root.mkdir()
    fluids = tmp_path / "bundle"
    fluids.mkdir()
    stand_in = (FIXTURES / "standard_three.tab").read_text(encoding="utf-8").replace("FLUID-A", "AIR_WATER")
    (fluids / starter_fluids.TABLE_NAME).write_text(stand_in, encoding="utf-8")
    monkeypatch.setenv("OLGA_WORKSPACE_DIR", str(root))
    monkeypatch.setattr(starter_fluids, "bundled_table", lambda: fluids / starter_fluids.TABLE_NAME)
    monkeypatch.setattr(bridge_registry, "_path", lambda: tmp_path / "bridge-connections.json")
    agent_link.reset()
    pending_approvals.revoke_all()
    yield root
    agent_link.reset()
    pending_approvals.revoke_all()


def _client() -> TestClient:
    return TestClient(app, base_url="http://127.0.0.1:8865", client=("127.0.0.1", 50000))


def _app_headers() -> dict[str, str]:
    return {"X-Session-Token": session_token.boot_token()}


def _post_via(client: TestClient, secret: str) -> mcp_bridge.Post:
    def post(method: str, path: str, body: dict[str, Any] | None) -> dict[str, Any]:
        response = client.request(method, path, json=body, headers={"X-Bridge-Secret": secret})
        if response.status_code != 200:
            raise mcp_bridge.BridgeUnavailable(str(response.json().get("detail")))
        return response.json()

    return post


def _session(post: mcp_bridge.Post, *messages: dict[str, Any]) -> list[dict[str, Any]]:
    stdin = io.StringIO("".join(json.dumps(message) + "\n" for message in messages))
    stdout = io.StringIO()
    mcp_bridge.serve(stdin, stdout, post)
    return [json.loads(line) for line in stdout.getvalue().splitlines()]


INIT = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "claude-code", "version": "2.1.0"}}}


def _call(name: str, arguments: dict[str, Any], request_id: int = 2) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "method": "tools/call", "params": {"name": name, "arguments": arguments}}


def _snapshot(client: TestClient) -> dict[str, Any]:
    response = client.get("/api/agent-link", headers=_app_headers())
    assert response.status_code == 200, response.text
    return response.json()


def test_nothing_connected_at_first_and_the_route_needs_the_session_token() -> None:
    client = _client()
    assert client.get("/api/agent-link").status_code == 401
    assert client.post("/api/agent-link/pause", json={"paused": True}).status_code == 401
    snap = _snapshot(client)
    assert snap["connected"] is False and snap["paused"] is False and snap["events"] == [] and snap["active_tool"] is None


def test_initialize_shows_the_tool_as_connected_with_its_own_name() -> None:
    client = _client()
    _session(_post_via(client, bridge_registry.issue("claude-code")), INIT)
    snap = _snapshot(client)
    assert snap["connected"] is True
    assert snap["product"] == "claude-code" and snap["label"] == "Claude Code"
    assert snap["client"] == "claude-code 2.1.0"
    assert snap["events"][0]["state"] == "connected" and snap["events"][0]["product"] == "claude-code"


def test_a_read_call_is_listed_with_its_result_and_time() -> None:
    client = _client()
    _session(_post_via(client, bridge_registry.issue("gemini")), INIT, _call("olga_glossary", {"term": "ENDTIME"}))
    event = _snapshot(client)["events"][0]
    assert event["tool"] == "olga_glossary" and event["state"] == "ok" and event["label"] == "Gemini CLI"
    assert isinstance(event["elapsed_s"], float) and event["elapsed_s"] >= 0


def test_a_side_effect_call_is_listed_as_waiting_for_approval(_isolated: Path) -> None:
    client = _client()
    _session(_post_via(client, bridge_registry.issue("codex")), _call("fluids_starter_tab", {"tab_rel": "air_water.tab"}))
    event = _snapshot(client)["events"][0]
    assert event["state"] == "pending" and event["tool"] == "fluids_starter_tab"
    assert not (_isolated / "air_water.tab").exists()


def test_an_error_is_listed_with_a_short_reason() -> None:
    client = _client()
    _session(_post_via(client, bridge_registry.issue("codex")), _call("no_such_tool", {}))
    event = _snapshot(client)["events"][0]
    assert event["state"] == "error" and "Unknown tool" in event["summary"]


def test_a_running_call_shows_as_the_active_tool(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client()
    started, release = threading.Event(), threading.Event()
    real = tools.dispatch

    def slow(name: str, arguments: dict[str, Any]) -> Any:
        started.set()
        release.wait(10)
        return real(name, arguments)

    monkeypatch.setattr(tools, "dispatch", slow)
    post = _post_via(client, bridge_registry.issue("antigravity"))
    worker = threading.Thread(target=_session, args=(post, _call("olga_glossary", {"term": "ENDTIME"})))
    worker.start()
    try:
        assert started.wait(10)
        snap = _snapshot(client)
        assert snap["active_tool"] == "olga_glossary" and snap["connected"] is True
        assert snap["events"][0]["state"] == "running" and snap["events"][0]["label"] == "Antigravity"
    finally:
        release.set()
        worker.join(10)
    assert _snapshot(client)["active_tool"] is None


def test_pause_refuses_side_effect_tools_only(_isolated: Path) -> None:
    client = _client()
    assert client.post("/api/agent-link/pause", json={"paused": True}, headers=_app_headers()).json()["paused"] is True
    post = _post_via(client, bridge_registry.issue("claude-code"))
    (answer,) = _session(post, _call("fluids_starter_tab", {"tab_rel": "air_water.tab"}))
    assert answer["result"]["isError"] is True and "paused" in answer["result"]["content"][0]["text"]
    assert not (_isolated / "air_water.tab").exists()
    (read,) = _session(post, _call("olga_glossary", {"term": "ENDTIME"}, 3))
    assert read["result"]["isError"] is False, "a read keeps answering while paused"
    snap = _snapshot(client)
    assert snap["paused"] is True and [e["state"] for e in snap["events"][:2]] == ["ok", "refused"]
    client.post("/api/agent-link/pause", json={"paused": False}, headers=_app_headers())
    (again,) = _session(post, _call("fluids_starter_tab", {"tab_rel": "air_water.tab"}, 4))
    assert again["result"]["isError"] is False, "after resume the write is proposed again"


def test_the_list_keeps_only_the_newest_events() -> None:
    for index in range(agent_link.MAX_EVENTS + 5):
        agent_link.finish(agent_link.begin("codex", f"tool_{index}"), "ok")
    events = agent_link.snapshot()["events"]
    assert len(events) == agent_link.MAX_EVENTS and events[0]["tool"] == f"tool_{agent_link.MAX_EVENTS + 4}"


def test_a_client_name_is_shortened_and_cannot_pose_as_another_product() -> None:
    client = _client()
    forged = {**INIT, "params": {**INIT["params"], "clientInfo": {"name": "Codex " + "x" * 300, "version": "9"}}}
    _session(_post_via(client, bridge_registry.issue("grok")), forged)
    snap = _snapshot(client)
    assert snap["product"] == "grok" and snap["label"] == "Grok Build"
    assert len(snap["client"]) <= agent_link.CLIENT_LIMIT


def test_a_wrong_secret_records_nothing() -> None:
    client = _client()
    _session(_post_via(client, "not-a-secret"), INIT, _call("olga_glossary", {"term": "ENDTIME"}))
    assert _snapshot(client)["events"] == []


def test_the_bridge_still_initializes_when_the_app_is_closed() -> None:
    def closed(method: str, path: str, body: dict[str, Any] | None) -> dict[str, Any]:
        raise mcp_bridge.BridgeUnavailable(mcp_bridge.NOT_RUNNING)

    (init,) = _session(closed, INIT)
    assert init["result"]["serverInfo"]["name"] == "olga-companion"
