"""Digital signal processing primitives for ManjuTalk.

Everything here is a small, dependency-light building block:

* :class:`Resonator` / :class:`AntiResonator` — time-varying two-pole
  (Klatt) filters used for formants and for the nasal zero.
* :func:`glottal_source` — a Rosenberg-style glottal-flow-derivative
  source with jitter, shimmer, breathiness and a spectral-tilt control.
* :class:`NoiseShaper` — time-varying band-pass noise, used for
  frication and plosive bursts.
* small helpers for envelopes, smoothing and normalisation.

The implementation favours *musical* control over numerical purity: every
knob (tension, breathiness, jitter, ...) is meant to be exposed to the
voice designer.
"""

from __future__ import annotations

import math
from typing import Optional

import numpy as np
from scipy.signal import lfilter


# --------------------------------------------------------------------------
# Filters
# --------------------------------------------------------------------------
class Resonator:
    """Klatt-style two-pole resonator with block-wise time-varying control.

    ``y[n] = a*x[n] + b*y[n-1] + c*y[n-2]``
    """

    def __init__(self, fs: int) -> None:
        self.fs = fs
        self.zi = np.zeros(2)

    def reset(self) -> None:
        self.zi = np.zeros(2)

    def process(self, x: np.ndarray, f: np.ndarray | float, bw: np.ndarray | float,
                hop: int = 240) -> np.ndarray:
        n = x.size
        y = np.empty(n, dtype=np.float64)
        f_arr = np.broadcast_to(np.asarray(f, dtype=np.float64), (n,))
        bw_arr = np.broadcast_to(np.asarray(bw, dtype=np.float64), (n,))
        for s in range(0, n, hop):
            e = min(s + hop, n)
            fc = float(np.clip(f_arr[s], 40.0, self.fs * 0.47))
            bwc = float(np.clip(bw_arr[s], 15.0, 2000.0))
            r = math.exp(-math.pi * bwc / self.fs)
            theta = 2.0 * math.pi * fc / self.fs
            b = 2.0 * r * math.cos(theta)
            c = -(r * r)
            a = 1.0 - b - c
            y[s:e], self.zi = lfilter([a], [1.0, -b, -c], x[s:e], zi=self.zi)
        return y


class AntiResonator:
    """Two-zero (anti-resonance) filter, used to shape nasal spectra."""

    def __init__(self, fs: int) -> None:
        self.fs = fs

    def process(self, x: np.ndarray, f: float, bw: float) -> np.ndarray:
        fc = float(np.clip(f, 40.0, self.fs * 0.47))
        r = math.exp(-math.pi * bw / self.fs)
        theta = 2.0 * math.pi * fc / self.fs
        b = [1.0, -2.0 * r * math.cos(theta), r * r]
        return lfilter(b, [1.0], x)


class NoiseShaper:
    """Time-varying band-pass noise generator (stateful)."""

    def __init__(self, fs: int, seed: int = 0) -> None:
        self.fs = fs
        self.rng = np.random.default_rng(seed)
        self.zi = np.zeros(2)

    def process(self, centre: np.ndarray, bw: np.ndarray, gain: np.ndarray,
                hop: int = 240) -> np.ndarray:
        n = centre.size
        noise = self.rng.standard_normal(n)
        out = np.empty(n, dtype=np.float64)
        for s in range(0, n, hop):
            e = min(s + hop, n)
            fc = float(np.clip(centre[s], 200.0, self.fs * 0.46))
            bwc = float(np.clip(bw[s], 80.0, 6000.0))
            r = math.exp(-math.pi * bwc / self.fs)
            theta = 2.0 * math.pi * fc / self.fs
            b1 = 2.0 * r * math.cos(theta)
            b2 = -(r * r)
            a0 = 1.0 - b1 - b2
            out[s:e], self.zi = lfilter([a0 * 0.5], [1.0, -b1, -b2], noise[s:e], zi=self.zi)
        return out * gain


# --------------------------------------------------------------------------
# Voiced excitation
# --------------------------------------------------------------------------
def glottal_source(
    f0: np.ndarray,
    fs: int,
    *,
    open_quotient: float = 0.62,
    tension: float = 0.5,
    breath: float = 0.15,
    jitter: float = 0.35,
    shimmer: float = 0.25,
    seed: int = 0,
) -> np.ndarray:
    """Generate a glottal-flow-derivative source.

    Parameters are *style* knobs in ``[0, 1]`` (except ``jitter``/``shimmer``
    which are relative percentages):

    * ``open_quotient``  — fraction of the period the glottis is open.
    * ``tension``        — higher ⇒ brighter, sharper closure.
    * ``breath``         — amount of aspiration mixed with the pulse.
    * ``jitter``/``shimmer`` — period / amplitude perturbation (naturalness).
    """
    rng = np.random.default_rng(seed)
    n = f0.size
    hop = max(1, int(0.002 * fs))

    # --- jitter: low-passed random walk on the period -------------------
    if jitter > 0:
        walk = rng.standard_normal(n // hop + 2)
        walk = _onepole(walk, 0.85)[: walk.size]
        pert = np.repeat(walk, hop)[:n]
        pert = pert / (np.std(pert) + 1e-9)
        f0 = f0 * (1.0 + (jitter * 0.01) * pert)

    # --- instantaneous phase --------------------------------------------
    phase = np.cumsum(f0 / fs)
    phase = np.mod(phase, 1.0)

    oq = float(np.clip(open_quotient + (0.5 - tension) * 0.12, 0.28, 0.85))
    t = phase / oq
    rise = np.clip(t, 0.0, 1.0)
    # Rosenberg flow: cosine rise (40% of open phase), cosine fall (60%).
    flow = np.where(
        t < 1.0,
        np.where(
            t < 0.4,
            0.5 * (1.0 - np.cos(np.pi * rise / 0.4)),
            0.5 * (1.0 + np.cos(np.pi * (rise - 0.4) / 0.6)),
        ),
        0.0,
    )

    # Flow derivative ⇒ excitation.  A tiny pre-emphasis controlled by
    # tension gives sharper glottal closure for "strong" emotions.
    src = np.gradient(flow)
    src = src - float(0.35 + 0.5 * tension) * np.gradient(np.gradient(flow))

    # --- shimmer: slow amplitude perturbation ---------------------------
    if shimmer > 0:
        walk = rng.standard_normal(n // hop + 2)
        walk = _onepole(walk, 0.9)[: walk.size]
        amp = np.repeat(walk, hop)[:n]
        amp = amp / (np.std(amp) + 1e-9)
        src = src * (1.0 + (shimmer * 0.01) * amp)

    # --- spectral tilt (one-pole low-pass) ------------------------------
    cutoff = 900.0 + 5200.0 * float(np.clip(tension, 0.0, 1.0))
    alpha = math.exp(-2.0 * math.pi * cutoff / fs)
    src = lfilter([1.0 - alpha], [1.0, -alpha], src)

    # --- breathiness: aspiration noise mixed in -------------------------
    if breath > 0:
        asp = rng.standard_normal(n)
        asp = lfilter([1.0, -0.9], [1.0], asp)  # gentle high-pass
        src = src + float(breath) * 0.06 * np.std(src) * asp
    return src


# --------------------------------------------------------------------------
# Envelopes & helpers
# --------------------------------------------------------------------------
def _onepole(x: np.ndarray, alpha: float) -> np.ndarray:
    return lfilter([1.0 - alpha], [1.0, -alpha], x)


def smooth_track(values: np.ndarray, fs: int, sigma_ms: float) -> np.ndarray:
    """Gaussian smoothing (seconds-scale) for coarticulation."""
    if sigma_ms <= 0:
        return values
    sigma = max(1.0, (sigma_ms / 1000.0) * fs)
    radius = int(3 * sigma)
    if radius < 1:
        return values
    k = np.exp(-0.5 * (np.arange(-radius, radius + 1) / sigma) ** 2)
    k /= k.sum()
    pad = np.pad(values, radius, mode="edge")
    return np.convolve(pad, k, mode="valid")


def track_from_points(times: np.ndarray, values: np.ndarray, fs: int,
                      total: int) -> np.ndarray:
    """Expand control points (in seconds) onto a per-sample grid."""
    grid = np.arange(total) / fs
    if times.size == 0:
        return np.zeros(total)
    return np.interp(grid, times, values)


def ramp(n: int, attack: int, release: int) -> np.ndarray:
    """Trapezoidal envelope of length *n*."""
    attack = max(1, min(attack, n // 2))
    release = max(1, min(release, n // 2))
    env = np.ones(n)
    env[:attack] = np.linspace(0.0, 1.0, attack)
    env[-release:] = np.linspace(1.0, 0.0, release)
    return env


def normalise(x: np.ndarray, peak: float = 0.89, dc_block: bool = True) -> np.ndarray:
    if dc_block:
        x = lfilter([1.0, -1.0], [1.0, -0.995], x)
    m = float(np.max(np.abs(x))) if x.size else 0.0
    if m > 1e-9:
        x = x / m * peak
    return x


def reverb(x: np.ndarray, fs: int, mix: float = 0.0, decay: float = 0.25) -> np.ndarray:
    """Cheap Schroeder-ish reverb; ``mix == 0`` is a no-op."""
    if mix <= 0:
        return x
    combs = [0.0297, 0.0371, 0.0411, 0.0437]
    out = np.zeros_like(x)
    for i, d in enumerate(combs):
        delay = int(d * fs * (1.0 + 0.07 * i))
        buf = np.zeros_like(x)
        buf[delay:] = x[:-delay] * decay
        out += buf
    out /= len(combs)
    allpass_d = int(0.005 * fs)
    wet = np.zeros_like(out)
    wet[allpass_d:] = out[:-allpass_d]
    return (1.0 - mix) * x + mix * (0.6 * x + 0.4 * wet)


def clamp01(v: float) -> float:
    return float(min(1.0, max(0.0, v)))


__all__ = [
    "Resonator",
    "AntiResonator",
    "NoiseShaper",
    "glottal_source",
    "smooth_track",
    "track_from_points",
    "ramp",
    "normalise",
    "reverb",
    "clamp01",
]
