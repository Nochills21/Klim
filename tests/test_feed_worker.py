"""A feed whose models cannot start reports it, stops capture and does not die silently.

The tests drive Feed._run directly with stand-in analyser/embedder constructors, so
they cover the start-up path without a camera, a GPU or the real model files.
"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import klim.core.feed as feed_module
from klim.core.feed import Feed
from klim.sources.capture import CaptureStats, Kind, SourceSpec, Status

VIDEO = Path(__file__).parent / "data" / "tracking_synth.mp4"


class FakeCapture:
    def __init__(self):
        self.stats = CaptureStats()
        self.stopped = False

    def stop(self):
        self.stopped = True
        self.stats.status = Status.STOPPED


class FakeAnalyzer:
    def __init__(self, *a, **kw):
        self.provider = "fake"
        self.detector = SimpleNamespace(profile=SimpleNamespace())
        self.closed = False

    def close(self):
        self.closed = True

    def analyze(self, frame, settings):
        raise AssertionError("the worker should not analyse anything in these tests")


def make_feed():
    feed = Feed(SourceSpec(Kind.FILE, str(VIDEO)))
    feed.capture = FakeCapture()
    return feed


def failure(feed):
    return next((e for e in feed.events if e.kind == "worker_failed"), None)


class WorkerStartupTest(unittest.TestCase):
    def test_missing_embedder_model_is_reported_and_capture_stops(self):
        feed = make_feed()
        with mock.patch.object(feed_module, "FaceAnalyzer", FakeAnalyzer), \
                mock.patch.object(feed_module, "make_embedder",
                                  side_effect=FileNotFoundError("models/w600k_r50.onnx is missing")):
            feed._run()
        self.assertIn("FileNotFoundError", feed.worker_error)
        self.assertIn("w600k_r50.onnx", feed.worker_error)
        self.assertEqual(feed.capture.stats.status, Status.FAILED)
        self.assertIn("analysis could not start", feed.capture.stats.error)
        self.assertTrue(feed.capture.stopped, "the capture thread was left running")
        event = failure(feed)
        self.assertIsNotNone(event, "no worker_failed event was emitted")
        self.assertIn("w600k_r50.onnx", event.text)

    def test_a_corrupt_detector_model_is_reported(self):
        feed = make_feed()
        with mock.patch.object(feed_module, "FaceAnalyzer",
                               side_effect=RuntimeError("onnxruntime: invalid protobuf in det_10g.onnx")):
            feed._run()
        self.assertIn("invalid protobuf", feed.worker_error)
        self.assertEqual(feed.capture.stats.status, Status.FAILED)
        self.assertTrue(feed.capture.stopped)

    def test_a_half_built_worker_releases_the_analyser(self):
        feed = make_feed()
        made = {}

        def analyzer():
            made["a"] = FakeAnalyzer()
            return made["a"]

        with mock.patch.object(feed_module, "FaceAnalyzer", side_effect=analyzer), \
                mock.patch.object(feed_module, "make_embedder", side_effect=OSError("bad recogniser")):
            feed._run()
        self.assertTrue(made["a"].closed, "the analyser was left open after the embedder failed")
        self.assertIn("bad recogniser", feed.worker_error)

    def test_a_healthy_start_does_not_report_an_error(self):
        feed = make_feed()
        feed._stop.set()  # so _run returns after start-up instead of looping

        class Embedder:
            profile = SimpleNamespace(reacquire=0.4, display="fake-recogniser")

        with mock.patch.object(feed_module, "FaceAnalyzer", FakeAnalyzer), \
                mock.patch.object(feed_module, "make_embedder", return_value=Embedder()):
            feed._run()
        self.assertEqual(feed.worker_error, "")
        self.assertIsNone(failure(feed))
        self.assertFalse(feed.capture.stopped)
        self.assertEqual(feed.recogniser, "fake-recogniser")


if __name__ == "__main__":
    unittest.main(verbosity=2)
