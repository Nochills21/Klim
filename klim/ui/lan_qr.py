"""The dialog behind the console's Phone button: the address as a code a phone can scan.

Kept out of MainWindow so it can be built on its own and read back offscreen, which is
the only way to know the code on screen is still sharp enough for a camera - a pixmap
scaled by Qt's smooth transform blurs the modules until nothing decodes.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QDialog, QLabel, QVBoxLayout

from ..lanqr import png as qr_png

STEPS = ("<ol style='margin:6px 0 0 -18px'>"
         "<li>The phone warns about the certificate once: tap <i>Advanced</i> then "
         "<i>Proceed</i> (Safari: <i>Show Details</i> then <i>visit this website</i>).</li>"
         "<li>Type the PIN - it is sent once, and only over HTTPS.</li>"
         "<li>Add it to the home screen for one-tap access.</li></ol>")


def build(parent, url: str, pin: str) -> QDialog:
    """A non-modal dialog: the console stays usable while the phone is scanned in."""
    dialog = QDialog(parent)
    dialog.setWindowTitle("Phone tracking")
    dialog.setAttribute(Qt.WA_DeleteOnClose)
    box = QVBoxLayout(dialog)
    heading = QLabel("<b>Scan this with the phone camera</b>")
    heading.setAlignment(Qt.AlignHCenter)
    box.addWidget(heading)
    picture = QLabel()
    code = QPixmap()
    if not code.loadFromData(qr_png(url)):
        raise RuntimeError("the QR code for %s did not render" % url)
    picture.setPixmap(code)                      # 1:1, never scaled: crisp modules
    picture.setAlignment(Qt.AlignHCenter)
    box.addWidget(picture)
    steps = QLabel(f"<p style='margin:0'><b>{url}</b><br>PIN <b>{pin}</b></p>" + STEPS)
    steps.setTextInteractionFlags(Qt.TextSelectableByMouse)
    steps.setWordWrap(True)
    box.addWidget(steps)
    dialog.setMinimumWidth(380)
    return dialog
