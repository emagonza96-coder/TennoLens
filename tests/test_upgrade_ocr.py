"""Pruebas unitarias para el extractor OCR de la pantalla de Mejoras."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from relicscanner.builds.catalog import BuildsCatalog
from relicscanner.builds.upgrade_ocr import (
    UpgradeScreenScanner,
    parse_capacity_text,
    parse_upgrade_header,
)
from relicscanner.ocr.base import OcrEngine, OcrResult
from tests.test_builds_catalog import _fake_fetcher


class _StubUpgradeOcr(OcrEngine):
    name = "stub"

    def __init__(self, header_text: str, cap_text: str) -> None:
        self.header_text = header_text
        self.cap_text = cap_text

    def read(self, image: Image.Image, language: str = "auto") -> OcrResult:
        # En 1920x1080: hdr_wide=1036px, hdr_primary=867px (escalados *1..*3), cap_box=480px (*2 = 960px).
        if image.width >= 1000:
            return OcrResult(self.header_text, 1.0)
        return OcrResult(self.cap_text, 1.0)


def test_parse_header_and_capacity_helpers() -> None:
    assert parse_upgrade_header("LLMEJORAS/FOLLIE 0") == "FOLLIE"
    assert parse_upgrade_header("S/FOLLIE [30] O") == "FOLLIE"
    assert parse_upgrade_header("LMEJORAS/BASSOCYST CODA [40] 5") == "BASSOCYST CODA"
    assert parse_upgrade_header("ELMEJORAS/BÅSSOCYST") == "BÅSSOCYST"
    assert parse_upgrade_header("MEJORAS/SIN RANGO MESA PRIME") == "MESA PRIME"
    assert parse_upgrade_header("UPGRADE / UNRANKED VOLT PRIME") == "VOLT PRIME"
    assert parse_upgrade_header("UPGRADE / MESA PRIME [30]") == "MESA PRIME"
    assert parse_upgrade_header("LLMEJORfiS/CEDO PRIME [301 0") == "CEDO PRIME"
    assert parse_upgrade_header("MEJORAS/PLASMOR ARCA TENET DE HO... [38]") == "PLASMOR ARCA TENET"
    assert parse_upgrade_header("LLMEJORAS/PLRSMOR TENET DE HO. [381") == "PLRSMOR TENET"

    assert parse_capacity_text("CAPACIDAD Salud 60/60") == (60, 60)
    assert parse_capacity_text("CAPACIDAD BONUS DE VALENCIA 80/80 31.3%") == (80, 80)
    assert parse_capacity_text("35m - 60m") == (None, None)


def test_upgrade_scanner_resolves_name_and_capacity(tmp_path: Path) -> None:
    cat = BuildsCatalog(cache_dir=tmp_path, fetcher=_fake_fetcher)
    cat.ensure_loaded()
    dummy_frame = Image.new("RGB", (1920, 1080), (12, 12, 16))

    scanner = UpgradeScreenScanner(
        ocr_engine=_StubUpgradeOcr("LMEJORAS/BASSOCYST CODA [40]", "CAPACIDAD 80/80"),
        catalog=cat,
    )
    res = scanner.scan_image(dummy_frame)
    assert res.match.status == "accepted"
    assert res.match.item is not None
    assert res.match.item.display_name("en") == "Coda Bassocyst"
    assert res.capacity_available == 80
    assert res.capacity_max == 80
