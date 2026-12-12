"""The measured match threshold: set once, kept in the book, live at once, survives a restart."""
import shutil
import tempfile
import unittest
from pathlib import Path

from klim.memory.store import MemoryStore


class ThresholdTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix="klim-threshold-"))
        self.addCleanup(shutil.rmtree, self.folder, True)

    def open_store(self):
        mem = MemoryStore(self.folder)
        self.addCleanup(mem.db.close)
        return mem

    def test_the_recogniser_default_until_one_is_set(self):
        mem = self.open_store()
        self.assertEqual(mem.th.match, 0.40, "the shipped KlimFaces default changed")

    def test_setting_one_applies_at_once_and_is_kept(self):
        mem = self.open_store()
        applied = mem.set_match_threshold(0.55)
        self.assertEqual(applied, 0.55)
        self.assertEqual(mem.th.match, 0.55, "the running gate did not see the new value")
        stored = mem.db.execute(
            "SELECT value FROM meta WHERE key='match_threshold'").fetchone()[0]
        self.assertAlmostEqual(float(stored), 0.55)
        reopened = self.open_store()
        self.assertEqual(reopened.th.match, 0.55, "a restart lost the measured value")

    def test_a_string_value_is_accepted(self):
        mem = self.open_store()
        self.assertEqual(mem.set_match_threshold("0.61"), 0.61)

    def test_values_outside_the_range_are_refused(self):
        mem = self.open_store()
        for bad in (-0.1, 1.4, "banana", "", None):
            self.assertIsNone(mem.set_match_threshold(bad), bad)
            self.assertEqual(mem.th.match, 0.40, "a refused value moved the threshold")
        self.assertIsNone(mem.db.execute(
            "SELECT value FROM meta WHERE key='match_threshold'").fetchone())

    def test_a_corrupt_stored_value_is_ignored(self):
        mem = self.open_store()
        mem.db.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('match_threshold', 'banana')")
        mem.db.close()
        reopened = self.open_store()
        self.assertEqual(reopened.th.match, 0.40)


if __name__ == "__main__":
    unittest.main()
