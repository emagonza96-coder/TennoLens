"""Captura de pantalla DPI-aware con mss y recorte calibrado por fracciones."""

from __future__ import annotations

import ctypes
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import mss
from PIL import Image

from relicscanner.core.config import RegionConfig

if TYPE_CHECKING:
    from relicscanner.core.pipeline import CaptureResult

_DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = ctypes.c_void_p(-4)
_dpi_initialized = False


def enable_dpi_awareness() -> None:
    """Activa Per-Monitor DPI Awareness v2 en Windows antes de consultar monitores."""
    global _dpi_initialized
    if _dpi_initialized or sys.platform != "win32":
        return

    user32 = ctypes.windll.user32
    try:
        set_ctx = user32.SetProcessDpiAwarenessContext
        set_ctx.argtypes = [ctypes.c_void_p]
        set_ctx.restype = ctypes.c_bool
        if set_ctx(_DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2):
            _dpi_initialized = True
            return
    except AttributeError:
        pass

    try:
        # 2 = PROCESS_PER_MONITOR_DPI_AWARE
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        _dpi_initialized = True
        return
    except (AttributeError, OSError):
        pass

    try:
        user32.SetProcessDPIAware()
    except AttributeError:
        pass
    _dpi_initialized = True


def compute_crop_box(monitor_rect: dict[str, int], region: RegionConfig) -> dict[str, int]:
    """Convierte fracciones de región [0, 1] a coordenadas físicas en píxeles."""
    mon_left = int(monitor_rect["left"])
    mon_top = int(monitor_rect["top"])
    mon_width = int(monitor_rect["width"])
    mon_height = int(monitor_rect["height"])

    left = mon_left + round(mon_width * region.left)
    top = mon_top + round(mon_height * region.top)
    right = mon_left + round(mon_width * region.right)
    bottom = mon_top + round(mon_height * region.bottom)

    width = right - left
    height = bottom - top
    if width <= 0 or height <= 0:
        raise ValueError(f"Recorte resultante vacío: width={width}, height={height}")

    return {"left": left, "top": top, "width": width, "height": height}


def _shot_to_pil(shot: Any) -> Image.Image:
    return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")


def _prune_old_captures(output_dir: Path, prefix: str, keep: int) -> None:
    """Conserva solo las últimas 'keep' capturas con ese prefijo."""
    files = sorted(output_dir.glob(f"{prefix}*.png"))
    if keep <= 0:
        excess = files
    elif len(files) > keep:
        excess = files[: len(files) - keep]
    else:
        return
    for old_file in excess:
        try:
            old_file.unlink()
        except OSError:
            pass


class ScreenCapturer:
    """Captura únicamente la región calibrada (o pantalla completa con --full)."""

    def __init__(self, mss_factory: Callable[[], Any] = mss.mss) -> None:
        self._mss_factory = mss_factory

    def list_monitors(self) -> list[dict[str, int]]:
        enable_dpi_awareness()
        with self._mss_factory() as sct:
            return [dict(m) for m in sct.monitors]

    def grab_region(self, monitor: int, region: RegionConfig) -> Image.Image:
        """Captura en memoria una región puntual sin escribir en disco."""
        enable_dpi_awareness()
        with self._mss_factory() as sct:
            monitors = sct.monitors
            if monitor < 1 or monitor >= len(monitors):
                available = max(0, len(monitors) - 1)
                raise ValueError(
                    f"Monitor {monitor} fuera de rango (monitores físicos disponibles: 1..{available})"
                )
            crop_box = compute_crop_box(monitors[monitor], region)
            return _shot_to_pil(sct.grab(crop_box))

    def capture(
        self,
        monitor: int,
        region: RegionConfig,
        output_dir: Path,
        save_full: bool = False,
        max_captures: int = 20,
    ) -> CaptureResult:
        enable_dpi_awareness()
        with self._mss_factory() as sct:
            monitors = sct.monitors
            if monitor < 1 or monitor >= len(monitors):
                available = max(0, len(monitors) - 1)
                raise ValueError(
                    f"Monitor {monitor} fuera de rango (monitores físicos disponibles: 1..{available})"
                )

            mon_rect = monitors[monitor]
            crop_box = compute_crop_box(mon_rect, region)

            if save_full:
                full_shot = sct.grab(mon_rect)
                full_img = _shot_to_pil(full_shot)
                rel_left = crop_box["left"] - mon_rect["left"]
                rel_top = crop_box["top"] - mon_rect["top"]
                crop_img = full_img.crop(
                    (rel_left, rel_top, rel_left + crop_box["width"], rel_top + crop_box["height"])
                )
            else:
                crop_shot = sct.grab(crop_box)
                crop_img = _shot_to_pil(crop_shot)
                full_img = None

        output_dir.mkdir(parents=True, exist_ok=True)
        now = datetime.now()
        stamp = now.strftime("%Y%m%d_%H%M%S_%f")[:-3]

        latest_path = output_dir / "latest.png"
        crop_img.save(latest_path)
        if max_captures > 0:
            cropped_path = output_dir / f"relic_{stamp}.png"
            crop_img.save(cropped_path)
        else:
            cropped_path = latest_path
        _prune_old_captures(output_dir, "relic_", max_captures)

        full_path: Path | None = None
        latest_full_path: Path | None = None
        if full_img is not None:
            latest_full_path = output_dir / "latest_full.png"
            full_img.save(latest_full_path)
            if max_captures > 0:
                full_path = output_dir / f"full_{stamp}.png"
                full_img.save(full_path)
            else:
                full_path = latest_full_path
        _prune_old_captures(output_dir, "full_", max_captures)

        from relicscanner.core.pipeline import CaptureResult

        return CaptureResult(
            cropped_path=cropped_path,
            latest_path=latest_path,
            full_path=full_path,
            latest_full_path=latest_full_path,
            crop_box=crop_box,
            timestamp=now,
        )
