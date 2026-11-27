"""Motores OCR, fábrica de selección y utilidades de preprocesado."""

from relicscanner.ocr.base import OcrEngine, OcrResult
from relicscanner.ocr.easy_ import EasyOcrEngine
from relicscanner.ocr.preprocess import (
    build_slot_candidates,
    estimate_text_color,
    isolate_cream_text,
    isolate_local_contrast,
    isolate_theme_text,
    join_ocr_lines,
    preprocess_slot,
)
from relicscanner.ocr.rapid_ import RapidOcrEngine
from relicscanner.ocr.winocr_ import WindowsOcrEngine


def create_ocr_engine(name: str = "auto") -> OcrEngine:
    """Instancia el motor OCR configurado ('auto' prioriza Windows OCR nativo)."""
    key = name.strip().lower()
    if key == "winocr":
        return WindowsOcrEngine()
    if key == "rapidocr":
        return RapidOcrEngine()
    if key == "easyocr":
        return EasyOcrEngine()
    if key == "auto":
        try:
            engine = WindowsOcrEngine()
            if engine._get_available_tags():
                return engine
        except Exception:
            pass
        return RapidOcrEngine()
    raise ValueError(f"Motor OCR desconocido: {name!r}")


__all__ = [
    "EasyOcrEngine",
    "OcrEngine",
    "OcrResult",
    "RapidOcrEngine",
    "WindowsOcrEngine",
    "build_slot_candidates",
    "create_ocr_engine",
    "estimate_text_color",
    "isolate_cream_text",
    "isolate_local_contrast",
    "isolate_theme_text",
    "join_ocr_lines",
    "preprocess_slot",
]
