"""The MCP server Claude talks to (stdio). Every tool takes an `account` label."""
from __future__ import annotations

import asyncio
import json
import logging
import sys

import contextvars
import functools
import os

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from . import __version__, profiles, store
from .providers import gcalendar, github, gmail, google, notion

logging.basicConfig(stream=sys.stderr, level=logging.WARNING)

INSTRUCTIONS = """Switchboard gives you several accounts per service (for example a work and a personal
GitHub). Call list_accounts to see the labels. Search tools default to account="all" and label every
result with the account it came from. Tools that read one item need the account label it came from.
GitHub and Notion are read-only. Google Drive can also write: create files and folders, upload a
local file, replace a file's text, rename or move, and move to trash. Gmail (same Google accounts) can
search and read mail, label or archive threads, create drafts, and send a draft. Show the person a draft
and get their yes before gmail_send_draft. Google Calendar (same accounts) can list calendars and events,
create, change or delete events, and answer invitations. Anything that emails other people (adding guests
with notify_guests, answering an invite, deleting a meeting with guests) needs the person's yes first.
Say which account to write to."""

mcp = MCPServer("switchboard", title="Switchboard", version=__version__, instructions=INSTRUCTIONS)
RO = ToolAnnotations(readOnlyHint=True, openWorldHint=True)
RW = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=True)
RW_DESTRUCTIVE = ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=True)
MAX_CHARS = 60_000


PROFILE = os.environ.get("SWITCHBOARD_PROFILE") or profiles.DEFAULT
APP_ID = os.environ.get("SWITCHBOARD_APP") or "unknown"

WRITE_TOOLS = {"drive_create_file", "drive_upload_file", "drive_update_file", "drive_rename_move", "drive_trash_file",
               "gmail_modify_thread", "gmail_create_draft", "gmail_send_draft", "calendar_create_event",
               "calendar_update_event", "calendar_respond", "calendar_delete_event"}
SEND_TOOLS = {"gmail_send_draft", "calendar_respond"}  # plus calendar tools when notify_guests=True
SERVICE_OF = {"github": "github", "drive": "google", "gmail": "google", "calendar": "google", "notion": "notion"}

_need = contextvars.ContextVar("need", default="read")


def _prof() -> dict:
    return profiles.get(PROFILE)


def _gate(name: str, kw: dict) -> None:
    _need.set("write" if name in WRITE_TOOLS else "read")
    if name in SEND_TOOLS or kw.get("notify_guests"):
        if not _prof().get("send"):
            what = "email guests" if kw.get("notify_guests") else "send or answer on the person's behalf"
            raise ValueError(f"This app's Switchboard profile ({PROFILE}) isn't allowed to {what}. "
                             "Do it without notifying, or ask the person to change the profile in the Switchboard window.")


def safe(fn):
    """Check the app's profile, log the call, and turn our own errors into messages Claude can read and act on."""
    name = fn.__name__

    def _log(kw, ok, note=""):
        profiles.log(APP_ID, PROFILE, name, kw.get("account"), ok, note)
    if asyncio.iscoroutinefunction(fn):
        @functools.wraps(fn)
        async def wrapper(*a, **kw):
            try:
                _gate(name, kw)
                out = await fn(*a, **kw)
                _log(kw, True)
                return out
            except ToolError as e:
                _log(kw, False, str(e))
                raise
            except Exception as e:
                _log(kw, False, str(e))
                raise ToolError(str(e) or type(e).__name__) from e
    else:
        @functools.wraps(fn)
        def wrapper(*a, **kw):
            try:
                _gate(name, kw)
                out = fn(*a, **kw)
                _log(kw, True)
                return out
            except ToolError as e:
                _log(kw, False, str(e))
                raise
            except Exception as e:
                _log(kw, False, str(e))
                raise ToolError(str(e) or type(e).__name__) from e
    return wrapper


def _dump(obj) -> str:
    text = json.dumps(obj, indent=1, ensure_ascii=False, default=str)
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS] + "\n... (cut to fit; ask for something narrower)"
    return text


def _labels(service: str, need: str = "read") -> list[str]:
    prof = _prof()
    return [a["label"] for a in store.accounts(service) if profiles.allowed(prof, service, a["label"], need)]


def _pick(service: str, account: str) -> list[str]:
    need = _need.get()
    labels = _labels(service, need)
    if need == "write":
        readable = _labels(service, "read")
        want = (account or "all").strip().lower()
        if not labels and readable:
            raise ValueError(f"This app's Switchboard profile ({PROFILE}) can only read {store.SERVICE_NAMES[service]}. "
                             "Ask the person to allow writing in the Switchboard window if they want this.")
        if want in readable and want not in labels:
            raise ValueError(f"This app's Switchboard profile ({PROFILE}) can only read the {want} "
                             f"{store.SERVICE_NAMES[service]} account. Writable: {', '.join(labels) or 'none'}.")
    if not labels and store.accounts(service):
        raise ValueError(f"This app's Switchboard profile ({PROFILE}) gives it no {store.SERVICE_NAMES[service]} accounts.")
    if not labels:
        raise ValueError(f"No {store.SERVICE_NAMES[service]} accounts are added yet. "
                         "Ask the person to open Switchboard accounts and add one.")
    account = (account or "all").strip().lower()
    if account in ("all", "*", ""):
        return labels
    if account not in labels:
        raise ValueError(f"No {store.SERVICE_NAMES[service]} account called {account}. Choose from: {', '.join(labels)}.")
    return [account]


def _one(service: str, account: str) -> str:
    picked = _pick(service, account)
    if len(picked) > 1:
        raise ValueError(f"Say which account this item is in: {', '.join(picked)}.")
    return picked[0]


def _token(service: str, label: str) -> str:
    tok = store.get_secret(service, label)
    if not tok:
        raise ValueError(f"The {label} {store.SERVICE_NAMES[service]} token is missing. Add the account again.")
    return tok


async def _fan_out(service: str, account: str, fn) -> str:
    labels = _pick(service, account)

    async def run(label):
        try:
            return label, await fn(label), None
        except Exception as e:  # report per account, keep the others
            return label, None, str(e)

    results = await asyncio.gather(*(run(l) for l in labels))
    out = []
    for label, items, err in results:
        acct = store.find(service, label) or {}
        block = {"account": label, "signed_in_as": acct.get("identity")}
        if err:
            block["error"] = err
        else:
            block["results"] = items
        out.append(block)
    return _dump(out)


# ---------- accounts ----------

@mcp.tool(annotations=RO)
@safe
def list_accounts() -> str:
    """List every connected account by service, with the label to pass as `account` and who it signs in as."""
    prof = _prof()
    by = {}
    for a in store.accounts():
        lv = profiles.level(prof, a["service"], a["label"])
        if lv == "off":
            continue
        by.setdefault(store.SERVICE_NAMES[a["service"]], []).append(
            {"account": a["label"], "signed_in_as": a["identity"], "access": lv})
    if not by:
        return ("This app's Switchboard profile gives it no accounts. Ask the person to add accounts or change "
                "the profile in the Switchboard window.")
    by["_profile"] = {"name": prof["name"], "can_send": bool(prof.get("send"))}
    return _dump(by)


# ---------- GitHub ----------

@mcp.tool(annotations=RO)
@safe
async def github_search(query: str, kind: str = "issues", account: str = "all", limit: int = 10) -> str:
    """Search GitHub with GitHub search syntax.

    kind: "issues" (issues and pull requests, e.g. "is:pr is:open author:@me"), "repositories", or "code".
    account: an account label from list_accounts, or "all" (default) to search every GitHub account.
    """
    return await _fan_out("github", account, lambda l: github.search(_token("github", l), query, kind, limit))


@mcp.tool(annotations=RO)
@safe
async def github_list_repos(account: str = "all", limit: int = 30) -> str:
    """List repositories each GitHub account can see, most recently updated first."""
    return await _fan_out("github", account, lambda l: github.list_repos(_token("github", l), limit))


@mcp.tool(annotations=RO)
@safe
async def github_get_file(account: str, repo: str, path: str, ref: str | None = None) -> str:
    """Read a file (or list a folder) from a repository. repo is "owner/name"; ref is a branch, tag or commit."""
    label = _one("github", account)
    return _dump(await github.get_file(_token("github", label), repo, path, ref))


@mcp.tool(annotations=RO)
@safe
async def github_get_issue(account: str, repo: str, number: int) -> str:
    """Read an issue or pull request with its comments. repo is "owner/name"."""
    label = _one("github", account)
    return _dump(await github.get_issue(_token("github", label), repo, number))


@mcp.tool(annotations=RO)
@safe
async def github_api_get(account: str, path: str, params: dict | None = None) -> str:
    """Make any read-only GET call to the GitHub REST API, e.g. path="/repos/owner/name/pulls" or "/notifications"."""
    label = _one("github", account)
    return _dump(await github.api_get(_token("github", label), path, params))


# ---------- Google Drive ----------

@mcp.tool(annotations=RO)
@safe
async def drive_search(query: str, account: str = "all", limit: int = 10) -> str:
    """Search Google Drive file names and contents (including shared drives).

    account: a Google account label from list_accounts, or "all" (default).
    """
    return await _fan_out("google", account, lambda l: google.search(l, query, limit))


@mcp.tool(annotations=RO)
@safe
async def drive_recent(account: str = "all", limit: int = 10) -> str:
    """List the most recently modified Drive files for each Google account."""
    return await _fan_out("google", account, lambda l: google.recent(l, limit))


@mcp.tool(annotations=RO)
@safe
async def drive_list_folder(account: str, folder_id: str, limit: int = 50) -> str:
    """List what is inside a Drive folder. folder_id may be an id or a folder link."""
    label = _one("google", account)
    return _dump(await google.list_folder(label, google.file_id_from(folder_id), limit))


@mcp.tool(annotations=RO)
@safe
async def drive_read_file(account: str, file: str) -> str:
    """Read a Drive file as text. Docs come back as Markdown, Sheets as CSV (first sheet), Slides as text.

    file may be a file id or a Drive/Docs link.
    """
    label = _one("google", account)
    return _dump(await google.read(label, file, MAX_CHARS - 2000))


@mcp.tool(annotations=RW)
@safe
async def drive_create_file(account: str, name: str, kind: str = "doc", content: str = "", folder: str | None = None) -> str:
    """Create a file or folder in one Google account's Drive.

    kind: "doc" (Google Doc; content is Markdown), "sheet" (Google Sheet; content is CSV), "folder",
    or a plain file: "text", "markdown", "csv", "json", "html".
    folder: a folder id or link to create it in; omit for My Drive.
    """
    label = _one("google", account)
    return _dump(await google.create(label, name, kind.strip().lower(), content, folder))


@mcp.tool(annotations=RW)
@safe
async def drive_upload_file(account: str, path: str, name: str | None = None, folder: str | None = None,
                            convert: bool = False) -> str:
    """Upload a file from this computer to Drive. path is a local path (~ allowed).

    convert: true turns .md/.txt/.docx into a Google Doc, .csv/.xlsx into a Sheet, .pptx into Slides.
    """
    label = _one("google", account)
    return _dump(await google.upload_local(label, path, name, folder, convert))


@mcp.tool(annotations=RW_DESTRUCTIVE)
@safe
async def drive_update_file(account: str, file: str, content: str) -> str:
    """Replace the whole content of a Drive file. Google Docs take Markdown, Sheets take CSV (first sheet),
    text files take text. Read the file first if you only mean to change part of it. Drive keeps earlier versions.
    """
    label = _one("google", account)
    return _dump(await google.update_content(label, file, content))


@mcp.tool(annotations=RW)
@safe
async def drive_rename_move(account: str, file: str, new_name: str | None = None, to_folder: str | None = None) -> str:
    """Rename a Drive file or folder, and/or move it into another folder (id or link)."""
    label = _one("google", account)
    if not new_name and not to_folder:
        raise ValueError("Give new_name, to_folder, or both.")
    return _dump(await google.rename_move(label, file, new_name, to_folder))


@mcp.tool(annotations=RW_DESTRUCTIVE)
@safe
async def drive_trash_file(account: str, file: str) -> str:
    """Move a Drive file or folder to the trash (it can be restored from Drive's Trash for 30 days)."""
    label = _one("google", account)
    return _dump(await google.trash(label, file))


# ---------- Gmail (same Google accounts as Drive) ----------

@mcp.tool(annotations=RO)
@safe
async def gmail_search(query: str, account: str = "all", limit: int = 10) -> str:
    """Search Gmail with Gmail search syntax (e.g. "from:alice is:unread newer_than:7d", "subject:invoice").

    account: a Google account label from list_accounts, or "all" (default). Returns sender, subject, date,
    snippet and thread_id for each message.
    """
    return await _fan_out("google", account, lambda l: gmail.search(l, query, limit))


@mcp.tool(annotations=RO)
@safe
async def gmail_read_thread(account: str, thread_id: str) -> str:
    """Read a whole Gmail thread as text, oldest message first, with attachment names."""
    label = _one("google", account)
    return _dump(await gmail.read_thread(label, thread_id, MAX_CHARS - 4000))


@mcp.tool(annotations=RO)
@safe
async def gmail_list_labels(account: str) -> str:
    """List the Gmail labels of one Google account."""
    label = _one("google", account)
    return _dump(await gmail.labels(label))


@mcp.tool(annotations=RW)
@safe
async def gmail_modify_thread(account: str, thread_id: str, add_labels: list[str] | None = None,
                              remove_labels: list[str] | None = None) -> str:
    """Add or remove labels on a thread. Archive = remove "INBOX"; mark read = remove "UNREAD";
    star = add "STARRED". A label name that doesn't exist yet is created.
    """
    label = _one("google", account)
    return _dump(await gmail.modify_thread(label, thread_id, add_labels or [], remove_labels or []))


@mcp.tool(annotations=RW)
@safe
async def gmail_create_draft(account: str, body: str, to: str = "", subject: str = "", cc: str | None = None,
                             bcc: str | None = None, reply_to_thread: str | None = None) -> str:
    """Save an email as a draft in that account's Gmail (nothing is sent).

    reply_to_thread: a thread_id to reply in; then to and subject default to the reply. body is plain text.
    """
    label = _one("google", account)
    return _dump(await gmail.create_draft(label, to, subject, body, cc, bcc, reply_to_thread))


@mcp.tool(annotations=RW_DESTRUCTIVE)
@safe
async def gmail_send_draft(account: str, draft_id: str) -> str:
    """Send a draft made with gmail_create_draft. Only after the person has seen the draft and said to send it."""
    label = _one("google", account)
    return _dump(await gmail.send_draft(label, draft_id))


# ---------- Google Calendar (same Google accounts) ----------

@mcp.tool(annotations=RO)
@safe
async def calendar_list_calendars(account: str = "all") -> str:
    """List the calendars each Google account can see (its own, shared and subscribed), with their ids."""
    return await _fan_out("google", account, lambda l: gcalendar.calendars(l))


@mcp.tool(annotations=RO)
@safe
async def calendar_events(account: str = "all", start: str | None = None, end: str | None = None,
                          query: str | None = None, calendar: str | None = None, limit: int = 50) -> str:
    """List events in a time window, soonest first. Repeating events are expanded.

    start/end: ISO date or date-time (e.g. "2026-12-15" or "2026-12-15T09:00"); default today to 7 days on,
    in the Mac's time zone. query: free text matched against title, description, place and guests.
    calendar: a calendar id from calendar_list_calendars (default the account's main calendar).
    """
    return await _fan_out("google", account, lambda l: gcalendar.events(l, start, end, query, calendar, limit))


@mcp.tool(annotations=RO)
@safe
async def calendar_get_event(account: str, event_id: str, calendar: str | None = None) -> str:
    """Read one event in full: description, guests and their answers, Meet link, repeat rule."""
    label = _one("google", account)
    return _dump(await gcalendar.get_event(label, event_id, calendar))


@mcp.tool(annotations=RW)
@safe
async def calendar_create_event(account: str, title: str, start: str, end: str | None = None,
                                description: str | None = None, location: str | None = None,
                                attendees: list[str] | None = None, add_meet: bool = False,
                                notify_guests: bool = False, calendar: str | None = None) -> str:
    """Create an event. start/end: "2026-12-15" for all day, or a date-time like "2026-12-15T15:00"
    (Mac's time zone unless an offset is given). end defaults to one hour later (or one day for all day).

    attendees: guest emails. notify_guests=True emails them the invite; get the person's yes first.
    add_meet=True adds a Google Meet link.
    """
    label = _one("google", account)
    return _dump(await gcalendar.create_event(label, title, start, end, calendar, description, location,
                                              attendees, add_meet, notify_guests))


@mcp.tool(annotations=RW)
@safe
async def calendar_update_event(account: str, event_id: str, title: str | None = None, start: str | None = None,
                                end: str | None = None, description: str | None = None,
                                location: str | None = None, attendees: list[str] | None = None,
                                notify_guests: bool = False, calendar: str | None = None) -> str:
    """Change an event. Only the fields given change; attendees replaces the whole guest list.
    notify_guests=True emails guests about the change; get the person's yes first.
    """
    label = _one("google", account)
    return _dump(await gcalendar.update_event(label, event_id, calendar, title, start, end, description,
                                              location, attendees, notify_guests))


@mcp.tool(annotations=RW)
@safe
async def calendar_respond(account: str, event_id: str, response: str, calendar: str | None = None) -> str:
    """Answer an invitation: response is "yes", "no" or "maybe". The organizer is told, so get the person's yes first."""
    label = _one("google", account)
    return _dump(await gcalendar.respond(label, event_id, calendar, response))


@mcp.tool(annotations=RW_DESTRUCTIVE)
@safe
async def calendar_delete_event(account: str, event_id: str, notify_guests: bool = False,
                                calendar: str | None = None) -> str:
    """Delete an event. Confirm with the person first. notify_guests=True emails guests that it's cancelled."""
    label = _one("google", account)
    return _dump(await gcalendar.delete_event(label, event_id, calendar, notify_guests))


# ---------- Notion ----------

@mcp.tool(annotations=RO)
@safe
async def notion_search(query: str, account: str = "all", limit: int = 10) -> str:
    """Search Notion pages and databases shared with the integration in each workspace."""
    return await _fan_out("notion", account, lambda l: notion.search(_token("notion", l), query, limit))


@mcp.tool(annotations=RO)
@safe
async def notion_read_page(account: str, page: str) -> str:
    """Read a Notion page as text (or a database's rows). page may be an id or a Notion link."""
    label = _one("notion", account)
    return _dump(await notion.read_page(_token("notion", label), page))


def _trim_tools() -> None:
    """Hide tools this app's profile can never use, so the AI isn't offered them."""
    prof = _prof()
    if prof["name"] == profiles.DEFAULT:
        return
    for tool in list(_TOOL_NAMES):
        service = SERVICE_OF.get(tool.split("_", 1)[0])
        if not service:
            continue
        need = "write" if tool in WRITE_TOOLS else "read"
        visible = [a for a in store.accounts(service) if profiles.allowed(prof, service, a["label"], need)]
        if not visible or (tool in SEND_TOOLS and not prof.get("send")):
            try:
                mcp.remove_tool(tool)
            except Exception:
                pass


_TOOL_NAMES = sorted(WRITE_TOOLS | {n for n in dir() if n.split("_", 1)[0] in SERVICE_OF and callable(globals()[n])})


def run() -> None:
    _trim_tools()
    mcp.run("stdio")
