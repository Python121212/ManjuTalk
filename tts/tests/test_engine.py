"""
エンジンの回帰テスト（numpy のみで実行可能）。

    python3 -m tts.tests.test_engine
    # または pytest があれば: python3 -m pytest tts/tests -q
"""

from __future__ import annotations

import sys

import numpy as np

from tts.yukkuri import parse, read_text, synthesize, text_to_params, write_wav
from tts.yukkuri.analysis import f0_track, summarize


def check(name: str, cond: bool, detail: str = "") -> None:
    status = "OK  " if cond else "FAIL"
    print(f"[{status}] {name}" + (f"  -- {detail}" if detail else ""))
    if not cond:
        check.failed += 1  # type: ignore[attr-defined]


check.failed = 0  # type: ignore[attr-defined]


def test_parse() -> None:
    u = parse("こんにちは")
    got = [m.text for m in u.moras if not m.is_pause]
    check("かなのモーラ分割", got == ["こ", "ん", "に", "ち", "は"], str(got))

    u = parse("しゃしゅしょ")
    got = [m.text for m in u.moras]
    check("拗音が 1 モーラ", got == ["しゃ", "しゅ", "しょ"], str(got))

    u = parse("あー")
    lengths = [m.length for m in u.moras]
    check("長音で母音が伸びる", lengths[-1] > 1.5, str(lengths))

    u = parse("あ、い。")
    pauses = [m.pause_sec for m in u.moras if m.is_pause]
    check("読点・句点がポーズ", len(pauses) == 2 and pauses[1] > pauses[0], str(pauses))

    u = parse("[喜:0.8]あ[/喜]")
    m = [x for x in u.moras if not x.is_pause][0]
    check("感情タグが反映", m.emotion == "joy" and abs(m.strength - 0.8) < 1e-6,
          f"{m.emotion} {m.strength}")

    u = parse("[声=まりさ]あ")
    check("声タグ", u.voice == "まりさ", u.voice)

    u = parse("あ'い")
    accents = [x.accent for x in u.moras if not x.is_pause]
    check("アクセント記号", accents[0] == 1, str(accents))


def test_audio() -> None:
    y = synthesize("あ")
    check("音声が生成される", len(y) > 1000, f"{len(y)} samples")
    check("振幅レンジ内", float(np.max(np.abs(y))) <= 1.0, f"peak={np.max(np.abs(y)):.3f}")
    check("無音でない", float(np.sqrt((y ** 2).mean())) > 0.01,
          f"rms={np.sqrt((y ** 2).mean()):.3f}")

    # 定常母音の F0 が設定値どおりか（YIN で自己検証）
    p = text_to_params("あーーーー", voice="reimu")
    expected = float(np.median(p.f0[p.f0 > 0]))
    from tts.yukkuri.analysis import read_wav
    write_wav("/tmp/_t.wav", synthesize("あーーーー", voice="reimu"))
    x, srx = read_wav("/tmp/_t.wav")
    t, f0 = f0_track(x, srx)
    got = float(np.median(f0[f0 > 0])) if (f0 > 0).any() else 0.0
    check("F0 が設計値に一致", abs(got - expected) / expected < 0.08,
          f"expected={expected:.0f}Hz got={got:.0f}Hz")

    # 2 声の区別は「音程」ではなく「声質」でつく（AquesTalk の F1E/F2E と同じ設計。
    # pit は基本素片ごとにデフォルトが異なるので、音程100 でも声質で区別できる）。
    p_r = text_to_params("あー", voice="reimu")
    p_m = text_to_params("あー", voice="marisa")
    fr = float(np.mean(p_r.f0[p_r.f0 > 0]))
    fm = float(np.mean(p_m.f0[p_m.f0 > 0]))
    check("れいむ ≒ まりさ（音程は揃える）", abs(fr - fm) < 0.12 * fr,
          f"{fr:.0f}Hz vs {fm:.0f}Hz")

    sc_r = float(np.mean(p_r.formant_scale))
    sc_m = float(np.mean(p_m.formant_scale))
    check("まりさの声道は広い（声質で区別）", sc_m < sc_r * 0.85,
          f"scale {sc_r:.2f} vs {sc_m:.2f}")

    # 感情で声質が変わる
    s_n = summarize(_tmp(synthesize("あああ", emotion="normal", strength=0.0)))
    s_j = summarize(_tmp(synthesize("あああ", emotion="joy", strength=0.9)))
    check("喜びで明るくなる", s_j["spectral_centroid_hz"] > s_n["spectral_centroid_hz"] * 1.05,
          f"{s_n['spectral_centroid_hz']:.0f} -> {s_j['spectral_centroid_hz']:.0f} Hz")

    s_s = summarize(_tmp(synthesize("あああ", emotion="sad", strength=0.9)))
    check("悲しみで暗くなる", s_s["spectral_centroid_hz"] < s_n["spectral_centroid_hz"] * 0.95,
          f"{s_n['spectral_centroid_hz']:.0f} -> {s_s['spectral_centroid_hz']:.0f} Hz")

    # 速度
    d1 = len(synthesize("ああああ", speed=1.0)) / 22050
    d2 = len(synthesize("ああああ", speed=1.5)) / 22050
    check("速度指定で短くなる", d2 < d1 * 0.9, f"{d1:.2f}s -> {d2:.2f}s")

    # 倍音間にノイズが乗っていないこと（ザラつきの回帰テスト）
    y = synthesize("あーーーー", emotion="normal", strength=0.0)
    seg = y[3000:3000 + 4096] * np.hanning(4096)
    sp = np.abs(np.fft.rfft(seg))
    fr = np.fft.rfftfreq(4096, 1 / 22050)
    f0v = float(np.median(text_to_params("あーーーー").f0[
        text_to_params("あーーーー").f0 > 0]))
    def band(f, w=15):
        m = (fr > f - w) & (fr < f + w)
        return float(sp[m].max())
    harm = max(band(f0v * k) for k in (2, 3, 4))
    mid = max(band(f0v * k + f0v / 2) for k in (2, 3, 4))
    ratio_db = 20 * np.log10(max(mid, 1e-9) / max(harm, 1e-9))
    check("倍音間ノイズが十分小さい", ratio_db < -20, f"{ratio_db:.1f} dB")


def _tmp(y: np.ndarray) -> str:
    write_wav("/tmp/_tmp_analysis.wav", y)
    return "/tmp/_tmp_analysis.wav"


def test_reading() -> None:
    got = read_text("今日はいい天気ですね。")
    check("漢字→かな", got.startswith("きょう"), got)
    got = read_text("[喜:0.8]今日[/喜]")
    check("タグを壊さない", "[喜:0.8]" in got and "きょう" in got, got)


def main() -> int:
    test_parse()
    test_audio()
    test_reading()
    print()
    if check.failed:  # type: ignore[attr-defined]
        print(f"FAILED: {check.failed} 件")
        return 1
    print("ALL PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
