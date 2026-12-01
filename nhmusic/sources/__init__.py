"""Run one configured source and return (events, how they were read)."""
from __future__ import annotations

from urllib.parse import urlsplit

from .. import fetch
from ..models import SourceSkipped, safe_url, today
from . import ics, llm, structured, ticketmaster


def source_name(src: dict) -> str:
    return src.get("name") or src.get("venue") or urlsplit(src.get("url", "")).netloc or src["type"]


def _has_upcoming(events: list) -> bool:
    t = today().isoformat()
    return any(e.date >= t for e in events)


def _auto(src: dict, cache) -> tuple:
    url = src["url"]
    html = fetch.get(url)

    events = structured.jsonld_events(html, url, src)
    if _has_upcoming(events):
        return events, "structured data on the page"

    lower = html.lower()
    if "squarespace" in lower:
        try:
            events = structured.squarespace_events(url, src)
            if _has_upcoming(events):
                return events, "the site's event feed (Squarespace)"
        except fetch.FetchError:
            pass

    if "tribe-events" in lower or "the-events-calendar" in lower:
        try:
            sep = "&" if "?" in url else "?"
            events = ics.parse_events(fetch.get(url + sep + "ical=1"), src)
            if _has_upcoming(events):
                return events, "the site's iCal feed"
        except fetch.FetchError:
            pass

    return llm.extract(html, url, src, cache), "Claude reading the page"


def run_source(src: dict, cache=None) -> tuple:
    kind = src["type"]
    if kind == "ticketmaster":
        events, how = ticketmaster.fetch_events(src), "Ticketmaster API"
    elif kind == "ics":
        events, how = ics.fetch_events(src), "iCal feed"
    elif kind == "llm":
        events, how = llm.extract(fetch.get(src["url"]), src["url"], src, cache), "Claude reading the page"
    elif kind == "auto":
        events, how = _auto(src, cache)
    else:
        raise SourceSkipped(f"unknown source type {kind!r}")
    for e in events:
        e.priority = src.get("priority", 50)
        e.aggregator = bool(src.get("aggregator"))
        e.source = source_name(src)
        e.url = safe_url(e.url)
        if not e.genre and src.get("genre"):
            e.genre = src["genre"]
    return events, how
