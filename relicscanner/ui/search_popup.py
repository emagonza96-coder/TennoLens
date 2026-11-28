"""Barra flotante de búsqueda manual (atajo F9) sobre el overlay."""

from __future__ import annotations

import ctypes
import sys
import threading
import tkinter as tk
from collections.abc import Callable
from typing import Any

from relicscanner.ui import theme


class SearchPopup:
    """Ventana emergente con autocompletado en vivo para consultas desde el juego."""

    def __init__(
        self,
        suggest_fn: Callable[[str], list[str]] | None = None,
        on_submit: Callable[[str], None] | None = None,
        on_active_change: Callable[[bool], None] | None = None,
    ) -> None:
        self._suggest_fn = suggest_fn
        self._on_submit = on_submit
        self._on_active_change = on_active_change
        self.win: tk.Toplevel | None = None
        self.suggestions: list[str] = []
        self.selected: int = -1

    def close(self) -> None:
        was_open = self.win is not None
        win = self.win
        self.win = None
        self.suggestions = []
        self.selected = -1
        if win is not None:
            try:
                win.destroy()
            except tk.TclError:
                pass
        if was_open and self._on_active_change is not None:
            self._on_active_change(False)

    def toggle(self, master: tk.Misc | None, monitor_rect: dict[str, int]) -> None:
        if master is None:
            return
        if self.win is not None:
            try:
                if self.win.winfo_exists():
                    self.close()
                    return
            except tk.TclError:
                self.win = None

        win = tk.Toplevel(master)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.attributes("-alpha", 0.96)
        win.configure(bg=theme.GOLD)
        self.win = win
        self.suggestions = []
        self.selected = -1

        panel = tk.Frame(win, bg=theme.BG, padx=14, pady=12)
        panel.pack(fill="both", expand=True, padx=1, pady=1)

        tk.Label(
            panel,
            text="Buscar ítem (ES/EN) · Tab completa · Enter consulta · Esc cierra",
            bg=theme.BG,
            fg=theme.GOLD,
            font=("Segoe UI", 10, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 8))

        entry = tk.Entry(
            panel,
            bg=theme.CARD_BG,
            fg=theme.TEXT,
            insertbackground=theme.GOLD,
            relief="flat",
            font=("Segoe UI", 12),
            bd=7,
        )
        entry.pack(fill="x")

        sugg_frame = tk.Frame(panel, bg=theme.BG)
        sugg_frame.pack(fill="x", pady=(8, 0))

        def position_search() -> None:
            win.update_idletasks()
            width = 520
            req_h = max(84, win.winfo_reqheight())
            mon_left = int(monitor_rect["left"])
            mon_top = int(monitor_rect["top"])
            mon_w = int(monitor_rect["width"])
            x = mon_left + max(0, (mon_w - width) // 2)
            y = mon_top + 48
            win.geometry(f"{width}x{req_h}+{x}+{y}")

        def submit_query(raw_text: str) -> None:
            query = raw_text.strip()
            self.close()
            if query and self._on_submit is not None:
                threading.Thread(target=self._on_submit, args=(query,), daemon=True).start()

        def render_suggestions() -> None:
            for child in sugg_frame.winfo_children():
                child.destroy()
            for idx, name in enumerate(self.suggestions):
                selected = idx == self.selected
                lbl = tk.Label(
                    sugg_frame,
                    text=f"{idx + 1}. {name}",
                    bg=theme.CARD_BG if selected else theme.BG,
                    fg=theme.GOLD if selected else theme.TEXT,
                    font=("Segoe UI", 10, "bold" if selected else "normal"),
                    anchor="w",
                    padx=8,
                    pady=3,
                    cursor="hand2",
                )
                lbl.pack(fill="x", pady=1)
                lbl.bind("<Button-1>", lambda _e, chosen=name: submit_query(chosen))
            position_search()

        def refresh_suggestions(_event: tk.Event[Any] | None = None) -> None:
            if _event is not None and _event.keysym in {"Up", "Down", "Tab", "Return", "Escape"}:
                return
            query = entry.get().strip()
            if not query or self._suggest_fn is None:
                self.suggestions = []
                self.selected = -1
            else:
                self.suggestions = self._suggest_fn(query)[:5]
                self.selected = 0 if self.suggestions else -1
            render_suggestions()

        def on_tab(_event: tk.Event[Any]) -> str:
            if self.suggestions:
                idx = self.selected if 0 <= self.selected < len(self.suggestions) else 0
                entry.delete(0, tk.END)
                entry.insert(0, self.suggestions[idx])
                entry.icursor(tk.END)
            return "break"

        def on_move(delta: int) -> str:
            if self.suggestions:
                self.selected = (self.selected + delta) % len(self.suggestions)
                render_suggestions()
            return "break"

        def on_return(_event: tk.Event[Any]) -> str:
            if 0 <= self.selected < len(self.suggestions):
                submit_query(self.suggestions[self.selected])
            else:
                submit_query(entry.get())
            return "break"

        entry.bind("<KeyRelease>", refresh_suggestions)
        entry.bind("<Tab>", on_tab)
        entry.bind("<Down>", lambda _e: on_move(1))
        entry.bind("<Up>", lambda _e: on_move(-1))
        entry.bind("<Return>", on_return)
        entry.bind("<Escape>", lambda _e: (self.close(), "break")[1])
        win.bind("<Escape>", lambda _e: (self.close(), "break")[1])

        position_search()
        win.deiconify()
        win.lift()
        if sys.platform == "win32":
            try:
                hwnd = int(ctypes.windll.user32.GetParent(win.winfo_id()) or win.winfo_id())
                ctypes.windll.user32.SetForegroundWindow(hwnd)
            except Exception:
                pass
        win.focus_force()
        entry.focus_set()
        if self._on_active_change is not None:
            self._on_active_change(True)
