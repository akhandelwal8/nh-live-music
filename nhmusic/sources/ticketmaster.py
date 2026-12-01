"""Ticketmaster Discovery API: free key at developer.ticketmaster.com."""
from __future__ import annotations

import re
import time
from datetime import datetime, timezone
from urllib.parse import urlencode

from .. import config, fetch
from ..models import Event, SourceSkipped, TZ, clean, valid_time, window

API = "https://app.ticketmaster.com/discovery/v2/events.json"
PAGE_SIZE = 100

# Listings that are add-ons rather than shows.
SKIP_WORDS = ("parking", "upgrade", "shuttle", "locker", "lawn chair", "gift card",
              "season pass", "premium seat", "fast lane", "early entry")


_B32 = "0123456789bcdefghjkmnpqrstuvwxyz"


def geohash(lat: float, lon: float, precision: int = 9) -> str:
    """Encode a point as a geohash, which is what the API's geoPoint expects."""
    lat_rng, lon_rng = [-90.0, 90.0], [-180.0, 180.0]
    out, bits, ch, even = [], 0, 0, True
    while len(out) < precision:
        rng, val = (lon_rng, lon) if even else (lat_rng, lat)
        mid = (rng[0] + rng[1]) / 2
        if val >= mid:
            ch = (ch << 1) | 1
            rng[0] = mid
        else:
            ch <<= 1
            rng[1] = mid
        even = not even
        bits += 1
        if bits == 5:
            out.append(_B32[ch])
            bits, ch = 0, 0
    return "".join(out)


def fetch_events(source: dict) -> list:
    if not config.TICKETMASTER_API_KEY:
        raise SourceSkipped("set TICKETMASTER_API_KEY to include Ticketmaster venues")
    start, end = window()
    to_utc = lambda d: datetime(d.year, d.month, d.day, tzinfo=TZ).astimezone(timezone.utc)
    params = {
        "apikey": config.TICKETMASTER_API_KEY,
        "classificationName": "music",
        # A postalCode filter is an exact text match on the venue's ZIP; the
        # radius only applies to a point, so search around a geohash.
        "geoPoint": geohash(*config.CENTER),
        "radius": config.RADIUS_MILES,
        "unit": "miles",
        "countryCode": "US",
        "startDateTime": to_utc(start).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "endDateTime": to_utc(end).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sort": "date,asc",
        "size": PAGE_SIZE,
        "page": 0,
    }
    events = []
    while True:
        data = fetch.get_json(API + "?" + urlencode(params))
        for raw in data.get("_embedded", {}).get("events", []):
            ev = convert(raw, source)
            if ev:
                events.append(ev)
        total_pages = data.get("page", {}).get("totalPages", 1)
        params["page"] += 1
        # The API refuses to page past the 1000th result.
        if params["page"] >= total_pages or params["page"] * PAGE_SIZE >= 1000:
            break
        time.sleep(0.25)  # stay under 5 requests/second
    return events


def convert(raw: dict, source: dict) -> Event | None:
    name = clean(raw.get("name"))
    if not name or any(w in name.lower() for w in SKIP_WORDS):
        return None
    dates = raw.get("dates", {})
    if dates.get("status", {}).get("code") in ("cancelled", "canceled"):
        return None
    start = dates.get("start", {})
    day = start.get("localDate")
    if not day:
        return None
    t = None if (start.get("timeTBA") or start.get("noSpecificTime")) else valid_time(start.get("localTime"))

    emb = raw.get("_embedded", {})
    venues = emb.get("venues") or [{}]
    venue = clean(venues[0].get("name")) or "Venue TBA"
    town = clean(venues[0].get("city", {}).get("name"))
    attractions = emb.get("attractions") or []
    performers = [clean(a.get("name")) for a in attractions if clean(a.get("name"))]
    # Ticketmaster often links the headliner's Spotify page directly.
    spotify_url = spotify_id = None
    if attractions:
        links = (attractions[0].get("externalLinks") or {}).get("spotify") or []
        url = links[0].get("url") if links and isinstance(links[0], dict) else None
        m = re.search(r"open\.spotify\.com/(?:intl-[a-z]+/)?artist/([A-Za-z0-9]{22})", url or "")
        if m:
            spotify_id = m.group(1)
            spotify_url = f"https://open.spotify.com/artist/{spotify_id}"

    price = None
    ranges = raw.get("priceRanges") or []
    if ranges:
        lo, hi = ranges[0].get("min"), ranges[0].get("max")
        fmt = lambda x: f"${x:,.0f}" if float(x).is_integer() else f"${x:,.2f}"
        if lo is not None and hi is not None and hi > lo:
            price = f"{fmt(lo)}\u2013{fmt(hi)}"
        elif lo is not None:
            price = fmt(lo)

    genre = None
    for c in raw.get("classifications") or []:
        g = (c.get("genre") or {}).get("name")
        if g and g.lower() != "undefined":
            genre = g
            break

    return Event(
        title=name, date=day, time=t, venue=venue, performers=performers,
        url=raw.get("url"), price=price, genre=genre,
        location=", ".join(x for x in (venue, town) if x),
        spotify_url=spotify_url, spotify_id=spotify_id,
        source=source.get("name", "Ticketmaster"),
    )
