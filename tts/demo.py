"""
デモ音声をまとめて生成する。

    python3 -m tts.demo            # artifacts/samples/ に WAV とレポートを出力
"""

from __future__ import annotations

import json
from pathlib import Path

from .yukkuri import read_text, speak
from .yukkuri.analysis import plot, summarize

OUT = Path("artifacts/samples")

CASES: list[dict] = [
    dict(name="01_reimu_greeting", voice="reimu",
         text="こんにちは、ゆっくりしていってね。"),
    dict(name="02_marisa_greeting", voice="marisa",
         text="ゆっくりしていってね！"),
    dict(name="03_joy", voice="reimu",
         text="[喜:0.9]やったー！すごいすごい！[/喜]"),
    dict(name="04_angry", voice="marisa",
         text="[怒:0.85]もう！なんでそうなるのさ！[/怒]"),
    dict(name="05_sad", voice="reimu",
         text="[哀:0.8]……そっか。ざんねんだね。[/哀]"),
    dict(name="06_fun", voice="marisa",
         text="[楽:0.8]あはは、おもしろいね！[/楽]"),
    dict(name="07_shy", voice="reimu",
         text="[照:0.8]えっと……ありがとう、です。[/照]"),
    dict(name="08_troubled", voice="marisa",
         text="[困:0.8]うーん、どうしようかなぁ。[/困]"),
    dict(name="09_surprised", voice="reimu",
         text="[驚:0.9]えっ！ほんとにおきたの！？[/驚]"),
    dict(name="10_whisper", voice="reimu",
         text="[囁:1.0]しーっ、こっそり話すよ。[/囁]"),
    dict(name="11_kanji", voice="reimu",
         text="今日はいい天気ですね。散歩でもしませんか。"),
    dict(name="12_speed", voice="reimu", speed=1.4,
         text="はやくちでしゃべってみるよ。"),
    dict(name="13_slow_pitch", voice="marisa", speed=0.75, pitch=-2,
         text="ゆっくり、ひくめのこえで。"),
    dict(name="14_accent", voice="reimu",
         text="あ'あ↑あ↓ あ↑↑"),
    dict(name="15_mixed_tags", voice="reimu",
         text="[声=れいむ]わたしはれいむ。[声=まりさ]わたしはまりさ。"),
]

HEADER = """# ゆっくり TTS デモ音声

AquesTalk 系のフォルマント合成 + VOICEVOX 系の韻律・感情制御を組み合わせた自前エンジン。

| # | ファイル | 声 | 感情 | 長さ | 平均F0 | 声区間率 | 明るさ(重心) |
|---|---|---|---|---|---|---|---|
"""


def run() -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for c in CASES:
        kw = {k: v for k, v in c.items() if k not in ("name", "text", "plot")}
        path = OUT / f"{c['name']}.wav"
        speak(c["text"], out=path, **kw)
        s = summarize(str(path))
        png = OUT / f"{c['name']}.png"
        plot(str(path), str(png), title=c["name"])
        rows.append((c, s))
        print(f"{c['name']:<22} {s['duration_s']:>5.2f}s  F0={s['f0_mean_hz']:>6.1f}Hz  "
              f"voiced={s['voiced_ratio']:.2f}  centroid={s['spectral_centroid_hz']:.0f}Hz")

    md = [HEADER]
    for c, s in rows:
        emo = "—"
        if "[" in c["text"]:
            emo = c["text"].split("[")[1].split("]")[0]
        md.append(
            f"| {c['name'].split('_')[0]} | `{c['name']}.wav` | {c.get('voice','reimu')} "
            f"| {emo} | {s['duration_s']}s | {s['f0_mean_hz']}Hz "
            f"| {s['voiced_ratio']} | {int(s['spectral_centroid_hz'])}Hz |\n"
        )
    (OUT / "README.md").write_text("".join(md), encoding="utf-8")
    (OUT / "metrics.json").write_text(
        json.dumps([{"name": c["name"], "text": c["text"], **s} for c, s in rows],
                   ensure_ascii=False, indent=2), encoding="utf-8")
    return OUT


if __name__ == "__main__":
    p = run()
    print("output:", p)
