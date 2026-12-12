# -*- mode: python ; coding: utf-8 -*-
"""Klim as a Windows program: one folder, no Python install, models included.

Build with: scripts\\build_windows.bat   (or .venv\\Scripts\\python.exe -m PyInstaller Klim.spec)
Result:     dist\\Klim\\Klim.exe
"""
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

# Refuse to package a folder that is missing a model: the app would start and then
# fail on the operator's machine. tools/verify_models.py does the full check first.
ROOT = Path(SPECPATH)
REQUIRED_MODELS = [
    "det_10g.onnx", "w600k_r50.onnx", "face_detection_yunet_2023mar.onnx",
    "face_recognition_sface_2021dec.onnx", "face_landmarker.task",
    "w600k_r50_batch.onnx", "w600k_r50_batch_fp16.onnx",
    "adaface_ir101_webface12m.onnx", "adaface_ir101_webface12m_fp16.onnx",
]
_missing = [m for m in REQUIRED_MODELS if not (ROOT / "models" / m).is_file()]
if _missing:
    raise SystemExit("Klim.spec: missing models " + ", ".join(_missing)
                     + ". Run: python tools/setup_models.py, then python tools/verify_models.py")
for _asset in ("klim/ui/web/index.html", "klim/ui/web/attendance.css", "klim/ui/web/attendance.js"):
    if not (ROOT / _asset).is_file():
        raise SystemExit(f"Klim.spec: missing UI asset {_asset}")

datas = [
    ("klim/ui/web", "klim/ui/web"),
    ("models", "models"),
    ("LICENSES", "LICENSES"),
    ("LICENSE", "."),
    ("README.md", "."),
]
# Approved synthetic clip for --demo. No employee footage is bundled.
if (ROOT / "tests" / "data" / "tracking_synth.mp4").is_file():
    datas.append(("tests/data/tracking_synth.mp4", "demo"))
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
