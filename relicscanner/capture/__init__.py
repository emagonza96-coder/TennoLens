"""Módulo de captura de pantalla, atajos globales y detector pasivo."""

from relicscanner.capture.detector import (
    FOOTER_REGION,
    RewardScreenDetector,
    detect_reward_cards_from_footer,
    detect_reward_cards_from_full_frame,
)
from relicscanner.capture.hotkey import HotKeyListener, parse_hotkey
from relicscanner.capture.screen import ScreenCapturer, compute_crop_box, enable_dpi_awareness

__all__ = [
    "FOOTER_REGION",
    "HotKeyListener",
    "RewardScreenDetector",
    "ScreenCapturer",
    "compute_crop_box",
    "detect_reward_cards_from_footer",
    "detect_reward_cards_from_full_frame",
    "enable_dpi_awareness",
    "parse_hotkey",
]
