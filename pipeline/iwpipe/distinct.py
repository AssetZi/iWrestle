"""Pairs of listings a person has ruled are different events.

Two tournaments on one day a few kilometres apart look like one event
listed twice: collect sets the second aside and triage keeps one of
them. When they really are two events ("PJW Area VII Qualifier" at
Chartiers Valley and the WPIAL Southern Sectional at South Fayette), the
pair goes here, and collect, recheck and triage leave both alone on every
later run.
"""
from __future__ import annotations

import json

from .config import DATA_DIR

DISTINCT_PATH = DATA_DIR / "distinct.json"


def load() -> set[frozenset[str]]:
    """The recorded pairs. A file that cannot be read stops the run.

    The file is edited by hand, and reading a damaged one as "no rulings"
    would let triage delete the events a person ruled to keep.
    """
    if not DISTINCT_PATH.exists():
        return set()
    try:
        pairs = json.loads(DISTINCT_PATH.read_text())
    except json.JSONDecodeError as error:
        raise ValueError(f"{DISTINCT_PATH} is not valid JSON ({error}); fix it before the next run") from error
    if not isinstance(pairs, list) or not all(
        isinstance(pair, list) and len(pair) == 2 and pair[0] != pair[1]
        and all(isinstance(key, str) for key in pair)
        for pair in pairs
    ):
        raise ValueError(f"{DISTINCT_PATH} must be a list of [key, key] pairs; fix it before the next run")
    return {frozenset(pair) for pair in pairs}


def add(a: str, b: str) -> bool:
    """Record a pair; False when it was already there."""
    pairs = load()
    if frozenset((a, b)) in pairs:
        return False
    pairs.add(frozenset((a, b)))
    DISTINCT_PATH.write_text(
        json.dumps(sorted(sorted(pair) for pair in pairs), indent=2) + "\n"
    )
    return True
