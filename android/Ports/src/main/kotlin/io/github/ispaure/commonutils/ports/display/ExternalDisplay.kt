package io.github.ispaure.commonutils.ports.display

import android.app.Activity
import android.app.Presentation
import android.content.Context
import android.graphics.Color
import android.hardware.display.DisplayManager
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.Display
import android.view.Gravity
import android.view.Surface
import android.view.SurfaceHolder
import android.view.SurfaceView
import android.view.View
import android.view.ViewGroup
import android.widget.FrameLayout
import android.widget.TextView
import io.github.ispaure.commonutils.ports.R

/**
 * The game picture on a second display (USB-C, HDMI, a wireless display), the Android
 * counterpart of `CUExternalDisplay`. While [presenting] and a presentation display is
 * connected, a [Presentation] fills it with a surface the renderer draws into; touch,
 * controller and keyboard input stay on the device. Otherwise Android keeps mirroring
 * the device there, which is how the launcher reaches the display.
 *
 * Call [start] and [stop] with the Activity's lifecycle (onStart/onStop). Main thread.
 */
class ExternalDisplay(private val activity: Activity) {
    /** Receives the presentation's drawing surface (pass it to the renderer as an ANativeWindow). */
    interface SurfaceListener {
        fun surfaceAvailable(surface: Surface, width: Int, height: Int)
        fun surfaceDestroyed()
    }

    private val displays = activity.getSystemService(DisplayManager::class.java)
    private var presentation: Presentation? = null
    private var started = false

    var surfaceListener: SurfaceListener? = null

    /** Called when a presentation display connects or goes (show a cover on the device: [coverView]). */
    var attachmentChanged: ((Boolean) -> Unit)? = null

    /**
     * The view the presentation shows. Null (the default): a black view with a
     * [SurfaceView] filling it, reported through [surfaceListener].
     */
    var content: ((Context) -> View)? = null

    /** Whether the game picture goes out (default false: the device is mirrored). */
    var presenting: Boolean = false
        set(value) {
            field = value
            update()
        }

    /** The connected presentation display, if any. */
    val display: Display? get() = displays.getDisplays(DisplayManager.DISPLAY_CATEGORY_PRESENTATION).firstOrNull()

    val attached: Boolean get() = display != null

    private val listener = object : DisplayManager.DisplayListener {
        override fun onDisplayAdded(displayId: Int) = attachment()
        override fun onDisplayRemoved(displayId: Int) = attachment()
        override fun onDisplayChanged(displayId: Int) = update()
    }

    fun start() {
        if (started) return
        started = true
        displays.registerDisplayListener(listener, Handler(Looper.getMainLooper()))
        update()
        if (attached) attachmentChanged?.invoke(true)
    }

    fun stop() {
        if (!started) return
        started = false
        displays.unregisterDisplayListener(listener)
        dismiss()
    }

    /**
     * [DisplayFit.pictureFrame] for a [width] × [height] source on the presentation's
     * surface; null while nothing is presented.
     */
    fun pictureFrame(width: Int, height: Int, slotAspect: Double = 0.0, cropWidth: Int = 0,
                     cropHeight: Int = 0): PictureFrame? {
        val view = presentation?.window?.decorView ?: return null
        if (view.width == 0 || view.height == 0) return null
        return DisplayFit.pictureFrame(width, height, view.width, view.height, slotAspect, cropWidth, cropHeight)
    }

    private fun attachment() {
        update()
        attachmentChanged?.invoke(attached)
    }

    private fun update() {
        val target = display.takeIf { started && presenting && !activity.isFinishing }
        val shown = presentation
        if (shown != null && shown.display.displayId == target?.displayId) return
        dismiss()
        if (target != null) presentation = Screen(target).apply { show() }
    }

    private fun dismiss() {
        presentation?.dismiss()
        presentation = null
    }

    private inner class Screen(display: Display) : Presentation(activity, display) {
        override fun onCreate(savedInstanceState: Bundle?) {
            super.onCreate(savedInstanceState)
            setContentView(content?.invoke(context) ?: surfaceView(context))
        }

        override fun onStop() {
            super.onStop()
            if (presentation === this) presentation = null
        }

        private fun surfaceView(context: Context): View = FrameLayout(context).apply {
            setBackgroundColor(Color.BLACK)
            addView(SurfaceView(context).apply {
                holder.addCallback(object : SurfaceHolder.Callback {
                    override fun surfaceCreated(holder: SurfaceHolder) = Unit
                    override fun surfaceChanged(holder: SurfaceHolder, format: Int, width: Int, height: Int) {
                        surfaceListener?.surfaceAvailable(holder.surface, width, height)
                    }
                    override fun surfaceDestroyed(holder: SurfaceHolder) {
                        surfaceListener?.surfaceDestroyed()
                    }
                })
            }, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        }
    }

    companion object {
        /**
         * A black view with a centered note for the device's game area while the picture
         * is on the display (null [text]: "Playing on the external display").
         */
        fun coverView(context: Context, text: CharSequence? = null): View = TextView(context).apply {
            setBackgroundColor(Color.BLACK)
            setTextColor(Color.WHITE)
            gravity = Gravity.CENTER
            textSize = 17f
            this.text = text ?: context.getString(R.string.cu_external_display_cover)
        }
    }
}
