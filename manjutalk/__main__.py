"""Command line interface.

Examples
--------
    python -m manjutalk say "こんにちは、まんじゅうトークです。^" -o hello.wav
    python -m manjutalk say "おこだよ！" --voice ritsu --style angry
    python -m manjutalk list
    python -m manjutalk reading "今日はいい天気ですね"
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .engine import synthesize, to_wav_bytes
from .text import analyze
from .voice import STYLES, VOICES


def _cmd_say(args: argparse.Namespace) -> int:
    text = " ".join(args.text) if args.text else sys.stdin.read()
    if not text.strip():
        print("error: empty text", file=sys.stderr)
        return 2
    result = synthesize(
        text,
        voice_id=args.voice,
        style_id=args.style,
        speed=args.speed,
        pitch=args.pitch,
        intonation=args.intonation,
        breathiness=args.breath,
        volume=args.volume,
        seed=args.seed,
        use_dictionary=not args.no_dict,
    )
    out = Path(args.output)
    if args.output == "-":
        sys.stdout.buffer.write(to_wav_bytes(result.audio, result.sample_rate))
    else:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(to_wav_bytes(result.audio, result.sample_rate))
        print(f"wrote {out}  ({result.duration:.2f}s, {len(result.utterance.phones)} phones)")
        if args.verbose:
            print("reading:", result.reading)
            print("phones :", " ".join(p.phone for p in result.utterance.phones))
            print("nuclei :", result.utterance.nuclei)
    return 0


def _cmd_list(_: argparse.Namespace) -> int:
    print(f"ManjuTalk v{__version__}\n")
    print("voices:")
    for v in VOICES.values():
        print(f"  {v.id:8s} {v.name}  f0={v.pitch:.0f}Hz  {v.description}")
    print("\nstyles:")
    for s in STYLES.values():
        print(f"  {s.id:8s} {s.name}  {s.description}")
    return 0


def _cmd_reading(args: argparse.Namespace) -> int:
    text = " ".join(args.text) if args.text else sys.stdin.read()
    a = analyze(text, use_dictionary=not args.no_dict)
    print("reading:", a.reading)
    for m in a.moras:
        marks = []
        if m.accent:
            marks.append("^")
        if m.devoice:
            marks.append("_")
        if m.emphasis:
            marks.append("*")
        print(f"  {m.kana:2s} {' '.join(m.phones):10s} {' '.join(marks)}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="manjutalk", description="From-scratch Japanese TTS")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    say = sub.add_parser("say", help="synthesize text to a WAV file")
    say.add_argument("text", nargs="*")
    say.add_argument("-o", "--output", default="out/manjutalk.wav")
    say.add_argument("--voice", default="anzu", choices=list(VOICES))
    say.add_argument("--style", default="neutral", choices=list(STYLES))
    say.add_argument("--speed", type=float, default=1.0)
    say.add_argument("--pitch", type=float, default=1.0)
    say.add_argument("--intonation", type=float, default=1.0)
    say.add_argument("--breath", type=float, default=None)
    say.add_argument("--volume", type=float, default=1.0)
    say.add_argument("--seed", type=int, default=0)
    say.add_argument("--no-dict", action="store_true", help="skip janome (kana only)")
    say.add_argument("-v", "--verbose", action="store_true")
    say.set_defaults(func=_cmd_say)

    lst = sub.add_parser("list", help="list voices and styles")
    lst.set_defaults(func=_cmd_list)

    rd = sub.add_parser("reading", help="show the front-end analysis")
    rd.add_argument("text", nargs="*")
    rd.add_argument("--no-dict", action="store_true")
    rd.set_defaults(func=_cmd_reading)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
