"""Venues and where to get their listings. Edit this file to add or drop venues.

VENUES gives each venue one canonical name, so the same room listed as
"Cafe 9", "Café Nine" and "cafe nine, New Haven" shows up once.

SOURCES says where events come from. Source types:
  ticketmaster  Ticketmaster Discovery API, searched around config.POSTAL_CODE
  ics           an iCal feed (.ics URL)
  auto          a venue web page: uses structured event data if the page has
                it, otherwise asks Claude to read the listings off the page
  llm           always ask Claude to read the page

Optional keys on a source:
  venue        every event from this source is at this venue
  default_venue  venue to use when the page doesn't say where an event is
  genre        genre label for events from this source that have none
  name         label shown in the run report (defaults to venue or URL)
  aggregator   True for calendars covering many venues or a wide area; their
               events are kept only if in config.TOWNS, and a venue's own
               listing wins over them when both list the same night
  priority     when two sources list the same show, the higher one's details win
  enabled      set False to switch a source off without deleting it
  needs_key    name of a setting in config.py; the source runs only if it is set
"""

VENUES = {
    # name: {"aliases": [...], "town": ...}
    "Toad's Place": {"aliases": ["toads place", "lillys pad"], "town": "New Haven"},
    "College Street Music Hall": {"aliases": [], "town": "New Haven"},
    "Westville Music Bowl": {"aliases": [], "town": "New Haven"},
    "Shubert Theatre": {"aliases": ["shubert theater"], "town": "New Haven"},
    "Toyota Oakdale Theatre": {"aliases": ["oakdale theatre", "oakdale theater"], "town": "Wallingford"},
    "Cafe Nine": {"aliases": ["cafe 9", "cafe9"], "town": "New Haven"},
    "Space Ballroom": {"aliases": ["the space ballroom", "ballroom at the outer space"], "town": "Hamden"},
    "Firehouse 12": {"aliases": ["firehouse12"], "town": "New Haven"},
    "Three Sheets": {"aliases": [], "town": "New Haven"},
    "Stella Blues": {"aliases": [], "town": "New Haven"},
    "Lyric Hall": {"aliases": ["lyric hall theater"], "town": "New Haven"},
    "Institute Library": {"aliases": [], "town": "New Haven"},
    "Never Ending Books": {"aliases": [], "town": "New Haven"},
    "Morse Recital Hall": {"aliases": [], "town": "New Haven"},
    "Woolsey Hall": {"aliases": [], "town": "New Haven"},
    "Sprague Hall": {"aliases": ["sprague memorial hall"], "town": "New Haven"},
    "Sudler Recital Hall": {"aliases": ["sudler hall"], "town": "New Haven"},
    "Lyman Center": {"aliases": ["john lyman center"], "town": "New Haven"},
    "The Owl Shop": {"aliases": ["owl shop"], "town": "New Haven"},
    "Milford Arts Council": {"aliases": ["milford center for the arts", "milford arts council mac"],
                             "town": "Milford"},
}

SOURCES = [
    # Ticketmaster's free API would add Oakdale and the Bridgeport/Waterbury
    # rooms, but its sign-up wants a business address. Switched on
    # automatically if TICKETMASTER_API_KEY is ever set.
    {"type": "ticketmaster", "name": "Ticketmaster", "priority": 60, "needs_key": "TICKETMASTER_API_KEY"},

    # The big New Haven rooms, read from their own websites.
    {"type": "auto", "venue": "Toad's Place", "url": "https://www.toadsplace.com/", "priority": 80},
    {"type": "auto", "venue": "College Street Music Hall", "url": "https://collegestreetmusichall.com/", "priority": 80},
    {"type": "auto", "venue": "Westville Music Bowl", "url": "https://www.westvillemusicbowl.com/events", "priority": 80},
    # Mostly Broadway and dance; Claude keeps only the music.
    {"type": "auto", "venue": "Shubert Theatre", "url": "https://www.shubert.com/events/all", "priority": 80},

    # Smaller venue websites.
    {"type": "auto", "venue": "Cafe Nine", "url": "https://www.cafenine.com/", "priority": 80},
    {"type": "auto", "venue": "Space Ballroom", "url": "https://www.spaceballroom.com/", "priority": 80},
    {"type": "auto", "venue": "Firehouse 12", "url": "https://firehouse12.com/jazz-series", "priority": 80},
    # lyrichall.com was a parked, for-sale domain as of Dec 2026. Re-enable if
    # Lyric Hall gets a new calendar page.
    {"type": "auto", "venue": "Lyric Hall", "url": "https://www.lyrichall.com/", "priority": 80,
     "enabled": False},
    # Many concerts across several Yale halls (lots of student recitals); this
    # page shows roughly the next 12. Set enabled False if it's too much.
    {"type": "auto", "name": "Yale School of Music", "url": "https://music.yale.edu/concerts", "priority": 70},

    # New England Guitar Society (classical guitar, Milford). Guest-artist
    # concerts are at the Milford Arts Council; the events page sometimes
    # announces member recitals at the Milford and Stratford libraries.
    {"type": "llm", "name": "NEGS guest artists", "url": "https://newenglandguitar.org/guest-artist-series",
     "default_venue": "Milford Arts Council", "genre": "Classical guitar", "priority": 80},
    {"type": "llm", "name": "NEGS events", "url": "https://newenglandguitar.org/events",
     "genre": "Classical guitar", "priority": 70},

    # Community calendars with iCal feeds. They cover jazz at Firehouse 12,
    # Three Sheets, Stella Blues, Cafe Nine, the Institute Library and more.
    {"type": "ics", "name": "Jazz Haven", "url": "https://jazzhaven.org/events/?ical=1",
     "aggregator": True, "priority": 30},
    {"type": "ics", "name": "Hartford Jazz Society", "url": "https://hartfordjazzsociety.com/events/?ical=1",
     "aggregator": True, "priority": 30},

    # Arts Council of Greater New Haven calendar: broad, includes non-music.
    {"type": "llm", "name": "New Haven Arts calendar", "url": "https://events.newhavenarts.org/",
     "aggregator": True, "priority": 20, "enabled": False},
]
