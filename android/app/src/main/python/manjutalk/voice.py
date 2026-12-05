"""Voice profiles and emotion styles.

A **voice** is who is talking (anatomy: vocal-tract length, register,
breathiness, vibrato).  A **style** is how they are talking (emotion:
pitch range, tempo, tension, noise, final lengthening).

This mirrors the VOICEVOX idea of *speakers* with *styles*, while the
parameters themselves are ours.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from typing import Dict, List


# --------------------------------------------------------------------------
# Voice (anatomy)
# --------------------------------------------------------------------------
@dataclass
class VoiceProfile:
    id: str
    name: str
    description: str

    pitch: float = 150.0
    """Base f0 in Hz at neutral delivery."""

    pitch_range: float = 5.2
    """Accent range in semitones."""

    formant_scale: float = 1.0
    """Vocal tract scaling (1.0 ♀-ish adult, 0.88 ♂, 1.12 child)."""

    breathiness: float = 0.18
    vibrato: float = 0.35
    tension_base: float = 0.5
    jitter: float = 0.30
    shimmer: float = 0.22
    brightness: float = 1.0
    """Spectral slope multiplier applied to all formant bandwidths."""

    gender: str = "neutral"
    tags: tuple = ()

    def to_dict(self) -> dict:
        d = asdict(self)
        d["tags"] = list(self.tags)
        return d


# --------------------------------------------------------------------------
# Style (emotion)
# --------------------------------------------------------------------------
@dataclass
class Style:
    id: str
    name: str
    description: str

    pitch: float = 1.0
    pitch_range: float = 1.0
    tempo: float = 1.0
    tension: float = 0.0            # added to voice tension
    breath: float = 0.0             # added to voice breathiness
    noise: float = 0.0              # extra aspiration on consonants
    final_lengthen: float = 1.0
    vibrato: float = 0.0
    emphasis: float = 0.0           # global accent boost (0..1)
    roughness: float = 0.0          # jitter/shimmer boost (0..1)
    gain: float = 1.0
    reverb: float = 0.0

    def to_dict(self) -> dict:
        return asdict(self)


# --------------------------------------------------------------------------
# Catalogue
# --------------------------------------------------------------------------
VOICES: Dict[str, VoiceProfile] = {v.id: v for v in [
    VoiceProfile(
        id="anzu", name="あんず",
        description="明るく歯切れのよい標準女性ボイス。",
        pitch=196.0, pitch_range=5.6, formant_scale=1.05,
        breathiness=0.14, vibrato=0.30, tension_base=0.58, brightness=1.05,
        gender="female", tags=("standard", "bright"),
    ),
    VoiceProfile(
        id="kuro", name="くろ",
        description="落ち着いた低めの男性ボイス。",
        pitch=118.0, pitch_range=4.6, formant_scale=0.88,
        breathiness=0.22, vibrato=0.28, tension_base=0.48, brightness=0.95,
        gender="male", tags=("standard", "calm"),
    ),
    VoiceProfile(
        id="mugi", name="むぎ",
        description="やわらかく息まじりの囁き系ボイス。",
        pitch=180.0, pitch_range=5.0, formant_scale=1.02,
        breathiness=0.46, vibrato=0.22, tension_base=0.36, brightness=0.85,
        gender="female", tags=("soft", "whisper"),
    ),
    VoiceProfile(
        id="tama", name="たま",
        description="子どもっぽい高めの元気ボイス。",
        pitch=268.0, pitch_range=6.4, formant_scale=1.16,
        breathiness=0.12, vibrato=0.34, tension_base=0.60, brightness=1.12,
        gender="neutral", tags=("child", "energetic"),
    ),
    VoiceProfile(
        id="suzu", name="すず",
        description="機械的で平坦なゆっくり系ボイス。",
        pitch=168.0, pitch_range=2.2, formant_scale=1.0,
        breathiness=0.08, vibrato=0.0, tension_base=0.52,
        jitter=0.10, shimmer=0.08, brightness=1.0,
        gender="neutral", tags=("robotic", "yukkuri"),
    ),
    VoiceProfile(
        id="ritsu", name="りつ",
        description="力強いアナウンス向け女性ボイス。",
        pitch=205.0, pitch_range=4.8, formant_scale=1.03,
        breathiness=0.10, vibrato=0.24, tension_base=0.72, brightness=1.10,
        gender="female", tags=("announcer", "strong"),
    ),
    VoiceProfile(
        id="yomi", name="よみ",
        description="低く妖しい語り向けボイス。",
        pitch=140.0, pitch_range=4.0, formant_scale=0.95,
        breathiness=0.30, vibrato=0.18, tension_base=0.42, brightness=0.9,
        gender="female", tags=("dark", "narrative"),
    ),
]}


STYLES: Dict[str, Style] = {s.id: s for s in [
    Style(id="neutral", name="ふつう", description="感情を抑えた標準の語り。"),
    Style(id="happy", name="うれしい", description="明るく弾む、高めのイントネーション。",
          pitch=1.10, pitch_range=1.30, tempo=1.06, tension=0.14,
          final_lengthen=0.8, vibrato=0.25, emphasis=0.2),
    Style(id="angry", name="おこ", description="強く速い、張りのある声。",
          pitch=1.04, pitch_range=1.20, tempo=1.14, tension=0.30,
          roughness=0.5, emphasis=0.6, gain=1.05),
    Style(id="sad", name="かなしい", description="遅く沈んだ、語尾が伸びる声。",
          pitch=0.92, pitch_range=0.75, tempo=0.86, tension=-0.14,
          breath=0.10, final_lengthen=1.5, vibrato=0.35),
    Style(id="sleepy", name="ねむい", description="とても遅く、息多めのだるい声。",
          pitch=0.94, pitch_range=0.70, tempo=0.76, tension=-0.18,
          breath=0.22, final_lengthen=1.9, vibrato=0.15),
    Style(id="shout", name="さけぶ", description="大きく張り上げる声。",
          pitch=1.16, pitch_range=1.45, tempo=1.05, tension=0.34,
          noise=0.15, emphasis=0.9, gain=1.1, roughness=0.3),
    Style(id="whisper", name="ささやき", description="囁き声。声帯振動を弱め息を増やす。",
          pitch=0.98, pitch_range=0.7, tempo=0.95, tension=-0.2,
          breath=0.55, gain=0.8, final_lengthen=1.2),
    Style(id="yukkuri", name="ゆっくり", description="ゆっくり・平坦・機械的な語り。",
          pitch=1.0, pitch_range=0.6, tempo=0.72, tension=0.05,
          final_lengthen=1.4, vibrato=0.0, roughness=0.05),
    Style(id="excited", name="わくわく", description="速く高低差の大きい声。",
          pitch=1.14, pitch_range=1.5, tempo=1.12, tension=0.2,
          vibrato=0.45, emphasis=0.4, final_lengthen=0.6),
]}


def get_voice(voice_id: str) -> VoiceProfile:
    return VOICES.get(voice_id, VOICES["anzu"])


def get_style(style_id: str) -> Style:
    return STYLES.get(style_id, STYLES["neutral"])


def catalogue() -> dict:
    return {
        "voices": [v.to_dict() for v in VOICES.values()],
        "styles": [s.to_dict() for s in STYLES.values()],
    }


__all__ = ["VoiceProfile", "Style", "VOICES", "STYLES", "get_voice", "get_style", "catalogue"]
