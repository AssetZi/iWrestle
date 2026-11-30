"""Pairs of listings a person has ruled are different events.

Two tournaments on one day a few kilometres apart look like one event
listed twice, and triage keeps one of them. When they really are two
events ("PJW Area VII Qualifier" at Chartiers Valley and the WPIAL
Southern Sectional at South Fayette), the pair goes here and triage
leaves both alone on every later run.
"""
from __future__ import annotations

import json

from .config import DATA_DIR

DISTINCT_PATH = DATA_DIR / "distinct.json"


def load() -> set[frozenset[str]]:
    if not DISTINCT_PATH.exists():
        return set()
    try:
        pairs = json.loads(DISTINCT_PATH.read_text())
    except json.JSONDecodeError:
        return set()
    return {frozenset(pair) for pair in pairs if len(pair) == 2}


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
