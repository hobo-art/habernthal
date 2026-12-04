#!/usr/bin/env bash
set -euo pipefail

# Build de.habernthal.frame debug APK using an ephemeral Android SDK container
# (zero host Android SDK bloat) and optionally sideload onto the TCL 55T8A TV.
#
# Usage:
#   ./build-and-install.sh                 # build APK only
#   ./build-and-install.sh 192.168.0.204   # build + adb install + set as TV screensaver

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TV_IP="${1:-}"
FRAME_URL="${FRAME_URL:-http://192.168.0.56:8080/frame}"
APK_OUT="$SCRIPT_DIR/app/build/outputs/apk/debug/app-debug.apk"

echo "[habernthal-frame] Building native Android TV APK for $FRAME_URL ..."
if command -v gradle >/dev/null 2>&1 && [[ -n "${ANDROID_HOME:-}" ]]; then
  (cd "$SCRIPT_DIR" && gradle assembleDebug -PFRAME_URL="$FRAME_URL")
elif command -v docker >/dev/null 2>&1; then
  docker run --rm \
    -v "$SCRIPT_DIR:/work" \
    -w /work \
    ghcr.io/cirruslabs/android-sdk:34 \
    bash -lc "gradle assembleDebug -PFRAME_URL='$FRAME_URL'"
else
  echo "Error: install Docker (recommended) or local Gradle + Android SDK 34." >&2
  exit 1
fi

echo "[habernthal-frame] Built: $APK_OUT"

if [[ -n "$TV_IP" ]]; then
  echo "[habernthal-frame] Installing to Google TV at $TV_IP:5555 ..."
  adb connect "$TV_IP:5555"
  adb -s "$TV_IP:5555" install -r "$APK_OUT"
  adb -s "$TV_IP:5555" shell settings put secure screensaver_components de.habernthal.frame/.FrameDreamService
  adb -s "$TV_IP:5555" shell settings put secure screensaver_enabled 1
  adb -s "$TV_IP:5555" shell am start -n de.habernthal.frame/.FrameActivity
  echo "[habernthal-frame] Installed & set as native Google TV DreamService!"
fi
