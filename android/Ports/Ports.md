# Android ports

For developers of the Android game ports. After reading this you can give a port
the launcher, settings, input, retail import, diagnostics and external display
behaviour players know from the iOS builds. The module is the Android counterpart of the [Apple frontends](../../apple/Ports/Ports.md):
Kotlin on plain Android Views, with the platform-neutral rules (menu navigation,
redaction, the session journal, display fit) in the shared [port core](../../ports/Ports.md),
reached through a small JNI library.

Targets: Android 10 (API 29) and later, arm64, built with compileSdk 36 and AGP 9.3
(built-in Kotlin, JDK 17). Dependencies: `androidx.core` only. No Compose, no
Material, no other third-party code.

## Adding it to a port

The module is the Gradle library `android/Ports` (namespace
`io.github.ispaure.commonutils.ports`). It has no native build of its own; the app's
CMake builds `libcu_ports.so` from the core and the JNI glue.

```kotlin
// settings.gradle.kts
include(":commonutils-ports")
project(":commonutils-ports").projectDir = file("vendor/commonUtils/android/Ports")

// app/build.gradle.kts
dependencies { implementation(project(":commonutils-ports")) }
```

```cmake
# The app's native CMakeLists.txt
include(${COMMON_UTILS}/android/Ports/jni/cu_ports.cmake)
cu_ports_android_library(cu_ports)
target_link_libraries(main PRIVATE cu_ports)   # when the game calls the core too
```

`CorePorts.load()` loads the library; the classes that need it call it themselves.
Pure classes (redaction, reports, retail import, settings store, key mapping) work
without it, also in JVM unit tests. The module's manifest adds the `VIBRATE`
permission and a private `FileProvider` (authority `<applicationId>.commonutils.files`)
that serves diagnostics reports only.

## Packages

| Package | Mirrors (iOS) | Classes |
| --- | --- | --- |
| `input` | `CUMenuNavigation`, `CUMenuKeyboard`, `CUInputDevices`, `CUControllerHaptics`, `CUTouchHaptics` | `MenuNavigation`, `MenuEvent`, `PadButton`, `GamepadKeys`, `PadSample`, `InputDevices`, `InputKinds`, `InputStatusStrings`, `ControllerHaptics`, `TouchHaptics` |
| `launcher` | `CULauncher`, `CULauncherBuilder`, `CULauncherDelegate`, `CUSettingsStore`, `CULauncherStyle` | `Launcher`, `LauncherBuilder`, `LauncherDelegate`, `LauncherHost`, `ActivityFolderPicker`, `SettingsCategory`, `SettingsStore`, `PreferenceStorage`, `LauncherStyle`, `LauncherPalette`, `LauncherLayoutRule`, `LauncherRow` |
| `retail` | `CURetailImport` | `RetailStore`, `RetailImportManifest`, `RetailImportOptions`, `RetailImportError`, `RetailImportException`, `RetailSource`, `FolderSource`, `DocumentTreeSource` |
| `diagnostics` | `CUDiagnosticsSession`, `CUDiagnosticsRedaction` | `Diagnostics`, `DiagnosticsRedaction`, `DiagnosticsReport`, `DiagnosticsSharing`, `DiagnosticsFileProvider` |
| `display` | `CUExternalDisplay`, `CUDisplayFit.h` | `ExternalDisplay`, `DisplayFit`, `PictureFrame` |
| (root) | `NSProgress` | `CorePorts`, `TaskProgress` |

Texts the players see are Android string resources (`res/values/strings.xml`,
`cu_*`) with the iOS English wording, so a port translates them the Android way.

## Input

`MenuNavigation` turns controller and keyboard events into menu events
(`MenuEvent`: activate, back, the four directions, shoulders, triggers, X, Y, menu,
options). Controllers go through the core's `cu_menu_nav`: the left stick counts past
.65, the first frame on a newly used controller never fires, repeat is optional
(`MenuNavigationConfig`). Hardware keyboard arrows, Enter, keypad Enter and Escape
fire once per press. Feed it `KeyEvent`s and joystick `MotionEvent`s and call `tick()`
each frame; close it when done.

`InputDevices` follows connected keyboards, mice and controllers through
`InputManager`. It answers whether hardware replaces the touch overlay
(`hardwareCoversTouch`: a controller, or a keyboard with a mouse), which controller
is current, and the status line `Keyboard connected  ·  Mouse disconnected  ·  <controller>`.
`GamepadKeys.padBit` maps key codes to the core's `CU_PAD_*` bits for engines that
read a controller directly.

`ControllerHaptics` drives the controller's own motors: a continuous level per frame,
or low and high levels on two motors (API 31+). `TouchHaptics` gives on-screen
controls impacts, selection ticks and notifications.

## Launcher

`Launcher` is a `FrameLayout` with the iOS launcher's screens and rules: the home
title card with Play (primary and focused when ready), Import Game Files (primary when
Play is not ready) with progress and Cancel Import, the port's home actions, a links
card (Settings, category shortcuts, About & Diagnostics), the connected-input line and
notices. Settings use the six `SettingsCategory` pages, with the category rail beside
the page from 620 dp of usable width (`LauncherLayoutRule`, the iOS 620 pt rule) and a
category index with summaries below it or at accessibility font scales. Pages pushed
with `pushPage` get Back; key-capture pages get Cancel. `showPauseSettings()` opens
quick settings over a paused game, with Resume game.

Touch, keyboard and controller share one focus order, drawn as a ring: up and down
step through it, left from the page goes to the selected rail category, right from the
rail to the page, A or Enter activate, B, Escape or Back go back. System Back (and
predictive back from API 33) goes back while there is a page to leave and leaves the
app from home.

`backgroundImage` and `portraitBackgroundImage` (drawable resources, 3:2 and 2:3 WebP in
`drawable-nodpi`) put art behind the pages: the portrait one in a window taller than
wide, scaled to fill the window with the insets included, at 70% on the home page and
20% on the others, and not in pause settings.

A port supplies a `SettingsStore` (its option defaults; values in SharedPreferences,
doubles stored as text), a `LauncherDelegate` (`buildCategory` builds each page with
`LauncherBuilder`: `section`, `choice`, `toggle`, `stepper`, `sensitivity`, `button`,
`page`, `note`, `heading`, `addFocusable`, `inputStatus`) and the callbacks.

### Wiring a game Activity

```kotlin
class LauncherActivity : Activity(), LauncherDelegate {
    private val picker = ActivityFolderPicker(this)
    private lateinit var launcher: Launcher
    private val store by lazy { RetailStore(File(filesDir, "retail")) }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        launcher = Launcher(this, SettingsStore(this, "Game", GameOptions.defaults))
        launcher.delegate = this
        launcher.host = picker
        launcher.gameTitle = "My Game"
        launcher.play = { startActivity(Intent(this, GameActivity::class.java)); finish() }
        launcher.importFolder = { tree, progress, done ->
            store.importInBackground(DocumentTreeSource(contentResolver, tree), manifest,
                options.withResources(resources), progress, mainExecutor) { failure ->
                done(failure?.message ?: "Game files imported.")
            }
        }
        launcher.exportDiagnostics = { note -> report.write(details(), note) }
        setContentView(launcher)
        launcher.showHome()
    }

    override fun willShowHome(launcher: Launcher) {
        launcher.importAvailable = true
        launcher.playReady = store.hasVerifiedImport(manifest)
    }

    override fun buildCategory(launcher: Launcher, category: SettingsCategory, builder: LauncherBuilder) {
        if (category == SettingsCategory.Display) builder.choice("Frame rate", "GameFrameRate", listOf(30, 60), listOf("30", "60"))
    }

    override fun onResume() { super.onResume(); launcher.setNavigationActive(true) }
    override fun onPause() { launcher.setNavigationActive(false); super.onPause() }
    override fun onDestroy() { launcher.close(); super.onDestroy() }

    @Deprecated("Framework Activity result")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        if (!picker.onActivityResult(requestCode, resultCode, data)) super.onActivityResult(requestCode, resultCode, data)
    }
}
```

An AndroidX `ComponentActivity` can implement `LauncherHost` with
`registerForActivityResult(ActivityResultContracts.OpenDocumentTree())` instead of
`ActivityFolderPicker`. For pause settings, the game Activity adds a `Launcher` over
its surface, calls `showPauseSettings()` and removes it in `dismissSettings`.

## Retail import

`RetailStore` copies and verifies the player's own game files from a `RetailSource`
against a `RetailImportManifest` (the same JSON and the same errors 1 to 12 as iOS):
it stages them in `Pending`, writes the receipt and only then publishes `Pending` as
`Active` (keeping the previous import until the new one is in place). An interrupted
publish is repaired on the next import or `discardInterruptedImport()`; a second
import at the same time fails with Busy. `DocumentTreeSource` reads the folder the
player picked (Storage Access Framework); `FolderSource` reads a local folder.
`importInBackground` runs on its own thread and completes on the given executor;
`TaskProgress` reports progress and cancels.

## Diagnostics

`Diagnostics` starts and writes the core's crash-safe session journal (JSON Lines or
text), with `DiagnosticsRedaction` rules (`forContext` replaces the app's install and
data folders); it reports how the previous session ended. `DiagnosticsReport` writes a
shareable report from the newest launch logs (redacted tails, the player's note,
privacy note) and `DiagnosticsSharing.share` hands it to the share sheet through the
module's `FileProvider`. The journal format is the [Diagnostics guide](../../apple/Ports/Diagnostics/Diagnostics.md)'s.

## External display

`ExternalDisplay` shows the game picture on a presentation display (USB-C, HDMI,
wireless) through a `Presentation` with a `SurfaceView` whose surface goes to the
renderer; touch and controller input stay on the device, and Android mirrors the
device there while nothing is presented. `DisplayFit.pictureFrame` is the core's
picture-frame math; `coverView` is the device-side cover.

## Not on Android (yet)

- Fold and hinge layouts (the iPhone Duo's cover and open displays) and display
  occlusion: the launcher uses the window's size only.
- iCloud saves and the app template have no Android counterpart here.

## Testing

`android/Ports/tests/run_tests.sh [output dir]` builds the module offline (Gradle 9.5,
JDK 17, the Android SDK), runs the JVM unit tests and then the core tests in `ports/`.
`--skip-core` runs the Android part only.
