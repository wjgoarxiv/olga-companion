"""Owner request 2026-12-08: once a provider is connected, its model picker lists that provider's
current models, read live from the provider, instead of a list fixed in the app.

Codex and Antigravity fall back to the built-in list when the live one cannot be read. Copilot
shows every model the account's own picker offers (owner decision 2026-12-08, replacing the
fixed four). Claude Code keeps its aliases, which always point at the newest model.
Every test here fakes the network; tests/conftest.py turns live reads off for all other tests.
"""
from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from olga_companion.llm import catalog, codex_live_models, codex_oauth, copilot_auth, factory
from olga_companion.llm.antigravity import constants as ag_constants
from olga_companion.llm.antigravity import live_models as ag_live

LEVELS = [{"effort": e, "description": e} for e in ("low", "medium", "high", "xhigh", "max")]
CODEX_LIVE = {"models": [
    {"slug": "gpt-reserve", "display_name": "GPT-Reserve", "visibility": "hide", "priority": 1,
     "supported_in_api": True, "default_reasoning_level": "medium", "supported_reasoning_levels": LEVELS},
    {"slug": "gpt-5.6-luna", "display_name": "GPT-5.6-Luna", "visibility": "list", "priority": 4,
     "supported_in_api": True, "default_reasoning_level": "medium", "supported_reasoning_levels": LEVELS},
    {"slug": "gpt-7-nova", "display_name": "GPT-7-Nova", "visibility": "list", "priority": 2,
     "supported_in_api": True, "default_reasoning_level": "high",
     "supported_reasoning_levels": [{"effort": "low"}, {"effort": "medium"}, {"effort": "high"}, {"effort": "ultra"}]},
    {"slug": "gpt-6-luna", "display_name": "GPT-6-Luna", "visibility": "list", "priority": 3,
     "supported_in_api": False, "supported_reasoning_levels": LEVELS},
    "not-a-model",
    {"slug": 5, "visibility": "list"},
]}


def _codex_live(monkeypatch: pytest.MonkeyPatch, response: Any) -> list[Any]:
    """Serve `response` as the Codex /models body; returns the requests sent."""
    sent: list[Any] = []
    monkeypatch.setattr(codex_live_models, "LIVE", True)
    monkeypatch.setattr(codex_oauth, "get_fresh_credentials", lambda: SimpleNamespace(access_token="tok", account_id="acct"))

    def opener(request: Any, timeout: float) -> bytes:
        sent.append(request)
        if isinstance(response, Exception):
            raise response
        return json.dumps(response).encode()

    monkeypatch.setattr(codex_live_models, "_open", opener)
    codex_live_models.clear_cache()
    return sent


def test_codex_lists_the_accounts_visible_models_in_its_own_order(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = _codex_live(monkeypatch, CODEX_LIVE)
    models = catalog.available_models("openai")
    assert [m["id"] for m in models] == ["gpt-7-nova", "gpt-5.6-luna"], "hidden and non-API models stay out"
    nova = models[0]
    assert nova["label"] == "GPT-7-Nova"
    assert nova["reasoning_efforts"] == ["high", "medium", "low"], "an effort the app cannot send is dropped"
    assert nova["default_effort"] == "high"
    request = sent[0]
    assert request.full_url.startswith("https://chatgpt.com/backend-api/codex/models?client_version=")
    assert request.get_header("Authorization") == "Bearer tok"
    assert request.get_header("Chatgpt-account-id") == "acct"


def test_a_model_only_the_live_list_knows_can_be_chosen_and_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    _codex_live(monkeypatch, CODEX_LIVE)
    assert catalog.default_model("openai") == "gpt-7-nova"
    assert factory.resolve_llm_selection(
        {"x-llm-provider": "openai", "x-llm-model": "gpt-7-nova", "x-llm-variant": "medium"}, {}
    ) == ("openai", "gpt-7-nova", "medium")
    assert codex_oauth.supported_variants("gpt-7-nova") == ("high", "medium", "low")
    assert codex_oauth.default_variant("gpt-7-nova") == "high"
    assert codex_oauth.resolve_variant("gpt-7-nova", "high")["reasoning.effort"] == "high"
    with pytest.raises(codex_oauth.CodexAuthError):
        codex_oauth.resolve_variant("gpt-7-nova", "max")
    # A model the account no longer lists falls back to the account's first model.
    assert factory.resolve_llm_selection(
        {}, {"active_llm_provider": "openai", "provider_models": {"openai": "gpt-6.1-sol"}}
    )[1] == "gpt-7-nova"


@pytest.mark.parametrize("response", [OSError("offline"), {"models": "x"}, {"models": []}, ["x"], {"models": [{"slug": "a", "visibility": "hide"}]}])
def test_codex_keeps_the_built_in_list_when_the_live_one_cannot_be_used(monkeypatch: pytest.MonkeyPatch, response: Any) -> None:
    _codex_live(monkeypatch, response)
    assert [m["id"] for m in catalog.available_models("openai")] == list(codex_oauth.SUPPORTED_MODELS)
    assert catalog.default_model("openai") == codex_oauth.DEFAULT_MODEL


def test_codex_sends_nothing_when_not_signed_in(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = _codex_live(monkeypatch, CODEX_LIVE)

    def signed_out() -> Any:
        raise codex_oauth.CodexAuthError("sign in", relogin_required=True)

    monkeypatch.setattr(codex_oauth, "get_fresh_credentials", signed_out)
    assert [m["id"] for m in catalog.available_models("openai")] == list(codex_oauth.SUPPORTED_MODELS)
    assert sent == []


def test_a_status_poll_never_waits_for_the_network(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = _codex_live(monkeypatch, CODEX_LIVE)
    started: list[bool] = []
    monkeypatch.setattr(codex_live_models, "_refresh_in_background", lambda: started.append(True))
    assert [m["id"] for m in catalog.available_models("openai", cache_only=True)] == list(codex_oauth.SUPPORTED_MODELS)
    assert sent == [] and started == [True]


AG_LIVE = {"models": {
    "gemini-3.5-pro": {"displayName": "Gemini 3.5 Pro", "quotaInfo": {"remainingFraction": 1}},
    "claude-opus-5-5": {"displayName": "Claude Opus 5.5"},
    "chat_20706": {},
    "tab_flash_lite": {"displayName": "Tab", "isInternal": True},
    "bad": "x",
}}


def _ag_live(monkeypatch: pytest.MonkeyPatch, response: Any) -> list[Any]:
    sent: list[Any] = []
    monkeypatch.setattr(ag_live, "LIVE", True)
    monkeypatch.setattr(ag_live, "_access", lambda: ("tok", "proj-1"))

    def opener(request: Any, timeout: float) -> bytes:
        sent.append(request)
        if isinstance(response, Exception):
            raise response
        return json.dumps(response).encode()

    monkeypatch.setattr(ag_live, "_open", opener)
    ag_live.clear_cache()
    return sent


def test_antigravity_lists_the_models_its_account_serves(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = _ag_live(monkeypatch, AG_LIVE)
    models = catalog.available_models("antigravity")
    assert [(m["id"], m["label"]) for m in models] == [("gemini-3.5-pro", "Gemini 3.5 Pro"), ("claude-opus-5-5", "Claude Opus 5.5")]
    assert catalog.default_model("antigravity") == "gemini-3.5-pro", "the old default is not served, so the first one is"
    request = sent[0]
    assert request.full_url == f"{ag_constants.PROD_ENDPOINT}/v1internal:fetchAvailableModels"
    assert json.loads(request.data) == {"project": "proj-1"}
    assert request.get_header("Authorization") == "Bearer tok"


@pytest.mark.parametrize("response", [OSError("offline"), {"models": []}, {"models": "x"}, ["x"]])
def test_antigravity_keeps_the_built_in_list_when_the_live_one_cannot_be_used(monkeypatch: pytest.MonkeyPatch, response: Any) -> None:
    _ag_live(monkeypatch, response)
    assert [m["id"] for m in catalog.available_models("antigravity")] == list(ag_constants.ANTIGRAVITY_MODELS)
    assert catalog.default_model("antigravity") == ag_constants.DEFAULT_LLM_MODEL


def test_antigravity_sends_nothing_when_not_signed_in(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = _ag_live(monkeypatch, AG_LIVE)
    monkeypatch.setattr(ag_live, "_access", lambda: None)
    assert [m["id"] for m in catalog.available_models("antigravity")] == list(ag_constants.ANTIGRAVITY_MODELS)
    assert sent == []


def test_copilot_shows_every_model_its_own_picker_offers(monkeypatch: pytest.MonkeyPatch) -> None:
    served = [
        {"id": "claude-opus-5.5", "label": "Claude Opus 5.5", "picker": True},
        {"id": "gpt-5.4-mini", "label": "GPT-5.4 mini", "picker": True},
        {"id": "gpt-4o-2024-11-20", "label": "GPT-4o", "picker": False},
    ]
    monkeypatch.setattr(copilot_auth, "list_chat_models", lambda **_: served)
    models = catalog.available_models("copilot")
    assert [(m["id"], m["label"]) for m in models] == [("claude-opus-5.5", "Claude Opus 5.5"), ("gpt-5.4-mini", "GPT-5.4 mini")]
    assert catalog.default_model("copilot") == "gpt-5.4-mini", "the earlier default stays while it is served"
    monkeypatch.setattr(copilot_auth, "list_chat_models", lambda **_: served[:1])
    assert catalog.default_model("copilot") == "claude-opus-5.5"


def test_copilot_without_picker_flags_shows_every_chat_model(monkeypatch: pytest.MonkeyPatch) -> None:
    served = [{"id": "a", "label": "A", "picker": False}, {"id": "b", "label": "B", "picker": False}]
    monkeypatch.setattr(copilot_auth, "list_chat_models", lambda **_: served)
    assert [m["id"] for m in catalog.available_models("copilot")] == ["a", "b"]


def test_the_provider_list_can_wait_for_fresh_lists(monkeypatch: pytest.MonkeyPatch) -> None:
    from olga_companion.sidecar import app

    calls: list[tuple[str, bool]] = []
    real = catalog.available_models

    def spy(provider: str, *, cache_only: bool = False) -> list[Any]:
        calls.append((provider, cache_only))
        return real(provider, cache_only=True)

    monkeypatch.setattr(catalog, "available_models", spy)
    monkeypatch.setattr(catalog, "is_connected", lambda provider: provider == "openai")
    from olga_companion.agent import session_token

    client = TestClient(app, base_url="http://127.0.0.1:8865", client=("127.0.0.1", 50000))
    headers = {"X-Session-Token": session_token.boot_token()}
    assert client.get("/api/providers", headers=headers).status_code == 200
    assert all(cache_only for _, cache_only in calls), "the plain poll never waits"
    calls.clear()
    assert client.get("/api/providers?fresh=1", headers=headers).status_code == 200
    assert ("openai", False) in calls, "a connected provider is read fresh"
    assert ("antigravity", True) in calls, "a provider that is not connected is not"
