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
])
def test_a_lone_year_that_disagrees_with_the_date_is_corrected(name, date, corrected):
    assert triage.corrected_name(event(name, date)) == corrected


@pytest.mark.parametrize("name, date", [
    ("2026-27 Badger Duals", "2027-01-02"),   # became "2027-27 Badger Duals" on 2026-11-25
    ("HOLD TP9 2026-27", "2027-03-06"),
    ("2026/27 Winter Series", "2027-02-01"),
    ("Winter Series 2026 - 27", "2027-02-01"),
])
def test_a_season_range_is_not_a_wrong_year(name, date):
    assert triage.corrected_name(event(name, date)) is None
