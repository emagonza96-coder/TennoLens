"""Paleta de colores compartida y generación del icono de RelicScanner."""

from __future__ import annotations

import ctypes
import sys
import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

BG = "#111722"
SURFACE = "#171F2E"
SURFACE_ALT = "#1E293B"
SURFACE_ACTIVE = "#283548"
CARD_BG = "#1A2230"
BORDER = "#334155"
TEXT = "#EAECEF"
GOLD = "#E6C15A"
DUCAT = "#D4A34A"
UNCERTAIN = "#F0B429"
MUTED = "#8B95A5"
GREEN = "#4ADE80"
GREEN_BG = "#143026"
WARN = "#F0B429"
WARN_BG = "#332814"
DANGER_BG = "#3B1D24"
DANGER_FG = "#FCA5A5"


def create_relic_icon_image(size: int = 64) -> Image.Image:
    """Genera un icono limpio estilo reliquia dorada sobre fondo oscuro."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pad = max(2, round(size * 0.06))
    radius = max(4, round(size * 0.22))
    draw.rounded_rectangle(
        [pad, pad, size - pad - 1, size - pad - 1],
        radius=radius,
        fill=(20, 26, 36, 255),
        outline=(230, 193, 90, 255),
        width=max(2, round(size * 0.06)),
    )

    cx = size / 2.0
    cy = size / 2.0
    rx = size * 0.27
    ry = size * 0.34
    diamond = [(cx, cy - ry), (cx + rx, cy), (cx, cy + ry), (cx - rx, cy)]
    draw.polygon(diamond, fill=(230, 193, 90, 255), outline=(255, 240, 190, 255))

    inner_rx = size * 0.12
    inner_ry = size * 0.16
    inner = [(cx, cy - inner_ry), (cx + inner_rx, cy), (cx, cy + inner_ry), (cx - inner_rx, cy)]
    draw.polygon(inner, fill=(26, 34, 48, 255))
    return img


def ensure_ico_file(path: str | Path = "assets/relicscanner.ico") -> Path:
    """Crea un archivo .ico multi-resolución si no existe."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.is_file():
        create_relic_icon_image(256).save(
            target,
            format="ICO",
            sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
        )
    return target


def apply_window_icon(win: tk.Wm, icon_path: Path | None) -> None:
    """Aplica el archivo .ico a una ventana Tkinter si existe y es válido."""
    if icon_path is not None and icon_path.is_file():
        try:
            win.iconbitmap(str(icon_path))
        except tk.TclError:
            pass


def _hex_to_colorref(hex_color: str) -> int:
    raw = hex_color.lstrip("#")
    r, g, b = int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16)
    return (b << 16) | (g << 8) | r


def apply_dark_titlebar(win: tk.Misc) -> None:
    """Aplica barra de título oscura nativa en Windows 10/11 acorde a theme.SURFACE."""
    if sys.platform != "win32":
        return
    try:
        win.update_idletasks()
        wid = win.winfo_id()
        hwnd = int(ctypes.windll.user32.GetParent(wid) or wid)
        dwm_set = ctypes.windll.dwmapi.DwmSetWindowAttribute
        dwm_set.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
        dwm_set.restype = ctypes.c_long

        dark = ctypes.c_int(1)
        dwm_set(hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark))

        for attr, hex_col in ((34, BORDER), (35, SURFACE), (36, TEXT)):
            cref = ctypes.c_uint(_hex_to_colorref(hex_col))
            dwm_set(hwnd, attr, ctypes.byref(cref), ctypes.sizeof(cref))
    except Exception:
        pass


class SlimScrollbar(tk.Canvas):
    """Barra de desplazamiento minimalista oscura/dorada compartida en ventanas y HUD."""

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
            "bg": SURFACE,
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
        thumb_col = GOLD if (self._hover or self._dragging) else "#4B5568"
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


def bind_mousewheel_recursive(widget: tk.Misc, canvas: tk.Canvas) -> None:
    """Enlaza desplazamiento vertical con rueda del ratón en un widget y sus hijos una sola vez."""

    def _on_wheel(event: tk.Event[Any]) -> None:
        if event.delta:
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    if not getattr(widget, "_tl_mousewheel_bound", False):
        widget.bind("<MouseWheel>", _on_wheel, add="+")
        setattr(widget, "_tl_mousewheel_bound", True)
    for child in widget.winfo_children():
        bind_mousewheel_recursive(child, canvas)
