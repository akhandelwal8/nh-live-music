"""Settings you might want to change. Venues and sources live in venues.py."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
OUTPUT_DIR = ROOT / "docs"  # GitHub Pages serves this folder
DB_PATH = DATA_DIR / "listings.sqlite"

TIMEZONE = "America/New_York"
CENTER = (41.3083, -72.9251)  # New Haven Green; centre of the Ticketmaster search
RADIUS_MILES = 20
DAYS_AHEAD = 120  # how far ahead to list shows
NEW_BADGE_DAYS = 7  # how long a newly found show is marked "New"
# If a source fails (site down, layout change), reuse its last good listings
# for up to this many days instead of dropping its shows from the page.
# Covers one missed weekly run.
STALE_OK_DAYS = 10

# Aggregator feeds (jazz calendars etc.) cover a wider area. Their events are
# kept only if they are at a venue in venues.py or in one of these towns
# (roughly everything within RADIUS_MILES of New Haven).
TOWNS = [
    "New Haven", "Hamden", "West Haven", "East Haven", "North Haven",
    "Branford", "North Branford", "Northford", "Guilford", "Madison",
    "Woodbridge", "Orange", "Milford", "Stratford", "Bridgeport", "Trumbull",
    "Shelton", "Derby", "Ansonia", "Seymour", "Oxford", "Beacon Falls",
    "Naugatuck", "Prospect", "Waterbury", "Bethany", "Cheshire",
    "Wallingford", "Meriden", "Durham",
]

TICKETMASTER_API_KEY = os.environ.get("TICKETMASTER_API_KEY", "")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
LLM_MODEL = os.environ.get("NHMUSIC_MODEL", "claude-haiku-5-5")
LLM_MAX_PAGE_CHARS = 60_000

# Optional. With these set, "Listen" links go straight to the artist's Spotify
# page and can play inline; without them they open a Spotify search instead.
# Free app at developer.spotify.com/dashboard (owner needs Spotify Premium).
SPOTIFY_CLIENT_ID = os.environ.get("SPOTIFY_CLIENT_ID", "")
SPOTIFY_CLIENT_SECRET = os.environ.get("SPOTIFY_CLIENT_SECRET", "")

SITE_TITLE = "Live music, comedy & sports around New Haven"
# Public address of the site, e.g. https://yourname.github.io/nh-live-music
# Used to make a one-click calendar subscription link. Optional.
SITE_URL = (os.environ.get("NHMUSIC_SITE_URL") or "https://akhandelwal8.github.io/nh-live-music").rstrip("/")
# Small "back to" link at the top of the page. Set to "" to hide it.
HOME_URL = "https://akhandelwal8.github.io/"
HOME_LABEL = "Amit Khandelwal"

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36 nh-live-music/1.0"
)
