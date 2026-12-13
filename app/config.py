"""Konfigurasi dari environment. Mode mock aktif secara bawaan agar bisa dicoba tanpa kelompok lain."""
import os
from dataclasses import dataclass


@dataclass
class Upstream:
    name: str
    base_url: str
    api_key: str = ""
    auth: str = "apikey"          # apikey | bearer | none
    key_header: str = "X-API-Key"


@dataclass
class Settings:
    angkoot: Upstream
    flood: Upstream
    dest: Upstream
    weather: Upstream
    osrm: Upstream
    mode: str = "mock"
    timeout_s: float = 4.0
    cache_ttl_s: float = 120.0
    log_file: str = "logs/calls.jsonl"
    service_key: str = ""

    @classmethod
    def from_env(cls) -> "Settings":
        e = os.getenv
        mock = e("USE_MOCKS", "true").lower() in ("1", "true", "yes")
        m = e("MOCK_BASE", "http://localhost:9000")
        public_weather = "https://api.open-meteo.com/v1"
        public_osrm = "https://router.project-osrm.org"
        return cls(
            angkoot=Upstream("angkoot", e("ANGKOOT_BASE_URL", f"{m}/angkoot/api" if mock else ""),
                             e("ANGKOOT_API_KEY", "")),
            flood=Upstream("laporan-warga", e("FLOOD_BASE_URL", f"{m}/laporan" if mock else ""),
                           e("FLOOD_API_KEY", ""), e("FLOOD_AUTH", "apikey"), e("FLOOD_KEY_HEADER", "X-API-Key")),
            dest=Upstream("destinasi", e("DEST_BASE_URL", f"{m}/destinasi" if mock else ""),
                          e("DEST_API_KEY", ""), e("DEST_AUTH", "apikey"), e("DEST_KEY_HEADER", "X-API-Key")),
            weather=Upstream("open-meteo", e("WEATHER_BASE_URL", f"{m}/openmeteo/v1" if mock else public_weather),
                             auth="none"),
            osrm=Upstream("osrm", e("OSRM_BASE_URL", f"{m}/osrm" if mock else public_osrm), auth="none"),
            mode="mock" if mock else "real",
            timeout_s=float(e("TIMEOUT_S", "4")),
            cache_ttl_s=float(e("CACHE_TTL_S", "120")),
            log_file=e("LOG_FILE", "logs/calls.jsonl"),
            service_key=e("SERVICE_KEY", ""),
        )
