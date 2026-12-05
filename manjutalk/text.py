"""Text front-end: Japanese text → decorated mora sequence.

Two input modes are supported and can be mixed:

1. **Kanji / kana text** — tokenised with *janome* and converted to
   katakana readings, with particle fixes (は→わ, を→お, へ→え).
2. **AquesTalk-style control symbols** written inline:

   ==================  ==================================================
   ``^``               accent nucleus placed *after* the preceding mora
   ``_``               force devoicing of the preceding vowel
   ``'``               accent-phrase boundary
   ``/``               short pause (0.15 s)
   ``//`` or ``。``    long pause (0.35 s)
   ``*``               emphasise the preceding mora
   ``~``               lengthen the preceding mora slightly
   ``[n]``             insert a silence of *n* × 50 ms
   ``{...}``           force kana reading of the enclosed text
   ``|``               block boundary — resets the accent phrase
   ==================  ==================================================

Deviations from the original AquesTalk notation are labelled in the docs.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional, Sequence

from .kana import Mora, kana_to_moras, is_kana, to_hiragana

try:  # janome is optional at import time
    from janome.tokenizer import Tokenizer
except Exception:  # pragma: no cover - environment without janome
    Tokenizer = None  # type: ignore


_TOKENIZER = None


def _tokenizer():
    global _TOKENIZER
    if _TOKENIZER is None and Tokenizer is not None:
        _TOKENIZER = Tokenizer()
    return _TOKENIZER


# --------------------------------------------------------------------------
# Symbol preprocessing
# --------------------------------------------------------------------------
@dataclass
class Segment:
    """A readable chunk of text plus its boundary metadata."""

    text: str
    pause_after: float = 0.0
    reset: bool = False


_SYMBOL_RE = re.compile(r"\[(\d+)\]|\{([^}]*)\}|(//)|(/)|(')|(\|)|(\^)|(_)|(\*)|(~)")


def split_symbols(text: str) -> List[Segment]:
    """Split control symbols out of *text* into :class:`Segment` objects.

    The symbols are kept as inline markers inside each segment's text so
    that :func:`kana.kana_to_moras` can attach them to the right mora.
    """
    segments: List[Segment] = []
    buf: List[str] = []
    pause: float = 0.0
    reset = False

    def flush() -> None:
        nonlocal buf, pause, reset
        if buf:
            segments.append(Segment("".join(buf), pause_after=pause, reset=reset))
        elif pause:
            segments.append(Segment("", pause_after=pause, reset=reset))
        buf = []
        pause = 0.0
        reset = False

    pos = 0
    for m in _SYMBOL_RE.finditer(text):
        buf.append(text[pos:m.start()])
        pos = m.end()
        if m.group(1):                      # [n] silence
            flush()
            segments.append(Segment("", pause_after=int(m.group(1)) * 0.05))
        elif m.group(2) is not None:        # {kana}
            buf.append(m.group(2))
        elif m.group(3):                    # //
            flush()
            segments.append(Segment("", pause_after=0.36))
        elif m.group(4):                    # /
            flush()
            segments.append(Segment("", pause_after=0.15))
        elif m.group(5):                    # '
            pause = max(pause, 0.0)
            reset = True
        elif m.group(6):                    # |
            flush()
            segments.append(Segment("", pause_after=0.0, reset=True))
        else:                               # ^ _ * ~
            buf.append(m.group(0))
    buf.append(text[pos:])
    if buf:
        segments.append(Segment("".join(buf), pause_after=pause, reset=reset))
    # trailing silence is honoured via the last segment
    return [s for s in segments if s.text or s.pause_after > 0]


# --------------------------------------------------------------------------
# Kanji → reading
# --------------------------------------------------------------------------
_PARTICLE_READING = {"は": "わ", "を": "お", "へ": "え"}

# Fixed expressions whose trailing は is pronounced "wa".
_EXCEPTIONS = {"こんにちは": "こんにちわ", "こんばんは": "こんばんわ"}


def _reading_of(surface: str, pos: str, reading: str) -> str:
    """Convert a janome token to a hiragana reading."""
    if reading and reading != "*":
        hira = to_hiragana(reading)
    else:
        hira = to_hiragana(surface)
    # topic / object / direction particles
    if pos.startswith("助詞") and surface in _PARTICLE_READING:
        return _PARTICLE_READING[surface]
    # long vowel mark for ー in katakana loanwords is already a symbol
    return hira


def to_reading(text: str) -> str:
    """Convert mixed Japanese text to a hiragana reading string."""
    tk = _tokenizer()
    if tk is None:
        return to_hiragana(text)
    out: List[str] = []
    for tok in tk.tokenize(text):
        surface = tok.surface
        if surface.strip() == "":
            out.append(surface)
            continue
        pos = tok.part_of_speech.split(",")[0]
        if pos in {"記号", "空白"}:
            out.append(surface)
            continue
        out.append(_reading_of(surface, tok.part_of_speech, tok.reading))
    return "".join(out)


# --------------------------------------------------------------------------
# Utterance model
# --------------------------------------------------------------------------
@dataclass
class Morae:
    moras: List[Mora] = field(default_factory=list)

    def append(self, other: Sequence[Mora]) -> None:
        self.moras.extend(other)


@dataclass
class TextAnalysis:
    raw: str
    reading: str
    moras: List[Mora]
    segments: List[Segment]


def analyze(text: str, *, use_dictionary: bool = True) -> TextAnalysis:
    """Run the full front-end for *text*."""
    segments = split_symbols(text)
    all_moras: List[Mora] = []
    readings: List[str] = []

    for seg in segments:
        if seg.text:
            chunk = seg.text
            for k, v in _EXCEPTIONS.items():
                chunk = chunk.replace(k, v)
            # split kana-only parts from the rest for the dictionary step
            reading = _reading_mixed(chunk, use_dictionary)
            readings.append(reading)
            moras = kana_to_moras(reading)
        else:
            moras = []
        if seg.pause_after and moras:
            moras[-1].pause_after = max(moras[-1].pause_after, seg.pause_after)
        elif seg.pause_after:
            moras = [Mora(kana=" ", phones=["sil"], special=True, pause_after=seg.pause_after)]
        all_moras.extend(moras)
        if seg.reset:
            all_moras.append(Mora(kana="|", phones=["sil"], special=True, pause_after=0.12))

    display_reading = re.sub(r"[\^_*~]", "", "".join(readings))
    for k, v in _EXCEPTIONS.items():
        display_reading = display_reading.replace(k, v)
    return TextAnalysis(raw=text, reading=display_reading, moras=all_moras, segments=segments)


def _reading_mixed(chunk: str, use_dictionary: bool) -> str:
    """Convert a text chunk to hiragana, keeping control symbols in place."""
    parts = re.split(r"([\^_*~])", chunk)
    out: List[str] = []
    for part in parts:
        if not part:
            continue
        if part in "^_*~":
            out.append(part)
        elif use_dictionary:
            out.append(to_reading(part))
        else:
            out.append(to_hiragana(part))
    return "".join(out)


def synthesize_reading(text: str) -> str:
    """Convenience: return the hiragana reading for *text*."""
    return analyze(text).reading


__all__ = ["analyze", "TextAnalysis", "Segment", "to_reading", "synthesize_reading"]
