"""Módulo de interfaz de usuario: overlay flotante y consola."""

from relicscanner.ui.console import (
    ConsoleUI,
    PriceFeature,
    ScanFeature,
    complete_price_query,
    format_console_slot,
)
from relicscanner.ui.overlay import (
    OverlayRow,
    PriceOverlay,
    abbreviate_item_name,
    apply_overlay_window_styles,
    compute_cards_overlay_geometry,
    compute_overlay_position,
    format_overlay_rows,
)

__all__ = [
    "ConsoleUI",
    "OverlayRow",
    "PriceFeature",
    "PriceOverlay",
    "ScanFeature",
    "abbreviate_item_name",
    "apply_overlay_window_styles",
    "complete_price_query",
    "compute_cards_overlay_geometry",
    "compute_overlay_position",
    "format_console_slot",
    "format_overlay_rows",
]
