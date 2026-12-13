"""Anti-Corruption Layer: menerjemahkan istilah dan format kelompok lain ke model Angkoot.
Contoh: 'titik banjir' milik kelompok kondisi jalan menjadi 'hambatan' pada segmen trayek."""
from typing import Any, Optional


def pick(item: dict, *names: str, default: Any = None) -> Any:
    for name in names:
        if name in item and item[name] is not None:
            return item[name]
    return default


def extract_list(payload: Any) -> list:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("data", "items", "results", "reports", "destinations"):
            if isinstance(payload.get(key), list):
                return payload[key]
    return []


def _num(value: Any) -> Optional[float]:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def normalize_hazard(item: dict) -> Optional[dict]:
    lat, lon = _num(pick(item, "lat", "latitude")), _num(pick(item, "lon", "lng", "longitude"))
    if lat is None or lon is None:
        return None
    raw = str(pick(item, "type", "jenis", "kind", "kategori", default="")).lower()
    kind = "banjir" if ("banjir" in raw or "flood" in raw) else "macet" if ("macet" in raw or "traffic" in raw) \
        else "lainnya"
    return {"id": str(pick(item, "id", default="")), "jenis": kind, "lat": lat, "lon": lon,
            "tingkat": pick(item, "severity", "tingkat", "level"),
            "waktu": pick(item, "created_at", "waktu", "timestamp")}


def normalize_destination(item: dict) -> Optional[dict]:
    lat, lon = _num(pick(item, "lat", "latitude")), _num(pick(item, "lon", "lng", "longitude"))
    name = pick(item, "name", "nama", "title", "judul")
    if lat is None or lon is None or not name:
        return None
    return {"id": str(pick(item, "id", "slug", default=name)), "nama": str(name), "lat": lat, "lon": lon,
            "cerita": pick(item, "story", "cerita", "description", "deskripsi")}
