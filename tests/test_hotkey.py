"""Pruebas unitarias para parseo de atajos de RegisterHotKey."""

from __future__ import annotations

import pytest

from relicscanner.capture.hotkey import HotKeyListener, MOD_CONTROL, MOD_NOREPEAT, MOD_SHIFT, parse_hotkey


def test_parse_single_function_key() -> None:
    mods, vk, label = parse_hotkey("f10")
    assert mods == MOD_NOREPEAT
    assert vk == 0x79
    assert label == "F10"


def test_parse_hotkey_with_modifiers() -> None:
    mods, vk, label = parse_hotkey("Ctrl + Shift + f12")
    assert mods == (MOD_NOREPEAT | MOD_CONTROL | MOD_SHIFT)
    assert vk == 0x7B
    assert label == "Ctrl+Shift+F12"


@pytest.mark.parametrize("bad_spec", ["", "   ", "Ctrl", "Foo+F10", "Ctrl+F25", "Ctrl+Unknown"])
def test_parse_invalid_hotkey_raises(bad_spec: str) -> None:
    with pytest.raises(ValueError):
        parse_hotkey(bad_spec)


def test_run_multi_empty_bindings_returns() -> None:
    HotKeyListener().run_multi([])
