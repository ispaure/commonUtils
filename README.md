# commonUtils

Reusable filesystem, runtime, format and UI mechanisms for Python applications.

commonUtils is a library embedded by applications, not a standalone app. The
application chooses dependencies, file locations and workflows.

## Requirements

### Build tools

- **Python:** the source uses Python 3.10 syntax. CI tests Python 3.12.2 on Windows,
  macOS and Linux, inside a consumer's locked environment installed with uv 0.13.4.
  Newer versions are not established. There is no pip distribution or lockfile here:
  the application pins dependencies.
- **Optional Python packages,** only for the components that use them: PySide6 for Qt
  widgets, pyzipper, patool, Pygments, Pillow, piexif, Toga for native mobile controls.
  The full list is in [setup and dependencies](docs/development/getting-started.md#checkout-and-environment).
- **Swift packages** in `apple/`: swift-tools-version 5.9, Swift 5 language mode, iOS 12
  and macOS 10.15 or later, no package dependencies. SwiftUI views need iOS 17. See the
  [Apple packages guide](docs/development/reference/apple/apple.md).
- **Mobile smoke tests** (manual CI): embedded CPython 3.14.7, JDK 21 and the Android
  SDK, or Xcode on macOS 15.

Start with the [documentation wiki](docs/docs.md) and the runnable
[first-use example](docs/development/getting-started.md). Use the
[API reference](docs/development/reference/reference.md) when implementing an
integration, or [component user guides](docs/user/user.md) for controls inside a
host application.

Native Swift iOS apps share code through the Swift packages in [`apple/`](apple/README.md).
