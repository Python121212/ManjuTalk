"""
合成結果の分析ツール（品質確認用）。

* フォルマント推定（LPC）
* F0 トラック（自己相関）
* スペクトログラム／波形／F0 の可視化
"""

from __future__ import annotations

import wave

import numpy as np


def read_wav(path: str) -> tuple[np.ndarray, int]:
    with wave.open(path, "rb") as w:
        sr = w.getframerate()
        n = w.getnframes()
        ch = w.getnchannels()
        raw = w.readframes(n)
    x = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    return x, sr


def f0_track(x: np.ndarray, sr: int, fmin: float = 60.0, fmax: float = 500.0,
             win_ms: float = 40.0, hop_ms: float = 5.0,
             threshold: float = 0.18) -> tuple[np.ndarray, np.ndarray]:
    """
    YIN 法による F0 推定（固定長窓版）。

    d(tau) = Σ_{j=0}^{W-1} (x_j - x_{j+tau})^2   （W は tau に依存しない）
    を累積平均で正規化した CMNDF の「最初の谷」を採用する。
    自己相関の素朴なピーク選択より 1 オクターブ誤りが少ない。
    """
    win = int(sr * win_ms / 1000)
    hop = int(sr * hop_ms / 1000)
    lo, hi = max(2, int(sr / fmax)), int(sr / fmin)
    W = win - hi                     # 固定比較長
    if W <= 16:
        return np.array([]), np.array([])

    out_t, out_f = [], []
    for s in range(0, len(x) - win, hop):
        seg = x[s:s + win].astype(np.float64)
        seg = seg - seg.mean()
        if np.sqrt((seg ** 2).mean()) < 3e-3:
            out_t.append((s + win / 2) / sr)
            out_f.append(0.0)
            continue

        a = seg[:W]
        d = np.zeros(hi + 1)
        for tau in range(1, hi + 1):
            b = seg[tau:tau + W]
            d[tau] = np.dot(a - b, a - b)

        cmndf = np.ones_like(d)
        acc = 0.0
        for tau in range(1, hi + 1):
            acc += d[tau]
            cmndf[tau] = d[tau] * tau / acc if acc > 0 else 1.0

        lag = -1
        tau = lo
        while tau < hi:
            if cmndf[tau] < threshold:
                while tau + 1 < hi and cmndf[tau + 1] < cmndf[tau]:
                    tau += 1
                lag = tau
                break
            tau += 1
        if lag < 0:
            mi = lo + int(np.argmin(cmndf[lo:hi]))
            lag = mi if cmndf[mi] < 0.35 else -1

        out_t.append((s + win / 2) / sr)
        out_f.append(sr / lag if lag > 0 else 0.0)

    return np.array(out_t), np.array(out_f)


def lpc(x: np.ndarray, order: int = 12) -> np.ndarray:
    """自己相関法（Levinson-Durbin）。"""
    x = np.asarray(x, dtype=np.float64)
    r = np.correlate(x, x, mode="full")[len(x) - 1:len(x) + order]
    a = np.zeros(order + 1)
    a[0] = 1.0
    e = r[0]
    if e <= 0:
        return a
    for i in range(1, order + 1):
        k = -(r[i] + np.dot(a[1:i], r[i - 1:0:-1])) / e
        a_new = a.copy()
        for j in range(1, i):
            a_new[j] = a[j] + k * a[i - j]
        a_new[i] = k
        a = a_new
        e *= (1 - k * k)
        if e <= 0:
            break
    return a


def formants_from_lpc(a: np.ndarray, sr: int, n: int = 4) -> list[float]:
    roots = np.roots(a)
    roots = roots[np.imag(roots) > 0]
    freqs = np.angle(roots) * sr / (2 * np.pi)
    bws = -np.log(np.abs(roots)) * sr / np.pi
    idx = np.argsort(freqs)
    freqs, bws = freqs[idx], bws[idx]
    keep = [(f, b) for f, b in zip(freqs, bws) if 90 < f < sr / 2 - 100 and b < 700]
    return [float(f) for f, _ in keep[:n]]


def analyze_vowels(x: np.ndarray, sr: int, hop_ms: float = 10.0) -> list[tuple[float, list[float]]]:
    hop = int(sr * hop_ms / 1000)
    win = hop * 3
    res = []
    for s in range(0, len(x) - win, hop):
        seg = x[s:s + win] * np.hanning(win)
        if np.sqrt((seg ** 2).mean()) < 0.01:
            continue
        a = lpc(seg, 12)
        res.append(((s + win / 2) / sr, formants_from_lpc(a, sr, 3)))
    return res


def plot(path: str, out_png: str, title: str = "") -> str:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    x, sr = read_wav(path)
    t, f0 = f0_track(x, sr)
    fms = analyze_vowels(x, sr)
    times = [t for t, _ in fms]

    fig, ax = plt.subplots(3, 1, figsize=(10, 8), sharex=True,
                           gridspec_kw={"height_ratios": [1.2, 1.6, 1.0]})

    ax[0].plot(np.arange(len(x)) / sr, x, linewidth=0.6)
    ax[0].set_ylabel("waveform")
    ax[0].set_title(title or path)

    ax[1].specgram(x, NFFT=512, Fs=sr, noverlap=384, cmap="magma")
    ax[1].set_ylim(0, 5500)
    ax[1].set_ylabel("Hz")

    ax[2].plot(t, f0, ".", markersize=2, color="tab:blue", label="F0")
    if times:
        fa = np.array([f[0] if len(f) > 0 else np.nan for _, f in fms])
        fb = np.array([f[1] if len(f) > 1 else np.nan for _, f in fms])
        ax[2].plot(times, fa, "--", linewidth=0.8, color="tab:green", label="F1")
        ax[2].plot(times, fb, "--", linewidth=0.8, color="tab:orange", label="F2")
    ax[2].set_ylabel("Hz")
    ax[2].set_xlabel("time [s]")
    ax[2].legend(loc="upper right", fontsize=7)
    ax[2].set_ylim(0, 3200)

    fig.tight_layout()
    fig.savefig(out_png, dpi=110)
    plt.close(fig)
    return out_png


def summarize(path: str) -> dict:
    x, sr = read_wav(path)
    t, f0 = f0_track(x, sr)
    v = f0[f0 > 0]
    dur = len(x) / sr
    # スペクトル重心（明るさ）
    spec = np.abs(np.fft.rfft(x))
    freqs = np.fft.rfftfreq(len(x), 1 / sr)
    centroid = float((spec * freqs).sum() / (spec.sum() + 1e-9))
    return {
        "duration_s": round(dur, 3),
        "f0_mean_hz": round(float(v.mean()), 1) if len(v) else 0.0,
        "f0_std_hz": round(float(v.std()), 1) if len(v) else 0.0,
        "f0_min": round(float(v.min()), 1) if len(v) else 0.0,
        "f0_max": round(float(v.max()), 1) if len(v) else 0.0,
        "voiced_ratio": round(float((f0 > 0).mean()), 3),
        "spectral_centroid_hz": round(centroid, 1),
        "rms": round(float(np.sqrt((x ** 2).mean())), 4),
        "clipped_ratio": round(float((np.abs(x) > 0.99).mean()), 5),
    }
