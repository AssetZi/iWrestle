"""Pennsylvania Youth Wrestling (pywrestling.com).

The index page is static HTML whose class names are generated, so blocks are
found by content rather than by selector. Each event has up to three pages:
an info page (`slug-M-D.html`), a sign-up page (`slug-M-D-or.html`), and
sometimes only an organizer's own site. The organizer's flyer PDF lives
inside a JotForm on either page, as a PDF Embedder widget.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import requests
from bs4 import BeautifulSoup, Comment, Doctype, NavigableString

from ..config import FIXTURE_DIR
from ..http import get
from ..schema import blank_event, note

BASE_URL = "https://www.pywrestling.com/"
SOURCE = "pywrestling"

# slug-9-12.html is the info page; slug-9-12-or.html is online registration.
EVENT_HREF = re.compile(r"^(?!https?:)[a-z0-9-]+-\d{1,2}-\d{1,2}(-or)?\.html$")
SIGNUP_HREF = re.compile(r"-or\.html$")

# Division icons: images/<letter>/<division>-160.jpg
DIVISION_ICONS = {
    "youth": "Youth",
    "juniorhigh": "Jr High",
    "highschool": "High School",
    "novice": "Novice",
    "tot": "Novice",
    "elementary": "Youth",
    "college": "Open",
    "open": "Open",
}
# Icons that describe the region or audience, not an age division.
IGNORED_ICONS = re.compile(
    r"(pa|ohio|maryland|newyork|newjersey|westvirginia|virginia|delaware)-\d+|girls-\d+"
)

DATE_LINE = re.compile(
    r"\b(?:sun|mon|tues?|wed(?:nes)?|thur?s?|fri|sat(?:ur)?)[a-z]*,?\s+"
    r"(?:january|february|march|april|may|june|july|august|september|october|"
    r"november|december)\s+\d{1,2}",
    re.IGNORECASE,
)
# "mountain-cat-classic-12-20-or.html" -> "mountain-cat-classic".
EVENT_SLUG = re.compile(r"-\d{1,2}-\d{1,2}(-or)?\.html$")
# "275 Swamp Road Newtown, PA 18940"; the site also writes "PA, 18940".
# Organizers type their own addresses, so three looser shapes count too:
# no ZIP ("545 W Butler St, Mercer, PA"), a ZIP missing a digit
# ("700 Bennett Street Herndon, VA 2017"), and no street number
# ("Greenville Avenue Clarion, PA 16214").
ADDRESS_STRICT = re.compile(r"\d.*\b[A-Z]{2},?\s+\d{5}\b")
ADDRESS_LINE = re.compile(
    ADDRESS_STRICT.pattern
    + r"|^\d.*,\s*[A-Z]{2}(?:\s+\d{4})?$"
    r"|^\D*\b(?:Street|Avenue|Road|Drive|Boulevard|Lane|Pike|Highway)\b.*,\s*[A-Z]{2}\s+\d{5}$",
    re.MULTILINE,
)
# What organizers type for a state: its name, "Pa", or a look-alike letter
# from another alphabet ("PА" with a Cyrillic А).
STATE_NAMES = {
    "pennsylvania": "PA", "new york": "NY", "new jersey": "NJ", "ohio": "OH",
    "maryland": "MD", "delaware": "DE", "virginia": "VA", "west virginia": "WV",
}
STATE_NAME = re.compile(
    r",\s*(" + "|".join(sorted(STATE_NAMES, key=len, reverse=True)) + r")\b(?=,?\s*(?:\d{4,5})?$)",
    re.IGNORECASE,
)
STATE_MIXED_CASE = re.compile(r",\s*([A-Z][a-z])(?=,?\s*(?:\d{4,5})?$)")
LOOKALIKES = str.maketrans("АВЕКМНОРСТХ", "ABEKMHOPCTX")


STATE_COMMA_ZIP = re.compile(r"\b([A-Z]{2}),\s+(\d{5})\b")
# The end of an address whose street number is on an earlier line.
ADDRESS_END = re.compile(r"^\D.*\b[A-Z]{2},?\s+\d{5}$")
PRESENTED_BY = re.compile(r"^presented by\s+", re.IGNORECASE)

# Each block carries one real event graphic at 640 or 1280 wide (2:1). The
# -160 files are division/region icons and the -288 files are buttons.
BANNER_IMG = re.compile(r"images/[a-z0-9]+/[a-z0-9-]+-(640|1280)\.jpe?g$", re.IGNORECASE)

# Emails are hidden behind `function emN(){var c="..."}` where every
# character is shifted up by one.
EMN_SCRIPT = re.compile(r'function\s+em\d+\s*\(\)\s*\{\s*var\s+c\s*=\s*"([^"]+)"')
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+\w")
PHONE = re.compile(r"\(?\b\d{3}\)?[-.\s]?\d{3}[-.\s]\d{4}\b")
DETAIL_TEXT_LIMIT = 3000

REGISTRATION_HOSTS = re.compile(
    r"(trackwrestling|flowrestling|floarena|wrestlereg|register|signup|sign-up)", re.I
)
JOTFORM_HOST = "https://www.jotform.com"

# Filled by collect(): webmaster addresses that must not become contacts.
SITE_EMAILS: set[str] = set()

STREET_SUFFIX = re.compile(
    r"\b(street|st|road|rd|avenue|ave|boulevard|blvd|drive|dr|lane|ln|way|pike|"
    r"highway|hwy|route|rt|circle|cir|court|ct|place|pl|parkway|pkwy|terrace|"
    r"trail|turnpike|square|sq|park|extension)\b\.?",
    re.IGNORECASE,
)

# Names are set in all caps; title() would flatten these to "Usa" / "Mswa".
ACRONYMS = {
    "USA", "PA", "OH", "NY", "NJ", "MD", "WV", "DE", "VA",
    "PJW", "PYW", "MSWA", "SEPA", "NHSCA", "AAU", "YMCA", "JV", "HS",
    "MAC", "NCAA", "II", "III", "IV", "LLC", "TBD", "DV", "BTC", "GTE",
}


# --- Small parsers -----------------------------------------------------------

def _decode_emn(html: str) -> list[str]:
    """Recover the obfuscated addresses a page's emN() functions would open."""
    found = []
    for encoded in EMN_SCRIPT.findall(html):
        decoded = "".join(chr(ord(ch) - 1) for ch in encoded)
        if EMAIL.fullmatch(decoded) and decoded not in found:
            found.append(decoded)
    return found


def _site_emails(html: str) -> set[str]:
    """Addresses that belong to the site itself, printed on every page."""
    found = {m.lower() for m in EMAIL.findall(html)}
    found.update(e.lower() for e in _decode_emn(html))
    return found


def _title_case(text: str) -> str:
    """Title-case an all-caps name while leaving real acronyms alone."""
    words = []
    for word in text.split():
        stripped = word.strip(".,&()").upper()
        words.append(word if stripped in ACRONYMS else word.title())
    return " ".join(words)


def _split_street_city(address_line: str) -> str:
    """"275 Swamp Road Newtown, PA 18940" -> "275 Swamp Road, Newtown, PA 18940"."""
    if not address_line:
        return ""
    head, sep, tail = address_line.rpartition(",")
    if not sep:
        return address_line

    matches = list(STREET_SUFFIX.finditer(head))
    if matches:
        cut = matches[-1].end()
        street, city = head[:cut].strip(), head[cut:].strip(" ,")
    else:
        words = head.split()
        if len(words) < 2:
            return address_line
        street, city = " ".join(words[:-1]), words[-1]

    # "1815 Harrison Avenue NW Canton" splits after "Avenue", leaving the
    # quadrant stranded on the city; it belongs to the street.
    parts = city.split()
    if parts and parts[0].upper().strip(".") in {"N", "S", "E", "W", "NW", "NE", "SW", "SE"}:
        street = f"{street} {parts[0]}"
        city = " ".join(parts[1:])

    if not city:
        return f"{street},{tail}"
    return f"{street}, {city},{tail}"


def _banner_url(block) -> str:
    """The block's event graphic, preferring the larger rendition."""
    candidates = [
        img.get("src", "") for img in block.find_all("img") if BANNER_IMG.search(img.get("src", ""))
    ]
    if not candidates:
        return ""
    candidates.sort(key=lambda src: "-1280." in src, reverse=True)
    return requests.compat.urljoin(BASE_URL, candidates[0])


def _divisions_from_icons(block) -> str:
    found = []
    for img in block.find_all("img"):
        src = img.get("src", "")
        if IGNORED_ICONS.search(src):
            continue
        stem = Path(src).stem.rsplit("-", 1)[0].lower()
        if stem in DIVISION_ICONS:
            found.append(DIVISION_ICONS[stem])
    return ", ".join(dict.fromkeys(found))


def _pages(block) -> dict[str, str | None]:
    """The event's info page, sign-up page and organizer's own site, if any."""
    info = signup = external = None
    for anchor in block.find_all("a", href=True):
        href = anchor["href"]
        if EVENT_HREF.match(href):
            url = requests.compat.urljoin(BASE_URL, href)
            if SIGNUP_HREF.search(href):
                signup = signup or url
            else:
                info = info or url
        elif href.startswith("http") and "pywrestling.com" not in href and "maps" not in href:
            if not REGISTRATION_HOSTS.search(href):
                external = external or href
    return {"info": info, "signup": signup, "external": external}


def pdf_from_jotform(form_html: str) -> str:
    """The flyer PDF a JotForm shows through its PDF Embedder widget.

    The widget's settings sit in a hidden input as URL-encoded JSON with the
    uploaded file's path; the form's HTML never links the PDF directly.
    """
    soup = BeautifulSoup(form_html, "html.parser")
    for field in soup.select("input.form-widget-settings"):
        try:
            settings = json.loads(unquote(field.get("value", "")))
        except (ValueError, TypeError):
            continue
        for item in settings if isinstance(settings, list) else []:
            value = item.get("value") if isinstance(item, dict) else None
            path = str(value.get("path", "")) if isinstance(value, dict) else ""
            if path.lower().endswith(".pdf"):
                return f"{JOTFORM_HOST}{path}?serveInlineWithCache=1"
    return ""


# --- Blocks ------------------------------------------------------------------

def _event_blocks(soup):
    """Every element holding exactly one event.

    The site's class names are generated, and some events link to an outside
    site rather than a page here, so blocks are identified by content: the
    smallest element carrying exactly one date line and one street address.
    """
    candidates = []
    for element in soup.find_all(["div", "td", "section", "article", "li"]):
        text = element.get_text("\n", strip=True)
        if not text or len(DATE_LINE.findall(text)) != 1:
            continue
        lines = _lines(element)
        day = next((DATE_LINE.search(line) for line in lines if DATE_LINE.search(line)), None)
        address = _address_in(lines)
        if not day or not address:
            continue
        depth = sum(1 for _ in element.parents)
        candidates.append((len("\n".join(lines)), depth, element, lines, day.group(0), address))

    # Smallest first, and of two elements with the same text the outer one:
    # it is the one that also holds the banner and the division icons. An
    # element that wraps a block already kept is that event again, and so is
    # one inside it with the same day, address and name. Two
    # events on one day in one gym ("King of the Ring" and "Queen of the
    # Ring") differ by name.
    kept: list[Any] = []
    wrappers: set[int] = set()
    seen: set[tuple[str, str, str]] = set()
    for _, _, element, lines, day, address in sorted(candidates, key=lambda c: c[:2]):
        if id(element) in wrappers:
            continue
        wrappers.update(id(parent) for parent in element.parents)
        key = (day, address, _name_line(lines, None))
        if key in seen:
            continue
        seen.add(key)
        kept.append(element)
    return kept


_WEEKDAY = r"(?:sun|mon|tues?|wed(?:nes)?|thur?s?|fri|sat(?:ur)?)(?:day)?"
# "Sunday", or the "Saturday-Sunday" of a two-day event.
WEEKDAY_ONLY = re.compile(
    rf"^{_WEEKDAY}(?:\s*[-\u2013&]\s*{_WEEKDAY})?,?$", re.IGNORECASE
)
_MONTH = (
    r"(?:january|february|march|april|may|june|july|august|september|october|"
    r"november|december)"
)
_DAY = r"\d{1,2}(?:\s*[-\u2013&]\s*\d{1,2})?\s*,?(?:\s*20\d{2})?"
# The pieces a split date comes in: "December 20" or "January 9-10" with or
# without the year, a month alone with "27, 2027" under it, a year alone.
MONTH_DAY = re.compile(rf"^{_MONTH}\s+{_DAY}$", re.IGNORECASE)
MONTH_ONLY = re.compile(rf"^{_MONTH}$", re.IGNORECASE)
DAY_ONLY = re.compile(rf"^{_DAY}$")
YEAR_TAIL = re.compile(r"^,?\s*20\d{2}$")


def _split_date(lines: list[str], index: int) -> list[str]:
    """The pieces of a split date that starts at lines[index], or nothing."""
    rest = lines[index + 1:index + 4]
    if not WEEKDAY_ONLY.match(lines[index]) or not rest:
        return []
    if MONTH_DAY.match(rest[0]):
        parts = [lines[index], rest[0]]
    elif MONTH_ONLY.match(rest[0]) and len(rest) > 1 and DAY_ONLY.match(rest[1]):
        parts = [lines[index], rest[0], rest[1]]
    else:
        return []
    after = lines[index + len(parts):index + len(parts) + 1]
    if after and YEAR_TAIL.match(after[0]) and not re.search(r"20\d{2}", parts[-1]):
        parts.append(after[0])
    return parts


def _rejoin_date(lines: list[str]) -> list[str]:
    """Put a date the site set in several elements back on one line.

    "Sunday" / "December 20" / ", 2026" becomes "Sunday December 20, 2026".
    A block whose date stays in pieces has no date line and is dropped.
    """
    joined: list[str] = []
    index = 0
    while index < len(lines):
        parts = _split_date(lines, index)
        if parts:
            joined.append(re.sub(r"\s+,", ",", re.sub(r"\s+", " ", " ".join(parts))))
            index += len(parts)
        else:
            joined.append(lines[index])
            index += 1
    return joined


def _rejoin_address(lines: list[str]) -> list[str]:
    """Put a street the site set in several elements back on one line.

    "330 East John" / "Street" / "Bedford, PA 15522" becomes one address
    line. Only the two lines above the city are looked at.
    """
    joined: list[str] = []
    for line in lines:
        # A line that is already a whole address has nothing to take back.
        if ADDRESS_END.match(line) and not ADDRESS_STRICT.search(line):
            for back in (1, 2):
                if len(joined) >= back and joined[-back][:1].isdigit() and not ADDRESS_STRICT.search(joined[-back]):
                    line = " ".join(joined[-back:] + [line])
                    del joined[-back:]
                    break
        joined.append(line)
    return joined


# Tags that sit inside a line of text. Anything else starts a new line.
INLINE_TAGS = frozenset(
    {"a", "span", "strong", "b", "em", "i", "u", "font", "small", "sup", "sub", "mark", "abbr", "img"}
)
MID_LINE_PRESENTED_BY = re.compile(r"(?<=\S)\s+(?=presented by\s)", re.IGNORECASE)


def _tidy_state(line: str) -> str:
    """"..., Saegertown, Pennsylvania, 16433" and "..., Somerset, Pa, 15501" as "ST".

    Only on a line that reads as an address: one that ends in a ZIP, or opens
    with a street number and names a street. "presented by John Smith, Jr"
    is left alone.
    """
    line = line.translate(LOOKALIKES) if re.search(r",\s*\S{2}$", line) else line
    ends_in_zip = re.search(r"\b\d{4,5}$", line)
    numbered_street = re.match(r"\d+\s", line) and STREET_SUFFIX.search(line)
    if not (ends_in_zip or numbered_street):
        return line
    line = STATE_NAME.sub(lambda m: ", " + STATE_NAMES[m.group(1).lower()], line)
    return STATE_MIXED_CASE.sub(lambda m: ", " + m.group(1).upper(), line)


def _shown_lines(element) -> list[str]:
    """The element's text as the lines a reader sees.

    The site sets one line in several spans ("LITTLE " / "GOLDEN TIGER ROUND "
    / "ROBIN", or "presented by Kennett " / "Wrestling"), so text taken span
    by span breaks names, organizers and venues apart. A line ends at a
    <br> or at the edge of a block element, never at a span.
    """
    pieces: list[str] = [""]

    def walk(node) -> None:
        for child in node.children:
            if isinstance(child, NavigableString):
                if not isinstance(child, (Comment, Doctype)):
                    pieces[-1] += str(child)
            elif child.name in ("script", "style", "noscript", "template"):
                continue
            elif child.name == "br":
                pieces.append("")
            elif child.name in INLINE_TAGS:
                walk(child)
            else:
                pieces.append("")
                walk(child)
                pieces.append("")

    walk(element)
    lines: list[str] = []
    for piece in pieces:
        line = re.sub(r"\s+", " ", piece.replace("\xa0", " ")).strip()
        line = re.sub(r"\s+,", ",", line)
        # "TIGERS NOVICE TOURNAMENT presented by Maplewood Wrestling" is two lines.
        lines.extend(part for part in MID_LINE_PRESENTED_BY.split(line) if part)
    return lines


def _lines(element) -> list[str]:
    """An element's lines, with split dates and streets rejoined.

    If joining spans glued the date to its neighbour ("Sunday" and
    "January 17" set with no space between them), the text is taken piece
    by piece instead, as it was before lines were read this way.
    """
    def finish(lines: list[str]) -> list[str]:
        lines = _rejoin_address(_rejoin_date([_tidy_state(line) for line in lines]))
        # "PA, 15522" would reach the app's comma-split AddressParts as two parts.
        return [STATE_COMMA_ZIP.sub(r"\1 \2", line) for line in lines]

    lines = finish(_shown_lines(element))
    if any(DATE_LINE.search(line) for line in lines):
        return lines
    pieces = finish([
        piece.replace("\xa0", " ").strip()
        for piece in element.get_text("\n", strip=True).split("\n")
        if piece.strip()
    ])
    return pieces if any(DATE_LINE.search(piece) for piece in pieces) else lines


def _address_in(lines: list[str]) -> str:
    """The address line: a full one if there is one, else a loosely typed one."""
    for pattern in (ADDRESS_STRICT, ADDRESS_LINE):
        for line in lines:
            if pattern.search(line):
                return line
    return ""


def _plain(line: str) -> bool:
    """A line that could be a name or a venue: not a date, organizer or address."""
    return (
        len(line) > 3
        and not DATE_LINE.search(line)
        and not PRESENTED_BY.match(line)
        and not ADDRESS_LINE.search(line)
    )


def _name_from_link(url: str | None) -> str:
    """"https://club.example/tournament/2027-na-first-year-tournaments-2027" -> a name.

    Only a last path segment of three or more words counts; "register" or
    an id says nothing.
    """
    if not url:
        return ""
    slug = re.sub(r"\.\w{2,5}$", "", unquote(url.split("?")[0].rstrip("/").rsplit("/", 1)[-1]))
    words = [word for word in re.split(r"[-_ ]+", slug) if word and not re.fullmatch(r"20\d\d", word)]
    if len(words) < 3 or not all(re.fullmatch(r"[A-Za-z0-9&']+", word) for word in words):
        return ""
    return " ".join(words).upper()


def _name_line(lines: list[str], own_page: str | None) -> str:
    """The event's name among a block's lines, or "" when the block has none.

    Usually the first line. Some blocks open with the venue and address and
    name the event further down, above "presented by"; a few never name it,
    and then the event page's own file name is the next best thing.
    """
    plain = _plain

    def is_venue(index: int) -> bool:
        return index + 1 < len(lines) and bool(ADDRESS_LINE.search(lines[index + 1]))

    first = next((i for i, line in enumerate(lines) if plain(line)), None)
    if first is None:
        return ""
    if not is_venue(first):
        return lines[first]
    for index, line in enumerate(lines):
        if PRESENTED_BY.match(line) and index and plain(lines[index - 1]) and not is_venue(index - 1):
            return lines[index - 1]
    if own_page:
        slug = EVENT_SLUG.sub("", own_page.rsplit("/", 1)[-1])
        if slug:
            return slug.replace("-", " ").upper()
    return ""


def _parse_block(block) -> dict[str, Any] | None:
    lines = _lines(block)
    if not lines:
        return None

    event = blank_event(SOURCE)
    event["rawText"] = " | ".join(lines)

    pages = _pages(block)
    event["pages"] = pages
    # Never the site root: an event with no page of its own gets no link.
    event["sourceUrl"] = pages["info"] or pages["signup"] or pages["external"] or ""
    if pages["external"]:
        event["organizerWebsite"] = pages["external"]

    date_line = next((line for line in lines if DATE_LINE.search(line)), "")
    event["dateText"] = date_line

    name = _name_line(lines, pages["info"] or pages["signup"]) or _name_from_link(pages["external"])
    # A block that names nothing and links nowhere useful is listed under its
    # venue, which then stays in the address as well.
    named_for_venue = not name
    if named_for_venue:
        name = next((line for line in lines if _plain(line)), "")
    event["name"] = _title_case(name) if name.isupper() else name

    organizer = next(
        (PRESENTED_BY.sub("", line) for line in lines if PRESENTED_BY.match(line)), ""
    )
    event["organizer"] = organizer

    address_line = _address_in(lines)
    venue = ""
    if address_line:
        # The venue sits between the "presented by" line and the address, and
        # the site sometimes breaks it across elements ("Lebanon High" /
        # "School"), so take every line in that gap.
        index = lines.index(address_line)
        start = 0
        for position, line in enumerate(lines[:index]):
            if PRESENTED_BY.match(line):
                start = position + 1
        venue = " ".join(
            line
            for line in lines[start:index]
            if (line != name or named_for_venue) and not DATE_LINE.search(line)
        ).strip()
    # The app's AddressParts splits on commas, so the pushed address has to
    # read "Venue, Street, City, ST ZIP".
    event["address"] = ", ".join(
        part for part in (venue, _split_street_city(address_line)) if part
    )
    event["venue"] = venue

    event["divisionsText"] = _divisions_from_icons(block)
    event["formatText"] = " ".join(
        line
        for line in lines
        if line not in (date_line, name, address_line)
        and not PRESENTED_BY.match(line)
    )

    for link in block.find_all("a", href=True):
        if link["href"].startswith("http") and REGISTRATION_HOSTS.search(link["href"]):
            event["registration"] = link["href"]
            break

    event["bannerUrl"] = _banner_url(block)

    if not event["name"] or not event["dateText"]:
        return None
    return event


# --- Detail pages ------------------------------------------------------------

def _fetch(session, url: str) -> str | None:
    try:
        return get(session, url).text
    except Exception:
        return None


def _enrich_from_detail(session, event, site_emails: set[str] = frozenset()) -> None:
    """Follow the event's own pages for its flyer PDF, registration and contact.

    site_emails are the webmaster addresses that appear on every page; a
    match there is not the organizer and is ignored. Addresses printed in a
    JotForm's own HTML (the form owner) are ignored the same way.
    """
    pages = event.get("pages") or {}
    ignore = {e.lower() for e in site_emails} | {"example@example.com"}
    texts: list[str] = []
    jotforms: dict[str, str] = {}
    pdf_url = ""
    external_registration = ""

    for kind in ("info", "signup"):
        url = pages.get(kind)
        if not url:
            continue
        html = _fetch(session, url)
        if html is None:
            note(event, f"{kind} page unreachable")
            continue
        soup = BeautifulSoup(html, "html.parser")
        texts.append(soup.get_text(" ", strip=True))

        for link in soup.find_all("a", href=True):
            href = link["href"]
            if href.lower().endswith(".pdf") and not pdf_url:
                pdf_url = requests.compat.urljoin(url, href)
            elif href.startswith("http") and REGISTRATION_HOSTS.search(href) and not external_registration:
                external_registration = href
        for tag in soup.find_all(["embed", "iframe"]):
            source = tag.get("src", "")
            if source.lower().endswith(".pdf") and not pdf_url:
                pdf_url = requests.compat.urljoin(url, source)
            elif "jotform.com" in source and kind not in jotforms:
                jotforms[kind] = requests.compat.urljoin(url, source)

        for hidden in _decode_emn(html):
            texts.append(hidden)

    # Registration: an explicit outside link beats the sign-up form, which
    # beats a form embedded on the info page.
    if not event.get("registration"):
        event["registration"] = (
            external_registration or jotforms.get("signup") or jotforms.get("info") or ""
        )

    # The organizer's real flyer usually lives inside the form as a PDF widget.
    flyer = event.setdefault("flyer", {"url": None, "path": None})
    for kind in ("signup", "info"):
        form_url = jotforms.get(kind)
        if pdf_url or not form_url:
            continue
        form_html = _fetch(session, form_url)
        if form_html is None:
            continue
        ignore.update(m.lower() for m in EMAIL.findall(form_html))
        pdf_url = pdf_from_jotform(form_html)
    if pdf_url and not flyer.get("url"):
        flyer["url"] = pdf_url

    text = " ".join(texts)
    event["detailText"] = text[:DETAIL_TEXT_LIMIT]
    event["ignoreEmails"] = sorted(ignore)

    email = next((m for m in EMAIL.findall(text) if m.lower() not in ignore), "")
    if email and not event["contact"].get("email"):
        event["contact"]["email"] = email
    phone = PHONE.search(text)
    if phone and not event["contact"].get("phone"):
        event["contact"]["phone"] = phone.group(0)


# --- Entry point -------------------------------------------------------------

def _unread_pages(soup, events: list[dict[str, Any]]) -> list[str]:
    """Event pages the index links to that no parsed listing claims.

    A listing whose date or address the parser cannot find never becomes a
    block, so it is missing from `unparsed` too. Its link is still on the page.
    """
    read = {
        url.rsplit("/", 1)[-1]
        for event in events
        for url in (event.get("pages") or {}).values()
        if url
    }
    linked = {
        link["href"].lstrip("/")
        for link in soup.find_all("a", href=True)
        if EVENT_HREF.match(link["href"].lstrip("/"))
    }
    return sorted(linked - read)


def collect(
    session: requests.Session,
    *,
    fixture: Path | None = None,
    limit: int | None = None,
    dump_unparsed: bool = False,
) -> list[dict[str, Any]]:
    if fixture:
        html = Path(fixture).read_text()
    else:
        html = get(session, BASE_URL).text

    soup = BeautifulSoup(html, "html.parser")

    events: list[dict[str, Any]] = []
    unparsed: list[str] = []
    printed_once: set[tuple[str, str, str]] = set()

    for block in _event_blocks(soup):
        event = _parse_block(block)
        if event is None:
            unparsed.append(block.get_text(" ", strip=True)[:200])
            continue
        # The site prints a few listings twice. One event, one record.
        printed = (event["name"], event["dateText"], event["address"])
        if printed in printed_once:
            continue
        printed_once.add(printed)
        events.append(event)
        if limit and len(events) >= limit:
            break

    if not fixture:
        site_emails = _site_emails(html)
        SITE_EMAILS.clear()
        SITE_EMAILS.update(site_emails)
        for event in events:
            _enrich_from_detail(session, event, site_emails)

    # Events on the site that will not reach the app: say so in the log.
    if unparsed:
        print(f"{len(unparsed)} pywrestling listings could not be read, skipped")
    unread = _unread_pages(soup, events) if not limit else []
    if unread:
        print(
            f"{len(unread)} pywrestling event pages are linked but were not read: "
            + ", ".join(unread)
        )
    if dump_unparsed and unparsed:
        target = FIXTURE_DIR / "pywrestling-unparsed.txt"
        target.write_text("\n".join(unparsed) + "\n")
        print(f"  {len(unparsed)} blocks failed to parse -> {target}")

    return events
