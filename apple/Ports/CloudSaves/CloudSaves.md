# CloudSaves

For developers of the iOS game ports who build with CMake or plain clang. After
reading this you can add iCloud save sync to a port: one CloudKit record in the
player's private database holding a snapshot of the synced save files, a conflict
choice when two devices both changed, and a backup of the copy not chosen.

The code is ours, generalized from the sync code of existing ports (snapshot
and sync, localization, the container key and the provisioning-profile check).
Each game's save rules stay in the game, as a `CUSaveLayout`.

## How sync decides

Each device stores `{account, digest, erasedAt}` of its last sync (the
*baseline*). `cu_save_step` makes the whole decision: erases first (below), then
`cu_save_choose(local, has_local, remote, base)`, which compares this device's
digest, iCloud's and the baseline:

| Situation | Action |
| --- | --- |
| Before Play, this device holds no saves and iCloud does (not an erase) | offer them (below), whether sync is on or off |
| The record carries an erase this device has not synced with, and it has saves | ask (below), never download or merge |
| The same, this device has no saves | take the record (stays empty, or gets the new game) |
| No iCloud record | upload (or nothing for an empty device) |
| Same digest | nothing |
| Only iCloud changed, or a new empty device | download (the old saves become *Previous sync*) |
| Only this device changed | upload |
| Both changed | ask: **Keep This Device** (iCloud's copy saved as a dated *iCloud copy* backup, then upload), **Use iCloud Copy** (this device's saves kept as a dated *This device* backup), **Play Offline** |
| Both changed, and the game sets `merge` (never for an erased copy or an unseen erase) | combine: the game's `merge` block gets both copies and when each last changed; its result is installed (the old saves become *Previous sync*) and uploaded. A nil result asks as above |

An emptied device never deletes the iCloud copy; only **Erase Saved Games** →
**This Device and iCloud** does. Uploads use
`CKRecordSaveIfServerRecordUnchanged`, so a publish from another device in between
fails safely and asks for a new review. An iCloud account change stops sync until
the player turns iCloud Saves off and on again (from `manageFrom:`); a port whose
switch lives in a Settings bundle, where the app cannot see it turned off and on,
sets `followsAccountChanges` and the new account's first sync compares the saves
without a baseline. A download installs only before the
game has read its saves (`canRestore`); otherwise it waits for the next launch.

## Syncing while the game runs

A game that can read its saves again at any time sets `savesInstalled` (called right
after a sync replaced the files: read them again there, at once) and, when it keeps
progress in memory, `savesWillBeRead` (write it). It then calls `syncQuietlyFrom:` at
launch and on coming back instead of `beforePlayFrom:`: nothing waits and nothing shows,
failures are logged and tried again, and only what a sync can't decide is asked (the
restore offer, an erase on another device, copies the game can't combine). Uploads while
playing install a newer iCloud copy too. What the player does during a sync is combined,
never replaced, so such a game sets a merge block. `needsReview` says that sync waits
for the player (`manageFrom:`).

**Merging with a base.** With two copies alone, a merge can't tell what one device
removed from what the other added. `mergeWithBase` also gets the copy both last had in
common, kept as *Last sync.plist* in the backups folder, so counts can be added up
(mine + theirs - base) and removals followed. The base is nil, and the merge must then
lose nothing (for example keep the higher count), when:

- the devices never synced with each other, or the kept copy is missing or not the one
  the baseline names;
- one side holds no saves (an emptied device takes nothing away from iCloud);
- an upload ended without an answer (*Uploading.plist*) and another device synced since,
  so nobody can tell whether it arrived. When iCloud holds exactly that upload, it did,
  and becomes the base (`cu_save_base`).

After combining, iCloud's copy becomes the base before the upload, so a failed upload
never adds the same changes twice.

## Restore offer and erasing

Every game gets this by moving its commonUtils pin, as long as it calls
`beforePlayFrom:` on every Play, whether sync is on or off (with nothing to do it
calls `proceed` at once). Before Play, a device with no saves of its own (the
layout's `hasSavesInFiles:`, from `savesFilter`; a shared options file alone is
empty) looks in iCloud even when sync is off, a Settings-bundle switch
(`followsAccountChanges`) included, and asks once (`offersRestore`, default YES): *Saves Found in iCloud*, from which device and
when, and how many saves (`saveCountFormat`), with **Restore** (install them, then
turn iCloud Saves on) and **Start Fresh** (iCloud's copy stays; iCloud Saves turns
off on this device, its baseline is dropped). This replaces the silent download an
empty device used to get from **Play**; **Turn On** in `manageFrom:` still downloads
without asking. There is no offer, and no message, without an iCloud account,
offline, in a build not signed for the container (`availableInBuild`), or once the
game has read its saves (`canRestore`); the next launch checks again.
`cu_save_offer` decides.

**Erase Saved Games** is a standard action: CULauncher's Saves & Progression page
ends with it in any app that sets up CUCloudSaves (`offersEraseSavedGames`, or
`-[CULauncherBuilder eraseSavedGames]` to place it), and other apps call
`eraseSavesFrom:` (erasing until `beforePlayFrom:` lets the game start, then waiting
for the next launch) or `eraseSavesFrom:canErase:`. It asks in two short alerts,
so each fits an iPhone in landscape: *Erase Saved Games?* (what an erase does,
**Erase…**), then, in builds with iCloud, *Erase the iCloud Copy Too?* with the
two choices below. Then it resets the game's data to a fresh install: everything
in the save root, synced or not (saves, the game's own options, device files),
plus the paths in `alsoErases` outside it.
Only the paths `keepsOnErase` accepts stay, for a launcher that keeps its settings
files in the save root; settings in NSUserDefaults are never touched. What was
erased becomes a dated *Erased* backup in the backups folder (`Other files` holds
`alsoErases`), the way back after an accidental erase. The restore offer still
counts only real progress (`hasSavesInFiles:`), so a fresh install's default files
never hide it.

- **This Device Only** (first, the safe choice): iCloud's copy stays; iCloud Saves
  turns off here, and turning it on while empty brings the saves back. The notice
  says so and names where to turn it on (`settingsLocationName`: "Saves &
  Progression", or the Settings app path for a Settings-bundle switch, such as
  "Settings > <Game>").
- **This Device and iCloud**: first the iCloud record is replaced by an *erased
  record*: what the erase keeps (the synced files `keepsOnErase` accepts; usually
  none), with the erasing device and time (`erasedBy`, `erasedAt`), and its digest
  prefixed `erased-`. Every later upload copies `erasedAt` and `erasedBy` forward;
  only a new erase changes them, and Restore Erased Saves puts back the ones from
  before. A device whose baseline has an older `erasedAt` (or none) and that still
  has saves is asked once, at its next sync with a presenter (a background sync
  stops until then), whether the record is still the erased copy or a new game
  published after it: *Erase Saved Games Here Too?* (who erased, when, and the
  newer game's device and date) with **Keep This Device’s Saves** (uploads its copy
  whole over the record, `erasedAt` kept, so other devices are still asked) and
  **Erase This Device** (the same reset, then the erased copy) or, for a new game,
  **Use the New Game** (this device's saves kept as a dated *This device* backup).
  Either answer stores that `erasedAt`, so the question never comes back; **Play
  Offline** leaves it for next time. A device without saves takes the record
  silently. A device that took the erased copy and then changed (its options)
  republishes still marked erased. Games that set `merge` never merge an erased
  copy or a record whose erase they have not seen: those ask like the others. The
  replaced record, when it held saves, is kept as `<recordName>-previous`
  (`previousRecordName`). It is never offered on its own, neither is an erased
  record (a new device sees nothing to restore): the iCloud Saves menu
  (`manageFrom:`) shows **Restore Erased Saves** while a sync here last saw that
  copy. Restoring it keeps this device's saves as a dated *This device* backup,
  turns iCloud Saves on, publishes the copy as the sync record and drops the
  `-previous` record.

**Builds from before erased records** refuse one, because its digest is not 64
characters: *This version of the game cannot read the iCloud saves* (Play Offline
plays on). They never install it, so an erase on a new build cannot wipe a device
still on an old one; that device syncs again once updated. The record name and
format stay as they were, so no record-version bump is needed. Old builds do not
know `erasedAt`, though: once a new game is uploaded after an erase, a device still
on an old build treats it as an ordinary newer copy.

**CloudKit schema:** `erasedAt` (Date/Time) and `erasedBy` (String) are new fields
on the port's existing record type (default `GameSaves`). The development
environment adds them on the first save; deploy the schema to production in the
CloudKit console, for every port's container, before shipping a build with this
change, or the first "This Device and iCloud" in a production build fails to save.

**Start Fresh** and both erases leave a hidden marker in the save root
(`freshStartMarkerName`, `.CUCloudSavesFreshStart`), not in NSUserDefaults: the
offer stays away after a deliberate choice, and comes back after a reinstall or an
outside wipe of the folder, which remove it. A download that installs a copy
without saves (erased on another device) leaves the marker too; installing saves
removes it.

The module translates the restore offer and Erase Saved Games itself (cs, de, es,
fr, hu, it, pl, ru, zh-Hans, zh-Hant), in the app's language
(`preferredLocalizations`), whenever the app's strings table lacks a key; a game
puts a key in its own table only to change the wording (for example
`Career profiles: %lu`).

For Simulator UI tests, `simulatedCloudDirectory` keeps the record in a folder
instead of CloudKit (Simulator builds only), and
`seedSimulatedRecordWithFiles:device:savedAt:` writes one.

## Adoption

1. Compile `src/CUCloudSaves.m`, `src/CUSaveSnapshot.m` (ARC) and
   `src/cu_save_choose.c`; add `ports/Common/include` and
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
     those counts as empty and downloads instead of asking (for example a shared
     options file).
   - Structured saves: implement `CUSaveLayout`. Use
     `CUSaveSafeComponents`, `CUSaveReadCandidates` (payload deduplication and the
     size budget) and `CUSaveInvalidSnapshot`.
5. Set up once on the main thread and call the entry points:

   ```objc
   CUCloudSavesConfiguration *config = [CUCloudSavesConfiguration configurationWithSaveRoot:root layout:layout];
   config.defaultsPrefix = @"MyGame";            // MyGameCloudSavesEnabled, MyGameCloudSavesBaseline
   config.recordName = @"mygame-saves-v1";
   [CUCloudSaves setupWithConfiguration:config];
   // Play (always, sync on or off): [CUCloudSaves.shared beforePlayFrom:vc canRestore:!engineStarted proceed:^{ … }];
   // iCloud button:   [CUCloudSaves.shared manageFrom:vc canRestore:!engineStarted];
   // Erase button:    automatic in CULauncher; elsewhere [CUCloudSaves.shared eraseSavesFrom:vc];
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
| `installOptions` | backups beside the root in `<root name> Backups`; whole root replaced | `preservesUnsyncedFiles` keeps device-only files |
| `maxArchiveBytes` | 128 MiB | snapshots are decoded in memory |
| `settingsLocationName` | `Saves & Progression` | where messages send the player (the LaunchMenu category) |
| `assetFilePrefix`, `backgroundTaskName` | `Saves`, `Sync saves` | |
| `stringsTable`, `stringsBundle` | main bundle `Localizable` | English text is the key; a port's table also overrides a built-in string by that key (for example, a port whose `keepsOnErase` keeps the profile and settings rewords the erase confirmation's reset sentence), so rewording an English string changes its key: tell the ports that override it |
| `enableDescription` | "Sync saved games across devices signed in to the same iCloud account." | the manage prompt while sync is off |
| `offersRestore` | YES | the restore offer of an empty device before Play |
| `saveCountFormat` | `Saved games: %lu` | the restore offer's count line (for example `Career profiles: %lu`) |
| `freshStartMarkerName` | `.CUCloudSavesFreshStart` | hidden file in the save root after Start Fresh or an erase |
| `previousRecordName` | `<recordName>-previous` | the record "This Device and iCloud" replaced |
| `keepsOnErase` | nil (keep nothing) | paths in the save root that Erase Saved Games keeps: the launcher's own settings files |
| `alsoErases` | nil | game data outside the save root that Erase Saved Games removes too |
| `simulatedCloudDirectory` | nil | Simulator builds only: a folder stands in for CloudKit (UI tests) |
| `uploadInterval`, `retryDelay` | 10 s, 30 s | |
| `merge` | nil | combine both copies instead of asking, for saves that can be combined (result lists, newest settings); only when the sync may restore |
| `mergeWithBase` | nil | instead of `merge`: also gets the last synced copy ([above](#syncing-while-the-game-runs)) |
| `savesInstalled`, `savesWillBeRead` | nil | the game reads its saves again at any time, and writes what it holds in memory: allows `syncQuietlyFrom:` |
| `settleInterval` | 0 | a background upload waits until every synced file has been unchanged this long (for example 2 s for saves that are rewritten in place) |
| `log` | `NSLog` | |

## Compatibility

Existing apps keep their data by configuring the same container, record name,
defaults keys and layout: the archive and digest formats are those of the ports'
original sync code, unchanged, so old and new builds on different devices
interoperate. Backup
folder names are now dated (`iCloud copy 2026-12-18 17.20.05`) instead of UUIDs;
games never read backups. A port with its own archive format wraps its
reader and writer in a `CUSaveArchiveCodec` to keep its records readable.

A codec whose format records file dates implements the optional
`writeFiles:dates:toURL:limit:error:` and `readURL:limit:dates:error:`: uploads
then archive each file's version timestamp (`CUSaveVersionDates`) and downloads
and backups give the files their recorded dates (`CUSaveInstallFilesWithDates`),
so a game that orders its save list by file date keeps that order on
every device. Dates never enter the digest.

## Verification

`tests/run_tests.sh <out> [Simulator UDID]` compiles for iOS device and Simulator with warnings as
errors, includes the headers from C and C++, and runs the snapshot host test on
macOS (decision table, restore offer, digest vector, archive limits, layout
capture, installs and backups, erasing and the fresh-start marker). With a booted Simulator it also runs two devices
sharing one simulated iCloud through quiet syncs: both adding and taking, lost upload
answers, playing during a sync, an emptied device. The prompts
themselves are checked in a game's Simulator UI test with
`simulatedCloudDirectory`.
