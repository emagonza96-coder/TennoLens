"""Orquestación del flujo de captura, ranuras, OCR y matching (Fases 1 y 2)."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol

from PIL import Image

from relicscanner.capture.detector import FOOTER_REGION, detect_reward_cards_from_footer, detect_reward_cards_from_full_frame
from relicscanner.core.config import AppConfig, RegionConfig
from relicscanner.layout.slots import slice_mission_loot_slots, slice_reward_slots
from relicscanner.market.prices import PriceLookupService, PriceResult
from relicscanner.matching.catalog import (
    REQUIEM_REWARD_SLUGS,
    CatalogItem,
    ItemCatalog,
    is_relic_reward_item,
)
from relicscanner.matching.matcher import ItemMatcher, MatchResult, normalize_text
from relicscanner.ocr.base import OcrEngine, OcrResult
from relicscanner.ocr.preprocess import estimate_text_color, iter_slot_candidates, resolve_theme_rgb

_MISSION_RESOURCE_NOISE = frozenset(
    {
        "creditos",
        "credits",
        "endo",
        "oxium",
        "vestigios del vacio",
        "void traces",
        "ferrita",
        "ferrite",
        "nanoesporas",
        "nano spores",
        "rubedo",
        "plastidos",
        "plastids",
        "aleacion",
        "alloy plate",
        "polimero",
        "polymer bundle",
        "circuitos",
        "circuits",
        "criotica",
        "cryotic",
        "morficos",
        "morphics",
        "galio",
        "gallium",
        "sensores neuronales",
        "neural sensors",
        "celula orokin",
        "orokin cell",
        "muestra de fieldron",
        "fieldron sample",
        "ampolla detonite",
        "detonite ampule",
        "muestra mutageno",
        "mutagen sample",
    }
)


@dataclass(frozen=True)
class CaptureResult:
    """Resultado de una captura ejecutada por el pipeline."""

    cropped_path: Path
    latest_path: Path
    full_path: Path | None
    latest_full_path: Path | None
    crop_box: dict[str, int]
    timestamp: datetime


@dataclass(frozen=True)
class SlotScanResult:
    """Resultado de OCR + matching (+ precio opcional) para una ranura de recompensa."""

    slot_index: int
    ocr: OcrResult
    match: MatchResult
    price: PriceResult | None = None


class CapturerProtocol(Protocol):
    def capture(
        self,
        monitor: int,
        region: RegionConfig,
        output_dir: Path,
        save_full: bool = False,
        max_captures: int = 20,
    ) -> CaptureResult: ...


def _crop_region_from_full(full_img: Image.Image, region: RegionConfig) -> Image.Image:
    left = round(full_img.width * region.left)
    top = round(full_img.height * region.top)
    right = round(full_img.width * region.right)
    bottom = round(full_img.height * region.bottom)
    return full_img.crop((left, top, right, bottom))


def _is_full_frame(image: Image.Image) -> bool:
    return image.height >= 400 and image.width >= 800


class CapturePipeline:
    """Orquesta la captura calibrada de Fase 1."""

    def __init__(self, config: AppConfig, capturer: CapturerProtocol) -> None:
        self.config = config
        self.capturer = capturer

    def run_once(self, save_full: bool = False) -> CaptureResult:
        return self.capturer.capture(
            monitor=self.config.monitor,
            region=self.config.region,
            output_dir=self.config.captures_dir,
            save_full=save_full,
            max_captures=self.config.max_captures,
        )


class ScanPipeline:
    """Orquesta captura -> ranuras -> preprocesado -> OCR -> matching -> mercado."""

    def __init__(
        self,
        config: AppConfig,
        capturer: CapturerProtocol,
        ocr_engine: OcrEngine,
        catalog: ItemCatalog,
        price_service: PriceLookupService | None = None,
    ) -> None:
        self.config = config
        self.capturer = capturer
        self.ocr_engine = ocr_engine
        self.catalog = catalog
        self.price_service = price_service
        self._matcher: ItemMatcher | None = None
        self._search_matcher: ItemMatcher | None = None
        self._matcher_lock = threading.Lock()
        self._preferred_lang: str | None = None
        self._learned_rgb: tuple[float, float, float] | None = None
        self.last_scan_ms: float | None = None
        self.last_catalog_count: int = 0

    def reset_adaptive_hints(self) -> None:
        self._preferred_lang = None
        self._learned_rgb = None

    @staticmethod
    def _filter_relic_rewards(items: list[CatalogItem]) -> list[CatalogItem]:
        has_real_relic_pool = any(
            "_prime_" in item.url_name.strip().lower()
            or item.url_name.strip().lower() in REQUIEM_REWARD_SLUGS
            for item in items
        )
        if not has_real_relic_pool:
            return items
        filtered = [item for item in items if is_relic_reward_item(item)]
        return filtered or items

    def _ensure_matcher(self, force_refresh: bool = False) -> ItemMatcher:
        with self._matcher_lock:
            if self._matcher is None or force_refresh:
                items = self.catalog.load(force_refresh=force_refresh)
                self.last_catalog_count = len(items)
                relic_items = self._filter_relic_rewards(items)
                self._matcher = ItemMatcher(relic_items, thresholds=self.config.thresholds)
                self._search_matcher = ItemMatcher(items, thresholds=self.config.thresholds)
            return self._matcher

    def _ensure_search_matcher(self, force_refresh: bool = False) -> ItemMatcher:
        self._ensure_matcher(force_refresh=force_refresh)
        assert self._search_matcher is not None
        return self._search_matcher

    def _read_candidate(
        self, prepared: Image.Image, matcher: ItemMatcher
    ) -> tuple[OcrResult, MatchResult]:
        lang = self.config.language
        if lang == "auto" and self.ocr_engine.is_language_specific:
            pref = self._preferred_lang
            order = (pref, "en" if pref == "es" else "es") if pref in {"es", "en"} else ("es", "en")
            best_pair: tuple[OcrResult, MatchResult] | None = None
            for candidate_lang in order:
                ocr_res = self.ocr_engine.read(prepared, language=candidate_lang)
                match_res = matcher.match(ocr_res.text, language=candidate_lang)
                if best_pair is None or match_res.score > best_pair[1].score:
                    best_pair = (ocr_res, match_res)
                if match_res.score >= 0.90:
                    self._preferred_lang = candidate_lang
                    return ocr_res, match_res
            assert best_pair is not None
            return best_pair

        ocr_res = self.ocr_engine.read(prepared, language=lang)
        match_res = matcher.match(ocr_res.text, language=lang)
        return ocr_res, match_res

    def _recognize_slot(
        self,
        slot_img: Image.Image,
        matcher: ItemMatcher,
        target_rgb: tuple[float, float, float] | None = None,
        preferred_rgb: tuple[float, float, float] | None = None,
        early_stop_on_noise: bool = False,
    ) -> tuple[OcrResult, MatchResult]:
        best: tuple[OcrResult, MatchResult] | None = None
        for prepared in iter_slot_candidates(
            slot_img,
            strip_color=target_rgb,
            scale=2,
            preferred_rgb=preferred_rgb,
        ):
            ocr_res, match_res = self._read_candidate(prepared, matcher)
            if early_stop_on_noise and normalize_text(ocr_res.text) in _MISSION_RESOURCE_NOISE:
                return ocr_res, match_res
            if best is None or (match_res.score, ocr_res.confidence) > (
                best[1].score,
                best[0].confidence,
            ):
                best = (ocr_res, match_res)
            if match_res.score >= 0.96:
                break
        assert best is not None
        return best

    def warmup(self) -> None:
        """Precarga catálogo e índice de matching en frío para que el primer escaneo sea inmediato."""
        try:
            self._ensure_matcher()
        except Exception:
            pass

    def _attach_prices(self, slots: list[SlotScanResult]) -> list[SlotScanResult]:
        if self.price_service is None or not slots:
            return slots
        prices = self.price_service.lookup_matches([s.match for s in slots])
        return [
            SlotScanResult(slot_index=s.slot_index, ocr=s.ocr, match=s.match, price=p)
            for s, p in zip(slots, prices)
        ]

    def scan_mission_loot_strip(self, loot_strip: Image.Image, tiles: int = 5) -> list[SlotScanResult]:
        """Escanea la fila superior de Misión Completada filtrando recursos comunes."""
        matcher = self._ensure_matcher()
        target_rgb = estimate_text_color(loot_strip)
        results: list[SlotScanResult] = []
        for idx, tile_img in enumerate(slice_mission_loot_slots(loot_strip, tiles=tiles)):
            ocr_res, match_res = self._recognize_slot(
                tile_img, matcher, target_rgb=target_rgb, early_stop_on_noise=True
            )
            norm = normalize_text(ocr_res.text)
            if not norm or norm in _MISSION_RESOURCE_NOISE:
                continue
            if match_res.status in {"accepted", "non_tradable"}:
                results.append(SlotScanResult(slot_index=idx, ocr=ocr_res, match=match_res))
        return self._attach_prices(results)

    def _resolve_slot_count(self, image: Image.Image | None = None, players: int | None = None) -> int:
        if players is not None:
            return players
        if isinstance(self.config.players, int):
            return self.config.players
        if image is not None and _is_full_frame(image):
            detected = detect_reward_cards_from_full_frame(image)
            if detected is not None:
                return detected
        return 4

    def scan_image(self, image: Image.Image, players: int | None = None) -> list[SlotScanResult]:
        t0 = time.perf_counter()
        matcher = self._ensure_matcher()
        slot_count = self._resolve_slot_count(image=image, players=players)

        if _is_full_frame(image):
            strip = _crop_region_from_full(image, self.config.region)
            fissure_results = self._scan_fissure_strip(strip, slot_count, matcher)
            if slot_count == 1 and not any(
                r.match.status in {"accepted", "non_tradable"} for r in fissure_results
            ):
                loot_strip = _crop_region_from_full(image, self.config.solo_region)
                loot_results = self.scan_mission_loot_strip(loot_strip)
                if loot_results:
                    self.last_scan_ms = round((time.perf_counter() - t0) * 1000.0, 1)
                    return loot_results
            out = self._attach_prices(fissure_results)
            self.last_scan_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            return out

        # Si recibe una franja directa en modo 1 jugador cuyo ancho sugiere 5 casillas de botín
        if slot_count == 1 and image.height < 60:
            loot_results = self.scan_mission_loot_strip(image)
            if loot_results:
                self.last_scan_ms = round((time.perf_counter() - t0) * 1000.0, 1)
                return loot_results
        out = self._attach_prices(self._scan_fissure_strip(image, slot_count, matcher))
        self.last_scan_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        return out

    def _scan_fissure_strip(
        self, strip_image: Image.Image, slot_count: int, matcher: ItemMatcher
    ) -> list[SlotScanResult]:
        preset_rgb = resolve_theme_rgb(getattr(self.config, "ui_theme", "auto"))
        if preset_rgb is not None:
            preferred_rgb: tuple[float, float, float] | None = preset_rgb
            target_rgb: tuple[float, float, float] | None = None
        else:
            preferred_rgb = self._learned_rgb
            target_rgb = estimate_text_color(strip_image) if preferred_rgb is None else None

        slots = slice_reward_slots(strip_image, players=slot_count, region=self.config.region)
        results: list[SlotScanResult] = []
        weak_hit = False
        for idx, slot_img in enumerate(slots):
            ocr_res, match_res = self._recognize_slot(
                slot_img,
                matcher,
                target_rgb=target_rgb,
                preferred_rgb=preferred_rgb,
            )
            if match_res.score < 0.90:
                weak_hit = True
            results.append(SlotScanResult(slot_index=idx, ocr=ocr_res, match=match_res))

        if preset_rgb is None:
            if weak_hit and preferred_rgb is not None:
                self._learned_rgb = None
            elif self._learned_rgb is None and any(r.match.score >= 0.94 for r in results):
                self._learned_rgb = target_rgb or estimate_text_color(strip_image)
        return results

    def _detect_live_players(self) -> int:
        if isinstance(self.config.players, int):
            return self.config.players
        grab_fn = getattr(self.capturer, "grab_region", None)
        if callable(grab_fn):
            try:
                footer_img = grab_fn(self.config.monitor, FOOTER_REGION)
                detected = detect_reward_cards_from_footer(footer_img)
                if detected is not None:
                    return detected
            except Exception:
                pass
        return 4

    def run_once(
        self,
        save_full: bool = False,
        players_override: int | None = None,
        on_matched: Callable[[CaptureResult, list[SlotScanResult]], None] | None = None,
        skip_unmatched_prices: bool = False,
    ) -> tuple[CaptureResult, list[SlotScanResult]]:
        t0 = time.perf_counter()
        slot_count = players_override if players_override is not None else self._detect_live_players()
        capture = self.capturer.capture(
            monitor=self.config.monitor,
            region=self.config.region,
            output_dir=self.config.captures_dir,
            save_full=save_full,
            max_captures=self.config.max_captures,
        )
        with Image.open(capture.latest_path) as strip_img:
            slots = self._scan_fissure_strip(strip_img, slot_count, self._ensure_matcher())

        if slot_count == 1 and not any(
            r.match.status in {"accepted", "non_tradable"} for r in slots
        ):
            solo_cap = self.capturer.capture(
                monitor=self.config.monitor,
                region=self.config.solo_region,
                output_dir=self.config.captures_dir,
                save_full=False,
                max_captures=self.config.max_captures,
            )
            with Image.open(solo_cap.latest_path) as loot_strip:
                loot_slots = self.scan_mission_loot_strip(loot_strip)
            if loot_slots:
                self.last_scan_ms = round((time.perf_counter() - t0) * 1000.0, 1)
                return solo_cap, loot_slots

        if skip_unmatched_prices and not any(
            r.match.status in {"accepted", "non_tradable"} for r in slots
        ):
            self.last_scan_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            return capture, slots

        if on_matched is not None:
            on_matched(capture, slots)

        out = self._attach_prices(slots)
        self.last_scan_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        return capture, out
