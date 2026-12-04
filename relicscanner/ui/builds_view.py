"""Panel reutilizable y ventana flotante para explorar builds (Top, mini rejilla y lista ES/EN)."""

from __future__ import annotations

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
    ModSlotEntry,
    assess_capacity_fit,
)
from relicscanner.builds.upgrade_ocr import UpgradeScanResult
from relicscanner.ui import theme
from relicscanner.ui.theme import SlimScrollbar, bind_mousewheel_recursive

_POLARITY_COLORS: dict[str, str] = {
    "madurai": "#EF4444",
    "vazarin": "#38BDF8",
    "naramon": "#A78BFA",
    "zenurik": "#F59E0B",
    "unairu": "#94A3B8",
    "umbra": "#D4AF37",
    "universal": "#34D399",
}


def format_slot_short_name(name: str, max_len: int = 18) -> str:
    """Compacta nombres largos de mods para caber limpios en la mini cuadrícula 2x4."""
    clean = " ".join((name or "").split())
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 1].rstrip() + "…"


def ordered_slot_keys(variant: BuildVariant) -> tuple[list[str], list[str]]:
    """Separa claves especiales superiores (aura/stance/exilus) y ranuras 2x4 (normal-0..7)."""
    top_keys = [k for k in ("aura-0", "stance-0", "exilus") if k in variant.slots]
    main_keys = [f"normal-{i}" for i in range(8)]
    return top_keys, main_keys


class BuildsBrowserPanel(tk.Frame):
    """Vista reutilizable: buscador + Top de builds + mini rejilla + lista de mods."""

    def __init__(
        self,
        parent: tk.Misc,
        suggest_equipment_fn: Callable[[str], list[EquipmentItem]],
        lookup_builds_fn: Callable[[str], tuple[EquipmentMatch, list[BuildSummary], list[EquipmentItem]]],
        load_detail_fn: Callable[[str], BuildDetail],
        on_scan_upgrade_fn: Callable[[], None] | None = None,
        variants_fn: Callable[[EquipmentItem | None], list[EquipmentItem]] | None = None,
        initial_language: str = "es",
        scan_hotkey_label: str = "F7",
        on_close: Callable[[], None] | None = None,
        compact: bool = False,
    ) -> None:
        super().__init__(parent, bg=theme.BG, padx=12 if compact else 14, pady=10)
        self._suggest_fn = suggest_equipment_fn
        self._lookup_fn = lookup_builds_fn
        self._load_detail_fn = load_detail_fn
        self._on_scan_upgrade_fn = on_scan_upgrade_fn
        self._variants_fn = variants_fn
        self._on_close = on_close
        self._compact = compact
        self._scan_hotkey_label = scan_hotkey_label

        self.language = initial_language if initial_language in {"es", "en"} else "es"
        self.user_capacity: int | None = None
        self.current_match: EquipmentMatch | None = None
        self.current_builds: list[BuildSummary] = []
        self.current_detail: BuildDetail | None = None
        self.current_variant_idx: int = 0
        self._suggestions: list[EquipmentItem] = []

        self._query_var = tk.StringVar()
        self._cap_var = tk.StringVar(value="")
        self._banner_var = tk.StringVar(
            value=f"Pulsa {scan_hotkey_label} en la pantalla de Mejoras o busca un Warframe/arma abajo."
        )
        self._lang_btn_var = tk.StringVar(value=f"Mods: {self.language.upper()}")

        self._build_ui()

    def _build_ui(self) -> None:
        top = tk.Frame(self, bg=theme.SURFACE, padx=10, pady=8)
        top.pack(fill="x")

        row1 = tk.Frame(top, bg=theme.SURFACE)
        row1.pack(fill="x")

        tk.Label(
            row1,
            text="Equipo:",
            bg=theme.SURFACE,
            fg=theme.MUTED,
            font=("Segoe UI", 9, "bold"),
        ).pack(side="left", padx=(0, 6))

        self._entry = tk.Entry(
            row1,
            textvariable=self._query_var,
            bg=theme.BG,
            fg=theme.TEXT,
            insertbackground=theme.GOLD,
            relief="flat",
            font=("Segoe UI", 10),
            bd=5,
        )
        self._entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self._entry.bind("<KeyRelease>", self._on_query_key)
        self._entry.bind("<Return>", self._on_query_submit)
        self._entry.bind("<Tab>", self._on_query_tab)
        self._entry.bind("<Down>", lambda _e: self._on_query_move(1))
        self._entry.bind("<Up>", lambda _e: self._on_query_move(-1))
        self._entry.bind("<Escape>", self._hide_suggestions)

        tk.Label(
            row1,
            text="Cap:",
            bg=theme.SURFACE,
            fg=theme.MUTED,
            font=("Segoe UI", 8, "bold"),
        ).pack(side="left", padx=(2, 3))
        cap_entry = tk.Entry(
            row1,
            textvariable=self._cap_var,
            width=4,
            bg=theme.BG,
            fg=theme.GOLD,
            insertbackground=theme.GOLD,
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            justify="center",
            bd=4,
        )
        cap_entry.pack(side="left", padx=(0, 6))
        cap_entry.bind("<Return>", lambda _e: self._on_capacity_changed())
        cap_entry.bind("<FocusOut>", lambda _e: self._on_capacity_changed())

        tk.Button(
            row1,
            text="Buscar",
            command=self._on_query_submit,
            bg=theme.GOLD,
            fg="#111827",
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=4,
            cursor="hand2",
        ).pack(side="left", padx=(0, 4))

        if self._on_scan_upgrade_fn is not None:
            self._scan_btn = tk.Button(
                row1,
                text=f"Mejoras ({self._scan_hotkey_label})",
                command=self._trigger_scan_upgrade,
                bg=theme.SURFACE_ALT,
                fg=theme.GOLD,
                relief="flat",
                font=("Segoe UI", 8, "bold"),
                padx=8,
                pady=5,
                cursor="hand2",
            )
            self._scan_btn.pack(side="left", padx=(0, 4))
        else:
            self._scan_btn = None

        tk.Button(
            row1,
            textvariable=self._lang_btn_var,
            command=self._toggle_language,
            bg=theme.SURFACE_ALT,
            fg=theme.TEXT,
            relief="flat",
            font=("Segoe UI", 8, "bold"),
            padx=8,
            pady=5,
            cursor="hand2",
        ).pack(side="left")

        if self._on_close is not None:
            tk.Button(
                row1,
                text="✕",
                command=self._on_close,
                bg=theme.SURFACE,
                fg=theme.MUTED,
                relief="flat",
                font=("Segoe UI", 9, "bold"),
                padx=6,
                pady=4,
                cursor="hand2",
            ).pack(side="right", padx=(6, 0))

        self._sugg_list = tk.Listbox(
            top,
            height=4,
            bg=theme.BG,
            fg=theme.TEXT,
            selectbackground=theme.SURFACE_ACTIVE,
            selectforeground=theme.GOLD,
            relief="flat",
            font=("Segoe UI", 9),
            activestyle="none",
        )
        self._sugg_list.bind("<ButtonRelease-1>", self._on_sugg_pick)
        self._sugg_list.bind("<Double-Button-1>", self._on_sugg_pick)
        self._sugg_list.bind("<Return>", self._on_sugg_pick)

        tk.Label(
            self,
            textvariable=self._banner_var,
            bg=theme.BG,
            fg=theme.GOLD,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(8, 4))

        # Contenedor desplazable para alternar entre lista Top y vista detalle.
        wrap = tk.Frame(self, bg=theme.BORDER, padx=1, pady=1)
        wrap.pack(fill="both", expand=True)

        self._canvas = tk.Canvas(wrap, bg=theme.BG, highlightthickness=0)
        vbar = SlimScrollbar(wrap, orient="vertical", command=self._canvas.yview, thickness=6)
        self._canvas.configure(yscrollcommand=vbar.set)
        vbar.pack(side="right", fill="y", padx=(3, 0))
        self._canvas.pack(side="left", fill="both", expand=True)

        self._content = tk.Frame(self._canvas, bg=theme.BG, padx=8, pady=8)
        self._canvas_win = self._canvas.create_window((0, 0), window=self._content, anchor="nw")
        self._content.bind(
            "<Configure>",
            lambda _e: self._canvas.configure(scrollregion=self._canvas.bbox("all")),
        )
        self._canvas.bind(
            "<Configure>",
            lambda e: self._canvas.itemconfigure(self._canvas_win, width=e.width),
        )

    def update_hotkey_label(self, hotkey_label: str) -> None:
        self._scan_hotkey_label = hotkey_label or "—"
        if self._scan_btn is not None:
            self._scan_btn.configure(text=f"Mejoras ({self._scan_hotkey_label})")

    def focus_search(self) -> None:
        self._entry.focus_set()

    def set_loading(self, message: str) -> None:
        self._banner_var.set(message)
        self._clear_content()
        tk.Label(
            self._content,
            text=message,
            bg=theme.BG,
            fg=theme.MUTED,
            font=("Segoe UI", 9),
            pady=24,
        ).pack(anchor="center")

    def show_error(self, message: str) -> None:
        self._banner_var.set("Error al consultar builds")
        self._clear_content()
        tk.Label(
            self._content,
            text=message,
            bg=theme.BG,
            fg=theme.DANGER_FG,
            font=("Segoe UI", 9),
            wraplength=540,
            justify="left",
            pady=16,
        ).pack(anchor="w")

    def apply_scan_result(
        self,
        scan: UpgradeScanResult,
        builds: list[BuildSummary],
        suggestions: list[EquipmentItem],
    ) -> None:
        self.user_capacity = scan.capacity_max
        self._cap_var.set(str(scan.capacity_max) if scan.capacity_max is not None else "")
        if scan.match.item is not None and scan.match.status != "unrecognized":
            self._query_var.set(scan.match.display_name(self.language))
        elif scan.parsed_name:
            self._query_var.set(scan.parsed_name)
        self.show_top_builds(scan.match, builds, suggestions, capacity_max=scan.capacity_max)

    def show_top_builds(
        self,
        match: EquipmentMatch,
        builds: list[BuildSummary],
        suggestions: list[EquipmentItem],
        capacity_max: int | None = None,
    ) -> None:
        if capacity_max is not None:
            self.user_capacity = capacity_max
        self.current_match = match
        self.current_builds = list(builds)
        self.current_detail = None
        self._sugg_list.pack_forget()
        self._clear_content()
        self._canvas.yview_moveto(0)

        cap_txt = f" · Cap {self.user_capacity}/{self.user_capacity}" if self.user_capacity else ""
        if match.item is None or match.status == "unrecognized":
            raw_hint = match.raw_text or "pantalla"
            self._banner_var.set(f"No se reconoció el equipo ('{raw_hint}'){cap_txt}")
            self._render_suggestions_fallback(suggestions, match.raw_text)
            return

        eq_name = match.display_name(self.language)
        q_mark = " ?" if match.status == "uncertain" else ""
        self._banner_var.set(f"Top Builds · {eq_name}{q_mark}{cap_txt} ({len(builds)})")

        if self._variants_fn is not None:
            try:
                variants = list(self._variants_fn(match.item))
            except Exception:
                variants = []
            if len(variants) > 1:
                v_row = tk.Frame(self._content, bg=theme.BG)
                v_row.pack(fill="x", pady=(0, 8))
                tk.Label(
                    v_row,
                    text="Variantes:",
                    bg=theme.BG,
                    fg=theme.MUTED,
                    font=("Segoe UI", 8, "bold"),
                ).pack(side="left", padx=(0, 6))
                for var_item in variants:
                    is_active = var_item.unique_name == match.item.unique_name
                    tk.Button(
                        v_row,
                        text=var_item.display_name(self.language),
                        command=lambda u=var_item.unique_name: self._run_lookup_async(u),
                        bg=theme.GOLD if is_active else theme.SURFACE_ALT,
                        fg="#111827" if is_active else theme.TEXT,
                        relief="flat",
                        font=("Segoe UI", 8, "bold"),
                        padx=8,
                        pady=3,
                        cursor="hand2",
                    ).pack(side="left", padx=(0, 4))

        if not builds:
            self._render_empty_builds(match.item)
            bind_mousewheel_recursive(self._content, self._canvas)
            return

        for idx, b in enumerate(builds):
            self._render_build_summary_row(idx, b)
        bind_mousewheel_recursive(self._content, self._canvas)

    def show_build_detail(self, detail: BuildDetail) -> None:
        self.current_detail = detail
        self.current_variant_idx = 0
        self._clear_content()
        self._canvas.yview_moveto(0)

        nav = tk.Frame(self._content, bg=theme.BG)
        nav.pack(fill="x", pady=(0, 8))
        tk.Button(
            nav,
            text="← Volver al Top",
            command=self._back_to_top,
            bg=theme.SURFACE_ALT,
            fg=theme.TEXT,
            relief="flat",
            font=("Segoe UI", 8, "bold"),
            padx=9,
            pady=4,
            cursor="hand2",
        ).pack(side="left")

        tk.Button(
            nav,
            text="Ver original en Arsenyx ↗",
            command=lambda url=detail.summary.web_url: webbrowser.open(url),
            bg=theme.SURFACE_ALT,
            fg=theme.GOLD,
            relief="flat",
            font=("Segoe UI", 8, "bold"),
            padx=9,
            pady=4,
            cursor="hand2",
        ).pack(side="right")

        s = detail.summary
        credit_prefix = "Org" if s.author_is_org else "por"
        fit = assess_capacity_fit(s.forma_count, self.user_capacity)

        hdr = tk.Frame(self._content, bg=theme.CARD_BG, padx=10, pady=8)
        hdr.pack(fill="x", pady=(0, 8))
        tk.Label(
            hdr,
            text=s.name,
            bg=theme.CARD_BG,
            fg=theme.GOLD,
            font=("Segoe UI", 11, "bold"),
            anchor="w",
            wraplength=540,
            justify="left",
        ).pack(fill="x")

        meta_parts = [
            f"{s.item_name}",
            f"{credit_prefix} {s.author}",
            "Fuente: Arsenyx",
            f"♥ {s.like_count}",
            f"👁 {s.view_count}",
            f"{s.forma_count}F",
            fit.label,
        ]
        if detail.lich_bonus_element:
            meta_parts.append(f"Valencia: {detail.lich_bonus_element}")
        tk.Label(
            hdr,
            text=" · ".join(meta_parts),
            bg=theme.CARD_BG,
            fg=theme.MUTED,
            font=("Segoe UI", 8),
            anchor="w",
            wraplength=540,
            justify="left",
        ).pack(fill="x", pady=(3, 0))

        # Selector de variantes cuando la build tiene varias configuraciones (ej. Corrosive+Heat / Viral+Elec)
        if len(detail.variants) > 1:
            vbar = tk.Frame(self._content, bg=theme.BG)
            vbar.pack(fill="x", pady=(0, 6))
            tk.Label(
                vbar, text="Variante:", bg=theme.BG, fg=theme.MUTED, font=("Segoe UI", 8, "bold")
            ).pack(side="left", padx=(0, 6))
            for v_idx, variant in enumerate(detail.variants):
                active = v_idx == self.current_variant_idx
                tk.Button(
                    vbar,
                    text=variant.label,
                    command=lambda i=v_idx: self._select_variant(i),
                    bg=theme.GOLD if active else theme.SURFACE_ALT,
                    fg="#111827" if active else theme.TEXT,
                    relief="flat",
                    font=("Segoe UI", 8, "bold"),
                    padx=8,
                    pady=3,
                    cursor="hand2",
                ).pack(side="left", padx=(0, 4))

        if not detail.variants:
            tk.Label(
                self._content,
                text="Esta build no incluye variantes de mods disponibles.",
                bg=theme.BG,
                fg=theme.MUTED,
                font=("Segoe UI", 9),
                pady=12,
            ).pack(anchor="w")
            return

        self._variant_container = tk.Frame(self._content, bg=theme.BG)
        self._variant_container.pack(fill="both", expand=True)
        self._render_variant_contents(detail.variants[self.current_variant_idx])

    def _select_variant(self, idx: int) -> None:
        if self.current_detail is None or idx == self.current_variant_idx:
            return
        self.current_variant_idx = idx
        self.show_build_detail(self.current_detail)

    def _render_variant_contents(self, variant: BuildVariant) -> None:
        for child in self._variant_container.winfo_children():
            child.destroy()

        detail = self.current_detail
        assert detail is not None

        grid_card = tk.Frame(self._variant_container, bg=theme.SURFACE, padx=8, pady=8)
        grid_card.pack(fill="x", pady=(0, 8))

        cap_info = f"Drenaje base neto ~{variant.raw_drain_sum}"
        if self.user_capacity:
            cap_info += f" · Tu cap: {self.user_capacity}/{self.user_capacity}"
        tk.Label(
            grid_card,
            text=f"Vista previa de ranuras ({cap_info})",
            bg=theme.SURFACE,
            fg=theme.MUTED,
            font=("Segoe UI", 8, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 6))

        top_keys, main_keys = ordered_slot_keys(variant)
        if top_keys:
            top_row = tk.Frame(grid_card, bg=theme.SURFACE)
            top_row.pack(pady=(0, 5))
            for idx, key in enumerate(top_keys):
                role = "AURA" if key.startswith("aura") else ("POSTURA" if key.startswith("stance") else "EXILUS")
                self._render_mini_slot(top_row, role, variant.slots.get(key)).pack(
                    side="left", padx=(0 if idx == 0 else 6, 0)
                )

        # Rejilla principal 2 x 4
        matrix = tk.Frame(grid_card, bg=theme.SURFACE)
        matrix.pack(fill="x")
        for col in range(4):
            matrix.columnconfigure(col, weight=1, uniform="slotcol")
        for idx, key in enumerate(main_keys):
            r, c = divmod(idx, 4)
            cell = self._render_mini_slot(matrix, f"#{idx + 1}", variant.slots.get(key))
            cell.grid(row=r, column=c, sticky="nsew", padx=2, pady=2)

        if variant.arcanes:
            arc_row = tk.Frame(grid_card, bg=theme.SURFACE)
            arc_row.pack(pady=(6, 0))
            for idx, arc in enumerate(variant.arcanes):
                arc_box = tk.Frame(arc_row, bg=theme.GOLD, padx=1, pady=1)
                arc_box.pack(side="left", padx=(0 if idx == 0 else 8, 0))
                inner = tk.Frame(arc_box, bg=theme.CARD_BG, padx=8, pady=4)
                inner.pack()
                tk.Label(
                    inner,
                    text=f"ARCANO · R{arc.rank}",
                    bg=theme.CARD_BG,
                    fg=theme.GOLD,
                    font=("Segoe UI", 7, "bold"),
                ).pack()
                tk.Label(
                    inner,
                    text=format_slot_short_name(arc.display_name(self.language), 22),
                    bg=theme.CARD_BG,
                    fg=theme.TEXT,
                    font=("Segoe UI", 8, "bold"),
                ).pack()

        # Lista completa de mods y arcanos para equipar + botón Copiar individual
        list_hdr = tk.Frame(self._variant_container, bg=theme.BG)
        list_hdr.pack(fill="x", pady=(2, 4))
        tk.Label(
            list_hdr,
            text=f"Mods y Arcanos a llevar ({self.language.upper()})",
            bg=theme.BG,
            fg=theme.TEXT,
            font=("Segoe UI", 9, "bold"),
        ).pack(side="left")
        tk.Button(
            list_hdr,
            text="Copiar lista completa",
            command=lambda v=variant: self._copy_all_mods(v),
            bg=theme.SURFACE_ALT,
            fg=theme.GOLD,
            relief="flat",
            font=("Segoe UI", 8),
            padx=8,
            pady=2,
            cursor="hand2",
        ).pack(side="right")

        ordered_entries: list[tuple[str, str, str, str]] = []
        for key in top_keys + main_keys:
            mod = variant.slots.get(key)
            if mod is None:
                continue
            tag = "Aura" if key.startswith("aura") else ("Postura" if key.startswith("stance") else ("Exilus" if key == "exilus" else f"#{int(key.split('-')[1]) + 1}"))
            name = mod.display_name(self.language)
            meta = f"R{mod.rank}/{mod.fusion_limit} · Costo {mod.drain_at_rank}"
            ordered_entries.append((tag, name, meta, name))
        for idx, arc in enumerate(variant.arcanes):
            name = arc.display_name(self.language)
            ordered_entries.append((f"Arcano {idx + 1}", name, f"R{arc.rank}", name))

        for tag, name, meta, copy_val in ordered_entries:
            row = tk.Frame(self._variant_container, bg=theme.CARD_BG, padx=8, pady=4)
            row.pack(fill="x", pady=1)
            tk.Label(
                row,
                text=tag,
                width=9,
                anchor="w",
                bg=theme.CARD_BG,
                fg=theme.GOLD if tag in {"Aura", "Exilus", "Postura"} or "Arcano" in tag else theme.MUTED,
                font=("Segoe UI", 8, "bold"),
            ).pack(side="left")
            tk.Label(
                row,
                text=name,
                bg=theme.CARD_BG,
                fg=theme.TEXT,
                font=("Segoe UI", 9, "bold"),
                anchor="w",
            ).pack(side="left", fill="x", expand=True)
            tk.Label(
                row,
                text=meta,
                bg=theme.CARD_BG,
                fg=theme.MUTED,
                font=("Segoe UI", 8),
            ).pack(side="left", padx=(6, 8))
            tk.Button(
                row,
                text="Copiar",
                command=lambda txt=copy_val: self._copy_text(txt),
                bg=theme.SURFACE_ALT,
                fg=theme.TEXT,
                relief="flat",
                font=("Segoe UI", 7, "bold"),
                padx=7,
                pady=2,
                cursor="hand2",
            ).pack(side="right")

        bind_mousewheel_recursive(self._content, self._canvas)

    def _render_mini_slot(self, parent: tk.Misc, role_label: str, mod: ModSlotEntry | None) -> tk.Frame:
        border = _POLARITY_COLORS.get(mod.polarity, theme.BORDER) if mod else theme.BORDER
        outer = tk.Frame(parent, bg=border, padx=1, pady=1)
        box = tk.Frame(outer, bg=theme.CARD_BG, padx=5, pady=4, width=118, height=44)
        box.pack(fill="both", expand=True)
        box.pack_propagate(False)

        top = tk.Frame(box, bg=theme.CARD_BG)
        top.pack(fill="x")
        tk.Label(
            top,
            text=role_label,
            bg=theme.CARD_BG,
            fg=theme.MUTED,
            font=("Segoe UI", 7, "bold"),
        ).pack(side="left")
        if mod is not None:
            tk.Label(
                top,
                text=f"{mod.drain_at_rank} · R{mod.rank}",
                bg=theme.CARD_BG,
                fg=theme.GOLD,
                font=("Segoe UI", 7, "bold"),
            ).pack(side="right")
            tk.Label(
                box,
                text=format_slot_short_name(mod.display_name(self.language), 17),
                bg=theme.CARD_BG,
                fg=theme.TEXT,
                font=("Segoe UI", 8, "bold"),
                anchor="w",
                wraplength=108,
                justify="left",
            ).pack(fill="x", pady=(2, 0))
        else:
            tk.Label(
                box,
                text="Vacía",
                bg=theme.CARD_BG,
                fg=theme.MUTED,
                font=("Segoe UI", 8),
                anchor="w",
            ).pack(fill="x", pady=(2, 0))
        return outer

    def _render_build_summary_row(self, idx: int, b: BuildSummary) -> None:
        fit = assess_capacity_fit(b.forma_count, self.user_capacity)
        if fit.status == "ok":
            badge_bg, badge_fg = theme.GREEN_BG, theme.GREEN
        elif fit.status == "mid":
            badge_bg, badge_fg = theme.WARN_BG, theme.GOLD
        elif fit.status == "warn":
            badge_bg, badge_fg = theme.DANGER_BG, theme.DANGER_FG
        else:
            badge_bg, badge_fg = theme.SURFACE_ALT, theme.MUTED

        outer = tk.Frame(self._content, bg=theme.BORDER, padx=1, pady=1)
        outer.pack(fill="x", pady=3)
        card = tk.Frame(outer, bg=theme.CARD_BG, padx=10, pady=7, cursor="hand2")
        card.pack(fill="both", expand=True)

        top = tk.Frame(card, bg=theme.CARD_BG)
        top.pack(fill="x")
        title_lbl = tk.Label(
            top,
            text=f"#{idx + 1} · {b.name}",
            bg=theme.CARD_BG,
            fg=theme.GOLD if idx == 0 else theme.TEXT,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
            wraplength=390,
            justify="left",
        )
        title_lbl.pack(side="left", fill="x", expand=True)

        tk.Label(
            top,
            text=fit.label,
            bg=badge_bg,
            fg=badge_fg,
            font=("Segoe UI", 8, "bold"),
            padx=6,
            pady=2,
        ).pack(side="right", padx=(8, 0))

        credit_prefix = "Org" if b.author_is_org else "por"
        meta = tk.Label(
            card,
            text=f"{credit_prefix} {b.author} · Arsenyx · ♥ {b.like_count} · 👁 {b.view_count} · {b.forma_count}F",
            bg=theme.CARD_BG,
            fg=theme.MUTED,
            font=("Segoe UI", 8),
            anchor="w",
        )
        meta.pack(fill="x", pady=(3, 0))

        for widget in (card, top, title_lbl, meta):
            widget.bind("<Button-1>", lambda _e, slug=b.slug: self._open_detail_async(slug))

    def _render_suggestions_fallback(self, suggestions: list[EquipmentItem], raw_text: str) -> None:
        if suggestions:
            tk.Label(
                self._content,
                text="¿Quisiste decir alguno de estos equipos?",
                bg=theme.BG,
                fg=theme.TEXT,
                font=("Segoe UI", 9, "bold"),
                anchor="w",
            ).pack(fill="x", pady=(4, 6))
            for item in suggestions[:6]:
                label = f"{item.display_name(self.language)} ({item.category})"
                tk.Button(
                    self._content,
                    text=label,
                    command=lambda it=item: self._run_lookup_async(it.unique_name),
                    bg=theme.CARD_BG,
                    fg=theme.GOLD,
                    relief="flat",
                    anchor="w",
                    padx=10,
                    pady=5,
                    cursor="hand2",
                ).pack(fill="x", pady=2)
        else:
            tk.Label(
                self._content,
                text="Escribe el nombre arriba (ej. Follie, Bassocyst Coda, Mesa Prime, Torid) y pulsa Buscar.",
                bg=theme.BG,
                fg=theme.MUTED,
                font=("Segoe UI", 9),
                pady=12,
                anchor="w",
                wraplength=540,
                justify="left",
            ).pack(fill="x")

        if raw_text:
            self._render_external_links(raw_text)

    def _render_empty_builds(self, item: EquipmentItem) -> None:
        tk.Label(
            self._content,
            text=f"Aún no hay builds públicas para '{item.display_name(self.language)}' en Arsenyx.",
            bg=theme.BG,
            fg=theme.MUTED,
            font=("Segoe UI", 9),
            pady=10,
            anchor="w",
            wraplength=540,
            justify="left",
        ).pack(fill="x")
        self._render_external_links(item.name_en or item.name_es)

    def _render_external_links(self, search_name: str) -> None:
        row = tk.Frame(self._content, bg=theme.BG, pady=6)
        row.pack(fill="x")
        q = quote(search_name.strip())
        tk.Button(
            row,
            text="Buscar en Arsenyx ↗",
            command=lambda: webbrowser.open(f"https://www.arsenyx.com/builds?q={q}"),
            bg=theme.SURFACE_ALT,
            fg=theme.GOLD,
            relief="flat",
            font=("Segoe UI", 8, "bold"),
            padx=10,
            pady=5,
            cursor="hand2",
        ).pack(side="left", padx=(0, 8))
        tk.Button(
            row,
            text="Abrir Overframe ↗",
            command=lambda: webbrowser.open("https://overframe.gg/items/arsenal/"),
            bg=theme.SURFACE_ALT,
            fg=theme.TEXT,
            relief="flat",
            font=("Segoe UI", 8),
            padx=10,
            pady=5,
            cursor="hand2",
        ).pack(side="left")

    def _clear_content(self) -> None:
        for child in self._content.winfo_children():
            child.destroy()

    def _back_to_top(self) -> None:
        if self.current_match is not None:
            self.show_top_builds(self.current_match, self.current_builds, [], capacity_max=self.user_capacity)

    def _toggle_language(self) -> None:
        self.language = "en" if self.language == "es" else "es"
        self._lang_btn_var.set(f"Mods: {self.language.upper()}")
        if self.current_match is not None and self.current_match.item is not None:
            self._query_var.set(self.current_match.display_name(self.language))
        if self.current_detail is not None:
            idx = self.current_variant_idx
            self.show_build_detail(self.current_detail)
            if idx < len(self.current_detail.variants):
                self._select_variant(idx)
        elif self.current_match is not None:
            self.show_top_builds(self.current_match, self.current_builds, [], capacity_max=self.user_capacity)

    def _on_capacity_changed(self) -> None:
        raw = self._cap_var.get().strip()
        if not raw:
            self.user_capacity = None
        elif raw.isdigit() and int(raw) > 0:
            self.user_capacity = int(raw)
        else:
            self._cap_var.set(str(self.user_capacity) if self.user_capacity else "")
            return
        if self.current_detail is not None:
            self.show_build_detail(self.current_detail)
        elif self.current_match is not None:
            self.show_top_builds(self.current_match, self.current_builds, [], capacity_max=self.user_capacity)

    def _trigger_scan_upgrade(self) -> None:
        if self._on_scan_upgrade_fn is not None:
            self.set_loading("Escaneando pantalla de Mejoras...")
            threading.Thread(target=self._on_scan_upgrade_fn, daemon=True).start()

    def _on_query_key(self, event: tk.Event[Any]) -> None:
        if event.keysym in {"Return", "Tab", "Up", "Down", "Escape"}:
            return
        query = self._query_var.get().strip()
        if len(query) < 2:
            self._suggestions = []
            self._sugg_list.pack_forget()
            return
        try:
            self._suggestions = self._suggest_fn(query)[:6]
        except Exception:
            self._suggestions = []
        self._sugg_list.selection_clear(0, tk.END)
        self._sugg_list.delete(0, tk.END)
        if not self._suggestions:
            self._sugg_list.pack_forget()
            return
        for item in self._suggestions:
            self._sugg_list.insert(tk.END, f"{item.display_name(self.language)} ({item.category})")
        self._sugg_list.pack(fill="x", pady=(6, 0))

    def _on_query_move(self, delta: int) -> str:
        if not self._suggestions or not self._sugg_list.winfo_ismapped():
            return "break"
        sel = self._sugg_list.curselection()
        count = len(self._suggestions)
        nxt = ((int(sel[0]) + delta) % count) if sel else (0 if delta >= 0 else count - 1)
        self._sugg_list.selection_clear(0, tk.END)
        self._sugg_list.selection_set(nxt)
        self._sugg_list.activate(nxt)
        self._sugg_list.see(nxt)
        return "break"

    def _hide_suggestions(self, _event: tk.Event[Any] | None = None) -> str:
        self._sugg_list.pack_forget()
        return "break"

    def _on_query_tab(self, _event: tk.Event[Any]) -> str:
        if self._suggestions:
            self._query_var.set(self._suggestions[0].display_name(self.language))
            self._entry.icursor(tk.END)
        return "break"

    def _on_sugg_pick(self, _event: tk.Event[Any]) -> None:
        sel = self._sugg_list.curselection()
        if not sel:
            return
        idx = int(sel[0])
        if 0 <= idx < len(self._suggestions):
            chosen = self._suggestions[idx]
            self._query_var.set(chosen.display_name(self.language))
            self._sugg_list.pack_forget()
            self._run_lookup_async(chosen.unique_name)

    def _on_query_submit(self, _event: tk.Event[Any] | None = None) -> None:
        sel = self._sugg_list.curselection() if self._sugg_list.winfo_ismapped() else ()
        if sel and 0 <= int(sel[0]) < len(self._suggestions):
            chosen = self._suggestions[int(sel[0])]
            self._query_var.set(chosen.display_name(self.language))
            self._sugg_list.pack_forget()
            self._run_lookup_async(chosen.unique_name)
            return
        query = self._query_var.get().strip()
        if not query:
            return
        self._sugg_list.pack_forget()
        self._run_lookup_async(query)

    def _run_lookup_async(self, query_or_unique: str) -> None:
        self.set_loading(f"Consultando builds en Arsenyx...")

        def worker() -> None:
            try:
                match, builds, sugg = self._lookup_fn(query_or_unique)
                self.after(0, lambda: self.show_top_builds(match, builds, sugg, capacity_max=self.user_capacity))
            except Exception as exc:
                self.after(0, lambda e=exc: self.show_error(str(e)))

        threading.Thread(target=worker, daemon=True).start()

    def _open_detail_async(self, slug: str) -> None:
        self.set_loading("Cargando mods y ranuras de la build...")

        def worker() -> None:
            try:
                detail = self._load_detail_fn(slug)
                self.after(0, lambda d=detail: self.show_build_detail(d))
            except Exception as exc:
                self.after(0, lambda e=exc: self.show_error(str(e)))

        threading.Thread(target=worker, daemon=True).start()

    def _copy_text(self, text: str) -> None:
        root = self.winfo_toplevel()
        root.clipboard_clear()
        root.clipboard_append(text)
        prev = self._banner_var.get()
        self._banner_var.set(f"✓ Copiado al portapapeles: {text}")
        root.after(1500, lambda: self._banner_var.set(prev) if "✓ Copiado" in self._banner_var.get() else None)

    def _copy_all_mods(self, variant: BuildVariant) -> None:
        top_keys, main_keys = ordered_slot_keys(variant)
        names = [variant.slots[k].display_name(self.language) for k in top_keys + main_keys if k in variant.slots]
        names.extend(a.display_name(self.language) for a in variant.arcanes)
        if names:
            self._copy_text(" | ".join(names))
