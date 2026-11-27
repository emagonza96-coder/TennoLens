"""Registro modular de funciones adicionales (base para Fase 6+)."""

from __future__ import annotations

from typing import Protocol


class Feature(Protocol):
    """Contrato mínimo para módulos de consola o comandos acoplables."""

    name: str
    description: str

    def run(self, args: list[str]) -> None: ...


class FeatureRegistry:
    """Almacena y resuelve funciones registradas por nombre."""

    def __init__(self) -> None:
        self._features: dict[str, Feature] = {}

    def register(self, feature: Feature) -> None:
        key = feature.name.strip().lower()
        if not key:
            raise ValueError("El nombre de la función no puede estar vacío")
        self._features[key] = feature

    def get(self, name: str) -> Feature | None:
        return self._features.get(name.strip().lower())

    def list_names(self) -> list[str]:
        return sorted(self._features)
