"""Server mock untuk uji tanpa kelompok lain: meniru kontrak Angkoot, Laporan Warga, Destinasi, Open-Meteo, OSRM.
Jalankan: uvicorn mocks.server:app --port 9000
Ganti dengan URL dan API key asli lewat .env saat kelompok lain sudah siap."""
import math
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

app = FastAPI(title="Mock layanan eksternal Angkoot Plus")
STATE = {"fail": set(), "rain": 0.6}   # fail: awalan jalur yang dibuat gagal (untuk uji ketahanan)

STOPS = {
    1: ("Stasiun Bandung", -6.9147, 107.6020), 2: ("Alun-Alun Bandung", -6.9218, 107.6071),
    3: ("Jl. Braga", -6.9175, 107.6091), 4: ("Gedung Sate", -6.9025, 107.6186),
    5: ("Simpang Dago", -6.8930, 107.6130), 6: ("Terminal Dago", -6.8850, 107.6150),
    7: ("Pasar Baru", -6.9190, 107.6040), 8: ("Jl. Cihampelas", -6.8960, 107.6050),
}
ROUTES = {
    1: ("ST-DG", "Stasiun - Dago", 10, [(1, 0), (2, 5), (3, 4), (4, 6), (5, 5), (6, 6)]),
    2: ("ST-CH", "Stasiun - Cihampelas - Gedung Sate", 15, [(1, 0), (7, 4), (8, 8), (4, 7)]),
}
DESTINATIONS = [
    {"id": "d1", "nama": "Museum Geologi", "lat": -6.9006, "lng": 107.6215,
     "cerita": "Museum tentang sejarah bumi dan kekayaan geologi Nusantara (data uji)."},
    {"id": "d2", "nama": "Museum Konferensi Asia Afrika", "lat": -6.9211, "lng": 107.6094,
     "cerita": "Gedung bersejarah tempat Konferensi Asia Afrika 1955 (data uji)."},
    {"id": "d3", "nama": "Taman Hutan Raya Ir. H. Djuanda", "lat": -6.8570, "lng": 107.6330,
     "cerita": "Hutan raya di kawasan Dago Pakar (data uji)."},
]


@app.middleware("http")
async def failures(request: Request, call_next):
    if any(request.url.path.startswith(p) for p in STATE["fail"]):
        return JSONResponse({"detail": "mock: layanan dimatikan"}, status_code=503)
    return await call_next(request)


# ---- Angkoot (kontrak sama dengan layanan asli) ----
def _route_detail(rid: int) -> dict:
    code, name, headway, seq = ROUTES[rid]
    return {"id": rid, "code": code, "name": name, "headway_minutes": headway, "stops": [
        {"seq": i + 1, "seg_minutes": seg, "stop_id": sid, "name": STOPS[sid][0], "lat": STOPS[sid][1],
         "lon": STOPS[sid][2]} for i, (sid, seg) in enumerate(seq)]}


@app.get("/angkoot/api/routes")
def routes():
    return [{"id": r, "code": v[0], "name": v[1], "headway_minutes": v[2]} for r, v in ROUTES.items()]


@app.get("/angkoot/api/routes/{rid}")
def route(rid: int):
    return _route_detail(rid)


@app.get("/angkoot/api/stops")
def stops():
    return [{"id": i, "name": v[0], "lat": v[1], "lon": v[2]} for i, v in STOPS.items()]


@app.get("/angkoot/api/eta")
def eta(stop_id: int, route_id: Optional[int] = None, extra_delay_min: float = 0):
    arrivals = []
    for rid, (code, name, headway, _seq) in ROUTES.items():
        if route_id and rid != route_id:
            continue
        base = headway / 2 + extra_delay_min
        arrivals.append({"route_id": rid, "route_code": code, "route_name": name, "stop_id": stop_id,
                         "eta_minutes": round(base), "eta_range": [0, round(headway + extra_delay_min)],
                         "confidence": "rendah", "basis": "jadwal-rata-rata", "based_on_reports": 0,
                         "occupancy": None, "extra_delay_min": extra_delay_min})
    return {"stop_id": stop_id, "arrivals": arrivals}


# ---- Kelompok kondisi jalan ("Laporan Warga"): format sengaja berbeda dari Angkoot ----
@app.get("/laporan/reports")
def reports(city: str = "Bandung"):
    now = datetime.now(timezone.utc)
    return [
        {"id": 11, "type": "banjir", "lat": -6.9172, "lon": 107.6092, "severity": "sedang",
         "created_at": (now - timedelta(hours=1)).isoformat(timespec="seconds")},
        {"id": 12, "type": "macet", "lat": -6.8933, "lon": 107.6128, "severity": "ringan",
         "created_at": (now - timedelta(minutes=30)).isoformat(timespec="seconds")},
    ]


# ---- Kelompok pariwisata ("Destinasi & Cerita"): dibungkus {data: [...]} dan memakai 'lng' ----
@app.get("/destinasi/destinations")
def destinations(lat: float, lon: float, radius_km: float = 30):
    return {"data": DESTINATIONS}


# ---- Open-Meteo dan OSRM (meniru bentuk respons asli) ----
@app.get("/openmeteo/v1/forecast")
def forecast(latitude: float, longitude: float, current: str = ""):
    return {"current": {"temperature_2m": 27.5, "precipitation": STATE["rain"], "rain": STATE["rain"],
                        "wind_speed_10m": 9.1}}


def _hav(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(a))


@app.get("/osrm/route/v1/driving/{coords}")
def osrm(coords: str, overview: str = "false"):
    (lon1, lat1), (lon2, lat2) = [tuple(map(float, p.split(","))) for p in coords.split(";")]
    dist = _hav(lat1, lon1, lat2, lon2) * 1.3
    return {"code": "Ok", "routes": [{"distance": round(dist, 1), "duration": round(dist / 8.3, 1)}]}
