"""The HUD art overlay.py asks for must exist, load, and actually paint.

``_indicator`` returns silently when a pixmap is null, so a renamed PNG ships a
reticle that draws nothing and nothing else complains. These tests fail instead.
The last one is the negative control: with the art gone the same draw calls must
change no pixels, which is what proves the others measure the pixmaps and not
some other part of the overlay.
"""
import ast
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtGui import QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from klim.ui import assets as A  # noqa: E402
from klim.ui import overlay as O  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OVERLAY = ROOT / "klim" / "ui" / "overlay.py"

# The overlay loads art through these; each takes an asset name and reads the PNG.
LOADERS = {"pixmap", "_indicator", "_scaled"}


def referenced_assets() -> set:
    """Every asset name overlay.py hands to a loader, taken from its source.

    Names reach the loaders two ways: as string literals (``pixmap("klim-signal")``)
    and through a local variable chosen by a conditional
    (``name = "klim-indicator3" if focused else ...``). Both forms are followed,
    so a rename on either side of the call shows up here.
    """
    tree = ast.parse(OVERLAY.read_text(encoding="utf-8"))
    names, passed_vars = set(), set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        called = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
        if called not in LOADERS:
            continue
        for arg in list(node.args) + [k.value for k in node.keywords if k.arg == "name"]:
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                names.add(arg.value)
            elif isinstance(arg, ast.Name):
                passed_vars.add(arg.id)

    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            targets = [t.id for t in node.targets if isinstance(t, ast.Name)]
            value = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            targets, value = [node.target.id], node.value
        else:
            continue
        if not passed_vars.intersection(targets):
            continue
        names |= {n.value for n in ast.walk(value)
                  if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    return names


def use(folder):
    """Point the asset loader at a folder; the caches are keyed by name only."""
    A.IMG = Path(folder)
    A.pixmap.cache_clear()
    O._SCALED.clear()


class HudAssetsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        A.load_fonts()
        cls.image_dir = A.IMG

    def setUp(self):
        self.addCleanup(use, self.image_dir)

    def render(self, folder, indicators=True, focused=False, blink=False, style="hud"):
        use(folder)
        img = QImage(640, 480, QImage.Format_ARGB32)
        img.fill(0)
        p = QPainter(img)
        layers = O.Layers(indicators=indicators, labels=False, trails=False, eyes=False, gaze=False,
                          pose=False, quality=False, grid=False, telemetry=False, dossier=False,
                          scan=False, style=style)
        face = SimpleNamespace(box=(200, 140, 180, 200), mesh=None, kps=[], quality={},
                               pose=None, gaze=None)
        O.draw_face(p, O.Xf(1.0, 0.0, 0.0), face, layers, label=None, state=None,
                    focused=focused, coasting=False, box=None, sub=None, blink=blink)
        p.end()
        return img

    @staticmethod
    def diff(a, b):
        return sum(1 for y in range(0, a.height(), 2) for x in range(0, a.width(), 2)
                   if a.pixel(x, y) != b.pixel(x, y))

    def test_overlay_asks_only_for_assets_that_exist_and_load(self):
        names = referenced_assets()
        # Guard the extractor itself: a rewrite that hides the names must not
        # quietly turn this test into a no-op.
        self.assertIn("klim-signal", names)
        self.assertTrue(any(n.startswith("klim-indicator") for n in names),
                        "no indicator names found in %s: %s" % (OVERLAY, sorted(names)))

        missing = sorted(n for n in names if not (self.image_dir / (n + ".png")).exists())
        self.assertEqual(missing, [],
                         "overlay.py asks for art that is not in %s: %s" % (self.image_dir, missing))

        use(self.image_dir)
        unloadable = sorted(n for n in names if A.pixmap(n).isNull())
        self.assertEqual(unloadable, [],
                         "PNGs exist but Qt cannot load them: %s" % unloadable)

    def test_reticle_paints_from_the_asset_files(self):
        changed = self.diff(self.render(self.image_dir, True), self.render(self.image_dir, False))
        self.assertGreater(changed, 0, "the reticle drew nothing from %s" % self.image_dir)

    def test_signal_paints_on_a_focused_face(self):
        on = self.render(self.image_dir, indicators=False, focused=True, blink=True)
        off = self.render(self.image_dir, indicators=False, focused=True, blink=False)
        self.assertGreater(self.diff(on, off), 0, "klim-signal drew nothing on a focused face")

    def test_machine_style_paints_its_own_indicators(self):
        on = self.render(self.image_dir, True, style="machine")
        off = self.render(self.image_dir, False, style="machine")
        self.assertGreater(self.diff(on, off), 0, "machine-style indicators drew nothing")

    def test_missing_pixmaps_paint_nothing(self):
        """Negative control: with no art, the very same calls are a no-op."""
        with tempfile.TemporaryDirectory() as empty:
            self.assertEqual(self.diff(self.render(empty, True), self.render(empty, False)), 0,
                             "something other than the reticle pixmaps painted these pixels")
            self.assertEqual(self.diff(self.render(empty, False, focused=True, blink=True),
                                       self.render(empty, False, focused=True, blink=False)), 0,
                             "something other than klim-signal painted these pixels")


if __name__ == "__main__":
    unittest.main()
