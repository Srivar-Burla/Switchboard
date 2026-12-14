"""Google Calendar, through the same Google sign-in as Drive and Gmail (bridge or OAuth client).

Uses the Calendar v3 REST API with the account's access token. Nothing new is stored.
"""
from __future__ import annotations

import datetime as dt
import uuid

import httpx

from . import google

API = "https://www.googleapis.com/calendar/v3"


class CalendarError(Exception):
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
        low = msg.lower()
        if r.status_code == 403 and ("insufficient" in low or "scope" in low):
            msg += (" (this Google account wasn't given Calendar access. Update its bridge script from the Switchboard "
                    "window, run authorize, Allow, and deploy a new version)")
        elif r.status_code == 403 and ("has not been used" in low or "disabled" in low):
            msg += (" (in the bridge script, choose + next to Services, pick Google Calendar API and choose Add, "
                    "then try again in a minute)")
        raise CalendarError(f"Calendar said {r.status_code}: {msg}")
    return r.json() if r.content else {}


def _cal(calendar: str | None) -> str:
    from urllib.parse import quote
    return quote(calendar or "primary", safe="")


def _when(v: str | None) -> dict | None:
    """'2026-12-15' -> all-day; an ISO date-time -> timed (local zone if none given)."""
    if not v:
        return None
    v = v.strip()
    if len(v) == 10:
        return {"date": v}
    t = dt.datetime.fromisoformat(v.replace("Z", "+00:00"))
    if t.tzinfo is None:
        t = t.astimezone()
    return {"dateTime": t.isoformat()}


def _rfc(v: str | None, default: dt.datetime) -> str:
    if not v:
        t = default
    elif len(v.strip()) == 10:
        t = dt.datetime.fromisoformat(v.strip()).astimezone()
    else:
        t = dt.datetime.fromisoformat(v.strip().replace("Z", "+00:00"))
        if t.tzinfo is None:
            t = t.astimezone()
    return t.isoformat()


def _event(e: dict, calendar: str = "primary") -> dict:
    s, en = e.get("start") or {}, e.get("end") or {}
    out = {
        "id": e.get("id"), "calendar": calendar, "title": e.get("summary"), "status": e.get("status"),
        "start": s.get("dateTime") or s.get("date"), "end": en.get("dateTime") or en.get("date"),
        "all_day": "date" in s, "location": e.get("location"), "url": e.get("htmlLink"),
        "organizer": (e.get("organizer") or {}).get("email"),
    }
    if e.get("hangoutLink"):
        out["meet"] = e["hangoutLink"]
    att = e.get("attendees") or []
    if att:
        out["attendees"] = [{"email": a.get("email"), "response": a.get("responseStatus"), **({"you": True} if a.get("self") else {})}
                            for a in att]
        me = next((a for a in att if a.get("self")), None)
        if me:
            out["your_response"] = me.get("responseStatus")
    if e.get("recurringEventId"):
        out["recurring_event_id"] = e["recurringEventId"]
    return out


async def calendars(label: str) -> list[dict]:
    d = await _call(label, "GET", "/users/me/calendarList", {"maxResults": 250})
    return [{"id": c["id"], "name": c.get("summaryOverride") or c.get("summary"), "primary": bool(c.get("primary")),
             "access": c.get("accessRole"), "time_zone": c.get("timeZone")} for c in d.get("items", [])]


async def events(label: str, start: str | None, end: str | None, query: str | None, calendar: str | None,
                 limit: int) -> list[dict]:
    now = dt.datetime.now().astimezone()
    tmin = _rfc(start, now.replace(hour=0, minute=0, second=0, microsecond=0))
    tmax = _rfc(end, dt.datetime.fromisoformat(tmin) + dt.timedelta(days=7))
    params = {"timeMin": tmin, "timeMax": tmax, "singleEvents": "true", "orderBy": "startTime",
              "maxResults": max(1, min(limit, 250))}
    if query:
        params["q"] = query
    d = await _call(label, "GET", f"/calendars/{_cal(calendar)}/events", params)
    return [_event(e, calendar or "primary") for e in d.get("items", []) if e.get("status") != "cancelled"]


async def get_event(label: str, event_id: str, calendar: str | None) -> dict:
    e = await _call(label, "GET", f"/calendars/{_cal(calendar)}/events/{event_id}")
    out = _event(e, calendar or "primary")
    out["description"] = e.get("description")
    out["recurrence"] = e.get("recurrence")
    return out


def _body(title, start, end, description, location, attendees, meet) -> dict:
    b: dict = {}
    if title is not None:
        b["summary"] = title
    if start:
        b["start"] = _when(start)
    if end:
        b["end"] = _when(end)
    if description is not None:
        b["description"] = description
    if location is not None:
        b["location"] = location
    if attendees is not None:
        b["attendees"] = [{"email": a.strip()} for a in attendees if a.strip()]
    if meet:
        b["conferenceData"] = {"createRequest": {"requestId": uuid.uuid4().hex,
                                                 "conferenceSolutionKey": {"type": "hangoutsMeet"}}}
    return b


async def create_event(label: str, title: str, start: str, end: str | None, calendar: str | None,
                       description: str | None, location: str | None, attendees: list[str] | None,
                       meet: bool, notify: bool) -> dict:
    if not end:
        s = _when(start)
        if "date" in s:
            end = (dt.date.fromisoformat(s["date"]) + dt.timedelta(days=1)).isoformat()
        else:
            end = (dt.datetime.fromisoformat(s["dateTime"]) + dt.timedelta(hours=1)).isoformat()
    body = _body(title, start, end, description, location, attendees, meet)
    params = {"sendUpdates": "all" if notify else "none"}
    if meet:
        params["conferenceDataVersion"] = 1
    e = await _call(label, "POST", f"/calendars/{_cal(calendar)}/events", params, body)
    return _event(e, calendar or "primary")


async def update_event(label: str, event_id: str, calendar: str | None, title, start, end, description, location,
                       attendees, notify: bool) -> dict:
    body = _body(title, start, end, description, location, attendees, False)
    if not body:
        raise CalendarError("Nothing to change.")
    e = await _call(label, "PATCH", f"/calendars/{_cal(calendar)}/events/{event_id}",
                    {"sendUpdates": "all" if notify else "none"}, body)
    return _event(e, calendar or "primary")


async def respond(label: str, event_id: str, calendar: str | None, response: str) -> dict:
    response = {"yes": "accepted", "no": "declined", "maybe": "tentative"}.get(response.lower(), response.lower())
    if response not in ("accepted", "declined", "tentative"):
        raise CalendarError("response must be yes, no or maybe.")
    e = await _call(label, "GET", f"/calendars/{_cal(calendar)}/events/{event_id}")
    att = e.get("attendees") or []
    if not any(a.get("self") for a in att):
        raise CalendarError("You aren't a guest on this event, so there is nothing to answer.")
    for a in att:
        if a.get("self"):
            a["responseStatus"] = response
    e = await _call(label, "PATCH", f"/calendars/{_cal(calendar)}/events/{event_id}",
                    {"sendUpdates": "all"}, {"attendees": att})
    return _event(e, calendar or "primary")


async def delete_event(label: str, event_id: str, calendar: str | None, notify: bool) -> dict:
    await _call(label, "DELETE", f"/calendars/{_cal(calendar)}/events/{event_id}",
                {"sendUpdates": "all" if notify else "none"})
    return {"deleted": event_id}
