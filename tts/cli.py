"""
コマンドラインから音声を作る。

    ゆっくり音声を作る:
        python3 -m tts.cli "こんにちは、ゆっくりしていってね。" -o hello.wav

    感情と声を指定:
        python3 -m tts.cli "[喜:0.9]やったー！[/喜]" --voice marisa -o joy.wav

    読み（かな）を確認:
        python3 -m tts.cli "今日はいい天気ですね。" --reading

    分析画像付き:
        python3 -m tts.cli "テスト" -o t.wav --plot t.png
"""

from __future__ import annotations

import argparse
import json
import sys

from .yukkuri import EMOTIONS, VOICES, read_text, speak, synthesize, write_wav
from .yukkuri.analysis import plot, summarize


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="yukkuri-tts",
        description="AquesTalk 系フォルマント合成 + VOICEVOX 系韻律制御の ゆっくり TTS",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    ap.add_argument("text", help="読み上げるテキスト（タグ使用可）")
    ap.add_argument("-o", "--out", default="out.wav", help="出力 WAV（既定: out.wav）")
    ap.add_argument("--voice", default="reimu",
                    choices=sorted(VOICES.keys()) + ["れいむ", "まりさ"],
                    help="声（れいむ / まりさ / low）")
    ap.add_argument("--speed", type=float, default=1.0, help="話速（1.0 標準, 0.7 遅い, 1.4 速い）")
    ap.add_argument("--pitch", type=float, default=0.0, help="音程（半音）")
    ap.add_argument("--volume", type=float, default=0.0, help="音量（dB）")
    ap.add_argument("--emotion", default="normal",
                    choices=sorted(set(EMOTIONS.values())),
                    help="感情（normal/joy/angry/sad/fun/shy/troubled/surprised/whisper）")
    ap.add_argument("--strength", type=float, default=0.7, help="感情の強さ 0..1")
    ap.add_argument("--sr", type=int, default=22050, help="サンプリング周波数")
    ap.add_argument("--seed", type=int, default=0, help="乱数シード（ノイズ成分）")
    ap.add_argument("--reading", action="store_true", help="読みだけ表示して終了")
    ap.add_argument("--plot", metavar="PNG", help="波形・スペクトログラム・F0 を画像に保存")
    ap.add_argument("--json", action="store_true", help="分析結果を JSON で表示")
    args = ap.parse_args(argv)

    if args.reading:
        print(read_text(args.text))
        return 0

    y = synthesize(args.text, voice=args.voice, speed=args.speed,
                   pitch=args.pitch, volume=args.volume,
                   emotion=args.emotion, strength=args.strength,
                   sr=args.sr, seed=args.seed)
    path = write_wav(args.out, y, args.sr)

    if args.json:
        print(json.dumps(summarize(str(path)), ensure_ascii=False, indent=2))
    else:
        print(f"wrote {path}  ({len(y) / args.sr:.2f}s, {args.sr}Hz, voice={args.voice})")

    if args.plot:
        plot(str(path), args.plot, title=args.text[:40])
        print(f"plot  {args.plot}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
