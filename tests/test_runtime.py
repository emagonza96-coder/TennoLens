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
