"""Usage:
  python3 -m nhmusic                    fetch all sources, write docs/
  python3 -m nhmusic --only "Cafe Nine" test one source and print what it finds
  python3 -m nhmusic --demo             offline sample data, to preview the page
"""
from __future__ import annotations

import argparse
import sys
import tempfile
import traceback
from datetime import timedelta
from pathlib import Path

from . import config, merge, render, spotify
from .models import Event, SourceSkipped, norm, today
from .sources import run_source, source_name
from .store import Store
from .venues import SOURCES


def collect(sources: list, store, verbose: bool) -> tuple:
    events, report = [], []
    for src in sources:
        name = source_name(src)
        try:
            found, how = run_source(src, store)
            events.extend(found)
            store.source_put(name, found, how)
            report.append({"name": name, "count": len(found), "method": how, "error": None})
            print(f"  {name}: {len(found)} event{'' if len(found) == 1 else 's'} via {how}")
        except Exception as e:  # one bad source must not sink the run
            msg = str(e) or e.__class__.__name__
            saved = store.source_get(name, config.STALE_OK_DAYS)
            if saved and not isinstance(e, SourceSkipped):
                # Site down or broken today: keep showing what it listed recently.
                found, how, on = saved
                events.extend(found)
                note = f"{msg}; showing the {len(found)} listings saved on {on}"
                report.append({"name": name, "count": len(found), "method": how, "error": note})
                print(f"  {name}: failed ({msg}); reusing {len(found)} saved listings from {on}")
            else:
                report.append({"name": name, "count": 0, "method": "", "error": msg})
                print(f"  {name}: skipped ({msg})")
            if verbose:
                traceback.print_exc()
    return events, report


def demo_events() -> list:
    """Fictional bands at real venues, dated from today, for previewing the page."""
    t = today()
    rows = [
        (0, "Glass Orchard", ["Glass Orchard", "Penny Static"], "Cafe Nine", "20:00", "$15 adv / $20 door"),
        (0, "Nadia Kerr Quartet", [], "Firehouse 12", "20:30", "$25"),
        (0, "The Treadwell Kids", ["The Treadwell Kids", "Lowlight Radio", "Mirabel"], "Space Ballroom", "19:00", "$18"),
        (2, "Harbor Signal: Long Way Home Tour", ["Harbor Signal", "Quiet Dials"], "College Street Music Hall", "20:00", "$35\u2013$59"),
        (3, "Wooster Square Ramblers", [], "Three Sheets", "21:00", None),
        (3, "Parallel Elms", ["Parallel Elms", "Sunday Tellers"], "Toad's Place", "19:30", "$28"),
        (5, "Weekend Jazz Jam", [], "Cafe Nine", "16:00", "Free"),
        (8, "Yale Guitar Ensemble", [], "Morse Recital Hall", "19:30", "Free"),
        (11, "Copper Lantern", ["Copper Lantern", "Ada Vance"], "Space Ballroom", "20:00", "$20"),
        (16, "Elm City Brass Collective", [], "Lyric Hall", "19:00", "$15"),
        (24, "Marigold Static", ["Marigold Static", "Fern Hollow"], "Toad's Place", "20:00", "$30\u2013$45"),
        (33, "Northbound Choir", [], "Westville Music Bowl", None, None),
        (41, "Low Bridge Trio", [], "Firehouse 12", "20:30", "$20"),
    ]
    out = []
    for i, (offset, title, perf, venue, time, price) in enumerate(rows):
        e = Event(title=title, date=(t + timedelta(days=offset)).isoformat(), time=time,
                  venue=venue, performers=perf, price=price, url="https://example.com/",
                  source="Sample data")
        e.genre = "Jazz" if "Jazz" in title or "Quartet" in title or "Trio" in title else None
        out.append(e)
    games = [  # fictional opponents
        (1, "Yale vs. Kestrel State", "Ingalls Rink", "19:00", "Hockey", "Men's hockey"),
        (1, "Yale vs. Kestrel State", "Ingalls Rink", "16:00", "Hockey", "Women's hockey"),
        (2, "Wolf Pack vs. Riverton Owls", "PeoplesBank Arena", "19:00", "Hockey", "AHL hockey"),
        (4, "Westchester Knicks vs. Lakeshore Comets", "Westchester County Center", "19:00",
         "Basketball", "G League basketball"),
        (4, "Yale vs. Northfield", "Brady Squash Center", "13:00", "Squash", "Women's squash"),
        (10, "Quinnipiac vs. Granite Tech", "M&T Bank Arena", "19:00", "Hockey", "Men's hockey"),
        (12, "Yale vs. Bayside", "Cullman-Heyman Tennis Center", "12:00", "Tennis", "Men's tennis"),
    ]
    for offset, title, venue, time in [(3, "Dana Pruitt: Late Bloomer Tour", "Stress Factory", "19:30"),
                                       (5, "Improv Night", "Sea Tea Comedy Theater", "20:00")]:
        out.append(Event(title=title, date=(t + timedelta(days=offset)).isoformat(), time=time, venue=venue,
                         url="https://example.com/", genre="Comedy", category="comedy", source="Sample data"))
    for offset, title, venue, time, sport, label in games:
        out.append(Event(title=title, date=(t + timedelta(days=offset)).isoformat(), time=time,
                         venue=venue, url="https://example.com/", genre=label, sport=sport,
                         category="sports", source="Sample data"))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="nhmusic", description="New Haven live music listings")
    ap.add_argument("--only", help="run just the source with this name (or venue), print results, write nothing")
    ap.add_argument("--demo", action="store_true", help="render sample data without fetching anything")
    ap.add_argument("--out", type=Path, default=config.OUTPUT_DIR, help="output folder (default docs/)")
    ap.add_argument("--verbose", action="store_true", help="print full errors")
    args = ap.parse_args(argv)

    if args.demo:
        events = merge.merge(demo_events())
        spotify.add_links(events, None)  # search links only; no network
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "demo.sqlite")
            created = (today() - timedelta(days=30)).isoformat()
            store.db.execute("INSERT INTO meta VALUES ('created', ?)", (created,))
            store.assign_ids(events)
            recent = (today() - timedelta(days=2)).isoformat()
            for i, e in enumerate(events):  # pretend a few were announced recently
                e.first_seen = recent if i % 4 == 1 else created
            render.write_all(events, created, [], args.out, demo=True)
            store.close()
        print(f"Wrote sample page to {args.out / 'index.html'}")
        return 0

    sources = [s for s in SOURCES if s.get("enabled", True)
               and (not s.get("needs_key") or getattr(config, s["needs_key"], ""))]
    if args.only:
        sources = [s for s in SOURCES if norm(args.only) in (norm(source_name(s)), norm(s.get("venue")))]
        if not sources:
            print(f"No source named {args.only!r}. Names: " + ", ".join(source_name(s) for s in SOURCES))
            return 2

    print("Fetching listings")
    store = Store(config.DB_PATH)
    raw, report = collect(sources, store, args.verbose)
    events = merge.merge(raw)

    if args.only:
        for e in events:
            hear = spotify.listen_name(e)
            print(f"{e.date} {e.time or '     '}  {e.title}  [{e.venue}]  {e.price or ''}  {e.url or ''}"
                  + (f"  (listen: {hear})" if hear else ""))
        print(f"{len(events)} upcoming events after cleanup")
        store.close()
        return 0

    if not events:
        print("No events from any source; leaving the existing page untouched.")
        store.close()
        return 1

    note = spotify.add_links(events, store)
    print(f"  Spotify: {note}")
    report.append({"name": "Spotify links", "count": sum(1 for e in events if e.spotify_id),
                   "method": note, "error": None, "kind": "spotify"})

    created = store.assign_ids(events)
    render.write_all(events, created, report, args.out)
    store.close()
    print(f"Wrote {len(events)} shows to {args.out}/ (index.html, events.ics, events.json)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
