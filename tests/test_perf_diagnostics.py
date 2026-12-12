"""Cheap diagnostics: system snapshot, per-feed health, degraded notice."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from klim import perf
from klim.core.feed import Feed
from klim.core.hub import Hub
from klim.inference import runtime
from klim.sources.capture import Kind, SourceSpec


class SystemSnapshotTest(unittest.TestCase):
    def test_snapshot_has_sane_values(self):
        first = perf.system_snapshot()
        for key in ("cpu_pct", "rss_mb", "threads", "cpus", "uptime_s"):
            self.assertIn(key, first)
        self.assertGreaterEqual(first["cpu_pct"], 0.0)
        self.assertGreaterEqual(first["threads"], 1)
        self.assertGreaterEqual(first["uptime_s"], 0)
        second = perf.system_snapshot()
        self.assertGreaterEqual(second["uptime_s"], first["uptime_s"])
        if sys.platform == "win32":
            self.assertGreater(second["rss_mb"], 0.0)

    def test_gpu_error_is_a_string(self):
        self.assertIsInstance(runtime.gpu_error(), str)


class OverviewHealthTest(unittest.TestCase):
    def test_empty_hub_still_reports_system(self):
        o = Hub().overview()
        self.assertIn("system", o)
        self.assertEqual(o["feeds"], [])
        self.assertIn("gpu_error", o["system"])

    def test_diagnostics_carry_no_biometric_or_personal_data(self):
        system = Hub().overview()["system"]
        self.assertEqual(set(system), {"cpu_pct", "rss_mb", "threads", "cpus", "uptime_s", "gpu_error"})
        for value in system.values():
            self.assertNotIsInstance(value, (bytes, list, dict))

    def test_feed_health_is_present(self):
        hub = Hub()
        feed = Feed(SourceSpec(Kind.FILE, ref="synthetic.mp4", name="DIAG-01"))
        hub.add_feed(feed)
        o = hub.overview()
        row = o["feeds"][0]
        for key in ("analysis_fps", "latency_ms", "dropped_frames", "inference", "faults", "worker_error"):
            self.assertIn(key, row)
        status = hub.feed_status("FEED-%02d" % feed.id)[0]
        self.assertIn("faults", status)
        self.assertIn("worker_error", status)
        self.assertEqual(status["faults"], 0)


class DegradedNoticeTest(unittest.TestCase):
    def test_cpu_fallback_is_announced_once(self):
        feed = Feed(SourceSpec(Kind.FILE, ref="synthetic.mp4", name="CPU-01"))
        events = []
        feed.on_event = lambda f, e: events.append(e)
        feed.provider = "CPUExecutionProvider"
        with mock.patch.object(runtime, "gpu_error", return_value="det_10g.onnx: device lost"):
            feed._note_provider()
        self.assertEqual([e.kind for e in events], ["degraded"])
        self.assertIn("CPU", events[0].text)

    def test_no_notice_when_gpu_works(self):
        feed = Feed(SourceSpec(Kind.FILE, ref="synthetic.mp4", name="GPU-01"))
        events = []
        feed.on_event = lambda f, e: events.append(e)
        feed.provider = "DmlExecutionProvider"
        with mock.patch.object(runtime, "gpu_error", return_value=""):
            feed._note_provider()
        self.assertEqual(events, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
