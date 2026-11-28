"""Ventana principal de escritorio (tablero, buscador e historial)."""

from __future__ import annotations

import os
import queue
import sys
import threading
import tkinter as tk
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from tkinter import ttk
from typing import Any

from PIL import Image

from relicscanner.capture.screen import enable_dpi_awareness
from relicscanner.core.config import AppConfig, RegionConfig
from relicscanner.core.pipeline import SlotScanResult
from relicscanner.ui import theme
from relicscanner.ui.console import format_console_slot
from relicscanner.ui.overlay import PriceOverlay
from relicscanner.ui.settings_dialog import format_tk_keysym_to_hotkey, open_settings_dialog
from relicscanner.ui.theme import create_relic_icon_image, ensure_ico_file


class RelicScannerApp:
    """Interfaz gráfica principal (tablero, buscador, historial y ajustes visuales)."""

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
        icon_path: Path | None = None,
        overlay: PriceOverlay | None = None,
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
        self._icon_path = icon_path
        self.overlay = overlay

        self.auto_enabled = config.auto_detect.enabled
        self._ui_queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._poll_id: str | None = None
        self._settings_win: tk.Toplevel | None = None
        self._search_suggestions: list[str] = []

        enable_dpi_awareness()
        self.root = tk.Tk()
        self.root.title("RelicScanner (Beta)")
        self.root.geometry("700x560")
        self.root.minsize(640, 500)
        self.root.configure(bg=theme.BG)
        theme.apply_window_icon(self.root, icon_path)

        self._status_var = tk.StringVar()
        self._meta_var = tk.StringVar()
        self._auto_btn_var = tk.StringVar()
        self._search_var = tk.StringVar()

        self._build_ui()
        self._refresh_header()
        self.root.protocol("WM_DELETE_WINDOW", self.request_quit)

    def _build_ui(self) -> None:
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TCombobox", fieldbackground=theme.CARD_BG, background=theme.CARD_BG, foreground=theme.TEXT)

        top = tk.Frame(self.root, bg=theme.BG, padx=16, pady=12)
        top.pack(fill="x")

        title_row = tk.Frame(top, bg=theme.BG)
        title_row.pack(fill="x")
        tk.Label(
            title_row,
            text="RelicScanner",
            bg=theme.BG,
            fg=theme.GOLD,
            font=("Segoe UI", 16, "bold"),
        ).pack(side="left")
        tk.Label(
            title_row,
            text="BETA · Pasivo",
            bg=theme.CARD_BG,
            fg=theme.MUTED,
            font=("Segoe UI", 8, "bold"),
            padx=7,
            pady=2,
        ).pack(side="left", padx=(8, 0))

        self._pill_lbl = tk.Label(
            title_row,
            textvariable=self._status_var,
            bg=theme.CARD_BG,
            fg=theme.GREEN,
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=3,
        )
        self._pill_lbl.pack(side="right")

        tk.Label(
            top,
            textvariable=self._meta_var,
            bg=theme.BG,
            fg=theme.MUTED,
            font=("Segoe UI", 9),
            anchor="w",
        ).pack(fill="x", pady=(4, 0))

        tk.Label(
            top,
            text="Consejo: usa Warframe en modo 'Ventana sin bordes' para ver el overlay sobre el juego.",
            bg=theme.BG,
            fg=theme.WARN,
            font=("Segoe UI", 8),
            anchor="w",
        ).pack(fill="x", pady=(2, 0))

        actions = tk.Frame(self.root, bg=theme.BG, padx=16, pady=4)
        actions.pack(fill="x")

        def mk_btn(text: str, cmd: Callable[[], None], accent: bool = False) -> tk.Button:
            return tk.Button(
                actions,
                text=text,
                command=cmd,
                bg=theme.GOLD if accent else theme.CARD_BG,
                fg="#111827" if accent else theme.TEXT,
                activebackground="#F3D37A" if accent else "#263144",
                activeforeground="#111827" if accent else theme.TEXT,
                relief="flat",
                font=("Segoe UI", 9, "bold" if accent else "normal"),
                padx=10,
                pady=6,
                cursor="hand2",
            )

        self._scan_btn = mk_btn("Escanear ahora", self._trigger_scan_async, accent=True)
        self._scan_btn.pack(side="left", padx=(0, 6))
        self._popup_btn = mk_btn("Buscador flotante", self._trigger_overlay_search)
        self._popup_btn.pack(side="left", padx=(0, 6))
        self._auto_btn = tk.Button(
            actions,
            textvariable=self._auto_btn_var,
            command=self._toggle_auto_clicked,
            bg=theme.CARD_BG,
            fg=theme.TEXT,
            activebackground="#263144",
            activeforeground=theme.TEXT,
            relief="flat",
            font=("Segoe UI", 9),
            padx=10,
            pady=6,
            cursor="hand2",
        )
        self._auto_btn.pack(side="left", padx=(0, 6))
        mk_btn("Configuración", self.open_settings_dialog).pack(side="left", padx=(0, 6))
        mk_btn("Carpeta capturas", self._open_captures_folder).pack(side="left")

        search_box = tk.Frame(self.root, bg=theme.CARD_BG, padx=12, pady=10)
        search_box.pack(fill="x", padx=16, pady=(8, 6))

        tk.Label(
            search_box,
            text="Buscar precio por nombre (ES/EN, tolera abreviaturas o errores):",
            bg=theme.CARD_BG,
            fg=theme.TEXT,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 6))

        s_row = tk.Frame(search_box, bg=theme.CARD_BG)
        s_row.pack(fill="x")
        self._search_entry = tk.Entry(
            s_row,
            textvariable=self._search_var,
            bg=theme.BG,
            fg=theme.TEXT,
            insertbackground=theme.GOLD,
            relief="flat",
            font=("Segoe UI", 11),
            bd=6,
        )
        self._search_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self._search_entry.bind("<KeyRelease>", self._on_search_key)
        self._search_entry.bind("<Return>", self._on_search_submit)
        self._search_entry.bind("<Tab>", self._on_search_tab)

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
            selectbackground="#2B394F",
            selectforeground=theme.GOLD,
            relief="flat",
            font=("Segoe UI", 9),
            activestyle="none",
        )
        self._sugg_list.bind("<Double-Button-1>", self._on_sugg_pick)
        self._sugg_list.bind("<Return>", self._on_sugg_pick)

        hist_hdr = tk.Frame(self.root, bg=theme.BG, padx=16)
        hist_hdr.pack(fill="x", pady=(6, 2))
        tk.Label(
            hist_hdr,
            text="Resultados recientes",
            bg=theme.BG,
            fg=theme.TEXT,
            font=("Segoe UI", 10, "bold"),
        ).pack(side="left")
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

        hist_wrap = tk.Frame(self.root, bg=theme.BORDER, padx=1, pady=1)
        hist_wrap.pack(fill="both", expand=True, padx=16, pady=(0, 10))
        self._log_text = tk.Text(
            hist_wrap,
            bg=theme.CARD_BG,
            fg=theme.TEXT,
            relief="flat",
            font=("Consolas", 9),
            state="disabled",
            wrap="word",
            padx=10,
            pady=8,
        )
        self._log_text.pack(fill="both", expand=True)
        self._log_text.tag_configure("header", foreground=theme.GOLD, font=("Consolas", 9, "bold"))
        self._log_text.tag_configure("best", foreground=theme.GREEN, font=("Consolas", 9, "bold"))
        self._log_text.tag_configure("muted", foreground=theme.MUTED)

        footer = tk.Frame(self.root, bg=theme.BG, padx=16, pady=8)
        footer.pack(fill="x")
        self._foot_lbl = tk.Label(
            footer,
            text="",
            bg=theme.BG,
            fg=theme.MUTED,
            font=("Segoe UI", 8),
            anchor="w",
        )
        self._foot_lbl.pack(side="left", fill="x", expand=True)

        tk.Button(
            footer,
            text="Minimizar",
            command=self.root.iconify,
            bg=theme.CARD_BG,
            fg=theme.TEXT,
            relief="flat",
            font=("Segoe UI", 8),
            padx=8,
            pady=4,
            cursor="hand2",
        ).pack(side="right", padx=(6, 0))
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

    def _ready_footer_text(self) -> str:
        search_hint = f" o {self.cfg.search_hotkey} para buscar" if self.cfg.search_hotkey else ""
        return f"Listo. Usa {self.cfg.hotkey} para escanear{search_hint} desde el juego."

    def _refresh_header(self) -> None:
        if self.auto_enabled:
            self._status_var.set("Auto-detección ACTIVA")
            self._pill_lbl.configure(fg=theme.GREEN)
            self._auto_btn_var.set("Pausar auto")
        else:
            self._status_var.set("Auto-detección PAUSADA")
            self._pill_lbl.configure(fg=theme.WARN)
            self._auto_btn_var.set("Reanudar auto")

        search_lbl = self.cfg.search_hotkey or "desactivado"
        self._meta_var.set(
            f"Monitor: {self.cfg.monitor} · Jugadores: {self.cfg.players} · "
            f"Idioma: {self.cfg.language} · OCR: {self.ocr_name} · "
            f"Escanear: {self.cfg.hotkey} · Buscar: {search_lbl}"
        )
        self._scan_btn.configure(text=f"Escanear ({self.cfg.hotkey})")
        self._popup_btn.configure(text=f"Buscador ({search_lbl})")
        self._foot_lbl.configure(text=self._ready_footer_text())

    def _trigger_scan_async(self) -> None:
        self._foot_lbl.configure(text="Escaneando pantalla...")
        threading.Thread(target=self._on_manual_scan, daemon=True).start()

    def _trigger_overlay_search(self) -> None:
        if self.overlay is not None:
            self.overlay.open_search()

    def _toggle_auto_clicked(self) -> None:
        self.auto_enabled = self._on_toggle_auto(not self.auto_enabled)
        self._refresh_header()

    def _open_captures_folder(self) -> None:
        self.cfg.captures_dir.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(str(self.cfg.captures_dir))  # type: ignore[attr-defined]

    def _on_search_key(self, event: tk.Event[Any]) -> None:
        if event.keysym in {"Return", "Tab", "Up", "Down", "Escape"}:
            return
        query = self._search_var.get().strip()
        if not query:
            self._search_suggestions = []
            self._sugg_list.pack_forget()
            return
        self._search_suggestions = self._suggest_fn(query)[:5]
        self._sugg_list.delete(0, tk.END)
        if not self._search_suggestions:
            self._sugg_list.pack_forget()
            return
        for name in self._search_suggestions:
            self._sugg_list.insert(tk.END, name)
        self._sugg_list.pack(fill="x", pady=(6, 0))

    def _on_search_tab(self, _event: tk.Event[Any]) -> str:
        if self._search_suggestions:
            self._search_var.set(self._search_suggestions[0])
            self._search_entry.icursor(tk.END)
        return "break"

    def _on_sugg_pick(self, _event: tk.Event[Any]) -> None:
        sel = self._sugg_list.curselection()
        if not sel:
            return
        idx = int(sel[0])
        if 0 <= idx < len(self._search_suggestions):
            chosen = self._search_suggestions[idx]
            self._search_var.set(chosen)
            self._sugg_list.pack_forget()
            self._run_search_async(chosen)

    def _on_search_submit(self, _event: tk.Event[Any] | None = None) -> None:
        sel = self._sugg_list.curselection()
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
            outcome = self._on_search_query(query)
            if isinstance(outcome, tuple):
                slots, suggestions = outcome
            else:
                slots, suggestions = outcome, []
            self.post_results(f"busqueda: {query}", slots, suggestions=suggestions)

        threading.Thread(target=worker, daemon=True).start()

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
    ) -> None:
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

        ts = datetime.now().strftime("%H:%M:%S")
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
        self._log_text.insert("1.0", f"[{ts}] [{source}]\n", "header")
        self._log_text.configure(state="disabled")
        self._foot_lbl.configure(text=f"Última actualización ({ts}): {source}")

    # --- Thread-safe API ---

    def post_results(
        self,
        source: str,
        slots: list[SlotScanResult],
        suggestions: list[str] | None = None,
    ) -> None:
        self._ui_queue.put(("results", (source, slots, suggestions or [])))

    def post_status(self, text: str) -> None:
        self._ui_queue.put(("status", text))

    def request_quit(self) -> None:
        self._ui_queue.put(("quit", None))

    def _poll_ui_queue(self) -> None:
        self._poll_id = None
        try:
            while True:
                kind, payload = self._ui_queue.get_nowait()
                if kind == "quit":
                    self._on_quit()
                    if self.overlay is not None:
                        self.overlay.stop()
                    self.root.quit()
                    return
                if kind == "results":
                    src, slots, suggestions = payload
                    self._append_results_to_log(src, slots, suggestions=suggestions)
                elif kind == "status":
                    self._foot_lbl.configure(text=str(payload))
        except queue.Empty:
            pass
        self._poll_id = self.root.after(60, self._poll_ui_queue)

    def open_settings_dialog(self) -> None:
        def handle_save(new_cfg: AppConfig) -> None:
            self._on_apply_config(new_cfg)
            self.cfg = new_cfg
            self.auto_enabled = new_cfg.auto_detect.enabled
            self._refresh_header()

        self._settings_win = open_settings_dialog(
            parent=self.root,
            cfg=self.cfg,
            monitors=self.monitors,
            on_capture_preview=self._on_capture_preview,
            on_save=handle_save,
            icon_path=self._icon_path,
            existing_win=self._settings_win,
        )

    def run(self) -> None:
        if self.overlay is not None:
            self.overlay.start()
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
            if self.overlay is not None:
                self.overlay.stop()
            try:
                self.root.destroy()
            except tk.TclError:
                pass
