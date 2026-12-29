from __future__ import annotations

from fastapi.testclient import TestClient

from app import main as app_main


client = TestClient(app_main.app)
AUTH_HEADERS = {"X-API-Key": app_main.active_api_key}


def test_health_endpoint():
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert "lanIp" in data


def test_protected_endpoints_require_api_key():
    assert client.post("/api/upload-intents").status_code == 401
    assert client.get("/api/sessions/inexistente").status_code == 401
    assert client.get("/api/sessions/inexistente", headers=AUTH_HEADERS).status_code == 404


def test_upload_intent_lifecycle():
    resp = client.post("/api/upload-intents", headers=AUTH_HEADERS)
    assert resp.status_code == 200
    data = resp.json()
    token = data["token"]
    assert "<svg" in data["qrSvg"]
    assert "viewBox=" in data["qrSvg"]
    assert 'fill="#fff"' in data["qrSvg"].lower()

    page = client.get(f"/upload/{token}")
    assert page.status_code == 200
    assert "Escanear cédula" in page.text
    assert "Cédula Azul / Digital" in page.text

    del_resp = client.delete(f"/api/upload-intents/{token}", headers=AUTH_HEADERS)
    assert del_resp.status_code == 200
    assert del_resp.json()["cancelled"] is True

    expired_page = client.get(f"/upload/{token}")
    assert expired_page.status_code == 410
