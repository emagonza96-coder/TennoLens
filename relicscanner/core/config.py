"""Carga y validación de config.json para RelicScanner."""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class RegionConfig:
    """Fracciones normalizadas [0.0, 1.0] de la región de captura sobre el monitor."""

    left: float = 0.245
    top: float = 0.370
    right: float = 0.755
    bottom: float = 0.431

    def __post_init__(self) -> None:
        if not (0.0 <= self.left < self.right <= 1.0):
            raise ValueError(f"Región horizontal inválida: left={self.left}, right={self.right}")
        if not (0.0 <= self.top < self.bottom <= 1.0):
            raise ValueError(f"Región vertical inválida: top={self.top}, bottom={self.bottom}")


@dataclass(frozen=True)
class ThresholdsConfig:
    """Umbrales de confianza para aceptar o marcar con '?' una coincidencia."""

    accept: float = 0.85
    uncertain: float = 0.60

    def __post_init__(self) -> None:
        if not (0.0 <= self.uncertain <= self.accept <= 1.0):
            raise ValueError(
                f"Umbrales inválidos: uncertain={self.uncertain}, accept={self.accept}"
            )


@dataclass(frozen=True)
class MarketConfig:
    platform: str = "pc"
    cache_ttl_s: int = 180
    stats_ttl_s: int = 1800
    crossplay: bool = True
    price_mode: str = "realistic"

    def __post_init__(self) -> None:
        if not self.platform.strip():
            raise ValueError("market.platform no puede estar vacío")
        if self.cache_ttl_s <= 0:
            raise ValueError(f"market.cache_ttl_s debe ser > 0, recibido {self.cache_ttl_s}")
        if self.stats_ttl_s <= 0:
            raise ValueError(f"market.stats_ttl_s debe ser > 0, recibido {self.stats_ttl_s}")
        if self.price_mode not in {"realistic", "min"}:
            raise ValueError(f"market.price_mode inválido: {self.price_mode!r}")


@dataclass(frozen=True)
class OverlayConfig:
    corner: str = "top-right"
    seconds: int = 8

    def __post_init__(self) -> None:
        valid_corners = {"top-left", "top-right", "bottom-left", "bottom-right"}
        if self.corner not in valid_corners:
            raise ValueError(f"overlay.corner inválido: {self.corner!r}")
        if self.seconds <= 0:
            raise ValueError(f"overlay.seconds debe ser > 0, recibido {self.seconds}")


@dataclass(frozen=True)
class AutoDetectConfig:
    enabled: bool = True
    poll_hz: float = 4.0
    cooldown_s: float = 15.0
    consecutive_hits: int = 2
    settle_delay_s: float = 0.20

    def __post_init__(self) -> None:
        if self.poll_hz <= 0:
            raise ValueError(f"auto_detect.poll_hz debe ser > 0, recibido {self.poll_hz}")
        if self.cooldown_s < 0:
            raise ValueError(f"auto_detect.cooldown_s debe ser >= 0, recibido {self.cooldown_s}")
        if self.consecutive_hits < 1:
            raise ValueError(f"auto_detect.consecutive_hits debe ser >= 1, recibido {self.consecutive_hits}")
        if self.settle_delay_s < 0:
            raise ValueError(f"auto_detect.settle_delay_s debe ser >= 0, recibido {self.settle_delay_s}")


@dataclass(frozen=True)
class AppConfig:
    """Configuración completa de RelicScanner."""

    hotkey: str = "F10"
    search_hotkey: str = "F9"
    monitor: int = 1
    players: int | str = "auto"
    language: str = "auto"
    region: RegionConfig = field(default_factory=RegionConfig)
    solo_region: RegionConfig = field(
        default_factory=lambda: RegionConfig(left=0.479, top=0.685, right=0.948, bottom=0.733)
    )
    ocr_engine: str = "auto"
    thresholds: ThresholdsConfig = field(default_factory=ThresholdsConfig)
    market: MarketConfig = field(default_factory=MarketConfig)
    overlay: OverlayConfig = field(default_factory=OverlayConfig)
    auto_detect: AutoDetectConfig = field(default_factory=AutoDetectConfig)
    captures_dir: Path = Path("captures")
    cache_dir: Path = Path("cache")
    max_captures: int = 20

    def __post_init__(self) -> None:
        if not self.hotkey.strip():
            raise ValueError("hotkey no puede estar vacío")
        if self.search_hotkey.strip() and self.search_hotkey.strip().lower() == self.hotkey.strip().lower():
            raise ValueError("search_hotkey debe ser distinto de hotkey")
        if self.monitor < 1:
            raise ValueError(f"monitor debe ser >= 1 (índice de mss), recibido {self.monitor}")
        if self.players != "auto" and not (isinstance(self.players, int) and 1 <= self.players <= 4):
            raise ValueError(f"players debe ser 'auto' o 1..4, recibido {self.players!r}")
        if self.language not in {"auto", "es", "en"}:
            raise ValueError(f"language inválido: {self.language!r}")
        if self.max_captures < 0:
            raise ValueError(f"max_captures debe ser >= 0, recibido {self.max_captures}")


def _build_section(cls: type[Any], raw: Any) -> Any:
    if raw is None:
        return cls()
    if not isinstance(raw, dict):
        raise ValueError(f"Se esperaba un objeto JSON para {cls.__name__}, recibido {type(raw).__name__}")
    allowed = {f for f in cls.__dataclass_fields__}
    filtered = {k: v for k, v in raw.items() if k in allowed}
    return cls(**filtered)


def _parse_players(raw: Any) -> int | str:
    if raw is None or (isinstance(raw, str) and raw.strip().lower() == "auto"):
        return "auto"
    if isinstance(raw, bool):
        raise ValueError(f"players inválido: {raw!r}")
    return int(raw)


def resolve_config_path(path: str | Path = "config.json") -> Path:
    """Resuelve config.json buscando junto al .exe o en _MEIPASS al correr empaquetado."""
    candidate = Path(path)
    if candidate.is_file() or candidate.is_absolute() or not getattr(sys, "frozen", False):
        return candidate

    exe_candidate = Path(sys.executable).resolve().parent / candidate
    if exe_candidate.is_file():
        return exe_candidate

    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled = Path(meipass) / candidate
        if bundled.is_file():
            return bundled

    return exe_candidate


def _resolve_runtime_dir(raw: str | Path) -> Path:
    path = Path(raw)
    if not path.is_absolute() and getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / path
    return path


def load_config(path: str | Path = "config.json") -> AppConfig:
    """Carga y valida la configuración desde un archivo JSON."""
    config_path = resolve_config_path(path)
    if not config_path.is_file():
        raise FileNotFoundError(f"No se encontró el archivo de configuración: {config_path}")

    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON inválido en {config_path}: {exc}") from exc

    if not isinstance(data, dict):
        raise ValueError(f"La raíz de {config_path} debe ser un objeto JSON")

    hotkey_val = str(data.get("hotkey", AppConfig.hotkey))
    if "search_hotkey" in data:
        search_hotkey_val = str(data["search_hotkey"]).strip()
    else:
        search_hotkey_val = "F8" if hotkey_val.strip().lower() == "f9" else AppConfig.search_hotkey

    return AppConfig(
        hotkey=hotkey_val,
        search_hotkey=search_hotkey_val,
        monitor=int(data.get("monitor", AppConfig.monitor)),
        players=_parse_players(data.get("players", AppConfig.players)),
        language=str(data.get("language", AppConfig.language)),
        region=_build_section(RegionConfig, data.get("region")),
        solo_region=(
            _build_section(RegionConfig, data.get("solo_region"))
            if "solo_region" in data
            else RegionConfig(left=0.479, top=0.685, right=0.948, bottom=0.733)
        ),
        ocr_engine=str(data.get("ocr_engine", AppConfig.ocr_engine)),
        thresholds=_build_section(ThresholdsConfig, data.get("thresholds")),
        market=_build_section(MarketConfig, data.get("market")),
        overlay=_build_section(OverlayConfig, data.get("overlay")),
        auto_detect=_build_section(AutoDetectConfig, data.get("auto_detect")),
        captures_dir=_resolve_runtime_dir(data.get("captures_dir", "captures")),
        cache_dir=_resolve_runtime_dir(data.get("cache_dir", "cache")),
        max_captures=int(data.get("max_captures", AppConfig.max_captures)),
    )
