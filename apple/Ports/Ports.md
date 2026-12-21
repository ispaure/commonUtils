# Ports

Shared Objective-C and C infrastructure for the iOS game ports (NOLF2, NOLF,
Portal 2, FlatOut 2 and new ones). Every module is code written for the ports,
never upstream engine code. Each port compiles only the modules it uses, straight
from a `vendor/commonUtils` submodule, with its own build (CMake, Xcode or
clang); there is no Swift package or prebuilt library for these modules.

Targets: iOS 16 and later, arm64 device and Simulator. iOS 27 and 27.1 features
(scene accessories, display links on scenes, reserved regions, hinge updates) are
used when built with that SDK (`CU_HAS_IOS27_SDK`, `CU_HAS_IOS27_1_SDK`) and run
behind `@available`; otherwise the module takes its earlier path.

## Modules

| Module | For | Sources | Frameworks |
| --- | --- | --- | --- |
| Common | `CUPortsBase.h`: C linkage, export and nullability macros, SDK checks | header only | |
| [CloudSaves](CloudSaves/CloudSaves.md) | iCloud save sync with conflict choice and backups | `CUCloudSaves.m`, `CUSaveSnapshot.m`, `cu_save_choose.c` | CloudKit, UIKit |
| [ExternalDisplay](ExternalDisplay/ExternalDisplay.md) | Game picture on an external display, launcher mirroring | `CUExternalDisplay.m` | UIKit, QuartzCore, Metal |
| [LaunchMenu](LaunchMenu/LaunchMenu.md) | Launcher, settings categories, pause quick settings, fold layout | `CULauncher.m`, `CULaunchLayout.c` + Input menu navigation | UIKit, GameController, UniformTypeIdentifiers |
| [Input](Input/Input.md) | Controllers, keyboard, mouse, haptics, gyro, bindings, menu navigation, touch layouts | per service | GameController, CoreHaptics, CoreMotion |
| [Diagnostics](Diagnostics/Diagnostics.md) | Crash-safe session journal and shareable reports | `CUDiagnostics.c`, `CUDiagnosticsSession.m` | Foundation, UIKit |
| [RetailImport](RetailImport/RetailImport.md) | Importing and verifying the player's own game files | `CURetailImport.m` | Foundation |
| [AppTemplate](AppTemplate/AppTemplate.md) | Info.plist base, entitlements, build scripts, Simulator lease harness | plist, Python | |

Dependencies: LaunchMenu uses Input (`CUInputDevices`, `CUMenuNavigation`). Every
module uses Common. Nothing else depends on another module.

## Compiling a module

1. Add the submodule: `git submodule add -b <branch> https://github.com/ispaure/commonUtils.git vendor/commonUtils`.
2. Add the module's `src` files to the app target. Compile `.m` with `-fobjc-arc`;
   all compile as C/Objective-C (no C++ needed) and their headers are usable from
   C++ and Objective-C++.
3. Add `vendor/commonUtils/apple/Ports/Common/include` and each module's
   `include` folder to the header search paths.
4. Link the frameworks in the table and add the module's Info.plist keys and
   entitlements, listed in its guide.
5. Run the module's `tests/run_tests.sh <output dir>` after changing it: it
   compiles for device and Simulator with warnings as errors and runs the macOS
   host tests.

CMake example (NOLF2's `iosbuild/App.cmake`):

```cmake
set(CU_PORTS ${CMAKE_SOURCE_DIR}/vendor/commonUtils/apple/Ports)
target_sources(App PRIVATE ${CU_PORTS}/CloudSaves/src/CUCloudSaves.m …)
target_include_directories(App PRIVATE ${CU_PORTS}/Common/include ${CU_PORTS}/CloudSaves/include …)
set_source_files_properties(${CU_PORTS}/CloudSaves/src/CUCloudSaves.m … PROPERTIES COMPILE_OPTIONS -fobjc-arc)
```

## Compatibility rules

- A port adopting a module keeps its stored data: every module lets the app
  name its defaults keys, CloudKit container and record, folders and strings.
  Defaults are only for new ports.
- Modern APIs first, with a fallback path down to iOS 16. Builds for older
  devices (an iPad mini 3 on iOS 12) can use only the pure C files
  (`cu_save_choose.c`, `CUExternalDisplayGeometry.h`, `CULaunchLayout.c`,
  `cu_input_math.c`, `cu_gyro.c`, `cu_menu_nav.c`, `cu_touch_layout.c`, `CUDiagnostics.c`).
- Visible text is English and is looked up in the app's strings table.
- Game-specific rules (option sets, save layouts, file manifests, action names)
  stay in the port.
