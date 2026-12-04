"""Panel visual de configuración, captura de atajos y vista previa de encuadre."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Any

from PIL import Image, ImageTk

from relicscanner.capture.hotkey import parse_hotkey
from relicscanner.core.config import (
    AppConfig,
    AutoDetectConfig,
    OverlayConfig,
    RegionConfig,
)
from relicscanner.ocr.preprocess import WARFRAME_UI_THEMES
from relicscanner.ui import theme
from relicscanner.ui.theme import SlimScrollbar, bind_mousewheel_recursive


def format_tk_keysym_to_hotkey(event: tk.Event[Any]) -> str | None:
    """Convierte un evento <KeyPress> de Tkinter a especificación compatible con parse_hotkey."""
    keysym = str(getattr(event, "keysym", "") or "")
    upper = keysym.upper()
    if upper in {
        "CONTROL_L", "CONTROL_R", "SHIFT_L", "SHIFT_R", "ALT_L", "ALT_R",
        "SUPER_L", "SUPER_R", "WIN_L", "WIN_R", "CAPS_LOCK", "ESCAPE",
    }:
        return None

    state = int(getattr(event, "state", 0) or 0)
    mods: list[str] = []
    if state & 0x0004:
        mods.append("Ctrl")
    if state & 0x0001:
        mods.append("Shift")
    if state & 0x0008 or state & 0x20000:
        mods.append("Alt")

    aliases = {
        "PRIOR": "PageUp",
        "NEXT": "PageDown",
        "PRINT": "PrintScreen",
    }
    key_name = aliases.get(upper, upper)
    spec = "+".join([*mods, key_name])
    try:
        _, _, label = parse_hotkey(spec)
    except ValueError:
        return None
    return label


class SettingsForm(tk.Frame):
    """Formulario de configuración reutilizable dentro de pestaña o ventana modal."""

    def __init__(
        self,
        parent: tk.Misc,
        cfg: AppConfig,
        monitors: list[dict[str, int]],
        on_capture_preview: Callable[[int, RegionConfig], Image.Image],
        on_save: Callable[[AppConfig], None],
        on_cancel: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(parent, bg=theme.BG, padx=16, pady=10)
        self._cfg = cfg
        self._monitors = monitors
        self._on_capture_preview = on_capture_preview
        self._on_save = on_save
        self._on_cancel = on_cancel
        self._photo_ref: ImageTk.PhotoImage | None = None

        self._theme_keys = list(WARFRAME_UI_THEMES.keys())
        self._theme_labels = [WARFRAME_UI_THEMES[k][0] for k in self._theme_keys]
        self._mon_options = [
            f"{idx}: {m['width']}x{m['height']}"
            for idx, m in enumerate(monitors)
            if idx >= 1
        ] or ["1: Principal"]

        self._mon_var = tk.StringVar()
        self._lang_var = tk.StringVar()
        self._theme_var = tk.StringVar()
        self._players_var = tk.StringVar()
        self._price_mode_var = tk.StringVar()
        self._corner_var = tk.StringVar()
        self._seconds_var = tk.StringVar()
        self._auto_var = tk.BooleanVar()
        self._cooldown_var = tk.StringVar()
        self._auto_updates_var = tk.BooleanVar()
        self._hotkey_var = tk.StringVar()
        self._search_hk_var = tk.StringVar()
        self._builds_hk_var = tk.StringVar()
        self._builds_lang_var = tk.StringVar()
        self._reg_left = tk.StringVar()
        self._reg_top = tk.StringVar()
        self._reg_right = tk.StringVar()
        self._reg_bottom = tk.StringVar()
        self._save_msg_var = tk.StringVar()
        self._active_hk_cancel: Callable[[], None] | None = None

        self._build_widgets()
        self.load_from_config(cfg)

    def cancel_active_hotkey_capture(self) -> None:
        if self._active_hk_cancel is not None:
            self._active_hk_cancel()

    def load_from_config(self, cfg: AppConfig) -> None:
        self.cancel_active_hotkey_capture()
        self._cfg = cfg
        mon_idx = max(0, min(len(self._mon_options) - 1, cfg.monitor - 1))
        self._mon_var.set(self._mon_options[mon_idx])
        self._lang_var.set(cfg.language)
        theme_key = cfg.ui_theme if cfg.ui_theme in WARFRAME_UI_THEMES else "auto"
        self._theme_var.set(WARFRAME_UI_THEMES[theme_key][0])
        self._players_var.set(str(cfg.players))
        self._price_mode_var.set(cfg.market.price_mode)
        self._corner_var.set(cfg.overlay.corner)
        self._seconds_var.set(str(cfg.overlay.seconds))
        self._auto_var.set(cfg.auto_detect.enabled)
        self._cooldown_var.set(f"{cfg.auto_detect.cooldown_s:g}")
        self._auto_updates_var.set(bool(getattr(cfg, "auto_check_updates", True)))
        self._hotkey_var.set(cfg.hotkey)
        self._search_hk_var.set(cfg.search_hotkey)
        self._builds_hk_var.set(cfg.builds_hotkey)
        self._builds_lang_var.set(cfg.builds_language)
        self._reg_left.set(f"{cfg.region.left:.3f}")
        self._reg_top.set(f"{cfg.region.top:.3f}")
        self._reg_right.set(f"{cfg.region.right:.3f}")
        self._reg_bottom.set(f"{cfg.region.bottom:.3f}")

    def _build_widgets(self) -> None:
        scroll_wrap = tk.Frame(self, bg=theme.BG)
        scroll_wrap.pack(fill="both", expand=True)

        canvas = tk.Canvas(scroll_wrap, bg=theme.BG, highlightthickness=0)
        vbar = SlimScrollbar(scroll_wrap, orient="vertical", command=canvas.yview, thickness=6)
        canvas.configure(yscrollcommand=vbar.set)
        vbar.pack(side="right", fill="y", padx=(4, 0))
        canvas.pack(side="left", fill="both", expand=True)

        form = tk.Frame(canvas, bg=theme.BG, padx=2, pady=2)
        win_id = canvas.create_window((0, 0), window=form, anchor="nw")
        form.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win_id, width=e.width))

        form.columnconfigure(1, weight=1)
        form.columnconfigure(3, weight=1)

        def add_field(r: int, c: int, label: str, widget: tk.Widget) -> None:
            tk.Label(
                form, text=label, bg=theme.BG, fg=theme.MUTED, font=("Segoe UI", 9), anchor="w"
            ).grid(row=r, column=c * 2, sticky="w", pady=4, padx=(8 if c else 0, 6))
            widget.grid(row=r, column=c * 2 + 1, sticky="ew", pady=4, padx=(0, 8 if c == 0 else 0))

        add_field(0, 0, "Monitor:", ttk.Combobox(form, textvariable=self._mon_var, values=self._mon_options, state="readonly"))
        add_field(0, 1, "Idioma:", ttk.Combobox(form, textvariable=self._lang_var, values=["auto", "es", "en"], state="readonly"))
        add_field(1, 0, "Tema UI Warframe:", ttk.Combobox(form, textvariable=self._theme_var, values=self._theme_labels, state="readonly"))
        add_field(1, 1, "Jugadores:", ttk.Combobox(form, textvariable=self._players_var, values=["auto", "1", "2", "3", "4"], state="readonly"))
        add_field(2, 0, "Precio mostrado:", ttk.Combobox(form, textvariable=self._price_mode_var, values=["realistic", "min"], state="readonly"))
        add_field(2, 1, "Esquina (1p):", ttk.Combobox(form, textvariable=self._corner_var, values=["top-right", "top-left", "bottom-right", "bottom-left"], state="readonly"))
        add_field(3, 0, "Duración overlay (s):", tk.Spinbox(form, from_=3, to=30, textvariable=self._seconds_var, bg=theme.CARD_BG, fg=theme.TEXT, relief="flat"))
        add_field(3, 1, "Cooldown auto (s):", tk.Spinbox(form, from_=0, to=60, textvariable=self._cooldown_var, bg=theme.CARD_BG, fg=theme.TEXT, relief="flat"))

        add_field(
            4,
            0,
            "Auto-detección:",
            tk.Checkbutton(
                form,
                text="Activa (4 Hz)",
                variable=self._auto_var,
                bg=theme.BG,
                fg=theme.TEXT,
                selectcolor=theme.CARD_BG,
                activebackground=theme.BG,
                activeforeground=theme.TEXT,
                anchor="w",
            ),
        )
        add_field(
            4,
            1,
            "Actualizaciones:",
            tk.Checkbutton(
                form,
                text="Buscar al iniciar",
                variable=self._auto_updates_var,
                bg=theme.BG,
                fg=theme.TEXT,
                selectcolor=theme.CARD_BG,
                activebackground=theme.BG,
                activeforeground=theme.TEXT,
                anchor="w",
            ),
        )

        def make_hotkey_picker(target_var: tk.StringVar) -> tk.Frame:
            fr = tk.Frame(form, bg=theme.BG)
            tk.Entry(fr, textvariable=target_var, bg=theme.CARD_BG, fg=theme.GOLD, relief="flat", width=12).pack(side="left", fill="x", expand=True)
            btn = tk.Button(fr, text="Tecla...", bg=theme.SURFACE_ALT, fg=theme.TEXT, relief="flat", padx=7, cursor="hand2")
            btn.pack(side="right", padx=(5, 0))

            def start_capture() -> None:
                if self._active_hk_cancel is not None:
                    self._active_hk_cancel()
                top = self.winfo_toplevel()
                btn.configure(text="Pulsa (Esc)...", fg=theme.GOLD)

                def cancel_capture(_e: Any = None) -> None:
                    btn.configure(text="Tecla...", fg=theme.TEXT)
                    top.unbind("<KeyPress>")
                    top.unbind("<FocusOut>")
                    if self._active_hk_cancel is cancel_capture:
                        self._active_hk_cancel = None

                def on_key(event: tk.Event[Any]) -> str:
                    if str(getattr(event, "keysym", "")).upper() == "ESCAPE":
                        cancel_capture()
                        return "break"
                    spec = format_tk_keysym_to_hotkey(event)
                    if spec is not None:
                        target_var.set(spec)
                        cancel_capture()
                    return "break"

                self._active_hk_cancel = cancel_capture
                top.bind("<KeyPress>", on_key)
                top.bind("<FocusOut>", cancel_capture)

            btn.configure(command=start_capture)
            return fr

        add_field(5, 0, "Atajo escanear:", make_hotkey_picker(self._hotkey_var))
        add_field(5, 1, "Atajo buscador:", make_hotkey_picker(self._search_hk_var))
        add_field(6, 0, "Atajo builds:", make_hotkey_picker(self._builds_hk_var))
        add_field(6, 1, "Idioma mods builds:", ttk.Combobox(form, textvariable=self._builds_lang_var, values=["es", "en"], state="readonly"))

        reg_frame = tk.LabelFrame(
            form,
            text=" Encuadre de nombres (fracciones 0.0–1.0) ",
            bg=theme.BG,
            fg=theme.GOLD,
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=8,
        )
        reg_frame.grid(row=7, column=0, columnspan=4, sticky="ew", pady=(10, 6))

        for col_idx, (lbl, var) in enumerate(
            [("Izq:", self._reg_left), ("Arr:", self._reg_top), ("Der:", self._reg_right), ("Abj:", self._reg_bottom)]
        ):
            tk.Label(reg_frame, text=lbl, bg=theme.BG, fg=theme.MUTED, font=("Segoe UI", 8)).grid(row=0, column=col_idx * 2, padx=(0, 3))
            tk.Entry(reg_frame, textvariable=var, width=8, bg=theme.CARD_BG, fg=theme.TEXT, relief="flat").grid(row=0, column=col_idx * 2 + 1, padx=(0, 10))

        preview_lbl = tk.Label(
            reg_frame,
            text="Pulsa 'Probar encuadre' para ver lo que recorta TennoLens en el monitor elegido.",
            bg=theme.CARD_BG,
            fg=theme.MUTED,
            font=("Segoe UI", 8),
            height=4,
        )
        preview_lbl.grid(row=1, column=0, columnspan=8, sticky="ew", pady=(8, 6))

        def test_preview() -> None:
            try:
                m_idx = int(self._mon_var.get().split(":", 1)[0])
                region = RegionConfig(
                    left=float(self._reg_left.get()),
                    top=float(self._reg_top.get()),
                    right=float(self._reg_right.get()),
                    bottom=float(self._reg_bottom.get()),
                )
                shot = self._on_capture_preview(m_idx, region)
                thumb = shot.copy()
                thumb.thumbnail((560, 76))
                self._photo_ref = ImageTk.PhotoImage(thumb)
                preview_lbl.configure(image=self._photo_ref, text="", height=0)
            except Exception as exc:
                messagebox.showerror("Encuadre inválido", str(exc), parent=self.winfo_toplevel())

        tk.Button(
            reg_frame,
            text="Probar encuadre",
            command=test_preview,
            bg=theme.SURFACE_ALT,
            fg=theme.GOLD,
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
        ).grid(row=2, column=0, columnspan=8, sticky="e")

        bind_mousewheel_recursive(form, canvas)

        tk.Frame(self, bg=theme.BORDER, height=1).pack(fill="x", pady=(6, 0))
        btns = tk.Frame(self, bg=theme.BG)
        btns.pack(fill="x", pady=(8, 0))

        tk.Label(
            btns, textvariable=self._save_msg_var, bg=theme.BG, fg=theme.GREEN, font=("Segoe UI", 9, "bold")
        ).pack(side="left")

        def reset_defaults() -> None:
            defaults = AppConfig(
                captures_dir=self._cfg.captures_dir,
                cache_dir=self._cfg.cache_dir,
            )
            self.load_from_config(defaults)
            self._save_msg_var.set("Valores por defecto cargados (pulsa Guardar para aplicar)")

        def save_changes() -> None:
            try:
                m_idx = int(self._mon_var.get().split(":", 1)[0])
                players_raw: int | str = "auto" if self._players_var.get() == "auto" else int(self._players_var.get())
                hk_val = self._hotkey_var.get().strip()
                shk_val = self._search_hk_var.get().strip()
                bhk_val = self._builds_hk_var.get().strip()
                parse_hotkey(hk_val)
                if shk_val:
                    parse_hotkey(shk_val)
                if bhk_val:
                    parse_hotkey(bhk_val)

                selected_label = self._theme_var.get()
                theme_key = "auto"
                for key, (lbl, _) in WARFRAME_UI_THEMES.items():
                    if lbl == selected_label:
                        theme_key = key
                        break

                new_cfg = replace(
                    self._cfg,
                    hotkey=hk_val,
                    search_hotkey=shk_val,
                    builds_hotkey=bhk_val,
                    monitor=m_idx,
                    players=players_raw,
                    language=self._lang_var.get(),
                    builds_language=self._builds_lang_var.get() or "es",
                    auto_check_updates=bool(self._auto_updates_var.get()),
                    ui_theme=theme_key,
                    region=RegionConfig(
                        left=float(self._reg_left.get()),
                        top=float(self._reg_top.get()),
                        right=float(self._reg_right.get()),
                        bottom=float(self._reg_bottom.get()),
                    ),
                    market=replace(self._cfg.market, price_mode=self._price_mode_var.get()),
                    overlay=OverlayConfig(
                        corner=self._corner_var.get(),
                        seconds=int(self._seconds_var.get()),
                    ),
                    auto_detect=AutoDetectConfig(
                        enabled=bool(self._auto_var.get()),
                        poll_hz=self._cfg.auto_detect.poll_hz,
                        cooldown_s=float(self._cooldown_var.get()),
                        consecutive_hits=self._cfg.auto_detect.consecutive_hits,
                        settle_delay_s=self._cfg.auto_detect.settle_delay_s,
                    ),
                )
                self._on_save(new_cfg)
                self._cfg = new_cfg
                self._save_msg_var.set("✓ Configuración guardada y aplicada")
            except Exception as exc:
                messagebox.showerror("Configuración inválida", str(exc), parent=self.winfo_toplevel())

        tk.Button(
            btns,
            text="Guardar y aplicar",
            command=save_changes,
            bg=theme.GOLD,
            fg="#111827",
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            padx=14,
            pady=6,
            cursor="hand2",
        ).pack(side="right")
        tk.Button(
            btns,
            text="Restaurar",
            command=reset_defaults,
            bg=theme.SURFACE_ALT,
            fg=theme.TEXT,
            relief="flat",
            padx=10,
            pady=6,
            cursor="hand2",
        ).pack(side="right", padx=(0, 8))
        if self._on_cancel is not None:
            tk.Button(
                btns,
                text="Cancelar",
                command=self._on_cancel,
                bg=theme.CARD_BG,
                fg=theme.MUTED,
                relief="flat",
                padx=10,
                pady=6,
                cursor="hand2",
            ).pack(side="right", padx=(0, 8))


def open_settings_dialog(
    parent: tk.Misc,
    cfg: AppConfig,
    monitors: list[dict[str, int]],
    on_capture_preview: Callable[[int, RegionConfig], Image.Image],
    on_save: Callable[[AppConfig], None],
    icon_path: Path | None = None,
    existing_win: tk.Toplevel | None = None,
) -> tk.Toplevel:
    """Wrapper modal por compatibilidad para abrir SettingsForm en ventana separada."""
    if existing_win is not None and existing_win.winfo_exists():
        existing_win.lift()
        existing_win.focus_force()
        return existing_win

    win = tk.Toplevel(parent)
    win.title("Configuración — TennoLens")
    win.geometry("620x520")
    win.configure(bg=theme.BG)
    win.transient(parent)
    theme.apply_window_icon(win, icon_path)
    theme.apply_dark_titlebar(win)

    form = SettingsForm(
        win,
        cfg=cfg,
        monitors=monitors,
        on_capture_preview=on_capture_preview,
        on_save=lambda new_cfg: (on_save(new_cfg), win.destroy()),
        on_cancel=win.destroy,
    )
    form.pack(fill="both", expand=True)
    return win
