"""ManjuTalk — a from-scratch Japanese speech synthesizer.

Design goals
------------
* **Own synthesis core**: a source–filter (Klatt-style) formant synthesizer
  implemented with NumPy only (no SciPy, so the same code runs on Android).
* **VOICEVOX-flavoured expression**: character voice profiles plus
  emotion styles that reshape pitch range, tempo, timbre and breathiness.
* **AquesTalk-flavoured control**: a compact symbol layer
  (accent nucleus, pauses, devoicing, phrase boundaries) on top of plain text.

The package is intentionally free of any proprietary data.
"""

from __future__ import annotations

__version__ = "0.1.0"

__all__ = ["__version__"]
