"""Ask Claude to read event listings off a venue page that has no structured data."""
from __future__ import annotations

import hashlib
import json
import re

from .. import config, fetch
from ..models import Event, SourceSkipped, clean, safe_url, today, valid_time
from .htmltext import page_text

API = "https://api.anthropic.com/v1/messages"

SYSTEM = ("You read the text of a music venue's or concert calendar's web page and list its "
          "upcoming events as JSON. Output JSON only: no prose, no code fences.")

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
- is_music: false for events that are not performances of music (trivia, bingo, comedy, film, talks, theatre, ballet or dance shows, private events, and club or DJ dance parties with no named performer).
- Skip events dated before today. Never invent details that are not on the page.

Return exactly: {"events": [{"title": "...", "date": "YYYY-MM-DD", "time": "HH:MM", "performers": ["..."], "venue": null, "url": null, "price": null, "is_music": true}]}

<page>
@@TEXT@@
</page>"""


def call_claude(prompt: str) -> str:
    if not config.ANTHROPIC_API_KEY:
        raise SourceSkipped("no structured data on this page; set ANTHROPIC_API_KEY so Claude can read it")
    data = fetch.post_json(
        API,
        {"model": config.LLM_MODEL, "max_tokens": 16000, "system": SYSTEM,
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
    items = data.get("events", []) if isinstance(data, dict) else data
    if not isinstance(items, list):
        return None
    return [x for x in items if isinstance(x, dict)]


def to_events(items, source: dict, page_url: str) -> list:
    out = []
    for it in items or []:
        if it.get("is_music") is False:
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
            source=source.get("name") or source.get("venue") or "",
        ))
    return out


def extract(page_html: str, page_url: str, source: dict, cache) -> list:
    """Read events from a page with Claude. Unchanged pages reuse the last answer."""
    text = page_text(page_html, page_url, config.LLM_MAX_PAGE_CHARS)
    if len(text) < 40:
        raise SourceSkipped("page has almost no text (its listings probably load with JavaScript)")
    # Re-read a page if it, the model or the instructions change.
    digest = hashlib.sha256(f"{config.LLM_MODEL}\n{PROMPT}\n{text}".encode()).hexdigest()
    reply = cache.llm_get(page_url, digest) if cache else None
    if reply is None:
        prompt = (PROMPT.replace("@@VENUE@@", source.get("venue") or source.get("name") or "(several)")
                        .replace("@@URL@@", page_url)
                        .replace("@@TODAY@@", today().isoformat())
                        .replace("@@TEXT@@", text))
        reply = call_claude(prompt)
        # Cache any well-formed answer, including "no events", so an unchanged
        # page is never sent twice. Malformed replies are retried next run.
        if cache and parse_reply(reply) is not None:
            cache.llm_put(page_url, digest, reply)
    items = parse_reply(reply)
    if items is None:
        raise SourceSkipped("Claude's answer could not be read as JSON; will retry next run")
    return to_events(items, source, page_url)
