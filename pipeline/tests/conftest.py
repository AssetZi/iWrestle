import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest


@pytest.fixture(autouse=True)
def _no_network_pauses(monkeypatch):
    """The Flo collector pauses between live requests; tests never make any."""
    from iwpipe.collectors import flowrestling

    monkeypatch.setattr(flowrestling, "PAUSE_SECONDS", 0)
    monkeypatch.setattr(flowrestling, "RETRY_WAITS", (0, 0))
