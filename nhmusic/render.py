"""Write the listings page (index.html), calendar feed (events.ics) and events.json."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from html import escape
from itertools import groupby
from pathlib import Path

from . import config
from .models import TZ, safe_url, today
from .spotify import listen_name

# ---------------------------------------------------------------- helpers


def fmt_time(t: str | None) -> str:
    if not t:
        return ""
    h, m = map(int, t.split(":"))
    suffix = "am" if h < 12 else "pm"
    h12 = h % 12 or 12
    return f"{h12} {suffix}" if m == 0 else f"{h12}:{m:02d} {suffix}"


def is_new(ev, created: str) -> bool:
    if not ev.first_seen or ev.first_seen <= created:
        return False
    age = (today() - date.fromisoformat(ev.first_seen)).days
    return age < config.NEW_BADGE_DAYS


def long_date(d: date) -> str:
    return f"{d:%A} {d.day} {d:%B}"


# ---------------------------------------------------------------- JSON


def write_json(events: list, path: Path, created: str):
    data = [dict(e.to_dict(), is_new=is_new(e, created)) for e in events]
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")


# ---------------------------------------------------------------- iCal


def _ics_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> str:
    out, cur = [], ""
    for ch in line:
        if len((cur + ch).encode()) > 74:
            out.append(cur)
            cur = " " + ch
        else:
            cur += ch
    out.append(cur)
    return "\r\n".join(out)


def ics_text(events: list) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//nh-live-music//EN",
             "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
             f"X-WR-CALNAME:{_ics_escape(config.SITE_TITLE)}",
             f"X-WR-TIMEZONE:{config.TIMEZONE}",
             "REFRESH-INTERVAL;VALUE=DURATION:PT12H", "X-PUBLISHED-TTL:PT12H"]
    for e in events:
        d = date.fromisoformat(e.date)
        lines += ["BEGIN:VEVENT", f"UID:{e.uid}@nh-live-music", f"DTSTAMP:{stamp}"]
        if e.time:
            h, m = map(int, e.time.split(":"))
            start = datetime(d.year, d.month, d.day, h, m, tzinfo=TZ).astimezone(timezone.utc)
            end = start + timedelta(hours=3)
            lines += [f"DTSTART:{start:%Y%m%dT%H%M%SZ}", f"DTEND:{end:%Y%m%dT%H%M%SZ}"]
        else:
            lines += [f"DTSTART;VALUE=DATE:{d:%Y%m%d}",
                      f"DTEND;VALUE=DATE:{d + timedelta(days=1):%Y%m%d}"]
        desc = []
        if e.support:
            desc.append("With " + ", ".join(e.support))
        if e.price:
            desc.append(e.price)
        if e.url:
            desc.append(e.url)
        desc.append(f"Listed by {e.source}")
        lines += [f"SUMMARY:{_ics_escape(e.title + ' at ' + e.venue)}",
                  f"LOCATION:{_ics_escape(e.venue)}",
                  f"DESCRIPTION:{_ics_escape(chr(10).join(desc))}"]
        if e.url:
            lines.append(f"URL:{e.url}")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(l) for l in lines) + "\r\n"


# ---------------------------------------------------------------- HTML

CSS = r"""
:root{
  --paper:#EDEFF4; --ink:#171B33; --muted:#585E77; --rule:#CDD1DD;
  --accent:#AE1F5E; --marquee:#171B33; --marquee-ink:#F3F4FA; --marquee-muted:#A8AECB;
  --field:#FFFFFF;
  --display:"Big Shoulders Display","Oswald","Arial Narrow","Helvetica Neue",sans-serif;
  --text:"Figtree","Avenir Next","Segoe UI",system-ui,sans-serif;
  color-scheme: light;
}
@media (prefers-color-scheme: dark){
  :root{
    --paper:#10121D; --ink:#E6E8F2; --muted:#9AA0BA; --rule:#272B41;
    --accent:#FF6BA8; --marquee:#1D2137; --marquee-ink:#F3F4FA; --marquee-muted:#A3A9C6;
    --field:#171A29;
    color-scheme: dark;
  }
}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--paper);color:var(--ink);font:400 16px/1.5 var(--text)}
a{color:inherit}
a:focus-visible,button:focus-visible,input:focus-visible,select:focus-visible{
  outline:3px solid var(--accent);outline-offset:2px;border-radius:2px}
.wrap{max-width:780px;margin:0 auto;padding:40px 22px 80px}

.masthead{display:flex;flex-wrap:wrap;align-items:flex-end;justify-content:space-between;gap:16px 24px}
h1{font:800 clamp(34px,6vw,52px)/0.95 var(--display);margin:0;letter-spacing:0.005em}
.updated{color:var(--muted);margin:10px 0 0;font-size:15px}
.subscribe{display:inline-block;font:600 15px/1 var(--text);padding:11px 16px;border:2px solid var(--ink);
  border-radius:999px;text-decoration:none;white-space:nowrap}
.subscribe:hover{background:var(--ink);color:var(--paper)}
.notice{margin:18px 0 0;padding:10px 14px;border-left:4px solid var(--accent);background:var(--field);font-size:15px}

.marquee{margin:34px 0 0;background:var(--marquee);color:var(--marquee-ink);border-radius:6px;
  padding:26px 26px 22px;position:relative}
.marquee::before,.marquee::after{content:"";position:absolute;left:14px;right:14px;height:6px;
  background:radial-gradient(circle,var(--marquee-muted) 1.6px,transparent 2.2px) 0 0/16px 6px repeat-x;opacity:.55}
.marquee::before{top:8px}.marquee::after{bottom:8px}
.marquee h2{font:600 15px/1.3 var(--text);color:var(--marquee-muted);margin:0 0 14px}
.marquee ol{list-style:none;margin:0;padding:0}
.marquee li{display:flex;flex-wrap:wrap;align-items:baseline;gap:2px 16px;padding:6px 0}
.marquee li+li{border-top:1px solid rgba(255,255,255,.12)}
.marquee .bill{font:800 clamp(28px,5.2vw,46px)/1 var(--display);text-decoration:none}
.marquee .bill:hover{text-decoration:underline;text-decoration-thickness:2px;text-underline-offset:4px}
.marquee .where{color:var(--marquee-muted);font-size:15px}
.marquee .more{margin:12px 0 0;color:var(--marquee-muted);font-size:14px}

.tools{display:flex;flex-wrap:wrap;gap:10px 14px;align-items:center;margin:34px 0 6px}
.tools input[type=search],.tools select{font:400 16px/1.2 var(--text);color:var(--ink);background:var(--field);
  border:1px solid var(--rule);border-radius:6px;padding:10px 12px}
.tools input[type=search]{flex:1 1 220px;min-width:0}
.tools label.check{display:flex;gap:8px;align-items:center;font-size:15px;cursor:pointer}
.tools input[type=checkbox]{width:18px;height:18px;accent-color:var(--accent)}
.count{color:var(--muted);font-size:14px;margin:4px 0 0;min-height:1.5em}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}

.month h2{font:800 clamp(40px,8vw,64px)/1 var(--display);color:var(--muted);opacity:.55;margin:44px 0 6px}
.day{display:grid;grid-template-columns:64px 1fr;gap:0 18px;padding:16px 0;border-top:1px solid var(--rule)}
.date{text-align:left}
.date .num{display:block;font:800 44px/0.9 var(--display)}
.date .dow{display:block;font-size:14px;color:var(--muted);margin-top:4px}
.day.today .num,.day.today .dow{color:var(--accent)}
.show+.show{margin-top:16px}
.show .title{font:700 26px/1.08 var(--display);text-decoration:none;letter-spacing:.005em}
a.title:hover{text-decoration:underline;text-decoration-thickness:2px;text-underline-offset:3px}
.show .with{margin:3px 0 0;color:var(--muted);font-size:15px}
.show .meta{display:flex;flex-wrap:wrap;gap:2px 14px;margin-top:4px;font-size:15px}
.show .venue{font-weight:600}
.show .price,.show .genre{color:var(--muted)}
.new{color:var(--accent);font-weight:600}
.listenbox{display:inline-flex;gap:10px;align-items:baseline}
a.listen{color:var(--muted);text-decoration:underline;text-decoration-color:var(--rule);text-underline-offset:3px}
a.listen:hover{color:var(--accent);text-decoration-color:currentColor}
.marquee a.listen{color:var(--marquee-muted)}
.play{font:600 13px/1 var(--text);color:var(--accent);background:none;border:1.5px solid currentColor;
  border-radius:999px;padding:4px 10px;cursor:pointer}
.play[aria-expanded=true]{background:var(--accent);color:var(--paper)}
.player{margin-top:10px}
.player iframe{display:block;width:100%;height:152px;border:0;border-radius:12px}
.home{display:inline-block;margin:0 0 14px;color:var(--muted);font-size:14px;text-decoration:none}
.home:hover{color:var(--accent)}
.empty{padding:28px 0;border-top:1px solid var(--rule)}
.empty button{font:600 15px var(--text);background:none;border:2px solid var(--ink);color:var(--ink);
  border-radius:999px;padding:8px 14px;cursor:pointer;margin-left:6px}
[hidden]{display:none!important}

footer{margin-top:56px;padding-top:18px;border-top:1px solid var(--rule);color:var(--muted);font-size:14px}
footer summary{cursor:pointer;color:var(--ink);font-weight:600}
footer ul{padding-left:18px}
footer .err{color:var(--accent)}

@media (max-width:520px){
  .wrap{padding:28px 16px 64px}
  .day{grid-template-columns:46px 1fr;gap:0 12px}
  .date .num{font-size:36px}
  .show .title{font-size:24px}
  .marquee{padding:24px 18px 20px}
}
"""

JS = r"""
(function(){
  // The page is rebuilt weekly, so work out "today" in the browser: drop past
  // days, move the Today marker, and rebuild the Tonight / Next up banner.
  function ymd(d){try{return d.toLocaleDateString('en-CA',{timeZone:'America/New_York'});}catch(e){return '';}}
  var now=new Date(), today=ymd(now), tomorrow=ymd(new Date(now.getTime()+864e5));
  if(today){
    [].slice.call(document.querySelectorAll('.day')).forEach(function(d){
      var dd=d.dataset.date, dow=d.querySelector('.dow');
      if(dd<today){d.parentNode.removeChild(d);return;}
      var isT=dd===today; d.classList.toggle('today',isT); dow.textContent=isT?'Today':dow.dataset.dow;
    });
    [].slice.call(document.querySelectorAll('.month')).forEach(function(m){
      if(!m.querySelector('.day')) m.parentNode.removeChild(m);
    });
    var mq=document.querySelector('.marquee'), first=document.querySelector('.day');
    if(mq&&!first){mq.parentNode.removeChild(mq);}
    else if(mq){
      var dd=first.dataset.date;
      mq.querySelector('h2').textContent=dd===today?'Tonight':dd===tomorrow?'Tomorrow night':'Next up, '+first.dataset.long;
      var ol=document.createElement('ol'), list=first.querySelectorAll('.show');
      for(var i=0;i<Math.min(6,list.length);i++){
        var s=list[i], t=s.querySelector('.title'), tm=s.querySelector('.time'), l=s.querySelector('a.listen');
        var li=document.createElement('li'), bill=document.createElement(t.tagName==='A'?'a':'span');
        bill.className='bill'; bill.textContent=t.textContent;
        if(t.tagName==='A') bill.setAttribute('href',t.getAttribute('href'));
        var w=document.createElement('span'); w.className='where';
        w.textContent=s.querySelector('.venue').textContent+(tm?', '+tm.textContent:'');
        if(l){var a=l.cloneNode(false); a.textContent='Listen'; w.appendChild(document.createTextNode(' · ')); w.appendChild(a);}
        li.appendChild(bill); li.appendChild(w); ol.appendChild(li);
      }
      mq.replaceChild(ol,mq.querySelector('ol'));
      var more=mq.querySelector('.more'); if(more) mq.removeChild(more);
      if(list.length>6){more=document.createElement('p'); more.className='more';
        more.textContent='and '+(list.length-6)+' more below'; mq.appendChild(more);}
    }
  }
  var q=document.getElementById('q'), v=document.getElementById('venue'), n=document.getElementById('newonly');
  var shows=[].slice.call(document.querySelectorAll('.show')), days=[].slice.call(document.querySelectorAll('.day'));
  var months=[].slice.call(document.querySelectorAll('.month')), count=document.getElementById('count');
  var empty=document.getElementById('empty'), total=shows.length;
  function apply(){
    var term=q.value.trim().toLowerCase(), venue=v.value, onlyNew=n.checked, shown=0;
    shows.forEach(function(s){
      var ok=(!term||s.dataset.q.indexOf(term)>-1)&&(!venue||s.dataset.venue===venue)&&(!onlyNew||s.dataset.new==='1');
      s.hidden=!ok; if(ok) shown++;
    });
    days.forEach(function(d){d.hidden=!d.querySelector('.show:not([hidden])');});
    months.forEach(function(m){m.hidden=!m.querySelector('.day:not([hidden])');});
    empty.hidden=shown>0;
    count.textContent=(term||venue||onlyNew)?('Showing '+shown+' of '+total+' shows'):'';
  }
  q.addEventListener('input',apply); v.addEventListener('change',apply); n.addEventListener('change',apply);
  document.getElementById('clear').addEventListener('click',function(){q.value='';v.value='';n.checked=false;apply();q.focus();});
  // Inline Spotify player: built on first click, so the page stays light.
  document.addEventListener('click',function(ev){
    var b=ev.target.closest&&ev.target.closest('button.play'); if(!b) return;
    var box=b.closest('.show').querySelector('.player'), open=b.getAttribute('aria-expanded')==='true';
    if(!box.firstChild){
      var f=document.createElement('iframe');
      f.src='https://open.spotify.com/embed/artist/'+encodeURIComponent(b.dataset.artist)+'?theme=0';
      f.loading='lazy'; f.title='Spotify player';
      f.allow='autoplay; clipboard-write; encrypted-media; fullscreen; picture-in-picture';
      box.appendChild(f);
    }
    box.hidden=open; b.setAttribute('aria-expanded',open?'false':'true');
    b.textContent=open?'▶ Play':'■ Close';
  });
})();
"""


def _listen_html(e) -> str:
    """Small Spotify link; known artists also get an inline Play button."""
    if not e.spotify_url:
        return ""
    if e.spotify_id:
        return (f'<button class="play" type="button" data-artist="{escape(e.spotify_id)}" '
                f'aria-expanded="false">▶ Play</button>'
                f'<a class="listen" href="{escape(e.spotify_url)}" target="_blank" rel="noopener">Spotify</a>')
    name = listen_name(e) or e.title
    return (f'<a class="listen" href="{escape(e.spotify_url)}" target="_blank" rel="noopener" '
            f'title="Search Spotify for {escape(name)}">Listen on Spotify</a>')


def _show_html(e, created: str) -> str:
    title = escape(e.title)
    url = safe_url(e.url)
    title_html = (f'<a class="title" href="{escape(url)}">{title}</a>' if url
                  else f'<span class="title">{title}</span>')
    parts = [f'<span class="venue">{escape(e.venue)}</span>']
    if e.time:
        parts.append(f'<span class="time">{fmt_time(e.time)}</span>')
    if e.price:
        parts.append(f'<span class="price">{escape(e.price)}</span>')
    if e.genre:
        parts.append(f'<span class="genre">{escape(e.genre)}</span>')
    new = is_new(e, created)
    if new:
        parts.append('<span class="new">New</span>')
    listen = _listen_html(e)
    if listen:
        parts.append(f'<span class="listenbox">{listen}</span>')
    with_html = f'<p class="with">with {escape(", ".join(e.support))}</p>' if e.support else ""
    search = " ".join([e.title, e.venue, e.genre or "", *e.performers]).lower()
    player = '<div class="player" hidden></div>' if e.spotify_id else ""
    return (f'<article class="show" data-venue="{escape(e.venue)}" data-new="{1 if new else 0}" '
            f'data-q="{escape(search)}">{title_html}{with_html}'
            f'<div class="meta">{"".join(parts)}</div>{player}</article>')


def _marquee_html(events: list) -> str:
    if not events:
        return ""
    t = today()
    first = date.fromisoformat(events[0].date)
    tonight = [e for e in events if e.date == first.isoformat()]
    heading = ("Tonight" if first == t else
               "Tomorrow night" if first == t + timedelta(days=1) else
               f"Next up, {long_date(first)}")
    items = []
    for e in tonight[:6]:
        bill = escape(e.title)
        url = safe_url(e.url)
        bill = f'<a class="bill" href="{escape(url)}">{bill}</a>' if url else f'<span class="bill">{bill}</span>'
        where = escape(e.venue) + (f", {fmt_time(e.time)}" if e.time else "")
        if e.spotify_url:
            where += (f' · <a class="listen" href="{escape(e.spotify_url)}" target="_blank" '
                      f'rel="noopener">Listen</a>')
        items.append(f'<li>{bill}<span class="where">{where}</span></li>')
    more = (f'<p class="more">and {len(tonight) - 6} more below</p>' if len(tonight) > 6 else "")
    return (f'<section class="marquee" aria-labelledby="marquee-h"><h2 id="marquee-h">{heading}</h2>'
            f'<ol>{"".join(items)}</ol>{more}</section>')


def _report_html(report: list) -> str:
    if not report:
        return ""
    rows = []
    for r in report:
        if r.get("kind") == "spotify":
            rows.append(f'<li>Listen links: {escape(r["method"])}</li>')
        elif r.get("error"):
            rows.append(f'<li><span class="err">{escape(r["name"])}: {escape(r["error"])}</span></li>')
        else:
            rows.append(f'<li>{escape(r["name"])}: {r["count"]} found, via {escape(r["method"])}</li>')
    return ('<details><summary>Where these listings come from</summary>'
            f'<ul>{"".join(rows)}</ul></details>')


def html_page(events: list, created: str, report: list, demo: bool = False) -> str:
    now = datetime.now(TZ)
    venues = sorted({e.venue for e in events}, key=str.lower)
    t = today()
    ics_href = (("webcal://" + config.SITE_URL.split("://", 1)[-1] + "/events.ics")
                if config.SITE_URL else "events.ics")

    body = []
    for month, month_events in groupby(events, key=lambda e: e.date[:7]):
        m = date.fromisoformat(month + "-01")
        label = f"{m:%B}" if m.year == t.year else f"{m:%B %Y}"
        days_html = []
        for day, day_events in groupby(month_events, key=lambda e: e.date):
            d = date.fromisoformat(day)
            is_today = d == t
            dow = "Today" if is_today else f"{d:%a}"
            shows = "".join(_show_html(e, created) for e in day_events)
            # data-date lets the page drop past days and move "Today" itself,
            # since it is only rebuilt once a week.
            days_html.append(
                f'<section class="day{" today" if is_today else ""}" data-date="{day}" '
                f'data-long="{long_date(d)}" aria-label="{long_date(d)}">'
                f'<div class="date"><span class="num">{d.day}</span>'
                f'<span class="dow" data-dow="{d:%a}">{dow}</span></div>'
                f'<div class="shows">{shows}</div></section>')
        body.append(f'<div class="month"><h2>{label}</h2>{"".join(days_html)}</div>')

    venue_opts = "".join(f'<option value="{escape(v)}">{escape(v)}</option>' for v in venues)
    updated = f"Updated {long_date(now.date())} at {fmt_time(now.strftime('%H:%M'))}."
    summary = f" {len(events)} shows at {len(venues)} venues." if events else ""
    notice = ('<p class="notice">Sample listings for previewing the layout. '
              'Run the updater to load real shows.</p>' if demo else "")
    empty_lead = ("No shows match." if events else
                  "No shows found yet. Check the source list below for what went wrong.")
    home = (f'<a class="home" href="{escape(config.HOME_URL)}">← {escape(config.HOME_LABEL)}</a>'
            if safe_url(config.HOME_URL) else "")

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(config.SITE_TITLE)}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Big+Shoulders+Display:wght@600;700;800&family=Figtree:wght@400;600&display=swap" rel="stylesheet">
<link rel="alternate" type="text/calendar" href="events.ics" title="{escape(config.SITE_TITLE)}">
<style>{CSS}</style>
</head>
<body>
<div class="wrap">
{home}
<header class="masthead">
  <div><h1>{escape(config.SITE_TITLE)}</h1><p class="updated">{updated}{summary}</p></div>
  <a class="subscribe" href="{escape(ics_href)}">Subscribe in your calendar</a>
</header>
{notice}
{_marquee_html(events)}
<div class="tools" role="search">
  <label class="sr" for="q">Search artists or venues</label>
  <input id="q" type="search" placeholder="Search artists or venues" autocomplete="off">
  <label class="sr" for="venue">Venue</label>
  <select id="venue"><option value="">All venues</option>{venue_opts}</select>
  <label class="check"><input id="newonly" type="checkbox"> Just announced</label>
</div>
<p class="count" id="count" aria-live="polite"></p>
<main>
{"".join(body)}
<p class="empty" id="empty"{"" if not events else " hidden"}>{empty_lead}<button id="clear" type="button">Clear filters</button></p>
</main>
<footer>
  <p>Shows within about {config.RADIUS_MILES} miles of New Haven for the next {config.DAYS_AHEAD} days.
  Check the venue's own page before you go; times and line-ups change.
  &ldquo;Listen on Spotify&rdquo; opens a search for the act's name, so the top result may be a different band with the same name.</p>
  {_report_html(report)}
</footer>
</div>
<script>{JS}</script>
</body>
</html>
"""


def write_all(events: list, created: str, report: list, out_dir: Path, demo: bool = False):
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "index.html").write_text(html_page(events, created, report, demo), encoding="utf-8")
    with open(out_dir / "events.ics", "w", newline="", encoding="utf-8") as f:
        f.write(ics_text(events))
    write_json(events, out_dir / "events.json", created)
