"""GitHub, signed in with a personal access token per account."""
from __future__ import annotations

import base64

import httpx

API = "https://api.github.com"
UA = "Switchboard-local-connector"


def _headers(token: str) -> dict:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": UA,
    }


class GitHubError(Exception):
    pass


async def _get(token: str, path: str, params: dict | None = None, accept: str | None = None):
    headers = _headers(token)
    if accept:
        headers["Accept"] = accept
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.get(API + path, headers=headers, params=params)
    if r.status_code == 401:
        raise GitHubError("GitHub refused the token. It may have expired; add the account again.")
    if r.status_code == 403 and "SAML" in r.text:
        raise GitHubError("This organization uses SSO. On GitHub, open the token and choose Configure SSO, then Authorize.")
    if r.status_code >= 400:
        try:
            msg = r.json().get("message", r.text)
        except ValueError:
            msg = r.text
        raise GitHubError(f"GitHub said {r.status_code}: {msg[:300]}")
    return r


async def verify(token: str) -> str:
    r = await _get(token, "/user")
    return r.json()["login"]


async def search(token: str, query: str, kind: str, limit: int) -> list[dict]:
    kind = {"repos": "repositories", "repo": "repositories", "issue": "issues", "prs": "issues", "pulls": "issues"}.get(kind, kind)
    if kind not in ("repositories", "issues", "code"):
        raise GitHubError("kind must be repositories, issues or code.")
    r = await _get(token, f"/search/{kind}", {"q": query, "per_page": min(max(limit, 1), 50)})
    out = []
    for it in r.json().get("items", []):
        if kind == "repositories":
            out.append({
                "repo": it["full_name"], "private": it["private"], "description": it.get("description") or "",
                "updated": it.get("updated_at"), "url": it["html_url"],
            })
        elif kind == "issues":
            out.append({
                "repo": it["repository_url"].split("/repos/", 1)[-1], "number": it["number"],
                "type": "pull request" if "pull_request" in it else "issue", "title": it["title"],
                "state": it["state"], "author": (it.get("user") or {}).get("login"),
                "updated": it.get("updated_at"), "url": it["html_url"],
            })
        else:
            out.append({"repo": it["repository"]["full_name"], "path": it["path"], "url": it["html_url"]})
    return out


async def list_repos(token: str, limit: int) -> list[dict]:
    r = await _get(token, "/user/repos", {"sort": "updated", "per_page": min(max(limit, 1), 100),
                                          "affiliation": "owner,collaborator,organization_member"})
    return [{"repo": it["full_name"], "private": it["private"], "description": it.get("description") or "",
             "updated": it.get("updated_at"), "url": it["html_url"]} for it in r.json()]


async def get_file(token: str, repo: str, path: str, ref: str | None) -> dict:
    params = {"ref": ref} if ref else None
    r = await _get(token, f"/repos/{repo}/contents/{path.lstrip('/')}", params)
    d = r.json()
    if isinstance(d, list):
        return {"type": "folder", "entries": [{"name": e["name"], "type": e["type"], "path": e["path"]} for e in d]}
    if d.get("encoding") == "base64" and d.get("content") is not None:
        raw = base64.b64decode(d["content"])
    else:
        raw = (await _get(token, f"/repos/{repo}/contents/{path.lstrip('/')}", params,
                          accept="application/vnd.github.raw")).content
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return {"type": "file", "path": d.get("path"), "size": d.get("size"), "binary": True, "url": d.get("html_url")}
    return {"type": "file", "path": d.get("path"), "size": d.get("size"), "url": d.get("html_url"), "text": text}


async def get_issue(token: str, repo: str, number: int) -> dict:
    it = (await _get(token, f"/repos/{repo}/issues/{number}")).json()
    comments = (await _get(token, f"/repos/{repo}/issues/{number}/comments", {"per_page": 30})).json()
    out = {
        "repo": repo, "number": number, "type": "pull request" if "pull_request" in it else "issue",
        "title": it["title"], "state": it["state"], "author": (it.get("user") or {}).get("login"),
        "labels": [l["name"] for l in it.get("labels", [])], "url": it["html_url"], "body": it.get("body") or "",
        "comments": [{"author": (c.get("user") or {}).get("login"), "at": c["created_at"], "body": c.get("body") or ""}
                     for c in comments],
    }
    if out["type"] == "pull request":
        pr = (await _get(token, f"/repos/{repo}/pulls/{number}")).json()
        out.update({"base": pr["base"]["ref"], "head": pr["head"]["ref"], "merged": pr.get("merged"),
                    "changed_files": pr.get("changed_files"), "additions": pr.get("additions"),
                    "deletions": pr.get("deletions")})
    return out


async def api_get(token: str, path: str, params: dict | None) -> object:
    if not path.startswith("/") or "://" in path:
        raise GitHubError("Give an API path that starts with /, like /repos/owner/name/pulls.")
    return (await _get(token, path, params)).json()
