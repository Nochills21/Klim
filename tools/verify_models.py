"""Check every model and asset Klim needs before it is packaged.

The five published models are checked against their SHA-256. The four derived model
files are built on the build machine from published weights, so their bytes are not
fixed by upstream; they are checked by loading the ONNX graph (a truncated or
corrupt file fails) and by a minimum size. Nothing is downloaded here.

Usage:
    python tools/verify_models.py
    python tools/verify_models.py --models path/to/models --no-load
    python tools/verify_models.py --write-manifest   # records current hashes for a release
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Published files: these bytes must never change.
PUBLISHED = {
    "det_10g.onnx": "5838f7fe053675b1c7a08b633df49e7af5495cee0493c7dcf6697200b85b5b91",
    "w600k_r50.onnx": "4c06341c33c2ca1f86781dab0e829f88ad5b64be9fba56e56bc9ebdefc619e43",
    "face_detection_yunet_2023mar.onnx":
        "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    "face_recognition_sface_2021dec.onnx":
        "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
    "face_landmarker.task":
        "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff",
}

# Built from published weights by tools/setup_models.py: verify by load and size.
DERIVED = {
    "w600k_r50_batch.onnx": 50_000_000,
    "w600k_r50_batch_fp16.onnx": 20_000_000,
    "adaface_ir101_webface12m.onnx": 150_000_000,
    "adaface_ir101_webface12m_fp16.onnx": 60_000_000,
}

WEB_ASSETS = [
    "klim/ui/web/index.html",
    "klim/ui/web/app.js",
    "klim/ui/web/app.css",
    "klim/ui/web/attendance.js",
    "klim/ui/web/attendance.css",
    "klim/ui/web/fonts/bricolage-grotesque-var.woff2",
]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def loads(path: Path) -> str | None:
    """None when onnxruntime loads the file, else the reason it does not."""
    try:
        import onnxruntime as ort
        opts = ort.SessionOptions()
        opts.log_severity_level = 3
        ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])
        return None
    except Exception as e:
        return f"{type(e).__name__}: {e}"


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify the models and web assets Klim needs.")
    ap.add_argument("--models", type=Path, default=ROOT / "models")
    ap.add_argument("--no-load", action="store_true", help="skip the ONNX load check")
    ap.add_argument("--write-manifest", action="store_true", help="write models/SHA256SUMS.json")
    args = ap.parse_args()
    models = args.models.resolve()
    problems: list[str] = []

    print(f"models in {models}")
    for name, expected in PUBLISHED.items():
        path = models / name
        if not path.is_file():
            problems.append(f"missing published model {name}")
            print(f"  MISSING {name}")
            continue
        actual = sha256(path)
        if actual != expected:
            problems.append(f"{name} has the wrong SHA-256 ({actual})")
            print(f"  BAD     {name}: sha256 {actual}, expected {expected}")
        else:
            print(f"  ok      {name}  sha256 {actual[:16]}...")

    for name, minimum in DERIVED.items():
        path = models / name
        if not path.is_file():
            problems.append(f"missing derived model {name}")
            print(f"  MISSING {name} (run tools/setup_models.py)")
            continue
        size = path.stat().st_size
        if size < minimum:
            problems.append(f"{name} is only {size} bytes, expected at least {minimum}")
            print(f"  BAD     {name}: {size} bytes")
            continue
        reason = None if args.no_load else loads(path)
        if reason:
            problems.append(f"{name} does not load: {reason}")
            print(f"  BAD     {name}: does not load: {reason}")
        else:
            print(f"  ok      {name}  {size:,} bytes" + ("" if args.no_load else "  loads"))

    for rel in WEB_ASSETS:
        if not (ROOT / rel).is_file():
            problems.append(f"missing web asset {rel}")
            print(f"  MISSING {rel}")
    if not problems:
        print(f"  ok      {len(WEB_ASSETS)} web assets")

    if args.write_manifest and not problems:
        import json
        rows = {name: sha256(models / name)
                for name in list(PUBLISHED) + list(DERIVED) if (models / name).is_file()}
        out = models / "SHA256SUMS.json"
        out.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
        print(f"  wrote   {out}")

    if problems:
        print("\nVERIFY FAILED")
        for p in problems:
            print(f"  - {p}")
        return 1
    print(f"\nVERIFY OK: {len(PUBLISHED) + len(DERIVED)} model files, {len(WEB_ASSETS)} web assets")
    return 0


if __name__ == "__main__":
    sys.exit(main())
