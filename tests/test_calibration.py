"""The threshold calibration: pairs, FAR/FRR, the choice, and reading a book."""
import sys
import tempfile
import time
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from klim.memory.store import MemoryStore
from tools.calibrate_threshold import (CalibrationError, choose_for_target, equal_error,
                                       exemplars_from, rates, score_matrix, summarise, sweep)


def clusters(people: int = 3, each: int = 6, dim: int = 16, spread: float = 0.05, seed: int = 0):
    """Orthogonal centres with tight noise: a clean book, where the answer is known."""
    rng = np.random.default_rng(seed)
    centres = np.eye(people, dim)
    vectors, ids = [], []
    for p in range(people):
        for _ in range(each):
            v = centres[p] + rng.normal(0.0, spread, dim)
            vectors.append(v / np.linalg.norm(v))
            ids.append(p)
    return np.array(vectors), np.array(ids)


class PairTest(unittest.TestCase):
    def test_every_probe_gets_a_genuine_and_an_impostor_score(self):
        vectors, ids = clusters(people=3, each=6)
        genuine, impostor = score_matrix(vectors, ids)
        self.assertEqual(len(genuine), 18)
        self.assertEqual(len(impostor), 18)
        self.assertTrue(np.isfinite(genuine).all())
        self.assertTrue(np.isfinite(impostor).all())

    def test_a_probe_is_not_compared_with_itself(self):
        v = np.array([[1.0, 0.0], [0.6, 0.8], [0.0, 1.0]])
        ids = np.array([1, 1, 2])
        genuine, impostor = score_matrix(v, ids)
        self.assertLess(genuine[0], 1.0, "the probe scored 1.0 against itself")
        self.assertAlmostEqual(genuine[0], 0.6, places=6)

    def test_a_single_person_has_no_impostors(self):
        vectors, ids = clusters(people=1, each=4)
        genuine, impostor = score_matrix(vectors, ids)
        self.assertTrue(np.isnan(impostor).all())
        self.assertTrue(np.isfinite(genuine).all())

    def test_one_view_per_person_has_no_genuine_scores(self):
        vectors, ids = clusters(people=3, each=1)
        genuine, _impostor = score_matrix(vectors, ids)
        self.assertTrue(np.isnan(genuine).all())

    def test_clean_clusters_separate_completely(self):
        vectors, ids = clusters(people=4, each=5, spread=0.03)
        genuine, impostor = score_matrix(vectors, ids)
        self.assertGreater(np.nanmin(genuine), np.nanmax(impostor))


class RateTest(unittest.TestCase):
    def test_rates_count_the_right_side(self):
        genuine = np.array([0.9, 0.8, 0.2, np.nan])
        impostor = np.array([0.1, 0.7, 0.3, np.nan])
        row = rates(genuine, impostor, 0.5)
        self.assertEqual(row["genuine_probes"], 3)
        self.assertEqual(row["impostor_probes"], 3)
        self.assertEqual(row["false_accepts"], 1)
        self.assertEqual(row["false_rejects"], 1)
        self.assertAlmostEqual(row["far"], 1 / 3)
        self.assertAlmostEqual(row["frr"], 1 / 3)

    def test_sweep_endpoints(self):
        genuine, impostor = score_matrix(*clusters())
        # cosine can be negative, so the everything-accepted floor is below zero
        low, mid, high = sweep(genuine, impostor, [-1.0, 0.0, 0.999])
        self.assertAlmostEqual(low["far"], 1.0)
        self.assertEqual(low["frr"], 0)
        self.assertLessEqual(mid["far"], 1.0)
        self.assertEqual(high["far"], 0.0)
        self.assertAlmostEqual(high["frr"], 1.0)

    def test_equal_error_sits_between_the_classes(self):
        vectors, ids = clusters(people=3, each=6, spread=0.6, seed=4)
        genuine, impostor = score_matrix(vectors, ids)
        eer = equal_error(genuine, impostor)
        self.assertGreater(eer["eer"], 0.0)
        self.assertLessEqual(eer["eer"], 1.0)
        # rates are quantised by the number of probes, so they meet within one probe step
        step = 1.0 / min(len(genuine), len(impostor))
        self.assertLessEqual(abs(eer["far"] - eer["frr"]), step + 1e-9, eer)

    def test_a_clean_gap_puts_the_pick_between_the_two_classes(self):
        vectors, ids = clusters(people=3, each=8, spread=0.05, seed=7)
        genuine, impostor = score_matrix(vectors, ids)
        pick = choose_for_target(genuine, impostor, 0.0)
        self.assertTrue(pick["ok"], pick)
        self.assertLessEqual(pick["far"], 0.0)
        self.assertGreater(pick["threshold"], np.nanmax(impostor))
        self.assertLess(pick["threshold"], np.nanmin(genuine))
        self.assertAlmostEqual(pick["threshold"],
                               (np.nanmax(impostor) + np.nanmin(genuine)) / 2, places=6)

    def test_an_overlapping_book_gets_the_lowest_threshold_that_meets_the_target(self):
        vectors, ids = clusters(people=3, each=8, spread=0.8, seed=11)
        genuine, impostor = score_matrix(vectors, ids)
        pick = choose_for_target(genuine, impostor, 0.9)
        self.assertTrue(pick["ok"], pick)
        self.assertLessEqual(pick["far"], 0.9)
        self.assertIn("lowest", pick["method"])

    def test_a_target_nothing_meets_is_reported_not_faked(self):
        genuine = np.array([0.9, 0.9])
        impostor = np.array([1.0, 1.0])   # nothing, not even 1.0, rejects these
        pick = choose_for_target(genuine, impostor, 0.0)
        self.assertFalse(pick["ok"])
        self.assertAlmostEqual(pick["best_possible_far"], 1.0)

    def test_summary_percentiles(self):
        s = summarise(np.array([0.1, 0.2, 0.3, 0.4, 0.5]))
        self.assertEqual(s["n"], 5)
        self.assertAlmostEqual(s["p50"], 0.3)
        self.assertAlmostEqual(s["p0"], 0.1)


class BookTest(unittest.TestCase):
    def test_reads_exemplars_and_ignores_nothing_usable(self):
        with tempfile.TemporaryDirectory() as tmp:
            mem = MemoryStore(Path(tmp))
            rng = np.random.default_rng(3)
            t = time.time()
            for _ in range(2):
                v = rng.normal(size=mem.th.dim).astype(np.float32)
                v /= np.linalg.norm(v)
                mem.create_person([(v, 0.0, 1.0)], None, 0.0, t)
            mem.db.close()
            vectors, people = exemplars_from(Path(tmp) / "memory.db")
            self.assertEqual(vectors.shape[0], 2)
            self.assertEqual(len(set(people.tolist())), 2)
            self.assertEqual(vectors.shape[1], mem.th.dim)

    def test_a_missing_book_is_a_clean_error(self):
        with self.assertRaises(CalibrationError):
            exemplars_from(Path(tempfile.gettempdir()) / "klim-no-such-book.db")


if __name__ == "__main__":
    unittest.main()
