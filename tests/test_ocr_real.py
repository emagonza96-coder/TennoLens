"""Prueba de integración con capturas reales de Warframe en español."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from relicscanner.core.config import AppConfig
from relicscanner.core.pipeline import ScanPipeline
from relicscanner.matching.catalog import CatalogItem, ItemCatalog
from relicscanner.ocr.winocr_ import WindowsOcrEngine

FIXTURES = Path(__file__).parent / "fixtures"

EXPECTED_SLUGS = [
    "lavos_prime_chassis_blueprint",
    "baruuk_prime_chassis_blueprint",
    "hydroid_prime_blueprint",
    "epitaph_prime_receiver",
]


def _fixture_catalog(tmp_path: Path) -> ItemCatalog:
    def fake_fetcher(lang: str, plat: str) -> list[dict]:
        items = [
            ("lavos_prime_chassis_blueprint", "Lavos Prime Chassis Blueprint", "Plano de Chasis De Lavos Prime"),
            ("lavos_prime_systems_blueprint", "Lavos Prime Systems Blueprint", "Plano de Sistemas De Lavos Prime"),
            ("baruuk_prime_chassis_blueprint", "Baruuk Prime Chassis Blueprint", "Plano de Chasis De Baruuk Prime"),
            ("baruuk_prime_neuroptics_blueprint", "Baruuk Prime Neuroptics Blueprint", "Plano de Neurópticas De Baruuk Prime"),
            ("hydroid_prime_blueprint", "Hydroid Prime Blueprint", "Plano de Hydroid Prime"),
            ("hydroid_prime_chassis_blueprint", "Hydroid Prime Chassis Blueprint", "Plano de Chasis De Hydroid Prime"),
            ("epitaph_prime_receiver", "Epitaph Prime Receiver", "Receptor De Epitaph Prime"),
            ("epitaph_prime_barrel", "Epitaph Prime Barrel", "Cañón De Epitaph Prime"),
            ("yareli_prime_chassis_blueprint", "Yareli Prime Chassis Blueprint", "Plano de Chasis De Yareli Prime"),
            ("cedo_blueprint", "Cedo Blueprint", "Plano de Cedo"),
            ("magus_vigor", "Magus Vigor", "Vigor Del Mago"),
            ("afuris_prime_receiver", "Afuris Prime Receiver", "Receptor De Afuris Prime"),
            ("akmagnus_prime_link", "Akmagnus Prime Link", "Enlace De Akmagnus Prime"),
            ("magnus_prime_receiver", "Magnus Prime Receiver", "Receptor De Magnus Prime"),
            ("styanax_prime_blueprint", "Styanax Prime Blueprint", "Plano de Styanax Prime"),
            ("zhuge_prime_string", "Zhuge Prime String", "Cuerda De Zhuge Prime"),
            ("kronen_prime_handle", "Kronen Prime Handle", "Empuñadura De Kronen Prime"),
            ("khora_prime_systems_blueprint", "Khora Prime Systems Blueprint", "Plano de Sistemas De Khora Prime"),
            ("fang_prime_handle", "Fang Prime Handle", "Empuñadura De Fang Prime"),
        ]
        return [{"slug": slug, "i18n": {lang: {"name": en if lang == "en" else es}}} for slug, en, es in items]

    return ItemCatalog(cache_dir=tmp_path, fetcher=fake_fetcher)


@pytest.mark.skipif(sys.platform != "win32", reason="Requiere Windows OCR nativo")
@pytest.mark.parametrize(
    ("fixture_name", "expected"),
    [
        ("sample_es_4p_1.png", EXPECTED_SLUGS),
        ("sample_es_4p_2.png", EXPECTED_SLUGS),
        (
            "sample_es_4p_silver.png",
            [
                "afuris_prime_receiver",
                "akmagnus_prime_link",
                "magnus_prime_receiver",
                "styanax_prime_blueprint",
            ],
        ),
    ],
)
def test_real_spanish_4p_captures_match_100_percent(
    tmp_path: Path, fixture_name: str, expected: list[str]
) -> None:
    engine = WindowsOcrEngine()
    tags = engine._get_available_tags()
    if not any(t.lower().startswith("es") for t in tags):
        pytest.skip("Paquete OCR español no instalado en Windows")

    cfg = AppConfig(players=4, language="auto", cache_dir=tmp_path)
    pipeline = ScanPipeline(cfg, capturer=None, ocr_engine=engine, catalog=_fixture_catalog(tmp_path))  # type: ignore[arg-type]

    with Image.open(FIXTURES / fixture_name) as img:
        results = pipeline.scan_image(img)

    assert [r.match.url_name for r in results] == expected
    assert all(r.match.status == "accepted" for r in results)
    assert all(r.match.score >= 0.85 for r in results)


@pytest.mark.skipif(sys.platform != "win32", reason="Requiere Windows OCR nativo")
def test_real_spanish_1p_mission_completed_filters_resources(tmp_path: Path) -> None:
    engine = WindowsOcrEngine()
    tags = engine._get_available_tags()
    if not any(t.lower().startswith("es") for t in tags):
        pytest.skip("Paquete OCR español no instalado en Windows")

    cfg = AppConfig(players=1, language="auto", cache_dir=tmp_path)
    pipeline = ScanPipeline(cfg, capturer=None, ocr_engine=engine, catalog=_fixture_catalog(tmp_path))  # type: ignore[arg-type]

    with Image.open(FIXTURES / "sample_es_1p_mission.png") as img:
        results = pipeline.scan_image(img)

    assert [r.match.url_name for r in results] == ["yareli_prime_chassis_blueprint"]
    assert results[0].match.status == "accepted"


@pytest.mark.skipif(sys.platform != "win32", reason="Requiere Windows OCR nativo")
@pytest.mark.parametrize(
    "rgb_color",
    [
        (185, 45, 45),   # Rojo
        (120, 28, 28),   # Rojo oscuro
        (215, 110, 185), # Rosa
        (80, 195, 110),  # Verde
        (85, 195, 225),  # Cian
    ],
)
def test_multi_strategy_ocr_works_for_recolored_ui_themes(
    tmp_path: Path, rgb_color: tuple[int, int, int]
) -> None:
    engine = WindowsOcrEngine()
    tags = engine._get_available_tags()
    if not any(t.lower().startswith("es") for t in tags):
        pytest.skip("Paquete OCR español no instalado en Windows")

    with Image.open(FIXTURES / "sample_es_4p_silver.png") as base:
        arr = np.asarray(base.convert("RGB"), dtype=np.float32)

    target_silver = np.array([158.0, 159.0, 167.0], dtype=np.float32)
    alpha = np.clip(1.0 - np.linalg.norm(arr - target_silver, axis=2) / 55.0, 0.0, 1.0)
    alpha[arr.max(axis=2) < 120] = 0.0
    tint = np.array(rgb_color, dtype=np.float32)
    recolored = Image.fromarray(
        np.clip(arr * (1.0 - alpha[:, :, None]) + tint * alpha[:, :, None], 0, 255).astype(np.uint8),
        mode="RGB",
    )

    cfg = AppConfig(players=4, language="auto", cache_dir=tmp_path)
    pipeline = ScanPipeline(cfg, capturer=None, ocr_engine=engine, catalog=_fixture_catalog(tmp_path))  # type: ignore[arg-type]
    results = pipeline.scan_image(recolored)

    assert [r.match.url_name for r in results] == [
        "afuris_prime_receiver",
        "akmagnus_prime_link",
        "magnus_prime_receiver",
        "styanax_prime_blueprint",
    ]
    assert all(r.match.status == "accepted" for r in results)


@pytest.mark.skipif(sys.platform != "win32", reason="Requiere Windows OCR nativo")
@pytest.mark.parametrize(
    ("fixture_name", "players", "expected_statuses", "expected_slugs"),
    [
        (
            "sample_en_3p.png",
            3,
            ["accepted", "non_tradable", "accepted"],
            ["zhuge_prime_string", None, "kronen_prime_handle"],
        ),
        (
            "sample_en_2p.png",
            2,
            ["accepted", "accepted"],
            ["khora_prime_systems_blueprint", "fang_prime_handle"],
        ),
    ],
)
def test_real_english_2p_and_3p_captures(
    tmp_path: Path,
    fixture_name: str,
    players: int,
    expected_statuses: list[str],
    expected_slugs: list[str | None],
) -> None:
    engine = WindowsOcrEngine()
    tags = engine._get_available_tags()
    if not any(t.lower().startswith("en") for t in tags):
        pytest.skip("Paquete OCR inglés no instalado en Windows")

    cfg = AppConfig(players=players, language="auto", cache_dir=tmp_path)
    pipeline = ScanPipeline(cfg, capturer=None, ocr_engine=engine, catalog=_fixture_catalog(tmp_path))  # type: ignore[arg-type]

    with Image.open(FIXTURES / fixture_name) as img:
        results = pipeline.scan_image(img)

    assert [r.match.status for r in results] == expected_statuses
    assert [r.match.url_name for r in results] == expected_slugs


@pytest.mark.skipif(sys.platform != "win32", reason="Requiere Windows OCR nativo")
def test_ui_theme_presets_and_auto_learning_preserve_accuracy(tmp_path: Path) -> None:
    engine = WindowsOcrEngine()
    tags = engine._get_available_tags()
    if not any(t.lower().startswith("es") for t in tags):
        pytest.skip("Paquete OCR español no instalado en Windows")

    # 1) Preset explícito Vitruvian sobre captura dorada y Equinox sobre captura plata
    silver_expected = [
        "afuris_prime_receiver",
        "akmagnus_prime_link",
        "magnus_prime_receiver",
        "styanax_prime_blueprint",
    ]
    for fixture_name, ui_theme, expected_slugs in (
        ("sample_es_4p_1.png", "vitruvian", EXPECTED_SLUGS),
        ("sample_es_4p_silver.png", "equinox", silver_expected),
    ):
        pipe = ScanPipeline(
            AppConfig(players=4, language="auto", ui_theme=ui_theme, cache_dir=tmp_path),
            capturer=None,  # type: ignore[arg-type]
            ocr_engine=engine,
            catalog=_fixture_catalog(tmp_path),
        )
        with Image.open(FIXTURES / fixture_name) as img:
            res = pipe.scan_image(img)
        assert [r.match.url_name for r in res] == expected_slugs
        assert pipe.last_scan_ms is not None and pipe.last_scan_ms > 0

    # 2) Modo Auto aprende idioma ganador y RGB tras primer escaneo
    auto_pipe = ScanPipeline(
        AppConfig(players=4, language="auto", ui_theme="auto", cache_dir=tmp_path),
        capturer=None,  # type: ignore[arg-type]
        ocr_engine=engine,
        catalog=_fixture_catalog(tmp_path),
    )
    with Image.open(FIXTURES / "sample_es_4p_1.png") as img:
        res1 = auto_pipe.scan_image(img)
        assert [r.match.url_name for r in res1] == EXPECTED_SLUGS
        assert auto_pipe._preferred_lang == "es"
        assert auto_pipe._learned_rgb is not None
        res2 = auto_pipe.scan_image(img)
        assert [r.match.url_name for r in res2] == EXPECTED_SLUGS
