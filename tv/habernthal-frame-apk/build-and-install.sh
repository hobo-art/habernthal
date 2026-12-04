#!/usr/bin/env bash
set -euo pipefail

# Build de.habernthal.frame debug APK using an ephemeral Android SDK container
# (zero host Android SDK bloat) and optionally sideload onto the TCL 55T8A TV.
#
# Usage:
#   ./build-and-install.sh                 # build APK only
#   ./build-and-install.sh 192.168.0.204   # build + install + set as TV screensaver

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TV_IP="${1:-}"
FRAME_URL="${FRAME_URL:-http://192.168.0.56:8080/frame}"
GRADLE_VERSION="${GRADLE_VERSION:-8.9}"
APK_OUT="$SCRIPT_DIR/app/build/outputs/apk/debug/app-debug.apk"
ADB_KEY="${ADB_KEY:-$HOME/.local/share/tcl-tv-control/adbkey}"

echo "[habernthal-frame] Building native Android TV APK for $FRAME_URL ..."
if command -v gradle >/dev/null 2>&1 && [[ -n "${ANDROID_HOME:-}" ]]; then
  (cd "$SCRIPT_DIR" && gradle assembleDebug -PFRAME_URL="$FRAME_URL")
elif command -v docker >/dev/null 2>&1; then
  docker run --rm \
    -v "$SCRIPT_DIR:/work" \
    -v habernthal-gradle-cache:/root/.gradle \
    -w /work \
    -e GRADLE_VERSION="$GRADLE_VERSION" \
    -e HOST_UID="$(id -u)" \
    -e HOST_GID="$(id -g)" \
    ghcr.io/cirruslabs/android-sdk:34 \
    bash -lc '
      set -euo pipefail
      GDIR="/root/.gradle/dist/gradle-${GRADLE_VERSION}"
      if [[ ! -x "${GDIR}/bin/gradle" ]]; then
        echo "[habernthal-frame] Downloading Gradle ${GRADLE_VERSION} into Docker cache volume..."
        mkdir -p /root/.gradle/dist
        curl -fsSL "https://services.gradle.org/distributions/gradle-${GRADLE_VERSION}-bin.zip" -o /tmp/gradle.zip
        unzip -q /tmp/gradle.zip -d /root/.gradle/dist
        rm -f /tmp/gradle.zip
      fi
      "${GDIR}/bin/gradle" --no-daemon assembleDebug -PFRAME_URL="'"$FRAME_URL"'"
      chown -R "${HOST_UID}:${HOST_GID}" /work/.gradle /work/app/build 2>/dev/null || true
    '
else
  echo "Error: install Docker (recommended) or local Gradle + Android SDK 34." >&2
  exit 1
fi

echo "[habernthal-frame] Built: $APK_OUT"

if [[ -n "$TV_IP" ]]; then
  echo "[habernthal-frame] Installing to Google TV at $TV_IP:5555 ..."
  if command -v adb >/dev/null 2>&1; then
    [[ -f "$ADB_KEY" ]] && export ADB_VENDOR_KEYS="$ADB_KEY"
    adb connect "$TV_IP:5555"
    adb -s "$TV_IP:5555" install -r "$APK_OUT"
    adb -s "$TV_IP:5555" shell settings put secure screensaver_components de.habernthal.frame/.FrameDreamService
    adb -s "$TV_IP:5555" shell settings put secure screensaver_enabled 1
    adb -s "$TV_IP:5555" shell am start -n de.habernthal.frame/.FrameActivity
  elif command -v docker >/dev/null 2>&1; then
    KEY_MOUNT=()
    [[ -f "$ADB_KEY" ]] && KEY_MOUNT=(-v "$ADB_KEY:/root/.android/adbkey:ro" -e "ADB_VENDOR_KEYS=/root/.android/adbkey")
    docker run --rm --network host \
      "${KEY_MOUNT[@]}" \
      -v "$APK_OUT:/tmp/habernthal-frame.apk:ro" \
      ghcr.io/cirruslabs/android-sdk:34 \
      bash -lc '
        set -euo pipefail
        ADB="$ANDROID_HOME/platform-tools/adb"
        "$ADB" connect "'"$TV_IP"':5555"
        "$ADB" -s "'"$TV_IP"':5555" install -r /tmp/habernthal-frame.apk
        "$ADB" -s "'"$TV_IP"':5555" shell settings put secure screensaver_components de.habernthal.frame/.FrameDreamService
        "$ADB" -s "'"$TV_IP"':5555" shell settings put secure screensaver_enabled 1
        "$ADB" -s "'"$TV_IP"':5555" shell am start -n de.habernthal.frame/.FrameActivity
      '
  else
    echo "Error: install adb or Docker to sideload $APK_OUT." >&2
    exit 1
  fi
  echo "[habernthal-frame] Installed & set as native Google TV DreamService!"
fi
