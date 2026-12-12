"""Is the face in view a live person, or a picture of one?

A printout or a still on a phone screen holds perfectly still. Once rigid motion
is taken out, its landmark shape is identical from frame to frame. A live face
never is: breathing, expression and micro-saccades move the mesh by a fraction
of a percent of the face size between frames, and people blink.

So each frame's landmarks are centred, scaled by their own RMS, and aligned to
the previous frame by the best-fit 2D similarity (translation, rotation, scale).
What survives that alignment is the evidence. Waving a printout, or turning it,
moves the whole shape as one rigid body and leaves no residual.

The check is deliberately only about *stillness*. What it cannot catch is
listed on `Liveness`; the short version is replay video, masks, and a genuine
photo held against a window with real motion behind it.
"""
from __future__ import annotations

import math
import threading
from collections import deque
from dataclasses import dataclass

import numpy as np


@dataclass
class LivenessSettings:
    """Knobs for the stillness check.

    `motion` is a mean per-frame residual as a fraction of the face size (the
    landmarks are scaled so the shape's RMS radius is 1), so it does not change
    with distance from the camera.

    The default comes from measuring a real JPEG through the real analyser
    (.verify/pad_measure.py; tests/test_liveness.py pins the numbers): identical
    frames give 0.000, a 1px hand tremor 0.008, a 5-degree tilt per frame 0.018.
    0.03 sits above every printout case measured, hand tremor included. A blink
    is accepted on its own because a photo cannot blink at all.
    """
    enabled: bool = True
    window: float = 4.0        # seconds of history that count as evidence
    min_span: float = 1.0      # how long the face must have been watched
    min_frames: int = 6        # distinct frames of evidence
    motion: float = 0.025      # mean aligned residual, fraction of face size
    blink_counts: bool = True  # one blink is evidence on its own
    blink_at: float = 0.45     # blendshape value that counts as a blink
    forget_after: float = 30.0  # drop a track that has not been seen for this long


def _template(face) -> np.ndarray | None:
    """The face's landmark shape, centred and scaled to unit RMS radius."""
    mesh = getattr(face, "mesh", None)
    if mesh is None:
        return None
    pts = np.asarray(mesh, np.float64)
    if pts.ndim != 2 or len(pts) < 8:
        return None
    pts = pts[:, :2] - pts[:, :2].mean(axis=0)
    scale = math.sqrt(float((pts ** 2).sum()) / len(pts))
    if not np.isfinite(scale) or scale <= 1e-9:
        return None
    z = pts[:, 0] + 1j * pts[:, 1]
    return z / scale


def _residual(prev: np.ndarray, cur: np.ndarray) -> float:
    """Mean distance left after the best rotation+scale that maps prev onto cur.

    Both shapes are already centred and unit-scaled, so this number is a
    fraction of the face size and independent of where the face is on screen.
    """
    den = float((prev * prev.conj()).real.sum())
    if den <= 1e-12:
        return 1.0
    factor = complex((cur * prev.conj()).sum() / den)
    if not np.isfinite(factor.real) or not np.isfinite(factor.imag) or abs(factor) < 1e-9:
        return 1.0
    return float(np.abs(cur - factor * prev).mean())


def blinked(face, at: float = 0.45) -> bool:
    """True for the frames where the eyes are closing.

    Uses the blendshapes when the analyser produced them and falls back to the
    eyelid ratio. A photo never blinks, so one blink is enough evidence on its
    own; the caller counts transitions, not frames.
    """
    blend = getattr(face, "blend", None) or {}
    left = blend.get("eyeBlinkLeft")
    right = blend.get("eyeBlinkRight")
    if left is not None and right is not None:
        return min(float(left), float(right)) >= at
    eyes = getattr(face, "eye_open", None)
    if eyes is not None:
        return min(float(eyes[0]), float(eyes[1])) <= 0.12
    return False


class Liveness:
    """Per-subject presentation-attack check.

    Feed it the same face every frame with `observe(...)`, then ask
    `verdict(...)` before booking anything. Holds no images: only a short
    history of landmark shapes per track, so it costs a few microseconds a
    frame.

    CAN catch
      * a photograph or a still shown on a screen, held or waved or tilted
      * the same photo shown at another distance or angle
      * a frame frozen on a monitor (a paused video is a still)

    CANNOT catch
      * a replayed video of the person, or a mask/3D model: these move
      * a photo printed on something that itself moves (paper in the wind, a
        flexing screen) - though the face inside it does not
      * a person who stands perfectly still for the whole window and does not
        blink, who is denied rather than admitted
      * an install with the landmark mesh turned off: it reports `unchecked`,
        and the attendance gate now fails closed - the face is not booked and
        the operator is told why. Normal tracking and face memory still work.
    """

    def __init__(self, settings: LivenessSettings | None = None):
        self.settings = settings or LivenessSettings()
        self._samples: dict[object, deque] = {}
        self._lock = threading.Lock()
        self._last_trim = 0.0

    def observe(self, key, face, now: float) -> None:
        s = self.settings
        if not s.enabled:
            return
        z = _template(face)
        sample = (float(now), z, blinked(face, s.blink_at) if s.blink_counts else False)
        with self._lock:
            hist = self._samples.get(key)
            if hist is None:
                hist = self._samples[key] = deque(maxlen=600)
            hist.append(sample)
            if now - self._last_trim > s.forget_after:
                self._last_trim = float(now)
                self._trim(float(now))

    def _trim(self, now: float) -> None:
        for key in [k for k, h in self._samples.items() if not h or now - h[-1][0] > self.settings.forget_after]:
            self._samples.pop(key, None)

    def forget(self, key) -> None:
        with self._lock:
            self._samples.pop(key, None)

    def forget_prefix(self, prefix) -> None:
        """Drop every key whose first element is `prefix`, for a feed's old sessions."""
        with self._lock:
            for key in [k for k in self._samples
                        if isinstance(k, tuple) and len(k) > 1 and k[0] == prefix]:
                self._samples.pop(key, None)

    def verdict(self, key, now: float) -> dict:
        """`live` is what the gate acts on; `why` says which way it went."""
        s = self.settings
        if not s.enabled:
            return {"live": True, "why": "check disabled", "frames": 0, "span": 0.0,
                    "motion": 0.0, "blinks": 0, "unchecked": False}

        with self._lock:
            hist = list(self._samples.get(key, ()))
        window = [(t, z, b) for (t, z, b) in hist if now - t <= s.window and t <= now]

        shapes = [(t, z) for (t, z, _b) in window if z is not None]
        residuals = [_residual(a[1], b[1]) for a, b in zip(shapes, shapes[1:])]
        motion = float(np.mean(residuals)) if residuals else 0.0

        blinks = 0
        was = False
        for (_t, _z, b) in window:
            if b and not was:
                blinks += 1
            was = b

        frames = len(window)
        span = (window[-1][0] - window[0][0]) if len(window) > 1 else 0.0
        out = {"live": False, "why": "warming up", "frames": frames, "span": span,
               "motion": motion, "blinks": blinks, "unchecked": False}

        if not shapes:
            out["why"] = "no landmarks to judge (mesh off or face too small)"
            out["unchecked"] = True
            return out
        if frames < s.min_frames or span < s.min_span:
            return out
        if s.blink_counts and blinks >= 1:
            out.update(live=True, why="blinked")
            return out
        if motion >= s.motion:
            out.update(live=True, why="moved like a face")
            return out
        out["why"] = "still: no movement and no blink, looks like a picture"
        return out
