"""Pruebas unitarias para helpers de GUI, icono y flag --cli."""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path
from types import SimpleNamespace

from relicscanner.main import build_parser
from relicscanner.ui.app_window import (
    create_relic_icon_image,
    ensure_ico_file,
    format_tk_keysym_to_hotkey,
)
from relicscanner.ui.win_tray import NOTIFYICONDATAW, WinTrayIcon


def test_win_tray_icon_lifecycle_and_labels() -> None:
    if sys.platform == "win32" and sys.maxsize > 2**32:
        assert ctypes.sizeof(NOTIFYICONDATAW) == 976

    tray = WinTrayIcon(
        icon_path=Path("assets/relicscanner.ico"),
        on_show=lambda: None,
        on_search=lambda: None,
        on_scan=lambda: None,
        on_toggle_auto=lambda: None,
        on_quit=lambda: None,
        is_auto_enabled=lambda: True,
        scan_label="F10",
        search_label="F9",
    )
    assert "Auto ON" in tray._tooltip_text()
    assert "F10 / F9 / F7" in tray._tooltip_text()
    tray.update_labels("F11", "F8", "F6")
    assert tray.scan_label == "F11"
    assert tray.search_label == "F8"
    assert tray.builds_label == "F6"
    assert "F11 / F8 / F6" in tray._tooltip_text()
    tray.start()
    tray.stop()


def test_create_icon_and_ico_file(tmp_path: Path) -> None:
    img = create_relic_icon_image(64)
    assert img.size == (64, 64)
    assert img.mode == "RGBA"

    ico_path = tmp_path / "app.ico"
    out = ensure_ico_file(ico_path)
    assert out == ico_path
    assert ico_path.is_file() and ico_path.stat().st_size > 100


def test_format_tk_keysym_to_hotkey() -> None:
    assert format_tk_keysym_to_hotkey(SimpleNamespace(keysym="F9", state=0)) == "F9"
    assert format_tk_keysym_to_hotkey(SimpleNamespace(keysym="f8", state=0x0004)) == "Ctrl+F8"
    assert format_tk_keysym_to_hotkey(SimpleNamespace(keysym="Control_L", state=0)) is None
    assert format_tk_keysym_to_hotkey(SimpleNamespace(keysym="Escape", state=0)) is None


def test_cli_flag_and_packaging_files_present() -> None:
    args = build_parser().parse_args(["--cli"])
    assert args.cli is True
    assert Path("packaging/TennoLens.iss").is_file()
    assert Path("packaging/TennoLens.spec").is_file()
    assert Path("pyproject.toml").is_file()


def test_app_window_header_tray_toggle_tab_cancel_and_search_error() -> None:
    import gc
    import time
    from PIL import Image
    from relicscanner.core.config import AppConfig
    from relicscanner.ui.app_window import RelicScannerApp

    def failing_search(_q: str):
        raise RuntimeError("sin red")

    app = RelicScannerApp(
        config=AppConfig(),
        monitors=[{"left": 0, "top": 0, "width": 1920, "height": 1080}, {"left": 0, "top": 0, "width": 1920, "height": 1080}],
        ocr_name="rapidocr",
        suggest_fn=lambda _q: ["Plano de Forma"],
        on_manual_scan=lambda: None,
        on_search_query=failing_search,
        on_toggle_auto=lambda b: b,
        on_apply_config=lambda _c: None,
        on_capture_preview=lambda _m, _r: Image.new("RGB", (64, 32)),
        on_quit=lambda: None,
    )
    app.root.withdraw()
    try:
        assert app._check_upd_btn.cget("text") == "Buscar act."
        assert "↻" not in app._check_upd_btn.cget("text")

        app.has_tray = True
        app._refresh_header()
        assert not app._tray_btn.winfo_manager()

        app.has_tray = False
        app._refresh_header()
        assert bool(app._tray_btn.winfo_manager())

        # Cambiar de Settings a Panel debe cancelar cualquier captura de tecla activa
        app._switch_tab("settings")
        called: list[bool] = []
        app._settings_form._active_hk_cancel = lambda: called.append(True)
        app._switch_tab("panel")
        assert called == [True]

        # Error en hilo de búsqueda actualiza el pie en vez de quedarse bloqueado
        app._run_search_async("glaive")
        for _ in range(25):
            if not app._ui_queue.empty():
                break
            time.sleep(0.02)
        kind, payload = app._ui_queue.get_nowait()
        assert kind == "status"
        assert "Error al consultar" in str(payload)
    finally:
        app.root.destroy()
        gc.collect()
