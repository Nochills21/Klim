from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPixmap

WEB = Path(__file__).parent / "web"
ASSETS = WEB / "assets"
IMG = ASSETS / "img"
FONTS = [WEB / "fonts" / "bricolage-grotesque-var.ttf"]

# KLIM palette, shared with the web console (tokens.css). Ivory text on evergreen
# tags, sage for recognised, amber for attention, rust for refused.
WHITE = QColor(242, 235, 221)      # ivory
BLACK = QColor(12, 23, 19)         # ink
RED = QColor(168, 73, 47, 235)     # rust
GREY = QColor(160, 172, 162)
DIM = QColor(242, 235, 221, 120)
YELLOW = QColor(192, 131, 41, 235)  # amber
SAGE = QColor(111, 148, 126)

_families: dict[str, str] = {}


def load_fonts():
    for f in FONTS:
        if f.exists():
            fid = QFontDatabase.addApplicationFont(str(f))
            fams = QFontDatabase.applicationFontFamilies(fid)
            if fams:
                _families[f.stem] = fams[0]


def mono(size: float, bold: bool = True) -> QFont:
    """The overlay's one face: Bricolage, the same typeface the web console uses."""
    fam = _families.get("bricolage-grotesque-var") or "Bricolage Grotesque"
    f = QFont(fam)
    f.setPointSizeF(size)
    f.setBold(bold)
    f.setStyleHint(QFont.SansSerif)
    f.setHintingPreference(QFont.PreferNoHinting)
    return f


@lru_cache(maxsize=64)
def pixmap(name: str) -> QPixmap:
    return QPixmap(str(IMG / f"{name}.png"))
