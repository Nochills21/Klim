"""Measure the Observer's context size, duplicate tool calls and local tool latency.

The provider is a scripted fake, so this makes no network request and costs nothing.
Run: .venv/Scripts/python.exe tools/observer_bench.py
"""
import json
import statistics
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from klim.assistant import consent, observer as observer_module
from klim.assistant.observer import Observer, SYSTEM, TOOLS
from klim.core.hub import Hub
from klim.ui.overlay import LAYER_HELP, Layers


class FakeMessages:
    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []

    def create(self, **kw):
        self.requests.append(json.loads(json.dumps(kw["messages"], default=str)))
        return self.replies.pop(0)


def end(text="OK"):
    return NS(stop_reason="end_turn", content=[NS(type="text", text=text)])


def tool_use(i, name, inp):
    return NS(type="tool_use", id=f"tu_{i}", name=name, input=inp)


def run_conversation(turns, turns_kept, extra_first=()):
    hub = Hub()
    hub.display, hub.display_help = Layers(), LAYER_HELP
    obs = Observer(hub, api_key="sk-ant-test", load_saved=False)
    replies = []
    first = list(extra_first) + [end("ONE")]
    replies.append(NS(stop_reason="tool_use", content=first) if extra_first else end("ONE"))
    replies.extend(end(f"REPLY {i}") for i in range(turns - 1))
    fake = FakeMessages(replies)
    obs._client = NS(beta=NS(messages=fake))
    sizes = []
    with mock.patch.object(consent, "granted", return_value=True), \
            mock.patch.object(observer_module, "HISTORY_TURNS", turns_kept):
        for i in range(turns):
            done = threading.Event()
            obs.on_reply = lambda h, b: done.set()
            obs.on_error = lambda m: done.set()
            obs.ask(f"question {i}")
            if not done.wait(10):
                raise RuntimeError("observer did not answer")
            body = {"system": SYSTEM, "tools": TOOLS, "messages": fake.requests[-1]}
            sizes.append(len(json.dumps(body, default=str)))
    return obs, sizes


def main():
    out = {}
    system_chars = len(SYSTEM)
    tools_chars = len(json.dumps(TOOLS, default=str))
    out["prompt"] = {"system_chars": system_chars, "tool_schema_chars": tools_chars,
                     "tool_count": len(TOOLS)}

    _, untrimmed = run_conversation(12, turns_kept=40)
    trimmed_obs, trimmed = run_conversation(12, turns_kept=4)
    out["context"] = {
        "turns": 12,
        "untrimmed_first_chars": untrimmed[0], "untrimmed_last_chars": untrimmed[-1],
        "untrimmed_growth_pct": round(100 * (untrimmed[-1] / untrimmed[0] - 1), 1),
        "trimmed_first_chars": trimmed[0], "trimmed_last_chars": trimmed[-1],
        "trimmed_growth_pct": round(100 * (trimmed[-1] / trimmed[0] - 1), 1),
        "history_messages_after_12": len(trimmed_obs.history),
    }

    hub = Hub()
    hub.display, hub.display_help = Layers(), LAYER_HELP
    obs = Observer(hub, api_key="sk-ant-test", load_saved=False)
    calls = {"n": 0}
    real = obs._perform

    def counted(name, args):
        calls["n"] += 1
        return real(name, args)
    obs._perform = counted
    obs.execute("get_overview", {})
    obs.execute("get_overview", {})
    first, second = calls["n"], obs.execute("get_overview", {})
    out["duplicate_reads"] = {"executed_for_three_identical_calls": first,
                              "third_call_served_from_cache": bool(second.get("cached"))}

    fresh = Observer(hub, api_key="sk-ant-test", load_saved=False)
    samples = 2000
    start = time.perf_counter()
    for _ in range(samples):
        fresh.execute("get_time", {})
    per_call_ms = (time.perf_counter() - start) * 1000 / samples
    out["local_tool_latency_ms"] = {"mean": round(per_call_ms, 4), "samples": samples,
                                    "note": "one local get_time call, no network"}
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
