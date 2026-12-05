"""Functions exposed to the Android JNI bridge.

These are thin wrappers so that the C++ side only ever deals with
plain lists and strings.
"""

from __future__ import annotations

from typing import Any, Dict, List

import numpy as np

from .engine import synthesize
from .text import analyze


def synthesize_flat(
    text: str,
    voice: str = "anzu",
    style: str = "neutral",
    speed: float = 1.0,
    pitch: float = 1.0,
    intonation: float = 1.0,
    volume: float = 1.0,
    seed: int = 0,
) -> List[float]:
    """Synthesize and return a mono float32-shaped list in [-1, 1]."""
    result = synthesize(
        text,
        voice_id=voice,
        style_id=style,
        speed=speed,
        pitch=pitch,
        intonation=intonation,
        volume=volume,
        seed=seed,
        use_dictionary=False,
    )
    audio = np.clip(result.audio, -1.0, 1.0).astype(np.float64)
    return audio.tolist()


def reading(text: str) -> str:
    """Return the hiragana reading (kana passthrough on Android)."""
    return analyze(text, use_dictionary=False).reading


def pitch_curve(text: str, step: float = 0.02) -> List[float]:
    """Sample the planned f0 contour for visualisation."""
    a = analyze(text, use_dictionary=False)
    if not a.moras:
        return []
    # Reuse the desktop planner by calling synthesize without rendering is
    # overkill; the cheap path is to derive it from a plan-only helper.
    from .prosody import plan
    from .voice import get_style, get_voice

    utt = plan(a, get_voice("anzu"), get_style("neutral"))
    if not utt.phones:
        return []
    ts, vs = utt.f0_points
    n = max(2, int(utt.total / step))
    grid = np.arange(n) * step
    return np.interp(grid, ts, vs).round(1).tolist()


def info() -> Dict[str, Any]:
    from . import __version__

    return {"version": __version__, "sample_rate": 24000}


__all__ = ["synthesize_flat", "reading", "pitch_curve", "info"]
