// Private diagnostics for Apple ports: Foundation and UIKit layer.
//
// Starts the C journal (CUDiagnostics.h) with an app's configuration, writes
// the build identity into every session header, exports both sessions to a
// temporary file for sharing and discards it afterwards, and on iOS presents
// the share sheet. Compiles for iOS and macOS; the share sheet is iOS only.
// Every name, folder and string is configuration; the defaults derived from
// the app name reproduce NOLF2's original layout (Diagnostics.md, "NOLF2").
//
// Guide: apple/Ports/Diagnostics/Diagnostics.md
#ifndef CU_DIAGNOSTICS_SESSION_H
#define CU_DIAGNOSTICS_SESSION_H

#include "CUDiagnostics.h"

#ifdef __OBJC__
#import <Foundation/Foundation.h>
#if TARGET_OS_IOS
#import <UIKit/UIKit.h>
#endif

NS_ASSUME_NONNULL_BEGIN

typedef NS_ENUM(NSInteger, CUDiagnosticsFormat) {
    CUDiagnosticsFormatJSONLines = CU_DIAG_FORMAT_JSONL,
    CUDiagnosticsFormatText = CU_DIAG_FORMAT_TEXT,
};

FOUNDATION_EXTERN CU_EXPORT NSErrorDomain const CUDiagnosticsErrorDomain;
typedef NS_ERROR_ENUM(CUDiagnosticsErrorDomain, CUDiagnosticsError) {
    CUDiagnosticsErrorUnavailable = 1,  // directory or lock unavailable, or the journal is not running
    CUDiagnosticsErrorExportFailed = 2, // the export file could not be written
};

// Redaction rules, applied to every message and to the export note.
@interface CUDiagnosticsRedaction : NSObject <NSCopying>
// The defaults: the main bundle's path → "<app>", NSHomeDirectory() → "<home>",
// then "<container>", "<device>", "<user>", "<email>" and the C default file
// extensions; no digit rules.
+ (instancetype)defaultRedaction;
// No rule at all (add your own).
+ (instancetype)emptyRedaction;
// Ordered (literal, replacement) pairs, applied first.
@property(nonatomic, copy) NSArray<NSArray<NSString *> *> *literalReplacements;
- (void)addLiteral:(NSString *)literal replacement:(NSString *)replacement;
// nil turns the rule off.
@property(nonatomic, copy, nullable) NSString *containerReplacement;
@property(nonatomic, copy, nullable) NSString *simulatorDeviceReplacement;
@property(nonatomic, copy, nullable) NSString *userNameReplacement;
@property(nonatomic, copy, nullable) NSString *emailReplacement;
// Tokens ending in one of these are file names, not e-mail addresses (".png", ...). nil: C defaults.
@property(nonatomic, copy, nullable) NSArray<NSString *> *fileExtensions;
// e.g. prefix @"7656119", length 17, replacement @"<steam id>".
- (void)addDigitRunWithPrefix:(NSString *)prefix length:(NSUInteger)length replacement:(NSString *)replacement;
- (NSString *)redact:(NSString *)text;
@end

@interface CUDiagnosticsConfiguration : NSObject <NSCopying>

// Every default below is derived from `appName`; with @"NOLF2" they are NOLF2's
// original names and folders.
+ (instancetype)configurationWithAppName:(NSString *)appName;
- (instancetype)initWithAppName:(NSString *)appName NS_DESIGNATED_INITIALIZER;
- (instancetype)init NS_UNAVAILABLE;

@property(nonatomic, copy) NSString *appName;
@property(nonatomic) CUDiagnosticsFormat format; // JSON lines

// Journal folder. nil (default): iOS "Library/Application Support/<appName> Diagnostics",
// macOS "Library/Logs/<appName>". Created with mode 0700.
@property(nonatomic, copy, nullable) NSURL *directoryURL;
@property(nonatomic, readonly) NSURL *resolvedDirectoryURL;
@property(nonatomic) BOOL excludesDirectoryFromBackup;   // YES (iOS only)
@property(nonatomic, copy) NSString *currentFileName;    // "diagnostics.jsonl" (text: "session.txt")
@property(nonatomic, copy) NSString *previousFileName;   // "diagnostics.previous.jsonl" (text: "previous-session.txt")
@property(nonatomic, copy, nullable) NSString *lockFileName; // "diagnostics.lock"; nil: no lock
@property(nonatomic) NSUInteger segmentByteLimit;        // 65536; 0: one unbounded file per session
@property(nonatomic) NSUInteger exportSegmentByteLimit;  // 65536 per file; 0: whole files

// Build identity. A JSON object read from this bundle resource is included as
// "identity" in the session header; nil or missing gives {}. Default
// "<appName>Build.json".
@property(nonatomic, copy, nullable) NSString *buildIdentityResourceName;
// Info.plist key of the source revision, written as "source_revision" when
// present. Default "CUSourceRevision"; ports may name their legacy key.
@property(nonatomic, copy, nullable) NSString *sourceRevisionInfoKey;
// Extra fields merged into the header "build" object (JSON types only).
@property(nonatomic, copy, nullable) NSDictionary<NSString *, id> *_Nonnull (^additionalBuildFields)(void);
// Bundle whose Info.plist names the version (default: the app bundle, also
// when the executable runs nested in a macOS bundle).
@property(nonatomic, strong, nullable) NSBundle *bundle;

// Lifecycle markers written by -markLifecycle: and read by the next launch.
// Defaults (JSON lines): "scene-active", "scene-inactive", "scene-background",
// "app-will-terminate"; text: "state: active", ..., "end".
@property(nonatomic, copy, nullable) NSString *activeMarker;
@property(nonatomic, copy, nullable) NSString *inactiveMarker;
@property(nonatomic, copy, nullable) NSString *backgroundMarker;
@property(nonatomic, copy, nullable) NSString *cleanExitMarker;
// More markers that mean "in use", e.g. @[@"scene-resume"].
@property(nonatomic, copy) NSArray<NSString *> *resumeMarkers;
// Record lifecycle markers from UIApplication notifications (and a normal exit
// through atexit), memory warnings, thermal state and Low Power Mode. NO by
// default: NOLF2 records its own scene events.
@property(nonatomic) BOOL observesApplicationLifecycle;

@property(nonatomic, copy) CUDiagnosticsRedaction *redaction; // +defaultRedaction
@property(nonatomic) BOOL redactsMessages;                    // YES
@property(nonatomic) BOOL redactsNote;                        // YES

// Export.
@property(nonatomic, copy) NSString *reportTitle;          // "<appName> Diagnostics"
@property(nonatomic, copy) NSString *exportDirectoryName;  // "<appName> Diagnostic Export", in NSTemporaryDirectory()
@property(nonatomic, copy) NSString *exportFileName;       // "<appName> Diagnostics.jsonl" (text: ".txt")
@property(nonatomic) NSUInteger noteCharacterLimit;        // 1000 composed characters
@property(nonatomic, copy) NSString *noteReportKey;        // "player_description"
@property(nonatomic, copy, nullable) NSString *previousSessionReportKey; // "previous_session"; nil omits it

// Localized strings: keys "CUDiagnostics.*" in this table of this bundle,
// English defaults otherwise (Diagnostics.md lists the keys).
@property(nonatomic, copy, nullable) NSString *stringsTable;        // nil: "Localizable"
@property(nonatomic, strong, nullable) NSBundle *stringsBundle;     // nil: main bundle
- (NSString *)localizedString:(NSString *)key defaultValue:(NSString *)value;
@end

@interface CUDiagnosticsSession : NSObject

// Starts (or restarts) the process journal. Call early, before engine code
// records events: earlier records are dropped.
+ (nullable instancetype)startWithConfiguration:(CUDiagnosticsConfiguration *)configuration
                                          error:(NSError *_Nullable *_Nullable)error;
@property(class, nonatomic, readonly, nullable) CUDiagnosticsSession *currentSession;

@property(nonatomic, readonly, copy) CUDiagnosticsConfiguration *configuration;
@property(nonatomic, readonly) CUDiagPrevious previousSession;
@property(nonatomic, readonly, copy) NSString *sessionIdentifier; // UUID of this process's header
@property(nonatomic, readonly, copy) NSDictionary<NSString *, id> *buildInfo;

// "Version 0.4.7 · Build 34" (localizable "CUDiagnostics.BuildVersion", format "Version %@ · Build %@").
+ (NSString *)buildVersionStringWithConfiguration:(nullable CUDiagnosticsConfiguration *)configuration;
// The "build" header object: identity, version, bundle_build, image_uuid,
// platform, os, model and source_revision when present.
+ (NSDictionary<NSString *, id> *)buildInfoWithConfiguration:(CUDiagnosticsConfiguration *)configuration;
// Localized CUDiagPreviousDescription text.
- (NSString *)previousSessionDescription;

- (void)log:(NSString *)message;
- (void)recordEvent:(NSString *)event values:(nullable NSArray<NSNumber *> *)values;
- (void)markLifecycle:(CUDiagLifecycle)state;

// Writes the report (header, previous session, current session) to
// <tmp>/<exportDirectoryName>/<exportFileName> and returns its URL. JSON
// lines: the header is {"build":…,"<noteReportKey>":note,"previous_session":…,
// "report":title,"schema":1}. Text: title, build and note lines, then the
// sessions under "===== Previous session =====" / "===== Current session =====".
- (nullable NSURL *)exportReportWithNote:(nullable NSString *)note error:(NSError *_Nullable *_Nullable)error;
// Removes an exported report (and its folder when empty).
+ (void)discardExport:(NSURL *)report;
// Removes reports left behind when the app closed with a share sheet open.
- (void)discardStaleExports;
- (void)stop;

#if TARGET_OS_IOS
// Exports, presents the share sheet from the topmost controller above
// `presenter` (anchored to `sourceView` or `barButtonItem` on iPad), and
// discards the file when the sheet closes. On export failure it shows an alert
// ("CUDiagnostics.ExportFailedTitle"/"…Message"/"…OK") and calls completion(NO).
- (void)presentShareSheetFromViewController:(UIViewController *)presenter
                                 sourceView:(nullable UIView *)sourceView
                              barButtonItem:(nullable UIBarButtonItem *)barButtonItem
                                       note:(nullable NSString *)note
                                 completion:(void (^_Nullable)(BOOL completed))completion;
// Shares any prepared file the same way; `discard` removes it afterwards.
+ (void)presentShareSheetForFileURL:(NSURL *)file
                 fromViewController:(UIViewController *)presenter
                         sourceView:(nullable UIView *)sourceView
                      barButtonItem:(nullable UIBarButtonItem *)barButtonItem
                   discardAfterward:(BOOL)discard
                         completion:(void (^_Nullable)(BOOL completed))completion;
#endif
@end

NS_ASSUME_NONNULL_END

#endif // __OBJC__
#endif
