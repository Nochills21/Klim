"""Consent and data minimisation for the external AI observer."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from klim.assistant import consent
from klim.assistant.observer import Observer, _minimise
from klim.core.hub import Hub


class FakeMessages:
    def __init__(self):
        self.sent = []

    def create(self, **kw):
        self.sent.append(kw)
        raise AssertionError("a request was sent without consent")


class ConsentTest(unittest.TestCase):
    def test_nothing_is_sent_without_consent(self):
        hub = Hub()
        fake = FakeMessages()
        obs = Observer(hub, api_key="sk-ant-test", load_saved=False)
        obs._client = type("Client", (), {"beta": type("B", (), {"messages": fake})()})()
        errors = []
        obs.on_error = errors.append
        with mock.patch.object(consent, "granted", return_value=False):
            obs.ask("who is here?")
        self.assertEqual(fake.sent, [], "the observer called the provider without consent")
        self.assertTrue(errors and "NOT CONSENTED" in errors[0])
        self.assertFalse(obs.busy)

    def test_consent_lets_the_request_through(self):
        hub = Hub()
        obs = Observer(hub, api_key="sk-ant-test", load_saved=False)
        called = []

        class FakeThread:
            def __init__(self, target=None, args=(), **kw):
                self.args = args

            def start(self):
                called.append(self.args)

        with mock.patch.object(consent, "granted", return_value=True), \
                mock.patch("klim.assistant.observer.threading.Thread", FakeThread):
            obs.ask("who is here?")
        self.assertTrue(called, "a consented request was not started")
        obs._busy.release()

    def test_no_provider_needs_no_consent(self):
        # An observer with no key never sends anything, so it must not demand consent.
        hub = Hub()
        obs = Observer(hub, api_key=None, load_saved=False)
        self.assertEqual(obs.provider, "none")
        errors = []
        obs.on_error = errors.append
        obs.ask("who is here?")
        self.assertNotIn("NOT CONSENTED", " ".join(errors))

    def test_operator_notes_are_not_transmitted(self):
        cleaned = _minimise({"profile": "P-0001", "operator_notes": "private remark", "sightings": 3})
        self.assertNotIn("operator_notes", cleaned)
        self.assertEqual(cleaned["profile"], "P-0001")
        self.assertEqual(cleaned["sightings"], 3)
        self.assertEqual(_minimise({"people": [{"name": "Ann", "operator_notes": "x"}]}),
                         {"people": [{"name": "Ann"}]})


if __name__ == "__main__":
    unittest.main(verbosity=2)
