"""Detección pasiva de polaridades en ranuras vacías y reordenamiento óptimo de mods."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from relicscanner.builds.client import BuildVariant, ModSlotEntry

# Coordenadas normalizadas reales del centro de cada ranura en MEJORAS (16:9).
SLOT_CENTERS_WARFRAME: dict[str, tuple[float, float]] = {
    "aura-0": (0.499, 0.244),
    "exilus": (0.625, 0.244),
    "normal-0": (0.372, 0.366),
    "normal-1": (0.499, 0.366),
    "normal-2": (0.625, 0.366),
    "normal-3": (0.753, 0.366),
    "normal-4": (0.372, 0.490),
    "normal-5": (0.499, 0.490),
    "normal-6": (0.625, 0.490),
    "normal-7": (0.753, 0.490),
    "arcane-0": (0.892, 0.232),
    "arcane-1": (0.892, 0.432),
}

SLOT_CENTERS_WEAPON: dict[str, tuple[float, float]] = {
    "stance-0": (0.490, 0.205),
    "normal-0": (0.363, 0.305),
    "normal-1": (0.490, 0.305),
    "normal-2": (0.616, 0.305),
    "normal-3": (0.743, 0.305),
    "normal-4": (0.363, 0.429),
    "normal-5": (0.490, 0.429),
    "normal-6": (0.616, 0.429),
    "normal-7": (0.743, 0.429),
    "arcane-0": (0.892, 0.230),
    "arcane-1": (0.892, 0.505),
    "exilus": (0.890, 0.371),
}

POLARITY_SHORT_LABELS: dict[str, str] = {
    "madurai": "V",
    "vazarin": "D",
    "naramon": "—",
    "zenurik": "=",
    "unairu": "U",
    "umbra": "Ψ",
    "any": "Omni",
}

POLARITY_DISPLAY_NAMES: dict[str, str] = {
    "madurai": "Madurai",
    "vazarin": "Vazarin",
    "naramon": "Naramon",
    "zenurik": "Zenurik",
    "unairu": "Unairu",
    "umbra": "Umbra",
    "any": "Omni",
}


def polarity_display_name(polarity: str | None) -> str:
    """Devuelve el nombre legible de la polaridad (Madurai, Vazarin, Naramon, etc.)."""
    norm = normalize_polarity_name(polarity)
    if norm is None:
        return ""
    return POLARITY_DISPLAY_NAMES.get(norm, norm.capitalize())

# Plantillas 12x12 limpias (0..255) extraídas y calibradas del HUD de Warframe / SVGs oficiales.
_MADURAI_12: tuple[tuple[int, ...], ...] = (
    (0, 64, 0, 0, 0, 0, 0, 0, 0, 147, 159, 0),
    (57, 0, 0, 0, 0, 0, 0, 0, 0, 147, 172, 0),
    (0, 0, 0, 0, 0, 0, 0, 0, 0, 121, 178, 64),
    (0, 0, 0, 0, 0, 0, 0, 0, 0, 128, 255, 198),
    (0, 0, 0, 0, 0, 0, 0, 0, 0, 147, 236, 108),
    (0, 0, 0, 0, 0, 0, 0, 0, 0, 172, 172, 0),
    (0, 0, 0, 0, 0, 0, 0, 0, 0, 166, 128, 0),
    (0, 0, 0, 0, 0, 0, 0, 0, 0, 83, 0, 0),
    (0, 0, 0, 0, 0, 0, 0, 0, 57, 0, 0, 0),
    (0, 0, 0, 0, 0, 0, 0, 0, 64, 0, 0, 0),
    (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    (0, 57, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
)

_VAZARIN_12: tuple[tuple[int, ...], ...] = (
    (0, 73, 0, 0, 0, 0, 0, 58, 138, 153, 168, 197),
    (58, 0, 0, 0, 0, 0, 0, 0, 0, 124, 219, 255),
    (66, 0, 0, 0, 0, 0, 0, 0, 0, 0, 117, 168),
    (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    (58, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    (0, 58, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    (0, 66, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
)

_NARAMON_12: tuple[tuple[int, ...], ...] = (
    (0, 0, 74, 69, 0, 0, 0, 0, 0, 0, 0, 0),
    (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    (64, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    (64, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    (0, 0, 0, 0, 0, 0, 0, 138, 96, 74, 74, 69),
    (0, 0, 0, 0, 0, 0, 0, 255, 202, 170, 175, 197),
    (0, 0, 0, 0, 0, 0, 0, 207, 138, 112, 128, 138),
    (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
)

_TEMPLATES_CACHE: dict[str, np.ndarray] | None = None


def _normalize_12(arr: np.ndarray) -> np.ndarray:
    out = arr.astype(np.float32, copy=True)
    out -= out.mean()
    norm = float(np.linalg.norm(out))
    return out / norm if norm > 1e-6 else out


def _svg_12(draw_fn) -> np.ndarray:
    im = Image.new("L", (48, 48), 0)
    draw_fn(ImageDraw.Draw(im))
    sm = im.resize((12, 12), Image.BILINEAR).filter(ImageFilter.GaussianBlur(0.5))
    return _normalize_12(np.asarray(sm, dtype=np.float32))


def _get_templates() -> dict[str, np.ndarray]:
    global _TEMPLATES_CACHE
    if _TEMPLATES_CACHE is None:
        _TEMPLATES_CACHE = {
            "madurai": _normalize_12(np.asarray(_MADURAI_12, dtype=np.float32)),
            "vazarin": _normalize_12(np.asarray(_VAZARIN_12, dtype=np.float32)),
            "naramon": _normalize_12(np.asarray(_NARAMON_12, dtype=np.float32)),
            "zenurik": _svg_12(
                lambda d: (
                    d.polygon([(4, 12), (34, 14), (32, 21), (10, 21)], fill=255),
                    d.polygon([(14, 27), (44, 29), (42, 36), (20, 36)], fill=255),
                )
            ),
            "unairu": _svg_12(
                lambda d: d.polygon(
                    [(10, 39), (8, 20), (18, 9), (32, 8), (24, 18), (43, 25), (15, 25), (12, 39)],
                    fill=255,
                )
            ),
            "umbra": _svg_12(
                lambda d: (
                    d.line([(8, 7), (8, 27), (24, 35), (40, 27), (40, 7)], fill=255, width=6),
                    d.line([(24, 15), (24, 44)], fill=255, width=6),
                )
            ),
            "any": _svg_12(
                lambda d: (
                    d.arc([8, 6, 40, 42], start=295, end=105, fill=255, width=6),
                    d.arc([8, 6, 40, 42], start=115, end=285, fill=255, width=6),
                )
            ),
        }
    return _TEMPLATES_CACHE


def detect_slot_polarities(
    full_image: Image.Image,
    layout_kind: str = "warframe",
    min_dog: float = 22.0,
    min_score: float = 0.60,
) -> dict[str, str | None]:
    """Detecta polaridades visibles en ranuras vacías desde la esquina superior derecha de cada espacio."""
    gray = full_image.convert("L")
    w, h = gray.size
    ui_w = min(w, round(h * (16 / 9)))
    ui_left = (w - ui_w) // 2

    is_wp = layout_kind != "warframe"
    centers = SLOT_CENTERS_WEAPON if is_wp else SLOT_CENTERS_WARFRAME
    check_keys = [k for k in ("aura-0", "stance-0", "exilus", *(f"normal-{i}" for i in range(8))) if k in centers]
    tmpls = _get_templates()

    detected: dict[str, str | None] = {}
    for key in check_keys:
        cx, cy = centers[key]
        if is_wp and key == "exilus":
            dx0, dx1, dy0, dy1 = 0.041, 0.056, -0.044, -0.017
        elif is_wp:
            dx0, dx1, dy0, dy1 = 0.035, 0.051, -0.042, -0.017
        else:
            dx0, dx1, dy0, dy1 = 0.036, 0.050, -0.043, -0.018

        box = (
            ui_left + int(ui_w * (cx + dx0)),
            int(h * (cy + dy0)),
            ui_left + int(ui_w * (cx + dx1)),
            int(h * (cy + dy1)),
        )
        if box[2] <= box[0] or box[3] <= box[1]:
            detected[key] = None
            continue

        cp = gray.crop(box).resize((20, 20), Image.BILINEAR)
        arr = np.asarray(cp, dtype=np.float32)
        blur = np.asarray(cp.filter(ImageFilter.GaussianBlur(1.5)), dtype=np.float32)
        dog = np.maximum(0.0, arr - blur)
        if float(dog[2:18, 2:18].max()) < min_dog:
            detected[key] = None
            continue

        best_pol: str | None = None
        best_score = -1.0
        for dy in range(0, 9):
            for dx in range(0, 9):
                win = dog[dy : dy + 12, dx : dx + 12]
                wn = _normalize_12(win)
                if float(np.linalg.norm(wn)) < 1e-3:
                    continue
                for pol_name, tm in tmpls.items():
                    sc = float(np.sum(wn * tm))
                    if sc > best_score:
                        best_score = sc
                        best_pol = pol_name

        detected[key] = best_pol if best_score >= min_score else None
    return detected


def normalize_polarity_name(polarity: str | None) -> str | None:
    if not polarity:
        return None
    low = polarity.strip().lower()
    if not low or low in {"universal", "none", "empty"}:
        return None
    return low


@dataclass(frozen=True)
class SlotAssignment:
    """Resultado de emparejar un mod contra la polaridad de la ranura asignada."""

    slot_key: str
    mod: ModSlotEntry
    slot_polarity: str | None
    status: str  # "positive" | "negative" | "neutral"
    effective_drain: int


@dataclass(frozen=True)
class AlignedBuildLayout:
    """Variante reordenada para aprovechar polaridades positivas y avisar las negativas."""

    slots: dict[str, SlotAssignment]
    positive_count: int
    negative_slots: tuple[str, ...]
    net_effective_drain: int


def evaluate_slot_polarity(
    slot_key: str,
    mod: ModSlotEntry,
    slot_polarity: str | None,
) -> tuple[str, int]:
    """Devuelve ('positive'|'negative'|'neutral', drenaje_efectivo) para una pareja ranura/mod."""
    s_pol = normalize_polarity_name(slot_polarity)
    m_pol = normalize_polarity_name(mod.polarity)
    base = mod.drain_at_rank
    is_bonus_slot = slot_key.startswith("aura") or slot_key.startswith("stance")

    if s_pol is None or m_pol is None:
        return "neutral", (-base if is_bonus_slot else base)
    if s_pol == "any" or s_pol == m_pol:
        return "positive", (-(base * 2) if is_bonus_slot else math.ceil(base / 2))
    # Polaridad negativa: Aura/Postura aporta menos (~80%) y ranura normal cuesta +25% (redondeo arriba).
    neg_cost = -(math.floor(base * 0.8)) if is_bonus_slot else math.ceil(base * 1.25)
    return "negative", neg_cost


def slot_display_tag(slot_key: str) -> str:
    if slot_key.startswith("aura"):
        return "Aura"
    if slot_key.startswith("stance"):
        return "Postura"
    if slot_key == "exilus":
        return "Exilus"
    if slot_key.startswith("normal-"):
        return f"#{int(slot_key.split('-')[1]) + 1}"
    return slot_key


def align_variant_to_polarities(
    variant: BuildVariant,
    slot_polarities: dict[str, str | None] | None,
) -> AlignedBuildLayout:
    """Reordena normal-0..7 mediante DP bitmask para maximizar polaridades positivas y avisar negativas."""
    pol_map = slot_polarities or {}
    assignments: dict[str, SlotAssignment] = {}

    for fixed_key in ("aura-0", "stance-0", "exilus"):
        mod = variant.slots.get(fixed_key)
        if mod is None:
            continue
        s_pol = normalize_polarity_name(pol_map.get(fixed_key))
        status, eff = evaluate_slot_polarity(fixed_key, mod, s_pol)
        assignments[fixed_key] = SlotAssignment(fixed_key, mod, s_pol, status, eff)

    normal_items: list[tuple[int, ModSlotEntry]] = []
    for i in range(8):
        mod = variant.slots.get(f"normal-{i}")
        if mod is not None:
            normal_items.append((i, mod))

    n_mods = len(normal_items)
    if n_mods > 0:
        slot_pols = [normalize_polarity_name(pol_map.get(f"normal-{j}")) for j in range(8)]
        # Costo/puntaje para asignar mod i en ranura j
        pair_scores: list[list[tuple[int, int]]] = []
        for orig_i, mod in normal_items:
            row_scores: list[tuple[int, int]] = []
            for j in range(8):
                status, _ = evaluate_slot_polarity(f"normal-{j}", mod, slot_pols[j])
                pol_w = 1000 if status == "positive" else (-1200 if status == "negative" else 0)
                disp_w = -abs(j - orig_i)
                row_scores.append((pol_w, disp_w))
            pair_scores.append(row_scores)

        # Bitmask DP exacto sobre 8 ranuras (2^8 = 256 estados): asigna mods[0..k-1] a máscaras de tamaño k.
        neg_inf = (-10**9, -10**9)
        dp: list[tuple[int, int]] = [neg_inf] * (1 << 8)
        choice: list[int] = [-1] * (1 << 8)
        dp[0] = (0, 0)

        by_pop: list[list[int]] = [[] for _ in range(n_mods + 1)]
        for mask in range(1 << 8):
            k = mask.bit_count()
            if k <= n_mods:
                by_pop[k].append(mask)

        for k in range(n_mods):
            for mask in by_pop[k]:
                cur = dp[mask]
                if cur == neg_inf:
                    continue
                for j in range(8):
                    if mask & (1 << j):
                        continue
                    pw, dw = pair_scores[k][j]
                    cand = (cur[0] + pw, cur[1] + dw)
                    nxt = mask | (1 << j)
                    if cand > dp[nxt]:
                        dp[nxt] = cand
                        choice[nxt] = j

        best_mask = max(by_pop[n_mods], key=lambda m: dp[m])
        assigned_slots = [0] * n_mods
        cur_mask = best_mask
        for k in range(n_mods - 1, -1, -1):
            j = choice[cur_mask]
            assigned_slots[k] = j
            cur_mask ^= 1 << j

        for (_, mod), target_j in zip(normal_items, assigned_slots):
            s_key = f"normal-{target_j}"
            s_pol = slot_pols[target_j]
            status, eff = evaluate_slot_polarity(s_key, mod, s_pol)
            assignments[s_key] = SlotAssignment(s_key, mod, s_pol, status, eff)

    pos_count = sum(1 for a in assignments.values() if a.status == "positive")
    neg_keys = [k for k in ("aura-0", "stance-0", "exilus", *(f"normal-{i}" for i in range(8))) if k in assignments and assignments[k].status == "negative"]
    net_drain = sum(a.effective_drain for a in assignments.values())

    return AlignedBuildLayout(
        slots=assignments,
        positive_count=pos_count,
        negative_slots=tuple(neg_keys),
        net_effective_drain=net_drain,
    )
