# Native drivers and generated projects

`native_build` installs the shared Java and Apple sources in a generated
Briefcase project. Choose only the drivers an app uses:

| Driver | Provides | App declares |
| --- | --- | --- |
| `nearby` | `NearbyRoom` for `nearby.NearbyRooms` | Play services Nearby on Android; Bluetooth and local-network usage text on iOS |
| `camera` | `RoomViewfinder` for `camera.CameraViewfinder` | ZXing on Android; camera usage text |
| `identity` | `RoomIdentity` for `identity.create_identity` | Nothing |
| `network` | `CURoomNetwork` for `network.NetworkMonitor` (iOS) | Nothing |
| `invites` | Android `InviteActivity` for `activation` | The scheme and page route below |

```python
from commonUtils.integrations.rooms import native_build as rooms

rooms.install_android_room_drivers(java_root, ("camera", "identity", "invites"))
rooms.install_android_invites(manifest, main_activity, "myapp", settings.invite_route)
rooms.install_apple_room_drivers(xcode_project, app_folder, ("camera", "identity", "network"),
                                 extra_sources=more_sources)
rooms.install_apple_invites(main_m)
```

`install_apple_room_drivers` compiles the chosen sources and, with `nearby`,
links the pinned Google Nearby package and writes its `Package.resolved`.
`extra_sources` adds other native files, such as
`ui.native.rooms.native_build.APPLE_SOURCES`, in the same project update.

`install_android_invites` registers `<scheme>://invite/` and, when a route is
given, a verified `https://<host><path>` link, and forwards launch and new
intents from `MainActivity`. `install_apple_invites` starts the app with
`CUInviteAppDelegate`, which forwards opened URLs and scene activations. Declare
the scheme in `CFBundleURLTypes` and, for verified links, the associated domain.
The text patchers (`android_invite_manifest`, `android_invite_launcher`,
`apple_invite_launcher`) raise `ValueError` when the Briefcase template no
longer matches.

[Room connections](rooms.md)
