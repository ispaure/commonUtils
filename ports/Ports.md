# Port modules

Shared infrastructure for the game ports (NOLF2, NOLF, Portal 2, FlatOut 2 and new
ones), in three layers:

| Layer | Folder | Language | Builds for |
| --- | --- | --- | --- |
| Core | `ports/` | C11, headers usable from C, C++ and Objective-C | any host, iOS, Android |
| Apple frontends | [`apple/Ports`](../apple/Ports/Ports.md) | Objective-C (ARC) on UIKit and Apple frameworks | iOS 16+, macOS host tests |
| Android frontends | [`android/Ports`](../android/Ports/Ports.md) | Kotlin on Android Views, C JNI glue | Android 10 (API 29)+, arm64 |

The core holds the logic that does not depend on a platform: it decides, the frontends
sample devices and draw. A rule fixed in the core (a touch layout's placement, a menu
repeat delay, a dead band, which session ended unexpectedly) behaves the same on every
platform and is tested once, on the host.

## Core modules

| Module | Headers | Sources | For |
| --- | --- | --- | --- |
| Common | `CUPortsBase.h` | | C linkage, export and nullability macros; Apple SDK checks only on Apple systems |
| Input | `CUInputBase.h`, `CUInputMath.h`, `CUMouseSet.h`, `CUTouchLayout.h`, `CUGyro.h`, `CUMenuNav.h` | `cu_input_math.c`, `cu_touch_layout.c`, `cu_gyro.c`, `cu_menu_nav.c` (`CUMouseSet.h` is header only) | Stick and pointer math, buttons merged across several mice, touch-control layouts in one format for every port, gyro aim, menu navigation |
| Diagnostics | `CUDiagnostics.h` | `CUDiagnostics.c` | The private session journal: rotation, redaction, previous-session classification, export copy |
| ExternalDisplay | `CUDisplayFit.h` | header only | Where the game picture goes on a second display, and what it crops |

The [Input guide](../apple/Ports/Input/Input.md) documents the touch layout format, menu
navigation and gyro behaviour; the [Diagnostics guide](../apple/Ports/Diagnostics/Diagnostics.md)
the journal format. Both describe the core API, which is the same on
[Android](../android/Ports/Ports.md).

## Building the core

CMake (Android NDK, iOS or macOS):

```cmake
include(${CMAKE_SOURCE_DIR}/vendor/commonUtils/ports/ports.cmake)
cu_ports_core_library(commonutils_ports_core)            # Input and Diagnostics
target_link_libraries(game PRIVATE commonutils_ports_core)
```

Other builds compile the `src/*.c` files of the modules they use with
`ports/Common/include` and the modules' `include` folders on the header path. The
sources need no flags, no C++ and no framework.

## Rules

- No platform headers in the core except POSIX. Code that needs a system API (Core
  Motion, `removefile`, Android sensors) lives in a frontend, or behind `__APPLE__` /
  `__ANDROID__` with a POSIX fallback.
- Platform wording is the frontend's: the core's English strings name a platform only
  where its behaviour differs (`CUDiagPreviousDescription`).
- Game-specific rules (layouts, actions, option sets, file manifests) stay in the port.
- Run `ports/tests/run_tests.sh <output dir>` after changing the core. It runs the host
  tests with sanitizers, checks every header from C and C++, and compile-checks the
  sources for Android arm64 when an NDK is installed. Then run the tests of the Apple
  and Android frontends that use what you changed.
