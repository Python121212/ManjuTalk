"""Symbol handling for the kana-only (embedded) front-end.

The desktop build uses :mod:`manjutalk.text` with *janome* for kanji
readings.  The Android embedding cannot ship janome, so this module
provides the same public surface (``analyze`` → ``TextAnalysis``) while
treating non-kana characters as transparent.  Kanji can be passed
explicitly with the ``{kana}`` symbol or written in kana directly.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List

from .kana import Mora, kana_to_moras, to_hiragana

_SYMBOL_RE = re.compile(r"\[(\d+)\]|\{([^}]*)\}|(//)|(/)|(')|(\|)")


@dataclass
class Segment:
    text: str
    pause_after: float = 0.0
    reset: bool = False


@dataclass
class TextAnalysis:
    raw: str
    reading: str
    moras: List[Mora]
    segments: List[Segment]


def split_symbols(text: str) -> List[Segment]:
    segments: List[Segment] = []
    buf: List[str] = []
    pause = 0.0
    reset = False

    def flush() -> None:
        nonlocal buf, pause, reset
        if buf or pause:
            segments.append(Segment("".join(buf), pause_after=pause, reset=reset))
        buf = []
        pause = 0.0
        reset = False

    pos = 0
    for m in _SYMBOL_RE.finditer(text):
        buf.append(text[pos:m.start()])
        pos = m.end()
        if m.group(1):
            flush()
            segments.append(Segment("", pause_after=int(m.group(1)) * 0.05))
        elif m.group(2) is not None:
            buf.append(m.group(2))
        elif m.group(3):
            flush()
            segments.append(Segment("", pause_after=0.36))
        elif m.group(4):
            flush()
            segments.append(Segment("", pause_after=0.15))
        elif m.group(5):
            flush()
            reset = True
        elif m.group(6):
            flush()
            reset = True
    buf.append(text[pos:])
    flush()
    return segments


def analyze(text: str, *, use_dictionary: bool = True) -> TextAnalysis:
    segments = split_symbols(text)
    moras: List[Mora] = []
    readings: List[str] = []
    for seg in segments:
        if seg.text:
            reading = to_hiragana(seg.text)
            readings.append(re.sub(r"[\^_*~]", "", reading))
            part = kana_to_moras(reading)
        else:
            part = []
        if seg.pause_after:
            if part:
                part[-1].pause_after = max(part[-1].pause_after, seg.pause_after)
            else:
                part = [Mora(kana=" ", phones=["sil"], special=True,
                             pause_after=seg.pause_after)]
        moras.extend(part)
        if seg.reset:
            moras.append(Mora(kana="|", phones=["sil"], special=True, pause_after=0.12))
    return TextAnalysis(raw=text, reading="".join(readings), moras=moras, segments=segments)


def to_reading(text: str) -> str:
    return to_hiragana(text)


__all__ = ["Segment", "TextAnalysis", "analyze", "split_symbols", "to_reading"]
