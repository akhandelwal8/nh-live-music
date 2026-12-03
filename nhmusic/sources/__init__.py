"""Run one configured source and return (events, how they were read)."""
from __future__ import annotations

from urllib.parse import urlsplit

from .. import fetch
from ..models import SourceSkipped, safe_url, today
from . import ics, llm, mlb, structured, ticketmaster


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


def _with_fallbacks(src: dict, read) -> tuple:
    """Try the source's URLs in order ("url", then any in "urls"); the first
    that yields upcoming events wins. Errors are reported only if all fail."""
    urls = [u for u in [src.get("url"), *src.get("urls", [])] if u]
    result, errors, site_down = None, [], False
    for u in urls:
        try:
            events, how = read(dict(src, url=u))
        except (fetch.FetchError, SourceSkipped) as e:
            errors.append(str(e))
            site_down = site_down or isinstance(e, fetch.FetchError)
            continue
        if _has_upcoming(events):
            return events, how + ("" if u == urls[0] else f" (backup address {u})")
        result = result or (events, how)
    if result:
        return result
    msg = "; ".join(errors) or "no address configured"
    # A site being down lets the run reuse last week's listings; other problems don't.
    raise fetch.FetchError(msg) if site_down else SourceSkipped(msg)


def run_source(src: dict, cache=None) -> tuple:
    kind = src["type"]
    if kind == "ticketmaster":
        events, how = ticketmaster.fetch_events(src), "Ticketmaster API"
    elif kind == "ics":
        events, how = ics.fetch_events(src), "iCal feed"
    elif kind == "mlb":
        events, how = mlb.fetch_events(src), "MLB schedule data"
    elif kind == "llm":
        events, how = _with_fallbacks(
            src, lambda s: (llm.extract(fetch.get(s["url"]), s["url"], s, cache), "Claude reading the page"))
    elif kind == "auto":
        events, how = _with_fallbacks(src, lambda s: _auto(s, cache))
    else:
        raise SourceSkipped(f"unknown source type {kind!r}")
    for e in events:
        e.priority = src.get("priority", 50)
        e.aggregator = bool(src.get("aggregator"))
        e.source = source_name(src)
        e.url = safe_url(e.url)
        if not e.genre and src.get("genre"):
            e.genre = src["genre"]
        if src.get("category") == "sports":
            e.category, e.sport = "sports", e.sport or src.get("sport")
        elif src.get("category") == "comedy":  # a comedy club: everything it lists is comedy
            e.category, e.genre = "comedy", e.genre or "Comedy"
    return events, how
