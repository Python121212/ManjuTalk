#!/usr/bin/env bash
#
# ManjuTalk: リリース署名用キーストアを作成し、GitHub Secrets に登録して
#            リリース署名 APK のビルドを開始します。
#
# 使い方（リポジトリを clone していなくても OK）:
#   bash <(curl -fsSL https://raw.githubusercontent.com/Python121212/ManjuTalk/main/scripts/setup-release-signing.sh)
#
# 必要なもの: gh (GitHub CLI) + `gh auth login` 済み, keytool または openssl
#
set -euo pipefail

REPO="${REPO:-Python121212/ManjuTalk}"
DIR="${DIR:-$PWD/signing-out}"
ALIAS="${KEY_ALIAS:-manjutalk}"
P12="$DIR/manjutalk-release.p12"
PASSFILE="$DIR/password.txt"
DRY_RUN="${DRY_RUN:-0}"

say() { printf '\n==> %s\n' "$*"; }
die() { printf '\n!! %s\n' "$*" >&2; exit 1; }

# ---------------------------------------------------------------- 前提チェック
say "リポジトリ: $REPO"
say "作業フォルダ: $DIR"
mkdir -p "$DIR"

if [ "$DRY_RUN" != "1" ]; then
  command -v gh >/dev/null 2>&1 || die "GitHub CLI (gh) が見つかりません。https://cli.github.com/ からインストールしてください。
   インストールできない場合は、このスクリプトが表示する値を
   GitHub の Settings > Secrets and variables > Actions に手動で貼り付けてください。"
  gh auth status >/dev/null 2>&1 || die "GitHub にログインしていません。先に 'gh auth login' を実行してください。"
fi

# ------------------------------------------------------------ キーストア作成
if [ -f "$P12" ] && [ -f "$PASSFILE" ]; then
  PASS="$(cat "$PASSFILE")"
  say "既存のキーストアを再使用します: $P12"
else
  PASS="$(LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c 24 || true)"
  [ -n "$PASS" ] || PASS="manjutalk-release"

  if command -v keytool >/dev/null 2>&1; then
    say "keytool でキーストアを作成します"
    keytool -genkeypair -v \
      -keystore "$P12" -storetype PKCS12 \
      -alias "$ALIAS" -keyalg RSA -keysize 2048 -validity 10000 \
      -dname "CN=ManjuTalk, O=ManjuTalk, C=JP" \
      -storepass "$PASS" -keypass "$PASS"
  elif command -v openssl >/dev/null 2>&1; then
    say "openssl でキーストアを作成します"
    tmp="$(mktemp -d)"
    openssl req -x509 -newkey rsa:2048 -nodes -days 10000 \
      -keyout "$tmp/key.pem" -out "$tmp/cert.pem" \
      -subj "/CN=ManjuTalk/O=ManjuTalk/C=JP" 2>/dev/null
    openssl pkcs12 -export -in "$tmp/cert.pem" -inkey "$tmp/key.pem" \
      -name "$ALIAS" -out "$P12" -passout "pass:$PASS" 2>/dev/null
    rm -rf "$tmp"
  else
    die "keytool も openssl も見つかりません。JDK か OpenSSL をインストールしてください。"
  fi

  printf '%s' "$PASS" > "$PASSFILE"
  chmod 600 "$PASSFILE" 2>/dev/null || true
fi

[ -s "$P12" ] || die "キーストアの作成に失敗しました: $P12"

# ------------------------------------------------------------------ Base64 化
if base64 --version >/dev/null 2>&1; then
  B64="$(base64 < "$P12" | tr -d '\n')"
else
  B64="$(base64 < "$P12" | tr -d '\r\n')"   # macOS 版 base64
fi
printf '%s' "$B64" > "$DIR/keystore.b64"
say "Base64 化しました ($(wc -c < "$DIR/keystore.b64" | tr -d ' ') 文字): $DIR/keystore.b64"

# ------------------------------------------------------------- Secrets 登録
register() {
  local name="$1" value="$2"
  if [ "$DRY_RUN" = "1" ]; then
    printf '  [dry-run] %s=%.12s...\n' "$name" "$value"
    return 0
  fi
  if printf '%s' "$value" | gh secret set "$name" --repo "$REPO" >/dev/null 2>&1; then
    printf '  OK  %s\n' "$name"
    return 0
  fi
  printf '  NG  %s\n' "$name"
  return 1
}

say "GitHub Secrets を登録しています"
FAILED=0
register KEYSTORE_BASE64   "$B64"    || FAILED=1
register KEYSTORE_TYPE     "PKCS12"  || FAILED=1
register KEY_ALIAS         "$ALIAS"  || FAILED=1
register KEYSTORE_PASSWORD "$PASS"   || FAILED=1
register KEY_PASSWORD      "$PASS"   || FAILED=1

if [ "$FAILED" != "0" ]; then
  cat <<EOF

====================================================================
 Secrets の自動登録に失敗しました
====================================================================
 このアカウントには Secrets を書き込む権限がない可能性があります。
 ブラウザで手動登録してください（所要 1 分）:

   https://github.com/$REPO/settings/secrets/actions
   → [New repository secret] を 5 回押して、以下を 1 つずつ登録

   ┌─ 名前 ──────────────┬─ 値 ────────────────────────────┐
   │ KEYSTORE_TYPE        │ PKCS12                          │
   │ KEY_ALIAS            │ $ALIAS
   │ KEYSTORE_PASSWORD    │ $PASS
   │ KEY_PASSWORD         │ $PASS（上と同じ）
   │ KEYSTORE_BASE64      │ 下のファイルの中身を丸ごとコピー │
   └──────────────────────┴─────────────────────────────────┘

   KEYSTORE_BASE64 の値が入っているファイル:
     $DIR/keystore.b64

   コピー方法:
     macOS    : pbcopy < "$DIR/keystore.b64"
     Windows  : type "$DIR\\keystore.b64" | clip
     Linux    : xclip -selection clipboard < "$DIR/keystore.b64"
     どれも無い : エディタで開いて全選択 → コピー

   5 つ登録したら Actions →「Build APK」→ Run workflow を実行してください。
EOF
  exit 1
fi

# --------------------------------------------------------------- ビルド開始
if [ "$DRY_RUN" = "1" ]; then
  say "dry-run 完了（ビルドは開始していません）"
  exit 0
fi

say "リリース署名ビルドを開始します"
gh workflow run "Build APK" --repo "$REPO" --ref main >/dev/null
sleep 8
gh run list --repo "$REPO" --workflow "Build APK" --limit 1

cat <<EOF

完了しました。数分後に最新の Release を確認してください:
  https://github.com/$REPO/releases

ビルド結果で 'APK is signed with the ManjuTalk RELEASE certificate' が出れば成功です。

重要: このキーストアを失うとアプリのアップデートを配布できなくなります。
  $P12
  $PASSFILE
この 2 ファイルを安全な場所にバックアップしてください。
EOF
