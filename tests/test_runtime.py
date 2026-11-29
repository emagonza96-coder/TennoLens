"""Pruebas unitarias para ScannerSession (validación antes de guardar y sugerencias)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from relicscanner.core.config import AppConfig, AutoDetectConfig, load_config, save_config
from relicscanner.core.pipeline import ScanPipeline
from relicscanner.core.runtime import ScannerSession
from relicscanner.matching.catalog import CatalogItem


class _DummyCapturer:
    def list_monitors(self) -> list[dict[str, int]]:
        return [
            {"left": 0, "top": 0, "width": 1920, "height": 1080},
            {"left": 0, "top": 0, "width": 1920, "height": 1080},
        ]

    def grab_region(self, monitor: int, region: object) -> None:
        return None


class _DummyCatalog:
    def load(self, force_refresh: bool = False) -> list[CatalogItem]:
        return [
            CatalogItem(
                url_name="lavos_prime_chassis_blueprint",
                name_en="Lavos Prime Chassis Blueprint",
                name_es="Plano de Chasis De Lavos Prime",
            )
        ]


def _make_session(tmp_path: Path) -> tuple[ScannerSession, Path]:
    cfg_path = tmp_path / "config.json"
    cfg = AppConfig(
        captures_dir=tmp_path / "captures",
        cache_dir=tmp_path / "cache",
        auto_detect=AutoDetectConfig(enabled=False),
    )
    save_config(cfg, cfg_path)
    pipe = ScanPipeline(cfg, _DummyCapturer(), ocr_engine=None, catalog=_DummyCatalog())  # type: ignore[arg-type]
    session = ScannerSession(
        config=cfg,
        config_path=cfg_path,
        capturer=_DummyCapturer(),  # type: ignore[arg-type]
        scan_pipeline=pipe,
        no_auto_detect=True,
    )
    return session, cfg_path


def test_apply_config_rejects_bad_monitor_without_saving(tmp_path: Path) -> None:
    session, cfg_path = _make_session(tmp_path)
    bad_cfg = replace(session.config, monitor=3, hotkey="F8")

    with pytest.raises(ValueError, match="Monitor 3"):
        session.apply_config(bad_cfg, on_detect=lambda _n: None, bindings_factory=lambda _c: [])

    assert session.config.monitor == 1
    assert session.config.hotkey == "F10"
    assert load_config(cfg_path).monitor == 1
    assert load_config(cfg_path).hotkey == "F10"


def test_lookup_manual_returns_suggestions_on_abbreviated_query(tmp_path: Path) -> None:
    session, _ = _make_session(tmp_path)
    slots, suggestions = session.lookup_manual("lav chas")
    assert len(slots) == 1
    assert slots[0].match.status == "unrecognized"
    assert suggestions == ["Lavos Prime Chassis Blueprint"]


def test_set_ui_theme_and_demo_slots(tmp_path: Path) -> None:
    session, cfg_path = _make_session(tmp_path)
    session.scan_pipeline._preferred_lang = "es"
    session.scan_pipeline._learned_rgb = (180.0, 160.0, 100.0)

    session.set_ui_theme("vitruvian")
    assert session.config.ui_theme == "vitruvian"
    assert load_config(cfg_path).ui_theme == "vitruvian"
    assert session.scan_pipeline._preferred_lang is None
    assert session.scan_pipeline._learned_rgb is None

    demo = session.build_demo_slots()
    assert len(demo) == 4
    assert any(s.price is not None and s.price.typical_platinum == 14 for s in demo)


def test_relic_scanner_pauses_while_builds_or_search_active(tmp_path: Path) -> None:
    session, _ = _make_session(tmp_path)
    from relicscanner.capture.detector import RewardScreenDetector

    det = RewardScreenDetector(consecutive_hits=1, cooldown_s=0.0)
    session._detector = det
    assert not session.is_relic_scanner_paused()

    assert session.set_relic_scanner_paused("builds", True) is True
    assert det.is_paused is True
    assert session.execute_scan("auto", detected_players=4) == []

    # Abrir y cerrar búsqueda mantiene pausa mientras "builds" siga activo.
    assert session.set_relic_scanner_paused("search", True) is True
    assert session.set_relic_scanner_paused("search", False) is True
    assert det.is_paused is True

    # Al cerrar "builds", se reanuda el detector automáticamente.
    assert session.set_relic_scanner_paused("builds", False) is False
    assert det.is_paused is False


def test_relic_scanner_filters_out_mods_while_manual_search_keeps_full_catalog(tmp_path: Path) -> None:
    from PIL import Image
    from relicscanner.core.pipeline import CaptureResult
    from relicscanner.matching.catalog import is_relic_reward_item
    from relicscanner.ocr.base import OcrResult

    class _MixedCatalog:
        def load(self, force_refresh: bool = False) -> list[CatalogItem]:
            return [
                CatalogItem("lavos_prime_chassis_blueprint", "Lavos Prime Chassis Blueprint", "Plano de Chasis De Lavos Prime"),
                CatalogItem("lavos_prime_set", "Lavos Prime Set", "Set de Lavos Prime"),
                CatalogItem("fass", "Fass", "Fass"),
                CatalogItem("ayatan_amber_star", "Ayatan Amber Star", "Estrella Ayatan Ámbar"),
                CatalogItem("primed_flow", "Primed Flow", "Flujo Prime"),
                CatalogItem("primed_ravage", "Primed Ravage", "Destrozar Prime"),
                CatalogItem("vitality", "Vitality", "Vitalidad"),
            ]

    assert is_relic_reward_item(CatalogItem("primed_flow", "Primed Flow", "Flujo Prime")) is False
    assert is_relic_reward_item(CatalogItem("lavos_prime_set", "Lavos Prime Set", "Set de Lavos Prime")) is False
    assert is_relic_reward_item(CatalogItem("fass", "Fass", "Fass")) is True

    strip_path = tmp_path / "latest.png"
    Image.new("RGB", (600, 120), (10, 10, 14)).save(strip_path)

    class _FakeCapturer(_DummyCapturer):
        def capture(self, monitor: int, region: object, output_dir: Path, save_full: bool = False, max_captures: int = 20):
            return CaptureResult(strip_path, strip_path, None, None, {"left": 0, "top": 0, "width": 600, "height": 120}, __import__("datetime").datetime.now())

    class _ModsOcr:
        is_language_specific = False

        def read(self, image: Image.Image, language: str = "auto") -> OcrResult:
            return OcrResult("Flujo Prime", 1.0)

    cfg_path = tmp_path / "cfg_mix.json"
    cfg = AppConfig(captures_dir=tmp_path / "captures", cache_dir=tmp_path / "cache", auto_detect=AutoDetectConfig(enabled=False))
    save_config(cfg, cfg_path)
    pipe = ScanPipeline(cfg, _FakeCapturer(), ocr_engine=_ModsOcr(), catalog=_MixedCatalog())  # type: ignore[arg-type]
    session = ScannerSession(cfg, cfg_path, _FakeCapturer(), pipe, no_auto_detect=True)  # type: ignore[arg-type]

    relic_matcher = pipe._ensure_matcher()
    assert relic_matcher.match("Flujo Prime", language="es").status == "unrecognized"
    assert relic_matcher.match("Destrozar Prime", language="es").status == "unrecognized"
    assert relic_matcher.match("Vitalidad", language="es").status == "unrecognized"
    set_res = relic_matcher.match("Set de Lavos Prime", language="es")
    assert set_res.item is None or set_res.item.url_name != "lavos_prime_set"
    assert relic_matcher.match("Fass", language="es").status == "accepted"
    assert relic_matcher.match("Plano de Chasis De Lavos Prime", language="es").status == "accepted"
    assert relic_matcher.match("Plano de Adaptador Exilus de Arma", language="es").status == "non_tradable"

    # El buscador F9 / manual sigue encontrando mods sin problema.
    manual_slots, _ = session.lookup_manual("Flujo Prime")
    assert manual_slots[0].match.status == "accepted"
    assert manual_slots[0].match.item is not None
    assert manual_slots[0].match.item.url_name == "primed_flow"
    assert "Flujo Prime" in session.suggest("Flujo")

    # Auto-detección sobre una pantalla con solo mods no dispara overlay ni resultados.
    triggered = {"matched": False, "complete": False}
    res = session.execute_scan(
        "auto",
        detected_players=2,
        on_matched=lambda _m: triggered.__setitem__("matched", True),
        on_complete=lambda _c, _s, _l: triggered.__setitem__("complete", True),
    )
    assert res == []
    assert triggered == {"matched": False, "complete": False}
