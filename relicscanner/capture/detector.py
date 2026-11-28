"""Detector pasivo de la pantalla de recompensas por barra inferior (sin OCR)."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

import mss
import numpy as np
from PIL import Image

from relicscanner.capture.screen import enable_dpi_awareness
from relicscanner.core.config import RegionConfig
from relicscanner.layout.slots import compute_card_row_geometry

FOOTER_REGION = RegionConfig(left=0.245, top=0.435, right=0.755, bottom=0.449)


def _card_footer_metrics(
    strip_arr: np.ndarray,
    cx_left: float,
    cx_right: float,
) -> tuple[float, float]:
    """Calcula (contraste_barra, desviación_horizontal) de las alas laterales del pie de carta."""
    h, w, _ = strip_arr.shape
    cw = cx_right - cx_left
    x0_l = max(0, int(cx_left + cw * 0.08))
    x1_l = min(w, int(cx_left + cw * 0.36))
    x0_r = max(0, int(cx_left + cw * 0.64))
    x1_r = min(w, int(cx_left + cw * 0.92))
    if x1_l <= x0_l or x1_r <= x0_r or h < 6:
        return 0.0, 999.0

    wings = np.concatenate([strip_arr[:, x0_l:x1_l], strip_arr[:, x0_r:x1_r]], axis=1)
    profile = wings.mean(axis=(1, 2))
    h_std = wings.mean(axis=2).std(axis=1)

    start_row = min(4, h - 2)
    peak_rel = int(np.argmax(profile[start_row:-1])) if h - 1 > start_row else int(np.argmax(profile))
    peak_i = start_row + peak_rel if h - 1 > start_row else peak_rel
    if peak_i <= 1:
        return 0.0, 999.0

    gap_val = float(profile[1:peak_i].min())
    contrast = float(profile[peak_i] - gap_val)
    smoothness = float(h_std[peak_i])
    return contrast, smoothness


def detect_reward_cards_from_footer(
    footer_image: Image.Image,
    region: RegionConfig = FOOTER_REGION,
    min_contrast: float = 26.0,
    max_h_std: float = 25.0,
) -> int | None:
    """Detecta si la pantalla de recompensas está abierta y devuelve 2, 3 o 4 cartas (o None)."""
    arr = np.asarray(footer_image.convert("RGB"), dtype=np.float32)
    _, w, _ = arr.shape
    if w <= 0:
        return None

    screen_width = w / (region.right - region.left)
    crop_left_x = screen_width * region.left

    for count in (4, 3, 2):
        card_w, gap, start_x, _ = compute_card_row_geometry(screen_width, count)
        step = card_w + gap
        all_match = True
        for idx in range(count):
            cx_l = start_x + idx * step - crop_left_x
            cx_r = cx_l + card_w
            contrast, smoothness = _card_footer_metrics(arr, cx_l, cx_r)
            if contrast < min_contrast or smoothness > max_h_std:
                all_match = False
                break
        if all_match:
            return count

    return None


def detect_reward_cards_from_full_frame(
    full_image: Image.Image,
    region: RegionConfig = FOOTER_REGION,
) -> int | None:
    """Extrae la franja de barras de una captura completa y detecta 2, 3 o 4 cartas."""
    left = round(full_image.width * region.left)
    top = round(full_image.height * region.top)
    right = round(full_image.width * region.right)
    bottom = round(full_image.height * region.bottom)
    footer = full_image.crop((left, top, right, bottom))
    return detect_reward_cards_from_footer(footer, region=region)


class RewardScreenDetector:
    """Vigila la barra inferior a baja frecuencia y dispara tras 2 detecciones seguidas."""

    def __init__(
        self,
        monitor: int = 1,
        poll_hz: float = 2.0,
        cooldown_s: float = 15.0,
        consecutive_hits: int = 2,
        settle_delay_s: float = 0.35,
        region: RegionConfig = FOOTER_REGION,
        mss_factory: Callable[[], Any] = mss.mss,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.monitor = monitor
        self.poll_interval_s = 1.0 / max(0.2, poll_hz)
        self.cooldown_s = max(0.0, cooldown_s)
        self.consecutive_hits = max(1, consecutive_hits)
        self.settle_delay_s = max(0.0, settle_delay_s)
        self.region = region
        self._mss_factory = mss_factory
        self._clock = clock
        self._lock = threading.Lock()
        self._last_trigger_at: float | None = None
        self._streak = 0
        self._last_count: int | None = None
        self._paused = False

    def set_paused(self, paused: bool) -> None:
        """Pausa o reanuda temporalmente la detección automática sin perder config."""
        with self._lock:
            self._paused = bool(paused)
            if self._paused:
                self._streak = 0
                self._last_count = None

    @property
    def is_paused(self) -> bool:
        with self._lock:
            return self._paused

    def notify_manual_scan(self) -> None:
        """Reinicia racha e inicia cooldown tras un disparo manual con atajo."""
        with self._lock:
            self._last_trigger_at = self._clock()
            self._streak = 0
            self._last_count = None

    def _grab_footer_box(self, sct: Any) -> dict[str, int]:
        monitors = sct.monitors
        if self.monitor < 1 or self.monitor >= len(monitors):
            raise ValueError(f"Monitor {self.monitor} fuera de rango")
        mon = monitors[self.monitor]
        left = int(mon["left"]) + round(int(mon["width"]) * self.region.left)
        top = int(mon["top"]) + round(int(mon["height"]) * self.region.top)
        right = int(mon["left"]) + round(int(mon["width"]) * self.region.right)
        bottom = int(mon["top"]) + round(int(mon["height"]) * self.region.bottom)
        return {"left": left, "top": top, "width": right - left, "height": bottom - top}

    def check_image(self, footer_image: Image.Image) -> int | None:
        """Evalúa una imagen de franja aplicando pausa, cooldown y detecciones consecutivas."""
        with self._lock:
            if self._paused:
                return None
            now = self._clock()
            if self._last_trigger_at is not None and (now - self._last_trigger_at) < self.cooldown_s:
                return None

            detected = detect_reward_cards_from_footer(footer_image, region=self.region)
            if detected is None:
                self._streak = 0
                self._last_count = None
                return None

            if detected == self._last_count:
                self._streak += 1
            else:
                self._last_count = detected
                self._streak = 1

            if self._streak >= self.consecutive_hits:
                self._streak = 0
                self._last_count = None
                self._last_trigger_at = now
                return detected
            return None

    def step(self, sct: Any | None = None) -> int | None:
        """Captura solo la franja inferior y ejecuta una comprobación."""
        if sct is None:
            enable_dpi_awareness()
            with self._mss_factory() as local_sct:
                return self.step(local_sct)

        box = self._grab_footer_box(sct)
        shot = sct.grab(box)
        footer_img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        return self.check_image(footer_img)

    def run(
        self,
        on_detect: Callable[[int], None],
        stop_event: threading.Event,
    ) -> None:
        """Bucle pasivo en segundo plano hasta que stop_event se active."""
        enable_dpi_awareness()
        with self._mss_factory() as sct:
            while not stop_event.is_set():
                if self.is_paused:
                    if stop_event.wait(self.poll_interval_s):
                        break
                    continue
                try:
                    detected = self.step(sct)
                except Exception:
                    detected = None

                if detected is not None:
                    if self.settle_delay_s > 0 and stop_event.wait(self.settle_delay_s):
                        break
                    if not self.is_paused:
                        on_detect(detected)

                if stop_event.wait(self.poll_interval_s):
                    break
