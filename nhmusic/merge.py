"""Put every event under one canonical venue name and drop duplicates."""
from __future__ import annotations

from __future__ import annotations

from . import config
from .models import Event, norm, similar, window
from .venues import VENUES

# Longest keys first so "toyota oakdale theatre" wins over shorter aliases.
_KEYS = sorted(
    ((norm(k), name) for name, info in VENUES.items() for k in [name, *info.get("aliases", [])]),
    key=lambda kv: -len(kv[0]),
)
_TOWNS = [norm(t) for t in config.TOWNS]


def _contains(hay: str, key: str) -> bool:
    return bool(key) and f" {key} " in f" {hay} "


def canonical_venue(ev: Event) -> tuple:
    """Return (venue name, is a known venue)."""
    for text in (ev.venue, ev.location):
        h = norm(text)
        for key, name in _KEYS:
            if _contains(h, key):
                return name, True
    if ev.aggregator:  # e.g. "Jazz Jam at Cafe Nine" with location "CT"
        h = norm(ev.title)
        for key, name in _KEYS:
            if _contains(h, key):
                return name, True
    raw = (ev.venue or ev.location or "").split(",")[0].strip()
    return raw or "Venue to be announced", False


def in_area(ev: Event, known: bool) -> bool:
    if known or not ev.aggregator:
        return True
    h = norm(f"{ev.location or ''} {ev.venue or ''}")
    return any(_contains(h, t) for t in _TOWNS)


def _same_show(a: Event, b: Event) -> bool:
    if similar(a.title, b.title) >= 0.6:
        return True
    names_a = {norm(p) for p in a.performers} | {norm(a.title)}
    names_b = {norm(p) for p in b.performers} | {norm(b.title)}
    for x in names_a:
        for y in names_b:
            if len(x) >= 4 and len(y) >= 4 and (_contains(y, x) or _contains(x, y)):
                return True
    return False


def _minutes(t: str | None):
    if not t:
        return None
    h, m = t.split(":")
    return int(h) * 60 + int(m)


def _close_in_time(a: Event, b: Event, slack: int = 120) -> bool:
    """True unless both have start times more than `slack` minutes apart."""
    x, y = _minutes(a.time), _minutes(b.time)
    return x is None or y is None or abs(x - y) <= slack


def _fill(keep: Event, other: Event):
    for f in ("time", "url", "price", "genre", "spotify_url", "spotify_id"):
        if not getattr(keep, f) and getattr(other, f):
            setattr(keep, f, getattr(other, f))
    if not keep.performers and other.performers:
        keep.performers = other.performers


def merge(events: list) -> list:
    start, end = window()
    lo, hi = start.isoformat(), end.isoformat()
    kept = []
    # Higher-priority sources first, so their details win.
    for ev in sorted(events, key=lambda e: (-e.priority, e.aggregator)):
        if not (lo <= ev.date <= hi):
            continue
        venue, known = canonical_venue(ev)
        if not in_area(ev, known):
            continue
        ev.venue = venue
        same_night = [k for k in kept if k.venue == ev.venue and k.date == ev.date and k.bucket == ev.bucket]
        if ev.is_sports:
            # Same matchup counts as a duplicate only at about the same time,
            # so baseball doubleheaders stay as two games.
            dup = next((k for k in same_night if similar(k.title, ev.title) >= 0.9
                        and (k.time is None) == (ev.time is None)
                        and _close_in_time(k, ev, slack=60)), None)
        else:
            dup = next((k for k in same_night if _same_show(k, ev)), None)
        if dup is None and ev.aggregator and not ev.is_sports:
            # A community calendar's generic entry ("Spring Jazz Series") for a
            # show the venue already lists itself, at about the same time; or
            # the other jazz calendar's name for the same event at the same
            # time ("Cafe Nine Jazz Jam" / "Jazz Jam at Cafe Nine").
            dup = next((k for k in same_night
                        if (not k.aggregator and _close_in_time(k, ev))
                        or (k.aggregator and k.source != ev.source and k.time and k.time == ev.time)), None)
        if dup:
            _fill(dup, ev)
        else:
            kept.append(ev)
    kept.sort(key=lambda e: (e.date, e.time or "99:99", e.venue, e.title))
    return kept
