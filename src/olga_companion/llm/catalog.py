"""Per-provider model catalog for the companion's "AI 공급자 연결" panel.

Single honest source of which models each AI provider actually offers, so the
Settings UI can show a model picker per provider and the dispatch layer
(src/llm_client_factory.py) can validate a selection before routing a request.

Design rules (owner request 2026-12-08: a connected provider lists its current models):
- OpenAI/Codex: the signed-in account's own picker list (`codex_live_models`), with each
  model's reasoning efforts; the built-in `codex_oauth.SUPPORTED_MODELS` when it cannot be read.
- Antigravity: the account's served list (`antigravity/live_models`); the built-in
  `antigravity/constants.py` list when it cannot be read.
- Copilot: every model Copilot's own picker offers the account (`copilot_auth`), live.
- xAI and API keys read their lists live too; Claude Code keeps its aliases, which always
  point at the newest model.
- Hot status polls pass `cache_only=True` and never wait for the network.
"""
from __future__ import annotations

from typing import Any, NotRequired, TypedDict


class ModelCatalogEntry(TypedDict):
    """Operator-facing model metadata advertised by the sidecar."""

    id: str
    label: str
    tier: str
    reasoning_efforts: NotRequired[list[str]]
    default_effort: NotRequired[str]

# Friendly labels and tier hints for the current OpenAI/Codex catalog. Keyed by
# model id so the label stays correct if the allowlist changes.
_OPENAI_LABELS: dict[str, str] = {
    "gpt-6.1-sol": "GPT-6.1 Sol",
    "gpt-6-astra": "GPT-6 Astra",
    "gpt-6-sol": "GPT-6 Sol",
    "gpt-6-luna": "GPT-6 Luna",
    "gpt-5.6-sol": "GPT-5.6 Sol",
    "gpt-5.6-terra": "GPT-5.6 Terra",
    "gpt-5.6-luna": "GPT-5.6 Luna",
}
_OPENAI_TIERS: dict[str, str] = {
    "gpt-6.1-sol": "balanced",
    "gpt-6-astra": "flagship",
    "gpt-6-sol": "balanced",
    "gpt-6-luna": "efficient",
    "gpt-5.6-sol": "flagship",
    "gpt-5.6-terra": "balanced",
    "gpt-5.6-luna": "efficient",
}


def _openai_models(*, cache_only: bool = False) -> list[ModelCatalogEntry]:
    from . import codex_live_models
    from .codex_oauth import SUPPORTED_MODELS, default_variant, supported_variants

    # A rejected model stays out of the picker (same rule as copilot): offering
    # it again would only produce another 400 and another silent fallback.
    try:
        from . import provider_runtime_status

        unsupported = provider_runtime_status.unsupported_models("openai")
    except Exception:  # noqa: BLE001  # noqa: BROAD_EXCEPT_OK — catalog is fail-soft
        unsupported = set()

    live = codex_live_models.list_models(cache_only=cache_only)
    if live:
        return [
            {
                "id": entry["id"],
                "label": entry["label"],
                "tier": _OPENAI_TIERS.get(entry["id"], "standard"),
                "reasoning_efforts": list(entry["efforts"]),
                "default_effort": entry["default_effort"],
            }
            for entry in live
            if entry["id"] not in unsupported
        ]

    out: list[ModelCatalogEntry] = []
    for mid in SUPPORTED_MODELS:
        if mid in unsupported:
            continue
        out.append(
            {
                "id": mid,
                "label": _OPENAI_LABELS.get(mid, mid),
                "tier": _OPENAI_TIERS.get(mid, "standard"),
                "reasoning_efforts": list(supported_variants(mid)),
                "default_effort": default_variant(mid),
            }
        )
    return out


def _catalog_models(models_dict: dict[str, Any]) -> list[ModelCatalogEntry]:
    """Project a antigravity/constants models_dict into the panel shape."""
    out: list[ModelCatalogEntry] = []
    for mid, meta in models_dict.items():
        label = mid
        if isinstance(meta, dict):
            label = str(meta.get("display_name") or meta.get("name") or mid)
        out.append({"id": mid, "label": label, "tier": "standard"})
    return out


# Owner decision 2026-12-08 replaces the fixed four-model Copilot list of 2026-06-07: the picker
# offers every model Copilot's own picker offers the account. GPT-5.4 mini stays the default
# while the account serves it. A model the chat surface rejects at runtime still drops out
# (provider_runtime_status), so it is not offered twice.
_COPILOT_DEFAULT = "gpt-5.4-mini"


# Claude Code's own model aliases; "default" leaves the choice to the user's Claude Code.
_CLAUDE_CLI_MODELS: tuple[tuple[str, str], ...] = (
    ("default", "Claude Code default"),
    ("sonnet", "Sonnet"),
    ("opus", "Opus"),
    ("haiku", "Haiku"),
)


def _copilot_models(*, cache_only: bool = False) -> list[ModelCatalogEntry]:
    from .copilot_auth import list_chat_models

    # ④ — the /models list includes models the /chat/completions surface rejects at runtime
    # (e.g. gemini-3.5-flash → 400 model_not_supported). Once learned, stop offering them so the
    # operator can't pick a model that will only fall back.
    try:
        from . import provider_runtime_status
        unsupported = provider_runtime_status.unsupported_models("copilot")
    except Exception:  # noqa: BLE001  # noqa: BROAD_EXCEPT_OK — optional lookup is fail-soft
        unsupported = set()

    served = [m for m in list_chat_models(cache_only=cache_only) if isinstance(m, dict) and m.get("id")]
    # Copilot's own picker flag; an answer without any flag means every chat model is offered.
    shown = [m for m in served if m.get("picker")] or served
    out: list[ModelCatalogEntry] = []
    seen: set[str] = set()
    for m in shown:
        mid = str(m["id"])
        if mid in unsupported or mid in seen:
            continue
        seen.add(mid)
        out.append({"id": mid, "label": str(m.get("label") or mid), "tier": "picker"})
    return out


def _antigravity_models(*, cache_only: bool = False) -> list[ModelCatalogEntry]:
    from .antigravity import live_models

    live = live_models.list_models(cache_only=cache_only)
    if live:
        return [{"id": m["id"], "label": m["label"], "tier": "standard"} for m in live]
    from .antigravity.constants import AUTH_PROVIDERS

    info = AUTH_PROVIDERS.get("antigravity", {})
    models_dict = info.get("models_dict") if isinstance(info, dict) else None
    return _catalog_models(models_dict) if isinstance(models_dict, dict) else []


def _xai_models(*, cache_only: bool = False) -> list[ModelCatalogEntry]:
    # Live text-output list from api.x.ai/v1/language-models; ids are never hardcoded.
    from .xai_oauth import list_chat_models

    return list_chat_models(cache_only=cache_only)  # type: ignore[return-value]


def available_models(provider_id: str, *, cache_only: bool = False) -> list[ModelCatalogEntry]:
    """Return the list of {id, label, tier} a provider offers (possibly empty).

    `cache_only=True` makes the copilot catalog non-blocking (serve cached/stale, refresh in the
    background) — use it on hot status-poll paths. Never raises."""
    try:
        if provider_id == "openai":
            return _openai_models(cache_only=cache_only)
        if provider_id == "copilot":
            return _copilot_models(cache_only=cache_only)
        if provider_id == "xai":
            return _xai_models(cache_only=cache_only)
        if provider_id == "antigravity":
            return _antigravity_models(cache_only=cache_only)
        if provider_id == "apikey":
            from .api_key_connections import catalog_entries

            return catalog_entries()
        if provider_id == "claude_cli":
            return [{"id": mid, "label": label, "tier": "picker"} for mid, label in _CLAUDE_CLI_MODELS]
        return []
    except Exception:  # noqa: BLE001  # noqa: BROAD_EXCEPT_OK — catalog status is fail-soft
        return []


def default_model(provider_id: str, *, cache_only: bool = False) -> str | None:
    """The provider's default model id, or None when it has no catalog."""
    try:
        if provider_id == "openai":
            from .codex_oauth import DEFAULT_MODEL

            # The account's first model (its own priority order), else the built-in default.
            models = _openai_models(cache_only=cache_only)
            return models[0]["id"] if models else DEFAULT_MODEL
        if provider_id == "copilot":
            ids = [m["id"] for m in _copilot_models(cache_only=cache_only)]
            if not ids:
                return None
            return _COPILOT_DEFAULT if _COPILOT_DEFAULT in ids else ids[0]
        if provider_id == "xai":
            models = _xai_models(cache_only=cache_only)
            return models[0]["id"] if models else None
        if provider_id == "antigravity":
            from .antigravity import constants as c

            ids = [m["id"] for m in _antigravity_models(cache_only=cache_only)]
            preferred = getattr(c, "DEFAULT_LLM_MODEL", None)
            if preferred in ids or not ids:
                return preferred
            return ids[0]
        if provider_id == "claude_cli":
            return _CLAUDE_CLI_MODELS[0][0]
        return None
    except Exception:  # noqa: BLE001  # noqa: BROAD_EXCEPT_OK — default is a fail-soft UI hint
        return None


def is_valid_model(provider_id: str, model: str) -> bool:
    """True only when `model` is in the provider's catalog (honest gate)."""
    if not isinstance(model, str) or not model.strip():
        return False
    return any(m["id"] == model for m in available_models(provider_id))


def model_label(provider_id: str, model_id: str) -> str:
    """Display label for a model id, falling back to the id itself."""
    if provider_id in ("openai", "copilot", "antigravity"):
        listed = next((m["label"] for m in available_models(provider_id, cache_only=True) if m["id"] == model_id), None)
        if listed:
            return listed
    if provider_id == "openai":
        return _OPENAI_LABELS.get(model_id, model_id)
    if provider_id == "claude_cli":
        return dict(_CLAUDE_CLI_MODELS).get(model_id, model_id)
    return model_id


# Providers with a real backend + catalog branch above. Their catalog may be
# momentarily empty (copilot reads its model list live), but the provider itself
# is still serviceable — so selection logic must NOT treat an empty catalog as
# "unknown provider" and silently re-route to the default.
_KNOWN_PROVIDERS = frozenset({"openai", "copilot", "antigravity", "xai", "apikey", "claude_cli"})

# Backend order for the Settings panel and the no-saved-selection default.
# anthropic / openrouter have no backend and are never listed. GitHub Copilot was dropped
# (owner, 2026-12-08); its client stays only so an approval left by an older Copilot chat resumes.
PROVIDER_ORDER: tuple[str, ...] = ("openai", "antigravity", "xai", "apikey", "claude_cli")


def provider_login(provider_id: str) -> str:
    """How the operator connects this provider: device flow, key panel, or outside."""
    if provider_id == "xai":
        return "xai_device"
    if provider_id == "apikey":
        return "apikey"
    if provider_id == "claude_cli":
        return "local_cli"
    return "external"


def is_connected(provider_id: str) -> bool:
    """True when the provider can answer right now, checked locally only.

    Reads credential files / local login state — never the network, never
    token values. Any failure (missing files, malformed state) is False."""
    try:
        if provider_id == "openai":
            from . import codex_oauth

            return codex_oauth.load_credentials() is not None
        if provider_id == "copilot":
            from . import copilot_auth

            return copilot_auth.load_tokens() is not None
        if provider_id == "antigravity":
            from .antigravity import token as ag_token

            return ag_token.load_tokens() is not None
        if provider_id == "xai":
            from . import xai_oauth

            return xai_oauth.login_status().get("state") == "connected"
        if provider_id == "apikey":
            from . import api_key_connections as keys

            return bool(keys.catalog_entries())
        if provider_id == "claude_cli":
            # Local only: an executable was found, and no sign-in failure is on record.
            # Sign-in itself is learned from Check or the first turn, never from files.
            from . import claude_cli_discovery, provider_runtime_status

            found = claude_cli_discovery.peek()
            return found is not None and found.code == "ok" and not provider_runtime_status.failed("claude_cli")
    except Exception:  # noqa: BLE001  # noqa: BROAD_EXCEPT_OK — status is fail-soft
        return False
    return False


def is_known_provider(provider_id: str) -> bool:
    """True for a wired provider (has a backend), independent of whether its
    catalog is currently populated. Used to avoid degrading a chosen, connected
    provider to the default when its live catalog is transiently empty."""
    return provider_id in _KNOWN_PROVIDERS
