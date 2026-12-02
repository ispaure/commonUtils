# Room connection adapters

Use these adapters on one owning asyncio event loop. The app supplies its service ID, invitation format, admission policy, protocol, certificates and relay endpoint.

- `commonUtils.integrations.rooms.qr.qr_png(text)` renders one invitation as a PNG with a quiet border. The app validates the scanner result before connecting.
- `commonUtils.integrations.rooms.camera.CameraViewfinder` owns the native camera until capture, cancel or dismissal. Request camera permission before calling `scan`.
- `commonUtils.integrations.rooms.nearby.NearbyRooms` handles Google Nearby discovery, verifies the pairing code through the app’s async callback, and assembles a stream from ordered byte payloads. Provide the same service ID on iOS and Android. The app owns the pair-confirmation dialog and transport error presentation.
- `commonUtils.integrations.rooms.relay.RelayRoom` registers its room with a relay and establishes an end-to-end TLS 1.3 connection per guest. The guest verifies the host certificate before it reveals the invitation secret. `RelayInvite` provides the compact room ID, secret and pin encoding. The broker wire identifiers retain their original Catcade values for compatibility.
- `socket_mode=True` supplies a blocking socket to an existing synchronous room protocol. Run its reads and writes on a worker thread. The default supplies an asyncio reader and writer. Close the application end when the room or a guest ends, then shut down the provider.

The build helpers install the shared Java and Apple sources in a generated Briefcase app. Consumers declare the camera and Nearby permissions, the Google dependencies, and the iOS Bonjour type matching their service ID. Optional dependencies are imported when a provider is used.

[Integrations](../integrations.md)
