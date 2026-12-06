# ManjuTalk

最小構成の Android アプリ（真っ白画面）です。
GitHub Actions でリリース署名付き APK を自動ビルドし、GitHub Releases に公開します。

## 構成

- `app/src/main/java/com/manjutalk/MainActivity.kt` — 何も表示しない真っ白画面の Activity
- `.github/workflows/build-apk.yml` — APK ビルド＋リリース公開ワークフロー

## ビルドの流れ（GitHub Actions）

- `main` への push、または `v*` タグ push で自動実行（手動実行も可能）
- JDK 17＋Android SDK で `./gradlew assembleRelease`
- 生成した APK を GitHub Releases にアップロード
  - `v*` タグ push の場合：そのタグ名でリリース
  - `main` push の場合：`build-<run_number>-<attempt>` タグでリリース

## リリース署名の設定（初回のみ）

未設定の間はデバッグ署名にフォールバックしてビルドします（ワークフローの
`Verify APK signing certificate` ステップが警告を出します）。
正式リリースでは必ず設定してください。

### コマンド 1 行で設定する場合

clone していなくても実行できます:

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/Python121212/ManjuTalk/main/scripts/setup-release-signing.sh)
```

キーストアを新規作成 → Base64 化 → Secrets 5 つを登録 → リリース署名ビルドを開始、まで自動です
（`gh auth login` 済みであることが前提）。生成物は `./signing-out/` に保存されます。

> 自分の環境の値を確認したいだけなら `DRY_RUN=1` を付けて実行してください（登録・ビルドは行いません）。

### 手動で設定する場合

1. 上記スクリプトを `DRY_RUN=1` で実行するか、下記コマンドでキーストアを作成

   ```bash
   keytool -genkeypair -v -keystore manjutalk-release.p12 -storetype PKCS12 \
     -alias manjutalk -keyalg RSA -keysize 2048 -validity 10000 \
     -dname "CN=ManjuTalk, O=ManjuTalk, C=JP"
   base64 -w 0 manjutalk-release.p12    # macOS: base64 -i manjutalk-release.p12
   ```
2. GitHub リポジトリの **Settings → Secrets and variables → Actions → New repository secret**
   で以下の 5 つを登録

   | Secret 名 | 値 |
   |---|---|
   | `KEYSTORE_BASE64` | 手順 1 の Base64 文字列を丸ごと |
   | `KEYSTORE_TYPE` | `PKCS12`（`.jks` を使う場合は `JKS`） |
   | `KEY_ALIAS` | `manjutalk` |
   | `KEYSTORE_PASSWORD` | キーストアのパスワード |
   | `KEY_PASSWORD` | キーのパスワード（PKCS12 なら store と同じ） |

3. **Actions → Build APK → Run workflow** で実行

`Verify APK signing certificate` に `CN=ManjuTalk` が出ればリリース署名で成功です。
キーストア本体は `.gitignore` 済み（`*.jks` / `*.keystore` / `*.p12` / `signing/` / `signing-out/`）なのでコミットされません。

> **注意:** キーストアを失うと、既存インストールへのアップデートを配布できなくなります。
> 安全な場所にバックアップしてください。

## ローカルビルド

```bash
chmod +x gradlew
./gradlew assembleRelease
# → app/build/outputs/apk/release/app-release.apk
```

---

## ゆっくり音声エンジン（tts/）

AquesTalk の軽さ・明瞭さと VOICEVOX の韻律制御・感情表現を合わせた
**自前のフォルマント合成エンジン**を `tts/` に実装しています（学習済みモデル不使用）。

```bash
python3 -m tts.cli "こんにちは、ゆっくりしていってね。" -o hello.wav
python3 -m tts.cli "[喜:0.9]やったー！[/喜]" --voice marisa -o joy.wav
python3 -m tts.demo          # デモ音声・分析画像を artifacts/samples/ に生成
python3 -m tts.tests.test_engine
```

- 声：`れいむ`（222Hz）/ `まりさ`（152Hz）/ `low`
- 感情：`喜 怒 哀 楽 照 困 驚 囁`（`[喜:0.9]…[/喜]` でもパラメータでも指定可）
- 記法：`あー` `あ'` `あ↑` `[速さ+30]` `[音程+2]` `[声=まりさ]`
- 漢字かな交じり文は janome で読み変換

設計とチューニング記録: [docs/tts-engine.md](docs/tts-engine.md)

### Android アプリ（端末上で喋る）

同じエンジンを Kotlin に移植し、APK 内で完結して音声合成します（オフライン・学習済みモデル不要）。
アプリを開くとテキスト入力・声（れいむ/まりさ）・感情・速さ・音程を選んで再生、WAV 保存ができます。

| ファイル | 内容 |
|---|---|
| `app/src/main/java/com/manjutalk/tts/` | エンジン本体（TextParser / Frontend / Dsp / Player） |
| `app/src/main/java/com/manjutalk/MainActivity.kt` | 操作画面 |
| `app/src/test/java/com/manjutalk/tts/YukkuriTtsTest.kt` | Python 版と数値一致を検証する単体テスト |

### Windows 版（EXE）

同じエンジンを単体 EXE にしたものです（Python のインストール不要・オフライン動作）。

| ファイル | 内容 |
|---|---|
| `ManjuTalk.exe` | ダブルクリックで起動する GUI アプリ |
| `scripts/manjutalk_entry.py` | エントリポイント（GUI / CLI 両対応） |
| `scripts/manjutalk.spec` | PyInstaller の設定 |
| `.github/workflows/build-exe.yml` | Windows ランナーで EXE をビルド |

コマンドラインからも使えます。

```bat
ManjuTalk.exe "こんにちは、ゆっくりしていってね。" --out hello.wav
ManjuTalk.exe "[喜:0.9]やったー！[/喜]" --voice marisa -o joy.wav
```

配布物は `ManjuTalk-Windows.zip`（EXE + 使い方）として、APK と同じ GitHub Release に添付されます。
