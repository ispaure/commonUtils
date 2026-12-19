// Host tests for the Foundation layer (src/CUDiagnosticsSession.m), built for macOS.
// Run: apple/Ports/Diagnostics/tests/run_tests.sh
#import "CUDiagnosticsSession.h"

#include <stdio.h>

static int failures;
#define CHECK(condition)                                                                 \
    do {                                                                                 \
        if (!(condition)) {                                                              \
            fprintf(stderr, "%s:%d: CHECK failed: %s\n", __FILE__, __LINE__, #condition); \
            ++failures;                                                                  \
        }                                                                                \
    } while (0)

static NSArray<NSDictionary *> *JSONLines(NSString *text) {
    NSMutableArray *rows = [NSMutableArray array];
    for (NSString *line in [text componentsSeparatedByString:@"\n"]) {
        if (!line.length) continue;
        id row = [NSJSONSerialization JSONObjectWithData:[line dataUsingEncoding:NSUTF8StringEncoding] options:0 error:nil];
        if (![row isKindOfClass:NSDictionary.class]) return nil;
        [rows addObject:row];
    }
    return rows;
}

// A bundle with NOLF2's Info.plist values and build identity resource.
static NSBundle *MakeBundle(NSURL *root) {
    NSURL *bundle = [root URLByAppendingPathComponent:@"NOLF2.bundle" isDirectory:YES];
    NSURL *resources = [bundle URLByAppendingPathComponent:@"Contents/Resources" isDirectory:YES];
    [NSFileManager.defaultManager createDirectoryAtURL:resources withIntermediateDirectories:YES attributes:nil error:nil];
    NSDictionary *info = @{@"CFBundleIdentifier" : @"test.nolf2", @"CFBundleShortVersionString" : @"0.4.7",
                           @"CFBundleVersion" : @"34", @"CFBundlePackageType" : @"BNDL",
                           @"P2SourceRevision" : @"abc1234-dirty"};
    [info writeToURL:[bundle URLByAppendingPathComponent:@"Contents/Info.plist"] error:nil];
    [@"{\"schema\":1,\"source_commit\":\"deadbeef\"}" writeToURL:[resources URLByAppendingPathComponent:@"NOLF2Build.json"]
                                                     atomically:YES encoding:NSUTF8StringEncoding error:nil];
    return [NSBundle bundleWithURL:bundle];
}

static void TestDefaults(void) {
    CUDiagnosticsConfiguration *c = [CUDiagnosticsConfiguration configurationWithAppName:@"NOLF2"];
    CHECK([c.currentFileName isEqual:@"diagnostics.jsonl"]);
    CHECK([c.previousFileName isEqual:@"diagnostics.previous.jsonl"]);
    CHECK([c.lockFileName isEqual:@"diagnostics.lock"]);
    CHECK(c.segmentByteLimit == 65536 && c.exportSegmentByteLimit == 65536);
    CHECK([c.buildIdentityResourceName isEqual:@"NOLF2Build.json"]);
    CHECK([c.reportTitle isEqual:@"NOLF2 Diagnostics"]);
    CHECK([c.exportDirectoryName isEqual:@"NOLF2 Diagnostic Export"]);
    CHECK([c.exportFileName isEqual:@"NOLF2 Diagnostics.jsonl"]);
    CHECK([c.noteReportKey isEqual:@"player_description"] && c.noteCharacterLimit == 1000);
    CHECK([c.resolvedDirectoryURL.path hasSuffix:@"Library/Logs/NOLF2"]); // macOS default
    c.format = CUDiagnosticsFormatText;
    CHECK([c.currentFileName isEqual:@"session.txt"] && [c.exportFileName isEqual:@"NOLF2 Diagnostics.txt"]);
    CUDiagnosticsConfiguration *copy = [c copy];
    CHECK(copy.format == CUDiagnosticsFormatText && [copy.previousFileName isEqual:@"previous-session.txt"]);

    CUDiagnosticsRedaction *r = [CUDiagnosticsRedaction defaultRedaction];
    NSString *home = NSHomeDirectory();
    CHECK([[r redact:[home stringByAppendingString:@"/Documents/a.sav"]] isEqual:@"<home>/Documents/a.sav"]);
    [r addDigitRunWithPrefix:@"7656119" length:17 replacement:@"<steam id>"];
    CHECK([[r redact:@"id 76561197960287930, me@example.com"] isEqual:@"id <steam id>, <email>"]);
    CHECK([[[CUDiagnosticsRedaction emptyRedaction] redact:@"me@example.com"] isEqual:@"me@example.com"]);
}

static void TestJSONLinesSession(NSURL *root) {
    NSURL *directory = [root URLByAppendingPathComponent:@"NOLF2 Diagnostics" isDirectory:YES];
    [NSFileManager.defaultManager createDirectoryAtURL:directory withIntermediateDirectories:YES attributes:nil error:nil];
    // The journal NOLF2 wrote before it adopted the module (same names and format).
    NSString *legacy = @"{\"build\":{\"identity\":{},\"version\":\"0.4.6\"},\"event\":\"process-start\",\"schema\":1,"
                       @"\"session\":\"LEGACY\",\"unix_ms\":1}\n"
                       @"{\"context\":[0,0,0],\"event\":\"scene-background\",\"unix_ms\":2}\n";
    [legacy writeToURL:[directory URLByAppendingPathComponent:@"diagnostics.jsonl"] atomically:YES
              encoding:NSUTF8StringEncoding error:nil];

    CUDiagnosticsConfiguration *c = [CUDiagnosticsConfiguration configurationWithAppName:@"NOLF2"];
    c.directoryURL = directory;
    c.bundle = MakeBundle(root);
    c.sourceRevisionInfoKey = @"P2SourceRevision";
    c.additionalBuildFields = ^NSDictionary * { return @{@"renderer" : @"metal", @"bad" : NSDate.date}; };
    NSError *error = nil;
    CUDiagnosticsSession *session = [CUDiagnosticsSession startWithConfiguration:c error:&error];
    CHECK(session && !error && CUDiagnosticsSession.currentSession == session);
    CHECK(session.previousSession == CU_DIAG_PREVIOUS_BACKGROUND);
    CHECK([session.previousSessionDescription isEqual:@"closed by iOS in the background"]);
    CHECK([[CUDiagnosticsSession buildVersionStringWithConfiguration:c] isEqual:@"Version 0.4.7 · Build 34"]);

    NSDictionary *build = session.buildInfo;
    CHECK([build[@"identity"][@"source_commit"] isEqual:@"deadbeef"]);
    CHECK([build[@"version"] isEqual:@"0.4.7"] && [build[@"bundle_build"] isEqual:@"34"]);
    CHECK([build[@"platform"] isEqual:@"macos"] && [build[@"source_revision"] isEqual:@"abc1234-dirty"]);
    CHECK([build[@"renderer"] isEqual:@"metal"] && !build[@"bad"]);
    CHECK([build[@"image_uuid"] length] == 36 && [build[@"model"] length] && [build[@"os"] length]);

    NSString *current = [NSString stringWithContentsOfURL:[directory URLByAppendingPathComponent:@"diagnostics.jsonl"]
                                                 encoding:NSUTF8StringEncoding error:nil];
    NSArray *rows = JSONLines(current);
    CHECK(rows.count == 1);
    NSDictionary *header = rows.firstObject;
    NSSet *keys = [NSSet setWithArray:(@[@"build", @"event", @"schema", @"session", @"unix_ms"])];
    CHECK([[NSSet setWithArray:header.allKeys] isEqual:keys]);
    CHECK([header[@"event"] isEqual:@"process-start"] && [header[@"schema"] isEqual:@1]);
    CHECK([header[@"session"] isEqual:session.sessionIdentifier]);
    // Keys are sorted, as NOLF2's NSJSONWritingSortedKeys header was.
    CHECK([current hasPrefix:@"{\"build\":{\"bundle_build\":\"34\",\"identity\":{\"schema\":1,\"source_commit\":\"deadbeef\"}"]);

    [session recordEvent:@"layout" values:@[@1, @2, @3]];
    [session log:[NSHomeDirectory() stringByAppendingString:@"/secret path"]];
    [session markLifecycle:CU_DIAG_LIFECYCLE_ACTIVE];

    NSString *note = [[@"" stringByPaddingToLength:999 withString:@"x" startingAtIndex:0] stringByAppendingString:@"👍🏽tail"];
    NSURL *report = [session exportReportWithNote:note error:&error];
    CHECK(report && !error);
    CHECK([report.lastPathComponent isEqual:@"NOLF2 Diagnostics.jsonl"]);
    CHECK([report.URLByDeletingLastPathComponent.lastPathComponent isEqual:@"NOLF2 Diagnostic Export"]);
    NSString *text = [NSString stringWithContentsOfURL:report encoding:NSUTF8StringEncoding error:nil];
    NSArray<NSDictionary *> *lines = JSONLines(text);
    CHECK(lines.count == 7); // report header, legacy header + event, new header + 3 records
    NSDictionary *first = lines.firstObject;
    CHECK([first[@"report"] isEqual:@"NOLF2 Diagnostics"] && [first[@"schema"] isEqual:@1]);
    CHECK([first[@"previous_session"] isEqual:@"background"]);
    CHECK([first[@"player_description"] length] == 999); // cut before the composed character at 999
    CHECK([lines[1][@"session"] isEqual:@"LEGACY"]);      // the first export after the upgrade keeps it
    CHECK([lines[3][@"session"] isEqual:session.sessionIdentifier]);
    CHECK([lines[4][@"event"] isEqual:@"layout"] && [lines[4][@"context"] isEqual:(@[@1, @2, @3])]);
    CHECK(lines.count == 7 && [lines[5][@"message"] isEqual:@"<home>/secret path"]);
    CHECK(lines.count == 7 && [lines[6][@"event"] isEqual:@"scene-active"]);
    CHECK(![text containsString:NSHomeDirectory()]);
    CHECK([text rangeOfString:@"\n\n"].location != NSNotFound); // NOLF2's blank line between the two files

    [CUDiagnosticsSession discardExport:report];
    CHECK(![NSFileManager.defaultManager fileExistsAtPath:report.path]);
    CHECK(![NSFileManager.defaultManager fileExistsAtPath:report.URLByDeletingLastPathComponent.path]);

    // A second process (or a second start without stop) can't share the folder while locked.
    [session stop];
    CHECK(!CUDiagnosticsSession.currentSession && !CUDiagIsRunning());
    CUDiagnosticsSession *again = [CUDiagnosticsSession startWithConfiguration:c error:&error];
    CHECK(again.previousSession == CU_DIAG_PREVIOUS_UNEXPECTED); // last marker: scene-active
    [again stop];
}

static void TestTextSession(NSURL *root) {
    NSURL *directory = [root URLByAppendingPathComponent:@"Diagnostics" isDirectory:YES];
    CUDiagnosticsConfiguration *c = [CUDiagnosticsConfiguration configurationWithAppName:@"Portal 2"];
    c.format = CUDiagnosticsFormatText;
    c.directoryURL = directory;
    c.lockFileName = nil;
    c.segmentByteLimit = 0;
    c.exportSegmentByteLimit = 384 * 1024;
    c.exportDirectoryName = @"Portal 2 Export";
    NSError *error = nil;
    CUDiagnosticsSession *session = [CUDiagnosticsSession startWithConfiguration:c error:&error];
    CHECK(session && session.previousSession == CU_DIAG_PREVIOUS_NONE);
    [session log:@"first map loaded"];
    [session markLifecycle:CU_DIAG_LIFECYCLE_CLEAN_EXIT];
    [session stop];
    session = [CUDiagnosticsSession startWithConfiguration:c error:&error];
    CHECK(session.previousSession == CU_DIAG_PREVIOUS_CLEAN);
    NSURL *report = [session exportReportWithNote:@"steps" error:&error];
    NSString *text = [NSString stringWithContentsOfURL:report encoding:NSUTF8StringEncoding error:nil];
    CHECK([text hasPrefix:@"Portal 2 Diagnostics, "]);
    CHECK([text containsString:@"Previous session: quit normally\nNote: steps\n"]);
    CHECK([text containsString:@"===== Previous session =====\nPortal 2 unknown"] ||
          [text containsString:@"===== Previous session =====\nPortal 2 "]);
    CHECK([text containsString:@"s  first map loaded\n"] && [text containsString:@"===== Current session ====="]);
    CHECK([report.lastPathComponent isEqual:@"Portal 2 Diagnostics.txt"]);
    [session discardStaleExports];
    CHECK(![NSFileManager.defaultManager fileExistsAtPath:report.path]);
    [session stop];
}

int main(int argc, char **argv) {
    @autoreleasepool {
        if (argc != 2) {
            fprintf(stderr, "usage: %s <empty scratch directory>\n", argv[0]);
            return 2;
        }
        NSURL *root = [NSURL fileURLWithPath:@(argv[1]) isDirectory:YES];
        TestDefaults();
        TestJSONLinesSession(root);
        TestTextSession(root);
    }
    if (failures) {
        fprintf(stderr, "%d diagnostics session check(s) failed\n", failures);
        return 1;
    }
    printf("diagnostics session: all checks passed\n");
    return 0;
}
