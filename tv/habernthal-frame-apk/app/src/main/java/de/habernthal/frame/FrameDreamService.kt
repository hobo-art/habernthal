package de.habernthal.frame

import android.service.dreams.DreamService
import android.webkit.WebView

/**
 * Native Android TV / Google TV Ambient Mode (DreamService) screensaver.
 * Enable via ADB:
 *   adb shell settings put secure screensaver_components de.habernthal.frame/.FrameDreamService
 *   adb shell settings put secure screensaver_enabled 1
 */
class FrameDreamService : DreamService() {
    private var webView: WebView? = null

    override fun onAttachedToWindow() {
        super.onAttachedToWindow()
        isInteractive = false
        isFullscreen = true
        isScreenBright = true

        val wv = FrameWebView.create(this)
        webView = wv
        setContentView(wv)
    }

    override fun onDreamingStopped() {
        webView?.onPause()
        super.onDreamingStopped()
    }

    override fun onDetachedFromWindow() {
        webView?.destroy()
        webView = null
        super.onDetachedFromWindow()
    }
}
