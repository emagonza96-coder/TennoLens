"""Motor OCR opcional basado en EasyOCR (importación diferida)."""

from __future__ import annotations

from typing import Any

import numpy as np
from PIL import Image

from relicscanner.ocr.base import OcrEngine, OcrResult
from relicscanner.ocr.preprocess import join_ocr_lines, sort_ocr_boxes


class EasyOcrEngine(OcrEngine):
    """Wrapper opcional de EasyOCR en CPU; requiere instalar 'easyocr'."""

    name = "easyocr"
    is_language_specific = False

    def __init__(self, languages: tuple[str, ...] = ("es", "en")) -> None:
        self._languages = list(languages)
        self._reader: Any = None

    def _ensure_loaded(self) -> Any:
        if self._reader is None:
            try:
                import easyocr
            except ImportError as exc:
                raise RuntimeError(
                    "EasyOCR no está instalado. Ejecuta 'pip install easyocr' si quieres evaluarlo."
                ) from exc
            self._reader = easyocr.Reader(self._languages, gpu=False, verbose=False)
        return self._reader

    def read(self, image: Image.Image, language: str = "auto") -> OcrResult:
        reader = self._ensure_loaded()
        arr = np.asarray(image.convert("RGB"))
        results = reader.readtext(arr)
        if not results:
            return OcrResult(text="", confidence=0.0)

        lines = sort_ocr_boxes(results)
        scores = [float(item[2]) for item in results]
        avg_conf = sum(scores) / len(scores) if scores else 0.0
        return OcrResult(text=join_ocr_lines(lines), confidence=round(avg_conf, 4))
