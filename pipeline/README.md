# iWrestle events pipeline

Collects wrestling events from public listings and writes them into the
app's CloudKit public database, so events do not have to be typed in by hand.

Three stages, deliberately separated by a human gate:

```
collect  →  enrich  →  review  →  push
scrape      Claude      you edit    REST writes
to JSON     reads the   the JSON    to CloudKit
            banner
```

Nothing reaches CloudKit until a person marks an event `approved`. The
database is public and every record is visible to every user of the app.

## One-time setup

```bash
cd pipeline
make venv
cp .env.example .env      # then edit it
```

Fill in `.env`:

| Key | Why it matters |
| --- | --- |
| `ADMIN_RECORD_NAME` | Must equal `admin` in `iWrestle/Models/Constants.swift`. Pushed events carry it as their `userID`, which is what makes them appear under Settings → My events and stay editable in the app. |
| `DEFAULT_CONTACT_EMAIL` | Shown on events whose source lists no contact and whose banner prints none. Leave the `example.com` placeholder and every such event is flagged in review. Phone is optional and never invented. |
| `ANTHROPIC_API_KEY` | Lets `make enrich` read banner images with Claude. Create one at console.anthropic.com → Settings → API keys. Without it the enrich step is skipped and reported. |
| `NOMINATIM_EMAIL` | OpenStreetMap asks geocoding clients to identify themselves. |

### CloudKit access

There are two ways to write to CloudKit. **Prefer the server-to-server key**:
it never expires, which is what lets the scheduled routine run unattended.

**Server-to-server key (recommended).** The private key lives in
`pipeline/secrets/cloudkit-s2s.pem` (gitignored, mode 600). To create one:

```bash
openssl ecparam -name prime256v1 -genkey -noout -out secrets/cloudkit-s2s.pem
chmod 600 secrets/cloudkit-s2s.pem
openssl ec -in secrets/cloudkit-s2s.pem -pubout
```

Paste that public key into CloudKit Console -> Tokens -> Server-to-Server
Keys. **Keys are registered per environment**: register the same public key
in *both* development and production, and put each id it returns into
`.env` as `CLOUDKIT_KEY_ID` and `CLOUDKIT_KEY_ID_PRODUCTION`. A development
key used against production returns 401 AUTHENTICATION_FAILED. The
pipeline then signs its own requests (`iwpipe/ckws.py`) and needs neither
Xcode nor a browser login. Server-to-server keys reach the public database
only, which is the only one iWrestle uses.

Confirm both keys are accepted:

```bash
make token-check
```

The pipeline writes only through this key. `xcrun cktool` is not used for
records any more (its user token is a browser session that lapses in
thirty minutes); it is still the tool for schema export/import, which
needs a **management token** saved with `xcrun cktool save-token <token>
--type management`.

## Daily use

```bash
make collect SOURCE=pywrestling   # scrape into data/events.pywrestling.<date>.json
make enrich                       # Claude reads each banner and fills the gaps
make review                       # read the flags
make approve                      # or edit review.status by hand
make push                         # writes to the development environment
make push-prod                    # writes to production, asks first
make promote                      # push-prod for the newest file of every source
```

`make routine` runs collect → enrich → approve → push (development) for every
source (pywrestling first, so its flyers and contacts win over Flo's copy of
the same tournament), then reconciles. It is what the scheduled task calls.
Once a week, after the routine's report, `make review ARGS="--flagged"` and
`make promote` are the whole job of publishing.

`make collect-offline` re-runs the parser against the saved page in
`fixtures/` with no network calls, which is how to iterate on parsing. It
skips each event's detail page, so registration links and banners only
appear on a real run.

### Development vs production

Debug builds run from Xcode read the **development** database. TestFlight and
App Store builds read **production**. Push to development first, look at the
events in the app, then push the same file to production.

## What each stage does

**collect** scrapes a source, then normalizes everything the app is strict
about: age groups and event types become the exact raw values from
`AgeGroupPicker.swift` and `EventTypePicker.swift`, dates become a single UTC
timestamp, addresses are geocoded, and a logo and flyer are produced for every
event. Anything doubtful becomes a note rather than a crash.

**enrich** sends each event's banner image, plus the organizer's flyer PDF
when one was found, to Claude (`claude-opus-5`, structured JSON output) and
fills only what is empty or defaulted: contact
name, email, phone, organizer website, divisions, start and weigh-in times,
entry fee, a registration URL if one is printed, and where the logo sits so
it can be cropped. Scraped values are never overwritten. Every AI-sourced
value carries an `AI: … from banner` note (shown in cyan by review) and the
overall confidence is recorded, so nothing from the model reaches CloudKit
without a person seeing it flagged. Results are cached per banner in
`data/enrich-cache.json`; a rerun costs nothing. A full pywrestling run is
roughly a dollar or two.

**review** prints one line per event with its flags and lets you set
`review.status` to `approved` or `skip`. Only approved events are pushed.

**push** uploads both assets and creates one record per event, recording
each success in `data/pushed.json` along with a hash of what was sent.
CloudKit's REST API cannot update a record, so `push --replace` (what the
routine uses) deletes and recreates an event whose content changed since
it was pushed; unchanged events are left alone. Plain `push` never touches
an existing record. Flyers render invariantly (same event, same bytes), so
a re-render is not a change.

Guards, all of which print why and exit 1:

- Two pushes cannot run at once: the ledger is locked for the life of a
  push, collect or exclude, and a second one refuses.
- A ledger that fails to parse stops everything (a truncated file would
  otherwise read as "nothing pushed" and every event would be created
  again). Restore it with `git checkout pipeline/data/pushed.json`.
- Removals (listings gone from a source, retirements, exclusions) are
  capped per run at 10% of the source's entries, never fewer than 5. Above
  that, nothing is removed; check them with `make review ARGS="--flagged"`
  and push again with `--max-removals N` to allow it.
- Re-pushing more than 50 existing events asks first (`--yes` skips it;
  the routine passes it for development): that many hashes moving at once
  means rendered assets were deleted or a template changed, not fifty
  organizers editing their listings.
- A collect that returns under 60% of what the ledger holds for that
  source is treated as a broken scrape: nothing is counted as missing.
- A reclassification (college or adult) has to hold for two runs before
  the record comes down; an exclusion takes effect at once.

**reconcile** lists what is actually in CloudKit and can delete a record the
pipeline created, by its natural key.

## Required fields

`Event.init?(safeRecord:)` in `iWrestle/Models/Event.swift` returns nil when a
record is missing its logo, flyer, location, age groups, or any of the four
contact fields. Such a record is dropped from every fetch, so it exists in the
database but never appears in the app. The pipeline therefore guarantees all
of them:

- **Logo**: cropped from the banner when Claude locates one there, else from
  the flyer PDF's first page, else a source logo URL, else a slate-and-gold
  monogram tile matching the app's own fallback.
- **Flyer**: the source's real PDF if it has one; else the organizer's banner
  graphic laid onto a page with the essentials and links under it; else a
  one-page PDF rendered from the event's text. Every link on a flyer is a PDF
  link annotation, so it is tappable in the app's QuickLook viewer.
- **Contact**: the email and phone printed on the organizer's flyer PDF
  when there is one, else what enrich reads off the banner, else the
  organizer's name plus the default email from `.env`, flagged in review. Phone is optional: the app hides an empty row. It is still written
  as an empty string because the App Store build's decode guard needs the
  field to exist; the relaxed guard ships with the next app update.

## Removing an event

Review marks an event `skip` for one file, but the next collect brings it
back. When you decide an event does not belong (a college open the
classifier missed, a listing that is really a practice), take it out for
good:

```bash
make exclude KEY="Hurst Invitational" REASON="college open"
```

The key can be part of the name (a name matching several events lists them
instead of guessing) or the full source key. The event is deleted from
every environment it was pushed to, and every future collect skips it with
the note `excluded: <reason>`. `python bin/exclude.py --list` shows the
list, `--undo <key>` lets one back in. The list lives in
`data/excluded.json` and is committed.

## Correcting a name

A source sometimes lists an event under last season's name ("2026 BGS Brawl"
dated 2027). Put the source key and the corrected name in
`data/renamed.json` (committed): every collect then uses that name, drops
the `name says ...` flag, and keeps the same key, so it stays one record.

Two listings from different sources within two kilometres and two days of
each other are treated as one event, and collect sets the second aside.
Triage settles a pair on the same date by keeping one; a pair on different
dates waits for a person. When they are two events, add the pair of keys to
`data/distinct.json` (committed), and collect, recheck and triage leave
both alone.

## Duplicates

Each event gets a natural key: `source:name-slug:YYYY-MM-DD`. Successful
pushes are recorded in `data/pushed.json`, which is committed to git. A later
collect marks anything already pushed as `skip`, so re-running a scraper does
not create duplicates. Development and production are tracked separately.

The same event listed by two different sources is not caught automatically.
Resolve those in review.

Two things a natural key cannot express are handled by `push --replace`:

- **A date change.** The listing gets a new key, and the old one is no
  longer on the site. Collect marks the new event `moved from <old day>`;
  push creates it, deletes the record for the old date, and drops the old
  key from the ledger.
- **A listing that disappears** (cancelled, most likely). Collect counts,
  per upcoming pushed event, the runs its source has not listed it; push
  deletes the record once that reaches `MISS_LIMIT` (two runs in a row).
  A run that collected nothing (Trackwrestling blocked us) counts for
  nobody. Past events are left alone. An entry on its way out no longer
  blocks another source's copy of the same event as a duplicate, which is
  what happens when Flo picks up a Track-only tournament.

## Field shapes

cktool names `stringType`, `int64Type`, `timestampType`, `assetType` and
`assetListType` in its docs but not the location or reference encodings.
Both were confirmed against the development database on the first push and
are now the only shapes in `iwpipe/cktool.py`:

```json
"location": {"type": "locationType", "value": {"latitude": 41.3, "longitude": -74.8}}
"userID":   {"type": "referenceType", "value": {"recordName": "...", "action": "NONE"}}
```

## Sources

| Source | State | Notes |
| --- | --- | --- |
| FloWrestling | Working, national | The backbone. Flo owns Trackwrestling, and the day-by-day schedule its own site uses lists the whole country twelve months ahead: name, venue, city, state and start time. Needs geocoding, and an event waits as pending unless it has a US state and a location more precise than its city. Flo stopped publishing organizer contacts, street addresses, coordinates and registration links in December 2026; the records fetched before then are kept in `data/flo-details.json`, so events known by then keep theirs and newer ones get the default contact. **That file cannot be fetched again: do not delete it.** Collect stops if it is missing while Flo events are in the ledger. |
| Trackwrestling | Working, supplement | Slow and careful: the site returns 406 to browser-looking clients, and to everyone from an address that asks too often. One bare session, three seconds between requests, and a block turns into `trackwrestling: blocked, skipped this run` rather than a failure. Every row is looked up on Flo by day, city and name; when Flo has it, Flo's version wins unless it can only be pinned to a city center, and when Flo cannot be read the Track run fails instead of listing Flo's events twice. Track-only events link to their registration or to the same gateway the site's own Enter Event button opens, never the landing page. |
| pywrestling.com | Working | Static HTML, ~34 PA events. Blocks are found by content, not CSS class, because class names are generated. Divisions come from icon filenames. Each block carries a 2:1 banner graphic that feeds enrich (logo location). Every event has up to three pages: an info page (`slug-M-D.html`), a sign-up page (`slug-M-D-or.html`), and sometimes only the organizer's own site; the event link prefers them in that order and is never the site root. The organizer's real flyer PDF sits inside the JotForm on either page as a PDF Embedder widget, parsed out of the widget settings and downloaded. Email and phone are read off the PDF text, the PDF becomes the flyer, and it is attached to the enrich request. Two events sometimes share one form, so a PDF that names a different event is dropped and noted. Webmaster and form-owner addresses are excluded. Needs geocoding. |

### College-level events

Neither Flo nor Trackwrestling says what level an event is, so it is
inferred (`iwpipe/level.py`): a university or college venue, a name in the
open/invitational/duals family, and no youth marker anywhere. Those events
become `Open` and are skipped with the note `college-level event`. Set
`INCLUDE_COLLEGE=1` in `.env` to keep them.

### Dual meets

One team against another is not a directory event. The rule is the name
alone (`is_dual` in `iwpipe/level.py`): any `@` or any `vs` in it, so
`Alta @ Bountiful`, `Air Force vs Army` and a host-less `IGHSAU 2A Reg. Duals 1 @`
are all skipped with the note `dual meet`, at collect and by `make recheck`.
A dual tournament (`Tobin Duals`) has neither and stays. So does a regional,
sectional or district tournament named with its host (`is_hosted_qualifier`):
`IHSA Girls Regional @Canton`, `IHSAA 1A District 12 @ Riverside`, and a
host-less `IGHSAU 1A Reg. 1 @`, which was skipped before 2026-12-21. The part
before the `@` must name a state association, a class (`2A`), boys or girls,
or use the plural. A school (`Buena Regional @ Oakcrest`), `Duals` or `Team`
before the `@` keeps it a dual. A dual that was
pushed before the rule caught it comes down on the next push to that
environment: unlike a level reclassification, a name cannot flicker, so there
is no two-run wait.

### Invitationals

An invitational is not listed (`is_invitational` in `iwpipe/level.py`), read off
the name alone: "invitational" or "invite", shortened ("Inv.") or misspelled
("Inviational") included, whether or not it has a registration link. It is
skipped with the note `invitational`, at collect and by `make recheck`, and
comes down on the next push like a dual.

### Small meets

A tri, a quad or a home dual is not listed (`is_small_meet` in `iwpipe/level.py`):
`Gravette Tri`, `Winner Triangular`, `Iona Prep Quad`, `Hickory Quint`,
`Brewer Home Dual 2`, `Senior Night`, `Dual with Mattoon and Urbana`. Places
(`Tri-County`, `Quad Cities`), a `Super Quad` or `Mega Quad`, plural `Quads`,
and any name with tournament, championship, classic or open in it stay.

So is a name that is only a list of schools (`is_school_list`):
`Gilbert, Bondurant-Farrar, Carlisle`, `Rolla/Seckman/Nixa JV`. It takes two
names joined by a comma, a slash or a `+`, or three joined by `&` or `and`
(`Hammer & Anvil` is a tournament), and no word an event uses for itself. A
list of initials alone (`WTC/SPVA/MAC/PAC 27`) stays.

A small meet is skipped with the note `small meet` and comes down on the next
push like a dual.

The three name rules are one list, `NAME_RULES` in `iwpipe/level.py`.

### Scale

A national run reads about a year of daily schedules, then geocodes venues
it has not seen before, at one request a second. The first run is slow; later
runs only touch new or changed events. `make review
ARGS="--flagged"` shows only the events that need a decision, and
`ARGS="--state PA"` narrows to one state.

### FloWrestling API

The public pages return 406 to scripts, but the API host does not:

```
GET https://api.flowrestling.org/api/experiences/web/schedule/tab/2026-12-19/partial
    ?version=1.33.2&site_id=2&tz=America/New_York&limit=100&offset=0
```

It answers with the page layout: a `table:row` per event and a `link` to the
next page. Paging follows that link, because a page can hold fewer rows than
the limit and still not be the last. A request it does not understand gets a
200 with a different layout, which the collector treats as an error. `version`
is the site's own and is required. Multi-day events are on each of their days
under the same id and are collapsed to one record. The event page's own API
(`event-hub/{id}`) adds almost nothing to the listing, so it is not read.

Until December 2026 the collector used `prod-web-api.flowrestling.org`, which
now answers 404 to everything.

### Overlapping sources

pywrestling and FloWrestling both list many of the same Pennsylvania
tournaments. Collect flags an event whose name and date match one already
pushed from a different source and marks it `skip`, so the first source in
wins and the second is surfaced for a decision rather than pushed blindly.

## Scheduling

A Claude desktop scheduled task named `iwrestle-events-routine` runs
`make routine` (pywrestling, FloWrestling, Trackwrestling) every Monday at
8am and reports what it did: counts of approved, incomplete and skipped
events, which events got AI-sourced contacts, possible duplicates across
sources, events moved or removed, the enrich cost line, and the reconcile
counts. Weekly because organizers post late: a tournament announced ten
days out would slip past a twice-monthly run. Later runs are cheap; Flo
details and AI answers are cached and only new or changed events are
pushed. It only ever writes to the **development** database. Production is
always `make promote` (or `make push-prod` for one source), run by a person
after `make review`.

The task runs while the Claude desktop app is open; if the app was closed at
8am it runs at the next launch. The routine exits 1 when any push reported
failed events or blocked removals, so the report says so; the other sources
still run.

## Tests

`make test` runs the offline suite (parsers against saved pages, merge
rules, the REST signer, the ledger guards, each step of collect's
normalize). `make enrich-eval` scores the enrich prompt against
`tests/evals/enrich/` with live model calls; run it after a
`PROMPT_VERSION` bump. The app side has an `iWrestleTests` target
(`xcodebuild test -scheme iWrestle`) covering the page-following fetch and
record decoding.
