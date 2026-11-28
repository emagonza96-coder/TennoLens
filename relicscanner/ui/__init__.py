"""Módulo de interfaz de usuario: ventana principal, overlay y consola."""

from relicscanner.ui.app_window import RelicScannerApp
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
from relicscanner.ui.search_popup import SearchPopup
from relicscanner.ui.settings_dialog import SettingsForm, format_tk_keysym_to_hotkey, open_settings_dialog
from relicscanner.ui.theme import create_relic_icon_image, ensure_ico_file
from relicscanner.ui.win_tray import WinTrayIcon

__all__ = [
    "ConsoleUI",
    "OverlayRow",
    "PriceFeature",
    "PriceOverlay",
    "RelicScannerApp",
    "ScanFeature",
    "SearchPopup",
    "SettingsForm",
    "WinTrayIcon",
    "abbreviate_item_name",
    "apply_overlay_window_styles",
    "complete_price_query",
    "compute_cards_overlay_geometry",
    "compute_overlay_position",
    "create_relic_icon_image",
    "ensure_ico_file",
    "format_console_slot",
    "format_overlay_rows",
    "format_tk_keysym_to_hotkey",
    "open_settings_dialog",
]
