"""Parser tests against a saved copy of the real page, so they run offline."""
from pathlib import Path

import pytest

from iwpipe.collectors import pywrestling
from iwpipe.collectors.pywrestling import _split_street_city, _title_case

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "pywrestling-index.html"


@pytest.fixture(scope="module")
def events():
    return pywrestling.collect(None, fixture=FIXTURE)


def test_finds_the_whole_calendar(events):
    """The page listed 34 events when the fixture was saved."""
    assert len(events) >= 30


def test_every_event_has_the_basics(events):
    for event in events:
        assert event["name"]
        assert event["dateText"]
        assert event["address"]


def test_address_is_comma_separated_for_addressparts(events):
    """AddressParts in the app splits on commas: venue, street, city, ST ZIP."""
    for event in events:
        assert event["address"].count(",") >= 2, event["address"]


def test_a_known_event_parses_exactly(events):
    match = next(e for e in events if "Takedown In The Den" in e["name"])
    assert match["organizer"] == "Elizabethtown Mat Club"
    assert match["address"] == (
        "Elizabethtown Area School District, 600 East High Street, "
        "Elizabethtown, PA 17022"
    )
    assert match["divisionsText"] == "Youth, Jr High, High School"


def test_events_that_link_offsite_are_still_found(events):
    """Battle in the Burg links to the organizer's own site, not a PYW page."""
    assert any("Battle In The Burg" in e["name"] for e in events)


def test_venue_split_across_elements_is_rejoined(events):
    match = next(e for e in events if "Lebanon Girls" in e["name"])
    assert match["address"].startswith("Lebanon High School,")


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("275 Swamp Road Newtown, PA 18940", "275 Swamp Road, Newtown, PA 18940"),
        ("256 US-6 E Milford, PA 18337", "256 US-6 E, Milford, PA 18337"),
        ("1 University Avenue Mechanicsburg, PA 17055",
         "1 University Avenue, Mechanicsburg, PA 17055"),
    ],
)
def test_street_city_split(raw, expected):
    assert _split_street_city(raw) == expected


def test_acronyms_survive_title_casing():
    assert _title_case("MAT-TOWN USA FALL CLASSIC") == "Mat-Town USA Fall Classic"
    assert _title_case("HAROLD WINSHEL MEMORIAL") == "Harold Winshel Memorial"


def test_nearly_every_event_has_a_banner(events):
    """The banner is the real flyer. Two listings on the saved page have none."""
    with_banner = [e for e in events if e["bannerUrl"]]
    assert len(with_banner) >= 0.9 * len(events)
    assert all(e["bannerUrl"].startswith("https://www.pywrestling.com/images/") for e in with_banner)


def test_banner_prefers_the_large_rendition():
    from bs4 import BeautifulSoup

    from iwpipe.collectors.pywrestling import _banner_url

    html = """<div>
      <img src="images/j/youth-160.jpg"><img src="images/e/26x-640.jpg">
      <img src="images/e/26x-1280.jpg"><img src="images/s/22signuplogo-288.png">
    </div>"""
    assert _banner_url(BeautifulSoup(html, "html.parser")).endswith("26x-1280.jpg")


def test_obfuscated_emails_decode():
    from iwpipe.collectors.pywrestling import _decode_emn

    encoded = "".join(chr(ord(c) + 1) for c in "coach@example.com")
    html = f'<script>function em1(){{var c="{encoded}";var a="mailto:";}}</script>'
    assert _decode_emn(html) == ["coach@example.com"]


def test_detail_page_jotform_becomes_registration():
    from iwpipe.collectors import pywrestling
    from iwpipe.schema import blank_event

    class Response:
        text = '<html><body><iframe src="https://form.jotform.com/262174666443159"></iframe>'
        text += "<p>See you at the tournament.</p></body></html>"

    class Session:
        def get(self, *a, **k):
            return Response()

    event = blank_event("pywrestling")
    event["pages"] = {"info": "https://www.pywrestling.com/x-9-19.html", "signup": None, "external": None}
    pywrestling._enrich_from_detail(_FakeGetSession(Response()), event)
    assert event["registration"] == "https://form.jotform.com/262174666443159"
    assert "See you" in event["detailText"]


class _FakeGetSession:
    """Stands in for requests.Session inside iwpipe.http.get."""

    def __init__(self, response):
        self._response = response
        self.headers = {}

    def get(self, *args, **kwargs):
        response = self._response
        response.status_code = 200
        response.headers = {"Content-Type": "text/html; charset=utf-8"}
        response.encoding = "utf-8"
        response.raise_for_status = lambda: None
        return response


def test_site_wide_webmaster_email_is_not_an_organizer_contact():
    """The site prints its own address on every page; it must not be assigned."""
    from iwpipe.collectors import pywrestling
    from iwpipe.schema import blank_event

    class Response:
        text = "<html><body>Questions? PYWRESTLINGADAM@GMAIL.COM " \
               "<iframe src='https://form.jotform.com/1'></iframe></body></html>"

    event = blank_event("pywrestling")
    event["pages"] = {"info": "https://www.pywrestling.com/x-9-19.html", "signup": None, "external": None}
    site = pywrestling._site_emails("<a>pywrestlingadam@gmail.com</a>")
    pywrestling._enrich_from_detail(_FakeGetSession(Response()), event, site)
    assert event["contact"]["email"] == ""
    assert event["registration"] == "https://form.jotform.com/1"


def test_flyer_pdf_is_found_in_jotform_widget_settings():
    """The PDF Embedder widget keeps its file path as URL-encoded JSON."""
    from urllib.parse import quote

    from iwpipe.collectors.pywrestling import pdf_from_jotform

    settings = quote(
        '[{"name":"link","value":{"name":"26sepa.pdf","type":"application/pdf",'
        '"path":"/uploads/pywrestlingadam/form_files/26sepa-abc.pdf","url":"www.jotform.com"}},'
        '{"name":"attach","value":true}]'
    )
    html = f'<input class="form-hidden form-widget-settings" type="hidden" value="{settings}">'
    assert pdf_from_jotform(html) == (
        "https://www.jotform.com/uploads/pywrestlingadam/form_files/26sepa-abc.pdf?serveInlineWithCache=1"
    )
    assert pdf_from_jotform("<form></form>") == ""


def test_sign_up_pages_are_followed_and_never_the_root(events):
    """`slug-M-D-or.html` is the sign-up page; an event with only that page
    still gets a real link, and no event ever links to the site root."""
    falcon = next(e for e in events if "Falcon Frenzy" in e["name"])
    assert falcon["sourceUrl"].endswith("-9-26-or.html")
    assert falcon["pages"]["signup"] and not falcon["pages"]["info"]
    assert all(e["sourceUrl"].rstrip("/") != "https://www.pywrestling.com" for e in events)


def test_offsite_events_link_to_the_organizer(events):
    burg = next(e for e in events if "Battle In The Burg" in e["name"])
    assert "breakthechainswrestling.com" in burg["sourceUrl"]
    assert burg["organizerWebsite"] == burg["sourceUrl"]


def test_pages_precedence():
    from bs4 import BeautifulSoup

    from iwpipe.collectors.pywrestling import _pages

    html = """<div>
      <a href="x-9-26-or.html">sign up</a>
      <a href="https://club.org/event">CLUB EVENT</a>
      <a href="x-9-26.html">info</a>
      <a href="https://www.trackwrestling.com/reg">Register</a>
    </div>"""
    pages = _pages(BeautifulSoup(html, "html.parser"))
    assert pages["info"].endswith("x-9-26.html")
    assert pages["signup"].endswith("x-9-26-or.html")
    assert pages["external"] == "https://club.org/event"


def test_form_owner_emails_are_ignored():
    """A JotForm page prints its owner's address; that is not the organizer."""
    from urllib.parse import quote

    from iwpipe.collectors import pywrestling
    from iwpipe.schema import blank_event

    settings = quote('[{"name":"link","value":{"path":"/uploads/o/form_files/f.pdf"}}]')
    pages = {
        "https://www.pywrestling.com/x-9-26-or.html":
            '<iframe src="https://pci.jotform.com/form/1"></iframe>',
        "https://pci.jotform.com/form/1":
            f'<input class="form-widget-settings" value="{settings}"> owner@yahoo.com',
    }

    class Response:
        def __init__(self, text):
            self.text = text
            self.status_code = 200
            self.headers = {"Content-Type": "text/html; charset=utf-8"}
            self.encoding = "utf-8"
        def raise_for_status(self):
            pass

    class Session:
        headers = {}
        def get(self, url, **kw):
            return Response(pages[url])

    event = blank_event("pywrestling")
    event["pages"] = {"info": None, "signup": "https://www.pywrestling.com/x-9-26-or.html", "external": None}
    pywrestling._enrich_from_detail(Session(), event)
    assert event["registration"] == "https://pci.jotform.com/form/1"
    assert event["flyer"]["url"].endswith("/uploads/o/form_files/f.pdf?serveInlineWithCache=1")
    assert "owner@yahoo.com" in event["ignoreEmails"]
    assert event["contact"]["email"] == ""


# The site sets some dates in three elements ("Sunday" / "December 20" / ", 2026").
SPLIT_DATE_BLOCK = """
<div><div class="event">
  <a href="mountain-cat-classic-12-20-or.html"><strong>THE CAT CLASSIC</strong></a>
  <div>presented by Mountain Cat <span>Wrestling</span></div>
  <div>University of Pittsburgh at Johnstown <span>Sports Center</span></div>
  <div>450 Schoolhouse Road Johnstown, PA 15904</div>
  <div>3rd Annual Pat Pecora Memorial Tournament</div>
  <div><span>Sunday </span><span>December 20</span><span>, 2026</span></div>
</div></div>
"""


def test_a_date_split_across_elements_is_still_an_event(tmp_path, capsys):
    """The Cat Classic and 89 others were dropped without a word on 2026-11-30."""
    page = tmp_path / "index.html"
    page.write_text(SPLIT_DATE_BLOCK)
    events = pywrestling.collect(None, fixture=page)
    assert [e["name"] for e in events] == ["The Cat Classic"]
    assert events[0]["dateText"] == "Sunday December 20, 2026"
    assert events[0]["address"].endswith("450 Schoolhouse Road, Johnstown, PA 15904")
    assert "could not be read" not in capsys.readouterr().out


def test_a_listing_that_cannot_be_read_is_reported(tmp_path, capsys):
    page = tmp_path / "index.html"
    page.write_text(SPLIT_DATE_BLOCK.replace("<strong>THE CAT CLASSIC</strong>", "").replace(
        "3rd Annual Pat Pecora Memorial Tournament", "").replace(
        "University of Pittsburgh at Johnstown <span>Sports Center</span>", "").replace(
        "presented by Mountain Cat <span>Wrestling</span>", ""))
    assert pywrestling.collect(None, fixture=page) == []
    assert "1 pywrestling listings could not be read" in capsys.readouterr().out


def test_a_two_day_date_split_across_elements_is_rejoined():
    lines = ["TOMMY DELL MEMORIAL", "Saturday-Sunday", "January 9-10", ", 2027"]
    assert pywrestling._rejoin_date(lines) == [
        "TOMMY DELL MEMORIAL", "Saturday-Sunday January 9-10, 2027",
    ]
    assert pywrestling.DATE_LINE.search("Saturday-Sunday January 9-10, 2027")


def test_a_date_already_on_one_line_is_left_alone():
    lines = ["BEARCAT BRAWL", "Sunday December 6, 2026", "Sunday best", "December pricing"]
    assert pywrestling._rejoin_date(lines) == lines
    # A town or a ZIP is not a weekday or a year.
    for lines in (
        ["Sunbury", "March Madness Duals"], ["Sunday", "best dressed"],
        ["Sunday", "March Madness Duals"], ["Sunbury", "March 6"],
        ["Saturday", "May 1", "2", "0th Annual Novice"][2:],
    ):
        assert pywrestling._rejoin_date(lines) == lines
    assert pywrestling._rejoin_date(["Sunday", "December 20", ", 2026", "15904"]) == [
        "Sunday December 20, 2026", "15904",
    ]


@pytest.mark.parametrize("lines, address", [
    (["330 East John", "Street", "Bedford, PA 15522"], "330 East John Street Bedford, PA 15522"),
    (["301 Napoleon", "Street Johnstown, PA 15901"], "301 Napoleon Street Johnstown, PA 15901"),
])
def test_a_street_split_across_elements_is_rejoined(lines, address):
    assert pywrestling._rejoin_address(["Bedford Mat Club"] + lines) == ["Bedford Mat Club", address]


def test_a_month_on_its_own_line_is_rejoined_with_its_day():
    lines = ["RALLY IN THE VALLEY", "Saturday", "February", "27, 2027", "Split Start"]
    assert pywrestling._rejoin_date(lines) == [
        "RALLY IN THE VALLEY", "Saturday February 27, 2027", "Split Start",
    ]
    # A month with no day under it is a word, not a date.
    lines = ["Saturday", "March", "Madness Duals"]
    assert pywrestling._rejoin_date(lines) == lines


def test_a_day_number_after_the_date_is_not_part_of_it():
    """The site splits "20th Annual" as "2" / "0th Annual"."""
    lines = ["Saturday", "May 1", ", 2027", "2", "0th Annual Novice"]
    assert pywrestling._rejoin_date(lines) == ["Saturday May 1, 2027", "2", "0th Annual Novice"]


def test_a_name_that_starts_with_a_number_is_not_taken_for_a_street():
    lines = [
        "1ST YEAR SHOWDOWN", "presented by Bedford Mat Club",
        "Bedford High School, 330 East John Street Bedford, PA 15522",
    ]
    assert pywrestling._rejoin_address(lines) == lines


def test_an_address_on_one_line_is_left_alone():
    lines = ["Hopewell Senior High School", "1215 Longvue Avenue Aliquippa, PA, 15001", "Sunday"]
    assert pywrestling._rejoin_address(lines) == lines
    # A complete address above the city line is someone else's.
    lines = ["1 Main Street Erie, PA 16501", "Second Gym, Erie, PA 16501"]
    assert pywrestling._rejoin_address(lines) == lines


SPLIT_STREET_BLOCK = """
<div><div class="event">
  <a href="bedford-joel-easter-memorial-novice-tournament-12-20-or.html">JOEL EASTER NOVICE TOURNAMENT</a>
  <div>presented by Bedford Mat Club</div>
  <div>Bedford High School</div>
  <div><span>330 East John </span><span>Street </span><span>Bedford, PA, 15522</span></div>
  <div>Sunday December 20, 2026</div>
</div>
<div class="event"><a href="rhino-open-12-6.html">RHINO OPEN</a>
  <div>Herndon High School, Herndon</div><div>Sunday December 6, 2026</div></div>
</div>
"""


def test_a_split_street_and_a_comma_before_the_zip_are_still_an_event(tmp_path, capsys):
    page = tmp_path / "index.html"
    page.write_text(SPLIT_STREET_BLOCK)
    events = pywrestling.collect(None, fixture=page)
    assert [e["name"] for e in events] == ["Joel Easter Novice Tournament"]
    assert events[0]["address"] == "Bedford High School, 330 East John Street, Bedford, PA 15522"


def test_an_event_page_no_listing_claims_is_named_and_reaches_the_summary(tmp_path, capsys):
    """A listing with no address the parser can find must not vanish quietly."""
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bin"))
    import summary

    page = tmp_path / "index.html"
    page.write_text(SPLIT_STREET_BLOCK)
    pywrestling.collect(None, fixture=page)
    out = capsys.readouterr().out.strip()
    assert out == "1 pywrestling event pages are linked but were not read: rhino-open-12-6.html"
    assert summary.summarize("== pywrestling\n" + out + "\n")[1] == [f"pywrestling: {out}"]
    unread = "3 pywrestling listings could not be read, skipped"
    assert summary.summarize("== pywrestling\n" + unread + "\n")[1] == [f"pywrestling: {unread}"]


# --- The site's markup, as saved on 2026-11-30 ---------------------------------
# One line of text is several spans; a <br> or a new paragraph ends a line.

def block(*paragraphs, href="some-event-1-17-or.html"):
    body = "".join(f'<p><a href="{href}">{p}</a></p>' for p in paragraphs)
    return f"<div><div>{body}</div></div>"


def collected(tmp_path, html):
    page = tmp_path / "index.html"
    page.write_text(html)
    return pywrestling.collect(None, fixture=page)


KENNETT = block(
    "<span>BLUE DEMON ROUND ROBIN<br/></span><span>presented by Kennett </span><span>Wrestling</span>",
    "Kennett High School",
    "100 East South Street Kennett Square, PA 19348",
    "<span>Sunday </span><span>January 17</span><span>, 2027</span>",
)


def test_an_organizer_set_in_two_spans_does_not_spill_into_the_venue(tmp_path):
    """It was "Wrestling Kennett High School" on a third of the listings."""
    (event,) = collected(tmp_path, KENNETT)
    assert event["name"] == "Blue Demon Round Robin"
    assert event["organizer"] == "Kennett Wrestling"
    assert event["venue"] == "Kennett High School"
    assert event["address"].startswith("Kennett High School, 100 East South Street")
    assert event["dateText"] == "Sunday January 17, 2027"


def test_a_name_set_in_several_spans_is_one_name(tmp_path):
    """It was "Little"."""
    (event,) = collected(tmp_path, block(
        "<span>LITTLE </span><span>GOLDEN TIGER ROUND </span><span>ROBIN</span>",
        "<span>presented by Hollidaysburg Little </span><span>Golden</span><span> Tigers </span><span>Wrestling</span>",
        "Hollidaysburg Senior High School",
        "1510 North Montgomery Street Hollidaysburg, PA 16648",
        "Sunday December 20, 2026",
    ))
    assert event["name"] == "Little Golden Tiger Round Robin"
    assert event["organizer"] == "Hollidaysburg Little Golden Tigers Wrestling"
    assert event["venue"] == "Hollidaysburg Senior High School"


def test_presented_by_on_the_name_line_starts_a_new_line(tmp_path):
    (event,) = collected(tmp_path, block(
        "MAPLEWOOD TIGERS NOVICE TOURNAMENT presented by Maplewood Wrestling",
        "Maplewood High School", "30333 Guys Mills Road Guys Mills, PA 16327",
        "Saturday January 16, 2027",
    ))
    assert event["name"] == "Maplewood Tigers Novice Tournament"
    assert event["organizer"] == "Maplewood Wrestling"


def test_a_block_that_opens_with_the_venue_takes_its_name_from_above_presented_by(tmp_path):
    """It was "Vineland High School"."""
    (event,) = collected(tmp_path, block(
        "Vineland High School", "2880 E Chestnut Ave, Vineland, NJ 08361",
        "VINELAND WRESTLING HOLIDAY TOURNAMENT",
        "<span>presented by Vineland </span><span>Wrestling</span>",
        "Sunday December 20, 2026",
    ))
    assert event["name"] == "Vineland Wrestling Holiday Tournament"
    assert event["venue"] == "Vineland High School"


def test_a_block_with_no_name_is_named_after_its_page(tmp_path):
    """It was "Northwestern School – Dr. Lyn K Corder Gym"."""
    (event,) = collected(tmp_path, block(
        "Northwestern School – Dr. Lyn K Corder Gym", "100 Harthan Way Albion, PA 16401",
        "Novice Wrestling Tournament - 1st & 2nd Year Wrestlers Only",
        "Sunday January 10, 2027",
        href="northwestern-novice-1-10-or.html",
    ))
    assert event["name"] == "Northwestern Novice"
    assert event["venue"] == "Northwestern School – Dr. Lyn K Corder Gym"


@pytest.mark.parametrize("typed, address", [
    ("545 W Butler St, Mercer, PA", "Mercer Area Jr. High School, 545 W Butler St, Mercer, PA"),
    ("18079 Mook Rd, Saegertown, Pennsylvania, 16433",
     "Mercer Area Jr. High School, 18079 Mook Rd, Saegertown, PA 16433"),
    ("645 S. Columbia Ave, Somerset, Pa, 15501",
     "Mercer Area Jr. High School, 645 S. Columbia Ave, Somerset, PA 15501"),
    ("700 Bennett Street Herndon, VA 2017",
     "Mercer Area Jr. High School, 700 Bennett Street, Herndon, VA 2017"),
    ("3580 W 38th Street, Erie, P\u0410", "Mercer Area Jr. High School, 3580 W 38th Street, Erie, PA"),
    ("Greenville Avenue Clarion, PA 16214",
     "Mercer Area Jr. High School, Greenville Avenue, Clarion, PA 16214"),
])
def test_an_address_typed_loosely_is_still_an_address(tmp_path, typed, address):
    """Seven listings were dropped on 2026-11-30 for the way their address was typed."""
    (event,) = collected(tmp_path, block(
        "MERCER KJK CLASSIC", "presented by Mercer Wrestling", "Mercer Area Jr. High School",
        typed, "Saturday December 26, 2026",
    ))
    assert event["name"] == "Mercer Kjk Classic"
    assert event["address"] == address


def test_a_line_of_prizes_is_not_an_address(tmp_path):
    lines = ["1st Place wins Ring, 2nd-4th Places win Medals", "A PYW Top 100 Tournament", "Erie, PA"]
    assert not any(pywrestling.ADDRESS_LINE.search(line) for line in lines)


def south_fayette(name, href):
    return block(
        name, "presented by South Fayette Takedown Club", "South Fayette High School",
        "3640 Old Oakdale Road McDonald, PA 15057", "Sunday January 24, 2027", href=href,
    )


def test_two_events_on_one_day_in_one_gym_are_both_read(tmp_path):
    """Queen of the Ring lost to King of the Ring; only one of them reached the app."""
    html = "<div>" + south_fayette("KING OF THE RING ODD AGE TOURNAMENT", "king-1-24-or.html") \
        + south_fayette("QUEEN OF THE RING GIRLS TOURNAMENT", "queen-1-24-or.html") + "</div>"
    assert sorted(e["name"] for e in collected(tmp_path, html)) == [
        "King Of The Ring Odd Age Tournament", "Queen Of The Ring Girls Tournament",
    ]


def test_two_events_with_no_page_of_their_own_are_told_apart_by_name(tmp_path):
    html = "<div>" + south_fayette("FIRST YEAR FINALE", "https://example.org/a") \
        + south_fayette("SUPER NOVICE SLAM", "https://example.org/a") + "</div>"
    assert sorted(e["name"] for e in collected(tmp_path, html)) == ["First Year Finale", "Super Novice Slam"]


def test_a_listing_the_site_prints_twice_is_one_event(tmp_path):
    once = south_fayette("COMMODORE PERRY NOVICE TOURNAMENT", "perry-12-27-or.html")
    twice = once.replace("<div><div>", '<div><div><p><a href="perry-12-27-or.html"> </a></p>', 1)
    events = collected(tmp_path, "<div>" + once + "<section>" + twice + "</section></div>")
    assert [e["name"] for e in events] == ["Commodore Perry Novice Tournament"]


def test_a_date_glued_by_its_spans_does_not_stop_the_collect(tmp_path):
    """"Sunday" and "January 17" set with no space between them."""
    (event,) = collected(tmp_path, block(
        "BLUE DEMON ROUND ROBIN", "presented by Kennett Wrestling", "Kennett High School",
        "100 East South Street Kennett Square, PA 19348",
        "<span>Sunday</span><span>January 17</span><span>, 2027</span>",
    ))
    assert event["name"] == "Blue Demon Round Robin"
    assert event["dateText"] == "Sunday January 17, 2027"


def test_two_events_that_carry_the_same_link_are_both_read(tmp_path):
    """The site pastes one event's link onto another: Bradford Top Dog links to Bullet Mat Club."""
    bullet = block("BATTLE FOR THE BULLET NOVICE", "presented by Bullet Mat Club",
                   "Brandywine Heights High School", "103 Old Topton Road Mertztown, PA 19539",
                   "Saturday February 6, 2027", href="bullet-2-6-or.html")
    bradford = block("BRADFORD TOP DOG TOURNAMENT", "presented by Bradford Wrestling",
                     "Bradford Area High School", "81 Interstate Parkway Bradford, PA 16701",
                     "Saturday February 6, 2027", href="bullet-2-6-or.html")
    assert sorted(e["name"] for e in collected(tmp_path, "<div>" + bullet + bradford + "</div>")) == [
        "Battle For The Bullet Novice", "Bradford Top Dog Tournament",
    ]


def test_a_full_address_wins_over_a_line_that_only_looks_like_one(tmp_path):
    (event,) = collected(tmp_path, block(
        "MERCER KJK CLASSIC", "presented by Mercer Wrestling", "3 Divisions: Youth, Novice, JH",
        "Mercer Area Jr. High School", "545 W Butler St, Mercer, PA 16137", "Saturday December 26, 2026",
    ))
    assert event["address"].endswith("545 W Butler St, Mercer, PA 16137")


@pytest.mark.parametrize("line", [
    "presented by John Smith, Jr", "1st & 2nd graders from Pennsylvania, Ohio", "Youth, Novice, Pa",
])
def test_only_an_address_has_its_state_tidied(line):
    assert pywrestling._tidy_state(line) == line


def test_a_block_that_names_nothing_takes_its_name_from_the_organizers_link(tmp_path):
    """North Allegheny's block is a venue, an address and a link to the club's page."""
    href = "https://nayoungguns.com/tournament/2027-na-first-year-and-supernovice-tournaments-2027"
    (event,) = collected(tmp_path, block(
        "<span>North Allegheny </span><span>Intermediate</span><span> </span><span>High School</span>",
        "350 Cumberland Road Pittsburgh, PA 15237",
        "1st Year Novice Division is for Wrestlers in their 1st Season of Wrestling",
        "Sunday January 17, 2027", href=href,
    ))
    assert event["name"] == "Na First Year And Supernovice Tournaments"
    assert event["venue"] == "North Allegheny Intermediate High School"


def test_a_block_with_no_name_and_no_telling_link_is_listed_under_its_venue(tmp_path):
    (event,) = collected(tmp_path, block(
        "Mercer Area Jr. High School", "545 W Butler St, Mercer, PA 16137",
        "Saturday December 26, 2026", href="https://example.org/register",
    ))
    assert event["name"] == "Mercer Area Jr. High School"
    assert event["address"] == "Mercer Area Jr. High School, 545 W Butler St, Mercer, PA 16137"


def test_an_inline_image_does_not_end_a_line(tmp_path):
    (event,) = collected(tmp_path, block(
        'BIG <img src="star.png"> EVENT', "presented by Mercer Wrestling", "Mercer Area Jr. High School",
        "545 W Butler St, Mercer, PA 16137", "Saturday December 26, 2026",
    ))
    assert event["name"] == "Big Event"
