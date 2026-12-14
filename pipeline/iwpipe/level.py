"""Is this a college-level event?

Neither Flo nor Trackwrestling exposes a competition level, so it is
inferred: a university venue plus a name in the open/invitational family
and no youth marker anywhere. iWrestle lists youth wrestling; college
opens become "Open" and are skipped unless INCLUDE_COLLEGE is set.
"""
from __future__ import annotations

import re

COLLEGE_VENUE = re.compile(r"\b(university|college|collegiate|ncaa|naia|njcaa)\b", re.I)
COLLEGE_NAME = re.compile(r"\b(college open|collegiate|ncaa|naia|njcaa|university open)\b", re.I)
OPEN_FAMILY = re.compile(r"\b(open|invitational|invite|duals?|classic|dual meet)\b", re.I)
YOUTH_MARKER = re.compile(
    r"\b(youth|kids?|elementary|k-?\d+|novice|bantam|tots?|pee\s*wee|middle school|"
    # Some grade-level events meet at a college gym ("OAC Grade School
    # State Duals" at Heidelberg University).
    r"grade[- ]?school|grammar school|primary school|\d+(?:st|nd|rd|th)[- ]grade|grades? \d+|"
    r"junior high|jr\.? high|high school|hs|jv|varsity|scholastic|interscholastic|takedown|girls?|"
    # State high school associations (NCHSAA, GHSA), youth associations
    # (CVYWA), and Tournament of Champions qualifiers are youth wrestling
    # even when they meet at a college.
    r"\w*hsaa?|\w*ywa|tocq?)\b|\b\d{1,2}u\b",
    re.I,
)


ADULT_MARKER = re.compile(r"\b(mens?|men's|womens?|women's|adult|masters|veterans?|seniors? open|olympic|world team)\b", re.I)


def classify_level(name: str, venue: str = "", description: str = "") -> str | None:
    """"college" or "adult" for events that are not youth wrestling, else None."""
    name = name or ""
    blob = " ".join(filter(None, [name, venue, description]))
    if YOUTH_MARKER.search(blob):
        return None
    if COLLEGE_NAME.search(name):
        return "college"
    if ADULT_MARKER.search(name):
        return "adult"
    if COLLEGE_VENUE.search(f"{name} {venue}") and OPEN_FAMILY.search(name):
        return "college"
    return None


# Organizers who cannot remove a listing rename it: "Bobcat JV-Delete",
# "Delete Delete Delete", "STP Hold - Please Set Invisible", "RS Dual Test".
PLACEHOLDER = re.compile(
    r"^\s*(cancel+ed|postponed|no|tba|tbd|test|placeholder)\b|\b(cancel+ed|postponed)\b"
    r"|\bdelete\b|\bset invisible\b|\btest\s*$",
    re.I,
)
TBA_ADDRESS = re.compile(r"\btba\b|\btbd\b", re.I)
# A dual meet is one team against another: "Alta @ Bountiful", "Air Force
# vs Army", "Wilson Area Hs vs. Salisbury Twp Hs". Brock keeps them out of the
# directory (2026-10-26), and on 2026-11-02 made the rule the name alone: any
# "@" or any "vs" is a dual, whatever else the name says. That takes listings
# like "@ West Iredell" and "IGHSAU 1A Reg. 1 @" (a host never named) along
# with it. A dual tournament ("Tobin Duals", "PIAA Interscholastic Duals")
# has neither and stays.
DUAL = re.compile(r"@|\bvs\.?\b", re.I)

# Brock keeps every invitational out (2026-12-01), read off the name like a
# dual. Organizers shorten it ("Findlay Inv.", "Harney Invit.") and misspell
# it ("Inviational", "Invational", "Incivte"); "Invitation to Wrestle" is not one.
INVITATIONAL = re.compile(r"\b(inv\w*t\w*onals?|invites?|invit|inv|incivte)\b", re.I)


def is_placeholder(name: str) -> bool:
    """A listing that is not an event: cancelled, postponed, a bare "NO"/"TBA",
    or one its organizer has marked for deletion."""
    return bool(PLACEHOLDER.search(name or ""))


def is_dual(name: str) -> bool:
    """One team against another: an "@" or a "vs" anywhere in the name."""
    return bool(DUAL.search(name or ""))


def is_invitational(name: str) -> bool:
    """Named an invitational or an invite, shortened or misspelled included."""
    return bool(INVITATIONAL.search(name or ""))


def venue_is_tba(address: str) -> bool:
    """The event is real but its venue is still "TBA"; worth a look, not a skip."""
    return bool(TBA_ADDRESS.search(address or ""))


# Brock keeps small school meets out too (2026-12-14): three or four teams on
# a weeknight, named for the count ("Gravette Tri", "Iona Prep Quad",
# "Winner Triangular", "Hickory Quint"), for being at home ("Brewer Home Dual
# 2", "Senior Night"), or for who is coming ("Dual with Mattoon and Urbana").
# "Tri-County", "Quad Cities" and "Sweet Home" are places. A "Super Quad" or "Mega Quad" is
# bigger, and so is a plural: youth clubs run tournaments as "Quads".
SMALL_MEET = re.compile(
    r"\btri(?:angulars?|s)?\b(?![-\s]*(?:states?|count(?:y|ies)|valley|cit(?:y|ies)|rivers|lakes|parish|towns?|village)\b)"
    r"|\btri(?:match|meet|dual)(?:s|es)?\b"
    r"|(?<!super[ -])(?<!mega[ -])\bquad(?:rangulars?)?\b(?![-\s]*(?:states?|count(?:y|ies)|cit(?:y|ies))\b)"
    r"|\bquint\b"
    r"|(?<!sweet )\bhome\s+(?:duals?|meets?|match(?:es)?|quads)\b"
    r"|\bdouble\s+duals?\b|\bduals?\s+(?:with\b|w/)"
    r"|\b(?:senior|sr\.?)\s+night\b",
    re.I,
)
# Any of these says tournament, whatever else the name says.
TOURNAMENT = re.compile(r"\b(tourn\w*|tourney|champion\w*|classic|open)\b", re.I)


def is_small_meet(name: str) -> bool:
    """A tri, a quad, a home dual: a few teams, not a tournament to enter."""
    return bool(SMALL_MEET.search(name or "")) and not TOURNAMENT.search(name)


# What the name alone keeps out of the directory, by the note it leaves on the
# event. Collect, recheck, push, the ledger and triage all read this.
NAME_RULES = {"dual meet": is_dual, "invitational": is_invitational, "small meet": is_small_meet}


def off_by_name(name: str) -> bool:
    return any(rule(name) for rule in NAME_RULES.values())
