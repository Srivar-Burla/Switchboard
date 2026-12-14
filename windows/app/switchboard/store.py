"""Account list and secrets.

The account list (service, label, who it signs in as) lives in a small JSON file.
Every secret (tokens, the Google client secret) lives in the operating system's
credential store through `keyring`: Windows Credential Manager on Windows,
Keychain on macOS. Nothing here talks to the network.
"""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from pathlib import Path

APP = "Switchboard"
SERVICES = ("github", "google", "notion")
SERVICE_NAMES = {"github": "GitHub", "google": "Google", "notion": "Notion"}
LABEL_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,23}$")

_lock = threading.Lock()


def data_dir() -> Path:
    override = os.environ.get("SWITCHBOARD_HOME")
    if override:
        p = Path(override)
    elif sys.platform == "win32":
        p = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / APP
    elif sys.platform == "darwin":
        p = Path.home() / "Library" / "Application Support" / APP
    else:
        p = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "switchboard"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _config_path() -> Path:
    return data_dir() / "accounts.json"


def load() -> dict:
    path = _config_path()
    if not path.exists():
        return {"accounts": [], "google_client": None}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"accounts": [], "google_client": None}
    data.setdefault("accounts", [])
    data.setdefault("google_client", None)
    return data


def save(data: dict) -> None:
    path = _config_path()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, path)


# ---------- secrets ----------

class _FileSecrets:
    """Test-only fallback, used when SWITCHBOARD_INSECURE_FILE_SECRETS=1."""

    def _path(self) -> Path:
        return data_dir() / "secrets-INSECURE.json"

    def _read(self) -> dict:
        try:
            return json.loads(self._path().read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def get(self, key):
        return self._read().get(key)

    def set(self, key, value):
        d = self._read()
        d[key] = value
        self._path().write_text(json.dumps(d), encoding="utf-8")

    def delete(self, key):
        d = self._read()
        d.pop(key, None)
        self._path().write_text(json.dumps(d), encoding="utf-8")


class _KeyringSecrets:
    def __init__(self):
        import keyring  # noqa: WPS433
        from keyring.backends import fail

        self.k = keyring
        if isinstance(keyring.get_keyring(), fail.Keyring):
            raise RuntimeError(
                "No system credential store was found, so tokens can't be saved safely."
            )

    def get(self, key):
        return self.k.get_password(APP, key)

    def set(self, key, value):
        self.k.set_password(APP, key, value)

    def delete(self, key):
        try:
            self.k.delete_password(APP, key)
        except Exception:  # already gone
            pass


_secrets = None


def secrets():
    global _secrets
    if _secrets is None:
        if os.environ.get("SWITCHBOARD_INSECURE_FILE_SECRETS") == "1":
            _secrets = _FileSecrets()
        else:
            _secrets = _KeyringSecrets()
    return _secrets


def secret_key(service: str, label: str) -> str:
    return f"{service}:{label}"


# ---------- accounts ----------

def accounts(service: str | None = None) -> list[dict]:
    items = load()["accounts"]
    if service:
        items = [a for a in items if a["service"] == service]
    return items


def find(service: str, label: str) -> dict | None:
    for a in accounts(service):
        if a["label"] == label:
            return a
    return None


def check_label(label: str) -> str:
    label = (label or "").strip().lower()
    if not LABEL_RE.match(label):
        raise ValueError("Use a short name in lowercase letters, digits or dashes, like work or personal.")
    return label


def add(service: str, label: str, secret: str, identity: str, extra: dict | None = None) -> dict:
    if service not in SERVICES:
        raise ValueError(f"Unknown service {service}.")
    label = check_label(label)
    with _lock:
        data = load()
        data["accounts"] = [a for a in data["accounts"] if not (a["service"] == service and a["label"] == label)]
        entry = {"service": service, "label": label, "identity": identity, "added": time.strftime("%Y-%m-%d")}
        if extra:
            entry.update(extra)
        data["accounts"].append(entry)
        data["accounts"].sort(key=lambda a: (SERVICES.index(a["service"]), a["label"]))
        secrets().set(secret_key(service, label), secret)
        save(data)
    return entry


def remove(service: str, label: str) -> bool:
    with _lock:
        data = load()
        before = len(data["accounts"])
        data["accounts"] = [a for a in data["accounts"] if not (a["service"] == service and a["label"] == label)]
        secrets().delete(secret_key(service, label))
        save(data)
    return len(data["accounts"]) != before


def get_secret(service: str, label: str) -> str | None:
    return secrets().get(secret_key(service, label))


# ---------- Google OAuth client (made once by the person in Google Cloud) ----------

def google_client() -> tuple[str, str] | None:
    info = load().get("google_client")
    if not info:
        return None
    secret = secrets().get("google:client-secret")
    if not secret:
        return None
    return info["client_id"], secret


def set_google_client(client_id: str, client_secret: str) -> None:
    with _lock:
        data = load()
        data["google_client"] = {"client_id": client_id}
        secrets().set("google:client-secret", client_secret)
        save(data)


def parse_google_client_json(text: str) -> tuple[str, str]:
    try:
        d = json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError("That isn't valid JSON. Paste the whole file you downloaded from Google Cloud.") from e
    block = d.get("installed") or d.get("web") or d
    cid, sec = block.get("client_id"), block.get("client_secret")
    if not cid or not sec:
        raise ValueError("The file needs a client_id and client_secret. Download it from the Desktop app client in Google Cloud.")
    if "web" in d:
        raise ValueError("This is a Web application client. Create a Desktop app client instead, then download its JSON.")
    return cid, sec
