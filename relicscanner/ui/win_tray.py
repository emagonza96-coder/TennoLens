"""Icono nativo de bandeja del sistema en Windows (Shell_NotifyIconW vía ctypes, sin dependencias)."""

from __future__ import annotations

import ctypes
import sys
import threading
from collections.abc import Callable
from ctypes import wintypes
from pathlib import Path
from typing import Any

WM_NULL = 0x0000
WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205
WM_CONTEXTMENU = 0x007B
WM_APP = 0x8000
WM_TRAYICON = WM_APP + 20

NIM_ADD = 0x00000000
NIM_MODIFY = 0x00000001
NIM_DELETE = 0x00000002

NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004
NIF_INFO = 0x00000010
NIIF_INFO = 0x00000001

IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
LR_DEFAULTSIZE = 0x0040
IDI_APPLICATION = 32512

MF_STRING = 0x0000
MF_CHECKED = 0x0008
MF_SEPARATOR = 0x0800
TPM_RIGHTBUTTON = 0x0002
TPM_RETURNCMD = 0x0100
TPM_NONOTIFY = 0x0080

_CMD_OPEN = 1
_CMD_SCAN = 2
_CMD_SEARCH = 3
_CMD_BUILDS = 4
_CMD_TOGGLE_AUTO = 5
_CMD_QUIT = 6

LRESULT = ctypes.c_ssize_t
WPARAM = ctypes.c_size_t
LPARAM = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, WPARAM, LPARAM)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
    ]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 128),
        ("dwState", wintypes.DWORD),
        ("dwStateMask", wintypes.DWORD),
        ("szInfo", wintypes.WCHAR * 256),
        ("uTimeoutOrVersion", wintypes.UINT),
        ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD),
        ("guidItem", ctypes.c_byte * 16),
        ("hBalloonIcon", wintypes.HICON),
    ]


class WinTrayIcon:
    """Gestiona el icono junto al reloj de Windows con menú contextual y notificación."""

    def __init__(
        self,
        icon_path: Path | None,
        on_show: Callable[[], None],
        on_search: Callable[[], None],
        on_scan: Callable[[], None],
        on_toggle_auto: Callable[[], None],
        on_quit: Callable[[], None],
        is_auto_enabled: Callable[[], bool],
        scan_label: str = "F10",
        search_label: str = "F9",
        on_builds: Callable[[], None] | None = None,
        builds_label: str = "F7",
    ) -> None:
        self._icon_path = icon_path
        self._on_show = on_show
        self._on_search = on_search
        self._on_scan = on_scan
        self._on_builds = on_builds
        self._on_toggle_auto = on_toggle_auto
        self._on_quit = on_quit
        self._is_auto_enabled = is_auto_enabled
        self.scan_label = scan_label
        self.search_label = search_label
        self.builds_label = builds_label

        self._hwnd: wintypes.HWND | None = None
        self._hicon: wintypes.HICON | None = None
        self._owns_icon = False
        self._nid: NOTIFYICONDATAW | None = None
        self._wnd_proc_ref: Any = None
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._started_ok = False
        self._lock = threading.Lock()

    def _tooltip_text(self) -> str:
        state = "Auto ON" if self._is_auto_enabled() else "Auto PAUSA"
        search = self.search_label or "—"
        builds = self.builds_label or "—"
        return f"TennoLens ({state}) | {self.scan_label} / {search} / {builds}"[:127]

    def start(self) -> bool:
        """Crea la ventana oculta y añade el icono a la bandeja en un hilo dedicado."""
        if sys.platform != "win32":
            return False
        if self._thread is not None and self._thread.is_alive():
            return self._started_ok

        self._ready.clear()
        self._started_ok = False
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        self._ready.wait(timeout=2.0)
        return self._started_ok

    def notify(self, title: str, message: str) -> None:
        """Muestra una notificación discreta desde el icono de la bandeja."""
        if sys.platform != "win32":
            return
        with self._lock:
            if self._nid is None or self._hwnd is None:
                return
            shell32 = ctypes.WinDLL("shell32", use_last_error=True)
            self._nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP | NIF_INFO
            self._nid.szTip = self._tooltip_text()
            self._nid.szInfoTitle = title[:63]
            self._nid.szInfo = message[:255]
            self._nid.dwInfoFlags = NIIF_INFO
            shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(self._nid))

    def update_labels(self, scan_label: str, search_label: str, builds_label: str | None = None) -> None:
        self.scan_label = scan_label
        self.search_label = search_label
        if builds_label is not None:
            self.builds_label = builds_label
        self.refresh_tooltip()

    def refresh_tooltip(self) -> None:
        if sys.platform != "win32":
            return
        with self._lock:
            if self._nid is None or self._hwnd is None:
                return
            shell32 = ctypes.WinDLL("shell32", use_last_error=True)
            self._nid.uFlags = NIF_TIP
            self._nid.szTip = self._tooltip_text()
            shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(self._nid))

    def stop(self) -> None:
        if sys.platform != "win32":
            return
        hwnd = self._hwnd
        if hwnd is not None:
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, WPARAM, LPARAM]
            user32.PostMessageW.restype = wintypes.BOOL
            user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=1.5)
            self._thread = None

    def _show_context_menu(self, hwnd: wintypes.HWND) -> None:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.CreatePopupMenu.restype = wintypes.HMENU
        user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
        user32.AppendMenuW.restype = wintypes.BOOL
        user32.SetMenuDefaultItem.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.UINT]
        user32.SetMenuDefaultItem.restype = wintypes.BOOL
        user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
        user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        user32.TrackPopupMenu.argtypes = [
            wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, wintypes.HWND, ctypes.c_void_p,
        ]
        user32.TrackPopupMenu.restype = wintypes.BOOL
        user32.DestroyMenu.argtypes = [wintypes.HMENU]
        user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, WPARAM, LPARAM]

        hmenu = user32.CreatePopupMenu()
        if not hmenu:
            return
        try:
            auto_flags = MF_STRING | (MF_CHECKED if self._is_auto_enabled() else 0)
            search_lbl = self.search_label or "—"
            user32.AppendMenuW(hmenu, MF_STRING, _CMD_OPEN, "Abrir TennoLens")
            user32.AppendMenuW(hmenu, MF_STRING, _CMD_SCAN, f"Escanear ahora ({self.scan_label})")
            user32.AppendMenuW(hmenu, MF_STRING, _CMD_SEARCH, f"Buscar ítem ({search_lbl})")
            if self._on_builds is not None:
                builds_lbl = self.builds_label or "—"
                user32.AppendMenuW(hmenu, MF_STRING, _CMD_BUILDS, f"Builds desde Mejoras ({builds_lbl})")
            user32.AppendMenuW(hmenu, auto_flags, _CMD_TOGGLE_AUTO, "Auto-detección activa")
            user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
            user32.AppendMenuW(hmenu, MF_STRING, _CMD_QUIT, "Salir")
            user32.SetMenuDefaultItem(hmenu, _CMD_OPEN, False)

            pt = wintypes.POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            user32.SetForegroundWindow(hwnd)
            cmd = int(
                user32.TrackPopupMenu(
                    hmenu,
                    TPM_RETURNCMD | TPM_NONOTIFY | TPM_RIGHTBUTTON,
                    pt.x,
                    pt.y,
                    0,
                    hwnd,
                    None,
                )
            )
            user32.PostMessageW(hwnd, WM_NULL, 0, 0)
        finally:
            user32.DestroyMenu(hmenu)

        if cmd == _CMD_OPEN:
            self._on_show()
        elif cmd == _CMD_SCAN:
            threading.Thread(target=self._on_scan, daemon=True).start()
        elif cmd == _CMD_SEARCH:
            self._on_search()
        elif cmd == _CMD_BUILDS and self._on_builds is not None:
            threading.Thread(target=self._on_builds, daemon=True).start()
        elif cmd == _CMD_TOGGLE_AUTO:
            self._on_toggle_auto()
            self.refresh_tooltip()
        elif cmd == _CMD_QUIT:
            self._on_quit()

    def _run_loop(self) -> None:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)

        kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        kernel32.GetModuleHandleW.restype = wintypes.HINSTANCE
        user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, WPARAM, LPARAM]
        user32.DefWindowProcW.restype = LRESULT
        user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
        user32.RegisterClassW.restype = wintypes.ATOM
        user32.CreateWindowExW.argtypes = [
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
        ]
        user32.CreateWindowExW.restype = wintypes.HWND
        user32.DestroyWindow.argtypes = [wintypes.HWND]
        user32.DestroyIcon.argtypes = [wintypes.HICON]
        user32.LoadImageW.argtypes = [
            wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
            ctypes.c_int, ctypes.c_int, wintypes.UINT,
        ]
        user32.LoadImageW.restype = wintypes.HANDLE
        user32.LoadIconW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
        user32.LoadIconW.restype = wintypes.HICON
        user32.PostQuitMessage.argtypes = [ctypes.c_int]
        user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
        user32.GetMessageW.restype = ctypes.c_int
        user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
        user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
        shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
        shell32.Shell_NotifyIconW.restype = wintypes.BOOL

        def wnd_proc(hwnd: wintypes.HWND, msg: int, wparam: int, lparam: int) -> int:
            if msg == WM_TRAYICON:
                event = lparam & 0xFFFF
                if event in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                    self._on_show()
                    return 0
                if event in (WM_RBUTTONUP, WM_CONTEXTMENU):
                    self._show_context_menu(hwnd)
                    return 0
            elif msg == WM_CLOSE:
                user32.DestroyWindow(hwnd)
                return 0
            elif msg == WM_DESTROY:
                user32.PostQuitMessage(0)
                return 0
            return int(user32.DefWindowProcW(hwnd, msg, wparam, lparam))

        self._wnd_proc_ref = WNDPROC(wnd_proc)
        hinst = kernel32.GetModuleHandleW(None)
        class_name = f"RelicScannerTray_{threading.get_ident()}"

        wc = WNDCLASSW()
        wc.lpfnWndProc = self._wnd_proc_ref
        wc.hInstance = hinst
        wc.lpszClassName = class_name
        user32.RegisterClassW(ctypes.byref(wc))

        hwnd = user32.CreateWindowExW(
            0, class_name, "RelicScannerTray", 0, 0, 0, 0, 0, None, None, hinst, None
        )
        if not hwnd:
            self._ready.set()
            return

        hicon: wintypes.HICON | None = None
        owns_icon = False
        if self._icon_path is not None and self._icon_path.is_file():
            loaded = user32.LoadImageW(
                None, str(self._icon_path), IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE
            )
            if loaded:
                hicon = wintypes.HICON(loaded)
                owns_icon = True
        if not hicon:
            hicon = user32.LoadIconW(None, ctypes.c_void_p(IDI_APPLICATION))

        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = hwnd
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = WM_TRAYICON
        nid.hIcon = hicon
        nid.szTip = self._tooltip_text()

        ok = bool(shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid)))
        with self._lock:
            self._hwnd = hwnd
            self._hicon = hicon
            self._owns_icon = owns_icon
            self._nid = nid if ok else None
        self._started_ok = ok
        self._ready.set()

        if not ok:
            user32.DestroyWindow(hwnd)
            return

        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            with self._lock:
                if self._nid is not None:
                    shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._nid))
                    self._nid = None
                if self._owns_icon and self._hicon:
                    user32.DestroyIcon(self._hicon)
                self._hicon = None
                self._hwnd = None
            user32.UnregisterClassW(class_name, hinst)
