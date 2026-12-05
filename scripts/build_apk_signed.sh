#!/usr/bin/env bash
# Build a release APK and sign it.
#
# Requires: JDK 17+, Android SDK (compileSdk 35, build-tools 35.x), Python 3.11
# on PATH for Chaquopy, and either androidApp/keystore.properties or the
# MANJUTALK_KEYSTORE_FILE / MANJUTALK_STORE_PASSWORD / MANJUTALK_KEY_ALIAS /
# MANJUTALK_KEY_PASSWORD environment variables.
set -euo pipefail
cd "$(dirname "$0")/.."

PYTHON=${PYTHON:-python3}
"$PYTHON" scripts/make_android_bundle.py

cd androidApp
if [ ! -x gradlew ]; then
  if ! command -v gradle >/dev/null 2>&1; then
    echo "gradle not found: install Gradle 8.9 or generate the wrapper first" >&2
    exit 1
  fi
  gradle wrapper --gradle-version 8.9 --no-daemon -q
fi

export MANJUTALK_VERSION=${MANJUTALK_VERSION:-0.1.0}
export MANJUTALK_VERSION_CODE=${MANJUTALK_VERSION_CODE:-1}
./gradlew :app:assembleRelease --no-daemon "$@"

APK=$(find app/build/outputs/apk/release -name '*.apk' | head -1)
echo "built: $APK"

if command -v apksigner >/dev/null 2>&1; then
  apksigner verify --print-certs "$APK"
else
  echo "apksigner not on PATH; skipping verification" >&2
fi
