# CloudSaves

For developers of the iOS game ports who build with CMake or plain clang. After
reading this you can add iCloud save sync to a port: one CloudKit record in the
player's private database holding a snapshot of the synced save files, a conflict
choice when two devices both changed, and a backup of the copy not chosen.

The code is ours (generalized from NOLF2's `ios_cloud_saves.mm` and
`ios_save_snapshot.mm`, with FlatOut 2's localization and container key and
Portal 2's provisioning-profile check). Each game's save rules stay in the game,
as a `CUSaveLayout`.

## How sync decides

Each device stores `{account, digest}` of its last sync (the *baseline*).
`cu_save_choose(local, has_local, remote, base)` compares this device's digest,
iCloud's and the baseline:

| Situation | Action |
| --- | --- |
| No iCloud record | upload (or nothing for an empty device) |
| Same digest | nothing |
| Only iCloud changed, or a new empty device | download (the old saves become *Previous sync*) |
| Only this device changed | upload |
| Both changed | ask: **Keep This Device** (iCloud's copy saved as a dated *iCloud copy* backup, then upload), **Use iCloud Copy** (this device's saves kept as a dated *This device* backup), **Play Offline** |
| Both changed, and the game sets `merge` | combine: the game's `merge` block gets both copies and when each last changed; its result is installed (the old saves become *Previous sync*) and uploaded. A nil result asks as above |

An emptied device never deletes the iCloud copy. Uploads use
`CKRecordSaveIfServerRecordUnchanged`, so a publish from another device in between
fails safely and asks for a new review. An iCloud account change stops sync until
the player turns iCloud Saves off and on again (from `manageFrom:`); a port whose
switch lives in a Settings bundle, where the app cannot see it turned off and on,
sets `followsAccountChanges` and the new account's first sync compares the saves
without a baseline. A download installs only before the
game has read its saves (`canRestore`); otherwise it waits for the next launch.

## Adoption

1. Compile `src/CUCloudSaves.m`, `src/CUSaveSnapshot.m` (ARC) and
   `src/cu_save_choose.c`; add `apple/Ports/Common/include` and
   `apple/Ports/CloudSaves/include`; link `CloudKit`, `UIKit`, `QuartzCore`.
2. Entitlements: `AppTemplate/iCloud.entitlements` (CloudKit service and the
   container). Builds signed without it keep sync unavailable.
3. Name the container: set `configuration.containerIdentifier`, or put it in
   Info.plist under `CUCloudSavesContainer` (key configurable; it must start with
   `iCloud.`). The embedded provisioning profile is checked for the container
   (`verifiesProvisioningProfile`); App Store and TestFlight installs carry no
   profile and are trusted. Simulator builds carry none either and are not signed
   for iCloud, so sync is unavailable there unless `availableInSimulator` is set.
4. Describe the synced files:
   - Flat or simple folders: `[[CUFileTreeSaveLayout alloc] initWithFilter:^BOOL(NSArray *parts){…}]`
     (every regular, non-hidden file the filter accepts; versions are
     `[inode, mtime s, mtime ns, size]` per file). Set `savesFilter` when some
     synced files are shared settings rather than saves: a device holding only
     those counts as empty and downloads instead of asking (FlatOut 2's
     `options.sav`).
   - Structured saves: implement `CUSaveLayout` (see NOLF2's `NOLFSaveLayout`). Use
     `CUSaveSafeComponents`, `CUSaveReadCandidates` (payload deduplication and the
     size budget) and `CUSaveInvalidSnapshot`.
5. Set up once on the main thread and call the entry points:

   ```objc
   CUCloudSavesConfiguration *config = [CUCloudSavesConfiguration configurationWithSaveRoot:root layout:layout];
   config.defaultsPrefix = @"MyGame";            // MyGameCloudSavesEnabled, MyGameCloudSavesBaseline
   config.recordName = @"mygame-saves-v1";
   [CUCloudSaves setupWithConfiguration:config];
   // Play:            [CUCloudSaves.shared beforePlayFrom:vc canRestore:!engineStarted proceed:^{ … }];
   // iCloud button:   [CUCloudSaves.shared manageFrom:vc canRestore:!engineStarted];
   // after saving:    CUCloudSavesUploadChanges(false);   // throttled to uploadInterval
   // to background:   CUCloudSavesUploadChanges(true);
   ```

## Configuration

| Property | Default | Notes |
| --- | --- | --- |
| `containerIdentifier` / `containerInfoPlistKey` | Info.plist `CUCloudSavesContainer` | nil disables sync |
| `verifiesProvisioningProfile` | YES | |
| `availableInSimulator` | NO | Simulator builds carry no provisioning profile and no iCloud entitlement; YES offers sync there anyway |
| `recordName`, `recordType` | `game-saves-v1`, `GameSaves` | record fields: `archive` (asset), `digest`, `device`, `savedAt` |
| `defaultsPrefix`, `enabledDefaultsKey`, `baselineDefaultsKey`, `errorDomain` | `CU` → `<prefix>CloudSavesEnabled`, `<prefix>CloudSavesBaseline`, `<prefix>CloudSaves` | set explicit keys to keep an app's existing names |
| `saveRoot`, `layout` | | |
| `codec` | `CUPlistSaveArchive` | binary plist path→data; SHA-256 over sorted, length-prefixed paths and payloads. Every device of a game must use the same codec |
| `installOptions` | backups beside the root in `<root name> Backups`; whole root replaced | `preservesUnsyncedFiles` keeps device-only files (FlatOut 2) |
| `maxArchiveBytes` | 128 MiB | snapshots are decoded in memory |
| `settingsLocationName` | `Saves & Progression` | where messages send the player (the LaunchMenu category) |
| `assetFilePrefix`, `backgroundTaskName` | `Saves`, `Sync saves` | |
| `stringsTable`, `stringsBundle` | main bundle `Localizable` | English text is the key |
| `enableDescription` | "Sync saved games across devices signed in to the same iCloud account." | the manage prompt while sync is off |
| `uploadInterval`, `retryDelay` | 10 s, 30 s | |
| `merge` | nil | combine both copies instead of asking, for saves that can be combined (result lists, newest settings); only when the sync may restore |
| `settleInterval` | 0 | a background upload waits until every synced file has been unchanged this long (FlatOut 2: 2 s, its saves are rewritten in place) |
| `log` | `NSLog` | |

## Compatibility

Existing apps keep their data by configuring the same container, record name,
defaults keys and layout: the archive and digest formats are NOLF2's (and FlatOut
2's) unchanged, so old and new builds on different devices interoperate. Backup
folder names are now dated (`iCloud copy 2026-12-18 17.20.05`) instead of UUIDs;
games never read backups. Portal 2 uses its own archive format: wrap
`save_archive.c` in a `CUSaveArchiveCodec` to keep its records readable.

A codec whose format records file dates implements the optional
`writeFiles:dates:toURL:limit:error:` and `readURL:limit:dates:error:`: uploads
then archive each file's version timestamp (`CUSaveVersionDates`) and downloads
and backups give the files their recorded dates (`CUSaveInstallFilesWithDates`),
so a game that orders its save list by file date (Portal 2) keeps that order on
every device. Dates never enter the digest.

## Verification

`tests/run_tests.sh <out>` compiles for iOS device and Simulator with warnings as
errors, includes the headers from C and C++, and runs the snapshot host test on
macOS (decision table, digest vector, archive limits, layout capture, installs and
backups).
