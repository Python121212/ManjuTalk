"""
Kotlin 移植版の検証用ゴールデンデータを Python 版エンジンで生成する。

    python3 scripts/gen_golden.py

出力: app/src/test/resources/golden_*.json
Kotlin 側テスト（YukkuriTtsTest.goldenMatchesPython）がこの値と比較する。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tts.yukkuri import frontend as Frontend
from tts.yukkuri.text import parse as parse_text

OUT = Path("app/src/test/resources")

CASES = [
    dict(name="hello", text="こんにちは、ゆっくりしていってね。", voice="reimu",
         speed=1.0, pitch=0.0, emotion="normal", strength=0.0),
    dict(name="joy", text="[joy:0.9]やったー！[/joy]", voice="reimu",
         speed=1.0, pitch=0.0, emotion="normal", strength=0.0),
    dict(name="marisa", text="ゆっくりしていってね！", voice="marisa",
         speed=0.8, pitch=-2.0, emotion="normal", strength=0.0),
]


def f0_stats(params, sr=22050):
    voiced = [v for v in params.f0 if v > 0]
    if not voiced:
        voiced = [0.0]
    return dict(
        frames=len(params.f0),
        duration_s=round(len(params.f0) * 0.005, 4),
        f0_mean=round(float(sum(voiced) / len(voiced)), 2),
        f0_min=round(float(min(voiced)), 2),
        f0_max=round(float(max(voiced)), 2),
    )


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for c in CASES:
        utt = parse_text(c["text"], voice=c["voice"], speed=c["speed"],
                         pitch_shift=c["pitch"], emotion=c["emotion"],
                         strength=c["strength"])
        p = Frontend.build_params(utt, sr=22050)
        row = dict(**{k: c[k] for k in ("name", "text", "voice", "speed", "pitch")},
                   **f0_stats(p),
                   mora_count=sum(1 for m in utt.moras if not m.is_pause))
        rows.append(row)
        print(row["name"], row)

    (OUT / "golden_f0.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote", OUT / "golden_f0.json")


if __name__ == "__main__":
    main()
