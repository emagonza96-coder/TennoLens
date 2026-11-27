"""Motor OCR en CPU basado en RapidOCR (ONNX Runtime)."""

from __future__ import annotations

from typing import Any

import numpy as np
from PIL import Image

from relicscanner.ocr.base import OcrEngine, OcrResult
from relicscanner.ocr.preprocess import join_ocr_lines, sort_ocr_boxes


class RapidOcrEngine(OcrEngine):
    """Wrapper perezoso de RapidOCR con límite de hilos para no afectar al juego."""

    name = "rapidocr"
    is_language_specific = False

    def __init__(self, intra_threads: int = 2, inter_threads: int = 1) -> None:
        self._intra_threads = intra_threads
        self._inter_threads = inter_threads
        self._ocr: Any = None

    def _ensure_loaded(self) -> Any:
        if self._ocr is None:
            from rapidocr_onnxruntime import RapidOCR

            self._ocr = RapidOCR(
                intra_op_num_threads=self._intra_threads,
                inter_op_num_threads=self._inter_threads,
            )
        return self._ocr

    def read(self, image: Image.Image, language: str = "auto") -> OcrResult:
        ocr = self._ensure_loaded()
        arr = np.asarray(image.convert("RGB"))
        result, _ = ocr(arr)
        if not result:
            return OcrResult(text="", confidence=0.0)

        lines = sort_ocr_boxes(result)
        scores = [float(item[2]) for item in result]
        avg_conf = sum(scores) / len(scores) if scores else 0.0
        return OcrResult(text=join_ocr_lines(lines), confidence=round(avg_conf, 4))
