"""Pruebas unitarias para el detector automático pasivo (Fase 5)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from relicscanner.capture.detector import (
    FOOTER_REGION,
    RewardScreenDetector,
    detect_reward_cards_from_footer,
)

FIXTURES = Path(__file__).parent / "fixtures"


@dataclass
class _FakeShot:
    size: tuple[int, int]
    bgra: bytes


class _FakeMSS:
    def __init__(self, image: Image.Image) -> None:
        self.monitors = [
            {"left": 0, "top": 0, "width": 1920, "height": 1080},
            {"left": 0, "top": 0, "width": 1920, "height": 1080},
        ]
        self._image = image
        self.grabbed: list[dict[str, int]] = []

    def __enter__(self) -> _FakeMSS:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def grab(self, rect: dict[str, int]) -> _FakeShot:
        self.grabbed.append(dict(rect))
        rgba = self._image.resize((rect["width"], rect["height"])).convert("RGBA")
        r, g, b, a = rgba.split()
        return _FakeShot(size=rgba.size, bgra=Image.merge("RGBA", (b, g, r, a)).tobytes())


def _synthetic_footer(players: int) -> Image.Image:
    """Construye una franja sintética con barras de rareza planas para 2, 3 o 4 jugadores."""
    arr = np.full((15, 980, 3), 24, dtype=np.uint8)
    cw, gap = 238, 4
    start_x = (1920 - (players * cw + (players - 1) * gap)) // 2 - 470
    for i in range(players):
        x0 = start_x + i * (cw + gap)
        arr[6:10, x0 + 6 : x0 + cw - 6] = (140, 140, 145)
    return Image.fromarray(arr, mode="RGB")


@pytest.mark.parametrize(
    ("fixture_name", "expected"),
    [
        ("footer_4p_gold.png", 4),
        ("footer_4p_silver.png", 4),
        ("footer_3p_en.png", 3),
        ("footer_pre_anim.png", None),
        ("footer_1p_mission.png", None),
    ],
)
def test_detect_reward_cards_on_real_captures(fixture_name: str, expected: int | None) -> None:
    with Image.open(FIXTURES / fixture_name) as img:
        assert detect_reward_cards_from_footer(img, region=FOOTER_REGION) == expected


@pytest.mark.parametrize("players", [2, 3, 4])
def test_detect_reward_cards_synthetic_counts(players: int) -> None:
    assert detect_reward_cards_from_footer(_synthetic_footer(players)) == players


def test_detector_requires_consecutive_hits_and_respects_cooldown() -> None:
    now = [100.0]
    footer_4p = _synthetic_footer(4)
    footer_empty = Image.new("RGB", (980, 15), (20, 20, 20))
    detector = RewardScreenDetector(
        cooldown_s=15.0,
        consecutive_hits=2,
        clock=lambda: now[0],
    )

    # 1 detección aislada seguida de vacío no dispara
    assert detector.check_image(footer_4p) is None
    assert detector.check_image(footer_empty) is None

    # 2 detecciones seguidas disparan y activan cooldown de 15s
    assert detector.check_image(footer_4p) is None
    assert detector.check_image(footer_4p) == 4
    assert detector.check_image(footer_4p) is None
    now[0] += 10.0
    assert detector.check_image(footer_4p) is None

    # Tras pasar los 15s vuelve a requerir 2 lecturas consecutivas
    now[0] += 6.0
    assert detector.check_image(footer_4p) is None
    assert detector.check_image(footer_4p) == 4

    # Disparo manual reinicia cooldown y racha
    detector.notify_manual_scan()
    assert detector.check_image(footer_4p) is None


def test_detector_step_grabs_only_footer_region() -> None:
    fake = _FakeMSS(_synthetic_footer(3))
    detector = RewardScreenDetector(monitor=1, consecutive_hits=1, mss_factory=lambda: fake)
    assert detector.step() == 3
    assert len(fake.grabbed) == 1
    assert fake.grabbed[0]["height"] < 30
