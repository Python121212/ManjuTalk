import numpy as np
import pytest

from manjutalk import dsp


def _reference_lfilter(b, a, x):
    """Naive, independent implementation used as ground truth."""
    b = np.asarray(b, dtype=float)
    a = np.asarray(a, dtype=float)
    y = np.zeros_like(x, dtype=float)
    for n in range(x.size):
        acc = 0.0
        for j, bj in enumerate(b):
            if n - j >= 0:
                acc += bj * x[n - j]
        for j in range(1, len(a)):
            if n - j >= 0:
                acc -= a[j] * y[n - j]
        y[n] = acc
    return y


CASES = [
    ([0.1], [1.0, -0.995]),
    ([0.7], [1.0, -0.3]),
    ([0.5, 0.2], [1.0, -0.9]),
    ([0.1], [1.0, -1.7, 0.72]),
    ([1.0], [1.0, -0.72]),
    ([0.5, 0.5], [1.0, 0.0]),
    ([0.01], [1.0, -0.9999]),
    ([0.0, 1.0], [1.0, -0.995]),
    ([1.0, -0.35], [1.0]),
    ([0.5, 0.2, 0.1], [1.0, -0.9]),
]


@pytest.mark.parametrize("b,a", CASES)
def test_lfilter_matches_reference(b, a):
    rng = np.random.default_rng(1)
    x = rng.standard_normal(600)
    y, _ = dsp.lfilter(b, a, x)
    ref = _reference_lfilter(b, a, x)
    assert np.allclose(y, ref, atol=1e-9)


def test_state_continuity_matches_block_processing():
    rng = np.random.default_rng(2)
    x = rng.standard_normal(2000)
    b, a = [0.02], [1.0, -0.97]
    whole, _ = dsp.lfilter(b, a, x)
    head, zi = dsp.lfilter(b, a, x[:1000])
    tail, _ = dsp.lfilter(b, a, x[1000:], zi=zi)
    assert np.allclose(whole, np.concatenate([head, tail]), atol=1e-8)


def test_resonator_peak_frequency():
    """A resonator must boost its centre frequency."""
    fs = 24000
    res = dsp.Resonator(fs)
    impulse = np.zeros(fs)
    impulse[0] = 1.0
    y = res.process(impulse, 1500.0, 80.0)
    spec = np.abs(np.fft.rfft(y))
    freqs = np.fft.rfftfreq(y.size, 1 / fs)
    peak = freqs[np.argmax(spec)]
    assert abs(peak - 1500) < 60


def test_smooth_track_preserves_level():
    rng = np.random.default_rng(3)
    x = 1.0 + 0.2 * rng.standard_normal(8000)
    y = dsp.smooth_track(x, 24000, 4.0)
    assert y.shape == x.shape
    # the DC level survives the smoothing (edges included)
    assert abs(np.mean(y) - np.mean(x)) < 0.02
    # smoothing must reduce high-frequency energy
    assert np.std(np.diff(y)) < np.std(np.diff(x))


def test_normalise_peak():
    x = np.linspace(-3.0, 3.0, 1000)
    y = dsp.normalise(x, peak=0.5)
    assert abs(np.max(np.abs(y)) - 0.5) < 1e-6
