# Habernthal Frame — Native Android TV Shell (`de.habernthal.frame`)

A tiny, zero-dependency Kotlin Android TV shell (~100 lines total) that replaces third-party `TV Bro` on the **55" TCL 55T8A QLED Google TV**:

- **`FrameActivity`**: Borderless, immersive fullscreen `WebView` locked to `http://192.168.0.56:8080/frame` (no address bar, no mouse cursor, `mediaPlaybackRequiresUserGesture = false` for the 720p Heidelberg Altstadt HLS video window, automatic 5-second LAN reconnect).
- **`FrameDreamService`**: Native Google TV `DreamService` so Habernthal Frame launches automatically as the TV's Ambient Mode screensaver whenever the TV idles!
- **Automatic HomeOS detection**: Once installed, `POST /api/tv/frame` in `homeos/app.py` automatically detects `de.habernthal.frame` via `pm path` and launches `.FrameActivity` directly (falling back to `TV Bro` only if this APK is not installed yet).

## Build & Sideload (1 command)

```bash
chmod +x build-and-install.sh
./build-and-install.sh 192.168.0.204
```

This builds the APK inside an ephemeral `ghcr.io/cirruslabs/android-sdk:34` container (no local Android SDK needed), installs it onto `192.168.0.204:5555`, registers `.FrameDreamService` as the active screensaver, and opens the Frame immediately.

## Manual Screensaver Commands

```bash
# Test screensaver immediately on the TV
adb -s 192.168.0.204:5555 shell am start -n com.android.systemui/.Somnambulator

# Revert to Google's default Ambient Mode if desired
adb -s 192.168.0.204:5555 shell settings put secure screensaver_components com.google.android.apps.tv.dreamx/.service.DreamxService
```
