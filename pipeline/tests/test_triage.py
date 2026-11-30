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

def listing(key, name, *, near=(), email="", status="approved"):
    notes = [f"same day a few km from {other}, check for duplicate" for other in near]
    contact = {"email": email} if email else {}
    return key, {
        "name": name, "date": key.rsplit(":", 1)[-1], "source": key.split(":")[0],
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


def test_a_listing_is_not_dropped_for_a_rival_that_is_dropped_too(monkeypatch, tmp_path):
    """Both copies of the Salute To Service Showdown went, and the event with them."""
    plan = plan_of(monkeypatch, tmp_path, salute_listings())
    assert SALUTE_FLO in plan            # still (wrongly) paired with the Ram Slam
    assert SALUTE_PYW not in plan        # so its other copy has to stay
    assert RAM_SLAM not in plan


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
    pairs = distinct.load()
    assert frozenset((SALUTE_FLO, RAM_SLAM)) in pairs
    assert all(len(pair) == 2 for pair in pairs)


def test_one_event_on_three_sites_keeps_one_copy(monkeypatch, tmp_path):
    """Track loses to pywrestling, which loses to Flo: all three are the Winter Brawl."""
    track, pyw, flo = (
        "trackwrestling:winter-brawl:2027-01-23", "pywrestling:winter-brawl:2027-01-23",
        "flowrestling:13th-annual-winter-brawl:2027-01-23",
    )
    plan = plan_of(monkeypatch, tmp_path, [
        listing(track, "Winter Brawl", near=[pyw]),
        listing(pyw, "Winter Brawl", near=[flo], email="a@example.org"),
        listing(flo, "13th Annual Winter Brawl", email="b@example.org", status="approved"),
    ])
    assert set(plan) == {track, pyw} or set(plan) == {track, flo}
    survivor = ({track, pyw, flo} - set(plan)).pop()
    assert plan[track] == f"same-date duplicate of {survivor}"


def test_a_damaged_distinct_file_stops_triage(monkeypatch, tmp_path):
    """Read as "no rulings", it would let triage delete what a person ruled to keep."""
    monkeypatch.setattr(triage.distinct, "DISTINCT_PATH", tmp_path / "distinct.json")
    for text in ('[["a", "b"],]', '{"a": "b"}', '[["a", "b", "c"]]', '["ab"]'):
        (tmp_path / "distinct.json").write_text(text)
        with pytest.raises(ValueError, match="distinct.json"):
            triage.distinct.load()
