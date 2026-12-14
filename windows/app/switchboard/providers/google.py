"""Google Drive, signed in with OAuth (Desktop app client, loopback redirect, PKCE).

Only the refresh token is stored (in the credential store). Access tokens live in
memory for their hour and are refreshed as needed.
"""
from __future__ import annotations

import base64
import hashlib
import json
import secrets as pysecrets
import time
import urllib.parse

import httpx

from .. import store

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
DRIVE = "https://www.googleapis.com/drive/v3"
SCOPES = ("openid email https://www.googleapis.com/auth/drive https://www.googleapis.com/auth/gmail.modify "
          "https://www.googleapis.com/auth/gmail.compose https://www.googleapis.com/auth/calendar")
UPLOAD = "https://www.googleapis.com/upload/drive/v3"

_access: dict[str, tuple[str, float]] = {}


class GoogleError(Exception):
    pass


# ---------- sign-in ----------

def start_sign_in(redirect_uri: str, login_hint: str | None = None) -> tuple[str, dict]:
    client = store.google_client()
    if not client:
        raise GoogleError("Add your Google client file first.")
    verifier = base64.urlsafe_b64encode(pysecrets.token_bytes(48)).rstrip(b"=").decode()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = pysecrets.token_urlsafe(24)
    params = {
        "client_id": client[0], "redirect_uri": redirect_uri, "response_type": "code", "scope": SCOPES,
        "access_type": "offline", "prompt": "consent select_account", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256",
    }
    if login_hint:
        params["login_hint"] = login_hint
    return AUTH_URL + "?" + urllib.parse.urlencode(params), {"state": state, "verifier": verifier,
                                                             "redirect_uri": redirect_uri}


def finish_sign_in(code: str, pending: dict) -> tuple[str, str]:
    """Returns (refresh_token, email)."""
    cid, csec = store.google_client()
    r = httpx.post(TOKEN_URL, data={
        "code": code, "client_id": cid, "client_secret": csec, "redirect_uri": pending["redirect_uri"],
        "grant_type": "authorization_code", "code_verifier": pending["verifier"],
    }, timeout=30)
    if r.status_code >= 400:
        raise GoogleError(f"Google didn't accept the sign-in: {r.text[:300]}")
    tok = r.json()
    refresh = tok.get("refresh_token")
    if not refresh:
        raise GoogleError("Google didn't return a long-lived token. Remove Switchboard from your Google account's third-party access, then sign in again.")
    me = httpx.get(USERINFO_URL, headers={"Authorization": f"Bearer {tok['access_token']}"}, timeout=30).json()
    return refresh, me.get("email", "Google account")


# ---------- tokens ----------

# ---------- Drive bridge (Apps Script in the person's own account; no Google Cloud client needed) ----------

def bridge_script(secret: str) -> str:
    from pathlib import Path
    tpl = (Path(__file__).resolve().parent.parent / "static" / "drive-bridge.gs").read_text(encoding="utf-8")
    return tpl.replace("__SECRET__", secret)


def _bridge_info(raw: str | None) -> dict | None:
    if raw and raw.startswith("{"):
        try:
            d = json.loads(raw)
            if d.get("mode") == "bridge":
                return d
        except ValueError:
            pass
    return None


def bridge_call(url: str, secret: str) -> dict:
    if not url.startswith("https://script.google.com/"):
        raise GoogleError("Paste the Web app URL from Deploy, which starts with https://script.google.com/.")
    r = httpx.post(url, json={"secret": secret}, follow_redirects=True, timeout=60)
    try:
        d = r.json()
    except ValueError:
        if "accounts.google.com" in str(r.url) or "ServiceLogin" in r.text[:5000]:
            raise GoogleError("Google asked for a sign-in, so the web app isn't open to Switchboard. "
                              "Deploy it again with Who has access set to Anyone.")
        raise GoogleError(f"The bridge didn't answer with JSON (HTTP {r.status_code}). Check the Web app URL.")
    if d.get("error"):
        raise GoogleError(f"The bridge said: {d['error']}. Make sure you pasted the script Switchboard showed, "
                          "then deployed a new version.")
    if not d.get("token"):
        raise GoogleError("The bridge didn't return a token. Run the authorize function once in the editor.")
    return d


async def _bridge_token(label: str, info: dict) -> str:
    import asyncio
    d = await asyncio.to_thread(bridge_call, info["url"], info["secret"])
    _access[label] = (d["token"], time.time() + int(d.get("expires_in", 3000)))
    return d["token"]


async def _token(label: str) -> str:
    cached = _access.get(label)
    if cached and cached[1] > time.time() + 60:
        return cached[0]
    raw = store.get_secret("google", label)
    info = _bridge_info(raw)
    if info:
        return await _bridge_token(label, info)
    refresh = raw
    client = store.google_client()
    if not refresh or not client:
        raise GoogleError(f"The Google account {label} isn't signed in. Open Switchboard accounts and sign in again.")
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.post(TOKEN_URL, data={"client_id": client[0], "client_secret": client[1],
                                          "refresh_token": refresh, "grant_type": "refresh_token"})
    if r.status_code >= 400:
        if "invalid_grant" in r.text:
            raise GoogleError(f"Google signed the {label} account out. Open Switchboard accounts and sign in again.")
        raise GoogleError(f"Google token refresh failed: {r.text[:200]}")
    d = r.json()
    _access[label] = (d["access_token"], time.time() + int(d.get("expires_in", 3600)))
    return d["access_token"]


async def _get(label: str, path: str, params: dict | None = None, raw: bool = False):
    tok = await _token(label)
    async with httpx.AsyncClient(timeout=60, follow_redirects=True) as c:
        r = await c.get(DRIVE + path, headers={"Authorization": f"Bearer {tok}"}, params=params)
    if r.status_code >= 400:
        try:
            msg = r.json()["error"]["message"]
        except Exception:
            msg = r.text[:300]
        raise GoogleError(f"Drive said {r.status_code}: {msg}")
    return r if raw else r.json()


async def _send(label: str, method: str, url: str, params: dict | None = None, json_body: dict | None = None,
                content: bytes | None = None, headers: dict | None = None) -> dict:
    tok = await _token(label)
    h = {"Authorization": f"Bearer {tok}", **(headers or {})}
    async with httpx.AsyncClient(timeout=120) as c:
        r = await c.request(method, url, headers=h, params=params, json=json_body, content=content)
    if r.status_code >= 400:
        try:
            msg = r.json()["error"]["message"]
        except Exception:
            msg = r.text[:300]
        if r.status_code == 403 and "insufficient" in msg.lower():
            msg += " (this account was signed in read-only; open Switchboard and sign it in again to allow writing)"
        raise GoogleError(f"Drive said {r.status_code}: {msg}")
    return r.json() if r.content else {}


async def verify(label: str) -> str:
    info = _bridge_info(store.get_secret("google", label))
    if info:
        import asyncio
        d = await asyncio.to_thread(bridge_call, info["url"], info["secret"])
        await _get(label, "/about", {"fields": "user(emailAddress)"})
        return d.get("email") or "Google account"
    tok = await _token(label)
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.get(USERINFO_URL, headers={"Authorization": f"Bearer {tok}"})
    return r.json().get("email", "Google account")


# ---------- Drive ----------

FIELDS = "files(id,name,mimeType,modifiedTime,webViewLink,owners(emailAddress),size)"
KINDS = {
    "application/vnd.google-apps.document": "Google Doc",
    "application/vnd.google-apps.spreadsheet": "Google Sheet",
    "application/vnd.google-apps.presentation": "Google Slides",
    "application/vnd.google-apps.folder": "folder",
    "application/pdf": "PDF",
}


def _shape(f: dict) -> dict:
    return {"id": f["id"], "name": f["name"], "kind": KINDS.get(f["mimeType"], f["mimeType"]),
            "modified": f.get("modifiedTime"), "owner": ((f.get("owners") or [{}])[0]).get("emailAddress"),
            "url": f.get("webViewLink")}


def _q(s: str) -> str:
    return s.replace("\\", "\\\\").replace("'", "\\'")


async def search(label: str, query: str, limit: int) -> list[dict]:
    q = f"(name contains '{_q(query)}' or fullText contains '{_q(query)}') and trashed = false"
    d = await _get(label, "/files", {"q": q, "pageSize": min(max(limit, 1), 50), "fields": FIELDS,
                                     "includeItemsFromAllDrives": "true", "supportsAllDrives": "true",
                                     "corpora": "allDrives"})
    return [_shape(f) for f in d.get("files", [])]


async def recent(label: str, limit: int) -> list[dict]:
    d = await _get(label, "/files", {"q": "trashed = false and mimeType != 'application/vnd.google-apps.folder'",
                                     "orderBy": "modifiedTime desc", "pageSize": min(max(limit, 1), 50),
                                     "fields": FIELDS, "includeItemsFromAllDrives": "true",
                                     "supportsAllDrives": "true", "corpora": "allDrives"})
    return [_shape(f) for f in d.get("files", [])]


async def list_folder(label: str, folder_id: str, limit: int) -> list[dict]:
    d = await _get(label, "/files", {"q": f"'{_q(folder_id)}' in parents and trashed = false",
                                     "pageSize": min(max(limit, 1), 100), "fields": FIELDS,
                                     "includeItemsFromAllDrives": "true", "supportsAllDrives": "true"})
    return [_shape(f) for f in d.get("files", [])]


EXPORTS = {
    "application/vnd.google-apps.document": ["text/markdown", "text/plain"],
    "application/vnd.google-apps.spreadsheet": ["text/csv"],
    "application/vnd.google-apps.presentation": ["text/plain"],
    "application/vnd.google-apps.drawing": ["image/svg+xml"],
}
TEXTY = ("text/", "application/json", "application/xml", "application/javascript", "application/x-yaml")


def file_id_from(value: str) -> str:
    value = value.strip()
    for marker in ("/d/", "id="):
        if marker in value:
            value = value.split(marker, 1)[1]
            break
    return value.split("/")[0].split("&")[0].split("?")[0]


async def read(label: str, file_ref: str, max_chars: int) -> dict:
    fid = file_id_from(file_ref)
    meta = await _get(label, f"/files/{fid}", {"fields": "id,name,mimeType,modifiedTime,webViewLink,size",
                                               "supportsAllDrives": "true"})
    mime = meta["mimeType"]
    out = {"id": fid, "name": meta["name"], "kind": KINDS.get(mime, mime), "url": meta.get("webViewLink")}
    text = None
    if mime in EXPORTS:
        last = None
        for target in EXPORTS[mime]:
            try:
                r = await _get(label, f"/files/{fid}/export", {"mimeType": target}, raw=True)
                text = r.text
                break
            except GoogleError as e:
                last = e
        if text is None:
            raise last
        if mime.endswith("spreadsheet"):
            out["note"] = "Only the first sheet is exported as CSV."
    elif mime.startswith(TEXTY):
        if int(meta.get("size") or 0) > 5_000_000:
            out["note"] = "The file is over 5 MB, so it wasn't downloaded."
        else:
            r = await _get(label, f"/files/{fid}", {"alt": "media", "supportsAllDrives": "true"}, raw=True)
            text = r.text
    elif mime == "application/pdf":
        text = await _pdf_text(label, fid, meta)
        if text is None:
            out["note"] = "PDF text needs the pypdf package, or the PDF has no text layer. Open the link instead."
    else:
        out["note"] = "This kind of file can't be read as text. Open the link instead."
    if text is not None:
        if len(text) > max_chars:
            out["truncated"] = True
            text = text[:max_chars]
        out["text"] = text
    return out


async def _pdf_text(label: str, fid: str, meta: dict) -> str | None:
    try:
        import io

        from pypdf import PdfReader
    except ImportError:
        return None
    if int(meta.get("size") or 0) > 20_000_000:
        return None
    r = await _get(label, f"/files/{fid}", {"alt": "media", "supportsAllDrives": "true"}, raw=True)
    reader = PdfReader(io.BytesIO(r.content))
    text = "\n\n".join((p.extract_text() or "") for p in reader.pages[:200]).strip()
    return text or None


# ---------- writing ----------

WFIELDS = "id,name,mimeType,modifiedTime,webViewLink,owners(emailAddress),parents"
CREATE_KINDS = {
    # kind: (Drive mimeType to create, mimeType of the content we upload)
    "doc": ("application/vnd.google-apps.document", "text/markdown"),
    "sheet": ("application/vnd.google-apps.spreadsheet", "text/csv"),
    "text": ("text/plain", "text/plain"),
    "markdown": ("text/markdown", "text/markdown"),
    "csv": ("text/csv", "text/csv"),
    "json": ("application/json", "application/json"),
    "html": ("text/html", "text/html"),
}
UPDATE_SOURCE = {
    "application/vnd.google-apps.document": "text/markdown",
    "application/vnd.google-apps.spreadsheet": "text/csv",
}


def _multipart(meta: dict, data: bytes, mime: str) -> tuple[bytes, dict]:
    import json as _json
    boundary = "sb" + pysecrets.token_hex(12)
    body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{_json.dumps(meta)}\r\n"
            f"--{boundary}\r\nContent-Type: {mime}\r\n\r\n").encode() + data + f"\r\n--{boundary}--".encode()
    return body, {"Content-Type": f"multipart/related; boundary={boundary}"}


async def create(label: str, name: str, kind: str, content: str, folder: str | None) -> dict:
    meta: dict = {"name": name}
    if folder:
        meta["parents"] = [file_id_from(folder)]
    params = {"fields": WFIELDS, "supportsAllDrives": "true"}
    if kind == "folder":
        meta["mimeType"] = "application/vnd.google-apps.folder"
        return _shape(await _send(label, "POST", DRIVE + "/files", params=params, json_body=meta))
    if kind not in CREATE_KINDS:
        raise GoogleError(f"kind must be one of: folder, {', '.join(CREATE_KINDS)}.")
    target, src = CREATE_KINDS[kind]
    meta["mimeType"] = target
    body, h = _multipart(meta, (content or "").encode("utf-8"), src)
    return _shape(await _send(label, "POST", UPLOAD + "/files", params={**params, "uploadType": "multipart"},
                              content=body, headers=h))


async def upload_local(label: str, path: str, name: str | None, folder: str | None, convert: bool) -> dict:
    import mimetypes
    import os
    p = os.path.expanduser(path)
    if not os.path.isfile(p):
        raise GoogleError(f"No file at {p}.")
    if os.path.getsize(p) > 50_000_000:
        raise GoogleError("Files over 50 MB aren't uploaded by Switchboard.")
    mime = mimetypes.guess_type(p)[0] or "application/octet-stream"
    meta: dict = {"name": name or os.path.basename(p)}
    if folder:
        meta["parents"] = [file_id_from(folder)]
    if convert:
        for src, g in (("text/markdown", "document"), ("text/plain", "document"), ("text/csv", "spreadsheet"),
                       ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", "document"),
                       ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "spreadsheet"),
                       ("application/vnd.openxmlformats-officedocument.presentationml.presentation", "presentation")):
            if mime == src:
                meta["mimeType"] = f"application/vnd.google-apps.{g}"
                if meta["name"].rsplit(".", 1)[-1].lower() in ("md", "txt", "csv", "docx", "xlsx", "pptx"):
                    meta["name"] = meta["name"].rsplit(".", 1)[0]
    with open(p, "rb") as f:
        data = f.read()
    body, h = _multipart(meta, data, mime)
    return _shape(await _send(label, "POST", UPLOAD + "/files",
                              params={"uploadType": "multipart", "fields": WFIELDS, "supportsAllDrives": "true"},
                              content=body, headers=h))


async def update_content(label: str, file_ref: str, content: str) -> dict:
    fid = file_id_from(file_ref)
    meta = await _get(label, f"/files/{fid}", {"fields": "mimeType,name", "supportsAllDrives": "true"})
    mime = meta["mimeType"]
    if mime.startswith("application/vnd.google-apps.") and mime not in UPDATE_SOURCE:
        raise GoogleError(f"Switchboard can replace the text of Docs, Sheets and text files, not a {KINDS.get(mime, mime)}.")
    src = UPDATE_SOURCE.get(mime, mime if mime.startswith(TEXTY) else "text/plain")
    return _shape(await _send(label, "PATCH", f"{UPLOAD}/files/{fid}",
                              params={"uploadType": "media", "fields": WFIELDS, "supportsAllDrives": "true"},
                              content=(content or "").encode("utf-8"), headers={"Content-Type": src}))


async def rename_move(label: str, file_ref: str, new_name: str | None, to_folder: str | None) -> dict:
    fid = file_id_from(file_ref)
    params = {"fields": WFIELDS, "supportsAllDrives": "true"}
    if to_folder:
        cur = await _get(label, f"/files/{fid}", {"fields": "parents", "supportsAllDrives": "true"})
        params["addParents"] = file_id_from(to_folder)
        if cur.get("parents"):
            params["removeParents"] = ",".join(cur["parents"])
    body = {"name": new_name} if new_name else {}
    return _shape(await _send(label, "PATCH", f"{DRIVE}/files/{fid}", params=params, json_body=body))


async def trash(label: str, file_ref: str) -> dict:
    fid = file_id_from(file_ref)
    return _shape(await _send(label, "PATCH", f"{DRIVE}/files/{fid}",
                              params={"fields": WFIELDS, "supportsAllDrives": "true"}, json_body={"trashed": True}))
