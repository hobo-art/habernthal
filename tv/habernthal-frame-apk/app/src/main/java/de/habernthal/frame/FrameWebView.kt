package de.habernthal.frame

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Color
import android.os.Handler
import android.os.Looper
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient

/**
 * Shared hardened WebView factory for both FrameActivity (launcher / adb launch)
 * and FrameDreamService (native Google TV Ambient Mode / DreamService screensaver).
 */
object FrameWebView {
    @SuppressLint("SetJavaScriptEnabled")
    fun create(context: Context, url: String = BuildConfig.FRAME_URL): WebView {
        val retryHandler = Handler(Looper.getMainLooper())
        return WebView(context).apply {
            setBackgroundColor(Color.parseColor("#14120F"))
            isVerticalScrollBarEnabled = false
            isHorizontalScrollBarEnabled = false
            overScrollMode = WebView.OVER_SCROLL_NEVER

            settings.apply {
                javaScriptEnabled = true
                domStorageEnabled = true
                mediaPlaybackRequiresUserGesture = false // allows 720p Heidelberg Altstadt HLS autoplay
                useWideViewPort = true
                loadWithOverviewMode = true
                cacheMode = WebSettings.LOAD_NO_CACHE
                mixedContentMode = WebSettings.MIXED_CONTENT_ALWAYS_ALLOW
            }

            webChromeClient = WebChromeClient()
            webViewClient = object : WebViewClient() {
                override fun onReceivedError(
                    view: WebView,
                    request: WebResourceRequest,
                    error: WebResourceError
                ) {
                    if (request.isForMainFrame) {
                        // Gently retry if the Brain is rebooting or Wi-Fi is waking up
                        retryHandler.removeCallbacksAndMessages(null)
                        retryHandler.postDelayed({ view.loadUrl(url) }, 5000L)
                    }
                }
            }

            loadUrl(url)
        }
    }
}
