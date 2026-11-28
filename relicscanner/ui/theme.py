"""Paleta de colores compartida y generación del icono de RelicScanner."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path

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
