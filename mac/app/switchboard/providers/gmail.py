"""Gmail, through the same Google sign-in as Drive (bridge or OAuth client).

Uses the Gmail REST API with the account's access token. Nothing is stored except
what the Google provider already keeps.
"""
from __future__ import annotations

import asyncio
import base64
import html as htmllib
import re
from email.message import EmailMessage
from email.utils import getaddresses

import httpx

from .. import store
from . import google

API = "https://gmail.googleapis.com/gmail/v1/users/me"


class GmailError(Exception):
    pass


async def _call(label: str, method: str, path: str, params: dict | None = None, body: dict | None = None) -> dict:
    tok = await google._token(label)
    async with httpx.AsyncClient(timeout=60) as c:
        r = await c.request(method, API + path, headers={"Authorization": f"Bearer {tok}"}, params=params, json=body)
    if r.status_code >= 400:
        try:
            msg = r.json()["error"]["message"]
        except Exception:
            msg = r.text[:300]
        if r.status_code == 403 and ("insufficient" in msg.lower() or "scope" in msg.lower()):
            msg += (" (this Google account wasn't given Gmail access. Update its bridge script from the Switchboard "
                    "window, run authorize, Allow, and deploy a new version)")
        raise GmailError(f"Gmail said {r.status_code}: {msg}")
    return r.json() if r.content else {}


def _headers(msg: dict) -> dict:
    return {h["name"].lower(): h["value"] for h in (msg.get("payload") or {}).get("headers", [])}


def _who(label: str) -> str:
    return ((store.find("google", label) or {}).get("identity") or "").strip()


def _summary(msg: dict, label: str = "") -> dict:
    h = _headers(msg)
    who = _who(label) if label else ""
    return {"id": msg["id"], "thread_id": msg.get("threadId"), "from": h.get("from"), "to": h.get("to"),
            "subject": h.get("subject"), "date": h.get("date"), "snippet": htmllib.unescape(msg.get("snippet", "")),
            "labels": msg.get("labelIds", []),
            "url": f"https://mail.google.com/mail/?authuser={who}#all/{msg.get('threadId')}"}


def _decode(data: str) -> str:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", "replace")


def _html_to_text(s: str) -> str:
    s = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", "", s)
    s = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</tr>", "\n", s)
    s = re.sub(r"<[^>]+>", "", s)
    return re.sub(r"\n{3,}", "\n\n", htmllib.unescape(s)).strip()


def _body(payload: dict) -> tuple[str, list[dict]]:
    plain, html, files = [], [], []

    def walk(p):
        mime = p.get("mimeType", "")
        data = (p.get("body") or {}).get("data")
        if p.get("filename"):
            files.append({"name": p["filename"], "type": mime, "size": (p.get("body") or {}).get("size")})
        elif mime == "text/plain" and data:
            plain.append(_decode(data))
        elif mime == "text/html" and data:
            html.append(_decode(data))
        for part in p.get("parts") or []:
            walk(part)

    walk(payload or {})
    text = "\n".join(plain).strip() or _html_to_text("\n".join(html))
    return text, files


async def search(label: str, query: str, limit: int) -> list[dict]:
    d = await _call(label, "GET", "/messages", {"q": query, "maxResults": min(max(limit, 1), 50)})
    ids = [m["id"] for m in d.get("messages", [])]
    msgs = await asyncio.gather(*(_call(label, "GET", f"/messages/{i}", {
        "format": "metadata", "metadataHeaders": ["From", "To", "Subject", "Date"]}) for i in ids))
    return [_summary(m, label) for m in msgs]


async def read_thread(label: str, thread_id: str, max_chars: int) -> dict:
    t = await _call(label, "GET", f"/threads/{thread_id.strip()}", {"format": "full"})
    out, used = [], 0
    for m in t.get("messages", []):
        s = _summary(m, label)
        text, files = _body(m.get("payload"))
        room = max(max_chars - used, 0)
        s["body"] = text[:room] + ("\n... (cut)" if len(text) > room else "")
        used += len(s["body"])
        if files:
            s["attachments"] = files
        s.pop("snippet", None)
        out.append(s)
    return {"thread_id": t.get("id"), "messages": out}


async def labels(label: str) -> list[dict]:
    d = await _call(label, "GET", "/labels")
    return [{"id": l["id"], "name": l["name"], "type": l.get("type")} for l in d.get("labels", [])]


async def _label_ids(label: str, names: list[str]) -> list[str]:
    if not names:
        return []
    known = {l["name"].lower(): l["id"] for l in await labels(label)}
    known.update({l.lower(): l for l in ("INBOX", "UNREAD", "STARRED", "IMPORTANT", "SPAM", "TRASH")})
    ids = []
    for n in names:
        lid = known.get(n.strip().lower())
        if not lid:
            created = await _call(label, "POST", "/labels", body={"name": n.strip()})
            lid = created["id"]
        ids.append(lid)
    return ids


async def modify_thread(label: str, thread_id: str, add: list[str], remove: list[str]) -> dict:
    body = {"addLabelIds": await _label_ids(label, add), "removeLabelIds": await _label_ids(label, remove)}
    t = await _call(label, "POST", f"/threads/{thread_id.strip()}/modify", body=body)
    return {"thread_id": t.get("id"), "added": add, "removed": remove}


async def create_draft(label: str, to: str, subject: str, body: str, cc: str | None, bcc: str | None,
                       reply_to_thread: str | None) -> dict:
    msg = EmailMessage()
    me = _who(label)
    if me:
        msg["From"] = me
    thread_id = None
    if reply_to_thread:
        t = await _call(label, "GET", f"/threads/{reply_to_thread.strip()}",
                        {"format": "metadata", "metadataHeaders": ["Message-ID", "References", "Subject", "From", "Reply-To"]})
        last = _headers(t["messages"][-1])
        thread_id = t["id"]
        mid = last.get("message-id")
        if mid:
            msg["In-Reply-To"] = mid
            msg["References"] = (last.get("references", "") + " " + mid).strip()
        if not subject:
            s = last.get("subject", "")
            subject = s if s.lower().startswith("re:") else f"Re: {s}"
        if not to:
            to = last.get("reply-to") or last.get("from") or ""
    if not to:
        raise GmailError("Say who the email is to.")
    for field, val in (("To", to), ("Cc", cc), ("Bcc", bcc)):
        if val:
            addrs = [a for _, a in getaddresses([val]) if "@" in a]
            if not addrs:
                raise GmailError(f"{field} has no email address in it: {val}")
            msg[field] = val
    msg["Subject"] = subject or "(no subject)"
    msg.set_content(body or "")
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    payload = {"message": {"raw": raw}}
    if thread_id:
        payload["message"]["threadId"] = thread_id
    d = await _call(label, "POST", "/drafts", body=payload)
    return {"draft_id": d["id"], "thread_id": (d.get("message") or {}).get("threadId"), "to": to,
            "subject": msg["Subject"], "url": f"https://mail.google.com/mail/?authuser={_who(label)}#drafts"}


async def send_draft(label: str, draft_id: str) -> dict:
    d = await _call(label, "POST", "/drafts/send", body={"id": draft_id.strip()})
    return {"sent_message_id": d.get("id"), "thread_id": d.get("threadId")}
