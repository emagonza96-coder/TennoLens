"""Pruebas unitarias del cálculo de ranuras para 1, 2, 3 y 4 jugadores."""

from __future__ import annotations

import pytest
from PIL import Image

from relicscanner.core.config import RegionConfig
from relicscanner.layout.slots import compute_slot_boxes, slice_mission_loot_slots, slice_reward_slots


@pytest.mark.parametrize("players", [1, 2, 3, 4])
def test_slot_boxes_centered_and_ordered(players: int) -> None:
    boxes = compute_slot_boxes(strip_width=980, strip_height=65, players=players, region=RegionConfig())
    assert len(boxes) == players

    for idx, box in enumerate(boxes):
        assert box.index == idx
        assert 0 <= box.left < box.right <= 980
        assert box.height == 65
        if idx > 0:
            assert box.left > boxes[idx - 1].right

    # Simetría respecto al centro de la franja (490)
    span_left = boxes[0].left
    span_right = 980 - boxes[-1].right
    assert abs(span_left - span_right) <= 1


def test_slice_reward_slots_returns_expected_crops() -> None:
    strip = Image.new("RGB", (980, 65), (0, 0, 0))
    crops = slice_reward_slots(strip, players=4)
    assert len(crops) == 4
    assert all(c.size == (230, 65) for c in crops)


@pytest.mark.parametrize("bad_players", [0, 5, -1])
def test_invalid_player_count_raises(bad_players: int) -> None:
    with pytest.raises(ValueError, match="players"):
        compute_slot_boxes(strip_width=980, strip_height=65, players=bad_players)


def test_slice_mission_loot_slots_splits_five_tiles() -> None:
    loot_strip = Image.new("RGB", (900, 52), (0, 0, 0))
    tiles = slice_mission_loot_slots(loot_strip, tiles=5)
    assert len(tiles) == 5
    assert all(t.size == (174, 52) for t in tiles)
