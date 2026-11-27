"""Módulo de cálculo de ranuras por número de jugadores."""

from relicscanner.layout.slots import (
    SlotBox,
    compute_slot_boxes,
    slice_mission_loot_slots,
    slice_reward_slots,
)

__all__ = ["SlotBox", "compute_slot_boxes", "slice_mission_loot_slots", "slice_reward_slots"]
