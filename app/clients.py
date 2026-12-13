"""Klien HTTP ke layanan lain: timeout, retry, cache (stale-if-error), dan log pemanggilan sebagai bukti."""
import json
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any, Optional, Tuple

import httpx

from .config import Upstream


class UpstreamError(Exception):
    pass


class CallLog:
    def __init__(self, path: str = "", maxlen: int = 500):
        self.items: deque = deque(maxlen=maxlen)
        self.path = path

    def add(self, record: dict) -> None:
        record = {"time": datetime.now(timezone.utc).isoformat(timespec="seconds"), **record}
        self.items.appendleft(record)
        if self.path:
            try:
                import os
                os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(record, ensure_ascii=False) + "\n")
            except OSError:
                pass  # kegagalan menulis log tidak boleh mematikan layanan


class UpstreamClient:
    def __init__(self, cfg: Upstream, http: httpx.AsyncClient, log: CallLog, ttl: float, timeout: float):
        self.cfg, self.http, self.log, self.ttl, self.timeout = cfg, http, log, ttl, timeout
        self.cache: dict = {}

    def _headers(self) -> dict:
        if self.cfg.auth == "apikey" and self.cfg.api_key:
            return {self.cfg.key_header: self.cfg.api_key}
        if self.cfg.auth == "bearer" and self.cfg.api_key:
            return {"Authorization": f"Bearer {self.cfg.api_key}"}
        return {}

    async def get(self, path: str, params: Optional[dict] = None) -> Tuple[Any, dict]:
        """Kembalikan (data, meta). meta.status: ok | cache | stale. Gagal total -> UpstreamError."""
        if not self.cfg.base_url:
            raise UpstreamError(f"{self.cfg.name}: URL belum dikonfigurasi")
        key = (path, tuple(sorted((params or {}).items())))
        hit = self.cache.get(key)
        now = time.monotonic()
        if hit and now - hit[0] < self.ttl:
            self.log.add({"upstream": self.cfg.name, "path": path, "status": "cache", "ms": 0})
            return hit[1], {"status": "cache", "age_s": round(now - hit[0], 1)}

        last_error = "tidak diketahui"
        for _ in range(2):  # satu kali coba ulang
            started = time.monotonic()
            try:
                resp = await self.http.get(self.cfg.base_url.rstrip("/") + path, params=params,
                                           headers=self._headers(), timeout=self.timeout)
                resp.raise_for_status()
                data = resp.json()
                ms = round((time.monotonic() - started) * 1000)
                self.cache[key] = (time.monotonic(), data)
                self.log.add({"upstream": self.cfg.name, "path": path, "status": "ok",
                              "http": resp.status_code, "ms": ms})
                return data, {"status": "ok", "ms": ms}
            except (httpx.HTTPError, ValueError) as exc:
                last_error = f"{type(exc).__name__}: {exc}"[:160]
                self.log.add({"upstream": self.cfg.name, "path": path, "status": "error",
                              "ms": round((time.monotonic() - started) * 1000), "error": last_error})
        if hit:
            return hit[1], {"status": "stale", "age_s": round(time.monotonic() - hit[0], 1), "error": last_error}
        raise UpstreamError(f"{self.cfg.name}: {last_error}")
