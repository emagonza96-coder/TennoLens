"""Preprocesado multi-estrategia adaptable a cualquier tema de color de Warframe."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import numpy as np
from PIL import Image, ImageFilter, ImageOps

WARFRAME_UI_THEMES: dict[str, tuple[str, tuple[float, float, float] | None]] = {
    "auto": ("Auto (inteligente)", None),
    "vitruvian": ("Vitruvian (Dorado)", (185.0, 162.0, 106.0)),
    "equinox": ("Equinox (Plata)", (155.0, 155.0, 162.0)),
    "orokin": ("Orokin (Crema)", (205.0, 188.0, 142.0)),
    "lotus": ("Lotus (Azul suave)", (168.0, 195.0, 232.0)),
    "corpus": ("Corpus (Cian)", (98.0, 198.0, 228.0)),
    "grineer": ("Grineer (Ámbar)", (226.0, 158.0, 74.0)),
    "stalker": ("Stalker (Carmesí)", (214.0, 76.0, 76.0)),
    "tenno": ("Tenno (Celeste)", (125.0, 188.0, 224.0)),
    "contrast": ("Alto Contraste (Blanco)", (235.0, 235.0, 235.0)),
}


def resolve_theme_rgb(ui_theme: str) -> tuple[float, float, float] | None:
    """Devuelve el RGB esperado para un tema de Warframe o None en modo 'auto'."""
    entry = WARFRAME_UI_THEMES.get(ui_theme.strip().lower())
    return entry[1] if entry is not None else None


def estimate_text_color(image: Image.Image, min_lum: float = 80.0) -> tuple[float, float, float]:
    """Estima el color RGB dominante del texto en la franja inferior de las cartas."""
    rgb = np.asarray(image.convert("RGB"), dtype=np.float32)
    y0 = int(rgb.shape[0] * 0.35)
    y1 = max(y0 + 1, int(rgb.shape[0] * 0.95))
    band = rgb[y0:y1, :]
    lum = band.max(axis=2)
    lo, hi = np.percentile(lum, [86, 97])
    sample = band[(lum >= max(float(lo), min_lum)) & (lum <= max(float(hi), min_lum + 30.0))]
    if len(sample) < 20:
        sample = band[lum >= max(float(lo), min_lum)]
    if len(sample) == 0:
        return (200.0, 180.0, 130.0)
    med = np.median(sample, axis=0)
    return (float(med[0]), float(med[1]), float(med[2]))


def isolate_theme_text(
    image: Image.Image,
    target_rgb: tuple[float, float, float] | None = None,
    min_lum: float = 80.0,
) -> Image.Image:
    """Aísla el texto cuyo color coincide con el tema estimado (tinta negra sobre blanco)."""
    target = np.array(target_rgb or estimate_text_color(image, min_lum=min_lum), dtype=np.float32)
    rgb = np.asarray(image.convert("RGB"), dtype=np.float32)
    lum = rgb.max(axis=2)
    dist = np.linalg.norm(rgb - target, axis=2)

    mask = (dist <= 60.0) & (lum >= min_lum)
    gray = np.full(lum.shape, 255, dtype=np.uint8)
    strength = np.clip((1.0 - dist / 70.0) * 255.0, 0.0, 255.0).astype(np.uint8)
    gray[mask] = 255 - strength[mask]
    return Image.fromarray(gray, mode="L").convert("RGB")


def isolate_local_contrast(image: Image.Image) -> Image.Image:
    """Resalta texto por contraste local RGB sin asumir ningún tono de color."""
    rgb_img = image.convert("RGB")
    rgb = np.asarray(rgb_img, dtype=np.float32)
    bg = np.asarray(rgb_img.filter(ImageFilter.GaussianBlur(radius=7)), dtype=np.float32)
    diff = np.linalg.norm(np.maximum(rgb - bg, 0.0), axis=2)

    peak = max(float(np.percentile(diff, 99.2)), 25.0)
    norm = np.clip((diff - 10.0) / (peak - 10.0), 0.0, 1.0)
    gray = (255.0 - norm * 255.0).astype(np.uint8)
    return Image.fromarray(gray, mode="L").convert("RGB")


def _scale_and_pad(image: Image.Image, scale: int, pad_px: int, bg: tuple[int, int, int]) -> Image.Image:
    work = image
    if scale > 1:
        work = work.resize((work.width * scale, work.height * scale), Image.Resampling.BICUBIC)
    if pad_px > 0:
        work = ImageOps.expand(work, border=pad_px, fill=bg)
    return work


def preprocess_slot(
    image: Image.Image,
    scale: int = 2,
    mode: str = "auto",
    pad_px: int = 16,
    target_rgb: tuple[float, float, float] | None = None,
) -> Image.Image:
    """Prepara una ranura para OCR según la estrategia pedida."""
    if mode in {"auto", "theme"}:
        work = isolate_theme_text(image, target_rgb=target_rgb)
        return _scale_and_pad(work, scale=scale, pad_px=pad_px, bg=(255, 255, 255))
    if mode == "local":
        work = isolate_local_contrast(image)
        return _scale_and_pad(work, scale=scale, pad_px=pad_px, bg=(255, 255, 255))
    if mode == "invert":
        work = ImageOps.invert(image.convert("L")).convert("RGB")
        return _scale_and_pad(work, scale=scale, pad_px=pad_px, bg=(255, 255, 255))
    if mode == "upscale":
        return _scale_and_pad(image.convert("RGB"), scale=scale, pad_px=pad_px, bg=(20, 20, 20))
    raise ValueError(f"Modo de preprocesado desconocido: {mode!r}")


def _rgb_diff(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return float(np.linalg.norm(np.array(a) - np.array(b)))


def iter_slot_candidates(
    slot_image: Image.Image,
    strip_color: tuple[float, float, float] | None = None,
    scale: int = 2,
    preferred_rgb: tuple[float, float, float] | None = None,
) -> Iterator[Image.Image]:
    """Genera variantes de forma perezosa priorizando el color de tema elegido o aprendido."""
    tried_colors: list[tuple[float, float, float]] = []

    if preferred_rgb is not None:
        tried_colors.append(preferred_rgb)
        yield preprocess_slot(slot_image, scale=scale, mode="theme", target_rgb=preferred_rgb)

    if strip_color is not None and all(_rgb_diff(strip_color, c) > 14.0 for c in tried_colors):
        tried_colors.append(strip_color)
        yield preprocess_slot(slot_image, scale=scale, mode="theme", target_rgb=strip_color)

    yield preprocess_slot(slot_image, scale=scale, mode="local")

    slot_color = estimate_text_color(slot_image)
    if all(_rgb_diff(slot_color, c) > 18.0 for c in tried_colors):
        yield preprocess_slot(slot_image, scale=scale, mode="theme", target_rgb=slot_color)

    yield preprocess_slot(slot_image, scale=scale, mode="invert")


def build_slot_candidates(
    slot_image: Image.Image,
    strip_color: tuple[float, float, float] | None = None,
    scale: int = 2,
    preferred_rgb: tuple[float, float, float] | None = None,
) -> list[Image.Image]:
    """Devuelve lista completa de variantes para pruebas o inspección directa."""
    return list(
        iter_slot_candidates(
            slot_image,
            strip_color=strip_color,
            scale=scale,
            preferred_rgb=preferred_rgb,
        )
    )


def join_ocr_lines(lines: list[str]) -> str:
    """Une líneas partidas de una misma carta en una cadena limpia."""
    cleaned = [line.strip() for line in lines if line and line.strip()]
    return " ".join(" ".join(cleaned).split())


def sort_ocr_boxes(items: list[Any], line_tolerance_px: float = 18.0) -> list[str]:
    """Agrupa cajas OCR en líneas por su centro vertical y ordena de izquierda a derecha."""
    rows: list[tuple[float, float, str]] = []
    for box, text, _ in items:
        xs = [float(pt[0]) for pt in box]
        ys = [float(pt[1]) for pt in box]
        cy = (min(ys) + max(ys)) / 2.0
        rows.append((cy, min(xs), str(text)))

    rows.sort(key=lambda r: r[0])
    lines: list[list[tuple[float, str]]] = []
    last_cy: float | None = None
    for cy, min_x, text in rows:
        if last_cy is None or abs(cy - last_cy) > line_tolerance_px:
            lines.append([(min_x, text)])
            last_cy = cy
        else:
            lines[-1].append((min_x, text))

    return [" ".join(tok for _, tok in sorted(line, key=lambda t: t[0])) for line in lines]
