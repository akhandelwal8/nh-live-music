from __future__ import annotations

import difflib
import hashlib
import re
import unicodedata
from dataclasses import asdict, dataclass, field, fields
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import config

TZ = ZoneInfo(config.TIMEZONE)


class SourceSkipped(Exception):
    """A source could not run for a known, explainable reason (e.g. no API key)."""


@dataclass
class Event:
    title: str
    date: str  # YYYY-MM-DD, local time
    venue: str
    time: str | None = None  # HH:MM 24-hour, local time
    performers: list = field(default_factory=list)
    url: str | None = None
    price: str | None = None
    genre: str | None = None
    location: str | None = None  # raw location text from the source
    spotify_url: str | None = None  # artist page (exact) or a Spotify search
    spotify_id: str | None = None  # artist id when known; enables the inline player
    category: str = "music"  # "music", "comedy" or "sports"
    sport: str | None = None  # sports only: filter group, e.g. "Hockey"
    source: str = ""
    priority: int = 50
    aggregator: bool = False
    uid: str = ""
    first_seen: str = ""

    @property
    def support(self) -> list:
        """Performers not already named in the title, in billing order."""
        t = norm(self.title)
        return [p for p in self.performers if norm(p) and norm(p) not in t]

    @property
    def is_sports(self) -> bool:
        return self.category == "sports"

    @property
    def bucket(self) -> str:
        """Shows only merge with shows of the same kind: music with music,
        men's hockey with men's hockey (not women's, the same night)."""
        return f"sports:{self.genre or ''}" if self.is_sports else (self.category or "music")

    def to_dict(self) -> dict:
        d = asdict(self)
        d["support"] = self.support
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Event":
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in d.items() if k in names})


def today() -> date:
    return datetime.now(TZ).date()


def window() -> tuple:
    start = today()
    return start, start + timedelta(days=config.DAYS_AHEAD)


def norm(s: str | None) -> str:
    """Lowercase, accent-free, punctuation-free text for matching."""
    if not s:
        return ""
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = s.replace("&", " and ").replace("'", "").replace("\u2019", "")
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    s = re.sub(r"^the ", "", s)
    return s


def similar(a: str, b: str) -> float:
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    short, long_ = sorted((a, b), key=len)
    if len(short) >= 4 and re.search(r"\b" + re.escape(short) + r"\b", long_):
        return 0.9
    return difflib.SequenceMatcher(None, a, b).ratio()


def make_uid(venue: str, day: str, title: str) -> str:
    key = f"{norm(venue)}|{day}|{norm(title)}"
    return hashlib.sha1(key.encode()).hexdigest()[:16]


def safe_url(u) -> str | None:
    """Only plain web links; anything else (javascript:, data:) is dropped."""
    if isinstance(u, str) and re.match(r"https?://", u.strip(), re.I):
        return u.strip()
    return None


def clean(s) -> str | None:
    if s is None:
        return None
    s = re.sub(r"\s+", " ", str(s)).strip()
    return s or None


def parse_when(value) -> tuple | None:
    """ISO-ish date/time string -> (YYYY-MM-DD, HH:MM or None) in local time."""
    if not value or not isinstance(value, str):
        return None
    v = value.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
        return v, None
    iso = v[:-1] + "+00:00" if v.endswith("Z") else v
    try:
        dt = datetime.fromisoformat(iso)
    except ValueError:
        m = re.match(r"(\d{4}-\d{2}-\d{2})[T ](\d{1,2}):(\d{2})", v)
        if m:
            return m.group(1), f"{int(m.group(2)):02d}:{m.group(3)}"
        m = re.match(r"(\d{4}-\d{2}-\d{2})", v)
        return (m.group(1), None) if m else None
    if dt.tzinfo:
        dt = dt.astimezone(TZ)
    t = dt.strftime("%H:%M")
    return dt.date().isoformat(), (None if t == "00:00" else t)


def from_timestamp_ms(ms) -> tuple | None:
    try:
        dt = datetime.fromtimestamp(int(ms) / 1000, tz=timezone.utc).astimezone(TZ)
    except (TypeError, ValueError, OverflowError):
        return None
    t = dt.strftime("%H:%M")
    return dt.date().isoformat(), (None if t == "00:00" else t)


def valid_time(t) -> str | None:
    if not t or not isinstance(t, str):
        return None
    m = re.fullmatch(r"(\d{1,2}):(\d{2})(?::\d{2})?", t.strip())
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        return None
    return f"{int(m.group(1)):02d}:{m.group(2)}"
