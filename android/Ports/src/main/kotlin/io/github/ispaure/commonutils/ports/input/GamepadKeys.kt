package io.github.ispaure.commonutils.ports.input

import android.view.KeyEvent

/** Menu event bits of `CUMenuNav.h` (`CU_MENU_*`). */
object MenuEvent {
    const val ACTIVATE = 1 shl 0        // A / Return / keypad Enter
    const val BACK = 1 shl 1            // B / Escape / Back
    const val UP = 1 shl 2
    const val DOWN = 1 shl 3
    const val LEFT = 1 shl 4
    const val RIGHT = 1 shl 5
    const val PREVIOUS = 1 shl 6        // left shoulder
    const val NEXT = 1 shl 7            // right shoulder
    const val PAGE_PREVIOUS = 1 shl 8   // left trigger
    const val PAGE_NEXT = 1 shl 9       // right trigger
    const val ALTERNATE = 1 shl 10      // X
    const val DETAIL = 1 shl 11         // Y
    const val MENU = 1 shl 12           // Start / Menu
    const val OPTIONS = 1 shl 13        // Select / View
    const val DIRECTIONS = UP or DOWN or LEFT or RIGHT
    /** The six basic menu events (the default event mask). */
    const val BASIC = ACTIVATE or BACK or DIRECTIONS
}

/** Gamepad button bits of `CUInputDevices.h` (`CU_PAD_*`), for engines reading a controller. */
object PadButton {
    const val A = 1 shl 0
    const val B = 1 shl 1
    const val X = 1 shl 2
    const val Y = 1 shl 3
    const val UP = 1 shl 4
    const val DOWN = 1 shl 5
    const val LEFT = 1 shl 6
    const val RIGHT = 1 shl 7
    const val LEFT_SHOULDER = 1 shl 8
    const val RIGHT_SHOULDER = 1 shl 9
    const val LEFT_TRIGGER = 1 shl 10
    const val RIGHT_TRIGGER = 1 shl 11
    const val LEFT_STICK = 1 shl 12
    const val RIGHT_STICK = 1 shl 13
    const val MENU = 1 shl 14
    const val OPTIONS = 1 shl 15
    const val HOME = 1 shl 16
}

/**
 * Android key codes and axes in the core's terms. Pure: no device access, so ports and
 * tests can use it anywhere.
 */
object GamepadKeys {
    /** Analog triggers and hat axes past this count as pressed. */
    const val PRESS_THRESHOLD = 0.5f

    /** The `CU_PAD_*` bit of a gamepad key, or 0. */
    fun padBit(keyCode: Int): Int = when (keyCode) {
        KeyEvent.KEYCODE_BUTTON_A -> PadButton.A
        KeyEvent.KEYCODE_BUTTON_B -> PadButton.B
        KeyEvent.KEYCODE_BUTTON_X -> PadButton.X
        KeyEvent.KEYCODE_BUTTON_Y -> PadButton.Y
        KeyEvent.KEYCODE_DPAD_UP -> PadButton.UP
        KeyEvent.KEYCODE_DPAD_DOWN -> PadButton.DOWN
        KeyEvent.KEYCODE_DPAD_LEFT -> PadButton.LEFT
        KeyEvent.KEYCODE_DPAD_RIGHT -> PadButton.RIGHT
        KeyEvent.KEYCODE_BUTTON_L1 -> PadButton.LEFT_SHOULDER
        KeyEvent.KEYCODE_BUTTON_R1 -> PadButton.RIGHT_SHOULDER
        KeyEvent.KEYCODE_BUTTON_L2 -> PadButton.LEFT_TRIGGER
        KeyEvent.KEYCODE_BUTTON_R2 -> PadButton.RIGHT_TRIGGER
        KeyEvent.KEYCODE_BUTTON_THUMBL -> PadButton.LEFT_STICK
        KeyEvent.KEYCODE_BUTTON_THUMBR -> PadButton.RIGHT_STICK
        KeyEvent.KEYCODE_BUTTON_START -> PadButton.MENU
        KeyEvent.KEYCODE_BUTTON_SELECT -> PadButton.OPTIONS
        KeyEvent.KEYCODE_BUTTON_MODE -> PadButton.HOME
        else -> 0
    }

    /** The `CU_MENU_*` bit a held gamepad key contributes (GameController's mapping), or 0. */
    fun menuBit(keyCode: Int): Int = when (keyCode) {
        KeyEvent.KEYCODE_BUTTON_A, KeyEvent.KEYCODE_DPAD_CENTER -> MenuEvent.ACTIVATE
        KeyEvent.KEYCODE_BUTTON_B -> MenuEvent.BACK
        KeyEvent.KEYCODE_DPAD_UP -> MenuEvent.UP
        KeyEvent.KEYCODE_DPAD_DOWN -> MenuEvent.DOWN
        KeyEvent.KEYCODE_DPAD_LEFT -> MenuEvent.LEFT
        KeyEvent.KEYCODE_DPAD_RIGHT -> MenuEvent.RIGHT
        KeyEvent.KEYCODE_BUTTON_L1 -> MenuEvent.PREVIOUS
        KeyEvent.KEYCODE_BUTTON_R1 -> MenuEvent.NEXT
        KeyEvent.KEYCODE_BUTTON_L2 -> MenuEvent.PAGE_PREVIOUS
        KeyEvent.KEYCODE_BUTTON_R2 -> MenuEvent.PAGE_NEXT
        KeyEvent.KEYCODE_BUTTON_X -> MenuEvent.ALTERNATE
        KeyEvent.KEYCODE_BUTTON_Y -> MenuEvent.DETAIL
        KeyEvent.KEYCODE_BUTTON_START -> MenuEvent.MENU
        KeyEvent.KEYCODE_BUTTON_SELECT -> MenuEvent.OPTIONS
        else -> 0
    }

    /**
     * The menu event of a hardware keyboard key (`CUMenuKeyboard`: arrows, Return,
     * keypad Enter, Escape), plus the system Back key; 0 if unmapped.
     */
    fun keyboardEvent(keyCode: Int): Int = when (keyCode) {
        KeyEvent.KEYCODE_DPAD_UP -> MenuEvent.UP
        KeyEvent.KEYCODE_DPAD_DOWN -> MenuEvent.DOWN
        KeyEvent.KEYCODE_DPAD_LEFT -> MenuEvent.LEFT
        KeyEvent.KEYCODE_DPAD_RIGHT -> MenuEvent.RIGHT
        KeyEvent.KEYCODE_ENTER, KeyEvent.KEYCODE_NUMPAD_ENTER, KeyEvent.KEYCODE_DPAD_CENTER -> MenuEvent.ACTIVATE
        KeyEvent.KEYCODE_ESCAPE, KeyEvent.KEYCODE_BACK -> MenuEvent.BACK
        else -> 0
    }

    /** D-pad bits from hat axes (Android: +y down). */
    fun hatBits(hatX: Float, hatY: Float): Int =
        (if (hatX < -PRESS_THRESHOLD) MenuEvent.LEFT else 0) or (if (hatX > PRESS_THRESHOLD) MenuEvent.RIGHT else 0) or
            (if (hatY < -PRESS_THRESHOLD) MenuEvent.UP else 0) or (if (hatY > PRESS_THRESHOLD) MenuEvent.DOWN else 0)

    /** Trigger bits from analog trigger axes. */
    fun triggerBits(left: Float, right: Float): Int =
        (if (left > PRESS_THRESHOLD) MenuEvent.PAGE_PREVIOUS else 0) or (if (right > PRESS_THRESHOLD) MenuEvent.PAGE_NEXT else 0)
}

/**
 * The held state of one controller for menu navigation, built from its key and motion
 * events: digital `CU_MENU_*` bits plus the left stick in the core's convention (+y up).
 */
class PadSample {
    private var keys = 0
    private var axes = 0

    var stickX = 0f
        private set
    var stickY = 0f
        private set

    /** Held `CU_MENU_*` bits (keys, hat and triggers; the stick is the core's to threshold). */
    val buttons: Int get() = keys or axes

    /** Records a key; returns whether it is a menu button. */
    fun key(keyCode: Int, down: Boolean): Boolean {
        val bit = GamepadKeys.menuBit(keyCode)
        keys = if (down) keys or bit else keys and bit.inv()
        return bit != 0
    }

    /** Records the axes of a joystick motion event (Android: +y down). */
    fun motion(x: Float, y: Float, hatX: Float, hatY: Float, leftTrigger: Float, rightTrigger: Float) {
        stickX = x
        stickY = -y
        axes = GamepadKeys.hatBits(hatX, hatY) or GamepadKeys.triggerBits(leftTrigger, rightTrigger)
    }
}
