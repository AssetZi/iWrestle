"""FloWrestling, through the schedule API its own site calls.

Flo owns Trackwrestling, so this is the national backbone: its schedule
lists most Track events too. The public pages return 406 to plain HTTP
clients, but the API host does not, so no browser is needed.

Endpoints, found by watching the site's own traffic and probing:

    GET /api/experiences/web/schedule/tab/{day}/partial
        ?version&site_id&tz&limit<=100&offset
        -> page layout JSON: one "table:row" per event (name, "Venue · City, ST",
           UTC start) and a "link" to the next page while there is one

A page can hold fewer rows than the limit and still have a next page, so
paging follows the link, never the row count. An unknown path or limit
answers 200 with a "not found" layout, so the layout type is checked.

Until December 2026 another host (prod-web-api) served a search and an
event record with the organizer contact, street address, coordinates and
registration link. It is gone and nothing public replaces those fields.
The records fetched before then are in data/flo-details.json, which is now
an archive: it cannot be fetched again, so nothing expires or prunes it.
An event in it keeps its contact and place; a newer one is geocoded from
its venue and city and gets the default contact.
"""
from __future__ import annotations

import json
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

import requests

from .. import geocode, ledger
from ..config import DATA_DIR, EVENT_TZ, MONTHS_AHEAD
from ..schema import blank_event, note

SOURCE = "flowrestling"
API_HOST = "https://api.flowrestling.org"
DAY_PATH = "/api/experiences/web/schedule/tab/{day}/partial"
SITE = "https://www.flowrestling.org"
# The API wants the version of the site asking; without one it answers 404.
SITE_VERSION = "1.33.2"
SITE_ID = 2
PAGE = 100
# A busy Saturday is 16 pages. A next link that never ends is a fault.
MAX_PAGES = 100
# An empty day can still link an event or two. This many event links and no
# event read from them, or this many days with nothing, is a new layout.
UNREAD_LINKS = 5
EMPTY_DAYS = 5

DETAIL_ARCHIVE_PATH = DATA_DIR / "flo-details.json"

# Flo shows its own branded still for events with no logo of their own.
# Putting another company's mark on an iWrestle event would be misleading,
# so these fall through to the monogram tile instead.
GENERIC_LOGOS = ("Wrestling-Logo-Overlay", "/images/gb_")

API_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Origin": SITE,
    "Referer": SITE + "/",
}

CORE_ID = re.compile(r"/events/(\d+)")
HREF = re.compile(r'href="([^"]+)"')
CITY_STATE = re.compile(r"^(?:(.*),\s*)?([A-Z]{2})$")
US_STATES = frozenset("""
    AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS
    MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY
""".split())

# A city center is not a place to send anyone, and Track may print the street
# address of the same event. Collect leaves such an event without a location.
PRECISE_ONLY = True


# --- HTTP ----------------------------------------------------------------------

# One slow answer among ~1,000 schedule pages should not lose the whole
# source for the day. Waits between tries, in seconds.
RETRY_WAITS = (5, 20, 60)
# Track blocked this IP once for asking as fast as it could.
PAUSE_SECONDS = 0.3


def _get(session: requests.Session, url: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    for wait in (*RETRY_WAITS, None):
        time.sleep(PAUSE_SECONDS)
        try:
            response = session.get(url, headers=API_HEADERS, params=params, timeout=30)
            if response.status_code < 500 or wait is None:
                response.raise_for_status()
                return response.json()
        except (requests.Timeout, requests.ConnectionError):
            if wait is None:
                raise
        print(f"  flowrestling: {url.split('?')[0]} did not answer, trying again in {wait}s")
        time.sleep(wait)
    raise AssertionError("unreachable")


# --- Listing -------------------------------------------------------------------

def _nodes(payload: Any, kind: str) -> Iterator[dict[str, Any]]:
    """Every object of one layout type, wherever the page nests it."""
    if isinstance(payload, dict):
        if payload.get("type") == kind:
            yield payload
        for value in payload.values():
            yield from _nodes(value, kind)
    elif isinstance(payload, list):
        for value in payload:
            yield from _nodes(value, kind)


def _item(row: dict[str, Any]) -> dict[str, Any] | None:
    """One schedule row as a plain listing, or None when it is not an event."""
    core = CORE_ID.search((row.get("action") or {}).get("url") or "")
    cells = {cell.get("key"): cell.get("data") or {} for cell in row.get("cells") or []}
    details = cells.get("event-details", {})
    times = details.get("textParts") or {}
    name, start = (details.get("text") or "").strip(), times.get("startDateTime")
    if not core or not name or not start:
        return None
    # "Page High School · Page, AZ"; some rows have only "Norfolk, NE".
    venue, _, place = (details.get("subText") or "").rpartition(" · ")
    city = CITY_STATE.match(place.strip())
    # Some rows print the country, "Allen, US".
    state = city.group(2) if city and city.group(2) != "US" else ""
    return {
        "coreId": core.group(1),
        "name": name,
        "startTime": datetime.fromisoformat(start).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "startTimeTbd": bool(times.get("startTimeTbd")),
        "venue": venue.strip(),
        "city": (city.group(1) or "").strip() if city else place.strip(),
        "region": state,
    }


def fetch_day(session: requests.Session, day: date) -> list[dict[str, Any]]:
    """Every listing on one day's schedule, all pages."""
    path = DAY_PATH.format(day=day.isoformat())
    url: str | None = API_HOST + path
    params: dict[str, Any] | None = {
        "version": SITE_VERSION, "site_id": SITE_ID, "tz": EVENT_TZ, "limit": PAGE, "offset": 0,
    }
    items: list[dict[str, Any]] = []
    linked: set[str] = set()
    for _ in range(MAX_PAGES):
        payload = _get(session, url, params)
        if payload.get("type") != "partial:schedule":
            raise RuntimeError(f"flowrestling: {day} answered {payload.get('type')!r}, not a schedule; the API has changed")
        linked.update(CORE_ID.findall(json.dumps(payload)))
        items.extend(item for item in map(_item, _nodes(payload, "table:row")) if item)
        following = next((link["url"] for link in _nodes(payload, "link") if path in (link.get("url") or "")), None)
        if not following:
            if len(linked) >= UNREAD_LINKS and not items:
                raise RuntimeError(f"flowrestling: {day} links {len(linked)} events but none could be read; the API has changed")
            return items
        url, params = API_HOST + following, None
    raise RuntimeError(f"flowrestling: {day} did not end after {MAX_PAGES} pages")


def enumerate_all(session: requests.Session, today: date | None = None) -> list[dict[str, Any]]:
    """Every event in the window, once each: a two-day event is on both days."""
    first = (today or datetime.now(timezone.utc).date()) - timedelta(days=1)
    seen: dict[str, dict[str, Any]] = {}
    for offset in range(30 * MONTHS_AHEAD + 2):
        for item in fetch_day(session, first + timedelta(days=offset)):
            seen.setdefault(item["coreId"], item)
    if not seen:
        raise RuntimeError("flowrestling: a whole year without an event; the API has changed")
    return list(seen.values())


def event_url(item: dict[str, Any]) -> str:
    """The address the directory has always linked to; the site redirects it."""
    return f"{SITE}/nextgen/events/{item['coreId']}/information"


# --- Matching another site's listing ---------------------------------------------

class Matcher:
    """Finds the Flo listing for an event another site lists.

    Used by the Trackwrestling collector: when Flo has the event, Flo's
    version wins if it can be placed on the map. Each day's schedule is
    read once and kept. A failure is raised, not read as "no match": with
    Flo down on 2026-12-14 that sent about 390 Track copies of Flo events
    to development.
    """

    def __init__(self, session: requests.Session):
        self.session = session
        self.days: dict[date, list[dict[str, Any]]] = {}
        self.details = _load_details()

    def _on(self, day: date) -> list[dict[str, Any]]:
        if day not in self.days:
            self.days[day] = fetch_day(self.session, day)
            if len(self.days) >= EMPTY_DAYS and not any(self.days.values()):
                raise RuntimeError(f"flowrestling: {len(self.days)} days without an event; the API has changed")
        return self.days[day]

    def find(self, name: str, day: str, region: str, address: str) -> dict[str, Any] | None:
        if not day:
            return None
        wanted = date.fromisoformat(day)
        for near in (wanted, wanted - timedelta(days=1), wanted + timedelta(days=1)):
            for item in self._on(near):
                start = datetime.fromisoformat(item["startTime"]).date()
                if abs((start - wanted).days) <= 1 and _same_event(name, region, address, item):
                    return item
        return None

    def is_placed(self, item: dict[str, Any]) -> bool:
        """True when Flo's version has a real pin, not a city center.

        The Flo run comes first and leaves what the geocoder said in the
        cache. Track prints the street address, so it keeps the rest.
        """
        event = _to_event(item, self.details.get(item["coreId"]))
        if event.get("location"):
            return True
        return (geocode.cached(event["address"]) or {}).get("confidence") == "precise"


def _same_event(name: str, region: str, address: str, item: dict[str, Any]) -> bool:
    """Same city, and most of the shorter name in the longer one.

    A day's schedule is the whole country, so by name alone "Girls
    Tournament" would match dozens. A copy this misses is still flagged as
    a look-alike when collect reads the ledger.
    """
    places = [part.strip().lower() for part in address.split(",")]
    if item["city"].lower() not in places or (item["region"] and item["region"] != region):
        return False

    def words(text: str) -> set[str]:
        return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 2}
    ours, theirs = words(name), words(item["name"])
    if not ours or not theirs:
        return False
    return len(ours & theirs) / min(len(ours), len(theirs)) >= 0.6


# --- Archived details ------------------------------------------------------------

def _load_details() -> dict[str, Any]:
    """The archive by core id. Damaged, or missing while events are live,
    stops the run: going on would push every known event again without its
    contact and registration link."""
    if not DETAIL_ARCHIVE_PATH.exists():
        if ledger.upcoming_keys(SOURCE, date.today().isoformat()):
            raise RuntimeError(f"flowrestling: {DETAIL_ARCHIVE_PATH} is missing; restore it before collecting")
        return {}
    return {core: entry.get("data") or {} for core, entry in json.loads(DETAIL_ARCHIVE_PATH.read_text()).items()}


def _website_from(descriptions: list[dict[str, Any]]) -> str:
    for item in descriptions or []:
        match = HREF.search(item.get("description") or "")
        if match:
            url = match.group(1).strip()
            if url.startswith("//"):
                url = "https:" + url
            elif not url.startswith("http"):
                url = "https://" + url
            scheme, _, rest = url.partition("://")
            host, slash, path = rest.partition("/")
            return f"{scheme}://{host.lower()}{slash}{path}"
    return ""


def apply_detail(event: dict[str, Any], detail: dict[str, Any]) -> None:
    """Fold an archived event record into an event from the listing."""
    contact = detail.get("eventContact") or {}
    if contact.get("email") and not event["contact"].get("email"):
        event["contact"]["email"] = contact["email"].strip()
    name = (contact.get("name") or "").strip()
    if name and not event["contact"].get("firstName"):
        first, _, last = name.rpartition(" ")
        role_word = re.search(
            r"(team|club|admin|wrestling|group|inc|director|coordinator|staff|committee|tbd|office)",
            name, re.I,
        )
        if first and not role_word:
            event["contact"]["firstName"], event["contact"]["lastName"] = first, last
        else:
            event["contact"]["firstName"], event["contact"]["lastName"] = name, "(Organizer)"
        event["organizer"] = event.get("organizer") or name

    where = detail.get("location") or {}
    fixed = _coordinates(where.get("coordinates"))
    if fixed and not event.get("location"):
        event["location"] = fixed
    address = where.get("address") or {}
    venue = where.get("name") or ""
    if address.get("state") and not event.get("region"):
        event["region"] = address["state"]
    parts = [venue, address.get("line1"), address.get("city"),
             " ".join(filter(None, [address.get("state"), address.get("zipCode")]))]
    full = ", ".join(p for p in parts if p)
    if address.get("line1") and full:
        event["address"] = full

    site = _website_from(detail.get("subEventDescriptions") or [])
    if site and not event.get("organizerWebsite"):
        event["organizerWebsite"] = site

    registration = detail.get("registration") or {}
    if isinstance(registration, dict) and registration.get("url") and not event.get("registration"):
        event["registration"] = registration["url"]

    if detail.get("description"):
        event["detailText"] = (detail["description"] or "")[:3000]


def _coordinates(raw: dict[str, Any] | None) -> dict[str, float] | None:
    """Flo occasionally returns latitude and longitude the wrong way round.

    A latitude beyond 90 with a longitude within 90 is the swapped case,
    and 41 of the first 2,275 national events had it. Anything else out of
    range is dropped rather than guessed.
    """
    if not raw or raw.get("latitude") is None or raw.get("longitude") is None:
        return None
    lat, lon = float(raw["latitude"]), float(raw["longitude"])
    if abs(lat) > 90 and abs(lon) <= 90:
        lat, lon = lon, lat
    if abs(lat) > 90 or abs(lon) > 180:
        return None
    return {"latitude": lat, "longitude": lon}


# --- Mapping to the pipeline's event -------------------------------------------

def _to_event(item: dict[str, Any], detail: dict[str, Any] | None = None) -> dict[str, Any]:
    event = blank_event(SOURCE)
    event["name"] = item["name"]
    # Flo's old id keeps the key of an event that shares its name and day
    # with another. The old ids start with a digit and the first in order
    # keeps the plain key, so a new listing's id has to sort after them.
    event["floId"] = (detail or {}).get("id") or f"n{item['coreId']}"
    event["sourceUrl"] = event_url(item)
    event["rawText"] = json.dumps({"name": item["name"]})

    # Already a UTC instant, which is exactly what CloudKit stores.
    event["date"] = item["startTime"]
    if item["startTimeTbd"]:
        note(event, "start time was TBD at the source")

    # The archive is the better record of the place (a few rows now print
    # another state, or have dropped the venue) until the event moves.
    where = (detail or {}).get("location") or {}
    if item["venue"] and item["venue"].casefold() != (where.get("name") or "").strip().casefold():
        where = {}
    known = where.get("address") or {}
    event["venue"] = item["venue"] or (where.get("name") or "")
    event["region"] = known.get("state") or item["region"]
    if event["venue"]:
        event["address"] = ", ".join(filter(None, [event["venue"], item["city"], event["region"]]))
    else:
        # A city alone would geocode to its center, a pin where nothing is
        # happening. With no address the event waits as pending.
        note(event, "no venue published by FloWrestling")

    if detail:
        logo_url = detail.get("imageUrl") or ""
        if logo_url and not any(mark in logo_url for mark in GENERIC_LOGOS):
            event["logoUrl"] = logo_url
        elif logo_url:
            note(event, "source logo was a FloWrestling placeholder, using monogram")
        apply_detail(event, {**detail, "location": where})
    else:
        note(event, "no organizer contact published by FloWrestling")

    if event["address"] and not event.get("location") and event["region"] not in US_STATES:
        # The geocoder only knows the US: Windsor, ON became Windsor, Indiana.
        event["address"] = ""
        note(event, "no US state published by FloWrestling")

    # The API says nothing about divisions, so collect.py's default applies.
    event["divisionsText"] = ""
    event["formatText"] = ""
    note(event, "divisions not published by the source, verify")
    return event


def _in_window(item: dict[str, Any], now: datetime) -> bool:
    start = datetime.fromisoformat(item["startTime"])
    return now - timedelta(days=1) <= start <= now + timedelta(days=30 * MONTHS_AHEAD)


def collect(
    session: requests.Session,
    *,
    fixture: Path | None = None,
    limit: int | None = None,
    dump_unparsed: bool = False,
) -> list[dict[str, Any]]:
    if fixture:
        rows = _nodes(json.loads(Path(fixture).read_text()), "table:row")
        return [_to_event(item) for item in map(_item, rows) if item][:limit]
    details = _load_details()
    now = datetime.now(timezone.utc)
    listed = [item for item in enumerate_all(session) if _in_window(item, now)]
    return [_to_event(item, details.get(item["coreId"])) for item in listed[:limit]]
