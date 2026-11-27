"""Pruebas unitarias para cálculo de región y guardado de capturas."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest
from PIL import Image

from relicscanner.capture.screen import ScreenCapturer, compute_crop_box
from relicscanner.core.config import AppConfig, RegionConfig
from relicscanner.core.pipeline import CapturePipeline


@dataclass
class _FakeShot:
    size: tuple[int, int]
    bgra: bytes


class _FakeMSS:
    def __init__(self, monitors: list[dict[str, int]]) -> None:
        self.monitors = monitors
        self.grabbed_rects: list[dict[str, int]] = []

    def __enter__(self) -> _FakeMSS:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def grab(self, rect: dict[str, int]) -> _FakeShot:
        self.grabbed_rects.append(dict(rect))
        w, h = int(rect["width"]), int(rect["height"])
        # Fondo azul oscuro (BGRA) excepto la banda calibrada en dorado claro para verificar recorte
        if w == 1920 and h == 1080:
            img = Image.new("RGBA", (w, h), (10, 20, 30, 255))
            band = Image.new("RGBA", (980, 65), (220, 200, 140, 255))
            img.paste(band, (470, 400))
            b, g, r, a = img.split()
            bgra = Image.merge("RGBA", (r, g, b, a)).tobytes()
            return _FakeShot(size=(w, h), bgra=bgra)

        img = Image.new("RGBA", (w, h), (140, 200, 220, 255))
        return _FakeShot(size=(w, h), bgra=img.tobytes())


def test_compute_crop_box_1080p() -> None:
    mon = {"left": 0, "top": 0, "width": 1920, "height": 1080}
    box = compute_crop_box(mon, RegionConfig())
    assert box == {"left": 470, "top": 400, "width": 980, "height": 65}


def test_compute_crop_box_displaced_secondary_monitor() -> None:
    mon = {"left": -2560, "top": 100, "width": 2560, "height": 1440}
    region = RegionConfig(left=0.25, top=0.5, right=0.75, bottom=0.6)
    box = compute_crop_box(mon, region)
    assert box == {"left": -1920, "top": 820, "width": 1280, "height": 144}


def test_capture_cropped_only(tmp_path: Path) -> None:
    fake = _FakeMSS(
        [
            {"left": 0, "top": 0, "width": 1920, "height": 1080},
            {"left": 0, "top": 0, "width": 1920, "height": 1080},
        ]
    )
    capturer = ScreenCapturer(mss_factory=lambda: fake)
    pipeline = CapturePipeline(AppConfig(captures_dir=tmp_path), capturer)

    result = pipeline.run_once(save_full=False)

    assert len(fake.grabbed_rects) == 1
    assert fake.grabbed_rects[0] == {"left": 470, "top": 400, "width": 980, "height": 65}
    assert result.cropped_path.is_file()
    assert result.latest_path.is_file()
    assert result.full_path is None
    assert result.latest_full_path is None

    with Image.open(result.latest_path) as saved:
        assert saved.size == (980, 65)


def test_capture_with_full_flag_crops_from_full_frame(tmp_path: Path) -> None:
    fake = _FakeMSS(
        [
            {"left": 0, "top": 0, "width": 1920, "height": 1080},
            {"left": 0, "top": 0, "width": 1920, "height": 1080},
        ]
    )
    capturer = ScreenCapturer(mss_factory=lambda: fake)
    pipeline = CapturePipeline(AppConfig(captures_dir=tmp_path), capturer)

    result = pipeline.run_once(save_full=True)

    assert len(fake.grabbed_rects) == 1
    assert fake.grabbed_rects[0] == {"left": 0, "top": 0, "width": 1920, "height": 1080}
    assert result.full_path is not None and result.full_path.is_file()
    assert result.latest_full_path is not None and result.latest_full_path.is_file()

    with Image.open(result.latest_path) as cropped:
        assert cropped.size == (980, 65)
        assert cropped.getpixel((10, 10)) == (220, 200, 140)

    with Image.open(result.latest_full_path) as full:
        assert full.size == (1920, 1080)


def test_invalid_monitor_index_raises(tmp_path: Path) -> None:
    fake = _FakeMSS(
        [
            {"left": 0, "top": 0, "width": 1920, "height": 1080},
            {"left": 0, "top": 0, "width": 1920, "height": 1080},
        ]
    )
    capturer = ScreenCapturer(mss_factory=lambda: fake)
    with pytest.raises(ValueError, match="Monitor 2 fuera de rango"):
        capturer.capture(monitor=2, region=RegionConfig(), output_dir=tmp_path)


def test_capture_rotation_limits_stored_files(tmp_path: Path) -> None:
    import time

    fake = _FakeMSS(
        [
            {"left": 0, "top": 0, "width": 1920, "height": 1080},
            {"left": 0, "top": 0, "width": 1920, "height": 1080},
        ]
    )
    capturer = ScreenCapturer(mss_factory=lambda: fake)
    pipeline = CapturePipeline(AppConfig(captures_dir=tmp_path, max_captures=2), capturer)

    for _ in range(4):
        pipeline.run_once(save_full=True)
        time.sleep(0.01)

    assert len(list(tmp_path.glob("relic_*.png"))) == 2
    assert len(list(tmp_path.glob("full_*.png"))) == 2
    assert (tmp_path / "latest.png").is_file()
    assert (tmp_path / "latest_full.png").is_file()

    # max_captures=0 conserva solo latest.png y borra históricos previos
    zero_pipe = CapturePipeline(AppConfig(captures_dir=tmp_path, max_captures=0), capturer)
    zero_pipe.run_once(save_full=False)
    assert list(tmp_path.glob("relic_*.png")) == []
    assert (tmp_path / "latest.png").is_file()
