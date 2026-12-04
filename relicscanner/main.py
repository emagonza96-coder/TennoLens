"""Punto de entrada CLI y GUI de escritorio para RelicScanner."""

from __future__ import annotations

import argparse
import shutil
import sys
import threading
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from PIL import Image

from relicscanner.capture.hotkey import HotKeyListener, parse_hotkey
from relicscanner.capture.screen import ScreenCapturer
from relicscanner.core.config import AppConfig, _parse_players, load_config, load_or_create_config
from relicscanner.core.features import FeatureRegistry
from relicscanner.core.pipeline import CapturePipeline, CaptureResult, ScanPipeline, SlotScanResult
from relicscanner.core.runtime import ScannerSession
from relicscanner.market import MarketClient, PriceLookupService
from relicscanner.matching.catalog import ItemCatalog
from relicscanner.ocr import WARFRAME_UI_THEMES, create_ocr_engine
from relicscanner.ui.app_window import RelicScannerApp
from relicscanner.ui.builds_hud import BuildsHudOverlay
from relicscanner.ui.console import ConsoleUI, PriceFeature, ScanFeature, format_console_slot
from relicscanner.ui.overlay import PriceOverlay
from relicscanner.ui.theme import ensure_ico_file
from relicscanner.ui.win_tray import WinTrayIcon


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tennolens",
        description="TennoLens: app de escritorio y CLI pasiva para Warframe.",
    )
    parser.add_argument("--config", default="config.json", help="Ruta al config.json")
    parser.add_argument("--full", action="store_true", help="Guarda la pantalla completa del monitor.")
    parser.add_argument("--hotkey", help="Sobrescribe el atajo configurado (ej. F10, Ctrl+F12).")
    parser.add_argument(
        "--search-hotkey",
        help="Sobrescribe el atajo del buscador flotante (ej. F9, Ctrl+F9 o '' para desactivar).",
    )
    parser.add_argument(
        "--builds-hotkey",
        help="Sobrescribe el atajo del consultor de builds en Mejoras (ej. F7 o '' para desactivar).",
    )
    parser.add_argument("--monitor", type=int, help="Sobrescribe el índice del monitor (1 = principal).")
    parser.add_argument("--players", help="Número de jugadores/cartas (auto o 1..4).")
    parser.add_argument("--language", choices=("auto", "es", "en"), help="Idioma del OCR y catálogo.")
    parser.add_argument(
        "--ui-theme",
        choices=tuple(WARFRAME_UI_THEMES.keys()),
        help="Paleta de UI de Warframe (auto o tema específico para acelerar OCR).",
    )
    parser.add_argument("--ocr", help="Motor OCR a usar (auto, winocr, rapidocr).")
    parser.add_argument("--once", action="store_true", help="Captura y escanea una vez y sale.")
    parser.add_argument("--capture-only", action="store_true", help="Solo captura imagen sin OCR/catálogo.")
    parser.add_argument("--no-prices", action="store_true", help="Omite la consulta de precios en warframe.market.")
    parser.add_argument("--no-overlay", action="store_true", help="Muestra resultados solo en consola.")
    parser.add_argument("--no-auto-detect", action="store_true", help="Desactiva la detección automática.")
    parser.add_argument("--no-console", action="store_true", help="Desactiva el bucle de comandos en consola.")
    parser.add_argument("--cli", action="store_true", help="Usa modo consola clásico sin ventana principal.")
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
        search_hotkey=args.search_hotkey.strip() if args.search_hotkey is not None else cfg.search_hotkey,
        builds_hotkey=args.builds_hotkey.strip() if args.builds_hotkey is not None else cfg.builds_hotkey,
        monitor=args.monitor if args.monitor is not None else cfg.monitor,
        players=players,
        language=args.language if args.language is not None else cfg.language,
        ui_theme=args.ui_theme if args.ui_theme is not None else cfg.ui_theme,
        ocr_engine=args.ocr if args.ocr is not None else cfg.ocr_engine,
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


def _show_once_in_overlay(slots: list[SlotScanResult], cfg: AppConfig, mon_rect: dict[str, int]) -> None:
    overlay = PriceOverlay(
        monitor_rect=mon_rect,
        corner=cfg.overlay.corner,
        seconds=cfg.overlay.seconds,
        price_mode=cfg.market.price_mode,
        auto_exit_on_hide=True,
    )
    overlay.post_results(slots)
    overlay.run()


def _seed_bundled_catalog(cache_dir: Path) -> None:
    target = cache_dir / "catalog.json"
    if target.is_file():
        return
    meipass = getattr(sys, "_MEIPASS", None)
    candidates = [
        Path("cache/catalog.json"),
        Path(sys.executable).resolve().parent / "cache" / "catalog.json",
    ]
    if meipass:
        candidates.append(Path(meipass) / "cache" / "catalog.json")
    for src in candidates:
        if src.is_file():
            cache_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, target)
            return


def _resolve_app_icon() -> Path | None:
    candidates = [
        Path("assets/relicscanner.ico"),
        Path(sys.executable).resolve().parent / "assets" / "relicscanner.ico",
    ]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "assets" / "relicscanner.ico")
    for path in candidates:
        if path.is_file():
            return path
    try:
        return ensure_ico_file(Path("assets/relicscanner.ico"))
    except Exception:
        return None


def _run_desktop_app(session: ScannerSession, ocr_name: str) -> int:
    app_box: list[RelicScannerApp | None] = [None]
    tray_box: list[WinTrayIcon | None] = [None]
    mon_rect = session.resolve_monitor_rect()

    def search_and_display(query: str) -> tuple[list[SlotScanResult], list[str]]:
        slots, suggestions = session.lookup_manual(query)
        ov = app_box[0].overlay if app_box[0] is not None else None
        if ov is not None:
            ov.post_results(slots)
        return slots, suggestions

    def submit_overlay_search(query: str) -> None:
        slots, suggestions = search_and_display(query)
        if app_box[0] is not None:
            app_box[0].post_results(f"busqueda: {query}", slots, suggestions=suggestions)

    def run_scan(source: str, detected_players: int | None = None) -> None:
        session.execute_scan(
            source,
            detected_players=detected_players,
            on_matched=lambda matched: (
                app_box[0].overlay.post_results(matched)
                if app_box[0] is not None and app_box[0].overlay is not None
                else None
            ),
            on_complete=lambda _cap, slots, label: (
                app_box[0].overlay.post_results(slots)
                if app_box[0] is not None and app_box[0].overlay is not None
                else None,
                app_box[0].post_results(
                    label, slots, duration_ms=session.scan_pipeline.last_scan_ms
                )
                if app_box[0] is not None
                else None,
            ),
            on_error=lambda src, exc: (
                app_box[0].post_status(f"Error ({src}): {exc}") if app_box[0] is not None else None
            ),
        )

    def on_manual() -> None:
        session.notify_manual_scan()
        run_scan("manual")

    def on_auto(count: int) -> None:
        run_scan("auto", detected_players=count)

    def make_bindings(cur_cfg: AppConfig) -> list[tuple[str, Callable[[], None]]]:
        bindings: list[tuple[str, Callable[[], None]]] = [(cur_cfg.hotkey, on_manual)]
        ov = app_box[0].overlay if app_box[0] is not None else None
        if cur_cfg.search_hotkey and ov is not None:
            bindings.append((cur_cfg.search_hotkey, ov.open_search))
        bp = app_box[0].builds_popup if app_box[0] is not None else None
        if cur_cfg.builds_hotkey and bp is not None:
            bindings.append((cur_cfg.builds_hotkey, bp.trigger_scan))
        return bindings

    def report_hk_err(exc: RuntimeError) -> None:
        if app_box[0] is not None:
            app_box[0].post_status(f"Atajo no disponible: {exc}")

    def apply_config(new_cfg: AppConfig) -> None:
        new_mon = session.apply_config(new_cfg, on_detect=on_auto, bindings_factory=make_bindings, on_hotkey_error=report_hk_err)
        ov = app_box[0].overlay if app_box[0] is not None else None
        if ov is not None:
            ov.update_settings(
                monitor_rect=new_mon,
                corner=new_cfg.overlay.corner,
                seconds=new_cfg.overlay.seconds,
                price_mode=new_cfg.market.price_mode,
            )
        bp = app_box[0].builds_popup if app_box[0] is not None else None
        if bp is not None:
            bp.update_settings(
                monitor_rect=new_mon,
                hotkey_label=new_cfg.builds_hotkey or "—",
                language=new_cfg.builds_language,
            )
        if app_box[0] is not None and app_box[0]._builds_panel is not None:
            bpanel = app_box[0]._builds_panel
            if new_cfg.builds_language in {"es", "en"} and bpanel.language != new_cfg.builds_language:
                bpanel.language = new_cfg.builds_language
                bpanel._lang_btn_var.set(f"Mods: {bpanel.language.upper()}")
        if tray_box[0] is not None:
            tray_box[0].update_labels(
                new_cfg.hotkey,
                new_cfg.search_hotkey or "—",
                builds_label=new_cfg.builds_hotkey or "—",
            )

    def test_overlay() -> None:
        ov = app_box[0].overlay if app_box[0] is not None else None
        if ov is not None:
            demo = session.build_demo_slots()
            ov.post_results(demo)
            if app_box[0] is not None:
                app_box[0].post_results("vista previa", demo)

    def notify_hidden_to_tray() -> None:
        if tray_box[0] is not None:
            cur = session.config
            search_txt = f" · {cur.search_hotkey} buscar" if cur.search_hotkey else ""
            builds_txt = f" · {cur.builds_hotkey} builds" if cur.builds_hotkey else ""
            tray_box[0].notify(
                "TennoLens sigue activo",
                f"{cur.hotkey} escanear{search_txt}{builds_txt}. Clic derecho aquí para abrir o salir.",
            )

    def shutdown_gui() -> None:
        session.shutdown()
        if tray_box[0] is not None:
            tray_box[0].stop()

    icon_path = _resolve_app_icon()
    app = RelicScannerApp(
        config=session.config,
        monitors=session.list_monitors(),
        ocr_name=ocr_name,
        suggest_fn=session.suggest,
        on_manual_scan=on_manual,
        on_search_query=search_and_display,
        on_toggle_auto=lambda enable: (
            res := session.toggle_auto(enable, on_detect=on_auto),
            tray_box[0].refresh_tooltip() if tray_box[0] is not None else None,
            res,
        )[2],
        on_apply_config=apply_config,
        on_capture_preview=session.capture_preview,
        on_quit=shutdown_gui,
        on_change_ui_theme=session.set_ui_theme,
        on_test_overlay=test_overlay,
        on_hide_to_tray=notify_hidden_to_tray,
        icon_path=icon_path,
        overlay=None,
        builds_suggest_fn=session.suggest_equipment,
        builds_lookup_fn=session.lookup_builds,
        builds_detail_fn=session.load_build_detail,
        builds_scan_fn=session.scan_upgrade_and_list_builds,
        builds_variants_fn=session.equipment_variants,
    )
    def set_overlay_pause(reason: str, active: bool) -> None:
        paused_now = session.set_relic_scanner_paused(reason, active)
        if app_box[0] is not None:
            if paused_now:
                app_box[0].post_status("Escáner de reliquias en pausa temporal (F7/buscar activo).")
            else:
                app_box[0].post_status(app_box[0]._ready_footer_text())

    app.overlay = PriceOverlay(
        monitor_rect=mon_rect,
        corner=session.config.overlay.corner,
        seconds=session.config.overlay.seconds,
        price_mode=session.config.market.price_mode,
        suggest_fn=session.suggest,
        on_search_submit=submit_overlay_search,
        on_search_active_change=lambda active: set_overlay_pause("search", active),
        master=app.root,
    )
    app.builds_popup = BuildsHudOverlay(
        master=app.root,
        monitor_rect=mon_rect,
        suggest_equipment_fn=session.suggest_equipment,
        lookup_builds_fn=session.lookup_builds,
        load_detail_fn=session.load_build_detail,
        scan_upgrade_fn=session.scan_upgrade_and_list_builds,
        variants_fn=session.equipment_variants,
        initial_language=session.config.builds_language,
        scan_hotkey_label=session.config.builds_hotkey or "—",
        on_active_change=lambda active: set_overlay_pause("builds", active),
    )
    app_box[0] = app

    tray = WinTrayIcon(
        icon_path=icon_path,
        on_show=app.show_window,
        on_search=app.overlay.open_search,
        on_scan=on_manual,
        on_builds=app.builds_popup.trigger_scan,
        on_toggle_auto=lambda: app.post_auto_state(
            session.toggle_auto(not session.config.auto_detect.enabled, on_detect=on_auto)
        ),
        on_quit=app.request_quit,
        is_auto_enabled=lambda: session.config.auto_detect.enabled,
        scan_label=session.config.hotkey,
        search_label=session.config.search_hotkey or "—",
        builds_label=session.config.builds_hotkey or "—",
    )
    tray_box[0] = tray
    app.has_tray = tray.start()
    app._refresh_header()

    session.start_detector(on_auto)
    session.start_hotkeys(make_bindings(session.config), on_error=report_hk_err)

    def warmup_worker() -> None:
        session.warmup()
        try:
            session._ensure_builds_backend()
        except Exception:
            pass
        if app_box[0] is not None:
            search_hint = session.config.search_hotkey or "la barra"
            builds_hint = f" / {session.config.builds_hotkey} builds" if session.config.builds_hotkey else ""
            count = session.scan_pipeline.last_catalog_count
            cat_txt = f"{count} ítems · " if count else ""
            app_box[0].post_status(
                f"Listo · {cat_txt}{session.config.hotkey} escanear / {search_hint} buscar{builds_hint}."
            )
        if session.config.auto_check_updates and app_box[0] is not None:
            try:
                from relicscanner.core.updater import check_for_updates

                rel = check_for_updates()
                if rel is not None:
                    app_box[0].post_update_available(rel)
                    try:
                        if tray_box[0] is not None and app_box[0].root.state() == "withdrawn":
                            tray_box[0].notify(
                                f"Actualización disponible (v{rel.version})",
                                "Abre TennoLens desde la bandeja para ver las notas o instalar.",
                            )
                    except Exception:
                        pass
            except Exception:
                pass

    threading.Thread(target=warmup_worker, daemon=True).start()
    try:
        app.run()
    finally:
        shutdown_gui()
    return 0


def _run_cli_loop(session: ScannerSession, args: argparse.Namespace, ocr_name: str) -> int:
    cfg = session.config
    _, _, hotkey_label = parse_hotkey(cfg.hotkey)
    search_label = parse_hotkey(cfg.search_hotkey)[2] if cfg.search_hotkey else "desactivado"
    overlay: PriceOverlay | None = None

    def submit_overlay_search(query: str) -> None:
        feat = registry.get("price")
        if feat is not None:
            feat.run(query.split())

    if not args.no_overlay:
        mon_rect = session.resolve_monitor_rect()
        overlay = PriceOverlay(
            monitor_rect=mon_rect,
            corner=cfg.overlay.corner,
            seconds=cfg.overlay.seconds,
            price_mode=cfg.market.price_mode,
            suggest_fn=session.suggest,
            on_search_submit=submit_overlay_search,
        )

    def run_scan(source: str, detected_players: int | None = None) -> None:
        def done(capture: CaptureResult, slots: list[SlotScanResult], label: str) -> None:
            print(f"[{label}]")
            _print_capture(capture)
            _print_scan_results(slots, price_mode=session.config.market.price_mode)
            if overlay is not None:
                overlay.post_results(slots)

        session.execute_scan(
            source,
            detected_players=detected_players,
            on_matched=(lambda matched: overlay.post_results(matched)) if overlay is not None else None,
            on_complete=done,
            on_error=lambda src, exc: print(f"Error durante el escaneo ({src}): {exc}", file=sys.stderr),
        )

    def on_manual() -> None:
        session.notify_manual_scan()
        run_scan("manual")

    registry = FeatureRegistry()
    registry.register(
        PriceFeature(
            get_matcher=session.scan_pipeline._ensure_matcher,
            price_service=session.price_service,
            language=cfg.language,
            price_mode=cfg.market.price_mode,
            on_result=(lambda slot: overlay.post_results([slot])) if overlay is not None else None,
        )
    )
    registry.register(ScanFeature(on_manual))

    def shutdown_cli() -> None:
        session.shutdown()
        if overlay is not None:
            overlay.close()

    console_enabled = (not args.no_console) and sys.stdin.isatty()
    console_ui = ConsoleUI(
        registry=registry,
        stop_event=session.stop_event,
        on_quit=shutdown_cli,
        completer=session.suggest,
    )
    price_feat = registry.get("price")
    if isinstance(price_feat, PriceFeature):
        price_feat._on_suggestions = console_ui.set_suggestions

    auto_desc = f"{cfg.auto_detect.poll_hz:g}Hz, cooldown {cfg.auto_detect.cooldown_s:g}s" if not session.no_auto_detect and cfg.auto_detect.enabled else "desactivado"
    mode_desc = f"Overlay ({cfg.overlay.corner}, {cfg.overlay.seconds}s)" if overlay else "Solo consola"
    search_desc = search_label if overlay is not None else "solo consola"
    print(
        f"RelicScanner listo | Monitor: {cfg.monitor} | Jugadores: {cfg.players} | "
        f"{mode_desc} | Auto: {auto_desc} | OCR: {ocr_name} | Escanear: {hotkey_label} | Buscar: {search_desc}"
    )
    if console_enabled:
        print(f"Atajos: {hotkey_label} (escanear), {search_desc} (buscador) | Consola: price <nombre>, scan, help, quit.")

    session.start_detector(lambda count: run_scan("auto", detected_players=count))
    threading.Thread(target=session.warmup, daemon=True).start()

    worker_error: list[str] = []
    bindings: list[tuple[str, Callable[[], None]]] = [(cfg.hotkey, on_manual)]
    if overlay is not None and cfg.search_hotkey:
        bindings.append((cfg.search_hotkey, overlay.open_search))

    def on_hk_err(exc: RuntimeError) -> None:
        worker_error.append(str(exc))
        shutdown_cli()

    try:
        if overlay is not None:
            session.start_hotkeys(bindings, on_error=on_hk_err)
            if console_enabled:
                threading.Thread(target=console_ui.run, daemon=True).start()
            overlay.run()
        elif console_enabled:
            session.start_hotkeys(bindings, on_error=on_hk_err)
            console_ui.run()
        else:
            HotKeyListener().run_multi(bindings, stop_event=session.stop_event)
    except KeyboardInterrupt:
        print("\nSaliendo de RelicScanner.")
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    finally:
        session.shutdown()

    if worker_error:
        print(f"Error: {worker_error[0]}", file=sys.stderr)
        return 1
    return 0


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
        if args.config == "config.json":
            loaded_cfg, active_config_path = load_or_create_config(args.config)
        else:
            loaded_cfg, active_config_path = load_config(args.config), Path(args.config)
        cfg = _apply_overrides(loaded_cfg, args)
        _, _, hotkey_label = parse_hotkey(cfg.hotkey)
        if cfg.search_hotkey:
            parse_hotkey(cfg.search_hotkey)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error de configuración: {exc}", file=sys.stderr)
        return 2

    _seed_bundled_catalog(cfg.cache_dir)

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
        dummy_pipe = ScanPipeline(cfg, capturer, ocr_engine=None, catalog=catalog, price_service=price_service)  # type: ignore[arg-type]
        shown: list[SlotScanResult] = []
        PriceFeature(
            get_matcher=dummy_pipe._ensure_matcher,
            price_service=price_service,
            language=cfg.language,
            price_mode=cfg.market.price_mode,
            on_result=shown.append if args.show_overlay else None,
        ).run(args.price)
        if args.show_overlay and shown:
            mon_rect = ScannerSession(cfg, active_config_path, capturer, dummy_pipe).resolve_monitor_rect()
            _show_once_in_overlay(shown, cfg, mon_rect)
        return 0

    try:
        ocr_engine = create_ocr_engine(cfg.ocr_engine)
    except Exception as exc:
        print(f"Error inicializando OCR: {exc}", file=sys.stderr)
        return 2

    scan_pipeline = ScanPipeline(cfg, capturer, ocr_engine, catalog, price_service=price_service)
    session = ScannerSession(
        config=cfg,
        config_path=active_config_path,
        capturer=capturer,
        scan_pipeline=scan_pipeline,
        price_service=price_service,
        save_full=args.full,
        no_prices=args.no_prices,
        no_auto_detect=args.no_auto_detect,
    )

    if args.scan_image is not None:
        if not args.scan_image.is_file():
            print(f"Imagen no encontrada: {args.scan_image}", file=sys.stderr)
            return 2
        with Image.open(args.scan_image) as img:
            results = scan_pipeline.scan_image(img)
        print(f"Escaneo de {args.scan_image} (OCR={ocr_engine.name}, jugadores={cfg.players}):")
        _print_scan_results(results, price_mode=cfg.market.price_mode)
        if args.show_overlay:
            _show_once_in_overlay(results, cfg, session.resolve_monitor_rect())
        return 0

    if args.once:
        try:
            capture, slots = scan_pipeline.run_once(save_full=args.full)
            _print_capture(capture)
            _print_scan_results(slots, price_mode=cfg.market.price_mode)
            if args.show_overlay:
                _show_once_in_overlay(slots, cfg, session.resolve_monitor_rect())
        except Exception as exc:
            print(f"Error durante el escaneo: {exc}", file=sys.stderr)
            return 1
        return 0

    try:
        if not args.cli and not args.no_overlay and not args.no_console:
            return _run_desktop_app(session, ocr_engine.name)
        return _run_cli_loop(session, args, ocr_engine.name)
    except ValueError as exc:
        print(f"Error de monitor: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
