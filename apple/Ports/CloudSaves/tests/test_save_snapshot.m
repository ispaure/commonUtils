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

    // An upload whose answer was lost: did it arrive?
    CHECK(cu_save_base("r", "b", NULL) == CU_SAVE_BASE_LAST_SYNC);
    CHECK(cu_save_base("b", "b", "u") == CU_SAVE_BASE_LAST_SYNC);
    CHECK(cu_save_base(NULL, NULL, "u") == CU_SAVE_BASE_LAST_SYNC);
    CHECK(cu_save_base("u", "b", "u") == CU_SAVE_BASE_UPLOAD);
    CHECK(cu_save_base("u", NULL, "u") == CU_SAVE_BASE_UPLOAD);
    CHECK(cu_save_base("r", "b", "u") == CU_SAVE_BASE_UNKNOWN);

    // The restore offer: an empty device, with saves in a record that is not an erase.
    CHECK(cu_save_offer(false, false, true, true, false) == CU_SAVE_OFFER_RECORD);
    CHECK(cu_save_offer(false, false, true, false, false) == CU_SAVE_OFFER_NONE);      // nothing to restore
    CHECK(cu_save_offer(false, false, true, true, true) == CU_SAVE_OFFER_NONE);        // erased on purpose
    CHECK(cu_save_offer(false, false, true, false, true) == CU_SAVE_OFFER_NONE);
    CHECK(cu_save_offer(true, false, true, true, false) == CU_SAVE_OFFER_NONE);        // this device has saves
    CHECK(cu_save_offer(false, true, true, true, false) == CU_SAVE_OFFER_NONE);        // started fresh or erased here
    CHECK(cu_save_offer(false, false, false, true, false) == CU_SAVE_OFFER_NONE);      // the game read its saves

    // Erases. A state: local, iCloud, last synced, has local saves, the record is an erase's copy, the record's
    // last erase, the erase this device last synced with, the game merges.
    #define STEP(l, r, b, has, isErase, at, seen, merges) \
        cu_save_step((CUSaveSyncState){l, r, b, has, isErase, at, seen, merges})
    // No erase on the record: today's decisions.
    CHECK(STEP("a", "r", "a", true, false, 0, 0, false) == CU_SAVE_STEP_DOWNLOAD);
    CHECK(STEP("a", "b", "b", true, false, 0, 0, false) == CU_SAVE_STEP_UPLOAD);
    CHECK(STEP("a", "a", "z", true, false, 0, 0, false) == CU_SAVE_STEP_CURRENT);
    CHECK(STEP("a", "r", "z", true, false, 0, 0, false) == CU_SAVE_STEP_CHOOSE);
    CHECK(STEP("a", "r", "z", true, false, 0, 0, true) == CU_SAVE_STEP_MERGE);
    CHECK(STEP("a", NULL, "a", true, false, 0, 0, true) == CU_SAVE_STEP_UPLOAD);
    // An erase elsewhere this device has not seen, the record still the erased copy: ask, even when only
    // iCloud changed (which would download) or both did (which would merge).
    CHECK(STEP("a", "e", "a", true, true, 100, 0, false) == CU_SAVE_STEP_ASK_ERASE);
    CHECK(STEP("b", "e", "a", true, true, 100, 0, true) == CU_SAVE_STEP_ASK_ERASE);
    // The eraser then started a new game: B, still on its old saves, asks instead of downloading it.
    CHECK(STEP("a", "n", "a", true, false, 100, 0, false) == CU_SAVE_STEP_ASK_ERASE);
    CHECK(STEP("b", "n", "a", true, false, 100, 0, true) == CU_SAVE_STEP_ASK_ERASE);
    // Resolved here (the erase date remembered): no question again, whatever came after.
    CHECK(STEP("a", "n", "a", true, false, 100, 100, false) == CU_SAVE_STEP_DOWNLOAD);
    CHECK(STEP("b", "n", "b", true, false, 100, 100, false) == CU_SAVE_STEP_DOWNLOAD);
    CHECK(STEP("b", "a", "a", true, false, 100, 100, false) == CU_SAVE_STEP_UPLOAD);   // kept, played on
    // Two erases in a row: the second, newer one asks again.
    CHECK(STEP("b", "e2", "b", true, true, 200, 100, false) == CU_SAVE_STEP_ASK_ERASE);
    // A device without saves takes the record without a question, erased copy or new game.
    CHECK(STEP("o", "e", "o", false, true, 100, 0, false) == CU_SAVE_STEP_TAKE_ERASE);
    CHECK(STEP("o", "n", NULL, false, false, 100, 0, false) == CU_SAVE_STEP_TAKE_ERASE);
    // Already this very copy: nothing to ask (the erase date is remembered).
    CHECK(STEP("e", "e", "a", false, true, 100, 0, false) == CU_SAVE_STEP_CURRENT);
    CHECK(STEP("n", "n", "a", true, false, 100, 0, false) == CU_SAVE_STEP_CURRENT);
    // Took the erase, then its options changed: publish them, still marked erased.
    CHECK(STEP("o", "e", "e", false, true, 100, 100, false) == CU_SAVE_STEP_REPUBLISH_ERASE);
    // An erased copy never reaches the merge (merging codecs): with both changed after a seen erase, it asks.
    CHECK(STEP("b", "e2", "e1", true, true, 100, 100, true) == CU_SAVE_STEP_CHOOSE);
    for (int has = 0; has < 2; ++has)
        for (int isErase = 0; isErase < 2; ++isErase)
            for (int seen = 0; seen < 2; ++seen) {
                const CUSaveStep step = STEP("l", "r", "b", has, isErase, 100, seen ? 100 : 0, true);
                CHECK(step != CU_SAVE_STEP_MERGE || (!isErase && seen));
            }
    #undef STEP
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

// An options-only layout: options.sav is synced but holds no saves of its own.
static void TestEraseAndFreshStart(void) {
    NSURL *base = TempRoot();
    NSURL *root = [base URLByAppendingPathComponent:@"Savegame" isDirectory:YES];
    CUFileTreeSaveLayout *layout = [[CUFileTreeSaveLayout alloc] initWithFilter:^BOOL(NSArray<NSString *> *parts) {
        return parts.count == 1 && [parts[0] hasSuffix:@".sav"];
    }];
    layout.recursive = NO;
    layout.savesFilter = ^BOOL(NSArray<NSString *> *parts) { return [parts.lastObject hasPrefix:@"player"]; };
    CUSaveFiles *files = @{@"player001.sav":D(@"1"), @"player002.sav":D(@"2"), @"options.sav":D(@"o")};
    CHECK(CUSaveCount(files, layout) == 2);
    CUFileTreeSaveLayout *plain = [[CUFileTreeSaveLayout alloc] initWithFilter:^BOOL(NSArray<NSString *> *parts) {
        (void)parts;
        return YES;
    }];
    CHECK(CUSaveCount(files, plain) == 3);

    // The marker is hidden: never synced, never counted, and an install of a downloaded copy drops it.
    NSString *marker = @".CUCloudSavesFreshStart";
    NSError *error = nil;
    CHECK(!CUSaveFreshStartMarked(root, marker));
    CHECK(CUSaveEraseGameData(root, nil, nil, nil, marker, &error));   // missing root: only the marker
    CHECK(CUSaveFreshStartMarked(root, marker) && [layout versionsAtRoot:root error:&error].count == 0);
    CUSaveClearFreshStart(root, marker);
    CHECK(!CUSaveFreshStartMarked(root, marker));

    // Erasing resets the game's data: synced or not, all of it goes but what `keeps` names (the
    // launcher's own file here) and the data outside the root it is given; all of it becomes a backup.
    CUSaveInstallOptions *options = [CUSaveInstallOptions new];
    options.preservesUnsyncedFiles = YES;
    Write(root, @"player001.sav", @"career");
    Write(root, @"options.sav", @"opts");
    Write(root, @"device.cfg", @"local");
    Write(root, @"launcher.cfg", @"launcher");
    [NSFileManager.defaultManager createDirectoryAtURL:[root URLByAppendingPathComponent:@"profiles/a"]
                           withIntermediateDirectories:YES attributes:nil error:nil];
    Write(root, @"profiles/a/slot.sav", @"slot");
    NSURL *config = [base URLByAppendingPathComponent:@"game.cfg"];
    Write(base, @"game.cfg", @"cfg");
    CHECK(CUSaveEraseGameData(root, ^BOOL(NSString *path) { return [path isEqual:@"launcher.cfg"]; }, @[config],
                              options, marker, &error));
    NSArray *left = [NSFileManager.defaultManager contentsOfDirectoryAtPath:root.path error:nil];
    CHECK(([[left sortedArrayUsingSelector:@selector(compare:)] isEqual:@[marker, @"launcher.cfg"]]));
    CHECK([Read(root, @"launcher.cfg") isEqual:@"launcher"] && CUSaveFreshStartMarked(root, marker));
    CHECK(![NSFileManager.defaultManager fileExistsAtPath:config.path]);
    NSURL *backups = [base URLByAppendingPathComponent:@"Savegame Backups" isDirectory:YES];
    NSArray<NSString *> *erased = [NSFileManager.defaultManager contentsOfDirectoryAtPath:backups.path error:nil];
    CHECK(erased.count == 1 && [erased.firstObject hasPrefix:@"Erased "]);
    NSURL *backup = [backups URLByAppendingPathComponent:erased.firstObject];
    CHECK([Read(backup, @"player001.sav") isEqual:@"career"] && [Read(backup, @"options.sav") isEqual:@"opts"] &&
          [Read(backup, @"device.cfg") isEqual:@"local"] && [Read(backup, @"profiles/a/slot.sav") isEqual:@"slot"]);
    CHECK([Read([backup URLByAppendingPathComponent:@"Other files"], @"game.cfg") isEqual:@"cfg"]);
    CHECK([layout versionsAtRoot:root error:&error].count == 0);
    // Erasing again keeps nothing without `keeps`; the second backup gets its own name.
    CHECK(CUSaveEraseGameData(root, nil, @[config], options, marker, &error));
    CHECK([[NSFileManager.defaultManager contentsOfDirectoryAtPath:root.path error:nil] isEqual:@[marker]]);
    CHECK([NSFileManager.defaultManager contentsOfDirectoryAtPath:backups.path error:nil].count == 2);
    [NSFileManager.defaultManager removeItemAtURL:backups error:nil];

    // Restoring replaces the folder: the marker goes, so an empty device would offer iCloud's saves again.
    CHECK(CUSaveInstallFiles(root, files, CUSaveInstallReplace, layout, options, &error));
    CHECK(!CUSaveFreshStartMarked(root, marker) && [Read(root, @"player002.sav") isEqual:@"2"]);
    // An outside wipe of the folder removes it too.
    CHECK(CUSaveMarkFreshStart(root, marker, &error));
    [NSFileManager.defaultManager removeItemAtURL:root error:nil];
    CHECK(!CUSaveFreshStartMarked(root, marker));
    [NSFileManager.defaultManager removeItemAtURL:base error:nil];
}

static NSDate *Modified(NSURL *root, NSString *path) {
    return [NSFileManager.defaultManager attributesOfItemAtPath:[root URLByAppendingPathComponent:path].path
        error:nil][NSFileModificationDate];
}

// Dated codecs (for games that list saves by file date): version timestamps become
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
        TestEraseAndFreshStart();
        TestDates();
    }
    printf("cloud saves snapshot: %d checks, %d failures\n", checks, failures);
    return failures ? 1 : 0;
}
