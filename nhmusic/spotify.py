"""'Listen' links so you can hear a band before deciding to go.

Every show with a usable act name gets a link:
  - straight to the artist's Spotify page when the artist is known, either
    because Ticketmaster supplied it or because a lookup found an exact name
    match (needs SPOTIFY_CLIENT_ID / SPOTIFY_CLIENT_SECRET), and those shows can
    also play a few tracks inline on the page;
  - otherwise to a Spotify search for the act's name.
Lookups are cached in the listings database for 30 days.
"""
from __future__ import annotations

import base64
import re
import time
from urllib.parse import quote, urlencode

from . import config, fetch
from .models import norm

TOKEN_URL = "https://accounts.spotify.com/api/token"
SEARCH_URL = "https://api.spotify.com/v1/search"
MAX_LOOKUPS_PER_RUN = 250

# Event names that aren't an act you could look up.
GENERIC = re.compile(
    r"\b(jazz jam|jam session|open mic|karaoke|trivia|brunch|season pass|listening sessions?|"
    r"dj night|showcase|fundraiser|toy drive|lunchtime|masterclass|master class|series|"
    r"(holiday|winter|spring|summer|fall|autumn|library) concert)\b", re.I)
# A "name" that is only a genre ("Jazz at Three Sheets" -> "Jazz") isn't an act.
GENRE_ONLY = re.compile(
    r"^(live )?(jazz|blues|bluegrass|folk|rock|punk|metal|funk|soul|classical|music|"
    r"acoustic|latin|swing|big band|open stage)( music| night| trio| quartet)?$")
# Where an act's name usually ends in a listing title.
SPLIT = re.compile(
    r"\s*(?::\s|\s[-–—]\s|\s/\s|\s\+\s|\s\|\s|\sw/\s|\swith\s|\sft\.?\s|"
    r"\sfeat\.?\s|\sfeaturing\s|\sat\s|\spresents\s)", re.I)


def listen_name(ev) -> str | None:
    """Best guess at the headliner's name, or None if there isn't one."""
    from_title = not ev.performers
    raw = ev.title if from_title else ev.performers[0]
    if not raw or GENERIC.search(raw):
        return None
    name = re.sub(r"^\s*an evening with\s+", "", raw, flags=re.I)
    name = re.sub(r"\s*\([^)]*\)", "", name)  # "(Solo Piano)", "(Full Band)"
    if from_title:  # performer names are already just the act
        name = SPLIT.split(name, maxsplit=1)[0]
    name = re.sub(r",\s+[a-z][a-z ]*$", "", name)  # recital style "Jane Doe, trumpet"
    name = name.strip(" \"'“”.-")
    if len(norm(name)) < 3 or GENRE_ONLY.match(norm(name)):
        return None
    return name


def search_url(name: str) -> str:
    return "https://open.spotify.com/search/" + quote(name, safe="")


def artist_url(artist_id: str) -> str:
    return f"https://open.spotify.com/artist/{artist_id}"


def app_uri(web_url: str | None) -> str | None:
    """The spotify: link that opens the desktop app at the same place."""
    m = re.match(r"https://open\.spotify\.com/(artist|search)/(.+)$", web_url or "")
    return f"spotify:{m.group(1)}:{m.group(2)}" if m else None


class _Client:
    def __init__(self):
        auth = base64.b64encode(
            f"{config.SPOTIFY_CLIENT_ID}:{config.SPOTIFY_CLIENT_SECRET}".encode()).decode()
        data = fetch.post_form(TOKEN_URL, {"grant_type": "client_credentials"},
                               {"Authorization": f"Basic {auth}"})
        self.token = data["access_token"]

    def find_artist(self, name: str) -> str:
        """Spotify artist id whose name matches exactly (ignoring case,
        accents, punctuation and a leading 'The'), or '' if none does."""
        q = urlencode({"q": f'artist:"{name}"', "type": "artist", "limit": 10})
        data = fetch.get_json(f"{SEARCH_URL}?{q}", headers={"Authorization": f"Bearer {self.token}"},
                              retries=2)
        want = norm(name)
        for a in (data.get("artists") or {}).get("items") or []:
            if norm(a.get("name")) == want and a.get("id"):
                return a["id"]
        return ""


def add_links(events: list, store) -> str:
    """Set spotify_url / spotify_id on each event. Returns a one-line summary."""
    client, client_error, lookups = None, None, 0
    use_api = bool(config.SPOTIFY_CLIENT_ID and config.SPOTIFY_CLIENT_SECRET and store)
    for ev in events:
        if ev.is_sports:
            continue
        if ev.spotify_id:
            ev.spotify_url = artist_url(ev.spotify_id)
            continue
        name = listen_name(ev)
        if not name:
            ev.spotify_url = None
            continue
        artist_id = store.spotify_get(norm(name)) if (use_api and store) else None
        if artist_id is None and use_api and client_error is None and lookups < MAX_LOOKUPS_PER_RUN:
            try:
                client = client or _Client()
                artist_id = client.find_artist(name)
                store.spotify_put(norm(name), artist_id)
                lookups += 1
                time.sleep(0.1)
            except Exception as e:  # bad keys, quota, network: fall back to search links
                client_error = str(e) or e.__class__.__name__
                artist_id = None
        if artist_id:
            ev.spotify_id, ev.spotify_url = artist_id, artist_url(artist_id)
        else:
            ev.spotify_url = search_url(name)

    exact = sum(1 for e in events if e.spotify_id and not e.is_sports)
    linked = sum(1 for e in events if e.spotify_url and not e.is_sports)
    if store:
        store.db.commit()
    if not use_api:
        how = "artist pages from Ticketmaster; set SPOTIFY_CLIENT_ID/SECRET to match more"
    elif client_error:
        how = f"artist lookup failed ({client_error}); the rest link to search"
    else:
        how = f"{lookups} new artist lookups this run"
    return f"{linked} shows have a Listen link, {exact} straight to the artist ({how})"
