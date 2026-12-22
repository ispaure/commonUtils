package io.github.ispaure.commonutils.ports.input

import android.os.Build
import android.os.CombinedVibration
import android.os.VibrationEffect
import android.os.Vibrator
import android.view.InputDevice
import kotlin.math.roundToInt

/**
 * Game controller rumble on the controller's own motors (the continuous part of
 * `CUControllerHaptics`, FlatOut 2's model): set a level 0..1 every frame, or separate
 * low (heavy, left handle) and high (light, right handle) levels where the controller
 * exposes two motors (API 31+); 0 stops. A request is sent only when the motor strength
 * changes. Needs the VIBRATE permission (in this module's manifest). Main thread.
 */
class ControllerHaptics {
    /** False stops the motors and ignores requests. */
    var enabled: Boolean = true
        set(value) {
            if (!value) stop()
            field = value
        }

    /** The controller that rumbles; changing it stops the previous one. */
    var device: InputDevice? = null
        set(value) {
            if (value?.id == field?.id) return
            stop()
            field = value
        }

    private var sent = intArrayOf(0, 0)

    /** The controller has separate left and right motors. */
    val supportsDualMotors: Boolean
        get() = Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && (device?.vibratorManager?.vibratorIds?.size ?: 0) >= 2

    /** Continuous rumble 0..1 on every motor. */
    fun setLevel(level: Float) = setLevels(level, level)

    /** Low- and high-frequency levels 0..1; one motor takes the stronger of the two. */
    fun setLevels(low: Float, high: Float) {
        if (!enabled) return
        val target = if (supportsDualMotors) intArrayOf(amplitude(low), amplitude(high))
            else amplitude(maxOf(low, high)).let { intArrayOf(it, it) }
        if (target.contentEquals(sent)) return
        sent = target
        if (target.all { it == 0 }) cancel() else rumble(target[0], target[1])
    }

    /** A single pulse of [intensity] for [milliseconds]. */
    fun pulse(intensity: Float, milliseconds: Long) {
        val amplitude = amplitude(intensity)
        if (!enabled || amplitude == 0 || milliseconds <= 0) return
        val effect = VibrationEffect.createOneShot(milliseconds, amplitude)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            device?.vibratorManager?.vibrate(CombinedVibration.createParallel(effect))
        } else {
            legacyVibrator()?.vibrate(effect)
        }
        sent = intArrayOf(0, 0)
    }

    /** Stops the motors; keeps [device]. */
    fun stop() {
        if (sent.any { it != 0 }) cancel()
        sent = intArrayOf(0, 0)
    }

    private fun rumble(low: Int, high: Int) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            val manager = device?.vibratorManager ?: return
            val ids = manager.vibratorIds.sorted()
            if (ids.size >= 2) {
                // Controller motors are listed strong (left) first, as the kernel's ff-memless.
                val combined = CombinedVibration.startParallel()
                if (low > 0) combined.addVibrator(ids[0], loop(low))
                if (high > 0) combined.addVibrator(ids[1], loop(high))
                manager.vibrate(combined.combine())
            } else if (ids.isNotEmpty()) {
                manager.vibrate(CombinedVibration.createParallel(loop(low)))
            }
        } else {
            legacyVibrator()?.vibrate(loop(low))
        }
    }

    private fun cancel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) device?.vibratorManager?.cancel()
        else legacyVibrator()?.cancel()
    }

    @Suppress("DEPRECATION")   // InputDevice.getVibrator: the only controller motor API before 31
    private fun legacyVibrator(): Vibrator? = device?.vibrator?.takeIf { it.hasVibrator() }

    private companion object {
        // A level as a motor amplitude 1..255 (0: off).
        fun amplitude(level: Float): Int = (level.coerceIn(0f, 1f) * 255).roundToInt()

        // Constant strength until cancelled: one long segment, repeated.
        fun loop(amplitude: Int): VibrationEffect =
            VibrationEffect.createWaveform(longArrayOf(0, 5000), intArrayOf(0, amplitude), 1)
    }
}
