"""Ventana principal de escritorio rediseñada con pestañas Panel y Configuración."""

from __future__ import annotations

import os
import queue
import sys
import threading
import tkinter as tk
import webbrowser
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from tkinter import ttk
from typing import Any

from PIL import Image

from relicscanner import __version__
from relicscanner.capture.screen import enable_dpi_awareness
from relicscanner.core.config import AppConfig, RegionConfig
from relicscanner.core.pipeline import SlotScanResult
from relicscanner.core.updater import (
    ReleaseInfo,
    check_for_updates,
    download_installer,
    launch_installer,
)
from relicscanner.ocr.preprocess import WARFRAME_UI_THEMES
from relicscanner.ui import theme
from relicscanner.ui.builds_hud import BuildsHudOverlay
from relicscanner.ui.builds_view import BuildsBrowserPanel
from relicscanner.ui.console import format_console_slot
from relicscanner.ui.overlay import OverlayRow, PriceOverlay, format_overlay_rows
from relicscanner.ui.settings_dialog import SettingsForm, format_tk_keysym_to_hotkey
from relicscanner.ui.theme import create_relic_icon_image, ensure_ico_file

_SEARCH_PLACEHOLDER = "Buscar parte Prime, plano o mod (ej. lav chas, hydroid)..."


class RelicScannerApp:
    """Interfaz principal con pestañas Panel y Configuración, tarjetas visuales y tema UI."""

    def __init__(
        self,
        config: AppConfig,
        monitors: list[dict[str, int]],
        ocr_name: str,
        suggest_fn: Callable[[str], list[str]],
        on_manual_scan: Callable[[], None],
        on_search_query: Callable[[str], tuple[list[SlotScanResult], list[str]] | list[SlotScanResult]],
        on_toggle_auto: Callable[[bool], bool],
        on_apply_config: Callable[[AppConfig], None],
        on_capture_preview: Callable[[int, RegionConfig], Image.Image],
        on_quit: Callable[[], None],
        on_change_ui_theme: Callable[[str], None] | None = None,
        on_test_overlay: Callable[[], None] | None = None,
        on_hide_to_tray: Callable[[], None] | None = None,
        icon_path: Path | None = None,
        overlay: PriceOverlay | None = None,
        builds_popup: BuildsHudOverlay | None = None,
        builds_suggest_fn: Callable[[str], list[Any]] | None = None,
        builds_lookup_fn: Callable[[str], Any] | None = None,
        builds_detail_fn: Callable[[str], Any] | None = None,
        builds_scan_fn: Callable[[], Any] | None = None,
        builds_variants_fn: Callable[[Any], list[Any]] | None = None,
    ) -> None:
        self.cfg = config
        self.monitors = monitors
        self.ocr_name = ocr_name
        self._suggest_fn = suggest_fn
        self._on_manual_scan = on_manual_scan
        self._on_search_query = on_search_query
        self._on_toggle_auto = on_toggle_auto
        self._on_apply_config = on_apply_config
        self._on_capture_preview = on_capture_preview
        self._on_quit = on_quit
        self._on_change_ui_theme = on_change_ui_theme
        self._on_test_overlay = on_test_overlay
        self._on_hide_to_tray = on_hide_to_tray
        self._icon_path = icon_path
        self.overlay = overlay
        self.builds_popup = builds_popup
        self._builds_suggest_fn = builds_suggest_fn
        self._builds_lookup_fn = builds_lookup_fn
        self._builds_detail_fn = builds_detail_fn
        self._builds_scan_fn = builds_scan_fn
        self._builds_variants_fn = builds_variants_fn
        self._builds_panel: BuildsBrowserPanel | None = None

        self.auto_enabled = config.auto_detect.enabled
        self.has_tray = False
        self._notified_tray = False
        self._ui_queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._poll_id: str | None = None
        self._available_release: ReleaseInfo | None = None
        self._update_busy = False
        self._pending_installer: Path | None = None
        self._search_suggestions: list[str] = []
        self._last_slots: list[SlotScanResult] = []
        self._placeholder_active = True
        self._active_tab = "panel"

        enable_dpi_awareness()
        self.root = tk.Tk()
        self.root.title("TennoLens (Beta)")
        self.root.geometry("760x660")
        self.root.minsize(680, 580)
        self.root.configure(bg=theme.BG)
        theme.apply_window_icon(self.root, icon_path)
        theme.apply_dark_titlebar(self.root)

        self._status_var = tk.StringVar()
        self._meta_var = tk.StringVar()
        self._theme_combo_var = tk.StringVar()
        self._cards_meta_var = tk.StringVar(value="Sin escaneos todavía")
        self._search_var = tk.StringVar()

        self._build_ui()
        self._refresh_header()
        self._render_cards([])
        self.root.protocol("WM_DELETE_WINDOW", self._handle_close_button)

    def _build_ui(self) -> None:
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        self.root.option_add("*TCombobox*Listbox*Background", theme.SURFACE)
        self.root.option_add("*TCombobox*Listbox*Foreground", theme.TEXT)
        self.root.option_add("*TCombobox*Listbox*selectBackground", theme.SURFACE_ACTIVE)
        self.root.option_add("*TCombobox*Listbox*selectForeground", theme.GOLD)
        style.configure(
            "TCombobox",
            fieldbackground=theme.SURFACE_ALT,
            background=theme.SURFACE_ALT,
            foreground=theme.TEXT,
            arrowcolor=theme.GOLD,
            bordercolor=theme.BORDER,
            darkcolor=theme.SURFACE_ALT,
            lightcolor=theme.SURFACE_ALT,
            padding=4,
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", theme.SURFACE_ALT)],
            foreground=[("readonly", theme.TEXT)],
            bordercolor=[("focus", theme.GOLD), ("readonly", theme.BORDER)],
            selectbackground=[("readonly", theme.SURFACE_ACTIVE)],
            selectforeground=[("readonly", theme.TEXT)],
        )

        # Cabecera principal + estado vivo
        top = tk.Frame(self.root, bg=theme.SURFACE, padx=18, pady=12)
        top.pack(fill="x")

        title_row = tk.Frame(top, bg=theme.SURFACE)
        title_row.pack(fill="x")
        tk.Label(
            title_row, text="TennoLens", bg=theme.SURFACE, fg=theme.GOLD, font=("Segoe UI", 16, "bold")
        ).pack(side="left")
        tk.Label(
            title_row,
            text=f"v{__version__}",
            bg=theme.SURFACE_ALT,
            fg=theme.MUTED,
            font=("Segoe UI", 8, "bold"),
            padx=8,
            pady=2,
        ).pack(side="left", padx=(8, 0))
        self._check_upd_btn = tk.Button(
            title_row,
            text="Buscar act.",
            command=lambda: self._check_updates_async(manual=True),
            bg=theme.SURFACE_ALT,
            fg=theme.MUTED,
            activebackground=theme.SURFACE_ACTIVE,
            activeforeground=theme.GOLD,
            relief="flat",
            font=("Segoe UI", 8, "bold"),
            padx=8,
            pady=2,
            cursor="hand2",
        )
        self._check_upd_btn.pack(side="left", padx=(6, 0))

        self._pill_btn = tk.Button(
            title_row,
            textvariable=self._status_var,
            command=self._toggle_auto_clicked,
            bg=theme.GREEN_BG,
            fg=theme.GREEN,
            activebackground=theme.SURFACE_ACTIVE,
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=4,
            cursor="hand2",
        )
        self._pill_btn.pack(side="right")

        tk.Label(
            top, textvariable=self._meta_var, bg=theme.SURFACE, fg=theme.MUTED, font=("Segoe UI", 9), anchor="w"
        ).pack(fill="x", pady=(4, 0))

        # Barra de pestañas
        nav = tk.Frame(self.root, bg=theme.SURFACE, padx=18)
        nav.pack(fill="x")
        self._tab_btns: dict[str, tk.Button] = {}
        tabs: list[tuple[str, str]] = [("panel", "Panel")]
        if self._builds_lookup_fn is not None and self._builds_detail_fn is not None:
            tabs.append(("builds", "Builds"))
        tabs.append(("settings", "Configuración"))
        for tab_id, label in tabs:
            btn = tk.Button(
                nav,
                text=label,
                command=lambda t=tab_id: self._switch_tab(t),
                relief="flat",
                font=("Segoe UI", 10, "bold"),
                padx=14,
                pady=6,
                cursor="hand2",
            )
            btn.pack(side="left", padx=(0, 6))
            self._tab_btns[tab_id] = btn

        tk.Label(
            nav,
            text="Requiere Warframe en 'Ventana sin bordes'",
            bg=theme.SURFACE,
            fg=theme.WARN,
            font=("Segoe UI", 8),
        ).pack(side="right", pady=4)

        tk.Frame(self.root, bg=theme.BORDER, height=1).pack(fill="x")

        # Banner discreto de actualización disponible (oculto hasta detectar nueva versión)
        self._update_bar = tk.Frame(self.root, bg=theme.SURFACE_ALT, padx=16, pady=6)
        self._update_lbl = tk.Label(
            self._update_bar,
            text="",
            bg=theme.SURFACE_ALT,
            fg=theme.GOLD,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        )
        self._update_lbl.pack(side="left", fill="x", expand=True)
        self._update_notes_btn = tk.Button(
            self._update_bar,
            text="Notas",
            command=self._show_release_notes,
            bg=theme.SURFACE,
            fg=theme.TEXT,
            relief="flat",
            font=("Segoe UI", 8),
            padx=8,
            pady=2,
            cursor="hand2",
        )
        self._update_notes_btn.pack(side="left", padx=(0, 6))
        self._update_action_btn = tk.Button(
            self._update_bar,
            text="Actualizar",
            command=self._apply_update_clicked,
            bg=theme.GOLD,
            fg="#111827",
            relief="flat",
            font=("Segoe UI", 8, "bold"),
            padx=10,
            pady=2,
            cursor="hand2",
        )
        self._update_action_btn.pack(side="left", padx=(0, 4))
        tk.Button(
            self._update_bar,
            text="×",
            command=self._update_bar.pack_forget,
            bg=theme.SURFACE_ALT,
            fg=theme.MUTED,
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            padx=4,
            pady=0,
            cursor="hand2",
        ).pack(side="left")

        # Contenedor de pestañas
        self._pages_wrap = tk.Frame(self.root, bg=theme.BG)
        self._pages_wrap.pack(fill="both", expand=True)

        self._panel_page = tk.Frame(self._pages_wrap, bg=theme.BG)
        self._builds_page = tk.Frame(self._pages_wrap, bg=theme.BG)
        self._settings_page = tk.Frame(self._pages_wrap, bg=theme.BG)
        self._build_panel_tab(self._panel_page)

        if self._builds_lookup_fn is not None and self._builds_detail_fn is not None:
            self._builds_panel = BuildsBrowserPanel(
                self._builds_page,
                suggest_equipment_fn=self._builds_suggest_fn or (lambda _q: []),
                lookup_builds_fn=self._builds_lookup_fn,
                load_detail_fn=self._builds_detail_fn,
                on_scan_upgrade_fn=self._trigger_builds_scan_for_tab if self._builds_scan_fn is not None else None,
                variants_fn=self._builds_variants_fn,
                initial_language=self.cfg.builds_language,
                scan_hotkey_label=self.cfg.builds_hotkey or "—",
            )
            self._builds_panel.pack(fill="both", expand=True)

        self._settings_form = SettingsForm(
            self._settings_page,
            cfg=self.cfg,
            monitors=self.monitors,
            on_capture_preview=self._on_capture_preview,
            on_save=self._handle_settings_saved,
        )
        self._settings_form.pack(fill="both", expand=True)

        self._switch_tab("panel")

        # Pie fijo
        tk.Frame(self.root, bg=theme.BORDER, height=1).pack(fill="x")
        footer = tk.Frame(self.root, bg=theme.SURFACE, padx=16, pady=8)
        footer.pack(fill="x")
        self._foot_lbl = tk.Label(
            footer, text="", bg=theme.SURFACE, fg=theme.MUTED, font=("Segoe UI", 8), anchor="w"
        )
        self._foot_lbl.pack(side="left", fill="x", expand=True)

        self._tray_btn = tk.Button(
            footer,
            text="Minimizar",
            command=self.hide_to_tray,
            bg=theme.SURFACE_ALT,
            fg=theme.TEXT,
            relief="flat",
            font=("Segoe UI", 8),
            padx=8,
            pady=4,
            cursor="hand2",
        )
        if not self.has_tray:
            self._tray_btn.pack(side="right", padx=(6, 0))
        tk.Button(
            footer,
            text="Salir",
            command=self.request_quit,
            bg=theme.DANGER_BG,
            fg=theme.DANGER_FG,
            relief="flat",
            font=("Segoe UI", 8, "bold"),
            padx=10,
            pady=4,
            cursor="hand2",
        ).pack(side="right")

    def _build_panel_tab(self, parent: tk.Frame) -> None:
        actions = tk.Frame(parent, bg=theme.SURFACE, padx=16, pady=9)
        actions.pack(fill="x")
        tk.Frame(parent, bg=theme.BORDER, height=1).pack(fill="x", pady=(0, 8))

        self._scan_btn = tk.Button(
            actions,
            text="Escanear",
            command=self._trigger_scan_async,
            bg=theme.GOLD,
            fg="#111827",
            activebackground="#F3D37A",
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            padx=12,
            pady=5,
            cursor="hand2",
        )
        self._scan_btn.pack(side="left", padx=(0, 6))

        self._popup_btn = tk.Button(
            actions,
            text="Buscador",
            command=self._trigger_overlay_search,
            bg=theme.SURFACE_ALT,
            fg=theme.TEXT,
            activebackground=theme.SURFACE_ACTIVE,
            relief="flat",
            font=("Segoe UI", 9),
            padx=10,
            pady=5,
            cursor="hand2",
        )
        self._popup_btn.pack(side="left", padx=(0, 6))

        tk.Button(
            actions,
            text="Probar Overlay",
            command=self._trigger_test_overlay,
            bg=theme.SURFACE_ALT,
            fg=theme.GOLD,
            activebackground=theme.SURFACE_ACTIVE,
            relief="flat",
            font=("Segoe UI", 9),
            padx=10,
            pady=5,
            cursor="hand2",
        ).pack(side="left", padx=(0, 12))

        theme_wrap = tk.Frame(actions, bg=theme.SURFACE)
        theme_wrap.pack(side="right")
        tk.Label(
            theme_wrap, text="Tema UI:", bg=theme.SURFACE, fg=theme.MUTED, font=("Segoe UI", 8, "bold")
        ).pack(side="left", padx=(0, 6))
        theme_labels = [WARFRAME_UI_THEMES[k][0] for k in WARFRAME_UI_THEMES]
        theme_combo = ttk.Combobox(
            theme_wrap,
            textvariable=self._theme_combo_var,
            values=theme_labels,
            state="readonly",
            width=22,
        )
        theme_combo.pack(side="left")
        theme_combo.bind("<<ComboboxSelected>>", self._on_inline_theme_selected)

        # Buscador rápido integrado
        search_box = tk.Frame(parent, bg=theme.SURFACE, padx=12, pady=10)
        search_box.pack(fill="x", padx=16, pady=(0, 8))

        s_row = tk.Frame(search_box, bg=theme.SURFACE)
        s_row.pack(fill="x")
        self._search_entry = tk.Entry(
            s_row,
            textvariable=self._search_var,
            bg=theme.BG,
            fg=theme.MUTED,
            insertbackground=theme.GOLD,
            relief="flat",
            font=("Segoe UI", 10),
            bd=6,
        )
        self._search_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self._set_search_placeholder()
        self._search_entry.bind("<FocusIn>", self._clear_search_placeholder)
        self._search_entry.bind("<FocusOut>", self._restore_search_placeholder)
        self._search_entry.bind("<KeyRelease>", self._on_search_key)
        self._search_entry.bind("<Return>", self._on_search_submit)
        self._search_entry.bind("<Tab>", self._on_search_tab)
        self._search_entry.bind("<Down>", lambda _e: self._on_search_move(1))
        self._search_entry.bind("<Up>", lambda _e: self._on_search_move(-1))
        self._search_entry.bind("<Escape>", self._hide_search_suggestions)

        tk.Button(
            s_row,
            text="Consultar",
            command=self._on_search_submit,
            bg=theme.GOLD,
            fg="#111827",
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            padx=12,
            pady=6,
            cursor="hand2",
        ).pack(side="right")

        self._sugg_list = tk.Listbox(
            search_box,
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

        # Sección visual de tarjetas del último escaneo
        cards_hdr = tk.Frame(parent, bg=theme.BG, padx=16)
        cards_hdr.pack(fill="x", pady=(2, 4))
        tk.Label(
            cards_hdr, text="Último resultado", bg=theme.BG, fg=theme.TEXT, font=("Segoe UI", 10, "bold")
        ).pack(side="left")
        tk.Label(
            cards_hdr, textvariable=self._cards_meta_var, bg=theme.BG, fg=theme.MUTED, font=("Segoe UI", 8)
        ).pack(side="left", padx=(8, 0))

        self._copy_btn = tk.Button(
            cards_hdr,
            text="Copiar resumen",
            command=self._copy_summary,
            bg=theme.SURFACE_ALT,
            fg=theme.TEXT,
            relief="flat",
            font=("Segoe UI", 8),
            padx=8,
            pady=3,
            cursor="hand2",
        )
        self._copy_btn.pack(side="right")

        self._cards_row = tk.Frame(parent, bg=theme.BG, padx=16)
        self._cards_row.pack(fill="x", pady=(0, 8))

        # Historial compacto
        hist_hdr = tk.Frame(parent, bg=theme.BG, padx=16)
        hist_hdr.pack(fill="x", pady=(2, 2))
        tk.Label(
            hist_hdr, text="Historial de sesión", bg=theme.BG, fg=theme.MUTED, font=("Segoe UI", 9, "bold")
        ).pack(side="left")
        tk.Button(
            hist_hdr,
            text="Abrir capturas",
            command=self._open_captures_folder,
            bg=theme.BG,
            fg=theme.MUTED,
            relief="flat",
            font=("Segoe UI", 8),
            cursor="hand2",
        ).pack(side="right", padx=(8, 0))
        tk.Button(
            hist_hdr,
            text="Limpiar",
            command=self._clear_history,
            bg=theme.BG,
            fg=theme.MUTED,
            relief="flat",
            font=("Segoe UI", 8),
            cursor="hand2",
        ).pack(side="right")

        hist_wrap = tk.Frame(parent, bg=theme.BORDER, padx=1, pady=1)
        hist_wrap.pack(fill="both", expand=True, padx=16, pady=(0, 10))
        self._log_text = tk.Text(
            hist_wrap,
            bg=theme.SURFACE,
            fg=theme.TEXT,
            relief="flat",
            font=("Consolas", 9),
            state="disabled",
            wrap="word",
            padx=10,
            pady=8,
            height=6,
        )
        self._log_text.pack(fill="both", expand=True)
        self._log_text.tag_configure("header", foreground=theme.GOLD, font=("Consolas", 9, "bold"))
        self._log_text.tag_configure("best", foreground=theme.GREEN, font=("Consolas", 9, "bold"))
        self._log_text.tag_configure("muted", foreground=theme.MUTED)

    def _switch_tab(self, tab_id: str) -> None:
        if self._active_tab == "settings" and tab_id != "settings":
            self._settings_form.cancel_active_hotkey_capture()
        self._active_tab = tab_id
        self._panel_page.pack_forget()
        self._builds_page.pack_forget()
        self._settings_page.pack_forget()
        if tab_id == "panel":
            self._panel_page.pack(fill="both", expand=True)
        elif tab_id == "builds" and self._builds_panel is not None:
            self._builds_page.pack(fill="both", expand=True)
        else:
            self._settings_form.load_from_config(self.cfg)
            self._settings_page.pack(fill="both", expand=True)

        for key, btn in self._tab_btns.items():
            if key == tab_id:
                btn.configure(bg=theme.BG, fg=theme.GOLD)
            else:
                btn.configure(bg=theme.SURFACE, fg=theme.MUTED)

    def _set_search_placeholder(self) -> None:
        self._placeholder_active = True
        self._search_var.set(_SEARCH_PLACEHOLDER)
        self._search_entry.configure(fg=theme.MUTED)

    def _clear_search_placeholder(self, _event: tk.Event[Any] | None = None) -> None:
        if self._placeholder_active:
            self._placeholder_active = False
            self._search_var.set("")
            self._search_entry.configure(fg=theme.TEXT)

    def _restore_search_placeholder(self, _event: tk.Event[Any] | None = None) -> None:
        if not self._search_var.get().strip():
            self._set_search_placeholder()

    def _ready_footer_text(self) -> str:
        search_hint = f" · {self.cfg.search_hotkey} buscar" if self.cfg.search_hotkey else ""
        builds_hint = f" · {self.cfg.builds_hotkey} builds" if self.cfg.builds_hotkey else ""
        tray_hint = " · Cerrar (X) oculta en bandeja" if self.has_tray else ""
        return f"Listo. {self.cfg.hotkey} escanear{search_hint}{builds_hint}{tray_hint}."

    def _trigger_builds_scan_for_tab(self) -> None:
        if self._builds_scan_fn is None or self._builds_panel is None:
            return
        try:
            scan, builds, sugg = self._builds_scan_fn()
            self.root.after(0, lambda: self._builds_panel.apply_scan_result(scan, builds, sugg) if self._builds_panel else None)
        except Exception as exc:
            self.root.after(0, lambda e=exc: self._builds_panel.show_error(str(e)) if self._builds_panel else None)

    def _refresh_header(self) -> None:
        if self.auto_enabled:
            self._status_var.set("● Auto-detección ACTIVA")
            self._pill_btn.configure(bg=theme.GREEN_BG, fg=theme.GREEN)
        else:
            self._status_var.set("● Auto-detección PAUSADA")
            self._pill_btn.configure(bg=theme.WARN_BG, fg=theme.WARN)

        theme_key = self.cfg.ui_theme if self.cfg.ui_theme in WARFRAME_UI_THEMES else "auto"
        theme_label = WARFRAME_UI_THEMES[theme_key][0]
        self._theme_combo_var.set(theme_label)
        search_lbl = self.cfg.search_hotkey or "desactivado"
        self._meta_var.set(
            f"Monitor {self.cfg.monitor} · Jugadores: {self.cfg.players} · "
            f"Idioma: {self.cfg.language} · Tema: {theme_label} · OCR: {self.ocr_name}"
        )
        self._scan_btn.configure(text=f"Escanear ({self.cfg.hotkey})")
        self._popup_btn.configure(text=f"Buscador ({search_lbl})")
        self._foot_lbl.configure(text=self._ready_footer_text())
        if self.has_tray:
            if self._tray_btn.winfo_manager():
                self._tray_btn.pack_forget()
        elif not self._tray_btn.winfo_manager():
            self._tray_btn.pack(side="right", padx=(6, 0))

    def _on_inline_theme_selected(self, _event: tk.Event[Any]) -> None:
        label = self._theme_combo_var.get()
        chosen_key = "auto"
        for key, (lbl, _) in WARFRAME_UI_THEMES.items():
            if lbl == label:
                chosen_key = key
                break
        if chosen_key == self.cfg.ui_theme:
            return
        if self._on_change_ui_theme is not None:
            self._on_change_ui_theme(chosen_key)
        from dataclasses import replace

        self.cfg = replace(self.cfg, ui_theme=chosen_key)
        self._settings_form.load_from_config(self.cfg)
        self._refresh_header()
        self._foot_lbl.configure(text=f"Paleta UI cambiada a: {label}")

    def _trigger_scan_async(self) -> None:
        self._foot_lbl.configure(text="Escaneando pantalla...")
        threading.Thread(target=self._on_manual_scan, daemon=True).start()

    def _trigger_overlay_search(self) -> None:
        if self.overlay is not None:
            self.overlay.open_search()

    def _trigger_test_overlay(self) -> None:
        if self._on_test_overlay is not None:
            self._on_test_overlay()
            self._foot_lbl.configure(text="Mostrando vista de prueba en el overlay...")

    def _toggle_auto_clicked(self) -> None:
        self.auto_enabled = self._on_toggle_auto(not self.auto_enabled)
        self._refresh_header()

    def _open_captures_folder(self) -> None:
        self.cfg.captures_dir.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(str(self.cfg.captures_dir))  # type: ignore[attr-defined]

    def _on_search_key(self, event: tk.Event[Any]) -> None:
        if self._placeholder_active or event.keysym in {"Return", "Tab", "Up", "Down", "Escape"}:
            return
        query = self._search_var.get().strip()
        if not query:
            self._search_suggestions = []
            self._sugg_list.pack_forget()
            return
        self._search_suggestions = self._suggest_fn(query)[:5]
        self._sugg_list.selection_clear(0, tk.END)
        self._sugg_list.delete(0, tk.END)
        if not self._search_suggestions:
            self._sugg_list.pack_forget()
            return
        for name in self._search_suggestions:
            self._sugg_list.insert(tk.END, name)
        self._sugg_list.pack(fill="x", pady=(6, 0))

    def _on_search_tab(self, _event: tk.Event[Any]) -> str:
        if self._search_suggestions:
            self._clear_search_placeholder()
            self._search_var.set(self._search_suggestions[0])
            self._search_entry.icursor(tk.END)
        return "break"

    def _on_search_move(self, delta: int) -> str:
        if not self._search_suggestions or not self._sugg_list.winfo_ismapped():
            return "break"
        sel = self._sugg_list.curselection()
        count = len(self._search_suggestions)
        if sel:
            nxt = (int(sel[0]) + delta) % count
        else:
            nxt = 0 if delta >= 0 else count - 1
        self._sugg_list.selection_clear(0, tk.END)
        self._sugg_list.selection_set(nxt)
        self._sugg_list.activate(nxt)
        self._sugg_list.see(nxt)
        return "break"

    def _hide_search_suggestions(self, _event: tk.Event[Any] | None = None) -> str:
        self._sugg_list.pack_forget()
        return "break"

    def _on_sugg_pick(self, _event: tk.Event[Any]) -> None:
        sel = self._sugg_list.curselection()
        if not sel:
            return
        idx = int(sel[0])
        if 0 <= idx < len(self._search_suggestions):
            chosen = self._search_suggestions[idx]
            self._clear_search_placeholder()
            self._search_var.set(chosen)
            self._sugg_list.pack_forget()
            self._run_search_async(chosen)

    def _on_search_submit(self, _event: tk.Event[Any] | None = None) -> None:
        if self._placeholder_active:
            return
        sel = self._sugg_list.curselection() if self._sugg_list.winfo_ismapped() else ()
        if sel and 0 <= int(sel[0]) < len(self._search_suggestions):
            query = self._search_suggestions[int(sel[0])]
            self._search_var.set(query)
        else:
            query = self._search_var.get().strip()
        if not query:
            return
        self._sugg_list.pack_forget()
        self._run_search_async(query)

    def _run_search_async(self, query: str) -> None:
        self._foot_lbl.configure(text=f"Consultando '{query}' en warframe.market...")

        def worker() -> None:
            try:
                outcome = self._on_search_query(query)
                if isinstance(outcome, tuple):
                    slots, suggestions = outcome
                else:
                    slots, suggestions = outcome, []
                self.post_results(f"busqueda: {query}", slots, suggestions=suggestions)
            except Exception as exc:
                self.post_status(f"Error al consultar '{query}': {exc}")

        threading.Thread(target=worker, daemon=True).start()

    def _render_cards(self, slots: list[SlotScanResult]) -> None:
        for child in self._cards_row.winfo_children():
            child.destroy()

        if not slots:
            empty = tk.Frame(self._cards_row, bg=theme.SURFACE, padx=14, pady=18)
            empty.pack(fill="x")
            tk.Label(
                empty,
                text="Pulsa F10, usa 'Escanear' o espera la pantalla de recompensas de reliquia (auto 4 Hz).",
                bg=theme.SURFACE,
                fg=theme.MUTED,
                font=("Segoe UI", 9),
            ).pack(anchor="center")
            return

        rows: list[OverlayRow] = format_overlay_rows(slots, price_mode=self.cfg.market.price_mode)
        for idx, row in enumerate(rows):
            if row.kind == "best":
                border_col, badge_txt, fg_price = theme.GOLD, "MEJOR", theme.GOLD
            elif row.kind == "uncertain":
                border_col, badge_txt, fg_price = theme.UNCERTAIN, "DUDOSO", theme.UNCERTAIN
            elif row.kind == "muted":
                border_col, badge_txt, fg_price = theme.BORDER, "—", theme.MUTED
            else:
                border_col, badge_txt, fg_price = theme.BORDER, f"#{idx + 1}", theme.TEXT

            outer = tk.Frame(self._cards_row, bg=border_col, padx=1, pady=1)
            outer.pack(side="left", fill="both", expand=True, padx=(0 if idx == 0 else 6, 0))
            card = tk.Frame(outer, bg=theme.CARD_BG, padx=10, pady=8)
            card.pack(fill="both", expand=True)

            hdr = tk.Frame(card, bg=theme.CARD_BG)
            hdr.pack(fill="x")
            tk.Label(
                hdr,
                text=badge_txt,
                bg=theme.SURFACE_ALT,
                fg=border_col if row.highlight or row.kind == "uncertain" else theme.MUTED,
                font=("Segoe UI", 7, "bold"),
                padx=5,
                pady=1,
            ).pack(side="left")
            if row.ducats_text:
                tk.Label(
                    hdr, text=row.ducats_text, bg=theme.CARD_BG, fg=theme.DUCAT, font=("Segoe UI", 8, "bold")
                ).pack(side="right")

            tk.Label(
                card,
                text=row.name,
                bg=theme.CARD_BG,
                fg=theme.GOLD if row.highlight else theme.TEXT,
                font=("Segoe UI", 9, "bold" if row.highlight else "normal"),
                wraplength=150,
                justify="left",
                anchor="w",
            ).pack(fill="x", pady=(6, 4))

            has_orders = len(rows) == 1 and bool(row.sell_line or row.buy_line)
            if has_orders:
                tk.Label(
                    card,
                    text=row.price_text,
                    bg=theme.CARD_BG,
                    fg=fg_price,
                    font=("Segoe UI", 10, "bold"),
                    anchor="w",
                ).pack(fill="x", side="top", pady=(0, 6))
                tk.Label(
                    card,
                    text=f"Vendedores (act.): {row.sell_line or 'sin ofertas'}",
                    bg=theme.CARD_BG,
                    fg=theme.GREEN if row.sell_line else theme.MUTED,
                    font=("Segoe UI", 8),
                    anchor="w",
                ).pack(fill="x", side="top", pady=(0, 2))
                tk.Label(
                    card,
                    text=f"Compradores (act.): {row.buy_line or 'sin ofertas'}",
                    bg=theme.CARD_BG,
                    fg="#38BDF8" if row.buy_line else theme.MUTED,
                    font=("Segoe UI", 8),
                    anchor="w",
                ).pack(fill="x", side="top")
            else:
                tk.Label(
                    card,
                    text=row.price_text,
                    bg=theme.CARD_BG,
                    fg=fg_price,
                    font=("Segoe UI", 10, "bold"),
                    anchor="w",
                ).pack(fill="x", side="bottom")

    def _copy_summary(self) -> None:
        if not self._last_slots:
            return
        rows = format_overlay_rows(self._last_slots, price_mode=self.cfg.market.price_mode)
        summary = " | ".join(
            f"{r.name}: {r.price_text}" + (f" ({r.ducats_text})" if r.ducats_text else "")
            for r in rows
        )
        self.root.clipboard_clear()
        self.root.clipboard_append(summary)
        self._copy_btn.configure(text="✓ Copiado", fg=theme.GREEN)
        self.root.after(1600, lambda: self._copy_btn.configure(text="Copiar resumen", fg=theme.TEXT))

    def _clear_history(self) -> None:
        self._log_text.configure(state="normal")
        self._log_text.delete("1.0", tk.END)
        self._log_text.configure(state="disabled")

    def _slot_tag(self, slot: SlotScanResult, best_val: int) -> str | None:
        if slot.match.status in {"unrecognized", "non_tradable"}:
            return "muted"
        p = slot.price
        if p is not None and p.status == "ok" and best_val > 0:
            val = p.min_platinum if self.cfg.market.price_mode == "min" else (p.typical_platinum or p.min_platinum)
            if val == best_val:
                return "best"
        return None

    def _append_results_to_log(
        self,
        source: str,
        slots: list[SlotScanResult],
        suggestions: list[str] | None = None,
        duration_ms: float | None = None,
    ) -> None:
        self._last_slots = list(slots)
        self._render_cards(slots)
        ts = datetime.now().strftime("%H:%M:%S")
        ms_txt = f" · {duration_ms:.0f} ms" if duration_ms is not None else ""
        self._cards_meta_var.set(f"{source} ({ts}{ms_txt})")

        values = []
        for s in slots:
            if s.price is not None and s.price.status == "ok":
                val = (
                    s.price.min_platinum
                    if self.cfg.market.price_mode == "min"
                    else (s.price.typical_platinum or s.price.min_platinum)
                )
                if val is not None:
                    values.append(val)
        best_val = max(values) if values else 0

        self._log_text.configure(state="normal")
        self._log_text.insert("1.0", "\n")
        if suggestions:
            self._log_text.insert("1.0", f"  Sugerencias: {', '.join(suggestions[:5])}\n", "muted")
        for slot in reversed(slots):
            line = format_console_slot(slot, price_mode=self.cfg.market.price_mode)
            tag = self._slot_tag(slot, best_val)
            if tag:
                self._log_text.insert("1.0", f"{line}\n", tag)
            else:
                self._log_text.insert("1.0", f"{line}\n")
        self._log_text.insert("1.0", f"[{ts}] [{source}{ms_txt}]\n", "header")
        self._log_text.configure(state="disabled")
        self._foot_lbl.configure(text=f"Última actualización ({ts}): {source}{ms_txt}")

    def _handle_settings_saved(self, new_cfg: AppConfig) -> None:
        self._on_apply_config(new_cfg)
        self.cfg = new_cfg
        self.auto_enabled = new_cfg.auto_detect.enabled
        if self._builds_panel is not None:
            self._builds_panel.update_hotkey_label(new_cfg.builds_hotkey or "—")
        self._refresh_header()

    def open_settings_dialog(self) -> None:
        self._switch_tab("settings")

    def _check_updates_async(self, manual: bool = False) -> None:
        if self._update_busy:
            return
        if manual:
            self._foot_lbl.configure(text=f"Buscando actualizaciones (actual: v{__version__})...")

        def worker() -> None:
            try:
                rel = check_for_updates()
                if rel is not None:
                    self._ui_queue.put(("update_found", rel))
                elif manual:
                    self._ui_queue.put(("status", f"Estás al día (v{__version__})."))
            except Exception as exc:
                if manual:
                    self._ui_queue.put(("status", f"No se pudo comprobar actualizaciones: {exc}"))

        threading.Thread(target=worker, daemon=True).start()

    def _show_update_banner(self, release: ReleaseInfo) -> None:
        self._available_release = release
        can_self_install = bool(getattr(sys, "frozen", False) and release.asset_url)
        btn_txt = "Descargar e instalar" if can_self_install else "Abrir descarga ↗"
        self._update_lbl.configure(text=f"Nueva versión disponible: v{release.version}")
        self._update_action_btn.configure(text=btn_txt, state="normal")
        if not self._update_bar.winfo_manager():
            self._update_bar.pack(fill="x", before=self._pages_wrap)
        self._foot_lbl.configure(text=f"Actualización v{release.version} disponible en GitHub Releases.")

    def _show_release_notes(self) -> None:
        rel = self._available_release
        if rel is None:
            return
        win = tk.Toplevel(self.root)
        win.title(f"Novedades · {rel.title}")
        win.geometry("500x360")
        win.configure(bg=theme.BG)
        theme.apply_window_icon(win, self._icon_path)
        theme.apply_dark_titlebar(win)

        tk.Label(
            win,
            text=f"{rel.title} ({rel.tag_name})",
            bg=theme.BG,
            fg=theme.GOLD,
            font=("Segoe UI", 11, "bold"),
            anchor="w",
            padx=14,
            pady=10,
        ).pack(fill="x")

        txt = tk.Text(
            win,
            bg=theme.SURFACE,
            fg=theme.TEXT,
            relief="flat",
            wrap="word",
            font=("Segoe UI", 9),
            padx=10,
            pady=8,
        )
        txt.pack(fill="both", expand=True, padx=14, pady=(0, 10))
        txt.insert("1.0", rel.body or "Sin notas adicionales.")
        txt.configure(state="disabled")

        row = tk.Frame(win, bg=theme.BG, padx=14, pady=8)
        row.pack(fill="x")
        tk.Button(
            row,
            text="Abrir en GitHub ↗",
            command=lambda url=rel.html_url: webbrowser.open(url),
            bg=theme.SURFACE_ALT,
            fg=theme.GOLD,
            relief="flat",
            font=("Segoe UI", 9),
            padx=10,
            pady=4,
            cursor="hand2",
        ).pack(side="left")
        tk.Button(
            row,
            text="Cerrar",
            command=win.destroy,
            bg=theme.SURFACE_ALT,
            fg=theme.TEXT,
            relief="flat",
            font=("Segoe UI", 9),
            padx=10,
            pady=4,
            cursor="hand2",
        ).pack(side="right")

    def _apply_update_clicked(self) -> None:
        rel = self._available_release
        if rel is None or self._update_busy:
            return
        if not (getattr(sys, "frozen", False) and rel.asset_url):
            webbrowser.open(rel.html_url)
            return

        self._update_busy = True
        self._update_lbl.configure(text=f"Descargando v{rel.version}...")
        self._update_action_btn.configure(state="disabled", text="Descargando...")

        def on_prog(done: int, total: int) -> None:
            pct = f" {int(done * 100 / total)}%" if total > 0 else f" {done // 1024} KB"
            self._ui_queue.put(("update_progress", f"Descargando v{rel.version}...{pct}"))

        def worker() -> None:
            try:
                installer = download_installer(rel, on_progress=on_prog)
                self._pending_installer = installer
                self._ui_queue.put(("update_progress", "Reiniciando para actualizar..."))
                self.request_quit()
            except Exception as exc:
                self._ui_queue.put(("update_error", str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    # --- Thread-safe API ---

    def post_update_available(self, release: ReleaseInfo) -> None:
        self._ui_queue.put(("update_found", release))

    def post_results(
        self,
        source: str,
        slots: list[SlotScanResult],
        suggestions: list[str] | None = None,
        duration_ms: float | None = None,
    ) -> None:
        self._ui_queue.put(("results", (source, slots, suggestions or [], duration_ms)))

    def post_status(self, text: str) -> None:
        self._ui_queue.put(("status", text))

    def show_window(self) -> None:
        self._ui_queue.put(("show", None))

    def hide_to_tray(self) -> None:
        if self.has_tray:
            self.root.withdraw()
            if not self._notified_tray:
                self._notified_tray = True
                if self._on_hide_to_tray is not None:
                    self._on_hide_to_tray()
        else:
            self.root.iconify()

    def _handle_close_button(self) -> None:
        if self.has_tray:
            self.hide_to_tray()
        else:
            self.request_quit()

    def post_auto_state(self, enabled: bool) -> None:
        self._ui_queue.put(("auto", enabled))

    def request_quit(self) -> None:
        self._ui_queue.put(("quit", None))

    def _poll_ui_queue(self) -> None:
        self._poll_id = None
        try:
            while True:
                kind, payload = self._ui_queue.get_nowait()
                if kind == "quit":
                    self._on_quit()
                    if self.builds_popup is not None:
                        self.builds_popup.stop()
                    if self.overlay is not None:
                        self.overlay.stop()
                    self.root.quit()
                    return
                if kind == "show":
                    self.root.deiconify()
                    self.root.lift()
                    self.root.focus_force()
                elif kind == "auto":
                    self.auto_enabled = bool(payload)
                    self._refresh_header()
                elif kind == "results":
                    src, slots, suggestions, dur_ms = payload
                    self._append_results_to_log(src, slots, suggestions=suggestions, duration_ms=dur_ms)
                elif kind == "status":
                    self._foot_lbl.configure(text=str(payload))
                elif kind == "update_found":
                    self._show_update_banner(payload)
                elif kind == "update_progress":
                    msg = str(payload)
                    self._update_lbl.configure(text=msg)
                    self._foot_lbl.configure(text=msg)
                elif kind == "update_error":
                    self._update_busy = False
                    self._update_action_btn.configure(state="normal", text="Reintentar")
                    self._foot_lbl.configure(text=f"Error al actualizar: {payload}")
        except queue.Empty:
            pass
        self._poll_id = self.root.after(60, self._poll_ui_queue)

    def run(self) -> None:
        if self.overlay is not None:
            self.overlay.start()
        if self.builds_popup is not None:
            self.builds_popup.start()
        self._poll_id = self.root.after(60, self._poll_ui_queue)
        try:
            self.root.mainloop()
        finally:
            if self._poll_id is not None:
                try:
                    self.root.after_cancel(self._poll_id)
                except tk.TclError:
                    pass
                self._poll_id = None
            if self.builds_popup is not None:
                self.builds_popup.stop()
            if self.overlay is not None:
                self.overlay.stop()
            try:
                self.root.destroy()
            except tk.TclError:
                pass
            if self._pending_installer is not None:
                try:
                    self._on_quit()
                except Exception:
                    pass
                launch_installer(self._pending_installer)
                self._pending_installer = None
