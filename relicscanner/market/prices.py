"""Cálculo de precio realista (ventas cerradas + ofertas ingame) y mínimo en platino."""

from __future__ import annotations

import statistics
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Literal, Protocol

import requests

from relicscanner.matching.matcher import MatchResult

PriceStatus = Literal["ok", "no_offers", "non_tradable", "unrecognized", "network_error"]


class OrderFetcher(Protocol):
    def fetch_orders(self, url_name: str, force_refresh: bool = False) -> list[dict[str, Any]]: ...


@dataclass(frozen=True)
class MarketOrderBrief:
    """Resumen compacto de una orden reciente de venta o compra ingame."""

    order_type: str
    platinum: int
    quantity: int = 1
    user_name: str = ""
    updated_at: str = ""


@dataclass(frozen=True)
class PriceResult:
    """Precio en platino (realista y mínimo) y estado para consola u overlay."""

    url_name: str | None
    display_name: str
    status: PriceStatus
    min_platinum: int | None = None
    typical_platinum: int | None = None
    ducats: int | None = None
    offer_count: int = 0
    uncertain: bool = False
    error: str | None = None
    sell_orders: tuple[MarketOrderBrief, ...] = ()
    buy_orders: tuple[MarketOrderBrief, ...] = ()

    def format_orders_summary(self, order_type: str, include_user: bool = False) -> str:
        items = self.sell_orders if order_type == "sell" else self.buy_orders
        if not items:
            return "sin ofertas"
        parts: list[str] = []
        for entry in items:
            if include_user and entry.user_name:
                qty_txt = f" x{entry.quantity}" if entry.quantity > 1 else ""
                parts.append(f"{entry.platinum}pl (@{entry.user_name}{qty_txt})")
            else:
                parts.append(f"{entry.platinum}pl")
        return " · ".join(parts)

    def format_price(self, mode: str = "realistic") -> str:
        if self.status == "ok":
            main = self.min_platinum if mode == "min" else (self.typical_platinum or self.min_platinum)
            if main is not None:
                if mode != "min" and self.min_platinum is not None:
                    if self.min_platinum < main:
                        return f"{main}pl (mín {self.min_platinum}pl)"
                    if self.min_platinum > main:
                        return f"{main}pl (vivo {self.min_platinum}pl)"
                return f"{main}pl"
        if self.status == "no_offers":
            return "sin ofertas"
        if self.status == "non_tradable":
            return "no comerciable"
        if self.status == "unrecognized":
            return "no reconocido"
        return "sin conexión"

    def format_ducats(self) -> str:
        if self.ducats is not None:
            return f"{self.ducats} duc"
        return ""


def extract_ingame_sell_prices(orders: list[dict[str, Any]]) -> list[int]:
    """Extrae precios ordenados de órdenes visibles de venta con vendedor ingame."""
    prices: list[int] = []
    for order in orders:
        if not order.get("visible", True):
            continue
        if order.get("type") != "sell":
            continue
        user = order.get("user") or {}
        if user.get("status") != "ingame":
            continue
        plat = order.get("platinum")
        if isinstance(plat, (int, float)) and not isinstance(plat, bool):
            prices.append(int(plat))
    prices.sort()
    return prices


def summarize_ingame_prices(orders: list[dict[str, Any]]) -> tuple[int | None, int | None, int]:
    """Devuelve (mínimo, mediana_filtrada, total_ofertas) de las top órdenes ingame."""
    prices = extract_ingame_sell_prices(orders)
    if not prices:
        return None, None, 0

    top = prices[:5]
    min_p = top[0]
    if len(top) >= 3:
        cap = max(top[1] * 2.5, top[1] + 5)
        filtered = [p for p in top if p <= cap]
        if filtered:
            top = filtered

    typical_p = round(statistics.median(top))
    return min_p, typical_p, len(prices)


def _weighted_avg_price(buckets: list[dict[str, Any]]) -> tuple[float | None, int]:
    total_vol = 0
    weighted_sum = 0.0
    for entry in buckets:
        vol = entry.get("volume") or 0
        price = entry.get("wa_price")
        if price is None:
            price = entry.get("avg_price")
        if price is None:
            price = entry.get("median")
        if isinstance(vol, (int, float)) and vol > 0 and isinstance(price, (int, float)):
            total_vol += int(vol)
            weighted_sum += float(price) * float(vol)
    if total_vol <= 0:
        return None, 0
    return weighted_sum / total_vol, total_vol


def extract_realistic_trade_price(stats: dict[str, Any]) -> int | None:
    """Calcula el precio promedio real ponderado por volumen (48h, con respaldo a 7 días)."""
    h48 = stats.get("48hours") or []
    if isinstance(h48, list) and h48:
        wa48, vol48 = _weighted_avg_price(h48)
        if wa48 is not None and vol48 >= 3:
            return max(1, round(wa48))

    d90 = stats.get("90days") or []
    if isinstance(d90, list) and d90:
        wa7d, vol7d = _weighted_avg_price(d90[-7:])
        if wa7d is not None and vol7d > 0:
            return max(1, round(wa7d))

    if isinstance(h48, list) and h48:
        wa48, _ = _weighted_avg_price(h48)
        if wa48 is not None:
            return max(1, round(wa48))
    return None


def extract_min_ingame_sell(orders: list[dict[str, Any]]) -> tuple[int | None, int]:
    """Devuelve (mínimo, cantidad) de órdenes sell ingame visibles."""
    min_p, _, count = summarize_ingame_prices(orders)
    return min_p, count


def extract_recent_orders(
    orders: list[dict[str, Any]],
    order_type: str,
    limit: int = 3,
) -> tuple[MarketOrderBrief, ...]:
    """Extrae las órdenes ingame más recientes de venta ('sell') o compra ('buy')."""
    matched: list[MarketOrderBrief] = []
    for order in orders:
        if not order.get("visible", True):
            continue
        if order.get("type") != order_type:
            continue
        user = order.get("user") or {}
        if user.get("status") != "ingame":
            continue
        plat = order.get("platinum")
        if not isinstance(plat, (int, float)) or isinstance(plat, bool):
            continue
        qty_raw = order.get("quantity", 1)
        qty = int(qty_raw) if isinstance(qty_raw, (int, float)) and not isinstance(qty_raw, bool) else 1
        user_name = str(user.get("ingameName") or user.get("slug") or "").strip()
        updated_at = str(order.get("updatedAt") or order.get("createdAt") or user.get("lastSeen") or "").strip()
        matched.append(
            MarketOrderBrief(
                order_type=order_type,
                platinum=int(plat),
                quantity=max(1, qty),
                user_name=user_name,
                updated_at=updated_at,
            )
        )

    matched.sort(
        key=lambda o: (
            o.updated_at,
            -o.platinum if order_type == "sell" else o.platinum,
        ),
        reverse=True,
    )
    return tuple(matched[: max(0, limit)])


class PriceLookupService:
    """Resuelve precios combinando órdenes activas y estadísticas de ventas cerradas."""

    def __init__(self, client: OrderFetcher, max_workers: int = 2) -> None:
        self.client = client
        self.max_workers = max(1, max_workers)

    def _fetch_for_slug(
        self, url_name: str
    ) -> tuple[
        PriceStatus,
        int | None,
        int | None,
        int | None,
        int,
        str | None,
        tuple[MarketOrderBrief, ...],
        tuple[MarketOrderBrief, ...],
    ]:
        try:
            orders = self.client.fetch_orders(url_name)
        except (requests.RequestException, ValueError) as exc:
            return "network_error", None, None, None, 0, str(exc), (), ()

        sell_orders = extract_recent_orders(orders, "sell", limit=3)
        buy_orders = extract_recent_orders(orders, "buy", limit=3)

        min_p, book_typical, count = summarize_ingame_prices(orders)
        if min_p is None:
            return "no_offers", None, None, None, 0, None, sell_orders, buy_orders

        typical_p = book_typical
        fetch_stats = getattr(self.client, "fetch_statistics", None)
        if callable(fetch_stats):
            try:
                stats = fetch_stats(url_name)
                trade_avg = extract_realistic_trade_price(stats)
                if trade_avg is not None:
                    typical_p = trade_avg
            except (requests.RequestException, ValueError):
                pass

        ducats: int | None = None
        fetch_ducats = getattr(self.client, "fetch_item_ducats", None)
        if callable(fetch_ducats):
            try:
                ducats = fetch_ducats(url_name)
            except (requests.RequestException, ValueError):
                pass

        return "ok", min_p, typical_p, ducats, count, None, sell_orders, buy_orders

    def lookup_match(self, match: MatchResult) -> PriceResult:
        return self.lookup_matches([match])[0]

    def lookup_matches(self, matches: list[MatchResult]) -> list[PriceResult]:
        unique_slugs: list[str] = []
        for match in matches:
            slug = match.url_name
            if slug and slug not in unique_slugs:
                unique_slugs.append(slug)

        fetched: dict[
            str,
            tuple[
                PriceStatus,
                int | None,
                int | None,
                int | None,
                int,
                str | None,
                tuple[MarketOrderBrief, ...],
                tuple[MarketOrderBrief, ...],
            ],
        ] = {}
        if unique_slugs:
            workers = min(self.max_workers, len(unique_slugs))
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = {slug: pool.submit(self._fetch_for_slug, slug) for slug in unique_slugs}
                for slug, fut in futures.items():
                    fetched[slug] = fut.result()

        results: list[PriceResult] = []
        for match in matches:
            if match.status == "unrecognized" or match.item is None:
                results.append(PriceResult(url_name=None, display_name="no reconocido", status="unrecognized"))
            elif match.status == "non_tradable" or not match.item.tradable:
                results.append(
                    PriceResult(
                        url_name=None,
                        display_name=match.display_name,
                        status="non_tradable",
                        ducats=0,
                    )
                )
            else:
                slug = match.url_name
                assert slug is not None
                status, min_p, typical_p, ducats, count, err, sell_orders, buy_orders = fetched[slug]
                results.append(
                    PriceResult(
                        url_name=slug,
                        display_name=match.display_name,
                        status=status,
                        min_platinum=min_p,
                        typical_platinum=typical_p,
                        ducats=ducats,
                        offer_count=count,
                        uncertain=(match.status == "uncertain"),
                        error=err,
                        sell_orders=sell_orders,
                        buy_orders=buy_orders,
                    )
                )
        return results
