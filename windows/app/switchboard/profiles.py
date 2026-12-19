"""Profiles: what each AI app may reach through Switchboard.

A profile gives every account a level: "off" (the app can't see it), "read", or "write".
"send" is a separate switch for anything that reaches other people (sending mail,
emailing calendar guests, answering invitations). Accounts a profile doesn't mention
get the profile's default level, so "everything" keeps working as accounts are added.

Profiles live in accounts.json next to the account list. The server reads them on every
call, so a change in the Switchboard window applies at once without restarting anything.

This keeps an AI to the accounts you gave it. It is not a wall against other programs
running as you on this computer: any of them could start Switchboard with another profile.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time

from . import store

LEVELS = ("off", "read", "write")
RANK = {"off": 0, "read": 1, "write": 2}
DEFAULT = "everything"
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,23}$")
_lock = threading.Lock()

BUILTIN = {DEFAULT: {"title": "Everything", "default": "write", "send": True, "grants": {}}}


def key(service: str, label: str) -> str:
    return f"{service}:{label}"


def all_profiles() -> dict:
    data = store.load()
    out = dict(BUILTIN)
    out.update(data.get("profiles") or {})
    return out


def get(name: str | None) -> dict:
    name = (name or DEFAULT).strip().lower()
    prof = all_profiles().get(name)
    if prof is None:
        # A deleted or mistyped profile sees nothing, never everything.
        return {"name": name, "title": name, "default": "off", "send": False, "grants": {}, "missing": True}
    return {"name": name, **prof}


def level(prof: dict, service: str, label: str) -> str:
    lv = (prof.get("grants") or {}).get(key(service, label)) or prof.get("default", "off")
    return lv if lv in LEVELS else "off"


def allowed(prof: dict, service: str, label: str, need: str) -> bool:
    return RANK[level(prof, service, label)] >= RANK[need]


def can_write_anywhere(prof: dict) -> bool:
    return any(allowed(prof, a["service"], a["label"], "write") for a in store.accounts()) or prof.get("default") == "write"


def check_name(name: str) -> str:
    name = (name or "").strip().lower()
    if not NAME_RE.match(name):
        raise ValueError("Use a short profile name in lowercase letters, digits or dashes, like work-only.")
    return name


def save_profile(name: str, title: str, default: str, send: bool, grants: dict) -> dict:
    name = check_name(name)
    if name == DEFAULT:
        raise ValueError("Everything is built in and can't be changed. Make a new profile instead.")
    if default not in LEVELS:
        raise ValueError("default must be off, read or write.")
    clean = {k: v for k, v in (grants or {}).items() if v in LEVELS and ":" in k}
    with _lock:
        data = store.load()
        data.setdefault("profiles", {})[name] = {"title": (title or name).strip()[:40], "default": default,
                                                 "send": bool(send), "grants": clean}
        store.save(data)
    return get(name)


def delete_profile(name: str) -> None:
    if name == DEFAULT:
        raise ValueError("Everything is built in and can't be removed.")
    with _lock:
        data = store.load()
        (data.get("profiles") or {}).pop(name, None)
        store.save(data)


# ---------- which app uses which profile (for the window; the app's own config is what counts) ----------

def app_links() -> dict:
    return store.load().get("apps") or {}


def set_app_link(app_id: str, profile: str | None) -> None:
    with _lock:
        data = store.load()
        apps = data.setdefault("apps", {})
        if profile is None:
            apps.pop(app_id, None)
        else:
            apps[app_id] = profile
        store.save(data)


# ---------- activity log ----------

def log_path():
    return store.data_dir() / "activity.log"


def log(app: str, profile: str, tool: str, account: str | None, ok: bool, note: str = "") -> None:
    line = {"t": time.strftime("%Y-%m-%dT%H:%M:%S"), "app": app, "profile": profile, "tool": tool,
            "account": account, "ok": ok}
    if note:
        line["note"] = note[:200]
    try:
        p = log_path()
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
        if p.stat().st_size > 2_000_000:  # keep the newest half
            lines = p.read_text(encoding="utf-8").splitlines()[-5000:]
            tmp = p.with_suffix(".tmp")
            tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
            os.replace(tmp, p)
    except OSError:
        pass


def read_log(limit: int = 300, app: str | None = None) -> list[dict]:
    try:
        lines = log_path().read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for raw in reversed(lines):
        try:
            d = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if app and d.get("app") != app:
            continue
        out.append(d)
        if len(out) >= limit:
            break
    return out
