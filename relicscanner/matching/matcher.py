"""Normalización y matching difuso bilingüe con umbral doble."""

from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass
from typing import Literal, Protocol

from relicscanner.matching.catalog import NON_TRADABLE_ITEMS, CatalogItem

MatchStatus = Literal["accepted", "uncertain", "unrecognized", "non_tradable"]


class ThresholdsLike(Protocol):
    accept: float
    uncertain: float

_NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]")
_SPACE_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class MatchResult:
    """Resultado de emparejar texto OCR contra el catálogo."""

    raw_text: str
    normalized_text: str
    item: CatalogItem | None
    score: float
    status: MatchStatus
    matched_language: str | None = None

    @property
    def url_name(self) -> str | None:
        return self.item.url_name if self.item and self.item.tradable else None

    @property
    def display_name(self) -> str:
        if self.status == "unrecognized" or self.item is None:
            return "no reconocido"
        if self.matched_language == "es":
            return self.item.name_es
        return self.item.name_en


def normalize_text(text: str) -> str:
    """Convierte a minúsculas, elimina tildes/signos y compacta espacios."""
    decomposed = unicodedata.normalize("NFD", text)
    without_accents = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    cleaned = _NON_ALNUM_RE.sub(" ", without_accents.lower())
    return _SPACE_RE.sub(" ", cleaned).strip()


def _strip_blueprint_affixes(norm: str) -> str:
    tokens = norm.split()
    if tokens[:2] == ["plano", "de"]:
        tokens = tokens[2:]
    elif tokens[:1] == ["plano"]:
        tokens = tokens[1:]
    if tokens[-1:] == ["blueprint"]:
        tokens = tokens[:-1]
    return " ".join(tokens)


def _variants(norm: str) -> list[tuple[str, float]]:
    """Genera variantes con y sin 'Blueprint'/'Plano de' con penalización mínima."""
    out: list[tuple[str, float]] = [(norm, 0.0)]
    stripped = _strip_blueprint_affixes(norm)
    if stripped and stripped != norm:
        out.append((stripped, 0.015))
    return out


class ItemMatcher:
    """Empareja texto OCR en español o inglés contra el catálogo fusionado."""

    def __init__(
        self,
        catalog_items: list[CatalogItem],
        thresholds: ThresholdsLike | None = None,
        non_tradable_items: tuple[CatalogItem, ...] = NON_TRADABLE_ITEMS,
    ) -> None:
        self.accept_threshold = thresholds.accept if thresholds is not None else 0.85
        self.uncertain_threshold = thresholds.uncertain if thresholds is not None else 0.60
        all_items = list(non_tradable_items) + list(catalog_items)
        self._index: list[tuple[CatalogItem, str, list[tuple[str, float]]]] = []
        for item in all_items:
            if item.name_en:
                self._index.append((item, "en", _variants(normalize_text(item.name_en))))
            if item.name_es:
                self._index.append((item, "es", _variants(normalize_text(item.name_es))))

    def match(self, raw_text: str, language: str = "auto") -> MatchResult:
        norm = normalize_text(raw_text)
        if not norm:
            return MatchResult(
                raw_text=raw_text,
                normalized_text="",
                item=None,
                score=0.0,
                status="unrecognized",
                matched_language=None,
            )

        query_variants = _variants(norm)
        best_item: CatalogItem | None = None
        best_lang: str | None = None
        best_score = 0.0

        cutoff = self.uncertain_threshold
        for item, lang, item_variants in self._index:
            if language != "auto" and lang != language:
                continue
            min_accept = max(best_score, cutoff)
            for q_text, q_penalty in query_variants:
                lq = len(q_text)
                if not lq:
                    continue
                for i_text, i_penalty in item_variants:
                    li = len(i_text)
                    if not li:
                        continue
                    penalty = max(q_penalty, i_penalty)
                    if q_text == i_text:
                        score = max(0.0, 1.0 - penalty)
                    else:
                        upper = (2.0 * min(lq, li)) / (lq + li) - penalty
                        if upper < min_accept:
                            continue
                        ratio = difflib.SequenceMatcher(None, q_text, i_text).ratio()
                        score = max(0.0, ratio - penalty)
                    if score > best_score:
                        best_score = score
                        best_item = item
                        best_lang = lang
                        min_accept = max(best_score, cutoff)

        if best_score < self.uncertain_threshold or best_item is None:
            return MatchResult(
                raw_text=raw_text,
                normalized_text=norm,
                item=None,
                score=round(best_score, 4),
                status="unrecognized",
                matched_language=None,
            )

        if not best_item.tradable:
            status: MatchStatus = "non_tradable"
        elif best_score >= self.accept_threshold:
            status = "accepted"
        else:
            status = "uncertain"

        return MatchResult(
            raw_text=raw_text,
            normalized_text=norm,
            item=best_item,
            score=round(best_score, 4),
            status=status,
            matched_language=best_lang,
        )

    def suggest(
        self,
        raw_text: str,
        language: str = "auto",
        limit: int = 5,
    ) -> list[MatchResult]:
        """Devuelve hasta 'limit' sugerencias por prefijo de palabra o similitud difusa."""
        norm = normalize_text(raw_text)
        if not norm or limit <= 0:
            return []

        q_tokens = norm.split()
        query_variants = _variants(norm)
        best_by_slug: dict[str, tuple[float, CatalogItem, str]] = {}

        for item, lang, item_variants in self._index:
            if language != "auto" and lang != language:
                continue

            item_score = 0.0
            for i_text, i_penalty in item_variants:
                if not i_text:
                    continue
                i_tokens = i_text.split()
                if q_tokens and all(any(it.startswith(qt) for it in i_tokens) for qt in q_tokens):
                    # Coincidencia por prefijos de todas las palabras (ej. 'lav chas')
                    coverage = sum(len(qt) for qt in q_tokens) / max(len(i_text), 1)
                    cand_score = min(0.99, 0.80 + 0.19 * coverage - i_penalty)
                    if cand_score > item_score:
                        item_score = cand_score

                for q_text, q_penalty in query_variants:
                    lq, li = len(q_text), len(i_text)
                    if not lq:
                        continue
                    penalty = max(q_penalty, i_penalty)
                    if (2.0 * min(lq, li)) / (lq + li) - penalty < max(item_score, 0.45):
                        continue
                    ratio = difflib.SequenceMatcher(None, q_text, i_text).ratio()
                    cand_score = max(0.0, ratio - penalty)
                    if cand_score > item_score:
                        item_score = cand_score

            if item_score >= 0.45:
                prev = best_by_slug.get(item.url_name)
                if prev is None or item_score > prev[0]:
                    best_by_slug[item.url_name] = (item_score, item, lang)

        candidates = list(best_by_slug.values())
        if any(score >= 0.75 for score, _, _ in candidates):
            candidates = [cand for cand in candidates if cand[0] >= 0.65]
        ranked = sorted(candidates, key=lambda x: (-x[0], x[1].name_en))[:limit]
        results: list[MatchResult] = []
        for score, item, lang in ranked:
            if not item.tradable:
                status: MatchStatus = "non_tradable"
            elif score >= self.accept_threshold:
                status = "accepted"
            else:
                status = "uncertain"
            results.append(
                MatchResult(
                    raw_text=raw_text,
                    normalized_text=norm,
                    item=item,
                    score=round(score, 4),
                    status=status,
                    matched_language=lang,
                )
            )
        return results
