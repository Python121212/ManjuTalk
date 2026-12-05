#!/usr/bin/env bash
# Print the signing values the CI workflow needs.
#
# The keystore must already exist (it is intentionally NOT in git).
# Generate one with:
#   keytool -genkeypair -storetype PKCS12 -keystore manjutalk-release.jks \
#     -alias manjutalk -keyalg RSA -keysize 4096 -validity 10000 \
#     -dname "CN=ManjuTalk, O=ManjuTalk, C=JP"
#
# Then run:  ./scripts/print_signing_setup.sh path/to/manjutalk-release.jks manjutalk <storepass> <keypass>
set -euo pipefail

KS=${1:?keystore path}
ALIAS=${2:-manjutalk}
STOREPASS=${3:?store password}
KEYPASS=${4:-$STOREPASS}

cat <<EOF
Add these repository secrets (Settings -> Secrets and variables -> Actions):

  MANJUTALK_KEYSTORE_BASE64  = $(base64 -w0 "$KS" | head -c 60)... (full value below)
  MANJUTALK_STORE_PASSWORD   = <the store password>
  MANJUTALK_KEY_ALIAS        = $ALIAS
  MANJUTALK_KEY_PASSWORD     = <the key password>

--- MANJUTALK_KEYSTORE_BASE64 (full) ---
$(base64 -w0 "$KS")
--- end ---

Certificate:
EOF
keytool -list -v -keystore "$KS" -alias "$ALIAS" -storepass "$STOREPASS" -keypass "$KEYPASS" \
    | grep -E "Alias name|Creation date|Valid from|SHA256:|Signature algorithm" || true
