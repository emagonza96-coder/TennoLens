"""Cliente HTTP para warframe.market con caché TTL, ducados persistentes y rate limit."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import requests

API_V2_TOP_ORDERS_URL = "https://api.warframe.market/v2/orders/item/{url_name}/top"
API_V2_ITEM_URL = "https://api.warframe.market/v2/item/{url_name}"
API_V1_STATISTICS_URL = "https://api.warframe.market/v1/items/{url_name}/statistics"
USER_AGENT = "RelicScanner/0.1 (+passive-external)"


class RateLimiter:
    """Espacia peticiones entre hilos para respetar el límite público (<= 3 req/s)."""

    def __init__(
        self,
        min_interval_s: float = 0.35,
        clock: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.min_interval_s = max(0.0, min_interval_s)
        self._clock = clock
        self._sleep = sleep_fn
        self._lock = threading.Lock()
        self._next_allowed = 0.0

    def wait(self) -> None:
        if self.min_interval_s <= 0:
            return
        with self._lock:
            now = self._clock()
            delay = self._next_allowed - now
            if delay > 0:
                self._sleep(delay)
                now = self._clock()
            self._next_allowed = now + self.min_interval_s


class MarketClient:
    """Consulta órdenes activas (v2), ducados (v2) y estadísticas cerradas (v1)."""

    def __init__(
        self,
        platform: str = "pc",
        crossplay: bool = True,
        cache_ttl_s: int = 180,
        stats_ttl_s: int = 1800,
        cache_dir: Path | None = None,
        timeout_s: float = 5.0,
        max_retries: int = 2,
        min_interval_s: float = 0.35,
        session: Any | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.platform = platform
        self.crossplay = crossplay
        self.cache_ttl_s = cache_ttl_s
        self.stats_ttl_s = stats_ttl_s
        self.ducats_path = Path(cache_dir) / "ducats.json" if cache_dir is not None else None
        self.timeout_s = timeout_s
        self.max_retries = max_retries
        self._clock = clock
        self._sleep = sleep_fn
        self._limiter = RateLimiter(min_interval_s=min_interval_s, clock=clock, sleep_fn=sleep_fn)
        self._session = session or requests.Session()
        self._cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}
        self._stats_cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self._ducats_cache: dict[str, int] = self._load_ducats_cache()
        self._cache_lock = threading.Lock()

    def _load_ducats_cache(self) -> dict[str, int]:
        if self.ducats_path is None or not self.ducats_path.is_file():
            return {}
        try:
            raw = json.loads(self.ducats_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return {str(k): int(v) for k, v in raw.items() if isinstance(v, (int, float))}
        except (OSError, ValueError, json.JSONDecodeError):
            pass
        return {}

    def _save_ducats_cache(self) -> None:
        if self.ducats_path is None:
            return
        try:
            self.ducats_path.parent.mkdir(parents=True, exist_ok=True)
            self.ducats_path.write_text(
                json.dumps(self._ducats_cache, ensure_ascii=False, indent=2, sort_keys=True),
                encoding="utf-8",
            )
        except OSError:
            pass

    def _headers(self) -> dict[str, str]:
        return {
            "Platform": self.platform,
            "Crossplay": "true" if self.crossplay else "false",
            "User-Agent": USER_AGENT,
        }

    def _get_json(self, url: str) -> dict[str, Any]:
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            self._limiter.wait()
            try:
                resp = self._session.get(url, headers=self._headers(), timeout=self.timeout_s)
                if resp.status_code == 429 or resp.status_code >= 500:
                    retry_after = resp.headers.get("Retry-After")
                    delay = float(retry_after) if retry_after and retry_after.isdigit() else 0.5 * (2**attempt)
                    if attempt < self.max_retries:
                        self._sleep(delay)
                        continue
                    resp.raise_for_status()
                resp.raise_for_status()
                return dict(resp.json())
            except requests.RequestException as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    self._sleep(0.5 * (2**attempt))
                    continue
                raise

        assert last_exc is not None
        raise last_exc

    def fetch_orders(self, url_name: str, force_refresh: bool = False) -> list[dict[str, Any]]:
        """Obtiene órdenes de venta top para url_name usando caché local si sigue vigente."""
        slug = url_name.strip()
        if not slug:
            raise ValueError("url_name no puede estar vacío")

        if not force_refresh:
            with self._cache_lock:
                cached = self._cache.get(slug)
                if cached is not None and (self._clock() - cached[0]) < self.cache_ttl_s:
                    return list(cached[1])

        payload = self._get_json(API_V2_TOP_ORDERS_URL.format(url_name=slug))
        data = payload.get("data")
        if isinstance(data, dict):
            orders: list[dict[str, Any]] = []
            for order_type in ("sell", "buy"):
                for entry in data.get(order_type) or []:
                    if isinstance(entry, dict):
                        orders.append({"type": order_type, **entry} if "type" not in entry else entry)
        elif isinstance(data, list):
            orders = list(data)
        else:
            raise ValueError("Respuesta inesperada de warframe.market v2/orders")

        with self._cache_lock:
            self._cache[slug] = (self._clock(), orders)
        return list(orders)

    def fetch_statistics(self, url_name: str, force_refresh: bool = False) -> dict[str, Any]:
        """Obtiene estadísticas de ventas cerradas (48h / 90d) con caché TTL más largo."""
        slug = url_name.strip()
        if not slug:
            raise ValueError("url_name no puede estar vacío")

        if not force_refresh:
            with self._cache_lock:
                cached = self._stats_cache.get(slug)
                if cached is not None and (self._clock() - cached[0]) < self.stats_ttl_s:
                    return dict(cached[1])

        payload = self._get_json(API_V1_STATISTICS_URL.format(url_name=slug))
        stats = (payload.get("payload") or {}).get("statistics_closed") or {}
        if not isinstance(stats, dict):
            raise ValueError("Respuesta inesperada de warframe.market statistics")

        with self._cache_lock:
            self._stats_cache[slug] = (self._clock(), stats)
        return dict(stats)

    def fetch_item_ducats(self, url_name: str, force_refresh: bool = False) -> int | None:
        """Obtiene el valor en ducados desde v2/item/{slug} con caché persistente."""
        slug = url_name.strip()
        if not slug:
            raise ValueError("url_name no puede estar vacío")

        if not force_refresh:
            with self._cache_lock:
                if slug in self._ducats_cache:
                    return self._ducats_cache[slug]

        payload = self._get_json(API_V2_ITEM_URL.format(url_name=slug))
        data = payload.get("data") or {}
        raw_ducats = data.get("ducats")
        ducats = int(raw_ducats) if isinstance(raw_ducats, (int, float)) else 0

        with self._cache_lock:
            self._ducats_cache[slug] = ducats
            self._save_ducats_cache()
        return ducats
