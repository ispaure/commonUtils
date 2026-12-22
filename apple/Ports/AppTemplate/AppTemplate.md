# AppTemplate

For port maintainers setting up or tidying an iOS app folder (the `ios/`,
`iosbuild/` or `apple/` folder a port keeps beside its engine). After
adoption a port starts from one shared Info.plist base and one iCloud
entitlements template, checks its signing profile before a long build,
generates its app icon and stamps its source revision with shared scripts,
and runs Simulator tests through the shared Build Manager lease harness.

| File | Responsibility |
| --- | --- |
| [Info.base.plist](Info.base.plist) | Keys every port repeats, with `@TOKEN@` placeholders. |
| [iCloud.entitlements](iCloud.entitlements) | CloudKit container entitlements template. |
| [scripts/cu_info_plist.py](scripts/cu_info_plist.py) | Merge the base with port keys, fill tokens, remove keys. |
| [scripts/cu_provisioning.py](scripts/cu_provisioning.py) | Decode and check provisioning profiles, find the best one, derive signing entitlements, check a signed app. |
| [scripts/cu_app_icon.py](scripts/cu_app_icon.py) | Asset-catalog or loose app icons from one image (`sips`). |
| [scripts/cu_source_revision.py](scripts/cu_source_revision.py) | Revision stamp into Info.plist, a C header or a build identity JSON. |
| [scripts/with_simulator.py](scripts/with_simulator.py) | Build Manager Simulator lease harness. |
| [tests/](tests/) | `python3 -m unittest` suite for all of the above. |

Scripts need Python 3.9 or later and only the standard library. Each has
`--help`, importable functions and a CLI; exit status 0 on success, 1 for a
failed check or build input, 2 for usage errors. They come from NOLF2
(`iosbuild/build.py`, `iosbuild/App.cmake`, `tests/ios/with_simulator.py`),
Portal 2 (`ios/signing/sign.py`, `tools/build_ios.py`), FlatOut 2
(`scripts/manager-ios-development.py`, `scripts/build_ios_app_icon.py`,
`ios/CMakeLists.txt`) and Sarahmon (`tests/ios/with_simulator.py`, identical
to NOLF2's).

## Info.plist base

| Key | Base value | Why |
| --- | --- | --- |
| `CFBundleExecutable`, `CFBundleIdentifier` | `@EXECUTABLE@`, `@BUNDLE_ID@` | Xcode-generator ports pass `$(EXECUTABLE_NAME)` and `$(PRODUCT_BUNDLE_IDENTIFIER)`; direct builds pass literals. |
| `CFBundleName`, `CFBundleDisplayName` | `@APP_NAME@` | |
| `CFBundleShortVersionString`, `CFBundleVersion` | `@VERSION@`, `@BUILD@` | Or `$(MARKETING_VERSION)`/`$(CURRENT_PROJECT_VERSION)`. |
| `CFBundleDevelopmentRegion`, `CFBundleInfoDictionaryVersion`, `CFBundlePackageType`, `LSRequiresIPhoneOS` | `en`, `6.0`, `APPL`, true | Needed by builds that don't let Xcode add them. |
| `UIDeviceFamily` | 1, 2 | Direct builds; Xcode derives it from `TARGETED_DEVICE_FAMILY`. |
| `UILaunchScreen` | `{}` | Full-screen launch without a storyboard. |
| `UIApplicationSupportsIndirectInputEvents` | true | Pointer and keyboard events through UIKit. |
| `CADisableMinimumFrameDurationOnPhone` | true | ProMotion iPhones run above 60 Hz. |
| `LSApplicationCategoryType`, `GCSupportsGameMode`, `LSSupportsGameMode` | `public.app-category.games`, true, true | Game Mode: iOS gives the game CPU and GPU priority and lower Bluetooth latency for controllers and AirPods while it is full screen. iOS only does this for an app that declares a games category (a port may use a subcategory such as `public.app-category.racing-games`) and Game Mode support (`GCSupportsGameMode` from iOS 18, `LSSupportsGameMode` from iOS 26). Ports that keep their own Info.plist run `cu_info_plist.py --check` on it in their tests. Keep it for games where frame pacing or input latency matters: action, racing, shooters, emulators, anything played with a controller. A turn-based, puzzle or idle game gains nothing and still gets the system's "Game Mode on" banner and full-performance power draw: set both keys to false there (a game that does not set them may still be opted in by the system). |
| `CUAudioPlaysInSilentModeByDefault` | not in the base | Optional. True makes "Play sound in silent mode" (Ports.md, "Audio") start on, for an app whose players would not think of the Ring/Silent switch. Games leave it out: the switch mutes them. |
| `UIStatusBarHidden`, `UIViewControllerBasedStatusBarAppearance` | true, true | Hidden at launch; view controllers return `prefersStatusBarHidden`. |
| `UISupportedInterfaceOrientations` | Portrait, LandscapeLeft, LandscapeRight | iPhone. |
| `UISupportedInterfaceOrientations~ipad` | all four | |
| `UIRequiresFullScreen~ipad` | true | Opts the iPad out of multitasking resizing where iPadOS still honors it. Prefer a layout that follows the window size and remove the key once the port handles arbitrary sizes. |
| `NSMotionUsageDescription` | gyro aiming text | Motion-activity APIs require it; raw `CMMotionManager` reads don't prompt. Keep it for ports with gyro aiming. |
| `NSLocalNetworkUsageDescription`, `NSBonjourServices` | LAN text, `@BONJOUR_SERVICE@` (e.g. `_nolf2._udp`) | Remove both without LAN play. |
| `UIFileSharingEnabled`, `LSSupportsOpeningDocumentsInPlace` | true, true | Documents in Files. |
| `UIApplicationSceneManifest` | multiple scenes true; application role `Default` → `@SCENE_DELEGATE@`; `UIWindowSceneSessionRoleExternalDisplayNonInteractive` → `CUExternalDisplaySceneDelegate` (ExternalDisplay module) | iOS gives the external-display scene only when multiple scenes are supported. |
| `CUSourceRevision` | `@SOURCE_REVISION@` | Read by Diagnostics (`sourceRevisionInfoKey`). Stamp it after the build with `cu_source_revision.py`. |
| `CUCloudSavesContainer` | `@CLOUD_CONTAINER@` (`iCloud.<bundle id>`) | Read by CloudSaves. Remove it, or let the signing step write it, when the profile has no container. |

`MinimumOSVersion` and `CFBundleSupportedPlatforms` stay with the build
(Xcode writes them; direct builds add them as port keys). Port-specific keys
(`NOLF2RetailMode`, `P2Game`, `FO2RetailDataMode`, `CFBundleLocalizations`,
`GCSupportedGameControllers`, icons) go in the port's overlay.

### Merge the base

From the port's checkout, with commonUtils at `vendor/commonUtils`:

```sh
python3 vendor/commonUtils/apple/Ports/AppTemplate/scripts/cu_info_plist.py \
    --base vendor/commonUtils/apple/Ports/AppTemplate/Info.base.plist \
    --overlay iosbuild/Info.port.plist \
    --define APP_NAME=NOLF2 --define 'EXECUTABLE=$(EXECUTABLE_NAME)' \
    --define 'BUNDLE_ID=$(PRODUCT_BUNDLE_IDENTIFIER)' --define VERSION=0.4.7 --define BUILD=34 \
    --define BONJOUR_SERVICE=_nolf2._udp --define SCENE_DELEGATE=GameScene \
    --define SOURCE_REVISION=unknown --define CLOUD_CONTAINER=iCloud.io.github.ispaure.nolf2-ios \
    -o build/Info.plist
```

Overlay dictionaries merge recursively; other overlay values replace the
base's. `--remove` deletes a `/`-separated key path, e.g.
`--remove UIRequiresFullScreen~ipad` or
`--remove UIApplicationSceneManifest/UISceneConfigurations/UIWindowSceneSessionRoleExternalDisplayNonInteractive`.
Every `@TOKEN@` left after removals must be defined, or the script exits 1
naming the tokens. `cu_info_plist.py --check Info.plist` exits 1 and names
what keeps Game Mode off (missing games category or support keys). The output is an XML plist (`--binary` for binary) and is
rewritten only when it changes. Ports that prefer a checked-in plist can
generate it once and commit it; re-run the merge when the base changes.

### Per-port differences

Compared with the base as of 2026-12-18:

| Port | File | Differences |
| --- | --- | --- |
| NOLF2 | `iosbuild/Info.plist` (Xcode generator) | No `CFBundleDisplayName`, `CFBundleDevelopmentRegion`, `UIDeviceFamily`, `UIViewControllerBasedStatusBarAppearance`, file-sharing keys, source-revision or cloud keys. All four orientations in `UISupportedInterfaceOrientations`, no `~ipad` variant. Own texts: local network “Find, host and join multiplayer games on your Wi-Fi network.”, motion “Use phone motion to fine-tune aim while playing.” Bonjour `_nolf2._udp`. Scenes `Game`/`GameScene`, `External Game`/`CUExternalDisplaySceneDelegate`. Extra `NOLF2RetailMode`. Revision lives in `NOLF2Build.json` (`source_commit`, full SHA, `NOLF2_SOURCE_COMMIT` override); container is a constant in `ios_cloud_saves.mm`. |
| Portal 2 | `ios/Info.plist.in` (`@KEY@` filled by `tools/build_ios.py`) | `UIRequiresFullScreen` on all devices; `UIApplicationSupportsIndirectInputEvents` true only for Portal 2 (false for the other games); orientations LandscapeLeft, LandscapeRight, Portrait, no `~ipad`; no `NSMotionUsageDescription`, no `NSBonjourServices`, no status-bar appearance key. Own local-network text. Scenes `Default`/`P2SceneDelegate`, `External Display`/`CUExternalDisplaySceneDelegate` (ExternalDisplay module). Loose `CFBundleIcons` files, `MinimumOSVersion` 17.0, `CFBundleSupportedPlatforms`, `P2Game`. Revision key `P2SourceRevision` (short SHA + `-dirty`); container constant in `cloud_saves.m`. |
| FlatOut 2 | `ios/Info.plist` (CMake) | Uses `CADisableMinimumFrameDuration`, not `CADisableMinimumFrameDurationOnPhone` (check: as written it likely doesn't lift the 60 Hz cap). `UIApplicationSupportsMultipleScenes` false although an external-display role is declared (check: Portal 2 notes iOS then gives no external scene). No `UIApplicationSupportsIndirectInputEvents`, `UIStatusBarHidden`, `NSMotionUsageDescription`. `UIRequiresFullScreen` on all devices; orientations Portrait, LandscapeLeft, LandscapeRight. `CFBundleLocalizations`, `UIPrefersShowingLanguageSettings`, `FO2RetailDataMode`, Bonjour `_fo2lan._udp`. Scenes `FlatOut2`/`FO2SceneDelegate`, `ExternalDisplay`/`FO2ExternalSceneDelegate`. Revision as the compile definition `FO2_SOURCE_REVISION` (short SHA + `+local`); `FO2CloudSavesContainer` written into the signed copy's Info.plist by `manager-ios-development.py`. |
| NOLF | `apple/Info.plist.in` (CMake) | Literal `CFBundleIdentifier` `com.ispaure.nolf`; `UIApplicationSupportsMultipleScenes` false with no scene configurations (no external display); no `CADisableMinimumFrameDurationOnPhone`, status-bar, local-network, file-sharing keys or `UIRequiresFullScreen`. All four orientations on both families; `GCSupportedGameControllers` ExtendedGamepad; own motion text; `NOLFAudioLicenses`, `MinimumOSVersion`, `CFBundleSupportedPlatforms`. Diagnostics read `NOLFSourceRevision` (must be a 40-character SHA) and `NOLFRetailManifestSHA256`, but the template doesn't stamp them. |

## iCloud entitlements

[iCloud.entitlements](iCloud.entitlements) holds
`com.apple.developer.icloud-container-identifiers` = [`@CLOUD_CONTAINER@`],
`com.apple.developer.icloud-services` = [`CloudKit`] and
`com.apple.developer.icloud-container-environment` = `@CLOUD_ENVIRONMENT@`.
Fill it with `cu_info_plist.py --base iCloud.entitlements --define
CLOUD_CONTAINER=iCloud.<bundle id> --define CLOUD_ENVIRONMENT=Development -o …`.
Use `Development` for development-profile builds and `Production` for
TestFlight and App Store builds; `cu_provisioning.signing_entitlements`
picks the right one from the profile. Sign with it only when the profile
carries the container (`cu_provisioning.py check --container …`); a team
wildcard profile never does.

| Port | Entitlements today |
| --- | --- |
| NOLF2 | `iosbuild/iCloud.entitlements`: same three keys, `Development`, container `iCloud.io.github.ispaure.nolf2-ios`; applied by `App.cmake` only when `build.py` finds the container in the profile. |
| Portal 2 | No file: `ios/signing/sign.py` derives concrete entitlements from the profile (iCloud, `increased-memory-limit`) — what `signing_entitlements` now does. |
| FlatOut 2 | `FlatOut2.entitlements` (extended virtual addressing, increased memory limit) or an empty standard file; iCloud added at signing when the profile is explicit for the App ID. |
| NOLF | None. |

## Scripts

### cu_provisioning.py

| Function | Contract |
| --- | --- |
| `decode_profile(path, use_security=True)` | Profile dict through `security cms -D`, falling back to the plist embedded in the CMS bytes. `ProfileError` when unreadable. |
| `installed_profiles(home=None)` | `(uuid, path)` in Xcode's and MobileDevice's profile folders. |
| `bundle_scope(app_id, bundle_id, team=None)` | `"exact"`, `"wildcard"` (`TEAM.*`, `TEAM.prefix.*`) or None. |
| `cloud_enabled(entitlements, container, provisioning=False)` | Container plus CloudKit (profiles may grant services `*`). |
| `check_profile(profile, bundle_id, team, containers, devices, development, platform="iOS", now)` | List of problems: expiry, platform, team, bundle, development/distribution, each container, each device (UDIDs compared without dashes, case-insensitively; `ProvisionsAllDevices` covers all). |
| `find_profile(bundle_id, …, development=True)` | Best installed fitting profile: exact App ID first, then newest creation date. |
| `automatic_signing_problem(bundle_id, team, configured_uuid)` | NOLF2's pre-build check: Xcode's automatic signing prefers the exact-App-ID profile over a configured wildcard. |
| `signing_entitlements(profile, bundle_id, containers=None, capabilities=MEMORY_ENTITLEMENTS)` | Concrete entitlements as Xcode signs them (Portal 2/FlatOut 2). |
| `pick_identity(find_identity_output, certificates)`, `keychain_identity(profile)` | SHA-1 of the keychain identity whose certificate the profile lists. |
| `signed_entitlements(app)`, `check_app(app, containers, devices)` | Signed entitlements (`codesign --display --xml`) and problems against the embedded profile. |
| `build_manager_settings(environ)`, `build_manager_devices(environ)` | `apple.*` values of `BUILD_MANAGER_SETTINGS` and the `BUILD_MANAGER_IOS_DEVICES` list. |

CLI: `check (--profile FILE | --uuid UUID) --bundle-id ID [--team T]
[--development | --distribution]`, `find --bundle-id ID [--team T]`, `app
--app APP`; all take `--container C`, `--device UDID` (repeatable),
`--manager-devices` and `--json`.

### cu_app_icon.py

`make_catalog(source, catalog, name="AppIcon", image_name="AppIcon.png",
size=1024)` writes `<catalog>/Contents.json` and `<name>.appiconset` with one
universal iOS image (NOLF2's App.cmake step; set
`ASSETCATALOG_COMPILER_APPICON_NAME` to `name`). `make_loose_icons(source,
app)` writes Portal 2's `AppIcon60x60@2x/@3x`, `AppIcon76x76@2x~ipad` and
`AppIcon83.5x83.5@2x~ipad` PNGs into an `.app`. A `.icns` source is unpacked
with `iconutil` and its largest image used. CLI: `catalog SOURCE CATALOG
[--name] [--image-name] [--size]`, `loose SOURCE APP`. Needs macOS (`sips`).
Use an opaque source: the App Store rejects icons with transparency.
FlatOut 2's extraction of the icon from the Windows executable stays in the
port; it can hand its PNG to `make_catalog`.

### cu_source_revision.py

`source_revision(root, full=False, dirty_suffix="-dirty", untracked=False,
env=None)` returns the short (or full) SHA plus the suffix when tracked files
changed, `unknown` outside git, or the value of the `env` variable when a
release manager supplied one. `stamp_plist(path, revision, key="CUSourceRevision")`
keeps the plist's XML or binary format; `stamp_header(path, revision,
macro="CU_SOURCE_REVISION")`; `stamp_json(path, revision, commit_sha,
fields)` writes `{"schema":1,"source_commit":…,"source_revision":…}` with
extra fields. Outputs are rewritten only when they change. CLI: `--root`,
`--full`, `--dirty-suffix`, `--untracked`, `--env`, `--print`, `--plist`
(repeatable), `--key`, `--header`, `--macro`, `--json`, `--field NAME=VALUE`.

Per port: Portal 2 `--plist App.app/Info.plist --key P2SourceRevision` (or
the base key); FlatOut 2 `--header … --macro FO2_SOURCE_REVISION
--dirty-suffix +local`; NOLF `--full --dirty-suffix '' --key
NOLFSourceRevision`; NOLF2 keeps `NOLF2Build.json` (it also records a random
configuration ID, the capture ID and the retail manifest digest) and can add
`--plist … --env NOLF2_SOURCE_COMMIT` for `CUSourceRevision`. Stamp before
code signing: changing Info.plist after signing breaks the signature.

## Simulator harness

`scripts/with_simulator.py` keeps the CLI contract of NOLF2's and Sarahmon's
`tests/ios/with_simulator.py`:

```text
with_simulator.py [--lease [N]] [--family iphone|ipad|duo] [--fresh] | [--set PATH] UUID [UUID ...] -- command [args ...]
```

Without UUIDs it borrows N Simulators through `$BUILD_MANAGER_CLI simulator
lease --family F --purpose P [--project ID] [--fresh] -- …` and runs the
command with `DEVICE` (first UDID) and `DEVICES` (all, space-separated); the
Manager resets them afterwards. With UUIDs it runs on those devices and
shuts them down (an already shut-down device is fine; a failed shutdown makes
a passing command exit 1). The command's exit status is returned; a signal
gives 128 + signal number.

Project-specific values are parameters: `main(argv=None, *, purpose,
default_family="iphone", manager_env="BUILD_MANAGER_CLI",
terminate_bundle_ids=())`, overridable by `--purpose`, `--family`,
`--manager-env NAME`, `--project ID` and `--terminate BUNDLE_ID` (repeatable;
terminates the app on named Simulators before shutdown). Two fixes over the
port copies: `--fresh` now reaches every lease of `--lease N`, and
`--lease 0` is a usage error instead of meaning 1.

The thin wrapper a port keeps at `tests/ios/with_simulator.py` (the shared
test runs this exact text):

```python
#!/usr/bin/env python3
"""Run a test command on Simulators: commonUtils' shared harness with this port's defaults."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "vendor/commonUtils/apple/Ports/AppTemplate/scripts"))
import with_simulator  # noqa: E402

if __name__ == "__main__":
    sys.exit(with_simulator.main(purpose="tests/ios/with_simulator.py", default_family="iphone"))
```

With `purpose="tests/ios/with_simulator.py"` the Manager's ledger shows
the same purpose as before; NOLF2's unmodified
`tests/unit/test_with_simulator.py` passes against the wrapper (checked
2026-12-18 in a scratch port layout), as does Sarahmon's unmodified
`tests/test_with_simulator.py` against its wrapper (2026-12-18). Adjust the `vendor/commonUtils` path if the port mounts commonUtils
elsewhere.

## Adopt the template

1. Mount commonUtils (Sarahmon uses the submodule `vendor/commonUtils`).
2. Move port-only keys into an overlay plist and generate `Info.plist` with
   `cu_info_plist.py`, or copy the base keys by hand into a checked-in plist.
3. Point `CODE_SIGN_ENTITLEMENTS` (Xcode generator) or the signing script at
   the filled entitlements when `cu_provisioning.py check --container …`
   passes.
4. Replace the port's icon, revision and profile helpers with the scripts
   (import them with `sys.path.insert(0, ".../AppTemplate/scripts")`).
5. Replace `tests/ios/with_simulator.py` with the wrapper.

Expected result: the port's existing build and test commands work, and
`plutil -lint` accepts the generated Info.plist. If the merge reports
missing tokens, define them or remove the keys that use them.

## Verify

From `apple/Ports/AppTemplate`:

```sh
python3 -m unittest discover -s tests
```

33 tests: profile decoding, checks, selection and entitlements with
synthetic profiles; icons with real `sips` (skipped without it); revisions
in a temporary git repository; plist merging and both templates; `--help`
for every script; and the harness with a fake Build Manager and a fake
`xcrun` on `PATH`, through the shared script and through the wrapper above.
Real signing, device installs and Build Manager leases need a manual run.

## Port notes

- **NOLF2**: `build.py`'s `cloud_enabled`, `installed_profiles`,
  `read_profile`, `profile_enables_cloud`, `check_profile_choice` and the
  profile part of `verify` map to `cloud_enabled(…, ICLOUD_CONTAINER, …)`,
  `installed_profiles`, `decode_profile`, `find_profile`/`check_profile`,
  `automatic_signing_problem` and `check_profile`/`check_app`. Keep
  `PRODUCT`, the retail, Watch and install logic in the port.
  `App.cmake`'s icon step becomes `cu_app_icon.py catalog`.
- **Portal 2**: `ios/signing/sign.py`'s `decode`, `find_profile`,
  `app_entitlements` and `pick_identity` map to `decode_profile`,
  `find_profile(…, devices=build_manager_devices())`,
  `signing_entitlements` and `keychain_identity`; `tools/build_ios.py`'s
  `source_revision` and `app_icon` map to `source_revision` and
  `make_loose_icons`.
- **FlatOut 2**: `manager-ios-development.py`'s profile checks map to
  `check_profile` (it also rejects `ProvisionsAllDevices` profiles, which
  stays a port rule), `signing_entitlements(…, containers=[ICLOUD_CONTAINER])`,
  `pick_identity` and `build_manager_settings`; the CMake revision step maps
  to `cu_source_revision.py --header`.
- **NOLF**: adopt the base keys for the external display and ProMotion; stamp
  `NOLFSourceRevision` with `--full --dirty-suffix ''`.
- **Sarahmon**: `tests/ios/with_simulator.py` is the wrapper (2026-12-18).
