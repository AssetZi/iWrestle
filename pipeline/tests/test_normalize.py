"""Each step of collect's normalize, on its own.

bin/collect.py is a script, so it is imported by path the way test_push_replace
imports push.
"""
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bin"))

import collect as collect_cli  # noqa: E402

from iwpipe import ledger, schema  # noqa: E402

TODAY = date(2026, 9, 7)


def raw(**fields):
    event = schema.blank_event("pywrestling")
    event.update(name="Interstate Classic", dateText="Saturday October 17, 2026",
                 address="Clarion Area High School, 219 Liberty St, Clarion, PA 16214")
    event.update(fields)
    return event


def test_type_and_date_come_from_the_listing_text():
    event = raw(formatText="Double elimination tournament")
    collect_cli.classify_type_and_date(event, TODAY)
    assert event["eventType"] == "tournament"
    assert event["date"].startswith("2026-10-17")

    event = raw(dateText="sometime in the fall")
    collect_cli.classify_type_and_date(event, TODAY)
    assert event["date"] is None
    assert any(n.startswith("unparsed date") for n in event["review"]["notes"])


def test_divisions_default_with_a_note_and_college_opens_are_set_aside(monkeypatch):
    event = raw(divisionsText="Youth, Jr High")
    collect_cli.classify_divisions_and_level(event)
    assert event["ageGroups"] == ["Youth", "Jr High"]

    event = raw(divisionsText="")
    collect_cli.classify_divisions_and_level(event)
    assert event["ageGroups"] == collect_cli.DEFAULT_AGE_GROUPS
    assert "no divisions found, defaulted" in event["review"]["notes"]

    monkeypatch.setattr(collect_cli, "INCLUDE_COLLEGE", False)
    event = raw(name="Clarion Open", venue="Clarion University", divisionsText="")
    collect_cli.classify_divisions_and_level(event)
    assert event["ageGroups"] == ["Open"]
    assert event["review"]["status"] == schema.STATUS_SKIP
    assert "college-level event" in event["review"]["notes"]


def test_placeholders_are_skipped_and_tba_venues_are_not_geocoded():
    event = raw(name="CANCELLED - Interstate Classic")
    assert collect_cli.flag_placeholders(event) is True
    assert event["review"]["status"] == schema.STATUS_SKIP

    event = raw(address="TBA")
    assert collect_cli.flag_placeholders(event) is True
    assert event["review"]["status"] == schema.STATUS_PENDING
    assert "venue still TBA at the source" in event["review"]["notes"]

    assert collect_cli.flag_placeholders(raw()) is False


def test_contact_falls_back_to_the_organizer_and_the_env_email(monkeypatch):
    monkeypatch.setattr(collect_cli, "DEFAULT_CONTACT_EMAIL", "me@club.org")
    event = raw(organizer="Clarion Wrestling Club")
    collect_cli.default_contact(event)
    assert (event["contact"]["firstName"], event["contact"]["lastName"]) == ("Clarion Wrestling Club", "(Organizer)")
    assert event["contact"]["email"] == "me@club.org"
    assert "default contact email" in event["review"]["notes"]

    monkeypatch.setattr(collect_cli, "DEFAULT_CONTACT_EMAIL", "")
    event = raw(contact={"firstName": "Jane", "lastName": "Coach", "email": "", "phone": ""})
    collect_cli.default_contact(event)
    assert event["contact"]["firstName"] == "Jane"
    assert "no contact email: set DEFAULT_CONTACT_EMAIL in .env" in event["review"]["notes"]


def test_normalize_assigns_the_key_and_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr("iwpipe.assets.ASSET_DIR", tmp_path / "assets")
    event = collect_cli.normalize(raw(), None, source="pywrestling", today=TODAY, skip_geocode=True)
    assert event["sourceKey"] == "pywrestling:interstate-classic:2026-10-17"
    assert event["logo"] is None
    assert not (tmp_path / "assets").exists()


def test_twins_get_their_own_asset_folders(tmp_path, monkeypatch):
    """Two listings with one name and day used to share a folder, so one
    twin's flyer named the other."""
    monkeypatch.setattr("iwpipe.assets.ASSET_DIR", tmp_path / "assets")
    # validate() needs a contact email; pin it so the test does not read pipeline/.env.
    monkeypatch.setattr(collect_cli, "DEFAULT_CONTACT_EMAIL", "me@club.org")
    a = collect_cli.normalize(raw(floId="2S9X"), None, source="flowrestling", today=TODAY, skip_geocode=True)
    b = collect_cli.normalize(raw(floId="2gPX"), None, source="flowrestling", today=TODAY, skip_geocode=True)
    a["location"] = b["location"] = {"latitude": 41.2, "longitude": -79.4}
    assert schema.disambiguate_keys([a, b]) == 1
    for event in (a, b):
        collect_cli.attach_assets(event, None)
    assert a["logo"] != b["logo"]
    assert Path(a["logo"]).exists() and Path(b["logo"]).exists()
    assert Path(b["logo"]).parent.name.endswith("_2gPX")
    assert schema.validate(a) == [] and schema.validate(b) == []


def test_ledger_notes_use_the_final_key(tmp_path, monkeypatch):
    monkeypatch.setattr(ledger, "LEDGER_PATH", tmp_path / "pushed.json")
    monkeypatch.setattr("iwpipe.distinct.DISTINCT_PATH", tmp_path / "distinct.json")
    ledger.record("flowrestling:interstate-classic:2026-10-17:2gPX", "production", "R", "Interstate Classic", day="2026-10-17")
    event = raw(sourceKey="flowrestling:interstate-classic:2026-10-17:2gPX", date="2026-10-17T16:00:00Z")
    event["source"] = "flowrestling"
    collect_cli.annotate_from_ledger(event)
    assert "already in production" in event["review"]["notes"]
    assert not any(n.startswith("possible duplicate") for n in event["review"]["notes"])


def test_a_corrected_name_survives_collect_and_clears_the_year_flag(monkeypatch, tmp_path):
    from iwpipe import exclusions, renames

    key = "flowrestling:2026-bgs-brawl-1-concord-nh:2027-03-27"
    monkeypatch.setattr(ledger, "LEDGER_PATH", tmp_path / "pushed.json")
    monkeypatch.setattr(exclusions, "EXCLUDED_PATH", tmp_path / "excluded.json")
    monkeypatch.setattr(renames, "RENAMED_PATH", tmp_path / "renamed.json")
    monkeypatch.setattr("iwpipe.distinct.DISTINCT_PATH", tmp_path / "distinct.json")
    renames.RENAMED_PATH.write_text('{"%s": "2027 BGS Brawl #1 - Concord NH"}' % key)

    event = schema.blank_event("flowrestling")
    event.update(sourceKey=key, name="2026 BGS Brawl #1 - Concord NH", date="2027-03-27T13:00:00Z")
    collect_cli.flag_oddities(event)
    assert any(n.startswith("name says") for n in event["review"]["notes"])

    collect_cli.annotate_from_ledger(event)

    assert event["name"] == "2027 BGS Brawl #1 - Concord NH"
    assert event["sourceKey"] == key
    assert not any(n.startswith("name says") for n in event["review"]["notes"])


def test_a_youth_tournament_in_a_college_gym_is_listed_when_its_divisions_say_youth(monkeypatch):
    """The Cat Classic at Pitt-Johnstown: pywrestling's icons say Youth and Jr High."""
    monkeypatch.setattr(collect_cli, "INCLUDE_COLLEGE", False)
    cat = dict(
        name="The Cat Classic", dateText="Sunday December 20, 2026",
        venue="Wrestling University of Pittsburgh at Johnstown Sports Center",
        address="Wrestling University of Pittsburgh at Johnstown Sports Center, 450 Schoolhouse Road, Johnstown, PA 15904",
    )
    event = collect_cli.normalize(
        raw(**cat, divisionsText="Youth, Jr High"),
        None, source="pywrestling", today=TODAY, skip_geocode=True,
    )
    assert event["review"]["status"] == schema.STATUS_PENDING
    assert "college-level event" not in event["review"]["notes"]
    assert event["ageGroups"] == ["Youth", "Jr High"]

    # With no divisions published, a "Classic" at a university is still a college open.
    event = collect_cli.normalize(raw(**cat), None, source="pywrestling", today=TODAY, skip_geocode=True)
    assert event["review"]["status"] == schema.STATUS_SKIP
    assert "college-level event" in event["review"]["notes"]


def test_the_name_rules_set_an_event_aside():
    for name, note in (("Alta @ Bountiful", "dual meet"), ("Falcon JV Invite", "invitational"), ("Gravette Tri", "small meet")):
        event = collect_cli.normalize(raw(name=name), None, source="pywrestling", today=TODAY, skip_geocode=True)
        assert event["review"]["status"] == schema.STATUS_SKIP
        assert note in event["review"]["notes"]
    # A registration link does not save one, and an ordinary name is not touched.
    event = collect_cli.normalize(
        raw(name="Falcon Invitational", registration="https://example.org/r"),
        None, source="pywrestling", today=TODAY, skip_geocode=True)
    assert event["review"]["status"] == schema.STATUS_SKIP
    event = collect_cli.normalize(raw(), None, source="pywrestling", today=TODAY, skip_geocode=True)
    assert event["review"]["status"] == schema.STATUS_PENDING


def test_an_invitational_is_not_geocoded(monkeypatch):
    """It is never pushed, so its address would only spend lookups."""
    monkeypatch.setattr(collect_cli, "locate", lambda event, session: (_ for _ in ()).throw(AssertionError))
    collect_cli.normalize(raw(name="Falcon Invitational"), None, source="pywrestling", today=TODAY)


def _powerade(monkeypatch, tmp_path):
    from iwpipe import distinct, exclusions, renames

    monkeypatch.setattr(ledger, "LEDGER_PATH", tmp_path / "pushed.json")
    monkeypatch.setattr(exclusions, "EXCLUDED_PATH", tmp_path / "excluded.json")
    monkeypatch.setattr(renames, "RENAMED_PATH", tmp_path / "renamed.json")
    monkeypatch.setattr(distinct, "DISTINCT_PATH", tmp_path / "distinct.json")
    gym = {"latitude": 40.2504513, "longitude": -80.1946225}
    boys = "flowrestling:2026-boys-powerade-tournament:2026-12-29"
    ledger.record(boys, "production", "R", "2026 Boys Powerade Tournament", day="2026-12-29", location=gym)
    event = schema.blank_event("pywrestling")
    event.update(sourceKey="pywrestling:powerade-open-tournament:2026-12-27", name="Powerade Open Tournament",
                 date="2026-12-27T17:00:00Z", location=gym)
    return event, boys


def test_a_look_alike_at_the_same_gym_two_days_later_is_set_aside(monkeypatch, tmp_path):
    event, boys = _powerade(monkeypatch, tmp_path)
    collect_cli.annotate_from_ledger(event)
    assert event["review"]["status"] == schema.STATUS_SKIP
    assert f"possible duplicate of {boys}" in event["review"]["notes"]


def test_a_pair_ruled_distinct_is_not_set_aside_at_collect(monkeypatch, tmp_path):
    from iwpipe import distinct

    event, boys = _powerade(monkeypatch, tmp_path)
    distinct.add(event["sourceKey"], boys)
    collect_cli.annotate_from_ledger(event)
    assert event["review"]["status"] != schema.STATUS_SKIP
    assert not any(n.startswith(("possible duplicate", "same day a few km")) for n in event["review"]["notes"])


def test_a_ruling_frees_only_its_own_pair(monkeypatch, tmp_path):
    from iwpipe import distinct

    event, boys = _powerade(monkeypatch, tmp_path)
    other = "trackwrestling:powerade:2026-12-28"
    ledger.record(other, "production", "R2", "Powerade", day="2026-12-28", location=event["location"])
    distinct.add(event["sourceKey"], boys)
    collect_cli.annotate_from_ledger(event)
    assert event["review"]["status"] == schema.STATUS_SKIP
    assert event["review"]["notes"][-1] == f"possible duplicate of {other}"


def test_a_ruling_also_drops_the_nearby_note(monkeypatch, tmp_path):
    from iwpipe import distinct

    event, boys = _powerade(monkeypatch, tmp_path)
    distinct.add(event["sourceKey"], boys)
    other = "trackwrestling:canonsburg-open:2026-12-27"
    # About 4 km north of the gym: past "same event", inside "check for duplicate".
    up_the_road = {"latitude": event["location"]["latitude"] + 0.036, "longitude": event["location"]["longitude"]}
    ledger.record(other, "production", "R3", "Canonsburg Open", day="2026-12-27", location=up_the_road)
    collect_cli.annotate_from_ledger(event)
    assert any(n.startswith(f"same day a few km from {other}") for n in event["review"]["notes"])

    event["review"]["notes"] = []
    distinct.add(event["sourceKey"], other)
    collect_cli.annotate_from_ledger(event)
    assert not any(n.startswith("same day a few km") for n in event["review"]["notes"])


def test_a_damaged_distinct_file_stops_collect_before_the_scrape(monkeypatch, tmp_path, capsys):
    from iwpipe import distinct

    monkeypatch.setattr(distinct, "DISTINCT_PATH", tmp_path / "distinct.json")
    distinct.DISTINCT_PATH.write_text("[[")

    def no_scrape(*args, **kwargs):
        raise AssertionError("scraped with a damaged distinct.json")

    monkeypatch.setattr(collect_cli, "make_session", no_scrape)
    monkeypatch.setattr(sys, "argv", ["collect.py", "--source", "pywrestling"])
    assert collect_cli.main() == 1
    assert "is not valid JSON" in capsys.readouterr().out


def test_a_dual_meet_is_not_geocoded(monkeypatch):
    """Duals fill the national listing, and none of them are listed."""
    asked = []
    monkeypatch.setattr(collect_cli.geocode, "lookup", lambda session, address: asked.append(address))
    event = collect_cli.normalize(raw(name="Alta @ Bountiful"), None, source="pywrestling", today=TODAY)
    assert "dual meet" in event["review"]["notes"]
    assert asked == []


def test_nothing_is_drawn_or_compared_for_a_name_set_aside(monkeypatch):
    monkeypatch.setattr(collect_cli.assets, "ensure_assets", lambda *a, **k: pytest.fail("drew a logo"))
    monkeypatch.setattr(collect_cli.ledger, "contains", lambda key, environment: environment == "production")
    monkeypatch.setattr(collect_cli.ledger, "find_similar", lambda *a: pytest.fail("looked for a duplicate"))
    event = collect_cli.normalize(raw(name="Alta @ Bountiful"), None, source="pywrestling", today=TODAY)
    collect_cli.attach_assets(event, None)
    collect_cli.annotate_from_ledger(event)
    assert event["review"]["status"] == schema.STATUS_SKIP
    assert "already in production" in event["review"]["notes"], "push has to know to take it down"


@pytest.mark.parametrize("source, located", [("flowrestling", False), ("trackwrestling", True)])
def test_a_city_level_geocode_holds_a_flo_event_back(monkeypatch, source, located):
    """Flo is pushed before Track is read, so its city-center pin would go
    live and Track's street address would be set aside as the duplicate."""
    hit = {"latitude": 41.2, "longitude": -75.9, "confidence": "city"}
    monkeypatch.setattr(collect_cli.geocode, "lookup", lambda session, address: hit)
    event = collect_cli.normalize(raw(name="Coal Classic"), None, source=source, today=TODAY)
    assert bool(event.get("location")) is located
    assert ("missing location" in schema.validate(event)) is not located
