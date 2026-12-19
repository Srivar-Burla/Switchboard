"""Register Switchboard with the Claude desktop app and Claude Code.

Both read their local connector list from this computer's user profile, not from the
Claude account, so whichever Claude account is signed in sees the same accounts.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

NAME = "switchboard"


def launch_command(profile: str | None = None, app: str | None = None) -> tuple[str, list[str]]:
    script = Path(__file__).resolve().parent.parent / "sb.py"
    py = Path(sys.executable)
    if py.name.lower() == "pythonw.exe":  # stdio needs the console interpreter
        py = py.with_name("python.exe")
    args = [str(script), "serve"]
    if profile and profile != "everything":
        args += ["--profile", profile]
    if app:
        args += ["--app", app]
    return str(py), args


def desktop_config_paths() -> list[Path]:
    paths = []
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        if appdata:
            paths.append(Path(appdata) / "Claude" / "claude_desktop_config.json")
        local = os.environ.get("LOCALAPPDATA")
        if local:
            for pkg in Path(local, "Packages").glob("Claude_*"):
                paths.append(pkg / "LocalCache" / "Roaming" / "Claude" / "claude_desktop_config.json")
    elif sys.platform == "darwin":
        paths.append(Path.home() / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json")
    else:
        paths.append(Path.home() / ".config" / "Claude" / "claude_desktop_config.json")
    # Only folders the app actually created, plus the standard one if none exist yet.
    existing = [p for p in paths if p.parent.exists()]
    return existing or paths[:1]


def desktop_status() -> bool:
    for p in desktop_config_paths():
        try:
            if NAME in json.loads(p.read_text(encoding="utf-8")).get("mcpServers", {}):
                return True
        except (OSError, json.JSONDecodeError):
            pass
    return False


def connect_desktop(profile: str | None = None) -> list[str]:
    cmd, args = launch_command(profile, "claude-desktop")
    written = []
    for p in desktop_config_paths():
        p.parent.mkdir(parents=True, exist_ok=True)
        data = {}
        if p.exists():
            raw = p.read_text(encoding="utf-8")
            try:
                data = json.loads(raw) if raw.strip() else {}
            except json.JSONDecodeError as e:
                raise RuntimeError(f"{p} isn't valid JSON, so it was left alone. Fix it or remove it, then try again.") from e
            shutil.copy2(p, p.with_name(p.name + f".bak-{time.strftime('%Y%m%d-%H%M%S')}"))
        data.setdefault("mcpServers", {})[NAME] = {"command": cmd, "args": args}
        p.write_text(json.dumps(data, indent=2), encoding="utf-8")
        written.append(str(p))
    return written


def _claude_cli() -> str | None:
    found = shutil.which("claude")
    if found:
        return found
    for guess in (Path.home() / ".local" / "bin" / "claude", Path.home() / ".claude" / "local" / "claude",
                  Path.home() / ".local" / "bin" / "claude.exe"):
        if guess.exists():
            return str(guess)
    return None


def code_command() -> str:
    cmd, args = launch_command()
    q = (lambda s: f'"{s}"') if sys.platform == "win32" else (lambda s: "'" + s.replace("'", "'\\''") + "'")
    return f"claude mcp add --scope user {NAME} -- {q(cmd)} " + " ".join(q(a) for a in args)


def code_status() -> bool | None:
    cfg = Path.home() / ".claude.json"
    try:
        return NAME in json.loads(cfg.read_text(encoding="utf-8")).get("mcpServers", {})
    except (OSError, json.JSONDecodeError):
        return None


def connect_code(profile: str | None = None, folder: str | None = None) -> str:
    """User scope by default; with folder, a local-scope entry that only applies in that folder."""
    cli = _claude_cli()
    if not cli:
        raise RuntimeError("Claude Code wasn't found on this computer. If you install it later, run: " + code_command())
    scope = "local" if folder else "user"
    cmd, args = launch_command(profile, "claude-code" + ("-folder" if folder else ""))
    subprocess.run([cli, "mcp", "remove", "--scope", scope, NAME], capture_output=True, text=True, timeout=60, cwd=folder)
    r = subprocess.run([cli, "mcp", "add", "--scope", scope, NAME, "--", cmd, *args],
                       capture_output=True, text=True, timeout=60, cwd=folder)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout or "claude mcp add failed").strip()[:400])
    return (r.stdout or "Added").strip()
