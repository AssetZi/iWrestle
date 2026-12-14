#!/usr/bin/env python3
"""Scrape one source into a normalized, reviewable JSON file.

    python bin/collect.py --source pywrestling
    python bin/collect.py --source pywrestling --from-fixture fixtures/py.html

Collectors only extract raw text. Everything that must match the app exactly
(age groups, event type, timestamps, coordinates, assets) is normalized here,
in one place, as a sequence of named steps that each do one thing:

    normalize      type, date, divisions, level, placeholders, contact, key, geocode
    attach_assets  logo and flyer on disk, contact read off the flyer PDF, final checks

Keys are made distinct between the two, so two listings that share a name
and day each get their own asset folder and their own ledger entry.
"""
from __future__ import annotations

import argparse
import re
import sys
from datetime import date, datetime
from pathlib import Path

import _bootstrap  # noqa: F401

import requests

from iwpipe import assets, distinct, exclusions, geocode, ledger, level, mapping, netcheck, pdftext, renames, schema
from iwpipe.collectors import COLLECTORS
from iwpipe.config import DATA_DIR, DEFAULT_CONTACT_EMAIL, INCLUDE_COLLEGE
from iwpipe.http import make_session
from iwpipe.term import BOLD, RED, RESET, YELLOW

DEFAULT_AGE_GROUPS = ["Youth", "Jr High", "High School"]


# --- normalize: one step per concern ------------------------------------------

def classify_type_and_date(event, today) -> None:
    event["eventType"] = mapping.normalize_event_type(
        event.get("name", ""), event.get("formatText", ""), event.get("rawText", "")
    )
    if not event.get("date"):
        from iwpipe.dates import to_utc_iso

        event["date"] = to_utc_iso(
            event.get("dateText", ""), event.get("timeText"), today=today
        )
    if not event.get("date"):
        schema.note(event, f"unparsed date: {event.get('dateText', '')!r}")


def classify_divisions_and_level(event) -> None:
    groups, unknown = mapping.normalize_age_groups(
        " ".join(filter(None, [event.get("divisionsText", ""), event.get("name", "")]))
    )
    if groups:
        event["ageGroups"] = groups
    if unknown:
        schema.note(event, "unmapped division tokens: " + ", ".join(unknown))

    # A college or adult open is not youth wrestling: mark it Open and, by
    # default, keep it out of the directory.
    # The divisions a source publishes count as a youth marker: a youth
    # tournament held in a college gym ("The Cat Classic" at Pitt-Johnstown)
    # says so there and nowhere else.
    described = " ".join(filter(None, [event.get("detailText", ""), event.get("divisionsText", "")]))
    tier = level.classify_level(event.get("name", ""), event.get("venue", ""), described)
    if tier:
        event["ageGroups"] = ["Open"]
        schema.note(event, f"{tier}-level event")
        if not INCLUDE_COLLEGE:
            event["review"]["status"] = schema.STATUS_SKIP

    if not event.get("ageGroups"):
        schema.note(event, "no divisions found, defaulted")
        event["ageGroups"] = list(DEFAULT_AGE_GROUPS)


def flag_dual(event) -> bool:
    """A dual meet ("Alta @ Bountiful", "Air Force vs Army") is not listed.
    Returns True when the event is one."""
    if not level.is_dual(event.get("name", "")):
        return False
    schema.note(event, "dual meet")
    event["review"]["status"] = schema.STATUS_SKIP
    return True


def flag_invitational(event) -> bool:
    """An invitational is not listed. Returns True when the event is one."""
    if not level.is_invitational(event.get("name", "")):
        return False
    schema.note(event, "invitational")
    event["review"]["status"] = schema.STATUS_SKIP
    return True


def set_aside_by_name(event) -> bool:
    """True for a listing its name alone rules out. Most of the national
    schedule is these, so nothing is drawn or looked up for them."""
    name = event.get("name", "")
    return level.is_dual(name) or level.is_invitational(name) or level.is_placeholder(name)


def flag_placeholders(event) -> bool:
    """Cancelled listings are not events; a "TBA" venue is real but unfinished.
    Returns True when there is nothing worth geocoding."""
    if level.is_placeholder(event.get("name", "")):
        schema.note(event, "cancelled or placeholder listing")
        event["review"]["status"] = schema.STATUS_SKIP
        return True
    if level.venue_is_tba(event.get("address", "")):
        schema.note(event, "venue still TBA at the source")
        return True
    return False


def default_contact(event) -> None:
    contact = event.setdefault(
        "contact", {"firstName": "", "lastName": "", "email": "", "phone": ""}
    )
    if not contact.get("firstName"):
        organizer = event.get("organizer") or event.get("name", "Event")
        contact["firstName"] = organizer[:60]
        contact["lastName"] = "(Organizer)"
        schema.note(event, "organizer used as contact name")
    if not contact.get("email"):
        contact["email"] = DEFAULT_CONTACT_EMAIL
        if not DEFAULT_CONTACT_EMAIL:
            schema.note(event, "no contact email: set DEFAULT_CONTACT_EMAIL in .env")
        elif DEFAULT_CONTACT_EMAIL.endswith("example.com"):
            schema.note(
                event,
                "placeholder contact email: set a real DEFAULT_CONTACT_EMAIL in .env",
            )
        else:
            schema.note(event, "default contact email")


def locate(event, session, *, precise_only=False) -> None:
    if event.get("location") or not event.get("address"):
        return
    hit = geocode.lookup(session, event["address"])
    if hit and precise_only and hit.get("confidence") == "city":
        schema.note(event, "only the city could be located, held back")
    elif hit:
        event["location"] = {"latitude": hit["latitude"], "longitude": hit["longitude"]}
        if hit.get("confidence") == "city":
            schema.note(event, "city-level geocode, verify address")
    else:
        schema.note(event, "geocode failed")


def normalize(event, session, *, source, today, skip_geocode=False):
    """Raw collector output -> an event with a key, flagged where doubtful.

    No files are written here; attach_assets does that once keys are final.
    """
    event.setdefault("source", source)
    event.setdefault("review", {"status": schema.STATUS_PENDING, "notes": []})
    classify_type_and_date(event, today)
    classify_divisions_and_level(event)
    if flag_dual(event):
        skip_geocode = True
    if flag_invitational(event):
        skip_geocode = True
    if flag_placeholders(event):
        skip_geocode = True
    default_contact(event)
    event["sourceKey"] = schema.source_key(
        source, event.get("name", ""), event.get("date") or ""
    )
    if not skip_geocode:
        locate(event, session, precise_only=getattr(COLLECTORS.get(source), "PRECISE_ONLY", False))
    return event


# --- attach_assets: files on disk, then what they tell us -----------------------

def read_flyer_contact(event, folder, site_emails, session) -> None:
    """A real flyer PDF beats every default: read the contact off it,
    unless it turns out to be another event's flyer."""
    source_pdf = folder / "source-flyer.pdf"
    if not source_pdf.exists():
        return
    event["flyerText"] = pdftext.extract_text(source_pdf)
    match = pdftext.pdf_matches_event(event["flyerText"], event)
    event["flyerMatch"] = match
    if match is False:
        source_pdf.unlink()
        event["flyer"]["url"] = None
        event["flyerText"] = ""
        assets.ensure_assets(session, event, force=True)
        schema.note(event, "flyer PDF names a different event, dropped")
    ignore = set(site_emails) | {e.lower() for e in event.get("ignoreEmails", [])}
    email, phone = pdftext.contacts_from_text(event["flyerText"], ignore)
    contact = event["contact"]
    if email and schema.is_default_email(contact.get("email", "")):
        contact["email"] = email
        schema.drop_notes(event, schema.DEFAULT_EMAIL_NOTES)
        schema.note(event, "email from flyer PDF")
    if phone and not contact.get("phone"):
        contact["phone"] = phone
        schema.note(event, "phone from flyer PDF")


def flag_oddities(event) -> None:
    # "2027 Battle in the Burgh" dated 2026 is a placeholder listing.
    year_in_name = re.search(r"\b(20\d\d)\b", event.get("name", ""))
    if year_in_name and event.get("date") and year_in_name.group(1) != event["date"][:4]:
        schema.note(event, f"name says {year_in_name.group(1)} but date is {event['date'][:4]}, verify")

    # A venue still "TBA" with nothing to place on the map is not listable
    # yet; keep it out of the pending pile so review stays readable.
    if level.venue_is_tba(event.get("address", "")) and not event.get("location"):
        event["review"]["status"] = schema.STATUS_SKIP


def attach_assets(event, session, *, site_emails=frozenset(), refresh_assets=False):
    if event.get("date") and event.get("name") and not set_aside_by_name(event):
        _, _, asset_notes = assets.ensure_assets(session, event, force=refresh_assets)
        for text in asset_notes:
            schema.note(event, text)
        folder = assets.event_asset_dir(event["sourceKey"])
        event["logo"] = str(folder / "logo.png")
        event.setdefault("flyer", {})["path"] = str(folder / "flyer.pdf")
        read_flyer_contact(event, folder, site_emails, session)

    flag_oddities(event)
    for problem in schema.validate(event):
        schema.note(event, problem)
    return event


# --- Against the ledger --------------------------------------------------------

def load_rulings() -> set[frozenset[str]] | None:
    """data/distinct.json, or None with the reason printed when it is damaged."""
    try:
        return distinct.load()
    except ValueError as error:
        print(f"{RED}{error}{RESET}")
        return None


def annotate_from_ledger(event, apart: set[frozenset[str]] | None = None) -> None:
    """Exclusions, where it already is, and look-alikes from other sources.

    apart is the pairs a person ruled to be two events (data/distinct.json),
    read here when the caller has not read it already. Such a pair is neither
    set aside nor flagged again.
    """
    excluded = exclusions.reason_for(event["sourceKey"])
    if excluded:
        event["review"]["status"] = schema.STATUS_SKIP
        schema.note(event, f"excluded: {excluded}")

    renamed = renames.name_for(event["sourceKey"])
    if renamed:
        event["name"] = renamed
        notes = event["review"].get("notes", [])
        schema.drop_notes(event, [n for n in notes if n.startswith("name says")])

    # Being in one environment's ledger must not block the other: push
    # refuses repeats per environment on its own. Just say where it is.
    for environment in ("development", "production"):
        if ledger.contains(event["sourceKey"], environment):
            schema.note(event, f"already in {environment}")
    if set_aside_by_name(event):
        return

    if apart is None:
        apart = distinct.load()

    def still_open(keys):
        return [key for key in keys if frozenset((event["sourceKey"], key)) not in apart]

    day = (event.get("date") or "")[:10]
    duplicates = still_open(ledger.find_similar(
        event["sourceKey"], schema.slug(event.get("name", "")), day, event.get("location"),
    ))
    if duplicates:
        event["review"]["status"] = schema.STATUS_SKIP
        schema.note(event, "possible duplicate of " + ", ".join(duplicates))
        return
    nearby = still_open(ledger.find_nearby(event["sourceKey"], day, event.get("location")))
    if nearby:
        schema.note(event, "same day a few km from " + ", ".join(nearby) + ", check for duplicate")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, choices=sorted(COLLECTORS))
    parser.add_argument("--from-fixture", type=Path)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--skip-geocode", action="store_true")
    parser.add_argument("--dump-unparsed", action="store_true")
    parser.add_argument(
        "--refresh-assets", action="store_true",
        help="regenerate logos and flyers even if they exist (after code changes)",
    )
    args = parser.parse_args()

    # Read before the scrape, so a damaged file costs nothing.
    apart = load_rulings()
    if apart is None:
        return 1

    session = make_session()
    collector = COLLECTORS[args.source]
    site_emails = getattr(collector, "SITE_EMAILS", frozenset())
    extra = {"flo_session": session} if args.source == "trackwrestling" else {}
    try:
        raw = collector.collect(
            session, fixture=args.from_fixture, limit=args.limit,
            dump_unparsed=args.dump_unparsed, **extra,
        )
    except (requests.ConnectionError, requests.Timeout) as error:
        # No file is written: the newest file stays the last good collect.
        print(f"{RED}{args.source}: network unreachable{RESET} ({netcheck.brief(error)}), skipped this run")
        return 1
    print(f"collected {len(raw)} raw listings from {args.source}")

    today = date.today()
    today_iso = today.isoformat()
    events = [
        normalize(item, session, source=args.source, today=today, skip_geocode=args.skip_geocode)
        for item in raw
    ]

    # Two listings with one natural key would take turns overwriting each
    # other's record; give the later ones a stable suffix before anything
    # (asset folders, ledger checks) is keyed on it.
    changed = schema.disambiguate_keys(events)
    if changed:
        print(f"{changed} listings share a name and day with another; keys made distinct")

    for event in events:
        attach_assets(event, session, site_emails=site_emails, refresh_assets=args.refresh_assets)

    try:
        with ledger.lock():
            for event in events:
                annotate_from_ledger(event, apart)

            seen_keys = {e["sourceKey"] for e in events}
            claimed: set[str] = set()
            for event in events:
                if any(ledger.contains(event["sourceKey"], env) for env in ("development", "production")):
                    continue
                moved = ledger.find_moved(
                    args.source, schema.slug(event.get("name", "")),
                    (event.get("date") or "")[:10], seen_keys, today_iso,
                )
                if moved:
                    # The old listing is gone from the site; push replaces its record.
                    event["movedFrom"] = moved[0]
                    schema.note(event, f"moved from {moved[0].rsplit(':', 1)[-1]}")
                    continue
                renamed = [
                    key for key in ledger.find_renamed(
                        args.source, schema.slug(event.get("name", "")),
                        (event.get("date") or "")[:10], event.get("location"), seen_keys, today_iso,
                    ) if key not in claimed
                ]
                if renamed:
                    # Same day, same gym, nearly the same name: one event renamed.
                    claimed.add(renamed[0])
                    event["movedFrom"] = renamed[0]
                    schema.note(event, f"renamed from {schema.base_key(renamed[0]).split(':')[1]}")

            # An upcoming event that stopped appearing here is probably cancelled.
            # An empty or badly short scrape (the site blocked us, the markup
            # changed) says nothing about any of them.
            partial, expected = ledger.looks_partial(args.source, len(seen_keys), today_iso)
            if not raw:
                print(f"{YELLOW}nothing collected; not counting anything as missing{RESET}")
            elif partial:
                print(
                    f"{RED}{BOLD}scrape looks partial{RESET}: {len(seen_keys)} listings where the "
                    f"ledger expects about {expected}; not counting anything as missing. "
                    f"Check the {args.source} parser before the next run."
                )
            else:
                missing = ledger.mark_misses(args.source, seen_keys, today_iso)
                due = sum(1 for m in missing if m["missCount"] >= ledger.MISS_LIMIT)
                if missing:
                    print(f"{len(missing)} pushed listings gone from {args.source}, {due} due for removal")
                    for entry in missing[:15]:
                        print(f"  {entry['date']}  {entry['name'][:50]}  (missed {entry['missCount']}x, {entry['environment']})")
    except ledger.LedgerError as error:
        print(f"{RED}{error}{RESET}")
        return 1

    # Two events sharing one registration form is how one of them ends up
    # with the other's flyer; say so where a person will see it.
    by_form: dict[str, list] = {}
    for event in events:
        if event.get("registration"):
            by_form.setdefault(event["registration"], []).append(event)
    for shared in by_form.values():
        if len(shared) > 1:
            for event in shared:
                others = ", ".join(e["name"] for e in shared if e is not event)
                schema.note(event, f"registration form shared with {others}")

    out = args.out or DATA_DIR / (
        f"events.{args.source}.{datetime.now().strftime('%Y%m%d')}.json"
    )
    schema.dump(out, args.source, events)

    ready = sum(1 for e in events if not schema.validate(e))
    print(f"wrote {out} ({ready}/{len(events)} complete)")
    print("next: python bin/review.py", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
