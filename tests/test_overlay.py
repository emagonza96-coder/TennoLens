"""Pruebas unitarias y verificación Win32 del overlay flotante."""

from __future__ import annotations

import ctypes
import sys
import threading
import time

import pytest

from relicscanner.core.pipeline import SlotScanResult
from relicscanner.market.prices import MarketOrderBrief, PriceResult
from relicscanner.matching.catalog import CatalogItem
from relicscanner.matching.matcher import MatchResult
from relicscanner.ocr.base import OcrResult
from relicscanner.ui.overlay import (
    GWL_EXSTYLE,
    WS_EX_NOACTIVATE,
    WS_EX_TOOLWINDOW,
    WS_EX_TRANSPARENT,
    PriceOverlay,
    abbreviate_item_name,
    compute_cards_overlay_geometry,
    compute_overlay_position,
    format_overlay_rows,
)


def test_abbreviate_item_name_es_and_en() -> None:
    assert abbreviate_item_name("Plano de Chasis De Lavos Prime") == "Chasis Lavos Prime"
    assert abbreviate_item_name("Plano de Hydroid Prime") == "Plano Hydroid Prime"
    assert abbreviate_item_name("Mirage Prime Chassis Blueprint") == "Mirage Prime Chassis"
    assert abbreviate_item_name("Hydroid Prime Blueprint") == "Hydroid Prime BP"
    assert len(abbreviate_item_name("Muy Largo Nombre Prime De Prueba Extraordinaria", max_len=24)) <= 24


def test_compute_overlay_position_all_corners_and_multimonitor() -> None:
    mon = {"left": -1920, "top": 100, "width": 1920, "height": 1080}
    assert compute_overlay_position(mon, 280, 120, corner="top-left", margin=20) == (-1900, 120)
    assert compute_overlay_position(mon, 280, 120, corner="top-right", margin=20) == (-300, 120)
    assert compute_overlay_position(mon, 280, 120, corner="bottom-left", margin=20) == (-1900, 1040)
    assert compute_overlay_position(mon, 280, 120, corner="bottom-right", margin=20) == (-300, 1040)

    with pytest.raises(ValueError, match="Esquina"):
        compute_overlay_position(mon, 280, 120, corner="center")


def test_compute_cards_overlay_geometry_for_2p_3p_4p() -> None:
    mon = {"left": 0, "top": 0, "width": 1920, "height": 1080}
    assert compute_cards_overlay_geometry(mon, 4) == (478, 567, 238, 4, 964)
    assert compute_cards_overlay_geometry(mon, 3) == (599, 567, 238, 4, 722)
    assert compute_cards_overlay_geometry(mon, 2) == (720, 567, 238, 4, 480)

    with pytest.raises(ValueError, match="2 y 4"):
        compute_cards_overlay_geometry(mon, 1)


def test_format_overlay_rows_highlights_best_and_marks_uncertain() -> None:
    hydroid = CatalogItem("hydroid_prime_blueprint", "Hydroid Prime Blueprint", "Plano de Hydroid Prime")
    lavos = CatalogItem("lavos_prime_chassis_blueprint", "Lavos Prime Chassis Blueprint", "Plano de Chasis De Lavos Prime")
    forma = CatalogItem("__non_tradable_forma__", "Forma Blueprint", "Plano de Forma", tradable=False)

    slots = [
        SlotScanResult(
            0,
            OcrResult("Forma", 1.0),
            MatchResult("Forma", "forma", forma, 1.0, "non_tradable", "es"),
            PriceResult(None, "Plano de Forma", "non_tradable", ducats=0),
        ),
        SlotScanResult(
            1,
            OcrResult("Lavos", 0.9),
            MatchResult("Lavos", "lavos", lavos, 0.72, "uncertain", "es"),
            PriceResult("lavos_prime_chassis_blueprint", "Plano de Chasis De Lavos Prime", "ok", 1, 2, ducats=15, uncertain=True),
        ),
        SlotScanResult(
            2,
            OcrResult("Hydroid", 1.0),
            MatchResult("Hydroid", "hydroid", hydroid, 1.0, "accepted", "es"),
            PriceResult("hydroid_prime_blueprint", "Plano de Hydroid Prime", "ok", 12, 14, ducats=45),
        ),
        SlotScanResult(
            3,
            OcrResult("???", 0.0),
            MatchResult("???", "", None, 0.2, "unrecognized", None),
            PriceResult(None, "no reconocido", "unrecognized"),
        ),
    ]

    rows = format_overlay_rows(slots, price_mode="realistic")
    assert [(r.name, r.price_text, r.ducats_text, r.highlight, r.kind) for r in rows] == [
        ("Plano Forma", "no comerc.", "0 duc", False, "muted"),
        ("Chasis Lavos Prime ?", "2pl (mín 1pl)", "15 duc", False, "uncertain"),
        ("Plano Hydroid Prime", "14pl (mín 12pl)", "45 duc", True, "best"),
        ("No reconocido", "—", "", False, "muted"),
    ]


@pytest.mark.skipif(sys.platform != "win32", reason="Verifica estilos Win32 de ventana en Windows")
def test_price_overlay_applies_noactivate_styles_and_autohides() -> None:
    submitted_queries: list[str] = []
    overlay = PriceOverlay(
        monitor_rect={"left": 0, "top": 0, "width": 1920, "height": 1080},
        corner="top-right",
        seconds=1,
        auto_exit_on_hide=True,
        suggest_fn=lambda q: ["Plano de Chasis De Lavos Prime"] if "lav" in q.lower() else [],
        on_search_submit=submitted_queries.append,
    )
    observed_styles: list[int] = []
    observed_geom: list[tuple[int, int, int, int]] = []
    observed_card_boxes: list[tuple[int, int]] = []
    search_opened: list[bool] = []

    hydroid = CatalogItem("hydroid_prime_blueprint", "Hydroid Prime Blueprint", "Plano de Hydroid Prime")

    def make_slots(n: int) -> list[SlotScanResult]:
        return [
            SlotScanResult(
                idx,
                OcrResult("Hydroid", 1.0),
                MatchResult("Hydroid", "hydroid", hydroid, 1.0, "accepted", "es"),
                PriceResult("hydroid_prime_blueprint", "Plano de Hydroid Prime", "ok", 12, 14, ducats=45),
            )
            for idx in range(n)
        ]

    orig_render = overlay._render_rows
    orig_toggle = overlay._toggle_search_window

    def inspect_toggle_search() -> None:
        orig_toggle()
        win = overlay._search_win
        search_opened.append(win is not None and bool(win.winfo_exists()))
        if win is not None:
            win.update()
            entry = win.winfo_children()[0].winfo_children()[1]
            entry.focus_set()
            entry.insert(0, "lav chas")
            entry.event_generate("<KeyRelease>", keysym="s")
            win.update()
            assert overlay._search_suggestions == ["Plano de Chasis De Lavos Prime"]
            entry.event_generate("<Return>")
            win.update()

    def inspect_after_render(rows: list) -> None:
        orig_render(rows)
        if overlay._root is not None:
            hwnd = overlay._resolve_hwnd(overlay._root)
            user32 = ctypes.windll.user32
            get_style = user32.GetWindowLongPtrW if sys.maxsize > 2**32 else user32.GetWindowLongW
            get_style.argtypes = [ctypes.c_void_p, ctypes.c_int]
            get_style.restype = ctypes.c_ssize_t
            observed_styles.append(int(get_style(hwnd, GWL_EXSTYLE)))
            observed_geom.append(
                (
                    overlay._root.winfo_x(),
                    overlay._root.winfo_y(),
                    overlay._root.winfo_width(),
                    overlay._root.winfo_height(),
                )
            )
            if len(observed_styles) == 1:
                overlay._root.after(40, overlay.open_search)
                overlay._root.after(180, lambda: overlay.post_results(make_slots(4)))
            elif len(observed_styles) == 2 and overlay._container is not None:
                overlay._root.update()
                shell = overlay._container.winfo_children()[0]
                bar = shell.winfo_children()[1]
                for card_outer in bar.winfo_children():
                    observed_card_boxes.append((card_outer.winfo_width(), card_outer.winfo_height()))

    overlay._render_rows = inspect_after_render  # type: ignore[method-assign]
    overlay._toggle_search_window = inspect_toggle_search  # type: ignore[method-assign]
    threading.Timer(0.15, lambda: overlay.post_results(make_slots(1))).start()
    overlay.run()

    assert len(observed_styles) == 2
    required = WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TRANSPARENT
    assert all((s & required) == required for s in observed_styles)
    assert observed_geom[0][0] > 1400 and observed_geom[0][1] == 24
    assert observed_geom[1][0] == 478 and observed_geom[1][1] == 567 and observed_geom[1][2] == 964
    assert len(observed_card_boxes) == 4
    assert all(w == 238 and h >= 80 for w, h in observed_card_boxes)
    assert search_opened == [True]
    for _ in range(20):
        if submitted_queries:
            break
        time.sleep(0.01)
    assert submitted_queries == ["Plano de Chasis De Lavos Prime"]


def test_format_overlay_rows_populates_recent_sell_and_buy_lines() -> None:
    blade = CatalogItem("glaive_prime_blade", "Glaive Prime Blade", "Hoja De Glaive Prime")
    slot = SlotScanResult(
        0,
        OcrResult("Glaive", 1.0),
        MatchResult("Glaive", "glaive", blade, 1.0, "accepted", "es"),
        PriceResult(
            "glaive_prime_blade",
            "Hoja De Glaive Prime",
            "ok",
            min_platinum=18,
            typical_platinum=20,
            ducats=45,
            sell_orders=[
                MarketOrderBrief("sell", 20, 1, "S1", "2026-12-01T12:00:00Z"),
                MarketOrderBrief("sell", 18, 2, "S2", "2026-12-01T11:00:00Z"),
            ],
            buy_orders=[
                MarketOrderBrief("buy", 15, 3, "B1", "2026-12-01T11:30:00Z"),
            ],
        ),
    )
    rows = format_overlay_rows([slot], price_mode="realistic")
    assert len(rows) == 1
    assert rows[0].price_text == "20pl (mín 18pl)"
    assert rows[0].ducats_text == "45 duc"
    assert rows[0].sell_line == "20pl · 18pl"
    assert rows[0].buy_line == "15pl"


def test_format_overlay_rows_assigns_decision_badges_and_compact_vc() -> None:
    from relicscanner.ui.overlay import _compact_orders_brief

    zylok = CatalogItem("zylok_prime_barrel", "Zylok Prime Barrel", "Cañón De Zylok Prime")
    glaive = CatalogItem("glaive_prime_blade", "Glaive Prime Blade", "Hoja De Glaive Prime")
    forma = CatalogItem("__non_tradable_forma__", "Forma Blueprint", "Plano de Forma", tradable=False)

    slots = [
        SlotScanResult(
            0,
            OcrResult("Forma", 1.0),
            MatchResult("Forma", "forma", forma, 1.0, "non_tradable", "es"),
            PriceResult(None, "Plano de Forma", "non_tradable", ducats=0),
        ),
        SlotScanResult(
            1,
            OcrResult("Zylok", 1.0),
            MatchResult("Zylok", "zylok", zylok, 1.0, "accepted", "es"),
            PriceResult("zylok_prime_barrel", "Cañón De Zylok Prime", "ok", 17, 19, ducats=45),
        ),
        SlotScanResult(
            2,
            OcrResult("Glaive", 1.0),
            MatchResult("Glaive", "glaive", glaive, 1.0, "accepted", "es"),
            PriceResult("glaive_prime_blade", "Hoja De Glaive Prime", "ok", 12, 14, ducats=100),
        ),
    ]
    rows = format_overlay_rows(slots, price_mode="realistic")
    assert [(r.badge_text, r.best_ducats, r.highlight) for r in rows] == [
        ("NO COMERC.", False, False),
        ("★ MEJOR", False, True),
        ("◆ 100 DUC", True, False),
    ]
    assert _compact_orders_brief("44pl · 46pl · 48pl") == "44·46pl"
    assert _compact_orders_brief("") == "—"
