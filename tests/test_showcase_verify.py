"""The attendance web UI is the one that is actually committed.

GATES.md and scripts/check_attendance_ui.mjs describe the shipped stylesheet:
manila-on-pine with the Bricolage grotesque. This test fails if the stylesheet or the
fonts drift away from what the gate script checks, and it fails if the gate script
goes back to expecting the superseded Night Shift assets.

Phase 6 moved the checkout from manila-on-pine to the evergreen/ivory token
system in tokens.css. The live DOM check (G4 in GATES.md) needs a dump from a
running app. This test does not pretend to have one.
"""

import sys
from pathlib import Path

import unittest

WEB = Path("klim/ui/web")
FONTS = WEB / "fonts"
CSS = WEB / "attendance.css"
SCRIPT = Path("scripts/check_attendance_ui.mjs")


class ShowcaseVerifyTest(unittest.TestCase):
    maxDiff = None

    def test_attendance_stylesheet_is_manila_on_pine_with_bricolage(self):
        self.assertTrue(CSS.exists(), "attendance.css must be present")
        css = CSS.read_text(encoding="utf-8")
        self.assertIn('font-family: "Bricolage"', css,
                      "the shipped attendance stylesheet must be the Bricolage stylesheet")
        self.assertIn('url("fonts/bricolage-grotesque-var.woff2")', css,
                      "the shipped attendance stylesheet must reference its local font")
        self.assertTrue((FONTS / "bricolage-grotesque-var.woff2").exists(),
                        "the shipped stylesheet refers to a font that is not in the tree")
        for token in ("--board: var(--k-ink)", "--paper: var(--k-ivory)",
                      "--pine: var(--k-sage-ink)", "--stamp: var(--k-rust)"):
            self.assertIn(token, css, f"stylesheet is missing the checked token {token}")
        tokens = (WEB / "tokens.css").read_text(encoding="utf-8")
        for token in ("--k-ink: #0c1713", "--k-ivory: #f2ebdd", "--k-sage-ink: #3f6a55",
                      "--k-amber: #c08329"):
            self.assertIn(token, tokens, f"tokens.css is missing {token}")
        self.assertNotIn("Sniglet", css, "the superseded Night Shift theme is back")

    def test_gate_script_checks_the_committed_design_not_the_old_one(self):
        script = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("bricolage-grotesque-var.woff2", script,
                      "the fonts gate does not check the shipped font")
        for token in ("--board: var(--k-ink)", "--paper: var(--k-ivory)"):
            self.assertIn(token, script, f"the styles gate does not check {token}")
        self.assertNotIn("sniglet-400.woff2", script,
                         "the fonts gate still expects the superseded Night Shift fonts")
        self.assertNotIn('token of ["--night-800', script,
                         "the styles gate still requires the superseded Night Shift tokens")


if __name__ == "__main__":
    unittest.main(verbosity=2)
