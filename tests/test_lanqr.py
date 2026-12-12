"""The QR code the console shows: it has to scan, and it has to carry the whole address."""
import unittest

import cv2
import numpy as np

from klim import lanqr


def decode(png: bytes) -> str:
    """Read the code back the way a phone camera would, not by trusting the encoder."""
    image = cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
    text, _points, _straight = cv2.QRCodeDetector().detectAndDecode(image)
    return text


class QrTest(unittest.TestCase):
    def test_the_office_address_survives_a_round_trip(self):
        url = lanqr.url_for("192.168.1.141", 8710)
        self.assertEqual("https://192.168.1.141:8710/", url)
        self.assertEqual(url, decode(lanqr.png(url)))

    def test_it_carries_the_scheme_that_phones_drop(self):
        # the failure this replaces: Safari reads a bare host as http:// and the port refuses it
        url = lanqr.url_for("192.168.1.24", 8710)
        scanned = decode(lanqr.png(url))
        self.assertTrue(scanned.startswith("https://"), scanned)
        self.assertIn(":8710/", scanned)

    def test_a_machine_name_works_too(self):
        url = lanqr.url_for("zaid.local", 8710)
        self.assertEqual(url, decode(lanqr.png(url)))

    def test_a_longer_address_still_scans(self):
        url = "https://klim-attendance-workstation.office.local:8710/"
        self.assertEqual(url, decode(lanqr.png(url)))

    def test_the_code_is_a_png_at_a_scannable_size(self):
        raw = lanqr.png(lanqr.url_for("192.168.1.141", 8710))
        self.assertTrue(raw.startswith(b"\x89PNG\r\n\x1a\n"))
        image = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        self.assertGreaterEqual(min(image.shape), 200, "too small for a phone camera")

    def test_nothing_means_no_code(self):
        with self.assertRaises(ValueError):
            lanqr.png("   ")


if __name__ == "__main__":
    unittest.main()
