package io.github.ispaure.commonutils.ports.input

import android.content.Context
import android.os.Build
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager
import android.view.HapticFeedbackConstants
import android.view.View

/**
 * Touch-screen haptics for on-screen controls (mirrors `CUTouchHaptics`): impacts,
 * selection ticks and notifications. An impact with an explicit intensity uses the
 * device's haptic primitives when it has them (API 30+); otherwise feedback goes through
 * [View.performHapticFeedback], which follows the system's touch feedback setting.
 * Devices without a vibrator do nothing. Main thread.
 */
class TouchHaptics(private val view: View) {
    enum class Impact { LIGHT, MEDIUM, HEAVY, SOFT, RIGID }
    enum class Notification { SUCCESS, WARNING, ERROR }

    var enabled: Boolean = true

    private val vibrator: Vibrator? = defaultVibrator(view.context)

    /** [intensity] 0..1; a negative intensity plays the style's default. */
    fun impact(style: Impact, intensity: Float = -1f) {
        if (!enabled) return
        if (intensity >= 0 && playPrimitive(style, intensity)) return
        view.performHapticFeedback(when (style) {
            Impact.LIGHT -> HapticFeedbackConstants.KEYBOARD_TAP
            Impact.SOFT -> HapticFeedbackConstants.CLOCK_TICK
            Impact.MEDIUM -> HapticFeedbackConstants.VIRTUAL_KEY
            Impact.RIGID -> HapticFeedbackConstants.CONTEXT_CLICK
            Impact.HEAVY -> HapticFeedbackConstants.LONG_PRESS
        })
    }

    fun selection() {
        if (enabled) view.performHapticFeedback(HapticFeedbackConstants.CLOCK_TICK)
    }

    fun notify(type: Notification) {
        if (!enabled) return
        val modern = Build.VERSION.SDK_INT >= Build.VERSION_CODES.R
        view.performHapticFeedback(when {
            type == Notification.SUCCESS && modern -> HapticFeedbackConstants.CONFIRM
            type == Notification.SUCCESS -> HapticFeedbackConstants.VIRTUAL_KEY
            modern -> HapticFeedbackConstants.REJECT
            else -> HapticFeedbackConstants.LONG_PRESS
        })
    }

    private fun playPrimitive(style: Impact, intensity: Float): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R) return false
        val primitive = when (style) {
            Impact.LIGHT, Impact.SOFT -> VibrationEffect.Composition.PRIMITIVE_TICK
            Impact.MEDIUM, Impact.RIGID -> VibrationEffect.Composition.PRIMITIVE_CLICK
            Impact.HEAVY -> if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) VibrationEffect.Composition.PRIMITIVE_THUD
                else VibrationEffect.Composition.PRIMITIVE_CLICK
        }
        val device = vibrator?.takeIf { it.hasVibrator() && it.areAllPrimitivesSupported(primitive) } ?: return false
        device.vibrate(VibrationEffect.startComposition().addPrimitive(primitive, intensity.coerceIn(0f, 1f)).compose())
        return true
    }

    private companion object {
        fun defaultVibrator(context: Context): Vibrator? =
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                context.getSystemService(VibratorManager::class.java)?.defaultVibrator
            } else {
                context.getSystemService(Vibrator::class.java)
            }
    }
}
