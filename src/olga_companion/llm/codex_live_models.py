"""The signed-in ChatGPT account's Codex models, read from the Codex backend (owner request 2026-12-08).

The Codex CLI asks `GET /backend-api/codex/models` for its picker; this reads the same list,
so the app offers what the account offers now instead of a list fixed at build time. Each
model brings its own reasoning efforts, so a model released after this build can still be sent.
When the list cannot be read (signed out, offline, an answer of another shape) the caller
keeps the built-in list in codex_oauth_models.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import urllib.request
from typing import Any

logger = logging.getLogger(__name__)

# tests/conftest.py turns this off so no test reaches the network by accident.
LIVE = True
MODELS_ENDPOINT = "https://chatgpt.com/backend-api/codex/models"
# The backend leaves out every model whose minimal_client_version is above the one asked
# with; the app sends Responses requests itself, so it asks as a client newer than any model.
CLIENT_VERSION = "99.0.0"
TTL_SECONDS = 600.0
TIMEOUT_SECONDS = 10.0
# Efforts the app can send (codex_oauth_models._VARIANT_PROFILE), in the picker's order.
EFFORT_ORDER = ("max", "xhigh", "high", "medium", "low")

_lock = threading.Lock()
_cache: dict[str, Any] = {"at": 0.0, "models": None, "refreshing": False}


def _open(request: urllib.request.Request, timeout: float) -> bytes:
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed https URL
        return response.read()


def _request() -> Any | None:
    """The backend's answer, or None when signed out or the call fails. Never raises."""
    from . import codex_oauth
    from .copilot_requests import CHATGPT_BACKEND_ORIGINATOR, CHATGPT_BACKEND_USER_AGENT

    try:
        creds = codex_oauth.get_fresh_credentials()
    except Exception:  # noqa: BLE001  # noqa: BROAD_EXCEPT_OK - signed out reads as "no live list"
        return None
    headers = {
        "Authorization": f"Bearer {creds.access_token}",
        "Accept": "application/json",
        "originator": CHATGPT_BACKEND_ORIGINATOR,
        "User-Agent": CHATGPT_BACKEND_USER_AGENT,
    }
    if creds.account_id:
        headers["chatgpt-account-id"] = creds.account_id
    request = urllib.request.Request(f"{MODELS_ENDPOINT}?client_version={CLIENT_VERSION}", headers=headers)
    try:
        return json.loads(_open(request, TIMEOUT_SECONDS))
    except Exception as exc:  # noqa: BLE001  # noqa: BROAD_EXCEPT_OK - the built-in list stays
        logger.warning("Codex model list could not be read: %s", type(exc).__name__)
        return None


def parse(data: Any) -> list[dict[str, Any]]:
    """The models the account's own picker shows, by the backend's priority."""
    items = data.get("models") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return []
    found: list[tuple[float, dict[str, Any]]] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        slug = item.get("slug")
        if not isinstance(slug, str) or not slug or slug in seen:
            continue
        if item.get("visibility") != "list" or item.get("supported_in_api") is False:
            continue
        levels = item.get("supported_reasoning_levels")
        named = {level.get("effort") for level in levels if isinstance(level, dict)} if isinstance(levels, list) else set()
        efforts = tuple(effort for effort in EFFORT_ORDER if effort in named)
        if not efforts:
            continue
        default = item.get("default_reasoning_level")
        if default not in efforts:
            default = "medium" if "medium" in efforts else efforts[-1]
        label = item.get("display_name")
        priority = item.get("priority")
        seen.add(slug)
        found.append((
            float(priority) if isinstance(priority, (int, float)) else float("inf"),
            {"id": slug, "label": label if isinstance(label, str) and label.strip() else slug,
             "efforts": efforts, "default_effort": default},
        ))
    found.sort(key=lambda pair: pair[0])
    return [model for _, model in found]


def _fetch() -> list[dict[str, Any]] | None:
    data = _request()
    models = parse(data) if data is not None else []
    if not models:
        return None
    with _lock:
        _cache["models"] = models
        _cache["at"] = time.time()
    return models


def _warm() -> None:
    try:
        _fetch()
    finally:
        with _lock:
            _cache["refreshing"] = False


def _refresh_in_background() -> None:
    with _lock:
        if _cache["refreshing"]:
            return
        _cache["refreshing"] = True
    threading.Thread(target=_warm, name="codex-model-list", daemon=True).start()


def list_models(*, cache_only: bool = False) -> list[dict[str, Any]]:
    """The live list, or [] while it is unknown. `cache_only` never waits for the network:
    it serves what is cached and refreshes in the background."""
    with _lock:
        cached = _cache["models"]
        fresh = cached is not None and time.time() - float(_cache["at"]) < TTL_SECONDS
    if fresh or not LIVE:
        return list(cached or [])
    if cache_only:
        _refresh_in_background()
        return list(cached or [])
    return list(_fetch() or cached or [])


def known(model: str) -> dict[str, Any] | None:
    """A model from the last list read, without reaching the network."""
    with _lock:
        cached = _cache["models"] or []
    return next((entry for entry in cached if entry["id"] == model), None)


def clear_cache() -> None:
    with _lock:
        _cache.update({"at": 0.0, "models": None, "refreshing": False})
