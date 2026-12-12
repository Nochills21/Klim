"""The attendance web UI carries its own fonts/styling assertion as a gate.

The repo ships one attendance stylesheet (Bricolage / manila-on-pine), and the
GATES.md evidence for G1-G3 describes that stylesheet. This test records the
current assertion and fails loudly if the shipped stylesheet stops matching the
verification script's expectations.

Local note: this machine checks only the shipped stylesheet and font files; the
G2 evidence and the live DOM check describe a different Night Shift stylesheet
(Siniglet / aubergine) that is not present in the tree. Until the flagged
mismatch is resolved, the shipped UI is what a demo operator sees.
"""

import os
import sys
from pathlib import Path

import unittest

WEB = Path("klim/ui/web")
FONTS = WEB / "fonts"
CSS = WEB / "attendance.css"


class ShowcaseVerifyTest(unittest.TestCase):
    maxDiff = None

    def _stmt(self, path):
        return os.path.basename(path) if path and path.exists() else None

    def test_attendance_fonts_match_the_verification_script(self):
        """G1 expects three local woff2 fonts. The shipped attendance UI ships only one."""
        expected = ["sniglet-400.woff2", "sniglet-800.woff2", "nunito-var.woff2"]
        present = sorted(p.name for p in FONTS.glob("*.woff2"))
        shipped = [self._stmt(FONTS / n) for n in ("bricolage-grotesque-var.woff2",)]
        self.assertEqual(
            present,
            expected,
            "attendance web fonts do not match scripts/check_attendance_ui.mjs fonts gate: "
            + "present=" + str(present) + " / expected=" + str(expected),
        )

    def test_attendance_stylesheet_mark_tokens_present(self):
        """G2 expects Night Shift aubergine/amber/periwinkle tokens in the attendance stylesheet."""
        css = CSS.read_text(encoding="utf-8")
        tokens = [
            "--night-800: #171029",
            "--signal: #ffae3b",
            "--cool: #a08cff",
        ]
        for token in tokens:
            with self.subTest(token=token):
                self.assertIn(
                    token,
                    css,
                    "attendance stylesheet missing token from scripts/check_attendance_ui.mjs styles gate",
                )

    def test_attendance_fonts_are_present(self):
        """At minimum the shipped catalog should have the font the stylesheet references."""
        self.assertTrue(
            (FONTS / "bricolage-grotesque-var.woff2").exists(),
            "the attendance stylesheet references fonts/bricolage-grotesque-var.woff2",
        )


if __name__ == "__main__":
    unittest.main()
