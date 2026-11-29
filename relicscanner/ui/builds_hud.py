"""Overlay HUD estilo PriceOverlay para Builds: selector amplio + ranuras alineadas por polaridad."""

from __future__ import annotations

import queue
import sys
import threading
import tkinter as tk
import webbrowser
from collections.abc import Callable
from typing import Any
from urllib.parse import quote

from relicscanner.builds.catalog import EquipmentItem, EquipmentMatch
from relicscanner.builds.client import (
    BuildDetail,
    BuildSummary,
    BuildVariant,
    assess_capacity_fit,
)
from relicscanner.builds.polarity import (
    SLOT_CENTERS_WARFRAME,
    SLOT_CENTERS_WEAPON,
    AlignedBuildLayout,
    align_variant_to_polarities,
    polarity_display_name,
    slot_display_tag,
)
from relicscanner.builds.upgrade_ocr import UpgradeScanResult
from relicscanner.ui import theme
from relicscanner.ui.builds_view import format_slot_short_name
from relicscanner.ui.overlay import PriceOverlay, apply_overlay_window_styles

CHROMA_KEY = "#010203"


class SlimScrollbar(tk.Canvas):
    """Barra de desplazamiento minimalista oscura/dorada acorde al overlay."""

    def __init__(
        self,
        parent: tk.Misc,
        orient: str = "vertical",
        command: Callable[..., Any] | None = None,
        thickness: int = 6,
    ) -> None:
        self._orient = orient
        self._command = command
        self._first = 0.0
        self._last = 1.0
        self._dragging = False
        self._hover = False
        kw: dict[str, Any] = {
            "bg": theme.SURFACE,
            "highlightthickness": 0,
            "bd": 0,
            "cursor": "hand2",
        }
        if orient == "vertical":
            kw["width"] = thickness
        else:
            kw["height"] = thickness
        super().__init__(parent, **kw)
        self.bind("<Configure>", lambda _e: self._redraw())
        self.bind("<Button-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", lambda _e: setattr(self, "_dragging", False))
        self.bind("<Enter>", lambda _e: (setattr(self, "_hover", True), self._redraw()))
        self.bind("<Leave>", lambda _e: (setattr(self, "_hover", False), self._redraw()))

    def set(self, first: Any, last: Any) -> None:
        self._first = max(0.0, min(1.0, float(first)))
        self._last = max(self._first, min(1.0, float(last)))
        self._redraw()

    def _redraw(self) -> None:
        self.delete("all")
        w = max(1, self.winfo_width())
        h = max(1, self.winfo_height())
        if self._first <= 0.001 and self._last >= 0.999:
            return
        thumb_col = theme.GOLD if (self._hover or self._dragging) else "#4B5568"
        if self._orient == "vertical":
            y0 = round(self._first * h)
            y1 = max(y0 + 16, round(self._last * h))
            if y1 > h:
                y1 = h
                y0 = max(0, h - 16)
            self.create_rectangle(1, y0, max(2, w - 1), y1, fill=thumb_col, outline="")
        else:
            x0 = round(self._first * w)
            x1 = max(x0 + 18, round(self._last * w))
            if x1 > w:
                x1 = w
                x0 = max(0, w - 18)
            self.create_rectangle(x0, 1, x1, max(2, h - 1), fill=thumb_col, outline="")

    def _jump_to(self, frac: float) -> None:
        if self._command is None:
            return
        span = self._last - self._first
        target = max(0.0, min(1.0 - span, frac - span / 2.0))
        self._command("moveto", target)

    def _on_press(self, event: tk.Event[Any]) -> None:
        self._dragging = True
        span_px = max(1, self.winfo_height() if self._orient == "vertical" else self.winfo_width())
        pos = event.y if self._orient == "vertical" else event.x
        self._jump_to(pos / span_px)

    def _on_drag(self, event: tk.Event[Any]) -> None:
        if not self._dragging:
            return
        span_px = max(1, self.winfo_height() if self._orient == "vertical" else self.winfo_width())
        pos = event.y if self._orient == "vertical" else event.x
        self._jump_to(pos / span_px)


def resolve_slot_layout_kind(item_category: str, slots: dict[str, Any]) -> str:
    if "aura-0" in slots or item_category.strip().lower() in {"warframes", "archwing", "necramech"}:
        return "warframe"
    return "weapon"


def compute_hud_panel_geometry(monitor_rect: dict[str, int]) -> tuple[int, int, int, int]:
    """Posiciona el HUD en el panel izquierdo aprovechando todo el ancho hasta las ranuras."""
    mon_l = int(monitor_rect["left"])
    mon_t = int(monitor_rect["top"])
    mon_w = int(monitor_rect["width"])
    mon_h = int(monitor_rect["height"])

    ui_w = min(mon_w, round(mon_h * (16 / 9)))
    ui_left = mon_l + (mon_w - ui_w) // 2

    x = ui_left + round(ui_w * 0.018)
    y = mon_t + round(mon_h * 0.132)
    width = max(310, min(480, round(ui_w * 0.275)))
    max_height = max(270, round(mon_h * 0.442))
    return x, y, width, max_height


def compute_upgrade_slot_boxes(
    monitor_rect: dict[str, int],
    layout_kind: str,
    keys: list[str],
) -> dict[str, tuple[int, int, int, int]]:
    """Calcula cajas relativas al monitor (rel_x, rel_y, w, h) dejando visible el icono de polaridad."""
    mon_w = int(monitor_rect["width"])
    mon_h = int(monitor_rect["height"])
    ui_w = min(mon_w, round(mon_h * (16 / 9)))
    ui_left_rel = (mon_w - ui_w) // 2

    centers = SLOT_CENTERS_WARFRAME if layout_kind == "warframe" else SLOT_CENTERS_WEAPON
    mod_w = max(106, round(ui_w * 0.114))
    arc_w = max(92, round(ui_w * 0.102))
    badge_h = max(38, round(mon_h * 0.048))
    y_shift = round(mon_h * 0.014)

    boxes: dict[str, tuple[int, int, int, int]] = {}
    for key in keys:
        pos = centers.get(key)
        if pos is None:
            continue
        cx_f, cy_f = pos
        bw = arc_w if key.startswith("arcane") else mod_w
        cx = ui_left_rel + round(ui_w * cx_f)
        cy = round(mon_h * cy_f) + y_shift
        boxes[key] = (max(0, cx - bw // 2), max(0, cy - badge_h // 2), bw, badge_h)
    return boxes


class BuildsHudOverlay:
    """HUD flotante de Builds coordinado con el estilo visual de PriceOverlay."""

    def __init__(
        self,
        master: tk.Misc,
        monitor_rect: dict[str, int],
        suggest_equipment_fn: Callable[[str], list[EquipmentItem]],
        lookup_builds_fn: Callable[[str], tuple[EquipmentMatch, list[BuildSummary], list[EquipmentItem]]],
        load_detail_fn: Callable[[str], BuildDetail],
        scan_upgrade_fn: Callable[[], tuple[UpgradeScanResult, list[BuildSummary], list[EquipmentItem]]],
        variants_fn: Callable[[EquipmentItem | None], list[EquipmentItem]] | None = None,
        initial_language: str = "es",
        scan_hotkey_label: str = "F7",
        on_active_change: Callable[[bool], None] | None = None,
    ) -> None:
        self._master = master
        self.monitor_rect = dict(monitor_rect)
        self._suggest_fn = suggest_equipment_fn
        self._lookup_fn = lookup_builds_fn
        self._load_detail_fn = load_detail_fn
        self._scan_upgrade_fn = scan_upgrade_fn
        self._variants_fn = variants_fn
        self.language = initial_language if initial_language in {"es", "en"} else "es"
        self._scan_hotkey_label = scan_hotkey_label
        self._on_active_change = on_active_change
        self._active_notified = False

        self._queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._poll_id: str | None = None

        self._panel_win: tk.Toplevel | None = None
        self._panel_body: tk.Frame | None = None
        self._status_lbl: tk.Label | None = None
        self._slots_win: tk.Toplevel | None = None
        self._search_entry: tk.Entry | None = None

        self.user_capacity: int | None = None
        self.slot_polarities: dict[str, str | None] = {}
        self.current_match: EquipmentMatch | None = None
        self.current_builds: list[BuildSummary] = []
        self.current_variants: list[EquipmentItem] = []
        self.current_detail: BuildDetail | None = None
        self.current_variant_idx: int = 0

    @property
    def win(self) -> tk.Toplevel | None:
        return self._panel_win

    def start(self) -> None:
        if self._poll_id is None:
            self._poll_id = self._master.after(60, self._poll_queue)

    def stop(self) -> None:
        if self._poll_id is not None:
            try:
                self._master.after_cancel(self._poll_id)
            except tk.TclError:
                pass
            self._poll_id = None
        self.close()

    def update_settings(self, monitor_rect: dict[str, int], hotkey_label: str) -> None:
        self.monitor_rect = dict(monitor_rect)
        self._scan_hotkey_label = hotkey_label or "—"

    def trigger_scan(self) -> None:
        """Llamable desde el hilo del atajo global."""
        self._queue.put(("open_and_scan", None))

    def _notify_active(self, active: bool) -> None:
        if active == self._active_notified:
            return
        self._active_notified = active
        if self._on_active_change is not None:
            self._on_active_change(active)

    def close(self) -> None:
        for attr in ("_slots_win", "_panel_win"):
            win = getattr(self, attr)
            setattr(self, attr, None)
            if win is not None:
                try:
                    win.destroy()
                except tk.TclError:
                    pass
        self._panel_body = None
        self._status_lbl = None
        self._search_entry = None
        self._notify_active(False)

    def _clear_slots_overlay(self) -> None:
        if self._slots_win is not None:
            try:
                self._slots_win.destroy()
            except tk.TclError:
                pass
            self._slots_win = None

    def _ensure_panel_window(self) -> tk.Frame:
        if self._panel_win is not None:
            try:
                if self._panel_win.winfo_exists() and self._panel_body is not None:
                    self._panel_win.deiconify()
                    self._panel_win.lift()
                    return self._panel_body
            except tk.TclError:
                self._panel_win = None
                self._panel_body = None

        win = tk.Toplevel(self._master)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.attributes("-alpha", 0.94)
        win.configure(bg=theme.GOLD)

        outer = tk.Frame(win, bg=theme.BG, padx=11, pady=9)
        outer.pack(fill="both", expand=True, padx=1, pady=1)

        hdr = tk.Frame(outer, bg=theme.BG)
        hdr.pack(fill="x", pady=(0, 5))
        self._status_lbl = tk.Label(
            hdr,
            text="RelicScanner · Builds",
            bg=theme.BG,
            fg=theme.GOLD,
            font=("Segoe UI", 10, "bold"),
            anchor="w",
        )
        self._status_lbl.pack(side="left", fill="x", expand=True)

        tk.Button(
            hdr,
            text="×",
            command=self.close,
            bg=theme.BG,
            fg=theme.MUTED,
            relief="flat",
            font=("Segoe UI", 10, "bold"),
            padx=5,
            pady=0,
            cursor="hand2",
        ).pack(side="right")

        body = tk.Frame(outer, bg=theme.BG)
        body.pack(fill="both", expand=True)

        win.bind("<Escape>", lambda _e: self.close())
        for digit in range(1, 6):
            win.bind(f"<Key-{digit}>", lambda _e, idx=digit - 1: self._pick_by_index(idx))

        self._panel_win = win
        self._panel_body = body
        self._reposition_panel()
        win.deiconify()
        win.lift()
        win.focus_force()
        self._notify_active(True)
        return body

    def _reposition_panel(self) -> None:
        if self._panel_win is None:
            return
        x, y, width, max_h = compute_hud_panel_geometry(self.monitor_rect)
        self._panel_win.update_idletasks()
        req_h = self._panel_win.winfo_reqheight()
        height = max(110, min(max_h, req_h))
        self._panel_win.geometry(f"{width}x{height}+{x}+{y}")

    def _clear_body(self) -> tk.Frame:
        body = self._ensure_panel_window()
        for child in body.winfo_children():
            child.destroy()
        return body

    def _set_loading(self, msg: str) -> None:
        self._clear_slots_overlay()
        body = self._clear_body()
        if self._status_lbl is not None:
            self._status_lbl.configure(text=msg)
        tk.Label(
            body,
            text="Escaneando Mejoras y polaridades...",
            bg=theme.BG,
            fg=theme.MUTED,
            font=("Segoe UI", 9),
            anchor="w",
        ).pack(fill="x", pady=8)
        self._reposition_panel()

    def _show_error(self, msg: str) -> None:
        self._clear_slots_overlay()
        body = self._clear_body()
        if self._status_lbl is not None:
            self._status_lbl.configure(text="Builds · Error")
        tk.Label(
            body,
            text=msg,
            bg=theme.BG,
            fg=theme.DANGER_FG,
            font=("Segoe UI", 9),
            wraplength=390,
            justify="left",
            anchor="w",
        ).pack(fill="x", pady=6)
        self._reposition_panel()

    def _resolve_variants(self, item: EquipmentItem | None) -> list[EquipmentItem]:
        if item is None or self._variants_fn is None:
            return []
        try:
            return list(self._variants_fn(item))
        except Exception:
            return []

    def apply_scan_result(
        self,
        scan: UpgradeScanResult,
        builds: list[BuildSummary],
        suggestions: list[EquipmentItem],
        variants: list[EquipmentItem] | None = None,
    ) -> None:
        self.user_capacity = scan.capacity_max
        self.slot_polarities = dict(scan.slot_polarities)
        self.current_match = scan.match
        self.current_builds = list(builds)
        self.current_variants = (
            list(variants) if variants is not None else self._resolve_variants(scan.match.item)
        )
        self.current_detail = None
        self._clear_slots_overlay()
        self._render_top_list(scan.match, builds, suggestions, scan.parsed_name or scan.raw_header)

    def _render_inline_search(
        self,
        body: tk.Frame,
        initial_text: str,
        initial_suggestions: list[EquipmentItem],
        highlight_cta: bool,
    ) -> None:
        """Barra editable dentro del overlay con autocompletado para corregir o buscar equipo."""
        entry_var = tk.StringVar(value=initial_text.strip())
        row = tk.Frame(body, bg=theme.BG)
        row.pack(fill="x", pady=(0, 4))
        ent = tk.Entry(
            row,
            textvariable=entry_var,
            bg=theme.CARD_BG,
            fg=theme.TEXT,
            insertbackground=theme.GOLD,
            relief="flat",
            font=("Segoe UI", 9),
            bd=4,
        )
        ent.pack(side="left", fill="x", expand=True, padx=(0, 5))
        self._search_entry = ent

        sugg_wrap = tk.Frame(body, bg=theme.BG)
        sugg_items: list[EquipmentItem] = []

        def clear_sugg() -> None:
            sugg_items.clear()
            for child in sugg_wrap.winfo_children():
                child.destroy()
            sugg_wrap.pack_forget()

        def render_sugg(items: list[EquipmentItem]) -> None:
            for child in sugg_wrap.winfo_children():
                child.destroy()
            sugg_items[:] = items[:4]
            if not sugg_items:
                sugg_wrap.pack_forget()
                self._reposition_panel()
                return
            if not sugg_wrap.winfo_manager():
                sugg_wrap.pack(fill="x", pady=(0, 4), after=row)
            for item in sugg_items:
                tk.Button(
                    sugg_wrap,
                    text=item.display_name(self.language),
                    command=lambda u=item.unique_name: (clear_sugg(), self._run_lookup_async(u, preserve_context=True)),
                    bg=theme.CARD_BG,
                    fg=theme.GOLD,
                    relief="flat",
                    font=("Segoe UI", 8),
                    anchor="w",
                    padx=7,
                    pady=2,
                    cursor="hand2",
                ).pack(fill="x", pady=1)
            self._reposition_panel()

        def do_search(_e: Any = None) -> None:
            q = entry_var.get().strip()
            clear_sugg()
            if q:
                self._run_lookup_async(q, preserve_context=True)

        def on_key(event: tk.Event[Any]) -> None:
            if event.keysym in {"Return", "Escape", "Tab", "Up", "Down"}:
                return
            q = entry_var.get().strip()
            if len(q) < 2:
                clear_sugg()
                self._reposition_panel()
                return
            try:
                items = self._suggest_fn(q)
            except Exception:
                items = []
            render_sugg(items)

        def on_tab(_e: Any) -> str:
            if sugg_items:
                entry_var.set(sugg_items[0].display_name(self.language))
                ent.icursor("end")
                clear_sugg()
                self._reposition_panel()
            return "break"

        def on_entry_esc(_e: Any) -> str | None:
            if sugg_items:
                clear_sugg()
                self._reposition_panel()
                return "break"
            return None

        ent.bind("<KeyRelease>", on_key)
        ent.bind("<Return>", do_search)
        ent.bind("<Tab>", on_tab)
        ent.bind("<Escape>", on_entry_esc)

        tk.Button(
            row,
            text="Buscar",
            command=do_search,
            bg=theme.GOLD if highlight_cta else theme.SURFACE_ALT,
            fg="#111827" if highlight_cta else theme.GOLD,
            relief="flat",
            font=("Segoe UI", 8, "bold"),
            padx=9,
            pady=3,
            cursor="hand2",
        ).pack(side="right")

        if initial_suggestions:
            render_sugg(initial_suggestions)

    def _render_equipment_variants_bar(
        self,
        body: tk.Frame,
        variants: list[EquipmentItem],
        active_unique: str | None,
    ) -> None:
        """Mini scroll horizontal de botones para cambiar entre variantes del arma/Warframe."""
        if len(variants) <= 1:
            return
        v_outer = tk.Frame(body, bg=theme.BG)
        v_outer.pack(fill="x", pady=(0, 5))

        hdr_row = tk.Frame(v_outer, bg=theme.BG)
        hdr_row.pack(fill="x", pady=(0, 2))
        tk.Label(
            hdr_row,
            text=f"Variantes similares ({len(variants)}):",
            bg=theme.BG,
            fg=theme.MUTED,
            font=("Segoe UI", 8),
            anchor="w",
        ).pack(side="left")

        v_bar_row = tk.Frame(v_outer, bg=theme.BG)
        v_bar_row.pack(fill="x")

        v_canvas = tk.Canvas(v_bar_row, bg=theme.BG, highlightthickness=0, height=24)
        v_hbar = SlimScrollbar(v_outer, orient="horizontal", command=v_canvas.xview, thickness=4)
        v_canvas.configure(xscrollcommand=v_hbar.set)

        tk.Button(
            v_bar_row,
            text="‹",
            command=lambda: v_canvas.xview_scroll(-2, "units"),
            bg=theme.SURFACE_ALT,
            fg=theme.GOLD,
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            padx=5,
            pady=0,
            cursor="hand2",
        ).pack(side="left", padx=(0, 3))
        v_canvas.pack(side="left", fill="x", expand=True)
        tk.Button(
            v_bar_row,
            text="›",
            command=lambda: v_canvas.xview_scroll(2, "units"),
            bg=theme.SURFACE_ALT,
            fg=theme.GOLD,
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            padx=5,
            pady=0,
            cursor="hand2",
        ).pack(side="left", padx=(3, 0))
        v_hbar.pack(fill="x", pady=(2, 0))

        v_inner = tk.Frame(v_canvas, bg=theme.BG)
        v_canvas.create_window((0, 0), window=v_inner, anchor="nw")
        v_inner.bind("<Configure>", lambda _e: v_canvas.configure(scrollregion=v_canvas.bbox("all")))

        def on_wheel(event: tk.Event[Any]) -> None:
            if event.delta:
                v_canvas.xview_scroll(int(-1 * (event.delta / 120)), "units")

        v_canvas.bind("<MouseWheel>", on_wheel)
        v_inner.bind("<MouseWheel>", on_wheel)

        active_btn: tk.Button | None = None
        for item in variants:
            active = active_unique is not None and item.unique_name == active_unique
            btn = tk.Button(
                v_inner,
                text=format_slot_short_name(item.display_name(self.language), 24),
                command=lambda u=item.unique_name: self._run_lookup_async(u, preserve_context=True),
                bg=theme.GOLD if active else theme.SURFACE_ALT,
                fg="#111827" if active else theme.TEXT,
                relief="flat",
                font=("Segoe UI", 8, "bold"),
                padx=7,
                pady=2,
                cursor="hand2",
            )
            btn.pack(side="left", padx=(0, 4))
            btn.bind("<MouseWheel>", on_wheel)
            if active:
                active_btn = btn

        if active_btn is not None:
            def _focus_active() -> None:
                v_canvas.update_idletasks()
                tot_w = max(1, v_inner.winfo_reqwidth())
                bx = active_btn.winfo_x()
                if bx > 40:
                    v_canvas.xview_moveto(max(0.0, min(1.0, (bx - 24) / tot_w)))

            v_canvas.after_idle(_focus_active)

    def _render_top_list(
        self,
        match: EquipmentMatch,
        builds: list[BuildSummary],
        suggestions: list[EquipmentItem],
        raw_hint: str,
    ) -> None:
        self._search_entry = None
        body = self._clear_body()
        cap_txt = f" · {self.user_capacity}/{self.user_capacity}" if self.user_capacity else ""

        if match.item is None or match.status == "unrecognized":
            if self._status_lbl is not None:
                self._status_lbl.configure(text=f"No detectado{cap_txt}")
            self._render_inline_search(body, raw_hint, suggestions, highlight_cta=True)
            self._reposition_panel()
            return

        eq_name = match.display_name(self.language)
        if self._status_lbl is not None:
            self._status_lbl.configure(text=f"Top Builds · {eq_name} ({len(builds)}){cap_txt}")

        self._render_inline_search(body, eq_name, [], highlight_cta=False)
        variants = self.current_variants or self._resolve_variants(match.item)
        self.current_variants = variants
        self._render_equipment_variants_bar(body, variants, match.item.unique_name)

        if not builds:
            tk.Label(
                body,
                text=f"Sin builds en Arsenyx para {eq_name}.",
                bg=theme.BG,
                fg=theme.MUTED,
                font=("Segoe UI", 9),
                anchor="w",
            ).pack(fill="x", pady=(2, 6))
            q = quote(match.item.name_en or eq_name)
            row = tk.Frame(body, bg=theme.BG)
            row.pack(fill="x")
            tk.Button(
                row,
                text="Arsenyx ↗",
                command=lambda: webbrowser.open(f"https://www.arsenyx.com/builds?q={q}"),
                bg=theme.SURFACE_ALT,
                fg=theme.GOLD,
                relief="flat",
                font=("Segoe UI", 9, "bold"),
                padx=10,
                pady=4,
                cursor="hand2",
            ).pack(side="left", padx=(0, 6))
            tk.Button(
                row,
                text="Overframe ↗",
                command=lambda: webbrowser.open("https://overframe.gg/items/arsenal/"),
                bg=theme.SURFACE_ALT,
                fg=theme.TEXT,
                relief="flat",
                font=("Segoe UI", 9),
                padx=10,
                pady=4,
                cursor="hand2",
            ).pack(side="left")
            self._reposition_panel()
            return

        pol_found = sum(1 for v in self.slot_polarities.values() if v)
        pol_hint = f" · {pol_found} polaridades" if pol_found else ""
        tk.Label(
            body,
            text=f"Clic, rueda o teclas 1–5 para ver mods{pol_hint}:",
            bg=theme.BG,
            fg=theme.MUTED,
            font=("Segoe UI", 8),
            anchor="w",
        ).pack(fill="x", pady=(0, 4))

        _, _, _, max_h = compute_hud_panel_geometry(self.monitor_rect)
        reserved_h = 152 if len(variants) > 1 else 104
        list_h = max(72, min(max_h - reserved_h, len(builds) * 50 + 4))
        scroll_wrap = tk.Frame(body, bg=theme.BG)
        scroll_wrap.pack(fill="both", expand=True)

        canvas = tk.Canvas(scroll_wrap, bg=theme.BG, highlightthickness=0, height=list_h)
        if len(builds) > 3 or list_h < len(builds) * 50:
            vbar = SlimScrollbar(scroll_wrap, orient="vertical", command=canvas.yview, thickness=6)
            canvas.configure(yscrollcommand=vbar.set)
            vbar.pack(side="right", fill="y", padx=(4, 0))
        canvas.pack(side="left", fill="both", expand=True)

        list_inner = tk.Frame(canvas, bg=theme.BG)
        win_id = canvas.create_window((0, 0), window=list_inner, anchor="nw")
        list_inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win_id, width=e.width))

        def on_wheel(event: tk.Event[Any]) -> None:
            if event.delta:
                canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        canvas.bind("<MouseWheel>", on_wheel)
        list_inner.bind("<MouseWheel>", on_wheel)

        for idx, b in enumerate(builds):
            fit = assess_capacity_fit(b.forma_count, self.user_capacity)
            fit_col = (
                theme.GREEN
                if fit.status == "ok"
                else (theme.GOLD if fit.status == "mid" else (theme.DANGER_FG if fit.status == "warn" else theme.MUTED))
            )
            card = tk.Frame(list_inner, bg=theme.CARD_BG, padx=8, pady=5, cursor="hand2")
            card.pack(fill="x", pady=2)

            top = tk.Frame(card, bg=theme.CARD_BG)
            top.pack(fill="x")
            title = tk.Label(
                top,
                text=f"{idx + 1}. {format_slot_short_name(b.name, 38)}",
                bg=theme.CARD_BG,
                fg=theme.GOLD if idx == 0 else theme.TEXT,
                font=("Segoe UI", 9, "bold"),
                anchor="w",
            )
            title.pack(side="left", fill="x", expand=True)

            badge = tk.Label(
                top,
                text=f"{b.forma_count}F",
                bg=theme.SURFACE_ALT,
                fg=fit_col,
                font=("Segoe UI", 8, "bold"),
                padx=5,
            )
            badge.pack(side="right")

            credit_prefix = "Org" if b.author_is_org else "por"
            sub = tk.Label(
                card,
                text=f"{credit_prefix} {b.author} · ♥{b.like_count} · {fit.label}",
                bg=theme.CARD_BG,
                fg=theme.MUTED,
                font=("Segoe UI", 8),
                anchor="w",
            )
            sub.pack(fill="x")

            for w in (card, top, title, badge, sub):
                w.bind("<Button-1>", lambda _e, slug=b.slug: self._open_detail_async(slug))
                w.bind("<MouseWheel>", on_wheel)

        self._reposition_panel()

    def _pick_by_index(self, idx: int) -> None:
        if self.current_detail is not None:
            return
        if self._panel_win is not None and isinstance(self._panel_win.focus_get(), tk.Entry):
            return
        if 0 <= idx < min(5, len(self.current_builds)):
            self._open_detail_async(self.current_builds[idx].slug)

    def _run_lookup_async(self, query_or_unique: str, preserve_context: bool = False) -> None:
        if not preserve_context:
            self.slot_polarities = {}
        prev_kind = (
            resolve_slot_layout_kind(self.current_match.item.category, {})
            if self.current_match is not None and self.current_match.item is not None
            else None
        )
        self._set_loading("Buscando en Arsenyx...")

        def worker() -> None:
            try:
                match, builds, sugg = self._lookup_fn(query_or_unique)
                variants = self._resolve_variants(match.item)
                new_kind = (
                    resolve_slot_layout_kind(match.item.category, {})
                    if match.item is not None
                    else None
                )
                keep_pol = preserve_context and (prev_kind is None or new_kind == prev_kind)
                self._queue.put(("lookup_done", (match, builds, sugg, variants, keep_pol)))
            except Exception as exc:
                self._queue.put(("scan_err", str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def _open_detail_async(self, slug: str) -> None:
        self._set_loading("Acomodando mods por polaridad...")

        def worker() -> None:
            try:
                detail = self._load_detail_fn(slug)
                self._queue.put(("detail_done", detail))
            except Exception as exc:
                self._queue.put(("scan_err", str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def show_build_detail(self, detail: BuildDetail) -> None:
        """Acomoda mods por polaridad detectada, muestra alertas negativas y proyecta sobre ranuras."""
        self.current_detail = detail
        if self.current_variant_idx >= len(detail.variants):
            self.current_variant_idx = 0
        variant = detail.variants[self.current_variant_idx]
        aligned = align_variant_to_polarities(variant, self.slot_polarities)

        s = detail.summary
        if self._status_lbl is not None:
            self._status_lbl.configure(text=format_slot_short_name(s.name, 42))

        body = self._clear_body()

        ctrl = tk.Frame(body, bg=theme.BG)
        ctrl.pack(fill="x", pady=(0, 3))
        tk.Button(
            ctrl,
            text="← Top",
            command=self._back_to_top,
            bg=theme.SURFACE_ALT,
            fg=theme.TEXT,
            relief="flat",
            font=("Segoe UI", 8, "bold"),
            padx=7,
            pady=2,
            cursor="hand2",
        ).pack(side="left", padx=(0, 4))
        tk.Button(
            ctrl,
            text=f"Mods: {self.language.upper()}",
            command=self._toggle_language,
            bg=theme.SURFACE_ALT,
            fg=theme.GOLD,
            relief="flat",
            font=("Segoe UI", 8, "bold"),
            padx=7,
            pady=2,
            cursor="hand2",
        ).pack(side="left", padx=(0, 4))
        tk.Button(
            ctrl,
            text="Arsenyx ↗",
            command=lambda url=s.web_url: webbrowser.open(url),
            bg=theme.SURFACE_ALT,
            fg=theme.MUTED,
            relief="flat",
            font=("Segoe UI", 8),
            padx=7,
            pady=2,
            cursor="hand2",
        ).pack(side="right")

        credit_prefix = "Org" if s.author_is_org else "por"
        cap_part = f" · Cap {self.user_capacity}" if self.user_capacity else ""
        val_part = f" · {detail.lich_bonus_element}" if detail.lich_bonus_element else ""
        tk.Label(
            body,
            text=f"{credit_prefix} {s.author} · Arsenyx · {s.forma_count}F{cap_part}{val_part}",
            bg=theme.BG,
            fg=theme.MUTED,
            font=("Segoe UI", 8),
            anchor="w",
        ).pack(fill="x", pady=(0, 3))

        # Aviso destacado de polaridades positivas / negativas detectadas en el equipo
        if aligned.negative_slots:
            neg_labels = ", ".join(slot_display_tag(k) for k in aligned.negative_slots)
            tk.Label(
                body,
                text=f"⚠ Polaridad negativa en: {neg_labels} (Drenaje ~{aligned.net_effective_drain})",
                bg=theme.DANGER_BG,
                fg=theme.DANGER_FG,
                font=("Segoe UI", 8, "bold"),
                padx=6,
                pady=3,
                anchor="w",
            ).pack(fill="x", pady=(0, 4))
        elif aligned.positive_count > 0:
            tk.Label(
                body,
                text=f"✓ {aligned.positive_count} polaridad(es) positiva(s) · Drenaje real ~{aligned.net_effective_drain}",
                bg=theme.GREEN_BG,
                fg=theme.GREEN,
                font=("Segoe UI", 8, "bold"),
                padx=6,
                pady=3,
                anchor="w",
            ).pack(fill="x", pady=(0, 4))

        if len(detail.variants) > 1:
            v_outer = tk.Frame(body, bg=theme.BG)
            v_outer.pack(fill="x", pady=(0, 5))

            v_bar_row = tk.Frame(v_outer, bg=theme.BG)
            v_bar_row.pack(fill="x")

            v_canvas = tk.Canvas(v_bar_row, bg=theme.BG, highlightthickness=0, height=24)
            v_hbar = SlimScrollbar(v_outer, orient="horizontal", command=v_canvas.xview, thickness=5)
            v_canvas.configure(xscrollcommand=v_hbar.set)

            tk.Button(
                v_bar_row,
                text="‹",
                command=lambda: v_canvas.xview_scroll(-2, "units"),
                bg=theme.SURFACE_ALT,
                fg=theme.GOLD,
                relief="flat",
                font=("Segoe UI", 9, "bold"),
                padx=5,
                pady=0,
                cursor="hand2",
            ).pack(side="left", padx=(0, 3))
            v_canvas.pack(side="left", fill="x", expand=True)
            tk.Button(
                v_bar_row,
                text="›",
                command=lambda: v_canvas.xview_scroll(2, "units"),
                bg=theme.SURFACE_ALT,
                fg=theme.GOLD,
                relief="flat",
                font=("Segoe UI", 9, "bold"),
                padx=5,
                pady=0,
                cursor="hand2",
            ).pack(side="left", padx=(3, 0))
            v_hbar.pack(fill="x", pady=(2, 0))

            v_inner = tk.Frame(v_canvas, bg=theme.BG)
            v_canvas.create_window((0, 0), window=v_inner, anchor="nw")
            v_inner.bind("<Configure>", lambda _e: v_canvas.configure(scrollregion=v_canvas.bbox("all")))

            def on_var_wheel(event: tk.Event[Any]) -> None:
                if event.delta:
                    v_canvas.xview_scroll(int(-1 * (event.delta / 120)), "units")

            v_canvas.bind("<MouseWheel>", on_var_wheel)
            v_inner.bind("<MouseWheel>", on_var_wheel)

            v_btns: list[tk.Button] = []
            for v_idx, v in enumerate(detail.variants):
                active = v_idx == self.current_variant_idx
                btn = tk.Button(
                    v_inner,
                    text=format_slot_short_name(v.label, 24),
                    command=lambda i=v_idx: self._select_variant(i),
                    bg=theme.GOLD if active else theme.SURFACE_ALT,
                    fg="#111827" if active else theme.TEXT,
                    relief="flat",
                    font=("Segoe UI", 8, "bold"),
                    padx=7,
                    pady=2,
                    cursor="hand2",
                )
                btn.pack(side="left", padx=(0, 4))
                btn.bind("<MouseWheel>", on_var_wheel)
                v_btns.append(btn)

            if 0 < self.current_variant_idx < len(v_btns):
                def _focus_active_variant() -> None:
                    v_canvas.update_idletasks()
                    tot_w = max(1, v_inner.winfo_reqwidth())
                    bx = v_btns[self.current_variant_idx].winfo_x()
                    v_canvas.xview_moveto(max(0.0, min(1.0, (bx - 24) / tot_w)))

                v_canvas.after_idle(_focus_active_variant)

        _, _, _, max_h = compute_hud_panel_geometry(self.monitor_rect)
        reserved_h = 148 if len(detail.variants) > 1 else 112
        mods_h = max(110, min(max_h - reserved_h, len(aligned.slots) * 23 + len(variant.arcanes) * 21 + 12))

        list_outer = tk.Frame(body, bg=theme.SURFACE, padx=5, pady=4)
        list_outer.pack(fill="both", expand=True)
        mods_canvas = tk.Canvas(list_outer, bg=theme.SURFACE, highlightthickness=0, height=mods_h)
        mods_vbar = SlimScrollbar(list_outer, orient="vertical", command=mods_canvas.yview, thickness=5)
        mods_canvas.configure(yscrollcommand=mods_vbar.set)
        mods_vbar.pack(side="right", fill="y", padx=(4, 0))
        mods_canvas.pack(side="left", fill="both", expand=True)

        list_wrap = tk.Frame(mods_canvas, bg=theme.SURFACE)
        mods_win_id = mods_canvas.create_window((0, 0), window=list_wrap, anchor="nw")
        list_wrap.bind("<Configure>", lambda _e: mods_canvas.configure(scrollregion=mods_canvas.bbox("all")))
        mods_canvas.bind("<Configure>", lambda e: mods_canvas.itemconfigure(mods_win_id, width=e.width))

        def on_mods_wheel(event: tk.Event[Any]) -> None:
            if event.delta:
                mods_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        mods_canvas.bind("<MouseWheel>", on_mods_wheel)
        list_wrap.bind("<MouseWheel>", on_mods_wheel)

        ordered_keys = [
            k for k in ("aura-0", "stance-0", "exilus", *(f"normal-{i}" for i in range(8))) if k in aligned.slots
        ]
        rows: list[tuple[str, str, str, str]] = []
        for k in ordered_keys:
            asg = aligned.slots[k]
            tag = slot_display_tag(k).upper()
            mod_pol = polarity_display_name(asg.mod.polarity)
            pol_part = f"{mod_pol} · " if mod_pol else ""
            if asg.status == "negative":
                right_txt = f"⚠ {pol_part}{abs(asg.effective_drain)}"
            elif asg.status == "positive":
                right_txt = f"✓ {pol_part}{abs(asg.effective_drain)}"
            else:
                right_txt = f"{pol_part}R{asg.mod.rank}"
            rows.append((tag, asg.mod.display_name(self.language), right_txt, asg.status))

        for idx, arc in enumerate(variant.arcanes):
            rows.append((f"ARC{idx + 1}", arc.display_name(self.language), f"R{arc.rank}", "arcane"))

        for tag, name, right_txt, status in rows:
            row_bg = theme.DANGER_BG if status == "negative" else theme.SURFACE
            tag_fg = (
                theme.DANGER_FG
                if status == "negative"
                else (theme.GREEN if status == "positive" else (theme.GOLD if tag in {"AURA", "EXILUS", "POSTURA"} or tag.startswith("ARC") else theme.MUTED))
            )
            name_fg = theme.DANGER_FG if status == "negative" else theme.TEXT

            line = tk.Frame(list_wrap, bg=row_bg, cursor="hand2")
            line.pack(fill="x", pady=0)
            l_tag = tk.Label(line, text=tag, width=6, anchor="w", bg=row_bg, fg=tag_fg, font=("Segoe UI", 8, "bold"))
            l_tag.pack(side="left")
            l_name = tk.Label(line, text=name, bg=row_bg, fg=name_fg, font=("Segoe UI", 9 if status != "arcane" else 8), anchor="w")
            l_name.pack(side="left", fill="x", expand=True)
            l_right = tk.Label(line, text=right_txt, bg=row_bg, fg=tag_fg if status in {"positive", "negative"} else theme.MUTED, font=("Segoe UI", 8, "bold" if status in {"positive", "negative"} else "normal"))
            l_right.pack(side="right")
            for w in (line, l_tag, l_name, l_right):
                w.bind("<Button-1>", lambda _e, txt=name: self._copy_mod_name(txt))
                w.bind("<MouseWheel>", on_mods_wheel)

        self._reposition_panel()
        self._render_slots_overlay(detail, variant, aligned)

    def _render_slots_overlay(
        self,
        detail: BuildDetail,
        variant: BuildVariant,
        aligned: AlignedBuildLayout,
    ) -> None:
        """Proyecta tarjetas click-through por ranura marcando verde (positiva) o rojo (negativa)."""
        self._clear_slots_overlay()

        mon_l = int(self.monitor_rect["left"])
        mon_t = int(self.monitor_rect["top"])
        mon_w = int(self.monitor_rect["width"])
        mon_h = int(self.monitor_rect["height"])

        swin = tk.Toplevel(self._master)
        swin.withdraw()
        swin.overrideredirect(True)
        swin.attributes("-topmost", True)
        swin.attributes("-alpha", 0.91)
        swin.configure(bg=CHROMA_KEY)
        if sys.platform == "win32":
            try:
                swin.attributes("-transparentcolor", CHROMA_KEY)
            except tk.TclError:
                pass
        swin.geometry(f"{mon_w}x{mon_h}+{mon_l}+{mon_t}")

        slot_items: dict[str, tuple[str, str, str, str]] = {}
        for key, asg in aligned.slots.items():
            eff = abs(asg.effective_drain)
            m_name = polarity_display_name(asg.mod.polarity)
            s_name = polarity_display_name(asg.slot_polarity)
            if asg.status == "positive":
                border, meta_fg = theme.GREEN, theme.GREEN
                meta_txt = f"✓ {m_name or s_name} · {eff}"
            elif asg.status == "negative":
                border, meta_fg = theme.DANGER_FG, theme.DANGER_FG
                meta_txt = f"⚠ {s_name} ≠ {m_name} · {eff}"
            else:
                border = theme.GOLD if key.startswith("aura") or key.startswith("stance") else ("#38BDF8" if key == "exilus" else theme.BORDER)
                meta_fg = theme.GOLD
                meta_txt = f"{m_name} · {eff}" if m_name else f"R{asg.mod.rank} · {eff}"
            slot_items[key] = (asg.mod.display_name(self.language), meta_txt, border, meta_fg)

        for idx, arc in enumerate(variant.arcanes[:2]):
            slot_items[f"arcane-{idx}"] = (
                arc.display_name(self.language),
                f"ARC R{arc.rank}",
                theme.GOLD,
                theme.GOLD,
            )

        layout_kind = resolve_slot_layout_kind(detail.summary.item_category, aligned.slots)
        boxes = compute_upgrade_slot_boxes(self.monitor_rect, layout_kind, list(slot_items.keys()))

        for key, (rx, ry, bw, bh) in boxes.items():
            title_txt, meta_txt, border, meta_fg = slot_items[key]
            outer = tk.Frame(swin, bg=border, padx=1, pady=1)
            outer.place(x=rx, y=ry, width=bw, height=bh)
            card = tk.Frame(outer, bg=theme.CARD_BG, padx=5, pady=2)
            card.pack(fill="both", expand=True)

            tk.Label(
                card,
                text=meta_txt,
                bg=theme.CARD_BG,
                fg=meta_fg,
                font=("Segoe UI", 7, "bold"),
                anchor="w",
            ).pack(fill="x")
            tk.Label(
                card,
                text=format_slot_short_name(title_txt, 25),
                bg=theme.CARD_BG,
                fg=theme.TEXT,
                font=("Segoe UI", 8, "bold"),
                anchor="w",
                wraplength=max(82, bw - 10),
                justify="left",
            ).pack(fill="x")

        swin.deiconify()
        swin.update_idletasks()
        apply_overlay_window_styles(PriceOverlay._resolve_hwnd(swin))
        self._slots_win = swin

    def _back_to_top(self) -> None:
        self.current_detail = None
        self._clear_slots_overlay()
        if self.current_match is not None:
            self._render_top_list(self.current_match, self.current_builds, [], "")

    def _select_variant(self, idx: int) -> None:
        if self.current_detail is None or idx == self.current_variant_idx:
            return
        self.current_variant_idx = idx
        self.show_build_detail(self.current_detail)

    def _toggle_language(self) -> None:
        self.language = "en" if self.language == "es" else "es"
        if self.current_detail is not None:
            self.show_build_detail(self.current_detail)

    def _copy_mod_name(self, name: str) -> None:
        if self._panel_win is None:
            return
        self._panel_win.clipboard_clear()
        self._panel_win.clipboard_append(name)
        if self._status_lbl is not None:
            prev = self._status_lbl.cget("text")
            self._status_lbl.configure(text=f"✓ Copiado: {format_slot_short_name(name, 26)}")
            self._panel_win.after(
                1400,
                lambda: self._status_lbl.configure(text=prev)
                if self._status_lbl is not None and self._panel_win is not None
                else None,
            )

    def _run_scan_worker(self) -> None:
        try:
            scan, builds, sugg = self._scan_upgrade_fn()
            variants = self._resolve_variants(scan.match.item)
            self._queue.put(("scan_done", (scan, builds, sugg, variants)))
        except Exception as exc:
            self._queue.put(("scan_err", str(exc)))

    def _poll_queue(self) -> None:
        self._poll_id = None
        try:
            while True:
                kind, payload = self._queue.get_nowait()
                if kind == "open_and_scan":
                    self._set_loading("Leyendo Mejoras...")
                    threading.Thread(target=self._run_scan_worker, daemon=True).start()
                elif kind == "scan_done":
                    scan, builds, sugg, variants = payload
                    self.apply_scan_result(scan, builds, sugg, variants=variants)
                elif kind == "lookup_done":
                    match, builds, sugg, variants, keep_pol = payload
                    if not keep_pol:
                        self.slot_polarities = {}
                    self.current_match = match
                    self.current_builds = list(builds)
                    self.current_variants = list(variants)
                    self.current_detail = None
                    self._render_top_list(match, builds, sugg, match.raw_text)
                elif kind == "detail_done":
                    self.show_build_detail(payload)
                elif kind == "scan_err":
                    self._show_error(str(payload))
        except queue.Empty:
            pass
        self._poll_id = self._master.after(60, self._poll_queue)
