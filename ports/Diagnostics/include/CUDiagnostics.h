// Private diagnostics journal for the game ports: plain C core (Apple and Android).
//
// One session file ("current") per process, the previous session's file
// ("previous") kept beside it, an optional size bound that rotates the
// current file into the previous one, redaction of user paths and
// identifiers, previous-session classification and an export copy of both
// files. Thread safe. No Foundation or UIKit: engines written in C or C++ call
// it directly. Each platform adds build identity, the export file and sharing
// on top: CUDiagnosticsSession (apple/Ports) and Diagnostics (android/Ports).
//
// Guide: ports/Ports.md, apple/Ports/Diagnostics/Diagnostics.md
#ifndef CU_DIAGNOSTICS_H
#define CU_DIAGNOSTICS_H

#include "CUPortsBase.h"
#include <stdarg.h>

CU_EXTERN_C_BEGIN

// Line format of the session files.
//   JSONL: one JSON object per line, keys sorted, e.g.
//          {"context":[1,2,3],"event":"layout","unix_ms":1734567890123}
//          {"event":"log","message":"text","unix_ms":1734567890123}
//   TEXT:  "+<seconds since start, one decimal> s  <text>", e.g. "+12.3 s  state: active"
typedef enum CUDiagFormat {
    CU_DIAG_FORMAT_JSONL = 0,
    CU_DIAG_FORMAT_TEXT = 1,
} CUDiagFormat;

// How the previous session ended, read from its file at start.
typedef enum CUDiagPrevious {
    CU_DIAG_PREVIOUS_NONE = 0,       // no file from a previous session
    CU_DIAG_PREVIOUS_CLEAN = 1,      // a clean-exit marker was recorded
    CU_DIAG_PREVIOUS_BACKGROUND = 2, // last marker: background (the system closed it while suspended)
    CU_DIAG_PREVIOUS_UNEXPECTED = 3, // last marker: active, or no marker (crash or kill while in use)
} CUDiagPrevious;

typedef enum CUDiagLifecycle {
    CU_DIAG_LIFECYCLE_ACTIVE = 0,
    CU_DIAG_LIFECYCLE_INACTIVE = 1,
    CU_DIAG_LIFECYCLE_BACKGROUND = 2,
    CU_DIAG_LIFECYCLE_CLEAN_EXIT = 3,
} CUDiagLifecycle;

// Marker written by CUDiagMarkLifecycle and matched by the classifier: the
// JSONL "event" value, or the TEXT line body. NULL members take the format's
// default (see CUDiagDefaultLifecycleName).
typedef struct CUDiagLifecycleNames {
    const char *active;     // JSONL "scene-active",       TEXT "state: active"
    const char *inactive;   // JSONL "scene-inactive",     TEXT "state: inactive"
    const char *background; // JSONL "scene-background",   TEXT "state: background"
    const char *clean_exit; // JSONL "app-will-terminate", TEXT "end"
} CUDiagLifecycleNames;

// ---------------------------------------------------------------------------
// Redaction

// Exact text replaced wherever it occurs, e.g. the app's home folder.
typedef struct CUDiagLiteralRule {
    const char *literal;
    const char *replacement;
} CUDiagLiteralRule;

// A run of exactly `length` digits that starts with `prefix` and is not part
// of a longer number, e.g. {"7656119", 17, "<steam id>"} for 64-bit Steam IDs.
typedef struct CUDiagDigitRule {
    const char *prefix;
    size_t length;
    const char *replacement;
} CUDiagDigitRule;

// Rules apply in this order: literals (in array order), app containers,
// Simulator devices, macOS user names, digit runs, e-mail addresses.
// A NULL replacement turns that rule off.
typedef struct CUDiagRedaction {
    const CUDiagLiteralRule *literals;
    size_t literal_count;
    // A path that ends in "/Application/<UUID>" or "/AppGroup/<UUID>", from the
    // start of the path (after whitespace, a quote or "("), e.g.
    // "/private/var/mobile/Containers/Data/Application/<UUID>/Documents" → "<container>/Documents".
    const char *container_replacement;
    // "Devices/<UUID>" → "Devices/<device>" (Simulator device folders).
    const char *simulator_device_replacement;
    // "/Users/<name>" → "/Users/<user>" (Simulator paths on the Mac).
    const char *user_name_replacement;
    // "name@domain.tld" → "<email>", unless the token ends with one of
    // `file_extensions` ("Icon@2x.png" is a file name, not an address).
    const char *email_replacement;
    const char *const *file_extensions; // NULL: CUDiagDefaultFileExtensions
    size_t file_extension_count;
    const CUDiagDigitRule *digit_rules;
    size_t digit_rule_count;
} CUDiagRedaction;

// Defaults: no literals, "<container>", "<device>", "<user>", "<email>",
// the default file extensions and no digit rules.
CU_EXPORT void CUDiagRedactionInitDefaults(CUDiagRedaction *rules);
// ".png", ".jpg", ".jpeg", ".gif", ".tga", ".txt", ".cfg", ".ini", ".sav", ".so",
// ".dylib", ".plist", ".log", ".json", ".dat", ".pak", ".zip".
CU_EXPORT const char *const *CUDiagDefaultFileExtensions(size_t *count);
// Redacts `text` in place, never past `size` bytes (cuts the end instead).
// Returns the new length. `rules` NULL uses the defaults.
CU_EXPORT size_t CUDiagRedact(char *text, size_t size, const CUDiagRedaction *rules);

// ---------------------------------------------------------------------------
// Session journal

typedef struct CUDiagConfig {
    const char *directory;     // required; created (mode 0700) when missing
    const char *current_name;  // NULL: "diagnostics.jsonl" (JSONL) or "session.txt" (TEXT)
    const char *previous_name; // NULL: "diagnostics.previous.jsonl" or "previous-session.txt"
    // Exclusive flock() held for the session; NULL disables it. A second
    // process using the same directory then fails CUDiagStart instead of
    // interleaving lines.
    const char *lock_name;
    CUDiagFormat format;
    // When a line would grow the current file past this many bytes, the
    // current file becomes the previous one and a new one starts (with the
    // segment header). 0 keeps one unbounded file per session.
    size_t segment_limit;
    // Line written first in every new current file (no newline). JSONL ports
    // pass the session header object; TEXT ports usually pass NULL.
    const char *segment_header;
    // JSONL event name of CUDiagRecord lines (NULL: "log").
    const char *log_event;
    CUDiagLifecycleNames lifecycle;
    // Extra markers that count as "active" for classification, e.g. "scene-resume".
    const char *const *resume_markers;
    size_t resume_marker_count;
    // Applied to every message before it is written. NULL: the defaults.
    // Set `redaction_disabled` to write messages unchanged.
    const CUDiagRedaction *redaction;
    bool redaction_disabled;
    // Bytes read from the end of the previous file to classify it (0: 1 MiB).
    size_t classify_limit;
    // Clocks, for tests. NULL: wall clock in Unix milliseconds and CLOCK_MONOTONIC seconds.
    int64_t (*unix_milliseconds)(void);
    double (*monotonic_seconds)(void);
} CUDiagConfig;

// Starts the journal: creates the directory, takes the lock, classifies the
// current file left by the previous process, renames it to the previous file
// and opens a new current file. Strings and arrays in `config` are copied.
// Returns false (and records nothing) when the directory or lock is
// unavailable. Calling it again restarts with the new configuration.
CU_EXPORT bool CUDiagStart(const CUDiagConfig *config, CUDiagPrevious *previous);
// Closes the file and releases the lock. Later records are ignored.
CU_EXPORT void CUDiagStop(void);
CU_EXPORT bool CUDiagIsRunning(void);

// Any thread. printf-style free text, redacted, one line (newlines become spaces).
CU_EXPORT void CUDiagRecord(const char *format, ...) __attribute__((format(printf, 1, 2)));
CU_EXPORT void CUDiagRecordV(const char *format, va_list arguments) __attribute__((format(printf, 1, 0)));
// A named event with integer context. JSONL: {"context":[...],"event":...};
// TEXT: "<event> <v1> <v2> ...". `values` may be NULL when `count` is 0.
CU_EXPORT void CUDiagRecordEvent(const char *event, const int64_t *values, size_t count);
// A named event with redacted text. JSONL: {"event":...,"message":...}; TEXT: "<event>: <text>".
CU_EXPORT void CUDiagRecordEventMessage(const char *event, const char *format, ...)
    __attribute__((format(printf, 2, 3)));
// As CUDiagRecordEvent, but skipped when the same event with the same first
// `compared` values was recorded through this function less than
// `window_seconds` ago (monotonic clock). Keeps repeated warnings from
// filling the bounded journal. Returns whether the line was written.
CU_EXPORT bool CUDiagRecordEventCoalesced(const char *event, const int64_t *values, size_t count,
                                          size_t compared, double window_seconds);
// Writes the configured lifecycle marker read by the next launch.
CU_EXPORT void CUDiagMarkLifecycle(CUDiagLifecycle state);

// The previous file then the current file, each limited to its last
// `segment_limit` bytes (0: whole file; a cut file starts at a whole line),
// each followed by "\n". A non-NULL title is written as its own line before
// that file. Returns a malloc'd, NUL-terminated buffer (free() it), or NULL
// when the journal is not running or memory is short.
CU_EXPORT char *CUDiagCopySessions(size_t segment_limit, const char *previous_title,
                                   const char *current_title, size_t *length);
// Paths of the running session's files (empty when not running).
CU_EXPORT size_t CUDiagCurrentPath(char *buffer, size_t size);
CU_EXPORT size_t CUDiagPreviousPath(char *buffer, size_t size);

// Classifies a session file's text (pure; `config` supplies the format and
// markers, NULL means JSONL defaults). NONE for empty text.
CU_EXPORT CUDiagPrevious CUDiagClassify(const char *text, size_t length, const CUDiagConfig *config);
// "none", "clean", "background", "unexpected".
CU_EXPORT const char *CUDiagPreviousName(CUDiagPrevious previous);
// English: "none", "quit normally", "closed by iOS in the background" (Android:
// "closed by Android in the background"),
// "stopped while in use (crash or kill)".
CU_EXPORT const char *CUDiagPreviousDescription(CUDiagPrevious previous);
CU_EXPORT const char *CUDiagDefaultLifecycleName(CUDiagFormat format, CUDiagLifecycle state);

// Per-launch log folders named "<unix seconds>-<pid>" under `directory`:
// removes all but the newest `keep`, always keeping `current` (may be NULL).
// Returns the number of folders removed, or -1 when `directory` can't be read.
CU_EXPORT int CUDiagPruneLaunchFolders(const char *directory, size_t keep, const char *current);
// Writes "<unix seconds>-<pid>" for this process.
CU_EXPORT size_t CUDiagLaunchFolderName(char *buffer, size_t size);

CU_EXTERN_C_END

#endif
