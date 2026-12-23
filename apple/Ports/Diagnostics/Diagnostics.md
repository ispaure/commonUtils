# Diagnostics

For port maintainers who want a private, bounded session journal that a
player can export and share from the app. After adoption the port records
events from C, C++ or Objective-C, knows how the previous session ended
(clean exit, closed in the background, crash or kill while in use), and
shares a redacted report through the share sheet with the file discarded
afterwards.

The module has two layers:

| File | Responsibility |
| --- | --- |
| [CUDiagnostics.h](../../../ports/Diagnostics/include/CUDiagnostics.h), [CUDiagnostics.c](../../../ports/Diagnostics/src/CUDiagnostics.c) | Plain C core in `ports/Diagnostics`, shared with Android: journal files, rotation, lock, redaction, previous-session classification, export copy, per-launch folder pruning. No Foundation. |
| [include/CUDiagnosticsSession.h](include/CUDiagnosticsSession.h), [src/CUDiagnosticsSession.m](src/CUDiagnosticsSession.m) | Foundation/UIKit layer: configuration, build identity, session header, export file, share sheet, optional lifecycle observation. iOS and macOS; the share sheet is iOS only. |
| [tests/](tests/) | Host tests (Foundation layer, adoption shim) and device/Simulator compile checks; the C core's tests run with `ports/tests/run_tests.sh`. |

It was generalized from the diagnostics code of existing ports: the
JSON-lines journal and export, redaction, previous-session classification,
launch-folder pruning and the share sheet. Every name, folder, key and string
is configuration; the defaults are derived from the app name.

## Concepts

- **Session file.** Each process writes one *current* file. At start the file
  left by the previous process is classified, then renamed to the *previous*
  file, so an export always carries the last two sessions.
- **Segment limit.** With a limit (e.g. 64 KiB), a line that would grow the
  current file past it rotates the current file into the previous one and
  starts a new current file, which begins with the same session header. With
  0, a session is one unbounded file.
- **Formats.** JSON lines (`{"context":[1,2,3],"event":"layout","unix_ms":…}`,
  keys sorted, one object per line) or text (`+12.3 s  state: active`).
- **Lifecycle markers.** `CUDiagMarkLifecycle` writes a configurable marker.
  The next start reads the last marker: clean exit → `CLEAN`, background →
  `BACKGROUND`, active (or no marker at all) → `UNEXPECTED`.
- **Lock.** An optional `flock` file keeps a second process (for example a
  second macOS instance) from interleaving lines; that process's start fails.

## C API (CUDiagnostics.h)

| Function | Contract |
| --- | --- |
| `bool CUDiagStart(const CUDiagConfig *, CUDiagPrevious *previous)` | Creates the folder (0700), takes the lock, classifies and rotates the previous file, opens a new one. Copies the configuration. False when the folder or lock is unavailable; nothing is recorded then. Calling again restarts. |
| `void CUDiagStop(void)` / `bool CUDiagIsRunning(void)` | Closes and unlocks; later records are ignored. |
| `void CUDiagRecord(const char *format, ...)` | printf-style text, flattened to one line and redacted. JSON lines: event `log_event` (default `"log"`) with `"message"`. |
| `void CUDiagRecordEvent(const char *event, const int64_t *values, size_t count)` | Event with integer context (`"context":[…]`; text: `event 1 2 3`). |
| `void CUDiagRecordEventMessage(const char *event, const char *format, ...)` | Event with redacted text (`"message"`; text: `event: text`). |
| `bool CUDiagRecordEventCoalesced(event, values, count, compared, window_seconds)` | Drops a repeat of the same event whose first `compared` values match within the window. Returns whether it wrote. |
| `void CUDiagMarkLifecycle(CUDiagLifecycle)` | `ACTIVE`, `INACTIVE`, `BACKGROUND`, `CLEAN_EXIT`. |
| `char *CUDiagCopySessions(limit, previous_title, current_title, size_t *length)` | Previous then current file, each its last `limit` bytes cut to whole lines, each followed by `"\n"`; optional title lines. Caller frees. |
| `size_t CUDiagRedact(char *text, size_t size, const CUDiagRedaction *)` | In place, bounded by `size`. |
| `CUDiagPrevious CUDiagClassify(text, length, config)` | Pure classifier used at start. |
| `CUDiagPreviousName` / `CUDiagPreviousDescription` | `"background"` / `"closed by iOS in the background"`, and so on. |
| `int CUDiagPruneLaunchFolders(dir, keep, current)` / `CUDiagLaunchFolderName` | Per-launch `<unix seconds>-<pid>` folders: keep the newest `keep` and `current`. |

`CUDiagConfig` fields and defaults:

| Field | Default | Notes |
| --- | --- | --- |
| `directory` | required | Created with mode 0700. |
| `current_name` / `previous_name` | `diagnostics.jsonl` / `diagnostics.previous.jsonl` (text: `session.txt` / `previous-session.txt`) | |
| `lock_name` | none | E.g. `diagnostics.lock`. |
| `format` | `CU_DIAG_FORMAT_JSONL` | |
| `segment_limit` | 0 (unbounded) | E.g. 65536. |
| `segment_header` | none | Written first in every current file. |
| `log_event` | `"log"` | |
| `lifecycle` | JSONL `scene-active`, `scene-inactive`, `scene-background`, `app-will-terminate`; text `state: active`, `state: inactive`, `state: background`, `end` | |
| `resume_markers` | none | Extra "active" markers, e.g. `scene-resume`. |
| `redaction` / `redaction_disabled` | defaults / false | Applied to messages, not event names or integers. |
| `classify_limit` | 1 MiB | Bytes read from the end of the previous file. |
| `unix_milliseconds`, `monotonic_seconds` | system clocks | For tests. |

Redaction (`CUDiagRedaction`) applies, in order: ordered literal
replacements; app containers (`…/Application/<UUID>` or `…/AppGroup/<UUID>`
from the start of the path) → `<container>`; `Devices/<UUID>` → `<device>`;
`/Users/<name>` → `/Users/<user>`; digit rules (exact length and prefix, not
inside a longer number, e.g. Steam IDs); e-mail addresses → `<email>` unless
the token ends with a file extension (`Icon@2x.png`). A NULL replacement turns
a rule off. Output never exceeds the buffer; the end is cut instead.

Threading: every function is thread safe (one process-wide mutex). Records
are written with `write(2)` to an `O_APPEND` descriptor, so a killed process
loses at most the line being written; a short write moves the next line to a
new file.

## Objective-C API (CUDiagnosticsSession.h)

`CUDiagnosticsConfiguration *c = [CUDiagnosticsConfiguration configurationWithAppName:@"App"]`
gives these defaults (`<App>` is the app name):

| Property | Default |
| --- | --- |
| `format` | JSON lines (setting text switches untouched default file names to `session.txt`, `previous-session.txt`, `<App> Diagnostics.txt`) |
| `directoryURL` → `resolvedDirectoryURL` | iOS `Library/Application Support/<App> Diagnostics`; macOS `Library/Logs/<App>` |
| `excludesDirectoryFromBackup` | YES (iOS) |
| `currentFileName`, `previousFileName`, `lockFileName` | `diagnostics.jsonl`, `diagnostics.previous.jsonl`, `diagnostics.lock` |
| `segmentByteLimit`, `exportSegmentByteLimit` | 65536, 65536 |
| `buildIdentityResourceName` | `<App>Build.json` (bundle resource; its JSON object becomes `build.identity`, `{}` when missing) |
| `sourceRevisionInfoKey` | `CUSourceRevision` (written as `build.source_revision` when the key exists) |
| `additionalBuildFields` | none (block returning JSON-safe values merged into `build`) |
| `bundle` | the app bundle (on macOS also when the executable runs nested in a bundle) |
| `activeMarker`, `inactiveMarker`, `backgroundMarker`, `cleanExitMarker`, `resumeMarkers` | C defaults, `@[]` |
| `observesApplicationLifecycle` | NO. YES (iOS) records markers from UIApplication notifications and `atexit`, plus memory warnings, thermal state and Low Power Mode. |
| `redaction`, `redactsMessages`, `redactsNote` | `+[CUDiagnosticsRedaction defaultRedaction]` (bundle path → `<app>`, home → `<home>`, then the C defaults), YES, YES |
| `reportTitle`, `exportDirectoryName`, `exportFileName` | `<App> Diagnostics`, `<App> Diagnostic Export` (inside `NSTemporaryDirectory()`), `<App> Diagnostics.jsonl` |
| `noteCharacterLimit`, `noteReportKey`, `previousSessionReportKey` | 1000, `player_description`, `previous_session` (nil omits it) |
| `stringsTable`, `stringsBundle` | `Localizable`, main bundle |

`CUDiagnosticsSession`:

| Member | Contract |
| --- | --- |
| `+startWithConfiguration:error:` | Starts the journal with a header `{"build":…,"event":"process-start","schema":1,"session":UUID,"unix_ms":…}` (text: one identity line) and becomes `currentSession`. Error `CUDiagnosticsErrorUnavailable` when the folder or lock is unavailable. |
| `previousSession`, `previousSessionDescription`, `sessionIdentifier`, `buildInfo` | Read-only state. |
| `+buildVersionStringWithConfiguration:` | `Version 0.4.7 · Build 34`. |
| `+buildInfoWithConfiguration:` | `identity`, `version`, `bundle_build`, `image_uuid`, `platform`, `os`, `model`, optional `source_revision`, extra fields. |
| `-log:`, `-recordEvent:values:`, `-markLifecycle:` | Wrappers of the C API. |
| `-exportReportWithNote:error:` | Writes `<tmp>/<exportDirectoryName>/<exportFileName>`: JSON lines header `{"build":…,"player_description":note,"previous_session":…,"report":title,"schema":1}` then both files; text: title, identity, previous-session and note lines, then both files under `===== Previous session =====` / `===== Current session =====`. The note is cut at `noteCharacterLimit` composed characters and redacted when `redactsNote`. |
| `+discardExport:`, `-discardStaleExports` | Removes a report (and its empty folder) or every leftover report. |
| `-presentShareSheetFromViewController:sourceView:barButtonItem:note:completion:` | iOS. Exports, presents from the topmost presented controller, anchors the iPad popover, discards the file when the sheet closes; on failure shows an alert. |
| `+presentShareSheetForFileURL:fromViewController:sourceView:barButtonItem:discardAfterward:completion:` | iOS. The same for a file the port prepared itself. |
| `-stop` | Stops the journal and observers. |

Localizable keys (table `stringsTable` in `stringsBundle`, English defaults):
`CUDiagnostics.BuildVersion` (`Version %@ · Build %@`, two object arguments),
`CUDiagnostics.ExportFailedTitle` (`Could not export diagnostics`),
`CUDiagnostics.ExportFailedMessage` (`Check available storage, then try Export Diagnostics again.`),
`CUDiagnostics.OK`, `CUDiagnostics.Previous.None|Clean|Background|Unexpected`.
Report contents stay English.

## Adopt the module

1. Add sources `ports/Diagnostics/src/CUDiagnostics.c` and
   `apple/Ports/Diagnostics/src/CUDiagnosticsSession.m` (compile the `.m` with
   `-fobjc-arc`). The C file needs no flags; plain C engines can link only it.
2. Add include directories `ports/Common/include`, `ports/Diagnostics/include` and
   `apple/Ports/Diagnostics/include`.
3. Link Foundation (and UIKit on iOS). No Info.plist key is required;
   `CUSourceRevision` (see [AppTemplate](../AppTemplate/AppTemplate.md)) adds the
   source revision.
4. Start the session before engine code records events (earlier records are
   dropped): `[CUDiagnosticsSession startWithConfiguration:c error:nil]`.
5. Record from engine code with `CUDiagRecord…`; offer an "Export
   Diagnostics…" control that calls `presentShareSheetFromViewController:…`.

Minimum iOS 16 (macOS 11 for the Foundation layer). No iOS 27 API is used.
Expected result: `diagnostics.jsonl` grows in the journal folder and the share
sheet offers `<App> Diagnostics.jsonl`. If start returns nil, another process
holds the lock or the folder can't be created: the error carries the path.

## Verify

From the repository root on a Mac with Xcode:

```sh
apple/Ports/Diagnostics/tests/run_tests.sh
```

It compiles every source for `arm64-apple-ios16.0` and the Simulator with
`-Wall -Wextra -Werror`, includes the headers from C, C++, Objective-C and
Objective-C++, runs the C core and Foundation tests on macOS under ASan and
UBSan, and compiles and runs the adoption shim below. Host runs set
`CFFIXED_USER_HOME` and `TMPDIR` to the scratch folder so no real journal is
touched. The share sheet and lifecycle observation need a manual check in
the app.

## Migration map

For an app that already has its own diagnostics journal and wants to keep its
API, file names and export format:

| Before adoption | After adoption |
| --- | --- |
| The app's diagnostics source (journal, rotation, lock, build info, export) | Becomes the shim below: enum → name mapping, coalescing policy, lazy start. Everything else comes from the module. |
| The app's diagnostics header (`AppBuildVersion`, `AppExportDiagnostics`, `AppDiscardDiagnosticsExport`) | Unchanged declarations; implemented by the shim. Callers such as the launcher need no change. |
| A public recording header for engine or game modules (`AppDiagnostic`, `AppRecordDiagnostic`, possibly resolved with `dlsym(RTLD_MAIN_ONLY, …)` by separately loaded modules) | Stays in the app unchanged. Modules keep resolving `AppRecordDiagnostic` from the main image. |
| A build identity JSON resource | Read by the module (`buildIdentityResourceName`, default `<App>Build.json`, e.g. `SampleBuild.json`). |
| Tests that include the old source and reach into its internals | Replace with the module's tests plus a shim check like [tests/adoption_example.mm](tests/adoption_example.mm); such tests can't compile against the shim. |
| Build source lists | Add the two module sources, `-fobjc-arc` for the `.m`, the two include directories. |

Files and keys that stay identical with `configurationWithAppName:@"Sample"`:
iOS folder `Library/Application Support/Sample Diagnostics` (excluded from
backup, mode 0700), `diagnostics.jsonl`, `diagnostics.previous.jsonl`,
`diagnostics.lock`, 64 KiB segments with the same header object on each,
event lines `{"context":[v,d,e],"event":"<name>","unix_ms":…}`, export
`$TMPDIR/Sample Diagnostic Export/Sample Diagnostics.jsonl` made of the
header line, the previous file, a newline, the current file and a newline,
the 1000-character note in `player_description`, and `Version %@ · Build %@`.
Set what differs from the defaults: a macOS folder other than
`Library/Logs/<App>` (the example uses `Library/Logs/SampleMac`), extra active
markers such as `resumeMarkers = @[@"scene-resume"]`, and, for a
byte-identical export header, `redactsNote = NO` and
`previousSessionReportKey = nil` (both opt-in improvements otherwise).
Journals from before the upgrade that use the same names and format still
count: the first export after the upgrade contains the previous session
(covered by `TestJSONLinesSession` and `test_legacy_journal`).

The shim, compiled and run by `run_tests.sh` (the test file declares the
app's enum and functions itself):

```objc
// The app's diagnostics source after adoption. AppDiagnostic and the four
// functions are declared in the app's own header.
#import "CUDiagnosticsSession.h"
#include <mutex>

namespace {
std::mutex startLock;

CUDiagnosticsConfiguration *Configuration() {
    CUDiagnosticsConfiguration *configuration = [CUDiagnosticsConfiguration configurationWithAppName:@"Sample"];
#if !TARGET_OS_IOS
    NSURL *library = [NSFileManager.defaultManager URLsForDirectory:NSLibraryDirectory
                                                          inDomains:NSUserDomainMask].firstObject;
    configuration.directoryURL = [library URLByAppendingPathComponent:@"Logs/SampleMac" isDirectory:YES];
#endif
    configuration.resumeMarkers = @[@"scene-resume"];
    // Byte-for-byte the pre-module export header: no redaction of the typed
    // description and no previous_session key. Drop these two lines to opt in.
    configuration.redactsNote = NO;
    configuration.previousSessionReportKey = nil;
    return configuration;
}

// The app opened its journal on the first record; keep that, and retry while
// another process holds the lock, as before.
bool EnsureStarted() {
    std::lock_guard<std::mutex> guard(startLock);
    if (CUDiagIsRunning()) return true;
    @autoreleasepool {
        return [CUDiagnosticsSession startWithConfiguration:Configuration() error:nil] != nil;
    }
}

const char *EventName(AppDiagnostic event) {
    static const char *const names[] = {
        "game-start", "game-exit", "app-will-terminate", "engine-init", "engine-error",
        "missing-assets", "storage-error", "invalid-options", "renderer-error",
        "profile-read-error", "profile-write-error", "save-write-error", "save-read-error",
        "missing-sound", "missing-music", "input-devices", "layout",
        "audio-output", "audio-error", "audio-route", "audio-interruption", "audio-services",
        "scene-active", "scene-inactive", "scene-background", "scene-disconnect", "scene-resume",
        "dialogue-data-unavailable"};
    unsigned index = static_cast<unsigned>(event);
    return index < sizeof(names) / sizeof(*names) ? names[index] : nullptr;
}

bool Coalesced(AppDiagnostic event) {
    return event == AppDiagnostic::MissingMusic || event == AppDiagnostic::MissingSound ||
           event == AppDiagnostic::AudioError || event == AppDiagnostic::DialogueDataUnavailable;
}
} // namespace

extern "C" void AppRecordDiagnostic(AppDiagnostic event, int value, int detail, int extra) {
    const char *name = EventName(event);
    if (!name || !EnsureStarted()) return;
    const int64_t context[] = {value, detail, extra};
    if (Coalesced(event)) CUDiagRecordEventCoalesced(name, context, 3, 2, 2.0); // same value+detail within 2 s
    else CUDiagRecordEvent(name, context, 3);
}

NSString *AppBuildVersion(void) {
    return [CUDiagnosticsSession buildVersionStringWithConfiguration:Configuration()];
}

NSURL *AppExportDiagnostics(NSString *description, NSError **error) {
    if (!EnsureStarted()) {
        if (error) *error = [NSError errorWithDomain:NSCocoaErrorDomain code:NSFileReadUnknownError userInfo:nil];
        return nil;
    }
    return [CUDiagnosticsSession.currentSession exportReportWithNote:description error:error];
}

void AppDiscardDiagnosticsExport(NSURL *report) {
    [CUDiagnosticsSession discardExport:report];
}
```

Behaviour differences to know: the module adds `source_revision` to `build`
once the app's Info.plist carries `CUSourceRevision`, and validates Mach-O
load commands more strictly when reading the image UUID (same value).
Optionally replace a hand-written share action with
`presentShareSheetFromViewController:sourceView:barButtonItem:note:completion:`,
which shows the export-failure alert from the localizable keys above.

## Other ports

Other journal designs map onto the module like this:

- **Text journal, one unbounded file per session**: text format, a
  `directoryURL` such as `Documents/Diagnostics`, `segmentByteLimit = 0`,
  `lockFileName = nil`, `observesApplicationLifecycle = YES` (replaces a
  hand-written notification block and `atexit` handler). Keep an existing
  Info.plist revision key, e.g. `sourceRevisionInfoKey = @"AppSourceRevision"`,
  until it is renamed. Custom redaction starts from `emptyRedaction` and adds,
  for example, a literal `getenv("HOME")` → `~`, `containerReplacement =
  @"<app>"`, `userNameReplacement = @"~"`, `simulatorDeviceReplacement = nil`,
  the digit rule `7656119`/17/`<steam id>` and its own `fileExtensions`. A
  separate identity line moves into the session header; extra start-up lines
  (game patch, memory, storage, frame rate) stay as `CUDiagRecord` calls, and
  existing logging macros can become thin wrappers over `CUDiagRecord`.
- **Per-launch folders with redirected stdout** (all engine output is logged,
  not a two-file journal): keep that model and adopt the parts:
  `CUDiagPruneLaunchFolders` for pruning, `CUDiagnosticsRedaction`
  (`defaultRedaction`) for redaction, and
  `+presentShareSheetForFileURL:…discardAfterward:YES` for sharing. Report
  assembly over the newest launches stays in the port. Optionally start a
  JSON-lines session beside it for previous-session classification.
- **Snapshot journal** (rewrites a fixed-size JSON snapshot after every event,
  with a review screen that edits reproduction notes before sharing): either
  migrate to JSON lines (map the event enum to names as the shim does, set
  `sourceRevisionInfoKey`, use `additionalBuildFields` for extra identity
  fields such as a retail manifest digest or a second image UUID) and keep the
  review controller calling `exportReportWithNote:error:`, or keep it as is.
  The snapshot format is not read by this module.
