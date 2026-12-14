"""The signed-in Antigravity account's models, read from Cloud Code (owner request 2026-12-08).

Antigravity's own picker asks `v1internal:fetchAvailableModels` for the project; this reads the
same list so the app offers what the account serves now. Internal entries (no display name,
or marked internal) stay out. When the list cannot be read the caller keeps the built-in
ANTIGRAVITY_MODELS in constants.py.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
import urllib.request
from typing import Any

from .constants import HEADERS, PROD_ENDPOINT

logger = logging.getLogger(__name__)

# tests/conftest.py turns this off so no test reaches the network by accident.
LIVE = True
TTL_SECONDS = 600.0
TIMEOUT_SECONDS = 10.0

_lock = threading.Lock()
_cache: dict[str, Any] = {"at": 0.0, "models": None, "refreshing": False}


def _open(request: urllib.request.Request, timeout: float) -> bytes:
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed https URL
        return response.read()


def _access() -> tuple[str, str] | None:
    """A valid access token and the project id, refreshed the way chat refreshes it, or None
    when Antigravity is not signed in."""
    from .token import TokenManager, load_tokens

    tokens = load_tokens()
    if tokens is None:
        return None
    got: list[Any] = []

    def refresh() -> None:
        # Its own thread and loop: the chat route asks from inside a running event loop.
        try:
            got.append(asyncio.run(TokenManager(tokens=tokens).get_valid_tokens()))
        except Exception:  # noqa: BLE001  # noqa: BROAD_EXCEPT_OK - an expired sign-in reads as "no live list"
            return

    worker = threading.Thread(target=refresh, name="antigravity-model-token", daemon=True)
    worker.start()
    worker.join(TIMEOUT_SECONDS)
    if not got:
        return None
    return got[0].access_token, got[0].project_id


def _request() -> Any | None:
    access = _access()
    if access is None:
        return None
    token, project = access
    headers = {**HEADERS, "Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    request = urllib.request.Request(
        f"{PROD_ENDPOINT}/v1internal:fetchAvailableModels",
        data=json.dumps({"project": project}).encode(),
        headers=headers,
        method="POST",
    )
    try:
        return json.loads(_open(request, TIMEOUT_SECONDS))
    except Exception as exc:  # noqa: BLE001  # noqa: BROAD_EXCEPT_OK - the built-in list stays
        logger.warning("Antigravity model list could not be read: %s", type(exc).__name__)
        return None


def parse(data: Any) -> list[dict[str, str]]:
    models = data.get("models") if isinstance(data, dict) else None
    if not isinstance(models, dict):
        return []
    out: list[dict[str, str]] = []
    for model_id, meta in models.items():
        if not isinstance(model_id, str) or not model_id or not isinstance(meta, dict):
            continue
        label = meta.get("displayName")
        if not isinstance(label, str) or not label.strip() or meta.get("isInternal") is True:
            continue
        out.append({"id": model_id, "label": label.strip()})
    return out


def _fetch() -> list[dict[str, str]] | None:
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
    threading.Thread(target=_warm, name="antigravity-model-list", daemon=True).start()


def list_models(*, cache_only: bool = False) -> list[dict[str, str]]:
    """The live list, or [] while it is unknown; `cache_only` never waits for the network."""
    with _lock:
        cached = _cache["models"]
        fresh = cached is not None and time.time() - float(_cache["at"]) < TTL_SECONDS
    if fresh or not LIVE:
        return list(cached or [])
    if cache_only:
        _refresh_in_background()
        return list(cached or [])
    return list(_fetch() or cached or [])


def clear_cache() -> None:
    with _lock:
        _cache.update({"at": 0.0, "models": None, "refreshing": False})
