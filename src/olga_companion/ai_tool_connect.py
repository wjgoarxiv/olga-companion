"""Settings "Connect AI tools" (0.1.20 row 15): add or remove only the app's own MCP entry.

Codex (`~/.codex/config.toml`) and Gemini CLI (`~/.gemini/settings.json`) are written by
file, after a backup, and only when the file parses. Claude Code's docs say not to edit
`~/.claude.json`, so it gets the commands to paste instead (owner decision 2026-11-19).

Agent Link port (plans/agent-link-port.md): Antigravity keeps an `mcpServers` JSON file the
app can also write; Grok Build and OpenCode get a line to paste. The Antigravity CLI (`agy`)
reads a different file, `~/.gemini/config/mcp_config.json`, so it has its own row, and one more
for an `agy` inside WSL, which runs the Windows app through /mnt/<drive> (owner report 2026-12-08).
`command()` gives any tool the line (CLI) or entry (desktop app) to copy, with a fresh secret;
`status()` shows the same text with the secret masked.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from pathlib import Path
from typing import Any, Final

from . import bridge_registry
from .mcp_bridge import SECRET_ENV

ENTRY: Final = "olga-companion"
_BEGIN: Final = f"# >>> {ENTRY} (added by OLGA Companion; use Remove in its Settings)"
_END: Final = f"# <<< {ENTRY}"
_BLOCK: Final = re.compile(rf"\n?{re.escape(_BEGIN)}\n.*?{re.escape(_END)}\n?", re.DOTALL)


class ConnectError(ValueError):
    """The tool's config could not be changed safely; nothing was written."""


def _home() -> Path:
    return Path.home()


def bridge_command() -> tuple[str, list[str]]:
    if getattr(sys, "frozen", False):
        return sys.executable, ["--mcp"]
    return sys.executable, ["-m", "olga_companion.sidecar", "--mcp"]


MASK: Final = "••••••••"
APPS: Final = frozenset({"antigravity"})
AGY: Final = "antigravity-cli"
AGY_WSL: Final = "antigravity-cli-wsl"
_WSL_HOME_UNKNOWN: Final = object()
_wsl_home_cache: Any = _WSL_HOME_UNKNOWN


def _wsl_home() -> Path | None:
    """The default WSL distro's home as Windows sees it (\\\\wsl.localhost\\<distro>\\home\\<user>),
    or None when this is not Windows or WSL is not installed. Asked once per process."""
    global _wsl_home_cache
    if _wsl_home_cache is not _WSL_HOME_UNKNOWN:
        return _wsl_home_cache
    found = None
    if sys.platform == "win32":
        try:
            done = subprocess.run(
                ["wsl.exe", "-e", "sh", "-c", 'printf "%s\\n%s" "$WSL_DISTRO_NAME" "$HOME"'],
                capture_output=True, timeout=10, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            lines = done.stdout.decode("utf-8", "replace").splitlines()
            if len(lines) == 2 and lines[0] and lines[1].startswith("/"):
                found = Path(f"\\\\wsl.localhost\\{lines[0]}").joinpath(*lines[1].strip("/").split("/"))
        except (OSError, subprocess.SubprocessError):
            found = None
    _wsl_home_cache = found
    return found


def _to_wsl_path(windows_path: str) -> str:
    match = re.match(r"^([A-Za-z]):[\\/](.*)$", windows_path)
    if not match:
        raise ConnectError("The app's install path is not on a drive WSL can reach.")
    return f"/mnt/{match.group(1).lower()}/" + match.group(2).replace("\\", "/")


def _bridge(product: str) -> tuple[str, list[str]]:
    """The bridge command as `product` must start it: an agy inside WSL runs the Windows app through /mnt."""
    command, args = bridge_command()
    if product == AGY_WSL:
        if _wsl_home() is None:
            raise ConnectError("WSL was not found on this PC.")
        command = _to_wsl_path(command)
    return command, args


def _config_path(product: str) -> Path | None:
    if product == "codex":
        codex_home = os.environ.get("CODEX_HOME")
        path = (Path(codex_home) if codex_home else _home() / ".codex") / "config.toml"
    elif product == "gemini":
        path = _home() / ".gemini" / "settings.json"
    elif product == "antigravity":
        path = _home() / ".gemini" / "antigravity" / "mcp_config.json"
    elif product in (AGY, AGY_WSL):
        home = _home() if product == AGY else _wsl_home()
        if home is None:
            return None
        path = home / ".gemini" / "config" / "mcp_config.json"
    else:
        return None
    # A dotfile manager's symlink stays a symlink: change the file it points to.
    return path.resolve() if path.is_symlink() else path


def _write_bytes(path: Path, data: bytes) -> None:
    """Atomic, byte-exact (no newline translation), keeping the file's permissions."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(mode="wb", prefix=f".{path.name}.", suffix=".tmp", dir=path.parent, delete=False)
    temp = Path(handle.name)
    try:
        with handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if path.exists():
            shutil.copymode(path, temp)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def _entry(secret: str, product: str = "") -> dict[str, Any]:
    command, args = _bridge(product)
    env = {SECRET_ENV: secret}
    if product == AGY_WSL:
        env["WSLENV"] = SECRET_ENV  # WSL passes only the variables WSLENV names to a Windows process
    return {"command": command, "args": args, "env": env}


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def _toml_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)  # a JSON string is a valid TOML basic string


def _codex_text(original: str, secret: str) -> str:
    try:
        parsed = tomllib.loads(original)
    except tomllib.TOMLDecodeError as exc:
        raise ConnectError("The Codex config file could not be read, so it was left unchanged.") from exc
    base = _BLOCK.sub("", original) if _BEGIN in original else original
    if ENTRY in tomllib.loads(base).get("mcp_servers", {}):
        raise ConnectError(f"The Codex config already has an entry named {ENTRY} that OLGA Companion did not write; remove it first.")
    del parsed
    entry = _entry(secret)
    block = "\n".join(
        [
            _BEGIN,
            f"[mcp_servers.{ENTRY}]",
            f"command = {_toml_string(entry['command'])}",
            "args = [" + ", ".join(_toml_string(arg) for arg in entry["args"]) + "]",
            "",
            f"[mcp_servers.{ENTRY}.env]",
            f"{SECRET_ENV} = {_toml_string(secret)}",
            _END,
            "",
        ]
    )
    separator = "" if not base or base.endswith("\n") else "\n"
    text = base + separator + "\n" + block if base else block
    tomllib.loads(text)  # never write a file the tool could not read back
    return text


def _json_builder(label: str, product: str):
    def build(original: str, secret: str) -> str:
        unreadable = f"The {label} settings file could not be read, so it was left unchanged."
        try:
            data = json.loads(original) if original.strip() else {}
        except ValueError as exc:
            raise ConnectError(unreadable) from exc
        if not isinstance(data, dict) or not isinstance(data.get("mcpServers", {}), dict):
            raise ConnectError(unreadable)
        servers = data.setdefault("mcpServers", {})
        existing = servers.get(ENTRY)
        if existing is not None and not (isinstance(existing, dict) and SECRET_ENV in existing.get("env", {})):
            raise ConnectError(f"The {label} settings already have an entry named {ENTRY} that OLGA Companion did not write; remove it first.")
        servers[ENTRY] = _entry(secret, product)
        return json.dumps(data, indent=2, ensure_ascii=False) + "\n"

    return build



def _without_entry(product: str, text: str) -> str:
    if product == "codex":
        return _BLOCK.sub("", text)
    try:
        data = json.loads(text)
    except ValueError:
        return text
    if isinstance(data, dict) and isinstance(data.get("mcpServers"), dict) and data["mcpServers"].pop(ENTRY, None) is not None:
        return json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    return text


def _quoted_bridge(product: str = "") -> str:
    """The bridge command for one pasted line that works the same in PowerShell, cmd and bash:
    double quotes only (the secret is URL-safe base64)."""
    command, args = _bridge(product)
    if any('"' in part or "%" in part or "$" in part for part in (command, *args)):
        raise ConnectError("The app's install path has characters a pasted command cannot carry safely.")
    return " ".join(f'"{part}"' for part in (command, *args))


# Each CLI's own `mcp add`, checked against the real CLI in a temporary home (2026-12-07).
_ADD: Final = {
    # `--transport` keeps Claude Code's `--env` from swallowing the name.
    "claude-code": "claude mcp add --scope user --env {env} --transport stdio {entry} -- {cmd}",
    "codex": "codex mcp add {entry} --env {env} -- {cmd}",
    # Gemini CLI takes the command without `--`.
    "gemini": "gemini mcp add --scope user -e {env} {entry} {cmd}",
    "grok": "grok mcp add --scope user --env {env} {entry} -- {cmd}",
    # OpenCode 2 and later; 1.x `mcp add` is an interactive wizard.
    "opencode": "opencode mcp add --global --env {env} {entry} -- {cmd}",
    # agy 1.5.25: flags before the name, `--` before the command.
    AGY: "agy mcp add --env {env} {entry} -- {cmd}",
    AGY_WSL: "agy mcp add --env {env} --env WSLENV=" + SECRET_ENV + " {entry} -- {cmd}",
}
_REMOVE: Final = {
    "claude-code": f"claude mcp remove --scope user {ENTRY}",
    "grok": f"grok mcp remove --scope user {ENTRY}",
    AGY: f"agy mcp remove {ENTRY}",
    AGY_WSL: f"agy mcp remove {ENTRY}",
}
COMMAND_ONLY: Final = frozenset({"claude-code", "grok", "opencode"})


def _add_line(product: str, secret: str) -> str:
    return _ADD[product].format(env=f"{SECRET_ENV}={secret}", entry=ENTRY, cmd=_quoted_bridge(product))


def _entry_text(secret: str) -> str:
    """The `"olga-companion": {...}` member to paste inside a desktop app's `mcpServers`."""
    lines = json.dumps({ENTRY: _entry(secret)}, indent=2, ensure_ascii=False).split("\n")[1:-1]
    return "\n".join(line[2:] for line in lines)


def _claude_add(secret: str) -> str:
    return _add_line("claude-code", secret)


CLAUDE_REMOVE: Final = _REMOVE["claude-code"]


def _copy_text(product: str, secret: str) -> tuple[str, str]:
    if product in APPS:
        return "entry", _entry_text(secret)
    return "line", _add_line(product, secret)


def command(product: str) -> dict[str, Any]:
    """What the user copies for `product`, with one more secret; earlier registrations keep working."""
    if product not in bridge_registry.PRODUCTS:
        raise ConnectError(f"Unknown AI tool: {product!r}.")
    _copy_text(product, "x")  # refuse before a secret exists
    secret = bridge_registry.issue(product)
    form, text = _copy_text(product, secret)
    return {"product": product, "format": form, "text": text}


# How each desktop app opens its MCP file from its own menu (drawn in the connect preview).
_APP_MENUS: Final = {
    "antigravity": (["Agent", "MCP Servers", "Customizations"], "Manage MCP Servers", "View raw config", "… → MCP Servers → Manage MCP Servers → View raw config"),
}


def _cli_output(product: str, writes_to: str | None) -> list[str]:
    """What each CLI prints after its `mcp add` (captured from the real CLIs on 2026-12-07)."""
    command, args = bridge_command()
    line = " ".join([command, *args])
    if product == "claude-code":
        return [f"Added stdio MCP server {ENTRY} with command: {line} to user config", f"File modified: {writes_to}"]
    if product == "codex":
        return [f"Added global MCP server '{ENTRY}'."]
    if product == "gemini":
        return [f'MCP server "{ENTRY}" added to user settings. (stdio)']
    if product == "grok":
        return [f"Added stdio MCP server '{ENTRY}' with command: {line} to user config", "File modified: ~/.grok/config.toml"]
    if product == "opencode":
        return [f'MCP server "{ENTRY}" added to {writes_to}']
    if product in (AGY, AGY_WSL):
        return [f'Added MCP server "{ENTRY}" (stdio)']  # agy 1.5.25
    return []


def _guide(product: str, label: str, writes_to: str | None) -> dict[str, Any]:
    """The other product's own words, shown as it shows them, for the connect preview."""
    if product in APPS:
        nav, panel, button, menu = _APP_MENUS[product]
        return {"window": f"{label} Settings", "nav": nav, "panel": panel, "button": button, "menu": menu, "servers_key": "mcpServers"}
    if product == AGY_WSL:
        return {"terminal": "WSL", "prompt": "~$", "output": _cli_output(product, writes_to)}
    return {"terminal": "PowerShell", "prompt": f"PS {_home()}>", "output": _cli_output(product, writes_to)}


def _writes_to(product: str) -> str | None:
    """Where the tool keeps the entry its own `mcp add` writes (shown in the preview)."""
    if product == "claude-code":
        return str(_home() / ".claude.json")
    if product == "grok":
        return str(_home() / ".grok" / "config.toml")
    if product == "opencode":
        return str(_home() / ".config" / "opencode" / "opencode.json")
    path = _config_path(product)
    return str(path) if path is not None else None


def connect(product: str) -> dict[str, Any]:
    label = bridge_registry.PRODUCTS.get(product)
    if label is None:
        raise ConnectError(f"Unknown AI tool: {product!r}.")
    if product in COMMAND_ONLY:
        _add_line(product, "x")  # refuse before a secret exists
        secret = bridge_registry.issue(product)
        return {"product": product, "state": "command", "command": _add_line(product, secret), "remove_command": _REMOVE.get(product)}
    path = _config_path(product)
    if path is None:
        raise ConnectError("WSL was not found on this PC.")
    raw = _read(path)
    try:
        original = "" if raw is None else raw.decode("utf-8")
        build = _codex_text if product == "codex" else _json_builder(label, product)
        # Build (and encode) with a placeholder first, so a refusal issues no secret at all.
        build(original, "x").encode("utf-8")
    except (UnicodeError, ValueError) as exc:
        if isinstance(exc, ConnectError):
            raise
        raise ConnectError("The config file could not be read, so it was left unchanged.") from exc
    previous = bridge_registry.connection(product)
    before = bridge_registry.digests(product)
    secret = bridge_registry.issue(product)
    text = build(original, secret)
    backup = None
    try:
        if raw is not None:
            stamp = time.strftime("%Y%m%d-%H%M%S")
            backup = path.with_name(f"{path.name}.olga-companion-backup-{stamp}")
            count = 1
            while backup.exists():  # never overwrite an earlier backup
                count += 1
                backup = path.with_name(f"{path.name}.olga-companion-backup-{stamp}-{count}")
            shutil.copy2(path, backup)  # same bytes and permissions as the original
        _write_bytes(path, text.encode("utf-8"))
    except BaseException:
        # The tool never received this secret: take it back so no working one is pushed out.
        bridge_registry.withdraw(product, secret, before)
        raise
    # On a second Connect, Remove must still return to the file from before the first one.
    first = previous if previous and previous.get("config_path") == str(path) else None
    bridge_registry.set_connection(
        product,
        {
            "config_path": str(path),
            "written_sha256": _sha(text.encode("utf-8")),
            "existed": first["existed"] if first else raw is not None,
            "original_backup": first["original_backup"] if first else (str(backup) if backup else None),
        },
    )
    return {"product": product, "state": "connected", "path": str(path), "backup": str(backup) if backup else None}


def remove(product: str) -> dict[str, Any]:
    if product not in bridge_registry.PRODUCTS:
        raise ConnectError(f"Unknown AI tool: {product!r}.")
    bridge_registry.revoke(product)
    if product in COMMAND_ONLY:
        # OpenCode has no `mcp remove`: the old entry stays in its file but its secret no longer works.
        return {"product": product, "state": "command", "command": _REMOVE.get(product)}
    path = _config_path(product)
    if path is None:
        bridge_registry.set_connection(product, None)
        return {"product": product, "state": "removed", "path": None}
    record = bridge_registry.connection(product) or {}
    raw = _read(path)
    backup = record.get("original_backup")
    original = _read(Path(backup)) if isinstance(backup, str) else None
    if raw is not None and record.get("written_sha256") == _sha(raw) and (original is not None or record.get("existed") is False):
        # Untouched since Connect: put back exactly what was there (or nothing, if nothing was).
        if original is None:
            path.unlink()
        else:
            _write_bytes(path, original)
    elif raw is not None:
        try:
            text = raw.decode("utf-8")
        except UnicodeError as exc:
            raise ConnectError("The config file could not be read; remove the olga-companion entry by hand.") from exc
        stripped = _without_entry(product, text)
        if stripped != text:
            _write_bytes(path, stripped.encode("utf-8"))
    bridge_registry.set_connection(product, None)
    return {"product": product, "state": "removed", "path": str(path)}


def status() -> list[dict[str, Any]]:
    tools = []
    for product, label in bridge_registry.PRODUCTS.items():
        path = _config_path(product)
        if product == AGY_WSL and path is None:
            continue  # no WSL on this PC

        try:
            preview = _copy_text(product, MASK)[1]
        except ConnectError:
            preview = None
        tools.append(
            {
                "product": product,
                "label": label,
                "mode": "file" if path is not None else "command",
                "path": str(path) if path is not None else None,
                "connected": bridge_registry.connected(product),
                "kind": "app" if product in APPS else "cli",
                "preview": preview,
                "writes_to": _writes_to(product),
                "guide": _guide(product, label, _writes_to(product)),
            }
        )
    return tools
