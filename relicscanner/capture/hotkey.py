"""Atajo global en Windows mediante RegisterHotKey sin hooks de teclado."""

from __future__ import annotations

import ctypes
import sys
import threading
import time
from collections.abc import Callable
from ctypes import wintypes

WM_HOTKEY = 0x0312
PM_REMOVE = 0x0001
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

_MODIFIERS: dict[str, int] = {
    "ALT": MOD_ALT,
    "CTRL": MOD_CONTROL,
    "CONTROL": MOD_CONTROL,
    "SHIFT": MOD_SHIFT,
    "WIN": MOD_WIN,
    "SUPER": MOD_WIN,
}

_SPECIAL_KEYS: dict[str, int] = {
    "TAB": 0x09,
    "PAUSE": 0x13,
    "SPACE": 0x20,
    "END": 0x23,
    "HOME": 0x24,
    "PRINTSCREEN": 0x2C,
    "INSERT": 0x2D,
    "DELETE": 0x2E,
}


def _resolve_vk(token: str) -> int:
    key = token.upper()
    if key in _SPECIAL_KEYS:
        return _SPECIAL_KEYS[key]
    if key.startswith("F") and key[1:].isdigit():
        num = int(key[1:])
        if 1 <= num <= 24:
            return 0x70 + (num - 1)
    if len(key) == 1 and ("A" <= key <= "Z" or "0" <= key <= "9"):
        return ord(key)
    raise ValueError(f"Tecla no soportada para RegisterHotKey: {token!r}")


def parse_hotkey(spec: str) -> tuple[int, int, str]:
    """Convierte un atajo tipo 'F10' o 'Ctrl+Shift+F10' en (modificadores, vk, etiqueta)."""
    parts = [p.strip() for p in spec.split("+") if p.strip()]
    if not parts:
        raise ValueError("El atajo no puede estar vacío")

    modifiers = MOD_NOREPEAT
    labels: list[str] = []
    for mod_token in parts[:-1]:
        mod_upper = mod_token.upper()
        if mod_upper not in _MODIFIERS:
            raise ValueError(f"Modificador desconocido en atajo {spec!r}: {mod_token!r}")
        modifiers |= _MODIFIERS[mod_upper]
        labels.append(mod_upper.capitalize())

    key_token = parts[-1]
    if key_token.upper() in _MODIFIERS:
        raise ValueError(f"El atajo {spec!r} debe terminar en una tecla principal")
    vk = _resolve_vk(key_token)
    labels.append(key_token.upper())
    return modifiers, vk, "+".join(labels)


class HotKeyListener:
    """Escucha un atajo global de Windows con polling no bloqueante para permitir Ctrl+C."""

    def __init__(self, hotkey_id: int = 1) -> None:
        self.hotkey_id = hotkey_id

    def run(
        self,
        hotkey_spec: str,
        on_trigger: Callable[[], None],
        poll_interval_s: float = 0.02,
        stop_event: threading.Event | None = None,
    ) -> None:
        self.run_multi([(hotkey_spec, on_trigger)], poll_interval_s=poll_interval_s, stop_event=stop_event)

    def run_multi(
        self,
        bindings: list[tuple[str, Callable[[], None]]],
        poll_interval_s: float = 0.02,
        stop_event: threading.Event | None = None,
    ) -> None:
        if sys.platform != "win32":
            raise RuntimeError("RegisterHotKey solo está disponible en Windows.")
        if not bindings:
            return

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        callbacks: dict[int, Callable[[], None]] = {}

        try:
            for offset, (hotkey_spec, callback) in enumerate(bindings):
                hk_id = self.hotkey_id + offset
                modifiers, vk, label = parse_hotkey(hotkey_spec)
                if not user32.RegisterHotKey(None, hk_id, modifiers, vk):
                    err = ctypes.get_last_error()
                    if err == 1409:  # ERROR_HOTKEY_ALREADY_REGISTERED
                        hint = "La tecla ya está reservada por otra aplicación (p. ej. Steam)."
                    elif err == 5:  # ERROR_ACCESS_DENIED
                        hint = "Acceso denegado por Windows (entorno restringido o ventana con privilegios elevados)."
                    else:
                        hint = f"Código Win32 {err}."
                    raise RuntimeError(
                        f"No se pudo registrar el atajo global '{label}': {hint} "
                        "Cambia el atajo en config.json o usa --hotkey / --search-hotkey."
                    )
                callbacks[hk_id] = callback

            msg = wintypes.MSG()
            while stop_event is None or not stop_event.is_set():
                while user32.PeekMessageW(ctypes.byref(msg), None, WM_HOTKEY, WM_HOTKEY, PM_REMOVE):
                    if msg.message == WM_HOTKEY:
                        cb = callbacks.get(int(msg.wParam))
                        if cb is not None:
                            cb()
                time.sleep(poll_interval_s)
        finally:
            for hk_id in callbacks:
                user32.UnregisterHotKey(None, hk_id)
