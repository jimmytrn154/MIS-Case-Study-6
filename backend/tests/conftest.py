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
