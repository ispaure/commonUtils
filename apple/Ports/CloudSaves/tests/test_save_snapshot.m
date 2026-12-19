// Host test for the CloudSaves snapshot core (macOS, Foundation only).
// Build and run: CloudSaves/tests/run_tests.sh <scratch dir>
#import "CUSaveSnapshot.h"

#include <stdio.h>

static int failures, checks;
#define CHECK(cond) do { ++checks; if (!(cond)) { ++failures; fprintf(stderr, "%s:%d: CHECK(%s)\n", __FILE__, __LINE__, #cond); } } while (0)

static NSData *D(NSString *s) { return [s dataUsingEncoding:NSUTF8StringEncoding]; }

static NSURL *TempRoot(void) {
    NSURL *base = [NSFileManager.defaultManager.temporaryDirectory URLByAppendingPathComponent:
        [NSString stringWithFormat:@"cu-cloud-%@", NSUUID.UUID.UUIDString] isDirectory:YES];
    [NSFileManager.defaultManager createDirectoryAtURL:base withIntermediateDirectories:YES attributes:nil error:nil];
    return base;
}

static void Write(NSURL *root, NSString *path, NSString *text) {
    NSURL *url = [root URLByAppendingPathComponent:path];
    [NSFileManager.defaultManager createDirectoryAtURL:url.URLByDeletingLastPathComponent
        withIntermediateDirectories:YES attributes:nil error:nil];
    [D(text) writeToURL:url atomically:NO];
}

static NSString *Read(NSURL *root, NSString *path) {
    NSData *data = [NSData dataWithContentsOfURL:[root URLByAppendingPathComponent:path]];
    return data ? [[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding] : nil;
}

// A layout that also asks for an empty work folder next to each save.
@interface WorkFolderLayout : CUFileTreeSaveLayout
@end
@implementation WorkFolderLayout
- (NSArray<NSString *> *)directoriesForPath:(NSString *)path {
    return [path hasSuffix:@".sav"] ? @[[path.stringByDeletingLastPathComponent stringByAppendingPathComponent:@"Working"]] : @[];
}
@end

static void TestChoose(void) {
    // Signing: a profile decides; without one, devices are trusted and the Simulator only on request.
    CHECK(cu_cloud_saves_signing_allows(false, false, false, false));
    CHECK(!cu_cloud_saves_signing_allows(true, false, false, false));
    CHECK(cu_cloud_saves_signing_allows(true, true, false, false));
    CHECK(cu_cloud_saves_signing_allows(true, false, true, true));
    CHECK(!cu_cloud_saves_signing_allows(false, true, true, false));
    CHECK(cu_save_choose("a", true, NULL, NULL) == CU_SAVE_ACTION_UPLOAD);
    CHECK(cu_save_choose("a", false, NULL, NULL) == CU_SAVE_ACTION_CURRENT);
    CHECK(cu_save_choose("a", true, "a", "z") == CU_SAVE_ACTION_CURRENT);
    CHECK(cu_save_choose("e", false, "r", NULL) == CU_SAVE_ACTION_DOWNLOAD);   // new device
    CHECK(cu_save_choose("a", true, "r", "a") == CU_SAVE_ACTION_DOWNLOAD);     // only iCloud changed
    CHECK(cu_save_choose("a", true, "b", "b") == CU_SAVE_ACTION_UPLOAD);       // only this device changed
    CHECK(cu_save_choose("e", false, "b", "b") == CU_SAVE_ACTION_CHOOSE);      // emptied device never deletes iCloud
    CHECK(cu_save_choose("a", true, "r", NULL) == CU_SAVE_ACTION_CHOOSE);
    CHECK(cu_save_choose("a", true, "r", "z") == CU_SAVE_ACTION_CHOOSE);
}

static void TestDigestAndArchive(void) {
    CUPlistSaveArchive *codec = [CUPlistSaveArchive new];
    CUSaveFiles *files = @{@"b/c.sav":D(@"payload"), @"a.sav":D(@"x")};
    // Independent vector: SHA-256 over sorted (BE64 length + bytes) of each path and payload.
    CHECK([[codec digestOfFiles:files] isEqualToString:@"bfbda8ad91f5c93a621f45e51747c4570ba77f885b03dd6da2ee428101afb727"]);
    NSURL *root = TempRoot();
    NSURL *archive = [root URLByAppendingPathComponent:@"a.plist"];
    NSError *error = nil;
    CHECK([codec writeFiles:files toURL:archive limit:1 << 20 error:&error]);
    CHECK([[codec readURL:archive limit:1 << 20 error:&error] isEqualToDictionary:files]);
    CHECK(![codec readURL:archive limit:8 error:&error] && error.code == NSFileReadCorruptFileError);
    error = nil;
    CHECK(![codec writeFiles:files toURL:archive limit:8 error:&error] && error);
    CHECK(![NSFileManager.defaultManager fileExistsAtPath:archive.path]);
    [@{@"x":@3} writeToURL:archive atomically:NO];
    CHECK(![codec readURL:archive limit:1 << 20 error:nil]);
    [NSFileManager.defaultManager removeItemAtURL:root error:nil];
}

static void TestFileTreeLayout(void) {
    NSURL *root = [TempRoot() URLByAppendingPathComponent:@"Save" isDirectory:YES];
    CUFileTreeSaveLayout *layout = [[CUFileTreeSaveLayout alloc] initWithFilter:^BOOL(NSArray<NSString *> *parts) {
        return [parts.lastObject hasSuffix:@".sav"];
    }];
    NSError *error = nil;
    CHECK([[layout versionsAtRoot:root error:&error] isEqualToDictionary:@{}]);   // missing root: no saves
    Write(root, @"p1/slot1.sav", @"same");
    Write(root, @"p1/slot2.sav", @"same");
    Write(root, @"p1/device.cfg", @"local");
    Write(root, @".hidden.sav", @"no");
    CUSaveVersions *versions = [layout versionsAtRoot:root error:&error];
    CHECK(versions.count == 2 && versions[@"p1/slot1.sav"] && !versions[@"p1/device.cfg"]);
    CHECK(CUSaveLatestDate(versions) != nil);
    // Identical payloads count once against the limit.
    CUSaveFiles *files = [layout captureAtRoot:root versions:versions limit:4 error:&error];
    CHECK(files.count == 2 && [files[@"p1/slot2.sav"] isEqual:D(@"same")]);
    CHECK(![layout captureAtRoot:root versions:versions limit:3 error:&error]);
    // Stale versions are a failed capture.
    NSMutableDictionary *stale = versions.mutableCopy;
    stale[@"p1/slot1.sav"] = @[@0, @0, @0, @0];
    CHECK(![layout captureAtRoot:root versions:stale limit:1 << 20 error:&error]);
    CHECK([layout acceptsFiles:files]);
    CHECK(![layout acceptsFiles:@{@"../x.sav":D(@"x")}]);
    CHECK(![layout acceptsFiles:@{@"p1/device.cfg":D(@"x")}]);
    CHECK(!CUSaveSafeComponents(@"a//b") && !CUSaveSafeComponents(@"a\\b") && CUSaveSafeComponents(@"a/b").count == 2);
    // Without a saves filter every synced file is a save; with one, shared settings alone are not.
    CHECK([layout hasSavesInFiles:@{@"p1/options.sav":D(@"o")}] && ![layout hasSavesInFiles:@{}]);
    layout.savesFilter = ^BOOL(NSArray<NSString *> *parts) { return [parts.lastObject hasPrefix:@"slot"]; };
    CHECK(![layout hasSavesInFiles:@{@"p1/options.sav":D(@"o")}]);
    CUSaveFiles *both = @{@"p1/options.sav":D(@"o"), @"p1/slot1.sav":D(@"s")};
    CHECK([layout hasSavesInFiles:both]);
    layout.recursive = NO;
    CHECK([layout versionsAtRoot:root error:&error].count == 0);
    [NSFileManager.defaultManager removeItemAtURL:root.URLByDeletingLastPathComponent error:nil];
}

static void TestInstall(void) {
    NSURL *base = TempRoot();
    NSURL *root = [base URLByAppendingPathComponent:@"Save" isDirectory:YES];
    WorkFolderLayout *layout = [[WorkFolderLayout alloc] initWithFilter:^BOOL(NSArray<NSString *> *parts) {
        return [parts.lastObject hasSuffix:@".sav"];
    }];
    Write(root, @"p1/old.sav", @"old");
    Write(root, @"p1/device.cfg", @"local");
    CUSaveFiles *cloud = @{@"p1/new.sav":D(@"new")};
    NSError *error = nil;
    NSURL *backups = [base URLByAppendingPathComponent:@"Save Backups" isDirectory:YES];

    // Replace drops the whole old tree by default and keeps it as "Previous sync".
    CHECK(CUSaveInstallFiles(root, cloud, CUSaveInstallReplace, layout, nil, &error));
    CHECK([Read(root, @"p1/new.sav") isEqual:@"new"] && !Read(root, @"p1/old.sav") && !Read(root, @"p1/device.cfg"));
    BOOL directory = NO;
    CHECK([NSFileManager.defaultManager fileExistsAtPath:[root URLByAppendingPathComponent:@"p1/Working"].path
        isDirectory:&directory] && directory);
    CHECK([Read([backups URLByAppendingPathComponent:@"Previous sync"], @"p1/old.sav") isEqual:@"old"]);

    // A second routine download rotates "Previous sync".
    CHECK(CUSaveInstallFiles(root, @{@"p1/third.sav":D(@"3")}, CUSaveInstallReplace, layout, nil, &error));
    CHECK([Read([backups URLByAppendingPathComponent:@"Previous sync"], @"p1/new.sav") isEqual:@"new"]);

    // Preserving keeps the device's unsynced files.
    Write(root, @"p1/device.cfg", @"local");
    CUSaveInstallOptions *options = [CUSaveInstallOptions new];
    options.preservesUnsyncedFiles = YES;
    CHECK(CUSaveInstallFiles(root, @{@"p1/fourth.sav":D(@"4")}, CUSaveInstallReplaceWithBackup, layout, options, &error));
    CHECK([Read(root, @"p1/device.cfg") isEqual:@"local"] && [Read(root, @"p1/fourth.sav") isEqual:@"4"] &&
          !Read(root, @"p1/third.sav"));
    NSArray *names = [NSFileManager.defaultManager contentsOfDirectoryAtPath:backups.path error:nil];
    BOOL dated = NO;
    for (NSString *name in names) dated |= [name hasPrefix:@"This device "];
    CHECK(dated);

    // Backup leaves the live saves alone.
    CHECK(CUSaveInstallFiles(root, @{@"p1/cloud.sav":D(@"c")}, CUSaveInstallBackup, layout, nil, &error));
    CHECK(!Read(root, @"p1/cloud.sav"));
    names = [NSFileManager.defaultManager contentsOfDirectoryAtPath:backups.path error:nil];
    NSString *cloudCopy = nil;
    for (NSString *name in names) if ([name hasPrefix:@"iCloud copy "]) cloudCopy = name;
    CHECK(cloudCopy && [Read([backups URLByAppendingPathComponent:cloudCopy], @"p1/cloud.sav") isEqual:@"c"]);

    // Unsafe paths are refused without touching the live tree.
    CHECK(!CUSaveInstallFiles(root, @{@"../escape.sav":D(@"x")}, CUSaveInstallReplace, layout, nil, &error));
    CHECK([Read(root, @"p1/fourth.sav") isEqual:@"4"]);
    NSArray *leftovers = [[NSFileManager.defaultManager contentsOfDirectoryAtPath:base.path error:nil]
        filteredArrayUsingPredicate:[NSPredicate predicateWithFormat:@"SELF BEGINSWITH '.'"]];
    CHECK(leftovers.count == 0);
    [NSFileManager.defaultManager removeItemAtURL:base error:nil];
}

static NSDate *Modified(NSURL *root, NSString *path) {
    return [NSFileManager.defaultManager attributesOfItemAtPath:[root URLByAppendingPathComponent:path].path
        error:nil][NSFileModificationDate];
}

// Dated codecs (Portal 2 lists saves by file date): version timestamps become
// per-file dates, and installs give each file its recorded date.
static void TestDates(void) {
    CUSaveVersions *versions = @{@"a.sav":@[@7, @1700000000, @123, @3], @"b.sav":@[@8], @"c.sav":@[@9, @1600000000]};
    CUSaveDates *dates = CUSaveVersionDates(versions);
    CHECK(dates.count == 2 && [dates[@"a.sav"] isEqual:[NSDate dateWithTimeIntervalSince1970:1700000000]] &&
          [dates[@"c.sav"] isEqual:[NSDate dateWithTimeIntervalSince1970:1600000000]] && !dates[@"b.sav"]);
    CHECK(CUSaveVersionDates(@{}).count == 0);

    NSURL *base = TempRoot();
    NSURL *root = [base URLByAppendingPathComponent:@"SAVE" isDirectory:YES];
    CUFileTreeSaveLayout *layout = [[CUFileTreeSaveLayout alloc] initWithFilter:^BOOL(NSArray<NSString *> *parts) {
        (void)parts;
        return YES;
    }];
    Write(root, @"old.sav", @"old");
    NSError *error = nil;
    CUSaveFiles *files = @{@"quick.sav":D(@"q"), @"sub/auto.sav":D(@"a")};
    NSDate *when = [NSDate dateWithTimeIntervalSince1970:1500000000];
    CHECK(CUSaveInstallFilesWithDates(root, files, @{@"quick.sav":when}, CUSaveInstallReplace, layout, nil, &error));
    CHECK([Modified(root, @"quick.sav") isEqual:when]);
    CHECK(Modified(root, @"sub/auto.sav") && ![Modified(root, @"sub/auto.sav") isEqual:when]);   // no date: install time
    CUSaveVersions *installed = [layout versionsAtRoot:root error:&error];
    CHECK([CUSaveVersionDates(installed)[@"quick.sav"] isEqual:when]);   // a later upload archives the same date

    // A backup copy keeps the dates too.
    CHECK(CUSaveInstallFilesWithDates(root, @{@"cloud.sav":D(@"c")}, @{@"cloud.sav":when}, CUSaveInstallBackup,
                                      layout, nil, &error));
    NSURL *backups = [base URLByAppendingPathComponent:@"SAVE Backups" isDirectory:YES];
    NSString *cloudCopy = nil;
    for (NSString *name in [NSFileManager.defaultManager contentsOfDirectoryAtPath:backups.path error:nil])
        if ([name hasPrefix:@"iCloud copy "]) cloudCopy = name;
    CHECK(cloudCopy && [Modified([backups URLByAppendingPathComponent:cloudCopy], @"cloud.sav") isEqual:when]);
    [NSFileManager.defaultManager removeItemAtURL:base error:nil];
}

int main(void) {
    @autoreleasepool {
        TestChoose();
        TestDigestAndArchive();
        TestFileTreeLayout();
        TestInstall();
        TestDates();
    }
    printf("cloud saves snapshot: %d checks, %d failures\n", checks, failures);
    return failures ? 1 : 0;
}
