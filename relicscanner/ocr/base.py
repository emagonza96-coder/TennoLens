"""Contrato común de motores OCR para intercambiar backend sin tocar el resto."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PIL import Image


@dataclass(frozen=True)
class OcrResult:
    text: str
    confidence: float = 0.0


class OcrEngine(ABC):
    """Interfaz común que implementan winocr_, rapid_ o easy_."""

    name: str = "base"
    is_language_specific: bool = False

    @abstractmethod
    def read(self, image: Image.Image, language: str = "auto") -> OcrResult:
        """Extrae texto y confianza de una imagen recortada."""
