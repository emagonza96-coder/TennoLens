"""Cálculo de recortes de cartas según escuadra de 1 a 4 jugadores."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from PIL import Image


class RegionLike(Protocol):
    left: float
    right: float

# Geometría medida sobre captura real 1920x1080 (cartas de 238 px, paso 242 px).
REF_SCREEN_WIDTH = 1920.0
REF_CARD_WIDTH = 238.0
REF_CARD_GAP = 4.0


def compute_card_row_geometry(
    screen_width: float,
    count: int,
) -> tuple[float, float, float, float]:
    """Devuelve (card_w, gap, start_x, total_w) escalados para 'count' cartas centradas."""
    scale = screen_width / REF_SCREEN_WIDTH
    card_w = REF_CARD_WIDTH * scale
    gap = REF_CARD_GAP * scale
    total_w = count * card_w + (count - 1) * gap
    start_x = (screen_width - total_w) / 2.0
    return card_w, gap, start_x, total_w


@dataclass(frozen=True)
class SlotBox:
    """Coordenadas de una ranura dentro de la franja recortada."""

    index: int
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top


def compute_slot_boxes(
    strip_width: int,
    strip_height: int,
    players: int = 4,
    region: RegionLike | None = None,
    margin_px: int = 4,
) -> list[SlotBox]:
    """Calcula las cajas de cada recompensa centradas en pantalla para 1..4 jugadores."""
    if not (1 <= players <= 4):
        raise ValueError(f"players debe estar entre 1 y 4, recibido {players}")
    if strip_width <= 0 or strip_height <= 0:
        raise ValueError(f"Dimensiones inválidas de franja: {strip_width}x{strip_height}")
    if margin_px < 0:
        raise ValueError(f"margin_px debe ser >= 0, recibido {margin_px}")

    reg_left = region.left if region is not None else 0.245
    reg_right = region.right if region is not None else 0.755
    screen_width = strip_width / (reg_right - reg_left)
    scale = screen_width / REF_SCREEN_WIDTH
    card_w, gap, start_x, _ = compute_card_row_geometry(screen_width, players)
    step = card_w + gap
    crop_left_x = screen_width * reg_left
    trim = round(margin_px * scale)

    boxes: list[SlotBox] = []
    for idx in range(players):
        raw_left = round(start_x + idx * step - crop_left_x) + trim
        raw_right = round(start_x + idx * step + card_w - crop_left_x) - trim
        left = max(0, min(strip_width - 1, raw_left))
        right = max(left + 1, min(strip_width, raw_right))
        boxes.append(SlotBox(index=idx, left=left, top=0, right=right, bottom=strip_height))
    return boxes


def slice_reward_slots(
    strip_image: Image.Image,
    players: int = 4,
    region: RegionLike | None = None,
    margin_px: int = 4,
) -> list[Image.Image]:
    """Recorta la franja capturada en una imagen por jugador (izquierda a derecha)."""
    boxes = compute_slot_boxes(
        strip_width=strip_image.width,
        strip_height=strip_image.height,
        players=players,
        region=region,
        margin_px=margin_px,
    )
    return [strip_image.crop((b.left, b.top, b.right, b.bottom)) for b in boxes]


def slice_mission_loot_slots(
    strip_image: Image.Image,
    tiles: int = 5,
    margin_px: int = 3,
) -> list[Image.Image]:
    """Recorta la fila superior del botín en Misión Completada (modo 1 jugador)."""
    if tiles < 1:
        raise ValueError(f"tiles debe ser >= 1, recibido {tiles}")
    step = strip_image.width / tiles
    crops: list[Image.Image] = []
    for idx in range(tiles):
        left = max(0, round(idx * step) + margin_px)
        right = min(strip_image.width, round((idx + 1) * step) - margin_px)
        if right > left:
            crops.append(strip_image.crop((left, 0, right, strip_image.height)))
    return crops
