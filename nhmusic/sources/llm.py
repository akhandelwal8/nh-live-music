"""Ask Claude to read event listings off a venue page that has no structured data."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date

from .. import config, fetch
from ..models import Event, SourceSkipped, clean, norm, safe_url, today, valid_time
from .htmltext import page_text

API = "https://api.anthropic.com/v1/messages"

SYSTEM = ("You read the text of a venue's or event calendar's web page (music venues, comedy clubs, "
          "theaters) and list its upcoming events as JSON. Output JSON only: no prose, no code fences.")

PROMPT = """Venue: @@VENUE@@
Page: @@URL@@
Today: @@TODAY@@ (America/New_York)

List every upcoming event on this page. Rules:
- date: YYYY-MM-DD as shown on the page. If the year is missing, use the next occurrence on or after today.
- time: show start as 24-hour HH:MM (use doors time only if that is all there is), or null.
- performers: headliner first, then support acts, each as its own name. Empty list if unclear.
- venue: the hall, room or place if the page says where this event is and it differs from the venue above (or the venue above is "(several)"), otherwise null.
- url: the event or ticket link given next to that event (links appear as <https://...>), or null.
- price: short text as shown, e.g. "$15 adv / $20 door" or "Free", or null.
- kind: "music" for performances of music; "comedy" for stand-up, improv, sketch or comedy showcases; "other" for everything else (trivia, bingo, film, talks, theatre, ballet or dance shows, private events, and club or DJ dance parties with no named performer).
- Skip events dated before today. Never invent details that are not on the page.

Return exactly: {"events": [{"title": "...", "date": "YYYY-MM-DD", "time": "HH:MM", "performers": ["..."], "venue": null, "url": null, "price": null, "kind": "music"}]}

<page>
@@TEXT@@
</page>"""


SPORTS_SYSTEM = ("You read the text of a sports schedule web page (a team's schedule or an arena's "
                 "event calendar) and list the games on it as JSON. Output JSON only: no prose, no code fences.")

SPORTS_PROMPT = """Team: @@TEAM@@
Sport: @@SPORT@@
Home venue: @@VENUE@@
Page: @@URL@@
Today: @@TODAY@@ (America/New_York)

List every @@SPORT@@ game or match of @@TEAM@@ on this page dated on or after today. Ignore other teams' games, other sports, and events that are not games (concerts, shows, promotions, ticket packages). Rules:
- date: YYYY-MM-DD. If the year is missing, use the next occurrence on or after today (seasons run across New Year).
- time: start time as 24-hour HH:MM, or null if TBA.
- opponent: the other team's name only, without "vs.", "at", "@" or rankings like "#5". Null if there is no single opponent.
- home: true if @@TEAM@@ is the home team (listed as "vs." or played at its home venue), false if away ("at" or "@"), null if neutral site or unclear.
- venue: the arena, rink, stadium or courts if the page names them (not just a city), otherwise null.
- url: the game's ticket or details link given next to it (links appear as <https://...>), or null.
- note: a tournament or event name if there is one, e.g. "Yale Invitational", otherwise null.
- Skip games that were already played (they show a result or score) and cancelled games.

Return exactly: {"games": [{"date": "YYYY-MM-DD", "time": "HH:MM", "opponent": "...", "home": true, "venue": null, "url": null, "note": null}]}

<page>
@@TEXT@@
</page>"""


def call_claude(prompt: str, system: str = SYSTEM) -> str:
    if not config.ANTHROPIC_API_KEY:
        raise SourceSkipped("no structured data on this page; set ANTHROPIC_API_KEY so Claude can read it")
    data = fetch.post_json(
        API,
        {"model": config.LLM_MODEL, "max_tokens": 16000, "system": system,
         "messages": [{"role": "user", "content": prompt}]},
        {"x-api-key": config.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01"},
    )
    return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")


def parse_reply(reply: str):
    """Event dicts from Claude's reply; None if the reply isn't usable JSON."""
    s = reply.strip()
    s = re.sub(r"^```(?:json)?\s*|\s*```$", "", s)
    start = min([i for i in (s.find("{"), s.find("[")) if i >= 0], default=-1)
    end = max(s.rfind("}"), s.rfind("]"))
    if start < 0 or end < start:
        return None
    try:
        data = json.loads(s[start:end + 1])
    except json.JSONDecodeError:
        return None
    if isinstance(data, dict):
        items = data.get("events", data.get("games", []))
    else:
        items = data
    if not isinstance(items, list):
        return None
    return [x for x in items if isinstance(x, dict)]


def to_events(items, source: dict, page_url: str) -> list:
    out = []
    for it in items or []:
        kind = str(it.get("kind") or "").lower()
        if it.get("is_music") is False and not kind:  # answers cached before comedy was added
            continue
        if kind not in ("", "music", "comedy"):
            continue
        day = it.get("date")
        title = clean(it.get("title"))
        if not title or not isinstance(day, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
            continue
        venue = (source.get("venue") or clean(it.get("venue")) or source.get("default_venue")
                 or source.get("name") or "")
        out.append(Event(
            title=title, date=day, time=valid_time(it.get("time")),
            venue=venue,
            location=clean(it.get("venue")),
            performers=[clean(p) for p in (it.get("performers") or []) if isinstance(p, str) and clean(p)],
            url=safe_url(it.get("url")) or page_url,
            price=clean(it.get("price")),
            category="comedy" if kind == "comedy" else "music",
            genre="Comedy" if kind == "comedy" else None,
            source=source.get("name") or source.get("venue") or "",
        ))
    return out


def to_games(items, source: dict, page_url: str) -> list:
    """Sports: keep home games only (and only the listed weekdays, if set)."""
    team, label = source["team"], source.get("label") or source.get("sport") or ""
    match = [norm(w) for w in source.get("venue_match", [])]
    out = []
    for it in items or []:
        home = it.get("home")
        if not (home is True or (home is None and source.get("all_home"))):
            continue
        day = it.get("date")
        if not isinstance(day, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
            continue
        if source.get("weekdays") is not None and date.fromisoformat(day).weekday() not in source["weekdays"]:
            continue
        said_venue = clean(it.get("venue"))
        if match and said_venue and not any(w in norm(said_venue) for w in match):
            continue  # a "home" game moved to another building
        opp = clean(it.get("opponent"))
        note = clean(it.get("note"))
        title = f"{team} vs. {opp}" if opp else (note or f"{team} {label}".strip())
        out.append(Event(
            title=title, date=day, time=valid_time(it.get("time")),
            venue=source.get("venue") or said_venue or source.get("default_venue") or team,
            location=said_venue, url=safe_url(it.get("url")) or source.get("tickets_url") or page_url,
            genre=label, category="sports", sport=source.get("sport"),
            source=source.get("name") or team,
        ))
    return out


def extract(page_html: str, page_url: str, source: dict, cache) -> list:
    """Read events from a page with Claude. Unchanged pages reuse the last answer."""
    text = page_text(page_html, page_url, config.LLM_MAX_PAGE_CHARS)
    if len(text) < 40:
        raise SourceSkipped("page has almost no text (its listings probably load with JavaScript)")
    sports = source.get("category") == "sports"
    if sports:
        template, system = SPORTS_PROMPT, SPORTS_SYSTEM
        fill = {"@@TEAM@@": source["team"], "@@SPORT@@": source.get("label") or source.get("sport", ""),
                "@@VENUE@@": source.get("venue") or source.get("default_venue") or "(unknown)"}
    else:
        template, system = PROMPT, SYSTEM
        fill = {"@@VENUE@@": source.get("venue") or source.get("name") or "(several)"}
    # Re-read a page if it, the model or the instructions change.
    key = "\n".join([config.LLM_MODEL, template, *fill.values(), text])
    digest = hashlib.sha256(key.encode()).hexdigest()
    reply = cache.llm_get(page_url, digest) if cache else None
    if reply is None:
        prompt = template
        for k, val in {**fill, "@@URL@@": page_url, "@@TODAY@@": today().isoformat()}.items():
            prompt = prompt.replace(k, val)
        prompt = prompt.replace("@@TEXT@@", text)
        reply = call_claude(prompt, system)
        # Cache any well-formed answer, including "no events", so an unchanged
        # page is never sent twice. Malformed replies are retried next run.
        if cache and parse_reply(reply) is not None:
            cache.llm_put(page_url, digest, reply)
    items = parse_reply(reply)
    if items is None:
        raise SourceSkipped("Claude's answer could not be read as JSON; will retry next run")
    return to_games(items, source, page_url) if sports else to_events(items, source, page_url)
