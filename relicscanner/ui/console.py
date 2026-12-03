"""Consola interactiva con autocompletado y módulos de 'mercado simple'."""

from __future__ import annotations

import os
import sys
import threading
from collections.abc import Callable
from typing import TextIO

from relicscanner.core.features import FeatureRegistry
from relicscanner.core.pipeline import SlotScanResult
from relicscanner.market.prices import PriceLookupService, PriceResult
from relicscanner.matching.matcher import ItemMatcher, MatchResult
from relicscanner.ocr.base import OcrResult


def format_console_slot(slot: SlotScanResult, price_mode: str = "realistic") -> str:
    """Formatea un SlotScanResult para salida legible en consola."""
    m = slot.match
    p = slot.price
    if m.status == "unrecognized":
        label = f"no reconocido (texto: {slot.ocr.text!r})"
    elif m.status == "non_tradable":
        duc = f" · {p.format_ducats()}" if p is not None and p.format_ducats() else ""
        label = f"{m.display_name} — no comerciable{duc}"
    else:
        q_mark = " (?)" if m.status == "uncertain" else ""
        if p is not None:
            duc = f" · {p.format_ducats()}" if p.format_ducats() else ""
            price_str = f" — {p.format_price(mode=price_mode)}{duc}"
        else:
            price_str = f" [{m.url_name}]"
        label = f"{m.display_name}{q_mark}{price_str}"
    base_line = f"  [{slot.slot_index + 1}] {label} (score={m.score:.2f})"
    if p is not None and (p.sell_orders or p.buy_orders):
        s_txt = p.format_orders_summary("sell", include_user=True)
        b_txt = p.format_orders_summary("buy", include_user=True)
        return (
            f"{base_line}\n"
            f"      Vendedores (act.):   {s_txt}\n"
            f"      Compradores (act.):  {b_txt}"
        )
    return base_line


def complete_price_query(
    query: str,
    matcher: ItemMatcher,
    language: str = "auto",
    limit: int = 5,
) -> list[str]:
    """Devuelve nombres candidatos para autocompletar una consulta de ítem."""
    matches = matcher.suggest(query, language=language, limit=limit)
    return [m.display_name for m in matches]


class PriceFeature:
    """Comando modular 'price <nombre>' con sugerencias ante errores de escritura."""

    name = "price"
    description = "Consulta precio y ducados por nombre (ES/EN): price <nombre>"

    def __init__(
        self,
        get_matcher: Callable[[], ItemMatcher],
        price_service: PriceLookupService | None,
        language: str = "auto",
        price_mode: str = "realistic",
        on_result: Callable[[SlotScanResult], None] | None = None,
        on_suggestions: Callable[[list[str]], None] | None = None,
        output: TextIO | None = None,
    ) -> None:
        self._get_matcher = get_matcher
        self._price_service = price_service
        self.language = language
        self.price_mode = price_mode
        self._on_result = on_result
        self._on_suggestions = on_suggestions
        self._output = output

    def _out(self) -> TextIO:
        return self._output or sys.stdout

    def _resolve_and_print(self, query: str, match: MatchResult) -> None:
        price_res: PriceResult | None = None
        if self._price_service is not None:
            price_res = self._price_service.lookup_match(match)

        slot = SlotScanResult(
            slot_index=0,
            ocr=OcrResult(text=query, confidence=1.0),
            match=match,
            price=price_res,
        )
        print(format_console_slot(slot, price_mode=self.price_mode), file=self._out())
        if self._on_result is not None:
            self._on_result(slot)

    def run(self, args: list[str]) -> None:
        query = " ".join(args).strip()
        if not query:
            print("Uso: price <nombre del ítem>", file=self._out())
            return

        matcher = self._get_matcher()
        match = matcher.match(query, language=self.language)
        self._resolve_and_print(query, match)

        if match.status in {"unrecognized", "uncertain"}:
            suggestions = matcher.suggest(query, language=self.language, limit=5)
            # Evita repetir el mismo ítem si ya salió como dudoso único
            names: list[str] = []
            for s in suggestions:
                if s.display_name not in names and s.display_name != match.display_name:
                    names.append(s.display_name)
            if names:
                out = self._out()
                print("  Sugerencias (escribe el número para consultar):", file=out)
                for idx, name in enumerate(names, start=1):
                    print(f"    {idx}) {name}", file=out)
                if self._on_suggestions is not None:
                    self._on_suggestions(names)
            return

        if self._on_suggestions is not None:
            self._on_suggestions([])


class ScanFeature:
    """Comando modular 'scan' para disparar un escaneo inmediato desde consola."""

    name = "scan"
    description = "Ejecuta un escaneo inmediato de la pantalla de recompensas"

    def __init__(self, trigger_scan: Callable[[], None]) -> None:
        self._trigger_scan = trigger_scan

    def run(self, args: list[str]) -> None:
        self._trigger_scan()


def _common_prefix(items: list[str]) -> str:
    if not items:
        return ""
    prefix = os.path.commonprefix([s.lower() for s in items])
    return items[0][: len(prefix)] if prefix else ""


def _read_line_windows_tab(
    prompt: str,
    completer: Callable[[str], list[str]],
    history: list[str],
    out: TextIO,
) -> str:
    """Lector interactivo en Windows con Tab para completar 'price <nombre>' e historial."""
    import msvcrt

    buf: list[str] = []
    hist_idx = len(history)
    out.write(prompt)
    out.flush()

    def redraw() -> None:
        text = "".join(buf)
        out.write(f"\r{prompt}{text}\x1b[K")
        out.flush()

    while True:
        ch = msvcrt.getwch()
        if ch in ("\r", "\n"):
            out.write("\n")
            out.flush()
            return "".join(buf)
        if ch == "\x03":  # Ctrl+C
            out.write("\n")
            out.flush()
            raise KeyboardInterrupt
        if ch in ("\x04", "\x1a"):  # Ctrl+D / Ctrl+Z
            out.write("\n")
            out.flush()
            raise EOFError
        if ch in ("\x08", "\x7f"):  # Backspace
            if buf:
                buf.pop()
                redraw()
            continue
        if ch in ("\x00", "\xe0"):  # Teclas especiales (flechas)
            code = msvcrt.getwch()
            if code == "H" and history:  # Arriba
                hist_idx = max(0, hist_idx - 1)
                buf = list(history[hist_idx])
                redraw()
            elif code == "P" and history:  # Abajo
                hist_idx = min(len(history), hist_idx + 1)
                buf = list(history[hist_idx]) if hist_idx < len(history) else []
                redraw()
            continue
        if ch == "\t":
            current = "".join(buf)
            stripped = current.lstrip()
            if stripped.lower().startswith("price "):
                query = stripped[6:].strip()
                candidates = completer(query) if query else []
                if len(candidates) == 1:
                    buf = list(f"price {candidates[0]}")
                    redraw()
                elif len(candidates) > 1:
                    shared = _common_prefix(candidates)
                    if len(shared) > len(query):
                        buf = list(f"price {shared}")
                        redraw()
                    else:
                        out.write("\n")
                        for idx, cand in enumerate(candidates, start=1):
                            out.write(f"  {idx}) {cand}\n")
                        out.flush()
                        redraw()
            continue
        if ch.isprintable():
            buf.append(ch)
            out.write(ch)
            out.flush()


class ConsoleUI:
    """Bucle interactivo de comandos conectado a FeatureRegistry."""

    def __init__(
        self,
        registry: FeatureRegistry,
        stop_event: threading.Event | None = None,
        on_quit: Callable[[], None] | None = None,
        input_fn: Callable[[str], str] | None = None,
        completer: Callable[[str], list[str]] | None = None,
        output: TextIO | None = None,
    ) -> None:
        self.registry = registry
        self._stop_event = stop_event
        self._on_quit = on_quit
        self._input_fn = input_fn
        self._completer = completer
        self._output = output
        self._history: list[str] = []
        self._suggestions: list[str] = []

    def set_suggestions(self, names: list[str]) -> None:
        self._suggestions = list(names)

    def _out(self) -> TextIO:
        return self._output or sys.stdout

    def print_help(self) -> None:
        out = self._out()
        print("Comandos disponibles:", file=out)
        for name in self.registry.list_names():
            feat = self.registry.get(name)
            if feat is not None:
                print(f"  {feat.name:<8s} {feat.description}", file=out)
        print("  help     Muestra esta ayuda", file=out)
        print("  quit     Sale de TennoLens", file=out)
        if self._completer is not None:
            print("  (Usa Tab tras 'price ' para autocompletar nombres)", file=out)

    def dispatch_line(self, line: str) -> bool:
        """Procesa una línea de comando. Devuelve False cuando se pide salir."""
        raw = line.strip()
        if not raw:
            return True

        # Atajo numérico para elegir una de las últimas sugerencias mostradas
        if raw.isdigit() and self._suggestions:
            idx = int(raw) - 1
            if 0 <= idx < len(self._suggestions):
                chosen = self._suggestions[idx]
                price_feat = self.registry.get("price")
                if price_feat is not None:
                    price_feat.run([chosen])
                    return True

        parts = raw.split()
        cmd = parts[0].lower()
        args = parts[1:]

        if cmd in {"quit", "exit"}:
            if self._on_quit is not None:
                self._on_quit()
            return False

        if cmd in {"help", "?"}:
            self.print_help()
            return True

        feature = self.registry.get(cmd)
        if feature is None:
            print(
                f"Comando desconocido: {cmd!r}. Escribe 'help' para ver los comandos.",
                file=self._out(),
            )
            return True

        try:
            feature.run(args)
        except Exception as exc:
            print(f"Error ejecutando '{cmd}': {exc}", file=self._out())
        return True

    def _read_next_line(self) -> str:
        if self._input_fn is not None:
            return self._input_fn("relic> ")
        if (
            self._completer is not None
            and sys.platform == "win32"
            and sys.stdin.isatty()
            and sys.stdout.isatty()
        ):
            return _read_line_windows_tab("relic> ", self._completer, self._history, self._out())
        return input("relic> ")

    def run(self) -> None:
        """Lee comandos en bucle hasta 'quit', EOF o stop_event."""
        while self._stop_event is None or not self._stop_event.is_set():
            try:
                line = self._read_next_line()
            except (EOFError, KeyboardInterrupt):
                break
            if line.strip() and (not self._history or self._history[-1] != line.strip()):
                self._history.append(line.strip())
            if not self.dispatch_line(line):
                break
