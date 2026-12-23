// Compile check of the adoption shim shown in Diagnostics.md (the migration
// map): an app that already has its own diagnostics API keeps that API and
// forwards it to the module. The AppDiagnostic enum below stands in for the
// app's own header so the check builds on its own. run_tests.sh compiles it for iOS, the Simulator and macOS.
#import <Foundation/Foundation.h>
#import "CUDiagnosticsSession.h"
#include <mutex>

enum class AppDiagnostic {
    GameStart, GameExit, AppWillTerminate, EngineInit, EngineError,
    MissingAssets, StorageError, InvalidOptions, RendererError,
    ProfileReadError, ProfileWriteError, SaveWriteError, SaveReadError,
    MissingSound, MissingMusic, InputDevices, Layout,
    AudioOutput, AudioError, AudioRoute, AudioInterruption, AudioServices,
    SceneActive, SceneInactive, SceneBackground, SceneDisconnect, SceneResume, DialogueDataUnavailable
};
extern "C" __attribute__((visibility("default")))
void AppRecordDiagnostic(AppDiagnostic event, int value, int detail, int extra);
NSString *AppBuildVersion(void);
NSURL *AppExportDiagnostics(NSString *description, NSError **error);
void AppDiscardDiagnosticsExport(NSURL *report);

// ---- shim (the app's diagnostics source after adoption) ----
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
// ---- end of shim ----

#ifdef CU_DIAGNOSTICS_SHIM_MAIN
// Host run (macOS): record, export, check the derived names.
int main(int argc, char **argv) {
    @autoreleasepool {
        // Run with CFFIXED_USER_HOME=<scratch> so Library/Logs/SampleMac is the
        // scratch folder's; never touch a real journal.
        if (argc != 2) return 2;
        NSString *directory = Configuration().resolvedDirectoryURL.path;
        NSString *scratch = [NSURL fileURLWithPath:@(argv[1])].URLByResolvingSymlinksInPath.path;
        if (![directory hasPrefix:scratch] && ![directory hasPrefix:@(argv[1])]) {
            fprintf(stderr, "shim: refusing to run outside %s (journal folder %s)\n", argv[1], directory.UTF8String);
            return 2;
        }
        AppRecordDiagnostic(AppDiagnostic::SceneActive, 0, 0, 0);
        AppRecordDiagnostic(AppDiagnostic::MissingMusic, 3, 4, 5);
        AppRecordDiagnostic(AppDiagnostic::MissingMusic, 3, 4, 6); // coalesced
        NSURL *report = AppExportDiagnostics(@"steps", nullptr);
        NSString *text = [NSString stringWithContentsOfURL:report encoding:NSUTF8StringEncoding error:nil];
        bool ok = report && [report.lastPathComponent isEqual:@"Sample Diagnostics.jsonl"] &&
                  [text containsString:@"\"player_description\":\"steps\""] &&
                  [text containsString:@"\"report\":\"Sample Diagnostics\""] &&
                  ![text containsString:@"previous_session"] &&
                  [text containsString:@"{\"context\":[0,0,0],\"event\":\"scene-active\""] &&
                  [text containsString:@"[3,4,5]"] && ![text containsString:@"[3,4,6]"] &&
                  [CUDiagnosticsSession.currentSession.configuration.resolvedDirectoryURL.path
                      hasSuffix:@"Library/Logs/SampleMac"];
        AppDiscardDiagnosticsExport(report);
        printf("shim: %s\n", ok ? "all checks passed" : "FAILED");
        return ok ? 0 : 1;
    }
}
#endif
