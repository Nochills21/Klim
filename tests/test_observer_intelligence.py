"""The Observer answers from tools, cannot change records, and stays offline safely.

Every provider is a scripted fake. No test contacts Anthropic or OpenRouter.
"""
import json
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from klim.assistant import consent, observer as observer_module
from klim.assistant import openrouter as orr
from klim.assistant.observer import Observer, TOOLS
from klim.core.hub import Hub
from klim.ui.overlay import LAYER_HELP, Layers


class FakeMessages:
    def __init__(self, script):
        self.script = list(script)
        self.calls = []

    def create(self, **kw):
        self.calls.append({**kw, "messages": list(kw["messages"])})
        return self.script.pop(0)


def tool_use(i, name, inp):
    return NS(type="tool_use", id=f"tu_{i}", name=name, input=inp)


def end(text="OK"):
    return NS(stop_reason="end_turn", content=[NS(type="text", text=text)])


class FakeFeed:
    def __init__(self, fid=1):
        self.id = fid
        self.name = f"FEED-{fid:02d}"
        self.calls = []

    def start_tracking(self):
        self.calls.append("start")

    def stop_tracking(self):
        self.calls.append("stop")


class ObserverTestCase(unittest.TestCase):
    def setUp(self):
        self.hub = Hub()
        self.hub.display, self.hub.display_help = Layers(), LAYER_HELP
        self.obs = Observer(self.hub, api_key="sk-ant-test", load_saved=False)
        self.enterContext(mock.patch.object(consent, "granted", return_value=True))

    def ask(self, script, text="what is happening?"):
        fake = FakeMessages(script)
        self.obs._client = NS(beta=NS(messages=fake))
        done, got = threading.Event(), {}
        self.obs.on_reply = lambda h, b: (got.update(head=h, body=b), done.set())
        self.obs.on_error = lambda m: (got.update(error=m), done.set())
        self.obs.ask(text)
        self.assertTrue(done.wait(10), "the observer never answered")
        return fake, got

    def tool_result(self, fake, turn=1, index=0):
        results = fake.calls[turn]["messages"][-1]["content"]
        return results[index]

    def payload(self, fake, turn=1, index=0):
        return json.loads(self.tool_result(fake, turn, index)["content"])


class GroundingTest(ObserverTestCase):
    def test_a_read_only_answer_carries_the_real_tool_result(self):
        watch = self.hub.add_watch("signal_lost", note="door")
        fake, got = self.ask([NS(stop_reason="tool_use", content=[tool_use(1, "list_watches", {})]),
                              end("ONE WATCH")])
        self.assertNotIn("error", got)
        data = self.payload(fake)
        self.assertEqual(data[0]["watch_id"], watch.id)
        self.assertEqual(data[0]["kind"], "signal_lost")
        result = self.tool_result(fake)
        self.assertFalse(result.get("is_error"))

    def test_missing_data_is_empty_not_invented(self):
        fake, _ = self.ask([NS(stop_reason="tool_use", content=[tool_use(1, "get_feed_status", {"feed": None})]),
                            end("NO FEEDS")])
        self.assertEqual(self.payload(fake), [])
        self.assertNotIn("is_error", self.tool_result(fake))

    def test_a_tool_error_is_reported_as_an_error(self):
        fake, _ = self.ask([NS(stop_reason="tool_use",
                               content=[tool_use(1, "get_subject", {"subject": "S99", "feed": None})]),
                            end("NOT FOUND")])
        result = self.tool_result(fake)
        self.assertFalse(result.get("is_error"), "a clean 'not found' is data, not a crash")
        self.assertIn("not found", result["content"])

    def test_an_unknown_tool_is_an_error_result(self):
        fake, _ = self.ask([NS(stop_reason="tool_use", content=[tool_use(1, "drop_database", {})]),
                            end("NO")])
        result = self.tool_result(fake)
        self.assertTrue(result.get("is_error"))
        self.assertIn("unknown tool", result["content"])


class ArgumentTest(ObserverTestCase):
    def test_wrong_type_is_refused_before_execution(self):
        with mock.patch.object(self.obs, "_perform") as perform:
            fake, _ = self.ask([NS(stop_reason="tool_use",
                                   content=[tool_use(1, "set_analysis", {"feed": None, "small_faces": None,
                                                                        "landmarks": None, "threshold": "high"})]),
                                end("BAD")])
            perform.assert_not_called()
        result = self.tool_result(fake)
        self.assertTrue(result.get("is_error"))
        self.assertIn("wrong type", result["content"])

    def test_missing_and_extra_arguments_are_refused(self):
        fake, _ = self.ask([NS(stop_reason="tool_use",
                               content=[tool_use(1, "get_subject", {"feed": None}),
                                        tool_use(2, "get_overview", {"all": True})]),
                            end("BAD")])
        missing = self.tool_result(fake, index=0)
        extra = self.tool_result(fake, index=1)
        self.assertIn("missing argument", missing["content"])
        self.assertIn("unexpected argument", extra["content"])

    def test_a_void_tool_call_is_not_sent_to_the_console(self):
        with mock.patch.object(self.obs, "_perform") as perform:
            fake, _ = self.ask([NS(stop_reason="tool_use",
                                   content=[tool_use(1, "set_tracking", {"feed": "FEED-01", "active": "no"})]),
                                end("BAD")])
            perform.assert_not_called()
        self.assertIn("wrong type", self.tool_result(fake)["content"])


class ConfirmationTest(ObserverTestCase):
    def setUp(self):
        super().setUp()
        self.feed = FakeFeed()
        self.hub.feeds[self.feed.id] = self.feed

    def test_a_consequential_action_waits_for_the_operator(self):
        fake, _ = self.ask([NS(stop_reason="tool_use",
                               content=[tool_use(1, "set_tracking", {"feed": "FEED-01", "active": False})]),
                            end("WAITING")])
        data = self.payload(fake)
        self.assertEqual(data["status"], "not performed")
        self.assertTrue(data["confirmation_required"])
        self.assertEqual(self.feed.calls, [], "tracking stopped without confirmation")
        pending = self.obs.pending_actions()
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["tool"], "set_tracking")

    def test_confirming_runs_the_action_once(self):
        fake, _ = self.ask([NS(stop_reason="tool_use",
                               content=[tool_use(1, "set_tracking", {"feed": "FEED-01", "active": False})]),
                            end("WAITING")])
        pid = self.payload(fake)["pending_confirmation"]
        out = self.obs.confirm(pid)
        self.assertTrue(out["ok"], out)
        self.assertEqual(self.feed.calls, ["stop"])
        again = self.obs.confirm(pid)
        self.assertFalse(again["ok"], "a confirmation could be replayed")
        self.assertEqual(self.feed.calls, ["stop"])

    def test_cancelling_changes_nothing(self):
        fake, _ = self.ask([NS(stop_reason="tool_use",
                               content=[tool_use(1, "set_tracking", {"feed": "FEED-01", "active": False})]),
                            end("WAITING")])
        pid = self.payload(fake)["pending_confirmation"]
        self.assertTrue(self.obs.cancel(pid)["found"])
        self.assertEqual(self.feed.calls, [])
        self.assertEqual(self.obs.pending_actions(), [])

    def test_a_repeated_request_reuses_the_same_pending_action(self):
        self.assertIn("pending_confirmation", self.obs.execute("set_tracking", {"feed": "FEED-01", "active": False}))
        again = self.obs.execute("set_tracking", {"feed": "FEED-01", "active": False})
        self.assertEqual(len(self.obs.pending_actions()), 1)
        self.assertIn("already waiting", again["note"])

    def test_read_only_tools_never_create_a_confirmation(self):
        self.obs.execute("get_time", {})
        self.obs.execute("list_watches", {})
        self.assertEqual(self.obs.pending_actions(), [])

    def test_the_observer_has_no_attendance_or_identity_tool(self):
        names = {t["name"] for t in TOOLS}
        for forbidden in ("punch", "attendance", "book", "enrol", "correct", "delete_person"):
            self.assertNotIn(forbidden, names)
        with self.assertRaises(ValueError):
            self.obs.execute("manual_punch", {"person": "P-0001", "kind": "in"})
        with self.assertRaises(ValueError):
            self.obs.execute("correct_event", {"event": 1})


class CacheAndHistoryTest(ObserverTestCase):
    def test_an_identical_read_call_in_one_turn_is_not_run_twice(self):
        with mock.patch.object(self.obs, "_perform", wraps=self.obs._perform) as perform:
            fake, _ = self.ask([NS(stop_reason="tool_use",
                                   content=[tool_use(1, "get_overview", {}), tool_use(2, "get_overview", {})]),
                                end("SAME")])
            self.assertEqual(perform.call_count, 1, "the same read tool ran twice in one turn")
        first = json.loads(self.tool_result(fake, index=0)["content"])
        second = json.loads(self.tool_result(fake, index=1)["content"])
        self.assertEqual(second["previous_result"], first)
        self.assertTrue(second["cached"])

    def test_get_time_is_never_cached(self):
        with mock.patch.object(self.obs, "_perform", wraps=self.obs._perform) as perform:
            self.ask([NS(stop_reason="tool_use",
                         content=[tool_use(1, "get_time", {}), tool_use(2, "get_time", {})]),
                      end("NOW")])
            self.assertEqual(perform.call_count, 2)

    def test_history_is_bounded(self):
        with mock.patch.object(observer_module, "HISTORY_TURNS", 3):
            for i in range(7):
                self.ask([end(f"REPLY {i}")], text=f"question {i}")
        questions = [m["content"] for m in self.obs.history if m["role"] == "user"]
        self.assertLessEqual(len(questions), 3)
        self.assertEqual(questions[-1], "question 6")
        self.assertNotIn("question 0", questions)

    def test_reset_clears_history_cache_and_pending(self):
        self.obs.execute("set_tracking", {"feed": "FEED-01", "active": False})
        self.ask([end("HI")], text="hello")
        self.obs.reset()
        self.assertEqual(self.obs.history, [])
        self.assertEqual(self.obs.pending_actions(), [])


class ProviderFailureTest(ObserverTestCase):
    def test_a_timeout_is_reported_plainly(self):
        import anthropic

        class Boom:
            def create(self, **kw):
                raise anthropic.APITimeoutError(request=NS())
        self.obs._client = NS(beta=NS(messages=Boom()))
        done, got = threading.Event(), {}
        self.obs.on_error = lambda m: (got.update(error=m), done.set())
        self.obs.on_reply = lambda h, b: done.set()
        self.obs.ask("hello")
        self.assertTrue(done.wait(10))
        self.assertIn("TIMED OUT", got["error"])
        self.assertEqual(self.obs.history, [], "a failed turn was left in history")

    def test_offline_is_explicit_and_makes_no_request(self):
        offline = Observer(self.hub, load_saved=False)
        errors = []
        offline.on_error = errors.append
        offline.ask("who is here?")
        self.assertTrue(errors)
        self.assertIn("OFFLINE", errors[0])
        self.assertEqual(offline.status()["label"], "NO KEY")
        self.assertFalse(offline.status()["online"])

    def test_openrouter_retries_a_server_error_once(self):
        obs = self.make_or()
        replies = [orr.OpenRouterError(503, "unavailable"),
                   {"choices": [{"message": {"content": "ONLINE", "tool_calls": []}}], "usage": {"cost": 0}}]
        calls = []

        def post(key, body, timeout=90):
            calls.append(timeout)
            item = replies.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        with mock.patch.object(orr, "post", post), mock.patch.object(observer_module.time, "sleep"):
            done, got = threading.Event(), {}
            obs.on_reply = lambda h, b: (got.update(head=h), done.set())
            obs.on_error = lambda m: (got.update(error=m), done.set())
            obs.ask("status")
            self.assertTrue(done.wait(10))
        self.assertEqual(len(calls), 2)
        self.assertEqual(got["head"], "ONLINE")

    def test_openrouter_does_not_retry_a_rejected_key(self):
        obs = self.make_or()
        calls = []

        def post(key, body, timeout=90):
            calls.append(1)
            raise orr.OpenRouterError(401, "bad key")
        with mock.patch.object(orr, "post", post):
            done, got = threading.Event(), {}
            obs.on_reply = lambda h, b: done.set()
            obs.on_error = lambda m: (got.update(error=m), done.set())
            obs.ask("status")
            self.assertTrue(done.wait(10))
        self.assertEqual(len(calls), 1)
        self.assertIn("KEY REJECTED", got["error"])

    def make_or(self):
        obs = Observer(self.hub, load_saved=False)
        obs.or_key = "sk-or-test"
        return obs


if __name__ == "__main__":
    unittest.main(verbosity=2)
