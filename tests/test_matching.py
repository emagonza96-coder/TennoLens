"""Pruebas unitarias para normalizador, catálogo bilingüe y matcher."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from relicscanner.core.config import ThresholdsConfig
from relicscanner.matching.catalog import CatalogItem, ItemCatalog, merge_catalogs
from relicscanner.matching.matcher import ItemMatcher, normalize_text


def _sample_catalog() -> list[CatalogItem]:
    return [
        CatalogItem("mirage_prime_chassis_blueprint", "Mirage Prime Chassis Blueprint", "Plano de Chasis de Mirage Prime"),
        CatalogItem("mirage_prime_systems_blueprint", "Mirage Prime Systems Blueprint", "Plano de Sistemas de Mirage Prime"),
        CatalogItem("lavos_prime_chassis_blueprint", "Lavos Prime Chassis Blueprint", "Plano de Chasis De Lavos Prime"),
        CatalogItem("baruuk_prime_chassis_blueprint", "Baruuk Prime Chassis Blueprint", "Plano de Chasis De Baruuk Prime"),
        CatalogItem("hydroid_prime_blueprint", "Hydroid Prime Blueprint", "Plano de Hydroid Prime"),
        CatalogItem("epitaph_prime_receiver", "Epitaph Prime Receiver", "Receptor De Epitaph Prime"),
    ]


def test_normalize_text_removes_accents_and_punctuation() -> None:
    assert normalize_text("  Plano de Chásis: Mirage-Prime! \n") == "plano de chasis mirage prime"


def test_matcher_english_mirage_and_ocr_variants() -> None:
    matcher = ItemMatcher(_sample_catalog(), ThresholdsConfig(accept=0.85, uncertain=0.60))

    exact = matcher.match("Mirage Prime Chassis Blueprint", language="en")
    assert exact.status == "accepted"
    assert exact.url_name == "mirage_prime_chassis_blueprint"
    assert exact.score == pytest.approx(1.0)

    without_bp = matcher.match("Mirage Prime Chassis", language="auto")
    assert without_bp.status == "accepted"
    assert without_bp.url_name == "mirage_prime_chassis_blueprint"

    ocr_typo = matcher.match("Mirage Prme Chasis Blueprnt", language="auto")
    assert ocr_typo.status == "accepted"
    assert ocr_typo.url_name == "mirage_prime_chassis_blueprint"


def test_matcher_spanish_with_ocr_error() -> None:
    matcher = ItemMatcher(_sample_catalog())
    res = matcher.match("Plano De Chasis De Cavos Prime", language="auto")
    assert res.status == "accepted"
    assert res.url_name == "lavos_prime_chassis_blueprint"
    assert res.matched_language == "es"


def test_matcher_double_threshold_and_non_tradable() -> None:
    matcher = ItemMatcher(_sample_catalog(), ThresholdsConfig(accept=0.85, uncertain=0.60))

    forma_en = matcher.match("Forma Blueprint", language="auto")
    assert forma_en.status == "non_tradable"
    assert forma_en.url_name is None

    forma_es = matcher.match("Plano De Forma", language="auto")
    assert forma_es.status == "non_tradable"
    assert forma_es.url_name is None

    uncertain = matcher.match("Epitap Prim Recv", language="en")
    assert uncertain.status == "uncertain"
    assert uncertain.url_name == "epitaph_prime_receiver"

    garbage = matcher.match("xyz ??? 12345", language="auto")
    assert garbage.status == "unrecognized"
    assert garbage.url_name is None


def test_matcher_suggest_handles_prefixes_and_typos() -> None:
    matcher = ItemMatcher(_sample_catalog(), ThresholdsConfig(accept=0.85, uncertain=0.60))

    # Prefijos parciales y palabras abreviadas
    prefix_hits = matcher.suggest("lav chas", language="auto", limit=3)
    assert prefix_hits[0].url_name == "lavos_prime_chassis_blueprint"

    # Error de escritura en inglés
    typo_hits = matcher.suggest("hydriod prme", language="auto", limit=3)
    assert typo_hits[0].url_name == "hydroid_prime_blueprint"


def test_merge_and_cache_catalog(tmp_path: Path) -> None:
    calls: list[str] = []

    def fake_fetcher(lang: str, plat: str) -> list[dict]:
        calls.append(f"{lang}:{plat}")
        if lang == "en":
            return [{"slug": "hydroid_prime_blueprint", "i18n": {"en": {"name": "Hydroid Prime Blueprint"}}}]
        return [{"slug": "hydroid_prime_blueprint", "i18n": {"es": {"name": "Plano de Hydroid Prime"}}}]

    merged = merge_catalogs(fake_fetcher("en", "pc"), fake_fetcher("es", "pc"))
    assert merged == [
        CatalogItem("hydroid_prime_blueprint", "Hydroid Prime Blueprint", "Plano de Hydroid Prime")
    ]

    calls.clear()
    catalog = ItemCatalog(cache_dir=tmp_path, ttl_s=3600, fetcher=fake_fetcher)
    first = catalog.load()
    second = catalog.load()
    assert len(first) == 1
    assert first == second
    assert calls == ["en:pc", "es:pc"]

    # Simular caída de red tras expirar TTL: debe respaldarse con caché en disco
    def failing_fetcher(lang: str, plat: str) -> list[dict]:
        raise ConnectionError("sin red")

    expired_catalog = ItemCatalog(cache_dir=tmp_path, ttl_s=1, fetcher=failing_fetcher)
    # Forzar mtime lógico modificando el JSON cacheado para expirar TTL
    cache_text = (tmp_path / "catalog.json").read_text(encoding="utf-8")
    (tmp_path / "catalog.json").write_text(
        cache_text.replace('"fetched_at": ', '"fetched_at": 0.0, "_orig": '),
        encoding="utf-8",
    )
    assert expired_catalog.load() == first
    assert time.time() > 0
