import os
from contextlib import asynccontextmanager
from typing import Optional

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse

from .clients import CallLog, UpstreamClient, UpstreamError
from .config import Settings
from .planner import Planner

WEB_DIR = os.path.join(os.path.dirname(__file__), "..", "web")


def create_app(settings: Optional[Settings] = None, transport: Optional[httpx.AsyncBaseTransport] = None) -> FastAPI:
    cfg = settings or Settings.from_env()
    log = CallLog(cfg.log_file)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        http = httpx.AsyncClient(transport=transport)
        make = lambda up: UpstreamClient(up, http, log, cfg.cache_ttl_s, cfg.timeout_s)
        app.state.clients = {n: make(getattr(cfg, n)) for n in ("angkoot", "flood", "dest", "weather", "osrm")}
        app.state.planner = Planner(**app.state.clients)
        yield
        await http.aclose()

    app = FastAPI(title="Angkoot Plus - Layanan Integrasi",
                  description="Menggabungkan Angkoot, layanan kelompok lain, Open-Meteo, dan OSRM. "
                              "Dijalankan di luar STB.", version="1.0.0", docs_url="/api/docs",
                  openapi_url="/api/openapi.json", redoc_url=None, lifespan=lifespan)

    def guard(x_api_key: Optional[str] = Header(None)):
        if cfg.service_key and x_api_key != cfg.service_key:
            raise HTTPException(401, "X-API-Key diperlukan")

    def unavailable(exc: UpstreamError) -> HTTPException:
        return HTTPException(503, f"Layanan sedang tidak dapat dihubungi ({exc}). Coba lagi beberapa saat.")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(os.path.join(WEB_DIR, "index.html"))

    @app.get("/api/health", tags=["Sistem"])
    def health():
        return {"status": "ok", "service": "angkoot-plus", "mode": cfg.mode}

    @app.get("/api/stops", tags=["Data"], summary="Titik pantau Angkoot (untuk pilihan asal)")
    async def stops(_=Depends(guard)):
        try:
            data, meta = await app.state.planner.stops()
        except UpstreamError as exc:
            raise unavailable(exc)
        return {"stops": data, "source": meta}

    @app.get("/api/destinations", tags=["Data"], summary="Destinasi dari layanan kelompok pariwisata")
    async def destinations(near_stop_id: int, _=Depends(guard)):
        try:
            stop_list, _meta = await app.state.planner.stops()
            origin = next((s for s in stop_list if s["id"] == near_stop_id), None)
            if not origin:
                raise HTTPException(404, "Titik tidak ditemukan")
            items, meta = await app.state.planner.destinations(origin["lat"], origin["lon"])
        except UpstreamError as exc:
            raise unavailable(exc)
        return {"destinations": items, "source": meta}

    @app.get("/api/trip", tags=["Rencana perjalanan"],
             summary="Rencana angkot dari titik asal ke destinasi (gabungan 4 sumber data)")
    async def trip(from_stop_id: int, destination_id: Optional[str] = None,
                   dest_lat: Optional[float] = Query(None, ge=-90, le=90),
                   dest_lon: Optional[float] = Query(None, ge=-180, le=180),
                   city: str = "Bandung", _=Depends(guard)):
        if not destination_id and dest_lat is None:
            raise HTTPException(422, "Isi destination_id atau dest_lat dan dest_lon")
        try:
            return await app.state.planner.trip(from_stop_id, destination_id, dest_lat, dest_lon, city)
        except LookupError as exc:
            raise HTTPException(404, str(exc))
        except UpstreamError as exc:
            raise unavailable(exc)

    @app.get("/api/upstreams/status", tags=["Sistem"], summary="Cek ketersediaan semua layanan yang dipakai")
    async def upstream_status(_=Depends(guard)):
        probes = {"angkoot": ("/routes", None), "flood": ("/reports", {"city": "Bandung"}),
                  "dest": ("/destinations", {"lat": -6.9, "lon": 107.6, "radius_km": 30}),
                  "weather": ("/forecast", {"latitude": -6.9, "longitude": 107.6, "current": "precipitation"}),
                  "osrm": ("/route/v1/driving/107.60,-6.90;107.62,-6.91", {"overview": "false"})}
        out = {}
        for name, (path, params) in probes.items():
            client = app.state.clients[name]
            client.cache.clear()  # paksa panggilan nyata
            try:
                _data, meta = await client.get(path, params)
                out[client.cfg.name] = {"status": "ok", "ms": meta.get("ms")}
            except UpstreamError as exc:
                out[client.cfg.name] = {"status": "error", "detail": str(exc)}
        return {"mode": cfg.mode, "upstreams": out}

    @app.get("/api/audit/calls", tags=["Sistem"], summary="Log pemanggilan layanan lain (bukti integrasi)")
    def audit(limit: int = Query(50, ge=1, le=500), _=Depends(guard)):
        return {"calls": list(log.items)[:limit]}

    return app


