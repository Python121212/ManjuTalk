# ManjuTalk 🥮

**VOICEVOX の表現力 × AquesTalk の記号制御を合わせた「ゆっくりボイス」制作アプリ** を目指して、
音声合成エンジンを **ゼロから** 実装したプロジェクトです。

外部の TTS エンジンには一切依存せず、`numpy` だけで
ソース・フィルタ型（Klatt 系）フォルマント合成を行います。

```
テキスト ─▶ フロントエンド ─▶ 韻律計画 ─▶ 制御トラック ─▶ DSP ─▶ WAV
              (janome/かな)     (アクセント句)    (f0/フォルマント)   (共振器)
```

---

## できること

| 機能 | 内容 |
| --- | --- |
| **フル日本語フロントエンド** | 漢字→読み（janome）、助詞の読み（は→わ / を→お / へ→え）、こんにちは→こんにちわ、促音・撥音・拗音・長音 |
| **自前フォルマント合成** | Rosenberg 声帯音源 + Klatt 型 5 段共振器、摩擦音・破裂音・破擦音の並列ノイズ枝（IIR は NumPy 実装で Android でも同一） |
| **感情表現（VOICEVOX 風）** | 7 ボイス × 9 スタイル。ピッチ域・テンポ・張り・息っぽさ・ビブラート・語尾伸びを再設計 |
| **記号制御（AquesTalk 風）** | `^` アクセント核 / `_` 無声化 / `*` 強調 / `~` 伸長 / `/` `//` ポーズ / `[n]` 無音 / `|` 句切れ |
| **韻律モデル** | アクセント句分割・自動アクセント推定・下降（declination）・疑問文の上昇・強調・日本語的な無声化 |
| **チューニング** | 速さ・高さ・抑揚・息っぽさ・音量をリアルタイム指定 |
| **Web スタジオ** | 波形とピッチ曲線を描画、読み/音素の可視化、感情スタイルのワンクリック切替 |
| **CLI / HTTP API** | `python -m manjutalk say ...` / FastAPI `/api/synthesize` |

---

## クイックスタート

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

# Web スタジオ（http://localhost:8000）
.venv/bin/uvicorn manjutalk.api:app --host 0.0.0.0 --port 8000

# CLI
.venv/bin/python -m manjutalk say "こんにちは、まんじゅうトークです。^" -o out/hello.wav
.venv/bin/python -m manjutalk say "おこだよ！" --voice ritsu --style angry
.venv/bin/python -m manjutalk list
.venv/bin/python -m manjutalk reading "東京大学に行きました"

# テスト
.venv/bin/python -m pytest tests -q
```

---

## 記号リファレンス（AquesTalk 風）

| 記号 | 意味 |
| --- | --- |
| `^` | 直前のモーラの直後に **アクセント核** を置く |
| `_` | 直前のモーラを **無声化**（母音を息に） |
| `*` | 直前のモーラを **強調** |
| `~` | 直前のモーラを **少し伸ばす**（`ー` でも可） |
| `/` | 小休止 0.15 秒 |
| `//` | 大休止 0.36 秒（`、` `。` `！` `？` も自動で休止） |
| `[n]` | *n* × 50 ms の無音を挿入 |
| `\|` | アクセント句の区切り・ブロックリセット |
| `{かな}` | 漢字を避けて読みを直接指定 |

自動アクセント推定は「頭高・平板寄り」の簡易ヒューリスティックです。
`^` で明示的に上書きできます。

---

## 音声の内部構造

```
phonemes.py  音素の調音情報（F1–F5, 帯域幅, ノイズ, 閉鎖区間, 継続長）
kana.py      かな → 音素（拗音・促音・撥音の文脈処理、長音統合、無声化）
text.py      janome による読み取得 + 記号パース → Mora 列
prosody.py   アクセント句・核・f0 曲線・音長 → PhoneSeg 列
engine.py    制御トラック生成（f0/包絡/フォルマント/ノイズ）と DSP レンダリング
dsp.py       Klatt 共振器・反共振・雑音整形・聲帯音源・正規化・リバーブ
voice.py     ボイス（解剖）とスタイル（感情）のカタログ
api.py       FastAPI サーバー + スタジオ配信
```

### エンジンの音響パイプライン

1. **聲帯音源** — Rosenberg 型声門流微分。`tension` で開大率とスペクトル傾斜、
   `breath` で気息性ノイズ、`jitter` / `shimmer` で自然な揺らぎを制御。
2. **フォルマント** — F1〜F5 の平行/縦続 2 極共振器。モーラ間で 22 ms の
   ガウス平滑化をかけ **調音結合（coarticulation）** を表現。
3. **鼻音** — F1 帯域幅を広げて鈍い響きに。
4. **子音** — 破裂音は閉鎖区間 + バースト、摩擦音は中心周波数可変の帯域ノイズ。
5. **囁き声** — 同一フォルマントをノイズで励振する別枝をミックス。
6. **放射特性** — 差分 + 極配置で唇放射とスペクトルチルトを付加。

---

## ボイスとスタイル

**ボイス（7）**: `anzu` あんず / `kuro` くろ / `mugi` むぎ / `tama` たま /
`suzu` すず / `ritsu` りつ / `yomi` よみ

**スタイル（9）**: `neutral` ふつう / `happy` うれしい / `angry` おこ /
`sad` かなしい / `sleepy` ねむい / `shout` さけぶ / `whisper` ささやき /
`yukkuri` ゆっくり / `excited` わくわく

ボイスは *誰が*（声帯・声道長・ビブラート）、スタイルは *どう*（感情・速度・張り）
を司り、掛け合わせで表情を作ります。

---

## API

| メソッド | パス | 説明 |
| --- | --- | --- |
| GET | `/api/health` | 稼働確認 |
| GET | `/api/catalogue` | ボイス・スタイル一覧 |
| POST | `/api/analyze` | テキスト → 読み・モーラ・音素 |
| POST | `/api/synthesize` | 合成（`format: "wav"` or `"json"`、`?download=true` で添付） |

```bash
curl -X POST localhost:8000/api/synthesize \
  -H 'Content-Type: application/json' \
  -d '{"text":"こんにちは","voice":"anzu","style":"happy","format":"json"}'
```

---

## 制作者向けの調整ポイント

- **声質を変える** → `voice.py` の `VoiceProfile`（`pitch`, `formant_scale`, `breathiness` ...）
- **感情を足す** → `voice.py` の `STYLES` に `Style` を追加（UI に自動反映）
- **音素の音を変える** → `phonemes.py` のフォルマント/帯域幅/ノイズ値
- **韻律を変える** → `prosody.py` の `estimate_nucleus` / 下降量 / 疑問文の上昇量
- **DSP を変える** → `dsp.py`（共振器・聲帯音源・チューニング）

## 既知の制限

- 有声/無声の閉鎖音（b/d/g）は簡易実装で、完全な有声性制御は未実装。
- 日本語アクセントはヒューリスティック推定で、辞書ベースの精度はありません。
- 24 kHz / モノラル固定。リアルタイム性は RTF ≈ 0.1〜0.2（CPU）。

## ライセンス

MIT（コード）。音声はすべて合成であり、既存話者の音声データは含みません。

---

## Android アプリ（APK）

スマホ向けに、同じエンジンを組み込んだネイティブ UI を用意しています。

- `androidApp/` — Java 製 UI（Chaquopy で `manjutalk/` を同梱、完全オフライン）
- 署名済み APK は **GitHub Releases** に公開
- `main` への push で自動ビルド＆リリース（`.github/workflows/android-release.yml`）

```bash
# Python ソースのバンドル（janome 抜き・かな専用フロントエンド）
python3 scripts/make_android_bundle.py

# ローカルで署名付き APK
JAVA_HOME=/path/to/jdk17 ANDROID_HOME=/path/to/sdk ./scripts/build_apk_signed.sh
```

### 署名の準備（初回のみ）

keystore はリポジトリに含めません。生成したら以下の 4 つをリポジトリシークレットに登録します:

| Secret | 内容 |
| --- | --- |
| `MANJUTALK_KEYSTORE_BASE64` | keystore の base64 |
| `MANJUTALK_STORE_PASSWORD` | keystore パスワード |
| `MANJUTALK_KEY_ALIAS` | 鍵エイリアス |
| `MANJUTALK_KEY_PASSWORD` | 鍵パスワード |

```bash
keytool -genkeypair -storetype PKCS12 -keystore manjutalk-release.jks \
  -alias manjutalk -keyalg RSA -keysize 4096 -validity 10000 \
  -dname "CN=ManjuTalk, O=ManjuTalk, C=JP"
./scripts/print_signing_setup.sh manjutalk-release.jks manjutalk <storepass> <keypass>
```

詳細は [androidApp/README.md](androidApp/README.md) を参照してください。
