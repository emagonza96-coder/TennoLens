"""Descarga, fusión bilingüe y caché local del catálogo de warframe.market."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import requests

API_V2_ITEMS_URL = "https://api.warframe.market/v2/items"
DEFAULT_CATALOG_TTL_S = 86400
USER_AGENT = "RelicScanner/0.1 (+passive-external)"


@dataclass(frozen=True)
class CatalogItem:
    """Ítem del catálogo con nombres en inglés y español."""

    url_name: str
    name_en: str
    name_es: str
    tradable: bool = True


# Recompensas de reliquia que no se pueden comerciar en warframe.market.
NON_TRADABLE_ITEMS: tuple[CatalogItem, ...] = (
    CatalogItem(
        url_name="__non_tradable_forma__",
        name_en="Forma Blueprint",
        name_es="Plano de Forma",
        tradable=False,
    ),
    CatalogItem(
        url_name="__non_tradable_weapon_exilus_bp__",
        name_en="Exilus Weapon Adapter Blueprint",
        name_es="Plano De Adaptador Exilus De Arma",
        tradable=False,
    ),
    CatalogItem(
        url_name="__non_tradable_riven_sliver__",
        name_en="Riven Sliver",
        name_es="Fragmento De Agrietado",
        tradable=False,
    ),
)

REQUIEM_REWARD_SLUGS: frozenset[str] = frozenset(
    {
        "fass",
        "jahu",
        "khra",
        "lohk",
        "netra",
        "ris",
        "vome",
        "xata",
        "oull",
        "ayatan_amber_star",
    }
)


def is_relic_reward_item(item: CatalogItem) -> bool:
    """Devuelve True solo para recompensas reales de reliquias (partes/planos Prime y drops Réquiem)."""
    slug = item.url_name.strip().lower()
    if not item.tradable:
        return True
    if "_prime_" in slug and not slug.endswith("_set"):
        return True
    return slug in REQUIEM_REWARD_SLUGS


def fetch_v2_items(
    language: str,
    platform: str = "pc",
    timeout_s: float = 15.0,
) -> list[dict[str, Any]]:
    """Descarga la lista completa de ítems de la API v2 para un idioma dado."""
    headers = {
        "Language": language,
        "Platform": platform,
        "User-Agent": USER_AGENT,
    }
    response = requests.get(API_V2_ITEMS_URL, headers=headers, timeout=timeout_s)
    response.raise_for_status()
    payload = response.json()
    items = payload.get("data")
    if not isinstance(items, list):
        raise ValueError("Respuesta inesperada de warframe.market v2/items: falta 'data'")
    return items


def merge_catalogs(
    en_items: list[dict[str, Any]],
    es_items: list[dict[str, Any]],
) -> list[CatalogItem]:
    """Fusiona los catálogos en inglés y español usando slug (url_name) como clave."""
    merged: dict[str, dict[str, str]] = {}

    for raw in en_items:
        slug = str(raw.get("slug", "")).strip()
        if not slug:
            continue
        i18n = raw.get("i18n") or {}
        name_en = str((i18n.get("en") or {}).get("name", "")).strip()
        name_es = str((i18n.get("es") or {}).get("name", "")).strip()
        merged[slug] = {"en": name_en, "es": name_es}

    for raw in es_items:
        slug = str(raw.get("slug", "")).strip()
        if not slug:
            continue
        i18n = raw.get("i18n") or {}
        entry = merged.setdefault(slug, {"en": "", "es": ""})
        if not entry["en"]:
            entry["en"] = str((i18n.get("en") or {}).get("name", "")).strip()
        name_es = str((i18n.get("es") or {}).get("name", "")).strip()
        if name_es:
            entry["es"] = name_es

    result: list[CatalogItem] = []
    for slug in sorted(merged):
        names = merged[slug]
        name_en = names["en"] or names["es"]
        name_es = names["es"] or names["en"]
        if name_en or name_es:
            result.append(CatalogItem(url_name=slug, name_en=name_en, name_es=name_es, tradable=True))
    return result


class ItemCatalog:
    """Gestiona la descarga, persistencia en JSON y recarga con TTL del catálogo."""

    def __init__(
        self,
        cache_dir: Path = Path("cache"),
        ttl_s: int = DEFAULT_CATALOG_TTL_S,
        platform: str = "pc",
        fetcher: Callable[[str, str], list[dict[str, Any]]] | None = None,
    ) -> None:
        self.cache_path = Path(cache_dir) / "catalog.json"
        self.ttl_s = ttl_s
        self.platform = platform
        self._fetcher = fetcher or (lambda lang, plat: fetch_v2_items(lang, platform=plat))
        self.items: list[CatalogItem] = []

    def _read_cache(self) -> tuple[float, list[CatalogItem]] | None:
        if not self.cache_path.is_file():
            return None
        try:
            raw = json.loads(self.cache_path.read_text(encoding="utf-8"))
            fetched_at = float(raw["fetched_at"])
            items = [CatalogItem(**item) for item in raw["items"]]
            return fetched_at, items
        except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
            return None

    def _write_cache(self, items: list[CatalogItem]) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "fetched_at": time.time(),
            "platform": self.platform,
            "items": [asdict(item) for item in items],
        }
        self.cache_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def load(self, force_refresh: bool = False) -> list[CatalogItem]:
        """Carga el catálogo desde caché vigente o lo actualiza desde warframe.market."""
        cached = self._read_cache()
        if cached is not None and not force_refresh:
            fetched_at, items = cached
            if (time.time() - fetched_at) < self.ttl_s and items:
                self.items = items
                return self.items

        try:
            en_items = self._fetcher("en", self.platform)
            es_items = self._fetcher("es", self.platform)
            items = merge_catalogs(en_items, es_items)
            if not items:
                raise ValueError("El catálogo descargado está vacío")
            self._write_cache(items)
            self.items = items
            return self.items
        except Exception:
            if cached is not None and cached[1]:
                # Respaldo offline si la API falla y existe caché previa.
                self.items = cached[1]
                return self.items
            raise
