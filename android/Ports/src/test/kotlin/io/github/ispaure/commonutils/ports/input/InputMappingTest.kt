package io.github.ispaure.commonutils.ports.input

import android.view.InputDevice
import android.view.KeyEvent
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** Key, axis and device mapping (Android constants are compile-time values, so no device is needed). */
class InputMappingTest {
    // Every key code Android defines so far (KeyEvent.getMaxKeyCode() is a device call).
    private val keyCodes = 0..511

    @Test fun gamepadMenuBits() {
        assertEquals(MenuEvent.ACTIVATE, GamepadKeys.menuBit(KeyEvent.KEYCODE_BUTTON_A))
        assertEquals(MenuEvent.ACTIVATE, GamepadKeys.menuBit(KeyEvent.KEYCODE_DPAD_CENTER))
        assertEquals(MenuEvent.BACK, GamepadKeys.menuBit(KeyEvent.KEYCODE_BUTTON_B))
        assertEquals(MenuEvent.PAGE_NEXT, GamepadKeys.menuBit(KeyEvent.KEYCODE_BUTTON_R2))
        assertEquals(MenuEvent.OPTIONS, GamepadKeys.menuBit(KeyEvent.KEYCODE_BUTTON_SELECT))
        assertEquals(0, GamepadKeys.menuBit(KeyEvent.KEYCODE_BUTTON_THUMBL))
        assertEquals(0, GamepadKeys.menuBit(KeyEvent.KEYCODE_ENTER))
        // Every menu bit has exactly one gamepad button (D-pad center doubles A).
        val bits = keyCodes.map(GamepadKeys::menuBit).filter { it != 0 }
        assertEquals(0x3FFF, bits.fold(0, Int::or))
        assertEquals(15, bits.size)
    }

    @Test fun padBits() {
        assertEquals(PadButton.A, GamepadKeys.padBit(KeyEvent.KEYCODE_BUTTON_A))
        assertEquals(PadButton.LEFT_STICK, GamepadKeys.padBit(KeyEvent.KEYCODE_BUTTON_THUMBL))
        assertEquals(PadButton.HOME, GamepadKeys.padBit(KeyEvent.KEYCODE_BUTTON_MODE))
        assertEquals(0x1FFFF, keyCodes.map(GamepadKeys::padBit).fold(0, Int::or))
    }

    @Test fun keyboard() {
        assertEquals(MenuEvent.ACTIVATE, GamepadKeys.keyboardEvent(KeyEvent.KEYCODE_NUMPAD_ENTER))
        assertEquals(MenuEvent.BACK, GamepadKeys.keyboardEvent(KeyEvent.KEYCODE_ESCAPE))
        assertEquals(MenuEvent.BACK, GamepadKeys.keyboardEvent(KeyEvent.KEYCODE_BACK))
        assertEquals(MenuEvent.LEFT, GamepadKeys.keyboardEvent(KeyEvent.KEYCODE_DPAD_LEFT))
        assertEquals(0, GamepadKeys.keyboardEvent(KeyEvent.KEYCODE_SPACE))
    }

    @Test fun padSampleHeldState() {
        val pad = PadSample()
        assertTrue(pad.key(KeyEvent.KEYCODE_BUTTON_A, down = true))
        assertFalse(pad.key(KeyEvent.KEYCODE_VOLUME_UP, down = true))
        pad.motion(x = 0.3f, y = 0.8f, hatX = -1f, hatY = 0f, leftTrigger = 0.2f, rightTrigger = 0.9f)
        assertEquals(MenuEvent.ACTIVATE or MenuEvent.LEFT or MenuEvent.PAGE_NEXT, pad.buttons)
        assertEquals(0.3f, pad.stickX, 0f)
        assertEquals(-0.8f, pad.stickY, 0f)   // Android +y down, the core +y up
        pad.key(KeyEvent.KEYCODE_BUTTON_A, down = false)
        pad.motion(0f, 0f, 0f, 1f, 0f, 0f)
        assertEquals(MenuEvent.DOWN, pad.buttons)
    }

    @Test fun deviceKinds() {
        assertEquals(InputKinds.GAMEPAD, InputKinds.of(InputDevice.SOURCE_GAMEPAD or InputDevice.SOURCE_JOYSTICK or
            InputDevice.SOURCE_KEYBOARD, InputDevice.KEYBOARD_TYPE_NON_ALPHABETIC, isVirtual = false))
        assertEquals(InputKinds.KEYBOARD, InputKinds.of(InputDevice.SOURCE_KEYBOARD, InputDevice.KEYBOARD_TYPE_ALPHABETIC,
            isVirtual = false))
        assertEquals(0, InputKinds.of(InputDevice.SOURCE_KEYBOARD, InputDevice.KEYBOARD_TYPE_ALPHABETIC, isVirtual = true))
        assertEquals(InputKinds.MOUSE, InputKinds.of(InputDevice.SOURCE_MOUSE, InputDevice.KEYBOARD_TYPE_NONE, false))
        assertEquals(0, InputKinds.of(InputDevice.SOURCE_TOUCHSCREEN, InputDevice.KEYBOARD_TYPE_NONE, false))
        assertTrue(InputKinds.coversTouch(InputKinds.GAMEPAD))
        assertTrue(InputKinds.coversTouch(InputKinds.KEYBOARD or InputKinds.MOUSE))
        assertFalse(InputKinds.coversTouch(InputKinds.KEYBOARD))
        assertFalse(InputKinds.coversTouch(InputKinds.MOUSE))
    }

    @Test fun statusLine() {
        assertEquals("Keyboard disconnected  ·  Mouse disconnected  ·  Controller disconnected",
            InputKinds.statusLine(0, "Xbox Wireless Controller"))
        assertEquals("Keyboard connected  ·  Mouse connected  ·  Xbox Wireless Controller",
            InputKinds.statusLine(InputKinds.KEYBOARD or InputKinds.MOUSE or InputKinds.GAMEPAD, "Xbox Wireless Controller"))
        assertEquals("Keyboard disconnected  ·  Mouse disconnected  ·  Controller connected",
            InputKinds.statusLine(InputKinds.GAMEPAD, null))
        assertEquals("Keyboard disconnected  ·  Mouse disconnected  ·  Controller connected",
            InputKinds.statusLine(InputKinds.GAMEPAD, "Pad", InputStatusStrings(showsControllerName = false)))
    }
}
