"""The AI apps Switchboard can plug into, and which profile each one uses.

Each app keeps its own list of connectors in a file on this computer. Connecting writes
Switchboard into that list with `--profile <name> --app <id>`; the app starts Switchboard
itself. A backup of the file is kept next to it before every change.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import claude_config as cc
from . import profiles

NAME = cc.NAME
HOME = Path.home()


def _read_json(p: Path) -> dict:
    if not p.exists():
        return {}
    raw = p.read_text(encoding="utf-8")
    if not raw.strip():
        return {}
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        try:  # tolerate // comments
            return json.loads(re.sub(r"(?m)^\s*//.*$", "", raw))
        except json.JSONDecodeError as e:
            raise RuntimeError(f"{p} isn't valid JSON, so it was left alone. Fix it, then try again.") from e


def _write_json(p: Path, data: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():
        shutil.copy2(p, p.with_name(p.name + f".bak-switchboard-{time.strftime('%Y%m%d-%H%M%S')}"))
    p.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _profile_from_args(args: list) -> str:
    args = [str(a) for a in args or []]
    if "--profile" in args and args.index("--profile") + 1 < len(args):
        return args[args.index("--profile") + 1]
    return profiles.DEFAULT


# ---------- Claude desktop ----------

def _desktop_status():
    for p in cc.desktop_config_paths():
        try:
            e = _read_json(p).get("mcpServers", {}).get(NAME)
        except RuntimeError:
            continue
        if e:
            return _profile_from_args(e.get("args"))
    return None


def _desktop_disconnect():
    for p in cc.desktop_config_paths():
        d = _read_json(p)
        if NAME in d.get("mcpServers", {}):
            d["mcpServers"].pop(NAME)
            _write_json(p, d)


# ---------- Claude Code (whole computer, or one folder) ----------

def _claude_json() -> dict:
    try:
        return _read_json(HOME / ".claude.json")
    except RuntimeError:
        return {}


def _code_status():
    e = _claude_json().get("mcpServers", {}).get(NAME)
    return _profile_from_args(e.get("args")) if e else None


def code_folders() -> list[dict]:
    out = []
    for path, proj in (_claude_json().get("projects") or {}).items():
        e = (proj or {}).get("mcpServers", {}).get(NAME)
        if e:
            out.append({"folder": path, "profile": _profile_from_args(e.get("args"))})
    return sorted(out, key=lambda x: x["folder"])


def _code_disconnect(folder: str | None = None):
    cli = cc._claude_cli()
    if not cli:
        raise RuntimeError("Claude Code wasn't found on this computer.")
    scope = "local" if folder else "user"
    r = subprocess.run([cli, "mcp", "remove", "--scope", scope, NAME], capture_output=True, text=True,
                       timeout=60, cwd=folder)
    if r.returncode != 0 and "not found" not in (r.stderr + r.stdout).lower():
        raise RuntimeError((r.stderr or r.stdout).strip()[:300])


# ---------- OpenCode / OpenWork ----------

def _opencode_path() -> Path:
    base = HOME / ".config" / "opencode"
    for n in ("opencode.json", "opencode.jsonc"):
        if (base / n).exists():
            return base / n
    return base / "opencode.json"


def _opencode_servers(d: dict) -> dict:
    mcp = d.get("mcp") or {}
    if "servers" in mcp and isinstance(mcp["servers"], dict):  # newer format
        return mcp["servers"]
    return mcp


def _opencode_status():
    try:
        e = _opencode_servers(_read_json(_opencode_path())).get(NAME)
    except RuntimeError:
        return None
    if not e:
        return None
    cmd = e.get("command") or []
    return _profile_from_args(cmd[1:])


def _opencode_connect(profile: str) -> str:
    p = _opencode_path()
    d = _read_json(p)
    mcp = d.setdefault("mcp", {})
    cmd, args = cc.launch_command(profile, "openwork")
    entry = {"type": "local", "command": [cmd, *args]}
    if "servers" in mcp or not mcp:
        mcp.setdefault("servers", {})[NAME] = entry
    else:  # older format: servers sit directly under "mcp"
        mcp[NAME] = {**entry, "enabled": True}
    _write_json(p, d)
    return str(p)


def _opencode_disconnect():
    p = _opencode_path()
    d = _read_json(p)
    servers = _opencode_servers(d)
    if NAME in servers:
        servers.pop(NAME)
        _write_json(p, d)


# ---------- Cursor ----------

def _cursor_path() -> Path:
    return HOME / ".cursor" / "mcp.json"


def _cursor_status():
    try:
        e = _read_json(_cursor_path()).get("mcpServers", {}).get(NAME)
    except RuntimeError:
        return None
    return _profile_from_args(e.get("args")) if e else None


def _cursor_connect(profile: str) -> str:
    p = _cursor_path()
    d = _read_json(p)
    cmd, args = cc.launch_command(profile, "cursor")
    d.setdefault("mcpServers", {})[NAME] = {"command": cmd, "args": args}
    _write_json(p, d)
    return str(p)


def _cursor_disconnect():
    p = _cursor_path()
    d = _read_json(p)
    if NAME in d.get("mcpServers", {}):
        d["mcpServers"].pop(NAME)
        _write_json(p, d)


# ---------- catalogue ----------

def _installed_mac(*names) -> bool:
    return sys.platform == "darwin" and any(Path("/Applications", n).exists() or (HOME / "Applications" / n).exists()
                                            for n in names)


def catalogue() -> list[dict]:
    apps = [
        {"id": "claude-desktop", "name": "Claude desktop app", "found": True, "profile": _desktop_status(),
         "after": "Quit Claude with Cmd+Q (or from the tray on Windows) and open it again."},
        {"id": "claude-code", "name": "Claude Code (every folder)", "found": cc._claude_cli() is not None,
         "profile": _code_status(), "after": "New Claude Code sessions pick it up."},
        {"id": "openwork", "name": "OpenWork / OpenCode",
         "found": _installed_mac("OpenWork.app", "OpenCode.app") or (HOME / ".config" / "opencode").exists(),
         "profile": _opencode_status(), "after": "Restart OpenWork to load it."},
        {"id": "cursor", "name": "Cursor", "found": _installed_mac("Cursor.app") or (HOME / ".cursor").exists(),
         "profile": _cursor_status(), "after": "Restart Cursor, then turn Switchboard on under Settings, MCP."},
    ]
    return apps


def connect(app_id: str, profile: str, folder: str | None = None) -> str:
    profile = (profile or profiles.DEFAULT).strip().lower()
    if profile not in profiles.all_profiles():
        raise ValueError(f"There's no profile called {profile}.")
    if app_id == "claude-desktop":
        where = ", ".join(cc.connect_desktop(profile))
    elif app_id == "claude-code":
        where = cc.connect_code(profile)
    elif app_id == "claude-code-folder":
        if not folder or not Path(folder).is_dir():
            raise ValueError("Pick a folder that exists.")
        where = cc.connect_code(profile, str(Path(folder).resolve()))
    elif app_id == "openwork":
        where = _opencode_connect(profile)
    elif app_id == "cursor":
        where = _cursor_connect(profile)
    else:
        raise ValueError(f"Unknown app {app_id}.")
    profiles.set_app_link(app_id + (f":{folder}" if folder else ""), profile)
    return where


def disconnect(app_id: str, folder: str | None = None) -> None:
    if app_id == "claude-desktop":
        _desktop_disconnect()
    elif app_id == "claude-code":
        _code_disconnect()
    elif app_id == "claude-code-folder":
        _code_disconnect(str(Path(folder).resolve()) if folder else None)
    elif app_id == "openwork":
        _opencode_disconnect()
    elif app_id == "cursor":
        _cursor_disconnect()
    else:
        raise ValueError(f"Unknown app {app_id}.")
    profiles.set_app_link(app_id + (f":{folder}" if folder else ""), None)
