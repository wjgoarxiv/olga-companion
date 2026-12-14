"""Several registrations per AI tool (plans/agent-link-risks.md row 2).

Copying a command again issues one more secret; the newest five stay valid together until
Remove, so a tool registered earlier keeps working.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from olga_companion import bridge_registry


@pytest.fixture(autouse=True)
def _isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "bridge-connections.json"
    monkeypatch.setattr(bridge_registry, "_path", lambda: path)
    return path


def test_two_copies_both_stay_connected() -> None:
    first = bridge_registry.issue("codex")
    second = bridge_registry.issue("codex")
    assert first != second
    assert bridge_registry.product_for(first) == "codex"
    assert bridge_registry.product_for(second) == "codex"
    assert bridge_registry.connected("codex") is True


def test_a_sixth_copy_drops_the_oldest() -> None:
    issued = [bridge_registry.issue("gemini") for _ in range(bridge_registry.MAX_SECRETS + 1)]
    assert bridge_registry.MAX_SECRETS == 5
    assert bridge_registry.product_for(issued[0]) is None
    assert all(bridge_registry.product_for(secret) == "gemini" for secret in issued[1:])


def test_remove_stops_every_copy() -> None:
    issued = [bridge_registry.issue("claude-code") for _ in range(3)]
    assert bridge_registry.revoke("claude-code") is True
    assert all(bridge_registry.product_for(secret) is None for secret in issued)
    assert bridge_registry.connected("claude-code") is False
    assert bridge_registry.revoke("claude-code") is False


def test_secrets_of_one_tool_never_match_another() -> None:
    codex = bridge_registry.issue("codex")
    bridge_registry.issue("grok")
    assert bridge_registry.product_for(codex) == "codex"
    bridge_registry.revoke("grok")
    assert bridge_registry.product_for(codex) == "codex"


def test_an_older_single_secret_record_still_connects_and_is_kept(_isolated: Path) -> None:
    legacy = "legacy-secret-from-0-1-37-0123456789abcdef"
    _isolated.write_text(json.dumps({"products": {"antigravity": {
        "secret_sha256": hashlib.sha256(legacy.encode()).hexdigest(), "session_id": "s-1"}}, "pending": {}}))
    assert bridge_registry.product_for(legacy) == "antigravity"
    assert bridge_registry.connected("antigravity") is True
    newer = bridge_registry.issue("antigravity")
    stored = json.loads(_isolated.read_text())["products"]["antigravity"]
    assert "secret_sha256" not in stored and len(stored["secret_sha256s"]) == 2
    assert stored["session_id"] == "s-1"
    assert bridge_registry.product_for(legacy) == "antigravity"
    assert bridge_registry.product_for(newer) == "antigravity"


def test_only_digests_are_stored(_isolated: Path) -> None:
    secret = bridge_registry.issue("opencode")
    assert secret not in _isolated.read_text()


@pytest.mark.parametrize("stored", [
    {"secret_sha256s": ["é"]},
    {"secret_sha256s": "not-a-list"},
    {"secret_sha256s": [3, None, "short"]},
    "not-an-entry",
])
def test_a_damaged_record_matches_nothing_and_breaks_no_other_tool(_isolated: Path, stored: object) -> None:
    good = bridge_registry.issue("codex")
    data = json.loads(_isolated.read_text())
    data["products"]["gemini"] = stored
    _isolated.write_text(json.dumps(data))
    assert bridge_registry.product_for(good) == "codex"
    assert bridge_registry.product_for("anything-else-entirely") is None
    assert bridge_registry.connected("gemini") is False
    assert bridge_registry.product_for(bridge_registry.issue("gemini")) == "gemini"


def test_a_record_with_both_keys_keeps_both_and_remove_clears_both(_isolated: Path) -> None:
    newer = bridge_registry.issue("antigravity")
    legacy = "legacy-written-by-0-1-37-after-a-downgrade"
    data = json.loads(_isolated.read_text())
    data["products"]["antigravity"]["secret_sha256"] = hashlib.sha256(legacy.encode()).hexdigest()
    _isolated.write_text(json.dumps(data))
    assert bridge_registry.product_for(legacy) == bridge_registry.product_for(newer) == "antigravity"
    assert bridge_registry.revoke("antigravity") is True
    stored = json.loads(_isolated.read_text())["products"]["antigravity"]
    assert "secret_sha256" not in stored and "secret_sha256s" not in stored


@pytest.mark.parametrize("bad", [None, "", "x" * 257, "not-a-secret-the-app-issued"])
def test_an_empty_forged_or_oversized_secret_matches_nothing(bad: str | None) -> None:
    bridge_registry.issue("codex")
    assert bridge_registry.product_for(bad) is None


def test_reading_the_secret_list_waits_for_a_write_in_progress(monkeypatch: pytest.MonkeyPatch) -> None:
    """On Windows a file another thread has open cannot be replaced, so readers hold the writers' lock."""
    secret = bridge_registry.issue("codex")
    entered: list[str] = []

    class Recording:
        def __enter__(self) -> None:
            entered.append("lock")

        def __exit__(self, *_: object) -> None:
            return None

    monkeypatch.setattr(bridge_registry, "_LOCK", Recording())
    assert bridge_registry.product_for(secret) == "codex"
    assert bridge_registry.connected("codex") is True
    bridge_registry.connection("codex")
    bridge_registry.is_bridge_session("nope")
    assert len(entered) == 4
