"""0.1.20 row 15: Settings connects outside AI tools by writing only the app's own entry.

Every test runs on a temporary home folder; the owner's real config files are never read.
"""
from __future__ import annotations

import hashlib
import json
import tomllib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from olga_companion import ai_tool_connect, bridge_registry
from olga_companion.agent import session_token
from olga_companion.sidecar import app

CODEX_BEFORE = '''# my settings
model = "gpt-5"

[mcp_servers.context7]
command = "npx"
args = ["-y", "@upstash/context7-mcp"]
'''
GEMINI_BEFORE = '{\n  "theme": "Dark",\n  "mcpServers": {\n    "other": { "command": "node", "args": ["x.js"] }\n  }\n}\n'


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    fake = tmp_path / "home"
    fake.mkdir()
    monkeypatch.setattr(ai_tool_connect, "_home", lambda: fake)
    monkeypatch.delenv("CODEX_HOME", raising=False)
    monkeypatch.delenv("APPDATA", raising=False)
    monkeypatch.setattr(bridge_registry, "_path", lambda: tmp_path / "bridge-connections.json")
    monkeypatch.setattr(ai_tool_connect, "bridge_command", lambda: ("C:\\Program Files\\OLGA Companion\\olga-companion-sidecar.exe", ["--mcp"]))
    return fake


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


def test_codex_connect_adds_only_our_table_and_remove_restores_the_file(home: Path) -> None:
    config = _write(home / ".codex" / "config.toml", CODEX_BEFORE)
    result = ai_tool_connect.connect("codex")
    assert result["state"] == "connected" and Path(result["backup"]).read_bytes() == CODEX_BEFORE.encode()
    text = config.read_text(encoding="utf-8")
    assert text.startswith(CODEX_BEFORE), "other entries are byte-identical"
    parsed = tomllib.loads(text)
    entry = parsed["mcp_servers"]["olga-companion"]
    assert entry["command"].endswith("olga-companion-sidecar.exe") and entry["args"] == ["--mcp"]
    assert bridge_registry.product_for(entry["env"]["OLGA_BRIDGE_SECRET"]) == "codex"
    assert parsed["mcp_servers"]["context7"] == tomllib.loads(CODEX_BEFORE)["mcp_servers"]["context7"]

    removed = ai_tool_connect.remove("codex")
    assert removed["state"] == "removed"
    assert config.read_bytes() == CODEX_BEFORE.encode()
    assert bridge_registry.product_for(entry["env"]["OLGA_BRIDGE_SECRET"]) is None


def test_codex_connect_twice_keeps_one_entry_and_both_secrets_work(home: Path) -> None:
    config = _write(home / ".codex" / "config.toml", CODEX_BEFORE)
    ai_tool_connect.connect("codex")
    first = tomllib.loads(config.read_text(encoding="utf-8"))["mcp_servers"]["olga-companion"]["env"]["OLGA_BRIDGE_SECRET"]
    ai_tool_connect.connect("codex")
    text = config.read_text(encoding="utf-8")
    assert text.count("[mcp_servers.olga-companion]") == 1
    second = tomllib.loads(text)["mcp_servers"]["olga-companion"]["env"]["OLGA_BRIDGE_SECRET"]
    assert first != second
    assert bridge_registry.product_for(first) == bridge_registry.product_for(second) == "codex"


def test_codex_home_without_a_config_file_gets_a_new_one(home: Path) -> None:
    result = ai_tool_connect.connect("codex")
    config = home / ".codex" / "config.toml"
    assert result["backup"] is None and "olga-companion" in tomllib.loads(config.read_text(encoding="utf-8"))["mcp_servers"]
    ai_tool_connect.remove("codex")
    assert not config.exists(), "a file Connect created is removed again, not left empty"


def test_codex_home_env_is_respected(home: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codexhome"))
    ai_tool_connect.connect("codex")
    assert (tmp_path / "codexhome" / "config.toml").is_file()
    assert not (home / ".codex").exists()


@pytest.mark.parametrize(
    ("product", "relative", "broken"),
    [("codex", ".codex/config.toml", "model = [unclosed\n"), ("gemini", ".gemini/settings.json", "{ not json")],
)
def test_a_file_that_does_not_parse_is_refused_and_left_alone(home: Path, product: str, relative: str, broken: str) -> None:
    path = _write(home / relative, broken)
    with pytest.raises(ai_tool_connect.ConnectError, match="could not be read"):
        ai_tool_connect.connect(product)
    assert path.read_text(encoding="utf-8") == broken
    assert not bridge_registry.connected(product)
    assert not list(path.parent.glob("*backup*"))


def test_an_entry_with_our_name_that_we_did_not_write_is_refused(home: Path) -> None:
    text = CODEX_BEFORE + '\n[mcp_servers.olga-companion]\ncommand = "something-else"\n'
    path = _write(home / ".codex" / "config.toml", text)
    with pytest.raises(ai_tool_connect.ConnectError, match="already has"):
        ai_tool_connect.connect("codex")
    assert path.read_text(encoding="utf-8") == text


def test_gemini_connect_keeps_other_entries_and_remove_restores_the_file(home: Path) -> None:
    path = _write(home / ".gemini" / "settings.json", GEMINI_BEFORE)
    result = ai_tool_connect.connect("gemini")
    assert Path(result["backup"]).read_bytes() == GEMINI_BEFORE.encode()
    data = json.loads(path.read_text(encoding="utf-8"))
    before = json.loads(GEMINI_BEFORE)
    assert data["theme"] == before["theme"] and data["mcpServers"]["other"] == before["mcpServers"]["other"]
    entry = data["mcpServers"]["olga-companion"]
    assert entry["args"] == ["--mcp"] and bridge_registry.product_for(entry["env"]["OLGA_BRIDGE_SECRET"]) == "gemini"
    ai_tool_connect.remove("gemini")
    assert path.read_bytes() == GEMINI_BEFORE.encode()


def test_gemini_remove_after_the_user_edited_the_file_removes_only_our_entry(home: Path) -> None:
    path = _write(home / ".gemini" / "settings.json", GEMINI_BEFORE)
    ai_tool_connect.connect("gemini")
    data = json.loads(path.read_text(encoding="utf-8"))
    data["theme"] = "Light"
    path.write_text(json.dumps(data), encoding="utf-8")
    ai_tool_connect.remove("gemini")
    after = json.loads(path.read_text(encoding="utf-8"))
    assert after["theme"] == "Light" and "olga-companion" not in after["mcpServers"] and "other" in after["mcpServers"]


def test_claude_code_only_gets_commands_to_paste(home: Path) -> None:
    result = ai_tool_connect.connect("claude-code")
    assert result["state"] == "command"
    command = result["command"]
    assert command.startswith("claude mcp add --scope user --env OLGA_BRIDGE_SECRET=")
    assert command.endswith('--transport stdio olga-companion -- "C:\\Program Files\\OLGA Companion\\olga-companion-sidecar.exe" "--mcp"')
    assert "'" not in command, "single quotes do not survive cmd"
    secret = command.split("OLGA_BRIDGE_SECRET=", 1)[1].split(" ", 1)[0]
    assert bridge_registry.product_for(secret) == "claude-code"
    assert not (home / ".claude.json").exists() and not (home / ".claude").exists()
    removed = ai_tool_connect.remove("claude-code")
    assert removed["command"] == "claude mcp remove --scope user olga-companion"
    assert not bridge_registry.connected("claude-code")


def test_status_lists_each_tool_and_the_route_needs_the_session_token(home: Path) -> None:
    client = TestClient(app, base_url="http://127.0.0.1:8865", client=("127.0.0.1", 50000))
    assert client.get("/api/ai-tools").status_code == 401
    headers = {"X-Session-Token": session_token.boot_token()}
    listed = client.get("/api/ai-tools", headers=headers).json()["tools"]
    assert [tool["product"] for tool in listed] == [
        "claude-code", "codex", "gemini", "antigravity", "antigravity-cli", "grok", "opencode"
    ], "Cursor and Claude Desktop are not listed (owner decisions 2026-12-08); the WSL row needs WSL"
    assert {tool["mode"] for tool in listed} == {"command", "file"}
    connected = client.post("/api/ai-tools/codex/connect", headers=headers).json()
    assert connected["state"] == "connected"
    assert next(tool for tool in client.get("/api/ai-tools", headers=headers).json()["tools"] if tool["product"] == "codex")["connected"] is True
    assert client.post("/api/ai-tools/unknown/connect", headers=headers).status_code == 400


@pytest.mark.parametrize("product", ["codex", "gemini"])
def test_connect_twice_then_remove_restores_the_first_original(home: Path, product: str) -> None:
    relative, before = (".codex/config.toml", CODEX_BEFORE) if product == "codex" else (".gemini/settings.json", GEMINI_BEFORE)
    path = _write(home / relative, before)
    ai_tool_connect.connect(product)
    ai_tool_connect.connect(product)
    ai_tool_connect.remove(product)
    assert path.read_bytes() == before.encode()


def test_a_crlf_file_is_kept_byte_exact(home: Path) -> None:
    before = CODEX_BEFORE.replace("\n", "\r\n").encode()
    path = home / ".codex" / "config.toml"
    path.parent.mkdir(parents=True)
    path.write_bytes(before)
    ai_tool_connect.connect("codex")
    written = path.read_bytes()
    assert written.startswith(before) and b"\r\r\n" not in written
    tomllib.loads(written.decode())
    ai_tool_connect.remove("codex")
    assert path.read_bytes() == before


def test_a_symlinked_config_stays_a_symlink(home: Path, tmp_path: Path) -> None:
    real = _write(tmp_path / "dotfiles" / "config.toml", CODEX_BEFORE)
    link = home / ".codex" / "config.toml"
    link.parent.mkdir(parents=True)
    link.symlink_to(real)
    ai_tool_connect.connect("codex")
    assert link.is_symlink() and "olga-companion" in real.read_text(encoding="utf-8")
    ai_tool_connect.remove("codex")
    assert link.is_symlink() and real.read_bytes() == CODEX_BEFORE.encode()


def test_the_backup_keeps_the_original_permissions(home: Path) -> None:
    path = _write(home / ".codex" / "config.toml", CODEX_BEFORE)
    path.chmod(0o600)
    backup = Path(ai_tool_connect.connect("codex")["backup"])
    assert backup.stat().st_mode & 0o777 == 0o600
    assert path.stat().st_mode & 0o777 == 0o600


def test_the_registry_keeps_no_copy_of_the_users_file(home: Path) -> None:
    _write(home / ".codex" / "config.toml", CODEX_BEFORE)
    ai_tool_connect.connect("codex")
    assert "context7" not in bridge_registry._path().read_text(encoding="utf-8")


# ---- Agent Link port (plans/agent-link-port.md row 1): every listed tool, a copyable line or entry.
EXE = "C:\\Program Files\\OLGA Companion\\olga-companion-sidecar.exe"
# Each form was run against the real CLI's `mcp add` in a temporary home on 2026-12-07.
LINES = {
    "claude-code": 'claude mcp add --scope user --env OLGA_BRIDGE_SECRET={s} --transport stdio olga-companion -- "{e}" "--mcp"',
    "codex": 'codex mcp add olga-companion --env OLGA_BRIDGE_SECRET={s} -- "{e}" "--mcp"',
    "gemini": 'gemini mcp add --scope user -e OLGA_BRIDGE_SECRET={s} olga-companion "{e}" "--mcp"',
    "grok": 'grok mcp add --scope user --env OLGA_BRIDGE_SECRET={s} olga-companion -- "{e}" "--mcp"',
    "opencode": 'opencode mcp add --global --env OLGA_BRIDGE_SECRET={s} olga-companion -- "{e}" "--mcp"',
}


@pytest.mark.parametrize("product", sorted(LINES))
def test_copy_gives_each_cli_its_own_mcp_add_line_with_a_fresh_secret(home: Path, product: str) -> None:
    result = ai_tool_connect.command(product)
    assert result["format"] == "line"
    secret = result["text"].split("OLGA_BRIDGE_SECRET=", 1)[1].split(" ", 1)[0]
    assert result["text"] == LINES[product].format(s=secret, e=EXE)
    assert bridge_registry.product_for(secret) == product
    assert not any(home.iterdir()), "copying writes no file"


@pytest.mark.parametrize("product", ["antigravity"])
def test_copy_gives_a_desktop_app_the_json_entry_to_paste(home: Path, product: str) -> None:
    result = ai_tool_connect.command(product)
    assert result["format"] == "entry"
    parsed = json.loads("{" + result["text"] + "}")
    entry = parsed["olga-companion"]
    assert entry["command"] == EXE and entry["args"] == ["--mcp"]
    assert bridge_registry.product_for(entry["env"]["OLGA_BRIDGE_SECRET"]) == product


def test_the_list_shows_a_masked_preview_and_never_a_secret(home: Path) -> None:
    rows = {row["product"]: row for row in ai_tool_connect.status()}
    assert rows["grok"]["kind"] == "cli" and rows["antigravity"]["kind"] == "app"
    assert rows["grok"]["preview"] == LINES["grok"].format(s=ai_tool_connect.MASK, e=EXE)
    assert ai_tool_connect.MASK in rows["antigravity"]["preview"]
    assert rows["antigravity"]["path"] == str(home / ".gemini" / "antigravity" / "mcp_config.json")
    assert {p for p, r in rows.items() if r["mode"] == "file"} == {"codex", "gemini", "antigravity", "antigravity-cli"}
    assert rows["opencode"]["writes_to"] == str(home / ".config" / "opencode" / "opencode.json")
    ai_tool_connect.command("grok")
    grok = next(row for row in ai_tool_connect.status() if row["product"] == "grok")
    assert ai_tool_connect.MASK in grok["preview"], "the list never shows the issued secret"


@pytest.mark.parametrize(("product", "relative"), [("antigravity", ".gemini/antigravity/mcp_config.json")])
def test_the_app_can_write_a_desktop_app_entry_and_remove_restores_it(home: Path, product: str, relative: str) -> None:
    path = _write(home / relative, GEMINI_BEFORE)
    ai_tool_connect.connect(product)
    entry = json.loads(path.read_text(encoding="utf-8"))["mcpServers"]["olga-companion"]
    assert bridge_registry.product_for(entry["env"]["OLGA_BRIDGE_SECRET"]) == product
    ai_tool_connect.remove(product)
    assert path.read_bytes() == GEMINI_BEFORE.encode()


def test_grok_and_opencode_get_a_line_and_remove_revokes(home: Path) -> None:
    connected = ai_tool_connect.connect("grok")
    assert connected["state"] == "command" and connected["command"].startswith("grok mcp add --scope user")
    removed = ai_tool_connect.remove("grok")
    assert removed["command"] == "grok mcp remove --scope user olga-companion"
    ai_tool_connect.command("opencode")
    removed = ai_tool_connect.remove("opencode")
    assert removed["state"] == "command" and removed["command"] is None, "OpenCode has no mcp remove"
    assert not bridge_registry.connected("opencode")


def test_the_copy_route_needs_the_session_token(home: Path) -> None:
    client = TestClient(app, base_url="http://127.0.0.1:8865", client=("127.0.0.1", 50000))
    assert client.post("/api/ai-tools/grok/command").status_code == 401
    headers = {"X-Session-Token": session_token.boot_token()}
    body = client.post("/api/ai-tools/grok/command", headers=headers).json()
    assert body["format"] == "line" and body["text"].startswith("grok mcp add")
    assert client.post("/api/ai-tools/nope/command", headers=headers).status_code == 400


def test_the_preview_shows_each_cli_its_own_success_output_and_each_app_its_menu(home: Path) -> None:
    rows = {row["product"]: row for row in ai_tool_connect.status()}
    line = EXE + " --mcp"
    assert rows["claude-code"]["guide"]["output"] == [
        f"Added stdio MCP server olga-companion with command: {line} to user config",
        f"File modified: {home / '.claude.json'}",
    ]
    assert rows["codex"]["guide"]["output"] == ["Added global MCP server 'olga-companion'."]
    assert rows["gemini"]["guide"]["output"] == ['MCP server "olga-companion" added to user settings. (stdio)']
    assert rows["grok"]["guide"]["output"] == [
        f"Added stdio MCP server 'olga-companion' with command: {line} to user config",
        "File modified: ~/.grok/config.toml",
    ]
    assert rows["opencode"]["guide"]["output"] == [f'MCP server "olga-companion" added to {home / ".config" / "opencode" / "opencode.json"}']
    assert rows["grok"]["guide"]["prompt"] == f"PS {home}>"
    assert rows["antigravity"]["guide"]["button"] == "View raw config"


def test_cursor_is_not_offered_and_its_old_registration_stops_working(home: Path) -> None:
    """Owner decision 2026-12-08: Cursor moved under Grok Build, so the list drops it. A secret
    an older version issued to Cursor can no longer be removed from the list, so it matches nothing."""
    assert "cursor" not in bridge_registry.PRODUCTS
    assert "cursor" not in {row["product"] for row in ai_tool_connect.status()}
    with pytest.raises(ai_tool_connect.ConnectError):
        ai_tool_connect.command("cursor")
    legacy = "an-older-cursor-secret"
    bridge_registry._path().write_text(json.dumps({"products": {"cursor": {
        "secret_sha256s": [hashlib.sha256(legacy.encode()).hexdigest()], "session_id": "s-cursor"}}}), encoding="utf-8")
    assert bridge_registry.product_for(legacy) is None
    assert bridge_registry.is_bridge_session("s-cursor") is False
    assert not (home / ".cursor").exists()


def test_antigravity_cli_writes_the_file_agy_reads_and_remove_restores_it(home: Path) -> None:
    """Owner report 2026-12-08: `agy` reads ~/.gemini/config/mcp_config.json, not the desktop app's
    ~/.gemini/antigravity/mcp_config.json, so the CLI has its own row. agy leaves an empty file."""
    path = _write(home / ".gemini" / "config" / "mcp_config.json", "")
    result = ai_tool_connect.connect("antigravity-cli")
    assert result["state"] == "connected" and result["path"] == str(path)
    entry = json.loads(path.read_text(encoding="utf-8"))["mcpServers"]["olga-companion"]
    assert entry["command"].endswith("olga-companion-sidecar.exe") and entry["args"] == ["--mcp"]
    assert bridge_registry.product_for(entry["env"]["OLGA_BRIDGE_SECRET"]) == "antigravity-cli"
    assert not (home / ".gemini" / "antigravity").exists(), "the desktop app's file is a separate row"
    ai_tool_connect.remove("antigravity-cli")
    assert path.read_bytes() == b""


def test_antigravity_cli_copy_line_is_agys_own_mcp_add(home: Path) -> None:
    rows = {row["product"]: row for row in ai_tool_connect.status()}
    row = rows["antigravity-cli"]
    assert row["label"] == "Antigravity CLI" and row["kind"] == "cli" and row["mode"] == "file"
    assert row["path"] == str(home / ".gemini" / "config" / "mcp_config.json")
    assert row["preview"] == f'agy mcp add --env OLGA_BRIDGE_SECRET={ai_tool_connect.MASK} olga-companion -- "{EXE}" "--mcp"'
    assert row["guide"]["output"] == ['Added MCP server "olga-companion" (stdio)'], "captured from agy 1.5.25"
    assert ai_tool_connect.remove("antigravity-cli")["path"] == row["path"]


def test_antigravity_cli_in_wsl_runs_the_windows_app_and_passes_the_secret_through(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The owner's agy runs inside WSL: its file is in the WSL home, the command is the Windows exe
    under /mnt/c, and WSLENV carries the secret across to the Windows process."""
    wsl_home = tmp_path / "wsl-home"
    monkeypatch.setattr(ai_tool_connect, "_wsl_home", lambda: wsl_home)
    rows = {row["product"]: row for row in ai_tool_connect.status()}
    assert rows["antigravity-cli-wsl"]["label"] == "Antigravity CLI (WSL)"
    assert rows["antigravity-cli-wsl"]["preview"] == (
        f"agy mcp add --env OLGA_BRIDGE_SECRET={ai_tool_connect.MASK} --env WSLENV=OLGA_BRIDGE_SECRET "
        'olga-companion -- "/mnt/c/Program Files/OLGA Companion/olga-companion-sidecar.exe" "--mcp"'
    )
    ai_tool_connect.connect("antigravity-cli-wsl")
    path = wsl_home / ".gemini" / "config" / "mcp_config.json"
    entry = json.loads(path.read_text(encoding="utf-8"))["mcpServers"]["olga-companion"]
    assert entry["command"] == "/mnt/c/Program Files/OLGA Companion/olga-companion-sidecar.exe"
    assert entry["env"]["WSLENV"] == "OLGA_BRIDGE_SECRET"
    assert bridge_registry.product_for(entry["env"]["OLGA_BRIDGE_SECRET"]) == "antigravity-cli-wsl"
    assert not (home / ".gemini" / "config").exists(), "the Windows agy file is untouched"
    ai_tool_connect.remove("antigravity-cli-wsl")
    assert not path.exists(), "nothing was there before, so nothing is left"


def test_without_wsl_the_wsl_row_is_hidden_and_refuses(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ai_tool_connect, "_wsl_home", lambda: None)
    assert "antigravity-cli-wsl" not in {row["product"] for row in ai_tool_connect.status()}
    for call in (ai_tool_connect.command, ai_tool_connect.connect):
        with pytest.raises(ai_tool_connect.ConnectError):
            call("antigravity-cli-wsl")


def test_claude_desktop_is_not_offered_and_no_file_of_it_is_touched(home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Owner decision 2026-12-08: drop Claude Desktop from Connect AI tools."""
    appdata = tmp_path / "Roaming"
    monkeypatch.setenv("APPDATA", str(appdata))
    assert "claude-desktop" not in bridge_registry.PRODUCTS
    assert "claude-desktop" not in {row["product"] for row in ai_tool_connect.status()}
    for call in (ai_tool_connect.command, ai_tool_connect.connect):
        with pytest.raises(ai_tool_connect.ConnectError):
            call("claude-desktop")
    assert not appdata.exists()


def test_a_failed_connect_takes_back_its_secret_and_keeps_every_working_one(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = _write(home / ".codex" / "config.toml", CODEX_BEFORE)
    working = []
    for _ in range(bridge_registry.MAX_SECRETS):
        ai_tool_connect.connect("codex")
        working.append(tomllib.loads(config.read_text(encoding="utf-8"))["mcp_servers"]["olga-companion"]["env"]["OLGA_BRIDGE_SECRET"])
    written = config.read_bytes()

    def locked(path: Path, data: bytes) -> None:
        raise PermissionError("the file is open in another program")

    monkeypatch.setattr(ai_tool_connect, "_write_bytes", locked)
    with pytest.raises(PermissionError):
        ai_tool_connect.connect("codex")
    assert config.read_bytes() == written
    assert all(bridge_registry.product_for(secret) == "codex" for secret in working), "no working secret is pushed out"
