#import "CUSaveSnapshot.h"

#import <CommonCrypto/CommonDigest.h>
#include <errno.h>
#include <stdio.h>
#include <sys/stat.h>

BOOL CUSaveInvalidSnapshot(NSError **error) {
    if (error) *error = [NSError errorWithDomain:NSCocoaErrorDomain code:NSFileReadCorruptFileError
        userInfo:@{NSLocalizedDescriptionKey:@"The save snapshot is invalid or too large."}];
    return NO;
}

BOOL CUSavePathComponentIsSafe(NSString *name) {
    return name.length && ![name hasPrefix:@"."] &&
        [name rangeOfCharacterFromSet:[NSCharacterSet characterSetWithCharactersInString:@"/\\"]].location == NSNotFound &&
        [name rangeOfString:[NSString stringWithFormat:@"%C", (unichar)0]].location == NSNotFound;
}

NSArray<NSString *> *CUSaveSafeComponents(NSString *path) {
    if (![path isKindOfClass:NSString.class]) return nil;
    NSArray<NSString *> *parts = [path componentsSeparatedByString:@"/"];
    for (NSString *part in parts) if (!CUSavePathComponentIsSafe(part)) return nil;
    return parts;
}

NSDate *CUSaveLatestDate(CUSaveVersions *versions) {
    NSTimeInterval latest = 0;
    for (NSArray<NSNumber *> *version in versions.allValues)
        if (version.count > 1) latest = MAX(latest, version[1].doubleValue);
    return latest ? [NSDate dateWithTimeIntervalSince1970:latest] : nil;
}

CUSaveDates *CUSaveVersionDates(CUSaveVersions *versions) {
    NSMutableDictionary<NSString *, NSDate *> *dates = [NSMutableDictionary dictionary];
    for (NSString *path in versions) {
        NSArray<NSNumber *> *version = versions[path];
        if ([version isKindOfClass:NSArray.class] && version.count > 1 && [version[1] isKindOfClass:NSNumber.class])
            dates[path] = [NSDate dateWithTimeIntervalSince1970:(NSTimeInterval)version[1].longLongValue];
    }
    return dates;
}

BOOL CUSaveReadCandidates(NSDictionary<NSString *, NSURL *> *candidates, id<CUSaveLayout> layout,
                          NSUInteger *remaining, NSMutableSet<NSData *> *payloads,
                          NSMutableDictionary<NSString *, NSData *> *files, NSError **error) {
    for (NSString *path in candidates) {
        NSURL *entry = candidates[path];
        NSNumber *regular = nil;
        if (![entry getResourceValue:&regular forKey:NSURLIsRegularFileKey error:error]) return NO;
        if (!regular.boolValue || !CUSaveSafeComponents(path) || ![layout syncsPath:path])
            return CUSaveInvalidSnapshot(error);
        NSData *data = [NSData dataWithContentsOfURL:entry options:NSDataReadingMappedIfSafe error:error];
        if (!data) return NO;
        // Save histories often hold identical copies of one payload. Share
        // them so the archive stores and counts each one once.
        NSData *existing = [payloads member:data];
        if (!existing) {
            if (data.length > *remaining) return CUSaveInvalidSnapshot(error);
            *remaining -= data.length;
            [payloads addObject:data];
        }
        files[path] = existing ?: data;
    }
    return YES;
}

#pragma mark - File tree layout

@implementation CUFileTreeSaveLayout {
    BOOL (^_filter)(NSArray<NSString *> *);
}

- (instancetype)initWithFilter:(BOOL (^)(NSArray<NSString *> *))filter {
    if ((self = [super init])) {
        _filter = [filter copy];
        _recursive = YES;
    }
    return self;
}

- (BOOL)hasSavesInFiles:(CUSaveFiles *)files {
    for (NSString *path in files) {
        NSArray<NSString *> *parts = CUSaveSafeComponents(path);
        if (parts && (!self.savesFilter || self.savesFilter(parts))) return YES;
    }
    return NO;
}

- (BOOL)syncsPath:(NSString *)path {
    NSArray<NSString *> *parts = CUSaveSafeComponents(path);
    return parts && (self.recursive || parts.count == 1) && _filter(parts);
}

- (BOOL)acceptsFiles:(CUSaveFiles *)files {
    for (id path in files)
        if (![path isKindOfClass:NSString.class] || ![files[path] isKindOfClass:NSData.class] || ![self syncsPath:path])
            return NO;
    return YES;
}

static BOOL MissingFolder(NSError *failure) {
    return [failure.domain isEqual:NSCocoaErrorDomain] &&
        (failure.code == NSFileReadNoSuchFileError || failure.code == NSFileNoSuchFileError);
}

- (BOOL)walk:(NSURL *)folder prefix:(NSString *)prefix
       visit:(BOOL (^)(NSString *path, NSURL *url, NSError **error))visit error:(NSError **)error {
    NSError *failure = nil;
    NSArray<NSURL *> *contents = [NSFileManager.defaultManager contentsOfDirectoryAtURL:folder
        includingPropertiesForKeys:@[NSURLIsDirectoryKey, NSURLIsSymbolicLinkKey]
        options:NSDirectoryEnumerationSkipsHiddenFiles error:&failure];
    if (!contents) {
        if (!prefix && MissingFolder(failure)) return YES;
        if (error) *error = failure;
        return NO;
    }
    for (NSURL *child in contents) {
        NSString *name = child.lastPathComponent;
        if (!CUSavePathComponentIsSafe(name)) continue;
        NSString *path = prefix ? [prefix stringByAppendingFormat:@"/%@", name] : name;
        NSNumber *directory = nil, *link = nil;
        if (![child getResourceValue:&directory forKey:NSURLIsDirectoryKey error:error] ||
            ![child getResourceValue:&link forKey:NSURLIsSymbolicLinkKey error:error]) return NO;
        if (link.boolValue) continue;
        if (directory.boolValue) {
            if (self.recursive && ![self walk:child prefix:path visit:visit error:error]) return NO;
        } else if ([self syncsPath:path] && !visit(path, child, error)) {
            return NO;
        }
    }
    return YES;
}

- (CUSaveVersions *)versionsAtRoot:(NSURL *)root error:(NSError **)error {
    NSMutableDictionary *versions = [NSMutableDictionary dictionary];
    BOOL ok = [self walk:root prefix:nil visit:^BOOL(NSString *path, NSURL *url, NSError **failure) {
        struct stat st;
        if (lstat(url.fileSystemRepresentation, &st) != 0) {
            if (errno == ENOENT) return YES;
            if (failure) *failure = [NSError errorWithDomain:NSPOSIXErrorDomain code:errno userInfo:nil];
            return NO;
        }
        if (!S_ISREG(st.st_mode)) return YES;
        versions[path] = @[@(st.st_ino), @(st.st_mtimespec.tv_sec), @(st.st_mtimespec.tv_nsec), @(st.st_size)];
        return YES;
    } error:error];
    return ok ? versions : nil;
}

- (CUSaveFiles *)captureAtRoot:(NSURL *)root versions:(CUSaveVersions *)versions limit:(NSUInteger)limit
                         error:(NSError **)error {
    NSMutableDictionary<NSString *, NSURL *> *candidates = [NSMutableDictionary dictionary];
    for (NSString *path in versions) candidates[path] = [root URLByAppendingPathComponent:path];
    NSMutableDictionary *files = [NSMutableDictionary dictionary];
    NSUInteger remaining = limit;
    if (!CUSaveReadCandidates(candidates, self, &remaining, [NSMutableSet set], files, error)) return nil;
    // A changed version means a save landed while reading.
    CUSaveVersions *after = [self versionsAtRoot:root error:error];
    if (!after) return nil;
    if (![after isEqualToDictionary:versions]) {
        if (error) *error = [NSError errorWithDomain:NSCocoaErrorDomain code:NSFileReadUnknownError
            userInfo:@{NSLocalizedDescriptionKey:@"A save changed during sync. Try again."}];
        return nil;
    }
    return files;
}
@end

#pragma mark - Property list archive

@implementation CUPlistSaveArchive
- (NSString *)digestOfFiles:(CUSaveFiles *)files {
    CC_SHA256_CTX hash;
    CC_SHA256_Init(&hash);
    for (NSString *path in [files.allKeys sortedArrayUsingSelector:@selector(compare:)]) {
        NSData *name = [path dataUsingEncoding:NSUTF8StringEncoding];
        for (NSData *part in @[name, files[path]]) {
            uint64_t length = CFSwapInt64HostToBig(part.length);
            CC_SHA256_Update(&hash, &length, sizeof(length));
            CC_SHA256_Update(&hash, part.bytes, (CC_LONG)part.length);
        }
    }
    unsigned char digest[CC_SHA256_DIGEST_LENGTH];
    CC_SHA256_Final(digest, &hash);
    NSMutableString *result = [NSMutableString stringWithCapacity:2 * sizeof(digest)];
    for (size_t i = 0; i < sizeof(digest); ++i) [result appendFormat:@"%02x", (unsigned)digest[i]];
    return result;
}

- (BOOL)writeFiles:(CUSaveFiles *)files toURL:(NSURL *)url limit:(NSUInteger)limit error:(NSError **)error {
    // Stream the property list: a large snapshot is not held twice in memory.
    NSOutputStream *stream = [NSOutputStream outputStreamWithURL:url append:NO];
    [stream open];
    NSInteger size = [NSPropertyListSerialization writePropertyList:files toStream:stream
        format:NSPropertyListBinaryFormat_v1_0 options:0 error:error];
    [stream close];
    if (size <= 0 || (NSUInteger)size > limit) {
        [NSFileManager.defaultManager removeItemAtURL:url error:nil];
        return size <= 0 ? NO : CUSaveInvalidSnapshot(error);
    }
    return YES;
}

- (CUSaveFiles *)readURL:(NSURL *)url limit:(NSUInteger)limit error:(NSError **)error {
    NSNumber *size = nil;
    if (![url getResourceValue:&size forKey:NSURLFileSizeKey error:error]) return nil;
    if (size.unsignedLongLongValue > limit) {
        CUSaveInvalidSnapshot(error);
        return nil;
    }
    NSData *data = [NSData dataWithContentsOfURL:url options:NSDataReadingMappedIfSafe error:error];
    if (!data) return nil;
    id contents = [NSPropertyListSerialization propertyListWithData:data options:NSPropertyListImmutable
        format:NULL error:error];
    if (!contents) return nil;
    if (![contents isKindOfClass:NSDictionary.class]) {
        CUSaveInvalidSnapshot(error);
        return nil;
    }
    for (id path in contents) {
        if (![path isKindOfClass:NSString.class] || ![contents[path] isKindOfClass:NSData.class]) {
            CUSaveInvalidSnapshot(error);
            return nil;
        }
    }
    return contents;
}
@end

#pragma mark - Installing a copy

@implementation CUSaveInstallOptions
- (instancetype)init {
    if ((self = [super init])) {
        _previousSyncName = @"Previous sync";
        _deviceBackupPrefix = @"This device";
        _cloudBackupPrefix = @"iCloud copy";
        _erasedBackupPrefix = @"Erased";
    }
    return self;
}
@end

static NSURL *UniqueBackup(NSURL *backups, NSString *prefix) {
    NSDateFormatter *format = [NSDateFormatter new];
    format.locale = [NSLocale localeWithLocaleIdentifier:@"en_US_POSIX"];
    format.dateFormat = @"yyyy-MM-dd HH.mm.ss";
    NSString *name = [NSString stringWithFormat:@"%@ %@", prefix, [format stringFromDate:NSDate.date]];
    NSURL *url = [backups URLByAppendingPathComponent:name isDirectory:YES];
    for (unsigned n = 2; [NSFileManager.defaultManager fileExistsAtPath:url.path]; ++n)
        url = [backups URLByAppendingPathComponent:[NSString stringWithFormat:@"%@ (%u)", name, n] isDirectory:YES];
    return url;
}

static BOOL WriteTree(NSURL *folder, CUSaveFiles *files, CUSaveDates *dates, id<CUSaveLayout> layout,
                      NSError **error) {
    NSFileManager *fm = NSFileManager.defaultManager;
    for (NSString *path in files) {
        if (!CUSaveSafeComponents(path)) return CUSaveInvalidSnapshot(error);
        NSURL *destination = [folder URLByAppendingPathComponent:path];
        NSMutableArray<NSURL *> *directories = [NSMutableArray arrayWithObject:destination.URLByDeletingLastPathComponent];
        if ([layout respondsToSelector:@selector(directoriesForPath:)])
            for (NSString *extra in [layout directoriesForPath:path]) {
                if (!CUSaveSafeComponents(extra)) return CUSaveInvalidSnapshot(error);
                [directories addObject:[folder URLByAppendingPathComponent:extra isDirectory:YES]];
            }
        for (NSURL *directory in directories)
            if (![fm createDirectoryAtURL:directory withIntermediateDirectories:YES attributes:nil error:error]) return NO;
        if (![files[path] writeToURL:destination options:NSDataWritingWithoutOverwriting error:error]) return NO;
        NSDate *date = dates[path];
        if ([date isKindOfClass:NSDate.class] &&
            ![fm setAttributes:@{NSFileModificationDate:date} ofItemAtPath:destination.path error:error]) return NO;
    }
    return YES;
}

static BOOL CopyUnsynced(NSURL *from, NSURL *to, NSString *prefix, id<CUSaveLayout> layout, NSError **error) {
    NSFileManager *fm = NSFileManager.defaultManager;
    NSArray<NSURL *> *contents = [fm contentsOfDirectoryAtURL:from includingPropertiesForKeys:@[NSURLIsDirectoryKey]
        options:0 error:error];
    if (!contents) return NO;
    for (NSURL *child in contents) {
        NSString *name = child.lastPathComponent;
        if ([name hasPrefix:@"."]) continue;
        NSString *path = prefix ? [prefix stringByAppendingFormat:@"/%@", name] : name;
        NSNumber *directory = nil;
        if (![child getResourceValue:&directory forKey:NSURLIsDirectoryKey error:error]) return NO;
        NSURL *target = [to URLByAppendingPathComponent:name];
        if (directory.boolValue) {
            if (![fm createDirectoryAtURL:target withIntermediateDirectories:YES attributes:nil error:error] ||
                !CopyUnsynced(child, target, path, layout, error)) return NO;
        } else if (![layout syncsPath:path] && ![fm copyItemAtURL:child toURL:target error:error]) {
            return NO;
        }
    }
    return YES;
}

static NSURL *BackupsDirectory(NSURL *root, CUSaveInstallOptions *options) {
    return options.backupsDirectory ?: [root.URLByDeletingLastPathComponent URLByAppendingPathComponent:
        [root.lastPathComponent stringByAppendingString:@" Backups"] isDirectory:YES];
}

BOOL CUSaveInstallFiles(NSURL *root, CUSaveFiles *files, CUSaveInstall action, id<CUSaveLayout> layout,
                        CUSaveInstallOptions *options, NSError **error) {
    return CUSaveInstallFilesWithDates(root, files, nil, action, layout, options, error);
}

BOOL CUSaveInstallFilesWithDates(NSURL *root, CUSaveFiles *files, CUSaveDates *dates, CUSaveInstall action,
                                 id<CUSaveLayout> layout, CUSaveInstallOptions *options, NSError **error) {
    NSFileManager *fm = NSFileManager.defaultManager;
    options = options ?: [CUSaveInstallOptions new];
    NSURL *backups = BackupsDirectory(root, options);
    if (![fm createDirectoryAtURL:backups withIntermediateDirectories:YES attributes:nil error:error]) return NO;
    if (action == CUSaveInstallBackup) {
        NSURL *copy = UniqueBackup(backups, options.cloudBackupPrefix);
        if (![fm createDirectoryAtURL:copy withIntermediateDirectories:YES attributes:nil error:error]) return NO;
        if (!WriteTree(copy, files, dates, layout, error)) {
            [fm removeItemAtURL:copy error:nil];
            return NO;
        }
        return YES;
    }
    if (![fm createDirectoryAtURL:root withIntermediateDirectories:YES attributes:nil error:error]) return NO;
    NSURL *stage = [root.URLByDeletingLastPathComponent URLByAppendingPathComponent:
        [NSString stringWithFormat:@".%@-sync-%@", root.lastPathComponent, NSUUID.UUID.UUIDString] isDirectory:YES];
    if (![fm createDirectoryAtURL:stage withIntermediateDirectories:NO attributes:nil error:error]) return NO;
    BOOL ok = (!options.preservesUnsyncedFiles || CopyUnsynced(root, stage, nil, layout, error)) &&
        WriteTree(stage, files, dates, layout, error);
    // Swap the complete new tree with the live one in one step.
    if (ok && renamex_np(stage.fileSystemRepresentation, root.fileSystemRepresentation, RENAME_SWAP) != 0) {
        if (error) *error = [NSError errorWithDomain:NSPOSIXErrorDomain code:errno userInfo:nil];
        ok = NO;
    }
    if (!ok) {
        [fm removeItemAtURL:stage error:nil];
        return NO;
    }
    // `stage` now holds the previous saves. Keep them; the install already succeeded.
    NSURL *previous = action == CUSaveInstallReplace ?
        [backups URLByAppendingPathComponent:options.previousSyncName isDirectory:YES] :
        UniqueBackup(backups, options.deviceBackupPrefix);
    if (action == CUSaveInstallReplace) [fm removeItemAtURL:previous error:nil];
    if (![fm moveItemAtURL:stage toURL:previous error:nil]) [fm removeItemAtURL:stage error:nil];
    return YES;
}

#pragma mark - Erasing and fresh starts

NSUInteger CUSaveCount(CUSaveFiles *files, id<CUSaveLayout> layout) {
    if (![layout respondsToSelector:@selector(hasSavesInFiles:)]) return files.count;
    NSUInteger count = 0;
    for (NSString *path in files)
        if ([layout hasSavesInFiles:@{path:files[path]}]) ++count;
    return count;
}

static NSURL *MarkerURL(NSURL *root, NSString *name) {
    return [root URLByAppendingPathComponent:name isDirectory:NO];
}

BOOL CUSaveFreshStartMarked(NSURL *root, NSString *name) {
    return [NSFileManager.defaultManager fileExistsAtPath:MarkerURL(root, name).path];
}

BOOL CUSaveMarkFreshStart(NSURL *root, NSString *name, NSError **error) {
    if (![NSFileManager.defaultManager createDirectoryAtURL:root withIntermediateDirectories:YES attributes:nil
                                                     error:error]) return NO;
    NSISO8601DateFormatter *format = [NSISO8601DateFormatter new];
    NSData *stamp = [[format stringFromDate:NSDate.date] dataUsingEncoding:NSUTF8StringEncoding];
    return [stamp writeToURL:MarkerURL(root, name) options:NSDataWritingAtomic error:error];
}

void CUSaveClearFreshStart(NSURL *root, NSString *name) {
    [NSFileManager.defaultManager removeItemAtURL:MarkerURL(root, name) error:nil];
}

// Copies the files under `from` that `keeps` accepts into `to`, keeping their folders.
static BOOL CopyKept(NSURL *from, NSURL *to, NSString *prefix, BOOL (^keeps)(NSString *), NSError **error) {
    NSFileManager *fm = NSFileManager.defaultManager;
    NSArray<NSURL *> *contents = [fm contentsOfDirectoryAtURL:from includingPropertiesForKeys:@[NSURLIsDirectoryKey]
        options:0 error:error];
    if (!contents) return NO;
    for (NSURL *child in contents) {
        NSString *name = child.lastPathComponent;
        if ([name hasPrefix:@"."]) continue;
        NSString *path = prefix ? [prefix stringByAppendingFormat:@"/%@", name] : name;
        NSNumber *directory = nil;
        if (![child getResourceValue:&directory forKey:NSURLIsDirectoryKey error:error]) return NO;
        NSURL *target = [to URLByAppendingPathComponent:name];
        if (directory.boolValue) {
            if (![fm createDirectoryAtURL:target withIntermediateDirectories:YES attributes:nil error:error] ||
                !CopyKept(child, target, path, keeps, error)) return NO;
            if (![fm contentsOfDirectoryAtPath:target.path error:nil].count) [fm removeItemAtURL:target error:nil];
        } else if (keeps(path) && ![fm copyItemAtURL:child toURL:target error:error]) {
            return NO;
        }
    }
    return YES;
}

BOOL CUSaveEraseGameData(NSURL *root, BOOL (^keeps)(NSString *), NSArray<NSURL *> *others,
                         CUSaveInstallOptions *options, NSString *marker, NSError **error) {
    NSFileManager *fm = NSFileManager.defaultManager;
    options = options ?: [CUSaveInstallOptions new];
    NSURL *backups = BackupsDirectory(root, options);
    NSURL *backup = nil;
    BOOL isDirectory = NO;
    if ([fm fileExistsAtPath:root.path isDirectory:&isDirectory] && isDirectory) {
        NSURL *stage = [root.URLByDeletingLastPathComponent URLByAppendingPathComponent:
            [NSString stringWithFormat:@".%@-erase-%@", root.lastPathComponent, NSUUID.UUID.UUIDString] isDirectory:YES];
        if (![fm createDirectoryAtURL:stage withIntermediateDirectories:NO attributes:nil error:error]) return NO;
        BOOL ok = !keeps || CopyKept(root, stage, nil, keeps, error);
        if (ok && renamex_np(stage.fileSystemRepresentation, root.fileSystemRepresentation, RENAME_SWAP) != 0) {
            if (error) *error = [NSError errorWithDomain:NSPOSIXErrorDomain code:errno userInfo:nil];
            ok = NO;
        }
        if (!ok) {
            [fm removeItemAtURL:stage error:nil];
            return NO;
        }
        // `stage` now holds the erased data: keep it as the way back.
        backup = UniqueBackup(backups, options.erasedBackupPrefix);
        if (![fm createDirectoryAtURL:backups withIntermediateDirectories:YES attributes:nil error:nil] ||
            ![fm moveItemAtURL:stage toURL:backup error:nil]) [fm removeItemAtURL:stage error:nil];
    }
    for (NSURL *other in others ?: @[]) {
        if (![fm fileExistsAtPath:other.path]) continue;
        if (!backup) backup = UniqueBackup(backups, options.erasedBackupPrefix);
        NSURL *folder = [backup URLByAppendingPathComponent:@"Other files" isDirectory:YES];
        NSURL *target = [folder URLByAppendingPathComponent:other.lastPathComponent];
        for (unsigned n = 2; [fm fileExistsAtPath:target.path]; ++n)
            target = [folder URLByAppendingPathComponent:
                [NSString stringWithFormat:@"%@ (%u)", other.lastPathComponent, n]];
        if (![fm createDirectoryAtURL:folder withIntermediateDirectories:YES attributes:nil error:nil] ||
            ![fm moveItemAtURL:other toURL:target error:nil]) {
            if (![fm removeItemAtURL:other error:error]) return NO;
        }
    }
    return CUSaveMarkFreshStart(root, marker, error);
}
