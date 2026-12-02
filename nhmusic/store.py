"""SQLite memory between runs: stable event IDs, when each show first appeared,
and cached Claude answers for pages that haven't changed."""
from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

from .models import TZ, Event, make_uid, similar, today

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
  uid TEXT PRIMARY KEY, venue TEXT, date TEXT, title TEXT,
  first_seen TEXT, last_seen TEXT);
CREATE INDEX IF NOT EXISTS events_venue_date ON events (venue, date);
CREATE TABLE IF NOT EXISTS llm_cache (
  url TEXT PRIMARY KEY, digest TEXT, reply TEXT, updated TEXT);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS source_cache (
  name TEXT PRIMARY KEY, events TEXT, method TEXT, updated TEXT);
CREATE TABLE IF NOT EXISTS spotify_cache (
  name TEXT PRIMARY KEY, artist_id TEXT, updated TEXT);
"""


class Store:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.executescript(SCHEMA)

    def close(self):
        self.db.commit()
        self.db.close()

    # meta
    def created(self) -> str:
        row = self.db.execute("SELECT value FROM meta WHERE key='created'").fetchone()
        if row:
            return row[0]
        d = today().isoformat()
        self.db.execute("INSERT INTO meta VALUES ('created', ?)", (d,))
        return d

    # LLM cache
    def llm_get(self, url: str, digest: str):
        row = self.db.execute("SELECT reply FROM llm_cache WHERE url=? AND digest=?", (url, digest)).fetchone()
        return row[0] if row else None

    def llm_put(self, url: str, digest: str, reply: str):
        self.db.execute("INSERT OR REPLACE INTO llm_cache VALUES (?, ?, ?, ?)",
                        (url, digest, reply, datetime.now(TZ).isoformat(timespec="seconds")))
        self.db.commit()

    # last good listings per source, used when a source fails
    def source_put(self, name: str, events: list, method: str):
        data = json.dumps([e.to_dict() for e in events], ensure_ascii=False)
        self.db.execute("INSERT OR REPLACE INTO source_cache VALUES (?, ?, ?, ?)",
                        (name, data, method, today().isoformat()))
        self.db.commit()

    def source_get(self, name: str, max_age_days: int):
        """(events, method, saved-on date) if saved recently enough, else None."""
        row = self.db.execute("SELECT events, method, updated FROM source_cache WHERE name=?",
                              (name,)).fetchone()
        if not row:
            return None
        if (today() - date.fromisoformat(row[2])).days > max_age_days:
            return None
        return [Event.from_dict(d) for d in json.loads(row[0])], row[1], row[2]

    # Spotify artist lookups: name -> artist id ("" = looked, not found)
    def spotify_get(self, name: str, max_age_days: int = 30):
        row = self.db.execute("SELECT artist_id, updated FROM spotify_cache WHERE name=?",
                              (name,)).fetchone()
        if not row or (today() - date.fromisoformat(row[1])).days > max_age_days:
            return None
        return row[0]

    def spotify_put(self, name: str, artist_id: str):
        self.db.execute("INSERT OR REPLACE INTO spotify_cache VALUES (?, ?, ?)",
                        (name, artist_id or "", today().isoformat()))

    # events
    def assign_ids(self, events: list) -> str:
        """Give each event a stable uid and its first-seen date. Returns the
        date this listings database was created (shows found on the very first
        run are not marked as new)."""
        created = self.created()
        now = today().isoformat()
        used = set()
        for ev in events:
            # Sports are keyed by venue and sport, so the men's and women's
            # games against the same school on one night keep separate ids.
            venue_key = f"{ev.venue} | {ev.genre}" if ev.is_sports else ev.venue
            rows = self.db.execute(
                "SELECT uid, title, first_seen FROM events WHERE venue=? AND date=?",
                (venue_key, ev.date)).fetchall()
            match = max(
                ((similar(t, ev.title), uid, fs) for uid, t, fs in rows if uid not in used),
                default=None)
            if match and match[0] >= 0.6:
                ev.uid, ev.first_seen = match[1], match[2]
                self.db.execute("UPDATE events SET title=?, last_seen=? WHERE uid=?",
                                (ev.title, now, ev.uid))
            else:
                uid = make_uid(venue_key, ev.date, ev.title)
                n = 1
                while uid in used or self.db.execute("SELECT 1 FROM events WHERE uid=?", (uid,)).fetchone():
                    uid = make_uid(venue_key, ev.date, f"{ev.title}#{n}")
                    n += 1
                ev.uid, ev.first_seen = uid, now
                self.db.execute("INSERT INTO events VALUES (?, ?, ?, ?, ?, ?)",
                                (uid, venue_key, ev.date, ev.title, now, now))
            used.add(ev.uid)
        cutoff = (today() - timedelta(days=60)).isoformat()
        self.db.execute("DELETE FROM events WHERE date < ?", (cutoff,))
        self.db.commit()
        return created
