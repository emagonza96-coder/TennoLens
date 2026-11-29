"""Catálogo bilingüe ES/EN y resolución por uniqueName desde Warframe PublicExport Plus."""

from __future__ import annotations

import difflib
import json
import os
import re
import tempfile
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import requests

from relicscanner.matching.matcher import normalize_text

PUBLIC_EXPORT_BASE = "https://browse.wf/warframe-public-export-plus"
DEFAULT_BUILDS_CATALOG_TTL_S = 86400
USER_AGENT = "RelicScanner/0.1 (+passive-external)"

_VARIANT_AFFIXES = frozenset(
    {
        "prime",
        "umbra",
        "kuva",
        "tenet",
        "coda",
        "vandal",
        "wraith",
        "prisma",
        "dex",
        "mk1",
        "sancti",
        "rakta",
        "secura",
        "synoid",
        "telos",
        "vaykor",
        "mara",
        "carmine",
        "dragon",
        "mutalist",
        "mutalista",
        "proboscis",
    }
)
_IGNORED_NOISE_TOKENS = _VARIANT_AFFIXES | {"de", "the", "of"}


def equipment_base_key(name_en: str) -> str:
    """Normaliza el nombre base de un equipo eliminando prefijos/sufijos de variante."""
    tokens = [
        tok
        for tok in re.split(r"[\s\-]+", normalize_text(name_en))
        if tok and tok not in _VARIANT_AFFIXES
    ]
    return " ".join(tokens)


def _variant_sort_key(item: "EquipmentItem") -> tuple[int, int, int, str]:
    tokens = [tok for tok in re.split(r"[\s\-]+", normalize_text(item.name_en)) if tok]
    affixes = [tok for tok in tokens if tok in _VARIANT_AFFIXES]
    affix_set = set(affixes)
    if not affixes:
        tier = 0
    elif "prime" in affix_set:
        tier = 1
    elif affix_set & {"kuva", "tenet", "coda"}:
        tier = 2
    else:
        tier = 3
    return (len(affixes), tier, 0 if item.name_en == item.name_es else 1, item.name_en.lower())


@dataclass(frozen=True)
class EquipmentItem:
    """Warframe o arma con uniqueName canónico y nombres en inglés y español."""

    unique_name: str
    name_en: str
    name_es: str
    category: str

    def display_name(self, language: str = "es") -> str:
        if language == "en":
            return self.name_en or self.name_es
        return self.name_es or self.name_en


@dataclass(frozen=True)
class UpgradeCatalogEntry:
    """Nombre bilingüe de un mod o arcano indexado por uniqueName."""

    unique_name: str
    name_en: str
    name_es: str

    def display_name(self, language: str = "es") -> str:
        if language == "en":
            return self.name_en or self.name_es
        return self.name_es or self.name_en


@dataclass(frozen=True)
class EquipmentMatch:
    """Resultado de emparejar texto OCR o búsqueda manual contra el catálogo de equipo."""

    raw_text: str
    normalized_text: str
    item: EquipmentItem | None
    score: float
    status: str  # "accepted" | "uncertain" | "unrecognized"
    matched_language: str | None = None

    def display_name(self, language: str = "es") -> str:
        if self.item is None or self.status == "unrecognized":
            return "no reconocido"
        return self.item.display_name(language)


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=".tmp_", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _infer_weapon_category(unique_name: str, raw: dict[str, Any]) -> str:
    prod_cat = str(raw.get("productCategory", "")).strip().lower()
    if prod_cat == "pistols":
        return "secondary"
    if prod_cat == "melee":
        return "melee"
    if prod_cat == "longguns":
        return "primary"
    if prod_cat in {"spaceguns", "spacemelee"}:
        return prod_cat
    low = unique_name.lower()
    if "/pistols/" in low:
        return "secondary"
    if "/melee/" in low:
        return "melee"
    if "/longguns/" in low:
        return "primary"
    return "weapon"


def _infer_suit_category(unique_name: str) -> str:
    low = unique_name.lower()
    if "/archwing/" in low:
        return "archwing"
    if "/entratimech/" in low:
        return "necramech"
    return "warframes"


def _resolve_dict_name(
    raw_key: str,
    dict_en: dict[str, str],
    dict_es: dict[str, str],
) -> tuple[str, str]:
    en = str(dict_en.get(raw_key, "")).strip()
    es = str(dict_es.get(raw_key, "")).strip()
    if not en and raw_key and not raw_key.startswith("/"):
        en = raw_key.strip()
    return en or es, es or en


def build_catalog_payload(
    dict_en: dict[str, str],
    dict_es: dict[str, str],
    warframes: dict[str, dict[str, Any]],
    weapons: dict[str, dict[str, Any]],
    upgrades: dict[str, dict[str, Any]],
    arcanes: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Construye el diccionario JSON compactado para equipo, mods y arcanos."""
    equipment: list[dict[str, str]] = []
    seen_eq: set[str] = set()

    for unique_name, raw in warframes.items():
        if not isinstance(raw, dict) or not unique_name.startswith("/Lotus/"):
            continue
        if str(raw.get("productCategory", "")) == "Sentinel":
            continue
        name_en, name_es = _resolve_dict_name(str(raw.get("name", "")), dict_en, dict_es)
        if not (name_en or name_es):
            continue
        seen_eq.add(unique_name)
        equipment.append(
            {
                "uniqueName": unique_name,
                "name_en": name_en,
                "name_es": name_es,
                "category": _infer_suit_category(unique_name),
            }
        )

    for unique_name, raw in weapons.items():
        if not isinstance(raw, dict) or unique_name in seen_eq or not unique_name.startswith("/Lotus/"):
            continue
        name_en, name_es = _resolve_dict_name(str(raw.get("name", "")), dict_en, dict_es)
        if not (name_en or name_es):
            continue
        seen_eq.add(unique_name)
        equipment.append(
            {
                "uniqueName": unique_name,
                "name_en": name_en,
                "name_es": name_es,
                "category": _infer_weapon_category(unique_name, raw),
            }
        )

    equipment.sort(key=lambda row: (row["name_en"].lower(), row["uniqueName"]))

    up_map: dict[str, dict[str, str]] = {}
    for unique_name, raw in upgrades.items():
        if not isinstance(raw, dict):
            continue
        name_en, name_es = _resolve_dict_name(str(raw.get("name", "")), dict_en, dict_es)
        if name_en or name_es:
            up_map[unique_name] = {"en": name_en, "es": name_es}

    arc_map: dict[str, dict[str, str]] = {}
    for unique_name, raw in arcanes.items():
        if not isinstance(raw, dict):
            continue
        name_en, name_es = _resolve_dict_name(str(raw.get("name", "")), dict_en, dict_es)
        if name_en or name_es:
            arc_map[unique_name] = {"en": name_en, "es": name_es}

    return {
        "updated_at": time.time(),
        "equipment": equipment,
        "upgrades": up_map,
        "arcanes": arc_map,
    }


def fetch_public_export_json(filename: str, timeout_s: float = 20.0) -> dict[str, Any]:
    url = f"{PUBLIC_EXPORT_BASE}/{filename}"
    resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout_s)
    resp.raise_for_status()
    data = resp.json()
    if not isinstance(data, dict):
        raise ValueError(f"Respuesta inesperada en PublicExport ({filename})")
    return data


class BuildsCatalog:
    """Gestiona caché en disco e índice difuso bilingüe de Warframes, armas, mods y arcanos."""

    def __init__(
        self,
        cache_dir: Path = Path("cache"),
        ttl_s: int = DEFAULT_BUILDS_CATALOG_TTL_S,
        fetcher: Any = fetch_public_export_json,
    ) -> None:
        self.cache_dir = cache_dir
        self.cache_path = cache_dir / "builds_catalog.json"
        self.ttl_s = ttl_s
        self._fetcher = fetcher
        self._lock = threading.Lock()

        self._equipment: list[EquipmentItem] = []
        self._equipment_by_unique: dict[str, EquipmentItem] = {}
        self._upgrades: dict[str, UpgradeCatalogEntry] = {}
        self._arcanes: dict[str, UpgradeCatalogEntry] = {}
        self._search_index: list[tuple[EquipmentItem, str, str]] = []
        self._loaded = False

    def is_fresh(self) -> bool:
        if not self.cache_path.is_file():
            return False
        try:
            payload = json.loads(self.cache_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False
        updated = float(payload.get("updated_at", 0.0) or 0.0)
        return (time.time() - updated) < self.ttl_s

    def _hydrate(self, payload: dict[str, Any]) -> None:
        eq_list: list[EquipmentItem] = []
        eq_map: dict[str, EquipmentItem] = {}
        search_idx: list[tuple[EquipmentItem, str, str]] = []
        for raw in payload.get("equipment", []):
            uniq = str(raw.get("uniqueName", "")).strip()
            if not uniq:
                continue
            item = EquipmentItem(
                unique_name=uniq,
                name_en=str(raw.get("name_en", "")).strip(),
                name_es=str(raw.get("name_es", "")).strip(),
                category=str(raw.get("category", "weapon")).strip(),
            )
            eq_list.append(item)
            eq_map[uniq] = item
            norm_en = normalize_text(item.name_en)
            norm_es = normalize_text(item.name_es)
            if norm_en:
                search_idx.append((item, "en", norm_en))
            if norm_es:
                search_idx.append((item, "es", norm_es))

        up_map = {
            uniq: UpgradeCatalogEntry(
                unique_name=uniq,
                name_en=str(vals.get("en", "")),
                name_es=str(vals.get("es", "")),
            )
            for uniq, vals in (payload.get("upgrades") or {}).items()
            if isinstance(vals, dict)
        }
        arc_map = {
            uniq: UpgradeCatalogEntry(
                unique_name=uniq,
                name_en=str(vals.get("en", "")),
                name_es=str(vals.get("es", "")),
            )
            for uniq, vals in (payload.get("arcanes") or {}).items()
            if isinstance(vals, dict)
        }

        self._equipment = eq_list
        self._equipment_by_unique = eq_map
        self._upgrades = up_map
        self._arcanes = arc_map
        self._search_index = search_idx
        self._loaded = True

    def ensure_loaded(self, force_refresh: bool = False) -> None:
        with self._lock:
            if self._loaded and not force_refresh:
                return
            if not force_refresh and self.cache_path.is_file():
                try:
                    cached = json.loads(self.cache_path.read_text(encoding="utf-8"))
                    updated = float(cached.get("updated_at", 0.0) or 0.0)
                    if cached.get("equipment") and (time.time() - updated) < self.ttl_s:
                        self._hydrate(cached)
                        return
                except (OSError, json.JSONDecodeError):
                    pass

            try:
                dict_en = self._fetcher("dict.en.json")
                dict_es = self._fetcher("dict.es.json")
                warframes = self._fetcher("ExportWarframes.json")
                weapons = self._fetcher("ExportWeapons.json")
                upgrades = self._fetcher("ExportUpgrades.json")
                arcanes = self._fetcher("ExportArcanes.json")
                payload = build_catalog_payload(
                    dict_en=dict_en,
                    dict_es=dict_es,
                    warframes=warframes,
                    weapons=weapons,
                    upgrades=upgrades,
                    arcanes=arcanes,
                )
                _atomic_write_json(self.cache_path, payload)
                self._hydrate(payload)
            except Exception:
                if self.cache_path.is_file():
                    cached = json.loads(self.cache_path.read_text(encoding="utf-8"))
                    self._hydrate(cached)
                    return
                raise

    @property
    def equipment_count(self) -> int:
        return len(self._equipment)

    def get_by_unique_name(self, unique_name: str) -> EquipmentItem | None:
        self.ensure_loaded()
        return self._equipment_by_unique.get(unique_name)

    def translate_mod(self, unique_name: str, fallback_en: str, language: str = "es") -> str:
        if not self._loaded:
            try:
                self.ensure_loaded()
            except Exception:
                return fallback_en
        entry = self._upgrades.get(unique_name)
        return entry.display_name(language) if entry is not None else fallback_en

    def translate_arcane(self, unique_name: str, fallback_en: str, language: str = "es") -> str:
        if not self._loaded:
            try:
                self.ensure_loaded()
            except Exception:
                return fallback_en
        entry = self._arcanes.get(unique_name)
        return entry.display_name(language) if entry is not None else fallback_en

    def get_equipment_variants(self, item: EquipmentItem | None) -> list[EquipmentItem]:
        """Devuelve variantes de la misma familia (ej. Arca Plasmor / Tenet Arca Plasmor)."""
        if item is None:
            return []
        self.ensure_loaded()
        base = equipment_base_key(item.name_en)
        if not base:
            return []
        by_unique: dict[str, EquipmentItem] = {}
        for cand in self._equipment:
            if cand.category != item.category:
                continue
            if equipment_base_key(cand.name_en) == base:
                by_unique[cand.unique_name] = cand
        if len(by_unique) <= 1:
            return []
        return sorted(by_unique.values(), key=_variant_sort_key)

    def match_equipment(
        self,
        raw_text: str,
        language: str = "auto",
        accept_threshold: float = 0.84,
        uncertain_threshold: float = 0.58,
    ) -> EquipmentMatch:
        self.ensure_loaded()
        norm = normalize_text(raw_text)
        if not norm:
            return EquipmentMatch(raw_text=raw_text, normalized_text="", item=None, score=0.0, status="unrecognized")

        q_tokens = norm.split()
        q_core = [tok for tok in q_tokens if tok not in _IGNORED_NOISE_TOKENS]
        q_mods = {tok for tok in q_tokens if tok in _VARIANT_AFFIXES}

        for item, lang, cand_norm in self._search_index:
            if language != "auto" and lang != language:
                continue
            if cand_norm == norm:
                return EquipmentMatch(
                    raw_text=raw_text,
                    normalized_text=norm,
                    item=item,
                    score=1.0,
                    status="accepted",
                    matched_language=lang,
                )

        # Evita aceptar palabras sueltas de variante como 'PRIME' o 'TENET' sin nombre base.
        if not q_core:
            return EquipmentMatch(
                raw_text=raw_text,
                normalized_text=norm,
                item=None,
                score=0.0,
                status="unrecognized",
            )

        best_item: EquipmentItem | None = None
        best_lang: str | None = None
        best_score = 0.0

        for item, lang, cand_norm in self._search_index:
            if language != "auto" and lang != language:
                continue
            cand_tokens = cand_norm.split()
            cand_core = [tok for tok in cand_tokens if tok not in _IGNORED_NOISE_TOKENS]
            cand_mods = {tok for tok in cand_tokens if tok in _VARIANT_AFFIXES}

            seq_ratio = difflib.SequenceMatcher(None, norm, cand_norm).ratio()
            token_score = 0.0
            strong_hits = 0

            if cand_core:
                qt_scores: list[float] = []
                for qt in q_core:
                    best_t = 0.0
                    for ct in cand_core:
                        if qt == ct:
                            best_t = 1.0
                            break
                        if abs(len(qt) - len(ct)) <= 3:
                            sim = difflib.SequenceMatcher(None, qt, ct).ratio()
                            if sim > best_t:
                                best_t = sim
                    qt_scores.append(best_t)
                strong_hits = sum(1 for sc in qt_scores if sc >= 0.78)
                avg_qt = sum(qt_scores) / len(q_core)
                core_cov = strong_hits / len(cand_core)

                if q_mods:
                    if q_mods == cand_mods:
                        mod_adj = 0.05
                    elif q_mods.issubset(cand_mods):
                        mod_adj = 0.02
                    else:
                        mod_adj = -0.10
                else:
                    mod_adj = -0.04 if cand_mods else 0.02

                if strong_hits == len(q_core):
                    token_score = min(0.95, 0.72 + 0.13 * avg_qt + 0.08 * core_cov + mod_adj)
                elif strong_hits >= 1:
                    token_score = min(0.82, 0.50 + 0.16 * (strong_hits / len(q_core)) + 0.08 * core_cov + mod_adj)

            if strong_hits == 0:
                seq_ratio *= 0.85

            ratio = max(seq_ratio, token_score)
            if ratio > best_score:
                best_score = ratio
                best_item = item
                best_lang = lang

        if best_item is None or best_score < uncertain_threshold:
            return EquipmentMatch(
                raw_text=raw_text,
                normalized_text=norm,
                item=None,
                score=best_score,
                status="unrecognized",
            )
        status = "accepted" if best_score >= accept_threshold else "uncertain"
        return EquipmentMatch(
            raw_text=raw_text,
            normalized_text=norm,
            item=best_item,
            score=best_score,
            status=status,
            matched_language=best_lang,
        )

    def suggest_equipment(
        self,
        query: str,
        language: str = "auto",
        limit: int = 8,
    ) -> list[EquipmentItem]:
        self.ensure_loaded()
        norm = normalize_text(query)
        if not norm:
            return []

        tokens = norm.split()
        scored: dict[str, tuple[float, EquipmentItem]] = {}
        for item, lang, cand_norm in self._search_index:
            if language != "auto" and lang != language:
                continue
            score = 0.0
            if cand_norm.startswith(norm):
                score = 1.0 - 0.001 * len(cand_norm)
            elif all(tok in cand_norm for tok in tokens):
                score = 0.85 - 0.001 * len(cand_norm)
            else:
                ratio = difflib.SequenceMatcher(None, norm, cand_norm).ratio()
                if ratio >= 0.55:
                    score = ratio * 0.75
            if score <= 0.0:
                continue
            prev = scored.get(item.unique_name)
            if prev is None or score > prev[0]:
                scored[item.unique_name] = (score, item)

        ranked = sorted(scored.values(), key=lambda pair: (-pair[0], pair[1].name_en.lower()))
        return [item for _, item in ranked[:limit]]
