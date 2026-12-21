"""Brock's triage rules, where they have gone wrong before.

triage.py lives with the iwrestle-events skill, so it is imported by path.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(
    0, str(Path(__file__).resolve().parents[2] / ".claude/skills/iwrestle-events/scripts")
)

import triage  # noqa: E402


def event(name, date):
    return {"name": name, "date": date}


@pytest.mark.parametrize("name, date, corrected", [
    ("2025 TCNJ Pride", "2026-12-19", "2026 TCNJ Pride"),
    ("Blue Devil Bash 2026", "2027-01-31", "Blue Devil Bash 2027"),
    ("2026 Falcon Classic", "2026-12-05", None),
    ("2026-2027 Kickoff", "2027-01-02", None),
    ("2025 Classic 2025", "2026-12-05", None),   # a repeated year is left for Brock
    # Not seasons: the second number is not the next year.
    ("Smith Memorial 2026 - 32 Team Duals", "2027-01-09", "Smith Memorial 2027 - 32 Team Duals"),
])
def test_a_lone_year_that_disagrees_with_the_date_is_corrected(name, date, corrected):
    assert triage.corrected_name(event(name, date)) == corrected


@pytest.mark.parametrize("name, date", [
    ("2026-27 Badger Duals", "2027-01-02"),   # became "2027-27 Badger Duals" on 2026-11-25
    ("HOLD TP9 2026-27", "2027-03-06"),
    ("2026/27 Winter Series", "2027-02-01"),
    ("Winter Series 2026 - 27", "2027-02-01"),
    ("2026\u201327 Badger Duals", "2027-01-02"),
    ("2026\u201427 Badger Duals", "2027-01-02"),
    ("2026-'27 Badger Duals", "2027-01-02"),
    ("2026.27 Badger Duals", "2027-01-02"),
    ("2026-\u201927 Badger Duals", "2027-01-02"),   # curly apostrophe
    ("2026\u201127 Badger Duals", "2027-01-02"),    # non-breaking hyphen
    ("2026\u221227 Badger Duals", "2027-01-02"),    # minus sign
    ("2024-25 Badger Duals", "2027-01-02"),    # the wrong season: left for Brock, not rewritten
])
def test_a_season_range_is_not_a_wrong_year(name, date):
    assert triage.corrected_name(event(name, date)) is None


def plan_for(monkeypatch, name, date, note):
    monkeypatch.setattr(triage.exclusions, "load", lambda: {})
    monkeypatch.setattr(triage.renames, "load", lambda: {})
    key = "flowrestling:x:" + date
    events = {key: {
        "name": name, "date": date, "source": "flowrestling", "sourceKey": key,
        "review": {"status": "pending", "notes": [note]},
    }}
    return triage.build_plan(events), key


def test_a_season_that_covers_the_date_is_not_left_for_brock(monkeypatch):
    """collect still notes it; triage must not list it every week."""
    (plan, renamed, remains), _ = plan_for(
        monkeypatch, "2026-27 Badger Duals", "2027-01-02",
        "name says 2026 but date is 2027, verify",
    )
    assert (plan, renamed, dict(remains)) == ({}, {}, {})


@pytest.mark.parametrize("name, date, year", [
    ("2024-25 Badger Duals", "2027-01-02", "2024"),
    ("2025-26 Holiday Duals", "2026-12-19", "2025"),   # last season's name, relisted
    ("2026-27 Badger Duals", "2027-12-04", "2026"),
    ("2025-2026 Kickoff", "2026-12-05", "2025"),       # the four-digit spelling too
])
def test_a_season_that_misses_the_date_is_left_for_brock(monkeypatch, name, date, year):
    note = f"name says {year} but date is {date[:4]}, verify"
    (plan, renamed, remains), key = plan_for(monkeypatch, name, date, note)
    assert (plan, renamed, dict(remains)) == ({}, {}, {key: [note]})


@pytest.mark.parametrize("name, date, year", [
    ("2026-27 Kickoff Classic", "2027-01-09", "2026"),
    ("2026-2027 Team Duals", "2027-01-09", "2026"),
    ("Winter 2026 & 2027", "2027-01-09", "2026"),      # no season, but the year is named
])
def test_a_name_that_fits_the_date_is_not_left_for_brock(monkeypatch, name, date, year):
    note = f"name says {year} but date is {date[:4]}, verify"
    (plan, renamed, remains), _ = plan_for(monkeypatch, name, date, note)
    assert (plan, renamed, dict(remains)) == ({}, {}, {})


def test_a_season_runs_july_through_june():
    assert triage.season_covers("2026-27 Kickoff Classic", "2026-11-28")
    assert triage.season_covers("2026-27 Kickoff Classic", "2027-06-30")
    assert not triage.season_covers("2026-27 Kickoff Classic", "2027-07-01")
    assert not triage.season_covers("2026-27 Kickoff Classic", None)


def test_a_youth_tournament_in_a_college_gym_is_not_a_college_event():
    """Rule 2 must agree with collect about the Cat Classic at Pitt-Johnstown."""
    cat = {
        "name": "The Cat Classic", "date": "2026-12-20",
        "venue": "Wrestling University of Pittsburgh at Johnstown Sports Center",
    }
    assert triage.is_college(cat)
    assert not triage.is_college({**cat, "divisionsText": "Youth, Jr High"})


# --- Same-day listings that are, and are not, one event ----------------------

def listing(key, name, *, near=(), email="", status="approved", address="1 Main Street, Gibsonia, PA 15044"):
    notes = [f"same day a few km from {other}, check for duplicate" for other in near]
    contact = {"email": email} if email else {}
    return key, {
        "name": name, "date": key.split(":")[2], "source": key.split(":")[0], "address": address,
        "sourceKey": key, "contact": contact, "review": {"status": status, "notes": notes},
    }


SALUTE_PYW = "pywrestling:salute-to-service-showdown:2027-01-30"
SALUTE_FLO = "flowrestling:2027-btc-salute-to-service-showdown-open-and-duals:2027-01-30"
RAM_SLAM = "pywrestling:pine-richland-ram-slam:2027-01-30"


def plan_of(monkeypatch, tmp_path, listings, apart=()):
    monkeypatch.setattr(triage.exclusions, "load", lambda: {})
    monkeypatch.setattr(triage.renames, "load", lambda: {})
    monkeypatch.setattr(triage.ledger, "get", lambda key, env: None)
    monkeypatch.setattr(triage.distinct, "DISTINCT_PATH", tmp_path / "distinct.json")
    for a, b in apart:
        triage.distinct.add(a, b)
    plan, _, _ = triage.build_plan(dict(listings))
    return plan


def salute_listings():
    """2026-11-30: one event on two sites, and an unrelated one up the road."""
    return [
        listing(SALUTE_PYW, "Salute To Service Showdown", near=[SALUTE_FLO]),
        listing(SALUTE_FLO, "2027 BTC Salute To Service Showdown Open and Duals",
                near=[RAM_SLAM], email="coach@example.org"),
        listing(RAM_SLAM, "Pine Richland Ram Slam", email="a@example.org"),
    ]


BRAIDS_NC = "flowrestling:battle-of-the-braids:2027-01-09"
BRAIDS_PA = "flowrestling:battle-of-the-braids:2027-01-09:n16266226"


def braids(address):
    """2026-12-21: the Carlisle, PA listing was dropped as a copy of the North Carolina one."""
    return [
        listing(BRAIDS_NC, "Battle of the Braids", email="coach@example.org",
                address="Tryon International, 25 International Boulevard, Mill Spring, NC 28756"),
        listing(BRAIDS_PA, "Battle of the Braids", near=[BRAIDS_NC], address=address),
    ]


def test_one_name_on_one_day_in_one_state_is_a_duplicate(monkeypatch, tmp_path):
    plan = plan_of(monkeypatch, tmp_path, braids("Polk County High School, Columbus, NC"))
    assert plan == {BRAIDS_PA: f"same-date duplicate of {BRAIDS_NC}"}


@pytest.mark.parametrize("address", ["Carlisle Expo Center, Carlisle, PA", "Carlisle Expo Center", ""])
def test_a_look_alike_in_another_state_or_none_is_left_for_brock(monkeypatch, tmp_path, address):
    listings = braids(address)
    assert plan_of(monkeypatch, tmp_path, listings) == {}
    _, _, remains = triage.build_plan(dict(listings))
    assert list(remains) == [BRAIDS_PA] and BRAIDS_NC in remains[BRAIDS_PA][0]


def test_a_listing_dropped_for_another_reason_is_not_also_left_for_brock(monkeypatch, tmp_path):
    """Rumble on the River, 2026-12-21: asked about one pair while excluded by another."""
    twin = "trackwrestling:battle-of-the-braids:2027-01-09"
    key, flagged = braids("Carlisle Expo Center, Carlisle, PA")[1]
    flagged["review"]["notes"].append(f"possible duplicate of {twin}")
    listings = [
        braids("")[0], (key, flagged),
        listing(twin, "Battle of the Braids", email="a@example.org", address="Carlisle Expo Center, Carlisle, PA 17013"),
    ]
    assert plan_of(monkeypatch, tmp_path, listings) == {BRAIDS_PA: f"same-date duplicate of {twin}"}
    _, _, remains = triage.build_plan(dict(listings))
    assert not remains


def test_a_pair_whose_other_listing_is_dropped_is_not_left_for_brock(monkeypatch, tmp_path):
    """Virginia Duals, 2026-12-21: asked about a pair with a listing the same plan excludes."""
    twin = "trackwrestling:battle-of-the-braids:2027-01-09"
    nc_key, nc = braids("")[0]
    nc["review"]["notes"].append(f"possible duplicate of {twin}")
    listings = [
        (nc_key, nc), braids("Carlisle Expo Center, Carlisle, PA")[1],
        listing(twin, "Battle of the Braids", email="coach@example.org", address="Tryon International, Mill Spring, NC",
                near=[nc_key]),
    ]
    listings[2][1]["contact"]["phone"] = "555-0100"
    assert plan_of(monkeypatch, tmp_path, listings) == {BRAIDS_NC: f"same-date duplicate of {twin}"}
    _, _, remains = triage.build_plan(dict(listings))
    assert not remains


@pytest.mark.parametrize("address, state", [
    ("Carlisle Expo Center, 100 K Street, Carlisle, PA 17024", "PA"),
    ("Marion County National Guard Armory, Fairmont, WV", "WV"),
    (", 38 Bartholdi Avenue, Butler, NJ 07405.", "NJ"),
    ("Glen Allen High School, Glen Allen, VA 23060-1234, USA", "VA"),
    ("Towanda High School, 1 High School Drive, Towanda PA 18848", "PA"),
    ("Lincoln MS", None),
    ("Claysburg Kimmel High School", None),
    ("Gym, Springfield, XX", None),
    ("", None),
])
def test_the_state_is_read_off_the_end_of_the_address(address, state):
    assert triage.state_of({"address": address}) == state


def test_a_pair_ruled_distinct_is_left_alone(monkeypatch, tmp_path):
    plan = plan_of(monkeypatch, tmp_path, salute_listings(), apart=[(SALUTE_FLO, RAM_SLAM)])
    assert plan == {SALUTE_PYW: f"same-date duplicate of {SALUTE_FLO}"}


def test_distinct_pairs_are_stored_once_whatever_the_order(monkeypatch, tmp_path):
    monkeypatch.setattr(triage.distinct, "DISTINCT_PATH", tmp_path / "distinct.json")
    assert triage.distinct.load() == set()
    assert triage.distinct.add("b:x:2027-01-30", "a:y:2027-01-30") is True
    assert triage.distinct.add("a:y:2027-01-30", "b:x:2027-01-30") is False
    assert (tmp_path / "distinct.json").read_text() == '[\n  [\n    "a:y:2027-01-30",\n    "b:x:2027-01-30"\n  ]\n]\n'


def test_the_committed_distinct_file_reads():
    from iwpipe import distinct
    assert all(len(pair) == 2 for pair in distinct.load())


def form_listing(key, name, email=""):
    k, event = listing(key, name, near=["flowrestling:other:2027-01-30"], email=email)
    event["registration"] = "https://example.org/form/1"
    return k, event


def test_a_pair_ruled_distinct_survives_a_shared_registration_form(monkeypatch, tmp_path):
    """Two tournaments one club runs on one day, signed up for on one form."""
    a, b = "pywrestling:boys-open:2027-01-30", "pywrestling:girls-open:2027-01-30"
    listings = [form_listing(a, "Boys Open", email="a@example.org"), form_listing(b, "Girls Open")]
    assert plan_of(monkeypatch, tmp_path, listings) == {
        b: f"same-date duplicate of {a} (shared registration form)",
    }
    assert plan_of(monkeypatch, tmp_path, listings, apart=[(a, b)]) == {}


def test_a_ruling_that_names_a_listing_not_collected_is_called_out(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(triage, "warn_stale", lambda: None)
    monkeypatch.setattr(triage.ledger, "get", lambda key, env: None)
    monkeypatch.setattr(triage.distinct, "DISTINCT_PATH", tmp_path / "distinct.json")
    triage.distinct.add(RAM_SLAM, "flowrestling:renamed-since:2027-01-30")
    events = dict([listing(RAM_SLAM, "Pine Richland Ram Slam")])
    triage.print_plan(events, {}, {}, {})
    out = capsys.readouterr().out
    assert "!! distinct.json: flowrestling:renamed-since:2027-01-30 was not collected today" in out


def test_a_damaged_distinct_file_stops_triage(monkeypatch, tmp_path):
    """Read as "no rulings", it would let triage delete what a person ruled to keep."""
    monkeypatch.setattr(triage.distinct, "DISTINCT_PATH", tmp_path / "distinct.json")
    for text in ('[["a", "b"],]', '{"a": "b"}', '[["a", "b", "c"]]', '["ab"]', '[["a", "a"]]'):
        (tmp_path / "distinct.json").write_text(text)
        with pytest.raises(ValueError, match="distinct.json"):
            triage.distinct.load()


@pytest.mark.parametrize("name, flagged", [("Falcon Invite", False), ("Falcon Quad", True), ("Falcon @ Hawk", True)])
def test_nothing_is_dropped_in_favour_of_one_the_name_rules_out(monkeypatch, tmp_path, name, flagged):
    """It is being taken down, so its rival would leave with it."""
    real, inv = "pywrestling:winter-brawl:2027-01-30", "flowrestling:falcon-invite:2027-01-30"
    listings = [
        listing(real, "Winter Brawl", near=[inv]),
        listing(inv, name, near=[real] if flagged else [], email="coach@example.org", status="skip"),
    ]
    assert plan_of(monkeypatch, tmp_path, listings) == {}
    for _, event in listings:
        event["registration"] = "https://example.org/form"
    assert plan_of(monkeypatch, tmp_path, listings) == {}
