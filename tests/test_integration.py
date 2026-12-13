import os

os.environ["USE_MOCKS"] = "true"
os.environ["LOG_FILE"] = ""

import httpx
import pytest
from fastapi.testclient import TestClient

from app.acl import normalize_destination, normalize_hazard
from app.config import Settings
from app.main import create_app
from mocks.server import STATE, app as mock_app

BASE = "http://mock"


def make_settings(ttl=120.0):
    s = Settings.from_env()
    for up, path in ((s.angkoot, "/angkoot/api"), (s.flood, "/laporan"), (s.dest, "/destinasi"),
                     (s.weather, "/openmeteo/v1"), (s.osrm, "/osrm")):
        up.base_url = BASE + path
    s.cache_ttl_s, s.timeout_s, s.log_file = ttl, 2.0, ""
    return s


@pytest.fixture(autouse=True)
def reset_mock():
    STATE["fail"].clear()
    STATE["rain"] = 0.6
    yield


@pytest.fixture
def client():
    with TestClient(create_app(make_settings(ttl=0), httpx.ASGITransport(app=mock_app))) as c:
        yield c


def test_acl_variants():
    h = normalize_hazard({"id": 1, "jenis": "Banjir Rob", "latitude": "-6.9", "lng": 107.6, "level": 2})
    assert h["jenis"] == "banjir" and h["lon"] == 107.6 and h["tingkat"] == 2
    assert normalize_hazard({"type": "banjir"}) is None
    d = normalize_destination({"nama": "Tempat A", "lat": -6.9, "longitude": 107.6, "deskripsi": "x"})
    assert d["nama"] == "Tempat A" and d["cerita"] == "x"
    assert normalize_destination({"lat": 1, "lon": 2}) is None


def test_health_and_stops(client):
    assert client.get("/api/health").json()["mode"] == "mock"
    assert len(client.get("/api/stops").json()["stops"]) == 8


def test_destinations_normalized(client):
    d = client.get("/api/destinations?near_stop_id=1").json()["destinations"]
    assert {x["id"] for x in d} == {"d1", "d2", "d3"} and d[0]["lon"] == 107.6215


def test_trip_combines_all_sources(client):
    r = client.get("/api/trip?from_stop_id=1&destination_id=d1").json()
    rec = r["recommendation"]
    assert rec["route_code"] in ("ST-DG", "ST-CH") and rec["alight_at"] == "Gedung Sate"
    assert rec["hazards_on_route"] >= 1                      # banjir dekat Jl. Braga untuk ST-DG
    assert set(r["sources"]) >= {"angkoot", "destinasi", "laporan_warga", "cuaca", "osrm"}
    assert all(s["status"] in ("ok", "cache") for s in r["sources"].values())
    assert rec["total_minutes"] == rec["eta_minutes"] + rec["ride_minutes"] + rec["walk_minutes"]


def test_hazards_add_delay_to_eta(client):
    # Museum Geologi: ST-DG melewati Jl. Braga yang dilaporkan banjir (4 menit) + hujan ringan (1 menit)
    rec = client.get("/api/trip?from_stop_id=1&destination_id=d1").json()["recommendation"]
    assert rec["route_code"] == "ST-DG" and rec["extra_delay_minutes"] == 5
    STATE["rain"] = 6.0
    heavy = client.get("/api/trip?from_stop_id=1&destination_id=d1").json()["recommendation"]
    assert heavy["extra_delay_minutes"] == rec["extra_delay_minutes"] + 5 - 1   # hujan 0,6 mm -> 1, hujan 6 mm -> 5


def test_flood_service_down_degrades(client):
    STATE["fail"].add("/laporan")
    r = client.get("/api/trip?from_stop_id=1&destination_id=d1")
    assert r.status_code == 200
    body = r.json()
    assert body["sources"]["laporan_warga"]["status"] == "error" and body["recommendation"]["hazards_on_route"] == 0
    assert any("kondisi jalan" in n for n in body["notes"])


def test_weather_and_osrm_down_degrade(client):
    STATE["fail"].update({"/openmeteo", "/osrm"})
    body = client.get("/api/trip?from_stop_id=1&destination_id=d1").json()
    assert body["sources"]["cuaca"]["status"] == "error" and body["sources"]["osrm"]["status"] == "fallback"
    assert body["recommendation"]["walk_estimated"] is True


def test_destination_service_down_needs_fallback(client):
    STATE["fail"].add("/destinasi")
    assert client.get("/api/trip?from_stop_id=1&destination_id=d1").status_code == 503
    ok = client.get("/api/trip?from_stop_id=1&destination_id=d1&dest_lat=-6.9006&dest_lon=107.6215")
    assert ok.status_code == 200 and any("destinasi" in n for n in ok.json()["notes"])


def test_angkoot_down_clear_message(client):
    STATE["fail"].add("/angkoot")
    r = client.get("/api/trip?from_stop_id=1&destination_id=d1")
    assert r.status_code == 503 and "tidak dapat dihubungi" in r.json()["detail"]


def test_stale_cache_served_when_upstream_dies():
    with TestClient(create_app(make_settings(ttl=0), httpx.ASGITransport(app=mock_app))) as c:
        assert c.get("/api/destinations?near_stop_id=1").json()["source"]["status"] == "ok"
        STATE["fail"].add("/destinasi")
        again = c.get("/api/destinations?near_stop_id=1").json()
        assert again["source"]["status"] == "stale" and len(again["destinations"]) == 3


def test_validation(client):
    assert client.get("/api/trip?from_stop_id=1").status_code == 422
    assert client.get("/api/trip?from_stop_id=99&destination_id=d1").status_code == 404
    assert client.get("/api/trip?from_stop_id=1&destination_id=zzz").status_code == 404


def test_audit_log_and_status(client):
    client.get("/api/trip?from_stop_id=1&destination_id=d1")
    calls = client.get("/api/audit/calls?limit=10").json()["calls"]
    assert calls and {"upstream", "path", "status", "time"} <= set(calls[0])
    status = client.get("/api/upstreams/status").json()
    assert status["mode"] == "mock" and all(v["status"] == "ok" for v in status["upstreams"].values())
    STATE["fail"].add("/laporan")
    status = client.get("/api/upstreams/status").json()
    assert status["upstreams"]["laporan-warga"]["status"] == "error"


def test_service_key_guard():
    s = make_settings()
    s.service_key = "rahasia-uji"
    with TestClient(create_app(s, httpx.ASGITransport(app=mock_app))) as c:
        assert c.get("/api/stops").status_code == 401
        assert c.get("/api/stops", headers={"X-API-Key": "rahasia-uji"}).status_code == 200
        assert c.get("/api/health").status_code == 200
