# commonUtils

Reusable filesystem, runtime, format and UI mechanisms for Python applications.

commonUtils is a library embedded by applications, not a standalone app. The
application chooses dependencies, file locations and workflows.

## Requirements

### Build tools

- Python 3.10 syntax; CI tests Python 3.12.2 with uv 0.13.4. The application pins dependencies.
- Optional packages per component (PySide6, Pillow, …): see [setup and dependencies](docs/development/getting-started.md#checkout-and-environment).
- Swift packages: swift-tools-version 5.9, iOS 12 / macOS 10.15 or later ([Apple guide](docs/development/reference/apple/apple.md)).

Start with the [documentation wiki](docs/docs.md) and the runnable
[first-use example](docs/development/getting-started.md). Use the
[API reference](docs/development/reference/reference.md) when implementing an
integration, or [component user guides](docs/user/user.md) for controls inside a
host application.

Native Swift iOS apps share code through the Swift packages in [`apple/`](apple/README.md).
