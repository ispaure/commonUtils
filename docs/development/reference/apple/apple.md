# Apple Swift packages

This guide is for developers of the native Swift iOS apps that share code through
commonUtils. The Python library and the Swift packages live in the same repository;
nothing in `apple/` imports Python, and the Python packages ignore `apple/`.

## Products

`apple/Package.swift` (swift-tools-version 5.9, Swift 5 language mode, no dependencies)
builds one library per product. An app links only the products it uses.

| Product | Contents | Guide |
| --- | --- | --- |
| `CommonRooms` | Local-network multiplayer: invites and QR codes, Bonjour discovery, framed TCP connections, a host-authoritative lobby with seats, resume and app messages, the QR scanner | [Rooms](rooms.md) |
| `CommonRoomsUI` | Host, join, waiting-room and final-standings screens in SwiftUI and UIKit, over one lobby controller and app-supplied strings | [Rooms](rooms.md#screens) |

The game ports (C, C++ and Objective-C engines built with CMake or clang) use the
Objective-C and C modules in [`apple/Ports`](../../../../apple/Ports/Ports.md) instead.

## Modern first, with an iOS 12 fallback

The packages are written for current iOS (async/await, SwiftUI, Observation, NWBrowser).
Old devices such as the iPad mini 3 stop at iOS 12, and their apps are built with
Xcode 15.4 (Swift 5.10), which compiles shared files directly into the app target instead
of through SwiftPM. Two mechanisms keep one code base for both:

- **`#available` checks** choose newer APIs at run time where an older one exists
  (NWBrowser on iOS 13+, NetServiceBrowser before; the ultra-wide camera on iOS 15+).
- **The `COMMONUTILS_LEGACY_IOS` compilation condition**, set by the legacy target
  (`SWIFT_ACTIVE_COMPILATION_CONDITIONS`), removes modern-only code entirely: SwiftUI
  views, the Observation model, AsyncStream extras and the NWBrowser path. The UIKit
  screens, callbacks and NetServiceBrowser remain.

The wire format, invites, framing and lobby state machine are the same code on both paths,
so an iOS 12 iPad and a current iPhone play in the same room.

[`apple/legacy-sources.txt`](../../../../apple/legacy-sources.txt) lists the legacy-safe
files per product, for project generators. Those files follow the iOS 12 rules: no SwiftUI,
Combine, Observation, async/await, `Task`, `Regex`, `os.Logger`, `UTType`, SF Symbols,
`UIAction`, CryptoKit or `CIFilterBuiltins`; Swift 5.10 syntax only; long `CGFloat`/`Double`
expressions with explicit types. When a single target compiles both products, the UI files'
`#if canImport(CommonRooms)` imports compile out.

## Use the packages in an app

1. Add commonUtils as a submodule (for example `vendor/commonUtils`) on the branch the app
   follows.
2. Modern app: add `vendor/commonUtils/apple` to the Xcode project as a local package and
   link the products to the app target.
3. iOS 12 app: compile the files in `legacy-sources.txt` into the target and set
   `COMMONUTILS_LEGACY_IOS`.
4. Build Deployment Manager source captures must list `vendor/commonUtils/apple` and
   `vendor/commonUtils/LICENSE.md`, not the submodule root: the Manager refuses any
   captured path containing a `.git` part.

The app's Info.plist must declare what the room uses:

| Key | Value |
| --- | --- |
| `NSBonjourServices` | The room's service type, e.g. `_bobmorane._tcp` |
| `NSLocalNetworkUsageDescription` | Why the app looks for devices on the network |
| `NSCameraUsageDescription` | Why the app uses the camera (scanning invites) |
| `CFBundleURLTypes` | The invite URL scheme, so the Camera app opens invites |

Relay or online-service settings are per app and never belong in the package.

## Check a change

From `apple/` on macOS:

```sh
swift build && swift test                                   # core and shared UI logic
COMMONROOMS_NETWORK_TESTS=1 swift test                      # adds a real TCP loopback test
xcodebuild -scheme CommonUtilsApple-Package -destination 'generic/platform=iOS Simulator' build
grep -v -e '^#' -e '^\[' legacy-sources.txt | grep . | xargs xcrun -sdk iphoneos swiftc \
  -typecheck -target arm64-apple-ios12.0 -swift-version 5 -D COMMONUTILS_LEGACY_IOS
```

The tests run the lobby over an in-process loopback transport (`RoomLoopbackTransport`).
The type-check approximates the iOS 12 build with the current compiler; only a build with
Xcode 15.4 proves Swift 5.10 compatibility. Discovery, the camera and two-device play
need manual checks on devices.

[API reference](../reference.md)
