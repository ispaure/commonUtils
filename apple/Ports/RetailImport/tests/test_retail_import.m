// Host test for CURetailImport: test_retail_import FIXTURE SCRATCH
// FIXTURE comes from make_fixture.py; SCRATCH is an empty folder it may fill.
#import "CURetailImport.h"
#import <CommonCrypto/CommonDigest.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>

static int failures = 0;
#define CHECK(condition)                                                                                       \
    do {                                                                                                       \
        if (!(condition)) {                                                                                    \
            fprintf(stderr, "%s:%d: CHECK(%s) failed\n", __FILE__, __LINE__, #condition);                      \
            failures++;                                                                                        \
        }                                                                                                      \
    } while (0)

static NSFileManager *files;
static NSURL *scratch, *fixture;
static NSData *manifestBytes;

static NSString *(^const GroupedDestination)(NSString *) = ^NSString *(NSString *source) {
    if ([source hasPrefix:@"Game/"]) return [@"Game/" stringByAppendingString:[source substringFromIndex:5].lowercaseString];
    if ([source isEqual:@"autoexec.cfg"] || [source isEqual:@"Profiles/default.prf"])
        return [@"Defaults" stringByAppendingPathComponent:source.lastPathComponent];
    return source;
};

static NSString *Hex(NSData *data) {
    unsigned char digest[CC_SHA256_DIGEST_LENGTH];
    CC_SHA256(data.bytes, (CC_LONG)data.length, digest);
    NSMutableString *text = [NSMutableString string];
    for (int i = 0; i < CC_SHA256_DIGEST_LENGTH; ++i) [text appendFormat:@"%02x", digest[i]];
    return text;
}

static NSURL *Copy(NSString *name) {
    NSURL *copy = [scratch URLByAppendingPathComponent:name];
    [files removeItemAtURL:copy error:nil];
    NSError *error = nil;
    if (![files copyItemAtURL:fixture toURL:copy error:&error]) {
        fprintf(stderr, "copy failed: %s\n", error.description.UTF8String);
        exit(2);
    }
    return copy;
}

static void Write(NSURL *root, NSString *path, NSString *text) {
    NSURL *url = [root URLByAppendingPathComponent:path];
    [files createDirectoryAtURL:url.URLByDeletingLastPathComponent withIntermediateDirectories:YES attributes:nil error:nil];
    [[text dataUsingEncoding:NSUTF8StringEncoding] writeToURL:url atomically:NO];
}

static CURetailImportOptions *GroupedOptions(void) {
    CURetailImportOptions *options = [CURetailImportOptions new];
    options.destinationForSource = GroupedDestination;
    return options;
}

static CURetailImportManifest *GroupedManifest(void) {
    NSError *error = nil;
    CURetailImportManifest *manifest = [CURetailImportManifest manifestWithData:manifestBytes groupRoot:@"Game" error:&error];
    CHECK(manifest && !error);
    return manifest;
}

static CURetailStore *Store(NSString *name) {
    NSURL *url = [scratch URLByAppendingPathComponent:name isDirectory:YES];
    [files removeItemAtURL:url error:nil];
    return [[CURetailStore alloc] initWithURL:url];
}

static NSInteger Import(CURetailStore *store, NSURL *source, CURetailImportManifest *manifest,
                        CURetailImportOptions *options, NSProgress *progress, NSError **out) {
    NSError *error = nil;
    BOOL ok = [store importFromFolder:source manifest:manifest options:options progress:progress error:&error];
    if (out) *out = error;
    CHECK(ok == (error == nil));
    CHECK(![files fileExistsAtPath:store.pendingURL.path]); // Pending never outlives an import
    return ok ? 0 : (error.domain == CURetailImportErrorDomain ? error.code : -1);
}

static void TestGroupedImport(void) {
    CURetailStore *store = Store(@"grouped");
    CURetailImportManifest *manifest = GroupedManifest();
    CHECK(manifest.files.count == 4 && manifest.groups.count == 2);
    CHECK([manifest.groups[0].folder isEqual:@"Game/Sounds"] && manifest.groups[0].count == 2);
    CHECK(manifest.totalFileCount == 9 && manifest.knownByteCount == -1);
    CHECK(![store hasVerifiedImportForManifest:manifest options:nil checkSizes:NO]);

    NSProgress *progress = [NSProgress discreteProgressWithTotalUnitCount:1];
    CHECK(Import(store, fixture, manifest, GroupedOptions(), progress, NULL) == 0);
    CHECK(progress.totalUnitCount == 9 && progress.completedUnitCount == 9);
    NSURL *payload = store.payloadURL;
    CHECK([payload.path hasSuffix:@"grouped/Active/Retail"]);
    for (NSString *path in @[ @"Defaults/autoexec.cfg", @"Defaults/default.prf", @"Game/sound.rez", @"Game/paths/menu.txt",
                              @"Game/worlds/a.dtx", @"Game/worlds/sub/b.dat", @"Game/worlds/sub/c.dat",
                              @"Game/sounds/one.wav", @"Game/sounds/deep/er/two.wav" ])
        CHECK([files fileExistsAtPath:[payload URLByAppendingPathComponent:path].path]);
    NSArray *staged = [files subpathsAtPath:payload.path];
    NSUInteger regular = 0;
    for (NSString *path in staged) {
        BOOL directory = NO;
        [files fileExistsAtPath:[payload URLByAppendingPathComponent:path].path isDirectory:&directory];
        if (!directory) regular++;
        CHECK(![path.lastPathComponent isEqual:@"readme.txt"]);
        // Every name on disk has the one spelling the engine looks up.
        if ([path hasPrefix:@"Game/"]) CHECK([[path substringFromIndex:5] isEqual:[path substringFromIndex:5].lowercaseString]);
        else {
            NSArray *top = @[ @"Game", @"Defaults", @"Defaults/autoexec.cfg", @"Defaults/default.prf" ];
            CHECK([top containsObject:path]);
        }
    }
    CHECK(regular == 9);
    NSData *receipt = [NSData dataWithContentsOfURL:[store.activeURL URLByAppendingPathComponent:@"contract.json"]];
    CHECK([receipt isEqualToData:manifestBytes]);
    CHECK([store hasVerifiedImportForManifest:manifest options:nil checkSizes:YES]);
    NSNumber *excluded = nil;
    [store.URL getResourceValue:&excluded forKey:NSURLIsExcludedFromBackupKey error:nil];
    CHECK(excluded.boolValue);

    // A second, failing import keeps the verified copy.
    NSURL *changed = Copy(@"changed");
    Write(changed, @"Game/Paths/Menu.TXT", @"changed\n");
    NSError *error = nil;
    CHECK(Import(store, changed, manifest, GroupedOptions(), nil, &error) == CURetailImportErrorMismatch);
    CHECK([error.userInfo[CURetailImportFileKey] isEqual:@"Game/Paths/Menu.TXT"]);
    CHECK([error.localizedDescription isEqual:@"This file does not match the supported game files: Game/Paths/Menu.TXT"]);
    CHECK([store hasVerifiedImportForManifest:manifest options:nil checkSizes:NO]);
    CHECK([[NSString stringWithContentsOfURL:[payload URLByAppendingPathComponent:@"Game/paths/menu.txt"]
                                    encoding:NSUTF8StringEncoding error:nil] isEqual:@"menu\n"]);

    // A successful re-import swaps the trees.
    NSURL *marker = [store.activeURL URLByAppendingPathComponent:@"marker"];
    [[NSData data] writeToURL:marker atomically:NO];
    CHECK(Import(store, fixture, manifest, GroupedOptions(), nil, NULL) == 0);
    CHECK(![files fileExistsAtPath:marker.path]);
    CHECK([store hasVerifiedImportForManifest:manifest options:nil checkSizes:NO]);

    // A port's own wording through the message hook.
    CURetailImportOptions *worded = GroupedOptions();
    worded.messageForError = ^NSString *(CURetailImportError code, NSString *file, int posix) {
        (void)posix;
        return code == CURetailImportErrorMismatch ? [@"This file does not match Sample v1.3: " stringByAppendingString:file]
                                                   : @"other";
    };
    CHECK(Import(store, changed, manifest, worded, nil, &error) == CURetailImportErrorMismatch);
    CHECK([error.localizedDescription isEqual:@"This file does not match Sample v1.3: Game/Paths/Menu.TXT"]);
}

static void TestGroups(void) {
    CURetailStore *store = Store(@"groups");
    CURetailImportManifest *manifest = GroupedManifest();
    NSError *error = nil;
    NSURL *extra = Copy(@"extra");
    Write(extra, @"Game/Worlds/sub/new.DTX", @"x");
    CHECK(Import(store, extra, manifest, GroupedOptions(), nil, &error) == CURetailImportErrorIncompleteGroup);
    CHECK([error.userInfo[CURetailImportFileKey] isEqual:@"Game/Worlds"]);

    NSURL *different = Copy(@"different");
    Write(different, @"Game/Sounds/deep/er/two.wav", @"3");
    CHECK(Import(store, different, manifest, GroupedOptions(), nil, &error) == CURetailImportErrorIncompatibleGroup);

    NSURL *moved = Copy(@"moved"); // same bytes, different relative name: the digest covers names
    [files moveItemAtURL:[moved URLByAppendingPathComponent:@"Game/Sounds/deep/er/two.wav"]
                   toURL:[moved URLByAppendingPathComponent:@"Game/Sounds/deep/two.wav"] error:nil];
    CHECK(Import(store, moved, manifest, GroupedOptions(), nil, &error) == CURetailImportErrorIncompatibleGroup);

    NSURL *missing = Copy(@"missing");
    [files removeItemAtURL:[missing URLByAppendingPathComponent:@"Game/Sounds"] error:nil];
    CHECK(Import(store, missing, manifest, GroupedOptions(), nil, &error) == CURetailImportErrorMissingFolder);
    CHECK(![files fileExistsAtPath:store.activeURL.path]);
}

static void TestLinks(void) {
    CURetailStore *store = Store(@"links");
    CURetailImportManifest *manifest = GroupedManifest();
    NSError *error = nil;

    NSURL *linkedFile = Copy(@"linked-file");
    NSURL *target = [linkedFile URLByAppendingPathComponent:@"Game/Sound.REZ"];
    NSURL *outside = [scratch URLByAppendingPathComponent:@"outside.rez"];
    [files removeItemAtURL:outside error:nil];
    [files moveItemAtURL:target toURL:outside error:nil]; // identical bytes, reached through a link
    CHECK(symlink(outside.fileSystemRepresentation, target.fileSystemRepresentation) == 0);
    CHECK(Import(store, linkedFile, manifest, GroupedOptions(), nil, &error) == CURetailImportErrorMissingFile);
    CHECK([error.userInfo[CURetailImportFileKey] isEqual:@"Game/Sound.REZ"]);

    NSURL *linkedFolder = Copy(@"linked-folder");
    NSURL *paths = [linkedFolder URLByAppendingPathComponent:@"Game/Paths"];
    NSURL *elsewhere = [scratch URLByAppendingPathComponent:@"elsewhere-paths"];
    [files removeItemAtURL:elsewhere error:nil];
    [files moveItemAtURL:paths toURL:elsewhere error:nil];
    CHECK(symlink(elsewhere.fileSystemRepresentation, paths.fileSystemRepresentation) == 0);
    CHECK(Import(store, linkedFolder, manifest, GroupedOptions(), nil, &error) == CURetailImportErrorMissingFile);

    NSURL *linkedMember = Copy(@"linked-member");
    NSURL *member = [linkedMember URLByAppendingPathComponent:@"Game/Worlds/sub/c.DAT"];
    [files removeItemAtURL:member error:nil];
    CHECK(symlink([fixture URLByAppendingPathComponent:@"Game/Worlds/sub/c.DAT"].fileSystemRepresentation,
                  member.fileSystemRepresentation) == 0);
    CHECK(Import(store, linkedMember, manifest, GroupedOptions(), nil, &error) == CURetailImportErrorDuplicateFile);

    NSURL *linkedGroup = Copy(@"linked-group");
    NSURL *sounds = [linkedGroup URLByAppendingPathComponent:@"Game/Sounds"];
    [files removeItemAtURL:sounds error:nil];
    CHECK(symlink([fixture URLByAppendingPathComponent:@"Game/Sounds"].fileSystemRepresentation, sounds.fileSystemRepresentation) == 0);
    CHECK(Import(store, linkedGroup, manifest, GroupedOptions(), nil, &error) == CURetailImportErrorMissingFolder);

    NSURL *fifo = Copy(@"fifo");
    NSURL *menu = [fifo URLByAppendingPathComponent:@"Game/Paths/Menu.TXT"];
    [files removeItemAtURL:menu error:nil];
    CHECK(mkfifo(menu.fileSystemRepresentation, 0600) == 0); // must not hang
    CHECK(Import(store, fifo, manifest, GroupedOptions(), nil, &error) == CURetailImportErrorMissingFile);

    CHECK(Import(store, [scratch URLByAppendingPathComponent:@"no-such-folder"], manifest, GroupedOptions(), nil, &error) ==
          CURetailImportErrorSourceUnavailable);
}

static void TestCancellationAndLocking(void) {
    CURetailStore *store = Store(@"locking");
    CURetailImportManifest *manifest = GroupedManifest();
    CHECK(Import(store, fixture, manifest, GroupedOptions(), nil, NULL) == 0);
    NSProgress *cancelled = [NSProgress discreteProgressWithTotalUnitCount:1];
    [cancelled cancel];
    NSError *error = nil;
    CHECK(Import(store, fixture, manifest, GroupedOptions(), cancelled, &error) == CURetailImportErrorCancelled);
    CHECK([error.localizedDescription isEqual:@"Import cancelled."]);

    // Cancel mid-copy from the progress description hook (called before each file).
    NSProgress *midway = [NSProgress discreteProgressWithTotalUnitCount:1];
    CURetailImportOptions *options = GroupedOptions();
    __block int seen = 0;
    options.progressDescription = ^NSString *(NSString *name) {
        if (++seen == 3) [midway cancel];
        return name;
    };
    CHECK(Import(store, fixture, manifest, options, midway, NULL) == CURetailImportErrorCancelled);
    CHECK(seen == 3);
    CHECK([store hasVerifiedImportForManifest:manifest options:nil checkSizes:NO]);

    int lock = open(store.URL.fileSystemRepresentation, O_RDONLY | O_DIRECTORY);
    CHECK(lock >= 0 && flock(lock, LOCK_EX | LOCK_NB) == 0);
    CHECK(Import(store, fixture, manifest, GroupedOptions(), nil, &error) == CURetailImportErrorBusy);
    [files createDirectoryAtURL:store.pendingURL withIntermediateDirectories:NO attributes:nil error:nil];
    [store discardInterruptedImport];
    CHECK([files fileExistsAtPath:store.pendingURL.path]); // held by "another import"
    close(lock);
    [store discardInterruptedImport];
    CHECK(![files fileExistsAtPath:store.pendingURL.path]);
    CHECK([store hasVerifiedImportForManifest:manifest options:nil checkSizes:NO]);
}

// A flat layout: a flat list with sizes, case-insensitive names, hash while
// copying, a profile string as the receipt, files directly in active/.
static void TestFlatFolder(void) {
    NSURL *source = [scratch URLByAppendingPathComponent:@"flat-source" isDirectory:YES];
    [files removeItemAtURL:source error:nil];
    Write(source, @"DATA.BFS", @"0123456789");
    Write(source, @"Patch/Extra.Bfs", @"abc");
    Write(source, @".hidden", @"ignored");
    NSData *data = [@"0123456789" dataUsingEncoding:NSUTF8StringEncoding];
    NSData *extra = [@"abc" dataUsingEncoding:NSUTF8StringEncoding];
    NSData *profile = [@"flat-retail-v1" dataUsingEncoding:NSUTF8StringEncoding];
    CURetailImportManifest *manifest = [[CURetailImportManifest alloc]
        initWithFiles:@[ [CURetailImportFile fileWithSourcePath:@"data.bfs" sha256:Hex(data).uppercaseString size:10],
                         [CURetailImportFile fileWithSourcePath:@"patch/extra.bfs" sha256:Hex(extra) size:3] ]
               groups:@[]
             contract:profile];
    CHECK(manifest.knownByteCount == 13 && manifest.totalFileCount == 2);
    CURetailStore *store = Store(@"RetailData");
    store.activeName = @"active";
    store.pendingName = @"staging";
    store.payloadName = nil;
    store.receiptName = @".verified";
    CURetailImportOptions *options = [CURetailImportOptions new];
    options.caseInsensitiveSourceNames = YES;
    options.verifiesStagedCopy = NO;
    options.synchronizesFiles = YES;
    options.progressCountsBytes = YES;
    options.bufferSize = 4; // several reads per file
    NSError *error = nil;
    // Without caseInsensitiveSourceNames the volume decides; the Mac's scratch volume
    // ignores case, so only the opt-in path is checked here (iOS volumes are case-sensitive).
    NSProgress *progress = [NSProgress discreteProgressWithTotalUnitCount:1];
    CHECK(Import(store, source, manifest, options, progress, &error) == 0);
    CHECK(progress.totalUnitCount == 13 && progress.completedUnitCount == 13);
    CHECK([store.payloadURL isEqual:store.activeURL]);
    CHECK([[NSData dataWithContentsOfURL:[store.activeURL URLByAppendingPathComponent:@"data.bfs"]] isEqualToData:data]);
    CHECK([[NSData dataWithContentsOfURL:[store.activeURL URLByAppendingPathComponent:@"patch/extra.bfs"]] isEqualToData:extra]);
    CHECK([[NSData dataWithContentsOfURL:[store.activeURL URLByAppendingPathComponent:@".verified"]] isEqualToData:profile]);
    CHECK([store hasVerifiedImportForManifest:manifest options:options checkSizes:YES]);
    [@"01234" writeToURL:[store.activeURL URLByAppendingPathComponent:@"data.bfs"] atomically:NO encoding:NSUTF8StringEncoding error:nil];
    CHECK([store hasVerifiedImportForManifest:manifest options:options checkSizes:NO]);
    CHECK(![store hasVerifiedImportForManifest:manifest options:options checkSizes:YES]);

    Write(source, @"DATA.BFS", @"01234567890"); // one byte too long: rejected before copying
    CHECK(Import(store, source, manifest, options, nil, &error) == CURetailImportErrorMismatch);
    Write(source, @"DATA.BFS", @"0123456780"); // right size, wrong bytes
    CHECK(Import(store, source, manifest, options, nil, &error) == CURetailImportErrorMismatch);
    CHECK([error.userInfo[CURetailImportFileKey] isEqual:@"data.bfs"]);

    CURetailImportManifest *empty = [[CURetailImportManifest alloc] initWithFiles:@[] groups:@[] contract:profile];
    CHECK(Import(store, source, empty, options, nil, &error) == CURetailImportErrorManifestUnavailable);

    options.destinationForSource = ^NSString *(NSString *name) { return [@"../" stringByAppendingString:name]; };
    CHECK(Import(store, source, manifest, options, nil, &error) == CURetailImportErrorManifestUnavailable);
}

static void TestManifestParsing(void) {
    NSString *digest = [@"" stringByPaddingToLength:64 withString:@"ab" startingAtIndex:0];
    NSArray *bad = @[
        @"[]", @"{\"files\": []}", @"{\"files\": {\"../x\": \"%@\"}}", @"{\"files\": {\"/x\": \"%@\"}}",
        @"{\"files\": {\"a//b\": \"%@\"}}", @"{\"files\": {\"a\": \"abc\"}}",
        @"{\"files\": {\"a\": {\"sha256\": \"%@\", \"size\": -1}}}", @"{\"files\": {\"a\": {\"sha256\": \"%@\", \"size\": true}}}",
        @"{\"loose\": {\"g\": {\"extensions\": [\".x\"], \"count\": true, \"sha256\": \"%@\"}}}",
        @"{\"loose\": {\"g\": {\"extensions\": [\".x\"], \"count\": 1.5, \"sha256\": \"%@\"}}}",
        @"{\"loose\": {\"g\": {\"extensions\": [\"x\"], \"count\": 1, \"sha256\": \"%@\"}}}",
        @"{\"loose\": {\"g\": {\"extensions\": [], \"count\": 1, \"sha256\": \"%@\"}}}",
        @"{\"loose\": {\"..\": {\"extensions\": [\".x\"], \"count\": 1, \"sha256\": \"%@\"}}}",
    ];
    for (NSString *format in bad) {
        NSString *text = [format stringByReplacingOccurrencesOfString:@"%@" withString:digest];
        NSError *error = nil;
        CURetailImportManifest *manifest = [CURetailImportManifest manifestWithData:[text dataUsingEncoding:NSUTF8StringEncoding]
                                                                          groupRoot:@"Game" error:&error];
        if (manifest) fprintf(stderr, "accepted: %s\n", text.UTF8String);
        CHECK(!manifest && error);
    }
    NSError *error = nil;
    CHECK(![CURetailImportManifest manifestWithData:[NSData data] groupRoot:@"" error:&error] && error.code == 2);
    NSString *good = [NSString stringWithFormat:@"{\"files\": {\"b\": {\"sha256\": \"%@\", \"size\": 4}, \"a\": \"%@\"},"
                                                 " \"loose\": {\"g\": {\"extensions\": [\".X\"], \"count\": 1, \"sha256\": \"%@\"}}}",
                                                digest.uppercaseString, digest, digest];
    CURetailImportManifest *manifest = [CURetailImportManifest manifestWithData:[good dataUsingEncoding:NSUTF8StringEncoding]
                                                                      groupRoot:@"" error:&error];
    CHECK(manifest && [manifest.files[0].sourcePath isEqual:@"a"] && manifest.files[0].size == -1);
    CHECK([manifest.files[1].sha256 isEqual:digest] && manifest.files[1].size == 4);
    CHECK([manifest.groups[0].folder isEqual:@"g"] && [manifest.groups[0].extensions containsObject:@".x"]);
}

static void TestPickedFolder(void) {
    CURetailStore *store = Store(@"picked");
    __block BOOL finished = NO, imported = NO;
    __block NSError *failure = nil;
    NSProgress *progress = [NSProgress discreteProgressWithTotalUnitCount:1];
    [store importFromPickedFolder:fixture manifest:GroupedManifest() options:GroupedOptions() progress:progress
                       completion:^(BOOL ok, NSError *error) {
                           CHECK(NSThread.isMainThread);
                           imported = ok;
                           failure = error;
                           finished = YES;
                       }];
    NSDate *deadline = [NSDate dateWithTimeIntervalSinceNow:30];
    while (!finished && deadline.timeIntervalSinceNow > 0)
        [NSRunLoop.mainRunLoop runMode:NSDefaultRunLoopMode beforeDate:[NSDate dateWithTimeIntervalSinceNow:0.05]];
    CHECK(finished && imported && !failure);
    CHECK([store hasVerifiedImportForManifest:GroupedManifest() options:nil checkSizes:NO]);

    finished = NO;
    NSProgress *cancelled = [NSProgress discreteProgressWithTotalUnitCount:1];
    [cancelled cancel];
    [store importFromPickedFolder:fixture manifest:GroupedManifest() options:nil progress:cancelled
                       completion:^(BOOL ok, NSError *error) {
                           imported = ok;
                           failure = error;
                           finished = YES;
                       }];
    deadline = [NSDate dateWithTimeIntervalSinceNow:30];
    while (!finished && deadline.timeIntervalSinceNow > 0)
        [NSRunLoop.mainRunLoop runMode:NSDefaultRunLoopMode beforeDate:[NSDate dateWithTimeIntervalSinceNow:0.05]];
    CHECK(finished && !imported && failure);
    CHECK([store hasVerifiedImportForManifest:GroupedManifest() options:nil checkSizes:NO]);
}

// Needs a case-sensitive volume (iOS's kind): CU_RETAIL_CASE_SENSITIVE_DIR.
static void TestCaseSensitiveVolume(NSURL *root) {
    NSURL *source = [root URLByAppendingPathComponent:@"case-source" isDirectory:YES];
    [files removeItemAtURL:source error:nil];
    Write(source, @"Data.BFS", @"0123456789");
    NSData *data = [@"0123456789" dataUsingEncoding:NSUTF8StringEncoding];
    CURetailImportManifest *manifest = [[CURetailImportManifest alloc]
        initWithFiles:@[ [CURetailImportFile fileWithSourcePath:@"data.bfs" sha256:Hex(data) size:10] ]
               groups:@[]
             contract:data];
    NSURL *storeURL = [root URLByAppendingPathComponent:@"case-store" isDirectory:YES];
    [files removeItemAtURL:storeURL error:nil];
    CURetailStore *store = [[CURetailStore alloc] initWithURL:storeURL];
    NSError *error = nil;
    CHECK(Import(store, source, manifest, nil, nil, &error) == CURetailImportErrorMissingFile);
    CURetailImportOptions *options = [CURetailImportOptions new];
    options.caseInsensitiveSourceNames = YES;
    CHECK(Import(store, source, manifest, options, nil, &error) == 0);
    Write(source, @"DATA.bfs", @"0123456789");
    CHECK(Import(store, source, manifest, options, nil, &error) == CURetailImportErrorDuplicateFile);
    CHECK([store hasVerifiedImportForManifest:manifest options:nil checkSizes:YES]);

    // Grouped layout: case variants inside a group are ambiguous on iOS.
    NSURL *grouped = [root URLByAppendingPathComponent:@"case-grouped" isDirectory:YES];
    [files removeItemAtURL:grouped error:nil];
    [files copyItemAtURL:fixture toURL:grouped error:nil];
    Write(grouped, @"Game/Worlds/sub/b.dat", @"b");
    CURetailStore *groups = [[CURetailStore alloc] initWithURL:[root URLByAppendingPathComponent:@"case-groups"]];
    [files removeItemAtURL:groups.URL error:nil];
    CHECK(Import(groups, grouped, GroupedManifest(), GroupedOptions(), nil, &error) == CURetailImportErrorDuplicateFile);
    // The 20 MB test volume can't hold a declared 1 GB file: refused before copying.
    CURetailImportManifest *huge = [[CURetailImportManifest alloc]
        initWithFiles:@[ [CURetailImportFile fileWithSourcePath:@"Data.BFS" sha256:Hex(data) size:1LL << 30] ]
               groups:@[]
             contract:data];
    CHECK(Import(store, source, huge, nil, nil, &error) == CURetailImportErrorInsufficientSpace);
    CHECK([store hasVerifiedImportForManifest:manifest options:nil checkSizes:YES]);
    printf("retail import: case-sensitive volume checks ran\n");
}

int main(int argc, char **argv) {
    @autoreleasepool {
        if (argc != 3) {
            fprintf(stderr, "usage: %s FIXTURE SCRATCH\n", argv[0]);
            return 2;
        }
        files = NSFileManager.defaultManager;
        fixture = [[NSURL fileURLWithPath:@(argv[1]) isDirectory:YES] URLByAppendingPathComponent:@"source" isDirectory:YES];
        manifestBytes = [NSData dataWithContentsOfURL:[[NSURL fileURLWithPath:@(argv[1])] URLByAppendingPathComponent:@"manifest.json"]];
        scratch = [NSURL fileURLWithPath:@(argv[2]) isDirectory:YES];
        if (!manifestBytes || ![files createDirectoryAtURL:scratch withIntermediateDirectories:YES attributes:nil error:nil]) {
            fprintf(stderr, "missing fixture\n");
            return 2;
        }
        TestManifestParsing();
        TestGroupedImport();
        TestGroups();
        TestLinks();
        TestCancellationAndLocking();
        TestFlatFolder();
        TestPickedFolder();
        const char *caseSensitive = getenv("CU_RETAIL_CASE_SENSITIVE_DIR");
        if (caseSensitive && *caseSensitive) TestCaseSensitiveVolume([NSURL fileURLWithPath:@(caseSensitive) isDirectory:YES]);
        if (failures) {
            fprintf(stderr, "retail import: %d check(s) failed\n", failures);
            return 1;
        }
        printf("retail import: all checks passed\n");
        return 0;
    }
}
