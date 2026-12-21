# commonUtils for Apple platforms

Swift packages for the native iOS apps (`CommonRooms`, `CommonRoomsUI`). See the
[Apple packages guide](../docs/development/reference/apple/apple.md) and
[`legacy-sources.txt`](legacy-sources.txt) for iOS 12 builds.

The Objective-C modules for the iOS game ports (iCloud saves, external display,
launcher and settings, input, diagnostics, retail import, app template) live in
[`Ports/`](Ports/Ports.md); ports compile their sources directly instead of through SwiftPM.
Their platform-neutral C core is shared with Android in [`../ports`](../ports/Ports.md).
