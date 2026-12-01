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


if __name__ == "__main__":
    unittest.main()
