"""Both READMEs show how to add the tools to other MCP clients, with snippets that parse and install this release."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SERVER = json.loads((ROOT / "plugin" / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["mcpServers"]["olga-companion"]
CASES = [
    ("README.md", "Use from other AI tools (Codex, Gemini CLI, OpenCode, VS Code)",
     "Use without the app (Claude Code plugin)", ("SKILL.md", "AGENTS.md", "GEMINI.md", "Connect AI tools", "trust")),
    ("README.ko.md", "다른 AI 도구에서 쓰기 (Codex, Gemini CLI, OpenCode, VS Code)",
     "앱 없이 쓰기 (Claude Code 플러그인)", ("SKILL.md", "AGENTS.md", "GEMINI.md", "AI 도구 연결", "trust")),
]


def _command(lang: str, body: str) -> list[str]:
    if lang == "toml":
        entry = tomllib.loads(body)["mcp_servers"]["olga-companion"]
        return [entry["command"], *entry["args"]]
    data = json.loads(body)
    entry = (data.get("mcpServers") or data.get("servers") or data.get("mcp"))["olga-companion"]
    return entry["command"] if isinstance(entry["command"], list) else [entry["command"], *entry["args"]]


@pytest.mark.parametrize(("name", "heading", "after", "phrases"), CASES)
def test_each_client_snippet_runs_the_plugins_own_server(name: str, heading: str, after: str, phrases: tuple[str, ...]) -> None:
    text = (ROOT / name).read_text(encoding="utf-8")
    headings = re.findall(r"^## (.+)$", text, re.M)
    assert headings.index(heading) == headings.index(after) + 1
    section = re.search(rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", text, re.S | re.M).group(1)
    snippets = re.findall(r"```(json|toml)\n(.*?)```", section, re.S)
    assert len(snippets) == 4
    for lang, body in snippets:
        assert _command(lang, body) == [SERVER["command"], *SERVER["args"]]
    for phrase in phrases:
        assert phrase in section, phrase
    assert "Cursor" not in section and "Claude Desktop" not in section
