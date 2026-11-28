"""Ventana overlay flotante sin foco: tarjetas alineadas (2p-4p) y esquina (1p)."""

from __future__ import annotations

import ctypes
import queue
import re
import sys
import tkinter as tk
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from relicscanner.capture.screen import enable_dpi_awareness
from relicscanner.layout.slots import compute_card_row_geometry
from relicscanner.ui import theme
from relicscanner.ui.search_popup import SearchPopup

if TYPE_CHECKING:
    from relicscanner.core.pipeline import SlotScanResult

GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000

HWND_TOPMOST = -1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020

_CARDS_TOP_FRACTION = 0.525

_ES_COMPONENT_RE = re.compile(
    r"^Plano\s+de\s+(Chasis|Sistemas|Neur[oó]pticas)\s+de\s+",
    re.IGNORECASE,
)
_EN_COMPONENT_RE = re.compile(
    r"\b(Chassis|Systems|Neuroptics)\s+Blueprint$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class OverlayRow:
    """Datos formateados para cada tarjeta o renglón del overlay."""

    name: str
    price_text: str
    ducats_text: str = ""
    highlight: bool = False
    kind: str = "ok"


def abbreviate_item_name(name: str, max_len: int = 28) -> str:
    """Acorta nombres largos conservando pieza y variante Prime."""
    short = " ".join(name.split())
    if not short:
        return short

    short = _ES_COMPONENT_RE.sub(r"\1 ", short)
    short = re.sub(r"^Plano\s+de\s+", "Plano ", short, flags=re.IGNORECASE)
    short = _EN_COMPONENT_RE.sub(r"\1", short)
    short = re.sub(r"\s+Blueprint$", " BP", short, flags=re.IGNORECASE)
    short = re.sub(r"\bDe\b", "de", short)

    if len(short) > max_len:
        short = re.sub(r"\bPrime\b", "P.", short)
    if len(short) > max_len:
        short = short[: max_len - 1].rstrip() + "…"
    return short


def format_overlay_rows(
    slots: list[SlotScanResult],
    price_mode: str = "realistic",
) -> list[OverlayRow]:
    """Convierte resultados de escaneo en tarjetas/renglones destacando el mayor platino."""
    values: list[int] = []
    for slot in slots:
        p = slot.price
        if p is not None and p.status == "ok":
            val = p.min_platinum if price_mode == "min" else (p.typical_platinum or p.min_platinum)
            if val is not None:
                values.append(val)
    best_val = max(values) if values else 0

    rows: list[OverlayRow] = []
    for slot in slots:
        m = slot.match
        p = slot.price
        if m.status == "unrecognized":
            rows.append(OverlayRow(name="No reconocido", price_text="—", kind="muted"))
            continue

        short_name = abbreviate_item_name(m.display_name)
        if m.status == "uncertain":
            short_name = f"{short_name} ?"

        ducats_text = p.format_ducats() if p is not None else ""

        if m.status == "non_tradable":
            rows.append(
                OverlayRow(
                    name=short_name,
                    price_text="no comerc.",
                    ducats_text=ducats_text or "0 duc",
                    kind="muted",
                )
            )
            continue

        if p is None:
            rows.append(OverlayRow(name=short_name, price_text="...", kind="muted"))
            continue

        price_text = p.format_price(mode=price_mode)
        if p.status == "ok":
            val = p.min_platinum if price_mode == "min" else (p.typical_platinum or p.min_platinum or 0)
            is_best = best_val > 0 and val == best_val
            kind = "uncertain" if m.status == "uncertain" else ("best" if is_best else "ok")
            rows.append(
                OverlayRow(
                    name=short_name,
                    price_text=price_text,
                    ducats_text=ducats_text,
                    highlight=is_best,
                    kind=kind,
                )
            )
        else:
            rows.append(
                OverlayRow(
                    name=short_name,
                    price_text=price_text,
                    ducats_text=ducats_text,
                    kind="muted",
                )
            )
    return rows


def compute_overlay_position(
    monitor_rect: dict[str, int],
    width: int,
    height: int,
    corner: str = "top-right",
    margin: int = 24,
) -> tuple[int, int]:
    """Calcula coordenadas físicas (x, y) en una esquina (usado en modo 1 jugador)."""
    mon_left = int(monitor_rect["left"])
    mon_top = int(monitor_rect["top"])
    mon_width = int(monitor_rect["width"])
    mon_height = int(monitor_rect["height"])

    if corner == "top-left":
        return mon_left + margin, mon_top + margin
    if corner == "top-right":
        return mon_left + max(0, mon_width - width - margin), mon_top + margin
    if corner == "bottom-left":
        return mon_left + margin, mon_top + max(0, mon_height - height - margin)
    if corner == "bottom-right":
        return (
            mon_left + max(0, mon_width - width - margin),
            mon_top + max(0, mon_height - height - margin),
        )
    raise ValueError(f"Esquina de overlay inválida: {corner!r}")


def compute_cards_overlay_geometry(
    monitor_rect: dict[str, int],
    count: int,
    top_fraction: float = _CARDS_TOP_FRACTION,
) -> tuple[int, int, int, int, int]:
    """Calcula (x, y, card_w, gap, total_w) centrado bajo las cartas para 2, 3 o 4 jugadores."""
    if not (2 <= count <= 4):
        raise ValueError(f"count debe estar entre 2 y 4 para tarjetas alineadas, recibido {count}")
    mon_left = int(monitor_rect["left"])
    mon_top = int(monitor_rect["top"])
    mon_width = int(monitor_rect["width"])
    mon_height = int(monitor_rect["height"])

    card_w_f, gap_f, _, _ = compute_card_row_geometry(float(mon_width), count)
    card_w = round(card_w_f)
    gap = max(2, round(gap_f))
    total_w = count * card_w + (count - 1) * gap
    x = mon_left + round((mon_width - total_w) / 2.0)
    y = mon_top + round(mon_height * top_fraction)
    return x, y, card_w, gap, total_w


def apply_overlay_window_styles(hwnd: int) -> None:
    """Configura WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TRANSPARENT en Windows."""
    if sys.platform != "win32" or hwnd <= 0:
        return

    user32 = ctypes.windll.user32
    use_ptr = sys.maxsize > 2**32 and hasattr(user32, "SetWindowLongPtrW")
    get_style = user32.GetWindowLongPtrW if use_ptr else user32.GetWindowLongW
    set_style = user32.SetWindowLongPtrW if use_ptr else user32.SetWindowLongW

    if use_ptr:
        get_style.argtypes = [ctypes.c_void_p, ctypes.c_int]
        get_style.restype = ctypes.c_ssize_t
        set_style.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
        set_style.restype = ctypes.c_ssize_t

    user32.SetWindowPos.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_uint,
    ]

    current = get_style(hwnd, GWL_EXSTYLE)
    desired = current | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TRANSPARENT
    set_style(hwnd, GWL_EXSTYLE, desired)
    user32.SetWindowPos(
        hwnd,
        HWND_TOPMOST,
        0,
        0,
        0,
        0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED,
    )


class PriceOverlay:
    """Overlay flotante tkinter: tarjetas bajo recompensas (2p-4p) o esquina (1p)."""

    _BG = theme.BG
    _CARD_BG = theme.CARD_BG
    _BORDER = theme.BORDER
    _TEXT = theme.TEXT
    _BEST = theme.GOLD
    _DUCAT = theme.DUCAT
    _UNCERTAIN = theme.UNCERTAIN
    _MUTED = theme.MUTED

    def __init__(
        self,
        monitor_rect: dict[str, int] | None = None,
        corner: str = "top-right",
        seconds: int = 8,
        price_mode: str = "realistic",
        alpha: float = 0.92,
        auto_exit_on_hide: bool = False,
        suggest_fn: Callable[[str], list[str]] | None = None,
        on_search_submit: Callable[[str], None] | None = None,
        on_search_active_change: Callable[[bool], None] | None = None,
        master: tk.Misc | None = None,
    ) -> None:
        self.monitor_rect = monitor_rect or {"left": 0, "top": 0, "width": 1920, "height": 1080}
        self.corner = corner
        self.seconds = max(1, seconds)
        self.price_mode = price_mode
        self.alpha = alpha
        self.auto_exit_on_hide = auto_exit_on_hide
        self._master = master
        self._queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._root: tk.Tk | tk.Toplevel | None = None
        self._container: tk.Frame | None = None
        self._hide_after_id: str | None = None
        self._poll_after_id: str | None = None
        self._search_popup = SearchPopup(
            suggest_fn=suggest_fn,
            on_submit=on_search_submit,
            on_active_change=on_search_active_change,
        )
        self._interrupted = False

    @property
    def _search_win(self) -> tk.Toplevel | None:
        return self._search_popup.win

    @property
    def _search_suggestions(self) -> list[str]:
        return self._search_popup.suggestions

    def post_results(self, slots: list[SlotScanResult]) -> None:
        """Encola resultados de un hilo trabajador para mostrarlos en pantalla."""
        rows = format_overlay_rows(slots, price_mode=self.price_mode)
        self._queue.put(("rows", rows))

    def update_settings(
        self,
        monitor_rect: dict[str, int],
        corner: str,
        seconds: int,
        price_mode: str,
    ) -> None:
        """Actualiza ajustes del overlay de forma segura entre hilos."""
        self._queue.put(
            (
                "settings",
                {
                    "monitor_rect": monitor_rect,
                    "corner": corner,
                    "seconds": max(1, seconds),
                    "price_mode": price_mode,
                },
            )
        )

    def open_search(self) -> None:
        """Abre o alterna la barra flotante de búsqueda manual desde cualquier hilo."""
        self._queue.put(("toggle_search", None))

    def close(self) -> None:
        """Solicita el cierre limpio del overlay desde cualquier hilo."""
        self._queue.put(("close", None))

    def _build_window(self) -> tk.Tk | tk.Toplevel:
        enable_dpi_awareness()
        root: tk.Tk | tk.Toplevel = (
            tk.Toplevel(self._master) if self._master is not None else tk.Tk()
        )
        root.withdraw()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.attributes("-alpha", self.alpha)
        root.configure(bg=self._BG)

        container = tk.Frame(root, bg=self._BG)
        container.pack(fill="both", expand=True)

        self._root = root
        self._container = container
        root.update_idletasks()
        apply_overlay_window_styles(self._resolve_hwnd(root))
        return root

    @staticmethod
    def _resolve_hwnd(root: tk.Misc) -> int:
        wid = root.winfo_id()
        if sys.platform != "win32":
            return wid
        parent = ctypes.windll.user32.GetParent(wid)
        return int(parent or wid)

    def _hide(self) -> None:
        self._hide_after_id = None
        if self._root is not None:
            self._root.withdraw()
            if self.auto_exit_on_hide and self._master is None:
                self._root.quit()

    def _row_colors(self, row: OverlayRow) -> tuple[str, str, str]:
        if row.kind == "best":
            return self._BEST, self._BEST, self._BEST
        if row.kind == "uncertain":
            return self._UNCERTAIN, self._UNCERTAIN, self._UNCERTAIN
        if row.kind == "muted":
            return self._MUTED, self._MUTED, self._BORDER
        return self._TEXT, self._TEXT, self._BORDER

    def _render_corner_mode(self, rows: list[OverlayRow]) -> None:
        assert self._root is not None and self._container is not None
        outer = tk.Frame(self._container, bg=self._BORDER, padx=1, pady=1)
        outer.pack(fill="both", expand=True)
        inner = tk.Frame(outer, bg=self._BG, padx=12, pady=8)
        inner.pack(fill="both", expand=True)

        tk.Label(
            inner,
            text="RelicScanner",
            bg=self._BG,
            fg=self._BEST,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 4))

        if not rows:
            tk.Label(
                inner,
                text="Sin recompensas detectadas",
                bg=self._BG,
                fg=self._MUTED,
                font=("Segoe UI", 10),
            ).pack(anchor="w")
        else:
            for idx, row in enumerate(rows):
                fg_name, fg_price, _ = self._row_colors(row)
                line = tk.Frame(inner, bg=self._BG)
                line.pack(fill="x", pady=1)
                tk.Label(
                    line,
                    text=f"{idx + 1}. {row.name}",
                    bg=self._BG,
                    fg=fg_name,
                    font=("Segoe UI", 10, "bold" if row.kind == "best" else "normal"),
                    anchor="w",
                ).pack(side="left", padx=(0, 12))

                right_txt = f"{row.price_text} · {row.ducats_text}" if row.ducats_text else row.price_text
                tk.Label(
                    line,
                    text=right_txt,
                    bg=self._BG,
                    fg=fg_price,
                    font=("Segoe UI", 10, "bold" if row.kind == "best" else "normal"),
                    anchor="e",
                ).pack(side="right")

        self._root.update_idletasks()
        req_w = max(240, self._root.winfo_reqwidth())
        req_h = max(48, self._root.winfo_reqheight())
        x, y = compute_overlay_position(self.monitor_rect, req_w, req_h, corner=self.corner)
        self._root.geometry(f"{req_w}x{req_h}+{x}+{y}")

    def _render_cards_mode(self, rows: list[OverlayRow]) -> None:
        assert self._root is not None and self._container is not None
        x, y, card_w, gap, total_w = compute_cards_overlay_geometry(self.monitor_rect, len(rows))
        bar = tk.Frame(self._container, bg=self._BG)
        bar.pack(fill="both", expand=True)

        for idx, row in enumerate(rows):
            fg_name, fg_price, border_col = self._row_colors(row)
            outer = tk.Frame(
                bar,
                bg=border_col,
                width=card_w,
                padx=2 if row.highlight else 1,
                pady=2 if row.highlight else 1,
            )
            outer.pack(side="left", fill="y", padx=(0, gap if idx < len(rows) - 1 else 0))
            outer.pack_propagate(False)

            card = tk.Frame(outer, bg=self._CARD_BG, padx=8, pady=7)
            card.pack(fill="both", expand=True)

            tk.Label(
                card,
                text=row.name,
                bg=self._CARD_BG,
                fg=fg_name,
                font=("Segoe UI", 10, "bold" if row.highlight else "normal"),
                wraplength=max(120, card_w - 20),
                justify="center",
            ).pack(fill="x", pady=(0, 6))

            metrics = tk.Frame(card, bg=self._CARD_BG)
            metrics.pack(fill="x", side="bottom")
            tk.Label(
                metrics,
                text=row.price_text,
                bg=self._CARD_BG,
                fg=fg_price,
                font=("Segoe UI", 11, "bold"),
                anchor="w",
            ).pack(side="left")

            if row.ducats_text:
                tk.Label(
                    metrics,
                    text=row.ducats_text,
                    bg=self._CARD_BG,
                    fg=self._DUCAT,
                    font=("Segoe UI", 10, "bold"),
                    anchor="e",
                ).pack(side="right")

        self._root.update_idletasks()
        req_h = max(76, self._root.winfo_reqheight())
        self._root.geometry(f"{total_w}x{req_h}+{x}+{y}")

    def _render_rows(self, rows: list[OverlayRow]) -> None:
        if self._root is None or self._container is None:
            return

        for child in self._container.winfo_children():
            child.destroy()

        if 2 <= len(rows) <= 4:
            self._render_cards_mode(rows)
        else:
            self._render_corner_mode(rows)

        self._root.deiconify()
        apply_overlay_window_styles(self._resolve_hwnd(self._root))

        if self._hide_after_id is not None:
            self._root.after_cancel(self._hide_after_id)
        self._hide_after_id = self._root.after(self.seconds * 1000, self._hide)

    def _close_search_window(self) -> None:
        self._search_popup.close()

    def _toggle_search_window(self) -> None:
        self._search_popup.toggle(self._root, self.monitor_rect)

    def _poll_queue(self) -> None:
        if self._root is None:
            return
        self._poll_after_id = None
        try:
            while True:
                kind, payload = self._queue.get_nowait()
                if kind == "close":
                    self._close_search_window()
                    if self._master is None:
                        self._root.quit()
                    else:
                        self.stop()
                    return
                if kind == "rows":
                    self._render_rows(payload)
                elif kind == "toggle_search":
                    self._toggle_search_window()
                elif kind == "settings":
                    self.monitor_rect = payload["monitor_rect"]
                    self.corner = payload["corner"]
                    self.seconds = payload["seconds"]
                    self.price_mode = payload["price_mode"]
        except queue.Empty:
            pass
        self._poll_after_id = self._root.after(50, self._poll_queue)

    def start(self) -> tk.Tk | tk.Toplevel:
        """Inicializa la ventana y su polling sin bloquear (ideal bajo otra ventana Tk)."""
        root = self._build_window()
        self._poll_after_id = root.after(50, self._poll_queue)
        return root

    def stop(self) -> None:
        """Cancela temporizadores y destruye la ventana del overlay de forma limpia."""
        self._close_search_window()
        root = self._root
        self._root = None
        if root is None:
            return
        for after_id in (self._poll_after_id, self._hide_after_id):
            if after_id is not None:
                try:
                    root.after_cancel(after_id)
                except tk.TclError:
                    pass
        self._poll_after_id = None
        self._hide_after_id = None
        try:
            root.destroy()
        except tk.TclError:
            pass

    def run(self) -> None:
        """Inicia el bucle tkinter en el hilo principal (bloqueante hasta cerrar)."""
        self._interrupted = False
        root = self.start()

        def _on_tk_exception(exc_type: type[BaseException], exc_val: BaseException, exc_tb: Any) -> None:
            if issubclass(exc_type, KeyboardInterrupt):
                self._interrupted = True
                root.quit()
                return
            sys.__excepthook__(exc_type, exc_val, exc_tb)

        root.report_callback_exception = _on_tk_exception  # type: ignore[method-assign]
        try:
            root.mainloop()
        finally:
            self.stop()
        if self._interrupted:
            raise KeyboardInterrupt
