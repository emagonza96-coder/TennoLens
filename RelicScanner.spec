# -*- mode: python ; coding: utf-8 -*-
"""Especificación PyInstaller (--onedir) para compilar RelicScanner.exe en Windows."""

from PyInstaller.utils.hooks import collect_all

winrt_datas, winrt_bins, winrt_hidden = collect_all("winrt")
rapid_datas, rapid_bins, rapid_hidden = collect_all("rapidocr_onnxruntime")

a = Analysis(
    ["relicscanner/main.py"],
    pathex=["."],
    binaries=winrt_bins + rapid_bins,
    datas=[("config.json", ".")] + winrt_datas + rapid_datas,
    hiddenimports=winrt_hidden + rapid_hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "easyocr", "torch", "torchvision"],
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
    console=True,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="RelicScanner",
)
