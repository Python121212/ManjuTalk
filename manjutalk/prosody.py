"""Prosody: accent phrases, pitch contours and segment durations.

The model blends two traditions:

* **AquesTalk-style compactness** — the accent nucleus is a single
  position inside an accent phrase; symbols (``^``, ``'``, ``|``) can
  place it manually and an automatic estimator fills the gaps.
* **VOICEVOX-style expression** — the voice profile and the emotion
  style shift the whole register, the pitch *range*, the tempo and the
  amount of final lengthening, so one text can be delivered happy, angry,
  whispered and so on.

The output is a list of :class:`PhoneSeg` objects in seconds; the engine
turns them into per-sample f0 / power / formant tracks.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Optional, Sequence

from . import phonemes as P
from .kana import Mora
from .text import TextAnalysis


SEMITONE = 2.0 ** (1.0 / 12.0)

# Global shortening of the phoneme table: Japanese runs at roughly
# 7–8 morae per second at normal speed.  Tuned by ear/measurement.
DURATION_SCALE = 0.80


def st_to_hz(base: float, semitones: float) -> float:
    return base * (2.0 ** (semitones / 12.0))


@dataclass
class PhoneSeg:
    phone: str
    t_start: float
    t_end: float
    f0_start: float
    f0_end: float
    amp: float
    voiced: bool
    devoiced: bool = False
    mora_idx: int = -1
    accent_hi: bool = False
    accent_drop: bool = False

    @property
    def dur(self) -> float:
        return self.t_end - self.t_start


@dataclass
class Utterance:
    phones: List[PhoneSeg]
    total: float
    accent_phrases: List[List[int]] = field(default_factory=list)
    nuclei: List[int] = field(default_factory=list)

    @property
    def f0_points(self) -> tuple[list[float], list[float]]:
        ts: list[float] = [0.0]
        vs: list[float] = [self.phones[0].f0_start if self.phones else 0.0]
        for p in self.phones:
            ts.append(p.t_end)
            vs.append(p.f0_end)
        return ts, vs


# --------------------------------------------------------------------------
# Accent phrasing
# --------------------------------------------------------------------------
def _build_phrases(moras: Sequence[Mora]) -> List[List[int]]:
    """Group mora indices into accent phrases."""
    phrases: List[List[int]] = []
    cur: List[int] = []
    for i, m in enumerate(moras):
        if "sil" in m.phones and m.special:
            if cur:
                phrases.append(cur)
            cur = []
            continue
        cur.append(i)
        # Very long runs are split for natural breathing.
        if len(cur) >= 12:
            phrases.append(cur)
            cur = []
    if cur:
        phrases.append(cur)
    return phrases


def estimate_nucleus(phrase: Sequence[Mora]) -> int:
    """Automatic accent estimation (position *inside* the phrase).

    The heuristic follows the most common Japanese patterns:

    * a one-mora phrase is 頭高 (nucleus on the only mora);
    * otherwise the nucleus lands on the second mora, unless the first
      mora is devoiced, in which case the third;
    * phrases ending in a long vowel tend to be 平板 (no drop), which we
      approximate by moving the nucleus to the phrase end.
    """
    if len(phrase) <= 1:
        return 0
    if phrase[-1].lengthen > 0.05:
        return len(phrase) - 1
    if phrase[0].devoice:
        return min(2, len(phrase) - 1)
    return 1


def resolve_nuclei(moras: Sequence[Mora], phrases: Sequence[Sequence[int]]) -> List[int]:
    """Choose the accent nucleus for every phrase, honouring ``^``."""
    nuclei: List[int] = []
    for phrase in phrases:
        explicit = [j for j, idx in enumerate(phrase) if moras[idx].accent]
        if explicit:
            nuclei.append(explicit[-1])
        elif any(moras[idx].emphasis for idx in phrase):
            first = next(j for j, idx in enumerate(phrase) if moras[idx].emphasis)
            nuclei.append(first)
        else:
            nuclei.append(estimate_nucleus([moras[i] for i in phrase]))
    return nuclei


# --------------------------------------------------------------------------
# Main planning entry point
# --------------------------------------------------------------------------
def plan(
    analysis: TextAnalysis,
    voice,
    style,
    *,
    speed: float = 1.0,
    pitch: float = 1.0,
    question: Optional[bool] = None,
) -> Utterance:
    moras = analysis.moras
    if not moras:
        return Utterance([], 0.0)

    phrases = _build_phrases(moras)
    nuclei = resolve_nuclei(moras, phrases)

    base_f0 = voice.pitch * style.pitch * pitch
    range_st = voice.pitch_range * style.pitch_range      # pitch excursion in semitones
    # rate > 1 ⇒ faster.  User speed and style tempo multiply.
    rate = max(0.3, speed) * max(0.3, style.tempo)

    # ---- per-phrase pitch offsets ------------------------------------
    mora_st: dict[int, float] = {}
    mora_hi: dict[int, bool] = {}
    mora_drop: dict[int, bool] = {}
    is_question = question if question is not None else _looks_like_question(analysis.raw)

    for phrase, nucleus in zip(phrases, nuclei):
        n = len(phrase)
        for j, idx in enumerate(phrase):
            m = moras[idx]
            if j <= nucleus:
                off = range_st * 0.5
                mora_hi[idx] = True
            else:
                off = -range_st * 0.25
            # declination across the phrase
            off -= 0.22 * j
            # emphasis
            if m.emphasis:
                off += 1.3
            # final lowering / question rise
            if j == n - 1:
                if is_question and phrase is phrases[-1]:
                    # a question must clearly rise above the accent peak
                    off = max(off, range_st * 0.55 + 1.6)
                else:
                    off -= 1.1 + 0.4 * (n - 1) ** 0.5
            mora_st[idx] = off
            mora_drop[idx] = j == nucleus

    # ---- durations and phone segmentation ----------------------------
    segs: List[PhoneSeg] = []
    t = 0.0
    for p_idx, phrase in enumerate(phrases):
        for j, idx in enumerate(phrase):
            m = moras[idx]
            f_st = st_to_hz(base_f0, mora_st.get(idx, 0.0))
            f_st_hi = st_to_hz(base_f0, mora_st.get(idx, 0.0) + 0.6)
            phones = m.phones
            # mora-final lengthening / emphasis
            final = j == len(phrase) - 1
            dur_scale = 1.0
            if final:
                dur_scale *= 1.0 + 0.5 * style.final_lengthen
            if m.emphasis:
                dur_scale *= 1.08
            vowel_extra = m.lengthen

            for k, ph in enumerate(phones):
                desc = P.get(ph)
                dur = desc.dur * DURATION_SCALE * dur_scale
                is_vowel = ph in P.VOWELS
                if is_vowel:
                    dur += vowel_extra
                    if m.devoice:
                        dur *= 0.55
                # geminate: the っ consumes time, not the next consonant
                if ph == "Q":
                    dur = 0.075 * dur_scale

                amp = desc.amp
                if m.devoice and is_vowel:
                    amp *= 0.12
                if m.emphasis:
                    amp = min(1.25, amp * 1.12)

                voiced = desc.voiced and not (m.devoice and is_vowel)
                # pitch glide: vowels carry the mora pitch, consonants
                # borrow the neighbouring vowel's register.
                if is_vowel:
                    f_start = f_st if k == 0 or phones[k - 1] not in P.VOWELS else f_st
                    f_end = f_st
                    if m.accent and j < len(phrase):
                        f_end = f_st * (1.0 - 0.10 * (1.0 if final else 0.4))
                else:
                    f_start = f_end = f_st_hi

                # proportional tempo
                dur = dur / rate

                segs.append(
                    PhoneSeg(
                        phone=ph,
                        t_start=t,
                        t_end=t + dur,
                        f0_start=f_start,
                        f0_end=f_end,
                        amp=amp,
                        voiced=voiced,
                        devoiced=m.devoice and is_vowel,
                        mora_idx=idx,
                        accent_hi=mora_hi.get(idx, False),
                        accent_drop=mora_drop.get(idx, False),
                    )
                )
                t += dur
                # stop closures add real silence before the burst
                if desc.closure > 0:
                    segs.append(
                        PhoneSeg(
                            phone="cls",
                            t_start=t,
                            t_end=t + desc.closure / rate,
                            f0_start=f_end,
                            f0_end=f_end,
                            amp=0.0,
                            voiced=False,
                            mora_idx=idx,
                        )
                    )
                    t += desc.closure / rate
            # pause after mora
            if m.pause_after > 0:
                segs.append(
                    PhoneSeg(
                        phone="sil", t_start=t, t_end=t + m.pause_after,
                        f0_start=f_st, f0_end=f_st, amp=0.0, voiced=False,
                    )
                )
                t += m.pause_after

    return Utterance(phones=segs, total=t, accent_phrases=[list(p) for p in phrases], nuclei=nuclei)


def _looks_like_question(text: str) -> bool:
    return text.rstrip().endswith(("？", "?", "か", "の", "かな", "ですか"))


def vibrato_track(total: float, fs: int, voice, style) -> Optional[tuple]:
    """Return (rate_hz, depth_semitones, start_time) or ``None``."""
    depth = style.vibrato * 0.55 * voice.vibrato
    if depth <= 0.01:
        return None
    return (5.2 + 1.1 * style.vibrato, depth, 0.0)


__all__ = [
    "PhoneSeg",
    "Utterance",
    "plan",
    "estimate_nucleus",
    "resolve_nuclei",
    "st_to_hz",
    "vibrato_track",
]
