"""Carga y validación de config.json para RelicScanner."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from relicscanner.ocr.preprocess import WARFRAME_UI_THEMES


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
    builds_hotkey: str = "F7"
    monitor: int = 1
    players: int | str = "auto"
    language: str = "auto"
    builds_language: str = "es"
    ui_theme: str = "auto"
    region: RegionConfig = field(default_factory=RegionConfig)
    solo_region: RegionConfig = field(
        default_factory=lambda: RegionConfig(left=0.479, top=0.685, right=0.948, bottom=0.733)
    )
    ocr_engine: str = "auto"
    thresholds: ThresholdsConfig = field(default_factory=ThresholdsConfig)
    market: MarketConfig = field(default_factory=MarketConfig)
    overlay: OverlayConfig = field(default_factory=OverlayConfig)
    auto_detect: AutoDetectConfig = field(default_factory=AutoDetectConfig)
    builds_cache_ttl_s: int = 1800
    auto_check_updates: bool = True
    captures_dir: Path = Path("captures")
    cache_dir: Path = Path("cache")
    max_captures: int = 20

    def __post_init__(self) -> None:
        if not self.hotkey.strip():
            raise ValueError("hotkey no puede estar vacío")
        hk_low = self.hotkey.strip().lower()
        shk_low = self.search_hotkey.strip().lower()
        bhk_low = self.builds_hotkey.strip().lower()
        if shk_low and shk_low == hk_low:
            raise ValueError("search_hotkey debe ser distinto de hotkey")
        if bhk_low and (bhk_low == hk_low or (shk_low and bhk_low == shk_low)):
            raise ValueError("builds_hotkey debe ser distinto de hotkey y search_hotkey")
        if self.monitor < 1:
            raise ValueError(f"monitor debe ser >= 1 (índice de mss), recibido {self.monitor}")
        if self.players != "auto" and not (isinstance(self.players, int) and 1 <= self.players <= 4):
            raise ValueError(f"players debe ser 'auto' o 1..4, recibido {self.players!r}")
        if self.language not in {"auto", "es", "en"}:
            raise ValueError(f"language inválido: {self.language!r}")
        if self.builds_language not in {"es", "en"}:
            raise ValueError(f"builds_language inválido: {self.builds_language!r}")
        if self.ui_theme not in WARFRAME_UI_THEMES:
            raise ValueError(f"ui_theme inválido: {self.ui_theme!r}")
        if self.builds_cache_ttl_s <= 0:
            raise ValueError(f"builds_cache_ttl_s debe ser > 0, recibido {self.builds_cache_ttl_s}")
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


def _is_dir_writable(directory: Path) -> bool:
    try:
        directory.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=directory, prefix=".rw_", delete=True):
            return True
    except OSError:
        return False


def get_runtime_base_dir() -> Path:
    """Devuelve carpeta base escribible (junto al .exe si es portátil, o AppData Local si no)."""
    if not getattr(sys, "frozen", False):
        return Path.cwd()
    exe_dir = Path(sys.executable).resolve().parent
    if _is_dir_writable(exe_dir):
        return exe_dir
    local_app = os.environ.get("LOCALAPPDATA")
    base = Path(local_app) if local_app else Path.home() / "AppData" / "Local"
    app_dir = base / "RelicScanner"
    app_dir.mkdir(parents=True, exist_ok=True)
    return app_dir


def resolve_config_path(path: str | Path = "config.json") -> Path:
    """Resuelve config.json buscando en cwd, base escribible, junto al .exe o en _MEIPASS."""
    candidate = Path(path)
    if candidate.is_file() or candidate.is_absolute() or not getattr(sys, "frozen", False):
        return candidate

    runtime_candidate = get_runtime_base_dir() / candidate
    if runtime_candidate.is_file():
        return runtime_candidate

    exe_candidate = Path(sys.executable).resolve().parent / candidate
    if exe_candidate.is_file():
        return exe_candidate

    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled = Path(meipass) / candidate
        if bundled.is_file():
            return bundled

    return runtime_candidate


def _resolve_runtime_dir(raw: str | Path) -> Path:
    path = Path(raw)
    if not path.is_absolute() and getattr(sys, "frozen", False):
        return get_runtime_base_dir() / path
    return path


def config_to_dict(cfg: AppConfig, base_dir: Path | None = None) -> dict[str, Any]:
    """Serializa AppConfig a un diccionario JSON limpio y editable."""
    base = base_dir or (get_runtime_base_dir() if getattr(sys, "frozen", False) else Path.cwd())

    def _rel_or_str(p: Path) -> str:
        try:
            return str(p.relative_to(base))
        except ValueError:
            return str(p)

    return {
        "hotkey": cfg.hotkey,
        "search_hotkey": cfg.search_hotkey,
        "builds_hotkey": cfg.builds_hotkey,
        "monitor": cfg.monitor,
        "players": cfg.players,
        "language": cfg.language,
        "builds_language": cfg.builds_language,
        "builds_cache_ttl_s": cfg.builds_cache_ttl_s,
        "auto_check_updates": cfg.auto_check_updates,
        "ui_theme": cfg.ui_theme,
        "max_captures": cfg.max_captures,
        "region": {
            "left": cfg.region.left,
            "top": cfg.region.top,
            "right": cfg.region.right,
            "bottom": cfg.region.bottom,
        },
        "solo_region": {
            "left": cfg.solo_region.left,
            "top": cfg.solo_region.top,
            "right": cfg.solo_region.right,
            "bottom": cfg.solo_region.bottom,
        },
        "ocr_engine": cfg.ocr_engine,
        "thresholds": {
            "accept": cfg.thresholds.accept,
            "uncertain": cfg.thresholds.uncertain,
        },
        "market": {
            "platform": cfg.market.platform,
            "cache_ttl_s": cfg.market.cache_ttl_s,
            "stats_ttl_s": cfg.market.stats_ttl_s,
            "crossplay": cfg.market.crossplay,
            "price_mode": cfg.market.price_mode,
        },
        "overlay": {
            "corner": cfg.overlay.corner,
            "seconds": cfg.overlay.seconds,
        },
        "auto_detect": {
            "enabled": cfg.auto_detect.enabled,
            "poll_hz": cfg.auto_detect.poll_hz,
            "cooldown_s": cfg.auto_detect.cooldown_s,
            "consecutive_hits": cfg.auto_detect.consecutive_hits,
            "settle_delay_s": cfg.auto_detect.settle_delay_s,
        },
        "captures_dir": _rel_or_str(cfg.captures_dir),
        "cache_dir": _rel_or_str(cfg.cache_dir),
    }


def save_config(cfg: AppConfig, path: str | Path = "config.json") -> Path:
    """Guarda AppConfig en disco con formato JSON UTF-8."""
    target = Path(path)
    if not target.is_absolute() and getattr(sys, "frozen", False):
        target = get_runtime_base_dir() / target
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(config_to_dict(cfg, base_dir=target.resolve().parent), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return target


def load_or_create_config(path: str | Path = "config.json") -> tuple[AppConfig, Path]:
    """Carga la configuración o crea una por defecto si aún no existe."""
    resolved = resolve_config_path(path)
    if resolved.is_file():
        cfg = load_config(resolved)
        # Si venía de _MEIPASS o exe read-only, asegúrate de tener copia escribible para guardar ajustes
        target = Path(path)
        if not target.is_absolute() and getattr(sys, "frozen", False):
            target = get_runtime_base_dir() / target
            if not target.is_file():
                save_config(cfg, target)
            return cfg, target
        return cfg, resolved

    default_cfg = AppConfig(
        captures_dir=_resolve_runtime_dir("captures"),
        cache_dir=_resolve_runtime_dir("cache"),
    )
    saved_path = save_config(default_cfg, path)
    return load_config(saved_path), saved_path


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

    if "builds_hotkey" in data:
        builds_hotkey_val = str(data["builds_hotkey"]).strip()
    else:
        used_low = {hotkey_val.strip().lower(), search_hotkey_val.strip().lower()}
        builds_hotkey_val = "F6" if "f7" in used_low else AppConfig.builds_hotkey

    return AppConfig(
        hotkey=hotkey_val,
        search_hotkey=search_hotkey_val,
        builds_hotkey=builds_hotkey_val,
        monitor=int(data.get("monitor", AppConfig.monitor)),
        players=_parse_players(data.get("players", AppConfig.players)),
        language=str(data.get("language", AppConfig.language)),
        builds_language=str(data.get("builds_language", AppConfig.builds_language)).strip().lower(),
        builds_cache_ttl_s=int(data.get("builds_cache_ttl_s", AppConfig.builds_cache_ttl_s)),
        auto_check_updates=bool(data.get("auto_check_updates", AppConfig.auto_check_updates)),
        ui_theme=str(data.get("ui_theme", AppConfig.ui_theme)).strip().lower(),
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
