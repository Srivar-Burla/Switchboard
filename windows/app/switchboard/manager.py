"""The account page: a small web page served on 127.0.0.1 only, while it is open.

Every API call needs the random session key that is put in the link the browser opens,
and the Host header must be this loopback address, so other web pages can't use it.
"""
from __future__ import annotations

import asyncio
import json
import os
import secrets as pysecrets
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import REPO, __version__, apps, claude_config, profiles, store, updater
from .providers import github, google, notion

STATIC = Path(__file__).resolve().parent / "static"
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".svg": "image/svg+xml"}


class App:
    def __init__(self):
        self.key = pysecrets.token_urlsafe(24)
        self.port = 0
        self.pending: dict[str, dict] = {}
        self.server: ThreadingHTTPServer | None = None
        self.last_seen = time.time()
        self.app_mode = False
        self.on_quit = None

    def base(self) -> str:
        return f"http://127.0.0.1:{self.port}"


APP = App()
IDLE_SECONDS = 30 * 60


# ---------- in-app updates (updater.py does the work; static/linework/updates.js shows it) ----------
ROOT = Path(__file__).resolve().parents[2]   # the install folder: app/, .venv
WIN = sys.platform == "win32"
MAC = sys.platform == "darwin"


def _mac_bundle() -> str:
    for apps in ("/Applications", os.path.expanduser("~/Applications")):
        if os.path.isdir(os.path.join(apps, "Switchboard.app")):
            return os.path.join(apps, "Switchboard.app")
    return "/Applications/Switchboard.app"


def _update_plan(top: Path) -> "updater.Plan":
    """How a downloaded release replaces this install: the release's own installer, run again
    on this folder without prompts."""
    if WIN:
        return updater.Plan(
            items=["app", "README.md"],
            install=['powershell -NoProfile -ExecutionPolicy Bypass -File "%NEW%\\windows\\install.ps1" -Target "%ROOT%"',
                     "if errorlevel 1 goto restore"],
            check="app\\sb.py",
            start='start "" /D "%APP%app" "%APP%.venv\\Scripts\\pythonw.exe" "%APP%app\\sb.py" app',
            unattended="SWITCHBOARD_UNATTENDED", marker="windows/install.ps1")
    bundle = _mac_bundle()
    q = "'" + bundle.replace("'", "'\\''") + "'"
    return updater.Plan(
        items=["app", "README.md", "Switchboard accounts.command", bundle],
        install=['/bin/bash "$NEW/mac/install.sh" "$DIR" </dev/null || restore'],
        check="app/sb.py", start=f"open {q}",
        unattended="SWITCHBOARD_UNATTENDED", marker="mac/install.sh")


def _can_update() -> str | None:
    if not (WIN or MAC):
        return "Updates work on Windows and macOS only."
    if not (ROOT / ".venv").is_dir() or not (ROOT / "app" / "sb.py").is_file():
        return "Switchboard can only update itself when it runs from its install folder. Update by hand this time."
    return None


UPDATES = updater.Updater("Switchboard", REPO, __version__, ROOT, _update_plan, _can_update)


def _quit() -> None:
    if APP.on_quit:
        APP.on_quit()
    elif APP.server:
        APP.server.shutdown()


def update_call(name: str, arg) -> dict:
    if name == "state":
        return UPDATES.state()
    if name == "check":
        return UPDATES.check()
    if name == "set_auto":
        return UPDATES.set_auto(bool(arg))
    if name == "install":
        res = UPDATES.install()
        if res.get("ok"):
            updater.quit_soon(_quit)
        return res
    if name == "open_page":
        if isinstance(arg, str) and arg.startswith("https://github.com/"):
            webbrowser.open(arg)
        return {"ok": True}
    raise ValueError("Unknown update call.")


def _run(coro):
    return asyncio.run(coro)


def state() -> dict:
    return {
        "version": __version__,
        "app_mode": APP.app_mode,
        "accounts": [dict(a, service_name=store.SERVICE_NAMES[a["service"]]) for a in store.accounts()],
        "google_client": bool(store.google_client()),
        "claude": {"desktop": claude_config.desktop_status(), "code": claude_config.code_status(),
                   "code_command": claude_config.code_command()},
        "profiles": [{"name": n, **p} for n, p in profiles.all_profiles().items()],
        "apps": apps.catalogue(),
        "code_folders": apps.code_folders(),
        "can_pick_folder": sys.platform == "darwin",
    }


def _pick_folder() -> str | None:
    if sys.platform != "darwin":
        return None
    r = subprocess.run(["osascript", "-e", 'POSIX path of (choose folder with prompt "Folder for this Claude Code profile")'],
                       capture_output=True, text=True, timeout=600)
    return r.stdout.strip().rstrip("/") or None if r.returncode == 0 else None


def add_token_account(body: dict) -> dict:
    service, label, token = body.get("service"), body.get("label", ""), (body.get("token") or "").strip()
    label = store.check_label(label)
    if not token:
        raise ValueError("Paste the token first.")
    if service == "github":
        identity = _run(github.verify(token))
    elif service == "notion":
        identity = _run(notion.verify(token))
    else:
        raise ValueError("Use Sign in with Google for Google accounts.")
    return store.add(service, label, token, identity)


def test_account(service: str, label: str) -> str:
    if service == "google":
        return _run(google.verify(label))
    tok = store.get_secret(service, label)
    if not tok:
        raise ValueError("The token is missing from the credential store. Add the account again.")
    return _run(github.verify(tok) if service == "github" else notion.verify(tok))


DONE_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Switchboard</title>
<link rel="stylesheet" href="/static/linework/tokens.css"><link rel="stylesheet" href="/static/linework/bundle.css">
<style>body{{margin:0}} main{{max-width:560px;margin:0 auto;padding:var(--space-8) var(--space-4)}}</style></head>
<body><main class="lw-stack"><h1 class="lw-display">{title}</h1><p class="lw-lede">{body}</p>
<p><a class="lw-btn lw-btn-primary" href="{back}">Back to accounts</a></p></main></body></html>"""


def _esc(s: str) -> str:
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _copy(text: str) -> None:
    import subprocess
    if sys.platform == "darwin":
        subprocess.run(["pbcopy"], input=text.encode("utf-8"), check=True)
    elif sys.platform == "win32":
        subprocess.run(["clip"], input=text.encode("utf-16-le"), check=True)
    else:
        subprocess.run(["xclip", "-selection", "clipboard"], input=text.encode("utf-8"), check=True)


class Handler(BaseHTTPRequestHandler):
    server_version = "Switchboard"

    def log_message(self, fmt, *args):  # keep the console quiet
        pass

    # ----- helpers -----
    def _host_ok(self) -> bool:
        APP.last_seen = time.time()
        return self.headers.get("Host") in (f"127.0.0.1:{APP.port}", f"localhost:{APP.port}")

    def _key_ok(self) -> bool:
        return pysecrets.compare_digest(self.headers.get("X-Switchboard-Key", ""), APP.key)

    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj):
        self._send(code, json.dumps(obj).encode(), "application/json")

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if n > 200_000:
            raise ValueError("Too large.")
        raw = self.rfile.read(n) if n else b"{}"
        return json.loads(raw or b"{}")

    # ----- GET -----
    def do_GET(self):
        if not self._host_ok():
            return self._send(403, b"Forbidden", "text/plain")
        url = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(url.query)
        if url.path == "/":
            if q.get("k", [""])[0] != APP.key:
                return self._send(403, b"Open Switchboard accounts from its shortcut to get a fresh link.", "text/plain")
            html = (STATIC / "index.html").read_text(encoding="utf-8").replace("__SB_KEY__", APP.key)
            return self._send(200, html.encode(), TYPES[".html"])
        if url.path.startswith("/static/"):
            p = (STATIC / url.path[len("/static/"):]).resolve()
            if STATIC not in p.parents or not p.is_file():
                return self._send(404, b"Not found", "text/plain")
            return self._send(200, p.read_bytes(), TYPES.get(p.suffix, "application/octet-stream"))
        if url.path == "/oauth/google":
            return self._google_callback(q)
        if url.path == "/api/state":
            if not self._key_ok():
                return self._json(403, {"error": "Forbidden"})
            return self._json(200, state())
        return self._send(404, b"Not found", "text/plain")

    def _google_callback(self, q):
        back = f"/?k={APP.key}"
        st = q.get("state", [""])[0]
        pending = APP.pending.pop(st, None)
        if not pending:
            page = DONE_PAGE.format(title="That sign-in link expired", body="Start the Google sign-in again from the account page.", back=back)
            return self._send(400, page.encode(), TYPES[".html"])
        if "error" in q:
            page = DONE_PAGE.format(title="Sign-in was cancelled", body=_esc("Google said: " + q["error"][0]), back=back)
            return self._send(200, page.encode(), TYPES[".html"])
        try:
            refresh, email = google.finish_sign_in(q.get("code", [""])[0], pending)
            store.add("google", pending["label"], refresh, email)
        except Exception as e:
            page = DONE_PAGE.format(title="Sign-in didn't finish", body=_esc(str(e)), back=back)
            return self._send(200, page.encode(), TYPES[".html"])
        if APP.app_mode:  # the sign-in ran in the browser; the app window picks it up by itself
            page = DONE_PAGE.replace('<p><a class="lw-btn lw-btn-primary" href="{back}">Back to accounts</a></p>', "").format(
                title="Signed in", body=_esc(f"{pending['label']} is connected. Close this tab and go back to Switchboard."))
            return self._send(200, page.encode(), TYPES[".html"])
        self.send_response(303)
        self.send_header("Location", back + "&added=" + urllib.parse.quote(f"google:{pending['label']}"))
        self.send_header("Content-Length", "0")
        self.end_headers()

    # ----- POST -----
    def do_POST(self):
        if not self._host_ok() or not self._key_ok():
            return self._json(403, {"error": "Forbidden"})
        path = urllib.parse.urlparse(self.path).path
        try:
            body = self._body()
            if path == "/api/accounts":
                return self._json(200, {"account": add_token_account(body), "state": state()})
            if path == "/api/accounts/remove":
                store.remove(body["service"], body["label"])
                return self._json(200, {"state": state()})
            if path == "/api/accounts/test":
                return self._json(200, {"identity": test_account(body["service"], body["label"])})
            if path == "/api/google/client":
                cid, sec = store.parse_google_client_json(body.get("json", ""))
                store.set_google_client(cid, sec)
                return self._json(200, {"state": state()})
            if path == "/api/google/start":
                label = store.check_label(body.get("label", ""))
                url, pending = google.start_sign_in(APP.base() + "/oauth/google", body.get("hint") or None)
                pending["label"] = label
                APP.pending[pending["state"]] = pending
                return self._json(200, {"url": url})
            if path == "/api/google/bridge/new":
                # Reuse an unfinished setup's secret, so a script already pasted still matches after a restart.
                secret = store.secrets().get("google:bridge-pending") or pysecrets.token_urlsafe(32)
                store.secrets().set("google:bridge-pending", secret)
                return self._json(200, {"secret": secret, "script": google.bridge_script(secret)})
            if path == "/api/google/bridge/add":
                label = store.check_label(body.get("label", ""))
                url = (body.get("url") or "").strip()
                secret = body.get("secret") or store.secrets().get("google:bridge-pending") or ""
                if not secret:
                    raise ValueError("Choose Make my script first.")
                d = google.bridge_call(url, secret)
                info = json.dumps({"mode": "bridge", "url": url, "secret": secret})
                acct = store.add("google", label, info, d.get("email") or "Google account", {"via": "bridge"})
                google._access.pop(label, None)
                store.secrets().delete("google:bridge-pending")
                return self._json(200, {"account": acct, "state": state()})
            if path == "/api/claude/desktop":
                return self._json(200, {"written": claude_config.connect_desktop(), "state": state()})
            if path == "/api/claude/code":
                return self._json(200, {"output": claude_config.connect_code(), "state": state()})
            if path == "/api/profiles/save":
                profiles.save_profile(body.get("name", ""), body.get("title", ""), body.get("default", "off"),
                                      bool(body.get("send")), body.get("grants") or {})
                return self._json(200, {"state": state()})
            if path == "/api/profiles/delete":
                profiles.delete_profile(body.get("name", ""))
                return self._json(200, {"state": state()})
            if path == "/api/apps/connect":
                where = apps.connect(body.get("app", ""), body.get("profile", ""), body.get("folder"))
                return self._json(200, {"where": where, "state": state()})
            if path == "/api/apps/disconnect":
                apps.disconnect(body.get("app", ""), body.get("folder"))
                return self._json(200, {"state": state()})
            if path == "/api/activity":
                return self._json(200, {"items": profiles.read_log(int(body.get("limit") or 100), body.get("app") or None)})
            if path == "/api/pick-folder":
                return self._json(200, {"folder": _pick_folder()})
            if path == "/api/open":
                url = body.get("url", "")
                if not url.startswith(("https://", f"{APP.base()}/")):
                    raise ValueError("Only web links can be opened.")
                webbrowser.open(url)
                return self._json(200, {"ok": True})
            if path == "/api/copy":
                _copy(body.get("text", ""))
                return self._json(200, {"ok": True})
            if path.startswith("/api/update/"):
                return self._json(200, update_call(path[len("/api/update/"):], body.get("arg")))
            if path == "/api/quit":
                self._json(200, {"ok": True})
                if APP.on_quit:
                    threading.Thread(target=APP.on_quit, daemon=True).start()
                else:
                    threading.Thread(target=APP.server.shutdown, daemon=True).start()
                return
            return self._json(404, {"error": "Not found"})
        except Exception as e:
            return self._json(400, {"error": str(e)})


def start(port: int = 0) -> str:
    """Start the loopback server on a background thread and return the page link."""
    APP.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    APP.port = APP.server.server_address[1]
    threading.Thread(target=APP.server.serve_forever, daemon=True).start()
    return f"{APP.base()}/?k={APP.key}"


def stop() -> None:
    if APP.server:
        APP.server.shutdown()
        APP.server.server_close()


def run(open_browser: bool = True, port: int = 0) -> None:
    """Browser mode (`sb.py accounts`): the page opens in the default browser."""
    APP.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    APP.port = APP.server.server_address[1]
    link = f"{APP.base()}/?k={APP.key}"
    print(f"Switchboard accounts is open at {link}")
    print("Close this window, or press Done on the page, to stop it.")
    sys.stdout.flush()

    def idle_watch():  # stop on its own if the tab was closed without Done
        while True:
            time.sleep(30)
            if time.time() - APP.last_seen > IDLE_SECONDS:
                APP.server.shutdown()
                return

    threading.Thread(target=idle_watch, daemon=True).start()
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(link)).start()
    try:
        APP.server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        APP.server.server_close()
