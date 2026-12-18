// swift-tools-version:5.9
//
// commonUtils for Apple platforms. Each app imports only the products it needs.
// The package targets iOS 12 so the shared core also serves old iPads; modern-only
// types (SwiftUI, Observation, async) carry their own @available and compile out
// when an iOS 12 app defines COMMONUTILS_LEGACY_IOS. See legacy-sources.txt and
// docs/development/reference/apple/apple.md.

import PackageDescription

let package = Package(
    name: "CommonUtilsApple",
    platforms: [
        .iOS(.v12),
        .macOS(.v10_15),
    ],
    products: [
        .library(name: "CommonRooms", targets: ["CommonRooms"]),
        .library(name: "CommonRoomsUI", targets: ["CommonRoomsUI"]),
    ],
    targets: [
        .target(name: "CommonRooms"),
        .target(name: "CommonRoomsUI", dependencies: ["CommonRooms"]),
        .testTarget(name: "CommonRoomsTests", dependencies: ["CommonRooms"]),
        .testTarget(name: "CommonRoomsUITests", dependencies: ["CommonRoomsUI"]),
    ],
    swiftLanguageVersions: [.v5]
)
