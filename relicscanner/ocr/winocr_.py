"""Motor OCR nativo de Windows mediante WinRT (Windows.Media.Ocr)."""

from __future__ import annotations

import asyncio
import sys
from typing import Any

from PIL import Image

from relicscanner.ocr.base import OcrEngine, OcrResult
from relicscanner.ocr.preprocess import join_ocr_lines


class WindowsOcrEngine(OcrEngine):
    """Usa los paquetes de idioma OCR instalados en Windows sin modelos externos."""

    name = "winocr"
    is_language_specific = True

    def __init__(self) -> None:
        if sys.platform != "win32":
            raise RuntimeError("WindowsOcrEngine solo está disponible en Windows.")
        self._engines: dict[str, Any] = {}
        self._available_tags: list[str] | None = None

    def _get_available_tags(self) -> list[str]:
        if self._available_tags is None:
            from winrt.windows.media.ocr import OcrEngine as WinOcr

            langs = WinOcr.available_recognizer_languages
            self._available_tags = [lang.language_tag for lang in langs]
        return self._available_tags

    def _pick_tag(self, language: str) -> str | None:
        tags = self._get_available_tags()
        if not tags:
            return None
        prefix = language.lower()
        if prefix in {"es", "en"}:
            for tag in tags:
                if tag.lower().startswith(prefix):
                    return tag
        return tags[0]

    def _get_engine(self, language: str) -> Any:
        key = language.lower()
        if key in self._engines:
            return self._engines[key]

        from winrt.windows.globalization import Language
        from winrt.windows.media.ocr import OcrEngine as WinOcr

        tag = self._pick_tag(key)
        engine = (
            WinOcr.try_create_from_language(Language(tag))
            if tag
            else WinOcr.try_create_from_user_profile_languages()
        )
        if engine is None:
            raise RuntimeError(
                f"No hay motor Windows OCR disponible para '{language}'. "
                f"Idiomas detectados: {self._get_available_tags()}"
            )
        self._engines[key] = engine
        return engine

    async def _recognize_async(self, image: Image.Image, engine: Any) -> OcrResult:
        from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.storage.streams import DataWriter

        rgba = image.convert("RGBA")
        writer = DataWriter()
        writer.write_bytes(rgba.tobytes())
        buf = writer.detach_buffer()
        bitmap = SoftwareBitmap.create_copy_from_buffer(
            buf, BitmapPixelFormat.RGBA8, rgba.width, rgba.height
        )
        result = await engine.recognize_async(bitmap)
        lines = [line.text for line in result.lines]
        text = join_ocr_lines(lines) if lines else (result.text or "").strip()
        return OcrResult(text=text, confidence=1.0 if text else 0.0)

    def read(self, image: Image.Image, language: str = "auto") -> OcrResult:
        engine = self._get_engine(language)
        return asyncio.run(self._recognize_async(image, engine))
