"""Pruebas unitarias para carga y validación de config.json."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from relicscanner.core.config import AppConfig, RegionConfig, load_config, load_or_create_config, save_config
from relicscanner.core.features import FeatureRegistry


def test_load_default_project_config() -> None:
    cfg = load_config(Path("config.json"))
    assert cfg.hotkey == "F10"
    assert cfg.search_hotkey == "F9"
    assert cfg.ui_theme == "auto"
    assert cfg.monitor == 1
    assert cfg.language == "auto"
    assert cfg.region == RegionConfig(left=0.245, top=0.370, right=0.755, bottom=0.431)
    assert cfg.thresholds.accept == pytest.approx(0.85)
    assert cfg.thresholds.uncertain == pytest.approx(0.60)


def test_load_partial_config_uses_defaults(tmp_path: Path) -> None:
    cfg_file = tmp_path / "partial.json"
    cfg_file.write_text(json.dumps({"hotkey": "F9", "monitor": 2}), encoding="utf-8")

    cfg = load_config(cfg_file)
    assert cfg.hotkey == "F9"
    assert cfg.monitor == 2
    assert cfg.region.left == pytest.approx(0.245)


@pytest.mark.parametrize(
    "bad_payload",
    [
        {"monitor": 0},
        {"hotkey": "   "},
        {"hotkey": "F10", "search_hotkey": "f10"},
        {"ui_theme": "desconocido"},
        {"region": {"left": 0.8, "top": 0.2, "right": 0.5, "bottom": 0.4}},
        {"region": {"left": 0.1, "top": 0.7, "right": 0.5, "bottom": 0.6}},
        {"thresholds": {"accept": 0.5, "uncertain": 0.7}},
    ],
)
def test_invalid_config_values_raise(tmp_path: Path, bad_payload: dict) -> None:
    cfg_file = tmp_path / "bad.json"
    cfg_file.write_text(json.dumps(bad_payload), encoding="utf-8")

    with pytest.raises(ValueError):
        load_config(cfg_file)


def test_missing_config_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_config(tmp_path / "no_existe.json")


def test_feature_registry_register_and_lookup() -> None:
    class DummyFeature:
        name = "Price"
        description = "Consulta manual"

        def run(self, args: list[str]) -> None:
            return None

    reg = FeatureRegistry()
    reg.register(DummyFeature())
    assert reg.list_names() == ["price"]
    assert reg.get("PRICE") is not None


def test_frozen_config_resolves_paths_relative_to_exe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    exe_dir = tmp_path / "app"
    exe_dir.mkdir()
    (exe_dir / "config.json").write_text(json.dumps({"hotkey": "F11"}), encoding="utf-8")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()

    monkeypatch.chdir(elsewhere)
    monkeypatch.setattr("sys.frozen", True, raising=False)
    monkeypatch.setattr("sys.executable", str(exe_dir / "RelicScanner.exe"))

    cfg = load_config("config.json")
    assert cfg.hotkey == "F11"
    assert cfg.captures_dir == exe_dir / "captures"
    assert cfg.cache_dir == exe_dir / "cache"


def test_load_or_create_and_save_config_roundtrip(tmp_path: Path) -> None:
    cfg_path = tmp_path / "nuevo_config.json"
    cfg, created_path = load_or_create_config(cfg_path)
    assert created_path == cfg_path
    assert cfg_path.is_file()
    assert cfg.hotkey == "F10"
    assert cfg.search_hotkey == "F9"

    updated = AppConfig(hotkey="F8", search_hotkey="F7", builds_hotkey="F6", language="es", players=3)
    save_config(updated, cfg_path)
    reloaded = load_config(cfg_path)
    assert reloaded.hotkey == "F8"
    assert reloaded.search_hotkey == "F7"
    assert reloaded.builds_hotkey == "F6"
    assert reloaded.language == "es"
    assert reloaded.players == 3
