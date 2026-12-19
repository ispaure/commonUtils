# RetailImport

For port maintainers whose app plays from the player's own copy of the game.
After adoption the port lets the player pick their installation folder in
Files, checks every required file against the build's SHA-256 manifest,
copies it into app storage and publishes it with one atomic rename. A failed,
cancelled or killed import never leaves a half-copied tree where the game
reads its files, and a previous verified import stays in place.

| File | Responsibility |
| --- | --- |
| [include/CURetailImport.h](include/CURetailImport.h), [src/CURetailImport.m](src/CURetailImport.m) | Manifest, options, store and the import transaction (Foundation, ARC). |
| [tests/](tests/) | Device/Simulator compile checks and a host test against a NOLF2-shaped fixture. |

It was extracted from NOLF2's `runtime/kernel/src/sys/ios/ios_retail.mm`
(store layout, Pending/Active swap, receipt, link-safe opens, loose groups,
hashing the staged copy) with FlatOut 2's `runtime/host/ios_retail_import.mm`
options (sizes, case-insensitive names, hashing while copying, a profile
string as receipt, free-space check). The picker screen, wording and what a
port does after an import stay in the port.

## API

### Manifest

`CURetailImportManifest` lists the required files and loose groups:

- `+manifestWithData:groupRoot:error:` parses NOLF2's `retail-manifest.json`
  schema: `files` maps a path to a lower-case SHA-256 hex digest, or to
  `{"sha256": …, "size": N}`; `loose` maps a group name to
  `{"extensions": [".ltb", …], "count": N, "sha256": …}`. A group's folder is
  `<groupRoot>/<name>` (NOLF2: `Game`). Paths must be relative, without empty,
  `.` or `..` components. The exact bytes become `contract`, the receipt a
  verified import keeps.
- `-initWithFiles:groups:contract:` builds one in code
  (`CURetailImportFile fileWithSourcePath:sha256:size:`, size `-1` when
  unchecked; `CURetailImportGroup groupWithFolder:extensions:count:sha256:`).
- `totalFileCount` (files plus every group's count) and `knownByteCount` (sum
  of sizes, `-1` when any size is unknown or there are groups).

A loose group matches every regular file under its folder, recursively,
whose lower-cased extension is listed. There must be exactly `count`, and the
SHA-256 of `"<destination>\0<file sha256 hex>\n"` concatenated in literal
destination order must equal `sha256` — so file names and contents are both
covered. This is the digest NOLF2's `iosbuild/retail.py` writes.

### Options

`CURetailImportOptions` (defaults reproduce NOLF2):

| Property | Default | Meaning |
| --- | --- | --- |
| `destinationForSource` | nil (unchanged) | On-disk relative name for a source path; must stay relative and safe. |
| `caseInsensitiveSourceNames` | NO | Match source path components ignoring case; two matches are `DuplicateFile`. |
| `verifiesStagedCopy` | YES | Hash the staged copy after writing it (NO: hash while copying). |
| `synchronizesFiles` | NO | `fsync` each copied file and the receipt. |
| `checksFreeSpace` | YES | Refuse before copying when `knownByteCount` doesn't fit. |
| `progressCountsBytes` | NO | Progress in bytes when `knownByteCount` is known, otherwise files. |
| `bufferSize` | 256 KiB | Copy buffer (minimum 4 KiB). |
| `messageForError` | nil | Port wording for each error code. |
| `progressDescription` | nil | `localizedAdditionalDescription` for each file or group. |
| `stringsTable`, `stringsBundle` | nil | Where the default texts are localized. |

### Store

`CURetailStore` owns two folders under its URL: `pendingName` (`Pending`)
during an import and `activeName` (`Active`) once verified, with the files
under `payloadName` (`Retail`; nil for none) and the receipt at
`receiptName` (`contract.json`). `+storeInApplicationSupportNamed:` puts it in
`Library/Application Support/<name>`; `excludesFromBackup` (YES) marks the
store folder as excluded from backups. `payloadURL` is where the game reads
its files.

| Method | Contract |
| --- | --- |
| `-hasVerifiedImportForManifest:options:checkSizes:` | The Active receipt equals `contract`; with `checkSizes`, every file of known size is also a regular file of that size at its destination. Cheap enough for each launch. |
| `-discardInterruptedImport` | Removes Pending unless an import holds the store lock. Call off the main thread at launch. |
| `-importFromFolder:manifest:options:progress:error:` | Synchronous import. The caller holds security-scoped, coordinated read access. |
| `-importFromPickedFolder:manifest:options:progress:completion:` | Takes security scope, coordinates reading (`NSFileCoordinatorReadingWithoutChanges`), imports on a user-initiated global queue, and calls `completion(imported, error)` on the main queue. Cancelling the progress cancels the coordinator too; an existing `cancellationHandler` still runs. |

An import: takes an exclusive non-blocking `flock` on the store folder
(`Busy` otherwise), recreates Pending, checks free space, copies each file
(opened with `O_NOFOLLOW_ANY | O_NONBLOCK` relative to the picked folder, so
no component may be a link and special files are rejected without hanging;
written `O_EXCL` with mode 0600), compares digests and sizes, checks each
group, writes the receipt, then swaps Pending and Active with
`renamex_np(RENAME_SWAP)` (`RENAME_EXCL` the first time) and removes Pending.
Process death at any point leaves the previous Active or the new one.
Progress cancellation is checked before each read.

### Errors

`CURetailImportErrorDomain`; `CURetailImportFileKey` names the manifest path
or group folder; IO errors carry the POSIX error in `NSUnderlyingErrorKey`.

| Code | Default text (localizable key `CURetailImport.Error.<Name>`) |
| --- | --- |
| `SourceUnavailable` 1 | Choose the folder that contains the game files. |
| `ManifestUnavailable` 2 | The build's game file manifest is unavailable. |
| `Busy` 3 | Game file storage is busy. Try importing again. |
| `MissingFile` 4 | Missing or unreadable game file: %@ |
| `MissingFolder` 5 | Missing or linked game folder: %@ |
| `DuplicateFile` 6 | Duplicate or linked game file: %@ |
| `Mismatch` 7 | This file does not match the supported game files: %@ |
| `IncompleteGroup` 8 | Incomplete game files in %@ |
| `IncompatibleGroup` 9 | Incompatible game files in %@ |
| `InsufficientSpace` 10 | There is insufficient space for the game files. Free some storage and try again. |
| `IO` 11 | Could not access %@ (%@). — the file (or `CURetailImport.GameFiles`, "the game files") and `strerror` |
| `Cancelled` 12 | Import cancelled. |

Progress text: `CURetailImport.Progress`, "Copying and checking %@".

## Adopt it

1. Add `src/CURetailImport.m` (ARC) to the app target and
   `apple/Ports/Common/include` and `apple/Ports/RetailImport/include` to the
   header search paths. Link Foundation (CommonCrypto is in libSystem).
2. Ship the manifest as a bundle resource and parse it at launch, or build it
   in code.
3. At launch, on a background queue: `[store discardInterruptedImport]`, then
   `hasVerifiedImportForManifest:` to decide between Play and Import.
4. Present `UIDocumentPickerViewController` with
   `initForOpeningContentTypes:@[UTTypeFolder] asCopy:NO`; in the delegate
   call `importFromPickedFolder:…` with an `NSProgress` your UI observes.
5. Read game files from `store.payloadURL`.

No Info.plist keys or entitlements are needed; `UIFileSharingEnabled` is not
required for the picker. Minimum iOS 16 (macOS 11 for host tools);
`O_NOFOLLOW_ANY` needs iOS 14.5/macOS 11.3, below the minimum. The data
volume on iOS is case-sensitive: use `destinationForSource` to give every
file the single spelling the engine looks up, and `caseInsensitiveSourceNames`
when players' copies vary in case.

Expected result: a correct folder imports and `hasVerifiedImport…` is YES on
the next launch; a wrong folder shows the error for the first failing file
and keeps any earlier import. If imports fail with `SourceUnavailable` for a
folder on a file provider, check the delegate passes the picked URL
unchanged (security scope belongs to that URL).

## Verify

```sh
apple/Ports/RetailImport/tests/run_tests.sh <empty scratch folder> [<NOLF2 checkout>]
```

It compiles the source for device and Simulator (`-Wall -Wextra -Werror`),
includes the header from C, C++, Objective-C and Objective-C++, writes a
NOLF2-shaped fixture (`make_fixture.py`; with a NOLF2 checkout, NOLF2's own
`iosbuild/retail.py` must accept it first) and runs `test_retail_import.m`
under ASan/UBSan: manifest validation, NOLF2 layout and receipt, failed
re-imports keeping Active, swaps, group count/content/name changes, linked
files, folders, group members and groups, FIFOs, missing source, cancellation
before and mid-import, the store lock and `discardInterruptedImport`, a
FlatOut 2-shaped flat import with sizes and byte progress, and the picker
helper's main-queue completion. Set `CU_RETAIL_CASE_SENSITIVE_DIR` to a
folder on a case-sensitive volume (e.g. a `hdiutil create -fs
"Case-sensitive APFS"` image) to also check case matching, ambiguous names
and the free-space refusal. The picker UI and file-provider folders need a
manual check on a device.

## NOLF2 migration

`ios_retail.{h,mm}` becomes a thin shim; the launcher and window code keep
their calls.

| NOLF2 today | With RetailImport |
| --- | --- |
| `NOLFRetailStore()` | `[CURetailStore storeInApplicationSupportNamed:@"NOLF2 Imported Files"]` (defaults: `Pending`, `Active`, `Retail`, `contract.json`, excluded from backup). |
| `NOLFRetailManifest()` + parsing in `NOLFImportRetail` | `[CURetailImportManifest manifestWithData:<retail-manifest.json bytes> groupRoot:@"Game" error:]`. |
| `Canonical()` | `options.destinationForSource` = the same function: `Game/…` lower-cased, `autoexec.cfg` and `Profiles/default.prf` → `Defaults/<name>`. |
| `NOLFHasVerifiedImport(store, manifest)` | `[store hasVerifiedImportForManifest:manifest options:nil checkSizes:NO]` (NO: receipt only, as today). |
| `NOLFDiscardInterruptedImport(store)` | `[store discardInterruptedImport]`. |
| `NOLFImportRetail(url, store, manifest, progress, &error)` | `[store importFromFolder:url manifest:manifest options:options progress:progress error:&error]`, inside the launcher's existing coordinated block (or replace that block with `importFromPickedFolder:`). |
| English strings in `Fail()` | `options.messageForError`, returning NOLF2's texts: SourceUnavailable "Select the folder containing the NOLF2 v1.3 installation.", MissingFile "Missing or unreadable v1.3 file: %@", Mismatch "This file does not match NOLF2 v1.3: %@", MissingFolder "Missing or linked v1.3 folder: %@", DuplicateFile "Duplicate or linked retail file: %@", IncompleteGroup "Incomplete v1.3 files in %@", IncompatibleGroup "Incompatible v1.3 files in %@", IO "Could not access %@ (%s)." with "the verified game folder" when no file is named, ManifestUnavailable "The build's retail manifest is unavailable.", and the Busy, InsufficientSpace and Cancelled texts unchanged. |

Stays in NOLF2: `NOLFUsesImportedRetail()` (`NOLF2RetailMode`),
`NOLFGameFilesURL()` (bundle `Retail` vs `store.payloadURL`), the launcher UI,
and `iosbuild/retail.py` (build-time staging and manifest).

Differences to know: the shared code rejects a manifest only when it has no
files and no groups (NOLF2 also required both to be non-empty; its manifest
has both), retries reads and writes interrupted by `EINTR`, writes the
receipt with `O_EXCL` instead of `-[NSData writeToURL:]`, and checks free
space only when every size is known (never for NOLF2's manifest, which has no
sizes). The on-disk tree, receipt bytes and digests are identical, so an
existing NOLF2 import stays verified after the switch.

## Other ports

- **FlatOut 2**: store `RetailData` with `activeName` `active`,
  `pendingName` `staging`, `payloadName` nil and `receiptName` `.verified`;
  a manifest built from `retailFiles` (name, size, sha256) with `contract`
  the `fo2ios::retailProfile` bytes; options `caseInsensitiveSourceNames`,
  `verifiesStagedCopy` NO, `synchronizesFiles`, `progressCountsBytes`;
  `checkSizes:YES`. Its `NSDirectoryEnumerationSkipsHiddenFiles` listing has
  no equivalent (hidden names never match the manifest, so the result is the
  same). Its space message with the formatted size goes in
  `messageForError`. The import screen stays in the port.
- **NOLF**: not a fit. `InstalledRetailStage` verifies a recipe of byte spans
  across files, produces a factory configuration and publishes through
  pinned file descriptors; keep it in the port.
- **Portal 2**: no retail import today.
