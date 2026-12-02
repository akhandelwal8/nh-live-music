"""Minor-league baseball home games from MLB's public Stats API (no key needed)."""
from __future__ import annotations

from urllib.parse import urlencode

from .. import fetch
from ..models import Event, SourceSkipped, clean, norm, parse_when, window

API = "https://statsapi.mlb.com/api/v1"


def team_id(sport_id: int, team_name: str) -> int:
    data = fetch.get_json(f"{API}/teams?{urlencode({'sportId': sport_id})}")
    want = norm(team_name)
    for t in data.get("teams") or []:
        if want and want in norm(t.get("name")):
            return t["id"]
    raise SourceSkipped(f"no team named {team_name!r} at this level in MLB's data")


def fetch_events(source: dict) -> list:
    sport_id = source.get("sport_id", 12)  # 12 = Double-A
    tid = team_id(sport_id, source["team_name"])
    start, end = window()
    q = urlencode({"sportId": sport_id, "teamId": tid, "startDate": start.isoformat(),
                   "endDate": end.isoformat(), "hydrate": "venue"})
    data = fetch.get_json(f"{API}/schedule?{q}")
    return parse_schedule(data, tid, source)


def parse_schedule(data: dict, tid: int, source: dict) -> list:
    out = []
    for d in data.get("dates") or []:
        for g in d.get("games") or []:
            teams = g.get("teams") or {}
            if (teams.get("home") or {}).get("team", {}).get("id") != tid:
                continue  # away game
            status = g.get("status") or {}
            if "cancel" in (status.get("detailedState") or "").lower():
                continue
            when = parse_when(g.get("gameDate"))
            day = g.get("officialDate") or d.get("date") or (when and when[0])
            time = None if status.get("startTimeTBD") else (when[1] if when else None)
            away = clean((teams.get("away") or {}).get("team", {}).get("name"))
            out.append(Event(
                title=f"{source['team']} vs. {away}" if away else f"{source['team']} home game",
                date=day, time=time,
                venue=clean((g.get("venue") or {}).get("name")) or source.get("default_venue") or source["team"],
                url=source.get("tickets_url"),
                genre=source.get("label"), category="sports", sport=source.get("sport"),
                source=source.get("name") or source["team"],
            ))
    return out
