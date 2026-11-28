# -*- mode: python ; coding: utf-8 -*-
"""Especificación PyInstaller (--onedir, ventana GUI sin consola) para RelicScanner.exe."""

from pathlib import Path

from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH).resolve().parent
winrt_datas, winrt_bins, winrt_hidden = collect_all("winrt")
rapid_datas, rapid_bins, rapid_hidden = collect_all("rapidocr_onnxruntime")

datas = [
    (str(ROOT / "config.json"), "."),
    (str(ROOT / "assets" / "relicscanner.ico"), "assets"),
]
catalog_cache = ROOT / "cache" / "catalog.json"
if catalog_cache.is_file():
    datas.append((str(catalog_cache), "cache"))
datas += winrt_datas + rapid_datas

a = Analysis(
    [str(ROOT / "relicscanner" / "main.py")],
    pathex=[str(ROOT)],
    binaries=winrt_bins + rapid_bins,
    datas=datas,
    hiddenimports=winrt_hidden + rapid_hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "torch", "torchvision"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="RelicScanner",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(ROOT / "assets" / "relicscanner.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="RelicScanner",
)
