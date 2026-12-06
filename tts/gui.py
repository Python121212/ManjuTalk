"""
ManjuTalk for Windows — ゆっくり音声をオフラインで合成する GUI。

APK 版と同じエンジン（tts.yukkuri）を使う。学習済みモデルも通信も不要。

使い方:
    python -m tts.gui          # ソースから起動
    ManjuTalk.exe              # 配布版（PyInstaller で単体実行ファイル化）
"""

from __future__ import annotations

import os
import sys
import tempfile
import threading
import wave

import numpy as np


# --------------------------------------------------------------------------
# 音声の保存・再生
# --------------------------------------------------------------------------
def write_wav(path: str, samples: np.ndarray, sr: int) -> None:
    """-1..1 の float 波形を 16bit モノラル WAV に書き出す。"""
    pcm = np.clip(samples, -1.0, 1.0)
    pcm = (pcm * 32767.0).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def play_wav(path: str) -> None:
    """OS 標準のプレイヤーに投げる（追加依存なし）。"""
    if sys.platform.startswith("win"):
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        os.system(f'afplay "{path}" &')
    else:
        os.system(f'(aplay -q "{path}" 2>/dev/null || paplay "{path}" 2>/dev/null) &')


# --------------------------------------------------------------------------
# GUI
# --------------------------------------------------------------------------
def run_gui() -> int:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    from .yukkuri import VOICES, STYLES, synthesize

    root = tk.Tk()
    root.title("ManjuTalk — ゆっくり音声")
    root.geometry("720x560")
    root.minsize(600, 480)

    state: dict[str, object] = {"wave": None, "tmp": None}

    # ---- テキスト入力
    ttk.Label(root, text="テキスト", font=("", 10, "bold")).pack(anchor="w", padx=12, pady=(12, 2))
    text = tk.Text(root, height=6, wrap="word", font=("", 12))
    text.pack(fill="both", expand=False, padx=12)
    text.insert("1.0", "こんにちは、ゆっくりしていってね。")

    # ---- 設定行
    opts = ttk.Frame(root)
    opts.pack(fill="x", padx=12, pady=8)

    ttk.Label(opts, text="声").grid(row=0, column=0, sticky="w")
    voice = ttk.Combobox(opts, values=list(VOICES.keys()), state="readonly", width=10)
    voice.set("reimu")
    voice.grid(row=0, column=1, padx=(4, 16))

    ttk.Label(opts, text="感情").grid(row=0, column=2, sticky="w")
    emotion = ttk.Combobox(opts, values=list(STYLES.keys()), state="readonly", width=12)
    emotion.set("normal")
    emotion.grid(row=0, column=3, padx=(4, 16))

    ttk.Label(opts, text="強さ").grid(row=0, column=4, sticky="w")
    strength = tk.DoubleVar(value=0.7)
    ttk.Scale(opts, from_=0.0, to=1.0, variable=strength, length=90).grid(row=0, column=5, padx=(4, 0))

    # ---- スライダー
    sliders = ttk.Frame(root)
    sliders.pack(fill="x", padx=12)

    def add_slider(row: int, label: str, lo: float, hi: float, init: float):
        ttk.Label(sliders, text=label, width=6).grid(row=row, column=0, sticky="w", pady=2)
        var = tk.DoubleVar(value=init)
        val = ttk.Label(sliders, text=f"{init:.2f}", width=6)
        scale = ttk.Scale(sliders, from_=lo, to=hi, variable=var, length=420,
                          command=lambda v, lbl=val: lbl.configure(text=f"{float(v):.2f}"))
        scale.grid(row=row, column=1, sticky="ew", padx=4)
        val.grid(row=row, column=2)
        return var

    speed = add_slider(0, "速さ", 0.5, 2.0, 1.0)
    pitch = add_slider(1, "音程", -12.0, 12.0, 0.0)
    volume = add_slider(2, "音量", 0.2, 1.5, 1.0)
    sliders.columnconfigure(1, weight=1)

    # ---- ボタン
    buttons = ttk.Frame(root)
    buttons.pack(fill="x", padx=12, pady=10)

    status = ttk.Label(root, text="準備完了", foreground="#444")
    status.pack(anchor="w", padx=12)

    def set_status(msg: str) -> None:
        root.after(0, lambda: status.configure(text=msg))

    def do_synthesize() -> np.ndarray | None:
        src = text.get("1.0", "end").strip()
        if not src:
            messagebox.showwarning("入力なし", "テキストを入力してください。")
            return None
        try:
            return synthesize(
                src,
                voice=voice.get(),
                speed=float(speed.get()),
                pitch=float(pitch.get()),
                volume=float(volume.get()),
                emotion=emotion.get(),
                strength=float(strength.get()),
            )
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("合成エラー", str(exc))
            return None

    def on_play() -> None:
        play_btn.configure(state="disabled")
        set_status("合成中...")

        def work() -> None:
            wave_data = do_synthesize()
            if wave_data is None:
                root.after(0, lambda: play_btn.configure(state="normal"))
                return
            state["wave"] = wave_data
            fd, tmp = tempfile.mkstemp(suffix=".wav", prefix="manjutalk_")
            os.close(fd)
            write_wav(tmp, wave_data, 22050)
            state["tmp"] = tmp
            secs = len(wave_data) / 22050.0
            set_status(f"合成しました（{secs:.2f} 秒）— 再生します")
            play_wav(tmp)
            root.after(0, lambda: play_btn.configure(state="normal"))

        threading.Thread(target=work, daemon=True).start()

    def on_save() -> None:
        wave_data = state["wave"]
        if wave_data is None:
            set_status("先に「再生」で合成してください")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".wav",
            filetypes=[("WAV 音声", "*.wav")],
            initialfile="manjutalk.wav",
        )
        if not path:
            return
        write_wav(path, wave_data, 22050)  # type: ignore[arg-type]
        set_status(f"保存しました: {path}")

    play_btn = ttk.Button(buttons, text="再生", command=on_play)
    play_btn.pack(side="left")
    ttk.Button(buttons, text="WAV 保存", command=on_save).pack(side="left", padx=8)
    ttk.Button(buttons, text="終了", command=root.destroy).pack(side="right")

    # ---- 記法のヒント
    hint = (
        "記法:  あー（伸ばす）  あ'（アクセント）  あ↑↓（抑揚）  "
        "[速さ+30] [音程-2] [音量+5]  [喜:0.8]…[/喜]  [声=marisa]"
    )
    ttk.Label(root, text=hint, foreground="#666", wraplength=680,
              justify="left").pack(anchor="w", padx=12, pady=(4, 12))

    text.focus_set()
    root.mainloop()
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    # CLI モード（--out を付けると exe からでもバッチ利用できる）
    if "--out" in argv:
        import argparse

        from .yukkuri import synthesize

        ap = argparse.ArgumentParser(prog="manjutalk")
        ap.add_argument("text")
        ap.add_argument("-o", "--out", required=True)
        ap.add_argument("--voice", default="reimu")
        ap.add_argument("--emotion", default="normal")
        ap.add_argument("--strength", type=float, default=0.7)
        ap.add_argument("--speed", type=float, default=1.0)
        ap.add_argument("--pitch", type=float, default=0.0)
        ap.add_argument("--volume", type=float, default=1.0)
        ns = ap.parse_args(argv)
        w = synthesize(ns.text, voice=ns.voice, speed=ns.speed, pitch=ns.pitch,
                       volume=ns.volume, emotion=ns.emotion, strength=ns.strength)
        write_wav(ns.out, w, 22050)
        print(f"wrote {ns.out} ({len(w)/22050:.2f}s)")
        return 0
    return run_gui()


if __name__ == "__main__":
    raise SystemExit(main())
