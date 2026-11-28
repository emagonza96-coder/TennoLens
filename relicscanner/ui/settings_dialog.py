"""Diálogo visual de configuración, captura de atajos y vista previa de encuadre."""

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
from relicscanner.ui import theme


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


def open_settings_dialog(
    parent: tk.Misc,
    cfg: AppConfig,
    monitors: list[dict[str, int]],
    on_capture_preview: Callable[[int, RegionConfig], Image.Image],
    on_save: Callable[[AppConfig], None],
    icon_path: Path | None = None,
    existing_win: tk.Toplevel | None = None,
) -> tk.Toplevel:
    """Abre (o trae al frente) la ventana modal de ajustes visuales."""
    if existing_win is not None and existing_win.winfo_exists():
        existing_win.lift()
        existing_win.focus_force()
        return existing_win

    win = tk.Toplevel(parent)
    win.title("Configuración — RelicScanner")
    win.geometry("540x610")
    win.configure(bg=theme.BG)
    win.transient(parent)
    theme.apply_window_icon(win, icon_path)

    body = tk.Frame(win, bg=theme.BG, padx=18, pady=14)
    body.pack(fill="both", expand=True)

    mon_options = [
        f"{idx}: {m['width']}x{m['height']}"
        for idx, m in enumerate(monitors)
        if idx >= 1
    ] or ["1: Principal"]
    mon_idx = max(0, min(len(mon_options) - 1, cfg.monitor - 1))

    mon_var = tk.StringVar(value=mon_options[mon_idx])
    lang_var = tk.StringVar(value=cfg.language)
    players_var = tk.StringVar(value=str(cfg.players))
    price_mode_var = tk.StringVar(value=cfg.market.price_mode)
    corner_var = tk.StringVar(value=cfg.overlay.corner)
    seconds_var = tk.StringVar(value=str(cfg.overlay.seconds))
    auto_var = tk.BooleanVar(value=cfg.auto_detect.enabled)
    cooldown_var = tk.StringVar(value=f"{cfg.auto_detect.cooldown_s:g}")
    hotkey_var = tk.StringVar(value=cfg.hotkey)
    search_hk_var = tk.StringVar(value=cfg.search_hotkey)

    reg_left = tk.StringVar(value=f"{cfg.region.left:.3f}")
    reg_top = tk.StringVar(value=f"{cfg.region.top:.3f}")
    reg_right = tk.StringVar(value=f"{cfg.region.right:.3f}")
    reg_bottom = tk.StringVar(value=f"{cfg.region.bottom:.3f}")

    def add_row(row_idx: int, label: str, widget: tk.Widget) -> None:
        tk.Label(
            body, text=label, bg=theme.BG, fg=theme.TEXT, font=("Segoe UI", 9), anchor="w"
        ).grid(row=row_idx, column=0, sticky="w", pady=5)
        widget.grid(row=row_idx, column=1, sticky="ew", pady=5, padx=(12, 0))

    body.columnconfigure(1, weight=1)

    add_row(0, "Monitor:", ttk.Combobox(body, textvariable=mon_var, values=mon_options, state="readonly"))
    add_row(1, "Idioma OCR / ítems:", ttk.Combobox(body, textvariable=lang_var, values=["auto", "es", "en"], state="readonly"))
    add_row(2, "Jugadores:", ttk.Combobox(body, textvariable=players_var, values=["auto", "1", "2", "3", "4"], state="readonly"))
    add_row(3, "Precio mostrado:", ttk.Combobox(body, textvariable=price_mode_var, values=["realistic", "min"], state="readonly"))
    add_row(4, "Esquina overlay (1p):", ttk.Combobox(body, textvariable=corner_var, values=["top-right", "top-left", "bottom-right", "bottom-left"], state="readonly"))
    add_row(5, "Duración overlay (seg):", tk.Spinbox(body, from_=3, to=30, textvariable=seconds_var, bg=theme.CARD_BG, fg=theme.TEXT, relief="flat"))
    add_row(6, "Auto-detección (4 Hz):", tk.Checkbutton(body, text="Activada", variable=auto_var, bg=theme.BG, fg=theme.TEXT, selectcolor=theme.CARD_BG, activebackground=theme.BG, activeforeground=theme.TEXT))
    add_row(7, "Enfriamiento auto (seg):", tk.Spinbox(body, from_=0, to=60, textvariable=cooldown_var, bg=theme.CARD_BG, fg=theme.TEXT, relief="flat"))

    def make_hotkey_picker(target_var: tk.StringVar) -> tk.Frame:
        fr = tk.Frame(body, bg=theme.BG)
        tk.Entry(fr, textvariable=target_var, bg=theme.CARD_BG, fg=theme.GOLD, relief="flat", width=16).pack(side="left", fill="x", expand=True)
        btn = tk.Button(fr, text="Pulsa tecla...", bg=theme.CARD_BG, fg=theme.TEXT, relief="flat", padx=8, cursor="hand2")
        btn.pack(side="right", padx=(6, 0))

        def start_capture() -> None:
            btn.configure(text="Escuchando...", fg=theme.GOLD)

            def on_key(event: tk.Event[Any]) -> str:
                spec = format_tk_keysym_to_hotkey(event)
                if spec is not None:
                    target_var.set(spec)
                btn.configure(text="Pulsa tecla...", fg=theme.TEXT)
                win.unbind("<KeyPress>")
                return "break"

            win.bind("<KeyPress>", on_key)

        btn.configure(command=start_capture)
        return fr

    add_row(8, "Atajo escanear:", make_hotkey_picker(hotkey_var))
    add_row(9, "Atajo buscador:", make_hotkey_picker(search_hk_var))

    reg_frame = tk.LabelFrame(
        body,
        text=" Encuadre de recompensas (fracciones 0.0–1.0) ",
        bg=theme.BG,
        fg=theme.GOLD,
        font=("Segoe UI", 9, "bold"),
        padx=8,
        pady=8,
    )
    reg_frame.grid(row=10, column=0, columnspan=2, sticky="ew", pady=(10, 6))

    for col_idx, (lbl, var) in enumerate(
        [("Izq:", reg_left), ("Arr:", reg_top), ("Der:", reg_right), ("Abj:", reg_bottom)]
    ):
        tk.Label(reg_frame, text=lbl, bg=theme.BG, fg=theme.MUTED, font=("Segoe UI", 8)).grid(row=0, column=col_idx * 2, padx=(0, 3))
        tk.Entry(reg_frame, textvariable=var, width=7, bg=theme.CARD_BG, fg=theme.TEXT, relief="flat").grid(row=0, column=col_idx * 2 + 1, padx=(0, 8))

    preview_lbl = tk.Label(
        reg_frame,
        text="Pulsa 'Probar encuadre' para ver lo que captura RelicScanner en el monitor elegido.",
        bg=theme.CARD_BG,
        fg=theme.MUTED,
        font=("Segoe UI", 8),
        height=4,
    )
    preview_lbl.grid(row=1, column=0, columnspan=8, sticky="ew", pady=(8, 4))
    photo_ref: list[ImageTk.PhotoImage | None] = [None]

    def test_preview() -> None:
        try:
            m_idx = int(mon_var.get().split(":", 1)[0])
            region = RegionConfig(
                left=float(reg_left.get()),
                top=float(reg_top.get()),
                right=float(reg_right.get()),
                bottom=float(reg_bottom.get()),
            )
            shot = on_capture_preview(m_idx, region)
            thumb = shot.copy()
            thumb.thumbnail((470, 80))
            photo_ref[0] = ImageTk.PhotoImage(thumb)
            preview_lbl.configure(image=photo_ref[0], text="", height=0)
        except Exception as exc:
            messagebox.showerror("Encuadre inválido", str(exc), parent=win)

    tk.Button(
        reg_frame,
        text="Probar encuadre",
        command=test_preview,
        bg=theme.CARD_BG,
        fg=theme.GOLD,
        relief="flat",
        padx=10,
        pady=4,
        cursor="hand2",
    ).grid(row=2, column=0, columnspan=8, sticky="e")

    btns = tk.Frame(body, bg=theme.BG)
    btns.grid(row=11, column=0, columnspan=2, sticky="ew", pady=(12, 0))

    def save_and_close() -> None:
        try:
            m_idx = int(mon_var.get().split(":", 1)[0])
            players_raw: int | str = "auto" if players_var.get() == "auto" else int(players_var.get())
            hk_val = hotkey_var.get().strip()
            shk_val = search_hk_var.get().strip()
            parse_hotkey(hk_val)
            if shk_val:
                parse_hotkey(shk_val)

            new_cfg = replace(
                cfg,
                hotkey=hk_val,
                search_hotkey=shk_val,
                monitor=m_idx,
                players=players_raw,
                language=lang_var.get(),
                region=RegionConfig(
                    left=float(reg_left.get()),
                    top=float(reg_top.get()),
                    right=float(reg_right.get()),
                    bottom=float(reg_bottom.get()),
                ),
                market=replace(cfg.market, price_mode=price_mode_var.get()),
                overlay=OverlayConfig(
                    corner=corner_var.get(),
                    seconds=int(seconds_var.get()),
                ),
                auto_detect=AutoDetectConfig(
                    enabled=bool(auto_var.get()),
                    poll_hz=cfg.auto_detect.poll_hz,
                    cooldown_s=float(cooldown_var.get()),
                    consecutive_hits=cfg.auto_detect.consecutive_hits,
                    settle_delay_s=cfg.auto_detect.settle_delay_s,
                ),
            )
            on_save(new_cfg)
            win.destroy()
        except Exception as exc:
            messagebox.showerror("Configuración inválida", str(exc), parent=win)

    tk.Button(
        btns,
        text="Guardar y aplicar",
        command=save_and_close,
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
        text="Cancelar",
        command=win.destroy,
        bg=theme.CARD_BG,
        fg=theme.TEXT,
        relief="flat",
        padx=12,
        pady=6,
        cursor="hand2",
    ).pack(side="right", padx=(0, 8))
    return win
