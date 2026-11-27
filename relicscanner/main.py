"""Punto de entrada CLI de RelicScanner (Fases 1–6: completo con consola y mercado simple)."""

from __future__ import annotations

import argparse
import sys
import threading
from dataclasses import replace
from pathlib import Path

from PIL import Image

from relicscanner.capture.detector import RewardScreenDetector
from relicscanner.capture.hotkey import HotKeyListener, parse_hotkey
from relicscanner.capture.screen import ScreenCapturer
from relicscanner.core.config import AppConfig, _parse_players, load_config
from relicscanner.core.features import FeatureRegistry
from relicscanner.core.pipeline import CapturePipeline, CaptureResult, ScanPipeline, SlotScanResult
from relicscanner.market import MarketClient, PriceLookupService
from relicscanner.matching.catalog import ItemCatalog
from relicscanner.ocr import create_ocr_engine
from relicscanner.ui.console import ConsoleUI, PriceFeature, ScanFeature, complete_price_query, format_console_slot
from relicscanner.ui.overlay import PriceOverlay


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="relicscanner",
        description="RelicScanner: captura calibrada, OCR, precios, overlay, auto-detección y consola.",
    )
    parser.add_argument("--config", default="config.json", help="Ruta al config.json")
    parser.add_argument("--full", action="store_true", help="Guarda la pantalla completa del monitor.")
    parser.add_argument("--hotkey", help="Sobrescribe el atajo configurado (ej. F10, Ctrl+F12).")
    parser.add_argument(
        "--search-hotkey",
        help="Sobrescribe el atajo del buscador flotante (ej. F9, Ctrl+F9 o '' para desactivar).",
    )
    parser.add_argument("--monitor", type=int, help="Sobrescribe el índice del monitor (1 = principal).")
    parser.add_argument("--players", help="Número de jugadores/cartas (auto o 1..4).")
    parser.add_argument("--language", choices=("auto", "es", "en"), help="Idioma del OCR y catálogo.")
    parser.add_argument("--ocr", help="Motor OCR a usar (auto, winocr, rapidocr, easyocr).")
    parser.add_argument("--once", action="store_true", help="Captura y escanea una vez y sale.")
    parser.add_argument("--capture-only", action="store_true", help="Solo captura imagen sin OCR/catálogo.")
    parser.add_argument("--no-prices", action="store_true", help="Omite la consulta de precios en warframe.market.")
    parser.add_argument("--no-overlay", action="store_true", help="Muestra resultados solo en consola.")
    parser.add_argument("--no-auto-detect", action="store_true", help="Desactiva la detección automática.")
    parser.add_argument("--no-console", action="store_true", help="Desactiva el bucle de comandos en consola.")
    parser.add_argument("--show-overlay", action="store_true", help="Muestra el overlay tras --scan-image, --once o --price.")
    parser.add_argument("--price", nargs="+", help="Consulta manual de precio por nombre y sale.")
    parser.add_argument(
        "--scan-image",
        nargs="?",
        const=Path("captures/latest.png"),
        type=Path,
        help="Escanea una captura PNG (por defecto captures/latest.png) y sale.",
    )
    parser.add_argument("--refresh-catalog", action="store_true", help="Fuerza descarga del catálogo.")
    parser.add_argument("--list-monitors", action="store_true", help="Lista monitores físicos y sale.")
    return parser


def _print_capture(result: CaptureResult) -> None:
    box = result.crop_box
    print(
        f"[{result.timestamp:%H:%M:%S}] Captura guardada en {result.cropped_path} "
        f"y {result.latest_path} ({box['width']}x{box['height']} en {box['left']},{box['top']})"
    )
    if result.full_path and result.latest_full_path:
        print(f"           Pantalla completa en {result.full_path} y {result.latest_full_path}")


def _print_scan_results(slots: list[SlotScanResult], price_mode: str = "realistic") -> None:
    for slot in slots:
        print(format_console_slot(slot, price_mode=price_mode))


def _apply_overrides(cfg: AppConfig, args: argparse.Namespace) -> AppConfig:
    players = _parse_players(args.players) if args.players is not None else cfg.players
    return replace(
        cfg,
        hotkey=args.hotkey if args.hotkey is not None else cfg.hotkey,
        search_hotkey=(
            args.search_hotkey.strip() if args.search_hotkey is not None else cfg.search_hotkey
        ),
        monitor=args.monitor if args.monitor is not None else cfg.monitor,
        players=players,
        language=args.language if args.language is not None else cfg.language,
        ocr_engine=args.ocr if args.ocr is not None else cfg.ocr_engine,
    )


def _resolve_monitor_rect(capturer: ScreenCapturer, monitor_idx: int) -> dict[str, int]:
    monitors = capturer.list_monitors()
    if monitor_idx < 1 or monitor_idx >= len(monitors):
        available = max(0, len(monitors) - 1)
        raise ValueError(f"Monitor {monitor_idx} fuera de rango (disponibles: 1..{available})")
    return monitors[monitor_idx]


def _show_once_in_overlay(
    slots: list[SlotScanResult],
    cfg: AppConfig,
    monitor_rect: dict[str, int],
) -> None:
    overlay = PriceOverlay(
        monitor_rect=monitor_rect,
        corner=cfg.overlay.corner,
        seconds=cfg.overlay.seconds,
        price_mode=cfg.market.price_mode,
        auto_exit_on_hide=True,
    )
    overlay.post_results(slots)
    overlay.run()


def _build_detector(cfg: AppConfig, disabled_by_cli: bool) -> RewardScreenDetector | None:
    if disabled_by_cli or not cfg.auto_detect.enabled:
        return None
    return RewardScreenDetector(
        monitor=cfg.monitor,
        poll_hz=cfg.auto_detect.poll_hz,
        cooldown_s=cfg.auto_detect.cooldown_s,
        consecutive_hits=cfg.auto_detect.consecutive_hits,
        settle_delay_s=cfg.auto_detect.settle_delay_s,
    )


def _build_price_service(cfg: AppConfig, disabled: bool) -> PriceLookupService | None:
    if disabled:
        return None
    market_client = MarketClient(
        platform=cfg.market.platform,
        crossplay=cfg.market.crossplay,
        cache_ttl_s=cfg.market.cache_ttl_s,
        stats_ttl_s=cfg.market.stats_ttl_s,
        cache_dir=cfg.cache_dir,
    )
    return PriceLookupService(market_client, max_workers=3)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    capturer = ScreenCapturer()

    if args.list_monitors:
        monitors = capturer.list_monitors()
        print("Monitores detectados (coordenadas físicas):")
        for idx, mon in enumerate(monitors):
            tag = " (escritorio virtual completo)" if idx == 0 else ""
            print(f"  [{idx}] {mon['width']}x{mon['height']} en ({mon['left']}, {mon['top']}){tag}")
        return 0

    try:
        cfg = _apply_overrides(load_config(args.config), args)
        _, _, hotkey_label = parse_hotkey(cfg.hotkey)
        search_label = parse_hotkey(cfg.search_hotkey)[2] if cfg.search_hotkey else "desactivado"
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error de configuración: {exc}", file=sys.stderr)
        return 2

    if args.capture_only:
        cap_pipeline = CapturePipeline(cfg, capturer)
        if args.once:
            try:
                _print_capture(cap_pipeline.run_once(save_full=args.full))
            except Exception as exc:
                print(f"Error durante la captura: {exc}", file=sys.stderr)
                return 1
            return 0

        def on_cap_trigger() -> None:
            try:
                _print_capture(cap_pipeline.run_once(save_full=args.full))
            except Exception as exc:
                print(f"Error durante la captura: {exc}", file=sys.stderr)

        print(f"RelicScanner (solo captura) | Monitor: {cfg.monitor} | Atajo: {hotkey_label}")
        try:
            HotKeyListener().run(cfg.hotkey, on_cap_trigger)
        except KeyboardInterrupt:
            print("\nSaliendo de RelicScanner.")
        except RuntimeError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        return 0

    catalog = ItemCatalog(cache_dir=cfg.cache_dir, platform=cfg.market.platform)
    if args.refresh_catalog:
        catalog.load(force_refresh=True)

    price_service = _build_price_service(cfg, disabled=args.no_prices)

    if args.price is not None:
        # Consulta manual directa sin inicializar OCR.
        dummy_pipe = ScanPipeline(cfg, capturer, ocr_engine=None, catalog=catalog, price_service=price_service)  # type: ignore[arg-type]
        shown: list[SlotScanResult] = []
        price_feat = PriceFeature(
            get_matcher=dummy_pipe._ensure_matcher,
            price_service=price_service,
            language=cfg.language,
            price_mode=cfg.market.price_mode,
            on_result=shown.append if args.show_overlay else None,
        )
        price_feat.run(args.price)
        if args.show_overlay and shown:
            mon_rect = _resolve_monitor_rect(capturer, cfg.monitor)
            _show_once_in_overlay(shown, cfg, mon_rect)
        return 0

    try:
        ocr_engine = create_ocr_engine(cfg.ocr_engine)
    except Exception as exc:
        print(f"Error inicializando OCR: {exc}", file=sys.stderr)
        return 2

    scan_pipeline = ScanPipeline(cfg, capturer, ocr_engine, catalog, price_service=price_service)

    if args.scan_image is not None:
        if not args.scan_image.is_file():
            print(f"Imagen no encontrada: {args.scan_image}", file=sys.stderr)
            return 2
        with Image.open(args.scan_image) as img:
            results = scan_pipeline.scan_image(img)
        print(f"Escaneo de {args.scan_image} (OCR={ocr_engine.name}, jugadores={cfg.players}):")
        _print_scan_results(results, price_mode=cfg.market.price_mode)
        if args.show_overlay:
            mon_rect = _resolve_monitor_rect(capturer, cfg.monitor)
            _show_once_in_overlay(results, cfg, mon_rect)
        return 0

    if args.once:
        try:
            capture, slots = scan_pipeline.run_once(save_full=args.full)
            _print_capture(capture)
            _print_scan_results(slots, price_mode=cfg.market.price_mode)
            if args.show_overlay:
                mon_rect = _resolve_monitor_rect(capturer, cfg.monitor)
                _show_once_in_overlay(slots, cfg, mon_rect)
        except Exception as exc:
            print(f"Error durante el escaneo: {exc}", file=sys.stderr)
            return 1
        return 0

    detector = _build_detector(cfg, disabled_by_cli=args.no_auto_detect)
    scan_lock = threading.Lock()
    stop_event = threading.Event()
    overlay: PriceOverlay | None = None
    suggest_fn = lambda q: complete_price_query(
        q, scan_pipeline._ensure_matcher(), language=cfg.language
    )

    def submit_overlay_search(query: str) -> None:
        feat = registry.get("price")
        if feat is not None:
            feat.run(query.split())

    if not args.no_overlay:
        try:
            mon_rect = _resolve_monitor_rect(capturer, cfg.monitor)
        except ValueError as exc:
            print(f"Error de monitor: {exc}", file=sys.stderr)
            return 2
        overlay = PriceOverlay(
            monitor_rect=mon_rect,
            corner=cfg.overlay.corner,
            seconds=cfg.overlay.seconds,
            price_mode=cfg.market.price_mode,
            suggest_fn=suggest_fn,
            on_search_submit=submit_overlay_search,
        )

    def execute_scan(source: str, detected_players: int | None = None) -> None:
        override = detected_players if cfg.players == "auto" else None
        with scan_lock:
            try:
                def show_preview(_cap: CaptureResult, matched_slots: list[SlotScanResult]) -> None:
                    if overlay is not None and not args.no_prices:
                        overlay.post_results(matched_slots)

                capture, slots = scan_pipeline.run_once(
                    save_full=args.full,
                    players_override=override,
                    on_matched=show_preview,
                )
                print(f"[{source}]" if detected_players is None else f"[{source} · {len(slots)}p]")
                _print_capture(capture)
                _print_scan_results(slots, price_mode=cfg.market.price_mode)
                if overlay is not None:
                    overlay.post_results(slots)
            except Exception as exc:
                print(f"Error durante el escaneo ({source}): {exc}", file=sys.stderr)

    def on_hotkey_trigger() -> None:
        if detector is not None:
            detector.notify_manual_scan()
        execute_scan("manual")

    def on_auto_detect(count: int) -> None:
        execute_scan("auto", detected_players=count)

    registry = FeatureRegistry()
    registry.register(
        PriceFeature(
            get_matcher=scan_pipeline._ensure_matcher,
            price_service=price_service,
            language=cfg.language,
            price_mode=cfg.market.price_mode,
            on_result=(lambda slot: overlay.post_results([slot])) if overlay is not None else None,
        )
    )
    registry.register(ScanFeature(on_hotkey_trigger))

    def shutdown_all() -> None:
        stop_event.set()
        if overlay is not None:
            overlay.close()

    console_enabled = (not args.no_console) and sys.stdin.isatty()
    console_ui = ConsoleUI(
        registry=registry,
        stop_event=stop_event,
        on_quit=shutdown_all,
        completer=(
            lambda q: complete_price_query(q, scan_pipeline._ensure_matcher(), language=cfg.language)
        ),
    )
    price_feat = registry.get("price")
    if isinstance(price_feat, PriceFeature):
        price_feat._on_suggestions = console_ui.set_suggestions

    auto_desc = f"{cfg.auto_detect.poll_hz:g}Hz, cooldown {cfg.auto_detect.cooldown_s:g}s" if detector else "desactivado"
    mode_desc = f"Overlay ({cfg.overlay.corner}, {cfg.overlay.seconds}s)" if overlay else "Solo consola"
    search_desc = search_label if overlay is not None else "solo consola"
    print(
        f"RelicScanner listo | Monitor: {cfg.monitor} | Jugadores: {cfg.players} | "
        f"{mode_desc} | Auto: {auto_desc} | OCR: {ocr_engine.name} | "
        f"Escanear: {hotkey_label} | Buscar: {search_desc}"
    )
    if console_enabled:
        print(
            f"Atajos: {hotkey_label} (escanear), {search_desc} (buscador flotante) | "
            "Consola: price <nombre> (Tab autocompleta), scan, help, quit."
        )
    else:
        print(
            f"Detección automática activa | Escanear: {hotkey_label} | Buscar: {search_desc} (Ctrl+C para salir)."
        )

    detector_thread: threading.Thread | None = None
    if detector is not None:
        detector_thread = threading.Thread(target=detector.run, args=(on_auto_detect, stop_event), daemon=True)
        detector_thread.start()

    threading.Thread(target=scan_pipeline.warmup, daemon=True).start()

    if overlay is None:
        worker_error: list[str] = []

        def hotkey_bg() -> None:
            try:
                HotKeyListener().run(cfg.hotkey, on_hotkey_trigger, stop_event=stop_event)
            except RuntimeError as exc:
                worker_error.append(str(exc))
                stop_event.set()

        if console_enabled:
            hk_thread = threading.Thread(target=hotkey_bg, daemon=True)
            hk_thread.start()
            try:
                console_ui.run()
            except KeyboardInterrupt:
                print("\nSaliendo de RelicScanner.")
            finally:
                stop_event.set()
                hk_thread.join(timeout=1.0)
                if detector_thread is not None:
                    detector_thread.join(timeout=1.0)
            if worker_error:
                print(f"Error: {worker_error[0]}", file=sys.stderr)
                return 1
            return 0

        try:
            HotKeyListener().run(cfg.hotkey, on_hotkey_trigger, stop_event=stop_event)
        except KeyboardInterrupt:
            print("\nSaliendo de RelicScanner.")
        except RuntimeError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            stop_event.set()
            return 1
        finally:
            stop_event.set()
            if detector_thread is not None:
                detector_thread.join(timeout=1.0)
        return 0

    worker_error_ov: list[str] = []

    def hotkey_worker() -> None:
        bindings: list[tuple[str, object]] = [(cfg.hotkey, on_hotkey_trigger)]
        if cfg.search_hotkey:
            bindings.append((cfg.search_hotkey, overlay.open_search))
        try:
            HotKeyListener().run_multi(bindings, stop_event=stop_event)  # type: ignore[arg-type]
        except RuntimeError as exc:
            worker_error_ov.append(str(exc))
            overlay.close()

    hotkey_thread = threading.Thread(target=hotkey_worker, daemon=True)
    hotkey_thread.start()

    if console_enabled:
        threading.Thread(target=console_ui.run, daemon=True).start()

    try:
        overlay.run()
    except KeyboardInterrupt:
        print("\nSaliendo de RelicScanner.")
    finally:
        stop_event.set()
        hotkey_thread.join(timeout=1.0)
        if detector_thread is not None:
            detector_thread.join(timeout=1.0)

    if worker_error_ov:
        print(f"Error: {worker_error_ov[0]}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
