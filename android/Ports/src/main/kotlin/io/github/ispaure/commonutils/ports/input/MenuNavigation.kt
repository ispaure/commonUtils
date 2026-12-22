package io.github.ispaure.commonutils.ports.input

import android.os.SystemClock
import android.view.InputDevice
import android.view.KeyEvent
import android.view.MotionEvent
import io.github.ispaure.commonutils.ports.CorePorts

/**
 * Menu navigation configuration (`cu_menu_nav_config`). The defaults are NOLF2's: the
 * left stick counts past .65, no auto-repeat, the six basic events.
 */
data class MenuNavigationConfig(
    val stickThreshold: Float = 0.65f,
    /** Seconds before a held event repeats; 0 = no repeat. */
    val repeatDelay: Double = 0.0,
    /** Seconds between repeats; 0 = no repeat. */
    val repeatInterval: Double = 0.0,
    val repeatMask: Int = MenuEvent.DIRECTIONS,
    val eventMask: Int = MenuEvent.BASIC,
)

/**
 * Menu events from a game controller or a hardware keyboard (mirrors `CUMenuNavigation`
 * and `CUMenuKeyboard`). Controller input goes through the C core (`cu_menu_nav_*`):
 * edges from a held mask, the first frame on a new controller never fires, optional
 * repeat. Keyboard keys fire once per press. [handler] receives one event at a time in
 * NOLF2's priority (back, activate, up, down, left, right).
 *
 * Feed it the Activity's or a view's key and generic motion events and call [tick] every
 * frame for repeats. Main thread only; [close] frees the native state.
 */
class MenuNavigation(config: MenuNavigationConfig = MenuNavigationConfig()) : AutoCloseable {
    private var handle: Long = run {
        CorePorts.load()
        nativeCreate(config.stickThreshold, config.repeatDelay, config.repeatInterval, config.repeatMask,
            config.eventMask)
    }
    private var sample = PadSample()

    /** Called with each menu event. */
    var handler: ((Int) -> Unit)? = null

    /** Called when the sampled controller changes (null: none), before its first event. */
    var deviceChanged: ((InputDevice?) -> Unit)? = null

    /** When set and false, input is sampled but nothing is dispatched (a dialog is up). */
    var shouldDispatch: (() -> Boolean)? = null

    /** The Android id of the controller sampled last, or -1. */
    var deviceId: Int = -1
        private set

    /** Handles a key event; returns whether it was a menu key (consume it then). */
    fun onKeyEvent(event: KeyEvent): Boolean {
        if (isController(event.device)) {
            if (event.action != KeyEvent.ACTION_DOWN && event.action != KeyEvent.ACTION_UP) return false
            val known = sampleFor(event.deviceId).key(event.keyCode, event.action == KeyEvent.ACTION_DOWN)
            if (known) step(now(event.eventTime))
            return known
        }
        val menu = GamepadKeys.keyboardEvent(event.keyCode)
        if (menu == 0) return false
        if (event.action == KeyEvent.ACTION_DOWN && event.repeatCount == 0 && dispatching()) handler?.invoke(menu)
        return true
    }

    /** Handles a joystick motion event (left stick, hat, triggers); returns whether it used it. */
    fun onMotionEvent(event: MotionEvent): Boolean {
        if (!event.isFromSource(InputDevice.SOURCE_JOYSTICK) || event.action != MotionEvent.ACTION_MOVE) return false
        sampleFor(event.deviceId).motion(event.getAxisValue(MotionEvent.AXIS_X), event.getAxisValue(MotionEvent.AXIS_Y),
            event.getAxisValue(MotionEvent.AXIS_HAT_X), event.getAxisValue(MotionEvent.AXIS_HAT_Y),
            maxOf(event.getAxisValue(MotionEvent.AXIS_LTRIGGER), event.getAxisValue(MotionEvent.AXIS_BRAKE)),
            maxOf(event.getAxisValue(MotionEvent.AXIS_RTRIGGER), event.getAxisValue(MotionEvent.AXIS_GAS)))
        step(now(event.eventTime))
        return true
    }

    /** One frame without new input: held events repeat when the configuration says so. */
    fun tick(now: Double = now(SystemClock.uptimeMillis())) {
        if (deviceId >= 0) step(now)
    }

    /** The controller [id] disconnected: navigation forgets it. */
    fun deviceRemoved(id: Int) {
        if (id != deviceId) return
        deviceId = -1
        sample = PadSample()
        step(now(SystemClock.uptimeMillis()))
    }

    /** Forgets held input and the device (navigation stopped). */
    fun reset() {
        nativeReset(handle)
        deviceId = -1
        sample = PadSample()
    }

    override fun close() {
        if (handle != 0L) nativeDestroy(handle)
        handle = 0
    }

    private fun sampleFor(id: Int): PadSample {
        if (id != deviceId) {
            deviceId = id
            sample = PadSample()
        }
        return sample
    }

    private fun dispatching() = shouldDispatch?.invoke() != false

    private fun step(now: Double) {
        if (handle == 0L) return
        // The core's device 0 means none; Android ids start at 0.
        val device = if (deviceId < 0) 0L else deviceId + 1L
        val result = nativeStep(handle, device, sample.buttons, sample.stickX, sample.stickY, now)
        if (result < 0) deviceChanged?.invoke(if (deviceId < 0) null else InputDevice.getDevice(deviceId))
        if (!dispatching()) return
        val event = nativeFirst(result and Int.MAX_VALUE)
        if (event != 0) handler?.invoke(event)
    }

    companion object {
        /** A gamepad or joystick (not a keyboard, even when it also reports keys). */
        fun isController(device: InputDevice?): Boolean = device != null && !device.isVirtual &&
            (device.supportsSource(InputDevice.SOURCE_GAMEPAD) || device.supportsSource(InputDevice.SOURCE_JOYSTICK))

        private fun now(uptimeMillis: Long) = uptimeMillis / 1000.0

        @JvmStatic private external fun nativeCreate(threshold: Float, repeatDelay: Double, repeatInterval: Double,
                                                     repeatMask: Int, eventMask: Int): Long
        @JvmStatic private external fun nativeDestroy(handle: Long)
        @JvmStatic private external fun nativeReset(handle: Long)
        @JvmStatic private external fun nativeStep(handle: Long, device: Long, buttons: Int, stickX: Float,
                                                   stickY: Float, now: Double): Int
        @JvmStatic private external fun nativeFirst(pressed: Int): Int
    }
}
