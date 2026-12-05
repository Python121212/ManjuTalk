"""Phoneme inventory for the ManjuTalk engine.

Everything the synthesizer knows about a single phoneme lives here: its
articulatory *locus* (formant targets in Hz + bandwidths), whether it is
voiced, how loud it is, what kind of noise it produces and how long it
lasts by default.

Numbers are tuned for a neutral adult voice at a 24 kHz sample rate and
are then scaled at synthesis time by the voice profile (formant scale,
pitch) and the emotion style (tension, breathiness).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional, Tuple

Formants = Tuple[Tuple[float, float], ...]  # ((freq, bandwidth), ...)


@dataclass(frozen=True)
class Phoneme:
    """Articulatory description of one phoneme."""

    kind: str
    """One of: vowel, nasal, liquid, glide, fricative, plosive,
    affricate, silence."""

    dur: float = 0.05
    """Default duration in seconds at speed 1.0."""

    voiced: bool = False
    formants: Formants = ()
    """Formant targets (F1..F5) used as the articulatory locus."""

    amp: float = 1.0
    noise: Tuple[float, float, float] = ()
    """(centre Hz, bandwidth Hz, gain) of the frication noise band."""

    burst: Tuple[float, float, float, float] = ()
    """(duration s, centre Hz, bandwidth Hz, gain) of a plosive burst."""

    closure: float = 0.0
    """Silence (or low buzz for voiced stops) before the burst."""

    nasal_zero: bool = False
    """Apply an antiresonance-like attenuation around 800 Hz."""

    locus: Optional[str] = None
    """Optional phoneme whose formants should be used as the locus."""


# --------------------------------------------------------------------------
# Vowel targets: Japanese five-vowel system, neutral adult voice.
# (F1, F2, F3, F4, F5) with bandwidths chosen for a natural spectral tilt.
# --------------------------------------------------------------------------
VOWEL_FORMANTS: Dict[str, Formants] = {
    "a": ((800, 90), (1200, 100), (2500, 130), (3500, 180), (4500, 240)),
    "i": ((300, 70), (2300, 110), (3000, 140), (3600, 190), (4500, 250)),
    "u": ((350, 70), (1350, 100), (2400, 130), (3400, 180), (4400, 240)),
    "e": ((500, 80), (1900, 110), (2600, 140), (3500, 190), (4400, 250)),
    "o": ((500, 80), (850, 100), (2400, 130), (3300, 180), (4300, 240)),
}

VOWELS = frozenset(VOWEL_FORMANTS)

# Consonant loci: where the formants sit during the consonant.  They are
# slightly "coloured" by the neighbouring vowel via coarticulation
# smoothing inside the synthesizer.
_K_VELAR: Formants = ((300, 90), (1800, 130), (2600, 160), (3400, 200), (4400, 250))
_T_ALV: Formants = ((300, 90), (1750, 130), (2650, 160), (3450, 200), (4450, 250))
_P_LAB: Formants = ((300, 90), (900, 110), (2200, 150), (3300, 190), (4300, 240))
_S_ALV: Formants = ((350, 90), (1700, 130), (2650, 160), (3450, 200), (4450, 250))
_SH_PAL: Formants = ((350, 90), (2000, 140), (2700, 160), (3500, 200), (4500, 250))
_NAS_N: Formants = ((250, 90), (1500, 140), (2500, 170), (3400, 210), (4400, 260))
_NAS_M: Formants = ((250, 90), (1000, 120), (2300, 160), (3300, 200), (4300, 250))
_NAS_NG: Formants = ((250, 90), (1200, 130), (2400, 160), (3300, 200), (4300, 250))
_R_FLAP: Formants = ((400, 90), (1350, 120), (2450, 160), (3400, 200), (4400, 250))

PHONEMES: Dict[str, Phoneme] = {}

# --- vowels ---------------------------------------------------------------
for _v, _f in VOWEL_FORMANTS.items():
    PHONEMES[_v] = Phoneme(
        kind="vowel", dur=0.11, voiced=True, formants=_f, amp=1.0, noise=(2500.0, 900.0, 0.0)
    )

# --- nasals ---------------------------------------------------------------
PHONEMES["n"] = Phoneme(
    kind="nasal", dur=0.055, voiced=True, formants=_NAS_N, amp=0.55, nasal_zero=True
)
PHONEMES["m"] = Phoneme(
    kind="nasal", dur=0.060, voiced=True, formants=_NAS_M, amp=0.55, nasal_zero=True
)
PHONEMES["N"] = Phoneme(  # ん / moraic nasal
    kind="nasal", dur=0.095, voiced=True, formants=_NAS_NG, amp=0.55, nasal_zero=True
)
PHONEMES["ng"] = Phoneme(
    kind="nasal", dur=0.055, voiced=True, formants=_NAS_NG, amp=0.55, nasal_zero=True
)

# --- liquids / glides -----------------------------------------------------
PHONEMES["r"] = Phoneme(kind="liquid", dur=0.030, voiced=True, formants=_R_FLAP, amp=0.85)
PHONEMES["y"] = Phoneme(
    kind="glide", dur=0.050, voiced=True, formants=VOWEL_FORMANTS["i"], amp=0.85
)
PHONEMES["w"] = Phoneme(
    kind="glide", dur=0.050, voiced=True, formants=VOWEL_FORMANTS["u"], amp=0.85
)

# --- plosives -------------------------------------------------------------
PHONEMES["k"] = Phoneme(
    kind="plosive", dur=0.055, formants=_K_VELAR, amp=0.7,
    closure=0.030, burst=(0.014, 2400.0, 900.0, 0.55), noise=(2200.0, 1600.0, 0.18),
)
PHONEMES["t"] = Phoneme(
    kind="plosive", dur=0.050, formants=_T_ALV, amp=0.7,
    closure=0.026, burst=(0.013, 4200.0, 1600.0, 0.55), noise=(3800.0, 2000.0, 0.16),
)
PHONEMES["p"] = Phoneme(
    kind="plosive", dur=0.050, formants=_P_LAB, amp=0.7,
    closure=0.028, burst=(0.012, 1200.0, 800.0, 0.50), noise=(1500.0, 1800.0, 0.14),
)
PHONEMES["g"] = Phoneme(
    kind="plosive", dur=0.050, voiced=True, formants=_K_VELAR, amp=0.7,
    closure=0.022, burst=(0.012, 2000.0, 900.0, 0.30), noise=(2000.0, 1500.0, 0.08),
)
PHONEMES["d"] = Phoneme(
    kind="plosive", dur=0.048, voiced=True, formants=_T_ALV, amp=0.7,
    closure=0.020, burst=(0.011, 3600.0, 1500.0, 0.30), noise=(3400.0, 1800.0, 0.08),
)
PHONEMES["b"] = Phoneme(
    kind="plosive", dur=0.048, voiced=True, formants=_P_LAB, amp=0.7,
    closure=0.020, burst=(0.011, 1100.0, 700.0, 0.28), noise=(1400.0, 1600.0, 0.07),
)

# --- affricates -----------------------------------------------------------
PHONEMES["ts"] = Phoneme(
    kind="affricate", dur=0.090, formants=_T_ALV, amp=0.7,
    closure=0.026, burst=(0.014, 4500.0, 1800.0, 0.50), noise=(4800.0, 2400.0, 0.30),
)
PHONEMES["ch"] = Phoneme(
    kind="affricate", dur=0.090, formants=_SH_PAL, amp=0.7,
    closure=0.026, burst=(0.014, 3000.0, 1200.0, 0.45), noise=(3200.0, 1800.0, 0.30),
)
PHONEMES["j"] = Phoneme(
    kind="affricate", dur=0.080, voiced=True, formants=_SH_PAL, amp=0.7,
    closure=0.020, burst=(0.012, 2800.0, 1200.0, 0.25), noise=(3000.0, 1700.0, 0.16),
)

# --- fricatives -----------------------------------------------------------
PHONEMES["s"] = Phoneme(
    kind="fricative", dur=0.085, formants=_S_ALV, amp=0.6, noise=(5600.0, 3000.0, 0.40)
)
PHONEMES["sh"] = Phoneme(
    kind="fricative", dur=0.090, formants=_SH_PAL, amp=0.6, noise=(3400.0, 1800.0, 0.40)
)
PHONEMES["f"] = Phoneme(
    kind="fricative", dur=0.070, formants=_P_LAB, amp=0.6, noise=(2200.0, 2600.0, 0.22)
)
PHONEMES["h"] = Phoneme(
    kind="fricative", dur=0.055, formants=_P_LAB, amp=0.6, noise=(1800.0, 2800.0, 0.16)
)
PHONEMES["z"] = Phoneme(
    kind="fricative", dur=0.075, voiced=True, formants=_S_ALV, amp=0.6,
    noise=(5200.0, 2800.0, 0.22),
)
PHONEMES["v"] = Phoneme(
    kind="fricative", dur=0.070, voiced=True, formants=_P_LAB, amp=0.6,
    noise=(2000.0, 2400.0, 0.16),
)

# --- special --------------------------------------------------------------
PHONEMES["Q"] = Phoneme(kind="plosive", dur=0.070, closure=0.070, amp=0.0)
PHONEMES["sil"] = Phoneme(kind="silence", dur=0.10, amp=0.0)


# Aliases used by the kana mapper.
ALIASES = {
    "dz": "z",
    "dj": "j",
    "kw": "k",
    "gw": "g",
}


def get(name: str) -> Phoneme:
    """Return the phoneme description for *name* (falls back to silence)."""
    name = ALIASES.get(name, name)
    return PHONEMES.get(name, PHONEMES["sil"])


def vowel_formants(v: str) -> Formants:
    return VOWEL_FORMANTS.get(v, VOWEL_FORMANTS["a"])


__all__ = [
    "Phoneme",
    "PHONEMES",
    "VOWELS",
    "VOWEL_FORMANTS",
    "vowel_formants",
    "get",
]
