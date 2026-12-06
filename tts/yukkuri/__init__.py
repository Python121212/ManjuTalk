"""
yukkuri-tts: AquesTalk の軽さ・明瞭さと VOICEVOX の韻律制御を両立させた
日本語フォルマント合成エンジン（自前実装）。

使い方::

    from tts.yukkuri import speak
    speak("こんにちは、ゆっくりしていってね。", voice="reimu", out="hello.wav")
    speak("[喜:0.9]やったー！[/喜]", voice="marisa")
"""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

from . import dsp, frontend, text as textmod  # noqa: F401
from .frontend import VOICES, STYLES, VoiceProfile, text_to_params  # noqa: F401
from .text import EMOTIONS, parse, to_hiragana  # noqa: F401

__all__ = [
    "speak", "synthesize", "write_wav", "read_text", "parse",
    "text_to_params", "VOICES", "STYLES", "EMOTIONS", "syllabify",
    "has_kanji",
]


def synthesize(text: str, *, voice: str = "reimu", speed: float = 1.0,
               pitch: float = 0.0, volume: float = 0.0,
               emotion: str = "normal", strength: float = 0.0,
               sr: int = 22050, seed: int = 0,
               auto_reading: bool = True) -> np.ndarray:
    """テキストから波形（float32, -1..1）を返す。"""
    if auto_reading and has_kanji(text):
        text = read_text(text)
    # 感情指定をタグに変換（モーラ単位で効かせるため）
    if emotion and emotion != "normal":
        text = f"[{emotion}:{strength}]{text}[/{emotion}]"
    params = text_to_params(text, voice=voice, speed=speed, pitch=pitch,
                            volume=volume, emotion=emotion, strength=strength,
                            sr=sr)
    return dsp.synthesize(params, seed=seed)


def speak(text: str, *, out: str | Path = "out.wav", **kw) -> Path:
    """テキストを WAV に書き出す。"""
    sr = kw.pop("sr", 22050)
    y = synthesize(text, sr=sr, **kw)
    path = Path(out)
    write_wav(path, y, sr)
    return path


def write_wav(path: str | Path, y: np.ndarray, sr: int = 22050) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = np.clip(y, -1.0, 1.0)
    pcm = (data * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    return path


_tokenizer = None


def _get_tokenizer():
    global _tokenizer
    if _tokenizer is None:
        from janome.tokenizer import Tokenizer
        _tokenizer = Tokenizer()
    return _tokenizer


def _kana_of_segment(seg: str) -> str:
    """ひとかたまりの文をかなへ（記号・ポーズはそのまま残す）。"""
    try:
        t = _get_tokenizer()
    except ImportError:  # pragma: no cover
        return seg
    out = []
    for tok in t.tokenize(seg):
        s = tok.surface
        r = tok.reading
        pos = tok.part_of_speech.split(",")[0]
        if pos == "記号":
            # 句読点は残す（ポーズになる）。それ以外の記号は捨てる
            if s in "、。,.!?！？…":
                out.append(s)
            continue
        out.append(to_hiragana(r) if r and r != "*" else s)
    return "".join(out)


def read_text(text: str) -> str:
    """
    漢字かな交じり文を読み（かな）にする。

    [喜:0.8] のようなタグは壊さずに残し、本文だけを変換する。
    janome が無い環境ではそのまま返す（かな入力なら動作する）。
    """
    import re

    parts = re.split(r"(\[[^\[\]]*\])", text)
    out = []
    for i, part in enumerate(parts):
        if i % 2 == 1:      # タグ部分
            out.append(part)
        else:
            out.append(_kana_of_segment(part))
    return "".join(out)


def has_kanji(text: str) -> bool:
    return any(
        "\u4e00" <= ch <= "\u9fff" or "\u3005" == ch or "\u3007" == ch
        for ch in text
    )


def syllabify(text: str) -> list[str]:
    """確認用：モーラ列を文字列で返す。"""
    u = parse(text)
    return [m.text for m in u.moras]
