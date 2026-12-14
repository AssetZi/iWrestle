"""Flo collector tests against a saved page of the schedule API."""
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
import requests

from iwpipe.collectors import flowrestling

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "flowrestling-schedule.json"
ARCHIVED = Path(__file__).resolve().parent.parent / "fixtures" / "flowrestling-event-hub.json"
TODAY = date(2026, 12, 14)


def _row(core, name, place="Erie High School · Erie, PA", start="2026-12-19T15:00:00+0000"):
    return {
        "type": "table:row", "action": {"type": "link", "url": f"/events/{core}-some-slug"},
        "cells": [{"type": "table:cell", "key": "event-details", "data": {
            "type": "text", "text": name, "subText": place,
            "textParts": {"startDateTime": start, "startTimeTbd": False}}}],
    }


def _page(rows, following=None):
    links = [{"type": "link", "url": following}] if following else []
    return {"type": "partial:schedule", "data": [{"items": [{"type": "table", "rows": rows}, *links]}]}


class Response:
    def __init__(self, payload, status=200):
        self._payload, self.status_code = payload, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} error")

    def json(self):
        return self._payload


class Session:
    """Answers each get with the next of `replies`, or calls it with the url."""

    def __init__(self, replies):
        self.replies, self.urls = replies, []

    def get(self, url, headers=None, params=None, timeout=None):
        self.urls.append(url)
        reply = self.replies(url) if callable(self.replies) else self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, Response) else Response(reply)


@pytest.fixture(scope="module")
def events():
    return flowrestling.collect(None, fixture=FIXTURE)


# --- The saved page ---------------------------------------------------------------

def test_reads_the_saved_page(events):
    event = next(e for e in events if e["name"] == "WIAA Santa Slam")
    assert event["date"] == "2026-12-19T18:00:00Z"
    assert event["venue"] == "Juanita High School"
    assert event["address"] == "Juanita High School, Kirkland, WA"
    assert event["region"] == "WA"
    assert event["sourceUrl"] == "https://www.flowrestling.org/nextgen/events/16559482/information"


def test_a_listing_without_a_venue_gets_no_address(events):
    """Its city would geocode to a pin where nothing is happening."""
    event = next(e for e in events if e["name"] == "Redwood River Riot")
    assert not event["address"]
    assert event["region"] == "MN"
    assert "no venue published by FloWrestling" in event["review"]["notes"]


def test_divisions_are_flagged_as_unknown(events):
    for event in events:
        assert any("divisions" in n for n in event["review"]["notes"])


# --- Paging and the window ----------------------------------------------------------

def test_paging_follows_the_link_not_the_row_count():
    path = flowrestling.DAY_PATH.format(day="2026-12-19")
    session = Session([_page([_row(1, "A")], path + "?offset=100"), _page([], path + "?offset=200"), _page([_row(2, "B")])])
    assert [i["name"] for i in flowrestling.fetch_day(session, date(2026, 12, 19))] == ["A", "B"]
    assert session.urls[1:] == [flowrestling.API_HOST + path + "?offset=100", flowrestling.API_HOST + path + "?offset=200"]


def test_a_not_found_layout_is_an_error_not_an_empty_day():
    """The API answers 200 with another layout when it does not know the request."""
    with pytest.raises(RuntimeError, match="API has changed"):
        flowrestling.fetch_day(Session([{"type": "layout:multiple-sections", "sections": []}]), TODAY)


def test_a_day_of_rows_that_cannot_be_read_is_an_error():
    renamed = [{**_row(core, "A"), "type": "table:row-v2"} for core in range(1, 6)]
    with pytest.raises(RuntimeError, match="API has changed"):
        flowrestling.fetch_day(Session([_page(renamed)]), TODAY)
    assert flowrestling.fetch_day(Session([_page(renamed[:1])]), TODAY) == []


def test_a_year_without_an_event_is_an_error():
    with pytest.raises(RuntimeError, match="API has changed"):
        flowrestling.enumerate_all(Session(lambda url: _page([])), TODAY)


def test_empty_days_are_not_read_as_no_match(monkeypatch):
    monkeypatch.setattr(flowrestling, "_load_details", lambda: {})
    matcher = flowrestling.Matcher(Session(lambda url: _page([])))
    matcher.find("A Classic", "2026-12-19", "PA", "")
    with pytest.raises(RuntimeError, match="API has changed"):
        matcher.find("B Classic", "2027-01-09", "PA", "")


def test_a_multi_day_event_is_listed_once():
    session = Session(lambda url: _page([_row(1, "Two Day Open")] if "2026-12-19" in url or "2026-12-20" in url else []))
    assert [i["name"] for i in flowrestling.enumerate_all(session, TODAY)] == ["Two Day Open"]


def test_window_drops_past_and_far_future(monkeypatch):
    now = datetime.now(timezone.utc)

    def item(name, days):
        start = (now + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S+0000")
        return flowrestling._item(_row(abs(days), name, start=start))

    monkeypatch.setattr(flowrestling, "enumerate_all", lambda s: [item("Past", -5), item("Soon", 30), item("Far", 900)])
    monkeypatch.setattr(flowrestling, "_load_details", lambda: {})
    assert [e["name"] for e in flowrestling.collect(None)] == ["Soon"]


def test_a_page_that_times_out_is_tried_again():
    session = Session([requests.ReadTimeout("slow"), Response({}, 503), {"ok": True}])
    assert flowrestling._get(session, "https://x/y") == {"ok": True}


def test_a_page_that_never_answers_still_fails():
    with pytest.raises(requests.ReadTimeout):
        flowrestling._get(Session(lambda url: requests.ReadTimeout("slow")), "https://x/y")


def test_a_404_is_not_tried_again():
    session = Session(lambda url: Response({}, 404))
    with pytest.raises(requests.HTTPError):
        flowrestling._get(session, "https://x/y")
    assert len(session.urls) == 1


# --- The archive ------------------------------------------------------------------

def test_an_archived_event_keeps_its_id_contact_and_place(monkeypatch, tmp_path):
    detail = json.loads(ARCHIVED.read_text())["data"]
    archive = tmp_path / "flo-details.json"
    archive.write_text(json.dumps({"7": {"fetchedAt": "2020-01-01T00:00:00+00:00", "data": {**detail, "id": "2abc"}}}))
    monkeypatch.setattr(flowrestling, "DETAIL_ARCHIVE_PATH", archive)
    monkeypatch.setattr(flowrestling, "enumerate_all", lambda s: [flowrestling._item(_row(7, "Known", place="Monroeville Convention Center · Monroeville, PA")), flowrestling._item(_row(8, "New"))])
    monkeypatch.setattr(flowrestling, "_in_window", lambda item, now: True)
    before = archive.read_text()

    known, new = flowrestling.collect(None)

    assert known["floId"] == "2abc"
    assert known["contact"]["email"] == detail["eventContact"]["email"]
    assert known["location"] == {"latitude": 40.4326759, "longitude": -79.7911664}
    assert not new["contact"].get("email")
    assert new["floId"] > known["floId"], "a new listing must not take a known event's key"
    assert archive.read_text() == before, "the records cannot be fetched again"


def test_the_archive_fills_in_a_place_the_listing_no_longer_has():
    detail = {"location": {"name": "Allen High School", "address": {"city": "Allen", "state": "TX"}}}
    for place in ("Allen, US", "Allen High School · Allen, US"):
        event = flowrestling._to_event(flowrestling._item(_row(1, "Texas Outlaw", place=place)), detail)
        assert (event["address"], event["region"]) == ("Allen High School, Allen, TX", "TX")


@pytest.mark.parametrize("place", ["W.F. Herman Academy · Windsor, ON", "Some Gym · Allen, US", "Budokan · Tokyo, Japan"])
def test_a_venue_without_a_us_state_is_not_geocoded(place):
    event = flowrestling._to_event(flowrestling._item(_row(1, "Winter Classic", place=place)))
    assert not event["address"]
    assert "no US state published by FloWrestling" in event["review"]["notes"]


def test_a_state_without_a_city_is_still_a_state():
    event = flowrestling._to_event(flowrestling._item(_row(1, "Classic", place="Impact Athletic Center · NY")))
    assert event["address"] == "Impact Athletic Center, NY"


def test_an_event_that_moved_drops_its_archived_place():
    detail = json.loads(ARCHIVED.read_text())["data"]
    event = flowrestling._to_event(flowrestling._item(_row(1, "Moved", place="New Gym · Erie, PA")), detail)
    assert event["address"] == "New Gym, Erie, PA"
    assert not event["location"], "the old coordinates are the old gym"
    assert event["contact"]["email"] == detail["eventContact"]["email"]


def test_a_missing_archive_stops_the_run_once_events_are_live(monkeypatch, tmp_path):
    monkeypatch.setattr(flowrestling, "DETAIL_ARCHIVE_PATH", tmp_path / "none.json")
    monkeypatch.setattr(flowrestling.ledger, "upcoming_keys", lambda source, today: {"flowrestling:a:2027-01-01"})
    with pytest.raises(RuntimeError, match="restore it"):
        flowrestling.collect(None)
    monkeypatch.setattr(flowrestling.ledger, "upcoming_keys", lambda source, today: set())
    assert flowrestling._load_details() == {}


def test_a_damaged_archive_stops_the_run(monkeypatch, tmp_path):
    archive = tmp_path / "flo-details.json"
    archive.write_text("{")
    monkeypatch.setattr(flowrestling, "DETAIL_ARCHIVE_PATH", archive)
    with pytest.raises(ValueError):
        flowrestling.collect(None)


# --- Matching a Trackwrestling row ---------------------------------------------------

@pytest.fixture
def no_archive(monkeypatch):
    monkeypatch.setattr(flowrestling, "_load_details", lambda: {})


@pytest.mark.parametrize("hit, placed", [({"confidence": "precise"}, True), ({"confidence": "city"}, False), (None, False)])
def test_flo_only_wins_with_a_real_pin(monkeypatch, no_archive, hit, placed):
    monkeypatch.setattr(flowrestling.geocode, "cached", lambda address: hit)
    assert flowrestling.Matcher(None).is_placed(flowrestling._item(_row(1, "A Classic"))) is placed


def test_an_archived_pin_counts_as_placed(monkeypatch):
    detail = json.loads(ARCHIVED.read_text())["data"]
    monkeypatch.setattr(flowrestling, "_load_details", lambda: {"1": detail})
    item = flowrestling._item(_row(1, "Known", place="Monroeville Convention Center · Monroeville, PA"))
    assert flowrestling.Matcher(None).is_placed(item)


def _find(listed, name, region="PA", address="Gym, 1 Main St, Erie, PA 16501"):
    session = Session(lambda url: _page(listed if "2026-12-19" in url else []))
    return flowrestling.Matcher(session).find(name, "2026-12-19", region, address)


def test_match_needs_the_place_and_the_name(no_archive):
    listed = [_row(1, "Hurst Classic")]
    assert _find(listed, "2026 Hurst Classic")["coreId"] == "1"
    assert _find(listed, "2026 Hurst Classic", region="IA") is None
    assert _find(listed, "Totally Different Event") is None


def test_a_generic_name_only_matches_in_the_same_city(no_archive):
    listed = [_row(1, "Girls Tournament")]
    assert _find(listed, "Osage JV Girls Tournament", address="Gym, Pittsburgh, PA 15106") is None
    assert _find(listed, "Osage JV Girls Tournament") is not None


def test_each_day_is_read_once(no_archive):
    session = Session(lambda url: _page([]))
    matcher = flowrestling.Matcher(session)
    matcher.find("A Classic", "2026-12-19", "PA", "")
    matcher.find("B Classic", "2026-12-19", "PA", "")
    assert len(session.urls) == 3


def test_flo_being_down_is_not_read_as_no_match(no_archive):
    with pytest.raises(requests.HTTPError):
        flowrestling.Matcher(Session(lambda url: Response({}, 404))).find("A Classic", "2026-12-19", "PA", "")


def test_swapped_coordinates_are_put_right_and_garbage_is_dropped():
    from iwpipe.collectors.flowrestling import _coordinates

    assert _coordinates({"latitude": -106.258236, "longitude": 31.793335}) == {
        "latitude": 31.793335, "longitude": -106.258236,
    }
    assert _coordinates({"latitude": 40.1, "longitude": -79.4}) == {"latitude": 40.1, "longitude": -79.4}
    assert _coordinates({"latitude": 500, "longitude": 500}) is None
    assert _coordinates(None) is None
