"""Draw Klim's app icon: phone home-screen PNGs and the Windows .ico.

One source drawing, so the launcher, the window and the phone all carry the same mark.
Run it after changing the brand: .venv/Scripts/python.exe scripts/make_icons.py
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QLinearGradient, QPainter

from klim.config import ROOT

OUT = ROOT / "klim" / "ui" / "web" / "mobile" / "icons"
ICO = ROOT / "klim" / "ui" / "web" / "assets" / "img" / "klim.ico"
NIGHT = QColor("#171029")
AMBER = QColor("#ffae3b")
LIGHT = QColor("#ffc46b")


def draw(size: int, maskable: bool = False) -> QImage:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    pad = size * (0.14 if maskable else 0.0)
    body = QRectF(pad, pad, size - 2 * pad, size - 2 * pad)
    radius = body.width() * (0.22 if maskable else 0.26)

    gradient = QLinearGradient(body.topLeft(), body.bottomRight())
    gradient.setColorAt(0.0, NIGHT.lighter(122))
    gradient.setColorAt(1.0, NIGHT)
    painter.setBrush(gradient)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(body, radius, radius)

    # Amber ring, clipped to the body so the mark sits inside the icon.
    painter.setBrush(Qt.BrushStyle.NoBrush)
    pen = painter.pen()
    pen.setColor(QColor(255, 174, 59, 90))
    pen.setWidthF(max(1.0, size * 0.012))
    painter.setPen(pen)
    painter.drawRoundedRect(body.adjusted(size * 0.07, size * 0.07, -size * 0.07, -size * 0.07),
                            radius * 0.7, radius * 0.7)

    font = QFont("Segoe UI Black", 1)
    font.setWeight(QFont.Weight.Black)
    font.setPixelSize(int(body.height() * 0.56))
    painter.setFont(font)
    painter.setPen(AMBER)
    painter.drawText(body.adjusted(0, -size * 0.03, 0, -size * 0.03), Qt.AlignmentFlag.AlignCenter, "K")

    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(LIGHT)
    dot = max(2.0, size * 0.045)
    painter.drawEllipse(QRectF(body.center().x() - dot / 2, body.bottom() - dot * 2.6, dot, dot))
    painter.end()
    return image


def png(image: QImage) -> bytes:
    from PySide6.QtCore import QBuffer, QByteArray

    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QBuffer.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    buffer.close()
    return bytes(data.data())


def ico(images: list[QImage]) -> bytes:
    blobs = [(image.width(), png(image)) for image in images]
    header = struct.pack("<HHH", 0, 1, len(blobs))
    offset = 6 + 16 * len(blobs)
    entries, payload = b"", b""
    for size, blob in blobs:
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(blob), offset)
        offset += len(blob)
        payload += blob
    return header + entries + payload


def main() -> int:
    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    OUT.mkdir(parents=True, exist_ok=True)
    for size, maskable in ((192, False), (512, False), (512, True)):
        name = "icon-maskable-512.png" if maskable else f"icon-{size}.png"
        target = OUT / name
        target.write_bytes(png(draw(size, maskable)))
        print("wrote", target.relative_to(ROOT), target.stat().st_size, "bytes")
    ico_path = ICO
    ico_path.parent.mkdir(parents=True, exist_ok=True)
    ico_path.write_bytes(ico([draw(s) for s in (16, 24, 32, 48, 64, 128, 256)]))
    print("wrote", ico_path.relative_to(ROOT), ico_path.stat().st_size, "bytes")
    del app
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
