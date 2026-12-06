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

リリース署名にはキーストア（`.jks` / `.keystore`）が必要です。
未設定の間はデバッグ署名にフォールバックしてビルドしますが、正式リリースでは必ず設定してください。

1. キーストアを作成（ローカルで実行）

   ```bash
   keytool -genkeypair -v -keystore manjutalk-release.jks -alias manjutalk \
     -keyalg RSA -keysize 2048 -validity 10000
   ```

2. Base64 化

   ```bash
   base64 -w 0 manjutalk-release.jks
   ```

3. GitHub リポジトリの **Settings → Secrets and variables → Actions** に登録

   | Secret 名 | 値 |
   |---|---|
   | `KEYSTORE_BASE64` | 上記 Base64 文字列 |
   | `KEY_ALIAS` | `manjutalk`（keytool の alias） |
   | `KEYSTORE_PASSWORD` | キーストアのパスワード |
   | `KEY_PASSWORD` | キーのパスワード |

設定後は次回ビルドからリリース署名で APK が生成されます。
キーストア本体（`.jks`）は `.gitignore` 済みなのでコミットされません。

## ローカルビルド

```bash
chmod +x gradlew
./gradlew assembleRelease
# → app/build/outputs/apk/release/app-release.apk
```
