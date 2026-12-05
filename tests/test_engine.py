import numpy as np
import pytest

from manjutalk import engine
from manjutalk.kana import kana_to_moras, text_to_phones
from manjutalk.text import analyze


# --------------------------------------------------------------------------
# Front-end
# --------------------------------------------------------------------------
def test_basic_mora_split():
    moras = kana_to_moras("あいうえお")
    assert [m.phones for m in moras] == [["a"], ["i"], ["u"], ["e"], ["o"]]


def test_palatalisation():
    phones = text_to_phones("きゃきゅきょしゃ")
    assert phones == ["k", "y", "a", "k", "y", "u", "k", "y", "o", "sh", "a"]


def test_geminate_and_moraic_nasal():
    assert text_to_phones("がっこう") == ["g", "a", "Q", "k", "o"]  # おう → 長音
    assert text_to_phones("がっこう") and text_to_phones("かっこ") == ["k", "a", "Q", "k", "o"]
    assert text_to_phones("ほんや") == ["h", "o", "N", "y", "a"]


def test_long_vowel_merging():
    moras = kana_to_moras("きょう")
    assert len(moras) == 1
    assert moras[0].lengthen > 0


def test_particle_readings():
    assert "わ" in analyze("今日はいい天気", use_dictionary=True).reading
    assert "え" in analyze("学校へ行く", use_dictionary=True).reading


def test_konnichiwa_exception():
    assert analyze("こんにちは").reading.startswith("こんにちわ")


def test_symbol_pauses():
    a = analyze("あ/い//う", use_dictionary=False)
    pauses = [m.pause_after for m in a.moras if m.pause_after]
    assert any(abs(p - 0.15) < 1e-6 for p in pauses)
    assert any(abs(p - 0.36) < 1e-6 for p in pauses)


def test_symbol_devoicing_and_emphasis():
    a = analyze("き_て*", use_dictionary=False)
    assert a.moras[0].devoice
    assert a.moras[1].emphasis


def test_reading_has_no_control_symbols():
    assert "^" not in analyze("こんにちは^").reading


# --------------------------------------------------------------------------
# Prosody
# --------------------------------------------------------------------------
def test_accent_explicit():
    a = analyze("あ^い", use_dictionary=False)
    r = engine.synthesize("あ^い", use_dictionary=False)
    assert r.utterance.nuclei == [0]


def test_question_rises():
    def final_f0(r):
        return [p.f0_end for p in r.utterance.phones if p.voiced][-1]

    flat = engine.synthesize("そうですね", use_dictionary=False)
    q = engine.synthesize("そうですね？", use_dictionary=False)
    assert final_f0(q) > final_f0(flat) * 1.15


def test_speed_scales_duration():
    slow = engine.synthesize("あいうえお", speed=0.6, use_dictionary=False)
    fast = engine.synthesize("あいうえお", speed=1.6, use_dictionary=False)
    assert slow.duration > fast.duration * 1.5


def test_style_changes_range():
    neutral = engine.synthesize("あいうえお", style_id="neutral")
    excited = engine.synthesize("あいうえお", style_id="excited")

    def span(r):
        f = [p.f0_start for p in r.utterance.phones if p.voiced]
        return max(f) - min(f)

    assert span(excited) > span(neutral)


# --------------------------------------------------------------------------
# DSP / synthesis
# --------------------------------------------------------------------------
def test_output_shape_and_level():
    r = engine.synthesize("まんじゅう")
    assert r.audio.dtype == np.float64
    assert np.max(np.abs(r.audio)) <= 1.0
    assert np.max(np.abs(r.audio)) > 0.5
    assert r.audio.size == int(round(r.duration * r.sample_rate))


def test_deterministic_with_seed():
    a = engine.synthesize("まんじゅう", seed=4)
    b = engine.synthesize("まんじゅう", seed=4)
    assert np.allclose(a.audio, b.audio)


def _envelope_peak(x, fs, lo, hi):
    """Cepstrally smoothed spectral-envelope peak within [lo, hi] Hz."""
    w = x * np.hanning(x.size)
    sp = np.abs(np.fft.rfft(w, 16384)) + 1e-12
    cep = np.fft.irfft(np.log(sp))
    cep[60:-60] = 0.0
    env = np.exp(np.fft.rfft(cep).real)
    freqs = np.fft.rfftfreq(16384, 1.0 / fs)
    band = (freqs >= lo) & (freqs <= hi)
    return freqs[band][np.argmax(env[band])]


def test_formant_targets_are_realised():
    """The synthesizer must actually put energy where the vowel targets are."""
    def peak(kana, lo, hi):
        r = engine.synthesize(kana * 8, voice_id="anzu", style_id="neutral",
                              use_dictionary=False)
        fs = r.sample_rate
        return _envelope_peak(r.audio[int(0.18 * fs):int(0.42 * fs)], fs, lo, hi)

    # /a/: F1 ≈ 840 Hz ; /i/: F2 ≈ 2400 Hz
    assert 700 < peak("あ", 300, 1200) < 1000
    assert 2000 < peak("い", 1800, 2900) < 2800


def test_wav_header():
    r = engine.synthesize("あ")
    wav = engine.to_wav_bytes(r.audio, r.sample_rate)
    assert wav[:4] == b"RIFF" and wav[8:12] == b"WAVE"


def test_empty_text_produces_no_audio():
    r = engine.synthesize("")
    assert r.audio.size == 0


# --------------------------------------------------------------------------
# API surface
# --------------------------------------------------------------------------
def test_catalogue_complete():
    from manjutalk.voice import catalogue

    cat = catalogue()
    ids = {v["id"] for v in cat["voices"]}
    assert {"anzu", "kuro", "suzu", "tama"} <= ids
    assert len(cat["styles"]) >= 8


def test_api_synthesize_roundtrip():
    from fastapi.testclient import TestClient

    from manjutalk.api import app

    client = TestClient(app)
    res = client.post("/api/synthesize",
                      json={"text": "こんにちは", "voice": "anzu", "style": "happy",
                            "format": "json"})
    assert res.status_code == 200
    data = res.json()
    assert data["duration"] > 0.3
    assert data["audio_base64"]


def test_api_rejects_empty_text():
    from fastapi.testclient import TestClient

    from manjutalk.api import app

    client = TestClient(app)
    assert client.post("/api/synthesize", json={"text": "  "}).status_code == 400
