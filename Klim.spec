# -*- mode: python ; coding: utf-8 -*-
"""Klim as a Windows program: one folder, no Python install, models included.

Build with: scripts\\build_windows.bat   (or .venv\\Scripts\\python.exe -m PyInstaller Klim.spec)
Result:     dist\\Klim\\Klim.exe
"""
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

datas = [
    ("klim/ui/web", "klim/ui/web"),
    ("models", "models"),
    ("LICENSES", "LICENSES"),
    ("LICENSE", "."),
    ("README.md", "."),
]
datas += collect_data_files("mediapipe", include_py_files=True)

binaries = []
binaries += collect_dynamic_libs("mediapipe")
binaries += collect_dynamic_libs("onnxruntime")

hiddenimports = [
    "onnxruntime.capi._pybind_state",
    "onnxruntime.capi.onnxruntime_pybind11_state",
    "PySide6.QtNetwork",
    "PySide6.QtPrintSupport",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebChannel",
]

a = Analysis(
    ["tools/entry_klim.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "IPython", "pytest", "torch"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Klim",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon="klim/ui/web/assets/img/klim.ico",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="Klim",
)
