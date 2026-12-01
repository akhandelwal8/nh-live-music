"""Read events from structured data that venue sites already publish."""
from __future__ import annotations

import html as htmllib
import json
import re
from urllib.parse import urljoin, urlsplit

from .. import fetch
from ..models import Event, clean, from_timestamp_ms, parse_when

_LD_RE = re.compile(
    r"<script[^>]+type\s*=\s*[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
    re.S | re.I,
)


def _names(x) -> list:
    if not x:
        return []
    if isinstance(x, str):
        return [x]
    if isinstance(x, dict):
        return [x["name"]] if x.get("name") else []
    if isinstance(x, list):
        return [n for item in x for n in _names(item)]
    return []


def _is_event(obj: dict) -> bool:
    t = obj.get("@type")
    types = t if isinstance(t, list) else [t]
    return any(isinstance(x, str) and x.endswith("Event") for x in types)


def _walk(obj, found: list):
    if isinstance(obj, list):
        for x in obj:
            _walk(x, found)
    elif isinstance(obj, dict):
        if _is_event(obj):
            found.append(obj)
            _walk(obj.get("subEvent"), found)
        else:
            for v in obj.values():
                if isinstance(v, (dict, list)):
                    _walk(v, found)


def _price(offers) -> tuple:
    offers = offers if isinstance(offers, list) else [offers] if offers else []
    for o in offers:
        if not isinstance(o, dict):
            continue
        lo = o.get("lowPrice", o.get("price"))
        hi = o.get("highPrice")
        url = o.get("url")
        try:
            lo_f = float(lo) if lo not in (None, "") else None
            hi_f = float(hi) if hi not in (None, "") else None
        except (TypeError, ValueError):
            return (clean(lo), url)
        if lo_f is None:
            return (None, url)
        if lo_f == 0 and not hi_f:
            return ("Free", url)
        fmt = lambda x: f"${x:,.0f}" if x.is_integer() else f"${x:,.2f}"
        if hi_f and hi_f > lo_f:
            return (f"{fmt(lo_f)}\u2013{fmt(hi_f)}", url)
        return (fmt(lo_f), url)
    return (None, None)


def jsonld_events(page_html: str, page_url: str, source: dict) -> list:
    found = []
    for block in _LD_RE.findall(page_html):
        block = block.strip()
        for candidate in (block, htmllib.unescape(block)):
            try:
                _walk(json.loads(candidate), found)
                break
            except json.JSONDecodeError:
                continue
    out = []
    for obj in found:
        status = str(obj.get("eventStatus", ""))
        if "Cancelled" in status or "Canceled" in status:
            continue
        when = parse_when(obj.get("startDate"))
        title = clean(htmllib.unescape(str(obj.get("name") or "")))
        if not when or not title:
            continue
        loc = obj.get("location")
        loc = loc[0] if isinstance(loc, list) and loc else loc
        loc_name, town = None, None
        if isinstance(loc, dict):
            loc_name = clean(loc.get("name"))
            addr = loc.get("address")
            if isinstance(addr, dict):
                town = clean(addr.get("addressLocality"))
            elif isinstance(addr, str):
                town = clean(addr)
        price, offer_url = _price(obj.get("offers"))
        url = obj.get("url") or offer_url
        out.append(Event(
            title=title, date=when[0], time=when[1],
            venue=source.get("venue") or loc_name or "",
            location=", ".join(x for x in (loc_name, town) if x) or None,
            performers=[clean(n) for n in _names(obj.get("performer")) if clean(n)],
            url=urljoin(page_url, url) if isinstance(url, str) else None,
            price=price,
            source=source.get("name") or source.get("venue") or "",
        ))
    return out


def squarespace_events(page_url: str, source: dict) -> list:
    """Squarespace event pages expose their listings at ?format=json."""
    sep = "&" if "?" in page_url else "?"
    data = fetch.get_json(page_url + sep + "format=json")
    items = (data.get("upcoming") or []) + (data.get("items") or [])
    base = "{0.scheme}://{0.netloc}".format(urlsplit(page_url))
    out, seen = [], set()
    for it in items:
        if it.get("id") in seen:
            continue
        seen.add(it.get("id"))
        when = from_timestamp_ms(it.get("startDate"))
        title = clean(htmllib.unescape(it.get("title") or ""))
        if not when or not title:
            continue
        loc = it.get("location") or {}
        out.append(Event(
            title=title, date=when[0], time=when[1],
            venue=source.get("venue") or clean(loc.get("addressTitle")) or "",
            location=clean(loc.get("addressTitle")),
            url=urljoin(base, it["fullUrl"]) if it.get("fullUrl") else page_url,
            source=source.get("name") or source.get("venue") or "",
        ))
    return out
