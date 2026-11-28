"""Cliente HTTP y caché en disco para builds públicas de Arsenyx (api.arsenyx.com)."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests

from relicscanner.builds.catalog import BuildsCatalog

ARSENYX_API_BASE = "https://api.arsenyx.com"
ARSENYX_WEB_BASE = "https://www.arsenyx.com/builds"
DEFAULT_BUILDS_CACHE_TTL_S = 1800
DEFAULT_DETAIL_CACHE_TTL_S = 86400
USER_AGENT = "RelicScanner/0.1 (+passive-external)"


@dataclass(frozen=True)
class CapacityFit:
    """Evaluación orientativa frente a la capacidad actual sin depender de polaridades."""

    status: str  # "ok" | "mid" | "warn" | "neutral"
    label: str
    rank_weight: int


@dataclass(frozen=True)
class BuildSummary:
    """Resumen de build devuelto por GET /builds con créditos de autor."""

    slug: str
    name: str
    item_unique_name: str
    item_name: str
    item_category: str
    author: str
    author_is_org: bool
    like_count: int
    view_count: int
    bookmark_count: int
    forma_count: int
    has_guide: bool
    has_shards: bool
    updated_at: str

    @property
    def web_url(self) -> str:
        return f"{ARSENYX_WEB_BASE}/{self.slug}"


@dataclass(frozen=True)
class ModSlotEntry:
    """Mod equipado en una ranura concreta dentro de la rejilla de build."""

    slot_key: str
    unique_name: str
    name_en: str
    name_es: str
    rank: int
    fusion_limit: int
    base_drain: int
    polarity: str
    rarity: str
    is_exilus: bool

    @property
    def drain_at_rank(self) -> int:
        return max(0, self.base_drain + self.rank)

    def display_name(self, language: str = "es") -> str:
        return self.name_es if language == "es" and self.name_es else self.name_en


@dataclass(frozen=True)
class ArcaneEntry:
    """Arcano incluido en una build."""

    unique_name: str
    name_en: str
    name_es: str
    rank: int
    rarity: str
    slot_type: str

    def display_name(self, language: str = "es") -> str:
        return self.name_es if language == "es" and self.name_es else self.name_en


@dataclass(frozen=True)
class BuildVariant:
    """Configuración o variante de slots/arcanos dentro de una misma build."""

    variant_id: str
    label: str
    slots: dict[str, ModSlotEntry]
    arcanes: list[ArcaneEntry]

    @property
    def raw_drain_sum(self) -> int:
        """Suma orientativa de drenajes sin polaridades (aura/stance restan su bonificación base)."""
        total = 0
        for key, mod in self.slots.items():
            if key.startswith("aura") or key.startswith("stance"):
                total -= mod.drain_at_rank
            else:
                total += mod.drain_at_rank
        return total


@dataclass(frozen=True)
class BuildDetail:
    """Detalle completo de build de Arsenyx listo para mini rejilla y lista."""

    summary: BuildSummary
    description: str | None
    has_reactor: bool
    lich_bonus_element: str | None
    incarnon_enabled: bool
    incarnon_perks: list[str]
    variants: list[BuildVariant]


def assess_capacity_fit(forma_count: int, user_capacity: int | None) -> CapacityFit:
    """Evalúa cómo encaja la build respecto a la capacidad máxima observada en Mejoras."""
    if user_capacity is None or user_capacity <= 0:
        lbl = "0 Formas" if forma_count == 0 else f"{forma_count} Formas"
        return CapacityFit(status="neutral", label=lbl, rank_weight=1)

    if user_capacity <= 30:
        if forma_count == 0:
            return CapacityFit(status="ok", label=f"✓ Base (0F · {user_capacity})", rank_weight=0)
        return CapacityFit(status="warn", label=f"Pide React./{forma_count}F", rank_weight=2)

    if user_capacity >= 74:
        return CapacityFit(status="ok", label=f"✓ Entra en {user_capacity} ({forma_count}F)", rank_weight=0)

    if forma_count == 0:
        return CapacityFit(status="ok", label=f"✓ Entra en {user_capacity} (0F)", rank_weight=0)
    if forma_count <= 2:
        return CapacityFit(status="mid", label=f"~Ajustable ({forma_count}F)", rank_weight=1)
    return CapacityFit(status="warn", label=f"Pide ~{forma_count} Formas", rank_weight=2)


def resolve_author_credit(raw: dict[str, Any]) -> tuple[str, bool]:
    """Resuelve los créditos exactamente igual que la UI de Arsenyx."""
    hide_author = bool(raw.get("hideAuthor", False))
    org = raw.get("organization")
    if hide_author and isinstance(org, dict):
        org_name = str(org.get("name") or org.get("slug") or "").strip()
        if org_name:
            return org_name, True

    user = raw.get("user")
    if isinstance(user, dict):
        for field in ("displayUsername", "name", "username"):
            val = str(user.get(field) or "").strip()
            if val:
                return val, False
    if isinstance(org, dict):
        org_name = str(org.get("name") or org.get("slug") or "").strip()
        if org_name:
            return org_name, True
    return "Anónimo", False


def _parse_summary(raw: dict[str, Any]) -> BuildSummary:
    item = raw.get("item") or {}
    author, is_org = resolve_author_credit(raw)
    return BuildSummary(
        slug=str(raw.get("slug", "")).strip(),
        name=str(raw.get("name", "")).strip() or "Build sin título",
        item_unique_name=str(item.get("uniqueName", "")).strip(),
        item_name=str(item.get("name", "")).strip(),
        item_category=str(item.get("category", "")).strip().lower(),
        author=author,
        author_is_org=is_org,
        like_count=int(raw.get("likeCount", 0) or 0),
        view_count=int(raw.get("viewCount", 0) or 0),
        bookmark_count=int(raw.get("bookmarkCount", 0) or 0),
        forma_count=int(raw.get("formaCount", 0) or 0),
        has_guide=bool(raw.get("hasGuide", False)),
        has_shards=bool(raw.get("hasShards", False)),
        updated_at=str(raw.get("updatedAt", "")).strip(),
    )


def _parse_slots(
    raw_slots: dict[str, Any],
    catalog: BuildsCatalog | None,
) -> dict[str, ModSlotEntry]:
    parsed: dict[str, ModSlotEntry] = {}
    for slot_key, slot_val in (raw_slots or {}).items():
        if not isinstance(slot_val, dict):
            continue
        mod = slot_val.get("mod")
        if not isinstance(mod, dict):
            continue
        uniq = str(mod.get("uniqueName", "")).strip()
        name_en = str(mod.get("name", "")).strip()
        if not name_en:
            continue
        name_es = catalog.translate_mod(uniq, name_en, language="es") if catalog is not None else name_en
        parsed[str(slot_key)] = ModSlotEntry(
            slot_key=str(slot_key),
            unique_name=uniq,
            name_en=name_en,
            name_es=name_es,
            rank=int(slot_val.get("rank", mod.get("fusionLimit", 0)) or 0),
            fusion_limit=int(mod.get("fusionLimit", 0) or 0),
            base_drain=int(mod.get("baseDrain", 0) or 0),
            polarity=str(mod.get("polarity", "")).strip().lower(),
            rarity=str(mod.get("rarity", "")).strip(),
            is_exilus=bool(mod.get("isExilus", False)),
        )
    return parsed


def _parse_arcanes(
    raw_arcanes: list[Any],
    catalog: BuildsCatalog | None,
) -> list[ArcaneEntry]:
    out: list[ArcaneEntry] = []
    for entry in raw_arcanes or []:
        if not isinstance(entry, dict):
            continue
        arc = entry.get("arcane")
        if not isinstance(arc, dict):
            continue
        uniq = str(arc.get("uniqueName", "")).strip()
        name_en = str(arc.get("name", "")).strip()
        if not name_en:
            continue
        name_es = catalog.translate_arcane(uniq, name_en, language="es") if catalog is not None else name_en
        out.append(
            ArcaneEntry(
                unique_name=uniq,
                name_en=name_en,
                name_es=name_es,
                rank=int(entry.get("rank", 5) or 0),
                rarity=str(arc.get("rarity", "")).strip(),
                slot_type=str(arc.get("slotType", "")).strip(),
            )
        )
    return out


def parse_build_detail(raw: dict[str, Any], catalog: BuildsCatalog | None = None) -> BuildDetail:
    """Convierte el JSON de GET /builds/<slug> en BuildDetail con nombres bilingües."""
    summary = _parse_summary(raw)
    bd = raw.get("buildData") or {}

    variants: list[BuildVariant] = []
    raw_variants = bd.get("variants")
    if isinstance(raw_variants, list) and raw_variants:
        for idx, var in enumerate(raw_variants):
            if not isinstance(var, dict):
                continue
            slots = _parse_slots(var.get("slots") or {}, catalog)
            arcanes = _parse_arcanes(var.get("arcanes") or [], catalog)
            variants.append(
                BuildVariant(
                    variant_id=str(var.get("id") or f"v{idx}"),
                    label=str(var.get("label") or f"Config {idx + 1}").strip(),
                    slots=slots,
                    arcanes=arcanes,
                )
            )

    if not variants:
        slots = _parse_slots(bd.get("slots") or {}, catalog)
        arcanes = _parse_arcanes(bd.get("arcanes") or [], catalog)
        variants.append(BuildVariant(variant_id="default", label="Principal", slots=slots, arcanes=arcanes))

    perks = [str(p).strip() for p in (bd.get("incarnonPerks") or []) if p]
    lich_el = bd.get("lichBonusElement")
    lich_str = str(lich_el).strip() if lich_el else None

    return BuildDetail(
        summary=summary,
        description=str(raw.get("description")).strip() if raw.get("description") else None,
        has_reactor=bool(bd.get("hasReactor", False)),
        lich_bonus_element=lich_str,
        incarnon_enabled=bool(bd.get("incarnonEnabled", False)),
        incarnon_perks=perks,
        variants=variants,
    )


def _atomic_write_json(path: Path, payload: Any) -> None:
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


class ArsenyxClient:
    """Consulta builds públicas de Arsenyx por uniqueName y slug con caché local."""

    def __init__(
        self,
        cache_dir: Path = Path("cache"),
        catalog: BuildsCatalog | None = None,
        list_ttl_s: int = DEFAULT_BUILDS_CACHE_TTL_S,
        detail_ttl_s: int = DEFAULT_DETAIL_CACHE_TTL_S,
        base_url: str = ARSENYX_API_BASE,
        session: requests.Session | None = None,
    ) -> None:
        self.cache_dir = cache_dir / "builds"
        self.catalog = catalog
        self.list_ttl_s = list_ttl_s
        self.detail_ttl_s = max(detail_ttl_s, list_ttl_s)
        self.base_url = base_url.rstrip("/")
        self._session = session or requests.Session()
        self._session.headers.setdefault("User-Agent", USER_AGENT)

    def _read_cache(self, path: Path, ttl_s: int) -> Any | None:
        if not path.is_file():
            return None
        try:
            wrapper = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if (time.time() - float(wrapper.get("fetched_at", 0.0) or 0.0)) >= ttl_s:
            return None
        return wrapper.get("data")

    def _read_stale_cache(self, path: Path) -> Any | None:
        if not path.is_file():
            return None
        try:
            wrapper = json.loads(path.read_text(encoding="utf-8"))
            return wrapper.get("data")
        except (OSError, json.JSONDecodeError):
            return None

    def _get_json(self, path_url: str, cache_file: Path, ttl_s: int, timeout_s: float = 12.0) -> Any:
        cached = self._read_cache(cache_file, ttl_s)
        if cached is not None:
            return cached
        try:
            resp = self._session.get(f"{self.base_url}{path_url}", timeout=timeout_s)
            resp.raise_for_status()
            data = resp.json()
            _atomic_write_json(cache_file, {"fetched_at": time.time(), "data": data})
            return data
        except Exception:
            stale = self._read_stale_cache(cache_file)
            if stale is not None:
                return stale
            raise

    def list_builds(
        self,
        unique_name: str,
        limit: int = 24,
        sort: str = "top",
    ) -> list[BuildSummary]:
        """Lista el top de builds para un equipo por uniqueName canónico."""
        key_hash = hashlib.sha1(f"{unique_name}|{sort}|{limit}".encode("utf-8")).hexdigest()[:16]
        cache_file = self.cache_dir / f"list_{key_hash}.json"
        url = f"/builds?item={quote(unique_name, safe='')}&sort={quote(sort, safe='')}&limit={int(limit)}"
        payload = self._get_json(url, cache_file, self.list_ttl_s)
        raw_builds = payload.get("builds") if isinstance(payload, dict) else None
        if not isinstance(raw_builds, list):
            return []
        summaries = [_parse_summary(row) for row in raw_builds if isinstance(row, dict)]
        # Respeta el orden Top (likes, vistas y menor forma en empate).
        summaries.sort(key=lambda b: (-b.like_count, -b.view_count, b.forma_count))
        return summaries

    def get_build(self, slug: str) -> BuildDetail:
        """Descarga o lee de caché el detalle completo de una build por su slug."""
        clean_slug = slug.strip()
        if not clean_slug:
            raise ValueError("El slug de la build no puede estar vacío")
        cache_file = self.cache_dir / f"detail_{clean_slug}.json"
        payload = self._get_json(f"/builds/{quote(clean_slug, safe='')}", cache_file, self.detail_ttl_s)
        if not isinstance(payload, dict):
            raise ValueError(f"Respuesta inesperada de Arsenyx para {clean_slug!r}")
        return parse_build_detail(payload, catalog=self.catalog)
