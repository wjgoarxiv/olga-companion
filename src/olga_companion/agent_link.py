"""Agent Link: what outside AI tools are doing with the app right now (plans/agent-link-port.md).

Every call from an outside tool reaches the sidecar at /api/bridge/call, so the feed is kept
here, in memory: who is connected, the tool that is running, the latest calls with their result
and time. The product comes from the caller's secret; the client's own name (MCP `initialize`)
is only shown next to it. Pause makes the bridge refuse every outside call until resumed.
"""

from __future__ import annotations

import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Final

from . import bridge_registry

MAX_EVENTS: Final = 40
CLIENT_LIMIT: Final = 60
SUMMARY_LIMIT: Final = 160
ACTIVE_WINDOW_S: Final = 90.0
STATES: Final = frozenset({"connected", "running", "ok", "pending", "error", "refused"})

_LOCK = threading.Lock()
_events: list[dict[str, Any]] = []
_started: dict[str, float] = {}
_state: dict[str, Any] = {"paused": False, "product": None, "client": None, "last_seen": None, "last_seen_at": None}
_clients: dict[str, str] = {}


def _clip(text: Any, limit: int) -> str:
    value = " ".join(str(text or "").split())
    return value if len(value) <= limit else value[: limit - 1] + "…"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _seen(product: str) -> None:
    _state["product"] = product
    _state["client"] = _clients.get(product)
    _state["last_seen"] = time.monotonic()
    _state["last_seen_at"] = _now_iso()


def _row(product: str, tool: str, state: str) -> dict[str, Any]:
    row = {
        "id": uuid.uuid4().hex[:12],
        "product": product,
        "label": bridge_registry.PRODUCTS.get(product, product),
        "client": _clients.get(product),
        "tool": _clip(tool, 80),
        "state": state,
        "elapsed_s": None,
        "summary": "",
        "at": _now_iso(),
    }
    _events.insert(0, row)
    for gone in _events[MAX_EVENTS:]:
        _started.pop(gone["id"], None)
    del _events[MAX_EVENTS:]
    return row


def hello(product: str, name: Any, version: Any) -> None:
    """An outside tool started its MCP session (the bridge forwards `initialize`)."""
    client = _clip(" ".join(part for part in (_clip(name, CLIENT_LIMIT), _clip(version, 20)) if part), CLIENT_LIMIT)
    with _LOCK:
        if client:
            _clients[product] = client
        _seen(product)
        _row(product, "session", "connected")


def begin(product: str, tool: str) -> str:
    with _LOCK:
        _seen(product)
        row = _row(product, tool, "running")
        _started[row["id"]] = time.monotonic()
        return row["id"]


def finish(event_id: str, state: str, summary: str = "") -> None:
    with _LOCK:
        started = _started.pop(event_id, None)
        row = next((item for item in _events if item["id"] == event_id), None)
        if row is None:
            return
        row["state"] = state if state in STATES else "ok"
        row["summary"] = _clip(summary, SUMMARY_LIMIT)
        if started is not None:
            row["elapsed_s"] = round(time.monotonic() - started, 2)
        _seen(row["product"])


def refused(product: str, tool: str, summary: str) -> None:
    with _LOCK:
        _seen(product)
        row = _row(product, tool, "refused")
        row["summary"] = _clip(summary, SUMMARY_LIMIT)
        row["elapsed_s"] = 0.0


def set_paused(paused: bool) -> None:
    with _LOCK:
        _state["paused"] = bool(paused)


def is_paused() -> bool:
    with _LOCK:
        return bool(_state["paused"])


def snapshot() -> dict[str, Any]:
    now = time.monotonic()
    with _LOCK:
        events = []
        for row in _events:
            item = dict(row)
            if item["state"] == "running" and item["id"] in _started:
                item["elapsed_s"] = round(now - _started[item["id"]], 2)
            events.append(item)
        active = next((item for item in events if item["state"] == "running"), None)
        last_seen = _state["last_seen"]
        recent = last_seen is not None and now - last_seen <= ACTIVE_WINDOW_S
        product = _state["product"]
        return {
            "connected": bool(recent or active),
            "paused": bool(_state["paused"]),
            "product": product,
            "label": bridge_registry.PRODUCTS.get(product) if product else None,
            "client": _state["client"],
            "active_tool": active["tool"] if active else None,
            "active_id": active["id"] if active else None,
            "last_seen_at": _state["last_seen_at"],
            "events": events,
        }


def reset() -> None:
    """Forget everything (tests)."""
    with _LOCK:
        _events.clear()
        _started.clear()
        _clients.clear()
        _state.update({"paused": False, "product": None, "client": None, "last_seen": None, "last_seen_at": None})
