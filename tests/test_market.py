"""Pruebas unitarias para el cliente HTTP y servicio de precios de warframe.market."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pytest
import requests

from relicscanner.market.client import MarketClient, RateLimiter
from relicscanner.market.prices import (
    MarketOrderBrief,
    PriceLookupService,
    extract_min_ingame_sell,
    extract_realistic_trade_price,
    extract_recent_orders,
    summarize_ingame_prices,
)
from relicscanner.matching.catalog import CatalogItem
from relicscanner.matching.matcher import MatchResult


@dataclass
class _FakeResponse:
    status_code: int
    payload: dict[str, Any]
    headers: dict[str, str] = field(default_factory=dict)

    def json(self) -> dict[str, Any]:
        return self.payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}", response=self)  # type: ignore[arg-type]


class _FakeSession:
    def __init__(self, handlers: list[Any]) -> None:
        self._handlers = list(handlers)
        self.calls: list[tuple[str, dict[str, str]]] = []

    def get(self, url: str, headers: dict[str, str], timeout: float) -> _FakeResponse:
        self.calls.append((url, dict(headers)))
        item = self._handlers.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _order(platinum: int, status: str = "ingame", order_type: str = "sell", visible: bool = True) -> dict[str, Any]:
    return {
        "type": order_type,
        "platinum": platinum,
        "visible": visible,
        "user": {"status": status, "platform": "pc", "crossplay": True},
    }


def test_extract_min_ingame_sell_filters_properly() -> None:
    orders = [
        _order(1, status="offline"),
        _order(2, status="online"),
        _order(3, order_type="buy"),
        _order(4, visible=False),
        _order(12, status="ingame"),
        _order(7, status="ingame"),
    ]
    assert extract_min_ingame_sell(orders) == (7, 2)
    assert extract_min_ingame_sell([_order(5, status="online")]) == (None, 0)


def test_summarize_ingame_prices_ignores_single_dump_and_old_spikes() -> None:
    # Desplome de 1 vendedor a 5p mientras el mercado real está en 9-10p
    dump_orders = [_order(5), _order(9), _order(10), _order(10), _order(10)]
    min_p, typical_p, count = summarize_ingame_prices(dump_orders)
    assert (min_p, typical_p, count) == (5, 10, 5)

    # Pedidos viejos caros (100p) tras los primeros vendedores reales
    spike_orders = [_order(12), _order(15), _order(16), _order(95), _order(100)]
    min_s, typical_s, count_s = summarize_ingame_prices(spike_orders)
    assert (min_s, typical_s, count_s) == (12, 15, 5)


def test_extract_realistic_trade_price_from_closed_stats() -> None:
    stats_48h = {
        "48hours": [
            {"volume": 5, "wa_price": 4.0},
            {"volume": 2, "wa_price": 3.5},
        ],
        "90days": [{"volume": 20, "wa_price": 3.4}],
    }
    assert extract_realistic_trade_price(stats_48h) == 4

    # Poco volumen en 48h (< 3) cae al promedio ponderado de últimos 7 días en 90days
    stats_low_48h = {
        "48hours": [{"volume": 1, "wa_price": 9.0}],
        "90days": [{"volume": 10, "wa_price": 3.0}, {"volume": 10, "wa_price": 4.0}],
    }
    assert extract_realistic_trade_price(stats_low_48h) == 4


def test_price_lookup_uses_statistics_with_fallback_when_stats_fail() -> None:
    session = _FakeSession(
        [
            _FakeResponse(200, {"data": {"sell": [_order(2), _order(8), _order(9)]}}),
            _FakeResponse(
                200,
                {
                    "payload": {
                        "statistics_closed": {
                            "48hours": [{"volume": 7, "wa_price": 3.8}],
                            "90days": [],
                        }
                    }
                },
            ),
            _FakeResponse(200, {"data": {"slug": "akjagara_prime_blueprint", "ducats": 15}}),
        ]
    )
    client = MarketClient(max_retries=0, min_interval_s=0.0, session=session, sleep_fn=lambda _: None)
    service = PriceLookupService(client, max_workers=1)
    akjagara = CatalogItem("akjagara_prime_blueprint", "Akjagara Prime Blueprint", "Plano de Akjagara Prime")
    res = service.lookup_match(MatchResult("akjagara", "akjagara", akjagara, 1.0, "accepted", "es"))
    assert res.status == "ok"
    assert res.typical_platinum == 4
    assert res.min_platinum == 2
    assert res.ducats == 15
    assert res.format_price() == "4pl (mín 2pl)"

    from relicscanner.market.prices import PriceResult
    higher_live = PriceResult("fulmin_prime_stock", "Culata De Fulmin Prime", "ok", min_platinum=7, typical_platinum=5)
    assert higher_live.format_price() == "5pl (vivo 7pl)"


def test_market_client_caches_ducats_on_disk(tmp_path) -> None:
    session = _FakeSession([_FakeResponse(200, {"data": {"slug": "hydroid_prime_blueprint", "ducats": 45}})])
    client = MarketClient(cache_dir=tmp_path, min_interval_s=0.0, session=session, sleep_fn=lambda _: None)
    assert client.fetch_item_ducats("hydroid_prime_blueprint") == 45
    assert (tmp_path / "ducats.json").is_file()

    # Nueva instancia lee ducados desde disco sin llamar a la API
    offline_client = MarketClient(cache_dir=tmp_path, min_interval_s=0.0, session=_FakeSession([]), sleep_fn=lambda _: None)
    assert offline_client.fetch_item_ducats("hydroid_prime_blueprint") == 45


def test_market_client_caches_with_ttl_and_sends_headers() -> None:
    now = [100.0]
    session = _FakeSession(
        [
            _FakeResponse(200, {"data": {"sell": [_order(9)], "buy": []}}),
            _FakeResponse(200, {"data": {"sell": [_order(6)], "buy": []}}),
        ]
    )
    client = MarketClient(
        platform="pc",
        crossplay=True,
        cache_ttl_s=180,
        min_interval_s=0.0,
        session=session,
        clock=lambda: now[0],
        sleep_fn=lambda _: None,
    )

    first = client.fetch_orders("zylok_prime_barrel")
    assert first[0]["platinum"] == 9
    assert session.calls[0][1]["Platform"] == "pc"
    assert session.calls[0][1]["Crossplay"] == "true"
    assert "RelicScanner" in session.calls[0][1]["User-Agent"]

    # Dentro del TTL: usa caché sin llamada HTTP
    now[0] += 60.0
    second = client.fetch_orders("zylok_prime_barrel")
    assert second[0]["platinum"] == 9
    assert len(session.calls) == 1

    # Tras expirar TTL: vuelve a consultar
    now[0] += 200.0
    third = client.fetch_orders("zylok_prime_barrel")
    assert third[0]["platinum"] == 6
    assert len(session.calls) == 2


def test_market_client_retries_on_429_and_network_error() -> None:
    sleeps: list[float] = []
    session = _FakeSession(
        [
            _FakeResponse(429, {}, headers={"Retry-After": "1"}),
            requests.Timeout("timeout"),
            _FakeResponse(200, {"data": {"sell": [_order(11)]}}),
        ]
    )
    client = MarketClient(
        max_retries=2,
        min_interval_s=0.0,
        session=session,
        sleep_fn=sleeps.append,
    )
    orders = client.fetch_orders("hydroid_prime_blueprint")
    assert orders[0]["platinum"] == 11
    assert sleeps == [1.0, 1.0]


def test_rate_limiter_enforces_spacing() -> None:
    now = [10.0]
    sleeps: list[float] = []

    def fake_sleep(dt: float) -> None:
        sleeps.append(round(dt, 3))
        now[0] += dt

    limiter = RateLimiter(min_interval_s=0.35, clock=lambda: now[0], sleep_fn=fake_sleep)
    limiter.wait()
    limiter.wait()
    limiter.wait()
    assert sleeps == [0.35, 0.35]


def test_price_lookup_service_statuses_and_deduplication() -> None:
    session = _FakeSession(
        [
            _FakeResponse(200, {"data": {"sell": [_order(5), _order(9)]}}),
            _FakeResponse(
                200,
                {"payload": {"statistics_closed": {"48hours": [], "90days": []}}},
            ),
            _FakeResponse(200, {"data": {"slug": "zylok_prime_barrel", "ducats": 45}}),
            _FakeResponse(200, {"data": {"sell": [_order(8, status="online")]}}),
            requests.ConnectionError("sin red"),
            requests.ConnectionError("sin red"),
            requests.ConnectionError("sin red"),
        ]
    )
    client = MarketClient(max_retries=2, min_interval_s=0.0, session=session, sleep_fn=lambda _: None)
    service = PriceLookupService(client, max_workers=1)

    item_a = CatalogItem("zylok_prime_barrel", "Zylok Prime Barrel", "Cañón De Zylok Prime")
    item_b = CatalogItem("rare_part", "Rare Part", "Pieza Rara")
    item_c = CatalogItem("down_part", "Down Part", "Pieza Caída")
    forma = CatalogItem("__non_tradable_forma__", "Forma Blueprint", "Plano de Forma", tradable=False)

    matches = [
        MatchResult("zylok", "zylok", item_a, 1.0, "accepted", "es"),
        MatchResult("zylok", "zylok", item_a, 0.72, "uncertain", "es"),  # duplicado
        MatchResult("forma", "forma", forma, 1.0, "non_tradable", "es"),
        MatchResult("???", "???", None, 0.2, "unrecognized", None),
        MatchResult("rare", "rare", item_b, 0.9, "accepted", "es"),
        MatchResult("down", "down", item_c, 0.9, "accepted", "es"),
    ]

    results = service.lookup_matches(matches)
    assert [(r.status, r.format_price(), r.uncertain) for r in results] == [
        ("ok", "7pl (mín 5pl)", False),
        ("ok", "7pl (mín 5pl)", True),
        ("non_tradable", "no comerciable", False),
        ("unrecognized", "no reconocido", False),
        ("no_offers", "sin ofertas", False),
        ("network_error", "sin conexión", False),
    ]
    assert results[0].format_price("min") == "5pl"
    # Solo 3 slugs únicos consultados (item_a: orders+stats+ducats; rare_part: orders sin ofertas; down_part: 3 reintentos)
    urls = [call[0] for call in session.calls]
    assert sum("zylok_prime_barrel" in u for u in urls) == 3
    assert sum("rare_part" in u for u in urls) == 1
    assert sum("down_part" in u for u in urls) == 3


def test_fetch_orders_and_extract_recent_sell_and_buy_orders() -> None:
    session = _FakeSession(
        [
            _FakeResponse(
                200,
                {
                    "data": {
                        "sell": [
                            {
                                "platinum": 19,
                                "quantity": 1,
                                "visible": True,
                                "user": {"status": "ingame", "ingameName": "OldSeller", "lastSeen": "2026-12-01T08:00:00Z"},
                            },
                            {
                                "platinum": 21,
                                "quantity": 2,
                                "visible": True,
                                "user": {"status": "ingame", "ingameName": "NewSeller", "lastSeen": "2026-12-01T12:00:00Z"},
                            },
                            {
                                "platinum": 15,
                                "quantity": 1,
                                "visible": True,
                                "user": {"status": "online", "ingameName": "OfflineInMenu", "lastSeen": "2026-12-01T13:00:00Z"},
                            },
                        ],
                        "buy": [
                            {
                                "platinum": 16,
                                "quantity": 4,
                                "visible": True,
                                "user": {"status": "ingame", "ingameName": "TopBuyer", "lastSeen": "2026-12-01T11:30:00Z"},
                            }
                        ],
                    }
                },
            ),
            _FakeResponse(200, {"payload": {"statistics_closed": {"48hours": [{"volume": 5, "wa_price": 20.0}], "90days": []}}}),
            _FakeResponse(200, {"data": {"slug": "glaive_prime_blade", "ducats": 45}}),
        ]
    )
    client = MarketClient(min_interval_s=0.0, session=session, sleep_fn=lambda _: None)
    raw = client.fetch_orders("glaive_prime_blade")
    assert [o.get("type") for o in raw] == ["sell", "sell", "sell", "buy"]

    sells = extract_recent_orders(raw, "sell", limit=3)
    buys = extract_recent_orders(raw, "buy", limit=3)
    assert [(o.platinum, o.user_name) for o in sells] == [(21, "NewSeller"), (19, "OldSeller")]
    assert [(o.platinum, o.quantity, o.user_name) for o in buys] == [(16, 4, "TopBuyer")]

    session2 = _FakeSession(
        [
            _FakeResponse(200, {"data": {"sell": raw[:3], "buy": raw[3:]}}),
            _FakeResponse(200, {"payload": {"statistics_closed": {"48hours": [{"volume": 5, "wa_price": 20.0}], "90days": []}}}),
            _FakeResponse(200, {"data": {"slug": "glaive_prime_blade", "ducats": 45}}),
        ]
    )
    service = PriceLookupService(MarketClient(min_interval_s=0.0, session=session2, sleep_fn=lambda _: None), max_workers=1)
    item = CatalogItem("glaive_prime_blade", "Glaive Prime Blade", "Hoja De Glaive Prime")
    results = service.lookup_matches([MatchResult("glaive", "glaive", item, 1.0, "accepted", "es")])
    assert len(results) == 1
    pr = results[0]
    assert pr.ducats == 45
    assert pr.format_orders_summary("sell") == "21pl · 19pl"
    assert pr.format_orders_summary("buy", include_user=True) == "16pl (@TopBuyer x4)"
