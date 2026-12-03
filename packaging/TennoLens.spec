# -*- mode: python ; coding: utf-8 -*-
"""Especificación PyInstaller (--onedir, ventana GUI sin consola) para TennoLens.exe."""

import re
from pathlib import Path

from PyInstaller.utils.hooks import collect_all
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo,
    StringFileInfo,
    StringStruct,
    StringTable,
    VSVersionInfo,
    VarFileInfo,
    VarStruct,
)

ROOT = Path(SPECPATH).resolve().parent
_init_text = (ROOT / "relicscanner" / "__init__.py").read_text(encoding="utf-8")
_ver_m = re.search(r'__version__\s*=\s*"([^"]+)"', _init_text)
_ver_str = _ver_m.group(1) if _ver_m else "0.4.0-beta"
_nums = [int(n) for n in re.findall(r"\d+", _ver_str)[:4]]
while len(_nums) < 4:
    _nums.append(0)
_ver_tuple = tuple(_nums[:4])

version_info = VSVersionInfo(
    ffi=FixedFileInfo(
        filevers=_ver_tuple,
        prodvers=_ver_tuple,
        mask=0x3F,
        flags=0x0,
        OS=0x40004,
        fileType=0x1,
        subtype=0x0,
        date=(0, 0),
    ),
    kids=[
        StringFileInfo(
            [
                StringTable(
                    "040904B0",
                    [
                        StringStruct("CompanyName", "emagonza96-coder"),
                        StringStruct("FileDescription", "TennoLens - Warframe Passive Companion"),
                        StringStruct("FileVersion", _ver_str),
                        StringStruct("InternalName", "TennoLens"),
                        StringStruct("LegalCopyright", "emagonza96-coder"),
                        StringStruct("OriginalFilename", "TennoLens.exe"),
                        StringStruct("ProductName", "TennoLens"),
                        StringStruct("ProductVersion", _ver_str),
                    ],
                )
            ]
        ),
        VarFileInfo([VarStruct("Translation", [1033, 1200])]),
    ],
)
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
    name="TennoLens",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(ROOT / "assets" / "relicscanner.ico"),
    version=version_info,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="TennoLens",
)
