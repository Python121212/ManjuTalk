# ManjuTalk for Android

オフラインで動く Android 版です。エンジンは **Chaquopy** 経由で
リポジトリの Python 実装（`manjutalk/`）をそのまま同梱しているため、
デスクトップ版とまったく同じ合成結果になります。

## 構成

| 場所 | 役割 |
| --- | --- |
| `app/src/main/java/com/manjutalk/app/MainActivity.java` | UI（依存ライブラリなしで構築） |
| `app/src/main/java/com/manjutalk/app/WavEncoder.java` | 16bit PCM WAV 書き出し |
| `app/src/main/python/manjutalk/` | **生成物**（`scripts/make_android_bundle.py`） |
| `app/build.gradle.kts` | 署名・ABI・Chaquopy 設定 |

Python ソースはコミットせず、ビルド前に

```bash
python3 scripts/make_android_bundle.py
```

で生成します（`janome` を使えないため、フロントエンドはかな専用の
`text_min.py` に差し替えられます。漢字は `{かな}` 記法か、かな入力で指定）。

## ローカルビルド

必要なもの: JDK 17、Android SDK（compileSdk 35 / build-tools 35.x）、Python 3.11。

```bash
python3 scripts/make_android_bundle.py
cd androidApp && ./gradlew :app:assembleRelease
# 署名検証
$ANDROID_HOME/build-tools/35.0.0/apksigner verify --print-certs app/build/outputs/apk/release/*.apk
```

## 署名

- 署名鍵（keystore）は **リポジトリに置きません**（`.gitignore` 済み）。
- CI では次のリポジトリシークレットを使います。

| Secret | 内容 |
| --- | --- |
| `MANJUTALK_KEYSTORE_BASE64` | keystore ファイルを base64 化した文字列 |
| `MANJUTALK_STORE_PASSWORD` | keystore パスワード |
| `MANJUTALK_KEY_ALIAS` | 鍵エイリアス（例: `manjutalk`） |
| `MANJUTALK_KEY_PASSWORD` | 鍵パスワード |

ローカルでは `androidApp/keystore.properties` に
`storeFile` / `storePassword` / `keyAlias` / `keyPassword` を書きます。

## リリース

`main` に push されると `.github/workflows/android-release.yml` が走ります。
シークレットが未設定の場合は **警告だけ出して終了**（ワークフローは失敗しません）し、
署名ビルド以降のステップがスキップされます。設定済みなら
パッチバージョンを採番して **署名済み APK を GitHub Release に添付**します。
手動実行（`workflow_dispatch`）では `bump` に `patch` / `minor` / `major`
または具体的なバージョン（`0.2.0`）を指定できます。
