package io.github.ispaure.commonutils.ports.input

import android.content.Context
import android.content.res.Resources
import android.hardware.input.InputManager
import android.os.Handler
import android.os.Looper
import android.view.InputDevice
import io.github.ispaure.commonutils.ports.R

/** Device kinds (`CU_INPUT_*`) and the pure policies of `CUInputDevices.h`. */
object InputKinds {
    const val KEYBOARD = 1 shl 0
    const val MOUSE = 1 shl 1
    const val GAMEPAD = 1 shl 2

    /** The kinds one device provides, from its sources and keyboard type. */
    fun of(sources: Int, keyboardType: Int, isVirtual: Boolean): Int {
        if (isVirtual) return 0
        fun has(source: Int) = sources and source == source
        var kinds = 0
        if (has(InputDevice.SOURCE_GAMEPAD) || has(InputDevice.SOURCE_JOYSTICK)) kinds = kinds or GAMEPAD
        // Controllers and remotes report keys too; only an alphabetic keyboard is a keyboard.
        if (has(InputDevice.SOURCE_KEYBOARD) && keyboardType == InputDevice.KEYBOARD_TYPE_ALPHABETIC)
            kinds = kinds or KEYBOARD
        if (has(InputDevice.SOURCE_MOUSE) || has(InputDevice.SOURCE_MOUSE_RELATIVE)) kinds = kinds or MOUSE
        return kinds
    }

    /** `cu_input_hardware_covers_touch`: a gamepad, or a keyboard with a mouse, replaces touch controls. */
    fun coversTouch(kinds: Int): Boolean = kinds and GAMEPAD != 0 || (kinds and KEYBOARD != 0 && kinds and MOUSE != 0)

    /**
     * The status line: "Keyboard connected  ·  Mouse disconnected  ·  Xbox Wireless Controller"
     * (`+[CUInputDevices statusStringWithStrings:]`).
     */
    fun statusLine(kinds: Int, controllerName: String?, strings: InputStatusStrings = InputStatusStrings()): String {
        val controller = when {
            kinds and GAMEPAD == 0 -> strings.controllerDisconnected
            strings.showsControllerName && !controllerName.isNullOrBlank() -> controllerName
            else -> strings.controllerConnected
        }
        return listOf(
            if (kinds and KEYBOARD != 0) strings.keyboardConnected else strings.keyboardDisconnected,
            if (kinds and MOUSE != 0) strings.mouseConnected else strings.mouseDisconnected,
            controller,
        ).joinToString(strings.separator)
    }
}

/** The texts of the status line (`CUInputStatusStrings`); [from] reads the module's translatable strings. */
data class InputStatusStrings(
    val keyboardConnected: String = "Keyboard connected",
    val keyboardDisconnected: String = "Keyboard disconnected",
    val mouseConnected: String = "Mouse connected",
    val mouseDisconnected: String = "Mouse disconnected",
    val controllerConnected: String = "Controller connected",
    val controllerDisconnected: String = "Controller disconnected",
    val separator: String = "  ·  ",
    val showsControllerName: Boolean = true,
) {
    companion object {
        fun from(resources: Resources) = InputStatusStrings(
            keyboardConnected = resources.getString(R.string.cu_input_keyboard_connected),
            keyboardDisconnected = resources.getString(R.string.cu_input_keyboard_disconnected),
            mouseConnected = resources.getString(R.string.cu_input_mouse_connected),
            mouseDisconnected = resources.getString(R.string.cu_input_mouse_disconnected),
            controllerConnected = resources.getString(R.string.cu_input_controller_connected),
            controllerDisconnected = resources.getString(R.string.cu_input_controller_disconnected),
        )
    }
}

/** The last input modality (`CUInputKind`). */
enum class InputKind { UNKNOWN, FINGER, CONTROLLER, KEYBOARD_MOUSE }

/**
 * Connected hardware input devices (mirrors `CUInputDevices`): keyboards, mice and
 * game controllers, kept current by an [InputManager] listener while [start]ed. Answers
 * whether hardware can replace the touch overlay, which controller is current (the
 * last one used, else the first) and the status line. Main thread only.
 */
class InputDevices(private val context: Context) : InputManager.InputDeviceListener {
    private val manager = context.getSystemService(InputManager::class.java)
    private var currentId = -1

    /** Called after each connect, disconnect or change, with the device id. */
    var devicesChanged: ((InputDevices, Int) -> Unit)? = null

    var lastInputKind: InputKind = InputKind.UNKNOWN

    /** Kinds present now (`InputKinds` bits). */
    var presentKinds: Int = 0
        private set

    val hardwarePresent: Boolean get() = presentKinds != 0
    val hardwareCoversTouch: Boolean get() = InputKinds.coversTouch(presentKinds)

    /**
     * Hide touch controls when a controller is present and the last input was not a
     * finger, or when a keyboard and a mouse are present.
     */
    val prefersHiddenTouchOverlay: Boolean
        get() = (presentKinds and InputKinds.GAMEPAD != 0 && lastInputKind != InputKind.FINGER) ||
            (presentKinds and InputKinds.KEYBOARD != 0 && presentKinds and InputKinds.MOUSE != 0)

    /** Connected controllers, in device id order. */
    val controllers: List<InputDevice>
        get() = devices().filter { InputKinds.of(it.sources, it.keyboardType, it.isVirtual) and InputKinds.GAMEPAD != 0 }

    /** The controller used last, else the first one connected. */
    val currentController: InputDevice?
        get() = controllers.let { pads -> pads.firstOrNull { it.id == currentId } ?: pads.firstOrNull() }

    /** Starts listening (callbacks on [handler]'s thread, the main thread by default). */
    fun start(handler: Handler = Handler(Looper.getMainLooper())) {
        manager.registerInputDeviceListener(this, handler)
        refresh()
    }

    fun stop() = manager.unregisterInputDeviceListener(this)

    /** Marks [deviceId] as the current controller after input from it. */
    fun noteControllerInput(deviceId: Int) {
        currentId = deviceId
        lastInputKind = InputKind.CONTROLLER
    }

    fun statusLine(strings: InputStatusStrings = InputStatusStrings.from(context.resources)): String =
        InputKinds.statusLine(presentKinds, currentController?.name, strings)

    override fun onInputDeviceAdded(deviceId: Int) = changed(deviceId)
    override fun onInputDeviceRemoved(deviceId: Int) = changed(deviceId)
    override fun onInputDeviceChanged(deviceId: Int) = changed(deviceId)

    private fun changed(deviceId: Int) {
        refresh()
        devicesChanged?.invoke(this, deviceId)
    }

    private fun refresh() {
        presentKinds = devices().fold(0) { kinds, device ->
            kinds or InputKinds.of(device.sources, device.keyboardType, device.isVirtual)
        }
    }

    private fun devices(): List<InputDevice> = manager.inputDeviceIds.asList().mapNotNull { manager.getInputDevice(it) }
}
