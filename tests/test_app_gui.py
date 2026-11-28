"""Pruebas unitarias para helpers de GUI, icono y flag --cli."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from relicscanner.main import build_parser
from relicscanner.ui.app_window import (
    create_relic_icon_image,
    ensure_ico_file,
    format_tk_keysym_to_hotkey,
)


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
    assert Path("packaging/RelicScanner.iss").is_file()
    assert Path("packaging/RelicScanner.spec").is_file()
    assert Path("pyproject.toml").is_file()
