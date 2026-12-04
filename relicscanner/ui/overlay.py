"""Ventana overlay flotante sin foco: tarjetas alineadas (2p-4p) y esquina (1p)."""

from __future__ import annotations

import ctypes
import queue
import re
import sys
import time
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
    sell_line: str = ""
    buy_line: str = ""
    badge_text: str = ""
    best_ducats: bool = False


def _compact_orders_brief(line: str, max_items: int = 2) -> str:
    if not line or line == "sin ofertas":
        return "—"
    parts = [p.strip().removesuffix("pl") for p in line.split("·") if p.strip()][:max_items]
    return "·".join(parts) + "pl" if parts else "—"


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
    """Convierte resultados de escaneo en tarjetas/renglones destacando el mayor platino y ducados."""
    values: list[int] = []
    ducats_vals: list[int] = []
    for slot in slots:
        p = slot.price
        if p is not None and p.status == "ok":
            val = p.min_platinum if price_mode == "min" else (p.typical_platinum or p.min_platinum)
            if val is not None:
                values.append(val)
            if p.ducats is not None and slot.match.status != "uncertain":
                ducats_vals.append(p.ducats)
    best_val = max(values) if values else 0
    max_ducats = max(ducats_vals) if ducats_vals else 0

    rows: list[OverlayRow] = []
    for idx, slot in enumerate(slots):
        m = slot.match
        p = slot.price
        if m.status == "unrecognized":
            rows.append(OverlayRow(name="No reconocido", price_text="—", kind="muted", badge_text="SIN OCR"))
            continue

        short_name = abbreviate_item_name(m.display_name)
        if m.status == "uncertain":
            short_name = f"{short_name} ?"

        ducats_text = p.format_ducats() if p is not None else ""
        sell_line = p.format_orders_summary("sell") if (p is not None and p.sell_orders) else ""
        buy_line = p.format_orders_summary("buy") if (p is not None and p.buy_orders) else ""

        if m.status == "non_tradable":
            rows.append(
                OverlayRow(
                    name=short_name,
                    price_text="no comerc.",
                    ducats_text=ducats_text or "0 duc",
                    kind="muted",
                    badge_text="NO COMERC.",
                )
            )
            continue

        if p is None:
            rows.append(OverlayRow(name=short_name, price_text="...", kind="muted", badge_text=f"#{idx + 1}"))
            continue

        price_text = p.format_price(mode=price_mode)
        if p.status == "ok":
            val = p.min_platinum if price_mode == "min" else (p.typical_platinum or p.min_platinum or 0)
            is_best = best_val > 0 and val == best_val
            is_best_ducats = (
                (not is_best)
                and m.status != "uncertain"
                and max_ducats >= 45
                and (p.ducats or 0) == max_ducats
            )
            kind = "uncertain" if m.status == "uncertain" else ("best" if is_best else "ok")
            if m.status == "uncertain":
                badge_text = "~ DUDOSO"
            elif is_best:
                badge_text = "★ MEJOR"
            elif is_best_ducats:
                badge_text = f"◆ {p.ducats} DUC"
            else:
                badge_text = f"#{idx + 1}"
            rows.append(
                OverlayRow(
                    name=short_name,
                    price_text=price_text,
                    ducats_text=ducats_text,
                    highlight=is_best,
                    kind=kind,
                    sell_line=sell_line,
                    buy_line=buy_line,
                    badge_text=badge_text,
                    best_ducats=is_best_ducats,
                )
            )
        else:
            badge_text = "SIN OFERTAS" if p.status == "no_offers" else "SIN RED"
            rows.append(
                OverlayRow(
                    name=short_name,
                    price_text=price_text,
                    ducats_text=ducats_text,
                    kind="muted",
                    sell_line=sell_line,
                    buy_line=buy_line,
                    badge_text=badge_text,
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
        self._progress_after_id: str | None = None
        self._poll_after_id: str | None = None
        self._countdown_lbl: tk.Label | None = None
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

    def _cancel_progress_timer(self) -> None:
        if self._progress_after_id is not None and self._root is not None:
            try:
                self._root.after_cancel(self._progress_after_id)
            except tk.TclError:
                pass
        self._progress_after_id = None

    def _hide(self) -> None:
        self._hide_after_id = None
        self._cancel_progress_timer()
        self._countdown_lbl = None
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
            text="TennoLens",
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

            if len(rows) == 1 and (rows[0].sell_line or rows[0].buy_line):
                sep = tk.Frame(inner, bg=self._BORDER, height=1)
                sep.pack(fill="x", pady=(6, 4))
                for label_txt, val_txt, val_col in (
                    ("Vendedores (act.):", rows[0].sell_line or "sin ofertas", theme.GREEN),
                    ("Compradores (act.):", rows[0].buy_line or "sin ofertas", "#38BDF8"),
                ):
                    r_fr = tk.Frame(inner, bg=theme.SURFACE, padx=6, pady=3)
                    r_fr.pack(fill="x", pady=1)
                    tk.Label(
                        r_fr,
                        text=label_txt,
                        bg=theme.SURFACE,
                        fg=val_col,
                        font=("Segoe UI", 8, "bold"),
                        anchor="w",
                    ).pack(side="left", padx=(0, 10))
                    tk.Label(
                        r_fr,
                        text=val_txt,
                        bg=theme.SURFACE,
                        fg=theme.TEXT,
                        font=("Consolas", 9, "bold"),
                        anchor="e",
                    ).pack(side="right")

        self._root.update_idletasks()
        req_w = max(240, self._root.winfo_reqwidth())
        req_h = max(48, self._root.winfo_reqheight())
        x, y = compute_overlay_position(self.monitor_rect, req_w, req_h, corner=self.corner)
        self._root.geometry(f"{req_w}x{req_h}+{x}+{y}")

    def _start_progress_timer(self, canvas: tk.Canvas, fill_id: int, total_w: int) -> None:
        self._cancel_progress_timer()
        started_at = time.monotonic()
        duration_s = float(max(1, self.seconds))

        def _tick() -> None:
            self._progress_after_id = None
            if self._root is None or not canvas.winfo_exists():
                return
            elapsed = time.monotonic() - started_at
            rem = max(0.0, duration_s - elapsed)
            ratio = rem / duration_s
            new_w = max(0, round(total_w * ratio))
            try:
                canvas.coords(fill_id, 0, 0, new_w, 3)
                if self._countdown_lbl is not None and self._countdown_lbl.winfo_exists():
                    self._countdown_lbl.configure(text=f"{max(1, int(rem + 0.999))}s")
            except tk.TclError:
                return
            if rem > 0.05:
                self._progress_after_id = self._root.after(200, _tick)

        if self._root is not None:
            self._progress_after_id = self._root.after(200, _tick)

    def _render_cards_mode(self, rows: list[OverlayRow]) -> None:
        assert self._root is not None and self._container is not None
        x, y, card_w, gap, total_w = compute_cards_overlay_geometry(self.monitor_rect, len(rows))
        shell = tk.Frame(self._container, bg="#0F141E")
        shell.pack(fill="both", expand=True)

        meta = tk.Frame(shell, bg="#0F141E", padx=6, pady=3)
        meta.pack(fill="x")
        tk.Label(
            meta,
            text="TennoLens",
            bg="#0F141E",
            fg=self._BEST,
            font=("Segoe UI", 8, "bold"),
            anchor="w",
        ).pack(side="left")
        tk.Label(
            meta,
            text=f" · {len(rows)}P",
            bg="#0F141E",
            fg=self._MUTED,
            font=("Segoe UI", 8),
            anchor="w",
        ).pack(side="left")

        self._countdown_lbl = tk.Label(
            meta,
            text=f"{self.seconds}s",
            bg="#0F141E",
            fg=self._BEST,
            font=("Consolas", 8, "bold"),
            anchor="e",
        )
        self._countdown_lbl.pack(side="right")

        best_row = next((r for r in rows if r.kind == "best"), None)
        if best_row is not None:
            short_best = abbreviate_item_name(best_row.name, max_len=20 if len(rows) <= 2 else 28)
            tk.Label(
                meta,
                text=f"Mejor: {short_best} ({best_row.price_text})",
                bg="#0F141E",
                fg=theme.GREEN,
                font=("Segoe UI", 8, "bold"),
                anchor="e",
            ).pack(side="right", padx=(0, 8))

        bar = tk.Frame(shell, bg="#0F141E")
        bar.pack(fill="both", expand=True)

        outers: list[tk.Frame] = []
        for idx, row in enumerate(rows):
            fg_name, fg_price, border_col = self._row_colors(row)
            card_bg = self._CARD_BG
            badge_bg = "#1D2738"
            badge_fg = self._MUTED
            badge_txt = row.badge_text or f"#{idx + 1}"
            pad_b = 1

            if row.kind == "best":
                card_bg = "#1B2230"
                badge_bg = self._BEST
                badge_fg = "#111722"
                badge_txt = row.badge_text or "★ MEJOR"
                fg_price = theme.GREEN
                pad_b = 2
            elif row.kind == "uncertain":
                card_bg = "#1B1D26"
                badge_bg = "#3B2606"
                badge_fg = self._UNCERTAIN
                badge_txt = row.badge_text or "~ DUDOSO"
            elif row.best_ducats:
                border_col = self._DUCAT
                card_bg = "#172131"
                badge_bg = "#0F2A3E"
                badge_fg = self._DUCAT
                badge_txt = row.badge_text or row.ducats_text
            elif row.kind == "muted":
                border_col = "#222B3B"
                card_bg = "#131924"

            outer = tk.Frame(
                bar,
                bg=border_col,
                padx=pad_b,
                pady=pad_b,
            )
            outer.pack(side="left", fill="y", padx=(0, gap if idx < len(rows) - 1 else 0))
            outers.append(outer)

            card = tk.Frame(outer, bg=card_bg, padx=7, pady=5)
            card.pack(fill="both", expand=True)

            hdr = tk.Frame(card, bg=card_bg)
            hdr.pack(fill="x", pady=(0, 3))
            tk.Label(
                hdr,
                text=badge_txt,
                bg=badge_bg,
                fg=badge_fg,
                font=("Segoe UI", 7, "bold"),
                padx=4,
                pady=1,
            ).pack(side="left")
            if row.ducats_text:
                tk.Label(
                    hdr,
                    text=row.ducats_text,
                    bg=card_bg,
                    fg=self._DUCAT,
                    font=("Segoe UI", 9, "bold"),
                    anchor="e",
                ).pack(side="right")

            tk.Label(
                card,
                text=row.name,
                bg=card_bg,
                fg=fg_name,
                font=("Segoe UI", 9, "bold" if row.kind == "best" else "normal"),
                wraplength=max(120, card_w - 20),
                justify="left",
                anchor="w",
            ).pack(fill="x", pady=(0, 5))

            bot = tk.Frame(card, bg=card_bg)
            bot.pack(fill="x", side="bottom")
            tk.Label(
                bot,
                text=row.price_text,
                bg=card_bg,
                fg=fg_price,
                font=("Segoe UI", 10, "bold"),
                anchor="w",
            ).pack(fill="x")

            if row.sell_line or row.buy_line:
                tk.Frame(bot, bg="#243045", height=1).pack(fill="x", pady=(3, 2))
                vc = tk.Frame(bot, bg=card_bg)
                vc.pack(fill="x")
                tk.Label(
                    vc,
                    text=f"V:{_compact_orders_brief(row.sell_line)}",
                    bg=card_bg,
                    fg=theme.GREEN if row.sell_line else self._MUTED,
                    font=("Consolas", 8),
                    anchor="w",
                ).pack(side="left")
                tk.Label(
                    vc,
                    text=f"C:{_compact_orders_brief(row.buy_line)}",
                    bg=card_bg,
                    fg=self._DUCAT if row.buy_line else self._MUTED,
                    font=("Consolas", 8),
                    anchor="e",
                ).pack(side="right")

        prog = tk.Canvas(shell, width=total_w, height=3, bg=theme.SURFACE, highlightthickness=0)
        prog.pack(fill="x", pady=(3, 0))
        fill_id = prog.create_rectangle(0, 0, total_w, 3, fill=self._BEST, outline="")

        self._root.update_idletasks()
        card_h = max(84, max((o.winfo_reqheight() for o in outers), default=84))
        for outer in outers:
            outer.configure(width=card_w, height=card_h)
            outer.pack_propagate(False)

        self._root.update_idletasks()
        req_h = max(card_h + 32, self._root.winfo_reqheight())
        self._root.geometry(f"{total_w}x{req_h}+{x}+{y}")
        self._start_progress_timer(prog, fill_id, total_w)

    def _render_rows(self, rows: list[OverlayRow]) -> None:
        if self._root is None or self._container is None:
            return

        self._cancel_progress_timer()
        self._countdown_lbl = None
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
        self._cancel_progress_timer()
        self._countdown_lbl = None
        for after_id in (self._poll_after_id, self._hide_after_id, self._progress_after_id):
            if after_id is not None:
                try:
                    root.after_cancel(after_id)
                except tk.TclError:
                    pass
        self._poll_after_id = None
        self._hide_after_id = None
        self._progress_after_id = None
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
