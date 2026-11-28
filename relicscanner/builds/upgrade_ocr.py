"""Extractor OCR pasivo para la pantalla de Mejoras de Warframe (nombre y capacidad)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from PIL import Image

from relicscanner.builds.catalog import BuildsCatalog, EquipmentMatch
from relicscanner.builds.polarity import detect_slot_polarities
from relicscanner.ocr.base import OcrEngine
from relicscanner.ocr.preprocess import preprocess_slot, resolve_theme_rgb

_HEADER_PREFIX_RE = re.compile(
    r"(?:MEJORAS|MEJOR[AFI]?S|UPGRADES?)\s*[/\\|:]\s*(.+)",
    re.IGNORECASE,
)
_ANY_SLASH_RE = re.compile(r"^[^/\\|]{1,18}[/\\|]\s*(.+)$")
_UNRANKED_PREFIX_RE = re.compile(r"^(?:SIN\s+RANGO|UNRANKED)\s+", re.IGNORECASE)
_TRAILING_RANK_RE = re.compile(r"(?:\[\s*\d+\s*\]|\(\s*\d+\s*\))\s*(?:\d{1,2}|O)?\s*$")
_TRAILING_LONE_BADGE_RE = re.compile(r"\s+(?:\d{1,2}|O)\s*$")
_NON_WORD_SYMBOL_RE = re.compile(r"[^\w'&+\-\s]+", re.UNICODE)

_CAPACITY_RE = re.compile(r"(\d{1,3})\s*/\s*(\d{1,3})")


@dataclass(frozen=True)
class UpgradeScanResult:
    """Resultado de escanear la pantalla de Mejoras (equipo, capacidad y polaridades vacías)."""

    match: EquipmentMatch
    raw_header: str
    parsed_name: str
    capacity_available: int | None
    capacity_max: int | None
    raw_capacity: str
    slot_polarities: dict[str, str | None] = field(default_factory=dict)


def parse_upgrade_header(raw_text: str) -> str:
    """Extrae el nombre del Warframe o arma desde 'MEJORAS / <NOMBRE> [30]'."""
    clean = " ".join((raw_text or "").split())
    if not clean:
        return ""
    m = _HEADER_PREFIX_RE.search(clean)
    if m:
        body = m.group(1)
    else:
        m_slash = _ANY_SLASH_RE.match(clean)
        body = m_slash.group(1) if m_slash else clean
    body = _TRAILING_RANK_RE.sub("", body).strip()
    body = _NON_WORD_SYMBOL_RE.sub(" ", body)
    body = " ".join(body.split())
    body = _UNRANKED_PREFIX_RE.sub("", body).strip()
    # Limpia residuo OCR del badge [30] o rango/Forma suelto al final ('FOLLIE 0' / 'FOLLIE O').
    body = _TRAILING_LONE_BADGE_RE.sub("", body).strip()
    return body


def parse_capacity_text(raw_text: str) -> tuple[int | None, int | None]:
    """Extrae (disponible, máximo) de textos como 'CAPACIDAD 60/60' u '80/80'."""
    clean = " ".join((raw_text or "").split())
    if not clean:
        return None, None
    matches = _CAPACITY_RE.findall(clean)
    for left_s, right_s in matches:
        left_i, right_i = int(left_s), int(right_s)
        if 1 <= right_i <= 120 and 0 <= left_i <= right_i:
            return left_i, right_i
    return None, None


class UpgradeScreenScanner:
    """Lee nombre de equipo y capacidad desde una captura de pantalla completa del monitor."""

    def __init__(
        self,
        ocr_engine: OcrEngine,
        catalog: BuildsCatalog,
        ui_theme: str = "auto",
        language: str = "auto",
    ) -> None:
        self.ocr_engine = ocr_engine
        self.catalog = catalog
        self.ui_theme = ui_theme
        self.language = language

    def scan_image(self, full_image: Image.Image) -> UpgradeScanResult:
        """Recorta encabezado y panel izquierdo de capacidad sobre la captura del monitor."""
        w, h = full_image.size
        hdr_wide = full_image.crop((int(w * 0.040), int(h * 0.018), int(w * 0.580), int(h * 0.105)))
        hdr_primary = full_image.crop((int(w * 0.088), int(h * 0.020), int(w * 0.540), int(h * 0.105)))
        cap_box = full_image.crop((int(w * 0.045), int(h * 0.090), int(w * 0.295), int(h * 0.185)))

        theme_rgb = resolve_theme_rgb(self.ui_theme)
        if self.language == "auto" and getattr(self.ocr_engine, "is_language_specific", False):
            ocr_langs = ("es", "en")
        else:
            ocr_langs = (self.language,)

        raw_header, best_match = self._read_best_header([hdr_wide, hdr_primary], theme_rgb, ocr_langs)
        parsed_name = parse_upgrade_header(raw_header)
        if best_match.status == "unrecognized" and parsed_name:
            best_match = self.catalog.match_equipment(parsed_name, language=self.language)

        cap_avail, cap_max, raw_cap = self._read_capacity(cap_box, theme_rgb, ocr_langs)
        slot_polarities: dict[str, str | None] = {}
        if best_match.item is not None and best_match.status != "unrecognized":
            layout_kind = (
                "warframe"
                if best_match.item.category in {"warframes", "archwing", "necramech"}
                else "weapon"
            )
            try:
                slot_polarities = detect_slot_polarities(full_image, layout_kind=layout_kind)
            except Exception:
                slot_polarities = {}

        return UpgradeScanResult(
            match=best_match,
            raw_header=raw_header,
            parsed_name=parsed_name,
            capacity_available=cap_avail,
            capacity_max=cap_max,
            raw_capacity=raw_cap,
            slot_polarities=slot_polarities,
        )

    def _read_best_header(
        self,
        crops: list[Image.Image],
        theme_rgb: tuple[float, float, float] | None,
        ocr_langs: tuple[str, ...],
    ) -> tuple[str, EquipmentMatch]:
        best_match = EquipmentMatch(raw_text="", normalized_text="", item=None, score=0.0, status="unrecognized")
        best_raw = ""

        for crop in crops:
            candidates: list[Image.Image] = [
                crop,
                preprocess_slot(crop, scale=1, mode="invert"),
                preprocess_slot(crop, scale=3, mode="invert"),
                preprocess_slot(crop, scale=3, mode="upscale"),
                preprocess_slot(crop, scale=2, mode="invert"),
                preprocess_slot(crop, scale=3, mode="local"),
            ]
            if theme_rgb is not None:
                candidates.insert(1, preprocess_slot(crop, scale=2, mode="theme", target_rgb=theme_rgb))

            for cand in candidates:
                for ocr_lang in ocr_langs:
                    res = self.ocr_engine.read(cand, language=ocr_lang)
                    txt = (res.text or "").strip()
                    if not txt:
                        continue
                    if not best_raw:
                        best_raw = txt
                    parsed = parse_upgrade_header(txt)
                    if not parsed:
                        continue
                    m = self.catalog.match_equipment(parsed, language=self.language)
                    if m.score > best_match.score:
                        best_match = m
                        best_raw = txt
                    if m.status == "accepted":
                        return best_raw, best_match

        return best_raw, best_match

    def _read_capacity(
        self,
        cap_crop: Image.Image,
        theme_rgb: tuple[float, float, float] | None,
        ocr_langs: tuple[str, ...],
    ) -> tuple[int | None, int | None, str]:
        candidates = [
            preprocess_slot(cap_crop, scale=2, mode="local"),
            preprocess_slot(cap_crop, scale=2, mode="invert"),
            cap_crop,
        ]
        if theme_rgb is not None:
            candidates.insert(1, preprocess_slot(cap_crop, scale=2, mode="theme", target_rgb=theme_rgb))

        last_raw = ""
        for cand in candidates:
            for ocr_lang in ocr_langs:
                res = self.ocr_engine.read(cand, language=ocr_lang)
                txt = (res.text or "").strip()
                if not txt:
                    continue
                last_raw = txt
                avail, cap_max = parse_capacity_text(txt)
                if cap_max is not None:
                    return avail, cap_max, txt
        return None, None, last_raw
