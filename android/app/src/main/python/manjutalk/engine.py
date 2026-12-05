"""The ManjuTalk synthesis engine.

Pipeline::

    text ──▶ front-end ──▶ prosody plan ──▶ control tracks ──▶ DSP ──▶ wav

* **control tracks** are per-sample f0 / amplitude / formant / noise
  curves derived from the phoneme segments, smoothed for coarticulation.
* **DSP** is a Klatt-style cascade of five resonators fed by our
  Rosenberg glottal source, plus a parallel frication branch and a
  whisper branch (noise driven through the same formants).
* **voice + style** warp every stage: register, range, tempo, formant
  scale, bandwidths, jitter, breath, noise, vibrato, reverb.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

import numpy as np

from .dsp import lfilter

from . import dsp
from . import phonemes as P
from .phonemes import VOWELS
from .prosody import PhoneSeg, Utterance, plan
from .text import analyze
from .voice import Style, VoiceProfile, get_style, get_voice


SR = 24000
HOP = 240  # 10 ms control blocks


# --------------------------------------------------------------------------
# Control tracks
# --------------------------------------------------------------------------
@dataclass
class Tracks:
    f0: np.ndarray
    voiced_env: np.ndarray
    whisper_env: np.ndarray
    noise_centre: np.ndarray
    noise_bw: np.ndarray
    noise_gain: np.ndarray
    formants: np.ndarray   # (5, N)
    bandwidths: np.ndarray  # (5, N)


def _seg_formants(seg: PhoneSeg, utt: Utterance, scale: float):
    desc = P.get(seg.phone)
    if seg.phone in {"sil", "cls"} or not desc.formants:
        return None, None
    f = np.array([x[0] for x in desc.formants], dtype=np.float64) * scale
    b = np.array([x[1] for x in desc.formants], dtype=np.float64)
    return f, b


def build_tracks(
    utt: Utterance,
    voice: VoiceProfile,
    style: Style,
    fs: int = SR,
    *,
    jitter: float = 0.3,
    seed: int = 0,
) -> Tracks:
    if not utt.phones:
        z = np.zeros(0)
        return Tracks(z, z, z, z, z, z, np.zeros((5, 0)), np.zeros((5, 0)))
    total = max(1, int(math.ceil(utt.total * fs)))
    grid = np.arange(total) / fs
    scale = voice.formant_scale * (1.0 - 0.03 * style.roughness)

    # ---- gather control points ---------------------------------------
    ph_f = []   # (time, [f1..f5])
    ph_b = []
    ph_f0 = []
    ph_amp = []
    noise_c, noise_bw, noise_g = [], [], []

    default_f = np.array([500, 1500, 2500, 3500, 4500], dtype=float) * scale
    default_b = np.array([80, 110, 140, 190, 240], dtype=float)
    last_f, last_b = default_f, default_b
    last_f0 = voice.pitch * style.pitch

    for seg in utt.phones:
        mid = 0.5 * (seg.t_start + seg.t_end)
        f, b = _seg_formants(seg, utt, scale)
        if f is not None:
            # nasal zero: widen F1 slightly for a duller spectrum
            if P.get(seg.phone).nasal_zero:
                b = b.copy()
                b[0] *= 2.4
                b[1] *= 1.8
            last_f, last_b = f, b
        ph_f.append((mid, last_f.copy()))
        ph_b.append((mid, last_b.copy()))
        ph_f0.append((seg.t_start, seg.f0_start))
        ph_f0.append((seg.t_end, seg.f0_end))
        ph_amp.append((seg.t_start, seg.amp if seg.voiced else 0.0))
        ph_amp.append((seg.t_end, seg.amp if seg.voiced else 0.0))

        desc = P.get(seg.phone)
        if desc.noise:
            noise_c.append((mid, desc.noise[0]))
            noise_bw.append((mid, desc.noise[1]))
            gain = desc.noise[2] * (1.0 + style.noise)
            noise_g.append((mid, gain))
        else:
            noise_c.append((mid, 2500.0))
            noise_bw.append((mid, 1500.0))
            noise_g.append((mid, 0.0))
        if desc.burst and seg.phone not in {"cls", "sil"}:
            b0 = seg.t_start
            b1 = seg.t_start + desc.burst[0] * 0.8 / max(0.5, style.tempo)
            noise_c += [(b0, desc.burst[1]), (b1, desc.burst[1])]
            noise_bw += [(b0, desc.burst[2]), (b1, desc.burst[2])]
            noise_g += [(b0, desc.burst[3] * (1.0 + style.noise)), (b1, desc.burst[3])]

    def track(points, arr=None):
        pts = sorted(points, key=lambda x: x[0])
        ts = np.array([p[0] for p in pts])
        vs = np.array([p[1] for p in pts]) if arr is None else np.array([arr(p[1]) for p in pts])
        return np.interp(grid, ts, vs)

    # ---- f0 with vibrato + micro-prosody ------------------------------
    f0 = track(ph_f0)
    vt = None
    if style.vibrato > 0 or voice.vibrato > 0:
        depth = (0.10 + 0.55 * style.vibrato) * voice.vibrato
        rate = 5.0 + 1.4 * style.vibrato
        vib = np.sin(2 * np.pi * rate * grid) * depth
        f0 = f0 * (2.0 ** (vib / 12.0))
    f0 = f0 * (1.0 + 0.004 * np.sin(2 * np.pi * 0.6 * grid))
    f0 = np.clip(f0, 60.0, 900.0)

    # ---- amplitude envelope ------------------------------------------
    amp = track(ph_amp)
    # short attack / release on every transition, then smooth
    amp = dsp.smooth_track(amp, fs, 6.0)
    # word-initial glottal onset
    voiced_env = np.clip(amp, 0.0, 1.4) * (1.0 + 0.15 * style.emphasis)

    # ---- devoiced-vowel whisper envelope ------------------------------
    whisper_pts = []
    for seg in utt.phones:
        peak = 0.0
        if seg.devoiced:
            peak = 0.55
        elif not seg.voiced and seg.amp > 0 and seg.phone not in {"sil", "cls"}:
            peak = 0.0
        whisper_pts.append((seg.t_start, peak))
        whisper_pts.append((seg.t_end, peak))
    whisper_env = dsp.smooth_track(track(whisper_pts), fs, 8.0) * 0.5

    # ---- formants: interpolate + coarticulation smoothing -------------
    formants = np.empty((5, total))
    bandwidths = np.empty((5, total))
    for k in range(5):
        fk = track([(t, f[k]) for t, f in ph_f])
        bk = track([(t, b[k]) for t, b in ph_b])
        formants[k] = dsp.smooth_track(fk, fs, 22.0)
        bandwidths[k] = dsp.smooth_track(bk, fs, 22.0) * voice.brightness

    # ---- noise tracks -------------------------------------------------
    n_c = dsp.smooth_track(track(noise_c), fs, 4.0)
    n_bw = dsp.smooth_track(track(noise_bw), fs, 4.0)
    n_g = dsp.smooth_track(track(noise_g), fs, 3.0)

    return Tracks(f0, voiced_env, whisper_env, n_c, n_bw, n_g, formants, bandwidths)


# --------------------------------------------------------------------------
# Synthesis
# --------------------------------------------------------------------------
def render(
    tracks: Tracks,
    voice: VoiceProfile,
    style: Style,
    fs: int = SR,
    *,
    seed: int = 0,
) -> np.ndarray:
    n = tracks.f0.size
    if n == 0:
        return np.zeros(0)

    tension = dsp.clamp01(voice.tension_base + style.tension)
    breath = dsp.clamp01(voice.breathiness + style.breath)
    jitter = voice.jitter * (1.0 + 1.5 * style.roughness)
    shimmer = voice.shimmer * (1.0 + 1.5 * style.roughness)

    src = dsp.glottal_source(
        tracks.f0, fs,
        open_quotient=0.64 - 0.10 * (tension - 0.5),
        tension=tension,
        breath=breath,
        jitter=jitter,
        shimmer=shimmer,
        seed=seed,
    )
    src = src * tracks.voiced_env

    # cascade of five formant resonators
    y = src
    for k in range(5):
        res = dsp.Resonator(fs)
        y = res.process(y, tracks.formants[k], tracks.bandwidths[k], hop=HOP)

    # nasal antiresonance for nasal segments is approximated by the
    # widened F1 bandwidth applied in the track builder.

    # whisper branch: noise driven through the same formants
    rng = np.random.default_rng(seed + 7)
    whisper = lfilter([1.0, -1.0], [1.0], rng.standard_normal(n))[0] * tracks.whisper_env
    wy = whisper
    for k in range(5):
        res = dsp.Resonator(fs)
        wy = res.process(wy, tracks.formants[k], tracks.bandwidths[k], hop=HOP)
    y = y + 0.9 * wy

    # parallel frication branch
    ns = dsp.NoiseShaper(fs, seed=seed + 13)
    fric = ns.process(tracks.noise_centre, tracks.noise_bw, tracks.noise_gain, hop=HOP)
    y = y + fric

    # radiation characteristic (lip + wall) and gentle spectral tilt
    y = np.diff(y, prepend=y[:1])
    y = lfilter([1.0], [1.0, -0.72], y)[0]
    y = lfilter([1.0, -0.35], [1.0], y)[0]  # presence lift

    # level
    y = dsp.normalise(y, peak=0.9)
    y = y * style.gain
    y = dsp.reverb(y, fs, mix=style.reverb, decay=0.22)
    y = dsp.normalise(y, peak=0.92, dc_block=False)
    # short fade in/out to avoid clicks
    fade = min(int(0.006 * fs), n // 4)
    if fade > 0:
        y[:fade] *= np.linspace(0, 1, fade)
        y[-fade:] *= np.linspace(1, 0, fade)
    return y


@dataclass
class Result:
    audio: np.ndarray
    sample_rate: int
    utterance: Utterance
    reading: str
    tracks: Tracks

    @property
    def duration(self) -> float:
        return self.audio.size / self.sample_rate

    def pitch_curve(self, step: float = 0.01) -> dict:
        """Down-sampled f0 / accent / boundary info for visualisation."""
        ts, vs = self.utterance.f0_points
        n = int(self.utterance.total / step) + 1
        grid = np.arange(n) * step
        f0 = np.interp(grid, ts, vs)
        phones = [
            {"t": round(p.t_start, 4), "phone": p.phone}
            for p in self.utterance.phones
        ]
        return {
            "t": np.round(grid, 4).tolist(),
            "f0": np.round(f0, 2).tolist(),
            "phones": phones,
            "nuclei": self.utterance.nuclei,
        }


def synthesize(
    text: str,
    *,
    voice_id: str = "anzu",
    style_id: str = "neutral",
    speed: float = 1.0,
    pitch: float = 1.0,
    volume: float = 1.0,
    intonation: float = 1.0,
    breathiness: Optional[float] = None,
    seed: int = 0,
    use_dictionary: bool = True,
) -> Result:
    """High-level entry point: text in, :class:`Result` out."""
    voice = get_voice(voice_id)
    style = get_style(style_id)

    # user overrides act as extra style layers
    style = _derive(style, pitch=pitch, intonation=intonation,
                    breathiness=breathiness, volume=volume)

    analysis = analyze(text, use_dictionary=use_dictionary)
    utt = plan(analysis, voice, style, speed=speed)
    if not utt.phones:
        return Result(audio=np.zeros(0), sample_rate=SR, utterance=utt,
                      reading=analysis.reading,
                      tracks=build_tracks(utt, voice, style))
    tracks = build_tracks(utt, voice, style, seed=seed)
    audio = render(tracks, voice, style, seed=seed)
    return Result(audio=audio, sample_rate=SR, utterance=utt,
                  reading=analysis.reading, tracks=tracks)


def _derive(style: Style, *, pitch: float, intonation: float,
            breathiness: Optional[float], volume: float) -> Style:
    from dataclasses import replace
    s = replace(style)
    if abs(pitch - 1.0) > 1e-6:
        s.pitch *= pitch
    if abs(intonation - 1.0) > 1e-6:
        s.pitch_range *= intonation
        s.emphasis = dsp.clamp01(s.emphasis + (intonation - 1.0) * 0.4)
    if breathiness is not None:
        s.breath = dsp.clamp01(s.breath + (breathiness - 0.0) * 0.9)
    if abs(volume - 1.0) > 1e-6:
        s.gain *= volume
    return s


def to_wav_bytes(audio: np.ndarray, fs: int = SR) -> bytes:
    import io
    import wave

    pcm = np.clip(audio, -1.0, 1.0)
    pcm = (pcm * 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(fs)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


__all__ = [
    "synthesize",
    "render",
    "build_tracks",
    "Result",
    "Tracks",
    "to_wav_bytes",
    "SR",
]
