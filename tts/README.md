# tts — 自前のゆっくり音声エンジン

AquesTalk の軽さ・明瞭さと、VOICEVOX の韻律制御・感情表現を合わせた
フォルマント合成エンジン（DSP のみ、学習済みモデル不使用）。

```bash
python3 -m tts.cli "こんにちは、ゆっくりしていってね。" -o hello.wav
python3 -m tts.cli "[喜:0.9]やったー！[/喜]" --voice marisa -o joy.wav
python3 -m tts.demo          # 15 ケースのデモ音声を生成
python3 -m tts.tests.test_engine
```

詳しい設計・記法・チューニング記録は [../docs/tts-engine.md](../docs/tts-engine.md)。

必要なもの: `numpy`（必須）、`janome`（漢字の読み）、`matplotlib`（分析画像のみ）。
