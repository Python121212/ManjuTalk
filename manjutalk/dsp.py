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


# --------------------------------------------------------------------------
# Filtering (pure NumPy — no scipy, so the same code runs on Android)
# --------------------------------------------------------------------------
#
# ``lfilter`` equivalent for an IIR filter.  The inner loops run in plain
# Python, which is fine for the short blocks (≤ 240 samples) used here: the
# synthesis engine renders ~10 s of audio in well under a second.


def lfilter(b, a, x: np.ndarray, zi: Optional[np.ndarray] = None):
    """Direct-form II transposed IIR filter for 1-D real signals.

    Mirrors ``scipy.signal.lfilter`` closely enough for this project:
    ``b`` (numerator) and ``a`` (denominator) are 1-D coefficients with
    ``a[0] == 1`` (normalised here if needed).
    """
    b = np.asarray(b, dtype=np.float64)
    a = np.asarray(a, dtype=np.float64)
    x = np.asarray(x, dtype=np.float64)
    if a[0] != 1.0:
        b = b / a[0]
        a = a / a[0]
    nb = b.size
    na = a.size
    n = x.size
    m = max(nb, na) - 1
    state = np.zeros(m) if zi is None else np.array(zi, dtype=np.float64).copy()

    # --- fast paths -----------------------------------------------------
    # Pure feed-forward filters do not need any state at all.
    if na == 1:
        y = b[0] * x
        for j in range(1, nb):
            y[j:] += b[j] * x[:-j]
        return y, state

    # One-pole denominator with up to two feed-forward taps: closed form via
    # cumulative sums, so no per-sample Python loop.
    if na == 2:
        b0 = float(b[0])
        b1 = float(b[1]) if nb > 1 else 0.0
        b2 = float(b[2]) if nb > 2 else 0.0
        a1 = float(a[1])
        p = -a1
        y = np.empty(n)
        # ``yi`` is the DF2T accumulator *before* sample 0:
        #   y[k] = b0*x[k] + s[k]
        #   s[k+1] = b1*x[k] + b2*x[k-1] - a1*y[k]
        # Solving the recurrence gives  s[k+1] = p^(k+1) * (s0 + Σ_{m<=k} d[m]/p^(m+1))
        # so the closed form starts from s0, not from y[-1].
        s0 = float(state[0]) if m >= 1 else 0.0
        prev = s0
        if abs(p) < 1e-12:
            # denominator is a pure delay-free gain: behave like a plain FIR
            y = b0 * x
            if nb > 1:
                y[1:] += b1 * x[:-1]
            if nb > 2:
                y[2:] += b2 * x[:-2]
            return y, np.zeros(1)
        # d[k] = b1*x[k] + b2*x[k-1] - a1*b0*x[k]
        drive = (b1 - a1 * b0) * x
        if b2:
            drive = drive.copy()
            drive[1:] += b2 * x[:-1]
        logp = abs(math.log(abs(p))) if abs(p) not in (0.0, 1.0) else 0.0
        chunk = n if logp < 1e-9 else max(8, int(20.0 / logp))
        for s0 in range(0, n, chunk):
            e0 = min(s0 + chunk, n)
            seg = drive[s0:e0]
            k = np.arange(seg.size)
            inv = np.power(1.0 / p, k + 1)
            cs = np.concatenate([[0.0], np.cumsum(seg * inv)])   # cs[i] = sum_{m<i}
            p_pow = np.power(p, np.arange(seg.size + 1))
            s_next = p_pow[1:] * (prev + cs[1:])   # s[k+1] for k in the chunk
            y[s0:e0] = b0 * x[s0:e0] + s_next - drive[s0:e0] + (p_pow[1:] - p_pow[1:]) * 0
            # y[k] = b0*x[k] + s[k]; s[k] = p^k*(prev + Σ_{m<k} d[m]/p^(m+1))
            s_k = np.concatenate([[prev], s_next[:-1]])
            y[s0:e0] = b0 * x[s0:e0] + s_k
            prev = float(s_next[-1])
        return y, np.array([prev])

    # Generic path: direct-form II transposed on plain Python floats.
    # (Local scalars are much faster than NumPy indexing in CPython, which
    # matters because this runs once per sample per resonator.)
    y = np.empty(n)
    bb = [float(v) for v in np.concatenate([b, np.zeros(m + 1 - nb)])]
    aa = [float(v) for v in np.concatenate([a, np.zeros(m + 1 - na)])]
    st = [float(v) for v in state]
    xs = x.tolist()
    ys = [0.0] * n
    if m == 2:
        b0, b1, b2 = bb[0], bb[1], bb[2]
        a1, a2 = aa[1], aa[2]
        s0, s1 = st[0], st[1]
        for i in range(n):
            xi = xs[i]
            yi = b0 * xi + s0
            ys[i] = yi
            s0 = b1 * xi + s1 - a1 * yi
            s1 = b2 * xi - a2 * yi
        st[0], st[1] = s0, s1
    elif m == 1:
        b0, b1 = bb[0], bb[1]
        a1 = aa[1]
        s0 = st[0]
        for i in range(n):
            xi = xs[i]
            yi = b0 * xi + s0
            ys[i] = yi
            s0 = b1 * xi - a1 * yi
        st[0] = s0
    else:
        for i in range(n):
            xi = xs[i]
            yi = bb[0] * xi + st[0]
            ys[i] = yi
            for j in range(m - 1):
                st[j] = bb[j + 1] * xi + st[j + 1] - aa[j + 1] * yi
            st[m - 1] = bb[m] * xi - aa[m] * yi
    return np.asarray(ys), np.asarray(st)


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

    def process(self, x: np.ndarray, f, bw, hop: int = 240) -> np.ndarray:
        n = x.size
        y = np.empty(n, dtype=np.float64)
        f_arr = np.broadcast_to(np.asarray(f, dtype=np.float64), (n,))
        bw_arr = np.broadcast_to(np.asarray(bw, dtype=np.float64), (n,))
        for s0 in range(0, n, hop):
            e0 = min(s0 + hop, n)
            fc = float(np.clip(f_arr[s0], 40.0, self.fs * 0.47))
            bwc = float(np.clip(bw_arr[s0], 15.0, 2000.0))
            r = math.exp(-math.pi * bwc / self.fs)
            theta = 2.0 * math.pi * fc / self.fs
            b = 2.0 * r * math.cos(theta)
            c = -(r * r)
            a = 1.0 - b - c
            y[s0:e0], self.zi = lfilter([a], [1.0, -b, -c], x[s0:e0], zi=self.zi)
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
        return lfilter(b, [1.0], x)[0]


class NoiseShaper:
    """Time-varying band-pass noise generator (stateful)."""

    def __init__(self, fs: int, seed: int = 0) -> None:
        self.fs = fs
        self.rng = np.random.default_rng(seed)
        self.zi = np.zeros(2)

    def process(self, centre, bw, gain, hop: int = 240) -> np.ndarray:
        n = centre.size
        noise = self.rng.standard_normal(n)
        out = np.empty(n, dtype=np.float64)
        for s0 in range(0, n, hop):
            e0 = min(s0 + hop, n)
            fc = float(np.clip(centre[s0], 200.0, self.fs * 0.46))
            bwc = float(np.clip(bw[s0], 80.0, 6000.0))
            r = math.exp(-math.pi * bwc / self.fs)
            theta = 2.0 * math.pi * fc / self.fs
            b1 = 2.0 * r * math.cos(theta)
            b2 = -(r * r)
            a0 = 1.0 - b1 - b2
            out[s0:e0], self.zi = lfilter([a0 * 0.5], [1.0, -b1, -b2], noise[s0:e0], zi=self.zi)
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
    src = lfilter([1.0 - alpha], [1.0, -alpha], src)[0]

    # --- breathiness: aspiration noise mixed in -------------------------
    if breath > 0:
        asp = rng.standard_normal(n)
        asp = lfilter([1.0, -0.9], [1.0], asp)[0]  # gentle high-pass
        src = src + float(breath) * 0.06 * np.std(src) * asp
    return src


# --------------------------------------------------------------------------
# Envelopes & helpers
# --------------------------------------------------------------------------
def _onepole(x: np.ndarray, alpha: float) -> np.ndarray:
    return lfilter([1.0 - alpha], [1.0, -alpha], x)[0]


def smooth_track(values: np.ndarray, fs: int, sigma_ms: float) -> np.ndarray:
    """Gaussian smoothing (seconds-scale) for coarticulation.

    Implemented as two passes of a one-pole filter (≈ Gaussian response,
    O(n) and scipy-free) whose time constant is derived from *sigma_ms*.
    """
    if sigma_ms <= 0 or values.size < 4:
        return values
    sigma = max(1.0, (sigma_ms / 1000.0) * fs)
    radius = int(min(values.size - 1, 3.5 * sigma))
    if radius < 1:
        return values
    k = np.exp(-0.5 * (np.arange(-radius, radius + 1) / sigma) ** 2)
    k /= k.sum()
    # FFT convolution (numpy only) with edge padding for stability
    pad = radius
    padded = np.pad(values, pad, mode="edge")
    nfft = 1 << int(np.ceil(np.log2(padded.size + k.size)))
    out = np.fft.irfft(np.fft.rfft(padded, nfft) * np.fft.rfft(k, nfft), nfft)
    start = (k.size - 1) // 2
    return out[start:start + values.size]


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
        x = lfilter([1.0, -1.0], [1.0, -0.995], x)[0]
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
