"""Phase 6 design-system guards.

These check the committed stylesheets, not a rendered page. Visual proof lives in
the screenshots listed in docs/UI_REDESIGN.md; a browser render is not pretended
here.
"""

from pathlib import Path
import unittest

WEB = Path("klim/ui/web")


class DesignSystemTest(unittest.TestCase):
    def test_one_token_file_defines_the_palette(self):
        tokens = (WEB / "tokens.css").read_text(encoding="utf-8")
        for token in ("--k-ink:", "--k-ivory:", "--k-sage-ink:", "--k-amber:",
                      "--k-rust:", "--k-focus:", "--k-font-display:", "--k-font-ui:"):
            self.assertIn(token, tokens)
        self.assertIn("prefers-reduced-motion", tokens)

    def test_console_loads_tokens_first_and_uses_them(self):
        html = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertLess(html.index("tokens.css"), html.index("app.css"))
        css = (WEB / "app.css").read_text(encoding="utf-8")
        self.assertNotIn("--curve: 54px", css, "the old curved pane shape is still defined")
        self.assertIn("var(--k-ivory)", css)
        self.assertIn(":focus-visible", css)
        self.assertIn("prefers-reduced-motion", css)
        for neon in ("box-shadow: 3px 0 8px rgba(255,0,0", "#ff2a2a", "#ff4a4a", "#ff3b3b"):
            self.assertNotIn(neon, css, f"neon/red HUD colour {neon} is back")

    def test_attendance_aliases_the_shared_tokens(self):
        css = (WEB / "attendance.css").read_text(encoding="utf-8")
        for alias in ("--board: var(--k-ink)", "--paper: var(--k-ivory)",
                      "--pine: var(--k-sage-ink)", "--stamp: var(--k-rust)"):
            self.assertIn(alias, css)
        for gone in ("#1b3129", "#e6dcc2", "#2a6150"):
            self.assertNotIn(gone, css, f"old manila value {gone} still hard-coded")

    def test_phone_has_mobile_viewport_and_new_palette(self):
        html = (WEB / "mobile" / "index.html").read_text(encoding="utf-8")
        self.assertIn('name="viewport"', html)
        css = (WEB / "mobile" / "app.css").read_text(encoding="utf-8")
        self.assertIn("--board: #0e1b16", css)
        self.assertIn("--paper: #f2ebdd", css)
        self.assertNotIn("backdrop-filter", css, "glassmorphism is back on the phone sheet")

    def test_memory_screen_does_not_claim_full_encryption(self):
        js = (WEB / "app.js").read_text(encoding="utf-8")
        self.assertNotIn("VISITS · ENCRYPTED", js)
        self.assertNotIn("ENCRYPTED AT REST (DPAPI)", js)
        self.assertIn("KEYS PROTECTED (DPAPI)", js)
        self.assertNotIn("#ff4a4a", js, "the old alert red is back in inline console state")

    def test_collapsed_stage_moves_the_native_feed_away(self):
        js = (WEB / "app.js").read_text(encoding="utf-8")
        self.assertIn("bridge.hole(0, 0, 0, 0)", js,
                      "a zero-size stage must park the Qt feed; otherwise it paints over the timesheet")
        att = (WEB / "attendance.js").read_text(encoding="utf-8")
        self.assertIn('classList.toggle("reporting", !!r);', att)
        self.assertIn("window.__reportHole", att)

    def test_profile_header_is_not_sticky_and_phone_meta_uses_new_theme(self):
        css = (WEB / "app.css").read_text(encoding="utf-8")
        head = css[css.index(".pp-head {"):css.index(".pp-code")]
        self.assertNotIn("sticky", head, "sticky dossier header clips its first row")
        html = (WEB / "mobile" / "index.html").read_text(encoding="utf-8")
        self.assertIn('content="#0e1b16"', html)
        manifest = (WEB / "mobile" / "manifest.webmanifest").read_text(encoding="utf-8")
        self.assertIn('"theme_color": "#0e1b16"', manifest)


if __name__ == "__main__":
    unittest.main(verbosity=2)
