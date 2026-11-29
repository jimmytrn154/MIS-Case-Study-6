import json

import pytest

from backend import adapter


@pytest.fixture(autouse=True)
def isolated_audit_db(tmp_path, monkeypatch):
    """Every test gets its own audit database; the cost-cap override is off unless a test turns it on."""
    from backend import audit
    monkeypatch.delenv("CHAT_COST_CAP_OVERRIDE", raising=False)
    audit.configure(tmp_path / "audit.db")
    yield


@pytest.fixture(scope="session")
def catalog():
    return adapter.get_catalog()


@pytest.fixture(scope="session")
def raw_pim():
    return json.loads(adapter.PIM_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def raw_feed():
    return json.loads(adapter.FEED_PATH.read_text(encoding="utf-8"))


def cart(*skus, fulfilment=None):
    c = {"lines": [{"sku_id": s, "qty": 1} for s in skus]}
    if fulfilment:
        c["fulfilment"] = fulfilment
    return c


@pytest.fixture(autouse=True, scope="session")
def synthetic_body_points():
    """Try-on tests use synthetic mannequins, whose exact body points replace the pose detector (the detector is
    tested on its own in test_tryon_regions.py and by the live evaluation on a real photo)."""
    from backend import tryon
    from backend.tryon_regions import SyntheticLocator
    prev = (tryon._LOCATOR, tryon._LOCATOR_ERROR)
    tryon.set_locator(SyntheticLocator(0))
    yield
    tryon._LOCATOR, tryon._LOCATOR_ERROR = prev
