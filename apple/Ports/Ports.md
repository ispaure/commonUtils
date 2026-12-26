# Ports

The Apple frontends of the shared game-port modules: Objective-C services on
UIKit, GameController, Core Haptics, CloudKit and Core Motion. The platform-neutral
C they build on (touch layouts, menu navigation, input math, gyro, diagnostics
journal, display fit) is the [port core](../../ports/Ports.md) in `ports/`, which the Android frontends in
`android/Ports` share. Every module is code written for the ports, never
upstream engine code. Each port compiles only the modules it uses, straight
from a `vendor/commonUtils` submodule, with its own build (CMake, Xcode or
clang); there is no Swift package or prebuilt library for these modules.

Targets: iOS 16 and later, arm64 device and Simulator. iOS 27 and 27.1 features
(scene accessories, display links on scenes, reserved regions, hinge updates) are
used when built with that SDK (`CU_HAS_IOS27_SDK`, `CU_HAS_IOS27_1_SDK`) and run
behind `@available`; otherwise the module takes its earlier path.

## Modules

| Module | For | Sources | Frameworks |
| --- | --- | --- | --- |
| Common | `CUPortsBase.h` (in `ports/Common`): C linkage, export and nullability macros, SDK checks | header only | |
| [CloudSaves](CloudSaves/CloudSaves.md) | iCloud save sync with conflict choice, restore offer for empty devices, erase and backups | `CUCloudSaves.m`, `CUSaveSnapshot.m`, `cu_save_choose.c` | CloudKit, UIKit |
| [ExternalDisplay](ExternalDisplay/ExternalDisplay.md) | Game picture on an external display, launcher mirroring | `CUExternalDisplay.m` | UIKit, QuartzCore, Metal |
| [LaunchMenu](LaunchMenu/LaunchMenu.md) | Launcher, settings categories, pause quick settings, fold layout; `CUAudioSession.h`, the audio standard (below); `CUPowerSaving.h`, a 30 fps cap in Low Power Mode or heat | `CULauncher.m`, `CULaunchLayout.c` + Input menu navigation | UIKit, GameController, UniformTypeIdentifiers, AVFAudio |
| [Audio](Audio/Audio.md) | Spatial audio the port renders itself (`CUSpatialStereo`, AUSpatialMixer, head tracking); who spatializes is in LaunchMenu's `CUSpatialAudio.h` | `CUSpatialStereo.m` | AudioToolbox, AVFAudio |
| [Input](Input/Input.md) | Controllers, keyboard, mouse, haptics, gyro, bindings, menu navigation, touch layouts | per service | GameController, CoreHaptics, CoreMotion |
| [Diagnostics](Diagnostics/Diagnostics.md) | Crash-safe session journal and shareable reports | core `CUDiagnostics.c`, `CUDiagnosticsSession.m` | Foundation, UIKit |
| [RetailImport](RetailImport/RetailImport.md) | Importing and verifying the player's own game files | `CURetailImport.m` | Foundation |
| [AppTemplate](AppTemplate/AppTemplate.md) | Info.plist base, entitlements, build scripts, Simulator lease harness | plist, Python | |

Dependencies: LaunchMenu uses Input (`CUInputDevices`, `CUMenuNavigation`). Audio
includes LaunchMenu's header-only `CUSpatialAudio.h`. Every
module uses Common. Input, Diagnostics and ExternalDisplay compile their core files
from `ports/` too (see each guide). Nothing else depends on another module.

## Audio

Every port plays its sound the same way, through `LaunchMenu/include/CUAudioSession.h`
(header-only, so a port adds no source file):

1. **Ambient by default.** The Ring/Silent switch (or Silent mode on the Action
   button) mutes the game, as players expect of games, and their own music or
   podcast keeps playing alongside it. Starting a game never stops it.
2. **Other audio silences the game's music, not its effects.** While another
   app's audio plays (`CUAudioOtherAudioIsPlaying`, `CUAudioObserveOtherAudio`),
   the game turns its music down to silence and keeps its sound effects.
3. **"Play sound in silent mode"**, off by default, in the Sound section that
   CULauncher adds to "Display & Sound" in every port. On, the game uses Playback
   mixed with other audio, so the switch no longer mutes it. An app whose players
   should hear it in silent mode out of the box (for players who may not know the
   switch) sets `CUAudioPlaysInSilentModeByDefault` in its
   Info.plist.
4. **Spatial audio on AirPods.** From iOS 18, iOS spatializes a game's output
   itself (a games category in the Info.plist is enough) and the player switches it
   in Control Center; the Sound section says where. A port that renders spatial
   audio itself sets `AVGameBypassSystemSpatialAudio` and uses the
   [Audio](Audio/Audio.md) module's `CUSpatialStereo`; the Sound section then shows
   "Spatial audio", on by default. Keep the session free of what removes spatial
   audio: the AirPods microphone (the headset profile is mono) and the voice chat modes.

A port calls `CUAudioSessionApply(YES, nil)` before its audio starts (CULauncher
re-applies it when the choice changes and posts
`CUAudioPlaysInSilentModeDidChangeNotification`). An SDL port instead sets
`SDL_HINT_AUDIO_CATEGORY` from `CUAudioSessionSDLCategoryHint()` before SDL opens
audio, because SDL sets the category itself; with no hint SDL 2.30 plays with
Playback mixed with other audio and lowers that audio while the game plays.
Swift apps without the submodule follow the same three rules with
`AVAudioSession` directly, under the same `CUAudioPlaysInSilentMode` defaults key.

## Compiling a module

1. Add the submodule: `git submodule add -b <branch> https://github.com/ispaure/commonUtils.git vendor/commonUtils`.
2. Add the module's `src` files to the app target. Compile `.m` with `-fobjc-arc`;
   all compile as C/Objective-C (no C++ needed) and their headers are usable from
   C++ and Objective-C++.
3. Add `vendor/commonUtils/ports/Common/include`, the core `include` folder of
   each module that has one (`ports/Input/include`, `ports/Diagnostics/include`,
   `ports/ExternalDisplay/include`) and each module's own `include` folder to the
   header search paths. CMake builds can take the core as a library instead:
   `include(vendor/commonUtils/ports/ports.cmake)` then
   `cu_ports_core_library(<name>)`.
4. Link the frameworks in the table and add the module's Info.plist keys and
   entitlements, listed in its guide.
5. Run the module's `tests/run_tests.sh <output dir>` after changing it: it
   compiles for device and Simulator with warnings as errors and runs the macOS
   host tests.

CMake example (a port's app target):

```cmake
set(CU_PORTS ${CMAKE_SOURCE_DIR}/vendor/commonUtils/apple/Ports)
include(${CMAKE_SOURCE_DIR}/vendor/commonUtils/ports/ports.cmake)
cu_ports_core_library(commonutils_ports_core)
target_sources(App PRIVATE ${CU_PORTS}/CloudSaves/src/CUCloudSaves.m …)
target_include_directories(App PRIVATE ${CU_PORTS}/CloudSaves/include …)
target_link_libraries(App PRIVATE commonutils_ports_core)
set_source_files_properties(${CU_PORTS}/CloudSaves/src/CUCloudSaves.m … PROPERTIES COMPILE_OPTIONS -fobjc-arc)
```

## Compatibility rules

- A port adopting a module keeps its stored data: every module lets the app
  name its defaults keys, CloudKit container and record, folders and strings.
  Defaults are only for new ports.
- Modern APIs first, with a fallback path down to iOS 16. Builds for older
  devices (an iPad mini 3 on iOS 12) can use only the pure C files
  (`cu_save_choose.c`, `CUExternalDisplayGeometry.h`, `CULaunchLayout.c` and the whole
  [port core](../../ports/Ports.md)).
- Visible text is English and is looked up in the app's strings table.
- Game-specific rules (option sets, save layouts, file manifests, action names)
  stay in the port.

## Moving a port to the shared core

The core files moved from `apple/Ports/<Module>` to `ports/<Module>` (December 2026).
A port that updates its submodule past that change:

- compiles `ports/Input/src/cu_*.c` and `ports/Diagnostics/src/CUDiagnostics.c` instead of
  the old `apple/Ports/.../src` copies (or links `cu_ports_core_library`),
- adds `ports/Common/include` in place of `apple/Ports/Common/include`, plus
  `ports/Input/include`, `ports/Diagnostics/include` and `ports/ExternalDisplay/include`,
- lists `vendor/commonUtils/ports` beside `vendor/commonUtils/apple` wherever it captures
  submodule paths (the Build Deployment Manager's `commands.source`).

Headers keep their names and declarations: `CUGyroLook.h`, `CUMenuNavigation.h` and
`CUExternalDisplayGeometry.h` include the new core headers (`CUGyro.h`, `CUMenuNav.h`,
`CUDisplayFit.h`).
