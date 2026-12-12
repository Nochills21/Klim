"""The onboarding dialog, rendered offscreen: what lands on screen has to still scan."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")   # no window on anyone's desktop

import tempfile
import unittest

import cv2
from PySide6.QtWidgets import QApplication, QLabel

from klim.ui import lan_qr

URL = "https://192.168.1.141:8710/"
PIN = "4821"


class DialogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_what_is_on_screen_still_decodes(self):
        dialog = lan_qr.build(None, URL, PIN)
        try:
            dialog.show()
            self.app.processEvents()
            handle, path = tempfile.mkstemp(suffix=".png")
            os.close(handle)
            try:
                self.assertTrue(dialog.grab().save(path, "PNG"))
                image = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
            finally:
                os.unlink(path)
        finally:
            dialog.close()
        text, _points, _straight = cv2.QRCodeDetector().detectAndDecode(image)
        self.assertEqual(URL, text, "the code as drawn does not read back as the address")

    def test_the_address_and_pin_are_written_beside_the_code(self):
        dialog = lan_qr.build(None, URL, PIN)
        self.addCleanup(dialog.close)
        joined = " ".join(label.text() for label in dialog.findChildren(QLabel))
        self.assertIn(URL, joined)
        self.assertIn(PIN, joined, "the PIN has to be readable on the console")
        self.assertIn("Proceed", joined, "the certificate step has to be spelled out")


if __name__ == "__main__":
    unittest.main()
