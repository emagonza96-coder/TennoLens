"""Sesión compartida en tiempo de ejecución para modos GUI y CLI."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

from relicscanner.builds import (
    ArsenyxClient,
    BuildDetail,
    BuildsCatalog,
    BuildSummary,
    EquipmentItem,
    EquipmentMatch,
    UpgradeScanResult,
    UpgradeScreenScanner,
)
from relicscanner.capture.detector import RewardScreenDetector
from relicscanner.capture.hotkey import HotKeyListener, parse_hotkey
from relicscanner.capture.screen import ScreenCapturer
from relicscanner.core.config import AppConfig, RegionConfig, save_config
from relicscanner.core.pipeline import CaptureResult, ScanPipeline, SlotScanResult
from relicscanner.market.prices import PriceLookupService, PriceResult
from relicscanner.matching.catalog import CatalogItem
from relicscanner.matching.matcher import MatchResult
from relicscanner.ocr.base import OcrResult


class ScannerSession:
    """Coordina escaneo, búsqueda manual, detector automático, atajos y guardado seguro."""

    def __init__(
        self,
        config: AppConfig,
        config_path: Path,
        capturer: ScreenCapturer,
        scan_pipeline: ScanPipeline,
        price_service: PriceLookupService | None = None,
        save_full: bool = False,
        no_prices: bool = False,
        no_auto_detect: bool = False,
        builds_catalog: BuildsCatalog | None = None,
        builds_client: ArsenyxClient | None = None,
    ) -> None:
        self.config = config
        self.config_path = config_path
        self.capturer = capturer
        self.scan_pipeline = scan_pipeline
        self.price_service = price_service
        self.save_full = save_full
        self.no_prices = no_prices
        self.no_auto_detect = no_auto_detect
        self.builds_catalog = builds_catalog
        self.builds_client = builds_client

        self.stop_event = threading.Event()
        self._scan_lock = threading.Lock()
        self._builds_lock = threading.Lock()
        self._pause_lock = threading.Lock()
        self._pause_reasons: set[str] = set()
        self._detector: RewardScreenDetector | None = None
        self._det_stop = threading.Event()
        self._det_thread: threading.Thread | None = None
        self._hk_stop = threading.Event()
        self._hk_thread: threading.Thread | None = None

    def list_monitors(self) -> list[dict[str, int]]:
        return self.capturer.list_monitors()

    def resolve_monitor_rect(self, monitor_idx: int | None = None) -> dict[str, int]:
        idx = self.config.monitor if monitor_idx is None else monitor_idx
        monitors = self.capturer.list_monitors()
        if idx < 1 or idx >= len(monitors):
            available = max(0, len(monitors) - 1)
            raise ValueError(f"Monitor {idx} fuera de rango (disponibles: 1..{available})")
        return monitors[idx]

    def suggest(self, query: str) -> list[str]:
        matcher = self.scan_pipeline._ensure_search_matcher()
        matches = matcher.suggest(query, language=self.config.language, limit=5)
        return [m.display_name for m in matches]

    def lookup_manual(self, query: str) -> tuple[list[SlotScanResult], list[str]]:
        matcher = self.scan_pipeline._ensure_search_matcher()
        match = matcher.match(query, language=self.config.language)
        price_res = self.price_service.lookup_match(match) if self.price_service is not None else None
        slot = SlotScanResult(
            slot_index=0,
            ocr=OcrResult(text=query, confidence=1.0),
            match=match,
            price=price_res,
        )
        suggestions: list[str] = []
        if match.status in {"unrecognized", "uncertain"}:
            for cand in matcher.suggest(query, language=self.config.language, limit=5):
                if cand.display_name not in suggestions and cand.display_name != match.display_name:
                    suggestions.append(cand.display_name)
        return [slot], suggestions

    def execute_scan(
        self,
        source: str,
        detected_players: int | None = None,
        on_matched: Callable[[list[SlotScanResult]], None] | None = None,
        on_complete: Callable[[CaptureResult, list[SlotScanResult], str], None] | None = None,
        on_error: Callable[[str, Exception], None] | None = None,
    ) -> list[SlotScanResult]:
        if source == "auto" and self.is_relic_scanner_paused():
            return []
        override = detected_players if self.config.players == "auto" else None
        with self._scan_lock:
            try:
                def _has_relic_hit(candidates: list[SlotScanResult]) -> bool:
                    return any(
                        s.match.status in {"accepted", "non_tradable"}
                        for s in candidates
                    )

                def preview(_cap: CaptureResult, matched: list[SlotScanResult]) -> None:
                    if source == "auto" and not _has_relic_hit(matched):
                        return
                    if on_matched is not None and not self.no_prices:
                        on_matched(matched)

                capture, slots = self.scan_pipeline.run_once(
                    save_full=self.save_full,
                    players_override=override,
                    on_matched=preview,
                    skip_unmatched_prices=(source == "auto"),
                )
                if source == "auto" and not _has_relic_hit(slots):
                    return []
                label = source if detected_players is None else f"{source} · {len(slots)}p"
                if on_complete is not None:
                    on_complete(capture, slots, label)
                return slots
            except Exception as exc:
                if on_error is not None:
                    on_error(source, exc)
                return []

    def set_relic_scanner_paused(self, reason: str, paused: bool) -> bool:
        """Pausa temporalmente el escáner de reliquias mientras F7 o el buscador estén activos."""
        with self._pause_lock:
            if paused:
                self._pause_reasons.add(reason)
            else:
                self._pause_reasons.discard(reason)
            is_paused = bool(self._pause_reasons)
        if self._detector is not None:
            self._detector.set_paused(is_paused)
        return is_paused

    def is_relic_scanner_paused(self) -> bool:
        with self._pause_lock:
            return bool(self._pause_reasons)

    def notify_manual_scan(self) -> None:
        if self._detector is not None:
            self._detector.notify_manual_scan()

    def start_detector(self, on_detect: Callable[[int], None]) -> None:
        self.stop_detector()
        if self.no_auto_detect or not self.config.auto_detect.enabled:
            return
        self._det_stop = threading.Event()
        det = RewardScreenDetector(
            monitor=self.config.monitor,
            poll_hz=self.config.auto_detect.poll_hz,
            cooldown_s=self.config.auto_detect.cooldown_s,
            consecutive_hits=self.config.auto_detect.consecutive_hits,
            settle_delay_s=self.config.auto_detect.settle_delay_s,
        )
        det.set_paused(self.is_relic_scanner_paused())
        self._detector = det
        th = threading.Thread(target=det.run, args=(on_detect, self._det_stop), daemon=True)
        self._det_thread = th
        th.start()

    def stop_detector(self) -> None:
        self._det_stop.set()
        if self._det_thread is not None:
            self._det_thread.join(timeout=0.5)
            self._det_thread = None
        self._detector = None

    def start_hotkeys(
        self,
        bindings: list[tuple[str, Callable[[], None]]],
        on_error: Callable[[RuntimeError], None] | None = None,
    ) -> None:
        self.stop_hotkeys()
        if not bindings:
            return
        self._hk_stop = threading.Event()

        def worker() -> None:
            try:
                HotKeyListener().run_multi(bindings, stop_event=self._hk_stop)
            except RuntimeError as exc:
                if on_error is not None:
                    on_error(exc)

        th = threading.Thread(target=worker, daemon=True)
        self._hk_thread = th
        th.start()

    def stop_hotkeys(self) -> None:
        self._hk_stop.set()
        if self._hk_thread is not None:
            self._hk_thread.join(timeout=0.5)
            self._hk_thread = None

    def toggle_auto(self, enable: bool, on_detect: Callable[[int], None]) -> bool:
        updated = replace(
            self.config,
            auto_detect=replace(self.config.auto_detect, enabled=enable),
        )
        self.config = updated
        self.scan_pipeline.config = updated
        save_config(updated, self.config_path)
        self.start_detector(on_detect)
        return enable

    def apply_config(
        self,
        new_cfg: AppConfig,
        on_detect: Callable[[int], None],
        bindings_factory: Callable[[AppConfig], list[tuple[str, Callable[[], None]]]],
        on_hotkey_error: Callable[[RuntimeError], None] | None = None,
    ) -> dict[str, int]:
        """Valida monitor y atajos antes de persistir config.json y reiniciar workers."""
        parse_hotkey(new_cfg.hotkey)
        if new_cfg.search_hotkey:
            parse_hotkey(new_cfg.search_hotkey)
        if new_cfg.builds_hotkey:
            parse_hotkey(new_cfg.builds_hotkey)
        mon_rect = self.resolve_monitor_rect(new_cfg.monitor)

        save_config(new_cfg, self.config_path)
        self.config = new_cfg
        self.scan_pipeline.config = new_cfg
        self.scan_pipeline.reset_adaptive_hints()
        if self.builds_client is not None:
            self.builds_client.list_ttl_s = new_cfg.builds_cache_ttl_s
        self.start_detector(on_detect)
        self.start_hotkeys(bindings_factory(new_cfg), on_error=on_hotkey_error)
        return mon_rect

    # --- Builds / Pantalla de Mejoras ---

    def _ensure_builds_backend(self) -> tuple[BuildsCatalog, ArsenyxClient]:
        with self._builds_lock:
            if self.builds_catalog is None:
                self.builds_catalog = BuildsCatalog(cache_dir=self.config.cache_dir)
            self.builds_catalog.ensure_loaded()
            if self.builds_client is None:
                self.builds_client = ArsenyxClient(
                    cache_dir=self.config.cache_dir,
                    catalog=self.builds_catalog,
                    list_ttl_s=self.config.builds_cache_ttl_s,
                )
            return self.builds_catalog, self.builds_client

    def suggest_equipment(self, query: str, limit: int = 8) -> list[EquipmentItem]:
        catalog, _ = self._ensure_builds_backend()
        return catalog.suggest_equipment(query, language=self.config.language, limit=limit)

    def equipment_variants(self, item: EquipmentItem | None) -> list[EquipmentItem]:
        catalog, _ = self._ensure_builds_backend()
        return catalog.get_equipment_variants(item)

    def lookup_builds(
        self,
        query_or_unique_name: str,
        sort: str = "top",
        limit: int = 24,
    ) -> tuple[EquipmentMatch, list[BuildSummary], list[EquipmentItem]]:
        catalog, client = self._ensure_builds_backend()
        raw = query_or_unique_name.strip()
        if raw.startswith("/Lotus/"):
            item = catalog.get_by_unique_name(raw)
            if item is not None:
                match = EquipmentMatch(
                    raw_text=raw,
                    normalized_text=raw.lower(),
                    item=item,
                    score=1.0,
                    status="accepted",
                    matched_language=self.config.builds_language,
                )
                return match, client.list_builds(item.unique_name, limit=limit, sort=sort), []
        match = catalog.match_equipment(raw, language=self.config.language)
        if match.item is None or match.status == "unrecognized":
            return match, [], catalog.suggest_equipment(raw, language=self.config.language, limit=6)
        builds = client.list_builds(match.item.unique_name, limit=limit, sort=sort)
        return match, builds, []

    def load_build_detail(self, slug: str) -> BuildDetail:
        _, client = self._ensure_builds_backend()
        return client.get_build(slug)

    def scan_upgrade_and_list_builds(
        self,
        sort: str = "top",
        limit: int = 24,
    ) -> tuple[UpgradeScanResult, list[BuildSummary], list[EquipmentItem]]:
        """Captura la pantalla de Mejoras, lee equipo+capacidad y consulta builds en Arsenyx."""
        catalog, client = self._ensure_builds_backend()
        full_shot = self.capturer.grab_region(
            monitor=self.config.monitor,
            region=RegionConfig(left=0.0, top=0.0, right=1.0, bottom=1.0),
        )
        scanner = UpgradeScreenScanner(
            ocr_engine=self.scan_pipeline.ocr_engine,
            catalog=catalog,
            ui_theme=self.config.ui_theme,
            language=self.config.language,
        )
        scan = scanner.scan_image(full_shot)
        if scan.match.item is None or scan.match.status == "unrecognized":
            sugg = catalog.suggest_equipment(scan.parsed_name or scan.raw_header, language=self.config.language, limit=6)
            return scan, [], sugg
        builds = client.list_builds(scan.match.item.unique_name, limit=limit, sort=sort)
        return scan, builds, []

    def set_ui_theme(self, ui_theme: str) -> None:
        """Cambia la paleta de Warframe sin reiniciar detector ni atajos."""
        updated = replace(self.config, ui_theme=ui_theme)
        save_config(updated, self.config_path)
        self.config = updated
        self.scan_pipeline.config = updated
        self.scan_pipeline.reset_adaptive_hints()

    @staticmethod
    def build_demo_slots() -> list[SlotScanResult]:
        """Genera 4 cartas de ejemplo para probar el overlay sin abrir Warframe."""
        samples = [
            ("forma", "Plano de Forma", "Forma Blueprint", False, "non_tradable", None, None, 0),
            ("lavos_prime_chassis_blueprint", "Plano de Chasis De Lavos Prime", "Lavos Prime Chassis Blueprint", True, "ok", 2, 3, 15),
            ("hydroid_prime_blueprint", "Plano de Hydroid Prime", "Hydroid Prime Blueprint", True, "ok", 12, 14, 45),
            ("epitaph_prime_receiver", "Receptor De Epitaph Prime", "Epitaph Prime Receiver", True, "ok", 7, 9, 45),
        ]
        slots: list[SlotScanResult] = []
        for idx, (slug, es, en, tradable, p_status, min_p, typ_p, duc) in enumerate(samples):
            item = CatalogItem(url_name=slug, name_en=en, name_es=es, tradable=tradable)
            m_status = "accepted" if tradable else "non_tradable"
            match = MatchResult(es, es.lower(), item, 1.0, m_status, "es")
            price = PriceResult(
                url_name=slug if tradable else None,
                display_name=es,
                status=p_status,  # type: ignore[arg-type]
                min_platinum=min_p,
                typical_platinum=typ_p,
                ducats=duc,
            )
            slots.append(SlotScanResult(idx, OcrResult(es, 1.0), match, price))
        return slots

    def capture_preview(self, monitor_idx: int, region: RegionConfig) -> Any:
        return self.capturer.grab_region(monitor=monitor_idx, region=region)

    def warmup(self) -> None:
        self.scan_pipeline.warmup()

    def shutdown(self) -> None:
        self.stop_event.set()
        self.stop_detector()
        self.stop_hotkeys()
