"""Módulo núcleo: configuración y registro de funciones."""

from relicscanner.core.config import (
    AppConfig,
    AutoDetectConfig,
    MarketConfig,
    OverlayConfig,
    RegionConfig,
    ThresholdsConfig,
    load_config,
)
from relicscanner.core.features import Feature, FeatureRegistry

__all__ = [
    "AppConfig",
    "AutoDetectConfig",
    "Feature",
    "FeatureRegistry",
    "MarketConfig",
    "OverlayConfig",
    "RegionConfig",
    "ThresholdsConfig",
    "load_config",
]
