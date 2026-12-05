"""The enrich loop: one refused request costs one event, not the run."""
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import anthropic
import pytest

from iwpipe import enrich, schema

from .test_enrich import _small_jpeg, base_event, extraction

BIN = Path(__file__).resolve().parent.parent / "bin"


@pytest.fixture
def cli(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(BIN))
    spec = importlib.util.spec_from_file_location("enrich_cli", BIN / "enrich.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    banner = tmp_path / "banner.jpg"
    banner.write_bytes(_small_jpeg())
    monkeypatch.setattr(module, "ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(module, "make_session", lambda: None)
    monkeypatch.setattr(module.anthropic, "Anthropic", lambda: None)
    monkeypatch.setattr(module.assets, "ensure_banner", lambda session, event: banner)
    monkeypatch.setattr(module.assets, "event_asset_dir", lambda key: tmp_path)
    monkeypatch.setattr(module.assets, "ensure_assets", lambda session, event, force=False: (None, None, []))
    monkeypatch.setattr(enrich, "save_cache", lambda cache: None)
    return module


def rejected():
    response = SimpleNamespace(status_code=400, headers={}, request=None)
    return anthropic.BadRequestError("image exceeds 10 MB maximum", response=response, body=None)


def run(cli, monkeypatch, tmp_path, outcomes):
    """outcomes, one per event: "ok", "rejected", "too large" or "cached"."""
    events = [base_event(sourceKey=f"pywrestling:e{i}:2026-10-17", name=f"Event {i}") for i in range(len(outcomes))]
    image_hash = enrich.banner_hash(_small_jpeg())
    cache = {
        enrich.cache_key(event, image_hash, ""): {"extraction": extraction().model_dump()}
        for event, outcome in zip(events, outcomes) if outcome == "cached"
    }
    monkeypatch.setattr(enrich, "load_cache", lambda: cache)
    by_key = {event["sourceKey"]: outcome for event, outcome in zip(events, outcomes)}

    def fake_extract(client, event, image_bytes, pdf_bytes=None, page_bytes=None):
        if by_key[event["sourceKey"]] == "rejected":
            raise rejected()
        if by_key[event["sourceKey"]] == "too large":
            raise enrich.UnusableBanner(event["sourceKey"])
        return extraction(), None

    monkeypatch.setattr(enrich, "extract_with_retry", fake_extract)
    monkeypatch.setattr(enrich, "usage_totals", lambda usages: {"input": 0, "cached": 0, "output": 0, "dollars": 0.0})
    path = tmp_path / "events.json"
    schema.dump(path, "pywrestling", events)
    monkeypatch.setattr(sys, "argv", ["enrich.py", str(path)])
    code = cli.main()
    return code, schema.load(path)["events"]


def was_rejected(event):
    return "AI: request rejected (400)" in event["review"]["notes"]


def was_enriched(event):
    return any(note.startswith("AI: enriched") for note in event["review"]["notes"])


def test_one_rejected_event_is_skipped_and_the_rest_are_enriched(cli, monkeypatch, tmp_path):
    code, events = run(cli, monkeypatch, tmp_path, ["ok", "rejected", "ok"])
    assert code == 0
    assert [was_rejected(e) for e in events] == [False, True, False]
    assert [was_enriched(e) for e in events] == [True, False, True]


def test_rejections_apart_from_each_other_never_stop_the_run(cli, monkeypatch, tmp_path):
    code, events = run(cli, monkeypatch, tmp_path,
                       ["rejected", "cached", "rejected", "cached", "rejected", "ok"])
    assert code == 0
    assert sum(was_rejected(e) for e in events) == 3
    assert was_enriched(events[-1])


def test_three_rejections_back_to_back_stop_enrichment(cli, monkeypatch, tmp_path):
    code, events = run(cli, monkeypatch, tmp_path, ["rejected", "rejected", "rejected", "ok"])
    assert code == cli.EXIT_UNAVAILABLE
    assert not was_enriched(events[-1])


def test_banner_too_large_to_send_costs_only_that_event(cli, monkeypatch, tmp_path):
    code, events = run(cli, monkeypatch, tmp_path, ["too large", "ok"])
    assert code == 0
    assert "AI: banner too large to send" in events[0]["review"]["notes"]
    assert was_enriched(events[1])
