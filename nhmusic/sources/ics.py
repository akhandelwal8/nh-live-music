"""iCal (.ics) feeds, e.g. WordPress 'The Events Calendar' sites (?ical=1)."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from .. import fetch
from ..models import Event, TZ, clean


def fetch_events(source: dict) -> list:
    return parse_events(fetch.get(source["url"]), source)


def _unescape(v: str) -> str:
    return (v.replace("\\n", "\n").replace("\\N", "\n").replace("\\,", ",")
             .replace("\\;", ";").replace("\\\\", "\\"))


def components(text: str) -> list:
    """Return VEVENTs as dicts: NAME -> (params, value)."""
    lines = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw[:1] in (" ", "\t") and lines:
            lines[-1] += raw[1:]  # folded line
        else:
            lines.append(raw)
    events, cur = [], None
    for line in lines:
        if line == "BEGIN:VEVENT":
            cur = {}
        elif line == "END:VEVENT":
            if cur is not None:
                events.append(cur)
            cur = None
        elif cur is not None and ":" in line:
            head, value = line.split(":", 1)
            parts = head.split(";")
            params = {}
            for p in parts[1:]:
                if "=" in p:
                    k, v = p.split("=", 1)
                    params[k.upper()] = v.strip('"')
            cur.setdefault(parts[0].upper(), (params, value))
    return events


def _when(params: dict, value: str) -> tuple | None:
    value = value.strip()
    if params.get("VALUE") == "DATE" or re.fullmatch(r"\d{8}", value):
        return f"{value[:4]}-{value[4:6]}-{value[6:8]}", None
    m = re.fullmatch(r"(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})?(Z?)", value)
    if not m:
        return None
    y, mo, d, h, mi = (int(x) for x in m.groups()[:5])
    dt = datetime(y, mo, d, h, mi)
    if m.group(7) == "Z":
        dt = dt.replace(tzinfo=timezone.utc).astimezone(TZ)
    elif params.get("TZID"):
        try:
            dt = dt.replace(tzinfo=ZoneInfo(params["TZID"])).astimezone(TZ)
        except Exception:
            pass  # unknown zone name: treat as local time
    return dt.date().isoformat(), dt.strftime("%H:%M")


def parse_events(text: str, source: dict) -> list:
    out = []
    for comp in components(text):
        if "DTSTART" not in comp:
            continue
        status = comp.get("STATUS", ({}, ""))[1].upper()
        if status == "CANCELLED":
            continue
        when = _when(*comp["DTSTART"])
        title = clean(_unescape(comp.get("SUMMARY", ({}, ""))[1]))
        if not when or not title:
            continue
        location = clean(_unescape(comp.get("LOCATION", ({}, ""))[1]))
        url = clean(comp.get("URL", ({}, None))[1])
        out.append(Event(
            title=title, date=when[0], time=when[1],
            venue=source.get("venue") or location or "",
            location=location, url=url,
            source=source.get("name") or source.get("venue") or "iCal feed",
        ))
    return out
