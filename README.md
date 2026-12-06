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

リポジトリには署名用キーストア一式が **`signing/` に作成済み**です
（`.gitignore` 済み・コミットされません）。設定値は `signing/SECRETS.md` にまとめてあります。

### コマンド 1 行で設定する場合

```bash
bash signing/SETUP-SIGNING.sh
```

5 つの Secrets を登録し、リリース署名ビルドをそのまま開始します。

### 手動で設定する場合

1. `signing/SECRETS.md` を開く
2. GitHub リポジトリの **Settings → Secrets and variables → Actions → New repository secret**
   で以下の 5 つを登録

   | Secret 名 | 値 |
   |---|---|
   | `KEYSTORE_BASE64` | `SECRETS.md` の Base64 文字列を丸ごと |
   | `KEYSTORE_TYPE` | `PKCS12`（`.jks` を使う場合は `JKS`） |
   | `KEY_ALIAS` | `manjutalk` |
   | `KEYSTORE_PASSWORD` | `SECRETS.md` の値 |
   | `KEY_PASSWORD` | `SECRETS.md` の値（キーも同じパスワード） |

3. **Actions → Build APK → Run workflow** で再実行

`Verify APK signing certificate` に `CN=ManjuTalk` が出ればリリース署名で成功です。

### 自前のキーストアを作る場合

```bash
keytool -genkeypair -v -keystore manjutalk-release.jks -alias manjutalk \
  -keyalg RSA -keysize 2048 -validity 10000
base64 -w 0 manjutalk-release.jks
```

`KEYSTORE_TYPE` は `JKS` を指定してください。
キーストア本体は `.gitignore` 済み（`*.jks` / `*.keystore` / `*.p12` / `signing/`）なのでコミットされません。

> **注意:** キーストアを失うと、既存インストールへのアップデートを配布できなくなります。
> 安全な場所にバックアップしてください。

## ローカルビルド

```bash
chmod +x gradlew
./gradlew assembleRelease
# → app/build/outputs/apk/release/app-release.apk
```
