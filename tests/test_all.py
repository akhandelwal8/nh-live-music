"""Offline tests. Run with:  python3 -m unittest discover tests"""
import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from nhmusic import merge, render
from nhmusic.models import Event, parse_when, similar, today
from nhmusic.sources import htmltext, ics, llm, structured, ticketmaster
from nhmusic.store import Store

T = today()
D1 = (T + timedelta(days=3)).isoformat()
D2 = (T + timedelta(days=10)).isoformat()
D1c = D1.replace("-", "")


class Parsing(unittest.TestCase):
    def test_parse_when(self):
        self.assertEqual(parse_when("2026-12-05"), ("2026-12-05", None))
        self.assertEqual(parse_when("2026-12-05T20:00:00-05:00"), ("2026-12-05", "20:00"))
        self.assertEqual(parse_when("2026-12-06T01:00:00Z"), ("2026-12-05", "20:00"))
        self.assertEqual(parse_when("2026-12-05T20:30:00.000-0500"), ("2026-12-05", "20:30"))

    def test_ics(self):
        feed = (
            "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\n"
            f"DTSTART;TZID=America/New_York:{D1c}T203000\r\n"
            "SUMMARY:Firehouse 12 Spring Jazz Series\r\n"
            "LOCATION:Firehouse 12\\, 45 Crown St\\, New Ha\r\n ven\r\n"
            "URL:https://jazzhaven.org/event/x/\r\nEND:VEVENT\r\n"
            "BEGIN:VEVENT\r\n"
            f"DTSTART:{D1c}T230000Z\r\nSUMMARY:Late set\r\nLOCATION:Hartford\\, CT\r\nEND:VEVENT\r\n"
            f"BEGIN:VEVENT\r\nDTSTART;VALUE=DATE:{D1c}\r\nSUMMARY:All day fest\r\n"
            "STATUS:CANCELLED\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
        evs = ics.parse_events(feed, {"name": "Jazz Haven"})
        self.assertEqual(len(evs), 2)
        self.assertEqual(evs[0].location, "Firehouse 12, 45 Crown St, New Haven")
        self.assertEqual((evs[0].date, evs[0].time), (D1, "20:30"))
        self.assertEqual(evs[1].time, "18:00")  # 23:00 UTC in winter

    def test_jsonld(self):
        data = {"@context": "https://schema.org", "@graph": [
            {"@type": "WebPage", "name": "Shows"},
            {"@type": "MusicEvent", "name": "Glass Orchard", "startDate": f"{D1}T20:00:00-05:00",
             "url": "/shows/glass-orchard",
             "location": {"@type": "Place", "name": "Cafe Nine",
                          "address": {"addressLocality": "New Haven"}},
             "performer": [{"name": "Glass Orchard"}, {"name": "Penny Static"}],
             "offers": {"lowPrice": "15", "highPrice": "20", "url": "https://tix.example/1"}},
            {"@type": "Event", "name": "Cancelled thing", "startDate": D1,
             "eventStatus": "https://schema.org/EventCancelled"}]}
        page = f'<html><script type="application/ld+json">{json.dumps(data)}</script></html>'
        evs = structured.jsonld_events(page, "https://www.cafenine.com/", {"venue": "Cafe Nine"})
        self.assertEqual(len(evs), 1)
        e = evs[0]
        self.assertEqual((e.title, e.time, e.price), ("Glass Orchard", "20:00", "$15\u2013$20"))
        self.assertEqual(e.url, "https://www.cafenine.com/shows/glass-orchard")
        self.assertEqual(e.support, ["Penny Static"])

    def test_squarespace(self):
        from datetime import datetime
        from nhmusic.models import TZ
        ms = int(datetime.fromisoformat(f"{D1}T20:30:00").replace(tzinfo=TZ).timestamp() * 1000)
        payload = {"upcoming": [{"id": "a", "title": "Mary &amp; Co", "startDate": ms,
                                 "fullUrl": "/jazz-series/x", "location": {"addressTitle": "Firehouse 12"}}]}
        with mock.patch("nhmusic.fetch.get_json", return_value=payload):
            evs = structured.squarespace_events("https://firehouse12.com/jazz-series", {"venue": "Firehouse 12"})
        self.assertEqual((evs[0].title, evs[0].date, evs[0].time), ("Mary & Co", D1, "20:30"))
        self.assertEqual(evs[0].url, "https://firehouse12.com/jazz-series/x")

    def test_ticketmaster_convert(self):
        raw = {"name": "Parallel Elms", "url": "https://tm.example/e",
               "dates": {"start": {"localDate": D1, "localTime": "19:30:00"}, "status": {"code": "onsale"}},
               "priceRanges": [{"min": 28.0, "max": 45.5}],
               "classifications": [{"genre": {"name": "Rock"}}],
               "_embedded": {"venues": [{"name": "Toad's Place", "city": {"name": "New Haven"}}],
                             "attractions": [{"name": "Parallel Elms"}, {"name": "Sunday Tellers"}]}}
        e = ticketmaster.convert(raw, {"name": "Ticketmaster"})
        self.assertEqual((e.time, e.price, e.genre, e.venue), ("19:30", "$28\u2013$45.50", "Rock", "Toad's Place"))
        raw["name"] = "Parallel Elms - Parking Pass"
        self.assertIsNone(ticketmaster.convert(raw, {}))

    def test_page_text_keeps_links(self):
        html = ('<html><head><title>Cafe</title><style>.x{}</style></head><body>'
                '<div>Fri Dec 4</div><div><a href="/e/1">Glass Orchard</a> $15</div>'
                '<script>var x=1</script></body></html>')
        text = htmltext.page_text(html, "https://www.cafenine.com/")
        self.assertIn("Glass Orchard <https://www.cafenine.com/e/1>", text)
        self.assertNotIn("var x", text)

    def test_llm_reply_parsing(self):
        reply = ("```json\n{\"events\": [{\"title\": \"Glass Orchard\", \"date\": \"%s\", \"time\": \"8:00\","
                 " \"performers\": [\"Glass Orchard\"], \"url\": null, \"price\": \"$15\", \"is_music\": true},"
                 " {\"title\": \"Trivia night\", \"date\": \"%s\", \"is_music\": false},"
                 " {\"title\": \"Bad date\", \"date\": \"Dec 4\"}]}\n```" % (D1, D1))
        evs = llm.to_events(llm.parse_reply(reply), {"venue": "Cafe Nine"}, "https://www.cafenine.com/")
        self.assertEqual(len(evs), 1)
        self.assertEqual((evs[0].time, evs[0].url), ("08:00", "https://www.cafenine.com/"))

    def test_llm_cache(self):
        page = ("<html><body><p>Fri Dec 4: Glass Orchard, 8pm, $15</p>"
                "<p>Sat Dec 5: Saturday Jazz Jam, 4pm, free</p></body></html>")
        reply = json.dumps({"events": [{"title": "Glass Orchard", "date": D1, "time": "20:00"}]})
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "t.sqlite")
            with mock.patch.object(llm, "call_claude", return_value=reply) as call:
                a = llm.extract(page, "https://x.example/", {"venue": "Cafe Nine"}, store)
                b = llm.extract(page, "https://x.example/", {"venue": "Cafe Nine"}, store)
            self.assertEqual(call.call_count, 1)  # second run used the cache
            self.assertEqual(len(a), len(b), 1)
            store.close()


class Merging(unittest.TestCase):
    def ev(self, title, venue, day=D1, time=None, priority=50, aggregator=False, location=None, **kw):
        return Event(title=title, date=day, venue=venue, time=time, priority=priority,
                     aggregator=aggregator, location=location, **kw)

    def test_venue_aliases(self):
        e = self.ev("Show", "Café 9, 250 State St, New Haven")
        self.assertEqual(merge.canonical_venue(e), ("Cafe Nine", True))
        e = self.ev("Recital", "Morse Recital Hall - Yale University 470 College Street")
        self.assertEqual(merge.canonical_venue(e)[0], "Morse Recital Hall")

    def test_duplicates_and_area(self):
        events = [
            self.ev("Mary Halvorson: Canis Major", "Firehouse 12", time="20:30", priority=80, price="$25"),
            self.ev("Firehouse 12 Spring Jazz Series", "Firehouse 12, 45 Crown St, New Haven",
                    time="20:30", priority=30, aggregator=True, url="https://jazzhaven.org/x"),
            self.ev("Mary Halvorson", "Firehouse 12", priority=60, url="https://tm.example/1"),
            self.ev("Bob Ahern Quartet", "Lighthouse Inn, New London, CT", priority=30, aggregator=True),
            self.ev("Jazz Jam at Cafe Nine", "CT", priority=30, aggregator=True, location="CT"),
            self.ev("Upstairs: Static Garden", "Toad's Place", priority=60),
            self.ev("Parallel Elms", "Toad's Place", priority=60),
            self.ev("Way too far ahead", "Cafe Nine", day=(T + timedelta(days=400)).isoformat()),
        ]
        out = merge.merge(events)
        titles = [e.title for e in out]
        self.assertEqual(titles.count("Mary Halvorson: Canis Major"), 1)
        self.assertNotIn("Firehouse 12 Spring Jazz Series", titles)
        self.assertNotIn("Bob Ahern Quartet", titles)       # New London is out of area
        self.assertIn("Jazz Jam at Cafe Nine", titles)      # venue found in the title
        self.assertIn("Upstairs: Static Garden", titles)    # two shows, same night, same venue
        self.assertIn("Parallel Elms", titles)
        self.assertNotIn("Way too far ahead", titles)
        mary = out[titles.index("Mary Halvorson: Canis Major")]
        self.assertEqual(mary.price, "$25")
        self.assertEqual(mary.url, "https://tm.example/1")  # filled from the duplicate

    def test_similar(self):
        self.assertGreater(similar("The Parallel Elms", "Parallel Elms"), 0.9)
        self.assertLess(similar("Glass Orchard", "Copper Lantern"), 0.5)


class StoreAndRender(unittest.TestCase):
    def test_stable_ids_and_new_badge(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.sqlite"
            s = Store(path)
            s.db.execute("INSERT INTO meta VALUES ('created', ?)", ((T - timedelta(days=20)).isoformat(),))
            first = [Event(title="Glass Orchard", date=D1, venue="Cafe Nine")]
            created = s.assign_ids(first)
            uid = first[0].uid
            s.db.execute("UPDATE events SET first_seen=?", ((T - timedelta(days=10)).isoformat(),))
            s.close()

            s = Store(path)
            again = [Event(title="Glass Orchard (album release)", date=D1, venue="Cafe Nine"),
                     Event(title="Copper Lantern", date=D2, venue="Space Ballroom")]
            s.assign_ids(again)
            self.assertEqual(again[0].uid, uid)  # same show, retitled: same id
            self.assertFalse(render.is_new(again[0], created))
            self.assertTrue(render.is_new(again[1], created))
            s.close()

    def test_render_outputs(self):
        e = Event(title="Ampersand & <Friends>", date=D1, time="20:00", venue="Cafe Nine",
                  performers=["Ampersand & <Friends>", "Opener, With Comma"], url="https://x.example/",
                  uid="abc", first_seen=T.isoformat())
        with tempfile.TemporaryDirectory() as tmp:
            render.write_all([e], T.isoformat(), [{"name": "Cafe Nine", "count": 1, "method": "test", "error": None}],
                             Path(tmp))
            page = (Path(tmp) / "index.html").read_text()
            self.assertIn("Ampersand &amp; &lt;Friends&gt;", page)
            self.assertIn("with Opener, With Comma", page)
            cal = (Path(tmp) / "events.ics").read_bytes().decode()
            self.assertIn("SUMMARY:Ampersand & <Friends> at Cafe Nine", cal)
            self.assertIn("With Opener\\, With Comma", cal.replace("\r\n ", ""))
            self.assertTrue(all(len(l.encode()) <= 75 for l in cal.split("\r\n")))


class Review2026(unittest.TestCase):
    """Fixes and features from the December 2026 review."""

    def test_ticketmaster_uses_a_point_not_a_zip(self):
        self.assertEqual(ticketmaster.geohash(57.64911, 10.40744, 11), "u4pruydqqvj")  # reference value
        seen = {}
        def fake(url, **kw):
            seen["url"] = url
            return {"page": {"totalPages": 1}}
        with mock.patch.object(ticketmaster.config, "TICKETMASTER_API_KEY", "k"), \
                mock.patch("nhmusic.fetch.get_json", side_effect=fake):
            ticketmaster.fetch_events({"name": "Ticketmaster"})
        self.assertIn("geoPoint=drk4uxcw", seen["url"])
        self.assertIn("radius=20", seen["url"])
        self.assertNotIn("postalCode", seen["url"])

    def test_ticketmaster_spotify_link(self):
        sid = "4Z8W4fKeB5YxbusRsdQVPb"
        raw = {"name": "Deer Tick", "dates": {"start": {"localDate": D1, "localTime": "20:00:00"}},
               "_embedded": {"venues": [{"name": "Toad's Place"}], "attractions": [
                   {"name": "Deer Tick", "externalLinks": {"spotify": [{"url": f"https://open.spotify.com/artist/{sid}"}]}}]}}
        e = ticketmaster.convert(raw, {})
        self.assertEqual(e.spotify_id, sid)

    def test_listen_names(self):
        from nhmusic.spotify import listen_name, add_links
        cases = {
            ("Static Dress: Injury Episode USA Tour", ()): "Static Dress",
            ("Bluegrass In-The-Round with Bugs On A Log", ("Bugs On A Log",)): "Bugs On A Log",
            ("Terri Rauschenbach, trumpet", ()): "Terri Rauschenbach",
            ("Allison, Cardenas & Nash", ()): "Allison, Cardenas & Nash",
            ("Florence + the Machine", ("Florence + the Machine",)): "Florence + the Machine",
            ("Saturday Jazz Jam ft. Aquintet Music", ()): None,
            ("Saturday Jazz Jam ft. Aquintet Music", ("Aquintet Music",)): "Aquintet Music",
            ("Fall 2026 Season Pass", ()): None,
            ("Jazz at Three Sheets", ()): None,
            ("Real Art Ways Weekly Jazz Series", ()): None,
            ("Kevin Saint James Band at The Owl Shop", ()): "Kevin Saint James Band",
        }
        for (title, perf), want in cases.items():
            ev = Event(title=title, date=D1, venue="x", performers=list(perf))
            self.assertEqual(listen_name(ev), want, title)
        evs = [Event(title="Static Dress: Tour", date=D1, venue="x"), Event(title="Open Mic", date=D1, venue="x")]
        add_links(evs, None)
        self.assertEqual(evs[0].spotify_url, "https://open.spotify.com/search/Static%20Dress")
        self.assertIsNone(evs[1].spotify_url)

    def test_spotify_lookup_exact_match_and_cache(self):
        from nhmusic import spotify
        reply = {"artists": {"items": [{"name": "Deer Tick Tribute", "id": "A" * 22},
                                       {"name": "Deer Tick", "id": "B" * 22}]}}
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "t.sqlite")
            with mock.patch.object(spotify.config, "SPOTIFY_CLIENT_ID", "id"), \
                    mock.patch.object(spotify.config, "SPOTIFY_CLIENT_SECRET", "secret"), \
                    mock.patch("nhmusic.fetch.post_form", return_value={"access_token": "t"}), \
                    mock.patch("nhmusic.fetch.get_json", return_value=reply) as search, \
                    mock.patch("time.sleep"):
                a = [Event(title="Deer Tick", date=D1, venue="x")]
                spotify.add_links(a, store)
                b = [Event(title="Deer Tick", date=D2, venue="y")]
                spotify.add_links(b, store)
            self.assertEqual(a[0].spotify_id, "B" * 22)
            self.assertEqual(b[0].spotify_id, "B" * 22)
            self.assertEqual(search.call_count, 1)  # second run used the cache
            store.close()

    def test_aggregator_kept_when_time_differs(self):
        events = [
            Event(title="Hamell On Trial", date=D1, time="20:00", venue="Cafe Nine", priority=80),
            Event(title="Saturday afternoon session", date=D1, time="16:00", venue="Cafe Nine, 250 State St",
                  priority=30, aggregator=True),
            Event(title="Generic jazz series", date=D1, time="20:30", venue="Cafe Nine", priority=30,
                  aggregator=True),
        ]
        titles = [e.title for e in merge.merge(events)]
        self.assertIn("Saturday afternoon session", titles)  # 4 pm vs 8 pm: different shows
        self.assertNotIn("Generic jazz series", titles)      # 8:30 vs 8 pm: same night's show

    def test_failed_source_reuses_saved_listings(self):
        from nhmusic.__main__ import collect
        src = {"type": "ics", "name": "Jazz Haven", "url": "https://x.example/feed"}
        feed = (f"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART:{D1c}T010000Z\r\nSUMMARY:Owl Shop trio\r\n"
                "LOCATION:The Owl Shop\\, New Haven\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "t.sqlite")
            with mock.patch("nhmusic.fetch.get", return_value=feed):
                ok, _ = collect([src], store, False)
            from nhmusic.fetch import FetchError
            with mock.patch("nhmusic.fetch.get", side_effect=FetchError("HTTP 503")):
                again, report = collect([src], store, False)
            self.assertEqual([e.title for e in again], [e.title for e in ok])
            self.assertIn("saved on", report[0]["error"])
            store.close()

    def test_llm_empty_answer_is_cached_and_default_venue(self):
        page = "<html><body><p>" + "Guest artist concert, March 13, 7:30 PM. " * 3 + "</p></body></html>"
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "t.sqlite")
            with mock.patch.object(llm, "call_claude", return_value='{"events": []}') as call:
                llm.extract(page, "https://x.example/", {"name": "NEGS"}, store)
                llm.extract(page, "https://x.example/", {"name": "NEGS"}, store)
            self.assertEqual(call.call_count, 1)
            store.close()
        evs = llm.to_events([{"title": "Ana Maria Rosado", "date": D2, "time": "19:30", "venue": None,
                              "url": "javascript:alert(1)"}],
                            {"name": "NEGS guest artists", "default_venue": "Milford Arts Council"},
                            "https://newenglandguitar.org/guest-artist-series")
        self.assertEqual(evs[0].venue, "Milford Arts Council")
        self.assertEqual(evs[0].url, "https://newenglandguitar.org/guest-artist-series")

    def test_render_listen_and_player(self):
        e = Event(title="Deer Tick", date=D1, time="20:00", venue="Space Ballroom",
                  url="javascript:alert(1)", spotify_id="B" * 22,
                  spotify_url="https://open.spotify.com/artist/" + "B" * 22, uid="u1", first_seen=T.isoformat())
        f = Event(title="Glass Orchard", date=D1, time="21:00", venue="Cafe Nine",
                  spotify_url="https://open.spotify.com/search/Glass%20Orchard", uid="u2", first_seen=T.isoformat())
        page = render.html_page([e, f], T.isoformat(), [])
        self.assertNotIn("javascript:alert", page)
        self.assertIn('data-artist="' + "B" * 22, page)
        self.assertIn("Listen on Spotify", page)
        self.assertIn('class="home"', page)
        self.assertIn('id="calgrid"', page)  # calendar view
        self.assertIn('data-app="spotify:artist:' + "B" * 22, page)  # opens the desktop app
        self.assertIn('data-app="spotify:search:Glass%20Orchard"', page)


class Sports(unittest.TestCase):
    def nearest(self, weekday: int, start: int = 2):
        """A date at least `start` days ahead falling on this weekday (0 = Monday)."""
        d = T + timedelta(days=start)
        while d.weekday() != weekday:
            d += timedelta(days=1)
        return d.isoformat()

    def test_home_games_only_and_titles(self):
        from nhmusic.venues import _yale
        src = _yale("mens-ice-hockey", "Hockey", "Men's hockey", "Ingalls Rink", fixed=True)
        items = [
            {"date": D1, "time": "19:00", "opponent": "#4 Harvard", "home": True, "venue": None},
            {"date": D1, "time": "19:00", "opponent": "Brown", "home": False},
            {"date": D2, "time": None, "opponent": "Cornell", "home": None},  # neutral: dropped
        ]
        evs = llm.to_games(items, src, "https://yalebulldogs.com/x")
        self.assertEqual(len(evs), 1)
        e = evs[0]
        self.assertEqual((e.title, e.venue, e.category, e.sport, e.genre),
                         ("Yale vs. #4 Harvard", "Ingalls Rink", "sports", "Hockey", "Men's hockey"))

    def test_weekend_tennis_and_moved_home_games(self):
        from nhmusic.venues import _yale, WEEKENDS
        src = _yale("mens-tennis", "Tennis", "Men's tennis", "Cullman-Heyman Tennis Center", weekdays=WEEKENDS)
        sat, wed = self.nearest(5), self.nearest(2)
        evs = llm.to_games([{"date": sat, "opponent": "Brown", "home": True},
                            {"date": wed, "opponent": "Quinnipiac", "home": True}], src, "https://x/")
        self.assertEqual([e.date for e in evs], [sat])
        knicks = {"team": "Westchester Knicks", "category": "sports", "sport": "Basketball",
                  "label": "G League basketball", "venue": "Westchester County Center",
                  "venue_match": ["county center", "white plains"]}
        evs = llm.to_games([{"date": D1, "opponent": "Maine Celtics", "home": True, "venue": "Nassau Coliseum"},
                            {"date": D2, "opponent": "Raptors 905", "home": True, "venue": None}], knicks, "https://x/")
        self.assertEqual([e.title for e in evs], ["Westchester Knicks vs. Raptors 905"])

    def test_arena_page_counts_as_home(self):
        src = {"team": "Wolf Pack", "category": "sports", "sport": "Hockey", "label": "AHL hockey",
               "venue": "PeoplesBank Arena", "all_home": True}
        evs = llm.to_games([{"date": D1, "time": "18:00", "opponent": "Springfield Thunderbirds", "home": None}],
                           src, "https://www.peoplesbankarena.com/events")
        self.assertEqual(evs[0].title, "Wolf Pack vs. Springfield Thunderbirds")

    def test_mlb_home_games(self):
        from nhmusic.sources import mlb
        g = lambda home, away, day, utc, tbd=False, state="Scheduled": {
            "gameDate": f"{day}T{utc}Z", "officialDate": day,
            "status": {"detailedState": state, "startTimeTBD": tbd},
            "teams": {"home": {"team": {"id": home, "name": "x"}}, "away": {"team": {"id": 1, "name": away}}},
            "venue": {"name": "Dunkin' Park"}}
        data = {"dates": [{"date": D1, "games": [
            g(538, "Portland Sea Dogs", D1, "17:05:00"), g(538, "Portland Sea Dogs", D1, "21:00:00", tbd=True),
            g(999, "Hartford Yard Goats", D1, "23:00:00"), g(538, "Reading", D1, "23:30:00", state="Cancelled")]}]}
        src = {"team": "Yard Goats", "label": "Double-A baseball", "sport": "Baseball"}
        evs = mlb.parse_schedule(data, 538, src)
        self.assertEqual([(e.title, e.time) for e in evs],
                         [("Yard Goats vs. Portland Sea Dogs", "12:05"), ("Yard Goats vs. Portland Sea Dogs", None)])
        self.assertEqual(len(merge.merge(evs)), 2)  # doubleheader stays two games

    def test_mens_and_womens_games_stay_separate(self):
        mk = lambda label, t: Event(title="Yale vs. Harvard", date=D1, time=t, venue="Ingalls Rink",
                                    category="sports", sport="Hockey", genre=label)
        out = merge.merge([mk("Men's hockey", "19:00"), mk("Women's hockey", "16:00"),
                           Event(title="Yale vs. Harvard", date=D1, venue="Ingalls Rink")])
        self.assertEqual(len(out), 3)
        with tempfile.TemporaryDirectory() as tmp:
            s = Store(Path(tmp) / "t.sqlite")
            s.assign_ids(out)
            self.assertEqual(len({e.uid for e in out}), 3)
            s.close()

    def test_page_has_music_sports_switch(self):
        evs = [Event(title="Glass Orchard", date=D1, venue="Cafe Nine", uid="a"),
               Event(title="Yale vs. Harvard", date=D1, venue="Ingalls Rink", uid="b",
                     category="sports", sport="Hockey", genre="Men's hockey")]
        page = render.html_page(evs, T.isoformat(), [])
        self.assertIn('class="seg catfilter"', page)
        self.assertIn('<option value="Hockey">Hockey</option>', page)
        self.assertIn('data-cat="sports" data-sport="Hockey"', page)
        self.assertIn("1 music show and 1 game.", page)
        cal = render.ics_text(evs)
        self.assertIn("SUMMARY:Yale vs. Harvard (Men's hockey) at Ingalls Rink", cal.replace("\r\n ", ""))

    def test_backup_url_is_tried(self):
        from nhmusic import sources
        src = {"type": "llm", "category": "sports", "team": "Yale", "sport": "Squash", "label": "Men's squash",
               "name": "Yale men's squash", "url": "https://a.example/text", "urls": ["https://a.example/"]}
        page = "<html><body><p>" + "Schedule: Yale vs Harvard, home. " * 5 + "</p></body></html>"
        reply = json.dumps({"games": [{"date": D1, "time": "13:00", "opponent": "Harvard", "home": True}]})
        def fake_get(url, **kw):
            if url.endswith("/text"):
                from nhmusic.fetch import FetchError
                raise FetchError("HTTP 404 from " + url)
            return page
        with mock.patch("nhmusic.fetch.get", side_effect=fake_get), \
                mock.patch.object(llm, "call_claude", return_value=reply):
            evs, how = sources.run_source(src, None)
        self.assertEqual(evs[0].title, "Yale vs. Harvard")
        self.assertIn("backup address", how)


class Comedy(unittest.TestCase):
    def test_comedy_kept_and_labelled_at_music_venues(self):
        items = [{"title": "Brian Regan", "date": D1, "time": "20:00", "kind": "comedy"},
                 {"title": "CHVRCHES", "date": D1, "time": "20:00", "kind": "music"},
                 {"title": "Bingo Loco", "date": D1, "kind": "other"}]
        evs = llm.to_events(items, {"venue": "College Street Music Hall"}, "https://x/")
        self.assertEqual([(e.title, e.category) for e in evs], [("Brian Regan", "comedy"), ("CHVRCHES", "music")])
        self.assertEqual(evs[0].genre, "Comedy")

    def test_comedy_club_source_is_all_comedy(self):
        from nhmusic import sources
        data = {"@context": "https://schema.org", "@type": "Event", "name": "Joe List",
                "startDate": f"{D1}T19:30:00-05:00"}
        page = f'<script type="application/ld+json">{json.dumps(data)}</script>'
        src = {"type": "auto", "category": "comedy", "venue": "Stress Factory", "url": "https://x.example/"}
        with mock.patch("nhmusic.fetch.get", return_value=page):
            evs, how = sources.run_source(src, None)
        self.assertEqual((evs[0].category, evs[0].genre), ("comedy", "Comedy"))

    def test_jazz_calendars_same_event_merges(self):
        a = Event(title="Cafe Nine Jazz Jam", date=D1, time="16:00", venue="Cafe Nine, 250 State St",
                  aggregator=True, priority=30, source="Jazz Haven")
        b = Event(title="Jazz Jam at Cafe Nine", date=D1, time="16:00", venue="CT", location="CT",
                  aggregator=True, priority=30, source="Hartford Jazz Society")
        c = Event(title="Quattro's Jazz Brunch", date=D1, time="12:00", venue="Quattro’s Italian Restaurant, Guilford",
                  aggregator=True, priority=30, source="Jazz Haven")
        d = Event(title="Dr. G’s Jazz Brunch", date=D1, time="12:00",
                  venue="Quattro’s Italian Restaurant & Wine Bar, 14 Water Street, Guilford",
                  aggregator=True, priority=30, source="Hartford Jazz Society")
        self.assertEqual(len(merge.merge([a, b, c, d])), 2)

    def test_comedy_in_filter_and_summary(self):
        evs = [Event(title="Glass Orchard", date=D1, venue="Cafe Nine", uid="a"),
               Event(title="Joe List", date=D1, venue="Stress Factory", uid="b", category="comedy", genre="Comedy"),
               Event(title="Yale vs. Harvard", date=D1, venue="Ingalls Rink", uid="c",
                     category="sports", sport="Hockey", genre="Men's hockey")]
        page = render.html_page(evs, T.isoformat(), [])
        self.assertIn('data-cat="comedy" aria-pressed="false">Comedy</button>', page)
        self.assertIn("1 music show, 1 comedy show and 1 game.", page)
        self.assertIn('<article class="show comedy" data-cat="comedy"', page)


if __name__ == "__main__":
    unittest.main()
