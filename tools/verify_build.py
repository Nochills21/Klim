"""Check that a finished PyInstaller build really can run.

Looks inside dist/Klim for the executable, every model, the web UI assets, PySide6
Qt libraries (including WebEngine), onnxruntime and MediaPipe. This runs after
packaging and before the installer is built, so a build that silently dropped a
dependency never becomes an installer.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from verify_models import DERIVED, PUBLISHED  # noqa: E402

QT_LIBS = ["Qt6Core.dll", "Qt6Gui.dll", "Qt6Widgets.dll", "Qt6Network.dll", "Qt6WebEngineCore.dll"]
RUNTIMES = ["onnxruntime", "mediapipe"]
WEB_FILES = ["index.html", "app.js", "app.css", "attendance.js", "attendance.css"]


def find(base: Path, name: str) -> Path | None:
    hits = list(base.rglob(name))
    return hits[0] if hits else None


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify dist/Klim is complete.")
    ap.add_argument("--dist", type=Path, default=ROOT / "dist" / "Klim")
    args = ap.parse_args()
    dist = args.dist.resolve()
    problems: list[str] = []

    if not (dist / "Klim.exe").is_file():
        print(f"FAIL no executable at {dist / 'Klim.exe'}")
        return 1
    print(f"build in {dist}")
    print("  ok      Klim.exe")

    for name in list(PUBLISHED) + list(DERIVED):
        if find(dist, name) is None:
            problems.append(f"model not bundled: {name}")
            print(f"  MISSING {name}")
    if not any(p.startswith("model not bundled") for p in problems):
        print(f"  ok      {len(PUBLISHED) + len(DERIVED)} models bundled")

    web = list(dist.rglob("klim/ui/web")) or list(dist.rglob("web"))
    webdir = web[0] if web else None
    if webdir is None:
        problems.append("web UI folder not bundled")
        print("  MISSING klim/ui/web")
    else:
        for name in WEB_FILES:
            if not (webdir / name).is_file():
                problems.append(f"web asset not bundled: {name}")
                print(f"  MISSING web/{name}")
        if not list((webdir / "fonts").glob("*.woff2")):
            problems.append("font files not bundled")
            print("  MISSING web/fonts/*.woff2")
        if not any(p.startswith(("web asset", "font files")) for p in problems):
            print(f"  ok      {len(WEB_FILES)} web files + fonts")

    for lib in QT_LIBS:
        if find(dist, lib) is None:
            problems.append(f"Qt library not bundled: {lib}")
            print(f"  MISSING {lib}")
    if not any(p.startswith("Qt library") for p in problems):
        print(f"  ok      {len(QT_LIBS)} Qt libraries")

    for name in RUNTIMES:
        hits = [p for p in dist.rglob(f"*{name}*") if p.suffix.lower() in (".dll", ".pyd")]
        if not hits:
            problems.append(f"runtime not bundled: {name}")
            print(f"  MISSING {name}")
    if not any(p.startswith("runtime") for p in problems):
        print(f"  ok      {len(RUNTIMES)} runtimes")

    if problems:
        print("\nBUILD VERIFY FAILED")
        for p in problems:
            print(f"  - {p}")
        return 1
    print("\nBUILD VERIFY OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
