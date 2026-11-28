"""Pruebas para detección de polaridades en ranuras vacías y alineamiento óptimo de builds."""

from __future__ import annotations

from relicscanner.builds.client import ArcaneEntry, BuildVariant, ModSlotEntry
from relicscanner.builds.polarity import (
    align_variant_to_polarities,
    evaluate_slot_polarity,
    polarity_display_name,
)


def _mod(slot_key: str, name: str, polarity: str, drain: int, rank: int = 5) -> ModSlotEntry:
    return ModSlotEntry(
        slot_key=slot_key,
        unique_name=f"/Lotus/{name}",
        name_en=name,
        name_es=name,
        rank=rank,
        fusion_limit=rank,
        base_drain=max(0, drain - rank),
        polarity=polarity,
        rarity="Rare",
        is_exilus=(slot_key == "exilus"),
    )


def test_align_variant_moves_normal_mods_into_positive_slots_and_flags_negative() -> None:
    # Caso Mesa Prime: aura=madurai, normal-0=naramon, normal-1=vazarin, normal-4=naramon, normal-7=madurai
    variant = BuildVariant(
        variant_id="v0",
        label="Mesa",
        slots={
            "aura-0": _mod("aura-0", "Pistol Amp", "madurai", 7),
            "exilus": _mod("exilus", "Power Drift", "zenurik", 9),
            # Originalmente colocados sin orden de polaridad:
            "normal-0": _mod("normal-0", "Umbral Intensify", "umbra", 16),
            "normal-1": _mod("normal-1", "Blind Rage", "madurai", 16),
            "normal-2": _mod("normal-2", "Equilibrium", "naramon", 14),
            "normal-3": _mod("normal-3", "Primed Flow", "naramon", 14),
            "normal-4": _mod("normal-4", "Narrow Minded", "vazarin", 16),
            "normal-5": _mod("normal-5", "Adaptation", "vazarin", 12),
        },
        arcanes=[ArcaneEntry("/Lotus/A0", "Arcane Velocity", "Velocidad Arcana", 5, "Uncommon", "Warframe")],
    )
    player_pols = {
        "aura-0": "madurai",
        "exilus": None,
        "normal-0": "naramon",
        "normal-1": "vazarin",
        "normal-2": None,
        "normal-3": None,
        "normal-4": "naramon",
        "normal-5": None,
        "normal-6": None,
        "normal-7": "madurai",
    }

    aligned = align_variant_to_polarities(variant, player_pols)
    # Todas las 5 ranuras polarizadas del jugador deben quedar aprovechadas positivamente:
    assert aligned.positive_count == 5
    assert aligned.negative_slots == ()
    assert aligned.slots["aura-0"].status == "positive"
    assert aligned.slots["aura-0"].effective_drain == -14  # Aura compatible duplica capacidad
    assert aligned.slots["normal-0"].mod.name_en in {"Equilibrium", "Primed Flow"}
    assert aligned.slots["normal-4"].mod.name_en in {"Equilibrium", "Primed Flow"}
    assert aligned.slots["normal-1"].mod.name_en in {"Narrow Minded", "Adaptation"}
    assert aligned.slots["normal-7"].mod.name_en == "Blind Rage"
    assert aligned.slots["normal-7"].effective_drain == 8


def test_negative_polarity_notification_when_mismatch_unavoidable() -> None:
    variant = BuildVariant(
        variant_id="v0",
        label="Conflict",
        slots={
            "aura-0": _mod("aura-0", "Pistol Amp", "madurai", 7),
            # 8 mods todos madurai, pero normal-0 del jugador tiene vazarin
            **{f"normal-{i}": _mod(f"normal-{i}", f"Mod{i}", "madurai", 12) for i in range(8)},
        },
        arcanes=[],
    )
    player_pols = {
        "aura-0": "naramon",
        "normal-0": "vazarin",
        **{f"normal-{i}": None for i in range(1, 8)},
    }

    aligned = align_variant_to_polarities(variant, player_pols)
    assert "aura-0" in aligned.negative_slots
    assert "normal-0" in aligned.negative_slots
    assert evaluate_slot_polarity("normal-0", variant.slots["normal-0"], "any") == ("positive", 6)
    assert polarity_display_name("madurai") == "Madurai"
    assert polarity_display_name("naramon") == "Naramon"
    assert polarity_display_name("any") == "Omni"
    assert polarity_display_name("universal") == ""
