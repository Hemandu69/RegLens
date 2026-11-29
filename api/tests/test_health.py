from fastapi.testclient import TestClient

from reglens_api.main import DISCLAIMER, app

client = TestClient(app)


def test_health() -> None:
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_meta_includes_disclaimer() -> None:
    res = client.get("/meta")
    assert res.json()["disclaimer"] == DISCLAIMER
