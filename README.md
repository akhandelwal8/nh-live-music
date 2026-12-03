# Live music, comedy & sports around New Haven

Collects upcoming shows from local music venues, comedy clubs and community jazz
calendars, plus home games of the local teams you follow, merges duplicates, and publishes:

- `docs/index.html`, a listings page with tonight's shows up top, search, a venue filter and a "Just announced" toggle
- `docs/events.ics`, a calendar feed you can subscribe to in Apple or Google Calendar
- `docs/events.json`, the same data for anything else you want to build

It needs only Python 3.9 or newer, with nothing extra to install. Macs already have this (`python3`).

## How it gets the listings

The sources are set in `nhmusic/venues.py`:

- **Venue websites.** Toad's Place, College Street Music Hall, Westville Music Bowl, the Shubert, Cafe Nine, Space Ballroom, Firehouse 12, the Yale School of Music and the New England Guitar Society (guest concerts at the Milford Arts Council). For each page, the updater first looks for event data the site already publishes (schema.org markup, a Squarespace or WordPress events feed). If there is none, it sends the page text to Claude (Haiku) and asks for the listings back as structured data. A page that hasn't changed since the last run is not sent again, so the cost stays at pennies.
- **Community calendars.** The Jazz Haven and Hartford Jazz Society iCal feeds pick up jazz at Three Sheets, the Owl Shop, the Institute Library and elsewhere. Events outside the towns listed in `config.py` are dropped.
- **Ticketmaster (optional, off).** If you ever get a key from developer.ticketmaster.com (sign-up asks for a business address), add it as `TICKETMASTER_API_KEY`. It switches on automatically and adds Oakdale and the Bridgeport and Waterbury rooms within 20 miles.

### Comedy

Comedy shows appear in orange. Sources are in `COMEDY_SOURCES` in `nhmusic/venues.py`:

- **Stress Factory** (Bridgeport), **Funny Bone** (Manchester, by Hartford) and **Sea Tea Comedy Theater** (improv, Hartford).
- Comedians booked at the music venues (College Street, Toad's, the Shubert, Space Ballroom, Cafe Nine). Claude labels each event on those pages as music, comedy or neither.

### Sports

The same calendar shows home games, in blue (music is pink). Use **All · Music · Comedy · Sports** above the calendar and the sport picker to filter. Sources are in `SPORTS_SOURCES` in `nhmusic/venues.py`:

- **Yale** men's and women's ice hockey (Ingalls Rink), squash (Brady Squash Center), and tennis on Saturdays and Sundays only.
- **Quinnipiac** men's hockey (M&T Bank Arena, Hamden).
- **Hartford Wolf Pack** (AHL hockey), read from PeoplesBank Arena's event calendar, with the team site as backup.
- **Westchester Knicks** (G League), games at the Westchester County Center only.
- **Hartford Yard Goats** (Double-A baseball), from MLB's free public schedule data.
- **Hartford Athletic** (USL soccer).

Only home games are kept. To add a Yale sport, copy one of the `_yale(...)` lines with that sport's address on yalebulldogs.com (for example `mens-basketball`). To show tennis on every day, remove `weekdays=WEEKENDS`. To switch a team off, add `"enabled": False`.

**Why a Claude API key, if you already pay for Claude?** A Claude subscription covers the Claude apps you sign into. This job runs unattended on GitHub's computers once a week, so it goes through the API, which is billed separately as pay-as-you-go. With Claude Haiku 5.5 at about $0.10 per million input tokens, reading these twenty or so pages costs a few cents a month, and pages that haven't changed are not re-read.

When the same show shows up in several places, the venue's own listing wins, and missing details such as the ticket link or price are filled in from the others. If a site is down when the update runs, the page keeps showing what that site listed the week before, so its shows don't vanish until the next run.

The update runs once a week, on Monday at 5 am. The page still stays current day to day: when you open it, it hides days that have passed and moves the "Tonight" banner and "Today" marker to the right date. To change the day, edit the `cron` line in `.github/workflows/update.yml` (`1` is Monday, `3` is Wednesday). You can also run it any time from **Actions > Update listings > Run workflow**.

Each show also gets a small **Listen on Spotify** link for the headliner. When the exact artist is known, it gets a **▶ Play** button that opens a Spotify player right in the listing. The artist is known when Ticketmaster supplies it, or when optional Spotify keys are set (below). Otherwise the link opens a Spotify search for the act's name. Generic events like jams, open mics and brunches get no link.

## Try it on your Mac (optional)

You don't need to run anything locally; GitHub does the weekly run. To try it yourself:

1. Get a Claude API key at console.anthropic.com (this needs a small prepaid credit).
2. In Terminal:

```bash
cd nh-live-music
export ANTHROPIC_API_KEY=your-claude-key

python3 -m nhmusic --only "Toad's Place"   # test one source and print what it finds
python3 -m nhmusic                          # run everything
open docs/index.html
```

Each run prints one line per source, for example `Cafe Nine: 14 events via Claude reading the page`, or the reason it was skipped. The same report appears at the bottom of the page under "Where these listings come from."

Without the Claude key, the run still works but only gets the sources that publish structured data (Firehouse 12 and the two jazz calendars).

`python3 -m nhmusic --demo` renders sample data with no keys and no internet, if you just want to see the page.

## Publish it at akhandelwal8.github.io/nh-live-music, updated weekly, free

Your personal site is a GitHub Pages *user* site, so any other public repo of yours with Pages turned on is served under it automatically. A repo named `nh-live-music` appears at **https://akhandelwal8.github.io/nh-live-music/**. Nothing about your existing site changes.

1. Create a new **public** repository named `nh-live-music` under `akhandelwal8` and push this folder to it:

   ```bash
   cd nh-live-music
   git init -b main && git add . && git commit -m "Live music listings"
   git remote add origin https://github.com/akhandelwal8/nh-live-music.git
   git push -u origin main
   ```

2. In the repo, open **Settings > Secrets and variables > Actions > Secrets** and add `ANTHROPIC_API_KEY`, plus `SPOTIFY_CLIENT_ID` and `SPOTIFY_CLIENT_SECRET` if you want them (see below).
3. Open **Settings > Pages**. Set the source to "Deploy from a branch," choose branch `main` and folder `/docs`.
4. Open **Actions > Update listings > Run workflow** to do the first run now. After that it runs every Monday at 5 am on its own, and saves both the page and `data/listings.sqlite`, which is how it knows which shows are newly announced.

To check it periodically, bookmark the address. It's always the latest run, on your laptop or phone. (The copy of `docs/index.html` in this Dropbox folder only changes when you run the updater locally or `git pull`.)

### A button on your website

Add a link wherever your nav is defined (next to "photos," say):

```html
<a href="/nh-live-music/" title="Live music around New Haven">live music</a>
```

The listings page links back to your homepage in its top-left corner. To change or hide that link, edit `HOME_URL` in `nhmusic/config.py`. Note that the page will be public and discoverable from your homepage. If you would rather keep it unlisted, skip the button and just bookmark it.

## Spotify (optional)

Without keys, shows link to Spotify search, and Ticketmaster shows often link straight to the artist. To match more artists exactly and get the inline player on more shows:

1. Go to developer.spotify.com/dashboard, create an app (any name, redirect URI `http://127.0.0.1:8080`, Web API), and copy its **Client ID** and **Client secret**. As of 2026 Spotify requires the app owner to have Premium.
2. Add them as the `SPOTIFY_CLIENT_ID` and `SPOTIFY_CLIENT_SECRET` secrets (and `export` them to run locally).

Matching is by exact artist name, so a small local band that shares its name with a bigger act can occasionally get the wrong artist. The player shows whose music it is, so a mismatch is easy to spot. Lookups are cached for 30 days. If the keys stop working, links fall back to search and the run report says why.

## Subscribe in your calendar

The feed address is `https://akhandelwal8.github.io/nh-live-music/events.ics`.

- **Apple Calendar.** Click "Subscribe in your calendar" on the page, or choose File > New Calendar Subscription and paste the address.
- **Google Calendar.** Go to Other calendars, choose "+", then "From URL," and paste the address. Google refreshes subscribed calendars on its own schedule, so new shows can take a day to appear.

Shows land in their own calendar, which you can hide or show with one click.

## Adding or removing venues

Edit `nhmusic/venues.py`:

- To add a venue's website: `{"type": "auto", "venue": "Venue Name", "url": "https://..."}`. Point it at the page that lists the shows, then test it with `python3 -m nhmusic --only "Venue Name"`.
- If a venue goes by several names, add the variants as aliases in `VENUES`, so its listings merge into one.
- To switch a source off without deleting it, add `"enabled": False`.
- Other settings are in `nhmusic/config.py`: search radius, how many days ahead, which towns count as local, and how long the "New" label stays on.

## When a source comes back empty

- **"HTTP 404" or "could not reach."** The address has changed. Find the venue's current calendar page and update the URL. (Lyric Hall is switched off: its domain was parked and for sale as of December 2026.)
- **"…showing the N listings saved on DATE."** The site failed this week and the page is showing that source's listings from the previous run. If it fails two weeks running, the listings drop off and the URL probably needs fixing.
- **"page has almost no text."** The venue loads its calendar with JavaScript. Look for the ticketing page it links to (Eventbrite, Etix, DICE and similar), or an iCal link, and use that address instead.
- **Ticketmaster shows non-shows** (parking passes, upgrades). Add the word to `SKIP_WORDS` in `nhmusic/sources/ticketmaster.py`.

## Tests

```bash
python3 -m unittest discover tests
```
