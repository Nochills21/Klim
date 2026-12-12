"""Explicit consent before anything goes to an external AI provider.

The observer is optional. When a key is configured, every question and every tool
result the model needs is sent to Anthropic or OpenRouter. That is real personal
data leaving this computer, so it waits for the operator to read the disclosure
and say yes. The answer is stored with the other credentials, protected by DPAPI.

No consent is needed when no provider is configured: nothing leaves the machine.
"""
from __future__ import annotations

from . import keys

DISCLOSURE = (
    "EXTERNAL AI DISCLOSURE - when you use the observer, this PC sends your question, "
    "the system prompt and the tool results the model asks for to the chosen provider "
    "(Anthropic or OpenRouter). Tool results can include employee names or profile labels "
    "you set, shift and punch times, camera source names, match scores and counts. They "
    "do not include images, face descriptors, landmark meshes or thumbnails. Provider "
    "handling is governed by that provider's policy. No consent is needed while no API "
    "key is set: nothing leaves this PC."
)


def granted() -> bool:
    return bool(keys.load().get("assistant_consent"))


def grant() -> None:
    keys.save("assistant_consent", "1")


def revoke() -> None:
    keys.save("assistant_consent", None)
