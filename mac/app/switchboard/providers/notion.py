"""Notion, signed in with an internal integration token per workspace."""
from __future__ import annotations

import re

import httpx

API = "https://api.notion.com/v1"
VERSION = "2022-06-28"


class NotionError(Exception):
    pass


def _headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}", "Notion-Version": VERSION, "Content-Type": "application/json"}


async def _req(token: str, method: str, path: str, **kw):
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.request(method, API + path, headers=_headers(token), **kw)
    if r.status_code == 401:
        raise NotionError("Notion refused the token. Check it in your Notion integration settings and add the account again.")
    if r.status_code == 404:
        raise NotionError("Not found. In Notion, open the page and use ... then Connections to give this integration access.")
    if r.status_code >= 400:
        try:
            msg = r.json().get("message", r.text)
        except ValueError:
            msg = r.text
        raise NotionError(f"Notion said {r.status_code}: {msg[:300]}")
    return r.json()


async def verify(token: str) -> str:
    me = await _req(token, "GET", "/users/me")
    bot = me.get("bot") or {}
    ws = bot.get("workspace_name")
    return ws or me.get("name") or "Notion workspace"


def _plain(rich: list) -> str:
    return "".join(t.get("plain_text", "") for t in rich or [])


def _title(obj: dict) -> str:
    if obj.get("object") == "database":
        return _plain(obj.get("title")) or "Untitled"
    for prop in (obj.get("properties") or {}).values():
        if prop.get("type") == "title":
            return _plain(prop.get("title")) or "Untitled"
    return "Untitled"


async def search(token: str, query: str, limit: int) -> list[dict]:
    d = await _req(token, "POST", "/search", json={"query": query, "page_size": min(max(limit, 1), 50)})
    return [{"id": o["id"], "type": o["object"], "title": _title(o), "edited": o.get("last_edited_time"),
             "url": o.get("url")} for o in d.get("results", [])]


_PREFIX = {
    "heading_1": "# ", "heading_2": "## ", "heading_3": "### ", "bulleted_list_item": "- ",
    "numbered_list_item": "1. ", "quote": "> ", "to_do": "- [ ] ", "toggle": "", "callout": "> ",
    "paragraph": "",
}


async def _blocks(token: str, block_id: str, depth: int, out: list[str], budget: list[int]):
    cursor = None
    while budget[0] > 0:
        params = {"page_size": 100}
        if cursor:
            params["start_cursor"] = cursor
        d = await _req(token, "GET", f"/blocks/{block_id}/children", params=params)
        for b in d.get("results", []):
            budget[0] -= 1
            t = b["type"]
            body = b.get(t) or {}
            pad = "  " * depth
            if t in _PREFIX:
                prefix = _PREFIX[t]
                if t == "to_do" and body.get("checked"):
                    prefix = "- [x] "
                out.append(pad + prefix + _plain(body.get("rich_text")))
            elif t == "code":
                out.append(f"{pad}```{body.get('language', '')}\n{_plain(body.get('rich_text'))}\n{pad}```")
            elif t == "child_page":
                out.append(f"{pad}[page: {body.get('title')}] id {b['id']}")
            elif t == "child_database":
                out.append(f"{pad}[database: {body.get('title')}] id {b['id']}")
            elif t == "divider":
                out.append(pad + "---")
            elif t in ("bookmark", "embed", "link_preview"):
                out.append(pad + (body.get("url") or ""))
            elif t in ("image", "file", "pdf", "video"):
                src = (body.get("external") or body.get("file") or {}).get("url", "")
                out.append(f"{pad}[{t}] {_plain(body.get('caption'))} {src}".rstrip())
            elif t == "table_row":
                out.append(pad + "| " + " | ".join(_plain(c) for c in body.get("cells", [])) + " |")
            if b.get("has_children") and t not in ("child_page", "child_database") and depth < 3:
                await _blocks(token, b["id"], depth + 1, out, budget)
        if not d.get("has_more"):
            break
        cursor = d.get("next_cursor")


def _prop_text(p: dict) -> str:
    t = p.get("type")
    v = p.get(t)
    if t in ("title", "rich_text"):
        return _plain(v)
    if t in ("select", "status"):
        return (v or {}).get("name", "")
    if t == "multi_select":
        return ", ".join(x["name"] for x in v or [])
    if t == "date":
        return (v or {}).get("start", "") or ""
    if t in ("number", "checkbox", "url", "email", "phone_number"):
        return "" if v is None else str(v)
    if t == "people":
        return ", ".join(x.get("name", "") for x in v or [])
    return ""


def normalize_id(page: str) -> str:
    m = re.search(r"([0-9a-f]{32})", page.replace("-", ""))
    if not m:
        raise NotionError("Give a Notion page id or link.")
    return m.group(1)


async def read_page(token: str, page: str) -> dict:
    pid = normalize_id(page)
    try:
        p = await _req(token, "GET", f"/pages/{pid}")
    except NotionError as e:
        if "Not found" not in str(e):
            raise
        db = await _req(token, "POST", f"/databases/{pid}/query", json={"page_size": 50})
        rows = []
        for r in db.get("results", []):
            props = {k: _prop_text(v) for k, v in (r.get("properties") or {}).items()}
            rows.append({"id": r["id"], "title": _title(r), "properties": props})
        return {"type": "database", "id": pid, "rows": rows}
    props = {k: _prop_text(v) for k, v in (p.get("properties") or {}).items() if v.get("type") != "title"}
    lines: list[str] = []
    await _blocks(token, pid, 0, lines, [800])
    return {"type": "page", "id": pid, "title": _title(p), "url": p.get("url"),
            "properties": {k: v for k, v in props.items() if v}, "text": "\n".join(lines)}
