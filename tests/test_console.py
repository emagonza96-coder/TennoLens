"""Pruebas unitarias para la consola interactiva y comandos modulares (Fase 6)."""

from __future__ import annotations

import io

from relicscanner.core.config import ThresholdsConfig
from relicscanner.core.features import FeatureRegistry
from relicscanner.core.pipeline import SlotScanResult
from relicscanner.market.client import MarketClient
from relicscanner.market.prices import PriceLookupService
from relicscanner.matching.catalog import CatalogItem
from relicscanner.matching.matcher import ItemMatcher
from relicscanner.ui.console import ConsoleUI, PriceFeature, ScanFeature, complete_price_query


class _FakeSession:
    def __init__(self, responses: dict[str, dict]) -> None:
        self.responses = responses

    def get(self, url: str, headers: dict, timeout: float):
        class _Resp:
            status_code = 200
            headers = {}

            def __init__(self, payload: dict) -> None:
                self._payload = payload

            def json(self) -> dict:
                return self._payload

            def raise_for_status(self) -> None:
                return None

        for needle, payload in self.responses.items():
            if needle in url:
                return _Resp(payload)
        raise AssertionError(f"URL inesperada en prueba: {url}")


def _build_console_env(overlay_sink: list[SlotScanResult] | None = None):
    catalog = [
        CatalogItem("lavos_prime_chassis_blueprint", "Lavos Prime Chassis Blueprint", "Plano de Chasis De Lavos Prime"),
        CatalogItem("mirage_prime_chassis_blueprint", "Mirage Prime Chassis Blueprint", "Plano de Chasis de Mirage Prime"),
    ]
    matcher = ItemMatcher(catalog, ThresholdsConfig(accept=0.85, uncertain=0.60))
    session = _FakeSession(
        {
            "/v2/orders/item/lavos_prime_chassis_blueprint/top": {"data": {"sell": [{"type": "sell", "platinum": 1, "visible": True, "user": {"status": "ingame"}}, {"type": "sell", "platinum": 2, "visible": True, "user": {"status": "ingame"}}]}},
            "/v1/items/lavos_prime_chassis_blueprint/statistics": {"payload": {"statistics_closed": {"48hours": [{"volume": 10, "wa_price": 2.0}], "90days": []}}},
            "/v2/item/lavos_prime_chassis_blueprint": {"data": {"ducats": 15}},
            "/v2/orders/item/mirage_prime_chassis_blueprint/top": {"data": {"sell": [{"type": "sell", "platinum": 8, "visible": True, "user": {"status": "ingame"}}]}},
            "/v1/items/mirage_prime_chassis_blueprint/statistics": {"payload": {"statistics_closed": {"48hours": [{"volume": 8, "wa_price": 8.0}], "90days": []}}},
            "/v2/item/mirage_prime_chassis_blueprint": {"data": {"ducats": 45}},
        }
    )
    client = MarketClient(min_interval_s=0.0, session=session, sleep_fn=lambda _: None)
    service = PriceLookupService(client, max_workers=1)
    out = io.StringIO()
    scans: list[str] = []
    quits: list[bool] = []

    reg = FeatureRegistry()
    reg.register(
        PriceFeature(
            get_matcher=lambda: matcher,
            price_service=service,
            language="auto",
            on_result=(overlay_sink.append if overlay_sink is not None else None),
            output=out,
        )
    )
    reg.register(ScanFeature(lambda: scans.append("ok")))
    ui = ConsoleUI(
        registry=reg,
        on_quit=lambda: quits.append(True),
        completer=lambda q: complete_price_query(q, matcher, language="auto"),
        output=out,
    )
    price_feat = reg.get("price")
    assert isinstance(price_feat, PriceFeature)
    price_feat._on_suggestions = ui.set_suggestions
    return ui, out, scans, quits, matcher


def test_console_price_es_en_non_tradable_and_unrecognized() -> None:
    overlay_items: list[SlotScanResult] = []
    ui, out, scans, quits, matcher = _build_console_env(overlay_sink=overlay_items)

    assert complete_price_query("lav chas", matcher, language="es") == ["Plano de Chasis De Lavos Prime"]
    assert complete_price_query("lav chas", matcher) == ["Lavos Prime Chassis Blueprint"]

    assert ui.dispatch_line("price chasis lavos prime") is True
    assert ui.dispatch_line("price mirage prime chassis") is True
    assert ui.dispatch_line("price forma blueprint") is True
    assert ui.dispatch_line("price lav chas") is True  # sugerencia numérica si no llega a 0.85
    assert ui.dispatch_line("1") is True               # selecciona sugerencia 1
    assert ui.dispatch_line("price ??? basura 999") is True
    assert ui.dispatch_line("price") is True
    assert ui.dispatch_line("scan") is True
    assert ui.dispatch_line("help") is True
    assert ui.dispatch_line("desconocido") is True
    assert ui.dispatch_line("quit") is False

    text = out.getvalue()
    assert "Plano de Chasis De Lavos Prime — 2pl (mín 1pl) · 15 duc" in text
    assert "Mirage Prime Chassis Blueprint — 8pl · 45 duc" in text
    assert "Forma Blueprint — no comerciable · 0 duc" in text
    assert "Sugerencias" in text
    assert "no reconocido" in text
    assert "Uso: price <nombre del ítem>" in text
    assert "Comando desconocido" in text
    assert scans == ["ok"]
    assert quits == [True]
    assert len(overlay_items) == 6


def test_console_run_loop_exits_on_eof() -> None:
    ui, _, _, _, _ = _build_console_env()

    def raise_eof(_prompt: str) -> str:
        raise EOFError

    ui._input_fn = raise_eof
    ui.run()


def test_console_price_shows_recent_sellers_and_buyers() -> None:
    catalog = [
        CatalogItem("glaive_prime_blade", "Glaive Prime Blade", "Hoja De Glaive Prime"),
    ]
    matcher = ItemMatcher(catalog, ThresholdsConfig(accept=0.85, uncertain=0.60))
    session = _FakeSession(
        {
            "/v2/orders/item/glaive_prime_blade/top": {
                "data": {
                    "sell": [
                        {"platinum": 45, "quantity": 1, "visible": True, "user": {"status": "ingame", "ingameName": "VendedorA", "lastSeen": "2026-12-01T10:00:00Z"}},
                        {"platinum": 47, "quantity": 2, "visible": True, "user": {"status": "ingame", "ingameName": "VendedorB", "lastSeen": "2026-12-01T12:00:00Z"}},
                    ],
                    "buy": [
                        {"platinum": 38, "quantity": 3, "visible": True, "user": {"status": "ingame", "ingameName": "CompradorX", "lastSeen": "2026-12-01T11:30:00Z"}},
                    ],
                }
            },
            "/v1/items/glaive_prime_blade/statistics": {"payload": {"statistics_closed": {"48hours": [{"volume": 8, "wa_price": 46.0}], "90days": []}}},
            "/v2/item/glaive_prime_blade": {"data": {"ducats": 45}},
        }
    )
    client = MarketClient(min_interval_s=0.0, session=session, sleep_fn=lambda _: None)
    service = PriceLookupService(client, max_workers=1)
    out = io.StringIO()
    feat = PriceFeature(get_matcher=lambda: matcher, price_service=service, language="es", output=out)
    reg = FeatureRegistry()
    reg.register(feat)
    ui = ConsoleUI(registry=reg, on_quit=lambda: None, output=out)

    assert ui.dispatch_line("price hoja de glaive prime") is True
    text = out.getvalue()
    assert "Hoja De Glaive Prime — 46pl (mín 45pl) · 45 duc" in text
    assert "Vendedores (act.):   47pl (@VendedorB x2) · 45pl (@VendedorA)" in text
    assert "Compradores (act.):  38pl (@CompradorX x3)" in text
