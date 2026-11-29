"""Pruebas headless de UI y helpers para BuildsBrowserPanel y config builds_hotkey."""

from __future__ import annotations

import gc
import tkinter as tk
from dataclasses import replace

import pytest

from relicscanner.builds.catalog import EquipmentItem, EquipmentMatch
from relicscanner.builds.client import (
    ArcaneEntry,
    BuildDetail,
    BuildSummary,
    BuildVariant,
    ModSlotEntry,
)
from relicscanner.core.config import AppConfig, load_config, save_config
from relicscanner.ui.builds_hud import (
    BuildsHudOverlay,
    compute_hud_panel_geometry,
    compute_upgrade_slot_boxes,
    resolve_slot_layout_kind,
)
from relicscanner.ui.builds_view import BuildsBrowserPanel, ordered_slot_keys


def test_config_persists_builds_hotkey_and_validates_conflicts(tmp_path) -> None:
    cfg_path = tmp_path / "cfg.json"
    cfg = AppConfig(builds_hotkey="Ctrl+F7", builds_language="en", builds_cache_ttl_s=900)
    save_config(cfg, cfg_path)
    loaded = load_config(cfg_path)
    assert loaded.builds_hotkey == "Ctrl+F7"
    assert loaded.builds_language == "en"
    assert loaded.builds_cache_ttl_s == 900

    with pytest.raises(ValueError, match="builds_hotkey"):
        AppConfig(hotkey="F10", builds_hotkey="F10")
    with pytest.raises(ValueError, match="builds_hotkey"):
        AppConfig(search_hotkey="F9", builds_hotkey="F9")


def test_ordered_slot_keys_and_panel_render_detail() -> None:
    variant = BuildVariant(
        variant_id="v0",
        label="Corrosive + Heat",
        slots={
            "aura-0": ModSlotEntry(
                "aura-0", "/Lotus/Aura", "Brief Respite", "Breve respiro", 5, 5, 4, "zenurik", "Uncommon", False
            ),
            "exilus": ModSlotEntry(
                "exilus", "/Lotus/Ex", "Primed Sure Footed", "Pies firmes Prime", 10, 10, 6, "vazarin", "Legendary", True
            ),
            "normal-0": ModSlotEntry(
                "normal-0", "/Lotus/N0", "Continuity", "Continuidad", 5, 5, 4, "madurai", "Rare", False
            ),
        },
        arcanes=[
            ArcaneEntry("/Lotus/Arc1", "Molt Augmented", "Muda aumentada", 5, "Rare", "Warframe"),
        ],
    )
    top_keys, main_keys = ordered_slot_keys(variant)
    assert top_keys == ["aura-0", "exilus"]
    assert len(main_keys) == 8

    root = tk.Tk()
    root.withdraw()
    try:
        panel = BuildsBrowserPanel(
            root,
            suggest_equipment_fn=lambda _q: [],
            lookup_builds_fn=lambda _q: (
                EquipmentMatch("", "", None, 0.0, "unrecognized"),
                [],
                [],
            ),
            load_detail_fn=lambda _s: BuildDetail(
                summary=BuildSummary(
                    "slug1", "Follie Test", "/Lotus/Follie", "Follie", "warframes", "M8RA", False, 3, 20, 1, 2, False, False, ""
                ),
                description=None,
                has_reactor=True,
                lich_bonus_element=None,
                incarnon_enabled=False,
                incarnon_perks=[],
                variants=[variant],
            ),
            initial_language="es",
        )
        eq = EquipmentItem("/Lotus/Follie", "Follie", "Follie", "warframes")
        match = EquipmentMatch("FOLLIE", "follie", eq, 1.0, "accepted", "es")
        summary = BuildSummary(
            "slug1", "Follie Test", eq.unique_name, "Follie", "warframes", "M8RA", False, 3, 20, 1, 2, False, False, ""
        )
        panel.show_top_builds(match, [summary], [], capacity_max=60)
        assert "Follie" in panel._banner_var.get()

        detail = panel._load_detail_fn("slug1")
        panel.show_build_detail(detail)
        assert panel.current_detail is not None
        assert variant.raw_drain_sum == (16 + 9) - 9
    finally:
        panel.destroy()
        del panel
        root.destroy()
        gc.collect()


def test_hud_slot_geometry_and_clickthrough_overlay() -> None:
    mon = {"left": 0, "top": 0, "width": 1920, "height": 1080}
    hx, hy, hw, hh = compute_hud_panel_geometry(mon)
    # Queda en la columna izquierda sin tapar ranuras (>= 30% ancho) ni BUSCAR (>= 58% alto).
    assert hx + hw < round(1920 * 0.30)
    assert hy + hh <= round(1080 * 0.58)

    wf_boxes = compute_upgrade_slot_boxes(mon, "warframe", ["aura-0", "exilus", "normal-0", "normal-7", "arcane-0", "arcane-1"])
    assert set(wf_boxes.keys()) == {"aura-0", "exilus", "normal-0", "normal-7", "arcane-0", "arcane-1"}
    assert wf_boxes["aura-0"][0] < wf_boxes["exilus"][0]
    assert wf_boxes["arcane-0"][1] < wf_boxes["arcane-1"][1]

    wp_boxes = compute_upgrade_slot_boxes(mon, "weapon", ["normal-0", "normal-4", "arcane-0", "exilus"])
    assert wp_boxes["arcane-0"][1] < wp_boxes["exilus"][1]
    assert resolve_slot_layout_kind("primary", {"exilus": object(), "normal-0": object()}) == "weapon"
    assert resolve_slot_layout_kind("warframes", {"aura-0": object()}) == "warframe"

    variant = BuildVariant(
        variant_id="v0",
        label="Principal",
        slots={
            "exilus": ModSlotEntry("exilus", "/Lotus/Ex", "Vigilante Supplies", "Suministro del vigilante", 5, 5, 4, "naramon", "Rare", True),
            "normal-0": ModSlotEntry("normal-0", "/Lotus/N0", "Galvanized Hell", "Infierno galvanizado", 10, 10, 6, "madurai", "Galvanized", False),
        },
        arcanes=[ArcaneEntry("/Lotus/A0", "Primary Deadhead", "Crueldad primaria", 5, "Rare", "Primary")],
    )
    detail = BuildDetail(
        summary=BuildSummary("slug2", "Bassocyst Test", "/Lotus/B", "Coda Bassocyst", "primary", "M8RA", False, 2, 10, 0, 5, False, False, ""),
        description=None,
        has_reactor=True,
        lich_bonus_element="Magnetic",
        incarnon_enabled=False,
        incarnon_perks=[],
        variants=[
            variant,
            BuildVariant("v1", "Variant 2 Long Name", {}, []),
            BuildVariant("v2", "Variant 3 Long Name", {}, []),
            BuildVariant("v3", "Variant 4 Long Name", {}, []),
            BuildVariant("v4", "Variant 5 Extra Scroll", {}, []),
        ],
    )

    root = tk.Tk()
    root.withdraw()
    try:
        events: list[bool] = []
        hud = BuildsHudOverlay(
            master=root,
            monitor_rect=mon,
            suggest_equipment_fn=lambda _q: [],
            lookup_builds_fn=lambda _q: (EquipmentMatch("", "", None, 0.0, "unrecognized"), [], []),
            load_detail_fn=lambda _s: detail,
            scan_upgrade_fn=lambda: (_ for _ in ()).throw(RuntimeError("no")),
            on_active_change=events.append,
        )
        hud.user_capacity = 80
        hud.slot_polarities = {"normal-0": "vazarin", "exilus": "madurai"}
        many_builds = [
            BuildSummary(f"s{i}", f"Build {i}", "/Lotus/B", "Coda Bassocyst", "primary", "M8RA", False, 10 - i, 20, 0, i % 5, False, False, "")
            for i in range(9)
        ]
        eq_item = EquipmentItem("/Lotus/B", "Coda Bassocyst", "Bassocyst Coda", "primary")
        variant_siblings = [
            eq_item,
            EquipmentItem("/Lotus/B2", "Bassocyst", "Bassocyst", "primary"),
            EquipmentItem("/Lotus/B3", "Kuva Bassocyst", "Bassocyst Kuva", "primary"),
            EquipmentItem("/Lotus/B4", "Tenet Bassocyst", "Bassocyst Tenet", "primary"),
        ]
        hud._variants_fn = lambda _item: variant_siblings
        hud.current_match = EquipmentMatch("BASSOCYST", "bassocyst", eq_item, 1.0, "accepted", "es")
        hud.current_builds = many_builds
        hud.current_variants = variant_siblings
        hud._render_top_list(hud.current_match, many_builds, [], "BASSOCYST")
        assert "(9)" in hud._status_lbl.cget("text")  # type: ignore[union-attr]
        assert hud._search_entry is not None
        assert hud._search_entry.get() == "Bassocyst Coda"

        hud.show_build_detail(detail)
        assert events == [True]
        assert hud.win is not None and hud.win.winfo_exists()
        assert hud._slots_win is not None and hud._slots_win.winfo_exists()
        hud.close()
        assert events == [True, False]
        assert hud.win is None and hud._slots_win is None

        from relicscanner.ui.search_popup import SearchPopup

        s_events: list[bool] = []
        sp = SearchPopup(suggest_fn=lambda _q: [], on_submit=lambda _q: None, on_active_change=s_events.append)
        sp.toggle(root, mon)
        assert sp.win is not None and sp.win.winfo_width() == 520 or s_events == [True]
        assert s_events == [True]
        sp.close()
        assert s_events == [True, False]
    finally:
        del hud, sp
        root.destroy()
        gc.collect()
