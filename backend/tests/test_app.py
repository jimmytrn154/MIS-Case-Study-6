from fastapi.testclient import TestClient

from backend.app import app


def test_health():
    with TestClient(app) as client:
        r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["catalog"] == {"products": 15, "purchasable": 14, "invariants": "passed"}
    assert "simulated" in body["disclaimer"]
    assert "sk-" not in r.text   # never echo a key
