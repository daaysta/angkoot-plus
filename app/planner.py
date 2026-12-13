"""Layanan baru: rencana perjalanan angkot ke destinasi (Angkoot + kondisi jalan + destinasi + cuaca + rute)."""
import math
from typing import Any, Dict, List, Optional

from . import acl
from .clients import UpstreamClient, UpstreamError

HAZARD_RADIUS_M = 400
MAX_ALIGHT_M = 5000
WALK_M_PER_MIN = 75.0  # 4,5 km/jam


def haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def rain_delay(rain_mm: Optional[float]) -> int:
    if rain_mm is None:
        return 0
    return 5 if rain_mm >= 5 else 3 if rain_mm >= 2 else 1 if rain_mm >= 0.3 else 0


def hazard_delay(count: int) -> int:
    return min(15, 4 * count)


class Planner:
    def __init__(self, angkoot: UpstreamClient, flood: UpstreamClient, dest: UpstreamClient,
                 weather: UpstreamClient, osrm: UpstreamClient):
        self.angkoot, self.flood, self.dest, self.weather, self.osrm = angkoot, flood, dest, weather, osrm

    # ---------- data Angkoot ----------
    async def stops(self) -> tuple:
        data, meta = await self.angkoot.get("/stops")
        return data, meta

    async def route_details(self) -> tuple:
        routes, meta = await self.angkoot.get("/routes")
        details = []
        for r in routes:
            d, _ = await self.angkoot.get(f"/routes/{r['id']}")
            details.append(d)
        return details, meta

    # ---------- layanan kelompok lain ----------
    async def destinations(self, lat: float, lon: float, radius_km: float = 30) -> tuple:
        payload, meta = await self.dest.get("/destinations", {"lat": round(lat, 4), "lon": round(lon, 4),
                                                              "radius_km": radius_km})
        items = [d for d in (acl.normalize_destination(i) for i in acl.extract_list(payload)) if d]
        return items, meta

    async def hazards(self, city: str = "Bandung") -> tuple:
        payload, meta = await self.flood.get("/reports", {"city": city})
        items = [h for h in (acl.normalize_hazard(i) for i in acl.extract_list(payload)) if h]
        return items, meta

    # ---------- API publik ----------
    async def rain_mm(self, lat: float, lon: float) -> tuple:
        data, meta = await self.weather.get("/forecast", {
            "latitude": round(lat, 4), "longitude": round(lon, 4),
            "current": "temperature_2m,precipitation,rain,wind_speed_10m"})
        cur = (data or {}).get("current", {})
        rain = cur.get("precipitation", cur.get("rain"))
        return {"curah_hujan_mm": rain, "suhu_c": cur.get("temperature_2m"),
                "angin_kmh": cur.get("wind_speed_10m")}, meta

    async def walk(self, a: tuple, b: tuple) -> tuple:
        """Jarak jalan dari titik turun ke tujuan lewat OSRM; cadangan: jarak lurus x 1,3."""
        try:
            data, meta = await self.osrm.get(f"/route/v1/driving/{a[1]},{a[0]};{b[1]},{b[0]}", {"overview": "false"})
            return float(data["routes"][0]["distance"]), {**meta, "perkiraan": False}
        except (UpstreamError, KeyError, IndexError, TypeError, ValueError):
            return haversine(a[0], a[1], b[0], b[1]) * 1.3, {"status": "fallback", "perkiraan": True}

    # ---------- inti ----------
    async def trip(self, from_stop_id: int, destination_id: Optional[str], dest_lat: Optional[float],
                   dest_lon: Optional[float], city: str = "Bandung") -> Dict[str, Any]:
        sources: Dict[str, Any] = {}
        notes: List[str] = []

        stops, sources["angkoot"] = await self.stops()
        origin = next((s for s in stops if s["id"] == from_stop_id), None)
        if not origin:
            raise LookupError("Titik asal tidak ditemukan di layanan Angkoot")
        details, _ = await self.route_details()

        # tujuan: dari layanan destinasi kelompok lain, atau koordinat cadangan dari pengguna
        destination = None
        if destination_id:
            try:
                dests, sources["destinasi"] = await self.destinations(origin["lat"], origin["lon"])
                destination = next((d for d in dests if d["id"] == destination_id), None)
                if not destination and dest_lat is None:
                    raise LookupError("Destinasi tidak ditemukan")
            except UpstreamError:
                sources["destinasi"] = {"status": "error"}
                notes.append("Layanan destinasi kelompok lain tidak dapat dihubungi; memakai koordinat cadangan.")
        if destination is None:
            if dest_lat is None or dest_lon is None:
                raise UpstreamError("destinasi: layanan tidak tersedia. Kirim dest_lat dan dest_lon sebagai cadangan.")
            destination = {"id": destination_id or "manual", "nama": "Tujuan (koordinat manual)",
                           "lat": dest_lat, "lon": dest_lon, "cerita": None}

        # data pendukung (kegagalan tidak menghentikan layanan)
        try:
            hazards, sources["laporan_warga"] = await self.hazards(city)
        except UpstreamError:
            hazards, sources["laporan_warga"] = [], {"status": "error"}
            notes.append("Data kondisi jalan kelompok lain tidak tersedia; hambatan di jalur tidak diperhitungkan.")
        try:
            weather, sources["cuaca"] = await self.rain_mm(origin["lat"], origin["lon"])
        except UpstreamError:
            weather, sources["cuaca"] = {"curah_hujan_mm": None, "suhu_c": None, "angin_kmh": None}, {"status": "error"}
            notes.append("Data cuaca tidak tersedia; pengaruh hujan tidak diperhitungkan.")
        r_delay = rain_delay(weather.get("curah_hujan_mm"))

        # kandidat trayek: melewati titik asal dan punya titik turun lain di depannya
        candidates = []
        for route in details:
            seq = route["stops"]
            idx = next((i for i, s in enumerate(seq) if s["stop_id"] == from_stop_id), None)
            if idx is None or idx == len(seq) - 1:
                continue
            ahead = seq[idx + 1:]
            alight = min(ahead, key=lambda s: haversine(s["lat"], s["lon"], destination["lat"], destination["lon"]))
            if haversine(alight["lat"], alight["lon"], destination["lat"], destination["lon"]) > MAX_ALIGHT_M:
                continue
            a_idx = seq.index(alight)
            segment = seq[idx:a_idx + 1]
            ride = sum(s["seg_minutes"] for s in seq[idx + 1:a_idx + 1])
            near = [h for h in hazards if any(haversine(h["lat"], h["lon"], s["lat"], s["lon"]) <= HAZARD_RADIUS_M
                                              for s in segment)]
            candidates.append({"route": route, "alight": alight, "ride": ride, "hazards": near})
        if not candidates:
            return {"from_stop": origin, "destination": destination, "recommendation": None, "alternatives": [],
                    "hazards": [], "weather": weather, "sources": sources,
                    "notes": notes + ["Tidak ada trayek Angkoot dari titik ini yang berakhir dekat tujuan."]}

        options = []
        for c in sorted(candidates, key=lambda c: haversine(c["alight"]["lat"], c["alight"]["lon"],
                                                              destination["lat"], destination["lon"]))[:3]:
            extra = hazard_delay(len(c["hazards"])) + r_delay
            eta_data, sources["angkoot"] = await self.angkoot.get(
                "/eta", {"stop_id": from_stop_id, "route_id": c["route"]["id"], "extra_delay_min": extra})
            arrival = eta_data["arrivals"][0]
            dist, walk_meta = await self.walk((c["alight"]["lat"], c["alight"]["lon"]),
                                              (destination["lat"], destination["lon"]))
            sources["osrm"] = walk_meta
            walk_min = round(dist / WALK_M_PER_MIN)
            options.append({
                "route_code": c["route"]["code"], "route_name": c["route"]["name"],
                "board_at": origin["name"], "alight_at": c["alight"]["name"],
                "eta_minutes": arrival["eta_minutes"], "eta_range": arrival["eta_range"],
                "confidence": arrival["confidence"], "basis": arrival["basis"],
                "ride_minutes": c["ride"], "walk_meters": round(dist), "walk_minutes": walk_min,
                "walk_estimated": walk_meta.get("perkiraan", False),
                "extra_delay_minutes": extra, "hazards_on_route": len(c["hazards"]),
                "total_minutes": arrival["eta_minutes"] + c["ride"] + walk_min,
            })
        options.sort(key=lambda o: o["total_minutes"])
        best = options[0]
        if best["hazards_on_route"]:
            notes.append(f"{best['hazards_on_route']} hambatan (banjir/macet) dilaporkan di sekitar jalur; "
                         f"estimasi ditambah {best['extra_delay_minutes']} menit.")
        if best["walk_minutes"] > 40:
            notes.append("Jarak jalan dari titik turun ke tujuan cukup jauh; pertimbangkan moda lain.")
        near_hazards = [h for c in candidates if c["route"]["code"] == best["route_code"] for h in c["hazards"]]
        return {"from_stop": origin, "destination": destination, "recommendation": best, "alternatives": options[1:],
                "hazards": near_hazards, "weather": weather, "sources": sources, "notes": notes}
