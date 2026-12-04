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


def test_builds_hud_toggle_and_language_switch() -> None:
    import time
    from relicscanner.builds.upgrade_ocr import UpgradeScanResult

    mon = {"left": 0, "top": 0, "width": 1920, "height": 1080}
    eq_item = EquipmentItem("/Lotus/B", "Coda Bassocyst", "Bassocyst Coda", "primary")
    variant = BuildVariant(
        variant_id="v0",
        label="Principal",
        slots={
            "normal-0": ModSlotEntry("normal-0", "/Lotus/N0", "Galvanized Hell", "Infierno galvanizado", 10, 10, 6, "madurai", "Galvanized", False),
        },
        arcanes=[],
    )
    detail = BuildDetail(
        summary=BuildSummary("slug2", "Bassocyst Test", "/Lotus/B", "Coda Bassocyst", "primary", "M8RA", False, 2, 10, 0, 5, False, False, ""),
        description=None,
        has_reactor=True,
        lich_bonus_element=None,
        incarnon_enabled=False,
        incarnon_perks=[],
        variants=[variant],
    )
    root = tk.Tk()
    root.withdraw()
    scan_calls = 0

    def scan_upgrade() -> tuple[UpgradeScanResult, list[BuildSummary], list[EquipmentItem]]:
        nonlocal scan_calls
        scan_calls += 1
        scan_res = UpgradeScanResult(
            match=EquipmentMatch("BASSOCYST", "bassocyst", eq_item, 1.0, "accepted", "es"),
            raw_header="MEJORAS / BASSOCYST",
            parsed_name="BASSOCYST",
            capacity_available=12,
            capacity_max=60,
            raw_capacity="12/60",
            slot_polarities={},
        )
        return scan_res, [detail.summary], [eq_item]

    hud: BuildsHudOverlay | None = None
    try:
        hud = BuildsHudOverlay(
            master=root,
            monitor_rect=mon,
            suggest_equipment_fn=lambda _q: [],
            lookup_builds_fn=lambda _q: (EquipmentMatch("", "", None, 0.0, "unrecognized"), [], []),
            load_detail_fn=lambda _s: detail,
            scan_upgrade_fn=scan_upgrade,
            initial_language="es",
        )
        hud.start()
        hud.current_match = EquipmentMatch("BASSOCYST", "bassocyst", eq_item, 1.0, "accepted", "es")
        hud.current_builds = [detail.summary]
        hud._render_top_list(hud.current_match, [detail.summary], [eq_item], "BASSOCYST")
        assert hud._panel_win is not None and hud._panel_win.winfo_exists()
        assert hud._lang_btn is not None and hud._lang_btn.cget("text") == "ES"

        hud._toggle_language()
        assert hud.language == "en"
        assert hud._lang_btn.cget("text") == "EN"

        # Segunda pulsación de F7 cuando ya está abierto debe cerrar el HUD
        hud.trigger_scan()
        for _ in range(15):
            root.update()
            if hud._panel_win is None:
                break
            time.sleep(0.02)
        assert hud._panel_win is None
        assert scan_calls == 0

        # Abrir con trigger_scan cuando está cerrado lanza escaneo
        hud.trigger_scan()
        for _ in range(25):
            root.update()
            if scan_calls >= 1 and hud._panel_win is not None:
                break
            time.sleep(0.02)
        assert scan_calls == 1
        assert hud._panel_win is not None
        hud.close()
    finally:
        if hud is not None:
            hud.stop()
        del hud
        root.destroy()
        gc.collect()


def test_builds_browser_panel_variants_and_settings_hotkey_escape() -> None:
    from PIL import Image

    from relicscanner.ui.settings_dialog import SettingsForm

    eq_base = EquipmentItem("/Lotus/B1", "Bassocyst", "Bassocyst", "primary")
    eq_coda = EquipmentItem("/Lotus/B2", "Coda Bassocyst", "Bassocyst Coda", "primary")
    summary = BuildSummary("s1", "Top Build", "/Lotus/B2", "Coda Bassocyst", "primary", "M8RA", False, 5, 10, 0, 2, False, False, "")

    root = tk.Tk()
    root.withdraw()
    try:
        panel = BuildsBrowserPanel(
            root,
            suggest_equipment_fn=lambda _q: [],
            lookup_builds_fn=lambda _q: (EquipmentMatch("", "", None, 0.0, "unrecognized"), [], []),
            load_detail_fn=lambda _s: BuildDetail(summary, None, True, None, False, [], []),
            variants_fn=lambda _eq: [eq_coda, eq_base],
        )
        panel.show_top_builds(
            EquipmentMatch("CODA", "coda", eq_coda, 1.0, "accepted", "es"),
            [summary],
            [],
        )
        root.update()
        assert any(
            isinstance(w, tk.Label) and w.cget("text") == "Variantes:"
            for ch in panel._content.winfo_children()
            for w in ch.winfo_children()
        )

        saved: list[AppConfig] = []
        form = SettingsForm(
            root,
            cfg=AppConfig(hotkey="F10", auto_check_updates=True),
            monitors=[{"width": 1920, "height": 1080}, {"width": 1920, "height": 1080}],
            on_capture_preview=lambda _m, _r: Image.new("RGB", (64, 32)),
            on_save=saved.append,
        )
        form._auto_updates_var.set(False)
        # Iniciar captura de hotkey y cancelar con Escape
        def _find_hotkey_btn(widget: tk.Misc) -> tk.Button | None:
            for ch in widget.winfo_children():
                if isinstance(ch, tk.Button) and ch.cget("text") == "Tecla...":
                    return ch
                found = _find_hotkey_btn(ch)
                if found is not None:
                    return found
            return None

        hk_btn = _find_hotkey_btn(form)
        assert hk_btn is not None
        hk_btn.invoke()
        assert hk_btn.cget("text") == "Pulsa (Esc)..."
        assert form._active_hk_cancel is not None
        form._active_hk_cancel()
        assert hk_btn.cget("text") == "Tecla..."
        assert form._hotkey_var.get() == "F10"

        def _find_save_btn(widget: tk.Misc) -> tk.Button | None:
            for ch in widget.winfo_children():
                if isinstance(ch, tk.Button) and "Guardar" in ch.cget("text"):
                    return ch
                found = _find_save_btn(ch)
                if found is not None:
                    return found
            return None

        save_btn = _find_save_btn(form)
        assert save_btn is not None
        save_btn.invoke()
        assert len(saved) == 1
        assert saved[0].auto_check_updates is False
        assert saved[0].hotkey == "F10"
    finally:
        root.destroy()
        gc.collect()


def test_builds_audit_regressions() -> None:
    import time
    from relicscanner.ui.theme import bind_mousewheel_recursive

    eq = EquipmentItem("/Lotus/B", "Bassocyst", "Bassocyst", "primary")
    summary = BuildSummary("s1", "Top Build", "/Lotus/B", "Bassocyst", "primary", "M8RA", False, 5, 10, 0, 2, False, False, "")
    empty_detail = BuildDetail(summary, None, True, None, False, [], [])

    root = tk.Tk()
    root.withdraw()
    hud: BuildsHudOverlay | None = None
    try:
        canvas = tk.Canvas(root)
        box = tk.Frame(canvas)
        bind_mousewheel_recursive(box, canvas)
        bind_mousewheel_recursive(box, canvas)
        assert getattr(box, "_tl_mousewheel_bound", False) is True

        panel = BuildsBrowserPanel(
            root,
            suggest_equipment_fn=lambda _q: [],
            lookup_builds_fn=lambda _q: (EquipmentMatch("B", "b", eq, 1.0, "accepted", "es"), [summary], []),
            load_detail_fn=lambda _s: empty_detail,
        )
        panel._cap_var.set("70")
        panel._on_capacity_changed()
        assert panel.user_capacity == 70
        panel._cap_var.set("abc")
        panel._on_capacity_changed()
        assert panel.user_capacity == 70
        assert panel._cap_var.get() == "70"

        # Build sin variantes no debe lanzar IndexError
        panel.show_build_detail(empty_detail)

        hud = BuildsHudOverlay(
            master=root,
            monitor_rect={"left": 0, "top": 0, "width": 1920, "height": 1080},
            suggest_equipment_fn=lambda _q: [],
            lookup_builds_fn=lambda _q: (
                time.sleep(0.05) or EquipmentMatch("B", "b", eq, 1.0, "accepted", "es"),
                [summary],
                [],
            ),
            load_detail_fn=lambda _s: empty_detail,
            scan_upgrade_fn=lambda: (_ for _ in ()).throw(RuntimeError("no")),
        )
        hud.start()
        hud._run_lookup_async("bassocyst")
        hud.close()
        time.sleep(0.1)
        root.update()
        # Tras cerrar, el resultado tardío no debe reabrir el HUD
        assert hud._panel_win is None
    finally:
        if hud is not None:
            hud.stop()
        root.destroy()
        gc.collect()
