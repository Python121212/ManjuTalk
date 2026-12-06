#!/usr/bin/env bash
#
# KEYSTORE_BASE64 に登録する値をクリップボードへコピーします。
# クリップボードツールが無い環境では、値をそのまま画面に出力します。
#
# 使い方:
#   bash copy-keystore-value.sh                # 既定: ./signing-out/keystore.b64
#   bash copy-keystore-value.sh path/to/file
#
set -uo pipefail

FILE="${1:-signing-out/keystore.b64}"

if [ ! -f "$FILE" ]; then
  echo "!! ファイルが見つかりません: $FILE" >&2
  echo "   場所を探します..." >&2
  FOUND="$(find "$HOME" -name keystore.b64 -type f 2>/dev/null | head -n 1)"
  if [ -n "$FOUND" ]; then
    echo "   見つかりました: $FOUND" >&2
    FILE="$FOUND"
  else
    echo "   keystore.b64 が見つかりません。setup スクリプトを再実行してください:" >&2
    echo "   bash <(curl -fsSL https://raw.githubusercontent.com/Python121212/ManjuTalk/main/scripts/setup-release-signing.sh)" >&2
    exit 1
  fi
fi

# 末尾の改行・空白を落として 1 行にする
VALUE="$(tr -d '\r\n' < "$FILE" | tr -d '[:space:]')"

if [ -z "$VALUE" ]; then
  echo "!! ファイルが空です: $FILE" >&2
  exit 1
fi

copied_via=""
if command -v pbcopy >/dev/null 2>&1; then
  printf '%s' "$VALUE" | pbcopy && copied_via="pbcopy (macOS)"
elif command -v clip.exe >/dev/null 2>&1; then
  printf '%s' "$VALUE" | clip.exe && copied_via="clip.exe (Windows)"
elif command -v clip >/dev/null 2>&1; then
  printf '%s' "$VALUE" | clip && copied_via="clip (Windows)"
elif command -v wl-copy >/dev/null 2>&1; then
  printf '%s' "$VALUE" | wl-copy && copied_via="wl-copy (Wayland)"
elif command -v xclip >/dev/null 2>&1; then
  printf '%s' "$VALUE" | xclip -selection clipboard && copied_via="xclip (X11)"
elif command -v xsel >/dev/null 2>&1; then
  printf '%s' "$VALUE" | xsel --clipboard --input && copied_via="xsel (X11)"
elif command -v termux-clipboard-set >/dev/null 2>&1; then
  printf '%s' "$VALUE" | termux-clipboard-set && copied_via="termux (Android)"
fi

echo "======================================================"
if [ -n "$copied_via" ]; then
  echo " クリップボードにコピーしました ($copied_via)"
  echo " 文字数: $(printf '%s' "$VALUE" | wc -c | tr -d ' ')"
  echo
  echo " このまま GitHub の KEYSTORE_BASE64 に貼り付けてください:"
  echo " https://github.com/Python121212/ManjuTalk/settings/secrets/actions"
else
  echo " クリップボードツールが見つかりませんでした。"
  echo " 下の 1 行をマウスで選択してコピーしてください（途中で折り返されますが 1 行です）:"
  echo "======================================================"
  printf '\n%s\n\n' "$VALUE"
  echo "======================================================"
  echo " 文字数: $(printf '%s' "$VALUE" | wc -c | tr -d ' ')"
  echo " 貼り付け先: https://github.com/Python121212/ManjuTalk/settings/secrets/actions"
fi
