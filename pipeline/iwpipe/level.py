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
# like "@ West Iredell" and "IGHSAU 2A Reg. Duals 1 @" (a host never named)
# along with it. A dual tournament ("Tobin Duals", "PIAA Interscholastic Duals")
# has neither and stays.
DUAL = re.compile(r"@|\bvs\.?\b", re.I)

# A state qualifier names its host after an "@": "IHSA Girls Regional @Canton",
# "IHSAA 1A District 12 @ Riverside", "Occoquan Regionals @ Robinson". Brock
# keeps those (2026-12-21). A school can be a "Regional" or a "District" too
# ("Buena Regional @ Oakcrest", "Laurens District 55 HS @ Greenwood"), so the
# part before the "@" must also say whose qualifier it is: a state
# association, a class ("2A"), boys or girls, or the plural no school uses.
QUALIFIER = re.compile(r"\b(?:regionals?|reg\.|sectionals?|districts?)(?!\w)", re.I)
QUALIFIER_PLURAL = re.compile(r"\b(?:regionals|sectionals|districts)\b", re.I)
ASSOCIATION = re.compile(
    r"\b(?:[A-Z]{1,5}HSAA?|IGHSAU|[A-Z]{1,4}IAA|[A-Z]{1,3}SSAA|AAU|USAW?)\b"   # IHSA, IHSAA, NJSIAA, PIAA
    r"|\b[1-8]A\b|\b(?:boys|girls)\b", re.I
)
# "IGHSAU 2A Reg. Duals 1 @" and "IHSA 1A Team Sectional @Vandalia" are
# rounds of team duals, and stay duals.
SCHOOL = re.compile(r"\b(?:hs|h\.s\.|high|school|ms|jhs|academy|duals?|team)\b", re.I)
VS = re.compile(r"\bvs\.?\b", re.I)


def is_hosted_qualifier(name: str) -> bool:
    """A regional, sectional or district tournament "@" its host."""
    name = name or ""
    if "@" not in name or VS.search(name):
        return False
    title = name.split("@", 1)[0]
    if not QUALIFIER.search(title) or SCHOOL.search(title):
        return False
    return bool(QUALIFIER_PLURAL.search(title) or ASSOCIATION.search(title))

# Brock keeps every invitational out (2026-12-01), read off the name like a
# dual. Organizers shorten it ("Findlay Inv.", "Harney Invit.") and misspell
# it ("Inviational", "Invational", "Incivte"); "Invitation to Wrestle" is not one.
INVITATIONAL = re.compile(r"\b(inv\w*t\w*onals?|invites?|invit|inv|incivte)\b", re.I)


def is_placeholder(name: str) -> bool:
    """A listing that is not an event: cancelled, postponed, a bare "NO"/"TBA",
    or one its organizer has marked for deletion."""
    return bool(PLACEHOLDER.search(name or ""))


def is_dual(name: str) -> bool:
    """One team against another: an "@" or a "vs" anywhere in the name,
    unless it is a qualifying tournament at its host."""
    return bool(DUAL.search(name or "")) and not is_hosted_qualifier(name)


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


# A school meet is often named for nothing but the teams in it: "Gilbert,
# Bondurant-Farrar, Carlisle", "Rolla/Seckman/Nixa JV". Brock keeps those out
# as small meets (2026-12-21). The name must be two or more names joined by
# commas or slashes (three when only "&" or "and" joins them) and hold no
# word an event uses for itself. A wrong hit takes a tournament down, so the
# list is long on purpose: add a word here when a real event is caught.
EVENT_WORD = re.compile(
    r"\b(?:tourn\w*|tourney|champ\w*|classic|open|duals?|memorial|bash|brawl|clash|scramble|jamboree|jambo"
    r"|round\s*robin|rr|festival|fest|league|conference|conf|districts?|regionals?|regions?|sectionals?|sections?"
    r"|divisionals?|division|div|state|nationals?|qualif\w*|trials|series|showdown|shootout|throwdown|takedown"
    r"|slam|rumble|battle|wars?|cup|bowl|challenge|mixer|novice|beginners?|rookies?|youth|kids|elementary|tots?"
    r"|camp|clinic|meet|match(?:es)?|night|games|finals?|preseason|scrimmages?|playoffs?|super|mega|event"
    r"|grapple\w*|wrestl\w*|freestyle|greco|folkstyle|county|counties|city|pools?|brackets?|individuals?|team"
    r"|multi|holiday|christmas|thanksgiving|winter|spring|fall|summer|new\s+years?|turkey|santa|snow\w*"
    r"|royal|kings?|queens?|mat|pin\w*|beast|belt|derby|stampede|round-?up|smash|mania|madness|mayhem|melee"
    r"|duel|blast|bonanza|extravaganza|experience|expo|showcase|kick-?off|opener|warm-?up|tune-?up|ironman"
    r"|gauntlet|crown|trophy|title|rivalry|border|aau|usaw?|tba|tbd|20\d\d|day|all-?stars?|salute)\b",
    re.I,
)
# Said without a space too: "NorthMasonWinterClassic/HawkinsMemorial", "District1, 6-way".
EVENT_STEM = re.compile(r"classic|memorial|tourn|champ|district|regional|sectional|tussle|annual|round|junior|\bjr\b|\d(?:st|nd|rd|th)\b", re.I)
# Not lists: dates ("1/14/27", "26/27"), a lone pair of classes or levels
# ("B/C", "HS / JH", "M/M", "Fr/So", "Var/JV"), "Boys & Girls", and a trailing
# state (", FL").
LEVEL = r"(?:boys|girls|fr|fresh|frosh|freshman|so|soph|sophomore|var|varsity|jv|hs|jh|jhs|ms|elem|high school|middle school)"
NOT_A_LIST = re.compile(
    r"\d+\s*/\s*\d+(?:\s*/\s*\d+)?"
    r"|(?<!/)(?<!/ )\b[A-Z]{1,2}\s*/\s*[A-Z]{1,2}\b(?!\s*/)"
    rf"|(?i:\b{LEVEL}\s*(?:/|&|and)\s*{LEVEL}\b)"
    r"|,\s*[A-Z]{2}\s*$"
)
LIST_SEPARATOR = re.compile(r",|/|\+|&|\band\b", re.I)
# "Hammer & Anvil" and "Lads and Lases" are tournaments. Two names joined
# only by "&" or "and" say too little, so those need a third.
HARD_SEPARATOR = re.compile(r",|/|\+")


def is_school_list(name: str) -> bool:
    """Named for the teams in it and nothing else: "Marion/Benton/Solon"."""
    name = NOT_A_LIST.sub(" ", name or "")
    if EVENT_WORD.search(name) or EVENT_STEM.search(name):
        return False
    schools = [part for part in LIST_SEPARATOR.split(name) if re.search(r"[A-Za-z]{2}", part)]
    if not any(re.search(r"[a-z]", part) for part in schools):
        # "WTC/SPVA/MAC/PAC 27" is four conferences in one tournament. Nothing
        # tells it from "AW/CL/BH", so a list of initials alone stays.
        return False
    return len(schools) >= (2 if HARD_SEPARATOR.search(name) else 3)


def is_small_meet(name: str) -> bool:
    """A tri, a quad, a home dual, a list of schools: a few teams, not a tournament to enter."""
    name = name or ""
    return (bool(SMALL_MEET.search(name)) and not TOURNAMENT.search(name)) or is_school_list(name)


# What the name alone keeps out of the directory, by the note it leaves on the
# event. Collect, recheck, push, the ledger and triage all read this.
NAME_RULES = {"dual meet": is_dual, "invitational": is_invitational, "small meet": is_small_meet}


def off_by_name(name: str) -> bool:
    return any(rule(name) for rule in NAME_RULES.values())
